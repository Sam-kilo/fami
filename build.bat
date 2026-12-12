@echo off
setlocal
cd /d "%~dp0"

echo.
echo Building BunnyPet for Windows...
echo This build uses Python 3.13 and creates a fresh virtual environment.
echo Set BUNNYPET_BUILD_ROOT to use another drive for temporary build files.
echo.

set "BUILD_ROOT=%BUNNYPET_BUILD_ROOT%"
if not defined BUILD_ROOT set "BUILD_ROOT=%CD%"
set "VENV_DIR=%BUILD_ROOT%\.build-venv"
set "WORK_DIR=%BUILD_ROOT%\build"

py -3.13 --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python 3.13 was not found through the Windows py launcher.
    echo Install Python 3.13 from https://www.python.org/downloads/windows/
    echo and enable the Python launcher, then run this file again.
    goto failure
)

if not exist "%BUILD_ROOT%" mkdir "%BUILD_ROOT%"
if errorlevel 1 (
    echo ERROR: Could not create the temporary build folder.
    goto failure
)

if exist "%VENV_DIR%" rmdir /s /q "%VENV_DIR%"
if exist "%WORK_DIR%" rmdir /s /q "%WORK_DIR%"
if exist "dist" rmdir /s /q "dist"

py -3.13 -m venv "%VENV_DIR%"
if errorlevel 1 (
    echo ERROR: Could not create the build environment.
    goto failure
)

"%VENV_DIR%\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 (
    echo ERROR: Could not update pip.
    goto failure
)

"%VENV_DIR%\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: Could not install the requirements.
    goto failure
)

"%VENV_DIR%\Scripts\python.exe" make_icon.py
if errorlevel 1 (
    echo ERROR: Could not generate the BunnyPet icon.
    goto failure
)

"%VENV_DIR%\Scripts\python.exe" -m PyInstaller --noconfirm --clean --distpath "%CD%\dist" --workpath "%WORK_DIR%" BunnyPet.spec
if errorlevel 1 (
    echo ERROR: PyInstaller could not build BunnyPet.exe.
    goto failure
)

if not exist "dist\BunnyPet.exe" (
    echo ERROR: The build finished without creating dist\BunnyPet.exe.
    goto failure
)

echo.
echo SUCCESS: Your app is ready at:
echo %CD%\dist\BunnyPet.exe
echo.
pause
exit /b 0

:failure
echo.
echo BUILD FAILED. Read the error above, fix it, and run build.bat again.
echo.
pause
exit /b 1
