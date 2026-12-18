"""Generators for the Forge Isles: DevOps Tiers 5-9 (delivery, Terraform, Kubernetes, observability,
security and cost).

As in generators_ops, answers come from running the simulators (Terraform plans, the cluster,
the shipment simulation) wherever one exists.
"""
from __future__ import annotations

import math

from .generators import gen, mc
from .shell import build_fs

SERVICES = ["scales", "ledger", "tides", "charts", "beacon", "manifest", "ferry", "survey"]


def _est(prompt, answer, unit, explanation, tolerance=0.1, difficulty=2):
    return {"type": "estimate", "prompt": prompt, "answer": answer, "tolerance": tolerance, "unit": unit,
            "explanation": explanation, "difficulty": difficulty}


# ================================================================ Tier 5: delivery
@gen("ops.cd.strategies")
def which_strategy(r):
    cases = [
        ("Rollback must be one instant switch, and you can afford a second full fleet for an hour.", "Blue-green"),
        ("You want only 5% of users to see the new version first, watched by alerts.", "Canary"),
        ("There's no spare capacity at all; replace servers a few at a time.", "Rolling"),
        ("It's a nightly batch worker nobody waits on; downtime between versions doesn't matter.", "All at once"),
    ]
    situation, answer = r.choice(cases)
    return mc(r, situation + " Which rollout strategy fits?", answer,
              ["Blue-green", "Canary", "Rolling", "All at once"],
              "Blue-green: instant switch, double capacity. Canary: a watched slice first. Rolling: in place, a batch "
              "at a time. All at once: simplest, when a gap is acceptable.", difficulty=2)


@gen("ops.cd.rollback")
def canary_harm(r):
    from .shipsim import Pipeline, Spec, evaluate
    pct = r.choice([1, 5, 10, 25])
    auto = r.random() < 0.5
    p = Pipeline.from_dict({"stages": ["checkout", "unit", "build", "push", "deploy_prod"], "strategy": "canary",
                            "canary_percent": pct, "canary_watch": 15, "rollback": "auto" if auto else "manual"})
    rep = evaluate(Spec.from_dict({"changes": [{"name": "Cart", "problem": "ui_bug"}], "requirements": {}}), p)
    return mc(r, f"A broken button ships as a {pct}% canary, watched for 15 minutes, with "
                 f"{'automatic' if auto else 'manual'} rollback (people notice in about 45 minutes). Who sees it?",
              f"Only the {pct}% canary, for a few minutes" if rep.journeys[0].caught_at == "release" else
              "Everyone: the canary widens before anyone notices",
              [f"Only the {pct}% canary, for a few minutes", "Everyone: the canary widens before anyone notices",
               "Nobody: the tests catch it", "Only staff"],
              "Automatic rollback reacts within the watch; a person noticing after 45 minutes is too late for a "
              "15-minute watch.", difficulty=2)


# ================================================================ Tier 6: Terraform
_TF_BASE = ('resource "isles_server" "web" {{\n  name  = "web-1"\n  size  = "{size}"\n  image = "{image}"\n}}\n\n'
            'resource "isles_bucket" "maps" {{\n  name       = "{bucket}"\n  versioning = {ver}\n}}\n')


