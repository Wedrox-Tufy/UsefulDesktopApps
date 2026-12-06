"""Windows gerektirmeyen mantik testleri: python -m unittest"""
import ctypes
import io
import json
import os
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import jiggler
import updater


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


# --------------------------------------------------------------------------- #
# Otomatik güncelleme
# --------------------------------------------------------------------------- #

MANIFEST = updater.Manifest("mouse-jiggler", "1.0.1", "https://example.invalid/releases/1.0.1", {})


class FakeUpdater:
    def __init__(self, on_event):
        self.on_event = on_event
        self.asset_kind = "windows-exe"
        self.checks = []
        self.installed = []
        self.notice = ""

    def check(self, manual=False):
        self.checks.append(manual)

    def take_notice(self):
        return self.notice

    def mark_installed(self, version):
        self.installed.append(version)

    def emit(self, kind, **kw):
        self.on_event(updater.UpdateEvent(kind, **kw))


def make_auto(settings=None, installer_error=None):
    s = dict(jiggler.DEFAULT_SETTINGS, **(settings or {}))
    log = {"notes": [], "quit": 0, "installs": [], "menu": 0}

    def installer(file):
        if installer_error:
            raise installer_error
        log["installs"].append(file)

    def quit_app():
        log["quit"] += 1

    holder = {}

    def factory(on_event):
        holder["u"] = FakeUpdater(on_event)
        return holder["u"]

    auto = jiggler.AutoUpdate(s, log["notes"].append, quit_app, lambda: log.__setitem__("menu", log["menu"] + 1),
                              updater_factory=factory, installer=installer)
    return auto, holder["u"], s, log


class FakeWin:
    def __init__(self, calls):
        self.calls = calls

    def acquire_single_instance(self, name):
        self.calls.append("acquire")
        return True

    def message_box(self, text):
        self.calls.append("box")


class UpdateTests(unittest.TestCase):
    def test_version_defined(self):
        self.assertRegex(jiggler.__version__, r"^\d+\.\d+\.\d+$")
        self.assertEqual(jiggler.__version__, "1.0.0")

    def test_settings_auto_update_default_true(self):
        self.assertIs(jiggler.DEFAULT_SETTINGS["auto_update"], True)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "settings.json")
            self.assertIs(jiggler.load_settings(path)["auto_update"], True)
            jiggler.save_settings(dict(jiggler.DEFAULT_SETTINGS, auto_update=False), path)
            self.assertIs(jiggler.load_settings(path)["auto_update"], False)

    def test_after_update_waits_before_single_instance(self):
        calls = []
        jiggler.main(["--after-update", "4321"], platform="win32", win_factory=lambda: FakeWin(calls),
                     finish_update=lambda exe, pid: calls.append(("finish", pid)),
                     tray=lambda win, settings: calls.append("tray"), settings_loader=dict)
        self.assertEqual(calls, [("finish", 4321), "acquire", "tray"])

    def test_plain_start_does_not_finish_update(self):
        calls = []
        jiggler.main([], platform="win32", win_factory=lambda: FakeWin(calls),
                     finish_update=lambda exe, pid: calls.append("finish"),
                     tray=lambda win, settings: calls.append("tray"), settings_loader=dict)
        self.assertEqual(calls, ["acquire", "tray"])

    def test_version_flag(self):
        out = io.StringIO()
        with redirect_stdout(out):
            jiggler.main(["--version"], platform="win32", win_factory=lambda: self.fail("pencere açılmamalı"))
        self.assertEqual(out.getvalue().strip(), f"MouseJiggler {jiggler.__version__}")

    def test_ready_installs_and_quits(self):
        auto, up, _, log = make_auto()
        up.emit("ready", manifest=MANIFEST, file=Path("MouseJiggler-1.0.1-windows.exe"))
        self.assertEqual(log["installs"], [Path("MouseJiggler-1.0.1-windows.exe")])
        self.assertEqual(up.installed, ["1.0.1"])
        self.assertEqual(log["quit"], 1)

    def test_install_failure_offers_manual_update(self):
        auto, up, _, log = make_auto(installer_error=updater.UpdateError("Yeni sürüm yerine konamadı"))
        up.emit("ready", manifest=MANIFEST, file=Path("x.exe"))
        self.assertEqual(log["quit"], 0)
        self.assertTrue(any("yerine konamadı" in n for n in log["notes"]))
        self.assertEqual(auto.offer_label(), "Güncelle (v1.0.1)")

    def test_manual_event_offers_release_page_once(self):
        auto, up, _, log = make_auto()
        self.assertIsNone(auto.offer_label())
        up.emit("manual", manifest=MANIFEST, message=MANIFEST.notes_url)
        up.emit("manual", manifest=MANIFEST, message=MANIFEST.notes_url)
        self.assertEqual(auto.offer_label(), "Güncelle (v1.0.1)")
        self.assertEqual(len(log["notes"]), 1)
        opened = []
        auto.open_offer(opener=opened.append)
        self.assertEqual(opened, [MANIFEST.notes_url])

    def test_manual_check_reports_and_auto_errors_are_silent(self):
        auto, up, _, log = make_auto()
        auto.tick()
        up.emit("error", message="Güncelleme sunucusuna ulaşılamadı.")
        self.assertEqual(log["notes"], [])
        auto.check(manual=True)
        up.emit("up_to_date", manifest=MANIFEST)
        self.assertTrue(log["notes"] and "güncel" in log["notes"][-1])
        self.assertEqual(up.checks, [False, True])

    def test_tick_respects_auto_update_setting(self):
        auto, up, settings, _ = make_auto({"auto_update": False})
        auto.tick()
        self.assertEqual(up.checks, [])
        auto.toggle_auto()
        self.assertIs(settings["auto_update"], True)
        auto.tick()
        self.assertEqual(up.checks, [False])

    def test_install_onefile_copies_next_to_exe_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            downloads = Path(tmp) / "Yerel Veri" / "updates"
            downloads.mkdir(parents=True)
            new = downloads / "MouseJiggler-1.0.1-windows.exe"
            new.write_bytes(b"v2")
            exe_dir = Path(tmp) / "Araçlar Şahin"
            exe_dir.mkdir()
            exe = exe_dir / "MouseJiggler.exe"
            exe.write_bytes(b"v1")
            calls = []
            jiggler.install_onefile(new, exe, 77, apply=lambda n, c, pid: calls.append((n, c, pid)))
            sibling = exe_dir / "MouseJiggler.exe.new"
            self.assertEqual(calls, [(sibling, exe, 77)])
            self.assertEqual(sibling.read_bytes(), b"v2")

    def test_launcher_pid_is_bootloader_when_frozen(self):
        # PyInstaller tek dosya exe'si iki süreçtir; exe dosyasını tutan başlatıcı (üst süreç) beklenmeli.
        self.assertEqual(jiggler.launcher_pid(frozen=False), os.getpid())
        self.assertEqual(jiggler.launcher_pid(frozen=True), os.getppid())

    def test_create_returns_none_when_not_frozen(self):
        self.assertIsNone(jiggler.AutoUpdate.create(dict(jiggler.DEFAULT_SETTINGS), print, print, print))


if __name__ == "__main__":
    unittest.main()
