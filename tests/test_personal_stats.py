import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from personal_stats import collect_stats, history_dir, score_percent, sync_history


PGN = '''[Event "Live Chess"]
[Date "2026.12.01"]
[White "Tester"]
[Black "Opponent"]
[Result "1-0"]
[TimeControl "600+0"]
[Opening "Italian Game"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 1-0
'''


class PersonalStatsTests(unittest.TestCase):
    def test_aggregate_player_results_and_samples(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = history_dir(Path(temp), "Tester")
            directory.mkdir(parents=True)
            (directory / "one.pgn").write_text(PGN, encoding="utf-8")
            (directory / "two.pgn").write_text(
                PGN.replace('[White "Tester"]', '[White "Opponent"]')
                   .replace('[Black "Opponent"]', '[Black "Tester"]')
                   .replace('[Result "1-0"]', '[Result "0-1"]')
                   .replace('600+0', '180+0'), encoding="utf-8")
            data = collect_stats(directory, "Tester")
            self.assertEqual(data["totals"], {"Thắng": 2})
            self.assertEqual(data["by_side"]["Đen"]["Thắng"], 1)
            self.assertEqual(data["by_control"]["Rapid"]["Thắng"], 1)
            self.assertEqual(data["by_control"]["Blitz"]["Thắng"], 1)
            self.assertEqual(data["average_moves"], 3)
            self.assertEqual(score_percent(data["totals"]), 100)

    def test_sync_history_is_incremental_and_keeps_games(self):
        with tempfile.TemporaryDirectory() as temp:
            old_month = "2025/01"
            archive = f"https://api.chess.com/pub/player/tester/games/{old_month}"
            def get_json(url):
                if url.endswith("/archives"):
                    return {"archives": [archive]}
                return {"games": [{"rules": "chess", "end_time": 1736000000,
                                   "uuid": "one", "pgn": PGN}]}
            with patch("personal_stats._get_json", side_effect=get_json) as fetch:
                first = sync_history(Path(temp), "Tester")
                second = sync_history(Path(temp), "Tester")
            self.assertEqual(first["created"], 1)
            self.assertEqual(second["created"], 0)
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(len(list(history_dir(Path(temp), "Tester").glob("*.pgn"))), 1)


if __name__ == "__main__":
    unittest.main()
