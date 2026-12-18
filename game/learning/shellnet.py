"""The Signal Towers: networking for the simulated shell.

A mixin for FileSystem. The network is a small model, not real sockets:

  net:
    hosts:                       # machines out on the network
      tower.signal:
        ip: 10.0.1.20
        up: true                 # false: nothing answers (ping loss, curl/ssh time out)
        icmp: true               # false: ping is dropped, but TCP still works
        hops: [10.0.0.1, 10.0.1.1]
        ms: 12
        ports:                   # open TCP ports; any other port is closed (connection refused)
          80: {paths: {"/": [200, "<h1>lit</h1>"], "/old": [301, "", {Location: /}]}}
          22: {ssh: {users: {wren: {password: true, keys: []}}}}
        filtered: [443]          # a firewall drops these: connections time out instead
        files: {/home/wren/notes.txt: "..."}   # for ssh cat / scp downloads
        commands: {uptime: " 10:00 up 3 days"} # what ssh HOST CMD prints
        dns: false               # not in DNS (only /etc/hosts can name it)
    dns: {alias.signal: {CNAME: tower.signal}, signal: {MX: "10 mail.signal"}}
    routes: [...]                # replaces the default route table
    no_default_route: true
    iface_down: [eth0]
    listen: [{port: 8080, proc: lanternd, pid: 4242, addr: 127.0.0.1}, {port: 80, service: nginx}]
    ufw: {enabled: false, rules: [[allow, "22/tcp", any]]}

check (under `sys:`): route_default, resolves {name: ip}, remote_file {host, path, contains},
key_login [user@host], ufw {enabled, allows, denies, not_allows}, iface_up [eth0].
"""
from __future__ import annotations

import ipaddress
import posixpath
import re

from .shellcore import Node, Res, ShellError

SERVICES = {22: "ssh", 25: "smtp", 53: "domain", 80: "http", 443: "https", 3306: "mysql", 5432: "postgresql",
            6379: "redis", 8080: "http-alt", 9090: "websm"}
SERVICE_PORTS = {"ssh": "22/tcp", "http": "80/tcp", "https": "443/tcp", "smtp": "25/tcp", "dns": "53",
                 "domain": "53", "postgresql": "5432/tcp", "mysql": "3306/tcp"}
REASONS = {200: "OK", 201: "Created", 204: "No Content", 301: "Moved Permanently", 302: "Found", 304: "Not Modified",
           400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed",
           429: "Too Many Requests", 500: "Internal Server Error", 502: "Bad Gateway", 503: "Service Unavailable",
           504: "Gateway Timeout"}

NET_MAN = {
    "ip": "ip [-br] addr|link|route [show]   ip route add default via GW   ip link set dev IF up|down\n"
          "  Show and change addresses, interfaces and routes. Changes need sudo.",
    "ss": "ss [-t] [-u] [-l] [-n] [-p] [-a]\n  Show sockets. ss -tlnp: listening TCP ports, numeric, with the process.",
    "netstat": "netstat -tlnp\n  The older tool for ss.",
    "ping": "ping [-c N] HOST\n  Send ICMP echo requests: is the host up, and how far away?",
    "traceroute": "traceroute HOST\n  Show each router (hop) on the way to HOST.",
    "curl": "curl [-I] [-i] [-s] [-v] [-L] [-f] [-o FILE] [-X METHOD] [-d DATA] [-H HEADER] [-w '%{http_code}'] URL\n"
            "  Make an HTTP request. -I headers only, -L follow redirects, -v show the conversation.",
    "dig": "dig NAME [A|MX|CNAME|TXT|NS] [+short]\n  Ask DNS directly (it does NOT read /etc/hosts).",
    "host": "host NAME\n  A short DNS lookup.",
    "nslookup": "nslookup NAME\n  An older DNS lookup tool.",
    "getent": "getent hosts NAME\n  Resolve NAME the way programs do: /etc/hosts first, then DNS.",
    "ssh": "ssh [-i KEY] [-p PORT] USER@HOST [COMMAND]\n  Log in to a remote machine, or run one command there.",
    "ssh-keygen": "ssh-keygen [-t ed25519] [-f FILE] [-N PASSPHRASE] [-C COMMENT]\n  Make a key pair: a private key and a .pub.",
    "ssh-copy-id": "ssh-copy-id [-i KEY.pub] USER@HOST\n  Add your public key to the remote user's authorized_keys.",
    "scp": "scp [-r] [-P PORT] SOURCE DEST   (one side is USER@HOST:PATH)\n  Copy files over ssh.",
    "rsync": "rsync -av [--delete] SOURCE DEST\n  Copy only what changed. SOURCE/ copies the folder's contents; SOURCE copies the folder.",
    "ufw": "ufw status [numbered] | enable | disable | allow RULE | deny RULE | delete RULE|N | default deny incoming\n"
           "  RULE: 22, 80/tcp, ssh, or 'from IP to any port N'. Needs sudo.",
}


def _port_key(rule: str) -> str:
    rule = str(rule).strip().lower()
    return SERVICE_PORTS.get(rule, rule)


def _covers(rule_port: str, want: str) -> bool:
    """Does a ufw rule's port ("22", "22/tcp", "ssh") cover the wanted one ("22/tcp")?"""
    a, b = _port_key(rule_port), _port_key(want)
    if a == b:
        return True
    pa, _, proto_a = a.partition("/")
    pb, _, proto_b = b.partition("/")
    return pa == pb and (not proto_a or not proto_b)


