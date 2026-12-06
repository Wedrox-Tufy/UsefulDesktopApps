"""ForceDelete penceresi (tkinter).

Uzun işlemler tek bir arka plan iş parçacığında sırayla çalışır; sonuçlar kuyruk üzerinden arayüz iş
parçacığına aktarılır (tkinter iş parçacığı güvenli değildir). Böylece pencere hiç donmaz.
"""

from __future__ import annotations

import json
import os
import queue
import sys
import tkinter as tk
import webbrowser
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

from .. import APP_DISPLAY_NAME, MENU_TEXT, __version__, updater
from ..core.models import Inspection, Locker, LockerKind, Result, Status

STATUS_TEXT = {
    Status.DELETED: "Silindi",
    Status.RECYCLED: "Geri Dönüşüm Kutusu'na taşındı",
    Status.SCHEDULED: "Yeniden başlatınca silinecek",
    Status.NOT_FOUND: "Bulunamadı",
    Status.LOCKED: "Kilitli",
    Status.ACCESS_DENIED: "Erişim reddedildi",
    Status.NEEDS_ADMIN: "Yönetici izni gerekiyor",
    Status.NEEDS_PERMANENT: "Geri Dönüşüm Kutusu alamıyor",
    Status.PROTECTED: "Korunan konum, silinmez",
    Status.FAILED: "Silinemedi",
    Status.CANCELLED: "İptal edildi",
}

KIND_TEXT = {
    LockerKind.APP: "Program",
    LockerKind.CONSOLE: "Komut satırı",
    LockerKind.EXPLORER: "Windows Gezgini",
    LockerKind.SERVICE: "Windows hizmeti",
    LockerKind.CRITICAL: "Sistem süreci",
    LockerKind.OTHER: "Program",
}

EMPTY_HINT = (f"Gezgin'de silinemeyen dosya ya da klasöre sağ tıklayıp “{MENU_TEXT}”i seçin\n"
              "ya da yukarıdaki düğmelerle ekleyin.")


@dataclass
class Item:
    iid: str
    path: str
    inspection: Inspection | None = None
    result: Result | None = None
    busy: bool = True

    @property
    def done(self) -> bool:
        return self.result is not None and self.result.status.ok

    @property
    def lockers(self) -> list[Locker]:
        if self.result is not None:
            return self.result.lockers
        return self.inspection.lockers if self.inspection else []

    @property
    def deletable(self) -> bool:
        if self.busy or self.done or self.inspection is None:
            return False
        return self.inspection.exists and not self.inspection.protected


def resource_path(name: str) -> Path | None:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3] / "build" / "icons"))
    candidate = base / name
    return candidate if candidate.exists() else None


