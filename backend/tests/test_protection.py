import csv
import io
import unittest

from backend.assessment import profile, read_table
from backend.protection import Generalization, ProtectionConfig, export_csv, protect


class ProtectionTests(unittest.TestCase):
    def setUp(self):
        self.header, self.rows = read_table(
            "sample.csv",
            b"id,age,region,diagnosis\n=1+1,21,North,A\n002,22,East,B\n003,51,South,A\n",
        )
        self.columns = profile(self.header, self.rows)
        self.rules = {
            "age": Generalization(width=10),
            "region": Generalization(categories={"North": "Metro", "East": "Metro"}),
        }

    def test_generalizes_suppresses_and_removes_direct_identifiers(self):
        report, header, rows = protect(
            self.columns, self.rows,
            ProtectionConfig(k=2, l=2, t=0, suppression_percent=34, generalizations=self.rules),
        )
        self.assertTrue(report["passed"])
        self.assertEqual(report["suppressed_rows"], 1)
        self.assertEqual(report["suppressed_ranges"], [[3, 3]])
        self.assertEqual(report["metrics"]["minimum_k"], 2)
        self.assertEqual(header, ["age", "region", "diagnosis"])
        self.assertEqual(rows, [["[20, 30)", "Metro", "A"], ["[20, 30)", "Metro", "B"]])

    def test_blocks_runs_that_exceed_suppression_or_leave_no_rows(self):
        report, _, _ = protect(
            self.columns, self.rows,
            ProtectionConfig(k=2, suppression_percent=33, generalizations=self.rules),
        )
        self.assertFalse(report["passed"])
        empty, _, _ = protect(self.columns, self.rows, ProtectionConfig(k=4, suppression_percent=100))
        self.assertFalse(empty["passed"])
        self.assertIsNone(empty["metrics"])

    def test_t_distance_blocks_different_group_distributions(self):
        header = ["age", "diagnosis"]
        rows = [["21", "A"], ["21", "A"], ["30", "B"], ["30", "B"]]
        report, _, _ = protect(profile(header, rows), rows, ProtectionConfig(k=2, t=0.49))
        self.assertFalse(report["passed"])
        self.assertAlmostEqual(report["metrics"]["disclosure"][0]["maximum_t"], 0.5)

    def test_csv_quotes_formulas_without_collapsing_distinct_values(self):
        result = export_csv(["data"], [["=1+1"], ["'=1+1"], ["-2"]])
        self.assertEqual(list(csv.reader(io.StringIO(result))), [["data"], ["'=1+1"], ["''=1+1"], ["-2"]])
