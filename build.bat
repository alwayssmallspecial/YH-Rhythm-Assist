@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo   Rhythm Game Assistant - Build Script
echo ============================================
echo.

call venv\Scripts\activate.bat

echo [1/3] Installing pyinstaller...
pip install pyinstaller -q

echo [2/3] Building exe...
pyinstaller --onefile --noconsole --name "RhythmAssist" ^
    --add-data "requirements.txt;." ^
    rhythm_game.py

echo [3/3] Copying tools...
copy /Y mouse_tracker.py dist\mouse_tracker.py >nul 2>&1

echo.
echo ============================================
echo   Build complete: dist\RhythmAssist.exe
echo ============================================
pause
