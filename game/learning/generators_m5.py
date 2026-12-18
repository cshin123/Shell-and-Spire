"""Generators for M5: Linux Tiers 7–9 (networking, storage, internals) and Systems Design Tiers 5–7
(messaging, consensus, reliability).

Every call builds a new question; numbers are computed, never memorized.
"""
from __future__ import annotations

import ipaddress
import math

from .generators import gen, mc

SVCS = ["the courier guild", "the ferry booking service", "the toll-gate office", "the market's price board",
        "the lantern-post board", "the archive catalogue", "the forge orders desk", "the Spire's census"]


def svc(r):
    return r.choice(SVCS)


# ================================================================ Linux Tier 7: Networking
PORTS = [(22, "SSH"), (53, "DNS"), (80, "HTTP"), (443, "HTTPS"), (25, "SMTP (mail)"), (5432, "PostgreSQL"),
         (3306, "MySQL"), (6379, "Redis")]


@gen("linux.net.addresses")
def port_service(r):
    port, name = r.choice(PORTS)
    return mc(r, f"Which service usually listens on port {port}?", name, [n for _, n in PORTS],
              "The well-known ports: 22 ssh, 25 smtp, 53 dns, 80 http, 443 https; 5432 postgres, 3306 mysql, "
              "6379 redis.")


@gen("linux.net.addresses")
def same_network(r):
    prefix = r.choice([24, 16])
    a = ipaddress.ip_interface(f"10.{r.randint(0, 9)}.{r.randint(0, 9)}.{r.randint(2, 250)}/{prefix}")
    net = a.network
    inside = str(net.network_address + r.randint(2, net.num_addresses - 2))
    if prefix == 24:
        outside = [f"10.{a.ip.packed[1]}.{(a.ip.packed[2] + k) % 256}.{a.ip.packed[3]}" for k in (1, 2, 7)]
    else:
        outside = [f"10.{(a.ip.packed[1] + k) % 256}.{a.ip.packed[2]}.{a.ip.packed[3]}" for k in (1, 3, 11)]
    return mc(r, f"eth0 has {a.with_prefixlen}. Which address is on the SAME local network?", inside, outside,
              f"/{prefix} means the first {prefix // 8} number(s) name the network: everything in {net} is "
              "local; anything else goes through the gateway.")


ERRORS = [("Connection refused", "The host answered, but nothing listens on that port"),
          ("Connection timed out", "No answer at all: the host is down, or a firewall drops the packets"),
          ("Name or service not known", "The name didn't resolve (DNS or /etc/hosts)"),
          ("Network is unreachable", "No route to that network (check ip route)")]


@gen("linux.net.reachability")
def read_the_error(r):
    err, meaning = r.choice(ERRORS)
    tool = r.choice(["curl", "ssh", "telnet", "nc"])
    return mc(r, f"{tool} fails with \"{err}\". What does that tell you?", meaning, [m for _, m in ERRORS],
              "Refused = reached the host, closed port. Timed out = silence (down or filtered). Not known = DNS. "
              "Unreachable = routing.")


CURL_FLAGS = [("-I", "Show only the status and headers (HEAD)"), ("-L", "Follow redirects"),
              ("-v", "Show the whole conversation, request and response"), ("-f", "Exit non-zero on HTTP errors"),
              ("-o FILE", "Save the body to a file"), ("-s", "Silent: no progress meter")]


@gen("linux.net.http")
def curl_flag(r):
    flag, does = r.choice(CURL_FLAGS)
    return mc(r, f"What does curl {flag} do?", does, [d for _, d in CURL_FLAGS],
              "-I headers, -L follow, -v verbose, -f fail on 4xx/5xx, -o save, -s silent.")


@gen("linux.net.http")
def curl_exit(r):
    code, why = r.choice([(6, "Could not resolve host"), (7, "Failed to connect (refused or unreachable)"),
                          (28, "The operation timed out"), (22, "The server returned an HTTP error, and -f was used")])
    return mc(r, f"A script's curl exits with status {code}. What happened?", why,
              ["Could not resolve host", "Failed to connect (refused or unreachable)", "The operation timed out",
               "The server returned an HTTP error, and -f was used", "Everything worked"],
              "curl's exit codes: 6 resolve, 7 connect, 28 timeout, 22 HTTP error with -f, 0 success.")


RECORDS = [("A", "a name → an IPv4 address"), ("AAAA", "a name → an IPv6 address"),
           ("CNAME", "a name → another name (an alias)"), ("MX", "which server receives the domain's mail"),
           ("TXT", "free text, e.g. a verification code"), ("NS", "which servers answer for the zone")]


@gen("linux.net.dns")
def record_for(r):
    t, what = r.choice(RECORDS)
    return mc(r, f"Which DNS record type holds {what}?", t, [x for x, _ in RECORDS],
              "A/AAAA addresses, CNAME aliases, MX mail, TXT text, NS the zone's name servers.")


