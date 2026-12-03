"""İşletim sistemine özgü işlemlerin soyut arayüzleri.

Uygulamanın geri kalanı yalnızca bu arayüzleri bilir. Her platform (``windows``, ``macos``,
geliştirme amaçlı ``generic``) bu sınıfların somut uygulamalarını sağlar.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, Optional

from ..core.hotkey import Hotkey
from ..core.models import ClipboardSnapshot, ClipContent


class ClipboardBackend(ABC):
    @abstractmethod
    def change_count(self) -> int:
        """Pano her değiştiğinde artan sayaç. Ucuz olmalı (sık çağrılır)."""

    @abstractmethod
    def read(self) -> Optional[ClipboardSnapshot]:
        """Panoyu okur. Pano geçici olarak kilitliyse ``None`` döner."""

    @abstractmethod
    def write(self, content: ClipContent) -> int:
        """İçeriği panoya yazar ve yeni değişiklik sayacını döndürür."""


class HotkeyError(Exception):
    """Kısayol kaydedilemedi."""


class HotkeyConflictError(HotkeyError):
    """Kısayol başka bir uygulama tarafından kullanılıyor."""


class HotkeyUnsupportedError(HotkeyError):
    """Bu platformda/ortamda genel kısayol desteklenmiyor."""


class HotkeyBackend(ABC):
    @abstractmethod
    def register(self, hotkey: Hotkey, callback: Callable[[], None]) -> None:
        """Genel (sistem çapında) kısayolu kaydeder; öncekini kaldırır.

        ``callback`` herhangi bir iş parçacığından çağrılabilir. Başarısızlıkta
        ``HotkeyConflictError`` veya ``HotkeyError`` fırlatır ve önceki kısayol kayıtlı kalır.
        """

    @abstractmethod
    def unregister(self) -> None: ...

    def close(self) -> None:
        self.unregister()


class FocusBackend(ABC):
    @abstractmethod
    def capture(self) -> Optional[Any]:
        """Şu an odakta olan pencereyi/uygulamayı temsil eden opak bir değer döndürür."""

    @abstractmethod
    def restore(self, target: Any) -> bool:
        """``capture`` ile alınan pencereyi yeniden öne getirir."""

    @abstractmethod
    def activate_self(self, window_id: int) -> None:
        """Kendi penceremizi öne getirip klavye odağını alır."""


class PasteBackend(ABC):
    @abstractmethod
    def send_paste(self) -> None:
        """Odaktaki uygulamaya Ctrl+V / ⌘V tuş vuruşu gönderir."""


class AutostartBackend(ABC):
    @abstractmethod
    def is_enabled(self) -> bool: ...

    @abstractmethod
    def set_enabled(self, enabled: bool) -> None: ...


class PermissionsBackend(ABC):
    def can_paste(self) -> bool:
        """Otomatik yapıştırma için gereken izin var mı?"""
        return True

    def request_paste_permission(self) -> None:
        """İzin istemini gösterir / ilgili sistem ayarlarını açar."""

    paste_permission_help: str = ""


@dataclass
class PlatformServices:
    os_name: str
    clipboard: ClipboardBackend
    hotkeys: HotkeyBackend
    focus: FocusBackend
    paste: PasteBackend
    autostart: AutostartBackend
    permissions: PermissionsBackend
    prepare_app: Callable[[], None] = lambda: None  # QApplication oluşturulduktan sonra çağrılır

    def close(self) -> None:
        self.hotkeys.close()


class NullFocusBackend(FocusBackend):
    def capture(self) -> Optional[Any]:
        return None

    def restore(self, target: Any) -> bool:
        return False

    def activate_self(self, window_id: int) -> None:
        pass


class NullPasteBackend(PasteBackend):
    def send_paste(self) -> None:
        pass


class NullHotkeyBackend(HotkeyBackend):
    def register(self, hotkey: Hotkey, callback: Callable[[], None]) -> None:
        raise HotkeyUnsupportedError("Bu platformda genel kısayol desteklenmiyor.")

    def unregister(self) -> None:
        pass


class DefaultPermissions(PermissionsBackend):
    pass
