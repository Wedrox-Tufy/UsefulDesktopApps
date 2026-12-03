"""
Mouse Jiggler - Windows sistem tepsisi uygulaması.

- Bilgisayar belirlenen süre boyunca boştaysa fareyi 1 piksel oynatıp geri getirir,
  böylece bilgisayar boşta kalmış sayılmaz.
- İstenirse ekranın kapanmasını ve bilgisayarın uyumasını engeller.
- Fareyi/klavyeyi sen kullanırken hiçbir şey yapmaz.
- Ayarlar %APPDATA%\\MouseJiggler\\settings.json dosyasında saklanır.
"""

import ctypes
import json
import os
import sys
import threading
from ctypes import wintypes

APP_NAME = "MouseJiggler"
INTERVAL_CHOICES = [30, 60, 120, 300]  # saniye
CHECK_EVERY = 2  # bosta kalma suresini kac saniyede bir kontrol edelim

DEFAULT_SETTINGS = {
    "active": True,
    "interval": 60,
    "keep_display_on": True,
    "start_with_windows": False,
}


# --------------------------------------------------------------------------- #
# Win32 API
# --------------------------------------------------------------------------- #

INPUT_MOUSE = 0
MOUSEEVENTF_MOVE = 0x0001

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002

ERROR_ALREADY_EXISTS = 183
MB_ICONINFORMATION = 0x40


# Not: Windows'ta LONG/DWORD 32 bittir; sabit genislikli tipler bunu her platformda garanti eder.
class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_int32),
        ("dy", ctypes.c_int32),
        ("mouseData", ctypes.c_uint32),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_uint16),
        ("wScan", ctypes.c_uint16),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", ctypes.c_uint32),
        ("wParamL", ctypes.c_uint16),
        ("wParamH", ctypes.c_uint16),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("u", _INPUTUNION)]


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("dwTime", ctypes.c_uint32)]


class Win32:
    """Kullandigimiz birkac Windows API cagrisinin ince bir sarmalayicisi."""

    def __init__(self):
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        self.user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
        self.user32.SendInput.restype = wintypes.UINT
        self.user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
        self.user32.GetLastInputInfo.restype = wintypes.BOOL
        self.user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
        self.kernel32.GetTickCount.restype = wintypes.DWORD
        self.kernel32.SetThreadExecutionState.argtypes = [wintypes.DWORD]
        self.kernel32.SetThreadExecutionState.restype = wintypes.DWORD
        self.kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self.kernel32.CreateMutexW.restype = wintypes.HANDLE

    def idle_seconds(self):
        """Son klavye/fare hareketinden bu yana gecen sure (saniye)."""
        info = LASTINPUTINFO(cbSize=ctypes.sizeof(LASTINPUTINFO))
        if not self.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        # GetTickCount ~49 gunde bir basa sarar; farki 32 bit icinde hesapla.
        elapsed_ms = (self.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF
        return elapsed_ms / 1000.0

    def jiggle(self):
        """Fareyi 1 piksel saga, sonra geri oynat. Gozle fark edilmez."""
        moves = (INPUT * 2)()
        for i, dx in enumerate((1, -1)):
            moves[i].type = INPUT_MOUSE
            moves[i].u.mi = MOUSEINPUT(dx=dx, dy=0, mouseData=0, dwFlags=MOUSEEVENTF_MOVE, time=0, dwExtraInfo=0)
        self.user32.SendInput(2, moves, ctypes.sizeof(INPUT))

    def set_keep_awake(self, enabled):
        """Ekranin kapanmasini/uykuyu engelle ya da serbest birak.
        Not: Bu ayar cagiran thread'e baglidir, bu yuzden hep ayni thread'den cagrilmali."""
        flags = ES_CONTINUOUS
        if enabled:
            flags |= ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
        self.kernel32.SetThreadExecutionState(flags)

    def acquire_single_instance(self, name):
        """Uygulama zaten aciksa False dondurur."""
        self._mutex = self.kernel32.CreateMutexW(None, False, name)
        return ctypes.get_last_error() != ERROR_ALREADY_EXISTS

    def message_box(self, text, title=APP_NAME):
        self.user32.MessageBoxW(None, text, title, MB_ICONINFORMATION)


# --------------------------------------------------------------------------- #
# Ayarlar ve "Windows ile başlat"
# --------------------------------------------------------------------------- #

def settings_path():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, APP_NAME, "settings.json")


def load_settings(path=None):
    path = path or settings_path()
    settings = dict(DEFAULT_SETTINGS)
    try:
        with open(path, encoding="utf-8") as f:
            stored = json.load(f)
        for key, default in DEFAULT_SETTINGS.items():
            if isinstance(stored.get(key), type(default)):
                settings[key] = stored[key]
    except (OSError, ValueError):
        pass
    if settings["interval"] not in INTERVAL_CHOICES:
        settings["interval"] = DEFAULT_SETTINGS["interval"]
    return settings


