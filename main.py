"""Application entry point for the desktop bunny."""

import logging
import os
import sys
import traceback
from pathlib import Path


def _data_directory() -> Path:
    if sys.platform == "win32":
        app_data = os.environ.get("APPDATA")
        if not app_data:
            raise OSError("Windows did not provide an APPDATA directory.")
        directory = Path(app_data) / "BunnyPet"
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    from pet_app.storage import data_directory

    return data_directory()


def _acquire_instance_lock():
    from PySide6.QtCore import QLockFile

    lock = QLockFile(str(_data_directory() / "instance.lock"))
    if lock.tryLock(0):
        return lock
    if lock.error() == QLockFile.LockError.LockFailedError:
        return None
    raise OSError(f"Could not create the single-instance lock: {lock.error().name}")


def _write_crash_log(details: str) -> Path:
    path = _data_directory() / "crash.log"
    path.write_text(details, encoding="utf-8")
    return path


def _show_startup_error(message: str, application) -> None:
    if application is not None:
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.critical(None, "Bunny couldn't start", message)
        return

    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "Bunny couldn't start", 0x10)
        return

    logging.error("%s", message)


def main() -> int:
    application = None
    try:
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QApplication
        from pet_app.sprites import resource_path

        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
        application = QApplication(sys.argv)
        application.setApplicationName("Fami Bunny")
        application.setOrganizationName("Fami")
        application.setQuitOnLastWindowClosed(False)

        instance_lock = _acquire_instance_lock()
        if instance_lock is None:
            return 0

        icon_path = resource_path("assets/bunnypet.ico")
        if icon_path.is_file():
            application.setWindowIcon(QIcon(str(icon_path)))

        from pet_app.app import PetApplication

        pet = PetApplication(application)
        pet.start()
        return application.exec()
    except Exception:
        details = traceback.format_exc()
        logging.error("Bunny failed to start:\n%s", details)
        try:
            crash_path = _write_crash_log(details)
        except OSError as error:
            logging.error("Could not save crash log: %s", error)
            message = f"Bunny couldn't start, and its crash log couldn't be saved:\n{error}"
        else:
            message = f"Bunny couldn't start. A log was saved here:\n{crash_path}"
        try:
            _show_startup_error(message, application)
        except (ImportError, OSError, RuntimeError) as error:
            logging.error("Could not display the startup message: %s", error)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
