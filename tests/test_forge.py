"""The Forge Isles' simulators: git, docker, make, the config checker and the shipment simulation."""
from game.learning import shipsim
from game.learning.configcheck import ConfigProblem, load_workflow, triggers
from game.learning.shell import build_fs, check_state, judge_line


def run(fs, line):
    out, ok = fs.run(line)
    return out, ok


# ---------------------------------------------------------------- git
def test_git_commit_branch_merge_conflict():
    fs = build_fs({"git": {"commits": [{"msg": "Start", "files": {"fees.txt": "fee 5\n"}}]}})
    run(fs, "git switch -c harbour")
    run(fs, "echo 'fee 6' > fees.txt && git commit -am 'Fee to 6'")
    run(fs, "git switch main")
    run(fs, "echo 'fee 8' > fees.txt && git commit -am 'Fee to 8'")
    out, ok = run(fs, "git merge harbour")
    assert not ok and "CONFLICT" in out
    assert "<<<<<<< HEAD" in fs.get("fees.txt").content
    out, ok = run(fs, "git commit -m x")
    assert not ok and "unmerged" in out
    run(fs, "echo 'fee 7' > fees.txt && git add fees.txt && git commit -m 'Merge harbour'")
    assert check_state(fs, {"git": {"branch": {"main": {"files": {"fees.txt": "fee 7\n"}, "parent_count": 2}},
                                    "clean": True}}, "")[0]


def test_git_push_rejected_then_pull_rebase():
    fs = build_fs({"git": {"commits": [{"msg": "Start", "files": {"a": "1\n"}}], "remote": True, "upstream": True,
                           "remote_commits": [{"msg": "Theirs", "files": {"b": "2\n"}}],
                           "after": [{"msg": "Mine", "files": {"c": "3\n"}}]}})
    out, ok = run(fs, "git push")
    assert not ok and "rejected" in out
    run(fs, "git pull --rebase")
    out, ok = run(fs, "git push")
    assert ok
    assert check_state(fs, {"git": {"branch": {"main": {"has": ["Theirs", "Mine"], "linear": True}},
                                    "remote": {"main": {"same_as_local": "main"}}}}, "")[0]


def test_git_commit_path_only_commits_that_file():
    fs = build_fs({"git": {"commits": [{"msg": "S", "files": {"p": "1\n", "n": "1\n"}}],
                           "worktree": {"p": "2\n", "n": "2\n"}}})
    run(fs, "git commit p -m 'Only p'")
    ok, why = check_state(fs, {"git": {"branch": {"main": {"tip": "Only p", "files": {"p": "2\n", "n": "1\n"}}},
                                       "unstaged": ["n"]}}, "")
    assert ok, why


def test_git_revert_and_reflog():
    fs = build_fs({"git": {"commits": [{"msg": "Good", "files": {"s": "ok\n"}}, {"msg": "Bad", "files": {"s": "x\n"}}]}})
    run(fs, "git revert HEAD --no-edit")
    assert fs.get("s").content == "ok\n"
    out, _ = run(fs, "git reflog")
    assert "revert" in out.lower() or "commit" in out


def test_gitignore_and_check_ignore():
    fs = build_fs({"git": {"commits": [{"msg": "S", "files": {".gitignore": "*.log\nbuild/\n"}}],
                           "worktree": {"app.log": "x", "build/a.o": "y", "main.c": "z"}}})
    out, _ = run(fs, "git status -s")
    assert "main.c" in out and "app.log" not in out and "build" not in out


def test_multi_step_puzzles_peek_until_solved():
    check = {"git": {"head": "main", "branch": {"main": {"has": ["Feature"]}}}}
    fs = build_fs({"git": {"commits": [{"msg": "S", "files": {"a": "1\n"}},
                                       {"branch": "f", "from": "main", "msg": "Feature", "files": {"b": "1\n"}}],
                           "head": "main"}})
    assert judge_line(fs, check, "git log --oneline --all")[0] == "peek"
    assert judge_line(fs, check, "git checkout f")[0] == "peek"  # a step, not a failure
    assert judge_line(fs, check, "git checkout main")[0] == "peek"
    assert judge_line(fs, check, "git merge f")[0] == "correct"


