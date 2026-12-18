import unittest
from unittest.mock import patch

from backend.linkage import DEMO_PAIRS, LinkageConfig, assess_linkage, synthetic_pair


class LinkageTests(unittest.TestCase):
    def test_demo_measures_linkage_and_preserves_synthetic_joins(self):
        target, reference, truth = synthetic_pair()
        config = LinkageConfig(pairs=DEMO_PAIRS, include_visits=True, utility_target="diagnosis")
        report, audit, header, rows, visits = assess_linkage(target, reference, config, truth)

        self.assertTrue(report["passed"])
        self.assertEqual(report["baseline"]["unique"], 126)
        self.assertEqual(report["protected"]["unique"], 0)
        self.assertGreater(report["retained_risk_drop"], 0)
        self.assertEqual(report["verified_unique"], {"before": 126, "after": 0})
        self.assertEqual(report["utility"]["status"], "measured")
        self.assertEqual(report["relationship"]["joined_after"], 288)

        patient_ids = {row[header.index("patient_id")] for row in rows}
        original_ids = {row[0] for row in target[1]}
        self.assertTrue(patient_ids.isdisjoint(original_ids))
        self.assertEqual({patient for _, patient in visits[1]}, patient_ids)
        self.assertEqual(len(audit), len(target[1]))
        self.assertIn("patient_id", audit[0][-1])

    def test_suppressed_rows_keep_an_audit_reference_and_prevent_release(self):
        target, reference, truth = synthetic_pair()
        config = LinkageConfig(pairs=DEMO_PAIRS, k=145, include_visits=True)
        report, audit, _, protected, visits = assess_linkage(target, reference, config, truth)

        self.assertFalse(report["passed"])
        self.assertFalse(protected)
        self.assertFalse(visits[1])
        self.assertEqual(report["suppressed"], 144)
        self.assertEqual(report["relationship"]["omitted_visits"], 288)
        self.assertEqual(report["protected"]["unmatched"], 0)
        self.assertIsNone(report["retained_risk_drop"])
        self.assertEqual(audit[0], ["1", "0", "", "0", "", "suppressed", ""])

    def test_uploaded_composite_keys_preserve_joins_and_cascade_suppression(self):
        target = (["account_id", "record_id", "age"], [["A", "1", "21"], ["A", "2", "22"], ["B", "3", "51"]])
        reference = (["age"], [["21"], ["22"], ["51"]])
        child = (["event_id", "account", "entry"], [["E1", "A", "1"], ["E2", "A", "2"], ["E3", "B", "3"]],
                 [{"name": name, "role": "direct", "type": "text"} for name in ("event_id", "account", "entry")])
        config = LinkageConfig(
            k=2, suppression_limit=50,
            pairs=[{"target": "age", "reference": "age", "rule": {"width": 10}}],
            relationship={
                "child_id": "child",
                "parent_key": ["account_id", "record_id"],
                "child_foreign_key": ["account", "entry"],
                "child_primary_key": ["event_id"],
            },
        )
        report, _, header, parents, (child_header, children) = assess_linkage(target, reference, config, child=child)
        self.assertTrue(report["passed"])
        self.assertEqual(header, ["account_id", "record_id", "age"])
        self.assertEqual(child_header, ["event_id", "account", "entry"])
        self.assertEqual(report["relationship"]["omitted_visits"], 1)
        self.assertEqual({tuple(row[:2]) for row in parents}, {tuple(row[1:]) for row in children})
        self.assertNotIn("A", {row[0] for row in parents})
        child[1][0][1] = "orphan"
        rejected, *_ = assess_linkage(target, reference, config, child=child)
        self.assertFalse(rejected["passed"])
        self.assertIn({"label": "All input foreign keys resolve", "passed": False}, rejected["checks"])

    def test_multiple_references_share_protection_and_do_not_double_count(self):
        target = (["age"], [["21"], ["22"], ["23"]])
        reference = (["age"], [["21"], ["22"]])
        extra_reference = (["birth_age"], [["22"], ["23"]])
        config = LinkageConfig(k=2, pairs=[{"target": "age", "reference": "age", "rule": {"width": 10}}])
        extra_config = LinkageConfig(pairs=[{"target": "age", "reference": "birth_age", "rule": {"width": 10}}])
        additional = [("Second", extra_reference, extra_config.pairs,
                       [{"name": "birth_age", "type": "integer", "role": "quasi"}])]
        from backend.linkage import protect

        with patch("backend.linkage.protect", wraps=protect) as call:
            report, audit, _, _, _ = assess_linkage(target, reference, config, additional=additional)
        self.assertEqual(call.call_count, 1)
        self.assertEqual([item["baseline"]["unique"] for item in report["reference_results"]], [2, 2])
        self.assertEqual(report["baseline"]["unique"], 3)
        self.assertEqual(report["protected"]["unique"], 0)
        self.assertEqual(len(audit), 3)

    def test_confirmed_direct_identifier_cannot_be_used_for_matching(self):
        target = (["code", "value"], [["a", "1"], ["b", "2"]])
        config = LinkageConfig(pairs=[{"target": "code", "reference": "code"}])
        classifications = [
            {"name": "code", "role": "direct"}, {"name": "value", "role": "other"},
        ]
        with self.assertRaisesRegex(ValueError, "non-identifier"):
            assess_linkage(target, target, config, columns=(classifications, classifications))

    def test_target_only_linkage_release_preserves_declared_primary_key(self):
        target = (["reference_id", "age"], [["SYN-1", "21"], ["SYN-2", "22"]])
        reference = (["age"], [["21"], ["22"]])
        config = LinkageConfig(k=2, pairs=[{"target": "age", "reference": "age", "rule": {"width": 10}}])
        report, _, header, protected, _ = assess_linkage(target, reference, config, primary_key=["reference_id"])
        self.assertTrue(report["passed"])
        self.assertEqual(header, target[0])
        self.assertEqual(len({row[0] for row in protected}), 2)
        self.assertTrue({row[0] for row in protected}.isdisjoint(row[0] for row in target[1]))
        self.assertTrue(report["primary_key"]["output_valid"])
