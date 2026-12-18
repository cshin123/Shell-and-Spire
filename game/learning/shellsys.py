"""The Restless Barrows and the Keep of Daemons: processes, jobs, signals, services, logs, packages, cron.

A mixin for FileSystem. Everything is simulated state: a process table, a
systemd-like service table, a journal and a package list.
"""
from __future__ import annotations

import posixpath
from dataclasses import dataclass, field

from .shellcore import Node, Res, ShellError

SIGNAL_NUMS = {"HUP": 1, "INT": 2, "QUIT": 3, "KILL": 9, "USR1": 10, "TERM": 15, "CONT": 18, "STOP": 19,
               "TSTP": 20}
SIGNAL_NAMES = {v: k for k, v in SIGNAL_NUMS.items()}
PRIORITIES = ["emerg", "alert", "crit", "err", "warning", "notice", "info", "debug"]


@dataclass
class Proc:
    pid: int
    cmd: str
    user: str = "root"
    ppid: int = 1
    state: str = "S"  # R running, S sleeping, T stopped, Z zombie, D uninterruptible
    cpu: float = 0.0
    mem: float = 0.1
    tty: str = "?"
    ignores: set = field(default_factory=set)  # signals it catches and ignores (TERM, HUP, INT)
    reloads: bool = False  # HUP means "reload config", not "die"
    job: int | None = None
    nohup: bool = False
    service: str | None = None
    fds: list = field(default_factory=list)  # open files: paths, or {path, deleted, size} (lsof, /proc/PID/fd)
    trace: list = field(default_factory=list)  # what strace -p shows: the syscall it's stuck in
    cgroup: str = ""  # its cgroup path, e.g. /system.slice/lanternd.service
    nofile: int = 1024  # its open-files limit
    env: dict = field(default_factory=dict)

    @property
    def name(self) -> str:
        return posixpath.basename(self.cmd.split()[0]) if self.cmd else "?"


@dataclass
class Service:
    name: str
    description: str = ""
    active: str = "inactive"  # active | inactive | failed
    enabled: bool = False
    package: str | None = None
    needs: list = field(default_factory=list)  # [{file_contains: [path, text]} | {file_excludes: ...} | {package: x}]
    fail_log: str = "configuration error"
    pid: int | None = None
    exec_cmd: str = ""
    reloaded: bool = False


@dataclass
class Entry:
    time: str
    unit: str
    prio: int
    msg: str


DEFAULT_PROCS = [
    Proc(1, "/sbin/init", "root", 0, "S", 0.0, 0.2),
    Proc(212, "/usr/sbin/cron -f", "root", 1, "S", 0.0, 0.1),
    Proc(305, "/usr/sbin/sshd -D", "root", 1, "S", 0.0, 0.3),
]
SHELL_PID = 2001