class NetMixin:
    def init_net(self):
        self.net = {
            "ifaces": [{"name": "lo", "addr": "127.0.0.1/8", "mac": "00:00:00:00:00:00", "up": True},
                       {"name": "eth0", "addr": "10.0.0.5/24", "mac": "52:54:00:12:34:56", "up": True}],
            "routes": [{"dst": "default", "via": "10.0.0.1", "dev": "eth0"},
                       {"dst": "10.0.0.0/24", "via": None, "dev": "eth0"}],
            "hosts": {}, "dns": {}, "listen": [{"port": 22, "proc": "sshd", "pid": 812, "addr": "0.0.0.0"}],
            "ufw": {"enabled": False, "rules": []}, "known": set(), "logins": [],
        }
        self._write_raw("/etc/hosts", f"127.0.0.1\tlocalhost\n127.0.1.1\t{self.host}\n", owner="root")
        self._write_raw("/etc/resolv.conf", "nameserver 10.0.0.1\n", owner="root")

    # ------------------------------------------------------------ resolution and reachability
    def _hosts_file(self) -> list[tuple[str, list[str]]]:
        n = self.get("/etc/hosts")
        out = []
        for line in (n.content if n else "").splitlines():
            line = line.split("#")[0].split()
            if len(line) >= 2:
                out.append((line[0], line[1:]))
        return out

    def dns_records(self, name: str) -> dict:
        name = name.rstrip(".")
        rec = dict(self.net["dns"].get(name, {}))
        h = self.net["hosts"].get(name)
        if h and h.get("dns", True) and "A" not in rec and "CNAME" not in rec:
            rec["A"] = h["ip"]
        return rec

    def dns_lookup(self, name: str, rtype: str = "A") -> tuple[list[tuple[str, str, str]], bool]:
        """[(name, type, value)] following CNAMEs, and whether the name exists at all."""
        out, seen = [], set()
        while name not in seen:
            seen.add(name)
            rec = self.dns_records(name)
            if not rec:
                return out, bool(out)
            if "CNAME" in rec and rtype != "CNAME":
                out.append((name, "CNAME", rec["CNAME"].rstrip(".") + "."))
                name = rec["CNAME"].rstrip(".")
                continue
            vals = rec.get(rtype)
            for v in ([vals] if isinstance(vals, str) else vals or []):
                out.append((name, rtype, str(v)))
            return out, True
        return out, True

    def resolve(self, name: str, use_hosts: bool = True) -> str | None:
        try:
            ipaddress.ip_address(name)
            return name
        except ValueError:
            pass
        if name in ("localhost",):
            return "127.0.0.1"
        if use_hosts:
            for ip, names in self._hosts_file():
                if name in names:
                    return ip
        recs, _ = self.dns_lookup(name, "A")
        a = [v for _, t, v in recs if t == "A"]
        return a[0] if a else None

    def _local_ips(self) -> set[str]:
        return {i["addr"].split("/")[0] for i in self.net["ifaces"]} | {"127.0.0.1", "127.0.1.1", "0.0.0.0"}

    def host_at(self, ip: str) -> tuple[str, dict] | None:
        for name, h in self.net["hosts"].items():
            if h.get("ip") == ip:
                return name, h
        return None

    def route_problem(self, ip: str) -> str | None:
        """Why we can't send to ip (None if we can)."""
        if ip.startswith("127.") or ip in self._local_ips():
            return None
        addr = ipaddress.ip_address(ip)
        for r in self.net["routes"]:
            dev = next((i for i in self.net["ifaces"] if i["name"] == r["dev"]), None)
            if r["dst"] != "default" and addr in ipaddress.ip_network(r["dst"], strict=False):
                return None if dev and dev["up"] else "Network is unreachable"
        for r in self.net["routes"]:
            if r["dst"] == "default":
                dev = next((i for i in self.net["ifaces"] if i["name"] == r["dev"]), None)
                return None if dev and dev["up"] else "Network is unreachable"
        return "Network is unreachable"

    def _connect(self, name: str, port: int, tool: str) -> tuple[str, dict | None, str | None]:
        """(ip, port spec, error kind) where kind is resolve|unreachable|timeout|refused."""
        ip = self.resolve(name)
        if ip is None:
            return "", None, "resolve"
        if self.route_problem(ip):
            return ip, None, "unreachable"
        if ip in self._local_ips() or ip.startswith("127."):
            lis = next((l for l in self._listeners() if int(l["port"]) == port), None)
            return (ip, lis, None) if lis else (ip, None, "local")
        found = self.host_at(ip)
        if found is None:
            return ip, None, "timeout"
        _, h = found
        if not h.get("up", True) or port in (h.get("filtered") or []):
            return ip, None, "timeout"
        ports = {int(k): v for k, v in (h.get("ports") or {}).items()}
        if port not in ports:
            return ip, None, "refused"
        return ip, ports[port] or {}, None

    # ------------------------------------------------------------ ip
    def cmd_ip(self, args):
        brief = "-br" in args or "-brief" in args
        args = [a for a in args if a not in ("-br", "-brief", "-4", "-c", "-color")]
        if not args:
            raise ShellError("Usage: ip [ OPTIONS ] OBJECT { COMMAND | help }")
        obj, rest = args[0], args[1:]
        if obj in ("a", "addr", "address"):
            if rest and rest[0] in ("add", "del"):
                self._need_root_net("ip")
                ip, dev = rest[1], rest[rest.index("dev") + 1] if "dev" in rest else "eth0"
                iface = self._iface(dev)
                if rest[0] == "add":
                    iface["addr"] = ip
                return None
            dev = rest[rest.index("dev") + 1] if "dev" in rest else (rest[1] if rest[:1] == ["show"] and len(rest) > 1 else None)
            ifaces = [self._iface(dev)] if dev else self.net["ifaces"]
            if brief:
                return "\n".join(f"{i['name']:<16} {'UP' if i['up'] else 'DOWN':<14} {i['addr']}" for i in ifaces)
            out = []
            for n, i in enumerate(ifaces, 1):
                lo = i["name"] == "lo"
                flags = ("LOOPBACK," if lo else "BROADCAST,MULTICAST,") + ("UP,LOWER_UP" if i["up"] else "")
                out.append(f"{n}: {i['name']}: <{flags.rstrip(',')}> mtu {65536 if lo else 1500} qdisc "
                           f"{'noqueue' if lo else 'fq_codel'} state {'UNKNOWN' if lo else ('UP' if i['up'] else 'DOWN')}")
                out.append(f"    link/{'loopback' if lo else 'ether'} {i['mac']} brd "
                           f"{'00:00:00:00:00:00' if lo else 'ff:ff:ff:ff:ff:ff'}")
                net = ipaddress.ip_interface(i["addr"])
                brd = "" if lo else f" brd {net.network.broadcast_address}"
                out.append(f"    inet {i['addr']}{brd} scope {'host' if lo else 'global'} {i['name']}")
            return "\n".join(out)
        if obj in ("l", "link"):
            if rest[:1] == ["set"]:
                self._need_root_net("ip")
                dev = rest[rest.index("dev") + 1] if "dev" in rest else rest[1]
                self._iface(dev)["up"] = "up" in rest
                return None
            out = []
            for n, i in enumerate(self.net["ifaces"], 1):
                state = "UP" if i["up"] else "DOWN"
                out.append(f"{i['name']:<16} {state:<14} {i['mac']}" if brief else
                           f"{n}: {i['name']}: <{'UP,LOWER_UP' if i['up'] else 'BROADCAST,MULTICAST'}> mtu 1500 state {state}\n"
                           f"    link/ether {i['mac']}")
            return "\n".join(out)
        if obj in ("r", "route", "ro"):
            if rest and rest[0] in ("add", "del", "delete", "replace"):
                self._need_root_net("ip")
                dst = rest[1] if len(rest) > 1 else ""
                if rest[0] in ("del", "delete"):
                    before = len(self.net["routes"])
                    self.net["routes"] = [r for r in self.net["routes"] if r["dst"] != dst]
                    if len(self.net["routes"]) == before:
                        raise ShellError("RTNETLINK answers: No such process", 2)
                    return None
                via = rest[rest.index("via") + 1] if "via" in rest else None
                dev = rest[rest.index("dev") + 1] if "dev" in rest else None
                if via and dev is None:
                    gw = ipaddress.ip_address(via)
                    dev = next((i["name"] for i in self.net["ifaces"] if i["name"] != "lo"
                                and gw in ipaddress.ip_interface(i["addr"]).network), None)
                    if dev is None:
                        raise ShellError("Error: Nexthop has invalid gateway.", 2)
                if rest[0] == "add" and any(r["dst"] == dst for r in self.net["routes"]):
                    raise ShellError("RTNETLINK answers: File exists", 2)
                self.net["routes"] = [r for r in self.net["routes"] if r["dst"] != dst]
                self.net["routes"].insert(0 if dst == "default" else len(self.net["routes"]),
                                          {"dst": dst, "via": via, "dev": dev or "eth0"})
                return None
            out = []
            for r in self.net["routes"]:
                if r["via"]:
                    out.append(f"{r['dst']} via {r['via']} dev {r['dev']}" + (" proto dhcp" if r["dst"] == "default" else ""))
                else:
                    src = self._iface(r["dev"])["addr"].split("/")[0]
                    out.append(f"{r['dst']} dev {r['dev']} proto kernel scope link src {src}")
            return "\n".join(out)
        raise ShellError(f'Object "{obj}" is unknown, try "ip help".', 255)

    def _iface(self, name):
        for i in self.net["ifaces"]:
            if i["name"] == name:
                return i
        raise ShellError(f'Device "{name}" does not exist.', 1)

    def _need_root_net(self, tool):
        if self.user != "root":
            raise ShellError("RTNETLINK answers: Operation not permitted" if tool == "ip"
                             else f"ERROR: You need to be root to run this script", 2 if tool == "ip" else 1)

    # ------------------------------------------------------------ ss / netstat
    def _listeners(self) -> list[dict]:
        out = []
        for l in self.net["listen"]:
            l = dict(l)
            if l.get("service"):
                svc = self.services.get(l["service"])
                if svc is None or svc.active != "active":
                    continue
                l.setdefault("proc", l["service"])
                l["pid"] = svc.pid
            elif l.get("pid") and l["pid"] not in self.procs and l["pid"] != 812:
                continue
            out.append(l)
        return out

    def cmd_ss(self, args):
        flat = "".join(a.lstrip("-") for a in args if a.startswith("-") and not a.startswith("--"))
        numeric, procs, listening = "n" in flat, "p" in flat, "l" in flat or "a" in flat
        udp_only = "u" in flat and "t" not in flat
        lines = [f"{'State':<8}{'Recv-Q':<8}{'Send-Q':<8}{'Local Address:Port':>22}  {'Peer Address:Port':<20}"
                 + ("Process" if procs else "")]
        if listening and not udp_only:
            for l in sorted(self._listeners(), key=lambda l: l["port"]):
                port = str(l["port"]) if numeric else SERVICES.get(l["port"], str(l["port"]))
                local = f"{l.get('addr', '0.0.0.0')}:{port}"
                who = ""
                if procs:
                    p = self.procs.get(l.get("pid"))
                    owner = p.user if p else "root"
                    if self.user == "root" or owner == self.user:
                        who = f'users:(("{l.get("proc", "?")}",pid={l.get("pid")},fd={l.get("fd", 3)}))'
                lines.append(f"{'LISTEN':<8}{0:<8}{128:<8}{local:>22}  {'0.0.0.0:*':<20}{who}")
        return "\n".join(lines)

    def cmd_netstat(self, args):
        r = self.cmd_ss(args)
        return r.replace("State   Recv-Q  Send-Q", "Proto Recv-Q Send-Q", 1) if isinstance(r, str) else r

    # ------------------------------------------------------------ ping / traceroute
    def cmd_ping(self, args):
        count = 4
        rest = []
        i = 0
        while i < len(args):
            if args[i] == "-c" and i + 1 < len(args):
                count = max(1, min(int(args[i + 1]), 10))
                i += 2
                continue
            if re.fullmatch(r"-c\d+", args[i]):
                count = max(1, min(int(args[i][2:]), 10))
            if not args[i].startswith("-"):
                rest.append(args[i])
            i += 1
        if not rest:
            raise ShellError("ping: usage error: Destination address required", 2)
        name = rest[0]
        ip = self.resolve(name)
        if ip is None:
            raise ShellError(f"ping: {name}: Name or service not known", 2)
        why = self.route_problem(ip)
        if why:
            raise ShellError(f"ping: connect: {why}", 2)
        found = self.host_at(ip)
        local = ip in self._local_ips() or ip.startswith("127.")
        h = found[1] if found else {}
        answers = local or (found is not None and h.get("up", True) and h.get("icmp", True))
        ms = 0.04 if local else float(h.get("ms", 20))
        head = f"PING {name} ({ip}) 56(84) bytes of data."
        if not answers:
            return Res(f"{head}\n\n--- {name} ping statistics ---\n{count} packets transmitted, 0 received, "
                       f"100% packet loss, time {count * 1000 - 1}ms\n", 1)
        rows = [f"64 bytes from {ip}: icmp_seq={k} ttl={64 if local else 63 - len(h.get('hops', []))} "
                f"time={ms * (1 + 0.04 * ((k * 7) % 5)):.3g} ms" for k in range(1, count + 1)]
        return (f"{head}\n" + "\n".join(rows) + f"\n\n--- {name} ping statistics ---\n{count} packets transmitted, "
                f"{count} received, 0% packet loss, time {count * 1000 - 1}ms\n"
                f"rtt min/avg/max/mdev = {ms:.3f}/{ms * 1.08:.3f}/{ms * 1.16:.3f}/{ms * 0.05:.3f} ms")

    def cmd_traceroute(self, args):
        rest = [a for a in args if not a.startswith("-")]
        if not rest:
            raise ShellError("Usage: traceroute HOST", 2)
        name = rest[0]
        ip = self.resolve(name)
        if ip is None:
            raise ShellError(f"{name}: Name or service not known\nCannot handle \"host\" cmdline arg `{name}' on position 1", 2)
        why = self.route_problem(ip)
        if why:
            raise ShellError(f"connect: {why}", 1)
        found = self.host_at(ip)
        h = found[1] if found else {}
        out = [f"traceroute to {name} ({ip}), 30 hops max, 60 byte packets"]
        hops = list(h.get("hops") or ["10.0.0.1"])
        ms = float(h.get("ms", 20))
        for k, hop in enumerate(hops, 1):
            t = ms * k / (len(hops) + 1)
            out.append(f" {k}  {hop} ({hop})  {t:.3f} ms  {t * 1.05:.3f} ms  {t * 0.97:.3f} ms")
        if found and h.get("up", True):
            k = len(hops) + 1
            out.append(f" {k}  {name} ({ip})  {ms:.3f} ms  {ms * 1.04:.3f} ms  {ms * 0.98:.3f} ms")
        else:
            for k in range(len(hops) + 1, len(hops) + 4):
                out.append(f" {k}  * * *")
        return "\n".join(out)

    # ------------------------------------------------------------ DNS
    def cmd_dig(self, args):
        short = "+short" in args
        rest = [a for a in args if not a.startswith("+") and not a.startswith("@") and not a.startswith("-")]
        if not rest:
            raise ShellError("dig: give a name to look up", 1)
        types = {"A", "AAAA", "MX", "CNAME", "TXT", "NS", "SOA", "PTR", "ANY"}
        if len(rest) > 1 and rest[0].upper() in types and rest[1].upper() not in types:
            rest = [rest[1], rest[0]]
        name = rest[0].rstrip(".")
        rtype = rest[1].upper() if len(rest) > 1 else "A"
        recs, exists = self.dns_lookup(name, rtype)
        ttl = int(self.net["dns"].get(name, {}).get("ttl", 300))
        if short:
            return "\n".join(v for _, _, v in recs)
        status = "NOERROR" if exists else "NXDOMAIN"
        out = [f"; <<>> DiG 9.18.24 <<>> {name}" + (f" {rtype}" if rtype != "A" else ""), ";; global options: +cmd",
               ";; Got answer:", f";; ->>HEADER<<- opcode: QUERY, status: {status}, id: 4242",
               f";; flags: qr rd ra; QUERY: 1, ANSWER: {len(recs)}, AUTHORITY: 0, ADDITIONAL: 1", "",
               ";; QUESTION SECTION:", f";{name}.\t\t\tIN\t{rtype}", ""]
        if recs:
            out.append(";; ANSWER SECTION:")
            out += [f"{n}.\t\t{ttl}\tIN\t{t}\t{v}" for n, t, v in recs]
            out.append("")
        out += [";; Query time: 4 msec", ";; SERVER: 10.0.0.1#53(10.0.0.1) (UDP)"]
        return "\n".join(out)

    def cmd_host(self, args):
        rest = [a for a in args if not a.startswith("-")]
        if not rest:
            raise ShellError("Usage: host NAME", 1)
        name = rest[0].rstrip(".")
        recs, exists = self.dns_lookup(name, "A")
        if not exists:
            return Res(f"Host {name} not found: 3(NXDOMAIN)\n", 1)
        out = []
        for n, t, v in recs:
            out.append(f"{n} is an alias for {v}" if t == "CNAME" else f"{n} has address {v}")
        mx, _ = self.dns_lookup(name, "MX")
        out += [f"{n} mail is handled by {v}" for n, t, v in mx if t == "MX"]
        return "\n".join(out)

    def cmd_nslookup(self, args):
        rest = [a for a in args if not a.startswith("-")]
        if not rest:
            raise ShellError("Usage: nslookup NAME", 1)
        name = rest[0]
        recs, exists = self.dns_lookup(name, "A")
        head = "Server:\t\t10.0.0.1\nAddress:\t10.0.0.1#53\n\n"
        if not exists:
            return Res(head + f"** server can't find {name}: NXDOMAIN\n", 1)
        body = ["Non-authoritative answer:"]
        for n, t, v in recs:
            body.append(f"{n}\tcanonical name = {v}" if t == "CNAME" else f"Name:\t{n}\nAddress: {v}")
        return head + "\n".join(body)

    def cmd_getent(self, args):
        if len(args) < 2 or args[0] not in ("hosts", "ahosts"):
            raise ShellError("getent: here, try: getent hosts NAME", 1)
        name = args[1]
        ip = self.resolve(name)
        if ip is None:
            return Res("", 2)
        return f"{ip:<15} {name}"

    # ------------------------------------------------------------ HTTP
    def cmd_curl(self, args):
        opts = {"I": False, "i": False, "s": False, "v": False, "L": False, "f": False, "k": False}
        out_file = method = data = wfmt = None
        headers = []
        url = None
        i = 0
        while i < len(args):
            a = args[i]
            nxt = args[i + 1] if i + 1 < len(args) else None
            if a in ("-o", "--output"):
                out_file, i = nxt, i + 2
                continue
            if a in ("-X", "--request"):
                method, i = (nxt or "GET").upper(), i + 2
                continue
            if a in ("-d", "--data", "--data-raw", "--json"):
                data, i = nxt or "", i + 2
                continue
            if a in ("-H", "--header"):
                headers.append(nxt or "")
                i += 2
                continue
            if a in ("-w", "--write-out"):
                wfmt, i = nxt or "", i + 2
                continue
            if a in ("--connect-timeout", "-m", "--max-time", "-u", "--user", "-A"):
                i += 2
                continue
            if a.startswith("--"):
                long = {"head": "I", "include": "i", "silent": "s", "verbose": "v", "location": "L", "fail": "f",
                        "insecure": "k"}.get(a[2:])
                if long:
                    opts[long] = True
            elif a.startswith("-") and len(a) > 1:
                for k, ch in enumerate(a[1:]):
                    if ch in "oXdHw":  # an option that takes a value ends the cluster: -so FILE, -sX POST
                        rest_val = a[k + 2:] or nxt or ""
                        if ch == "o":
                            out_file = rest_val
                        elif ch == "X":
                            method = rest_val.upper()
                        elif ch == "d":
                            data = rest_val
                        elif ch == "H":
                            headers.append(rest_val)
                        else:
                            wfmt = rest_val
                        if not a[k + 2:]:
                            i += 1
                        break
                    if ch in opts:
                        opts[ch] = True
            else:
                url = a
            i += 1
        if url is None:
            raise ShellError("curl: try 'curl --help' for more information", 2)
        m = re.match(r"(?:(https?)://)?([\w.-]+)(?::(\d+))?(/[^\s]*)?", url)
        scheme = m.group(1) or "http"
        name, path = m.group(2), m.group(4) or "/"
        port = int(m.group(3) or (443 if scheme == "https" else 80))
        method = method or ("POST" if data is not None else ("HEAD" if opts["I"] else "GET"))
        ip, spec, err = self._connect(name, port, "curl")
        if err == "local":
            return super().cmd_curl(args)  # a container or a pod on this machine
        fail = {"resolve": (6, f"Could not resolve host: {name}"),
                "unreachable": (7, f"Failed to connect to {name} port {port} after 0 ms: Network is unreachable"),
                "timeout": (28, f"Failed to connect to {name} port {port} after 10002 ms: Timeout was reached"),
                "refused": (7, f"Failed to connect to {name} port {port} after 2 ms: Couldn't connect to server")}
        verbose = []
        if opts["v"]:
            verbose.append(f"*   Trying {ip or name}:{port}...")
        if err:
            code, msg = fail[err]
            return Res("\n".join(verbose + [f"curl: ({code}) {msg}"]) + "\n", code)
        if scheme == "https" and spec.get("bad_cert") and not opts["k"]:
            return Res(f"curl: (60) SSL certificate problem: {spec['bad_cert']}\nMore details here: "
                       "https://curl.se/docs/sslcerts.html\n", 60)
        hops = 0
        while True:
            status, body, hdrs = self._respond(spec, method, path, data, headers)
            if opts["v"]:
                verbose += [f"* Connected to {name} ({ip}) port {port}", f"> {method} {path} HTTP/1.1", f"> Host: {name}",
                            "> User-Agent: curl/8.5.0"] + [f"> {h}" for h in headers] + [">",
                            f"< HTTP/1.1 {status} {REASONS.get(status, '')}"] + [f"< {k}: {v}" for k, v in hdrs.items()] + ["<"]
            if opts["L"] and status in (301, 302, 307, 308) and "Location" in hdrs and hops < 5:
                loc = hdrs["Location"]
                path = loc if loc.startswith("/") else re.sub(r"^https?://[^/]+", "", loc) or "/"
                hops += 1
                continue
            break
        head_text = f"HTTP/1.1 {status} {REASONS.get(status, '')}\n" + "".join(f"{k}: {v}\n" for k, v in hdrs.items()) + "\n"
        if opts["f"] and status >= 400:
            return Res(("\n".join(verbose) + "\n" if verbose else "")
                       + ("" if opts["s"] else f"curl: (22) The requested URL returned error: {status}\n"), 22)
        if opts["I"]:
            text = head_text
        elif opts["i"]:
            text = head_text + body
        else:
            text = body
        if out_file and not opts["I"]:
            if out_file != "/dev/null":
                parent, fname = self._parent(out_file)
                if parent is None or not parent.is_dir:
                    return Res(f"curl: (23) Failure writing output to destination\n", 23)
                if fname in parent.children:
                    parent.children[fname].content = body
                else:
                    parent.children[fname] = Node(fname, False, 0o644, self.user, self.user, body)
            text = ""
        if wfmt:
            text += wfmt.replace("%{http_code}", str(status)).replace("%{response_code}", str(status)).replace("\\n", "\n")
        pre = "\n".join(verbose) + "\n" if verbose else ""
        return Res(pre + text + ("" if not text or text.endswith("\n") or wfmt else "\n"), 0)

    @staticmethod
    def _respond(spec: dict, method: str, path: str, data, headers) -> tuple[int, str, dict]:
        paths = spec.get("paths") or {"/": [200, "ok"]}
        key = f"{method} {path}"
        hit = paths.get(key, paths.get(path.split("?")[0] if f"{method} {path.split('?')[0]}" not in paths
                                        else f"{method} {path.split('?')[0]}"))
        if hit is None and method == "HEAD":
            hit = paths.get(path)
        if hit is None:
            return 404, "Not Found\n", {"Content-Type": "text/plain"}
        if isinstance(hit, dict):
            status, body, hdrs = int(hit.get("status", 200)), str(hit.get("body", "")), dict(hit.get("headers") or {})
            need = hit.get("needs_header")
            if need and not any(h.lower().startswith(need.lower()) for h in headers):
                return 401, "Unauthorized\n", {"WWW-Authenticate": "Bearer"}
        else:
            status, body = int(hit[0]), str(hit[1])
            hdrs = dict(hit[2]) if len(hit) > 2 else {}
        hdrs = {"Content-Type": "text/html; charset=utf-8", "Server": spec.get("server", "nginx/1.24.0"), **hdrs}
        if method == "HEAD":
            body = ""
        return status, body if body.endswith("\n") or not body else body + "\n", hdrs

    # ------------------------------------------------------------ ssh and friends
    def _pubkeys(self) -> list[str]:
        d = self.get(f"{self.home}/.ssh")
        if d is None or not d.is_dir:
            return []
        return [n.content.strip() for name, n in d.children.items() if name.endswith(".pub") and n.content.strip()]

    def _ssh_target(self, target: str, tool: str):
        """user@host -> (user, host name, host spec). Raises the error ssh would print."""
        user, _, name = target.rpartition("@")
        user = user or self.user
        ip, spec, err = self._connect(name, 22, tool)
        if err == "resolve":
            raise ShellError(f"ssh: Could not resolve hostname {name}: Name or service not known", 255)
        if err == "unreachable":
            raise ShellError(f"ssh: connect to host {name} port 22: Network is unreachable", 255)
        if err in ("timeout", "local"):
            raise ShellError(f"ssh: connect to host {name} port 22: Connection timed out", 255)
        if err == "refused":
            raise ShellError(f"ssh: connect to host {name} port 22: Connection refused", 255)
        found = self.host_at(ip)
        h = found[1] if found else {}
        users = (spec.get("ssh") or {}).get("users") or {}
        if name not in self.net["known"]:
            self.net["known"].add(name)
            self.err.write(f"Warning: Permanently added '{name}' (ED25519) to the list of known hosts.\n")
            kh = self.get(f"{self.home}/.ssh/known_hosts")
            self._write_raw(f"{self.home}/.ssh/known_hosts", (kh.content if kh else "") + f"{name} ssh-ed25519 AAAAC3...\n")
        return user, name, h, users

    def _auth(self, user, name, users) -> None:
        u = users.get(user)
        mine = self._pubkeys()
        if u is not None and any(k in (u.get("keys") or []) for k in mine):
            self.net["logins"].append(f"{user}@{name}")
            return
        methods = "publickey" + (",password" if u and u.get("password") else "")
        if u and u.get("password"):
            raise ShellError(f"{user}@{name}: Permission denied ({methods}).\n(This terminal can't type a password. "
                             f"Log in with a key: ssh-keygen, then ssh-copy-id {user}@{name}.)", 255)
        raise ShellError(f"{user}@{name}: Permission denied ({methods}).", 255)

    def cmd_ssh(self, args):
        rest, i = [], 0
        while i < len(args):
            if args[i] in ("-i", "-p", "-o", "-l"):
                i += 2
                continue
            if args[i].startswith("-"):
                i += 1
                continue
            rest = args[i:]
            break
        if not rest:
            raise ShellError("usage: ssh [-i identity_file] [-p port] destination [command]", 255)
        user, name, h, users = self._ssh_target(rest[0], "ssh")
        self._auth(user, name, users)
        cmd = " ".join(rest[1:])
        if not cmd:
            return f"Welcome to {name}! Last login: today from 10.0.0.5\n(an interactive login: this terminal brings you straight back)\nlogout\nConnection to {name} closed."
        cmds = h.get("commands") or {}
        if cmd in cmds:
            return str(cmds[cmd])
        m = re.fullmatch(r"cat (\S+)", cmd)
        if m:
            path = m.group(1) if m.group(1).startswith("/") else f"/home/{user}/{m.group(1)}"
            files = h.get("files") or {}
            if path in files:
                return str(files[path])
            return Res(f"cat: {m.group(1)}: No such file or directory\n", 1)
        if cmd in ("hostname",):
            return name.split(".")[0]
        if cmd in ("whoami",):
            return user
        return f"(ran `{cmd}` on {name})"

    def cmd_ssh_keygen(self, args):
        path = f"{self.home}/.ssh/id_ed25519"
        ktype = "ed25519"
        i = 0
        while i < len(args):
            if args[i] == "-f" and i + 1 < len(args):
                path = self.abspath(args[i + 1])
                i += 2
                continue
            if args[i] == "-t" and i + 1 < len(args):
                ktype = args[i + 1]
                path = path if "-f" in args else f"{self.home}/.ssh/id_{ktype}"
                i += 2
                continue
            i += 2 if args[i] in ("-N", "-C", "-b") else 1
        if ktype not in ("ed25519", "rsa", "ecdsa"):
            raise ShellError(f"unknown key type {ktype}", 1)
        if self.get(path) is not None:
            raise ShellError(f"{path} already exists.\nOverwrite (y/n)? n", 1)
        self._mkdir_raw(posixpath.dirname(path)).mode = 0o700
        seed = sum(map(ord, self.user + path)) % 9973
        pub = f"ssh-{ktype} AAAAC3NzaC1lZDI1NTE5AAAAI{seed:05d}{self.user}key {self.user}@{self.host}"
        self._write_raw(path, "-----BEGIN OPENSSH PRIVATE KEY-----\n(secret)\n-----END OPENSSH PRIVATE KEY-----\n").mode = 0o600
        self._write_raw(path + ".pub", pub + "\n").mode = 0o644
        return (f"Generating public/private {ktype} key pair.\nYour identification has been saved in {path}\n"
                f"Your public key has been saved in {path}.pub\nThe key fingerprint is:\n"
                f"SHA256:{seed:05d}x9Lq2mZ {self.user}@{self.host}")

    def cmd_ssh_copy_id(self, args):
        rest = [a for a in args if not a.startswith("-")]
        key_path = args[args.index("-i") + 1] if "-i" in args else None
        rest = [a for a in rest if a != key_path]
        if not rest:
            raise ShellError("Usage: ssh-copy-id [-i KEY.pub] USER@HOST", 1)
        if key_path:
            n = self.get(key_path if key_path.endswith(".pub") else key_path + ".pub")
            keys = [n.content.strip()] if n else []
        else:
            keys = self._pubkeys()
        if not keys:
            raise ShellError("/usr/bin/ssh-copy-id: ERROR: No identities found (make one with ssh-keygen)", 1)
        user, name, h, users = self._ssh_target(rest[0], "ssh-copy-id")
        u = users.get(user)
        if u is None or not u.get("password"):
            if u is not None and any(k in (u.get("keys") or []) for k in keys):
                return "/usr/bin/ssh-copy-id: WARNING: All keys were skipped because they already exist on the remote system."
            raise ShellError(f"{user}@{name}: Permission denied (publickey).\n(ssh-copy-id logs in with a password once; "
                             f"this server doesn't allow passwords, so an admin must add your key.)", 1)
        u.setdefault("keys", [])
        added = [k for k in keys if k not in u["keys"]]
        u["keys"] += added
        return (f"{user}@{name}'s password: ********\n\nNumber of key(s) added: {len(added)}\n\n"
                f"Now try logging into the machine, with:   \"ssh '{user}@{name}'\"")

    def _split_remote(self, s: str):
        m = re.fullmatch(r"(?:([\w.-]+)@)?([\w.-]+):(.*)", s)
        return (m.group(1) or self.user, m.group(2), m.group(3)) if m and "/" not in s.split(":")[0] else None

    def _ssh_path(self, user, path):
        if not path:
            return f"/home/{user}"
        return path if path.startswith("/") else f"/home/{user}/{path}"

    def _gather(self, path: str) -> dict[str, str]:
        """Every file under path (or the file itself): {relative path: content}."""
        node = self.get(path)
        if node is None:
            raise ShellError(f"{path}: No such file or directory", 1)
        if not node.is_dir:
            return {"": node.content}
        out, stack = {}, [("", node)]
        while stack:
            rel, d = stack.pop()
            for k, c in d.children.items():
                r = f"{rel}/{k}" if rel else k
                if c.is_dir:
                    stack.append((r, c))
                else:
                    out[r] = c.content
        return out

    def _copy_remote(self, tool: str, args: list[str]):
        flags = "".join(a.lstrip("-") for a in args if a.startswith("-") and not a.startswith("--"))
        paths = [a for a in args if not a.startswith("-")]
        if len(paths) < 2:
            raise ShellError(f"usage: {tool} SOURCE DEST", 1)
        src, dst = paths[0], paths[-1]
        rs, rd = self._split_remote(src), self._split_remote(dst)
        if rs is None and rd is None:
            if tool == "rsync":
                return self._rsync_local(src, dst, "--delete" in args)
            raise ShellError("scp: here, one side must be USER@HOST:PATH (use cp for local copies)", 1)
        if rd is not None:  # upload
            user, name, rpath = rd
            _, _, h, users = self._ssh_target(f"{user}@{name}", tool)
            self._auth(user, name, users)
            node = self.get(src)
            if node is None:
                raise ShellError(f"{tool}: {src}: No such file or directory", 1)
            if node.is_dir and tool == "scp" and "r" not in flags:
                raise ShellError(f"scp: {src}: not a regular file (use -r for directories)", 1)
            files = h.setdefault("files", {})
            base = self._ssh_path(user, rpath)
            items = self._gather(src)
            lines = []
            for rel, content in items.items():
                if node.is_dir:
                    keep = src.endswith("/") and tool == "rsync"
                    dest = posixpath.join(base, rel) if keep else posixpath.join(base, posixpath.basename(src.rstrip("/")), rel)
                else:
                    dest = base if not rpath.endswith("/") and posixpath.splitext(rpath)[1] else posixpath.join(base, posixpath.basename(src))
                files[posixpath.normpath(dest)] = content
                lines.append(posixpath.basename(dest) if tool == "scp" else (rel or posixpath.basename(src)))
            if tool == "scp":
                return "\n".join(f"{n:<32}100%  {len(items) * 120:>5}   1.2KB/s   00:00" for n in lines)
            return "sending incremental file list\n" + "\n".join(lines) + f"\n\nsent {sum(map(len, items.values())) + 90} bytes  received 35 bytes"
        user, name, rpath = rs  # download
        _, _, h, users = self._ssh_target(f"{user}@{name}", tool)
        self._auth(user, name, users)
        files = h.get("files") or {}
        want = self._ssh_path(user, rpath)
        got = {p: c for p, c in files.items() if p == want or p.startswith(want.rstrip("/") + "/")}
        if not got:
            raise ShellError(f"{tool}: {want}: No such file or directory", 1)
        for p, c in got.items():
            if p == want:
                target = self.abspath(dst)
                node = self.get(dst)
                if node is not None and node.is_dir:
                    target = posixpath.join(target, posixpath.basename(p))
            else:
                target = posixpath.join(self.abspath(dst), posixpath.basename(want.rstrip("/")), posixpath.relpath(p, want))
            self._write_raw(target, c)
        return "\n".join(f"{posixpath.basename(p):<32}100%  {len(c):>5}   1.2KB/s   00:00" for p, c in got.items())

    def _rsync_local(self, src, dst, delete):
        items = self._gather(src)
        node = self.get(src)
        base = self.abspath(dst)
        if node.is_dir and not src.endswith("/"):
            base = posixpath.join(base, posixpath.basename(src.rstrip("/")))
        for rel, c in items.items():
            self._write_raw(posixpath.join(base, rel) if rel else (posixpath.join(base, posixpath.basename(src))
                            if self.get(dst) and self.get(dst).is_dir else base), c)
        if delete and node.is_dir:
            d = self.get(base)
            have = self._gather(base) if d else {}
            for rel in set(have) - set(items):
                parent, name = self._parent(posixpath.join(base, rel))
                if parent and name in parent.children:
                    del parent.children[name]
        return "sending incremental file list\n" + "\n".join(sorted(items)) + "\n\nsent 1,024 bytes  received 35 bytes"

    def cmd_scp(self, args):
        return self._copy_remote("scp", args)

    def cmd_rsync(self, args):
        return self._copy_remote("rsync", args)

    # ------------------------------------------------------------ ufw
    def cmd_ufw(self, args):
        if self.user != "root":
            raise ShellError("ERROR: You need to be root to run this script", 1)
        fw = self.net["ufw"]
        if not args or args[0] == "status":
            if not fw["enabled"]:
                return "Status: inactive"
            numbered = "numbered" in args
            lines = ["Status: active", "", f"{'To':<27}{'Action':<12}From", f"{'--':<27}{'------':<12}----"]
            for n, (action, port, src) in enumerate(fw["rules"], 1):
                lead = f"[{n:>2}] " if numbered else ""
                lines.append(f"{lead}{port:<27}{action.upper() + ' IN' if numbered else action.upper():<12}"
                             f"{'Anywhere' if src == 'any' else src}")
            return "\n".join(lines)
        verb = args[0]
        if verb in ("enable", "disable"):
            fw["enabled"] = verb == "enable"
            if verb == "enable" and not any(_covers(p, "22/tcp") and a == "allow" for a, p, _ in fw["rules"]):
                self.err.write("Command may disrupt existing ssh connections. Proceed with operation (y|n)? y\n")
            return "Firewall is active and enabled on system startup" if verb == "enable" else "Firewall stopped and disabled on system startup"
        if verb == "default":
            return f"Default incoming policy changed to '{args[1] if len(args) > 1 else 'deny'}'"
        if verb == "delete":
            target = args[1:]
            if len(target) == 1 and target[0].isdigit():
                k = int(target[0]) - 1
                if not 0 <= k < len(fw["rules"]):
                    raise ShellError("ERROR: Could not find rule", 1)
                fw["rules"].pop(k)
                return "Rule deleted"
            action, rule = target[0], self._ufw_rule(target[1:])
            before = len(fw["rules"])
            fw["rules"] = [r for r in fw["rules"] if not (r[0] == action and r[1] == rule[0] and r[2] == rule[1])]
            return "Rule deleted" if len(fw["rules"]) < before else Res("Could not delete non-existent rule\n", 1)
        if verb in ("allow", "deny", "reject", "limit"):
            port, src = self._ufw_rule(args[1:])
            if any(r[1] == port and r[2] == src for r in fw["rules"]):
                return "Skipping adding existing rule"
            fw["rules"].append((verb, port, src))
            return "Rule added"
        raise ShellError(f"ERROR: Invalid syntax", 1)

    @staticmethod
    def _ufw_rule(words: list[str]) -> tuple[str, str]:
        if not words:
            raise ShellError("ERROR: Invalid syntax", 1)
        if words[0] == "from":
            src = words[1] if len(words) > 1 else "any"
            port = words[words.index("port") + 1] if "port" in words else "any"
            proto = words[words.index("proto") + 1] if "proto" in words else ""
            return (f"{port}/{proto}" if proto else port), src
        if words[0] in ("in", "out"):
            words = words[1:]
        return words[0], "any"


