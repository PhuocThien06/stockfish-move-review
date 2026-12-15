import unittest
import os
from pathlib import Path

import chess
from PIL import Image

from board_locator import locate_board
from live_capture import recognize_board


class BoardLocatorTests(unittest.TestCase):
    def test_broad_window_selection_and_high_resolution(self):
        with Image.open(Path(__file__).parent / "fixtures/textured_window.png") as source:
            for scale in (1, 2):
                image = source.resize((source.width*scale, source.height*scale))
                aligned, board, crop = locate_board(
                    image, (0, 0, image.width, image.height), False, chess.BLACK)
                expected = "rnbqkbnr/pppppppp/8/8/8/5N2/PPPPPPPP/RNBQKB1R"
                self.assertEqual(expected, board.board_fen())
                self.assertEqual(expected, recognize_board(crop, False, chess.BLACK,
                                                           robust=True).board_fen())
                self.assertGreater(aligned[0], 0)
                self.assertLess(aligned[2]-aligned[0], image.width)

    def test_blank_window_does_not_invent_a_board(self):
        image = Image.new("RGB", (1000, 700), "#303030")
        with self.assertRaises(ValueError):
            locate_board(image, (0, 0, 1000, 700), False, chess.WHITE)

    @unittest.skipUnless(os.environ.get("STOCKFISH_BLUE_TEST_IMAGE"),
                         "Requires the user-provided blue-board screenshot")
    def test_blue_board_inside_capture_dialog_is_located_and_read(self):
        with Image.open(os.environ["STOCKFISH_BLUE_TEST_IMAGE"]) as image:
            aligned, board, _ = locate_board(image, (0, 110, 1000, 717),
                                             True, chess.BLACK)
        self.assertEqual((141, 229, 534, 622), aligned)
        expected = chess.Board()
        for san in ("e4", "c5", "Nf3", "Nc6", "d4"):
            expected.push_san(san)
        self.assertEqual(expected.board_fen(), board.board_fen())
