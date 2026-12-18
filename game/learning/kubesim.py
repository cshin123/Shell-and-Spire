"""A simulated Kubernetes cluster, for the Forge Isles' Hive Docks (Tier 7) and the Burning Fleet.

`kubectl apply` really reads your manifests. Pods start, fail their probes, crash-loop, get
OOM-killed or wait in Pending according to what the manifest says and what the image does.
What an image does is described once, in IMAGES (or a challenge's `setup: k8s: images:`):

    listens: 8000            the app serves HTTP on this port inside the pod
    health: /health          the one path that answers 200 (anything else: 404)
    responds: '{"ok": 1}'    what a request to the health path gets back
    start: 5                 seconds before it starts listening
    memory: 90               MB it uses (more than its memory limit: OOMKilled)
    cpu: 100                 millicores it uses per pod at normal load
    needs_env: [DB_URL]      it crashes at start without these variables
    crash: "message"         it always crashes at start, with this last log line
    errors: 0.3              the share of requests it fails with a 500 (a bad release that still runs)

Time doesn't pass on its own: every object settles at once into the state it would reach after a
minute or two, so `kubectl get pods` right after `apply` shows what you'd see a little later.

KubeMixin plugs into FileSystem and provides `kubectl` (and extends `curl` to port-forwards).
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import posixpath
import re
from dataclasses import dataclass, field

import yaml

from .shellcore import Res, ShellError

IMAGES = {
    "tallow/scales:1.0": {"listens": 8000, "health": "/health", "responds": '{"status": "ok", "version": "1.0"}',
                          "start": 3, "memory": 90, "cpu": 100},
    "tallow/scales:1.1": {"listens": 8000, "health": "/health", "responds": '{"status": "ok", "version": "1.1"}',
                          "start": 3, "memory": 95, "cpu": 100},
    "tallow/scales:1.2": {"listens": 8000, "health": "/health", "crash": "ModuleNotFoundError: No module named 'yaml'"},
    "tallow/scales:2.0": {"listens": 8000, "health": "/health", "responds": '{"status": "ok", "version": "2.0"}',
                          "start": 40, "memory": 180, "cpu": 150},
    "tallow/ledger:3.1": {"listens": 9000, "health": "/healthz", "responds": "ledger ok", "start": 5, "memory": 200,
                          "cpu": 200, "needs_env": ["DB_URL"]},
    "tallow/beacon:1.0": {"listens": 8080, "health": "/ready", "responds": "beacon lit", "start": 2, "memory": 600,
                          "cpu": 250},
    "nginx:1.27": {"listens": 80, "health": "/", "responds": "Welcome to nginx!", "start": 1, "memory": 20, "cpu": 20},
    "nginx:1.27-alpine": {"listens": 80, "health": "/", "responds": "Welcome to nginx!", "start": 1, "memory": 15,
                          "cpu": 20},
    "redis:7": {"listens": 6379, "health": "", "responds": "+PONG", "start": 1, "memory": 30, "cpu": 30},
    "postgres:16": {"listens": 5432, "health": "", "responds": "postgres ready", "start": 4, "memory": 120, "cpu": 50,
                    "needs_env": ["POSTGRES_PASSWORD"]},
}
NODE_CPU, NODE_MEM = 2000, 4096  # millicores and MiB a node can give to pods
NODES = ["hive-node-1", "hive-node-2", "hive-node-3"]
KINDS = {  # every spelling kubectl accepts -> the kind
    "pod": "Pod", "pods": "Pod", "po": "Pod",
    "deployment": "Deployment", "deployments": "Deployment", "deploy": "Deployment",
    "replicaset": "ReplicaSet", "replicasets": "ReplicaSet", "rs": "ReplicaSet",
    "service": "Service", "services": "Service", "svc": "Service",
    "endpoints": "Endpoints", "ep": "Endpoints",
    "configmap": "ConfigMap", "configmaps": "ConfigMap", "cm": "ConfigMap",
    "secret": "Secret", "secrets": "Secret",
    "horizontalpodautoscaler": "HorizontalPodAutoscaler", "horizontalpodautoscalers": "HorizontalPodAutoscaler",
    "hpa": "HorizontalPodAutoscaler",
    "ingress": "Ingress", "ingresses": "Ingress", "ing": "Ingress",
    "namespace": "Namespace", "namespaces": "Namespace", "ns": "Namespace",
    "node": "Node", "nodes": "Node", "no": "Node", "event": "Event", "events": "Event", "ev": "Event",
}
PLURAL = {"Pod": "pods", "Deployment": "deployments", "ReplicaSet": "replicasets", "Service": "services",
          "ConfigMap": "configmaps", "Secret": "secrets", "HorizontalPodAutoscaler": "horizontalpodautoscalers",
          "Ingress": "ingresses", "Namespace": "namespaces", "Endpoints": "endpoints"}
STORED = ("Deployment", "Service", "ConfigMap", "Secret", "HorizontalPodAutoscaler", "Ingress", "Pod")


def _h(*parts, n: int = 10) -> str:
    alphabet = "bcdfghjklmnpqrstvwxz2456789"
    d = hashlib.sha1("|".join(map(str, parts)).encode()).digest()
    return "".join(alphabet[b % len(alphabet)] for b in d[:n])


def cpu_m(v) -> int:
    """'500m' -> 500, '1' -> 1000, 0.25 -> 250."""
    if v is None:
        return 0
    s = str(v).strip()
    if s.endswith("m"):
        return int(float(s[:-1]))
    return int(float(s) * 1000)


def mem_mi(v) -> int:
    """'256Mi' -> 256, '1Gi' -> 1024, '500M' -> 476, a bare number of bytes -> MiB."""
    if v is None:
        return 0
    s = str(v).strip()
    units = {"Ki": 1 / 1024, "Mi": 1, "Gi": 1024, "Ti": 1024 * 1024, "K": 1000 / 1024 ** 2 * 1024,
             "M": 1000 ** 2 / 1024 ** 2, "G": 1000 ** 3 / 1024 ** 2}
    for u in ("Ki", "Mi", "Gi", "Ti", "K", "M", "G"):
        if s.endswith(u):
            return int(float(s[:-len(u)]) * units[u])
    return int(float(s) / 1024 ** 2)


def _age(seconds: int) -> str:
    if seconds < 120:
        return f"{seconds}s"
    if seconds < 7200:
        return f"{seconds // 60}m"
    return f"{seconds // 3600}h"


def match_labels(selector: dict | None, labels: dict | None) -> bool:
    if not selector:
        return False
    labels = labels or {}
    return all(labels.get(k) == v for k, v in selector.items())


def parse_selector(s: str) -> dict:
    out = {}
    for part in s.split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip().rstrip("=")] = v.strip().lstrip("=")
    return out


@dataclass
class PodState:
    phase: str = "Running"            # Pending | Running | Succeeded | Failed
    ready: bool = True
    reason: str = ""                  # CrashLoopBackOff, ImagePullBackOff, OOMKilled, ...
    restarts: int = 0
    logs: list = field(default_factory=list)
    events: list = field(default_factory=list)
    last_reason: str = ""             # the previous container's end (OOMKilled, Error)
    listens: int | None = None

    @property
    def status(self) -> str:
        return self.reason or self.phase


GROUPS = {"Deployment": "apps", "ReplicaSet": "apps", "HorizontalPodAutoscaler": "autoscaling",
          "Ingress": "networking.k8s.io", "NetworkPolicy": "networking.k8s.io"}


def _qual(kind: str) -> str:
    """kubectl names objects as kind.group: deployment.apps/scales, but service/scales."""
    g = GROUPS.get(kind)
    return f"{kind.lower()}.{g}" if g else kind.lower()


class Cluster:
    """One cluster (one kubectl context)."""

    def __init__(self, name: str, images: dict):
        self.name = name
        self.images = images
        self.clock = 600
        self.namespaces = {"default": self.clock - 3000, "kube-system": self.clock - 3000}
        self.objects: dict[tuple, dict] = {}      # (kind, ns, name) -> manifest
        self.created: dict[tuple, int] = {}
        self.history: dict[tuple, list] = {}      # deployment -> [{"rev", "template", "cause"}]
        self.pods: dict[tuple, dict] = {}         # (ns, name) -> {"owner", "rs", "template", "state", "node"}
        self.events: list[tuple] = []             # (ns, kind/name, type, reason, message)
        self.load: dict[tuple, int] = {}          # deployment -> total millicores of demand
        self.nodes = {n: {"cpu": NODE_CPU, "mem": NODE_MEM} for n in NODES}
        self.pod_names: dict[tuple, list] = {}    # replicaset -> its pods' names, kept stable

    # ----- objects -----
    def get(self, kind: str, ns: str, name: str) -> dict | None:
        return self.objects.get((kind, ns, name))

    def of_kind(self, kind: str, ns: str | None) -> list[dict]:
        return [o for (k, n, _), o in sorted(self.objects.items()) if k == kind and (ns is None or n == ns)]

    def event(self, ns: str, obj: str, reason: str, message: str, warn: bool = False):
        self.events.append((ns, obj, "Warning" if warn else "Normal", reason, message))

    def apply(self, manifest: dict, ns: str = "default", cause: str = "") -> str:
        """Create or update one object; returns kubectl's one-line report."""
        if not isinstance(manifest, dict) or "kind" not in manifest or "metadata" not in manifest:
            raise ShellError("error: error validating data: an object needs apiVersion, kind and metadata", 1)
        kind = manifest["kind"]
        meta = manifest["metadata"] or {}
        name = meta.get("name")
        if not name:
            raise ShellError(f"error: error validating data: {kind} has no metadata.name", 1)
        if kind == "Namespace":
            new = name not in self.namespaces
            self.namespaces.setdefault(name, self.clock)
            return f"namespace/{name} {'created' if new else 'unchanged'}"
        if kind not in STORED:
            raise ShellError(f'error: resource mapping not found for name: "{name}": no matches for kind "{kind}"', 1)
        ns = meta.get("namespace") or ns
        if ns not in self.namespaces:
            raise ShellError(f'Error from server (NotFound): namespaces "{ns}" not found', 1)
        _validate(manifest)
        m = copy.deepcopy(manifest)
        m["metadata"]["namespace"] = ns
        key = (kind, ns, name)
        old = self.objects.get(key)
        if old is not None and _spec(old) == _spec(m) and (old["metadata"].get("labels") == m["metadata"].get("labels")):
            return f"{_qual(kind)}/{name} unchanged"
        self.objects[key] = m
        self.created.setdefault(key, self.clock)
        if kind == "Deployment":
            self._deploy_changed(key, cause or (m["metadata"].get("annotations") or {}).get("kubernetes.io/change-cause", ""))
        elif kind == "Pod":
            self._make_pod(ns, name, None, None, m["spec"])
        self.settle()
        return f"{_qual(kind)}/{name} {'configured' if old else 'created'}"

    def delete(self, kind: str, ns: str, name: str) -> str:
        if kind == "Pod" and (ns, name) in self.pods:
            pod = self.pods.pop((ns, name))
            self.objects.pop(("Pod", ns, name), None)
            if pod["rs"]:  # its ReplicaSet makes a new one
                names = self.pod_names.get(pod["rs"], [])
                if name in names:
                    names[names.index(name)] = pod["rs"][2] + "-" + _h(name, self.clock, n=5)
                self.event(ns, f"replicaset/{pod['rs'][2]}", "SuccessfulCreate", "Created a replacement pod")
            self.settle()
            return f'pod "{name}" deleted'
        key = (kind, ns, name)
        if key not in self.objects:
            raise ShellError(f'Error from server (NotFound): {PLURAL.get(kind, kind.lower())} "{name}" not found', 1)
        del self.objects[key]
        self.history.pop(key, None)
        if kind == "Deployment":
            for pk in [k for k, p in self.pods.items() if p["owner"] == key]:
                del self.pods[pk]
        self.settle()
        return f'{kind.lower()} "{name}" deleted'

    # ----- deployments -----
    def _deploy_changed(self, key, cause: str):
        d = self.objects[key]
        tpl = copy.deepcopy(d["spec"]["template"])
        hist = self.history.setdefault(key, [])
        if hist and _same_template(hist[-1]["template"], tpl):
            return
        # a template seen before (an undo, or setting an old image again) moves that revision to the top
        prior = next((h for h in hist if _same_template(h["template"], tpl)), None)
        if prior:
            hist.remove(prior)
        rev = (hist[-1]["rev"] + 1) if hist else 1
        hist.append({"rev": rev, "template": tpl, "cause": cause or (prior["cause"] if prior else "")})
        d["metadata"].setdefault("annotations", {})["deployment.kubernetes.io/revision"] = str(rev)
        self.event(key[1], f"deployment/{key[2]}", "ScalingReplicaSet",
                   f"Scaled up replica set {self.rs_name(key, tpl)}")

    def rs_name(self, key, tpl) -> str:
        return f"{key[2]}-{_h(json.dumps(tpl, sort_keys=True), n=9)}"

    def replicas(self, d: dict) -> int:
        hpa = self._hpa_for(d)
        if hpa is not None:
            want = self.hpa_desired(hpa, d)
            if want is not None:
                return want
        r = d["spec"].get("replicas", 1)
        return int(1 if r is None else r)

    def settle(self):
        """Bring every deployment's pods to where a rollout would leave them."""
        for key, d in list(self.objects.items()):
            if key[0] != "Deployment":
                continue
            hist = self.history.get(key) or []
            if not hist:
                continue
            want = self.replicas(d)
            cur = hist[-1]
            strategy = (d["spec"].get("strategy") or {}).get("type", "RollingUpdate")
            healthy_new = self.template_healthy(key[1], cur["template"])
            plan: list[tuple[dict, int]] = [(cur, want)]
            # a rolling update that can't make new pods ready stalls, with the old ones still serving
            if not healthy_new and strategy != "Recreate" and len(hist) > 1:
                prev = next((h for h in reversed(hist[:-1]) if self.template_healthy(key[1], h["template"])), None)
                if prev is not None:
                    ru = (d["spec"].get("strategy") or {}).get("rollingUpdate") or {}
                    surge = _pct_or_int(ru.get("maxSurge", "25%"), want, up=True)
                    unavail = _pct_or_int(ru.get("maxUnavailable", "25%"), want, up=False)
                    if surge == 0 and unavail == 0:
                        surge = 1
                    new_n = min(want, surge + unavail)
                    old_n = max(0, want - unavail)
                    plan = [(prev, old_n), (cur, new_n)]
                    self.objects[key]["status"] = {"stalled": True}
                else:
                    self.objects[key]["status"] = {}
            else:
                self.objects[key]["status"] = {}
            keep = set()
            for h, n in plan:
                rs = (key[1], key[2], self.rs_name(key, h["template"]))
                names = self.pod_names.setdefault(rs, [])
                while len(names) < n:
                    names.append(rs[2] + "-" + _h(rs, len(names), self.clock, n=5))
                del names[n:]
                for nm in names:
                    keep.add((key[1], nm))
                    if (key[1], nm) not in self.pods:
                        self._make_pod(key[1], nm, key, rs, h["template"].get("spec") or {},
                                       h["template"].get("metadata", {}).get("labels") or {})
                    else:
                        p = self.pods[(key[1], nm)]
                        p["state"] = self.pod_state(key[1], p["spec"], nm)
            for pk in [k for k, p in self.pods.items() if p["owner"] == key and k not in keep]:
                del self.pods[pk]
        for (ns, name), p in self.pods.items():
            if p["owner"] is None:
                p["state"] = self.pod_state(ns, p["spec"], name)
        self._schedule()

    def _make_pod(self, ns, name, owner, rs, spec, labels=None):
        if owner is None:
            labels = (self.objects[("Pod", ns, name)]["metadata"].get("labels") or {})
        self.pods[(ns, name)] = {"owner": owner, "rs": rs, "spec": copy.deepcopy(spec), "labels": dict(labels or {}),
                                 "created": self.clock, "node": None,
                                 "state": self.pod_state(ns, spec, name)}

    def _schedule(self):
        """Place pods on nodes by their requests; a pod that fits nowhere stays Pending."""
        free = {n: dict(v) for n, v in self.nodes.items()}
        for (ns, name), p in sorted(self.pods.items(), key=lambda kv: (kv[1]["created"], kv[0])):
            cpu, mem = requests(p["spec"])
            node = next((n for n in sorted(free, key=lambda n: -free[n]["cpu"])
                         if free[n]["cpu"] >= cpu and free[n]["mem"] >= mem), None)
            if node is None:
                short = "cpu" if all(free[n]["cpu"] < cpu for n in free) else "memory"
                p["node"] = None
                p["state"] = PodState("Pending", False, "", 0, [], [
                    ("Warning", "FailedScheduling",
                     f"0/{len(free)} nodes are available: {len(free)} Insufficient {short}.")])
                continue
            free[node]["cpu"] -= cpu
            free[node]["mem"] -= mem
            p["node"] = node

    def template_healthy(self, ns, template: dict) -> bool:
        st = self.pod_state(ns, template.get("spec") or {}, "probe")
        return st.phase == "Running" and st.ready and not st.reason

    # ----- what a pod does -----
    def pod_state(self, ns: str, spec: dict, name: str) -> PodState:
        cs = (spec.get("containers") or [{}])
        c = cs[0]
        image = str(c.get("image", ""))
        beh = self.images.get(image)
        if beh is None:
            return PodState("Pending", False, "ImagePullBackOff", 0, [], [
                ("Normal", "Pulling", f'Pulling image "{image}"'),
                ("Warning", "Failed", f'Failed to pull image "{image}": manifest for {image} not found'),
                ("Normal", "BackOff", f'Back-off pulling image "{image}"')])
        env, missing = self.pod_env(ns, c)
        if missing:
            return PodState("Pending", False, "CreateContainerConfigError", 0, [], [
                ("Warning", "Failed", f"Error: {missing}")])
        logs = [f"starting {image.split('/')[-1]}"]
        need = [v for v in beh.get("needs_env", []) if v not in env]
        if beh.get("crash") or need:
            msg = beh.get("crash") or f"KeyError: '{need[0]}' (the app needs the environment variable {need[0]})"
            return PodState("Running", False, "CrashLoopBackOff", 5, logs + ["Traceback (most recent call last):", msg],
                            [("Normal", "Started", "Started container " + c.get("name", "app")),
                             ("Warning", "BackOff", "Back-off restarting failed container")], "Error")
        limit = mem_mi(((c.get("resources") or {}).get("limits") or {}).get("memory"))
        if limit and beh.get("memory", 0) > limit:
            return PodState("Running", False, "CrashLoopBackOff", 4, logs + ["Killed"], [
                ("Normal", "Started", "Started container " + c.get("name", "app")),
                ("Warning", "BackOff", "Back-off restarting failed container (last state: OOMKilled, "
                                       f"it used {beh['memory']}Mi of its {limit}Mi limit)")], "OOMKilled")
        port = beh.get("listens")
        logs.append(f"listening on :{port}" if port else "ready")
        events = [("Normal", "Scheduled", "Successfully assigned"), ("Normal", "Pulled", f'Image "{image}" present'),
                  ("Normal", "Started", "Started container " + c.get("name", "app"))]
        live = c.get("livenessProbe")
        if live:
            ok, why = probe_result(live, beh, c)
            start = beh.get("start", 0)
            budget = int(live.get("initialDelaySeconds", 0)) + int(live.get("failureThreshold", 3)) * int(
                live.get("periodSeconds", 10))
            if ok and budget < start:
                ok, why = False, f"Get \"http://10.1.0.7:{port}{_probe_path(live)}\": connection refused " \
                                 f"(the app takes {start}s to start; the probe gave up after {budget}s)"
            if not ok:
                return PodState("Running", False, "CrashLoopBackOff", 6, logs, events + [
                    ("Warning", "Unhealthy", f"Liveness probe failed: {why}"),
                    ("Normal", "Killing", "Container failed liveness probe, will be restarted"),
                    ("Warning", "BackOff", "Back-off restarting failed container")], "Error", port)
        ready = c.get("readinessProbe")
        if ready:
            ok, why = probe_result(ready, beh, c)
            if not ok:
                return PodState("Running", False, "", 0, logs, events + [
                    ("Warning", "Unhealthy", f"Readiness probe failed: {why}")], "", port)
        return PodState("Running", True, "", 0, logs, events, "", port)

    def pod_env(self, ns: str, c: dict) -> tuple[dict, str]:
        env = {}
        for src in c.get("envFrom") or []:
            for kind, k in (("ConfigMap", "configMapRef"), ("Secret", "secretRef")):
                if k in src:
                    ref = (src[k] or {}).get("name")
                    obj = self.get(kind, ns, ref)
                    if obj is None:
                        return env, f'{kind.lower()} "{ref}" not found'
                    env.update(_data(obj))
        for e in c.get("env") or []:
            if "value" in e:
                env[e["name"]] = str(e["value"])
            elif "valueFrom" in e:
                vf = e["valueFrom"] or {}
                for kind, k in (("ConfigMap", "configMapKeyRef"), ("Secret", "secretKeyRef")):
                    if k in vf:
                        ref = vf[k] or {}
                        obj = self.get(kind, ns, ref.get("name"))
                        if obj is None:
                            return env, f'{kind.lower()} "{ref.get("name")}" not found'
                        data = _data(obj)
                        if ref.get("key") not in data:
                            return env, f"couldn't find key {ref.get('key')} in {kind} {ns}/{ref.get('name')}"
                        env[e["name"]] = data[ref["key"]]
        return env, ""

    # ----- services and traffic -----
    def endpoints(self, svc: dict) -> list[tuple[str, dict]]:
        ns = svc["metadata"]["namespace"]
        sel = (svc.get("spec") or {}).get("selector")
        return [(n, p) for (pns, n), p in sorted(self.pods.items())
                if pns == ns and match_labels(sel, p["labels"]) and p["state"].ready and p["node"]]

    def request(self, svc: dict, port: int | None, path: str = "/") -> tuple[int, str]:
        """(status, body) for a request through a Service; status 0 means no answer at all."""
        eps = self.endpoints(svc)
        if not eps:
            return 0, "no ready pods behind the service (no endpoints)"
        sport = next((p for p in (svc["spec"].get("ports") or []) if port is None or int(p.get("port", 0)) == port),
                     None)
        if sport is None:
            return 0, f"the service has no port {port}"
        name, pod = eps[0]
        target = _resolve_port(sport.get("targetPort", sport.get("port")), pod["spec"])
        return self.pod_request(pod, target, path)

    def pod_request(self, pod: dict, port: int, path: str = "/") -> tuple[int, str]:
        c = (pod["spec"].get("containers") or [{}])[0]
        beh = self.images.get(str(c.get("image")), {})
        st = pod["state"]
        if st.phase != "Running" or st.reason in ("CrashLoopBackOff",) and st.listens is None:
            return 0, "the pod isn't running"
        if beh.get("listens") != port:
            return 0, f"connection refused (the app listens on {beh.get('listens')}, not {port})"
        if beh.get("errors"):
            return 500, '{"error": "internal server error"}'
        health = beh.get("health", "/")
        if path in (health, "/") or not health:
            return 200, beh.get("responds", "ok")
        return 404, "not found"

    # ----- autoscaling -----
    def _hpa_for(self, d: dict):
        ns, name = d["metadata"]["namespace"], d["metadata"]["name"]
        for h in self.of_kind("HorizontalPodAutoscaler", ns):
            ref = (h.get("spec") or {}).get("scaleTargetRef") or {}
            if ref.get("name") == name:
                return h
        return None

    def hpa_target(self, hpa: dict) -> int | None:
        spec = hpa.get("spec") or {}
        if "targetCPUUtilizationPercentage" in spec:
            return int(spec["targetCPUUtilizationPercentage"])
        for m in spec.get("metrics") or []:
            res = (m or {}).get("resource") or {}
            if res.get("name") == "cpu":
                return int(((res.get("target") or {}).get("averageUtilization")) or 80)
        return 80

    def hpa_desired(self, hpa: dict, d: dict) -> int | None:
        spec = hpa.get("spec") or {}
        lo, hi = int(spec.get("minReplicas", 1)), int(spec.get("maxReplicas", 1))
        c = ((d["spec"]["template"].get("spec") or {}).get("containers") or [{}])[0]
        req = cpu_m(((c.get("resources") or {}).get("requests") or {}).get("cpu"))
        key = ("Deployment", d["metadata"]["namespace"], d["metadata"]["name"])
        if not req:
            return None  # <unknown>: no CPU request to measure against
        load = self.load.get(key)
        if load is None:
            beh = self.images.get(str(c.get("image")), {})
            load = beh.get("cpu", 100) * int(d["spec"].get("replicas", 1) or 1)
        target = self.hpa_target(hpa) or 80
        want = math.ceil(load / (req * target / 100))
        return max(lo, min(hi, want))

    def hpa_utilisation(self, hpa: dict, d: dict) -> str:
        c = ((d["spec"]["template"].get("spec") or {}).get("containers") or [{}])[0]
        req = cpu_m(((c.get("resources") or {}).get("requests") or {}).get("cpu"))
        if not req:
            return "<unknown>"
        key = ("Deployment", d["metadata"]["namespace"], d["metadata"]["name"])
        beh = self.images.get(str(c.get("image")), {})
        load = self.load.get(key, beh.get("cpu", 100) * int(d["spec"].get("replicas", 1) or 1))
        n = max(1, self.replicas(d))
        return f"{round(load / n / req * 100)}%"


