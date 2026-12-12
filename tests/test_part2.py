import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QApplication

from pet_app.cursor_stealer import CursorStealer
from pet_app.pet_widget import EDGE_FALL_CHANCE
from pet_app.pet_widget import PetState as AnimationState
from pet_app.pet_widget import MAX_JUMP_REACH
from pet_app.pet_widget import PetWidget
from pet_app.pet_widget import WALK_SPEED_MULTIPLIER
from pet_app.pet_widget import WINDOW_STAY_MAX_SECONDS
from pet_app.pet_widget import WINDOW_STAY_MIN_SECONDS
from pet_app.platforms.common import WindowSurface


class FakeWindowProvider:
    def __init__(self, surfaces=()):
        self.surfaces = list(surfaces)

    def list_surfaces(self, exclude_handle=None):
        return list(self.surfaces)


class FakeCursorController:
    def __init__(self, position=QPoint(100, 100), permission_error=None):
        self.position = QPoint(position)
        self.permission_error = permission_error
        self.moves = []

    def check_permission(self):
        if self.permission_error:
            raise self.permission_error

    def get_position(self):
        return QPoint(self.position)

    def set_position(self, point):
        self.position = QPoint(point)
        self.moves.append(QPoint(point))


class FakePet:
    def __init__(self):
        self.dragging = False
        self._falling = False
        self.target = None
        self.pleased = None
        self.stealing = False

    def begin_cursor_chase(self, target):
        self.target = QPoint(target)

    def update_cursor_target(self, target):
        self.target = QPoint(target)

    def begin_cursor_stealing(self):
        self.stealing = True

    def end_cursor_interaction(self, pleased):
        self.pleased = pleased
        self.stealing = False


