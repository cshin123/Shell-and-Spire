"""Challenge generators: fresh questions every time, so answers can't be memorized.

Hand-written YAML challenges are great for teaching, but after a few battles
you start recognizing the question instead of thinking about it. Generators fix
that. Each one is a small function that takes a random number generator and
returns a raw challenge dict, exactly like an entry in challenges.yaml, with
new file names, paths, permission bits, numbers and phrasing each time.

Correct answers are never typed in by hand here. They are *computed*: by
running the simulated shell, by applying a chmod spec, or by doing the
arithmetic. That keeps every generated question honest, and the content
validator runs each generator many times to prove it.

Add a generator with the @gen decorator:

    @gen("linux.fs.paths")
    def resolve_path(r):
        ...
        return {"type": "fill", "prompt": ..., "answers": [...], "explanation": ...}

id, concept and difficulty are filled in for you.
"""
from __future__ import annotations

import math
import posixpath
import random
from typing import Callable

from .content import Challenge, challenge_from_raw
from .shell import MAN_PAGES, Node, apply_symbolic, build_fs, mode_string

Gen = Callable[[random.Random], dict]
GENERATORS: dict[str, list[tuple[str, Gen]]] = {}


def gen(concept: str):
    def register(fn: Gen) -> Gen:
        GENERATORS.setdefault(concept, []).append((fn.__name__, fn))
        return fn
    return register


def generate(concept_id: str, rng: random.Random | None = None, name: str | None = None,
             avoid: set[str] | None = None) -> Challenge | None:
    """Build one fresh challenge for a concept, or None if it has no generators."""
    rng = rng or random.Random()
    gens = GENERATORS.get(concept_id)
    if not gens:
        return None
    if name:
        gens = [g for g in gens if g[0] == name]
    fresh = [g for g in gens if not avoid or f"gen.{concept_id}.{g[0]}" not in avoid]
    gname, fn = rng.choice(fresh or gens)
    raw = fn(rng)
    raw.setdefault("difficulty", 1)
    raw["id"] = f"gen.{concept_id}.{gname}"
    raw["concept"] = concept_id
    raw["generated"] = True
    return challenge_from_raw(raw)


def mc(r: random.Random, prompt: str, correct: str, wrong: list[str], explanation: str,
       n: int = 4, why: dict | None = None, **extra) -> dict:
    """A multiple-choice dict with the correct answer plus n-1 distinct wrong options."""
    seen = {correct}
    picks = []
    for w in r.sample(wrong, len(wrong)):
        if w not in seen:
            seen.add(w)
            picks.append(w)
        if len(picks) == n - 1:
            break
    opts = [correct] + picks
    return {"type": "mc", "prompt": prompt, "options": opts, "answer": correct, "explanation": explanation,
            "wrong_explanations": {k: v for k, v in (why or {}).items() if k in opts}, **extra}


# ---------------------------------------------------------------- name pools
FILES = ["ledger.txt", "map.txt", "runes.log", "spells.md", "notes.txt", "oath.txt", "roster.csv",
         "watch.log", "herbs.txt", "census.csv", "tides.log", "letters.txt", "vows.md", "relics.txt"]
DIRS = ["scrolls", "maps", "archive", "relics", "journal", "quarry", "lanterns", "seeds", "forge",
        "vault", "atlas", "lore", "stores", "wards", "tomes", "camp"]
WORDS = ["north", "south", "east", "west", "old", "new", "deep", "high", "spring", "winter", "dawn", "dusk"]
USERS = ["maren", "wren", "bram", "ivo", "pell", "hollis"]
LOG_LINES = ["gate opened", "lantern lit", "patrol returned", "seal checked", "rune faded", "courier left",
             "storm passed", "vault sealed", "roots stirred", "bell rang", "ledger balanced", "tide rose",
             "map redrawn", "shade sighted", "well drawn", "forge cooled"]


def perms(mode: int) -> str:
    """0o640 -> 'rw-r-----'."""
    return mode_string(Node("f", False, mode))[1:]


def pick(r, pool, k=1):
    return r.sample(pool, k) if k > 1 else r.choice(pool)


def a_dir_path(r, depth=None, base="/home/hero") -> str:
    depth = depth or r.randint(1, 3)
    return posixpath.join(base, *r.sample(DIRS, depth))


