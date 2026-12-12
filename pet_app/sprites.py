"""Sprite loading, scaling, caching, and frame playback for the pet artwork."""

import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QBitmap, QImage, QPainter, QPixmap, QRegion

logger = logging.getLogger(__name__)


ANIMATION_FRAME_COUNTS = {
    "side_idle": 4,
    "side_walk": 6,
    "side_sit": 4,
    "side_sleep": 4,
    "side_hop": 6,
    "side_fall": 2,
    "side_dragged": 4,
    "side_happy": 6,
    "side_wave": 4,
    "side_grab": 6,
    "front_idle": 4,
    "front_sit": 4,
    "front_sleep": 4,
    "front_happy": 6,
    "front_wave": 4,
    "prop_ball": 3,
    "prop_heart": 4,
    "prop_carrot": 1,
}

ANIMATION_CONFIG = {
    "side_idle": (3.0, True),
    "side_walk": (10.0, True),
    "side_sit": (3.0, True),
    "side_sleep": (2.0, True),
    "side_hop": (12.0, False),
    "side_fall": (8.0, True),
    "side_dragged": (8.0, True),
    "side_happy": (10.0, True),
    "side_wave": (5.0, True),
    "side_grab": (8.0, True),
    "front_idle": (3.0, True),
    "front_sit": (3.0, True),
    "front_sleep": (2.0, True),
    "front_happy": (10.0, True),
    "front_wave": (5.0, True),
    "prop_ball": (10.0, True),
    "prop_heart": (8.0, False),
    "prop_carrot": (1.0, True),
}

_FALLBACKS = {
    "side_idle": ("front_idle",),
    "side_walk": ("side_idle",),
    "side_sit": ("side_idle",),
    "side_sleep": ("front_sleep", "side_sit"),
    "side_hop": ("side_happy", "side_idle"),
    "side_fall": ("side_hop", "side_idle"),
    "side_dragged": ("side_sit", "side_idle"),
    "side_happy": ("side_idle",),
    "side_wave": ("front_wave", "side_idle"),
    "side_grab": ("side_happy", "side_idle"),
    "front_idle": ("side_idle",),
    "front_sit": ("side_sit", "front_idle"),
    "front_sleep": ("side_sleep", "front_idle"),
    "front_happy": ("side_happy", "front_idle"),
    "front_wave": ("side_wave", "front_idle"),
    "prop_ball": (),
    "prop_heart": (),
    "prop_carrot": (),
}


def resource_path(relative_path: str | Path) -> Path:
    """Resolve a bundled resource in development and PyInstaller builds."""
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        return Path(bundle_root) / relative_path
    return Path(__file__).resolve().parent.parent / relative_path


@dataclass(frozen=True)
class SpriteFrame:
    pixmap: QPixmap
    mask: QRegion


