"""Local JSON persistence for pet stats and user preferences."""

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QStandardPaths

from pet_app.state import PetState

logger = logging.getLogger(__name__)

DEFAULT_SETTINGS: dict[str, Any] = {
    "pet_size": 100,
    "sound_enabled": True,
    "cursor_stealing_enabled": False,
    "landing_squash_enabled": True,
}


def data_directory() -> Path:
    if sys.platform == "win32":
        app_data = os.environ.get("APPDATA")
        if not app_data:
            raise OSError("Windows did not provide an APPDATA directory.")
        directory = Path(app_data) / "BunnyPet"
    else:
        app_data = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppDataLocation
        )
        if not app_data:
            raise OSError("The operating system did not provide an application data directory.")
        directory = Path(app_data)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def data_file() -> Path:
    return data_directory() / "bunny.json"


def load_data() -> tuple[PetState, dict[str, Any]]:
    path = data_file()
    if not path.exists():
        return PetState(), DEFAULT_SETTINGS.copy()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        logger.warning("Could not read pet data from %s: %s", path, error)
        return PetState(), DEFAULT_SETTINGS.copy()
    if not isinstance(data, dict):
        logger.warning("Pet data at %s is not a JSON object; using defaults", path)
        return PetState(), DEFAULT_SETTINGS.copy()

    settings = DEFAULT_SETTINGS.copy()
    stored_settings = data.get("settings")
    if isinstance(stored_settings, dict):
        size = stored_settings.get("pet_size")
        if isinstance(size, int) and not isinstance(size, bool):
            settings["pet_size"] = max(80, min(140, size))
        if isinstance(stored_settings.get("sound_enabled"), bool):
            settings["sound_enabled"] = stored_settings["sound_enabled"]
        if isinstance(stored_settings.get("cursor_stealing_enabled"), bool):
            settings["cursor_stealing_enabled"] = stored_settings["cursor_stealing_enabled"]
        if isinstance(stored_settings.get("landing_squash_enabled"), bool):
            settings["landing_squash_enabled"] = stored_settings["landing_squash_enabled"]

    pet_state = PetState.from_dict(data)
    pet_state.apply_offline_time()
    return pet_state, settings


def save_data(state: PetState, settings: dict[str, Any]) -> None:
    path = data_file()
    payload = state.to_dict()
    payload["settings"] = {
        "pet_size": max(80, min(140, int(settings["pet_size"]))),
        "sound_enabled": bool(settings["sound_enabled"]),
        "cursor_stealing_enabled": bool(settings.get("cursor_stealing_enabled", False)),
        "landing_squash_enabled": bool(settings.get("landing_squash_enabled", True)),
    }
    temporary_path = path.with_suffix(".tmp")
    try:
        temporary_path.write_text(
            json.dumps(payload, indent=2),
            encoding="utf-8",
        )
        os.replace(temporary_path, path)
    except OSError:
        logger.exception("Could not save pet data to %s", path)
        raise
