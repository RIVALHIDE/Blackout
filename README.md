# Blackout Shield

Blackout Shield is a privacy assessment and mitigation workstation for Project Blackout (FZ-3). It measures possible re-identification through shared attributes across synthetic datasets, automatically selects privacy-preserving transformations, validates primary and foreign keys, and measures analytical utility before releasing protected data.

## Demo

**[Watch the latest automatic linkage demo](docs/linkage-demo.mp4)**

The recording uses four synthetic 10 MiB CSV files. It shows automatic column mapping, related-table detection, policy selection, before-and-after risk, utility, key validation, saved results, and an incompatible reference assessment.

| Measured result | Before protection | After protection |
| --- | ---: | ---: |
| Unique matching candidates | 40,000 | 0 |
| Records above the 20% risk threshold | 100% | 0% |
| Target records | 40,000 | 40,000 |
| Parent-child joins | 40,000 | 40,000 |
| Held-out prediction accuracy | 100% | 100% |

The selected policy uses K = 5, distinct L = 2, T ≤ 0.2, ten-year age intervals and three-character postal prefixes. Suppression was zero. These results describe the synthetic test files and detected matching assumptions.

The [original submission deployment](https://blackout-pink.vercel.app/) is the hosted prototype. The updated recording and measurements use the local deployment described below.

## Features

- Automatic cross-dataset attribute matching, including common column aliases and selected partial attribute combinations.
- Batch registration of up to seven synthetic CSV or XLSX files, with automatic detection of compatible references and a supported parent-child relationship.
- Generalization, suppression, K-anonymity, distinct L-diversity and T-closeness, with automatic policy selection and manual configuration available.
- Primary key detection, replacement identifiers, foreign key integrity and retained-join validation.
- Before-and-after risk, count-query error, held-out ML utility, PDF reports, per-record risk CSV and protected CSV or related-table ZIP exports.
- Saved experiment history, single-table protection and a benchmark comparison dashboard for organizer-approved datasets.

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

After updating the project, stop the managed services, rebuild the frontend and start again:

```sh
python3 scripts/local.py stop
npm --prefix frontend run build -- --webpack
python3 scripts/local.py start
```

Logs are under `.blackout/local/`. If startup reports a port conflict, use `ss -ltnp '( sport = :3000 or sport = :8000 )'` to identify the listener. Stop the old dev server from its terminal or send `kill -TERM <PID>` after confirming it belongs to Blackout Shield.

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

### Vercel frontend deployment

Configure the Vercel project with `frontend` as its Root Directory and Next.js as its framework preset. Enable **Include source files outside of the Root Directory** because the benchmark dashboard imports results from `docs/`. The configuration in `frontend/vercel.json` runs `npm ci` and `npm run build -- --webpack` from that directory. Use the default Next.js output directory and set `BLACKOUT_API_ORIGIN` to the deployed backend URL in the project's environment variables.

## Single-dataset workflow

1. Register **Synthetic healthcare**, or upload an approved UTF-8 CSV or XLSX file. Upload accepts CSV or XLSX up to 50 MiB, with up to 50,000 rows and 100 columns. XLSX intake reads the first worksheet. The registration screen shows the selected file size and upload progress.
2. Inspect the data and confirm the column classifications. Open **Risk intelligence** to inspect findings and **Initial report** to download the PDF.
3. Open **Protection studio**, choose **Search and apply recommendation**, set minimum K to 5, and choose **diagnosis** as the prediction target. Leave the other thresholds at their defaults for the demo.
4. Use **Execution monitor** to view progress. **Optimization lab** shows measured candidates, rejected configurations, and the Pareto frontier.
5. Open **Transformation audit**, **Final report**, and **Release gate** to inspect transformations, download the report and audit files, and export the passing protected CSV.

Watch the [original submission demo](https://www.youtube.com/watch?v=wvCiX7pOEcE) or the [baseline workflow recording](docs/blackout-demo.mp4). See the [measured synthetic comparison](docs/demo-results.md) for the candidate scores and the effect of the selected configuration on held-out utility.

A repeatable fixed method for the synthetic table is a 10-year age interval with region and occupation replaced by `*`. The adaptive method learns partitions that respect a minimum leaf size. ANJANA chooses generalization levels through hierarchical K-anonymity, and pyCANON independently checks K when available. The common release gate validates the resulting dataset against the selected K, optional L/T, maximum risk and utility thresholds, and suppression limit.

In the dataset inspector, confirm the suggested primary key or choose the columns that form a composite key. Blackout validates uniqueness and completeness and replaces declared key values with fresh identifiers in the protected CSV. The final report records these checks. Use Cross-dataset risk to release related tables with consistent primary and foreign key replacements.

## Automatic cross-dataset workflow

1. Open **Cross-dataset risk** and leave **Automatic detection and protection** selected. Run the built-in synthetic hospital demo or choose **Register multiple synthetic files**.
2. Add two or more synthetic files. The first file is the release target. Use **Make release target** to select a different file if required.
3. Confirm that all files contain synthetic data and click **Register & assess automatically**. Blackout uses available confirmed classifications or detected roles, maps compatible attributes, recognizes supported key relationships and tests progressively stronger protection policies.
4. Inspect the detected relationships, tested policies, baseline and protected measurements, analytical utility and release checks in the results page.
5. Download the PDF, per-record risk CSV and passing protected CSV or related-table ZIP. Reopen saved results through **Experiment history**.

Upload limits are 50 MiB, 50,000 rows and 100 columns per file. Generated manual test files from the recording are available in `output/manual-test-datasets/10mb/` on the development machine. A smaller 200-row version is available under `output/manual-test-datasets/small/`. The `output/` directory is git-ignored. The built-in synthetic hospital dataset is included in the application.

Files without compatible attributes are marked unassessed. Zero exact joint matches are reported separately from partial matching risk. Automatic results quantify possible links under the detected attribute assumptions. Identity confirmation requires synthetic ground truth. External correlations remain outside the measured model.

Use synthetic datasets for cross-dataset linkage. Use organizer-approved benchmark data for independent privacy and utility comparisons. The application measures candidate exposure without returning real identities.

### Manual configuration

Select **Manual configuration** to choose the mapped columns and privacy thresholds yourself.

Keep **Include the related visits table** enabled to test a separate declared patient-to-visit relationship. A passing run exports both protected tables in one ZIP. The report lists primary key, foreign key, and join-count checks. The synthetic voter list serves as the assessment reference and is separate from the related visits release.

For a manual comparison, choose **Register multiple synthetic files** in **Cross-dataset risk**. Review flagged classifications, then follow **Map columns** and **Protection settings**. You can also select files already in your workspace. Use **Add reference dataset** to include up to five references total. Each runs against the same protected target. The combined view counts each target row once using its highest risk across independent comparisons. The K slider previews risk and suppression before you run the assessment. The report includes within-table and reference-based attacker assumptions, a uniqueness heatmap, per-record risk, count-query errors, and held-out accuracy when a prediction target is selected.

To also release a related table, register a separate synthetic child dataset, confirm its classifications, and declare the parent key, the corresponding ordered foreign key, and the child primary key. Composite keys can span multiple columns. A broken input or output relationship blocks the ZIP. Rows whose parent was suppressed are omitted and counted against the child suppression limit. A child without confirmed quasi-identifiers exports only its key columns.

Enable **Compare privacy settings** to compare K, K + L, and K + T using the same target table. On the built-in synthetic fixture this also adds a noisy total count and its absolute error. The private-count feature for registered datasets continues to use its query budget.

## Benchmarks

See [the measured official benchmark results](docs/benchmark-results.md). All three prepared datasets are available under **Benchmark** on the judge machine. The commands below prepare the same datasets on a fresh installation.

Prepare organizer-approved UCI ZIP archives locally, then register the prepared copies from the **Benchmark** tab. Adult uses its official `adult.data` training file and converts `?` markers to empty cells. Bank uses `bank-full.csv` and converts semicolon-delimited data to CSV. Credit Card Default uses the official XLS workbook inside its ZIP. All three comparisons use the application's seeded splits.

```sh
python -m backend.benchmarks prepare adult /path/to/adult.zip
python -m backend.benchmarks prepare bank /path/to/bank+marketing.zip
python -m backend.benchmarks prepare credit /path/to/default+of+credit+card+clients.zip
python -m backend.benchmarks compare adult
python -m backend.benchmarks compare bank
python -m backend.benchmarks compare credit
```

- Barry Becker and Ronny Kohavi, Adult, UCI Machine Learning Repository, CC BY 4.0. [Dataset and archive](https://archive.ics.uci.edu/dataset/2/adult)
- Sérgio Moro, Paulo Cortez, and Paulo Rita, Bank Marketing, UCI Machine Learning Repository, CC BY 4.0. [Dataset and archive](https://archive.ics.uci.edu/dataset/222/bank+marketing)

- I-Cheng Yeh, Default of Credit Card Clients, UCI Machine Learning Repository, CC BY 4.0. [Dataset and archive](https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients)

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

- Arvind Narayanan and Vitaly Shmatikov, Robust De-anonymization of Large Sparse Datasets. [Original paper](https://arxiv.org/abs/cs/0610105)
- Latanya Sweeney, Simple Demographics Often Identify People Uniquely. [Working paper](https://dataprivacylab.org/projects/identifiability/paper1.pdf)
- Latanya Sweeney, k-anonymity. [Original paper](https://doi.org/10.1142/S0218488502001648)
- Ashwin Machanavajjhala and collaborators, l-diversity. [Original paper](https://dl.acm.org/doi/10.1145/1217299.1217302)
- Ninghui Li and collaborators, t-closeness. [Original paper](https://ieeexplore.ieee.org/document/4221659)
- Kristen LeFevre and collaborators, Mondrian multidimensional partitioning. [Original paper](https://doi.org/10.1109/ICDE.2006.101)
- IFCA Privacy Toolbox, hierarchical anonymization and independent verification. [ANJANA](https://anjana.readthedocs.io/en/latest/) · [pyCANON](https://github.com/IFCA-Advanced-Computing/pycanon)
