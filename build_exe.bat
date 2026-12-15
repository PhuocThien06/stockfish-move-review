@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm --workpath work\build-capture13 --distpath release-capture13 StockfishReview.spec
if errorlevel 1 exit /b 1
start /wait "" "release-capture13\StockfishReview\StockfishReview.exe" --self-test
if errorlevel 1 exit /b 1
