"""A small generative composer for calm background music.

Instead of one short loop, each call to compose() writes a new ~2.5-minute
piece from a seed: a chord progression per section, a soft pad, a gentle bass,
a flute-like melody built from motifs (stated, varied, answered), and
occasional bell arpeggios, all with an echo for space. The audio player asks
for a new seed every time a piece ends, so the music keeps changing.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

import numpy as np

RATE = 22050

MAJOR = [0, 2, 4, 5, 7, 9, 11]
DORIAN = [0, 2, 3, 5, 7, 9, 10]
LYDIAN = [0, 2, 4, 6, 7, 9, 11]
AEOLIAN = [0, 2, 3, 5, 7, 8, 10]


@dataclass
class Mood:
    root: int                 # MIDI note of the key's tonic (around middle C)
    scale: list[int]
    bpm: float
    progressions: list[list[int]]  # scale degrees (0 = I), one chord per bar
    melody_voice: str = "flute"
    melody_density: float = 0.8    # chance each section has a melody
    arp_chance: float = 0.4
    bass_octave: int = -2
    volume: float = 0.5
    arp_step: float = 1.0          # beats between arpeggio notes
    bass_every: float = 2.0        # beats between bass notes in busy sections
    drums: bool = False            # driving percussion and an 8th-note bass line (battles)
    echo: float = 1.0              # echo amount (lower = tighter, punchier)


MOODS = {
    # warm, unhurried village: F major
    "town": Mood(65, MAJOR, 70, [[0, 4, 5, 3], [0, 2, 3, 0], [5, 3, 0, 4], [3, 0, 1, 4], [0, 3, 0, 4],
                                 [3, 4, 2, 5], [0, 5, 3, 4]]),
    # floating and open: D lydian, slower, bell melody
    "title": Mood(62, LYDIAN, 60, [[0, 1, 0, 1], [0, 4, 1, 0], [5, 1, 4, 0], [0, 2, 1, 4]],
                  melody_voice="bell", melody_density=0.7, arp_chance=0.6),
    # quiet, a little mysterious but not tense: A dorian
    "dungeon": Mood(57, DORIAN, 64, [[0, 3, 0, 6], [0, 6, 5, 6], [3, 0, 3, 4], [0, 2, 3, 0], [5, 6, 0, 0]],
                    melody_density=0.55, arp_chance=0.5, bass_octave=-2, volume=0.45),
    # the Spire of Architects: bright and bustling, a city of towers: G mixolydian, bells, quicker
    "spire": Mood(67, [0, 2, 4, 5, 7, 9, 10], 92, [[0, 6, 3, 0], [0, 3, 6, 4], [3, 6, 0, 0], [0, 4, 6, 3],
                                                  [5, 6, 0, 4]],
                  melody_voice="bell", melody_density=0.85, arp_chance=0.65, arp_step=0.5, volume=0.45),
    # the Cipher Wastes: a warm, swaying desert mode (D hijaz), plucked lead
    "desert": Mood(62, [0, 1, 4, 5, 7, 8, 10], 84, [[0, 3, 0, 4], [0, 1, 0, 4], [3, 4, 0, 0], [0, 5, 4, 0],
                                                   [3, 1, 4, 0]],
                   melody_voice="bell", melody_density=0.8, arp_chance=0.55, arp_step=0.5, volume=0.45),
    # battles: driving and heroic: E minor, drums, galloping bass, bright lead
    "battle": Mood(64, AEOLIAN, 138, [[0, 5, 6, 0], [0, 3, 6, 2], [5, 6, 0, 0], [0, 6, 5, 6],
                                      [3, 4, 0, 0], [0, 2, 5, 4]],
                   melody_voice="lead", melody_density=0.95, arp_chance=0.7, arp_step=0.5,
                   bass_every=0.5, volume=0.5, drums=True, echo=0.4),
}

# Calm two-bar rhythms in beats; negative numbers are rests. Each sums to 8.
RHYTHMS = [
    [2, 1, 1, 3, -1],
    [3, 1, 4],
    [1.5, 0.5, 2, 2, -2],
    [2, 2, 3, -1],
    [1, 1, 2, 4],
    [-1, 1, 2, 2, 2],
    [4, 2, -2],
    [1.5, 0.5, 1, 1, 4],
]


# Busier two-bar rhythms for battle melodies (8ths and 16ths). Each sums to 8.
FAST_RHYTHMS = [
    [1, 0.5, 0.5, 1, 1, 0.5, 0.5, 1, 2],
    [1.5, 0.5, 1, 1, 1.5, 0.5, 2],
    [0.5, 0.5, 0.5, 0.5, 1, 1, 1, 1, 2],
    [2, 1, 1, 0.5, 0.5, 0.5, 0.5, 2],
    [1, 1, 0.5, 0.5, 1, 3, -1],
    [0.75, 0.75, 0.5, 2, 0.75, 0.75, 0.5, 2],
]


def midi_freq(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


# ---------------------------------------------------------------- voices
def _envelope(n: int, attack: float, release: float, decay: float | None = None) -> np.ndarray:
    a = max(1, min(n, int(attack * RATE)))
    env = np.ones(n)
    env[:a] = np.linspace(0, 1, a)
    if decay:
        t = np.arange(n) / RATE
        env *= np.exp(-t / decay) * 0.85 + 0.15
    r = max(1, min(n, int(release * RATE)))
    env[-r:] *= np.linspace(1, 0, r)
    return env


def voice(kind: str, freq: float, dur: float) -> np.ndarray:
    """One note. `dur` includes the release tail."""
    n = max(1, int(dur * RATE))
    t = np.arange(n) / RATE
    if kind == "pad":
        # two slightly detuned soft oscillators = gentle chorus
        w = (np.sin(2 * np.pi * freq * t) + np.sin(2 * np.pi * freq * 1.003 * t)
             + 0.25 * np.sin(2 * np.pi * freq * 2.001 * t))
        return w * _envelope(n, attack=min(0.9, dur * 0.4), release=min(1.4, dur * 0.5)) / 2.25
    if kind == "bass":
        w = np.sin(2 * np.pi * freq * t) + 0.15 * np.sin(2 * np.pi * freq * 2 * t)
        return w * _envelope(n, 0.03, min(0.6, dur * 0.5), decay=1.6)
    if kind == "flute":
        vib = 1 + 0.004 * np.sin(2 * np.pi * 4.8 * t) * np.clip(t / 0.4, 0, 1)
        phase = 2 * np.pi * freq * np.cumsum(vib) / RATE
        w = np.sin(phase) + 0.18 * np.sin(2 * phase) + 0.05 * np.sin(3 * phase)
        return w * _envelope(n, 0.07, min(0.35, dur * 0.4))
    if kind == "bell":
        w = (np.sin(2 * np.pi * freq * t) + 0.35 * np.sin(2 * np.pi * freq * 2.0 * t) * np.exp(-t / 0.4)
             + 0.15 * np.sin(2 * np.pi * freq * 3.01 * t) * np.exp(-t / 0.25))
        return w * _envelope(n, 0.005, min(0.5, dur * 0.3), decay=0.9)
    if kind == "lead":
        # soft square-ish lead (a few odd harmonics) with delayed vibrato
        vib = 1 + 0.006 * np.sin(2 * np.pi * 5.5 * t) * np.clip((t - 0.15) / 0.3, 0, 1)
        phase = 2 * np.pi * freq * np.cumsum(vib) / RATE
        w = np.sin(phase) + 0.3 * np.sin(3 * phase) + 0.12 * np.sin(5 * phase) + 0.05 * np.sin(7 * phase)
        return w * _envelope(n, 0.01, min(0.15, dur * 0.3), decay=1.2) / 1.3
    if kind == "pick":
        # plucked bass: bright attack, quick decay
        w = np.sin(2 * np.pi * freq * t) + 0.35 * np.sin(4 * np.pi * freq * t) * np.exp(-t / 0.08)
        return w * _envelope(n, 0.004, min(0.05, dur * 0.3), decay=0.25)
    raise ValueError(kind)


_noise = np.random.default_rng(7).uniform(-1, 1, RATE)


def drum(kind: str) -> np.ndarray:
    if kind == "kick":
        n = int(0.25 * RATE)
        t = np.arange(n) / RATE
        f = 50 + 110 * np.exp(-t / 0.03)
        return np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t / 0.09)
    if kind == "snare":
        n = int(0.2 * RATE)
        t = np.arange(n) / RATE
        body = np.sin(2 * np.pi * 190 * t) * np.exp(-t / 0.04)
        hiss = _noise[:n] * np.exp(-t / 0.06)
        return 0.5 * body + 0.6 * hiss
    if kind == "hat":
        n = int(0.05 * RATE)
        t = np.arange(n) / RATE
        h = _noise[1000:1000 + n] - np.convolve(_noise[1000:1000 + n], np.ones(3) / 3, mode="same")
        return h * np.exp(-t / 0.012)
    raise ValueError(kind)


# ---------------------------------------------------------------- composition
class Piece:
    def __init__(self, mood: Mood, seconds: float):
        self.mood = mood
        self.beat = 60.0 / mood.bpm
        self.buf = np.zeros(int((seconds + 6) * RATE))

    def add(self, kind: str, midi: float, start_beat: float, beats: float, vol: float, tail: float = 0.0):
        start = int(start_beat * self.beat * RATE)
        note = voice(kind, midi_freq(midi), beats * self.beat + tail) * vol
        end = min(len(self.buf), start + len(note))
        if start < end:
            self.buf[start:end] += note[: end - start]

    def hit(self, kind: str, start_beat: float, vol: float):
        start = int(start_beat * self.beat * RATE)
        d = drum(kind) * vol
        end = min(len(self.buf), start + len(d))
        if start < end:
            self.buf[start:end] += d[: end - start]


def _chord(mood: Mood, degree: int) -> list[int]:
    """Triad on a scale degree, as MIDI notes around the root."""
    s = mood.scale
    out = []
    for step in (0, 2, 4):
        i = degree + step
        out.append(mood.root + s[i % 7] + 12 * (i // 7))
    return out


def _scale_notes(mood: Mood, lo: int, hi: int, pentatonic: bool = True) -> list[int]:
    degrees = [0, 1, 2, 4, 5] if pentatonic else list(range(7))
    notes = []
    for octave in range(-2, 4):
        for d in degrees:
            m = mood.root + mood.scale[d] + 12 * octave
            if lo <= m <= hi:
                notes.append(m)
    return sorted(notes)


def _phrase(rng: random.Random, mood: Mood, chords: list[list[int]], rhythm: list[float],
            start_pitch: int, notes: list[int]) -> list[tuple[float, float, int | None]]:
    """A two-bar melody over two chords: (beat offset, length, pitch or None for a rest)."""
    out = []
    pos = 0.0
    pitch = start_pitch
    for length in rhythm:
        if length < 0:
            out.append((pos, -length, None))
            pos += -length
            continue
        chord = chords[min(1, int(pos // 4))]
        strong = pos % 2 == 0
        if strong:
            # land on a chord tone (any octave) close to where we are
            options = [n for n in notes if (n - chord[0]) % 12 in {(c - chord[0]) % 12 for c in chord}]
            pitch = min(options, key=lambda n: abs(n - pitch) + rng.random() * 3)
        else:
            i = notes.index(min(notes, key=lambda n: abs(n - pitch)))
            step = rng.choice([-2, -1, -1, 1, 1, 2, 0])
            # drift back toward the middle of the range
            if i < len(notes) * 0.25:
                step = abs(step)
            elif i > len(notes) * 0.75:
                step = -abs(step)
            pitch = notes[max(0, min(len(notes) - 1, i + step))]
        out.append((pos, length, pitch))
        pos += length
    return out


def compose(mood_name: str, seed: int, seconds: float = 150.0) -> np.ndarray:
    """Return mono float samples in [-1, 1]."""
    mood = MOODS[mood_name]
    rng = random.Random(seed)
    piece = Piece(mood, seconds)
    bars_total = int(seconds / (4 * piece.beat))
    mel_notes = _scale_notes(mood, mood.root + 5, mood.root + 21)
    # sections of 8 bars, with a 4-bar intro and outro
    plan = ["intro"]
    while (len(plan) - 1) * 8 + 8 < bars_total:
        plan.append(rng.choice(["A", "A", "B", "breath"]) if len(plan) > 1 else "A")
    plan.append("outro")
    motif = rng.choice(FAST_RHYTHMS if mood.drums else RHYTHMS)
    bar = 0
    pitch = mel_notes[len(mel_notes) // 2]
    for section in plan:
        n_bars = 4 if section in ("intro", "outro") else 8
        prog = rng.choice(mood.progressions)
        if section == "outro":
            prog = [prog[0], prog[1], 4, 0][:4]
            prog[-1] = 0
        has_melody = section in ("A", "B") and rng.random() < mood.melody_density + (0.2 if section == "A" else 0)
        has_arp = section != "intro" and rng.random() < mood.arp_chance
        pool = FAST_RHYTHMS if mood.drums else RHYTHMS
        rhythm_a = motif if section == "A" else rng.choice(pool)
        rhythm_b = rng.choice(pool)
        for b in range(n_bars):
            degree = prog[b % len(prog)]
            chord = _chord(mood, degree)
            start = (bar + b) * 4
            # pad: the chord, held for the bar, voiced low and soft
            for m in chord:
                piece.add("pad", m - 12, start, 4, 0.055, tail=1.0)
            root = chord[0] + 12 * mood.bass_octave + 12
            busy = section not in ("intro", "breath", "outro")
            if mood.drums:
                _drum_bar(piece, rng, section, start, last=b == n_bars - 1, first_bar=b)
                # galloping bass: root 8ths, octave pops, fifth on the off-beats
                if section != "intro" or b >= 2:
                    pattern = [0, 0, 12, 0, 0, 0, 7, 12] if section != "breath" else [0, None, None, None, 0, None, 7, None]
                    for k, iv in enumerate(pattern):
                        if iv is not None:
                            piece.add("pick", root + iv, start + k * 0.5, 0.5, 0.22 if k % 2 == 0 else 0.16)
                every = 99.0
            else:
                every = mood.bass_every if busy else 2.0
            # bass: root on beats 1 and 3 (just beat 1 in quiet sections)
            beat = 0.0
            while beat < 4:
                note = root if beat == 0 or rng.random() < 0.7 else chord[2] + 12 * mood.bass_octave
                if beat == 0 or busy:
                    piece.add("bass", note, start + beat, every, 0.16 if beat == 0 else 0.11)
                beat += every
            # bell arpeggio, gently rising, sometimes skipping notes
            if has_arp:
                pattern = [chord[0], chord[1], chord[2], chord[1] + 12 if rng.random() < 0.3 else chord[2] + 12]
                step = mood.arp_step if section != "breath" else mood.arp_step * 2
                vol = 0.045 if step >= 1 else 0.032
                k = 0
                beat = 0.0
                while beat < 4:
                    if rng.random() < 0.88:
                        piece.add("bell", pattern[k % 4] + 12, start + beat, step, vol, tail=0.8)
                    k += 1
                    beat += step
            # melody: two-bar phrases A, A' (varied), B, A''
            if has_melody and b % 2 == 0:
                phrase_i = b // 2
                rhythm = rhythm_b if phrase_i == 2 else rhythm_a
                chords2 = [chord, _chord(mood, prog[(b + 1) % len(prog)])]
                notes = _phrase(rng, mood, chords2, rhythm, pitch, mel_notes)
                for off, length, p in notes:
                    if p is None:
                        continue
                    pitch = p
                    vol = {"flute": 0.15, "lead": 0.13}.get(mood.melody_voice, 0.12)
                    piece.add(mood.melody_voice, p + (12 if mood.drums and section == "B" else 0),
                              start + off, length, vol, tail=0.15 if mood.drums else 0.3)
        bar += n_bars
    out = piece.buf[: int(((bar * 4) * piece.beat + 4) * RATE)]
    # gentle low-pass, then a soft echo for space
    k = np.ones(5) / 5
    out = np.convolve(out, k, mode="same")
    taps = ((0.43, 0.32), (0.86, 0.16), (1.29, 0.08))
    if mood.drums:  # tempo-synced dotted-8th echo keeps it tight
        taps = ((piece.beat * 0.75, 0.3), (piece.beat * 1.5, 0.12))
    for delay, gain in taps:
        d = int(delay * RATE)
        out[d:] += out[:-d] * gain * mood.echo
    # fade in/out so pieces join smoothly
    fade = int((0.3 if mood.drums else 2.0) * RATE)
    out[:fade] *= np.linspace(0, 1, fade)
    out[-fade:] *= np.linspace(1, 0, fade)
    peak = float(np.max(np.abs(out))) or 1.0
    return out / peak * mood.volume


def _drum_bar(piece: Piece, rng: random.Random, section: str, start: float, last: bool, first_bar: int):
    if section == "intro":
        # build-up: hats only, then kick joins, a snare roll into the first section
        for k in range(8):
            piece.hit("hat", start + k * 0.5, 0.12 if k % 2 else 0.18)
        if first_bar >= 2:
            piece.hit("kick", start, 0.7)
            piece.hit("kick", start + 2, 0.7)
        if last:
            for k in range(8):
                piece.hit("snare", start + 2 + k * 0.25, 0.15 + k * 0.05)
        return
    if section == "breath":
        piece.hit("kick", start, 0.6)
        for k in range(4):
            piece.hit("hat", start + k + 0.5, 0.1)
        return
    if section == "outro":
        piece.hit("kick", start, 0.8)
        piece.hit("snare", start + 2, 0.4)
        return
    for k in range(8):
        piece.hit("hat", start + k * 0.5, 0.2 if k % 2 == 0 else 0.11)
    piece.hit("kick", start, 0.9)
    piece.hit("kick", start + 2, 0.8)
    if rng.random() < 0.5:
        piece.hit("kick", start + 2.5, 0.6)
    if rng.random() < 0.3:
        piece.hit("kick", start + 3.5, 0.5)
    piece.hit("snare", start + 1, 0.5)
    if last:  # fill into the next section
        for k in range(6):
            piece.hit("snare", start + 2.5 + k * 0.25, 0.3 + k * 0.06)
    else:
        piece.hit("snare", start + 3, 0.5)


def victory() -> np.ndarray:
    """A short, gentle victory chime: a rising bell arpeggio over a warm chord."""
    mood = MOODS["town"]
    piece = Piece(Mood(64, MAJOR, 96, [[0]]), 6)
    for i, m in enumerate([64, 68, 71, 76]):
        piece.add("bell", m, i * 0.5, 0.5, 0.18, tail=1.2)
    for m in (52, 56, 59, 64):
        piece.add("pad", m, 2, 4, 0.09, tail=1.5)
    piece.add("flute", 76, 2, 3, 0.12, tail=0.6)
    out = piece.buf[: int(4.5 * RATE)]
    d = int(0.3 * RATE)
    out[d:] += out[:-d] * 0.25
    fade = int(0.8 * RATE)
    out[-fade:] *= np.linspace(1, 0, fade)
    peak = float(np.max(np.abs(out))) or 1.0
    return out / peak * mood.volume


def to_int16(samples: np.ndarray, channels: int = 1) -> bytes:
    pcm = (np.clip(samples, -1, 1) * 32767).astype(np.int16)
    if channels == 2:
        pcm = np.repeat(pcm, 2)
    return pcm.tobytes()
