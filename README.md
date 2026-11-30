# 🥊 Klopparena

Plattform-Prügelei im Stil von Brawlhalla für dein LAN: bis zu 8 Kämpfer, Bots, Waffen, Teams.
Ein PC startet den Server, alle anderen spielen im Browser mit. Läuft komplett ohne Internet.

## Starten
    pip install -r requirements.txt
    python app.py
Unter Windows reicht ein Doppelklick auf `start.bat`.

Der Server zeigt beim Start zwei Adressen:
- `http://localhost:5000` – auf dem PC, auf dem der Server läuft
- `http://192.168.x.x:5000` – diese Adresse öffnen deine Freunde im selben Netzwerk

Fragt die Windows-Firewall beim ersten Start nach, **„Zugriff zulassen" (privates Netzwerk)** wählen,
sonst kommen die anderen PCs nicht rein.

## So wird gespielt
- Jeder Treffer erhöht deinen **Schaden in %** – je höher, desto weiter fliegst du.
- Wer über den Rand der Arena fliegt, verliert ein **Leben**. Letzter Überlebender (oder letztes Team) gewinnt.
- **Waffen-Spawns** (leuchtende Flammenschwerter) schweben herab. Jeder Kämpfer hat **zwei Waffen** – ein Spawn wird
  immer zu der Waffe, die du zuletzt *nicht* hattest. Ohne Waffe kämpfst du schwächer mit den Fäusten.
  8 Waffen: Schwert, Hammer, Speer, Axt, Katare, Handschuhe, Blaster und Bogen (die letzten beiden schießen).
- **Gadgets** (roter Schein): 💣 Bombe (explodiert bei Berührung – auch bei dir), Mine (klebt an der Arena),
  Stachelball (trifft nur Gegner), Haftbombe (klebt am Ziel, springt bei Berührung über, explodiert nach 3 s).
  Wer getroffen wird, lässt sein Gadget fallen.
- Spawn-Regeln wie im Original: Die erste Waffe kommt bei 1 gegen 1 in die Mitte, bei Teams eine pro Seite;
  nach zwei Gadgets in Folge kommt sicher eine Waffe; Waffen liegen ~20 s, Gadgets ~15 s und blinken vorher.
  Der Host kann Waffen-Spawns (keine/wenig/normal/viel) und Gadgets einstellen.
- Schwere Angriffe lassen sich **aufladen** (Taste halten).

| Taste | Aktion |
|---|---|
| `A` `D` / `←` `→` | Laufen |
| `Leertaste` | Springen (am Boden + 2× in der Luft, Lyra 3×) |
| `W` / `S` | Zielen hoch/runter · `S` = schneller fallen bzw. durch Plattform |
| `J` | Leichter Angriff (Richtung ändert den Angriff) |
| `K` | Schwerer Angriff · in der Luft: Aufschwung (1× pro Sprung), mit `S`: Bodenstampfer |
| `L` / `Shift` | Ausweichen (mit Richtung, kurz unverwundbar) |
| `H` | Aufheben (Waffe oder Gadget) / werfen – mit `W`/`S` nach oben/unten |

🎮 Controller (Xbox-Belegung): Stick/Steuerkreuz · A Springen · X leicht · B schwer · Y Waffe · LB/RB/LT/RT Ausweichen.

## Kämpfer
| | Waffen | Tempo | Gewicht | Besonderheit |
|---|---|---|---|---|
| Ronja, Wikingerin | Hammer, Axt | mittel | mittel | |
| Kiro, Schattenläufer | Speer, Katare | sehr hoch | leicht | |
| Bruno, Bärenringer | Handschuhe, Hammer | niedrig | sehr schwer | schlägt sehr hart |
| Lyra, Sternenmagierin | Bogen, Speer | mittel | leicht | +1 Luftsprung |
| Zed, Kampfroboter | Blaster, Schwert | mittel | schwer | Ausweichen lädt schneller |
| Pip, Kobold | Katare, Bogen | sehr hoch | sehr leicht | kleiner, schwerer zu treffen |

Arenen: Burgruine, Himmelsschiff (mit Lücke in der Mitte), Kleiner Turm (für 1 gegen 1).

## Technik
| Datei | Inhalt |
|---|---|
| `app.py` | Server: Lobby, Socket.IO, 60-Hz-Spielschleife, Statistik |
| `game.py` | Simulation: Physik, Treffer, Rückstoß, KOs, Waffen, Bot-KI |
| `content.py` | Alle Zahlen: Kämpfer, Angriffe, Waffen, Arenen – hier wird balanciert |
| `templates/index.html`, `static/` | Browser-Client (Canvas), Socket.IO-Client liegt lokal bei |
| `tests/` | `python -m pytest -q tests` (Simulation + echter Netzwerk-Test) |
| `stats.json` | Bestenliste, wird automatisch angelegt (nicht ins Repo) |

Der Server rechnet das ganze Spiel; die Browser schicken nur Tasten und zeichnen, was der Server 60× pro Sekunde
meldet. Dadurch kann niemand schummeln und alle sehen dasselbe. Im LAN ist die Verzögerung kaum spürbar,
über das Internet wäre sie deutlich größer.

Einstellungen per Umgebungsvariable: `PORT`, `HOST`, `KLOPP_STATS` (Pfad der Statistik-Datei).
