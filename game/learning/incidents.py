"""Incident dashboards (the Lighthouse Watch, Tier 8, and the Burning Fleet).

A triage challenge is a multiple-choice question with a `dashboard:` block: a few metric graphs over
the same minutes, the recent changes, and some log lines. The player reads them and picks the cause or
the next action. The graphs are written compactly and expanded here:

    dashboard:
      start: "13:40"            the time of the first point
      step: 1                   minutes between points (default 1)
      series:
        - {name: "5xx %", values: {n: 30, base: 0.2, noise: 0.3, at: {12: 6.5}}, warn: 1}
        - {name: "p99 ms", values: [120, 118, ...]}          or a plain list
      events: [{at: 12, text: "deploy 41: scales 1.4.0"}]
      logs: ["14:03:11 ERROR TypeError in /weigh"]

values as a dict:  n points around `base`, with `noise` (a share of base) of steady jitter;
`at: {i: v}` steps to v from point i; `ramp: {i: v}` rises (or falls) steadily from point i to v at the end;
`spike: {i: v}` is a single point.
"""
from __future__ import annotations

import hashlib
import random


def expand(name: str, spec) -> list[float]:
    if isinstance(spec, list):
        return [float(v) for v in spec]
    n = int(spec.get("n", 30))
    base = float(spec.get("base", 1.0))
    rng = random.Random(int(hashlib.sha1(name.encode()).hexdigest()[:8], 16))
    noise = float(spec.get("noise", 0.05))
    level = [base] * n
    for i, v in sorted((int(k), float(v)) for k, v in (spec.get("at") or {}).items()):
        for j in range(i, n):
            level[j] = v
    for i, v in sorted((int(k), float(v)) for k, v in (spec.get("ramp") or {}).items()):
        start = level[i] if i < n else base
        steps = max(1, n - 1 - i)
        for j in range(i, n):
            level[j] = start + (v - start) * (j - i) / steps
    out = [max(0.0, x + x * noise * (rng.random() * 2 - 1)) for x in level]
    for i, v in ((int(k), float(v)) for k, v in (spec.get("spike") or {}).items()):
        if 0 <= i < n:
            out[i] = v
    return [round(x, 2) for x in out]


def clock(start: str, i: int, step: int = 1) -> str:
    h, m = (int(x) for x in str(start).split(":"))
    t = h * 60 + m + i * int(step)
    return f"{(t // 60) % 24:02d}:{t % 60:02d}"


def series(dash: dict) -> list[tuple[str, list[float], float | None, str]]:
    """(name, values, warn line, unit) for each graph."""
    return [(s["name"], expand(s["name"], s["values"]), s.get("warn"), s.get("unit", ""))
            for s in dash.get("series") or []]


def problems(dash) -> list[str]:
    """What's wrong with a dashboard block (for the validator)."""
    out = []
    if not isinstance(dash, dict):
        return ["dashboard must be a map"]
    ss = dash.get("series") or []
    if not ss:
        out.append("dashboard has no series")
    if len(ss) > 3:
        out.append("dashboard has more than 3 series (they won't fit)")
    lens = set()
    for s in ss:
        if "name" not in s or "values" not in s:
            out.append("every series needs name and values")
            continue
        try:
            lens.add(len(expand(s["name"], s["values"])))
        except (TypeError, ValueError, AttributeError) as e:
            out.append(f"series {s['name']}: {e}")
    if len(lens) > 1:
        out.append(f"series have different lengths: {sorted(lens)}")
    n = max(lens) if lens else 0
    for e in dash.get("events") or []:
        if not 0 <= int(e.get("at", -1)) < max(1, n):
            out.append(f"event at {e.get('at')} is outside the graph")
    try:
        clock(dash.get("start", "00:00"), 0)
    except ValueError:
        out.append("start must look like 13:40")
    return out
