@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm --workpath work\build-release --distpath release-next StockfishReview.spec
if errorlevel 1 exit /b 1
start /wait "" "release-next\StockfishReview\StockfishReview.exe" --self-test
if errorlevel 1 exit /b 1
