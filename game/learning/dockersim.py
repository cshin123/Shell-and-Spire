"""A simulated Docker engine, for the Forge Isles' Crate Yards.

`docker build` really reads your Dockerfile: every instruction becomes a layer,
layers are cached by what went into them (so the order of COPY and RUN
matters), sizes come from the base image and what each RUN installs, and a
RUN that needs a file you haven't copied in yet fails the way it would for real.

Containers run a pretend app. What the app does is read from markers in its
source file (comments, so the file still looks like ordinary code):

    # listens: 8000          it serves HTTP on port 8000 inside the container
    # responds: Hello        what it answers to curl
    # needs-env: DB_URL      it crashes without this environment variable
    # needs-host: db:5432    it crashes unless that service is reachable (compose)
    # appends: /data/visits.txt one more visit   it writes a line on every start
    import flask             an import of a package that pip must have installed

DockerMixin plugs into FileSystem and provides `docker` (and `curl`).
"""
from __future__ import annotations

import hashlib
import json
import posixpath
import re
import shlex
from dataclasses import dataclass, field

from .shellcore import Res, ShellError

# name -> (size in MB, default user, files the image already has)
BASE_IMAGES = {
    "python:3.12": (1020, "root", {"python"}), "python:3.12-slim": (130, "root", {"python"}),
    "python:3.12-alpine": (55, "root", {"python"}), "python:3.11-slim": (128, "root", {"python"}),
    "node:22": (1100, "root", {"node"}), "node:22-slim": (240, "root", {"node"}),
    "node:22-alpine": (160, "root", {"node"}),
    "golang:1.23": (820, "root", {"go"}), "golang:1.23-alpine": (260, "root", {"go"}),
    "eclipse-temurin:21-jdk": (450, "root", {"java"}), "eclipse-temurin:21-jre": (270, "root", {"java"}),
    "maven:3.9-eclipse-temurin-21": (520, "root", {"java", "mvn"}),
    "alpine:3.20": (8, "root", set()), "ubuntu:24.04": (78, "root", set()), "debian:12-slim": (75, "root", set()),
    "nginx:1.27": (190, "root", set()), "nginx:1.27-alpine": (50, "root", set()),
    "redis:7": (117, "root", set()), "postgres:16": (430, "postgres", set()),
    "gcr.io/distroless/static-debian12": (2, "root", set()),
    "gcr.io/distroless/static-debian12:nonroot": (2, "nonroot", set()),
    "gcr.io/distroless/python3-debian12": (52, "root", {"python"}),
    "gcr.io/distroless/java21-debian12": (190, "root", {"java"}),
    "scratch": (0, "root", set()),
}
# services that official images provide when run: (port, response)
IMAGE_SERVICES = {"nginx": (80, "Welcome to nginx!"), "redis": (6379, "+PONG"), "postgres": (5432, "postgres ready")}

INSTRUCTIONS = {"FROM", "RUN", "COPY", "ADD", "WORKDIR", "ENV", "ARG", "EXPOSE", "USER", "CMD", "ENTRYPOINT",
                "LABEL", "HEALTHCHECK", "VOLUME", "SHELL", "STOPSIGNAL", "ONBUILD"}


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def norm_image(name: str) -> str:
    """'python' -> 'python:latest'; keeps registry hosts and digests."""
    if "@" in name:
        return name
    last = name.rsplit("/", 1)[-1]
    return name if ":" in last else name + ":latest"


@dataclass
class Image:
    id: str
    tags: list
    size: float  # MB
    user: str = "root"
    workdir: str = "/"
    env: dict = field(default_factory=dict)
    cmd: list = field(default_factory=list)
    entrypoint: list = field(default_factory=list)
    exposed: list = field(default_factory=list)
    files: dict = field(default_factory=dict)  # path in the image -> content
    tools: set = field(default_factory=set)  # python, node, java...
    packages: set = field(default_factory=set)  # pip/npm packages installed
    layers: list = field(default_factory=list)  # (instruction, size MB)
    stages: int = 1
    base: str = ""
    healthcheck: bool = False
    labels: dict = field(default_factory=dict)

    @property
    def short(self) -> str:
        return self.id[:12]

    @property
    def digest(self) -> str:
        return "sha256:" + _digest("digest" + self.id)


@dataclass
class Container:
    id: str
    name: str
    image: str  # image id
    image_ref: str
    cmd: list
    env: dict
    ports: dict  # host port -> container port
    volumes: dict  # container path -> volume name
    status: str = "running"  # running | exited
    exit_code: int = 0
    logs: list = field(default_factory=list)
    listens: int | None = None
    response: str = ""
    project: str = ""
    service: str = ""
    user: str = "root"
    files: dict = field(default_factory=dict)


@dataclass
class Build:
    lines: list
    cached: int = 0
    steps: int = 0
    seconds: float = 0.0
    image: Image | None = None


def parse_dockerfile(text: str) -> list[tuple[int, str, str]]:
    """[(line number, INSTRUCTION, arguments)]. Raises ShellError on unknown instructions."""
    out, buf, start = [], "", 0
    for n, raw in enumerate(text.split("\n"), 1):
        line = raw.rstrip()
        if not buf and (not line.strip() or line.strip().startswith("#")):
            continue
        if not buf:
            start = n
        if line.endswith("\\"):
            buf += line[:-1] + " "
            continue
        buf += line
        parts = buf.strip().split(None, 1)
        ins = parts[0].upper()
        if ins not in INSTRUCTIONS:
            raise ShellError(f"ERROR: failed to solve: dockerfile parse error on line {start}: unknown instruction: {parts[0]}", 1)
        out.append((start, ins, parts[1].strip() if len(parts) > 1 else ""))
        buf = ""
    if not out or out[0][1] not in ("FROM", "ARG"):
        raise ShellError("ERROR: failed to solve: no build stage in current context (a Dockerfile starts with FROM)", 1)
    return out


def _exec_form(args: str) -> list[str]:
    args = args.strip()
    if args.startswith("["):
        try:
            v = json.loads(args)
            return [str(x) for x in v]
        except json.JSONDecodeError:
            pass
        return [args]
    return ["/bin/sh", "-c", args]


def _kv(args: str) -> dict:
    if "=" not in args.split(None, 1)[0]:
        k, _, v = args.partition(" ")
        return {k: v.strip().strip('"')}
    out = {}
    for tok in shlex.split(args):
        k, _, v = tok.partition("=")
        out[k] = v
    return out


