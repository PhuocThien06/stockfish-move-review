"""Regression: a white king in the corner of a flipped blue endgame board."""

import unittest
from pathlib import Path

import chess
from PIL import Image

from live_capture import _highlighted_squares, infer_turn, recognize_board


class BlueEndgameTests(unittest.TestCase):
    def test_flipped_blue_board_reads_white_king_and_full_position(self) -> None:
        fixture = Path(__file__).parent / "fixtures" / "blue_endgame_king_h1.png"
        expected = "2r5/pp3Rpp/1b2k3/4P3/6n1/2B5/PPP3PP/5R1K"
        with Image.open(fixture) as image:
            for size in (490, 512, 384):
                with self.subTest(size=size):
                    board = recognize_board(image.resize((size, size)), True, chess.BLACK)
                    self.assertEqual(expected, board.board_fen())
                    self.assertEqual(chess.Piece(chess.KING, chess.WHITE),
                                     board.piece_at(chess.H1))
                    self.assertEqual({chess.D1, chess.F1},
                                     _highlighted_squares(image.resize((size, size)), True))
                    self.assertEqual(chess.BLACK,
                                     infer_turn(image.resize((size, size)), board, True))


if __name__ == "__main__":
    unittest.main()
