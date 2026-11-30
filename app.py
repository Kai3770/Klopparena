#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""KLOPPARENA – Plattform-Kampfspiel für das LAN.

Starten:   pip install -r requirements.txt
           python app.py
Spielen:   http://localhost:5000  – Freunde im selben Netz öffnen die Adresse, die beim Start angezeigt wird.

Aufbau
    content.py   Kämpfer, Waffen, Angriffe, Arenen (alle Zahlen zum Balancing)
    game.py      Simulation mit 60 Ticks/s (Physik, Treffer, KOs, Waffen, Bots)
    app.py       dieser Server: eine Lobby pro Server, Socket.IO-Events, Spiel-Schleife, Statistik
    stats.json   Statistik (Siege, KOs …) – wird automatisch und atomar geschrieben

Netzwerk: Clients schicken nur Tasten (input). Der Server rechnet alles und schickt 60× pro Sekunde
einen Snapshot an alle. Im LAN ist die Verzögerung dadurch kaum spürbar und niemand kann schummeln.
"""
import json
import logging
import os
import re
import socket
import tempfile
import threading
import time

from flask import Flask, jsonify, render_template, request
from flask_socketio import SocketIO, join_room

import content as C
import game as Gm

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATS_FILE = os.environ.get("KLOPP_STATS", os.path.join(BASE_DIR, "stats.json"))
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "5000"))
ROOM = "arena"
MAX_FIGHTERS = 8
RESULTS_SECONDS = 14
NAME_RE = re.compile(r"^[A-Za-z0-9_\-. äöüÄÖÜß]{2,16}$")
PROTOCOL = dict(
    client_to_server=["join", "pick", "settings", "add_bot", "remove_bot", "start", "input", "to_lobby"],
    server_to_client=["welcome", "lobby", "start", "snap", "results", "error_msg"],
)

log = logging.getLogger("klopparena")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")


# --------------------------------------------------------------------------- #
# Statistik (thread-sicher, atomar geschrieben)
# --------------------------------------------------------------------------- #
class Stats:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.data = {"players": {}}
        self.load()

    def load(self):
        with self.lock:
            try:
                with open(self.path, "r", encoding="utf-8") as fh:
                    raw = json.load(fh)
                if not isinstance(raw, dict) or not isinstance(raw.get("players"), dict):
                    raise ValueError("Format")
                self.data = {"players": {k: v for k, v in raw["players"].items() if isinstance(v, dict)}}
            except FileNotFoundError:
                self.data = {"players": {}}
            except (OSError, ValueError) as err:
                backup = "%s.defekt-%d" % (self.path, int(time.time()))
                log.error("stats.json defekt (%s) – gesichert als %s", err, backup)
                try:
                    os.replace(self.path, backup)
                except OSError:
                    pass
                self.data = {"players": {}}

    def save(self):
        with self.lock:
            folder = os.path.dirname(self.path) or "."
            os.makedirs(folder, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".stats-", suffix=".tmp", dir=folder)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(self.data, fh, ensure_ascii=False, indent=1)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp, self.path)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                log.exception("stats.json konnte nicht geschrieben werden")

    def record(self, rows):
        with self.lock:
            for r in rows:
                if r.get("bot"):
                    continue
                key = r["name"].lower()
                p = self.data["players"].setdefault(key, dict(name=r["name"], matches=0, wins=0, kos=0, falls=0, dmg=0))
                for k in ("matches", "wins", "kos", "falls", "dmg"):
                    if not isinstance(p.get(k), int):
                        p[k] = 0
                p["name"] = r["name"]
                p["matches"] += 1
                p["wins"] += 1 if r["won"] else 0
                p["kos"] += int(r["kos"])
                p["falls"] += int(r["falls"])
                p["dmg"] += int(r["dmg"])
            self.save()

    def board(self, n=10):
        with self.lock:
            rows = sorted(self.data["players"].values(), key=lambda p: (-p.get("wins", 0), -p.get("kos", 0)))
            return [dict(name=p["name"], matches=p.get("matches", 0), wins=p.get("wins", 0), kos=p.get("kos", 0))
                    for p in rows[:n]]


STATS = Stats(STATS_FILE)


# --------------------------------------------------------------------------- #
# Lobby (eine pro Server)
# --------------------------------------------------------------------------- #
class Lobby:
    def __init__(self):
        self.lock = threading.RLock()
        self.players = {}          # sid -> dict(name, legend, team)
        self.bots = []             # dict(id, name, legend, level, team)
        self.host = None
        self.phase = "lobby"       # lobby | game | results
        self.game = None
        self.results = None
        self.results_until = 0.0
        self.bot_seq = 0
        self.settings = dict(map="ruine", stocks=3, time=240, teams=False, items="normal", gadgets=True)

    def fighters_count(self):
        return len(self.players) + len(self.bots)

    def view(self):
        return dict(phase=self.phase, host=self.host, settings=dict(self.settings),
                    players=[dict(id=sid, **p) for sid, p in self.players.items()],
                    bots=list(self.bots), max=MAX_FIGHTERS, board=STATS.board())

    def balanced_team(self):
        reds = sum(1 for p in list(self.players.values()) + self.bots if p.get("team") == "red")
        blues = sum(1 for p in list(self.players.values()) + self.bots if p.get("team") == "blue")
        return "red" if reds <= blues else "blue"

    def add_player(self, sid, name):
        if any(p["name"].lower() == name.lower() for p in self.players.values()):
            raise ValueError("Der Name ist gerade schon vergeben.")
        legend = list(C.LEGENDS)[len(self.players) % len(C.LEGENDS)]
        self.players[sid] = dict(name=name, legend=legend, team=self.balanced_team())
        if self.host is None:
            self.host = sid

    def remove_player(self, sid):
        self.players.pop(sid, None)
        if self.host == sid:
            self.host = next(iter(self.players), None)
        if self.game and not self.game.over:
            self.game.remove(sid)
        if not self.players:
            self.game = None
            self.phase = "lobby"
            self.results = None

    def start(self):
        if self.fighters_count() < 2:
            raise ValueError("Mindestens 2 Kämpfer (Spieler oder Bots) nötig.")
        if self.fighters_count() > MAX_FIGHTERS:
            raise ValueError("Höchstens %d Kämpfer." % MAX_FIGHTERS)
        st = self.settings
        if st["teams"]:
            teams = {p.get("team") for p in list(self.players.values()) + self.bots}
            if teams != {"red", "blue"}:
                raise ValueError("Im Team-Modus braucht jedes Team mindestens einen Kämpfer.")
        fs = []
        for sid, p in self.players.items():
            fs.append(Gm.Fighter(sid, p["name"], p["legend"], team=p["team"] if st["teams"] else None))
        for b in self.bots:
            fs.append(Gm.Fighter(b["id"], b["name"], b["legend"], team=b["team"] if st["teams"] else None, bot=b["level"]))
        self.game = Gm.Game(st["map"], fs, stocks=st["stocks"], time_limit=st["time"], teams=st["teams"],
                            seed=int(time.time() * 1000) & 0xFFFFFFFF, items=st["items"], gadgets=st["gadgets"])
        self.phase = "game"
        self.results = None
        return self.start_payload()

    def start_payload(self):
        g = self.game
        return dict(map=g.map_id, roster=g.roster(), teams=g.teams, stocks=g.stocks, time=self.settings["time"])

    def finish(self):
        self.results = self.game.results()
        STATS.record(self.results["rows"])
        self.results["board"] = STATS.board()
        self.phase = "results"
        self.results_until = time.time() + RESULTS_SECONDS

    def to_lobby(self):
        self.phase = "lobby"
        self.game = None


LOBBY = Lobby()

# --------------------------------------------------------------------------- #
# Flask / Socket.IO
# --------------------------------------------------------------------------- #
app = Flask(__name__, template_folder=os.path.join(BASE_DIR, "templates"), static_folder=os.path.join(BASE_DIR, "static"))
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", os.urandom(16).hex())
socketio = SocketIO(app, async_mode="threading", cors_allowed_origins="*", ping_interval=10, ping_timeout=20)


def client_config():
    keep = ("name", "s", "a", "r", "box", "reach", "radial", "charge", "air", "pound", "nohit")
    moves = {w: {k: {f: v for f, v in m.items() if f in keep} for k, m in ms.items()} for w, ms in Gm.MOVESET.items()}
    gadgets = {k: dict(name=g["name"], desc=g["desc"]) for k, g in C.GADGETS.items()}
    return dict(tick_rate=C.TICK_RATE, legends=C.LEGENDS, weapons=C.WEAPONS, moves=moves, gadgets=gadgets,
                item_rates=list(C.SPAWN_RATES), item_blink=C.ITEM["blink"],
                maps={k: {f: v for f, v in m.items()} for k, m in C.MAPS.items()},
                item=dict(size=C.ITEM["size"]), team_colors=C.TEAM_COLORS,
                difficulties=list(C.DIFFICULTY), max_fighters=MAX_FIGHTERS, countdown=Gm.COUNTDOWN,
                bits=dict(left=Gm.LEFT, right=Gm.RIGHT, up=Gm.UP, down=Gm.DOWN, jump=Gm.JUMP, light=Gm.LIGHT,
                          heavy=Gm.HEAVY, dodge=Gm.DODGE, throw=Gm.THROW),
                protocol=PROTOCOL)


def err(sid, msg):
    socketio.emit("error_msg", dict(message=msg), to=sid)


def broadcast_lobby():
    with LOBBY.lock:
        v = LOBBY.view()
    socketio.emit("lobby", v, to=ROOM)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/config")
def api_config():
    return jsonify(client_config())


@app.route("/api/health")
def api_health():
    return jsonify(ok=True, phase=LOBBY.phase, players=len(LOBBY.players))


@app.route("/api/leaderboard")
def api_board():
    return jsonify(STATS.board(50))


@app.after_request
def no_cache(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


@socketio.on("connect")
def on_connect(auth=None):
    ensure_loop()


@socketio.on("disconnect")
def on_disconnect(reason=None):
    sid = request.sid
    with LOBBY.lock:
        known = sid in LOBBY.players
        if known:
            LOBBY.remove_player(sid)
    if known:
        broadcast_lobby()


def guarded(fn):
    def wrapper(data=None):
        sid = request.sid
        try:
            data = data if isinstance(data, dict) else {}
            with LOBBY.lock:
                if fn.__name__ != "on_join" and sid not in LOBBY.players:
                    return err(sid, "Bitte zuerst mit einem Namen beitreten.")
                return fn(sid, data)
        except ValueError as e:
            err(sid, str(e))
        except Exception:
            log.exception("Fehler in %s", fn.__name__)
            err(sid, "Interner Serverfehler.")
    wrapper.__name__ = fn.__name__
    return wrapper


@socketio.on("join")
@guarded
def on_join(sid, data):
    name = str(data.get("name") or "").strip()
    if not NAME_RE.match(name):
        raise ValueError("Name: 2–16 Zeichen (Buchstaben, Zahlen, Leerzeichen, _ - .).")
    if sid in LOBBY.players:
        return
    if LOBBY.fighters_count() >= MAX_FIGHTERS and LOBBY.phase == "lobby" and not LOBBY.bots:
        raise ValueError("Die Arena ist voll (%d Kämpfer)." % MAX_FIGHTERS)
    if LOBBY.fighters_count() >= MAX_FIGHTERS and LOBBY.bots:
        LOBBY.bots.pop()                        # ein Bot macht Platz für einen Menschen
    LOBBY.add_player(sid, name)
    join_room(ROOM)
    socketio.emit("welcome", dict(id=sid, config=client_config()), to=sid)
    if LOBBY.phase == "game" and LOBBY.game:
        socketio.emit("start", dict(LOBBY.start_payload(), spectator=True), to=sid)
    elif LOBBY.phase == "results" and LOBBY.results:
        socketio.emit("results", LOBBY.results, to=sid)
    socketio.emit("lobby", LOBBY.view(), to=ROOM)


@socketio.on("pick")
@guarded
def on_pick(sid, data):
    if LOBBY.phase == "game":
        raise ValueError("Während eines Kampfes kannst du nichts ändern.")
    p = LOBBY.players[sid]
    if data.get("legend") in C.LEGENDS:
        p["legend"] = data["legend"]
    if data.get("team") in C.TEAM_COLORS:
        p["team"] = data["team"]
    socketio.emit("lobby", LOBBY.view(), to=ROOM)


def host_only(sid):
    if sid != LOBBY.host:
        raise ValueError("Das darf nur der Host.")
    if LOBBY.phase == "game":
        raise ValueError("Während eines Kampfes geht das nicht.")


@socketio.on("settings")
@guarded
def on_settings(sid, data):
    host_only(sid)
    st = LOBBY.settings
    if data.get("map") in C.MAPS:
        st["map"] = data["map"]
    if isinstance(data.get("stocks"), int) and not isinstance(data.get("stocks"), bool) and 1 <= data["stocks"] <= 9:
        st["stocks"] = data["stocks"]
    if isinstance(data.get("time"), int) and not isinstance(data.get("time"), bool) and data["time"] in (0, 120, 180, 240, 300, 480):
        st["time"] = data["time"]
    if isinstance(data.get("teams"), bool):
        st["teams"] = data["teams"]
    if data.get("items") in C.SPAWN_RATES:
        st["items"] = data["items"]
    if isinstance(data.get("gadgets"), bool):
        st["gadgets"] = data["gadgets"]
    socketio.emit("lobby", LOBBY.view(), to=ROOM)


@socketio.on("add_bot")
@guarded
def on_add_bot(sid, data):
    host_only(sid)
    if LOBBY.fighters_count() >= MAX_FIGHTERS:
        raise ValueError("Höchstens %d Kämpfer." % MAX_FIGHTERS)
    level = data.get("level") if data.get("level") in C.DIFFICULTY else "normal"
    legend = data.get("legend") if data.get("legend") in C.LEGENDS else list(C.LEGENDS)[(LOBBY.bot_seq * 2 + 1) % len(C.LEGENDS)]
    LOBBY.bot_seq += 1
    name = "%s (Bot)" % C.BOT_NAMES[(LOBBY.bot_seq - 1) % len(C.BOT_NAMES)]
    LOBBY.bots.append(dict(id="bot-%d" % LOBBY.bot_seq, name=name, legend=legend, level=level,
                           team=LOBBY.balanced_team()))
    socketio.emit("lobby", LOBBY.view(), to=ROOM)


@socketio.on("remove_bot")
@guarded
def on_remove_bot(sid, data):
    host_only(sid)
    LOBBY.bots = [b for b in LOBBY.bots if b["id"] != data.get("id")]
    socketio.emit("lobby", LOBBY.view(), to=ROOM)


@socketio.on("start")
@guarded
def on_start(sid, data):
    host_only(sid)
    payload = LOBBY.start()
    socketio.emit("start", payload, to=ROOM)
    socketio.emit("lobby", LOBBY.view(), to=ROOM)


@socketio.on("input")
def on_input(data=None):
    if not isinstance(data, dict):
        return
    h, p = data.get("h", 0), data.get("p", 0)
    if not isinstance(h, int) or not isinstance(p, int) or isinstance(h, bool) or isinstance(p, bool):
        return
    with LOBBY.lock:
        if LOBBY.game and LOBBY.phase == "game":
            LOBBY.game.set_input(request.sid, h, p)


@socketio.on("to_lobby")
@guarded
def on_to_lobby(sid, data):
    if sid != LOBBY.host:
        raise ValueError("Das darf nur der Host.")
    if LOBBY.phase == "results":
        LOBBY.to_lobby()
        socketio.emit("lobby", LOBBY.view(), to=ROOM)


# --------------------------------------------------------------------------- #
# Spiel-Schleife: fester 60-Hz-Takt, Snapshot nach jedem Tick
# --------------------------------------------------------------------------- #
_loop = dict(started=False)
_loop_lock = threading.Lock()


def step(now):
    """Ein Durchlauf der Schleife (auch von Tests aufgerufen). Gibt die zu sendenden Nachrichten zurück."""
    out = []
    with LOBBY.lock:
        g = LOBBY.game
        if LOBBY.phase == "game" and g:
            g.tick()
            snap = g.snapshot()
            g.events = []
            out.append(("snap", snap))
            if g.over:
                LOBBY.finish()
                out.append(("results", LOBBY.results))
                out.append(("lobby", LOBBY.view()))
        elif LOBBY.phase == "results" and now >= LOBBY.results_until:
            LOBBY.to_lobby()
            out.append(("lobby", LOBBY.view()))
    return out


def game_loop():
    dt = 1.0 / C.TICK_RATE
    nxt = time.perf_counter()
    while True:
        nxt += dt
        try:
            for ev, payload in step(time.time()):
                socketio.emit(ev, payload, to=ROOM)
        except Exception:
            log.exception("Fehler in der Spiel-Schleife")
        delay = nxt - time.perf_counter()
        if delay < -0.25:                 # Rechner hing – nicht hinterherhetzen
            nxt = time.perf_counter()
            delay = 0
        socketio.sleep(max(0.0, delay))


def ensure_loop():
    with _loop_lock:
        if not _loop["started"]:
            _loop["started"] = True
            socketio.start_background_task(game_loop)


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "deine-IP"


if __name__ == "__main__":
    print("\n  KLOPPARENA läuft!")
    print("  Auf diesem PC:   http://localhost:%d" % PORT)
    print("  Im LAN:          http://%s:%d\n" % (lan_ip(), PORT))
    ensure_loop()
    socketio.run(app, host=HOST, port=PORT, allow_unsafe_werkzeug=True)
