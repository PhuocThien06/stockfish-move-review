import unittest
import sys
import tempfile
import tkinter as tk
import json
from pathlib import Path

import chess

from opening_school import (PALETTE, OpeningLine, OpeningSchool, featured_chapters,
                            featured_variations, guided_move, grouped_openings,
                            lesson_for, load_lines,
                            opening_chapter, opening_family, position_at, progress_key,
                            square_from_view, view_cell)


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
        self.assertLessEqual(max(len(chapters) for chapters in grouped.values()), 13)
        sicilian = grouped["Sicilian Defense"]
        self.assertEqual(13, len(sicilian))
        self.assertGreaterEqual(len(next(iter(sicilian.values()))[0].sans), 20)
        self.assertEqual(5, len(featured_chapters(sicilian)))
        self.assertIn(next(iter(sicilian)), featured_chapters(sicilian))
        self.assertEqual(5, len(featured_variations(next(iter(sicilian.values())))))
        sample = next(line for line in lines if line.name.startswith("Sicilian Defense:"))
        self.assertEqual("Sicilian Defense", opening_family(sample))
        self.assertTrue(opening_chapter(sample))
        self.assertEqual("#302e2b", PALETTE["bg"])

    def test_guidance_only_marks_the_learners_side(self):
        line = OpeningLine("C50", "Italian Game", ("e4", "e5", "Nf3", "Nc6"))
        self.assertEqual("e2e4", guided_move(line, 0, "Trắng").uci())
        self.assertIsNone(guided_move(line, 1, "Trắng"))
        self.assertIsNone(guided_move(line, 0, "Đen"))
        self.assertEqual("e7e5", guided_move(line, 1, "Đen").uci())
        self.assertEqual("g1f3", guided_move(line, 2, "Cả hai").uci())
        self.assertIsNone(guided_move(line, 4, "Cả hai"))

    def test_board_coordinates_rotate_for_black(self):
        self.assertEqual(chess.E7, square_from_view(3, 6, True))
        self.assertEqual((3, 6), view_cell(chess.E7, True))
        self.assertEqual(chess.E7, square_from_view(4, 1, False))
        self.assertEqual((4, 1), view_cell(chess.E7, False))

    @unittest.skipUnless(sys.platform == "win32", "Desktop training uses Tk on Windows")
    def test_move_sound_only_follows_applied_moves_and_setting_persists(self):
        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.withdraw()
            school = OpeningSchool(root, Path(folder),
                                   Path(__file__).resolve().parents[1] / "pieces")
            school.withdraw()
            try:
                played = []
                school._play_move_sound = lambda: played.append(school.ply)
                school.line = OpeningLine("C50", "Italian Game", ("e4", "e5"))
                school._next()
                self.assertEqual([1], played)
                school._back()
                school.side_var.set("Trắng")
                school._toggle_practice()
                step = school.board_step

                def click(file, rank):
                    school._click_board(type("Event", (), {
                        "x": (file + 0.5) * step,
                        "y": (7.5 - rank) * step})())

                click(4, 1)
                click(4, 2)  # Wrong move: no sound.
                self.assertEqual([1], played)
                click(4, 1)
                click(4, 3)
                school._advance_opponent()
                self.assertEqual([1, 1, 2], played)
                school.sound_var.set(False)
                school._save_profile()
                saved = json.loads((Path(folder) / "opening_school.json").read_text(encoding="utf-8"))
                self.assertIs(saved["sound"], False)
            finally:
                school.destroy()
                root.destroy()

    @unittest.skipUnless(sys.platform == "win32", "Desktop training uses Tk on Windows")
    def test_black_training_auto_plays_white_then_shows_arrow(self):
        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.withdraw()
            school = OpeningSchool(root, Path(folder),
                                   Path(__file__).resolve().parents[1] / "pieces")
            school.withdraw()
            try:
                self.assertIs(school.profile.master.master, school.gallery)
                school.line = OpeningLine("C50", "Italian Game", ("e4", "e5", "Nf3"))
                school.side_var.set("Đen")
                school._toggle_practice()
                self.assertEqual(0, school.ply)
                self.assertEqual(0, len(school.board.find_withtag("guide_arrow")))
                school._advance_opponent()
                self.assertEqual(1, school.ply)
                self.assertEqual(1, len(school.board.find_withtag("guide_arrow")))
                step = school.board_step
                center = 3 * step + step / 2
                self.assertEqual([center, 6 * step + step / 2,
                                  center, 4 * step + step / 2],
                                 school.board.coords("guide_arrow"))
                self.assertEqual([3 * step, 7 * step], school.board.coords("piece_60"))
                school._press_board(type("Event", (), {"x": center, "y": 6*step+step/2})())
                school._drag_board(type("Event", (), {"x": center, "y": 4*step+step/2})())
                school._release_board(type("Event", (), {"x": center, "y": 4*step+step/2})())
                self.assertEqual(2, school.ply)
                self.assertEqual(0, len(school.board.find_withtag("guide_arrow")))
                school._advance_opponent()
                self.assertEqual(3, school.ply)
                self.assertEqual(1, len(school.progress))
            finally:
                school.destroy()
                root.destroy()

    @unittest.skipUnless(sys.platform == "win32", "Desktop training uses Tk on Windows")
    def test_black_defense_course_and_preview_show_black_at_bottom(self):
        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.withdraw()
            school = OpeningSchool(root, Path(folder),
                                   Path(__file__).resolve().parents[1] / "pieces")
            school.withdraw()
            try:
                school._open_family("Sicilian Defense")
                self.assertTrue(school._black_at_bottom())
                line = school.groups[school.family][next(iter(school.groups[school.family]))][0]
                preview = school._mini_board(school, line, 80)
                self.assertEqual([30.0, 70.0], preview.coords("piece_60"))
                preview.destroy()
                school._open_chapter(next(iter(school.groups[school.family])))
                school._toggle_practice()
                self.assertEqual("Đen", school.practice_side)
                step = school.board_step
                self.assertEqual([3 * step, 7 * step], school.board.coords("piece_60"))
            finally:
                school.destroy()
                root.destroy()

    @unittest.skipUnless(sys.platform == "win32", "Desktop training uses Tk on Windows")
    def test_lesson_variations_and_explanation_have_separate_full_width_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.withdraw()
            school = OpeningSchool(root, Path(folder),
                                   Path(__file__).resolve().parents[1] / "pieces")
            try:
                school._open_family("Italian Game")
                school._open_chapter(next(iter(school.groups[school.family])))
                school.update()
                self.assertGreater(school.listbox.winfo_width(), 280)
                self.assertGreater(school.lesson.winfo_width(), 280)
                self.assertGreater(school.lesson.winfo_rooty(), school.listbox.winfo_rooty())
            finally:
                school.destroy()
                root.destroy()

    @unittest.skipUnless(sys.platform == "win32", "Desktop training uses Tk on Windows")
    def test_knowledge_check_hides_answers_and_scores_attempts(self):
        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.withdraw()
            school = OpeningSchool(root, Path(folder),
                                   Path(__file__).resolve().parents[1] / "pieces")
            school.withdraw()
            try:
                line = OpeningLine("C50", "Italian Game", ("e4", "e5"))
                school.line = line
                school.side_var.set("Trắng")
                school._toggle_test()
                self.assertEqual(0, len(school.board.find_withtag("guide_arrow")))
                self.assertNotIn("e4", school.lesson.get("1.0", "end"))
                self.assertEqual("disabled", school.next_button.cget("state"))

                def click(file, rank):
                    step = school.board_step
                    school._click_board(type("Event", (), {
                        "x": file * step + step / 2,
                        "y": (7-rank) * step + step / 2})())

                click(4, 1)  # e2
                click(4, 2)  # e3, wrong
                self.assertEqual(1, school.test_mistakes)
                click(4, 1)
                click(4, 3)  # e4
                school._advance_opponent()
                self.assertFalse(school.knowledge_test)
                self.assertNotIn(progress_key(line), school.progress)  # 50% is below 80%.
                self.assertEqual("normal", school.next_button.cget("state"))
                school._toggle_test()
                click(4, 1)
                click(4, 3)
                school._advance_opponent()
                self.assertEqual(100, school.progress[progress_key(line)]["test_score"])
            finally:
                school.destroy()
                root.destroy()

    @unittest.skipUnless(sys.platform == "win32", "Desktop training uses Tk on Windows")
    def test_reset_only_removes_selected_course_progress(self):
        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.withdraw()
            school = OpeningSchool(root, Path(folder),
                                   Path(__file__).resolve().parents[1] / "pieces")
            school.withdraw()
            try:
                italian = school.groups["Italian Game"]
                other = school.groups["Sicilian Defense"]
                italian_line = next(iter(next(iter(italian.values()))))
                other_line = next(iter(next(iter(other.values()))))
                school.progress = {progress_key(italian_line): {"count": 2},
                                   progress_key(other_line): {"count": 3}}
                school.family = "Italian Game"
                school._reset_course_progress()
                self.assertNotIn(progress_key(italian_line), school.progress)
                self.assertIn(progress_key(other_line), school.progress)
                self.assertEqual(school.chapter, next(iter(italian)))
            finally:
                school.destroy()
                root.destroy()

    @unittest.skipUnless(sys.platform == "win32", "Desktop training uses Tk on Windows")
    def test_short_course_view_can_expand_all_lessons_and_variations(self):
        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.withdraw()
            school = OpeningSchool(root, Path(folder),
                                   Path(__file__).resolve().parents[1] / "pieces")
            school.withdraw()
            try:
                school._open_family("Sicilian Defense")
                self.assertTrue(school.show_all_chapters)
                self.assertEqual(5, len(featured_chapters(school.groups[school.family])))
                school._toggle_all_chapters()
                self.assertFalse(school.show_all_chapters)
                school._toggle_all_chapters()
                self.assertTrue(school.show_all_chapters)
                first = next(iter(school.groups[school.family]))
                school._open_chapter(first)
                self.assertEqual(5, len(school.filtered))
                school._toggle_all_variations()
                self.assertEqual(len(school.groups[school.family][first]), len(school.filtered))
            finally:
                school.destroy()
                root.destroy()

    @unittest.skipUnless(sys.platform == "win32", "Desktop training uses Tk on Windows")
    def test_lesson_starts_next_unlearned_variation_and_filters_catalog(self):
        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.withdraw()
            school = OpeningSchool(root, Path(folder),
                                   Path(__file__).resolve().parents[1] / "pieces")
            school.withdraw()
            try:
                school.category_filter.set("Cánh")
                self.assertTrue(school.filtered_families)
                self.assertTrue(all(school.groups[family][next(iter(school.groups[family]))][0].eco.startswith("A")
                                    for family in school.filtered_families))
                school.category_filter.set("Tất cả")
                school._open_family("Italian Game")
                school._open_chapter(next(iter(school.groups[school.family])))
                lines = school.groups[school.family][school.chapter]
                school.progress[progress_key(lines[0])] = {"count": 1, "due": "9999-01-01"}
                school._start_learning()
                self.assertTrue(school.practice)
                self.assertEqual(lines[1], school.line)
                self.assertEqual(1, len(school.board.find_withtag("guide_arrow")))
            finally:
                school.destroy()
                root.destroy()

    @unittest.skipUnless(sys.platform == "win32", "Desktop training uses Tk on Windows")
    def test_review_prefers_due_and_timed_mode_expires_without_progress(self):
        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.withdraw()
            school = OpeningSchool(root, Path(folder),
                                   Path(__file__).resolve().parents[1] / "pieces")
            school.withdraw()
            try:
                school._open_family("Italian Game")
                school._open_chapter(next(iter(school.groups[school.family])))
                lines = school.groups[school.family][school.chapter]
                school.progress[progress_key(lines[1])] = {"count": 1, "due": "2000-01-01"}
                school._start_review()
                self.assertEqual(lines[1], school.line)
                self.assertTrue(school.practice)
                school._start_timed()
                self.assertEqual("Tính giờ", school.session_mode)
                school._cancel_timer()
                school.seconds_remaining = 1
                school._tick_timer()
                self.assertFalse(school.practice)
                self.assertEqual(1, len(school.progress))
                self.assertIn("HẾT GIỜ", school.feedback.get())
            finally:
                school.destroy()
                root.destroy()

    @unittest.skipUnless(sys.platform == "win32", "Desktop training uses Tk on Windows")
    def test_drag_moves_piece_and_wrong_move_shows_feedback(self):
        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.withdraw()
            school = OpeningSchool(root, Path(folder),
                                   Path(__file__).resolve().parents[1] / "pieces")
            school.withdraw()
            try:
                school.line = OpeningLine("C50", "Italian Game", ("e4", "e5"))
                school.side_var.set("Trắng")
                school._toggle_practice()

                def event(file, rank):
                    step = school.board_step
                    return type("Event", (), {"x": file * step + step / 2,
                                               "y": (7-rank) * step + step / 2})()

                school._press_board(event(4, 1))
                school._drag_board(event(4, 2))
                school._release_board(event(4, 2))
                self.assertEqual(0, school.ply)
                self.assertIn("SAI BIẾN", school.feedback.get())
                self.assertIn("e4", school.feedback.get())
                school._press_board(event(4, 1))
                school._drag_board(event(4, 3))
                school._release_board(event(4, 3))
                self.assertEqual(1, school.ply)
                self.assertIn("ĐÚNG", school.feedback.get())
            finally:
                school.destroy()
                root.destroy()


if __name__ == "__main__":
    unittest.main()
