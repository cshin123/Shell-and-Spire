"""Systems design challenge generators (the Spire of Architects).

Same idea as the Linux generators: every call builds a new question with new
numbers, names and scenarios, and the answer is computed, not memorized.
"""
from __future__ import annotations

import math

from . import designsim
from .generators import gen, mc

SERVICES = ["the courier guild's tracker", "the Spire's ferry booking site", "the archive's catalogue",
            "the market's price board", "the lantern-post message board", "the toll-gate ticket office",
            "the aqueduct sensor dashboard", "the guild hall's member portal"]
RESOURCES = ["courier", "booking", "scroll", "ferry", "order", "member", "lantern", "ticket"]


def svc(r):
    return r.choice(SERVICES)


# ================================================================ Tier 1: Foundations
CLIENT_SERVER = [
    ("Drawing the page and running its buttons in the browser", "The client"),
    ("Checking a password against the stored hash", "The server"),
    ("Storing every traveler's bookings", "The server"),
    ("Deciding which records a user is allowed to see", "The server"),
    ("Remembering the user's preferred colour theme in local storage", "The client"),
    ("Validating a form field instantly as you type (for convenience)", "The client"),
    ("Enforcing the real rule that a ticket can't be sold twice", "The server"),
    ("Sending the request that starts the conversation", "The client"),
]


@gen("sd.client_server")
def where_it_runs(r):
    task, side = r.choice(CLIENT_SERVER)
    return {"type": "mc", "prompt": f"In a classic web app, which side does this?  {task}.",
            "options": ["The client", "The server"], "answer": side,
            "explanation": "The client (browser, app) presents things and starts requests. The server owns the "
                           "data and enforces the rules, because the client can't be trusted: anyone can change "
                           "code running on their own machine."}


@gen("sd.client_server")
def count_requests(r):
    imgs, scripts, css = r.randint(1, 6), r.randint(0, 4), r.randint(0, 2)
    n = 1 + imgs + scripts + css
    return {"type": "fill", "label": "Count",
            "prompt": f"A browser loads a page from {svc(r)}. The HTML references {imgs} image(s), "
                      f"{scripts} script(s) and {css} stylesheet(s). Nothing is cached. How many HTTP requests "
                      f"does the browser make in total?",
            "answers": [str(n)], "difficulty": 2,
            "explanation": f"One request for the HTML itself, then one per referenced file: 1 + {imgs} + {scripts} + "
                           f"{css} = {n}. (This is why page weight and CDNs matter.)",
            "hint": "Don't forget the page itself."}


METHODS = [
    ("Fetch {r} #{n}'s details", "GET"), ("List all {r}s for today", "GET"),
    ("Create a brand-new {r}", "POST"), ("Submit a new {r} form", "POST"),
    ("Replace {r} #{n} entirely with a new version", "PUT"),
    ("Change only the status field of {r} #{n}", "PATCH"),
    ("Remove {r} #{n}", "DELETE"), ("Cancel and delete {r} #{n}", "DELETE"),
]
METHOD_WHY = {"GET": "GET reads without changing anything.", "POST": "POST creates something new (not idempotent).",
              "PUT": "PUT replaces the whole resource (idempotent).", "PATCH": "PATCH changes part of a resource.",
              "DELETE": "DELETE removes a resource."}


@gen("sd.http_methods")
def pick_method(r):
    task, method = r.choice(METHODS)
    task = task.format(r=r.choice(RESOURCES), n=r.randint(2, 999))
    return mc(r, f"Which HTTP method fits best?  {task}.", method, list(METHOD_WHY), METHOD_WHY[method],
              n=5, why={k: v for k, v in METHOD_WHY.items() if k != method})


@gen("sd.http_methods")
def idempotent(r):
    q = r.choice(["dup", "safe"])
    if q == "dup":
        return mc(r, f"A flaky connection makes the client send the same request twice to {svc(r)}. With which "
                     f"method could that create TWO new records?", "POST", ["GET", "PUT", "DELETE"],
                  "POST is not idempotent: each call creates something new. GET, PUT and DELETE give the same end "
                  "state however many times you repeat them, which is why retries are safe for them.")
    return mc(r, "Which method should never change anything on the server (it is 'safe')?", "GET",
              ["POST", "PUT", "PATCH", "DELETE"],
              "GET is safe: it only reads. That's what lets browsers, caches and crawlers call it freely.")


STATUS = [
    (200, "OK", "the request worked and here's the data"),
    (201, "Created", "a new resource was created"),
    (204, "No Content", "it worked and there's nothing to send back (e.g., after a delete)"),
    (301, "Moved Permanently", "the page has a new address for good"),
    (302, "Found", "go to this other address for now (a temporary redirect)"),
    (304, "Not Modified", "your cached copy is still good, use it"),
    (400, "Bad Request", "the request itself is malformed"),
    (401, "Unauthorized", "you haven't proven who you are (log in first)"),
    (403, "Forbidden", "we know who you are, and you're not allowed"),
    (404, "Not Found", "nothing exists at that address"),
    (409, "Conflict", "the request clashes with the current state (e.g., that username is taken)"),
    (429, "Too Many Requests", "you're being rate-limited, slow down"),
    (500, "Internal Server Error", "the server hit a bug"),
    (502, "Bad Gateway", "a proxy got a broken answer from the server behind it"),
    (503, "Service Unavailable", "the server is overloaded or down for maintenance"),
    (504, "Gateway Timeout", "a proxy gave up waiting for the server behind it"),
]


