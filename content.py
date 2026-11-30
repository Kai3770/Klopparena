# -*- coding: utf-8 -*-
"""Spielinhalte der Klopparena: Kämpfer, Waffen, Angriffe und Arenen.

Koordinaten: Pixel, y wächst nach unten. Zeit: Ticks (60 pro Sekunde).
Hitboxen sind relativ zur Spielermitte; dx zeigt in Blickrichtung.
Winkel in Grad: 0 = waagerecht nach vorn, 90 = gerade nach oben, negative Werte schlagen nach unten.
"""

TICK_RATE = 60

PLAYER_W = 40
PLAYER_H = 72

# --------------------------------------------------------------------------- #
# Kämpfer
# --------------------------------------------------------------------------- #
LEGENDS = {
    "ronja": dict(name="Ronja", title="Wikingerin", color="#e2613b", speed=1.0, weight=1.05, power=1.02,
                  air_jumps=2, weapons=["hammer", "axe"], desc="Ausgewogen und kräftig – Hammer und Axt."),
    "kiro": dict(name="Kiro", title="Schattenläufer", color="#3fa2ff", speed=1.18, weight=0.95, power=1.09,
                 air_jumps=2, weapons=["spear", "katars"], desc="Sehr schnell und wendig, fliegt aber früh."),
    "bruno": dict(name="Bruno", title="Bärenringer", color="#a0703f", speed=0.9, weight=1.18, power=1.05,
                  air_jumps=2, weapons=["gauntlets", "hammer"], desc="Langsam, schwer und schlägt hart."),
    "lyra": dict(name="Lyra", title="Sternenmagierin", color="#b26cff", speed=1.04, weight=0.94, power=1.04,
                 air_jumps=3, weapons=["bow", "spear"], desc="Ein zusätzlicher Luftsprung – kehrt fast immer zurück."),
    "zed": dict(name="Zed", title="Kampfroboter", color="#8fa3b5", speed=0.95, weight=1.15, power=0.98,
                air_jumps=2, weapons=["blasters", "sword"], desc="Schwer gepanzert, Ausweichen lädt schneller nach.",
                dodge_cd=0.7),
    "pip": dict(name="Pip", title="Kobold", color="#62d96a", speed=1.25, weight=0.86, power=1.0,
                air_jumps=2, weapons=["katars", "bow"], desc="Winzig, flink und nervig schwer zu treffen.", small=True),
}

# --------------------------------------------------------------------------- #
# Waffen: verändern das Grund-Moveset
#   reach: zusätzliche Reichweite nach vorn, dmg/kb: Faktoren, speed: Faktor auf Anlauf/Erholung
#   Wie im Original: ohne Waffe (Fäuste) schlägt man schwächer.
# --------------------------------------------------------------------------- #
WEAPONS = {
    "fists": dict(name="Fäuste", reach=0, dmg=0.85, kb=0.9, speed=1.0),
    "sword": dict(name="Schwert", reach=22, dmg=1.1, kb=1.0, speed=0.95),
    "hammer": dict(name="Hammer", reach=18, dmg=1.35, kb=1.18, speed=1.3),
    "spear": dict(name="Speer", reach=42, dmg=1.05, kb=1.0, speed=1.1),
    "axe": dict(name="Axt", reach=24, dmg=1.25, kb=1.12, speed=1.2),
    "katars": dict(name="Katare", reach=8, dmg=0.96, kb=0.95, speed=0.75),
    "gauntlets": dict(name="Handschuhe", reach=6, dmg=1.0, kb=1.05, speed=0.85),
    "blasters": dict(name="Blaster", reach=8, dmg=0.85, kb=0.9, speed=0.95, ranged=True),
    "bow": dict(name="Bogen", reach=12, dmg=0.9, kb=0.95, speed=1.0, ranged=True),
}
WEAPON_TYPES = [w for w in WEAPONS if w != "fists"]

