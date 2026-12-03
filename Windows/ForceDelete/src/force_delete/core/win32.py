"""Kullanılan Windows API'lerinin ctypes bağlamaları. Yalnızca Windows'ta içe aktarılmalıdır."""

from __future__ import annotations

import ctypes
from ctypes import wintypes as w

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
rstrtmgr = ctypes.WinDLL("rstrtmgr", use_last_error=True)
ole32 = ctypes.WinDLL("ole32", use_last_error=True)

# --- Hata kodları ----------------------------------------------------------------------------------------
ERROR_SUCCESS = 0
ERROR_FILE_NOT_FOUND = 2
ERROR_PATH_NOT_FOUND = 3
ERROR_ACCESS_DENIED = 5
ERROR_SHARING_VIOLATION = 32
ERROR_LOCK_VIOLATION = 33
ERROR_DIR_NOT_EMPTY = 145
ERROR_MORE_DATA = 234
ERROR_CANCELLED = 1223

# --- Dosya ------------------------------------------------------------------------------------------------
FILE_ATTRIBUTE_READONLY = 0x1
FILE_ATTRIBUTE_HIDDEN = 0x2
FILE_ATTRIBUTE_SYSTEM = 0x4
FILE_ATTRIBUTE_DIRECTORY = 0x10
FILE_ATTRIBUTE_NORMAL = 0x80
FILE_ATTRIBUTE_REPARSE_POINT = 0x400
INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF

MOVEFILE_DELAY_UNTIL_REBOOT = 0x4

DELETE = 0x00010000
FILE_SHARE_ALL = 0x1 | 0x2 | 0x4
OPEN_EXISTING = 3
FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

DRIVE_FIXED = 3

GetFileAttributesW = kernel32.GetFileAttributesW
GetFileAttributesW.argtypes = [w.LPCWSTR]
GetFileAttributesW.restype = w.DWORD

SetFileAttributesW = kernel32.SetFileAttributesW
SetFileAttributesW.argtypes = [w.LPCWSTR, w.DWORD]
SetFileAttributesW.restype = w.BOOL

MoveFileExW = kernel32.MoveFileExW
MoveFileExW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.DWORD]
MoveFileExW.restype = w.BOOL

GetDriveTypeW = kernel32.GetDriveTypeW
GetDriveTypeW.argtypes = [w.LPCWSTR]
GetDriveTypeW.restype = w.UINT

CreateFileW = kernel32.CreateFileW
CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
CreateFileW.restype = w.HANDLE

CloseHandle = kernel32.CloseHandle
CloseHandle.argtypes = [w.HANDLE]
CloseHandle.restype = w.BOOL

# --- Süreçler ---------------------------------------------------------------------------------------------
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 0x102

OpenProcess = kernel32.OpenProcess
OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
OpenProcess.restype = w.HANDLE

GetProcessTimes = kernel32.GetProcessTimes
GetProcessTimes.argtypes = [w.HANDLE, ctypes.POINTER(w.FILETIME), ctypes.POINTER(w.FILETIME),
                            ctypes.POINTER(w.FILETIME), ctypes.POINTER(w.FILETIME)]
GetProcessTimes.restype = w.BOOL

QueryFullProcessImageNameW = kernel32.QueryFullProcessImageNameW
QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
QueryFullProcessImageNameW.restype = w.BOOL

WaitForSingleObject = kernel32.WaitForSingleObject
WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
WaitForSingleObject.restype = w.DWORD

TerminateProcess = kernel32.TerminateProcess
TerminateProcess.argtypes = [w.HANDLE, w.UINT]
TerminateProcess.restype = w.BOOL

ProcessIdToSessionId = kernel32.ProcessIdToSessionId
ProcessIdToSessionId.argtypes = [w.DWORD, ctypes.POINTER(w.DWORD)]
ProcessIdToSessionId.restype = w.BOOL

# --- Pencereler -------------------------------------------------------------------------------------------
WM_CLOSE = 0x0010
GW_OWNER = 4
ASFW_ANY = 0xFFFFFFFF

WNDENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

EnumWindows = user32.EnumWindows
EnumWindows.argtypes = [WNDENUMPROC, w.LPARAM]
EnumWindows.restype = w.BOOL

GetWindowThreadProcessId = user32.GetWindowThreadProcessId
GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
GetWindowThreadProcessId.restype = w.DWORD

IsWindowVisible = user32.IsWindowVisible
IsWindowVisible.argtypes = [w.HWND]
IsWindowVisible.restype = w.BOOL

GetWindow = user32.GetWindow
GetWindow.argtypes = [w.HWND, w.UINT]
GetWindow.restype = w.HWND

