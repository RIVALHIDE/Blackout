# Blackout Shield

Blackout Shield is a local privacy workstation for profiling datasets, comparing anonymization methods, measuring risk and analytical utility, and controlling protected CSV export.

## 🌐 Live Demo

**Try the deployed application:** [https://blackout-pink.vercel.app/](https://blackout-pink.vercel.app/)

- Frontend hosted on Vercel
- Backend API hosted on Render
- Full functionality available online

## Run locally

From the project root on Linux, start the prepared deployment:

```sh
python3 scripts/local.py start
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000). The frontend uses port 3000 and the backend uses port 8000. Both bind to loopback.

```sh
python3 scripts/local.py status
python3 scripts/local.py stop
```

To restart after stopping, run `python3 scripts/local.py start` again. Logs are under `.blackout/local/`. If startup reports a port conflict, use `ss -ltnp '( sport = :3000 or sport = :8000 )'` to identify the listener. Stop the old dev server from its terminal or send `kill -TERM <PID>` after confirming it belongs to Blackout Shield.

### First-time setup

Use Node.js 20.9 or later and Python 3.11 or 3.12 for all methods. Python 3.13 and later support fixed and adaptive protection. ANJANA’s pinned NumPy dependency requires Python 3.12 or earlier.

From the project root:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build -- --webpack
python3 scripts/local.py start
```

The launcher uses `.blackout/runtime` when available and falls back to `.venv`. To use Docker instead, run `docker compose up --build`. The container uses Python 3.12 and stores workspace data in a local volume.

### Development

Stop the managed deployment before using the same ports for development. Start the backend in one terminal and the frontend in another:

```sh
.venv/bin/python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

```sh
npm --prefix frontend run dev
```

## Demo workflow

1. Register **Synthetic healthcare**, or upload an approved UTF-8 CSV or XLSX file. XLSX intake reads the first worksheet.
2. Inspect the data and confirm the column classifications. Open **Risk intelligence** to inspect findings and **Initial report** to download the PDF.
3. Open **Protection studio**, choose **Search and apply recommendation**, set minimum K to 5, and choose **diagnosis** as the prediction target. Leave the other thresholds at their defaults for the demo.
4. Use **Execution monitor** to view progress. **Optimization lab** shows measured candidates, rejected configurations, and the Pareto frontier.
5. Open **Transformation audit**, **Final report**, and **Release gate** to inspect transformations, download the report and audit files, and export the passing protected CSV.

Watch the [3-minute walkthrough](docs/blackout-demo.mp4). See the [measured synthetic comparison](docs/demo-results.md) for the candidate scores and the effect of the selected configuration on held-out utility.

A repeatable fixed method for the synthetic table is a 10-year age interval with region and occupation replaced by `*`. The adaptive method learns partitions that respect a minimum leaf size. ANJANA chooses generalization levels through hierarchical K-anonymity, and pyCANON independently checks K when available. The common release gate validates the resulting dataset against the selected K, optional L/T, maximum risk and utility thresholds, and suppression limit.

## Benchmarks

See [the measured official benchmark results](docs/benchmark-results.md). Both prepared datasets are available under **Benchmark** on the judge machine. The commands below prepare the same datasets on a fresh installation.

Prepare organizer-approved UCI ZIP archives locally, then register the prepared copies from the **Benchmark** tab. Adult uses its official `adult.data` training file and converts `?` markers to empty cells. Bank uses `bank-full.csv` and converts semicolon-delimited data to CSV. Both comparisons use the application's seeded splits.

```sh
python -m backend.benchmarks prepare adult /path/to/adult.zip
python -m backend.benchmarks prepare bank /path/to/bank+marketing.zip
python -m backend.benchmarks compare adult
python -m backend.benchmarks compare bank
```

- Barry Becker and Ronny Kohavi, Adult, UCI Machine Learning Repository, CC BY 4.0. [Dataset and archive](https://archive.ics.uci.edu/dataset/2/adult)
- Sérgio Moro, Paulo Cortez, and Paulo Rita, Bank Marketing, UCI Machine Learning Repository, CC BY 4.0. [Dataset and archive](https://archive.ics.uci.edu/dataset/222/bank+marketing)

## Measurement and data handling

- Matching risk is the reciprocal of equivalence-class size within the registered dataset. L counts distinct observed, non-missing values. T uses categorical total variation distance against the retained dataset distribution.
- Candidate search rejects failed privacy checks, compares risk, changed quasi-identifier cells, suppression, and validation F1 when a target is selected. The selected configuration is scored on a separate test partition. Since release checks operate on the registered dataset, the privacy screening step sees the full registered data. Feature encoders and adaptive partitions for ML are fitted only on the training partition. Holdout rows are generalized for protected scoring and kept for both models.
- Browser sessions have personal workspaces and can join shared workspaces with single-use invites. Members can access and manage datasets within a shared workspace. Keep the application on loopback. SQLite stores dataset contents and the experiment history under `.blackout/` by default. Classification changes invalidate dataset exports. Deleting a dataset removes its files, jobs, and reports from the workspace.
- The prototype runs with a single backend process. A server restart interrupts jobs in progress. Public deployment would need deployment-specific authentication, storage, retention, and operational controls.
- **Private counts** releases noisy total or filtered row counts. Each distinct query spends ε = ln 2 under single-row add/remove adjacency, with a four-query budget per workspace and identical file. Exact repeats are memoized, including after an identical re-upload. Budget entries retain the fingerprint, query hash, and noisy result after deletion. The budget covers this endpoint and exact-file scope. Conventional reports and edited copies are outside that scope. [Discrete geometric mechanism](https://salil.seas.harvard.edu/sites/g/files/omnuum4266/files/salil/files/balcer.pdf#page=14)
- Settings includes an industrial dark theme. Experiment history retains prior audit reports while the most recent passing run controls CSV release.

## Automated validation

Use the same protection engine from a CI job or scheduled local pipeline. A policy explicitly classifies every input column and sets thresholds.

```json
{
  "roles": {"age": "quasi", "region": "quasi", "diagnosis": "sensitive", "record_id": "direct"},
  "protection": {"method": "adaptive", "k": 5, "suppression_percent": 10}
}
```

```sh
python -m backend.pipeline dataset.csv policy.json output/run-001
```

Each run uses a new output directory and writes an audit JSON. A passing run exits 0 and writes the protected CSV. A blocked run exits 2. Input and policy errors exit 1.

## Verify

```sh
python -m unittest discover -s backend/tests -v
npm --prefix frontend run check
npm --prefix frontend run build -- --webpack
docker compose config --quiet
```

## Research references

- Latanya Sweeney, k-anonymity. [Original paper](https://doi.org/10.1142/S0218488502001648)
- Ashwin Machanavajjhala and collaborators, l-diversity. [Original paper](https://dl.acm.org/doi/10.1145/1217299.1217302)
- Ninghui Li and collaborators, t-closeness. [Original paper](https://ieeexplore.ieee.org/document/4221659)
- Kristen LeFevre and collaborators, Mondrian multidimensional partitioning. [Original paper](https://doi.org/10.1109/ICDE.2006.101)
- IFCA Privacy Toolbox, hierarchical anonymization and independent verification. [ANJANA](https://anjana.readthedocs.io/en/latest/) · [pyCANON](https://github.com/IFCA-Advanced-Computing/pycanon)