@gen("linux.net.dns")
def hosts_wins(r):
    name = r.choice(["vault", "relay", "forge", "ledger", "beacon"]) + ".signal"
    old, new = f"10.0.{r.randint(10, 99)}.{r.randint(2, 250)}", f"10.0.{r.randint(100, 199)}.{r.randint(2, 250)}"
    return mc(r, f"/etc/hosts has \"{old} {name}\"; DNS says {name} is {new}. Which address does curl use, and "
                 f"which does dig show?", f"curl uses {old}; dig shows {new}",
              [f"curl uses {new}; dig shows {old}", f"Both use {new}", f"Both use {old}"],
              "Programs resolve through /etc/hosts first (nsswitch.conf). dig asks DNS directly and ignores the "
              "hosts file.")


@gen("linux.net.ssh")
def ssh_file(r):
    f, what = r.choice([("~/.ssh/id_ed25519", "Your private key: never share it"),
                        ("~/.ssh/id_ed25519.pub", "Your public key: give it to servers"),
                        ("~/.ssh/authorized_keys", "Public keys allowed to log in to THIS account"),
                        ("~/.ssh/known_hosts", "Servers' host keys you've already trusted")])
    return mc(r, f"What is {f}?", what,
              ["Your private key: never share it", "Your public key: give it to servers",
               "Public keys allowed to log in to THIS account", "Servers' host keys you've already trusted"],
              "id_* is private, *.pub public; authorized_keys says who may log in here; known_hosts says which "
              "servers you trust.")


@gen("linux.net.ssh")
def rsync_slash(r):
    src = r.choice(["site", "maps", "ledgers", "www"])
    dest = r.choice(["backup", "www", "mirror"])
    slash = r.random() < 0.5
    ans = f"{dest}/{src}/..." if not slash else f"{dest}/... (the contents of {src})"
    other = f"{dest}/... (the contents of {src})" if not slash else f"{dest}/{src}/..."
    return mc(r, f"rsync -av {src}{'/' if slash else ''} wren@host:{dest}/ — where do the files land?", ans,
              [other, f"{dest}/{src}/{src}/...", "Nowhere: rsync needs --recursive"],
              "A trailing slash on the source means \"its contents\"; no slash means \"the folder itself\".")


@gen("linux.net.firewall")
def ufw_rule(r):
    port, name = r.choice([(22, "ssh"), (80, "http"), (443, "https"), (5432, "the database")])
    net = f"10.{r.randint(0, 9)}.0.0/24"
    return mc(r, f"Which ufw command opens port {port} ({name}) only to the network {net}?",
              f"sudo ufw allow from {net} to any port {port}",
              [f"sudo ufw allow {port}", f"sudo ufw allow {net}", f"sudo ufw deny from {net} to any port {port}",
               f"sudo ufw enable {port}"],
              "`allow from SOURCE to any port P` limits a rule to one network; plain `allow P` opens it to everyone.")


# ================================================================ Linux Tier 8: Storage
def _h(gb: float) -> str:
    return f"{gb:g}G"


@gen("linux.store.space")
def df_percent(r):
    size = r.choice([20, 40, 50, 100, 200])
    used = round(size * r.uniform(0.55, 0.97))
    pct = math.ceil(100 * used / size)
    return {"type": "estimate", "difficulty": 1, "answer": pct, "tolerance": 0.03, "unit": "%",
            "prompt": f"df -h shows a {_h(size)} filesystem with {_h(used)} used. What's its Use%?",
            "explanation": f"{used} ÷ {size} = {used / size:.0%}; df rounds up to {pct}%.",
            "hint": "Used ÷ size."}


@gen("linux.store.space")
def deleted_still_open(r):
    gb = r.choice([4, 8, 12, 30])
    proc = r.choice(["lanternd", "furnaced", "nginx", "scribe"])
    return mc(r, f"You rm a {gb}G log that {proc} is writing to. df doesn't change. Why?",
              f"{proc} still has the file open, so its space isn't freed until it closes it",
              ["df only updates once an hour", "rm moves files to a trash folder", "The log was a hard link to itself",
               "The disk needs fsck first"],
              "A deleted file lives on while any process holds it open. lsof +L1 finds it; restart the process "
              "(or truncate files instead of deleting them).")


@gen("linux.store.inodes")
def inode_math(r):
    inodes = r.choice([65536, 131072, 262144, 655360])
    files = int(inodes * r.uniform(0.6, 0.98))
    pct = math.ceil(100 * files / inodes)
    return {"type": "estimate", "difficulty": 2, "answer": pct, "tolerance": 0.04, "unit": "%",
            "prompt": f"A filesystem was made with {inodes:,} inodes. It holds {files:,} files and folders, all "
                      f"tiny. What's its IUse% in df -i?",
            "explanation": f"Each file uses one inode: {files:,} ÷ {inodes:,} ≈ {pct}%. At 100%, no file can be "
                           "made, whatever df -h says about space.",
            "hint": "Files ÷ inodes."}