# ---------------------------------------------------------------- helpers
def _spec(m: dict) -> str:
    return json.dumps({k: v for k, v in m.items() if k not in ("metadata", "status")}, sort_keys=True, default=str)


def _same_template(a: dict, b: dict) -> bool:
    strip = lambda t: {**t, "metadata": {k: v for k, v in (t.get("metadata") or {}).items() if k != "annotations"}}
    ra = ((a.get("metadata") or {}).get("annotations") or {}).get("kubectl.kubernetes.io/restartedAt")
    rb = ((b.get("metadata") or {}).get("annotations") or {}).get("kubectl.kubernetes.io/restartedAt")
    return json.dumps(strip(a), sort_keys=True) == json.dumps(strip(b), sort_keys=True) and ra == rb


def _pct_or_int(v, total: int, up: bool) -> int:
    s = str(v)
    if s.endswith("%"):
        x = total * float(s[:-1]) / 100
        return math.ceil(x) if up else math.floor(x)
    return int(s)


def _data(obj: dict) -> dict:
    import base64
    out = {k: str(v) for k, v in (obj.get("data") or {}).items()}
    if obj["kind"] == "Secret":
        dec = {}
        for k, v in out.items():
            try:
                dec[k] = base64.b64decode(v).decode()
            except Exception:  # noqa: BLE001 - not base64: keep it as written
                dec[k] = v
        out = dec
    out.update({k: str(v) for k, v in (obj.get("stringData") or {}).items()})
    return out


