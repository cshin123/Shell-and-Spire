"""Config craft: write a real config file, checked by its structure, not its exact text.

A `type: config` challenge names the file's kind and a list of rules:

    type: config
    kind: workflow            workflow | dockerfile | compose | gitignore | requirements | pyproject | makefile
                              | k8s | terraform | iam | text
    file: .github/workflows/ci.yml
    starter: |                what the editor starts with
    solution: |               a model answer (the validator checks it passes and the starter fails)
    context: {app.py: "..."}  other files in the folder (for Dockerfiles and compose)
    rules:
      - {rule: triggers, event: pull_request, branch: main}
      - {rule: step, uses: actions/checkout, label: "Checks out the code"}

Every rule becomes one PASS/FAIL line, like the design board. Any layout that
satisfies all of them passes: key order, quoting and comments don't matter.
"""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field

import yaml

from .coderun import Verdict

LANGS = {"makefile": "bash", "workflow": "yaml", "compose": "yaml", "dockerfile": "dockerfile", "gitignore": "text",
         "requirements": "text", "pyproject": "toml", "text": "text", "k8s": "yaml", "terraform": "hcl",
         "iam": "json", "sshd": "text", "fstab": "text"}

SECRET_PATTERNS = [
    (r"AKIA[0-9A-Z]{16}", "an AWS access key"),
    (r"gh[pousr]_[A-Za-z0-9]{20,}", "a GitHub token"),
    (r"(?i)(password|passwd|secret|token|api[_-]?key)\s*[:=]\s*['\"]?(?!\$\{\{)[A-Za-z0-9!@#%^&*_\-]{6,}", "a password or key"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "a private key"),
]


def find_secret(text: str) -> str | None:
    for pat, what in SECRET_PATTERNS:
        m = re.search(pat, text)
        if m:
            return what
    return None


# ---------------------------------------------------------------- GitHub Actions workflows
def load_workflow(text: str) -> dict:
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ValueError("a workflow is a YAML map, with `on:` and `jobs:` at the top")
    if True in data and "on" not in data:  # YAML 1.1 reads a bare `on` as true
        data["on"] = data.pop(True)
    on = data.get("on")
    if on is None:
        raise ValueError("the workflow has no `on:` (what starts it?)")
    if isinstance(on, str):
        on = {on: {}}
    elif isinstance(on, list):
        on = {e: {} for e in on}
    data["on"] = {k: (v or {}) for k, v in on.items()}
    jobs = data.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        raise ValueError("the workflow has no `jobs:`")
    for name, job in jobs.items():
        if not isinstance(job, dict):
            raise ValueError(f"the job `{name}` should be a map with runs-on and steps")
        needs = job.get("needs", [])
        job["needs"] = [needs] if isinstance(needs, str) else list(needs or [])
        steps = job.get("steps")
        if job.get("uses"):
            job["steps"] = []
            continue
        if not isinstance(steps, list) or not steps:
            raise ValueError(f"the job `{name}` has no steps")
        for s in steps:
            if not isinstance(s, dict) or not ("uses" in s or "run" in s):
                raise ValueError(f"every step in `{name}` needs `uses:` or `run:`")
    return data


def _globs_match(pats, value) -> bool:
    if pats is None:
        return True
    pats = [pats] if isinstance(pats, str) else pats
    ok = False
    for p in pats:
        p = str(p)
        neg = p.startswith("!")
        rx = p[1:] if neg else p
        if fnmatch.fnmatch(value, rx.replace("**", "*")):
            ok = not neg
    return ok


def triggers(wf: dict, event: str, branch: str | None = None, tag: str | None = None,
             paths: list | None = None) -> bool:
    """Would this workflow run for the event? (push to a branch or tag, pull_request into a branch,
    schedule, workflow_dispatch, release.)"""
    on = wf["on"]
    if event not in on:
        return False
    cfg = on[event] if isinstance(on[event], dict) else {}
    if event == "push":
        has_b = "branches" in cfg or "branches-ignore" in cfg
        has_t = "tags" in cfg or "tags-ignore" in cfg
        if tag is not None:
            if not has_t and has_b:
                return False
            if "tags" in cfg and not _globs_match(cfg["tags"], tag):
                return False
            if "tags-ignore" in cfg and _globs_match(cfg["tags-ignore"], tag):
                return False
        else:
            if has_t and not has_b:
                return False
            if "branches" in cfg and not _globs_match(cfg["branches"], branch or "main"):
                return False
            if "branches-ignore" in cfg and _globs_match(cfg["branches-ignore"], branch or "main"):
                return False
    if event in ("pull_request", "pull_request_target"):
        if "branches" in cfg and not _globs_match(cfg["branches"], branch or "main"):
            return False
        if "branches-ignore" in cfg and _globs_match(cfg["branches-ignore"], branch or "main"):
            return False
    if paths is not None and "paths" in cfg:
        if not any(_globs_match(cfg["paths"], p) for p in paths):
            return False
    if paths is not None and "paths-ignore" in cfg:
        if all(_globs_match(cfg["paths-ignore"], p) for p in paths):
            return False
    return True


def _steps(wf: dict, job: str | None):
    for name, j in wf["jobs"].items():
        if job and name != job:
            continue
        for k, s in enumerate(j.get("steps") or []):
            yield name, k, s


def _step_matches(s: dict, rule: dict) -> bool:
    if "uses" in rule and not str(s.get("uses", "")).split("@")[0] == rule["uses"]:
        return False
    if "run" in rule and not re.search(rule["run"], str(s.get("run", ""))):
        return False
    for k, v in (rule.get("with") or {}).items():
        got = str((s.get("with") or {}).get(k, ""))
        if not re.fullmatch(str(v), got):
            return False
    return True