class SysMixin:
    def init_sys(self):
        self.shell_pid = SHELL_PID
        self.procs: dict[int, Proc] = {p.pid: Proc(**{**p.__dict__, "ignores": set(p.ignores), "fds": [dict(f) if isinstance(f, dict) else f for f in p.fds]})
                                       for p in DEFAULT_PROCS}
        self.procs[SHELL_PID] = Proc(SHELL_PID, "-bash", self.user, 1, "S", 0.0, 0.2, "pts/0")
        self.next_pid = 4100
        self.next_job = 1
        self.services: dict[str, Service] = {}
        self.journal: list[Entry] = []
        self.installed: dict[str, str] = {"bash": "5.2", "coreutils": "9.4", "grep": "3.11", "sed": "4.9",
                                          "openssh-server": "9.6", "cron": "3.0"}
        self.repo: dict[str, dict] = {}
        self.crontabs: dict[str, str] = {}
        self.unit_dir = "/etc/systemd/system"
        self.unit_loaded: dict[str, str] = {}

    # ================================================================ processes
    def add_proc(self, cmd: str, user: str | None = None, ppid: int | None = None, **kw) -> Proc:
        pid = kw.pop("pid", None) or self.next_pid
        self.next_pid = max(self.next_pid, pid) + 1 + (pid % 7)
        p = Proc(pid, cmd, user or self.user, ppid if ppid is not None else self.shell_pid, **kw)
        self.procs[pid] = p
        return p

    def add_job(self, cmd: str, nohup: bool = False) -> Proc:
        p = self.add_proc(cmd, tty="pts/0", job=self.next_job, nohup=nohup)
        self.next_job += 1
        return p

    def jobs_list(self) -> list[Proc]:
        return sorted((p for p in self.procs.values() if p.job is not None), key=lambda p: p.job)

    def proc_named(self, name: str) -> list[Proc]:
        return [p for p in self.procs.values() if p.name == name or p.cmd.split()[0] == name]

    def _stat(self, p: Proc) -> str:
        s = p.state
        if p.pid == self.shell_pid or p.pid == 1:
            s += "s"
        if p.tty.startswith("pts") and p.job is None and p.state in "RS" and p.pid != self.shell_pid:
            s += "+"
        return s

    def _cmdline(self, p: Proc) -> str:
        return f"[{p.name}] <defunct>" if p.state == "Z" else p.cmd

    def cmd_ps(self, args):
        flat = "".join(a.lstrip("-") for a in args if not a[1:2].isdigit())
        if not args:
            rows = [p for p in self.procs.values() if p.tty == "pts/0"]
            ps = Proc(self.next_pid, "ps", self.user, self.shell_pid, "R", tty="pts/0")
            lines = ["    PID TTY          TIME CMD"]
            for p in sorted(rows + [ps], key=lambda p: p.pid):
                lines.append(f"{p.pid:>7} {p.tty:<8} 00:00:00 {p.name if p.state != 'Z' else p.name + ' <defunct>'}")
            return "\n".join(lines)
        procs = sorted(self.procs.values(), key=lambda p: p.pid)
        if "-u" in args or "-U" in args:
            k = args.index("-u") if "-u" in args else args.index("-U")
            if k + 1 < len(args):
                procs = [p for p in procs if p.user == args[k + 1]]
        if "-p" in args:
            k = args.index("-p")
            want = {int(x) for x in args[k + 1].split(",")} if k + 1 < len(args) and args[k + 1][0].isdigit() else set()
            procs = [p for p in procs if p.pid in want]
            if not procs:
                return Res("    PID TTY          TIME CMD\n", 1)
        if "o" in flat and "-o" in args:
            k = args.index("-o")
            cols = args[k + 1].split(",") if k + 1 < len(args) else ["pid", "cmd"]
            names = {"pid": ("PID", lambda p: f"{p.pid:>7}"), "ppid": ("PPID", lambda p: f"{p.ppid:>7}"),
                     "stat": ("STAT", lambda p: f"{self._stat(p):<4}"), "user": ("USER", lambda p: f"{p.user:<8}"),
                     "cmd": ("CMD", self._cmdline), "comm": ("COMMAND", lambda p: p.name),
                     "%cpu": ("%CPU", lambda p: f"{p.cpu:>5.1f}"), "%mem": ("%MEM", lambda p: f"{p.mem:>5.1f}"),
                     "state": ("S", lambda p: p.state)}
            lines = [" ".join(names.get(c, (c.upper(), lambda p: "?"))[0] for c in cols)]
            for p in procs:
                lines.append(" ".join(names.get(c, ("", lambda p: "?"))[1](p) for c in cols))
            return "\n".join(lines)
        if "e" in flat and "f" in flat or "ef" in flat:
            lines = ["UID          PID    PPID STAT TTY      CMD"]
            for p in procs:
                lines.append(f"{p.user:<8} {p.pid:>7} {p.ppid:>7} {self._stat(p):<4} {p.tty:<8} {self._cmdline(p)}")
            return "\n".join(lines)
        lines = ["USER         PID %CPU %MEM STAT COMMAND"]
        for p in procs:
            lines.append(f"{p.user:<8} {p.pid:>7} {p.cpu:>4.1f} {p.mem:>4.1f} {self._stat(p):<4} {self._cmdline(p)}")
        return "\n".join(lines)

    def cmd_top(self, args):
        procs = sorted(self.procs.values(), key=lambda p: (-p.cpu, p.pid))
        running = sum(1 for p in procs if p.state == "R")
        zombies = sum(1 for p in procs if p.state == "Z")
        load = sum(p.cpu for p in procs) / 100
        lines = [f"top - 09:30:00 up 3 days,  load average: {load:.2f}, {load * 0.8:.2f}, {load * 0.6:.2f}",
                 f"Tasks: {len(procs)} total, {running} running, {len(procs) - running - zombies} sleeping, "
                 f"{zombies} zombie",
                 "", "    PID USER      %CPU %MEM S COMMAND"]
        for p in procs[:12]:
            lines.append(f"{p.pid:>7} {p.user:<8} {p.cpu:>5.1f} {p.mem:>4.1f} {p.state} {p.name}")
        return "\n".join(lines)

    cmd_htop = cmd_top

    def cmd_pstree(self, args):
        kids: dict[int, list[Proc]] = {}
        for p in self.procs.values():
            kids.setdefault(p.ppid, []).append(p)
        lines = []

        def walk(p: Proc, depth: int):
            label = p.name + (" (zombie)" if p.state == "Z" else "")
            show = f"{label}({p.pid})" if "-p" in args else label
            lines.append("  " * depth + ("└─" if depth else "") + show)
            for c in sorted(kids.get(p.pid, []), key=lambda c: c.pid):
                walk(c, depth + 1)
        if 1 in self.procs:
            walk(self.procs[1], 0)
        return "\n".join(lines)

    def cmd_pgrep(self, args):
        long = "-l" in args or "-a" in args
        names = [a for a in args if not a.startswith("-")]
        if not names:
            raise ShellError("pgrep: no matching criteria specified", 2)
        hits = [p for p in sorted(self.procs.values(), key=lambda p: p.pid)
                if names[0] in (p.cmd if "-f" in args else p.name)]
        out = [f"{p.pid} {p.cmd if '-a' in args else p.name}" if long else str(p.pid) for p in hits]
        return Res("".join(o + "\n" for o in out), 0 if hits else 1)

    @staticmethod
    def _parse_signal(tok: str) -> int | None:
        t = tok.lstrip("-").upper()
        if t.startswith("SIG"):
            t = t[3:]
        if t.isdigit():
            return int(t)
        return SIGNAL_NUMS.get(t)

    def cmd_kill(self, args):
        if not args:
            raise ShellError("kill: usage: kill [-s sigspec | -n signum | -sigspec] pid | jobspec ...", 2)
        if args[0] == "-l":
            return " ".join(f"{n}) SIG{name}" for n, name in sorted(SIGNAL_NAMES.items()))
        sig = 15
        targets = args
        if args[0] == "-s" and len(args) > 1:
            sig = self._parse_signal(args[1])
            targets = args[2:]
        elif args[0].startswith("-"):
            sig = self._parse_signal(args[0])
            targets = args[1:]
        if sig is None:
            raise ShellError(f"kill: {args[0]}: invalid signal specification")
        if not targets:
            raise ShellError("kill: usage: kill [-s sigspec | -n signum | -sigspec] pid | jobspec ...", 2)
        status = 0
        for t in targets:
            if t.startswith("%"):
                p = self._job(t)
                if p is None:
                    self.err.write(f"bash: kill: {t}: no such job\n")
                    status = 1
                    continue
            else:
                if not t.isdigit():
                    self.err.write(f"bash: kill: {t}: arguments must be process or job IDs\n")
                    status = 1
                    continue
                p = self.procs.get(int(t))
                if p is None:
                    self.err.write(f"bash: kill: ({t}) - No such process\n")
                    status = 1
                    continue
            if self.user != "root" and p.user != self.user:
                self.err.write(f"bash: kill: ({p.pid}) - Operation not permitted\n")
                status = 1
                continue
            self.signal(p, sig)
        return Res("", status)

    def signal(self, p: Proc, sig: int):
        name = SIGNAL_NAMES.get(sig, str(sig))
        if p.state == "Z" or p.pid == 1:
            return  # a zombie is already dead; init can't be killed
        if name == "STOP" or name == "TSTP":
            p.state = "T"
            return
        if name == "CONT":
            if p.state == "T":
                p.state = "S"
            return
        if name == "HUP" and (p.reloads or p.nohup):
            if p.service and p.service in self.services:
                self.services[p.service].reloaded = True
                self._log(p.service, 6, "Reloading configuration (SIGHUP).")
            return
        if name in p.ignores and name != "KILL":
            return
        if name == "USR1":
            return
        self.end_proc(p, killed=True)

    def end_proc(self, p: Proc, killed: bool = False):
        self.procs.pop(p.pid, None)
        for c in list(self.procs.values()):
            if c.ppid == p.pid:
                if c.state == "Z":
                    self.procs.pop(c.pid, None)  # init adopts the zombie and reaps it
                else:
                    c.ppid = 1  # an orphan: init adopts it
        if p.service and p.service in self.services:
            svc = self.services[p.service]
            if svc.pid == p.pid:
                svc.pid = None
                svc.active = "failed" if killed else "inactive"
                self._log(svc.name, 3 if killed else 6,
                          f"{svc.name}.service: Main process exited, code=killed" if killed else "Stopped.")

    def _job(self, spec: str) -> Proc | None:
        jobs = self.jobs_list()
        if not jobs:
            return None
        if spec in ("%", "%%", "%+", ""):
            return jobs[-1]
        s = spec.lstrip("%")
        if s.isdigit():
            return next((p for p in jobs if p.job == int(s)), None)
        return next((p for p in jobs if p.cmd.startswith(s)), None)

    def cmd_pkill(self, args):
        sig = 15
        names = []
        for a in args:
            if a.startswith("-") and a != "-f":
                sig = self._parse_signal(a)
                if sig is None:
                    raise ShellError(f"pkill: unknown signal name: {a}", 2)
            elif a != "-f":
                names.append(a)
        if not names:
            raise ShellError("pkill: no matching criteria specified", 2)
        hits = [p for p in list(self.procs.values())
                if names[0] in (p.cmd if "-f" in args else p.name) and p.pid != self.shell_pid]
        denied = False
        for p in hits:
            if self.user != "root" and p.user != self.user:
                self.err.write(f"pkill: killing pid {p.pid} failed: Operation not permitted\n")
                denied = True
                continue
            self.signal(p, sig)
        return Res("", 0 if hits and not denied else 1)

    def cmd_killall(self, args):
        names = [a for a in args if not a.startswith("-")]
        sigs = [a for a in args if a.startswith("-")]
        hits = [p for p in self.procs.values() if names and p.name == names[0]]
        if not hits:
            raise ShellError(f"{names[0] if names else '?'}: no process found")
        return self.cmd_pkill(sigs + ["-f"] * 0 + names)

    def cmd_jobs(self, args):
        jobs = self.jobs_list()
        out = []
        for k, p in enumerate(jobs):
            mark = "+" if k == len(jobs) - 1 else ("-" if k == len(jobs) - 2 else " ")
            state = "Stopped" if p.state == "T" else "Running"
            extra = f"{p.pid} " if "-l" in args else ""
            out.append(f"[{p.job}]{mark}  {extra}{state:<24}{p.cmd}{' &' if state == 'Running' else ''}")
        return "\n".join(out)

    def cmd_fg(self, args):
        p = self._job(args[0] if args else "%")
        if p is None:
            raise ShellError(f"bash: fg: {args[0] if args else 'current'}: no such job")
        self.out.write(p.cmd + "\n")
        p.state = "S"
        self.end_proc(p)  # in the foreground it runs to the end (here, at once)
        self.out.write(f"(the job finished in the foreground)\n")
        return None

    def cmd_bg(self, args):
        p = self._job(args[0] if args else "%")
        if p is None:
            raise ShellError(f"bash: bg: {args[0] if args else 'current'}: no such job")
        if p.state != "T":
            raise ShellError(f"bash: bg: job {p.job} already in background")
        p.state = "S"
        return f"[{p.job}]+ {p.cmd} &"

    def cmd_disown(self, args):
        p = self._job(args[0] if args else "%")
        if p is None:
            raise ShellError("bash: disown: current: no such job")
        p.job = None
        p.nohup = True

    def cmd_nohup(self, args):
        if not args:
            raise ShellError("nohup: missing operand")
        self.err.write("nohup: ignoring input and appending output to 'nohup.out'\n")
        return Res("", self.run_argv(args))

    def cmd_wait(self, args):
        for p in self.jobs_list():
            self.end_proc(p)

    def cmd_uptime(self, args):
        load = sum(p.cpu for p in self.procs.values()) / 100
        return f" 09:30:00 up 3 days,  2 users,  load average: {load:.2f}, {load * 0.8:.2f}, {load * 0.6:.2f}"

    def cmd_free(self, args):
        used = sum(p.mem for p in self.procs.values())
        return ("               total        used        free\n"
                f"Mem:           7.8Gi       {used * 0.078:.1f}Gi       {7.8 - used * 0.078:.1f}Gi")

    # ================================================================ services
    def _log(self, unit: str, prio: int, msg: str, time: str | None = None):
        if time is None:
            time = f"Dec 14 09:{30 + len(self.journal) // 60:02d}:{len(self.journal) % 60:02d}"
        self.journal.append(Entry(time, unit, prio, msg))

    def _svc(self, name: str) -> Service | None:
        return self.services.get(name[:-8] if name.endswith(".service") else name)

    def _need_root(self, what: str, unit: str):
        if self.user != "root":
            raise ShellError(f"Failed to {what} {unit}.service: Interactive authentication required.\n"
                             "(Changing services needs root: try sudo.)")

    def _start(self, svc: Service) -> bool:
        for need in svc.needs:
            ok = True
            if "file_contains" in need:
                path, txt = need["file_contains"]
                n = self.get(path)
                ok = n is not None and txt in n.content
            if "file_excludes" in need:
                path, txt = need["file_excludes"]
                n = self.get(path)
                ok = n is None or txt not in n.content
            if "file_exists" in need:
                ok = self.get(need["file_exists"]) is not None
            if "package" in need:
                ok = need["package"] in self.installed
            if "port_free" in need:
                port = str(need["port_free"])
                ok = not any(f":{port}" in p.cmd for p in self.procs.values())
            if not ok:
                svc.active = "failed"
                self._log(svc.name, 3, need.get("log", svc.fail_log))
                self._log(svc.name, 3, f"{svc.name}.service: Failed with result 'exit-code'.")
                return False
        if svc.pid is None or svc.pid not in self.procs:
            p = self.add_proc(svc.exec_cmd or f"/usr/sbin/{svc.name}", "root", 1, service=svc.name,
                              reloads=True, mem=1.2)
            svc.pid = p.pid
        svc.active = "active"
        self._log(svc.name, 6, f"Started {svc.description or svc.name}.")
        return True

    def _stop(self, svc: Service):
        if svc.pid in self.procs:
            p = self.procs[svc.pid]
            p.service = None
            self.end_proc(p)
        svc.pid = None
        svc.active = "inactive"
        self._log(svc.name, 6, f"Stopped {svc.description or svc.name}.")

    def cmd_systemctl(self, args):
        flags = {a for a in args if a.startswith("--")}
        args = [a for a in args if not a.startswith("--") and a not in ("-l",)]
        if not args:
            args = ["list-units"]
        verb, units = args[0], args[1:]
        if verb in ("list-units", "list-unit-files"):
            svcs = sorted(self.services.values(), key=lambda s: s.name)
            if "--failed" in flags or "--state=failed" in flags:
                svcs = [s for s in svcs if s.active == "failed"]
            elif "--all" not in flags and verb == "list-units":
                svcs = [s for s in svcs if s.active != "inactive"]
            if verb == "list-unit-files":
                lines = ["UNIT FILE                STATE"]
                lines += [f"{s.name + '.service':<24} {'enabled' if s.enabled else 'disabled'}" for s in svcs]
            else:
                lines = ["UNIT                     LOAD   ACTIVE   SUB      DESCRIPTION"]
                for s in svcs:
                    sub = {"active": "running", "failed": "failed", "inactive": "dead"}[s.active]
                    lines.append(f"{s.name + '.service':<24} loaded {s.active:<8} {sub:<8} {s.description}")
                lines.append(f"\n{len(svcs)} loaded units listed.")
            return "\n".join(lines)
        if verb == "daemon-reload":
            self._need_root("reload", "daemon")
            self.unit_loaded = {n: (self.get(f"{self.unit_dir}/{n}.service") or Node("", False, 0)).content
                                for n in self.services}
            return None
        if not units:
            raise ShellError(f"Too few arguments.")
        out = []
        status = 0
        for u in units:
            name = u[:-8] if u.endswith(".service") else u
            svc = self._svc(u)
            if svc is None:
                if verb in ("is-active", "is-enabled", "is-failed"):
                    out.append("inactive" if verb != "is-enabled" else "not-found")
                    status = 4 if verb == "is-enabled" else 3
                    continue
                raise ShellError(f"Unit {name}.service could not be found." if verb == "status"
                                 else f"Failed to {verb} {name}.service: Unit {name}.service not found.", 5)
            if verb == "status":
                out.append(self._status_text(svc))
                status = max(status, 0 if svc.active == "active" else 3)
            elif verb == "is-active":
                out.append(svc.active)
                status = max(status, 0 if svc.active == "active" else 3)
            elif verb == "is-enabled":
                out.append("enabled" if svc.enabled else "disabled")
                status = max(status, 0 if svc.enabled else 1)
            elif verb == "is-failed":
                out.append(svc.active)
                status = max(status, 0 if svc.active == "failed" else 1)
            elif verb == "cat":
                node = self.get(f"{self.unit_dir}/{name}.service")
                out.append(f"# {self.unit_dir}/{name}.service\n" + (node.content.rstrip("\n") if node else ""))
            elif verb in ("start", "restart", "reload", "try-restart", "reload-or-restart"):
                self._need_root(verb, name)
                self._warn_changed(name)
                if verb == "reload":
                    if svc.active != "active":
                        raise ShellError(f"Job for {name}.service failed: the unit is not active.")
                    svc.reloaded = True
                    self._log(name, 6, f"Reloaded {svc.description or name}.")
                    continue
                if verb != "start" and svc.active == "active":
                    self._stop(svc)
                if verb == "start" and svc.active == "active":
                    continue
                if not self._start(svc):
                    self.err.write(f"Job for {name}.service failed because the control process exited with "
                                   f"error code.\nSee \"systemctl status {name}.service\" and "
                                   f"\"journalctl -xeu {name}.service\" for details.\n")
                    status = 1
            elif verb == "stop":
                self._need_root(verb, name)
                if svc.active == "active":
                    self._stop(svc)
                elif svc.active == "failed":
                    svc.active = "inactive"
            elif verb in ("enable", "disable"):
                self._need_root(verb, name)
                svc.enabled = verb == "enable"
                link = f"/etc/systemd/system/multi-user.target.wants/{name}.service"
                if verb == "enable":
                    self.err.write(f"Created symlink {link} → {self.unit_dir}/{name}.service.\n")
                    if "--now" in flags and svc.active != "active" and not self._start(svc):
                        self.err.write(f"Job for {name}.service failed. See \"journalctl -xeu {name}.service\".\n")
                        status = 1
                else:
                    self.err.write(f"Removed \"{link}\".\n")
                    if "--now" in flags and svc.active == "active":
                        self._stop(svc)
            elif verb in ("mask", "unmask"):
                self._need_root(verb, name)
            else:
                raise ShellError(f"Unknown command verb {verb}.")
        return Res("".join(o + "\n" for o in out), status)

    def _warn_changed(self, name: str):
        node = self.get(f"{self.unit_dir}/{name}.service")
        if node is not None and name in self.unit_loaded and self.unit_loaded[name] != node.content:
            self.err.write(f"Warning: The unit file of {name}.service changed on disk. "
                           "Run 'systemctl daemon-reload' to reload units.\n")

    def _status_text(self, svc: Service) -> str:
        dot = {"active": "●", "failed": "×", "inactive": "○"}[svc.active]
        state = {"active": "active (running)", "failed": "failed (Result: exit-code)",
                 "inactive": "inactive (dead)"}[svc.active]
        lines = [f"{dot} {svc.name}.service - {svc.description or svc.name}",
                 f"     Loaded: loaded ({self.unit_dir}/{svc.name}.service; "
                 f"{'enabled' if svc.enabled else 'disabled'}; preset: enabled)",
                 f"     Active: {state} since Mon 2026-12-14 09:12:00 UTC"]
        if svc.active == "active" and svc.pid:
            lines.append(f"   Main PID: {svc.pid} ({svc.name})")
        logs = [e for e in self.journal if e.unit == svc.name][-4:]
        if logs:
            lines.append("")
            lines += [f"{e.time} {self.host} {svc.name}[{svc.pid or 800}]: {e.msg}" for e in logs]
        return "\n".join(lines)

    def cmd_service(self, args):
        if len(args) < 2:
            raise ShellError("Usage: service NAME start|stop|restart|status")
        return self.cmd_systemctl([args[1], args[0]])

    # ----- journal -----
    def cmd_journalctl(self, args):
        unit = None
        prio = None
        n = None
        reverse = False
        grep = None
        i = 0
        while i < len(args):
            a = args[i]
            nxt = args[i + 1] if i + 1 < len(args) else None
            if a in ("-u", "--unit") and nxt:
                unit = nxt[:-8] if nxt.endswith(".service") else nxt
                i += 2
                continue
            if a.startswith("-u") and len(a) > 2:
                unit = a[2:].removesuffix(".service")
            elif a in ("-p", "--priority") and nxt:
                p = nxt.split("..")[-1]
                prio = int(p) if p.isdigit() else PRIORITIES.index(p) if p in PRIORITIES else None
                if prio is None:
                    raise ShellError(f"Unknown log level {nxt}")
                i += 2
                continue
            elif a in ("-n", "--lines") and nxt:
                n = int(nxt)
                i += 2
                continue
            elif a.startswith("-n") and a[2:].isdigit():
                n = int(a[2:])
            elif a in ("-g", "--grep") and nxt:
                grep = nxt
                i += 2
                continue
            elif a in ("-r", "--reverse"):
                reverse = True
            elif a in ("--since", "--until") and nxt:
                i += 2
                continue
            elif a in ("-e", "-x", "-xe", "-xeu", "-b", "--no-pager", "-f", "--follow", "-k"):
                if a == "-xeu" and nxt:
                    unit = nxt.removesuffix(".service")
                    i += 2
                    continue
                if a == "-e" and n is None:
                    n = 1000
            else:
                raise ShellError(f"journalctl: invalid option -- '{a}'")
            i += 1
        rows = [e for e in self.journal if (unit is None or e.unit == unit) and (prio is None or e.prio <= prio)]
        if grep:
            rows = [e for e in rows if grep.lower() in e.msg.lower()]
        if n is not None:
            rows = rows[-n:] if n else []
        if reverse:
            rows = rows[::-1]
        if not rows:
            return "-- No entries --"
        return "\n".join(f"{e.time} {self.host} {e.unit}[{self._pid_of(e.unit)}]: {e.msg}" for e in rows)

    def _pid_of(self, unit: str) -> int:
        svc = self.services.get(unit)
        return (svc.pid if svc and svc.pid else 0) or 800 + sum(map(ord, unit)) % 100

    # ================================================================ packages
    def _pkg_root(self, tool: str):
        if self.user != "root":
            if tool.startswith("apt"):
                raise ShellError("E: Could not open lock file /var/lib/dpkg/lock-frontend - open (13: Permission "
                                 "denied)\nE: Unable to acquire the dpkg frontend lock, are you root?", 100)
            raise ShellError("Error: This command has to be run with superuser privileges (under the root user "
                             "on most systems).")

    def _install(self, name: str, tool: str) -> str:
        if name in self.installed:
            return f"{name} is already the newest version ({self.installed[name]})."
        info = self.repo.get(name)
        if info is None:
            if tool.startswith("apt"):
                raise ShellError(f"E: Unable to locate package {name}", 100)
            raise ShellError(f"Error: Unable to find a match: {name}")
        self.installed[name] = str(info.get("version", "1.0"))
        for f, content in (info.get("files") or {}).items():
            self._write_raw(f, content, owner="root", mode=0o755 if "/bin/" in f else 0o644)
        svc_name = info.get("service")
        if svc_name:
            spec = dict(info.get("service_spec") or {})
            svc = Service(svc_name, spec.get("description", svc_name), package=name,
                          needs=spec.get("needs", []), exec_cmd=spec.get("exec", f"/usr/sbin/{svc_name}"))
            self.services[svc_name] = svc
            unit = (f"[Unit]\nDescription={svc.description}\n\n[Service]\nExecStart={svc.exec_cmd}\n"
                    "Restart=on-failure\n\n[Install]\nWantedBy=multi-user.target\n")
            self._write_raw(f"{self.unit_dir}/{svc_name}.service", unit, owner="root")
            self.unit_loaded[svc_name] = unit
            if tool.startswith("apt"):  # Debian starts and enables services it installs
                svc.enabled = True
                self._start(svc)
        return f"Setting up {name} ({self.installed[name]}) ..."

    def _remove(self, name: str, purge: bool) -> str:
        if name not in self.installed:
            return f"Package '{name}' is not installed, so not removed"
        del self.installed[name]
        info = self.repo.get(name, {})
        for f in (info.get("files") or {}):
            if purge or "/bin/" in f:
                parent, base = self._parent(f)
                if parent:
                    parent.children.pop(base, None)
        svc = self.services.get(info.get("service", ""))
        if svc:
            self._stop(svc)
            del self.services[svc.name]
        return f"Removing {name} ({info.get('version', '1.0')}) ..."

    def cmd_apt(self, args, tool="apt"):
        args = [a for a in args if a not in ("-y", "--yes", "-q")]
        if not args:
            raise ShellError(f"{tool}: missing command. Try: {tool} install PACKAGE")
        verb, names = args[0], args[1:]
        if verb == "update":
            self._pkg_root(tool)
            return "Hit:1 http://archive.rootlands.example stable InRelease\nReading package lists... Done"
        if verb in ("upgrade", "full-upgrade"):
            self._pkg_root(tool)
            return "0 upgraded, 0 newly installed, 0 to remove."
        if verb in ("install", "reinstall"):
            self._pkg_root(tool)
            if not names:
                raise ShellError(f"E: {tool} install needs a package name", 100)
            return "\n".join(["Reading package lists... Done"] + [self._install(n, tool) for n in names])
        if verb in ("remove", "purge", "autoremove"):
            self._pkg_root(tool)
            return "\n".join(self._remove(n, verb == "purge") for n in names)
        if verb == "search":
            q = names[0] if names else ""
            hits = sorted(n for n in set(self.repo) | set(self.installed) if q in n or
                          q in str(self.repo.get(n, {}).get("summary", "")))
            return "\n".join(f"{n}/stable {self.repo.get(n, {}).get('version', self.installed.get(n, '1.0'))}\n"
                             f"  {self.repo.get(n, {}).get('summary', '')}" for n in hits)
        if verb in ("show", "policy", "info"):
            if not names or (names[0] not in self.repo and names[0] not in self.installed):
                raise ShellError(f"N: Unable to locate package {names[0] if names else ''}", 100)
            n = names[0]
            info = self.repo.get(n, {})
            return (f"Package: {n}\nVersion: {info.get('version', self.installed.get(n))}\n"
                    f"Installed: {'yes' if n in self.installed else 'no'}\nDescription: {info.get('summary', '')}")
        if verb == "list":
            if "--installed" in names or tool.startswith("apt") is False:
                return "\n".join(f"{n}/stable,now {v} [installed]" for n, v in sorted(self.installed.items()))
            return "\n".join(f"{n}/stable {i.get('version', '1.0')}" + (" [installed]" if n in self.installed else "")
                             for n, i in sorted(self.repo.items()))
        raise ShellError(f"E: Invalid operation {verb}", 100)

    def cmd_apt_get(self, args):
        return self.cmd_apt(args, tool="apt-get")

    def cmd_apt_cache(self, args):
        return self.cmd_apt(args, tool="apt-cache")

    def cmd_dnf(self, args):
        args = [a for a in args if a not in ("-y", "--assumeyes")]
        if args and args[0] == "list" and "installed" in args:
            return "Installed Packages\n" + "\n".join(f"{n:<24} {v}" for n, v in sorted(self.installed.items()))
        if args and args[0] == "info":
            args = ["show"] + args[1:]
        return self.cmd_apt(args, tool="dnf")

    cmd_yum = cmd_dnf

    def cmd_dpkg(self, args):
        if args[:1] == ["-l"]:
            names = args[1:]
            rows = [(n, v) for n, v in sorted(self.installed.items()) if not names or n in names]
            if names and not rows:
                return Res(f"dpkg-query: no packages found matching {names[0]}\n", 1)
            return "\n".join(["Name           Version"] + [f"ii  {n:<14} {v}" for n, v in rows])
        if args[:1] == ["-L"] and len(args) > 1:
            info = self.repo.get(args[1])
            if args[1] not in self.installed:
                raise ShellError(f"dpkg-query: package '{args[1]}' is not installed")
            return "\n".join((info or {}).get("files", {}).keys())
        raise ShellError("dpkg: try dpkg -l [PACKAGE] or dpkg -L PACKAGE")

    def cmd_rpm(self, args):
        if args[:1] == ["-qa"]:
            return "\n".join(f"{n}-{v}" for n, v in sorted(self.installed.items()))
        if args[:1] == ["-q"] and len(args) > 1:
            n = args[1]
            return f"{n}-{self.installed[n]}" if n in self.installed else Res(f"package {n} is not installed\n", 1)
        raise ShellError("rpm: try rpm -qa or rpm -q PACKAGE")

    # ================================================================ cron
    def cmd_crontab(self, args):
        user = self.user
        if "-u" in args:
            k = args.index("-u")
            if self.user != "root":
                raise ShellError("crontab: must be privileged to use -u")
            user = args[k + 1]
            args = args[:k] + args[k + 2:]
        if args == ["-l"]:
            text = self.crontabs.get(user)
            if not text:
                raise ShellError(f"no crontab for {user}")
            return Res(text if text.endswith("\n") else text + "\n")
        if args == ["-r"]:
            self.crontabs.pop(user, None)
            return None
        if args == ["-e"]:
            raise ShellError("crontab -e opens an editor; here, write the lines to a file and install it with "
                             "crontab FILE (or: echo '...' | crontab -)")
        if len(args) == 1:
            if args[0] == "-":
                text = self.stdin.read_all() if self.stdin else ""
            else:
                text = self._read(args[0], "crontab")
            for k, line in enumerate(text.splitlines(), 1):
                if line.strip() and not line.strip().startswith("#") and not cron_valid(line):
                    raise ShellError(f'"-":{k}: bad minute\nerrors in crontab file, can\'t install.')
            self.crontabs[user] = text
            return None
        raise ShellError("usage: crontab [-u user] { -l | -r | -e | file }")