def log_content(r, n) -> list[str]:
    hours = sorted(r.sample(range(0, 24), n))
    return [f"{h:02d}:{r.randint(0, 59):02d} {r.choice(LOG_LINES)}" for h in hours]


# ================================================================ Linux, Tier 1
FHS = [
    ("the configuration file for the ssh service", "/etc", "System-wide configuration lives in /etc."),
    ("the web server's access log", "/var/log", "Logs live under /var/log (var = variable data that grows)."),
    ("a scratch file any user can create that may vanish at reboot", "/tmp", "/tmp is for temporary files."),
    ("{u}'s personal notes", "/home/{u}", "Each user's own files live in /home/<name>."),
    ("the root user's own files", "/root", "root's home is /root, not /home/root."),
    ("the grep program, installed for every user", "/usr/bin", "Installed programs live in /usr/bin."),
    ("live information about running process 412", "/proc", "/proc is a window into running processes, made up by the kernel."),
    ("the device file for the first disk", "/dev", "Devices appear as files in /dev."),
    ("the list of user accounts (passwd)", "/etc", "/etc/passwd lists accounts: it's configuration, so /etc."),
    ("queued mail and spool data that grows over time", "/var", "/var holds data that changes as the system runs."),
]
TOP_DIRS = ["/etc", "/var/log", "/tmp", "/home/{u}", "/root", "/usr/bin", "/proc", "/dev", "/var", "/bin"]


@gen("linux.fs.hierarchy")
def where_does_it_live(r):
    desc, where, why = r.choice(FHS)
    u = r.choice(USERS)
    desc, where = desc.format(u=u), where.format(u=u)
    wrong = [d.format(u=u) for d in TOP_DIRS if d.format(u=u) != where]
    return mc(r, f"Where would you expect to find {desc}?", where, wrong, why)


@gen("linux.fs.hierarchy")
def name_the_directory(r):
    desc, where, why = r.choice([f for f in FHS if "{u}" not in f[1]])
    return {"type": "fill", "label": "Recall", "prompt": f"Type the absolute path of the top-level directory "
            f"that holds {desc}.", "answers": [where, where + "/"], "explanation": why,
            "hint": "It starts with / and is one or two levels deep."}


@gen("linux.fs.paths")
def resolve_relative(r):
    cwd = a_dir_path(r, r.randint(2, 3))
    steps = r.choice([
        ["..", pick(r, DIRS)], ["..", ".."], ["..", "..", pick(r, DIRS)], [".", pick(r, DIRS)],
        [pick(r, DIRS), ".."], [pick(r, DIRS), "..", pick(r, DIRS)], ["..", ".", pick(r, DIRS)],
    ])
    rel = "/".join(steps)
    result = posixpath.normpath(posixpath.join(cwd, rel))
    trail = [cwd]
    cur = cwd
    for s in steps:
        cur = posixpath.normpath(posixpath.join(cur, s))
        trail.append(f"{s} → {cur}")
    return {"type": "fill", "label": "Predict", "difficulty": 2,
            "prompt": f"You are in {cwd}. You type: cd {rel}   Where do you end up? (absolute path)",
            "answers": [result, result + "/"],
            "explanation": "Work through it one piece at a time: " + ";  ".join(trail[1:]) + ".",
            "hint": ".. goes up one level, . stays put, a name goes down."}


@gen("linux.fs.paths")
def which_is_absolute(r):
    absolute = r.choice(["/" + "/".join(r.sample(DIRS, r.randint(1, 3))), "/var/log/" + r.choice(FILES),
                         "/etc/" + r.choice(FILES)])
    rels = ["/".join(r.sample(DIRS, 2)), "../" + r.choice(DIRS), "./" + r.choice(FILES),
            r.choice(DIRS) + "/" + r.choice(FILES), "../../" + r.choice(DIRS), r.choice(FILES)]
    return mc(r, "Which of these is an ABSOLUTE path?", absolute, rels,
              "An absolute path starts with / (the root), so it means the same thing from anywhere. "
              "Everything else is relative to where you are now.")


