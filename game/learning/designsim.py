"""A deliberately simple traffic simulation for system-design puzzles.

The player builds a design (CDN? load balancer? how many app servers? cache?
read replicas? how many database shards?) and we push the challenge's traffic
through it:

    clients ──► [CDN] ──► [LB] ──► app servers ×N ──► [cache] ──► DB shards ×S (each: primary + replicas)

The numbers are made up but the *shape* is real, which is the point:
  * a CDN takes static files off your servers entirely
  * without a load balancer, clients can only reach one server's address
  * a busy server gets slow long before it falls over (queueing)
  * an overloaded tier drops requests (errors)
  * a single node is a single point of failure
  * caches absorb reads; replicas share reads; only the primary takes writes
  * sharding splits writes (and data) across primaries
  * a hot key lives on ONE shard: sharding can't spread it, but a cache absorbs it

No pygame here, so it is easy to test and reuse.
"""
from __future__ import annotations

import itertools
from dataclasses import asdict, dataclass, field

# capacity is requests/second one node can serve; latency in ms when idle
APP_CAP, APP_MS = 400, 30
DB_CAP, DB_MS = 1500, 10
REPLICA_CAP = 1500
CACHE_CAP, CACHE_MS, CACHE_HIT = 20000, 2, 0.8
LB_MS, CDN_MS = 1, 8
COST = {"cdn": 3, "lb": 2, "app": 2, "cache": 3, "replica": 3, "db": 4}
LABELS = {"cdn": "CDN", "lb": "Load balancer", "app": "App servers", "cache": "Cache",
          "replicas": "Read replicas", "shards": "DB shards"}
MAX = {"app": 12, "replicas": 3, "shards": 4}


@dataclass
class Spec:
    peak_rps: float            # all requests at the busiest moment
    read_ratio: float = 0.8    # share of dynamic requests that only read
    static_ratio: float = 0.0  # share of ALL requests that are static files (images, scripts, css)
    p99_ms: float = 200        # 99% of dynamic requests must finish faster than this
    max_error: float = 0.001   # at most 0.1% of requests may fail
    survive_failure: bool = False  # must keep working when one app server dies
    budget: int = 99
    hot_key_share: float = 0.0  # share of READS that all want the same few keys (a viral link)
    palette: list[str] = field(default_factory=lambda: ["cdn", "lb", "app"])

    @classmethod
    def from_dict(cls, d: dict) -> "Spec":
        fields = cls.__dataclass_fields__
        return cls(**{k: v for k, v in d.items() if k in fields})


@dataclass
class Design:
    cdn: bool = False
    lb: bool = False
    app: int = 1
    cache: bool = False
    replicas: int = 0   # read replicas PER SHARD
    shards: int = 1

    @classmethod
    def from_dict(cls, d: dict | None) -> "Design":
        d = d or {}
        return cls(bool(d.get("cdn", False)), bool(d.get("lb", False)), int(d.get("app", 1)),
                   bool(d.get("cache", False)), int(d.get("replicas", 0)), int(d.get("shards", 1)))

    def to_dict(self) -> dict:
        return asdict(self)

    def cost(self) -> int:
        return (COST["cdn"] * self.cdn + COST["lb"] * self.lb + COST["app"] * self.app +
                COST["cache"] * self.cache + self.shards * (COST["db"] + COST["replica"] * self.replicas))

    def summary(self) -> str:
        parts = (["CDN"] if self.cdn else []) + (["LB"] if self.lb else []) + [f"{self.app} app"]
        parts += ["cache"] if self.cache else []
        db = "DB" if self.shards == 1 else f"{self.shards} DB shards"
        if self.replicas:
            db += f" + {self.replicas} replica(s)" + (" each" if self.shards > 1 else "")
        return " → ".join(parts + [db])


@dataclass
class Tier:
    name: str
    load: float
    capacity: float
    util: float
    latency: float


@dataclass
class Outcome:
    tiers: list[Tier]
    p99_ms: float
    error: float
    cost: int


def _latency(base: float, util: float) -> float:
    """Queueing: a server at 50% is a bit slower, at 90% much slower, overloaded = timeouts."""
    if util >= 1.0:
        return base * 10
    return base * (1 + 3 * util ** 3)


def cache_hit_ratio(spec: Spec) -> float:
    """Hot keys are always in the cache; the rest hit at the usual rate."""
    return spec.hot_key_share + (1 - spec.hot_key_share) * CACHE_HIT


