"""Win32 implementations for top-level window discovery and cursor movement."""

import ctypes
import os
from ctypes import wintypes

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QGuiApplication

from pet_app.platforms.common import WindowSurface


DWMWA_CLOAKED = 14
MONITOR_DEFAULTTONEAREST = 2


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class MONITORINFOEX(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


class WindowsWindowProvider:
    MIN_WIDTH = 120
    MIN_HEIGHT = 40
    IGNORED_CLASSES = {
        "Shell_TrayWnd",
        "Shell_SecondaryTrayWnd",
        "Progman",
        "WorkerW",
    }

    def __init__(self):
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        try:
            self.dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
            self.dwmapi.DwmGetWindowAttribute.argtypes = [
                wintypes.HWND,
                wintypes.DWORD,
                ctypes.c_void_p,
                wintypes.DWORD,
            ]
            self.dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
        except OSError:
            self.dwmapi = None
        self._configure_apis()

    def _configure_apis(self):
        self._window_callback_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
        )
        self.user32.EnumWindows.argtypes = [
            self._window_callback_type,
            wintypes.LPARAM,
        ]
        self.user32.EnumWindows.restype = wintypes.BOOL
        self.user32.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user32.IsWindowVisible.restype = wintypes.BOOL
        self.user32.IsIconic.argtypes = [wintypes.HWND]
        self.user32.IsIconic.restype = wintypes.BOOL
        self.user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
        self.user32.GetWindowRect.restype = wintypes.BOOL
        self.user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        ]
        self.user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        self.user32.GetWindowTextLengthW.restype = ctypes.c_int
        self.user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.GetWindowTextW.restype = ctypes.c_int
        self.user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.GetClassNameW.restype = ctypes.c_int
        self.user32.MonitorFromRect.argtypes = [ctypes.POINTER(RECT), wintypes.DWORD]
        self.user32.MonitorFromRect.restype = wintypes.HANDLE
        self.user32.GetMonitorInfoW.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(MONITORINFOEX),
        ]
        self.user32.GetMonitorInfoW.restype = wintypes.BOOL

    def list_surfaces(self, exclude_handle: int | None = None) -> list[WindowSurface]:
        windows: list[WindowSurface] = []
        current_pid = os.getpid()

        @self._window_callback_type
        def visit(hwnd, _):
            handle = int(hwnd)
            if handle == exclude_handle or not self.user32.IsWindowVisible(hwnd):
                return True
            if self.user32.IsIconic(hwnd):
                return True
            if self.dwmapi is not None:
                cloaked = wintypes.DWORD()
                result = self.dwmapi.DwmGetWindowAttribute(
                    hwnd,
                    DWMWA_CLOAKED,
                    ctypes.byref(cloaked),
                    ctypes.sizeof(cloaked),
                )
                if result == 0 and cloaked.value:
                    return True

            process_id = wintypes.DWORD()
            self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
            if process_id.value == current_pid:
                return True

            class_name = ctypes.create_unicode_buffer(256)
            self.user32.GetClassNameW(hwnd, class_name, len(class_name))
            if class_name.value in self.IGNORED_CLASSES:
                return True

            native_bounds = RECT()
            if not self.user32.GetWindowRect(hwnd, ctypes.byref(native_bounds)):
                return True
            width = native_bounds.right - native_bounds.left
            height = native_bounds.bottom - native_bounds.top
            if width < self.MIN_WIDTH or height < self.MIN_HEIGHT:
                return True

            title_length = self.user32.GetWindowTextLengthW(hwnd)
            title_buffer = ctypes.create_unicode_buffer(title_length + 1)
            self.user32.GetWindowTextW(hwnd, title_buffer, len(title_buffer))
            bounds = _native_rect_to_qt(self.user32, native_bounds)
            windows.append(WindowSurface(handle, bounds, title_buffer.value))
            return True

        if not self.user32.EnumWindows(visit, 0):
            error = ctypes.get_last_error()
            if error:
                raise ctypes.WinError(error)
        return windows


