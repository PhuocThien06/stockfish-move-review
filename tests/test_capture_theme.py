import unittest
from pathlib import Path

import chess
from PIL import Image, ImageEnhance

from live_capture import recognize_board


class GreenThemeTests(unittest.TestCase):
    def setUp(self):
        self.image = Image.open(Path(__file__).resolve().parents[1] /
                                "assets/capture_theme/reference.png").convert("RGB")

    def test_reference_at_multiple_sizes(self):
        for size in (872, 512, 384):
            board = recognize_board(self.image.resize((size, size)), False, True, robust=True)
            self.assertEqual(chess.Board().board_fen(), board.board_fen())

    def test_pawn_move(self):
        cell = self.image.crop((436, 654, 545, 763))
        blank = self.image.crop((436, 436, 545, 545))
        self.image.paste(blank, (436, 654))
        self.image.paste(cell, (436, 436))
        expected = chess.Board()
        expected.push_san("e4")
        actual = recognize_board(self.image, False, False)
        self.assertEqual(expected.board_fen(), actual.board_fen())

    def test_monitor_brightness_changes(self):
        for factor in (.6, .7, .85, 1.2, 1.35):
            adjusted = ImageEnhance.Brightness(self.image).enhance(factor)
            self.assertEqual(chess.Board().board_fen(),
                             recognize_board(adjusted, False, True).board_fen())

    def test_black_orientation(self):
        flipped = self.image.copy()
        for row in range(8):
            for col in range(8):
                flipped.paste(self.image.crop((col*109, row*109, (col+1)*109, (row+1)*109)),
                              ((7-col)*109, (7-row)*109))
        self.assertEqual(chess.Board().board_fen(),
                         recognize_board(flipped, True, True).board_fen())
