"""Gezgin sağ tık menüsüne "Kilidi aç ve sil" komutunu ekler/kaldırır.

Kayıt yalnızca geçerli kullanıcının ``HKEY_CURRENT_USER\\Software\\Classes`` anahtarına yazılır; yönetici izni
gerekmez. Windows 11'de komut klasik menüde, yani *Daha fazla seçenek göster* altında (ya da Shift + sağ tık)
görünür. Yeni kısa menüye girmek imzalı bir MSIX paketi gerektirir.
"""

from __future__ import annotations

from .. import APP_NAME, MENU_TEXT
from . import paths

DEFAULT_CLASSES_KEY = r"Software\Classes"
TARGETS = (r"*\shell", r"Directory\shell")


def _verb_keys(classes_key: str) -> list[str]:
    return [f"{classes_key}\\{target}\\{APP_NAME}" for target in TARGETS]


def build_command(command: list[str]) -> str:
    # Her parça tırnak içinde: Windows yollarında tırnak olamayacağı için kaçış gerekmez.
    return " ".join(f'"{part}"' for part in command) + ' "%1"'


def register(command: list[str], icon: str | None = None, classes_key: str = DEFAULT_CLASSES_KEY) -> None:
    import winreg

    for key_path in _verb_keys(classes_key):
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key, None, 0, winreg.REG_SZ, MENU_TEXT)
            # Çok sayıda öğe seçiliyken de görünsün (varsayılan sınır 15 öğe).
            winreg.SetValueEx(key, "MultiSelectModel", 0, winreg.REG_SZ, "Player")
            if icon:
                winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, icon)
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path + r"\command", 0, winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key, None, 0, winreg.REG_SZ, build_command(command))
    _notify_shell()


def _delete_tree(root, key_path: str) -> None:
    import winreg

    try:
        with winreg.OpenKey(root, key_path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
            while True:
                try:
                    child = winreg.EnumKey(key, 0)
                except OSError:
                    break
                _delete_tree(root, key_path + "\\" + child)
        winreg.DeleteKey(root, key_path)
    except FileNotFoundError:
        pass


def unregister(classes_key: str = DEFAULT_CLASSES_KEY) -> None:
    import winreg

    for key_path in _verb_keys(classes_key):
        _delete_tree(winreg.HKEY_CURRENT_USER, key_path)
    _notify_shell()


def registered_command(classes_key: str = DEFAULT_CLASSES_KEY) -> str | None:
    """Kayıtlı komut satırı; kayıtlı değilse ``None``."""
    if not paths.IS_WINDOWS:
        return None
    import winreg

    try:
        commands = []
        for key_path in _verb_keys(classes_key):
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path + r"\command") as key:
                commands.append(winreg.QueryValueEx(key, None)[0])
        return commands[0]
    except OSError:
        return None


def is_registered(command: list[str] | None = None, classes_key: str = DEFAULT_CLASSES_KEY) -> bool:
    """Kayıtlı mı? ``command`` verilirse kaydın bu komutu çalıştırdığı da doğrulanır (taşınmış kurulum)."""
    current = registered_command(classes_key)
    if current is None:
        return False
    return command is None or current.lower() == build_command(command).lower()


def _notify_shell() -> None:
    from . import win32

    win32.SHChangeNotify(win32.SHCNE_ASSOCCHANGED, win32.SHCNF_IDLIST, None, None)
