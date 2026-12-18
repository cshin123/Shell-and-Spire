"""Trailer music demos, synthesized from scratch (no samples).

    python -m tools.trailer_music <out_dir>

Each demo is 45 s, shaped to the trailer: a quiet open over the title, a build
through exploring, a full drop when the battle starts (~27 s), a peak for the
boss, and a final hit on the end card (~40 s), then a ringing tail.
"""
from __future__ import annotations

import os
import sys
import wave

import numpy as np

RATE = 44100
LENGTH = 45.0
_rng = np.random.default_rng(1234)

NOTE_NAMES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def hz(note: str) -> float:
    """'C#4', 'Bb3', 'E5' -> frequency."""
    name, rest = note[0], note[1:]
    semis = NOTE_NAMES[name]
    while rest and rest[0] in "#b":
        semis += 1 if rest[0] == "#" else -1
        rest = rest[1:]
    midi = 12 * (int(rest) + 1) + semis
    return 440.0 * 2 ** ((midi - 69) / 12)


def shift(note: str, octaves: int) -> str:
    i = len(note) - 1
    while note[i - 1].isdigit() or note[i - 1] == "-":
        i -= 1
    return note[:i] + str(int(note[i:]) + octaves)


# ------------------------------------------------------------------ building blocks
def adsr(n: int, a=0.01, d=0.1, s=0.7, r=0.1) -> np.ndarray:
    env = np.full(n, s, dtype=float)
    ai, di, ri = int(a * RATE), int(d * RATE), int(r * RATE)
    ai = min(ai, n)
    env[:ai] = np.linspace(0, 1, ai, endpoint=False) if ai else env[:ai]
    di = min(di, n - ai)
    if di > 0:
        env[ai:ai + di] = np.linspace(1, s, di)
    ri = min(ri, n)
    if ri > 0:
        env[n - ri:] *= np.linspace(1, 0, ri)
    return env


def phase(freq: float, n: int, vib_depth=0.0, vib_rate=5.5, vib_delay=0.2) -> np.ndarray:
    t = np.arange(n) / RATE
    f = freq * (1 + vib_depth * np.sin(2 * np.pi * vib_rate * t) * np.clip((t - vib_delay) / 0.3, 0, 1))
    return 2 * np.pi * np.cumsum(f) / RATE


def saw(freq, dur, harmonics=40, decay_k=0.0, vib=0.0, detune=(0.0,), bright_attack=0.0):
    """Band-limited saw. decay_k > 0 makes high harmonics die faster (pluck);
    bright_attack > 0 makes them swell in (brass)."""
    n = int(dur * RATE)
    t = np.arange(n) / RATE
    out = np.zeros(n)
    for dt in detune:
        f = freq * (1 + dt)
        ph = phase(f, n, vib_depth=vib)
        top = int(min(harmonics, (RATE / 2) / f - 1))
        for k in range(1, max(1, top) + 1):
            a = 1.0 / k
            if decay_k:
                a = a * np.exp(-t * (1 + k * decay_k))
            if bright_attack:
                a = a * (1 - np.exp(-t / (bright_attack * (0.3 + 0.12 * k))))
            out += a * np.sin(k * ph)
    return out / (len(detune) * 1.6)


def pulse(freq, dur, duty=0.5, vib=0.0):
    n = int(dur * RATE)
    ph = phase(freq, n, vib_depth=vib, vib_delay=0.12) / (2 * np.pi)
    x = np.where((ph % 1.0) < duty, 1.0, -1.0)
    return np.convolve(x, np.ones(3) / 3, mode="same") * 0.5


def tri(freq, dur):
    n = int(dur * RATE)
    ph = phase(freq, n) / (2 * np.pi)
    return (2 * np.abs(2 * (ph % 1.0) - 1) - 1) * 0.8


def bell(freq, dur):
    n = int(dur * RATE)
    t = np.arange(n) / RATE
    x = (np.sin(2 * np.pi * freq * t) * np.exp(-t / 1.6)
         + 0.5 * np.sin(2 * np.pi * freq * 2.76 * t) * np.exp(-t / 0.5)
         + 0.25 * np.sin(2 * np.pi * freq * 5.4 * t) * np.exp(-t / 0.18)
         + 0.3 * np.sin(2 * np.pi * freq * 2 * t) * np.exp(-t / 0.9))
    return x * adsr(n, 0.002, 0.01, 1, 0.05) * 0.5


def noise(n):
    return _rng.uniform(-1, 1, n)