def check_net(fs, spec: dict) -> tuple[bool, str]:
    if "route_default" in spec:
        gw = next((r.get("via") for r in fs.net["routes"] if r["dst"] == "default"), None)
        if gw != spec["route_default"]:
            return False, "There's no default route through that gateway." if gw is None else f"The default route goes via {gw}."
    for name, ip in (spec.get("resolves") or {}).items():
        got = fs.resolve(name)
        if got != ip:
            return False, f"{name} resolves to {got or 'nothing'}."
    for item in spec.get("remote_file", []) or []:
        h = fs.net["hosts"].get(item["host"]) or {}
        content = (h.get("files") or {}).get(item["path"])
        if content is None:
            return False, f"{item['path']} isn't on {item['host']}."
        if item.get("contains") and item["contains"] not in content:
            return False, f"{item['path']} on {item['host']} isn't the right file."
    for who in spec.get("key_login", []) or []:
        user, _, name = who.partition("@")
        u = (((fs.net["hosts"].get(name) or {}).get("ports") or {}).get(22) or {}).get("ssh", {}).get("users", {}).get(user, {})
        if not any(k in (u.get("keys") or []) for k in fs._pubkeys()):
            return False, f"Your key isn't in {who}'s authorized keys."
    for name in spec.get("iface_up", []) or []:
        if not fs._iface(name)["up"]:
            return False, f"{name} is down."
    if "ufw" in spec:
        want, fw = spec["ufw"], fs.net["ufw"]
        if "enabled" in want and fw["enabled"] != bool(want["enabled"]):
            return False, "The firewall is " + ("active." if fw["enabled"] else "inactive.")
        for port in want.get("allows", []) or []:
            if not any(a in ("allow", "limit") and _covers(p, port) for a, p, _ in fw["rules"]):
                return False, f"Nothing allows {port}."
        for port in want.get("not_allows", []) or []:
            if any(a == "allow" and _covers(p, port) and s == "any" for a, p, s in fw["rules"]):
                return False, f"{port} is still open to anyone."
        for src, port in (want.get("allows_from") or {}).items():
            if not any(a == "allow" and s == src and (port == "any" or _covers(p, port)) for a, p, s in fw["rules"]):
                return False, f"Nothing allows {src} in on {port}."
    return True, ""