def requests(spec: dict) -> tuple[int, int]:
    cpu = mem = 0
    for c in spec.get("containers") or []:
        r = (c.get("resources") or {}).get("requests") or {}
        cpu += cpu_m(r.get("cpu"))
        mem += mem_mi(r.get("memory"))
    return cpu, mem


def _probe_path(p: dict) -> str:
    return str(((p.get("httpGet") or {}).get("path")) or "/")


def _resolve_port(port, spec: dict) -> int:
    if isinstance(port, int) or str(port).isdigit():
        return int(port)
    for c in spec.get("containers") or []:
        for cp in c.get("ports") or []:
            if cp.get("name") == port:
                return int(cp.get("containerPort"))
    return -1


def probe_result(probe: dict, beh: dict, c: dict) -> tuple[bool, str]:
    listens = beh.get("listens")
    if "exec" in probe:
        return True, ""
    if "tcpSocket" in probe:
        port = _resolve_port((probe["tcpSocket"] or {}).get("port"), {"containers": [c]})
        return (port == listens, "" if port == listens else f"dial tcp 10.1.0.7:{port}: connect: connection refused")
    if "httpGet" in probe:
        hg = probe["httpGet"] or {}
        port = _resolve_port(hg.get("port"), {"containers": [c]})
        path = str(hg.get("path") or "/")
        if port != listens:
            return False, f'Get "http://10.1.0.7:{port}{path}": dial tcp 10.1.0.7:{port}: connect: connection refused'
        health = beh.get("health", "/")
        if health and path != health:
            return False, "HTTP probe failed with statuscode: 404"
        return True, ""
    return True, ""


def _validate(m: dict):
    kind, name = m["kind"], m["metadata"].get("name")
    spec = m.get("spec") or {}
    if kind == "Deployment":
        sel = (spec.get("selector") or {}).get("matchLabels")
        tpl = spec.get("template") or {}
        labels = (tpl.get("metadata") or {}).get("labels") or {}
        if not sel:
            raise ShellError(f'The Deployment "{name}" is invalid: spec.selector: Required value', 1)
        if not match_labels(sel, labels):
            raise ShellError(f'The Deployment "{name}" is invalid: spec.template.metadata.labels: Invalid value: '
                             f'{json.dumps(labels)}: `selector` does not match template `labels`', 1)
        if not ((tpl.get("spec") or {}).get("containers")):
            raise ShellError(f'The Deployment "{name}" is invalid: spec.template.spec.containers: Required value', 1)
        for c in tpl["spec"]["containers"]:
            if not c.get("image"):
                raise ShellError(f'The Deployment "{name}" is invalid: spec.template.spec.containers[0].image: '
                                 "Required value", 1)
            _check_resources(name, kind, c)
    if kind == "Pod":
        for c in spec.get("containers") or []:
            _check_resources(name, kind, c)
    if kind == "Service":
        for p in spec.get("ports") or []:
            if "port" not in p:
                raise ShellError(f'The Service "{name}" is invalid: spec.ports[0].port: Required value', 1)


def _check_resources(name, kind, c):
    res = c.get("resources") or {}
    req, lim = res.get("requests") or {}, res.get("limits") or {}
    if req.get("cpu") and lim.get("cpu") and cpu_m(req["cpu"]) > cpu_m(lim["cpu"]):
        raise ShellError(f'The {kind} "{name}" is invalid: spec.containers[0].resources.requests: Invalid value: '
                         f'"{req["cpu"]}": must be less than or equal to cpu limit', 1)
    if req.get("memory") and lim.get("memory") and mem_mi(req["memory"]) > mem_mi(lim["memory"]):
        raise ShellError(f'The {kind} "{name}" is invalid: spec.containers[0].resources.requests: Invalid value: '
                         f'"{req["memory"]}": must be less than or equal to memory limit', 1)


def load_manifests(text: str) -> list[dict]:
    try:
        docs = [d for d in yaml.safe_load_all(text) if d is not None]
    except yaml.YAMLError as e:
        raise ShellError("error: error parsing: " + str(e).split("\n")[0], 1)
    out = []
    for d in docs:
        if isinstance(d, dict) and d.get("kind") == "List":
            out.extend(d.get("items") or [])
        else:
            out.append(d)
    return out