@gen("linux.store.links")
def link_count(r):
    extra = r.randint(1, 3)
    removed = r.randint(0, extra)
    symlinks = r.randint(0, 2)
    ans = 1 + extra - removed
    return {"type": "fill", "difficulty": 2, "label": "Count",
            "prompt": f"ledger.txt starts with a link count of 1. You make {extra} hard link(s) to it with ln, "
                      f"{symlinks} symbolic link(s) with ln -s, then rm {removed} of the hard links. What link count "
                      f"does ls -l show for ledger.txt now?",
            "answers": [str(ans)],
            "explanation": f"Only hard links are extra names for the inode: 1 + {extra} − {removed} = {ans}. "
                           "Symbolic links are separate small files, and don't count.",
            "hint": "Symlinks don't change the count."}


@gen("linux.store.links")
def hard_or_soft(r):
    case, ans = r.choice([
        ("point at a directory", "Symbolic link"), ("point across to another filesystem", "Symbolic link"),
        ("keep the data even if the original name is deleted", "Hard link"),
        ("switch a `current` pointer between release folders", "Symbolic link"),
        ("share one inode, so ls -i shows the same number", "Hard link")])
    return {"type": "mc", "prompt": f"Which kind of link can {case}?", "options": ["Hard link", "Symbolic link"],
            "answer": ans,
            "explanation": "Hard links are extra names for one inode: same filesystem, files only, data survives. "
                           "Symlinks store a path: they cross filesystems and point at folders, but can dangle."}


@gen("linux.store.mount")
def fstab_field(r):
    k, name = r.choice([(1, "the device (best as UUID=...)"), (2, "the mount point"), (3, "the filesystem type"),
                        (4, "the mount options (defaults,nofail...)"), (6, "the fsck pass order")])
    return mc(r, f"In an /etc/fstab line, what is field {k}?", name,
              ["the device (best as UUID=...)", "the mount point", "the filesystem type",
               "the mount options (defaults,nofail...)", "the fsck pass order", "the owner of the files"],
              "device, mount point, type, options, dump, pass.")


@gen("linux.store.devices")
def device_name(r):
    disk = r.choice("abc")
    part = r.randint(1, 3)
    return mc(r, f"What is /dev/sd{disk}{part}?", f"Partition {part} of the disk sd{disk}",
              [f"The {part}th disk", f"Disk sd{disk}, mounted {part} time(s)", "A network share",
               "A logical volume"],
              "sda, sdb... are whole disks, in the order they were found; the number is the partition.")


@gen("linux.store.lvm")
def lvm_layer(r):
    cmd, layer = r.choice([("pvcreate", "Physical volume"), ("vgcreate", "Volume group"),
                           ("lvcreate", "Logical volume")])
    return mc(r, f"Which LVM layer does {cmd} make?", layer, ["Physical volume", "Volume group", "Logical volume",
                                                              "Filesystem"],
              "pvcreate prepares a disk (PV), vgcreate pools PVs (VG), lvcreate carves a volume (LV); then mkfs.")


# ================================================================ Linux Tier 9: Internals
ERRNOS = [("ENOENT", "No such file or directory"), ("EACCES", "Permission denied"),
          ("EADDRINUSE", "Address (port) already in use"), ("ECONNREFUSED", "Connection refused"),
          ("EMFILE", "Too many open files"), ("ENOSPC", "No space left on device")]


@gen("linux.kern.syscalls")
def errno_meaning(r):
    e, m = r.choice(ERRNOS)
    return mc(r, f"A trace line ends in \"= -1 {e}\". What went wrong?", m, [x for _, x in ERRNOS],
              "ENOENT missing, EACCES permission, EADDRINUSE port taken, ECONNREFUSED nothing listening, "
              "EMFILE fd limit, ENOSPC disk full.")


@gen("linux.kern.procfs")
def proc_file(r):
    pid = r.randint(1000, 9999)
    want, path = r.choice([("the command line it was started with", f"/proc/{pid}/cmdline"),
                           ("its open file descriptors", f"/proc/{pid}/fd/"),
                           ("its resource limits", f"/proc/{pid}/limits"),
                           ("which cgroup it's in", f"/proc/{pid}/cgroup"),
                           ("its environment variables", f"/proc/{pid}/environ")])
    others = [f"/proc/{pid}/{x}" for x in ("cmdline", "fd/", "limits", "cgroup", "environ")]
    return mc(r, f"Where in /proc do you find {want} for process {pid}?", path, others,
              "/proc/PID/ has cmdline, environ, limits, cgroup, status, and fd/ with a link per open file.")


@gen("linux.kern.procfs")
def sysctl_path(r):
    key = r.choice(["net.ipv4.ip_forward", "vm.swappiness", "fs.file-max", "net.core.somaxconn", "kernel.pid_max"])
    path = "/proc/sys/" + key.replace(".", "/")
    return {"type": "fill", "difficulty": 2, "prompt": f"sysctl {key} reads which file?",
            "answers": [path], "explanation": f"Dots become slashes under /proc/sys: {path}."}


