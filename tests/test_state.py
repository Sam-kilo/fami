import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from main import _acquire_instance_lock
from pet_app.state import PetState
from pet_app.storage import data_directory, load_data, save_data


class PetStateTests(unittest.TestCase):
    def test_windows_data_directory_uses_roaming_appdata(self):
        with TemporaryDirectory() as directory:
            with (
                patch("pet_app.storage.sys.platform", "win32"),
                patch.dict(os.environ, {"APPDATA": directory}),
            ):
                path = data_directory()
                self.assertEqual(path, Path(directory) / "BunnyPet")
                self.assertTrue(path.is_dir())

    def test_instance_lock_prevents_a_second_app_instance(self):
        with TemporaryDirectory() as directory:
            with patch("main._data_directory", return_value=Path(directory)):
                first_lock = _acquire_instance_lock()
                self.assertIsNotNone(first_lock)
                try:
                    self.assertIsNone(_acquire_instance_lock())
                finally:
                    first_lock.unlock()

                next_lock = _acquire_instance_lock()
                self.assertIsNotNone(next_lock)
                next_lock.unlock()


    def test_offline_time_causes_gentle_decay_with_safe_floors(self):
        state = PetState(mood=40, affection=35)
        state.saved_at = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()

        state.apply_offline_time()

        self.assertEqual(state.mood, 30)
        self.assertEqual(state.affection, 25)

    def test_future_timestamp_does_not_increase_or_reduce_stats(self):
        state = PetState(mood=71, affection=64)
        state.saved_at = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()

        state.apply_offline_time()

        self.assertEqual(state.mood, 71)
        self.assertEqual(state.affection, 64)

    def test_invalid_saved_values_are_bounded_or_replaced(self):
        state = PetState.from_dict({"mood": 180, "affection": "low"})

        self.assertEqual(state.mood, 100)
        self.assertEqual(state.affection, 82)

    def test_stats_and_preferences_round_trip(self):
        state = PetState(mood=64, affection=73)
        settings = {
            "pet_size": 120,
            "sound_enabled": False,
            "cursor_stealing_enabled": True,
            "landing_squash_enabled": False,
        }
        with TemporaryDirectory() as directory:
            path = Path(directory) / "bunny.json"
            with patch("pet_app.storage.data_file", return_value=path):
                save_data(state, settings)
                restored_state, restored_settings = load_data()

        self.assertAlmostEqual(restored_state.mood, 64, places=4)
        self.assertAlmostEqual(restored_state.affection, 73, places=4)
        self.assertEqual(restored_settings, settings)


if __name__ == "__main__":
    unittest.main()
