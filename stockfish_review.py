"""Ứng dụng cờ vua: đánh giá kín khi chơi, phân tích sâu khi xem lại PGN."""

from __future__ import annotations

import io
import hashlib
import queue
import re
import shutil
import sys
import threading
import traceback
import time
import tkinter as tk
from collections import Counter, defaultdict
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from uuid import uuid4

try:
    import chess
    import chess.engine
    import chess.pgn
except ImportError:
    messagebox.showerror("Thiếu thư viện", "Cài python-chess bằng lệnh:\npython -m pip install python-chess")
    raise SystemExit(2)

from PIL import Image, ImageTk

from analysis_core import (
    EngineSession, LABELS, score_text,
)
from app_paths import app_home
from chesscom_import import sync_recent_games
from coach import explain_move
from grade_badges import draw_badge, make_badge, text_color
from local_store import (load_favorites, load_last_username, prune_old_games,
                         save_favorites, save_last_username)
from live_capture import (LiveBoardTracker, WindowCaptureStream, align_board,
                          board_crop, infer_turn, recognize_board, reduce_glare,
                          visible_windows)
from material import DISPLAY_ORDER, material_snapshot
from board_locator import capture_selection, locate_board
from window_layout import monitor_work_area, fit_window_bounds
from opening_guide import fetch_master_opening, get_opening_guide, opening_explanation
from opening_school import show_opening_school
from personal_stats_ui import show_personal_stats


PIECES = {
    "K": "♔", "Q": "♕", "R": "♖", "B": "♗", "N": "♘", "P": "♙",
    "k": "♚", "q": "♛", "r": "♜", "b": "♝", "n": "♞", "p": "♟",
}
COACH_MOODS = {
    "brilliant": "celebrating", "great": "celebrating",
    "best": "celebrating", "excellent": "celebrating",
    "tricky": "thinking", "inaccuracy": "thinking", "miss": "angry",
    "mistake": "angry", "blunder": "angry",
}
PGN_GRADE_NAGS = {1: "Great Move", 2: "Mistake", 3: "Brilliant",
                  4: "Blunder", 5: "Tricky (!?)", 6: "Inaccuracy"}
APP_HOME = app_home()
GAMES_DIR = APP_HOME / "data" / "games"
REPORTS_DIR = APP_HOME / "data" / "reports"
SQUARE = 64
BOARD_SIZE = 8 * SQUARE
LIVE_RECOVERY_STABLE_FRAMES = 4
REVIEW_PREVIEW_SECONDS = 0.45
REVIEW_DEEP_SECONDS = 120.0
REVIEW_INTERACTIVE_SECONDS = 1.0
ANALYSIS_SPEEDS = {
    "Cực nhanh · 0,2 giây": 0.2,
    "Nhanh · 0,5 giây": 0.5,
    "Kỹ · 2 giây": 2.0,
}


def local_filename(name: str, extension: str) -> str:
    stem = re.sub(r'[<>:"/\\|?*]+', "_", Path(name).stem).strip(" ._") or "van-co"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return f"{stem}-{stamp}-{uuid4().hex[:6]}{extension}"


def save_local_pgn(content: str, name: str) -> Path:
    GAMES_DIR.mkdir(parents=True, exist_ok=True)
    target = GAMES_DIR / local_filename(name, ".pgn")
    target.write_text(content.rstrip() + "\n", encoding="utf-8")
    return target


def resolve_engine(value: str) -> str:
    found = shutil.which(value)
    if found:
        return found
    path = Path(value.strip('"')).expanduser()
    if path.is_file():
        return str(path.resolve())
    raise FileNotFoundError("Chưa tìm thấy Stockfish. Hãy chọn tệp stockfish.exe.")


def game_phase(board: chess.Board) -> str:
    if board.fullmove_number <= 12:
        return "Khai cuộc"
    if len(board.piece_map()) <= 12:
        return "Tàn cuộc"
    return "Trung cuộc"


def compute_stats(
    games: list[chess.pgn.Game], player: str, engine_path: str,
    seconds: float, progress: queue.Queue, cancel: threading.Event, generation: int,
    engine_session: EngineSession | None = None,
) -> dict:
    matching = [g for g in games if player.casefold() in (
        g.headers.get("White", "").casefold(), g.headers.get("Black", "").casefold()
    )]
    if not matching:
        raise ValueError(f"Không có ván nào của {player} trong PGN đã mở.")
    total = 0
    for game in matching:
        count_board = game.board()
        for move in game.mainline_moves():
            side = "White" if count_board.turn else "Black"
            if game.headers.get(side, "").casefold() == player.casefold():
                total += 1
            count_board.push(move)
    rows: list[dict] = []
    session = engine_session or EngineSession()
    try:
        for game in matching:
            board = game.board()
            for move in game.mainline_moves():
                if cancel.is_set():
                    return {"cancelled": True}
                side = "White" if board.turn == chess.WHITE else "Black"
                if game.headers.get(side, "").casefold() == player.casefold():
                    try:
                        assessment = session.assess(
                            engine_path, board, move, seconds,
                            seconds >= REVIEW_DEEP_SECONDS, cancel,
                        )
                    except InterruptedError:
                        return {"cancelled": True}
                    rows.append({
                        "phase": game_phase(board), "color": "Trắng" if board.turn else "Đen",
                        "grade": assessment["category"],
                        "loss": min(assessment["cp_loss"], 1000),
                        "ep_loss": assessment["ep_loss"],
                        "mate": assessment["mate"],
                    })
                    progress.put((generation, "progress", len(rows), total))
                board.push(move)
        return {"player": player, "games": len(matching), "rows": rows}
    finally:
        session.close()


def format_stats(stats: dict) -> str:
    rows = stats["rows"]
    if not rows:
        return "Không có nước đi nào để thống kê."
    counts = Counter(row["grade"] for row in rows)
    average = sum(row["loss"] for row in rows) / len(rows)
    average_ep = sum(row["ep_loss"] for row in rows) / len(rows)
    good = sum(counts[name] for name in (
        "brilliant", "great", "best", "excellent", "good", "book", "forced", "tricky"
    ))
    lines = [
        f"THỐNG KÊ NÂNG CAO — {stats['player']}",
        f"{stats['games']} ván · {len(rows)} nước · {good / len(rows):.0%} nước tốt",
        f"Mất điểm kỳ vọng trung bình: {average_ep * 100:.1f}%",
        f"Độ lệch trung bình: {average:.0f} cp",
        "",
        "PHÂN LOẠI NƯỚC ĐI",
    ]
    for code, (label, _color) in LABELS.items():
        lines.append(f"  {label}: {counts[code]} ({counts[code] / len(rows):.0%})")
    lines.extend(["", "THEO GIAI ĐOẠN"])
    phase_groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        phase_groups[row["phase"]].append(row)
    for name in ("Khai cuộc", "Trung cuộc", "Tàn cuộc"):
        group = phase_groups[name]
        if group:
            avg = sum(row["ep_loss"] for row in group) / len(group)
            lines.append(f"  {name}: {len(group)} nước, mất {avg * 100:.1f}% điểm kỳ vọng TB")
    lines.extend(["", "THEO MÀU QUÂN"])
    for name in ("Trắng", "Đen"):
        group = [row for row in rows if row["color"] == name]
        if group:
            avg = sum(row["ep_loss"] for row in group) / len(group)
            lines.append(f"  {name}: {len(group)} nước, mất {avg * 100:.1f}% điểm kỳ vọng TB")
    enough = [(name, sum(row["ep_loss"] for row in group) / len(group))
              for name, group in phase_groups.items() if len(group) >= 5]
    lines.extend(["", "ĐIỂM MẠNH / ĐIỂM CẦN LUYỆN"])
    if len(enough) >= 2:
        lines.append(f"  Mạnh nhất: {min(enough, key=lambda item: item[1])[0]}")
        lines.append(f"  Cần luyện thêm: {max(enough, key=lambda item: item[1])[0]}")
    else:
        lines.append("  Cần thêm ván để so sánh các giai đoạn.")
    lines.extend(["", "Ghi chú: Dùng ngưỡng Expected Points của Chess.com với mô hình tỷ lệ thắng Lichess.",
                  "Các nhãn vẫn là ước lượng; Chess.com còn dùng Elo và quy tắc riêng.",
                  "Khai cuộc: 12 lượt đầu; tàn cuộc: còn tối đa 12 quân trên bàn.",
                  "Các tình huống chiếu hết được giới hạn 1000 cp khi tính trung bình."])
    return "\n".join(lines)


def compute_overview(
    game: chess.pgn.Game, engine_path: str, progress: queue.Queue,
    generation: int, cancel: threading.Event,
    deep_seconds: float = REVIEW_DEEP_SECONDS,
    engine_session: EngineSession | None = None,
) -> dict:
    """Show a quick summary, then replace each move with a deep result."""
    moves = list(game.mainline_moves())
    assessments: list[dict] = []
    session = engine_session or EngineSession()
    try:
        for phase, seconds in (("preview", REVIEW_PREVIEW_SECONDS),
                               ("deep", deep_seconds)):
            if cancel.is_set():
                return {"cancelled": True}
            board = game.board()
            for index, move in enumerate(moves, 1):
                if cancel.is_set():
                    return {"cancelled": True}
                try:
                    assessment = session.assess(
                        engine_path, board, move, seconds, phase == "deep", cancel,
                    )
                except InterruptedError:
                    return {"cancelled": True}
                assessment["provisional"] = phase == "preview"
                if phase == "preview":
                    assessments.append(assessment)
                else:
                    assessments[index - 1] = assessment
                progress.put((generation, phase, index, len(moves), assessment,
                              board.fen(), move.uci(), board.turn))
                board.push(move)
            if phase == "preview":
                progress.put((generation, "preview_done"))
        return {"assessments": assessments, "total": len(moves)}
    finally:
        session.close()


def accuracy_summary(positions: list[chess.Board], moves: list[chess.Move],
                     scores: dict[tuple[str, str], float],
                     ply: int) -> dict[chess.Color, tuple[float | None, int, int]]:
    """Mean move accuracy by color through the displayed position."""
    totals = {chess.WHITE: [0.0, 0, 0], chess.BLACK: [0.0, 0, 0]}
    for index in range(min(ply, len(moves))):
        board = positions[index]
        item = totals[board.turn]
        item[2] += 1
        accuracy = scores.get((board.fen(), moves[index].uci()))
        if accuracy is not None:
            item[0] += accuracy
            item[1] += 1
    return {
        color: (total / counted if counted else None, counted, possible)
        for color, (total, counted, possible) in totals.items()
    }


def _observe_live_frame(
    tracker: LiveBoardTracker, source: Image.Image,
    region: tuple[int, int, int, int],
) -> list[chess.Move]:
    return tracker.observe(board_crop(source, region))


def _observe_live_frames(tracker, sources, region):
    moves = []
    for source in sources:
        moves.extend(_observe_live_frame(tracker, source, region))
    return moves


def _observe_board_frames(tracker, boards):
    moves = []
    for board in boards:
        moves.extend(tracker.observe(board))
    return moves


def _read_live_recovery(
    source: Image.Image,
    selection: tuple[int, int, int, int],
    region: tuple[int, int, int, int] | None,
    tracker_flipped: bool,
    tracker_turn: chess.Color,
    current: chess.Board,
    turn_uncertain: bool,
) -> tuple[tuple | None, list[chess.Move]]:
    """Read and reconcile a screenshot without touching Tk widgets."""

    def position_rank(candidate: tuple) -> tuple:
        _, board, _, source_flipped, turn_known = candidate
        own_pawns = sum(
            chess.square_rank(square) == (1 if piece.color else 6)
            for square, piece in board.piece_map().items()
            if piece.piece_type == chess.PAWN
        )
        mirrored_pawns = sum(
            chess.square_rank(square) == (6 if piece.color else 1)
            for square, piece in board.piece_map().items()
            if piece.piece_type == chess.PAWN
        )
        own_kings = sum(
            chess.square_rank(board.king(color)) == (0 if color else 7)
            for color in (chess.WHITE, chess.BLACK)
        )
        return (board.board_fen() == current.board_fen(),
                own_pawns - mirrored_pawns + 2 * own_kings,
                turn_known, source_flipped == tracker_flipped)

    def accept_position(aligned, board, frame, source_flipped):
        inferred = infer_turn(frame, board, source_flipped)
        turn_known = inferred is not None
        if inferred is None:
            if board.board_fen() == current.board_fen():
                board.turn = current.turn
                turn_known = not turn_uncertain
        else:
            board.turn = inferred
        return ((aligned, board, frame, source_flipped, turn_known)
                if board.is_valid() else None)

    found = None
    if region is not None:
        try:
            frame = board_crop(source, region)
        except ValueError:
            pass
        else:
            candidates = []
            for source_flipped in (tracker_flipped, not tracker_flipped):
                for turn in (tracker_turn, not tracker_turn):
                    try:
                        board = recognize_board(frame, source_flipped, turn, robust=True)
                    except ValueError:
                        continue
                    candidate = accept_position(region, board, frame, source_flipped)
                    if candidate is not None:
                        candidates.append(candidate)
                        break
            if candidates:
                found = max(candidates, key=position_rank)
    if found is None:
        candidates = []
        for source_flipped in (tracker_flipped, not tracker_flipped):
            for turn in (tracker_turn, not tracker_turn):
                try:
                    aligned, board, frame = locate_board(source, selection,
                                                        source_flipped, turn)
                except ValueError:
                    continue
                candidate = accept_position(aligned, board, frame, source_flipped)
                if candidate is not None:
                    candidates.append(candidate)
                    break
        if candidates:
            found = max(candidates, key=position_rank)
    if found is None:
        return None, []

    _, board, _, source_flipped, turn_known = found
    matches: list[list[chess.Move]] = []
    if (board.board_fen() != current.board_fen()
            and turn_known and source_flipped == tracker_flipped):
        probe = current.copy(stack=False)
        target = board.piece_map()
        if board.turn != current.turn:
            for move in list(probe.legal_moves):
                probe.push(move)
                if probe.piece_map() == target:
                    matches.append([move])
                probe.pop()
        else:
            for first in list(probe.legal_moves):
                probe.push(first)
                for second in list(probe.legal_moves):
                    probe.push(second)
                    if probe.piece_map() == target:
                        matches.append([first, second])
                    probe.pop()
                probe.pop()
    return found, matches[0] if len(matches) == 1 else []