def _run_cost(cmd: str, img: Image) -> tuple[float, float, str | None]:
    """(size MB, seconds, error) for a RUN command, by what it installs."""
    size, secs, err = 0.2, 1.0, None
    wd = img.workdir.rstrip("/")

    def has(path):
        p = path if path.startswith("/") else f"{wd}/{path}"
        return posixpath.normpath(p) in img.files

    for part in re.split(r"&&|;", cmd):
        w = part.split()
        if not w:
            continue
        if w[0] in ("pip", "pip3") or w[:3] == ["python", "-m", "pip"]:
            if "python" not in img.tools:
                return 0, 0, f"/bin/sh: 1: {w[0]}: not found"
            pkgs = []
            if "-r" in w:
                req = w[w.index("-r") + 1]
                if not has(req):
                    return 0, 0, (f"ERROR: Could not open requirements file: [Errno 2] No such file or directory: "
                                  f"'{req}'")
                rp = req if req.startswith("/") else f"{wd}/{req}"
                pkgs = [re.split(r"[=<>~\[ ;]", ln.strip())[0].lower() for ln in img.files[posixpath.normpath(rp)].split("\n")
                        if ln.strip() and not ln.strip().startswith("#")]
            if "install" in w and "." in w and not has("pyproject.toml") and not has("setup.py"):
                return 0, 0, "ERROR: Directory '.' is not installable. Neither 'setup.py' nor 'pyproject.toml' found."
            pkgs += [x.lower() for x in w[w.index("install") + 1:] if not x.startswith("-") and x != "." and
                     (w.index("-r") + 1 if "-r" in w else -1) != w.index(x)] if "install" in w else []
            img.packages |= {re.split(r"[=<>~\[]", p)[0] for p in pkgs}
            size += 8 + 6 * len(pkgs) + (0 if "--no-cache-dir" in w else 12)
            secs += 4 + 2 * len(pkgs)
        elif w[0] in ("npm", "yarn", "pnpm"):
            if "node" not in img.tools:
                return 0, 0, f"/bin/sh: 1: {w[0]}: not found"
            if not has("package.json"):
                return 0, 0, "npm ERR! enoent Could not read package.json: no such file or directory"
            if "ci" in w and not has("package-lock.json"):
                return 0, 0, ("npm ERR! The `npm ci` command can only install with an existing package-lock.json")
            if "install" in w or "ci" in w:
                size += 95 if "--omit=dev" not in w and "--production" not in w else 40
                secs += 25
                img.files[f"{wd}/node_modules/.keep"] = ""
            elif "build" in w or "run" in w:
                size += 5
                secs += 8
                img.files[f"{wd}/dist/index.js"] = "built"
        elif w[0] in ("apt-get", "apt") and "install" in w:
            if "alpine" in img.base:
                return 0, 0, f"/bin/sh: {w[0]}: not found (this image is Alpine: use apk add)"
            pkgs = [x for x in w[w.index("install") + 1:] if not x.startswith("-")]
            size += 25 + 18 * len(pkgs)
            secs += 15 + 3 * len(pkgs)
            if "--no-install-recommends" in w:
                size -= 10
        elif w[0] in ("apt-get", "apt") and "update" in w:
            size += 22
            secs += 6
        elif w[0] == "rm" and "/var/lib/apt/lists" in part:
            size -= 22
        elif w[0] == "apk" and "add" in w:
            pkgs = [x for x in w[w.index("add") + 1:] if not x.startswith("-")]
            size += 2 + 3 * len(pkgs)
            secs += 3
        elif w[0] == "go" and "build" in w:
            if "go" not in img.tools:
                return 0, 0, "/bin/sh: 1: go: not found"
            if not has("go.mod"):
                return 0, 0, "go: go.mod file not found in current directory or any parent directory"
            out = w[w.index("-o") + 1] if "-o" in w else f"{wd}/app"
            img.files[out if out.startswith("/") else f"{wd}/{out}"] = "<binary>"
            size += 14
            secs += 20
        elif w[0] == "mvn":
            if "mvn" not in img.tools:
                return 0, 0, "/bin/sh: 1: mvn: not found"
            if not has("pom.xml"):
                return 0, 0, "[ERROR] The goal you specified requires a project to execute but there is no POM in this directory"
            img.files[f"{wd}/target/app.jar"] = "<jar>"
            size += 180
            secs += 60
        elif w[0] in ("make",) and not has("Makefile"):
            return 0, 0, "make: *** No targets specified and no makefile found.  Stop."
        elif w[0] == "useradd" or w[0] == "adduser" or w[0] == "addgroup" or w[0] == "groupadd":
            name = [x for x in w[1:] if not x.startswith("-")]
            if name:
                img.files.setdefault("/etc/passwd", "root:x:0:0\n")
                img.files["/etc/passwd"] += f"{name[-1]}:x:1000:1000\n"
        elif w[0] == "chown" or w[0] == "chmod" or w[0] == "mkdir" or w[0] == "echo":
            pass
    return max(size, 0.0), secs, err


class Engine:
    def __init__(self):
        self.images: dict[str, Image] = {}  # id -> image
        self.tags: dict[str, str] = {}  # "name:tag" -> id
        self.cache: dict[str, tuple] = {}  # cache key -> (size, secs)
        self.containers: dict[str, Container] = {}
        self.volumes: dict[str, dict] = {}
        self.registry: dict[str, str] = {}  # pushed "host/name:tag" -> image id
        self.logged_in: set[str] = set()
        self.builds: list[Build] = []
        self.seq = 0

    def lookup(self, ref: str) -> Image | None:
        ref = ref.strip()
        if ref in self.images:
            return self.images[ref]
        hits = [i for i in self.images.values() if i.id.startswith(ref) and len(ref) >= 4]
        if hits:
            return hits[0]
        if "@sha256:" in ref:
            d = ref.split("@", 1)[1]
            return next((i for i in self.images.values() if i.digest == d), None)
        tid = self.tags.get(norm_image(ref))
        return self.images.get(tid) if tid else None

    def base(self, name: str) -> Image | None:
        """An official image: pulled on first use."""
        name = name.removeprefix("docker.io/library/")
        n = norm_image(name)
        if self.lookup(n):
            return self.lookup(n)
        key = n.removesuffix(":latest") if n.endswith(":latest") and n.removesuffix(":latest") in BASE_IMAGES else n
        if "@sha256:" in key:
            key = key.split("@")[0]
        if key not in BASE_IMAGES:
            stem = key.split(":")[0]
            alts = [k for k in BASE_IMAGES if k.split(":")[0] == stem]
            if key.endswith(":latest") and alts:
                key = alts[0]
            else:
                return None
        size, user, tools = BASE_IMAGES[key]
        img = Image(_digest("base:" + key), [n], size, user=user, tools=set(tools), base=key)
        img.layers = [(f"FROM {key}", size)]
        if key.split(":")[0] in IMAGE_SERVICES:
            img.cmd = [key.split(":")[0]]
        self.images[img.id] = img
        self.tags[n] = img.id
        return img

    def tag(self, img: Image, ref: str):
        ref = norm_image(ref)
        old = self.tags.get(ref)
        if old and old in self.images and ref in self.images[old].tags:
            self.images[old].tags.remove(ref)
        self.tags[ref] = img.id
        if ref not in img.tags:
            img.tags.append(ref)

    def next_id(self, salt: str) -> str:
        self.seq += 1
        return _digest(f"{salt}:{self.seq}")


