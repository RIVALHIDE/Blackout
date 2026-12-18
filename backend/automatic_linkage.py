"""Infer compatible linkage attributes and select a validated protection policy."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
import math
import re

from .assessment import suggest_primary_key
from .linkage import AdditionalReference, ColumnPair, LinkageConfig, assess_linkage, normalized_match_value, reference_index
from .protection import Generalization
from .relationships import RelationshipConfig, indices, key_at, keys_valid


ALIASES = {
    "age": {"age", "age_years", "years_old", "birth_age"},
    "gender": {"gender", "sex", "sex_at_birth"},
    "postal_code": {"postal_code", "postalcode", "postcode", "post_code", "zip", "zip_code", "zipcode", "pin_code", "pincode"},
    "occupation": {"occupation", "job", "job_title", "profession"},
    "birth_year": {"birth_year", "year_of_birth", "yob"},
    "marital_status": {"marital_status", "marital", "marriage_status"},
    "education": {"education", "education_level", "educational_level"},
    "region": {"region", "district", "service_region", "facility_region"},
}
ALIAS_NAMES = {alias: canonical for canonical, aliases in ALIASES.items() for alias in aliases}
MAX_MATCH_COLUMNS = 12


@dataclass
class InputTable:
    id: str | None
    name: str
    table: tuple
    columns: list
    primary_key: list[str]
    confirmed: bool
    suggested_target: str | None = None

    def __post_init__(self):
        if not self.confirmed:
            self.columns = [
                {**column, "role": "quasi"} if column["role"] == "other" and semantic_name(column["name"]) in ALIASES else column
                for column in self.columns
            ]


def normalized_name(name):
    return re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")


def semantic_name(name):
    slug = normalized_name(name)
    return ALIAS_NAMES.get(slug, slug)


def key_name(name):
    slug = normalized_name(name)
    return re.sub(r"_(?:id|fk|pk|key)$", "", slug.removeprefix("parent_").removeprefix("foreign_"))


def domain(table, column):
    offset = table[0].index(column)
    return {row[offset].casefold() for row in table[1] if row[offset]}


def detect_pairs(target, reference):
    target_columns = [column for column in target.columns if column["role"] != "direct" and column["name"] not in target.primary_key]
    reference_columns = [column for column in reference.columns if column["role"] != "direct" and column["name"] not in reference.primary_key]
    candidates = []
    for left in target_columns:
        for right in reference_columns:
            first, second = semantic_name(left["name"]), semantic_name(right["name"])
            if first == second:
                confidence = 3 if normalized_name(left["name"]) == normalized_name(right["name"]) else 2
                if left["role"] != "quasi" and right["role"] != "quasi" and first not in ALIASES:
                    left_values, right_values = domain(target.table, left["name"]), domain(reference.table, right["name"])
                    if not left_values.intersection(right_values) or max(len(left_values), len(right_values)) <= 1:
                        continue
                    if any(len(value) > 80 for value in left_values | right_values):
                        continue
            elif min(len(first), len(second)) >= 5 and SequenceMatcher(None, first, second).ratio() >= .92:
                left_values, right_values = domain(target.table, left["name"]), domain(reference.table, right["name"])
                overlap = len(left_values & right_values) / max(1, min(len(left_values), len(right_values)))
                if left["type"] != right["type"] or overlap < .5:
                    continue
                confidence = 1
            else:
                continue
            candidates.append((left["role"] == "quasi", confidence, left["name"], right["name"]))
    pairs = []
    used_left, used_right = set(), set()
    for _, _, left, right in sorted(candidates, key=lambda item: (-item[0], -item[1], item[2], item[3])):
        if left in used_left or right in used_right:
            continue
        pairs.append(ColumnPair(target=left, reference=right))
        used_left.add(left)
        used_right.add(right)
    return pairs


def detect_relationship(target, reference):
    if not target.primary_key:
        return None
    parent_offsets = indices(target.table[0], target.primary_key)
    parent_values = [key_at(row, parent_offsets) for row in target.table[1]]
    if not keys_valid(parent_values):
        return None
    child_keys = []
    for name in target.primary_key:
        matches = [column for column in reference.table[0] if normalized_name(column) == normalized_name(name)]
        if not matches and key_name(name) != normalized_name(name):
            matches = [column for column in reference.table[0] if key_name(column) == key_name(name)
                       and key_name(column) != normalized_name(column)]
        if len(matches) != 1:
            return None
        child_keys.append(matches[0])
    child_offsets = indices(reference.table[0], child_keys)
    foreign_values = [key_at(row, child_offsets) for row in reference.table[1]]
    parent_set = set(parent_values)
    if not all(all(key) and key in parent_set for key in foreign_values):
        return None
    # A separate child key distinguishes an entity's events from another copy of the parent table.
    primary_key = reference.primary_key or suggest_primary_key(
        [column for column in reference.columns if column["name"] not in child_keys], len(reference.table[1])
    )
    if not primary_key or set(primary_key) & set(child_keys):
        return None
    primary_offsets = indices(reference.table[0], primary_key)
    if not keys_valid([key_at(row, primary_offsets) for row in reference.table[1]]):
        return None
    return RelationshipConfig(child_id=reference.id, parent_key=target.primary_key,
                              child_foreign_key=child_keys, child_primary_key=primary_key)


def joint_matches(target, reference, pairs):
    offsets = [reference.table[0].index(pair.reference) for pair in pairs]
    names = [pair.target for pair in pairs]
    lookup = reference_index(reference.table[1], offsets, normalize=names)
    target_offsets = [target.table[0].index(pair.target) for pair in pairs]
    return sum(bool(lookup.get(tuple(normalized_match_value(row[index], name) for index, name in zip(target_offsets, names)))) for row in target.table[1])


def identifier_evidence(target, reference):
    left_keys = [column["name"] for column in target.columns if column["role"] == "direct" or column["name"] in target.primary_key]
    right_keys = [column["name"] for column in reference.columns if column["role"] == "direct" or column["name"] in reference.primary_key]
    evidence = []
    for left in left_keys:
        for right in right_keys:
            if normalized_name(left) != normalized_name(right):
                continue
            values = domain(reference.table, right)
            offset = target.table[0].index(left)
            matched = sum(row[offset].casefold() in values for row in target.table[1] if row[offset])
            if matched:
                evidence.append({"target": left, "reference": right, "matched_rows": matched})
    return evidence


def numeric_width(values, level):
    # The fixed interval implementation accepts plain decimal values only.
    if not values or any(not re.fullmatch(r"[+-]?(?:\d{1,14}(?:\.\d{0,10})?|\.\d{1,10})", value) for value in values):
        return None
    try:
        span = max(map(Decimal, values)) - min(map(Decimal, values))
        return max(1, min(1_000_000, math.ceil(span / (20 if level == 1 else 8))))
    except (InvalidOperation, OverflowError):
        return None


def policy_rules(table, columns, names, level, reference_values=None):
    rules = {}
    for column in columns:
        name = column["name"]
        if name not in names or level == 0:
            continue
        if level == 3:
            rules[name] = Generalization(collapse=True)
        elif semantic_name(name) == "postal_code":
            rules[name] = Generalization(prefix=3 if level == 1 else 2)
        elif column["type"] in {"numeric", "integer"}:
            values = domain(table, name) | ((reference_values or {}).get(name) or set())
            width = numeric_width(values, level)
            if width is not None:
                if semantic_name(name) == "age":
                    width = 10 if level == 1 else 20
                rules[name] = Generalization(width=width)
        elif level == 2 and column["distinct"] > 8:
            rules[name] = Generalization(collapse=True)
    return rules


def automatic_assessment(target, references, *, demo_truth=None):
    evidence = []
    mapped = []
    omitted = set()
    names = set()
    child, relationship = None, None
    for reference in references:
        identifiers = identifier_evidence(target, reference)
        relation = detect_relationship(target, reference) if reference.id is not None else None
        if relation and relationship is None:
            child, relationship = reference, relation
            evidence.append({"dataset": reference.name, "status": "related table", "mappings": [], "joint_matches": len(reference.table[1]), "identifiers": identifiers})
            continue
        detected = detect_pairs(target, reference)
        pairs = []
        for pair in detected:
            if pair.target in names or len(names) < MAX_MATCH_COLUMNS:
                pairs.append(pair)
                names.add(pair.target)
            else:
                omitted.add(pair.target)
        if pairs:
            matched = joint_matches(target, reference, pairs)
            mapped.append((reference, pairs))
        else:
            matched = None
        evidence.append({"dataset": reference.name, "status": ("compared" if matched else "no exact joint overlap") if pairs else "no compatible mapping",
                         "mappings": [{"target": pair.target, "reference": pair.reference} for pair in pairs], "joint_matches": matched, "identifiers": identifiers})

    metadata = {
        "dataset_ids": [item.id for item in [target, *references] if item.id],
        "references": evidence, "candidates": [], "selected_policy": None,
        "omitted_columns": sorted(omitted), "inferred_classifications": [item.name for item in [target, *references] if not item.confirmed],
        "status": "assessed" if mapped else "unassessed",
    }
    if not mapped:
        config = LinkageConfig(target_id=target.id, reference_id=references[0].id, synthetic_inputs=True)
        unavailable = {"records": len(target.table[1]), "unique": None, "ambiguous": None, "unmatched": None, "unique_rate": None, "above_threshold_rate": None}
        report = {
            "automatic": metadata, "baseline": unavailable, "protected": unavailable, "retained_baseline": unavailable,
            "retained_protected": unavailable, "suppressed": 0, "risk_drop": None, "retained_risk_drop": None,
            "threshold": config.risk_threshold, "passed": False, "checks": [{"label": "Compatible non-identifier linkage attributes detected", "passed": False}],
            "reference_results": [], "relationship": None, "primary_key": None, "utility": None, "query_error": [],
            "verified_unique": None, "privacy_models": [], "heatmap": [], "attacker_models": {}, "dp_demo": None,
            "key_validation": "A related-table release requires measurable linkage attributes and valid keys.",
            "limitations": "No compatible non-identifier mapping was found. Re-identification risk could not be quantified from these files.",
        }
        audit = [[str(index + 1), "", "", "", "", "unassessed", ""] for index in range(len(target.table[1]))]
        return config, report, audit, [], [], None, references[0].name, ""

    first, first_pairs = mapped[0]
    quasi = names | {column["name"] for column in target.columns if column["role"] == "quasi" and column["name"] not in target.primary_key}
    sensitive = [column for column in target.columns if column["role"] == "sensitive" and column["name"] not in quasi]
    use_disclosure = bool(sensitive) and all(column["distinct"] >= 2 for column in sensitive)
    config = LinkageConfig(target_id=target.id, reference_id=first.id, synthetic_inputs=True, relationship=relationship,
                           include_visits=demo_truth is not None, k=5, l=2 if use_disclosure else None, t=.2 if use_disclosure else None)
    reference_values = {}
    for reference, pairs in mapped:
        for pair in pairs:
            reference_values.setdefault(pair.target, set()).update(domain(reference.table, pair.reference))
    selected = None
    child_table = (*child.table, child.columns) if child else None
    for level, label in enumerate(("Keep exact values", "Moderate generalization", "Stronger generalization", "Full attribute generalization")):
        rules = policy_rules(target.table, target.columns, quasi, level, reference_values)
        def configured(pairs):
            return [pair.model_copy(update={"rule": rules.get(pair.target, Generalization())}) for pair in pairs]
        candidate = config.model_copy(update={"pairs": configured(first_pairs), "additional_references": [
            AdditionalReference(dataset_id=item.id, pairs=configured(pairs)) for item, pairs in mapped[1:]
        ]})
        additional = [(item.name, item.table, entry.pairs, item.columns) for (item, _), entry in zip(mapped[1:], candidate.additional_references)]
        child_rules = policy_rules(child.table, child.columns, {column["name"] for column in child.columns if column["role"] == "quasi"
            and column["name"] not in relationship.child_foreign_key + relationship.child_primary_key}, level) if child else None
        try:
            preview = assess_linkage(target.table, first.table, candidate, demo_truth, columns=(target.columns, first.columns),
                                     child=child_table, preview=True, additional=additional, primary_key=target.primary_key,
                                     automatic_rules=rules, child_rules=child_rules)
        except ValueError as error:
            metadata["candidates"].append({"policy": label, "passed": False, "reason": str(error)})
            continue
        rate = preview["protected"]["above_threshold_rate"]
        metadata["candidates"].append({"policy": label, "passed": preview["passed"], "risk": rate, "suppressed": preview["suppressed"]})
        score = (preview["suppressed"], rate if rate is not None else 1.0)
        if selected is None or score < selected[0] or preview["passed"]:
            selected = (score, label, candidate, additional, rules, child_rules)
        if preview["passed"]:
            break
    if selected is None:
        raise ValueError("Automatic protection could not apply a supported transformation to these inputs.")
    _, label, config, additional, rules, child_rules = selected
    # Choose an available categorical sensitive label for the held-out utility comparison.
    eligible = [column["name"] for column in sensitive if 2 <= column["distinct"] <= 20]
    utility_target = target.suggested_target if target.suggested_target in eligible else next(iter(eligible), None)
    if utility_target and len([column for column in target.columns if column["role"] != "direct"]) >= 2:
        config = config.model_copy(update={"utility_target": utility_target})
    report, audit, header, protected, visits = assess_linkage(
        target.table, first.table, config, demo_truth, columns=(target.columns, first.columns), child=child_table,
        additional=additional, primary_key=target.primary_key, automatic_rules=rules, child_rules=child_rules,
    )
    metadata["selected_policy"] = label
    metadata["transformations"] = [{"column": name, **rule.model_dump(exclude_defaults=True)} for name, rule in rules.items()]
    if omitted:
        report["checks"].append({"label": "All detected matching attributes within assessment capacity", "passed": False})
        report["passed"] = False
    for item, reference in zip(evidence, references):
        for identifier in item["identifiers"]:
            offset = header.index(identifier["target"]) if identifier["target"] in header else None
            values = domain(reference.table, identifier["reference"])
            identifier["protected_matches"] = sum(row[offset].casefold() in values for row in protected) if offset is not None else 0
            if identifier["protected_matches"]:
                report["checks"].append({"label": f"Original shared identifier removed or replaced: {identifier['target']}", "passed": False})
                report["passed"] = False
    report["automatic"] = metadata
    report["limitations"] += " Automatic matching uses compatible column names and conservative aliases; it compares the full mapping and selected partial attribute combinations. Unknown attributes and unmatched files can conceal additional exposure. Risk reduction applies only to this assessment."
    return config, report, audit, header, protected, visits, first.name, child.name if child else "Synthetic visits" if demo_truth is not None else ""
