import unittest

import chess

from opening_school import (PALETTE, grouped_openings, lesson_for, load_lines,
                            opening_chapter, opening_family, position_at)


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

    def test_catalog_groups_courses_chapters_and_variations(self):
        lines = load_lines()
        grouped = grouped_openings(lines)
        self.assertLess(len(grouped), 200)
        self.assertIn("Sicilian Defense", grouped)
        self.assertGreater(len(grouped["Sicilian Defense"]), 10)
        self.assertEqual(len(lines), sum(len(variations)
                         for chapters in grouped.values()
                         for variations in chapters.values()))
        sample = next(line for line in lines if line.name.startswith("Sicilian Defense:"))
        self.assertEqual("Sicilian Defense", opening_family(sample))
        self.assertTrue(opening_chapter(sample))
        self.assertEqual("#302e2b", PALETTE["bg"])


if __name__ == "__main__":
    unittest.main()
