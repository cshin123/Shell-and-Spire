"""Generators for the Forge Isles: DevOps Tiers 1-4 (git, build and test, containers, CI).

Where a simulator exists (git, make, docker, the workflow checker, the shipment
simulation) the answer is computed by running it, so it can't drift from what
the game's shell would really do.
"""
from __future__ import annotations

from .generators import gen, mc
from .shell import build_fs

CARGO = ["ledger", "manifest", "tariffs", "tides", "buoys", "moorings", "ferry", "crane", "winch", "scales"]
NAMES = ["wren", "bryn", "hollis", "maren", "ivo", "pell", "odile", "tamsin"]
APPS = ["lantern", "tally", "ferry", "gauge", "crane", "booking", "harbour", "assay"]


def _ver(r):
    return [r.randint(0, 4), r.randint(0, 12), r.randint(0, 9)]


# ================================================================ Tier 1: git
@gen("ops.git.branches")
def make_branch(r):
    name = f"{r.choice(CARGO)}-{r.choice(['fix', 'times', 'map', 'tally', 'audit'])}"
    return {"type": "shell", "difficulty": 1,
            "prompt": f"Start new work on a branch called {name}, and move onto it.",
            "setup": {"git": {"commits": [{"msg": "Start", "files": {"README": "x\n"}}]}},
            "check": {"git": {"head": name}},
            "accepted_examples": [f"git switch -c {name}", f"git checkout -b {name}"],
            "explanation": "switch -c (or checkout -b) creates the branch at the current commit and switches to it."}


@gen("ops.git.merge")
def ff_or_not(r):
    a = r.randint(1, 3)
    b = r.choice([0, 0, 1, 2])
    commits = [{"msg": "Start", "files": {"README": "x\n"}}]
    for k in range(a):
        commits.append({"branch": "feature", "from": "main", "msg": f"Feature step {k + 1}",
                        "files": {f"f{k}.txt": f"{k}\n"}})
    for k in range(b):
        commits.append({"branch": "main", "msg": f"Main fix {k + 1}", "files": {f"m{k}.txt": f"{k}\n"}})
    fs = build_fs({"git": {"commits": commits, "head": "main"}})
    out, _ = fs.run("git log --oneline --graph --all")
    correct = "A fast-forward: main just moves up to feature" if b == 0 else "A merge commit with two parents"
    return mc(r, "You're on main and run git merge feature. Here's the history:\n\n" + out + "\n\nWhat happens?",
              correct, ["A fast-forward: main just moves up to feature", "A merge commit with two parents",
                        "A conflict, always", "Nothing: they're already merged"],
              "If main has no commits of its own since feature branched off, git fast-forwards. "
              "If both moved, it makes a merge commit." + (" Here main has its own commits." if b else
                                                          " Here main hasn't moved."),
              difficulty=2, code=out)


@gen("ops.git.undo")
def which_undo(r):
    cases = [
        ("The bad commit is already pushed and teammates have pulled it.", "git revert <id>",
         "revert adds an undo commit without rewriting shared history."),
        ("You committed a minute ago (not pushed) and forgot to add one file.", "git commit --amend",
         "amend replaces the last local commit, so the file joins it."),
        ("You edited a file and want to throw the edit away (never committed).", "git restore FILE",
         "restore puts the file back to the last committed version."),
        ("You staged a file by mistake but want to keep your edit.", "git restore --staged FILE",
         "--staged only takes it out of the index."),
        ("A reset --hard lost a commit and you need its id.", "git reflog",
         "The reflog records every place HEAD has been."),
        ("You need a clean tree for an urgent fix, but want your half-done edits back later.", "git stash",
         "stash parks edits; stash pop restores them."),
    ]
    situation, correct, why = r.choice(cases)
    return mc(r, situation + " Which command fits best?", correct, [c[1] for c in cases], why, difficulty=2)