class SpriteLibrary:
    """Preload source frames and cache smooth, baseline-aligned display copies."""

    def __init__(
        self,
        pet_size: int,
        device_pixel_ratio: float = 1.0,
        assets_dir: str | Path | None = None,
    ):
        self.assets_dir = Path(assets_dir) if assets_dir else resource_path("assets")
        self._images: dict[str, QImage] = {}
        self._frame_cache: dict[
            tuple[str, int, int, float, bool], tuple[SpriteFrame, ...] | None
        ] = {}
        self.pet_size = 0
        self.device_pixel_ratio = 1.0
        self._load_source_images()
        self.set_size(pet_size, device_pixel_ratio)

    @staticmethod
    def expected_filenames() -> tuple[str, ...]:
        return tuple(
            f"{name}_{index:02d}.png"
            for name, count in ANIMATION_FRAME_COUNTS.items()
            for index in range(1, count + 1)
        )

    def _load_source_images(self) -> None:
        for filename in self.expected_filenames():
            path = self.assets_dir / filename
            if not path.is_file():
                logger.warning("Missing sprite frame: %s", path)
                continue
            image = QImage(str(path))
            if image.isNull():
                logger.warning("Could not load sprite frame: %s", path)
                continue
            if not image.hasAlphaChannel():
                logger.warning("Sprite frame has no alpha channel: %s", path)
                continue
            self._images[filename] = image

    def set_size(self, pet_size: int, device_pixel_ratio: float = 1.0) -> None:
        """Rebuild display-size caches while keeping source images in memory."""
        self.pet_size = max(1, int(pet_size))
        self.device_pixel_ratio = max(0.5, float(device_pixel_ratio))
        self._frame_cache.clear()
        for name in ANIMATION_FRAME_COUNTS:
            self.frames(name)
            if name.startswith("side_"):
                self.frames(name, mirrored=True)

    def _default_size(self, name: str) -> QSize:
        if name.startswith(("side_", "front_")):
            return QSize(max(1, round(self.pet_size * 0.92)), self.pet_size)
        if name == "prop_ball":
            diameter = max(12, round(self.pet_size * 0.38))
            return QSize(diameter, diameter)
        if name == "prop_heart":
            diameter = max(12, round(self.pet_size * 0.28))
            return QSize(diameter, diameter)
        if name == "prop_carrot":
            return QSize(
                max(12, round(self.pet_size * 0.28)),
                max(16, round(self.pet_size * 0.38)),
            )
        raise KeyError(f"Unknown sprite animation: {name}")

    def frames(
        self,
        name: str,
        logical_size: QSize | None = None,
        device_pixel_ratio: float | None = None,
        mirrored: bool = False,
    ) -> tuple[SpriteFrame, ...] | None:
        """Return a cached frame sequence, or None when no fallback is available."""
        if name not in ANIMATION_FRAME_COUNTS:
            raise KeyError(f"Unknown sprite animation: {name}")
        size = logical_size or self._default_size(name)
        ratio = max(
            0.5,
            float(
                self.device_pixel_ratio
                if device_pixel_ratio is None
                else device_pixel_ratio
            ),
        )
        cache_key = (name, size.width(), size.height(), ratio, mirrored)
        if cache_key in self._frame_cache:
            return self._frame_cache[cache_key]

        result: list[SpriteFrame] = []
        count = ANIMATION_FRAME_COUNTS[name]
        for index in range(count):
            image = self._source_frame(name, index, set())
            if image is None:
                continue
            if mirrored:
                flip = getattr(image, "flipped", None)
                image = (
                    flip(Qt.Orientation.Horizontal)
                    if flip is not None
                    else image.mirrored(True, False)
                )
            result.append(self._make_frame(image, size, ratio))
        frames = tuple(result) if result else None
        self._frame_cache[cache_key] = frames
        return frames

    def frame(
        self,
        name: str,
        index: int = 0,
        logical_size: QSize | None = None,
        device_pixel_ratio: float | None = None,
        mirrored: bool = False,
    ) -> SpriteFrame | None:
        frames = self.frames(name, logical_size, device_pixel_ratio, mirrored)
        return frames[index % len(frames)] if frames else None

    def _source_frame(self, name: str, index: int, visited: set[str]) -> QImage | None:
        if name in visited:
            return None
        visited.add(name)
        filename = f"{name}_{(index % ANIMATION_FRAME_COUNTS[name]) + 1:02d}.png"
        image = self._images.get(filename)
        if image is not None:
            return image
        for fallback_name in _FALLBACKS[name]:
            fallback_index = index % ANIMATION_FRAME_COUNTS[fallback_name]
            image = self._source_frame(fallback_name, fallback_index, visited)
            if image is not None:
                logger.warning(
                    "Using %s frame %02d as fallback for missing %s",
                    fallback_name,
                    fallback_index + 1,
                    filename,
                )
                return image
        return None

    @staticmethod
    def _make_frame(image: QImage, logical_size: QSize, ratio: float) -> SpriteFrame:
        logical_scaled_size = image.size().scaled(
            logical_size, Qt.AspectRatioMode.KeepAspectRatio
        )
        logical_x = (logical_size.width() - logical_scaled_size.width()) // 2
        logical_y = logical_size.height() - logical_scaled_size.height()
        logical_canvas = QImage(
            logical_size,
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        logical_canvas.fill(Qt.GlobalColor.transparent)
        logical_painter = QPainter(logical_canvas)
        logical_painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        logical_painter.drawImage(
            logical_x,
            logical_y,
            image.scaled(
                logical_scaled_size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ),
        )
        logical_painter.end()

        physical_size = QSize(
            max(1, round(logical_size.width() * ratio)),
            max(1, round(logical_size.height() * ratio)),
        )
        physical_scaled_size = image.size().scaled(
            physical_size, Qt.AspectRatioMode.KeepAspectRatio
        )
        physical_x = (physical_size.width() - physical_scaled_size.width()) // 2
        physical_y = physical_size.height() - physical_scaled_size.height()
        physical_canvas = QImage(
            physical_size,
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        physical_canvas.fill(Qt.GlobalColor.transparent)
        physical_painter = QPainter(physical_canvas)
        physical_painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        physical_painter.drawImage(
            physical_x,
            physical_y,
            image.scaled(
                physical_scaled_size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ),
        )
        physical_painter.end()
        pixmap = QPixmap.fromImage(physical_canvas)
        pixmap.setDevicePixelRatio(ratio)
        mask = QRegion(QBitmap.fromImage(logical_canvas.createAlphaMask()))
        return SpriteFrame(pixmap, mask)


class Animation:
    """Advance a sprite sequence at a fixed fps, looping or finishing once."""

    def __init__(
        self,
        frames: tuple[SpriteFrame, ...] | None,
        fps: float,
        loop: bool = True,
        on_finished: Callable[[], None] | None = None,
    ):
        self.frames = frames or ()
        self.fps = max(0.1, float(fps))
        self.loop = loop
        self.on_finished = on_finished
        self.elapsed = 0.0
        self.frame_index = 0
        self.finished = False

    @property
    def current_frame(self) -> SpriteFrame | None:
        return self.frames[self.frame_index] if self.frames else None

    @property
    def progress(self) -> float:
        duration = len(self.frames) / self.fps
        return min(1.0, self.elapsed / duration) if duration else 1.0

    def advance(self, delta_seconds: float) -> bool:
        if not self.frames or self.finished:
            return False
        previous_index = self.frame_index
        self.elapsed += max(0.0, delta_seconds)
        if self.loop:
            self.frame_index = int(self.elapsed * self.fps) % len(self.frames)
            if self.elapsed >= len(self.frames) / self.fps:
                self.elapsed %= len(self.frames) / self.fps
        else:
            duration = len(self.frames) / self.fps
            if self.elapsed >= duration:
                self.elapsed = duration
                self.frame_index = len(self.frames) - 1
                self.finished = True
                if self.on_finished is not None:
                    self.on_finished()
            else:
                self.frame_index = min(
                    len(self.frames) - 1,
                    int(self.elapsed * self.fps),
                )
        return self.frame_index != previous_index
