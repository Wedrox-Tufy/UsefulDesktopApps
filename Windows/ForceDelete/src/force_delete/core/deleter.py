"""Öğeleri inceleme ve silme.

Sıra, en hafif ve en güvenli çözümden başlar:

1. Korunan sistem konumları hiç silinmez.
2. Salt okunur öznitelik kaldırılır; uzun yollar, ``CON``/``NUL`` gibi ayrılmış adlar ve sonu nokta/boşlukla
   biten adlar ``\\\\?\\`` önekiyle silinir.
3. Silme başarısız olursa nedeni bulunur: kilitleyen programlar (Restart Manager), izin sorunu ya da başka
   bir hata. İzin sorununda yönetici olarak çalışılıyorsa sahiplik alınıp yeniden denenir.
4. Hiçbiri işe yaramazsa öğe bir sonraki açılışta silinmek üzere işaretlenebilir (``MoveFileEx``).

Bağlantılar (sembolik bağlantı, junction) hiçbir zaman izlenmez; yalnızca bağlantının kendisi silinir.
"""

from __future__ import annotations

import ctypes
import errno
import os
import stat
import sys
from collections.abc import Iterator

from . import elevation, lockers, ownership, paths
from .models import Inspection, Locker, Result, Status

FailureList = list[tuple[str, OSError]]

_LOCK_WINERRORS = (32, 33)  # ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION
_FILE_ATTRIBUTE_READONLY = 0x1
_FILE_ATTRIBUTE_DIRECTORY = 0x10
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400


# --- Yardımcılar ------------------------------------------------------------------------------------------

def app_dirs() -> tuple[str, ...]:
    """Uygulamanın kendi klasörü (paketlenmişse); silinmeye karşı korunur."""
    if getattr(sys, "frozen", False):
        return (os.path.dirname(sys.executable),)
    return ()


def _is_link(st: os.stat_result) -> bool:
    attrs = getattr(st, "st_file_attributes", 0)
    return stat.S_ISLNK(st.st_mode) or bool(attrs & _FILE_ATTRIBUTE_REPARSE_POINT)


def _is_real_dir(st: os.stat_result) -> bool:
    return stat.S_ISDIR(st.st_mode) and not _is_link(st)


def _is_dir_entry(st: os.stat_result) -> bool:
    """Klasör ya da klasöre işaret eden bağlantı (``RemoveDirectory`` ile silinir)."""
    attrs = getattr(st, "st_file_attributes", 0)
    return stat.S_ISDIR(st.st_mode) or bool(attrs & _FILE_ATTRIBUTE_DIRECTORY)


def _clear_readonly(path: str, st: os.stat_result) -> None:
    attrs = getattr(st, "st_file_attributes", 0)
    if not (paths.IS_WINDOWS and attrs & _FILE_ATTRIBUTE_READONLY):
        return
    from . import win32

    new_attrs = attrs & ~_FILE_ATTRIBUTE_READONLY & ~_FILE_ATTRIBUTE_DIRECTORY & ~_FILE_ATTRIBUTE_REPARSE_POINT
    win32.SetFileAttributesW(path, new_attrs or win32.FILE_ATTRIBUTE_NORMAL)


def error_kind(exc: OSError) -> str:
    """``locked``, ``denied``, ``missing`` ya da ``other``."""
    winerror = getattr(exc, "winerror", None)
    if winerror in _LOCK_WINERRORS or exc.errno == errno.EBUSY:
        return "locked"
    if winerror == 5 or isinstance(exc, PermissionError) or exc.errno in (errno.EACCES, errno.EPERM):
        return "denied"
    if isinstance(exc, FileNotFoundError):
        return "missing"
    return "other"


def _is_not_empty(exc: OSError) -> bool:
    return getattr(exc, "winerror", None) == 145 or exc.errno in (errno.ENOTEMPTY, errno.EEXIST)


