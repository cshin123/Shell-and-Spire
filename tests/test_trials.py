"""The Real Forge Trials' checker, with fake docker and a fake GitHub (no network, no daemon needed).

Set SHELL_SPIRE_REAL_DOCKER=1 to also run the crate trial against the real Docker with a model answer."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from game.learning import trials

MODEL_DOCKERFILE = """FROM python:3.12-slim
WORKDIR /app
RUN useradd --create-home scales
COPY . .
USER scales
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"
CMD ["python", "app.py"]
"""
MODEL_WORKFLOW = """name: ci
on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: python -m unittest -v
  image:
    needs: test
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: docker build -t tallow-scales:${{ github.sha }} .
"""


def test_workspace_copies_the_app_and_never_overwrites(tmp_path):
    dest, copied = trials.make_workspace(tmp_path / "ts")
    assert {"app.py", "scales.py", "test_scales.py", ".env", "TRIALS.md", "requirements.txt"} <= set(copied)
    (dest / "app.py").write_text("mine")
    _, again = trials.make_workspace(dest)
    assert again == [] and (dest / "app.py").read_text() == "mine"


def test_the_sample_apps_own_tests_pass(tmp_path):
    dest, _ = trials.make_workspace(tmp_path / "ts")
    import sys
    p = subprocess.run([sys.executable, "-m", "unittest", "-q"], cwd=dest, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr


def test_workflow_checks():
    assert all(c.ok for c in trials.workflow_checks(MODEL_WORKFLOW))
    same_job = """on: [push, pull_request]
jobs:
  ci:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
      - run: docker build .
      - run: python -m unittest