class MainWindow:
    def __init__(self, root: tk.Tk, backend, paths: list[str] | None = None, permanent: bool = False,
                 smoke_report: str | None = None, updates=None):
        self.root = root
        self.updates = updates
        self.backend = backend
        self.smoke_report = smoke_report
        self.items: dict[str, Item] = {}
        self.lockers: dict[str, Locker] = {}
        self._counter = 0
        self._ui_queue: queue.Queue[Callable[[], None]] = queue.Queue()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="worker")
        self._pending = 0
        self._closed = False
        self.is_admin = backend.is_admin()

        self.permanent = tk.BooleanVar(value=permanent)
        self.status_text = tk.StringVar()
        self.detail_text = tk.StringVar()
        self.update_text = tk.StringVar()
        self._release_url = ""
        self.auto_update = tk.BooleanVar(value=updates.auto_enabled if updates else True)

        self._build()
        self.root.after(50, self._poll)
        if paths:
            self.add_paths(paths)
        else:
            self._set_status("Hazır.")
        if updates is not None:
            updates.attach(self.post, self._on_update_event)
            notice = updates.start()
            if notice:
                self._set_status(f"{APP_DISPLAY_NAME} v{notice} sürümüne güncellendi.")

    # --- Kurulum ----------------------------------------------------------------------------------------

    def _build(self) -> None:
        root = self.root
        title = f"{APP_DISPLAY_NAME} — {MENU_TEXT}"
        root.title(title + (" (Yönetici)" if self.is_admin else ""))
        root.geometry("820x620")
        root.minsize(660, 520)
        icon = resource_path("app.ico")
        if icon and sys.platform == "win32":
            try:
                root.iconbitmap(default=str(icon))
            except tk.TclError:
                pass

        style = ttk.Style(root)
        line = tkfont.nametofont("TkDefaultFont").metrics("linespace")
        style.configure("Treeview", rowheight=line + 8)
        style.configure("Hint.TLabel", foreground="#666666")
        style.configure("Link.TLabel", foreground="#0b62c4")
        style.configure("Danger.TButton")

        outer = ttk.Frame(root, padding=12)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(1, weight=3)
        outer.rowconfigure(5, weight=2)

        # Öğeler
        header = ttk.Frame(outer)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(header, text="Silinecek öğeler", font=self._bold()).pack(side="left")
        self.remove_button = ttk.Button(header, text="Listeden çıkar", command=self.remove_selected)
        self.remove_button.pack(side="right")
        ttk.Button(header, text="Klasör ekle…", command=self.choose_folder).pack(side="right", padx=(0, 6))
        ttk.Button(header, text="Dosya ekle…", command=self.choose_files).pack(side="right", padx=(0, 6))

        items_frame = ttk.Frame(outer)
        items_frame.grid(row=1, column=0, sticky="nsew")
        items_frame.columnconfigure(0, weight=1)
        items_frame.rowconfigure(0, weight=1)
        self.item_tree = ttk.Treeview(items_frame, columns=("name", "folder", "status"), show="headings",
                                      selectmode="extended")
        for column, text, width, stretch in (("name", "Ad", 200, False), ("folder", "Konum", 300, True),
                                             ("status", "Durum", 220, False)):
            self.item_tree.heading(column, text=text, anchor="w")
            self.item_tree.column(column, width=width, stretch=stretch, anchor="w")
        self.item_tree.tag_configure("ok", foreground="#1a7f37")
        self.item_tree.tag_configure("error", foreground="#c62828")
        self.item_tree.tag_configure("warn", foreground="#b45309")
        self.item_tree.tag_configure("muted", foreground="#777777")
        scroll = ttk.Scrollbar(items_frame, orient="vertical", command=self.item_tree.yview)
        self.item_tree.configure(yscrollcommand=scroll.set)
        self.item_tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.item_tree.bind("<<TreeviewSelect>>", lambda _e: self._update_detail())
        self.item_tree.bind("<Delete>", lambda _e: self.remove_selected())
        self.empty_label = ttk.Label(items_frame, text=EMPTY_HINT, style="Hint.TLabel", justify="center",
                                     anchor="center")

        ttk.Label(outer, textvariable=self.detail_text, style="Hint.TLabel", wraplength=760,
                  justify="left").grid(row=2, column=0, sticky="ew", pady=(4, 8))

        # Kilitleyen programlar
        lock_header = ttk.Frame(outer)
        lock_header.grid(row=4, column=0, sticky="ew", pady=(4, 6))
        ttk.Label(lock_header, text="Kullanan programlar", font=self._bold()).pack(side="left")
        self.refresh_button = ttk.Button(lock_header, text="Yenile", command=self.refresh)
        self.refresh_button.pack(side="right")
        self.kill_button = ttk.Button(lock_header, text="Zorla sonlandır", command=self.terminate_selected)
        self.kill_button.pack(side="right", padx=(0, 6))
        self.close_button = ttk.Button(lock_header, text="Programı kapat", command=self.close_selected)
        self.close_button.pack(side="right", padx=(0, 6))

        locks_frame = ttk.Frame(outer)
        locks_frame.grid(row=5, column=0, sticky="nsew")
        locks_frame.columnconfigure(0, weight=1)
        locks_frame.rowconfigure(0, weight=1)
        self.lock_tree = ttk.Treeview(locks_frame, columns=("program", "kind", "pid", "path"), show="headings",
                                      selectmode="browse", height=4)
        for column, text, width, stretch in (("program", "Program", 200, False), ("kind", "Tür", 130, False),
                                             ("pid", "PID", 70, False), ("path", "Dosya yolu", 300, True)):
            self.lock_tree.heading(column, text=text, anchor="w")
            self.lock_tree.column(column, width=width, stretch=stretch, anchor="w")
        self.lock_tree.tag_configure("blocked", foreground="#777777")
        lock_scroll = ttk.Scrollbar(locks_frame, orient="vertical", command=self.lock_tree.yview)
        self.lock_tree.configure(yscrollcommand=lock_scroll.set)
        self.lock_tree.grid(row=0, column=0, sticky="nsew")
        lock_scroll.grid(row=0, column=1, sticky="ns")
        self.lock_tree.bind("<<TreeviewSelect>>", lambda _e: self._update_buttons())
        self.no_lockers_label = ttk.Label(locks_frame, text="Öğeleri kullanan program bulunamadı.",
                                          style="Hint.TLabel", anchor="center")

        # Silme seçenekleri ve düğmeler
        options = ttk.Frame(outer)
        options.grid(row=6, column=0, sticky="ew", pady=(12, 0))
        ttk.Radiobutton(options, text="Geri Dönüşüm Kutusu'na taşı", value=False, variable=self.permanent,
                        command=self._refresh_items_view).pack(side="left")
        ttk.Radiobutton(options, text="Kalıcı olarak sil", value=True, variable=self.permanent,
                        command=self._refresh_items_view).pack(side="left", padx=(12, 0))

        actions = ttk.Frame(outer)
        actions.grid(row=7, column=0, sticky="ew", pady=(10, 0))
        self.delete_button = ttk.Button(actions, text="Sil", command=self.delete_all, default="active")
        self.delete_button.pack(side="right")
        self.reboot_button = ttk.Button(actions, text="Yeniden başlatınca sil", command=self.schedule_all)
        self.reboot_button.pack(side="right", padx=(0, 6))
        self.admin_button = None
        if not self.is_admin and sys.platform == "win32":
            self.admin_button = ttk.Button(actions, text="Yönetici olarak aç", command=self.relaunch_as_admin)
            self.admin_button.pack(side="right", padx=(0, 6))
        ttk.Button(actions, text="Kapat", command=self.close).pack(side="left")

        # Durum çubuğu
        ttk.Label(outer, textvariable=self.status_text, wraplength=760, justify="left").grid(
            row=8, column=0, sticky="ew", pady=(10, 0))
        ttk.Separator(outer).grid(row=9, column=0, sticky="ew", pady=(8, 6))
        bar = ttk.Frame(outer)
        bar.grid(row=10, column=0, sticky="ew")
        self.menu_label = ttk.Label(bar, style="Hint.TLabel")
        self.menu_button = ttk.Button(bar, command=self.toggle_menu)
        ttk.Label(bar, text=f"{APP_DISPLAY_NAME} v{__version__}", style="Hint.TLabel").pack(side="left")
        if self.updates is not None:
            check = ttk.Label(bar, text="Güncellemeleri denetle", style="Link.TLabel", cursor="hand2")
            check.pack(side="left", padx=(10, 0))
            check.bind("<Button-1>", lambda _e: self.check_updates())
            ttk.Checkbutton(bar, text="Otomatik", variable=self.auto_update,
                            command=self._toggle_auto_update).pack(side="left", padx=(6, 0))
            self.update_label = ttk.Label(bar, textvariable=self.update_text, style="Link.TLabel", cursor="hand2")
            self.update_label.pack(side="left", padx=(10, 0))
            self.update_label.bind("<Button-1>", lambda _e: self.open_update())
        if self.backend.menu_supported():
            self.menu_button.pack(side="right")
            self.menu_label.pack(side="right", padx=(0, 8))
            self._update_menu_status()

        root.bind("<Return>", lambda _e: self.delete_all())
        root.bind("<Escape>", lambda _e: self.close())
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._refresh_items_view()
        self._refresh_lockers()

    @staticmethod
    def _bold():
        base = tkfont.nametofont("TkDefaultFont").actual()
        return (base["family"], base["size"], "bold")

    # --- Arka plan işleri --------------------------------------------------------------------------------

    def _run(self, work: Callable[[], object], done: Callable[[object], None]) -> None:
        """``work`` arka planda çalışır; ``done(sonuç)`` arayüz iş parçacığında çağrılır."""
        self._pending += 1
        self._update_buttons()

        def task():
            try:
                value = work()
            except Exception as exc:  # noqa: BLE001 - hata kullanıcıya gösterilir
                value = exc
            self._ui_queue.put(lambda: self._finish(done, value))

        self._executor.submit(task)

    def _finish(self, done: Callable[[object], None], value: object) -> None:
        self._pending -= 1
        if isinstance(value, Exception):
            self._set_status(f"Beklenmeyen hata: {value}")
        else:
            done(value)
        self._update_buttons()
        self._check_smoke()

    def _poll(self) -> None:
        if self._closed:
            return
        try:
            while True:
                self._ui_queue.get_nowait()()
        except queue.Empty:
            pass
        self.root.after(50, self._poll)

    def post(self, callback: Callable[[], None]) -> None:
        """Başka iş parçacığından arayüze iş gönderir (ör. ikinci örnekten gelen yollar)."""
        self._ui_queue.put(callback)

    # --- Öğeler ------------------------------------------------------------------------------------------

    def add_paths(self, paths: list[str]) -> None:
        known = {os.path.normcase(item.path) for item in self.items.values()}
        added = 0
        for path in paths:
            if not path or os.path.normcase(path) in known:
                continue
            known.add(os.path.normcase(path))
            self._counter += 1
            item = Item(iid=f"item{self._counter}", path=path)
            self.items[item.iid] = item
            name, folder = _split(path)
            self.item_tree.insert("", "end", iid=item.iid, values=(name, folder, "İnceleniyor…"), tags=("muted",))
            self._inspect(item)
            added += 1
        if added:
            self._set_status(f"{added} öğe eklendi, inceleniyor…")
        self._refresh_items_view()
        self.bring_to_front()

    def _inspect(self, item: Item) -> None:
        item.busy = True
        item.result = None

        def done(info: Inspection):
            if item.iid not in self.items:
                return
            item.inspection = info
            item.busy = False
            self._render_item(item)
            self._refresh_lockers()
            self._summarize()

        self._run(lambda: self.backend.inspect(item.path), done)

    def _render_item(self, item: Item) -> None:
        if not self.item_tree.exists(item.iid):
            return
        text, tag = self._item_status(item)
        name, folder = _split(item.inspection.path if item.inspection else item.path)
        self.item_tree.item(item.iid, values=(name, folder, text), tags=(tag,))
        self._update_detail()

    def _item_status(self, item: Item) -> tuple[str, str]:
        if item.busy:
            return ("Çalışıyor…" if item.inspection else "İnceleniyor…"), "muted"
        if item.result is not None:
            status = item.result.status
            if status.ok:
                return STATUS_TEXT[status], "ok"
            if status == Status.LOCKED and item.result.lockers:
                return f"Kullanımda: {_names(item.result.lockers)}", "error"
            return STATUS_TEXT[status], ("warn" if status in (Status.NEEDS_ADMIN, Status.NEEDS_PERMANENT,
                                                               Status.CANCELLED) else "error")
        info = item.inspection
        if info is None:
            return "İnceleniyor…", "muted"
        if not info.exists:
            return "Bulunamadı", "muted"
        if info.protected:
            return STATUS_TEXT[Status.PROTECTED], "error"
        if info.lockers:
            return f"Kullanımda: {_names(info.lockers)}", "warn"
        if info.recycle_problem and not self.permanent.get():
            return "Hazır (yalnızca kalıcı silinebilir)", ""
        return "Hazır", ""

    def _detail_for(self, item: Item) -> str:
        info = item.inspection
        if item.result is not None and item.result.message:
            return item.result.message
        if info is None:
            return "İnceleniyor…"
        if not info.exists:
            return "Öğe bulunamadı (zaten silinmiş olabilir)."
        if info.protected:
            return f"Korunan konum: {info.protected}. ForceDelete bunu silmez."
        parts = []
        if info.lockers:
            parts.append(f"Kullanan program: {_names(info.lockers, 5)}. Aşağıdan programı kapatıp silebilirsiniz.")
        if info.recycle_problem:
            parts.append(info.recycle_problem + ".")
        if info.scan_truncated:
            parts.append(f"Klasör çok büyük; kilit denetimi ilk {info.files_scanned} dosyada yapıldı.")
        return " ".join(parts) or ("Klasör, içindekilerle birlikte silinecek." if info.is_dir else "Silinmeye hazır.")

    def _update_detail(self) -> None:
        selection = [self.items[iid] for iid in self.item_tree.selection() if iid in self.items]
        if len(selection) == 1:
            self.detail_text.set(self._detail_for(selection[0]))
        elif len(self.items) == 1:
            self.detail_text.set(self._detail_for(next(iter(self.items.values()))))
        else:
            self.detail_text.set("")
        self._update_buttons()

    def _refresh_items_view(self) -> None:
        for item in self.items.values():
            self._render_item(item)
        if self.items:
            self.empty_label.place_forget()
        else:
            self.empty_label.place(relx=0.5, rely=0.5, anchor="center")
        self._update_detail()

    def remove_selected(self) -> None:
        for iid in self.item_tree.selection():
            self.items.pop(iid, None)
            self.item_tree.delete(iid)
        self._refresh_items_view()
        self._refresh_lockers()

    def choose_files(self) -> None:
        files = filedialog.askopenfilenames(parent=self.root, title="Silinecek dosyaları seçin")
        if files:
            self.add_paths([os.path.normpath(f) for f in files])

    def choose_folder(self) -> None:
        folder = filedialog.askdirectory(parent=self.root, title="Silinecek klasörü seçin", mustexist=True)
        if folder:
            self.add_paths([os.path.normpath(folder)])

    def refresh(self) -> None:
        for item in self.items.values():
            if not item.busy and not item.done:
                self._inspect(item)
                self._render_item(item)
        self._refresh_lockers()

    # --- Kilitleyen programlar ---------------------------------------------------------------------------

    def _refresh_lockers(self) -> None:
        selected = self.lock_tree.selection()
        selected_key = self.lockers[selected[0]].key if selected and selected[0] in self.lockers else None
        self.lock_tree.delete(*self.lock_tree.get_children())
        self.lockers.clear()
        seen: dict[tuple[int, int], str] = {}
        for item in self.items.values():
            if item.done:
                continue
            for locker in item.lockers:
                if locker.key in seen:
                    continue
                iid = f"lock{locker.pid}_{locker.start_time}"
                seen[locker.key] = iid
                self.lockers[iid] = locker
                blocked = self.backend.can_close(locker) is not None
                self.lock_tree.insert("", "end", iid=iid, tags=("blocked",) if blocked else (),
                                      values=(locker.label, KIND_TEXT[locker.kind], locker.pid, locker.exe or ""))
        if selected_key in seen:
            self.lock_tree.selection_set(seen[selected_key])
        elif self.lockers:
            self.lock_tree.selection_set(next(iter(self.lockers)))
        if self.lockers or not any(i.inspection for i in self.items.values()):
            self.no_lockers_label.place_forget()
        else:
            self.no_lockers_label.place(relx=0.5, rely=0.5, anchor="center")
        self._update_buttons()

    def _selected_locker(self) -> Locker | None:
        selection = self.lock_tree.selection()
        return self.lockers.get(selection[0]) if selection else None

    def close_selected(self) -> None:
        locker = self._selected_locker()
        if locker is None or self._pending:
            return
        blocked = self.backend.can_close(locker)
        if blocked:
            self._info("Kapatılamaz", blocked)
            return
        if locker.kind == LockerKind.EXPLORER:
            if self._ask("Gezgin yeniden başlatılsın mı?",
                         "Dosyayı Windows Gezgini kullanıyor (ör. önizleme bölmesi ya da küçük resimler).\n\n"
                         "Gezgin yeniden başlatılırsa açık klasör pencereleri kapanır; görev çubuğu bir an kaybolup "
                         "geri gelir. Devam edilsin mi?"):
                self._terminate(locker)
            return
        if not self.backend.has_windows(locker):
            if self._ask("Program zorla sonlandırılsın mı?",
                         f"“{locker.label}” programının kapatılabilecek bir penceresi yok.\n\n"
                         "Zorla sonlandırılırsa kaydedilmemiş verileri kaybolabilir. Devam edilsin mi?"):
                self._terminate(locker)
            return
        self._set_status(f"“{locker.label}” kapatılıyor… Program kaydetmek isteyip istemediğinizi sorabilir.")

        def done(outcome):
            self._set_status(outcome.message)
            if not outcome.closed:
                self._info("Program kapanmadı", outcome.message)
            self.refresh()

        self._run(lambda: self.backend.close_locker(locker), done)

    def terminate_selected(self) -> None:
        locker = self._selected_locker()
        if locker is None or self._pending:
            return
        blocked = self.backend.can_close(locker)
        if blocked:
            self._info("Sonlandırılamaz", blocked)
            return
        if locker.kind == LockerKind.EXPLORER:
            self.close_selected()
            return
        if self._ask("Zorla sonlandırılsın mı?",
                     f"“{locker.label}” (PID {locker.pid}) hemen kapatılacak.\n\nKaydedilmemiş değişiklikler "
                     "kaybolur. Mümkünse önce “Programı kapat”ı deneyin. Devam edilsin mi?", warning=True):
            self._terminate(locker)

    def _terminate(self, locker: Locker) -> None:
        self._set_status(f"“{locker.label}” sonlandırılıyor…")

        def done(outcome):
            self._set_status(outcome.message)
            if not outcome.closed:
                self._info("Sonlandırılamadı", outcome.message)
            self.refresh()

        self._run(lambda: self.backend.terminate_locker(locker), done)

    # --- Silme -------------------------------------------------------------------------------------------

    def _targets(self) -> list[Item]:
        return [item for item in self.items.values() if item.deletable]

    def delete_all(self) -> None:
        if self._pending:
            return
        targets = self._targets()
        if not targets:
            self._set_status("Silinecek öğe yok.")
            return
        permanent = self.permanent.get()
        plan: list[tuple[Item, bool]] = []
        if permanent:
            if not self._ask("Kalıcı olarak silinsin mi?",
                             f"{_count(targets)} kalıcı olarak silinecek. Bu işlem geri alınamaz.\n\nDevam edilsin mi?",
                             warning=True):
                return
            plan = [(item, True) for item in targets]
        else:
            unsupported = [item for item in targets if item.inspection and item.inspection.recycle_problem]
            convert = False
            if unsupported:
                names = "\n".join(f"• {_split(i.path)[0]}: {i.inspection.recycle_problem}" for i in unsupported[:5])
                more = f"\n… ve {len(unsupported) - 5} öğe daha" if len(unsupported) > 5 else ""
                convert = self._ask("Kalıcı olarak silinsin mi?",
                                    f"Şu öğeler Geri Dönüşüm Kutusu'na taşınamıyor:\n\n{names}{more}\n\n"
                                    "Bunlar kalıcı olarak silinsin mi? (Geri alınamaz)", warning=True)
            plan = [(item, bool(item.inspection and item.inspection.recycle_problem and convert))
                    for item in targets]
        self._set_status("Siliniyor…")
        for item, item_permanent in plan:
            self._delete_item(item, item_permanent)

    def _delete_item(self, item: Item, permanent: bool) -> None:
        item.busy = True
        self._render_item(item)

        def done(result: Result):
            item.busy = False
            item.result = result
            self._render_item(item)
            self._refresh_lockers()
            self._summarize()

        self._run(lambda: self.backend.delete(item.path, permanent), done)

    def schedule_all(self) -> None:
        if self._pending:
            return
        targets = self._targets()
        if not targets:
            self._set_status("İşaretlenecek öğe yok.")
            return
        if not self.is_admin:
            if self._ask("Yönetici izni gerekiyor",
                         "Yeniden başlatınca silmek için ForceDelete'in yönetici olarak çalışması gerekir.\n\n"
                         "Yönetici olarak yeniden açılsın mı?"):
                self.relaunch_as_admin()
            return
        if not self._ask("Yeniden başlatınca silinsin mi?",
                         f"{_count(targets)} bilgisayar bir sonraki açılışında, programlar onu kullanmaya "
                         "başlamadan önce kalıcı olarak silinecek.\n\nDevam edilsin mi?"):
            return
        for item in targets:
            item.busy = True
            self._render_item(item)

            def done(result: Result, item=item):
                item.busy = False
                item.result = result
                self._render_item(item)
                self._refresh_lockers()
                self._summarize()

            self._run(lambda item=item: self.backend.schedule_on_reboot(item.path), done)

    def _summarize(self) -> None:
        if self._pending or any(item.busy for item in self.items.values()):
            return
        results = [item.result for item in self.items.values() if item.result is not None]
        if not results:
            lockers = sum(1 for item in self.items.values() if item.lockers)
            if lockers:
                self._set_status("Bazı öğeler kullanımda. Programı kapatıp “Sil”e basın ya da doğrudan deneyin.")
            else:
                self._set_status("Hazır. “Sil”e basın.")
            return
        ok = sum(1 for r in results if r.status.ok)
        failed = [r for r in results if not r.status.ok]
        parts = [f"{ok} öğe tamamlandı"] if ok else []
        if failed:
            parts.append(f"{len(failed)} öğe silinemedi")
        message = ", ".join(parts) + "."
        statuses = {r.status for r in failed}
        if Status.LOCKED in statuses and any(r.lockers for r in failed):
            message += " Kullanan programı aşağıdan kapatıp tekrar “Sil”e basın."
        elif Status.NEEDS_ADMIN in statuses and not self.is_admin:
            message += " “Yönetici olarak aç” ile tekrar deneyin."
        elif statuses & {Status.LOCKED, Status.ACCESS_DENIED, Status.FAILED}:
            message += " “Yeniden başlatınca sil”i deneyebilirsiniz."
        self._set_status(message)

    # --- Yönetici ve sağ tık menüsü ----------------------------------------------------------------------

    def relaunch_as_admin(self) -> None:
        remaining = [item.path for item in self.items.values() if not item.done]
        args = [*remaining, "--no-single-instance"]
        if self.permanent.get():
            args.append("--permanent")
        if self.backend.relaunch_as_admin(args):
            self.close(install=False)  # yönetici olarak açılan yeni pencere güncellemeyi kendisi kurar
        else:
            self._set_status("Yönetici izni verilmedi.")

    def _update_menu_status(self) -> None:
        try:
            registered = self.backend.menu_registered()
        except OSError:
            registered = False
        self.menu_label.configure(text=f"Sağ tık menüsü: {'ekli' if registered else 'ekli değil'}")
        self.menu_button.configure(text="Menüden kaldır" if registered else "Menüye ekle")

    def toggle_menu(self) -> None:
        try:
            if self.backend.menu_registered():
                self.backend.unregister_menu()
                self._set_status("Sağ tık menüsünden kaldırıldı.")
            else:
                self.backend.register_menu()
                self._set_status(f"Sağ tık menüsüne eklendi: “{MENU_TEXT}”. Windows 11'de “Daha fazla seçenek "
                                 "göster” altında görünür.")
        except OSError as exc:
            self._set_status(f"Sağ tık menüsü değiştirilemedi: {exc}")
        self._update_menu_status()

    # --- Genel -------------------------------------------------------------------------------------------

    def _update_buttons(self) -> None:
        idle = self._pending == 0
        has_targets = bool(self._targets())
        self.delete_button.state(["!disabled"] if idle and has_targets else ["disabled"])
        self.reboot_button.state(["!disabled"] if idle and has_targets else ["disabled"])
        self.remove_button.state(["!disabled"] if self.item_tree.selection() else ["disabled"])
        self.refresh_button.state(["!disabled"] if idle and self.items else ["disabled"])
        locker = self._selected_locker()
        closable = idle and locker is not None and self.backend.can_close(locker) is None
        self.close_button.state(["!disabled"] if closable else ["disabled"])
        self.kill_button.state(["!disabled"] if closable and locker.kind != LockerKind.EXPLORER else ["disabled"])

    def _set_status(self, text: str) -> None:
        self.status_text.set(text)

    def _ask(self, title: str, message: str, warning: bool = False) -> bool:
        if self.smoke_report:
            return True
        return messagebox.askyesno(title, message, icon="warning" if warning else "question", parent=self.root)

    def _info(self, title: str, message: str) -> None:
        if not self.smoke_report:
            messagebox.showinfo(title, message, parent=self.root)

    def bring_to_front(self) -> None:
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.after(300, lambda: self.root.attributes("-topmost", False))
            self.root.focus_force()
        except tk.TclError:
            pass

    def close(self, install: bool = True) -> None:
        if self._closed:
            return
        self._closed = True
        busy = self._pending > 0 or any(item.busy for item in self.items.values())
        self._executor.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()
        if install and not busy and self.updates is not None:
            self.updates.install_if_ready()  # silme sürüyorsa kurulmaz; bir sonraki kapanışta yeniden denenir

    # --- Güncelleme --------------------------------------------------------------------------------------

    def check_updates(self) -> None:
        if self.updates is not None:
            self._set_status("Güncellemeler denetleniyor…")
            self.updates.check(manual=True)

    def _toggle_auto_update(self) -> None:
        if self.updates is not None:
            self.updates.set_auto(self.auto_update.get())

    def open_update(self) -> None:
        """Hazır güncellemede pencereyi kapatıp kurar; kendiliğinden kurulamıyorsa Release sayfasını açar."""
        if self.updates is None:
            return
        if self.updates.ready is not None:
            self.close()
        elif self._release_url:
            webbrowser.open(self._release_url)

    def _on_update_event(self, event, manual: bool) -> None:
        if self._closed:
            return
        version = event.manifest.version if event.manifest else ""
        if event.kind == "up_to_date":
            self.update_text.set("")
            self._release_url = ""
            if manual:
                self._set_status(f"{APP_DISPLAY_NAME} güncel (v{__version__}).")
        elif event.kind == "downloading" and manual:
            self._set_status(f"v{version} indiriliyor…")
        elif event.kind == "error" and manual:
            self._set_status(event.message)
        elif event.kind == "manual":
            self._release_url = event.manifest.notes_url
            self.update_text.set(f"Güncelle (v{version})")
        elif event.kind == "ready":
            self.update_text.set(f"Kapatınca v{version} kurulacak")
            if manual:
                self._set_status(f"v{version} indirildi; pencereyi kapatınca kurulacak.")
            if updater.smoke_mode():
                self.close()

    # --- CI duman testi ----------------------------------------------------------------------------------

    def _check_smoke(self) -> None:
        """``--smoke-test``: inceleme bitince siler, sonuçları rapora yazar ve kapanır."""
        if not self.smoke_report or self._pending or any(item.busy for item in self.items.values()):
            return
        if all(item.result is not None or not item.deletable for item in self.items.values()) and \
                any(item.result is not None for item in self.items.values()):
            report = [item.result.to_dict() for item in self.items.values() if item.result is not None]
            Path(self.smoke_report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            self.close()
        elif self._targets():
            self.root.after(100, self.delete_all)


def _split(path: str) -> tuple[str, str]:
    stripped = path.rstrip("\\/") or path
    for sep in ("\\", "/"):
        if sep in stripped:
            folder, _, name = stripped.rpartition(sep)
            return name or stripped, folder + sep if folder.endswith(":") else folder
    return stripped, ""


def _names(lockers: list[Locker], limit: int = 2) -> str:
    names = list(dict.fromkeys(lk.label for lk in lockers))
    text = ", ".join(names[:limit])
    return text + (f" +{len(names) - limit}" if len(names) > limit else "")


def _count(items: list[Item]) -> str:
    if len(items) == 1:
        return f"“{_split(items[0].path)[0]}”"
    return f"{len(items)} öğe"


def run(backend, paths: list[str], permanent: bool = False, server=None, smoke_report: str | None = None,
        updates=None) -> int:
    root = tk.Tk()
    window = MainWindow(root, backend, paths, permanent, smoke_report, updates)
    if server is not None:
        server.serve(lambda new_paths: window.post(lambda: window.add_paths(new_paths) if new_paths
                                                   else window.bring_to_front()))
    root.mainloop()
    if server is not None:
        server.close()
    return 0