@gen("linux.fs.paths")
def relative_hop(r):
    base = a_dir_path(r, r.randint(1, 2))
    a, b = r.sample(WORDS, 2)
    here, there = f"{base}/{a}", f"{base}/{b}"
    if r.random() < 0.5:
        sub = r.choice(DIRS)
        there = f"{base}/{b}/{sub}"
    rel = posixpath.relpath(there, here)
    return {"type": "shell", "difficulty": 2,
            "prompt": f"You stand in {here}. Using a RELATIVE path (no leading /), move into {there}.",
            "setup": {"cwd": here, "dirs": [here, there]},
            "check": {"cwd": there, "relative_only": True},
            "accepted_examples": [f"cd {rel}"],
            "explanation": f"From {here}, `..` climbs to {base}, then you walk down: cd {rel}",
            "hint": "Go up with .. first, then down into the folder you want."}


@gen("linux.nav.pwd_cd")
def predict_pwd(r):
    start = "/home/hero"
    d1 = r.choice(["/var/log", "/etc", "/usr/bin", "/tmp", "/home/hero/" + r.choice(DIRS)])
    seq = [f"cd {d1}"]
    cur = d1
    for _ in range(r.randint(1, 2)):
        move = r.choice(["..", "~", "/", "../..", "/etc", "/var/log"])
        if move == "~":
            cur = start
        elif move == "/":
            cur = "/"
        else:
            cur = posixpath.normpath(posixpath.join(cur, move))
        seq.append(f"cd {move}")
    return {"type": "fill", "label": "Predict", "difficulty": 2,
            "prompt": f"Starting in {start}, you run these in order, then pwd. What does pwd print?",
            "code": "\n".join(seq + ["pwd"]),
            "answers": [cur], "explanation": f"Follow each cd in turn. You finish in {cur}. "
                                             "(~ is your home, / is the root, .. is one level up; going "
                                             "above / just stays at /.)",
            "hint": "Track where you are after every line."}


@gen("linux.nav.pwd_cd")
def go_to(r):
    target, desc = r.choice([("/var/log", "where the realm keeps its logs"), ("/etc", "where system configuration lives"),
                             ("/tmp", "the temporary scratch space"), ("/usr/bin", "where installed programs live"),
                             ("/home/hero", "your home directory")])
    start = r.choice(["/var", "/etc", "/home/hero/" + r.choice(DIRS), "/tmp", "/usr"])
    if start == target:
        start = "/"
    return {"type": "shell", "prompt": f"You're in {start}. Travel to {desc}.",
            "setup": {"cwd": start, "dirs": [start]}, "check": {"cwd": target},
            "accepted_examples": ["cd ~" if target == "/home/hero" else f"cd {target}"],
            "explanation": f"An absolute path works from anywhere: cd {target}" +
                           (" (or just cd, or cd ~)." if target == "/home/hero" else "."),
            "hint": "Absolute paths start at /."}


@gen("linux.nav.ls")
def count_entries(r):
    d = a_dir_path(r, 1)
    visible = r.sample(FILES, r.randint(2, 5))
    hidden = ["." + h for h in r.sample(["secret", "config", "cache", "history", "keys", "wards"], r.randint(1, 3))]
    flag = r.choice(["", "-a"])
    n = len(visible) + (len(hidden) + 2 if flag else 0)
    listing = sorted(visible + hidden, key=lambda s: s.lstrip("."))
    cmd = f"ls {flag}".strip()
    return {"type": "fill", "label": "Predict", "difficulty": 2,
            "prompt": f"{d} contains exactly these entries. How many names does `{cmd}` print"
                      + (" (count everything it shows)?" if flag else "?"),
            "code": "   ".join(listing), "answers": [str(n)],
            "explanation": (f"ls hides names starting with a dot, so you see {len(visible)}." if not flag else
                            f"-a shows hidden names too, PLUS the two special entries . and ..: "
                            f"{len(visible)} + {len(hidden)} + 2 = {n}."),
            "hint": "Which names start with a dot? And does -a add anything extra?"}


