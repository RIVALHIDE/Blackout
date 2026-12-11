import unittest

from backend.assessment import profile, read_table, synthetic_table
from backend.protection import Generalization, ProtectionConfig
from backend.utility import evaluate_utility


class UtilityTests(unittest.TestCase):
    def setUp(self):
        header, self.rows = read_table("synthetic.csv", synthetic_table())
        self.columns = profile(header, self.rows)

    def test_both_models_score_same_stratified_holdout(self):
        for model in ("logistic", "forest"):
            with self.subTest(model=model):
                config = ProtectionConfig(
                    k=2, utility_target="diagnosis", utility_model=model,
                    generalizations={
                        "age": Generalization(width=10),
                        "region": Generalization(collapse=True),
                        "occupation": Generalization(collapse=True),
                    },
                )
                result = evaluate_utility(self.columns, self.rows, config)
                self.assertEqual(result["status"], "measured")
                self.assertEqual(result["test_rows"], 78)
                self.assertEqual(result["train_rows"], 234)
                self.assertGreater(result["original"]["f1"], 0)
                self.assertGreaterEqual(result["protected"]["f1"], 0)
                self.assertIsNotNone(result["protected"]["roc_auc"])
                self.assertAlmostEqual(result["f1_retention"], result["protected"]["f1"] / result["original"]["f1"])

    def test_training_suppression_can_make_metrics_unavailable(self):
        config = ProtectionConfig(k=50_000, utility_target="diagnosis")
        result = evaluate_utility(self.columns, self.rows, config)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["train_rows"], result["suppressed_train_rows"])
        self.assertEqual(result["test_rows"], 78)

    def test_rejects_generalized_prediction_target(self):
        with self.assertRaisesRegex(ValueError, "prediction target"):
            evaluate_utility(self.columns, self.rows, ProtectionConfig(utility_target="age"))
