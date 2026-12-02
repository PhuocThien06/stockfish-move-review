@echo off
cd /d "%~dp0"
if exist "dist-current\StockfishReview\StockfishReview.exe" (
    start "" "dist-current\StockfishReview\StockfishReview.exe"
    exit /b 0
)
if exist "dist-fixed\StockfishReview\StockfishReview.exe" (
    start "" "dist-fixed\StockfishReview\StockfishReview.exe"
    exit /b 0
)
if exist "dist\StockfishReview\StockfishReview.exe" (
    start "" "dist\StockfishReview\StockfishReview.exe"
    exit /b 0
)
if not exist ".venv\Scripts\pythonw.exe" (
    echo Chua cai dat moi truong Python trong D:\Chess\.venv.
    echo Xem README.md de cai dat.
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "stockfish_review.py"
