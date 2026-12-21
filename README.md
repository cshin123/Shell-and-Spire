# Shell & Spire

A retro turn-based RPG for learning **Linux, systems design, algorithms and DevOps**. Every attack, locked door and boss is a real challenge: you type commands into a simulated shell, design systems under simulated traffic, write code, and build pipelines. See [PRD.md](PRD.md) for the full design. A printable [study guide](Shell_and_Spire_Study_Guide.pdf) is built from the same content.

## Run it

Needs Python 3.11+.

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
| X / Esc / Tab | Back; open the menu while exploring |
| F1 | In a challenge: hint (uses a Man-Page Scroll, or 3 Focus) |
| F2 | In a multiple-choice challenge: Lens of Elimination |
| Tab | On a dashboard question: switch between the charts and the changes/logs pane |
| ↑ (in the shell) | Command history |
| F4 / F5 (multi-step shell puzzle) | Give up and see the answer / reset the puzzle |
| F5 or Ctrl+Enter (code editor) | Run your code |
| F3 / F4 (code editor) | Show the problem / give up |
| Ctrl+Z, Ctrl+V (code editor) | Undo, paste |
| Ctrl+M | Sound on/off |

## The world

Four regions, each with its own towns, dungeons, companion, gates and bosses. You can switch subjects whenever you want.

| Region | Subject | Companion | Tiers | Bosses |
|---|---|---|---|---|
| **The Rootlands** (Rootholm, the Hollow Directory and on down to the Kernel's Heart) | Linux: navigation, permissions, text and pipes, processes, scripting, services, networking, storage, internals | Maren, Warden of Roots | 9 | The Gatekeeper, The Hydra of Forks, The Unwaking Daemon, The Oom Reaper |
| **The Spire of Architects** (Spire Lowtown up to the Bulwark) | Systems design: foundations, scaling, data, caching, messaging, consensus, reliability | Ilias, Exiled Architect | 7 | The Thronging Tide, The Abridger (URL-shortener capstone), The Cascade |
| **The Cipher Wastes** (Duneward, the Sunken Bazaar, the Twin Colonnades, the Caravan Road, the Hourglass Ruins) | Algorithms: reading code and its cost, arrays, strings and hashing, two pointers and sliding windows, stacks, queues and linked lists, binary search and sorting | Sefa, the Cipher-Reader | 5 of 9 | The Mirage Engine, The Oracle's Ledger |
| **The Forge Isles** (Port Tallow out to the Bastion Reef) | DevOps: git, builds, containers, CI, delivery, infrastructure as code, orchestration, observability, security and cost | Bryn Ashlock, the Forgewright | 9 | The Broken Conveyor, The Burning Fleet |

In all: 34 maps, 195 concepts with lessons, about 750 hand-written challenges plus generators that make fresh ones, 111 scenario challenges, and 11 multi-phase bosses.

## How it plays

- **Challenge types:** multiple choice (some with live dashboards), choose-all, fill-in, ordering, Parsons, trace-the-code, fix-the-line, a code editor, and simulators. Shell and simulator challenges check the *result* of what you do, not the exact text.
- **Simulators:**
  - A bash-like shell with pipes, redirection, scripts, text tools and a small awk, plus simulated processes, systemd and journald, packages, cron, networking (`ip`, `ss`, `curl`, `ssh`, `dig`, `ufw`), storage (`mount`, `fstab`, links, inodes), and `/proc`, `strace` and `lsof`
  - A systems-design board with a traffic simulation (load balancers, caches, replicas, shards, hot keys, queues)
  - git, Docker, CI pipeline, `kubectl` and Terraform simulators, and config checkers for Dockerfiles, workflows, Kubernetes manifests, Terraform and IAM policies
  - Python code runs against hidden tests in the Cipher Wastes. Linked-list problems hand your code real `Node` chains. Bash scripts run in the simulated shell.
- **Battles:** turn-based (Attack / Skill / Item / Run) with a party of up to five. A wrong answer costs HP, then you get an explanation and a retry. Each companion's skill draws challenges from their subject, and each one clears field obstacles in their region.
- **Spaced repetition** per concept. Enemies favor concepts that are due, and the Bounty Board turns due reviews into hunts.
- **Gates** open once you know enough of a tier (80% Familiar). Bosses are multi-phase incidents and interviews, and you play every phase.
- **Thessaly the mentor** teaches each lesson the first time you meet it. The Codex stores every lesson, and the Atlas of Mastery is your skill dashboard.
- **Real Forge Trials (optional):** Forgemaster Hale in Port Tallow copies a small sample app to `Documents\Shell and Spire Trials\tallow-scales` and checks your real work: a Docker image pushed to a local registry, a GitHub Actions workflow, and a deploy and rollback on a local Kubernetes cluster (kind or minikube). See [TRIALS.md](content/trials/forge/tallow-scales/TRIALS.md).
- **Saves** at inns, save crystals, on map change and from the menu. Keeps 5 backups. You can set the save folder to a synced cloud folder, and save codes move progress to devices that can't see that folder.

## Settings

| Environment variable | Effect |
|---|---|
| `SHELL_SPIRE_HOME` | Folder for saves and settings (default `%USERPROFILE%\.shell_and_spire`) |
| `SHELL_SPIRE_TRIALS` | Where the Real Forge Trials copy the sample app |
| `GITHUB_TOKEN` or `GH_TOKEN` | Lets the Conveyor Trial read a private repo's runs (only sent to api.github.com) |

## Develop

```powershell
.\.venv\Scripts\python.exe tools\validate_content.py   # check all content
.\.venv\Scripts\python.exe -m pytest -q                # unit tests + full headless play-through
.\.venv\Scripts\python.exe -m tests.driver shots       # play-through that saves screenshots to .\shots
```

CI runs the validator and the tests on every push and pull request ([.github/workflows/ci.yml](.github/workflows/ci.yml)).

Content lives in `content/` as YAML. See [content/README.md](content/README.md) to add lessons, challenges, enemies and maps. The code is in `game/`: `engine/` (window, UI, art, audio, editor), `scenes/` (explore, battle, challenge, menus, design board, pipeline, trials) and `learning/` (content loading, judging, spaced repetition, generators and the simulators).

### Extra tools

| Command | Makes |
|---|---|
| `python -m tools.study_guide study_guide.html` | A printable study guide and week-by-week plan (print to PDF from a browser) |
| `python -m tools.concept_art concept_art` | Character concept-art sheets |
| `python -m tools.trailer trailer.mp4` | A trailer recorded from the real game (needs `pip install imageio-ffmpeg`) |
| `python -m tools.walkthrough walkthrough.mp4` | A code walkthrough video (needs `imageio-ffmpeg`) |
| `python -m tools.trailer_music music_demos` | Synthesized trailer music demos |

## Credits

Map tiles, chests and signs in the towns, the Hollow, the Keep of Daemons, the Restless Barrows, the Signal Towers, the Deep Strata and the Kernel's Heart: Tiny Town and Tiny Dungeon by Kenney (www.kenney.nl), CC0. Licences in `content/art/kenney/`.