@gen("linux.nav.ls")
def read_long_listing(r):
    fs = build_fs(None)
    d = "/home/hero/" + r.choice(DIRS)
    fs._mkdir_raw(d)
    names = r.sample(FILES, 3)
    owners = [r.choice(["hero"] + USERS) for _ in names]
    for name, owner in zip(names, owners):
        node = fs._write_raw(f"{d}/{name}", "x" * r.randint(10, 900), owner=owner)
        node.mode = r.choice([0o644, 0o600, 0o640, 0o755, 0o700, 0o664])
    sub = r.choice(DIRS)
    fs._mkdir_raw(f"{d}/{sub}")
    fs.cwd = d
    listing, _ = fs.run("ls -l")
    q = r.choice(["owner", "size", "dir"])
    if q == "owner":
        i = r.randrange(3)
        return mc(r, f"Here is `ls -l` in {d}. Who owns {names[i]}?", owners[i],
                  [u for u in ["hero"] + USERS if u != owners[i]],
                  "In ls -l the columns are: permissions, link count, owner, group, size, name.", code=listing)
    if q == "size":
        i = r.randrange(3)
        size = str(fs.get(f"{d}/{names[i]}").size)
        return {"type": "fill", "label": "Read", "prompt": f"Here is `ls -l` in {d}. How many bytes is {names[i]}?",
                "code": listing, "answers": [size],
                "explanation": "The number just before the name is the size in bytes."}
    return mc(r, f"Here is `ls -l` in {d}. Which entry is a directory?", sub, names,
              "A directory's permission string starts with d (drwx...). Files start with -.", code=listing)


@gen("linux.nav.ls")
def show_hidden(r):
    d = "/home/hero/" + r.choice(DIRS)
    hidden = "." + r.choice(["secret", "wards", "keys", "cache", "omens"])
    files = {f"{d}/{f}": "" for f in r.sample(FILES, 2)}
    files[f"{d}/{hidden}"] = "hidden"
    return {"type": "shell", "difficulty": 1,
            "prompt": f"Something is hiding in {d}. List EVERYTHING in it, hidden entries included.",
            "setup": {"cwd": "/home/hero", "dirs": [d], "files": files},
            "check": {"output_contains": [hidden]},
            "accepted_examples": [f"ls -a {d}"],
            "explanation": "Names starting with . are hidden. ls -a shows all of them.",
            "hint": "One ls flag reveals hidden names."}


@gen("linux.files.create")
def nested_dirs(r):
    parts = r.sample(DIRS, r.randint(3, 4))
    rel = "/".join(parts)
    return {"type": "shell", "difficulty": 2,
            "prompt": f"In ONE command, create the nested folders {rel} inside your home. None exist yet.",
            "setup": {"cwd": "/home/hero"}, "check": {"is_dir": [f"/home/hero/{rel}"]},
            "accepted_examples": [f"mkdir -p {rel}"],
            "explanation": "mkdir -p creates every missing parent along the way.",
            "hint": "One flag makes mkdir build the parents too."}


@gen("linux.files.create")
def touch_files(r):
    d = r.choice(DIRS)
    names = r.sample(FILES, 2)
    return {"type": "shell", "prompt": f"Create two empty files, {names[0]} and {names[1]}, inside the existing "
                                       f"folder {d} (you're in your home).",
            "setup": {"cwd": "/home/hero", "dirs": [f"/home/hero/{d}"]},
            "check": {"is_file": [f"/home/hero/{d}/{n}" for n in names]},
            "accepted_examples": [f"touch {d}/{names[0]} {d}/{names[1]}"],
            "explanation": "touch creates empty files, and takes several names at once.",
            "hint": "touch can take more than one path."}


@gen("linux.files.create")
def mkdir_flag(r):
    path = "/".join(r.sample(DIRS, 3))
    return {"type": "fill", "label": "Fill in", "prompt": f"mkdir ___ {path}   (so the missing parents get created too)",
            "answers": ["-p"], "explanation": "-p (parents) creates each missing folder in the path, and doesn't "
                                              "complain if it already exists."}


@gen("linux.files.copy_move")
def copy_into(r):
    f, d = r.choice(FILES), r.choice(DIRS)
    return {"type": "shell", "prompt": f"Copy {f} into the folder {d}. Keep the original where it is.",
            "setup": {"cwd": "/home/hero", "dirs": [f"/home/hero/{d}"], "files": {f"/home/hero/{f}": "data"}},
            "check": {"is_file": [f"/home/hero/{d}/{f}", f"/home/hero/{f}"]},
            "accepted_examples": [f"cp {f} {d}/"],
            "explanation": f"cp SOURCE DEST: cp {f} {d}/ puts a copy inside the folder.",
            "hint": "cp, then the file, then where it goes."}