def run(spec: Spec, d: Design, failure: bool = False) -> Outcome:
    total = spec.peak_rps
    static = total * spec.static_ratio
    dynamic = total - static
    app_load = dynamic + (0 if d.cdn else static)
    # Without a load balancer, clients know one server's address, so only one does any work.
    working = d.app if d.lb else 1
    if failure:
        working -= 1
    tiers: list[Tier] = []
    served = 1.0
    if working <= 0:
        app_util, served = float("inf"), 0.0
    else:
        app_util = app_load / (working * APP_CAP)
        if app_util > 1:
            served *= 1 / app_util
    app_lat = _latency(APP_MS, app_util) if working > 0 else APP_MS * 10
    tiers.append(Tier("app", app_load, max(working, 0) * APP_CAP, app_util, app_lat))
    reads = dynamic * spec.read_ratio
    writes = dynamic - reads
    hit = cache_hit_ratio(spec) if d.cache else 0.0
    if d.cache:
        cu = reads / CACHE_CAP
        tiers.append(Tier("cache", reads, CACHE_CAP, cu, _latency(CACHE_MS, cu)))
    # Reads that reach the database. Hot-key reads all land on ONE shard (the one holding that key).
    hot_db = 0.0 if d.cache else reads * spec.hot_key_share
    cold_db = (reads - reads * spec.hot_key_share) * (1 - (CACHE_HIT if d.cache else 0.0))
    s = max(1, d.shards)
    shard_reads = hot_db + cold_db / s         # the busiest shard
    shard_writes = writes / s
    primary = shard_writes + shard_reads / (1 + d.replicas)
    pu = primary / DB_CAP
    if pu > 1:
        # only the overloaded shard's share of traffic fails
        hot_share = (shard_reads + shard_writes) / max(1e-9, (hot_db + cold_db + writes))
        served *= 1 - hot_share * (1 - 1 / pu)
    db_lat = _latency(DB_MS, pu)
    tiers.append(Tier("db", primary, DB_CAP, pu, db_lat))
    if d.replicas:
        r_load = shard_reads * d.replicas / (1 + d.replicas)
        ru = r_load / (d.replicas * REPLICA_CAP)
        tiers.append(Tier("replicas", r_load, d.replicas * REPLICA_CAP, ru, _latency(DB_MS, ru)))
    path = (LB_MS if d.lb else 0) + app_lat
    if d.cache:
        path += CACHE_MS + (1 - hit) * spec.read_ratio * db_lat + (1 - spec.read_ratio) * db_lat
    else:
        path += db_lat
    return Outcome(tiers, round(2 * path), 1 - served, d.cost())


@dataclass
class Report:
    ok: bool
    checks: list[tuple[str, bool]]   # (line, passed)
    hints: list[str]
    normal: Outcome
    failed: Outcome | None


def evaluate(spec: Spec, d: Design) -> Report:
    o = run(spec, d)
    checks = [
        (f"Errors at peak: {o.error:.1%} (max {spec.max_error:.1%})", o.error <= spec.max_error),
        (f"p99 latency: {o.p99_ms:.0f} ms (max {spec.p99_ms:.0f} ms)", o.p99_ms <= spec.p99_ms),
        (f"Cost: {o.cost} (budget {spec.budget})", o.cost <= spec.budget),
    ]
    f = None
    if spec.survive_failure:
        f = run(spec, d, failure=True)
        checks.append((f"One app server dies: errors {f.error:.1%}", f.error <= spec.max_error))
    hints = hint_lines(spec, d, o, f)
    return Report(all(p for _, p in checks), checks, hints, o, f)


def hint_lines(spec: Spec, d: Design, o: Outcome, f: Outcome | None) -> list[str]:
    hints = []
    app = next(t for t in o.tiers if t.name == "app")
    if d.app > 1 and not d.lb:
        hints.append(f"Without a load balancer, clients only know one server's address: {d.app - 1} of your "
                     f"servers sit idle.")
    if spec.static_ratio >= 0.3 and not d.cdn and "cdn" in spec.palette:
        hints.append(f"{spec.static_ratio:.0%} of traffic is static files. A CDN serves those from the edge, "
                     f"so they never reach your servers.")
    if app.util >= 1:
        hints.append(f"The app tier is overloaded ({app.util:.0%} of capacity): requests are being dropped.")
    elif app.util > 0.75:
        hints.append(f"App servers run at {app.util:.0%}: busy servers queue requests and get slow.")
    db = next(t for t in o.tiers if t.name == "db")
    if db.util > 0.75:
        writes = spec.peak_rps * (1 - spec.static_ratio) * (1 - spec.read_ratio)
        label = "The busiest database shard's primary" if d.shards > 1 else "The database primary"
        hints.append(f"{label} is at {db.util:.0%}.")
        if spec.hot_key_share >= 0.2 and not d.cache and d.shards > 1:
            hints.append(f"{spec.hot_key_share:.0%} of reads want the same hot keys, and a key lives on one shard: "
                         f"more shards can't spread it. Something in front of the database must absorb it.")
        elif writes / max(1, d.shards) > DB_CAP * 0.6 and "shards" in spec.palette:
            hints.append(f"About {writes:,.0f} writes/s all go to a primary. Replicas only help reads; "
                         f"splitting the data across shards splits the writes.")
        elif "cache" in spec.palette or "replicas" in spec.palette:
            hints.append("A cache or read replicas take reads off it.")
    if f is not None and f.error > spec.max_error:
        if d.app == 1 or not d.lb:
            hints.append("One server (or one address) is a single point of failure: when it dies, everything stops.")
        else:
            hints.append("When one server dies, the others can't absorb its share. Leave some headroom.")
    if o.cost > spec.budget:
        hints.append("Over budget: is every component earning its place?")
    return hints


def options(spec: Spec):
    """Every design the palette allows."""
    p = spec.palette
    for cdn, lb, app, cache, rep, sh in itertools.product(
            [False, True] if "cdn" in p else [False], [False, True] if "lb" in p else [False],
            range(1, MAX["app"] + 1) if "app" in p else [1], [False, True] if "cache" in p else [False],
            range(0, MAX["replicas"] + 1) if "replicas" in p else [0],
            range(1, MAX["shards"] + 1) if "shards" in p else [1]):
        yield Design(cdn, lb, app, cache, rep, sh)


def cheapest(spec: Spec) -> Design | None:
    """The cheapest design that passes every requirement, ignoring the budget."""
    best = None
    relaxed = Spec(**{**asdict(spec), "budget": 10 ** 6})
    for d in sorted(options(spec), key=Design.cost):
        if best is not None and d.cost() > best.cost():
            break
        if evaluate(relaxed, d).ok:
            best = d
            break
    return best
