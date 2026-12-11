from .protection import Generalization, anjana_available, protect
from .utility import evaluate_utility


def candidate_configs(columns, config):
    method = {"adaptive": "Adaptive", "fixed": "Fixed", "anjana": "ANJANA"}[config.method]
    yield f"{method} / current settings", config
    for scale in (1, 2, 4):
        if config.method != "adaptive" or config.partition_scale != scale:
            yield f"Adaptive / scale {scale}", config.model_copy(update={
                "method": "adaptive", "partition_scale": scale, "generalizations": {},
            })
    if config.method != "anjana" and anjana_available():
        yield "ANJANA / hierarchical search", config.model_copy(update={"method": "anjana", "generalizations": {}})
    quasi = [column for column in columns if column["role"] == "quasi"]
    if not quasi:
        return
    for width in (5, 10):
        yield f"Fixed / interval {width}", config.model_copy(update={
            "method": "fixed", "generalizations": {
                column["name"]: Generalization(width=width)
                if column["type"] in ("integer", "numeric") else Generalization(collapse=True)
                for column in quasi
            },
        })


def objectives(result):
    return (
        result["risk"], result["loss"], result["suppression_percent"],
        1 - result["validation_f1"] if result["validation_f1"] is not None else 2,
    )


def frontier(results):
    valid = [result for result in results if result["passed"]]
    for result in valid:
        score = objectives(result)
        result["pareto"] = not any(
            all(a <= b for a, b in zip(other, score)) and any(a < b for a, b in zip(other, score))
            for other in map(objectives, valid)
        )
    return [result for result in valid if result["pareto"]]


def optimize(columns, rows, config):
    results = []
    selected = None
    best_key = None
    qids = {column["name"] for column in columns if column["role"] == "quasi"}
    for index, (label, candidate_config) in enumerate(candidate_configs(columns, config)):
        result = {
            "id": index + 1, "label": label, "passed": False, "pareto": False,
            "risk": None, "loss": None, "suppression_percent": None, "validation_f1": None,
            "failures": [],
        }
        results.append(result)
        try:
            report, header, candidate = protect(columns, rows, candidate_config)
        except ValueError as exc:
            if index == 0:
                raise
            result["failures"] = [str(exc)]
            continue

        result.update({
            "passed": report["passed"],
            "risk": report["metrics"]["average_risk"] if report["metrics"] else None,
            "loss": sum(item["changed_cells"] for item in report["actions"] if item["column"] in qids)
                    / (len(rows) * len(qids)),
            "suppression_percent": report["suppression_percent"],
            "failures": [item["label"] for item in report["checks"] if not item["passed"]],
        })
        if result["passed"] and candidate_config.utility_target:
            utility = evaluate_utility(columns, rows, candidate_config, validation=True)
            if utility["status"] == "measured":
                result["validation_f1"] = utility["protected"]["f1"]

        # This lexicographic order always selects a non-dominated passing candidate.
        if result["passed"]:
            risk, loss, suppression, utility_loss = objectives(result)
            key = (utility_loss, loss, suppression, risk)
            if best_key is None or key < best_key:
                best_key = key
                selected = (candidate_config, report, header, candidate, result["id"])
        elif selected is None:
            selected = (candidate_config, report, header, candidate, None)

    frontier(results)
    chosen, report, header, candidate, selected_id = selected
    report["optimization"] = {"candidates": results, "selected_id": selected_id}
    return chosen, report, header, candidate