def _postorder(root: str, root_st: os.stat_result, failures: FailureList) -> Iterator[tuple[str, os.stat_result]]:
    """Ağacı alttan üste dolaşır (önce içerik, sonra klasör); bağlantıların içine girmez. Özyinelemesizdir,
    böylece binlerce seviye iç içe klasörler de işlenebilir."""
    stack: list[tuple[str, os.stat_result, bool]] = [(root, root_st, False)]
    while stack:
        path, st, expanded = stack.pop()
        if _is_real_dir(st) and not expanded:
            stack.append((path, st, True))
            try:
                with os.scandir(path) as it:
                    entries = list(it)
            except FileNotFoundError:
                continue
            except OSError as exc:
                failures.append((path, exc))
                continue
            for entry in entries:
                try:
                    stack.append((entry.path, entry.stat(follow_symlinks=False), False))
                except FileNotFoundError:
                    continue
                except OSError as exc:
                    failures.append((entry.path, exc))
            continue
        yield path, st


def _has_failure_under(failures: FailureList, folder: str) -> bool:
    sep = "\\" if paths.IS_WINDOWS else "/"
    prefix = folder.rstrip(sep) + sep
    return any(p == folder or p.startswith(prefix) for p, _ in failures)


def _lstat(native: str) -> os.stat_result | None:
    try:
        return os.lstat(native)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if getattr(exc, "winerror", None) == 3:  # ERROR_PATH_NOT_FOUND
            return None
        raise


# --- İnceleme ---------------------------------------------------------------------------------------------

def recycle_problem(native: str) -> str | None:
    """Öğe Geri Dönüşüm Kutusu'na taşınamıyorsa nedeni."""
    if not paths.IS_WINDOWS:
        return "Geri Dönüşüm Kutusu yalnızca Windows'ta desteklenir"
    reason = paths.needs_extended_path(native)
    if reason:
        return f"Geri Dönüşüm Kutusu bu öğeyi alamıyor: {reason}"
    plain = paths.from_extended(native)
    if plain.startswith("\\\\"):
        return "Ağ konumlarında Geri Dönüşüm Kutusu yok"
    from . import win32

    if win32.GetDriveTypeW(plain[:3]) != win32.DRIVE_FIXED:
        return "Bu sürücüde (USB bellek, ağ sürücüsü vb.) Geri Dönüşüm Kutusu yok"
    return None


def inspect(path: str, scan_limit: int = lockers.MAX_SCAN) -> Inspection:
    native = paths.native(path)
    shown = paths.display(native)
    protected = paths.protection_reason(native, extra_protected=app_dirs())
    st = _lstat(native)
    if st is None:
        return Inspection(path=shown, exists=False, protected=protected)
    is_dir = _is_real_dir(st)
    info = Inspection(path=shown, exists=True, is_dir=is_dir, protected=protected,
                      recycle_problem=recycle_problem(native))
    if protected:
        return info
    files = list(lockers.iter_files(native, scan_limit)) if is_dir else [native]
    info.files_scanned = len(files)
    info.scan_truncated = is_dir and len(files) >= scan_limit
    try:
        info.lockers = lockers.find_lockers(files)
    except OSError:
        info.lockers = []
    return info


# --- Silme ------------------------------------------------------------------------------------------------

def _remove_tree(native: str) -> FailureList:
    failures: FailureList = []
    st = _lstat(native)
    if st is None:
        return failures
    for path, entry_st in _postorder(native, st, failures):
        try:
            _clear_readonly(path, entry_st)
            if _is_dir_entry(entry_st):
                os.rmdir(path)
            else:
                os.unlink(path)
        except FileNotFoundError:
            continue
        except OSError as exc:
            if _is_real_dir(entry_st) and _is_not_empty(exc) and _has_failure_under(failures, path):
                continue  # içindeki bir öğe silinemediği için boşalmadı; o öğe zaten raporlandı
            if _is_real_dir(entry_st) and any(p == path for p, _ in failures):
                continue
            failures.append((path, exc))
    return failures


def _find_lockers_for(native: str, failures: FailureList | None = None) -> list[Locker]:
    if failures:
        candidates = [p for p, _ in failures if not _isdir(p)] or [native]
        if _isdir(native) and len(candidates) < lockers.MAX_SCAN:
            # Klasörü açık tutan program, silinemeyen dosyalardan başka bir dosyayı kullanıyor olabilir.
            candidates += [p for p in lockers.iter_files(native, lockers.MAX_SCAN - len(candidates))]
    else:
        candidates = list(lockers.iter_files(native)) if _isdir(native) else [native]
    try:
        return lockers.find_lockers(dict.fromkeys(candidates))
    except OSError:
        return []


