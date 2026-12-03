"""Aynı kullanıcı için tek uygulama örneği.

İkinci kez başlatılan örnek, çalışan örneğe "göster" mesajı gönderip kapanır; çalışan örnek de
ayarlar penceresini açar (kullanıcı uygulamanın zaten çalıştığını görür).
"""

from __future__ import annotations

import getpass
import hashlib

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def server_name(app_name: str) -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    digest = hashlib.sha256(user.encode()).hexdigest()[:12]
    return f"{app_name}-{digest}"


class SingleInstance(QObject):
    activated = Signal()

    def __init__(self, app_name: str, parent=None):
        super().__init__(parent)
        self.name = server_name(app_name)
        self._server: QLocalServer | None = None

    def acquire(self) -> bool:
        """Bu örnek birincilse True döner. Değilse çalışan örneği uyarır ve False döner."""
        socket = QLocalSocket()
        socket.connectToServer(self.name)
        if socket.waitForConnected(300):
            socket.write(b"show")
            socket.flush()
            socket.waitForBytesWritten(300)
            socket.disconnectFromServer()
            return False
        QLocalServer.removeServer(self.name)  # önceki çökmeden kalmış olabilir
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._on_connection)
        return self._server.listen(self.name)

    def _on_connection(self) -> None:
        while self._server and self._server.hasPendingConnections():
            conn = self._server.nextPendingConnection()
            conn.disconnected.connect(conn.deleteLater)
            conn.close()
            self.activated.emit()

    def release(self) -> None:
        if self._server:
            self._server.close()
            self._server = None
