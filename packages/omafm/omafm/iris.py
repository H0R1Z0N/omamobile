# SPDX-License-Identifier: GPL-2.0-only
"""Qualcomm WCNSS ("iris") FM receiver protocol.

HCI-style packets, one per message on the APPS_FM channel:
  command: opcode (le16, ogf << 10 | ocf), length, parameters
  event:   event code, length, parameters
Layouts follow the GPL-2.0 radio-iris driver in Qualcomm's Android kernels.
"""
import struct
import time
from collections import deque

from . import rds

RECV, COMMON = 0x13, 0x15


def op(ogf, ocf):
    return ogf << 10 | ocf


ENABLE, DISABLE, GET_CONF, SET_CONF = (op(RECV, n) for n in (1, 2, 3, 4))
SET_MUTE, SET_STEREO = op(RECV, 5), op(RECV, 6)
GET_STATION, SEARCH, CANCEL_SEARCH = op(RECV, 0x0A), op(RECV, 0x0E), op(RECV, 0x11)
RDS_GROUPS, RDS_PROCESS, EVENT_MASK = op(RECV, 0x12), op(RECV, 0x13), op(RECV, 0x16)
TUNE = op(COMMON, 1)

EV_TUNE, EV_RDS_LOCK, EV_STEREO, EV_SERVICE = 1, 2, 3, 4
EV_GROUPS, EV_PS, EV_TEXT, EV_COMPLETE, EV_STATUS = 0x08, 0x09, 0x0A, 0x0F, 0x10
EV_SEARCH_DONE = 0x12

# low kHz, high kHz, step kHz, emphasis (0 = 75 us), spacing code, RDS standard (0 = RBDS)
REGIONS = {
    "us": (87500, 108000, 200, 0, 0, 0),
    "eu": (87500, 108000, 100, 1, 1, 1),
    "japan": (76000, 95000, 100, 1, 1, 1),
}


class TunerError(Exception):
    pass


class Tuner:
    """Blocking commands; events change the state and call `changed`."""

    def __init__(self, transport, region="us", changed=lambda: None, timeout=3.0):
        self.io = transport
        self.low, self.high, self.step, self.emphasis, self.spacing, self.rds = REGIONS[region]
        self.changed = changed
        self.timeout = timeout
        self.replies = deque()
        self.on = False
        self.searching = False
        self.search_done = False
        self.mono = False
        self.mask = 0           # the raw groups the chip passes on
        self.tags = True        # until it refuses to
        self.clear_station()
        self.freq = 0

    def clear_station(self):
        self.info = rds.Station()
        self.rssi = self.sinr = None
        self.stereo = self.valid = self.rds_sync = False

    @property
    def name(self):
        return self.info.name

    @property
    def radiotext(self):
        return self.info.text

    # -- packets
    def feed(self, packet):
        while len(packet) >= 2:
            code, size = packet[0], packet[1]
            body, packet = packet[2:2 + size], packet[2 + size:]
            if len(body) == size:
                self.event(code, body)

    def event(self, code, body):
        if code == EV_COMPLETE and len(body) >= 4:
            self.replies.append((struct.unpack_from("<H", body, 1)[0], body[3], body[3:]))
            return
        if code == EV_STATUS and len(body) >= 4:
            self.replies.append((struct.unpack_from("<H", body, 2)[0], body[0], body[:1]))
            return
        if code == EV_TUNE and len(body) >= 11:
            self.station(body)
        elif code == EV_RDS_LOCK and body:
            self.rds_sync = bool(body[0])
        elif code == EV_STEREO and body:
            self.stereo = bool(body[0])
        elif code == EV_SERVICE and body:
            self.valid = bool(body[0])
        elif code in (EV_PS, EV_TEXT, EV_GROUPS):
            took = {EV_PS: self.info.program, EV_TEXT: self.info.radiotext, EV_GROUPS: self.info.groups}[code]
            if not took(body):
                return
        elif code == EV_SEARCH_DONE:
            self.searching = False
            self.search_done = True
        else:
            return
        self.changed()

    def station(self, body):
        _, freq, valid, rssi, stereo, rds, _mute, sinr = struct.unpack_from("<BIBbBBBb", body)
        if freq != self.freq:
            self.clear_station()
        self.freq, self.valid, self.rssi = freq, bool(valid), rssi
        self.stereo, self.rds_sync, self.sinr = bool(stereo), bool(rds), sinr

    def pump(self, wait=0.0):
        packet = self.io.recv(wait)
        if packet:
            self.feed(packet)
        return bool(packet)

    def command(self, opcode, params=b""):
        self.replies.clear()
        self.io.send(struct.pack("<HB", opcode, len(params)) + params)
        end = time.monotonic() + self.timeout
        while True:
            while self.replies:
                got, status, body = self.replies.popleft()
                if got == opcode:
                    if status:
                        raise TunerError(f"command {opcode:#06x} refused (status {status:#x})")
                    return body
            left = end - time.monotonic()
            if left <= 0:
                raise TunerError(f"no answer to command {opcode:#06x}")
            self.pump(left)

    # -- operations
    def power_on(self):
        if self.on:
            return
        self.command(ENABLE)
        self.on = True
        try:
            self.command(SET_MUTE, bytes((0, 1)))
            self.set_mono(self.mono)
            self.command(EVENT_MASK, bytes((7,)))
            self.command(SET_CONF, struct.pack("<BBBBII", self.emphasis, self.spacing,
                                               self.rds, 0, self.low, self.high))
            self.command(RDS_PROCESS, struct.pack("<I", 7))
            self.mask = 0
            self.follow_tags()
        except Exception:
            self.power_off()
            raise

    def power_off(self):
        if not self.on:
            return
        self.on = self.searching = False
        self.clear_station()
        self.command(DISABLE)

    def follow_tags(self):
        """Ask the chip for the groups that name the song: 3A says which group
        carries the tags at this station. Not between a command and its answer."""
        mask = 1 << rds.GROUP_3A | (1 << self.info.carrier if self.info.carrier else 0)
        if not (self.on and self.tags) or self.mask & mask == mask:
            return
        try:
            self.command(RDS_GROUPS, struct.pack("<IIB", mask, 1, 0))
            self.mask = mask
        except TunerError as err:  # the radio works without them
            print(f"no song titles from this chip: {err}", flush=True)
            self.tags = False

    def tune(self, khz):
        khz = min(max(int(khz), self.low), self.high)
        self.stop_search()
        # Before the command: the chip may report the station before it answers.
        self.clear_station()
        self.freq = khz
        self.command(TUNE, struct.pack("<I", khz))
        if self.freq != khz:  # a late report about the station before
            self.clear_station()
            self.freq = khz

    def seek(self, up=True):
        self.stop_search()
        self.search_done = False
        self.command(SEARCH, bytes((0, 1, 0 if up else 1)))
        self.searching = not self.search_done

    def stop_search(self):
        if self.searching:
            self.command(CANCEL_SEARCH)
            self.searching = False

    def set_mono(self, mono):
        self.mono = bool(mono)
        if self.on:
            self.command(SET_STEREO, bytes((int(self.mono), 1, 1, 1)))

    def refresh(self):
        body = self.command(GET_STATION)
        if len(body) >= 11:
            self.station(body)
