@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm --workpath work\build-school4 --distpath release-school4 StockfishReview.spec
if errorlevel 1 exit /b 1
start /wait "" "release-school4\StockfishReview\StockfishReview.exe" --self-test
if errorlevel 1 exit /b 1
