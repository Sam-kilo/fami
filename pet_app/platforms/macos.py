"""Quartz implementations for visible windows and cursor control."""

import os

from PySide6.QtCore import QPoint, QRect

from pet_app.platforms.common import WindowSurface


class MacOSWindowProvider:
    MIN_WIDTH = 120
    MIN_HEIGHT = 40
    IGNORED_OWNERS = {"dock", "window server"}

    def __init__(self):
        try:
            import Quartz
        except ImportError as error:
            raise OSError(
                "Install pyobjc-framework-Quartz to enable macOS window walking."
            ) from error
        self._quartz = Quartz

    def list_surfaces(self, exclude_handle: int | None = None) -> list[WindowSurface]:
        quartz = self._quartz
        entries = quartz.CGWindowListCopyWindowInfo(
            quartz.kCGWindowListOptionOnScreenOnly,
            quartz.kCGNullWindowID,
        )
        if entries is None:
            return []

        current_pid = os.getpid()
        surfaces = []
        for entry in entries:
            owner = str(entry.get(quartz.kCGWindowOwnerName, ""))
            if owner.casefold() in self.IGNORED_OWNERS:
                continue
            if entry.get(quartz.kCGWindowOwnerPID) == current_pid:
                continue
            handle = entry.get(quartz.kCGWindowNumber)
            if handle == exclude_handle:
                continue
            if entry.get(quartz.kCGWindowLayer, 0) != 0:
                continue
            if entry.get(quartz.kCGWindowAlpha, 1.0) < 0.05:
                continue

            raw_bounds = entry.get(quartz.kCGWindowBounds, {})
            x = float(raw_bounds.get("X", 0))
            y = float(raw_bounds.get("Y", 0))
            width = float(raw_bounds.get("Width", 0))
            height = float(raw_bounds.get("Height", 0))
            if width < self.MIN_WIDTH or height < self.MIN_HEIGHT:
                continue
            bounds = QRect(round(x), round(y), round(width), round(height))
            title = str(entry.get(quartz.kCGWindowName, ""))
            surfaces.append(WindowSurface(handle, bounds, title))
        return surfaces


class MacOSCursorController:
    PERMISSION_MESSAGE = (
        "Fami Bunny needs Accessibility permission to playfully move the cursor. "
        "Open System Settings > Privacy & Security > Accessibility and enable "
        "Fami Bunny (or the Terminal/IDE running it), then restart the app."
    )

    def check_permission(self) -> None:
        try:
            import ApplicationServices
        except ImportError as error:
            raise PermissionError(
                "Cursor control requires pyobjc-framework-ApplicationServices."
            ) from error
        if not ApplicationServices.AXIsProcessTrusted():
            raise PermissionError(self.PERMISSION_MESSAGE)

    def get_position(self) -> QPoint:
        import Quartz

        event = Quartz.CGEventCreate(None)
        if event is None:
            raise OSError("macOS could not read the current cursor position.")
        location = Quartz.CGEventGetLocation(event)
        return QPoint(round(location.x), round(location.y))

    def set_position(self, point: QPoint) -> None:
        import Quartz

        event = Quartz.CGEventCreateMouseEvent(
            None,
            Quartz.kCGEventMouseMoved,
            Quartz.CGPointMake(point.x(), point.y()),
            Quartz.kCGMouseButtonLeft,
        )
        if event is None:
            raise OSError("macOS could not create a cursor movement event.")
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
