"""The Real Forge Trials (§11, M9): checks run against the player's real files, with real tools.

The sample app (content/trials/forge/tallow-scales) is copied into a folder the player can find.
They write a Dockerfile and a GitHub Actions workflow themselves, outside the game; "Check my work"
runs the checks below. Nothing here changes the player's files, and every container and image the
checker makes is its own (tagged tallow-scales:trial) and removed afterwards (the image is kept, so a
second check reuses the cache).

Each check reports a Check(label, status, detail) as it finishes; status is "pass", "fail" or "skip"
(skipped because an earlier check it needs failed).
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .configcheck import _step_matches, _steps, find_secret, load_workflow, triggers

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "content" / "trials" / "forge" / "tallow-scales"
IMAGE = "tallow-scales:trial"
MAX_MB = 250
REGISTRY_PORTS = (5000, 5001)
GITHUB_API = "https://api.github.com"


@dataclass
class Check:
    label: str
    status: str  # pass | fail | skip
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "pass"


@dataclass
class Trial:
    id: str
    name: str
    blurb: str
    reward_gold: int
    reward_item: str
    requires: str = ""         # a story flag that opens it ("" = open from the start)
    locked_line: str = ""      # what Hale says while it's locked
    brief: int = 1             # its section of TRIALS.md ("## Trial N")


TRIALS = [
    Trial("forge_crate", "The Crate Trial",
          "Package Tallow Scales as a real image: small, not root, no secrets inside, with a health check. "
          "Run it, and push it to a registry.", 300, "echo"),
    Trial("forge_conveyor", "The Conveyor Trial",
          "Put Tallow Scales on GitHub with a real Actions workflow that tests before it builds. "
          "Watch it go red on a broken test, then green.", 300, "lens", brief=2),
    Trial("forge_hive", "The Hive Trial",
          "Run Tallow Scales on a real local Kubernetes cluster: replicas, probes, a service. Break a probe "
          "and watch it restart, roll out a new version, and roll it back.", 400, "echo",
          requires="cleared_hive_gate",
          locked_line="The Hive Trial is for those who've passed the Hive Gate. Come back when its seals have melted.",
          brief=3),
]


# ---------------------------------------------------------------- the workspace
def workspace() -> Path:
    """Where the sample app goes: Documents/Shell and Spire Trials/tallow-scales (or $SHELL_SPIRE_TRIALS)."""
    env = os.environ.get("SHELL_SPIRE_TRIALS")
    if env:
        return Path(env) / "tallow-scales"
    docs = Path.home() / "Documents"
    base = docs if docs.is_dir() else Path.home()
    return base / "Shell and Spire Trials" / "tallow-scales"


def make_workspace(dest: Path | None = None) -> tuple[Path, list[str]]:
    """Copy the sample app's files that aren't there yet. Never overwrites the player's work."""
    dest = dest or workspace()
    dest.mkdir(parents=True, exist_ok=True)
    copied = []
    for f in sorted(SAMPLE.rglob("*")):
        if f.is_dir() or "__pycache__" in f.parts:
            continue
        rel = f.relative_to(SAMPLE)
        target = dest / rel
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
            copied.append(str(rel).replace("\\", "/"))
    return dest, copied