@gen("ops.iac.plan")
def read_plan_summary(r):
    before = {"size": "small", "image": "tallow-os-2", "bucket": "chart-maps", "ver": "false"}
    after = dict(before)
    change = r.choice(["size", "image", "bucket", "ver", "size+image"])
    if "size" in change:
        after["size"] = r.choice(["medium", "large"])
    if "image" in change:
        after["image"] = "tallow-os-3"
    if change == "bucket":
        after["bucket"] = "survey-maps"
    if change == "ver":
        after["ver"] = "true"
    fs = build_fs({"files": {"/home/hero/infra/main.tf": _TF_BASE.format(**before)}, "cwd": "/home/hero/infra",
                   "tf": {"apply": True, "after_files": {"/home/hero/infra/main.tf": _TF_BASE.format(**after)}}})
    out = fs.run("terraform plan")[0]
    summary = next(ln for ln in out.splitlines() if ln.startswith("Plan:"))
    diff = "\n".join(f"- {k}: {before[k]} -> {after[k]}" for k in before if before[k] != after[k])
    wrong = ["Plan: 0 to add, 1 to change, 0 to destroy.", "Plan: 1 to add, 0 to change, 1 to destroy.",
             "Plan: 0 to add, 2 to change, 0 to destroy.", "Plan: 2 to add, 0 to change, 2 to destroy.",
             "Plan: 1 to add, 1 to change, 0 to destroy."]
    return mc(r, "The web server and maps bucket are already applied. You change:\n" + diff +
              "\nWhat will terraform plan say?", summary, wrong,
              "A server's size and a bucket's versioning change in place (~). A server's image and a bucket's name "
              "force replacement (-/+), which counts as 1 to add and 1 to destroy.", difficulty=2)


@gen("ops.iac.replace")
def forces_replacement(r):
    cases = [("isles_server", "size", False), ("isles_server", "image", True), ("isles_server", "zone", True),
             ("isles_server", "tags", False), ("isles_db", "engine", True), ("isles_db", "size", False),
             ("isles_db", "storage_gb", False), ("isles_bucket", "name", True), ("isles_bucket", "versioning", False),
             ("isles_network", "cidr", True)]
    rtype, attr, forces = r.choice(cases)
    return mc(r, f"You change the {attr} of an existing {rtype}. What does the plan do?",
              "Destroy it and create a replacement (-/+)" if forces else "Update it in place (~)",
              ["Destroy it and create a replacement (-/+)", "Update it in place (~)", "Nothing", "Refuse to plan"],
              f"For {rtype}, {attr} {'cannot' if forces else 'can'} change on a live object. The plan marks forced "
              "replacements with # forces replacement: read for it before every apply.", n=3, difficulty=2)


# ================================================================ Tier 7: Kubernetes
@gen("ops.k8s.scaling")
def hpa_math(r):
    pods = r.randint(2, 8)
    target = r.choice([50, 60, 70, 80])
    actual = r.choice([x for x in range(30, 151, 10) if x != target])
    desired = max(1, math.ceil(pods * actual / target))
    return _est(f"{pods} pods average {actual}% CPU of their request; the autoscaler targets {target}%. "
                "How many pods will it ask for (before min/max)?", desired, "pods",
                f"ceil({pods} × {actual} / {target}) = {desired}.", tolerance=0)


@gen("ops.k8s.resources")
def pods_fit(r):
    nodes = r.randint(2, 5)
    node_cpu = r.choice([2000, 4000])
    req = r.choice([250, 500, 750, 1000])
    per = node_cpu // req
    return _est(f"{nodes} nodes each have {node_cpu}m of CPU for pods. How many pods requesting {req}m fit?",
                per * nodes, "pods", f"Each node fits {node_cpu} // {req} = {per} (whole pods only); "
                f"{nodes} nodes fit {per * nodes}. Scheduling counts requests, not use.", tolerance=0)


