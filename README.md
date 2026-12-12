# Fami Bunny

A small, cross-platform desktop bunny built with Python and PySide6. The current
version uses the transparent frame animations in `assets/`. If an art file is
missing, the sprite loader falls back to a related animation or its built-in
placeholder.

## Features

- Transparent, frameless, always-on-top pet window with a shaped hit target.
- The bunny walks along the current monitor's bottom edge and cycles through
  sitting, sleeping, and hopping. She walks faster, explores reachable window
  tops, and can hop between neighboring surfaces or down to the floor.
- On Windows and macOS, she rides along with a window while it still supports
  her. If it closes, minimizes, or moves out from under her, she falls to the
  next visible surface or the screen floor, then briefly recovers.
- Optional cursor play waits until affection has stayed low for two minutes,
  then chases the pointer and briefly nudges it. It never presses mouse buttons.
  The feature is off by default, has a five-minute cooldown, and cancels if the
  pointer is moved quickly or the bunny is clicked.
- When affection is low, she waves and bounces to ask for attention before
  cursor play can escalate. Clicking her pets her, shows brief hearts/sparkles,
  and raises mood and affection with a cooldown.
- Toss the ball from the tray or bunny's right-click menu, then click and flick
  it. The ball falls, bounces off the floor and window tops, and she chases,
  fetches, and returns it. A successful fetch raises mood.
- Two 30-second mini-games are available from the tray and bunny context menu:
  catch five falling carrots or find the hidden bunny three times. Wins raise
  mood and affection. Games share a small dialog/result interface for adding
  more.
- Soft synthesized sound cues play for petting and play when Sound is enabled.
- Mood and affection gently decrease over time and are saved locally. Offline
  time is applied on the next launch with minimum levels so she never returns
  in a bad state.
- System tray menu with Settings and Quit. Preferences include size, sound
  on/off, launch on login, cursor play, and the landing squash-and-stretch
  toggle. Sound effects are synthesized locally; no sound files are downloaded.

## Run from source

Python 3.10 or newer is recommended.

### Windows

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

### macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

On macOS, ensure the menu bar is accessible. On either platform, the app
continues running in the tray when the bunny window is closed or hidden by the
operating system.

### Cursor-play permission on macOS

Cursor play is optional and disabled by default. If enabled, macOS requires
Accessibility permission before the app can move the pointer. When the bunny
first tries to play without permission, it displays a notification with
instructions. Open **System Settings > Privacy & Security > Accessibility**,
enable the app (or the Terminal/IDE hosting it when running from source), then
restart Fami Bunny. Window positions are queried through the OS window-list
APIs without capturing window contents.

## Artwork

Place the individual transparent PNG frames from the sprite catalog directly
in `assets/`. Name them `<animation>_NN.png`, using two-digit frame numbers
starting at `01` (for example, `side_walk_01.png` through `side_walk_06.png`).
Keep every frame on the same canvas with the character's feet on a shared
baseline; do not crop frames individually. The app scales the original canvas
smoothly and mirrors side-view frames in code when the bunny faces left.

Run `python check_assets.py` to check the required files, PNG format, alpha
channel, and consistent image dimensions. Run `python check_assets.py --preview`
to open a small viewer that cycles through the animations. Missing or unreadable
art falls back to a related animation where possible, then to the built-in
placeholder drawing. The older optional `assets/bunny.png` is still used only
when no animation frame can be displayed.

## Package for a friend

On Windows, install Python 3.13 with the `py` launcher and double-click
`build.bat`. It creates a clean build environment and writes the one-file app
to `dist/BunnyPet.exe`. The complete `assets/` directory is bundled and the
resource-path helper resolves files from PyInstaller's `_MEIPASS`.

See [README_FOR_ME.md](README_FOR_ME.md) for the onedir alternative, testing,
and distribution notes, and include [README_FOR_FRIEND.txt](README_FOR_FRIEND.txt)
when sharing the app. PyInstaller does not cross-compile: a macOS `.app` must
be built and tested on a Mac.

## Project layout

```text
assets/                 Bunny sprite frames and generated application icon
check_assets.py         Sprite validation and animation preview tool
pet_app/app.py          Tray menu, settings, app lifecycle
pet_app/pet_widget.py   Transparent pet window and animation
pet_app/sprites.py      Sprite loading, scaling, caching, and animation
pet_app/platforms/      Win32 and Quartz window/cursor adapters
pet_app/window_surfaces.py
pet_app/cursor_control.py
pet_app/cursor_stealer.py
pet_app/toy.py          Draggable ball, fling physics, surface collisions
pet_app/games/          Timed mini-game base and game registry
pet_app/sound_effects.py
pet_app/startup.py      Windows/macOS launch-on-login integration
pet_app/state.py        Pet stats and offline decay
pet_app/storage.py      Local settings and stats persistence
pet_app/settings_dialog.py
main.py                 Application entry point
requirements.txt
```
