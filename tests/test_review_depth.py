import queue
import threading
import unittest
from unittest.mock import Mock

import chess
import chess.engine
import chess.pgn

from stockfish_review import (ChessReviewApp, REVIEW_DEEP_SECONDS,
                              compute_overview, compute_stats)


class ReviewDepthTests(unittest.TestCase):
    def test_quick_overview_is_replaced_by_deep_results(self):
        game = chess.pgn.Game()
        node = game.add_variation(chess.Move.from_uci("e2e4"))
        node.add_variation(chess.Move.from_uci("e7e5"))
        events = queue.Queue()
        limits = []

        def assess(_path, board, _move, seconds, full, _cancel):
            limits.append(seconds)
            return {"category": "good" if seconds < 1 else "best",
                    "white_ep": 0.5, "accuracy": 95.0,
                    "white_score": chess.engine.Cp(0), "best_pv": []}

        session = Mock()
        session.assess.side_effect = assess
        result = compute_overview(game, "unused", events, 7, threading.Event(),
                                  engine_session=session)

        observed = []
        while not events.empty():
            observed.append(events.get_nowait())
        self.assertEqual(["preview", "preview", "preview_done", "deep", "deep"],
                         [event[1] for event in observed])
        self.assertEqual([0.45, 0.45, REVIEW_DEEP_SECONDS, REVIEW_DEEP_SECONDS], limits)
        self.assertEqual([False, False, True, True],
                         [call.args[4] for call in session.assess.call_args_list])
        self.assertTrue(observed[0][4]["provisional"])
        self.assertFalse(observed[-1][4]["provisional"])
        session.close.assert_called_once()
        self.assertEqual(["best", "best"],
                         [assessment["category"] for assessment in result["assessments"]])

    def test_cancelled_review_does_not_start_deep_pass(self):
        game = chess.pgn.Game()
        game.add_variation(chess.Move.from_uci("e2e4"))
        cancel = threading.Event()
        events = queue.Queue()

        def assess(_path, _board, _move, _seconds, _full, _cancel):
            cancel.set()
            return {"category": "good"}

        session = Mock()
        session.assess.side_effect = assess
        result = compute_overview(game, "unused", events, 8, cancel,
                                  engine_session=session)

        self.assertEqual({"cancelled": True}, result)
        self.assertEqual(1, session.assess.call_count)
        session.close.assert_called_once()

    def test_interrupted_search_ends_review_cleanly(self):
        game = chess.pgn.Game()
        game.add_variation(chess.Move.from_uci("e2e4"))
        session = Mock()
        session.assess.side_effect = InterruptedError()

        result = compute_overview(game, "unused", queue.Queue(), 8,
                                  threading.Event(), engine_session=session)

        self.assertEqual({"cancelled": True}, result)
        session.close.assert_called_once()

    def test_deep_result_updates_original_game_during_variation(self):
        app = object.__new__(ChessReviewApp)
        app.overview_events = queue.Queue()
        app.overview_generation = 9
        app.analysis_cache = {}
        app.accuracy_scores = {}
        app.root = Mock()
        app.original_review_state = {
            "overview_assessments": {}, "overview_points": [0.5],
            "best_arrow_cache": {}, "score_cache": {},
        }
        assessment = {"category": "best", "accuracy": 99.0,
                      "white_ep": 0.6, "white_score": chess.engine.Cp(40),
                      "best_pv": [chess.Move.from_uci("e2e4")]}
        app.overview_events.put((9, "deep", 1, 1, assessment,
                                 chess.STARTING_FEN, "e2e4", chess.WHITE))

        app._poll_overview()

        original = app.original_review_state
        self.assertEqual("best", original["overview_assessments"][1]["category"])
        self.assertEqual([0.6], original["overview_points"])
        self.assertEqual(chess.Move.from_uci("e2e4"), original["best_arrow_cache"][0])
        self.assertEqual(0.6, original["score_cache"][1][1])

    def test_advanced_stats_uses_deep_search_and_can_be_interrupted(self):
        game = chess.pgn.Game()
        game.headers["White"] = "Alice"
        game.headers["Black"] = "Bob"
        game.add_variation(chess.Move.from_uci("e2e4"))
        session = Mock()
        session.assess.side_effect = InterruptedError()

        result = compute_stats([game], "Alice", "unused", REVIEW_DEEP_SECONDS,
                               queue.Queue(), threading.Event(), 1, session)

        self.assertEqual({"cancelled": True}, result)
        self.assertTrue(session.assess.call_args.args[4])
        session.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
