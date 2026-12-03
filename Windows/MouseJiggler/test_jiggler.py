"""Windows gerektirmeyen mantik testleri: python -m unittest"""
import ctypes
import json
import os
import tempfile
import unittest

import jiggler


class FakeSystem:
    def __init__(self, idle=0.0):
        self.idle = idle
        self.jiggles = 0
        self.awake_calls = []

    def idle_seconds(self):
        return self.idle

    def jiggle(self):
        self.jiggles += 1
        self.idle = 0.0  # gercekte de oynatma bosta kalma suresini sifirlar

    def set_keep_awake(self, enabled):
        self.awake_calls.append(enabled)


def make(settings=None, idle=0.0):
    s = dict(jiggler.DEFAULT_SETTINGS, **(settings or {}))
    fake = FakeSystem(idle)
    return jiggler.Jiggler(s, fake.idle_seconds, fake.jiggle, fake.set_keep_awake), fake, s


class TickTests(unittest.TestCase):
    def test_jiggles_only_after_interval(self):
        j, fake, _ = make({"interval": 60}, idle=59)
        j.tick(None)
        self.assertEqual(fake.jiggles, 0)
        fake.idle = 60
        j.tick(True)
        self.assertEqual(fake.jiggles, 1)

    def test_paused_does_nothing_and_releases_awake(self):
        j, fake, _ = make({"active": False}, idle=999)
        j.tick(None)
        self.assertEqual(fake.jiggles, 0)
        self.assertEqual(fake.awake_calls, [False])

    def test_keep_awake_only_changes_on_transition(self):
        j, fake, s = make(idle=0)
        state = j.tick(None)
        state = j.tick(state)
        self.assertEqual(fake.awake_calls, [True])
        s["keep_display_on"] = False
        j.tick(state)
        self.assertEqual(fake.awake_calls, [True, False])

    def test_run_releases_awake_on_stop(self):
        j, fake, _ = make(idle=0)
        j.check_every = 0.01
        j.start()
        j.stop()
        self.assertEqual(fake.awake_calls[-1], False)


class SettingsTests(unittest.TestCase):
    def test_roundtrip_and_sanitize(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x", "settings.json")
            self.assertEqual(jiggler.load_settings(path), jiggler.DEFAULT_SETTINGS)
            jiggler.save_settings(dict(jiggler.DEFAULT_SETTINGS, interval=300, active=False), path)
            loaded = jiggler.load_settings(path)
            self.assertEqual((loaded["interval"], loaded["active"]), (300, False))
            with open(path, "w") as f:
                json.dump({"interval": 7, "active": "yes"}, f)
            loaded = jiggler.load_settings(path)
            self.assertEqual((loaded["interval"], loaded["active"]), (60, True))

    def test_corrupt_file_falls_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "settings.json")
            with open(path, "w") as f:
                f.write("{bozuk")
            self.assertEqual(jiggler.load_settings(path), jiggler.DEFAULT_SETTINGS)


class StructTests(unittest.TestCase):
    @unittest.skipUnless(ctypes.sizeof(ctypes.c_void_p) == 8, "64-bit")
    def test_input_struct_matches_win64_size(self):
        # Windows x64'te sizeof(INPUT) == 40; yanlis olursa SendInput sessizce basarisiz olur.
        self.assertEqual(ctypes.sizeof(jiggler.INPUT), 40)


@unittest.skipUnless(os.name == "nt", "yalnizca Windows")
class Win32SmokeTests(unittest.TestCase):
    """Gercek Windows API cagrilari hata vermeden calisiyor mu?"""

    def test_api_calls(self):
        win = jiggler.Win32()
        self.assertGreaterEqual(win.idle_seconds(), 0)
        win.set_keep_awake(True)
        win.set_keep_awake(False)
        win.jiggle()


class MiscTests(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(jiggler.interval_label(30), "30 saniye")
        self.assertEqual(jiggler.interval_label(120), "2 dakika")

    def test_icon_renders(self):
        self.assertEqual(jiggler.make_icon_image(True).size, (64, 64))


if __name__ == "__main__":
    unittest.main()