CRON_RANGES = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]
CRON_NAMES = {3: ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"],
              4: ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]}
CRON_MACROS = {"@hourly": "0 * * * *", "@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@weekly": "0 0 * * 0",
               "@monthly": "0 0 1 * *", "@yearly": "0 0 1 1 *", "@annually": "0 0 1 1 *"}


def cron_field(text: str, idx: int) -> frozenset[int] | None:
    lo, hi = CRON_RANGES[idx]
    out = set()
    for part in text.lower().split(","):
        step = 1
        if "/" in part:
            part, _, s = part.partition("/")
            if not s.isdigit() or int(s) == 0:
                return None
            step = int(s)
        if part == "*":
            a, b = lo, hi
        elif "-" in part:
            x, _, y = part.partition("-")
            a, b = _cron_val(x, idx), _cron_val(y, idx)
        else:
            a = _cron_val(part, idx)
            b = hi if step > 1 and a is not None else a
        if a is None or b is None or not (lo <= a <= hi and lo <= b <= hi) or a > b:
            return None
        out.update(range(a, b + 1, step))
    if idx == 4 and 7 in out:  # 0 and 7 are both Sunday
        out.discard(7)
        out.add(0)
    return frozenset(out)


def _cron_val(s: str, idx: int) -> int | None:
    if s.isdigit():
        return int(s)
    names = CRON_NAMES.get(idx)
    if names and s[:3] in names:
        return names.index(s[:3]) + (1 if idx == 3 else 0)
    return None


def cron_parse(line: str) -> tuple[tuple, str] | None:
    """'30 2 * * 1-5 /bin/backup' -> ((sets for each field), command), or None if it's not valid."""
    parts = line.split()
    if parts and parts[0] in CRON_MACROS:
        parts = CRON_MACROS[parts[0]].split() + parts[1:]
    if len(parts) < 6:
        return None
    sets = tuple(cron_field(p, k) for k, p in enumerate(parts[:5]))
    if any(s is None for s in sets):
        return None
    return sets, " ".join(parts[5:])


def cron_valid(line: str) -> bool:
    return cron_parse(line) is not None


def cron_same(a: str, b: str) -> bool:
    """Do two schedules (just the 5 time fields) fire at the same times?"""
    pa, pb = cron_parse(a + " x"), cron_parse(b + " x")
    return pa is not None and pb is not None and pa[0] == pb[0]
