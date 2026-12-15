@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm --workpath work\build-capture16 --distpath release-capture16 StockfishReview.spec
if errorlevel 1 exit /b 1
start /wait "" "release-capture16\StockfishReview\StockfishReview.exe" --self-test
if errorlevel 1 exit /b 1