def _workflow_rule(wf: dict, text: str, r: dict) -> tuple[bool, str]:
    kind = r["rule"]
    jobs = wf["jobs"]
    if kind == "triggers":
        ok = triggers(wf, r["event"], r.get("branch"), r.get("tag"), r.get("paths"))
        return ok, "" if ok else f"It doesn't run on {r['event']}" + (f" to {r['branch']}" if r.get("branch") else "") \
            + (f" of the tag {r['tag']}" if r.get("tag") else "") + "."
    if kind == "not_triggers":
        ok = not triggers(wf, r["event"], r.get("branch"), r.get("tag"), r.get("paths"))
        return ok, "" if ok else f"It also runs on {r['event']}" + (f" to {r['branch']}" if r.get("branch") else "") \
            + (f" of the tag {r['tag']}" if r.get("tag") else "") + ", and it shouldn't."
    if kind == "schedule":
        crons = [str(x.get("cron", "")) for x in (wf["on"].get("schedule") or []) if isinstance(x, dict)]
        from .shellsys import cron_same
        ok = any(cron_same(c, r["cron"]) for c in crons)
        return ok, "" if ok else f"There's no schedule for {r['cron']}."
    if kind == "job":
        ok = r["name"] in jobs if "name" in r else len(jobs) >= int(r.get("min", 1))
        return ok, "" if ok else f"There's no job called {r.get('name')}."
    if kind == "jobs_min":
        ok = len(jobs) >= int(r["count"])
        return ok, "" if ok else f"It needs at least {r['count']} jobs."
    if kind == "runs_on":
        bad = [n for n, j in jobs.items() if "uses" not in j and not j.get("runs-on")]
        return not bad, "" if not bad else f"The job {bad[0]} has no runs-on."
    if kind == "needs":
        job = jobs.get(r["job"])
        ok = job is not None and all(n in job["needs"] for n in r["needs"])
        return ok, "" if ok else f"{r['job']} should wait for {', '.join(r['needs'])} (needs:)."
    if kind == "parallel":  # these jobs must not wait for each other
        bad = [a for a in r["jobs"] if a in jobs and any(b in jobs[a]["needs"] for b in r["jobs"])]
        return not bad, "" if not bad else f"{bad[0]} waits for another of them: they could run side by side."
    if kind == "step":
        hits = [(j, k) for j, k, s in _steps(wf, r.get("job")) if _step_matches(s, r)]
        return bool(hits), "" if hits else "A step is missing: " + (r.get("label") or str({k: v for k, v in r.items() if k in ("uses", "run")}))
    if kind == "no_step":
        hits = [(j, k) for j, k, s in _steps(wf, r.get("job")) if _step_matches(s, r)]
        return not hits, "" if not hits else "There's a step that shouldn't be there."
    if kind == "order":  # step A comes before step B in the same job
        for name in jobs:
            if r.get("job") and name != r["job"]:
                continue
            a = [k for _, k, s in _steps(wf, name) if _step_matches(s, r["first"])]
            b = [k for _, k, s in _steps(wf, name) if _step_matches(s, r["then"])]
            if a and b and min(a) < min(b):
                return True, ""
        return False, r.get("why", "The steps are in the wrong order.")
    if kind == "matrix":
        for name, j in jobs.items():
            if r.get("job") and name != r["job"]:
                continue
            m = ((j.get("strategy") or {}).get("matrix") or {})
            vals = [str(v) for v in (m.get(r["key"]) or [])]
            if all(str(v) in vals for v in r["values"]):
                uses = "${{ matrix." + r["key"] + " }}"
                if r.get("used", True) and uses.replace(" ", "") not in text.replace(" ", ""):
                    return False, f"The matrix has {r['key']}, but no step uses ${{{{ matrix.{r['key']} }}}}."
                return True, ""
        return False, f"There's no matrix over {r['key']} with {', '.join(map(str, r['values']))}."
    if kind == "cache":
        for _, _, s in _steps(wf, r.get("job")):
            u = str(s.get("uses", ""))
            if u.startswith("actions/cache") or (u.startswith("actions/setup-") and (s.get("with") or {}).get("cache")):
                return True, ""
        return False, "Nothing caches the dependencies (actions/cache, or cache: on the setup step)."
    if kind == "secret":
        ok = re.search(r"\$\{\{\s*secrets\." + re.escape(r["name"]) + r"\s*\}\}", text) is not None
        return ok, "" if ok else f"The secret {r['name']} should come from ${{{{ secrets.{r['name']} }}}}."
    if kind == "no_plaintext_secrets":
        what = find_secret(text)
        return what is None, "" if what is None else f"The file contains {what} in plain text: anyone who can read the repo can use it."
    if kind == "pinned_actions":
        bad = [str(s.get("uses")) for _, _, s in _steps(wf, None) if s.get("uses") and "@" not in str(s["uses"])]
        return not bad, "" if not bad else f"{bad[0]} has no version (@v4 or a commit SHA)."
    if kind == "job_if":
        job = jobs.get(r["job"])
        cond = str((job or {}).get("if", ""))
        ok = job is not None and re.search(r["pattern"], cond) is not None
        return ok, "" if ok else f"{r['job']} should only run when {r.get('when', r['pattern'])} (if:)."
    if kind == "permissions":
        perms = wf.get("permissions")
        if not isinstance(perms, dict):
            return False, "Set the workflow's permissions: (least privilege)."
        for k, v in (r.get("want") or {}).items():
            if str(perms.get(k)) != str(v):
                return False, f"permissions: {k} should be {v}."
        return True, ""
    if kind == "timeout":
        bad = [n for n, j in jobs.items() if "uses" not in j and not j.get("timeout-minutes")]
        return not bad, "" if not bad else f"{bad[0]} has no timeout-minutes: a hung job burns runner time."
    if kind == "env":
        found = any(str((j.get("env") or {}).get(r["name"], "")) or str((s.get("env") or {}).get(r["name"], ""))
                    for n, j in jobs.items() for s in (j.get("steps") or [])) or r["name"] in (wf.get("env") or {})
        return found, "" if found else f"Nothing sets the environment variable {r['name']}."
    if kind == "services":
        job = jobs.get(r["job"]) or {}
        ok = r["service"] in (job.get("services") or {})
        return ok, "" if ok else f"{r['job']} needs a {r['service']} service container (services:)."
    if kind == "concurrency":
        ok = "concurrency" in wf or any("concurrency" in j for j in jobs.values())
        return ok, "" if ok else "Add concurrency: so a new run cancels the old one."
    return _text_rule(text, r)


