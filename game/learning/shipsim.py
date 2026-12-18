"""The shipment simulation: the Forge Isles' answer to the Spire's traffic simulation.

A pipeline is an ordered chain of stages, a release strategy and a rollback
rule. A scenario sends a stream of changes through it; some carry a hidden
problem. Each problem can only be caught by certain stages (and only if those
stages run in a sensible order). Whatever isn't caught reaches users, and the
release strategy decides how many of them see it and for how long.

Like the design board it teaches the shape of the trade-offs (catch things
early, canaries limit the blast radius, every gate adds lead time), not exact
numbers.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# id: (label, minutes, needs earlier, what it catches)
STAGES = {
    "checkout": ("Checkout", 1, [], set()),
    "lint": ("Lint", 1, ["checkout"], {"syntax_error", "style"}),
    "unit": ("Unit tests", 4, ["checkout"], {"failing_test", "syntax_error"}),
    "secret_scan": ("Secret scan", 1, ["checkout"], {"leaked_secret"}),
    "integration": ("Integration tests", 10, ["checkout"], {"integration_bug", "bad_migration", "failing_test"}),
    "build": ("Build image", 5, ["checkout"], {"syntax_error"}),
    "scan": ("Scan image", 3, ["build"], {"vulnerable_dep", "leaked_secret"}),
    "push": ("Push to registry", 1, ["build"], set()),
    "deploy_staging": ("Deploy to staging", 4, ["push"], set()),
    "smoke": ("Smoke test", 3, ["deploy_staging"], {"broken_startup", "bad_migration"}),
    "e2e": ("End-to-end tests", 15, ["deploy_staging"], {"integration_bug", "ui_bug", "broken_startup"}),
    "approval": ("Manual approval", 30, [], {"ui_bug"}),
    "deploy_prod": ("Deploy to production", 5, ["push"], set()),
}
ORDER = list(STAGES)
STRATEGIES = ["all_at_once", "rolling", "blue_green", "canary"]
STRATEGY_LABELS = {"all_at_once": "All at once", "rolling": "Rolling", "blue_green": "Blue-green", "canary": "Canary"}
CANARY_PERCENTS = [1, 5, 10, 25, 50]
WATCH_MINUTES = [5, 15, 30, 60, 150]

PROBLEMS = {
    "failing_test": "a broken function (a unit test fails)",
    "flaky_test": "a flaky test (sometimes fails for no reason)",
    "syntax_error": "a syntax error",
    "style": "messy formatting",
    "vulnerable_dep": "a dependency with a known vulnerability",
    "leaked_secret": "a password committed by mistake",
    "integration_bug": "a bug where two parts meet (the API and the database)",
    "bad_migration": "a database migration that breaks the old code",
    "broken_startup": "a config that crashes on start",
    "ui_bug": "a broken button on the checkout page",
    "prod_only_config": "a setting that only exists in production",
    "memory_leak": "a slow memory leak (fine for two hours, then crashes)",
}
# problems users notice once they reach production
USER_FACING = {"failing_test", "syntax_error", "integration_bug", "bad_migration", "broken_startup", "ui_bug",
               "prod_only_config", "memory_leak"}
DETECT_AUTO, DETECT_MANUAL = 5, 45  # minutes from errors starting to someone (or something) noticing
LEAK_ONSET = 120


@dataclass
class Pipeline:
    stages: list = field(default_factory=lambda: ["checkout", "build", "push", "deploy_prod"])
    strategy: str = "all_at_once"
    canary_percent: int = 10
    canary_watch: int = 15
    rollback: str = "manual"  # manual | auto
    quarantine: bool = False  # flaky tests are quarantined (reported, but don't block)

    @classmethod
    def from_dict(cls, d: dict | None) -> "Pipeline":
        d = d or {}
        p = cls()
        for k in ("stages", "strategy", "canary_percent", "canary_watch", "rollback", "quarantine"):
            if k in d:
                setattr(p, k, list(d[k]) if k == "stages" else d[k])
        return p

    def summary(self) -> str:
        s = " → ".join(STAGES[x][0] for x in self.stages)
        rel = STRATEGY_LABELS[self.strategy]
        if self.strategy == "canary":
            rel += f" ({self.canary_percent}%, watch {self.canary_watch} min)"
        return f"{s}; {rel}; {'automatic' if self.rollback == 'auto' else 'manual'} rollback" \
            + ("; flaky tests quarantined" if self.quarantine else "")


@dataclass
class Spec:
    palette: list
    changes: list  # [{"name": ..., "problem": kind or None}]
    requirements: dict
    strategies: list = field(default_factory=lambda: list(STRATEGIES))

    @classmethod
    def from_dict(cls, d: dict) -> "Spec":
        return cls(list(d.get("palette", ORDER)), list(d["changes"]), dict(d.get("requirements") or {}),
                   list(d.get("strategies", STRATEGIES)))


@dataclass
class Journey:
    change: str
    problem: str | None
    caught_at: str | None = None  # a stage id, "release" (caught by the rollout), or None
    reached_users: bool = False
    blast: float = 0.0  # % of users × minutes
    note: str = ""
    false_block: bool = False


@dataclass
class Report:
    ok: bool
    journeys: list
    checks: list  # (text, ok)
    hints: list
    lead_time: int
    blast: float
    cost: int
    order_errors: list


def _structure_errors(p: Pipeline, spec: Spec) -> list[str]:
    errs = []
    if not p.stages or p.stages[0] != "checkout":
        errs.append("Every pipeline starts with Checkout: nothing else can run without the code.")
    if "deploy_prod" not in p.stages:
        errs.append("Nothing ever reaches production: add Deploy to production.")
    elif p.stages[-1] != "deploy_prod":
        errs.append("Deploy to production has to be the last stage: everything after it is too late.")
    for i, s in enumerate(p.stages):
        if s not in spec.palette:
            errs.append(f"{STAGES[s][0]} isn't available in this puzzle.")
        for need in STAGES[s][2]:
            if need not in p.stages[:i]:
                errs.append(f"{STAGES[s][0]} needs {STAGES[need][0]} before it.")
    return errs


def _exposure(p: Pipeline, problem: str) -> tuple[float, str, bool]:
    """(blast in % of users × minutes, what happened, caught by the rollout itself)."""
    detect = DETECT_AUTO if p.rollback == "auto" else DETECT_MANUAL
    if problem == "bad_migration":  # the database is shared: every version sees the broken schema
        return 100.0 * (detect + 10), "the migration broke the shared database: every user, whatever the rollout", False
    onset = LEAK_ONSET if problem == "memory_leak" else 0
    if p.strategy == "canary":
        if onset + detect <= p.canary_watch and p.rollback == "auto":
            return p.canary_percent * detect, f"the canary ({p.canary_percent}% of users) caught it and rolled back", True
        if onset + detect <= p.canary_watch:  # someone notices during the watch
            return p.canary_percent * detect, f"someone noticed during the canary watch ({p.canary_percent}% of users)", True
        return 100.0 * detect, (f"it looked fine for the {p.canary_watch}-minute watch, then went out to everyone"
                                if onset else "the canary errored, but nothing was watching: it went out to everyone"), False
    if p.strategy == "rolling":
        if problem == "broken_startup":
            return 10.0 * 2, "the rollout stopped at the first batch: the new servers never passed their health check", True
        return 100.0 * detect + 50.0 * 10, "the rolling update finished, then everyone saw the errors", False
    if p.strategy == "blue_green":
        return 100.0 * detect + 0, "everyone switched to green at once; switching back to blue was instant", False
    return 100.0 * (detect + 10), "everyone got it at once, and rolling back meant a full redeploy", False


def evaluate(spec: Spec, p: Pipeline) -> Report:
    errs = _structure_errors(p, spec)
    stage_minutes = sum(STAGES[s][1] for s in p.stages)
    release_minutes = {"canary": p.canary_watch + 5, "rolling": 20, "blue_green": 6, "all_at_once": 2}[p.strategy]
    lead = stage_minutes + release_minutes
    journeys = []
    if not errs:
        for ch in spec.changes:
            prob = ch.get("problem")
            j = Journey(ch["name"], prob)
            if prob == "flaky_test":
                if "unit" in p.stages and not p.quarantine:
                    j.false_block, j.note = True, "a flaky test failed the build: a good change was blocked for a re-run"
                else:
                    j.note = "shipped (the flaky test was quarantined)" if "unit" in p.stages else "shipped"
                journeys.append(j)
                continue
            if prob is None or prob == "style" and "lint" not in p.stages:
                j.note = "shipped cleanly" if prob is None else "shipped (messy, but nobody noticed)"
                journeys.append(j)
                continue
            for s in p.stages:
                if prob in STAGES[s][3]:
                    j.caught_at, j.note = s, f"caught by {STAGES[s][0]}"
                    break
                if s == "push" and prob == "leaked_secret":
                    j.note = "the image with the password inside was pushed to the registry"
            if j.caught_at is None and prob in USER_FACING:
                blast, what, rollout_caught = _exposure(p, prob)
                j.reached_users, j.blast = True, blast
                j.note = what
                if rollout_caught:
                    j.caught_at = "release"
            elif j.caught_at is None:
                j.note = j.note or {"vulnerable_dep": "shipped to production with the vulnerability inside",
                                    "leaked_secret": "the password went out with the release"}.get(prob, "shipped unnoticed")
            journeys.append(j)
    blast = sum(j.blast for j in journeys)
    cost = stage_minutes * max(1, len(spec.changes))
    req = spec.requirements
    checks, hints = [], []
    if errs:
        checks.append(("The pipeline is in a working order", False))
        hints += errs
    for kind in req.get("catch", []) or []:
        js = [j for j in journeys if j.problem == kind]
        ok = bool(js) and all(j.caught_at not in (None, "release") for j in js)
        checks.append((f"Catches {PROBLEMS[kind]} before release", ok))
        if not ok and not errs:
            stages = [STAGES[s][0] for s in ORDER if kind in STAGES[s][3] and s in spec.palette]
            hints.append(f"Nothing caught {PROBLEMS[kind]}: " + (f"{' or '.join(stages)} would." if stages else
                                                                 "no pipeline stage can; the release has to."))
    for kind, before in (req.get("catch_before") or {}).items():
        js = [j for j in journeys if j.problem == kind]
        ok = bool(js) and not errs and all(j.caught_at and j.caught_at != "release" and before in p.stages and
                                           p.stages.index(j.caught_at) < p.stages.index(before) for j in js)
        checks.append((f"Catches {PROBLEMS[kind]} before {STAGES[before][0]}", ok))
        if not ok and not errs:
            hints.append(f"{PROBLEMS[kind].capitalize()} got as far as {STAGES[before][0]}: scan for it earlier.")
    if "max_blast" in req:
        ok = not errs and blast <= float(req["max_blast"])
        checks.append((f"Harm {blast:.0f} (% of users × minutes; at most {req['max_blast']})", ok))
        if not ok and not errs:
            hits = [j for j in journeys if j.reached_users]
            if hits:
                hints.append(f"\"{hits[0].change}\" reached users: {hits[0].note}.")
            if p.strategy != "canary":
                hints.append("A canary sends a new version to a few users first, and rolls back before the rest see it.")
            elif p.rollback != "auto":
                hints.append("Manual rollback takes about 45 minutes to notice: let the error alarms roll back for you.")
    if "max_lead" in req:
        ok = not errs and lead <= int(req["max_lead"])
        checks.append((f"Lead time {lead} min (at most {req['max_lead']})", ok))
        if not ok and not errs:
            slow = sorted(p.stages, key=lambda s: -STAGES[s][1])[:2]
            hints.append(f"The slowest steps: {', '.join(STAGES[s][0] for s in slow)}"
                         + (f", and a {p.canary_watch}-minute canary watch" if p.strategy == "canary" else "") + ".")
    if req.get("no_false_blocks"):
        fb = [j for j in journeys if j.false_block]
        checks.append(("No good change is blocked by a flaky test", not fb and not errs))
        if fb:
            hints.append("A flaky test blocked a good change. Quarantine it (and fix it later) so it can't block merges.")
    for s in req.get("must_have", []) or []:
        checks.append((f"Has {STAGES[s][0]}", s in p.stages))
    if req.get("no_vulnerable_in_prod"):
        js = [j for j in journeys if j.problem == "vulnerable_dep"]
        ok = not errs and all(j.caught_at for j in js)
        checks.append(("No known vulnerability reaches production", ok))
        if not ok and not errs:
            hints.append("Scan the image after building it, before pushing it anywhere.")
    if "max_stages" in req:
        ok = len(p.stages) <= int(req["max_stages"])
        checks.append((f"At most {req['max_stages']} stages", ok))
    ok = bool(checks) and all(c for _, c in checks) and not errs
    return Report(ok, journeys, checks, hints, lead, blast, cost, errs)