@gen("sd.http_status")
def status_for_situation(r):
    code, name, meaning = r.choice(STATUS)
    wrong = [f"{c} {n}" for c, n, _ in STATUS if c != code]
    close = [f"{c} {n}" for c, n, _ in STATUS if c // 100 == code // 100 and c != code]
    pool = close + r.sample(wrong, 4)
    return mc(r, f"Which status code means: {meaning}?", f"{code} {name}", pool,
              f"{code} {name}: {meaning}. The first digit gives the family: 2xx success, 3xx redirect, "
              f"4xx the client's mistake, 5xx the server's.")


@gen("sd.http_status")
def status_family(r):
    code, name, meaning = r.choice(STATUS)
    fam = {2: "Success", 3: "Redirect", 4: "Client error", 5: "Server error"}[code // 100]
    return {"type": "mc", "prompt": f"The {svc(r)} replies {code}. Without knowing the exact code, what kind "
                                    f"of response is it?",
            "options": ["Success", "Redirect", "Client error", "Server error"], "answer": fam,
            "explanation": f"{code} is {name} ({meaning}). 2xx success, 3xx redirect, 4xx client error, "
                           f"5xx server error."}


DNS_RECORDS = [
    ("map {d} to an IPv4 address", "A"), ("map {d} to an IPv6 address", "AAAA"),
    ("make www.{d} an alias of {d}", "CNAME"), ("say which servers receive email for {d}", "MX"),
    ("say which name servers are authoritative for {d}", "NS"),
    ("publish a text value to prove you own {d}", "TXT"),
]
DOMAINS = ["spire.city", "couriers.guild", "ferry.spire", "lantern.post", "archive.lore", "tolls.gate"]


@gen("sd.dns")
def record_type(r):
    task, rec = r.choice(DNS_RECORDS)
    d = r.choice(DOMAINS)
    return mc(r, f"Which DNS record type would you add to {task.format(d=d)}?", rec,
              ["A", "AAAA", "CNAME", "MX", "NS", "TXT"],
              "A = IPv4 address, AAAA = IPv6, CNAME = alias to another name, MX = mail servers, "
              "NS = authoritative name servers, TXT = free text (often ownership proofs).")


@gen("sd.dns")
def resolution_order(r):
    d = r.choice(DOMAINS)
    tld = d.split(".")[-1]
    steps = [f"The browser checks its own cache for {d}",
             "The OS asks the recursive resolver",
             "The resolver asks a root server",
             f"The root points to the .{tld} servers",
             f"The .{tld} server points to {d}'s authoritative server",
             "The authoritative server answers with the IP",
             "The browser connects to that IP"]
    k = r.randint(4, 5)
    idx = sorted(r.sample(range(len(steps)), k))
    return {"type": "order", "difficulty": 2, "prompt": f"Nothing is cached. Put these steps for reaching {d} in order.",
            "items": [steps[i] for i in idx],
            "explanation": "Resolution walks down the tree from the most general to the most specific: "
                           "root → top-level domain → the domain's own authoritative server. Caches at every "
                           "level skip most of this on later visits."}


@gen("sd.dns")
def ttl_math(r):
    ttl = r.choice([60, 300, 600, 1800, 3600])
    h = r.randint(9, 16)
    m = r.choice([0, 10, 20, 30, 40])
    end = h * 60 + m + ttl // 60
    ans = f"{end // 60:02d}:{end % 60:02d}"
    return {"type": "fill", "label": "Compute", "difficulty": 2,
            "prompt": f"{r.choice(DOMAINS)} has a TTL of {ttl} seconds. A resolver cached it at "
                      f"{h:02d}:{m:02d}, and right after that you changed the IP. Until what time (HH:MM) might "
                      f"that resolver still hand out the OLD address?",
            "answers": [ans, ans.lstrip("0")],
            "explanation": f"A cached record lives for its TTL: {ttl} s = {ttl // 60} min after {h:02d}:{m:02d} is "
                           f"{ans}. That's why you lower the TTL BEFORE migrating servers.",
            "hint": "Convert the TTL to minutes."}


@gen("sd.latency_throughput")
def throughput(r):
    ms = r.choice([5, 10, 20, 25, 40, 50, 100, 200])
    workers = r.choice([1, 1, 2, 4, 8, 10])
    ans = workers * 1000 / ms
    w = "one at a time" if workers == 1 else f"with {workers} workers in parallel"
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0.1, "unit": "requests/second",
            "prompt": f"Each request to {svc(r)} takes {ms} ms of work, handled {w}. What's the most requests per "
                      f"second it can serve?",
            "explanation": f"One worker finishes 1000 / {ms} = {1000 / ms:g} requests a second; ×{workers} "
                           f"= {ans:g}. Latency is how long ONE request takes; throughput is how many finish per "
                           f"second.",
            "hint": "How many requests fit into 1000 ms?"}


@gen("sd.latency_throughput")
def littles_law(r):
    rps = r.choice([200, 500, 800, 1200, 2000, 5000])
    ms = r.choice([20, 50, 100, 150, 250])
    ans = rps * ms / 1000
    return {"type": "estimate", "difficulty": 3, "answer": ans, "tolerance": 0.15, "unit": "requests in flight",
            "prompt": f"{svc(r).capitalize()} handles {rps} requests per second, and each takes {ms} ms on "
                      f"average. About how many requests are in progress at any moment?",
            "explanation": f"Little's law: in-flight = throughput × latency = {rps} × {ms / 1000:g} s = {ans:g}. "
                           f"It tells you how many connections, threads or workers you'll need.",
            "hint": "Multiply requests per second by seconds per request."}


@gen("sd.latency_throughput")
def which_improves(r):
    change, ans, why = r.choice([
        ("Add three more identical servers behind the load balancer", "Throughput",
         "More servers handle more requests at once, but each request still takes as long."),
        ("Move the database next to the app servers instead of across the ocean", "Latency",
         "Each request stops waiting for a long network trip, so it finishes sooner."),
        ("Make the slow database query use an index", "Both",
         "Each request is faster (latency) AND the database frees up sooner to serve more (throughput)."),
        ("Let each worker handle more requests at once by batching", "Throughput",
         "Batching gets more done per second, often making each single request a little slower."),
    ])
    return {"type": "mc", "prompt": f"{change}. What does this mainly improve?",
            "options": ["Latency", "Throughput", "Both", "Neither"], "answer": ans, "explanation": why}


LATENCIES = [
    ("Read from the CPU's L1 cache", 1e-9, "about 1 ns"),
    ("Read from main memory (RAM)", 100e-9, "about 100 ns"),
    ("Random read from an SSD", 100e-6, "about 0.1 ms"),
    ("Round trip within one datacenter", 0.5e-3, "about 0.5 ms"),
    ("Read 1 MB sequentially from an SSD", 1e-3, "about 1 ms"),
    ("Disk seek on a spinning hard drive", 10e-3, "about 10 ms"),
    ("Round trip from one continent to another", 150e-3, "about 150 ms"),
]


@gen("sd.latency_numbers")
def order_latencies(r):
    for _ in range(50):
        pick = sorted(r.sample(LATENCIES, 4), key=lambda x: x[1])
        if all(b[1] / a[1] >= 2.5 for a, b in zip(pick, pick[1:])):
            break
    return {"type": "order", "difficulty": 2, "prompt": "Order these from FASTEST to SLOWEST.",
            "items": [p[0] for p in pick],
            "explanation": "  ·  ".join(f"{p[0]}: {p[2]}" for p in pick) +
                           ". Memory is ~1000× faster than SSD, which is far faster than any network hop across "
                           "the world."}


@gen("sd.latency_numbers")
def how_long(r):
    name, _, label = r.choice(LATENCIES)
    return mc(r, f"Roughly how long does this take?  {name}.", label, [l[2] for l in LATENCIES],
              f"{name}: {label}. You don't need exact numbers, just the right order of magnitude.")


@gen("sd.latency_numbers")
def how_many_fit(r):
    a, b = sorted(r.sample(LATENCIES[1:], 2), key=lambda x: x[1])
    if b[1] / a[1] < 5:
        a, b = LATENCIES[1], LATENCIES[6]
    ans = b[1] / a[1]
    return {"type": "estimate", "difficulty": 3, "answer": ans, "tolerance": 0.6, "unit": "times",
            "prompt": f"Roughly how many '{a[0].lower()}' operations take as long as one "
                      f"'{b[0].lower()}'? (Order of magnitude is fine.)",
            "explanation": f"{b[2]} ÷ {a[2]} ≈ {ans:,.0f}. Ratios like this tell you what to avoid inside a loop.",
            "hint": f"{a[0]}: {a[2]}."}


@gen("sd.estimation")
def qps_from_users(r):
    dau = r.choice([1, 2, 5, 10, 20, 50, 100, 200]) * 1_000_000
    per = r.choice([2, 5, 10, 20, 40])
    peak = r.choice([1, 2, 3])
    avg = dau * per / 86_400
    ans = avg * peak
    what = "on average" if peak == 1 else f"at peak, which is about {peak}× the average"
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0.5, "unit": "requests/second",
            "prompt": f"{svc(r).capitalize()} has {dau / 1e6:g} million daily users, each making about {per} "
                      f"requests a day. Roughly how many requests per second {what}?",
            "explanation": f"{dau / 1e6:g}M × {per} = {dau * per / 1e6:g}M requests a day. A day is ~86,400 s "
                           f"(call it 100k): ≈ {avg:,.0f}/s average" +
                           (f", ×{peak} ≈ {ans:,.0f}/s at peak." if peak > 1 else "."),
            "hint": "Requests per day ÷ ~100,000 seconds."}