@gen("ops.git.history")
def head_tilde(r):
    msgs = [f"{w.capitalize()} the {r.choice(CARGO)}" for w in r.sample(["add", "fix", "weigh", "count", "seal",
                                                                         "ship", "log", "tag"], 5)]
    n = r.randint(1, 3)
    return {"type": "fill", "label": "Read", "difficulty": 2,
            "prompt": "Here's git log --oneline (newest first):\n\n" + "\n".join(
                f"{chr(97 + k)}1{k}f{k}e  {m}" for k, m in enumerate(reversed(msgs))) +
                      f"\n\nWhich commit's message is HEAD~{n}? Type the message.",
            "code": "\n".join(reversed(msgs)), "answers": [list(reversed(msgs))[n]], "case_insensitive": True,
            "explanation": f"HEAD is the newest; HEAD~{n} is {n} step{'s' if n > 1 else ''} back along the parents."}


# ================================================================ Tier 2: build and test
@gen("ops.build.semver")
def bump(r):
    v = _ver(r)
    kind = r.choice(["patch", "minor", "major"])
    what = {"patch": "fixes a bug, nothing else changes", "minor": "adds a feature, nothing breaks",
            "major": "removes a function callers use"}[kind]
    nv = {"patch": [v[0], v[1], v[2] + 1], "minor": [v[0], v[1] + 1, 0], "major": [v[0] + 1, 0, 0]}[kind]
    s = ".".join(map(str, v))
    ns = ".".join(map(str, nv))
    lib = r.choice(APPS)
    return {"type": "fill", "label": "Recall", "difficulty": 1 if kind == "patch" else 2,
            "prompt": f"The {lib} library is at {s}. The next release {what}. Its version is ___",
            "answers": [ns, "v" + ns],
            "explanation": f"MAJOR.MINOR.PATCH: a {kind} change. Bump that number and reset the ones after it: {ns}."}


@gen("ops.build.semver")
def caret_allows(r):
    v = _ver(r)
    v[0] = max(1, v[0])
    base = ".".join(map(str, v))
    op = r.choice(["^", "~"])
    cands = [f"{v[0]}.{v[1]}.{v[2] + 3}", f"{v[0]}.{v[1] + 2}.0", f"{v[0] + 1}.0.0", f"{v[0]}.{max(0, v[1] - 1)}.9"]
    ok = [cands[0], cands[1]] if op == "^" else [cands[0]]
    return {"type": "multi", "difficulty": 2,
            "prompt": f"In npm, which of these versions does \"{op}{base}\" allow?",
            "options": cands, "answers": ok,
            "explanation": ("^ allows new minor and patch versions, not a new major."
                            if op == "^" else "~ allows only new patch versions of the same minor.")
            + " Nothing older than the base is allowed."}


@gen("ops.build.make")
def what_rebuilds(r):
    srcs = r.sample(["main", "winch", "gears", "hook", "drum", "brake"], 3)
    prog = r.choice(["crane", "winch", "hoist"])
    mk = f"{prog}: " + " ".join(s + ".o" for s in srcs) + f"\n\tgcc -o {prog} " + " ".join(s + ".o" for s in srcs) \
        + "\n\n%.o: %.c\n\tgcc -c $< -o $@\n"
    files = {"/home/hero/b/Makefile": mk}
    files.update({f"/home/hero/b/{s}.c": f"int {s}(void) {{ return 0; }}\n" for s in srcs})
    fs = build_fs({"cwd": "/home/hero/b", "files": files})
    fs.run("make")
    edited = r.choice(srcs)
    fs.run(f"touch {edited}.c")
    out, _ = fs.run("make")
    rebuilt = [ln for ln in out.split("\n") if ln.startswith("gcc")]
    return {"type": "fill", "label": "Predict", "difficulty": 2,
            "prompt": f"Everything is built. You edit {edited}.c and run make. How many gcc commands run?",
            "code": mk.replace("\t", "    "), "answers": [str(len(rebuilt))],
            "explanation": f"Only {edited}.o is older than its source, and then {prog} is older than {edited}.o: "
                           f"{len(rebuilt)} commands. The other objects are up to date."}


