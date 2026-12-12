import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QPoint, QSize
from PySide6.QtGui import QRegion
from PySide6.QtWidgets import QApplication

from pet_app.pet_widget import PetState, PetWidget, STATE_ANIMATION_MAP
from pet_app.sprites import Animation, SpriteLibrary, resource_path


class EmptyWindowProvider:
    def list_surfaces(self, exclude_handle=None):
        return []


class SpriteLibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def test_preloads_catalog_frames_and_scales_for_hidpi(self):
        library = SpriteLibrary(100, device_pixel_ratio=2.0)

        frames = library.frames("side_walk")
        self.assertIsNotNone(frames)
        self.assertEqual(len(frames), 6)
        self.assertEqual(frames[0].pixmap.width(), 184)
        self.assertEqual(frames[0].pixmap.height(), 200)
        self.assertEqual(frames[0].pixmap.devicePixelRatio(), 2.0)
        self.assertFalse(frames[0].mask.contains(QPoint(0, 0)))
        self.assertIsNotNone(library.frames("side_walk", mirrored=True))

        library.set_size(120, device_pixel_ratio=1.0)
        resized = library.frames("side_walk")
        self.assertEqual(resized[0].pixmap.size(), QSize(110, 120))

    def test_missing_frame_uses_related_animation_frame(self):
        source_dir = resource_path("assets")
        filenames = ["side_idle_01.png"] + [
            f"side_walk_{index:02d}.png" for index in range(2, 7)
        ]
        with TemporaryDirectory() as directory:
            target_dir = Path(directory)
            for filename in filenames:
                shutil.copyfile(source_dir / filename, target_dir / filename)
            with self.assertLogs("pet_app.sprites", level="WARNING"):
                library = SpriteLibrary(100, assets_dir=target_dir)

        frames = library.frames("side_walk")
        self.assertIsNotNone(frames)
        self.assertEqual(len(frames), 6)

    def test_play_once_animation_calls_completion_callback_once(self):
        library = SpriteLibrary(100)
        frames = library.frames(
            "prop_ball",
            logical_size=QSize(12, 12),
            device_pixel_ratio=1.0,
        )
        finished = []
        animation = Animation(
            frames,
            fps=2.0,
            loop=False,
            on_finished=lambda: finished.append(True),
        )

        self.assertTrue(animation.advance(0.5))
        self.assertEqual(animation.frame_index, 1)
        self.assertTrue(animation.advance(1.0))
        self.assertEqual(animation.frame_index, 2)
        self.assertTrue(animation.finished)
        self.assertEqual(finished, [True])
        self.assertFalse(animation.advance(1.0))
        self.assertEqual(finished, [True])

    def test_pet_widget_uses_mirrored_sprites_and_transient_poses(self):
        pet = PetWidget(100, EmptyWindowProvider())
        pet._timer.stop()
        pet._surface_timer.stop()
        self.addCleanup(pet.close)

        self.assertEqual(set(STATE_ANIMATION_MAP), set(PetState))
        self.assertEqual(pet._animation_key, ("side_sit", True))
        self.assertFalse(pet.mask().isEmpty())
        self.assertFalse(pet.mask().contains(QPoint(0, 0)))

        frame_mask = QRegion(pet._current_sprite_frame().mask)
        pet._toy_carrying = True
        pet._update_mask()
        self.assertEqual(pet._current_sprite_frame().mask, frame_mask)
        pet._toy_carrying = False

        pet.direction = 1
        pet._sync_animation()
        self.assertEqual(pet._animation_key, ("side_sit", False))
        pet.dragging = True
        pet._sync_animation()
        self.assertEqual(pet._animation_key, ("side_dragged", False))
        pet.dragging = False
        pet._falling = True
        pet._sync_animation()
        self.assertEqual(pet._animation_key, ("side_fall", False))


if __name__ == "__main__":
    unittest.main()
