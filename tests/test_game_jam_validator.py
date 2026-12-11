import copy
import json
import unittest
from pathlib import Path

from game_jam import validate_game


FIXTURES = Path(__file__).parents[1] / "game_jam" / "fixtures"


def load_fixture(name: str) -> dict:
    with (FIXTURES / name).open("r", encoding="utf-8") as file:
        return json.load(file)


class GameJamValidatorTests(unittest.TestCase):
    def test_three_valid_games_pass(self):
        for name in ("valid_station.json", "valid_library.json", "valid_festival.json"):
            with self.subTest(name=name):
                report = validate_game(load_fixture(name))
                self.assertTrue(report.valid, report.issues)

    def test_broken_reference_is_rejected(self):
        report = validate_game(load_fixture("invalid_broken_reference.json"))
        self.assertIn("broken_reference", {issue.code for issue in report.issues})

    def test_unreachable_ending_is_rejected(self):
        report = validate_game(load_fixture("invalid_unreachable_ending.json"))
        self.assertIn("unreachable_ending", {issue.code for issue in report.issues})

    def test_nonterminating_region_is_rejected(self):
        report = validate_game(load_fixture("invalid_nonterminating.json"))
        self.assertIn("nonterminating_region", {issue.code for issue in report.issues})

    def test_unknown_resource_and_missing_effect_are_rejected(self):
        game = copy.deepcopy(load_fixture("valid_station.json"))
        game["nodes"][0]["choices"][0]["effects"] = {"unknown": 1}
        game["nodes"][0]["choices"][1]["effects"] = {}
        codes = {issue.code for issue in validate_game(game).issues}
        self.assertIn("unknown_resource", codes)
        self.assertIn("missing_effect", codes)

    def test_constraint_evidence_must_exist(self):
        game = copy.deepcopy(load_fixture("valid_station.json"))
        game["design_notes"][0]["evidence_ids"] = ["invented_node"]
        report = validate_game(game)
        self.assertIn("broken_evidence", {issue.code for issue in report.issues})

    def test_reachable_resource_overflow_is_rejected(self):
        game = copy.deepcopy(load_fixture("valid_station.json"))
        game["nodes"][0]["choices"][0]["effects"]["oxygen"] = -20
        report = validate_game(game)
        self.assertIn("resource_out_of_bounds", {issue.code for issue in report.issues})


if __name__ == "__main__":
    unittest.main()
