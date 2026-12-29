# SPDX-License-Identifier: GPL-2.0-only
"""What a station sends beside the sound (RDS, RBDS in North America): its
name, kind, text, and RadioText Plus, which marks the song's title and artist
in that text.

Anyone with a transmitter can send this, so all of it is untrusted: every
length is checked, a text is at most 64 characters, and only the characters of
the standard's table come out, never a control character."""
import time

# IEC 62106 table E.1 from 0x80. Below that, ASCII: stations send "$" and "~"
# as ASCII, whatever the table says.
HIGH = ("áàéèíìóòúùÑÇŞß¡Ĳ" "âäêëîïôöûüñçşǧıĳ" "ªα©‰Ǧěňőπ€£$←↑→↓" "º¹²³±İńűµ¿÷°¼½¾§"
        "ÁÀÉÈÍÌÓÒÚÙŘČŠŽÐĿ" "ÂÄÊËÎÏÔÖÛÜřčšžđŀ" "ÃÅÆŒŷÝÕØÞŊŔĆŚŹŦð" "ãåæœŵýõøþŋŕćśźŧ ")

# Programme types, by the band's standard. 0 is "none".
KINDS = {
    "us": ("", "News", "Information", "Sports", "Talk", "Rock", "Classic rock", "Adult hits", "Soft rock",
           "Top 40", "Country", "Oldies", "Soft", "Nostalgia", "Jazz", "Classical", "Rhythm and blues",
           "Soft rhythm and blues", "Language", "Religious music", "Religious talk", "Personality", "Public",
           "College", "Spanish talk", "Spanish music", "Hip hop", "", "", "Weather", "Emergency test",
           "Emergency"),
    "eu": ("", "News", "Current affairs", "Information", "Sport", "Education", "Drama", "Culture", "Science",
           "Varied", "Pop", "Rock", "Easy listening", "Light classical", "Serious classical", "Other music",
           "Weather", "Finance", "Children", "Social affairs", "Religion", "Phone-in", "Travel", "Leisure",
           "Jazz", "Country", "National music", "Oldies", "Folk", "Documentary", "Alarm test", "Alarm"),
}
KINDS["japan"] = KINDS["eu"]

RT_PLUS = 0x4BD7      # the application number that group 3A announces
GROUP_3A = 6          # groups are numbered type * 2, + 1 for version B
# Groups the standard keeps for something else: an announcement naming one is wrong.
TAKEN = {0, 1, 2, 3, 4, 5, 6, 8, 9, 28, 29, 30, 31}
TITLE, ARTIST = 1, 4  # RadioText Plus content types
STEADY = 20           # seconds without a change: a name, not a text scrolled through the name


def decode(raw):
    """One character for each byte up to the end mark: tags count characters."""
    raw = bytes(raw[:64]).split(b"\r")[0].split(b"\0")[0]
    return "".join(HIGH[b - 128] if b > 127 else chr(b) if 32 <= b < 127 else " " for b in raw)


def tidy(text):
    return " ".join(text.split())


class Station:
    """What the tuned station has sent. The methods say whether it changed."""

    def __init__(self):
        self.pi = None        # the station's identity
        self.kind = 0
        self.name = ""
        self.name_since = 0.0
        self.raw = ""         # the text as sent
        self.tags = self.candidate = None
        self.carrier = None   # the group that carries RadioText Plus here

    def seen(self):
        return (self.kind, self.name, self.raw, self.title, self.artist)

    def identity(self, pi, kind):
        if self.pi is not None and pi != self.pi:  # another station came through
            self.__init__()
        self.pi, self.kind = pi, kind & 31

    def program(self, body):
        """Name event: PI, kind, flags, how many names, 8 bytes each."""
        if len(body) < 16:
            return False
        before = self.seen()
        self.identity(body[0] << 8 | body[1], body[2])
        parts = [tidy(decode(body[8 + 8 * i:16 + 8 * i])) for i in range(min(body[7], 12))]
        name = " ".join(p for p in parts if p)[:64]
        if name != self.name:
            self.name, self.name_since = name, time.monotonic()
        return self.seen() != before

    def radiotext(self, body):
        """Text event: PI, kind, flags, then up to 64 bytes."""
        if len(body) < 5:
            return False
        before = self.seen()
        self.identity(body[0] << 8 | body[1], body[2])
        raw = decode(body[5:69])
        if raw != self.raw:
            # The tags pointed into the old text.
            self.raw, self.tags, self.candidate = raw, None, None
        return self.seen() != before

    def groups(self, body):
        """Raw groups event: how many, then four blocks each, low byte first."""
        before = self.seen()
        for i in range(body[0] if body else 0):
            part = body[1 + 8 * i:9 + 8 * i]
            if len(part) < 8:
                break
            self.group(*(part[j] | part[j + 1] << 8 for j in (0, 2, 4, 6)))
        return self.seen() != before

    def group(self, pi, b, c, d):
        if self.pi is None:
            self.pi = pi
        elif pi != self.pi:
            return
        kind = b >> 11
        if kind == GROUP_3A:
            # Bit 13 of the message: the tags are for the other, enhanced text.
            if d == RT_PLUS and not c & 1 << 13 and b & 31 not in TAKEN:
                self.carrier = b & 31
        elif kind == self.carrier:
            tags = (b >> 4 & 1, b >> 3 & 1, (b & 7) << 3 | c >> 13, c >> 7 & 63, c >> 1 & 63,
                    (c & 1) << 5 | d >> 11, d >> 5 & 63, d & 31)
            # Twice the same before it counts: one damaged group shows nothing.
            if tags == self.candidate:
                self.tags = tags
            self.candidate = tags

    def tagged(self, wanted):
        if not self.tags or not self.tags[1]:  # no song is running
            return ""
        for kind, start, more in (self.tags[2:5], self.tags[5:8]):
            # One past the end is common: a station counting its end mark.
            if kind == wanted and start + more <= len(self.raw):
                return tidy(self.raw[start:start + more + 1])
        return ""

    @property
    def text(self):
        return tidy(self.raw)

    @property
    def title(self):
        return self.tagged(TITLE)

    @property
    def artist(self):
        return self.tagged(ARTIST)

    @property
    def steady(self):
        return bool(self.name) and time.monotonic() - self.name_since >= STEADY