# ---------------------------------------------------------------- Dockerfiles and compose
def _dockerfile_rule(text: str, context: dict, r: dict, cache: dict) -> tuple[bool, str]:
    from .shell import FileSystem
    from .shellcore import ShellError

    def build(files, fs=None):
        fs = fs or FileSystem()
        return fs, fs.docker_build(text, files, "app:check")

    kind = r["rule"]
    if "built" not in cache:
        try:
            cache["fs"], cache["built"] = build(context)
            cache["error"] = None
        except ShellError as e:
            cache["fs"], cache["built"], cache["error"] = None, None, str(e).strip().split("\n")[-1]
    if cache["error"]:
        return False, "The build fails: " + cache["error"]
    img = cache["built"].image
    if kind == "builds":
        return True, ""
    if kind == "max_mb":
        ok = img.size <= float(r["mb"])
        return ok, "" if ok else f"The image is {img.size:.0f} MB: it should be under {r['mb']} MB."
    if kind == "non_root":
        ok = img.user not in ("root", "0", "")
        return ok, "" if ok else "The container would run as root: add a USER (and create that user)."
    if kind == "user_exists":
        ok = img.user in ("root", "nonroot") or f"{img.user}:" in img.files.get("/etc/passwd", "") or "nonroot" in img.base
        return ok, "" if ok else f"USER {img.user}, but nothing creates that user (useradd / adduser)."
    if kind == "stages":
        ok = img.stages >= int(r["min"])
        return ok, "" if ok else f"It should be a multi-stage build ({r['min']} FROMs, copying the result across)."
    if kind == "base":
        ok = img.base.startswith(str(r["prefix"]))
        return ok, "" if ok else f"The final image is built FROM {img.base}: use {r['prefix']}..."
    if kind == "pinned_base":
        froms = re.findall(r"(?im)^\s*FROM\s+(\S+)", text)
        stage_names = {n.lower() for n in re.findall(r"(?im)^\s*FROM\s+\S+\s+AS\s+(\S+)", text)}

        def unpinned(f):
            if f.lower() == "scratch" or f.lower() in stage_names or "@sha256:" in f:
                return False
            last = f.split("/")[-1]
            return ":" not in last or last.endswith(":latest")
        bad = [f for f in froms if unpinned(f)]
        return not bad, "" if not bad else f"FROM {bad[0]} isn't pinned to a version: the image can change under you."
    if kind == "files":
        missing = [p for p in r["paths"] if p not in img.files]
        return not missing, "" if not missing else f"{missing[0]} isn't in the final image."
    if kind == "no_files":
        bad = [p for p in r["paths"] if p in img.files or any(f.startswith(p.rstrip("/") + "/") for f in img.files)]
        return not bad, "" if not bad else f"{bad[0]} ends up in the image, and it shouldn't."
    if kind == "exposes":
        ok = int(r["port"]) in img.exposed
        return ok, "" if ok else f"The image should EXPOSE {r['port']}."
    if kind == "env":
        ok = img.env.get(r["name"]) == str(r["value"])
        return ok, "" if ok else f"The image should set ENV {r['name']}={r['value']}."
    if kind == "healthcheck":
        return img.healthcheck, "" if img.healthcheck else "There's no HEALTHCHECK."
    if kind == "packages":
        missing = [p for p in r["names"] if p not in img.packages]
        return not missing, "" if not missing else f"{missing[0]} isn't installed in the image."
    if kind == "cache_friendly":  # change a source file: the dependency install must come from the cache
        fs = cache["fs"]
        changed = dict(context)
        changed[r["change"]] = changed.get(r["change"], "") + "\n# an edit\n"
        try:
            b2 = fs.docker_build(text, changed, "app:check")
        except ShellError as e:
            return False, "The second build fails: " + str(e).split("\n")[-1]
        install = [ln for ln in b2.lines if re.search(r"RUN .*(install|ci\b|download|go mod|mvn)", ln)]
        ok = bool(install) and all(ln.lstrip(" =>").startswith("CACHED") for ln in install)
        return ok, "" if ok else (f"After editing {r['change']}, the dependencies install again from scratch: "
                                  "copy the dependency file and install BEFORE copying the rest.")
    if kind == "runs":
        fs = cache["fs"]
        try:
            c = fs._new_container(img, "app:check", "check", [], dict(r.get("env") or {}),
                                  {int(r.get("host", r["port"])): int(r["port"])}, {})
        except ShellError as e:
            return False, str(e)
        if c.status != "running":
            return False, "The container exits straight away: " + (c.logs[-1] if c.logs else f"exit {c.exit_code}")
        if c.listens != int(r["port"]):
            return False, f"The app inside listens on {c.listens}, not {r['port']}."
        if r.get("responds") and r["responds"] not in c.response:
            return False, "The app answers, but not with the right page."
        return True, ""
    if kind == "order":  # instruction matching `first` comes before `then`
        lines = [ln.strip() for ln in text.split("\n") if ln.strip() and not ln.strip().startswith("#")]
        a = [k for k, ln in enumerate(lines) if re.search(r["first"], ln, re.I)]
        b = [k for k, ln in enumerate(lines) if re.search(r["then"], ln, re.I)]
        ok = bool(a and b) and min(a) < max(b) and min(a) < min(b)
        return ok, "" if ok else r.get("why", "Those instructions are in the wrong order.")
    if kind == "no_plaintext_secrets":
        what = find_secret(text)
        return what is None, "" if what is None else f"The Dockerfile bakes in {what}: it stays in the image's layers forever."
    if kind == "cmd":
        cmd = " ".join(img.entrypoint + img.cmd)
        ok = re.search(r["pattern"], cmd) is not None
        exec_form = bool(re.search(r"(?im)^\s*(CMD|ENTRYPOINT)\s*\[", text))
        if ok and r.get("exec_form") and not exec_form:
            return False, "Use the exec form: CMD [\"python\", \"app.py\"] (so signals reach your app)."
        return ok, "" if ok else f"The command should run {r.get('label', r['pattern'])}."
    return _text_rule(text, r)


def _compose_rule(text: str, context: dict, r: dict, cache: dict) -> tuple[bool, str]:
    from .shell import build_fs
    from .shellcore import ShellError
    kind = r["rule"]
    if "data" not in cache:
        try:
            cache["data"] = yaml.safe_load(text) or {}
        except yaml.YAMLError as e:
            cache["data"] = None
            cache["error"] = f"the YAML doesn't parse: {str(e).splitlines()[0]}"
    if cache.get("data") is None:
        return False, "The file isn't valid: " + cache["error"]
    data = cache["data"]
    services = data.get("services") if isinstance(data, dict) else None
    if not isinstance(services, dict):
        return False, "There's no services: map at the top."
    if kind == "service":
        ok = r["name"] in services
        return ok, "" if ok else f"There's no service called {r['name']}."
    if kind == "depends":
        dep = (services.get(r["service"]) or {}).get("depends_on") or []
        ok = r["on"] in (dep if isinstance(dep, list) else list(dep))
        return ok, "" if ok else f"{r['service']} should start after {r['on']} (depends_on)."
    if kind == "named_volume":
        vols = [str(v) for v in ((services.get(r["service"]) or {}).get("volumes") or [])]
        ok = any(v.split(":")[0] and not v.startswith((".", "/")) and v.split(":", 1)[-1].startswith(r["path"])
                 for v in vols) and isinstance(data.get("volumes"), dict)
        return ok, "" if ok else (f"{r['service']} should keep {r['path']} in a named volume (and list it under "
                                  "the top-level volumes:).")
    if kind == "no_plaintext_secrets":
        what = find_secret(text)
        return what is None, "" if what is None else f"The file contains {what}: use an env_file or secrets."
    if kind == "up":
        if "fs" not in cache:
            files = {f"/home/hero/inn/{p}": v for p, v in context.items()}
            files["/home/hero/inn/compose.yaml"] = text
            fs = build_fs({"cwd": "/home/hero/inn", "files": files})
            out, ok = fs.run("docker compose up -d")
            cache["fs"], cache["up"] = fs, (ok, out)
        ok, out = cache["up"]
        if not ok:
            return False, "docker compose up fails: " + out.strip().split("\n")[-1]
        fs = cache["fs"]
        for svc in r.get("running", []):
            c = next((c for c in fs.docker.containers.values() if c.service == svc), None)
            if c is None or c.status != "running":
                return False, f"{svc} doesn't stay up: " + ((c.logs[-1] if c and c.logs else "") or "it exited")
        for port, want in (r.get("serves") or {}).items():
            res = fs.cmd_curl([f"localhost:{port}"])
            body = res if isinstance(res, str) else res.text
            if want not in body:
                return False, f"curl localhost:{port} doesn't reach the app (check ports: HOST:CONTAINER)."
        return True, ""
    return _text_rule(text, r)


# ---------------------------------------------------------------- Makefiles
def _make_fs(text: str, context: dict):
    from .shell import build_fs
    files = {f"/home/hero/build/{p}": v for p, v in context.items()}
    files["/home/hero/build/Makefile"] = text.replace("\n    ", "\n\t")
    return build_fs({"cwd": "/home/hero/build", "files": files})