@gen("sd.estimation")
def storage_years(r):
    per_day = r.choice([1, 5, 10, 50, 100]) * 1_000_000
    size = r.choice([100, 500, 1000, 2000])  # bytes
    years = r.choice([1, 3, 5, 10])
    ans = per_day * size * 365 * years
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0.5, "unit": "bytes",
            "prompt": f"{svc(r).capitalize()} stores {per_day / 1e6:g} million new records a day, each about "
                      f"{size} bytes. How much storage after {years} year(s)? (Answer in bytes; units like "
                      f"500GB or 2TB are fine.)",
            "explanation": f"{per_day / 1e6:g}M × {size} B = {per_day * size / 1e9:g} GB a day; × 365 × {years} ≈ "
                           f"{ans / 1e12:.3g} TB.",
            "hint": "Per day, then × 365, then × years. 1 TB = 10^12 bytes."}


@gen("sd.estimation")
def bandwidth(r):
    rps = r.choice([100, 500, 1000, 5000, 20000])
    kb = r.choice([2, 10, 50, 200])
    ans = rps * kb * 1000
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0.5, "unit": "bytes per second",
            "prompt": f"{svc(r).capitalize()} serves {rps:,} responses a second, each about {kb} KB. Roughly how "
                      f"many bytes per second leave the servers? (MB or GB units are fine.)",
            "explanation": f"{rps:,} × {kb} KB = {rps * kb:,} KB/s ≈ {ans / 1e6:.3g} MB/s.",
            "hint": "Multiply, then convert: 1 MB = 1000 KB."}


# ================================================================ Tier 2: Scaling out
SCALE_CASES = [
    ("Your single server is at 90% CPU and you can't change the code. The quickest fix today?",
     "Vertical: move to a bigger machine", "Bigger hardware is the fastest change, but it has a ceiling and is "
                                           "still one machine."),
    ("Traffic will grow 50× over two years and must survive a machine dying.",
     "Horizontal: add more machines", "Only many machines can grow without limit and survive one failing."),
    ("You need the app to keep running while you patch one machine at a time.",
     "Horizontal: add more machines", "With several machines behind a load balancer, you can take one out "
                                      "at a time."),
    ("A small internal tool is slow because its one machine has too little RAM.",
     "Vertical: move to a bigger machine", "For small, simple systems, more RAM on one box is cheap and simple."),
]


@gen("sd.scaling")
def vertical_or_horizontal(r):
    q, ans, why = r.choice(SCALE_CASES)
    return {"type": "mc", "prompt": q, "options": ["Vertical: move to a bigger machine", "Horizontal: add more machines"],
            "answer": ans, "explanation": why + " Vertical = bigger box; horizontal = more boxes."}


@gen("sd.scaling")
def servers_needed(r):
    peak = r.choice([2, 3, 5, 8, 12, 20, 30]) * 1000
    cap = r.choice([500, 800, 1000, 2000])
    head = r.choice([0.6, 0.7, 0.8])
    ans = math.ceil(peak / (cap * head))
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0.15, "unit": "servers",
            "prompt": f"Peak traffic is {peak:,} requests/second. One server handles {cap:,}/s, and you want each "
                      f"to run at no more than {head:.0%} so there's headroom. How many servers?",
            "explanation": f"Each server should take {cap:,} × {head:.0%} = {cap * head:,.0f}/s. "
                           f"{peak:,} ÷ {cap * head:,.0f} = {peak / (cap * head):.1f} → round up to {ans}.",
            "hint": "Usable capacity per server = capacity × target utilization."}


def design_puzzle(r, palette: list[str], failure_chance: float, concept_note: str) -> dict:
    for _ in range(200):
        spec = designsim.Spec(
            peak_rps=r.choice([600, 900, 1200, 1500, 2000, 2400, 3000]),
            read_ratio=0.8,
            static_ratio=r.choice([0.0, 0.3, 0.5, 0.6]) if "cdn" in palette else 0.0,
            p99_ms=r.choice([150, 180, 220]),
            survive_failure=r.random() < failure_chance,
            palette=palette)
        best = designsim.cheapest(spec)
        if best is None or best.app < 2:
            continue
        spec.budget = best.cost() + r.choice([0, 2, 3])
        if designsim.evaluate(spec, designsim.Design()).ok:
            continue
        reqs = [f"{spec.peak_rps:,.0f} requests/s at peak",
                f"{spec.static_ratio:.0%} of them static files" if spec.static_ratio else "no static files",
                f"p99 under {spec.p99_ms:.0f} ms", "at most 0.1% errors", f"budget {spec.budget}"]
        if spec.survive_failure:
            reqs.append("must survive one app server dying")
        return {"type": "design", "difficulty": 3,
                "prompt": f"Design {svc(r)}: " + "; ".join(reqs) + ".",
                "spec": designsim.asdict(spec), "solution": best.to_dict(),
                "explanation": f"One design that works: {best.summary()} (cost {best.cost()}). {concept_note}",
                "hint": "Read the hints after a run: which tier is red?"}
    raise RuntimeError("could not build a design puzzle")


@gen("sd.scaling")
def scale_design(r):
    return design_puzzle(r, ["lb", "app"], 0.4, "Horizontal scaling: more servers, spread by a load balancer, "
                                                "with headroom so a loss doesn't topple the rest.")


STATE_PLACES = [("login session", "A shared store (like Redis) every server can reach"),
                ("shopping cart", "A shared store (like Redis) every server can reach"),
                ("half-finished upload", "Object storage every server can reach"),
                ("user's draft message", "The database, keyed by user")]


@gen("sd.stateless")
def where_state_goes(r):
    thing, ans = r.choice(STATE_PLACES)
    return mc(r, f"{svc(r).capitalize()} runs on {r.randint(3, 9)} servers behind a load balancer. Where should "
                 f"each user's {thing} live?", ans,
              ["In the memory of whichever server handled the first request",
               "In a local file on one server's disk", "In a global variable in the app",
               "A shared store (like Redis) every server can reach", "The database, keyed by user",
               "Object storage every server can reach"],
              "Keep the servers stateless: put state somewhere ALL of them can reach, so any server can handle "
              "any request, and servers can come and go freely.",
              why={"In the memory of whichever server handled the first request":
                   "The next request may land on a different server, which has never heard of it.",
                   "In a local file on one server's disk": "Other servers can't see that disk, and it dies with the server."})


