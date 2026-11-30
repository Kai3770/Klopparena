# -*- coding: utf-8 -*-
"""Serverseitige Simulation der Klopparena (60 Ticks/s, deterministisch bei gleichem Seed).

Kein Netzwerk-Code hier: app.py füttert Eingaben hinein und verschickt snapshot().
Positionen: x = Mitte, y = Füße. y wächst nach unten.
"""
import math
import random

from content import (DIFFICULTY, FAVORITE_BONUS, ITEM, LEGENDS, MAPS, MOVES, PHYS, PICKUP_WEAPONS,
                     PLAYER_H, PLAYER_W, TICK_RATE, WEAPONS)

# Eingabe-Bits (identisch in static/js/game.js)
LEFT, RIGHT, UP, DOWN, JUMP, LIGHT, HEAVY, DODGE, THROW = 1, 2, 4, 8, 16, 32, 64, 128, 256
ACTIONS = ((JUMP, "jump"), (LIGHT, "light"), (HEAVY, "heavy"), (DODGE, "dodge"), (THROW, "throw"))
COUNTDOWN = 3 * TICK_RATE


def overlap(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


class Fighter:
    def __init__(self, fid, name, legend, team=None, bot=None, color=None):
        L = LEGENDS[legend]
        self.id = fid
        self.name = name
        self.legend = legend
        self.team = team
        self.color = color or L["color"]
        self.bot = bot                      # None oder Schwierigkeits-Schlüssel
        self.speed = L["speed"]
        self.weight = L["weight"]
        self.power = L["power"]
        self.max_air_jumps = L["air_jumps"]
        self.dodge_cd_mult = L.get("dodge_cd", 1.0)
        self.favorite = L["favorite"]
        scale = 0.84 if L.get("small") else 1.0
        self.w = PLAYER_W * scale
        self.h = PLAYER_H * scale
        self.x = self.y = 0.0
        self.vx = self.vy = 0.0
        self.facing = 1
        self.grounded = False
        self.jumps = self.max_air_jumps
        self.air_dodged = False
        self.recovery_used = False
        self.move = None
        self.move_t = 0
        self.move_hit = set()
        self.charge = 0
        self.hitstun = 0
        self.freeze = 0
        self.dodge_t = 0
        self.dodge_dir = (0, 0)
        self.dodge_cd = 0
        self.invuln = 0
        self.drop_t = 0
        self.coyote = 0
        self.damage = 0.0
        self.stocks = 3
        self.dead_t = 0
        self.eliminated = False
        self.elim_tick = None
        self.weapon = "fists"
        self.held = 0
        self.prev_held = 0
        self.pending = 0
        self.buffer = {}
        self.last_hit_by = None
        self.last_hit_tick = -10 ** 9
        self.kos = 0
        self.falls = 0
        self.dmg_dealt = 0.0
        self.connected = True
        self.brain = None

    # -- Geometrie ------------------------------------------------------------
    def hurtbox(self):
        return (self.x - self.w / 2, self.y - self.h, self.x + self.w / 2, self.y)

    def center(self):
        return self.x, self.y - self.h / 2

    @property
    def alive(self):
        return not self.eliminated and self.dead_t == 0

    def in_iframes(self):
        if self.invuln > 0:
            return True
        if self.dodge_t > 0:
            elapsed = PHYS["dodge_ticks"] - self.dodge_t
            lo, hi = PHYS["dodge_iframes"]
            return lo <= elapsed <= hi
        return False

    def state_code(self):
        if self.eliminated:
            return "e"
        if self.dead_t:
            return "x"
        if self.hitstun:
            return "h"
        if self.dodge_t:
            return "d"
        if self.move:
            return "m"
        if not self.grounded:
            return "a"
        return "r" if abs(self.vx) > 0.8 else "i"


class Item:
    def __init__(self, iid, kind, x, y):
        self.id = iid
        self.kind = kind
        self.x, self.y = x, y
        self.vx = self.vy = 0.0
        self.state = "fall"                 # fall | ground | thrown
        self.owner = None
        self.life = ITEM["lifetime"]
        self.hit = set()

    def box(self):
        s = ITEM["size"] / 2
        return (self.x - s, self.y - s, self.x + s, self.y + s)


class Game:
    def __init__(self, map_id, fighters, stocks=3, time_limit=240, teams=False, seed=None):
        self.map_id = map_id
        self.map = MAPS[map_id]
        self.fighters = {}
        self.order = []
        self.teams = teams
        self.stocks = stocks
        self.time_limit = int(time_limit * TICK_RATE) if time_limit else 0
        self.rng = random.Random(seed)
        self.t = 0
        self.items = []
        self.item_seq = 0
        self.next_item = COUNTDOWN + ITEM["spawn_every"] // 2
        self.events = []
        self.over = False
        self.winner = None
        self.reason = None
        for i, f in enumerate(fighters):
            f.stocks = stocks
            sx, sy = self.map["spawns"][i % len(self.map["spawns"])]
            f.x, f.y = float(sx), float(sy)
            f.facing = 1 if sx < self.map["camera"][0] else -1
            if f.bot:
                f.brain = Brain(f.bot, self.rng.random())
            self.fighters[f.id] = f
            self.order.append(f.id)
        self.start_sides = len(self.sides())

    # -- Hilfen ----------------------------------------------------------------
    def side_of(self, f):
        return f.team if (self.teams and f.team) else f.id

    def sides(self):
        return {self.side_of(f) for f in self.fighters.values() if not f.eliminated}

    def enemies(self, a, b):
        return a.id != b.id and not (self.teams and a.team and a.team == b.team)

    def emit(self, _kind, **data):
        data["k"] = _kind
        self.events.append(data)

    def set_input(self, fid, held, pressed):
        f = self.fighters.get(fid)
        if f and not f.bot:
            f.held = int(held) & 511
            f.pending |= int(pressed) & 511

    def remove(self, fid):
        """Spieler hat die Verbindung verloren: scheidet aus, Spiel läuft weiter."""
        f = self.fighters.get(fid)
        if f and not f.eliminated:
            f.connected = False
            f.eliminated = True
            f.elim_tick = self.t
            f.held = f.pending = 0
            self.emit("left", id=fid)
            self.check_end()

    def stage_bounds(self):
        xs = [s[0] for s in self.map["solid"]] + [s[2] for s in self.map["solid"]]
        top = min(s[1] for s in self.map["solid"])
        return min(xs), max(xs), top

    # -- Hauptschleife ------------------------------------------------------------
    def tick(self):
        if self.over:
            return
        self.t += 1
        live = self.t > COUNTDOWN
        if self.t == COUNTDOWN:
            self.emit("go")
        for fid in self.order:
            f = self.fighters[fid]
            if f.brain and live and f.alive:
                f.brain.update(self, f)
            self.step_fighter(f, live)
        if live:
            self.resolve_hits()
            self.step_items()
            self.check_kos()
            if self.time_limit and self.t >= COUNTDOWN + self.time_limit and not self.over:
                self.finish("time")

    # -- Kämpfer ------------------------------------------------------------------
    def step_fighter(self, f, live):
        if f.eliminated:
            return
        if f.dead_t:
            f.dead_t -= 1
            if f.dead_t == 0:
                self.respawn(f)
            return
        pressed = f.pending if live else 0
        f.pending = 0
        if f.freeze > 0:                      # Treffer-Pause: Eingaben gehen nicht verloren
            f.pending |= pressed
            f.freeze -= 1
            return
        for bit, name in ACTIONS:
            if pressed & bit:
                f.buffer[name] = PHYS["input_buffer"]
        if pressed & DOWN:
            f.buffer["down"] = 2
        for k in list(f.buffer):
            f.buffer[k] -= 1
            if f.buffer[k] < 0:
                del f.buffer[k]
        if f.dodge_cd:
            f.dodge_cd -= 1
        if f.invuln:
            f.invuln -= 1
        if f.drop_t:
            f.drop_t -= 1
        if f.coyote:
            f.coyote -= 1
        held = f.held if live else 0
        hdir = (1 if held & RIGHT else 0) - (1 if held & LEFT else 0)

        if f.hitstun > 0:
            f.hitstun -= 1
            f.vy = min(f.vy + PHYS["launch_gravity"], PHYS["max_fall"] * 1.4)
            f.vx *= PHYS["launch_drag"]
            self.integrate(f)
            return
        if f.dodge_t > 0:
            self.step_dodge(f)
            return
        if f.move:
            self.step_move(f, held, hdir)
            return
        self.step_free(f, held, hdir)

    def step_free(self, f, held, hdir):
        run = PHYS["run"] * f.speed
        if f.grounded:
            if hdir:
                f.vx += (hdir * run - f.vx) * min(1.0, PHYS["ground_accel"] / run * 2.2)
                f.facing = hdir
            else:
                f.vx *= PHYS["ground_friction"]
                if abs(f.vx) < 0.15:
                    f.vx = 0.0
        else:
            if hdir:
                target = hdir * PHYS["air_max"] * f.speed
                if (target - f.vx) * hdir > 0:
                    f.vx += hdir * min(PHYS["air_accel"], abs(target - f.vx))
                f.facing = hdir
            else:
                f.vx *= PHYS["air_drag"]
        # Durchfallen durch weiche Plattformen
        if f.grounded and "down" in f.buffer and self.on_soft(f):
            f.buffer.pop("down", None)
            f.drop_t = PHYS["drop_through"]
            f.grounded = False
            f.y += 2
        if "jump" in f.buffer:
            if f.grounded or f.coyote:
                f.vy = PHYS["jump"]
                f.grounded = False
                f.coyote = 0
                f.buffer.pop("jump")
                self.emit("jump", id=f.id)
            elif f.jumps > 0:
                f.vy = PHYS["air_jump"]
                f.jumps -= 1
                f.buffer.pop("jump")
                self.emit("jump", id=f.id, air=1)
        if "dodge" in f.buffer and f.dodge_cd == 0 and (f.grounded or not f.air_dodged):
            f.buffer.pop("dodge")
            vdir = (1 if held & DOWN else 0) - (1 if held & UP else 0)
            f.dodge_t = PHYS["dodge_ticks"]
            n = math.hypot(hdir, vdir) or 1.0
            f.dodge_dir = (hdir / n, vdir / n)
            if not f.grounded:
                f.air_dodged = True
            f.dodge_cd = int(PHYS["dodge_cooldown"] * f.dodge_cd_mult)
            self.emit("dodge", id=f.id)
            self.step_dodge(f)
            return
        if "throw" in f.buffer:
            f.buffer.pop("throw")
            if f.weapon != "fists":
                self.throw_weapon(f, held)
            else:
                self.try_pickup(f)
        for kind in ("heavy", "light"):
            if kind in f.buffer:
                mid = self.choose_move(f, held, hdir, kind)
                if mid:
                    f.buffer.pop(kind)
                    if hdir:
                        f.facing = hdir
                    self.start_move(f, mid)
                    self.step_move(f, held, hdir)
                    return
                f.buffer.pop(kind)
        self.apply_gravity(f, held)
        self.integrate(f)

    def choose_move(self, f, held, hdir, kind):
        up, down = held & UP, held & DOWN
        if f.grounded:
            if kind == "light":
                return "dlight" if down else "ulight" if up else "slight" if hdir else "nlight"
            return "dsig" if down else "ssig" if hdir else "nsig"
        if kind == "light":
            return "dair" if down else "uair" if up else "sair" if hdir else "nair"
        if down:
            return "gpound"
        if f.recovery_used:
            return None
        return "recovery"

    def start_move(self, f, mid):
        f.move = mid
        f.move_t = 0
        f.move_hit = set()
        f.charge = 0
        if mid == "recovery":
            f.recovery_used = True
        self.emit("swing", id=f.id, m=mid)

    def move_frames(self, f, m):
        sp = WEAPONS[f.weapon]["speed"]
        s = max(2, int(round(m["s"] * sp)))
        r = max(4, int(round(m["r"] * sp)))
        return s, m["a"], r

    def step_move(self, f, held, hdir):
        m = MOVES[f.move]
        s, a, r = self.move_frames(f, m)
        # Aufladen: kurz vor dem Treffer, solange schwer gehalten wird
        if m.get("charge") and f.move_t == s - 1 and held & HEAVY and f.charge < m["charge"]:
            f.charge += 1
            f.vx *= PHYS["ground_friction"]
            self.apply_gravity(f, 0)
            self.integrate(f)
            return
        f.move_t += 1
        if f.move_t == s:
            if m.get("vx"):
                f.vx = f.facing * m["vx"] * (0.7 + 0.3 * f.speed)
            if m.get("vy"):
                f.vy = m["vy"]
                f.grounded = False
        pound_active = m.get("pound") and s <= f.move_t < s + a
        if pound_active:
            f.vy = 22.0
            f.vx *= 0.9
        elif f.grounded:
            f.vx *= PHYS["ground_friction"] if not m.get("vx") or f.move_t > s + a else 0.92
        else:
            if hdir:                                      # etwas Luftsteuerung während Luftangriffen
                target = hdir * PHYS["air_max"] * f.speed * 0.8
                if (target - f.vx) * hdir > 0:
                    f.vx += hdir * min(PHYS["air_accel"] * 0.6, abs(target - f.vx))
            self.apply_gravity(f, held if not m.get("vy") else 0)
        was_air = not f.grounded
        self.integrate(f)
        if was_air and f.grounded and m.get("air"):
            # Landung bricht Luftangriffe ab (Bodenstampfer: Landelag mit Treffer)
            if m.get("pound"):
                f.move_t = s + a
                self.emit("pound", id=f.id, x=round(f.x), y=round(f.y))
            else:
                f.move = None
                return
        if f.move_t >= s + a + r:
            f.move = None

    def step_dodge(self, f):
        elapsed = PHYS["dodge_ticks"] - f.dodge_t
        f.dodge_t -= 1
        dx, dy = f.dodge_dir
        if elapsed < PHYS["dodge_move_ticks"] and (dx or dy):
            f.vx = dx * PHYS["dodge_speed"]
            f.vy = dy * PHYS["dodge_speed"] if not f.grounded else 0.0
        else:
            f.vx *= 0.8
            if not f.grounded:
                f.vy = min(f.vy + PHYS["gravity"] * 0.5, PHYS["max_fall"])
        self.integrate(f)

    def apply_gravity(self, f, held):
        if f.grounded:
            return
        fast = held & DOWN and f.vy > 0
        f.vy += PHYS["gravity"] * (1.6 if fast else 1.0)
        f.vy = min(f.vy, PHYS["fast_fall"] if fast else PHYS["max_fall"])

    # -- Kollision ----------------------------------------------------------------
    def on_soft(self, f):
        for x1, x2, y in self.map["soft"]:
            if x1 <= f.x <= x2 and abs(f.y - y) < 0.5:
                return True
        return False

    def supported(self, f):
        hw = f.w / 2
        for x1, y1, x2, y2 in self.map["solid"]:
            if f.x + hw > x1 and f.x - hw < x2 and abs(f.y - y1) < 0.5:
                return True
        if f.drop_t == 0:
            for x1, x2, y in self.map["soft"]:
                if x1 <= f.x <= x2 and abs(f.y - y) < 0.5:
                    return True
        return False

    def integrate(self, f):
        hw = f.w / 2
        # x-Achse gegen feste Blöcke
        f.x += f.vx
        for x1, y1, x2, y2 in self.map["solid"]:
            if f.y > y1 + 0.5 and f.y - f.h < y2 and f.x + hw > x1 and f.x - hw < x2:
                if f.vx > 0 and f.x - f.vx + hw <= x1 + 0.01:
                    f.x = x1 - hw
                elif f.vx < 0 and f.x - f.vx - hw >= x2 - 0.01:
                    f.x = x2 + hw
                else:
                    f.x = x1 - hw if f.x < (x1 + x2) / 2 else x2 + hw
                f.vx = 0.0
        # y-Achse
        prev_y = f.y
        f.y += f.vy
        landed = False
        for x1, y1, x2, y2 in self.map["solid"]:
            if f.x + hw > x1 and f.x - hw < x2:
                if f.vy >= 0 and prev_y <= y1 + 0.01 and f.y >= y1:
                    f.y = y1
                    landed = True
                elif f.vy < 0 and prev_y - f.h >= y2 - 0.01 and f.y - f.h < y2:
                    f.y = y2 + f.h
                    f.vy = 0.0
        if f.drop_t == 0 and f.vy >= 0:
            for x1, x2, y in self.map["soft"]:
                if x1 <= f.x <= x2 and prev_y <= y + 0.01 and f.y >= y:
                    f.y = y
                    landed = True
        if landed:
            if not f.grounded and f.hitstun:
                f.hitstun = max(0, f.hitstun - 6)       # harte Landung verkürzt Taumeln etwas
            f.vy = 0.0
            if not f.grounded:
                f.grounded = True
                f.jumps = f.max_air_jumps
                f.air_dodged = False
                f.recovery_used = False
        elif f.grounded and not self.supported(f):
            f.grounded = False
            f.coyote = PHYS["coyote"]
        elif not landed and f.vy != 0:
            f.grounded = False

    # -- Treffer ------------------------------------------------------------------
    def hitbox(self, f):
        m = MOVES[f.move]
        dx, dy, w, h = m["box"]
        reach = WEAPONS[f.weapon]["reach"] * m.get("reach", 0)
        if dx == 0 or m.get("radial"):
            w += reach
            cx = f.x + f.facing * dx
        else:
            w += reach
            cx = f.x + f.facing * (dx + reach / 2)
        cy = f.y - f.h / 2 + dy
        return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)

    def resolve_hits(self):
        hits = []
        for a in self.fighters.values():
            if not a.alive or not a.move or a.freeze:
                continue
            m = MOVES[a.move]
            s, act, _ = self.move_frames(a, m)
            if not (s <= a.move_t < s + act):
                continue
            box = self.hitbox(a)
            for v in self.fighters.values():
                if v is a or not v.alive or v.id in a.move_hit or not self.enemies(a, v) or v.in_iframes():
                    continue
                if overlap(box, v.hurtbox()):
                    hits.append((a, v, m))
        for a, v, m in hits:
            a.move_hit.add(v.id)
            cmax = m.get("charge") or 1
            cf = a.charge / cmax if m.get("charge") else 0.0
            dmg = m["dmg"] * WEAPONS[a.weapon]["dmg"] * a.power * (1 + 0.5 * cf)
            if a.weapon == a.favorite:
                dmg *= FAVORITE_BONUS
            kbmul = WEAPONS[a.weapon]["kb"] * a.power * (1 + 0.25 * cf)
            if m.get("radial"):
                d = 1 if v.x > a.x else -1 if v.x < a.x else a.facing
            else:
                d = a.facing
            self.apply_hit(a, v, dmg, m["kb"], m["kg"], m["ang"], d, kbmul, a.move)

    def apply_hit(self, a, v, dmg, kb, kg, ang, d, kbmul, what):
        v.damage = min(999.0, v.damage + dmg)
        force = (kb + kg * v.damage) * kbmul / (v.weight ** 0.7) * PHYS["launch_scale"]
        if ang < 0 and v.grounded:
            ang = 40                               # Spike gegen Bodenstehende prallt ab
        rad = math.radians(ang)
        v.vx = math.cos(rad) * force * d
        v.vy = -math.sin(rad) * force
        if v.vy < 0:
            v.grounded = False
        v.hitstun = int(PHYS["hitstun_base"] + force * PHYS["hitstun_per_force"])
        v.move = None
        v.dodge_t = 0
        v.recovery_used = False
        v.air_dodged = False
        v.charge = 0
        pause = int(min(PHYS["hitpause_max"], PHYS["hitpause_base"] + dmg / 3))
        v.freeze = pause
        if a is not None:
            a.freeze = max(a.freeze, pause)
            a.dmg_dealt += dmg
            v.last_hit_by = a.id
            v.last_hit_tick = self.t
        cx, cy = v.center()
        self.emit("hit", v=v.id, a=a.id if a else None, x=round(cx), y=round(cy), f=round(force, 1),
                  d=round(dmg, 1), w=what)

    # -- Waffen -------------------------------------------------------------------
    def spawn_item(self):
        x, y = self.rng.choice(self.map["item_spawns"])
        self.item_seq += 1
        it = Item(self.item_seq, self.rng.choice(PICKUP_WEAPONS), float(x + self.rng.randint(-60, 60)), float(y))
        self.items.append(it)
        self.emit("item", id=it.id, kind=it.kind)

    def try_pickup(self, f):
        hb = f.hurtbox()
        for it in self.items:
            if it.state != "thrown" and overlap(hb, it.box()):
                f.weapon = it.kind
                self.items.remove(it)
                self.emit("pickup", id=f.id, kind=it.kind)
                return True
        return False

    def throw_weapon(self, f, held):
        self.item_seq += 1
        cx, cy = f.center()
        it = Item(self.item_seq, f.weapon, cx + f.facing * 20, cy - 10)
        it.state = "thrown"
        it.owner = f.id
        sp = ITEM["throw_speed"]
        if held & UP:
            it.vx, it.vy = f.facing * sp * 0.6, -sp * 0.7
        elif held & DOWN and not f.grounded:
            it.vx, it.vy = f.facing * sp * 0.4, sp * 0.8
        else:
            it.vx, it.vy = f.facing * sp, -2.0
        f.weapon = "fists"
        self.items.append(it)
        self.emit("throw", id=f.id, kind=it.kind)

    def step_items(self):
        if self.t >= self.next_item:
            self.next_item = self.t + ITEM["spawn_every"]
            if sum(1 for i in self.items if i.state != "thrown") < ITEM["max_items"]:
                self.spawn_item()
        b = self.map["blast"]
        for it in list(self.items):
            if it.state == "ground":
                it.life -= 1
                if it.life <= 0:
                    self.items.remove(it)
                continue
            it.vy = min(it.vy + (0.35 if it.state == "thrown" else 0.5), 14)
            prev = it.y
            it.x += it.vx
            it.y += it.vy
            s = ITEM["size"] / 2
            if it.state == "thrown":
                for v in self.fighters.values():
                    owner = self.fighters.get(it.owner)
                    if (not v.alive or v.id == it.owner or v.id in it.hit or v.in_iframes()
                            or (owner and not self.enemies(owner, v))):
                        continue
                    if overlap(it.box(), v.hurtbox()):
                        it.hit.add(v.id)
                        d = 1 if it.vx >= 0 else -1
                        self.apply_hit(owner, v, ITEM["throw_dmg"], ITEM["throw_kb"], ITEM["throw_kg"], ITEM["throw_ang"],
                                       d, 1.0, "throw")
                        it.state = "fall"
                        it.vx = -it.vx * 0.2
                        it.vy = -6
                        break
            for x1, y1, x2, y2 in self.map["solid"]:
                if x1 < it.x < x2:
                    if it.vy >= 0 and prev + s <= y1 + 0.01 and it.y + s >= y1:
                        it.y = y1 - s
                        self.land_item(it)
                    elif y1 < it.y < y2:
                        it.vx = -it.vx * 0.3
                        it.state = "fall"
            if it.state != "ground" and it.vy >= 0:
                for x1, x2, y in self.map["soft"]:
                    if x1 <= it.x <= x2 and prev + s <= y + 0.01 and it.y + s >= y:
                        it.y = y - s
                        self.land_item(it)
            if it.x < b[0] or it.x > b[2] or it.y > b[3]:
                self.items.remove(it)

    @staticmethod
    def land_item(it):
        it.state = "ground"
        it.vx = it.vy = 0.0
        it.owner = None

    # -- KOs & Ende ----------------------------------------------------------------
    def check_kos(self):
        x1, y1, x2, y2 = self.map["blast"]
        for f in self.fighters.values():
            if not f.alive:
                continue
            cx, cy = f.center()
            if cx < x1 or cx > x2 or cy > y2 or cy < y1:
                self.ko(f, max(x1, min(x2, cx)), max(y1, min(y2, cy)))

    def ko(self, f, x, y):
        f.stocks -= 1
        f.falls += 1
        killer = None
        if f.last_hit_by and f.last_hit_by != f.id and self.t - f.last_hit_tick <= PHYS["ko_credit_ticks"]:
            killer = self.fighters.get(f.last_hit_by)
            if killer:
                killer.kos += 1
        self.emit("ko", id=f.id, by=killer.id if killer else None, x=round(x), y=round(y))
        f.weapon = "fists"
        f.move = None
        f.hitstun = f.dodge_t = f.freeze = 0
        f.vx = f.vy = 0.0
        f.held = 0
        if f.stocks <= 0:
            f.eliminated = True
            f.elim_tick = self.t
            self.emit("out", id=f.id)
            self.check_end()
        else:
            f.dead_t = PHYS["respawn_ticks"]

    def respawn(self, f):
        cx = self.map["camera"][0]
        top = min(s[1] for s in self.map["solid"])
        f.x = float(cx + self.rng.randint(-80, 80))
        f.y = float(top - 330)
        f.vx = f.vy = 0.0
        f.damage = 0.0
        f.grounded = False
        f.jumps = f.max_air_jumps
        f.air_dodged = f.recovery_used = False
        f.invuln = PHYS["spawn_invuln"]
        f.last_hit_by = None
        self.emit("spawn", id=f.id)

    def check_end(self):
        if self.over:
            return
        if self.start_sides >= 2 and len(self.sides()) <= 1:
            self.finish("ko")
        elif len(self.sides()) == 0:
            self.finish("ko")

    def ranking(self):
        alive = [f for f in self.fighters.values() if not f.eliminated]
        alive.sort(key=lambda f: (-f.stocks, f.damage))
        dead = sorted((f for f in self.fighters.values() if f.eliminated), key=lambda f: -(f.elim_tick or 0))
        return alive + dead

    def finish(self, reason):
        self.over = True
        self.reason = reason
        rank = self.ranking()
        top = rank[0] if rank else None
        self.winner = self.side_of(top) if top else None
        self.emit("end", winner=self.winner, reason=reason)

    def results(self):
        rows = []
        for place, f in enumerate(self.ranking(), 1):
            rows.append(dict(id=f.id, name=f.name, legend=f.legend, team=f.team, bot=bool(f.bot), place=place,
                             kos=f.kos, falls=f.falls, dmg=round(f.dmg_dealt), stocks=max(0, f.stocks),
                             won=self.side_of(f) == self.winner))
        return dict(winner=self.winner, reason=self.reason, teams=self.teams, rows=rows,
                    seconds=round(max(0, self.t - COUNTDOWN) / TICK_RATE))

    # -- Netz-Darstellung ----------------------------------------------------------
    def snapshot(self):
        ps = []
        for fid in self.order:
            f = self.fighters[fid]
            if not f.connected and f.eliminated:
                continue
            ps.append([f.id, round(f.x, 1), round(f.y, 1), f.facing, f.state_code(), f.move or "",
                       f.move_t, f.charge, round(f.damage), f.stocks, f.weapon,
                       1 if f.in_iframes() else 0, 1 if f.grounded else 0, round(f.vx, 1), round(f.vy, 1)])
        its = [[i.id, i.kind, round(i.x), round(i.y), i.state[0], i.life] for i in self.items]
        remain = max(0, COUNTDOWN + self.time_limit - self.t) // TICK_RATE if self.time_limit else -1
        return dict(t=self.t, p=ps, i=its, e=self.events, cd=max(0, COUNTDOWN - self.t), tl=remain)

    def roster(self):
        return [dict(id=f.id, name=f.name, legend=f.legend, team=f.team, color=f.color, bot=bool(f.bot),
                     w=round(f.w), h=round(f.h), favorite=f.favorite) for f in self.fighters.values()]