class DockerMixin:
    def init_docker(self):
        self.docker = Engine()

    # ----- the build context -----
    def _context(self, path: str) -> dict:
        root = self.abspath(path)
        node = self.get(root)
        if node is None or not node.is_dir:
            raise ShellError(f'ERROR: unable to prepare context: path "{path}" not found', 1)
        files = {}

        def walk(n, prefix):
            for name, ch in n.children.items():
                p = prefix + name
                if ch.is_dir:
                    walk(ch, p + "/")
                else:
                    files[p] = ch.content
        walk(node, "")
        ignore = files.get(".dockerignore")
        if ignore:
            from .gitsim import is_ignored, parse_ignore
            rules = parse_ignore(ignore)
            files = {p: v for p, v in files.items() if not is_ignored(rules, p)}
        return files

    def _context_mb(self, files: dict) -> float:
        heavy = {"node_modules/": 210.0, ".venv/": 160.0, ".git/": 25.0, "target/": 40.0, "__pycache__/": 1.0}
        mb = sum(len(v) for v in files.values()) / 1e6
        for prefix, extra in heavy.items():
            if any(p.startswith(prefix) or ("/" + prefix) in p for p in files):
                mb += extra
        return mb

    def docker_build(self, dockerfile: str, context: dict, tag: str | None, target: str | None = None,
                     no_cache: bool = False, build_args: dict | None = None) -> Build:
        eng = self.docker
        steps = parse_dockerfile(dockerfile)
        stages: list[tuple[str | None, list]] = []
        for st in steps:
            if st[1] == "ARG" and not stages:  # an ARG before the first FROM can choose the base image
                k, _, v = st[2].partition("=")
                build_args = build_args if build_args is not None else {}
                build_args.setdefault(k, v)
                continue
            if st[1] == "FROM":
                m = re.match(r"(\S+)(?:\s+[Aa][Ss]\s+(\S+))?", st[2])
                stages.append((m.group(2), [st]))
            elif stages:
                stages[-1][1].append(st)
        if target:
            names = [s[0] for s in stages]
            if target not in names:
                raise ShellError(f"ERROR: failed to solve: target stage \"{target}\" could not be found", 1)
            stages = stages[:names.index(target) + 1]
        build = Build(["[+] Building", " => [internal] load build definition from Dockerfile",
                       f" => [internal] load .dockerignore", f" => [internal] load build context  "
                       f"{self._context_mb(context):.1f}MB"])
        built: dict[str, Image] = {}
        LAYERED = ("FROM", "RUN", "COPY", "ADD", "WORKDIR")
        total = sum(1 for s in stages for st in s[1] if st[1] in LAYERED)
        n = 0
        img = None
        args = dict(build_args or {})
        for si, (sname, sts) in enumerate(stages):
            label = sname or f"stage-{si}"
            prefix = f"{label} " if len(stages) > 1 else ""
            for lineno, ins, arg in sts:
                if ins in LAYERED:
                    n += 1
                arg_x = re.sub(r"\$\{?(\w+)\}?", lambda m: args.get(m.group(1), (img.env if img else {}).get(m.group(1), m.group(0))), arg)
                if ins == "FROM":
                    src = arg_x.split()[0]
                    if src in built:
                        prev = built[src]
                        img = Image("", [], prev.size, prev.user, prev.workdir, dict(prev.env), list(prev.cmd),
                                    list(prev.entrypoint), list(prev.exposed), dict(prev.files), set(prev.tools),
                                    set(prev.packages), list(prev.layers), base=prev.base)
                    else:
                        b = eng.base(src)
                        if b is None:
                            raise ShellError(f"ERROR: failed to solve: {src}: failed to resolve source metadata: "
                                             f"pull access denied, repository does not exist or may require authorization", 1)
                        img = Image("", [], b.size, b.user, "/", {}, list(b.cmd), [], [], {}, set(b.tools), set(),
                                    [(f"FROM {b.base}", b.size)], base=b.base)
                    key = _digest("FROM" + src)
                    build.lines.append(f" => [{prefix}{n}/{total}] FROM docker.io/library/{src}")
                    continue
                key = _digest(key + ins + arg_x)
                size, secs, cached = 0.0, 0.1, False
                if ins in ("COPY", "ADD"):
                    toks = arg_x.split()
                    from_stage = next((t.split("=", 1)[1] for t in toks if t.startswith("--from=")), None)
                    chown = next((t.split("=", 1)[1] for t in toks if t.startswith("--chown=")), None)
                    toks = [t for t in toks if not t.startswith("--")]
                    if toks and toks[0].startswith("["):
                        toks = json.loads(" ".join(toks))
                    srcs, dest = toks[:-1], toks[-1] if toks else "."
                    if not srcs:
                        raise ShellError(f"ERROR: failed to solve: dockerfile parse error on line {lineno}: "
                                         f"{ins} requires at least two arguments", 1)
                    dest_abs = dest if dest.startswith("/") else posixpath.join(img.workdir, dest)
                    pool = built[from_stage].files if from_stage else context
                    if from_stage and from_stage not in built:
                        raise ShellError(f"ERROR: failed to solve: stage \"{from_stage}\" not found (name the "
                                         f"stage with FROM ... AS {from_stage})", 1)
                    copied = {}
                    for src in srcs:
                        s = src.lstrip("./") if not from_stage else (src if src.startswith("/") else
                                                                     posixpath.join(built[from_stage].workdir, src))
                        if from_stage:
                            hits = {p: v for p, v in pool.items() if p == s or p.startswith(s.rstrip("/") + "/")}
                            for p, v in hits.items():
                                rel = posixpath.basename(p) if p == s else p[len(s.rstrip("/")) + 1:]
                                copied[posixpath.join(dest_abs, rel) if dest.endswith("/") or len(hits) > 1 or p != s
                                       else (dest_abs if not dest.endswith("/") else posixpath.join(dest_abs, rel))] = v
                        elif src in (".", "./"):
                            for p, v in pool.items():
                                copied[posixpath.join(dest_abs, p)] = v
                        else:
                            import fnmatch
                            hits = {p: v for p, v in pool.items() if p == s or p.startswith(s.rstrip("/") + "/")
                                    or fnmatch.fnmatch(p, s)}
                            for p, v in hits.items():
                                if p == s and not (dest.endswith("/") or dest in (".", "./") or len(srcs) > 1):
                                    copied[dest_abs] = v
                                elif p == s or fnmatch.fnmatch(p, s):
                                    copied[posixpath.join(dest_abs, posixpath.basename(p))] = v
                                else:
                                    copied[posixpath.join(dest_abs, p[len(s.rstrip('/')) + 1:])] = v
                        if not any(True for _ in (hits if not src in (".", "./") else [1])) and src not in (".", "./"):
                            raise ShellError(f'ERROR: failed to solve: failed to compute cache key: failed to calculate '
                                             f'checksum of ref: "/{src}": not found', 1)
                    img.files.update({posixpath.normpath(k): v for k, v in copied.items()})
                    if chown:
                        img.labels["chown:" + dest_abs] = chown
                    content_key = _digest("".join(f"{k}={v}" for k, v in sorted(copied.items())))
                    key = _digest(key + content_key)
                    size = (sum(len(v) for v in copied.values()) / 1e6
                            + (self._context_mb({p: "" for p in pool}) if src in (".", "./") and not from_stage else 0))
                    if from_stage and any("node_modules" in p for p in copied):
                        size += 40
                    if from_stage and any(p.endswith((".jar", "app")) for p in copied):
                        size += 15
                    secs = 0.3
                elif ins == "RUN":
                    sz, secs, err = _run_cost(arg_x, img)
                    if err:
                        build.lines.append(f" => ERROR [{prefix}{n}/{total}] RUN {arg_x}")
                        build.lines.append(f"------\n > [{prefix}{n}/{total}] RUN {arg_x}:\n{err}\n------")
                        raise ShellError("\n".join(build.lines) + f"\nERROR: failed to solve: process \"/bin/sh -c "
                                                                  f"{arg_x}\" did not complete successfully: exit code: 1", 1)
                    size = sz
                    if "useradd" in arg_x or "adduser" in arg_x:
                        pass
                elif ins == "WORKDIR":
                    img.workdir = arg_x if arg_x.startswith("/") else posixpath.join(img.workdir, arg_x)
                elif ins == "ENV":
                    img.env.update(_kv(arg_x))
                elif ins == "ARG":
                    k, _, v = arg_x.partition("=")
                    args.setdefault(k, v)
                elif ins == "EXPOSE":
                    img.exposed += [int(p.split("/")[0]) for p in arg_x.split() if p.split("/")[0].isdigit()]
                elif ins == "USER":
                    img.user = arg_x.split(":")[0]
                elif ins == "CMD":
                    img.cmd = _exec_form(arg_x)
                elif ins == "ENTRYPOINT":
                    img.entrypoint = _exec_form(arg_x)
                elif ins == "HEALTHCHECK":
                    img.healthcheck = arg_x.strip().upper() != "NONE"
                elif ins == "LABEL":
                    img.labels.update(_kv(arg_x))
                if ins in ("RUN", "COPY", "ADD", "WORKDIR") and key in eng.cache and not no_cache:
                    cached = True
                    secs = 0.0
                eng.cache[key] = (size, secs)
                img.size += size
                img.layers.append((f"{ins} {arg_x}", size))
                build.steps += 1
                build.seconds += secs
                if cached:
                    build.cached += 1
                if ins in ("RUN", "COPY", "ADD", "WORKDIR"):
                    build.lines.append(f" => {'CACHED ' if cached else ''}[{prefix}{n}/{total}] {ins} {arg_x}"
                                       + ("" if cached or ins == "WORKDIR" else f"  {secs:.1f}s"))
            img.stages = si + 1
            if sname:
                built[sname] = img
            built[str(si)] = img
        img.id = _digest("img" + key + str(sorted(img.files.items())) + img.user + str(img.cmd))
        img.stages = len(stages)
        existing = eng.images.get(img.id)
        if existing:
            img = existing
        else:
            img.tags = []
            eng.images[img.id] = img
        build.lines.append(" => exporting to image")
        build.lines.append(f" => => writing image sha256:{img.id[:12]}")
        if tag:
            for t in tag if isinstance(tag, list) else [tag]:
                eng.tag(img, t)
                build.lines.append(f" => => naming to docker.io/library/{norm_image(t)}")
        build.lines[0] = f"[+] Building {build.seconds:.1f}s ({build.steps + len(stages)}/{build.steps + len(stages)}) FINISHED"
        build.image = img
        eng.builds.append(build)
        return build

    # ----- running containers -----
    def _ctr_start(self, c: Container, img: Image):
        """Decide what the pretend app does when the container starts."""
        eng = self.docker
        cmd = (img.entrypoint + (c.cmd or [])) if img.entrypoint else (c.cmd or img.cmd)
        c.logs, c.listens, c.response, c.status, c.exit_code = [], None, "", "running", 0
        env = {**img.env, **c.env}
        files = {**img.files, **c.files}
        for path, vol in c.volumes.items():
            for p, v in eng.volumes.get(vol, {}).items():
                files[posixpath.join(path, p)] = v
        stem = img.base.split(":")[0] if img.base else ""
        if not cmd:
            if stem in IMAGE_SERVICES:
                c.listens, c.response = IMAGE_SERVICES[stem]
                c.logs.append(f"{stem}: ready to accept connections")
                return
            c.status, c.exit_code = "exited", 0
            return
        flat = " ".join(cmd)
        if flat.startswith("/bin/sh -c"):
            flat = flat[len("/bin/sh -c "):]
        words = flat.split()
        prog = words[0] if words else ""
        if stem in IMAGE_SERVICES and prog in (stem, f"{stem}-server", "nginx", "redis-server", "postgres"):
            c.listens, c.response = IMAGE_SERVICES[stem]
            c.logs.append(f"{stem}: ready to accept connections")
            return
        if prog in ("echo",):
            c.logs.append(flat[5:].strip().strip('"'))
            c.status = "exited"
            return
        tool = {"python": "python", "python3": "python", "node": "node", "java": "java", "go": "go"}.get(prog)
        if tool and tool not in img.tools:
            c.logs.append(f'exec: "{prog}": executable file not found in $PATH')
            c.status, c.exit_code = "exited", 127
            return
        target = None
        for wd in words[1:]:
            if not wd.startswith("-"):
                target = wd
                break
        if prog not in ("python", "python3", "node", "java", "gunicorn", "uvicorn", "flask"):
            target = prog
        if prog == "java" and "-jar" in words:
            target = words[words.index("-jar") + 1]
        path = None
        if target:
            path = posixpath.normpath(target if target.startswith("/") else posixpath.join(img.workdir, target))
            if prog in ("gunicorn", "uvicorn"):
                mod = target.split(":")[0].replace(".", "/") + ".py"
                path = posixpath.normpath(posixpath.join(img.workdir, mod))
                if prog not in img.packages:
                    c.logs.append(f'exec: "{prog}": executable file not found in $PATH')
                    c.status, c.exit_code = "exited", 127
                    return
        if path is None or path not in files:
            missing = target or prog
            if prog in ("python", "python3"):
                c.logs.append(f"python: can't open file '{path}': [Errno 2] No such file or directory")
            elif prog == "node":
                c.logs.append(f"Error: Cannot find module '{path}'")
            else:
                c.logs.append(f'exec: "{missing}": stat {missing}: no such file or directory')
            c.status, c.exit_code = "exited", 1 if prog in ("python", "python3", "node") else 127
            return
        src = files[path]
        for mod in re.findall(r"^\s*(?:import|from)\s+(\w+)", src, re.M):
            if mod in ("os", "sys", "json", "time", "http", "socket", "pathlib", "random", "re", "math", "logging"):
                continue
            pip_name = {"yaml": "pyyaml", "psycopg2": "psycopg2-binary"}.get(mod, mod)
            if prog in ("python", "python3", "gunicorn", "uvicorn") and mod not in img.packages and pip_name not in img.packages \
                    and not any(p.endswith(f"/{mod}.py") for p in files):
                c.logs.append("Traceback (most recent call last):")
                c.logs.append(f"ModuleNotFoundError: No module named '{mod}'")
                c.status, c.exit_code = "exited", 1
                return
        for var in re.findall(r"#\s*needs-env:\s*(\w+)", src):
            if var not in env:
                c.logs.append(f"KeyError: '{var}' (the app needs the environment variable {var})")
                c.status, c.exit_code = "exited", 1
                return
        for host in re.findall(r"#\s*needs-host:\s*(\S+)", src):
            h, _, port = host.partition(":")
            h = env.get(h.upper() + "_HOST", h) if False else h
            peer = next((o for o in eng.containers.values() if o.status == "running" and o.project == c.project
                         and o.project and (o.service == h or o.name == h) and (not port or o.listens == int(port))), None)
            if peer is None:
                c.logs.append(f"ConnectionError: could not connect to {h}:{port or '?'} (is that service running "
                              f"on the same network?)")
                c.status, c.exit_code = "exited", 1
                return
        for m in re.finditer(r"#\s*appends:\s*(\S+)\s+(.*)", src):
            fpath, line = m.group(1), m.group(2)
            vol = next(((mp, v) for mp, v in c.volumes.items() if fpath.startswith(mp.rstrip("/") + "/")), None)
            if vol:
                rel = fpath[len(vol[0].rstrip("/")) + 1:]
                store = eng.volumes.setdefault(vol[1], {})
                store[rel] = store.get(rel, "") + line + "\n"
            else:
                c.files[fpath] = files.get(fpath, "") + line + "\n"
        for m in re.findall(r"print\((['\"])(.*?)\1\)", src):
            c.logs.append(m[1])
        lis = re.search(r"#\s*listens:\s*(\d+)", src)
        if lis:
            port = int(env.get("PORT", lis.group(1))) if "PORT" in src else int(lis.group(1))
            c.listens = port
            resp = re.search(r"#\s*responds:\s*(.*)", src)
            c.response = resp.group(1).strip() if resp else "OK"
            c.logs.append(f"Listening on 0.0.0.0:{port}")
        else:
            c.status = "exited"

    def _new_container(self, img: Image, ref: str, name: str | None, cmd: list, env: dict, ports: dict,
                       volumes: dict, project: str = "", service: str = "") -> Container:
        eng = self.docker
        cid = eng.next_id("ctr" + ref)
        if name is None:
            adj = ["brave", "quiet", "rusty", "eager", "salty", "amber", "stoic", "nimble"]
            noun = ["anvil", "bellows", "ferry", "crate", "lantern", "tongs", "keel", "rivet"]
            name = f"{adj[eng.seq % 8]}_{noun[(eng.seq * 3) % 8]}"
        if any(c.name == name for c in eng.containers.values()):
            raise ShellError(f'docker: Error response from daemon: Conflict. The container name "/{name}" is already in use'
                             f'. You have to remove (or rename) that container to be able to reuse that name.', 125)
        for hp in ports:
            busy = next((c for c in eng.containers.values() if c.status == "running" and hp in c.ports), None)
            if busy:
                raise ShellError(f"docker: Error response from daemon: driver failed programming external connectivity: "
                                 f"Bind for 0.0.0.0:{hp} failed: port is already allocated.", 125)
        c = Container(cid, name, img.id, ref, cmd, env, ports, volumes, project=project, service=service, user=img.user)
        eng.containers[cid] = c
        self._ctr_start(c, img)
        return c

    def _find_container(self, ref: str) -> Container:
        eng = self.docker
        for c in eng.containers.values():
            if c.name == ref or c.id.startswith(ref):
                return c
        raise ShellError(f"Error response from daemon: No such container: {ref}", 1)

    # ----- the docker command -----
    def cmd_docker(self, args):
        if not args or args[0] in ("--help", "help"):
            return ("Usage:  docker [OPTIONS] COMMAND\n\nCommon Commands:\n  run, exec, ps, build, pull, push, images,"
                    " login, logs, stop, start, rm, rmi, tag, inspect, history, volume, compose")
        if args[0] == "--version":
            return "Docker version 27.3.1, build ce12230"
        sub, rest = args[0], args[1:]
        if sub == "image" and rest:
            sub, rest = {"ls": "images", "build": "build", "rm": "rmi", "inspect": "inspect", "history": "history",
                         "tag": "tag", "push": "push", "pull": "pull"}.get(rest[0], rest[0]), rest[1:]
        elif sub == "container" and rest:
            sub, rest = {"ls": "ps"}.get(rest[0], rest[0]), rest[1:]
        elif sub == "buildx" and rest and rest[0] == "build":
            sub, rest = "build", rest[1:]
        fn = getattr(self, "_docker_" + sub, None)
        if fn is None:
            raise ShellError(f"docker: '{sub}' is not a docker command.\nSee 'docker --help'", 1)
        return fn(rest)

    def _docker_build(self, args):
        tags, file, target, no_cache, bargs = [], None, None, False, {}
        ctx = None
        i = 0
        while i < len(args):
            a = args[i]
            if a in ("-t", "--tag"):
                tags.append(args[i + 1])
                i += 2
                continue
            if a in ("-f", "--file"):
                file = args[i + 1]
                i += 2
                continue
            if a == "--target":
                target = args[i + 1]
                i += 2
                continue
            if a == "--build-arg":
                k, _, v = args[i + 1].partition("=")
                bargs[k] = v
                i += 2
                continue
            if a == "--no-cache":
                no_cache = True
            elif a.startswith("-t") and len(a) > 2:
                tags.append(a[2:])
            elif not a.startswith("-"):
                ctx = a
            i += 1
        if ctx is None:
            raise ShellError('ERROR: "docker buildx build" requires exactly 1 argument.\n'
                             "Usage:  docker build [OPTIONS] PATH (the build context: usually .)", 1)
        context = self._context(ctx)
        fpath = self.abspath(file) if file else posixpath.join(self.abspath(ctx), "Dockerfile")
        node = self.get(fpath)
        if node is None:
            raise ShellError("ERROR: failed to solve: failed to read dockerfile: open Dockerfile: no such file or directory", 1)
        b = self.docker_build(node.content, context, tags or None, target, no_cache, bargs)
        return "\n".join(b.lines)

    def _docker_images(self, args):
        eng = self.docker
        digests = "--digests" in args
        rows = [f"{'REPOSITORY':<28}{'TAG':<12}" + (f"{'DIGEST':<20}" if digests else "") + f"{'IMAGE ID':<15}{'SIZE'}"]
        flt = [a for a in args if not a.startswith("-")]
        for ref, iid in sorted(eng.tags.items()):
            if "@" in ref:
                continue
            repo_, _, tag = ref.rpartition(":")
            if flt and not repo_.startswith(flt[0].split(":")[0]):
                continue
            img = eng.images[iid]
            size = f"{img.size:.0f}MB" if img.size >= 1 else f"{img.size * 1000:.0f}kB"
            rows.append(f"{repo_:<28}{tag:<12}" + (f"{img.digest[:17] + '...':<20}" if digests else "")
                        + f"{img.short:<15}{size}")
        return "\n".join(rows)

    def _docker_history(self, args):
        img = self.docker.lookup([a for a in args if not a.startswith("-")][0])
        if img is None:
            raise ShellError(f"Error response from daemon: No such image: {args[-1]}", 1)
        rows = [f"{'CREATED BY':<60}SIZE"]
        for ins, size in reversed(img.layers):
            rows.append(f"{ins[:58]:<60}{size:.1f}MB" if size >= 0.1 else f"{ins[:58]:<60}0B")
        return "\n".join(rows)

    def _docker_pull(self, args):
        ref = [a for a in args if not a.startswith("-")][0]
        eng = self.docker
        if ref in eng.registry or norm_image(ref) in eng.registry:
            iid = eng.registry.get(ref) or eng.registry[norm_image(ref)]
            eng.tag(eng.images[iid], ref)
            return f"{norm_image(ref).rsplit(':', 1)[-1]}: Pulling from {ref.rsplit(':', 1)[0]}\nStatus: Downloaded newer image for {ref}"
        img = eng.base(ref)
        if img is None:
            raise ShellError(f"Error response from daemon: pull access denied for {ref.split(':')[0]}, repository does "
                             f"not exist or may require 'docker login'", 1)
        return (f"{norm_image(ref).rsplit(':', 1)[-1]}: Pulling from library/{ref.split(':')[0]}\n"
                f"Digest: {img.digest}\nStatus: Downloaded newer image for {norm_image(ref)}\ndocker.io/library/{norm_image(ref)}")

    def _docker_tag(self, args):
        src, dst = [a for a in args if not a.startswith("-")][:2]
        img = self.docker.lookup(src)
        if img is None:
            raise ShellError(f"Error response from daemon: No such image: {src}", 1)
        self.docker.tag(img, dst)
        return ""

    def _docker_login(self, args):
        host = next((a for a in args if not a.startswith("-") and "=" not in a and a not in
                     (args[args.index("-u") + 1] if "-u" in args else "",)), "docker.io")
        if "-p" in args or "--password" in args:
            self.err.write("WARNING! Using --password via the CLI is insecure. Use --password-stdin.\n")
        self.docker.logged_in.add(host)
        return "Login Succeeded"

    def _docker_push(self, args):
        ref = norm_image([a for a in args if not a.startswith("-")][0])
        eng = self.docker
        img = eng.lookup(ref)
        if img is None:
            raise ShellError(f"An image does not exist locally with the tag: {ref.rsplit(':', 1)[0]}", 1)
        host = ref.split("/")[0] if "/" in ref and ("." in ref.split("/")[0] or ":" in ref.split("/")[0]) else "docker.io"
        if host not in eng.logged_in:
            return Res(f"The push refers to repository [{ref.rsplit(':', 1)[0]}]\n"
                       f"denied: requested access to the resource is denied (log in first: docker login {host})\n", 1)
        if host == "docker.io" and "/" not in ref:
            return Res(f"The push refers to repository [docker.io/library/{ref.split(':')[0]}]\n"
                       "denied: requested access to the resource is denied (official images belong to Docker: "
                       "tag it under your own namespace, like registry.tallow.port/forge/NAME:TAG)\n", 1)
        eng.registry[ref] = img.id
        tag = ref.rsplit(":", 1)[1]
        return (f"The push refers to repository [{ref.rsplit(':', 1)[0]}]\n"
                + "".join(f"{_digest(ins)[:12]}: Pushed\n" for ins, _ in img.layers[-4:])
                + f"{tag}: digest: {img.digest} size: {1000 + 400 * len(img.layers)}")

    def _parse_run(self, args):
        opts = {"detach": False, "rm": False, "name": None, "env": {}, "ports": {}, "volumes": {}, "it": False}
        i = 0
        while i < len(args):
            a = args[i]
            if not a.startswith("-"):
                break
            if a in ("-d", "--detach"):
                opts["detach"] = True
            elif a == "--rm":
                opts["rm"] = True
            elif a in ("-it", "-ti", "-i", "-t"):
                opts["it"] = True
            elif a in ("-dit", "-itd"):
                opts["it"] = opts["detach"] = True
            elif a == "--name":
                opts["name"] = args[i + 1]
                i += 1
            elif a.startswith("--name="):
                opts["name"] = a.split("=", 1)[1]
            elif a in ("-e", "--env"):
                k, _, v = args[i + 1].partition("=")
                opts["env"][k] = v if _ else self.vars.get(k, "")
                i += 1
            elif a == "--env-file":
                node = self.get(args[i + 1])
                if node is None:
                    raise ShellError(f"docker: open {args[i + 1]}: no such file or directory.", 125)
                for ln in node.content.split("\n"):
                    if "=" in ln and not ln.strip().startswith("#"):
                        k, _, v = ln.partition("=")
                        opts["env"][k.strip()] = v.strip()
                i += 1
            elif a in ("-p", "--publish"):
                spec = args[i + 1]
                parts = spec.split(":")
                if len(parts) == 1:
                    raise ShellError("docker: this lesson needs HOST:CONTAINER, like -p 8080:8000.", 125)
                hp, cp = parts[-2], parts[-1]
                if not hp.isdigit() or not cp.split("/")[0].isdigit():
                    raise ShellError(f'docker: Invalid ip address: {spec}.', 125)
                opts["ports"][int(hp)] = int(cp.split("/")[0])
                i += 1
            elif a in ("-v", "--volume", "--mount"):
                spec = args[i + 1]
                if a == "--mount":
                    kv = dict(x.split("=", 1) for x in spec.split(",") if "=" in x)
                    opts["volumes"][kv.get("target") or kv.get("dst")] = kv.get("source") or kv.get("src")
                else:
                    src, _, dst = spec.partition(":")
                    opts["volumes"][dst.split(":")[0]] = src
                i += 1
            elif a in ("-w", "--workdir", "-u", "--user", "--network", "--restart", "--memory", "-m", "--cpus"):
                if a in ("-u", "--user"):
                    opts["user"] = args[i + 1]
                i += 1
            i += 1
        rest = args[i:]
        if not rest:
            raise ShellError('docker: "docker run" requires at least 1 argument.\n'
                             "Usage:  docker run [OPTIONS] IMAGE [COMMAND] [ARG...]", 125)
        return opts, rest[0], rest[1:]

    def _docker_run(self, args):
        opts, ref, cmd = self._parse_run(args)
        eng = self.docker
        img = eng.lookup(ref) or eng.base(ref)
        if img is None:
            raise ShellError(f"Unable to find image '{norm_image(ref)}' locally\ndocker: Error response from daemon: "
                             f"pull access denied for {ref.split(':')[0]}, repository does not exist or may require "
                             f"'docker login'.", 125)
        for vol in opts["volumes"].values():
            if vol and not vol.startswith(("/", ".")):
                eng.volumes.setdefault(vol, {})
        if cmd and cmd[0] in ("whoami", "id", "cat", "ls", "env", "sh", "bash", "pwd"):
            out = self._exec_in(img, None, cmd, opts["env"], opts.get("user"))
            return out
        c = self._new_container(img, ref, opts["name"], cmd, opts["env"], opts["ports"], opts["volumes"])
        if "user" in opts:
            c.user = opts["user"]
        if opts["detach"]:
            out = c.id
        else:
            out = "\n".join(c.logs)
            if c.status == "running":
                out += ("\n" if out else "") + ("(the container keeps running in the foreground; add -d to run it "
                                                "in the background)")
        if opts["rm"] and c.status == "exited":
            eng.containers.pop(c.id, None)
        if c.status == "exited" and c.exit_code and not opts["detach"]:
            return Res(out + "\n", c.exit_code)
        return out

    def _exec_in(self, img: Image, c: Container | None, cmd: list, env: dict, user: str | None = None) -> str:
        files = {**img.files, **(c.files if c else {})}
        if c:
            for path, vol in c.volumes.items():
                for p, v in self.docker.volumes.get(vol, {}).items():
                    files[posixpath.join(path, p)] = v
        who = user or (c.user if c else img.user)
        prog, args = cmd[0], cmd[1:]
        if prog in ("sh", "bash") and "-c" in args:
            return self._exec_in(img, c, args[args.index("-c") + 1].split(), env, user)
        if prog == "whoami":
            return who
        if prog == "id":
            uid = 0 if who == "root" else 1000
            return f"uid={uid}({who}) gid={uid}({who}) groups={uid}({who})"
        if prog == "pwd":
            return img.workdir
        if prog == "env":
            return "\n".join(f"{k}={v}" for k, v in {"PATH": "/usr/local/bin:/usr/bin:/bin", **img.env,
                                                     **(c.env if c else {}), **env}.items())
        if prog == "cat":
            out = []
            for a in args:
                p = posixpath.normpath(a if a.startswith("/") else posixpath.join(img.workdir, a))
                if p not in files:
                    raise ShellError(f"cat: {a}: No such file or directory", 1)
                out.append(files[p].rstrip("\n"))
            return "\n".join(out)
        if prog == "ls":
            target = next((a for a in args if not a.startswith("-")), img.workdir)
            d = posixpath.normpath(target if target.startswith("/") else posixpath.join(img.workdir, target))
            names = sorted({p[len(d.rstrip('/')) + 1:].split("/")[0] for p in files if p.startswith(d.rstrip("/") + "/")})
            if not names and d not in ("/",):
                raise ShellError(f"ls: cannot access '{target}': No such file or directory", 2)
            return "\n".join(names)
        if prog in ("sh", "bash"):
            return "(an interactive shell would open here; in these yards, run one command: docker exec NAME whoami)"
        raise ShellError(f'OCI runtime exec failed: exec: "{prog}": executable file not found in $PATH', 127)

    def _docker_exec(self, args):
        rest = [a for a in args if a not in ("-it", "-ti", "-i", "-t")]
        user = None
        if "-u" in rest:
            k = rest.index("-u")
            user = rest[k + 1]
            rest = rest[:k] + rest[k + 2:]
        c = self._find_container(rest[0])
        if c.status != "running":
            raise ShellError(f"Error response from daemon: container {c.id[:12]} is not running", 1)
        return self._exec_in(self.docker.images[c.image], c, rest[1:], {}, user)

    def _docker_ps(self, args):
        eng = self.docker
        show_all = "-a" in args or "--all" in args
        quiet = "-q" in args
        rows = [] if quiet else [f"{'CONTAINER ID':<14}{'IMAGE':<24}{'STATUS':<22}{'PORTS':<26}NAMES"]
        for c in eng.containers.values():
            if c.status != "running" and not show_all:
                continue
            if quiet:
                rows.append(c.id[:12])
                continue
            status = "Up 2 seconds" if c.status == "running" else f"Exited ({c.exit_code}) 2 seconds ago"
            ports = ", ".join(f"0.0.0.0:{h}->{p}/tcp" for h, p in c.ports.items())
            rows.append(f"{c.id[:12]:<14}{c.image_ref[:22]:<24}{status:<22}{ports[:24]:<26}{c.name}")
        return "\n".join(rows)

    def _docker_logs(self, args):
        c = self._find_container([a for a in args if not a.startswith("-")][0])
        return "\n".join(c.logs)

    def _docker_stop(self, args):
        out = []
        for ref in [a for a in args if not a.startswith("-")]:
            c = self._find_container(ref)
            c.status, c.exit_code = "exited", 0 if c.status == "running" else c.exit_code
            out.append(ref)
        return "\n".join(out)

    _docker_kill = _docker_stop

    def _docker_start(self, args):
        out = []
        for ref in [a for a in args if not a.startswith("-")]:
            c = self._find_container(ref)
            self._ctr_start(c, self.docker.images[c.image])
            out.append(ref)
        return "\n".join(out)

    def _docker_restart(self, args):
        return self._docker_start(args)

    def _docker_rm(self, args):
        force = "-f" in args or "--force" in args
        out = []
        for ref in [a for a in args if not a.startswith("-")]:
            c = self._find_container(ref)
            if c.status == "running" and not force:
                raise ShellError(f"Error response from daemon: cannot remove container \"/{c.name}\": container is "
                                 f"running: stop the container before removing or force remove", 1)
            self.docker.containers.pop(c.id)
            out.append(ref)
        return "\n".join(out)

    def _docker_rmi(self, args):
        eng = self.docker
        out = []
        for ref in [a for a in args if not a.startswith("-")]:
            img = eng.lookup(ref)
            if img is None:
                raise ShellError(f"Error response from daemon: No such image: {ref}", 1)
            if any(c.image == img.id for c in eng.containers.values()) and "-f" not in args:
                raise ShellError(f"Error response from daemon: conflict: unable to remove repository reference "
                                 f"\"{ref}\" (must force) - container is using its referenced image", 1)
            n = norm_image(ref)
            if n in eng.tags:
                eng.tags.pop(n)
                img.tags = [t for t in img.tags if t != n]
                out.append(f"Untagged: {n}")
            if not img.tags:
                eng.images.pop(img.id, None)
                out.append(f"Deleted: sha256:{img.id}")
        return "\n".join(out)

    def _docker_inspect(self, args):
        ref = [a for a in args if not a.startswith("-") and not a.startswith("{{")][-1]
        fmt = args[args.index("--format") + 1] if "--format" in args else (
            args[args.index("-f") + 1] if "-f" in args else None)
        img = self.docker.lookup(ref)
        if img is None:
            try:
                c = self._find_container(ref)
            except ShellError:
                raise ShellError(f"Error: No such object: {ref}", 1)
            data = {"Name": "/" + c.name, "State": {"Status": c.status, "ExitCode": c.exit_code},
                    "Config": {"Image": c.image_ref, "User": c.user, "Env": [f"{k}={v}" for k, v in c.env.items()]},
                    "HostConfig": {"PortBindings": {f"{p}/tcp": [{"HostPort": str(h)}] for h, p in c.ports.items()}},
                    "Mounts": [{"Name": v, "Destination": p} for p, v in c.volumes.items()]}
        else:
            data = {"Id": "sha256:" + img.id, "RepoTags": img.tags, "RepoDigests": [img.digest],
                    "Size": int(img.size * 1e6),
                    "Config": {"User": img.user, "WorkingDir": img.workdir, "Env": [f"{k}={v}" for k, v in img.env.items()],
                               "Cmd": img.cmd, "Entrypoint": img.entrypoint or None,
                               "ExposedPorts": {f"{p}/tcp": {} for p in img.exposed}, "Labels": img.labels or None,
                               "Healthcheck": bool(img.healthcheck)}}
        if fmt:
            path = re.findall(r"\.(\w+)", fmt)
            v = data
            for k in path:
                v = v.get(k, "") if isinstance(v, dict) else ""
            return v if isinstance(v, str) else json.dumps(v)
        return json.dumps([data], indent=4)

    def _docker_volume(self, args):
        eng = self.docker
        sub = args[0] if args else "ls"
        if sub == "create":
            name = args[1] if len(args) > 1 else self.docker.next_id("vol")[:12]
            eng.volumes.setdefault(name, {})
            return name
        if sub == "ls":
            return "DRIVER    VOLUME NAME\n" + "\n".join(f"local     {v}" for v in sorted(eng.volumes))
        if sub == "rm":
            for v in args[1:]:
                eng.volumes.pop(v, None)
            return "\n".join(args[1:])
        if sub == "inspect":
            return json.dumps([{"Name": args[1], "Driver": "local", "Mountpoint": f"/var/lib/docker/volumes/{args[1]}/_data"}], indent=4)
        raise ShellError(f"docker volume: unknown command: {sub}", 1)

    def _docker_system(self, args):
        if args and args[0] == "df":
            eng = self.docker
            total = sum(i.size for i in eng.images.values())
            return f"TYPE            TOTAL     SIZE\nImages          {len(eng.images):<10}{total:.0f}MB\nContainers      {len(eng.containers)}"
        if args and args[0] == "prune":
            eng = self.docker
            for cid in [c.id for c in eng.containers.values() if c.status == "exited"]:
                eng.containers.pop(cid)
            return "Deleted stopped containers. Total reclaimed space: 0B"
        raise ShellError("usage: docker system df | prune", 1)

    # ----- compose -----
    def _compose_file(self, args):
        name = None
        if "-f" in args:
            name = args[args.index("-f") + 1]
        for cand in ([name] if name else ["compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml"]):
            node = self.get(cand)
            if node is not None:
                import yaml
                try:
                    data = yaml.safe_load(node.content) or {}
                except yaml.YAMLError as e:
                    raise ShellError(f"yaml: {str(e).splitlines()[0]}", 15)
                if not isinstance(data, dict) or not isinstance(data.get("services"), dict):
                    raise ShellError(f"no service selected: {cand} needs a top-level `services:` map", 15)
                return cand, data
        raise ShellError("no configuration file provided: not found (looked for compose.yaml)", 14)

    def _docker_compose(self, args):
        eng = self.docker
        sub = next((a for a in args if not a.startswith("-") and (args.index(a) == 0 or args[args.index(a) - 1] != "-f")), "")
        fname, data = self._compose_file(args)
        project = posixpath.basename(self.cwd) or "forge"
        services = data["services"]
        if sub == "config":
            import yaml
            return yaml.safe_dump(data, sort_keys=False).rstrip()
        if sub in ("down", "stop"):
            out = []
            for c in list(eng.containers.values()):
                if c.project == project:
                    c.status = "exited"
                    if sub == "down":
                        eng.containers.pop(c.id)
                    out.append(f" ✔ Container {c.name}  {'Removed' if sub == 'down' else 'Stopped'}")
            return "\n".join(out)
        if sub == "ps":
            rows = [f"{'NAME':<24}{'SERVICE':<12}{'STATUS':<22}PORTS"]
            for c in eng.containers.values():
                if c.project == project:
                    status = "Up 3 seconds" if c.status == "running" else f"Exited ({c.exit_code})"
                    rows.append(f"{c.name:<24}{c.service:<12}{status:<22}"
                                + ", ".join(f"0.0.0.0:{h}->{p}/tcp" for h, p in c.ports.items()))
            return "\n".join(rows)
        if sub == "logs":
            return "\n".join(f"{c.service}  | {ln}" for c in eng.containers.values() if c.project == project for ln in c.logs)
        if sub not in ("up", "start"):
            raise ShellError(f"docker compose: unknown command {sub or '(none)'}: try up, down, ps, logs", 1)
        # dependency order
        order, seen, visiting = [], set(), set()

        def visit(s):
            if s in seen:
                return
            if s in visiting:
                raise ShellError(f"dependency cycle detected: {s}", 1)
            if s not in services:
                raise ShellError(f"service \"{s}\" depends on undefined service", 1)
            visiting.add(s)
            deps = (services[s] or {}).get("depends_on") or []
            for d in (deps if isinstance(deps, list) else list(deps)):
                visit(d)
            visiting.discard(s)
            seen.add(s)
            order.append(s)
        for s in services:
            visit(s)
        out = []
        for s in order:
            spec = services[s] or {}
            name = spec.get("container_name") or f"{project}-{s}-1"
            for old in [c for c in eng.containers.values() if c.name == name]:
                eng.containers.pop(old.id)
            if "build" in spec:
                b = spec["build"]
                ctx = b if isinstance(b, str) else b.get("context", ".")
                dfile = "Dockerfile" if isinstance(b, str) else b.get("dockerfile", "Dockerfile")
                node = self.get(posixpath.join(self.abspath(ctx), dfile))
                if node is None:
                    raise ShellError(f"failed to solve: failed to read dockerfile: open {dfile}: no such file", 1)
                build = self.docker_build(node.content, self._context(ctx), spec.get("image") or f"{project}-{s}")
                img = build.image
                out.append(f" ✔ {s}  Built")
            elif "image" in spec:
                img = eng.lookup(str(spec["image"])) or eng.base(str(spec["image"]))
                if img is None:
                    raise ShellError(f"Error response from daemon: pull access denied for {spec['image']}", 18)
            else:
                raise ShellError(f"service \"{s}\" has neither an image nor a build context specified", 15)
            env = spec.get("environment") or {}
            if isinstance(env, list):
                env = dict(x.split("=", 1) for x in env if "=" in x)
            ports = {}
            for p in spec.get("ports") or []:
                parts = str(p).split(":")
                if len(parts) >= 2:
                    ports[int(parts[-2])] = int(parts[-1].split("/")[0])
            vols = {}
            for v in spec.get("volumes") or []:
                src, _, dst = str(v).partition(":")
                vols[dst.split(":")[0]] = f"{project}_{src}" if not src.startswith((".", "/")) else src
                if not src.startswith((".", "/")):
                    eng.volumes.setdefault(f"{project}_{src}", {})
            c = self._new_container(img, str(spec.get("image") or f"{project}-{s}"), name, list(spec.get("command", "").split())
                                    if isinstance(spec.get("command"), str) else list(spec.get("command") or []),
                                    {str(k): str(v) for k, v in env.items()}, ports, vols, project=project, service=s)
            out.append(f" ✔ Container {name}  {'Started' if c.status == 'running' else 'Exited (' + str(c.exit_code) + ')'}")
        return "\n".join(out)

    # ----- curl -----
    def cmd_docker_compose(self, args):
        return self.cmd_docker(["compose"] + list(args))

    def cmd_curl(self, args):
        url = next((a for a in args if not a.startswith("-")), None)
        if url is None:
            raise ShellError("curl: try 'curl --help' for more information", 2)
        m = re.match(r"(?:https?://)?([\w.-]+)(?::(\d+))?(/.*)?", url)
        host, port = m.group(1), int(m.group(2) or (443 if url.startswith("https") else 80))
        if host not in ("localhost", "127.0.0.1", "0.0.0.0"):
            raise ShellError(f"curl: (6) Could not resolve host: {host}", 6)
        forwarded = self.kube_curl(port, m.group(3) or "/") if hasattr(self, "kube_curl") else None
        if forwarded is not None:
            return forwarded
        for c in self.docker.containers.values():
            if c.status == "running" and port in c.ports:
                if c.listens == c.ports[port]:
                    return c.response
                return Res("curl: (56) Recv failure: Connection reset by peer\n"
                           f"(the container publishes {port}->{c.ports[port]}, but the app inside listens on "
                           f"{c.listens if c.listens else 'nothing'})\n", 56)
        return Res(f"curl: (7) Failed to connect to {host} port {port} after 0 ms: Couldn't connect to server\n", 7)