# ---------------------------------------------------------------- docker
APP = {"/home/hero/app/app.py": "# listens: 8000\n# responds: The lantern is lit\n",
       "/home/hero/app/requirements.txt": "flask==3.0.3\n"}
GOOD = ("FROM python:3.12-slim\nWORKDIR /app\nCOPY requirements.txt .\nRUN pip install --no-cache-dir -r "
        "requirements.txt\nCOPY app.py .\nRUN useradd -m lamp\nUSER lamp\nCMD [\"python\", \"app.py\"]\n")


def test_docker_build_cache_run_and_curl():
    fs = build_fs({"cwd": "/home/hero/app", "files": {**APP, "/home/hero/app/Dockerfile": GOOD}})
    out, ok = run(fs, "docker build -t lantern:1 .")
    assert ok, out
    run(fs, "echo '# edit' >> app.py")
    out, _ = run(fs, "docker build -t lantern:1 .")
    assert "CACHED [4/" in out  # the install came from the cache
    run(fs, "docker run -d --name lamp -p 8080:8000 lantern:1")
    out, ok = run(fs, "curl localhost:8080")
    assert ok and "lantern is lit" in out
    out, _ = run(fs, "docker exec lamp whoami")
    assert out.strip() == "lamp"
    assert check_state(fs, {"docker": {"image": {"ref": "lantern:1", "max_mb": 200, "non_root": True},
                                       "serves": {8080: "lantern"}}}, "")[0]


def test_docker_wrong_port_and_missing_env():
    fs = build_fs({"cwd": "/home/hero/app", "files": {
        **APP, "/home/hero/app/app.py": "# needs-env: KEY\n# listens: 8000\n",
        "/home/hero/app/Dockerfile": "FROM python:3.12-slim\nWORKDIR /app\nCOPY app.py .\nCMD [\"python\", \"app.py\"]\n"}})
    run(fs, "docker build -t a:1 .")
    run(fs, "docker run -d --name a a:1")
    out, _ = run(fs, "docker logs a")
    assert "KEY" in out
    run(fs, "docker run -d --name b -e KEY=1 -p 9090:80 a:1")
    out, ok = run(fs, "curl localhost:9090")
    assert not ok and "8000" in out


def test_docker_push_needs_login_and_namespace():
    fs = build_fs({"cwd": "/home/hero/app", "files": {**APP, "/home/hero/app/Dockerfile": GOOD}})
    run(fs, "docker build -t lantern:1 .")
    out, ok = run(fs, "docker push lantern:1")
    assert not ok
    run(fs, "docker tag lantern:1 registry.tallow.port/forge/lantern:1")
    run(fs, "docker login registry.tallow.port")
    out, ok = run(fs, "docker push registry.tallow.port/forge/lantern:1")
    assert ok and "digest" in out


# ---------------------------------------------------------------- make
MK = ("app: main.o util.o\n\tgcc -o app main.o util.o\n\n%.o: %.c\n\tgcc -c $< -o $@\n\n.PHONY: clean\n"
      "clean:\n\trm -f *.o app\n")


def test_make_rebuilds_only_what_changed():
    fs = build_fs({"cwd": "/home/hero/b", "files": {"/home/hero/b/Makefile": MK, "/home/hero/b/main.c": "x\n",
                                                   "/home/hero/b/util.c": "y\n"}})
    out, ok = run(fs, "make")
    assert ok and out.count("gcc") == 3
    out, _ = run(fs, "make")
    assert "up to date" in out
    run(fs, "touch util.c")
    out, _ = run(fs, "make")
    assert "util.c" in out and "main.c" not in out
    out, ok = run(fs, "make clean")
    assert ok and fs.get("app") is None


