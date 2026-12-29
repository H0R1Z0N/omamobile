# SPDX-License-Identifier: GPL-2.0-only
import json, random, socket, struct, sys, tempfile, threading, time, unittest, unittest.mock
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from omafm import iris, rds, rpmsg, sim
from omafm.daemon import Daemon


class TunerTest(unittest.TestCase):
    def tuner(self, **kw):
        chip = sim.Channel(**kw)
        self.addCleanup(chip.close)
        return chip, iris.Tuner(chip, timeout=0.2)

    def drain(self, t):
        while t.pump():
            pass

    def test_a_report_before_the_answer_counts(self):
        chip, t = self.tuner()
        t.power_on()
        push, held = chip.push, []

        def late_answer(code, body):  # the chip's answer comes last
            if code == iris.EV_STATUS:
                held.append((code, body))
            else:
                push(code, body)
        chip.push = late_answer
        send = chip.send

        def and_answer(packet):
            send(packet)
            while held:
                push(*held.pop())
        chip.send = and_answer
        t.tune(98500)
        self.assertEqual((t.stereo, t.valid, t.rds_sync, t.name), (True, True, True, "MONTREAL"))
        t.event(iris.EV_TUNE, struct.pack("<BIBbBBBbB", 0, 88500, 1, -60, 1, 1, 0, 20, 0))
        self.assertEqual((t.freq, t.name), (88500, ""))

    def test_packets_on_the_wire(self):
        chip, t = self.tuner()
        t.power_on()
        self.assertEqual(chip.sent[0], (0x4C01, b""))
        self.assertIn((0x4C04, struct.pack("<BBBBII", 0, 0, 0, 0, 87500, 108000)), chip.sent)
        t.tune(98500)
        self.assertEqual(chip.sent[-1], (0x5401, struct.pack("<I", 98500)))
        t.power_off()
        self.assertEqual(chip.sent[-1], (0x4C02, b""))

    def test_station_details(self):
        _, t = self.tuner()
        t.power_on(); t.tune(98500); self.drain(t)
        self.assertEqual((t.freq, t.name, t.radiotext), (98500, "MONTREAL", "Now playing: test tone"))
        self.assertEqual((t.rssi, t.stereo, t.valid), (-62, True, True))
        t.event(iris.EV_TUNE, t.io.info())  # the chip repeats it when the signal changes
        self.assertEqual((t.name, t.radiotext), ("MONTREAL", "Now playing: test tone"))
        t.tune(99900)
        self.assertEqual((t.name, t.radiotext), ("", ""))

    def test_seek_both_ways_and_wrap(self):
        _, t = self.tuner()
        t.power_on(); t.tune(95900); self.drain(t)
        for up, want in ((True, 98500), (True, 105700), (True, 88500), (False, 105700)):
            t.seek(up); self.drain(t)
            self.assertEqual((t.freq, t.searching), (want, False))

    def test_tune_is_kept_inside_the_band(self):
        chip, t = self.tuner()
        t.power_on(); t.tune(162400)
        self.assertEqual(chip.freq, 108000)

    def test_silent_and_refusing_chip(self):
        _, t = self.tuner(silent=[iris.ENABLE])
        self.assertRaisesRegex(iris.TunerError, "no answer", t.power_on)
        self.assertFalse(t.on)
        chip, t = self.tuner(refuse=[iris.SET_CONF])
        self.assertRaisesRegex(iris.TunerError, "refused", t.power_on)
        self.assertFalse(chip.on)

    def test_the_song_from_the_chip(self):
        chip, t = self.tuner()
        t.power_on(); t.tune(105700); self.drain(t)
        self.assertEqual(t.info.carrier, sim.TAG_GROUP)
        t.follow_tags(); self.drain(t)
        self.assertEqual((t.info.title, t.info.artist), ("L'été à la mer", "Zoé Exemple"))
        sent = [b for o, b in chip.sent if o == iris.RDS_GROUPS]
        self.assertEqual(sent, [struct.pack("<IIB", 1 << 6, 1, 0), struct.pack("<IIB", 1 << 6 | 1 << 22, 1, 0)])
        t.follow_tags()                              # once is enough
        self.assertEqual(len([1 for o, _ in chip.sent if o == iris.RDS_GROUPS]), 2)
        t.tune(98500)
        self.assertEqual((t.info.title, t.info.artist), ("", ""))

    def test_a_chip_without_raw_groups_still_plays(self):
        for kw in ({"refuse": [iris.RDS_GROUPS]}, {"silent": [iris.RDS_GROUPS]}):
            chip, t = self.tuner(**kw)
            with unittest.mock.patch("builtins.print"):
                t.power_on()
            t.tune(105700); self.drain(t); t.follow_tags()
            self.assertEqual((t.on, t.name, t.info.title), (True, "RYTHME", ""))
            self.assertEqual(len([1 for o, _ in chip.sent if o == iris.RDS_GROUPS]), 1)

    def test_broken_packets(self):
        _, t = self.tuner()
        for raw in (b"", b"\1", b"\1\xff\0", b"\x0f\1\0", b"\x09\3abc", b"\x0a\1x", b"\x55\0", b"\1\3abc",
                    b"\x09\x10" + bytes(7) + b"\xff" + b"A" * 8):
            t.feed(raw)
        t.feed(bytes((10, 69)) + bytes(5) + (b"\x1b[31m<b>\xff\r").ljust(64, b"\0"))
        self.assertEqual(t.radiotext, "[31m<b>")