def _isdir(path: str) -> bool:
    st = _lstat(path)
    return st is not None and _is_real_dir(st)


def _locker_names(found: list[Locker]) -> str:
    names = list(dict.fromkeys(lk.label for lk in found))
    shown = ", ".join(names[:3])
    return shown + (f" ve {len(names) - 3} program daha" if len(names) > 3 else "")


def _diagnose(native: str, shown: str, failures: FailureList, is_dir: bool) -> Result:
    kinds = {error_kind(exc) for _, exc in failures}
    remaining = len(failures)
    prefix = f"{remaining} öğe silinemedi. " if is_dir else ""
    found = _find_lockers_for(native, failures) if kinds & {"locked", "denied"} else []
    if found:
        return Result(shown, Status.LOCKED, prefix + f"Kullanan program: {_locker_names(found)}. Programı kapatıp "
                                                      "tekrar deneyin.", found, remaining)
    if "locked" in kinds:
        hint = " (ör. bu klasörde açık bir komut satırı)" if is_dir else ""
        return Result(shown, Status.LOCKED, prefix + "Öğe kullanımda ama hangi programın kullandığı bulunamadı"
                      + hint + ". Bir hizmet ya da sürücü olabilir; “Yeniden başlatınca sil”i deneyin.",
                      [], remaining)
    if "denied" in kinds:
        if elevation.is_admin():
            return Result(shown, Status.ACCESS_DENIED, prefix + "Yönetici olarak da erişim reddedildi. "
                          "“Yeniden başlatınca sil”i deneyin.", [], remaining)
        return Result(shown, Status.NEEDS_ADMIN, prefix + "Erişim reddedildi. Yönetici olarak açıp tekrar deneyin; "
                      "izinler otomatik düzeltilir.", [], remaining)
    first = failures[0][1]
    return Result(shown, Status.FAILED, prefix + (first.strerror or str(first)), [], remaining)


def delete(path: str, permanent: bool, fix_permissions: bool = True) -> Result:
    """Öğeyi siler. ``permanent=False`` ise Geri Dönüşüm Kutusu'na taşır."""
    native = paths.native(path)
    shown = paths.display(native)
    reason = paths.protection_reason(native, extra_protected=app_dirs())
    if reason:
        return Result(shown, Status.PROTECTED, f"Korunan konum: {reason}. ForceDelete bunu silmez.")
    st = _lstat(native)
    if st is None:
        return Result(shown, Status.NOT_FOUND, "Öğe bulunamadı (zaten silinmiş olabilir).")
    if not permanent:
        problem = recycle_problem(native)
        if problem:
            return Result(shown, Status.NEEDS_PERMANENT, problem + ". Kalıcı olarak silinebilir.")
        return _recycle(native, shown, _is_real_dir(st), fix_permissions)
    return _permanent(native, shown, _is_real_dir(st), fix_permissions)


def _permanent(native: str, shown: str, is_dir: bool, fix_permissions: bool) -> Result:
    failures = _remove_tree(native)
    if not failures:
        return Result(shown, Status.DELETED, "Kalıcı olarak silindi.")
    result = _diagnose(native, shown, failures, is_dir)
    if result.status == Status.ACCESS_DENIED and fix_permissions:
        ownership.take_ownership(native, recursive=is_dir)
        failures = _remove_tree(native)
        if not failures:
            return Result(shown, Status.DELETED, "Sahiplik alınıp izinler düzeltildi ve kalıcı olarak silindi.")
        result = _diagnose(native, shown, failures, is_dir)
    return result


def _shell_recycle(plain: str) -> tuple[int, bool]:
    from . import win32

    buffer = ctypes.create_unicode_buffer(plain + "\0\0")
    op = win32.SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = win32.FO_DELETE
    op.pFrom = ctypes.addressof(buffer)
    op.pTo = None
    op.fFlags = (win32.FOF_ALLOWUNDO | win32.FOF_NOCONFIRMATION | win32.FOF_NOERRORUI | win32.FOF_SILENT
                 | win32.FOF_WANTNUKEWARNING)
    com = win32.CoInitializeEx(None, win32.COINIT_APARTMENTTHREADED)
    try:
        rc = win32.SHFileOperationW(ctypes.byref(op))
    finally:
        if com in (0, 1):  # S_OK, S_FALSE
            win32.CoUninitialize()
    return rc, bool(op.fAnyOperationsAborted)


