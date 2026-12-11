"""Read-only NVML readout (power, limits, clocks, temperature, limit reasons) through ctypes."""
from __future__ import annotations

import ctypes
import os
from ctypes import byref, c_char, c_uint, c_ulonglong, c_void_p

REASONS = [
    (0x1, "idle"), (0x2, "app clocks"), (0x4, "power cap"), (0x8, "HW slowdown"),
    (0x10, "sync boost"), (0x20, "SW thermal"), (0x40, "HW thermal"), (0x80, "power brake"),
    (0x100, "display clock"), (0x400, "voltage/clock ceiling"),
]


def decode_reasons(mask: int | None) -> str:
    if mask is None:
        return "-"
    names = [n for bit, n in REASONS if mask & bit]
    rest = mask & ~sum(b for b, _ in REASONS)
    if rest:
        names.append(hex(rest))
    return ", ".join(names) or "none"


class _PciInfo(ctypes.Structure):
    _fields_ = [("busIdLegacy", c_char * 16), ("domain", c_uint), ("bus", c_uint), ("device", c_uint),
                ("pciDeviceId", c_uint), ("pciSubSystemId", c_uint), ("busId", c_char * 32)]


class NVML:
    def __init__(self, lib):
        self.nv = lib
        if lib.nvmlInit_v2() != 0:
            raise OSError("nvmlInit failed")

    @classmethod
    def open(cls) -> "NVML | None":
        root = os.environ.get("SystemRoot", r"C:\Windows")
        for p in (os.path.join(root, "System32", "nvml.dll"), r"C:\Program Files\NVIDIA Corporation\NVSMI\nvml.dll"):
            if os.path.exists(p):
                try:
                    return cls(ctypes.CDLL(p))
                except OSError:
                    return None
        return None

    def handle_for_location(self, location: str):
        """NVML handle whose PCI bus:device matches vbios-loader's location such as '01:00.0'."""
        n = c_uint()
        if self.nv.nvmlDeviceGetCount_v2(byref(n)) != 0:
            return None
        for i in range(n.value):
            h = c_void_p()
            if self.nv.nvmlDeviceGetHandleByIndex_v2(i, byref(h)) != 0:
                continue
            pci = _PciInfo()
            if self.nv.nvmlDeviceGetPciInfo_v3(h, byref(pci)) == 0:
                if f"{pci.bus:02x}:{pci.device:02x}.0" == location.lower():
                    return h
        return None

    def _uint(self, fn, h, *pre):
        v = c_uint()
        return v.value if getattr(self.nv, fn)(h, *pre, byref(v)) == 0 else None

    def vbios_version(self, h) -> str | None:
        buf = ctypes.create_string_buffer(64)
        return buf.value.decode() if self.nv.nvmlDeviceGetVbiosVersion(h, buf, 64) == 0 else None

    def sample(self, h) -> dict:
        lo, hi = c_uint(), c_uint()
        cons = self.nv.nvmlDeviceGetPowerManagementLimitConstraints(h, byref(lo), byref(hi)) == 0
        reasons = c_ulonglong()
        fn = getattr(self.nv, "nvmlDeviceGetCurrentClocksEventReasons", None) or \
            self.nv.nvmlDeviceGetCurrentClocksThrottleReasons
        mw = lambda v: None if v is None else v / 1000.0
        return {
            "power_w": mw(self._uint("nvmlDeviceGetPowerUsage", h)),
            "limit_w": mw(self._uint("nvmlDeviceGetEnforcedPowerLimit", h)),
            "default_w": mw(self._uint("nvmlDeviceGetPowerManagementDefaultLimit", h)),
            "max_w": hi.value / 1000.0 if cons else None,
            "sm_mhz": self._uint("nvmlDeviceGetClockInfo", h, 1),
            "mem_mhz": self._uint("nvmlDeviceGetClockInfo", h, 2),
            "temp_c": self._uint("nvmlDeviceGetTemperature", h, 0),
            "reasons": reasons.value if fn(h, byref(reasons)) == 0 else None,
        }
