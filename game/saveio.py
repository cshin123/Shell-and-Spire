"""Saving, loading, backups, sync-folder support and save codes.

The save is one JSON file. Point the save folder at a Google Drive / Dropbox /
OneDrive / Syncthing folder and that app keeps your devices in sync; the game
itself never goes online. Save codes (compressed text) move a save to or from
a device that can't see the folder, such as a phone browser.
"""
from __future__ import annotations

import base64
import json
import time
import uuid
import zlib
from pathlib import Path

from .config import APP_DIR
from .state import GameState

SAVE_NAME = "shell_and_spire_save.json"
MAX_BACKUPS = 5


class Settings:
    """Per-device settings, stored next to (not inside) the save."""

    def __init__(self, path: Path | None = None):
        self.path = path or (APP_DIR / "settings.json")
        self.data = {"device_id": str(uuid.uuid4()), "save_dir": str(APP_DIR / "saves"), "last_loaded_at": 0.0}
        if self.path.exists():
            try:
                self.data.update(json.loads(self.path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
        self.write()

    def write(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        except OSError:
            pass

    @property
    def device_id(self) -> str:
        return self.data["device_id"]

    @property
    def save_dir(self) -> Path:
        return Path(self.data["save_dir"]).expanduser()

    @save_dir.setter
    def save_dir(self, value: str):
        self.data["save_dir"] = value
        self.write()


def save_path(settings: Settings) -> Path:
    return settings.save_dir / SAVE_NAME


def save(state: GameState, settings: Settings) -> Path:
    path = save_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backups = path.parent / "backups"
        backups.mkdir(exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        (backups / f"save-{stamp}.json").write_bytes(path.read_bytes())
        for old in sorted(backups.glob("save-*.json"))[:-MAX_BACKUPS]:
            old.unlink()
    state.stamp(settings.device_id)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state.to_dict(), indent=1), encoding="utf-8")
    tmp.replace(path)  # atomic: a crash mid-write never corrupts the save
    settings.data["last_loaded_at"] = state.saved_at
    settings.write()
    return path


def peek(settings: Settings) -> dict | None:
    """Read save metadata for the title screen, or None if there is no save."""
    path = save_path(settings)
    if not path.exists():
        return None
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"error": "The save file could not be read."}
    return {
        "name": d.get("name", "?"), "level": d.get("level", 1), "saved_at": d.get("saved_at", 0),
        "device_id": d.get("device_id", ""), "map_id": d.get("map_id", ""), "playtime": d.get("playtime", 0),
        "from_other_device": d.get("device_id") not in ("", settings.device_id),
    }


def load(settings: Settings) -> GameState:
    d = json.loads(save_path(settings).read_text(encoding="utf-8"))
    state = GameState.from_dict(d)
    settings.data["last_loaded_at"] = state.saved_at
    settings.write()
    return state


def export_code(state: GameState) -> str:
    raw = json.dumps(state.to_dict(), separators=(",", ":")).encode()
    return "SSv1:" + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode()


def import_code(code: str) -> GameState:
    code = code.strip()
    if not code.startswith("SSv1:"):
        raise ValueError("Not a Shell & Spire save code.")
    raw = zlib.decompress(base64.urlsafe_b64decode(code[5:].encode()))
    return GameState.from_dict(json.loads(raw))