@gen("ops.test.levels")
def which_level(r):
    cases = [
        ("checks that total() adds three numbers correctly, with no database", "Unit test"),
        ("checks the order service really saves to a test Postgres database", "Integration test"),
        ("opens a browser, logs in, buys a crate and sees the receipt", "End-to-end test"),
        ("just checks the freshly deployed app starts and answers /health", "Smoke test"),
        ("re-checks a bug that was fixed last month never comes back", "Regression test"),
    ]
    what, correct = r.choice(cases)
    return mc(r, f"A test {what}. What kind of test is it?", correct, [c[1] for c in cases],
              "Unit: one piece alone. Integration: real pieces together. End-to-end: the whole system as a user. "
              "Smoke: does it start at all? Regression: a fixed bug stays fixed.", difficulty=1)


@gen("ops.build.lockfiles")
def spec_allows(r):
    v = [r.randint(1, 4), r.randint(0, 9), r.randint(0, 5)]
    base = ".".join(map(str, v))
    spec, ok = r.choice([("==", [base]), ("~=", [base, f"{v[0]}.{v[1]}.{v[2] + 4}"]),
                         (">=", [base, f"{v[0]}.{v[1]}.{v[2] + 4}", f"{v[0]}.{v[1] + 1}.0", f"{v[0] + 1}.0.0"])])
    opts = [base, f"{v[0]}.{v[1]}.{v[2] + 4}", f"{v[0]}.{v[1] + 1}.0", f"{v[0] + 1}.0.0", f"{v[0]}.{v[1]}.0-rc1"
            if v[2] == 0 else f"{v[0]}.{v[1]}.{v[2] - 1}"]
    lib = r.choice(["requests", "flask", "pyyaml", "rich", "httpx"])
    return {"type": "multi", "difficulty": 2,
            "prompt": f"requirements.txt says  {lib}{spec}{base}.  Which versions could pip install?",
            "options": opts, "answers": ok,
            "explanation": {"==": "== pins exactly one version: fully reproducible.",
                            "~=": f"~={base} means >={base} and <{v[0]}.{v[1] + 1}: patches only.",
                            ">=": ">= allows anything newer, even a new major version: builds drift."}[spec]}


# ================================================================ Tier 3: containers
@gen("ops.ctr.run")
def port_flag(r):
    inner = r.choice([3000, 5000, 8000, 8080, 9000, 7000])
    outer = r.choice([p for p in (80, 8080, 8888, 9090, 3000, 4000) if p != inner])
    app = r.choice(APPS)
    return {"type": "fill", "label": "Recall", "difficulty": 2,
            "prompt": f"The {app} app listens on port {inner} inside its container. You want http://localhost:{outer} "
                      f"to reach it.  docker run -d -p ___ {app}:1.0",
            "answers": [f"{outer}:{inner}"],
            "explanation": f"-p HOST:CONTAINER, so {outer}:{inner}. The right side must be the port the app really "
                           "listens on."}


@gen("ops.ctr.layers")
def cache_bust(r):
    lines = ["FROM python:3.12-slim", "WORKDIR /app", "COPY requirements.txt .",
             "RUN pip install --no-cache-dir -r requirements.txt", "COPY app.py .", "COPY static/ static/",
             "CMD [\"python\", \"app.py\"]"]
    changed, idx = r.choice([("app.py", 4), ("requirements.txt", 2), ("a file in static/", 5)])
    layered = [k for k, ln in enumerate(lines) if ln.split()[0] in ("FROM", "RUN", "COPY", "WORKDIR")]
    rebuilt = [k for k in layered if k >= idx]
    return {"type": "fill", "label": "Predict", "difficulty": 2,
            "prompt": f"The image was just built. You change {changed} and build again. How many of the steps "
                      "(FROM/WORKDIR/COPY/RUN) are rebuilt rather than taken from the cache?",
            "code": "\n".join(f"{n + 1}  {ln}" for n, ln in enumerate(lines)), "answers": [str(len(rebuilt))],
            "explanation": f"The cache holds until the first changed step (line {idx + 1}); that step and every "
                           f"layer after it rebuild: {len(rebuilt)}."}


