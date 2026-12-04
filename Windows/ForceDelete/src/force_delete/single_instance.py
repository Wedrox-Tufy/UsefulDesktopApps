"""Tek pencere: Gezgin'de birden çok öğe seçilip sağ tıklanınca Windows her öğe için ayrı bir süreç başlatır.
İlk süreç bir adlandırılmış kanal (named pipe) açıp pencereyi gösterir; sonrakiler yollarını ona gönderip çıkar.
"""

from __future__ import annotations

import getpass
import hashlib
import sys
import threading
import time
from collections.abc import Callable
from multiprocessing.connection import Client, Listener

from . import APP_NAME

_AUTHKEY = b"ForceDelete-single-instance-v1"


def _address(name: str) -> tuple[str, str]:
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001
        user = "user"
    tag = hashlib.sha1(f"{name}|{user}".encode()).hexdigest()[:16]
    if sys.platform == "win32":
        return rf"\\.\pipe\{name}-{tag}", "AF_PIPE"
    return f"\0{name}-{tag}", "AF_UNIX"  # Linux soyut soket adı (yalnızca geliştirme/test)


class InstanceServer:
    """İlk süreçte çalışan dinleyici. ``on_paths`` arka plan iş parçacığından çağrılır."""

    def __init__(self, listener: Listener):
        self._listener = listener
        self._thread: threading.Thread | None = None
        self._closed = False

    @classmethod
    def try_start(cls, name: str = APP_NAME) -> InstanceServer | None:
        address, family = _address(name)
        try:
            return cls(Listener(address, family=family, authkey=_AUTHKEY))
        except OSError:
            return None  # başka bir süreç zaten dinliyor

    def serve(self, on_paths: Callable[[list[str]], None]) -> None:
        def loop():
            while True:
                try:
                    conn = self._listener.accept()
                except Exception:  # noqa: BLE001 - kapatıldı ya da el sıkışma başarısız
                    if self._closed:
                        return
                    continue
                try:
                    message = conn.recv()
                    if isinstance(message, list) and all(isinstance(p, str) for p in message):
                        on_paths(message)
                        conn.send("ok")
                except Exception:  # noqa: BLE001
                    pass
                finally:
                    conn.close()

        self._thread = threading.Thread(target=loop, name="single-instance", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._closed = True
        try:
            self._listener.close()
        except Exception:  # noqa: BLE001
            pass


def send_to_running(paths: list[str], name: str = APP_NAME, attempts: int = 3) -> bool:
    """Yolları çalışan pencereye gönderir. Çalışan pencere yoksa ``False``."""
    address, family = _address(name)
    if sys.platform == "win32":
        try:
            from .core import win32

            win32.AllowSetForegroundWindow(win32.ASFW_ANY)  # pencere öne gelebilsin
        except Exception:  # noqa: BLE001
            pass
    for attempt in range(attempts):
        try:
            conn = Client(address, family=family, authkey=_AUTHKEY)
        except OSError:
            time.sleep(0.2 * (attempt + 1))
            continue
        try:
            conn.send(list(paths))
            if conn.poll(5) and conn.recv() == "ok":
                return True
        except (OSError, EOFError):
            pass
        finally:
            conn.close()
    return False