# Projektile: (art, tempo, winkel° relativ zur Blickrichtung, schaden, kb, kg, rückstoßwinkel, lebensdauer, schwerkraft)
def _proj(kind, speed, ang, dmg, kb, kg, kang, life=40, g=0.0, n=1, spread=0):
    return dict(kind=kind, speed=speed, ang=ang, dmg=dmg, kb=kb, kg=kg, kang=kang, life=life, g=g, n=n, spread=spread)


# Abweichungen vom Grund-Moveset je Waffe (werden über MOVES gelegt)
WEAPON_MOVES = {
    "hammer": dict(
        nsig=dict(name="Hammerschlag", box=(22, -40, 80, 70), dmg=18, ang=80),
        dsig=dict(name="Erdspalter", box=(0, 26, 200, 34), ang=55),
        dlight=dict(ang=60), sair=dict(ang=35, dmg=9),
    ),
    "axe": dict(
        uair=dict(name="Axtwirbel", box=(0, -40, 110, 60), radial=True, ang=82),
        sair=dict(name="Axthieb", ang=8, dmg=9),
        nsig=dict(name="Spaltschlag", s=16, box=(30, -20, 90, 80), ang=70),
    ),
    "spear": dict(
        slight=dict(name="Speerstoß", vx=6), dair=dict(name="Speerfall", box=(0, 60, 26, 64), ang=-50),
        ssig=dict(name="Durchbohren", vx=9, ang=28),
    ),
    "katars": dict(
        nlight=dict(name="Doppelstich", a=2, r=8), slight=dict(name="Klingensprung", vx=7),
        recovery=dict(name="Wirbelklinge", vy=-18.5), dair=dict(ang=-40),
    ),
    "gauntlets": dict(
        slight=dict(name="Rammfaust", vx=8, dmg=9), nsig=dict(name="Uppercut", box=(28, -42, 60, 74), ang=86),
        ssig=dict(name="Kometenschlag", vx=11, ang=30),
    ),
    "blasters": dict(
        nlight=dict(name="Schuss hoch", nohit=True, proj=_proj("bullet", 22, 45, 5, 3.0, 0.03, 45, life=30)),
        slight=dict(name="Schuss", nohit=True, proj=_proj("bullet", 24, 0, 6, 3.5, 0.035, 20, life=34)),
        sair=dict(name="Luftschuss", nohit=True, proj=_proj("bullet", 24, 0, 6, 3.5, 0.035, 25, life=30)),
        dair=dict(name="Schuss runter", nohit=True, proj=_proj("bullet", 22, -60, 6, 3.5, 0.035, -40, life=26)),
        ssig=dict(name="Großer Knall", nohit=True, proj=_proj("blast", 15, 0, 14, 6.5, 0.1, 35, life=40)),
    ),
    "bow": dict(
        nlight=dict(name="Pfeil hoch", nohit=True, proj=_proj("arrow", 20, 50, 6, 3.5, 0.035, 50, life=40, g=0.15)),
        slight=dict(name="Pfeil", nohit=True, proj=_proj("arrow", 22, 3, 7, 4.0, 0.04, 22, life=45, g=0.12)),
        sair=dict(name="Luftpfeil", nohit=True, proj=_proj("arrow", 22, 0, 7, 4.0, 0.04, 25, life=40, g=0.12)),
        dair=dict(name="Pfeilregen", nohit=True, proj=_proj("arrow", 20, -65, 7, 4.0, 0.04, -45, life=30, g=0.1)),
        ssig=dict(name="Pfeilfächer", nohit=True,
                  proj=_proj("arrow", 22, 6, 9, 5.5, 0.1, 30, life=45, g=0.1, n=3, spread=9)),
    ),
}