def _makefile_rule(text: str, context: dict, r: dict) -> tuple[bool, str]:
    kind = r["rule"]
    if kind == "make":  # run make TARGET in a fresh folder
        fs = _make_fs(text, context)
        out, ok = fs.run("make " + r.get("target", ""))
        if not ok:
            return False, "make fails: " + (out.strip().split("\n")[-1] if out.strip() else "no output")
        for f in r.get("creates", []):
            if fs.get(f) is None:
                return False, f"After make {r.get('target', '')}, there's no {f}."
        for want in r.get("output", []):
            if want not in out:
                return False, f"make {r.get('target', '')} should show {want!r}."
        return True, ""
    if kind == "incremental":  # build, edit one file, build again: only what depends on it is rebuilt
        fs = _make_fs(text, context)
        out, ok = fs.run("make " + r.get("target", ""))
        if not ok:
            return False, "The first make fails: " + out.strip().split("\n")[-1]
        out2, _ = fs.run("make " + r.get("target", ""))
        if "up to date" not in out2 and "Nothing to be done" not in out2:
            return False, "Running make twice rebuilds everything again: each target should be a real file it creates."
        fs.run(f"touch {r['touch']}")
        out3, ok = fs.run("make " + r.get("target", ""))
        for f in r.get("rebuilds", []):
            if f not in out3:
                return False, f"After editing {r['touch']}, {f} wasn't rebuilt: list {r['touch']} as its prerequisite."
        for f in r.get("keeps", []):
            if re.search(r"(-o|>)\s*" + re.escape(f) + r"\b", out3):
                return False, f"After editing {r['touch']}, {f} was rebuilt too, though it doesn't depend on it."
        return True, ""
    if kind == "phony":
        m = re.search(r"(?m)^\.PHONY\s*:(.*)$", text)
        names = m.group(1).split() if m else []
        missing = [n for n in r["names"] if n not in names]
        return not missing, "" if not missing else f"{missing[0]} isn't a file: list it under .PHONY."
    return _text_rule(text, r)


# ---------------------------------------------------------------- small files
def _gitignore_rule(text: str, r: dict) -> tuple[bool, str]:
    from .gitsim import is_ignored, parse_ignore
    rules = parse_ignore(text)
    kind = r["rule"]
    if kind == "ignored":
        bad = [p for p in r["paths"] if not is_ignored(rules, p.rstrip("/"), p.endswith("/"))]
        return not bad, "" if not bad else f"{bad[0]} would still be committed."
    if kind == "not_ignored":
        bad = [p for p in r["paths"] if is_ignored(rules, p.rstrip("/"), p.endswith("/"))]
        return not bad, "" if not bad else f"{bad[0]} would be ignored, and it's needed."
    return _text_rule(text, r)


def _req_lines(text: str):
    for ln in text.split("\n"):
        ln = ln.split("#")[0].strip()
        if ln and not ln.startswith("-"):
            m = re.match(r"([A-Za-z0-9_.\-\[\]]+)\s*(.*)", ln)
            if m:
                yield m.group(1).split("[")[0].lower(), m.group(2).strip()


def _requirements_rule(text: str, r: dict) -> tuple[bool, str]:
    kind = r["rule"]
    reqs = dict(_req_lines(text))
    if kind == "has":
        missing = [p for p in r["names"] if p.lower() not in reqs]
        return not missing, "" if not missing else f"{missing[0]} is missing."
    if kind == "lacks":
        bad = [p for p in r["names"] if p.lower() in reqs]
        return not bad, "" if not bad else f"{bad[0]} shouldn't be here ({r.get('why', 'it is not a runtime dependency')})."
    if kind == "pinned":
        bad = [n for n, spec in reqs.items() if not re.fullmatch(r"==\s*[\w.]+", spec)]
        return not bad, "" if not bad else f"{bad[0]} isn't pinned to one exact version (==)."
    if kind == "version":
        spec = reqs.get(r["name"].lower(), "")
        ok = re.fullmatch(r["pattern"], spec.replace(" ", "")) is not None
        return ok, "" if ok else f"{r['name']}'s version spec should be {r.get('label', r['pattern'])}."
    return _text_rule(text, r)


def _pyproject_rule(text: str, r: dict) -> tuple[bool, str]:
    import tomllib
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        return False, f"The TOML doesn't parse: {e}"
    kind = r["rule"]
    if kind == "key":
        v = data
        for part in r["path"].split("."):
            if not isinstance(v, dict) or part not in v:
                return False, f"There's no {r['path']}."
            v = v[part]
        if "equals" in r and str(v) != str(r["equals"]):
            return False, f"{r['path']} should be {r['equals']}."
        if "pattern" in r and not re.fullmatch(r["pattern"], str(v)):
            return False, f"{r['path']} should look like {r.get('label', r['pattern'])}."
        return True, ""
    if kind == "dependency":
        group = r.get("group")
        deps = (data.get("project", {}).get("optional-dependencies", {}).get(group, []) if group
                else data.get("project", {}).get("dependencies", []))
        names = {re.split(r"[\s=<>~!\[;]", str(d))[0].lower(): str(d) for d in deps}
        if r["name"].lower() not in names:
            return False, f"{r['name']} isn't in {'the ' + group + ' extras' if group else 'project.dependencies'}."
        if r.get("pattern") and not re.search(r["pattern"], names[r["name"].lower()]):
            return False, f"{r['name']}'s version should be {r.get('label', r['pattern'])}."
        return True, ""
    if kind == "not_dependency":
        deps = data.get("project", {}).get("dependencies", [])
        bad = [d for d in deps if re.split(r"[\s=<>~!\[;]", str(d))[0].lower() == r["name"].lower()]
        return not bad, "" if not bad else f"{r['name']} is only for development: put it in the dev extras, not the app's dependencies."
    return _text_rule(text, r)


# ---------------------------------------------------------------- Kubernetes manifests
def _kube(text: str, context: dict, cache: dict):
    """Apply the context's manifests, then the player's, to a fresh simulated cluster (once per judge)."""
    if "kube" in cache:
        return cache["kube"]
    from .kubesim import IMAGES, Cluster, load_manifests
    from .shellcore import ShellError
    cl = Cluster("hive", {**IMAGES, **(context.get("images") or {})})
    for ns in context.get("namespaces") or []:
        cl.namespaces.setdefault(ns, 0)
    err = None
    try:
        for name, body in sorted((context.get("manifests") or {}).items()):
            for m in load_manifests(body):
                cl.apply(m)
        docs = load_manifests(text)
        if not docs:
            raise ShellError("error: no objects passed to apply", 1)
        for m in docs:
            cl.apply(m)
        for name, load in (context.get("load") or {}).items():
            cl.load[("Deployment", "default", name)] = int(load)
        cl.settle()
    except ShellError as e:
        err = str(e.args[0] if e.args else e).split("\n")[0]
    cache["kube"] = (cl, err)
    return cache["kube"]


def _container(cl, name: str):
    d = cl.get("Deployment", "default", name)
    if d is None:
        return None, None
    return d, d["spec"]["template"]["spec"]["containers"][0]


