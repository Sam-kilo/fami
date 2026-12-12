import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QMouseEvent, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import QApplication

from pet_app.games.catch_carrots import CatchCarrotsGame
from pet_app.games.find_bunny import FindBunnyGame
from pet_app.pet_widget import (
    DRAG_CURSOR_SPEED_FILTER,
    DRAG_MAX_CURSOR_SPEED,
    DRAG_MAX_ANGLE_DEGREES,
    DRAG_MAX_RELEASE_SPEED,
    DRAG_RELEASE_VELOCITY_FRACTION,
    FALL_STRETCH_MAX_SPEED,
    FALL_STRETCH_START_SPEED,
    LANDING_SQUASH_MAX_IMPACT_SPEED,
    LANDING_SQUASH_MAX_AMOUNT,
    LANDING_SQUASH_MIN_AMOUNT,
    LANDING_SQUASH_MIN_IMPACT_SPEED,
    LANDING_SQUASH_SPRING_FREQUENCY_HZ,
    PetState as AnimationState,
    PetWidget,
)
from pet_app.platforms.common import WindowSurface
from pet_app.settings_dialog import SettingsDialog
from pet_app.state import PetState
from pet_app.toy import ToyWidget


class EmptyProvider:
    def __init__(self, surfaces=()):
        self.surfaces = list(surfaces)

    def list_surfaces(self, exclude_handle=None):
        return list(self.surfaces)


def mouse_event(event_type, point, button, buttons, global_point=None):
    if global_point is None:
        global_point = point
    return QMouseEvent(
        event_type,
        QPointF(point),
        QPointF(global_point),
        button,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )


class Part3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def test_rewards_are_bounded_and_only_increase_stats(self):
        state = PetState(mood=98, affection=40)

        state.reward(mood=10, affection=8)
        self.assertEqual((state.mood, state.affection), (100, 48))

        state.reward(mood=-5, affection=-5)
        self.assertEqual((state.mood, state.affection), (100, 48))

    def test_attention_wave_and_petting_animation_render(self):
        pet = PetWidget(100, EmptyProvider())
        pet._timer.stop()
        pet._surface_timer.stop()

        pet.set_attention_seeking(True)
        self.assertEqual(pet.state, AnimationState.ATTENTION_SEEKING)
        pet.react_happily()
        self.assertEqual(pet.state, AnimationState.HAPPY)

        pixmap = QPixmap(pet.size())
        painter = QPainter(pixmap)
        pet.render(painter, QPoint())
        painter.end()
        self.assertGreater(pet._sparkles_until, time.monotonic())
        pet.close()

    def test_landing_squash_scales_with_impact_and_pivots_at_feet(self):
        pet = PetWidget(100, EmptyProvider())
        pet._timer.stop()
        pet._surface_timer.stop()
        screen = self.application.primaryScreen()
        bounds = screen.availableGeometry()
        pet._active_screen = screen
        pet.position_x = bounds.center().x() - pet.width_px / 2.0
        pet.position_y = bounds.center().y()

        pet._start_landing_squash(LANDING_SQUASH_MIN_IMPACT_SPEED)
        self.assertAlmostEqual(pet._landing_squash_amount, LANDING_SQUASH_MIN_AMOUNT)
        scale_x, scale_y = pet._sprite_scale_factors()
        self.assertAlmostEqual(scale_x, 1.0 + LANDING_SQUASH_MIN_AMOUNT * 0.8)
        self.assertAlmostEqual(scale_y, 1.0 - LANDING_SQUASH_MIN_AMOUNT)

        pet._start_landing_squash(LANDING_SQUASH_MAX_IMPACT_SPEED)
        self.assertAlmostEqual(pet._landing_squash_amount, LANDING_SQUASH_MAX_AMOUNT)
        pet._landing_effect_elapsed = 1.0 / (2.0 * LANDING_SQUASH_SPRING_FREQUENCY_HZ)
        scale_x, scale_y = pet._sprite_scale_factors()
        self.assertAlmostEqual(scale_x, 0.92, places=2)
        self.assertAlmostEqual(scale_y, 1.10, places=2)

        pad_left, pad_top, _, _ = pet._canvas_padding()
        foot = pet._normal_sprite_transform().map(
            QPointF(pet.width_px / 2.0, float(pet.height_px))
        )
        self.assertAlmostEqual(foot.x(), pad_left + pet.width_px / 2.0)
        self.assertAlmostEqual(foot.y(), pad_top + pet.height_px)
        bounds_in_canvas = pet._normal_sprite_transform().mapRect(
            QRectF(0, 0, pet.width_px, pet.height_px)
        )
        self.assertGreaterEqual(bounds_in_canvas.left(), 0.0)
        self.assertGreaterEqual(bounds_in_canvas.top(), 0.0)
        self.assertLessEqual(bounds_in_canvas.right(), pet.width())
        self.assertLessEqual(bounds_in_canvas.bottom(), pet.height())
        pet.close()

    def test_fast_fall_stretch_and_setting_toggle(self):
        pet = PetWidget(100, EmptyProvider())
        pet._timer.stop()
        pet._surface_timer.stop()
        screen = self.application.primaryScreen()
        bounds = screen.availableGeometry()
        pet._active_screen = screen
        pet.position_x = bounds.center().x() - pet.width_px / 2.0
        pet.position_y = bounds.center().y()
        pet._falling = True
        pet.velocity_y = FALL_STRETCH_START_SPEED
        pet._sync_impact_canvas()
        self.assertEqual(pet._sprite_scale_factors(), (1.0, 1.0))

        pet.velocity_y = FALL_STRETCH_MAX_SPEED
        scale_x, scale_y = pet._sprite_scale_factors()
        self.assertAlmostEqual(scale_x, 0.92, places=2)
        self.assertAlmostEqual(scale_y, 1.10, places=2)

        pet.set_landing_squash_enabled(False)
        self.assertFalse(pet._impact_canvas_active)
        self.assertEqual(pet._sprite_scale_factors(), (pet._visual_scale, pet._visual_scale))
        pet.close()

    def test_fall_landing_starts_effect_without_delaying_walking(self):
        pet = PetWidget(100, EmptyProvider())
        pet._timer.stop()
        pet._surface_timer.stop()
        screen = self.application.primaryScreen()
        bounds = screen.availableGeometry()
        pet._active_screen = screen
        pet.position_x = bounds.center().x() - pet.width_px / 2.0
        floor = bounds.bottom() + 1 - pet.height_px
        pet.position_y = float(floor - 1)
        pet.velocity_y = 500.0
        pet._falling = True

        pet._tick_fall(0.05)

        self.assertFalse(pet._falling)
        self.assertIsNotNone(pet._landing_effect_elapsed)
        self.assertGreater(pet._landing_squash_amount, LANDING_SQUASH_MIN_AMOUNT)
        self.assertEqual(pet.position_y, float(floor))
        self.assertTrue(pet._impact_canvas_active)

        pet.direction = 1
        start_x = pet.position_x
        pet._tick_walk(0.1)
        self.assertGreater(pet.position_x, start_x)
        self.assertEqual(pet.position_y, float(floor))
        self.assertEqual(pet.pos().y() + pet._canvas_padding()[1], round(floor))
        pet.close()

    def test_hop_completion_starts_landing_effect(self):
        pet = PetWidget(100, EmptyProvider())
        pet._timer.stop()
        pet._surface_timer.stop()
        screen = self.application.primaryScreen().availableGeometry()
        surface = WindowSurface(
            "hop-landing",
            QRect(screen.left() + 80, screen.bottom() - 180, 400, 80),
            "Landing",
        )
        pet._hop_start = (float(surface.bounds.left()), float(surface.bounds.top()))
        pet._hop_target = (
            float(surface.bounds.left()),
            float(surface.bounds.top() - pet.height_px),
        )
        pet._hop_duration = 0.8
        pet._hop_arc = 30.0
        pet._target_surface_id = surface.identifier
        pet._target_surface = surface
        pet.state_elapsed = pet._hop_duration

        pet._tick_hop()

        self.assertIsNotNone(pet._landing_effect_elapsed)
        self.assertEqual(pet.position_y, surface.bounds.top() - pet.height_px)
        pet.close()

    def test_settings_dialog_returns_landing_squash_toggle(self):
        settings = {
            "pet_size": 100,
            "sound_enabled": True,
            "landing_squash_enabled": False,
        }
        with patch("pet_app.settings_dialog.startup.is_enabled", return_value=False):
            dialog = SettingsDialog(settings)

        self.assertFalse(dialog.landing_squash_checkbox.isChecked())
        self.assertFalse(dialog.values()["landing_squash_enabled"])
        dialog.close()

    def test_click_pets_bunny_but_drag_does_not(self):
        pet = PetWidget(100, EmptyProvider())
        pet._timer.stop()
        pet._surface_timer.stop()
        pets = []
        pet.petted.connect(lambda: pets.append(True))
        point = QPoint(20, 20)

        pet.mousePressEvent(
            mouse_event(
                QEvent.Type.MouseButtonPress,
                point,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
            )
        )
        pet.mouseReleaseEvent(
            mouse_event(
                QEvent.Type.MouseButtonRelease,
                point,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
            )
        )
        self.assertEqual(pets, [True])

        pet.mousePressEvent(
            mouse_event(
                QEvent.Type.MouseButtonPress,
                point,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
            )
        )
        pet.mouseMoveEvent(
            mouse_event(
                QEvent.Type.MouseMove,
                QPoint(80, 20),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.LeftButton,
            )
        )
        pet.mouseReleaseEvent(
            mouse_event(
                QEvent.Type.MouseButtonRelease,
                QPoint(80, 20),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
            )
        )
        self.assertEqual(pets, [True])
        pet.close()

    def test_drag_tracks_grab_point_and_rotates_inside_padded_canvas(self):
        pet = PetWidget(100, EmptyProvider())
        pet._timer.stop()
        pet._surface_timer.stop()
        pet.position_x = 150.0
        pet.position_y = 100.0
        pet.move(150, 100)
        grab_local = QPoint(30, 18)
        grab_global = QPoint(180, 118)

        pet.mousePressEvent(
            mouse_event(
                QEvent.Type.MouseButtonPress,
                grab_local,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                grab_global,
            )
        )
        cursor = QPoint(250, 148)
        pet.mouseMoveEvent(
            mouse_event(
                QEvent.Type.MouseMove,
                QPoint(100, 48),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.LeftButton,
                cursor,
            )
        )

        self.assertTrue(pet.dragging)
        self.assertEqual(pet._animation_key[0], "side_dragged")
        self.assertAlmostEqual(pet.position_x, cursor.x() - grab_local.x())
        self.assertAlmostEqual(pet.position_y, cursor.y() - grab_local.y())
        pad_left, pad_top, _, _ = pet._drag_padding
        anchor_on_screen = pet.pos() + QPoint(
            pad_left + grab_local.x(),
            pad_top + grab_local.y(),
        )
        self.assertEqual(anchor_on_screen, cursor)

        rotated_bounds = pet._drag_sprite_transform().mapRect(
            QRectF(0, 0, pet.width_px, pet.height_px)
        )
        self.assertGreaterEqual(rotated_bounds.left(), 0.0)
        self.assertGreaterEqual(rotated_bounds.top(), 0.0)
        self.assertLessEqual(rotated_bounds.right(), pet.width())
        self.assertLessEqual(rotated_bounds.bottom(), pet.height())

        pet._advance_drag_swing(1.0 / 30.0)
        self.assertGreater(pet._drag_angle, 0.0)
        self.assertLessEqual(abs(pet._drag_angle), DRAG_MAX_ANGLE_DEGREES)
        transformed_body = pet._drag_sprite_transform().map(
            QPointF(grab_local.x(), grab_local.y() + 30)
        )
        self.assertLess(transformed_body.x(), pad_left + grab_local.x())
        for _ in range(60):
            pet._drag_velocity_x = DRAG_MAX_CURSOR_SPEED
            pet._advance_drag_swing(1.0 / 30.0)
        self.assertGreater(
            pet._drag_angle,
            DRAG_MAX_ANGLE_DEGREES - 0.01,
        )
        self.assertLessEqual(
            pet._drag_angle,
            DRAG_MAX_ANGLE_DEGREES,
        )
        rotated_bounds = pet._drag_sprite_transform().mapRect(
            QRectF(0, 0, pet.width_px, pet.height_px)
        )
        self.assertGreaterEqual(rotated_bounds.left(), 0.0)
        self.assertGreaterEqual(rotated_bounds.top(), 0.0)
        self.assertLessEqual(rotated_bounds.right(), pet.width())
        self.assertLessEqual(rotated_bounds.bottom(), pet.height())
        expected_mask = pet._drag_sprite_transform().map(
            QRegion(pet._current_sprite_frame().mask)
        ).intersected(QRegion(pet.rect()))
        pet._update_mask()
        self.assertEqual(pet.mask(), expected_mask)

        bounds = pet._active_screen.availableGeometry()
        pet.position_x = float(bounds.left() - pad_left - 20)
        pet.position_y = float(bounds.top() - pad_top - 20)
        pet._clamp_to_screen()
        canvas = QRect(pet.pos(), pet.size())
        self.assertGreaterEqual(canvas.left(), bounds.left())
        self.assertGreaterEqual(canvas.top(), bounds.top())
        self.assertLessEqual(canvas.right(), bounds.right())
        self.assertLessEqual(canvas.bottom(), bounds.bottom())
        pet.close()

    def test_release_unwinds_swing_and_hands_capped_velocity_to_fall(self):
        pet = PetWidget(100, EmptyProvider())
        pet._timer.stop()
        pet._surface_timer.stop()
        pet.position_x = 150.0
        pet.position_y = 100.0
        pet.move(150, 100)
        grab = QPoint(30, 18)
        start = QPoint(180, 118)
        pet.mousePressEvent(
            mouse_event(
                QEvent.Type.MouseButtonPress,
                grab,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                start,
            )
        )
        cursor = QPoint(230, 148)
        pet.mouseMoveEvent(
            mouse_event(
                QEvent.Type.MouseMove,
                QPoint(80, 48),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.LeftButton,
                cursor,
            )
        )
        pet._drag_angle = -18.0
        pet._drag_velocity_x = 200.0
        pet._drag_velocity_y = -100.0
        pet._drag_last_point = QPoint(cursor)
        pet._drag_last_time = time.monotonic() - 1.0

        pet.mouseReleaseEvent(
            mouse_event(
                QEvent.Type.MouseButtonRelease,
                QPoint(80, 48),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
                cursor,
            )
        )

        self.assertFalse(pet.dragging)
        self.assertTrue(pet._release_unwind)
        self.assertTrue(pet._drag_canvas_active)
        self.assertAlmostEqual(
            pet._release_velocity_x,
            200.0
            * (1.0 - DRAG_CURSOR_SPEED_FILTER)
            * DRAG_RELEASE_VELOCITY_FRACTION,
        )
        self.assertAlmostEqual(
            pet._release_velocity_y,
            -100.0
            * (1.0 - DRAG_CURSOR_SPEED_FILTER)
            * DRAG_RELEASE_VELOCITY_FRACTION,
        )
        self.assertLessEqual(abs(pet._release_velocity_x), DRAG_MAX_RELEASE_SPEED)
        capped_velocity = pet._capped_release_velocity(
            DRAG_MAX_CURSOR_SPEED,
            DRAG_MAX_CURSOR_SPEED,
        )
        self.assertAlmostEqual(
            (capped_velocity[0] ** 2 + capped_velocity[1] ** 2) ** 0.5,
            DRAG_MAX_RELEASE_SPEED,
        )

        for _ in range(30):
            pet._tick_frame()
            if not pet._drag_canvas_active:
                break

        self.assertFalse(pet._drag_canvas_active)
        self.assertFalse(pet._release_unwind)
        self.assertTrue(pet._falling)
        self.assertAlmostEqual(pet._drag_angle, 0.0)
        self.assertNotEqual(pet.velocity_x, 0.0)
        pet.close()

    def test_toy_bounces_from_window_top(self):
        screen = self.application.primaryScreen().availableGeometry()
        surface = WindowSurface(
            "toy-platform",
            QRect(screen.left() + 40, screen.top() + 260, 440, 180),
            "Platform",
        )
        toy = ToyWidget(EmptyProvider([surface]))
        toy._timer.stop()
        toy._surface_timer.stop()
        toy.place_at(QPoint(surface.bounds.left() + 80, surface.bounds.top() - 10))
        toy._timer.stop()
        toy._surface_timer.stop()
        toy._x = float(surface.bounds.left() + 80)
        toy._y = float(surface.bounds.top() - toy.height() - 3)
        toy._velocity_y = 300
        toy._settled = False
        toy._window_surfaces = [surface]

        toy._tick()

        self.assertEqual(toy._support_id, "toy-platform")
        self.assertLess(toy._velocity_y, 0)
        self.assertEqual(toy._y, surface.bounds.top() - toy.height())
        toy.close()

    def test_mini_games_have_short_limits_and_report_wins(self):
        carrots = CatchCarrotsGame()
        carrots._clock.stop()
        carrots.board._tick.stop()
        carrots.board._spawn.stop()
        carrot_result = []
        carrots.completed.connect(carrot_result.append)
        carrots.board._score = carrots.board.TARGET_SCORE - 1
        carrots.board._carrots = [{"x": 50.0, "y": 50.0, "speed": 0.0}]
        carrots.board.mousePressEvent(
            mouse_event(
                QEvent.Type.MouseButtonPress,
                QPoint(50, 50),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
            )
        )
        self.assertEqual(carrot_result, [True])

        hidden = FindBunnyGame()
        hidden._clock.stop()
        hidden_result = []
        hidden.completed.connect(hidden_result.append)
        hidden.board._target = 4
        hidden.board.rounds_found = hidden.board.TARGET_ROUNDS - 1
        center = QPointF(hidden.board.width() / 2, hidden.board.height() / 2)
        hidden.board.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                center,
                center,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        self.assertEqual(hidden_result, [True])
        self.assertLessEqual(carrots.DURATION_SECONDS, 60)
        self.assertLessEqual(hidden.DURATION_SECONDS, 60)
        carrots.close()
        hidden.close()


if __name__ == "__main__":
    unittest.main()