@gen("ops.k8s.pods")
def read_status(r):
    from .kubesim import IMAGES  # noqa: F401  (the cluster's images)
    cases = [
        ("tallow/scales:9.9", "", "ImagePullBackOff", "the image tag doesn't exist"),
        ("tallow/scales:1.2", "", "CrashLoopBackOff", "the app crashes as it starts"),
        ("tallow/beacon:1.0", "          resources: {limits: {memory: 256Mi}}\n", "CrashLoopBackOff",
         "it's killed for using more memory than its limit (OOMKilled)"),
        ("tallow/scales:1.0", "          resources: {requests: {cpu: 5000m}}\n", "Pending",
         "no node has 5 cores free for its request"),
    ]
    image, extra, status, why = r.choice(cases)
    name = "app"
    manifest = (f"apiVersion: apps/v1\nkind: Deployment\nmetadata: {{name: {name}}}\nspec:\n  replicas: 1\n"
                f"  selector: {{matchLabels: {{app: {name}}}}}\n  template:\n    metadata: {{labels: {{app: {name}}}}}\n"
                f"    spec:\n      containers:\n        - name: {name}\n          image: {image}\n{extra}")
    fs = build_fs({"files": {"/home/hero/d.yaml": manifest}, "k8s": {"apply": ["/home/hero/d.yaml"]}})
    shown = fs.run("kubectl get pods")[0]
    got = shown.splitlines()[1].split()[2]
    assert got == status, (got, status)
    same_status = {c[3] for c in cases if c[2] == status and c[3] != why}  # can't tell these apart from get pods
    return mc(r, f"kubectl get pods shows the pod below as {status}. Which of these explains it?", why,
              [w for w in ["the image tag doesn't exist", "the app crashes as it starts",
                           "it's killed for using more memory than its limit (OOMKilled)",
                           "no node has 5 cores free for its request", "it's waiting for a free node name"]
               if w not in same_status],
              f"{status}: {why}. kubectl describe pod shows the events that confirm it.", difficulty=2, code=shown)


# ================================================================ Tier 8: observability
@gen("ops.obs.slo")
def error_budget(r):
    slo = r.choice([99.0, 99.5, 99.9, 99.95, 99.99])
    days = r.choice([7, 28, 30])
    minutes = days * 24 * 60 * (100 - slo) / 100
    return _est(f"An SLO of {slo}% over {days} days. How many minutes of full outage does the error budget allow?",
                round(minutes, 1), "minutes",
                f"{days} days = {days * 1440:,} minutes; {100 - slo:.2f}% of that is about {minutes:.1f} minutes.",
                tolerance=0.1)


@gen("ops.obs.dashboards")
def triage(r):
    svc = r.choice(SERVICES)
    kind = r.choice(["deploy", "config", "traffic", "flag"])
    n = 30
    at = r.randint(10, 20)
    other = r.choice([x for x in range(3, 27) if abs(x - at) > 4])
    ver = f"{r.randint(1, 4)}.{r.randint(0, 9)}.{r.randint(0, 9)}"
    events = []
    errors = {"n": n, "base": 0.3, "noise": 0.3}
    traffic = {"n": n, "base": 200, "noise": 0.05}
    latency = {"n": n, "base": 140, "noise": 0.06}
    noise_event = r.choice([f"deploy docs-site 0.{r.randint(2, 9)}.0", "flag dark_mode on", "cron: nightly report"])
    if kind == "deploy":
        events = [{"at": at, "text": f"deploy {svc} {ver}"}, {"at": other, "text": noise_event}]
        errors["at"] = {at: r.choice([6, 9, 14])}
        correct = f"The {svc} {ver} deploy"
        logs = [f"{svc} {ver} started", f"ERROR {svc} handler: KeyError 'tariff'"]
    elif kind == "config":
        events = [{"at": at, "text": f"config: {svc} TIMEOUT_MS 3000 -> 30"}, {"at": other, "text": noise_event}]
        errors["at"] = {at: r.choice([8, 12])}
        correct = f"The {svc} TIMEOUT_MS change"
        logs = [f"ERROR {svc}: upstream timed out after 30ms"]
    elif kind == "flag":
        events = [{"at": at, "text": f"flag {svc}_fast_path on (50%)"}, {"at": other, "text": noise_event}]
        errors["at"] = {at: r.choice([4, 6])}
        correct = f"The {svc}_fast_path flag"
        logs = [f"ERROR {svc}: fast_path returned None"]
    else:
        events = [{"at": other, "text": noise_event}]
        traffic["ramp"] = {at: 640}
        latency["ramp"] = {at: 2100}
        correct = "Traffic outgrew capacity"
        logs = [f"WARN {svc}: worker pool exhausted, queueing request"]
    events.sort(key=lambda e: e["at"])
    from .incidents import clock
    stamp = [clock("13:40", at + k) for k in range(len(logs))]
    dash = {"start": "13:40", "series": [{"name": "5xx %", "values": errors, "warn": 2, "unit": "%"},
                                         {"name": "p99 ms", "values": latency},
                                         {"name": "req/s", "values": traffic}],
            "events": events, "logs": [f"{t}:0{k} {ln}" for k, (t, ln) in enumerate(zip(stamp, logs))]}
    options = [f"The {svc} {ver} deploy", f"The {svc} TIMEOUT_MS change", f"The {svc}_fast_path flag",
               "Traffic outgrew capacity", f"The change \"{noise_event}\""]
    m = mc(r, f"The {svc} service is in trouble. What's the most likely cause?", correct,
           [o for o in options if o != correct],
           "Find when it started, line it up with what changed just then, and confirm in the logs. "
           + ("Here errors jumped at that change." if kind != "traffic" else
              "Here nothing changed: traffic climbed and latency followed it, so it's capacity."), difficulty=2)
    m["dashboard"] = dash
    return m


