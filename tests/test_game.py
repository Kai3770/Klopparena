import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

import content as C  # noqa: E402
import game as Gm  # noqa: E402
from game import DODGE, DOWN, HEAVY, JUMP, LEFT, LIGHT, RIGHT, THROW, UP  # noqa: E402


def make(n=2, map_id="ruine", legends=("ronja", "kiro"), teams=None, stocks=3, time_limit=240):
    fs = [Gm.Fighter("p%d" % i, "P%d" % i, legends[i % len(legends)], team=(teams[i] if teams else None))
          for i in range(n)]
    g = Gm.Game(map_id, fs, stocks=stocks, time_limit=time_limit, teams=bool(teams), seed=1)
    return g, fs


def skip_countdown(g):
    while g.t < Gm.COUNTDOWN:
        g.tick()


def settle(g, ticks=40):
    for _ in range(ticks):
        g.tick()


def press(g, f, held=0, pressed=0, ticks=1):
    g.set_input(f.id, held, pressed)
    g.tick()
    for _ in range(ticks - 1):
        g.set_input(f.id, held, 0)
        g.tick()


def place(g, f, x, ground=True):
    top = min(s[1] for s in g.map["solid"])
    f.x, f.y, f.vx, f.vy = float(x), float(top), 0.0, 0.0
    f.grounded = ground


def test_content_is_consistent():
    for mid, m in C.MOVES.items():
        assert m["s"] > 0 and m["a"] > 0 and m["r"] > 0 and len(m["box"]) == 4, mid
    for lid, L in C.LEGENDS.items():
        assert L["favorite"] in C.WEAPONS, lid
    for mp in C.MAPS.values():
        assert len(mp["spawns"]) >= 8 and mp["item_spawns"]
        x1, y1, x2, y2 = mp["blast"]
        for s in mp["solid"]:
            assert x1 < s[0] < s[2] < x2


def test_countdown_blocks_input_then_go():
    g, (a, b) = make()
    settle(g, 30)
    x0 = a.x
    press(g, a, RIGHT, 0, 20)
    assert abs(a.x - x0) < 1
    skip_countdown(g)
    assert any(e["k"] == "go" for e in g.events)
    press(g, a, RIGHT, 0, 20)
    assert a.x - x0 > 50 and a.facing == 1


def test_fighters_land_on_spawn_and_stay():
    g, fs = make(4)
    settle(g, 120)
    for f in fs:
        assert f.grounded and f.alive


def test_jumps_and_air_jumps():
    g, (a, b) = make(legends=("ronja", "lyra"))
    skip_countdown(g)
    settle(g, 60)
    y0 = a.y
    press(g, a, 0, JUMP, 6)
    assert a.y < y0 - 40 and not a.grounded
    for _ in range(5):
        press(g, a, 0, JUMP, 6)
    assert a.jumps == 0
    settle(g, 200)
    assert a.grounded and a.jumps == a.max_air_jumps
    assert b.max_air_jumps == 3


def test_drop_through_soft_platform():
    g, (a, b) = make()
    skip_countdown(g)
    x1, x2, y = g.map["soft"][0]
    a.x, a.y, a.vy = (x1 + x2) / 2, y - 5, 0
    a.grounded = False
    settle(g, 20)
    assert a.grounded and abs(a.y - y) < 0.5
    press(g, a, DOWN, DOWN, 1)
    settle(g, 20)
    assert a.y > y + 50


def test_solid_blocks_from_below_and_side():
    g, (a, b) = make()
    skip_countdown(g)
    x1, y1, x2, y2 = g.map["solid"][0]
    a.x, a.y, a.vy, a.grounded = (x1 + x2) / 2, y2 + 200, -30, False
    g.tick()
    g.tick()
    g.tick()
    assert a.y - a.h >= y2 - 0.5
    a.x, a.y, a.vx, a.vy = x1 - 60, y1 + 40, 20, 0
    g.tick()
    assert a.x + a.w / 2 <= x1 + 0.5


def test_light_hit_damage_and_direction():
    g, (a, b) = make()
    skip_countdown(g)
    place(g, a, 700)
    place(g, b, 745)
    a.facing = 1
    press(g, a, 0, LIGHT, 1)
    settle(g, 20)
    assert b.damage > 4 and b.vx >= 0 and b.x > 745
    assert b.last_hit_by == a.id and a.dmg_dealt > 0


def test_dodge_iframes_avoid_hit():
    g, (a, b) = make()
    skip_countdown(g)
    place(g, a, 700)
    place(g, b, 745)
    a.facing = 1
    press(g, b, 0, DODGE, 1)
    press(g, a, 0, LIGHT, 1)
    settle(g, 12)
    assert b.damage == 0
    assert b.dodge_cd > 0


def test_charge_increases_damage():
    def hit(hold):
        g, (a, b) = make()
        skip_countdown(g)
        place(g, a, 700)
        place(g, b, 770)
        a.facing = 1
        g.set_input(a.id, RIGHT | HEAVY, HEAVY)
        for _ in range(hold):
            g.tick()
        g.set_input(a.id, 0, 0)
        settle(g, 40)
        return b.damage
    quick, charged = hit(1), hit(60)
    assert quick > 10 and charged > quick * 1.3


def test_no_friendly_fire_in_teams():
    g, (a, b) = make(teams=["red", "red"])
    skip_countdown(g)
    place(g, a, 700)
    place(g, b, 745)
    a.facing = 1
    press(g, a, 0, LIGHT, 1)
    settle(g, 20)
    assert b.damage == 0


