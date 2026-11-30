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
        assert len(L["weapons"]) == 2 and all(w in C.WEAPON_TYPES for w in L["weapons"]), lid
    for w, ms in C.WEAPON_MOVES.items():
        assert w in C.WEAPONS and all(mid in C.MOVES for mid in ms), w
    for w, ms in Gm.MOVESET.items():
        for mid, m in ms.items():
            assert m.get("nohit") or m["box"], (w, mid)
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


def test_first_spawn_is_weapon_in_center_for_1v1():
    g, (a, b) = make()
    skip_countdown(g)
    settle(g, C.TICK_RATE + 2)
    assert len(g.items) == 1 and g.items[0].kind == "weapon"
    assert abs(g.items[0].x - g.map["camera"][0]) < 1


def test_first_spawn_one_per_side_in_teams():
    g, fs = make(4, teams=["red", "blue", "red", "blue"])
    skip_countdown(g)
    settle(g, C.TICK_RATE + 2)
    xs = sorted(i.x for i in g.items)
    assert [i.kind for i in g.items] == ["weapon", "weapon"] and xs[0] < g.map["camera"][0] < xs[1]


def test_weapon_spawn_floats_and_expires():
    g, (a, b) = make()
    skip_countdown(g)
    g.item_rate = None
    it = g.new_item("weapon", 800, -80)
    g.tick()
    g.tick()
    assert it.vy <= C.ITEM["float_speed"]
    settle(g, 500)
    assert it.state == "ground"
    settle(g, C.ITEM["weapon_life"] + 5)
    assert it not in g.items


def test_pickup_alternates_between_legend_weapons():
    g, (a, b) = make()
    skip_countdown(g)
    g.item_rate = None
    got = []
    for _ in range(4):
        it = g.new_item("weapon", a.x, a.y - 20)
        it.state = "ground"
        a.weapon = "fists"
        press(g, a, 0, THROW, 1)
        assert it not in g.items
        got.append(a.weapon)
    assert set(got) == set(C.LEGENDS["ronja"]["weapons"])
    assert all(got[i] != got[i + 1] for i in range(3))


def test_armed_cannot_pick_weapon_but_can_pick_gadget():
    g, (a, b) = make()
    skip_countdown(g)
    g.item_rate = None
    place(g, a, 700)
    a.weapon = "hammer"
    w = g.new_item("weapon", 700, a.y - 20)
    w.state = "ground"
    press(g, a, 0, THROW, 1)
    assert w in g.items or a.weapon == "fists"
    g.items = []
    a.weapon = "hammer"
    bomb = g.new_item("bomb", 700, a.y - 20)
    bomb.state = "ground"
    press(g, a, 0, THROW, 1)
    assert a.gadget == "bomb" and a.weapon == "hammer" and bomb not in g.items


def test_after_two_gadgets_comes_a_weapon():
    g, fs = make(3)
    skip_countdown(g)
    g.spawn_count = 5
    g.rng.random = lambda: 0.0                # Zufall würde immer ein Gadget wählen
    kinds = []
    for _ in range(6):
        g.items = []
        g.spawn_items()
        kinds.append(g.items[-1].kind)
    assert kinds[2] == "weapon" and kinds[5] == "weapon"
    assert all(k != "weapon" for k in kinds[:2])


def test_thrown_weapon_hits_and_becomes_pickup():
    g, (a, b) = make()
    skip_countdown(g)
    g.item_rate = None
    place(g, a, 600)
    place(g, b, 820)
    a.weapon, a.facing = "hammer", 1
    press(g, a, 0, THROW, 1)
    assert a.weapon == "fists"
    settle(g, 60)
    assert b.damage >= C.ITEM["throw_dmg"]
    assert g.items and g.items[0].state == "ground" and g.items[0].kind == "weapon"


def test_bomb_explodes_on_contact_and_hurts_thrower_too():
    g, (a, b) = make()
    skip_countdown(g)
    g.item_rate = None
    place(g, a, 700)
    place(g, b, 860)
    a.gadget, a.facing = "bomb", 1
    press(g, a, 0, THROW, 1)
    settle(g, 40)
    assert b.damage > 8 and not a.gadget
    assert not any(i.kind == "bomb" for i in g.items)
    # eigene Bombe, die zurückkommt, trifft auch den Werfer
    g2, (c, d) = make()
    skip_countdown(g2)
    g2.item_rate = None
    place(g2, c, 700)
    it = g2.new_item("bomb", 700, c.y - 36)
    it.state, it.owner, it.fuse = "thrown", c.id, 100
    settle(g2, 3)
    assert c.damage > 8


def test_bomb_fuse_explodes_alone():
    g, (a, b) = make()
    skip_countdown(g)
    g.item_rate = None
    it = g.new_item("bomb", 1000, 300)
    it.state, it.owner, it.fuse = "thrown", a.id, 30
    settle(g, 32)
    assert it not in g.items and any(e["k"] == "boom" for e in g.events)