@gen("linux.kern.fds")
def next_fd(r):
    opens = r.randint(1, 4)
    return {"type": "fill", "difficulty": 2, "label": "Count",
            "prompt": f"A new process has only stdin, stdout and stderr open. It opens {opens} file(s), one after "
                      f"another. Which file descriptor number does the LAST one get?",
            "answers": [str(2 + opens)],
            "explanation": f"0, 1 and 2 are taken; the kernel hands out the lowest free number: 3, 4, ... so the "
                           f"last is {2 + opens}."}


@gen("linux.kern.isolation")
def ns_or_cgroup(r):
    case, ans = r.choice([("its own hostname", "A namespace (uts)"), ("at most 512 MiB of RAM", "A cgroup"),
                          ("its own process numbers, starting at 1", "A namespace (pid)"),
                          ("half of one CPU", "A cgroup"), ("its own IP address and ports", "A namespace (net)"),
                          ("at most 100 processes", "A cgroup")])
    return mc(r, f"Which feature gives a container {case}?", ans,
              ["A namespace (uts)", "A cgroup", "A namespace (pid)", "A namespace (net)"],
              "Namespaces control what a process can SEE; cgroups control how much it can USE.")


@gen("linux.kern.perf")
def load_per_cpu(r):
    cpus = r.choice([2, 4, 8, 16])
    load = round(cpus * r.uniform(0.3, 2.5), 2)
    ratio = load / cpus
    ans = "Overloaded: more work than CPUs" if ratio > 1.1 else ("Busy but keeping up" if ratio > 0.7
                                                               else "Plenty of CPU to spare")
    return mc(r, f"uptime shows a 1-minute load of {load} on a machine with {cpus} CPUs. How is it doing?", ans,
              ["Overloaded: more work than CPUs", "Busy but keeping up", "Plenty of CPU to spare"],
              f"Compare load to CPUs: {load} ÷ {cpus} ≈ {ratio:.2f}. Above 1 means work is waiting for a CPU.")


@gen("linux.kern.perf")
def use_letter(r):
    thing, ans = r.choice([("vmstat's r column above the CPU count", "Saturation"),
                           ("a disk at 97% %util", "Utilization"), ("I/O errors in dmesg", "Errors"),
                           ("swapping (si/so not zero)", "Saturation"), ("CPU 85% busy", "Utilization"),
                           ("dropped packets on eth0", "Errors")])
    return {"type": "mc", "prompt": f"In the USE method, which is {thing}?",
            "options": ["Utilization", "Saturation", "Errors"], "answer": ans,
            "explanation": "Utilization = how busy; Saturation = work waiting; Errors = failures."}


@gen("linux.kern.hardening")
def sshd_first_wins(r):
    key = r.choice(["PermitRootLogin", "PasswordAuthentication", "X11Forwarding"])
    first, second = r.sample(["yes", "no"], 2)
    return mc(r, f"sshd_config has \"{key} {first}\" near the top and \"{key} {second}\" at the bottom. Which "
                 f"does sshd use?", f"{key} {first}: the first value wins",
              [f"{key} {second}: the last value wins", "Neither: sshd refuses to start", "Whichever is stricter"],
              "For most keywords sshd keeps the FIRST value it reads. Check with sudo sshd -T.")


# ================================================================ SD Tier 5: Messaging
@gen("sd.queues")
def workers_needed(r):
    rate = r.choice([120, 300, 450, 800, 1200, 2500])
    per = r.choice([15, 20, 40, 60, 75])
    ans = math.ceil(rate / per)
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0.1, "unit": "workers",
            "prompt": f"Jobs for {svc(r)} arrive at {rate}/s. Each worker handles {per}/s. How many workers keep "
                      f"the queue from growing?",
            "explanation": f"{rate} ÷ {per} = {rate / per:.1f}, so {ans}. Fewer, and the queue grows forever.",
            "hint": "Arrival rate ÷ rate per worker, rounded up."}


@gen("sd.queues")
def drain_time(r):
    backlog = r.choice([6000, 12000, 30000, 90000])
    arrive = r.choice([50, 100, 200])
    serve = arrive + r.choice([50, 100, 200, 300])
    ans = backlog / (serve - arrive)
    return {"type": "estimate", "difficulty": 3, "answer": ans, "tolerance": 0.1, "unit": "seconds",
            "prompt": f"A queue has a backlog of {backlog:,} messages. New ones arrive at {arrive}/s; the workers now "
                      f"handle {serve}/s. How long until the backlog is gone?",
            "explanation": f"It shrinks by {serve} − {arrive} = {serve - arrive}/s: {backlog:,} ÷ {serve - arrive} "
                           f"≈ {ans:,.0f} s. Only the SPARE capacity drains a backlog.",
            "hint": "How fast does the backlog actually shrink?"}


@gen("sd.pubsub")
def queue_or_topic(r):
    case, ans = r.choice([
        ("Every order event must reach billing, shipping and analytics", "Publish/subscribe (a topic)"),
        ("Resize each uploaded image once, by whichever worker is free", "A work queue"),
        ("Tell every cache node to drop a key", "Publish/subscribe (a topic)"),
        ("Send each welcome email exactly once, shared across 8 workers", "A work queue"),
        ("Let new services start listening to payments without changing the payment service",
         "Publish/subscribe (a topic)")])
    return {"type": "mc", "prompt": f"Queue or pub/sub?  {case}.",
            "options": ["A work queue", "Publish/subscribe (a topic)"], "answer": ans,
            "explanation": "A queue gives each message to ONE consumer (sharing work). Pub/sub gives a copy to EVERY "
                           "subscriber (announcing events)."}