@gen("sd.stateless")
def sticky_odds(r):
    n = r.choice([2, 3, 4, 5, 8, 10])
    return {"type": "estimate", "difficulty": 2, "answer": 1 / n, "tolerance": 0.1, "unit": "",
            "prompt": f"A server keeps sessions in its own memory. The load balancer picks among {n} servers at "
                      f"random. What's the chance a user's NEXT request reaches the server that has their session? "
                      f"(A fraction or a %.)",
            "explanation": f"1 in {n} = {100 / n:.0f}%. The other {100 - 100 / n:.0f}% of the time the user looks "
                           f"logged out. Fix: move sessions to a shared store (or, as a stopgap, sticky sessions).",
            "hint": "Every server is equally likely."}


L4L7 = [
    ("Send /images/... to the image servers and /api/... to the API servers", "Layer 7 (HTTP-aware)",
     "Routing by URL path needs to read the HTTP request: that's layer 7."),
    ("Spread raw TCP connections for a real-time game as fast as possible", "Layer 4 (TCP/UDP)",
     "Layer 4 only looks at addresses and ports: very fast, no HTTP needed."),
    ("Route users with a 'beta' cookie to the new version", "Layer 7 (HTTP-aware)",
     "Cookies live in HTTP headers, so only a layer-7 balancer can see them."),
    ("Pass encrypted traffic straight through without decrypting it", "Layer 4 (TCP/UDP)",
     "If you never decrypt, you can't read HTTP: layer 4 forwards the bytes as-is."),
    ("Rewrite headers and add a request id to every call", "Layer 7 (HTTP-aware)",
     "Changing headers means understanding HTTP: layer 7."),
]


@gen("sd.load_balancer")
def l4_or_l7(r):
    task, ans, why = r.choice(L4L7)
    return {"type": "mc", "prompt": f"Which kind of load balancer do you need?  {task}.",
            "options": ["Layer 4 (TCP/UDP)", "Layer 7 (HTTP-aware)"], "answer": ans, "explanation": why}


@gen("sd.load_balancer")
def health_check(r):
    n = r.randint(3, 8)
    return mc(r, f"{n} servers sit behind a load balancer. One starts failing its health checks. What does the "
                 f"load balancer do?", "Stops sending it traffic until it passes again",
              ["Keeps sending it traffic, but less", "Restarts the server", "Sends all traffic to it to test it",
               "Shuts down the whole pool"],
              "Health checks let the balancer route around a sick server automatically, which is a big part of "
              "why many small servers are more reliable than one.")


@gen("sd.load_balancer")
def lb_design(r):
    return design_puzzle(r, ["cdn", "lb", "app"], 0.5, "A load balancer is what lets several servers share the "
                                                       "work, and survive one dying.")


@gen("sd.lb_algorithms")
def round_robin(r):
    n = r.randint(2, 5)
    names = [chr(65 + i) for i in range(n)]
    k = r.randint(n + 1, 4 * n)
    ans = names[(k - 1) % n]
    return {"type": "fill", "label": "Predict", "difficulty": 2, "case_insensitive": True,
            "prompt": f"Round-robin over servers {', '.join(names)}. Request 1 goes to A. Which server gets "
                      f"request {k}?",
            "answers": [ans], "explanation": f"Round-robin cycles in order: request k goes to server "
                                             f"(k − 1) mod {n}: ({k} − 1) mod {n} = {(k - 1) % n} → {ans}."}


@gen("sd.lb_algorithms")
def least_connections(r):
    n = r.randint(3, 5)
    names = [chr(65 + i) for i in range(n)]
    conns = r.sample(range(3, 60), n)
    ans = names[conns.index(min(conns))]
    table = "\n".join(f"server {a}: {c} open connections" for a, c in zip(names, conns))
    return {"type": "mc", "prompt": "The balancer uses LEAST CONNECTIONS. Where does the next request go?",
            "code": table, "options": [f"Server {a}" for a in names], "answer": f"Server {ans}",
            "explanation": f"Least connections picks the server with the fewest open connections ({min(conns)} on "
                           f"{ans}). It adapts when some requests are much slower than others, which plain "
                           f"round-robin can't."}


@gen("sd.lb_algorithms")
def weighted(r):
    wa, wb = r.choice([(3, 1), (2, 1), (4, 1), (3, 2)])
    total = (wa + wb) * r.randint(2, 5)
    ans = total * wa // (wa + wb)
    return {"type": "fill", "label": "Compute", "difficulty": 2,
            "prompt": f"Weighted round-robin: the big server has weight {wa}, the small one weight {wb}. Out of "
                      f"{total} requests, how many go to the big server?",
            "answers": [str(ans)],
            "explanation": f"The big server gets {wa} of every {wa + wb} requests: {total} × {wa}/{wa + wb} = {ans}."}


@gen("sd.lb_algorithms")
def pick_algorithm(r):
    case, ans, why = r.choice([
        ("Each user should keep hitting the same server (for its warm local cache)", "Hash of the client's IP/ID",
         "Hashing the client to a server sends them to the same place every time."),
        ("Some requests take 10 ms and some take 10 s, unpredictably", "Least connections",
         "Least connections avoids piling more work onto servers still stuck on slow requests."),
        ("Identical servers, short similar requests, keep it simple", "Round-robin",
         "When all work looks alike, simply taking turns spreads it evenly."),
        ("One new server is twice as powerful as the others", "Weighted round-robin",
         "Weights let a bigger machine take a bigger share."),
    ])
    return {"type": "mc", "prompt": f"Which balancing algorithm fits?  {case}.",
            "options": ["Round-robin", "Least connections", "Hash of the client's IP/ID", "Weighted round-robin"],
            "answer": ans, "explanation": why}


@gen("sd.cdn")
def origin_load(r):
    total = r.choice([2000, 5000, 10000, 40000, 100000])
    hit = r.choice([0.8, 0.9, 0.95, 0.98])
    ans = total * (1 - hit)
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0.2, "unit": "requests/second",
            "prompt": f"{total:,} requests/second for static files hit the CDN, and it has a {hit:.0%} cache hit "
                      f"ratio. How many requests per second still reach your origin servers?",
            "explanation": f"Only misses go to the origin: {total:,} × (1 − {hit}) = {ans:,.0f}/s. Going from 90% "
                           f"to 99% hits cuts origin load tenfold.",
            "hint": "Only misses travel past the CDN."}


CDN_ITEMS = [("the site's logo and stylesheet", True), ("product photos", True), ("a public video trailer", True),
             ("a user's account balance", False), ("this user's private messages", False),
             ("a live auction's current bid", False), ("the JavaScript bundle", True),
             ("a personalised home page for each user", False)]


@gen("sd.cdn")
def cdn_candidate(r):
    good = [i for i, ok in CDN_ITEMS if ok]
    bad = [i for i, ok in CDN_ITEMS if not ok]
    if r.random() < 0.5:
        return mc(r, "Which is the BEST thing to serve from a CDN?", r.choice(good), bad,
                  "CDNs cache the same bytes for everyone at servers near the user. Static, public, rarely-changing "
                  "files are perfect; personal or constantly changing data isn't.")
    return mc(r, "Which of these should NOT be cached on a CDN?", r.choice(bad), good,
              "Personal or fast-changing data must come from your servers. A CDN serves the same copy to everyone.")


