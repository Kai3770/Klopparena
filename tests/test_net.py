"""Netzwerk-Test mit echtem Flask-SocketIO-Server und echten Socket.IO-Clients (WebSocket)."""
import json
import os
import socket
import sys
import tempfile
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["KLOPP_STATS"] = os.path.join(tempfile.mkdtemp(), "stats.json")

socketio_client = pytest.importorskip("socketio")
import app as A  # noqa: E402
import game as Gm  # noqa: E402


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


PORT = free_port()
URL = "http://127.0.0.1:%d" % PORT


@pytest.fixture(scope="module", autouse=True)
def server():
    t = threading.Thread(target=lambda: A.socketio.run(A.app, host="127.0.0.1", port=PORT, allow_unsafe_werkzeug=True,
                                                       log_output=False), daemon=True)
    t.start()
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    A.ensure_loop()
    yield


class Client:
    def __init__(self, name):
        self.name = name
        self.sio = socketio_client.Client(reconnection=False)
        self.got = {}
        self.snaps = []
        self.errors = []
        for ev in A.PROTOCOL["server_to_client"]:
            self.sio.on(ev, self.handler(ev))

    def handler(self, ev):
        def h(data):
            if ev == "snap":
                self.snaps.append((time.time(), data))
            elif ev == "error_msg":
                self.errors.append(data["message"])
            self.got[ev] = data
        return h

    def connect(self):
        self.sio.connect(URL, transports=["websocket"])
        self.sio.emit("join", {"name": self.name})
        return self

    def wait(self, ev, cond=lambda d: True, timeout=5.0):
        end = time.time() + timeout
        while time.time() < end:
            d = self.got.get(ev)
            if d is not None and cond(d):
                return d
            time.sleep(0.02)
        raise AssertionError("%s: kein %s (Fehler: %s)" % (self.name, ev, self.errors))


def reset_lobby():
    with A.LOBBY.lock:
        A.LOBBY.__init__()


def test_protocol_handlers_registered():
    handlers = A.socketio.server.handlers["/"]
    for ev in A.PROTOCOL["client_to_server"]:
        assert ev in handlers, ev


def test_full_flow_two_players_bot_disconnect_results():
    reset_lobby()
    a = Client("Anna").connect()
    w = a.wait("welcome")
    assert w["config"]["bits"]["jump"] == Gm.JUMP and "ruine" in w["config"]["maps"]
    a.wait("lobby", lambda d: d["host"] == w["id"])
    b = Client("Ben").connect()
    b.wait("lobby", lambda d: len(d["players"]) == 2)
    # Name doppelt
    c = Client("anna").connect()
    time.sleep(0.4)
    assert c.errors and "vergeben" in c.errors[0]
    c.sio.disconnect()
    # Nur der Host darf
    b.sio.emit("add_bot", {"level": "easy"})
    time.sleep(0.3)
    assert b.errors
    a.sio.emit("settings", {"map": "turm", "stocks": 2, "time": 120})
    a.sio.emit("add_bot", {"level": "hard"})
    b.sio.emit("pick", {"legend": "pip"})
    lob = a.wait("lobby", lambda d: len(d["bots"]) == 1 and d["settings"]["map"] == "turm"
                 and any(p["legend"] == "pip" for p in d["players"]))
    assert lob["settings"]["stocks"] == 2
    a.sio.emit("start")
    st = b.wait("start")
    assert st["map"] == "turm" and len(st["roster"]) == 3
    # Snapshots kommen mit ~60 Hz
    time.sleep(1.5)
    times = [t for t, _ in b.snaps]
    assert len(times) > 60
    rate = (len(times) - 1) / (times[-1] - times[0])
    assert rate > 45, rate
    # Countdown abwarten, dann laufen
    a.wait("snap", lambda s: s["cd"] == 0, timeout=5)
    me_id = w["id"]

    def my_x():
        return next(p for p in a.snaps[-1][1]["p"] if p[0] == me_id)[1]
    x0 = my_x()
    a.sio.emit("input", {"h": Gm.RIGHT, "p": 0})
    time.sleep(0.5)
    a.sio.emit("input", {"h": 0, "p": 0})
    assert abs(my_x() - x0) > 30
    # Müll-Eingaben stören nicht
    for junk in (None, 5, "x", {"h": "a"}, {"h": True, "p": 1}, {"h": 10 ** 12, "p": -1}):
        a.sio.emit("input", junk)
    # Ben trennt mitten im Kampf -> Spiel läuft für Anna weiter
    b_id = b.got["welcome"]["id"]
    b.sio.disconnect()
    time.sleep(0.5)
    snap = a.snaps[-1][1]
    assert all(p[0] != b_id for p in snap["p"])
    n = len(a.snaps)
    time.sleep(0.3)
    assert len(a.snaps) > n + 10
    # Kampf beenden: Bot rauswerfen bis keine Leben mehr
    with A.LOBBY.lock:
        g = A.LOBBY.game
        bot = next(f for f in g.fighters.values() if f.bot)
        bot.stocks = 1
        bot.y = g.map["blast"][3] + 100
    res = a.wait("results", timeout=5)
    assert res["winner"] == me_id and res["rows"][0]["name"] == "Anna"
    stats = json.load(open(os.environ["KLOPP_STATS"]))
    assert stats["players"]["anna"]["wins"] == 1 and stats["players"]["ben"]["matches"] == 1
    assert "bot" not in json.dumps(stats).lower()
    # Host schickt alle zurück in die Lobby
    a.sio.emit("to_lobby")
    a.wait("lobby", lambda d: d["phase"] == "lobby")
    a.sio.disconnect()
    time.sleep(0.3)
    assert not A.LOBBY.players and A.LOBBY.phase == "lobby"