@gen("linux.files.copy_move")
def rename(r):
    old, new = r.sample(FILES, 2)
    return {"type": "shell", "prompt": f"Rename {old} to {new}.",
            "setup": {"cwd": "/home/hero", "files": {f"/home/hero/{old}": "data"}},
            "check": {"is_file": [f"/home/hero/{new}"], "absent": [f"/home/hero/{old}"]},
            "accepted_examples": [f"mv {old} {new}"],
            "explanation": "Linux has no rename command for this: you mv the file to its new name.",
            "hint": "Renaming is moving."}


@gen("linux.files.copy_move")
def move_by_glob(r):
    d = r.choice(DIRS)
    ext = r.choice(["log", "txt", "md"])
    keep_ext = r.choice([e for e in ["csv", "dat", "ini"]])
    mover = [f"{w}.{ext}" for w in r.sample(WORDS, 3)]
    stay = [f"{w}.{keep_ext}" for w in r.sample(WORDS, 2)]
    files = {f"/home/hero/{f}": "x" for f in mover + stay}
    return {"type": "shell", "difficulty": 2,
            "prompt": f"Move every .{ext} file in your home into {d}/, and leave the other files where they are.",
            "setup": {"cwd": "/home/hero", "dirs": [f"/home/hero/{d}"], "files": files},
            "check": {"is_file": [f"/home/hero/{d}/{f}" for f in mover] + [f"/home/hero/{f}" for f in stay],
                      "absent": [f"/home/hero/{f}" for f in mover]},
            "accepted_examples": [f"mv *.{ext} {d}/"],
            "explanation": f"The glob *.{ext} expands to every name ending in .{ext} before mv runs.",
            "hint": "* matches any characters."}


@gen("linux.files.copy_move")
def copy_tree(r):
    src, dst = r.sample(DIRS, 2)
    f = r.choice(FILES)
    return {"type": "shell", "difficulty": 2,
            "prompt": f"Make a full copy of the folder {src} (and everything in it) called {dst}.",
            "setup": {"cwd": "/home/hero", "files": {f"/home/hero/{src}/{f}": "data"}},
            "check": {"is_file": [f"/home/hero/{dst}/{f}", f"/home/hero/{src}/{f}"]},
            "accepted_examples": [f"cp -r {src} {dst}"],
            "explanation": "cp skips folders unless you add -r (recursive).",
            "hint": "Folders need a flag."}


@gen("linux.files.remove")
def remove_matching(r):
    ext = r.choice(["tmp", "bak", "old"])
    doomed = [f"{w}.{ext}" for w in r.sample(WORDS, 3)]
    keep = r.sample(FILES, 2)
    files = {f"/home/hero/{f}": "x" for f in doomed + keep}
    return {"type": "shell", "difficulty": 2,
            "prompt": f"Delete every .{ext} file in your home, and nothing else.",
            "setup": {"cwd": "/home/hero", "files": files},
            "check": {"absent": [f"/home/hero/{f}" for f in doomed], "is_file": [f"/home/hero/{f}" for f in keep]},
            "accepted_examples": [f"rm *.{ext}"],
            "explanation": f"rm *.{ext} removes only names ending in .{ext}. Always check a glob before rm!",
            "hint": "A glob narrows rm to the right files."}


@gen("linux.files.remove")
def remove_tree(r):
    d = r.choice(DIRS)
    files = {f"/home/hero/{d}/{f}": "x" for f in r.sample(FILES, 2)}
    return {"type": "shell", "prompt": f"The folder {d} is full of old files. Delete the folder and everything in it.",
            "setup": {"cwd": "/home/hero", "files": files},
            "check": {"absent": [f"/home/hero/{d}"]},
            "accepted_examples": [f"rm -r {d}"],
            "explanation": "rm refuses folders without -r. rmdir only removes EMPTY folders.",
            "hint": "rm needs to go recursive."}