def test_make_errors():
    fs = build_fs({"cwd": "/home/hero/b", "files": {"/home/hero/b/Makefile": "a:\n    echo hi\nb: missing.c\n\tcat missing.c\n"}})
    out, ok = run(fs, "make b")
    assert not ok and "No rule to make target 'missing.c'" in out


# ---------------------------------------------------------------- the config checker
def test_workflow_triggers():
    wf = load_workflow("on:\n  push:\n    branches: [main]\n    tags: ['v*']\njobs:\n  t:\n    runs-on: x\n    steps:\n"
                       "      - run: make\n")
    assert triggers(wf, "push", "main")
    assert not triggers(wf, "push", "feature")
    assert triggers(wf, "push", tag="v1.0")
    assert not triggers(wf, "pull_request", "main")


def test_config_problem_reports_each_rule():
    p = ConfigProblem("t", "workflow", "ci.yml", "", "", [
        {"rule": "triggers", "event": "pull_request", "branch": "main"},
        {"rule": "step", "uses": "actions/checkout"}, {"rule": "no_plaintext_secrets"}])
    v = p.judge("on: [pull_request]\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: make\n        env:\n"
                "          TOKEN: ghp_abcdefghijklmnopqrstuvwxyz0123\n")
    assert not v.passed and v.tests == 1 and v.total == 3
    assert any("checkout" in d for d in v.details) and any("plain text" in d for d in v.details)
    v = p.judge("on: [pull_request]\njobs:\n  t:\n    runs-on: x\n    steps:\n      - uses: actions/checkout@v4\n")
    assert v.passed


def test_dockerfile_rules():
    ctx = {"app.py": "# listens: 8000\n", "requirements.txt": "flask==3.0.3\n"}
    p = ConfigProblem("d", "dockerfile", "Dockerfile", "", "", [
        {"rule": "max_mb", "mb": 200}, {"rule": "non_root"}, {"rule": "cache_friendly", "change": "app.py"},
        {"rule": "runs", "port": 8000}], ctx)
    bad = p.judge("FROM python:3.12\nCOPY . .\nRUN pip install -r requirements.txt\nCMD [\"python\", \"app.py\"]\n")
    assert not bad.passed and bad.tests == 1
    assert p.judge(GOOD).passed


# ---------------------------------------------------------------- the shipment simulation
def test_shipment_canary_contains_a_slow_leak():
    spec = shipsim.Spec.from_dict({"changes": [{"name": "Cart", "problem": "memory_leak"}],
                                   "requirements": {"max_blast": 300}})
    base = ["checkout", "unit", "build", "push", "deploy_prod"]
    assert not shipsim.evaluate(spec, shipsim.Pipeline.from_dict({"stages": base})).ok
    short = shipsim.Pipeline.from_dict({"stages": base, "strategy": "canary", "canary_watch": 15, "rollback": "auto"})
    assert not shipsim.evaluate(spec, short).ok  # the watch ends before the leak shows
    long = shipsim.Pipeline.from_dict({"stages": base, "strategy": "canary", "canary_percent": 5,
                                       "canary_watch": 150, "rollback": "auto"})
    assert shipsim.evaluate(spec, long).ok


def test_shipment_stage_order_matters():
    spec = shipsim.Spec.from_dict({"changes": [{"name": "Lib", "problem": "vulnerable_dep"}],
                                   "requirements": {"no_vulnerable_in_prod": True}})
    rep = shipsim.evaluate(spec, shipsim.Pipeline.from_dict({"stages": ["checkout", "scan", "build", "push", "deploy_prod"]}))
    assert not rep.ok and any("Build image" in e for e in rep.order_errors)
    rep = shipsim.evaluate(spec, shipsim.Pipeline.from_dict({"stages": ["checkout", "build", "scan", "push", "deploy_prod"]}))
    assert rep.ok