class WindowsCursorController:
    """Move the pointer without synthesizing mouse clicks or button presses."""

    def __init__(self):
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        self.user32.GetCursorPos.restype = wintypes.BOOL
        self.user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
        self.user32.SetCursorPos.restype = wintypes.BOOL

    def check_permission(self) -> None:
        return

    def get_position(self) -> QPoint:
        point = wintypes.POINT()
        if not self.user32.GetCursorPos(ctypes.byref(point)):
            raise ctypes.WinError(ctypes.get_last_error())
        return _native_point_to_qt(self.user32, point.x, point.y)

    def set_position(self, point: QPoint) -> None:
        x, y = _qt_point_to_native(self.user32, point)
        if not self.user32.SetCursorPos(x, y):
            raise ctypes.WinError(ctypes.get_last_error())


def _monitor_info(user32, native_rect: RECT) -> MONITORINFOEX | None:
    monitor = user32.MonitorFromRect(
        ctypes.byref(native_rect),
        MONITOR_DEFAULTTONEAREST,
    )
    if not monitor:
        return None
    info = MONITORINFOEX()
    info.cbSize = ctypes.sizeof(info)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return None
    return info


def _qt_screen(device_name: str):
    short_name = device_name.rsplit("\\", 1)[-1].casefold()
    for screen in QGuiApplication.screens():
        if screen.name().rsplit("\\", 1)[-1].casefold() == short_name:
            return screen
    return None


def _native_rect_to_qt(user32, native_rect: RECT) -> QRect:
    info = _monitor_info(user32, native_rect)
    screen = _qt_screen(info.szDevice) if info is not None else None
    if screen is None or info is None:
        return QRect(
            native_rect.left,
            native_rect.top,
            native_rect.right - native_rect.left,
            native_rect.bottom - native_rect.top,
        )
    ratio = screen.devicePixelRatio()
    logical_screen = screen.geometry()
    return QRect(
        round(logical_screen.left() + (native_rect.left - info.rcMonitor.left) / ratio),
        round(logical_screen.top() + (native_rect.top - info.rcMonitor.top) / ratio),
        round((native_rect.right - native_rect.left) / ratio),
        round((native_rect.bottom - native_rect.top) / ratio),
    )


def _native_point_to_qt(user32, x: int, y: int) -> QPoint:
    rect = RECT(x, y, x + 1, y + 1)
    info = _monitor_info(user32, rect)
    screen = _qt_screen(info.szDevice) if info is not None else None
    if screen is None or info is None:
        return QPoint(x, y)
    ratio = screen.devicePixelRatio()
    logical_screen = screen.geometry()
    return QPoint(
        round(logical_screen.left() + (x - info.rcMonitor.left) / ratio),
        round(logical_screen.top() + (y - info.rcMonitor.top) / ratio),
    )


def _qt_point_to_native(user32, point: QPoint) -> tuple[int, int]:
    for screen in QGuiApplication.screens():
        if screen.geometry().contains(point):
            name = screen.name().rsplit("\\", 1)[-1].casefold()
            info = _monitor_for_screen(user32, name)
            if info is not None:
                ratio = screen.devicePixelRatio()
                return (
                    round(info.rcMonitor.left + (point.x() - screen.geometry().left()) * ratio),
                    round(info.rcMonitor.top + (point.y() - screen.geometry().top()) * ratio),
                )
    return point.x(), point.y()


def _monitor_for_screen(user32, short_name: str) -> MONITORINFOEX | None:
    monitors: list[MONITORINFOEX] = []
    callback_type = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(RECT), wintypes.LPARAM
    )

    @callback_type
    def visit(monitor, _dc, _rect, _data):
        info = MONITORINFOEX()
        info.cbSize = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            if info.szDevice.rsplit("\\", 1)[-1].casefold() == short_name:
                monitors.append(info)
                return False
        return True

    enum_display_monitors = user32.EnumDisplayMonitors
    enum_display_monitors.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(RECT),
        callback_type,
        wintypes.LPARAM,
    ]
    enum_display_monitors.restype = wintypes.BOOL
    enum_display_monitors(None, None, visit, 0)
    return monitors[0] if monitors else None
