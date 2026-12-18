"""Validate all game content. Run: python tools/validate_content.py

Checks that IDs resolve, maps are well-formed, every challenge is answerable,
and every shell challenge is actually solved by its accepted_examples (and
NOT already solved before the player types anything).
Exit code 1 if anything is wrong, so CI can block bad content.
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from game.engine.art import SOLID  # noqa: E402
from game.learning.content import load_content  # noqa: E402
from game.learning import designsim, generators, judge  # noqa: E402
from game.learning.shell import build_fs, check_state, is_output_check, judge_line  # noqa: E402

VALID_TYPES = {"mc", "multi", "fill", "order", "shell", "estimate", "design", "trace", "complexity", "fix",
               "parsons", "code", "config", "pipeline"}
GEN_SAMPLES = 40
SHELL_CHECK_KEYS = {"absent", "allow_fail", "content", "content_equals", "content_excludes", "cron", "cwd", "docker",
                    "env", "exists", "forbid", "forbid_octal", "forbid_why", "git", "installed", "is_dir", "is_file",
                    "jobs", "mode", "must_use", "must_use_why", "nohup", "not_installed", "output_contains",
                    "output_equals", "output_excludes", "proc_absent", "proc_present", "proc_state", "relative_only",
                    "service", "steps", "var", "k8s", "tf", "sys"}


def check_challenge(ch, concepts) -> list[str]:
    """Every problem with one challenge (hand-written or generated). Empty list = sound."""
    out: list[str] = []
    where = f"challenge {ch.id}"

    def err(msg):
        out.append(msg)

    if ch.concept not in concepts:
        err(f"{where}: unknown concept {ch.concept}")
    if ch.type not in VALID_TYPES:
        err(f"{where}: unknown type {ch.type}")
        return out
    if not ch.explanation:
        err(f"{where}: missing explanation")
    if not ch.prompt.strip():
        err(f"{where}: empty prompt")
    if not 1 <= ch.difficulty <= 3:
        err(f"{where}: difficulty must be 1-3")
    d = ch.data
    if ch.type == "mc":
        opts = d.get("options") or []
        ans = d.get("answer")
        if len(opts) < 2:
            err(f"{where}: mc needs 2+ options")
        elif isinstance(ans, int) and not 0 <= ans < len(opts):
            err(f"{where}: answer index out of range")
        elif not isinstance(ans, int) and ans not in opts:
            err(f"{where}: answer not among options")
        if "dashboard" in d:
            from game.learning.incidents import problems
            for msg in problems(d["dashboard"]):
                err(f"{where}: {msg}")
            if len(opts) > 4:
                err(f"{where}: a dashboard question has room for 4 options at most")
        if len(set(map(str, opts))) != len(opts):
            err(f"{where}: duplicate options")
        for k in (d.get("wrong_explanations") or {}):
            if k not in opts:
                err(f"{where}: wrong_explanations key {k!r} is not an option")
    elif ch.type == "multi":
        opts = list(map(str, d.get("options") or []))
        ans = list(map(str, d.get("answers") or []))
        if len(opts) < 3:
            err(f"{where}: multi needs 3+ options")
        if not ans or any(a not in opts for a in ans):
            err(f"{where}: multi answers must be a non-empty subset of options")
        elif len(ans) == len(opts):
            err(f"{where}: multi needs at least one wrong option")
        if len(set(opts)) != len(opts):
            err(f"{where}: duplicate options")
    elif ch.type in ("code", "parsons"):
        from game.learning.problems import PROBLEMS
        from game.learning.scripts import SCRIPTS
        if ch.type == "code" and d.get("script"):
            if d["script"] not in SCRIPTS:
                err(f"{where}: unknown script {d['script']!r}")
            return out
        if ch.type == "code" and d.get("problem") not in PROBLEMS:
            err(f"{where}: unknown problem {d.get('problem')!r}")
            return out
        if ch.type == "parsons":
            want, distractors = judge.parsons_lines(ch)
            if len(want) < 3:
                err(f"{where}: parsons needs 3+ lines")
            if not judge.check_parsons(ch, want)[0]:
                err(f"{where}: its own solution order is judged wrong")
            if any(x in want for x in distractors):
                err(f"{where}: a distractor is also a solution line")
    elif ch.type == "fix":
        lines = ch.code.split("\n")
        bug = d.get("bug_line")
        fixes = list(map(str, d.get("fixes") or []))
        if not isinstance(bug, int) or not 1 <= bug <= len(lines):
            err(f"{where}: bug_line must be a line of the code")
        if len(fixes) < 2 or str(d.get("answer")) not in fixes:
            err(f"{where}: fix needs 2+ fixes, including the answer")
        if len(set(fixes)) != len(fixes):
            err(f"{where}: duplicate fixes")
        elif isinstance(bug, int) and not judge.check_fix(ch, bug, str(d.get("answer")))[0]:
            err(f"{where}: its own answer is judged wrong")
    elif ch.type == "complexity":
        if not d.get("answers"):
            err(f"{where}: complexity needs answers")
        elif not judge.check_complexity(ch, "O(" + str(d["answers"][0]) + ")")[0]:
            err(f"{where}: its own answer is judged wrong")
    elif ch.type in ("fill", "trace"):
        if not d.get("answers"):
            err(f"{where}: fill needs answers")
        elif not judge.check_fill(ch, str(d["answers"][0]))[0]:
            err(f"{where}: its own first answer {d['answers'][0]!r} is judged wrong")
    elif ch.type == "estimate":
        try:
            ans = float(d["answer"])
            if ans <= 0:
                err(f"{where}: estimate answer must be positive")
            elif not judge.check_estimate(ch, judge.fmt_number(ans).replace(" ", ""))[0] and \
                    not judge.check_estimate(ch, str(ans))[0]:
                err(f"{where}: its own answer is judged wrong")
        except (KeyError, TypeError, ValueError):
            err(f"{where}: estimate needs a numeric answer")
    elif ch.type == "order":
        if len(d.get("items") or []) < 2:
            err(f"{where}: order needs 2+ items")
        elif len(set(d["items"])) != len(d["items"]):
            err(f"{where}: duplicate order items")
    elif ch.type == "design":
        try:
            spec = designsim.Spec.from_dict(d["spec"])
            sol = designsim.Design.from_dict(d["solution"])
        except (KeyError, TypeError) as e:
            err(f"{where}: design needs spec and solution ({e})")
            return out
        rep = designsim.evaluate(spec, sol)
        if not rep.ok:
            err(f"{where}: its solution fails: " + "; ".join(l for l, ok in rep.checks if not ok))
        if designsim.evaluate(spec, designsim.Design()).ok:
            err(f"{where}: already solved by the default design")
        for k in sol.to_dict():
            v = getattr(sol, k)
            if k in ("cdn", "lb", "cache") and v and k not in spec.palette:
                err(f"{where}: solution uses {k}, which isn't in the palette")
    elif ch.type == "shell":
        check = d.get("check") or {}
        if not check:
            err(f"{where}: shell challenge needs a check")
            return out
        unknown = set(check) - SHELL_CHECK_KEYS
        if unknown:
            err(f"{where}: unknown check key(s) {sorted(unknown)}")
        try:
            fs = build_fs(d.get("setup"))
        except Exception as e:  # noqa: BLE001
            err(f"{where}: bad setup: {e}")
            return out
        if check_state(fs, check, "")[0] and not is_output_check(check):
            err(f"{where}: already solved before the player does anything")
        examples = d.get("accepted_examples") or []
        if not examples:
            err(f"{where}: needs accepted_examples")
        for ex in examples:  # an example may take several commands, one per line, run in order
            fs = build_fs(d.get("setup"))
            verdict, out_, reason = "wrong", "", ""
            for line in str(ex).split("\n"):
                if line.strip():
                    verdict, out_, reason = judge_line(fs, check, line)
                    if verdict == "correct":
                        break
            if verdict != "correct":
                err(f"{where}: example {ex!r} is judged {verdict} ({reason or out_})")
    elif ch.type == "config":
        from game.learning.configcheck import LANGS, ConfigProblem
        if d.get("kind") not in LANGS or not d.get("rules") or not d.get("solution"):
            err(f"{where}: config needs a known kind, rules and a solution")
            return out
        try:
            p = ConfigProblem.from_challenge(d)
            good = p.judge(p.solution)
            bad = p.judge(p.starter)
        except Exception as e:  # noqa: BLE001
            err(f"{where}: the checker crashed: {type(e).__name__}: {e}")
            return out
        if not good.passed:
            err(f"{where}: its solution fails: {good.details[:2]}")
        if bad.passed:
            err(f"{where}: the starter already passes")
    elif ch.type == "pipeline":
        from game.learning import shipsim
        try:
            spec = shipsim.Spec.from_dict(d["spec"])
            sol = shipsim.Pipeline.from_dict(d["solution"])
        except (KeyError, TypeError) as e:
            err(f"{where}: pipeline needs spec and solution ({e})")
            return out
        rep = shipsim.evaluate(spec, sol)
        if not rep.ok:
            err(f"{where}: its solution fails: " + "; ".join(l for l, ok in rep.checks if not ok) + " "
                + "; ".join(rep.order_errors))
        start = shipsim.Pipeline()
        start.stages = [x for x in start.stages if x in spec.palette]
        if shipsim.evaluate(spec, start).ok:
            err(f"{where}: already solved by the starting pipeline")
        if any(x not in spec.palette for x in sol.stages):
            err(f"{where}: solution uses a stage outside the palette")
    return out


def validate(content_dir: Path = ROOT / "content") -> list[str]:
    errors: list[str] = []
    c = load_content(content_dir)

    def err(msg):
        errors.append(msg)

    for dup in c.duplicates:
        err(f"{dup}: defined more than once (the later one silently replaces the earlier)")
    # concepts and challenges
    for cid, concept in c.concepts.items():
        if len(concept.lesson) < 80:
            err(f"concept {cid}: lesson missing or too short")
    for ch in c.challenges.values():
        for e in check_challenge(ch, c.concepts):
            err(e)

    # generators: run each one many times; every variant must be as sound as a hand-written challenge
    for concept, name, fn in generators.all_generators():
        if concept not in c.concepts:
            err(f"generator {name}: unknown concept {concept}")
            continue
        seen = 0
        for seed in range(GEN_SAMPLES):
            ch = generators.generate(concept, random.Random(seed), name=name)
            problems = check_challenge(ch, c.concepts)
            if problems:
                err(f"generator {concept}.{name} (seed {seed}): {problems[0]}")
                break
            seen += 1
    for cid in c.concepts:
        if not c.challenges_for(cid) and cid not in generators.GENERATORS:
            err(f"concept {cid}: has no challenges or generators")

    # code problems: every model solution must pass its own tests in the real runner
    from game.learning import coderun
    from game.learning.problems import PROBLEMS
    for p in PROBLEMS.values():
        if p.concept not in c.concepts:
            err(f"problem {p.id}: unknown concept {p.concept}")
        v = coderun.run(p, p.solution, seed=0)
        if not v.passed:
            err(f"problem {p.id}: its model solution fails: {v.summary} {v.details[:2]}")

    # script problems: every model script must pass, and every starter must fail
    from game.learning.scripts import SCRIPTS
    for sp in SCRIPTS.values():
        if sp.concept not in c.concepts:
            err(f"script {sp.id}: unknown concept {sp.concept}")
        v = sp.judge(sp.solution)
        if not v.passed:
            err(f"script {sp.id}: its model solution fails: {v.summary} {v.details[:3]}")
        if sp.judge(sp.starter).passed:
            err(f"script {sp.id}: the starter already passes")

    # enemies
    for e in c.enemies.values():
        for cid in e.concepts:
            if cid not in c.concepts:
                err(f"enemy {e.id}: unknown concept {cid}")
        for p in e.phases:
            if p not in c.challenges:
                err(f"enemy {e.id}: unknown phase challenge {p}")

    # quests
    for q in c.quests.values():
        if q["challenge"] not in c.challenges:
            err(f"quest {q['id']}: unknown challenge {q['challenge']}")
        for item in (q.get("reward", {}).get("items") or {}):
            if item not in c.items:
                err(f"quest {q['id']}: unknown reward item {item}")

    # maps
    for m in c.maps.values():
        where = f"map {m['id']}"
        rows = m["layout"].rstrip("\n").split("\n")
        widths = {len(r) for r in rows}
        if len(widths) != 1:
            err(f"{where}: rows have different lengths {sorted(widths)}")
        h, w = len(rows), max(widths)

        def tile(x, y):
            return rows[y][x] if 0 <= y < h and 0 <= x < len(rows[y]) else " "

        def walkable(x, y, label):
            if tile(x, y) in SOLID:
                err(f"{where}: {label} at ({x},{y}) is on solid tile {tile(x, y)!r}")

        s = m.get("start", {})
        walkable(s.get("x", 0), s.get("y", 0), "start")
        taken = {}
        for n in m.get("npcs", []):
            walkable(n["x"], n["y"], f"npc {n['id']}")
            taken[(n["x"], n["y"])] = n["id"]
            if n.get("action") == "quest" and n.get("quest") not in c.quests:
                err(f"{where}: npc {n['id']} has unknown quest")
            elif n.get("action") == "quest" and m.get("region"):
                qch = c.challenges.get(c.quests[n["quest"]]["challenge"])
                qc = c.concepts.get(qch.concept) if qch else None
                if qc is not None and qc.region != m["region"]:
                    err(f"{where}: npc {n['id']}'s quest asks a {qc.region} question in a {m['region']} map")
            for item in n.get("stock", []):
                if item not in c.items:
                    err(f"{where}: shop item {item} unknown")
        for o in m.get("objects", []):
            label = f"{o['type']} {o.get('id', '')}".strip()
            if (o["x"], o["y"]) in taken:
                err(f"{where}: {label} overlaps {taken[(o['x'], o['y'])]}")
            taken[(o["x"], o["y"])] = label
            walkable(o["x"], o["y"], label)
            if o["type"] == "obstacle":
                if o["challenge"] not in c.challenges:
                    err(f"{where}: obstacle {o['id']} has unknown challenge")
                for cid in o.get("requires", []):
                    if cid not in c.concepts:
                        err(f"{where}: obstacle {o['id']} requires unknown concept {cid}")
            if o["type"] == "chest" and o["item"] not in c.items:
                err(f"{where}: chest {o['id']} has unknown item")
            if o["type"] == "gate":
                for t in o.get("tiers", []):
                    if t not in c.tiers:
                        err(f"{where}: gate {o['id']} unknown tier {t}")
            if o["type"] == "boss" and o["enemy"] not in c.enemies:
                err(f"{where}: boss {o['id']} unknown enemy")
        for wp in m.get("warps", []):
            if tile(wp["x"], wp["y"]) in SOLID:
                err(f"{where}: warp at ({wp['x']},{wp['y']}) is on a solid tile")
            target = c.maps.get(wp["to"])
            if target is None:
                err(f"{where}: warp to unknown map {wp['to']}")
                continue
            trows = target["layout"].rstrip("\n").split("\n")
            tx, ty = wp["tx"], wp["ty"]
            if not (0 <= ty < len(trows) and 0 <= tx < len(trows[ty])) or trows[ty][tx] in SOLID:
                err(f"{where}: warp lands on a solid/out-of-bounds tile in {wp['to']} ({tx},{ty})")
        enc = m.get("encounters")
        if enc:
            for eid in enc.get("enemies", []):
                if eid not in c.enemies:
                    err(f"{where}: unknown encounter enemy {eid}")
            for cid in enc.get("concepts", []):
                if cid not in c.concepts:
                    err(f"{where}: unknown encounter concept {cid}")
            for eid in enc.get("enemies", []):
                if eid in c.enemies and enc.get("concepts") and not set(c.enemies[eid].concepts) & set(enc["concepts"]):
                    err(f"{where}: enemy {eid} has no concepts available on this map")
    return errors


def main() -> int:
    errors = validate()
    c = load_content(ROOT / "content")
    regular = [ch for ch in c.challenges.values() if not ch.data.get("scenario")]
    print(f"{len(c.concepts)} concepts, {len(regular)} challenges (+{len(c.challenges) - len(regular)} scenarios), "
          f"{len(c.enemies)} enemies, {len(c.maps)} maps, {len(c.quests)} quests")
    if errors:
        print(f"\n{len(errors)} problem(s):")
        for e in errors:
            print("  -", e)
        return 1
    print("Content OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
