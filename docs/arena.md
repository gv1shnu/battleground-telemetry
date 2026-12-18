# Arena engine and replay viewer

The arena is a small, original, top-down 2D battle-royale played by rule-based bots. It has two jobs:

1. **Something to watch.** Matches are saved as replays and played back in a static web page (`site/arena/`).
2. **Better synthetic data.** The same engine can drive the streaming pipeline, so positions, damage and eliminations come from actual movement and fights instead of random draws.

All players, weapons, maps and matches are synthetic and come from a seed. A seed always replays the same match.

## How a match works

- **Map:** 1000 × 1000 m with about 34 rectangular walls. Walls block movement and line of sight. Bots find their way around walls with A* on a 10 m grid.
- **Loot:** pistols, SMGs, shotguns, rifles, marksman rifles and armour are scattered on the map. Bots pick up anything better than what they carry. Armour reduces each hit by 30%.
- **Zone:** six phases. Each phase waits, then shrinks the safe circle into a smaller one inside it. Bots head for the next circle before it closes.
- **Fights:** a bot shoots the nearest visible enemy in weapon range. Hit chance falls with distance. Bots always return fire. The chance that a bot *starts* a fight rises each phase, which spreads eliminations across the match instead of all happening in the first minute. Badly hurt bots retreat until the late phases.
- **Ending:** if more than one bot is still alive when the last circle closes, overtime begins. Bots hunt the nearest enemy and walls stop mattering, so every match ends.

The bots are simple on purpose. The code (`simulator/arena.py`) is meant to be read and changed.

## Rules that keep the pipeline correct

The arena emits the same `damage_dealt`, `player_eliminated`, `player_position_sample` and `zone_changed` events as before, within the v1 contract. No schema, Flink or warehouse change is needed.

- Health only goes down, and every point lost comes from a shot. There is no healing.
- The zone does not deal damage. It only moves bots, so every elimination has a shooter and kills always add up to players − 1.
- Unlike the classic duel engine, the winner may finish with less than 100 health. Total damage is therefore between `(players − 1) × 100` and `(players − 1) × 100 + 99`. The dbt test `reconciled_totals` and the smoke check in `scripts/ops.py` accept that range.

## Use it

Replays and CSV tables (no Docker needed):

```sh
python -m simulator.replay --seeds 1-3 --players 100 --replays site/arena/replays --csv data/arena
python -m http.server -d site 8000      # then open http://localhost:8000/arena/
```

The CSVs are tidy tables, ready for Excel, Tableau or pandas:

| File | One row per |
|---|---|
| `matches.csv` | match: length, winner, shots, hit rate |
| `players.csv` | player per match: placement, kills, damage, final weapon, distance travelled, survival time |
| `eliminations.csv` | elimination: killer, victim, weapon, distance, position, players left |
| `shots.csv` | shot: shooter, target, weapon, hit or miss, distance |
| `positions.csv` | living player every 10 simulated seconds: position, health, weapon, inside the zone or not |

Streaming pipeline: set `ENGINE=arena` in `.env` (the default stays `classic`), then `make demo` as usual. Arena time runs six times faster than the wall clock, the same as `simulation_elapsed_seconds`, so the default 240 s run is a 24-minute match.

## Limits

- Replays are pre-recorded. The viewer does not run the game live.
- `ENGINE=arena` was checked with the producer against a stubbed Kafka client. The full Docker stack (Flink, PostgreSQL, Superset) has not been re-run with it yet, so the measured results in `STATUS.md` still refer to the classic engine.
