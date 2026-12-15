@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm --workpath work\build-capture9 --distpath release-capture9 StockfishReview.spec
if errorlevel 1 exit /b 1
start /wait "" "release-capture9\StockfishReview\StockfishReview.exe" --self-test
if errorlevel 1 exit /b 1