# --------------------------------------------------------------------------- #
# Grund-Moveset (Fäuste). Felder:
#   s/a/r   Anlauf-, Aktiv-, Erholungs-Ticks
#   box     (dx, dy, w, h) Hitbox relativ zur Mitte, dx in Blickrichtung
#   dmg     Schaden in %     kb/kg  Grund- und Wachstums-Rückstoß     ang  Winkel
#   vx/vy   Bewegung beim Ende des Anlaufs (vx in Blickrichtung)
#   charge  bis zu so viele Ticks aufladbar (Halten der Taste)
#   radial  Rückstoß zeigt vom Angreifer weg (für Angriffe nach beiden Seiten)
#   reach   Anteil der Waffenreichweite, der auf diese Hitbox wirkt (0..1)
#   air     nur in der Luft / ground nur am Boden
# --------------------------------------------------------------------------- #
MOVES = {
    # leichte Bodenangriffe
    "nlight": dict(name="Stoß", s=4, a=3, r=11, box=(34, -8, 42, 28), dmg=6, kb=4.0, kg=0.05, ang=30, reach=1.0),
    "slight": dict(name="Seitenhieb", s=5, a=4, r=13, box=(42, -4, 52, 30), dmg=8, kb=5.0, kg=0.06, ang=22, vx=4, reach=1.0),
    "ulight": dict(name="Aufwärtshaken", s=5, a=4, r=13, box=(12, -48, 54, 44), dmg=7, kb=4.5, kg=0.06, ang=84, reach=0.4),
    "dlight": dict(name="Fußfeger", s=5, a=4, r=15, box=(32, 26, 64, 22), dmg=7, kb=4.0, kg=0.05, ang=72, vx=3, reach=0.8),
    # leichte Luftangriffe
    "nair": dict(name="Wirbel", s=4, a=6, r=11, box=(0, 0, 84, 76), dmg=7, kb=4.5, kg=0.05, ang=45, radial=True, air=True, reach=0.3),
    "sair": dict(name="Luftschlag", s=5, a=5, r=12, box=(42, -2, 54, 32), dmg=8, kb=5.0, kg=0.06, ang=28, air=True, reach=1.0),
    "uair": dict(name="Luftaufwärts", s=5, a=5, r=12, box=(6, -50, 60, 42), dmg=7, kb=4.5, kg=0.06, ang=86, air=True, reach=0.4),
    "dair": dict(name="Luftstampfer", s=6, a=6, r=14, box=(4, 44, 52, 34), dmg=9, kb=5.0, kg=0.06, ang=-65, air=True, reach=0.3),
    # Signaturen (schwer, aufladbar)
    "nsig": dict(name="Himmelsschlag", s=14, a=5, r=22, box=(18, -34, 72, 64), dmg=16, kb=7.0, kg=0.105, ang=76, charge=30, reach=0.5),
    "ssig": dict(name="Wuchtschlag", s=15, a=5, r=24, box=(56, -4, 82, 42), dmg=17, kb=7.5, kg=0.115, ang=34, vx=6, charge=30, reach=1.0),
    "dsig": dict(name="Erdbeben", s=13, a=6, r=24, box=(0, 26, 150, 30), dmg=15, kb=7.0, kg=0.1, ang=40, radial=True, charge=30, reach=0.6),
    # Luft-Schwer
    "recovery": dict(name="Aufschwung", s=5, a=10, r=18, box=(12, -32, 54, 66), dmg=9, kb=6.0, kg=0.06, ang=80, vy=-17, vx=3, air=True, reach=0.3),
    "gpound": dict(name="Bodenstampfer", s=8, a=40, r=16, box=(0, 30, 62, 46), dmg=12, kb=6.0, kg=0.08, ang=50, radial=True,
                   air=True, pound=True, reach=0.2),
}

# --------------------------------------------------------------------------- #
# Physik
# --------------------------------------------------------------------------- #
PHYS = dict(
    gravity=0.75, max_fall=13.0, fast_fall=20.0, run=6.4, ground_accel=1.6, ground_friction=0.72,
    air_accel=0.75, air_max=6.4, air_drag=0.96, jump=-15.0, air_jump=-13.8,
    launch_gravity=0.55, launch_drag=0.985, launch_scale=1.3, hitstun_base=8, hitstun_per_force=1.15,
    dodge_ticks=20, dodge_speed=9.0, dodge_move_ticks=10, dodge_iframes=(2, 15), dodge_cooldown=50,
    respawn_ticks=90, spawn_invuln=120, drop_through=14, coyote=5, input_buffer=7,
    hitpause_base=3, hitpause_max=10, ko_credit_ticks=360,
)