def setup_net(fs, spec: dict) -> None:
    net = fs.net
    for name, h in (spec.get("hosts") or {}).items():
        h = dict(h)
        h["ports"] = {int(k): (dict(v) if v else {}) for k, v in (h.get("ports") or {}).items()}
        for v in h["ports"].values():
            if "ssh" in v:
                v["ssh"] = {"users": {u: dict(d or {}) for u, d in (v["ssh"].get("users") or {}).items()}}
        h["files"] = dict(h.get("files") or {})
        net["hosts"][name] = h
    net["dns"].update({k: dict(v) for k, v in (spec.get("dns") or {}).items()})
    if spec.get("routes") is not None:
        net["routes"] = [dict(r) for r in spec["routes"]]
    if spec.get("no_default_route"):
        net["routes"] = [r for r in net["routes"] if r["dst"] != "default"]
    for name in spec.get("iface_down", []) or []:
        fs._iface(name)["up"] = False
    for l in spec.get("listen", []) or []:
        net["listen"].append(dict(l))
    if spec.get("ufw"):
        net["ufw"]["enabled"] = bool(spec["ufw"].get("enabled", False))
        net["ufw"]["rules"] = [tuple(r) for r in spec["ufw"].get("rules", [])]
    if spec.get("hosts_file"):
        fs._write_raw("/etc/hosts", str(spec["hosts_file"]), owner="root")