@gen("linux.files.remove")
def rm_or_rmdir(r):
    empty = r.random() < 0.5
    d = r.choice(DIRS)
    state = "is empty" if empty else f"still holds {r.randint(2, 9)} files"
    correct = f"rmdir {d}" if empty else f"rm -r {d}"
    wrong = [f"rm {d}", f"rmdir {d}", f"rm -r {d}", f"del {d}", f"rmdir -r {d}"]
    why = {f"rm {d}": "Plain rm won't remove a directory.", f"rmdir -r {d}": "rmdir has no -r option.",
           f"del {d}": "del is a Windows command."}
    if empty:
        why[f"rm -r {d}"] = "That works too, but rmdir is the safe choice: it refuses if anything is inside."
        wrong.remove(f"rm -r {d}")
    else:
        why[f"rmdir {d}"] = "rmdir only removes EMPTY directories."
    return mc(r, f"The folder {d} {state}. Which command removes it most appropriately?", correct, wrong,
              "rmdir is for empty folders (it's safe: it fails if anything is inside). rm -r removes a folder "
              "and all its contents.", why=why)


@gen("linux.view.files")
def head_tail_output(r):
    f = r.choice(["watch.log", "tides.log", "runes.log", "roster.csv", "ledger.txt"])
    lines = log_content(r, r.randint(5, 8))
    n = r.randint(2, 3)
    tail = r.random() < 0.5
    want = lines[-n:] if tail else lines[:n]
    word = "last" if tail else "first"
    return {"type": "shell", "prompt": f"Show only the {word} {n} lines of {f}.",
            "setup": {"cwd": "/home/hero", "files": {f"/home/hero/{f}": "\n".join(lines) + "\n"}},
            "check": {"output_equals": "\n".join(want)},
            "accepted_examples": [f"{'tail' if tail else 'head'} -n {n} {f}"],
            "explanation": f"{'tail' if tail else 'head'} -n {n} prints the {word} {n} lines.",
            "hint": "head shows the start, tail shows the end. -n sets how many."}


@gen("linux.view.files")
def predict_head(r):
    lines = log_content(r, r.randint(2, 6))
    f = r.choice(["watch.log", "tides.log", "runes.log"])
    k = r.randint(1, 9)
    tail = r.random() < 0.5
    if r.random() < 0.5:
        n = min(k, len(lines))
        return {"type": "fill", "label": "Predict", "difficulty": 2,
                "prompt": f"{f} contains the lines below. How many lines does `{'tail' if tail else 'head'} -n {k} {f}` print?",
                "code": "\n".join(lines), "answers": [str(n)],
                "explanation": f"It prints at most {k} lines, and the file only has {len(lines)}, so {n}.",
                "hint": "What if the file is shorter than -n?"}
    want = lines[-1] if tail else lines[0]
    return {"type": "fill", "label": "Predict",
            "prompt": f"{f} contains the lines below. What does `{'tail' if tail else 'head'} -n 1 {f}` print?",
            "code": "\n".join(lines), "answers": [want], "case_insensitive": True,
            "explanation": f"{'tail' if tail else 'head'} -n 1 prints the {'last' if tail else 'first'} line: {want}"}


HELP_FLAGS = [("ls", "-a", "include hidden entries"), ("ls", "-l", "long format: permissions, owner, group, size"),
              ("mkdir", "-p", "creates missing parents"), ("rm", "-r", "removes directories and their contents"),
              ("rm", "-f", "ignores missing files"), ("cp", "-r", "copies directories recursively"),
              ("head", "-n", "print the first N lines"), ("tail", "-n", "print the last N lines")]


@gen("linux.help.man")
def look_it_up(r):
    cmd = r.choice(sorted(MAN_PAGES))
    return {"type": "fill", "label": "Recall",
            "prompt": f"You can't remember how `{cmd}` works. Type a command that shows its manual or help text.",
            "answers": [f"man {cmd}", f"{cmd} --help"],
            "explanation": f"man {cmd} opens the manual; {cmd} --help prints a short usage summary.",
            "hint": "Three letters, short for 'manual'."}


@gen("linux.help.man")
def which_flag(r):
    cmd, flag, desc = r.choice(HELP_FLAGS)
    others = sorted({f for c, f, _ in HELP_FLAGS if c == cmd and f != flag} | {"-x", "-v", "-z", "-q"})
    return mc(r, f"According to `man {cmd}`, which option does this: \"{desc}\"?", flag, others,
              f"man {cmd} lists every option. {flag}: {desc}.")


