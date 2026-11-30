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
                  air_jumps=2, favorite="hammer", desc="Ausgewogen und kräftig – mit dem Hammer gefährlich."),
    "kiro": dict(name="Kiro", title="Schattenläufer", color="#3fa2ff", speed=1.18, weight=0.92, power=1.04,
                 air_jumps=2, favorite="spear", desc="Sehr schnell und wendig, fliegt aber früh."),
    "bruno": dict(name="Bruno", title="Bärenringer", color="#a0703f", speed=0.9, weight=1.18, power=1.05,
                  air_jumps=2, favorite="fists", desc="Langsam, schwer und schlägt hart – auch ohne Waffe."),
    "lyra": dict(name="Lyra", title="Sternenmagierin", color="#b26cff", speed=1.04, weight=0.94, power=1.04,
                 air_jumps=3, favorite="spear", desc="Ein zusätzlicher Luftsprung – kehrt fast immer zurück."),
    "zed": dict(name="Zed", title="Kampfroboter", color="#8fa3b5", speed=0.95, weight=1.15, power=0.98,
                air_jumps=2, favorite="sword", desc="Schwer gepanzert, Ausweichen lädt schneller nach.",
                dodge_cd=0.7),
    "pip": dict(name="Pip", title="Kobold", color="#62d96a", speed=1.25, weight=0.86, power=1.0,
                air_jumps=2, favorite="sword", desc="Winzig, flink und nervig schwer zu treffen.", small=True),
}
FAVORITE_BONUS = 1.1          # +10 % Schaden mit der Lieblingswaffe

# --------------------------------------------------------------------------- #
# Waffen: verändern das Grund-Moveset
#   reach: zusätzliche Reichweite nach vorn, dmg/kb: Faktoren, speed: Faktor auf Anlauf/Erholung
# --------------------------------------------------------------------------- #
WEAPONS = {
    "fists": dict(name="Fäuste", reach=0, dmg=1.0, kb=1.0, speed=1.0, color="#f2d0a4"),
    "sword": dict(name="Schwert", reach=22, dmg=1.15, kb=1.05, speed=1.0, color="#d8e3f0"),
    "hammer": dict(name="Hammer", reach=16, dmg=1.35, kb=1.18, speed=1.3, color="#c48a4a"),
    "spear": dict(name="Speer", reach=40, dmg=1.05, kb=1.0, speed=1.1, color="#e8c55a"),
}
PICKUP_WEAPONS = ["sword", "hammer", "spear"]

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

ITEM = dict(spawn_every=7 * TICK_RATE, max_items=3, lifetime=15 * TICK_RATE, size=34,
            throw_speed=18.0, throw_dmg=8, throw_kb=4.5, throw_kg=0.045, throw_ang=28)

TEAM_COLORS = {"red": "#ff5a5a", "blue": "#4f8dff"}
BOT_NAMES = ["Klotz", "Rumms", "Zack", "Bammel", "Krawall", "Puff", "Wumme", "Schepper"]
DIFFICULTY = {
    "easy": dict(think=14, react=0.18, dodge=0.05, precision=0.55, aggression=0.5),
    "normal": dict(think=8, react=0.35, dodge=0.18, precision=0.75, aggression=0.75),
    "hard": dict(think=4, react=0.6, dodge=0.35, precision=0.92, aggression=0.95),
}
