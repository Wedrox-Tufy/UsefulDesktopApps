"""Ayarlar penceresi."""

from __future__ import annotations

import copy
from typing import Callable, Iterable, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.hotkey import Hotkey, HotkeyIssue, check_hotkey, default_hotkey, has_errors
from ..core.models import SourceApp
from ..core.osinfo import MACOS, WINDOWS
from ..core.settings import MAX_ENTRIES_RANGE, Settings
from .hotkey_edit import HotkeyEdit

RETENTION_CHOICES = [(1, "1 gün"), (7, "1 hafta"), (30, "30 gün"), (90, "90 gün"), (365, "1 yıl"), (0, "Süresiz")]
THEME_CHOICES = [("system", "Sistem"), ("light", "Açık"), ("dark", "Koyu")]

ApplyCallback = Callable[[Settings], Optional[str]]


def confirm_clear_history(parent: Optional[QWidget], include_pinned: bool, count: Optional[int] = None) -> bool:
    """Toplu silme için onay ister; kullanıcı onaylarsa True döner."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning)
    if include_pinned:
        box.setWindowTitle("Tüm geçmişi temizle")
        box.setText("Sabitlenmiş kayıtlar dahil tüm pano geçmişi silinsin mi?")
    else:
        box.setWindowTitle("Sabitlenenler hariç temizle")
        what = f"Sabitlenmemiş {count} kayıt" if count is not None else "Sabitlenmemiş tüm kayıtlar"
        box.setText(f"{what} silinsin mi?")
    box.setInformativeText(
        "Bu işlem geri alınamaz." if include_pinned else "Sabitlenmiş kayıtlar korunur. Bu işlem geri alınamaz."
    )
    box.setStandardButtons(QMessageBox.StandardButton.Cancel)
    delete = box.addButton("Sil", QMessageBox.ButtonRole.DestructiveRole)
    box.setDefaultButton(QMessageBox.StandardButton.Cancel)
    box.exec()
    return box.clickedButton() is delete


class SettingsDialog(QDialog):
    clearRequested = Signal(bool)
    hotkeyRecording = Signal(bool)
    permissionRequested = Signal()

    def __init__(
        self,
        settings: Settings,
        os_name: str,
        on_apply: ApplyCallback,
        known_sources: Iterable[SourceApp] = (),
        paste_permission: Optional[bool] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.os_name = os_name
        self._on_apply = on_apply
        self._original = copy.deepcopy(settings)
        self.setWindowTitle("Clipboard Manager Ayarları")
        self.setMinimumWidth(480)

        tabs = QTabWidget(self)
        tabs.addTab(self._general_tab(settings, paste_permission), "Genel")
        tabs.addTab(self._history_tab(settings), "Geçmiş")
        tabs.addTab(self._privacy_tab(settings, known_sources), "Gizlilik")

        self.error_label = QLabel(self)
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color: #D93025;")
        self.error_label.hide()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Apply,
            self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Kaydet")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Vazgeç")
        buttons.button(QDialogButtonBox.StandardButton.Apply).setText("Uygula")
        buttons.accepted.connect(self._save_and_close)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self._apply)

        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(self.error_label)
        layout.addWidget(buttons)

    # -- Sekmeler --------------------------------------------------------- #
    def _general_tab(self, s: Settings, paste_permission: Optional[bool]) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)

        row = QHBoxLayout()
        self.hotkey_edit = HotkeyEdit(self.os_name, page)
        self.hotkey_edit.set_hotkey(Hotkey.parse(s.hotkey))
        self.hotkey_edit.hotkeyChanged.connect(lambda _: self._validate_hotkey())
        self.hotkey_edit.recordingChanged.connect(self.hotkeyRecording.emit)
        reset = QPushButton("Varsayılan", page)
        reset.setAutoDefault(False)
        reset.clicked.connect(self._reset_hotkey)
        row.addWidget(self.hotkey_edit, 1)
        row.addWidget(reset)
        form.addRow("Geçmişi açma kısayolu:", row)

        self.hotkey_issue = QLabel(page)
        self.hotkey_issue.setWordWrap(True)
        self.hotkey_issue.hide()
        form.addRow("", self.hotkey_issue)

        self.theme_combo = QComboBox(page)
        for value, label in THEME_CHOICES:
            self.theme_combo.addItem(label, value)
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(s.theme)))
        form.addRow("Tema:", self.theme_combo)

        login_label = "Windows ile başlat" if self.os_name == WINDOWS else "Oturum açıldığında başlat"
        self.login_check = QCheckBox(login_label, page)
        self.login_check.setChecked(s.launch_at_login)
        form.addRow("", self.login_check)

        self.paste_check = QCheckBox("Seçilen içeriği etkin uygulamaya otomatik yapıştır", page)
        self.paste_check.setChecked(s.paste_on_select)
        form.addRow("", self.paste_check)

        self.update_check = QCheckBox("Güncellemeleri otomatik denetle ve kur", page)
        self.update_check.setChecked(s.auto_update)
        form.addRow("", self.update_check)
        update_note = QLabel("Yalnızca GitHub'a sürüm sorgusu gönderilir; pano verisi asla gönderilmez.", page)
        update_note.setWordWrap(True)
        update_note.setEnabled(False)
        form.addRow("", update_note)

        if paste_permission is False:
            info = QLabel("Otomatik yapıştırma için Erişilebilirlik izni gerekli.", page)
            info.setWordWrap(True)
            grant = QPushButton("İzin ver…", page)
            grant.setAutoDefault(False)
            grant.clicked.connect(self.permissionRequested.emit)
            perm_row = QHBoxLayout()
            perm_row.addWidget(info, 1)
            perm_row.addWidget(grant)
            form.addRow("", perm_row)

        self._validate_hotkey()
        return page

    def _history_tab(self, s: Settings) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)

        self.max_spin = QSpinBox(page)
        self.max_spin.setRange(*MAX_ENTRIES_RANGE)
        self.max_spin.setSingleStep(1)
        self.max_spin.setValue(s.max_entries)
        self.max_spin.setSuffix(" kayıt")
        form.addRow("En fazla:", self.max_spin)

        self.retention_combo = QComboBox(page)
        for days, label in RETENTION_CHOICES:
            self.retention_combo.addItem(label, days)
        if self.retention_combo.findData(s.retention_days) < 0:
            self.retention_combo.addItem(f"{s.retention_days} gün", s.retention_days)
        self.retention_combo.setCurrentIndex(self.retention_combo.findData(s.retention_days))
        form.addRow("Saklama süresi:", self.retention_combo)

        note = QLabel(
            f"Sınır en fazla {MAX_ENTRIES_RANGE[1]} kayıttır; aşılınca en eski sabitlenmemiş kayıtlar silinir. "
            "Sabitlenmiş kayıtlar bu sınırlara dahil değildir ve silinmez.",
            page,
        )
        note.setWordWrap(True)
        note.setEnabled(False)
        form.addRow("", note)

        self.pause_check = QCheckBox("Pano takibini duraklat", page)
        self.pause_check.setChecked(s.tracking_paused)
        form.addRow("", self.pause_check)

        clear_row = QHBoxLayout()
        clear_unpinned = QPushButton("Sabitlenenler hariç temizle…", page)
        clear_unpinned.setAutoDefault(False)
        clear_unpinned.clicked.connect(lambda: self._clear_history(include_pinned=False))
        clear_all = QPushButton("Tümünü temizle…", page)
        clear_all.setAutoDefault(False)
        clear_all.clicked.connect(lambda: self._clear_history(include_pinned=True))
        clear_row.addWidget(clear_unpinned)
        clear_row.addWidget(clear_all)
        clear_row.addStretch(1)
        form.addRow("Geçmişi temizle:", clear_row)
        return page

    def _privacy_tab(self, s: Settings, known_sources: Iterable[SourceApp]) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        self.sensitive_check = QCheckBox(
            "İşletim sistemi veya uygulama tarafından gizli işaretlenen içerikleri kaydetme "
            "(şifre yöneticileri vb.)",
            page,
        )
        self.sensitive_check.setChecked(s.ignore_sensitive)
        layout.addWidget(self.sensitive_check)

        layout.addWidget(QLabel("Bu uygulamalardan kopyalananlar kaydedilmez:", page))
        self.apps_list = QListWidget(page)
        self.apps_list.addItems(s.excluded_apps)
        layout.addWidget(self.apps_list, 1)

        row = QHBoxLayout()
        self.app_input = QComboBox(page)
        self.app_input.setEditable(True)
        self.app_input.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        example = "com.google.Chrome" if self.os_name == MACOS else "chrome.exe"
        self.app_input.lineEdit().setPlaceholderText(f"Uygulama kimliği, ör. {example}")
        seen = set()
        for src in known_sources:
            if src.identifier and src.identifier not in seen:
                seen.add(src.identifier)
                self.app_input.addItem(f"{src.identifier}" + (f"  ({src.name})" if src.name else ""), src.identifier)
        self.app_input.setCurrentIndex(-1)
        add = QPushButton("Ekle", page)
        add.setAutoDefault(False)
        add.clicked.connect(self._add_app)
        remove = QPushButton("Kaldır", page)
        remove.setAutoDefault(False)
        remove.clicked.connect(self._remove_app)
        row.addWidget(self.app_input, 1)
        row.addWidget(add)
        row.addWidget(remove)
        layout.addLayout(row)

        hint = "Windows: çalıştırılabilir dosya adı (ör. KeePass.exe). macOS: paket kimliği (ör. com.1password.1password)."
        hint_label = QLabel(hint, page)
        hint_label.setWordWrap(True)
        hint_label.setEnabled(False)
        layout.addWidget(hint_label)
        return page

    # -- Eylemler --------------------------------------------------------- #
    def _reset_hotkey(self) -> None:
        self.hotkey_edit.set_hotkey(default_hotkey(self.os_name))
        self._validate_hotkey()

    def _validate_hotkey(self) -> list[HotkeyIssue]:
        hotkey = self.hotkey_edit.hotkey()
        issues = check_hotkey(hotkey, self.os_name) if hotkey else []
        if issues:
            color = "#D93025" if has_errors(issues) else "#B26A00"
            self.hotkey_issue.setStyleSheet(f"color: {color};")
            self.hotkey_issue.setText("\n".join(i.message for i in issues))
            self.hotkey_issue.show()
        else:
            self.hotkey_issue.hide()
        return issues

    def _add_app(self) -> None:
        text = self.app_input.currentText().strip()
        suggestion = self.app_input.findText(text)
        if suggestion >= 0:  # öneri listesinden seçildi: "kimlik  (ad)" yerine yalnızca kimlik
            text = self.app_input.itemData(suggestion)
        if not text:
            return
        existing = {self.apps_list.item(i).text().casefold() for i in range(self.apps_list.count())}
        if text.casefold() not in existing:
            self.apps_list.addItem(text)
        self.app_input.setCurrentIndex(-1)
        self.app_input.clearEditText()

    def _remove_app(self) -> None:
        for item in self.apps_list.selectedItems():
            self.apps_list.takeItem(self.apps_list.row(item))

    def _clear_history(self, include_pinned: bool) -> None:
        if confirm_clear_history(self, include_pinned):
            self.clearRequested.emit(include_pinned)

    def collect(self) -> Settings:
        s = copy.deepcopy(self._original)
        hotkey = self.hotkey_edit.hotkey()
        if hotkey is not None:
            s.hotkey = hotkey.to_string()
        s.theme = self.theme_combo.currentData()
        s.launch_at_login = self.login_check.isChecked()
        s.paste_on_select = self.paste_check.isChecked()
        s.auto_update = self.update_check.isChecked()
        s.max_entries = self.max_spin.value()
        s.retention_days = int(self.retention_combo.currentData())
        s.tracking_paused = self.pause_check.isChecked()
        s.ignore_sensitive = self.sensitive_check.isChecked()
        s.excluded_apps = [self.apps_list.item(i).text() for i in range(self.apps_list.count())]
        return s.normalized(self.os_name)

    def _apply(self) -> bool:
        if has_errors(self._validate_hotkey()):
            self._show_error("Kısayol kullanılamaz; lütfen farklı bir kombinasyon seçin.")
            return False
        settings = self.collect()
        error = self._on_apply(settings)
        if error:
            self._show_error(error)
            return False
        self._original = copy.deepcopy(settings)
        self._show_error("")
        return True

    def _save_and_close(self) -> None:
        if self._apply():
            self.accept()

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(bool(message))

    def update_from(self, settings: Settings) -> None:
        """Dışarıdan (ör. tepsi menüsünden) değişen ayarları pencereye yansıtır."""
        self._original.tracking_paused = settings.tracking_paused
        self.pause_check.setChecked(settings.tracking_paused)