def lowpass(x, k):
    k = max(1, int(k))
    return np.convolve(x, np.ones(k) / k, mode="same")


def highpass(x, k):
    return x - lowpass(x, k)


# ------------------------------------------------------------------ drums & fx
def kick(punch=1.0):
    n = int(0.45 * RATE)
    t = np.arange(n) / RATE
    f = 45 + 120 * np.exp(-t / 0.035) * punch
    body = np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t / 0.16)
    click = noise(n) * np.exp(-t / 0.003) * 0.4
    return np.tanh((body + click) * 1.6)


def snare():
    n = int(0.3 * RATE)
    t = np.arange(n) / RATE
    hiss = highpass(noise(n), 6) * np.exp(-t / 0.09)
    tone = np.sin(2 * np.pi * 190 * t) * np.exp(-t / 0.05)
    return 0.8 * hiss + 0.6 * tone


def clap():
    n = int(0.35 * RATE)
    t = np.arange(n) / RATE
    env = np.zeros(n)
    for i, d in enumerate((0, 0.011, 0.022)):
        j = int(d * RATE)
        env[j:] += np.exp(-(t[: n - j]) / (0.006 if i < 2 else 0.11))
    return lowpass(highpass(noise(n), 8), 2) * env * 0.8


def hat(open_=False):
    n = int((0.3 if open_ else 0.06) * RATE)
    t = np.arange(n) / RATE
    return highpass(noise(n), 3) * np.exp(-t / (0.09 if open_ else 0.014)) * 0.5


def taiko(size=1.0):
    n = int(1.4 * RATE)
    t = np.arange(n) / RATE
    f = 48 + 40 * np.exp(-t / 0.05)
    body = np.sin(2 * np.pi * np.cumsum(f * size ** -0.3) / RATE) * np.exp(-t / (0.45 * size))
    skin = lowpass(noise(n), 25) * np.exp(-t / 0.06) * 2.5
    return np.tanh((body + skin) * 1.4)


def crash(length=2.4):
    n = int(length * RATE)
    t = np.arange(n) / RATE
    x = highpass(noise(n), 3) * np.exp(-t / (length * 0.35))
    for f in (3150, 4870, 6320, 8150):
        x += 0.08 * np.sin(2 * np.pi * f * t + _rng.random() * 6) * np.exp(-t / (length * 0.25))
    return x * 0.45


def boom():
    n = int(3.5 * RATE)
    t = np.arange(n) / RATE
    f = 30 + 50 * np.exp(-t / 0.12)
    sub = np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t / 1.1)
    thud = lowpass(noise(n), 40) * np.exp(-t / 0.25) * 3
    return np.tanh((sub + thud) * 1.5)


def riser(length):
    n = int(length * RATE)
    t = np.arange(n) / RATE
    u = t / length
    nz = noise(n)
    x = (1 - u) * lowpass(nz, 6) + u * highpass(nz, 4)
    sweep = np.sin(2 * np.pi * np.cumsum(300 + 2400 * u ** 2) / RATE) * 0.12
    return (x * 0.5 + sweep) * u ** 2.2


def reverse_crash(length=1.6):
    return crash(length)[::-1].copy()


