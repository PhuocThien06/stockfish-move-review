@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm --workpath work\build-school3 --distpath release-school3 StockfishReview.spec
if errorlevel 1 exit /b 1
start /wait "" "release-school3\StockfishReview\StockfishReview.exe" --self-test
if errorlevel 1 exit /b 1
