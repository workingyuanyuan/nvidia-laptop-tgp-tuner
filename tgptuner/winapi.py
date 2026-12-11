"""Small Windows helpers: admin check, UAC launch, boot time, AC/battery state, restart."""
from __future__ import annotations

import ctypes
import subprocess
import time
from ctypes import wintypes

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_sh32 = ctypes.WinDLL("shell32", use_last_error=True)
_k32.GetTickCount64.restype = ctypes.c_ulonglong
_k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.WaitForSingleObject.restype = wintypes.DWORD
_k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]

SEE_MASK_NOCLOSEPROCESS = 0x40
ERROR_CANCELLED = 1223
WAIT_TIMEOUT = 0x102


class UacCancelled(Exception):
    pass


class _SEI(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def is_admin() -> bool:
    try:
        return bool(_sh32.IsUserAnAdmin())
    except OSError:
        return False


class Process:
    """A started process we can poll: either a UAC-launched handle or a Popen."""

    def __init__(self, handle=None, popen=None):
        self.handle, self.popen = handle, popen

    def poll(self) -> int | None:
        if self.popen is not None:
            return self.popen.poll()
        if _k32.WaitForSingleObject(self.handle, 0) == WAIT_TIMEOUT:
            return None
        code = wintypes.DWORD()
        _k32.GetExitCodeProcess(self.handle, ctypes.byref(code))
        _k32.CloseHandle(self.handle)
        self.popen = _Done(code.value)
        return code.value


class _Done:
    def __init__(self, code):
        self.code = code

    def poll(self):
        return self.code


def start_admin(argv: list[str]) -> Process:
    """Start argv with Administrator rights: directly if we have them, otherwise through UAC."""
    if is_admin():
        return Process(popen=subprocess.Popen(argv, creationflags=0x08000000))
    sei = _SEI(cbSize=ctypes.sizeof(_SEI), fMask=SEE_MASK_NOCLOSEPROCESS, lpVerb="runas",
               lpFile=argv[0], lpParameters=subprocess.list2cmdline(argv[1:]), nShow=0)
    if not _sh32.ShellExecuteExW(ctypes.byref(sei)):
        err = ctypes.get_last_error()
        if err == ERROR_CANCELLED:
            raise UacCancelled()
        raise ctypes.WinError(err)
    return Process(handle=sei.hProcess)


def boot_time() -> float:
    """Wall-clock time of the last real boot (a Fast Startup 'Shut down' does not reset it)."""
    return time.time() - _k32.GetTickCount64() / 1000.0


class _SPS(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", wintypes.DWORD), ("BatteryFullLifeTime", wintypes.DWORD)]


def power_source() -> tuple[bool | None, int | None]:
    """(on AC power, battery percent)."""
    s = _SPS()
    if not _k32.GetSystemPowerStatus(ctypes.byref(s)):
        return None, None
    ac = {0: False, 1: True}.get(s.ACLineStatus)
    pct = None if s.BatteryLifePercent == 255 else s.BatteryLifePercent
    return ac, pct


def restart_windows() -> None:
    subprocess.Popen(["shutdown", "/r", "/t", "0"], creationflags=0x08000000)


def ui_language() -> str:
    try:
        lang = _k32.GetUserDefaultUILanguage()
    except OSError:
        return "en"
    return "zh-TW" if lang & 0x3FF == 0x04 else "en"
