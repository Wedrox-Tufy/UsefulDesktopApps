import json

import pytest

from clipboard_manager.core.models import ClipboardSnapshot, SourceApp, TextContent
from clipboard_manager.core.osinfo import MACOS, WINDOWS
from clipboard_manager.core.paths import AppPaths
from clipboard_manager.core.privacy import CapturePolicy
from clipboard_manager.core.settings import Settings, SettingsStore


class TestSettings:
    def test_platform_defaults(self):
        win = Settings.defaults(WINDOWS)
        mac = Settings.defaults(MACOS)
        assert win.hotkey == "ctrl+shift+v"
        assert win.max_entries == mac.max_entries == 25
        assert mac.hotkey == "ctrl+super+v"
        assert "KeePass.exe" in win.excluded_apps
        assert "com.1password.1password" in mac.excluded_apps

    def test_from_dict_validates_and_clamps(self):
        s = Settings.from_dict(
            {
                "max_entries": 2,
                "retention_days": 99999,
                "theme": "neon",
                "hotkey": "not a hotkey",
                "launch_at_login": "yes",  # yanlış tür -> varsayılan
                "paste_on_select": False,
                "excluded_apps": ["A.exe", "a.exe", "  ", 42, "B.exe"],
                "unknown": 1,
            },
            WINDOWS,
        )
        assert s.max_entries == 5
        assert s.retention_days == 3650
        assert s.theme == "system"
        assert s.hotkey == "ctrl+shift+v"
        assert s.launch_at_login is False
        assert s.paste_on_select is False
        assert s.excluded_apps == ["A.exe", "B.exe"]

    def test_bool_is_not_accepted_as_int(self):
        assert Settings.from_dict({"max_entries": True}, WINDOWS).max_entries == 25

    def test_old_large_limit_is_capped_at_25(self):
        # Önceki sürümlerden kalan (ör. 500) değerler en fazla 25'e indirilir.
        assert Settings.from_dict({"max_entries": 500}, WINDOWS).max_entries == 25
        assert Settings.from_dict({"max_entries": 12}, MACOS).max_entries == 12

    def test_non_dict_gives_defaults(self):
        assert Settings.from_dict([1, 2], MACOS) == Settings.defaults(MACOS)


class TestSettingsStore:
    def test_roundtrip(self, tmp_path):
        store = SettingsStore(tmp_path / "sub" / "settings.json", WINDOWS)
        s = Settings.defaults(WINDOWS)
        s.max_entries = 20
        s.theme = "dark"
        store.save(s)
        assert store.load() == s
        assert json.loads((tmp_path / "sub" / "settings.json").read_text("utf-8"))["version"] == 1
        assert not list((tmp_path / "sub").glob("*.tmp"))

    def test_missing_or_corrupt_file_gives_defaults(self, tmp_path):
        store = SettingsStore(tmp_path / "settings.json", MACOS)
        assert store.load() == Settings.defaults(MACOS)
        (tmp_path / "settings.json").write_text("{bozuk", "utf-8")
        assert store.load() == Settings.defaults(MACOS)


class TestPaths:
    def test_per_os_locations(self, tmp_path):
        home = tmp_path
        assert AppPaths.resolve("X", WINDOWS, env={"APPDATA": "C:/AppData"}, home=home).data_dir.as_posix() == "C:/AppData/X"
        assert AppPaths.resolve("X", MACOS, env={}, home=home).data_dir == home / "Library/Application Support/X"
        assert AppPaths.resolve("X", "other", env={}, home=home).data_dir == home / ".local/share/X"

    def test_override(self, tmp_path):
        assert AppPaths.resolve("X", WINDOWS, override=str(tmp_path)).data_dir == tmp_path
        assert AppPaths.resolve("X", WINDOWS, env={"CLIPBOARD_MANAGER_DATA_DIR": str(tmp_path)}).data_dir == tmp_path


class TestCapturePolicy:
    @pytest.fixture
    def setup(self, clock):
        settings = Settings.defaults(WINDOWS)
        return CapturePolicy(lambda: settings, clock), settings

    def snap(self, text="secret?", **kw):
        return ClipboardSnapshot((TextContent(text),), **kw)

    def test_records_normal_text(self, setup):
        policy, _ = setup
        decision = policy.evaluate(self.snap("hello", source=SourceApp("chrome.exe")))
        assert decision.record and decision.content == TextContent("hello")

    def test_sensitive_and_transient(self, setup):
        policy, settings = setup
        assert policy.evaluate(self.snap(sensitive=True)).reason == "sensitive"
        assert policy.evaluate(self.snap(transient=True)).reason == "transient"
        settings.ignore_sensitive = False
        assert policy.evaluate(self.snap(sensitive=True)).record
        assert not policy.evaluate(self.snap(transient=True)).record  # geçici içerik her zaman atlanır

    def test_excluded_app(self, setup):
        policy, settings = setup
        assert policy.evaluate(self.snap(source=SourceApp("KeePass.exe"))).reason == "excluded_app"
        settings.excluded_apps.append("slack")
        assert policy.evaluate(self.snap(source=SourceApp("Slack.exe"))).reason == "excluded_app"

    def test_empty_unsupported_and_too_large(self, setup):
        policy, settings = setup
        assert policy.evaluate(self.snap("   ")).reason == "empty"
        assert policy.evaluate(ClipboardSnapshot()).reason == "unsupported"
        settings.max_item_kb = 1
        assert policy.evaluate(self.snap("x" * 1025)).reason == "too_large"
        assert policy.evaluate(self.snap("x" * 1024)).record

    def test_pause_indefinitely_and_timed(self, setup, clock):
        policy, settings = setup
        settings.tracking_paused = True
        assert policy.paused and policy.evaluate(self.snap()).reason == "paused"
        settings.tracking_paused = False
        policy.pause_for(60)
        assert policy.paused and policy.paused_until == clock.now + 60
        clock.advance(61)
        assert not policy.paused and policy.paused_until is None