class StationTest(unittest.TestCase):
    """What stations send, by hand. PI 0x1234 unless said."""
    TEXT = b"Song One - Singer Two"

    def setUp(self):
        self.s = rds.Station()

    def rt(self, text, pi=b"\x12\x34"):
        return self.s.radiotext(pi + bytes(3) + (text + b"\r").ljust(64, b"\0"))

    def ps(self, *names, pi=b"\x12\x34"):
        return self.s.program(pi + bytes(5) + bytes((len(names),)) + b"".join(n.ljust(8) for n in names))

    def announce(self, carrier=22, c=0, pi=0x1234):
        self.s.groups(sim.group(pi, 6 << 11 | carrier, c, 0x4BD7))

    def tag(self, first=(1, 0, 8), second=(4, 11, 10), times=2, **kw):
        for _ in range(times):
            self.s.groups(sim.tag_group(first, second, pi=kw.pop("pi", 0x1234), **kw))

    def song(self):
        return self.s.title, self.s.artist

    def test_accents(self):
        self.rt(b"\x90 bient\x96t, No\x93l \x81 Qu\x82bec")
        self.assertEqual(self.s.text, "â bientôt, Noël à Québec")
        self.assertEqual(len(rds.HIGH), 128)
        self.assertTrue(all(c == " " or c.isprintable() for c in rds.HIGH))

    def test_title_and_artist(self):
        self.rt(self.TEXT); self.announce(); self.tag(times=1)
        self.assertEqual(self.song(), ("", ""))      # once could be a damaged group
        self.tag(times=1)
        self.assertEqual(self.song(), ("Song One", "Singer Two"))
        self.tag(running=0)
        self.assertEqual(self.song(), ("", ""))

    def test_a_new_text_needs_new_tags(self):
        self.rt(self.TEXT); self.announce(); self.tag()
        self.rt(b"The news at noon, with the weather")
        self.assertEqual(self.song(), ("", ""))
        self.tag((1, 4, 4), (4, 0, 3))
        self.assertEqual(self.song(), ("news", "The"))

    def test_tags_outside_the_text_show_nothing(self):
        self.rt(b"Short"); self.announce()
        self.tag((1, 3, 40), (4, 60, 32))
        self.assertEqual(self.song(), ("", ""))
        self.tag((1, 0, 5), (4, 5, 1))
        self.assertEqual(self.song(), ("Short", ""))

    def test_wrong_announcements(self):
        self.rt(self.TEXT)
        for carrier, c in ((4, 0), (6, 0), (0, 0), (22, 1 << 13)):   # reserved groups, the other text
            self.announce(carrier, c); self.tag(carrier=carrier)
            self.assertEqual((self.s.carrier, self.song()), (None, ("", "")))

    def test_another_station_coming_through(self):
        self.ps(b"RADIO 1"); self.rt(self.TEXT); self.announce(); self.tag()
        self.tag((1, 0, 4), (4, 0, 4), pi=0x5678)
        self.assertEqual(self.song(), ("Song One", "Singer Two"))
        self.ps(b"RADIO 2", pi=b"\x56\x78")
        self.assertEqual((self.s.name, self.s.text, self.song()), ("RADIO 2", "", ("", "")))

    def test_a_scrolled_name_is_not_steady(self):
        with unittest.mock.patch.object(rds.time, "monotonic") as clock:
            for now, name in ((100, b"SONG ONE"), (105, b"SINGER"), (110, b"RADIO 1")):
                clock.return_value = now; self.ps(name)
                self.assertFalse(self.s.steady)
            clock.return_value = 131; self.ps(b"RADIO 1")
            self.assertTrue(self.s.steady)

    def test_nothing_changed_says_so(self):
        self.assertTrue(self.rt(self.TEXT)); self.assertFalse(self.rt(self.TEXT))
        self.assertTrue(self.ps(b"RADIO 1")); self.assertFalse(self.ps(b"RADIO 1"))

    def test_garbage(self):
        """Whatever is sent: no error, short texts, no control characters."""
        rnd = random.Random(1)
        t = iris.Tuner(None)
        for _ in range(30000):
            size = rnd.choice((0, 1, 4, 5, 8, 9, 15, 16, 17, 69, 255))
            body = bytearray(rnd.randbytes(size))
            code = rnd.choice((iris.EV_PS, iris.EV_TEXT, iris.EV_GROUPS))
            if code == iris.EV_GROUPS and size >= 9:         # often well-formed, so that it gets further
                body[0] = rnd.choice((1, 1, 1, 30, 255))
                body[1:3] = struct.pack("<H", t.info.pi or 0)
                if rnd.random() < .5:
                    body[3:9] = struct.pack("<3H", 6 << 11 | rnd.randrange(32), 0, 0x4BD7)
            elif size >= 3 and t.info.pi is not None and rnd.random() < .9:
                body[:2] = struct.pack(">H", t.info.pi)
            t.feed(bytes((code, size)) + bytes(body[:rnd.choice((size, size, size // 2))]))
            i = t.info
            for said in (i.name, i.text, i.title, i.artist, rds.KINDS["us"][i.kind], rds.KINDS["eu"][i.kind]):
                self.assertLessEqual(len(said), 64)
                self.assertTrue(said.isprintable(), said)


class ControlDeviceTest(unittest.TestCase):
    def tree(self, fm_edge):
        root = Path(tempfile.mkdtemp())
        (root / "bus/rpmsg/devices").mkdir(parents=True)
        (root / "class/rpmsg").mkdir(parents=True)
        for n in range(3):
            edge = root / f"devices/r{n}:smd-edge"
            (edge / "ctrl").mkdir(parents=True)
            c = root / f"class/rpmsg/rpmsg_ctrl{n}"; c.mkdir()
            (c / "device").symlink_to(edge / "ctrl")
        if fm_edge is not None:
            name = f"r{fm_edge}:smd-edge.APPS_FM.-1.-1"
            (root / f"devices/r{fm_edge}:smd-edge/{name}").mkdir()
            (root / "bus/rpmsg/devices" / name).symlink_to(root / f"devices/r{fm_edge}:smd-edge/{name}")
        return root

    def test_only_the_edge_with_fm(self):
        self.assertEqual(rpmsg.find_control(self.tree(1)), "rpmsg_ctrl1")
        self.assertEqual(rpmsg.find_control(self.tree(2)), "rpmsg_ctrl2")
        self.assertIsNone(rpmsg.find_control(self.tree(None)))


class DaemonTest(unittest.TestCase):
    def setUp(self):
        self.path = tempfile.mkdtemp() + "/s"
        listener = socket.socket(socket.AF_UNIX); listener.bind(self.path); listener.listen(4)
        self.chips, self.broken = [], None
        def make():
            if self.broken:
                raise OSError(self.broken)
            self.chips.append(sim.Channel()); return self.chips[-1]
        self.d = Daemon(listener, make, jack=lambda: True)
        self.thread = threading.Thread(target=self.loop, daemon=True); self.stop = False
        self.thread.start()
        self.addCleanup(self.finish)

    def loop(self):
        while not self.stop:
            self.d.turn(0.02)

    def finish(self):
        self.stop = True; self.thread.join(5)

    def client(self):
        s = socket.socket(socket.AF_UNIX); s.settimeout(5); s.connect(self.path)
        self.addCleanup(s.close); return s, s.makefile()

    def until(self, f, test):
        for _ in range(400):
            s = json.loads(f.readline())
            if test(s):
                return s
        self.fail("state never came")

    def say(self, s, **msg):
        s.sendall(json.dumps(msg).encode() + b"\n")

    def test_listen_and_leave(self):
        s, f = self.client()
        self.assertFalse(json.loads(f.readline())["on"])
        self.say(s, cmd="on"); self.say(s, cmd="tune", khz=92500)
        got = self.until(f, lambda x: x["name"])
        self.assertEqual((got["khz"], got["name"], got["headphones"]), (92500, "THE BEAT", True))
        f.close(); s.close()
        end = time.time() + 5
        while not self.chips[0].closed and time.time() < end:
            time.sleep(0.02)
        self.assertTrue(self.chips[0].closed); self.assertFalse(self.chips[0].on)

    def test_the_song_reaches_the_app(self):
        s, f = self.client()
        self.say(s, cmd="on"); self.say(s, cmd="tune", khz=105700)
        got = self.until(f, lambda x: x["title"])
        self.assertEqual((got["title"], got["artist"], got["kind"], got["steady"]),
                         ("L'été à la mer", "Zoé Exemple", "Top 40", False))
        self.say(s, cmd="tune", khz=98500)
        got = self.until(f, lambda x: x["text"].startswith("Now"))
        self.assertEqual((got["title"], got["artist"]), ("", ""))

    def test_scan(self):
        s, f = self.client()
        self.say(s, cmd="on"); self.say(s, cmd="scan")
        self.until(f, lambda x: x["scanning"])
        got = self.until(f, lambda x: not x["scanning"])
        self.assertEqual([x["khz"] for x in got["stations"]], sorted(sim.STATIONS))
        self.assertEqual(got["khz"], 88500)

    def test_bad_requests_do_not_stop_it(self):
        s, f = self.client()
        for raw in (b"\n", b"{}\n", b"[]\n", b'"x"\n', b'{"cmd":"boom"}\n', b"\xff\xfe\n", b"[" * 1000 + b"\n"):
            s.sendall(raw)
            self.until(f, lambda x: x["error"] == "bad request")
            self.say(s, cmd="status")
            self.until(f, lambda x: not x["error"])
        self.say(s, cmd="tune", khz=1)
        self.until(f, lambda x: "off" in x["error"])
        self.say(s, cmd="on")
        for khz in ("a", None, [], 1e400):
            self.say(s, cmd="tune", khz=khz)
            self.until(f, lambda x: x["error"] == "bad request")
            self.say(s, cmd="status")
            self.until(f, lambda x: not x["error"])

    def test_chip_disappears(self):
        s, f = self.client()
        self.say(s, cmd="on"); self.until(f, lambda x: x["on"])
        def gone(*_):
            raise OSError("the FM channel closed")
        self.chips[0].send = gone
        self.say(s, cmd="tune", khz=98500)
        got = self.until(f, lambda x: x["error"])
        self.assertFalse(got["on"])
        self.say(s, cmd="on"); self.until(f, lambda x: x["on"])
        self.assertEqual(len(self.chips), 2)

    def test_leaves_with_the_last_client(self):
        self.d.leave = True
        s, f = self.client(); self.say(s, cmd="on"); self.until(f, lambda x: x["on"])
        self.assertTrue(self.d.running)
        f.close(); s.close()
        end = time.time() + 5
        while self.d.running and time.time() < end:
            time.sleep(0.02)
        self.assertFalse(self.d.running); self.assertTrue(self.chips[0].closed)

    def test_no_fm_hardware(self):
        self.broken = "this phone's radio chip offers no FM channel"
        s, f = self.client(); self.say(s, cmd="on")
        self.say(s, cmd="tune", khz=98500); self.say(s, cmd="scan"); time.sleep(0.2)
        g = self.client()[1]  # a newcomer gets the state after all of that
        self.assertIn("no FM channel", json.loads(g.readline())["error"])

    def test_one_client_leaving_keeps_the_other(self):
        a, fa = self.client(); b, fb = self.client()
        self.say(a, cmd="on"); self.until(fb, lambda x: x["on"])
        fa.close(); a.close()
        self.say(b, cmd="tune", khz=98500)
        self.assertTrue(self.until(fb, lambda x: x["khz"] == 98500)["on"])


if __name__ == "__main__":
    unittest.main()
