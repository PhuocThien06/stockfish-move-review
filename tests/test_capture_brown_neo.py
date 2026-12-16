"""A brown Neo board keeps both piece placement and the last-move turn."""

import unittest
from pathlib import Path

import chess
from PIL import Image

from live_capture import _highlighted_squares, infer_turn, recognize_board


class BrownNeoCaptureTests(unittest.TestCase):
    def test_midgame_last_move_sets_black_to_move(self) -> None:
        path = Path(__file__).parent / "fixtures" / "brown_neo_last_move.png"
        expected = "2kr3r/pp4pp/2p1b3/2Pp1p2/5P1q/1P1BP1n1/P2BN1P1/2RQ1RK1"
        with Image.open(path) as source:
            for size in (776, 512, 384):
                with self.subTest(size=size):
                    image = source.resize((size, size))
                    board = recognize_board(image, False, chess.BLACK)
                    self.assertEqual(expected, board.board_fen())
                    self.assertEqual({chess.C3, chess.E2},
                                     _highlighted_squares(image, False))
                    self.assertEqual(chess.BLACK, infer_turn(image, board, False))


if __name__ == "__main__":
    unittest.main()
