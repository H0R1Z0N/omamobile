# SPDX-License-Identifier: GPL-2.0-only
"""The window and its saved stations, with the worst a station can send."""
import os, shutil, socket, subprocess, sys, tempfile, time, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
INSIDE = os.environ.get("OMAFM_WINDOW")


class SavedTest(unittest.TestCase):
    def saved(self, raw):
        from omafm.app import Saved
        path = Path(tempfile.mkdtemp()) / "state.json"
        path.write_bytes(raw)
        return Saved(path)

    def test_a_broken_file_never_stops_the_app(self):
        for raw in (b"", b"{", b"\xff\xfe\0", b"[]", b"5", b"null", b"[" * 100000, b'{"favourites": 5}',
                    b'{"khz": 1e999}', b'{"khz": "x"}', b'{"favourites": [[1]]}'):
            s = self.saved(raw)
            self.assertEqual((s.khz, s.favourites), (0, {}), raw[:20])
            s.favourites[98500] = "MONTREAL"
            s.save()                        # and it is replaced by a good one
            self.assertEqual(type(s)(s.path).favourites, {98500: "MONTREAL"})

    def test_a_broken_entry_goes_and_the_others_stay(self):
        s = self.saved('{"khz": 98500, "favourites": {"x": "A", "98500": "A\\u001b[31m\\u202eB\\n", "88500": "Été"}}'.encode())
        self.assertEqual((s.khz, s.favourites), (98500, {98500: "A[31mB", 88500: "Été"}))


class WindowTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("gtk4-broadwayd") and not INSIDE, "no gtk4-broadwayd to draw on")
    def test_no_text_widens_the_window(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
        number = 100 + os.getpid() % 900
        run = tempfile.mkdtemp()
        env = {**os.environ, "GDK_BACKEND": "broadway", "BROADWAY_DISPLAY": f":{number}", "GSK_RENDERER": "cairo",
               "OMAFM_WINDOW": "1", "XDG_CONFIG_HOME": run, "XDG_RUNTIME_DIR": run}
        screen = subprocess.Popen(["gtk4-broadwayd", "--address", "127.0.0.1", "--port", str(port), f":{number}"],
                                  env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(1)
            done = subprocess.run([sys.executable, __file__], env=env, capture_output=True, text=True, timeout=40)
        finally:
            screen.terminate(); screen.wait(5)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


def inside():
    from omafm import app
    from gi.repository import Adw, Gio, GLib

    class Silent:
        start = lambda self: ""
        stop = lambda self: None
        alive = lambda self: True
    result = []
    gui = Adw.Application(application_id="org.omamobile.RadioTest", flags=Gio.ApplicationFlags.NON_UNIQUE)

    def show(gui):
        saved = app.Saved()
        saved.favourites = {88500: "W" * 64}
        w = app.Window(gui, "/nonexistent", Silent(), saved)
        w.listen = lambda: None
        w.present()

        def fill():
            w.update({"on": True, "low": 87500, "high": 108000, "step": 200, "khz": 98500, "name": "W" * 64,
                      "title": "M" * 64, "artist": "<b>&" * 16, "text": "W" * 64, "kind": "Soft rhythm and blues",
                      "stereo": True, "rssi": -60})
            result.append((w.get_content().measure(0, -1)[0], w.title.get_label(), w.artist.get_label(),
                           w.text.get_visible(), w.saved.favourites[88500]))
            # A name that isn't steady doesn't replace a saved one; a steady one does.
            w.saved.favourites[98500] = "RADIO"
            for steady in (False, True):
                w.update({**w.now, "name": "SONG", "steady": steady})
                result.append(w.saved.favourites[98500])
            gui.quit()
        GLib.timeout_add(300, fill)
    gui.connect("activate", show)
    GLib.timeout_add_seconds(20, gui.quit)
    gui.run([])
    (width, title, artist, text, _), kept, replaced = result
    assert width <= 360, f"the window needs {width}"
    assert (title, artist, text) == ("M" * 64, "<b>&" * 16, False)
    assert (kept, replaced) == ("RADIO", "SONG")


if __name__ == "__main__":
    inside() if INSIDE else unittest.main()
