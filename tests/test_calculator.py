import random
import unittest

from calculator import calculate_equity, parse_cards_string
from rules import normalize_cards, parse_manual_input


class RulesTests(unittest.TestCase):
    def test_normalization_accepts_case_and_ten(self):
        self.assertEqual(normalize_cards("ah 10S"), ["Ah", "Ts"])
        self.assertEqual(parse_cards_string("AH10s"), parse_cards_string("AhTs"))

    def test_invalid_text_is_not_ignored(self):
        for text in ("xyz", "AhKdXYZ", "AhXKd", "1h", "AsKs!"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                normalize_cards(text)

    def test_manual_format(self):
        self.assertEqual(parse_manual_input("AhKd 8"), ("AhKd", "", 8))
        self.assertEqual(parse_manual_input("ahkd 10s3s4h 3"), ("AhKd", "Ts3s4h", 3))
        for text in ("AhKd xxx 3", "AhKd 9", "AhKd 0", "AhKd 1.5", "AhKd 3 extra extra"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_manual_input(text)


class CalculatorTests(unittest.TestCase):
    def test_invalid_inputs(self):
        for hero, board, opponents in [
            ("Ah", "", 1), ("AhKdQs", "", 1), ("AhKd", "zzz", 1),
            ("AhKd", "2s", 1), ("AhKd", "2s3s", 1),
            ("AhKd", "2s3s4s5h6h7h", 1), ("AhKd", "", 0),
            ("AhKd", "", 9), ("AhKd", "", 1.5), ("AhKd", "", True),
            ("AhAh", "", 1), ("AhKd", "Ah3s4s", 1),
        ]:
            with self.subTest(hero=hero, board=board, opponents=opponents):
                self.assertFalse(calculate_equity(hero, board, opponents, 10)[0])

    def test_invalid_simulation_count(self):
        for count in (0, -1, 1.5, True):
            with self.subTest(count=count):
                self.assertFalse(calculate_equity("AhKd", "", 1, count)[0])

    def test_royal_flush_on_board_splits_pot(self):
        ok, stats = calculate_equity("AhKd", "TsJsQsKsAs", 3, 30)
        self.assertTrue(ok)
        self.assertAlmostEqual(stats["win"], 0)
        self.assertAlmostEqual(stats["tie"], 100)
        self.assertAlmostEqual(stats["loss"], 0)
        self.assertAlmostEqual(stats["equity"], 25)
        self.assertAlmostEqual(stats["hand_probs"][0], 100)

    def test_unique_royal_flush_always_wins(self):
        ok, stats = calculate_equity("AsKs", "QsJsTs2h3d", 8, 30)
        self.assertTrue(ok)
        self.assertAlmostEqual(stats["win"], 100)
        self.assertAlmostEqual(stats["equity"], 100)

    def test_all_streets_and_probability_invariants(self):
        for board in ("", "2s3s4h", "2s3s4h5d", "2s3s4h5d6c"):
            with self.subTest(board=board):
                ok, stats = calculate_equity("AhKd", board, 2, 200, rng=random.Random(42))
                self.assertTrue(ok)
                self.assertAlmostEqual(stats["win"] + stats["tie"] + stats["loss"], 100)
                self.assertAlmostEqual(sum(stats["hand_probs"].values()), 100)
                self.assertLessEqual(stats["win"], stats["equity"] + 1e-9)
                self.assertLessEqual(stats["equity"], stats["win"] + stats["tie"] + 1e-9)
                self.assertEqual(stats["simulations"], 200)

    def test_seeded_reproducibility_and_deck_preserved(self):
        def run():
            return calculate_equity("AhKd", "2s3s4h", 8, 100, rng=random.Random(123))
        self.assertEqual(run(), run())


if __name__ == "__main__":
    unittest.main()