# ------------------------------------------------------------------ mixing
class Mix:
    def __init__(self, seconds=LENGTH + 4):
        n = int(seconds * RATE)
        self.L, self.R = np.zeros(n), np.zeros(n)
        self.vL, self.vR = np.zeros(n), np.zeros(n)
        self.duck_bus = [np.zeros(n), np.zeros(n)]
        self.kicks: list[float] = []

    def put(self, x, t, vol=1.0, pan=0.0, verb=0.15, duck=False):
        i = int(t * RATE)
        if i >= len(self.L) or i < 0:
            return
        x = x[: len(self.L) - i] * vol
        gl, gr = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
        tgtL, tgtR = (self.duck_bus if duck else (self.L, self.R))
        tgtL[i:i + len(x)] += x * gl
        tgtR[i:i + len(x)] += x * gr
        if verb:
            self.vL[i:i + len(x)] += x * gl * verb
            self.vR[i:i + len(x)] += x * gr * verb

    def kick(self, t, vol=1.0):
        self.kicks.append(t)
        self.put(kick(), t, vol, 0, verb=0.03)

    def finish(self, verb_len=2.6, length=LENGTH, end_fade=1.2):
        n = len(self.L)
        # sidechain: duck the pad bus under every kick
        if self.kicks:
            g = np.ones(n)
            dur = int(0.32 * RATE)
            curve = 1 - 0.7 * np.exp(-np.arange(dur) / (0.09 * RATE))
            for t in self.kicks:
                i = int(t * RATE)
                seg = g[i:i + dur]
                np.minimum(seg, curve[: len(seg)], out=seg)
        else:
            g = 1
        self.L += self.duck_bus[0] * g
        self.R += self.duck_bus[1] * g
        # reverb: convolve the sends with decaying, decorrelated noise
        m = int(verb_len * RATE)
        tt = np.arange(m) / RATE
        size = 1
        while size < n + m:
            size *= 2
        for send, out, seed in ((self.vL, self.L, 1), (self.vR, self.R, 2)):
            ir = np.random.default_rng(seed).standard_normal(m) * np.exp(-tt / (verb_len * 0.28))
            ir = lowpass(ir, 3)
            ir[: int(0.012 * RATE)] = 0  # pre-delay
            ir /= np.sqrt(np.sum(ir ** 2))
            wet = np.fft.irfft(np.fft.rfft(send, size) * np.fft.rfft(ir, size), size)[:n]
            out += wet * 0.9
        out = np.stack([self.L, self.R], axis=1)[: int(length * RATE)]
        f = int(end_fade * RATE)
        out[-f:] *= np.linspace(1, 0, f)[:, None]
        out = np.tanh(out / (np.max(np.abs(out)) + 1e-9) * 1.4)  # glue + soft clip
        return out / np.max(np.abs(out)) * 0.89


