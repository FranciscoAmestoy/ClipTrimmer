@echo off
REM Clip Trimmer VLC Launcher for Windows
REM Double-click this file to run the application with AUDIO support

echo ========================================
echo   Clip Trimmer - VLC Video Editor
echo   WITH FULL AUDIO SUPPORT
echo ========================================
echo.

REM Check if Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH
    echo Please install Python from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during installation
    pause
    exit /b 1
)

REM Check if python-vlc is installed
python -c "import vlc" >nul 2>&1
if errorlevel 1 (
    echo.
    echo Installing python-vlc...
    echo This only needs to happen once.
    echo.
    pip install python-vlc --break-system-packages
    if errorlevel 1 (
        echo.
        echo ERROR: Could not install python-vlc
        echo Try running: pip install python-vlc
        pause
        exit /b 1
    )
)

REM Check if FFmpeg is installed
ffmpeg -version >nul 2>&1
if errorlevel 1 (
    echo WARNING: FFmpeg is not installed or not in PATH
    echo Install FFmpeg: choco install ffmpeg
    echo.
    pause
)

echo Starting Clip Trimmer with VLC (AUDIO ENABLED)...
echo.

REM Run the application
cd /d "%~dp0"
python src\clip_trimmer_vlc.py

REM Pause if there was an error
if errorlevel 1 (
    echo.
    echo An error occurred. Check the message above.
    pause
)