def _kube_rule(text: str, context: dict, r: dict, cache: dict) -> tuple[bool, str]:
    cl, err = _kube(text, context, cache)
    kind = r["rule"]
    if err:
        return False, "kubectl apply fails: " + err
    if kind == "applies":
        return True, ""
    if kind == "no_plaintext_secrets":
        what = find_secret(text)
        if what is None:
            for m in cl.of_kind("Deployment", None):
                for c in m["spec"]["template"]["spec"]["containers"]:
                    for e in c.get("env") or []:
                        if "value" in e and re.search(r"(?i)pass|secret|token|api_?key", e["name"]):
                            what = f"{e['name']} as a plain value"
        return what is None, "" if what is None else f"The manifest holds {what}: put it in a Secret and use secretKeyRef."
    if kind == "image_pinned":
        for m in cl.of_kind("Deployment", None):
            for c in m["spec"]["template"]["spec"]["containers"]:
                img = str(c.get("image"))
                if ":" not in img.split("/")[-1] or img.endswith(":latest"):
                    return False, f"{img} isn't pinned: name a version tag."
        return True, ""
    if kind == "kind":
        ok = cl.get(r["kind"], r.get("ns", "default"), r["name"]) is not None
        return ok, "" if ok else f"There's no {r['kind']} named {r['name']}."
    if kind in ("ready", "probe", "resources", "replicas", "env", "non_root", "strategy", "image"):
        d, c = _container(cl, r["deployment"])
        if d is None:
            return False, f"There's no Deployment named {r['deployment']}."
        if kind == "ready":
            pods = [p for p in cl.pods.values() if p["owner"] == ("Deployment", "default", r["deployment"])]
            want = cl.replicas(d) if "n" not in r else int(r["n"])
            ready = sum(p["state"].ready and bool(p["node"]) for p in pods)
            if ready >= want and ready > 0:
                return True, ""
            bad = next((p for p in pods if not (p["state"].ready and p["node"])), None)
            if bad is None:
                return False, f"Only {ready} of {want} pods are ready."
            st = bad["state"]
            ev = next((m for t, rr, m in reversed(st.events) if t == "Warning"), "")
            status = st.status if bad["node"] else "Pending"
            return False, f"{ready}/{want} ready: a pod is {status}" + (f" ({ev})" if ev else "") + "."
        if kind == "probe":
            p = c.get(r["type"] + "Probe")
            if not p:
                return False, f"{r['deployment']} has no {r['type']} probe."
            if "path" in r and ((p.get("httpGet") or {}).get("path")) != r["path"]:
                return False, f"The {r['type']} probe should check {r['path']}."
            return True, ""
        if kind == "resources":
            res = c.get("resources") or {}
            for part in ("requests", "limits"):
                if r.get(part, True) and not (res.get(part) or {}).get("cpu") and part == "requests":
                    return False, "Set a CPU request (the scheduler and the autoscaler both need it)."
                if r.get(part, True) and not (res.get(part) or {}).get("memory"):
                    return False, f"Set a memory {part[:-1]}."
            return True, ""
        if kind == "image":
            ok = c.get("image") == r["image"]
            return ok, "" if ok else f"{r['deployment']} runs {c.get('image')}, not {r['image']}."
        if kind == "replicas":
            n = cl.replicas(d)
            return n == int(r["n"]), "" if n == int(r["n"]) else f"{r['deployment']} runs {n} replicas, not {r['n']}."
        if kind == "env":
            env, missing = cl.pod_env("default", c)
            if missing:
                return False, missing
            if r["var"] not in env:
                return False, f"The pods don't get {r['var']}."
            if "value" in r and env[r["var"]] != str(r["value"]):
                return False, f"{r['var']} is {env[r['var']]!r}, not {r['value']!r}."
            if "from" in r:
                src = [e for e in c.get("env") or [] if e.get("name") == r["var"]]
                key = {"secret": "secretKeyRef", "configMap": "configMapKeyRef"}[r["from"]]
                frm = {"secret": "secretRef", "configMap": "configMapRef"}[r["from"]]
                ok = (src and key in (src[0].get("valueFrom") or {})) or (not src and any(frm in x for x in c.get("envFrom") or []))
                if not ok:
                    return False, f"{r['var']} should come from a {r['from']}."
            return True, ""
        if kind == "non_root":
            pod_sc = d["spec"]["template"]["spec"].get("securityContext") or {}
            sc = {**pod_sc, **(c.get("securityContext") or {})}
            ok = sc.get("runAsNonRoot") is True or int(sc.get("runAsUser", 0) or 0) > 0
            return ok, "" if ok else "Set securityContext: runAsNonRoot: true (and a runAsUser)."
        if kind == "strategy":
            st = d["spec"].get("strategy") or {}
            if "type" in r and st.get("type", "RollingUpdate") != r["type"]:
                return False, f"The strategy should be {r['type']}."
            if "max_unavailable" in r and str((st.get("rollingUpdate") or {}).get("maxUnavailable", "25%")) != str(r["max_unavailable"]):
                return False, f"maxUnavailable should be {r['max_unavailable']}."
            return True, ""
    if kind in ("endpoints", "serves"):
        svc = cl.get("Service", "default", r["service"])
        if svc is None:
            return False, f"There's no Service named {r['service']}."
        if kind == "endpoints":
            n = len(cl.endpoints(svc))
            want = int(r.get("min", 1))
            if n >= want:
                return True, ""
            from .kubesim import match_labels
            sel = (svc.get("spec") or {}).get("selector")
            matched = [p for p in cl.pods.values() if match_labels(sel, p["labels"])]
            if not matched:
                return False, f"The service's selector {sel} matches no pods: check it against the pods' labels."
            if n == 0:
                return False, f"{len(matched)} pod(s) match the selector, but none is ready."
            return False, f"Only {n} endpoints (needs {want})."
        status, body = cl.request(svc, r.get("port"), r.get("path", "/"))
        ok = status == 200 and str(r.get("contains", "")) in body
        return ok, "" if ok else f"A request through the service gets: {body if status == 0 else str(status) + ' ' + body}"
    if kind == "hpa":
        h = next((x for x in cl.of_kind("HorizontalPodAutoscaler", None)
                  if (x["spec"].get("scaleTargetRef") or {}).get("name") == r["target"]), None)
        if h is None:
            return False, f"No autoscaler targets {r['target']}."
        sp = h["spec"]
        for k, key in (("min", "minReplicas"), ("max", "maxReplicas")):
            if k in r and int(sp.get(key, 1)) != int(r[k]):
                return False, f"{key} should be {r[k]}."
        if "cpu" in r and cl.hpa_target(h) != int(r["cpu"]):
            return False, f"It should aim for {r['cpu']}% CPU."
        d = cl.get("Deployment", "default", r["target"])
        if d is not None and cl.hpa_desired(h, d) is None:
            return False, "The autoscaler can't measure CPU: the pods have no CPU request."
        return True, ""
    if kind == "ingress":
        for ing in cl.of_kind("Ingress", None):
            for rule in ing["spec"].get("rules") or []:
                if rule.get("host") != r["host"]:
                    continue
                for p in ((rule.get("http") or {}).get("paths") or []):
                    be = ((p.get("backend") or {}).get("service") or {})
                    if be.get("name") == r["service"] and (r.get("path") is None or p.get("path") == r["path"]):
                        return True, ""
        return False, f"No ingress rule sends {r['host']}{r.get('path', '')} to {r['service']}."
    return False, f"(unknown rule {kind})"


