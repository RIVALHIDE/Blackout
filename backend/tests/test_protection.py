import csv
import io
import unittest

from backend.assessment import profile, read_table, suggest_primary_key
from backend.protection import Generalization, ProtectionConfig, export_csv, protect
from backend.relationships import preserve_primary_key, validate_primary_key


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

    def test_preserves_declared_primary_key_after_suppression(self):
        self.assertEqual(suggest_primary_key(self.columns, len(self.rows)), ["id"])
        report, header, rows = protect(
            self.columns, self.rows,
            ProtectionConfig(k=2, suppression_percent=34, generalizations=self.rules),
        )
        header, rows = preserve_primary_key(self.header, self.rows, header, rows, ["id"], report)
        self.assertEqual(header, self.header)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len({row[0] for row in rows}), 2)
        self.assertTrue({row[0] for row in rows}.isdisjoint(row[0] for row in self.rows))
        self.assertEqual(report["actions"][0], {"column": "id", "action": "pseudonymized", "changed_cells": 2})
        self.assertTrue(report["passed"])
        self.assertTrue(report["primary_key"]["output_valid"])

    def test_primary_key_requires_complete_unique_combinations(self):
        header = ["account_id", "entry_id"]
        rows = [["A", "1"], ["A", "2"]]
        self.assertEqual(validate_primary_key(header, rows, header), [("A", "1"), ("A", "2")])
        with self.assertRaisesRegex(ValueError, "unique and complete"):
            validate_primary_key(header, rows, ["account_id"])
        with self.assertRaisesRegex(ValueError, "unique and complete"):
            validate_primary_key(header, [["A", ""]], header)