def write_wav(path, stereo):
    pcm = (np.clip(stereo, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())


def play_melody(mix, voice_fn, melody, start, beat, vol, pan=0.0, verb=0.25, octave=0, gap=0.92):
    t = start
    for note, beats in melody:
        if note != "r":
            nn = shift(note, octave) if octave else note
            x = voice_fn(hz(nn), beats * beat * gap + 0.15)
            mix.put(x, t, vol, pan, verb)
        t += beats * beat


# ------------------------------------------------------------------ demo 1: cinematic epic
def epic():
    bpm = 90
    B = 60 / bpm
    bar = 4 * B
    mx = Mix()

    def at(b, beat=0.0):
        return b * bar + beat * B

    chords = {"Dm": ["D3", "F3", "A3", "D4"], "Bb": ["Bb2", "F3", "Bb3", "D4"],
              "F": ["F2", "C3", "F3", "A3"], "C": ["C3", "G3", "C4", "E4"]}
    roots = {"Dm": "D", "Bb": "Bb", "F": "F", "C": "C"}

    def pad(name, b, beats=4, vol=0.10, harm=14):
        for i, nt in enumerate(chords[name]):
            x = saw(hz(nt), beats * B + 0.8, harmonics=harm, detune=(-0.004, 0.0, 0.005))
            x *= adsr(len(x), 0.5, 0.3, 0.9, 0.8)
            mx.put(x, at(b), vol, pan=(-0.5 + i / 3), verb=0.5)

    def ostinato(name, b, sixteenths=False, vol=0.09):
        r = roots[name]
        pat = [r + "3", r + "3", r + "4", r + "3"] if not sixteenths else [r + "3", r + "4", r + "3", r + "4"]
        step = 0.25 if sixteenths else 0.5
        for k in range(int(4 / step)):
            nt = pat[k % len(pat)]
            x = saw(hz(nt), step * B * 0.8, harmonics=24, decay_k=0.25)
            x *= adsr(len(x), 0.004, 0.05, 0.5, 0.03)
            mx.put(x, at(b, k * step), vol * (1.0 if k % 2 == 0 else 0.75), pan=0.25 if k % 2 else -0.25, verb=0.2)

    def brass(nt, t, dur, vol=0.22):
        x = saw(hz(nt), dur, harmonics=30, vib=0.004, detune=(-0.003, 0.003), bright_attack=0.12)
        x *= adsr(len(x), 0.06, 0.2, 0.85, 0.25)
        mx.put(x, t, vol, 0.0, verb=0.4)

    def bass(name, b, vol=0.2):
        r = roots[name]
        for k in range(8):
            for octv, v in ((1, 1.0), (2, 0.6)):
                x = saw(hz(f"{r}{octv}"), 0.5 * B * 0.85, harmonics=10)
                x *= adsr(len(x), 0.005, 0.08, 0.6, 0.04)
                mx.put(x, at(b, k * 0.5), vol * v, 0, verb=0.05)

    # --- intro: drone + bell motif (bars 0-1)
    for nt in ("D2", "A2"):
        x = saw(hz(nt), 2 * bar + 1, harmonics=8, detune=(-0.003, 0.003))
        x *= adsr(len(x), 2.5, 0.1, 1.0, 1.5)
        mx.put(x, 0, 0.06, 0, verb=0.4)
    for i, nt in enumerate(["D5", "A4", "F5", "E5", "D5", "r", "C5", "r"]):
        if nt != "r":
            mx.put(bell(hz(nt), 2.5), at(0, i), 0.22, pan=0.3 if i % 2 else -0.3, verb=0.7)
    mx.put(taiko(1.2), at(0), 0.28, verb=0.5)
    mx.put(taiko(1.2), at(1), 0.24, verb=0.5)
    mx.put(reverse_crash(1.3), at(2) - 1.3, 0.35, verb=0.2)

    # --- verse: strings ostinato + taiko groove (bars 2-6)
    prog = ["Dm", "Bb", "F", "C", "Dm"]
    for i, ch in enumerate(prog):
        b = 2 + i
        pad(ch, b, vol=0.07)
        ostinato(ch, b)
        for beat, v in ((0, 0.6), (2.5, 0.35), (3, 0.45)):
            mx.put(taiko(), at(b, beat), v, pan=-0.2, verb=0.35)
        mx.put(bell(hz(shift(chords[ch][2], 2)), 2.5), at(b), 0.16, 0.4, verb=0.7)

    # --- build (bars 7-9)
    for i, ch in enumerate(["Bb", "F", "C"]):
        b = 7 + i
        pad(ch, b, vol=0.09, harm=20)
        ostinato(ch, b, sixteenths=True, vol=0.1)
        brass(shift(chords[ch][0], 0), at(b), 0.9, vol=0.12)
        step = 1.0 if i == 0 else 0.5
        for k in range(int(4 / step)):
            mx.put(taiko(), at(b, k * step), 0.35 + 0.1 * i, verb=0.3)
    for k in range(16):
        mx.put(snare(), at(9, k * 0.25), 0.08 + 0.03 * k, pan=0.1, verb=0.2)
    mx.put(riser(2 * bar), at(8), 0.35, verb=0.3)
    mx.put(reverse_crash(1.6), at(10) - 1.6, 0.4)

    # --- drop: the battle (bars 10-13)
    lead = [[("D5", 2), ("E5", 1), ("F5", 1)],
            [("F5", 1.5), ("E5", 0.5), ("D5", 1), ("C5", 1)],
            [("C5", 2), ("A4", 1), ("C5", 1)],
            [("E5", 3), ("G5", 1)]]
    for i, ch in enumerate(["Dm", "Bb", "F", "C"]):
        b = 10 + i
        pad(ch, b, vol=0.11, harm=26)
        ostinato(ch, b, sixteenths=True, vol=0.1)
        bass(ch, b, vol=0.16)
        t = at(b)
        for nt, beats in lead[i]:
            brass(nt, t, beats * B * 0.95 + 0.1, vol=0.2)
            brass(shift(nt, -1), t, beats * B * 0.95 + 0.1, vol=0.1)
            t += beats * B
        mx.put(crash(2.0), at(b), 0.25 if i else 0.4, pan=0.3)
        for beat in (0, 1.5, 2):
            mx.kick(at(b, beat), 0.7)
        for beat in (1, 3):
            mx.put(snare(), at(b, beat), 0.32, pan=0.05, verb=0.25)
        for beat in (0, 2.5):
            mx.put(taiko(), at(b, beat), 0.45, verb=0.35)
        for k in range(8):
            mx.put(hat(), at(b, k * 0.5), 0.12 if k % 2 else 0.18, pan=0.4)
    mx.put(boom(), at(10), 0.6)

    # --- climax: the boss (bar 14)
    pad("Bb", 14, beats=2, vol=0.12, harm=30)
    pad("C", 14.5, beats=2, vol=0.13, harm=30)
    brass("F5", at(14), 2 * B, 0.22)
    brass("G5", at(14, 2), 2 * B, 0.24)
    brass("Bb4", at(14), 2 * B, 0.12)
    brass("C5", at(14, 2), 2 * B, 0.12)
    for k in range(16):
        mx.put(taiko(0.8), at(14, k * 0.25), 0.2 + 0.025 * k, pan=(-0.3 if k % 2 else 0.3), verb=0.3)
        mx.put(snare(), at(14, k * 0.25), 0.1 + 0.02 * k, verb=0.2)
    mx.put(riser(bar), at(14), 0.3)

    # --- final hit: the end card (bar 15) and tail
    hit = at(15)
    mx.put(boom(), hit, 0.85)
    mx.put(crash(4.0), hit, 0.5, verb=0.6)
    for nt in ("D2", "D3", "A3", "D4", "F4", "A4", "D5"):
        x = saw(hz(nt), 4.5, harmonics=26, detune=(-0.004, 0.004), bright_attack=0.05)
        x *= adsr(len(x), 0.01, 1.2, 0.35, 2.5)
        mx.put(x, hit, 0.12, pan=0.0, verb=0.6)
    for i, nt in enumerate(["D5", "A4", "F5", "D6"]):
        mx.put(bell(hz(nt), 3.0), hit + 1.2 + i * B, 0.22, pan=0.3 if i % 2 else -0.3, verb=0.8)
    return mx.finish(verb_len=3.0)


# ------------------------------------------------------------------ demo 2: chiptune anthem
def chiptune(tour: int = 0):
    """The chiptune anthem. `tour` adds that many bars (a multiple of 8 sounds best) of the A theme,
    driven harder, between the B section and the build; everything after moves later by `tour` bars."""
    bpm = 150
    B = 60 / bpm
    bar = 4 * B
    total = (28 + tour) * bar + 2.6  # the last bar, the final chord's tail, and the fade
    mx = Mix(seconds=total + 4)

    def at(b, beat=0.0):
        return b * bar + beat * B

    tones = {"E": ["E4", "G#4", "B4"], "B": ["B3", "D#4", "F#4"], "C#m": ["C#4", "E4", "G#4"], "A": ["A3", "C#4", "E4"]}

    def lead(nt, t, dur, vol=0.16, duty=0.5):
        x = pulse(hz(nt), dur, duty, vib=0.006) * adsr(int(dur * RATE), 0.005, 0.08, 0.75, 0.05)
        mx.put(x, t, vol, pan=0.0, verb=0.12)

    def arps(ch, b, vol=0.05, octave=1):
        ns = tones[ch] + [shift(tones[ch][0], 1)]
        for k in range(16):
            nt = shift(ns[k % 4], octave)
            x = pulse(hz(nt), 0.25 * B * 0.9, 0.25) * adsr(int(0.25 * B * 0.9 * RATE), 0.002, 0.04, 0.5, 0.02)
            mx.put(x, at(b, k * 0.25), vol, pan=0.35 if k % 2 else -0.35, verb=0.1)

    def bassline(ch, b, vol=0.22):
        r = tones[ch][0]
        for k in range(8):
            nt = shift(r, -1) if k % 2 == 0 else r
            x = tri(hz(nt), 0.5 * B * 0.9) * adsr(int(0.5 * B * 0.9 * RATE), 0.003, 0.05, 0.8, 0.02)
            mx.put(x, at(b, k * 0.5), vol, verb=0.02)

    def chip_noise(dur, decay):
        n = int(dur * RATE)
        t = np.arange(n) / RATE
        steps = np.repeat(_rng.uniform(-1, 1, n // 4 + 1), 4)[:n]  # crunchy, 11 kHz noise
        return steps * np.exp(-t / decay)

    def chip_kick():
        n = int(0.18 * RATE)
        t = np.arange(n) / RATE
        f = 50 + 180 * np.exp(-t / 0.02)
        ph = np.cumsum(f) / RATE
        return (2 * np.abs(2 * (ph % 1) - 1) - 1) * np.exp(-t / 0.08)

    def beat(b, full=True):
        for k in (0, 2, 2.5) if full else (0, 2):
            mx.put(chip_kick(), at(b, k), 0.5, verb=0.02)
            mx.kicks.append(at(b, k))
        for k in (1, 3):
            mx.put(chip_noise(0.2, 0.06), at(b, k), 0.22, verb=0.08)
        for k in range(8):
            mx.put(chip_noise(0.05, 0.012), at(b, k * 0.5 + 0.5 * 0), 0.06 if k % 2 else 0.09, pan=0.3)

    melody_a = [
        [("E5", 1.5), ("B4", 0.5), ("E5", 1), ("F#5", 1)],
        [("G#5", 1.5), ("F#5", 0.5), ("D#5", 2)],
        [("E5", 1), ("C#5", 1), ("E5", 1), ("G#5", 1)],
        [("F#5", 3), ("r", 1)],
        [("E5", 1.5), ("B4", 0.5), ("E5", 1), ("F#5", 1)],
        [("G#5", 1), ("A5", 1), ("B5", 2)],
        [("A5", 1), ("G#5", 1), ("F#5", 1), ("E5", 1)],
        [("F#5", 3), ("r", 1)],
    ]
    chords_a = ["E", "B", "C#m", "A", "E", "B", "A", "B"]
    melody_b = [
        [("C#6", 1), ("B5", 1), ("G#5", 2)],
        [("A5", 1), ("G#5", 1), ("E5", 2)],
        [("G#5", 1), ("F#5", 1), ("E5", 1), ("B4", 1)],
        [("D#5", 2), ("F#5", 2)],
        [("E5", 1), ("G#5", 1), ("C#6", 2)],
        [("B5", 1), ("A5", 1), ("F#5", 2)],
    ]
    chords_b = ["C#m", "A", "E", "B", "C#m", "A"]

    # intro (bars 0-1): rising arps over B, noise sweep, a fill
    arps("B", 0, vol=0.04, octave=0)
    arps("B", 1, vol=0.05, octave=1)
    for k in range(8):
        mx.put(chip_noise(0.08, 0.03), at(1, 2 + k * 0.25), 0.06 + 0.02 * k, verb=0.05)
    mx.put(riser(bar * 2) * 0.6, 0, 0.25, verb=0.05)
    # A (bars 2-9)
    for i, ch in enumerate(chords_a):
        b = 2 + i
        arps(ch, b, vol=0.035)
        bassline(ch, b)
        beat(b, full=i % 2 == 1)
        play_melody(mx, lambda f, d: pulse(f, d, 0.5, vib=0.006) * adsr(int(d * RATE), 0.005, 0.08, 0.75, 0.05),
                    melody_a[i], at(b), B, 0.16, verb=0.12)
    # B (bars 10-15)
    for i, ch in enumerate(chords_b):
        b = 10 + i
        arps(ch, b, vol=0.045, octave=1)
        bassline(ch, b)
        beat(b)
        play_melody(mx, lambda f, d: pulse(f, d, 0.25, vib=0.006) * adsr(int(d * RATE), 0.005, 0.08, 0.75, 0.05),
                    melody_b[i], at(b), B, 0.15, verb=0.15)
    # tour (bars 16 .. 16+tour-1): the A theme again, brighter and fully driven
    for i in range(tour):
        ch = chords_a[i % 8]
        b = 16 + i
        arps(ch, b, vol=0.045, octave=1)
        bassline(ch, b)
        beat(b)
        play_melody(mx, lambda f, d: pulse(f, d, 0.25, vib=0.006) * adsr(int(d * RATE), 0.005, 0.08, 0.75, 0.05),
                    melody_a[i % 8], at(b), B, 0.15, verb=0.12)
    o = tour  # everything below starts `tour` bars later
    # build (bars 16-17): a two-octave run up and a snare roll
    run = ["B4", "C#5", "D#5", "E5", "F#5", "G#5", "A#5", "B5"] * 1 + ["C#6", "D#6", "E6", "F#6", "G#6", "A#6", "B6", "B6"]
    for k, nt in enumerate(run * 2 if False else run + run[8:]):
        if k >= 32:
            break
        lead(nt if k < 16 else nt, at(16 + o, k * 0.25), 0.25 * B * 0.85, vol=0.1 + 0.002 * k, duty=0.125)
    bassline("B", 16 + o)
    bassline("B", 17 + o)
    for k in range(16):
        mx.put(chip_noise(0.08, 0.03), at(17 + o, k * 0.25), 0.08 + 0.015 * k, verb=0.05)
    mx.put(chip_kick(), at(16 + o), 0.5)
    # chorus (bars 18-25): theme an octave up, doubled
    for i, ch in enumerate(chords_a):
        b = 18 + o + i
        arps(ch, b, vol=0.045, octave=1)
        bassline(ch, b, vol=0.24)
        beat(b)
        voice = lambda f, d: pulse(f, d, 0.5, vib=0.007) * adsr(int(d * RATE), 0.005, 0.08, 0.8, 0.05)
        play_melody(mx, voice, melody_a[i], at(b), B, 0.12, verb=0.15, octave=1)
        play_melody(mx, lambda f, d: pulse(f, d, 0.125) * adsr(int(d * RATE), 0.005, 0.08, 0.8, 0.05),
                    melody_a[i], at(b), B, 0.09, pan=0.2, verb=0.15)
        if i == 0:
            mx.put(chip_noise(1.2, 0.4), at(b), 0.18, verb=0.2)
    # ending (bars 26-27): stabs, then the big chord with a falling arpeggio
    for beat_ in (0, 1.5, 3):
        for nt in ("E4", "G#4", "B4", "E5"):
            lead(nt, at(26 + o, beat_), 0.35, vol=0.07, duty=0.5)
        mx.put(chip_kick(), at(26 + o, beat_), 0.5)
        mx.put(chip_noise(0.2, 0.06), at(26 + o, beat_), 0.2)
    hit = at(27 + o)
    for nt in ("E3", "B3", "E4", "G#4", "B4", "E5"):
        lead(nt, hit, 2.6, vol=0.07, duty=0.5)
    for k, nt in enumerate(["E6", "B5", "G#5", "E5", "B4", "G#4", "E4", "B3"]):
        lead(nt, hit + k * 0.12, 0.5, vol=0.05, duty=0.25)
    mx.put(chip_noise(2.5, 0.8), hit, 0.22, verb=0.3)
    mx.put(chip_kick(), hit, 0.6)
    return mx.finish(verb_len=1.4, length=total, end_fade=1.0)


# ------------------------------------------------------------------ demo 3: synthwave
def synthwave():
    bpm = 110
    B = 60 / bpm
    bar = 4 * B
    mx = Mix()

    def at(b, beat=0.0):
        return b * bar + beat * B

    chords = {"Am": ["A3", "C4", "E4"], "F": ["F3", "A3", "C4"], "C": ["G3", "C4", "E4"], "G": ["G3", "B3", "D4"]}
    roots = {"Am": "A", "F": "F", "C": "C", "G": "G"}
    prog = ["Am", "F", "C", "G"]

    def pad(ch, b, vol=0.09, harm=12):
        for i, nt in enumerate(chords[ch]):
            x = saw(hz(nt), bar + 0.6, harmonics=harm, detune=(-0.006, 0.0, 0.007))
            x *= adsr(len(x), 0.25, 0.2, 0.9, 0.6)
            mx.put(x, at(b), vol, pan=-0.4 + 0.4 * i, verb=0.45, duck=True)

    def arp(ch, b, vol=0.06, bright=0.6):
        ns = chords[ch] + [shift(chords[ch][0], 1)]
        order = [0, 1, 2, 3, 2, 1, 2, 3]
        for k in range(16):
            nt = shift(ns[order[k % 8]], 1)
            x = saw(hz(nt), 0.25 * B * 0.95, harmonics=int(6 + 30 * bright), decay_k=0.6 - 0.4 * bright)
            x *= adsr(len(x), 0.002, 0.08, 0.3, 0.03)
            mx.put(x, at(b, k * 0.25), vol, pan=0.45 if k % 2 else -0.45, verb=0.35)

    def bass(ch, b, vol=0.2):
        r = roots[ch]
        for k in range(8):
            nt = f"{r}2" if k % 2 == 0 else f"{r}3"
            x = saw(hz(nt), 0.5 * B * 0.8, harmonics=14, decay_k=0.08)
            x *= adsr(len(x), 0.003, 0.1, 0.6, 0.03)
            mx.put(x, at(b, k * 0.5), vol * (1 if k % 2 == 0 else 0.7), verb=0.03, duck=True)

    def drums(b, fill=False):
        for k in range(4):
            mx.kick(at(b, k), 0.75)
        for k in (1, 3):
            mx.put(clap(), at(b, k), 0.35, verb=0.35)
            mx.put(snare(), at(b, k), 0.15, verb=0.2)
        for k in range(8):
            mx.put(hat(open_=k % 2 == 1), at(b, k * 0.5), 0.1 if k % 2 else 0.07, pan=0.35)
        if fill:
            for k in range(8):
                mx.put(snare(), at(b, 2 + k * 0.25), 0.1 + 0.03 * k, verb=0.2)

    def lead_voice(f, d):
        x = saw(f, d, harmonics=36, vib=0.006, detune=(-0.005, 0.005))
        return x * adsr(len(x), 0.01, 0.15, 0.8, 0.12)

    melody = [
        [("E5", 1.5), ("D5", 0.5), ("C5", 1), ("D5", 1)],
        [("C5", 1.5), ("A4", 0.5), ("A4", 2)],
        [("G4", 1), ("C5", 1), ("E5", 1), ("G5", 1)],
        [("F5", 0.5), ("E5", 0.5), ("D5", 1), ("B4", 2)],
    ]

    # intro (bars 0-3): pad + opening arp
    for i in range(4):
        pad(prog[i], i, vol=0.08)
        arp(prog[i], i, vol=0.05, bright=i / 3 * 0.6)
    mx.put(riser(bar), at(3), 0.25)
    # groove (bars 4-7)
    for i in range(4):
        b = 4 + i
        pad(prog[i], b)
        arp(prog[i], b, bright=0.6)
        bass(prog[i], b)
        drums(b, fill=i == 3)
    mx.put(crash(2.0), at(4), 0.3)
    # lead (bars 8-11)
    for i in range(4):
        b = 8 + i
        pad(prog[i], b)
        arp(prog[i], b, vol=0.045, bright=0.7)
        bass(prog[i], b)
        drums(b)
        play_melody(mx, lead_voice, melody[i], at(b), B, 0.15, verb=0.4)
    mx.put(crash(2.0), at(8), 0.3)
    # breakdown (bars 12-13)
    for i, ch in enumerate(["F", "G"]):
        b = 12 + i
        pad(ch, b, vol=0.1, harm=20)
        arp(ch, b, vol=0.06, bright=0.9)
    mx.put(riser(2 * bar), at(12), 0.4)
    for k in range(16):
        mx.put(snare(), at(13, k * 0.25), 0.06 + 0.025 * k, verb=0.25)
    mx.put(reverse_crash(1.4), at(14) - 1.4, 0.35)
    # drop: the battle (bars 14-17)
    mx.put(boom(), at(14), 0.55)
    for i in range(4):
        b = 14 + i
        pad(prog[i], b, vol=0.1, harm=22)
        arp(prog[i], b, vol=0.05, bright=1.0)
        bass(prog[i], b, vol=0.22)
        drums(b, fill=i == 3)
        play_melody(mx, lead_voice, melody[i], at(b), B, 0.13, verb=0.4, octave=1)
        play_melody(mx, lead_voice, melody[i], at(b), B, 0.08, pan=0.25, verb=0.4)
        mx.put(crash(1.8), at(b), 0.35 if i == 0 else 0.18, pan=-0.3)
    # boss (bar 18): hold A over Am with driving drums
    pad("Am", 18, vol=0.12, harm=26)
    bass("Am", 18, vol=0.22)
    drums(18, fill=True)
    play_melody(mx, lead_voice, [("A5", 3.5)], at(18), B, 0.15, verb=0.5)
    play_melody(mx, lead_voice, [("E5", 3.5)], at(18), B, 0.08, pan=0.2, verb=0.5)
    # final hit (bar 19) and tail
    hit = at(19)
    mx.put(boom(), hit, 0.8)
    mx.put(crash(3.5), hit, 0.45, verb=0.5)
    for nt in ("A2", "A3", "C4", "E4", "A4", "E5"):
        x = saw(hz(nt), 4.0, harmonics=24, detune=(-0.006, 0.006))
        x *= adsr(len(x), 0.01, 1.5, 0.3, 2.0)
        mx.put(x, hit, 0.11, verb=0.6)
    for k, nt in enumerate(["E5", "C5", "A4", "E4"]):
        x = saw(hz(nt), 0.5, harmonics=20, decay_k=0.3) * adsr(int(0.5 * RATE), 0.002, 0.1, 0.2, 0.1)
        mx.put(x, hit + 0.8 + k * 0.5 * B, 0.08, pan=0.4 if k % 2 else -0.4, verb=0.7)
    return mx.finish(verb_len=2.8)


DEMOS = {
    "1_cinematic_epic": epic,
    "2_chiptune_anthem": chiptune,
    "3_synthwave_drive": synthwave,
}


if __name__ == "__main__":
    import time
    out = sys.argv[1] if len(sys.argv) > 1 else "music_demos"
    only = sys.argv[2:] or list(DEMOS)
    os.makedirs(out, exist_ok=True)
    for name in only:
        t = time.time()
        audio = DEMOS[name]()
        path = os.path.join(out, f"trailer_{name}.wav")
        write_wav(path, audio)
        print(f"{name}: {len(audio) / RATE:.1f}s rendered in {time.time() - t:.1f}s -> {path}")
