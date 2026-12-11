import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.pipeline import PipelinePolicy, evaluate_file
from backend.private_counts import noisy_count


class PipelineTests(unittest.TestCase):
    def test_gate_exports_only_a_passing_candidate(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "fixture.csv"
            source.write_text("id,age,label\nprivate-1,21,A\nprivate-2,21,B\n")
            roles = {"id": "direct", "age": "quasi", "label": "sensitive"}
            passed, data = evaluate_file(source, PipelinePolicy(roles=roles, protection={"k": 2}))
            self.assertTrue(passed["passed"])
            self.assertEqual(data, "age,label\r\n21,A\r\n21,B\r\n")
            blocked, output = evaluate_file(source, PipelinePolicy(roles=roles, protection={"k": 3}))
            self.assertFalse(blocked["passed"])
            self.assertIsNone(output)

    def test_counts_use_two_independent_geometric_samples(self):
        with patch("backend.private_counts.randbits", side_effect=[1, 1, 0, 1, 0]):
            self.assertEqual(noisy_count(4), 5)
        with patch("backend.private_counts.randbits", side_effect=[0, 1, 1, 0]):
            self.assertEqual(noisy_count(1), 0)
