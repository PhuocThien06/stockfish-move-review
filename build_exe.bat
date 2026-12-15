@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm --workpath work\build-capture10 --distpath release-capture10 StockfishReview.spec
if errorlevel 1 exit /b 1
start /wait "" "release-capture10\StockfishReview\StockfishReview.exe" --self-test
if errorlevel 1 exit /b 1