# --------------------------------------------------------------------------- #
# Bot-KI
# --------------------------------------------------------------------------- #
class Brain:
    def __init__(self, level, seed):
        self.cfg = DIFFICULTY.get(level, DIFFICULTY["normal"])
        self.rng = random.Random(seed)
        self.wait = 0
        self.hold = 0
        self.hold_t = 0
        self.target = None

    def update(self, g, f):
        f.held = self.hold if self.hold_t > 0 else 0
        if self.hold_t > 0:
            self.hold_t -= 1
        self.wait -= 1
        if self.wait > 0 and not self.danger(g, f):
            return
        self.wait = self.cfg["think"] + self.rng.randint(0, 3)
        held, pressed = self.decide(g, f)
        self.hold = held
        self.hold_t = self.cfg["think"] + 2
        f.held = held
        f.pending |= pressed

    def danger(self, g, f):
        """Gegner holt in der Nähe zum Schlag aus -> außerplanmäßig reagieren."""
        for e in g.fighters.values():
            if e.alive and g.enemies(e, f) and e.move and abs(e.x - f.x) < 150 and abs(e.y - f.y) < 110:
                m = MOVES[e.move]
                s, _, _ = g.move_frames(e, m)
                if e.move_t < s and self.rng.random() < self.cfg["dodge"] * 0.5:
                    return True
        return False

    def decide(self, g, f):
        rng, cfg = self.rng, self.cfg
        left, right, top = g.stage_bounds()
        held = pressed = 0
        offstage = f.x < left - 10 or f.x > right + 10 or f.y > top + 40
        # 1. Zurückkehren
        if offstage or (not f.grounded and (f.x < left + 20 or f.x > right - 20) and f.vy > 2 and f.y > top - 60):
            toward = RIGHT if f.x < (left + right) / 2 else LEFT
            held |= toward
            if f.vy > -2 and f.y > top - 150:
                if f.jumps > 0 or f.coyote:
                    pressed |= JUMP
                elif not f.recovery_used and f.y > top - 40:
                    held |= UP
                    pressed |= HEAVY
            return held, pressed
        # 2. Ziel wählen
        enemies = [e for e in g.fighters.values() if e.alive and g.enemies(f, e) and e.invuln < 60]
        if not enemies:
            return held, pressed
        tgt = min(enemies, key=lambda e: abs(e.x - f.x) + abs(e.y - f.y) * 0.7)
        dx, dy = tgt.x - f.x, (tgt.y - tgt.h / 2) - (f.y - f.h / 2)
        dist = abs(dx)
        # Ausweichen, wenn der Gegner ausholt
        if tgt.move and dist < 160 and abs(dy) < 120 and f.dodge_cd == 0 and rng.random() < cfg["dodge"]:
            m = MOVES[tgt.move]
            s, _, _ = g.move_frames(tgt, m)
            if tgt.move_t < s:
                held |= (LEFT if dx > 0 else RIGHT) if rng.random() < 0.5 else 0
                pressed |= DODGE
                return held, pressed
        # Waffe holen
        if f.weapon == "fists":
            items = [i for i in g.items if i.state != "thrown" and abs(i.x - f.x) < 360 and abs(i.y - f.y) < 220]
            if items and dist > 180:
                it = min(items, key=lambda i: abs(i.x - f.x))
                if abs(it.x - f.x) < 20 and abs(it.y - (f.y - f.h / 2)) < 50:
                    pressed |= THROW
                else:
                    held |= RIGHT if it.x > f.x else LEFT
                    if it.y < f.y - 120 and f.grounded:
                        pressed |= JUMP
                return held, pressed
        elif dist > 380 and abs(dy) < 60 and rng.random() < 0.08 * cfg["aggression"]:
            held |= RIGHT if dx > 0 else LEFT
            pressed |= THROW
            return held, pressed
        reach = 70 + WEAPONS[f.weapon]["reach"]
        side = RIGHT if dx > 0 else LEFT
        # 3. Angreifen, wenn in Reichweite
        if dist < reach and abs(dy) < 60 and rng.random() < cfg["aggression"]:
            if rng.random() > cfg["precision"]:
                side = LEFT if side == RIGHT else RIGHT     # Fehler: falsche Richtung
            kill = tgt.damage > 110 and rng.random() < 0.6
            if f.grounded:
                held |= side
                pressed |= HEAVY if kill or rng.random() < 0.2 else LIGHT
            else:
                held |= side
                pressed |= LIGHT
            return held, pressed
        if dist < 90 and dy < -50 and rng.random() < cfg["aggression"]:
            held |= UP
            pressed |= LIGHT if rng.random() < 0.7 else HEAVY
            return held, pressed
        if dist < 70 and dy > 50 and not f.grounded:
            held |= DOWN
            pressed |= LIGHT
            return held, pressed
        # 4. Hinlaufen, ohne von der Bühne zu fallen
        nx = f.x + (60 if dx > 0 else -60)
        if not (left + 10 < nx < right - 10) and f.grounded and tgt.y > top + 20:
            return held, pressed                     # Gegner ist draußen – Kante halten
        if dist > reach * 0.7:
            held |= side
        if dy < -90 and f.grounded and rng.random() < 0.6:
            pressed |= JUMP
        elif dy < -60 and not f.grounded and f.vy > 0 and f.jumps > 0 and rng.random() < 0.4:
            pressed |= JUMP
        if dy > 80 and f.grounded and g.on_soft(f):
            held |= DOWN
            pressed |= DOWN
        return held, pressed