@gen("sd.pubsub")
def fanout_count(r):
    subs = r.randint(2, 6)
    events = r.choice([100, 250, 1000])
    return {"type": "estimate", "difficulty": 1, "answer": subs * events, "tolerance": 0, "unit": "deliveries",
            "prompt": f"{events} events are published to a topic with {subs} subscribing services. How many "
                      f"deliveries happen in total?",
            "explanation": f"Each subscriber gets every event: {events} × {subs} = {subs * events}."}


@gen("sd.kafka")
def idle_consumers(r):
    parts = r.choice([3, 4, 6, 8, 12])
    consumers = parts + r.randint(-2, 5)
    consumers = max(1, consumers)
    busy = min(parts, consumers)
    return {"type": "estimate", "difficulty": 2, "answer": busy, "tolerance": 0, "unit": "consumers",
            "prompt": f"A Kafka topic has {parts} partitions. A consumer group runs {consumers} members. How many "
                      f"members receive messages?",
            "explanation": f"Each partition goes to one member of the group: min({parts}, {consumers}) = {busy}."
                           + (" The rest sit idle." if consumers > parts else ""),
            "hint": "One reader per partition per group."}


@gen("sd.kafka")
def lag(r):
    end = r.randint(500_000, 2_000_000)
    behind = r.choice([1200, 8_500, 45_000, 300_000])
    return {"type": "estimate", "difficulty": 1, "answer": behind, "tolerance": 0.02,
            "unit": "messages",
            "prompt": f"A partition's latest offset is {end:,}. The group's committed offset is {end - behind:,}. "
                      f"What's the consumer lag?",
            "explanation": f"Lag = latest − committed = {behind:,}. Watch whether it grows or shrinks."}


IDEM = [("Set the balance to 200", True), ("Add 15 to the balance", False), ("Delete booking 7", True),
        ("Create a new booking", False), ("Mark order 12 as shipped", True), ("Send a receipt raven", False),
        ("Increment the visitor counter", False), ("Replace the profile with this one", True)]


@gen("sd.idempotency")
def is_idempotent(r):
    op, yes = r.choice(IDEM)
    return {"type": "mc", "prompt": f"Is this idempotent (safe to repeat)?  {op}.", "options": ["Yes", "No"],
            "answer": "Yes" if yes else "No",
            "explanation": "Setting, replacing, deleting or moving to a named state lands in the same place however "
                           "often you repeat it. Adding, incrementing, creating and sending do not."}


@gen("sd.idempotency")
def duplicate_effect(r):
    amount = r.choice([5, 10, 20, 50])
    times = r.randint(2, 4)
    return {"type": "estimate", "difficulty": 1, "answer": amount * times, "tolerance": 0, "unit": "gold",
            "prompt": f"A non-idempotent handler does \"balance += {amount}\". The queue delivers the message "
                      f"{times} times. How much gold was added in all?",
            "explanation": f"{times} × {amount} = {amount * times}. A dedup record (or an idempotency key) would make "
                           f"it {amount}, however many deliveries."}


@gen("sd.retries")
def backoff_delay(r):
    base = r.choice([0.1, 0.25, 0.5, 1])
    cap = r.choice([5, 10, 30])
    attempt = r.randint(1, 7)
    ans = min(cap, base * 2 ** attempt)
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0.01, "unit": "seconds",
            "prompt": f"Exponential backoff: delay = min({cap}, {base:g} × 2^attempt). What's the delay for "
                      f"attempt {attempt}?",
            "explanation": f"{base:g} × 2^{attempt} = {base * 2 ** attempt:g}"
                           + (f", capped at {cap}." if base * 2 ** attempt > cap else ".") + " Add jitter on top.",
            "hint": "Double the base once per attempt, then apply the cap."}


@gen("sd.retries")
def retry_amplification(r):
    layers = r.randint(2, 4)
    tries = r.randint(2, 4)
    ans = tries ** layers
    return {"type": "estimate", "difficulty": 3, "answer": ans, "tolerance": 0, "unit": "calls",
            "prompt": f"{layers} layers each make up to {tries} attempts (1 try + {tries - 1} retries) when the "
                      f"layer below fails. The bottom service is down. How many calls reach it per user request?",
            "explanation": f"Retries multiply: {tries}^{layers} = {ans}. Retry in one layer only.",
            "hint": "Each layer multiplies the one below."}


