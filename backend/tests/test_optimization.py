import io
import unittest
from zipfile import ZipFile

from backend.assessment import assess, profile, read_table, synthetic_table
from backend.benchmarks import convert
from backend.optimization import optimize
from backend.protection import anjana_available, ProtectionConfig, prepare_candidate, protect
from backend.reporting import pdf_report


class OptimizationTests(unittest.TestCase):
    def setUp(self):
        self.header, self.rows = read_table("synthetic.csv", synthetic_table())
        self.columns = profile(self.header, self.rows)

    def test_adaptive_preserves_k_and_removes_direct_identifiers(self):
        config = ProtectionConfig(method="adaptive", k=5, suppression_percent=0)
        report, header, rows = protect(self.columns, self.rows, config)
        self.assertTrue(report["passed"])
        self.assertGreaterEqual(report["metrics"]["minimum_k"], 5)
        self.assertEqual(len(rows), 312)
        self.assertNotIn("patient_id", header)

    @unittest.skipUnless(anjana_available(), "ANJANA dependencies unavailable")
    def test_anjana_candidate_passes_the_common_gate(self):
        config = ProtectionConfig(method="anjana", k=5, suppression_percent=10)
        report, _, _ = protect(self.columns, self.rows, config)
        self.assertTrue(report["passed"])
        self.assertTrue(report["fitted_columns"])
        self.assertIn({"label": "Minimum K agrees with pyCANON", "passed": True}, report["checks"])

    def test_adaptive_holdout_reuses_training_partitions(self):
        config = ProtectionConfig(method="adaptive", k=5)
        _, train, _, _, tree = prepare_candidate(self.columns, self.rows[:120], config)
        _, test, _, suppressed, reused = prepare_candidate(
            self.columns, self.rows[120:], config, suppress=False, partition=tree
        )
        self.assertIs(reused, tree)
        self.assertFalse(suppressed)
        self.assertEqual(len(test), 192)
        self.assertTrue({tuple(row[:3]) for row in test} <= {tuple(row[:3]) for row in train})

    def test_optimization_selects_a_passing_pareto_candidate(self):
        config = ProtectionConfig(k=5, utility_target="diagnosis", optimize=True)
        _, report, _, _ = optimize(self.columns, self.rows, config)
        self.assertTrue(report["passed"])
        search = report["optimization"]
        selected = next(candidate for candidate in search["candidates"] if candidate["id"] == search["selected_id"])
        self.assertTrue(selected["pareto"])
        self.assertIsNotNone(selected["validation_f1"])

    def test_no_candidate_is_selected_when_all_fail(self):
        config = ProtectionConfig(k=500, suppression_percent=0, optimize=True)
        _, report, _, _ = optimize(self.columns, self.rows, config)
        self.assertFalse(report["passed"])
        self.assertIsNone(report["optimization"]["selected_id"])

    def test_pdf_reports_use_real_pdf_format(self):
        dataset = {
            "filename": "synthetic.csv", "id": "BLK-TEST", "source": "synthetic",
            "fingerprint": "a" * 64, "rows": len(self.rows), "duplicate_rows": 0,
            "purpose": "research", "context": "internal", "confirmed": True,
            "columns": self.columns, "assessment": assess(self.columns, self.rows),
        }
        config = ProtectionConfig(method="adaptive", k=5)
        report, _, _ = protect(self.columns, self.rows, config)
        report.update({"parameters": {"method": config.method}, "id": "test", "created_at": "2026-12-11"})
        for evaluation in (None, report):
            rendered = pdf_report(dataset, evaluation)
            self.assertTrue(rendered.startswith(b"%PDF-"))
            self.assertTrue(rendered.rstrip().endswith(b"%%EOF"))


class BenchmarkTests(unittest.TestCase):
    def test_normalizes_adult_missing_values_and_target(self):
        contents = io.BytesIO()
        with ZipFile(contents, "w") as archive:
            archive.writestr("adult.data", "39, ?, 77516, Bachelors, 13, Never-married, ?, Not-in-family, White, Male, 2174, 0, 40, United-States, <=50K\n")
        with ZipFile(contents) as archive:
            header, rows = read_table("adult.csv", convert("adult", archive))
        self.assertEqual(rows[0][header.index("workclass")], "")
        self.assertEqual(rows[0][header.index("income")], "<=50K")

    def test_normalizes_nested_bank_archive(self):
        nested = io.BytesIO()
        with ZipFile(nested, "w") as archive:
            archive.writestr("bank-full.csv", '"age";"job";"y"\n35;"admin.";"yes"\n')
        contents = io.BytesIO()
        with ZipFile(contents, "w") as archive:
            archive.writestr("bank.zip", nested.getvalue())
        with ZipFile(contents) as archive:
            header, rows = read_table("bank.csv", convert("bank", archive))
        self.assertEqual(header, ["age", "job", "y"])
        self.assertEqual(rows, [["35", "admin.", "yes"]])
