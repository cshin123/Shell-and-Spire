"""A simulated Linux shell: an in-memory filesystem plus a small bash.

It supports the commands the Rootlands teaches: files and permissions, pipes
and redirection, the text tools (grep, find, sort, sed, awk...), processes and
jobs, scripts (variables, if, loops, functions), services, logs and packages.

Challenges set up a filesystem, run what the player typed, then check the
*resulting state* (files, permissions, processes, services) or the *output*.
Checking results instead of exact text means any correct command is accepted.
"""
from __future__ import annotations

import fnmatch
import posixpath
import re

from .shellcore import (ExitShell, FileSink, InStream, LoopControl, Node, NullSink, Res, ReturnFunc,  # noqa: F401
                        ShellError, Sink, TooLong, mode_string, parse_octal)
from .shellparse import (AndOr, For, FuncDef, Group, If, ParseError, Pipeline, Seq, Simple, While, Word,
                         parse)
from .shellsys import SysMixin
from .gitsim import GitMixin, check_git, setup_repo
from .dockersim import DockerMixin, check_docker, setup_docker
from .kubesim import KubeMixin, check_kube, setup_kube
from .tfsim import TerraformMixin, check_tf, setup_tf
from .shellmake import MakeMixin
from .shellnet import NetMixin, NET_MAN
from .shellstore import StoreMixin, KernMixin, STORE_MAN, setup_m5, check_m5
from .shelltools import TextMixin

# Commands that never change the filesystem. In state-checked challenges they
# count as free "peeks" rather than answers.
READ_ONLY = {"ls", "pwd", "cat", "head", "tail", "less", "more", "man", "whoami", "id", "hostname", "echo",
             "help", "clear", "file", "stat", "grep", "wc", "sort", "uniq", "cut", "tr", "ps", "top", "htop",
             "pgrep", "jobs", "env", "printenv", "type", "which", "journalctl", "date", "seq", "test", "[",
             "awk", "pstree", "crontab", "dpkg", "apt-cache", "uptime", "basename", "dirname", "printf",
             "ss", "netstat", "ping", "traceroute", "dig", "host", "nslookup", "getent", "lsblk", "blkid", "df", "du",
             "findmnt", "readlink", "lsof", "vmstat", "iostat", "free", "dmesg", "lsns", "getenforce", "sestatus",
             "aa-status", "strace"}

STEP_LIMIT = 20000


def apply_symbolic(mode: int, spec: str) -> int:
    """Apply a symbolic chmod spec like 'u+x', 'go-w', 'a=r', 'u+rw,o-r' to a mode."""
    for clause in spec.split(","):
        i = 0
        who = ""
        while i < len(clause) and clause[i] in "ugoa":
            who += clause[i]
            i += 1
        if i >= len(clause) or clause[i] not in "+-=":
            raise ValueError(spec)
        op = clause[i]
        perms = clause[i + 1:]
        if any(c not in "rwxst" for c in perms):
            raise ValueError(spec)
        if not who or "a" in who:
            who = "ugo"
        bits = (4 if "r" in perms else 0) | (2 if "w" in perms else 0) | (1 if "x" in perms else 0)
        for w in who:
            shift = {"u": 6, "g": 3, "o": 0}[w]
            if op == "+":
                mode |= bits << shift
            elif op == "-":
                mode &= ~(bits << shift)
            else:
                mode = (mode & ~(7 << shift)) | (bits << shift)
        special = 0
        if "s" in perms:
            special |= (0o4000 if "u" in who else 0) | (0o2000 if "g" in who else 0)
        if "t" in perms:
            special |= 0o1000
        if op == "+":
            mode |= special
        elif op == "-":
            mode &= ~special
    return mode


MAN_PAGES = {
    "ls": "ls [-a] [-l] [PATH...]\n  List directory contents.\n  -a  include hidden entries (names starting with .)\n  -l  long format: permissions, owner, group, size, name",
    "cd": "cd [DIR]\n  Change the working directory. With no DIR, go to your home (~). cd - goes back.",
    "pwd": "pwd\n  Print the full path of the working directory.",
    "mkdir": "mkdir [-p] DIR...\n  Create directories. -p creates missing parents and doesn't fail if DIR exists.",
    "touch": "touch FILE...\n  Create empty files (or update the time on existing ones).",
    "cp": "cp [-r] SRC... DEST\n  Copy files. -r copies directories recursively.",
    "mv": "mv SRC... DEST\n  Move or rename files and directories.",
    "rm": "rm [-r] [-f] PATH...\n  Remove files. -r removes directories and their contents. -f ignores missing files.",
    "rmdir": "rmdir DIR...\n  Remove EMPTY directories.",
    "cat": "cat [-n] FILE...\n  Print files' contents (or stdin). -n numbers the lines.",
    "head": "head [-n N] [FILE]\n  Print the first N lines (default 10).",
    "tail": "tail [-n N] [-n +K] [FILE]\n  Print the last N lines (default 10). -n +K starts at line K.",
    "less": "less FILE\n  Page through a file (here: prints it).",
    "chmod": "chmod MODE FILE...\n  Change permissions. MODE is octal (644) or symbolic (u+x, go-w, a=r).",
    "chown": "chown OWNER[:GROUP] FILE...\n  Change owner. Usually needs sudo.",
    "echo": "echo [-n] [-e] TEXT...\n  Print text. -n: no newline. -e: understand \\n and \\t.",
    "man": "man COMMAND\n  Show the manual page for COMMAND.",
    "whoami": "whoami\n  Print your user name.",
    "grep": "grep [-i -v -c -n -l -r -w -o -E -F -q] PATTERN [FILE...]\n  Print lines matching a regex.\n  -i ignore case  -v invert  -c count  -n line numbers  -l file names only\n  -r search folders  -w whole words  -o only the match  -E extended regex  -F fixed string",
    "find": "find [PATH...] [-name PAT] [-iname PAT] [-type f|d] [-size +10k] [-mtime +7]\n     [-user U] [-perm MODE] [-empty] [-maxdepth N] [-delete] [-exec CMD {} \\;]\n  Walk folders and print paths that match every test.",
    "sort": "sort [-n] [-r] [-u] [-k N] [-t SEP] [FILE]\n  Sort lines. -n numeric, -r reverse, -u unique, -k sort by field N, -t field separator.",
    "uniq": "uniq [-c] [-d] [-u] [FILE]\n  Collapse ADJACENT repeated lines (so sort first). -c counts, -d only repeats, -u only singles.",
    "wc": "wc [-l] [-w] [-c] [FILE...]\n  Count lines, words, bytes.",
    "cut": "cut -d SEP -f LIST [FILE]   or   cut -c LIST [FILE]\n  Print chosen fields (1,3 or 2-4) or characters.",
    "tr": "tr [-d] [-s] SET1 [SET2]\n  Translate characters from stdin: tr a-z A-Z. -d deletes SET1, -s squeezes repeats.",
    "sed": "sed [-n] [-i] [-E] 'SCRIPT' [FILE]\n  Stream editor. s/old/new/g substitutes, /re/d deletes, -n with p prints chosen lines.\n  -i edits the file in place.",
    "awk": "awk [-F SEP] 'PATTERN { ACTION }' [FILE]\n  Process fields: $1 $2 ... $NF, NR (line number), NF (field count).\n  e.g. awk -F: '{print $1}'   awk '$3 > 100 {print $1}'   awk '{s += $2} END {print s}'",
    "xargs": "xargs [-n N] [-I {}] COMMAND [ARGS]\n  Build command lines from stdin: find . -name '*.tmp' | xargs rm",
    "tee": "tee [-a] FILE...\n  Copy stdin to the files AND to stdout.",
    "ps": "ps [aux | -ef | -u USER | -p PID]\n  List processes. aux: every process with %CPU, %MEM and STAT.",
    "kill": "kill [-SIGNAL] PID... | %JOB\n  Send a signal (default TERM, 15). -9/-KILL cannot be ignored. -l lists signals.",
    "pkill": "pkill [-SIGNAL] NAME\n  Signal processes by name.",
    "pgrep": "pgrep [-l] NAME\n  Print the PIDs of processes whose name matches.",
    "jobs": "jobs\n  List this shell's background jobs.",
    "fg": "fg [%N]\n  Bring a job to the foreground.",
    "bg": "bg [%N]\n  Resume a stopped job in the background.",
    "top": "top\n  Show processes sorted by CPU use (here: one snapshot).",
    "export": "export NAME=VALUE\n  Set a variable AND pass it to programs this shell starts.",
    "env": "env\n  Print the environment (exported variables).",
    "test": "test EXPR   or   [ EXPR ]\n  -f file, -d dir, -e exists, -r/-w/-x, -z empty, -n non-empty,\n  = != (strings), -eq -ne -lt -le -gt -ge (numbers), ! not.",
    "systemctl": "systemctl status|start|stop|restart|reload|enable|disable|is-active|is-enabled|list-units [--failed] UNIT\n  Control systemd services. Changes need sudo. enable --now enables and starts.",
    "journalctl": "journalctl [-u UNIT] [-p err] [-n N] [-r] [-b]\n  Read the systemd journal. -u one unit, -p priority and worse, -n last N lines, -r newest first.",
    "apt": "apt install|remove|purge|update|search|show|list --installed PACKAGE\n  Manage packages (Debian/Ubuntu). Changes need sudo.",
    "dnf": "dnf install|remove|search|info|list installed PACKAGE\n  Manage packages (Fedora/RHEL). Changes need sudo.",
    "crontab": "crontab -l | -r | FILE | -\n  Show, remove or install your crontab. A line: MIN HOUR DAY MONTH WEEKDAY COMMAND",
    "nohup": "nohup COMMAND &\n  Run a command that keeps going after you log out (ignores HUP).",
    "printf": "printf FORMAT [ARGS]\n  Formatted print: %s string, %d number, \\n newline.",
}

MAN_PAGES.update(NET_MAN)
MAN_PAGES.update(STORE_MAN)