PostMessageW = user32.PostMessageW
PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
PostMessageW.restype = w.BOOL

AllowSetForegroundWindow = user32.AllowSetForegroundWindow
AllowSetForegroundWindow.argtypes = [w.DWORD]
AllowSetForegroundWindow.restype = w.BOOL

# --- Kabuk ------------------------------------------------------------------------------------------------
FO_DELETE = 0x0003
FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040
FOF_NOERRORUI = 0x0400
FOF_WANTNUKEWARNING = 0x4000

SHCNE_ASSOCCHANGED = 0x08000000
SHCNF_IDLIST = 0x0000


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", w.HWND),
        ("wFunc", w.UINT),
        ("pFrom", ctypes.c_void_p),  # çift NUL ile biten liste; adres olarak verilir
        ("pTo", ctypes.c_void_p),
        ("fFlags", w.WORD),
        ("fAnyOperationsAborted", w.BOOL),
        ("hNameMappings", w.LPVOID),
        ("lpszProgressTitle", w.LPCWSTR),
    ]


SHFileOperationW = shell32.SHFileOperationW
SHFileOperationW.argtypes = [ctypes.POINTER(SHFILEOPSTRUCTW)]
SHFileOperationW.restype = ctypes.c_int

IsUserAnAdmin = shell32.IsUserAnAdmin
IsUserAnAdmin.argtypes = []
IsUserAnAdmin.restype = w.BOOL

ShellExecuteW = shell32.ShellExecuteW
ShellExecuteW.argtypes = [w.HWND, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_int]
ShellExecuteW.restype = w.HINSTANCE

SHChangeNotify = shell32.SHChangeNotify
SHChangeNotify.argtypes = [w.LONG, w.UINT, w.LPCVOID, w.LPCVOID]
SHChangeNotify.restype = None

COINIT_APARTMENTTHREADED = 0x2

CoInitializeEx = ole32.CoInitializeEx
CoInitializeEx.argtypes = [w.LPVOID, w.DWORD]
CoInitializeEx.restype = ctypes.c_long

CoUninitialize = ole32.CoUninitialize
CoUninitialize.argtypes = []
CoUninitialize.restype = None

# --- Restart Manager ----------------------------------------------------------------------------------------
CCH_RM_SESSION_KEY = 32
CCH_RM_MAX_APP_NAME = 255
CCH_RM_MAX_SVC_NAME = 63

RmUnknownApp = 0
RmMainWindow = 1
RmOtherWindow = 2
RmService = 3
RmExplorer = 4
RmConsole = 5
RmCritical = 1000


class RM_UNIQUE_PROCESS(ctypes.Structure):
    _fields_ = [("dwProcessId", w.DWORD), ("ProcessStartTime", w.FILETIME)]


class RM_PROCESS_INFO(ctypes.Structure):
    _fields_ = [
        ("Process", RM_UNIQUE_PROCESS),
        ("strAppName", w.WCHAR * (CCH_RM_MAX_APP_NAME + 1)),
        ("strServiceShortName", w.WCHAR * (CCH_RM_MAX_SVC_NAME + 1)),
        ("ApplicationType", ctypes.c_int),
        ("AppStatus", w.ULONG),
        ("TSSessionId", w.DWORD),
        ("bRestartable", w.BOOL),
    ]


RmStartSession = rstrtmgr.RmStartSession
RmStartSession.argtypes = [ctypes.POINTER(w.DWORD), w.DWORD, w.LPWSTR]
RmStartSession.restype = w.DWORD

RmRegisterResources = rstrtmgr.RmRegisterResources
RmRegisterResources.argtypes = [w.DWORD, w.UINT, ctypes.POINTER(w.LPCWSTR), w.UINT, ctypes.c_void_p, w.UINT,
                                ctypes.c_void_p]
RmRegisterResources.restype = w.DWORD

RmGetList = rstrtmgr.RmGetList
RmGetList.argtypes = [w.DWORD, ctypes.POINTER(w.UINT), ctypes.POINTER(w.UINT), ctypes.POINTER(RM_PROCESS_INFO),
                      ctypes.POINTER(w.DWORD)]
RmGetList.restype = w.DWORD

RmEndSession = rstrtmgr.RmEndSession
RmEndSession.argtypes = [w.DWORD]
RmEndSession.restype = w.DWORD


def filetime_to_int(ft: w.FILETIME) -> int:
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime


def last_error() -> int:
    return ctypes.get_last_error()


def win_error(code: int | None = None, filename: str | None = None) -> OSError:
    code = last_error() if code is None else code
    err = ctypes.WinError(code)
    if filename is not None:
        err.filename = filename
    return err
