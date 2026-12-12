"""Per-user launch-on-login integration for Windows and macOS."""

import os
import plistlib
import sys
from pathlib import Path


APP_ID = "com.fami.bunny"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "FamiBunny"


def supported() -> bool:
    return sys.platform in ("win32", "darwin")


def is_enabled() -> bool:
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                winreg.QueryValueEx(key, RUN_VALUE)
                return True
        except FileNotFoundError:
            return False
    if sys.platform == "darwin":
        return _launch_agent_path().exists()
    return False


def set_enabled(enabled: bool) -> None:
    if sys.platform == "win32":
        _set_windows_startup(enabled)
    elif sys.platform == "darwin":
        _set_macos_startup(enabled)
    else:
        raise OSError("Launch on startup is supported on Windows and macOS only.")


def _command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, str(Path(__file__).resolve().parent.parent / "main.py")]


def _set_windows_startup(enabled: bool) -> None:
    import winreg
    import subprocess

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            command = subprocess.list2cmdline(_command())
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                pass


def _set_macos_startup(enabled: bool) -> None:
    path = _launch_agent_path()
    if enabled:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "Label": APP_ID,
            "ProgramArguments": _command(),
            "RunAtLoad": True,
        }
        temporary_path = path.with_suffix(".tmp")
        with temporary_path.open("wb") as file:
            plistlib.dump(payload, file)
        os.replace(temporary_path, path)
    elif path.exists():
        path.unlink()


def _launch_agent_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{APP_ID}.plist"