def test_late_joiner_gets_start_as_spectator_and_host_transfer():
    reset_lobby()
    a = Client("Host1").connect()
    a.wait("welcome")
    a.sio.emit("add_bot", {})
    a.sio.emit("add_bot", {})
    a.wait("lobby", lambda d: len(d["bots"]) == 2)
    a.sio.emit("start")
    a.wait("start")
    late = Client("Spaet").connect()
    st = late.wait("start")
    assert st.get("spectator") and len(st["roster"]) == 3
    late.wait("snap")
    a.sio.disconnect()
    time.sleep(0.4)
    lob = late.wait("lobby", lambda d: d["host"] == late.got["welcome"]["id"])
    assert lob["host"] == late.got["welcome"]["id"]
    late.sio.disconnect()


def test_team_mode_needs_both_teams():
    reset_lobby()
    a = Client("Teamer").connect()
    a.wait("welcome")
    a.sio.emit("settings", {"teams": True})
    a.sio.emit("pick", {"team": "red"})
    time.sleep(0.2)
    with A.LOBBY.lock:
        A.LOBBY.bots.append(dict(id="bot-x", name="X", legend="zed", level="easy", team="red"))
    a.sio.emit("start")
    time.sleep(0.3)
    assert any("Team" in e for e in a.errors)
    a.sio.disconnect()


def test_stats_corrupt_file_recovered(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{kaputt")
    s = A.Stats(str(p))
    assert s.data == {"players": {}}
    s.record([dict(name="Zoe", bot=False, won=True, kos=2, falls=1, dmg=120)])
    assert json.loads(p.read_text())["players"]["zoe"]["kos"] == 2
    assert any(x.name.startswith("s.json.defekt") for x in tmp_path.iterdir())


def test_stats_concurrent_records(tmp_path):
    s = A.Stats(str(tmp_path / "c.json"))
    rows = [dict(name="Racer", bot=False, won=False, kos=1, falls=0, dmg=10)]
    ts = [threading.Thread(target=lambda: [s.record(rows) for _ in range(20)]) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    data = json.loads((tmp_path / "c.json").read_text())
    assert data["players"]["racer"]["matches"] == 120 and data["players"]["racer"]["kos"] == 120