@gen("sd.cdn")
def cdn_design(r):
    return design_puzzle(r, ["cdn", "lb", "app"], 0.3, "A CDN takes static traffic off your servers entirely.")


PROXY_JOBS = [
    ("Decrypt HTTPS once at the edge so app servers speak plain HTTP inside the network", "TLS termination"),
    ("Compress responses before they go out to slow mobile users", "Compression"),
    ("Keep the app servers' addresses private from the internet", "Hiding the origin"),
    ("Serve a stored copy of a popular page without bothering the app", "Caching"),
    ("Send /admin to a separate, locked-down service", "Routing"),
]


@gen("sd.reverse_proxy")
def proxy_job(r):
    task, ans = r.choice(PROXY_JOBS)
    return mc(r, f"A reverse proxy in front of {svc(r)} is set up to: {task}. What is this feature called?", ans,
              [j for _, j in PROXY_JOBS],
              "A reverse proxy sits in front of your servers and handles cross-cutting jobs for them: TLS, "
              "compression, caching, routing, and hiding what's behind it.")


@gen("sd.reverse_proxy")
def forward_or_reverse(r):
    case, ans = r.choice([
        ("A company makes all employees' web traffic go through one server that filters sites", "Forward proxy"),
        ("A website puts one server in front of its app servers to take every incoming request", "Reverse proxy"),
        ("A traveller's browser sends requests through a server to hide their own address", "Forward proxy"),
        ("Nginx accepts the internet's requests and passes them to three app servers", "Reverse proxy"),
    ])
    return {"type": "mc", "prompt": f"Forward or reverse proxy?  {case}.",
            "options": ["Forward proxy", "Reverse proxy"], "answer": ans,
            "explanation": "A forward proxy acts for CLIENTS (on their side, going out). A reverse proxy acts for "
                           "SERVERS (on their side, taking requests in)."}


# ================================================================ Tier 3: Data
def data_puzzle(r, palette: list[str], kind: str, note: str) -> dict:
    """A design puzzle about the data tier.

    kind: "reads"  read-heavy, the database needs help with reads (replicas or a cache)
          "writes" write-heavy, only shards split the writes
          "hot"    a hot key: only a cache absorbs it
    """
    for _ in range(300):
        if kind == "writes":
            read_ratio, hot = r.choice([0.2, 0.25, 0.3, 0.4]), 0.0
        elif kind == "hot":
            read_ratio, hot = r.choice([0.9, 0.95, 0.99]), r.choice([0.3, 0.4, 0.5, 0.6])
        else:
            read_ratio, hot = r.choice([0.9, 0.95, 0.97, 0.99]), 0.0
        spec = designsim.Spec(peak_rps=r.choice([1500, 1800, 2000, 2400, 2800, 3000]), read_ratio=read_ratio,
                              p99_ms=r.choice([180, 200, 220]), hot_key_share=hot,
                              survive_failure=r.random() < 0.3, palette=palette)
        best = designsim.cheapest(spec)
        if best is None:
            continue
        if kind == "writes" and best.shards < 2:
            continue
        if kind == "hot" and not best.cache:
            continue
        if kind == "reads" and not (best.replicas or best.cache):
            continue
        spec.budget = best.cost() + r.choice([1, 2, 3])
        reqs = [f"{spec.peak_rps:,.0f} requests/s at peak", f"{read_ratio:.0%} reads"]
        if hot:
            reqs.append(f"{hot:.0%} of reads for the same few keys")
        reqs += [f"p99 under {spec.p99_ms:.0f} ms", f"budget {spec.budget}"]
        if spec.survive_failure:
            reqs.append("must survive one app server dying")
        return {"type": "design", "difficulty": 3,
                "prompt": f"Design the data tier for {svc(r)}: " + "; ".join(reqs) + ".",
                "spec": designsim.asdict(spec), "solution": best.to_dict(),
                "explanation": f"One design that works: {best.summary()} (cost {best.cost()}). {note}",
                "hint": "After a run, look at which tier is red, and whether it's reads or writes."}
    raise RuntimeError("could not build a data puzzle")


STORES = [
    ("a bank ledger where transfers must be all-or-nothing", "Relational (SQL)"),
    ("orders joined to customers, products and invoices for reports", "Relational (SQL)"),
    ("session tokens looked up by id, millions per second", "Key-value"),
    ("shopping carts fetched only by user id", "Key-value"),
    ("product listings whose fields differ wildly by category", "Document"),
    ("user profiles with optional, ever-changing sections", "Document"),
    ("billions of sensor readings written every day, read by time range", "Wide-column"),
    ("an append-only firehose of click events across many machines", "Wide-column"),
    ("who-follows-whom, and friends-of-friends suggestions", "Graph"),
    ("shortest routes between towns along roads", "Graph"),
]
STORE_WHY = {
    "Relational (SQL)": "Joins and ACID transactions: relational databases' home ground.",
    "Key-value": "Get and put by a single key, as fast as possible: a key-value store.",
    "Document": "Each record is a self-contained JSON-like document with its own fields: a document store.",
    "Wide-column": "Huge write volumes, spread across many machines and read by key range: wide-column.",
    "Graph": "Data that IS relationships, walked hop by hop: a graph database.",
}


@gen("sd.sql_nosql")
def pick_store(r):
    case, ans = r.choice(STORES)
    return {"type": "mc", "prompt": f"Which kind of database fits best?  {case[0].upper() + case[1:]}.",
            "options": list(STORE_WHY), "answer": ans, "explanation": STORE_WHY[ans]}


@gen("sd.sql_nosql")
def sql_strengths(r):
    sql = ["Joins across several tables", "Transactions that are all-or-nothing", "A fixed, enforced schema",
           "Rich ad-hoc queries in one language"]
    nosql = ["Spreading easily across hundreds of machines", "Records with flexible, varying fields",
             "Extremely high write throughput by key"]
    want_sql = r.random() < 0.5
    right = r.sample(sql if want_sql else nosql, r.randint(2, 3))
    wrong = r.sample(nosql if want_sql else sql, 2)
    which = "a relational (SQL) database" if want_sql else "a typical NoSQL store"
    return {"type": "multi", "difficulty": 2,
            "prompt": f"Which of these are classic strengths of {which}? Choose all that apply.",
            "options": right + wrong, "answers": right,
            "explanation": "SQL: joins, transactions, schemas, flexible queries. NoSQL: easy horizontal scaling, "
                           "flexible shapes and very high throughput by key."}


@gen("sd.indexes")
def scan_vs_index(r):
    n = r.choice([10_000, 100_000, 1_000_000, 10_000_000, 100_000_000, 1_000_000_000])
    ans = math.log2(n)
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0.25, "unit": "comparisons",
            "prompt": f"A B-tree index lets you find one row among {n:,} in about log₂(n) steps. Roughly how many "
                      f"steps is that? (A full scan would be {n:,}.)",
            "explanation": f"log₂({n:,}) ≈ {ans:.0f}. Every doubling of the table adds just one step. "
                           f"(2^10 ≈ 1,000, so each factor of 1,000 adds about 10.)",
            "hint": "2^10 ≈ 1,000; 2^20 ≈ 1 million; 2^30 ≈ 1 billion."}