# ---------------------------------------------------------------- Terraform
def _terraform(text: str, context: dict, cache: dict):
    if "tf" in cache:
        return cache["tf"]
    from .shell import build_fs
    from .tfsim import TFError
    d = "/home/hero/infra"
    files = {f"{d}/{k}": v for k, v in (context.get("files") or {}).items()}
    out = None
    try:
        if context.get("applied"):
            fs = build_fs({"files": {**files, f"{d}/main.tf": context["applied"]}, "cwd": d,
                           "tf": {"dir": d, "apply": True, "vars": context.get("vars") or {}}})
        else:
            fs = build_fs({"files": {**files, f"{d}/main.tf": "\n"}, "cwd": d, "tf": {"dir": d}})
        fs._write(f"{d}/main.tf", text)
        fs._tf_init(d)
        opts = {"var": [f"{k}={v}" for k, v in (context.get("vars") or {}).items()]}
        changes, drift, cfg, ws = fs.tf_plan(d, opts)
        out = (fs, changes, cfg, None)
    except TFError as e:
        out = (None, [], None, f"{e.title}" + (f" ({e.where})" if e.where else "") + (f": {e.detail.splitlines()[0]}" if e.detail else ""))
    cache["tf"] = out
    return out


def _tf_rule(text: str, context: dict, r: dict, cache: dict) -> tuple[bool, str]:
    from .tfsim import Unknown, counts, parse_hcl
    kind = r["rule"]
    if kind == "no_secrets":
        what = find_secret(text)
        if what is None:
            m = re.search(r'(?m)^\s*(password|secret|token)\s*=\s*"[^"$]+"', text)
            what = f"a literal {m.group(1)}" if m else None
        return what is None, "" if what is None else f"The configuration holds {what}: use a sensitive variable."
    fs, changes, cfg, err = _terraform(text, context, cache)
    if err:
        return False, "terraform plan fails: " + err
    if kind == "valid":
        return True, ""
    by = {c.address: c for c in changes}
    if kind == "plan":
        add, chg, dst = counts(changes)
        want = (int(r.get("add", add)), int(r.get("change", chg)), int(r.get("destroy", dst)))
        ok = (add, chg, dst) == want
        return ok, "" if ok else f"The plan is {add} to add, {chg} to change, {dst} to destroy."
    if kind == "no_replace":
        c = by.get(r["address"])
        if c is None:
            return False, f"{r['address']} isn't in the plan at all."
        ok = c.action not in ("replace", "delete")
        return ok, "" if ok else (f"{r['address']} would be destroyed" + (" and recreated" if c.action == "replace" else "")
                                  + (f" (because of {', '.join(c.forces)})" if c.forces else "") + ".")
    if kind == "resource":
        c = by.get(r["address"])
        if c is None or c.action == "delete":
            return False, f"There's no {r['address']}."
        for k, v in (r.get("attrs") or {}).items():
            got = (c.after or {}).get(k)
            if isinstance(got, Unknown) or got != v and not (isinstance(v, (int, float)) and got == v):
                return False, f"{r['address']}.{k} is {got!r}, not {v!r}."
        return True, ""
    blocks = [b for f in [text] for b in parse_hcl(f)]
    if kind == "uses_var":
        b = next((b for b in blocks if b.type == "resource" and ".".join(b.labels) == r["address"]), None)
        if b is None or r["attr"] not in b.attrs:
            return False, f"{r['address']} doesn't set {r['attr']}."
        found = f"var.{r['var']}" in _expr_refs(b.attrs[r["attr"]])
        return found, "" if found else f"{r['address']}.{r['attr']} should come from var.{r['var']}."
    if kind == "variable":
        b = next((b for b in blocks if b.type == "variable" and b.labels == [r["name"]]), None)
        if b is None:
            return False, f'There\'s no variable "{r["name"]}".'
        if r.get("no_default") and "default" in b.attrs:
            return False, f'var.{r["name"]} shouldn\'t have a default (it must be given, every time).'
        if r.get("sensitive") and not (b.attrs.get("sensitive") == ("lit", True)):
            return False, f'var.{r["name"]} should be marked sensitive = true.'
        if r.get("validation") and not b.sub("validation"):
            return False, f'var.{r["name"]} should have a validation block.'
        return True, ""
    if kind == "output":
        ok = any(b.type == "output" and b.labels == [r["name"]] for b in blocks)
        return ok, "" if ok else f'There\'s no output "{r["name"]}".'
    if kind == "count":
        n = sum(1 for a, c in by.items() if c.type == r["type"] and c.action != "delete")
        return n == int(r["n"]), "" if n == int(r["n"]) else f"The plan has {n} {r['type']} instance(s), not {r['n']}."
    if kind == "module":
        b = next((b for b in blocks if b.type == "module" and b.labels == [r["name"]]), None)
        if b is None:
            return False, f'There\'s no module "{r["name"]}".'
        if "source" in r and b.attrs.get("source", ("tmpl", [""]))[1] != [r["source"]]:
            return False, f'module.{r["name"]} should use source = "{r["source"]}".'
        return True, ""
    if kind == "prevent_destroy":
        b = next((b for b in blocks if b.type == "resource" and ".".join(b.labels) == r["address"]), None)
        ok = b is not None and any(l.attrs.get("prevent_destroy") == ("lit", True) for l in b.sub("lifecycle"))
        return ok, "" if ok else f"{r['address']} should have lifecycle {{ prevent_destroy = true }}."
    if kind == "tags":
        for a, c in by.items():
            if c.type == r["type"] and c.action != "delete":
                tags = (c.after or {}).get("tags") or {}
                missing = [k for k in r["keys"] if k not in tags]
                if missing:
                    return False, f"{a} has no {missing[0]} tag."
        return True, ""
    if kind == "private_buckets":
        bad = [a for a, c in by.items() if c.type == "isles_bucket" and (c.after or {}).get("public") is True]
        return not bad, "" if not bad else f"{bad[0]} is public."
    return False, f"(unknown rule {kind})"


def _expr_refs(e) -> set:
    out = set()

    def walk(x, path=""):
        if isinstance(x, tuple):
            if x[0] == "attr" and x[1][0] == "ref":
                out.add(f"{x[1][1]}.{x[2]}")
            for y in x[1:]:
                walk(y)
        elif isinstance(x, list):
            for y in x:
                walk(y)
    walk(e)
    return out


# ---------------------------------------------------------------- IAM-style policies
def policy_allows(policy: dict, action: str, resource: str) -> bool:
    allowed = False
    for st in policy.get("Statement") or []:
        acts = st.get("Action") or []
        res = st.get("Resource") or []
        acts = [acts] if isinstance(acts, str) else acts
        res = [res] if isinstance(res, str) else res
        hit = any(fnmatch.fnmatchcase(action.lower(), a.lower()) for a in acts) and \
            any(fnmatch.fnmatchcase(resource, x) for x in res)
        if hit and st.get("Effect") == "Deny":
            return False
        if hit and st.get("Effect") == "Allow":
            allowed = True
    return allowed


