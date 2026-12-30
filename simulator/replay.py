"""Run arena matches offline and save them as viewer replays and tidy CSV tables.

    python -m simulator.replay --seeds 1-3 --players 60 --replays site/arena/replays --csv data/arena

Replays are JSON files the static viewer (site/arena/) plays back. The CSVs are
tidy, one-row-per-thing tables meant for Excel, Tableau, pandas or a Kaggle dataset.
All data is synthetic.
"""
import argparse
import csv
import json
import math
from pathlib import Path
from simulator.arena import Arena, WEAPONS, TICK

FRAME_EVERY = 1.0        # simulated seconds between viewer frames
POSITION_EVERY = 10.0    # simulated seconds between rows in positions.csv


def play(seed, players=100, duration=1440.0):
    """Play one match to the end. Returns (arena, frames, position_rows)."""
    arena = Arena(seed, players, duration)
    frames, positions = [arena.frame()], []
    while not arena.finished:
        arena.step()
        if arena.time % FRAME_EVERY < TICK / 2 or arena.finished:
            frames.append(arena.frame())
        if arena.time % POSITION_EVERY < TICK / 2:
            (cx, cy, r), _ = arena.zone
            for pid in arena.alive:
                p = arena.players[pid]
                positions.append(dict(t=arena.time, player_id=pid, x=round(p.x, 1), y=round(p.y, 1), health=p.health,
                                      weapon=p.weapon, armour=int(p.armour), zone_phase=arena.phase,
                                      inside_zone=int(math.hypot(p.x - cx, p.y - cy) <= r)))
    return arena, frames, positions


def replay_document(arena, frames):
    ranks = sorted(WEAPONS.values(), key=lambda w: w.rank)
    return dict(
        version=1, synthetic=True, seed=arena.seed, players=arena.count, duration=arena.duration,
        map=dict(name='Amber Basin', size=1000, obstacles=arena.obstacles,
                 loot=[[i['id'], i['kind'], i['x'], i['y']] for i in arena.loot]),
        ids=list(arena.players), weapons=[w.name for w in ranks],
        frames=[[f['t'], f['zone'], f['next'], f['players']] for f in frames],
        events=arena.log, result=arena.result(), ended_at=arena.time)


def tables(arena, positions):
    match_id = f'arena-{arena.seed}'
    shots = [e for e in arena.log if e['type'] == 'shot']
    out = dict(matches=[], players=[], eliminations=[], shots=[], positions=[])
    winner = arena.result()[0]
    out['matches'].append(dict(match_id=match_id, seed=arena.seed, players=arena.count, map='Amber Basin',
                               length_s=arena.time, winner=winner['player_id'], winner_kills=winner['kills'],
                               shots=len(shots), hit_rate=round(sum(s['hit'] for s in shots) / max(1, len(shots)), 3)))
    for o in arena.result():
        p = arena.players[o['player_id']]
        out['players'].append(dict(match_id=match_id, player_id=p.id, placement=o['placement'], kills=o['kills'],
                                   damage=o['damage'], final_weapon=p.weapon, armour=int(p.armour),
                                   distance_m=round(p.travelled, 1), items_looted=p.looted,
                                   survived_s=p.died_at if p.died_at is not None else arena.time))
    for e in arena.log:
        if e['type'] == 'elimination':
            out['eliminations'].append(dict(match_id=match_id, t=e['t'], killer=e['player'], victim=e['victim'],
                                            weapon=e['weapon'], distance_m=e['distance'], placement=e['placement'],
                                            alive_after=e['alive'], x=e['x'], y=e['y']))
        elif e['type'] == 'shot':
            out['shots'].append(dict(match_id=match_id, t=e['t'], shooter=e['player'], target=e['victim'],
                                     weapon=e['weapon'], hit=int(e['hit']),
                                     distance_m=round(math.hypot(e['vx'] - e['x'], e['vy'] - e['y']), 1)))
    out['positions'] = [dict(match_id=match_id, **row) for row in positions]
    return out


def parse_seeds(text):
    seeds = []
    for part in text.split(','):
        lo, _, hi = part.partition('-')
        seeds += list(range(int(lo), int(hi or lo) + 1))
    return seeds


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--seeds', default='1', help='e.g. 7 or 1-5 or 1,4,9')
    ap.add_argument('--players', type=int, default=100)
    ap.add_argument('--duration', type=float, default=1440.0, help='simulated seconds until the last circle closes')
    ap.add_argument('--replays', type=Path, help='folder for viewer replay JSON files')
    ap.add_argument('--csv', type=Path, help='folder for CSV tables')
    args = ap.parse_args(argv)
    combined, index = {}, []
    for seed in parse_seeds(args.seeds):
        arena, frames, positions = play(seed, args.players, args.duration)
        winner = arena.result()[0]
        print(f'seed {seed}: {arena.count} players, winner {winner["player_id"]} '
              f'with {winner["kills"]} kills after {arena.time:.0f} s', flush=True)
        if args.replays:
            args.replays.mkdir(parents=True, exist_ok=True)
            name = f'match-{seed}.json'
            (args.replays / name).write_text(json.dumps(replay_document(arena, frames), separators=(',', ':')))
            index.append(dict(file=name, seed=seed, players=arena.count, winner=winner['player_id'],
                              winner_kills=winner['kills'], length_s=arena.time))
        if args.csv:
            for table, rows in tables(arena, positions).items():
                combined.setdefault(table, []).extend(rows)
    if args.replays:
        index_path = args.replays / 'index.json'
        old = json.loads(index_path.read_text()) if index_path.exists() else []
        merged = {m['file']: m for m in old + index}
        index_path.write_text(json.dumps(sorted(merged.values(), key=lambda m: m['seed']), indent=1))
    if args.csv:
        args.csv.mkdir(parents=True, exist_ok=True)
        for table, rows in combined.items():
            if rows:
                with open(args.csv / f'{table}.csv', 'w', newline='') as fh:
                    writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(rows)


if __name__ == '__main__':
    main()