@gen("ops.ctr.tags")
def ref_parts(r):
    host = r.choice(["registry.tallow.port", "ghcr.io", "docker.io", "harbor.forge.isles:5000"])
    ns = r.choice(["forge", "assay", "conveyor", "ops"])
    name = r.choice(APPS)
    tag = r.choice(["1.4.0", "2.0.1", "sha-3f9a2c1", "2026-12-15", "rc1"])
    part = r.choice(["registry", "tag", "name"])
    ref = f"{host}/{ns}/{name}:{tag}"
    ans = {"registry": host, "tag": tag, "name": name}[part]
    return {"type": "fill", "label": "Read", "difficulty": 1,
            "prompt": f"In the image reference  {ref}  what is the {part}?", "answers": [ans],
            "explanation": "REGISTRY/NAMESPACE/NAME:TAG. The registry is the first part (it has a dot or a port); "
                           "the tag is after the last colon."}


@gen("ops.ctr.images")
def image_sizes(r):
    pairs = [("python:3.12", "python:3.12-slim"), ("node:22", "node:22-alpine"), ("golang:1.23", "alpine:3.20"),
             ("eclipse-temurin:21-jdk", "eclipse-temurin:21-jre")]
    from .dockersim import BASE_IMAGES
    big, small = r.choice(pairs)
    return mc(r, f"Which base image is smaller: {big} or {small}?", small, [big],
              f"{small} is about {BASE_IMAGES[small][0]} MB; {big} is about {BASE_IMAGES[big][0]} MB. Slim and "
              "alpine variants drop compilers, docs and tools the running app doesn't need.", n=2, difficulty=1)


# ================================================================ Tier 4: CI
@gen("ops.ci.triggers")
def does_it_run(r):
    from .configcheck import load_workflow, triggers
    branch_filter = r.choice([["main"], ["main", "release/*"], None])
    tags = r.choice([None, ["v*"]])
    on = {"push": {}}
    if branch_filter:
        on["push"]["branches"] = branch_filter
    if tags:
        on["push"]["tags"] = tags
    if r.random() < 0.5:
        on["pull_request"] = {"branches": ["main"]}
    import yaml
    text = yaml.safe_dump({"on": on, "jobs": {"t": {"runs-on": "ubuntu-latest", "steps": [{"run": "make"}]}}},
                          sort_keys=False)
    wf = load_workflow(text)
    event = r.choice([("push", "main", None), ("push", "release/2.1", None), ("push", "feature/crane", None),
                      ("push", None, "v1.4.0"), ("pull_request", "main", None)])
    ok = triggers(wf, event[0], event[1], event[2])
    what = (f"a push of the tag {event[2]}" if event[2] else
            f"a push to {event[1]}" if event[0] == "push" else f"a pull request into {event[1]}")
    shown = text.split("jobs:")[0].strip()
    return mc(r, f"Does this workflow run on {what}?\n\n{shown}", "Yes" if ok else "No", ["Yes", "No"],
              "push branches: / tags: filters decide which pushes count; if only tags are listed, branch pushes "
              "don't run it (and vice versa). pull_request needs its own entry.", n=2, difficulty=2, code=shown)


@gen("ops.ci.release")
def canary_math(r):
    from .shipsim import Pipeline, Spec, evaluate
    pct = r.choice([1, 5, 10, 25])
    watch = r.choice([15, 30, 60, 150])
    p = Pipeline.from_dict({"stages": ["checkout", "unit", "build", "push", "deploy_prod"], "strategy": "canary",
                            "canary_percent": pct, "canary_watch": watch, "rollback": "auto"})
    spec = Spec.from_dict({"changes": [{"name": "Cart", "problem": "memory_leak"}], "requirements": {"max_blast": 1}})
    rep = evaluate(spec, p)
    caught = rep.journeys[0].caught_at == "release"
    return mc(r, f"A change has a memory leak that shows after about 2 hours. You release it as a {pct}% canary, "
                 f"watched for {watch} minutes, with automatic rollback. What happens?",
              f"Only the {pct}% canary sees errors, and it rolls back" if caught else
              "The watch ends before the leak shows, so it goes out to everyone",
              [f"Only the {pct}% canary sees errors, and it rolls back",
               "The watch ends before the leak shows, so it goes out to everyone",
               "Nobody is ever affected", "The unit tests catch it"],
              "A canary only protects you if the watch lasts longer than the problem takes to appear (about 120 min "
              "here, plus a few minutes for the alarm).", difficulty=3)
