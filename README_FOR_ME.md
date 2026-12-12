# BunnyPet Windows build notes

## Rebuild

On Windows, install Python 3.13 with the Python launcher (`py`), then double-click
`build.bat`. It creates a fresh `.build-venv`, installs `requirements.txt`,
generates the icon, and builds the single-file app at `dist/BunnyPet.exe`.
The script deliberately disables UPX compression. The exact equivalent is:

```powershell
py -3.13 -m venv .build-venv
.\.build-venv\Scripts\python.exe -m pip install -r requirements.txt
.\.build-venv\Scripts\python.exe make_icon.py
.\.build-venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --distpath dist --workpath build BunnyPet.spec
```

If the system drive is low on space, set `BUNNYPET_BUILD_ROOT` to a folder on
another drive before running `build.bat`; the virtual environment and temporary
PyInstaller files go there, while the finished executable remains in `dist/`.

`BunnyPet.spec` builds a windowed one-file executable and bundles the complete
`assets/` directory. `make_icon.py` uses `assets/front_idle_01.png` to create
`assets/bunnypet.ico` at 16, 32, 48, 64, 128, and 256 pixels. The icon is used
by the executable and the tray. Frozen asset lookup is handled by
`pet_app/sprites.py:resource_path()`.

## Files and runtime data

- `build.bat`: clean, repeatable Windows build.
- `BunnyPet.spec`: one-file PyInstaller configuration.
- `make_icon.py` and `assets/bunnypet.ico`: generated app/tray icon.
- `README_FOR_FRIEND.txt`: end-user instructions to ship with the executable.
- `pet_app/storage.py`: saves settings and stats to `%APPDATA%/BunnyPet/` on
  Windows; the same directory holds `instance.lock` and `crash.log`.
- `pet_app/startup.py`: per-user Windows Run key; the frozen executable path is
  used. The existing macOS LaunchAgent path is retained.
- `main.py`: single-instance lock and startup crash reporting.

The separate onedir build is generally preferable for troubleshooting and is
often less likely to trigger antivirus heuristics, but it is a folder rather
than a single executable. For a zipped onedir option, use:

```powershell
.\.build-venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --onedir --name BunnyPet --icon assets\bunnypet.ico --add-data "assets;assets" --noupx --distpath dist --workpath build main.py
```

Zip and send the complete `dist/BunnyPet/` folder. For the requested double-click
single-file experience, the included spec and `build.bat` produce onefile, with
slower startup and a higher chance of false-positive antivirus warnings as
trade-offs. For this gift, use the requested onefile build when the single
download is the priority; switch to the zipped onedir build if startup speed or
antivirus compatibility matters more.

## Reducing antivirus false positives

- Build on a clean Windows machine or fresh virtual environment, with current
  dependencies from trusted package sources.
- Keep UPX disabled (it is disabled in the spec and build command).
- Do not bundle unrelated tools or packers. Keep the executable and download
  source consistent, and publish a SHA-256 hash when distributing it.
- If a reputable scanner flags a fresh build, submit that exact file to the
  vendor for review rather than advising recipients to disable protection.
- Code signing can identify the publisher and improve trust over time, but it
  does not guarantee that SmartScreen will immediately stop warning about a new
  app. For a one-off gift, a signing subscription is usually not worth the
  recurring cost. Microsoft's Artifact Signing has listed pricing starting
  around US$9.99/month; confirm current price, availability, and eligibility
  before buying. See [SmartScreen](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)
  and [Artifact Signing pricing](https://azure.microsoft.com/en-us/pricing/details/artifact-signing/).

## Clean-machine test checklist

- Copy the release to a different Windows PC or a fresh Windows user account
  without Python installed; unzip and launch `BunnyPet.exe`.
- Confirm the bunny artwork, tray icon, settings, sound, and mini-games load.
- Quit from the tray, relaunch, and verify stats/settings persist.
- Enable launch on startup, sign out/in or restart, and verify it starts; disable
  it and verify the startup entry is removed.
- Start the app twice and verify there is only one bunny.
- Confirm Windows shows a friendly startup error and writes `%APPDATA%/BunnyPet/crash.log`
  if a controlled startup failure is tested.
- Verify the executable launches with networking unavailable after distribution;
  no runtime Python install should be needed.

## macOS later

PyInstaller does not cross-compile: make the macOS build on a Mac with the
project requirements installed there. Preserve the existing macOS startup and
data-path branches, bundle `assets/`, and use a macOS `.icns` icon when building
the `.app`. Test that build on macOS; do not treat a Windows build as evidence
that a macOS app bundle is ready.
