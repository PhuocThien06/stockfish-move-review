@echo off
cd /d "%~dp0"
if exist "release\StockfishReview\StockfishReview.exe" (
    start "" "release\StockfishReview\StockfishReview.exe"
) else (
    ".venv\Scripts\python.exe" stockfish_review.py
)
