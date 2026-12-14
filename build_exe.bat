@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm --workpath work\build-school6 --distpath release-school6 StockfishReview.spec
if errorlevel 1 exit /b 1
start /wait "" "release-school6\StockfishReview\StockfishReview.exe" --self-test
if errorlevel 1 exit /b 1
