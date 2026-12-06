"""Conservative shape matcher for the illustrated green piece theme."""
from functools import lru_cache
from pathlib import Path

import chess
import numpy as np
from PIL import Image, ImageOps


def shape(cell):
    gray = np.asarray(ImageOps.grayscale(cell.resize((64, 64))))
    # Ignore textured square borders and coordinate labels.
    return (gray[7:58, 13:55] < 130).astype(np.float32)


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
    pieces = {}
    for row in range(8):
        for col in range(8):
            square = chess.square(7-col if flipped else col, row if flipped else 7-row)
            if square in obscured:
                continue
            observed = shape(frame.crop((col*64, row*64, col*64+64, row*64+64)))
            if observed.mean() < .015:
                continue
            scores = sorted((float(np.mean(np.abs(observed-pattern))), symbol)
                            for symbol, pattern in samples)
            (distance, symbol), (second, _) = scores[:2]
            if distance > .12 or second-distance < .018:
                raise ValueError(f"Không nhận rõ quân cờ xanh tại {chess.square_name(square)}.")
            pieces[square] = chess.Piece.from_symbol(symbol)
    return pieces
