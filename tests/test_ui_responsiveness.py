"""Navigation stays responsive while Stockfish works in the background."""

import sys
import tempfile
import tkinter as tk
import threading
import time
import unittest
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import chess

import stockfish_review as review
from stockfish_review import ChessReviewApp
from local_store import load_last_username


@unittest.skipUnless(sys.platform == "win32", "The desktop UI is tested on Windows")
class UiResponsivenessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = ChessReviewApp(self.root)
        self.app.user_acted = True
        board = chess.Board()
        self.app.positions = [board.copy(stack=True)]
        self.app.moves = []
        for san in ("e4", "e5", "Nf3"):
            self.app.moves.append(board.push_san(san))
            self.app.positions.append(board.copy(stack=True))
        self.app._fill_moves()

    def tearDown(self) -> None:
        self.app._close()

    def test_close_hides_window_even_if_capture_stop_is_slow(self) -> None:
        release = threading.Event()
        started = threading.Event()

        class SlowStream:
            def close(self):
                started.set()
                release.wait(2)

        self.app.live_stream = SlowStream()
        try:
            began = time.monotonic()
            self.app._close()
            self.assertLess(time.monotonic() - began, 0.5)
            with self.assertRaises(tk.TclError):
                self.root.winfo_exists()
            self.assertTrue(started.wait(1))
        finally:
            release.set()

    def test_rapid_navigation_analyses_only_the_last_position(self) -> None:
        with patch.object(self.app, "_request_analysis") as request:
            self.app._go_to(1)
            self.app._go_to(2)
            self.app._go_to(3)
            self.assertEqual(3, self.app.ply)
            self.assertEqual(0, request.call_count)
            self.root.after(140, self.root.quit)
            self.root.mainloop()
            self.assertEqual(1, request.call_count)

    def test_updating_a_grade_preserves_other_rows_and_selection(self) -> None:
        self.app.move_list.selection_set(1)
        first = self.app.move_list.get(0)
        self.app.analysis_cache[(2, False)] = {"category": "best"}
        self.app._update_move_row(1)
        self.assertEqual(first, self.app.move_list.get(0))
        self.assertIn("Best Move", self.app.move_list.get(1))
        self.assertEqual((1,), self.app.move_list.curselection())

    def test_wheel_scrolls_the_canvas_beneath_the_pointer(self) -> None:
        event = SimpleNamespace(x_root=100, y_root=100, delta=120)
        with patch.object(self.root, "winfo_containing", return_value=self.app.overview_canvas), \
             patch.object(self.app.overview_canvas, "yview", return_value=(.1, .4)), \
             patch.object(self.app.overview_canvas, "yview_scroll") as scroll:
            self.assertEqual("break", self.app._scroll_under_pointer(event))
        scroll.assert_called_once_with(-1, "units")

    def test_coach_panel_and_power_toggle_are_hidden_with_full_analysis_on(self) -> None:
        self.assertTrue(self.app.full)
        self.assertFalse(self.app.coach_idle.winfo_manager())
        self.assertFalse(self.app.coach_button.winfo_manager())
        self.assertFalse(self.app.full_button.winfo_manager())
        self.assertFalse(self.app.coach_overview_label.master.winfo_manager())
        self.assertEqual("both", self.app.review_sidebar.pack_info()["fill"])

    def test_search_name_is_saved_before_a_failed_network_sync(self) -> None:
        scratch = Path(__file__).resolve().parents[1] / "work"
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as temporary:
            games = Path(temporary) / "games"
            self.app.username_var.set("EnergeticCyborg")
            with patch("stockfish_review.GAMES_DIR", games), patch(
                "stockfish_review.sync_recent_games", side_effect=ValueError("offline")
            ):
                self.app._sync_games()
                with self.assertRaises(ValueError):
                    self.app.sync_future.result()
                self.assertEqual("EnergeticCyborg", load_last_username(games))

    def test_board_and_pieces_fit_after_window_moves_between_screen_sizes(self) -> None:
        # CI often has one small virtual display. Exercise the two container
        # sizes directly so the test does not depend on physical monitors.
        with patch.object(self.app.main_container, "winfo_width", return_value=1120), \
             patch.object(self.app.main_container, "winfo_height", return_value=740):
            self.app._fit_board_to_window()
            laptop_square = review.SQUARE
            self.assertEqual(chess.E4, self.app._event_square(SimpleNamespace(
                x=4 * laptop_square + 2, y=4 * laptop_square + 2)))
        with patch.object(self.app.main_container, "winfo_width", return_value=1536), \
             patch.object(self.app.main_container, "winfo_height", return_value=816):
            self.app._fit_board_to_window()
        self.assertGreater(review.SQUARE, laptop_square)
        self.assertEqual(8 * review.SQUARE, int(self.app.board_canvas.cget("width")))
        self.assertEqual(review.SQUARE, self.app.piece_images[("w", "P")].width())
        self.assertEqual(chess.E4, self.app._event_square(SimpleNamespace(
            x=4 * review.SQUARE + 2, y=4 * review.SQUARE + 2)))

    def test_accuracy_updates_for_both_sides_at_each_position(self) -> None:
        self.app.ply = 3
        self.app._remember_accuracy(1, {"accuracy": 99.7})
        self.app._remember_accuracy(2, {"accuracy": 87.4})
        self.assertIn("99.7%", self.app.accuracy_white_var.get())
        self.assertIn("87.4%", self.app.accuracy_black_var.get())
        self.app._remember_accuracy(3, {"accuracy": 90.3})
        self.assertIn("95.0%", self.app.accuracy_white_var.get())
        self.app.ply = 1
        self.app._update_accuracy()
        self.assertIn("99.7%", self.app.accuracy_white_var.get())
        self.assertIn("Đen —", self.app.accuracy_black_var.get())

    def test_fast_moves_queue_missing_accuracy_for_background_analysis(self) -> None:
        self.app.ply = 3
        self.app._remember_accuracy(3, {"accuracy": 99.7})
        pending = Future()
        with patch("stockfish_review.resolve_engine", return_value="stockfish.exe"), patch.object(
            self.app.accuracy_executor, "submit", return_value=pending
        ) as submit:
            self.app._schedule_accuracy_backfill()
        self.assertEqual((self.app.positions[0].fen(), self.app.moves[0].uci()),
                         self.app.accuracy_key)
        self.assertEqual(1, submit.call_count)

    def test_old_game_accuracy_result_is_ignored_after_reset(self) -> None:
        old_key = (self.app.positions[0].fen(), self.app.moves[0].uci())
        completed = Future()
        completed.set_result({"assessment": {"accuracy": 42.3}})
        self.app.accuracy_future = completed
        self.app.accuracy_key = old_key
        self.app.accuracy_future_epoch = self.app.accuracy_epoch
        self.app._reset_accuracy()
        with patch.object(self.app, "_schedule_accuracy_backfill"):
            self.app._poll_accuracy()
        self.assertNotIn(old_key, self.app.accuracy_scores)


if __name__ == "__main__":
    unittest.main()