@gen("sd.rate_limiting")
def bucket_after(r):
    cap = r.choice([10, 20, 30, 50])
    refill = r.choice([1, 2, 5, 10])
    burst = cap + r.randint(0, 20)
    wait = r.randint(1, 4)
    ans = min(cap, refill * wait)
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0, "unit": "tokens",
            "prompt": f"Token bucket: capacity {cap}, refill {refill}/s, starting full. A client sends {burst} "
                      f"requests at once, then waits {wait} s. How many tokens are in the bucket now?",
            "explanation": f"The burst empties the bucket ({min(burst, cap)} accepted). {wait} s × {refill}/s = "
                           f"{refill * wait}" + (f", capped at {cap}" if refill * wait > cap else "") + f": {ans}.",
            "hint": "Empty after the burst, then refill."}


@gen("sd.rate_limiting")
def which_limiter(r):
    case, ans = r.choice([
        ("allow short bursts, but a steady average rate", "Token bucket"),
        ("a perfectly smooth outgoing rate, bursts queued", "Leaky bucket"),
        ("the simplest counter per calendar minute", "Fixed window"),
        ("no double-limit burst at the minute boundary", "Sliding window")])
    return mc(r, f"Which rate limiter gives {case}?", ans, ["Token bucket", "Leaky bucket", "Fixed window",
                                                            "Sliding window"],
              "Token bucket: bursts + average. Leaky bucket: smooth output. Fixed window: simple, boundary bursts. "
              "Sliding window: counts the last N seconds from any moment.")


# ================================================================ SD Tier 6: Consensus
@gen("sd.cap")
def cp_or_ap(r):
    case, ans = r.choice([
        ("a bank ledger's balances", "Consistency (CP)"), ("the like count on a post", "Availability (AP)"),
        ("seats left on a ferry", "Consistency (CP)"), ("a shopping cart that can merge later", "Availability (AP)"),
        ("unique usernames", "Consistency (CP)"), ("a news feed", "Availability (AP)")])
    return {"type": "mc", "prompt": f"During a network partition, what should {case} favour?",
            "options": ["Consistency (CP)", "Availability (AP)"], "answer": ans,
            "explanation": "Money, stock and uniqueness can't be allowed to diverge (CP). Counts, feeds and "
                           "mergeable data can be briefly stale (AP)."}


@gen("sd.consistency")
def which_guarantee(r):
    case, ans = r.choice([
        ("you edit your bio, reload, and see the OLD bio", "Read-your-writes"),
        ("a score goes 100, then 90, then 100 on refresh", "Monotonic reads"),
        ("a reply shows up before the message it replies to", "Causal consistency"),
        ("replicas agree only after writes stop for a while", "Eventual consistency")])
    return mc(r, f"Which guarantee is missing (or described)?  {case}.", ans,
              ["Read-your-writes", "Monotonic reads", "Causal consistency", "Eventual consistency"],
              "Read-your-writes: you see your own writes. Monotonic: never backwards. Causal: causes before effects. "
              "Eventual: converge, someday.")


@gen("sd.quorums")
def quorum_ok(r):
    n = r.choice([3, 5, 7])
    w = r.randint(1, n)
    rr = r.randint(1, n)
    ok = rr + w > n
    return {"type": "mc", "prompt": f"N = {n}, W = {w}, R = {rr}. Is every read guaranteed to see the latest write?",
            "options": ["Yes", "No"], "answer": "Yes" if ok else "No",
            "explanation": f"R + W = {rr + w}, which is {'more than' if ok else 'not more than'} N = {n}. "
                           + ("The read and write sets must overlap." if ok else "They can miss each other.")}


@gen("sd.quorums")
def majority(r):
    n = r.choice([3, 4, 5, 6, 7, 9])
    maj = n // 2 + 1
    return {"type": "fill", "difficulty": 1, "label": "Count",
            "prompt": f"A cluster has {n} nodes. How many make a majority, and how many failures can it survive? "
                      f"Answer as \"majority, failures\" (e.g. 2, 1).",
            "answers": [f"{maj}, {n - maj}", f"{maj},{n - maj}"],
            "explanation": f"Majority = floor({n}/2) + 1 = {maj}; it survives {n - maj} down."
                           + (" An even size adds a node but no extra safety." if n % 2 == 0 else "")}


@gen("sd.leader_election")
def raft_commit(r):
    n = r.choice([3, 5, 7])
    have = r.randint(1, n)
    ok = have >= n // 2 + 1
    return {"type": "mc", "prompt": f"Raft, {n} nodes. The leader's new entry is stored on {have} node(s) "
                                    f"(leader included). Is it committed?",
            "options": ["Yes", "No"], "answer": "Yes" if ok else "No",
            "explanation": f"Committed needs a majority: {n // 2 + 1} of {n}. {have} is "
                           f"{'enough' if ok else 'not enough'}."}


@gen("sd.transactions")
def saga_compensate(r):
    steps = r.sample(["charge the card", "reserve the stock", "book the courier", "reserve a ferry seat",
                      "issue the toll pass"], 4)
    undo = {"charge the card": "refund the card", "reserve the stock": "release the stock",
            "book the courier": "cancel the courier", "reserve a ferry seat": "release the seat",
            "issue the toll pass": "revoke the toll pass"}
    return {"type": "order", "difficulty": 2,
            "prompt": f"A saga: {steps[0]} → {steps[1]} → {steps[2]} → {steps[3]}. Step 4 fails. Order the "
                      f"compensations, first to last.",
            "items": [undo[steps[2]].capitalize(), undo[steps[1]].capitalize(), undo[steps[0]].capitalize()],
            "explanation": "Compensations run in reverse order. The failed step never completed, so it needs no undo."}