@gen("sd.indexes")
def leftmost_prefix(r):
    cols = r.sample(["city", "guild", "name", "rank", "joined"], 3)
    a, b, c = cols
    uses = [f"WHERE {a} = ?", f"WHERE {a} = ? AND {b} = ?", f"WHERE {a} = ? AND {b} = ? AND {c} = ?"]
    cant = [f"WHERE {b} = ?", f"WHERE {c} = ?", f"WHERE {b} = ? AND {c} = ?"]
    if r.random() < 0.5:
        right, wrong, q = r.choice(cant), uses, "can NOT use the index efficiently"
    else:
        right, wrong, q = r.choice(uses), cant, "CAN use the index efficiently"
    return mc(r, f"A table has a composite index on ({a}, {b}, {c}). Which query {q}?", right, wrong,
              f"The index is sorted by {a}, then {b}, then {c}. A query can use it only if it starts from the "
              f"left: {a}, or {a} and {b}, and so on (the leftmost-prefix rule).")


@gen("sd.indexes")
def what_to_index(r):
    col, query = r.choice([("email", "Log a user in by their email address"),
                           ("created_at", "Show the 20 newest posts"),
                           ("courier_id", "List all deliveries for one courier"),
                           ("short_code", "Find the long URL for a short code"),
                           ("guild_id", "Join members to their guild")])
    others = [c for c in ("email", "created_at", "courier_id", "short_code", "guild_id", "bio", "avatar_url")
              if c != col]
    return mc(r, f"Which column most needs an index for this query?  {query}.", col, others,
              f"Index the column you search, sort or join by: here, {col}.")


@gen("sd.replication")
def replicas_needed(r):
    reads = r.choice([3000, 4500, 6000, 9000, 12000])
    cap = r.choice([1000, 1500, 2000])
    ans = math.ceil(reads / cap) - 1
    return {"type": "estimate", "difficulty": 2, "answer": max(1, ans), "tolerance": 0.2, "unit": "replicas",
            "prompt": f"{reads:,} reads/s hit your database. Each node (the primary or a replica) can serve "
                      f"{cap:,} reads/s. Reads are spread evenly over the primary AND its replicas. How many read "
                      f"replicas do you need, at minimum?",
            "explanation": f"{reads:,} ÷ {cap:,} = {reads / cap:.1f} → {math.ceil(reads / cap)} nodes in total. "
                           f"One is the primary, so {max(1, ans)} replica(s).",
            "hint": "Count the nodes first, then subtract the primary."}


@gen("sd.replication")
def lag_read(r):
    lag = r.choice([100, 200, 500, 800, 1500])
    gap = r.choice([50, 150, 300, 600, 1000, 2000])
    stale = gap < lag
    return {"type": "mc", "difficulty": 2,
            "prompt": f"A follower runs {lag} ms behind the leader. You update your profile, and {gap} ms later "
                      f"your next read goes to that follower. What do you see?",
            "options": ["The old profile (stale read)", "The new profile"],
            "answer": "The old profile (stale read)" if stale else "The new profile",
            "explanation": f"The follower is {lag} ms behind; your read came {gap} ms later, so it "
                           + ("hasn't applied your write yet. Read-your-own-writes from the leader fixes this."
                              if stale else "has already caught up.")}


@gen("sd.replication")
def replication_kind(r):
    case, ans, why = r.choice([
        ("Users on three continents must write with low latency to their nearest region",
         "Multi-leader", "Each region accepts writes locally; you must handle conflicts between leaders."),
        ("A simple app with one region that needs more read capacity", "Leader-follower",
         "One leader for writes, followers for reads: simple and effective."),
        ("A write must never be confirmed until a second copy definitely has it", "Synchronous replication",
         "Synchronous replication waits for the follower, trading write speed for no lag."),
        ("Followers may lag a little, but writes must stay fast", "Asynchronous replication",
         "Asynchronous replication confirms at once and ships changes afterwards."),
    ])
    return {"type": "mc", "prompt": f"Which approach fits?  {case}.",
            "options": ["Leader-follower", "Multi-leader", "Synchronous replication", "Asynchronous replication"],
            "answer": ans, "explanation": why}


@gen("sd.replication")
def replica_design(r):
    return data_puzzle(r, ["lb", "app", "replicas", "shards"], "reads",
                       "Read replicas share the reads; the primary keeps the writes.")


@gen("sd.sharding")
def which_shard(r):
    n = r.choice([3, 4, 5, 6, 8, 10])
    key = r.randint(100, 99_999)
    what = r.choice(["user_id", "order_id", "courier_id", "scroll_id"])
    return {"type": "fill", "label": "Compute", "difficulty": 1,
            "prompt": f"Rows are sharded by {what} % {n} (shards 0-{n - 1}). Which shard holds {what} {key:,}?",
            "answers": [str(key % n)],
            "explanation": f"{key:,} ÷ {n} = {key // n:,} remainder {key % n}, so shard {key % n}."}


@gen("sd.sharding")
def shards_needed(r):
    writes = r.choice([4000, 6000, 9000, 15000, 24000])
    cap = r.choice([1500, 2000, 3000])
    head = r.choice([0.7, 0.8])
    ans = math.ceil(writes / (cap * head))
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0.2, "unit": "shards",
            "prompt": f"{svc(r).capitalize()} takes {writes:,} writes/s. One primary handles {cap:,} writes/s, "
                      f"and you want each at most {head:.0%} busy. How many shards?",
            "explanation": f"Each shard should take {cap:,} × {head:.0%} = {cap * head:,.0f}/s. "
                           f"{writes:,} ÷ {cap * head:,.0f} = {writes / (cap * head):.1f} → {ans} shards. "
                           f"(Replicas wouldn't help: they copy every write.)"}


@gen("sd.sharding")
def shard_key(r):
    case, good, bad = r.choice([
        ("chat messages, always read one conversation at a time", "conversation_id",
         ["message_timestamp", "first letter of the sender's name", "the message length"]),
        ("orders, mostly read per customer", "customer_id",
         ["order_date", "country", "the order's total price"]),
        ("sensor readings from 50,000 devices, read per device", "device_id",
         ["reading_time", "sensor type", "the reading's value"]),
    ])
    return mc(r, f"Choosing a shard key for {case}. Which key is best?", good, bad,
              f"{good} spreads evenly AND keeps what's read together on one shard. Time-based keys send all new "
              f"writes to one 'latest' shard; low-variety keys (country, type, a letter) create hot shards.")


@gen("sd.sharding")
def shard_design(r):
    return data_puzzle(r, ["lb", "app", "replicas", "shards"], "writes",
                       "Writes all go to a primary: only sharding splits them.")


@gen("sd.consistent_hashing")
def ring_owner(r):
    names = r.sample(["A", "B", "C", "D", "E"], r.randint(3, 4))
    pos = sorted(r.sample(range(10, 350, 10), len(names)))
    nodes = list(zip(names, pos))
    key = r.randrange(0, 360)
    owner = next((n for n, p in nodes if p >= key), nodes[0][0])
    ring = ", ".join(f"{n}={p}" for n, p in nodes)
    return {"type": "fill", "label": "Trace", "difficulty": 2, "case_insensitive": True,
            "prompt": f"A ring runs 0-359. Nodes sit at {ring}. Each key goes to the first node at or after its "
                      f"position (wrapping past 359 to 0). Which node owns a key at {key}?",
            "answers": [owner],
            "explanation": f"From {key}, move up the ring to the next node: {owner}."
                           + (" (Past the last node, it wraps around to the first.)" if key > nodes[-1][1] else "")}


