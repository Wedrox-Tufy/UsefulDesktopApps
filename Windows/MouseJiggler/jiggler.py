"""
Mouse Jiggler - Windows sistem tepsisi uygulaması.

- Bilgisayar belirlenen süre boyunca boştaysa fareyi 1 piksel oynatıp geri getirir,
  böylece bilgisayar boşta kalmış sayılmaz.
- İstenirse ekranın kapanmasını ve bilgisayarın uyumasını engeller.
- Fareyi/klavyeyi sen kullanırken hiçbir şey yapmaz.
- Ayarlar %APPDATA%\\MouseJiggler\\settings.json dosyasında saklanır.
- Güncellemeleri GitHub'dan denetler ve kendini günceller (ayardan kapatılabilir).
"""

import ctypes
import json
import os
import shutil
import sys
import threading
import webbrowser
from ctypes import wintypes
from pathlib import Path

import updater

__version__ = "1.0.0"

APP_NAME = "MouseJiggler"
UPDATE_SLUG = "mouse-jiggler"
UPDATE_FIRST_CHECK = 60  # saniye: açılıştan 1 dk sonra
UPDATE_TICK = 3600  # saatte bir bak; asıl aralığı (24 saat) güncelleyici belirler
INTERVAL_CHOICES = [30, 60, 120, 300]  # saniye
CHECK_EVERY = 2  # bosta kalma suresini kac saniyede bir kontrol edelim

DEFAULT_SETTINGS = {
    "active": True,
    "interval": 60,
    "keep_display_on": True,
    "start_with_windows": False,
    "auto_update": True,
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

# --------------------------------------------------------------------------- #
# Otomatik güncelleme
# --------------------------------------------------------------------------- #

def update_data_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / APP_NAME


def install_onefile(downloaded, current_exe, pid, apply=updater.apply_onefile):
    """İndirilen exe'yi önce çalışan exe'nin yanına (``.new``) kopyalar: farklı sürücüler arasında taşıma
    (os.replace) çalışmaz. Sonra takas edip yeni exe'yi ``--after-update PID`` ile başlatır."""
    current_exe = Path(current_exe)
    sibling = current_exe.with_name(current_exe.name + ".new")
    try:
        shutil.copyfile(downloaded, sibling)
    except OSError as exc:
        raise updater.UpdateError(f"Yeni sürüm kopyalanamadı: {exc}") from exc
    apply(sibling, current_exe, pid)


def launcher_pid(frozen=None):
    """Güncellemeden sonra beklenecek süreç: PyInstaller tek dosya exe'sinde exe dosyasını açık tutan
    başlatıcıdır (uygulamanın üst süreci); kaynaktan çalışırken uygulamanın kendisi."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    return os.getppid() if frozen else os.getpid()


class AutoUpdate:
    """Tepsi uygulamasının güncelleme mantığı; olaylar arka plan iş parçacığından gelir."""

    def __init__(self, settings, notify, quit_app, refresh_menu, *, updater_factory=None, installer=None):
        self.settings = settings
        self.notify = notify
        self.quit_app = quit_app
        self.refresh_menu = refresh_menu
        self.offer = None  # elle kurulacak sürümün manifesti
        self._manual = False
        self._stop = threading.Event()
        self._installer = installer or (lambda file: install_onefile(file, Path(sys.executable), launcher_pid()))
        factory = updater_factory or (lambda on_event: updater.Updater(
            UPDATE_SLUG, __version__, update_data_dir(),
            updater.install_kind(Path(sys.executable), onefile=True), on_event))
        self.updater = factory(self._on_event)

    @classmethod
    def create(cls, settings, notify, quit_app, refresh_menu):
        """Paketlenmiş exe'de güncelleyiciyi kurar; kaynaktan çalışırken ya da kapatılmışsa ``None``."""
        if updater.updates_disabled():
            return None
        return cls(settings, notify, quit_app, refresh_menu)

    def start(self):
        notice = self.updater.take_notice()
        if notice:
            self.notify(f"Mouse Jiggler v{notice} sürümüne güncellendi.")
        if updater.smoke_mode():
            self.check(manual=True)
        threading.Thread(target=self._loop, daemon=True).start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        delay = UPDATE_FIRST_CHECK
        while not self._stop.wait(delay):
            self.tick()
            delay = UPDATE_TICK

    def tick(self):
        if self.settings.get("auto_update", True):
            self.check(manual=False)

    def check(self, manual):
        self._manual = self._manual or manual
        self.updater.check(manual)

    def toggle_auto(self):
        self.settings["auto_update"] = not self.settings.get("auto_update", True)

    def offer_label(self):
        return f"Güncelle (v{self.offer.version})" if self.offer else None

    def open_offer(self, opener=webbrowser.open):
        if self.offer:
            opener(self.offer.notes_url)

    def _on_event(self, event):
        manual = self._manual
        if event.kind in ("up_to_date", "error", "ready", "manual"):
            self._manual = False
        if event.kind == "up_to_date" and manual:
            self.notify(f"Mouse Jiggler güncel (v{__version__}).")
        elif event.kind == "error" and manual:
            self.notify(event.message)
        elif event.kind == "manual":
            self._offer(event.manifest, f"Mouse Jiggler v{event.manifest.version} yayınlandı. "
                                        "Tepsi menüsünden indirebilirsin.")
        elif event.kind == "ready":
            try:
                self.updater.mark_installed(event.manifest.version)
                self._installer(event.file)
            except (updater.UpdateError, OSError) as exc:
                self._offer(event.manifest, f"Güncelleme kurulamadı: {exc}", force=True)
                return
            self.quit_app()  # yeni sürüm bu süreç kapanınca başlar

    def _offer(self, manifest, message, force=False):
        first = self.offer is None or self.offer.version != manifest.version
        self.offer = manifest
        if first or force:
            self.notify(message)
        self.refresh_menu()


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

    def quit_app(icon=None, item=None):
        jiggler.stop()
        if auto:
            auto.stop()
        tray_icon.stop()

    def toggle_auto_update(icon, item):
        auto.toggle_auto()
        refresh(icon)

    auto = AutoUpdate.create(settings, lambda msg: tray_icon.notify(msg, "Mouse Jiggler"), quit_app,
                             lambda: tray_icon.update_menu())
    update_items = []
    if auto:
        update_items = [
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda item: auto.offer_label() or "", lambda icon, item: auto.open_offer(),
                             visible=lambda item: auto.offer is not None),
            pystray.MenuItem("Güncellemeleri denetle…", lambda icon, item: auto.check(manual=True)),
            pystray.MenuItem("Güncellemeleri otomatik denetle", toggle_auto_update,
                             checked=lambda item: settings["auto_update"]),
        ]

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
        *update_items,
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Çıkış", quit_app),
    )

    tray_icon = pystray.Icon(APP_NAME, make_icon_image(settings["active"]), "Mouse Jiggler", menu)

    def setup(icon):
        icon.visible = True
        refresh(icon)
        jiggler.start()
        if auto:
            auto.start()

    tray_icon.run(setup=setup)


