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
    popup.geometry("880x740")
    popup.minsize(620, 480)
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
    report = tk.Text(popup, wrap="word", bg="#262421", fg="#f3f1ed",
                     insertbackground="#f3f1ed", selectbackground="#745a40",
                     font=("Segoe UI", 11), borderwidth=0, padx=20, pady=16)
    report.pack(fill="both", expand=True, padx=16, pady=(4, 16))
    report.tag_configure("title", foreground="#d5a36b", font=("Segoe UI", 13, "bold"), spacing1=14)
    report.tag_configure("muted", foreground="#bab7b1")
    report.tag_configure("good", foreground="#9cc36a")
    report.configure(state="disabled")
    def grouped(records: list[dict], key: str) -> dict:
        groups = defaultdict(Counter)
        for item in records:
            groups[item[key]][item["outcome"]] += 1
        return {name: dict(counts) for name, counts in groups.items()}

    def line(content: str, tag: str | None = None) -> None:
        report.insert("end", content + "\n", tag)

    def render(data: dict) -> None:
        report.configure(state="normal")
        report.delete("1.0", "end")
        control = control_var.get()
        selected = [item for item in data["records"]
                    if control == "Tất cả" or item["control"] == control]
        total = dict(Counter(item["outcome"] for item in selected))
        count = sum(total.values())
        line(f"TỔNG QUAN · {control} · {count} ván", "title")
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

        section("THEO MÀU QUÂN", grouped(selected, "side"))
        section("THEO NHỊP CỜ", grouped(selected, "control"))
        line("ELO VÀ ĐỐI THỦ THEO NHỊP CỜ", "title")
        for control_name, values in data.get("ratings", {}).items():
            if control != "Tất cả" and control_name != control:
                continue
            opponent = data.get("opponent_ratings", {}).get(control_name, "—")
            line(f"{control_name}: Elo gần nhất {values['latest']} · đỉnh {values['peak']} · "
                 f"Elo đối thủ trung bình {opponent}")
        openings = grouped(selected, "family")
        variations_group = grouped(selected, "opening")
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
            depth_samples = [item["book_moves"] for item in selected if item["family"] == family]
            depth = sum(depth_samples) / len(depth_samples) if depth_samples else 0
            tag = f"variation_{index}"
            line(f"{name} · {n} ván · {score_percent(values):.1f}% điểm "
                 f"· {depth:.1f} nước của bạn trong kho khai cuộc", tag)
            report.tag_configure(tag, foreground="#d5a36b", underline=True)
            report.tag_bind(tag, "<Button-1>",
                            lambda _event, selected_name=name: show_games(data, selected_name))
        section("THEO THÁNG", grouped(selected, "date"), limit=36)
        line("BRILLIANT ĐÃ ĐÁNH DẤU TRONG PGN", "title")
        brilliant_games = [item for item in selected if item["brilliant"]]
        line(f"{sum(game['brilliant'] for game in brilliant_games)} nước trong "
             f"{len(brilliant_games)} ván có ký hiệu !!.")
        if brilliant_games:
            line("Bấm để mở danh sách ván có Brilliant được đánh dấu", "brilliant_link")
            report.tag_configure("brilliant_link", foreground="#d5a36b", underline=True)
            report.tag_bind("brilliant_link", "<Button-1>",
                            lambda _event: show_games(data, brilliant_only=True))
        line("Con số chỉ gồm các nước mà PGN nguồn đã gắn ký hiệu; "
             "chưa phải kết quả rà soát mọi nước bằng Stockfish.", "muted")
        engine_data = collect_engine_stats(history_dir(data_dir, username), username, control)
        line("PHÂN TÍCH BẰNG STOCKFISH · MẪU ĐÃ XỬ LÝ", "title")
        line(f"{engine_data['games']}/{count} ván · {engine_data['moves']} nước của bạn đã phân tích.")
        for phase in ("Khai cuộc", "Nước bắt/chiếu", "Trung cuộc khác", "Tàn cuộc"):
            values = engine_data["phases"].get(phase)
            if values:
                line(f"{phase}: {values['accuracy']:.1f}/100 · {values['count']} nước · "
                     f"{values['errors']} nước kém hiệu quả")
        line("Nhóm ‘Nước bắt/chiếu’ là phép đo gần đúng cho chiến thuật; "
             "‘Trung cuộc khác’ cho chiến lược. Chỉ số tăng độ tin cậy khi phân tích thêm ván.", "muted")
        line("Lưu ý: chỉ các ván đã kết thúc công khai của tài khoản này được tính. "
             "Các nhóm chiến thuật, chiến lược và tàn cuộc cần phân tích riêng bằng engine.", "muted")
        report.configure(state="disabled")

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
