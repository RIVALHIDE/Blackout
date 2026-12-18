import unittest

from backend.assessment import profile, suggest_primary_key
from backend.automatic_linkage import InputTable, automatic_assessment


def fixture(name, header, rows):
    columns = profile(header, rows)
    return InputTable(name, name, (header, rows), columns, suggest_primary_key(columns, len(rows)), False)


class AutomaticLinkageTests(unittest.TestCase):
    def test_detects_aliases_selects_protection_and_preserves_keys(self):
        target = fixture("patients", ["patient_id", "age", "gender", "postal_code", "diagnosis"], [
            [f"P{i}", str(20 + i), "F", f"123{i:03d}", "A" if i % 2 else "B"] for i in range(10)
        ])
        reference = fixture("reference", ["age_years", "sex", "postcode"], [
            [f"{20 + i}.0", "female", f"123{i:03d}"] for i in range(10)
        ])
        extra = fixture("second", ["age", "gender", "zip_code"], [
            row[1:4] for row in target.table[1]
        ])
        child = fixture("visits", ["visit_id", "patient_id"], [[f"V{i}", f"P{i}"] for i in range(10)])
        config, report, _, header, protected, visits, *_ = automatic_assessment(target, [reference, extra, child])
        self.assertTrue(report["passed"], report["checks"])
        self.assertEqual(report["baseline"]["unique"], 10)
        self.assertEqual(report["protected"]["unique"], 0)
        self.assertEqual(report["automatic"]["references"][0]["joint_matches"], 10)
        self.assertEqual(report["automatic"]["references"][2]["status"], "related table")
        self.assertEqual(report["relationship"]["joined_after"], 10)
        self.assertEqual(config.relationship.parent_key, ["patient_id"])
        self.assertEqual({row[header.index("patient_id")] for row in protected}, {row[visits[0].index("patient_id")] for row in visits[1]})
        self.assertEqual(report["automatic"]["references"][2]["identifiers"][0]["protected_matches"], 0)

    def test_no_compatible_mapping_is_unassessed_not_zero_risk(self):
        target = fixture("target", ["age", "name"], [["21", "SYN-A"], ["22", "SYN-B"]])
        unrelated = fixture("unrelated", ["product", "quantity"], [["Item A", "1"], ["Item B", "2"]])
        _, report, audit, _, protected, _, *_ = automatic_assessment(target, [unrelated])
        self.assertEqual(report["automatic"]["status"], "unassessed")
        self.assertIsNone(report["baseline"]["above_threshold_rate"])
        self.assertFalse(report["passed"])
        self.assertFalse(protected)
        self.assertEqual(audit[0][5], "unassessed")

    def test_disjoint_values_report_no_exact_joint_overlap(self):
        target = fixture("target", ["age", "gender"], [[str(20+i), "F"] for i in range(10)])
        reference = fixture("unrelated", ["age", "gender"], [[str(60+i), "M"] for i in range(10)])
        _, report, *_ = automatic_assessment(target, [reference])
        self.assertEqual(report["automatic"]["references"][0]["joint_matches"], 0)
        self.assertEqual(report["automatic"]["references"][0]["status"], "no exact joint overlap")
        self.assertEqual(report["baseline"]["unmatched"], 10)

    def test_blocks_when_reference_remains_too_sparse(self):
        target = fixture("target", ["age"], [["21"] for _ in range(10)])
        sparse = fixture("sparse", ["age"], [["21"]])
        _, report, *_ = automatic_assessment(target, [sparse])
        self.assertFalse(report["passed"])
        self.assertIn({"label": "No protected candidates above linkage risk threshold", "passed": False}, report["checks"])
