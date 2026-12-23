"""Standalone, nonblocking personal statistics window."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from personal_stats import collect_stats, history_dir, score_percent, sync_history


def show_personal_stats(root: tk.Misc, data_dir: Path, username: str) -> None:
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
    ttk.Label(popup, textvariable=status, padding=(16, 4)).pack(anchor="w")
    report = tk.Text(popup, wrap="word", bg="#262421", fg="#f3f1ed",
                     insertbackground="#f3f1ed", selectbackground="#745a40",
                     font=("Segoe UI", 11), borderwidth=0, padx=20, pady=16)
    report.pack(fill="both", expand=True, padx=16, pady=(4, 16))
    report.tag_configure("title", foreground="#d5a36b", font=("Segoe UI", 13, "bold"), spacing1=14)
    report.tag_configure("muted", foreground="#bab7b1")
    report.tag_configure("good", foreground="#9cc36a")
    report.configure(state="disabled")

    def line(content: str, tag: str | None = None) -> None:
        report.insert("end", content + "\n", tag)

    def render(data: dict) -> None:
        report.configure(state="normal")
        report.delete("1.0", "end")
        total = data["totals"]
        count = sum(total.values())
        line(f"TỔNG QUAN · {count} ván", "title")
        line(f"{total.get('Thắng', 0)} thắng  ·  {total.get('Hòa', 0)} hòa  ·  {total.get('Thua', 0)} thua")
        line(f"Điểm đạt được: {score_percent(total):.1f}%  ·  Trung bình {data['average_moves']:.1f} lượt/ván", "good")
        line(f"Nguồn: {data['files']} PGN lịch sử đã lưu; {data['failed']} tệp không đọc được.", "muted")
        line("Điểm đạt được = (thắng + ½ hòa) / số ván, không phải độ chính xác của nước đi.", "muted")
        if count == 0:
            line("Bấm ‘Đồng bộ toàn bộ lịch sử’ để tải các ván đã kết thúc từ tài khoản Chess.com.", "good")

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

        section("THEO MÀU QUÂN", data["by_side"])
        section("THEO NHỊP CỜ", data["by_control"])
        section("KHAI CUỘC CHƠI NHIỀU NHẤT", data["by_opening"])
        opening_samples = [(name, values) for name, values in data["by_opening"].items()
                           if sum(values.values()) >= 5 and name != "Không rõ khai cuộc"]
        if opening_samples:
            strongest = max(opening_samples, key=lambda item: score_percent(item[1]))
            weakest = min(opening_samples, key=lambda item: score_percent(item[1]))
            line("GỢI Ý ÔN TẬP · ÍT NHẤT 5 VÁN", "title")
            line(f"Kết quả tốt nhất: {strongest[0]} · {score_percent(strongest[1]):.1f}% điểm")
            line(f"Cần xem lại: {weakest[0]} · {score_percent(weakest[1]):.1f}% điểm")
            line("Đây là kết quả ván đấu, chưa chứng minh khai cuộc là nguyên nhân.", "muted")
        section("THEO THÁNG", data["by_month"], limit=36)
        line("Lưu ý: chỉ các ván đã kết thúc công khai của tài khoản này được tính. "
             "Các nhóm chiến thuật, chiến lược và tàn cuộc cần phân tích riêng bằng engine.", "muted")
        report.configure(state="disabled")

    def start(sync: bool) -> None:
        if refresh.instate(["disabled"]):
            return
        refresh.configure(state="disabled")
        status.set("Đang đồng bộ lịch sử Chess.com…" if sync else "Đang đọc lịch sử đã lưu…")

        def worker() -> None:
            try:
                directory = history_dir(data_dir, username)
                if sync:
                    result = sync_history(data_dir, username,
                                          progress=lambda i, n, added: events.put(("sync", i, n, added)),
                                          cancel=cancel)
                else:
                    result = None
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
                elif event[0] == "done":
                    data, result = event[1:]
                    render(data)
                    status.set((f"Đã thêm {result['created']} ván. " if result else "")
                               + f"Thống kê từ {sum(data['totals'].values())} ván.")
                    refresh.configure(state="normal")
                elif event[0] == "error":
                    status.set(f"Không đọc được lịch sử: {event[1]}")
                    refresh.configure(state="normal")
        except queue.Empty:
            pass
        popup.after(100, poll)

    refresh.configure(command=lambda: start(True))
    popup.protocol("WM_DELETE_WINDOW", lambda: (cancel.set(), popup.destroy()))
    start(False)
    poll()
