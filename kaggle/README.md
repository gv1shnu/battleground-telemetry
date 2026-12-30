# Battleground Telemetry · Synthetic match events

[Kaggle dataset](https://www.kaggle.com/datasets/chaotickaggler/battleground-telemetry) · [Run the notebook on Kaggle](https://www.kaggle.com/code/chaotickaggler/106ms-streaming-telemetry-eda-anomaly-detection)

![Synthetic Battleground Telemetry with a highlighted latency spike](dataset-cover-image.png)

**Can a latency alert catch a slow game loop?** Explore 100 four-minute matches, 24,000 one-second server observations and 95 labeled incidents. [Read the executed notebook](notebook/106ms-streaming-telemetry.ipynb) for a chronological comparison of two alert rules.

## Download and replay

* [match_events.csv](data/match_events.csv) contains 100,000 events in timestamp order. Each match starts with 100 players and ends with one survivor.
* [server_samples.csv](data/server_samples.csv) contains all 240 sample times per match, including 555 seconds with no gameplay or lifecycle events across the dataset.

Open the notebook in Jupyter with NumPy, pandas and Matplotlib installed. It also runs with both files beside it or attached as a Kaggle input. To regenerate the CSVs from the repository root with Python 3.11, run `python -m scripts.export_telemetry`. The export needs only the standard library and the local simulator. Verify it with `python -m pytest -q tests/test_export_telemetry.py` after installing pytest.

## Event dictionary

| Column | Meaning |
|---|---|
| event_id | Unique integer from 1 to 100,000. Resolves simultaneous actions in playback order. |
| match_id | Match key M001 through M100, ordered by start time. |
| event_time | Synthetic UTC time with millisecond precision. |
| event_type | match_created, match_started, zone_changed, player_position_sample, damage_dealt, player_eliminated or match_finished. |
| player_id | Sampled player or attacker. Blank on match and zone rows. IDs restart in every match. |
| victim_id | Target of a hit or elimination. Blank otherwise. |
| damage | Health points removed by a hit. Blank on other rows, including eliminations. |
| x | East-west position in map units from 0 to 1,000. Present only for position samples. |
| y | North-south position in map units from 0 to 1,000. Present only for position samples. |
| alive | Remaining players after this event. Decrements on elimination, after the fatal hit. |
| phase | Zone from 1 to 5. Each lasts 48 seconds. |

## Server dictionary

| Column | Meaning |
|---|---|
| match_id | Match key shared with the event log. |
| sample_time | Start of the observed UTC second. Unique within each match. |
| server_id | Simulated host, server-1 through server-4. Each hosts 25 matches. |
| region | Synthetic deployment label, ap-south or eu-west. |
| latency_p95_ms | Inclusive 95th percentile of 20 synthetic network probes, in milliseconds. |
| packet_loss_pct | Simulated packet loss in percentage points. A value of 1 means 1%. |
| cpu_pct | Simulated CPU utilization in percent. Baseline load depends on survivors at the start of the second. |
| tick_ms | Milliseconds spent on a simulated game update. Larger values mean slower updates. |
| incident_type | Injected ground truth. normal (22,628 seconds), network (667), compute (705). Exclude this column from predictors. |

## How to use the clocks and labels

Floor event_time to the second and join on match_id plus sample_time. Count incidents on the server table to avoid weighting busy seconds more heavily. For real-time decisions at the start of a second, only use game events from earlier seconds. Split on whole matches and reset windows at each new match. The notebook fits on M001–M060, selects thresholds on M061–M080 and evaluates on M081–M100.

A labeled incident is a contiguous run of the same non-normal type within a match. The three-signal rule detected all 21 held-out incidents with a median one-second delay. Its second-level F1 was 0.885 against 0.606 for latency alone. A hit anywhere in a window counts for incident coverage, even if the detector missed part of the window.

## Source and limits

[The exporter](../scripts/export_telemetry.py) reuses the [match engine](../simulator/engine.py) for hits and eliminations. Seed 106 plus match number drives combat. Independent random streams schedule positions and health observations. The clock starts at 2026-01-01 00:00 UTC with a match every five minutes. Coordinates are independent draws, so they cannot establish player movement. Server signals use a separate offline model with jitter, ordinary bursts and 6–24 second network or compute injections. These flat tables omit delivery faults and session events. They contain no real player or server data.

The title refers to the [project's separate 106 ms processing benchmark](../docs/acceptance.md#bounded-benchmark). The synthetic network measurements cannot reproduce that benchmark. Use the sample for learning, not for claims about real-world reliability.

The dataset on Kaggle uses the [repository’s MIT license](../LICENSE). Kaggle publishes the notebook under [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0).
