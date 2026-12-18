# Shell & Spire

A retro turn-based RPG for learning Linux (and soon systems design). Every attack, locked door and boss is a real challenge. See [PRD.md](PRD.md) for the full design.

## Run it

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## Controls

| Key | Action |
|---|---|
| Arrows / WASD | Move, menu up/down |
| Z / Enter / Space | Talk, check, confirm |
| X / Esc | Back; open the menu while exploring |
| F1 | In a challenge: hint (uses a Man-Page Scroll, or 3 Focus) |
| F2 | In a multiple-choice challenge: Lens of Elimination |
| ↑ (in the shell) | Command history |
| Ctrl+M | Sound on/off |

## What's in the build (M1: Linux MVP)

- Rootholm (town) and the Hollow Directory (3 floors), with 12 Linux concepts (Tiers 1–2), 30 challenges and 7 scenario challenges
- Challenge types: multiple choice, fill-in, order, and a **simulated shell** that checks the result of what you type, not the exact text
- Turn-based battles (Attack / Skill / Item / Run). A wrong answer costs HP, then you get an explanation and a retry
- Spaced repetition per concept. Enemies favor concepts that are due, and the Bounty Board turns due reviews into hunts
- Maren joins your party. Assign her to obstacles (rune door, rubble), or use her Root Incantation in battle
- The Vault Gate opens at 80% of concepts Familiar. Then comes the 3-seal Gatekeeper boss
- Thessaly the mentor teaches each lesson the first time you meet it. The Codex stores every lesson, and the Atlas of Mastery is your skill dashboard
- Saves: saved at inns, save crystals, on map change and from the menu. Keeps 5 backups. You can set the save folder to a synced cloud folder, and save codes move progress to devices that can't see that folder

## Develop

```powershell
.\.venv\Scripts\python.exe tools\validate_content.py   # check all content
.\.venv\Scripts\python.exe -m pytest -q                # unit tests + full headless play-through
.\.venv\Scripts\python.exe -m tests.driver shots       # play-through that saves screenshots to .\shots
```

Content lives in `content/` as YAML. See [content/README.md](content/README.md) to add lessons, challenges, enemies and maps.

Saves and settings are stored in `%USERPROFILE%\.shell_and_spire` by default. To use another folder, set the `SHELL_SPIRE_HOME` environment variable.

## Credits

Map tiles, chests and signs in the towns, the Hollow, the Keep of Daemons, the Restless Barrows, the Signal Towers, the Deep Strata and the Kernel's Heart: Tiny Town and Tiny Dungeon by Kenney (www.kenney.nl), CC0. Licences in `content/art/kenney/`.
