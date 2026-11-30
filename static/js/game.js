/* KLOPPARENA – Browser-Client
   Der Server rechnet alles. Dieser Client schickt nur Tasten ("input") und zeichnet die Snapshots.
   Event-Namen und Eingabe-Bits kommen aus /welcome (config.protocol, config.bits) – siehe app.py. */
(function () {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const TICK_MS = 1000 / 60;
  const INTERP_TICKS = 2.2;              // Darstellung leicht verzögert -> flüssige Bewegung
  const lsGet = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* egal */ } };

  const S = {
    cfg: null, me: null, name: null, joined: false, screen: 'join', lobby: null,
    roster: {}, order: [], map: null, mapId: null, teams: false, spectator: false,
    snaps: [], lastCd: -1, results: null, resultsUntil: 0,
    sound: lsGet('klopp_sound') !== '0', tapjump: lsGet('klopp_tapjump') === '1',
  };

  /* ------------------------------------------------------------ Hilfen */
  function el(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    if (attrs) for (const k in attrs) {
      const v = attrs[k];
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') e.className = Array.isArray(v) ? v.filter(Boolean).join(' ') : v;
      else if (k === 'style') Object.assign(e.style, v);
      else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v);
    }
    for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) e.append(kid.nodeType ? kid : String(kid));
    return e;
  }
  function toast(msg, err) {
    const box = $('toasts');
    const d = el('div', { class: err ? 'err' : null }, msg);
    box.append(d);
    while (box.children.length > 4) box.firstChild.remove();
    setTimeout(() => d.remove(), 3500);
  }
  function show(name) {
    S.screen = name;
    for (const s of ['join', 'lobby', 'game']) $('screen-' + s).classList.toggle('active', s === name);
    if (name === 'game') resize();
  }
  const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
  const lerp = (a, b, t) => a + (b - a) * t;
  function dmgColor(d) {
    const stops = [[0, [255, 255, 255]], [50, [255, 236, 120]], [100, [255, 160, 40]], [150, [255, 70, 50]], [220, [150, 20, 30]]];
    for (let i = 1; i < stops.length; i++) {
      if (d <= stops[i][0]) {
        const [a, ca] = stops[i - 1], [b, cb] = stops[i];
        const t = (d - a) / (b - a);
        return 'rgb(' + ca.map((c, j) => Math.round(lerp(c, cb[j], t))).join(',') + ')';
      }
    }
    return 'rgb(150,20,30)';
  }
  const WEAPON_ICON = { fists: '', sword: '🗡️', hammer: '🔨', spear: '🔱' };

  /* ------------------------------------------------------------ Ton (synthetisch) */
  let AC = null;
  function ac() {
    if (!S.sound) return null;
    if (!AC) { try { AC = new (window.AudioContext || window.webkitAudioContext)(); } catch (e) { return null; } }
    if (AC.state === 'suspended') AC.resume();
    return AC;
  }
  let noiseBuf = null;
  function noise(dur, vol, freq, q) {
    const a = ac(); if (!a) return;
    if (!noiseBuf) {
      noiseBuf = a.createBuffer(1, a.sampleRate * 0.5, a.sampleRate);
      const d = noiseBuf.getChannelData(0);
      for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    }
    const src = a.createBufferSource(); src.buffer = noiseBuf;
    const f = a.createBiquadFilter(); f.type = 'bandpass'; f.frequency.value = freq; f.Q.value = q || 1;
    const g = a.createGain(); g.gain.setValueAtTime(vol, a.currentTime); g.gain.exponentialRampToValueAtTime(0.001, a.currentTime + dur);
    src.connect(f); f.connect(g); g.connect(a.destination); src.start(); src.stop(a.currentTime + dur);
  }
  function tone(f0, f1, dur, type, vol, delay) {
    const a = ac(); if (!a) return;
    const t = a.currentTime + (delay || 0);
    const o = a.createOscillator(), g = a.createGain();
    o.type = type; o.frequency.setValueAtTime(f0, t); o.frequency.exponentialRampToValueAtTime(Math.max(20, f1), t + dur);
    g.gain.setValueAtTime(vol, t); g.gain.exponentialRampToValueAtTime(0.001, t + dur);
    o.connect(g); g.connect(a.destination); o.start(t); o.stop(t + dur + 0.02);
  }
  const sfx = {
    hit(force) { const k = clamp(force / 25, 0.2, 1.4); noise(0.08 + 0.1 * k, 0.25 + 0.25 * k, 900 - 300 * k, 0.8); tone(160 - 40 * k, 50, 0.12 + 0.12 * k, 'sine', 0.35 * k); },
    ko() { tone(220, 30, 0.7, 'sawtooth', 0.25); noise(0.6, 0.5, 300, 0.6); tone(880, 110, 0.5, 'square', 0.08, 0.05); },
    whoosh(v) { noise(0.12, v || 0.08, 2200, 1.5); },
    jump() { tone(300, 600, 0.08, 'triangle', 0.08); },
    pickup() { tone(660, 990, 0.08, 'square', 0.1); tone(990, 1320, 0.1, 'square', 0.08, 0.07); },
    beep(hi) { tone(hi ? 880 : 440, hi ? 880 : 440, hi ? 0.35 : 0.15, 'square', 0.12); },
    pound() { noise(0.25, 0.4, 180, 0.7); },
  };

  /* ------------------------------------------------------------ Eingabe */
  const KEYS = {
    KeyA: 'left', ArrowLeft: 'left', KeyD: 'right', ArrowRight: 'right', KeyW: 'up', ArrowUp: 'up',
    KeyS: 'down', ArrowDown: 'down', Space: 'jump', KeyJ: 'light', KeyK: 'heavy', KeyL: 'dodge',
    ShiftLeft: 'dodge', ShiftRight: 'dodge', KeyH: 'throw',
  };
  const held = new Set();
  let pressedAcc = 0, lastSentH = -1, lastSent = 0, padPrev = [];
  const bit = (a) => (S.cfg ? S.cfg.bits[a] : 0);
  const typing = (e) => e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT');

  function padState() {
    const out = new Set(), edges = new Set();
    const pads = navigator.getGamepads ? navigator.getGamepads() : [];
    const pad = Array.from(pads || []).find((p) => p && p.connected);
    if (!pad) { padPrev = []; return { out, edges }; }
    const ax = pad.axes[0] || 0, ay = pad.axes[1] || 0, b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);
    if (ax < -0.4 || b(14)) out.add('left');
    if (ax > 0.4 || b(15)) out.add('right');
    if (ay < -0.5 || b(12)) out.add('up');
    if (ay > 0.5 || b(13)) out.add('down');
    const map = { 0: 'jump', 2: 'light', 1: 'heavy', 3: 'throw', 4: 'dodge', 5: 'dodge', 6: 'dodge', 7: 'dodge' };
    const now = [];
    for (const i in map) { if (b(+i)) { out.add(map[i]); now[i] = true; if (!padPrev[i]) edges.add(map[i]); } }
    for (const d of ['left', 'right', 'up', 'down']) { if (out.has(d) && !padPrev['d' + d]) edges.add(d); now['d' + d] = out.has(d); }
    padPrev = now;
    return { out, edges };
  }

  function heldBits(pad) {
    let h = 0;
    for (const code of held) { const a = KEYS[code]; if (a) h |= bit(a); }
    for (const a of pad.out) h |= bit(a);
    return h;
  }

  function sendInput(pad) {
    if (!S.socket || !S.socket.connected || S.screen !== 'game' || S.spectator) return;
    const h = heldBits(pad || { out: new Set() });
    const now = performance.now();
    if (h !== lastSentH || pressedAcc || now - lastSent > 100) {
      S.socket.emit('input', { h: h, p: pressedAcc });
      lastSentH = h; pressedAcc = 0; lastSent = now;
    }
  }

  document.addEventListener('keydown', (e) => {
    ac();
    if (S.screen !== 'game' || typing(e)) return;
    const a = KEYS[e.code];
    if (!a) return;
    e.preventDefault();
    if (held.has(e.code)) return;
    held.add(e.code);
    pressedAcc |= bit(a);
    if (a === 'up' && S.tapjump) pressedAcc |= bit('jump');
    sendInput(lastPad);
  });
  document.addEventListener('keyup', (e) => {
    if (!held.delete(e.code)) return;
    sendInput(lastPad);
  });
  window.addEventListener('blur', () => { held.clear(); sendInput(lastPad); });
  document.addEventListener('mousedown', () => ac());
  let lastPad = { out: new Set(), edges: new Set() };

  /* ------------------------------------------------------------ Netzwerk */
  function connect() {
    if (typeof io === 'undefined') { $('join-msg').textContent = 'Socket.IO fehlt – static/js/socket.io.min.js prüfen.'; return; }
    const sock = io({ transports: ['websocket', 'polling'] });
    S.socket = sock;
    sock.on('connect', () => { if (S.name && S.joined) sock.emit('join', { name: S.name }); });
    sock.on('disconnect', () => {
      if (S.joined) toast('Verbindung zum Server verloren – versuche erneut …', true);
    });
    const H = {
      welcome(d) { S.me = d.id; S.cfg = d.config; S.joined = true; buildLegendGrid(); fillMapSelect(); show(S.screen === 'game' ? 'game' : 'lobby'); },
      lobby(d) { S.lobby = d; renderLobby(); if (d.phase === 'lobby' && S.screen === 'game') { $('results').classList.add('hidden'); show('lobby'); } },
      start: onStart,
      snap: onSnap,
      results: onResults,
      error_msg(d) { toast(d.message, true); $('join-msg').textContent = d.message; },
    };
    for (const ev in H) sock.on(ev, (d) => { try { H[ev](d || {}); } catch (e) { console.error(ev, e); } });
  }

  /* ------------------------------------------------------------ Lobby */
  function portrait(legendId, size, weapon) {
    const c = document.createElement('canvas');
    c.width = size; c.height = size;
    const g = c.getContext('2d');
    const L = S.cfg.legends[legendId];
    const w = 40 * (L.small ? 0.84 : 1), h = 72 * (L.small ? 0.84 : 1);
    g.translate(size / 2, size * 0.86);
    g.scale(size / 110, size / 110);
    drawBody(g, { color: L.color, w: w, h: h }, 1, 'i', 0, weapon || 'fists', null, 0.15, 0, null);
    return c;
  }

  function buildLegendGrid() {
    const grid = $('legend-grid');
    grid.textContent = '';
    for (const id in S.cfg.legends) {
      const L = S.cfg.legends[id];
      const bars = [['Tempo', L.speed / 1.3], ['Gewicht', L.weight / 1.3], ['Kraft', L.power / 1.15]];
      grid.append(el('div', { class: 'legend', 'data-id': id, onclick: () => S.socket.emit('pick', { legend: id }) },
        portrait(id, 90), el('b', { style: { color: L.color } }, L.name), el('div', { class: 'ttl' }, L.title),
        el('div', { class: 'desc' }, L.desc),
        bars.map(([n, v]) => el('div', { class: 'stat' }, n, el('div', { class: 'bar' }, el('i', { style: { width: Math.round(clamp(v, 0.1, 1) * 100) + '%' } })))),
        el('div', { class: 'fav' }, '★ Lieblingswaffe: ' + S.cfg.weapons[L.favorite].name + (L.air_jumps > 2 ? ' · +1 Luftsprung' : ''))));
    }
  }

  function fillMapSelect() {
    const sel = $('set-map');
    sel.textContent = '';
    for (const id in S.cfg.maps) sel.append(el('option', { value: id }, S.cfg.maps[id].name));
  }

  function renderLobby() {
    const d = S.lobby;
    if (!d || !S.cfg) return;
    const me = d.players.find((p) => p.id === S.me);
    const isHost = d.host === S.me;
    document.querySelectorAll('.legend').forEach((c) => c.classList.toggle('sel', !!me && c.getAttribute('data-id') === me.legend));
    $('team-pick').classList.toggle('hidden', !d.settings.teams);
    document.querySelectorAll('.team-btn').forEach((b) => {
      b.classList.toggle('sel', !!me && me.team === b.getAttribute('data-team'));
      b.onclick = () => S.socket.emit('pick', { team: b.getAttribute('data-team') });
    });
    const all = d.players.map((p) => Object.assign({ bot: false }, p)).concat(d.bots.map((b) => Object.assign({ bot: true }, b)));
    $('fighter-count').textContent = all.length + ' / ' + d.max;
    const list = $('fighter-list');
    list.textContent = '';
    for (const p of all) {
      const L = S.cfg.legends[p.legend];
      list.append(el('li', { class: [p.id === S.me && 'me', d.settings.teams && p.team] },
        el('span', { class: 'dot', style: { background: L.color } }),
        el('span', { class: 'nm' }, p.name), el('span', { class: 'lg' }, L.name),
        p.id === d.host && el('span', { class: 'tag-s' }, 'Host'),
        p.bot && el('span', { class: 'tag-s' }, { easy: 'leicht', normal: 'normal', hard: 'schwer' }[p.level] || p.level),
        p.bot && isHost && el('button', { class: 'btn btn-tiny', onclick: () => S.socket.emit('remove_bot', { id: p.id }) }, '✕')));
    }
    const st = d.settings;
    $('set-map').value = st.map;
    $('set-stocks').value = String(st.stocks);
    $('set-time').value = String(st.time);
    $('set-teams').checked = !!st.teams;
    $('host-box').classList.toggle('readonly', !isHost);
    $('host-note').textContent = isHost ? '(du bist Host)' : '– nur der Host ändert das';
    $('start-btn').classList.toggle('hidden', !isHost);
    $('start-btn').disabled = all.length < 2 || d.phase !== 'lobby';
    $('lobby-status').textContent = d.phase === 'game' ? '⚔️ Ein Kampf läuft gerade – du kannst zuschauen.' :
      isHost ? 'Füge Bots hinzu oder warte auf Freunde, dann starte den Kampf.' : 'Warte, bis der Host den Kampf startet …';
    const board = $('board');
    board.textContent = '';
    if (!d.board.length) board.append(el('li', null, el('span', null, 'Noch keine Kämpfe gespielt.')));
    for (const r of d.board) board.append(el('li', null, r.name + ' ', el('span', null, r.wins + ' Siege · ' + r.kos + ' KOs · ' + r.matches + ' Kämpfe')));
  }

  function bindLobby() {
    const send = () => S.socket.emit('settings', {
      map: $('set-map').value, stocks: parseInt($('set-stocks').value, 10), time: parseInt($('set-time').value, 10),
      teams: $('set-teams').checked,
    });
    ['set-map', 'set-stocks', 'set-time', 'set-teams'].forEach((id) => $(id).addEventListener('change', send));
    $('add-bot').onclick = () => S.socket.emit('add_bot', { level: $('bot-level').value });
    $('start-btn').onclick = () => { ac(); S.socket.emit('start'); };
    $('res-lobby').onclick = () => S.socket.emit('to_lobby');
    $('btn-sound').textContent = S.sound ? '🔊' : '🔇';
    $('btn-sound').onclick = () => { S.sound = !S.sound; lsSet('klopp_sound', S.sound ? '1' : '0'); $('btn-sound').textContent = S.sound ? '🔊' : '🔇'; };
    $('opt-tapjump').checked = S.tapjump;
    $('opt-tapjump').onchange = () => { S.tapjump = $('opt-tapjump').checked; lsSet('klopp_tapjump', S.tapjump ? '1' : '0'); };
    const join = () => {
      ac();
      const name = $('join-name').value.trim();
      if (name.length < 2) { $('join-msg').textContent = 'Bitte mindestens 2 Zeichen.'; return; }
      S.name = name; lsSet('klopp_name', name);
      $('join-msg').textContent = '';
      S.socket.emit('join', { name: name });
    };
    $('join-btn').onclick = join;
    $('join-name').addEventListener('keydown', (e) => { if (e.key === 'Enter') join(); });
    $('join-name').value = lsGet('klopp_name') || '';
  }

  /* ------------------------------------------------------------ Kampf: Start, Snapshots, Ereignisse */
  function onStart(d) {
    S.mapId = d.map; S.map = S.cfg.maps[d.map]; S.teams = d.teams;
    S.roster = {}; S.order = [];
    for (const r of d.roster) { S.roster[r.id] = r; S.order.push(r.id); }
    S.spectator = !S.roster[S.me];
    S.snaps = []; S.lastCd = -1; FX.reset();
    held.clear(); pressedAcc = 0; lastSentH = -1;
    cam.init = false;
    buildBackground();
    buildHud();
    $('spectator').classList.toggle('hidden', !S.spectator);
    $('results').classList.add('hidden');
    $('countdown').textContent = '';
    show('game');
  }

  function onSnap(s) {
    if (S.screen !== 'game') return;
    s.recv = performance.now();
    const list = S.snaps;
    if (list.length && s.t <= list[list.length - 1].t) return;
    list.push(s);
    if (list.length > 40) list.splice(0, list.length - 40);
    for (const e of s.e) handleEvent(e);
    const cd = s.cd > 0 ? Math.ceil(s.cd / 60) : 0;
    if (cd !== S.lastCd) {
      const c = $('countdown');
      if (cd > 0) { c.textContent = cd; sfx.beep(false); }
      else if (S.lastCd > 0) { c.textContent = 'LOS!'; sfx.beep(true); setTimeout(() => { if (c.textContent === 'LOS!') c.textContent = ''; }, 700); }
      c.classList.remove('pop'); void c.offsetWidth; c.classList.add('pop');
      S.lastCd = cd;
    }
    $('timer').textContent = s.tl >= 0 ? Math.floor(s.tl / 60) + ':' + String(s.tl % 60).padStart(2, '0') : '';
  }

  const nameOf = (id) => (S.roster[id] ? S.roster[id].name : '?');
  function handleEvent(e) {
    switch (e.k) {
      case 'hit': {
        FX.sparks(e.x, e.y, e.f);
        sfx.hit(e.f);
        if (e.v === S.me || e.a === S.me || e.f > 18) cam.shake = Math.max(cam.shake, clamp(e.f * 0.5, 2, 16));
        hitFlash[e.v] = performance.now();
        const card = hudCards[e.v];
        if (card) { card.root.classList.remove('hit'); void card.root.offsetWidth; card.root.classList.add('hit'); }
        break;
      }
      case 'ko':
        FX.ko(e.x, e.y, S.roster[e.id]);
        sfx.ko();
        cam.shake = 18;
        toast(e.by ? '💥 ' + nameOf(e.by) + ' wirft ' + nameOf(e.id) + ' raus!' : '💨 ' + nameOf(e.id) + ' ist abgestürzt.');
        break;
      case 'out': toast('☠️ ' + nameOf(e.id) + ' ist ausgeschieden.'); break;
      case 'left': toast(nameOf(e.id) + ' hat die Verbindung verloren.'); break;
      case 'jump': if (e.id === S.me) sfx.jump(); break;
      case 'swing': if (e.id === S.me) sfx.whoosh(0.07); break;
      case 'dodge': if (e.id === S.me) sfx.whoosh(0.1); break;
      case 'throw': sfx.whoosh(0.12); break;
      case 'pickup': if (e.id === S.me) sfx.pickup(); break;
      case 'pound': FX.dust(e.x, e.y, 10); sfx.pound(); cam.shake = Math.max(cam.shake, 5); break;
      case 'spawn': FX.ring(S.map.camera[0], -100, '#ffffff'); break;
      default: break;
    }
  }

  function onResults(d) {
    S.results = d;
    const myRow = d.rows.find((r) => r.id === S.me);
    $('res-title').textContent = myRow ? (myRow.won ? 'SIEG!' : 'NIEDERLAGE') : 'KAMPF VORBEI';
    const win = d.teams ? (d.winner === 'red' ? 'Team Rot' : 'Team Blau') : (d.rows[0] ? d.rows[0].name : '?');
    $('res-sub').textContent = win + ' gewinnt' + (d.reason === 'time' ? ' nach Zeit' : '') + ' · ' + Math.floor(d.seconds / 60) + ':' + String(d.seconds % 60).padStart(2, '0') + ' Min';
    const body = $('res-rows');
    body.textContent = '';
    for (const r of d.rows) {
      const L = S.cfg.legends[r.legend];
      body.append(el('tr', { class: r.won ? 'win' : null }, el('td', null, r.place + '.'),
        el('td', null, el('div', { class: 'who' }, el('span', { class: 'dot', style: { background: L.color } }), r.name + (r.bot ? ' 🤖' : ''))),
        el('td', null, r.kos), el('td', null, r.falls), el('td', null, r.dmg)));
    }
    const isHost = S.lobby && S.lobby.host === S.me;
    $('res-lobby').classList.toggle('hidden', !isHost);
    S.resultsUntil = performance.now() + 14000;
    $('results').classList.remove('hidden');
    sfx.beep(true);
  }

  /* ------------------------------------------------------------ HUD */
  const hudCards = {};
  function buildHud() {
    const hud = $('hud');
    hud.textContent = '';
    for (const k in hudCards) delete hudCards[k];
    for (const id of S.order) {
      const r = S.roster[id], L = S.cfg.legends[r.legend];
      const c = S.teams ? S.cfg.team_colors[r.team] : L.color;
      const dmg = el('div', { class: 'dmg' }, '0', el('small', null, '%'));
      const stk = el('div', { class: 'stk' }), wp = el('div', { class: 'wp' });
      const root = el('div', { class: ['card', id === S.me && 'me'], style: { '--c': c } },
        el('div', { class: 'av', style: { background: L.color } }, portrait(r.legend, 40, 'fists')),
        el('div', null, el('div', { class: 'nm' }, r.name + (r.bot ? ' 🤖' : '')), dmg, stk), wp);
      root.querySelector('.av canvas').style.width = '34px';
      hud.append(root);
      hudCards[id] = { root, dmg, stk, wp, last: '' };
    }
  }
  function updateHud(players) {
    for (const p of players) {
      const c = hudCards[p[0]];
      if (!c) continue;
      const key = p[8] + '|' + p[9] + '|' + p[10] + '|' + p[4];
      if (key === c.last) continue;
      c.last = key;
      c.dmg.firstChild.nodeValue = String(p[8]);
      c.dmg.style.color = dmgColor(p[8]);
      c.stk.textContent = '●'.repeat(Math.max(0, p[9]));
      c.wp.textContent = WEAPON_ICON[p[10]] || '';
      c.root.classList.toggle('out', p[4] === 'e');
    }
    for (const id in hudCards) if (!players.some((p) => p[0] === id)) hudCards[id].root.classList.add('out');
  }

  /* ------------------------------------------------------------ Effekte (mit festem Budget) */
  const FX = (() => {
    const mobile = Math.min(innerWidth, innerHeight) < 700;
    const BUDGET = mobile ? 80 : 160;
    let parts = [], kos = [], rings = [];
    function add(p) { if (parts.length < BUDGET) parts.push(p); }
    return {
      reset() { parts = []; kos = []; rings = []; },
      sparks(x, y, force) {
        const n = clamp(Math.round(4 + force * 0.4), 4, 14);
        for (let i = 0; i < n; i++) {
          const a = Math.random() * Math.PI * 2, sp = 3 + Math.random() * (4 + force * 0.25);
          add({ x, y, vx: Math.cos(a) * sp, vy: Math.sin(a) * sp, life: 18, max: 18, s: 3 + Math.random() * 3, c: force > 18 ? '#ffd23f' : '#ffffff', kind: 'spark' });
        }
        rings.push({ x, y, r: 8, max: 22 + force * 1.6, life: 14, c: force > 18 ? '#ffb21e' : '#ffffff' });
        if (rings.length > 12) rings.shift();
      },
      dust(x, y, n) { for (let i = 0; i < n; i++) add({ x: x + (Math.random() - 0.5) * 40, y, vx: (Math.random() - 0.5) * 5, vy: -Math.random() * 2, life: 26, max: 26, s: 8 + Math.random() * 8, c: '#cfc6b8', kind: 'dust' }); },
      ring(x, y, c) { rings.push({ x, y, r: 10, max: 70, life: 20, c }); },
      ko(x, y, info) { kos.push({ x, y, life: 50, c: info ? info.color : '#fff' }); if (kos.length > 4) kos.shift(); for (let i = 0; i < 12; i++) { const a = Math.random() * Math.PI * 2; add({ x, y, vx: Math.cos(a) * 12, vy: Math.sin(a) * 12, life: 30, max: 30, s: 6, c: '#ffffff', kind: 'spark' }); } },
      step() {
        parts = parts.filter((p) => --p.life > 0);
        for (const p of parts) { p.x += p.vx; p.y += p.vy; if (p.kind === 'spark') { p.vx *= 0.9; p.vy *= 0.9; } else { p.vx *= 0.94; p.vy -= 0.05; } }
        rings = rings.filter((r) => --r.life > 0);
        kos = kos.filter((k) => --k.life > 0);
      },
      drawWorld(g) {
        for (const r of rings) {
          const t = 1 - r.life / 20;
          g.globalAlpha = clamp(r.life / 14, 0, 1);
          g.strokeStyle = r.c; g.lineWidth = 4;
          g.beginPath(); g.arc(r.x, r.y, lerp(r.r, r.max, Math.min(1, t * 1.3)), 0, Math.PI * 2); g.stroke();
        }
        for (const p of parts) {
          g.globalAlpha = p.life / p.max;
          g.fillStyle = p.c;
          if (p.kind === 'spark') { g.fillRect(p.x - p.s / 2, p.y - p.s / 2, p.s, p.s); }
          else { g.beginPath(); g.arc(p.x, p.y, p.s * (1.4 - p.life / p.max * 0.4), 0, Math.PI * 2); g.fill(); }
        }
        g.globalAlpha = 1;
      },
      drawScreen(g, toScreen, W, H) {
        for (const k of kos) {
          const p = toScreen(k.x, k.y), t = k.life / 50;
          const cx = W / 2, cy = H / 2;
          const ang = Math.atan2(cy - p.y, cx - p.x);
          g.save();
          g.translate(p.x, p.y); g.rotate(ang);
          g.globalAlpha = t;
          const grad = g.createLinearGradient(0, 0, W, 0);
          grad.addColorStop(0, '#ffffff'); grad.addColorStop(0.2, k.c); grad.addColorStop(1, 'rgba(255,255,255,0)');
          g.fillStyle = grad;
          g.fillRect(0, -40 * t, W * 1.2, 80 * t);
          g.restore();
          if (k.life > 44) { g.globalAlpha = (k.life - 44) / 12; g.fillStyle = '#fff'; g.fillRect(0, 0, W, H); }
          g.globalAlpha = 1;
        }
      },
    };
  })();
  const hitFlash = {};

  /* ------------------------------------------------------------ Zeichnen */
  const cv = $('cv'), ctx = cv.getContext('2d');
  let W = 0, H = 0, DPR = 1;
  function resize() {
    DPR = Math.min(1.5, window.devicePixelRatio || 1);
    W = window.innerWidth; H = window.innerHeight;
    cv.width = Math.round(W * DPR); cv.height = Math.round(H * DPR);
    layoutParallax();
  }
  window.addEventListener('resize', resize);
  const cam = { x: 800, y: 450, z: 1, shake: 0, init: false };

  const THEMES = {
    dusk: { sky: ['#2b1d4f', '#8a3b5c', '#f0975c'], far: '#3a2546', near: '#24182f', block: ['#6d6a7a', '#3f3d4c'], top: '#8fd16a', plank: '#9b6b3d' },
    sky: { sky: ['#1e63b8', '#58a4e8', '#bfe4ff'], far: '#ffffff', near: '#dfefff', block: ['#b98a5a', '#7a5532'], top: '#d9b26f', plank: '#a8743f' },
    night: { sky: ['#05071a', '#141a44', '#2c2f6e'], far: '#1a1f4a', near: '#0d1030', block: ['#59607e', '#2b2f45'], top: '#7fe0ff', plank: '#6e5a84' },
  };
  let bg = null;
  function buildBackground() {
    const th = THEMES[S.map.theme] || THEMES.dusk;
    const c = document.createElement('canvas');
    c.width = 2400; c.height = 900;
    const g = c.getContext('2d');
    const rnd = (() => { let s = 7; return () => (s = (s * 16807) % 2147483647) / 2147483647; })();
    if (S.map.theme === 'sky') {
      g.fillStyle = th.far; g.globalAlpha = 0.85;
      for (let i = 0; i < 18; i++) { const x = rnd() * 2400, y = 120 + rnd() * 500, r = 40 + rnd() * 70; for (let j = 0; j < 4; j++) { g.beginPath(); g.arc(x + j * r * 0.7, y + (j % 2) * 12, r * (0.7 + rnd() * 0.4), 0, Math.PI * 2); g.fill(); } }
    } else {
      if (S.map.theme === 'night') { g.fillStyle = '#ffffff'; for (let i = 0; i < 160; i++) { g.globalAlpha = 0.3 + rnd() * 0.7; g.fillRect(rnd() * 2400, rnd() * 600, 2, 2); } g.globalAlpha = 1; g.fillStyle = '#f3f0d0'; g.beginPath(); g.arc(1700, 180, 70, 0, Math.PI * 2); g.fill(); }
      g.globalAlpha = 1;
      for (const [col, base, amp] of [[th.far, 560, 220], [th.near, 700, 160]]) {
        g.fillStyle = col; g.beginPath(); g.moveTo(0, 900);
        for (let x = 0; x <= 2400; x += 60) g.lineTo(x, base - Math.abs(Math.sin(x * 0.004 + base) * amp) - rnd() * 40);
        g.lineTo(2400, 900); g.closePath(); g.fill();
      }
      if (S.map.theme === 'dusk') { g.fillStyle = th.near; for (const x of [500, 1650]) { g.fillRect(x, 380, 70, 400); g.fillRect(x - 15, 360, 100, 30); for (let k = 0; k < 4; k++) g.fillRect(x - 15 + k * 28, 340, 16, 22); } }
    }
    bg = { c, th, ps: 0 };
    const sky = $('sky');
    sky.style.background = 'linear-gradient(180deg,' + th.sky[0] + ' 0%,' + th.sky[1] + ' 60%,' + th.sky[2] + ' 100%)';
    layoutParallax();
  }

  /* Parallax-Ebene: einmal passend skaliert zeichnen, danach nur per CSS verschieben (GPU) */
  function layoutParallax() {
    if (!bg) return;
    const ps = Math.min(W / 1600, H / 900) * 0.9;
    const pc = $('para');
    pc.width = Math.round(2400 * ps); pc.height = Math.round(900 * ps);
    pc.getContext('2d').drawImage(bg.c, 0, 0, pc.width, pc.height);
    bg.ps = ps;
  }

  function worldBounds() {
    const b = S.map.blast;
    return { x1: b[0], y1: b[1], x2: b[2], y2: b[3] };
  }

  function updateCamera(players, dt) {
    const base = Math.min(W / 1600, H / 900);
    let x1 = Infinity, y1 = Infinity, x2 = -Infinity, y2 = -Infinity;
    for (const p of players) {
      if (p[4] === 'x' || p[4] === 'e') continue;
      x1 = Math.min(x1, p[1]); x2 = Math.max(x2, p[1]); y1 = Math.min(y1, p[2] - 80); y2 = Math.max(y2, p[2]);
    }
    const st = S.map.solid;
    const sx1 = Math.min(...st.map((s) => s[0])), sx2 = Math.max(...st.map((s) => s[2])), sy = Math.min(...st.map((s) => s[1]));
    if (x1 === Infinity) { x1 = sx1; x2 = sx2; y1 = sy - 300; y2 = sy; }
    x1 = Math.min(x1, sx1 + 150); x2 = Math.max(x2, sx2 - 150); y2 = Math.max(y2, sy + 40); y1 = Math.min(y1, sy - 260);
    const pad = 180;
    const bw = x2 - x1 + pad * 2, bh = y2 - y1 + pad * 2;
    const tz = clamp(Math.min(W / (bw * base), H / (bh * base)), 0.5, 1.3);
    const tx = (x1 + x2) / 2, ty = (y1 + y2) / 2;
    if (!cam.init) { cam.x = tx; cam.y = ty; cam.z = tz; cam.init = true; }
    const k = 1 - Math.exp(-dt * 4);
    cam.x = lerp(cam.x, tx, k); cam.y = lerp(cam.y, ty, k); cam.z = lerp(cam.z, tz, k * 0.8);
    cam.shake *= Math.pow(0.0009, dt);
    if (cam.shake < 0.3) cam.shake = 0;
    return base * cam.z;
  }

  /* Körper eines Kämpfers. Koordinaten: Ursprung = Füße, Blickrichtung +x (vorher mit scale(facing) gespiegelt). */
  function drawBody(g, info, facing, st, t, weapon, move, swing, vy, outline) {
    const w = info.w, h = info.h, col = info.color;
    const run = st === 'r' ? Math.sin(t * 0.018) : 0;
    const air = st === 'a' || st === 'h';
    g.save();
    g.scale(facing, 1);
    // Beine
    g.fillStyle = '#1b1d2b';
    const lg = h * 0.26;
    g.save(); g.translate(-w * 0.18, -lg); g.rotate(air ? -0.35 : run * 0.6); g.fillRect(-5, 0, 10, lg); g.restore();
    g.save(); g.translate(w * 0.18, -lg); g.rotate(air ? 0.45 : -run * 0.6); g.fillRect(-5, 0, 10, lg); g.restore();
    // Rumpf
    const ty = -h * 0.78, th = h * 0.55;
    g.fillStyle = col;
    if (outline) { g.lineWidth = 4; g.strokeStyle = outline; }
    roundRect(g, -w / 2, ty, w, th, 12);
    g.fill();
    if (outline) g.stroke();
    g.fillStyle = 'rgba(0,0,0,0.18)';
    roundRect(g, -w / 2, ty + th * 0.55, w, th * 0.45, 10); g.fill();
    // Kopf
    const hr = w * 0.42, hy = ty - hr * 0.55;
    g.fillStyle = '#f1d3b3';
    g.beginPath(); g.arc(0, hy, hr, 0, Math.PI * 2); g.fill();
    g.fillStyle = col;
    g.beginPath(); g.arc(0, hy - hr * 0.25, hr * 1.02, Math.PI * 1.05, Math.PI * 1.95); g.fill();
    // Augen
    g.fillStyle = '#16131f';
    const blink = st === 'h';
    if (blink) { g.fillRect(hr * 0.1, hy - 2, 8, 3); g.fillRect(hr * 0.55, hy - 2, 7, 3); }
    else { g.fillRect(hr * 0.15, hy - 4, 5, 8); g.fillRect(hr * 0.6, hy - 4, 5, 8); }
    // Waffe / Faust
    g.save();
    g.translate(w * 0.32, ty + th * 0.35);
    g.rotate(swing);
    drawWeapon(g, weapon, col);
    g.restore();
    g.restore();
  }

  function roundRect(g, x, y, w, h, r) {
    g.beginPath();
    g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r);
    g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
  }

  function drawWeapon(g, wp, col) {
    switch (wp) {
      case 'sword':
        g.fillStyle = '#5a3a1e'; g.fillRect(-4, -3, 12, 6);
        g.fillStyle = '#d9a43a'; g.fillRect(7, -9, 5, 18);
        g.fillStyle = '#dfe8f5'; g.beginPath(); g.moveTo(12, -4); g.lineTo(62, -3); g.lineTo(70, 0); g.lineTo(62, 3); g.lineTo(12, 4); g.closePath(); g.fill();
        break;
      case 'hammer':
        g.fillStyle = '#6b4523'; g.fillRect(-4, -3, 50, 6);
        g.fillStyle = '#8d9aa8'; g.fillRect(40, -15, 22, 30);
        g.fillStyle = '#6c7784'; g.fillRect(40, -15, 6, 30);
        break;
      case 'spear':
        g.fillStyle = '#7a5530'; g.fillRect(-20, -3, 82, 5);
        g.fillStyle = '#e8c55a'; g.beginPath(); g.moveTo(62, -8); g.lineTo(84, 0); g.lineTo(62, 8); g.closePath(); g.fill();
        break;
      default:
        g.fillStyle = col; g.beginPath(); g.arc(6, 0, 9, 0, Math.PI * 2); g.fill();
        g.strokeStyle = 'rgba(0,0,0,0.35)'; g.lineWidth = 2; g.stroke();
    }
  }

  const UPWARD = { ulight: 1, uair: 1, nsig: 1, recovery: 1 };
  const DOWNWARD = { dlight: 1, dair: 1, gpound: 1, dsig: 1 };
  function moveFrames(mv, weapon) {
    const m = S.cfg.moves[mv], sp = S.cfg.weapons[weapon].speed;
    return { m, s: Math.max(2, Math.round(m.s * sp)), a: m.a, r: Math.max(4, Math.round(m.r * sp)) };
  }
  function swingAngle(mv, mt, weapon) {
    if (!mv) return 0.15;
    const { s, a } = moveFrames(mv, weapon);
    let p;
    if (mt < s) p = -0.25 * (mt / s); else if (mt < s + a) p = (mt - s) / a; else p = 1;
    const [from, to] = UPWARD[mv] ? [1.1, -1.7] : DOWNWARD[mv] ? [-0.9, 1.5] : [-1.6, 0.5];
    return lerp(from, to, clamp(p, -0.25, 1));
  }
  function hitboxOf(p, info) {
    const [, x, y, f, , mv, , , , , wp] = p;
    const m = S.cfg.moves[mv];
    let [dx, dy, w, h] = m.box;
    const reach = S.cfg.weapons[wp].reach * (m.reach || 0);
    w += reach;
    const cx = (dx === 0 || m.radial) ? x + f * dx : x + f * (dx + reach / 2);
    const cy = y - info.h / 2 + dy;
    return [cx, cy, w, h];
  }

  function drawFighter(g, p, now) {
    const [id, x, y, f, st, mv, mt, ch, , , wp, inv, , vx, vy] = p;
    if (st === 'x' || st === 'e') return;
    const info = S.roster[id];
    if (!info) return;
    // Angriffs-Schwung (Hitbox als Sichel)
    if (st === 'm' && mv) {
      const { s, a } = moveFrames(mv, wp);
      if (mt >= s && mt < s + a) {
        const [cx, cy, w, h] = hitboxOf(p, info);
        g.globalAlpha = 0.5 * (1 - (mt - s) / a) + 0.15;
        g.fillStyle = '#ffffff';
        g.beginPath(); g.ellipse(cx, cy, w / 2, h / 2, 0, 0, Math.PI * 2); g.fill();
        g.globalAlpha = 1;
      } else if (mt < s && ch > 0) {
        const pulse = 0.5 + 0.5 * Math.sin(now * 0.03);
        g.strokeStyle = '#ffd23f'; g.lineWidth = 3; g.globalAlpha = 0.4 + 0.5 * pulse;
        g.beginPath(); g.arc(x, y - info.h / 2, 40 + ch * 0.8, 0, Math.PI * 2); g.stroke();
        g.globalAlpha = 1;
      }
    }
    g.save();
    g.translate(x, y);
    if (st === 'd') g.globalAlpha = 0.4;
    else if (inv && st !== 'd') g.globalAlpha = 0.55 + 0.35 * Math.sin(now * 0.025);
    if (st === 'h') g.rotate(clamp(vx * 0.025, -0.5, 0.5));
    if (st === 'a' || st === 'h') { const k = clamp(1 + Math.abs(vy) * 0.008, 1, 1.12); g.scale(1 / k, k); }
    const outline = S.teams ? S.cfg.team_colors[info.team] : (id === S.me ? '#ffb21e' : null);
    drawBody(g, info, f, st, now + x * 3, wp, mv, swingAngle(st === 'm' ? mv : null, mt, wp), vy, outline);
    const fl = hitFlash[id];
    if (fl && now - fl < 90) {
      g.globalAlpha = 0.7; g.fillStyle = '#fff';
      roundRect(g, -info.w / 2 - 3, -info.h - 6, info.w + 6, info.h + 6, 14); g.fill();
    }
    g.restore();
    g.globalAlpha = 1;
  }

  function drawNames(g, players, toScreen) {
    g.font = '700 13px "Segoe UI", system-ui, sans-serif';
    g.textAlign = 'center';
    for (const p of players) {
      if (p[4] === 'x' || p[4] === 'e') continue;
      const info = S.roster[p[0]];
      if (!info) continue;
      const s = toScreen(p[1], p[2] - info.h - 18);
      if (s.x < -50 || s.x > W + 50 || s.y < -30 || s.y > H + 30) continue;
      const col = S.teams ? S.cfg.team_colors[info.team] : info.color;
      g.fillStyle = 'rgba(0,0,0,0.55)';
      const tw = g.measureText(info.name).width + 10;
      g.fillRect(s.x - tw / 2, s.y - 13, tw, 17);
      g.fillStyle = p[0] === S.me ? '#ffb21e' : col;
      g.fillText(info.name, s.x, s.y);
      if (p[0] === S.me) { g.beginPath(); g.moveTo(s.x - 7, s.y + 6); g.lineTo(s.x + 7, s.y + 6); g.lineTo(s.x, s.y + 13); g.fill(); }
    }
  }

  function drawOffscreen(g, players, toScreen) {
    for (const p of players) {
      if (p[4] === 'x' || p[4] === 'e') continue;
      const info = S.roster[p[0]];
      if (!info) continue;
      const s = toScreen(p[1], p[2] - info.h / 2);
      const m = 34;
      if (s.x >= -10 && s.x <= W + 10 && s.y >= -10 && s.y <= H + 10) continue;
      const cx = clamp(s.x, m, W - m), cy = clamp(s.y, m, H - m - 70);
      const ang = Math.atan2(s.y - cy, s.x - cx);
      g.fillStyle = 'rgba(0,0,0,0.6)';
      g.beginPath(); g.arc(cx, cy, 24, 0, Math.PI * 2); g.fill();
      g.strokeStyle = S.teams ? S.cfg.team_colors[info.team] : info.color; g.lineWidth = 4; g.stroke();
      g.fillStyle = g.strokeStyle;
      g.save(); g.translate(cx, cy); g.rotate(ang);
      g.beginPath(); g.moveTo(30, 0); g.lineTo(22, -7); g.lineTo(22, 7); g.closePath(); g.fill(); g.restore();
      g.fillStyle = dmgColor(p[8]); g.font = '400 15px Impact, sans-serif'; g.textAlign = 'center';
      g.fillText(p[8] + '%', cx, cy + 5);
    }
  }

  function drawStage(g) {
    const th = bg.th;
    for (const [x1, y1, x2, y2] of S.map.solid) {
      const grad = g.createLinearGradient(0, y1, 0, y2);
      grad.addColorStop(0, th.block[0]); grad.addColorStop(1, th.block[1]);
      g.fillStyle = grad;
      g.fillRect(x1, y1, x2 - x1, y2 - y1);
      g.fillStyle = 'rgba(0,0,0,0.25)';
      for (let x = x1 + 40; x < x2; x += 80) g.fillRect(x, y1 + 18, 3, y2 - y1 - 18);
      g.fillStyle = th.top;
      g.fillRect(x1 - 4, y1 - 4, x2 - x1 + 8, 12);
      g.fillStyle = 'rgba(255,255,255,0.25)';
      g.fillRect(x1 - 4, y1 - 4, x2 - x1 + 8, 3);
    }
    for (const [x1, x2, y] of S.map.soft) {
      g.fillStyle = th.plank;
      g.fillRect(x1, y, x2 - x1, 12);
      g.fillStyle = 'rgba(0,0,0,0.3)';
      for (let x = x1 + 30; x < x2; x += 34) g.fillRect(x, y, 2, 12);
      g.fillStyle = 'rgba(255,255,255,0.22)'; g.fillRect(x1, y, x2 - x1, 3);
    }
  }

  function drawItems(g, items, now) {
    for (const [, kind, x, y, st, life] of items) {
      if (st === 'g' && life < 180 && Math.floor(now / 120) % 2) continue;
      g.save();
      g.translate(x, y);
      if (st !== 't') { g.fillStyle = 'rgba(255,210,63,0.18)'; g.beginPath(); g.arc(0, 0, 26 + Math.sin(now * 0.006) * 3, 0, Math.PI * 2); g.fill(); }
      g.rotate(st === 't' ? now * 0.03 : -0.8);
      g.translate(-30, 0);
      drawWeapon(g, kind, '#fff');
      g.restore();
    }
  }

  /* Interpolation zwischen zwei Snapshots anhand der Server-Ticks */
  function renderState(now) {
    const L = S.snaps;
    if (!L.length) return null;
    const last = L[L.length - 1];
    const est = last.t + Math.min(4, (now - last.recv) / TICK_MS);
    const rt = est - INTERP_TICKS;
    let a = L[0], b = L[0];
    if (rt >= last.t) { a = b = last; }
    else {
      for (let i = L.length - 1; i > 0; i--) { if (L[i - 1].t <= rt) { a = L[i - 1]; b = L[i]; break; } }
    }
    const span = b.t - a.t;
    const k = span > 0 ? clamp((rt - a.t) / span, 0, 1) : 1;
    const prev = {};
    for (const p of a.p) prev[p[0]] = p;
    const players = b.p.map((p) => {
      const q = prev[p[0]];
      if (!q || Math.abs(q[1] - p[1]) > 150 || Math.abs(q[2] - p[2]) > 150) return p;
      const out = p.slice();
      out[1] = lerp(q[1], p[1], k); out[2] = lerp(q[2], p[2], k);
      return out;
    });
    return { players, items: b.i, snap: last };
  }

  let lastFrame = performance.now();
  function frame(now) {
    requestAnimationFrame(frame);
    const dt = Math.min(0.1, (now - lastFrame) / 1000);
    lastFrame = now;
    lastPad = padState();
    if (lastPad.edges.size) { for (const a of lastPad.edges) { pressedAcc |= bit(a); if (a === 'up' && S.tapjump) pressedAcc |= bit('jump'); } }
    sendInput(lastPad);
    if (S.screen !== 'game' || !S.map || !bg) return;
    if (S.results && !$('results').classList.contains('hidden')) {
      const left = Math.max(0, Math.ceil((S.resultsUntil - now) / 1000));
      $('res-auto').textContent = 'Lobby in ' + left + ' s';
    }
    const rs = renderState(now);
    if (!rs) return;
    FX.step();
    updateHud(rs.snap.p);
    const scale = updateCamera(rs.players, dt);
    const sx = (Math.random() - 0.5) * cam.shake, sy = (Math.random() - 0.5) * cam.shake;
    const toScreen = (x, y) => ({ x: (x - cam.x) * scale + W / 2 + sx, y: (y - cam.y) * scale + H / 2 + sy });
    const g = ctx;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, cv.width, cv.height);
    // Parallax-Ebene nur verschieben
    const ps = bg.ps;
    $('para').style.transform = 'translate3d(' + Math.round(W / 2 - (1200 + (cam.x - 800) * 0.25) * ps) + 'px,' +
      Math.round(H - 900 * ps - (cam.y - 470) * 0.15 * ps) + 'px,0)';
    // Welt
    g.setTransform(DPR * scale, 0, 0, DPR * scale, DPR * (W / 2 - cam.x * scale + sx), DPR * (H / 2 - cam.y * scale + sy));
    drawStage(g);
    drawItems(g, rs.items, now);
    for (const p of rs.players) if (p[0] !== S.me) drawFighter(g, p, now);
    const mine = rs.players.find((p) => p[0] === S.me);
    if (mine) drawFighter(g, mine, now);
    FX.drawWorld(g);
    // Bildschirm-Ebene
    g.setTransform(DPR, 0, 0, DPR, 0, 0);
    drawNames(g, rs.players, toScreen);
    drawOffscreen(g, rs.players, toScreen);
    FX.drawScreen(g, toScreen, W, H);
  }

  /* ------------------------------------------------------------ Start */
  bindLobby();
  resize();
  connect();
  requestAnimationFrame(frame);
  window.KLOPP = { S, cam, FX };          // zum Debuggen in der Konsole
})();
