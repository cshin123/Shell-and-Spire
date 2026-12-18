"""A simulated git, for the Forge Isles' repo puzzles.

Repositories live inside the simulated shell's filesystem: the working tree is
ordinary files under the repo's folder, and the object store (commits, the
index, refs) is kept here. Commits snapshot whole trees ({path: content}), so
merges, rebases and resets are computed from real history, the way git does it,
and a puzzle is checked by the history you end up with.

GitMixin plugs into FileSystem and provides `git`. setup_repo() builds a
repository from a challenge's `setup: git:` block; check_git() checks one.
"""
from __future__ import annotations

import difflib
import fnmatch
import hashlib
import posixpath
import re
from dataclasses import dataclass, field

from .shellcore import Res, ShellError

AUTHOR = "hero <hero@tallow.port>"


def _date(clock: int) -> str:
    """Commit times: one minute per commit, from the morning of 14 December 2026."""
    h, m = divmod(9 * 60 + 30 + clock, 60)
    day = 14 + h // 24
    h %= 24
    wd = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][(day - 14) % 7]
    return f"{wd} Dec {day} {h:02d}:{m:02d}:00 2026 +0000"


@dataclass
class Commit:
    id: str
    msg: str
    parents: tuple
    tree: dict
    clock: int
    author: str = AUTHOR

    @property
    def short(self) -> str:
        return self.id[:7]

    @property
    def title(self) -> str:
        return self.msg.split("\n")[0]


@dataclass
class Remote:
    url: str
    branches: dict = field(default_factory=dict)
    tags: dict = field(default_factory=dict)


@dataclass
class Repo:
    root: str
    commits: dict = field(default_factory=dict)
    branches: dict = field(default_factory=dict)  # name -> commit id
    head: str = "main"  # a branch name, or a commit id when detached
    detached: bool = False
    index: dict = field(default_factory=dict)  # path -> content (the staged snapshot)
    conflicts: set = field(default_factory=set)
    tags: dict = field(default_factory=dict)  # name -> (commit id, message or None)
    remotes: dict = field(default_factory=dict)
    tracking: dict = field(default_factory=dict)  # "origin/main" -> commit id
    upstream: dict = field(default_factory=dict)  # branch -> "origin/branch"
    merging: dict | None = None  # {"other": id, "label": name, "msg": ...}
    seq: dict | None = None  # an interrupted rebase / cherry-pick / revert
    stash: list = field(default_factory=list)
    reflog: list = field(default_factory=list)
    config: dict = field(default_factory=dict)
    clock: int = 0
    prev_branch: str | None = None

    # ----- refs -----
    def head_id(self) -> str | None:
        return self.head if self.detached else self.branches.get(self.head)

    def head_tree(self) -> dict:
        h = self.head_id()
        return dict(self.commits[h].tree) if h else {}

    def set_head(self, cid: str, action: str):
        if self.detached:
            self.head = cid
        else:
            self.branches[self.head] = cid
        self.reflog.append((cid, action))

    def new_commit(self, msg: str, parents: tuple, tree: dict, author: str = AUTHOR) -> Commit:
        self.clock += 1
        raw = repr((msg, parents, sorted(tree.items()), self.clock, author)).encode()
        cid = hashlib.sha1(raw).hexdigest()
        c = Commit(cid, msg, tuple(parents), dict(tree), self.clock, author)
        self.commits[cid] = c
        return c

    def ancestors(self, cid: str | None) -> set:
        seen, todo = set(), [cid] if cid else []
        while todo:
            c = todo.pop()
            if c in seen:
                continue
            seen.add(c)
            todo.extend(self.commits[c].parents)
        return seen

    def is_ancestor(self, a: str | None, b: str | None) -> bool:
        return a is None or (b is not None and a in self.ancestors(b))

    def merge_base(self, a: str, b: str) -> str | None:
        common = self.ancestors(a) & self.ancestors(b)
        if not common:
            return None
        return max(common, key=lambda c: self.commits[c].clock)

    def resolve(self, rev: str) -> str:
        """A revision (branch, tag, HEAD~2, origin/main, abc1234, main^2) -> a commit id."""
        m = re.fullmatch(r"(.+?)((?:[~^]\d*)*)", rev)
        if not m:
            raise ShellError(f"fatal: ambiguous argument '{rev}': unknown revision or path not in the working tree.", 128)
        base, suffix = m.group(1), m.group(2)
        if base in ("HEAD", "@"):
            cid = self.head_id()
        elif base in self.branches:
            cid = self.branches[base]
        elif base in self.tags:
            cid = self.tags[base][0]
        elif base in self.tracking:
            cid = self.tracking[base]
        elif base.startswith("refs/heads/") and base[11:] in self.branches:
            cid = self.branches[base[11:]]
        else:
            hits = [c for c in self.commits if len(base) >= 4 and c.startswith(base.lower())]
            cid = hits[0] if len(hits) == 1 else None
        if cid is None:
            raise ShellError(f"fatal: ambiguous argument '{rev}': unknown revision or path not in the working tree.", 128)
        for op, num in re.findall(r"([~^])(\d*)", suffix):
            n = int(num) if num else 1
            if op == "~":
                for _ in range(n):
                    ps = self.commits[cid].parents
                    if not ps:
                        raise ShellError(f"fatal: ambiguous argument '{rev}': unknown revision", 128)
                    cid = ps[0]
            else:
                ps = self.commits[cid].parents
                if n == 0:
                    continue
                if len(ps) < n:
                    raise ShellError(f"fatal: ambiguous argument '{rev}': unknown revision", 128)
                cid = ps[n - 1]
        return cid

    def decorations(self, cid: str) -> str:
        names = []
        if self.head_id() == cid:
            names.append("HEAD" if self.detached else f"HEAD -> {self.head}")
        names += [b for b, c in sorted(self.branches.items()) if c == cid and not (b == self.head and not self.detached)]
        names += [t for t, c in sorted(self.tracking.items()) if c == cid]
        names += [f"tag: {t}" for t, (c, _) in sorted(self.tags.items()) if c == cid]
        return f" ({', '.join(names)})" if names else ""


# ---------------------------------------------------------------- .gitignore
def _glob_re(pat: str) -> str:
    out, i = "", 0
    while i < len(pat):
        if pat.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pat.startswith("/**", i) and i + 3 == len(pat):
            out += "/.*"
            i += 3
        elif pat[i] == "*":
            out += "[^/]*"
            i += 1
        elif pat[i] == "?":
            out += "[^/]"
            i += 1
        elif pat[i] == "[":
            j = pat.find("]", i)
            if j < 0:
                out += re.escape(pat[i])
                i += 1
            else:
                out += "[" + pat[i + 1:j].replace("!", "^", 1) + "]"
                i = j + 1
        else:
            out += re.escape(pat[i])
            i += 1
    return out


def parse_ignore(text: str) -> list[tuple]:
    """Rules as (negate, dir_only, regex, pattern, line number)."""
    rules = []
    for n, raw in enumerate(text.split("\n"), 1):
        line = raw.rstrip()
        if not line or line.startswith("#"):
            continue
        neg = line.startswith("!")
        if neg:
            line = line[1:]
        dir_only = line.endswith("/")
        line = line.rstrip("/")
        anchored = "/" in line
        line = line.lstrip("/")
        rx = _glob_re(line)
        rx = ("^" + rx + "$") if anchored else ("^(?:.*/)?" + rx + "$")
        rules.append((neg, dir_only, re.compile(rx), raw.strip(), n))
    return rules


def ignore_rule(rules: list, path: str, is_dir: bool = False):
    """The rule that decides whether `path` is ignored (None if none applies). A file inside an
    ignored folder is ignored, whatever later rules say: git never looks inside it."""
    parts = path.split("/")
    for k in range(1, len(parts)):
        hit = ignore_rule(rules, "/".join(parts[:k]), True)
        if hit is not None and not hit[0]:
            return hit
    hit = None
    for r in rules:
        neg, dir_only, rx = r[0], r[1], r[2]
        if dir_only and not is_dir:
            continue
        if rx.match(path):
            hit = r
    return hit


def is_ignored(rules: list, path: str, is_dir: bool = False) -> bool:
    hit = ignore_rule(rules, path, is_dir)
    return hit is not None and not hit[0]


# ---------------------------------------------------------------- three-way merge
def _lines(text: str | None) -> list[str]:
    if not text:
        return []
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [ln + "\n" for ln in lines]


