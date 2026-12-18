import json
import pytest
from simulator.arena import Arena, MAP_SIZE
from simulator.contracts import Damage, Elimination, Position, Finished
from simulator import replay


def play(seed, players, duration=1440.0):
    arena = Arena(seed, players, duration)
    events = []
    while not arena.finished:
        events += arena.step()
    return arena, events


@pytest.mark.parametrize('seed', range(5))
@pytest.mark.parametrize('players', [2, 10, 40])
def test_arena_invariants(seed, players):
    arena, events = play(seed, players)
    health = {p: 100 for p in arena.players}
    dead, damage = set(), 0
    for kind, attacker, payload in events:
        assert attacker not in dead and payload['victim_id'] not in dead
        if kind == 'damage_dealt':
            Damage(**payload)
            # health is continuous per victim: each hit starts where the last one ended
            assert payload['health_before'] == health[payload['victim_id']]
            health[payload['victim_id']] = payload['health_after']
            damage += payload['damage']
        else:
            Elimination(**payload)
            assert health[payload['victim_id']] == 0
            dead.add(payload['victim_id'])
    result = arena.result()
    assert sorted(p['placement'] for p in result) == list(range(1, players + 1))
    assert sum(p['kills'] for p in result) == players - 1
    # every eliminated player lost exactly 100; the winner may also carry up to 99 damage
    assert sum(p['damage'] for p in result) == damage
    assert 100 * (players - 1) <= damage <= 100 * (players - 1) + 99
    winner = result[0]['player_id']
    assert damage - 100 * (players - 1) == 100 - health[winner]


def test_arena_is_deterministic():
    a, ea = play(11, 20)
    b, eb = play(11, 20)
    assert ea == eb and a.result() == b.result() and a.log == b.log


def test_full_lobby_finishes_within_bounds():
    arena, events = play(3, 100)
    assert arena.finished and arena.time < arena.duration + 3600
    outcomes = arena.result()
    Finished(outcomes=outcomes, expected_gameplay_count=len(events), gameplay_sequence_max=len(events),
             expected_event_ids=[str(i) for i in range(len(events))])


def test_positions_stay_on_map_and_out_of_walls():
    arena = Arena(5, 30)
    while not arena.finished:
        arena.step()
        for pid in arena.alive:
            x, y = arena.position(pid)
            Position(x=x, y=y, alive=len(arena.alive))
            assert 0 <= x <= MAP_SIZE and 0 <= y <= MAP_SIZE
            if not arena.overtime:
                assert not arena._blocked(x, y, pad=0)


def test_short_pipeline_durations_finish():
    # DURATION_SECONDS=10 in the smoke test becomes 60 simulated seconds
    for seed in range(3):
        arena, _ = play(seed, 4, duration=60)
        assert arena.finished


def test_player_bounds():
    with pytest.raises(ValueError):
        Arena(1, 1)
    with pytest.raises(ValueError):
        Arena(1, 101)
    with pytest.raises(ValueError):
        Arena(1, 4).result()


def test_replay_and_csv_export(tmp_path):
    replay.main(['--seeds', '1-2', '--players', '8', '--replays', str(tmp_path / 'r'), '--csv', str(tmp_path / 'c')])
    index = json.loads((tmp_path / 'r' / 'index.json').read_text())
    assert [m['seed'] for m in index] == [1, 2]
    doc = json.loads((tmp_path / 'r' / 'match-1.json').read_text())
    assert doc['synthetic'] and len(doc['ids']) == 8 and doc['frames'][-1][0] == doc['ended_at']
    assert all(len(f[3]) == 8 for f in doc['frames'])
    assert sum(row is not None for row in doc['frames'][-1][3]) == 1
    tables = {p.stem: p.read_text().splitlines() for p in (tmp_path / 'c').glob('*.csv')}
    assert set(tables) == {'matches', 'players', 'eliminations', 'shots', 'positions'}
    assert len(tables['matches']) == 3 and len(tables['players']) == 1 + 16 and len(tables['eliminations']) == 1 + 14


def test_parse_seeds():
    assert replay.parse_seeds('1-3,7') == [1, 2, 3, 7]
