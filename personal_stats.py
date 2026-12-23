"""Personal game history and descriptive statistics from public completed PGNs."""

from __future__ import annotations

import hashlib
import io
import json
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import chess.pgn

from chesscom_import import API_ROOT, _get_json


def history_dir(data_dir: Path, username: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_.-]{2,32}", username):
        raise ValueError("Tên tài khoản không hợp lệ.")
    return data_dir / "personal_history" / username.casefold()


def sync_history(data_dir: Path, username: str, progress=None, cancel=None) -> dict:
    """Download public finished standard games; retain old months locally."""
    target = history_dir(data_dir, username)
    target.mkdir(parents=True, exist_ok=True)
    manifest_path = target / "synced_months.json"
    try:
        complete_months = set(json.loads(manifest_path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        complete_months = set()
    archive_url = f"{API_ROOT}/{quote(username, safe='')}/games/archives"
    archives = _get_json(archive_url).get("archives", [])
    if not isinstance(archives, list):
        raise ValueError("Danh sách kho ván không hợp lệ.")
    current_month = datetime.now(timezone.utc).strftime("%Y/%m")
    created = 0
    scanned = 0
    for index, archive in enumerate(archives, 1):
        if cancel is not None and cancel.is_set():
            break
        match = re.search(r"/games/(\d{4}/\d{2})$", str(archive))
        if not match:
            continue
        month = match.group(1)
        if month in complete_months and month != current_month:
            continue
        payload = _get_json(f"{API_ROOT}/{quote(username, safe='')}/games/{month}")
        games = payload.get("games", [])
        if not isinstance(games, list):
            continue
        for game in games:
            if cancel is not None and cancel.is_set():
                break
            if not isinstance(game, dict) or game.get("rules", "chess") != "chess":
                continue
            pgn = game.get("pgn")
            if not isinstance(pgn, str) or not pgn.strip() or not isinstance(game.get("end_time"), int):
                continue
            source = str(game.get("uuid") or game.get("url") or pgn)
            digest = hashlib.sha256(source.encode("utf-8")).hexdigest()[:20]
            file = target / f"{game['end_time']}-{digest}.pgn"
            scanned += 1
            if not file.exists():
                temporary = file.with_suffix(".part")
                temporary.write_text(pgn.rstrip() + "\n", encoding="utf-8")
                temporary.replace(file)
                created += 1
        if cancel is not None and cancel.is_set():
            break
        if month != current_month:
            complete_months.add(month)
            temporary = manifest_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(sorted(complete_months)), encoding="utf-8")
            temporary.replace(manifest_path)
        if progress is not None:
            progress(index, len(archives), created)
        time.sleep(0.25)
    return {"created": created, "scanned": scanned, "total": len(list(target.glob("*.pgn")))}


def _time_control(value: str) -> str:
    try:
        seconds = int(value.split("+", 1)[0])
    except (ValueError, IndexError):
        return "Không rõ"
    if seconds < 180:
        return "Bullet"
    if seconds < 600:
        return "Blitz"
    if seconds < 3600:
        return "Rapid"
    return "Daily/Classical"


def collect_stats(directory: Path, username: str, progress=None, cancel=None) -> dict:
    """Aggregate only the named player's completed games, with explicit sample sizes."""
    files = sorted(directory.glob("*.pgn")) if directory.is_dir() else []
    totals = Counter()
    by_side = defaultdict(Counter)
    by_control = defaultdict(Counter)
    by_opening = defaultdict(Counter)
    by_month = defaultdict(Counter)
    plies = []
    failed = 0
    for index, path in enumerate(files, 1):
        if cancel is not None and cancel.is_set():
            break
        try:
            with path.open("r", encoding="utf-8-sig", errors="replace") as stream:
                game = chess.pgn.read_game(stream)
        except (OSError, ValueError):
            failed += 1
            continue
        if game is None:
            failed += 1
            continue
        headers = game.headers
        white = headers.get("White", "").casefold()
        black = headers.get("Black", "").casefold()
        if username.casefold() not in (white, black):
            continue
        result = headers.get("Result", "*")
        if result not in ("1-0", "0-1", "1/2-1/2"):
            continue
        side = "Trắng" if white == username.casefold() else "Đen"
        outcome = "Hòa" if result == "1/2-1/2" else (
            "Thắng" if (result == "1-0") == (side == "Trắng") else "Thua"
        )
        totals[outcome] += 1
        by_side[side][outcome] += 1
        by_control[_time_control(headers.get("TimeControl", ""))][outcome] += 1
        opening = headers.get("Opening", "").strip() or headers.get("ECO", "").strip() or "Không rõ khai cuộc"
        by_opening[opening][outcome] += 1
        date = headers.get("UTCDate", headers.get("Date", ""))[:7].replace(".", "-")
        if re.fullmatch(r"\d{4}-\d{2}", date):
            by_month[date][outcome] += 1
        plies.append(sum(1 for _ in game.mainline_moves()))
        if progress is not None and index % 100 == 0:
            progress(index, len(files))
    return {
        "username": username, "files": len(files), "failed": failed,
        "totals": dict(totals), "by_side": {k: dict(v) for k, v in by_side.items()},
        "by_control": {k: dict(v) for k, v in by_control.items()},
        "by_opening": {k: dict(v) for k, v in by_opening.items()},
        "by_month": {k: dict(v) for k, v in by_month.items()},
        "average_moves": round(sum(plies) / len(plies) / 2, 1) if plies else 0.0,
    }


def score_percent(counts: dict) -> float:
    total = sum(counts.values())
    return round(100 * (counts.get("Thắng", 0) + counts.get("Hòa", 0) / 2) / total, 1) if total else 0.0