def _iam_rule(text: str, r: dict) -> tuple[bool, str]:
    import json
    try:
        pol = json.loads(text)
        if not isinstance(pol.get("Statement"), list):
            raise ValueError("a policy needs a Statement list")
    except (ValueError, AttributeError) as e:
        return False, f"The policy isn't valid JSON with a Statement list ({str(e).splitlines()[0]})."
    kind = r["rule"]
    if kind == "valid":
        return True, ""
    if kind == "allows":
        ok = policy_allows(pol, r["action"], r["resource"])
        return ok, "" if ok else f"It doesn't allow {r['action']} on {r['resource']}."
    if kind == "denies":
        ok = not policy_allows(pol, r["action"], r["resource"])
        return ok, "" if ok else f"It allows {r['action']} on {r['resource']}, which it shouldn't."
    if kind == "no_wildcard_actions":
        for st in pol["Statement"]:
            acts = st.get("Action") or []
            for a in [acts] if isinstance(acts, str) else acts:
                if st.get("Effect") == "Allow" and (a == "*" or a.endswith(":*")):
                    return False, f'"{a}" allows every action: list only the ones needed.'
        return True, ""
    if kind == "no_wildcard_resources":
        for st in pol["Statement"]:
            res = st.get("Resource") or []
            if st.get("Effect") == "Allow" and "*" in ([res] if isinstance(res, str) else res):
                return False, 'A Resource of "*" covers everything in the account: name the resources.'
        return True, ""
    return False, f"(unknown rule {kind})"


def _text_rule(text: str, r: dict) -> tuple[bool, str]:
    kind = r["rule"]
    if kind == "contains":
        ok = re.search(r["pattern"], text, re.M) is not None
        return ok, "" if ok else r.get("why", f"Missing: {r.get('label', r['pattern'])}.")
    if kind == "lacks":
        ok = re.search(r["pattern"], text, re.M) is None
        return ok, "" if ok else r.get("why", f"Shouldn't contain: {r.get('label', r['pattern'])}.")
    if kind == "no_plaintext_secrets":
        what = find_secret(text)
        return what is None, "" if what is None else f"The file contains {what} in plain text."
    raise ValueError(f"unknown rule {kind!r}")


# ---------------------------------------------------------------- sshd_config and fstab
def _sshd_rule(text: str, r: dict) -> tuple[bool, str]:
    """sshd reads top to bottom and the FIRST value of a keyword wins."""
    from .shellstore import sshd_effective
    eff, errors = sshd_effective(text)
    kind = r["rule"]
    if kind == "valid":
        return (not errors), (errors[0] if errors else "")
    if kind == "setting":
        got = eff.get(r["key"].lower())
        want = [str(v).lower() for v in (r["value"] if isinstance(r["value"], list) else [r["value"]])]
        if got is not None and got.lower() in want:
            return True, ""
        if got is None:
            return False, f"{r['key']} isn't set, so sshd uses its default."
        return False, f"sshd would use {r['key']} {got} (the first {r['key']} line wins)."
    if kind == "allows_users":
        got = eff.get("allowusers", "").split()
        missing = [u for u in r["users"] if u not in got]
        extra = [u for u in got if u not in r["users"]] if r.get("only") else []
        if missing:
            return False, f"AllowUsers doesn't include {', '.join(missing)}."
        return (not extra), (f"AllowUsers also lets in {', '.join(extra)}." if extra else "")
    return _text_rule(text, r)


def _fstab_rule(text: str, ctx: dict, r: dict) -> tuple[bool, str]:
    entries = []
    for n, line in enumerate(text.splitlines(), 1):
        f = line.split("#")[0].split()
        if f:
            entries.append((n, f))
    kind = r["rule"]
    if kind == "valid":
        for n, f in entries:
            if len(f) != 6:
                return False, f"Line {n} has {len(f)} fields; an fstab line has six: device, mount point, type, options, dump, pass."
            if not (f[4].isdigit() and f[5].isdigit()):
                return False, f"Line {n}: the last two fields (dump and pass) must be numbers."
            if not (f[1].startswith("/") or f[1] == "none"):
                return False, f"Line {n}: the mount point must be an absolute path."
        return True, ""
    if kind == "keeps":
        for path in r["paths"]:
            if not any(len(f) > 1 and f[1] == path for _, f in entries):
                return False, f"The line for {path} is gone: the machine needs it to boot."
        return True, ""
    if kind == "mount":
        hit = [f for _, f in entries if len(f) > 1 and f[1] == r["path"]]
        if not hit:
            return False, f"No line mounts {r['path']}."
        f = hit[0]
        if len(f) < 4:
            return False, f"The {r['path']} line is missing fields."
        if r.get("uuid") and f[0] not in (f"UUID={r['uuid']}", f'UUID="{r["uuid"]}"'):
            return False, ("Name the device by its UUID (from blkid): /dev/sdX names can change between boots."
                           if not f[0].startswith("UUID=") else "That UUID isn't the archive disk's (check blkid).")
        if r.get("type") and f[2] != r["type"]:
            return False, f"The type should be {r['type']}, not {f[2]}."
        opts = f[3].split(",")
        for o in r.get("options", []):
            if o not in opts:
                return False, f"The options are missing {o}."
        for o in r.get("not_options", []):
            if o in opts:
                return False, f"Remove {o} from the options."
        if "pass" in r and (len(f) < 6 or f[5] != str(r["pass"])):
            return False, f"The pass field (the sixth) should be {r['pass']}."
        return True, ""
    return _text_rule(text, r)


# ---------------------------------------------------------------- the problem and its judge
def _fix_yaml_on(r: dict) -> dict:
    """YAML 1.1 reads a bare `on:` key as True."""
    if True in r and "on" not in r:
        r = dict(r)
        r["on"] = r.pop(True)
    return r