@gen("linux.help.man")
def read_the_manual(r):
    cmd, flag, desc = r.choice([h for h in HELP_FLAGS if h[2] in MAN_PAGES[h[0]]])
    return {"type": "shell", "prompt": f"Use the built-in manual to look up the {cmd} command.",
            "setup": {"cwd": "/home/hero"}, "check": {"output_contains": [desc]},
            "accepted_examples": [f"man {cmd}"],
            "explanation": f"man {cmd} shows its options, like {flag}: {desc}.",
            "hint": "man, then the command name."}


# ================================================================ Linux, Tier 2: permissions
MODES = [0o644, 0o600, 0o640, 0o755, 0o750, 0o700, 0o664, 0o444, 0o711, 0o604, 0o751, 0o620]
CLASS_NAMES = {"u": "the owner", "g": "the group", "o": "everyone else"}


def who_can(mode: int, bit: int) -> str:
    who = [c for c, shift in (("u", 6), ("g", 3), ("o", 0)) if (mode >> shift) & bit]
    return {"": "Nobody", "u": "Only the owner", "ug": "The owner and the group", "uo": "The owner and everyone else",
            "g": "Only the group", "o": "Only everyone else (not owner or group)", "go": "The group and everyone else",
            "ugo": "Everyone"}["".join(who)]


@gen("linux.perm.rwx")
def who_can_do(r):
    mode = r.choice(MODES)
    f = r.choice(FILES)
    bit, verb = r.choice([(4, "read"), (2, "write to"), (1, "run (execute)")])
    s = "-" + perms(mode)
    correct = who_can(mode, bit)
    wrong = ["Nobody", "Only the owner", "The owner and the group", "Everyone", "Only the group",
             "The group and everyone else"]
    return mc(r, f"{f} has permissions {s}. Who can {verb} it?", correct, wrong,
              f"Split {s[1:]} into owner {s[1:4]}, group {s[4:7]}, others {s[7:10]}. "
              f"Look for {'r' if bit == 4 else 'w' if bit == 2 else 'x'} in each.")


@gen("linux.perm.rwx")
def can_they(r):
    mode = r.choice(MODES)
    f = r.choice(FILES)
    owner, other = r.sample(USERS, 2)
    in_group = r.random() < 0.4
    bit, verb = r.choice([(4, "read"), (2, "edit"), (1, "run")])
    shift = 3 if in_group else 0
    allowed = bool((mode >> shift) & bit)
    s = "-" + perms(mode)
    rel = f"is in the {owner} group" if in_group else "is not the owner and not in its group"
    listing = f"{s} {owner:<6} {owner:<6}  412 {f}"
    correct = "It works" if allowed else "Permission denied"
    cls = "group" if in_group else "others"
    trio = s[4:7] if in_group else s[7:10]
    return {"type": "mc", "prompt": f"{other.capitalize()} {rel}, and tries to {verb} {f}. What happens?",
            "code": listing, "options": ["It works", "Permission denied"], "answer": correct,
            "explanation": f"{other.capitalize()} falls in the {cls} class, whose bits are {trio}. "
                           f"{'It has' if allowed else 'It lacks'} the "
                           f"{'r' if bit == 4 else 'w' if bit == 2 else 'x'} bit, so: {correct.lower()}.",
            "difficulty": 2}


SYMBOLIC_TASKS = [
    ("u+x", "Give the owner permission to run it"),
    ("go-w", "Take away write permission from the group and from everyone else"),
    ("a+r", "Let everyone read it"),
    ("o=", "Remove every permission from 'others'"),
    ("g+w", "Let the group edit it"),
    ("u-w", "Make it read-only for the owner (remove the owner's write)"),
    ("o-r", "Stop everyone else from reading it"),
    ("ug+x", "Let the owner and the group run it"),
]


@gen("linux.perm.chmod_symbolic")
def symbolic_shell(r):
    for _ in range(20):
        spec, task = r.choice(SYMBOLIC_TASKS)
        start = r.choice(MODES)
        target = apply_symbolic(start, spec)
        if target != start:
            break
    f = r.choice(["deploy.sh", "warden.sh", "ward.sh", "lantern.sh"] + FILES)
    return {"type": "shell", "difficulty": 2,
            "prompt": f"{task}: {f}. Use the letter form of chmod this time (like u+x), not numbers.",
            "setup": {"cwd": "/home/hero", "files": {f"/home/hero/{f}": {"content": "x", "mode": f"{start:o}"}}},
            "check": {"mode": {f"/home/hero/{f}": f"{target:o}"}, "forbid_octal": True},
            "accepted_examples": [f"chmod {spec} {f}"],
            "explanation": f"chmod {spec} {f}. The letters before the sign say who (u owner, g group, "
                           f"o others, a all); + adds, - removes, = sets exactly.",
            "hint": "who (u g o a), then + - or =, then r w x."}


