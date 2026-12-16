"""Observe a selected desktop window and infer moves from board image changes."""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from statistics import median

import chess
import numpy as np
from PIL import Image, ImageOps, ImageStat


def visible_windows() -> list[tuple[int, str]]:
    """List titled Windows windows; no browser data or network access is used."""
    if sys.platform != "win32":
        return []
    user32 = ctypes.windll.user32
    found: list[tuple[int, str]] = []
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def collect(hwnd: int, _param: int) -> bool:
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buffer = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buffer, length + 1)
                title = buffer.value.strip()
                if title:
                    found.append((int(hwnd), title))
        return True

    user32.EnumWindows(callback_type(collect), 0)
    return found


class WindowCaptureStream:
    """Keep the latest WGC frame from a Windows window, even when occluded."""

    def __init__(self, hwnd: int) -> None:
        from windows_capture import WindowsCapture

        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._frame: Image.Image | None = None
        self._frames: deque[Image.Image] = deque(maxlen=3)
        # Full window frames are needed only for preview/recovery. Keep a
        # longer, much smaller chronological queue of board images for moves.
        self._board_region: tuple[int, int, int, int] | None = None
        self._board_frames: deque[Image.Image] = deque(maxlen=160)
        self._last_board_bytes: bytes | None = None
        self.closed = False
        self._stopped = False
        self._capture = WindowsCapture(
            window_hwnd=hwnd, cursor_capture=False, draw_border=False,
            minimum_update_interval=0,
        )

        @self._capture.event
        def on_frame_arrived(frame, _capture_control) -> None:
            image = Image.frombytes("RGB", (frame.width, frame.height),
                                    frame.frame_buffer.tobytes(), "raw", "BGRX")
            self._on_image(image)

        @self._capture.event
        def on_closed() -> None:
            self.closed = True
            self._ready.set()

        self._control = self._capture.start_free_threaded()

    def _on_image(self, image: Image.Image) -> None:
        """Retain each changed board frame, even if the UI is still busy."""
        with self._lock:
            region = self._board_region
        board = None
        board_bytes = None
        if region is not None:
            left, top, right, bottom = region
            if 0 <= left < right <= image.width and 0 <= top < bottom <= image.height:
                board = image.crop(region).resize((512, 512), Image.Resampling.BILINEAR)
                board_bytes = board.tobytes()
        with self._lock:
            self._frame = image
            self._frames.append(image)
            if region == self._board_region and board is not None:
                if board_bytes != self._last_board_bytes:
                    self._board_frames.append(board)
                    self._last_board_bytes = board_bytes
        self._ready.set()

    def set_board_region(self, region: tuple[int, int, int, int]) -> None:
        with self._lock:
            self._board_region = region
            self._board_frames.clear()
            self._last_board_bytes = None

    def drain_boards(self, limit: int = 48) -> list[Image.Image]:
        with self._lock:
            return [self._board_frames.popleft()
                    for _ in range(min(limit, len(self._board_frames)))]

    def latest(self, timeout: float = 0) -> Image.Image:
        if not self._ready.wait(timeout):
            raise TimeoutError("Chưa có ảnh từ cửa sổ. Hãy thử đưa cửa sổ lên trước.")
        with self._lock:
            image = self._frame
        if image is None:
            raise OSError("Cửa sổ đã đóng hoặc không thể chụp.")
        return image

    def drain(self, limit: int = 24) -> list[Image.Image]:
        """Return captured frames in arrival order instead of skipping to the newest."""
        with self._lock:
            frames = [self._frames.popleft() for _ in range(min(limit, len(self._frames)))]
        return frames

    def close(self) -> None:
        if not self._stopped:
            self._stopped = True
            self.closed = True
            try:
                self._control.stop()
            except Exception:
                pass  # The source window may already have closed the native session.


