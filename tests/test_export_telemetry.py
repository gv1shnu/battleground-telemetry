"""Validate the committed sample and its deterministic generator together."""
import csv
from pathlib import Path

from scripts.export_telemetry import export


def test_sample(tmp_path):
    export(tmp_path)
    dataset = Path(__file__).resolve().parents[1] / "kaggle" / "data"
    for name in ("match_events.csv", "server_samples.csv"):
        assert (tmp_path / name).read_bytes() == (dataset / name).read_bytes()
    with (tmp_path / "match_events.csv").open() as f:
        for i, row in enumerate(csv.DictReader(f), 1):
            assert int(row["event_id"]) == i
            if row["event_type"] == "match_created":
                alive = 100
                victims = set()
            if row["event_type"] == "player_eliminated":
                assert row["victim_id"] not in victims
                victims.add(row["victim_id"])
                alive -= 1
            assert int(row["alive"]) == alive
            if i % 1000 == 0:
                assert row["event_type"] == "match_finished" and alive == 1
        assert i == 100_000
    with (tmp_path / "server_samples.csv").open() as f:
        previous = None
        incidents = 0
        for i, row in enumerate(csv.DictReader(f)):
            assert row["match_id"] == f"M{i // 240 + 1:03}"
            assert row["sample_time"].endswith(f":{i % 60:02}.000Z")
            assert 0 <= float(row["cpu_pct"]) <= 100
            assert 0 <= float(row["packet_loss_pct"]) <= 100
            assert min(float(row[k]) for k in ("tick_ms", "latency_p95_ms")) > 0
            key = (row["match_id"], row["incident_type"])
            incidents += int(key != previous and key[1] != "normal")
            previous = key
        assert i + 1 == 24_000 and incidents == 95
