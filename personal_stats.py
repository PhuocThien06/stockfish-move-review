"""Personal game history and descriptive statistics from public completed PGNs."""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import chess.pgn
import chess.polyglot

from chesscom_import import API_ROOT, _get_json
from analysis_core import BOOK_POSITIONS, assess_move, configure_engine, open_engine

ANALYSIS_VERSION = 3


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
    by_variation = defaultdict(Counter)
    by_month = defaultdict(Counter)
    ratings = defaultdict(list)
    opponent_ratings = defaultdict(list)
    records = []
    brilliant_games = []
    book_depths = defaultdict(list)
    best_win = None
    peak_rating = None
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
        opening = headers.get("Opening", "").strip()
        if not opening:
            slug = headers.get("ECOUrl", "").rsplit("/", 1)[-1]
            opening = re.sub(r"-\d.*$", "", slug).replace("-", " ").strip()
        opening = opening or headers.get("ECO", "").strip() or "Không rõ khai cuộc"
        family = opening.split(":", 1)[0]
        if family == opening and " " in opening:
            family = " ".join(opening.split()[:2])
        by_opening[family][outcome] += 1
        by_variation[opening][outcome] += 1
        control = _time_control(headers.get("TimeControl", ""))
        try:
            own_rating = int(headers.get("WhiteElo" if side == "Trắng" else "BlackElo", ""))
        except ValueError:
            own_rating = None
        try:
            opponent_rating = int(headers.get("BlackElo" if side == "Trắng" else "WhiteElo", ""))
        except ValueError:
            opponent_rating = None
        if own_rating is not None and own_rating > 0:
            ratings[control].append(own_rating)
            if peak_rating is None or own_rating > peak_rating:
                peak_rating = own_rating
        if opponent_rating is not None and opponent_rating > 0:
            opponent_ratings[control].append(opponent_rating)
            if outcome == "Thắng" and (best_win is None or opponent_rating > best_win[0]):
                best_win = (opponent_rating, headers.get("Black" if side == "Trắng" else "White", ""), path.name)
        date = headers.get("UTCDate", headers.get("Date", ""))[:7].replace(".", "-")
        if re.fullmatch(r"\d{4}-\d{2}", date):
            by_month[date][outcome] += 1
        nodes = list(game.mainline())
        plies.append(len(nodes))
        book_moves = 0
        if BOOK_POSITIONS and game.board().fen() == chess.STARTING_FEN:
            board = game.board()
            for node in nodes:
                if board.turn == (side == "Trắng"):
                    next_board = board.copy(stack=False)
                    next_board.push(node.move)
                    if chess.polyglot.zobrist_hash(next_board) not in BOOK_POSITIONS:
                        break
                    book_moves += 1
                board.push(node.move)
        book_depths[family].append(book_moves)
        brilliant = sum(3 in node.nags for node in nodes if node.turn() != (side == "Trắng"))
        if brilliant:
            brilliant_games.append({"file": path.name, "opening": opening, "count": brilliant})
        records.append({"file": path.name, "opening": opening, "family": family,
                        "outcome": outcome, "side": side, "control": control,
                        "date": date, "rating": own_rating, "opponent_rating": opponent_rating,
                        "book_moves": book_moves, "brilliant": brilliant})
        if progress is not None and index % 100 == 0:
            progress(index, len(files))
    return {
        "username": username, "files": len(files), "failed": failed,
        "totals": dict(totals), "by_side": {k: dict(v) for k, v in by_side.items()},
        "by_control": {k: dict(v) for k, v in by_control.items()},
        "by_opening": {k: dict(v) for k, v in by_opening.items()},
        "by_variation": {k: dict(v) for k, v in by_variation.items()},
        "by_month": {k: dict(v) for k, v in by_month.items()},
        "ratings": {k: {"latest": values[-1], "peak": max(values)}
                    for k, values in ratings.items() if values},
        "opponent_ratings": {k: round(sum(values) / len(values))
                             for k, values in opponent_ratings.items() if values},
        "peak_rating": peak_rating,
        "best_win": best_win,
        "brilliant_games": brilliant_games,
        "book_depths": {k: round(sum(values) / len(values), 1)
                        for k, values in book_depths.items() if values},
        "records": records,
        "average_moves": round(sum(plies) / len(plies) / 2, 1) if plies else 0.0,
    }


def score_percent(counts: dict) -> float:
    total = sum(counts.values())
    return round(100 * (counts.get("Thắng", 0) + counts.get("Hòa", 0) / 2) / total, 1) if total else 0.0


def _analysis_phase(board, move) -> str:
    if board.fullmove_number <= 12:
        return "Khai cuộc"
    if len(board.piece_map()) <= 12:
        return "Tàn cuộc"
    if board.is_capture(move) or board.gives_check(move):
        return "Nước bắt/chiếu"
    return "Trung cuộc khác"


