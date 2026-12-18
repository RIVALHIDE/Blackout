"""Compare aggregate linkage exposure across a synthetic target and reference."""

from collections import Counter
from decimal import Decimal, InvalidOperation
from itertools import combinations
import re
from secrets import token_hex
from typing import Literal

from pydantic import BaseModel, Field

from .assessment import profile
from .private_counts import EPSILON, noisy_count
from .protection import Generalization, ProtectionConfig, generalize, protect
from .utility import compare_count_queries, evaluate_utility
from .relationships import RelationshipConfig, indices, preserve_primary_key, protect_related


class ColumnPair(BaseModel):
    target: str
    reference: str
    rule: Generalization = Field(default_factory=Generalization)


class AdditionalReference(BaseModel):
    dataset_id: str
    pairs: list[ColumnPair] = Field(min_length=1, max_length=12)


class LinkageConfig(BaseModel):
    target_id: str | None = None
    reference_id: str | None = None
    additional_references: list[AdditionalReference] = Field(default_factory=list, max_length=4)
    synthetic_inputs: bool = False
    include_visits: bool = False
    compare_models: bool = False
    relationship: RelationshipConfig | None = None
    l: int | None = Field(default=None, ge=2, le=50_000)
    t: float | None = Field(default=None, ge=0, le=1)
    pairs: list[ColumnPair] = Field(default_factory=list, max_length=12)
    k: int = Field(default=5, ge=2, le=50_000)
    suppression_limit: float = Field(default=10, ge=0, le=100)
    risk_threshold: float = Field(default=0.2, ge=0, le=1)
    utility_target: str | None = None
    utility_model: Literal["logistic", "forest"] = "logistic"


DEMO_PAIRS = [
    ColumnPair(target="age", reference="age", rule=Generalization(width=10)),
    ColumnPair(target="gender", reference="gender"),
    ColumnPair(target="pin_code", reference="postcode", rule=Generalization(prefix=3)),
]


