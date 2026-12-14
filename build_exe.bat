@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm --workpath work\build-school5 --distpath release-school5 StockfishReview.spec
if errorlevel 1 exit /b 1
start /wait "" "release-school5\StockfishReview\StockfishReview.exe" --self-test
if errorlevel 1 exit /b 1