# --------------------------------------------------------------------------- #
# Arenen: solid = feste Blöcke (x1, y1, x2, y2), soft = durchspringbare Plattformen (x1, x2, y)
# --------------------------------------------------------------------------- #
MAPS = {
    "ruine": dict(
        name="Burgruine", theme="dusk",
        solid=[(340, 600, 1260, 690)],
        soft=[(430, 650, 430), (950, 1170, 430), (690, 910, 285)],
        blast=(-320, -380, 1920, 1240),
        spawns=[(520, 380), (1080, 380), (800, 230), (700, 540), (900, 540), (440, 540), (1160, 540), (800, 540)],
        item_spawns=[(480, -80), (800, -80), (1120, -80)],
        camera=(800, 470),
    ),
    "himmel": dict(
        name="Himmelsschiff", theme="sky",
        solid=[(300, 620, 720, 700), (880, 620, 1300, 700)],
        soft=[(640, 960, 460), (700, 900, 300)],
        blast=(-320, -380, 1920, 1260),
        spawns=[(450, 560), (1150, 560), (800, 400), (560, 560), (1040, 560), (800, 240), (380, 560), (1220, 560)],
        item_spawns=[(510, -80), (800, -80), (1090, -80)],
        camera=(800, 480),
    ),
    "turm": dict(
        name="Kleiner Turm", theme="night",
        solid=[(500, 600, 1100, 720)],
        soft=[(600, 1000, 420)],
        blast=(-180, -360, 1780, 1220),
        spawns=[(620, 540), (980, 540), (800, 360), (700, 540), (900, 540), (560, 540), (1040, 540), (800, 540)],
        item_spawns=[(650, -80), (950, -80)],
        camera=(800, 470),
    ),
}

# Items wie im Original: Waffen-Spawns schweben herab und bleiben ~20 s, Gadgets ~15 s; beide blinken vor dem Verschwinden.
ITEM = dict(spawn_every=(4 * TICK_RATE, 7 * TICK_RATE), max_items=4, size=34,
            weapon_life=20 * TICK_RATE, gadget_life=15 * TICK_RATE, blink=3 * TICK_RATE, float_speed=2.6,
            throw_speed=18.0, throw_dmg=8, throw_kb=4.5, throw_kg=0.045, throw_ang=28, gadget_chance=0.32)
SPAWN_RATES = {"off": None, "low": 1.6, "normal": 1.0, "high": 0.6}

GADGETS = {
    "bomb": dict(name="Bombe", desc="Explodiert bei Berührung – auch bei dir.", fuse=3 * TICK_RATE,
                 boom=dict(r=95, dmg=16, kb=8.5, kg=0.125)),
    "mine": dict(name="Mine", desc="Klebt an der Arena und explodiert bei jedem, der sie berührt.", active=8 * TICK_RATE,
                 boom=dict(r=85, dmg=18, kb=9.0, kg=0.13)),
    "spike": dict(name="Stachelball", desc="Trifft nur Gegner und verliert danach den Schwung.",
                  hit=dict(dmg=10, kb=5.5, kg=0.06, ang=40)),
    "sticky": dict(name="Haftbombe", desc="Klebt am Ziel, springt bei Berührung über, explodiert nach 3 s.",
                   fuse=3 * TICK_RATE, boom=dict(r=80, dmg=17, kb=8.5, kg=0.125)),
}

TEAM_COLORS = {"red": "#ff5a5a", "blue": "#4f8dff"}
BOT_NAMES = ["Klotz", "Rumms", "Zack", "Bammel", "Krawall", "Puff", "Wumme", "Schepper"]
DIFFICULTY = {
    "easy": dict(think=14, react=0.18, dodge=0.05, precision=0.55, aggression=0.5),
    "normal": dict(think=8, react=0.35, dodge=0.18, precision=0.75, aggression=0.75),
    "hard": dict(think=4, react=0.6, dodge=0.35, precision=0.92, aggression=0.95),
}
