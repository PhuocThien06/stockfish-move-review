"""Offline opening library and guided practice for the desktop app."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
import json
import re
import tkinter as tk
try:
    import winsound
except ImportError:  # Other platforms can still use the opening library silently.
    winsound = None
from dataclasses import dataclass
from pathlib import Path
from tkinter import ttk

import chess
from PIL import Image, ImageTk

from opening_guide import SOURCE_DIR, _reason, get_opening_guide


MOVE_NUMBER = re.compile(r"\d+\.(?:\.\.)?")
PALETTE = {"bg": "#302e2b", "panel": "#262421", "ink": "#f3f1ed",
           "muted": "#bab7b1", "orange": "#a66e3d", "orange_soft": "#3d3a36",
           "light": "#eeeed2", "dark": "#779556", "green": "#6f9b4d"}


@dataclass(frozen=True)
class OpeningLine:
    eco: str
    name: str
    sans: tuple[str, ...]


def opening_family(line: OpeningLine) -> str:
    return line.name.split(":", 1)[0].strip()


def opening_chapter(line: OpeningLine) -> str:
    detail = line.name.partition(":")[2].strip()
    return detail.split(",", 1)[0].strip() or "Dòng chính"


def course_side(lines: list[OpeningLine]) -> str:
    """Give a catalog hint; the source is a taxonomy, not a repertoire."""
    if not lines:
        return "Cả hai"
    name = opening_family(lines[0]).casefold()
    if "defense" in name or "defence" in name:
        return "Đen"
    if any(word in name for word in ("opening", "game", "attack", "system", "gambit")):
        return "Trắng"
    return "Cả hai"


def course_level(lines: list[OpeningLine]) -> str:
    lengths = sorted(len(line.sans) for line in lines)
    depth = lengths[len(lengths) // 2] if lengths else 0
    return "Nâng cao" if depth >= 16 else "Trung bình" if depth >= 8 else "Cơ bản"


def course_category(lines: list[OpeningLine]) -> str:
    if not lines:
        return "Khác"
    eco = lines[0].eco[:1]
    return {"A": "Cánh", "B": "Nửa mở", "C": "Mở", "D": "Kín", "E": "Kín"}.get(eco, "Khác")


def square_from_view(col: int, row: int, black_bottom: bool) -> chess.Square:
    """Convert a visible board cell to its chess square."""
    return chess.square(7 - col if black_bottom else col,
                        row if black_bottom else 7 - row)


def view_cell(square: chess.Square, black_bottom: bool) -> tuple[int, int]:
    """Convert a chess square to the visible column and row."""
    file = chess.square_file(square)
    rank = chess.square_rank(square)
    return (7 - file, rank) if black_bottom else (file, 7 - rank)


def course_lesson(line: OpeningLine) -> str:
    """Group named positions into teachable themes instead of one lesson per name."""
    chapter = opening_chapter(line)
    if opening_family(line) != "Sicilian Defense":
        return chapter
    name = chapter.casefold()
    themes = (
        ("01 · Sicilian Mở: Najdorf và nền tảng", ("dòng chính", "open", "old sicilian", "modern variations", "najdorf")),
        ("02 · Sicilian Kín và Grand Prix", ("closed", "grand prix", "big clamp")),
        ("03 · Alapin: 2.c3", ("alapin", "heidenfeld")),
        ("04 · Gambit Smith–Morra và Wing", ("smith-morra", "wing gambit")),
        ("05 · Rossolimo và Moscow", ("rossolimo", "moscow")),
        ("06 · Dragon và Accelerated Dragon", ("dragon", "pterodactyl")),
        ("07 · Scheveningen", ("scheveningen", "keres")),
        ("08 · Classical, Richter–Rauzer và Sozin", ("classical", "richter-rauzer", "sozin", "velimirovic")),
        ("09 · Taimanov, Kan và Paulsen", ("taimanov", "kan variation", "paulsen")),
        ("10 · Pelikan và Kalashnikov", ("pelikan", "kalashnikov", "löwenthal")),
        ("11 · Four Knights và O’Kelly", ("four knights", "o'kelly", "nimzowitsch")),
        ("12 · Các hướng tấn công khác", ("attack", "gambit", "variation")),
    )
    for title, keywords in themes:
        if any(re.search(r"(?<!\w)" + re.escape(keyword) + r"(?!\w)", name)
               for keyword in keywords):
            return title
    return "13 · Các nhánh ít gặp"


def _organize_lessons(family: str, chapters: dict[str, list[OpeningLine]]) -> dict[str, list[OpeningLine]]:
    """Limit navigation depth without removing any source variation."""
    if family == "Sicilian Defense":
        ordered = sorted(chapters.items())
    elif len(chapters) <= 12:
        ordered = sorted(chapters.items(), key=lambda item: (
            -max(len(line.sans) for line in item[1]), -len(item[1]), item[0]))
    else:
        ranked = sorted(chapters.items(), key=lambda item: (
            -len(item[1]), -max(len(line.sans) for line in item[1]), item[0]))
        anchors = ranked[:10]
        extra = ranked[10:]
        first = [line for chapter, lines in extra if chapter[:1].casefold() <= "m" for line in lines]
        second = [line for chapter, lines in extra if chapter[:1].casefold() > "m" for line in lines]
        ordered = anchors + ([('Các nhánh khác · A–M', first)] if first else []) + (
            [('Các nhánh khác · N–Z', second)] if second else [])
    return {title: sorted(variations, key=lambda line: (-len(line.sans), line.name))
            for title, variations in ordered}


def featured_chapters(chapters: dict[str, list[OpeningLine]], limit: int = 5) -> list[str]:
    """Keep the introductory lesson and the broadest themes in the short view."""
    names = list(chapters)
    if len(names) <= limit:
        return names
    candidates = sorted(names[1:], key=lambda name: (-len(chapters[name]), names.index(name)))
    chosen = set([names[0], *candidates[:limit-1]])
    return [name for name in names if name in chosen]


def featured_variations(lines: list[OpeningLine], limit: int = 5) -> list[OpeningLine]:
    """Show one representative of each named subtopic before other lines."""
    chosen: list[OpeningLine] = []
    seen: set[str] = set()
    for line in lines:
        topic = opening_chapter(line)
        if topic not in seen:
            chosen.append(line)
            seen.add(topic)
        if len(chosen) == limit:
            return chosen
    for line in lines:
        if line not in chosen:
            chosen.append(line)
        if len(chosen) == limit:
            break
    return chosen


def grouped_openings(lines: list[OpeningLine]) -> dict[str, dict[str, list[OpeningLine]]]:
    groups: dict[str, dict[str, list[OpeningLine]]] = {}
    for line in lines:
        groups.setdefault(opening_family(line), {}).setdefault(course_lesson(line), []).append(line)
    for family, chapters in list(groups.items()):
        groups[family] = _organize_lessons(family, chapters)
    return groups


def progress_key(line: OpeningLine) -> str:
    return f"{line.eco}|{line.name}|{' '.join(line.sans)}"


def load_lines(source_dir: Path = SOURCE_DIR) -> list[OpeningLine]:
    lines = []
    for letter in "abcde":
        path = source_dir / f"{letter}.tsv"
        if not path.is_file():
            continue
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle, delimiter="\t"):
                sans = tuple(MOVE_NUMBER.sub("", row["pgn"]).split())
                if sans:
                    lines.append(OpeningLine(row["eco"], row["name"], sans))
    return lines


def position_at(line: OpeningLine, ply: int) -> chess.Board:
    board = chess.Board()
    for san in line.sans[:ply]:
        board.push_san(san)
    return board


def guided_move(line: OpeningLine, ply: int, side: str) -> chess.Move | None:
    """Return the textbook move only when it is the learner's turn."""
    if ply >= len(line.sans):
        return None
    board = position_at(line, ply)
    if side == "Trắng" and board.turn != chess.WHITE:
        return None
    if side == "Đen" and board.turn != chess.BLACK:
        return None
    return board.parse_san(line.sans[ply])


