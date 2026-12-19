# AnomalyBench Lab — Streaming Anomaly Benchmark

### A reproducible benchmark for streaming anomaly detection

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Dependencies](https://img.shields.io/badge/Dependencies-None-2E7D32)
![Tests](https://img.shields.io/badge/Tests-Python%20unittest-4B8BBE)
![CI](https://github.com/prannoychandola/anomalybench-lab/actions/workflows/tests.yml/badge.svg)
![License](https://img.shields.io/badge/License-MIT-green)

**Compare online anomaly detectors on the [Numenta Anomaly Benchmark (NAB) v1.1](https://github.com/numenta/NAB), inspect held-out results, and explore individual time series in a local dashboard.**

🌐 **[Live Python dashboard](https://anomalybench-live.onrender.com/)** · **[Instant static dashboard](https://prannoychandola.github.io/anomalybench-lab/)** · **[View the source repository](https://github.com/prannoychandola/anomalybench-lab)**

> **Research note:** This project is a transparent baseline study, not a state-of-the-art claim or a production alerting system. The checked-in scores are specific to the documented split and scoring setup.

---

## Project at a glance

| Dimension | Implementation |
| --- | --- |
| Core | Standard-library Python; causal streaming statistical detectors |
| Dataset | Pinned NAB v1.1: 58 series, 365,558 observations, 116 labeled windows (whole corpus) |
| Evaluation | 15 development series; thresholds frozen before evaluating 43 held-out series |
| Reproducibility | Python benchmark matches the committed reference to tolerance 1e-9 (excluding timestamps and runtime) |
| Interfaces | Local Python HTTP API, hosted WSGI API, and Python-computed static Pages dashboard |
| Result | Adaptive EWMA: NAB standard 23.51, event recall 51.2%, point F1 0.0046 |

[Python parity summary](results/python-parity-summary.json) · [Full held-out report](results/nab-v1.1-report.json) · [CI](https://github.com/prannoychandola/anomalybench-lab/actions)

## 📖 Overview

An anomaly detector needs to do more than flag unusual points. It should detect labeled events while keeping false alarms manageable. AnomalyBench Lab compares three lightweight causal baselines using a reproducible development/test split.

Thresholds are selected using development series, then frozen before evaluation on held-out series. The report and dashboard expose the trade-offs at both benchmark and individual-series level.

## ✨ Features

- 📚 Bundles 58 timestamped NAB v1.1 series, labels, profiles, attribution, and the upstream license.
- 🤖 Compares rolling robust z-score, adaptive EWMA residual, and seasonal residual detectors.
- 🔀 Creates a deterministic, category-stratified development/test split.
- 🎚️ Selects one threshold per detector on development data and applies it unchanged to test data.
- 📊 Reports NAB-style scores, event recall, alert precision, detection delay, point-level precision/recall/F1, and false-alert frequency.
- 🖥️ Provides a local dashboard with benchmark summaries, category comparisons, and series-level signal and alert views.
- 🧪 Includes Python unittest checks and complete numerical parity against the original benchmark.
- 🔒 Runs locally without API keys, external services, or third-party packages.

## 🛠️ Technology Stack

| Area | Technology |
| --- | --- |
| Runtime | Python 3.10+ |
| Language | Python (core); JavaScript (browser UI) |
| Server | Python standard-library HTTP server |
| Dashboard | HTML, CSS, and vanilla JavaScript |
| Data | NAB v1.1 time-series CSV files and JSON labels |
| Testing | Python unittest |

## 🧭 Benchmark Workflow

```text
NAB time series + labeled windows
              │
              ▼
Category-stratified development / test split
              │
              ├── Development series → choose detector thresholds
              │
              ▼
         Freeze thresholds
              │
              ▼
Held-out test series → metrics and per-series results
              │
              ▼
      JSON report + dashboard
```

The detectors use only current and past observations when generating online predictions. Threshold tuning is kept separate from the held-out test evaluation.

## 📂 Project Structure

```text
anomalybench/               Python core, full benchmark and dashboard/API/Pages export
  core.py                  Causal detectors, CSV, NAB scoring, split
  benchmark.py             Threshold selection and series bootstrap
  dashboard.py             Local HTTP server and static site export
data/nab/                  Pinned NAB source
results/                   Original reproducibility reference; generated Python report
web/                       HTML/CSS/JavaScript display layer
tests/test_python_port.py  Python tests, API/site integration and parity
Synthetic-Demo.html        Standalone historical browser-only illustration
```

## 🚀 Run Locally

Python 3.10+ is the primary runtime; no third-party Python dependencies are required.

```bash
python -m anomalybench.dashboard
```

Open http://127.0.0.1:8000. On Windows, `start.bat` also launches the Python server.

The local interface exposes `GET /api/health` for readiness, `GET /api/report` for aggregate benchmark results, and `GET /api/series` for series-level data and predictions. The static GitHub Pages dashboard uses precomputed Python output; it does not run a live Python server.

## 🧪 Reproduce and Test

```bash
python -m unittest discover -s tests -p "test_python*.py" -v
python -m anomalybench.benchmark --verify results/nab-v1.1-report.json
python -m anomalybench.dashboard --build-pages _site
```

The benchmark writes `results/nab-python-report.json` by default. The Python port was measured on all 58 NAB series and verified against the committed original report for numerical and structural parity, including bootstrap intervals, all profiles and every series. Only generation timestamps and elapsed-time measurements are excluded; floating-point tolerance is 1e-9. The original report remains a fixed regression reference. See [measured Python parity summary](results/python-parity-summary.json) for the verified results and original report fingerprint. The Python dashboard prefers the generated Python report when available and otherwise displays the original reference; fallback runtimes are from the historic Node run. The dashboard computes series predictions in Python in either case.

GitHub Actions executes Python unit tests, reproduces and verifies the full benchmark, and publishes a Python-computed static GitHub Pages dashboard. The superseded Node runtime and scripts are retained in Git history at commit 457dbda828635df9c66e3cbe91e11c4d9a6336c6, not in the active Python application. Node is not required. Browser JavaScript renders charts and handles interactions, not anomaly scoring.

## 📊 Held-Out Results

The pinned NAB v1.1 corpus contains 365,558 total observations and 116 labeled/scorable windows across 58 series. The run selects thresholds using 15 development series (36 windows) and evaluates 43 held-out series (80 windows). Test data is used only for evaluation.

| Detector | Threshold | NAB standard (95% CI) | Event recall (95% CI) | Point F1 (95% CI) | False alert episodes / 1k clean points |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rolling robust z-score | 0.995 | -195.11 (-365.608–-76.812) | 56.3% (43.2–69.6%) | 0.0450 (0.026–0.068) | 9.2 |
| Adaptive EWMA residual | 0.950 | 23.51 (10.139–36.099) | 51.2% (36.0–67.1%) | 0.0046 (0.003–0.006) | 1.6 |
| Seasonal residual (lag 48) | 0.995 | -206.81 (-390.070–-67.799) | 51.2% (37.2–65.0%) | 0.0445 (0.024–0.067) | 6.7 |

Adaptive EWMA has the highest NAB standard score on this held-out split. Point-level F1 is much lower than event recall because one alert can count as detecting a long event window, while point-level recall counts the many remaining labeled observations as missed. Rolling robust z-score and seasonal residual find slightly more events but create many more separate alerts. Alert episodes are matched one-to-one to labeled events; repeated alerts inside one event are not all counted as successful matches.

### Category results — Adaptive EWMA

| NAB category | Held-out series | NAB standard | Event recall | Point F1 | False alert episodes / 1k clean points |
| --- | ---: | ---: | ---: | ---: | ---: |
| artificialNoAnomaly | 4 | — | — | 0.0000 | 2.63 |
| artificialWithAnomaly | 5 | -3.8 | 80.0% | 0.0048 | 5.09 |
| realAWSCloudwatch | 12 | 13.1 | 50.0% | 0.0059 | 2.99 |
| realAdExchange | 5 | 44.4 | 50.0% | 0.0124 | 0.67 |
| realKnownCause | 5 | 11.8 | 16.7% | 0.0008 | 0.15 |
| realTraffic | 5 | 17.6 | 20.0% | 0.0037 | 0.25 |
| realTweets | 7 | 46.7 | 78.3% | 0.0052 | 1.25 |

The table shows between-category variation for one detector; all three detectors' category metrics are in the JSON report. The 95% intervals are deterministic series-level percentile bootstrap intervals (1,000 resamples). Normalized scores use corpus-local null/perfect baselines and are **not directly comparable** with NAB leaderboard results, which use a different threshold protocol. This is a held-out split of NAB v1.1, not new-domain validation or a state-of-the-art claim. Full thresholds, per-series and category outputs, and provenance are in [`results/nab-v1.1-report.json`](results/nab-v1.1-report.json).

## 🔬 Evaluation Notes

- **Split:** Within each NAB category, files are ordered by the SHA-256 hash of their relative paths. The first 30% are used for development; the rest are held out for testing.
- **Thresholds:** Each detector's global threshold is selected from a documented candidate list using development data only, then frozen for testing.
- **Probation:** The first 15% of each series, up to 750 observations, is excluded from scoring.
- **Point metrics:** Observations inside labeled windows count as positive. Broad windows can make point-level F1 tell a different story from event-based metrics.
- **Stream order:** Original row order is preserved for online predictions, including timestamp reversals in the source data.

## ⚠️ Limitations

These are simple statistical baselines, not deep-learning models. The held-out evaluation measures generalization to unseen series from the same benchmark, not transfer to a new domain. NAB labels and scoring windows encode benchmark-specific assumptions. The dashboard is for research and demonstration, not production alerting.

## 📚 Citation and Data License

See [CITATION.md](CITATION.md) and [data/nab/SOURCE.txt](data/nab/SOURCE.txt) for the upstream revision, attribution, and paper citation. The upstream NAB license is preserved in [data/nab/LICENSE.txt](data/nab/LICENSE.txt). Project code is MIT licensed; see [LICENSE](LICENSE).

**Reproducibility and UI:** Offset-free NAB timestamps are parsed as UTC for observations and label windows on every host. Malformed row widths and duplicate CSV headers are rejected. Rapid series changes cancel stale requests; chart downsampling retains detector alert markers. No benchmark methodology or thresholds are changed.

**Dashboard serving and parity:** `GET /api/health` reports benchmark readiness. Both the static Pages build and local HTTP API use the same series-payload builder, preserving scoring and label alignment. The server caches at most four serialized series responses, invalidating them when the report, series CSV or label file changes. HTTP integration tests exercise actual routes, static parity, cache invalidation, method rejection and missing reports. First-time computation still runs synchronously; the local demo is not a high-throughput public service.

CI additionally compares regenerated benchmark metrics and per-series results to the committed report, ignoring only elapsed-time measurements and generation timestamp (with a small floating-point tolerance). Intentional metric changes require explicit review and an updated report.

## Hosted demo

The Docker image verifies the full benchmark at build time and serves the same dashboard through a read-only Gunicorn API with one worker and two threads. It computes selected series in Python, caches up to four results, and exposes `/api/health`, `/api/report`, and `/api/series`. The Docker image is deployed at [anomalybench-live.onrender.com](https://anomalybench-live.onrender.com/) on a free Render instance. The static Pages dashboard is the instant fallback: it renders precomputed results even when the free host is asleep.

**Verified 19 December 2026 (IST):** Render built and verified the benchmark, the public health endpoint reported 58 series, and live series and detector selection worked. All nine local Python tests and [GitHub Actions project checks](https://github.com/prannoychandola/anomalybench-lab/actions/runs/50494802350) passed. The [static Pages build](https://github.com/prannoychandola/anomalybench-lab/actions/runs/50494802326) also succeeded. The free host may sleep or exhaust shared quotas; use the static dashboard for immediate access.