def save_settings(settings, path=None):
    path = path or settings_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
    except OSError:
        pass  # ayar kaydedilemezse uygulama yine de calismaya devam etsin


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def startup_command():
    if getattr(sys, "frozen", False):  # PyInstaller ile paketlenmis .exe
        return f'"{sys.executable}"'
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pythonw):
        pythonw = sys.executable
    return f'"{pythonw}" "{os.path.abspath(__file__)}"'


def is_startup_enabled():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, APP_NAME)
        return True
    except OSError:
        return False


def set_startup(enabled):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass


# --------------------------------------------------------------------------- #
# Asil is: arka planda calisan dongu
# --------------------------------------------------------------------------- #

class Jiggler:
    def __init__(self, settings, idle_seconds, jiggle, set_keep_awake, check_every=CHECK_EVERY):
        self.settings = settings
        self.idle_seconds = idle_seconds
        self.jiggle = jiggle
        self.set_keep_awake = set_keep_awake
        self.check_every = check_every
        self._stop = threading.Event()
        self._thread = None

    def tick(self, state):
        """Dongunun tek adimi. state: son uygulanan 'uyanik tut' durumu."""
        want_awake = self.settings["active"] and self.settings["keep_display_on"]
        if want_awake != state:
            self.set_keep_awake(want_awake)
            state = want_awake
        if self.settings["active"] and self.idle_seconds() >= self.settings["interval"]:
            self.jiggle()
        return state

    def run(self):
        state = None
        try:
            while not self._stop.is_set():
                state = self.tick(state)
                self._stop.wait(self.check_every)
        finally:
            self.set_keep_awake(False)

    def start(self):
        self._thread = threading.Thread(target=self.run, name="jiggler", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)


# --------------------------------------------------------------------------- #
# Sistem tepsisi arayuzu
# --------------------------------------------------------------------------- #

def interval_label(seconds):
    return f"{seconds} saniye" if seconds < 60 else f"{seconds // 60} dakika"


def make_icon_image(active):
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    color = (46, 182, 125) if active else (150, 150, 150)
    draw.rounded_rectangle((16, 4, 48, 60), radius=16, fill=color)  # fare govdesi
    draw.line((32, 6, 32, 26), fill=(255, 255, 255), width=3)  # tus cizgisi
    return img


def run_tray(win, settings):
    import pystray

    jiggler = Jiggler(settings, win.idle_seconds, win.jiggle, win.set_keep_awake)

    def refresh(icon):
        icon.icon = make_icon_image(settings["active"])
        status = f"Aktif - {interval_label(settings['interval'])}" if settings["active"] else "Duraklatıldı"
        icon.title = f"Mouse Jiggler ({status})"
        icon.update_menu()
        save_settings(settings)

    def toggle_active(icon, item):
        settings["active"] = not settings["active"]
        refresh(icon)

    def toggle_display(icon, item):
        settings["keep_display_on"] = not settings["keep_display_on"]
        refresh(icon)

    def toggle_startup(icon, item):
        wanted = not settings["start_with_windows"]
        try:
            set_startup(wanted)
            settings["start_with_windows"] = wanted
        except OSError as exc:
            win.message_box(f"Başlangıç ayarı değiştirilemedi:\n{exc}")
        refresh(icon)

    def interval_action(seconds):
        def action(icon, item):
            settings["interval"] = seconds
            refresh(icon)
        return action

    def interval_checked(seconds):
        return lambda item: settings["interval"] == seconds

    def quit_app(icon, item):
        jiggler.stop()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Aktif", toggle_active, checked=lambda item: settings["active"], default=True),
        pystray.MenuItem(
            "Boşta kalınca oynat",
            pystray.Menu(*[
                pystray.MenuItem(interval_label(s), interval_action(s), checked=interval_checked(s), radio=True)
                for s in INTERVAL_CHOICES
            ]),
        ),
        pystray.MenuItem("Ekranı açık tut", toggle_display, checked=lambda item: settings["keep_display_on"]),
        pystray.MenuItem("Windows ile başlat", toggle_startup, checked=lambda item: settings["start_with_windows"]),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Çıkış", quit_app),
    )

    icon = pystray.Icon(APP_NAME, make_icon_image(settings["active"]), "Mouse Jiggler", menu)

    def setup(icon):
        icon.visible = True
        refresh(icon)
        jiggler.start()

    icon.run(setup=setup)


def main():
    if sys.platform != "win32":
        sys.exit("Bu uygulama yalnızca Windows'ta çalışır.")

    win = Win32()
    if not win.acquire_single_instance(f"Local\\{APP_NAME}_single_instance"):
        win.message_box("Mouse Jiggler zaten çalışıyor. Sistem tepsisine (saat yanındaki ^ okuna) bak.")
        return

    settings = load_settings()
    settings["start_with_windows"] = is_startup_enabled()  # gercek durum kayit defterinde
    if settings["start_with_windows"]:
        set_startup(True)  # .exe tasindiysa yolu guncelle
    run_tray(win, settings)


if __name__ == "__main__":
    main()