SIGNALS = {"HUP": 1, "INT": 2, "QUIT": 3, "KILL": 9, "USR1": 10, "TERM": 15, "CONT": 18, "STOP": 19, "TSTP": 20}
SPECIAL_NAMES = {"[": "cmd_test_bracket", "[[": "cmd_dbracket", ".": "cmd_source", ":": "cmd_true"}


def _glob_escape(s: str) -> str:
    return "".join("[" + c + "]" if c in "*?[" else c for c in s)


class FileSystem(TextMixin, NetMixin, StoreMixin, KernMixin, SysMixin, GitMixin, DockerMixin, MakeMixin, KubeMixin,
                 TerraformMixin):
    def __init__(self, user: str = "hero", host: str = "rootholm"):
        self.user = user
        self.host = host
        self.home = f"/home/{user}"
        self.root = Node("/", True, 0o755, "root", "root")
        self.cwd = "/"
        for d in ["/bin", "/dev", "/etc", "/home", "/proc", "/root", "/tmp", "/usr", "/usr/bin", "/usr/local",
                  "/usr/local/bin", "/var", "/var/log"]:
            self._mkdir_raw(d, owner="root")
        self._mkdir_raw(self.home, owner=user)
        self._write_raw("/etc/hostname", host + "\n", owner="root")
        self._write_raw("/etc/passwd", "root:x:0:0:root:/root:/bin/bash\n"
                        f"{user}:x:1000:1000:{user}:/home/{user}:/bin/bash\n", owner="root")
        self._write_raw("/var/log/syslog", "boot: the Lattice stirs\n", owner="root")
        self._write_raw("/dev/null", "", owner="root", mode=0o666)
        self.get("/tmp").mode = 0o1777
        self.get("/root").mode = 0o700
        self.cwd = self.home
        # the shell's own state
        self.vars: dict[str, str] = {"HOME": self.home, "USER": user, "SHELL": "/bin/bash", "PWD": self.home,
                                     "PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"}
        self.exported: set[str] = set(self.vars)
        self.funcs: dict[str, Group] = {}
        self.params: list[str] = []
        self.script_name = "bash"
        self.in_script = False
        self.locals: list[dict] = []
        self.opts: set[str] = set()
        self.status = 0
        self.steps = 0
        self.lineno = 0
        self.cond_depth = 0
        self.last_bg = ""
        self.stdin: InStream | None = None
        self.out: Sink = Sink()
        self.err: Sink = self.out
        self.init_sys()
        self.init_git()
        self.init_docker()
        self.init_kube()
        self.init_tf()
        self.init_net()
        self.init_store()
        self.init_kern()

    # ----- paths -----
    def abspath(self, path: str) -> str:
        if path == "~" or path.startswith("~/"):
            path = self.home + path[1:]
        if not path.startswith("/"):
            path = posixpath.join(self.cwd, path)
        path = posixpath.normpath(path)
        while path.startswith("//"):
            path = path[1:]
        return path

    def get(self, path: str, follow: bool = True, _depth: int = 0) -> Node | None:
        """The node at path, following symbolic links (the last one too, unless follow=False)."""
        path = self.abspath(path)
        if _depth == 0 and (path == "/proc" or path.startswith("/proc/")) and hasattr(self, "refresh_proc"):
            self.refresh_proc()
        if _depth > 8:
            return None  # a loop of links
        node = self.root
        parts = [p for p in path.split("/") if p]
        here = "/"
        for i, part in enumerate(parts):
            if not node.is_dir or part not in node.children:
                return None
            node = node.children[part]
            last = i == len(parts) - 1
            if node.target and (follow or not last):
                dest = node.target if node.target.startswith("/") else posixpath.join(here, node.target)
                rest = "/".join(parts[i + 1:])
                return self.get(posixpath.join(dest, rest) if rest else dest, follow, _depth + 1)
            here = posixpath.join(here, part)
        return node

    def lget(self, path: str) -> Node | None:
        """Like get, but a link at the end of the path is returned itself (for rm, ls -l, readlink)."""
        return self.get(path, follow=False)

    def inode(self, node: Node) -> int:
        if not hasattr(self, "_inodes"):
            self._inodes = {}
        return self._inodes.setdefault(id(node), 131073 + 8 * len(self._inodes))

    def nlink(self, node: Node) -> int:
        """How many names point at this node (hard links share the node itself)."""
        if node.is_dir:
            return 2 + sum(1 for c in node.children.values() if c.is_dir and not c.target)
        return max(self._refs(node), 1)

    def _refs(self, node: Node) -> int:
        count, stack = 0, [self.root]
        while stack:
            d = stack.pop()
            for c in d.children.values():
                if c is node:
                    count += 1
                if c.is_dir and not c.target:
                    stack.append(c)
        return count

    def _parent(self, path: str) -> tuple[Node | None, str]:
        path = self.abspath(path)
        return self.get(posixpath.dirname(path) or "/"), posixpath.basename(path)

    def display_cwd(self) -> str:
        if self.cwd == self.home:
            return "~"
        if self.cwd.startswith(self.home + "/"):
            return "~" + self.cwd[len(self.home):]
        return self.cwd

    # ----- permissions -----
    def can(self, node: Node, perm: str) -> bool:
        if self.user == "root":
            return True
        bit = {"r": 4, "w": 2, "x": 1}[perm]
        if node.owner == self.user:
            shift = 6
        elif node.group == self.user:
            shift = 3
        else:
            shift = 0
        return bool((node.mode >> shift) & bit)

    # ----- raw setup helpers (used by challenge setup; skip permission checks) -----
    def _mkdir_raw(self, path: str, owner: str | None = None, mode: int = 0o755) -> Node:
        node = self.root
        for part in [p for p in self.abspath(path).split("/") if p]:
            if part not in node.children:
                node.children[part] = Node(part, True, mode, owner or self.user, owner or self.user)
            node = node.children[part]
        return node

    def _write_raw(self, path: str, content: str, owner: str | None = None, mode: int = 0o644) -> Node:
        path = self.abspath(path)
        parent = self._mkdir_raw(posixpath.dirname(path), owner=owner)
        name = posixpath.basename(path)
        node = Node(name, False, mode, owner or self.user, owner or self.user, content)
        parent.children[name] = node
        return node

    # ================================================================ running
    def run(self, line: str) -> tuple[str, bool]:
        """Run a command line (or a whole script). Returns (what the terminal shows, success)."""
        term = Sink()
        self.term_sink = term
        self.stdin, self.out, self.err = None, term, term
        self.steps = 0
        try:
            tree = parse(line)
        except ParseError as e:
            return f"bash: {e}", False
        try:
            status = self.exec_seq(tree)
        except ExitShell as e:
            status = e.code
        except (ReturnFunc, LoopControl):
            status = 0
        except TooLong:
            term.write("\n(The spell ran too long and was stopped: is there a loop that never ends?)\n")
            status = 1
        self.status = status
        return term.text().rstrip("\n"), status == 0

    def capture(self, src: str, stdin: str | None = None) -> tuple[str, str, int]:
        """Run src with separate stdout and stderr (for tests and script checks)."""
        out, err = Sink(), Sink()
        self.stdin = InStream(stdin) if stdin is not None else None
        self.out, self.err = out, err
        self.steps = 0
        try:
            status = self.exec_seq(parse(src))
        except ParseError as e:
            err.write(f"bash: {e}\n")
            status = 2
        except ExitShell as e:
            status = e.code
        except TooLong:
            err.write("(stopped: ran too long)\n")
            status = 1
        return out.text(), err.text(), status

    def exec_seq(self, seq: Seq) -> int:
        status = self.status
        for andor, bg in seq.items:
            if bg:
                status = self.spawn_job(andor)
            else:
                status = self.exec_andor(andor)
            self.status = status
        return status

    def exec_andor(self, node: AndOr) -> int:
        s = self.exec_pipeline(node.first, cond=bool(node.rest))
        for k, (op, pl) in enumerate(node.rest):
            if (op == "&&") == (s == 0):
                s = self.exec_pipeline(pl, cond=k < len(node.rest) - 1)
        return s

    def exec_pipeline(self, pl: Pipeline, cond: bool = False) -> int:
        if cond or pl.negate:
            self.cond_depth += 1
        try:
            if len(pl.cmds) == 1:
                s = self.exec_cmd(pl.cmds[0])
            else:
                saved_in, saved_out = self.stdin, self.out
                data = saved_in
                statuses = []
                try:
                    for k, c in enumerate(pl.cmds):
                        last = k == len(pl.cmds) - 1
                        buf = saved_out if last else Sink()
                        self.stdin, self.out = data, buf
                        statuses.append(self.exec_cmd(c))
                        if not last:
                            data = InStream(buf.text())
                finally:
                    self.stdin, self.out = saved_in, saved_out
                s = statuses[-1]
                if "pipefail" in self.opts:
                    s = next((x for x in reversed(statuses) if x), 0)
        finally:
            if cond or pl.negate:
                self.cond_depth -= 1
        if pl.negate:
            s = 0 if s else 1
        self.status = s
        if s and "e" in self.opts and not self.cond_depth and not cond and not pl.negate:
            raise ExitShell(s)
        return s

    def _tick(self):
        self.steps += 1
        if self.steps > STEP_LIMIT:
            raise TooLong()

    def exec_cmd(self, c) -> int:
        if isinstance(c, Simple):
            return self.exec_simple(c)
        if isinstance(c, FuncDef):
            self.funcs[c.name] = c.body
            return 0
        return self.with_redirs(c.redirs, lambda: self._exec_compound(c))

    def _exec_compound(self, c) -> int:
        if isinstance(c, Group):
            return self.exec_seq(c.body)
        if isinstance(c, If):
            for cond, body in c.clauses:
                self.cond_depth += 1
                try:
                    s = self.exec_seq(cond)
                finally:
                    self.cond_depth -= 1
                if s == 0:
                    return self.exec_seq(body)
            return self.exec_seq(c.orelse) if c.orelse else 0
        if isinstance(c, For):
            items = self.params[:] if c.words is None else [x for w in c.words for x in self.expand(w)]
            s = 0
            for it in items:
                self._tick()
                self.setvar(c.var, it)
                try:
                    s = self.exec_seq(c.body)
                except LoopControl as lc:
                    if lc.n > 1:
                        raise LoopControl(lc.kind, lc.n - 1)
                    if lc.kind == "break":
                        break
            return s
        if isinstance(c, While):
            s = 0
            while True:
                self._tick()
                self.cond_depth += 1
                try:
                    cs = self.exec_seq(c.cond)
                finally:
                    self.cond_depth -= 1
                if (cs == 0) == c.until:
                    return s
                try:
                    s = self.exec_seq(c.body)
                except LoopControl as lc:
                    if lc.n > 1:
                        raise LoopControl(lc.kind, lc.n - 1)
                    if lc.kind == "break":
                        return 0
        raise ShellError("unsupported command")

    # ----- redirection -----
    def open_redirs(self, redirs) -> list[FileSink]:
        """Point stdin/stdout/stderr where the redirections say. Returns file sinks to flush afterwards."""
        files = []
        for op, w in redirs:
            if op == "2>&1":
                self.err = self.out
                continue
            if op in (">&2", "1>&2"):
                self.out = self.err
                continue
            target = self.expand(w, split=False)
            if op == "<<<":
                self.stdin = InStream(target + "\n")
                continue
            if op == "<":
                node = self.get(target)
                if node is None:
                    raise ShellError(f"bash: {target}: No such file or directory")
                if node.is_dir:
                    raise ShellError(f"bash: {target}: Is a directory")
                if not self.can(node, "r"):
                    raise ShellError(f"bash: {target}: Permission denied")
                self.stdin = InStream(node.content)
                continue
            append = op.endswith(">>")
            if self.abspath(target) == "/dev/null":
                sink: Sink = NullSink()
            else:
                node = self.get(target)
                if node is not None and node.is_dir:
                    raise ShellError(f"bash: {target}: Is a directory")
                if node is not None:
                    if not self.can(node, "w"):
                        raise ShellError(f"bash: {target}: Permission denied")
                    if not append:
                        node.content = ""
                else:
                    parent, name = self._parent(target)
                    if parent is None or not parent.is_dir:
                        raise ShellError(f"bash: {target}: No such file or directory")
                    if not self.can(parent, "w"):
                        raise ShellError(f"bash: {target}: Permission denied")
                    node = Node(name, False, 0o644, self.user, self.user, "")
                    parent.children[name] = node
                sink = FileSink(node)
                files.append(sink)
            if op in ("&>",):
                self.out = self.err = sink
            elif op.startswith("2"):
                self.err = sink
            else:
                self.out = sink
        return files

    def with_redirs(self, redirs, fn) -> int:
        if not redirs:
            return fn()
        saved = (self.stdin, self.out, self.err)
        files: list[FileSink] = []
        try:
            try:
                files = self.open_redirs(redirs)
            except ShellError as e:
                saved[2].write(str(e) + "\n")
                return 1
            return fn()
        finally:
            for f in files:
                f.flush()
            self.stdin, self.out, self.err = saved

    # ----- simple commands -----
    def exec_simple(self, c: Simple) -> int:
        self._tick()
        self.lineno = c.line
        self.sub_status = 0
        try:
            argv = [x for w in c.words for x in self.expand(w)]
            values = [(n, self.expand(w, split=False)) for n, w in c.assigns]
        except ShellError as e:
            self.err.write(self._where() + str(e) + "\n")
            if self.in_script and "u" in self.opts:
                raise ExitShell(1)
            return 1
        if not argv:
            for n, v in values:
                self.setvar(n, v)
            return self.with_redirs(c.redirs, lambda: self.sub_status)
        saved_vars = {}
        for n, v in values:  # VAR=x cmd: only for this command
            saved_vars[n] = (self.vars.get(n), n in self.exported)
            self.vars[n] = v
            self.exported.add(n)
        try:
            return self.with_redirs(c.redirs, lambda: self.run_argv(argv))
        finally:
            for n, (old, exp) in saved_vars.items():
                if old is None:
                    self.vars.pop(n, None)
                else:
                    self.vars[n] = old
                if not exp:
                    self.exported.discard(n)

    def _where(self) -> str:
        return f"{self.script_name}: line {self.lineno}: " if self.in_script else "bash: "

    def run_argv(self, argv: list[str]) -> int:
        name = argv[0]
        if name in self.funcs:
            return self.call_function(name, argv[1:])
        prog = self.program_for(name)
        if prog is not None:
            return self._call(lambda a: self.run_program(prog, a), argv[1:])
        if "/" in name:
            return self.run_script(name, argv[1:], need_x=True)
        if name in ("bash", "sh") and len(argv) > 1:
            if argv[1] == "-c" and len(argv) > 2:
                return self.run_source(argv[2], argv[3:], "bash")
            if not argv[1].startswith("-"):
                return self.run_script(argv[1], argv[2:], need_x=False)
        attr = SPECIAL_NAMES.get(name) or "cmd_" + name.replace("-", "_")
        handler = getattr(self, attr, None) if re.fullmatch(r"[\w.\[:-]+", name) else None
        if handler is not None:
            args = argv[1:]
            if "--help" in args and name in MAN_PAGES:
                self.out.write("Usage: " + MAN_PAGES[name] + "\n")
                return 0
            return self._call(handler, args)
        for d in self.vars.get("PATH", "").split(":"):
            node = self.get(posixpath.join(d or ".", name)) if d else None
            if node is not None and not node.is_dir and node.content:
                return self.run_script(posixpath.join(d, name), argv[1:], need_x=True)
        self.err.write(f"{self._where()}{name}: command not found\n")
        return 127

    def _call(self, handler, args) -> int:
        try:
            r = handler(args)
        except ShellError as e:
            msg = str(e)
            if msg:
                self.err.write(msg + "\n")
            return e.code
        if r is None:
            return 0
        if isinstance(r, Res):
            self.out.write(r.text)
            return r.status
        if r:
            self.out.write(r if r.endswith("\n") else r + "\n")
        return 0

    def _dispatch(self, argv: list[str]) -> str:
        """Run one command and return its stdout (used by xargs and find -exec)."""
        saved = self.out
        buf = Sink()
        self.out = buf
        try:
            status = self.run_argv(argv)
        finally:
            self.out = saved
        if status:
            raise ShellError("", status)
        return buf.text()

    def call_function(self, name: str, args: list[str]) -> int:
        saved = self.params
        self.params = args
        self.locals.append({})
        try:
            return self.exec_seq(self.funcs[name].body)
        except ReturnFunc as r:
            return r.code
        finally:
            for k, v in self.locals.pop().items():
                if v is None:
                    self.vars.pop(k, None)
                else:
                    self.vars[k] = v
            self.params = saved

    def run_source(self, src: str, args: list[str], name: str) -> int:
        """Run a script's text in a child shell: it sees only exported variables, and its cd doesn't leak."""
        try:
            tree = parse(src)
        except ParseError as e:
            self.err.write(f"{name}: line {e.line}: {e}\n")
            return 2
        saved = (self.vars, self.exported, self.funcs, self.params, self.script_name, self.in_script, self.opts,
                 self.cwd, self.locals, self.lineno, self.cond_depth)
        self.vars = {k: v for k, v in self.vars.items() if k in self.exported}
        self.exported = set(self.exported)
        self.funcs, self.params, self.script_name, self.in_script = {}, list(args), name, True
        self.opts, self.locals, self.cond_depth = set(), [], 0
        try:
            return self.exec_seq(tree)
        except ExitShell as e:
            return e.code
        except (ReturnFunc, LoopControl):
            return self.status
        finally:
            (self.vars, self.exported, self.funcs, self.params, self.script_name, self.in_script, self.opts,
             self.cwd, self.locals, self.lineno, self.cond_depth) = saved

    def run_script(self, path: str, args: list[str], need_x: bool) -> int:
        node = self.get(path)
        if node is None:
            self.err.write(f"bash: {path}: No such file or directory\n")
            return 127
        if node.is_dir:
            self.err.write(f"bash: {path}: Is a directory\n")
            return 126
        if not self.can(node, "r") or (need_x and not self.can(node, "x")):
            self.err.write(f"bash: {path}: Permission denied\n")
            return 126
        return self.run_source(node.content, args, path)

    def spawn_job(self, andor: AndOr) -> int:
        """`cmd &`: the command becomes a background job (here it waits, as if it had long work to do)."""
        words = []
        nohup = False
        c = andor.first.cmds[0]
        if isinstance(c, Simple):
            try:
                words = [x for w in c.words for x in self.expand(w)]
            except ShellError as e:
                self.err.write(f"bash: {e}\n")
                return 1
        if words and words[0] == "nohup":
            nohup = True
            words = words[1:]
            node = self.get("nohup.out")
            if node is None:
                parent, _ = self._parent("nohup.out")
                if parent is not None and self.can(parent, "w"):
                    parent.children["nohup.out"] = Node("nohup.out", False, 0o600, self.user, self.user, "")
            self.err.write("nohup: ignoring input and appending output to 'nohup.out'\n")
        if words and words[0] not in ("sleep", "yes") and "/" not in words[0] and not self._which(words[0]) \
                and words[0] not in self.funcs:
            self.err.write(f"bash: {words[0]}: command not found\n")
            return 127
        job = self.add_job(" ".join(words) or "(job)", nohup=nohup)
        self.last_bg = str(job.pid)
        self.err.write(f"[{job.job}] {job.pid}\n")
        return 0

    # ================================================================ expansion
    def getvar(self, name: str) -> str | None:
        if name.isdigit():
            k = int(name)
            if k == 0:
                return self.script_name
            return self.params[k - 1] if k <= len(self.params) else None
        return {"?": str(self.status), "#": str(len(self.params)), "@": " ".join(self.params),
                "*": " ".join(self.params), "$": str(self.shell_pid), "!": self.last_bg,
                "RANDOM": "4", "LINENO": str(self.lineno)}.get(name, self.vars.get(name))

    def setvar(self, name: str, value: str):
        self.vars[name] = value

    def _var_or_fail(self, name: str) -> str:
        v = self.getvar(name)
        if v is None:
            if "u" in self.opts:
                raise ShellError(f"{name}: unbound variable")
            return ""
        return v

    def _expand_dollar(self, s: str, i: int) -> tuple[list, int]:
        """s[i] == '$'. Returns ([("exp", text) | ("argsep",)], index after)."""
        if s.startswith("$((", i):
            depth, j = 0, i + 1
            while j < len(s):
                if s[j] == "(":
                    depth += 1
                elif s[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            return [("exp", str(self.arith(s[i + 3:j - 1])))], j + 1
        if s.startswith("$(", i):
            depth, j = 0, i + 1
            while j < len(s):
                if s[j] == "(":
                    depth += 1
                elif s[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            return [("exp", self.command_sub(s[i + 2:j]))], j + 1
        if s.startswith("${", i):
            k = s.find("}", i)
            return [("exp", self._brace(s[i + 2:k]))], k + 1
        j = i + 1
        if j < len(s) and (s[j] in "?#$!*@" or s[j].isdigit()):
            return [("exp", self._var_or_fail(s[j]))] if s[j] != "@" else [("args",)], j + 1
        while j < len(s) and (s[j].isalnum() or s[j] == "_"):
            j += 1
        if j == i + 1:
            return [("lit", "$")], j
        return [("exp", self._var_or_fail(s[i + 1:j]))], j

    def _brace(self, body: str) -> str:
        if body.startswith("#") and len(body) > 1:
            return str(len(self._var_or_fail(body[1:])))
        m = re.match(r"(\w+|[0-9@#?])(.*)$", body, re.S)
        if not m:
            raise ShellError(f"${{{body}}}: bad substitution")
        name, rest = m.groups()
        val = self.getvar(name)
        if rest.startswith(":-"):
            return val if val else rest[2:]
        if rest.startswith(":="):
            if not val:
                self.setvar(name, rest[2:])
                return rest[2:]
            return val
        if rest.startswith(":+"):
            return rest[2:] if val else ""
        if val is None:
            val = self._var_or_fail(name)
        for op in ("%%", "%", "##", "#"):
            if rest.startswith(op):
                pat = rest[len(op):]
                rng = range(len(val) + 1)
                if op[0] == "%":
                    cuts = [k for k in rng if fnmatch.fnmatchcase(val[k:], pat)]
                    if cuts:
                        k = min(cuts) if op == "%%" else max(cuts)
                        return val[:k]
                    return val
                cuts = [k for k in rng if fnmatch.fnmatchcase(val[:k], pat)]
                if cuts:
                    k = max(cuts) if op == "##" else min(cuts)
                    return val[k:]
                return val
        if rest.startswith("/"):
            pat, _, rep = rest[1:].partition("/")
            return val.replace(pat, rep, 1) if not pat.startswith("/") else val.replace(pat[1:], rep)
        if rest:
            raise ShellError(f"${{{body}}}: bad substitution")
        return val

    def _expand_text(self, s: str, dq: bool) -> list:
        items: list = []
        i = 0
        lit: list[str] = []
        while i < len(s):
            c = s[i]
            if dq and c == "\\" and i + 1 < len(s) and s[i + 1] in '"\\$`':
                lit.append(s[i + 1])
                i += 2
                continue
            if c == "$":
                if lit:
                    items.append(("lit", "".join(lit)))
                    lit = []
                got, i = self._expand_dollar(s, i)
                items += got
                continue
            lit.append(c)
            i += 1
        if lit:
            items.append(("lit", "".join(lit)))
        return items

    def expand(self, w: Word, split: bool = True):
        """Expand a word: variables, $(...), $((...)), ~, then (unquoted) word splitting and globs.
        Returns a list of fields, or one string when split is False."""
        fields: list = []
        cur: list = [[], False]  # chunks of (text, quoted), and "is a real field even if empty"

        def push(t, quoted, real=True):
            cur[0].append((t, quoted))
            if real:
                cur[1] = True

        def boundary():
            nonlocal cur
            if cur[0] or cur[1]:
                fields.append(cur)
            cur = [[], False]

        for idx, (text, kind) in enumerate(w.segs):
            if kind == "s":
                push(text, True)
                continue
            if kind == "u" and idx == 0 and (text == "~" or text.startswith("~/")):
                text = self.home + text[1:]
            items = self._expand_text(text, kind == "d")
            if kind == "d" and not items:
                push("", True)
            for it in items:
                if it[0] == "args":
                    if kind == "d":
                        for k, a in enumerate(self.params):
                            if k:
                                boundary()
                            push(a, True)
                    elif split:
                        for a in self.params:
                            for p in a.split():
                                boundary()
                                push(p, True)
                    else:
                        push(" ".join(self.params), True)
                    continue
                kind_i, t = it
                if kind == "d":
                    push(t, True)
                elif kind_i == "lit":
                    push(t, False)
                elif not split:
                    push(t, True)
                else:
                    if t[:1].isspace():
                        boundary()
                    parts = t.split()
                    for k, p in enumerate(parts):
                        if k:
                            boundary()
                        push(p, True, real=True)
                    if t[-1:].isspace() and parts:
                        boundary()
        boundary()
        if not split:
            return "".join(t for f in fields for t, _ in f[0])
        out: list[str] = []
        for chunks, _ in fields:
            textv = "".join(t for t, _ in chunks)
            if any(not q and any(ch in t for ch in "*?[") for t, q in chunks):
                pat = "".join(t if not q else _glob_escape(t) for t, q in chunks)
                matches = self.glob(pat)
                if matches:
                    out.extend(matches)
                    continue
            out.append(textv)
        return out

    def glob(self, pattern: str) -> list[str]:
        absolute = pattern.startswith("/")
        parts = [p for p in pattern.split("/") if p]
        results = [("/" if absolute else "", self.root if absolute else self.get(self.cwd))]
        for k, part in enumerate(parts):
            nxt = []
            for prefix, node in results:
                if node is None or not node.is_dir:
                    continue
                if any(ch in part for ch in "*?["):
                    names = sorted(n for n in node.children if fnmatch.fnmatchcase(n, part)
                                   and (part.startswith(".") or not n.startswith(".")))
                else:
                    names = [part] if part in node.children or part in (".", "..") else []
                for n in names:
                    child = node.children.get(n) or (self.get(posixpath.join(prefix or self.cwd, n)))
                    nxt.append((posixpath.join(prefix, n) if prefix else n, child))
            results = nxt
        return [p for p, _ in results]

    def command_sub(self, src: str) -> str:
        saved_out = self.out
        buf = Sink()
        self.out = buf
        try:
            try:
                self.status = self.exec_seq(parse(src))
            except ParseError as e:
                self.err.write(f"bash: {e}\n")
                self.status = 2
            except ExitShell as e:
                self.status = e.code
        finally:
            self.out = saved_out
        self.sub_status = self.status
        return buf.text().rstrip("\n")

    def arith(self, expr: str) -> int:
        """$(( ... )): integer arithmetic with variables."""
        expr = self.expand(Word([(expr, "d")]), split=False)

        def var(m):
            v = self.vars.get(m.group(0), "0") or "0"
            try:
                return str(int(v))
            except ValueError:
                return "0"
        py = re.sub(r"[A-Za-z_]\w*", var, expr)
        py = py.replace("&&", " and ").replace("||", " or ")
        py = re.sub(r"!(?!=)", " not ", py)
        if not re.fullmatch(r"[\d\s+\-*/%()<>=!andortn]*", py):
            raise ShellError(f"{expr}: syntax error in expression")
        py = re.sub(r"(?<![/])/(?!/)", "//", py)
        try:
            v = eval(py, {"__builtins__": {}}, {})  # noqa: S307 - only digits and operators reach here
        except ZeroDivisionError:
            raise ShellError("division by 0")
        except Exception:
            raise ShellError(f"{expr}: syntax error in expression")
        return int(v)

    # ================================================================ builtins
    def cmd_sudo(self, args):
        while args and args[0].startswith("-") and args[0] not in ("-i", "-s"):
            args = args[1:]
        if not args or args[0] in ("-i", "-s", "su"):
            raise ShellError("sudo: here, put sudo in front of each command that needs root (sudo CMD)")
        prev = self.user
        self.user = "root"
        try:
            return Res("", self.run_argv(args))
        finally:
            self.user = prev

    def cmd_true(self, args):
        return None

    def cmd_false(self, args):
        return Res("", 1)

    def cmd_exit(self, args):
        raise ExitShell(int(args[0]) if args and args[0].lstrip("-").isdigit() else self.status)

    def cmd_return(self, args):
        raise ReturnFunc(int(args[0]) if args and args[0].isdigit() else self.status)

    def cmd_break(self, args):
        raise LoopControl("break", int(args[0]) if args else 1)

    def cmd_continue(self, args):
        raise LoopControl("continue", int(args[0]) if args else 1)

    def cmd_shift(self, args):
        k = int(args[0]) if args else 1
        if k > len(self.params):
            return Res("", 1)
        self.params = self.params[k:]

    def cmd_local(self, args):
        if not self.locals:
            raise ShellError("local: can only be used in a function")
        for a in args:
            name, eq, val = a.partition("=")
            if name not in self.locals[-1]:
                self.locals[-1][name] = self.vars.get(name)
            self.vars[name] = val if eq else self.vars.get(name, "")

    def cmd_export(self, args):
        if not args or args == ["-p"]:
            return "\n".join(f'declare -x {k}="{self.vars[k]}"' for k in sorted(self.exported) if k in self.vars)
        for a in args:
            name, eq, val = a.partition("=")
            if not name.isidentifier():
                raise ShellError(f"export: `{a}': not a valid identifier")
            if eq:
                self.vars[name] = val
            self.exported.add(name)

    def cmd_unset(self, args):
        for a in args:
            if a in ("-v", "-f"):
                continue
            self.vars.pop(a, None)
            self.exported.discard(a)
            self.funcs.pop(a, None)

    def cmd_set(self, args):
        if not args:
            return "\n".join(f"{k}={v}" for k, v in sorted(self.vars.items()))
        i = 0
        while i < len(args):
            a = args[i]
            if a in ("-o", "+o") and i + 1 < len(args):
                opt = {"errexit": "e", "nounset": "u", "pipefail": "pipefail", "xtrace": "x"}.get(args[i + 1])
                if opt:
                    (self.opts.add if a == "-o" else self.opts.discard)(opt)
                i += 2
                continue
            if a.startswith(("-", "+")):
                if "o" in a[1:] and i + 1 < len(args):  # set -euo pipefail
                    opt = {"errexit": "e", "nounset": "u", "pipefail": "pipefail", "xtrace": "x"}.get(args[i + 1])
                    if opt is None:
                        raise ShellError(f"set: {args[i + 1]}: invalid option name")
                    (self.opts.add if a[0] == "-" else self.opts.discard)(opt)
                    a = a.replace("o", "")
                    i += 1
                for ch in a[1:]:
                    if ch in "eux":
                        (self.opts.add if a[0] == "-" else self.opts.discard)(ch)
                    else:
                        raise ShellError(f"set: -{ch}: invalid option")
            else:
                self.params = args[i:]
                break
            i += 1

    def cmd_env(self, args):
        if args:
            assigns = [a for a in args if "=" in a and a.split("=")[0].isidentifier()]
            rest = args[len(assigns):]
            if rest:
                saved = dict(self.vars), set(self.exported)
                for a in assigns:
                    k, _, v = a.partition("=")
                    self.vars[k] = v
                    self.exported.add(k)
                try:
                    return Res("", self.run_argv(rest))
                finally:
                    self.vars, self.exported = saved
        return "\n".join(f"{k}={self.vars[k]}" for k in sorted(self.exported) if k in self.vars)

    def cmd_printenv(self, args):
        if args:
            vals = [self.vars[a] for a in args if a in self.exported and a in self.vars]
            return Res("".join(v + "\n" for v in vals), 0 if len(vals) == len(args) else 1)
        return self.cmd_env([])

    def cmd_source(self, args):
        if not args:
            raise ShellError("source: filename argument required", 2)
        node = self.get(args[0])
        if node is None or node.is_dir:
            raise ShellError(f"bash: {args[0]}: No such file or directory")
        if not self.can(node, "r"):
            raise ShellError(f"bash: {args[0]}: Permission denied")
        saved = self.params
        if len(args) > 1:
            self.params = args[1:]
        try:
            return Res("", self.exec_seq(parse(node.content)))
        except ParseError as e:
            raise ShellError(f"{args[0]}: line {e.line}: {e}", 2)
        finally:
            self.params = saved

    def cmd_read(self, args):
        flags, names = [], []
        prompt = ""
        i = 0
        while i < len(args):
            if args[i] == "-p" and i + 1 < len(args):
                prompt = args[i + 1]
                i += 2
                continue
            if args[i].startswith("-"):
                flags.append(args[i])
            else:
                names.append(args[i])
            i += 1
        if prompt:
            self.err.write(prompt)
        if self.stdin is None:
            raise ShellError("read: (here nobody is typing: give read its input with < FILE or a pipe)")
        line = self.stdin.readline()
        if line is None:
            return Res("", 1)
        names = names or ["REPLY"]
        parts = line.split(None, len(names) - 1) if len(names) > 1 else [line.strip()]
        for k, n in enumerate(names):
            self.vars[n] = parts[k] if k < len(parts) else ""

    def cmd_sleep(self, args):
        if not args:
            raise ShellError("sleep: missing operand")

    def cmd_seq(self, args):
        try:
            nums = [int(a) for a in args]
        except ValueError:
            raise ShellError(f"seq: invalid argument: '{args}'")
        if len(nums) == 1:
            a, step, b = 1, 1, nums[0]
        elif len(nums) == 2:
            a, step, b = nums[0], 1, nums[1]
        elif len(nums) == 3:
            a, step, b = nums
        else:
            raise ShellError("seq: missing operand")
        if step == 0:
            raise ShellError("seq: invalid Zero increment value: '0'")
        return "\n".join(str(x) for x in range(a, b + (1 if step > 0 else -1), step))

    def cmd_date(self, args):
        if args and args[0].startswith("+"):
            fmt = args[0][1:]
            return (fmt.replace("%Y", "2026").replace("%m", "12").replace("%d", "14").replace("%H", "09")
                    .replace("%M", "30").replace("%S", "00").replace("%F", "2026-12-14").replace("%T", "09:30:00"))
        return "Mon Dec 14 09:30:00 UTC 2026"

    def cmd_basename(self, args):
        if not args:
            raise ShellError("basename: missing operand")
        b = posixpath.basename(args[0].rstrip("/"))
        if len(args) > 1 and b.endswith(args[1]) and b != args[1]:
            b = b[:-len(args[1])]
        return b

    def cmd_dirname(self, args):
        if not args:
            raise ShellError("dirname: missing operand")
        return posixpath.dirname(args[0].rstrip("/")) or "."

    def cmd_type(self, args):
        out = []
        for a in args:
            if a in self.funcs:
                out.append(f"{a} is a function")
            elif a in ("cd", "echo", "export", "read", "set", "source", "exit", "test", "[", "pwd", "type"):
                out.append(f"{a} is a shell builtin")
            elif a in ("if", "then", "fi", "for", "while", "do", "done"):
                out.append(f"{a} is a shell keyword")
            elif self._which(a):
                out.append(f"{a} is {self._which(a)}")
            else:
                raise ShellError(f"bash: type: {a}: not found")
        return "\n".join(out)

    def _which(self, name: str) -> str | None:
        for d in self.vars.get("PATH", "").split(":"):
            node = self.get(posixpath.join(d, name)) if d else None
            if node is not None and not node.is_dir:
                return posixpath.join(d, name)
        if getattr(self, "cmd_" + name.replace("-", "_"), None):
            return f"/usr/bin/{name}"
        return None

    def cmd_which(self, args):
        found = [self._which(a) for a in args]
        return Res("".join(f + "\n" for f in found if f), 0 if all(found) else 1)

    def cmd_printf(self, args):
        if not args:
            raise ShellError("printf: usage: printf format [arguments]")
        fmt, rest = args[0], args[1:]
        fmt = fmt.replace("\\n", "\n").replace("\\t", "\t")
        specs = re.findall(r"%[-0-9.]*[sdif%]", fmt)
        n = len([s for s in specs if s != "%%"])
        out = []
        while True:
            chunk, used = self._printf_once(fmt, rest)
            out.append(chunk)
            rest = rest[used:]
            if not rest or not n:
                break
        return Res("".join(out))

    @staticmethod
    def _printf_once(fmt: str, args: list[str]) -> tuple[str, int]:
        used = 0

        def rep(m):
            nonlocal used
            spec = m.group(0)
            if spec == "%%":
                return "%"
            a = args[used] if used < len(args) else ""
            used += 1
            if spec[-1] in "di":
                try:
                    return (spec[:-1] + "d") % int(a or 0)
                except ValueError:
                    return "0"
            if spec[-1] == "f":
                try:
                    return spec % float(a or 0)
                except ValueError:
                    return "0"
            return spec % a
        return re.sub(r"%[-0-9.]*[sdif%]", rep, fmt), used

    # ----- test / [ / [[ -----
    def cmd_test(self, args):
        return Res("", self._test(list(args), double=False))

    def cmd_test_bracket(self, args):
        if not args or args[-1] != "]":
            raise ShellError("[: missing `]'", 2)
        return Res("", self._test(args[:-1], double=False))

    def cmd_dbracket(self, args):
        if not args or args[-1] != "]]":
            raise ShellError("syntax error: missing `]]'", 2)
        return Res("", self._test(args[:-1], double=True))

    def _test(self, a: list[str], double: bool) -> int:
        try:
            pos, ok = self._t_or(a, 0, double)
            if pos != len(a):
                raise ValueError("too many arguments")
            return 0 if ok else 1
        except ValueError as e:
            name = "[[" if double else "["
            raise ShellError(f"bash: {name}: {e}", 2)

    def _t_or(self, a, i, d):
        i, v = self._t_and(a, i, d)
        while i < len(a) and a[i] in (("-o", "||") if not d else ("||",)):
            i, w = self._t_and(a, i + 1, d)
            v = v or w
        return i, v

    def _t_and(self, a, i, d):
        i, v = self._t_not(a, i, d)
        while i < len(a) and a[i] in (("-a", "&&") if not d else ("&&",)):
            i, w = self._t_not(a, i + 1, d)
            v = v and w
        return i, v

    def _t_not(self, a, i, d):
        if i < len(a) and a[i] == "!":
            i, v = self._t_not(a, i + 1, d)
            return i, not v
        return self._t_prim(a, i, d)

    def _t_prim(self, a, i, d):
        if i >= len(a):
            raise ValueError("argument expected")
        if a[i] == "(":
            i, v = self._t_or(a, i + 1, d)
            if i >= len(a) or a[i] != ")":
                raise ValueError("`)' expected")
            return i + 1, v
        unary = {"-f", "-d", "-e", "-r", "-w", "-x", "-s", "-z", "-n", "-L", "-h"}
        binary = {"=", "==", "!=", "-eq", "-ne", "-lt", "-le", "-gt", "-ge", "=~", "<", ">", "-nt", "-ot"}
        if i + 1 < len(a) and a[i + 1] in binary and i + 2 < len(a):
            x, op, y = a[i], a[i + 1], a[i + 2]
            if op in ("=", "=="):
                return i + 3, fnmatch.fnmatchcase(x, y) if d else x == y
            if op == "!=":
                return i + 3, not fnmatch.fnmatchcase(x, y) if d else x != y
            if op == "=~":
                try:
                    return i + 3, re.search(y, x) is not None
                except re.error:
                    return i + 3, False
            if op in ("<", ">"):
                return i + 3, (x < y) if op == "<" else (x > y)
            if op in ("-nt", "-ot"):
                return i + 3, False
            try:
                xi, yi = int(x), int(y)
            except ValueError:
                bad = x if not x.lstrip("-").isdigit() else y
                raise ValueError(f"{bad}: integer expression expected")
            return i + 3, {"-eq": xi == yi, "-ne": xi != yi, "-lt": xi < yi, "-le": xi <= yi,
                           "-gt": xi > yi, "-ge": xi >= yi}[op]
        if a[i] in binary and a[i] not in ("<", ">"):
            raise ValueError(f"{a[i]}: unary operator expected")
        if a[i] in unary:
            if i + 1 >= len(a):
                if a[i] in ("-z", "-n"):
                    return i + 1, a[i] == "-n"  # [ -n ] is true: the classic missing-quotes trap
                raise ValueError(f"{a[i]}: unary operator expected")
            op, x = a[i], a[i + 1]
            if op == "-z":
                return i + 2, x == ""
            if op == "-n":
                return i + 2, x != ""
            node = self.get(x) if x else None
            v = {"-e": node is not None, "-f": node is not None and not node.is_dir,
                 "-d": node is not None and node.is_dir, "-s": node is not None and node.size > 0,
                 "-r": node is not None and self.can(node, "r"), "-w": node is not None and self.can(node, "w"),
                 "-x": node is not None and self.can(node, "x"), "-L": False, "-h": False}[op]
            return i + 2, v
        if i + 1 < len(a) and a[i + 1] not in (")", "-a", "-o", "&&", "||"):
            if a[i + 1] in binary:
                raise ValueError(f"{a[i + 1]}: unary operator expected")
            raise ValueError(f"{a[i]}: unary operator expected" if a[i].startswith("-") else "too many arguments")
        return i + 1, a[i] != ""

    @staticmethod
    def _flags(args: list[str], allowed: str, cmd: str) -> tuple[set[str], list[str]]:
        flags: set[str] = set()
        rest: list[str] = []
        for a in args:
            if a.startswith("-") and len(a) > 1 and not a[1:].isdigit():
                for ch in a[1:]:
                    if ch not in allowed:
                        raise ShellError(f"{cmd}: invalid option -- '{ch}'")
                    flags.add(ch)
            else:
                rest.append(a)
        return flags, rest

    def _need(self, path: str, cmd: str) -> Node:
        node = self.get(path)
        if node is None:
            raise ShellError(f"{cmd}: cannot access '{path}': No such file or directory")
        return node

    # ----- commands -----
    def cmd_pwd(self, args):
        return self.cwd

    def cmd_whoami(self, args):
        return self.user

    def cmd_id(self, args):
        return f"uid=1000({self.user}) gid=1000({self.user}) groups=1000({self.user})"

    def cmd_hostname(self, args):
        return self.host

    def cmd_clear(self, args):
        return ""

    def cmd_echo(self, args):
        newline, escapes = True, False
        while args and args[0] in ("-n", "-e", "-ne", "-en", "-E"):
            newline = newline and "n" not in args[0]
            escapes = escapes or "e" in args[0]
            args = args[1:]
        s = " ".join(args)
        if escapes:
            s = s.replace("\\n", "\n").replace("\\t", "\t")
        return Res(s + ("\n" if newline else ""))

    def cmd_help(self, args):
        return "Known incantations: " + ", ".join(sorted(MAN_PAGES))

    def cmd_man(self, args):
        if not args:
            raise ShellError("What manual page do you want?")
        page = MAN_PAGES.get(args[0])
        if not page:
            raise ShellError(f"No manual entry for {args[0]}")
        return page

    def cmd_cd(self, args):
        target = args[0] if args else self.home
        if target == "-":
            target = self.vars.get("OLDPWD", self.cwd)
            self.out.write(target + "\n")
        node = self.get(target)
        if node is None:
            raise ShellError(f"cd: {target}: No such file or directory")
        if not node.is_dir:
            raise ShellError(f"cd: {target}: Not a directory")
        if not self.can(node, "x"):
            raise ShellError(f"cd: {target}: Permission denied")
        self.vars["OLDPWD"] = self.cwd
        self.cwd = self.abspath(target)
        self.vars["PWD"] = self.cwd
        return ""

    def cmd_ls(self, args):
        flags, paths = self._flags(args, "alh1dRti", "ls")
        paths = paths or ["."]
        one_per_line = "1" in flags or self.out is not getattr(self, "term_sink", None)
        files, dirs, errors = [], [], []
        for p in paths:
            node = self.get(p) if "l" not in flags else (self.lget(p) if self.lget(p) and self.lget(p).target else self.get(p))
            if node is None:
                errors.append(f"ls: cannot access '{p}': No such file or directory")
            elif node.is_dir and "d" not in flags:
                dirs.append((p, node))
            else:
                files.append((p, node))

        def fmt(entries):
            ino = (lambda n: f"{self.inode(n)} ") if "i" in flags else (lambda n: "")
            if "l" in flags:
                return "\n".join(f"{ino(n)}{mode_string(n)} {self.nlink(n)} {n.owner:<5} {n.group:<5} {n.size:>5} {name}"
                                 + (f" -> {n.target}" if n.target else "") for name, n in entries)
            return ("\n" if one_per_line or "i" in flags else "  ").join(ino(n) + name for name, n in entries)
        blocks = []
        if files:
            blocks.append(fmt(sorted(files)))
        for p, node in dirs:
            if not self.can(node, "r"):
                errors.append(f"ls: cannot open directory '{p}': Permission denied")
                continue
            entries = [(n, node.children[n]) for n in sorted(node.children) if "a" in flags or not n.startswith(".")]
            if "a" in flags:
                entries = [(".", node), ("..", self.get(posixpath.dirname(self.abspath(p))) or node)] + entries
            body = fmt(entries)
            blocks.append(f"{p}:\n{body}" if len(paths) > 1 else body)
        for e in errors:
            self.err.write(e + "\n")
        text = "\n\n".join(b for b in blocks if b) if len(paths) > 1 else "".join(blocks)
        return Res(text + "\n" if text else "", 2 if errors else 0)

    def cmd_mkdir(self, args):
        flags, paths = self._flags(args, "pv", "mkdir")
        if not paths:
            raise ShellError("mkdir: missing operand")
        for p in paths:
            if self.get(p) is not None:
                if "p" in flags:
                    continue
                raise ShellError(f"mkdir: cannot create directory '{p}': File exists")
            if "p" in flags:
                # create each missing parent
                full = self.abspath(p)
                built = ""
                for part in [x for x in full.split("/") if x]:
                    built += "/" + part
                    if self.get(built) is None:
                        self._create(built, is_dir=True, cmd="mkdir")
            else:
                parent, _ = self._parent(p)
                if parent is None:
                    raise ShellError(f"mkdir: cannot create directory '{p}': No such file or directory")
                self._create(p, is_dir=True, cmd="mkdir")
        return ""

    def _create(self, path: str, is_dir: bool, cmd: str, content: str = "") -> Node:
        parent, name = self._parent(path)
        if parent is None or not parent.is_dir:
            raise ShellError(f"{cmd}: cannot create '{path}': No such file or directory")
        if not self.can(parent, "w"):
            raise ShellError(f"{cmd}: cannot create '{path}': Permission denied")
        node = Node(name, is_dir, 0o755 if is_dir else 0o644, self.user, self.user, content)
        parent.children[name] = node
        return node

    def cmd_touch(self, args):
        if not args:
            raise ShellError("touch: missing file operand")
        for p in args:
            node = self.get(p)
            if node is None:
                self._create(p, is_dir=False, cmd="touch")
            elif not node.is_dir:
                node.content = node.content  # a new modification time
        return ""

    def cmd_cat(self, args):
        number = "-n" in args
        args = [a for a in args if a != "-n"]
        if not args:
            if self.stdin is None:
                raise ShellError("cat: the shell waits for input forever... (give cat a file)")
            text = self.stdin.read_all()
        else:
            text = "".join(self._read(p, "cat") for p in args)
        if number:
            lines = text[:-1].split("\n") if text.endswith("\n") else text.split("\n")
            text = "".join(f"{k:>6}\t{ln}\n" for k, ln in enumerate(lines, 1)) if text else ""
        return Res(text)

    cmd_less = cmd_cat
    cmd_more = cmd_cat

    def _read(self, path: str, cmd: str) -> str:
        node = self.get(path)
        if node is None:
            raise ShellError(f"{cmd}: {path}: No such file or directory")
        if node.is_dir:
            raise ShellError(f"{cmd}: {path}: Is a directory")
        if not self.can(node, "r"):
            raise ShellError(f"{cmd}: {path}: Permission denied")
        return node.content

    def _head_tail(self, args, cmd: str, tail: bool) -> str:
        n = 10
        from_line = None
        files = []
        i = 0
        while i < len(args):
            a = args[i]
            if a == "-n" and i + 1 < len(args) and tail and args[i + 1].startswith("+") and args[i + 1][1:].isdigit():
                from_line = int(args[i + 1][1:])
                i += 2
                continue
            if a in ("-f", "-F"):
                i += 1
                continue
            if a == "-n" and i + 1 < len(args):
                if not args[i + 1].isdigit():
                    raise ShellError(f"{cmd}: invalid number of lines: '{args[i + 1]}'")
                n = int(args[i + 1])
                i += 2
                continue
            if a.startswith("-n") and a[2:].isdigit():
                n = int(a[2:])
            elif a.startswith("-") and a[1:].isdigit():
                n = int(a[1:])
            elif a.startswith("-"):
                raise ShellError(f"{cmd}: invalid option -- '{a[1:]}'")
            else:
                files.append(a)
            i += 1
        if files:
            texts = [self._read(f, cmd) for f in files]
        elif self.stdin is not None:
            texts = [self.stdin.read_all()]
        else:
            raise ShellError(f"{cmd}: missing file operand")
        out = []
        for t in texts:
            if not t:
                continue
            lines = t.rstrip("\n").split("\n")
            if from_line is not None:
                out.extend(lines[from_line - 1:])
            elif n:
                out.extend(lines[-n:] if tail else lines[:n])
        return Res("".join(x + "\n" for x in out))

    def cmd_head(self, args):
        return self._head_tail(args, "head", tail=False)

    def cmd_tail(self, args):
        return self._head_tail(args, "tail", tail=True)

    def cmd_cp(self, args):
        flags, paths = self._flags(args, "rRiv", "cp")
        if len(paths) < 2:
            raise ShellError("cp: missing destination file operand")
        *srcs, dest = paths
        dest_node = self.get(dest)
        if len(srcs) > 1 and not (dest_node and dest_node.is_dir):
            raise ShellError(f"cp: target '{dest}' is not a directory")
        for s in srcs:
            node = self._need(s, "cp")
            if node.is_dir and not ({"r", "R"} & flags):
                raise ShellError(f"cp: -r not specified; omitting directory '{s}'")
            if not node.is_dir and not self.can(node, "r"):
                raise ShellError(f"cp: cannot open '{s}' for reading: Permission denied")
            target = posixpath.join(self.abspath(dest), node.name) if dest_node and dest_node.is_dir else dest
            parent, name = self._parent(target)
            if parent is None or not parent.is_dir:
                raise ShellError(f"cp: cannot create '{target}': No such file or directory")
            if not self.can(parent, "w"):
                raise ShellError(f"cp: cannot create '{target}': Permission denied")
            new = node.copy()
            new.name = name
            new.owner = new.group = self.user
            parent.children[name] = new
        return ""

    def cmd_mv(self, args):
        flags, paths = self._flags(args, "ivf", "mv")
        if len(paths) < 2:
            raise ShellError("mv: missing destination file operand")
        *srcs, dest = paths
        dest_node = self.get(dest)
        if len(srcs) > 1 and not (dest_node and dest_node.is_dir):
            raise ShellError(f"mv: target '{dest}' is not a directory")
        for s in srcs:
            node = self._need(s, "mv")
            src_parent, src_name = self._parent(s)
            if not self.can(src_parent, "w"):
                raise ShellError(f"mv: cannot move '{s}': Permission denied")
            target = posixpath.join(self.abspath(dest), node.name) if dest_node and dest_node.is_dir else dest
            if self.abspath(target).startswith(self.abspath(s) + "/"):
                raise ShellError(f"mv: cannot move '{s}' to a subdirectory of itself")
            parent, name = self._parent(target)
            if parent is None or not parent.is_dir:
                raise ShellError(f"mv: cannot move '{s}' to '{target}': No such file or directory")
            del src_parent.children[src_name]
            node.name = name
            parent.children[name] = node
        return ""

    def cmd_rm(self, args):
        flags, paths = self._flags(args, "rRfiv", "rm")
        if not paths:
            raise ShellError("rm: missing operand")
        for p in paths:
            node = self.lget(p)
            if node is None:
                if "f" in flags:
                    continue
                raise ShellError(f"rm: cannot remove '{p}': No such file or directory")
            if node.is_dir and not ({"r", "R"} & flags):
                raise ShellError(f"rm: cannot remove '{p}': Is a directory")
            if self.abspath(p) in ("/", self.cwd) or self.cwd.startswith(self.abspath(p) + "/"):
                raise ShellError(f"rm: refusing to remove '{p}'")
            parent, name = self._parent(p)
            if not self.can(parent, "w"):
                raise ShellError(f"rm: cannot remove '{p}': Permission denied")
            del parent.children[name]
            self.on_unlink(self.abspath(p), node)
        return ""

    def cmd_rmdir(self, args):
        if not args:
            raise ShellError("rmdir: missing operand")
        for p in args:
            node = self.get(p)
            if node is None:
                raise ShellError(f"rmdir: failed to remove '{p}': No such file or directory")
            if not node.is_dir:
                raise ShellError(f"rmdir: failed to remove '{p}': Not a directory")
            if node.children:
                raise ShellError(f"rmdir: failed to remove '{p}': Directory not empty")
            parent, name = self._parent(p)
            if not self.can(parent, "w"):
                raise ShellError(f"rmdir: failed to remove '{p}': Permission denied")
            del parent.children[name]
        return ""

    def cmd_chmod(self, args):
        rest = [a for a in args if a != "-R"]  # -R accepted; our trees are small
        if len(rest) < 2:
            raise ShellError("chmod: missing operand")
        spec, *paths = rest
        for p in paths:
            node = self.get(p)
            if node is None:
                raise ShellError(f"chmod: cannot access '{p}': No such file or directory")
            if self.user != "root" and node.owner != self.user:
                raise ShellError(f"chmod: changing permissions of '{p}': Operation not permitted")
            try:
                if spec[0].isdigit():
                    node.mode = parse_octal(spec)
                else:
                    node.mode = apply_symbolic(node.mode, spec)
            except ValueError:
                raise ShellError(f"chmod: invalid mode: '{spec}'")
        return ""

    def cmd_chown(self, args):
        if len(args) < 2:
            raise ShellError("chown: missing operand")
        spec, *paths = args
        owner, _, group = spec.partition(":")
        for p in paths:
            node = self._need(p, "chown")
            if self.user != "root":
                raise ShellError(f"chown: changing ownership of '{p}': Operation not permitted")
            if owner:
                node.owner = owner
            if group:
                node.group = group
        return ""



# ---------------------------------------------------------------------------
# Challenge setup and checking
# ---------------------------------------------------------------------------

def build_fs(setup: dict | None) -> FileSystem:
    """Create a FileSystem from a challenge's `setup` block.

    setup:
      cwd: /home/hero
      dirs: [/home/hero/projects]
      files:
        /home/hero/notes.txt: "text"
        /home/hero/secret.txt: {content: "x", mode: "600", owner: root, age: 30}
      modes: {/home/hero/projects: "700"}
      env: {EDITOR: nano}                      exported variables
      procs: [{pid: 4242, cmd: "miner --dig", user: hero, cpu: 98, state: R, ppid: 2001,
               ignores: [TERM], job: 1}]
      services: {nginx: {description: ..., active: failed, enabled: false,
                         needs: [{file_contains: [/etc/nginx/nginx.conf, "listen 80;"], log: "..."}],
                         unit: "[Unit]..."}}
      journal: [[unit, prio, msg], ...]
      packages: [nginx]                         already installed
      repo: {nginx: {version: "1.24", summary: ..., service: nginx, files: {...}}}
      crontab: "0 2 * * * /usr/local/bin/backup.sh"
    """
    fs = FileSystem()
    setup = setup or {}
    for d in setup.get("dirs", []) or []:
        fs._mkdir_raw(d)
    for path, spec in (setup.get("files") or {}).items():
        if isinstance(spec, dict):
            node = fs._write_raw(path, str(spec.get("content", "")), owner=spec.get("owner"))
            if "mode" in spec:
                node.mode = parse_octal(str(spec["mode"]))
            if "group" in spec:
                node.group = spec["group"]
            node.age = float(spec.get("age", 0))
        else:
            fs._write_raw(path, str(spec))
    for path, mode in (setup.get("modes") or {}).items():
        fs.get(path).mode = parse_octal(str(mode))
    for path, age in (setup.get("ages") or {}).items():
        fs.get(path).age = float(age)
    for k, v in (setup.get("env") or {}).items():
        fs.vars[k] = str(v)
        fs.exported.add(k)
    for k, v in (setup.get("vars") or {}).items():
        fs.vars[k] = str(v)
    for spec in setup.get("procs", []) or []:
        spec = dict(spec)
        cmd = spec.pop("cmd")
        ignores = set(spec.pop("ignores", []) or [])
        p = fs.add_proc(cmd, spec.pop("user", fs.user), spec.pop("ppid", 1), ignores=ignores,
                        pid=spec.pop("pid", None), **spec)
        if p.job is not None:
            fs.next_job = max(fs.next_job, p.job + 1)
            p.tty = "pts/0"
            p.ppid = fs.shell_pid
    from .shellsys import Entry, Service
    for name, spec in (setup.get("services") or {}).items():
        spec = dict(spec or {})
        svc = Service(name, spec.get("description", name), spec.get("active", "inactive"),
                      bool(spec.get("enabled", False)), spec.get("package"), list(spec.get("needs", []) or []),
                      spec.get("fail_log", "configuration error"), exec_cmd=spec.get("exec", f"/usr/sbin/{name}"))
        fs.services[name] = svc
        unit = spec.get("unit") or (f"[Unit]\nDescription={svc.description}\n\n[Service]\nExecStart={svc.exec_cmd}\n"
                                    "Restart=on-failure\n\n[Install]\nWantedBy=multi-user.target\n")
        fs._write_raw(f"{fs.unit_dir}/{name}.service", unit, owner="root")
        fs.unit_loaded[name] = unit
        if svc.active == "active":
            p = fs.add_proc(svc.exec_cmd, "root", 1, service=name, reloads=True, mem=1.2,
                            pid=spec.get("pid"))
            svc.pid = p.pid
        if svc.package:
            fs.installed.setdefault(svc.package, "1.0")
    for item in setup.get("journal", []) or []:
        unit, prio, msg = item[0], item[1], item[2]
        prio = PRIORITY_NUM.get(str(prio), prio) if not isinstance(prio, int) else prio
        if len(item) > 3:
            fs.journal.append(Entry(item[3], unit, int(prio), msg))
        else:
            fs._log(unit, int(prio), msg)
    for name in setup.get("packages", []) or []:
        fs.installed[name] = "1.0"
    for name, info in (setup.get("repo") or {}).items():
        fs.repo[name] = dict(info or {})
    if setup.get("crontab"):
        fs.crontabs[fs.user] = str(setup["crontab"]).rstrip("\n") + "\n"
    if setup.get("git"):
        setup_repo(fs, setup["git"])
    if setup.get("docker"):
        setup_docker(fs, setup["docker"])
    if setup.get("k8s"):
        setup_kube(fs, setup["k8s"])
    if setup.get("tf"):
        setup_tf(fs, setup["tf"])
    setup_m5(fs, setup)
    default_cwd = fs.home
    if setup.get("git") and not setup["git"].get("server"):
        default_cwd = fs.abspath(setup["git"].get("path", "/home/hero/repo"))
    fs.cwd = fs.abspath(setup.get("cwd", default_cwd))
    fs.vars["PWD"] = fs.cwd
    return fs


PRIORITY_NUM = {"emerg": 0, "alert": 1, "crit": 2, "err": 3, "warning": 4, "notice": 5, "info": 6, "debug": 7}


def _mode_matches(node: Node, want: str) -> bool:
    """want is octal ('644') or a 9-char mask like 'rwx------' or '--x------'
    where each non '-' character must be set (and '-' means "don't care")."""
    want = str(want)
    if want.isdigit():
        if len(want) == 4:
            return (node.mode & 0o7777) == parse_octal(want)
        return (node.mode & 0o777) == parse_octal(want) & 0o777
    actual = mode_string(node)[1:]
    return all(w == "-" or w == a for w, a in zip(want, actual))


def _proc_matches(p, want) -> bool:
    return str(p.pid) == str(want) or p.name == want or p.cmd == want or str(want) in p.cmd


def check_state(fs: FileSystem, check: dict, output: str) -> tuple[bool, str]:
    """Check a filesystem (and the last command's output) against a challenge's `check` block.
    Returns (ok, reason-if-not-ok)."""
    if "git" in check:
        ok, why = check_git(fs, check["git"] or {})
        if not ok:
            return False, why
    if "docker" in check:
        ok, why = check_docker(fs, check["docker"] or {})
        if not ok:
            return False, why
    if "k8s" in check:
        ok, why = check_kube(fs, check["k8s"] or {})
        if not ok:
            return False, why
    if "tf" in check:
        ok, why = check_tf(fs, check["tf"] or {})
        if not ok:
            return False, why
    if "sys" in check:
        ok, why = check_m5(fs, check["sys"] or {})
        if not ok:
            return False, why
    for p in check.get("exists", []) or []:
        if fs.get(p) is None:
            return False, f"{p} does not exist."
    for p in check.get("is_dir", []) or []:
        n = fs.get(p)
        if n is None or not n.is_dir:
            return False, f"{p} should be a directory."
    for p in check.get("is_file", []) or []:
        n = fs.get(p)
        if n is None or n.is_dir:
            return False, f"{p} should be a file."
    for p in check.get("absent", []) or []:
        if fs.get(p) is not None:
            return False, f"{p} still exists."
    if "cwd" in check and fs.cwd != fs.abspath(check["cwd"]):
        return False, f"You are in {fs.cwd}, not {check['cwd']}."
    for p, want in (check.get("mode") or {}).items():
        n = fs.get(p)
        if n is None:
            return False, f"{p} does not exist."
        if not _mode_matches(n, want):
            return False, f"{p} has permissions {mode_string(n)}."
    for p, text in (check.get("content") or {}).items():
        n = fs.get(p)
        if n is None or text not in n.content:
            return False, f"{p} doesn't contain the expected text."
    for p, text in (check.get("content_excludes") or {}).items():
        n = fs.get(p)
        if n is not None and text in n.content:
            return False, f"{p} still contains {text!r}."
    for p, text in (check.get("content_equals") or {}).items():
        n = fs.get(p)
        norm = lambda s: "\n".join(x.rstrip() for x in str(s).strip().split("\n"))  # noqa: E731
        if n is None or norm(n.content) != norm(text):
            return False, f"{p} doesn't hold exactly what was asked."
    # processes and jobs
    for want in check.get("proc_absent", []) or []:
        hit = next((p for p in fs.procs.values() if _proc_matches(p, want)), None)
        if hit is not None:
            what = "a zombie" if hit.state == "Z" else "still running"
            return False, f"Process {hit.pid} ({hit.name}) is {what}."
    for want in check.get("proc_present", []) or []:
        if not any(_proc_matches(p, want) for p in fs.procs.values()):
            return False, f"The process {want} is gone: it should still be running."
    for want, st in (check.get("proc_state") or {}).items():
        hit = next((p for p in fs.procs.values() if _proc_matches(p, want)), None)
        if hit is None or hit.state != st:
            return False, f"{want} should be in state {st}."
    if "jobs" in check and len(fs.jobs_list()) != int(check["jobs"]):
        return False, f"There are {len(fs.jobs_list())} background jobs, not {check['jobs']}."
    for want in check.get("nohup", []) or []:
        hit = next((p for p in fs.procs.values() if _proc_matches(p, want)), None)
        if hit is None or not hit.nohup:
            return False, f"{want} isn't protected from hang-ups (nohup)."
    for k, v in (check.get("env") or {}).items():
        if fs.vars.get(k) != str(v) or k not in fs.exported:
            return False, f"{k} isn't exported as {v}." if fs.vars.get(k) == str(v) else f"{k} isn't set to {v}."
    for k, v in (check.get("var") or {}).items():
        if fs.vars.get(k) != str(v):
            return False, f"{k} isn't set to {v}."
    # services and packages
    for name, want in (check.get("service") or {}).items():
        svc = fs.services.get(name)
        if svc is None:
            return False, f"There is no {name} service."
        if "active" in want and (svc.active == "active") != bool(want["active"]):
            return False, f"{name} is {svc.active}."
        if "enabled" in want and svc.enabled != bool(want["enabled"]):
            return False, f"{name} is {'enabled' if svc.enabled else 'disabled'} at boot."
        if want.get("reloaded") and not svc.reloaded:
            return False, f"{name} hasn't reloaded its configuration."
    for name in check.get("installed", []) or []:
        if name not in fs.installed:
            return False, f"{name} isn't installed."
    for name in check.get("not_installed", []) or []:
        if name in fs.installed:
            return False, f"{name} is still installed."
    for job in check.get("cron", []) or []:
        from .shellsys import cron_parse, cron_same
        lines = [ln for ln in fs.crontabs.get(job.get("user", fs.user), "").splitlines()
                 if ln.strip() and not ln.strip().startswith("#")]
        ok = False
        for ln in lines:
            parsed = cron_parse(ln)
            if parsed and cron_same(" ".join(ln.split()[:5]) if not ln.startswith("@") else
                                    __import__("game.learning.shellsys", fromlist=["x"]).CRON_MACROS[ln.split()[0]],
                                    job["schedule"]) and job.get("command", "") in parsed[1]:
                ok = True
        if not ok:
            return False, "No crontab line runs that command on that schedule." if lines else "Your crontab is empty."
    norm = "\n".join(line.rstrip() for line in output.strip().split("\n"))
    if "output_equals" in check:
        want = "\n".join(line.rstrip() for line in str(check["output_equals"]).strip().split("\n"))
        if norm != want:
            return False, "The output wasn't what the challenge asked for."
    for text in check.get("output_contains", []) or []:
        if str(text) not in output:
            return False, "The output wasn't what the challenge asked for."
    for text in check.get("output_excludes", []) or []:
        if str(text) in output:
            return False, "The output included something it shouldn't."
    return True, ""


def is_multi_step(check: dict) -> bool:
    """Puzzles that take several commands (git add, then git commit...). Steps that don't finish
    the puzzle aren't wrong answers; the player can start over (F5) or give up (F4)."""
    return bool(check.get("steps", "git" in check or "docker" in check or "k8s" in check or "tf" in check
                          or "sys" in check))


def is_output_check(check: dict) -> bool:
    return any(k in check for k in ("output_equals", "output_contains", "output_excludes"))


def judge_line(fs: FileSystem, check: dict, line: str) -> tuple[str, str, str]:
    """Run one line the player typed in a shell challenge.

    Returns (verdict, output, reason). verdict is:
      "peek"    - a read-only command in a state-checked challenge (not judged)
      "correct" - the check passes
      "wrong"   - the command ran (or failed) and the check does not pass
    """
    words = line.strip().split()
    first = words[0] if words else ""
    if first == "cd" and check.get("relative_only") and len(words) > 1 and words[1][:1] in ("/", "~"):
        return "wrong", "", "This one asks for a RELATIVE path: no leading / or ~."
    if first in ("chmod", "sudo") and check.get("forbid_octal") and any(w.isdigit() for w in words[1:]):
        return "wrong", "", "Use the letter form this time (like u+x or go-w), not numbers."
    for need in check.get("must_use", []) or []:
        if need not in line:
            return "wrong", "", check.get("must_use_why") or f"This one asks you to use {need}."
    for bad in check.get("forbid", []) or []:
        if re.search(r"(^|[\s|;&])" + re.escape(bad) + r"($|\s)", line):
            return "wrong", "", check.get("forbid_why") or f"Not {bad} this time."
    output, ok = fs.run(line)
    if first == "sudo" and len(words) > 1:
        first = words[1]
    passed, reason = check_state(fs, check, output)
    if passed and (ok or not is_output_check(check) or check.get("allow_fail")):
        return "correct", output, ""
    if is_multi_step(check):  # a repo or container puzzle: every command is a step on the way
        return "peek", output, ""
    if is_output_check(check) and ok and not output.strip():
        return "peek", output, ""  # e.g. a cd or export on the way to the answer: nothing to judge yet
    peekable = first in READ_ONLY or (first == "systemctl" and len(words) > 1 and words[1] in
                                       ("status", "is-active", "is-enabled", "list-units", "cat", "is-failed")) \
        or (first == "ip" and not {"add", "del", "set", "flush", "replace"} & set(words)) \
        or (first == "mount" and len(words) == 1) or (first == "ufw" and "status" in words) \
        or (first == "sysctl" and not {"-w", "-p", "--system"} & set(words) and "=" not in line) \
        or (first == "ulimit" and not any(w.isdigit() or w == "unlimited" for w in words))
    if not is_output_check(check) and peekable and ">" not in line and "-delete" not in line \
            and "-exec" not in line and " -i" not in line and "xargs" not in line and "tee" not in line:
        return "peek", output, ""
    if not ok and not reason:
        reason = "The command failed."
    return "wrong", output, reason
