from collections import Counter
from dataclasses import dataclass
from math import isfinite


@dataclass
class Partition:
    values: dict[int, str] | None = None
    dimension: int = 0
    boundary: tuple = ()
    left: "Partition | None" = None
    right: "Partition | None" = None

    def transform(self, row, keys):
        node = self
        while node.values is None:
            node = node.left if keys[node.dimension](row[node.dimension]) < node.boundary else node.right
        return node.values


def categorical(value):
    return value,


def numeric(value):
    if not value:
        return False, 0.0
    number = float(value)
    return isfinite(number), number if isfinite(number) else 0.0


def fit_partition(rows, columns, dimensions, minimum):
    keys = {
        index: numeric if columns[index]["type"] in ("integer", "numeric") else categorical
        for index in dimensions
    }
    leaf_count = 0

    def split(group, depth=0):
        nonlocal leaf_count
        if len(group) >= 2 * minimum and depth < 20:
            choices = []
            for index in dimensions:
                key = keys[index]
                counts = Counter(key(row[index]) for row in group)
                cumulative = 0
                cuts = []
                for boundary, count in sorted(counts.items()):
                    if minimum <= cumulative <= len(group) - minimum:
                        cuts.append((abs(len(group) - 2 * cumulative), boundary))
                    cumulative += count
                if cuts:
                    imbalance, boundary = min(cuts)
                    choices.append((imbalance, -len(counts), index, boundary))
            if choices:
                _, _, index, boundary = min(choices)
                left, right = [], []
                for row in group:
                    (left if keys[index](row[index]) < boundary else right).append(row)
                return Partition(dimension=index, boundary=boundary,
                                 left=split(left, depth + 1), right=split(right, depth + 1))

        leaf_count += 1
        values = {}
        for index in dimensions:
            distinct = {row[index] for row in group}
            if len(distinct) == 1:
                values[index] = next(iter(distinct))
            elif keys[index] is numeric and all(value and numeric(value)[0] for value in distinct):
                ordered = sorted(distinct, key=lambda value: (numeric(value), value))
                lower, upper = ordered[0], ordered[-1]
                values[index] = f"[{lower}, {upper}]"
            else:
                values[index] = f"Group {leaf_count}"
        return Partition(values=values)

    return split(rows), keys