def synthetic_pair():
    target, reference, target_truth, reference_truth = [], [], [], []
    for region in range(3):
        for decade in (20, 30, 40):
            for index in range(16):
                identity = f"SYN-{region}-{decade}-{index}"
                age = str(decade + index % 8)
                gender = ("F", "M")[index // 8]
                postcode = f"0{region + 4}1{300 + index:03}"
                diagnosis = ("Routine", "Follow-up")[(index + region) % 3 == 0]
                target.append([identity, age, gender, postcode, diagnosis])
                target_truth.append(identity)
                if index != 0:
                    reference.append([age, gender, postcode])
                    reference_truth.append(identity)
                if index == 1:
                    reference.append([age, gender, postcode])
                    reference_truth.append(f"OTHER-{identity}")
    return (
        (["patient_id", "age", "gender", "pin_code", "diagnosis"], target),
        (["age", "gender", "postcode"], reference),
        (target_truth, reference_truth),
    )


def normalized_match_value(value, column):
    value = value.casefold()
    name = column.casefold().replace(" ", "_").replace("-", "_")
    if name in {"age", "age_years", "years_old", "birth_age", "birth_year", "year_of_birth", "yob"}:
        if value.isascii() and value.isdigit() and len(value) <= 14:
            return str(int(value))
        if re.fullmatch(r"[+-]?(?:\d{1,14}(?:\.\d{0,10})?|\.\d{1,10})", value):
            try:
                return format(Decimal(value).normalize(), "f")
            except InvalidOperation:
                pass
    if name in {"gender", "sex", "sex_at_birth"}:
        return {"m": "male", "f": "female"}.get(value, value)
    return value


def reference_index(rows, indices, rules=None, normalize=None):
    counts = Counter()
    for row in rows:
        values = tuple(row[index] for index in indices)
        if all(values):
            key = tuple(generalize(value, rule) for value, rule in zip(values, rules)) if rules else values
            if normalize:
                key = tuple(normalized_match_value(value, name) for value, name in zip(key, normalize))
            counts[key] += 1
    return counts


def measurements(counts, denominator, threshold):
    unique = sum(count == 1 for count in counts)
    exposed = sum(count > 0 and 1 / count > threshold for count in counts)
    return {
        "records": denominator, "unique": unique,
        "ambiguous": sum(count > 1 for count in counts),
        "unmatched": sum(count == 0 for count in counts),
        "unique_rate": unique / denominator if denominator else None,
        "above_threshold": exposed,
        "above_threshold_rate": exposed / denominator if denominator else None,
    }


def change(before, after):
    return before - after if before is not None and after is not None else None


def uniqueness(rows, offsets):
    groups = Counter(tuple(row[index] for index in offsets) for row in rows)
    return sum(count == 1 for count in groups.values()) / len(rows) if rows else None


def risk_heatmap(before, after, pairs, old_indices, new_indices):
    dimensions = range(len(pairs))
    variants = [(index,) for index in dimensions]
    variants.extend(combinations(dimensions, 2))
    if len(pairs) > 2:
        variants.append(tuple(dimensions))
    return [
        {"columns": [pairs[index].target for index in variant],
         "baseline": uniqueness(before, [old_indices[index] for index in variant]),
         "protected": uniqueness(after, [new_indices[index] for index in variant])}
        for variant in variants
    ]


def compare_privacy_models(columns, rows, config):
    sensitive = any(column["role"] == "sensitive" for column in columns)
    results = []
    for label, overrides in (("K only", {"l": None, "t": None}),
                             ("K + distinct L", {"l": config.l or 2, "t": None}),
                             ("K + T", {"l": None, "t": config.t if config.t is not None else 0.2})):
        if not sensitive and overrides != {"l": None, "t": None}:
            results.append({"label": label, "available": False})
            continue
        report, _, _ = protect(columns, rows, config.model_copy(update=overrides))
        results.append({
            "label": label, "available": True, "passed": report["passed"], "suppression": report["suppression_percent"],
            "risk": (report["metrics"] or {}).get("average_risk"),
            "k": config.k, **overrides,
        })
    return results


def validate_mapping(pairs, target_columns, reference_columns, declared_keys):
    target_roles = {column["name"]: column["role"] for column in target_columns}
    reference_roles = {column["name"]: column["role"] for column in reference_columns}
    if not pairs or len({pair.target for pair in pairs}) != len(pairs) or len({pair.reference for pair in pairs}) != len(pairs):
        raise ValueError("Choose distinct target and reference columns for each reference.")
    for pair in pairs:
        if pair.target not in target_roles or pair.reference not in reference_roles:
            raise ValueError("Every mapped column must exist in its dataset.")
        if pair.target in declared_keys or target_roles[pair.target] == "direct" or reference_roles[pair.reference] == "direct":
            raise ValueError("Choose non-identifier columns for matching. Declared keys are checked separately.")


def compare_reference(target, protected, reference, pairs, *, automatic=False):
    target_header, target_rows = target
    protected_header, protected_rows = protected
    reference_header, reference_rows = reference
    reference_offsets = [reference_header.index(pair.reference) for pair in pairs]
    rules = [pair.rule for pair in pairs]
    names = [pair.target for pair in pairs]
    exact = reference_index(reference_rows, reference_offsets, normalize=names if automatic else None)
    generalized = reference_index(reference_rows, reference_offsets, rules, normalize=names if automatic else None)

    def match(header, rows, lookup):
        offsets = [header.index(pair.target) for pair in pairs]
        keys = [tuple(row[index] for index in offsets) for row in rows]
        if automatic:
            keys = [tuple(normalized_match_value(value, name) for value, name in zip(key, names)) for key in keys]
        return [lookup.get(key, 0) for key in keys], keys

    before, before_keys = match(target_header, target_rows, exact)
    after, after_keys = match(protected_header, protected_rows, generalized)
    if automatic and len(pairs) > 1:
        # Model an attacker who knows only some of the detected attributes.
        subsets = [(pair,) for pair in pairs]
        if len(pairs) > 2:
            subsets.extend(combinations(pairs, 2) if len(pairs) <= 4 else combinations(pairs, len(pairs) - 1))
        for subset in subsets:
            subset_offsets = [reference_header.index(pair.reference) for pair in subset]
            subset_rules = [pair.rule for pair in subset]
            subset_names = [pair.target for pair in subset]
            subset_exact = reference_index(reference_rows, subset_offsets, normalize=subset_names)
            subset_generalized = reference_index(reference_rows, subset_offsets, subset_rules, normalize=subset_names)
            target_offsets = [target_header.index(pair.target) for pair in subset]
            protected_offsets = [protected_header.index(pair.target) for pair in subset]
            subset_before = [subset_exact.get(tuple(normalized_match_value(row[index], name) for index, name in zip(target_offsets, subset_names)), 0) for row in target_rows]
            subset_after = [subset_generalized.get(tuple(normalized_match_value(row[index], name) for index, name in zip(protected_offsets, subset_names)), 0) for row in protected_rows]
            before = combine_exposure(before, subset_before)
            after = combine_exposure(after, subset_after)
    return before, after, before_keys, after_keys


def combine_exposure(current, comparison):
    # The smallest positive candidate count represents the highest risk across references.
    return [min(old, new) if old and new else old or new for old, new in zip(current, comparison)]


def assessment_measurements(before, after, retained, threshold):
    baseline = measurements(before, len(before), threshold)
    retained_before = measurements([before[index] for index in retained], len(retained), threshold)
    retained_after = measurements(after, len(retained), threshold)
    protected = measurements(after, len(before), threshold)
    protected["unmatched"] = retained_after["unmatched"]
    return baseline, protected, retained_before, retained_after


def assess_linkage(target, reference, config, truth=None, *, columns=None, child=None, preview=False, additional=(), primary_key=(), automatic_rules=None, child_rules=None):
    target_header, target_rows = target
    reference_header, reference_rows = reference
    standalone_key = list(primary_key) if not config.relationship and not config.include_visits else []
    declared_keys = set(config.relationship.parent_key) if config.relationship else {"patient_id"} if config.include_visits else set(standalone_key)
    if columns is None:
        columns = profile(target_header, target_rows), profile(reference_header, reference_rows)
    target_columns, reference_columns = ([column.copy() for column in group] for group in columns)
    validate_mapping(config.pairs, target_columns, reference_columns, declared_keys)
    target_pairs = {pair.target: pair for pair in config.pairs}
    for _, _, mapped_pairs, mapped_columns in additional:
        validate_mapping(mapped_pairs, target_columns, mapped_columns, declared_keys)
        for pair in mapped_pairs:
            if pair.target in target_pairs and target_pairs[pair.target].rule != pair.rule:
                raise ValueError("Each target column needs one shared generalization rule across all references.")
            target_pairs[pair.target] = pair
    if len(target_pairs) > 12:
        raise ValueError("Choose at most 12 target matching columns across the assessment.")
    pairs = list(target_pairs.values())

    for column in target_columns:
        if column["name"] in {pair.target for pair in pairs}:
            column["role"] = "quasi"
        elif column["role"] == "quasi" and automatic_rules is None:
            column["role"] = "other"
    protection = ProtectionConfig(
        k=config.k, l=config.l, t=config.t, suppression_percent=config.suppression_limit,
        generalizations=automatic_rules if automatic_rules is not None else {pair.target: pair.rule for pair in pairs},
        utility_target=config.utility_target, utility_model=config.utility_model,
    )
    if config.include_visits and not truth:
        raise ValueError("The related visits release uses the built-in synthetic fixture.")
    protection_columns = [
        {**column, "role": "direct" if standalone_key else "other"} if column["name"] in declared_keys else column
        for column in target_columns
    ]
    if config.relationship:
        if child is None:
            raise ValueError("Select a child dataset for the declared relationship.")
        indices(target_header, config.relationship.parent_key)
    if config.utility_target in declared_keys:
        raise ValueError("Choose a prediction target outside the declared keys.")
    protected, protected_header, protected_rows = protect(protection_columns, target_rows, protection)
    visits = None
    relationship = None
    if config.relationship:
        relationship, child_header, child_rows = protect_related(
            target, (protected_header, protected_rows), child, config.relationship,
            ProtectionConfig(k=config.k, suppression_percent=config.suppression_limit, generalizations=child_rules or {}),
        )
        visits = (child_header, child_rows)
    elif config.include_visits:
        relationship, visit_rows = protect_relationship(target_header, target_rows, protected_header, protected_rows)
        visits = (["visit_id", "patient_id"], visit_rows)
    elif standalone_key:
        protected_header, protected_rows = preserve_primary_key(target_header, target_rows, protected_header, protected_rows, standalone_key, protected)
    if relationship:
        protected["checks"][1]["label"] = "Direct identifiers removed or replaced"
        protected["checks"].extend(relationship["checks"])
        protected["passed"] = all(check["passed"] for check in protected["checks"])
    suppressed = {index - 1 for start, end in protected["suppressed_ranges"] for index in range(start, end + 1)}
    if preview and not protected_rows:
        return {"protected": {"above_threshold_rate": 0, "unique": 0}, "suppressed": len(suppressed), "passed": False}
    retained = [offset for offset in range(len(target_rows)) if offset not in suppressed]

    before, after, keys_before, keys_after = compare_reference(
        target, (protected_header, protected_rows), reference, config.pairs, automatic=automatic_rules is not None,
    )
    reference_results = []
    if additional:
        first_baseline, first_protected, _, _ = assessment_measurements(before, after, retained, config.risk_threshold)
        reference_results.append({"columns": [pair.target for pair in config.pairs],
                                  "baseline": first_baseline, "protected": first_protected})
        for name, table, mapped_pairs, _ in additional:
            next_before, next_after, _, _ = compare_reference(target, (protected_header, protected_rows), table, mapped_pairs, automatic=automatic_rules is not None)
            item_before, item_after, _, _ = assessment_measurements(next_before, next_after, retained, config.risk_threshold)
            reference_results.append({"reference": name, "columns": [pair.target for pair in mapped_pairs],
                                      "baseline": item_before, "protected": item_after})
            before = combine_exposure(before, next_before)
            after = combine_exposure(after, next_after)
    row_after = dict(zip(retained, after))

    baseline, full_after, paired_before, paired_after = assessment_measurements(before, after, retained, config.risk_threshold)
    if automatic_rules is not None:
        protected["checks"].append({"label": "No protected candidates above linkage risk threshold",
                                    "passed": full_after["above_threshold"] == 0})
        protected["passed"] = all(check["passed"] for check in protected["checks"])
    if preview:
        return {"baseline": baseline, "protected": full_after, "suppressed": len(suppressed),
                "passed": protected["passed"]}
    verified = None
    if truth and not additional and automatic_rules is None:
        reference_indices = [reference_header.index(pair.reference) for pair in config.pairs]
        rules = [pair.rule for pair in config.pairs]
        target_truth, reference_truth = truth
        exact_truth = {tuple(row[index] for index in reference_indices): person
                       for row, person in zip(reference_rows, reference_truth)}
        generalized_truth = {tuple(generalize(row[index], rule) for index, rule in zip(reference_indices, rules)): person
                             for row, person in zip(reference_rows, reference_truth)}
        verified = {
            "before": sum(count == 1 and exact_truth[keys_before[index]] == person
                          for index, (count, person) in enumerate(zip(before, target_truth))),
            "after": sum(count == 1 and generalized_truth[key] == target_truth[offset]
                         for key, count, offset in zip(keys_after, after, retained)),
        }
    query_error = compare_count_queries(
        target_header, target_rows, protected_header, protected_rows,
        {pair.target for pair in pairs}, declared_keys,
    )
    target_indices = [target_header.index(pair.target) for pair in pairs]
    protected_indices = [protected_header.index(pair.target) for pair in pairs]
    keys_before = [tuple(row[index] for index in target_indices) for row in target_rows]
    keys_after = [tuple(row[index] for index in protected_indices) for row in protected_rows]
    prosecutor_before = Counter(keys_before)
    prosecutor_after = Counter(keys_after)
    report = {
        "reference_results": reference_results,
        "attacker_models": {
            "prosecutor": {
                "baseline": measurements([prosecutor_before[key] for key in keys_before], len(target_rows), config.risk_threshold),
                "protected": measurements([prosecutor_after[key] for key in keys_after], len(target_rows), config.risk_threshold),
            },
            "journalist": {"baseline": baseline, "protected": full_after},
        },
        "heatmap": risk_heatmap(target_rows, protected_rows, pairs, target_indices, protected_indices),
        "privacy_models": compare_privacy_models(protection_columns, target_rows, protection) if config.compare_models else [],
        "dp_demo": ({"original": len(target_rows), "epsilon": EPSILON} if config.compare_models and truth else None),
        "baseline": baseline, "protected": full_after, "retained_baseline": paired_before, "retained_protected": paired_after,
        "suppressed": len(suppressed), "reference_records": len(reference_rows), "threshold": config.risk_threshold,
        "risk_drop": change(baseline["above_threshold_rate"], full_after["above_threshold_rate"]),
        "retained_risk_drop": change(paired_before["above_threshold_rate"], paired_after["above_threshold_rate"]),
        "verified_unique": verified, "checks": protected["checks"], "passed": protected["passed"],
        "utility": evaluate_utility(
            [{**column, "role": "direct"} if column["name"] in declared_keys else column for column in target_columns],
            target_rows, protection,
        ),
        "query_error": query_error,
        "pairs": [{"target": pair.target, "reference": pair.reference,
                   "rule": pair.rule.model_dump(exclude={"categories"}, exclude_defaults=True),
                   "mapped_categories": len(pair.rule.categories)} for pair in pairs],
        "relationship": relationship,
        "primary_key": protected.get("primary_key"),
        "key_validation": (
            "The release replaces declared keys consistently in both tables. Dependent rows of suppressed parents are omitted."
            if config.relationship else "Hospital patient_id is the primary key. Visits patient_id is the foreign key. "
            "The same replacement is used in both released tables. Visits of suppressed patients are omitted."
            if relationship else f"Primary key {', '.join(standalone_key)} is preserved with replacement values and checked for uniqueness and completeness."
            if standalone_key else "Primary key validation requires a declared key. Foreign keys require a declared relationship."
        ),
        "limitations": "Compatible exact or generalized values produce candidates. Missing values are excluded from matching. A unique candidate is only confirmed where synthetic ground truth is available.",
    }
    if report["dp_demo"]:
        noisy = noisy_count(len(target_rows))
        report["dp_demo"].update({"noisy": noisy, "absolute_error": abs(noisy - len(target_rows))})
    protected_by_offset = dict(zip(retained, protected_rows))
    source_by_name = {name: index for index, name in enumerate(target_header)}
    removed_columns = [name for name in target_header if name not in protected_header]
    per_record = []
    for offset, count in enumerate(before):
        protected_row = protected_by_offset.get(offset)
        if protected_row is None:
            per_record.append([str(offset + 1), str(count), "", str(1 / count) if count else "0", "", "suppressed", ""])
            continue
        changed = [
            name for name, value in zip(protected_header, protected_row)
            if value != target_rows[offset][source_by_name[name]]
        ]
        protected_count = row_after[offset]
        per_record.append([
            str(offset + 1), str(count), str(protected_count), str(1 / count) if count else "0",
            str(1 / protected_count) if protected_count else "0", "retained",
            ", ".join(removed_columns + changed),
        ])
    return report, per_record, protected_header, protected_rows, visits


def protect_relationship(original_header, original_rows, protected_header, protected_rows):
    original_ids = [row[original_header.index("patient_id")] for row in original_rows]
    key_index = protected_header.index("patient_id")
    original_retained = [row[key_index] for row in protected_rows]
    replacements = {key: "P-" + token_hex(12) for key in original_retained}
    for row in protected_rows:
        row[key_index] = replacements[row[key_index]]

    # The fixture has two visits per patient. Release identifiers are fresh for each run.
    original_visits = [(patient, visit) for patient in original_ids for visit in (1, 2)]
    visits = [["V-" + token_hex(12), replacements[patient]] for patient, _ in original_visits
              if patient in replacements]
    final_primary = {row[key_index] for row in protected_rows}
    visit_ids = {row[0] for row in visits}
    resolves = sum(row[1] in final_primary for row in visits)
    checks = [
        {"label": "Hospital primary keys are unique and present",
         "passed": bool(final_primary) and "" not in original_retained
                   and len(final_primary) == len(protected_rows)},
        {"label": "Visit primary keys are unique", "passed": len(visit_ids) == len(visits)},
        {"label": "Every released visit foreign key resolves", "passed": resolves == len(visits)},
        {"label": "Retained patients preserve their visits", "passed": resolves == 2 * len(protected_rows)},
    ]
    return {
        "joined_before": len(original_visits), "joined_after": resolves,
        "omitted_visits": len(original_visits) - len(visits), "checks": checks,
    }, visits
