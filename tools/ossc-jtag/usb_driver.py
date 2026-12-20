"""Read-only Windows Plug and Play diagnostics for connected USB devices."""
from __future__ import annotations

import ctypes
import os
import re
from ctypes import wintypes
from dataclasses import dataclass

# USB-Blaster variants and USB-Blaster II interfaces before and after loading.
CABLE_ID = re.compile(r"^USB\\VID_09FB&PID_(?:6001|6002|6003|6010|6810)(?:&|\\)", re.I)
CABLE_NAME = re.compile(r"USB[- ]Blaster|FPGA (?:USB )?Download Cable", re.I)


@dataclass(frozen=True)
class Driver:
    instance: str
    name: str
    service: str
    flags: int
    problem: int

    @property
    def ready(self):
        return bool(self.service and self.flags & 0x8 and not self.flags & 0x400 and self.problem == 0)

    @property
    def winusb_ready(self):
        return self.ready and self.service.lower() == "winusb"

    @property
    def summary(self):
        state = "started" if self.ready else f"unavailable (PnP code {self.problem}, flags 0x{self.flags:08X})"
        return f"{self.name} · driver {self.service or 'missing'} · {state}"


class DevInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("ClassGuid", ctypes.c_byte * 16),
                ("DevInst", wintypes.DWORD), ("Reserved", ctypes.c_size_t)]


class ShellExecuteInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE),
    ]


def run_elevated_zadig(executable) -> int | None:
    """Launch Zadig using the Windows UAC prompt and wait for it to close."""
    if os.name != "nt":
        raise OSError("WinUSB setup requires Windows.")
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    launch = shell.ShellExecuteExW
    launch.argtypes = [ctypes.POINTER(ShellExecuteInfo)]
    launch.restype = wintypes.BOOL
    wait = kernel.WaitForSingleObject
    wait.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    wait.restype = wintypes.DWORD
    get_exit_code = kernel.GetExitCodeProcess
    get_exit_code.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    get_exit_code.restype = wintypes.BOOL
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL

    executable = executable.resolve()
    info = ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040 | 0x00000100  # SEE_MASK_NOCLOSEPROCESS, SEE_MASK_NOASYNC
    info.lpVerb = "runas"
    info.lpFile = str(executable)
    info.lpDirectory = str(executable.parent)
    info.nShow = 1  # SW_SHOWNORMAL
    if not launch(ctypes.byref(info)):
        error = ctypes.get_last_error()
        if error == 1223:  # ERROR_CANCELLED
            return None
        raise ctypes.WinError(error)
    if not info.hProcess:
        raise OSError("Windows did not return a handle for Zadig.")
    try:
        if wait(info.hProcess, 0xFFFFFFFF) != 0:  # INFINITE, WAIT_OBJECT_0
            raise ctypes.WinError(ctypes.get_last_error())
        code = wintypes.DWORD()
        if not get_exit_code(info.hProcess, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        return code.value
    finally:
        close(info.hProcess)


def present_drivers() -> list[Driver]:
    if os.name != "nt":
        raise OSError("USB driver diagnostics require Windows.")
    setup = ctypes.WinDLL("setupapi", use_last_error=True)
    cfg = ctypes.WinDLL("cfgmgr32", use_last_error=True)
    ptr = ctypes.POINTER
    dword, handle, void = wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p

    def api(lib, name, args, restype):
        fn = getattr(lib, name)
        fn.argtypes, fn.restype = args, restype
        return fn

    get_set = api(setup, "SetupDiGetClassDevsW", [void, wintypes.LPCWSTR, handle, dword], handle)
    destroy = api(setup, "SetupDiDestroyDeviceInfoList", [handle], wintypes.BOOL)
    enum = api(setup, "SetupDiEnumDeviceInfo", [handle, dword, ptr(DevInfo)], wintypes.BOOL)
    get_id = api(setup, "SetupDiGetDeviceInstanceIdW",
                 [handle, ptr(DevInfo), wintypes.LPWSTR, dword, ptr(dword)], wintypes.BOOL)
    get_prop = api(setup, "SetupDiGetDeviceRegistryPropertyW",
                   [handle, ptr(DevInfo), dword, ptr(dword), void, dword, ptr(dword)], wintypes.BOOL)
    status = api(cfg, "CM_Get_DevNode_Status", [ptr(dword), ptr(dword), dword, dword], dword)
    devs = get_set(None, None, None, 0x06)  # DIGCF_PRESENT | DIGCF_ALLCLASSES
    if devs == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())

    def prop(info, key):
        size = dword()
        get_prop(devs, ctypes.byref(info), key, None, None, 0, ctypes.byref(size))
        if not size.value:
            return ""
        buf = ctypes.create_unicode_buffer((size.value + 1) // 2)
        if get_prop(devs, ctypes.byref(info), key, None, buf, ctypes.sizeof(buf), None):
            return buf.value
        return ""

    drivers = []
    try:
        index = 0
        while True:
            info = DevInfo()
            info.cbSize = ctypes.sizeof(info)
            if not enum(devs, index, ctypes.byref(info)):
                if ctypes.get_last_error() == 259:  # ERROR_NO_MORE_ITEMS
                    break
                raise ctypes.WinError(ctypes.get_last_error())
            index += 1
            instance = ctypes.create_unicode_buffer(512)  # MAX_DEVICE_ID_LEN = 200
            if not get_id(devs, ctypes.byref(info), instance, len(instance), None):
                raise ctypes.WinError(ctypes.get_last_error())
            if not instance.value.upper().startswith("USB\\"):
                continue
            name = prop(info, 0x0C) or prop(info, 0x00)  # FRIENDLYNAME, DEVICEDESC
            if not (CABLE_ID.search(instance.value) or CABLE_NAME.search(name)):
                continue
            flags, problem = dword(), dword()
            result = status(ctypes.byref(flags), ctypes.byref(problem), info.DevInst, 0)
            if result:
                raise OSError(f"Cannot query PnP status for {instance.value} (CONFIGRET {result}).")
            drivers.append(Driver(instance.value, name or "USB-Blaster", prop(info, 4), flags.value, problem.value))
    finally:
        destroy(devs)
    return drivers


