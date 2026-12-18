"""Protect declared relationships and validate both tables before release."""

from secrets import token_hex

from pydantic import BaseModel, Field

from .protection import ProtectionConfig, protect


class RelationshipConfig(BaseModel):
    child_id: str
    parent_key: list[str] = Field(min_length=1, max_length=8)
    child_foreign_key: list[str] = Field(min_length=1, max_length=8)
    child_primary_key: list[str] = Field(min_length=1, max_length=8)


def indices(header, names):
    if len(names) != len(set(names)) or any(name not in header for name in names):
        raise ValueError("Declared keys must use distinct columns that exist in their table.")
    return [header.index(name) for name in names]


def key_at(row, offsets):
    return tuple(row[index] for index in offsets)


def keys_valid(keys):
    return all(all(key) for key in keys) and len(keys) == len(set(keys))


def rewritten_keys(keys):
    return {key: tuple(token_hex(16) for _ in key) for key in keys}


def validate_primary_key(header, rows, primary_key):
    offsets = indices(header, primary_key)
    keys = [key_at(row, offsets) for row in rows]
    if not keys_valid(keys):
        raise ValueError("The selected primary key must be unique and complete for every row.")
    return keys


def preserve_primary_key(original_header, original_rows, header, rows, primary_key, report):
    original_keys = validate_primary_key(original_header, original_rows, primary_key)
    suppressed = {position - 1 for start, end in report["suppressed_ranges"] for position in range(start, end + 1)}
    retained_keys = [key for position, key in enumerate(original_keys) if position not in suppressed]
    replacements = rewritten_keys(retained_keys)
    released_keys = [replacements[key] for key in retained_keys]
    output_header = [name for name in original_header if name in header or name in primary_key]
    output_rows = []
    for row, replacement in zip(rows, released_keys, strict=True):
        values = dict(zip(header, row))
        values.update(zip(primary_key, replacement))
        output_rows.append([values[name] for name in output_header])
    output_valid = keys_valid(released_keys)
    replaced = set(original_keys).isdisjoint(released_keys)
    report["checks"].extend([
        {"label": "Input primary key is unique and complete", "passed": True},
        {"label": "Released primary key is unique and complete", "passed": output_valid},
        {"label": "Original primary key values replaced", "passed": replaced},
    ])
    report["checks"][1]["label"] = "Direct identifiers removed or replaced"
    report["passed"] = all(check["passed"] for check in report["checks"])
    for action in report["actions"]:
        if action["column"] in primary_key:
            action.update(action="pseudonymized", changed_cells=len(output_rows))
    report["primary_key"] = {
        "columns": primary_key, "input_valid": True, "output_valid": output_valid,
        "values_replaced": replaced, "retained_rows": len(output_rows),
    }
    return output_header, output_rows


def protect_related(parent, protected_parent, child, config, child_config):
    parent_header, parent_rows = parent
    output_header, output_rows = protected_parent
    child_header, child_rows, child_columns = child
    if len(config.parent_key) != len(config.child_foreign_key):
        raise ValueError("Parent and foreign key declarations need the same number of ordered columns.")
    overlap = set(config.child_primary_key) & set(config.child_foreign_key)
    if overlap and config.child_primary_key != config.child_foreign_key:
        raise ValueError("An overlapping child primary key must match the entire ordered foreign key.")

    parent_offsets = indices(parent_header, config.parent_key)
    output_offsets = indices(output_header, config.parent_key)
    child_fk_offsets = indices(child_header, config.child_foreign_key)
    child_pk_offsets = indices(child_header, config.child_primary_key)
    original_parents = [key_at(row, parent_offsets) for row in parent_rows]
    original_parent_set = set(original_parents)
    original_child_keys = [key_at(row, child_pk_offsets) for row in child_rows]
    original_foreign_keys = [key_at(row, child_fk_offsets) for row in child_rows]
    retained_parents = [key_at(row, output_offsets) for row in output_rows]
    replacements = rewritten_keys(retained_parents)
    original_joined = sum(key in original_parent_set and all(key) for key in original_foreign_keys)

    retained_child = [row for row, key in zip(child_rows, original_foreign_keys) if key in replacements]
    child_key_names = set(config.child_primary_key) | set(config.child_foreign_key)
    working_columns = [
        {**column, "role": "other"} if column["name"] in child_key_names else column
        for column in child_columns
    ]
    key_only = not any(column["role"] == "quasi" for column in working_columns)
    child_checks = []
    if key_only:
        released_header = [name for name in child_header if name in child_key_names]
        projection = indices(child_header, released_header)
        released_child = [[row[offset] for offset in projection] for row in retained_child]
    elif not retained_child:
        released_header = [column["name"] for column in working_columns if column["role"] != "direct"]
        released_child = []
    else:
        child_report, released_header, released_child = protect(working_columns, retained_child, child_config)
        child_checks = [{"label": f"Child table / {check['label']}", "passed": check["passed"]}
                        for check in child_report["checks"]]
    released_fk_offsets = indices(released_header, config.child_foreign_key)
    released_pk_offsets = indices(released_header, config.child_primary_key)
    child_replacements = replacements if overlap else rewritten_keys(
        key_at(row, released_pk_offsets) for row in released_child
    )

    for row in output_rows:
        for offset, value in zip(output_offsets, replacements[key_at(row, output_offsets)]):
            row[offset] = value
    for row in released_child:
        old_fk, old_pk = key_at(row, released_fk_offsets), key_at(row, released_pk_offsets)
        for offset, value in zip(released_fk_offsets, replacements[old_fk]):
            row[offset] = value
        if not overlap:
            for offset, value in zip(released_pk_offsets, child_replacements[old_pk]):
                row[offset] = value

    final_parents = [key_at(row, output_offsets) for row in output_rows]
    final_parent_set = set(final_parents)
    final_child_keys = [key_at(row, released_pk_offsets) for row in released_child]
    final_joined = sum(key_at(row, released_fk_offsets) in final_parent_set for row in released_child)
    child_suppressed = len(child_rows) - len(released_child)
    checks = [
        {"label": "Input parent primary key is unique and complete", "passed": keys_valid(original_parents)},
        {"label": "Input child primary key is unique and complete", "passed": keys_valid(original_child_keys)},
        {"label": "All input foreign keys resolve", "passed": original_joined == len(child_rows)},
        {"label": "Released parent and child primary keys are unique and complete",
         "passed": keys_valid(final_parents) and keys_valid(final_child_keys)},
        {"label": "All released child foreign keys resolve", "passed": final_joined == len(released_child)},
        {"label": f"Child row suppression at or below {child_config.suppression_percent:g}%",
         "passed": child_suppressed / len(child_rows) * 100 <= child_config.suppression_percent},
        *child_checks,
    ]
    return {
        "parent_key": config.parent_key, "child_primary_key": config.child_primary_key,
        "foreign_key": config.child_foreign_key,
        "joined_before": original_joined, "joined_after": final_joined,
        "omitted_visits": child_suppressed, "key_only_child": key_only,
        "checks": checks,
    }, released_header, released_child