def _after_update_pid(argv):
    if "--after-update" in argv:
        i = argv.index("--after-update")
        if i + 1 < len(argv) and argv[i + 1].isdigit():
            return int(argv[i + 1])
    return None


def _load_real_settings():
    settings = load_settings()
    settings["start_with_windows"] = is_startup_enabled()  # gercek durum kayit defterinde
    if settings["start_with_windows"]:
        set_startup(True)  # .exe tasindiysa yolu guncelle
    return settings


def main(argv=None, *, platform=sys.platform, win_factory=None, finish_update=updater.finish_onefile_update,
         tray=None, settings_loader=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--version" in argv:
        if sys.stdout is not None:  # --noconsole ile paketlenince stdout yoktur
            print(f"{APP_NAME} {__version__}")
        return
    if platform != "win32":
        sys.exit("Bu uygulama yalnızca Windows'ta çalışır.")

    # Güncelleme sonrası: eski süreç kapanmadan tek örnek kilidi alınamaz; önce onun çıkmasını bekle.
    pid = _after_update_pid(argv)
    if pid is not None:
        finish_update(Path(sys.executable), pid)

    win = (win_factory or Win32)()
    if not win.acquire_single_instance(f"Local\\{APP_NAME}_single_instance"):
        win.message_box("Mouse Jiggler zaten çalışıyor. Sistem tepsisine (saat yanındaki ^ okuna) bak.")
        return

    settings = (settings_loader or _load_real_settings)()
    (tray or run_tray)(win, settings)


if __name__ == "__main__":
    main()