class ChessReviewApp:
    def __init__(self, root: tk.Tk) -> None:
        global SQUARE, BOARD_SIZE
        self.root = root
        self.root.title("Stockfish Review · 2026.12.15.9 · Theo dõi nhanh hơn")
        self.root.geometry("1220x770")
        self.root.minsize(1080, 680)
        if sys.platform == "win32":
            self.root.state("zoomed")
        SQUARE = max(56, min(88, (self.root.winfo_screenheight() - 220) // 8,
                             (self.root.winfo_screenwidth() - 560) // 8))
        BOARD_SIZE = 8 * SQUARE
        self.header_icon = None
        icon_folder = Path(__file__).resolve().parent / "assets"
        icon_png = icon_folder / "stockfish_review.png"
        if icon_png.is_file():
            with Image.open(icon_png) as source:
                icon = source.convert("RGBA")
                self.header_icon = ImageTk.PhotoImage(icon.resize((38, 38), Image.Resampling.LANCZOS))
                self.window_icon = ImageTk.PhotoImage(icon.resize((64, 64), Image.Resampling.LANCZOS))
            self.root.iconphoto(True, self.window_icon)
        icon_ico = icon_folder / "stockfish_review.ico"
        if sys.platform == "win32" and icon_ico.is_file():
            self.root.iconbitmap(default=str(icon_ico))
        self._set_style()
        self.piece_folder = Path(__file__).resolve().parent / "pieces"
        self.piece_images = {}
        self.capture_icons = {}
        self._load_piece_images()
        piece_folder = self.piece_folder
        self.coach_images: dict[str, dict[str, tk.PhotoImage]] = {}
        for mood, filename in (
            ("neutral", "bruno_coach.png"),
            ("celebrating", "bruno_celebrating.png"),
            ("thinking", "bruno_thinking.png"),
            ("angry", "bruno_angry.png"),
        ):
            asset = piece_folder / filename
            if asset.is_file():
                source = tk.PhotoImage(file=str(asset))
                self.coach_images[mood] = {
                    "tip": source.subsample(24, 24),
                    "overview": source.subsample(12, 12),
                    "popup": source.subsample(10, 10),
                }
        self.coach_mood = "neutral"
        self.coach_panel: ttk.Frame | None = None
        self.coach_close = None
        self.material_state: dict = {}
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.analysis_engine = EngineSession()
        self.stats_executor = ThreadPoolExecutor(max_workers=1)
        self.stats_engine = EngineSession()
        self.overview_executor = ThreadPoolExecutor(max_workers=1)
        self.sync_executor = ThreadPoolExecutor(max_workers=1)
        self.opening_executor = ThreadPoolExecutor(max_workers=2)
        self.live_executor = ThreadPoolExecutor(max_workers=1)
        self.opening_guide_future = self.opening_executor.submit(get_opening_guide)
        self.opening_guide_ready = False
        self.opening_results: queue.Queue[tuple[int, Future]] = queue.Queue()
        self.opening_cache: dict[int, dict | None] = {}
        self.opening_pending: set[int] = set()
        self.sync_events: queue.Queue = queue.Queue()
        self.sync_future: Future | None = None
        self.user_acted = False
        self.current_game_path: Path | None = None
        self.game_paths: list[Path] = []
        self.original_review_state: dict | None = None
        self.variation_save_path: Path | None = None
        self.variation_start_ply: int | None = None
        self.overview_events: queue.Queue = queue.Queue()
        self.overview_future: Future | None = None
        self.overview_generation = 0
        self.overview_cancel = threading.Event()
        self.overview_engine = EngineSession()
        self.overview_assessments: dict[int, dict] = {}
        self.overview_counts: dict[str, Counter] = {"white": Counter(), "black": Counter()}
        self.overview_points: list[float] = []
        self.accuracy_scores: dict[tuple[str, str], float] = {}
        self.accuracy_failed: set[tuple[str, str]] = set()
        self.accuracy_epoch = 0
        self.accuracy_future_epoch = 0
        self.accuracy_live_reset_pending = False
        self.accuracy_executor = ThreadPoolExecutor(max_workers=1)
        self.accuracy_engine = EngineSession(threads=1)
        self.accuracy_future: Future | None = None
        self.accuracy_key: tuple[str, str] | None = None
        self.accuracy_white_var = tk.StringVar(value="Trắng —")
        self.accuracy_black_var = tk.StringVar(value="Đen —")
        self.results: queue.Queue[tuple[int, Future]] = queue.Queue()
        self.progress_results: queue.Queue[tuple[int, chess.engine.Score, float]] = queue.Queue()
        self.stats_events: queue.Queue = queue.Queue()
        self.stats_cancel = threading.Event()
        self.stats_window: tk.Toplevel | None = None
        self.stats_generation = 0
        self.future: Future | None = None
        self.analysis_cancel: threading.Event | None = None
        self.analysis_job: str | None = None
        self.generation = 0
        self.analysis_cache: dict[tuple[int, bool], dict] = {}
        self.score_cache: dict[int, tuple[chess.engine.Score | None, float]] = {}
        self.bar_display_share = 0.5
        self.bar_target_share = 0.5
        self.bar_last_score: chess.engine.Score | None = None
        self.bar_job: str | None = None
        self.bar_hovered = False
        self.best_arrow_cache: dict[int, chess.Move] = {}
        self.reviewing = False
        self.review_stage = "manual"
        self.live_tracker: LiveBoardTracker | None = None
        self.live_stream: WindowCaptureStream | None = None
        self.live_window: int | None = None
        self.live_region: tuple[int, int, int, int] | None = None
        self.live_selection_region: tuple[int, int, int, int] | None = None
        self.live_job: str | None = None
        self.live_processing: Future | None = None
        self.live_processing_kind = ""
        self.live_processing_source: Image.Image | None = None
        self.live_processing_tracker: LiveBoardTracker | None = None
        self.live_recovery_after = 0.0
        self.live_game_path: Path | None = None
        self.live_window_title = ""
        self.live_moves: list[chess.Move] | None = None
        self.live_positions: list[chess.Board] | None = None
        self.live_branch_active = False
        self.live_flipped = False
        self.live_turn_uncertain = False
        self._closing = False
        self.full = True
        self.flipped = False
        self.selected_square: int | None = None
        self.marked_squares: set[int] = set()
        self.arrows: set[tuple[int, int]] = set()
        self.left_press_square: int | None = None
        self.right_press_square: int | None = None
        self.left_dragging = False
        self.right_dragging = False
        self.drag_item: int | None = None
        self.autoplay_job: str | None = None
        self.games: list[chess.pgn.Game] = []
        self.current_game: chess.pgn.Game | None = None
        self.manual_save_path: Path | None = None
        self.manual_branch_source: Path | None = None
        self.moves: list[chess.Move] = []
        self.reference_labels: dict[int, str] = {}
        self.positions: list[chess.Board] = [chess.Board()]
        self.ply = 0
        self.engine_var = tk.StringVar(value=str(APP_HOME / "engine" / "stockfish.exe"))
        self.username_var = tk.StringVar(value=load_last_username(GAMES_DIR))
        self.seconds_var = tk.StringVar(value=str(int(REVIEW_INTERACTIVE_SECONDS)))
        self.depth_hint_var = tk.StringVar(value="Ôn tập · đánh giá nhanh rồi kiểm tra 1 giây")
        self.speed_var = tk.StringVar(value="Nhanh · 0,5 giây")
        self.status_var = tk.StringVar(value="")
        self.grade_var = tk.StringVar(value="Chưa có nước đi")
        self.detail_var = tk.StringVar(value="")
        self.eval_var = tk.StringVar(value="0.00")
        self.bar_orientation_var = tk.StringVar(value="Thanh đánh giá: Đen ở trên, Trắng ở dưới")
        self.game_var = tk.StringVar(value="")
        self.live_status_var = tk.StringVar(value="Chọn cửa sổ và vùng bàn cờ trước khi bắt đầu ván.")
        self.fit_job: str | None = None
        self.monitor_area = None
        self._build_ui()
        self.root.bind("<Configure>", self._schedule_board_fit, add="+")
        self.fit_job = self.root.after(100, self._fit_board_to_window)
        self.root.after(250, self._check_window_monitor)
        self._render_board()
        self._draw_bar(None)
        self.root.after(100, self._poll_results)
        self.root.after(100, self._poll_stats)
        self.root.after(100, self._poll_overview)
        self.root.after(150, self._poll_accuracy)
        self.root.after(100, self._poll_sync)
        self.root.after(150, self._poll_opening_results)
        self.root.after(400, self._sync_games_on_start)
        self.root.after(24 * 60 * 60 * 1000, self._cleanup_tick)
        self.root.bind("<Left>", lambda _event: self._go_to(self.ply - 1))
        self.root.bind("<Right>", lambda _event: self._go_to(self.ply + 1))
        self.root.bind("<Home>", lambda _event: self._go_to(0))
        self.root.bind("<End>", lambda _event: self._go_to(len(self.moves)))
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _load_piece_images(self) -> None:
        """Keep the Neo sprites sharp as the board changes size."""
        self.piece_images = {}
        for color in "wb":
            for piece in "KQRBNP":
                path = self.piece_folder / f"{color}{piece}.png"
                if not path.is_file():
                    continue
                with Image.open(path) as source:
                    sprite = source.convert("RGBA")
                    self.piece_images[(color, piece)] = ImageTk.PhotoImage(
                        sprite.resize((SQUARE, SQUARE), Image.Resampling.LANCZOS)
                    )
                    if piece in "PNBRQ" and (color, piece) not in self.capture_icons:
                        self.capture_icons[(color, piece)] = ImageTk.PhotoImage(
                            sprite.resize((18, 18), Image.Resampling.LANCZOS)
                        )

    def _schedule_board_fit(self, event: tk.Event) -> None:
        if event.widget is not self.root:
            return
        if self.fit_job is not None:
            self.root.after_cancel(self.fit_job)
        self.fit_job = self.root.after(120, self._fit_board_to_window)

    def _schedule_main_fit(self, _event: tk.Event) -> None:
        if self.fit_job is not None:
            self.root.after_cancel(self.fit_job)
        self.fit_job = self.root.after(120, self._fit_board_to_window)

    def _check_window_monitor(self) -> None:
        """Monitor changes can happen without a useful Tk resize event."""
        if self.root.state() != "iconic":
            area = monitor_work_area(self.root.winfo_id())
            if area is not None and area != self.monitor_area:
                self.monitor_area = area
                left, top, right, bottom = area
                self.root.minsize(min(1080, right - left - 16),
                                  min(680, bottom - top - 48))
                if self.root.state() == "normal":
                    original = (self.root.winfo_x(), self.root.winfo_y(),
                                self.root.winfo_width(), self.root.winfo_height())
                    x, y, width, height = fit_window_bounds(*original, area)
                    if original != (x, y, width, height):
                        # Convert negative virtual desktop coordinates to Tk's
                        # right/bottom-relative geometry syntax.
                        sx = f"+{x}" if x >= 0 else f"-{self.root.winfo_screenwidth() - x - width}"
                        sy = f"+{y}" if y >= 0 else f"-{self.root.winfo_screenheight() - y - height}"
                        self.root.geometry(f"{width}x{height}{sx}{sy}")
                if self.fit_job is not None:
                    self.root.after_cancel(self.fit_job)
                self.fit_job = self.root.after(120, self._fit_board_to_window)
        self.root.after(500, self._check_window_monitor)

    def _fit_board_to_window(self) -> None:
        """Resize only visual widgets when a window moves or changes monitors."""
        global SQUARE, BOARD_SIZE
        self.fit_job = None
        width = self.main_container.winfo_width()
        height = self.main_container.winfo_height()
        if width <= 1 or height <= 1:
            return
        board_height = height - 26 - 20 - 76
        board_width = width - 28 - 20 - 14 - 48 - 500
        square = max(24, min(120, board_height // 8, board_width // 8))
        right_width = width - (8 * square + 48 + 20 + 28 + 14)
        self.review_sidebar.configure(width=max(230, min(350, right_width // 2)))
        if square == SQUARE:
            return
        if self.drag_item is not None:
            self.fit_job = self.root.after(120, self._fit_board_to_window)
            return
        SQUARE = square
        BOARD_SIZE = 8 * square
        self._load_piece_images()
        self.board_canvas.configure(width=BOARD_SIZE, height=BOARD_SIZE)
        self.bar.configure(height=BOARD_SIZE)
        self.top_material.configure(width=BOARD_SIZE + 50)
        self.bottom_material.configure(width=BOARD_SIZE + 50)
        self._render_board()
        self._draw_bar(*self.score_cache.get(self.ply, (None, 0.5)))

    def _set_style(self) -> None:
        self.root.configure(bg="#302e2b")
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background="#262421")
        style.configure("Main.TFrame", background="#302e2b")
        style.configure("TLabel", background="#262421", foreground="#f3f1ed",
                        font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background="#262421", foreground="#bab7b1")
        style.configure("TButton", background="#3d3a36", foreground="#f3f1ed",
                        borderwidth=0, relief="flat", padding=(13, 9),
                        font=("Segoe UI", 10, "bold"))
        style.map("TButton", background=[("active", "#51463c"), ("disabled", "#35322e")],
                  foreground=[("disabled", "#8b8882")])
        style.configure("Nav.TButton", background="#3d3a36", foreground="#f3f1ed",
                        borderwidth=0, padding=(12, 10), font=("Segoe UI Symbol", 11, "bold"))
        style.map("Nav.TButton", background=[("active", "#584a3d")])
        style.configure("Accent.TButton", background="#a66e3d", foreground="white",
                        borderwidth=0, padding=(15, 10), font=("Segoe UI", 10, "bold"))
        style.map("Accent.TButton", background=[("active", "#bd854d"),
                                                 ("disabled", "#524d45")])
        style.configure("TEntry", fieldbackground="#302e2b", foreground="#f3f1ed",
                        insertcolor="#f3f1ed", bordercolor="#504c46", padding=6)
        style.configure("TCombobox", fieldbackground="#302e2b", foreground="#f3f1ed",
                        background="#302e2b", bordercolor="#504c46", padding=5)
        style.configure("TLabelframe", background="#262421", bordercolor="#3c3935",
                        borderwidth=1, relief="solid")
        style.configure("TLabelframe.Label", background="#262421", foreground="#d5a36b",
                        font=("Segoe UI", 11, "bold"))
        style.configure("TSeparator", background="#3c3935")
        style.configure("Heart.TButton", background="#3d3a36", foreground="#e48b93",
                        borderwidth=0, font=("Segoe UI", 16, "bold"), padding=(10, 4))

    def _build_ui(self) -> None:
        heading = ttk.Frame(self.root, padding=(18, 10, 18, 8))
        heading.pack(fill="x")
        if self.header_icon is not None:
            ttk.Label(heading, image=self.header_icon).pack(side="left", padx=(0, 10))
        ttk.Label(heading, text="STOCKFISH REVIEW", font=("Segoe UI", 19, "bold"),
                  foreground="#d5a36b").pack(side="left")
        ttk.Label(heading, text="PHÂN TÍCH CỜ VUA TRÊN MÁY",
                  style="Muted.TLabel", font=("Segoe UI", 9, "bold")).pack(side="right")
        top = ttk.Frame(self.root, padding=(18, 8, 18, 8))
        top.pack(fill="x")
        account = ttk.Frame(top)
        account.pack(side="right")
        ttk.Label(account, text="TÀI KHOẢN", style="Muted.TLabel",
                  font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8))
        ttk.Entry(account, textvariable=self.username_var, width=18).pack(side="left")
        ttk.Button(account, text="Đồng bộ", style="Accent.TButton",
                   command=lambda: self._sync_games(auto_load=True)).pack(side="left", padx=(8, 0))
        ttk.Button(top, text="Ván mới", command=self._new_game,
                   style="Accent.TButton").pack(side="left")
        ttk.Button(top, text="Mở PGN", command=self._open_pgn,
                   style="Accent.TButton").pack(side="left", padx=(8, 0))
        ttk.Button(top, text="Dán PGN", command=self._paste_pgn,
                   style="Accent.TButton").pack(side="left", padx=(8, 0))
        ttk.Button(top, text="Ván đã lưu", command=self._open_saved_games,
                   style="Accent.TButton").pack(side="left", padx=(8, 0))
        ttk.Button(top, text="Thư viện khai cuộc", command=lambda: show_opening_school(
            self.root, GAMES_DIR.parent, Path(__file__).resolve().parent / "pieces"),
            style="Accent.TButton").pack(side="left", padx=(8, 0))
        ttk.Button(top, text="Thống kê cá nhân", command=lambda: show_personal_stats(
            self.root, GAMES_DIR.parent, self.username_var.get().strip(),
            self._open_history_game, self.engine_var.get()),
            style="Accent.TButton").pack(side="left", padx=(8, 0))

        live_row = ttk.Frame(self.root, padding=(18, 8, 18, 9))
        live_row.pack(fill="x")
        ttk.Label(live_row, text="ENGINE", style="Muted.TLabel",
                  font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8))
        ttk.Entry(live_row, textvariable=self.engine_var, width=38).pack(side="left")
        ttk.Button(live_row, text="Chọn tệp", command=self._choose_engine).pack(side="left", padx=(8, 14))
        self.live_button = ttk.Button(live_row, text="Theo dõi bàn cờ trên màn hình…",
                                      command=self._open_live_capture,
                                      style="Accent.TButton")
        self.live_button.pack(side="left")
        self.castling_button = ttk.Button(live_row, text="Quyền nhập thành…",
                                          command=self._edit_live_castling, state="disabled")
        self.castling_button.pack(side="left", padx=(8, 0))
        ttk.Label(live_row, textvariable=self.live_status_var, style="Muted.TLabel",
                  wraplength=440).pack(side="left", padx=(12, 0), fill="x", expand=True)

        main = ttk.Frame(self.root, padding=(14, 12, 14, 14), style="Main.TFrame")
        main.pack(fill="both", expand=True)
        self.main_container = main
        main.bind("<Configure>", self._schedule_main_fit, add="+")
        left = ttk.Frame(main, padding=10)
        left.pack(side="left", fill="y")
        info_width = BOARD_SIZE + 50
        self.top_material = tk.Canvas(left, width=info_width, height=38,
                                      bg="#38352f", highlightthickness=0)
        self.top_material.pack(anchor="w")
        board_row = ttk.Frame(left)
        board_row.pack(anchor="w")
        self.bar = tk.Canvas(board_row, width=40, height=BOARD_SIZE, highlightthickness=0,
                             bg="#38352f")
        self.bar.pack(side="left", anchor="n", padx=(0, 8))
        self.bar.bind("<Enter>", lambda _event: self._set_bar_hover(True))
        self.bar.bind("<Leave>", lambda _event: self._set_bar_hover(False))
        self.board_canvas = tk.Canvas(board_row, width=BOARD_SIZE, height=BOARD_SIZE,
                                      highlightthickness=0)
        self.board_canvas.pack(side="left", anchor="n")
        self.bottom_material = tk.Canvas(left, width=info_width, height=38,
                                         bg="#38352f", highlightthickness=0)
        self.bottom_material.pack(anchor="w")
        self.board_canvas.bind("<ButtonPress-1>", self._left_press)
        self.board_canvas.bind("<B1-Motion>", self._left_motion)
        self.board_canvas.bind("<ButtonRelease-1>", self._left_release)
        self.board_canvas.bind("<ButtonPress-3>", self._right_press)
        self.board_canvas.bind("<B3-Motion>", self._right_motion)
        self.board_canvas.bind("<ButtonRelease-3>", self._right_release)

        right = ttk.Frame(main, padding=(16, 13, 16, 15))
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))
        game_row = ttk.Frame(right, padding=(0, 0, 0, 8))
        game_row.pack(fill="x")
        ttk.Label(game_row, textvariable=self.game_var, font=("Segoe UI", 13, "bold"),
                  foreground="#f1d5ab", wraplength=600).pack(side="left", fill="x", expand=True)
        self.favorite_button = ttk.Button(game_row, text="♡", width=3, style="Heart.TButton",
                                          command=self._toggle_favorite, state="disabled")
        self.favorite_button.pack(side="right")
        self.analysis_panel = ttk.Frame(right)
        self.analysis_panel.pack(fill="both", expand=True)
        self._build_accuracy_row(self.analysis_panel)
        self.coach_tip_var = tk.StringVar(value="Bruno: Hãy chọn một nước, mình sẽ giúp bạn đọc vị trí.")
        self.coach_tip_row = ttk.Frame(self.analysis_panel)
        self.coach_tip_label = ttk.Label(self.coach_tip_row)
        self.coach_tip_label.pack(side="left", padx=(0, 8))
        ttk.Label(self.coach_tip_row, textvariable=self.coach_tip_var, wraplength=410,
                  font=("Segoe UI", 10)).pack(side="left", fill="x", expand=True)
        controls = ttk.Frame(self.analysis_panel)
        controls.pack(fill="x", pady=(7, 10))
        ttk.Button(controls, text="⏮", width=3, style="Nav.TButton",
                   command=lambda: self._go_to(0)).pack(side="left")
        ttk.Button(controls, text="❮", width=3, style="Nav.TButton",
                   command=lambda: self._go_to(self.ply - 1)).pack(side="left", padx=(5, 0))
        self.autoplay_button = ttk.Button(controls, text="▶", width=3, style="Nav.TButton",
                                          command=self._toggle_autoplay)
        self.autoplay_button.pack(side="left", padx=(5, 0))
        ttk.Button(controls, text="❯", width=3, style="Nav.TButton",
                   command=lambda: self._go_to(self.ply + 1)).pack(side="left", padx=(5, 0))
        ttk.Button(controls, text="⏭", width=3, style="Nav.TButton",
                   command=lambda: self._go_to(len(self.moves))).pack(side="left", padx=(5, 0))
        ttk.Button(controls, text="Lật bàn", command=self._flip).pack(side="left", padx=(12, 0))
        self.review_button = ttk.Button(controls, text="Xem lại", command=self._review_manual,
                                        state="disabled", style="Accent.TButton")
        self.review_button.pack(side="left", padx=(8, 0))

        self.opening_frame = ttk.LabelFrame(self.analysis_panel, text="Hướng dẫn nước đi", padding=8)
        self.opening_text = tk.Text(self.opening_frame, height=9, wrap="word",
                                    font=("Segoe UI", 10), state="disabled",
                                    bg="#302e2b", fg="#f3f1ed", borderwidth=0,
                                    highlightthickness=0)
        opening_scrollbar = ttk.Scrollbar(self.opening_frame, orient="vertical",
                                           command=self.opening_text.yview)
        self.opening_text.configure(yscrollcommand=opening_scrollbar.set)
        self.opening_text.pack(side="left", fill="x", expand=True)
        opening_scrollbar.pack(side="right", fill="y")

        self.detail_area = ttk.Frame(self.analysis_panel)
        self.detail_area.pack(fill="both", expand=True)
        self.review_sidebar = ttk.Frame(self.detail_area)
        self.review_sidebar.pack(fill="both", expand=True)
        self.coach_idle = ttk.LabelFrame(self.detail_area, text="Bruno · HLV cờ", padding=18)
        idle_header = ttk.Frame(self.coach_idle)
        idle_header.pack(fill="x", anchor="n")
        self.coach_idle_image = ttk.Label(idle_header)
        self.coach_idle_image.pack(anchor="center", pady=(0, 10))
        self.coach_idle_message = ttk.Label(
            idle_header,
            text="Chọn một nước trong danh sách để Bruno giải thích vị trí và minh họa biến thể trên bàn cờ.",
            wraplength=160, justify="center", font=("Segoe UI", 10))
        self.coach_idle_message.pack(fill="x")
        idle_header.bind("<Configure>", lambda event: self.coach_idle_message.configure(
            wraplength=max(150, event.width - 8)))

        self.move_list = tk.Listbox(self.review_sidebar, height=11, font=("Consolas", 10), exportselection=False,
                                    bg="#302e2b", fg="#f3f1ed", selectbackground="#a66e3d",
                                    selectforeground="#ffffff", borderwidth=0, highlightthickness=0,
                                    activestyle="none", selectborderwidth=0)
        self.move_list.pack(fill="both", expand=True)
        self.move_list.bind("<<ListboxSelect>>", self._select_move)
        self.entry_row = ttk.Frame(self.analysis_panel)
        self.entry_row.pack(fill="x", pady=(8, 0), before=self.detail_area)
        ttk.Label(self.entry_row, text="Nhập nước SAN/UCI:").pack(side="left")
        self.move_entry = ttk.Entry(self.entry_row)
        self.move_entry.pack(side="left", fill="x", expand=True, padx=5)
        self.move_entry.bind("<Return>", self._enter_move)
        self.play_button = ttk.Button(self.entry_row, text="Đi", command=self._enter_move,
                                      style="Accent.TButton")
        self.play_button.pack(side="left")

        self.analysis_separator = ttk.Separator(self.review_sidebar)
        self.analysis_separator.pack(fill="x", pady=(0, 10), before=self.move_list)
        self.grade_section = ttk.Frame(self.review_sidebar)
        self.grade_section.pack(fill="x", before=self.analysis_separator)
        ttk.Label(self.grade_section, text="Đánh giá nước vừa đi", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        grade_row = ttk.Frame(self.grade_section)
        grade_row.pack(anchor="w", pady=(5, 0))
        self.grade_badge = make_badge(grade_row, None, 48)
        self.grade_label = ttk.Label(grade_row, textvariable=self.grade_var, font=("Segoe UI", 16, "bold"))
        self.grade_label.pack(side="left", padx=(6, 0))
        ttk.Label(self.grade_section, textvariable=self.detail_var, wraplength=245).pack(anchor="w")
        ttk.Label(self.grade_section, textvariable=self.bar_orientation_var,
                  style="Muted.TLabel", wraplength=245).pack(anchor="w", pady=(9, 0))
        ttk.Label(self.grade_section, textvariable=self.eval_var,
                  font=("Segoe UI", 15, "bold"), foreground="#d5a36b").pack(anchor="w", pady=(3, 0))

        full_row = ttk.Frame(self.analysis_panel)
        self.full_row = full_row
        full_row.pack(fill="x", pady=(8, 12), before=self.detail_area)
        self.full_button = ttk.Button(full_row, text="Bật Full công suất", command=self._toggle_full,
                                      state="disabled")
        self.stats_button = ttk.Button(full_row, text="Thống kê nâng cao", command=self._open_stats, state="disabled")
        self.stats_button.grid(row=0, column=0, sticky="w")
        self.coach_button = ttk.Button(full_row, text="Hỏi HLV Bruno", command=self._ask_coach, state="disabled")
        timing_row = ttk.Frame(full_row)
        self.timing_row = timing_row
        timing_row.grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Label(timing_row, text="Giây/lượt tìm kiếm:").pack(side="left", padx=(0, 3))
        self.seconds_combo = ttk.Combobox(timing_row, textvariable=self.seconds_var,
                                          values=("1", "2", "3", "5", "10", "15", "30", "60", "120"), width=4, state="readonly")
        self.seconds_combo.pack(side="left")
        self.seconds_combo.bind("<<ComboboxSelected>>", self._analysis_settings_changed)
        speed_row = ttk.Frame(self.analysis_panel)
        self.speed_row = speed_row
        speed_row.pack_forget()
        ttk.Label(speed_row, text="Đánh giá thường:").pack(side="left", padx=(0, 6))
        self.speed_combo = ttk.Combobox(
            speed_row, textvariable=self.speed_var, values=tuple(ANALYSIS_SPEEDS),
            width=22, state="readonly",
        )
        self.speed_combo.pack(side="left")
        self.speed_combo.bind("<<ComboboxSelected>>", self._analysis_speed_changed)
        self.full_frame = ttk.LabelFrame(self.analysis_panel, text="Phân tích sâu", padding=8)
        ttk.Label(self.full_frame, textvariable=self.depth_hint_var,
                  style="Muted.TLabel").pack(anchor="w", pady=(0, 4))
        self.full_text = tk.Text(self.full_frame, height=5, wrap="word", font=("Segoe UI", 10),
                                 state="disabled", bg="#302e2b", fg="#f3f1ed",
                                 borderwidth=0, highlightthickness=0)
        self.full_text.pack(fill="both", expand=True)
        self.status_label = ttk.Label(self.analysis_panel, textvariable=self.status_var,
                                      style="Muted.TLabel", wraplength=600)
        self.status_label.pack(anchor="w", pady=(10, 0))

        self.overview_panel = ttk.Frame(right, padding=(0, 12, 0, 0))
        self.overview_start_button = ttk.Button(self.overview_panel, text="Xem lại từng nước  ▶",
                                                 command=self._start_step_review, style="Accent.TButton")
        self.overview_start_button.pack(side="bottom", fill="x", pady=(8, 0))
        overview_viewport = ttk.Frame(self.overview_panel)
        overview_viewport.pack(fill="both", expand=True)
        self.overview_canvas = tk.Canvas(overview_viewport, highlightthickness=0,
                                         bg="#262421", width=1, height=1)
        overview_scroll = ttk.Scrollbar(overview_viewport, orient="vertical",
                                        command=self.overview_canvas.yview)
        overview_scroll.pack(side="right", fill="y")
        self.overview_canvas.pack(side="left", fill="both", expand=True)
        self.overview_canvas.configure(yscrollcommand=overview_scroll.set)
        overview_body = ttk.Frame(self.overview_canvas)
        overview_window = self.overview_canvas.create_window(0, 0, anchor="nw", window=overview_body)
        overview_body.bind("<Configure>", lambda _event: self.overview_canvas.configure(
            scrollregion=self.overview_canvas.bbox("all")))
        self.overview_canvas.bind("<Configure>", lambda event: self.overview_canvas.itemconfigure(
            overview_window, width=event.width))
        self.root.bind_all("<MouseWheel>", self._scroll_under_pointer, add="+")
        ttk.Label(overview_body, text="TỔNG QUAN · SIÊU SÂU 120 GIÂY", font=("Segoe UI", 16, "bold"),
                  foreground="#d5a36b").pack(anchor="w")
        self._build_accuracy_row(overview_body)
        self.overview_intro = tk.StringVar(value="Đang chuẩn bị bản xem lại…")
        ttk.Label(overview_body, textvariable=self.overview_intro, wraplength=480).pack(anchor="w", pady=(3, 3))
        coach_row = ttk.Frame(overview_body)
        self.coach_overview_label = ttk.Label(coach_row)
        self.coach_overview_label.pack(side="left", padx=(0, 10))
        ttk.Label(coach_row, text="Bruno · HLV cờ của bạn\nMình sẽ cùng bạn xem các thời điểm quan trọng và giải thích từng nước bằng biến thể cụ thể.",
                  wraplength=330, font=("Segoe UI", 10)).pack(side="left", fill="x", expand=True)
        self._set_coach_mood("")
        ttk.Label(overview_body, text="PHÂN LOẠI NƯỚC ĐI", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(2, 2))
        self.overview_grid = ttk.Frame(overview_body)
        self.overview_grid.pack(fill="x")
        self.overview_grid.columnconfigure(0, minsize=210, weight=3)
        self.overview_grid.columnconfigure(1, weight=1)
        self.overview_grid.columnconfigure(2, weight=1)
        self.overview_count_vars: dict[tuple[str, str], tk.StringVar] = {}
        for col, heading in enumerate(("Nhãn", "Trắng", "Đen")):
            ttk.Label(self.overview_grid, text=heading, font=("Segoe UI", 9, "bold"),
                      foreground="#d5a36b").grid(row=0, column=col, sticky="w", padx=(0, 14))
        for row, (code, (name, color)) in enumerate(LABELS.items(), 1):
            grade_cell = ttk.Frame(self.overview_grid)
            grade_cell.grid(row=row, column=0, sticky="w")
            make_badge(grade_cell, code, 27).pack(side="left", padx=(0, 7))
            ttk.Label(grade_cell, text=name, foreground=text_color(code)).pack(side="left")
            for col, side in ((1, "white"), (2, "black")):
                variable = tk.StringVar(value="0")
                self.overview_count_vars[(side, code)] = variable
                ttk.Label(self.overview_grid, textvariable=variable).grid(row=row, column=col, sticky="w")
        ttk.Label(overview_body, text="DIỄN BIẾN LỢI THẾ", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(4, 2))
        self.overview_chart = tk.Canvas(overview_body, height=90, bg="#302d28", highlightthickness=0)
        self.overview_chart.pack(fill="x")

    def _scroll_under_pointer(self, event: tk.Event) -> None:
        """Scroll the list or embedded pane under the pointer in any app window."""
        try:
            widget = self.root.winfo_containing(event.x_root, event.y_root)
        except tk.TclError:
            return
        if isinstance(widget, (tk.Text, tk.Listbox, ttk.Treeview)):
            # Tk's class binding already scrolls these controls. Handling them
            # again at the global binding would scroll twice per wheel notch.
            return
        steps = -int(event.delta / 120)
        if not steps and event.delta:
            steps = -1 if event.delta > 0 else 1
        if not steps:
            return
        while widget is not None:
            if isinstance(widget, (tk.Text, tk.Listbox, tk.Canvas, ttk.Treeview)):
                try:
                    first, last = widget.yview()
                    if last - first < .999:
                        widget.yview_scroll(steps, "units")
                        return "break"
                except tk.TclError:
                    pass
            page = getattr(widget, "wheel_page", None)
            if page is not None:
                page(steps)
                return "break"
            widget = getattr(widget, "master", None)

    def _build_accuracy_row(self, parent: ttk.Frame) -> None:
        row = ttk.Frame(parent, padding=(10, 7))
        row.pack(fill="x", pady=(0, 8))
        ttk.Label(row, text="ĐỘ CHÍNH XÁC", style="Muted.TLabel",
                  font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 18))
        ttk.Label(row, textvariable=self.accuracy_white_var,
                  font=("Segoe UI", 11, "bold"), foreground="#f3f1ed").pack(side="left")
        ttk.Label(row, textvariable=self.accuracy_black_var,
                  font=("Segoe UI", 11, "bold"), foreground="#98b969").pack(side="left", padx=(22, 0))

    def _reset_accuracy(self) -> None:
        self.accuracy_epoch += 1
        self.accuracy_engine.interrupt()
        self.accuracy_scores.clear()
        self.accuracy_failed.clear()
        self._update_accuracy()

    def _remember_accuracy(self, index: int, assessment: dict | None) -> None:
        if (assessment is None or assessment.get("accuracy") is None
                or not 1 <= index <= len(self.moves)):
            return
        before = self.positions[index - 1]
        self.accuracy_scores[(before.fen(), self.moves[index - 1].uci())] = assessment["accuracy"]
        self._update_accuracy()

    def _update_accuracy(self) -> None:
        limit = len(self.moves) if self.review_stage == "overview" else self.ply
        summary = accuracy_summary(self.positions, self.moves, self.accuracy_scores, limit)
        for color, variable, name in (
            (chess.WHITE, self.accuracy_white_var, "Trắng"),
            (chess.BLACK, self.accuracy_black_var, "Đen"),
        ):
            value, analyzed, total = summary[color]
            score = f"{value:.1f}%" if value is not None else "—"
            suffix = f"  ({analyzed}/{total})" if analyzed < total else ""
            variable.set(f"{name} {score}{suffix}")

    def _schedule_accuracy_backfill(self) -> None:
        if (not self.moves or self.review_stage == "overview" or self.accuracy_future is not None
                or (self.overview_future is not None and not self.overview_future.done())):
            return
        try:
            path = resolve_engine(self.engine_var.get())
        except FileNotFoundError:
            return
        for index, move in enumerate(self.moves):
            before = self.positions[index]
            key = (before.fen(), move.uci())
            if key in self.accuracy_scores or key in self.accuracy_failed:
                continue
            if (index + 1 == self.ply and
                    (self.analysis_job is not None or
                     (self.future is not None and not self.future.done()))):
                continue
            self.accuracy_key = key
            self.accuracy_future_epoch = self.accuracy_epoch
            self.accuracy_future = self.accuracy_executor.submit(
                self.accuracy_engine.run, path, before.copy(stack=True), move,
                self.positions[index + 1].copy(stack=True), False, 0.45,
            )
            return

    def _poll_accuracy(self) -> None:
        future = self.accuracy_future
        if future is not None and future.done():
            key = self.accuracy_key
            valid = self.accuracy_future_epoch == self.accuracy_epoch
            self.accuracy_future = None
            self.accuracy_key = None
            try:
                result = future.result()
            except Exception:
                if key is not None and valid:
                    self.accuracy_failed.add(key)
            else:
                assessment = result.get("assessment")
                if valid and key is not None and assessment is not None:
                    self.accuracy_scores.setdefault(key, assessment["accuracy"])
                    self._update_accuracy()
        if self.accuracy_future is None:
            self._schedule_accuracy_backfill()
        self.root.after(150, self._poll_accuracy)

    def _choose_engine(self) -> None:
        path = filedialog.askopenfilename(title="Chọn stockfish.exe", filetypes=[("Ứng dụng", "*.exe"), ("Tất cả", "*.*")])
        if path:
            self.engine_var.set(path)
            self._reset_accuracy()
            self._reset_analysis_cache()
            if self.review_stage == "overview" and self.current_game is not None:
                self._show_overview(self.current_game)
                return
            self._request_analysis()

    def _open_live_capture(self) -> None:
        if self.live_tracker is not None:
            self._stop_live_capture()
            return
        self.user_acted = True
        windows = [(hwnd, title) for hwnd, title in visible_windows()
                   if "Stockfish · Đánh giá nước đi" not in title]
        if not windows:
            messagebox.showerror("Không tìm thấy cửa sổ", "Hãy mở cửa sổ có bàn cờ rồi thử lại.")
            return
        from PIL import Image, ImageChops, ImageDraw, ImageStat, ImageTk

        dialog = tk.Toplevel(self.root)
        dialog.title("Chọn cửa sổ và vùng bàn cờ")
        dialog.geometry("1000x740")
        dialog.transient(self.root)
        dialog.grab_set()
        ttk.Label(dialog, text="Chọn cửa sổ, bấm lên bàn hoặc khoanh rộng quanh bàn; đặt lượt đi hiện tại.",
                  font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=12, pady=(10, 5))
        titles = [f"{title[:95]}  [{hwnd}]" for hwnd, title in windows]
        selection = ttk.Combobox(dialog, values=titles, state="readonly")
        selection.pack(fill="x", padx=12)
        preferred = next((index for index, (_, title) in enumerate(windows)
                          if "chess.com" in title.casefold()), 0)
        selection.current(preferred)
        status = tk.StringVar(value="Bấm Chụp cửa sổ, rồi kéo chuột quanh bàn cờ trong ảnh.")
        ttk.Label(dialog, textvariable=status).pack(anchor="w", padx=12, pady=5)
        preview = tk.Canvas(dialog, bg="#302d29", highlightthickness=0,
                            cursor="crosshair")
        preview.pack(fill="both", expand=True, padx=12, pady=5)
        state: dict = {"image": None, "photo": None, "scale": 1.0,
                       "start": None, "box": None, "rectangle": None,
                       "stream": None, "hwnd": None, "begin_frame": None,
                       "begin_retries": 0, "starting": False,
                       "recognized_photo": None, "recognized_fen": None}

        def cancel() -> None:
            if state["stream"] is not None:
                state["stream"].close()
                state["stream"] = None
            dialog.grab_release()
            dialog.destroy()

        dialog.protocol("WM_DELETE_WINDOW", cancel)
        dialog.bind("<Escape>", lambda _event: cancel())

        def take_preview() -> None:
            try:
                hwnd = windows[selection.current()][0]
                if state["stream"] is not None and state["hwnd"] != hwnd:
                    state["stream"].close()
                    state["stream"] = None
                if state["stream"] is None:
                    state["stream"] = WindowCaptureStream(hwnd)
                    state["hwnd"] = hwnd
                source = state["stream"].latest(timeout=4)
                max_width = max(300, preview.winfo_width() - 4)
                max_height = max(250, preview.winfo_height() - 4)
                factor = min(max_width / source.width, max_height / source.height, 1.0)
                display = reduce_glare(source.resize((round(source.width * factor),
                                                      round(source.height * factor))))
                photo = ImageTk.PhotoImage(display)
                state.update({"image": source, "photo": photo, "scale": factor,
                              "start": None, "box": None, "rectangle": None,
                              "begin_frame": None, "recognized_photo": None,
                              "recognized_fen": None})
                preview.delete("all")
                preview.create_image(0, 0, image=photo, anchor="nw")
                status.set("Bấm một lần lên bàn, khoanh rộng quanh bàn, hoặc bấm Tự tìm bàn.")
            except Exception as exc:
                status.set(f"Không chụp được cửa sổ này: {exc}")

        def press(event: tk.Event) -> None:
            if state["image"] is None:
                return
            state["start"] = (event.x, event.y)
            if state["rectangle"] is not None:
                preview.delete(state["rectangle"])
            state["rectangle"] = preview.create_rectangle(
                event.x, event.y, event.x, event.y, outline="#f8b831", width=3)

        def drag(event: tk.Event) -> None:
            if state["start"] is not None:
                x, y = state["start"]
                preview.coords(state["rectangle"], x, y, event.x, event.y)

        def release(event: tk.Event) -> None:
            if state["start"] is None:
                return
            state["box"] = capture_selection(
                state["start"], (event.x, event.y), state["scale"], state["image"].size)
            state["begin_frame"] = None
            preview_position()

        preview.bind("<ButtonPress-1>", press)
        preview.bind("<B1-Motion>", drag)
        preview.bind("<ButtonRelease-1>", release)
        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", padx=12, pady=(2, 10))
        ttk.Button(buttons, text="Chụp cửa sổ", command=take_preview).pack(side="left")
        flipped = tk.BooleanVar(value=self.flipped)
        ttk.Checkbutton(buttons, text="Đen ở dưới", variable=flipped).pack(side="left", padx=12)
        ttk.Label(buttons, text="Lượt hiện tại:").pack(side="left", padx=(12, 4))
        turn_selection = ttk.Combobox(buttons, values=("Tự động", "Trắng", "Đen"),
                                      width=9, state="readonly")
        turn_selection.current(0)
        turn_selection.pack(side="left")

        def read_position(source: Image.Image, box: tuple[int, int, int, int],
                          *, need_turn: bool, selected_turn=None, orientation=None) -> tuple[tuple[int, int, int, int], chess.Board, Image.Image]:
            if selected_turn is None:
                selected_turn = turn_selection.current()
            if orientation is None:
                orientation = flipped.get()
            if selected_turn:
                return locate_board(source, box, orientation, selected_turn == 1)
            try:
                aligned, board, cropped = locate_board(source, box, orientation, chess.WHITE)
            except ValueError:
                aligned, board, cropped = locate_board(source, box, orientation, chess.BLACK)
            inferred = infer_turn(cropped, board, orientation)
            if inferred is None:
                if need_turn:
                    raise ValueError("Không xác định được lượt đi từ ảnh. "
                                     "Hãy chọn Trắng hoặc Đen ở mục Lượt hiện tại.")
            else:
                board.turn = inferred
                if not board.is_valid():
                    raise ValueError("Lượt đi suy ra không hợp lệ; hãy chọn thủ công.")
            return aligned, board, cropped

        def draw_recognized(board: chess.Board, aligned: tuple[int, int, int, int]) -> None:
            size = 32
            miniature = Image.new("RGB", (size * 8, size * 8))
            draw = ImageDraw.Draw(miniature)
            for row in range(8):
                for col in range(8):
                    file_ = 7 - col if flipped.get() else col
                    rank_ = row if flipped.get() else 7 - row
                    square = chess.square(file_, rank_)
                    color = "#f0d9b5" if (file_ + rank_) % 2 else "#b58863"
                    x, y = col * size, row * size
                    draw.rectangle((x, y, x + size - 1, y + size - 1), fill=color)
                    piece = board.piece_at(square)
                    if piece is not None:
                        name = f"{'w' if piece.color else 'b'}{piece.symbol().upper()}.png"
                        with Image.open(APP_HOME / "pieces" / name) as source_piece:
                            sprite = source_piece.convert("RGBA").resize((size, size))
                        miniature.paste(sprite, (x, y), sprite)
            photo = ImageTk.PhotoImage(miniature)
            state["recognized_photo"] = photo
            preview.delete("recognized_preview")
            factor = state["scale"]
            x0, y0, x1, _ = (value * factor for value in aligned)
            available_width = preview.winfo_width()
            if x1 + 280 <= available_width:
                panel_x = round(x1 + 10)
            elif x0 >= 280:
                panel_x = round(x0 - 274)
            else:
                panel_x = max(4, available_width - 276)
            panel_y = max(4, min(round(y0), preview.winfo_height() - 292))
            preview.create_rectangle(panel_x, panel_y, panel_x + 272, panel_y + 288,
                                     fill="#211f1c", outline="#81b64c", width=2,
                                     tags="recognized_preview")
            preview.create_text(panel_x + 8, panel_y + 13, anchor="w",
                                text=f"Vị trí đã nhận · {len(board.piece_map())} quân",
                                fill="#f5f2eb", font=("Segoe UI", 10, "bold"),
                                tags="recognized_preview")
            preview.create_image(panel_x + 8, panel_y + 26, image=photo, anchor="nw",
                                 tags="recognized_preview")

        def preview_position() -> None:
            if state["image"] is None or state["box"] is None:
                return
            revision = state.get("recognition_revision", 0) + 1
            state["recognition_revision"] = revision
            status.set("Đang tự tìm khung bàn và nhận quân…")
            begin_button.configure(state="disabled")
            original = state["image"]
            requested_box = state["box"]
            stream = state["stream"]
            selected_turn = turn_selection.current()
            orientation = flipped.get()

            def recognize_current_frame():
                source = original
                for attempt in range(3):
                    try:
                        aligned, board, cropped = read_position(
                            source, requested_box, need_turn=False,
                            selected_turn=selected_turn, orientation=orientation)
                        return aligned, board, cropped, source
                    except ValueError:
                        if attempt == 2 or stream is None or stream.closed:
                            raise
                        # A capture can land during the movement animation.
                        # Read a new frame instead of retrying the same image.
                        time.sleep(0.16)
                        source = stream.latest(timeout=1)

            task = self.live_executor.submit(recognize_current_frame)

            def poll():
                if not dialog.winfo_exists() or revision != state.get("recognition_revision"):
                    return
                if not task.done():
                    dialog.after(30, poll)
                    return
                begin_button.configure(state="normal")
                try:
                    aligned, board, _, source = task.result()
                except Exception as exc:
                    state["recognized_fen"] = None
                    preview.delete("recognized_preview")
                    status.set(f"Chưa đọc rõ bàn cờ: {exc}")
                    return
                if source is not original:
                    factor = state["scale"]
                    display = reduce_glare(source.resize((round(source.width * factor),
                                                          round(source.height * factor))))
                    state["image"] = source
                    state["photo"] = ImageTk.PhotoImage(display)
                    preview.delete("all")
                    preview.create_image(0, 0, image=state["photo"], anchor="nw")
                    state["rectangle"] = None
                state["box"] = aligned
                state["recognized_fen"] = board.board_fen()
                factor = state["scale"]
                if state["rectangle"] is None:
                    state["rectangle"] = preview.create_rectangle(0, 0, 1, 1,
                        outline="#f8b831", width=3)
                preview.coords(state["rectangle"], *(value * factor for value in aligned))
                draw_recognized(board, aligned)
                status.set("Đã tự tìm bàn cờ. Kiểm tra vị trí rồi bấm Bắt đầu theo dõi.")
            dialog.after(30, poll)

        def auto_find():
            if state["image"] is None:
                take_preview()
            if state["image"] is not None:
                state["box"] = (0, 0, state["image"].width, state["image"].height)
                preview_position()

        ttk.Button(buttons, text="Tự tìm bàn", command=auto_find).pack(side="left", padx=6)

        flipped.trace_add("write", lambda *_args: preview_position())
        turn_selection.bind("<<ComboboxSelected>>", lambda _event: preview_position())

        def begin() -> None:
            if not dialog.winfo_exists():
                return
            box = state["box"]
            if box is None:
                status.set("Hãy chụp và chọn vùng bàn cờ trước.")
                return
            if not state["starting"]:
                state["starting"] = True
                state["begin_retries"] = 0
                begin_button.configure(state="disabled")
            hwnd, title = windows[selection.current()]
            try:
                stream = state["stream"]
                if stream is None or stream.closed or state["hwnd"] != hwnd:
                    raise ValueError("Hãy chụp lại cửa sổ đã chọn.")
                source = stream.latest(timeout=4)
                if state["begin_frame"] is None:
                    state["begin_frame"] = source
                    status.set("Đang đợi ảnh bàn cờ ổn định…")
                    dialog.after(180, begin)
                    return
                before = board_crop(state["begin_frame"], box)
                after = board_crop(source, box)
                change = max(ImageStat.Stat(ImageChops.difference(before, after)).mean)
                if change > 1.5:
                    state["begin_frame"] = source
                    state["begin_retries"] += 1
                    if state["begin_retries"] < 12:
                        dialog.after(180, begin)
                        return
                    raise ValueError("Bàn cờ đang thay đổi liên tục. Hãy đợi nước đi hoàn tất rồi thử lại.")
                box, starting_board, first_frame = read_position(source, box, need_turn=True)
            except (OSError, ValueError, TimeoutError) as exc:
                state["starting"] = False
                state["begin_frame"] = None
                begin_button.configure(state="normal")
                status.set(f"Không đọc được bàn cờ: {exc}")
                return
            if (state["recognized_fen"] is not None
                    and starting_board.board_fen() != state["recognized_fen"]):
                factor = state["scale"]
                display = reduce_glare(source.resize((round(source.width * factor),
                                                      round(source.height * factor))))
                photo = ImageTk.PhotoImage(display)
                state.update({"image": source, "photo": photo,
                              "begin_frame": None, "starting": False,
                              "recognized_fen": starting_board.board_fen()})
                preview.delete("all")
                preview.create_image(0, 0, image=photo, anchor="nw")
                state["rectangle"] = preview.create_rectangle(
                    *(value * factor for value in box), outline="#f8b831", width=3)
                draw_recognized(starting_board, box)
                begin_button.configure(state="normal")
                status.set("Bàn cờ đã đổi từ lúc xem trước. Kiểm tra vị trí mới rồi bấm lại.")
                return
            stream.drain(128)
            state["stream"] = None
            dialog.grab_release()
            dialog.destroy()
            self._begin_live_capture(hwnd, title, box, flipped.get(), first_frame,
                                     stream, starting_board, selected_box=state["box"])

        begin_button = ttk.Button(buttons, text="Bắt đầu theo dõi", command=begin,
                                  style="Accent.TButton")
        begin_button.pack(side="right")

    def _begin_live_capture(self, hwnd: int, title: str,
                            box: tuple[int, int, int, int], flipped: bool,
                            first_frame, stream: WindowCaptureStream,
                            starting_board: chess.Board,
                            selected_box: tuple[int, int, int, int] | None = None) -> None:
        self._new_game()
        if starting_board.board_fen() != chess.STARTING_BOARD_FEN:
            # Placement alone cannot establish historical castling rights.
            starting_board.castling_rights = 0
            starting_board.ep_square = None
        self.flipped = flipped
        self.live_moves = self.moves
        self.live_positions = [starting_board]
        self.positions = self.live_positions
        self.live_branch_active = False
        self.live_flipped = flipped
        self.live_turn_uncertain = False
        self.live_tracker = LiveBoardTracker(starting_board.copy(stack=True), flipped)
        self.live_tracker.observe(first_frame)
        stream.set_board_region(box)
        self.live_stream = stream
        self.live_window = hwnd
        self.live_region = box
        self.live_selection_region = selected_box or box
        self.live_recovery_after = 0.0
        self.live_window_title = title
        self.live_game_path = GAMES_DIR / local_filename("van-theo-doi", ".pgn")
        self.manual_save_path = self.live_game_path
        self.move_entry.configure(state="normal")
        self.play_button.configure(state="normal")
        self.live_button.configure(text="Dừng theo dõi")
        self.castling_button.configure(state="normal")
        self.game_var.set("Đang theo dõi · " + title[:65])
        self.live_status_var.set(
            "Đang nhận nước đi trực tiếp · có thể thử nước và quay lại"
            if starting_board.board_fen() == chess.STARTING_BOARD_FEN else
            "Đang nhận nước đi · nếu biết vua/xe chưa di chuyển, bấm Quyền nhập thành…"
        )
        self._refresh()
        self.live_job = self.root.after(60, self._capture_live_tick)

    def _capture_live_tick(self) -> None:
        """Keep image recognition off the Tk event loop."""
        self.live_job = None
        tracker = self.live_tracker
        if (tracker is None or self.live_stream is None
                or self.live_window is None or self.live_region is None):
            return
        task = self.live_processing
        if task is not None:
            if not task.done():
                self.live_job = self.root.after(30, self._capture_live_tick)
                return
            kind = self.live_processing_kind
            source = self.live_processing_source
            task_tracker = self.live_processing_tracker
            self.live_processing = None
            self.live_processing_kind = ""
            self.live_processing_source = None
            self.live_processing_tracker = None
            if task_tracker is tracker:
                try:
                    result = task.result()
                    if kind == "recovery":
                        self._recover_live_position(source, result)
                    else:
                        for move in result:
                            self._apply_live_move(move)
                            if self.live_tracker is None:
                                return
                except (ValueError, TimeoutError) as exc:
                    self.live_status_var.set(
                        f"Ảnh bàn cờ tạm thời chưa đọc được: {exc}. Đang thử tiếp…")
                except OSError as exc:
                    self.live_status_var.set(f"Chụp ảnh gián đoạn: {exc}. Đang thử lại…")
                except Exception as exc:
                    self.live_status_var.set(f"Không xử lý được ảnh: {exc}. Đang thử tiếp…")
            if self.live_tracker is not None:
                self.live_job = self.root.after(20, self._capture_live_tick)
            return
        try:
            if self.live_stream.closed:
                raise OSError("Cửa sổ nguồn đã đóng.")
            now = time.monotonic()
            if (getattr(self, "live_turn_uncertain", False)
                    and now < getattr(self, "live_recovery_after", 0.0)):
                self.live_job = self.root.after(120, self._capture_live_tick)
                return
            buffered = isinstance(self.live_stream, WindowCaptureStream)
            if buffered:
                frames = self.live_stream.drain_boards(48)
                source = self.live_stream.latest()
            else:
                frames = self.live_stream.drain(128)
                source = frames[-1] if frames else self.live_stream.latest()
            recovering = self.live_turn_uncertain or ((not buffered or not frames) and (
                tracker.unmatched_frames >= LIVE_RECOVERY_STABLE_FRAMES
                and now >= self.live_recovery_after))
            if recovering:
                self.live_recovery_after = now + (0.7 if self.live_turn_uncertain else 2.0)
                selection = self.live_selection_region or self.live_region
                if self.live_positions is None:
                    return
                self.live_processing = self.live_executor.submit(
                    _read_live_recovery, source, selection, self.live_region,
                    tracker.flipped, tracker.board.turn,
                    self.live_positions[-1].copy(stack=False),
                    self.live_turn_uncertain,
                )
                self.live_processing_kind = "recovery"
            else:
                if buffered:
                    boards = frames or [board_crop(source, self.live_region)]
                    self.live_processing = self.live_executor.submit(
                        _observe_board_frames, tracker, boards)
                else:
                    self.live_processing = self.live_executor.submit(
                        _observe_live_frames, tracker, frames or [source], self.live_region)
                self.live_processing_kind = "observe"
            self.live_processing_source = source
            self.live_processing_tracker = tracker
        except (ValueError, TimeoutError) as exc:
            self.live_status_var.set(f"Ảnh bàn cờ tạm thời chưa đọc được: {exc}. Đang thử tiếp…")
            self.live_job = self.root.after(180, self._capture_live_tick)
            return
        except OSError as exc:
            if self.live_stream is not None and self.live_stream.closed:
                self._stop_live_capture()
                self.live_status_var.set(f"Nguồn chụp đã đóng: {exc}")
            else:
                self.live_status_var.set(f"Chụp ảnh gián đoạn: {exc}. Đang thử lại…")
                self.live_job = self.root.after(180, self._capture_live_tick)
            return
        self.live_job = self.root.after(30, self._capture_live_tick)

    def _recover_live_position(self, source, prepared: tuple | None = None) -> None:
        """Rebase on a verified current board instead of ending live capture."""
        tracker = self.live_tracker
        selection = self.live_selection_region or self.live_region
        if tracker is None or selection is None or self.live_positions is None:
            return
        live_positions = self.live_positions
        previous_region = self.live_region
        if prepared is None:
            found, recovered = _read_live_recovery(
                source, selection, self.live_region, tracker.flipped,
                tracker.board.turn, live_positions[-1].copy(stack=False),
                self.live_turn_uncertain,
            )
        else:
            found, recovered = prepared
        if found is None:
            self.live_status_var.set("Ảnh chưa đủ rõ hoặc chưa xác định được lượt đi; "
                                     "vẫn đang theo dõi và sẽ thử lại khi bàn cờ ổn định.")
            return
        aligned, board, frame, source_flipped, turn_known = found
        if (board.board_fen() == live_positions[-1].board_fen()
                and (board.turn == live_positions[-1].turn or self.live_turn_uncertain)):
            was_uncertain = self.live_turn_uncertain
            if was_uncertain and turn_known:
                live_positions[-1].turn = board.turn
                if not self.live_branch_active:
                    self.current_game = chess.pgn.Game.from_board(live_positions[-1])
                    self._reset_analysis_cache(reset_bar=True)
            self.live_region = aligned
            self.live_flipped = source_flipped
            self.live_turn_uncertain = not turn_known
            self.live_tracker = LiveBoardTracker(live_positions[-1].copy(stack=True),
                                                 source_flipped)
            self.live_tracker.observe(frame)
            if (isinstance(self.live_stream, WindowCaptureStream)
                    and aligned != previous_region):
                self.live_stream.set_board_region(aligned)
            if not self.live_branch_active:
                if self.flipped != source_flipped:
                    self.flipped = source_flipped
                    self.bar_display_share = 1 - self.bar_display_share
                    self.bar_target_share = 1 - self.bar_target_share
                    self._refresh()
                elif was_uncertain and turn_known:
                    self._refresh()
            self.live_status_var.set(
                "Đã cập nhật vị trí quân; đang chờ xác định lượt đi từ ảnh."
                if self.live_turn_uncertain else
                "Đã đọc lại bàn cờ; vị trí quân khớp PGN, tiếp tục theo dõi."
            )
            return
        # The worker reconciled one or two missing plies when possible.
        if recovered:
            for move in recovered:
                self._apply_live_move(move)
                if self.live_tracker is None:
                    return
            self.live_region = aligned
            self.live_tracker = LiveBoardTracker(self.live_positions[-1].copy(stack=True),
                                                 source_flipped)
            self.live_tracker.observe(frame)
            if (isinstance(self.live_stream, WindowCaptureStream)
                    and aligned != previous_region):
                self.live_stream.set_board_region(aligned)
            self.live_status_var.set(f"Đã khôi phục {len(recovered)} nước từ ảnh "
                                     "và tiếp tục theo dõi trong cùng PGN.")
            return
        # The screenshot is reliable, but the missing plies are unknown. Keep
        # the saved PGN intact and start a new segment from the visible FEN.
        board.castling_rights = 0
        board.ep_square = None
        if self.live_branch_active:
            self.accuracy_live_reset_pending = True
        else:
            self._reset_accuracy()
        previous_saved = bool(self.live_game_path and self.live_game_path.is_file())
        new_path = GAMES_DIR / local_filename("van-theo-doi-tiep", ".pgn")
        game = chess.pgn.Game.from_board(board)
        name = self.username_var.get().strip() or "Bạn"
        game.headers["White"] = "Đối thủ" if source_flipped else name
        game.headers["Black"] = name if source_flipped else "Đối thủ"
        game.headers["Event"] = "Theo dõi tiếp từ vị trí đã chụp"
        if not self.live_branch_active:
            self._reset_analysis_cache(reset_bar=True)
            self._clear_annotations()
        self.live_region = aligned
        self.live_game_path = new_path
        self.live_flipped = source_flipped
        self.live_turn_uncertain = not turn_known
        self.live_moves = []
        self.live_positions = [board]
        if not self.live_branch_active:
            self.flipped = source_flipped
            self.manual_save_path = new_path
            self.current_game_path = new_path
            self.current_game = game
            self.moves = self.live_moves
            self.positions = self.live_positions
            self.ply = 0
        self.live_tracker = LiveBoardTracker(board.copy(stack=True), source_flipped)
        self.live_tracker.observe(frame)
        if (isinstance(self.live_stream, WindowCaptureStream)
                and aligned != previous_region):
            self.live_stream.set_board_region(aligned)
        if not self.live_branch_active:
            self._update_favorite_button()
            self._fill_moves()
            self._refresh()
        if self.live_turn_uncertain:
            self.live_status_var.set("Đã tái tạo vị trí quân từ ảnh; "
                                     "đang chờ xác định lượt đi trước khi lưu nước mới.")
        else:
            prefix = "Đã giữ PGN trước" if previous_saved else "Đã bắt đầu PGN mới"
            self.live_status_var.set(f"{prefix} và tiếp tục từ vị trí hiện tại; "
                                     "lịch sử bị đứt; xác nhận lại tại Quyền nhập thành… nếu còn quyền.")

    def _set_live_castling_rights(self, rights: int) -> bool:
        """Apply confirmed rights to this captured segment and replay its moves."""
        if self.live_tracker is None or self.live_positions is None or self.live_moves is None:
            return False
        root = self.live_positions[0].copy(stack=False)
        allowed = root.copy(stack=False)
        allowed.castling_rights = chess.BB_CORNERS
        if rights & ~allowed.clean_castling_rights():
            return False
        root.castling_rights = rights
        board = root.copy(stack=True)
        positions = [board.copy(stack=True)]
        for move in self.live_moves:
            if move not in board.legal_moves:
                return False
            board.push(move)
            positions.append(board.copy(stack=True))
        self.live_positions[:] = positions
        previous = self.live_tracker
        tracker = LiveBoardTracker(board.copy(stack=True), self.live_flipped)
        tracker.reference = previous.reference
        tracker.reference_annotations = previous.reference_annotations.copy()
        self.live_tracker = tracker
        game = chess.pgn.Game.from_board(board)
        name = self.username_var.get().strip() or "Bạn"
        game.headers["White"] = "Đối thủ" if self.live_flipped else name
        game.headers["Black"] = name if self.live_flipped else "Đối thủ"
        game.headers["Event"] = "Theo dõi bàn cờ trên màn hình"
        if not self.live_branch_active:
            self.positions = self.live_positions
            self.current_game = game
            self._reset_analysis_cache(reset_bar=True)
            self._refresh()
        if self.live_game_path is not None and self.live_moves:
            try:
                temporary = self.live_game_path.with_suffix(".part")
                temporary.write_text(str(game) + "\n", encoding="utf-8")
                temporary.replace(self.live_game_path)
            except OSError as exc:
                self.live_status_var.set(f"Đã sửa quyền nhập thành nhưng chưa lưu được PGN: {exc}")
                return True
        self.live_status_var.set("Đã cập nhật quyền nhập thành theo xác nhận của bạn.")
        return True

    def _edit_live_castling(self) -> None:
        if self.live_tracker is None or self.live_positions is None:
            return
        root = self.live_positions[0]
        available = root.copy(stack=False)
        available.castling_rights = chess.BB_CORNERS
        possible = available.clean_castling_rights()
        if not possible:
            messagebox.showinfo("Quyền nhập thành",
                                "Vua hoặc xe không ở ô ban đầu nên vị trí này không thể nhập thành.")
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Xác nhận quyền nhập thành")
        dialog.transient(self.root)
        dialog.grab_set()
        ttk.Label(dialog, text="Chỉ chọn quyền còn thật sự: vua và xe tương ứng chưa từng di chuyển.",
                  wraplength=420).pack(anchor="w", padx=16, pady=(16, 10))
        choices = (
            ("Trắng O-O", chess.BB_H1), ("Trắng O-O-O", chess.BB_A1),
            ("Đen O-O", chess.BB_H8), ("Đen O-O-O", chess.BB_A8),
        )
        flags = []
        for label, bit in choices:
            if possible & bit:
                value = tk.BooleanVar(value=bool(root.castling_rights & bit))
                ttk.Checkbutton(dialog, text=label, variable=value).pack(anchor="w", padx=18)
                flags.append((bit, value))

        def apply() -> None:
            rights = sum(bit for bit, value in flags if value.get())
            if not self._set_live_castling_rights(rights):
                messagebox.showerror("Quyền nhập thành",
                                     "Quyền đã chọn không khớp lịch sử nước đi đang theo dõi.",
                                     parent=dialog)
                return
            dialog.grab_release()
            dialog.destroy()

        ttk.Button(dialog, text="Áp dụng", command=apply).pack(padx=16, pady=14)

    def _apply_live_move(self, move: chess.Move) -> None:
        if self.live_positions is None or self.live_moves is None:
            return
        if self.live_turn_uncertain:
            return
        current = self.live_positions[-1]
        if move not in current.legal_moves:
            self.live_tracker.unmatched_frames = LIVE_RECOVERY_STABLE_FRAMES
            self.live_status_var.set("Vị trí trên màn hình khác PGN; đang đọc lại bàn cờ…")
            return
        following = current.copy(stack=True)
        following.push(move)
        was_at_live_end = not self.live_branch_active and self.ply == len(self.live_moves)
        self.live_moves.append(move)
        self.live_positions.append(following)
        if was_at_live_end:
            self.ply = len(self.live_moves)
        if was_at_live_end:
            self._clear_annotations()
        game = chess.pgn.Game.from_board(following)
        name = self.username_var.get().strip() or "Bạn"
        game.headers["White"] = "Đối thủ" if self.live_tracker.flipped else name
        game.headers["Black"] = name if self.live_tracker.flipped else "Đối thủ"
        game.headers["Event"] = "Theo dõi bàn cờ trên màn hình"
        if not self.live_branch_active:
            self.current_game = game
        save_error = None
        try:
            GAMES_DIR.mkdir(parents=True, exist_ok=True)
            temporary = self.live_game_path.with_suffix(".part")
            temporary.write_text(str(game) + "\n", encoding="utf-8")
            temporary.replace(self.live_game_path)
            if not self.live_branch_active:
                self.current_game_path = self.live_game_path
                self._update_favorite_button()
        except OSError as exc:
            save_error = exc
        if not self.live_branch_active:
            if self.move_list.size() == len(self.moves) - 1:
                self._update_move_row(len(self.moves) - 1)
            else:
                self._fill_moves()
            if was_at_live_end:
                self._refresh()
            elif self.ply:
                self.move_list.selection_set(self.ply - 1)
        self.live_status_var.set(
            f"Đang nhận nước đi trực tiếp · {len(self.live_moves)} nước · "
            f"vừa ghi {current.san(move)}"
            + (f" · Không lưu được PGN: {save_error}" if save_error else "")
        )
        self._update_accuracy()
        self._schedule_accuracy_backfill()

    def _stop_live_capture(self) -> None:
        if self.live_job is not None:
            self.root.after_cancel(self.live_job)
            self.live_job = None
        if self.live_processing is not None:
            self.live_processing.cancel()
            self.live_processing = None
        self.live_processing_kind = ""
        self.live_processing_source = None
        self.live_processing_tracker = None
        if self.live_tracker is None:
            return
        count = len(self.live_moves or [])
        self.live_tracker = None
        if self.live_stream is not None:
            self.live_stream.close()
            self.live_stream = None
        self.live_window = None
        self.live_region = None
        self.live_selection_region = None
        self.live_recovery_after = 0.0
        self.live_button.configure(text="Theo dõi bàn cờ trên màn hình…")
        self.castling_button.configure(state="disabled")
        self.move_entry.configure(state="normal")
        self.play_button.configure(state="normal")
        saved = bool(self.live_game_path and self.live_game_path.is_file())
        self.live_status_var.set(
            f"Đã dừng theo dõi · {count} nước; PGN lưu tại D:\\Chess\\data\\games."
            if saved else f"Đã dừng theo dõi · {count} nước; chưa có PGN của đoạn này."
        )
        self._refresh_opening_guide()

    def _analysis_settings_changed(self, _event: tk.Event) -> None:
        self.depth_hint_var.set(
            "Siêu sâu · 120 giây/lượt tìm kiếm" if self.seconds_var.get() == str(int(REVIEW_DEEP_SECONDS))
            else f"{self.seconds_var.get()} giây/vị trí"
        )
        self.analysis_cache = {
            key: value for key, value in self.analysis_cache.items() if not key[1]
        }
        if self.review_stage != "overview" and self.full:
            self._request_analysis()

    def _analysis_speed_changed(self, _event: tk.Event) -> None:
        self.analysis_cache = {
            key: value for key, value in self.analysis_cache.items() if key[1]
        }
        if self.review_stage != "overview" and not self.full:
            self._request_analysis()

    def _sync_games_on_start(self) -> None:
        try:
            removed = prune_old_games(GAMES_DIR)
        except (OSError, ValueError) as exc:
            self.status_var.set(f"Không dọn được ván cũ: {exc}")
            removed = 0
        if removed:
            self.status_var.set(f"Đã dọn {removed} PGN quá 30 ngày không yêu thích.")
        self._sync_games(auto_load=True)

    def _cleanup_tick(self) -> None:
        try:
            removed = prune_old_games(GAMES_DIR)
            if removed:
                self.status_var.set(f"Đã dọn {removed} PGN quá 30 ngày không yêu thích.")
                self._update_favorite_button()
        except (OSError, ValueError) as exc:
            self.status_var.set(f"Không dọn được ván cũ: {exc}")
        self.root.after(24 * 60 * 60 * 1000, self._cleanup_tick)

    def _sync_games(self, auto_load: bool = False) -> None:
        if self.sync_future is not None and not self.sync_future.done():
            self.status_var.set("Đang đồng bộ ván đã kết thúc…")
            return
        username = self.username_var.get().strip()
        try:
            save_last_username(GAMES_DIR, username)
        except ValueError as exc:
            self.status_var.set(str(exc))
            return
        except OSError as exc:
            save_warning = f" · Không lưu được tên trên ổ D: {exc}"
        else:
            save_warning = ""
        self.status_var.set(f"Đang lấy tối đa 10 ván đã kết thúc gần nhất của {username}…"
                            + save_warning)
        self.sync_future = self.sync_executor.submit(sync_recent_games, username, GAMES_DIR)
        self.sync_future.add_done_callback(
            lambda future: self.sync_events.put((future, auto_load, username, save_warning))
        )

    def _poll_sync(self) -> None:
        try:
            while True:
                future, auto_load, username, save_warning = self.sync_events.get_nowait()
                try:
                    result = future.result()
                except InterruptedError:
                    continue
                except Exception as exc:
                    self.status_var.set(f"Đồng bộ không thành công: {exc}" + save_warning)
                    result = None
                if result is not None:
                    self.status_var.set(
                        f"Đã đồng bộ {result['total']} ván gần nhất của {username} (tối đa 10); "
                        f"thêm {result['created']} ván vào D:\\Chess\\data\\games."
                        + save_warning
                    )
                if auto_load and not self.user_acted and self.current_game_path is None:
                    latest = result["latest"] if result else None
                    if latest is None:
                        stored = sorted(GAMES_DIR.glob(f"chesscom-*-{username.casefold()}-*.pgn"))
                        latest = stored[-1] if stored else None
                    if latest is not None and latest.is_file():
                        try:
                            games = self._parse_pgn(latest.read_text(encoding="utf-8-sig"))
                            self._load_pgn_games(games, latest)
                        except (OSError, ValueError) as exc:
                            self.status_var.set(f"Không mở được PGN đã đồng bộ: {exc}")
        except queue.Empty:
            pass
        self.root.after(100, self._poll_sync)

    def _open_saved_games(self) -> None:
        self.user_acted = True
        favorites = load_favorites(GAMES_DIR)
        all_paths = sorted(GAMES_DIR.glob("*.pgn"), key=lambda path: path.stat().st_mtime,
                           reverse=True)
        paths = ([path for path in all_paths if path.name in favorites]
                 + [path for path in all_paths if path.name not in favorites][:100])
        popup = tk.Toplevel(self.root)
        popup.title("Các ván đã lưu trên ổ D")
        popup.configure(bg="#302e2b")
        popup.geometry("640x490")
        ttk.Label(popup, text=f"{len(paths)} ván gần nhất trong D:\\Chess\\data\\games",
                  padding=10).pack(anchor="w")
        listing = tk.Listbox(popup, bg="#302e2b", fg="#f3f1ed",
                             selectbackground="#a66e3d", font=("Segoe UI", 10))
        listing.pack(fill="both", expand=True, padx=10, pady=5)
        for path in paths:
            try:
                with path.open("r", encoding="utf-8-sig") as source:
                    game = chess.pgn.read_game(source)
                title = (f"{game.headers.get('White', '?')} – {game.headers.get('Black', '?')}"
                         if game else path.name)
            except (OSError, UnicodeError):
                title = path.name
            favorite = "♥ " if path.name in favorites else ""
            listing.insert("end", f"{favorite}{title}   ·   {path.name}")
        if paths:
            listing.selection_set(0)

        def open_selected() -> None:
            selection = listing.curselection()
            if not selection:
                return
            path = paths[selection[0]]
            try:
                games = self._parse_pgn(path.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeError, ValueError) as exc:
                messagebox.showerror("Không mở được ván", str(exc), parent=popup)
                return
            self.user_acted = True
            popup.destroy()
            self._load_pgn_games(games, path)

        ttk.Button(popup, text="Mở ván đã chọn", command=open_selected,
                   style="Accent.TButton").pack(fill="x", padx=10, pady=10)
        listing.bind("<Double-Button-1>", lambda _event: open_selected())

    def _update_favorite_button(self) -> None:
        path = self.current_game_path
        if path is None or not path.is_file():
            self.favorite_button.configure(text="♡", state="disabled")
            return
        selected = path.name in load_favorites(GAMES_DIR)
        self.favorite_button.configure(text="♥" if selected else "♡", state="normal")

    def _toggle_favorite(self) -> None:
        path = self.current_game_path
        if path is None or not path.is_file():
            return
        favorites = load_favorites(GAMES_DIR)
        if path.name in favorites:
            favorites.remove(path.name)
            self.status_var.set("Đã bỏ yêu thích. Ván sẽ được dọn sau khi quá 30 ngày.")
        else:
            favorites.add(path.name)
            self.status_var.set("Đã yêu thích. Ván này được giữ lại trên ổ D.")
        try:
            save_favorites(GAMES_DIR, favorites)
        except OSError as exc:
            messagebox.showerror("Không lưu được yêu thích", str(exc))
        self._update_favorite_button()

    def _open_pgn(self) -> None:
        path = filedialog.askopenfilename(title="Mở ván cờ PGN", filetypes=[("PGN", "*.pgn"), ("Tất cả", "*.*")])
        if not path:
            return
        self.user_acted = True
        try:
            content = Path(path).read_text(encoding="utf-8-sig")
            games = self._parse_pgn(content)
            source = Path(path).resolve()
            stored = source if source.parent == GAMES_DIR.resolve() else save_local_pgn(content, source.name)
        except (OSError, UnicodeError, ValueError) as exc:
            messagebox.showerror("Không mở được PGN", str(exc))
            return
        self._load_pgn_games(games, stored)

    def _open_history_game(self, path: Path, ply: int = 0) -> None:
        try:
            games = self._parse_pgn(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, ValueError) as exc:
            messagebox.showerror("Không mở được ván lịch sử", str(exc))
            return
        self.user_acted = True
        self._load_pgn_games(games, path)
        if ply:
            self._start_step_review()
            self._go_to(ply)

    @staticmethod
    def _parse_pgn(content: str) -> list[chess.pgn.Game]:
        games = []
        stream = io.StringIO(content)
        while (game := chess.pgn.read_game(stream)) is not None:
            if game.errors:
                raise ValueError(str(game.errors[0]))
            games.append(game)
        if not games:
            raise ValueError("Không tìm thấy ván cờ PGN hợp lệ.")
        return games

    def _paste_pgn(self) -> None:
        self.user_acted = True
        popup = tk.Toplevel(self.root)
        popup.configure(bg="#302e2b")
        popup.title("Dán mã PGN")
        popup.geometry("680x480")
        ttk.Label(popup, text="Dán mã PGN đã sao chép. Ván sẽ lưu tại D:\\Chess\\data\\games.",
                  padding=10).pack(anchor="w")
        editor = tk.Text(popup, wrap="word", font=("Consolas", 10),
                         bg="#302e2b", fg="#f3f1ed", insertbackground="#f3f1ed")
        editor.pack(fill="both", expand=True, padx=10)

        def save_and_open() -> None:
            content = editor.get("1.0", "end").strip()
            try:
                games = self._parse_pgn(content)
            except ValueError as exc:
                messagebox.showerror("PGN không hợp lệ", str(exc), parent=popup)
                return
            try:
                stored = save_local_pgn(content, "van-co")
            except OSError as exc:
                messagebox.showerror("Không lưu được", str(exc), parent=popup)
                return
            popup.destroy()
            self.user_acted = True
            self._load_pgn_games(games, stored)

        ttk.Button(popup, text="Lưu vào D:\\Chess và mở", command=save_and_open).pack(pady=10)

    def _load_pgn_games(self, games: list[chess.pgn.Game], source: Path) -> None:
        self.games = games
        self.game_paths = []
        if len(games) == 1:
            self.game_paths.append(source)
        else:
            for index, game in enumerate(games):
                digest = hashlib.sha256(
                    f"{source.name}:{index}:{game}".encode("utf-8")
                ).hexdigest()[:16]
                single_path = GAMES_DIR / f"tach-van-{digest}.pgn"
                if not single_path.is_file():
                    single_path.write_text(str(game) + "\n", encoding="utf-8")
                self.game_paths.append(single_path)
        self.current_game_path = self.game_paths[0]
        self._load_game(games[0])
        self.status_var.set(f"Đã mở {len(games)} ván trong D:\\Chess\\data\\games ({source.name}).")
        if len(games) > 1:
            self._choose_game_dialog()

    def _choose_game_dialog(self) -> None:
        popup = tk.Toplevel(self.root)
        popup.configure(bg="#302e2b")
        popup.title("Chọn ván")
        popup.geometry("380x300")
        listing = tk.Listbox(popup)
        listing.pack(fill="both", expand=True, padx=10, pady=10)
        for index, game in enumerate(self.games, 1):
            listing.insert("end", f"{index}. {game.headers.get('White', '?')} – {game.headers.get('Black', '?')}")
        listing.selection_set(0)

        def choose() -> None:
            selection = listing.curselection()
            if selection:
                self.current_game_path = self.game_paths[selection[0]]
                self._load_game(self.games[selection[0]])
            popup.destroy()

        ttk.Button(popup, text="Mở ván", command=choose).pack(pady=(0, 10))
        listing.bind("<Double-Button-1>", lambda _event: choose())

    def _load_game(self, game: chess.pgn.Game) -> None:
        self._stop_live_capture()
        self.accuracy_live_reset_pending = False
        self._reset_accuracy()
        self.live_moves = None
        self.live_positions = None
        self.live_branch_active = False
        self.live_flipped = False
        self.live_turn_uncertain = False
        self._dismiss_coach_panel()
        self.current_game = game
        self.original_review_state = None
        self.variation_save_path = None
        self.variation_start_ply = None
        self._update_favorite_button()
        self.manual_save_path = None
        self.manual_branch_source = None
        self._stop_autoplay()
        self._reset_analysis_cache(reset_bar=True)
        self._clear_annotations()
        self.moves = list(game.mainline_moves())
        self.reference_labels = {
            node.ply(): PGN_GRADE_NAGS[nag]
            for node in game.mainline() for nag in sorted(node.nags)
            if nag in PGN_GRADE_NAGS
        }
        player = self.username_var.get().strip().casefold()
        white = game.headers.get("White", "").strip().casefold()
        black = game.headers.get("Black", "").strip().casefold()
        self.flipped = bool(player and black == player and white != player)
        board = game.board()
        self.positions = [board.copy(stack=True)]
        for move in self.moves:
            board.push(move)
            self.positions.append(board.copy(stack=True))
        self.ply = 0
        self.reviewing = True
        self.review_stage = "overview"
        self.full = True
        self.full_frame.pack_forget()
        self.move_list.configure(height=11)
        self.full_button.configure(text="Bật Full công suất", state="normal")
        self.coach_button.configure(state="disabled")
        self.coach_tip_row.pack_forget()
        self.stats_button.configure(state="normal")
        self.review_button.configure(text="Xem lại", command=self._review_manual, state="disabled")
        self.move_entry.configure(state="disabled")
        self.play_button.configure(state="disabled")
        self.game_var.set(f"{game.headers.get('White', 'Trắng')} – {game.headers.get('Black', 'Đen')}")
        self._fill_moves()
        self._show_overview(game)

    def _new_game(self) -> None:
        self._stop_live_capture()
        self.reference_labels = {}
        self.overview_cancel.set()
        self.overview_engine.interrupt()
        self.overview_generation += 1
        self.accuracy_live_reset_pending = False
        self._reset_accuracy()
        self.live_moves = None
        self.live_positions = None
        self.live_branch_active = False
        self.live_flipped = False
        self.live_turn_uncertain = False
        self._dismiss_coach_panel()
        self.user_acted = True
        self._stop_autoplay()
        self._reset_analysis_cache(reset_bar=True)
        self._clear_annotations()
        self.games = []
        self.current_game = None
        self.current_game_path = None
        self.game_paths = []
        self.original_review_state = None
        self.variation_save_path = None
        self.variation_start_ply = None
        self._update_favorite_button()
        self.manual_save_path = None
        self.manual_branch_source = None
        self.moves = []
        self.positions = [chess.Board()]
        self.ply = 0
        self.flipped = False
        self.reviewing = False
        self.review_stage = "manual"
        self.full = True
        self.selected_square = None
        self.full_frame.pack_forget()
        self.speed_row.pack_forget()
        self.full_button.configure(text="Bật Full công suất", state="disabled")
        self.coach_button.configure(state="disabled")
        self.coach_tip_row.pack_forget()
        self.stats_button.configure(state="disabled")
        self.review_button.configure(text="Xem lại", command=self._review_manual, state="disabled")
        self.move_entry.configure(state="normal")
        self.play_button.configure(state="normal")
        self.entry_row.pack(fill="x", pady=(8, 0), before=self.detail_area)
        self.move_list.configure(height=11)
        self.move_list.delete(0, "end")
        self.game_var.set("Ván mới")
        self.overview_panel.pack_forget()
        self.analysis_panel.pack(fill="both", expand=True)
        self._refresh()

    def _review_manual(self) -> None:
        if not self.positions[-1].is_game_over():
            return
        self._dismiss_coach_panel()
        game = chess.pgn.Game.from_board(self.positions[-1])
        game.headers["White"] = "Trắng"
        game.headers["Black"] = "Đen"
        self.games = [game]
        self.current_game = game
        self.original_review_state = None
        self.variation_save_path = None
        self.variation_start_ply = None
        self.current_game_path = self.manual_save_path
        self.game_paths = [self.manual_save_path] if self.manual_save_path else []
        self._update_favorite_button()
        self.reviewing = True
        self.review_stage = "overview"
        self.full_button.configure(state="normal")
        self.stats_button.configure(state="normal")
        self.review_button.configure(state="disabled")
        self.move_entry.configure(state="disabled")
        self.play_button.configure(state="disabled")
        self.coach_button.configure(state="disabled")
        self._show_overview(game)

    def _show_overview(self, game: chess.pgn.Game) -> None:
        self._dismiss_coach_panel()
        self.overview_cancel.set()
        self.overview_engine.interrupt()
        self.overview_cancel = threading.Event()
        self.overview_generation += 1
        generation = self.overview_generation
        self.overview_assessments.clear()
        self.overview_points.clear()
        self.overview_counts = {"white": Counter(), "black": Counter()}
        for variable in self.overview_count_vars.values():
            variable.set("0")
        self.overview_chart.delete("all")
        self.analysis_panel.pack_forget()
        self.overview_panel.pack(fill="both", expand=True)
        self.overview_intro.set(f"{len(self.moves)} nước đi · Đang phân tích tổng quan trên máy…")
        self._update_accuracy()
        self.overview_start_button.configure(state="disabled")
        self._render_board()
        self._draw_bar(None)
        try:
            path = resolve_engine(self.engine_var.get())
        except FileNotFoundError as exc:
            self.overview_intro.set(f"{len(self.moves)} nước đi · {exc}")
            self.overview_start_button.configure(state="normal")
            return
        future = self.overview_executor.submit(
            compute_overview, game, path, self.overview_events,
            generation, self.overview_cancel, REVIEW_DEEP_SECONDS,
            self.overview_engine,
        )
        self.overview_future = future
        future.add_done_callback(lambda done: self.overview_events.put((generation, "done", done)))

    def _start_step_review(self) -> None:
        self.timing_row.grid_remove()
        self.review_stage = "step"
        self.full = True
        self.seconds_var.set(str(int(REVIEW_INTERACTIVE_SECONDS)))
        self.depth_hint_var.set("Ôn tập · đánh giá nhanh rồi kiểm tra 1 giây")
        self.speed_row.pack_forget()
        self.full_button.configure(text="Tắt Full công suất")
        self.move_list.configure(height=9)
        self.full_frame.pack(fill="x", pady=(0, 5), before=self.detail_area)
        self.overview_panel.pack_forget()
        self.analysis_panel.pack(fill="both", expand=True)
        self.coach_tip_row.pack_forget()
        self.entry_row.pack_forget()
        self.coach_button.configure(state="normal")
        self.ply = 0
        self._refresh()

    def _poll_overview(self) -> None:
        try:
            while True:
                event = self.overview_events.get_nowait()
                generation, kind = event[:2]
                if generation != self.overview_generation:
                    continue
                if kind in ("preview", "deep"):
                    _, _, index, total, assessment, before_fen, move_uci, mover = event
                    branch = self.original_review_state
                    direct = None  # A quick interactive result must not replace the deep overview.
                    if direct is not None and direct.get("assessment") is not None:
                        assessment = direct["assessment"]
                    self.accuracy_scores[(before_fen, move_uci)] = assessment["accuracy"]
                    if branch is not None:
                        branch["overview_assessments"][index] = assessment
                        if assessment.get("best_pv"):
                            branch["best_arrow_cache"][index - 1] = assessment["best_pv"][0]
                        branch["overview_points"][index - 1] = assessment["white_ep"]
                        branch["score_cache"][index] = (
                            assessment["white_score"], assessment["white_ep"]
                        )
                        continue
                    self._update_accuracy()
                    previous = self.overview_assessments.get(index)
                    self.overview_assessments[index] = assessment
                    if assessment.get("best_pv"):
                        self.best_arrow_cache[index - 1] = assessment["best_pv"][0]
                    side = "white" if mover else "black"
                    if previous is not None:
                        old_code = previous["category"]
                        self.overview_counts[side][old_code] -= 1
                        self.overview_count_vars[(side, old_code)].set(
                            str(self.overview_counts[side][old_code]))
                    code = assessment["category"]
                    self.overview_counts[side][code] += 1
                    self.overview_count_vars[(side, code)].set(str(self.overview_counts[side][code]))
                    if kind == "preview":
                        self.overview_points.append(assessment["white_ep"])
                    else:
                        self.overview_points[index - 1] = assessment["white_ep"]
                    self.score_cache[index] = (
                        (direct["score"], direct["white_ep"]) if direct is not None
                        else (assessment["white_score"], assessment["white_ep"])
                    )
                    phase = f"Siêu sâu {int(REVIEW_DEEP_SECONDS)} giây/lượt" if kind == "deep" else "Tóm tắt nhanh (tạm)"
                    self.overview_intro.set(f"{phase}: {index}/{total} nước.")
                    if self.review_stage == "step" and self.ply == index:
                        if self.analysis_cache.get((index, self.full)) is None:
                            suffix = " (tạm)" if assessment.get("provisional") else ""
                            self.grade_var.set(LABELS[code][0] + suffix)
                            self.grade_label.configure(foreground=text_color(code))
                            self._set_grade_badge(code)
                            self.detail_var.set(
                                f"Mất {assessment['ep_loss'] * 100:.1f}% điểm kỳ vọng"
                            )
                            self._set_coach_mood(code)
                        self._draw_bar(*self.score_cache[index])
                        self._render_board()
                    if self.review_stage == "step" and self.ply == index - 1:
                        self._render_board()
                    if kind == "deep" and self.review_stage == "step":
                        self._update_move_row(index - 1)
                    self._draw_overview_chart()
                elif kind == "preview_done":
                    self.overview_intro.set(
                        f"Đã có bản tóm tắt nhanh · Đang phân tích siêu sâu {len(self.moves)} nước trong nền."
                    )
                    self._fill_moves()
                    self.overview_start_button.configure(state="normal")
                else:
                    try:
                        outcome = event[2].result()
                    except Exception as exc:
                        self.overview_intro.set(f"Phân tích tổng quan dừng: {exc}. Vẫn có thể xem lại từng nước.")
                    else:
                        if not outcome.get("cancelled"):
                            self.overview_intro.set(
                                f"Đã phân tích siêu sâu {len(self.moves)} nước. Bấm Xem lại từng nước để khám phá."
                            )
                    if self.original_review_state is None:
                        self._fill_moves()
                    self.overview_start_button.configure(state="normal")
        except queue.Empty:
            pass
        self.root.after(100, self._poll_overview)

    def _rebuild_overview_counts(self) -> None:
        self.overview_counts = {"white": Counter(), "black": Counter()}
        for index, assessment in self.overview_assessments.items():
            if not 0 < index <= len(self.moves):
                continue
            side = "white" if self.positions[index - 1].turn else "black"
            self.overview_counts[side][assessment["category"]] += 1
        for (side, code), variable in self.overview_count_vars.items():
            variable.set(str(self.overview_counts[side][code]))

    def _draw_overview_chart(self) -> None:
        canvas = self.overview_chart
        canvas.delete("all")
        width = max(canvas.winfo_width(), 410)
        height = 90
        canvas.create_line(0, height / 2, width, height / 2, fill="#77716a", dash=(3, 3))
        if not self.overview_points:
            return
        coordinates = [(i * width / max(len(self.moves), 1), height * (1 - ep))
                       for i, ep in enumerate([0.5] + self.overview_points)]
        if len(coordinates) >= 2:
            canvas.create_line(*[coord for point in coordinates for coord in point],
                               fill="#a8d77a", width=2, smooth=False)
        for x, y in coordinates[1:]:
            canvas.create_oval(x - 2, y - 2, x + 2, y + 2, fill="#f0d9b5", outline="")

    def _fill_moves(self) -> None:
        self.move_list.delete(0, "end")
        for index in range(len(self.moves)):
            self._update_move_row(index)
        if self.review_stage == "step" and self.ply:
            self.move_list.selection_set(self.ply - 1)
            self.move_list.see(self.ply - 1)

    def _update_move_row(self, index: int) -> None:
        if not 0 <= index < len(self.moves):
            return
        board = self.positions[index]
        prefix = f"{board.fullmove_number}{'.' if board.turn else '...'}"
        category = (self.overview_assessments.get(index + 1, {}).get("category")
                    or self.analysis_cache.get((index + 1, False), {}).get("category"))
        label = f"  ·  {LABELS[category][0]}" if category in LABELS else ""
        if category in LABELS and self.overview_assessments.get(index + 1, {}).get("provisional"):
            label += " (tạm)"
        row = f"{prefix} {board.san(self.moves[index])}{label}"
        size = self.move_list.size()
        if index < size:
            if self.move_list.get(index) != row:
                selected = index in self.move_list.curselection()
                self.move_list.delete(index)
                self.move_list.insert(index, row)
                if selected:
                    self.move_list.selection_set(index)
        elif index == size:
            self.move_list.insert("end", row)
        else:
            self._fill_moves()
            return
        color = text_color(category) if category in LABELS else "#f2eee8"
        if (self.original_review_state is not None and self.variation_start_ply is not None
                and index >= self.variation_start_ply):
            color = "#f2c66e"
        self.move_list.itemconfigure(index, foreground=color)

    def _select_move(self, _event: tk.Event) -> None:
        selection = self.move_list.curselection()
        if selection and self.ply != selection[0] + 1:
            self._go_to(selection[0] + 1)

    def _go_to(self, ply: int, *, from_autoplay: bool = False) -> None:
        if self.reviewing and self.review_stage != "step":
            return
        if not from_autoplay:
            self._stop_autoplay()
        next_ply = max(0, min(ply, len(self.moves)))
        if next_ply == self.ply:
            return
        self.ply = next_ply
        self._clear_annotations()
        self._refresh()

    def _toggle_autoplay(self) -> None:
        if not self.reviewing or self.review_stage != "step":
            return
        if self.autoplay_job is not None:
            self._stop_autoplay()
            return
        if self.ply >= len(self.moves):
            self._go_to(0)
        self.autoplay_button.configure(text="Ⅱ")
        self.autoplay_job = self.root.after(700, self._autoplay_tick)

    def _autoplay_tick(self) -> None:
        self.autoplay_job = None
        if not self.reviewing or self.ply >= len(self.moves):
            self._stop_autoplay()
            return
        self._go_to(self.ply + 1, from_autoplay=True)
        if self.ply < len(self.moves):
            self.autoplay_job = self.root.after(700, self._autoplay_tick)
        else:
            self._stop_autoplay()

    def _stop_autoplay(self) -> None:
        if self.autoplay_job is not None:
            self.root.after_cancel(self.autoplay_job)
            self.autoplay_job = None
        if hasattr(self, "autoplay_button"):
            self.autoplay_button.configure(text="▶")

    def _clear_annotations(self) -> None:
        self.marked_squares.clear()
        self.arrows.clear()
        self.selected_square = None
        self.left_press_square = None
        self.right_press_square = None
        self.left_dragging = False
        self.right_dragging = False
        self.drag_item = None

    def _reset_analysis_cache(self, *, reset_bar: bool = False) -> None:
        if self.analysis_job is not None:
            self.root.after_cancel(self.analysis_job)
            self.analysis_job = None
        self.generation += 1
        self._cancel_current_analysis()
        self.analysis_cache.clear()
        self.score_cache.clear()
        self.best_arrow_cache.clear()
        if reset_bar:
            if self.bar_job is not None:
                self.root.after_cancel(self.bar_job)
                self.bar_job = None
            self.bar_display_share = self.bar_target_share = 0.5
            self.bar_last_score = None

    def _cancel_current_analysis(self) -> None:
        if self.analysis_cancel is not None:
            self.analysis_cancel.set()
            self.analysis_cancel = None
        if self.future is not None:
            self.analysis_engine.interrupt()
            self.future.cancel()

    def _flip(self) -> None:
        self.flipped = not self.flipped
        self.bar_display_share = 1 - self.bar_display_share
        self.bar_target_share = 1 - self.bar_target_share
        self._render_board()
        self._draw_bar(*self.score_cache.get(self.ply, (None, 0.5)))

    def _event_square(self, event: tk.Event) -> int | None:
        file_index = event.x // SQUARE
        rank_index = event.y // SQUARE
        if not 0 <= file_index < 8 or not 0 <= rank_index < 8:
            return None
        file_ = 7 - file_index if self.flipped else file_index
        rank_ = rank_index if self.flipped else 7 - rank_index
        return chess.square(file_, rank_)

    def _square_center(self, square: int) -> tuple[float, float]:
        file_ = chess.square_file(square)
        rank_ = chess.square_rank(square)
        col = 7 - file_ if self.flipped else file_
        row = rank_ if self.flipped else 7 - rank_
        return (col + 0.5) * SQUARE, (row + 0.5) * SQUARE

    def _can_move_board(self) -> bool:
        return not self.reviewing or self.review_stage == "step"

    def _legal_move(self, start: int, end: int) -> chess.Move | None:
        if not self._can_move_board():
            return None
        board = self.positions[self.ply]
        piece = board.piece_at(start)
        if piece is None or piece.color != board.turn:
            return None
        move = chess.Move(start, end)
        if piece.piece_type == chess.PAWN and chess.square_rank(end) in (0, 7):
            move = chess.Move(start, end, promotion=chess.QUEEN)
        return move if move in board.legal_moves else None

    def _left_press(self, event: tk.Event) -> None:
        self.left_press_square = self._event_square(event)
        self.left_press_xy = (event.x, event.y)
        self.left_dragging = False
        if self.left_press_square is not None and (self.marked_squares or self.arrows):
            self.marked_squares.clear()
            self.arrows.clear()
            self._render_board()

    def _left_motion(self, event: tk.Event) -> None:
        start = self.left_press_square
        if start is None or not self._can_move_board() or self.positions[self.ply].is_game_over():
            return
        piece = self.positions[self.ply].piece_at(start)
        if piece is None or piece.color != self.positions[self.ply].turn:
            return
        if not self.left_dragging:
            x0, y0 = self.left_press_xy
            if (event.x - x0) ** 2 + (event.y - y0) ** 2 < 64:
                return
            self.left_dragging = True
            self.board_canvas.itemconfigure(f"piece_{start}", state="hidden")
            icon = self.piece_images.get(("w" if piece.color else "b", piece.symbol().upper()))
            if icon:
                self.drag_item = self.board_canvas.create_image(event.x, event.y, image=icon)
            else:
                self.drag_item = self.board_canvas.create_text(
                    event.x, event.y, text=PIECES[piece.symbol()], font=("Segoe UI Symbol", 38)
                )
        elif self.drag_item is not None:
            self.board_canvas.coords(self.drag_item, event.x, event.y)

    def _left_release(self, event: tk.Event) -> None:
        start = self.left_press_square
        target = self._event_square(event)
        dragging = self.left_dragging
        self.left_press_square = None
        self.left_dragging = False
        if self.drag_item is not None:
            self.board_canvas.delete(self.drag_item)
            self.drag_item = None
        if target is None:
            self._render_board()
            return
        if dragging and start is not None:
            move = self._legal_move(start, target)
            if move is not None:
                self._play_move(move)
            else:
                self.selected_square = start if self._can_move_board() else None
                self._render_board()
            return
        if not self._can_move_board():
            self._render_board()
            return
        if self.selected_square is not None:
            if self.selected_square == target:
                self.selected_square = None
                self._render_board()
                return
            move = self._legal_move(self.selected_square, target)
            if move is not None:
                self._play_move(move)
                return
        board = self.positions[self.ply]
        piece = board.piece_at(target)
        self.selected_square = target if piece and piece.color == board.turn else None
        self._render_board()

    def _right_press(self, event: tk.Event) -> None:
        self.right_press_square = self._event_square(event)
        self.right_press_xy = (event.x, event.y)
        self.right_dragging = False

    def _right_motion(self, event: tk.Event) -> None:
        start = self.right_press_square
        if start is None:
            return
        if not self.right_dragging:
            x0, y0 = self.right_press_xy
            if (event.x - x0) ** 2 + (event.y - y0) ** 2 < 64:
                return
            self.right_dragging = True
        self.board_canvas.delete("preview_arrow")
        end = self._event_square(event)
        if end is not None and end != start:
            self._draw_arrow(start, end, "preview_arrow")

    def _right_release(self, event: tk.Event) -> None:
        start = self.right_press_square
        end = self._event_square(event)
        dragging = self.right_dragging
        self.right_press_square = None
        self.right_dragging = False
        self.board_canvas.delete("preview_arrow")
        if start is None:
            return
        if dragging and end is not None and end != start:
            arrow = (start, end)
            if arrow in self.arrows:
                self.arrows.remove(arrow)
            else:
                self.arrows.add(arrow)
        else:
            if start in self.marked_squares:
                self.marked_squares.remove(start)
            elif any(start in arrow for arrow in self.arrows):
                self.arrows = {arrow for arrow in self.arrows if start not in arrow}
            else:
                self.marked_squares.add(start)
        self._render_board()

    def _draw_arrow(self, start: int, end: int, tag: str) -> None:
        x1, y1 = self._square_center(start)
        x2, y2 = self._square_center(end)
        piece = self.positions[self.ply].piece_at(start)
        if piece is not None and piece.piece_type == chess.KNIGHT and x1 != x2 and y1 != y2:
            points = (x1, y1, x2, y1, x2, y2)
        else:
            points = (x1, y1, x2, y2)
        self.board_canvas.create_line(
            *points, fill="#efae22", width=round(14 * SQUARE / 64), joinstyle=tk.ROUND,
            arrow=tk.LAST,
            arrowshape=tuple(round(value * SQUARE / 64) for value in (24, 32, 12)),
            tags=tag,
        )

    def _enter_move(self, _event: tk.Event | None = None) -> None:
        if not self._can_move_board():
            return
        raw = self.move_entry.get().strip()
        if not raw:
            return
        board = self.positions[self.ply]
        try:
            move = board.parse_san(raw)
        except ValueError:
            try:
                move = chess.Move.from_uci(raw.lower())
                if move not in board.legal_moves:
                    raise ValueError()
            except ValueError:
                messagebox.showerror("Nước đi không hợp lệ", f"Không hiểu nước đi: {raw}")
                return
        self.move_entry.delete(0, "end")
        self._play_move(move)

    def _play_move(self, move: chess.Move) -> None:
        self.user_acted = True
        if self.reviewing:
            if self.review_stage == "step":
                self._play_variation_move(move)
            return
        current = self.positions[self.ply]
        if move not in current.legal_moves:
            return
        if self.ply < len(self.moves) and self.moves[self.ply] == move:
            self._go_to(self.ply + 1)
            return
        if self.live_tracker is not None and not self.live_branch_active:
            self.live_branch_active = True
            self.moves = self.moves[:self.ply]
            self.positions = self.positions[:self.ply + 1]
            self.manual_branch_source = self.live_game_path
            self.manual_save_path = GAMES_DIR / local_filename("nhanh-theo-doi", ".pgn")
            self.game_var.set("Nhánh thử · " + self.live_window_title[:55])
            self.review_button.configure(text="Ván trực tiếp", command=self._return_to_live,
                                         state="normal")
            self._reset_analysis_cache()
        if self.ply < len(self.moves):
            branch_from = self.ply
            if not self.live_branch_active:
                self.manual_branch_source = self.manual_save_path
            self.manual_save_path = GAMES_DIR / local_filename("van-tu-choi-nhanh", ".pgn")
            if not self.live_branch_active:
                self.game_var.set("Nhánh tự chơi")
            self.generation += 1
            self._cancel_current_analysis()
            self.analysis_cache = {
                key: value for key, value in self.analysis_cache.items()
                if key[0] <= branch_from
            }
            self.score_cache = {
                key: value for key, value in self.score_cache.items()
                if key <= branch_from
            }
            self.moves = self.moves[:branch_from]
            self.positions = self.positions[:branch_from + 1]
        board = current.copy(stack=True)
        self.moves.append(move)
        board.push(move)
        self.positions.append(board)
        self.ply = len(self.moves)
        self._clear_annotations()
        self._fill_moves()
        try:
            GAMES_DIR.mkdir(parents=True, exist_ok=True)
            if self.manual_save_path is None:
                self.manual_save_path = GAMES_DIR / local_filename("van-tu-choi", ".pgn")
            saved_game = chess.pgn.Game.from_board(board)
            saved_game.headers["White"] = "Trắng"
            saved_game.headers["Black"] = "Đen"
            if self.manual_branch_source is not None:
                saved_game.headers["Event"] = "Nhánh tự chơi"
                saved_game.headers["SourcePGN"] = self.manual_branch_source.name
            self.manual_save_path.write_text(str(saved_game) + "\n", encoding="utf-8")
            self.current_game_path = self.manual_save_path
            self._update_favorite_button()
        except OSError as exc:
            messagebox.showerror("Không lưu được ván", str(exc))
        if board.is_game_over():
            if self.live_branch_active:
                self.status_var.set("Nhánh thử đã kết thúc. Bấm Ván trực tiếp để trở lại bàn đang theo dõi.")
            else:
                self.review_button.configure(state="normal")
                self.status_var.set("Ván đã kết thúc. Bấm Xem lại để bật phân tích sâu.")
        elif not self.live_branch_active:
            self.review_button.configure(state="disabled")
        self._refresh()

    def _return_to_live(self) -> None:
        if not self.live_branch_active or self.live_positions is None or self.live_moves is None:
            return
        if self.accuracy_live_reset_pending:
            self._reset_accuracy()
            self.accuracy_live_reset_pending = False
        self._reset_analysis_cache(reset_bar=True)
        self._clear_annotations()
        self.live_branch_active = False
        self.flipped = self.live_flipped
        self.moves = self.live_moves
        self.positions = self.live_positions
        self.ply = len(self.live_moves)
        self.manual_save_path = self.live_game_path
        self.manual_branch_source = None
        self.current_game_path = self.live_game_path
        self.current_game = chess.pgn.Game.from_board(self.live_positions[-1])
        self.game_var.set("Đang theo dõi · " + self.live_window_title[:65]
                          if self.live_tracker is not None else "Ván đã theo dõi")
        self.review_button.configure(text="Xem lại", command=self._review_manual,
                                     state="normal" if self.positions[-1].is_game_over()
                                     and self.live_tracker is None else "disabled")
        self._update_favorite_button()
        self._fill_moves()
        self._refresh()
        self.status_var.set("Đã trở về ván đang theo dõi. Nhánh thử vẫn có trong Ván đã lưu.")

    def _play_variation_move(self, move: chess.Move) -> None:
        board = self.positions[self.ply]
        if move not in board.legal_moves:
            return
        if self.ply < len(self.moves) and self.moves[self.ply] == move:
            self._go_to(self.ply + 1)
            return
        self._stop_autoplay()
        if self.original_review_state is None:
            self.original_review_state = {
                "moves": self.moves[:],
                "positions": self.positions[:],
                "analysis_cache": self.analysis_cache.copy(),
                "score_cache": self.score_cache.copy(),
                "best_arrow_cache": self.best_arrow_cache.copy(),
                "overview_assessments": self.overview_assessments.copy(),
                "overview_points": self.overview_points[:],
                "current_game_path": self.current_game_path,
                "game": self.current_game,
                "game_var": self.game_var.get(),
                "ply": self.ply,
            }
        if self.ply < len(self.moves) or self.variation_save_path is None:
            self.variation_save_path = GAMES_DIR / local_filename("nhanh-phan-tich", ".pgn")
            self.variation_start_ply = self.ply
        branch_from = self.ply
        self.generation += 1
        self._cancel_current_analysis()
        self.analysis_cache = {key: value for key, value in self.analysis_cache.items()
                               if key[0] <= branch_from}
        self.score_cache = {key: value for key, value in self.score_cache.items()
                            if key <= branch_from}
        self.best_arrow_cache = {key: value for key, value in self.best_arrow_cache.items()
                                 if key <= branch_from}
        self.overview_assessments = {
            key: value for key, value in self.overview_assessments.items()
            if key <= branch_from
        }
        self.moves = self.moves[:branch_from]
        self.positions = self.positions[:branch_from + 1]
        changed = board.copy(stack=True)
        changed.push(move)
        self.moves.append(move)
        self.positions.append(changed)
        self.ply = len(self.moves)
        self._clear_annotations()
        self.current_game_path = self.variation_save_path
        self.game_var.set(f"Nhánh phân tích · {self.original_review_state['game_var']}")
        self.review_button.configure(text="Ván gốc", command=self._return_to_original,
                                     state="normal")
        self.stats_button.configure(state="disabled")
        self._update_favorite_button()
        self._fill_moves()
        try:
            GAMES_DIR.mkdir(parents=True, exist_ok=True)
            saved = chess.pgn.Game.from_board(changed)
            source_game = self.original_review_state["game"]
            if source_game is not None:
                saved.headers["White"] = source_game.headers.get("White", "Trắng")
                saved.headers["Black"] = source_game.headers.get("Black", "Đen")
            saved.headers["Event"] = "Nhánh phân tích"
            saved.headers["BranchPly"] = str(self.variation_start_ply)
            source_path = self.original_review_state["current_game_path"]
            if source_path is not None:
                saved.headers["SourcePGN"] = source_path.name
            temporary = self.variation_save_path.with_suffix(".part")
            temporary.write_text(str(saved) + "\n", encoding="utf-8")
            temporary.replace(self.variation_save_path)
            self._update_favorite_button()
        except OSError as exc:
            messagebox.showerror("Không lưu được nhánh phân tích", str(exc))
        self._refresh()

    def _return_to_original(self) -> None:
        self._dismiss_coach_panel()
        original = self.original_review_state
        if original is None:
            return
        self._stop_autoplay()
        self._reset_analysis_cache()
        self._clear_annotations()
        self.moves = original["moves"]
        self.positions = original["positions"]
        self.analysis_cache = original["analysis_cache"]
        self.score_cache = original["score_cache"]
        self.best_arrow_cache = original["best_arrow_cache"]
        self.overview_assessments = original["overview_assessments"]
        self.overview_points = original["overview_points"]
        self._rebuild_overview_counts()
        self._draw_overview_chart()
        self.current_game_path = original["current_game_path"]
        self.current_game = original["game"]
        self.game_var.set(original["game_var"])
        self.ply = original["ply"]
        self.original_review_state = None
        self.variation_save_path = None
        self.variation_start_ply = None
        self.review_button.configure(text="Xem lại", command=self._review_manual,
                                     state="disabled")
        self.stats_button.configure(state="normal")
        self._update_favorite_button()
        self._fill_moves()
        self._refresh()
        self.status_var.set("Đã quay về ván gốc. Nhánh phân tích vẫn có trong Ván đã lưu.")

    def _toggle_full(self) -> None:
        if not self.reviewing:
            return
        self.full = not self.full
        self.full_button.configure(text="Tắt Full công suất" if self.full else "Bật Full công suất")
        if self.full:
            self.coach_tip_row.pack_forget()
            self.speed_row.pack_forget()
            self.move_list.configure(height=9)
            self.full_frame.pack(fill="x", pady=(0, 5), before=self.detail_area)
        else:
            self.full_frame.pack_forget()
            self.speed_row.pack_forget()
            self.move_list.configure(height=11)
        self._request_analysis()

    def _open_stats(self) -> None:
        if not self.games:
            return
        if self.stats_window is not None and self.stats_window.winfo_exists():
            self.stats_window.lift()
            return
        popup = tk.Toplevel(self.root)
        popup.configure(bg="#302e2b")
        popup.title("Thống kê nâng cao")
        popup.geometry("660x650")
        self.stats_window = popup
        players = sorted({name for game in self.games
                          for name in (game.headers.get("White", ""), game.headers.get("Black", "")) if name})
        player_var = tk.StringVar(value=players[0] if players else "")
        time_var = tk.StringVar(value=str(int(REVIEW_DEEP_SECONDS)))
        self.stats_status_var = tk.StringVar(value="Chọn tên người chơi và bấm Phân tích.")
        row = ttk.Frame(popup, padding=10)
        row.pack(fill="x")
        ttk.Label(row, text="Người chơi:").pack(side="left")
        ttk.Combobox(row, textvariable=player_var, values=players, width=22).pack(side="left", padx=5)
        ttk.Label(row, text="Giây/lượt tìm kiếm:").pack(side="left", padx=(10, 3))
        ttk.Combobox(row, textvariable=time_var,
                     values=("0.1", "0.25", "0.5", "1", "5", "15", "30", "60", "120"),
                     width=5, state="readonly").pack(side="left")
        self.stats_report = tk.Text(popup, wrap="word", font=("Consolas", 10), state="disabled",
                                    bg="#302e2b", fg="#f3f1ed", borderwidth=0)
        self.stats_report.pack(fill="both", expand=True, padx=10, pady=5)
        ttk.Label(popup, textvariable=self.stats_status_var, padding=(10, 3)).pack(anchor="w")
        buttons = ttk.Frame(popup, padding=10)
        buttons.pack(fill="x")

        def start() -> None:
            try:
                path = resolve_engine(self.engine_var.get())
                seconds = float(time_var.get())
                if seconds <= 0:
                    raise ValueError("Thời gian phải lớn hơn 0.")
            except (FileNotFoundError, ValueError) as exc:
                messagebox.showerror("Không thể phân tích", str(exc), parent=popup)
                return
            self.stats_generation += 1
            generation = self.stats_generation
            self.stats_cancel = threading.Event()
            start_button.configure(state="disabled")
            self.stats_status_var.set("Đang phân tích…")
            self.stats_report.configure(state="normal")
            self.stats_report.delete("1.0", "end")
            self.stats_report.configure(state="disabled")
            future = self.stats_executor.submit(
                compute_stats, self.games[:], player_var.get().strip(), path,
                seconds, self.stats_events, self.stats_cancel, generation,
                self.stats_engine,
            )
            future.add_done_callback(
                lambda finished: self.stats_events.put((generation, "done", finished))
            )

        def save_report() -> None:
            content = self.stats_report.get("1.0", "end").strip()
            if not content:
                return
            try:
                REPORTS_DIR.mkdir(parents=True, exist_ok=True)
                path = REPORTS_DIR / local_filename(player_var.get().strip() or "thong-ke", ".txt")
                path.write_text(content + "\n", encoding="utf-8")
                self.stats_status_var.set(f"Đã lưu: {path}")
            except OSError as exc:
                messagebox.showerror("Không lưu được", str(exc), parent=popup)

        start_button = ttk.Button(buttons, text="Phân tích", command=start)
        start_button.pack(side="left")
        self.stats_start_button = start_button
        ttk.Button(buttons, text="Lưu báo cáo…", command=save_report).pack(side="left", padx=8)

        def close() -> None:
            self.stats_cancel.set()
            self.stats_engine.interrupt()
            self.stats_generation += 1
            popup.destroy()
            self.stats_window = None

        popup.protocol("WM_DELETE_WINDOW", close)

    def _poll_stats(self) -> None:
        try:
            while True:
                event = self.stats_events.get_nowait()
                generation, kind = event[:2]
                if generation != self.stats_generation or self.stats_window is None:
                    continue
                if kind == "progress":
                    self.stats_status_var.set(f"Đã phân tích {event[2]}/{event[3]} nước…")
                else:
                    future = event[2]
                    self.stats_start_button.configure(state="normal")
                    try:
                        result = future.result()
                        report = format_stats(result) if not result.get("cancelled") else "Đã hủy."
                    except Exception as exc:
                        report = f"Không thể thống kê: {exc}"
                    self.stats_report.configure(state="normal")
                    self.stats_report.delete("1.0", "end")
                    self.stats_report.insert("1.0", report)
                    self.stats_report.configure(state="disabled")
                    self.stats_status_var.set("Hoàn tất. Bấm Lưu báo cáo để lưu trong D:\\Chess\\data\\reports.")
        except queue.Empty:
            pass
        self.root.after(100, self._poll_stats)

    def _set_coach_mood(self, category: str) -> None:
        mood = COACH_MOODS.get(category, "neutral")
        self.coach_mood = mood
        images = self.coach_images.get(mood) or self.coach_images.get("neutral", {})
        if images:
            self.coach_tip_label.configure(image=images["tip"])
            self.coach_idle_image.configure(image=images["popup"])
        neutral = self.coach_images.get("neutral")
        if neutral:
            self.coach_overview_label.configure(image=neutral["overview"])
        if self.review_stage == "step" and self.ply and category in (
            "brilliant", "great", "tricky", "inaccuracy", "miss", "mistake", "blunder"
        ):
            san = self.positions[self.ply - 1].san(self.moves[self.ply - 1])
            reactions = {
                "brilliant": "Tuyệt vời! Hỏi mình để xem nước thí quân tạo ra điều gì.",
                "great": "Hay lắm! Cùng xem vì sao nước này quan trọng.",
                "tricky": "Nước này đặt ra câu hỏi khó cho đối phương. Cùng xem cách đáp chính xác.",
                "inaccuracy": "Khoan đã, có thể còn cách chính xác hơn.",
                "miss": "Ôi, bạn vừa bỏ qua một cơ hội lớn. Cùng xem lại.",
                "mistake": "Nước này làm thế cờ xấu đi. Mình sẽ chỉ ra chỗ khó.",
                "blunder": "Ôi không! Nước này tổn thất nặng. Cùng tìm nguyên nhân.",
            }
            self.coach_tip_var.set(f"Bruno: {san} — {reactions[category]}")

    def _refresh(self) -> None:
        if self.analysis_job is not None:
            self.root.after_cancel(self.analysis_job)
            self.analysis_job = None
        self.generation += 1
        self._cancel_current_analysis()
        self.selected_square = None
        self._update_accuracy()
        cached = self.analysis_cache.get((self.ply, self.full))
        if cached is None:
            self._render_board()
            self._refresh_opening_guide()
        self.move_list.selection_clear(0, "end")
        if self.ply:
            self.move_list.selection_set(self.ply - 1)
            self.move_list.see(self.ply - 1)
        overview = self.overview_assessments.get(self.ply) if self.reviewing else None
        if self.review_stage == "step":
            if self.ply:
                san = self.positions[self.ply - 1].san(self.moves[self.ply - 1])
                if self.original_review_state is not None:
                    self.coach_tip_var.set(
                        f"Bruno: Đang thử nhánh sau {san}. Cứ đi tiếp trên bàn; bấm Ván gốc để quay lại."
                    )
                else:
                    self.coach_tip_var.set(
                        f"Bruno: {san} là nước đang xem. Bạn có thể bấm hoặc kéo quân để thử hướng khác."
                    )
            else:
                self.coach_tip_var.set(
                    "Bruno: Dùng các nút để xem từng nước, hoặc tự đi quân trên bàn để tạo nhánh mới."
                )
        if cached:
            self._display_analysis(cached)
        elif overview:
            code = overview["category"]
            suffix = " (tạm)" if overview.get("provisional") else ""
            self.grade_var.set(LABELS[code][0] + suffix)
            self.grade_label.configure(foreground=text_color(code))
            self._set_grade_badge(code)
            detail = f"Mất {overview['ep_loss'] * 100:.1f}% điểm kỳ vọng"
            if self.original_review_state is None and self.ply in self.reference_labels:
                detail += f" · PGN gốc: {self.reference_labels[self.ply]}"
            self.detail_var.set(detail)
            self._set_coach_mood(code)
        else:
            self.grade_var.set("Đang phân tích…" if self.ply else "Vị trí ban đầu")
            self._set_grade_badge(None)
            self.detail_var.set("")
            self._set_coach_mood("")
        if cached is None:
            self._draw_bar(*self.score_cache.get(self.ply, (None, 0.5)))
        if self.live_tracker is not None and self.live_turn_uncertain and not self.live_branch_active:
            self.grade_var.set("Chưa rõ lượt đi")
            self._set_grade_badge(None)
            self.detail_var.set("Vị trí quân đã cập nhật từ ảnh; chờ nước tiếp theo để xác định lượt.")
            self.status_var.set("")
            self._schedule_accuracy_backfill()
            return
        if cached is None:
            self.status_var.set("Đang đánh giá nước vừa đi…" if self.ply else "Đang đánh giá vị trí…")
            self.analysis_job = self.root.after(80, self._run_scheduled_analysis)
        self._schedule_accuracy_backfill()

    def _run_scheduled_analysis(self) -> None:
        self.analysis_job = None
        self._request_analysis()

    def _refresh_opening_guide(self, analysis_override: dict | None = None) -> None:
        if not hasattr(self, "opening_frame"):
            return
        if self.live_tracker is None or self.review_stage == "overview":
            self.opening_frame.pack_forget()
            return
        if not self.opening_guide_future.done():
            self.opening_text.configure(state="normal")
            self.opening_text.delete("1.0", "end")
            self.opening_text.insert("1.0", "Bruno đang nạp danh mục khai cuộc…")
            self.opening_text.configure(state="disabled")
            self.opening_frame.pack(fill="x", pady=(2, 8), before=self.detail_area)
            return
        try:
            board = self.positions[self.ply]
            guide = self.opening_guide_future.result()
            key = guide.key(board)
            in_opening = guide.node(board) or (
                board.fullmove_number <= 12 and guide.name(self.positions[:self.ply])
            )
            if in_opening and key not in self.opening_cache and key not in self.opening_pending:
                self.opening_pending.add(key)
                future = self.opening_executor.submit(fetch_master_opening, board.copy(stack=False))
                future.add_done_callback(lambda finished, position=key:
                                         self.opening_results.put((position, finished)))
            analysis = analysis_override or self.analysis_cache.get((self.ply, self.full)) or self.analysis_cache.get(
                (self.ply, not self.full), {})
            message = opening_explanation(
                self.positions[:self.ply + 1], chess.BLACK if self.flipped else chess.WHITE,
                turn_known=not (self.live_turn_uncertain and not self.live_branch_active),
                guide=guide, master_data=self.opening_cache.get(key),
                waiting_for_stats=key in self.opening_pending,
                engine_move=analysis.get("next_best_move"),
                engine_line=analysis.get("next_best_line"),
            )
        except (OSError, ValueError):
            message = ""
        if not message:
            message = ("Đang chờ nhận diện lượt đi và kết quả Stockfish…"
                       if self.live_turn_uncertain and not self.live_branch_active
                       else "Đang chờ Stockfish kiểm tra vị trí hiện tại…")
        self.opening_text.configure(state="normal")
        self.opening_text.delete("1.0", "end")
        self.opening_text.insert("1.0", message)
        self.opening_text.configure(state="disabled")
        self.opening_frame.pack(fill="x", pady=(2, 8), before=self.detail_area)

    def _poll_opening_results(self) -> None:
        if not self.opening_guide_ready and self.opening_guide_future.done():
            self.opening_guide_ready = True
            if self.live_tracker is not None:
                self._refresh_opening_guide()
        try:
            while True:
                key, future = self.opening_results.get_nowait()
                self.opening_pending.discard(key)
                try:
                    self.opening_cache[key] = future.result()
                except Exception:
                    self.opening_cache[key] = None
                if (self.live_tracker is not None and self.positions
                        and get_opening_guide().key(self.positions[self.ply]) == key):
                    self._refresh_opening_guide()
        except queue.Empty:
            pass
        self.root.after(150, self._poll_opening_results)

    def _render_board(self) -> None:
        self.board_canvas.delete("all")
        board = self.positions[self.ply]
        previous = self.moves[self.ply - 1] if self.ply else None
        for row in range(8):
            for col in range(8):
                file_ = 7 - col if self.flipped else col
                rank_ = row if self.flipped else 7 - row
                sq = chess.square(file_, rank_)
                color = "#f0d9b5" if (file_ + rank_) % 2 else "#b58863"
                if previous and sq in (previous.from_square, previous.to_square):
                    color = "#f5f682" if (file_ + rank_) % 2 else "#baca44"
                if sq == self.selected_square:
                    color = "#8ebbbc"
                if sq in self.marked_squares:
                    color = "#e87566"
                x, y = col * SQUARE, row * SQUARE
                self.board_canvas.create_rectangle(x, y, x + SQUARE, y + SQUARE,
                                                   fill=color, outline=color)
        if self.reviewing and self.review_stage == "step":
            suggested = self.best_arrow_cache.get(self.ply)
            if suggested is not None and suggested in board.legal_moves:
                self._draw_arrow(suggested.from_square, suggested.to_square,
                                 "engine_best_arrow")
        for start, end in sorted(self.arrows):
            self._draw_arrow(start, end, "annotation_arrow")
        legal_targets = set()
        if self.selected_square is not None and self._can_move_board():
            legal_targets = {move.to_square for move in board.legal_moves
                             if move.from_square == self.selected_square}
        for row in range(8):
            for col in range(8):
                file_ = 7 - col if self.flipped else col
                rank_ = row if self.flipped else 7 - row
                sq = chess.square(file_, rank_)
                x, y = col * SQUARE, row * SQUARE
                piece = board.piece_at(sq)
                if piece:
                    icon = self.piece_images.get(("w" if piece.color else "b", piece.symbol().upper()))
                    if icon:
                        self.board_canvas.create_image(x + SQUARE / 2, y + SQUARE / 2,
                                                       image=icon, tags=f"piece_{sq}")
                    else:
                        self.board_canvas.create_text(x + SQUARE / 2, y + SQUARE / 2,
                                                      text=PIECES[piece.symbol()],
                                                      font=("Segoe UI Symbol", round(38 * SQUARE / 64)),
                                                      fill="#171717" if piece.color == chess.BLACK else "#ffffff",
                                                      tags=f"piece_{sq}")
                if sq in legal_targets:
                    if piece:
                        self.board_canvas.create_oval(x + 5, y + 5, x + SQUARE - 5,
                                                      y + SQUARE - 5, outline="#315a20", width=4)
                    else:
                        radius = max(7, round(SQUARE * .11))
                        center = SQUARE / 2
                        self.board_canvas.create_oval(x + center - radius, y + center - radius,
                                                      x + center + radius, y + center + radius,
                                                      fill="#6f7050", outline="")
                if col == 0:
                    self.board_canvas.create_text(x + 4, y + 4, text=str(rank_ + 1),
                                                  anchor="nw", font=("Segoe UI", 8, "bold"),
                                                  fill="#edf4d9" if (file_ + rank_) % 2 == 0 else "#64854e")
                if row == 7:
                    self.board_canvas.create_text(x + SQUARE - 4, y + SQUARE - 3,
                                                  text=chess.FILE_NAMES[file_], anchor="se",
                                                  font=("Segoe UI", 8, "bold"),
                                                  fill="#edf4d9" if (file_ + rank_) % 2 == 0 else "#64854e")
        self._draw_board_grade()
        self._render_material()

    def _draw_board_grade(self) -> None:
        """Place the current move's grade by the piece that just moved."""
        if not self.ply or self.review_stage == "overview":
            return
        assessment = (self.analysis_cache.get((self.ply, self.full))
                      or self.analysis_cache.get((self.ply, not self.full)))
        if assessment is None and self.reviewing:
            assessment = self.overview_assessments.get(self.ply)
        category = assessment.get("category") if assessment else None
        if category not in LABELS:
            return
        square = self.moves[self.ply - 1].to_square
        if self.positions[self.ply].piece_at(square) is None:
            return
        col = 7 - chess.square_file(square) if self.flipped else chess.square_file(square)
        row = chess.square_rank(square) if self.flipped else 7 - chess.square_rank(square)
        size = max(24, round(SQUARE * .4))
        center_x = max(size / 2 + 2, min(BOARD_SIZE - size / 2 - 2,
                                       (col + 1) * SQUARE - 5))
        center_y = max(size / 2 + 2, min(BOARD_SIZE - size / 2 - 2,
                                       row * SQUARE + 5))
        draw_badge(self.board_canvas, category, size,
                   origin=(center_x - size / 2, center_y - size / 2),
                   clear=False, tag="move_grade")

    def _render_material(self) -> None:
        self.material_state = material_snapshot(self.positions[0], self.moves, self.ply)
        top_color = chess.WHITE if self.flipped else chess.BLACK
        self._draw_material_side(self.top_material, top_color)
        self._draw_material_side(self.bottom_material, not top_color)

    def _draw_material_side(self, canvas: tk.Canvas, color: chess.Color) -> None:
        canvas.delete("all")
        if self.current_game is None:
            name = "Trắng" if color == chess.WHITE else "Đen"
        else:
            name = self.current_game.headers.get("White" if color == chess.WHITE else "Black", "?")
        canvas.create_text(52, 3, text=name, anchor="nw", fill="#f3f0e9",
                           font=("Segoe UI", 9, "bold"))
        captured = self.material_state["captured"][color]
        count = sum(captured.values())
        x = 58
        icon_color = "b" if color == chess.WHITE else "w"
        for piece_type in DISPLAY_ORDER:
            icon = self.capture_icons.get((icon_color, chess.piece_symbol(piece_type).upper()))
            for _ in range(captured[piece_type]):
                if icon is not None:
                    canvas.create_image(x + 8, 28, image=icon)
                else:
                    canvas.create_text(x + 8, 28, text=chess.piece_symbol(piece_type).upper(),
                                       fill="#e8e3d8", font=("Segoe UI", 10, "bold"))
                x += 18
        canvas.create_text(x + 5, 28, text=f"Đã ăn {count}", anchor="w",
                           fill="#bcb6aa", font=("Segoe UI", 9))
        lead = self.material_state["balance"] * (1 if color == chess.WHITE else -1)
        if lead > 0:
            canvas.create_text(x + 83, 28, text=f"+{lead}", anchor="w",
                               fill="#a8d77a", font=("Segoe UI", 10, "bold"))

    def _draw_bar(self, score: chess.engine.Score | None, white_ep: float = 0.5) -> None:
        self.bar_orientation_var.set(
            "Thanh đánh giá: Trắng ở trên, Đen ở dưới" if self.flipped
            else "Thanh đánh giá: Đen ở trên, Trắng ở dưới"
        )
        if score is not None:
            self.bar_last_score = score
            bottom_share = 1 - white_ep if self.flipped else white_ep
            self.bar_target_share = max(0.02, min(0.98, bottom_share))
        display_score = self.bar_last_score
        self.eval_var.set(score_text(-display_score if self.flipped else display_score)
                          if display_score is not None else "0.00")
        if self.bar_job is None:
            self._animate_bar()

    def _set_bar_hover(self, hovered: bool) -> None:
        self.bar_hovered = hovered
        if hovered:
            self._draw_bar_hover_label()
        else:
            self.bar.delete("hover_score")

    def _draw_bar_hover_label(self) -> None:
        self.bar.delete("hover_score")
        if not self.bar_hovered:
            return
        score = self.bar_last_score
        shown = score_text(-score if self.flipped else score) if score is not None else "—"
        self.bar.create_rectangle(1, BOARD_SIZE // 2 - 16, 39, BOARD_SIZE // 2 + 16,
                                  fill="#24221f", outline="#d5a36b", tags="hover_score")
        self.bar.create_text(20, BOARD_SIZE // 2, text=shown, fill="#ffffff",
                             font=("Segoe UI", 9, "bold"), tags="hover_score")

    def _animate_bar(self) -> None:
        self.bar_job = None
        remaining = self.bar_target_share - self.bar_display_share
        if abs(remaining) < 0.002:
            self.bar_display_share = self.bar_target_share
        else:
            self.bar_display_share += remaining * 0.22
        self.bar.delete("all")
        bottom_height = int(BOARD_SIZE * self.bar_display_share)
        top_color = "#eeeeda" if self.flipped else "#35412f"
        bottom_color = "#35412f" if self.flipped else "#eeeeda"
        self.bar.create_rectangle(0, 0, 40, BOARD_SIZE - bottom_height,
                                  fill=top_color, outline="")
        self.bar.create_rectangle(0, BOARD_SIZE - bottom_height, 40, BOARD_SIZE,
                                  fill=bottom_color, outline="")
        self._draw_bar_hover_label()
        if self.bar_display_share != self.bar_target_share:
            self.bar_job = self.root.after(16, self._animate_bar)

    def _request_analysis(self) -> None:
        if self.analysis_job is not None:
            self.root.after_cancel(self.analysis_job)
            self.analysis_job = None
        self.generation += 1
        generation = self.generation
        self._cancel_current_analysis()
        try:
            path = resolve_engine(self.engine_var.get())
        except FileNotFoundError:
            self.status_var.set("Chọn stockfish.exe để bắt đầu phân tích.")
            return
        try:
            seconds = (float(self.seconds_var.get()) if self.full else
                       1.0)
        except ValueError:
            seconds = 3.0
        previous = self.positions[self.ply - 1].copy(stack=True) if self.ply else None
        move = self.moves[self.ply - 1] if self.ply else None
        current = self.positions[self.ply].copy(stack=True)
        if (self.ply, self.full) in self.analysis_cache:
            self._display_analysis(self.analysis_cache[(self.ply, self.full)])
            return
        self.status_var.set("Đang phân tích sâu…" if self.full else "Đang đánh giá nước vừa đi…")
        cancel = threading.Event()
        self.analysis_cancel = cancel
        self.future = self.executor.submit(
            self.analysis_engine.run, path, previous, move, current, self.full,
            seconds, self.reviewing and self.review_stage == "step",
            lambda score, white_ep: self.progress_results.put((generation, score, white_ep)),
            cancel,
            lambda result: self._queue_quick_assessment(generation, result),
            self.live_tracker is not None or not self.reviewing,
        )
        self.future.add_done_callback(lambda future: self.results.put((generation, future)))

    def _queue_quick_assessment(self, generation: int, result: dict) -> None:
        result["provisional"] = True
        future = Future()
        future.set_result(result)
        self.results.put((generation, future))

    def _poll_results(self) -> None:
        try:
            while True:
                generation, score, white_ep = self.progress_results.get_nowait()
                if generation == self.generation:
                    self.score_cache[self.ply] = (score, white_ep)
                    self._draw_bar(score, white_ep)
                    self.status_var.set("Ước lượng nhanh · đang kiểm tra nước đi…")
        except queue.Empty:
            pass
        try:
            while True:
                generation, future = self.results.get_nowait()
                if generation != self.generation or future.cancelled():
                    continue
                try:
                    result = future.result()
                except Exception as exc:
                    self.grade_var.set("Không phân tích được")
                    self._set_grade_badge(None)
                    self.detail_var.set(f"{type(exc).__name__}: {exc}")
                    try:
                        log_dir = APP_HOME / "data" / "logs"
                        log_dir.mkdir(parents=True, exist_ok=True)
                        with (log_dir / "analysis_errors.log").open("a", encoding="utf-8") as log:
                            log.write(f"\n{datetime.now().isoformat()} {self.positions[self.ply].fen()}\n")
                            log.write(traceback.format_exc())
                    except OSError:
                        pass
                    self.status_var.set(f"Stockfish gặp lỗi: {exc}")
                    continue
                if result.get("provisional"):
                    self._display_analysis(result)
                    self.grade_var.set(self.grade_var.get() + " (tạm)")
                    self.status_var.set("Đã có đánh giá nhanh · Stockfish đang kiểm tra lại…")
                    continue
                self.analysis_cancel = None
                self.analysis_cache[(self.ply, self.full)] = result
                self._remember_accuracy(self.ply, result.get("assessment"))
                self.score_cache[self.ply] = (result["score"], result["white_ep"])
                self._display_analysis(result)
                if self.live_tracker is not None:
                    self._update_move_row(self.ply - 1)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_results)

    def _set_grade_badge(self, category: str | None) -> None:
        draw_badge(self.grade_badge, category, 48)
        if category in LABELS:
            self.grade_badge.pack(side="left", before=self.grade_label)
        else:
            self.grade_badge.pack_forget()

    def _display_analysis(self, result: dict) -> None:
        if self.reviewing and self.review_stage == "step":
            suggested = result.get("next_best_move")
            if suggested is not None and suggested in self.positions[self.ply].legal_moves:
                self.best_arrow_cache[self.ply] = suggested
            else:
                self.best_arrow_cache.pop(self.ply, None)
        category = result["category"]
        name, color = LABELS.get(category, ("Vị trí ban đầu", "#ede9e1"))
        self.grade_var.set(name)
        self.grade_label.configure(foreground=text_color(category) if category in LABELS else color)
        self._set_grade_badge(category)
        self._set_coach_mood(category)
        detail = result["detail"]
        if self.original_review_state is None and self.ply in self.reference_labels:
            detail += f" · PGN gốc: {self.reference_labels[self.ply]}"
        self.detail_var.set(detail)
        self._draw_bar(result["score"], result["white_ep"])
        self._render_board()
        if self.full:
            notes = []
            if self.ply and result["best_prior"]:
                notes.append(f"Nước mạnh nhất ở lượt vừa qua: {result['best_prior']}")
            if result["lines"]:
                notes.append("Các phương án mạnh từ vị trí hiện tại:")
                for index, (score, line) in enumerate(result["lines"], 1):
                    notes.append(f"{index}. {line}  (Trắng: {score})")
            elif result.get("provisional"):
                notes.append("Đang kiểm tra các phương án từ vị trí hiện tại…")
            else:
                notes.append("Ván đã kết thúc; không còn nước đi tiếp.")
            self.full_text.configure(state="normal")
            self.full_text.delete("1.0", "end")
            self.full_text.insert("1.0", "\n".join(notes))
            self.full_text.configure(state="disabled")
        self.status_var.set("")
        if self.live_tracker is not None:
            self._refresh_opening_guide(analysis_override=result)

    def _dismiss_coach_panel(self) -> None:
        if self.coach_close is not None:
            close = self.coach_close
            self.coach_close = None
            close()

    def _ask_coach(self) -> None:
        if self.review_stage != "step" or self.ply == 0:
            self.status_var.set("Chọn một nước trong danh sách rồi hỏi HLV Bruno.")
            return
        self._dismiss_coach_panel()
        self._stop_autoplay()
        self.coach_tip_row.pack_forget()
        self.coach_idle.pack_forget()
        panel = ttk.LabelFrame(self.detail_area, text="Bruno · HLV cờ", padding=14)
        panel.pack(side="left", fill="both", expand=True, before=self.review_sidebar)
        self.coach_panel = panel
        header = ttk.Frame(panel)
        header.pack(fill="x")
        popup_image_label = ttk.Label(header)
        popup_image_label.pack(anchor="center", pady=(0, 4))
        current_images = self.coach_images.get(self.coach_mood)
        if current_images:
            popup_image_label.configure(image=current_images["popup"])
        popup_message = ttk.Label(
            header,
            text="Hỏi về nước vừa chọn. Mình sẽ đi từng nước trong biến thể để bạn thấy điều gì xảy ra trên bàn.",
            wraplength=150, justify="center", font=("Segoe UI", 10))
        popup_message.pack(fill="x")
        header.bind("<Configure>", lambda event: popup_message.configure(
            wraplength=max(140, event.width - 8)))
        question = tk.StringVar(value="Tại sao nước này được đánh giá như vậy?")
        entry = ttk.Entry(panel, textvariable=question)
        entry.pack(fill="x", pady=(4, 6))
        response_row = ttk.Frame(panel)
        response_row.pack(fill="both", expand=True)
        response = tk.Text(response_row, height=6, wrap="word", font=("Segoe UI", 10),
                           bg="#302e2b", fg="#f3f1ed", borderwidth=0,
                           padx=10, pady=8)
        response.pack(side="left", fill="both", expand=True)
        response_scroll = ttk.Scrollbar(response_row, command=response.yview)
        response_scroll.pack(side="right", fill="y")
        response.configure(yscrollcommand=response_scroll.set)
        chosen_ply = self.ply
        before_board = self.positions[chosen_ply - 1].copy(stack=True)
        played_move = self.moves[chosen_ply - 1]
        after_board = before_board.copy(stack=True)
        after_board.push(played_move)
        assessment_holder: dict = {"value": None, "deep": None}
        deep_future: dict = {"value": None}
        line_state: dict = {"moves": [], "index": 0, "board": None}
        demonstration: dict = {"job": None, "moves": [], "index": 0, "board": None}
        answer_generation = 0

        def find_assessment() -> dict | None:
            for mode in (self.full, not self.full):
                cached = self.analysis_cache.get((chosen_ply, mode))
                if cached and cached.get("assessment"):
                    return cached["assessment"]
            return self.overview_assessments.get(chosen_ply)

        def stop_demonstration() -> None:
            job = demonstration["job"]
            if job is not None and panel.winfo_exists():
                panel.after_cancel(job)
            demonstration["job"] = None

        def animate_next() -> None:
            demonstration["job"] = None
            if not panel.winfo_exists() or self.review_stage != "step":
                return
            moves = demonstration["moves"]
            index = demonstration["index"]
            expected = demonstration["board"]
            if expected is None or index >= len(moves):
                return
            current = self.positions[self.ply]
            if current.fen() != expected.fen():
                append_note("Bạn đã đổi vị trí trên bàn nên mình dừng minh họa.")
                return
            move = moves[index]
            if move not in current.legal_moves:
                append_note("Biến thể không còn hợp lệ từ vị trí hiện tại.")
                return
            san = current.san(move)
            self._play_move(move)
            expected.push(move)
            demonstration["index"] = index + 1
            append_note(f"{index + 1}/{len(moves)} · {san}")
            if index + 1 < len(moves):
                demonstration["job"] = panel.after(800, animate_next)
            else:
                append_note("Đã đi hết biến thể minh họa. Bạn có thể tự thử nước khác trên bàn.")

        def start_demonstration(assessment: dict) -> None:
            pv = assessment.get("played_pv", [])
            if not pv or pv[0] != played_move:
                append_note("Stockfish chưa trả về biến thể tiếp theo để minh họa.")
                return
            if (self.review_stage != "step" or chosen_ply > len(self.moves)
                    or self.positions[chosen_ply - 1].fen() != before_board.fen()
                    or self.moves[chosen_ply - 1] != played_move):
                append_note("Vị trí đã thay đổi. Hãy chọn lại nước cần giải thích.")
                return
            self._go_to(chosen_ply - 1)
            demonstration.update({"moves": pv[:], "index": 0,
                                  "board": before_board.copy(stack=True)})
            append_note("Mình sẽ đi nước bạn chọn và các câu trả lời Stockfish dự kiến trên bàn.")
            demonstration["job"] = panel.after(250, animate_next)

        def answer(generation: int, attempt: int = 0) -> None:
            if not panel.winfo_exists():
                return
            if generation != answer_generation:
                return
            assessment = assessment_holder["deep"] or find_assessment() or assessment_holder["value"]
            if assessment is None and attempt < 30:
                response.delete("1.0", "end")
                response.insert("1.0", "Bruno đang xem lại vị trí và các biến thể…")
                panel.after(500, lambda: answer(generation, attempt + 1))
                return
            if (assessment is not None and len(assessment.get("played_pv", [])) < 3
                    and not after_board.is_game_over()):
                future = deep_future["value"]
                if future is None:
                    try:
                        path = resolve_engine(self.engine_var.get())
                        future = self.executor.submit(
                            self.analysis_engine.run, path, before_board.copy(stack=True),
                            played_move, after_board.copy(stack=True), False, 2.0, False,
                        )
                        deep_future["value"] = future
                    except FileNotFoundError:
                        future = None
                if future is not None and not future.done():
                    response.delete("1.0", "end")
                    response.insert("1.0", "Bruno đang phân tích sâu để tìm chuỗi nước minh họa…")
                    panel.after(150, lambda: answer(generation, attempt + 1))
                    return
                if future is not None:
                    try:
                        assessment = future.result()["assessment"]
                        assessment_holder["deep"] = assessment
                    except Exception as exc:
                        self.status_var.set(f"Bruno không phân tích sâu được: {exc}")
            if assessment is None:
                content = "Chưa lấy được dữ liệu từ Stockfish. Hãy kiểm tra đường dẫn engine rồi thử lại."
            else:
                assessment_holder["value"] = assessment
                panel.configure(text=f"Bruno · {before_board.san(played_move)} — {LABELS[assessment['category']][0]}")
                mood = COACH_MOODS.get(assessment["category"], "neutral")
                images = self.coach_images.get(mood)
                if images:
                    popup_image_label.configure(image=images["popup"])
                content = explain_move(before_board, played_move, assessment, question.get())
                if assessment.get("best_pv"):
                    content += "\n\nBấm ‘Đi nước mạnh nhất trên bàn’ để xem quân di chuyển thật, rồi bấm ‘Xem tiếp biến thể’."
                    best_button.configure(state="normal")
            response.delete("1.0", "end")
            response.insert("1.0", content)
            response.yview_moveto(0.0)
            if assessment is not None:
                start_demonstration(assessment)

        def request_answer() -> None:
            nonlocal answer_generation
            stop_demonstration()
            answer_generation += 1
            answer(answer_generation)

        def append_note(note: str) -> None:
            top, _ = response.yview()
            response.insert("end", f"\n\nBruno: {note}")
            response.yview_moveto(top)

        def play_best() -> None:
            stop_demonstration()
            assessment = assessment_holder["value"]
            pv = assessment.get("best_pv", []) if assessment else []
            if not pv or self.review_stage != "step" or chosen_ply > len(self.moves):
                return
            if (self.positions[chosen_ply - 1].fen() != before_board.fen()
                    or self.moves[chosen_ply - 1] != played_move):
                append_note("Vị trí đã thay đổi. Hãy quay về ván gốc rồi chọn lại nước cần giải thích.")
                return
            self._go_to(chosen_ply - 1)
            if pv[0] not in self.positions[self.ply].legal_moves:
                append_note("Không thể đi biến thể này từ vị trí hiện tại.")
                return
            san = self.positions[self.ply].san(pv[0])
            line_state["moves"] = pv[:]
            line_state["index"] = 0
            line_state["board"] = before_board.copy(stack=True)
            self._play_move(pv[0])
            line_state["board"].push(pv[0])
            line_state["index"] = 1
            next_button.configure(state="normal" if len(pv) > 1 else "disabled")
            append_note(f"Đã đi {san} trên bàn. Đây là nước Stockfish chọn từ vị trí trước nước bạn hỏi.")

        def play_next() -> None:
            stop_demonstration()
            moves = line_state["moves"]
            index = line_state["index"]
            expected = line_state["board"]
            if index >= len(moves) or expected is None or self.review_stage != "step":
                return
            current = self.positions[self.ply]
            if current.fen() != expected.fen():
                append_note("Bạn đã đổi vị trí trên bàn. Bấm lại ‘Đi nước mạnh nhất trên bàn’ để xem từ đầu.")
                return
            move = moves[index]
            if move not in current.legal_moves:
                append_note("Biến thể không còn hợp lệ từ vị trí này.")
                return
            san = current.san(move)
            self._play_move(move)
            expected.push(move)
            line_state["index"] = index + 1
            next_button.configure(state="normal" if index + 1 < len(moves) else "disabled")
            append_note(f"Tiếp theo {san}. Bạn có thể dừng ở đây và tự thử nước khác trên bàn.")

        buttons = ttk.Frame(panel)
        buttons.pack(fill="x", pady=(6, 0))
        ttk.Button(buttons, text="Giải thích", command=request_answer,
                   style="Accent.TButton").pack(side="left")
        best_button = ttk.Button(buttons, text="Đi nước mạnh nhất trên bàn",
                                 command=play_best, state="disabled")
        best_button.pack(side="left", padx=6)
        more_buttons = ttk.Frame(panel)
        more_buttons.pack(fill="x", pady=(4, 0))
        next_button = ttk.Button(more_buttons, text="Xem tiếp biến thể", command=play_next,
                                 state="disabled")
        next_button.pack(side="left")
        entry.bind("<Return>", lambda _event: request_answer())
        response.insert("1.0", "Nhấn Giải thích để nghe Bruno và xem biến thể tự chạy trên bàn cờ.")

        def close_panel() -> None:
            stop_demonstration()
            self.coach_close = None
            self.coach_panel = None
            if panel.winfo_exists():
                panel.destroy()

        ttk.Button(more_buttons, text="Đóng giải thích", command=close_panel).pack(side="left", padx=6)
        self.coach_close = close_panel

    def _close(self) -> None:
        if self._closing:
            return
        self._closing = True
        # Hide the window before releasing native capture and UCI resources.
        # Both stop() and engine interruption may wait for another thread.
        self.root.withdraw()
        if self.live_job is not None:
            self.root.after_cancel(self.live_job)
            self.live_job = None
        if self.live_processing is not None:
            self.live_processing.cancel()
            self.live_processing = None
        stream = self.live_stream
        self.live_stream = None
        self.live_tracker = None
        self.stats_cancel.set()
        self.overview_cancel.set()
        if self.analysis_cancel is not None:
            self.analysis_cancel.set()
        if self.future is not None:
            self.future.cancel()
        if self.accuracy_future is not None:
            self.accuracy_future.cancel()
        if self.autoplay_job is not None:
            self.root.after_cancel(self.autoplay_job)
            self.autoplay_job = None
        # Polling callbacks are registered with Tk; cancel them before their
        # Python commands disappear with the window.
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        threading.Thread(target=self._finish_close, args=(stream,),
                         name="stockfish-close", daemon=True).start()
        self.root.destroy()

    def _finish_close(self, stream: WindowCaptureStream | None) -> None:
        """Release slow capture and engine resources without blocking Tk."""
        if stream is not None:
            def stop_stream() -> None:
                try:
                    stream.close()
                except Exception:
                    pass
            threading.Thread(target=stop_stream, name="capture-close", daemon=True).start()
        for executor, session in (
            (self.executor, self.analysis_engine),
            (self.accuracy_executor, self.accuracy_engine),
            (self.stats_executor, self.stats_engine),
            (self.overview_executor, self.overview_engine),
        ):
            try:
                session.interrupt()
                executor.submit(session.close)
            except RuntimeError:
                pass
            finally:
                executor.shutdown(wait=False, cancel_futures=False)
        for executor in (self.sync_executor, self.opening_executor, self.live_executor):
            executor.shutdown(wait=False, cancel_futures=True)


def main() -> None:
    if "--self-test" in sys.argv:
        # Verify the frozen distribution without opening a visible window or
        # starting game synchronization.
        import windows_capture
        base = Path(__file__).resolve().parent
        for relative in ("assets/stockfish_review.ico",
                         "openings/book_positions.bin"):
            assert (base / relative).is_file(), relative
        assert any((base / "pieces").glob("*.png")), "piece images"
        with Image.open(base / "assets/capture_theme/reference.png") as themed:
            from live_capture import recognize_board
            assert recognize_board(themed, False, chess.WHITE).board_fen() == chess.Board().board_fen()
        root = tk.Tk()
        root.withdraw()
        root.iconbitmap(str(base / "assets/stockfish_review.ico"))
        root.destroy()
        board = chess.Board()
        move = board.parse_san("e4")
        if "--test-pgn" in sys.argv:
            path = Path(sys.argv[sys.argv.index("--test-pgn") + 1])
            with path.open(encoding="utf-8") as stream:
                game = chess.pgn.read_game(stream)
            board = game.end().board()
            move = board.pop()
        current = board.copy(stack=True)
        current.push(move)
        quick_results = []
        session = EngineSession(threads=2)
        try:
            result = session.run(
                str(APP_HOME / "engine" / "stockfish.exe"), board, move,
                current, True, REVIEW_INTERACTIVE_SECONDS, True, None, None,
                quick_results.append,
            )
            assert len(quick_results) == 1, "Missing quick assessment"
            assert quick_results[0]["assessment"] is not None
            assert result["assessment"] is not None, "Missing final assessment"
            report_dir = APP_HOME / "work"
            report_dir.mkdir(exist_ok=True)
            (report_dir / "exe-self-test.txt").write_text(
                f"PASS\nMove: {board.san(move)}\nQuick: {quick_results[0]['category']}"
                f"\nFinal: {result['category']}\n", encoding="utf-8",
            )
        finally:
            session.close()
        return
    root = tk.Tk()
    try:
        GAMES_DIR.mkdir(parents=True, exist_ok=True)
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        messagebox.showerror(f"Không tạo được thư mục {APP_HOME}", str(exc))
        root.destroy()
        return
    ChessReviewApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
