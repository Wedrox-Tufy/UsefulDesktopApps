"""Kullanılan Win32 API fonksiyonlarının ctypes tanımları.

64 bit Windows'ta tanıtıcılar (HANDLE/HWND) işaretçi boyutundadır; bu yüzden her fonksiyonun
``restype``/``argtypes`` değerleri açıkça tanımlanır.
"""

import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

HWND = wintypes.HWND
HANDLE = wintypes.HANDLE
UINT = wintypes.UINT
BOOL = wintypes.BOOL
DWORD = wintypes.DWORD
SIZE_T = ctypes.c_size_t
LPVOID = wintypes.LPVOID
MSG = wintypes.MSG


def _fn(dll, name, restype, *argtypes):
    func = getattr(dll, name)
    func.restype = restype
    func.argtypes = argtypes
    return func


# -- Pano ---------------------------------------------------------------- #
GetClipboardSequenceNumber = _fn(user32, "GetClipboardSequenceNumber", DWORD)
OpenClipboard = _fn(user32, "OpenClipboard", BOOL, HWND)
CloseClipboard = _fn(user32, "CloseClipboard", BOOL)
EmptyClipboard = _fn(user32, "EmptyClipboard", BOOL)
IsClipboardFormatAvailable = _fn(user32, "IsClipboardFormatAvailable", BOOL, UINT)
GetClipboardData = _fn(user32, "GetClipboardData", HANDLE, UINT)
SetClipboardData = _fn(user32, "SetClipboardData", HANDLE, UINT, HANDLE)
RegisterClipboardFormatW = _fn(user32, "RegisterClipboardFormatW", UINT, wintypes.LPCWSTR)
GetClipboardOwner = _fn(user32, "GetClipboardOwner", HWND)

GlobalAlloc = _fn(kernel32, "GlobalAlloc", HANDLE, UINT, SIZE_T)
GlobalLock = _fn(kernel32, "GlobalLock", LPVOID, HANDLE)
GlobalUnlock = _fn(kernel32, "GlobalUnlock", BOOL, HANDLE)
GlobalSize = _fn(kernel32, "GlobalSize", SIZE_T, HANDLE)
GlobalFree = _fn(kernel32, "GlobalFree", HANDLE, HANDLE)

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

# -- Pencereler / odak ---------------------------------------------------- #
CreateWindowExW = _fn(
    user32, "CreateWindowExW", HWND, DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, HWND, wintypes.HMENU,
    wintypes.HINSTANCE, LPVOID,
)
DestroyWindow = _fn(user32, "DestroyWindow", BOOL, HWND)
GetForegroundWindow = _fn(user32, "GetForegroundWindow", HWND)
SetForegroundWindow = _fn(user32, "SetForegroundWindow", BOOL, HWND)
BringWindowToTop = _fn(user32, "BringWindowToTop", BOOL, HWND)
IsWindow = _fn(user32, "IsWindow", BOOL, HWND)
IsIconic = _fn(user32, "IsIconic", BOOL, HWND)
ShowWindow = _fn(user32, "ShowWindow", BOOL, HWND, ctypes.c_int)
GetWindowThreadProcessId = _fn(user32, "GetWindowThreadProcessId", DWORD, HWND, ctypes.POINTER(DWORD))
AttachThreadInput = _fn(user32, "AttachThreadInput", BOOL, DWORD, DWORD, BOOL)
GetCurrentThreadId = _fn(kernel32, "GetCurrentThreadId", DWORD)
GetCurrentProcessId = _fn(kernel32, "GetCurrentProcessId", DWORD)

HWND_MESSAGE = HWND(-3)
SW_RESTORE = 9

# -- İşlemler -------------------------------------------------------------- #
OpenProcess = _fn(kernel32, "OpenProcess", HANDLE, DWORD, BOOL, DWORD)
QueryFullProcessImageNameW = _fn(
    kernel32, "QueryFullProcessImageNameW", BOOL, HANDLE, DWORD, wintypes.LPWSTR, ctypes.POINTER(DWORD)
)
CloseHandle = _fn(kernel32, "CloseHandle", BOOL, HANDLE)
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

# -- Kısayollar / mesaj döngüsü ------------------------------------------- #
RegisterHotKey = _fn(user32, "RegisterHotKey", BOOL, HWND, ctypes.c_int, UINT, UINT)
UnregisterHotKey = _fn(user32, "UnregisterHotKey", BOOL, HWND, ctypes.c_int)
GetMessageW = _fn(user32, "GetMessageW", BOOL, ctypes.POINTER(MSG), HWND, UINT, UINT)
PeekMessageW = _fn(user32, "PeekMessageW", BOOL, ctypes.POINTER(MSG), HWND, UINT, UINT, UINT)
PostThreadMessageW = _fn(user32, "PostThreadMessageW", BOOL, DWORD, UINT, wintypes.WPARAM, wintypes.LPARAM)

WM_QUIT = 0x0012
WM_HOTKEY = 0x0312
WM_APP = 0x8000
ERROR_HOTKEY_ALREADY_REGISTERED = 1409


# -- Klavye girdisi -------------------------------------------------------- #
class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_int32), ("dy", ctypes.c_int32), ("mouseData", ctypes.c_uint32),
        ("dwFlags", ctypes.c_uint32), ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_size_t),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_uint16), ("wScan", ctypes.c_uint16), ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_uint32), ("wParamL", ctypes.c_uint16), ("wParamH", ctypes.c_uint16)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("u", _INPUTUNION)]


INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
VK_CONTROL = 0x11
VK_V = 0x56

SendInput = _fn(user32, "SendInput", UINT, UINT, ctypes.POINTER(INPUT), ctypes.c_int)
