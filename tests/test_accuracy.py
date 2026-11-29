"""Accuracy updates independently for both colors as moves are analyzed."""

import unittest

import chess
import chess.engine

from analysis_core import move_accuracy
from stockfish_review import accuracy_summary


class AccuracyTests(unittest.TestCase):
    def test_move_accuracy_uses_engine_loss_and_one_decimal_display_precision(self):
        equal = chess.engine.Cp(0)
        self.assertAlmostEqual(100, move_accuracy(equal, equal), places=1)
        self.assertLess(move_accuracy(equal, chess.engine.Cp(-300)),
                        move_accuracy(equal, chess.engine.Cp(-20)))
        self.assertGreaterEqual(move_accuracy(chess.engine.Mate(3), chess.engine.Cp(-500)), 0)

    def test_running_average_uses_only_moves_up_to_selected_position(self):
        board = chess.Board()
        positions = [board.copy(stack=True)]
        moves = []
        scores = {}
        for san, accuracy in (("e4", 99.7), ("e5", 85.4), ("Nf3", 90.3)):
            move = board.parse_san(san)
            scores[(board.fen(), move.uci())] = accuracy
            moves.append(move)
            board.push(move)
            positions.append(board.copy(stack=True))

        early = accuracy_summary(positions, moves, scores, 2)
        self.assertEqual((99.7, 1, 1), early[chess.WHITE])
        self.assertEqual((85.4, 1, 1), early[chess.BLACK])
        final = accuracy_summary(positions, moves, scores, 3)
        self.assertAlmostEqual(95.0, final[chess.WHITE][0])
        self.assertEqual((85.4, 1, 1), final[chess.BLACK])

    def test_missing_move_is_shown_as_pending_not_zero(self):
        board = chess.Board()
        first = board.parse_san("e4")
        positions = [board.copy(stack=True)]
        board.push(first)
        second = board.parse_san("e5")
        positions.append(board.copy(stack=True))
        board.push(second)
        positions.append(board.copy(stack=True))
        scores = {(positions[1].fen(), second.uci()): 99.7}

        summary = accuracy_summary(positions, [first, second], scores, 2)
        self.assertEqual((None, 0, 1), summary[chess.WHITE])
        self.assertEqual((99.7, 1, 1), summary[chess.BLACK])

    def test_midgame_pgn_starting_with_black_move_credits_black(self):
        board = chess.Board(chess.STARTING_FEN.replace(" w ", " b "))
        before = board.copy(stack=True)
        move = board.parse_san("e5")
        board.push(move)
        scores = {(before.fen(), move.uci()): 99.7}
        summary = accuracy_summary([before, board], [move], scores, 1)
        self.assertEqual((None, 0, 0), summary[chess.WHITE])
        self.assertEqual((99.7, 1, 1), summary[chess.BLACK])


if __name__ == "__main__":
    unittest.main()
