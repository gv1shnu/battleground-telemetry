"""Top-down 2D arena engine: bots move, loot, fight and follow a shrinking safe zone.

Everything here is synthetic and deterministic for a given seed, so the same seed
always replays the same match. The engine emits the same gameplay events as the
classic `engine.Match` (``damage_dealt`` and ``player_eliminated``), plus real
positions, so the streaming pipeline needs no contract change.

Design choices that keep the pipeline's reconciliation rules true:
- Health only goes down (no healing), and every point of health lost comes from a shot.
- The zone does not deal damage. It pushes players together, so every elimination
  has a shooter and total kills always equal players - 1.
"""
import heapq
import math
import random
from dataclasses import dataclass

MAP_SIZE = 1000.0          # metres; matches the Position contract bounds (0..1000)
TICK = 0.5                 # simulated seconds per step
SPEED = 5.0                # metres per simulated second
VISION = 110.0             # metres a bot can see, if nothing blocks the view
PICKUP = 4.0               # metres from an item to pick it up
CELL = 10.0                # navigation grid cell size, metres


@dataclass(frozen=True)
class Weapon:
    name: str
    range: float       # metres
    damage: int        # health removed per hit, before armour
    cooldown: float    # simulated seconds between shots
    accuracy: float    # hit chance at point-blank range
    rank: int          # bots prefer a higher rank


WEAPONS = {w.name: w for w in (
    Weapon('fists', 6, 10, 0.6, 0.9, 0),
    Weapon('pistol', 60, 16, 0.7, 0.75, 1),
    Weapon('smg', 50, 11, 0.35, 0.65, 2),
    Weapon('shotgun', 22, 45, 1.3, 0.8, 3),
    Weapon('rifle', 120, 24, 0.9, 0.7, 4),
    Weapon('marksman', 220, 60, 2.6, 0.6, 5),
)}
LOOT_WEIGHTS = {'pistol': 30, 'smg': 22, 'shotgun': 16, 'rifle': 14, 'marksman': 5, 'armour': 13}
ARMOUR_FACTOR = 0.7        # armour keeps 30% of each hit
AGGRESSION = (0.004, 0.008, 0.015, 0.03, 0.08, 0.3)   # per phase, at the default 1440 s match


@dataclass
class Player:
    id: str
    x: float
    y: float
    health: int = 100
    weapon: str = 'fists'
    armour: bool = False
    cooldown: float = 0.0
    waypoint: tuple = None
    target: str = None
    travelled: float = 0.0
    looted: int = 0
    died_at: float = None
    attackers: set = None   # players who have shot at this one; bots always fire back
    path: list = None       # grid route around obstacles, used when the direct way is blocked
    path_goal: tuple = None


def _segment_hits_rect(x1, y1, x2, y2, rect):
    """Liang-Barsky clip: True if the segment passes through the rectangle."""
    rx, ry, rw, rh = rect
    t0, t1 = 0.0, 1.0
    dx, dy = x2 - x1, y2 - y1
    for p, q in ((-dx, x1 - rx), (dx, rx + rw - x1), (-dy, y1 - ry), (dy, ry + rh - y1)):
        if p == 0:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
    return True