def merge3(base: str | None, ours: str | None, theirs: str | None, ours_label: str, theirs_label: str):
    """Merge two edits of the same file, line by line. Returns (text, conflicted)."""
    b, a, c = _lines(base), _lines(ours), _lines(theirs)

    def changes(x, side):
        sm = difflib.SequenceMatcher(None, b, x, autojunk=False)
        return [(i1, i2, x[j1:j2], side) for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal"]

    events = sorted(changes(a, "a") + changes(c, "c"), key=lambda e: (e[0], e[1]))
    out: list[str] = []
    pos, i, conflicted = 0, 0, False
    while i < len(events):
        s, end = events[i][0], events[i][1]
        group = [events[i]]
        i += 1
        while i < len(events) and events[i][0] <= end:  # touching or overlapping edits are one region
            group.append(events[i])
            end = max(end, events[i][1])
            i += 1
        out.extend(b[pos:s])

        def version(side):
            lines, p = [], s
            for gs, ge, new, sd in group:
                if sd != side:
                    continue
                lines.extend(b[p:gs])
                lines.extend(new)
                p = ge
            lines.extend(b[p:end])
            return lines

        sides = {e[3] for e in group}
        va, vc = version("a"), version("c")
        if sides == {"a"} or va == vc:
            out.extend(va)
        elif sides == {"c"}:
            out.extend(vc)
        else:
            conflicted = True
            out.append(f"<<<<<<< {ours_label}\n")
            out.extend(va)
            out.append("=======\n")
            out.extend(vc)
            out.append(f">>>>>>> {theirs_label}\n")
        pos = end
    out.extend(b[pos:])
    return "".join(out), conflicted


def merge_trees(base: dict, ours: dict, theirs: dict, ours_label: str, theirs_label: str):
    """Returns (merged tree, {path: conflict kind}, {path: worktree text for conflicted files})."""
    merged, conflicts, work = {}, {}, {}
    for p in sorted(set(base) | set(ours) | set(theirs)):
        b, o, t = base.get(p), ours.get(p), theirs.get(p)
        if o == t:
            res = o
        elif o == b:
            res = t
        elif t == b:
            res = o
        elif o is None or t is None:
            conflicts[p] = "modify/delete"
            work[p] = o if o is not None else t
            merged[p] = o if o is not None else t
            continue
        else:
            text, bad = merge3(b, o, t, ours_label, theirs_label)
            if bad:
                conflicts[p] = "add/add" if b is None else "content"
                work[p] = text
                merged[p] = o
                continue
            res = text
        if res is not None:
            merged[p] = res
    return merged, conflicts, work


def unified(a: str | None, b: str | None, path: str) -> str:
    if a == b:
        return ""
    head = f"diff --git a/{path} b/{path}\n"
    if a is None:
        head += "new file mode 100644\n"
    elif b is None:
        head += "deleted file mode 100644\n"
    body = difflib.unified_diff(_lines(a), _lines(b), "/dev/null" if a is None else f"a/{path}",
                                "/dev/null" if b is None else f"b/{path}", n=3)
    text = "".join(ln if ln.endswith("\n") else ln + "\n" for ln in body)
    return head + text


def tree_diff(a: dict, b: dict, paths: list | None = None) -> str:
    keys = sorted(set(a) | set(b))
    if paths:
        keys = [k for k in keys if any(k == p or k.startswith(p.rstrip("/") + "/") for p in paths)]
    return "".join(unified(a.get(k), b.get(k), k) for k in keys)


# ---------------------------------------------------------------- the git command
class GitMixin:
    repos: dict

    def init_git(self):
        self.repos = {}

    # ----- working tree helpers -----
    def _repo(self, required: bool = True) -> Repo | None:
        path = self.cwd
        while True:
            if path in self.repos:
                return self.repos[path]
            if path == "/":
                break
            path = posixpath.dirname(path)
        if required:
            raise ShellError("fatal: not a git repository (or any of the parent directories): .git", 128)
        return None

    def _rel(self, repo: Repo, path: str) -> str:
        full = self.abspath(path)
        if full == repo.root:
            return ""
        if not full.startswith(repo.root.rstrip("/") + "/"):
            raise ShellError(f"fatal: {path}: '{path}' is outside repository at '{repo.root}'", 128)
        return full[len(repo.root.rstrip("/")) + 1:]

    def _worktree(self, repo: Repo) -> dict:
        out = {}
        node = self.get(repo.root)
        if node is None:
            return out

        def walk(n, prefix):
            for name, ch in n.children.items():
                if prefix == "" and name == ".git":
                    continue
                p = prefix + name
                if ch.is_dir:
                    walk(ch, p + "/")
                else:
                    out[p] = ch.content
        walk(node, "")
        return out

    def _wt_dirs(self, repo: Repo) -> list[str]:
        out = []

        def walk(n, prefix):
            for name, ch in n.children.items():
                if ch.is_dir and not (prefix == "" and name == ".git"):
                    out.append(prefix + name)
                    walk(ch, prefix + name + "/")
        node = self.get(repo.root)
        if node:
            walk(node, "")
        return out

    def _wt_write(self, repo: Repo, rel: str, content: str | None):
        full = posixpath.join(repo.root, rel)
        if content is None:
            parent, name = self._parent(full)
            if parent is not None:
                parent.children.pop(name, None)
            d = posixpath.dirname(full)
            while d != repo.root and d.startswith(repo.root):  # git removes folders it emptied
                n = self.get(d)
                if n is None or n.children:
                    break
                p, nm = self._parent(d)
                p.children.pop(nm, None)
                d = posixpath.dirname(d)
        else:
            node = self.get(full)
            if node is not None and not node.is_dir:
                node.content = content
            else:
                self._write_raw(full, content)

    def _rules(self, repo: Repo) -> list:
        n = self.get(posixpath.join(repo.root, ".gitignore"))
        return parse_ignore(n.content) if n is not None and not n.is_dir else []

    def _set_tree(self, repo: Repo, tree: dict, old: dict | None = None):
        """Make the index and the working tree match `tree` (for paths that differ from `old`)."""
        old = repo.head_tree() if old is None else old
        for p in set(old) | set(tree):
            if old.get(p) != tree.get(p) or p not in tree:
                self._wt_write(repo, p, tree.get(p))
        for p, v in tree.items():
            self._wt_write(repo, p, v)
        repo.index = dict(tree)

    def _status_lists(self, repo: Repo):
        head, idx, wt = repo.head_tree(), repo.index, self._worktree(repo)
        staged = [(p, "new file" if p not in head else ("deleted" if p not in idx else "modified"))
                  for p in sorted(set(head) | set(idx)) if head.get(p) != idx.get(p) and p not in repo.conflicts]
        unstaged = [(p, "deleted" if p not in wt else "modified")
                    for p in sorted(idx) if idx.get(p) != wt.get(p) and p not in repo.conflicts]
        rules = self._rules(repo)
        untracked = sorted(p for p in wt if p not in idx and not is_ignored(rules, p))
        return staged, unstaged, untracked

    # ----- dispatch -----
    def cmd_git(self, args):
        if not args or args[0] in ("help", "--help", "-h"):
            return ("usage: git <command> [<args>]\n\nThese are common git commands:\n"
                    "   init, clone      start a repository\n   add, rm, mv, restore, status, diff, commit\n"
                    "   log, show, blame, reflog\n   branch, switch, checkout, merge, rebase, cherry-pick, revert\n"
                    "   reset, stash, tag, clean\n   remote, fetch, pull, push\n   config, check-ignore, ls-files")
        if args[0] == "--version":
            return "git version 2.47.1"
        if args[0] == "-C" and len(args) > 2:
            old = self.cwd
            self.cwd = self.abspath(args[1])
            try:
                return self.cmd_git(args[2:])
            finally:
                self.cwd = old
        sub, rest = args[0], args[1:]
        fn = getattr(self, "_git_" + sub.replace("-", "_"), None)
        if fn is None:
            raise ShellError(f"git: '{sub}' is not a git command. See 'git --help'.", 1)
        if sub not in ("init", "clone", "config"):
            self._repo()
        return fn(rest)

    # ----- init / config -----
    def _git_init(self, args):
        names = [a for a in args if not a.startswith("-")]
        root = self.abspath(names[0]) if names else self.cwd
        branch = "main"
        if "-b" in args:
            branch = args[args.index("-b") + 1]
            names = [n for n in names if n != branch]
            root = self.abspath(names[0]) if names else self.cwd
        if root in self.repos:
            return f"Reinitialized existing Git repository in {root}/.git/"
        self._mkdir_raw(root)
        self._mkdir_raw(posixpath.join(root, ".git"))
        self.repos[root] = Repo(root, head=branch)
        return f"Initialized empty Git repository in {root.rstrip('/')}/.git/"

    def _git_config(self, args):
        repo = self._repo(False)
        store = repo.config if repo else self.__dict__.setdefault("git_global", {})
        args = [a for a in args if a not in ("--global", "--local")]
        if args and args[0] == "--list":
            return "\n".join(f"{k}={v}" for k, v in sorted(store.items()))
        if len(args) == 1:
            if args[0] in store:
                return store[args[0]]
            return Res("", 1)
        if len(args) >= 2:
            store[args[0]] = " ".join(args[1:])
            return ""
        raise ShellError("usage: git config [--global] <name> [<value>]", 129)

    # ----- the index -----
    def _git_add(self, args):
        repo = self._repo()
        force = "-f" in args or "--force" in args
        update_only = "-u" in args or "--update" in args
        paths = [a for a in args if not a.startswith("-")]
        if ("-A" in args or "--all" in args or update_only) and not paths:
            paths = ["."]
        if not paths:
            return "Nothing specified, nothing added.\nhint: Maybe you wanted to say 'git add .'?"
        wt = self._worktree(repo)
        rules = self._rules(repo)
        ignored_hits = []
        for raw in paths:
            rel = self._rel(repo, raw)
            if any(ch in raw for ch in "*?["):
                matched = [p for p in set(wt) | set(repo.index) if fnmatch.fnmatch(p, rel) or
                           fnmatch.fnmatch(posixpath.basename(p), raw)]
                if not matched:
                    raise ShellError(f"fatal: pathspec '{raw}' did not match any files", 128)
            elif rel == "":
                matched = sorted(set(wt) | set(repo.index))
            else:
                matched = [p for p in sorted(set(wt) | set(repo.index)) if p == rel or p.startswith(rel + "/")]
                if not matched:
                    raise ShellError(f"fatal: pathspec '{raw}' did not match any files", 128)
            explicit = len(matched) == 1 and matched[0] == rel
            for p in matched:
                if p not in repo.index and is_ignored(rules, p) and not force:
                    if explicit:
                        ignored_hits.append(p)
                    continue
                if update_only and p not in repo.index:
                    continue
                if p in wt:
                    repo.index[p] = wt[p]
                else:
                    repo.index.pop(p, None)
                repo.conflicts.discard(p)
        if ignored_hits:
            raise ShellError("The following paths are ignored by one of your .gitignore files:\n"
                             + "\n".join(ignored_hits) + "\nhint: Use -f if you really want to add them.", 1)
        return ""

    def _git_rm(self, args):
        repo = self._repo()
        cached = "--cached" in args
        recursive = "-r" in args
        for raw in [a for a in args if not a.startswith("-")]:
            rel = self._rel(repo, raw)
            hits = [p for p in list(repo.index) if p == rel or (recursive and p.startswith(rel.rstrip("/") + "/"))]
            if not hits:
                if any(p.startswith(rel + "/") for p in repo.index):
                    raise ShellError(f"fatal: not removing '{raw}' recursively without -r", 128)
                raise ShellError(f"fatal: pathspec '{raw}' did not match any files", 128)
            for p in hits:
                repo.index.pop(p, None)
                if not cached:
                    self._wt_write(repo, p, None)
                self.out.write(f"rm '{p}'\n")
        return ""

    def _git_mv(self, args):
        repo = self._repo()
        a, b = [x for x in args if not x.startswith("-")][:2]
        ra, rb = self._rel(repo, a), self._rel(repo, b)
        if ra not in repo.index:
            raise ShellError(f"fatal: not under version control, source={ra}, destination={rb}", 128)
        wt = self._worktree(repo)
        self._wt_write(repo, rb, wt.get(ra, repo.index[ra]))
        self._wt_write(repo, ra, None)
        repo.index[rb] = repo.index.pop(ra)
        return ""

    def _git_restore(self, args):
        repo = self._repo()
        staged = "--staged" in args or "-S" in args
        worktree = "--worktree" in args or "-W" in args or not staged
        source = None
        if "--source" in " ".join(args):
            for i, a in enumerate(args):
                if a.startswith("--source="):
                    source = a.split("=", 1)[1]
                elif a in ("--source", "-s"):
                    source = args[i + 1]
        paths = [a for a in args if not a.startswith("-") and a != source]
        if not paths:
            raise ShellError("fatal: you must specify path(s) to restore", 128)
        src_tree = repo.commits[repo.resolve(source)].tree if source else None
        for raw in paths:
            rel = self._rel(repo, raw)
            hits = [p for p in set(repo.index) | set(repo.head_tree()) | set(self._worktree(repo))
                    if rel == "" or p == rel or p.startswith(rel + "/")]
            if not hits:
                raise ShellError(f"error: pathspec '{raw}' did not match any file(s) known to git", 1)
            for p in hits:
                if staged:
                    v = (src_tree if src_tree is not None else repo.head_tree()).get(p)
                    if v is None:
                        repo.index.pop(p, None)
                    else:
                        repo.index[p] = v
                if worktree:
                    v = (src_tree if src_tree is not None else repo.index).get(p)
                    if v is not None or p in repo.index or src_tree is not None:
                        self._wt_write(repo, p, v)
                repo.conflicts.discard(p)
        return ""

    def _git_ls_files(self, args):
        repo = self._repo()
        return "\n".join(sorted(repo.index))

    def _git_check_ignore(self, args):
        repo = self._repo()
        verbose = "-v" in args
        rules = self._rules(repo)
        out = []
        for raw in [a for a in args if not a.startswith("-")]:
            rel = self._rel(repo, raw)
            node = self.get(raw)
            hit = ignore_rule(rules, rel, bool(node and node.is_dir))
            if hit is not None and not hit[0]:
                out.append(f".gitignore:{hit[4]}:{hit[3]}\t{raw}" if verbose else raw)
        return Res("".join(o + "\n" for o in out), 0 if out else 1)

    # ----- status / commit -----
    def _git_status(self, args):
        repo = self._repo()
        staged, unstaged, untracked = self._status_lists(repo)
        if "-s" in args or "--short" in args or "--porcelain" in args:
            codes: dict[str, list] = {}
            for p, k in staged:
                codes.setdefault(p, [" ", " "])[0] = {"new file": "A", "deleted": "D"}.get(k, "M")
            for p, k in unstaged:
                codes.setdefault(p, [" ", " "])[1] = "D" if k == "deleted" else "M"
            lines = [f"UU {p}" for p in sorted(repo.conflicts)]
            lines += [f"{''.join(c)} {p}" for p, c in sorted(codes.items())]
            lines += [f"?? {p}" for p in untracked]
            return "\n".join(lines)
        out = []
        if repo.seq and repo.seq["kind"] == "rebase":
            out.append(f"interactive rebase in progress; onto {repo.seq['onto'][:7]}")
            out.append(f"You are currently rebasing branch '{repo.seq['branch']}' on '{repo.seq['onto'][:7]}'.")
        elif repo.detached:
            out.append(f"HEAD detached at {repo.head[:7]}")
        else:
            out.append(f"On branch {repo.head}")
        up = repo.upstream.get(repo.head) if not repo.detached else None
        if up and up in repo.tracking:
            mine, theirs = repo.head_id(), repo.tracking[up]
            ahead = len(repo.ancestors(mine) - repo.ancestors(theirs))
            behind = len(repo.ancestors(theirs) - repo.ancestors(mine))
            if ahead and behind:
                out.append(f"Your branch and '{up}' have diverged,\nand have {ahead} and {behind} different commits each, respectively.")
            elif ahead:
                out.append(f"Your branch is ahead of '{up}' by {ahead} commit{'s' if ahead > 1 else ''}.")
            elif behind:
                out.append(f"Your branch is behind '{up}' by {behind} commit{'s' if behind > 1 else ''}, and can be fast-forwarded.")
            else:
                out.append(f"Your branch is up to date with '{up}'.")
        if repo.head_id() is None and not repo.detached:
            out.append("\nNo commits yet")
        if repo.merging:
            out.append("\nYou have unmerged paths." if repo.conflicts else "\nAll conflicts fixed but you are still merging.")
            out.append('  (fix conflicts and run "git commit")\n  (use "git merge --abort" to abort the merge)')
        if staged:
            out.append("\nChanges to be committed:")
            out += [f"\t{k + ':':<12}{p}" for p, k in staged]
        if repo.conflicts:
            out.append("\nUnmerged paths:\n  (use \"git add <file>...\" to mark resolution)")
            out += [f"\tboth modified:   {p}" for p in sorted(repo.conflicts)]
        if unstaged:
            out.append("\nChanges not staged for commit:")
            out += [f"\t{k + ':':<12}{p}" for p, k in unstaged]
        if untracked:
            out.append("\nUntracked files:\n  (use \"git add <file>...\" to include in what will be committed)")
            out += [f"\t{p}" for p in untracked]
        if not (staged or unstaged or untracked or repo.conflicts):
            if repo.head_id() is None:
                out.append("\nnothing to commit (create/copy files and use \"git add\" to track)")
            else:
                out.append("nothing to commit, working tree clean")
        elif not staged and not repo.conflicts:
            out.append('\nno changes added to commit (use "git add" and/or "git commit -a")' if unstaged
                       else '\nnothing added to commit but untracked files present (use "git add" to track)')
        return "\n".join(out)

    def _git_commit(self, args):
        repo = self._repo()
        msg = None
        amend = "--amend" in args
        allow_empty = "--allow-empty" in args
        no_edit = "--no-edit" in args
        paths: list[str] = []
        i = 0
        while i < len(args):
            a = args[i]
            if a in ("-m", "--message") and i + 1 < len(args):
                msg = args[i + 1] if msg is None else msg + "\n\n" + args[i + 1]
                i += 2
                continue
            if a.startswith("--message="):
                msg = a.split("=", 1)[1]
            elif a.startswith("-") and not a.startswith("--") and "m" in a[1:] and i + 1 < len(args):  # -am "msg"
                if "a" in a:
                    self._git_add(["-u"])
                msg = args[i + 1]
                i += 2
                continue
            elif a in ("-a", "--all"):
                self._git_add(["-u"])
            elif a == "--":
                pass
            elif not a.startswith("-"):
                paths.append(a)
            i += 1
        if paths and not repo.conflicts:  # git commit FILE: commit just those files, as they are on disk
            saved_index = dict(repo.index)
            head0 = repo.head_id()
            repo.index = dict(repo.commits[head0].tree) if head0 else {}
            self._git_add(paths)
            only = dict(repo.index)
            for p in set(saved_index) | set(only):
                if p in only and (repo.commits[head0].tree.get(p) if head0 else None) != only.get(p):
                    saved_index[p] = only[p]
            restore_index = saved_index
        else:
            restore_index = None
        if repo.conflicts:
            raise ShellError("error: Committing is not possible because you have unmerged files.\n"
                             "hint: Fix them up in the work tree, and then use 'git add/rm <file>'\n"
                             "fatal: Exiting because of an unresolved conflict.", 128)
        if amend and msg is None:
            msg = repo.commits[repo.head_id()].msg if repo.head_id() else None
        if msg is None and repo.merging and (no_edit or True):
            msg = repo.merging["msg"]
        if msg is None and repo.seq and repo.seq.get("msg"):
            msg = repo.seq["msg"]
        if msg is None:
            raise ShellError("Aborting commit: there's no editor in these halls. Give the message with -m \"...\"", 1)
        head = repo.head_id()
        if amend:
            if head is None:
                raise ShellError("fatal: You have nothing to amend.", 128)
            old = repo.commits[head]
            c = repo.new_commit(msg, old.parents, repo.index)
            repo.set_head(c.id, f"commit (amend): {c.title}")
        else:
            if head and repo.index == repo.commits[head].tree and not allow_empty and not repo.merging:
                staged, unstaged, untracked = self._status_lists(repo)
                text = self._git_status([])
                return Res(text + "\n", 1)
            if head is None and not repo.index and not allow_empty:
                return Res(self._git_status([]) + "\n", 1)
            parents = (head,) if head else ()
            if repo.merging:
                parents = (head, repo.merging["other"])
            c = repo.new_commit(msg, parents, repo.index)
            repo.set_head(c.id, ("commit (merge): " if repo.merging else "commit: ") + c.title)
            repo.merging = None
        if restore_index is not None:
            repo.index = restore_index
        if "-q" in args or "--quiet" in args or any(x.startswith("-") and not x.startswith("--") and "q" in x for x in args):
            return ""
        old_tree = repo.commits[c.parents[0]].tree if c.parents else {}
        changed = [p for p in set(old_tree) | set(c.tree) if old_tree.get(p) != c.tree.get(p)]
        where = repo.head[:7] if repo.detached else repo.head
        root = " (root-commit)" if not c.parents else ""
        lines = [f"[{where}{root} {c.short}] {c.title}"]
        lines.append(f" {len(changed)} file{'s' if len(changed) != 1 else ''} changed")
        for p in sorted(changed):
            if p not in old_tree:
                lines.append(f" create mode 100644 {p}")
            elif p not in c.tree:
                lines.append(f" delete mode 100644 {p}")
        return "\n".join(lines)

    # ----- history -----
    def _walk_revs(self, repo: Repo, args: list[str]) -> list[str]:
        include, exclude = [], set()
        for a in args:
            if ".." in a and not a.startswith("."):
                x, y = a.split("..", 1)
                exclude |= repo.ancestors(repo.resolve(x or "HEAD"))
                include.append(repo.resolve(y or "HEAD"))
            elif a.startswith("^"):
                exclude |= repo.ancestors(repo.resolve(a[1:]))
            else:
                include.append(repo.resolve(a))
        seen = set()
        for cid in include:
            seen |= repo.ancestors(cid)
        return sorted(seen - exclude, key=lambda c: -repo.commits[c].clock)

    def _git_log(self, args):
        repo = self._repo()
        oneline = "--oneline" in args
        graph = "--graph" in args
        limit = None
        revs, paths, author, grep = [], [], None, None
        i = 0
        while i < len(args):
            a = args[i]
            if a == "--":
                paths = args[i + 1:]
                break
            if re.fullmatch(r"-\d+", a):
                limit = int(a[1:])
            elif a in ("-n", "--max-count") and i + 1 < len(args):
                limit = int(args[i + 1])
                i += 1
            elif a.startswith("--author="):
                author = a.split("=", 1)[1]
            elif a.startswith("--grep="):
                grep = a.split("=", 1)[1]
            elif a in ("--grep", "--author") and i + 1 < len(args):
                if a == "--grep":
                    grep = args[i + 1]
                else:
                    author = args[i + 1]
                i += 1
            elif a == "--all":
                revs += list(repo.branches) + list(repo.tracking) + [repo.head_id()] if repo.head_id() else []
            elif not a.startswith("-"):
                revs.append(a)
            i += 1
        if repo.head_id() is None and not revs:
            raise ShellError(f"fatal: your current branch '{repo.head}' does not have any commits yet", 128)
        order = self._walk_revs(repo, revs or ["HEAD"])
        if paths:
            def touches(cid):
                c = repo.commits[cid]
                pt = repo.commits[c.parents[0]].tree if c.parents else {}
                return any(pt.get(p) != c.tree.get(p) for p in paths)
            order = [c for c in order if touches(c)]
        if author:
            order = [c for c in order if author.lower() in repo.commits[c].author.lower()]
        if grep:
            order = [c for c in order if grep in repo.commits[c].msg]
        if limit is not None:
            order = order[:limit]
        out, lanes = [], []
        for cid in order:
            c = repo.commits[cid]
            prefix = ""
            if graph:
                if cid not in lanes:
                    lanes.append(cid)
                k = lanes.index(cid)
                prefix = "".join("* " if j == k else "| " for j in range(len(lanes)))
            if oneline:
                out.append(f"{prefix}{c.short}{repo.decorations(cid)} {c.title}")
            else:
                out.append(f"{prefix}commit {cid}{repo.decorations(cid)}")
                pad = prefix.replace("*", "|")
                if len(c.parents) > 1:
                    out.append(f"{pad}Merge: {' '.join(p[:7] for p in c.parents)}")
                out.append(f"{pad}Author: {c.author}")
                out.append(f"{pad}Date:   {_date(c.clock)}")
                out.append(pad.rstrip())
                out += [f"{pad}    {ln}" for ln in c.msg.split("\n")]
                out.append(pad.rstrip())
            if graph:
                k = lanes.index(cid)
                if not c.parents:
                    lanes.pop(k)
                else:
                    lanes[k] = c.parents[0]
                    for p in c.parents[1:]:
                        if p not in lanes:
                            lanes.insert(k + 1, p)
                            out.append("| " * k + "|\\")
                dedup = []
                for j, ln in enumerate(lanes):
                    if ln in dedup:
                        out.append("| " * (j - 1) + "|/")
                    else:
                        dedup.append(ln)
                lanes = dedup
        if not oneline and out and out[-1] == "":
            out.pop()
        return "\n".join(out)

    def _git_show(self, args):
        repo = self._repo()
        rev = next((a for a in args if not a.startswith("-")), "HEAD")
        if ":" in rev:
            r, path = rev.split(":", 1)
            tree = repo.commits[repo.resolve(r or "HEAD")].tree
            if path not in tree:
                raise ShellError(f"fatal: path '{path}' does not exist in '{r or 'HEAD'}'", 128)
            return Res(tree[path])
        if rev in repo.tags and repo.tags[rev][1]:
            cid, tmsg = repo.tags[rev]
            head = f"tag {rev}\nTagger: {AUTHOR}\n\n{tmsg}\n\n"
        else:
            cid, head = repo.resolve(rev), ""
        c = repo.commits[cid]
        parent = repo.commits[c.parents[0]].tree if c.parents else {}
        text = (head + f"commit {cid}{repo.decorations(cid)}\nAuthor: {c.author}\nDate:   {_date(c.clock)}\n\n"
                + "".join(f"    {ln}\n" for ln in c.msg.split("\n")))
        if "--stat" in args or "--name-only" in args:
            return text + "\n" + "\n".join(p for p in sorted(set(parent) | set(c.tree)) if parent.get(p) != c.tree.get(p))
        return text + "\n" + tree_diff(parent, c.tree)

    def _git_diff(self, args):
        repo = self._repo()
        paths = []
        if "--" in args:
            k = args.index("--")
            args, paths = args[:k], args[k + 1:]
        staged = "--staged" in args or "--cached" in args
        name_only = "--name-only" in args or "--stat" in args
        revs = [a for a in args if not a.startswith("-")]
        wt = self._worktree(repo)
        files_like = [r for r in revs if not self._is_rev(repo, r)]
        revs = [r for r in revs if self._is_rev(repo, r)]
        paths += [self._rel(repo, f) for f in files_like]
        if len(revs) == 1 and ".." in revs[0]:
            x, y = revs[0].split("..", 1)
            a, b = repo.commits[repo.resolve(x or "HEAD")].tree, repo.commits[repo.resolve(y or "HEAD")].tree
        elif len(revs) >= 2:
            a, b = repo.commits[repo.resolve(revs[0])].tree, repo.commits[repo.resolve(revs[1])].tree
        elif len(revs) == 1:
            a = repo.commits[repo.resolve(revs[0])].tree
            b = dict(repo.index) if staged else {p: wt.get(p) for p in set(repo.index) | set(a) if p in wt}
        elif staged:
            a, b = repo.head_tree(), dict(repo.index)
        else:
            a = dict(repo.index)
            b = {p: wt[p] for p in repo.index if p in wt}
            for p in repo.conflicts:
                b[p] = wt.get(p)
        if name_only:
            keys = sorted(p for p in set(a) | set(b) if a.get(p) != b.get(p) and
                          (not paths or any(p == q or p.startswith(q + "/") for q in paths)))
            return "\n".join(keys)
        return Res(tree_diff(a, b, paths or None))

    def _is_rev(self, repo: Repo, r: str) -> bool:
        if ".." in r:
            return True
        try:
            repo.resolve(r)
            return self.get(posixpath.join(self.cwd, r)) is None or r in repo.branches
        except ShellError:
            return False

    def _git_blame(self, args):
        repo = self._repo()
        path = self._rel(repo, [a for a in args if not a.startswith("-")][-1])
        cid = repo.head_id()
        if cid is None or path not in repo.commits[cid].tree:
            raise ShellError(f"fatal: no such path '{path}' in HEAD", 128)
        lines = _lines(repo.commits[cid].tree[path])
        owner: list[str | None] = [None] * len(lines)
        idx = list(range(len(lines)))  # current-version line -> line index in commit `cid`
        while cid and any(o is None for o in owner):
            c = repo.commits[cid]
            here = _lines(c.tree.get(path))
            p = c.parents[0] if c.parents else None
            before = _lines(repo.commits[p].tree.get(path)) if p else []
            back = {}
            if p and path in repo.commits[p].tree:
                sm = difflib.SequenceMatcher(None, before, here, autojunk=False)
                for blk in sm.get_matching_blocks():
                    for k in range(blk.size):
                        back[blk.b + k] = blk.a + k
            for n in range(len(lines)):
                if owner[n] is None and idx[n] is not None:
                    if idx[n] in back:
                        idx[n] = back[idx[n]]
                    else:
                        owner[n] = cid
            cid = p if p and path in repo.commits[p].tree else None
        out = []
        for n, ln in enumerate(lines):
            c = repo.commits[owner[n] or repo.head_id()]
            out.append(f"{c.short} (hero 2026-12-14 {n + 1:>2}) {ln.rstrip(chr(10))}")
        return "\n".join(out)

    def _git_reflog(self, args):
        repo = self._repo()
        n = len(repo.reflog)
        return "\n".join(f"{cid[:7]} HEAD@{{{n - 1 - k}}}: {act}" for k, (cid, act) in reversed(list(enumerate(repo.reflog))))

    # ----- branches -----
    def _git_branch(self, args):
        repo = self._repo()
        flags = [a for a in args if a.startswith("-")]
        names = [a for a in args if not a.startswith("-")]
        if any(f in flags for f in ("-d", "-D", "--delete")):
            force = "-D" in flags or "--force" in flags
            out = []
            for n in names:
                if n not in repo.branches:
                    raise ShellError(f"error: branch '{n}' not found.", 1)
                if n == repo.head and not repo.detached:
                    raise ShellError(f"error: cannot delete branch '{n}' used by worktree at '{repo.root}'", 1)
                if not force and not repo.is_ancestor(repo.branches[n], repo.head_id()):
                    raise ShellError(f"error: the branch '{n}' is not fully merged.\n"
                                     f"hint: If you are sure you want to delete it, run 'git branch -D {n}'", 1)
                out.append(f"Deleted branch {n} (was {repo.branches.pop(n)[:7]}).")
            return "\n".join(out)
        if any(f in flags for f in ("-m", "-M", "--move")):
            old, new = (names if len(names) == 2 else [repo.head, names[0]])
            if old not in repo.branches and not (old == repo.head and repo.head_id() is None):
                raise ShellError(f"error: refname refs/heads/{old} not found", 1)
            if old in repo.branches:
                repo.branches[new] = repo.branches.pop(old)
            if repo.head == old and not repo.detached:
                repo.head = new
            if old in repo.upstream:
                repo.upstream[new] = repo.upstream.pop(old)
            return ""
        if any(f.startswith("--set-upstream-to") or f == "-u" for f in flags):
            up = next((f.split("=", 1)[1] for f in flags if f.startswith("--set-upstream-to=")), names[0] if names else None)
            repo.upstream[repo.head] = up
            return f"branch '{repo.head}' set up to track '{up}'."
        if names and "--merged" not in flags and "--no-merged" not in flags:
            name = names[0]
            if name in repo.branches:
                raise ShellError(f"fatal: a branch named '{name}' already exists", 128)
            if not re.fullmatch(r"[\w./-]+", name) or name.endswith("/") or ".." in name:
                raise ShellError(f"fatal: '{name}' is not a valid branch name", 128)
            start = repo.resolve(names[1]) if len(names) > 1 else repo.head_id()
            if start is None:
                raise ShellError(f"fatal: not a valid object name: '{repo.head}'", 128)
            repo.branches[name] = start
            return ""
        show = sorted(repo.branches)
        if "--merged" in flags or "--no-merged" in flags:
            target = repo.resolve(names[0]) if names else repo.head_id()
            want = "--merged" in flags
            show = [b for b in show if repo.is_ancestor(repo.branches[b], target) == want]
        out = []
        if repo.detached:
            out.append(f"* (HEAD detached at {repo.head[:7]})")
        for b in show:
            star = "* " if b == repo.head and not repo.detached else "  "
            extra = ""
            if "-v" in flags or "-vv" in flags:
                c = repo.commits[repo.branches[b]]
                up = f" [{repo.upstream[b]}]" if "-vv" in flags and b in repo.upstream else ""
                extra = f" {c.short}{up} {c.title}"
            out.append(f"{star}{b}{extra}")
        if "-a" in flags or "-r" in flags:
            if "-r" in flags:
                out = []
            out += [f"  remotes/{t}" if "-a" in flags else f"  {t}" for t in sorted(repo.tracking)]
        return "\n".join(out)

    def _checkout_to(self, repo: Repo, target: str, new_branch: str | None = None, detach: bool = False,
                     force: bool = False) -> str:
        cid = repo.resolve(target) if target else repo.head_id()
        old_tree, new_tree = repo.head_tree(), dict(repo.commits[cid].tree) if cid else {}
        wt = self._worktree(repo)
        if not force:
            dirty = [p for p in set(old_tree) | set(repo.index)
                     if (repo.index.get(p) != old_tree.get(p) or (p in repo.index and wt.get(p) != repo.index.get(p)))
                     and new_tree.get(p) != old_tree.get(p)]
            if dirty:
                raise ShellError("error: Your local changes to the following files would be overwritten by checkout:\n"
                                 + "".join(f"\t{p}\n" for p in sorted(dirty))
                                 + "Please commit your changes or stash them before you switch branches.\nAborting", 1)
            clash = [p for p in new_tree if p in wt and p not in repo.index and wt[p] != new_tree[p]]
            if clash:
                raise ShellError("error: The following untracked working tree files would be overwritten by checkout:\n"
                                 + "".join(f"\t{p}\n" for p in sorted(clash)) + "Aborting", 1)
        # carry local changes across: only paths that differ between the two commits are rewritten
        for p in set(old_tree) | set(new_tree):
            if old_tree.get(p) != new_tree.get(p) or force:
                self._wt_write(repo, p, new_tree.get(p))
                if new_tree.get(p) is None:
                    repo.index.pop(p, None)
                else:
                    repo.index[p] = new_tree[p]
        if force:
            repo.index = dict(new_tree)
        prev = repo.head if not repo.detached else None
        if new_branch:
            repo.branches[new_branch] = cid
            repo.head, repo.detached = new_branch, False
            repo.reflog.append((cid, f"checkout: moving from {prev or 'detached'} to {new_branch}"))
            msg = f"Switched to a new branch '{new_branch}'"
        elif target in repo.branches and not detach:
            repo.head, repo.detached = target, False
            repo.reflog.append((cid, f"checkout: moving from {prev or 'detached'} to {target}"))
            msg = f"Switched to branch '{target}'"
            up = repo.upstream.get(target)
            if up and up in repo.tracking and repo.tracking[up] == cid:
                msg += f"\nYour branch is up to date with '{up}'."
        else:
            repo.head, repo.detached = cid, True
            repo.reflog.append((cid, f"checkout: moving from {prev or 'detached'} to {cid[:7]}"))
            msg = (f"Note: switching to '{target}'.\n\nYou are in 'detached HEAD' state. You can look around, make "
                   f"experimental\nchanges and commit them, and you can discard any commits you make in this\n"
                   f"state without impacting any branches by switching back to a branch.\n\n"
                   f"HEAD is now at {cid[:7]} {repo.commits[cid].title}")
        if prev and prev != repo.head:
            repo.prev_branch = prev
        return msg

    def _git_checkout(self, args):
        repo = self._repo()
        if "--" in args:
            k = args.index("--")
            rev = args[k - 1] if k > 0 and not args[k - 1].startswith("-") else None
            return self._git_restore((["--source", rev] if rev else []) + ["--staged", "--worktree"] * bool(rev) + args[k + 1:])
        force = "-f" in args or "--force" in args
        if "-b" in args or "-B" in args:
            flag = "-b" if "-b" in args else "-B"
            k = args.index(flag)
            name = args[k + 1]
            start = args[k + 2] if k + 2 < len(args) and not args[k + 2].startswith("-") else None
            if name in repo.branches and flag == "-b":
                raise ShellError(f"fatal: a branch named '{name}' already exists", 128)
            return self._checkout_to(repo, start or "", new_branch=name, force=force) if start or repo.head_id() else \
                self._unborn_switch(repo, name)
        names = [a for a in args if not a.startswith("-")]
        if not names:
            raise ShellError("fatal: you must name a branch or commit", 128)
        target = names[0]
        if target == "-":
            if not repo.prev_branch:
                raise ShellError("error: there is no previous branch", 1)
            target = repo.prev_branch
        if target not in repo.branches and f"origin/{target}" in repo.tracking:
            repo.upstream[target] = f"origin/{target}"
            out = self._checkout_to(repo, f"origin/{target}", new_branch=target, force=force)
            return f"branch '{target}' set up to track 'origin/{target}'.\n" + out
        try:
            repo.resolve(target)
        except ShellError:
            node = self.get(target)
            if node is not None or target in repo.index:
                return self._git_restore([target])
            raise ShellError(f"error: pathspec '{target}' did not match any file(s) known to git", 1)
        return self._checkout_to(repo, target, force=force, detach="--detach" in args)

    def _unborn_switch(self, repo: Repo, name: str) -> str:
        repo.head, repo.detached = name, False
        return f"Switched to a new branch '{name}'"

    def _git_switch(self, args):
        repo = self._repo()
        if "-c" in args or "-C" in args or "--create" in args:
            flag = next(f for f in ("-c", "-C", "--create") if f in args)
            k = args.index(flag)
            name = args[k + 1]
            start = args[k + 2] if k + 2 < len(args) and not args[k + 2].startswith("-") else None
            if name in repo.branches and flag != "-C":
                raise ShellError(f"fatal: a branch named '{name}' already exists", 128)
            if repo.head_id() is None and not start:
                return self._unborn_switch(repo, name)
            return self._checkout_to(repo, start or "", new_branch=name)
        names = [a for a in args if not a.startswith("-")]
        if not names:
            raise ShellError("fatal: missing branch or commit argument", 128)
        target = names[0]
        if target == "-":
            if not repo.prev_branch:
                raise ShellError("fatal: there is no previous branch", 128)
            target = repo.prev_branch
        if target not in repo.branches:
            if f"origin/{target}" in repo.tracking:
                return self._git_checkout([target])
            if "--detach" in args or "-d" in args:
                return self._checkout_to(repo, target, detach=True)
            raise ShellError(f"fatal: invalid reference: {target}", 128)
        return self._checkout_to(repo, target, force="-f" in args or "--discard-changes" in args)

    # ----- merging -----
    def _require_clean_index(self, repo: Repo, what: str):
        if repo.conflicts or repo.merging or repo.seq:
            raise ShellError(f"error: You are in the middle of a {'merge' if repo.merging else repo.seq['kind'] if repo.seq else 'merge'}"
                             f" -- cannot {what}.\nfatal: finish it (or --abort) first.", 128)
        staged, unstaged, _ = self._status_lists(repo)
        if staged or unstaged:
            raise ShellError(f"error: cannot {what}: You have unstaged changes.\n"
                             "error: Please commit or stash them.", 1)

    def _apply_merge_result(self, repo: Repo, merged: dict, conflicts: dict, work: dict):
        old = repo.head_tree()
        for p in set(old) | set(merged):
            if p not in conflicts:
                self._wt_write(repo, p, merged.get(p))
        for p, text in work.items():
            self._wt_write(repo, p, text)
        repo.index = {p: v for p, v in merged.items()}
        repo.conflicts = set(conflicts)

    def _conflict_report(self, conflicts: dict) -> list[str]:
        out = []
        for p, kind in sorted(conflicts.items()):
            out.append(f"Auto-merging {p}")
            out.append(f"CONFLICT ({kind}): Merge conflict in {p}" if kind != "modify/delete"
                       else f"CONFLICT (modify/delete): {p} deleted in one branch and modified in the other.")
        return out

    def _git_merge(self, args):
        repo = self._repo()
        if "--abort" in args:
            if not repo.merging:
                raise ShellError("fatal: There is no merge to abort (MERGE_HEAD missing).", 128)
            self._set_tree(repo, repo.head_tree(), old={**self._worktree(repo)})
            repo.merging, repo.conflicts = None, set()
            return ""
        if "--continue" in args:
            return self._git_commit(["--no-edit"])
        no_ff = "--no-ff" in args
        ff_only = "--ff-only" in args
        squash = "--squash" in args
        msg = None
        if "-m" in args:
            msg = args[args.index("-m") + 1]
        names = [a for a in args if not a.startswith("-") and a != msg]
        if not names:
            up = repo.upstream.get(repo.head)
            if not up:
                raise ShellError("fatal: No remote for the current branch.", 128)
            names = [up]
        label = names[0]
        other = repo.resolve(label)
        self._require_clean_index(repo, "merge")
        head = repo.head_id()
        if head is None:
            self._set_tree(repo, repo.commits[other].tree, old={})
            repo.set_head(other, f"merge {label}: Fast-forward")
            return f"Fast-forward"
        if repo.is_ancestor(other, head):
            return "Already up to date."
        theirs_tree = repo.commits[other].tree
        if repo.is_ancestor(head, other) and not no_ff and not squash:
            changed = sorted(p for p in set(repo.head_tree()) | set(theirs_tree) if repo.head_tree().get(p) != theirs_tree.get(p))
            self._checkout_tree_ff(repo, theirs_tree)
            repo.set_head(other, f"merge {label}: Fast-forward")
            return (f"Updating {head[:7]}..{other[:7]}\nFast-forward\n"
                    + "\n".join(f" {p}" for p in changed)
                    + f"\n {len(changed)} file{'s' if len(changed) != 1 else ''} changed")
        if ff_only:
            raise ShellError("hint: Diverging branches can't be fast-forwarded, you need to either:\n"
                             "hint:\thint:   git merge --no-ff\nhint: or:\nhint:   git rebase\n"
                             "fatal: Not possible to fast-forward, aborting.", 128)
        base = repo.merge_base(head, other)
        base_tree = repo.commits[base].tree if base else {}
        merged, conflicts, work = merge_trees(base_tree, repo.head_tree(), theirs_tree, "HEAD", label)
        default_msg = f"Merge branch '{label}'" + (f" into {repo.head}" if repo.head not in ("main", "master") and not repo.detached else "")
        if label.startswith("origin/"):
            default_msg = f"Merge remote-tracking branch '{label}'"
        self._apply_merge_result(repo, merged, conflicts, work)
        out = self._conflict_report(conflicts)
        if squash:
            repo.conflicts = set(conflicts)
            return "\n".join(out + ["Squash commit -- not updating HEAD",
                                    "Automatic merge went well; stopped before committing as requested" if not conflicts
                                    else "Automatic merge failed; fix conflicts and then commit the result."])
        repo.merging = {"other": other, "label": label, "msg": msg or default_msg}
        if conflicts:
            return Res("\n".join(out + ["Automatic merge failed; fix conflicts and then commit the result."]) + "\n", 1)
        c = repo.new_commit(repo.merging["msg"], (head, other), merged)
        repo.set_head(c.id, f"merge {label}: Merge made by the 'ort' strategy.")
        repo.merging = None
        return "\n".join(out + ["Merge made by the 'ort' strategy."])

    def _checkout_tree_ff(self, repo: Repo, tree: dict):
        old = repo.head_tree()
        for p in set(old) | set(tree):
            if old.get(p) != tree.get(p):
                self._wt_write(repo, p, tree.get(p))
        repo.index = dict(tree)

    # ----- replaying commits: rebase, cherry-pick, revert -----
    def _replay(self, repo: Repo, todo: list[str], kind: str) -> str:
        """Apply commits one by one on top of HEAD. Stops at a conflict, saving the rest in repo.seq."""
        out = []
        while todo:
            cid = todo.pop(0)
            c = repo.commits[cid]
            head = repo.head_id()
            if kind == "revert":
                base, theirs = c.tree, repo.commits[c.parents[0]].tree if c.parents else {}
                msg = f'Revert "{c.title}"\n\nThis reverts commit {cid}.'
            else:
                base, theirs = (repo.commits[c.parents[0]].tree if c.parents else {}), c.tree
                msg = c.msg
            merged, conflicts, work = merge_trees(base, repo.head_tree(), theirs, "HEAD",
                                                  f"{cid[:7]} ({c.title})")
            self._apply_merge_result(repo, merged, conflicts, work)
            if conflicts:
                repo.seq["todo"] = todo
                repo.seq["msg"] = msg
                repo.seq["current"] = cid
                out += self._conflict_report(conflicts)
                verb = {"rebase": "could not apply", "cherry-pick": "could not apply", "revert": "could not revert"}[kind]
                out.append(f"error: {verb} {cid[:7]}... {c.title}")
                out.append('hint: Resolve all conflicts manually, mark them as resolved with\n'
                           'hint: "git add/rm <conflicted_files>", then run "git '
                           f'{kind} --continue".\nhint: To abort and get back to the state before, run "git {kind} --abort".')
                return Res("\n".join(out) + "\n", 1)
            if head and merged == repo.commits[head].tree and kind == "rebase":
                continue  # its change is already there: dropped, as git does
            new = repo.new_commit(msg, (head,) if head else (), merged)
            repo.set_head(new.id, f"{kind}: {new.title}")
            if kind != "rebase":
                out.append(f"[{repo.head if not repo.detached else repo.head[:7]} {new.short}] {new.title}")
        return self._finish_seq(repo, out)

    def _finish_seq(self, repo: Repo, out: list[str]) -> str:
        seq, repo.seq = repo.seq, None
        if seq and seq["kind"] == "rebase":
            tip = repo.head_id()
            repo.head, repo.detached = seq["branch"], False
            repo.branches[seq["branch"]] = tip
            repo.reflog.append((tip, f"rebase (finish): returning to refs/heads/{seq['branch']}"))
            out.append(f"Successfully rebased and updated refs/heads/{seq['branch']}.")
        return "\n".join(out)

    def _seq_control(self, repo: Repo, args, kind: str):
        if not repo.seq or repo.seq["kind"] != kind:
            raise ShellError(f"error: no {kind} in progress", 128)
        if "--abort" in args:
            seq, repo.seq = repo.seq, None
            self._set_tree(repo, repo.commits[seq["orig"]].tree, old={**self._worktree(repo)})
            if kind == "rebase":
                repo.head, repo.detached = seq["branch"], False
                repo.branches[seq["branch"]] = seq["orig"]
            else:
                repo.set_head(seq["orig"], f"{kind}: abort")
            repo.conflicts = set()
            return ""
        if "--skip" in args:
            repo.conflicts = set()
            self._set_tree(repo, repo.head_tree(), old={**self._worktree(repo)})
            return self._replay(repo, repo.seq["todo"], kind)
        if repo.conflicts:
            raise ShellError("error: you need to resolve all merge conflicts first.\n"
                             "hint: edit the files, then 'git add' them.", 1)
        head = repo.head_id()
        if head is None or repo.index != repo.commits[head].tree:
            c = repo.new_commit(repo.seq["msg"], (head,) if head else (), repo.index)
            repo.set_head(c.id, f"{kind} (continue): {c.title}")
        return self._replay(repo, repo.seq["todo"], kind)

    def _git_rebase(self, args):
        repo = self._repo()
        if any(a in args for a in ("--continue", "--abort", "--skip")):
            return self._seq_control(repo, args, "rebase")
        if "-i" in args or "--interactive" in args:
            raise ShellError("Interactive rebase opens an editor, and there are none in these halls.\n"
                             "(Use git rebase BRANCH, git cherry-pick, or git reset --soft to reshape history.)", 1)
        names = [a for a in args if not a.startswith("-")]
        onto_name = names[0] if names else repo.upstream.get(repo.head)
        if not onto_name:
            raise ShellError("fatal: There is no tracking information for the current branch.\n"
                             "Please specify which branch you want to rebase against.", 128)
        if repo.detached:
            raise ShellError("fatal: rebase needs a branch: switch to one first.", 128)
        self._require_clean_index(repo, "rebase")
        onto = repo.resolve(onto_name)
        head = repo.head_id()
        if repo.is_ancestor(head, onto):  # nothing of ours: just fast-forward
            if head == onto:
                return "Current branch " + repo.head + " is up to date."
            self._checkout_tree_ff(repo, repo.commits[onto].tree)
            repo.set_head(onto, f"rebase: fast-forward to {onto_name}")
            return f"Successfully rebased and updated refs/heads/{repo.head}."
        if repo.is_ancestor(onto, head):
            return f"Current branch {repo.head} is up to date."
        mine = [c for c in self._walk_revs(repo, [f"{onto_name}..HEAD"]) if len(repo.commits[c].parents) < 2]
        mine.sort(key=lambda c: repo.commits[c].clock)
        repo.seq = {"kind": "rebase", "orig": head, "branch": repo.head, "onto": onto, "todo": []}
        self._checkout_tree_ff(repo, repo.commits[onto].tree)
        repo.head, repo.detached = onto, True
        repo.reflog.append((onto, f"rebase (start): checkout {onto_name}"))
        return self._replay(repo, mine, "rebase")

    def _git_cherry_pick(self, args):
        repo = self._repo()
        if any(a in args for a in ("--continue", "--abort", "--skip")):
            return self._seq_control(repo, args, "cherry-pick")
        revs = [a for a in args if not a.startswith("-")]
        if not revs:
            raise ShellError("usage: git cherry-pick <commit>...", 129)
        self._require_clean_index(repo, "cherry-pick")
        todo = []
        for r in revs:
            todo += self._walk_revs(repo, [r])[::-1] if ".." in r else [repo.resolve(r)]
        repo.seq = {"kind": "cherry-pick", "orig": repo.head_id(), "branch": repo.head, "todo": []}
        return self._replay(repo, todo, "cherry-pick")

    def _git_revert(self, args):
        repo = self._repo()
        if any(a in args for a in ("--continue", "--abort", "--skip")):
            return self._seq_control(repo, args, "revert")
        revs = [a for a in args if not a.startswith("-")]
        if not revs:
            raise ShellError("usage: git revert <commit>...", 129)
        self._require_clean_index(repo, "revert")
        todo = [repo.resolve(r) for r in revs]
        for cid in todo:
            if len(repo.commits[cid].parents) > 1 and "-m" not in args:
                raise ShellError(f"error: commit {cid[:7]} is a merge but no -m option was given.", 128)
        repo.seq = {"kind": "revert", "orig": repo.head_id(), "branch": repo.head, "todo": []}
        return self._replay(repo, todo, "revert")

    def _git_reset(self, args):
        repo = self._repo()
        mode = "--mixed"
        for m in ("--soft", "--mixed", "--hard"):
            if m in args:
                mode = m
        rest = [a for a in args if not a.startswith("--")]
        paths = []
        if "--" in args:
            k = args.index("--")
            paths = args[k + 1:]
            rest = [a for a in args[:k] if not a.startswith("-")]
        rev = None
        for a in rest:
            if rev is None and not paths and self._is_rev(repo, a):
                rev = a
            else:
                paths.append(a)
        if paths:  # unstage
            tree = repo.commits[repo.resolve(rev)].tree if rev else repo.head_tree()
            for raw in paths:
                rel = self._rel(repo, raw)
                for p in [p for p in set(repo.index) | set(tree) if p == rel or p.startswith(rel + "/")]:
                    if p in tree:
                        repo.index[p] = tree[p]
                    else:
                        repo.index.pop(p, None)
            _, unstaged, _ = self._status_lists(repo)
            return ("Unstaged changes after reset:\n" + "\n".join(f"M\t{p}" for p, _ in unstaged)) if unstaged else ""
        target = repo.resolve(rev or "HEAD")
        tree = repo.commits[target].tree
        old = repo.head_tree()
        repo.set_head(target, f"reset: moving to {rev or 'HEAD'}")
        repo.merging, repo.seq = None, None
        if mode in ("--mixed", "--hard"):
            repo.index = dict(tree)
            repo.conflicts = set()
        if mode == "--hard":
            wt = self._worktree(repo)
            for p in set(old) | set(tree) | {p for p in wt if p in old}:
                if p in tree or p in old:
                    self._wt_write(repo, p, tree.get(p))
            return f"HEAD is now at {target[:7]} {repo.commits[target].title}"
        if mode == "--mixed":
            _, unstaged, _ = self._status_lists(repo)
            return ("Unstaged changes after reset:\n" + "\n".join(f"M\t{p}" for p, _ in unstaged)) if unstaged else ""
        return ""

    def _git_clean(self, args):
        repo = self._repo()
        if not any(f in args for f in ("-f", "-n", "--dry-run", "-fd", "-df", "-nd", "-dn")):
            raise ShellError("fatal: clean.requireForce is true and -f not given: refusing to clean", 128)
        dry = any(f in args for f in ("-n", "--dry-run", "-nd", "-dn"))
        rules = self._rules(repo)
        _, _, untracked = self._status_lists(repo)
        if "-x" in args:
            untracked = sorted(p for p in self._worktree(repo) if p not in repo.index)
        out = []
        for p in untracked:
            out.append(("Would remove " if dry else "Removing ") + p)
            if not dry:
                self._wt_write(repo, p, None)
        return "\n".join(out)

    # ----- stash -----
    def _git_stash(self, args):
        repo = self._repo()
        sub = args[0] if args and not args[0].startswith("-") else "push"
        rest = args[1:] if args and not args[0].startswith("-") else args
        if sub in ("push", "save"):
            staged, unstaged, untracked = self._status_lists(repo)
            include_untracked = "-u" in rest or "--include-untracked" in rest
            if not staged and not unstaged and not (include_untracked and untracked):
                return "No local changes to save"
            wt = self._worktree(repo)
            saved_wt = {p: wt.get(p) for p in set(repo.index) | set(repo.head_tree())}
            if include_untracked:
                saved_wt.update({p: wt[p] for p in untracked})
            msg = rest[rest.index("-m") + 1] if "-m" in rest else (repo.commits[repo.head_id()].title if repo.head_id() else "")
            where = repo.head if not repo.detached else "(no branch)"
            repo.stash.insert(0, {"base": repo.head_tree(), "index": dict(repo.index), "wt": saved_wt,
                                  "msg": f"On {where}: {msg}" if "-m" in rest else
                                  f"WIP on {where}: {repo.head_id()[:7] if repo.head_id() else ''} {msg}"})
            if include_untracked:
                for p in untracked:
                    self._wt_write(repo, p, None)
            self._set_tree(repo, repo.head_tree(), old={p: wt.get(p) for p in saved_wt})
            return f"Saved working directory and index state {repo.stash[0]['msg']}"
        if sub == "list":
            return "\n".join(f"stash@{{{k}}}: {s['msg']}" for k, s in enumerate(repo.stash))
        if sub in ("pop", "apply", "drop", "show"):
            k = 0
            if rest and re.fullmatch(r"stash@\{\d+\}", rest[0]):
                k = int(re.findall(r"\d+", rest[0])[0])
            if k >= len(repo.stash):
                raise ShellError("error: No stash entries found." if not repo.stash else f"error: stash@{{{k}}} is not a valid reference", 1)
            s = repo.stash[k]
            if sub == "show":
                return tree_diff(s["base"], {p: v for p, v in s["wt"].items() if v is not None})
            if sub == "drop":
                repo.stash.pop(k)
                return f"Dropped stash@{{{k}}}"
            wt = self._worktree(repo)
            theirs = {p: v for p, v in s["wt"].items() if v is not None}
            ours = {**repo.head_tree(), **{p: wt[p] for p in wt if p not in repo.head_tree()}}
            merged, conflicts, work = merge_trees(s["base"], repo.head_tree(), theirs, "Updated upstream", "Stashed changes")
            for p in set(repo.head_tree()) | set(merged) | set(theirs):
                v = work.get(p, merged.get(p))
                if wt.get(p) != v and (p in theirs or p in repo.head_tree()):
                    self._wt_write(repo, p, v)
            for p, v in s["index"].items():
                if s["base"].get(p) != v and p not in conflicts:
                    repo.index[p] = merged.get(p, v)
            repo.conflicts |= set(conflicts)
            out = self._conflict_report(conflicts)
            if conflicts:
                out.append("The stash entry is kept in case you need it again.")
                return Res("\n".join(out) + "\n", 1)
            if sub == "pop":
                repo.stash.pop(k)
                out.append(f"Dropped refs/stash@{{{k}}}")
            return "\n".join(out + [self._git_status([])])
        if sub == "clear":
            repo.stash = []
            return ""
        raise ShellError(f"error: unknown stash subcommand '{sub}'", 129)

    # ----- tags -----
    def _git_tag(self, args):
        repo = self._repo()
        if not args or args == ["-l"] or args == ["--list"]:
            return "\n".join(sorted(repo.tags))
        if "-d" in args:
            out = []
            for n in [a for a in args if a != "-d"]:
                if n not in repo.tags:
                    raise ShellError(f"error: tag '{n}' not found.", 1)
                out.append(f"Deleted tag '{n}' (was {repo.tags.pop(n)[0][:7]})")
            return "\n".join(out)
        msg = None
        if "-m" in args:
            msg = args[args.index("-m") + 1]
        names = [a for a in args if not a.startswith("-") and a != msg]
        if ("-a" in args or "-s" in args) and msg is None:
            raise ShellError("Aborting tag: there's no editor in these halls. Give the message with -m \"...\"", 1)
        name = names[0]
        if name in repo.tags and "-f" not in args:
            raise ShellError(f"fatal: tag '{name}' already exists", 128)
        target = repo.resolve(names[1]) if len(names) > 1 else repo.head_id()
        if target is None:
            raise ShellError("fatal: Failed to resolve 'HEAD' as a valid ref.", 128)
        repo.tags[name] = (target, msg)
        return ""

    # ----- remotes -----
    def _git_remote(self, args):
        repo = self._repo()
        if not args or args == ["-v"]:
            if "-v" in args:
                return "\n".join(f"{n}\t{r.url} (fetch)\n{n}\t{r.url} (push)" for n, r in sorted(repo.remotes.items()))
            return "\n".join(sorted(repo.remotes))
        if args[0] == "add" and len(args) >= 3:
            if args[1] in repo.remotes:
                raise ShellError(f"error: remote {args[1]} already exists.", 3)
            repo.remotes[args[1]] = Remote(args[2])
            return ""
        if args[0] in ("remove", "rm") and len(args) >= 2:
            repo.remotes.pop(args[1], None)
            for t in [t for t in repo.tracking if t.startswith(args[1] + "/")]:
                repo.tracking.pop(t)
            return ""
        if args[0] == "get-url" and len(args) >= 2:
            return repo.remotes[args[1]].url
        if args[0] == "set-url" and len(args) >= 3:
            repo.remotes[args[1]].url = args[2]
            return ""
        raise ShellError("usage: git remote [-v] | add <name> <url> | remove <name>", 129)

    def _remote(self, repo: Repo, name: str) -> Remote:
        if name not in repo.remotes:
            raise ShellError(f"fatal: '{name}' does not appear to be a git repository\n"
                             "fatal: Could not read from remote repository.", 128)
        return repo.remotes[name]

    def _git_fetch(self, args):
        repo = self._repo()
        names = [a for a in args if not a.startswith("-")]
        out = []
        for rname in ([names[0]] if names else sorted(repo.remotes)):
            r = self._remote(repo, rname)
            for b, cid in sorted(r.branches.items()):
                key = f"{rname}/{b}"
                old = repo.tracking.get(key)
                if old != cid:
                    out.append(f"   {old[:7]}..{cid[:7]}  {b:<10} -> {key}" if old else f" * [new branch]      {b:<10} -> {key}")
                    repo.tracking[key] = cid
            for t, v in r.tags.items():
                if t not in repo.tags:
                    repo.tags[t] = v
                    out.append(f" * [new tag]         {t:<10} -> {t}")
        if out:
            return "From " + (repo.remotes[names[0]].url if names else next(iter(repo.remotes.values())).url) + "\n" + "\n".join(out)
        return ""

    def _git_pull(self, args):
        repo = self._repo()
        if repo.detached:
            raise ShellError("You are not currently on a branch.", 1)
        names = [a for a in args if not a.startswith("-")]
        rname = names[0] if names else (repo.upstream.get(repo.head, "origin/").split("/")[0] or "origin")
        if not names and repo.head not in repo.upstream:
            raise ShellError("There is no tracking information for the current branch.\n"
                             "Please specify which branch you want to merge with.\n\n"
                             f"    git pull origin {repo.head}\n\nIf you wish to set tracking information:\n\n"
                             f"    git branch --set-upstream-to=origin/{repo.head} {repo.head}", 1)
        branch = names[1] if len(names) > 1 else repo.upstream.get(repo.head, f"{rname}/{repo.head}").split("/", 1)[1]
        fetched = self._git_fetch([rname])
        target = f"{rname}/{branch}"
        if target not in repo.tracking:
            raise ShellError(f"fatal: couldn't find remote ref {branch}", 128)
        if "--rebase" in args or "-r" in args:
            res = self._git_rebase([target])
        else:
            res = self._git_merge([target] + (["--ff-only"] if "--ff-only" in args else []))
        if isinstance(res, Res):
            return Res((fetched + "\n" if fetched else "") + res.text, res.status)
        return (fetched + "\n" if fetched else "") + res

    def _git_push(self, args):
        repo = self._repo()
        if "--follow-tags" in args:  # push, then any annotated tags on the commits now on the remote
            res = self._git_push([a for a in args if a != "--follow-tags"])
            text = res.text if isinstance(res, Res) else res
            if isinstance(res, Res) and res.status:
                return res
            names = [a for a in args if not a.startswith("-")]
            r = self._remote(repo, names[0] if names else "origin")
            tips = list(r.branches.values())
            new = [t for t, (cid, msg) in repo.tags.items() if msg and t not in r.tags
                   and any(repo.is_ancestor(cid, tip) for tip in tips)]
            for t in new:
                r.tags[t] = repo.tags[t]
            return text + "".join(f"\n * [new tag]         {t} -> {t}" for t in sorted(new))
        force = any(a in args for a in ("-f", "--force", "--force-with-lease"))
        set_up = "-u" in args or "--set-upstream" in args
        names = [a for a in args if not a.startswith("-")]
        if "--tags" in args:
            r = self._remote(repo, names[0] if names else "origin")
            new = [t for t in repo.tags if t not in r.tags]
            for t in new:
                r.tags[t] = repo.tags[t]
            return f"To {r.url}\n" + "\n".join(f" * [new tag]         {t} -> {t}" for t in sorted(new)) if new else "Everything up-to-date"
        if not names:
            if repo.detached:
                raise ShellError("fatal: You are not currently on a branch.", 128)
            up = repo.upstream.get(repo.head)
            if not up:
                raise ShellError(f"fatal: The current branch {repo.head} has no upstream branch.\n"
                                 "To push the current branch and set the remote as upstream, use\n\n"
                                 f"    git push --set-upstream origin {repo.head}\n", 128)
            rname, branch = up.split("/", 1)
            names = [rname, branch]
        rname = names[0]
        r = self._remote(repo, rname)
        refs = names[1:] or ([repo.head] if not repo.detached else [])
        out = [f"To {r.url}"]
        for ref in refs:
            src, _, dst = ref.partition(":")
            dst = dst or src
            if src in repo.tags:
                r.tags[src] = repo.tags[src]
                out.append(f" * [new tag]         {src} -> {dst}")
                continue
            if src == "" and dst:  # git push origin :branch deletes it
                r.branches.pop(dst, None)
                repo.tracking.pop(f"{rname}/{dst}", None)
                out.append(f" - [deleted]         {dst}")
                continue
            local = repo.resolve(src)
            remote_tip = r.branches.get(dst)
            if remote_tip == local:
                out.append("Everything up-to-date")
                continue
            if remote_tip and not repo.is_ancestor(remote_tip, local) and not force:
                return Res("\n".join(out + [f" ! [rejected]        {src} -> {dst} (fetch first)",
                                            f"error: failed to push some refs to '{r.url}'",
                                            "hint: Updates were rejected because the remote contains work that you do not",
                                            "hint: have locally. Integrate the remote changes (e.g. 'git pull ...')",
                                            "hint: before pushing again."]) + "\n", 1)
            if remote_tip is None:
                out.append(f" * [new branch]      {src} -> {dst}")
            elif force and not repo.is_ancestor(remote_tip, local):
                out.append(f" + {remote_tip[:7]}...{local[:7]} {src} -> {dst} (forced update)")
            else:
                out.append(f"   {remote_tip[:7]}..{local[:7]}  {src} -> {dst}")
            r.branches[dst] = local
            repo.tracking[f"{rname}/{dst}"] = local
            if set_up:
                repo.upstream[src] = f"{rname}/{dst}"
                out.append(f"branch '{src}' set up to track '{rname}/{dst}'.")
        return "\n".join(out)

    def _git_clone(self, args):
        names = [a for a in args if not a.startswith("-")]
        if not names:
            raise ShellError("fatal: You must specify a repository to clone.", 128)
        url = names[0]
        src = self.__dict__.get("git_servers", {}).get(url)
        if src is None:
            raise ShellError(f"fatal: repository '{url}' not found", 128)
        dest = names[1] if len(names) > 1 else posixpath.basename(url.rstrip("/")).removesuffix(".git")
        root = self.abspath(dest)
        if self.get(root) is not None and self.get(root).children:
            raise ShellError(f"fatal: destination path '{dest}' already exists and is not an empty directory.", 128)
        out = self._git_init([root])
        repo = self.repos[root]
        repo.commits = src.commits  # the server's history is shared, as fetched objects are
        r = Remote(url, dict(src.branches), dict(src.tags))
        repo.remotes["origin"] = r
        for b, cid in r.branches.items():
            repo.tracking[f"origin/{b}"] = cid
        repo.tags = dict(r.tags)
        head = "main" if "main" in r.branches else next(iter(r.branches), None)
        if head:
            repo.branches[head] = r.branches[head]
            repo.head = head
            repo.upstream[head] = f"origin/{head}"
            self._set_tree(repo, repo.commits[r.branches[head]].tree, old={})
        repo.clock = max((c.clock for c in repo.commits.values()), default=0)
        return f"Cloning into '{dest}'..."


# ---------------------------------------------------------------- building and checking repositories
def setup_repo(fs, spec: dict):
    """Build a repository from a challenge's `setup: git:` block.

    git:
      path: /home/hero/ledger         the repo's folder (default /home/hero/repo)
      commits:                        made in order; each on `branch` (created from `from` if new)
        - {msg: "Add ledger", files: {ledger.txt: "..."}}           files: path -> content (null deletes)
        - {branch: feature, from: main, msg: "...", files: {...}}
        - {merge: feature, into: main}                             a merge commit (clean merges only)
      head: main                      the branch checked out at the end
      tags: {v1.0: main}              (or {v1.0: {at: main, msg: "Release"}})
      remote: true                    an `origin` with every branch as it stands now
      remote_commits: [...]           extra commits that only the remote has (someone else pushed)
      remote_branches: [main]         only these branches exist on origin (default: all)
      after: [...]                    local commits made after the remote was set up (not pushed yet)
      upstream: true                  local branches track origin/<same name>
      fetched: false                  whether origin/* refs already know remote_commits
      server: {url: ..., ...}         make a repository that `git clone URL` can copy
      worktree: {path: content}       uncommitted edits after everything else (null deletes)
      staged: {path: content}         edits that are also staged
      stash: [{msg: "...", files: {...}}]
    """
    root = fs.abspath(spec.get("path", "/home/hero/repo"))
    fs._git_init([root])
    repo = fs.repos[root]
    repo.branches = {}
    first = spec.get("branch", "main")
    repo.head = first

    def commit_on(branch, msg, files, start=None):
        if branch not in repo.branches:
            if start is not None:
                repo.branches[branch] = repo.resolve(start)
        parent = repo.branches.get(branch)
        tree = dict(repo.commits[parent].tree) if parent else {}
        for p, v in (files or {}).items():
            if v is None:
                tree.pop(p, None)
            else:
                tree[p] = str(v)
        c = repo.new_commit(msg, (parent,) if parent else (), tree)
        repo.branches[branch] = c.id
        return c

    for item in spec.get("commits", []) or []:
        if "merge" in item:
            into = item.get("into", first)
            a, b = repo.branches[into], repo.resolve(item["merge"])
            base = repo.merge_base(a, b)
            merged, conflicts, _ = merge_trees(repo.commits[base].tree if base else {}, repo.commits[a].tree,
                                               repo.commits[b].tree, "HEAD", item["merge"])
            assert not conflicts, f"setup merge of {item['merge']} conflicts"
            c = repo.new_commit(item.get("msg", f"Merge branch '{item['merge']}'"), (a, b), merged)
            repo.branches[into] = c.id
            continue
        commit_on(item.get("branch", first), item["msg"], item.get("files"), item.get("from"))
    head = spec.get("head", first)
    if head in repo.branches or not repo.branches:
        repo.head = head
    repo.detached = False
    if spec.get("detached"):
        repo.head, repo.detached = repo.resolve(spec["detached"]), True
    for name, at in (spec.get("tags") or {}).items():
        if isinstance(at, dict):
            repo.tags[name] = (repo.resolve(at["at"]), at.get("msg"))
        else:
            repo.tags[name] = (repo.resolve(at), None)
    if spec.get("remote") or spec.get("remote_commits"):
        url = spec.get("url", "git@tallow.port:forge/" + posixpath.basename(root) + ".git")
        keep = spec.get("remote_branches")
        r = Remote(url, {b: c for b, c in repo.branches.items() if keep is None or b in keep}, {})
        repo.remotes["origin"] = r
        for b, cid in r.branches.items():
            repo.tracking[f"origin/{b}"] = cid
        if spec.get("upstream", True):
            for b in r.branches:
                repo.upstream[b] = f"origin/{b}"
        saved = dict(repo.branches)
        for item in spec.get("remote_commits", []) or []:
            b = item.get("branch", first)
            repo.branches[b] = r.branches.get(b) or repo.branches.get(b)
            c = commit_on(b, item["msg"], item.get("files"), item.get("from"))
            r.branches[b] = c.id
        repo.branches = saved
        if spec.get("fetched"):
            for b, cid in r.branches.items():
                repo.tracking[f"origin/{b}"] = cid
    for item in spec.get("after", []) or []:  # local commits made after the remote was set up
        commit_on(item.get("branch", repo.head if not repo.detached else first), item["msg"], item.get("files"),
                  item.get("from"))
    if spec.get("server"):
        srv = Repo(root, commits=repo.commits, branches=dict(repo.branches), tags=dict(repo.tags))
        fs.__dict__.setdefault("git_servers", {})[spec["server"]] = srv
        del fs.repos[root]
        node, name = fs._parent(root)
        node.children.pop(name, None)
        return
    tree = repo.head_tree()
    repo.index = dict(tree)
    for p, v in tree.items():
        fs._wt_write(repo, p, v)
    for st in spec.get("stash", []) or []:
        for p, v in st["files"].items():
            fs._wt_write(repo, p, v)
        fs._git_stash(["push", "-m", st["msg"]])
    for p, v in (spec.get("staged") or {}).items():
        fs._wt_write(repo, p, v)
        if v is None:
            repo.index.pop(p, None)
        else:
            repo.index[p] = str(v)
    for p, v in (spec.get("worktree") or {}).items():
        fs._wt_write(repo, p, None if v is None else str(v))
    repo.reflog = [(repo.head_id(), "clone: from the setup")] if repo.head_id() else []


def _msgs(repo: Repo, cid: str | None) -> list[str]:
    return [repo.commits[c].msg for c in repo.ancestors(cid)] if cid else []


def check_git(fs, spec: dict) -> tuple[bool, str]:
    """Check a repository against a challenge's `check: git:` block.

    git:
      repo: /home/hero/ledger           (default: the only repository)
      head: main / detached: true
      branches: [a, b]   no_branches: [c]
      branch:
        main: {has: ["Add ledger"], lacks: ["WIP"], count: 3, linear: true, merges: 1,
               tip: "msg", files: {path: "text"}, no_files: [path], contains: other-branch,
               same_as: other-branch, not_same_as: other, parent_count: 2}
      clean: true                       nothing staged or modified, no conflicts
      staged: [paths]   unstaged: [paths]   tracked: [paths]   untracked: [paths]   ignored: [paths]
      not_tracked: [paths]   no_conflicts: true
      tags: {v1.0: "message of the tagged commit" or true}   annotated: [v1.0]
      remote: {main: {...same keys as branch...}}   remote_tags: [v1.0]
      upstream: {feature: origin/feature}
      stash: 0
      worktree: {path: "text"}           working-tree content
    """
    if not fs.repos:
        return False, "There's no repository here yet (git init)."
    repo = fs.repos.get(fs.abspath(spec["repo"])) if spec.get("repo") else next(iter(fs.repos.values()))
    if repo is None:
        return False, f"There's no repository at {spec['repo']}."
    if "head" in spec and (repo.detached or repo.head != spec["head"]):
        return False, f"You should be on the branch {spec['head']}."
    if "detached" in spec and repo.detached != bool(spec["detached"]):
        return False, "HEAD should be detached." if spec["detached"] else "HEAD is detached: switch to a branch."
    for b in spec.get("branches", []) or []:
        if b not in repo.branches:
            return False, f"There's no branch called {b}."
    for b in spec.get("no_branches", []) or []:
        if b in repo.branches:
            return False, f"The branch {b} should be gone."

    def check_ref(label, cid, want, where):
        if cid is None:
            return False, f"{label} has no commits."
        msgs = _msgs(repo, cid)
        anc = repo.ancestors(cid)
        for m in want.get("has", []) or []:
            if not any(m in x for x in msgs):
                return False, f"{label} doesn't have the commit \"{m}\"."
        for m in want.get("lacks", []) or []:
            if any(m in x for x in msgs):
                return False, f"{label} still has the commit \"{m}\"."
        if "count" in want and len(anc) != int(want["count"]):
            return False, f"{label} has {len(anc)} commits, not {want['count']}."
        if "min_count" in want and len(anc) < int(want["min_count"]):
            return False, f"{label} should have at least {want['min_count']} commits."
        merges = sum(len(repo.commits[c].parents) > 1 for c in anc)
        if want.get("linear") and merges:
            return False, f"{label}'s history isn't a straight line: it has a merge commit."
        if "merges" in want and merges != int(want["merges"]):
            return False, f"{label} has {merges} merge commit(s), not {want['merges']}."
        tip = repo.commits[cid]
        if "tip" in want and want["tip"] not in tip.msg:
            return False, f"The newest commit on {label} should be \"{want['tip']}\"."
        if "parent_count" in want and len(tip.parents) != int(want["parent_count"]):
            return False, f"The newest commit on {label} has {len(tip.parents)} parent(s), not {want['parent_count']}."
        for p, text in (want.get("files") or {}).items():
            if p not in tip.tree or str(text) not in tip.tree[p]:
                return False, f"{p} on {label} doesn't hold what it should."
        for p, text in (want.get("files_exclude") or {}).items():
            if p in tip.tree and str(text) in tip.tree[p]:
                return False, f"{p} on {label} still holds \"{text}\"."
        for p in want.get("no_files", []) or []:
            if p in tip.tree:
                return False, f"{p} should not be committed on {label}."
        if "<<<<<<<" in "".join(tip.tree.values()):
            return False, f"Conflict markers (<<<<<<<) were committed on {label}."
        if "contains" in want and want["contains"] in repo.branches and repo.branches[want["contains"]] not in anc:
            return False, f"{label} doesn't contain everything on {want['contains']}."
        if "same_as" in want:
            other = repo.branches.get(want["same_as"])
            if other != cid:
                return False, f"{label} should point at the same commit as {want['same_as']}."
        if "not_same_as" in want and repo.branches.get(want["not_same_as"]) == cid:
            return False, f"{label} still points at the same commit as {want['not_same_as']}."
        if "rewritten" in want and want["rewritten"] in where:
            return False, f"{label} should have new commits, not the originals."
        return True, ""

    for b, want in (spec.get("branch") or {}).items():
        if b not in repo.branches:
            return False, f"There's no branch called {b}."
        ok, why = check_ref(b, repo.branches[b], want or {}, set())
        if not ok:
            return ok, why
    for b, want in (spec.get("remote") or {}).items():
        r = repo.remotes.get("origin")
        if r is None or b not in r.branches:
            return False, f"origin has no branch called {b}: push it."
        if (want or {}).get("same_as_local") and r.branches[b] != repo.branches.get(want["same_as_local"]):
            return False, f"origin/{b} isn't up to date with your {want['same_as_local']}: push it."
        ok, why = check_ref(f"origin/{b}", r.branches[b], want or {}, set())
        if not ok:
            return ok, why
    for t in spec.get("remote_tags", []) or []:
        r = repo.remotes.get("origin")
        if r is None or t not in r.tags:
            return False, f"origin doesn't have the tag {t}: push it."
    staged, unstaged, untracked = fs._status_lists(repo)
    if spec.get("clean"):
        if repo.conflicts:
            return False, "There are still unresolved conflicts."
        if repo.merging or repo.seq:
            return False, "You're still in the middle of a merge or rebase: finish it."
        if staged or unstaged:
            return False, "There are still uncommitted changes."
    if spec.get("no_conflicts") and (repo.conflicts or repo.merging or repo.seq):
        return False, "The merge (or rebase) isn't finished."
    for p in spec.get("staged", []) or []:
        if p not in [s for s, _ in staged]:
            return False, f"{p} isn't staged."
    for p in spec.get("not_staged", []) or []:
        if p in [s for s, _ in staged]:
            return False, f"{p} is still staged."
    for p in spec.get("unstaged", []) or []:
        if p not in [s for s, _ in unstaged]:
            return False, f"{p} should still have unstaged changes."
    for p in spec.get("tracked", []) or []:
        if p not in repo.index:
            return False, f"{p} isn't tracked."
    for p in spec.get("not_tracked", []) or []:
        if p in repo.index or p in repo.head_tree():
            return False, f"{p} is still tracked."
    for p in spec.get("untracked", []) or []:
        if p not in untracked:
            return False, f"{p} should show as untracked."
    rules = fs._rules(repo)
    for p in spec.get("ignored", []) or []:
        if not is_ignored(rules, p):
            return False, f"{p} isn't ignored."
    for p in spec.get("not_ignored", []) or []:
        if is_ignored(rules, p):
            return False, f"{p} is ignored, but it shouldn't be."
    for t, want in (spec.get("tags") or {}).items():
        if t not in repo.tags:
            return False, f"There's no tag {t}."
        if isinstance(want, str) and want not in repo.commits[repo.tags[t][0]].msg:
            return False, f"The tag {t} is on the wrong commit."
    for t in spec.get("annotated", []) or []:
        if t not in repo.tags or not repo.tags[t][1]:
            return False, f"{t} should be an annotated tag (git tag -a {t} -m \"...\")."
    for b, up in (spec.get("upstream") or {}).items():
        if repo.upstream.get(b) != up:
            return False, f"{b} doesn't track {up}."
    if "stash" in spec and len(repo.stash) != int(spec["stash"]):
        return False, f"The stash has {len(repo.stash)} entr{'y' if len(repo.stash) == 1 else 'ies'}, not {spec['stash']}."
    wt = fs._worktree(repo)
    for p, text in (spec.get("worktree") or {}).items():
        if p not in wt or str(text) not in wt[p]:
            return False, f"{p} in your working folder doesn't hold what it should."
    return True, ""