def lesson_for(line: OpeningLine, ply: int) -> str:
    if ply == 0:
        note = ("Đây là mốc nhận diện tên khai cuộc, chưa phải một biến dài. "
                if ":" not in line.name else "")
        return (f"{line.eco} · {line.name}\n\n"
                + note +
                "Bấm Học hoặc Luyện để tự đi các nước trên bàn; "
                "đối phương sẽ đáp theo đúng biến đang học. Bạn có thể tìm một biến khác bất cứ lúc nào.")
    before = position_at(line, ply - 1)
    move = before.parse_san(line.sans[ply - 1])
    side = "Trắng" if before.turn else "Đen"
    parts = [f"{side} đi {before.san(move)}: {_reason(before, move)}."]
    after = before.copy(stack=False)
    after.push(move)
    continuations = get_opening_guide().continuations(after, 4)
    if continuations:
        choices = ", ".join(after.san(candidate) for candidate, _ in continuations)
        parts.append(f"Từ vị trí này, danh mục còn các hướng: {choices}.")
    if ply < len(line.sans):
        parts.append(f"Trong biến đang học, nước tiếp theo là {line.sans[ply]}.")
    else:
        parts.append("Đây là cuối biến được ghi trong danh mục; bạn có thể thử nhánh khác.")
    return "\n\n".join(parts)