@gen("ops.obs.logs")
def count_errors(r):
    routes = ["/weigh", "/convert", "/health", "/tariff"]
    lines, n = [], 0
    for i in range(r.randint(8, 14)):
        route = r.choice(routes)
        bad = route != "/health" and r.random() < 0.4
        n += bad
        lines.append(f"t=14:{i:02d} level={'error' if bad else 'info'} route={route} status={500 if bad else 200}")
    if n == 0:
        lines[1] = "t=14:01 level=error route=/weigh status=500"
        n = 1
    return {"type": "shell", "difficulty": 1, "prompt": "How many error lines are in app.log? Count them.",
            "setup": {"cwd": "/var/log/scales", "files": {"/var/log/scales/app.log": "\n".join(lines) + "\n"}},
            "check": {"output_equals": str(n)},
            "accepted_examples": ["grep -c level=error app.log"],
            "explanation": "grep -c counts matching lines. Match the field (level=error), not just the word."}


# ================================================================ Tier 9: security and cost
@gen("ops.sec.least_priv")
def policy_decision(r):
    from .configcheck import policy_allows
    bucket = r.choice(["tide-logs", "charts", "ledger-backups"])
    allow_actions = r.choice([["s3:GetObject"], ["s3:Get*"], ["s3:GetObject", "s3:PutObject"], ["s3:*"]])
    deny = r.random() < 0.5
    pol = {"Statement": [{"Effect": "Allow", "Action": allow_actions, "Resource": f"arn:aws:s3:::{bucket}/*"}]}
    if deny:
        pol["Statement"].append({"Effect": "Deny", "Action": "s3:*", "Resource": f"arn:aws:s3:::{bucket}/private/*"})
    action = r.choice(["s3:GetObject", "s3:PutObject", "s3:DeleteObject"])
    key = r.choice(["2026/12/16.log", "private/keys.txt"]) if deny else "2026/12/16.log"
    res = f"arn:aws:s3:::{bucket}/{key}"
    ok = policy_allows(pol, action, res)
    import json
    shown = json.dumps(pol, indent=1)
    return mc(r, f"Under this policy, may the role do {action} on {res}?", "Yes" if ok else "No",
              ["Yes", "No"],
              "Nothing is allowed unless a statement allows it (wildcards like s3:Get* match by prefix), and any "
              "matching Deny wins over every Allow.", n=2, difficulty=2, code=shown)


@gen("ops.cost.rightsize")
def saving(r):
    n = r.randint(3, 20)
    sizes = [("xlarge", 96), ("large", 48), ("medium", 24), ("small", 12)]
    i = r.randint(0, 2)
    j = r.randint(i + 1, 3)
    (a, pa), (b, pb) = sizes[i], sizes[j]
    return _est(f"{n} servers run as {a} ({pa} gold a month each) but would be fine as {b} ({pb} each). "
                "Monthly saving, in gold?", n * (pa - pb), "gold", f"{n} × ({pa} − {pb}) = {n * (pa - pb)}.",
                tolerance=0.05)