class Part2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def make_pet(self, provider):
        pet = PetWidget(100, provider)
        pet._timer.stop()
        pet._surface_timer.stop()
        return pet

    def test_bunny_hops_to_a_visible_window_surface(self):
        screen = self.application.primaryScreen().availableGeometry()
        surface = WindowSurface(
            "window-a",
            QRect(screen.left() + 120, screen.bottom() - 180, 420, 80),
            "Example",
        )
        pet = self.make_pet(FakeWindowProvider([surface]))
        pet._window_surfaces = [surface]
        pet.position_x = float(surface.bounds.left() - 10)
        pet.position_y = float(screen.bottom() + 1 - pet.height())
        pet.direction = 1

        self.assertTrue(pet._try_start_window_hop())
        pet.state_elapsed = pet._hop_duration
        pet._tick_hop()

        self.assertEqual(pet._active_surface_id, "window-a")
        self.assertEqual(pet.state, AnimationState.WALKING)
        self.assertEqual(pet.position_y, surface.bounds.top() - pet.height_px)
        pet.close()

    def test_bunny_skips_unreachable_window_for_a_reachable_one(self):
        screen = self.application.primaryScreen().availableGeometry()
        pet = self.make_pet(FakeWindowProvider())
        pet._active_screen = self.application.primaryScreen()
        pet.position_x = float(screen.left() + 100)
        pet.position_y = float(screen.top() + MAX_JUMP_REACH + 150)
        pet.direction = 1
        too_high = WindowSurface(
            "too-high",
            QRect(
                screen.left() + 120,
                round(pet.position_y - MAX_JUMP_REACH - 1 + pet.height()),
                420,
                80,
            ),
            "Too high",
        )
        reachable = WindowSurface(
            "reachable",
            QRect(
                screen.left() + 120,
                round(pet.position_y - 150 + pet.height()),
                420,
                80,
            ),
            "Reachable",
        )
        pet._window_surfaces = [too_high, reachable]

        self.assertTrue(pet._try_start_window_hop())
        self.assertEqual(pet._target_surface_id, "reachable")
        self.assertLessEqual(
            pet._hop_start[1] - pet._hop_target[1],
            MAX_JUMP_REACH,
        )
        pet.close()

    def test_bunny_hop_arc_stays_below_the_usable_screen_top(self):
        screen = self.application.primaryScreen().availableGeometry()
        pet = self.make_pet(FakeWindowProvider())
        pet._active_screen = self.application.primaryScreen()
        pet.position_x = float(screen.left() + 100)
        pet.position_y = float(screen.top() + 120)
        pet.direction = 1
        surface = WindowSurface(
            "near-top",
            QRect(
                screen.left() + 120,
                screen.top() + pet.height() + 5,
                420,
                80,
            ),
            "Near top",
        )
        pet._window_surfaces = [surface]

        self.assertTrue(pet._try_start_window_hop())
        pet.state_elapsed = pet._hop_duration / 2.0
        pet._tick_hop()

        self.assertGreaterEqual(pet.position_y, screen.top())
        self.assertEqual(pet.position_y, screen.top())
        pet.close()

    def test_position_is_clamped_to_full_usable_screen_area(self):
        screen_object = self.application.primaryScreen()
        screen = screen_object.availableGeometry()
        pet = self.make_pet(FakeWindowProvider())
        pet._active_screen = screen_object
        pet.position_x = float(screen.right() + 20)
        pet.position_y = float(screen.top() - 20)
        pet._cursor_stealing = True

        pet._tick()

        self.assertGreaterEqual(pet.position_x, screen.left())
        self.assertGreaterEqual(pet.position_y, screen.top())
        self.assertLessEqual(pet.position_x + pet.width(), screen.right() + 1)
        self.assertLessEqual(pet.position_y + pet.height(), screen.bottom() + 1)
        pet.close()

    def test_automatic_state_changes_do_not_start_decorative_hops(self):
        pet = self.make_pet(FakeWindowProvider())
        pet.state_elapsed = pet.state_duration + 1.0
        options_seen = []

        def choose(options):
            options_seen.extend(options)
            return options[0]

        with patch("pet_app.pet_widget.random.choice", side_effect=choose):
            pet._advance_state_if_needed()

        self.assertNotIn(AnimationState.HOPPING, options_seen)
        pet.state = AnimationState.HOPPING
        old_y = pet.position_y
        pet._tick_hop()
        self.assertEqual(pet.state, AnimationState.WALKING)
        self.assertEqual(pet.position_y, old_y)
        pet.close()

    def test_walk_speed_and_walk_animation_share_the_same_multiplier(self):
        screen = self.application.primaryScreen().availableGeometry()
        pet = self.make_pet(FakeWindowProvider())
        pet.position_x = float(screen.left() + 200)
        pet.position_y = float(screen.bottom() + 1 - pet.height())
        pet.direction = 1
        pet._set_state(AnimationState.WALKING)

        expected_speed = max(22.0, pet.height() * 0.48) * WALK_SPEED_MULTIPLIER
        start_x = pet.position_x
        pet._tick_walk(0.5)

        self.assertAlmostEqual(pet.position_x - start_x, expected_speed * 0.5)
        self.assertAlmostEqual(pet._animation.fps, 10.0 * WALK_SPEED_MULTIPLIER)
        pet.close()

    def test_nearby_window_targets_are_randomly_weighted(self):
        screen = self.application.primaryScreen().availableGeometry()
        pet = self.make_pet(FakeWindowProvider())
        pet._active_screen = self.application.primaryScreen()
        pet.position_x = float(screen.left() + 100)
        pet.position_y = float(screen.bottom() + 1 - pet.height())
        pet.direction = 1
        near = WindowSurface(
            "near",
            QRect(screen.left() + 130, screen.bottom() - 150, 300, 80),
            "Near",
        )
        far = WindowSurface(
            "far",
            QRect(screen.left() + 430, screen.bottom() - 150, 300, 80),
            "Far",
        )
        pet._window_surfaces = [near, far]

        def choose(population, weights, k):
            self.assertEqual(k, 1)
            self.assertGreater(weights[0], weights[1])
            return [population[1]]

        with patch("pet_app.pet_widget.random.choices", side_effect=choose):
            self.assertFalse(pet._try_start_window_hop())

        self.assertEqual(pet._planned_surface_id, "far")
        self.assertEqual(pet.direction, 1)
        pet.close()

    def test_pet_walks_toward_a_window_before_hopping(self):
        screen = self.application.primaryScreen().availableGeometry()
        pet = self.make_pet(FakeWindowProvider())
        pet._active_screen = self.application.primaryScreen()
        pet.position_x = float(screen.left() + 100)
        pet.position_y = float(screen.bottom() + 1 - pet.height())
        pet.direction = 1
        surface = WindowSurface(
            "ahead",
            QRect(
                screen.left() + 250,
                round(pet.position_y - 100 + pet.height()),
                300,
                80,
            ),
            "Ahead",
        )
        pet._window_surfaces = [surface]

        pet._tick_walk(1.0)
        self.assertIsNone(pet._hop_target)
        self.assertEqual(pet.direction, 1)
        pet._tick_walk(1.0)
        self.assertIsNone(pet._hop_target)
        pet._tick_walk(1.0)

        self.assertIsNotNone(pet._hop_target)
        self.assertEqual(pet._target_surface_id, "ahead")
        pet.close()

    def test_pet_can_hop_down_to_a_neighboring_window(self):
        screen = self.application.primaryScreen().availableGeometry()
        upper = WindowSurface(
            "upper",
            QRect(screen.left() + 100, screen.top() + 200, 300, 180),
            "Upper",
        )
        lower = WindowSurface(
            "lower",
            QRect(upper.bounds.right() + 41, upper.bounds.top() + 100, 300, 180),
            "Lower",
        )
        pet = self.make_pet(FakeWindowProvider([upper, lower]))
        pet._active_screen = self.application.primaryScreen()
        pet._active_surface_id = upper.identifier
        pet._active_surface = upper
        pet.position_x = float(upper.bounds.left() + 100)
        pet.position_y = float(upper.bounds.top() - pet.height())
        pet._window_surfaces = [upper, lower]

        with patch(
            "pet_app.pet_widget.random.choices",
            side_effect=lambda population, weights, k: [population[0]],
        ):
            self.assertFalse(pet._try_start_window_hop())
        self.assertEqual(pet.direction, 1)

        pet.position_x = float(upper.bounds.right() + 1 - pet.width())
        self.assertTrue(pet._try_start_window_hop())
        self.assertEqual(pet._target_surface_id, "lower")
        self.assertGreater(pet._hop_target[1], pet._hop_start[1])
        pet.close()

    def test_pet_can_hop_down_to_the_screen_floor(self):
        screen = self.application.primaryScreen().availableGeometry()
        surface = WindowSurface(
            "upper",
            QRect(screen.left() + 100, screen.bottom() - 180, 300, 80),
            "Upper",
        )
        pet = self.make_pet(FakeWindowProvider([surface]))
        pet._active_screen = self.application.primaryScreen()
        pet._active_surface_id = surface.identifier
        pet._active_surface = surface
        pet._window_surfaces = [surface]
        pet.position_x = float(surface.bounds.right() + 1 - pet.width())
        pet.position_y = float(surface.bounds.top() - pet.height())
        pet.direction = 1
        pet._planned_floor_drop = True

        pet._tick_walk(0.1)

        floor_y = screen.bottom() + 1 - pet.height()
        self.assertTrue(pet._hop_to_floor)
        self.assertEqual(pet._hop_target[1], floor_y)
        pet.state_elapsed = pet._hop_duration
        pet._tick_hop()

        self.assertFalse(pet._hop_to_floor)
        self.assertIsNone(pet._active_surface)
        self.assertEqual(pet.position_y, floor_y)
        pet.close()

    def test_walk_off_window_edge_can_start_a_fall(self):
        screen = self.application.primaryScreen().availableGeometry()
        surface = WindowSurface(
            "edge",
            QRect(screen.left() + 100, screen.top() + 250, 300, 120),
            "Edge",
        )
        pet = self.make_pet(FakeWindowProvider())
        pet._active_screen = self.application.primaryScreen()
        pet._active_surface_id = surface.identifier
        pet._active_surface = surface
        pet._surface_stay_remaining = 5.0
        pet.position_x = float(surface.bounds.right() + 1 - pet.width() - 1)
        pet.position_y = float(surface.bounds.top() - pet.height())
        pet.direction = 1
        pet._window_surfaces = [surface]

        with patch(
            "pet_app.pet_widget.random.random",
            return_value=EDGE_FALL_CHANCE / 2.0,
        ):
            pet._tick_walk(0.1)

        self.assertTrue(pet._falling)
        self.assertEqual(pet._animation_for_state(), "side_fall")
        pet.close()

    def test_bunny_reaches_cursor_before_stealing(self):
        pet = self.make_pet(FakeWindowProvider())
        reached = []
        pet.cursor_reached.connect(lambda: reached.append(True))
        pet.position_x = 0.0
        pet.position_y = 0.0

        pet.begin_cursor_chase(QPoint(50, 50))
        pet._tick_cursor_chase(1.0)

        self.assertEqual(reached, [True])
        self.assertEqual(pet.state, AnimationState.STEALING_CURSOR)
        self.assertTrue(pet._cursor_stealing)
        pet.close()

    def test_moved_window_carries_pet_and_fall_lands_on_next_window(self):
        screen = self.application.primaryScreen().availableGeometry()
        original = WindowSurface(
            "upper",
            QRect(screen.left() + 100, screen.top() + 180, 400, 180),
            "Upper",
        )
        moved = WindowSurface(
            "upper",
            QRect(screen.left() + 120, screen.top() + 210, 400, 180),
            "Upper",
        )
        lower = WindowSurface(
            "lower",
            QRect(screen.left() + 100, screen.top() + 340, 400, 180),
            "Lower",
        )
        provider = FakeWindowProvider([original])
        pet = self.make_pet(provider)
        pet._active_surface_id = "upper"
        pet._active_surface = original
        pet.position_x = float(original.bounds.left() + 20)
        pet.position_y = float(original.bounds.top() - pet.height())
        provider.surfaces = [moved, lower]
        pet._refresh_window_surfaces()
        self.assertFalse(pet._falling)
        self.assertEqual(pet.position_x, moved.bounds.left() + 20)
        self.assertEqual(pet.position_y, moved.bounds.top() - pet.height())

        pet._start_fall()
        pet.position_x = float(lower.bounds.left() + 20)
        pet.position_y = float(lower.bounds.top() - pet.height() - 4)
        pet.velocity_y = 300
        pet._window_surfaces = [lower]
        pet._tick_fall(0.05)

        self.assertFalse(pet._falling)
        self.assertEqual(pet._active_surface_id, "lower")
        self.assertEqual(pet.position_y, lower.bounds.top() - pet.height_px)
        self.assertEqual(pet._animation_for_state(), "side_hop")
        self.assertGreaterEqual(pet._surface_stay_remaining, WINDOW_STAY_MIN_SECONDS)
        self.assertLessEqual(pet._surface_stay_remaining, WINDOW_STAY_MAX_SECONDS)
        pet.close()

    def test_missing_window_below_pet_starts_a_fall(self):
        screen = self.application.primaryScreen().availableGeometry()
        surface = WindowSurface(
            "closing",
            QRect(screen.left() + 100, screen.top() + 180, 400, 180),
            "Closing",
        )
        provider = FakeWindowProvider([surface])
        pet = self.make_pet(provider)
        pet._active_surface_id = surface.identifier
        pet._active_surface = surface
        pet.position_x = float(surface.bounds.left() + 20)
        pet.position_y = float(surface.bounds.top() - pet.height())
        provider.surfaces = []

        pet._refresh_window_surfaces()

        self.assertTrue(pet._falling)
        self.assertEqual(pet._animation_for_state(), "side_fall")
        pet.close()

    def test_resizing_window_out_from_under_pet_starts_a_fall(self):
        screen = self.application.primaryScreen().availableGeometry()
        original = WindowSurface(
            "resized",
            QRect(screen.left() + 100, screen.top() + 180, 400, 180),
            "Original",
        )
        resized = WindowSurface(
            "resized",
            QRect(screen.left() + 100, screen.top() + 180, 200, 180),
            "Resized",
        )
        provider = FakeWindowProvider([original])
        pet = self.make_pet(provider)
        pet._active_surface_id = original.identifier
        pet._active_surface = original
        pet.position_x = float(original.bounds.left() + 250)
        pet.position_y = float(original.bounds.top() - pet.height())
        provider.surfaces = [resized]

        pet._refresh_window_surfaces()

        self.assertTrue(pet._falling)
        self.assertIsNone(pet._active_surface)
        pet.close()

    def test_hard_user_movement_cancels_cursor_play(self):
        controller = FakeCursorController()
        pet = FakePet()
        stealer = CursorStealer(controller)
        self.assertTrue(stealer.start(pet))
        stealer._timer.stop()

        controller.position = QPoint(250, 100)
        stealer._tick()

        self.assertFalse(stealer.active)
        self.assertFalse(pet.pleased)
        self.assertEqual(controller.moves, [])

    def test_cursor_play_reports_missing_accessibility_permission(self):
        controller = FakeCursorController(permission_error=PermissionError("Enable Accessibility"))
        stealer = CursorStealer(controller)
        messages = []
        stealer.unavailable.connect(messages.append)

        self.assertFalse(stealer.start(FakePet()))
        self.assertTrue(messages)
        self.assertIn("Accessibility", messages[0])

    def test_cursor_play_finishes_pleased_after_its_short_duration(self):
        controller = FakeCursorController()
        pet = FakePet()
        stealer = CursorStealer(controller)
        self.assertTrue(stealer.start(pet))
        stealer._timer.stop()
        stealer.begin_stealing()
        stealer._timer.stop()
        stealer._phase_started = time.monotonic() - stealer.DURATION_SECONDS - 0.1

        stealer._tick()

        self.assertFalse(stealer.active)
        self.assertTrue(pet.pleased)
        self.assertFalse(pet.stealing)


if __name__ == "__main__":
    unittest.main()
