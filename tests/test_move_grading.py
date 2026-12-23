import unittest

import chess
import chess.engine

from analysis_core import (_assess_move_once, available_material_offer,
                           classify_move, material_offer)
from coach import explain_move


def info(pv, cp=0):
    return {"score": chess.engine.PovScore(chess.engine.Cp(cp), chess.WHITE),
            "pv": pv}


class SacrificeGradingTests(unittest.TestCase):
    def test_underpromotion_that_avoids_weak_queen_promotion_is_brilliant(self):
        board = chess.Board("8/pp3P1k/4q2p/5p2/8/6PP/5P1K/8 w - - 0 38")
        knight = board.parse_san("f8=N+")
        queen = chess.Move.from_uci("f7f8q")
        class FakeEngine:
            def analyse(self, _board, _limit, *, multipv=None, root_moves=None, **_kwargs):
                if root_moves:
                    return info([queen], 0)
                return [info([knight], 382), info([queen], 0)]
        assessment = _assess_move_once(FakeEngine(), board, knight, 0.5)
        self.assertEqual(assessment["category"], "brilliant")
        self.assertTrue(assessment["underpromotion"])
        self.assertIn("phong cấp thành mã", explain_move(board, knight, assessment))

    def test_tricky_requires_tactical_threat_and_hard_reply(self):
        board = chess.Board("4k3/2r3q1/8/8/3N4/8/8/4K3 w - - 0 1")
        move = board.parse_san("Ne6")  # Forks queen and rook.
        best = board.parse_san("Nf5")
        best_info = info([best], 0)
        played_info = info([move], -50)
        hard = classify_move(board, move, best_info, played_info, None,
                             tricky_reply_gap=0.20)
        easy = classify_move(board, move, best_info, played_info, None,
                             tricky_reply_gap=0.03)
        self.assertEqual(hard["category"], "tricky")
        self.assertEqual(hard["base_category"], "good")
        self.assertEqual(easy["category"], "good")
        self.assertIn("hai quân", explain_move(board, move, hard))

    def test_engine_checks_reply_difficulty_before_tricky(self):
        board = chess.Board("4k3/2r3q1/8/8/3N4/8/8/4K3 w - - 0 1")
        move = board.parse_san("Ne6")
        best = board.parse_san("Nf5")
        class FakeEngine:
            def analyse(self, position, _limit, *, multipv=None, **_kwargs):
                if position.turn == chess.BLACK:
                    replies = list(position.legal_moves)
                    return [info([replies[0]], -50), info([replies[1]], 150)]
                return [info([best], 0), info([move], -50)]
        assessment = _assess_move_once(FakeEngine(), board, move, 0.5)
        self.assertEqual(assessment["category"], "tricky")

    def test_tricky_does_not_replace_blunder_or_best(self):
        board = chess.Board("4k3/2r3q1/8/8/3N4/8/8/4K3 w - - 0 1")
        move = board.parse_san("Ne6")
        best = board.parse_san("Nf5")
        blunder = classify_move(board, move, info([best], 500),
                                info([move], -500), None, tricky_reply_gap=0.5)
        exact_best = classify_move(board, move, info([move]),
                                   info([move]), None, tricky_reply_gap=0.5)
        self.assertNotEqual(blunder["category"], "tricky")
        self.assertEqual(exact_best["category"], "best")

    def test_coach_names_rook_pressure_on_queen(self):
        board = chess.Board("r4q1k/1p4bp/p1n1Qpp1/5n2/3p4/P2P1N2/BPPB1PPP/R5K1 b - - 0 20")
        move = board.parse_san("Re8")
        after = board.copy()
        after.push(move)
        reply = after.parse_san("Qb3")
        best = board.parse_san("Ne5")
        assessment = {
            "category": "excellent", "ep_loss": 0.004,
            "best_ep": 0.172, "played_ep": 0.168,
            "best_pv": [best], "played_pv": [move, reply],
            "best_prior": "Ne5", "material_offer": None,
        }
        explanation = explain_move(board, move, assessment, "Tại sao Re8 xuất sắc?")
        self.assertIn("hậu đối phương ở e6", explanation)
        self.assertIn("Qb3", explanation)
        self.assertIn("17.2%", explanation)
        self.assertIn("16.8%", explanation)
        self.assertNotIn("Cách đọc biến thể", explanation)

    def test_queen_exchange_is_not_brilliant(self):
        # Real PGN position: 21.Qf7 Qxf7 22.Bxf7 trades queens.
        board = chess.Board("4rq1k/1p4bp/p1n1Qpp1/5n2/3p4/P2P1N2/BPPB1PPP/R5K1 w - - 1 21")
        move = board.parse_san("Qf7")
        reply_board = board.copy()
        reply_board.push(move)
        reply = reply_board.parse_san("Qxf7")
        reply_board.push(reply)
        followup = reply_board.parse_san("Bxf7")
        pv = [move, reply, followup]

        offer = material_offer(board, move, pv)
        self.assertIsNotNone(offer)
        self.assertEqual(offer["net_material_loss"], 0)
        best = board.parse_san("Qd7")
        assessment = classify_move(board, move, info([best]), info(pv), None)
        self.assertNotEqual(assessment["category"], "brilliant")
        explanation = explain_move(board, move, assessment, "Tại sao thí hậu này thiên tài?")
        self.assertIn("đổi hậu ngang giá", explanation)
        self.assertIn("Qxf7", explanation)
        self.assertIn("Bxf7", explanation)

    def test_real_sacrifice_explains_compensation(self):
        board = chess.Board("6k1/6pp/8/8/8/3B1N2/6PP/3Q2K1 w - - 0 1")
        move = board.parse_san("Bxh7+")
        reply_board = board.copy()
        reply_board.push(move)
        reply = reply_board.parse_san("Kxh7")
        reply_board.push(reply)
        followup = reply_board.parse_san("Ng5+")
        pv = [move, reply, followup]

        assessment = classify_move(board, move, info(pv), info(pv), None)
        self.assertEqual(assessment["category"], "brilliant")
        self.assertEqual(assessment["material_offer"]["net_material_loss"], 2)
        explanation = explain_move(board, move, assessment, "Vì sao đây là nước thiên tài?")
        self.assertIn("Kxh7", explanation)
        self.assertIn("Ng5+", explanation)
        self.assertIn("chiếu vua", explanation)
        self.assertIn("kém 2 điểm vật chất", explanation)

    def test_declined_piece_offer_can_be_brilliant(self):
        board = chess.Board("6k1/6pp/8/8/8/3B1N2/6PP/3Q2K1 w - - 0 1")
        move = board.parse_san("Bxh7+")
        after = board.copy()
        after.push(move)
        declined = after.parse_san("Kh8")
        after.push(declined)
        continuation = after.parse_san("Bg6")
        pv = [move, declined, continuation]

        self.assertIsNone(material_offer(board, move, pv))
        self.assertEqual(2, available_material_offer(board, move)["net_material_loss"])
        best = board.parse_san("Ng5")
        assessment = classify_move(board, move, info([best], cp=20), info(pv), None)
        self.assertEqual("brilliant", assessment["category"])
        explanation = explain_move(board, move, assessment)
        self.assertIn("Kxh7", explanation)
        self.assertIn("không nhận quân", explanation)

    def test_offered_piece_with_bad_engine_result_is_not_brilliant(self):
        board = chess.Board("6k1/6pp/8/8/8/3B1N2/6PP/3Q2K1 w - - 0 1")
        move = board.parse_san("Bxh7+")
        after = board.copy()
        after.push(move)
        declined = after.parse_san("Kh8")
        after.push(declined)
        continuation = after.parse_san("Bg6")
        pv = [move, declined, continuation]
        best = board.parse_san("Ng5")
        assessment = classify_move(board, move, info([best], cp=200),
                                   info(pv, cp=-500), None)
        self.assertNotEqual("brilliant", assessment["category"])

    def test_mating_sacrifice_need_not_be_the_only_winning_move(self):
        board = chess.Board("6k1/6pp/8/8/8/3B1N2/6PP/3Q2K1 w - - 0 1")
        move = board.parse_san("Bxh7+")
        after = board.copy()
        after.push(move)
        reply = after.parse_san("Kxh7")
        after.push(reply)
        pv = [move, reply, after.parse_san("Ng5+")]
        mate_info = {"score": chess.engine.PovScore(chess.engine.Mate(3), chess.WHITE),
                     "pv": pv}

        critical = classify_move(board, move, mate_info, mate_info, info([board.parse_san("Ng5")]))
        already_won = classify_move(board, move, mate_info, mate_info,
                                    {"score": chess.engine.PovScore(chess.engine.Mate(7), chess.WHITE),
                                     "pv": [board.parse_san("Ng5")]})
        self.assertEqual("brilliant", critical["category"])
        self.assertEqual("brilliant", already_won["category"])

    def test_sound_sacrifice_can_be_brilliant_without_mate_or_uniqueness(self):
        board = chess.Board("6k1/6pp/8/8/8/3B1N2/6PP/3Q2K1 w - - 0 1")
        move = board.parse_san("Bxh7+")
        after = board.copy()
        after.push(move)
        reply = after.parse_san("Kxh7")
        after.push(reply)
        pv = [move, reply, after.parse_san("Ng5+")]
        alternative = [board.parse_san("Ng5")]

        unique = classify_move(board, move, info(pv, cp=600),
                               info(pv, cp=580), info(alternative, cp=100))
        already_won = classify_move(board, move, info(pv, cp=600),
                                    info(pv, cp=580), info(alternative, cp=600))
        self.assertEqual("brilliant", unique["category"])
        self.assertEqual("brilliant", already_won["category"])

    def test_small_compensation_is_enough_for_a_piece_sacrifice(self):
        board = chess.Board("6k1/6pp/8/8/8/3B1N2/6PP/3Q2K1 w - - 0 1")
        move = board.parse_san("Bxh7+")
        after = board.copy()
        after.push(move)
        reply = after.parse_san("Kxh7")
        after.push(reply)
        pv = [move, reply, after.parse_san("Ng5+")]
        best = [board.parse_san("Ng5")]
        assessment = classify_move(board, move, info(best, cp=50),
                                   info(pv, cp=-10), None)
        self.assertEqual("brilliant", assessment["category"])
        self.assertLess(assessment["ep_loss"], 0.06)


if __name__ == "__main__":
    unittest.main()
