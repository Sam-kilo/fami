"""Validate the expected sprite files and optionally preview their animations."""

import argparse
import sys
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from pet_app.sprites import (
    ANIMATION_CONFIG,
    ANIMATION_FRAME_COUNTS,
    Animation,
    SpriteLibrary,
    resource_path,
)


def check_assets(assets_dir: Path) -> bool:
    missing: list[str] = []
    invalid: list[str] = []
    no_alpha: list[str] = []
    dimensions: dict[tuple[int, int], list[str]] = {}

    for animation, count in ANIMATION_FRAME_COUNTS.items():
        for index in range(1, count + 1):
            filename = f"{animation}_{index:02d}.png"
            path = assets_dir / filename
            if not path.is_file():
                missing.append(filename)
                continue
            reader = QImageReader(str(path))
            if bytes(reader.format()).lower() != b"png":
                invalid.append(filename)
                continue
            image = reader.read()
            if image.isNull():
                invalid.append(filename)
                continue
            dimensions.setdefault((image.width(), image.height()), []).append(filename)
            if not image.hasAlphaChannel():
                no_alpha.append(filename)

    expected_count = sum(ANIMATION_FRAME_COUNTS.values())
    found_count = expected_count - len(missing)
    print(f"Asset directory: {assets_dir}")
    print(f"Expected frames: {expected_count}; found: {found_count}")
    if dimensions:
        print("Image dimensions: " + ", ".join(
            f"{width}x{height} ({len(files)} files)"
            for (width, height), files in sorted(dimensions.items())
        ))

    problems = False
    for label, files in (
        ("Missing", missing),
        ("Not a readable PNG", invalid),
        ("Missing alpha channel", no_alpha),
    ):
        if files:
            problems = True
            print(f"{label}: " + ", ".join(files))
    if len(dimensions) > 1:
        problems = True
        print("Inconsistent dimensions:")
        for (width, height), files in sorted(dimensions.items()):
            print(f"  {width}x{height}: " + ", ".join(files))
    if not problems:
        print("All expected frames are readable PNGs with alpha and consistent dimensions.")
    return not problems


class AssetPreview(QWidget):
    """Cycle through each animation in a compact Qt preview window."""

    def __init__(self, library: SpriteLibrary):
        super().__init__()
        self.setWindowTitle("Fami Bunny Sprite Preview")
        self.setFixedSize(300, 330)
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMinimumSize(260, 260)
        self.caption = QLabel()
        self.caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self)
        layout.addWidget(self.image_label)
        layout.addWidget(self.caption)

        self._library = library
        self._names = list(ANIMATION_FRAME_COUNTS)
        self._name_index = 0
        self._elapsed = 0.0
        self._animation: Animation | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._advance)
        self._select_animation()
        self._timer.start()

    def _select_animation(self) -> None:
        name = self._names[self._name_index]
        self._elapsed = 0.0
        frames = self._library.frames(
            name,
            logical_size=QSize(240, 240),
            device_pixel_ratio=self.devicePixelRatioF(),
        )
        fps, loop = ANIMATION_CONFIG[name]
        self._animation = Animation(frames, fps, loop)
        if self._animation.current_frame is None:
            self.image_label.clear()
            self.caption.setText(f"{name} (missing)")
        else:
            self.caption.setText(name)
            self._show_frame()

    def _show_frame(self) -> None:
        if self._animation is None or self._animation.current_frame is None:
            return
        self.image_label.setPixmap(self._animation.current_frame.pixmap)

    def _advance(self) -> None:
        if self._animation is None:
            return
        dt = self._timer.interval() / 1000.0
        self._elapsed += dt
        if self._animation.advance(dt):
            self._show_frame()
        fps, _loop = ANIMATION_CONFIG[self._names[self._name_index]]
        duration = len(self._animation.frames) / fps
        if self._elapsed >= max(0.8, duration * 2.0):
            self._name_index = (self._name_index + 1) % len(self._names)
            self._select_animation()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--assets-dir",
        type=Path,
        default=resource_path("assets"),
        help="directory containing the individual sprite PNGs",
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="open a small window that cycles through all animations",
    )
    arguments = parser.parse_args()
    valid = check_assets(arguments.assets_dir)
    if not arguments.preview:
        return 0 if valid else 1

    application = QApplication.instance() or QApplication(sys.argv[:1])
    screen = application.primaryScreen()
    pixel_ratio = screen.devicePixelRatio() if screen is not None else 1.0
    library = SpriteLibrary(240, pixel_ratio, assets_dir=arguments.assets_dir)
    preview = AssetPreview(library)
    preview.show()
    exit_code = application.exec()
    return exit_code if valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