def check_docker(fs, spec: dict) -> tuple[bool, str]:
    """Check the simulated engine against a challenge's `check: docker:` block.

    docker:
      image: {ref: lantern:1.0, max_mb: 200, non_root: true, user: app, stages: 2, base: python:3.12-slim,
              files: [/app/app.py], no_files: [/app/.env], env: {PORT: "8000"}, exposes: [8000],
              cmd: "python", healthcheck: true, packages: [flask]}
      images: [lantern:1.0]   no_images: [old:1]
      running: [{image: lantern:1.0, port: 8080, name: lamp, env: {K: v}, volume: data}]
      not_running: [lamp]
      serves: {8080: "Hello"}        curl localhost:8080 would answer that
      cached_steps: 3                the last build reused at least this many layers
      pushed: [registry.tallow.port/forge/lantern:1.0]
      compose: [web, db]             these compose services are running
      volume: {data: {visits.txt: "visit"}}
    """
    eng = fs.docker
    im = spec.get("image")
    if im:
        img = eng.lookup(im["ref"])
        if img is None:
            return False, f"There's no image tagged {im['ref']}: build it with -t {im['ref']}."
        if "max_mb" in im and img.size > float(im["max_mb"]):
            return False, f"{im['ref']} is {img.size:.0f} MB: it must be under {im['max_mb']} MB."
        if im.get("non_root") and img.user in ("root", "0", ""):
            return False, f"{im['ref']} still runs as root: add a USER."
        if "user" in im and img.user != im["user"]:
            return False, f"{im['ref']} runs as {img.user}, not {im['user']}."
        if "stages" in im and img.stages < int(im["stages"]):
            return False, f"{im['ref']} should be a multi-stage build ({im['stages']} stages)."
        if "base" in im and not img.base.startswith(str(im["base"])):
            return False, f"{im['ref']}'s final stage is built FROM {img.base}, not {im['base']}."
        for p in im.get("files", []) or []:
            if p not in img.files:
                return False, f"{p} isn't in the image."
        for p in im.get("no_files", []) or []:
            if p in img.files or any(f.startswith(p.rstrip("/") + "/") for f in img.files):
                return False, f"{p} shouldn't be in the image."
        for k, v in (im.get("env") or {}).items():
            if img.env.get(k) != str(v):
                return False, f"The image should set {k}={v}."
        for p in im.get("exposes", []) or []:
            if int(p) not in img.exposed:
                return False, f"The image should EXPOSE {p}."
        if "cmd" in im and im["cmd"] not in " ".join(img.entrypoint + img.cmd):
            return False, f"The image's command should run {im['cmd']}."
        if im.get("healthcheck") and not img.healthcheck:
            return False, "The image needs a HEALTHCHECK."
        for p in im.get("packages", []) or []:
            if p not in img.packages:
                return False, f"{p} isn't installed in the image."
    for ref in spec.get("images", []) or []:
        if eng.lookup(ref) is None:
            return False, f"There's no image {ref}."
    for ref in spec.get("no_images", []) or []:
        if eng.lookup(ref) is not None:
            return False, f"The image {ref} is still there."
    for want in spec.get("running", []) or []:
        hits = [c for c in eng.containers.values() if c.status == "running"]
        if "image" in want:
            target = eng.lookup(want["image"])
            hits = [c for c in hits if target is not None and c.image == target.id]
        if "name" in want:
            hits = [c for c in hits if c.name == want["name"]]
        if "port" in want:
            hits = [c for c in hits if int(want["port"]) in c.ports]
        for k, v in (want.get("env") or {}).items():
            hits = [c for c in hits if c.env.get(k) == str(v)]
        if "volume" in want:
            hits = [c for c in hits if want["volume"] in c.volumes.values()]
        if not hits:
            what = want.get("name") or want.get("image") or "the container"
            crashed = [c for c in eng.containers.values() if c.status == "exited" and c.exit_code]
            if crashed:
                return False, f"{what} isn't running: it crashed ({crashed[-1].logs[-1] if crashed[-1].logs else 'exit ' + str(crashed[-1].exit_code)})."
            return False, f"{what} isn't running as asked (check -d, -p, -e and --name)."
    for name in spec.get("not_running", []) or []:
        if any(c.name == name and c.status == "running" for c in eng.containers.values()):
            return False, f"{name} is still running."
    for port, text in (spec.get("serves") or {}).items():
        res = fs.cmd_curl([f"http://localhost:{port}/"])
        body = res.text if isinstance(res, Res) else res
        if isinstance(res, Res) and res.status or str(text) not in body:
            return False, f"curl localhost:{port} doesn't get an answer from the app."
    if "cached_steps" in spec:
        last = eng.builds[-1] if eng.builds else None
        if last is None or last.cached < int(spec["cached_steps"]):
            return False, f"The last build reused {last.cached if last else 0} cached layer(s): it should reuse at least {spec['cached_steps']}."
    for ref in spec.get("pushed", []) or []:
        if norm_image(ref) not in eng.registry:
            return False, f"{ref} hasn't been pushed to the registry."
    for svc in spec.get("compose", []) or []:
        if not any(c.service == svc and c.status == "running" for c in eng.containers.values()):
            return False, f"The compose service {svc} isn't running."
    for vol, files in (spec.get("volume") or {}).items():
        store = eng.volumes.get(vol)
        if store is None:
            return False, f"There's no volume called {vol}."
        for p, text in (files or {}).items():
            if str(text) not in store.get(p, ""):
                return False, f"{p} in the volume {vol} doesn't hold what it should."
    return True, ""


def setup_docker(fs, spec: dict):
    """`setup: docker:` — images already built or pulled, containers already running.

    docker:
      pulled: [python:3.12-slim]
      build: [{dockerfile: /home/hero/app/Dockerfile, context: /home/hero/app, tag: app:1.0}]
      run: [{image: app:1.0, name: app, ports: {8080: 8000}, env: {...}}]
      login: [registry.tallow.port]
    """
    for ref in spec.get("pulled", []) or []:
        fs.docker.base(ref)
    for b in spec.get("build", []) or []:
        node = fs.get(b["dockerfile"])
        fs.docker_build(node.content, fs._context(b.get("context", posixpath.dirname(b["dockerfile"]))), b.get("tag"))
    for r in spec.get("run", []) or []:
        img = fs.docker.lookup(r["image"]) or fs.docker.base(r["image"])
        fs._new_container(img, r["image"], r.get("name"), r.get("cmd", []), r.get("env", {}),
                          {int(k): int(v) for k, v in (r.get("ports") or {}).items()}, r.get("volumes", {}))
    for host in spec.get("login", []) or []:
        fs.docker.logged_in.add(host)
    fs.docker.builds = []