def board_crop(image: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    left, top, right, bottom = box
    if not (0 <= left < right <= image.width and 0 <= top < bottom <= image.height):
        raise ValueError("Vùng bàn cờ nằm ngoài cửa sổ đã chọn.")
    width, height = right - left, bottom - top
    if min(width, height) < 200 or abs(width - height) > min(width, height) * .08:
        raise ValueError("Hãy chọn sát mép bàn cờ vuông 8×8, không gồm danh sách nước.")
    cropped = image.crop(box).resize((512, 512), Image.Resampling.BILINEAR)
    if ImageStat.Stat(ImageOps.grayscale(cropped)).stddev[0] < 12:
        raise ValueError("Ảnh bàn cờ trống hoặc bị che. Hãy đưa cửa sổ lên trước và thử lại.")
    return cropped


def reduce_glare(image: Image.Image) -> Image.Image:
    """Compress bright SDR preview values without changing Windows HDR settings."""
    lut = [value if value <= 180 else round(180 + (value - 180) * .6)
           for value in range(256)]
    return image.convert("RGB").point(lut * 3)


def _cell_signature(cell: Image.Image) -> bytes:
    cell = ImageOps.grayscale(cell.crop((6, 6, 58, 58)))
    pixels = np.frombuffer(cell.resize((26, 26), Image.Resampling.BILINEAR).tobytes(),
                           dtype=np.uint8).astype(np.int16)
    background = np.partition(pixels, len(pixels)//2)[len(pixels)//2]
    return np.clip(pixels - background + 128, 0, 255).astype(np.uint8).tobytes()


def _signature(image: Image.Image, flipped: bool) -> list[bytes]:
    """Describe piece shapes while discounting solid square and highlight colors."""
    image = image.resize((512, 512), Image.Resampling.BILINEAR)
    signatures: list[bytes] = [b""] * 64
    for row in range(8):
        for col in range(8):
            cell = image.crop((col * 64, row * 64, col * 64 + 64, row * 64 + 64))
            signature = _cell_signature(cell)
            file_ = 7 - col if flipped else col
            rank_ = row if flipped else 7 - row
            signatures[chess.square(file_, rank_)] = signature
    return signatures


@lru_cache(maxsize=12)
def _sprite(color: str, symbol: str) -> Image.Image:
    path = Path(__file__).resolve().parent / "pieces" / f"{color}{symbol}.png"
    with Image.open(path) as image:
        return image.convert("RGBA")


@lru_cache(maxsize=32)
def _piece_templates(light: tuple[int, int, int],
                     dark: tuple[int, int, int]) -> dict[bool, dict[str, bytes]]:
    sprites = Path(__file__).resolve().parent / "pieces"
    result = {}
    for is_dark, background in ((False, light), (True, dark)):
        templates = {".": _cell_signature(Image.new("RGB", (64, 64), background))}
        for color in "wb":
            for symbol in "PNBRQK":
                sprite = _sprite(color, symbol)
                cell = Image.new("RGB", (64, 64), background)
                cell.paste(sprite, (0, 0), sprite)
                templates[symbol if color == "w" else symbol.lower()] = _cell_signature(cell)
        result[is_dark] = templates
    return result


def _square_backgrounds(image: Image.Image, flipped: bool) -> tuple[tuple[int, int, int], ...]:
    image = image.resize((512, 512), Image.Resampling.BILINEAR).convert("RGB")
    samples: dict[bool, list[tuple[int, int, int]]] = {False: [], True: []}
    for row in range(8):
        for col in range(8):
            file_ = 7 - col if flipped else col
            rank = row if flipped else 7 - row
            dark = (file_ + rank) % 2 == 0
            samples[dark].append(image.getpixel((col * 64 + 4, row * 64 + 4)))
    return tuple(tuple(round(median(pixel[channel] for pixel in samples[dark]))
                       for channel in range(3)) for dark in (False, True))


def _red_fill_squares(image: Image.Image, flipped: bool) -> set[int]:
    """Find filled red squares, excluding narrow gold arrows."""
    frame = image.resize((512, 512), Image.Resampling.BILINEAR).convert("RGB")
    marked = set()
    for row in range(8):
        for col in range(8):
            red, green, blue = frame.getpixel((col * 64 + 4, row * 64 + 4))
            if red - green > 65 and red - blue > 75 and green - blue < 90:
                file_ = 7 - col if flipped else col
                rank = row if flipped else 7 - row
                marked.add(chess.square(file_, rank))
    return marked


def _tinted_piece(signature: bytes, templates: dict[str, bytes]) -> str:
    """Fit reduced piece contrast under a translucent red premove fill."""
    centered = [pixel - 128 for pixel in signature]
    scores = []
    for symbol, sample in templates.items():
        pattern = [pixel - 128 for pixel in sample]
        denominator = sum(value * value for value in pattern)
        scale = (sum(a * b for a, b in zip(centered, pattern)) / denominator
                 if denominator else 0.0)
        if denominator and not .2 <= scale <= 1.5:
            continue
        distance = sum(abs(a - scale * b) for a, b in zip(centered, pattern)) / len(centered)
        scores.append((distance, symbol))
    scores.sort()
    if len(scores) == 1 and scores[0][1] == "." and scores[0][0] < 3:
        return "."
    if len(scores) < 2 or scores[0][0] > 24 or scores[1][0] - scores[0][0] < 3:
        raise ValueError("Không nhận rõ quân dưới ô premove tô đỏ.")
    return scores[0][1]


def _robust_piece(signature: bytes, templates: dict[str, bytes],
                  cell: Image.Image) -> str:
    """Match a small sprite while ignoring pixels covered by a gold arrow."""
    rgb = cell.convert("RGB").crop((6, 6, 58, 58)).resize((26, 26)).tobytes()
    keep = []
    for offset in range(0, len(rgb), 3):
        red, green, blue = rgb[offset:offset + 3]
        keep.append(not (red - green > 45 and green - blue > 65
                         and red - blue > 110))
    if sum(keep) < 300:
        raise ValueError("Mũi tên che gần hết ô cờ.")
    mask = np.asarray(keep, dtype=bool)
    observed = np.frombuffer(signature, dtype=np.uint8).astype(np.float64)[mask] - 128
    scores = []
    for symbol, sample in templates.items():
        pattern = np.frombuffer(sample, dtype=np.uint8).astype(np.float64)[mask] - 128
        denominator = float(np.sum(pattern * pattern))
        scale = float(np.sum(observed * pattern)) / denominator if denominator else 0.0
        if denominator and not .2 <= scale <= 1.5:
            continue
        distance = float(np.mean(np.abs(observed - scale * pattern)))
        scores.append((distance, symbol))
    scores.sort()
    if len(scores) == 1 and scores[0][1] == "." and scores[0][0] < 3:
        return "."
    if len(scores) < 2:
        raise ValueError("Không nhận rõ quân trên ảnh nhỏ.")
    (distance, symbol), (second, runner_up) = scores[:2]
    min_margin = .7 if symbol != "." and runner_up == "." and distance < 10 else 1.5
    if distance > 24 or second - distance < min_margin:
        raise ValueError("Không nhận rõ quân trên ảnh nhỏ.")
    return symbol


def _board_from_pieces(pieces: dict[int, chess.Piece], turn: chess.Color) -> chess.Board:
    position = chess.Board(None)
    for square, piece in pieces.items():
        position.set_piece_at(square, piece)
    position.turn = turn
    for color, rank in ((chess.WHITE, 0), (chess.BLACK, 7)):
        if position.piece_at(chess.square(4, rank)) == chess.Piece(chess.KING, color):
            for file_ in (0, 7):
                square = chess.square(file_, rank)
                if position.piece_at(square) == chess.Piece(chess.ROOK, color):
                    position.castling_rights |= chess.BB_SQUARES[square]
    if not position.is_valid():
        raise ValueError("Vị trí quân cờ chưa hợp lệ.")
    return position


def recognize_board(image: Image.Image, flipped: bool, turn: chess.Color,
                    *, robust: bool = False) -> chess.Board:
    from capture_blue import _is_blue_board, read_pieces as read_blue_pieces
    from capture_theme import read_pieces as read_green_pieces

    blue_error = None
    is_blue = _is_blue_board(image)
    if is_blue:
        try:
            return _board_from_pieces(read_blue_pieces(image, flipped), turn)
        except ValueError as exc:
            blue_error = exc
    try:
        return _recognize_neo_board(image, flipped, turn, robust=robust)
    except ValueError as original:
        readers = (read_green_pieces,) if is_blue else (read_blue_pieces, read_green_pieces)
        for reader in readers:
            try:
                return _board_from_pieces(reader(image, flipped), turn)
            except ValueError:
                continue
        raise blue_error or original


def _recognize_neo_board(image: Image.Image, flipped: bool, turn: chess.Color,
                    *, robust: bool = False) -> chess.Board:
    """Read a Neo board from a captured image; fail on ambiguous squares."""
    backgrounds = _square_backgrounds(image, flipped)
    templates = _piece_templates(*backgrounds)
    red_fills = _red_fill_squares(image, flipped)
    frame = image.resize((512, 512), Image.Resampling.BILINEAR).convert("RGB")
    highlighted = _highlighted_squares(frame, flipped) or set()
    # White pieces can have very small margins against clipped HDR whites.
    min_margin = 0.4 if min(backgrounds[0]) >= 245 else 3
    position = chess.Board(None)
    for square, signature in enumerate(_signature(image, flipped)):
        dark = (chess.square_file(square) + chess.square_rank(square)) % 2 == 0
        square_templates = templates[dark]
        if square in highlighted:
            file_, rank_ = chess.square_file(square), chess.square_rank(square)
            col, row = (7-file_ if flipped else file_), (rank_ if flipped else 7-rank_)
            background = frame.getpixel((col*64+4, row*64+4))
            square_templates = _piece_templates(background, background)[False]
        if robust:
            file_ = chess.square_file(square)
            rank_ = chess.square_rank(square)
            col = 7 - file_ if flipped else file_
            row = rank_ if flipped else 7 - rank_
            cell = frame.crop((col * 64, row * 64, col * 64 + 64, row * 64 + 64))
            try:
                symbol = _robust_piece(signature, square_templates, cell)
            except ValueError as exc:
                raise ValueError(f"Không nhận rõ quân ở ô {chess.square_name(square)}; "
                                 "hãy khoanh sát vùng 8×8 và để quân cờ hiện rõ.") from exc
            if symbol != ".":
                position.set_piece_at(square, chess.Piece.from_symbol(symbol))
            continue
        if square in red_fills:
            symbol = _tinted_piece(signature, templates[dark])
            if symbol != ".":
                position.set_piece_at(square, chess.Piece.from_symbol(symbol))
            continue
        scores = sorted((_difference(signature, sample), symbol)
                        for symbol, sample in square_templates.items())
        (distance, symbol), (second, _) = scores[:2]
        if distance > 35 or second - distance < min_margin:
            raise ValueError(f"Không nhận rõ quân ở ô {chess.square_name(square)}; "
                             "hãy khoanh sát vùng 8×8 và để quân cờ hiện rõ.")
        if symbol != ".":
            position.set_piece_at(square, chess.Piece.from_symbol(symbol))
    position.turn = turn
    position.castling_rights = 0
    for color, rank in ((chess.WHITE, 0), (chess.BLACK, 7)):
        king = position.piece_at(chess.square(4, rank))
        if king == chess.Piece(chess.KING, color):
            for file_ in (0, 7):
                square = chess.square(file_, rank)
                if position.piece_at(square) == chess.Piece(chess.ROOK, color):
                    position.castling_rights |= chess.BB_SQUARES[square]
    if not position.is_valid():
        raise ValueError("Thế cờ nhận từ ảnh không hợp lệ. Kiểm tra lượt đi, vùng bàn và chiều bàn.")
    return position


def _visible_pieces(image: Image.Image, flipped: bool,
                    obscured: set[int], *, robust: bool = False) -> dict[int, chess.Piece]:
    from capture_blue import _is_blue_board, read_pieces as read_blue_pieces
    if _is_blue_board(image):
        try:
            return read_blue_pieces(image, flipped, obscured)
        except ValueError:
            pass
    try:
        return _visible_neo_pieces(image, flipped, obscured, robust=robust)
    except ValueError:
        from capture_theme import read_pieces as read_green_pieces
        try:
            return read_blue_pieces(image, flipped, obscured)
        except ValueError:
            return read_green_pieces(image, flipped, obscured)


def _visible_neo_pieces(image: Image.Image, flipped: bool,
                    obscured: set[int], *, robust: bool = False) -> dict[int, chess.Piece]:
    """Read clear squares when a queued premove obscures part of the board."""
    backgrounds = _square_backgrounds(image, flipped)
    templates = _piece_templates(*backgrounds)
    min_margin = 0.4 if min(backgrounds[0]) >= 245 else 3
    frame = image.resize((512, 512), Image.Resampling.BILINEAR).convert("RGB")
    highlighted = _highlighted_squares(frame, flipped) or set()
    pieces = {}
    for square, signature in enumerate(_signature(image, flipped)):
        if square in obscured:
            continue
        dark = (chess.square_file(square) + chess.square_rank(square)) % 2 == 0
        square_templates = templates[dark]
        if square in highlighted:
            file_, rank_ = chess.square_file(square), chess.square_rank(square)
            col, row = (7-file_ if flipped else file_), (rank_ if flipped else 7-rank_)
            background = frame.getpixel((col*64+4, row*64+4))
            square_templates = _piece_templates(background, background)[False]
        if robust:
            file_, rank_ = chess.square_file(square), chess.square_rank(square)
            col = 7 - file_ if flipped else file_
            row = rank_ if flipped else 7 - rank_
            cell = frame.crop((col * 64, row * 64, col * 64 + 64, row * 64 + 64))
            symbol = _robust_piece(signature, square_templates, cell)
        else:
            scores = sorted((_difference(signature, sample), symbol)
                            for symbol, sample in square_templates.items())
            (distance, symbol), (second, _) = scores[:2]
            if distance > 35 or second - distance < min_margin:
                raise ValueError(f"Không nhận rõ quân ở ô {chess.square_name(square)}.")
        if symbol != ".":
            pieces[square] = chess.Piece.from_symbol(symbol)
    return pieces


def _border_alignment_score(image: Image.Image,
                            box: tuple[int, int, int, int]) -> float:
    """Chessboard grid lines should separate contrasting square colors."""
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    # Compare pixels immediately across each grid line. A wider offset gives
    # the same maximum score to many crops shifted by several pixels, which
    # can bury the actual board outside the candidates we recognize.
    offset = 1
    pixels = image.load()
    contrasts = []
    for line in range(1, 8):
        for lane in range(8):
            x = round(left + line * width / 8)
            y = round(top + (lane + .5) * height / 8)
            before, after = pixels[x - offset, y], pixels[x + offset, y]
            contrasts.append(sum(abs(a - b) for a, b in zip(before[:3], after[:3])))
            x = round(left + (lane + .5) * width / 8)
            y = round(top + line * height / 8)
            before, after = pixels[x, y - offset], pixels[x, y + offset]
            contrasts.append(sum(abs(a - b) for a, b in zip(before[:3], after[:3])))
    values = sorted(contrasts)
    return sum(values[20:-20]) / (len(values) - 40)


def align_board(image: Image.Image, box: tuple[int, int, int, int],
                flipped: bool, turn: chess.Color,
                ) -> tuple[tuple[int, int, int, int], chess.Board, Image.Image]:
    """Trim a small selected border and select the clearest legal board."""
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    valid: list[tuple[float, tuple[int, int, int, int], chess.Board, Image.Image]] = []
    last_error = "Không nhận được bàn cờ từ vùng đã chọn."
    for fraction in (0, .005, .01, .015, .02, .025):
        dx, dy = round(width * fraction), round(height * fraction)
        candidate = (left + dx, top + dy, right - dx, bottom - dy)
        try:
            cropped = board_crop(image, candidate)
        except ValueError as exc:
            last_error = str(exc)
            continue
        backgrounds = _square_backgrounds(cropped, flipped)
        templates = _piece_templates(*backgrounds)
        signatures = _signature(cropped, flipped)
        costs = []
        for square, signature in enumerate(signatures):
            dark = (chess.square_file(square) + chess.square_rank(square)) % 2 == 0
            costs.append({symbol: _difference(signature, sample)
                          for symbol, sample in templates[dark].items()})
        greedy_cost = sum(min(cell.values()) for cell in costs)
        try:
            board = recognize_board(cropped, flipped, turn)
        except ValueError as exc:
            last_error = str(exc)
        else:
            valid.append((greedy_cost, candidate, board, cropped))
    if valid:
        groups = {}
        for item in valid:
            groups.setdefault(item[2].board_fen(), []).append(item)
        if len(groups) > 1:
            ordered = sorted(groups.values(), key=len, reverse=True)
            if len(ordered[0]) * 2 <= len(valid):
                last_error = ("Ảnh chưa rõ: các vùng cắt cho ra vị trí quân khác nhau. "
                              "Hãy khoanh lại sát bàn cờ.")
                valid = []
            else:
                valid = ordered[0]
        if valid:
            _, candidate, board, cropped = min(valid, key=lambda item: item[0])
            return candidate, board, cropped
    # A hand-drawn selection can have a few extra pixels on one side. Search
    # nearby square crops, rank them by where the 8x8 color grid actually lies,
    # then use contrast-tolerant piece matching for small boards.
    image = image.convert("RGB")
    center_x, center_y = (left + right) / 2, (top + bottom) / 2
    options = []
    for shrink in (0, .01, .02, .03, .04, .05):
        size = round(min(width, height) * (1 - shrink))
        for x_shift in (-.015, -.0075, 0, .0075, .015):
            for y_shift in (-.015, -.0075, 0, .0075, .015):
                x = round(center_x + x_shift * size - size / 2)
                y = round(center_y + y_shift * size - size / 2)
                candidate = (x, y, x + size, y + size)
                if (x <= 0 or y <= 0 or candidate[2] >= image.width
                        or candidate[3] >= image.height):
                    continue
                options.append((_border_alignment_score(image, candidate), candidate))
    coarse = sorted(set(options), reverse=True)
    refined = {candidate for _, candidate in coarse[:12]}
    for _, (x, y, right, _) in coarse[:12]:
        size = right - x
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                for size_change in (-2, -1, 0, 1, 2):
                    width_ = size + size_change
                    refined.add((x + dx, y + dy, x + dx + width_, y + dy + width_))
    ranked = sorted(((_border_alignment_score(image, candidate), candidate)
                     for candidate in refined
                     if (0 < candidate[0] < candidate[2] < image.width
                         and 0 < candidate[1] < candidate[3] < image.height)),
                    reverse=True)
    confirmed = {}
    for score, candidate in ranked[:36]:
        if score < 30:
            break
        try:
            cropped = board_crop(image, candidate)
            board = recognize_board(cropped, flipped, turn, robust=True)
        except ValueError as exc:
            last_error = str(exc)
        else:
            confirmed.setdefault(board.board_fen(), []).append((score, candidate, board, cropped))
    if confirmed:
        groups = sorted(confirmed.values(), key=len, reverse=True)
        if len(groups[0]) >= 2 and len(groups[0]) * 2 > sum(map(len, groups)):
            _, candidate, board, cropped = max(groups[0], key=lambda item: item[0])
            return candidate, board, cropped
        raise ValueError("Ảnh chưa đủ rõ để xác nhận vị trí từng quân. "
                         "Hãy khoanh lại sát bàn cờ hoặc phóng to bàn cờ trên màn hình.")
    raise ValueError(last_error)


def _difference(first: bytes, second: bytes) -> float:
    a = np.frombuffer(first, dtype=np.uint8).astype(np.int16)
    b = np.frombuffer(second, dtype=np.uint8)
    return float(np.mean(np.abs(a - b)))


def _highlighted_squares(image: Image.Image, flipped: bool) -> set[int] | None:
    """Find the two last-move squares when the board marks them clearly."""
    frame = image.resize((512, 512), Image.Resampling.BILINEAR).convert("RGB")
    backgrounds = _square_backgrounds(frame, flipped)
    marked = set()
    for row in range(8):
        for col in range(8):
            file_ = 7 - col if flipped else col
            rank = row if flipped else 7 - row
            square = chess.square(file_, rank)
            base = backgrounds[(file_ + rank) % 2 == 0]
            pixel = frame.getpixel((col * 64 + 4, row * 64 + 4))
            # The classic board marks the previous move yellow-green. Blue
            # themes mark it cyan: both green and blue rise relative to red.
            # A red right-click marker has the opposite channel shift.
            if (sum(abs(pixel[channel] - base[channel]) for channel in range(3)) >= 40
                    and (pixel[1] - pixel[0]) - (base[1] - base[0]) >= 8
                    and (pixel[1] > pixel[2] or
                         ((pixel[2] - pixel[0]) - (base[2] - base[0]) >= 12
                          and pixel[2] >= pixel[1]))):
                marked.add(square)
    return marked if len(marked) == 2 else None


def _annotation_squares(image: Image.Image, flipped: bool) -> set[int]:
    """Locate right-click red fills and gold arrows, separate from move marks."""
    frame = image.resize((512, 512), Image.Resampling.BILINEAR).convert("RGB")
    pixels = frame.load()
    marked = set()
    for row in range(8):
        for col in range(8):
            count = 0
            for y in range(row * 64 + 8, row * 64 + 60, 4):
                for x in range(col * 64 + 8, col * 64 + 60, 4):
                    red, green, blue = pixels[x, y]
                    red_marker = red - green > 65 and red - blue > 75 and green - blue < 90
                    gold_arrow = red - green > 45 and green - blue > 65 and red - blue > 110
                    if red_marker or gold_arrow:
                        count += 1
            if count >= 8:
                file_ = 7 - col if flipped else col
                rank = row if flipped else 7 - row
                marked.add(chess.square(file_, rank))
    return marked


def infer_turn(image: Image.Image, board: chess.Board,
               flipped: bool) -> chess.Color | None:
    """Infer the next side from the highlighted previous move when available."""
    if board.board_fen() == chess.STARTING_BOARD_FEN:
        return chess.WHITE
    highlighted = _highlighted_squares(image, flipped)
    if highlighted is None:
        return None
    occupied = [board.piece_at(square) for square in highlighted
                if board.piece_at(square) is not None]
    if len(occupied) == 1:
        return not occupied[0].color
    return None


def _changed_squares(board: chess.Board, move: chess.Move) -> set[int]:
    changed = {move.from_square, move.to_square}
    if board.is_en_passant(move):
        changed.add(move.to_square - 8 if board.turn == chess.WHITE else move.to_square + 8)
    if board.is_castling(move):
        rank = 0 if board.turn == chess.WHITE else 7
        if chess.square_file(move.to_square) == 6:
            changed.update((chess.square(7, rank), chess.square(5, rank)))
        else:
            changed.update((chess.square(0, rank), chess.square(3, rank)))
    return changed


@dataclass
class LiveBoardTracker:
    board: chess.Board
    flipped: bool
    reference: list[bytes] | None = None
    reference_annotations: set[int] = field(default_factory=set)
    unmatched_frames: int = 0
    last_unmatched: list[bytes] | None = None
    deep_probe_signature: list[bytes] | None = None
    deep_checked_signature: list[bytes] | None = None
    deep_probe_since: float = 0.0
    pending_signature: list[bytes] | None = None
    pending_moves: list[chess.Move] | None = None
    pending_since: float = 0.0
    pending_delay: float = 0.0

    def _hold(self, moves: list[chess.Move], current: list[bytes],
              now: float, highlighted: set[int] | None) -> list[chess.Move]:
        self.pending_moves = moves
        self.pending_signature = current
        self.pending_since = now
        self.pending_delay = .12 if highlighted else .45
        self.last_unmatched = None
        self.unmatched_frames = 0
        self.deep_probe_signature = None
        self.deep_checked_signature = None
        return []

    def observe(self, image: Image.Image, now: float | None = None) -> list[chess.Move]:
        now = time.monotonic() if now is None else now
        current = _signature(image, self.flipped)
        annotations = _annotation_squares(image, self.flipped)
        if self.reference is None:
            self.reference = current
            self.reference_annotations = annotations
            return []
        if self.pending_signature is not None:
            if max(_difference(a, b) for a, b in zip(self.pending_signature, current)) < 2.5:
                if now - self.pending_since >= self.pending_delay:
                    moves = self.pending_moves or []
                    for move in moves:
                        self.board.push(move)
                    self.reference = current
                    self.reference_annotations = annotations
                    self.pending_signature = None
                    self.pending_moves = None
                    self.unmatched_frames = 0
                    self.last_unmatched = None
                    self.deep_probe_signature = None
                    self.deep_checked_signature = None
                    return moves
                return []
            # A reply may arrive before the first position has settled for
            # long enough. Retain that legal candidate and reconcile one
            # reply, instead of discarding it and searching from scratch.
            if self.pending_moves:
                try:
                    visible = recognize_board(image, self.flipped, self.board.turn,
                                              robust=True).piece_map()
                except ValueError:
                    visible = None
                if visible is not None:
                    probe = self.board.copy(stack=False)
                    pending = list(self.pending_moves)
                    for move in pending:
                        probe.push(move)
                    replies = []
                    for reply in list(probe.legal_moves):
                        probe.push(reply)
                        if probe.piece_map() == visible:
                            replies.append(reply)
                        probe.pop()
                    if len(replies) == 1:
                        return self._hold(pending + replies, current, now,
                                          _highlighted_squares(image, self.flipped))
            self.pending_signature = None
            self.pending_moves = None
        changes = [_difference(a, b) for a, b in zip(self.reference, current)]
        stable_annotations = bool(annotations) and annotations == self.reference_annotations
        if max(changes) < (4 if stable_annotations else 7):
            self.unmatched_frames = 0
            return []
        same_unmatched = (self.last_unmatched is not None and max(
            _difference(a, b) for a, b in zip(self.last_unmatched, current)
        ) < 2.5)
        if same_unmatched and not annotations:
            self.unmatched_frames += 1
        candidates: list[tuple[float, chess.Move, set[int]]] = []
        seen: set[tuple[int, int]] = set()
        for move in sorted(self.board.legal_moves,
                           key=lambda item: item.promotion not in (None, chess.QUEEN)):
            endpoints = (move.from_square, move.to_square)
            if endpoints in seen:  # Prefer queen when promotion endpoints coincide.
                continue
            seen.add(endpoints)
            changed = _changed_squares(self.board, move)
            marked_move = stable_annotations and bool(
                {move.from_square, move.to_square} & annotations)
            if min(changes[move.from_square], changes[move.to_square]) < (4 if marked_move else 8):
                continue
            signal = sum(changes[square] for square in changed)
            spill = sum(sorted((amount for square, amount in enumerate(changes)
                                if square not in changed), reverse=True)[:2])
            candidates.append((signal - spill, move, changed))
        candidates.sort(key=lambda item: item[0], reverse=True)
        highlighted = _highlighted_squares(image, self.flipped)
        if candidates:
            best_score, move, expected = candidates[0]
            marked_move = stable_annotations and bool(expected & annotations)
            if (best_score >= (10 if marked_move else 22)
                    and (len(candidates) == 1 or best_score - candidates[1][0] >= 4)
                    and sum(amount for square, amount in enumerate(changes)
                            if square not in expected and amount > 8)
                    <= sum(changes[s] for s in expected) * .55
                    and (highlighted is None
                         or highlighted == {move.from_square, move.to_square})):
                return self._hold([move], current, now, highlighted)

        # Animation frames vary on every capture. Running full piece reading
        # and a two-ply search on each one creates a long queue. Wait for two
        # matching frames, then search that settled position once.
        if (self.deep_checked_signature is not None and max(
            _difference(a, b) for a, b in zip(self.deep_checked_signature, current)
        ) < 2.5):
            return []
        settled = (self.deep_probe_signature is not None and max(
            _difference(a, b) for a, b in zip(self.deep_probe_signature, current)
        ) < 2.5)
        if not settled:
            self.deep_probe_signature = current
            self.deep_probe_since = now
            self.last_unmatched = current
            self.unmatched_frames = 0 if annotations else 1
            return []
        probe_since = self.deep_probe_since
        self.deep_probe_signature = None
        self.deep_checked_signature = current

        def hold_settled(moves: list[chess.Move]) -> list[chess.Move]:
            self._hold(moves, current, probe_since, highlighted)
            if now - probe_since >= self.pending_delay:
                return self.observe(image, now=now)
            return []

        # Two moves may occur between captured frames. Match the visible piece
        # placement to legal pairs rather than guessing a single move.
        try:
            target = (_visible_pieces(image, self.flipped, annotations) if annotations
                      else recognize_board(image, self.flipped, self.board.turn).piece_map())
        except ValueError:
            try:
                target = (_visible_pieces(image, self.flipped, annotations, robust=True)
                          if annotations else recognize_board(
                              image, self.flipped, self.board.turn, robust=True).piece_map())
            except ValueError:
                # An arrow across a piece can make its sprite temporarily
                # unrecognizable. Keep the known position until a clear frame.
                if annotations:
                    self.last_unmatched = None
                    self.unmatched_frames = 0
                else:
                    self.last_unmatched = current
                    self.unmatched_frames = max(1, self.unmatched_frames)
                return []
        visible = set(chess.SQUARES) - annotations

        def matches_visible(position: chess.Board) -> bool:
            return all(position.piece_at(square) == target.get(square)
                       for square in visible)

        def move_is_visible(move: chess.Move) -> bool:
            return not annotations or (move.from_square not in annotations
                                       and move.to_square not in annotations)

        if matches_visible(self.board):
            # A drawing is not a new board baseline: when it is cleared by a
            # left click, that visual change must not compete with the move.
            if not annotations:
                self.reference = current
                self.reference_annotations = annotations
            self.unmatched_frames = 0
            self.last_unmatched = None
            self.deep_checked_signature = None
            return []
        # Colored drawings can make the signature-based score too noisy, but
        # piece placement still gives an unambiguous legal move when readable.
        singles = []
        probe = self.board.copy(stack=False)
        for move in list(probe.legal_moves):
            probe.push(move)
            if move_is_visible(move) and matches_visible(probe):
                singles.append(move)
            probe.pop()
        if len(singles) == 1:
            move = singles[0]
            if highlighted is None or highlighted == {move.from_square, move.to_square}:
                return hold_settled([move])
        matches: list[tuple[chess.Move, chess.Move]] = []
        probe = self.board.copy(stack=False)
        for first in list(probe.legal_moves):
            probe.push(first)
            for second in list(probe.legal_moves):
                probe.push(second)
                if (move_is_visible(first) and move_is_visible(second)
                        and matches_visible(probe)):
                    matches.append((first, second))
                probe.pop()
            probe.pop()
        if len(matches) == 1:
            pair = list(matches[0])
            if (highlighted is None or highlighted
                    == {pair[-1].from_square, pair[-1].to_square}):
                return hold_settled(pair)
        self.last_unmatched = current
        if annotations:
            self.unmatched_frames = 0
        else:
            self.unmatched_frames = max(1, self.unmatched_frames)
        return []