def open_folder(path: Path) -> bool:
    """Show the folder in the system's file manager (Explorer, Finder, ...)."""
    try:
        if os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif shutil.which("open"):
            subprocess.Popen(["open", str(path)])
        elif shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", str(path)])
        else:
            return False
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- running tools
def run(args: list[str], cwd: Path | None = None, timeout: float = 60, input_bytes: bytes | None = None):
    """Run a command; returns (exit code, stdout, stderr). A missing tool is exit code 127."""
    try:
        p = subprocess.run(args, cwd=cwd, capture_output=True, timeout=timeout, input=input_bytes,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
    except FileNotFoundError:
        return 127, "", f"{args[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, "", f"{args[0]}: took longer than {int(timeout)} s"


def _last_lines(s: str, n: int = 3) -> str:
    lines = [ln.strip() for ln in s.strip().splitlines() if ln.strip()]
    return " / ".join(lines[-n:])


def http_get(url: str, timeout: float = 3, headers: dict | None = None):
    """(status, body) or (None, error text)."""
    req = urllib.request.Request(url, headers={"User-Agent": "shell-and-spire-trials", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, ValueError) as e:
        return None, str(getattr(e, "reason", e))


# ---------------------------------------------------------------- the Dockerfile, read as text
def dockerfile_instructions(text: str) -> list[tuple[str, str]]:
    """(INSTRUCTION, arguments) pairs, with continuation lines joined and comments dropped."""
    out, buf = [], ""
    for raw in text.splitlines():
        line = raw.strip()
        if not buf and (not line or line.startswith("#")):
            continue
        if line.endswith("\\"):
            buf += line[:-1] + " "
            continue
        line = buf + line
        buf = ""
        if not line:
            continue
        parts = line.split(None, 1)
        out.append((parts[0].upper(), parts[1] if len(parts) > 1 else ""))
    return out


def unpinned_bases(text: str) -> list[str]:
    """Base images that aren't pinned to a version (FROM python, FROM python:latest)."""
    stages, bad = set(), []
    for ins, arg in dockerfile_instructions(text):
        if ins != "FROM":
            continue
        words = [w for w in arg.split() if not w.startswith("--")]
        if not words:
            continue
        image = words[0]
        if len(words) >= 3 and words[1].lower() == "as":
            stages.add(words[2].lower())
        if image.lower() in stages or image == "scratch" or "$" in image:
            continue
        if "@sha256:" in image:
            continue
        name, _, tag = image.rpartition(":") if ":" in image.split("/")[-1] else (image, "", "")
        if not tag or tag == "latest":
            bad.append(image)
    return bad


# ---------------------------------------------------------------- Trial 1: the crate
def check_crate(folder: Path, report: Callable[[Check], None] = lambda c: None, runner=run,
                getter=http_get, wait: Callable[[float], None] = time.sleep) -> list[Check]:
    checks: list[Check] = []

    def add(label, ok, detail="", skip=False):
        c = Check(label, "skip" if skip else ("pass" if ok else "fail"), detail)
        checks.append(c)
        report(c)
        return ok and not skip

    code, out, err = runner(["docker", "version", "--format", "{{.Server.Version}}"], timeout=20)
    docker_ok = add("Docker is running", code == 0 and out.strip() != "",
                    "" if code == 0 else ("Docker isn't installed (or not on PATH)." if code == 127 else
                                          "Docker isn't answering. Start Docker Desktop, wait for it to say "
                                          "it's running, then check again."))
    dockerfile = folder / "Dockerfile"
    has_df = add("There's a Dockerfile", dockerfile.is_file(),
                 "" if dockerfile.is_file() else f"No Dockerfile in {folder}.")
    text = dockerfile.read_text(encoding="utf-8", errors="replace") if has_df else ""
    if has_df:
        bad = unpinned_bases(text)
        add("The base image is pinned to a version", not bad and "FROM" in text.upper(),
            f"{bad[0]} can change under you: name a version, like python:3.12-slim." if bad else
            ("" if "FROM" in text.upper() else "There's no FROM line."))
    else:
        add("The base image is pinned to a version", False, "", skip=True)

    later = ["The image builds", f"The image is under {MAX_MB} MB", "It runs as a user other than root",
             "No .env and no .git inside the image", "It has a HEALTHCHECK", "It serves /health and /weigh",
             "Its HEALTHCHECK passes", "It's pushed to a registry with a version tag"]
    if not (docker_ok and has_df):
        for label in later:
            add(label, False, "Needs Docker running and a Dockerfile first.", skip=True)
        return checks

    code, out, err = runner(["docker", "build", "-t", IMAGE, "."], cwd=folder, timeout=900)
    built = add("The image builds", code == 0,
                "" if code == 0 else "The build failed: " + _last_lines(err or out))
    if not built:
        for label in later[1:]:
            add(label, False, "Needs the image to build first.", skip=True)
        return checks

    code, out, _ = runner(["docker", "image", "inspect", IMAGE, "--format", "{{json .}}"], timeout=30)
    info = {}
    try:
        info = json.loads(out) if code == 0 else {}
        if isinstance(info, list):
            info = info[0]
    except ValueError:
        info = {}
    cfg = info.get("Config") or {}
    size_mb = (info.get("Size") or 0) / 1_000_000
    add(f"The image is under {MAX_MB} MB", 0 < size_mb <= MAX_MB,
        f"It's {size_mb:.0f} MB. A -slim base image is much smaller than the full one." if size_mb > MAX_MB else
        ("" if size_mb else "Couldn't read the image size."))
    user = str(cfg.get("User") or "")
    root = user.split(":")[0] in ("", "root", "0")
    add("It runs as a user other than root", not root,
        "No USER line, so the app runs as root. Create a user (or use an existing one, like nobody) "
        "and switch to it with USER." if root else "")

    # look inside: export the filesystem of a stopped container, and read the tar's names
    leaks = _image_leaks(runner)
    if leaks is None:
        add("No .env and no .git inside the image", False, "Couldn't look inside the image.")
    else:
        add("No .env and no .git inside the image", not leaks,
            f"Found {leaks[0]} inside. COPY . copies everything: list .env and .git in .dockerignore."
            if leaks else "")
    hc = cfg.get("Healthcheck") or {}
    test = list(hc.get("Test") or [])
    has_hc = bool(test) and test[0] != "NONE"
    add("It has a HEALTHCHECK", has_hc,
        "" if has_hc else "Add a HEALTHCHECK that calls /health (the slim images have Python, not curl).")

    port = _container_port(cfg)
    code, out, err = runner(["docker", "run", "-d", "-p", f"127.0.0.1::{port}", IMAGE], timeout=60)
    cid = out.strip()
    if code != 0 or not cid:
        add("It serves /health and /weigh", False, "The container wouldn't start: " + _last_lines(err))
        add("Its HEALTHCHECK passes", False, "Needs the container running first.", skip=True)
    else:
        try:
            served, detail = _serves(cid, port, runner, getter, wait)
            add("It serves /health and /weigh", served, detail)
            if not has_hc:
                add("Its HEALTHCHECK passes", False, "There's no HEALTHCHECK to run.", skip=True)
            elif not served:
                add("Its HEALTHCHECK passes", False, "Needs the app answering first.", skip=True)
            else:
                if test[0] == "CMD-SHELL":
                    cmd = ["sh", "-c", " ".join(test[1:])]
                else:
                    cmd = test[1:] if test[0] == "CMD" else test
                code, out, err = runner(["docker", "exec", cid, *cmd], timeout=30)
                add("Its HEALTHCHECK passes", code == 0,
                    "" if code == 0 else f"The health check's command exited with {code}: "
                                         + _last_lines(err or out or "(no output)"))
        finally:
            runner(["docker", "rm", "-f", cid], timeout=30)

    add("It's pushed to a registry with a version tag", *_pushed(getter))
    return checks


def _image_leaks(runner) -> list[str] | None:
    code, out, _ = runner(["docker", "create", IMAGE], timeout=60)
    cid = out.strip()
    if code != 0 or not cid:
        return None
    try:
        try:
            p = subprocess.Popen(["docker", "export", cid], stdout=subprocess.PIPE,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            return None
        leaks = []
        try:
            with tarfile.open(fileobj=p.stdout, mode="r|") as tar:
                for m in tar:
                    name = "/" + m.name.lstrip("./")
                    base = name.rsplit("/", 1)[-1]
                    if name.startswith(("/proc/", "/sys/", "/usr/", "/etc/", "/var/lib/")):
                        continue
                    if base == ".env" or base == ".git" or "/.git/" in name:
                        top = name if base in (".env", ".git") else name[:name.index("/.git/") + 5]
                        if top not in leaks:
                            leaks.append(top)
        except (tarfile.TarError, OSError):
            return None
        finally:
            p.stdout.close()
            p.wait(timeout=60)
        return leaks
    finally:
        runner(["docker", "rm", "-f", cid], timeout=30)


def _container_port(cfg: dict) -> int:
    for env in cfg.get("Env") or []:
        if env.startswith("PORT="):
            try:
                return int(env[5:])
            except ValueError:
                pass
    exposed = [k for k in (cfg.get("ExposedPorts") or {}) if k.endswith("/tcp")]
    if len(exposed) == 1:
        try:
            return int(exposed[0].split("/")[0])
        except ValueError:
            pass
    return 8000


def _serves(cid: str, port: int, runner, getter, wait) -> tuple[bool, str]:
    code, out, _ = runner(["docker", "port", cid, f"{port}/tcp"], timeout=20)
    m = re.search(r":(\d+)\s*$", out.strip().splitlines()[0]) if code == 0 and out.strip() else None
    if not m:
        return False, f"Docker couldn't publish port {port}."
    host = f"http://127.0.0.1:{m.group(1)}"
    status, body = None, ""
    for _ in range(40):  # up to about 20 s for the app to start
        status, body = getter(host + "/health")
        if status is not None:
            break
        code, out, _ = runner(["docker", "inspect", "-f", "{{.State.Running}}", cid], timeout=20)
        if out.strip() == "false":
            break
        wait(0.5)
    if status != 200:
        _, logs, errs = runner(["docker", "logs", "--tail", "5", cid], timeout=20)
        tail = _last_lines(logs + "\n" + errs) or "(no output)"
        return False, (f"Nothing answered on port {port} inside the container. Is the app running, on 0.0.0.0? "
                       f"Its last words: {tail}")
    status, body = getter(host + "/weigh?grams=1500")
    try:
        ok = status == 200 and json.loads(body).get("kg") == 1.5
    except (ValueError, AttributeError):
        ok = False
    return ok, "" if ok else f"/weigh?grams=1500 answered {status}: {body[:80]}"


def _pushed(getter) -> tuple[bool, str]:
    reachable = False
    for port in REGISTRY_PORTS:
        status, body = getter(f"http://127.0.0.1:{port}/v2/tallow-scales/tags/list")
        if status is None:
            continue
        reachable = True
        if status == 200:
            try:
                tags = json.loads(body).get("tags") or []
            except ValueError:
                tags = []
            versions = [t for t in tags if re.fullmatch(r"v?\d+(\.\d+){1,2}([-+.].*)?", t)]
            if versions:
                return True, ""
            if tags:
                return False, (f"localhost:{port}/tallow-scales has only {', '.join(tags[:3])}: "
                               "push a version tag too, like 1.0.0.")
    if reachable:
        return False, "The registry is running, but tallow-scales isn't in it yet: tag and push it."
    return False, ("No registry answered on localhost:5000 or 5001. Start one: "
                   "docker run -d -p 5000:5000 --name registry registry:2")


# ---------------------------------------------------------------- Trial 2: the conveyor
def find_workflow(folder: Path) -> Path | None:
    wf_dir = folder / ".github" / "workflows"
    if not wf_dir.is_dir():
        return None
    files = sorted(list(wf_dir.glob("*.yml")) + list(wf_dir.glob("*.yaml")))
    for f in files:
        if f.stem == "ci":
            return f
    return files[0] if files else None


TEST_RUN = r"unittest|pytest"
MISSING = "on: push\njobs: {}\n"  # stands in for a missing workflow, so every check is listed
BUILD_RUN = r"docker\s+(buildx\s+)?build"


def _first(wf, rule) -> tuple[str, int] | None:
    for job, k, s in _steps(wf, None):
        if _step_matches(s, rule):
            return job, k
    return None


def _builds(wf) -> tuple[str, int] | None:
    return _first(wf, {"run": BUILD_RUN}) or _first(wf, {"uses": "docker/build-push-action"})


def _upstream(wf, job: str) -> set[str]:
    seen, todo = set(), list(wf["jobs"].get(job, {}).get("needs", []))
    while todo:
        j = todo.pop()
        if j in seen:
            continue
        seen.add(j)
        todo.extend(wf["jobs"].get(j, {}).get("needs", []))
    return seen


def workflow_checks(text: str) -> list[Check]:
    """What can be judged from the workflow file alone."""
    out: list[Check] = []

    def add(label, ok, detail=""):
        out.append(Check(label, "pass" if ok else "fail", "" if ok else detail))

    try:
        wf = load_workflow(text)
    except Exception as e:  # yaml errors and our own ValueErrors
        add("The workflow is valid YAML with on: and jobs:", False, str(e).splitlines()[0][:160])
        for label in ("It runs on pushes to main", "It runs on pull requests into main", "It checks out the code",
                      "It sets up Python", "It runs the tests", "It builds the Docker image",
                      "The image is built only after the tests pass", "Every action has a version",
                      "No secrets in plain text"):
            out.append(Check(label, "skip", "Needs a valid workflow first."))
        return out
    add("The workflow is valid YAML with on: and jobs:", True)
    add("It runs on pushes to main", triggers(wf, "push", "main"),
        "Add push: with branches: [main] under on:.")
    add("It runs on pull requests into main", triggers(wf, "pull_request", "main"),
        "Add pull_request: (with branches: [main]) under on:, so changes are tested before they merge.")
    add("It checks out the code", _first(wf, {"uses": "actions/checkout"}) is not None,
        "Without actions/checkout the runner starts with an empty folder.")
    add("It sets up Python", _first(wf, {"uses": "actions/setup-python"}) is not None,
        "Use actions/setup-python with a python-version.")
    tests = _first(wf, {"run": TEST_RUN})
    add("It runs the tests", tests is not None, "Add a step that runs: python -m unittest -v")
    build = _builds(wf)
    add("It builds the Docker image", build is not None,
        "Add a step that runs docker build (or uses docker/build-push-action).")
    if tests and build:
        ok = (tests[0] == build[0] and tests[1] < build[1]) or tests[0] in _upstream(wf, build[0])
        add("The image is built only after the tests pass", ok,
            "The image is built before the tests run: move the build step after the test step."
            if tests[0] == build[0] else
            f"The {build[0]} job doesn't wait for the tests: give it needs: [{tests[0]}].")
    else:
        out.append(Check("The image is built only after the tests pass", "skip", "Needs both a test and a build."))
    bad = [str(s["uses"]) for _, _, s in _steps(wf, None)
           if s.get("uses") and ("@" not in str(s["uses"]) or str(s["uses"]).rsplit("@", 1)[1] in ("main", "master"))]
    add("Every action has a version", not bad, f"{bad[0] if bad else ''} should name a version, like @v4.")
    what = find_secret(text)
    add("No secrets in plain text", what is None,
        f"The workflow contains {what}: use ${{{{ secrets.NAME }}}} instead." if what else "")
    return out


def github_repo(url: str) -> tuple[str, str] | None:
    m = re.match(r"(?:https?://(?:[^@/]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)"
                 r"([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url.strip())
    return (m.group(1), m.group(2)) if m else None


def _gh_get(path: str, getter) -> tuple[int | None, dict | str]:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    status, body = getter(GITHUB_API + path, timeout=10, headers=headers)
    try:
        return status, json.loads(body) if status == 200 else body
    except ValueError:
        return status, body


def check_conveyor(folder: Path, report: Callable[[Check], None] = lambda c: None, runner=run,
                   getter=http_get) -> list[Check]:
    checks: list[Check] = []

    def add(c: Check):
        checks.append(c)
        report(c)
        return c.ok

    wf_path = find_workflow(folder)
    found = add(Check("There's a workflow in .github/workflows", "pass" if wf_path else "fail",
                      "" if wf_path else "Write .github/workflows/ci.yml in the trial folder."))
    for c in workflow_checks(wf_path.read_text(encoding="utf-8", errors="replace") if found else MISSING):
        if not found:
            c = Check(c.label, "skip", "Needs a workflow first.")
        add(c)
    rel = wf_path.relative_to(folder).as_posix() if wf_path else ".github/workflows/ci.yml"

    code, out, err = runner(["git", "-C", str(folder), "rev-parse", "--show-toplevel"], timeout=20)
    is_repo = code == 0
    remote = ""
    if is_repo:
        _, remote, _ = runner(["git", "-C", str(folder), "remote", "get-url", "origin"], timeout=20)
    repo = github_repo(remote) if remote.strip() else None
    detail = ("git isn't installed (or not on PATH)." if code == 127 else
              "This folder isn't a git repository yet: git init -b main" if not is_repo else
              "There's no origin remote on github.com: git remote add origin https://github.com/YOU/tallow-scales.git"
              if not repo else "")
    on_gh = add(Check("It's a git repository with a GitHub origin", "pass" if repo else "fail", detail))
    if is_repo:
        _, tracked, _ = runner(["git", "-C", str(folder), "ls-files", "--", ".env", "**/.env"], timeout=20)
        add(Check(".env is not committed", "fail" if tracked.strip() else "pass",
                  "" if not tracked.strip() else ".env is in the repository. Add it to .gitignore, then "
                  "git rm --cached .env (and treat that key as leaked: it's in the history now)."))
    else:
        add(Check(".env is not committed", "skip", "Needs a git repository first."))

    if not on_gh:
        add(Check("Your latest commit's run is green on GitHub", "skip", "Needs a GitHub repository first."))
        add(Check("You've seen a broken test turn the run red", "skip", "Needs a GitHub repository first."))
        return checks
    owner, name = repo
    _, sha, _ = runner(["git", "-C", str(folder), "rev-parse", "HEAD"], timeout=20)
    sha = sha.strip()
    status, data = _gh_get(f"/repos/{owner}/{name}/actions/runs?head_sha={sha}&per_page=30", getter)
    if status is None:
        add(Check("Your latest commit's run is green on GitHub", "fail", f"Couldn't reach GitHub: {data}"))
        add(Check("You've seen a broken test turn the run red", "skip", "Needs GitHub reachable."))
        return checks
    if status == 404:
        msg = (f"GitHub doesn't know {owner}/{name}. Has it been created and pushed? If it's private, "
               "set GITHUB_TOKEN before starting the game.")
        add(Check("Your latest commit's run is green on GitHub", "fail", msg))
        add(Check("You've seen a broken test turn the run red", "skip", "Needs the repository visible first."))
        return checks
    if status != 200 or not isinstance(data, dict):
        add(Check("Your latest commit's run is green on GitHub", "fail",
                  f"GitHub answered {status}" + (" (rate limited: try again in a while)" if status == 403 else "")))
        add(Check("You've seen a broken test turn the run red", "skip", "Needs GitHub's answer first."))
        return checks
    runs = [r for r in data.get("workflow_runs", []) if str(r.get("path", "")).split("@")[0] == rel]
    if not runs:
        detail = (f"No run of {rel} for your latest commit ({sha[:7]}). Has it been pushed (git push -u origin main)? "
                  "Does the workflow run on push to main?")
        add(Check("Your latest commit's run is green on GitHub", "fail", detail))
    else:
        latest = max(runs, key=lambda r: r.get("id", 0))
        if latest.get("status") != "completed":
            add(Check("Your latest commit's run is green on GitHub", "fail",
                      f"The run is still {latest.get('status', 'going')}. Check again when it's done."))
        else:
            ok = latest.get("conclusion") == "success"
            add(Check("Your latest commit's run is green on GitHub", "pass" if ok else "fail",
                      "" if ok else f"The run ended '{latest.get('conclusion')}'. See {latest.get('html_url', 'the Actions tab')}."))

    status, data = _gh_get(f"/repos/{owner}/{name}/actions/runs?status=failure&per_page=50", getter)
    red = [r for r in (data.get("workflow_runs", []) if status == 200 and isinstance(data, dict) else [])
           if str(r.get("path", "")).split("@")[0] == rel]
    add(Check("You've seen a broken test turn the run red", "pass" if red else "fail",
              "" if red else "Break a test on purpose, push, and watch the run fail. Then fix it and push again."))
    return checks


# ---------------------------------------------------------------- the Hive Trial: a real local cluster
APP = "tallow-scales"
LOCAL_CONTEXTS = ("kind-", "minikube", "docker-desktop", "k3d-", "rancher-desktop", "orbstack", "colima")


def is_local_context(name: str) -> bool:
    return any(name == p or name.startswith(p) for p in LOCAL_CONTEXTS)


def _kjson(runner, *args) -> tuple[dict | None, str]:
    code, out, err = runner(["kubectl", *args, "-o", "json"], timeout=30)
    if code != 0:
        return None, _last_lines(err or out) or f"kubectl exited {code}"
    try:
        return json.loads(out), ""
    except ValueError:
        return None, "kubectl's answer wasn't JSON"


def _probe(c: dict, kind: str) -> dict | None:
    return c.get(f"{kind}Probe") or None


def _probe_broken(probe: dict | None, container: dict) -> bool:
    """A liveness probe that can't succeed against Tallow Scales: the wrong path, or a port it doesn't listen on."""
    if not probe or "httpGet" not in probe:
        return False
    hg = probe["httpGet"]
    ports = {p.get("containerPort") for p in container.get("ports") or []} or {8000}
    names = {p.get("name") for p in container.get("ports") or [] if p.get("name")}
    port = hg.get("port")
    bad_port = (isinstance(port, int) and port not in ports) or (isinstance(port, str) and not port.isdigit()
                                                                 and port not in names)
    return hg.get("path", "/") != "/health" or bad_port


def check_hive(folder: Path, report: Callable[[Check], None] = lambda c: None, runner=run,
               getter=http_get) -> list[Check]:
    """Checks a real cluster through the real kubectl. It only reads: get, never apply or delete."""
    checks: list[Check] = []

    def add(c: Check):
        checks.append(c)
        report(c)
        return c.ok

    labels = ["kubectl is installed", "kubectl points at a local cluster, and it answers",
              "Your manifests are in the k8s folder", f"The {APP} deployment has at least 2 ready replicas",
              "Its image is pinned to a version", "It has readiness and liveness probes, and resource limits",
              "A Service sends traffic to its ready pods", "You broke a probe and watched it restart",
              "It has been rolled out at least 3 times", "You rolled it back"]

    def skip_rest(n_done: int, why: str):
        for label in labels[n_done:]:
            add(Check(label, "skip", why))
        return checks

    code, out, err = runner(["kubectl", "version", "--client"], timeout=20)
    if not add(Check(labels[0], "pass" if code == 0 else "fail",
                     "" if code == 0 else "kubectl isn't on PATH. Install it, or use the one that comes with "
                                          "Docker Desktop or minikube.")):
        return skip_rest(1, "Needs kubectl first.")
    code, ctx, err = runner(["kubectl", "config", "current-context"], timeout=20)
    ctx = ctx.strip()
    if code != 0 or not ctx:
        add(Check(labels[1], "fail", "kubectl has no current context. Create a cluster: kind create cluster "
                                     "(or minikube start, or turn on Kubernetes in Docker Desktop)."))
        return skip_rest(2, "Needs a cluster first.")
    if not is_local_context(ctx):
        add(Check(labels[1], "fail", f"The current context is {ctx}, which doesn't look like a local cluster. "
                                     "Use kind, minikube, k3d or Docker Desktop for the trial: kubectl config "
                                     "use-context kind-kind (for example)."))
        return skip_rest(2, "Needs a local cluster.")
    nodes, why = _kjson(runner, "get", "nodes")
    if not add(Check(labels[1], "pass" if nodes else "fail",
                     f"Context {ctx}." if nodes else f"The cluster ({ctx}) doesn't answer: {why}")):
        return skip_rest(2, "Needs the cluster to answer.")

    k8s_dir = folder / "k8s"
    found = sorted(p.name for p in k8s_dir.glob("*.y*ml")) if k8s_dir.is_dir() else []
    add(Check(labels[2], "pass" if found else "fail",
              ", ".join(found) if found else "Keep your manifests in the trial folder, in k8s/ (deployment.yaml, "
                                             "service.yaml): the cluster's state should be written down."))

    deps, why = _kjson(runner, "get", "deployments", "--all-namespaces")
    dep = next((d for d in (deps or {}).get("items", []) if d["metadata"]["name"] == APP), None)
    if dep is None:
        add(Check(labels[3], "fail", f"There's no deployment called {APP} in any namespace." if deps else why))
        return skip_rest(4, f"Needs the {APP} deployment.")
    ns = dep["metadata"].get("namespace", "default")
    ready = int((dep.get("status") or {}).get("readyReplicas") or 0)
    want = int((dep.get("spec") or {}).get("replicas") or 1)
    add(Check(labels[3], "pass" if ready >= 2 else "fail",
              f"{ready} of {want} ready (namespace {ns})." if ready >= 2 else
              f"{ready} of {want} ready. Set replicas: 2 or more, and check kubectl describe pods for why they "
              "aren't ready (an image the cluster can't pull? load it: kind load docker-image ...)."))
    tpl = dep["spec"]["template"]
    c = (tpl["spec"].get("containers") or [{}])[0]
    image = str(c.get("image", ""))
    tag = image.rsplit("/", 1)[-1]
    pinned = (":" in tag and not tag.endswith(":latest")) or "@sha256:" in image
    add(Check(labels[4], "pass" if pinned else "fail",
              image if pinned else f"{image} isn't pinned: give it a version tag like {APP}:1.0.0."))
    res = c.get("resources") or {}
    missing = [w for w, ok in (("a readiness probe", _probe(c, "readiness")), ("a liveness probe", _probe(c, "liveness")),
                               ("a memory limit", (res.get("limits") or {}).get("memory"))) if not ok]
    add(Check(labels[5], "fail" if missing else "pass",
              ("Missing: " + ", ".join(missing) + ".") if missing else ""))

    sel = (tpl.get("metadata") or {}).get("labels") or {}
    svcs, _ = _kjson(runner, "get", "services", "-n", ns)
    svc = next((s_ for s_ in (svcs or {}).get("items", [])
                if (s_.get("spec") or {}).get("selector") and
                all(sel.get(k) == v for k, v in s_["spec"]["selector"].items())), None)
    if svc is None:
        add(Check(labels[6], "fail", f"No Service in {ns} selects the deployment's pods (labels {sel})."))
    else:
        ep, _ = _kjson(runner, "get", "endpoints", svc["metadata"]["name"], "-n", ns)
        n = sum(len(sub.get("addresses") or []) for sub in (ep or {}).get("subsets") or [])
        add(Check(labels[6], "pass" if n else "fail",
                  f"Service {svc['metadata']['name']} has {n} endpoint(s)." if n else
                  f"Service {svc['metadata']['name']} has no endpoints: none of its pods is ready."))

    rss, _ = _kjson(runner, "get", "replicasets", "-n", ns)
    mine = [r for r in (rss or {}).get("items", [])
            if any(o.get("kind") == "Deployment" and o.get("name") == APP
                   for o in r["metadata"].get("ownerReferences") or [])]
    pods, _ = _kjson(runner, "get", "pods", "-n", ns)
    rs_names = {r["metadata"]["name"] for r in mine}
    my_pods = [p for p in (pods or {}).get("items", [])
               if any(o.get("name") in rs_names for o in p["metadata"].get("ownerReferences") or [])]
    restarted = any(int(cs.get("restartCount") or 0) >= 1 for p in my_pods
                    for cs in (p.get("status") or {}).get("containerStatuses") or [])
    broken_rs = any(_probe_broken(_probe(cc, "liveness"), cc) for r in mine
                    for cc in r["spec"]["template"]["spec"].get("containers") or [])
    events, _ = _kjson(runner, "get", "events", "-n", ns)
    unhealthy = any(e.get("reason") == "Unhealthy" and "Liveness" in str(e.get("message", ""))
                    and str((e.get("involvedObject") or {}).get("name", "")).startswith(APP)
                    for e in (events or {}).get("items", []))
    add(Check(labels[7], "pass" if (restarted or broken_rs or unhealthy) else "fail",
              "" if (restarted or broken_rs or unhealthy) else
              "Point the liveness probe at a path that doesn't exist (like /nope), apply, and watch RESTARTS climb "
              "in kubectl get pods -w. Then put it back."))

    revs = sorted(int((r["metadata"].get("annotations") or {}).get("deployment.kubernetes.io/revision", 0))
                  for r in mine)
    top = int((dep["metadata"].get("annotations") or {}).get("deployment.kubernetes.io/revision", 0) or 0)
    add(Check(labels[8], "pass" if top >= 3 else "fail",
              f"Revision {top}." if top >= 3 else
              f"It's at revision {top}. Each change to the pod template (a new image tag, a changed probe) is a "
              "new revision: kubectl rollout history deployment/" + APP))
    undone = any((r["metadata"].get("annotations") or {}).get("deployment.kubernetes.io/revision-history")
                 for r in mine)
    add(Check(labels[9], "pass" if undone else "fail",
              "" if undone else f"Roll out a new version, then go back: kubectl rollout undo deployment/{APP}. "
                                f"(Revisions so far: {', '.join(map(str, revs)) or 'none'}.)"))
    return checks


CHECKERS = {"forge_crate": check_crate, "forge_conveyor": check_conveyor, "forge_hive": check_hive}
