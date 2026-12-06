"""Conservative shape matcher for the illustrated green piece theme."""
from functools import lru_cache
from pathlib import Path

import chess
import numpy as np
from PIL import Image, ImageOps


def shape(cell, threshold=130):
    gray = np.asarray(ImageOps.grayscale(cell.resize((64, 64))), dtype=np.float32)
    # Ignore textured square borders and coordinate labels.
    return (gray[7:58, 13:55] < threshold).astype(np.float32)


def dark_background(image):
    gray = np.asarray(ImageOps.grayscale(image.resize((512, 512))), dtype=np.float32)
    samples = [np.median(gray[row*64+12:row*64+53, col*64+3:col*64+7])
               for row in range(8) for col in range(8)]
    return max(1.0, float(np.percentile(samples, 25)))


@lru_cache(maxsize=1)
def reference_background():
    with Image.open(Path(__file__).resolve().parent / "assets/capture_theme/reference.png") as image:
        return dark_background(image)


@lru_cache(maxsize=1)
def templates():
    folder = Path(__file__).resolve().parent / "assets" / "capture_theme"
    return [(p.name[0], shape(Image.open(p))) for p in folder.glob("*.png")
            if p.name != "reference.png"]


def read_pieces(image, flipped, obscured=()):
    samples = templates()
    if len(samples) != 12:
        raise ValueError("Thiếu bộ mẫu quân cờ xanh.")
    frame = image.resize((512, 512), Image.Resampling.BILINEAR)
    threshold = 130 * dark_background(frame) / reference_background()
    pieces = {}
    for row in range(8):
        for col in range(8):
            square = chess.square(7-col if flipped else col, row if flipped else 7-row)
            if square in obscured:
                continue
            observed = shape(frame.crop((col*64, row*64, col*64+64, row*64+64)), threshold)
            if observed.mean() < .015:
                continue
            scores = sorted((float(np.mean(np.abs(observed-pattern))), symbol)
                            for symbol, pattern in samples)
            (distance, symbol), (second, _) = scores[:2]
            if distance > .12 or second-distance < .018:
                raise ValueError(f"Không nhận rõ quân cờ xanh tại {chess.square_name(square)}.")
            pieces[square] = chess.Piece.from_symbol(symbol)
    return pieces
