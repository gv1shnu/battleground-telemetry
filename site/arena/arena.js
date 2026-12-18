// Replay viewer for arena matches produced by `python -m simulator.replay`.
// Plain JavaScript, no build step. Frames are 1 simulated second apart and are interpolated.
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const canvas = $('map'), ctx = canvas.getContext('2d');
  const LOOT_COLOURS = { armour: '#5bc0eb', pistol: '#e8ad3c', smg: '#e8ad3c', shotgun: '#e8ad3c', rifle: '#e8ad3c', marksman: '#e8ad3c' };

  let R = null;            // replay document
  let t = 0, playing = false, last = 0, followed = null;
  let deaths = {}, pickups = {}, kills = [], shots = [], radii = [];

  const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
  const short = (id) => id.replace('player-', 'P');

  async function load(file) {
    playing = false; $('play').textContent = 'Play';
    R = await (await fetch(`replays/${file}`)).json();
    deaths = {}; pickups = {}; kills = []; shots = [];
    for (const e of R.events) {
      if (e.type === 'elimination') { deaths[e.victim] = e.t; kills.push(e); }
      else if (e.type === 'pickup') pickups[e.item] = e.t;
      else if (e.type === 'shot') shots.push(e);
    }
    radii = [...new Set(R.frames.map((f) => f[2][2]))];   // next-circle radius changes once per phase
    t = 0; followed = null;
    $('scrub').max = Math.ceil(R.ended_at * 10);
    draw(); panel();
  }

  // Index of the last frame at or before time `s` (frames are evenly spaced, 1 s apart).
  function frameAt(s) {
    const f = R.frames;
    let i = Math.min(f.length - 1, Math.max(0, Math.floor(s)));
    while (i > 0 && f[i][0] > s) i--;
    while (i < f.length - 1 && f[i + 1][0] <= s) i++;
    return i;
  }

  function stateAt(s) {
    const i = frameAt(s), a = R.frames[i], b = R.frames[Math.min(i + 1, R.frames.length - 1)];
    const k = b[0] > a[0] ? Math.min(1, (s - a[0]) / (b[0] - a[0])) : 0;
    const lerp = (u, v) => u + (v - u) * k;
    const zone = a[1].map((v, j) => lerp(v, b[1][j]));
    const players = a[3].map((p, j) => {
      if (!p) return null;
      const q = b[3][j];
      return q ? [lerp(p[0], q[0]), lerp(p[1], q[1]), p[2], p[3], p[4]] : p;
    });
    return { zone, next: a[2], players };
  }

  function view() {
    const W = canvas.width, scale = W / R.map.size;
    if (followed === null) return { s: scale, ox: 0, oy: 0 };
    const idx = R.ids.indexOf(followed), st = stateAt(t).players[idx];
    if (!st) return { s: scale, ox: 0, oy: 0 };
    const z = scale * 2.5;
    return { s: z, ox: W / 2 - st[0] * z, oy: W / 2 - st[1] * z };
  }

  function draw() {
    if (!R) return;
    const W = canvas.width, v = view(), X = (x) => v.ox + x * v.s, Y = (y) => v.oy + y * v.s;
    const st = stateAt(t);
    ctx.fillStyle = '#34402e'; ctx.fillRect(0, 0, W, W);
    // light grid every 100 m
    ctx.strokeStyle = 'rgba(255,255,255,.05)'; ctx.lineWidth = 1;
    for (let g = 0; g <= R.map.size; g += 100) {
      ctx.beginPath(); ctx.moveTo(X(g), Y(0)); ctx.lineTo(X(g), Y(R.map.size)); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(X(0), Y(g)); ctx.lineTo(X(R.map.size), Y(g)); ctx.stroke();
    }
    ctx.fillStyle = '#6b6457';
    for (const [x, y, w, h] of R.map.obstacles) ctx.fillRect(X(x), Y(y), w * v.s, h * v.s);
    for (const [id, kind, x, y] of R.map.loot) {
      if (pickups[id] !== undefined && pickups[id] <= t) continue;
      ctx.fillStyle = LOOT_COLOURS[kind];
      ctx.fillRect(X(x) - 2, Y(y) - 2, 4, 4);
    }
    // outside the safe zone is shaded
    const [cx, cy, r] = st.zone;
    ctx.save(); ctx.beginPath(); ctx.rect(0, 0, W, W); ctx.arc(X(cx), Y(cy), r * v.s, 0, Math.PI * 2, true);
    ctx.fillStyle = 'rgba(40,70,160,.28)'; ctx.fill('evenodd'); ctx.restore();
    ctx.strokeStyle = 'rgba(160,200,255,.9)'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(X(cx), Y(cy), r * v.s, 0, Math.PI * 2); ctx.stroke();
    ctx.setLineDash([6, 6]); ctx.strokeStyle = 'rgba(255,255,255,.7)';
    ctx.beginPath(); ctx.arc(X(st.next[0]), Y(st.next[1]), st.next[2] * v.s, 0, Math.PI * 2); ctx.stroke();
    ctx.setLineDash([]);
    // recent shots as tracers
    for (const e of shots) {
      if (e.t > t) break;
      if (t - e.t > 0.6) continue;
      ctx.strokeStyle = e.hit ? 'rgba(255,90,70,.9)' : 'rgba(255,255,255,.35)'; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.moveTo(X(e.x), Y(e.y)); ctx.lineTo(X(e.vx), Y(e.vy)); ctx.stroke();
    }
    // recent eliminations
    for (const e of kills) {
      if (e.t > t) break;
      const age = t - e.t;
      if (age > 20) continue;
      ctx.strokeStyle = `rgba(255,80,60,${1 - age / 20})`; ctx.lineWidth = 2;
      const px = X(e.x), py = Y(e.y);
      ctx.beginPath(); ctx.moveTo(px - 5, py - 5); ctx.lineTo(px + 5, py + 5); ctx.moveTo(px + 5, py - 5); ctx.lineTo(px - 5, py + 5); ctx.stroke();
    }
    // players
    const rad = Math.max(3.5, Math.min(8, v.s * 3));
    st.players.forEach((p, j) => {
      if (!p) return;
      const [x, y, hp, , armour] = p, px = X(x), py = Y(y), sel = R.ids[j] === followed;
      ctx.fillStyle = armour ? '#5bc0eb' : '#f4f1e8';
      ctx.beginPath(); ctx.arc(px, py, rad, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = hp > 60 ? '#58c46b' : hp > 30 ? '#e8c33c' : '#e85a3c'; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(px, py, rad + 2, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * hp / 100); ctx.stroke();
      if (sel) {
        ctx.strokeStyle = '#ffffff'; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(px, py, rad + 6, 0, Math.PI * 2); ctx.stroke();
        ctx.fillStyle = '#fff'; ctx.font = '600 14px system-ui'; ctx.fillText(short(R.ids[j]), px + rad + 8, py - rad);
      }
    });
    if (t >= R.ended_at) {
      ctx.fillStyle = 'rgba(0,0,0,.55)'; ctx.fillRect(0, W / 2 - 34, W, 68);
      ctx.fillStyle = '#fff'; ctx.font = '600 24px system-ui'; ctx.textAlign = 'center';
      ctx.fillText(`Winner: ${R.result[0].player_id} with ${R.result[0].kills} kills`, W / 2, W / 2 + 8);
      ctx.textAlign = 'start';
    }
  }

  function panel() {
    if (!R) return;
    const st = stateAt(t);
    const alive = st.players.filter(Boolean).length;
    $('alive').textContent = alive;
    $('phase').textContent = phaseAt(t);
    let fired = 0; for (const e of shots) { if (e.t > t) break; fired++; }
    $('shots').textContent = fired;
    $('clock').textContent = `${fmt(t)} / ${fmt(R.ended_at)}`;
    $('scrub').value = Math.round(t * 10);
    const tally = {};
    const recent = [];
    for (const e of kills) { if (e.t > t) break; tally[e.player] = (tally[e.player] || 0) + 1; recent.push(e); }
    const board = Object.entries(tally).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, 8);
    $('board').innerHTML = board.map(([id, k]) => {
      const dead = deaths[id] !== undefined && deaths[id] <= t;
      return `<li data-id="${id}" class="${id === followed ? 'sel' : ''}"><span>${id}${dead ? ' <span class="muted">(out)</span>' : ''}</span><b>${k}</b></li>`;
    }).join('') || '<li class="muted">No eliminations yet</li>';
    $('feed').innerHTML = recent.slice(-7).reverse().map((e) =>
      `<li><span><b>${short(e.player)}</b> ✕ ${short(e.victim)}</span><span>${e.weapon}, ${Math.round(e.distance)} m</span></li>`).join('');
    if (followed) {
      const j = R.ids.indexOf(followed), p = st.players[j];
      const k = tally[followed] || 0;
      $('card').innerHTML = p
        ? `<b>${followed}</b>: ${R.weapons[p[3]]}${p[4] ? ' + armour' : ''}, health ${p[2]}, kills ${k}`
        : `<b>${followed}</b> was eliminated at ${fmt(deaths[followed])} with ${k} kills. Placement ${R.result.find((o) => o.player_id === followed).placement}.`;
    } else {
      $('card').textContent = 'Click a bot on the map or in the leaderboard.';
    }
  }

  function phaseAt(s) {
    return radii.indexOf(R.frames[frameAt(s)][2][2]) + 1;
  }

  function tick(now) {
    if (playing && R) {
      t = Math.min(R.ended_at, t + (now - last) / 1000 * Number($('speed').value));
      if (t >= R.ended_at) { playing = false; $('play').textContent = 'Replay'; }
      draw(); panel();
    }
    last = now;
    requestAnimationFrame(tick);
  }

  $('play').onclick = () => {
    if (!R) return;
    if (t >= R.ended_at) t = 0;
    playing = !playing;
    $('play').textContent = playing ? 'Pause' : 'Play';
  };
  $('scrub').oninput = (e) => { t = e.target.value / 10; draw(); panel(); };
  $('match').onchange = (e) => load(e.target.value);
  $('board').onclick = (e) => {
    const li = e.target.closest('li[data-id]');
    if (li) { followed = followed === li.dataset.id ? null : li.dataset.id; draw(); panel(); }
  };
  canvas.onclick = (e) => {
    if (!R) return;
    const rect = canvas.getBoundingClientRect(), v = view();
    const mx = (e.clientX - rect.left) * canvas.width / rect.width, my = (e.clientY - rect.top) * canvas.height / rect.height;
    let best = null, bestD = 16;
    stateAt(t).players.forEach((p, j) => {
      if (!p) return;
      const d = Math.hypot(v.ox + p[0] * v.s - mx, v.oy + p[1] * v.s - my);
      if (d < bestD) { bestD = d; best = R.ids[j]; }
    });
    followed = best;
    draw(); panel();
  };
  document.addEventListener('keydown', (e) => {
    if (e.code === 'Space' && e.target === document.body) { e.preventDefault(); $('play').click(); }
    if (e.key === 'Escape') { followed = null; draw(); panel(); }
  });

  fetch('replays/index.json').then((r) => r.json()).then((list) => {
    $('match').innerHTML = list.map((m) =>
      `<option value="${m.file}">Match ${m.seed}: ${m.players} bots, ${fmt(m.length_s)}</option>`).join('');
    if (list.length) load(list[0].file);
  });
  requestAnimationFrame(tick);
})();