@gen("sd.consistent_hashing")
def keys_moved(r):
    n = r.choice([3, 4, 5, 9, 19])
    ring = r.random() < 0.5
    ans = 1 / (n + 1) if ring else n / (n + 1)
    how = "consistent hashing (a ring)" if ring else "hash(key) % N"
    return {"type": "estimate", "difficulty": 3, "answer": ans, "tolerance": 0.25, "unit": "",
            "prompt": f"You go from {n} to {n + 1} nodes using {how}. Roughly what fraction of keys move to a "
                      f"different node? (A fraction or a %.)",
            "explanation": (f"On a ring, the new node only takes keys from its neighbour: about 1/{n + 1} ≈ "
                            f"{1 / (n + 1):.0%}." if ring else
                            f"With % N, a key stays only if hash % {n} equals hash % {n + 1}: about 1 in {n + 1}. "
                            f"So about {n}/{n + 1} ≈ {n / (n + 1):.0%} move. That's why rings exist."),
            "hint": "On a ring the new node takes one slice; with % N nearly everything reshuffles."}


@gen("sd.id_generation")
def base62_length(r):
    n = r.choice([5e6, 3e7, 5e8, 9e8, 2e9, 6e9, 5e10, 2e11, 3e12])
    k = 1
    while 62 ** k < n:
        k += 1
    return {"type": "fill", "label": "Compute", "difficulty": 2,
            "prompt": f"How many base62 characters do you need for at least {judge_fmt(n)} unique codes? "
                      f"(62^4 ≈ 14.8 million, 62^5 ≈ 916 million, 62^6 ≈ 57 billion, 62^7 ≈ 3.5 trillion)",
            "answers": [str(k)],
            "explanation": f"62^{k} ≈ {judge_fmt(62 ** k)} is the first power of 62 at or above {judge_fmt(n)}, "
                           f"so {k} characters."}


@gen("sd.id_generation")
def id_scheme(r):
    case, ans, why = r.choice([
        ("A single small database; short, sequential ids are fine", "Auto-increment",
         "One database can hand out 1, 2, 3... cheaply. It's the simplest choice when there's one writer."),
        ("Thousands of offline devices must create ids that never clash, length doesn't matter", "UUID",
         "Random 128-bit UUIDs need no coordination at all; collisions are practically impossible."),
        ("Many servers, ids should sort by time and fit in a 64-bit integer", "Snowflake-style",
         "Timestamp + machine id + sequence: unique, time-ordered, 64 bits."),
        ("Codes for links must be short and typeable", "Base62 short codes",
         "Base62 packs a big counter or hash into very few characters."),
    ])
    return {"type": "mc", "prompt": f"Which id scheme fits?  {case}.",
            "options": ["Auto-increment", "UUID", "Snowflake-style", "Base62 short codes"], "answer": ans,
            "explanation": why}


@gen("sd.id_generation")
def snowflake_years(r):
    bits = r.choice([39, 40, 41, 42])
    ans = 2 ** bits / 1000 / 86400 / 365
    return {"type": "estimate", "difficulty": 3, "answer": ans, "tolerance": 0.3, "unit": "years",
            "prompt": f"A Snowflake-style id spends {bits} bits on a millisecond timestamp. Roughly how many years "
                      f"until that timestamp runs out? (2^10 ≈ 1,000; a year ≈ 3.15 × 10^10 ms)",
            "explanation": f"2^{bits} ≈ {2 ** bits:.3g} ms ÷ 3.15 × 10^10 ms/year ≈ {ans:.0f} years.",
            "hint": "2^40 ≈ 1.1 × 10^12."}


def judge_fmt(v: float) -> str:
    from .judge import fmt_number
    return fmt_number(v)


# ================================================================ Tier 4: Caching
@gen("sd.cache_patterns")
def db_load_after_cache(r):
    reads = r.choice([2000, 5000, 8000, 20000, 50000])
    hit = r.choice([0.8, 0.9, 0.95, 0.99])
    ans = reads * (1 - hit)
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0.2, "unit": "reads/second",
            "prompt": f"{reads:,} reads/s go through a cache with a {hit:.0%} hit ratio. How many reads per second "
                      f"still reach the database?",
            "explanation": f"Only misses reach it: {reads:,} × {1 - hit:.0%} = {ans:,.0f}/s. Going from 90% to 99% "
                           f"hits cuts database reads tenfold."}


@gen("sd.cache_patterns")
def pick_pattern(r):
    case, ans, why = r.choice([
        ("Read-heavy profiles; it's fine if the first read after a change is a little slow", "Cache-aside",
         "Cache-aside only caches what's read, and the app controls it: the common default."),
        ("Account balances must always be fresh in the cache the moment they're written", "Write-through",
         "Write-through updates cache and database together, so the cache is never stale."),
        ("Like counters hammered with increments; losing a few seconds of counts is acceptable", "Write-back",
         "Write-back batches writes in memory: very fast, at the risk of losing unflushed writes."),
        ("Payment records that must never be lost, even if the cache crashes", "Write-through",
         "Never write-back for payments: the database must have the write before you confirm."),
    ])
    return {"type": "mc", "prompt": f"Which caching pattern fits?  {case}.",
            "options": ["Cache-aside", "Write-through", "Write-back"], "answer": ans, "explanation": why}


@gen("sd.cache_patterns")
def cache_design(r):
    return data_puzzle(r, ["lb", "app", "cache", "replicas"], "reads",
                       "A cache in front of the database takes most reads off it.")


def _simulate(seq: list[str], cap: int, policy: str) -> tuple[list[str], list[str]]:
    """Run LRU or LFU; returns (final contents, evictions in order)."""
    cache: list[str] = []
    freq: dict[str, int] = {}
    evicted = []
    for k in seq:
        freq[k] = freq.get(k, 0) + 1
        if k in cache:
            cache.remove(k)
            cache.append(k)
            continue
        if len(cache) >= cap:
            if policy == "LRU":
                victim = cache[0]
            else:  # LFU, ties broken by least recent
                victim = min(cache, key=lambda x: (freq[x], cache.index(x)))
            cache.remove(victim)
            evicted.append(victim)
        cache.append(k)
    return cache, evicted


@gen("sd.eviction")
def trace_eviction(r):
    policy = r.choice(["LRU", "LRU", "LFU"])
    cap = r.choice([2, 3, 3, 4])
    keys = r.sample(["A", "B", "C", "D", "E", "F"], cap + 2)
    for _ in range(100):
        seq = [r.choice(keys) for _ in range(r.randint(cap + 3, cap + 6))]
        final, ev = _simulate(seq, cap, policy)
        if ev:
            break
    last = ev[-1]
    return {"type": "fill", "label": "Trace", "difficulty": 2, "case_insensitive": True,
            "prompt": f"An {policy} cache holds {cap} items" +
                      (" (ties go to the least recently used)" if policy == "LFU" else "") +
                      f". Requests, in order: {', '.join(seq)}. Which item was evicted LAST?",
            "answers": [last],
            "explanation": f"Tracing it, the evictions are {', '.join(ev)}; at the end the cache holds "
                           f"{', '.join(final)}. "
                           + ("LRU drops whatever was touched longest ago." if policy == "LRU" else
                              "LFU drops whatever has been used the fewest times.")}