def collect_engine_stats(directory: Path, username: str, control: str = "Tất cả") -> dict:
    """Summarize cached Stockfish reviews; coverage is always reported."""
    cache_dir = directory / "engine_stats"
    rows = []
    peers = []
    analyzed_games = 0
    peer_games = 0
    for path in directory.glob("*.pgn"):
        cache = cache_dir / (path.stem + ".json")
        try:
            payload = json.loads(cache.read_text(encoding="utf-8"))
            if (payload.get("version") != ANALYSIS_VERSION or
                    payload.get("mtime_ns") != path.stat().st_mtime_ns or
                    payload.get("username", "").casefold() != username.casefold()):
                continue
        except (OSError, ValueError, TypeError):
            continue
        if control != "Tất cả" and payload.get("control") != control:
            continue
        analyzed_games += 1
        game_rows = payload.get("rows", [])
        rows.extend({**row, "game_file": path.name} for row in game_rows
                    if row.get("role") == "self")
        close_peers = [row for row in game_rows if row.get("role") == "opponent"
                       and isinstance(row.get("rating"), int)
                       and isinstance(row.get("reference_rating"), int)
                       and abs(row["rating"] - row["reference_rating"]) <= 150]
        if close_peers:
            peer_games += 1
            peers.extend(close_peers)
    groups = defaultdict(list)
    for row in rows:
        groups[row["phase"]].append(row)
    peer_groups = defaultdict(list)
    for row in peers:
        peer_groups[row["phase"]].append(row)
    critical = [row for row in rows if row["category"] in
                ("inaccuracy", "mistake", "miss", "blunder")]
    brilliant = [row for row in rows if row["category"] == "brilliant"]
    return {"games": analyzed_games, "moves": len(rows),
            "brilliant_moves": brilliant,
            "peer_games": peer_games, "peer_moves": len(peers),
            "peer_phases": {phase: {"count": len(sample),
                                    "accuracy": round(sum(item["accuracy"] for item in sample)
                                                      / len(sample), 1)}
                            for phase, sample in peer_groups.items()},
            "critical_moves": critical,
            "phases": {
        phase: {"count": len(sample),
                "accuracy": round(sum(item["accuracy"] for item in sample) / len(sample), 1),
                "errors": sum(item["category"] in ("inaccuracy", "mistake", "miss", "blunder")
                              for item in sample),
                "error_types": dict(Counter(item["category"] for item in sample
                                            if item["category"] in
                                            ("inaccuracy", "mistake", "miss", "blunder")))}
        for phase, sample in groups.items()}}


def analyze_history_batch(directory: Path, username: str, engine_path: str,
                          control: str = "Tất cả", max_games: int = 5,
                          seconds: float = 0.25, progress=None, cancel=None) -> dict:
    """Analyze a resumable batch; one atomic cache file per completed game."""
    cache_dir = directory / "engine_stats"
    cache_dir.mkdir(parents=True, exist_ok=True)
    selected = []
    for path in sorted(directory.glob("*.pgn"), reverse=True):
        cache = cache_dir / (path.stem + ".json")
        if cache.exists():
            try:
                payload = json.loads(cache.read_text(encoding="utf-8"))
                if (payload.get("version") == ANALYSIS_VERSION and
                        payload.get("mtime_ns") == path.stat().st_mtime_ns and
                        payload.get("username", "").casefold() == username.casefold()):
                    continue
            except (OSError, ValueError, TypeError):
                pass
        selected.append(path)
    completed = 0
    if not selected:
        summary = collect_engine_stats(directory, username, control)
        summary["new_games"] = 0
        return summary
    engine = open_engine(engine_path)
    configure_engine(engine, False)
    try:
        for path in selected:
            if completed >= max_games or (cancel is not None and cancel.is_set()):
                break
            try:
                with path.open("r", encoding="utf-8-sig", errors="replace") as stream:
                    game = chess.pgn.read_game(stream)
            except (OSError, ValueError):
                continue
            if game is None:
                continue
            white = game.headers.get("White", "").casefold()
            black = game.headers.get("Black", "").casefold()
            if username.casefold() not in (white, black):
                continue
            game_control = _time_control(game.headers.get("TimeControl", ""))
            if control != "Tất cả" and game_control != control:
                continue
            color = chess.WHITE if white == username.casefold() else chess.BLACK
            try:
                own_rating = int(game.headers.get("WhiteElo" if color else "BlackElo", ""))
                opponent_rating = int(game.headers.get("BlackElo" if color else "WhiteElo", ""))
            except ValueError:
                own_rating = opponent_rating = None
            board = game.board()
            rows = []
            for move in game.mainline_moves():
                if cancel is not None and cancel.is_set():
                    break
                own_move = board.turn == color
                san = board.san(move)
                ply = board.ply() + 1
                result = assess_move(engine, board, move, seconds, recheck_severe=True)
                issue = None
                if result["category"] in ("inaccuracy", "mistake", "miss", "blunder"):
                    best = result.get("best_pv", [])
                    if (result.get("best_mate") is not None
                            and result["best_mate"] > 0
                            and not (result.get("played_mate") is not None
                                     and result["played_mate"] > 0)):
                        issue = "Bỏ lỡ đường chiếu hết"
                    elif best and (board.is_capture(best[0]) or board.gives_check(best[0])):
                        issue = "Bỏ lỡ nước bắt/chiếu"
                    elif board.is_capture(move) or board.gives_check(move):
                        issue = "Đòn bắt/chiếu cần xem lại"
                    else:
                        issue = "Nước vị trí cần xem lại"
                rows.append({"phase": _analysis_phase(board, move),
                             "accuracy": result["accuracy"],
                             "category": result["category"],
                             "issue": issue,
                             "san": san, "ply": ply,
                             "role": "self" if own_move else "opponent",
                             "rating": own_rating if own_move else opponent_rating,
                             "reference_rating": own_rating})
                if progress is not None and len(rows) % 10 == 0:
                    progress(completed, max_games, len(rows))
                board.push(move)
            if cancel is not None and cancel.is_set():
                break
            payload = {"version": ANALYSIS_VERSION, "mtime_ns": path.stat().st_mtime_ns,
                       "username": username, "control": game_control, "rows": rows}
            temporary = (cache_dir / (path.stem + ".tmp"))
            temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            temporary.replace(cache_dir / (path.stem + ".json"))
            completed += 1
            if progress is not None:
                progress(completed, max_games, len(rows))
    finally:
        engine.quit()
    summary = collect_engine_stats(directory, username, control)
    summary["new_games"] = completed
    return summary
