"""Find an 8x8 board in a broad window selection before reading pieces."""
import cv2
import numpy as np
from PIL import Image


def capture_selection(start, end, scale, image_size):
    """A click selects the whole window for automatic board finding."""
    box = (round(min(start[0], end[0]) / scale),
           round(min(start[1], end[1]) / scale),
           round(max(start[0], end[0]) / scale),
           round(max(start[1], end[1]) / scale))
    if min(box[2]-box[0], box[3]-box[1]) < 160:
        return (0, 0, *image_size)
    return box


def locate_board(source, selection, flipped, turn):
    from live_capture import _border_alignment_score, recognize_board, align_board
    left, top, right, bottom = selection
    region = source.crop(selection).convert("RGB")
    if abs(region.width-region.height) <= min(region.size)*.02:
        try:
            return selection, recognize_board(region, flipped, turn, robust=True), region
        except ValueError:
            pass
    scale = min(1, 1100 / max(region.size))
    small = region.resize((round(region.width*scale), round(region.height*scale)))
    gray = cv2.cvtColor(np.asarray(small), cv2.COLOR_RGB2GRAY)
    contours, _ = cv2.findContours(cv2.Canny(gray, 30, 90), cv2.RETR_LIST,
                                  cv2.CHAIN_APPROX_SIMPLE)
    rectangles = set()
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if min(w, h) >= 180 and .9 < w/h < 1.1:
            rectangles.add((x, y, w, h))
    rectangles = sorted(rectangles, key=lambda r: abs(r[2]-r[3]))[:8]
    candidates = set()
    for x, y, w, h in rectangles:
        for trim in range(0, 22, 2):
            size = min(w, h)-trim
            for dx in range(0, 13, 2):
                for dy in range(0, 13, 2):
                    box = (x+dx, y+dy, x+dx+size, y+dy+size)
                    if box[0] > 0 and box[1] > 0 and box[2] < small.width and box[3] < small.height:
                        candidates.add(box)
    ranked = sorted(candidates, key=lambda b: _border_alignment_score(small, b), reverse=True)
    best_error = None
    for index, box in enumerate(ranked[:32]):
        cropped = small.crop(box)
        try:
            board = recognize_board(cropped, flipped, turn, robust=True)
        except ValueError as exc:
            if index == 0:
                best_error = exc
            continue
        actual = (left+round(box[0]/scale), top+round(box[1]/scale),
                  left+round(box[2]/scale), top+round(box[3]/scale))
        native = source.crop(actual)
        try:
            confirmed = recognize_board(native, flipped, turn, robust=True)
        except ValueError as exc:
            if index == 0:
                best_error = exc
            continue
        if confirmed.board_fen() != board.board_fen():
            continue
        return actual, confirmed, native
    if abs(region.width-region.height) <= min(region.size)*.06:
        return align_board(source, selection, flipped, turn)
    if ranked and _border_alignment_score(small, ranked[0]) > 45:
        detail = f" Chi tiết: {best_error}" if best_error is not None else ""
        raise ValueError("Đã tìm thấy khung bàn 8×8 nhưng chưa nhận rõ quân cờ. "
                         "Hãy kiểm tra kiểu quân, chiều bàn và lượt hiện tại." + detail)
    raise ValueError("Chưa tìm thấy bàn 8×8 rõ trong vùng chọn; hãy để toàn bộ bàn hiện trong cửa sổ.")
