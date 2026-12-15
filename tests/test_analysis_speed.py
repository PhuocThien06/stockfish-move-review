import unittest
from unittest.mock import Mock, patch

import chess
import chess.engine

from analysis_core import analyze_position, assess_move


class AnalysisSpeedTests(unittest.TestCase):
    def test_provisional_blunder_does_not_block_on_long_recheck(self):
        board = chess.Board()
        move = board.parse_san("a3")
        with patch("analysis_core._assess_move_once", return_value={"category": "blunder"}) as search:
            assess_move(Mock(), board, move, 0.2, recheck_severe=False)
        search.assert_called_once()

    def test_live_analysis_reuses_reply_from_played_move_search(self):
        before = chess.Board()
        played = before.parse_san("e4")
        current = before.copy(stack=True)
        current.push(played)
        reply = current.parse_san("e5")
        score = chess.engine.PovScore(chess.engine.Cp(25), chess.WHITE)
        assessment = {
            "category": "good", "white_score": score.pov(chess.WHITE), "white_ep": 0.52,
            "best_prior": "d4", "ep_loss": 0.02, "mate": False,
            "cp_loss": 20, "played_pv": [played, reply],
        }
        engine = Mock()
        with patch("analysis_core.assess_move", return_value=assessment):
            result = analyze_position(engine, before, played, current, True, 5.0,
                                      reuse_played_line=True)
        engine.analyse.assert_not_called()
        self.assertEqual(reply, result["next_best_move"])
        self.assertEqual(1, len(result["lines"]))

    def test_full_analysis_of_initial_position_searches_once(self):
        board = chess.Board()
        move = board.parse_san("e4")
        score = chess.engine.PovScore(chess.engine.Cp(20), chess.WHITE)
        engine = Mock()
        engine.analyse.return_value = [{"score": score, "pv": [move]}]
        result = analyze_position(engine, None, None, board, True, 5.0)
        engine.analyse.assert_called_once()
        self.assertEqual(move, result["next_best_move"])


if __name__ == "__main__":
    unittest.main()