@gen("linux.perm.chmod_symbolic")
def symbolic_fill(r):
    for _ in range(30):
        spec, _ = r.choice(SYMBOLIC_TASKS)
        start = r.choice(MODES)
        target = apply_symbolic(start, spec)
        if target != start:
            break
    s1, s2 = perms(start), perms(target)
    return {"type": "fill", "label": "Fill in", "difficulty": 2,
            "prompt": f"A file is {s1}. Write ONE symbolic chmod spec (like u+x) that turns it into {s2}.",
            "answers": [spec], "symbolic": {"from": f"{start:o}", "to": f"{target:o}"},
            "explanation": f"Compare them class by class (owner, group, others). One answer: chmod {spec}.",
            "hint": "Find which class changed, and whether a letter was added or removed."}


@gen("linux.perm.chmod_octal")
def to_octal(r):
    mode = r.choice(MODES)
    s = perms(mode)
    parts = [s[0:3], s[3:6], s[6:9]]
    sums = [sum(v for ch, v in zip(p, (4, 2, 1)) if ch != "-") for p in parts]
    return {"type": "fill", "label": "Convert", "prompt": f"Write {s} as a 3-digit octal mode.",
            "answers": [f"{mode:o}"], "difficulty": 2,
            "explanation": "r=4, w=2, x=1, added up per class: " +
                           ", ".join(f"{p} = {n}" for p, n in zip(parts, sums)) + f" → {mode:o}.",
            "hint": "Add 4 for r, 2 for w, 1 for x, separately for owner, group and others."}


@gen("linux.perm.chmod_octal")
def from_octal(r):
    mode = r.choice(MODES)
    s = perms(mode)
    wrong = [perms(m) for m in MODES if m != mode]
    return mc(r, f"chmod {mode:o} file. Which permissions does the file end up with?", s, wrong,
              f"Each digit is one class: {mode:o} → " +
              ", ".join(f"{d}={perms(int(d) << 6)[:3]}" for d in f"{mode:o}") + ".")


OCTAL_TASKS = [
    (0o600, "only the owner can read and write it; nobody else can do anything"),
    (0o644, "the owner can read and write; everyone else can only read"),
    (0o755, "the owner can do everything; everyone else can read and run it"),
    (0o700, "only the owner can read, write and run it"),
    (0o640, "the owner reads and writes, the group only reads, others get nothing"),
    (0o750, "the owner can do everything, the group can read and run, others get nothing"),
    (0o444, "everyone can read it, and nobody can change it"),
]


@gen("linux.perm.chmod_octal")
def octal_shell(r):
    target, desc = r.choice(OCTAL_TASKS)
    start = r.choice([m for m in MODES if m != target])
    f = r.choice(["deploy.sh", "vault.key", "orders.txt"] + FILES)
    return {"type": "shell", "difficulty": 2, "prompt": f"Set {f} so that {desc}. Use the numeric form.",
            "setup": {"cwd": "/home/hero", "files": {f"/home/hero/{f}": {"content": "x", "mode": f"{start:o}"}}},
            "check": {"mode": {f"/home/hero/{f}": f"{target:o}"}},
            "accepted_examples": [f"chmod {target:o} {f}"],
            "explanation": f"chmod {target:o} {f}: one digit each for owner, group, others (r=4 w=2 x=1).",
            "hint": "Work out each digit separately."}


def all_generators() -> list[tuple[str, str, Gen]]:
    return [(c, n, fn) for c, gens in GENERATORS.items() for n, fn in gens]


# Systems design generators live in their own module but register here.
from . import generators_sd  # noqa: E402,F401
from . import generators_alg  # noqa: E402,F401
from . import generators_alg2  # noqa: E402,F401
from . import generators_linux2  # noqa: E402,F401
from . import generators_ops  # noqa: E402,F401
from . import generators_ops2  # noqa: E402,F401
from . import generators_m5  # noqa: E402,F401