def test_recovery_once_per_airtime():
    g, (a, b) = make()
    skip_countdown(g)
    a.x, a.y, a.vy, a.grounded = 800, 300, 0, False
    press(g, a, UP, HEAVY, 1)
    assert a.move == "recovery" and a.recovery_used
    settle(g, 40)
    press(g, a, UP, HEAVY, 1)
    assert a.move != "recovery"
    settle(g, 200)
    assert a.grounded and not a.recovery_used


def test_ground_pound_lands():
    g, (a, b) = make()
    skip_countdown(g)
    a.x, a.y, a.vy, a.grounded = 800, 300, 0, False
    press(g, a, DOWN, HEAVY, 1)
    assert a.move == "gpound"
    settle(g, 40)
    assert a.grounded
    assert any(e["k"] == "pound" for e in g.events) or a.move is None


def test_ko_respawn_and_elimination_end():
    g, (a, b) = make(stocks=2)
    skip_countdown(g)
    b.last_hit_by, b.last_hit_tick = a.id, g.t
    b.x = g.map["blast"][2] + 50
    g.tick()
    assert b.stocks == 1 and b.dead_t > 0 and a.kos == 1 and b.falls == 1
    settle(g, C.PHYS["respawn_ticks"] + 2)
    assert b.alive and b.invuln > 0 and b.damage == 0
    b.x = g.map["blast"][0] - 50
    b.y = 400
    b.invuln = 0
    g.tick()
    assert b.eliminated and g.over and g.winner == a.id
    res = g.results()
    assert res["rows"][0]["id"] == a.id and res["rows"][0]["won"] and not res["rows"][1]["won"]


def test_self_ko_gives_no_credit():
    g, (a, b) = make()
    skip_countdown(g)
    b.y = g.map["blast"][3] + 100
    g.tick()
    assert b.falls == 1 and a.kos == 0


def test_team_win():
    g, fs = make(4, teams=["red", "blue", "red", "blue"], stocks=1)
    skip_countdown(g)
    for f in (fs[1], fs[3]):
        f.y = g.map["blast"][3] + 100
    g.tick()
    assert g.over and g.winner == "red"
    assert {r["name"] for r in g.results()["rows"] if r["won"]} == {"P0", "P2"}


def test_time_limit_ranking():
    g, (a, b) = make(time_limit=2)
    skip_countdown(g)
    a.damage, b.damage = 50, 10
    settle(g, 2 * 60 + 2)
    assert g.over and g.reason == "time" and g.winner == b.id


def test_items_spawn_pickup_throw_hit():
    g, (a, b) = make()
    skip_countdown(g)
    g.next_item = g.t + 1
    settle(g, 3)
    assert len(g.items) == 1
    it = g.items[0]
    settle(g, 240)
    assert it.state == "ground"
    a.x, a.y, a.grounded = it.x, it.y + C.ITEM["size"] / 2, True
    press(g, a, 0, THROW, 1)
    assert a.weapon == it.kind and it not in g.items
    place(g, a, 600)
    place(g, b, 820)
    a.facing = 1
    press(g, a, 0, THROW, 1)
    assert a.weapon == "fists"
    settle(g, 30)
    assert b.damage >= C.ITEM["throw_dmg"]


def test_weapon_changes_reach_and_damage():
    g, (a, b) = make()
    skip_countdown(g)
    a.move, a.move_t = "slight", 0
    a.facing = 1
    fist = g.hitbox(a)
    a.weapon = "spear"
    spear = g.hitbox(a)
    assert spear[2] - fist[2] > 30
    place(g, a, 700)
    place(g, b, 790)
    a.weapon = "hammer"
    a.move = None
    press(g, a, RIGHT, LIGHT, 1)
    settle(g, 30)
    assert b.damage > C.MOVES["slight"]["dmg"] * 1.3


def test_disconnect_eliminates_and_ends():
    g, (a, b) = make()
    skip_countdown(g)
    g.remove(b.id)
    assert b.eliminated and g.over and g.winner == a.id
    assert all(p[0] != b.id for p in g.snapshot()["p"])


def test_snapshot_json_and_roster():
    g, fs = make(3)
    settle(g, 5)
    snap = g.snapshot()
    json.dumps(snap)
    assert len(snap["p"]) == 3 and len(snap["p"][0]) == 15
    json.dumps(g.roster())


def test_input_buffer_keeps_press_during_hitpause():
    g, (a, b) = make()
    skip_countdown(g)
    place(g, a, 700)
    a.freeze = 3
    g.set_input(a.id, 0, JUMP)
    g.tick()
    assert a.grounded
    settle(g, 4)
    assert not a.grounded


def test_deterministic_with_seed():
    def run():
        fs = [Gm.Fighter("b%d" % i, "B", lg, bot="normal") for i, lg in enumerate(("ronja", "kiro", "zed"))]
        g = Gm.Game("himmel", fs, stocks=2, time_limit=60, seed=42)
        while not g.over:
            g.tick()
            g.events = []
        return g.t, [(f.kos, f.falls) for f in fs]
    assert run() == run()


@pytest.mark.parametrize("map_id", list(C.MAPS))
def test_bot_match_finishes(map_id):
    fs = [Gm.Fighter("b%d" % i, "B%d" % i, lg, bot=lv)
          for i, (lg, lv) in enumerate(zip(C.LEGENDS, ("easy", "normal", "hard", "normal")))]
    g = Gm.Game(map_id, fs, stocks=2, time_limit=240, seed=3)
    while not g.over:
        g.tick()
        g.events = []
    assert g.reason in ("ko", "time")
    assert sum(f.kos for f in fs) > 0
