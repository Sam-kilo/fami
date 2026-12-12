"""Common factory for platform-specific visible window discovery."""

import logging
import sys
from typing import Protocol

from pet_app.platforms.common import WindowSurface

logger = logging.getLogger(__name__)


class WindowSurfaceProvider(Protocol):
    def list_surfaces(self, exclude_handle: int | None = None) -> list[WindowSurface]:
        ...


class EmptyWindowSurfaceProvider:
    """Fallback used on platforms without a window-list adapter."""

    def list_surfaces(self, exclude_handle: int | None = None) -> list[WindowSurface]:
        return []


def create_window_surface_provider() -> WindowSurfaceProvider:
    if sys.platform == "win32":
        from pet_app.platforms.windows import WindowsWindowProvider

        return WindowsWindowProvider()
    if sys.platform == "darwin":
        try:
            from pet_app.platforms.macos import MacOSWindowProvider

            return MacOSWindowProvider()
        except ImportError:
            logger.exception("PyObjC Quartz is unavailable; window walking is disabled")
    return EmptyWindowSurfaceProvider()