"""
    got = {c.label: c for c in trials.workflow_checks(same_job)}
    assert got["It runs on pull requests into main"].ok  # no branch filter: every PR
    order = got["The image is built only after the tests pass"]
    assert not order.ok and "move the build step" in order.detail
    broken = trials.workflow_checks("on: push\njobs: {}\n")
    assert broken[0].status == "fail" and all(c.status == "skip" for c in broken[1:])
    unpinned = MODEL_WORKFLOW.replace("checkout@v4", "checkout@main", 1)
    assert not {c.label: c for c in trials.workflow_checks(unpinned)}["Every action has a version"].ok


def test_unpinned_bases_and_github_urls():
    assert trials.unpinned_bases("FROM python\nFROM node:latest AS b\nFROM b\nFROM python:3.12-slim\n"
                                 "FROM python@sha256:abc\nFROM localhost:5000/x") == \
        ["python", "node:latest", "localhost:5000/x"]
    assert trials.github_repo("https://github.com/a-b/tallow-scales.git") == ("a-b", "tallow-scales")
    assert trials.github_repo("git@github.com:a/t.s.git") == ("a", "t.s")
    assert trials.github_repo("https://gitlab.com/a/b.git") is None


def test_crate_without_docker_skips_the_rest(tmp_path):
    dest, _ = trials.make_workspace(tmp_path / "ts")
    seen = []
    res = trials.check_crate(dest, report=seen.append, runner=lambda *a, **k: (127, "", "docker: not found"))
    assert seen == res
    assert res[0].status == "fail" and "isn't installed" in res[0].detail
    assert res[1].status == "fail"  # no Dockerfile yet
    assert all(c.status == "skip" for c in res[2:])


class FakeDocker:
    """Just enough of docker's CLI for check_crate's happy and unhappy paths."""

    def __init__(self, user="scales", size=140_000_000, leaks=False, healthy=True):
        self.user, self.size, self.leaks, self.healthy = user, size, leaks, healthy
        self.calls = []

    def __call__(self, args, cwd=None, timeout=60, input_bytes=None):
        self.calls.append(args)
        sub = args[1]
        if sub == "version":
            return 0, "27.0.0\n", ""
        if sub == "build":
            return 0, "", "done"
        if sub == "image":
            cfg = {"User": self.user, "Env": ["PORT=8000"], "ExposedPorts": {"8000/tcp": {}},
                   "Healthcheck": {"Test": ["CMD-SHELL", "python -c 'ok'"]}}
            return 0, json.dumps([{"Size": self.size, "Config": cfg}]), ""
        if sub == "run":
            return 0, "cid123\n", ""
        if sub == "port":
            return 0, "127.0.0.1:49999\n", ""
        if sub == "exec":
            return (0, "", "") if self.healthy else (1, "", "URLError")
        if sub in ("rm", "inspect", "logs"):
            return 0, "true\n", ""
        if sub == "create":
            return 1, "", "no"  # the leak scan needs the real export; tested by the real-docker test
        return 1, "", f"unexpected {args}"


def _getter(registry_tags=("1.0.0",)):
    def get(url, timeout=3, headers=None):
        if url.endswith("/health"):
            return 200, '{"status": "ok"}'
        if "/weigh" in url:
            return 200, '{"kg": 1.5}'
        if ":5000/v2/" in url:
            return 200, json.dumps({"name": "tallow-scales", "tags": list(registry_tags)})
        return None, "refused"
    return get


def test_crate_with_fake_docker(tmp_path):
    dest, _ = trials.make_workspace(tmp_path / "ts")
    (dest / "Dockerfile").write_text(MODEL_DOCKERFILE)
    res = {c.label: c for c in trials.check_crate(dest, runner=FakeDocker(), getter=_getter(), wait=lambda s: None)}
    assert res["The image builds"].ok and res["It runs as a user other than root"].ok
    assert res["It serves /health and /weigh"].ok and res["Its HEALTHCHECK passes"].ok
    assert res["It's pushed to a registry with a version tag"].ok
    assert res["No .env and no .git inside the image"].status == "fail"  # the fake can't export

    root = {c.label: c for c in trials.check_crate(dest, runner=FakeDocker(user="", size=1_100_000_000, healthy=False),
                                                   getter=_getter(("latest",)), wait=lambda s: None)}
    assert not root["It runs as a user other than root"].ok
    assert "1100 MB" in root[f"The image is under {trials.MAX_MB} MB"].detail
    assert not root["Its HEALTHCHECK passes"].ok
    assert "version tag" in root["It's pushed to a registry with a version tag"].detail


def _git(dest, *args):
    subprocess.run(["git", "-C", str(dest), *args], check=True, capture_output=True)


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_conveyor_with_fake_github(tmp_path):
    dest, _ = trials.make_workspace(tmp_path / "ts")
    (dest / ".github" / "workflows").mkdir(parents=True)
    (dest / ".github" / "workflows" / "ci.yml").write_text(MODEL_WORKFLOW)
    res = {c.label: c for c in trials.check_conveyor(dest, getter=_getter())}
    assert not res["It's a git repository with a GitHub origin"].ok
    assert res["Your latest commit's run is green on GitHub"].status == "skip"

    _git(dest, "init", "-b", "main")
    _git(dest, "config", "user.email", "t@example.com")
    _git(dest, "config", "user.name", "T")
    (dest / ".gitignore").write_text(".env\n")
    _git(dest, "add", ".")
    _git(dest, "commit", "-m", "ship it")
    _git(dest, "remote", "add", "origin", "https://github.com/forge/tallow-scales.git")
    sha = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    asked = []

    def github(url, timeout=3, headers=None):
        asked.append(url)
        if "head_sha=" in url:
            assert sha in url
            return 200, json.dumps({"workflow_runs": [
                {"id": 7, "path": ".github/workflows/ci.yml", "status": "completed", "conclusion": "success"}]})
        if "status=failure" in url:
            return 200, json.dumps({"workflow_runs": [
                {"id": 5, "path": ".github/workflows/ci.yml", "status": "completed", "conclusion": "failure"}]})
        return 404, "{}"

    res = trials.check_conveyor(dest, getter=github)
    assert all(c.ok for c in res), [(c.label, c.detail) for c in res if not c.ok]
    assert all(u.startswith("https://api.github.com/repos/forge/tallow-scales/") for u in asked)

    # .env committed, and a run that failed on the latest commit
    (dest / ".gitignore").write_text("")
    _git(dest, "add", "-f", ".env")
    _git(dest, "commit", "-m", "oops")

    def red(url, timeout=3, headers=None):
        if "head_sha=" in url:
            return 200, json.dumps({"workflow_runs": [
                {"id": 9, "path": ".github/workflows/ci.yml", "status": "completed", "conclusion": "failure"}]})
        return 200, json.dumps({"workflow_runs": []})

    res = {c.label: c for c in trials.check_conveyor(dest, getter=red)}
    assert not res[".env is not committed"].ok
    assert "failure" in res["Your latest commit's run is green on GitHub"].detail
    assert not res["You've seen a broken test turn the run red"].ok
    assert res["It's a git repository with a GitHub origin"].ok


@pytest.mark.skipif(os.environ.get("SHELL_SPIRE_REAL_DOCKER") != "1", reason="set SHELL_SPIRE_REAL_DOCKER=1")
def test_crate_with_real_docker(tmp_path):
    dest, _ = trials.make_workspace(tmp_path / "ts")
    (dest / "Dockerfile").write_text(MODEL_DOCKERFILE)
    (dest / ".dockerignore").write_text(".env\n.git\n")
    res = {c.label: c for c in trials.check_crate(dest)}
    for label, c in res.items():
        if label != "It's pushed to a registry with a version tag":
            assert c.ok, (label, c.detail)
    (dest / ".dockerignore").write_text("")
    res = {c.label: c for c in trials.check_crate(dest)}
    assert not res["No .env and no .git inside the image"].ok


# ---------------------------------------------------------------- the Hive Trial
def _container(liveness_path="/health"):
    return {"name": "tallow-scales", "image": "tallow-scales:1.0.0", "ports": [{"containerPort": 8000}],
            "readinessProbe": {"httpGet": {"path": "/health", "port": 8000}},
            "livenessProbe": {"httpGet": {"path": liveness_path, "port": 8000}},
            "resources": {"requests": {"cpu": "100m", "memory": "64Mi"}, "limits": {"memory": "128Mi"}}}


def _rs(name, rev, liveness="/health", history=None):
    ann = {"deployment.kubernetes.io/revision": str(rev)}
    if history:
        ann["deployment.kubernetes.io/revision-history"] = history
    return {"metadata": {"name": name, "annotations": ann,
                         "ownerReferences": [{"kind": "Deployment", "name": "tallow-scales"}]},
            "spec": {"template": {"spec": {"containers": [_container(liveness)]}}}}


class FakeKubectl:
    """Answers the read-only kubectl calls check_hive makes, from a dict of objects."""

    def __init__(self, context="kind-kind", ready=2, rs=None, restarts=0, svc_selector=None, endpoints=2):
        self.context, self.calls = context, []
        self.objects = {
            "nodes": {"items": [{"metadata": {"name": "kind-control-plane"}}]},
            "deployments": {"items": [{
                "metadata": {"name": "tallow-scales", "namespace": "default",
                             "annotations": {"deployment.kubernetes.io/revision": str(max(
                                 [int(r["metadata"]["annotations"]["deployment.kubernetes.io/revision"])
                                  for r in (rs or [])] or [1]))}},
                "spec": {"replicas": 2, "template": {"metadata": {"labels": {"app": "tallow-scales"}},
                                                     "spec": {"containers": [_container()]}}},
                "status": {"readyReplicas": ready}}]},
            "services": {"items": [{"metadata": {"name": "tallow-scales"},
                                    "spec": {"selector": svc_selector or {"app": "tallow-scales"}}}]},
            "endpoints": {"subsets": [{"addresses": [{"ip": f"10.244.0.{i}"} for i in range(endpoints)]}]},
            "replicasets": {"items": rs or [_rs("tallow-scales-a", 1)]},
            "pods": {"items": [{"metadata": {"name": "tallow-scales-a-x1",
                                             "ownerReferences": [{"name": (rs or [_rs("tallow-scales-a", 1)])[-1]
                                                                  ["metadata"]["name"]}]},
                                "status": {"containerStatuses": [{"restartCount": restarts}]}}]},
            "events": {"items": []},
        }

    def __call__(self, args, cwd=None, timeout=60, input_bytes=None):
        self.calls.append(args)
        assert args[0] == "kubectl"
        assert not any(a in args for a in ("apply", "delete", "create", "edit", "patch", "scale")), args
        if args[1] == "version":
            return 0, "Client Version: v1.31.0", ""
        if args[1:3] == ["config", "current-context"]:
            return 0, self.context + "\n", ""
        if args[1] == "get":
            return 0, json.dumps(self.objects[args[2]]), ""
        return 1, "", "unexpected"


def test_hive_refuses_a_remote_context(tmp_path):
    out = trials.check_hive(tmp_path, runner=FakeKubectl(context="harbour-prod"))
    assert out[1].status == "fail" and "local" in out[1].detail
    assert all(c.status == "skip" for c in out[2:])
    assert trials.is_local_context("kind-kind") and trials.is_local_context("docker-desktop")
    assert not trials.is_local_context("arn:aws:eks:eu-west-1:123:cluster/prod")


def test_hive_a_fresh_deploy_still_has_the_bad_day_to_go(tmp_path):
    (tmp_path / "k8s").mkdir()
    (tmp_path / "k8s" / "deployment.yaml").write_text("kind: Deployment\n")
    out = {c.label: c for c in trials.check_hive(tmp_path, runner=FakeKubectl())}
    assert len(out) == 10
    assert out["The tallow-scales deployment has at least 2 ready replicas"].ok
    assert out["A Service sends traffic to its ready pods"].ok
    assert not out["You broke a probe and watched it restart"].ok
    assert not out["It has been rolled out at least 3 times"].ok
    assert not out["You rolled it back"].ok


def test_hive_the_whole_trial_passes(tmp_path):
    (tmp_path / "k8s").mkdir()
    (tmp_path / "k8s" / "deployment.yaml").write_text("kind: Deployment\n")
    history = [_rs("tallow-scales-b", 2, liveness="/nope"), _rs("tallow-scales-c", 3),
               _rs("tallow-scales-a", 4, history="1")]  # 1.0.0 came back as revision 4: a rollback
    out = trials.check_hive(tmp_path, runner=FakeKubectl(rs=history))
    assert all(c.ok for c in out), [(c.label, c.detail) for c in out if not c.ok]


def test_hive_explains_a_service_that_selects_nothing(tmp_path):
    out = {c.label: c for c in trials.check_hive(tmp_path, runner=FakeKubectl(svc_selector={"app": "scales"}))}
    svc = out["A Service sends traffic to its ready pods"]
    assert not svc.ok and "selects" in svc.detail
    assert not out["Your manifests are in the k8s folder"].ok
