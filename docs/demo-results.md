# Synthetic healthcare demo results

The built-in dataset contains 312 generated records. This run used Python 3.12, minimum K of 5, maximum suppression of 10%, and logistic regression for the diagnosis prediction task. L, T, maximum risk, and minimum utility retention were left optional for this run.

| Configuration | Average matching risk | Suppression | Changed quasi-identifier cells | Validation macro F1 | Outcome |
|---|---:|---:|---:|---:|---|
| Fixed, unchanged quasi-identifiers | 11.76% | 12.82% | 0.00% | — | Fails suppression limit |
| Adaptive, size multiplier 1 | 11.54% | 0.00% | 19.23% | 19.69% | Selected |
| Adaptive, size multiplier 2 | 6.41% | 0.00% | 64.10% | 19.14% | Valid, Pareto frontier |
| Adaptive, size multiplier 4 | 3.85% | 0.00% | 91.03% | 17.39% | Valid, Pareto frontier |
| ANJANA, hierarchical search | 9.25% | 6.41% | 33.33% | 19.32% | Valid, Pareto frontier |
| Fixed, interval width 5 | 3.21% | 0.00% | 100.00% | 12.89% | Valid |
| Fixed, interval width 10 | 1.60% | 0.00% | 100.00% | 15.64% | Valid, Pareto frontier |

The selected candidate kept all 312 records and achieved K = 6. Average matching risk fell from 15.38% to 11.54%. On the separate 78-record test partition, macro F1 fell from 32.31% to 13.76%, retaining 42.58% of the baseline. The run passed its configured privacy checks. Adding an F1 retention requirement above the measured result blocks release.

Repeat the run with the [local demo steps](../README.md#demo-workflow). These measurements describe the generated dataset and selected task. See the [official benchmark results](benchmark-results.md) for Adult and Bank Marketing.
