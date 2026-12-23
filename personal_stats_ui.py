"""Standalone, nonblocking personal statistics window."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from collections import Counter, defaultdict
from pathlib import Path
from tkinter import ttk

from personal_stats import (analyze_history_batch, collect_engine_stats,
                            collect_stats, history_dir, score_percent, sync_history)


def show_personal_stats(root: tk.Misc, data_dir: Path, username: str,
                        open_game=None, engine_path: str = "") -> None:
    popup = tk.Toplevel(root)
    popup.title(f"Thống kê cá nhân · {username}")
    popup.geometry("1060x760")
    popup.minsize(720, 520)
    popup.configure(bg="#302e2b")
    events: queue.Queue = queue.Queue()
    cancel = threading.Event()
    status = tk.StringVar(value="Đang đọc lịch sử đã lưu…")
    header = ttk.Frame(popup, padding=16)
    header.pack(fill="x")
    ttk.Label(header, text="THỐNG KÊ CÁ NHÂN", font=("Segoe UI", 18, "bold"),
              foreground="#d5a36b").pack(side="left")
    ttk.Label(header, text=username, style="Muted.TLabel").pack(side="left", padx=14)
    refresh = ttk.Button(header, text="Đồng bộ toàn bộ lịch sử", style="Accent.TButton")
    refresh.pack(side="right")
    filters = ttk.Frame(popup, padding=(16, 2))
    filters.pack(fill="x")
    ttk.Label(filters, text="Nhịp cờ:").pack(side="left")
    control_var = tk.StringVar(value="Tất cả")
    control_box = ttk.Combobox(filters, textvariable=control_var, state="readonly",
                               values=("Tất cả", "Bullet", "Blitz", "Rapid", "Daily/Classical"), width=17)
    control_box.pack(side="left", padx=(8, 16))
    analyze_button = ttk.Button(filters, text="Phân tích thêm 5 ván bằng Stockfish",
                                style="Accent.TButton")
    analyze_button.pack(side="left")
    ttk.Label(popup, textvariable=status, padding=(16, 4)).pack(anchor="w")
    palette = {"page": "#302e2b", "card": "#252421", "tile": "#3d3932",
               "text": "#f4eee4", "muted": "#b7ada1", "accent": "#f0ae66",
               "green": "#b9dc86", "red": "#f18f79", "blue": "#8fc9df"}
    style = ttk.Style(popup)
    style.configure("Stats.TNotebook", background=palette["page"], borderwidth=0)
    style.configure("Stats.TNotebook.Tab", background="#3c3832", foreground=palette["text"],
                    padding=(18, 10), font=("Segoe UI Semibold", 10))
    style.map("Stats.TNotebook.Tab",
              background=[("selected", palette["accent"]), ("active", "#514233")],
              foreground=[("selected", "#211c16")])
    tabs = ttk.Notebook(popup, style="Stats.TNotebook")
    tabs.pack(fill="both", expand=True, padx=16, pady=(8, 16))
    reports = {}
    metric_rows = {}
    for name in ("Tổng quan", "Khai cuộc", "Phân tích", "Khoảnh khắc"):
        panel = tk.Frame(tabs, bg=palette["page"], padx=4, pady=4)
        tabs.add(panel, text=f"  {name}  ")
        metric_row = tk.Frame(panel, bg=palette["page"])
        metric_row.pack(fill="x", pady=(3, 10))
        metric_rows[name] = metric_row
        body = tk.Frame(panel, bg=palette["page"])
        body.pack(fill="both", expand=True)
        report = tk.Text(body, wrap="word", bg=palette["card"], fg=palette["text"],
                         insertbackground=palette["text"], selectbackground="#755538",
                         font=("Segoe UI", 11), borderwidth=0, padx=24, pady=18,
                         spacing2=4)
        scrollbar = ttk.Scrollbar(body, command=report.yview)
        report.configure(yscrollcommand=scrollbar.set)
        report.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        report.tag_configure("title", foreground=palette["accent"],
                             font=("Segoe UI Semibold", 14), spacing1=18, spacing3=7)
        report.tag_configure("hero", foreground=palette["text"],
                             font=("Segoe UI Semibold", 18), spacing1=8, spacing3=8)
        report.tag_configure("muted", foreground=palette["muted"])
        report.tag_configure("good", foreground=palette["green"])
        report.tag_configure("bad", foreground=palette["red"])
        report.tag_configure("link", foreground=palette["accent"], underline=True)
        report.configure(state="disabled")
        reports[name] = report
    active_report = reports["Tổng quan"]

    def cards(tab: str, items: list[tuple[str, str, str, str]]) -> None:
        """Show four prominent, glanceable figures above each detail report."""
        row = metric_rows[tab]
        for child in row.winfo_children():
            child.destroy()
        for column, (label, value, note, tone) in enumerate(items[:4]):
            row.grid_columnconfigure(column, weight=1, uniform="stats")
            tile = tk.Frame(row, bg=palette["tile"], padx=14, pady=11)
            tile.grid(row=0, column=column, sticky="nsew",
                      padx=(0, 8) if column < min(len(items), 4) - 1 else 0)
            tk.Label(tile, text=label.upper(), bg=palette["tile"], fg=palette["muted"],
                     font=("Segoe UI Semibold", 9), anchor="w").pack(fill="x")
            tk.Label(tile, text=value, bg=palette["tile"], fg=palette.get(tone, palette["text"]),
                     font=("Segoe UI Semibold", 22), anchor="w").pack(fill="x", pady=(3, 0))
            tk.Label(tile, text=note, bg=palette["tile"], fg=palette["muted"],
                     font=("Segoe UI", 9), anchor="w", justify="left",
                     wraplength=155).pack(fill="x")
    def grouped(records: list[dict], key: str) -> dict:
        groups = defaultdict(Counter)
        for item in records:
            groups[item[key]][item["outcome"]] += 1
        return {name: dict(counts) for name, counts in groups.items()}

    def line(content: str, tag: str | None = None) -> None:
        active_report.insert("end", content + "\n", tag)

    def render(data: dict) -> None:
        nonlocal active_report
        for pane in reports.values():
            pane.configure(state="normal")
            pane.delete("1.0", "end")
        active_report = reports["Tổng quan"]
        control = control_var.get()
        selected = [item for item in data["records"]
                    if control == "Tất cả" or item["control"] == control]
        total = dict(Counter(item["outcome"] for item in selected))
        count = sum(total.values())
        line(f"{count} ván · {control}", "hero")
        line(f"{total.get('Thắng', 0)} thắng  ·  {total.get('Hòa', 0)} hòa  ·  {total.get('Thua', 0)} thua")
        line(f"Điểm đạt được: {score_percent(total):.1f}%  ·  Trung bình {data['average_moves']:.1f} lượt/ván", "good")
        line(f"Nguồn: {data['files']} PGN lịch sử đã lưu; {data['failed']} tệp không đọc được.", "muted")
        line("Điểm đạt được = (thắng + ½ hòa) / số ván, không phải độ chính xác của nước đi.", "muted")
        if count == 0:
            line("Bấm ‘Đồng bộ toàn bộ lịch sử’ để tải các ván đã kết thúc từ tài khoản Chess.com.", "good")
        rated = [item["rating"] for item in selected if item["rating"]]
        if rated:
            line(f"Elo cao nhất ghi trong PGN: {max(rated)}")
        won_rated = [item for item in selected if item["outcome"] == "Thắng"
                     and item["opponent_rating"]]
        if won_rated:
            strongest_win = max(won_rated, key=lambda item: item["opponent_rating"])
            line(f"Đối thủ Elo cao nhất bạn từng thắng: {strongest_win['opponent_rating']}")
        rated_games = [item for item in selected if item["rating"] and item["opponent_rating"]]
        expected = [1 / (1 + 10 ** ((item["opponent_rating"] - item["rating"]) / 400))
                    for item in rated_games]
        if expected:
            actual = sum(1 if item["outcome"] == "Thắng" else
                         0.5 if item["outcome"] == "Hòa" else 0
                         for item in rated_games) / len(rated_games)
            line(f"Kỳ vọng Elo trung bình: {100 * sum(expected) / len(expected):.1f}% "
                 f"· thực tế {100 * actual:.1f}% trên {len(expected)} ván.", "muted")
            line("Đây là đối chiếu kết quả với Elo đối thủ, không phải xếp hạng "
                 "Chiến thuật/Chiến lược so với nhóm cùng Elo.", "muted")
        cards("Tổng quan", [
            ("Ván đã lưu", str(count), control, "accent"),
            ("Điểm đạt", f"{score_percent(total):.1f}%" if count else "—",
             "Thắng + ½ hòa", "green"),
            ("Thắng", str(total.get("Thắng", 0)),
             f"{total.get('Hòa', 0)} hòa · {total.get('Thua', 0)} thua", "blue"),
            ("Elo cao nhất", str(max(rated)) if rated else "—", "Trong PGN", "text"),
        ])

        def section(title: str, groups: dict, limit: int = 20) -> None:
            line(title, "title")
            if not groups:
                line("Chưa có dữ liệu phù hợp.", "muted")
                return
            ordered = sorted(groups.items(), key=lambda item: (-sum(item[1].values()), item[0]))
            for name, values in ordered[:limit]:
                n = sum(values.values())
                line(f"{name}  ·  {n} ván  ·  {score_percent(values):.1f}% điểm  "
                     f"({values.get('Thắng', 0)}–{values.get('Hòa', 0)}–{values.get('Thua', 0)})")
            if len(ordered) > limit:
                line(f"Còn {len(ordered) - limit} mục khác.", "muted")

        section("THÀNH TÍCH THEO MÀU QUÂN", grouped(selected, "side"))
        section("THEO NHỊP CỜ", grouped(selected, "control"))
        line("ELO VÀ ĐỐI THỦ THEO NHỊP CỜ", "title")
        for control_name, values in data.get("ratings", {}).items():
            if control != "Tất cả" and control_name != control:
                continue
            opponent = data.get("opponent_ratings", {}).get(control_name, "—")
            line(f"{control_name}: Elo gần nhất {values['latest']} · đỉnh {values['peak']} · "
                 f"Elo đối thủ trung bình {opponent}")
        active_report = reports["Khai cuộc"]
        line("Thư viện khai cuộc của bạn", "hero")
        line("Bấm tên biến để xem các ván đã chơi. Điểm là kết quả ván, không phải đánh giá engine.", "muted")
        openings = grouped(selected, "family")
        variations_group = grouped(selected, "opening")
        most_played = max(openings.items(), key=lambda item: sum(item[1].values()), default=None)
        book_depth = ([item["book_moves"] for item in selected if item["book_moves"] is not None])
        cards("Khai cuộc", [
            ("Khai cuộc", str(len(openings)), "Họ khai cuộc", "accent"),
            ("Biến đã chơi", str(len(variations_group)), "Trong PGN", "blue"),
            ("Sách trung bình", f"{sum(book_depth) / len(book_depth):.1f}" if book_depth else "—",
             "Nước của bạn", "green"),
            ("Chơi nhiều nhất", str(sum(most_played[1].values())) if most_played else "—",
             most_played[0][:24] if most_played else "Chưa có", "text"),
        ])
        section("KHAI CUỘC CHƠI NHIỀU NHẤT", openings)
        opening_samples = [(name, values) for name, values in openings.items()
                           if sum(values.values()) >= 5 and name != "Không rõ khai cuộc"]
        if opening_samples:
            strongest = max(opening_samples, key=lambda item: score_percent(item[1]))
            weakest = min(opening_samples, key=lambda item: score_percent(item[1]))
            line("GỢI Ý ÔN TẬP · ÍT NHẤT 5 VÁN", "title")
            line(f"Kết quả tốt nhất: {strongest[0]} · {score_percent(strongest[1]):.1f}% điểm")
            line(f"Cần xem lại: {weakest[0]} · {score_percent(weakest[1]):.1f}% điểm")
            line("Đây là kết quả ván đấu, chưa chứng minh khai cuộc là nguyên nhân.", "muted")
        line("CÁC BIẾN KHAI CUỘC · BẤM ĐỂ XEM VÁN", "title")
        variations = sorted(variations_group.items(),
                            key=lambda item: -sum(item[1].values()))
        for index, (name, values) in enumerate(variations[:30]):
            n = sum(values.values())
            family = next((record["family"] for record in selected
                           if record["opening"] == name), name)
            depth_samples = [item["book_moves"] for item in selected if item["opening"] == name]
            depth = sum(depth_samples) / len(depth_samples) if depth_samples else 0
            tag = f"variation_{index}"
            line(f"{name} · {n} ván · {score_percent(values):.1f}% điểm "
                 f"· {depth:.1f} nước của bạn trong kho khai cuộc", tag)
            active_report.tag_configure(tag, foreground=palette["accent"], underline=True)
            active_report.tag_bind(tag, "<Button-1>",
                            lambda _event, selected_name=name: show_games(data, selected_name))
        active_report = reports["Tổng quan"]
        section("THEO THÁNG", grouped(selected, "date"), limit=36)
        active_report = reports["Khoảnh khắc"]
        line("Những ván đáng xem lại", "hero")
        line("BRILLIANT ĐÃ ĐÁNH DẤU TRONG PGN", "title")
        brilliant_games = [item for item in selected if item["brilliant"]]
        line(f"{sum(game['brilliant'] for game in brilliant_games)} nước trong "
             f"{len(brilliant_games)} ván có ký hiệu !!.")
        if brilliant_games:
            line("Bấm để mở danh sách ván có Brilliant được đánh dấu", "brilliant_link")
            active_report.tag_configure("brilliant_link", foreground=palette["accent"], underline=True)
            active_report.tag_bind("brilliant_link", "<Button-1>",
                            lambda _event: show_games(data, brilliant_only=True))
        line("Con số chỉ gồm các nước mà PGN nguồn đã gắn ký hiệu; "
             "chưa phải kết quả rà soát mọi nước bằng Stockfish.", "muted")
        engine_data = collect_engine_stats(history_dir(data_dir, username), username, control)
        phase_items = []
        for label, phase in (("Khai cuộc", "Khai cuộc"), ("Chiến thuật*", "Nước bắt/chiếu"),
                             ("Chiến lược*", "Trung cuộc khác"), ("Tàn cuộc", "Tàn cuộc")):
            values = engine_data["phases"].get(phase)
            phase_items.append((label, f"{values['accuracy']:.1f}" if values else "—",
                                f"{values['count']} nước · /100" if values else "Chưa phân tích",
                                "green" if values and values["accuracy"] >= 85 else
                                "accent" if values else "muted"))
        cards("Phân tích", phase_items)
        active_report = reports["Khoảnh khắc"]
        found_brilliant = engine_data["brilliant_moves"]
        line("BRILLIANT DO STOCKFISH ƯỚC LƯỢNG", "title")
        line(f"{len(found_brilliant)} nước trong {engine_data['games']} ván đã phân tích.")
        for index, move in enumerate(found_brilliant[:40]):
            tag = f"engine_brilliant_{index}"
            line(f"{move['game_file']} · nước {move['ply']} {move['san']}", tag)
            active_report.tag_configure(tag, foreground=palette["accent"], underline=True)
            active_report.tag_bind(tag, "<Button-1>",
                                   lambda _event, item=move: open_critical(item))
        active_report = reports["Phân tích"]
        line("Điểm mạnh và điểm cần luyện", "hero")
        line("PHÂN TÍCH BẰNG STOCKFISH · MẪU ĐÃ XỬ LÝ", "title")
        line(f"{engine_data['games']}/{count} ván · {engine_data['moves']} nước của bạn đã phân tích.")
        for phase in ("Khai cuộc", "Nước bắt/chiếu", "Trung cuộc khác", "Tàn cuộc"):
            values = engine_data["phases"].get(phase)
            if values:
                line(f"{phase}: {values['accuracy']:.1f}/100 · {values['count']} nước · "
                     f"{values['errors']} nước kém hiệu quả")
                if values.get("error_types"):
                    labels = {"inaccuracy": "Inaccuracy", "mistake": "Mistake",
                              "miss": "Miss", "blunder": "Blunder"}
                    line("   " + "  ·  ".join(f"{labels[key]} {value}" for key, value in
                                            values["error_types"].items()), "muted")
        line("SO VỚI ĐỐI THỦ GẦN MỨC ELO", "title")
        line(f"Mẫu: {engine_data['peer_games']} ván · {engine_data['peer_moves']} nước đối thủ "
             "có Elo cách bạn tối đa 150 điểm.", "muted")
        for phase in ("Khai cuộc", "Nước bắt/chiếu", "Trung cuộc khác", "Tàn cuộc"):
            own = engine_data["phases"].get(phase)
            peer = engine_data["peer_phases"].get(phase)
            if own and peer:
                delta = own["accuracy"] - peer["accuracy"]
                line(f"{phase}: bạn {own['accuracy']:.1f} · đối thủ {peer['accuracy']:.1f} "
                     f"· chênh {delta:+.1f} ({own['count']}/{peer['count']} nước)",
                     "good" if delta >= 0 else "bad")
        if not engine_data["peer_moves"]:
            line("Chưa đủ dữ liệu đối thủ cùng Elo. Phân tích thêm ván để có đối chiếu.", "muted")
        line("Nhóm ‘Nước bắt/chiếu’ là phép đo gần đúng cho chiến thuật; "
             "‘Trung cuộc khác’ cho chiến lược. Chỉ số tăng độ tin cậy khi phân tích thêm ván.", "muted")
        active_report = reports["Khoảnh khắc"]
        critical = engine_data["critical_moves"]
        issue_counts = Counter(item["category"] for item in critical)
        cards("Khoảnh khắc", [
            ("Brilliant", str(len(found_brilliant)), "Stockfish ước lượng", "green"),
            ("Cần ôn", str(len(critical)), "Trong mẫu đã phân tích", "accent"),
            ("Miss", str(issue_counts["miss"]), "Bỏ lỡ cơ hội", "blue"),
            ("Blunder", str(issue_counts["blunder"]), "Ưu tiên xem lại", "red"),
        ])
        line("NƯỚC ĐI CẦN ÔN · BẤM ĐỂ MỞ VÁN", "title")
        line(f"{len(critical)} nước Inaccuracy, Mistake, Miss hoặc Blunder trong mẫu đã phân tích.")
        for issue, amount in Counter(item.get("issue") or "Khác" for item in critical).most_common():
            line(f"{issue}: {amount} nước")
        for index, move in enumerate(critical[:80]):
            tag = f"critical_{index}"
            line(f"{move['game_file']} · nước {move['ply']} {move['san']} · "
                 f"{move['category'].title()} · {move.get('issue') or move['phase']}", tag)
            active_report.tag_configure(tag, foreground=palette["accent"], underline=True)
            active_report.tag_bind(tag, "<Button-1>",
                                   lambda _event, item=move: open_critical(item))
        if len(critical) > 80:
            line(f"Hiển thị 80/{len(critical)} nước; lọc theo nhịp cờ để thu hẹp.", "muted")
        for pane in reports.values():
            pane.configure(state="disabled")

    def open_critical(item: dict) -> None:
        if open_game is None:
            return
        path = history_dir(data_dir, username) / item["game_file"]
        open_game(path, item["ply"])

    def show_games(data: dict, opening: str | None = None,
                   brilliant_only: bool = False) -> None:
        matches = [item for item in data["records"]
                   if (opening is None or item["opening"] == opening)
                   and (not brilliant_only or item["brilliant"] > 0)
                   and (control_var.get() == "Tất cả" or item["control"] == control_var.get())]
        dialog = tk.Toplevel(popup)
        title = opening or "Brilliant đã đánh dấu"
        dialog.title(f"Các ván · {title}")
        dialog.geometry("650x430")
        ttk.Label(dialog, text=f"{title} · {len(matches)} ván", padding=10).pack(anchor="w")
        listing = tk.Listbox(dialog, bg="#262421", fg="#f3f1ed",
                             selectbackground="#a66e3d", font=("Segoe UI", 10))
        listing.pack(fill="both", expand=True, padx=10, pady=6)
        for item in matches:
            listing.insert("end", f"{item['date']}  ·  {item['side']}  ·  "
                           f"{item['outcome']}  ·  {item['control']}  ·  {item['file']}")

        def open_selected(_event=None) -> None:
            selected = listing.curselection()
            if not selected or open_game is None:
                return
            open_game(history_dir(data_dir, username) / matches[selected[0]]["file"])
            dialog.destroy()

        if open_game is not None:
            ttk.Button(dialog, text="Mở ván trong app", command=open_selected,
                       style="Accent.TButton").pack(pady=(0, 10))
            listing.bind("<Double-Button-1>", open_selected)

    def start(sync: bool = False, analyze: bool = False) -> None:
        if refresh.instate(["disabled"]):
            return
        selected_control = control_var.get()
        refresh.configure(state="disabled")
        analyze_button.configure(state="disabled")
        control_box.configure(state="disabled")
        status.set("Đang đồng bộ lịch sử Chess.com…" if sync else
                   "Stockfish đang phân tích 5 ván tiếp theo…" if analyze else
                   "Đang đọc lịch sử đã lưu…")

        def worker() -> None:
            try:
                directory = history_dir(data_dir, username)
                if sync:
                    result = sync_history(data_dir, username,
                                          progress=lambda i, n, added: events.put(("sync", i, n, added)),
                                          cancel=cancel)
                else:
                    result = None
                if analyze:
                    analyze_history_batch(directory, username, engine_path,
                                          control=selected_control,
                                          progress=lambda i, n, moves: events.put(("analysis", i, n, moves)),
                                          cancel=cancel)
                data = collect_stats(directory, username,
                                     progress=lambda i, n: events.put(("read", i, n)), cancel=cancel)
                events.put(("done", data, result))
            except Exception as exc:
                events.put(("error", str(exc)))

        threading.Thread(target=worker, name="personal-stats", daemon=True).start()

    def poll() -> None:
        if not popup.winfo_exists():
            return
        try:
            while True:
                event = events.get_nowait()
                if event[0] == "sync":
                    status.set(f"Đồng bộ tháng {event[1]}/{event[2]} · thêm {event[3]} ván…")
                elif event[0] == "read":
                    status.set(f"Đọc PGN {event[1]}/{event[2]}…")
                elif event[0] == "analysis":
                    status.set(f"Stockfish: {event[1]}/{event[2]} ván hoàn tất · "
                               f"{event[3]} nước của ván hiện tại…")
                elif event[0] == "done":
                    data, result = event[1:]
                    render(data)
                    status.set((f"Đã thêm {result['created']} ván. " if result else "")
                               + f"Thống kê từ {sum(data['totals'].values())} ván.")
                    refresh.configure(state="normal")
                    analyze_button.configure(state="normal")
                    control_box.configure(state="readonly")
                elif event[0] == "error":
                    status.set(f"Không đọc được lịch sử: {event[1]}")
                    refresh.configure(state="normal")
                    analyze_button.configure(state="normal")
                    control_box.configure(state="readonly")
        except queue.Empty:
            pass
        popup.after(100, poll)

    refresh.configure(command=lambda: start(True))
    analyze_button.configure(command=lambda: start(analyze=True))
    control_box.bind("<<ComboboxSelected>>", lambda _event: start())
    popup.protocol("WM_DELETE_WINDOW", lambda: (cancel.set(), popup.destroy()))
    start(False)
    poll()