# ---------------------------------------------------------------- kubectl
class KubeMixin:
    def init_kube(self):
        self.kube_images = dict(IMAGES)
        self.kube_contexts: dict[str, Cluster] = {"hive": Cluster("hive", self.kube_images)}
        self.kube_ctx = "hive"
        self.kube_ns: dict[str, str] = {}
        self.kube_forwards: dict[int, tuple] = {}  # local port -> (context, kind, ns, name, remote port)

    @property
    def cluster(self) -> Cluster:
        return self.kube_contexts[self.kube_ctx]

    def _kns(self, ns: str | None) -> str:
        return ns or self.kube_ns.get(self.kube_ctx, "default")

    def cmd_kubectl(self, args):
        if not args or args[0] in ("--help", "help", "-h"):
            return ("kubectl controls the Kubernetes cluster manager.\n\n"
                    "Basic: create, expose, run, set, get, delete, apply\n"
                    "Deploy: rollout, scale, autoscale\nDebug: describe, logs, exec, port-forward, top, events\n"
                    "Settings: label, annotate\nOther: config, version, cluster-info")
        opts, pos = _parse_kargs(args)
        self.cluster.clock += 20
        sub = pos[0] if pos else ""
        fn = getattr(self, "_k_" + sub.replace("-", "_"), None)
        if fn is None:
            raise ShellError(f'error: unknown command "{sub}" for "kubectl"\n\nRun \'kubectl --help\' for usage.', 1)
        return fn(pos[1:], opts)

    # ----- reading -----
    def _k_version(self, pos, opts):
        return "Client Version: v1.31.2\nServer Version: v1.31.1"

    def _k_cluster_info(self, pos, opts):
        return f"Kubernetes control plane is running at https://{self.kube_ctx}.isles:6443"

    def _k_config(self, pos, opts):
        sub = pos[0] if pos else ""
        if sub == "current-context":
            return self.kube_ctx
        if sub == "get-contexts":
            rows = [["CURRENT", "NAME", "CLUSTER", "NAMESPACE"]]
            for c in self.kube_contexts:
                rows.append(["*" if c == self.kube_ctx else "", c, c, self.kube_ns.get(c, "default")])
            return _table(rows)
        if sub == "use-context":
            if len(pos) < 2 or pos[1] not in self.kube_contexts:
                raise ShellError(f'error: no context exists with the name: "{pos[1] if len(pos) > 1 else ""}"', 1)
            self.kube_ctx = pos[1]
            return f'Switched to context "{pos[1]}".'
        if sub == "set-context":
            ns = opts.get("namespace")
            if ns is None:
                raise ShellError("error: set-context needs --namespace=NAME (and --current)", 1)
            if ns not in self.cluster.namespaces:
                pass  # kubectl doesn't check; the next get will say "No resources found"
            self.kube_ns[self.kube_ctx] = ns
            return f'Context "{self.kube_ctx}" modified.'
        if sub == "view":
            return f"current-context: {self.kube_ctx}\ncontexts:\n" + "\n".join(
                f"- name: {c}\n  context: {{cluster: {c}, namespace: {self.kube_ns.get(c, 'default')}}}"
                for c in self.kube_contexts)
        raise ShellError(f"error: unknown config command {sub!r}: try current-context, get-contexts, use-context", 1)

    def _target(self, pos, opts, default_kind=None) -> tuple[str, list[str]]:
        """'deploy/x' or 'deploy x' -> (Kind, [names])."""
        if not pos:
            if default_kind:
                return default_kind, []
            raise ShellError("error: You must specify the type of resource to get.", 1)
        first = pos[0]
        if "/" in first:
            k, n = first.split("/", 1)
            kinds = KINDS.get(k.lower())
            if kinds is None:
                raise ShellError(f'error: the server doesn\'t have a resource type "{k}"', 1)
            return kinds, [n] + [p.split("/", 1)[-1] for p in pos[1:]]
        kinds = KINDS.get(first.lower())
        if kinds is None and first.lower() != "all":
            raise ShellError(f'error: the server doesn\'t have a resource type "{first}"', 1)
        return (kinds or "all"), pos[1:]

    def _k_get(self, pos, opts):
        cl = self.cluster
        cl.settle()
        if pos and "," in pos[0] and "/" not in pos[0]:
            return "\n\n".join(str(self._k_get([k] + pos[1:], opts)) for k in pos[0].split(","))
        kind, names = self._target(pos, opts)
        all_ns = "all-namespaces" in opts or "A" in opts
        ns = None if all_ns else self._kns(opts.get("namespace"))
        sel = parse_selector(opts["selector"]) if opts.get("selector") else None
        out_fmt = opts.get("output", "")
        if kind == "all":
            parts = []
            for k in ("Pod", "Service", "Deployment", "ReplicaSet", "HorizontalPodAutoscaler"):
                rows = self._rows(k, ns, [], sel, prefix=True, wide=False)
                if len(rows) > 1:
                    parts.append(_table(rows))
            return "\n\n".join(parts) if parts else f"No resources found in {ns} namespace."
        if out_fmt in ("yaml", "json") or out_fmt.startswith("jsonpath"):
            objs = self._objects(kind, ns, names, sel)
            if not objs:
                raise ShellError(self._not_found(kind, names, ns), 1)
            if out_fmt.startswith("jsonpath"):
                path = out_fmt.split("=", 1)[1].strip("'\"{}")
                return " ".join(str(_jsonpath(o, path)) for o in objs)
            doc = objs[0] if len(objs) == 1 else {"apiVersion": "v1", "kind": "List", "items": objs}
            return json.dumps(doc, indent=2) if out_fmt == "json" else yaml.safe_dump(doc, sort_keys=False).rstrip()
        rows = self._rows(kind, ns, names, sel, prefix=False, wide=out_fmt == "wide",
                          show_labels="show-labels" in opts, all_ns=all_ns)
        if out_fmt == "name":
            return "\n".join(f"{kind.lower()}/{r[1 if all_ns else 0]}" for r in rows[1:])
        if len(rows) == 1:
            if names:
                raise ShellError(self._not_found(kind, names, ns), 1)
            return f"No resources found in {ns} namespace." if ns else "No resources found"
        return _table(rows)

    def _not_found(self, kind, names, ns):
        return f'Error from server (NotFound): {PLURAL.get(kind, kind.lower() + "s")} "{names[0] if names else ""}" not found'

    def _objects(self, kind, ns, names, sel) -> list[dict]:
        cl = self.cluster
        out = []
        if kind == "Pod":
            for (pns, n), p in sorted(cl.pods.items()):
                if (ns is None or pns == ns) and (not names or n in names) and (sel is None or match_labels(sel, p["labels"])):
                    out.append(self._pod_obj(pns, n, p))
            return out
        if kind == "ReplicaSet":
            for d in cl.of_kind("Deployment", ns):
                for h in cl.history.get(("Deployment", d["metadata"]["namespace"], d["metadata"]["name"]), []):
                    nm = cl.rs_name(("Deployment", d["metadata"]["namespace"], d["metadata"]["name"]), h["template"])
                    if not names or nm in names:
                        out.append({"apiVersion": "apps/v1", "kind": "ReplicaSet",
                                    "metadata": {"name": nm, "namespace": d["metadata"]["namespace"],
                                                 "annotations": {"deployment.kubernetes.io/revision": str(h["rev"])}},
                                    "spec": {"template": h["template"]}})
            return out
        for o in cl.of_kind(kind, ns):
            if (not names or o["metadata"]["name"] in names) and (
                    sel is None or match_labels(sel, o["metadata"].get("labels"))):
                o = copy.deepcopy(o)
                if kind == "Deployment":
                    o.setdefault("status", {})
                    o["status"].update(self._deploy_status(o))
                out.append(o)
        return out

    def _pod_obj(self, ns, n, p) -> dict:
        st = p["state"]
        return {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": n, "namespace": ns, "labels": p["labels"]},
                "spec": p["spec"], "status": {"phase": st.phase, "ready": st.ready, "reason": st.reason,
                                              "restartCount": st.restarts, "nodeName": p["node"]}}

    def _deploy_status(self, d) -> dict:
        cl = self.cluster
        key = ("Deployment", d["metadata"]["namespace"], d["metadata"]["name"])
        pods = [p for p in cl.pods.values() if p["owner"] == key]
        hist = cl.history.get(key) or []
        cur_rs = cl.rs_name(key, hist[-1]["template"]) if hist else ""
        return {"replicas": cl.replicas(d), "readyReplicas": sum(p["state"].ready and bool(p["node"]) for p in pods),
                "updatedReplicas": sum(p["rs"] and p["rs"][2] == cur_rs for p in pods),
                "availableReplicas": sum(p["state"].ready and bool(p["node"]) for p in pods)}

    def _rows(self, kind, ns, names, sel, prefix, wide, show_labels=False, all_ns=False) -> list[list[str]]:
        cl = self.cluster
        objs = self._objects(kind, ns, names, sel)
        pre = (kind.lower() + "/") if prefix else ""
        lead = ["NAMESPACE"] if all_ns else []

        def row(o, cells):
            return ([o["metadata"]["namespace"]] if all_ns else []) + cells

        if kind == "Pod":
            head = lead + ["NAME", "READY", "STATUS", "RESTARTS", "AGE"] + (["NODE"] if wide else []) + (
                ["LABELS"] if show_labels else [])
            rows = [head]
            for o in objs:
                p = cl.pods[(o["metadata"]["namespace"], o["metadata"]["name"])]
                st = p["state"]
                age = cl.clock - p["created"]
                ago = max(1, min(age // max(1, st.restarts + 1), 40 + st.restarts * 13))
                restarts = f"{st.restarts}" + (f" ({_age(ago)} ago)" if st.restarts else "")
                status = "Pending" if not p["node"] and not st.reason else st.status
                cells = [pre + o["metadata"]["name"], f"{int(st.ready and bool(p['node']))}/1", status, restarts,
                         _age(age)]
                if wide:
                    cells.append(p["node"] or "<none>")
                if show_labels:
                    cells.append(",".join(f"{k}={v}" for k, v in p["labels"].items()) or "<none>")
                rows.append(row(o, cells))
            return rows
        if kind == "Deployment":
            rows = [lead + ["NAME", "READY", "UP-TO-DATE", "AVAILABLE", "AGE"] + (["IMAGES"] if wide else [])]
            for o in objs:
                s = o["status"]
                cells = [pre + o["metadata"]["name"], f"{s['readyReplicas']}/{s['replicas']}",
                         str(s["updatedReplicas"]), str(s["availableReplicas"]),
                         _age(cl.clock - cl.created.get(("Deployment", o["metadata"]["namespace"], o["metadata"]["name"]), 0))]
                if wide:
                    cells.append(",".join(c.get("image", "") for c in o["spec"]["template"]["spec"]["containers"]))
                rows.append(row(o, cells))
            return rows
        if kind == "ReplicaSet":
            rows = [lead + ["NAME", "DESIRED", "CURRENT", "READY", "AGE"]]
            for o in objs:
                n = o["metadata"]["name"]
                rs_pods = [p for p in cl.pods.values() if p["rs"] and p["rs"][2] == n]
                ready = sum(p["state"].ready and bool(p["node"]) for p in rs_pods)
                rows.append(row(o, [pre + n, str(len(rs_pods)), str(len(rs_pods)), str(ready), "2m"]))
            return rows
        if kind == "Service":
            rows = [lead + ["NAME", "TYPE", "CLUSTER-IP", "EXTERNAL-IP", "PORT(S)", "AGE"]]
            for i, o in enumerate(objs):
                sp = o.get("spec") or {}
                t = sp.get("type", "ClusterIP")
                ports = ",".join(f"{p.get('port')}" + (f":{p['nodePort']}" if p.get("nodePort") else "") + "/TCP"
                                 for p in sp.get("ports") or [])
                ext = "203.0.113.7" if t == "LoadBalancer" else "<none>"
                rows.append(row(o, [pre + o["metadata"]["name"], t, f"10.96.{40 + i}.{12 + i}", ext, ports, "5m"]))
            return rows
        if kind == "Endpoints":
            rows = [lead + ["NAME", "ENDPOINTS", "AGE"]]
            for o in self._objects("Service", ns, names, sel):
                eps = cl.endpoints(o)
                tp = ((o["spec"].get("ports") or [{}])[0])
                port = tp.get("targetPort", tp.get("port"))
                addrs = ",".join(f"10.1.{i}.{7 + i}:{port}" for i, _ in enumerate(eps)) or "<none>"
                rows.append(row(o, [o["metadata"]["name"], addrs, "5m"]))
            return rows
        if kind in ("ConfigMap", "Secret"):
            rows = [lead + (["NAME", "DATA", "AGE"] if kind == "ConfigMap" else ["NAME", "TYPE", "DATA", "AGE"])]
            for o in objs:
                n = len(_data(o))
                cells = [pre + o["metadata"]["name"], str(n), "3m"] if kind == "ConfigMap" else \
                    [pre + o["metadata"]["name"], o.get("type", "Opaque"), str(n), "3m"]
                rows.append(row(o, cells))
            return rows
        if kind == "HorizontalPodAutoscaler":
            rows = [lead + ["NAME", "REFERENCE", "TARGETS", "MINPODS", "MAXPODS", "REPLICAS", "AGE"]]
            for o in objs:
                sp = o.get("spec") or {}
                ref = (sp.get("scaleTargetRef") or {}).get("name", "")
                d = cl.get("Deployment", o["metadata"]["namespace"], ref)
                util = cl.hpa_utilisation(o, d) if d else "<unknown>"
                reps = str(cl.replicas(d)) if d else "0"
                rows.append(row(o, [pre + o["metadata"]["name"], f"Deployment/{ref}",
                                    f"cpu: {util}/{cl.hpa_target(o)}%", str(sp.get("minReplicas", 1)),
                                    str(sp.get("maxReplicas", 1)), reps, "2m"]))
            return rows
        if kind == "Ingress":
            rows = [lead + ["NAME", "CLASS", "HOSTS", "ADDRESS", "PORTS", "AGE"]]
            for o in objs:
                hosts = ",".join(r.get("host", "*") for r in (o.get("spec") or {}).get("rules") or []) or "*"
                rows.append(row(o, [pre + o["metadata"]["name"], (o.get("spec") or {}).get("ingressClassName", "<none>"),
                                    hosts, "203.0.113.7", "80", "4m"]))
            return rows
        if kind == "Namespace":
            rows = [["NAME", "STATUS", "AGE"]]
            for n, t in sorted(cl.namespaces.items()):
                if not names or n in names:
                    rows.append([n, "Active", _age(cl.clock - t)])
            return rows
        if kind == "Node":
            rows = [["NAME", "STATUS", "ROLES", "AGE", "VERSION"]]
            for n in cl.nodes:
                rows.append([n, "Ready", "<none>", "30d", "v1.31.1"])
            return rows
        if kind == "Event":
            rows = [["LAST SEEN", "TYPE", "REASON", "OBJECT", "MESSAGE"]]
            for p_ns, pname, p in [(k[0], k[1], v) for k, v in sorted(cl.pods.items())]:
                if ns is None or p_ns == ns:
                    for t, reason, msg in p["state"].events:
                        rows.append(["1m", t, reason, f"pod/{pname}", msg])
            for e_ns, obj, t, reason, msg in cl.events[-15:]:
                if ns is None or e_ns == ns:
                    rows.append(["2m", t, reason, obj, msg])
            return rows
        return [["NAME"]] + [[o["metadata"]["name"]] for o in objs]

    def _k_events(self, pos, opts):
        return self._k_get(["events"] + pos, opts)

    def _k_describe(self, pos, opts):
        cl = self.cluster
        cl.settle()
        kind, names = self._target(pos, opts)
        ns = self._kns(opts.get("namespace"))
        sel = parse_selector(opts["selector"]) if opts.get("selector") else None
        objs = self._objects(kind, ns, names, sel)
        if not objs:
            raise ShellError(self._not_found(kind, names, ns), 1)
        out = []
        for o in objs:
            n = o["metadata"]["name"]
            lines = [f"Name:         {n}", f"Namespace:    {ns}"]
            if kind == "Pod":
                p = cl.pods[(ns, n)]
                st, c = p["state"], (p["spec"].get("containers") or [{}])[0]
                lines += [f"Node:         {p['node'] or '<none>'}",
                          "Labels:       " + (", ".join(f"{k}={v}" for k, v in p["labels"].items()) or "<none>"),
                          f"Status:       {'Pending' if not p['node'] else st.phase}",
                          "Containers:", f"  {c.get('name', 'app')}:", f"    Image:          {c.get('image')}"]
                if st.reason:
                    lines += ["    State:          Waiting", f"      Reason:       {st.reason}"]
                else:
                    lines += [f"    State:          {'Running' if p['node'] else 'Waiting'}"]
                if st.last_reason:
                    lines += ["    Last State:     Terminated", f"      Reason:       {st.last_reason}"]
                lines += [f"    Ready:          {str(st.ready and bool(p['node'])).capitalize()}",
                          f"    Restart Count:  {st.restarts}"]
                res = c.get("resources") or {}
                if res:
                    for part in ("limits", "requests"):
                        if res.get(part):
                            lines.append(f"    {part.capitalize()}:")
                            lines += [f"      {k}: {v}" for k, v in res[part].items()]
                for probe, label in (("livenessProbe", "Liveness"), ("readinessProbe", "Readiness")):
                    if c.get(probe):
                        lines.append(f"    {label}:     {_probe_desc(c[probe])}")
                env, _ = cl.pod_env(ns, c)
                if c.get("env") or c.get("envFrom"):
                    lines.append("    Environment:")
                    for e in c.get("env") or []:
                        src = "<set to the key '" + str(((e.get("valueFrom") or {}).get("secretKeyRef") or (e.get("valueFrom") or {}).get("configMapKeyRef") or {}).get("key")) + "'>" if "valueFrom" in e else e.get("value")
                        lines.append(f"      {e['name']}:  {src}")
                lines += ["Events:", "  Type     Reason     Message", "  ----     ------     -------"]
                lines += [f"  {t:<8} {r:<10} {m}" for t, r, m in st.events]
            elif kind == "Deployment":
                s = o["status"]
                tpl = o["spec"]["template"]
                c = tpl["spec"]["containers"][0]
                strat = (o["spec"].get("strategy") or {}).get("type", "RollingUpdate")
                lines += [f"Selector:     {','.join(f'{k}={v}' for k, v in o['spec']['selector']['matchLabels'].items())}",
                          f"Replicas:     {s['replicas']} desired | {s['updatedReplicas']} updated | "
                          f"{s['replicas']} total | {s['availableReplicas']} available | "
                          f"{max(0, s['replicas'] - s['availableReplicas'])} unavailable",
                          f"StrategyType: {strat}",
                          "Pod Template:", f"  Containers:", f"   {c.get('name', 'app')}:",
                          f"    Image:      {c.get('image')}"]
                for probe, label in (("livenessProbe", "Liveness"), ("readinessProbe", "Readiness")):
                    if c.get(probe):
                        lines.append(f"    {label}:  {_probe_desc(c[probe])}")
                if (o.get("status") or {}).get("stalled") or s["availableReplicas"] < s["replicas"]:
                    lines.append("Conditions:\n  Progressing  False  ProgressDeadlineExceeded" if s["updatedReplicas"] and
                                 s["availableReplicas"] < s["replicas"] else "Conditions:\n  Available    False  MinimumReplicasUnavailable")
                lines += ["Events:"] + [f"  {t:<8} {r:<18} {m}" for e_ns, obj, t, r, m in cl.events
                                        if obj == f"deployment/{n}"][-5:]
            elif kind == "Service":
                sp = o.get("spec") or {}
                eps = cl.endpoints(o)
                ports = sp.get("ports") or []
                lines += [f"Type:         {sp.get('type', 'ClusterIP')}",
                          "Selector:     " + (",".join(f"{k}={v}" for k, v in (sp.get("selector") or {}).items()) or "<none>")]
                for p in ports:
                    lines += [f"Port:         {p.get('name', '<unset>')}  {p.get('port')}/TCP",
                              f"TargetPort:   {p.get('targetPort', p.get('port'))}/TCP"]
                lines.append("Endpoints:    " + (",".join(f"10.1.{i}.{7 + i}" for i, _ in enumerate(eps)) or "<none>"))
            elif kind == "HorizontalPodAutoscaler":
                sp = o.get("spec") or {}
                ref = (sp.get("scaleTargetRef") or {}).get("name", "")
                d = cl.get("Deployment", ns, ref)
                util = cl.hpa_utilisation(o, d) if d else "<unknown>"
                lines += [f"Reference:    Deployment/{ref}",
                          f"Metrics:      resource cpu on pods (as a percentage of request): {util} / {cl.hpa_target(o)}%",
                          f"Min replicas: {sp.get('minReplicas', 1)}", f"Max replicas: {sp.get('maxReplicas')}"]
                if util == "<unknown>":
                    lines += ["Events:", "  Warning  FailedGetResourceMetric  failed to get cpu utilization: "
                                         "missing request for cpu in container"]
            else:
                body = {k: v for k, v in o.items() if k not in ("apiVersion", "kind", "metadata")}
                lines += [ln for ln in yaml.safe_dump(body, sort_keys=False).rstrip().split("\n")]
            out.append("\n".join(lines))
        return "\n\n".join(out)

    def _pod_for(self, ref: str, ns: str) -> tuple[str, dict]:
        cl = self.cluster
        cl.settle()
        if "/" in ref:
            k, n = ref.split("/", 1)
            kind = KINDS.get(k.lower())
            if kind == "Pod":
                ref = n
            elif kind in ("Deployment", "Service"):
                if kind == "Deployment":
                    key = ("Deployment", ns, n)
                    pods = [(pn, p) for (pns, pn), p in sorted(cl.pods.items()) if p["owner"] == key]
                else:
                    svc = cl.get("Service", ns, n)
                    if svc is None:
                        raise ShellError(f'Error from server (NotFound): services "{n}" not found', 1)
                    pods = [(pn, p) for (pns, pn), p in sorted(cl.pods.items())
                            if pns == ns and match_labels(svc["spec"].get("selector"), p["labels"])]
                if not pods:
                    raise ShellError(f'error: no pods found for {ref}', 1)
                if kind == "Deployment":
                    # like kubectl, prefer a pod of the newest ReplicaSet (the one a rollout is bringing up)
                    newest = max(p["created"] for _, p in pods)
                    rs = next(p["rs"] for _, p in pods if p["created"] == newest)
                    pods = [x for x in pods if x[1]["rs"] == rs] or pods
                return pods[0]
            else:
                raise ShellError(f'error: cannot get pods from {ref}', 1)
        p = cl.pods.get((ns, ref))
        if p is None:
            raise ShellError(f'Error from server (NotFound): pods "{ref}" not found', 1)
        return ref, p

    def _k_logs(self, pos, opts):
        ns = self._kns(opts.get("namespace"))
        if not pos:
            raise ShellError("error: expected 'logs POD' or 'logs deploy/NAME'", 1)
        name, p = self._pod_for(pos[0], ns)
        st = p["state"]
        if not p["node"] or st.reason in ("ImagePullBackOff", "CreateContainerConfigError"):
            raise ShellError(f'Error from server (BadRequest): container "{(p["spec"]["containers"][0]).get("name", "app")}" '
                             f'in pod "{name}" is waiting to start: {st.reason or "PodInitializing"}', 1)
        logs = list(st.logs)
        beh = self.cluster.images.get(str(p["spec"]["containers"][0].get("image")), {})
        if beh.get("errors") and not st.reason:
            logs += ['10.1.0.1 "GET /weigh HTTP/1.1" 500 -',
                     "ERROR handler failed: TypeError: unsupported operand type(s) for /: 'str' and 'int'",
                     '10.1.0.1 "GET /health HTTP/1.1" 200 -']
        if "previous" in opts:
            if not st.restarts:
                raise ShellError(f'Error from server (BadRequest): previous terminated container in pod "{name}" not found', 1)
            if st.last_reason == "OOMKilled":
                return "\n".join(logs[:-1] + ["(the container was OOMKilled: the kernel ended it, so it never got to log why)"])
            return "\n".join(logs)
        if "tail" in opts:
            logs = logs[-int(opts["tail"]):]
        return "\n".join(logs)

    def _k_top(self, pos, opts):
        cl = self.cluster
        cl.settle()
        what = KINDS.get(pos[0].lower() if pos else "pods", "Pod")
        ns = self._kns(opts.get("namespace"))
        if what == "Node":
            rows = [["NAME", "CPU(cores)", "CPU%", "MEMORY(bytes)", "MEMORY%"]]
            for n in cl.nodes:
                cpu = sum(cl.images.get(str(p["spec"]["containers"][0].get("image")), {}).get("cpu", 0)
                          for p in cl.pods.values() if p["node"] == n and p["state"].ready)
                mem = sum(cl.images.get(str(p["spec"]["containers"][0].get("image")), {}).get("memory", 0)
                          for p in cl.pods.values() if p["node"] == n and p["state"].ready)
                rows.append([n, f"{cpu + 150}m", f"{(cpu + 150) * 100 // NODE_CPU}%", f"{mem + 600}Mi",
                             f"{(mem + 600) * 100 // NODE_MEM}%"])
            return _table(rows)
        rows = [["NAME", "CPU(cores)", "MEMORY(bytes)"]]
        for (pns, n), p in sorted(cl.pods.items()):
            if pns != ns or not p["node"] or p["state"].reason:
                continue
            beh = cl.images.get(str(p["spec"]["containers"][0].get("image")), {})
            cpu = beh.get("cpu", 0)
            if p["owner"] in cl.load:
                cpu = cl.load[p["owner"]] // max(1, sum(1 for q in cl.pods.values() if q["owner"] == p["owner"]))
            rows.append([n, f"{cpu}m", f"{beh.get('memory', 0)}Mi"])
        if len(rows) == 1:
            return f"No resources found in {ns} namespace."
        return _table(rows)

    # ----- writing -----
    def _k_apply(self, pos, opts):
        files = opts.get("filename")
        if not files:
            raise ShellError("error: must specify one of -f and -k", 1)
        ns = self._kns(opts.get("namespace"))
        out = []
        for path in files:
            for m in self._read_manifests(path):
                out.append(self.cluster.apply(m, ns))
        return "\n".join(out)

    def _k_create(self, pos, opts):
        ns = self._kns(opts.get("namespace"))
        cl = self.cluster
        if opts.get("filename"):
            out = []
            for path in opts["filename"]:
                for m in self._read_manifests(path):
                    key = (m.get("kind"), (m.get("metadata") or {}).get("namespace") or ns, (m.get("metadata") or {}).get("name"))
                    if key in cl.objects:
                        raise ShellError(f'Error from server (AlreadyExists): {PLURAL.get(key[0], "")} "{key[2]}" already exists', 1)
                    out.append(cl.apply(m, ns))
            return "\n".join(out)
        if not pos:
            raise ShellError("error: create what? (deployment, service, configmap, secret, namespace, or -f FILE)", 1)
        what = pos[0]
        if what in ("namespace", "ns"):
            name = pos[1]
            if name in cl.namespaces:
                raise ShellError(f'Error from server (AlreadyExists): namespaces "{name}" already exists', 1)
            return cl.apply({"kind": "Namespace", "metadata": {"name": name}})
        if what in ("deployment", "deploy"):
            name = pos[1]
            image = opts.get("image")
            if not image:
                raise ShellError("error: required flag(s) \"image\" not set", 1)
            if ("Deployment", ns, name) in cl.objects:
                raise ShellError(f'Error from server (AlreadyExists): deployments.apps "{name}" already exists', 1)
            m = {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": {"name": name, "labels": {"app": name}},
                 "spec": {"replicas": int(opts.get("replicas", 1)), "selector": {"matchLabels": {"app": name}},
                          "template": {"metadata": {"labels": {"app": name}},
                                       "spec": {"containers": [{"name": image.split("/")[-1].split(":")[0], "image": image}]}}}}
            if opts.get("port"):
                m["spec"]["template"]["spec"]["containers"][0]["ports"] = [{"containerPort": int(opts["port"])}]
            cl.apply(m, ns)
            return f"deployment.apps/{name} created"
        if what in ("configmap", "cm", "secret"):
            if what == "secret":
                if len(pos) < 3 or pos[1] != "generic":
                    raise ShellError("error: try: kubectl create secret generic NAME --from-literal=KEY=VALUE", 1)
                name = pos[2]
            else:
                name = pos[1]
            data = {}
            for lit in opts.get("from-literal", []):
                if "=" not in lit:
                    raise ShellError(f"error: invalid literal source {lit}, expected key=value", 1)
                k, v = lit.split("=", 1)
                data[k] = v
            for f in opts.get("from-file", []):
                key, _, path = f.partition("=") if "=" in f else (posixpath.basename(f), "", f)
                node = self.get(self.abspath(path))
                if node is None or node.is_dir:
                    raise ShellError(f"error: error reading {path}: no such file or directory", 1)
                data[key] = node.content
            kind = "Secret" if what == "secret" else "ConfigMap"
            if (kind, ns, name) in cl.objects:
                raise ShellError(f'Error from server (AlreadyExists): {PLURAL[kind]} "{name}" already exists', 1)
            m = {"apiVersion": "v1", "kind": kind, "metadata": {"name": name}}
            if kind == "Secret":
                import base64
                m["type"] = "Opaque"
                m["data"] = {k: base64.b64encode(v.encode()).decode() for k, v in data.items()}
            else:
                m["data"] = data
            cl.apply(m, ns)
            return f"{kind.lower()}/{name} created"
        raise ShellError(f'error: unknown create type "{what}"', 1)

    def _k_expose(self, pos, opts):
        kind, names = self._target(pos, opts)
        ns = self._kns(opts.get("namespace"))
        if kind != "Deployment" or not names:
            raise ShellError("error: try: kubectl expose deployment NAME --port=80 --target-port=8000", 1)
        d = self.cluster.get("Deployment", ns, names[0])
        if d is None:
            raise ShellError(f'Error from server (NotFound): deployments.apps "{names[0]}" not found', 1)
        if "port" not in opts:
            raise ShellError("error: couldn't find port via --port flag or introspection", 1)
        port = int(opts["port"])
        tport = opts.get("target-port", port)
        name = opts.get("name", names[0])
        m = {"apiVersion": "v1", "kind": "Service", "metadata": {"name": name, "labels": {"app": names[0]}},
             "spec": {"type": opts.get("type", "ClusterIP"), "selector": dict(d["spec"]["selector"]["matchLabels"]),
                      "ports": [{"port": port, "targetPort": int(tport) if str(tport).isdigit() else tport}]}}
        self.cluster.apply(m, ns)
        return f"service/{name} exposed"

    def _k_delete(self, pos, opts):
        ns = self._kns(opts.get("namespace"))
        cl = self.cluster
        if opts.get("filename"):
            out = []
            for path in opts["filename"]:
                for m in self._read_manifests(path):
                    out.append(cl.delete(m["kind"], (m["metadata"] or {}).get("namespace") or ns, m["metadata"]["name"]))
            return "\n".join(out)
        kind, names = self._target(pos, opts)
        if kind == "Namespace":
            for n in names:
                if n not in cl.namespaces:
                    raise ShellError(f'Error from server (NotFound): namespaces "{n}" not found', 1)
                cl.namespaces.pop(n)
                for k in [k for k in cl.objects if k[1] == n]:
                    del cl.objects[k]
                for k in [k for k in cl.pods if k[0] == n]:
                    del cl.pods[k]
            return "\n".join(f'namespace "{n}" deleted' for n in names)
        if opts.get("selector"):
            sel = parse_selector(opts["selector"])
            names = [o["metadata"]["name"] for o in self._objects(kind, ns, [], sel)]
            if not names:
                return "No resources found"
        if not names:
            raise ShellError("error: resource(s) were provided, but no name was specified", 1)
        return "\n".join(cl.delete(kind, ns, n) for n in names)

    def _deploy(self, pos, opts) -> tuple[tuple, dict]:
        kind, names = self._target(pos, opts)
        ns = self._kns(opts.get("namespace"))
        if kind != "Deployment" or not names:
            raise ShellError("error: expected deployment/NAME", 1)
        key = ("Deployment", ns, names[0])
        d = self.cluster.objects.get(key)
        if d is None:
            raise ShellError(f'Error from server (NotFound): deployments.apps "{names[0]}" not found', 1)
        return key, d

    def _k_scale(self, pos, opts):
        key, d = self._deploy(pos, opts)
        if "replicas" not in opts:
            raise ShellError("error: required flag(s) \"replicas\" not set", 1)
        d["spec"]["replicas"] = int(opts["replicas"])
        self.cluster.settle()
        note = ""
        if self.cluster._hpa_for(d) is not None:
            note = "\n(an autoscaler manages this deployment: it will set the count back to what it wants)"
        return f"deployment.apps/{key[2]} scaled" + note

    def _k_set(self, pos, opts):
        if not pos:
            raise ShellError("error: set what? (image, env, resources)", 1)
        what, rest = pos[0], pos[1:]
        # `kubectl set image deployment/x app=img`: the last word holds the assignment
        assigns = [r for r in rest if "=" in r]
        targets = [r for r in rest if "=" not in r]
        key, d = self._deploy(targets, opts)
        new = copy.deepcopy(d)
        cs = new["spec"]["template"]["spec"]["containers"]
        if what == "image":
            if not assigns:
                raise ShellError("error: set image needs CONTAINER=IMAGE", 1)
            for a in assigns:
                cname, img = a.split("=", 1)
                hit = [c for c in cs if c.get("name") == cname or cname == "*"]
                if not hit:
                    raise ShellError(f'error: unable to find container named "{cname}"', 1)
                for c in hit:
                    c["image"] = img
        elif what == "env":
            for a in assigns:
                k, v = a.split("=", 1)
                for c in cs:
                    env = [e for e in c.get("env") or [] if e.get("name") != k]
                    if not k.endswith("-"):
                        env.append({"name": k, "value": v})
                    c["env"] = env
        elif what == "resources":
            for c in cs:
                res = c.setdefault("resources", {})
                for part in ("requests", "limits"):
                    if part in opts:
                        for kv in opts[part].split(","):
                            k, v = kv.split("=", 1)
                            res.setdefault(part, {})[k] = v
        else:
            raise ShellError(f'error: unknown set command "{what}"', 1)
        cause = f"kubectl set {what} {' '.join(rest)}"
        self.cluster.objects[key] = new
        self.cluster._deploy_changed(key, cause)
        self.cluster.settle()
        return f"deployment.apps/{key[2]} {'image' if what == 'image' else what} updated"

    def _k_annotate(self, pos, opts):
        assigns = [r for r in pos if "=" in r]
        key, d = self._deploy([r for r in pos if "=" not in r], opts)
        for a in assigns:
            k, v = a.split("=", 1)
            d["metadata"].setdefault("annotations", {})[k] = v.strip("'\"")
            if k == "kubernetes.io/change-cause":
                hist = self.cluster.history.get(key)
                if hist:
                    hist[-1]["cause"] = v.strip("'\"")
        return f"deployment.apps/{key[2]} annotated"

    def _k_label(self, pos, opts):
        assigns = [r for r in pos if "=" in r]
        kind, names = self._target([r for r in pos if "=" not in r], opts)
        ns = self._kns(opts.get("namespace"))
        out = []
        for n in names:
            if kind == "Pod":
                p = self.cluster.pods.get((ns, n))
                if p is None:
                    raise ShellError(f'Error from server (NotFound): pods "{n}" not found', 1)
                for a in assigns:
                    k, v = a.split("=", 1)
                    p["labels"][k] = v
            else:
                o = self.cluster.get(kind, ns, n)
                if o is None:
                    raise ShellError(self._not_found(kind, [n], ns), 1)
                for a in assigns:
                    k, v = a.split("=", 1)
                    o["metadata"].setdefault("labels", {})[k] = v
            out.append(f"{kind.lower()}/{n} labeled")
        return "\n".join(out)

    def _k_rollout(self, pos, opts):
        if not pos:
            raise ShellError("error: rollout what? (status, history, undo, restart, pause, resume)", 1)
        sub, rest = pos[0], pos[1:]
        key, d = self._deploy(rest, opts)
        cl = self.cluster
        cl.settle()
        hist = cl.history.get(key) or []
        if sub == "status":
            s = self._deploy_status(d)
            if s["readyReplicas"] >= s["replicas"] and s["updatedReplicas"] >= s["replicas"]:
                return f'deployment "{key[2]}" successfully rolled out'
            if s["updatedReplicas"] < s["replicas"]:
                return Res(f'Waiting for deployment "{key[2]}" rollout to finish: {s["updatedReplicas"]} out of '
                           f'{s["replicas"]} new replicas have been updated...\n'
                           f'error: deployment "{key[2]}" exceeded its progress deadline\n', 1)
            return Res(f'Waiting for deployment "{key[2]}" rollout to finish: {s["readyReplicas"]} of '
                       f'{s["replicas"]} updated replicas are available...\n'
                       f'error: deployment "{key[2]}" exceeded its progress deadline\n', 1)
        if sub == "history":
            if "revision" in opts:
                rev = int(opts["revision"])
                h = next((h for h in hist if h["rev"] == rev), None)
                if h is None:
                    raise ShellError(f"error: unable to find the specified revision", 1)
                c = h["template"]["spec"]["containers"][0]
                return (f"deployment.apps/{key[2]} with revision #{rev}\nPod Template:\n  Containers:\n"
                        f"   {c.get('name', 'app')}:\n    Image:  {c.get('image')}")
            rows = [["REVISION", "CHANGE-CAUSE"]] + [[str(h["rev"]), h["cause"] or "<none>"] for h in hist]
            return f"deployment.apps/{key[2]}\n" + _table(rows)
        if sub == "undo":
            if len(hist) < 2:
                raise ShellError(f'error: no rollout history found for deployment "{key[2]}"', 1)
            if "to-revision" in opts:
                h = next((h for h in hist if h["rev"] == int(opts["to-revision"])), None)
                if h is None:
                    raise ShellError("error: unable to find specified revision " + opts["to-revision"] + " in history", 1)
            else:
                h = hist[-2]
            d["spec"]["template"] = copy.deepcopy(h["template"])
            cl._deploy_changed(key, h["cause"])
            cl.settle()
            return f"deployment.apps/{key[2]} rolled back"
        if sub == "restart":
            tpl = d["spec"]["template"]
            tpl.setdefault("metadata", {}).setdefault("annotations", {})["kubectl.kubernetes.io/restartedAt"] = str(cl.clock)
            cl._deploy_changed(key, hist[-1]["cause"] if hist else "")
            for pk in [k for k, p in cl.pods.items() if p["owner"] == key]:
                del cl.pods[pk]
            cl.pod_names = {k: v for k, v in cl.pod_names.items() if k[:2] != (key[1], key[2])}
            cl.settle()
            return f"deployment.apps/{key[2]} restarted"
        if sub in ("pause", "resume"):
            return f"deployment.apps/{key[2]} {sub}d"
        raise ShellError(f'error: unknown rollout command "{sub}"', 1)

    def _k_autoscale(self, pos, opts):
        key, d = self._deploy(pos, opts)
        if "max" not in opts:
            raise ShellError("error: --max=MAXPODS is required for autoscaling", 1)
        m = {"apiVersion": "autoscaling/v2", "kind": "HorizontalPodAutoscaler", "metadata": {"name": key[2]},
             "spec": {"scaleTargetRef": {"apiVersion": "apps/v1", "kind": "Deployment", "name": key[2]},
                      "minReplicas": int(opts.get("min", 1)), "maxReplicas": int(opts["max"]),
                      "metrics": [{"type": "Resource", "resource": {"name": "cpu", "target": {
                          "type": "Utilization", "averageUtilization": int(opts.get("cpu-percent", 80))}}}]}}
        self.cluster.apply(m, key[1])
        return f"horizontalpodautoscaler.autoscaling/{key[2]} autoscaled"

    def _k_port_forward(self, pos, opts):
        ns = self._kns(opts.get("namespace"))
        if len(pos) < 2:
            raise ShellError("error: TYPE/NAME and list of ports are required for port-forward", 1)
        ref, ports = pos[0], pos[1]
        local, _, remote = ports.partition(":")
        remote = remote or local
        cl = self.cluster
        cl.settle()
        if ref.startswith(("svc/", "service/")):
            svc = cl.get("Service", ns, ref.split("/", 1)[1])
            if svc is None:
                raise ShellError(f'Error from server (NotFound): services "{ref.split("/", 1)[1]}" not found', 1)
            if not cl.endpoints(svc):
                raise ShellError("error: unable to forward port because pod is not running. Current status=Pending"
                                 " (no ready pods behind the service)", 1)
            target = ("Service", ns, svc["metadata"]["name"], int(remote))
        else:
            name, p = self._pod_for(ref if "/" in ref else "pod/" + ref, ns)
            if not p["node"] or p["state"].reason:
                raise ShellError(f"error: unable to forward port because pod is not running. "
                                 f"Current status={p['state'].status if p['node'] else 'Pending'}", 1)
            target = ("Pod", ns, name, int(remote))
        self.kube_forwards[int(local)] = (self.kube_ctx,) + target
        return (f"Forwarding from 127.0.0.1:{local} -> {remote}\nForwarding from [::1]:{local} -> {remote}\n"
                "(it keeps forwarding in the background, so you can curl localhost:" + local + ")")

    def _k_exec(self, pos, opts):
        ns = self._kns(opts.get("namespace"))
        if not pos:
            raise ShellError("error: expected 'exec POD -- COMMAND'", 1)
        name, p = self._pod_for(pos[0], ns)
        cmd = opts.get("--", [])
        if not p["node"] or p["state"].reason:
            raise ShellError(f'error: unable to upgrade connection: container not found ("{name}")', 1)
        c = p["spec"]["containers"][0]
        if cmd and cmd[0] in ("env", "printenv"):
            env, _ = self.cluster.pod_env(ns, c)
            env = {"HOSTNAME": name, "PATH": "/usr/local/bin:/usr/bin:/bin", **env}
            if len(cmd) > 1:
                return env.get(cmd[1], Res("", 1))
            return "\n".join(f"{k}={v}" for k, v in env.items())
        if cmd and cmd[0] == "curl":
            url = next((a for a in cmd[1:] if not a.startswith("-")), "")
            m = re.match(r"(?:https?://)?([\w.-]+)(?::(\d+))?(/\S*)?", url)
            if not m:
                raise ShellError("curl: no URL", 2)
            host, port, path = m.group(1), m.group(2), m.group(3) or "/"
            if host in ("localhost", "127.0.0.1"):
                status, body = self.cluster.pod_request(p, int(port or 80), path)
            else:
                svc = self.cluster.get("Service", ns, host.split(".")[0])
                if svc is None:
                    return Res(f"curl: (6) Could not resolve host: {host}\n", 6)
                status, body = self.cluster.request(svc, int(port) if port else None, path)
            if status == 0:
                return Res(f"curl: (7) Failed to connect: {body}\n", 7)
            return body
        raise ShellError("(this pod's shell only knows env, printenv and curl)", 1)

    def _read_manifests(self, path: str) -> list[dict]:
        node = self.get(self.abspath(path))
        if node is None:
            raise ShellError(f'error: the path "{path}" does not exist', 1)
        if node.is_dir:
            docs = []
            for name in sorted(node.children):
                child = node.children[name]
                if not child.is_dir and name.endswith((".yaml", ".yml", ".json")):
                    docs.extend(load_manifests(child.content))
            return docs
        return load_manifests(node.content)

    def kube_curl(self, port: int, path: str):
        """curl localhost:PORT through a kubectl port-forward, or None if nothing forwards there."""
        fw = self.kube_forwards.get(port)
        if fw is None:
            return None
        ctx, kind, ns, name, remote = fw
        cl = self.kube_contexts[ctx]
        cl.settle()
        if kind == "Service":
            svc = cl.get("Service", ns, name)
            status, body = cl.request(svc, remote, path) if svc else (0, "the service is gone")
        else:
            p = cl.pods.get((ns, name))
            status, body = cl.pod_request(p, remote, path) if p else (0, "the pod is gone")
        if status == 0:
            return Res(f"Handling connection for {port}\nE0101 portforward.go: an error occurred forwarding "
                       f"{port} -> {remote}: {body}\ncurl: (52) Empty reply from server\n", 52)
        return body


# ---------------------------------------------------------------- argument parsing and tables
_FLAG_ALIASES = {"n": "namespace", "f": "filename", "l": "selector", "o": "output", "A": "all-namespaces",
                 "c": "container", "p": "previous"}
_REPEATED = {"filename", "from-literal", "from-file"}
_BOOL = {"all-namespaces", "previous", "show-labels", "watch", "w", "current", "record", "follow", "dry-run", "A", "p",
         "all", "overwrite"}


def _parse_kargs(args: list[str]) -> tuple[dict, list[str]]:
    opts: dict = {}
    pos: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            opts["--"] = args[i + 1:]
            break
        if a.startswith("--"):
            k, eq, v = a[2:].partition("=")
            k = _FLAG_ALIASES.get(k, k)
            if not eq:
                if k in _BOOL or i + 1 >= len(args):
                    v = "true"
                else:
                    i += 1
                    v = args[i]
        elif a.startswith("-") and len(a) > 1 and not a[1:].isdigit():
            k = _FLAG_ALIASES.get(a[1:2], a[1:])
            if k in _BOOL:
                v = "true"
            elif len(a) > 2:
                v = a[2:].lstrip("=")
            elif i + 1 < len(args):
                i += 1
                v = args[i]
            else:
                v = "true"
        else:
            pos.append(a)
            i += 1
            continue
        if k in _REPEATED:
            opts.setdefault(k, []).append(v)
        else:
            opts[k] = v
        i += 1
    return opts, pos


def _table(rows: list[list[str]]) -> str:
    widths = [max(len(str(r[i])) for r in rows if i < len(r)) for i in range(len(rows[0]))]
    return "\n".join("   ".join(str(c).ljust(widths[i]) for i, c in enumerate(r)).rstrip() for r in rows)


def _probe_desc(p: dict) -> str:
    if "httpGet" in p:
        hg = p["httpGet"] or {}
        what = f"http-get http://:{hg.get('port')}{hg.get('path', '/')}"
    elif "tcpSocket" in p:
        what = f"tcp-socket :{(p['tcpSocket'] or {}).get('port')}"
    else:
        what = "exec"
    return (f"{what} delay={p.get('initialDelaySeconds', 0)}s period={p.get('periodSeconds', 10)}s "
            f"#failure={p.get('failureThreshold', 3)}")


def _jsonpath(o, path: str):
    cur = o
    for part in [p for p in re.split(r"\.(?![^\[]*\])", path.lstrip(".")) if p]:
        m = re.match(r"(\w+)(?:\[(\d+)\])?$", part)
        if not m or not isinstance(cur, dict):
            return ""
        cur = cur.get(m.group(1), "")
        if m.group(2) is not None:
            cur = cur[int(m.group(2))] if isinstance(cur, list) and len(cur) > int(m.group(2)) else ""
    return cur


# ---------------------------------------------------------------- setup and checks
def setup_kube(fs, spec: dict):
    """`setup: k8s:` — the cluster a challenge starts with.

    k8s:
      images: {"tallow/scales:1.3": {listens: 8000, errors: 0.3}}   more (or different) images
      contexts: [hive-staging, hive-prod]     several clusters; the first is current unless `context:` says
      context: hive-prod
      namespaces: [harbour]
      apply: [/home/hero/k8s/deploy.yaml]     manifests from files (in the current context)
      objects: [{...manifest...}]             or inline
      history: {scales: [tallow/scales:1.0, tallow/scales:1.1]}   set these images one after another
      load: {scales: 900}                     CPU demand (millicores) on a deployment, for autoscaling
      in: {hive-staging: {apply: [...], objects: [...]}}            per-context extras
    """
    fs.kube_images.update(spec.get("images") or {})
    ctxs = spec.get("contexts")
    if ctxs:
        fs.kube_contexts = {c: Cluster(c, fs.kube_images) for c in ctxs}
        fs.kube_ctx = ctxs[0]
    if spec.get("context"):
        fs.kube_ctx = spec["context"]

    def fill(cl: Cluster, part: dict):
        for ns in part.get("namespaces", []) or []:
            cl.namespaces.setdefault(ns, cl.clock - 1200)
        for path in part.get("apply", []) or []:
            for m in fs._read_manifests(path):
                cl.apply(m)
        for m in part.get("objects", []) or []:
            cl.apply(m)
        for name, images in (part.get("history") or {}).items():
            key = ("Deployment", "default", name)
            for img in images:
                d = cl.objects[key]
                d["spec"]["template"]["spec"]["containers"][0]["image"] = img
                cl._deploy_changed(key, f"set image to {img}")
        for name, load in (part.get("load") or {}).items():
            cl.load[("Deployment", "default", name)] = int(load)
        cl.clock += 300
        cl.settle()

    saved = fs.kube_ctx
    for ctx in fs.kube_contexts:
        part = (spec.get("in") or {}).get(ctx, {})
        fs.kube_ctx = ctx
        fill(fs.kube_contexts[ctx], part)
    fs.kube_ctx = saved
    fill(fs.kube_contexts[fs.kube_ctx], spec)


def check_kube(fs, spec: dict) -> tuple[bool, str]:
    """Check the simulated cluster against a challenge's `check: k8s:` block.

    k8s:
      context: hive-prod                     the current context
      deployment: {name: scales, ready: 3, image: tallow/scales:1.1, replicas: 3, revisions: 3,
                   probes: [readiness, liveness], resources: true, env: {LOG_LEVEL: debug}, ns: default}
      service: {name: scales, endpoints: 2}
      configmap: {name: scales-config, data: {LOG_LEVEL: info}}
      secret: {name: db, keys: [password]}
      hpa: {name: scales, min: 2, max: 10, measurable: true}   measurable: the pods have CPU requests
      namespace: harbour
      no_crashloop: true                     no pod anywhere is crash-looping or stuck
      forward: {port: 8080, contains: ok}    a port-forward on localhost:8080 answers this
      absent: [{kind: Pod, name: x}]
    """
    if "context" in spec and fs.kube_ctx != spec["context"]:
        return False, f"kubectl is pointed at {fs.kube_ctx}, not {spec['context']}."
    cl = fs.cluster
    cl.settle()
    for d_spec in _as_list(spec.get("deployment")):
        ns = d_spec.get("ns", "default")
        d = cl.get("Deployment", ns, d_spec["name"])
        if d is None:
            return False, f"There's no deployment {d_spec['name']}."
        st = fs._deploy_status(d)
        c = d["spec"]["template"]["spec"]["containers"][0]
        if "image" in d_spec and c.get("image") != d_spec["image"]:
            return False, f"{d_spec['name']} runs {c.get('image')}, not {d_spec['image']}."
        if "replicas" in d_spec and cl.replicas(d) != int(d_spec["replicas"]):
            return False, f"{d_spec['name']} wants {cl.replicas(d)} replicas, not {d_spec['replicas']}."
        if "ready" in d_spec and st["readyReplicas"] < int(d_spec["ready"]):
            return False, f"Only {st['readyReplicas']} of {d_spec['name']}'s pods are ready (needs {d_spec['ready']})."
        if d_spec.get("rolled_out") and (st["updatedReplicas"] < st["replicas"] or st["readyReplicas"] < st["replicas"]):
            return False, f"{d_spec['name']}'s rollout hasn't finished: some pods aren't on the new version, or aren't ready."
        if "revisions" in d_spec and len(cl.history.get(("Deployment", ns, d_spec["name"]), [])) < int(d_spec["revisions"]):
            return False, f"{d_spec['name']} has fewer revisions than expected."
        for p in d_spec.get("probes", []) or []:
            if not c.get(p + "Probe"):
                return False, f"{d_spec['name']} has no {p} probe."
        if d_spec.get("resources"):
            res = c.get("resources") or {}
            if not (res.get("requests") and res.get("limits")):
                return False, f"{d_spec['name']} should set resource requests and limits."
        env, _ = cl.pod_env(ns, c)
        for k, v in (d_spec.get("env") or {}).items():
            if env.get(k) != str(v):
                return False, f"{d_spec['name']}'s pods should get {k}={v}."
    for s_spec in _as_list(spec.get("service")):
        ns = s_spec.get("ns", "default")
        svc = cl.get("Service", ns, s_spec["name"])
        if svc is None:
            return False, f"There's no service {s_spec['name']}."
        n = len(cl.endpoints(svc))
        if n < int(s_spec.get("endpoints", 1)):
            return False, f"The service {s_spec['name']} has {n} ready endpoint(s): its selector or the pods need fixing."
        if s_spec.get("serves"):
            status, body = cl.request(svc, None, "/")
            if status != 200 or str(s_spec["serves"]) not in body:
                return False, f"Traffic through {s_spec['name']} doesn't reach the app ({body})."
    for c_spec in _as_list(spec.get("configmap")):
        cm = cl.get("ConfigMap", c_spec.get("ns", "default"), c_spec["name"])
        if cm is None:
            return False, f"There's no ConfigMap {c_spec['name']}."
        for k, v in (c_spec.get("data") or {}).items():
            if _data(cm).get(k) != str(v):
                return False, f"The ConfigMap {c_spec['name']} should hold {k}={v}."
    for s_spec in _as_list(spec.get("secret")):
        sec = cl.get("Secret", s_spec.get("ns", "default"), s_spec["name"])
        if sec is None:
            return False, f"There's no Secret {s_spec['name']}."
        for k in s_spec.get("keys", []) or []:
            if k not in _data(sec):
                return False, f"The Secret {s_spec['name']} has no key {k}."
    for h_spec in _as_list(spec.get("hpa")):
        hpa = cl.get("HorizontalPodAutoscaler", h_spec.get("ns", "default"), h_spec["name"])
        if hpa is None:
            return False, f"There's no autoscaler {h_spec['name']}."
        sp = hpa.get("spec") or {}
        if "min" in h_spec and int(sp.get("minReplicas", 1)) != int(h_spec["min"]):
            return False, f"The autoscaler's minimum should be {h_spec['min']}."
        if "max" in h_spec and int(sp.get("maxReplicas", 0)) != int(h_spec["max"]):
            return False, f"The autoscaler's maximum should be {h_spec['max']}."
        if "cpu" in h_spec and cl.hpa_target(hpa) != int(h_spec["cpu"]):
            return False, f"The autoscaler should aim for {h_spec['cpu']}% CPU."
        if h_spec.get("measurable"):
            target = cl.get("Deployment", h_spec.get("ns", "default"), (sp.get("scaleTargetRef") or {}).get("name", ""))
            if target is None or cl.hpa_desired(hpa, target) is None:
                return False, "The autoscaler shows <unknown>: the pods have no CPU request to measure against."
    if spec.get("namespace") and spec["namespace"] not in cl.namespaces:
        return False, f"There's no namespace {spec['namespace']}."
    if spec.get("no_crashloop"):
        bad = [(n, p) for (_, n), p in cl.pods.items() if p["state"].reason or not p["node"]]
        if bad:
            return False, f"The pod {bad[0][0]} is {bad[0][1]['state'].status if bad[0][1]['node'] else 'Pending'}."
    if spec.get("forward"):
        f = spec["forward"]
        res = fs.kube_curl(int(f["port"]), f.get("path", "/"))
        body = res.text if isinstance(res, Res) else res
        if res is None:
            return False, f"Nothing is port-forwarded to localhost:{f['port']}."
        if isinstance(res, Res) and res.status or str(f.get("contains", "")) not in str(body):
            return False, f"localhost:{f['port']} doesn't answer as it should."
    for a in spec.get("absent", []) or []:
        kind = KINDS.get(str(a["kind"]).lower(), a["kind"])
        if kind == "Pod" and any(n == a["name"] for (_, n) in cl.pods):
            return False, f"The pod {a['name']} is still there."
        if kind != "Pod" and cl.get(kind, a.get("ns", "default"), a["name"]) is not None:
            return False, f"The {kind} {a['name']} is still there."
    return True, ""


def _as_list(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]
