@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
if exist "current_release.txt" (
    set /p APP_EXE=<"current_release.txt"
    if exist "!APP_EXE!" (
        start "" "!APP_EXE!"
        exit /b 0
    )
)
".venv\Scripts\python.exe" stockfish_review.py
