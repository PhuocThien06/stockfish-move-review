@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm --workpath work\build-capture12 --distpath release-capture12 StockfishReview.spec
if errorlevel 1 exit /b 1
start /wait "" "release-capture12\StockfishReview\StockfishReview.exe" --self-test
if errorlevel 1 exit /b 1