class OpeningSchool(tk.Toplevel):
    def __init__(self, parent: tk.Misc, data_dir: Path, pieces_dir: Path):
        super().__init__(parent)
        self.title("Thư viện khai cuộc · Stockfish Review")
        self.configure(bg=PALETTE["bg"])
        width = min(1380, max(980, self.winfo_screenwidth() - 120))
        height = min(900, max(660, self.winfo_screenheight() - 120))
        self.geometry(f"{width}x{height}")
        self.minsize(980, 660)
        self.gallery_page_size = 4
        self.gallery_compact = height < 760
        self.board_step = 80 if width >= 1200 and height >= 760 else 60
        self.lines = load_lines()
        self.groups = grouped_openings(self.lines)
        self.filtered: list[OpeningLine] = []
        self.family: str | None = None
        self.chapter: str | None = None
        self.page = 0
        self.chapter_page = 0
        self.show_all_chapters = False
        self.show_all_variations = False
        self.line: OpeningLine | None = None
        self.ply = 0
        self.selected: int | None = None
        self.drag_start: tuple[int, int] | None = None
        self.drag_moved = False
        self.practice = False
        self.knowledge_test = False
        self.session_mode = ""
        self.timer_job: str | None = None
        self.seconds_remaining = 0
        self.practice_side = "Cả hai"
        self.player_moves_done = 0
        self.test_mistakes = 0
        self.reply_job: str | None = None
        self.pieces_dir = pieces_dir
        self.move_sound_path = pieces_dir.parent / "assets" / "opening_move.wav"
        self.images: dict[str, ImageTk.PhotoImage] = {}
        self.mini_images: dict[str, ImageTk.PhotoImage] = {}
        self.settings_path = data_dir / "opening_school.json"
        self.progress_path = data_dir / "opening_progress.json"
        try:
            saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        try:
            self.progress = json.loads(self.progress_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.progress = {}
        self.style_var = tk.StringVar(value=saved.get("style", "Linh hoạt"))
        self.side_var = tk.StringVar(value=saved.get("side", "Cả hai"))
        self.sound_var = tk.BooleanVar(value=saved.get("sound", True))
        self.query = tk.StringVar()
        self.eco_var = tk.StringVar(value="Tất cả")
        self.side_filter = tk.StringVar(value="Cả hai")
        self.level_filter = tk.StringVar(value="Tất cả")
        self.category_filter = tk.StringVar(value="Tất cả")
        self.status = tk.StringVar(value=f"{len(self.lines):,} biến từ danh mục Lichess · chọn một biến để học")
        self._build()
        self.bind("<MouseWheel>", self._on_mousewheel)
        self.bind("<Configure>", self._on_resize)
        self.query.trace_add("write", lambda *_: self._filter())
        self.eco_var.trace_add("write", lambda *_: self._filter())
        self.side_filter.trace_add("write", lambda *_: self._filter())
        self.level_filter.trace_add("write", lambda *_: self._filter())
        self.category_filter.trace_add("write", lambda *_: self._filter())
        self._filter()

    def _label(self, parent, text, *, size=10, bold=False, color="ink"):
        return tk.Label(parent, text=text, bg=PALETTE["panel"], fg=PALETTE[color],
                        font=("Segoe UI", size, "bold" if bold else "normal"),
                        anchor="w", justify="left")

    def _button(self, parent, text, command, accent=False):
        return tk.Button(parent, text=text, command=command, relief="flat", bd=0,
                         bg=PALETTE["orange"] if accent else PALETTE["orange_soft"],
                         fg="white" if accent else PALETTE["ink"],
                         activebackground="#bd854d" if accent else "#514b43",
                         font=("Segoe UI", 10, "bold"), padx=14, pady=8)

    def _on_mousewheel(self, event):
        steps = max(1, abs(event.delta) // 120)
        direction = -1 if event.delta > 0 else 1
        if self.chapters_view.winfo_ismapped():
            self.chapter_canvas.yview_scroll(direction * steps, "units")
            return "break"
        if self.study_view.winfo_ismapped():
            if event.widget in (self.listbox, self.lesson):
                return None  # Text and listbox handle their own wheel events.
            self.listbox.yview_scroll(direction * steps, "units")
            return "break"
        if self.gallery.winfo_ismapped():
            self._change_page(direction)
            return "break"

    def _on_resize(self, event):
        if event.widget is not self:
            return
        compact = event.height < 760
        if compact != self.gallery_compact:
            self.gallery_compact = compact
            self._render_gallery()
        step = 80 if event.width >= 1200 and event.height >= 760 else 60
        if step != self.board_step:
            self.board_step = step
            self._render()

    def _build(self):
        header = tk.Frame(self, bg=PALETTE["bg"], padx=20, pady=16)
        self.header = header
        header.pack(fill="x")
        tk.Label(header, text="KHÁM PHÁ KHAI CUỘC", bg=PALETTE["bg"],
                 fg=PALETTE["orange"], font=("Segoe UI", 21, "bold")).pack(anchor="w")
        tk.Label(header, text="Tìm một biến, xem từng nước và tự luyện trên bàn cờ.",
                 bg=PALETTE["bg"], fg=PALETTE["muted"], font=("Segoe UI", 10)).pack(anchor="w")
        self.gallery = tk.Frame(self, bg=PALETTE["bg"], padx=20)
        self.gallery.wheel_page = lambda steps: self._change_page(1 if steps > 0 else -1)
        self.gallery.pack(fill="both", expand=True)
        filters = tk.Frame(self.gallery, bg=PALETTE["bg"])
        filters.pack(fill="x", pady=(0, 12))
        tk.Entry(filters, textvariable=self.query, font=("Segoe UI", 11),
                 bg=PALETTE["panel"], fg=PALETTE["ink"], relief="flat",
                 insertbackground=PALETTE["ink"], width=36).pack(side="left", ipady=8)
        ttk.Combobox(filters, textvariable=self.eco_var,
                     values=("Tất cả", "A", "B", "C", "D", "E"),
                     state="readonly", width=10).pack(side="left", padx=8)
        ttk.Combobox(filters, textvariable=self.side_filter,
                     values=("Cả hai", "Trắng", "Đen"),
                     state="readonly", width=10).pack(side="left", padx=4)
        ttk.Combobox(filters, textvariable=self.level_filter,
                     values=("Tất cả", "Cơ bản", "Trung bình", "Nâng cao"),
                     state="readonly", width=12).pack(side="left", padx=4)
        ttk.Combobox(filters, textvariable=self.category_filter,
                     values=("Tất cả", "Mở", "Nửa mở", "Kín", "Cánh"),
                     state="readonly", width=10).pack(side="left", padx=4)
        self.gallery_count = tk.Label(filters, bg=PALETTE["bg"], fg=PALETTE["muted"],
                                      font=("Segoe UI", 10))
        self.gallery_count.pack(side="right")
        profile_panel = tk.Frame(self.gallery, bg=PALETTE["panel"], padx=14, pady=10)
        profile_panel.pack(fill="x", pady=(0, 12))
        self._label(profile_panel, "CÁCH BẠN MUỐN HỌC", bold=True, color="orange").pack(anchor="w")
        self.profile = tk.Frame(profile_panel, bg=PALETTE["panel"])
        self.profile.pack(fill="x", pady=(6, 0))
        self._label(self.profile, "Phong cách:").pack(side="left")
        ttk.Combobox(self.profile, textvariable=self.style_var,
                     values=("Linh hoạt", "Tấn công", "Chắc chắn"),
                     state="readonly", width=14).pack(side="left", padx=(6, 20))
        self._label(self.profile, "Học bên:").pack(side="left")
        ttk.Combobox(self.profile, textvariable=self.side_var,
                     values=("Cả hai", "Trắng", "Đen"),
                     state="readonly", width=11).pack(side="left", padx=6)
        self._button(self.profile, "Tìm lối chơi", self._quiz).pack(side="right")
        self.style_var.trace_add("write", lambda *_: self._save_profile())
        self.side_var.trace_add("write", lambda *_: self._side_changed())
        self.featured = tk.Frame(self.gallery, bg=PALETTE["bg"])
        self.featured.pack(fill="x", pady=(0, 8))
        self.cards = tk.Frame(self.gallery, bg=PALETTE["bg"])
        self.cards.pack(fill="both", expand=True)
        pager = tk.Frame(self.gallery, bg=PALETTE["bg"])
        pager.pack(fill="x", pady=10)
        self._button(pager, "‹ Trang trước", lambda: self._change_page(-1)).pack(side="left")
        self.page_label = tk.Label(pager, bg=PALETTE["bg"], fg=PALETTE["muted"])
        self.page_label.pack(side="left", padx=15)
        self._button(pager, "Trang sau ›", lambda: self._change_page(1)).pack(side="left")
        self.chapters_view = tk.Frame(self, bg=PALETTE["bg"], padx=20)
        self.chapters_view.wheel_page = lambda steps: self._change_chapter_page(1 if steps > 0 else -1)
        nav = tk.Frame(self.chapters_view, bg=PALETTE["bg"])
        nav.pack(fill="x", pady=(0, 8))
        self._button(nav, "← Các khai cuộc", self._show_gallery).pack(side="left")
        self.course_title = tk.Label(nav, bg=PALETTE["bg"], fg=PALETTE["ink"],
                                     font=("Segoe UI", 16, "bold"))
        self.course_title.pack(side="left", padx=15)
        self._button(nav, "Ôn lại khóa", self._reset_course_progress).pack(side="right")
        self.all_chapters_button = self._button(nav, "Xem toàn bộ bài", self._toggle_all_chapters)
        self.all_chapters_button.pack(side="right", padx=(0, 8))
        self.course_summary = tk.Frame(self.chapters_view, bg=PALETTE["panel"], padx=14, pady=10)
        self.course_summary.pack(fill="x", pady=(0, 10))
        chapter_canvas = tk.Canvas(self.chapters_view, bg=PALETTE["bg"], highlightthickness=0)
        self.chapter_canvas = chapter_canvas
        chapter_canvas.pack(side="left", fill="both", expand=True)
        chapter_scroll = ttk.Scrollbar(self.chapters_view, command=chapter_canvas.yview)
        chapter_scroll.pack(side="right", fill="y")
        chapter_canvas.configure(yscrollcommand=chapter_scroll.set)
        self.chapter_cards = tk.Frame(chapter_canvas, bg=PALETTE["bg"])
        self.chapter_cards.bind("<Configure>", lambda _event: chapter_canvas.configure(
            scrollregion=chapter_canvas.bbox("all")))
        chapter_window = chapter_canvas.create_window(0, 0, window=self.chapter_cards, anchor="nw")
        chapter_canvas.bind("<Configure>", lambda event: chapter_canvas.itemconfigure(
            chapter_window, width=event.width))
        self.chapter_pager = tk.Frame(self.chapters_view, bg=PALETTE["bg"])
        self.chapter_pager.pack(side="bottom", fill="x", pady=8)
        self._button(self.chapter_pager, "‹ Bài trước", lambda: self._change_chapter_page(-1)).pack(side="left")
        self.chapter_page_label = tk.Label(self.chapter_pager, bg=PALETTE["bg"], fg=PALETTE["muted"])
        self.chapter_page_label.pack(side="left", padx=15)
        self._button(self.chapter_pager, "Bài sau ›", lambda: self._change_chapter_page(1)).pack(side="left")
        body = tk.Frame(self, bg=PALETTE["bg"], padx=16)
        self.study_view = body
        sidebar = tk.Frame(body, bg=PALETTE["panel"], padx=14, pady=12, width=390)
        sidebar.pack(side="right", fill="y", padx=(12, 0))
        sidebar.pack_propagate(False)
        self._button(sidebar, "← Các bài", self._show_chapters).pack(anchor="w", pady=(0, 10))
        self.lesson_title = self._label(sidebar, "", size=15, bold=True)
        self.lesson_title.pack(fill="x", pady=(0, 3))
        self.lesson_meta = self._label(sidebar, "", color="muted")
        self.lesson_meta.pack(fill="x", pady=(0, 10))
        self._label(sidebar, "CÁCH LUYỆN", bold=True, color="orange").pack(anchor="w", pady=(0, 6))
        modes = tk.Frame(sidebar, bg=PALETTE["panel"])
        modes.pack(fill="x", pady=(0, 10))
        self._button(modes, "Học", self._start_learning, True).grid(row=0, column=0, sticky="ew", padx=2, pady=2)
        self._button(modes, "Luyện", self._start_review).grid(row=0, column=1, sticky="ew", padx=2, pady=2)
        self._button(modes, "Drill", self._start_drill).grid(row=0, column=2, sticky="ew", padx=2, pady=2)
        self._button(modes, "Tính giờ", self._start_timed).grid(row=1, column=0, sticky="ew", padx=2, pady=2)
        self._button(modes, "Kiểm tra", self._toggle_test).grid(row=1, column=1, sticky="ew", padx=2, pady=2)
        tk.Checkbutton(modes, text="Âm thanh", variable=self.sound_var,
                       command=self._save_profile, bg=PALETTE["panel"],
                       fg=PALETTE["ink"], activebackground=PALETTE["panel"],
                       activeforeground=PALETTE["ink"], selectcolor=PALETTE["bg"],
                       font=("Segoe UI", 10)).grid(row=1, column=2, sticky="w", padx=4)
        for col in range(3):
            modes.grid_columnconfigure(col, weight=1)
        self._button(sidebar, "Ôn lại bài", self._reset_chapter_progress).pack(anchor="w", pady=(0, 10))
        self.study_heading = self._label(sidebar, "CÁC BIẾN TRONG BÀI", bold=True, color="orange")
        self.study_heading.pack(fill="x", pady=(0, 8))
        self.all_variations_button = self._button(sidebar, "Xem toàn bộ biến", self._toggle_all_variations)
        self.all_variations_button.pack(fill="x", pady=(0, 8))
        variations = tk.Frame(sidebar, bg=PALETTE["panel"])
        variations.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(variations, bg="#302e2b", fg=PALETTE["ink"],
                                  selectbackground=PALETTE["orange"], selectforeground="white",
                                  relief="flat", font=("Segoe UI", 10), activestyle="none")
        self.listbox.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(variations, command=self.listbox.yview)
        scrollbar.pack(side="right", fill="y")
        self.listbox.configure(yscrollcommand=scrollbar.set)
        self.listbox.bind("<<ListboxSelect>>", self._choose)
        content = tk.Frame(body, bg=PALETTE["panel"], padx=16, pady=12)
        content.pack(side="left", fill="both", expand=True)
        self.study_breadcrumb = self._label(content, "", size=12, bold=True, color="orange")
        self.study_breadcrumb.pack(fill="x", pady=(0, 10))
        self.board = tk.Canvas(content, width=self.board_step * 8,
                               height=self.board_step * 8, highlightthickness=0)
        self.feedback = tk.StringVar()
        self.feedback_label = tk.Label(content, textvariable=self.feedback, bg=PALETTE["panel"],
                                       fg="#f0ca75", font=("Segoe UI", 11, "bold"),
                                       anchor="w", wraplength=520, justify="left")
        self.feedback_label.pack(fill="x", pady=(0, 6))
        self.board.pack(anchor="center")
        self.board.bind("<ButtonPress-1>", self._press_board)
        self.board.bind("<B1-Motion>", self._drag_board)
        self.board.bind("<ButtonRelease-1>", self._release_board)
        actions = tk.Frame(sidebar, bg=PALETTE["panel"])
        actions.pack(fill="x", pady=(0, 8), before=self.study_heading)
        self.back_button = self._button(actions, "‹ Trước", self._back)
        self.back_button.grid(row=0, column=0, sticky="ew", padx=2, pady=2)
        self.next_button = self._button(actions, "Tiếp ›", self._next)
        self.next_button.grid(row=0, column=1, sticky="ew", padx=2, pady=2)
        self.practice_button = self._button(actions, "Luyện biến này", self._toggle_practice, True)
        self.test_button = self._button(actions, "Kiểm tra kiến thức", self._toggle_test)
        actions.grid_columnconfigure(0, weight=1)
        actions.grid_columnconfigure(1, weight=1)
        self._label(sidebar, "GIẢI THÍCH NƯỚC ĐI", bold=True, color="orange").pack(anchor="w", pady=(9, 4))
        self.lesson = tk.Text(sidebar, height=7, wrap="word", relief="flat", bd=0,
                              bg=PALETTE["panel"], fg=PALETTE["ink"],
                              font=("Segoe UI", 10), state="disabled")
        self.lesson.pack(fill="x")
        self.status_label = tk.Label(self, textvariable=self.status, bg=PALETTE["bg"], fg=PALETTE["muted"],
                                     anchor="w", padx=20, pady=8, font=("Segoe UI", 9))
        self.status_label.pack(fill="x")
        self._render()

    def _save_profile(self):
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            self.settings_path.write_text(json.dumps({"style": self.style_var.get(),
                                                      "side": self.side_var.get(),
                                                      "sound": self.sound_var.get()}, ensure_ascii=False),
                                          encoding="utf-8")
        except OSError:
            pass
        if self.gallery.winfo_ismapped():
            self._render_featured()

    def _play_move_sound(self):
        if winsound is None or not self.sound_var.get() or not self.move_sound_path.is_file():
            return
        try:
            winsound.PlaySound(str(self.move_sound_path),
                               winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except RuntimeError:
            pass  # Audio device failure must not interrupt a training move.

    def _course_side(self) -> str:
        if self.family not in self.groups:
            return "Cả hai"
        lines = [line for variants in self.groups[self.family].values() for line in variants]
        return course_side(lines)

    def _learner_side(self) -> str:
        side = self._course_side()
        return side if side != "Cả hai" else self.side_var.get()

    def _black_at_bottom(self) -> bool:
        side = self._course_side()
        if side != "Cả hai":
            return side == "Đen"
        return (self.practice_side if self.practice else self.side_var.get()) == "Đen"

    def _side_changed(self):
        self._save_profile()
        if self.practice:
            self._cancel_reply()
            self._cancel_timer()
            self.session_mode = "Luyện"
            self.practice_side = self._learner_side()
            self.ply = 0
            self.player_moves_done = 0
            self.test_mistakes = 0
            self.selected = None
            self._render()
            self._queue_reply()

    def _cancel_reply(self):
        if self.reply_job is not None:
            self.after_cancel(self.reply_job)
            self.reply_job = None

    def _cancel_timer(self):
        if self.timer_job is not None:
            self.after_cancel(self.timer_job)
            self.timer_job = None

    def _tick_timer(self):
        self.timer_job = None
        if not self.practice or self.session_mode != "Tính giờ":
            return
        self.seconds_remaining -= 1
        if self.seconds_remaining <= 0:
            self._cancel_reply()
            self.practice = False
            self.knowledge_test = False
            self.session_mode = ""
            self._update_session_buttons()
            self.feedback.set("HẾT GIỜ · Hãy thử lại biến này.")
            self.status.set("Hết 60 giây. Chưa lưu tiến độ cho lần thử này.")
            self._render()
            return
        self.status.set(f"Tính giờ · còn {self.seconds_remaining} giây · {self.ply}/{len(self.line.sans)} nước")
        self.timer_job = self.after(1000, self._tick_timer)

    def _queue_reply(self):
        if (not self.practice or self.line is None or self.reply_job is not None
                or self.ply >= len(self.line.sans)):
            return
        if guided_move(self.line, self.ply, self.practice_side) is None:
            self.status.set("Đối phương chuẩn bị đáp theo biến đang học…")
            self.reply_job = self.after(380, self._advance_opponent)

    def _advance_opponent(self):
        self._cancel_reply()
        if (not self.practice or self.line is None or self.ply >= len(self.line.sans)
                or guided_move(self.line, self.ply, self.practice_side) is not None):
            return
        board = position_at(self.line, self.ply)
        san = self.line.sans[self.ply]
        board.parse_san(san)  # The line is legal before advancing its index.
        self.ply += 1
        self._play_move_sound()
        self.selected = None
        self.status.set(f"Đối phương đáp {san} theo biến · {self.ply}/{len(self.line.sans)} nước")
        self._render()
        if self.ply == len(self.line.sans) and self.player_moves_done:
            self._complete_practice()

    def _complete_practice(self):
        self._cancel_timer()
        if self.knowledge_test:
            total = self.player_moves_done + self.test_mistakes
            score = round(100 * self.player_moves_done / max(1, total))
            target = 100 if self.session_mode == "Drill" else 80
            if score >= target:
                due = self._record_practice(self.line, test_score=score)
                message = f"{self.session_mode} đạt {score}% · {self.test_mistakes} lần sai. Ôn tiếp: {due}."
            else:
                message = f"{self.session_mode} đạt {score}% · {self.test_mistakes} lần sai. Hãy luyện lại rồi thử tiếp."
        else:
            due = self._record_practice(self.line)
            message = f"Hoàn thành biến! Lần ôn tiếp theo: {due}."
        self.practice = False
        self.knowledge_test = False
        self.session_mode = ""
        self._update_session_buttons()
        self._render()
        self.status.set(message)

    def _quiz(self):
        dialog = tk.Toplevel(self)
        dialog.title("Tìm lối chơi yêu thích")
        dialog.configure(bg=PALETTE["panel"])
        dialog.resizable(False, False)
        dialog.transient(self)
        answers = []
        questions = (
            ("Ở khai cuộc, bạn thích điều gì?", "Tấn công sớm", "Giữ cấu trúc chắc", "Tùy theo đối thủ"),
            ("Khi đối thủ đi ngoài lý thuyết, bạn sẽ?", "Tìm đòn chiến thuật", "Củng cố vị trí", "Chọn kế hoạch theo thế cờ"),
            ("Bạn muốn luyện loại biến nào nhiều hơn?", "Gambit và thế mở", "Thế kín, ít rủi ro", "Nhiều cấu trúc khác nhau"),
        )
        for title, *choices in questions:
            block = tk.Frame(dialog, bg=PALETTE["panel"], padx=20, pady=8)
            block.pack(fill="x")
            self._label(block, title, bold=True).pack(anchor="w")
            value = tk.StringVar(value=choices[2])
            ttk.Combobox(block, textvariable=value, values=choices,
                         state="readonly", width=35).pack(anchor="w", pady=(5, 0))
            answers.append((value, choices))

        def finish():
            scores = [0, 0, 0]
            for value, choices in answers:
                scores[choices.index(value.get())] += 1
            self.style_var.set(("Tấn công", "Chắc chắn", "Linh hoạt")[scores.index(max(scores))])
            self.status.set(f"Phong cách hiện tại: {self.style_var.get()}. Bạn vẫn xem được toàn bộ biến.")
            dialog.destroy()

        self._button(dialog, "Lưu sở thích", finish, True).pack(padx=20, pady=16, anchor="e")

    def _filter(self):
        query = self.query.get().casefold().strip()
        eco = self.eco_var.get()
        side = self.side_filter.get()
        level = self.level_filter.get()
        category = self.category_filter.get()
        self.filtered_families = []
        for family, chapters in self.groups.items():
            lines = [line for variants in chapters.values() for line in variants]
            if side != "Cả hai" and course_side(lines) not in (side, "Cả hai"):
                continue
            if level != "Tất cả" and course_level(lines) != level:
                continue
            if category != "Tất cả" and course_category(lines) != category:
                continue
            if any((eco == "Tất cả" or line.eco.startswith(eco))
                   and (not query or query in f"{line.eco} {line.name}".casefold())
                   for line in lines):
                self.filtered_families.append(family)
        self.filtered_families.sort(key=lambda family: (-sum(map(len, self.groups[family].values())), family))
        self.page = 0
        self._render_gallery()

    def _mini_board(self, parent, line: OpeningLine, size: int):
        canvas = tk.Canvas(parent, width=size, height=size, highlightthickness=0,
                           bg=PALETTE["panel"])
        board = position_at(line, min(6, len(line.sans)))
        black_bottom = course_side([line]) == "Đen"
        step = size // 8
        for row in range(8):
            for col in range(8):
                x, y = col * step, row * step
                canvas.create_rectangle(x, y, x + step, y + step,
                                        fill=PALETTE["light"] if (row + col) % 2 == 0 else PALETTE["dark"],
                                        outline="")
                square = square_from_view(col, row, black_bottom)
                piece = board.piece_at(square)
                if piece:
                    key = ("w" if piece.color else "b") + piece.symbol().upper() + str(step)
                    if key not in self.mini_images:
                        with Image.open(self.pieces_dir / f"{key[:2]}.png") as sprite:
                            self.mini_images[key] = ImageTk.PhotoImage(sprite.resize((step, step)))
                    canvas.create_image(x, y, image=self.mini_images[key], anchor="nw",
                                        tags=f"piece_{square}")
        return canvas

    def _render_gallery(self):
        self._render_featured()
        for child in self.cards.winfo_children():
            child.destroy()
        families = self.filtered_families
        page_size = self.gallery_page_size
        pages = max(1, (len(families) + page_size - 1) // page_size)
        self.page = max(0, min(self.page, pages - 1))
        self.gallery_count.configure(text=f"{len(families)} khóa · {len(self.lines):,} biến")
        self.page_label.configure(text=f"Trang {self.page + 1}/{pages}")
        accents = ("#a77b2c", "#a8513e", "#19716b", "#41649b", "#76588d", "#707a39")
        for index, family in enumerate(families[self.page*page_size:(self.page+1)*page_size]):
            lines = [line for group in self.groups[family].values() for line in group]
            line = min(lines, key=lambda item: (abs(len(item.sans)-6), len(item.name)))
            accent = accents[(self.page*page_size+index) % len(accents)]
            card = tk.Frame(self.cards, bg=accent, padx=12, pady=10,
                            width=270, height=270 if self.gallery_compact else 330)
            card.grid(row=index // 4, column=index % 4, padx=8, pady=8, sticky="nsew")
            card.grid_propagate(False)
            preview = self._mini_board(card, line, 140 if self.gallery_compact else 192)
            preview.pack(anchor="center")
            cover = tk.Frame(card, bg="#f7f6ef", padx=12, pady=8)
            cover.pack(fill="x", pady=(9, 0))
            name = tk.Label(cover, text=family, bg="#f7f6ef", fg="#202820",
                            font=("Segoe UI", 11, "bold"), wraplength=220,
                            anchor="w", justify="left", height=2)
            name.pack(fill="x")
            side = course_side(lines)
            tk.Label(cover, text=f"●  {side}     {course_level(lines)}", bg="#f7f6ef",
                     fg="#38443c", font=("Segoe UI", 9), anchor="w").pack(fill="x", pady=(2, 0))
            meta = tk.Label(card, text=f"{line.eco}  ·  {len(self.groups[family])} bài, {len(lines)} biến",
                            bg=accent, fg="#fff9ed", font=("Segoe UI", 9, "bold"), anchor="w")
            meta.pack(fill="x", pady=(7, 0))
            for widget in (card, preview, cover, *cover.winfo_children(), meta):
                widget.bind("<Button-1>", lambda _event, value=family: self._open_family(value))
            self.cards.grid_columnconfigure(index % 4, weight=1)

    def _render_featured(self):
        for child in self.featured.winfo_children():
            child.destroy()
        learned = []
        for family, chapters in self.groups.items():
            lines = [line for variants in chapters.values() for line in variants]
            count = sum(progress_key(line) in self.progress for line in lines)
            if count:
                learned.append((count, family, len(lines)))
        learned.sort(reverse=True)
        recommended = [family for family in self.filtered_families if family not in {item[1] for item in learned}]
        if self.style_var.get() == "Tấn công":
            recommended.sort(key=lambda family: (not any(word in family.casefold()
                             for word in ("attack", "gambit", "sicilian")), family))
        elif self.style_var.get() == "Chắc chắn":
            recommended.sort(key=lambda family: (not any(word in family.casefold()
                             for word in ("caro", "slav", "london", "réti", "queen")), family))
        sections = []
        if learned:
            sections.append(("ĐANG HỌC", [family for _, family, _ in learned[:3]]))
        if recommended:
            sections.append(("DÀNH CHO BẠN", recommended[:3]))
        if self.gallery_compact:
            sections = []
        elif self.gallery_page_size == 4:
            sections = sections[:1]
        for heading_text, families in sections:
            tk.Label(self.featured, text=heading_text, bg=PALETTE["bg"], fg=PALETTE["ink"],
                     font=("Segoe UI", 11, "bold"), anchor="w").pack(fill="x", pady=(0, 3))
            row = tk.Frame(self.featured, bg=PALETTE["bg"])
            row.pack(fill="x", pady=(0, 5))
            for col, family in enumerate(families):
                chapters = self.groups[family]
                lines = [line for variants in chapters.values() for line in variants]
                done = sum(progress_key(line) in self.progress for line in lines)
                card = tk.Frame(row, bg="#3b4135", padx=10, pady=3)
                card.grid(row=0, column=col, sticky="ew", padx=(0, 8))
                tk.Label(card, text=family, bg="#3b4135", fg="#f3f1ed",
                         font=("Segoe UI", 9, "bold"), anchor="w").pack(fill="x")
                tk.Label(card, text=f"{done}/{len(lines)} biến · {len(chapters)} bài",
                         bg="#3b4135", fg="#c5c2ba", font=("Segoe UI", 8), anchor="w").pack(fill="x")
                card.bind("<Button-1>", lambda _event, value=family: self._open_family(value))
                for child in card.winfo_children():
                    child.bind("<Button-1>", lambda _event, value=family: self._open_family(value))
                row.grid_columnconfigure(col, weight=1)

    def _change_page(self, amount):
        self.page += amount
        self._render_gallery()

    def _show_gallery(self):
        self._cancel_reply()
        self._cancel_timer()
        self.practice = False
        self.knowledge_test = False
        self.session_mode = ""
        self._update_session_buttons()
        self.chapters_view.pack_forget()
        self.study_view.pack_forget()
        if not self.header.winfo_manager():
            self.header.pack(fill="x", before=self.status_label)
        self.gallery.pack(fill="both", expand=True, before=self.status_label)
        self._render_gallery()

    def _open_family(self, family: str):
        self.family = family
        self.chapter_page = 0
        self.show_all_chapters = True
        self._show_chapters()

    def _show_chapters(self):
        if self.family is None:
            self._show_gallery()
            return
        self._cancel_reply()
        self._cancel_timer()
        self.practice = False
        self.knowledge_test = False
        self.session_mode = ""
        self._update_session_buttons()
        self.gallery.pack_forget()
        self.study_view.pack_forget()
        if not self.header.winfo_manager():
            self.header.pack(fill="x", before=self.status_label)
        self.chapters_view.pack(fill="both", expand=True, before=self.status_label)
        count = sum(map(len, self.groups[self.family].values()))
        all_lines = [line for variants in self.groups[self.family].values() for line in variants]
        done = sum(progress_key(line) in self.progress for line in all_lines)
        ecos = sorted({line.eco for line in all_lines})
        eco_range = ecos[0] if len(ecos) == 1 else f"{ecos[0]}–{ecos[-1]}"
        self.course_title.configure(text=self.family)
        for child in self.course_summary.winfo_children():
            child.destroy()
        representative = min(all_lines, key=lambda item: (abs(len(item.sans)-6), len(item.name)))
        self._mini_board(self.course_summary, representative, 112).pack(side="left", padx=(0, 18))
        info = tk.Frame(self.course_summary, bg=PALETTE["panel"])
        info.pack(side="left", fill="both", expand=True)
        self._label(info, f"{eco_range}  ·  {course_side(all_lines)}  ·  {course_level(all_lines)}",
                    size=11, bold=True, color="orange").pack(anchor="w")
        self._label(info, f"{len(self.groups[self.family])} bài · {count} biến · {done} đã học",
                    size=11).pack(anchor="w", pady=(4, 0))
        self._label(info, "Học theo từng bài, luyện các biến trên bàn và ôn lại khi đến hạn.",
                    color="muted").pack(anchor="w", pady=(3, 0))
        bar = tk.Frame(info, bg="#494640", height=7)
        bar.pack(fill="x", pady=(12, 0))
        bar.pack_propagate(False)
        if done:
            tk.Frame(bar, bg="#8fbd54").place(relx=0, rely=0, relwidth=done / count, relheight=1)
        self._button(self.course_summary, "Học tiếp ›", self._start_course, True).pack(side="right", padx=(12, 0))
        if len(self.groups[self.family]) > 5:
            self.all_chapters_button.pack(side="right", padx=(0, 8))
        else:
            self.all_chapters_button.pack_forget()
        self.all_chapters_button.configure(
            text="Thu gọn còn 5 hướng" if self.show_all_chapters else
            f"Xem toàn bộ {len(self.groups[self.family])} bài")
        self._render_chapters()

    def _toggle_all_chapters(self):
        self.show_all_chapters = not self.show_all_chapters
        self.chapter_page = 0
        self._show_chapters()

    def _start_course(self):
        if self.family is None:
            return
        chapters = self.groups[self.family]
        next_chapter = next((name for name, lines in chapters.items()
                             if any(progress_key(line) not in self.progress for line in lines)),
                            next(iter(chapters)))
        self._open_chapter(next_chapter)
        self._start_learning()

    def _render_chapters(self):
        for child in self.chapter_cards.winfo_children():
            child.destroy()
        self.chapter_canvas.yview_moveto(0)
        chapters = (list(self.groups[self.family]) if self.show_all_chapters else
                    featured_chapters(self.groups[self.family]))
        pages = max(1, (len(chapters) + 11) // 12)
        self.chapter_page = max(0, min(self.chapter_page, pages-1))
        if pages > 1:
            self.chapter_pager.pack(side="bottom", fill="x", pady=8)
        else:
            self.chapter_pager.pack_forget()
        self.chapter_page_label.configure(text=(f"Trang {self.chapter_page + 1}/{pages}"
                                                if self.show_all_chapters else
                                                f"{len(chapters)} hướng tiêu biểu · {len(self.groups[self.family])} bài tất cả"))
        for index, chapter in enumerate(chapters[self.chapter_page*12:(self.chapter_page+1)*12],
                                        start=self.chapter_page*12+1):
            lines = self.groups[self.family][chapter]
            keys = [progress_key(line) for line in lines]
            learned = sum(key in self.progress for key in keys)
            today = datetime.now(timezone.utc).date().isoformat()
            due = sum(self.progress.get(key, {}).get("due", "9999") <= today for key in keys)
            row = tk.Frame(self.chapter_cards, bg=PALETTE["panel"], padx=12, pady=8)
            row.pack(fill="x", pady=(0, 8))
            badge = tk.Label(row, text=str(index), bg="#48613a" if learned else "#45413c",
                             fg=PALETTE["ink"], font=("Segoe UI", 12, "bold"), width=3, height=2)
            badge.pack(side="left", padx=(0, 14))
            title = tk.Frame(row, bg=PALETTE["panel"])
            title.pack(side="left", fill="x", expand=True)
            self._label(title, chapter, size=12, bold=True).pack(anchor="w")
            self._label(title, f"{len(lines)} biến · đã học {learned}"
                        + (f" · {due} đến hạn ôn" if due else ""), color="muted").pack(anchor="w")
            bar = tk.Frame(title, bg="#4a4742", height=5)
            bar.pack(fill="x", pady=(5, 0))
            bar.pack_propagate(False)
            if learned:
                fill = tk.Frame(bar, bg="#8fbd54")
                fill.place(relx=0, rely=0, relwidth=learned / len(lines), relheight=1)
            preview = self._mini_board(row, lines[0], 80)
            preview.pack(side="right")
            for widget in (row, badge, title, preview, *title.winfo_children()):
                widget.bind("<Button-1>", lambda _event, value=chapter: self._open_chapter(value))

    def _change_chapter_page(self, amount):
        self.chapter_page += amount
        self._render_chapters()

    def _open_chapter(self, chapter: str):
        self.chapter = chapter
        self.show_all_variations = False
        self._render_variations()
        self.lesson_title.configure(text=chapter)
        self._refresh_lesson_meta()
        self.study_breadcrumb.configure(text=f"{self.family}  ›  {chapter}")
        self.chapters_view.pack_forget()
        self.header.pack_forget()
        self.study_view.pack(fill="both", expand=True, before=self.status_label)

    def _refresh_lesson_meta(self):
        if self.family is None or self.chapter is None:
            return
        lines = self.groups[self.family][self.chapter]
        records = [self.progress.get(progress_key(line), {}) for line in lines]
        learned = sum(bool(record) for record in records)
        mastered = sum(record.get("test_score", 0) >= 80 for record in records)
        today = datetime.now(timezone.utc).date().isoformat()
        due = sum(bool(record) and record.get("due", "9999") <= today for record in records)
        self.lesson_meta.configure(text=(f"{len(lines)} biến · {learned} đã học · "
                                         f"{mastered} đã thuộc · {due} đến hạn ôn"))

    def _start_learning(self):
        """Start at the next new variation in the current lesson."""
        if self.family is None or self.chapter is None:
            return
        lines = self.groups[self.family][self.chapter]
        target = next((line for line in lines if progress_key(line) not in self.progress), lines[0])
        self._select_variation(target)
        self._toggle_practice()
        self.session_mode = "Học"

    def _select_variation(self, target: OpeningLine):
        if target not in self.filtered:
            self.show_all_variations = True
            self._render_variations()
        index = self.filtered.index(target)
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(index)
        self.listbox.see(index)
        self._choose()

    def _start_review(self):
        """Review a due variation, falling back to the selected one."""
        if self.family is None or self.chapter is None:
            return
        today = datetime.now(timezone.utc).date().isoformat()
        lines = self.groups[self.family][self.chapter]
        target = next((line for line in lines
                       if self.progress.get(progress_key(line), {}).get("due", "9999") <= today),
                      self.line if self.line in lines else lines[0])
        self._select_variation(target)
        self._toggle_practice()

    def _start_drill(self):
        if not self.line:
            return
        if self.knowledge_test:
            self._toggle_test()
        self._toggle_test()
        self.session_mode = "Drill"
        self.status.set("Drill: đi trọn biến không sai nước nào. Không hiện mũi tên.")

    def _start_timed(self):
        if not self.line:
            return
        if self.knowledge_test:
            self._toggle_test()
        self._toggle_test()
        self.session_mode = "Tính giờ"
        self.seconds_remaining = 60
        self.status.set("Tính giờ: hoàn thành biến trong 60 giây. Không hiện mũi tên.")
        self.timer_job = self.after(1000, self._tick_timer)

    def _toggle_all_variations(self):
        self.show_all_variations = not self.show_all_variations
        self._render_variations()

    def _render_variations(self):
        lines = self.groups[self.family][self.chapter]
        self.filtered = lines if self.show_all_variations else featured_variations(lines)
        self.listbox.delete(0, "end")
        for line in self.filtered:
            detail = line.name.partition(":")[2].strip() or "Mốc nhận diện khai cuộc"
            record = self.progress.get(progress_key(line), {})
            state = "Đã học" if record else "Chưa học"
            if record and record.get("due", "9999") <= datetime.now(timezone.utc).date().isoformat():
                state = "Đến hạn ôn"
            self.listbox.insert("end", f"{line.eco}  {detail}  ·  {state}")
        self.study_heading.configure(text=f"{self.chapter} · {len(self.filtered)}/{len(lines)} biến")
        if len(lines) > 5:
            self.all_variations_button.pack(fill="x", pady=(0, 8), before=self.listbox)
        else:
            self.all_variations_button.pack_forget()
        self.all_variations_button.configure(
            text="Thu gọn biến tiêu biểu" if self.show_all_variations else
            f"Xem toàn bộ {len(lines)} biến")
        if self.filtered:
            self.listbox.selection_set(0)
            self._choose()

    def _save_progress(self):
        try:
            self.progress_path.parent.mkdir(parents=True, exist_ok=True)
            self.progress_path.write_text(json.dumps(self.progress, ensure_ascii=False),
                                          encoding="utf-8")
        except OSError:
            pass

    def _remove_progress(self, lines: list[OpeningLine]) -> int:
        keys = {progress_key(line) for line in lines}
        removed = sum(key in self.progress for key in keys)
        for key in keys:
            self.progress.pop(key, None)
        self._save_progress()
        return removed

    def _reset_course_progress(self):
        if self.family is None:
            return
        chapters = self.groups[self.family]
        removed = self._remove_progress([line for lines in chapters.values() for line in lines])
        self.chapter_page = 0
        self._open_chapter(next(iter(chapters)))
        self.status.set(f"Đã xóa tiến độ {removed} biến của {self.family}. Bắt đầu ôn từ bài đầu.")

    def _reset_chapter_progress(self):
        if self.family is None or self.chapter is None:
            return
        removed = self._remove_progress(self.groups[self.family][self.chapter])
        self._open_chapter(self.chapter)
        self.status.set(f"Đã xóa tiến độ {removed} biến của bài {self.chapter}. Bắt đầu ôn lại.")

    def _record_practice(self, line: OpeningLine, test_score: int | None = None):
        key = progress_key(line)
        previous = self.progress.get(key, {})
        count = previous.get("count", 0) + 1
        interval = (1, 3, 7, 14, 30)[min(count - 1, 4)]
        due = (datetime.now(timezone.utc) + timedelta(days=interval)).date().isoformat()
        self.progress[key] = {"count": count, "due": due}
        if test_score is not None:
            self.progress[key]["test_score"] = test_score
        elif "test_score" in previous:
            self.progress[key]["test_score"] = previous["test_score"]
        self._save_progress()
        self._refresh_lesson_meta()
        if line in self.filtered:
            index = self.filtered.index(line)
            detail = line.name.partition(":")[2].strip() or "Mốc nhận diện khai cuộc"
            self.listbox.delete(index)
            self.listbox.insert(index, f"{line.eco}  {detail}  ·  Đã học")
            self.listbox.selection_set(index)
        return due

    def _choose(self, _event=None):
        selection = self.listbox.curselection()
        if not selection:
            return
        self._cancel_reply()
        self._cancel_timer()
        self.line = self.filtered[selection[0]]
        self.ply = 0
        self.selected = None
        self.feedback.set("")
        self.practice = False
        self.knowledge_test = False
        self.session_mode = ""
        self.player_moves_done = 0
        self._update_session_buttons()
        self._render()

    def _back(self):
        if self.knowledge_test:
            return
        if self.line and self.ply:
            self._cancel_reply()
            self.ply -= 1
            self.selected = None
            self._render()
            self._queue_reply()

    def _next(self):
        if self.knowledge_test:
            return
        if self.line and self.ply < len(self.line.sans):
            self._cancel_reply()
            self.ply += 1
            self._play_move_sound()
            self.selected = None
            self._render()
            self._queue_reply()

    def _toggle_practice(self):
        if not self.line:
            return
        if self.knowledge_test:
            self.practice = False
            self.knowledge_test = False
        self._cancel_reply()
        self._cancel_timer()
        self.practice = not self.practice
        self.session_mode = "Luyện" if self.practice else ""
        self.practice_side = self._learner_side()
        self.player_moves_done = 0
        self.ply = 0
        self.selected = None
        self.feedback.set("")
        self._update_session_buttons()
        self._render()
        self._queue_reply()

    def _toggle_test(self):
        if not self.line:
            return
        self._cancel_reply()
        self._cancel_timer()
        if self.knowledge_test:
            self.practice = False
            self.knowledge_test = False
            self.session_mode = ""
        else:
            self.practice = True
            self.knowledge_test = True
            self.session_mode = "Kiểm tra"
            self.practice_side = self._learner_side()
        self.player_moves_done = 0
        self.test_mistakes = 0
        self.ply = 0
        self.selected = None
        self.feedback.set("")
        self._update_session_buttons()
        self._render()
        if self.knowledge_test:
            self.status.set("Kiểm tra: tự nhớ nước đi, không có mũi tên hay lời giải trước. Đạt từ 80%.")
            self._queue_reply()

    def _update_session_buttons(self):
        self.practice_button.configure(text="Dừng luyện" if self.practice and not self.knowledge_test
                                       else "Luyện biến này")
        self.test_button.configure(text="Dừng kiểm tra" if self.knowledge_test else "Kiểm tra kiến thức")
        state = "disabled" if self.knowledge_test else "normal"
        self.back_button.configure(state=state)
        self.next_button.configure(state=state)

    def _press_board(self, event):
        self.drag_start = (event.x, event.y)
        self.drag_moved = False
        self._click_board(event)

    def _drag_board(self, event):
        if self.drag_start is None or self.selected is None or not self.practice:
            return
        if abs(event.x - self.drag_start[0]) + abs(event.y - self.drag_start[1]) < 9:
            return
        self.drag_moved = True
        self.board.delete("drag_piece")
        board = position_at(self.line, self.ply)
        piece = board.piece_at(self.selected)
        if piece is None or piece.color != board.turn:
            return
        self.board.itemconfigure(f"piece_{self.selected}", state="hidden")
        key = ("w" if piece.color else "b") + piece.symbol().upper() + str(self.board_step)
        sprite = self.images.get(key)
        if sprite is not None:
            self.board.create_image(event.x, event.y, image=sprite, tags="drag_piece")
        else:
            self.board.create_text(event.x, event.y, text=piece.symbol(),
                                   font=("Segoe UI Symbol", 28), tags="drag_piece")

    def _release_board(self, event):
        self.board.delete("drag_piece")
        if self.selected is not None:
            self.board.itemconfigure(f"piece_{self.selected}", state="normal")
        if self.drag_moved:
            self._click_board(event)
        self.drag_start = None
        self.drag_moved = False

    def _click_board(self, event):
        if not self.practice or not self.line or self.ply >= len(self.line.sans):
            return
        if guided_move(self.line, self.ply, self.practice_side) is None:
            return
        col, row = int(event.x // self.board_step), int(event.y // self.board_step)
        if not 0 <= col < 8 or not 0 <= row < 8:
            return
        square = square_from_view(col, row, self._black_at_bottom())
        board = position_at(self.line, self.ply)
        expected = board.parse_san(self.line.sans[self.ply])
        if self.selected is None:
            piece = board.piece_at(square)
            if piece and piece.color == board.turn:
                self.selected = square
                self._render()
            return
        piece = board.piece_at(square)
        if piece and piece.color == board.turn:
            self.selected = square
            self._render()
            return
        chosen = chess.Move(self.selected, square, expected.promotion)
        self.selected = None
        if chosen != expected:
            if self.knowledge_test:
                self.test_mistakes += 1
                self.status.set(f"Chưa đúng · {self.test_mistakes} lần sai. Tự nghĩ và thử lại.")
                self.feedback.set(f"SAI NƯỚC · {self.test_mistakes} lần sai. Hãy tự tìm nước đúng rồi thử lại.")
            else:
                self.status.set("Nước này chưa thuộc biến đang học. Hãy thử lại hoặc bấm Tiếp để xem đáp án.")
                self.feedback.set(f"SAI BIẾN · Nước đúng trong bài này là {board.san(expected)}. Hãy thử lại.")
            self.feedback_label.configure(fg="#ff927f")
            self._render()
            return
        self.ply += 1
        self.player_moves_done += 1
        self._play_move_sound()
        self.feedback.set(f"ĐÚNG · {board.san(expected)}")
        self.feedback_label.configure(fg="#a8d887")
        if self.ply == len(self.line.sans):
            self._complete_practice()
        else:
            self.status.set(f"Đúng: {board.san(expected)} · {self.ply}/{len(self.line.sans)} nước")
        self._render()
        self._queue_reply()

    def _render(self):
        self.board.delete("all")
        step = self.board_step
        self.board.configure(width=step * 8, height=step * 8)
        board = position_at(self.line, self.ply) if self.line else chess.Board()
        black_bottom = self._black_at_bottom()
        last = board.peek() if board.move_stack else None
        for row in range(8):
            for col in range(8):
                square = square_from_view(col, row, black_bottom)
                x, y = col * step, row * step
                color = PALETTE["light"] if (row + col) % 2 == 0 else PALETTE["dark"]
                if last and square in (last.from_square, last.to_square):
                    color = "#f3c779"
                if square == self.selected:
                    color = "#f6a857"
                self.board.create_rectangle(x, y, x + step, y + step, fill=color, outline="")
                piece = board.piece_at(square)
                if piece:
                    key = ("w" if piece.color else "b") + piece.symbol().upper() + str(step)
                    if key not in self.images:
                        try:
                            with Image.open(self.pieces_dir / f"{key[:2]}.png") as sprite:
                                self.images[key] = ImageTk.PhotoImage(sprite.resize((step, step)))
                        except OSError:
                            self.images[key] = None
                    if self.images[key] is not None:
                        self.board.create_image(x, y, image=self.images[key], anchor="nw",
                                                tags=f"piece_{square}")
                    else:
                        self.board.create_text(x + step / 2, y + step / 2, text=piece.symbol(),
                                               font=("Segoe UI Symbol", step // 2),
                                               tags=f"piece_{square}")
        if self.practice and not self.knowledge_test and self.line:
            hint = guided_move(self.line, self.ply, self.practice_side)
            if hint is not None:
                from_col, from_row = view_cell(hint.from_square, black_bottom)
                to_col, to_row = view_cell(hint.to_square, black_bottom)
                x1, y1 = from_col * step + step / 2, from_row * step + step / 2
                x2, y2 = to_col * step + step / 2, to_row * step + step / 2
                piece = board.piece_at(hint.from_square)
                points = ([x1, y1, x1, y2, x2, y2]
                          if piece and piece.piece_type == chess.KNIGHT else
                          [x1, y1, x2, y2])
                self.board.create_line(*points, fill="#f5b529", width=7,
                                       arrow=tk.LAST, arrowshape=(19, 22, 10),
                                       capstyle="round", joinstyle="round",
                                       tags="guide_arrow")
        message = ("Kiểm tra kiến thức: hãy tự tìm nước tiếp theo trong biến đã học. "
                   "Bên kia sẽ đáp theo biến. Không hiện lời giải cho đến khi kết thúc."
                   if self.knowledge_test else
                   lesson_for(self.line, self.ply) if self.line else
                   "Chọn một khai cuộc ở danh sách bên trái.")
        self.lesson.configure(state="normal")
        self.lesson.delete("1.0", "end")
        self.lesson.insert("1.0", message)
        self.lesson.configure(state="disabled")

    def destroy(self):
        self._cancel_reply()
        self._cancel_timer()
        super().destroy()


def show_opening_school(parent: tk.Misc, data_dir: Path, pieces_dir: Path):
    return OpeningSchool(parent, data_dir, pieces_dir)
