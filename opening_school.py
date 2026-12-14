"""Offline opening library and guided practice for the desktop app."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
import json
import re
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import ttk

import chess
from PIL import Image, ImageTk

from opening_guide import SOURCE_DIR, _reason, get_opening_guide


MOVE_NUMBER = re.compile(r"\d+\.(?:\.\.)?")
PALETTE = {"bg": "#f7efe3", "panel": "#fffaf2", "ink": "#30251d",
           "muted": "#796b5d", "orange": "#cc712f", "orange_soft": "#f8dfc5",
           "light": "#f0d9b5", "dark": "#b58863", "green": "#6f9b4d"}


@dataclass(frozen=True)
class OpeningLine:
    eco: str
    name: str
    sans: tuple[str, ...]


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


def lesson_for(line: OpeningLine, ply: int) -> str:
    if ply == 0:
        return (f"{line.eco} · {line.name}\n\n"
                "Bấm Tiếp để xem từng nước. Chọn Luyện để tự đi các nước trên bàn; "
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
        self.geometry("1170x760")
        self.minsize(900, 620)
        self.lines = load_lines()
        self.filtered: list[OpeningLine] = []
        self.line: OpeningLine | None = None
        self.ply = 0
        self.selected: int | None = None
        self.practice = False
        self.pieces_dir = pieces_dir
        self.images: dict[str, ImageTk.PhotoImage] = {}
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
        self.query = tk.StringVar()
        self.eco_var = tk.StringVar(value="Tất cả")
        self.status = tk.StringVar(value=f"{len(self.lines):,} biến từ danh mục Lichess · chọn một biến để học")
        self._build()
        self.query.trace_add("write", lambda *_: self._filter())
        self.eco_var.trace_add("write", lambda *_: self._filter())
        self._filter()

    def _label(self, parent, text, *, size=10, bold=False, color="ink"):
        return tk.Label(parent, text=text, bg=PALETTE["panel"], fg=PALETTE[color],
                        font=("Segoe UI", size, "bold" if bold else "normal"),
                        anchor="w", justify="left")

    def _button(self, parent, text, command, accent=False):
        return tk.Button(parent, text=text, command=command, relief="flat", bd=0,
                         bg=PALETTE["orange"] if accent else PALETTE["orange_soft"],
                         fg="white" if accent else PALETTE["ink"],
                         activebackground="#a9531e" if accent else "#f3cda8",
                         font=("Segoe UI", 10, "bold"), padx=14, pady=8)

    def _build(self):
        header = tk.Frame(self, bg=PALETTE["bg"], padx=20, pady=16)
        header.pack(fill="x")
        tk.Label(header, text="KHÁM PHÁ KHAI CUỘC", bg=PALETTE["bg"],
                 fg=PALETTE["orange"], font=("Segoe UI", 21, "bold")).pack(anchor="w")
        tk.Label(header, text="Tìm một biến, xem từng nước và tự luyện trên bàn cờ.",
                 bg=PALETTE["bg"], fg=PALETTE["muted"], font=("Segoe UI", 10)).pack(anchor="w")
        body = tk.Frame(self, bg=PALETTE["bg"], padx=16)
        body.pack(fill="both", expand=True)
        sidebar = tk.Frame(body, bg=PALETTE["panel"], padx=12, pady=12, width=330)
        sidebar.pack(side="left", fill="y", padx=(0, 12))
        sidebar.pack_propagate(False)
        self._label(sidebar, "TÌM VÀ LỌC BIẾN", bold=True, color="orange").pack(fill="x")
        tk.Entry(sidebar, textvariable=self.query, font=("Segoe UI", 11),
                 bg="white", fg=PALETTE["ink"], relief="solid", bd=1).pack(fill="x", pady=(8, 6))
        ttk.Combobox(sidebar, textvariable=self.eco_var,
                     values=("Tất cả", "A", "B", "C", "D", "E"),
                     state="readonly", width=10).pack(anchor="w", pady=(0, 8))
        self.listbox = tk.Listbox(sidebar, bg="#fffdf8", fg=PALETTE["ink"],
                                  selectbackground=PALETTE["orange"], selectforeground="white",
                                  relief="flat", font=("Segoe UI", 10), activestyle="none")
        self.listbox.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(sidebar, command=self.listbox.yview)
        scrollbar.pack(side="right", fill="y")
        self.listbox.configure(yscrollcommand=scrollbar.set)
        self.listbox.bind("<<ListboxSelect>>", self._choose)
        content = tk.Frame(body, bg=PALETTE["panel"], padx=16, pady=12)
        content.pack(side="left", fill="both", expand=True)
        self._label(content, "CÁCH BẠN MUỐN HỌC", bold=True, color="orange").pack(anchor="w")
        profile = tk.Frame(content, bg=PALETTE["panel"])
        profile.pack(fill="x", pady=(6, 12))
        self._label(profile, "Phong cách:").pack(side="left")
        ttk.Combobox(profile, textvariable=self.style_var,
                     values=("Linh hoạt", "Tấn công", "Chắc chắn"),
                     state="readonly", width=14).pack(side="left", padx=(6, 20))
        self._label(profile, "Học bên:").pack(side="left")
        ttk.Combobox(profile, textvariable=self.side_var,
                     values=("Cả hai", "Trắng", "Đen"),
                     state="readonly", width=11).pack(side="left", padx=6)
        self._button(profile, "Tìm lối chơi", self._quiz).pack(side="right")
        self.style_var.trace_add("write", lambda *_: self._save_profile())
        self.side_var.trace_add("write", lambda *_: self._save_profile())
        self.board = tk.Canvas(content, width=480, height=480, highlightthickness=0)
        self.board.pack(anchor="center")
        self.board.bind("<Button-1>", self._click_board)
        actions = tk.Frame(content, bg=PALETTE["panel"])
        actions.pack(fill="x", pady=(12, 8))
        self._button(actions, "‹ Trước", self._back).pack(side="left")
        self._button(actions, "Tiếp ›", self._next).pack(side="left", padx=7)
        self.practice_button = self._button(actions, "Luyện biến này", self._toggle_practice, True)
        self.practice_button.pack(side="left")
        self._label(content, "LỜI GIẢNG THEO TỪNG NƯỚC", bold=True, color="orange").pack(anchor="w")
        self.lesson = tk.Text(content, height=6, wrap="word", relief="flat", bd=0,
                              bg=PALETTE["panel"], fg=PALETTE["ink"],
                              font=("Segoe UI", 10), state="disabled")
        self.lesson.pack(fill="both", expand=True)
        tk.Label(self, textvariable=self.status, bg=PALETTE["bg"], fg=PALETTE["muted"],
                 anchor="w", padx=20, pady=8, font=("Segoe UI", 9)).pack(fill="x")
        self._render()

    def _save_profile(self):
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            self.settings_path.write_text(json.dumps({"style": self.style_var.get(),
                                                      "side": self.side_var.get()}, ensure_ascii=False),
                                          encoding="utf-8")
        except OSError:
            pass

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
        self.filtered = [line for line in self.lines
                         if (eco == "Tất cả" or line.eco.startswith(eco))
                         and (not query or query in f"{line.eco} {line.name}".casefold())]
        self.listbox.delete(0, "end")
        for line in self.filtered:
            self.listbox.insert("end", f"{line.eco}  {line.name}")
        self.status.set(f"{len(self.filtered):,} / {len(self.lines):,} biến · "
                        f"đã luyện {len(self.progress):,} · dữ liệu Lichess CC0")

    def _record_practice(self, line: OpeningLine):
        key = f"{line.eco}|{line.name}|{' '.join(line.sans)}"
        previous = self.progress.get(key, {})
        count = previous.get("count", 0) + 1
        interval = (1, 3, 7, 14, 30)[min(count - 1, 4)]
        due = (datetime.now(timezone.utc) + timedelta(days=interval)).date().isoformat()
        self.progress[key] = {"count": count, "due": due}
        try:
            self.progress_path.parent.mkdir(parents=True, exist_ok=True)
            self.progress_path.write_text(json.dumps(self.progress, ensure_ascii=False),
                                          encoding="utf-8")
        except OSError:
            pass
        return due

    def _choose(self, _event=None):
        selection = self.listbox.curselection()
        if not selection:
            return
        self.line = self.filtered[selection[0]]
        self.ply = 0
        self.selected = None
        self.practice = False
        self.practice_button.configure(text="Luyện biến này")
        self._render()

    def _back(self):
        if self.line and self.ply:
            self.ply -= 1
            self.selected = None
            self._render()

    def _next(self):
        if self.line and self.ply < len(self.line.sans):
            self.ply += 1
            self.selected = None
            self._render()

    def _toggle_practice(self):
        if not self.line:
            return
        self.practice = not self.practice
        self.ply = 0
        self.selected = None
        self.practice_button.configure(text="Dừng luyện" if self.practice else "Luyện biến này")
        self._render()

    def _click_board(self, event):
        if not self.practice or not self.line or self.ply >= len(self.line.sans):
            return
        col, row = event.x // 60, event.y // 60
        if not 0 <= col < 8 or not 0 <= row < 8:
            return
        square = chess.square(col, 7 - row)
        board = position_at(self.line, self.ply)
        expected = board.parse_san(self.line.sans[self.ply])
        if self.selected is None:
            piece = board.piece_at(square)
            if piece and piece.color == board.turn:
                self.selected = square
                self._render()
            return
        chosen = chess.Move(self.selected, square, expected.promotion)
        self.selected = None
        if chosen != expected:
            self.status.set("Nước này chưa thuộc biến đang học. Hãy thử lại hoặc bấm Tiếp để xem đáp án.")
            self._render()
            return
        self.ply += 1
        if self.ply < len(self.line.sans):
            response = position_at(self.line, self.ply)
            player_side = self.side_var.get()
            if player_side in ("Trắng", "Đen") and response.turn != (player_side == "Trắng"):
                self.ply += 1
        if self.ply == len(self.line.sans):
            due = self._record_practice(self.line)
            self.status.set(f"Hoàn thành biến! Lần ôn tiếp theo: {due}.")
        else:
            self.status.set(f"Đúng: {board.san(expected)} · {self.ply}/{len(self.line.sans)} nước")
        self._render()

    def _render(self):
        self.board.delete("all")
        board = position_at(self.line, self.ply) if self.line else chess.Board()
        last = board.peek() if board.move_stack else None
        for row in range(8):
            for col in range(8):
                square = chess.square(col, 7 - row)
                x, y = col * 60, row * 60
                color = PALETTE["light"] if (row + col) % 2 == 0 else PALETTE["dark"]
                if last and square in (last.from_square, last.to_square):
                    color = "#f3c779"
                if square == self.selected:
                    color = "#f6a857"
                self.board.create_rectangle(x, y, x + 60, y + 60, fill=color, outline="")
                piece = board.piece_at(square)
                if piece:
                    key = ("w" if piece.color else "b") + piece.symbol().upper()
                    if key not in self.images:
                        try:
                            with Image.open(self.pieces_dir / f"{key}.png") as sprite:
                                self.images[key] = ImageTk.PhotoImage(sprite.resize((60, 60)))
                        except OSError:
                            self.images[key] = None
                    if self.images[key] is not None:
                        self.board.create_image(x, y, image=self.images[key], anchor="nw")
                    else:
                        self.board.create_text(x + 30, y + 30, text=piece.symbol(),
                                               font=("Segoe UI Symbol", 28))
        message = lesson_for(self.line, self.ply) if self.line else "Chọn một khai cuộc ở danh sách bên trái."
        self.lesson.configure(state="normal")
        self.lesson.delete("1.0", "end")
        self.lesson.insert("1.0", message)
        self.lesson.configure(state="disabled")


def show_opening_school(parent: tk.Misc, data_dir: Path, pieces_dir: Path):
    return OpeningSchool(parent, data_dir, pieces_dir)
