import unittest

import chess

from opening_school import lesson_for, load_lines, position_at


class OpeningSchoolTests(unittest.TestCase):
    def test_catalog_contains_named_variations_and_replays_them(self):
        lines = load_lines()
        self.assertGreater(len(lines), 3000)
        italian = next(line for line in lines if "Italian Game" in line.name
                       and len(line.sans) >= 4)
        board = position_at(italian, len(italian.sans))
        self.assertTrue(board.is_valid())
        self.assertEqual(len(italian.sans), len(board.move_stack))

    def test_lesson_uses_actual_move_and_legal_continuation(self):
        line = next(line for line in load_lines() if line.name == "Amar Opening")
        self.assertEqual(("Nh3",), line.sans)
        self.assertIn("Nh3", lesson_for(line, 1))
        self.assertEqual(chess.BLACK, position_at(line, 1).turn)


if __name__ == "__main__":
    unittest.main()