@gen("sd.eviction")
def which_policy(r):
    case, ans, why = r.choice([
        ("Recently viewed items are the most likely to be viewed again", "LRU",
         "LRU keeps what was touched recently: the right bet when recent = likely again."),
        ("A few all-time classics are requested constantly, between bursts of one-off lookups", "LFU",
         "LFU protects long-term favourites from being pushed out by one-off requests."),
        ("You want the simplest possible policy and don't care much about hit ratio", "FIFO",
         "FIFO just drops the oldest insertion: simple, rarely the best."),
    ])
    return {"type": "mc", "prompt": f"Which eviction policy fits?  {case}.",
            "options": ["LRU", "LFU", "FIFO"], "answer": ans, "explanation": why}


@gen("sd.ttl_invalidation")
def stale_until(r):
    ttl = r.choice([30, 60, 120, 300, 600])
    h, m, sec = r.randint(9, 17), r.randint(0, 59), r.choice([0, 15, 30, 45])
    start = h * 3600 + m * 60 + sec
    end = start + ttl
    ans = f"{end // 3600:02d}:{end % 3600 // 60:02d}:{end % 60:02d}"
    return {"type": "fill", "label": "Compute", "difficulty": 2,
            "prompt": f"A price was cached at {h:02d}:{m:02d}:{sec:02d} with a TTL of {ttl} seconds, and changed in "
                      f"the database one second later. Nothing invalidates the cache. Until when (HH:MM:SS) can "
                      f"customers still see the OLD price?",
            "answers": [ans, ans.lstrip("0")],
            "explanation": f"The entry lives {ttl} s from when it was cached: {h:02d}:{m:02d}:{sec:02d} + {ttl} s = "
                           f"{ans}. Invalidating on write would have fixed it at once."}


@gen("sd.ttl_invalidation")
def ttl_tradeoff(r):
    q = r.choice(["short", "long", "stampede", "both"])
    if q == "short":
        return mc(r, "You shorten a cache's TTL from 10 minutes to 10 seconds. What happens?",
                  "Fresher data, but many more reads reach the database",
                  ["Staler data, and fewer reads reach the database", "Nothing changes",
                   "The cache uses much more memory"],
                  "Shorter TTL: entries expire sooner, so data is fresher but more requests miss.")
    if q == "long":
        return mc(r, "You lengthen a cache's TTL from 10 seconds to 1 hour, with no invalidation. What happens?",
                  "Less database load, but changes can take up to an hour to show",
                  ["More database load", "Changes show instantly", "The cache stops working"],
                  "Longer TTL: more hits, less load, staler data.")
    if q == "stampede":
        return mc(r, "Which helps prevent a cache stampede when a popular entry expires?",
                  "Let one request rebuild the entry while the others wait",
                  ["Shorten every TTL", "Add more database shards", "Switch to UUIDs"],
                  "Stampedes happen when everyone misses at once. Locking the rebuild, refreshing early or "
                  "jittering TTLs keeps the herd off the database.")
    return mc(r, "What's the usual robust approach to keeping a cache fresh?",
              "Invalidate on write, with a TTL as a safety net",
              ["TTL only, set to a year", "Never cache anything that changes", "Restart the cache hourly"],
              "Invalidation keeps it fresh; the TTL cleans up anything a writer forgot to invalidate.")


@gen("sd.hot_keys")
def hot_shard_load(r):
    reads = r.choice([6000, 9000, 12000, 20000])
    shards = r.choice([4, 5, 8, 10])
    hot = r.choice([0.2, 0.3, 0.4, 0.5])
    ans = reads * hot + reads * (1 - hot) / shards
    return {"type": "estimate", "difficulty": 3, "answer": ans, "tolerance": 0.2, "unit": "reads/second",
            "prompt": f"{reads:,} reads/s are spread over {shards} shards by hash, but {hot:.0%} of them are for "
                      f"ONE viral key. No cache. Roughly how many reads/s hit the busiest shard?",
            "explanation": f"The hot key's {reads * hot:,.0f}/s all land on its shard, plus an even share of the rest: "
                           f"{reads * (1 - hot):,.0f} ÷ {shards} = {reads * (1 - hot) / shards:,.0f}. "
                           f"Total ≈ {ans:,.0f}/s, while the other shards get only "
                           f"{reads * (1 - hot) / shards:,.0f}/s.",
            "hint": "The hot key's reads all go to one shard."}


@gen("sd.hot_keys")
def hot_design(r):
    return data_puzzle(r, ["lb", "app", "cache", "replicas", "shards"], "hot",
                       "A hot key lives on one shard; a cache absorbs it.")


@gen("sd.hot_keys")
def hot_fix(r):
    right = r.sample(["Cache the hot key", "Keep a few-second copy in each app server",
                      "Copy the hot entry to several cache nodes"], 2)
    wrong = r.sample(["Add more database shards", "Lower the TTL to 1 second", "Switch the shard key to a UUID",
                      "Add a CDN for the database"], 2)
    return {"type": "multi", "difficulty": 2,
            "prompt": "One key gets 40% of all reads, and its shard is melting. Which of these help? "
                      "Choose all that apply.",
            "options": right + wrong, "answers": right,
            "explanation": "A hot key needs copies near its readers: a cache, local in-memory copies, or several "
                           "cache copies. Re-sharding can't split a single key."}


REDIS_USES = [
    ("a leaderboard of the top 100 players", "Sorted set"),
    ("counting requests per user per minute for rate limiting", "String with INCR and a TTL"),
    ("the set of unique visitors today", "Set"),
    ("a simple job queue workers pop from", "List"),
    ("a user's profile fields, updated one at a time", "Hash"),
]


@gen("sd.redis")
def redis_structure(r):
    case, ans = r.choice(REDIS_USES)
    return mc(r, f"Which Redis data structure fits {case}?", ans, [u for _, u in REDIS_USES],
              "Sorted sets rank by score; INCR counters with a TTL make rate limits; sets keep unique members; "
              "lists work as queues; hashes hold an object's fields.")


@gen("sd.redis")
def redis_or_memcached(r):
    case, ans = r.choice([
        ("A plain, multi-threaded cache of rendered pages; losing it on restart is fine", "Memcached"),
        ("A leaderboard and rate-limit counters that should survive a restart", "Redis"),
        ("Sessions with per-key expiry, replicated to a standby", "Redis"),
        ("Pub/sub notifications between services", "Redis"),
    ])
    return {"type": "mc", "prompt": f"Redis or Memcached?  {case}.", "options": ["Redis", "Memcached"],
            "answer": ans,
            "explanation": "Memcached is a simple, fast string cache. Redis adds data structures, persistence, "
                           "replication and pub/sub."}
