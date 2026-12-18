import math
from collections import Counter

from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    precision_recall_fscore_support,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline

from .protection import prepare_candidate

SEED = 42


def features(row, columns, target, categorical):
    result = {}
    for index, column in enumerate(columns):
        if index == target:
            continue
        value = row[index]
        number = None
        if value and column["type"] in {"numeric", "integer"} and column["name"] not in categorical:
            number = float(value)
        # Signed log scaling limits the effects of large numeric values on the optimizer.
        result[str(index)] = (
            math.copysign(math.log1p(abs(number)), number)
            if number is not None and math.isfinite(number) else value
        )
    return result


def score(train, test, columns, target, categorical, model, classes):
    estimator = (
        RandomForestClassifier(n_estimators=60, max_depth=16, random_state=SEED, n_jobs=1)
        if model == "forest" else LogisticRegression(max_iter=2000, random_state=SEED)
    )
    pipeline = make_pipeline(DictVectorizer(), estimator)
    x_train = [features(row, columns, target, categorical) for row in train]
    x_test = [features(row, columns, target, categorical) for row in test]
    expected = [row[target] for row in test]
    pipeline.fit(x_train, [row[target] for row in train])
    predicted = pipeline.predict(x_test)
    precision, recall, f1, _ = precision_recall_fscore_support(
        expected, predicted, labels=classes, average="macro", zero_division=0
    )
    auc = None
    if list(estimator.classes_) == classes:
        probabilities = pipeline.predict_proba(x_test)
        auc = (
            roc_auc_score(expected, probabilities[:, 1])
            if len(classes) == 2
            else roc_auc_score(expected, probabilities, labels=classes, multi_class="ovr", average="macro")
        )
    return {
        "accuracy": accuracy_score(expected, predicted),
        "balanced_accuracy": balanced_accuracy_score(expected, predicted),
        "precision": precision, "recall": recall, "f1": f1, "roc_auc": auc,
    }


def evaluate_utility(columns, rows, config, *, validation=False):
    if config.utility_target is None:
        return None
    retained = [index for index, column in enumerate(columns) if column["role"] != "direct"]
    predictors = [columns[index] for index in retained]
    target = next((index for index, col in enumerate(predictors) if col["name"] == config.utility_target), None)
    if target is None or predictors[target]["role"] == "quasi":
        raise ValueError("Select a prediction target classified as sensitive or other.")
    if len(predictors) < 2:
        raise ValueError("Select a dataset with at least one eligible predictor.")

    report = {"target": config.utility_target, "model": config.utility_model, "seed": SEED}

    def unavailable(reason):
        return {**report, "status": "unavailable", "reason": reason}

    target_source = retained[target]
    classes = Counter(row[target_source] for row in rows if row[target_source])
    labeled = [row for row in rows if row[target_source]]
    report["unlabeled_rows"] = len(rows) - len(labeled)
    holdout = math.ceil(0.25 * len(labeled))
    if not 2 <= len(classes) <= 20 or min(classes.values()) < 4 or holdout < len(classes):
        return unavailable("Evaluation needs 2–20 distinct labels, with at least four rows per label and room for each label in the test split.")
    train, test = train_test_split(labeled, test_size=holdout, random_state=SEED, stratify=[row[target_source] for row in labeled])
    if validation:
        train_labels = [row[target_source] for row in train]
        if min(Counter(train_labels).values()) < 2 or math.ceil(len(train) / 3) < len(classes):
            return unavailable("There are too few examples to reserve a validation and a final test set.")
        train, test = train_test_split(
            train, test_size=1 / 3, random_state=SEED, stratify=train_labels
        )
    expected_labels = sorted(classes)
    training_mix = Counter(row[target_source] for row in train)
    if len(training_mix) != len(classes) or len({row[target_source] for row in test}) != len(classes):
        return unavailable("The stratified split did not place every class in both partitions.")

    original_train = [[row[index] for index in retained] for row in train]
    original_test = [[row[index] for index in retained] for row in test]
    _, protected_train, _, suppressed, partition = prepare_candidate(columns, train, config)
    _, protected_test, _, _, _ = prepare_candidate(columns, test, config, suppress=False, partition=partition)
    protected_mix = Counter(row[target] for row in protected_train)
    report.update({
        "train_rows": len(train), "test_rows": len(test),
        "protected_train_rows": len(protected_train), "suppressed_train_rows": len(suppressed),
        "classes_dropped": len(training_mix.keys() - protected_mix.keys()),
    })
    if len(protected_mix) < 2:
        return unavailable("Suppression left fewer than two classes in protected training data.")
    report["training_class_shift"] = sum(
        abs(training_mix[label] / len(train) - protected_mix[label] / len(protected_train))
        for label in classes
    ) / 2
    original = score(original_train, original_test, predictors, target, set(), config.utility_model, expected_labels)
    generalized = {
        name for name, rule in config.generalizations.items()
        if rule.width or rule.prefix or rule.collapse or rule.categories
    }
    if partition:
        generalized = {predictors[index]["name"] for index in partition[1]}
    protected = score(
        protected_train, protected_test, predictors, target, generalized, config.utility_model, expected_labels
    )
    report.update({
        "status": "measured", "original": original, "protected": protected,
        "f1_retention": protected["f1"] / original["f1"] if original["f1"] else None,
    })
    return report



def enforce_utility_requirement(report, threshold):
    if threshold is None:
        return
    measured = (report["utility"] or {}).get("f1_retention")
    passed = measured is not None and measured >= threshold
    report["checks"].append({
        "label": f"Held-out F1 retention at or above {threshold:.1%}",
        "passed": passed,
    })
    report["passed"] = report["passed"] and passed



def compare_count_queries(header, rows, protected_header, protected_rows, generalized, excluded=()):
    """Compare the same counts on original and released tables."""
    comparisons = [{"query": "Total row count", "before": len(rows), "after": len(protected_rows),
                    "absolute_error": abs(len(rows) - len(protected_rows))}]
    original_offsets = {name: index for index, name in enumerate(header)}
    for output_index, name in enumerate(protected_header):
        if name in excluded:
            continue
        source_index = original_offsets[name]
        if name in generalized:
            before = len({row[source_index] for row in rows if row[source_index]})
            after = len({row[output_index] for row in protected_rows if row[output_index]})
            query = f"Distinct non-empty values for {name}"
        else:
            before = sum(bool(row[source_index]) for row in rows)
            after = sum(bool(row[output_index]) for row in protected_rows)
            query = f"Non-empty count for {name}"
        comparisons.append({"query": query, "before": before, "after": after, "absolute_error": abs(before - after)})
    return comparisons
