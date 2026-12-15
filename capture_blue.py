"""Offline piece-shape references for Chess.com's blue board and outlined pieces.

The compact feature vectors were derived from a user-provided board screenshot.
They contain no full screenshot, player name, or browser content.
"""

from functools import lru_cache
from pathlib import Path

import chess
import cv2
import numpy as np
from PIL import Image


@lru_cache(maxsize=1)
def _templates():
    with np.load(Path(__file__).resolve().parent / "assets" / "capture_blue" / "templates.npz") as data:
        return data["features"].astype(np.float32), data["symbols"].astype(str)


def _feature(cell: Image.Image) -> np.ndarray:
    pixels = np.asarray(cell.resize((64, 64), Image.Resampling.BILINEAR).convert("RGB"))
    gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY).astype(np.float32)
    background = float(np.median(gray))
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    residual = np.clip(gray - background, -100, 100)
    return cv2.resize(residual[6:59, 6:59], (26, 26)).reshape(-1)


def _is_blue_board(frame: Image.Image) -> bool:
    pixels = np.asarray(frame.convert("RGB"))
    height, width = pixels.shape[:2]
    samples = {False: [], True: []}
    for row in range(8):
        for col in range(8):
            y = min(height - 1, (row * 64 + 5) * height // 512)
            x = min(width - 1, (col * 64 + 5) * width // 512)
            samples[bool((row + col) % 2)].append(pixels[y, x])
    colors = [np.median(np.asarray(samples[key]), axis=0) for key in (False, True)]
    dark, light = sorted(colors, key=lambda rgb: np.mean(rgb))
    return bool(dark[2] - dark[0] > 20 and np.mean(light) - np.mean(dark) > 22)


def read_pieces(image: Image.Image, flipped: bool, obscured=()) -> dict[int, chess.Piece]:
    frame = image.resize((512, 512), Image.Resampling.BILINEAR).convert("RGB")
    if not _is_blue_board(frame):
        raise ValueError("Đây không phải bàn cờ xanh đã hỗ trợ.")
    features, symbols = _templates()
    ignored = set(obscured)
    pieces = {}
    for row in range(8):
        for col in range(8):
            square = chess.square(7-col if flipped else col, row if flipped else 7-row)
            if square in ignored:
                continue
            cell = frame.crop((col*64, row*64, (col+1)*64, (row+1)*64))
            observed = _feature(cell)
            distances = np.mean(np.abs(features-observed), axis=1)
            best_by_symbol = {symbol: float(np.min(distances[symbols == symbol]))
                              for symbol in set(symbols)}
            ranked = sorted((distance, symbol) for symbol, distance in best_by_symbol.items())
            (distance, symbol), (runner_up, _) = ranked[:2]
            # A blue square from another piece set must fail instead of being
            # silently interpreted as a legal but incorrect position.
            occupied_shape = float(np.mean(np.abs(observed))) > 9.0
            if (distance > 28 or (symbol != "." and runner_up-distance < 1.0)
                    or (symbol == "." and occupied_shape)):
                raise ValueError(f"Không nhận rõ quân ở ô {chess.square_name(square)} trên bàn xanh.")
            if symbol != ".":
                pieces[square] = chess.Piece.from_symbol(symbol)
    return pieces
