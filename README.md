# Battleground Telemetry

**Real-time analytics for a synthetic battle-royale game: four event sources stream through Kafka and Flink into PostgreSQL and four live Apache Superset dashboards.**

![Python](https://img.shields.io/badge/python-3.11-3776AB)
![Kafka](https://img.shields.io/badge/kafka-KRaft-231F20)
![Flink](https://img.shields.io/badge/flink-1.20%20%28Java%2017%29-E6526F)
![PostgreSQL](https://img.shields.io/badge/postgres-16-4169E1)
![Apache Superset](https://img.shields.io/badge/superset-5.0-20A6C9)
![dbt](https://img.shields.io/badge/dbt-1.9-FF694B)
![Airflow](https://img.shields.io/badge/airflow-2.10-017CEE)
![Prometheus](https://img.shields.io/badge/prometheus-3.2-E6522C)
![Docker Compose](https://img.shields.io/badge/docker-compose-2496ED)

[**Project showcase page**](https://www.vishnugandarapu.in/battleground-telemetry/) · [Architecture](docs/architecture.md) · [Acceptance evidence](docs/acceptance.md) · [Demo script](docs/demo.md)

![Live Leaderboard dashboard in Apache Superset](docs/images/live-leaderboard.png)

All gameplay and server data is synthetic. There is no official PUBG affiliation or official scoring formula.

[**Explore the synthetic sample**](kaggle/README.md) · [Run the 106ms anomaly detection notebook](kaggle/notebook/106ms-streaming-telemetry.ipynb) · 100,000 match events and 24,000 labeled server readings, with no Docker setup.

## Highlights

- **Correct under messy delivery.** Out-of-order, duplicated, late and malformed events are handled explicitly. Flink validates contracts, deduplicates keyed identities with a 24-hour TTL, tracks event-time watermarks and routes rejects to a dead-letter topic. Results stay *provisional* until the immutable facts match the source manifest, then become *final*.
- **Recovers from failure.** With the Flink TaskManager killed mid-run, checkpoint-committed Kafka lag rose from 108 to 553, then drained to zero after recovery with results unchanged.
- **Measured, not claimed.** In a clean 100-player benchmark, 1,524 records were persisted with a **106 ms p95** emitted-to-processed delay. A browser test showed a new database value on an auto-refreshing dashboard **12.9 s** after it was observed.
- **Tested end to end.** 69 Python unit tests, 4 Java JUnit tests, 4 real-stack integration tests, 12 dbt models with 22 dbt tests, and a six-task Airflow maintenance DAG all passed.
- **Reproducible dashboards.** All four dashboards (24 charts) are authored in code ([`superset/bootstrap.py`](superset/bootstrap.py)), with no manual chart assembly.

## Architecture

```mermaid
flowchart LR
  SIM[Python simulator<br/>4 independent sources] --> K[Kafka KRaft]
  K --> F[Flink Java<br/>validate · dedupe · watermarks]
  F --> DLQ[Dead-letter and late topics]
  F --> P[(PostgreSQL<br/>canonical facts)]
  P --> SS[Apache Superset<br/>4 dashboards]
  P --> DBT[dbt marts and tests]
  P --> AR[Parquet archive and replay]
  AF[Airflow maintenance DAG] --> DBT
  AF --> AR
  PR[Prometheus metrics] --> P
```

## Watch a match

An original top-down arena, played by simple rule-based bots, produces the gameplay. Matches are saved as replays you can watch in the browser: [**arena replays**](https://www.vishnugandarapu.in/battleground-telemetry/arena/). Bots loot, fight whoever is in range and stay inside a shrinking safe zone. The same engine can feed the pipeline (`ENGINE=arena`) and export tidy CSV tables for practice in Excel, Tableau or pandas. See [docs/arena.md](docs/arena.md).

## Dashboards

| Live Leaderboard | Match Operations |
|---|---|
| ![Live Leaderboard](docs/images/live-leaderboard.png) | ![Match Operations](docs/images/match-operations.png) |
| Player ranks, kills, damage and placement for one run. Each row shows whether it is provisional or final. | Running vs reconciled matches, alive players, eliminations over time and manifest completeness. |
| **Server Health** | **Pipeline Reliability** |
| ![Server Health](docs/images/server-health.png) | ![Pipeline Reliability](docs/images/pipeline-reliability.png) |
| Synthetic latency p95, packet loss, CPU, memory and tick duration, with injected incident windows labelled. | Measured throughput, checkpoint-committed Kafka lag, processing delay and checkpoint duration. |

## Project status

**0.1.0-dev.2 is a development prerelease on `main`.** See [STATUS](STATUS.md) and [acceptance evidence](docs/acceptance.md) for verified results and limits. Superset is the selected dashboard surface. Tableau specifications are retained only as an optional reference.

## Run the demo

Requires Docker Compose, Python 3 and about 12 GB of memory for Docker. No paid services are used.

```sh
make bootstrap       # Build, migrations, topics, Flink submission, actual four-source smoke match
make demo            # Default 100-player run, approximately four minutes
make bi-up           # Author four real Superset dashboards automatically
make status
make scenario SCENARIO=latency-spike
make smoke           # After completion
make reconcile
make dbt
make down            # Preserve data
```

Open [Superset](http://localhost:8088). Username `admin`; password is the `SUPERSET_ADMIN_PASSWORD` value in the ignored local `.env`. Select one run in the dashboard filter; pipeline metrics have installation scope. PostgreSQL and Kafka are not exposed to the host. Admin HTTP ports bind only to loopback; keep cloud forwards private.

For an Apple Silicon host without Docker, the local test setup uses an isolated Colima profile: `colima start --profile battleground --cpu 6 --memory 12 --disk 50 --vm-type vz --mount-type virtiofs`. Docker, Compose and Colima must already be installed. Bootstrap measures the Docker VM's capacity and generates local credentials without printing them.

## Project map

- `simulator/`, `contracts/`: four independent source schedules, shared match invariants, Pydantic/versioned JSON contracts.
- `streaming/`: Flink validation, Kafka watermarks/idleness, side outputs, keyed TTL deduplication, windows, persistent checkpoints and idempotent JDBC sinks.
- `warehouse/`: canonical facts, manifest reconciliation, revisioned sessions, server windows, live mart views and separate database roles.
- `superset/`: pinned application image, secure local initialization and reproducible authoring of four dashboards; no manual chart assembly.
- `dbt/`, `orchestration/`: documented transformations/tests, historical correction and manual archive/reconcile/dbt/export DAG.
- `observability/`: actual producer/broker/consumer/database/checkpoint observations and Prometheus.
- `scripts/`, `tests/`: operations, archive/replay, faults, bounded benchmark and browser evidence.

## Validate

```sh
make test
make integration
make dbt
python -m scripts.fault_acceptance
python -m scripts.benchmark
make ops-up
# Trigger telemetry_maintenance in private Airflow UI/CLI
make ops-down
```

Browser verification: install `requirements-browser.txt`, run `python -m playwright install chromium`, then `python -m scripts.verify_superset`. Images and measured browser responses are saved under ignored `artifacts/superset/`.

[Guarantees](docs/guarantees.md) · [Metric definitions](docs/metrics.md) · [Operations](docs/operations.md) · [Superset setup](superset/README.md) · [BI decision](docs/bi-decision.md) · [90-second / three-minute demo](docs/demo.md)

This is a single-broker portfolio deployment, not a production or high-availability service. Checkpoints do not imply end-to-end exactly-once delivery. Do not interpret a quiet completed run as a failed pipeline or a periodically queried dashboard as push streaming.

## Licence

Project code is MIT licensed. See [LICENSE](LICENSE). Dependencies and container images retain their own licences. See [architecture](docs/architecture.md) for the component list.
