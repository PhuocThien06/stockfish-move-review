"""Window bounds in the same coordinate space as Tk on Windows."""
import ctypes
import sys
from ctypes import wintypes


def monitor_work_area(window_id):
    if sys.platform != "win32":
        return None

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    user32 = ctypes.windll.user32
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
    hwnd = user32.GetAncestor(window_id, 2) or window_id
    monitor = user32.MonitorFromWindow(hwnd, 2)
    info = MonitorInfo()
    info.cbSize = ctypes.sizeof(info)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return None
    rect = info.rcWork
    return (rect.left, rect.top, rect.right, rect.bottom)


def fit_window_bounds(x, y, width, height, area):
    left, top, right, bottom = area
    width = min(width, max(1, right - left - 16))
    height = min(height, max(1, bottom - top - 48))
    return (max(left, min(x, right - width)),
            max(top, min(y, bottom - height - 32)), width, height)