def rule_label(r: dict) -> str:
    r = _fix_yaml_on(r)
    if r.get("label"):
        return str(r["label"])
    k = r["rule"]
    auto = {
        "triggers": lambda: f"Runs on {r['event']}" + (f" to {r['branch']}" if r.get("branch") else "")
        + (f" of tag {r['tag']}" if r.get("tag") else ""),
        "not_triggers": lambda: f"Doesn't run on {r['event']}" + (f" to {r['branch']}" if r.get("branch") else "")
        + (f" of tag {r['tag']}" if r.get("tag") else ""),
        "needs": lambda: f"{r['job']} waits for {', '.join(r['needs'])}",
        "step": lambda: "Has a step " + (f"using {r['uses']}" if r.get("uses") else f"running {r.get('run')}"),
        "cache": lambda: "Caches dependencies", "secret": lambda: f"Reads {r['name']} from secrets",
        "no_plaintext_secrets": lambda: "No secrets in plain text", "pinned_actions": lambda: "Every action has a version",
        "matrix": lambda: f"A matrix over {r['key']}", "builds": lambda: "It builds",
        "max_mb": lambda: f"Image under {r['mb']} MB", "non_root": lambda: "Doesn't run as root",
        "stages": lambda: "Multi-stage build", "cache_friendly": lambda: f"Editing {r['change']} keeps the install cached",
        "runs": lambda: f"The container serves on port {r['port']}", "ignored": lambda: "Ignores " + ", ".join(r["paths"]),
        "not_ignored": lambda: "Keeps " + ", ".join(r["paths"]), "pinned": lambda: "Every version pinned (==)",
        "has": lambda: "Lists " + ", ".join(r["names"]), "up": lambda: "docker compose up works",
        "depends": lambda: f"{r['service']} starts after {r['on']}", "service": lambda: f"Has a {r['name']} service",
        "no_files": lambda: "Leaves out " + ", ".join(r["paths"]), "files": lambda: "Includes " + ", ".join(r["paths"]),
        "pinned_base": lambda: "Base images pinned to a version", "job": lambda: f"Has a job {r.get('name', '')}",
        "dependency": lambda: f"Depends on {r['name']}" + (f" ({r['group']})" if r.get("group") else ""),
        "key": lambda: f"Sets {r['path']}", "make": lambda: f"make {r.get('target', '')} works".replace("  ", " "),
        "incremental": lambda: f"Editing {r['touch']} rebuilds only what needs it", "phony": lambda: "Phony targets marked", "schedule": lambda: f"Scheduled at {r['cron']}",
        "applies": lambda: "kubectl apply works", "image": lambda: f"{r['deployment']} runs {r['image']}", "resource": lambda: f"{r['address']} is set as asked", "ready": lambda: f"{r['deployment']}'s pods are all ready",
        "probe": lambda: f"{r['deployment']} has a {r['type']} probe", "resources": lambda: f"{r['deployment']} sets requests and limits",
        "replicas": lambda: f"{r['deployment']} runs {r['n']} replicas", "endpoints": lambda: f"The {r['service']} service has endpoints",
        "serves": lambda: f"Traffic through {r['service']} reaches the app", "env": lambda: f"The pods get {r['var']}" + (f" from a {r['from']}" if r.get('from') else ""),
        "image_pinned": lambda: "Images pinned to a version", "hpa": lambda: f"An autoscaler for {r['target']}",
        "ingress": lambda: f"{r['host']} routes to {r['service']}", "kind": lambda: f"A {r['kind']} named {r['name']}",
        "strategy": lambda: f"{r['deployment']}'s rollout strategy", "valid": lambda: "It's valid",
        "plan": lambda: "The plan: " + ", ".join(f"{r[k]} to {k}" for k in ("add", "change", "destroy") if k in r),
        "no_replace": lambda: f"{r['address']} changes in place (no replacement)", "uses_var": lambda: f"{r['address']}.{r['attr']} comes from var.{r['var']}",
        "variable": lambda: f"A variable {r['name']}", "output": lambda: f"An output {r['name']}", "no_secrets": lambda: "No secrets in the code",
        "count": lambda: f"{r['n']} × {r['type']}", "module": lambda: f"Uses the module {r['name']}", "prevent_destroy": lambda: f"{r['address']} can't be destroyed by accident",
        "tags": lambda: f"Every {r['type']} tagged " + ", ".join(r["keys"]), "private_buckets": lambda: "No public buckets",
        "allows": lambda: f"Allows {r['action']} on {r['resource']}", "denies": lambda: f"Doesn't allow {r['action']} on {r['resource']}",
        "no_wildcard_actions": lambda: "No wildcard actions", "no_wildcard_resources": lambda: "No wildcard resources",
        "setting": lambda: f"sshd uses {r['key']} {r['value'] if not isinstance(r['value'], list) else r['value'][0]}",
        "allows_users": lambda: "Only " + ", ".join(r["users"]) + " may log in" if r.get("only") else "AllowUsers includes " + ", ".join(r["users"]),
        "keeps": lambda: "Keeps " + ", ".join(r["paths"]), "mount": lambda: f"Mounts {r['path']}",
    }
    return auto.get(k, lambda: k.replace("_", " ").capitalize())()


@dataclass
class ConfigProblem:
    id: str
    kind: str
    file: str
    starter: str
    solution: str
    rules: list
    context: dict = field(default_factory=dict)

    @property
    def lang(self) -> str:
        return LANGS.get(self.kind, "text")

    @classmethod
    def from_challenge(cls, ch) -> "ConfigProblem":
        d = ch.data if hasattr(ch, "data") else ch
        return cls(d.get("id", "config"), d["kind"], d.get("file", "config"), str(d.get("starter", "")),
                   str(d.get("solution", "")), list(d.get("rules", [])), dict(d.get("context") or {}))

    def results(self, text: str) -> list[tuple[str, bool, str]]:
        out = []
        cache: dict = {}
        wf, err = None, None
        if self.kind == "workflow":
            try:
                wf = load_workflow(text)
            except (yaml.YAMLError, ValueError, AttributeError, TypeError) as e:
                msg = str(e).split("\n")[0]
                err = f"The workflow isn't valid: {msg}"
        for r in self.rules:
            r = _fix_yaml_on(r)
            label = rule_label(r)
            if err:
                out.append((label, False, err))
                continue
            try:
                if self.kind == "workflow":
                    ok, why = _workflow_rule(wf, text, r)
                elif self.kind == "dockerfile":
                    ok, why = _dockerfile_rule(text, self.context, r, cache)
                elif self.kind == "compose":
                    ok, why = _compose_rule(text, self.context, r, cache)
                elif self.kind == "makefile":
                    ok, why = _makefile_rule(text, self.context, r)
                elif self.kind == "gitignore":
                    ok, why = _gitignore_rule(text, r)
                elif self.kind == "requirements":
                    ok, why = _requirements_rule(text, r)
                elif self.kind == "pyproject":
                    ok, why = _pyproject_rule(text, r)
                elif self.kind == "k8s":
                    ok, why = _kube_rule(text, self.context, r, cache)
                elif self.kind == "terraform":
                    ok, why = _tf_rule(text, self.context, r, cache)
                elif self.kind == "iam":
                    ok, why = _iam_rule(text, r)
                elif self.kind == "sshd":
                    ok, why = _sshd_rule(text, r)
                elif self.kind == "fstab":
                    ok, why = _fstab_rule(text, self.context, r)
                else:
                    ok, why = _text_rule(text, r)
            except (KeyError, TypeError, AttributeError) as e:
                ok, why = False, f"Something's missing or the wrong shape ({e})."
            out.append((label, ok, why))
        return out

    def judge(self, text: str) -> Verdict:
        res = self.results(text)
        passed = sum(ok for _, ok, _ in res)
        details = [("PASS  " if ok else "FAIL  ") + label + ("" if ok else f": {why}") for label, ok, why in res]
        fails = [d for d in details if d.startswith("FAIL")]
        if not fails:
            return Verdict(True, f"Checks pass: {passed}/{len(res)}. The {self.file} does the job.", details,
                           tests=passed, total=len(res))
        return Verdict(False, f"{passed}/{len(res)} checks pass.", fails + [d for d in details if d.startswith("PASS")],
                       tests=passed, total=len(res))