def test_mine_sticks_and_triggers():
    g, (a, b) = make()
    skip_countdown(g)
    g.item_rate = None
    top = min(s[1] for s in g.map["solid"])
    it = g.new_item("mine", 1000, top - 100)
    it.state, it.owner, it.grace = "thrown", a.id, 0
    settle(g, 40)
    assert it.state == "armed" and it.vx == 0
    place(g, b, 1000 - 200)
    b.held = 0
    for _ in range(80):
        b.x += 4
        g.tick()
        if it not in g.items:
            break
    assert it not in g.items and b.damage > 10


def test_spike_ball_only_hits_enemies_and_stops():
    g, (a, b) = make()
    skip_countdown(g)
    g.item_rate = None
    place(g, a, 600)
    place(g, b, 800)
    a.gadget, a.facing = "spike", 1
    press(g, a, 0, THROW, 1)
    settle(g, 40)
    assert b.damage >= 9 and a.damage == 0
    spike = [i for i in g.items if i.kind == "spike"][0]
    settle(g, 80)
    assert spike.state == "ground"


def test_sticky_bomb_sticks_transfers_and_explodes_after_3s():
    g, fs = make(3)
    a, b, c = fs
    skip_countdown(g)
    g.item_rate = None
    for f in fs:
        f.held = 0
    place(g, a, 500)
    place(g, b, 700)
    place(g, c, 1100)
    a.gadget, a.facing = "sticky", 1
    press(g, a, 0, THROW, 1)
    settle(g, 25)
    st = [i for i in g.items if i.kind == "sticky"][0]
    assert st.state == "stuck" and st.target == b.id
    c.x = b.x + 10
    for _ in range(25):
        g.tick()
        if st.target == c.id:
            break
    assert st.target == c.id
    c.x = 1100.0                              # C läuft mit der Bombe weg
    settle(g, C.GADGETS["sticky"]["fuse"])
    assert st not in g.items and c.damage > 8


def test_hit_drops_gadget():
    g, (a, b) = make()
    skip_countdown(g)
    g.item_rate = None
    place(g, a, 700)
    place(g, b, 745)
    b.gadget, a.facing = "mine", 1
    press(g, a, 0, LIGHT, 1)
    settle(g, 20)
    assert b.gadget is None and any(i.kind == "mine" and i.pickable() for i in g.items)


def test_blaster_shoots_projectile_that_hits_and_wall_stops():
    g, (a, b) = make(legends=("zed", "kiro"))
    skip_countdown(g)
    g.item_rate = None
    place(g, a, 500)
    place(g, b, 900)
    a.weapon, a.facing = "blasters", 1
    press(g, a, RIGHT, LIGHT, 1)
    settle(g, 8)
    assert any(e["k"] == "shot" for e in g.events) or g.projectiles or b.damage > 0
    settle(g, 30)
    assert b.damage > 3 and not g.projectiles
    pr = Gm.Projectile(99, "bullet", 1000, 650, 0, 5, 0, 30, a.id, 5, 3, 0.03, 20)
    g.projectiles.append(pr)
    g.tick()
    assert pr not in g.projectiles


def test_bow_fan_fires_three_arrows():
    g, (a, b) = make(legends=("lyra", "kiro"))
    skip_countdown(g)
    g.item_rate = None
    place(g, a, 500)
    place(g, b, 1250)
    a.weapon, a.facing = "bow", 1
    press(g, a, RIGHT, HEAVY, 1)
    for _ in range(40):
        g.tick()
        if g.projectiles:
            break
    assert len(g.projectiles) == 3


def test_items_off_setting():
    fs = [Gm.Fighter("p0", "A", "ronja"), Gm.Fighter("p1", "B", "kiro")]
    g = Gm.Game("ruine", fs, items="off", seed=1)
    settle(g, Gm.COUNTDOWN + 30 * C.TICK_RATE)
    assert not g.items


def test_unarmed_is_weaker_than_armed():
    def dmg(weapon):
        g, (a, b) = make()
        skip_countdown(g)
        g.item_rate = None
        place(g, a, 700)
        place(g, b, 750)
        a.weapon, a.facing = weapon, 1
        press(g, a, RIGHT, LIGHT, 1)
        settle(g, 30)
        return b.damage
    assert dmg("fists") < dmg("sword") < dmg("hammer")


def test_weapon_changes_reach_and_damage():
    g, (a, b) = make()
    skip_countdown(g)
    g.item_rate = None
    a.move, a.move_t = "slight", 0
    a.facing = 1
    fist = g.hitbox(a)
    a.weapon = "spear"
    spear = g.hitbox(a)
    assert spear[2] - fist[2] > 30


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
    assert len(snap["p"]) == 3 and len(snap["p"][0]) == 16 and "pr" in snap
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


def test_quick_tap_keeps_direction_of_attack():
    """Richtung + Angriff gedrückt und beide schon losgelassen, bevor der Tick läuft -> trotzdem Seitenangriff."""
    g, (a, b) = make()
    skip_countdown(g)
    g.item_rate = None
    place(g, a, 700)
    a.facing = -1
    g.set_input(a.id, RIGHT, RIGHT)
    g.set_input(a.id, RIGHT | LIGHT, LIGHT)
    g.set_input(a.id, 0, 0)
    g.tick()
    assert a.move == "slight" and a.facing == 1
