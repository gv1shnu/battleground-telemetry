"""Offline, deterministic analysis tables for the Kaggle exercise (Python 3.11)."""
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
from random import Random
from statistics import quantiles

from simulator.engine import Match

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
SEED = 106
SECONDS = 240
EVENTS = "event_id match_id event_time event_type player_id victim_id damage x y alive phase".split()
SAMPLES = ("match_id sample_time server_id region latency_p95_ms packet_loss_pct "
           "cpu_pct tick_ms incident_type").split()


def timestamp(start, ms):
    return (start + timedelta(milliseconds=ms)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def events(number, start):
    """Schedule the simulator's combat transitions alongside match and position events."""
    model = Match(seed=SEED + number)
    rng = Random(10000 + SEED + number)
    timeline = [(0, "match_created"), (1, "match_started"), (239999, "match_finished")]
    timeline.extend((max(2, i * 48000), "zone_changed") for i in range(5))
    timeline.extend((ms, "player_position_sample") for ms in rng.sample(range(3, 239500), 695))
    # Ordered hits, with variable gaps. The last elimination always precedes the finish.
    hits = sorted(rng.sample(range(200, 239400), 197)) + [239900]
    timeline.extend((ms, "combat") for ms in hits)
    seq = 0
    for ms, kind in sorted(timeline, key=lambda pair: (pair[0], pair[1] != "zone_changed")):
        if kind == "combat":
            actions = model.step()
        elif kind == "player_position_sample":
            actions = [(kind, rng.choice(model.alive),
                        dict(x=round(rng.uniform(0, 1000), 2), y=round(rng.uniform(0, 1000), 2)))]
        else:
            actions = [(kind, None, {})]
        for name, player, payload in actions:
            seq += 1
            # A fatal hit and its elimination share a clock tick. Apply the decrement
            # only on the elimination row, even though step() returns both together.
            alive = len(model.alive) + int(name == "damage_dealt" and payload["health_after"] == 0)
            yield [(number - 1) * 1000 + seq, f"M{number:03}", timestamp(start, ms), name,
                   player, payload.get("victim_id"), payload.get("damage"), payload.get("x"),
                   payload.get("y"), alive, ms // 48000 + 1]
    assert seq == 1000 and model.result()[0]["placement"] == 1


def samples(number, start, survivors):
    """One observation per second. Bursts ramp up, then recover within the label."""
    rng = Random(20000 + SEED + number)
    server = (number - 1) % 4
    region = ("ap-south", "eu-west")[server % 2]
    baseline = (29, 38, 33, 41)[server] + rng.uniform(-3, 3)
    windows = {}
    for offset in (20, 135):
        if rng.random() < .50:
            first = offset + rng.randrange(75)
            length = rng.randint(6, 24)
            kind = rng.choice(["network", "compute"])
            strength = rng.uniform(.24, 1.2)
            for i in range(length):
                windows[first + i] = kind, strength * min(1, (i+1)/4, (length-i)/4)
    jitter = 0
    for sec in range(SECONDS):
        kind, load = windows.get(sec, ("normal", 0))
        net = load if kind == "network" else 0
        compute = load if kind == "compute" else 0
        jitter = .72 * jitter + rng.gauss(0, 1.5)
        # Ordinary single-second work can also produce high readings.
        burst = rng.uniform(.15, .85) if rng.random() < .018 else 0
        probes = [baseline + jitter + rng.gauss(0, 5) + 75*net + 5*compute + 42*burst
                  for _ in range(20)]
        latency = quantiles(probes, n=100, method="inclusive")[94]
        loss = max(0, rng.gauss(.26, .20) + net*2.9 + burst*.8)
        cpu = min(99, 17 + .34*survivors[sec] + rng.gauss(0, 3) + 36*compute + 16*burst)
        tick = 9 + .055*cpu + rng.gauss(0, .9) + compute*10 + 5*burst
        yield [f"M{number:03}", timestamp(start, sec * 1000), f"server-{server+1}", region,
               round(latency, 2), round(loss, 2), round(cpu, 2), round(tick, 2), kind]


def export(folder):
    folder.mkdir(exist_ok=True, parents=True)
    with (folder / "match_events.csv").open("w", newline="", encoding="utf8") as a, \
         (folder / "server_samples.csv").open("w", newline="", encoding="utf8") as b:
        games, health = (csv.writer(f, lineterminator="\n") for f in (a, b))
        games.writerow(EVENTS)
        health.writerow(SAMPLES)
        for number in range(1, 101):
            start = START + timedelta(minutes=5*(number-1))
            losses = [0] * SECONDS
            for row in events(number, start):
                games.writerow(row)
                if row[3] == "player_eliminated":
                    second = int((datetime.fromisoformat(row[2]) - start).total_seconds())
                    losses[second] += 1
            # Use only eliminations from completed seconds for the load at each tick.
            current = 100
            alive = []
            for count in losses:
                alive.append(current)
                current -= count
            health.writerows(samples(number, start, alive))


if __name__ == "__main__":
    export(Path(__file__).resolve().parents[1] / "kaggle" / "data")
