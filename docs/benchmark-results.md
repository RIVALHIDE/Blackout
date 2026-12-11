# Official UCI benchmark results

Both experiments used K ≥ 5, suppression ≤ 10%, logistic regression, and a fixed 25% test partition with seed 42. The optimizer ranked configurations on a separate validation partition. L, T, maximum matching risk, and minimum F1 retention were left unset for these experiments.

| Benchmark | Input rows | Protected rows | Selected method | Average matching risk, before → after | Minimum K | Held-out macro F1, before → after |
|---|---:|---:|---|---:|---:|---:|
| Adult Census | 32,561 | 32,561 | Adaptive partitioning, scale 4 | 50.54% → 2.95% | 20 | 78.03% → 76.71% |
| Bank Marketing | 45,211 | 41,255 | ANJANA hierarchical generalization | 8.04% → 3.76% | 5 | 71.09% → 71.01% |

Both releases passed the configured checks, including independent pyCANON verification of K. Suppression was 0% on Adult and 8.75% on Bank Marketing. These results describe the tested datasets and configured classifications.

- [Adult candidate metrics and final scores](adult-benchmark.json)
- [Bank Marketing candidate metrics and final scores](bank-benchmark.json)
- Barry Becker and Ronny Kohavi, UCI Adult, CC BY 4.0. [Dataset](https://archive.ics.uci.edu/dataset/2/adult)
- Sérgio Moro, Paulo Cortez, and Paulo Rita, UCI Bank Marketing, CC BY 4.0. [Dataset](https://archive.ics.uci.edu/dataset/222/bank+marketing)