@gen("sd.transactions")
def twopc_or_saga(r):
    case, ans = r.choice([
        ("several tables inside one database cluster", "Two-phase commit (or one local transaction)"),
        ("payment, stock and shipping services owned by different teams", "A saga with compensations"),
        ("a long booking flow that may wait hours for a human", "A saga with compensations")])
    return {"type": "mc", "prompt": f"All-or-nothing across {case}: which fits?",
            "options": ["Two-phase commit (or one local transaction)", "A saga with compensations"], "answer": ans,
            "explanation": "2PC holds locks until the coordinator decides: fine inside one system, painful across "
                           "services or long waits. Sagas use local steps and undo actions."}


@gen("sd.clocks")
def lamport_receive(r):
    mine = r.randint(1, 30)
    got = r.randint(1, 30)
    ans = max(mine, got) + 1
    return {"type": "fill", "difficulty": 2, "label": "Compute",
            "prompt": f"Lamport clock: a node's counter is {mine}. It receives a message stamped {got}. What's its "
                      f"counter after the receive?",
            "answers": [str(ans)], "explanation": f"max({mine}, {got}) + 1 = {ans}."}


@gen("sd.clocks")
def vector_compare(r):
    a = [r.randint(0, 4) for _ in range(3)]
    kind = r.choice(["before", "after", "concurrent"])
    b = list(a)
    if kind == "before":
        b[r.randrange(3)] += r.randint(1, 2)
    elif kind == "after":
        i = r.randrange(3)
        a[i] += r.randint(1, 2)
    else:
        i, j = r.sample(range(3), 2)
        a[i] += 1
        b[j] += 1
    ans = {"before": "X happened before Y", "after": "Y happened before X", "concurrent": "Concurrent (a conflict)"}[kind]
    return {"type": "mc", "prompt": f"Vector clocks over nodes [A, B, C]: X = {a}, Y = {b}. How are they related?",
            "options": ["X happened before Y", "Y happened before X", "Concurrent (a conflict)"], "answer": ans,
            "explanation": "One is before the other only if every entry is ≤ and one is <. Mixed means concurrent."}


# ================================================================ SD Tier 7: Reliability
@gen("sd.nines")
def downtime_minutes(r):
    nines, avail = r.choice([("99%", 0.99), ("99.5%", 0.995), ("99.9%", 0.999), ("99.95%", 0.9995),
                             ("99.99%", 0.9999)])
    days = r.choice([7, 30, 365])
    ans = days * 24 * 60 * (1 - avail)
    return {"type": "estimate", "difficulty": 2, "answer": round(ans, 2), "tolerance": 0.05, "unit": "minutes",
            "prompt": f"How many minutes of downtime does {nines} availability allow over {days} days?",
            "explanation": f"{days} × 24 × 60 = {days * 1440:,} minutes; × {1 - avail:.4g} = {ans:,.1f}.",
            "hint": "Minutes in the period × the allowed failure fraction."}


@gen("sd.nines")
def series_or_parallel(r):
    a = r.choice([0.99, 0.995, 0.999])
    n = r.randint(2, 4)
    parallel = r.random() < 0.5
    ans = (1 - (1 - a) ** n) if parallel else a ** n
    how = "redundant copies, any one enough" if parallel else "parts in a chain, all needed"
    return {"type": "estimate", "difficulty": 3, "answer": round(100 * ans, 4), "tolerance": 0.0002, "unit": "%",
            "prompt": f"{n} independent {how}, each {a:.1%} available. Overall availability, in percent?",
            "explanation": (f"Parallel: 1 − (1 − {a})^{n} = {ans:.6f}." if parallel else
                            f"Series: {a}^{n} = {ans:.6f}.") + " Chains lose nines; redundancy gains them.",
            "hint": "Series: multiply availabilities. Parallel: multiply failure chances."}


@gen("sd.slos")
def error_budget(r):
    slo, frac = r.choice([("99%", 0.01), ("99.5%", 0.005), ("99.9%", 0.001), ("99.95%", 0.0005)])
    reqs = r.choice([1, 2, 5, 10, 40]) * 1_000_000
    ans = reqs * frac
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0.02, "unit": "failed requests",
            "prompt": f"SLO: {slo} of requests succeed. This month brings {reqs:,} requests. What's the error budget?",
            "explanation": f"{1 - frac:.2%} success leaves {frac:.2%} for failures: {reqs:,} × {frac:g} = {ans:,.0f}."}