def _probe(native: str) -> str:
    """Öğeyi silme izniyle açmayı dener: ``ok``, ``locked``, ``denied`` ya da ``other``."""
    from . import win32

    handle = win32.CreateFileW(native, win32.DELETE, win32.FILE_SHARE_ALL, None, win32.OPEN_EXISTING,
                               win32.FILE_FLAG_BACKUP_SEMANTICS | win32.FILE_FLAG_OPEN_REPARSE_POINT, None)
    if handle in (None, win32.INVALID_HANDLE_VALUE):
        return error_kind(win32.win_error())
    win32.CloseHandle(handle)
    return "ok"


def _recycle(native: str, shown: str, is_dir: bool, fix_permissions: bool, retried: bool = False) -> Result:
    plain = paths.from_extended(native)
    rc, aborted = _shell_recycle(plain)
    if _lstat(native) is None:
        return Result(shown, Status.RECYCLED, "Geri Dönüşüm Kutusu'na taşındı.")
    if aborted or rc == 1223:  # ERROR_CANCELLED
        return Result(shown, Status.CANCELLED, "İşlem iptal edildi.")
    found = _find_lockers_for(native)
    if found:
        return Result(shown, Status.LOCKED, f"Kullanan program: {_locker_names(found)}. Programı kapatıp tekrar "
                                            "deneyin.", found)
    probe = _probe(native)
    if probe == "denied":
        if elevation.is_admin():
            if fix_permissions and not retried:
                ownership.take_ownership(native, recursive=is_dir)
                return _recycle(native, shown, is_dir, fix_permissions, retried=True)
            return Result(shown, Status.ACCESS_DENIED, "Yönetici olarak da erişim reddedildi. Kalıcı silmeyi ya da "
                                                       "“Yeniden başlatınca sil”i deneyin.")
        return Result(shown, Status.NEEDS_ADMIN, "Erişim reddedildi. Yönetici olarak açıp tekrar deneyin; izinler "
                                                 "otomatik düzeltilir.")
    if probe == "locked":
        return Result(shown, Status.LOCKED, "Öğe kullanımda ama hangi programın kullandığı bulunamadı. "
                                            "“Yeniden başlatınca sil”i deneyin.")
    return Result(shown, Status.FAILED, f"Geri Dönüşüm Kutusu'na taşınamadı (kod {rc:#x}). İçindeki bazı "
                                        "öğelerde sorun olabilir; ayrıntı için “Kalıcı olarak sil”i deneyin.")


def schedule_on_reboot(path: str) -> Result:
    """Öğeyi (klasörse tüm içeriğiyle) bir sonraki Windows açılışında silinmek üzere işaretler."""
    native = paths.native(path)
    shown = paths.display(native)
    reason = paths.protection_reason(native, extra_protected=app_dirs())
    if reason:
        return Result(shown, Status.PROTECTED, f"Korunan konum: {reason}. ForceDelete bunu silmez.")
    st = _lstat(native)
    if st is None:
        return Result(shown, Status.NOT_FOUND, "Öğe bulunamadı (zaten silinmiş olabilir).")
    if not paths.IS_WINDOWS:
        return Result(shown, Status.FAILED, "Yalnızca Windows'ta desteklenir.")
    if not elevation.is_admin():
        return Result(shown, Status.NEEDS_ADMIN, "Yeniden başlatınca silmek için yönetici izni gerekir.")
    from . import win32

    failures: FailureList = []
    count = 0
    # Windows işaretlenen öğeleri sırayla siler: önce içerik, en son klasörün kendisi.
    for item, item_st in _postorder(native, st, failures):
        _clear_readonly(item, item_st)
        if win32.MoveFileExW(item, None, win32.MOVEFILE_DELAY_UNTIL_REBOOT):
            count += 1
        else:
            failures.append((item, win32.win_error(filename=item)))
    if failures:
        return Result(shown, Status.FAILED, f"{len(failures)} öğe işaretlenemedi: {failures[0][1].strerror}",
                      remaining=len(failures))
    return Result(shown, Status.SCHEDULED, "Bilgisayar yeniden başlatıldığında silinecek.")
