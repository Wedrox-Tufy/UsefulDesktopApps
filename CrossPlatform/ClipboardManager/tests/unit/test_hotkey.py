import pytest

from clipboard_manager.core.hotkey import (
    ERROR,
    VALID_KEYS,
    WARNING,
    Hotkey,
    HotkeyParseError,
    check_hotkey,
    default_hotkey,
    has_errors,
)
from clipboard_manager.core.osinfo import MACOS, WINDOWS
from clipboard_manager.platform.macos import keymap as mac_keymap
from clipboard_manager.platform.windows import keymap as win_keymap


class TestParse:
    def test_aliases_and_canonical_order(self):
        assert Hotkey.parse("Shift + Control + V").to_string() == "ctrl+shift+v"
        assert Hotkey.parse("cmd+option+k") == Hotkey.parse("super+alt+k")
        assert Hotkey.parse("⌃⌘V".replace("⌃", "⌃+").replace("⌘", "⌘+")).to_string() == "ctrl+super+v"
        assert Hotkey.parse("ctrl+pgdn").key == "pagedown"

    @pytest.mark.parametrize("text", ["", "ctrl+", "ctrl+shift", "hyper+v", "ctrl+ü", "ctrl++"])
    def test_invalid(self, text):
        with pytest.raises(HotkeyParseError):
            Hotkey.parse(text)

    def test_roundtrip(self):
        for key in VALID_KEYS:
            hk = Hotkey.of(key, "ctrl", "alt")
            assert Hotkey.parse(hk.to_string()) == hk


class TestDisplay:
    def test_windows(self):
        assert Hotkey.parse("ctrl+shift+v").display(WINDOWS) == "Ctrl+Shift+V"
        assert Hotkey.parse("super+alt+space").display(WINDOWS) == "Alt+Win+Space"

    def test_macos_uses_symbols_in_apple_order(self):
        assert Hotkey.parse("super+ctrl+v").display(MACOS) == "⌃⌘V"
        assert Hotkey.parse("shift+alt+super+c").display(MACOS) == "⌥⇧⌘C"


class TestDefaults:
    def test_windows_default_is_ctrl_shift_v(self):
        assert default_hotkey(WINDOWS).to_string() == "ctrl+shift+v"

    def test_macos_default_avoids_common_shortcuts(self):
        hk = default_hotkey(MACOS)
        assert hk.to_string() == "ctrl+super+v"
        assert hk != Hotkey.parse("super+shift+v")

    @pytest.mark.parametrize("os_name", [WINDOWS, MACOS])
    def test_defaults_pass_validation(self, os_name):
        assert check_hotkey(default_hotkey(os_name), os_name) == []


class TestCheck:
    def test_requires_modifier(self):
        assert has_errors(check_hotkey(Hotkey.parse("v"), WINDOWS))
        assert has_errors(check_hotkey(Hotkey.parse("shift+v"), WINDOWS))

    def test_function_key_alone_is_only_warning(self):
        issues = check_hotkey(Hotkey.parse("f9"), WINDOWS)
        assert [i.level for i in issues] == [WARNING]

    @pytest.mark.parametrize("spec", ["super+v", "alt+tab", "ctrl+alt+delete"])
    def test_windows_reserved(self, spec):
        assert has_errors(check_hotkey(Hotkey.parse(spec), WINDOWS))

    @pytest.mark.parametrize("spec", ["super+space", "super+shift+4", "ctrl+super+q"])
    def test_macos_reserved(self, spec):
        assert has_errors(check_hotkey(Hotkey.parse(spec), MACOS))

    def test_common_app_shortcuts_rejected_per_platform(self):
        assert has_errors(check_hotkey(Hotkey.parse("ctrl+c"), WINDOWS))
        assert has_errors(check_hotkey(Hotkey.parse("super+v"), MACOS))
        # Windows'taki Ctrl+V, macOS'ta ⌃V olur ve yaygın değildir.
        assert not has_errors(check_hotkey(Hotkey.parse("ctrl+v"), MACOS))

    def test_mac_paste_match_style_warning(self):
        issues = check_hotkey(Hotkey.parse("super+shift+v"), MACOS)
        assert issues and issues[0].level == WARNING and not has_errors(issues)

    def test_error_level_constant(self):
        assert ERROR == "error"


class TestKeymaps:
    def test_every_supported_key_has_native_code_on_both_platforms(self):
        assert set(win_keymap.VK_CODES) == set(VALID_KEYS)
        assert set(mac_keymap.KEY_CODES) == set(VALID_KEYS)

    def test_native_codes_are_unique(self):
        assert len(set(win_keymap.VK_CODES.values())) == len(win_keymap.VK_CODES)
        assert len(set(mac_keymap.KEY_CODES.values())) == len(mac_keymap.KEY_CODES)

    def test_windows_to_native(self):
        mods, vk = win_keymap.to_native(Hotkey.parse("ctrl+shift+v"))
        assert mods == win_keymap.MOD_CONTROL | win_keymap.MOD_SHIFT
        assert vk == 0x56

    def test_macos_to_native(self):
        mods, code = mac_keymap.to_native(Hotkey.parse("ctrl+super+v"))
        assert mods == mac_keymap.CONTROL_KEY | mac_keymap.CMD_KEY
        assert code == 0x09