@gen("sd.slos")
def sli_slo_sla(r):
    text, ans = r.choice([
        ("\"99.9% of booking requests succeed over 28 days\" (our internal target)", "SLO"),
        ("\"successful requests ÷ all requests, measured at the load balancer\"", "SLI"),
        ("\"below 99.5% this month, customers get a 10% refund\"", "SLA")])
    return {"type": "mc", "prompt": f"SLI, SLO or SLA?  {text}", "options": ["SLI", "SLO", "SLA"], "answer": ans,
            "explanation": "SLI = the measurement; SLO = the target for it; SLA = the contract with consequences."}


@gen("sd.failover")
def zones_needed(r):
    need = r.choice([4, 6, 8, 12])
    zones = r.choice([2, 3, 4])
    per = math.ceil(need / (zones - 1))
    return {"type": "estimate", "difficulty": 3, "answer": per * zones, "tolerance": 0, "unit": "servers",
            "prompt": f"Peak needs {need} servers. You spread them evenly over {zones} zones and must survive "
                      f"losing a whole zone. How many servers in total?",
            "explanation": f"{zones - 1} zones must carry {need}: {per} per zone (rounded up). × {zones} zones = "
                           f"{per * zones}.",
            "hint": "What must the remaining zones hold?"}


@gen("sd.failover")
def active_mode(r):
    case, ans = r.choice([("two regions both serving users", "Active-active"),
                          ("a standby database that's promoted when the primary dies", "Active-passive"),
                          ("four app servers behind a load balancer", "Active-active"),
                          ("a spare load balancer that takes over the floating IP", "Active-passive")])
    return {"type": "mc", "prompt": f"Active-active or active-passive?  {case}.",
            "options": ["Active-active", "Active-passive"], "answer": ans,
            "explanation": "Active-active: every copy serves. Active-passive: a standby waits to take over."}


@gen("sd.circuit_breakers")
def breaker_state(r):
    case, ans = r.choice([("calls go through; failures are being counted", "Closed"),
                          ("calls fail immediately without being attempted", "Open"),
                          ("a few trial calls are let through after the cool-down", "Half-open")])
    return {"type": "mc", "prompt": f"Which circuit-breaker state is this?  {case}.",
            "options": ["Closed", "Open", "Half-open"], "answer": ans,
            "explanation": "Closed passes calls, Open fails fast, Half-open probes before closing again."}


@gen("sd.circuit_breakers")
def pattern_for(r):
    case, ans = r.choice([
        ("a hung dependency is using up ALL the request threads", "Bulkheads (separate pools)"),
        ("calls to a dead service still wait 30 s each", "A timeout"),
        ("we keep hammering a service that's clearly failing", "A circuit breaker"),
        ("overloaded, every request times out instead of some succeeding", "Load shedding")])
    return mc(r, f"Which pattern fixes this?  {case}.", ans,
              ["Bulkheads (separate pools)", "A timeout", "A circuit breaker", "Load shedding"],
              "Timeouts stop waiting forever; breakers stop calling a failing service; bulkheads contain the damage; "
              "load shedding drops some work so the rest succeeds.")


@gen("sd.observability")
def which_signal(r):
    q, ans = r.choice([("Where in six services did this one slow request spend its time?", "A trace"),
                       ("What was the error rate over the last 30 days?", "Metrics"),
                       ("What exactly went wrong for request 7f3a?", "Logs")])
    return {"type": "mc", "prompt": f"Which telemetry answers this best?  {q}",
            "options": ["Metrics", "Logs", "A trace"], "answer": ans,
            "explanation": "Metrics show trends, traces show where time went, logs show what happened in detail."}


@gen("sd.observability")
def golden_signal(r):
    m, ans = r.choice([("p99 request duration", "Latency"), ("requests per second", "Traffic"),
                       ("share of 5xx responses", "Errors"), ("queue depth and CPU", "Saturation")])
    return {"type": "mc", "prompt": f"Which golden signal is {m}?",
            "options": ["Latency", "Traffic", "Errors", "Saturation"], "answer": ans,
            "explanation": "Latency, traffic, errors, saturation: the four golden signals."}


@gen("sd.disaster_recovery")
def rpo_from_backups(r):
    every = r.choice([1, 4, 6, 12, 24])
    return {"type": "estimate", "difficulty": 1, "answer": every, "tolerance": 0, "unit": "hours",
            "prompt": f"Backups run every {every} hour(s), and nothing else copies the data. What's the worst-case "
                      f"RPO?",
            "explanation": f"Lose the system just before the next backup and {every} hour(s) of writes are gone. "
                           "That's RPO; continuous replication shrinks it."}


@gen("sd.disaster_recovery")
def dr_strategy(r):
    rpo, rto, ans = r.choice([("a day", "a few days", "Backup and restore"),
                              ("minutes", "an hour or two", "Pilot light"),
                              ("a minute", "fifteen minutes", "Warm standby"),
                              ("zero", "zero", "Multi-site active-active")])
    return mc(r, f"RPO of {rpo}, RTO of {rto}, at the lowest cost that meets them. Which DR strategy?", ans,
              ["Backup and restore", "Pilot light", "Warm standby", "Multi-site active-active"],
              "Each step up keeps more running elsewhere: lower RPO/RTO, higher cost.")
