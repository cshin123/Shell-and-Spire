"""Sound effects and music, generated in code (no asset files needed yet).

Effects and battle jingles are chiptune square/triangle waves. The calm tracks
are composed endlessly by music.py. If the audio device can't be opened,
everything here silently does nothing.
"""
from __future__ import annotations

import array
import math
import random
import threading

import pygame

from .music import MOODS, compose, to_int16, victory

RATE = 22050

NOTE_NAMES = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}


def note_freq(name: str) -> float:
    """'A4' -> 440.0, 'C#5' -> ..., '-' -> 0 (rest)."""
    if name in ("-", ""):
        return 0.0
    pitch, octave = name[:-1], int(name[-1])
    semis = NOTE_NAMES[pitch] + (octave - 4) * 12 - 9
    return 440.0 * 2 ** (semis / 12)


def synth(notes: list[tuple[float, float]], vol: float = 0.3, wave: str = "square", duty: float = 0.5) -> array.array:
    """notes: list of (frequency, seconds). Returns 16-bit mono samples."""
    out = array.array("h")
    amp = int(32767 * vol)
    for freq, dur in notes:
        n = int(RATE * dur)
        if freq <= 0:
            out.extend([0] * n)
            continue
        period = RATE / freq
        release = min(n, int(RATE * 0.02))
        for i in range(n):
            phase = (i % period) / period
            if wave == "square":
                v = 1.0 if phase < duty else -1.0
            elif wave == "triangle":
                v = 4 * phase - 1 if phase < 0.5 else 3 - 4 * phase
            else:  # noise-ish
                v = math.sin(2 * math.pi * phase) * (1 if (i * 7919) % 13 > 6 else -1)
            env = 1.0
            if i > n - release:
                env = (n - i) / release
            out.append(int(amp * v * env))
    return out


# All music now comes from music.py: endless calm pieces per mood, plus a victory chime.


class Audio:
    def __init__(self):
        self.ok = False
        self.enabled = True
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        self.music: dict[str, pygame.mixer.Sound] = {}
        self.current: str | None = None
        self.channels = 1
        try:
            pygame.mixer.pre_init(RATE, -16, 1, 512)
            pygame.mixer.init(RATE, -16, 1, 512)
            got = pygame.mixer.get_init()
            if got:
                self.channels = got[2]
                self.ok = True
        except Exception:
            self.ok = False
        self._lock = threading.Lock()
        self._busy: set[str] = set()
        self._ready: dict[str, list[bytes]] = {}
        if self.ok:
            pygame.mixer.set_reserved(1)  # channel 0 is only for music; effects use the rest
            self.channel = pygame.mixer.Channel(0)
            self._build()
            for name in MOODS:  # compose the first piece of each calm track ahead of time
                self._request(name)

    def _sound(self, samples: array.array) -> pygame.mixer.Sound:
        if self.channels == 2:
            st = array.array("h", [0] * (len(samples) * 2))
            st[0::2] = samples
            st[1::2] = samples
            samples = st
        return pygame.mixer.Sound(buffer=samples.tobytes())

    def _build(self):
        f = note_freq
        sfx = {
            "blip": [(f("A5"), 0.03)],
            "confirm": [(f("C6"), 0.04), (f("G6"), 0.05)],
            "deny": [(f("C4"), 0.06), (f("A3"), 0.08)],
            "hit": [(f("C3"), 0.03), (f("G2"), 0.04), (f("C2"), 0.05)],
            "hurt": [(f("G3"), 0.05), (f("D#3"), 0.05), (f("C3"), 0.1)],
            "correct": [(f("E5"), 0.06), (f("G5"), 0.06), (f("C6"), 0.12)],
            "wrong": [(f("D4"), 0.1), (f("C#4"), 0.1), (f("C4"), 0.2)],
            "levelup": [(f("C5"), 0.08), (f("E5"), 0.08), (f("G5"), 0.08), (f("C6"), 0.25)],
            "heal": [(f("G5"), 0.05), (f("B5"), 0.05), (f("D6"), 0.1)],
            "encounter": [(f("A4"), 0.05), (f("A5"), 0.05)] * 3,
            "door": [(f("C4"), 0.06), (f("E4"), 0.06), (f("G4"), 0.06), (f("C5"), 0.15)],
            "item": [(f("E6"), 0.05), (f("B5"), 0.08)],
        }
        for name, notes in sfx.items():
            wave = "triangle" if name in ("hit", "hurt") else "square"
            self.sounds[name] = self._sound(synth(notes, 0.25, wave, 0.25))

    # ----- music -----
    # Calm tracks (title, town, dungeon) are composed in a background thread, one
    # ~2.5-minute piece at a time, each from a new random seed. The next piece is
    # queued on the music channel while the current one plays, so the music never
    # loops the same way twice. Battle and victory are short fixed jingles.

    def _music(self, name: str):
        if name not in self.music and name == "victory":
            self.music[name] = pygame.mixer.Sound(buffer=to_int16(victory(), self.channels))
        return self.music.get(name)

    def _request(self, name: str):
        """Compose the next piece for `name` in the background, unless one is ready or in progress."""
        with self._lock:
            if name in self._busy or self._ready.get(name):
                return
            self._busy.add(name)
        seed = random.randrange(1 << 30)

        def work():
            try:
                data = to_int16(compose(name, seed), self.channels)
            except Exception:  # never let music crash the game
                data = None
            with self._lock:
                if data:
                    self._ready.setdefault(name, []).append(data)
                self._busy.discard(name)

        threading.Thread(target=work, daemon=True).start()

    def _take(self, name: str) -> pygame.mixer.Sound | None:
        with self._lock:
            pending = self._ready.get(name)
            data = pending.pop(0) if pending else None
        return pygame.mixer.Sound(buffer=data) if data else None

    def update(self):
        """Call every frame: starts or queues the next calm piece when needed."""
        if not self.ok or not self.enabled or self.current not in MOODS:
            return
        name = self.current
        if not self.channel.get_busy():
            snd = self._take(name)
            if snd:
                self.channel.play(snd, fade_ms=600 if name == "battle" else 2000)
            self._request(name)
        elif self.channel.get_queue() is None:
            snd = self._take(name)
            if snd:
                self.channel.queue(snd)
            self._request(name)

    def play(self, name: str):
        if self.ok and self.enabled and name in self.sounds:
            self.sounds[name].play()

    def play_music(self, name: str | None, loop: bool = True):
        if not self.ok or name == self.current:
            return
        self.stop_music()
        self.current = name
        self.loop = loop
        self._start()

    def _start(self):
        if not self.current or not self.enabled:
            return
        if self.current in MOODS:
            self._request(self.current)
            self.update()
            return
        snd = self._music(self.current)
        if snd:
            snd.set_volume(0.6)
            self.channel.play(snd, loops=-1 if getattr(self, "loop", True) else 0)

    def stop_music(self):
        if self.ok:
            self.channel.stop()
        self.current = None

    def set_enabled(self, on: bool):
        self.enabled = on
        if not self.ok:
            return
        if not on:
            self.channel.stop()
        else:
            self._start()
