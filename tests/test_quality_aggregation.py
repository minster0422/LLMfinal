import csv
import tempfile
import unittest
from pathlib import Path

from scripts.aggregate_blind_quality_scores import (
    aggregate_by_condition,
    aggregate_by_game,
    evaluator_pair_mae,
    read_mapping,
    read_scores,
)


class QualityAggregationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.mapping = self.root / "mapping.csv"
        with self.mapping.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["blind_id", "condition", "title"])
            writer.writeheader()
            writer.writerow({"blind_id": "G01", "condition": "solo", "title": "One"})
            writer.writerow({"blind_id": "G02", "condition": "free_organization", "title": "Two"})

    def tearDown(self):
        self.temp.cleanup()

    def make_scores(self, name, first, second):
        path = self.root / f"{name}.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=["blind_id", "coherence", "choice", "connection", "interest", "comment"],
            )
            writer.writeheader()
            for blind_id, score in (("G01", first), ("G02", second)):
                writer.writerow(
                    {
                        "blind_id": blind_id,
                        "coherence": score,
                        "choice": score,
                        "connection": score,
                        "interest": score,
                        "comment": "",
                    }
                )
        return path

    def test_aggregate_and_agreement(self):
        first = self.make_scores("evaluator_a", 3, 5)
        second = self.make_scores("evaluator_b", 4, 4)
        mapping = read_mapping(self.mapping)
        records = read_scores([first, second], mapping)
        games = aggregate_by_game(records)
        conditions = aggregate_by_condition(games)
        agreement = evaluator_pair_mae(records)

        self.assertEqual(len(records), 4)
        self.assertEqual({row["blind_id"] for row in games}, {"G01", "G02"})
        self.assertEqual(len(conditions), 2)
        self.assertAlmostEqual(agreement[0]["mean_absolute_score_difference"], 1.0)

    def test_missing_game_is_rejected(self):
        path = self.root / "incomplete.csv"
        path.write_text(
            "blind_id,coherence,choice,connection,interest,comment\nG01,3,3,3,3,\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "missing ratings"):
            read_scores([path], read_mapping(self.mapping))


if __name__ == "__main__":
    unittest.main()
