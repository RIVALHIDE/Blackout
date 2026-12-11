import io
import unittest

from openpyxl import Workbook

from backend.assessment import assess, profile, read_table, synthetic_table


class AssessmentTests(unittest.TestCase):
    def test_synthetic_baseline(self):
        headers, rows = read_table("synthetic.csv", synthetic_table())
        result = assess(profile(headers, rows), rows)
        self.assertEqual(len(rows), 312)
        self.assertEqual(result["minimum_k"], 1)
        self.assertAlmostEqual(result["average_risk"], 48 / 312)
        self.assertAlmostEqual(result["unique_fraction"], 4 / 312)
        self.assertAlmostEqual(result["high_risk_fraction"], 40 / 312)

    def test_disclosure_distance_and_missingness(self):
        headers, rows = read_table("test.csv", b"age,diagnosis\n21,A\n21,\n22,B\n22,B\n")
        result = assess(profile(headers, rows), rows)
        self.assertEqual(result["minimum_k"], 2)
        self.assertEqual(result["disclosure"], [
            {"column": "diagnosis", "minimum_l": 1, "maximum_t": 0.5},
        ])

    def test_unconfigured_matching_risk_is_unavailable(self):
        headers, rows = read_table("test.csv", b"diagnosis\nA\nA\n")
        result = assess(profile(headers, rows), rows)
        self.assertIsNone(result["average_risk"])
        self.assertIsNone(result["minimum_k"])
        self.assertEqual(result["distribution"], [])

    def test_rejects_ragged_csv(self):
        with self.assertRaisesRegex(ValueError, "Row 2"):
            read_table("test.csv", b"age,diagnosis\n21,A,extra")

    def test_xlsx_pads_empty_trailing_cells(self):
        workbook = Workbook()
        workbook.active.append(["age", "diagnosis"])
        workbook.active.append([21, "A"])
        workbook.active.append([22, None])
        buffer = io.BytesIO()
        workbook.save(buffer)
        headers, rows = read_table("test.xlsx", buffer.getvalue())
        self.assertEqual(rows[1], ["22", ""])
        self.assertEqual(profile(headers, rows)[1]["missing"], 1)
