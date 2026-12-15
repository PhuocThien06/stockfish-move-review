import unittest
import os
from pathlib import Path
from unittest.mock import patch

import chess
from PIL import Image

from board_locator import capture_selection, locate_board
from live_capture import recognize_board


class BoardLocatorTests(unittest.TestCase):
    def test_click_auto_finds_board_and_drag_keeps_selection(self):
        self.assertEqual((0, 0, 1920, 1080),
                         capture_selection((230, 300), (230, 300), .5, (1920, 1080)))
        self.assertEqual((200, 200, 1000, 1000),
                         capture_selection((100, 100), (500, 500), .5, (1920, 1080)))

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

    @unittest.skipUnless(os.environ.get("STOCKFISH_BLUE_START_TEST_IMAGE"),
                         "Requires the second user-provided blue-board screenshot")
    def test_blue_board_start_position_inside_capture_dialog(self):
        with Image.open(os.environ["STOCKFISH_BLUE_START_TEST_IMAGE"]) as image:
            aligned, board, _ = locate_board(image, (20, 135, 996, 715),
                                             True, chess.WHITE)
        self.assertEqual((148, 229, 541, 622), aligned)
        self.assertEqual(chess.STARTING_BOARD_FEN, board.board_fen())

    @unittest.skipUnless(os.environ.get("STOCKFISH_BLUE_QUEEN_TEST_IMAGE"),
                         "Requires the user-provided screenshot with a queen on g3")
    def test_blue_board_does_not_drop_queen_on_dark_square(self):
        with Image.open(os.environ["STOCKFISH_BLUE_QUEEN_TEST_IMAGE"]) as image:
            aligned, board, _ = locate_board(image, (0, 55, 974, 582),
                                             True, chess.WHITE)
        self.assertEqual((128, 96, 519, 487), aligned)
        self.assertEqual(chess.Piece(chess.QUEEN, chess.WHITE), board.piece_at(chess.G3))
        self.assertEqual(25, len(board.piece_map()))

    @unittest.skipUnless(os.environ.get("STOCKFISH_BLUE_PIECES_TEST_IMAGE"),
                         "Requires the user-provided high-resolution piece screenshot")
    def test_high_resolution_blue_piece_set(self):
        with Image.open(os.environ["STOCKFISH_BLUE_PIECES_TEST_IMAGE"]) as image:
            aligned, board, crop = locate_board(image, (0, 0, *image.size),
                                                False, chess.WHITE)
        self.assertEqual(chess.STARTING_BOARD_FEN, board.board_fen())
        self.assertEqual(32, len(board.piece_map()))
        self.assertGreater(aligned[0], 0)
        for size in (384, 512, 776, 1024):
            self.assertEqual(chess.STARTING_BOARD_FEN,
                             recognize_board(crop.resize((size, size)), False,
                                             chess.WHITE, robust=True).board_fen())
        with patch("live_capture._recognize_neo_board", side_effect=AssertionError(
                "Blue boards should not enter the Neo decoder")):
            self.assertEqual(chess.STARTING_BOARD_FEN,
                             recognize_board(crop, False, chess.WHITE).board_fen())

    @unittest.skipUnless(os.environ.get("STOCKFISH_BLUE_MIDDLEGAME_TEST_IMAGE"),
                         "Requires the user-provided middlegame capture screenshot")
    def test_blue_middlegame_full_dialog_screenshot(self):
        with Image.open(os.environ["STOCKFISH_BLUE_MIDDLEGAME_TEST_IMAGE"]) as image:
            aligned, board, _ = locate_board(image, (0, 80, 978, 669),
                                             False, chess.WHITE)
        self.assertEqual((130, 183, 523, 576), aligned)
        self.assertEqual("5rk1/p1p3p1/1p1p3p/3P2rq/2P3P1/2PQ3P/PR3P2/5RK1",
                         board.board_fen())