class Arena:
    """One match. Call ``step()`` until ``finished``; then ``result()``."""

    def __init__(self, seed, count=100, duration=1440.0):
        if not 2 <= count <= 100:
            raise ValueError('players must be between 2 and 100')
        self.seed, self.count, self.duration = seed, count, float(duration)
        self.rng = random.Random(seed)
        self.time = 0.0
        self.obstacles = self._make_obstacles()
        self.loot = self._make_loot()
        n = int(MAP_SIZE // CELL)
        self.grid = [[self._blocked((i + .5) * CELL, (j + .5) * CELL, 2.0) for j in range(n)] for i in range(n)]
        self.players = {}
        for i in range(1, count + 1):
            x, y = self._open_point(40, MAP_SIZE - 40)
            self.players[f'player-{i:03d}'] = Player(f'player-{i:03d}', x, y, attackers=set())
        self.alive = list(self.players)
        self.health = {p: 100 for p in self.players}
        self.outcomes = {p: dict(player_id=p, kills=0, damage=0, placement=0) for p in self.players}
        self.log = []          # replay-only events: shots, pickups, eliminations with context
        self._plan_zones()

    # ---------- map ----------
    def _make_obstacles(self):
        rects = []
        for _ in range(34):
            w, h = self.rng.uniform(18, 70), self.rng.uniform(18, 70)
            rects.append((round(self.rng.uniform(20, MAP_SIZE - 20 - w), 1),
                          round(self.rng.uniform(20, MAP_SIZE - 20 - h), 1), round(w, 1), round(h, 1)))
        return rects

    def _blocked(self, x, y, pad=1.5):
        return any(rx - pad <= x <= rx + rw + pad and ry - pad <= y <= ry + rh + pad
                   for rx, ry, rw, rh in self.obstacles)

    def _open_point(self, lo, hi, centre=None, radius=None):
        for _ in range(500):
            if centre:
                a, r = self.rng.uniform(0, 2 * math.pi), radius * math.sqrt(self.rng.random())
                x, y = centre[0] + r * math.cos(a), centre[1] + r * math.sin(a)
            else:
                x, y = self.rng.uniform(lo, hi), self.rng.uniform(lo, hi)
            if 1 <= x <= MAP_SIZE - 1 and 1 <= y <= MAP_SIZE - 1 and not self._blocked(x, y, 3):
                return x, y
        return centre if centre else (MAP_SIZE / 2, MAP_SIZE / 2)

    def _make_loot(self):
        kinds, weights = zip(*LOOT_WEIGHTS.items())
        items = []
        for i in range(int(self.count * 1.6) + 6):
            x, y = self._open_point(15, MAP_SIZE - 15)
            items.append(dict(id=i, kind=self.rng.choices(kinds, weights)[0], x=round(x, 1), y=round(y, 1), taken=False))
        return items

    def can_see(self, a, b):
        lo_x, hi_x, lo_y, hi_y = min(a.x, b.x), max(a.x, b.x), min(a.y, b.y), max(a.y, b.y)
        for r in self.obstacles:
            if r[0] > hi_x or r[0] + r[2] < lo_x or r[1] > hi_y or r[1] + r[3] < lo_y:
                continue   # quick reject: the wall is nowhere near the line
            if _segment_hits_rect(a.x, a.y, b.x, b.y, r):
                return False
        return True

    # ---------- zone ----------
    def _plan_zones(self):
        """Six phases. Each phase waits, then shrinks to a smaller circle inside the last one."""
        radii = [MAP_SIZE * 0.72, 330, 210, 120, 60, 25, 8]
        circles = [(MAP_SIZE / 2, MAP_SIZE / 2, radii[0])]
        for r in radii[1:]:
            cx, cy, pr = circles[-1]
            nx, ny = self._open_point(0, 0, (cx, cy), max(1.0, pr - r))
            circles.append((nx, ny, r))
        self.circles = circles
        share = self.duration / (len(radii) - 1)
        # (wait_end, shrink_end) per phase; first wait is longer so players can loot
        self.schedule = [(share * k + share * 0.55, share * (k + 1)) for k in range(len(radii) - 1)]

    @property
    def phase(self):
        for k, (_, shrink_end) in enumerate(self.schedule):
            if self.time < shrink_end:
                return k + 1
        return len(self.schedule)

    @property
    def zone(self):
        """Current circle (cx, cy, r) and the circle it is shrinking towards."""
        k = self.phase - 1
        wait_end, shrink_end = self.schedule[k]
        (ax, ay, ar), (bx, by, br) = self.circles[k], self.circles[k + 1]
        f = 0.0 if self.time < wait_end else min(1.0, (self.time - wait_end) / (shrink_end - wait_end))
        current = (ax + (bx - ax) * f, ay + (by - ay) * f, ar + (br - ar) * f)
        return current, (bx, by, br)

    @property
    def zone_radius(self):
        return round(self.zone[0][2], 1)

    @property
    def aggression(self):
        """Chance per tick that a bot starts a fight with someone in range. Rises each phase."""
        return AGGRESSION[self.phase - 1] * 1440.0 / self.duration

    @property
    def overtime(self):
        """After the last circle closes, bots hunt the nearest enemy so the match always ends."""
        return self.time >= self.duration

    # ---------- bots ----------
    def _visible_enemies(self, p):
        found = []
        for other in self.alive:
            if other == p.id:
                continue
            o = self.players[other]
            d = math.hypot(o.x - p.x, o.y - p.y)
            # In the last two phases bots can hear nearby enemies even without line of sight.
            if self.overtime or (d <= VISION and (self.phase >= 5 or self.can_see(p, o))):
                found.append((d, o))
        found.sort(key=lambda t: (t[0], t[1].id))
        return found

    def _wanted_loot(self, p):
        best = None
        for item in self.loot:
            if item['taken']:
                continue
            d = math.hypot(item['x'] - p.x, item['y'] - p.y)
            if d > VISION:
                continue
            useful = (item['kind'] == 'armour' and not p.armour) or \
                     (item['kind'] in WEAPONS and WEAPONS[item['kind']].rank > WEAPONS[p.weapon].rank)
            if useful and (best is None or d < best[0]):
                best = (d, item)
        return best[1] if best else None

    def _route(self, sx, sy, tx, ty):
        """A* over the navigation grid. Returns waypoints (cell centres) ending at the target."""
        n = len(self.grid)
        cell = lambda x, y: (min(n - 1, int(x // CELL)), min(n - 1, int(y // CELL)))
        start, goal = cell(sx, sy), cell(tx, ty)
        frontier, came, cost = [(0.0, start)], {start: None}, {start: 0.0}
        while frontier:
            _, cur = heapq.heappop(frontier)
            if cur == goal:
                break
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                nx, ny = cur[0] + dx, cur[1] + dy
                if not (0 <= nx < n and 0 <= ny < n) or (self.grid[nx][ny] and (nx, ny) != goal):
                    continue
                if dx and dy and (self.grid[cur[0] + dx][cur[1]] or self.grid[cur[0]][cur[1] + dy]):
                    continue   # no cutting corners
                c = cost[cur] + (1.4142 if dx and dy else 1.0)
                if c < cost.get((nx, ny), 1e18):
                    cost[(nx, ny)], came[(nx, ny)] = c, cur
                    heapq.heappush(frontier, (c + math.hypot(goal[0] - nx, goal[1] - ny), (nx, ny)))
        if goal not in came:
            return []
        route, cur = [], came[goal]
        while cur and cur != start:
            route.append(((cur[0] + .5) * CELL, (cur[1] + .5) * CELL))
            cur = came[cur]
        return route[::-1] + [(tx, ty)]

    def _move_towards(self, p, tx, ty, away=False):
        if not away and not self.overtime:
            step = min(SPEED * TICK, math.hypot(tx - p.x, ty - p.y))
            if step > 1e-6:
                ux, uy = (tx - p.x) / step, (ty - p.y) / step
                d = math.hypot(ux, uy)
                nx, ny = p.x + ux / d * step, p.y + uy / d * step
                if p.path is None and not self._blocked(nx, ny):
                    return self._step(p, tx, ty)
            # Direct way blocked: follow (or plan) a route around the obstacles.
            if p.path is None or p.path_goal is None or math.hypot(p.path_goal[0] - tx, p.path_goal[1] - ty) > CELL * 2:
                p.path, p.path_goal = self._route(p.x, p.y, tx, ty), (tx, ty)
            while p.path and math.hypot(p.path[0][0] - p.x, p.path[0][1] - p.y) < 1.5:
                p.path.pop(0)
            if p.path:
                return self._step(p, *p.path[0])
            p.path = p.path_goal = None
        return self._step(p, tx, ty, away)

    def _step(self, p, tx, ty, away=False):
        dx, dy = tx - p.x, ty - p.y
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            return
        step = min(SPEED * TICK, dist) if not away else SPEED * TICK
        ux, uy = (dx / dist, dy / dist) if not away else (-dx / dist, -dy / dist)
        for vx, vy in ((ux, uy), (ux, 0), (0, uy), (-uy, ux), (uy, -ux)):
            nx = min(MAP_SIZE - 1, max(1, p.x + vx * step))
            ny = min(MAP_SIZE - 1, max(1, p.y + vy * step))
            if self.overtime or not self._blocked(nx, ny):
                p.travelled += math.hypot(nx - p.x, ny - p.y)
                p.x, p.y = nx, ny
                return
        p.waypoint = p.path = None   # stuck: choose somewhere else next tick

    def _pick_up(self, p):
        for item in self.loot:
            if not item['taken'] and math.hypot(item['x'] - p.x, item['y'] - p.y) <= PICKUP:
                kind = item['kind']
                if kind == 'armour' and not p.armour:
                    p.armour = True
                elif kind in WEAPONS and WEAPONS[kind].rank > WEAPONS[p.weapon].rank:
                    p.weapon = kind
                else:
                    continue
                item['taken'] = True
                p.looted += 1
                self.log.append(dict(t=self.time, type='pickup', player=p.id, item=item['id'], kind=kind))

    def _shoot(self, p, victim, distance):
        w = WEAPONS[p.weapon]
        p.cooldown = w.cooldown
        victim.attackers.add(p.id)
        hit = self.rng.random() < w.accuracy * (1 - 0.45 * distance / w.range)
        self.log.append(dict(t=self.time, type='shot', player=p.id, victim=victim.id, hit=hit, weapon=w.name,
                             x=round(p.x, 1), y=round(p.y, 1), vx=round(victim.x, 1), vy=round(victim.y, 1)))
        if not hit:
            return []
        before = victim.health
        damage = max(1, min(before, round(w.damage * (ARMOUR_FACTOR if victim.armour else 1))))
        victim.health -= damage
        self.health[victim.id] = victim.health
        self.outcomes[p.id]['damage'] += damage
        events = [('damage_dealt', p.id, dict(victim_id=victim.id, damage=damage,
                                              health_before=before, health_after=victim.health))]
        if victim.health == 0:
            placement = len(self.alive)
            self.alive.remove(victim.id)
            victim.died_at = self.time
            self.outcomes[p.id]['kills'] += 1
            self.outcomes[victim.id]['placement'] = placement
            events.append(('player_eliminated', p.id, dict(victim_id=victim.id, placement=placement, alive=len(self.alive))))
            self.log.append(dict(t=self.time, type='elimination', player=p.id, victim=victim.id, weapon=w.name,
                                 distance=round(distance, 1), placement=placement, alive=len(self.alive),
                                 x=round(victim.x, 1), y=round(victim.y, 1)))
            if len(self.alive) == 1:
                self.outcomes[self.alive[0]]['placement'] = 1
        return events

    def _think(self, p):
        """One bot decision: zone first, then fight, then loot, then wander."""
        (cx, cy, r), (nx, ny, nr) = self.zone
        outside = math.hypot(p.x - cx, p.y - cy) > r * 0.92
        heading_out = math.hypot(p.x - nx, p.y - ny) > nr * 0.9 and self.time > self.schedule[self.phase - 1][0] - 30
        enemies = self._visible_enemies(p)
        w = WEAPONS[p.weapon]
        if enemies:
            d, foe = enemies[0]
            if d <= w.range and (self.overtime or self.can_see(p, foe)):
                provoked = foe.id in p.attackers or self.overtime
                if not provoked and self.rng.random() >= self.aggression:
                    pass   # not looking for a fight this tick
                elif p.health < 30 and self.phase < 5 and not self.overtime:
                    self._move_towards(p, foe.x, foe.y, away=True)
                    return []
                elif p.cooldown <= 0:
                    return self._shoot(p, foe, d)
                else:
                    return []
        if outside or heading_out:
            tx, ty, tr = (nx, ny, nr) if heading_out else (cx, cy, r)
            if not p.waypoint or math.hypot(p.waypoint[0] - tx, p.waypoint[1] - ty) > tr * 0.8:
                p.waypoint = self._open_point(0, 0, (tx, ty), tr * 0.6)
            self._move_towards(p, *p.waypoint)
            return []
        item = self._wanted_loot(p)
        if enemies:
            d, foe = enemies[0]
            # Early on, bots avoid fights they are not equipped for; later, everyone pushes.
            confident = w.rank >= 1 and w.rank >= WEAPONS[foe.weapon].rank and p.health >= 50
            if self.overtime or (self.phase >= 4 and p.health >= 35) or (confident and not item):
                if d > w.range * 0.6:   # close in to a comfortable range, not on top of them
                    self._move_towards(p, foe.x, foe.y)
                return []
            if not item:
                self._move_towards(p, foe.x, foe.y, away=True)
                return []
        if item:
            self._move_towards(p, item['x'], item['y'])
            return []
        if not p.waypoint or math.hypot(p.waypoint[0] - p.x, p.waypoint[1] - p.y) < 3:
            p.waypoint = self._open_point(0, 0, (nx, ny), max(nr, 10) * 0.8)
        self._move_towards(p, *p.waypoint)
        return []

    # ---------- public API (same shape as engine.Match) ----------
    @property
    def finished(self):
        return len(self.alive) == 1

    def step(self):
        """Advance one tick. Returns contract events: (event_type, player_id, payload)."""
        if self.finished:
            return []
        if self.time > self.duration + 3600:
            raise RuntimeError('arena match did not finish')   # should never happen; guards an infinite loop
        events = []
        order = list(self.alive)
        self.rng.shuffle(order)
        for pid in order:
            if pid not in self.alive or self.finished:
                continue
            p = self.players[pid]
            p.cooldown = max(0.0, p.cooldown - TICK)
            events += self._think(p)
            self._pick_up(p)
        self.time = round(self.time + TICK, 3)
        return events

    def position(self, pid):
        p = self.players[pid]
        return round(p.x, 2), round(p.y, 2)

    def frame(self):
        """Compact snapshot for the replay viewer: one row per player, None once eliminated."""
        (cx, cy, r), (nx, ny, nr) = self.zone
        rows = []
        for pid in self.players:
            p = self.players[pid]
            rows.append(None if p.died_at is not None else
                        [round(p.x, 1), round(p.y, 1), p.health, WEAPONS[p.weapon].rank, int(p.armour)])
        return dict(t=self.time, zone=[round(cx, 1), round(cy, 1), round(r, 1)],
                    next=[round(nx, 1), round(ny, 1), round(nr, 1)], players=rows)

    def result(self):
        if not self.finished:
            raise ValueError('match still running')
        return sorted(self.outcomes.values(), key=lambda x: x['placement'])
