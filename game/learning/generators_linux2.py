"""Generators for the deeper Rootlands: Linux Tiers 3-6 (text and pipes, processes, scripting, services).

Shell puzzles are checked by the validator, which runs every accepted example
through the simulated shell. Bash-reading puzzles take their answer from
actually running the snippet.
"""
from __future__ import annotations

from .generators import DIRS, FILES, LOG_LINES, USERS, WORDS, gen, log_content, mc
from .shell import FileSystem, build_fs

ITEMS = ["salt", "rope", "lamp oil", "iron", "flour", "wax", "silk", "amber"]
NAMES = ["maren", "bram", "wren", "ivo", "pell", "hollis", "odile", "tamsin", "sefa", "lutfa"]
PROCS = ["grubworm", "barrow-wight", "ghoul-miner", "lantern-eater", "rust-mite", "bone-clerk", "mud-golem"]


def _out(src: str, setup: dict | None = None) -> str:
    fs = build_fs(setup) if setup else FileSystem()
    out, _, _ = fs.capture(src)
    return out.rstrip("\n")


def _lines(r, n, words=LOG_LINES):
    return [f"{h:02d}:{r.randint(0, 59):02d} {w}" for h, w in zip(sorted(r.sample(range(24), n)), r.choices(words, k=n))]


# ================================================================ Tier 3: text and pipes
@gen("linux.text.redirect")
def what_is_left(r):
    a, b, c = r.sample(WORDS, 3)
    ops = r.choice([(">", ">>", ">>"), (">", ">>", ">"), (">>", ">", ">>"), (">", ">", ">>")])
    src = f"echo {a} {ops[0]} f.txt\necho {b} {ops[1]} f.txt\necho {c} {ops[2]} f.txt\ncat f.txt"
    out = _out(src)
    return {"type": "trace", "label": "Predict", "difficulty": 2,
            "prompt": "f.txt doesn't exist yet. What does the last line print? (Separate lines with spaces.)",
            "code": src, "answers": [out.replace("\n", " "), out],
            "explanation": "> empties the file before writing; >> adds to the end. Walk through it: the file ends "
                           f"up holding: {out.replace(chr(10), ', ')}.",
            "hint": "Each single > starts the file again from empty."}


@gen("linux.text.redirect")
def keep_the_errors(r):
    d = r.choice(DIRS)
    errfile = r.choice(["errors.txt", "problems.log", "failed.txt"])
    return {"type": "shell", "difficulty": 2,
            "prompt": f"Run `ls /{d} /home/hero`, but send ONLY its error messages into {errfile}. "
                      "The normal output should still appear on screen.",
            "setup": {"cwd": "/home/hero", "files": {"/home/hero/map.txt": "m"}},
            "check": {"content": {f"/home/hero/{errfile}": "No such file"}, "output_contains": ["map.txt"],
                      "output_excludes": ["No such file"], "allow_fail": True},
            "accepted_examples": [f"ls /{d} /home/hero 2> {errfile}"],
            "explanation": "Errors travel on stream 2 (stderr). 2> FILE redirects just that stream.",
            "hint": "Normal output is stream 1, errors are stream 2."}


@gen("linux.text.pipes")
def count_the_lines(r):
    word = r.choice(["ERROR", "WARN", "gate", "bell"])
    lines = [f"{h:02d}:00 " + (f"{word} " if r.random() < 0.45 else "") + r.choice(LOG_LINES) for h in range(8)]
    if not any(word in ln for ln in lines):
        lines[2] = f"02:00 {word} roots stirred"
    f = r.choice(["watch.log", "tower.log", "keep.log"])
    n = sum(word in ln for ln in lines)
    return {"type": "shell",
            "prompt": f"How many lines of {f} contain \"{word}\"? Use a pipe, and print just the number.",
            "setup": {"cwd": "/home/hero", "files": {f"/home/hero/{f}": "\n".join(lines) + "\n"}},
            "check": {"output_equals": str(n), "must_use": ["|"]},
            "accepted_examples": [f"grep {word} {f} | wc -l"],
            "explanation": "grep keeps the matching lines; wc -l counts what flows into it. (grep -c does it alone.)"}


@gen("linux.text.pipes")
def predict_pipeline(r):
    names = r.sample(NAMES, 5)
    tool = r.choice(["sort | head -n 1", "sort -r | head -n 1", "sort | tail -n 1", "head -n 3 | tail -n 1"])
    src = f"cat names.txt | {tool}"
    out = _out(src, {"files": {"/home/hero/names.txt": "\n".join(names) + "\n"}})
    return {"type": "fill", "label": "Predict", "difficulty": 2,
            "prompt": f"names.txt holds the names below, one per line. What does `{src}` print?",
            "code": "\n".join(names), "answers": [out], "case_insensitive": True,
            "explanation": f"Each command works on what the previous one printed. The result: {out}."}


@gen("linux.text.grep")
def grep_with_flag(r):
    lines = [r.choice(["Error", "error", "ERROR", "ok", "ok", "note"]) + ": " + r.choice(LOG_LINES) for _ in range(6)]
    lines[0] = "ERROR: " + r.choice(LOG_LINES)
    lines[1] = "ok: " + r.choice(LOG_LINES)
    f = r.choice(["sentry.log", "tower.log"])
    setup = {"cwd": "/home/hero", "files": {f"/home/hero/{f}": "\n".join(lines) + "\n"}}
    kind = r.choice(["i", "v", "c", "n"])
    task, cmd = {
        "i": ("Show every line mentioning \"error\" in ANY case.", f"grep -i error {f}"),
        "v": ("Show every line that does NOT start with \"ok\".", f"grep -v '^ok' {f}"),
        "c": ("Print how many lines mention \"error\", in any case: just the number.", f"grep -ic error {f}"),
        "n": ("Show the lines starting with \"ERROR\" (exact case), with their line numbers.", f"grep -n '^ERROR' {f}"),
    }[kind]
    want = _out(cmd, setup)
    return {"type": "shell", "difficulty": 2, "prompt": f"In {f}: {task}", "setup": setup,
            "check": {"output_equals": want}, "accepted_examples": [cmd],
            "explanation": {"i": "-i ignores case.", "v": "-v inverts the match; ^ anchors it to the line's start.",
                            "c": "-c counts matching lines; -i ignores case.",
                            "n": "-n adds line numbers; ^ anchors to the start."}[kind],
            "hint": "One grep flag does it."}


@gen("linux.text.grep")
def which_regex(r):
    cases = [
        ("lines that START with #", "'^#'", ["'#$'", "'#'", "'[^#]'"], "^ anchors to the start of the line."),
        ("lines that END with a semicolon", "';$'", ["'^;'", "';'", "'$;'"], "$ anchors to the end of the line."),
        ("lines containing a digit", "'[0-9]'", ["'0-9'", "'^[0-9]$'", "'[^0-9]'"], "[0-9] is any one digit."),
        ("EMPTY lines", "'^$'", ["'$^'", "' '", "'^ $'"], "^$: the start, then immediately the end."),
        ("\"gray\" or \"grey\"", "'gr[ae]y'", ["'gr(a|e)y'", "'gray|grey'", "'gr.y.'"],
         "[ae] is one character: a or e. (The | forms need grep -E.)"),
    ]
    what, right, wrong, why = r.choice(cases)
    return mc(r, f"Which plain grep pattern matches {what}?", right, wrong, why, difficulty=2)


@gen("linux.text.find")
def find_by_name(r):
    ext = r.choice(["scroll", "rune", "bak", "map"])
    base = r.choice(DIRS)
    files = {f"/home/hero/{base}/{w}.{ext}": "x" for w in r.sample(WORDS, 2)}
    files[f"/home/hero/{base}/{r.choice(DIRS)}/{r.choice(WORDS)}.{ext}"] = "x"
    files[f"/home/hero/{base}/{r.choice(WORDS)}.txt"] = "x"
    cmd = f"find {base} -name '*.{ext}'"
    want = _out(cmd, {"files": files})
    return {"type": "shell", "prompt": f"List every .{ext} file anywhere under the folder {base}.",
            "setup": {"cwd": "/home/hero", "files": files}, "check": {"output_equals": want},
            "accepted_examples": [cmd, f"find {base} -type f -name '*.{ext}'"],
            "explanation": "find searches the whole tree. Quote the pattern so the shell leaves the * alone.",
            "hint": "find FOLDER -name 'PATTERN'"}


@gen("linux.text.find")
def find_by_age(r):
    days = r.choice([7, 30, 60])
    older = r.random() < 0.5
    files = {}
    for w in r.sample(WORDS, 5):
        files[f"/var/stores/{w}.log"] = {"content": "x", "age": r.choice([1, 3, days + 5, days * 3])}
    sign = "+" if older else "-"
    cmd = f"find /var/stores -type f -mtime {sign}{days}"
    want = _out(cmd, {"files": files})
    if not want:
        files["/var/stores/extra.log"] = {"content": "x", "age": days * 2 if older else 0}
        want = _out(cmd, {"files": files})
    word = f"MORE than {days} days ago" if older else f"within the last {days} days"
    return {"type": "shell", "difficulty": 2, "prompt": f"List the files under /var/stores last changed {word}.",
            "setup": {"files": files}, "check": {"output_equals": want},
            "accepted_examples": [cmd],
            "explanation": f"-mtime +N means more than N days ago, -N means less than N days ago.",
            "hint": "+ is older, - is newer."}


@gen("linux.text.sort_count")
def tally_names(r):
    pool = r.sample(NAMES, 4)
    counts = dict(zip(pool, r.sample([1, 2, 3, 4, 5], 4)))
    seq = [n for n, c in counts.items() for _ in range(c)]
    r.shuffle(seq)
    setup = {"cwd": "/home/hero", "files": {"/home/hero/visits.txt": "\n".join(seq) + "\n"}}
    if r.random() < 0.5:
        cmd = "sort visits.txt | uniq -c | sort -rn"
        task = "Count each name and show the counts, biggest first."
    else:
        cmd = "sort visits.txt | uniq -c | sort -rn | head -n 1"
        task = "Show ONLY the most frequent visitor, with their count."
    return {"type": "shell", "difficulty": 3, "prompt": f"visits.txt has one name per visit. {task}",
            "setup": setup, "check": {"output_equals": _out(cmd, setup)}, "accepted_examples": [cmd],
            "explanation": "sort groups equal lines, uniq -c counts each group, sort -rn puts the biggest first.",
            "hint": "uniq only merges ADJACENT lines."}


@gen("linux.text.sort_count")
def predict_sort(r):
    nums = r.sample([3, 7, 9, 12, 25, 40, 100, 250], 4)
    numeric = r.random() < 0.5
    cmd = "sort -n nums.txt" if numeric else "sort nums.txt"
    out = _out(cmd, {"files": {"/home/hero/nums.txt": "\n".join(map(str, nums)) + "\n"}})
    first = out.split("\n")[0]
    return {"type": "fill", "label": "Predict", "difficulty": 2,
            "prompt": f"nums.txt holds the numbers below. What is the FIRST line printed by `{cmd}`?",
            "code": "\n".join(map(str, nums)), "answers": [first],
            "explanation": ("-n compares numbers, so the smallest comes first." if numeric else
                            "Without -n, sort compares TEXT character by character, so \"100\" sorts before \"25\".")}


@gen("linux.text.cut_tr")
def cut_a_column(r):
    sep = r.choice([",", ":", ";"])
    cols = ["name", "guild", "gold", "town"]
    rows = [sep.join([n, r.choice(["wardens", "smiths", "scribes"]), str(r.randint(1, 99)), r.choice(["rootholm", "lowtown"])])
            for n in r.sample(NAMES, 4)]
    k = r.randint(1, 4)
    f = "roster.txt"
    setup = {"cwd": "/home/hero", "files": {f"/home/hero/{f}": "\n".join(rows) + "\n"}}
    cmd = f"cut -d'{sep}' -f{k} {f}"
    return {"type": "shell", "difficulty": 2,
            "prompt": f"Each line of {f} is {sep.join(cols)} (separated by '{sep}'). Print only the {cols[k - 1]} column.",
            "setup": setup, "check": {"output_equals": _out(cmd, setup)},
            "accepted_examples": [cmd, f"awk -F'{sep}' '{{print ${k}}}' {f}"],
            "explanation": f"-d sets the separator and -f{k} picks field {k}.",
            "hint": "cut needs the delimiter (-d) and the field number (-f)."}


@gen("linux.text.cut_tr")
def translate(r):
    text = " ".join(r.sample(["hold", "the", "gate", "light", "lamps", "ring", "bells", "north"], 3))
    kind = r.choice(["upper", "squeeze", "delete"])
    if kind == "upper":
        task, cmd = "in CAPITALS", "tr a-z A-Z < msg.txt"
        content = text
    elif kind == "squeeze":
        content = text.replace(" ", "   ")
        task, cmd = "with each run of spaces squeezed down to ONE space", "tr -s ' ' < msg.txt"
    else:
        content = text
        task, cmd = "with every letter e deleted", "tr -d e < msg.txt"
    setup = {"cwd": "/home/hero", "files": {"/home/hero/msg.txt": content + "\n"}}
    return {"type": "shell", "difficulty": 2, "prompt": f"Show msg.txt {task}, using tr.",
            "setup": setup, "check": {"output_equals": _out(cmd, setup), "must_use": ["tr"]},
            "accepted_examples": [cmd, "cat msg.txt | " + cmd.replace(" < msg.txt", "")],
            "explanation": "tr only reads stdin: feed it with < or a pipe. -s squeezes, -d deletes.",
            "hint": "tr won't open a file by itself."}


@gen("linux.text.sed")
def sed_swap(r):
    old, new = r.sample(["closed", "open", "dark", "lit", "north", "south", "low", "high"], 2)
    keys = r.sample(WORDS, 3)
    content = "\n".join(f"{k}={old if r.random() < 0.7 else new}" for k in keys) + f"\nnote={old} and {old}\n"
    setup = {"cwd": "/home/hero", "files": {"/home/hero/gate.conf": content}}
    cmd = f"sed -i 's/{old}/{new}/g' gate.conf"
    fs = build_fs(setup)
    fs.run(cmd)
    return {"type": "shell", "difficulty": 2,
            "prompt": f"In gate.conf, replace EVERY \"{old}\" with \"{new}\", editing the file itself.",
            "setup": setup, "check": {"content_equals": {"/home/hero/gate.conf": fs.get("/home/hero/gate.conf").content}},
            "accepted_examples": [cmd],
            "explanation": "s/old/new/g replaces every match on each line (g), and -i writes the file back.",
            "hint": "Without g, only the first match on each line changes. Without -i, nothing is saved."}


@gen("linux.text.sed")
def sed_range(r):
    lines = [f"line {i}: {w}" for i, w in enumerate(r.sample(LOG_LINES, 7), 1)]
    a = r.randint(2, 4)
    b = a + r.randint(1, 2)
    setup = {"cwd": "/home/hero", "files": {"/home/hero/chant.txt": "\n".join(lines) + "\n"}}
    if r.random() < 0.5:
        cmd, task = f"sed -n '{a},{b}p' chant.txt", f"Print only lines {a} to {b} of chant.txt, using sed."
    else:
        cmd, task = f"sed '{a}d' chant.txt", f"Show chant.txt WITHOUT line {a}, using sed (don't change the file)."
    return {"type": "shell", "difficulty": 2, "prompt": task, "setup": setup,
            "check": {"output_equals": _out(cmd, setup), "must_use": ["sed"]}, "accepted_examples": [cmd],
            "explanation": "-n turns off printing so p prints just the range; d deletes the addressed line."}


@gen("linux.text.awk")
def awk_fields(r):
    rows = [f"{r.choice(['mon', 'tue', 'wed', 'thu'])} {r.choice(ITEMS[:3] + ITEMS[5:])} {r.randint(1, 60)}"
            for _ in range(5)]
    setup = {"cwd": "/home/hero", "files": {"/home/hero/trade.log": "\n".join(rows) + "\n"}}
    kind = r.choice(["sum", "filter", "column"])
    if kind == "sum":
        cmd, task = "awk '{s += $3} END {print s}' trade.log", "Print the TOTAL of the 3rd column."
    elif kind == "filter":
        k = r.choice([20, 30, 40])
        cmd, task = f"awk '$3 > {k}' trade.log", f"Show the lines whose 3rd column is more than {k}."
    else:
        cmd, task = "awk '{print $2, $3}' trade.log", "Print just the 2nd and 3rd columns."
    want = _out(cmd, setup)
    if not want.strip():
        cmd, task = "awk '{print $2, $3}' trade.log", "Print just the 2nd and 3rd columns."
        want = _out(cmd, setup)
    return {"type": "shell", "difficulty": 2 if kind != "sum" else 3,
            "prompt": f"trade.log lines are DAY ITEM AMOUNT. {task}", "setup": setup,
            "check": {"output_equals": want}, "accepted_examples": [cmd],
            "explanation": "awk splits each line on spaces: $1, $2, $3... A pattern alone prints matching lines; "
                           "END runs after the last line."}


@gen("linux.text.awk")
def awk_predict(r):
    words = r.sample(["oak", "ash", "elm", "yew", "fir"], 3)
    line = " ".join(words)
    prog, why = r.choice([("{print $NF}", "$NF is the last field."), ("{print NF}", "NF is the number of fields."),
                          ("{print $2}", "$2 is the second field."), ("{print $1 $3}", "Side by side, values join with no space.")])
    out = _out(f"echo '{line}' | awk '{prog}'")
    return {"type": "fill", "label": "Predict", "difficulty": 2,
            "prompt": f"What does  echo '{line}' | awk '{prog}'  print?", "answers": [out],
            "explanation": why}


@gen("linux.text.xargs")
def xargs_or_not(r):
    cmd = r.choice(["rm", "mkdir", "chmod +x", "touch"])
    right = f"cat list.txt | xargs {cmd}"
    wrong = [f"cat list.txt | {cmd}", f"{cmd} < list.txt", f"cat list.txt > {cmd}"]
    return mc(r, f"list.txt holds names, one per line. Which runs `{cmd}` on every name in it?", right, wrong,
              f"{cmd.split()[0]} takes ARGUMENTS and ignores stdin. xargs turns the lines into arguments.",
              why={f"cat list.txt | {cmd}": f"{cmd.split()[0]} never reads the pipe.",
                   f"{cmd} < list.txt": f"{cmd.split()[0]} never reads stdin.",
                   f"cat list.txt > {cmd}": f"That writes a FILE named {cmd.split()[0]}."},
              difficulty=2)


@gen("linux.text.xargs")
def find_then_act(r):
    ext = r.choice(["tmp", "bak", "old"])
    base = r.choice(DIRS)
    doomed = [f"/home/hero/{base}/{w}.{ext}" for w in r.sample(WORDS, 2)] + [f"/home/hero/{base}/{r.choice(DIRS)}/x.{ext}"]
    keep = f"/home/hero/{base}/{r.choice(FILES)}"
    return {"type": "shell", "difficulty": 2,
            "prompt": f"Delete every .{ext} file anywhere under {base}, by piping find's list into xargs.",
            "setup": {"cwd": "/home/hero", "files": {**{d: "x" for d in doomed}, keep: "keep"}},
            "check": {"absent": doomed, "is_file": [keep], "must_use": ["xargs"]},
            "accepted_examples": [f"find {base} -name '*.{ext}' | xargs rm"],
            "explanation": "find prints the paths; xargs hands them to rm as arguments."}


# ================================================================ Tier 4: processes
def _procs(r, target: str, extra: dict | None = None):
    pid = r.randint(41, 89) * 100 + r.randint(0, 99)
    procs = [{"pid": pid, "cmd": target, "user": "hero", "cpu": round(r.uniform(60, 99), 1), "state": "R", **(extra or {})}]
    for k, other in enumerate(r.sample([p for p in PROCS if p != target], 2)):
        procs.append({"pid": pid + 37 + k * 11, "cmd": other, "user": r.choice(["hero", "root"]),
                      "cpu": round(r.uniform(0, 3), 1)})
    return pid, procs


@gen("linux.proc.ps")
def find_the_pid(r):
    target = r.choice(PROCS)
    pid, procs = _procs(r, target)
    return {"type": "shell", "prompt": f"Print the PID of the process named {target}.",
            "setup": {"procs": procs}, "check": {"output_contains": [str(pid)]},
            "accepted_examples": [f"pgrep {target}", f"ps aux | grep {target}"],
            "explanation": f"pgrep NAME prints matching PIDs. ps aux | grep {target} shows the whole line."}


@gen("linux.proc.ps")
def ps_columns(r):
    col, right, wrong, why = r.choice([
        ("STAT", "the process's state (R, S, T, Z...)", ["its PID", "its CPU share", "who started it"],
         "STAT is the state: R running, S sleeping, T stopped, Z zombie."),
        ("PPID", "the PID of its parent", ["its priority", "its process group", "the previous PID used"],
         "PPID = parent PID: the process that started this one."),
        ("%CPU", "its share of CPU time", ["how many CPUs it may use", "its priority", "its PID"],
         "%CPU is how much processor time it's using."),
        ("TTY", "the terminal it's attached to (? for none)", ["its user", "its type", "its time limit"],
         "TTY is the terminal; daemons show ? because they have none."),
    ])
    return mc(r, f"In ps output, what does the {col} column show?", right, wrong, why)


@gen("linux.proc.signals")
def end_it(r):
    target = r.choice(PROCS)
    stubborn = r.random() < 0.5
    pid, procs = _procs(r, target, {"ignores": ["TERM", "INT"]} if stubborn else None)
    note = f" It ignores the polite `kill {pid}`." if stubborn else ""
    ex = [f"kill -9 {pid}", f"kill -KILL {pid}"] if stubborn else [f"kill {pid}", f"kill -9 {pid}", f"pkill {target}"]
    return {"type": "shell", "difficulty": 2 if stubborn else 1,
            "prompt": f"{target} (PID {pid}) belongs to you and must go.{note} End it.",
            "setup": {"procs": procs}, "check": {"proc_absent": [target]}, "accepted_examples": ex,
            "explanation": "kill sends TERM, which a program may catch or ignore. kill -9 sends KILL, which it can't."
                           if stubborn else "kill PID sends TERM, asking it to exit cleanly."}


@gen("linux.proc.signals")
def signal_numbers(r):
    name, num, what = r.choice([("KILL", "9", "can't be caught or ignored"), ("TERM", "15", "the polite default"),
                                ("HUP", "1", "\"hang up\": often means reload config"),
                                ("INT", "2", "what Ctrl+C sends")])
    return {"type": "fill", "difficulty": 2, "prompt": f"What is the signal NUMBER of SIG{name} ({what})?",
            "answers": [num], "explanation": "HUP 1, INT 2, KILL 9, TERM 15."}


@gen("linux.proc.jobs")
def job_control(r):
    kind = r.choice(["background", "resume", "kill"])
    target = r.choice(["./sift.sh", "./dig.sh", "./tally.sh"])
    if kind == "background":
        secs = r.choice([300, 600, 900])
        return {"type": "shell", "prompt": f"Run `sleep {secs}` in the background.",
                "check": {"jobs": 1, "proc_present": ["sleep"]}, "accepted_examples": [f"sleep {secs} &"],
                "explanation": "A trailing & starts it as a background job."}
    n = r.randint(1, 3)
    procs = [{"pid": 4300 + k, "cmd": f"./job{k}.sh", "user": "hero", "job": k, "state": "S"} for k in range(1, n)]
    procs.append({"pid": 4300 + n, "cmd": target, "user": "hero", "job": n, "state": "T" if kind == "resume" else "S"})
    if kind == "resume":
        return {"type": "shell", "difficulty": 2,
                "prompt": f"Job {n} ({target}) is stopped. Let it keep running in the background.",
                "setup": {"procs": procs}, "check": {"proc_state": {target: "S"}},
                "accepted_examples": [f"bg %{n}"], "explanation": "bg %N resumes stopped job N in the background."}
    return {"type": "shell", "difficulty": 2,
            "prompt": f"Stop background job {n} ({target}) using its JOB number, not its PID.",
            "setup": {"procs": procs}, "check": {"proc_absent": [target]},
            "accepted_examples": [f"kill %{n}"], "explanation": "%N names a job: kill %N signals job N."}


@gen("linux.proc.jobs")
def jobs_terms(r):
    right, wrong, why = r.choice([
        ("nohup", ["bg", "fg", "jobs"], "nohup makes a command ignore the hang-up signal sent at logout."),
        ("fg", ["bg", "nohup", "kill"], "fg brings a job to the foreground."),
        ("bg", ["fg", "nohup", "jobs"], "bg resumes a STOPPED job in the background."),
    ])
    task = {"nohup": "keeps a command running after you log out",
            "fg": "brings background job 2 to the front: ___ %2",
            "bg": "lets a stopped job carry on in the background"}[right]
    return mc(r, f"Which command {task}?", right, wrong, why)


@gen("linux.proc.states")
def reap_the_zombie(r):
    parent = r.choice(["ledgerd", "scribe-master", "bellwright"])
    child = r.choice(["copyist", "runner", "page"])
    ppid = r.randint(70, 79) * 100
    zpid = ppid + r.randint(2, 9)
    procs = [{"pid": ppid, "cmd": parent, "user": "hero"},
             {"pid": zpid, "cmd": child, "user": "hero", "ppid": ppid, "state": "Z"}]
    return {"type": "shell", "difficulty": 3,
            "prompt": f"A zombie {child} (PID {zpid}) won't leave, even with kill -9. Make it go away.",
            "setup": {"procs": procs}, "check": {"proc_absent": [str(zpid)]},
            "accepted_examples": [f"kill {ppid}", f"pkill {parent}"],
            "explanation": "A zombie is already dead. End its PARENT; init adopts the zombie and reaps it.",
            "hint": "ps -ef shows each process's PPID."}


@gen("linux.proc.states")
def stat_letters(r):
    letter, meaning, wrong = r.choice([
        ("Z", "zombie: exited, waiting to be collected by its parent", ["running", "stopped", "sleeping"]),
        ("T", "stopped (paused)", ["terminated", "running", "zombie"]),
        ("D", "waiting on I/O, can't be interrupted", ["dead", "daemon", "stopped"]),
        ("S", "sleeping: waiting for something", ["stopped", "system", "zombie"]),
        ("R", "running or ready to run", ["removed", "root's", "sleeping"]),
    ])
    return mc(r, f"What does state {letter} mean in ps?", meaning, wrong,
              "R running, S sleeping, D uninterruptible I/O wait, T stopped, Z zombie.")


@gen("linux.proc.env")
def export_one(r):
    var, val = r.choice([("REALM", "north"), ("EDITOR", "nano"), ("GUILD", "wardens"), ("LANTERN", "lit")])
    return {"type": "shell", "prompt": f"Set {var} to {val} so that programs you start can see it.",
            "check": {"env": {var: val}}, "accepted_examples": [f"export {var}={val}"],
            "explanation": "export puts the variable into the environment that child processes copy."}


@gen("linux.proc.env")
def child_or_parent(r):
    var = r.choice(["REALM", "TORCH", "MOOD"])
    exported = r.random() < 0.5
    first = f"export {var}=lit" if exported else f"{var}=lit"
    out = _out(f"{first}\nbash -c 'echo \"[${var}]\"'")
    return {"type": "fill", "label": "Predict", "difficulty": 2,
            "prompt": f"You run:  {first}   then   bash -c 'echo \"[${var}]\"'.  What prints?",
            "answers": [out],
            "explanation": "Only EXPORTED variables reach child processes like a new bash." if not exported
                           else "export put it in the environment, so the child bash sees it."}


# ================================================================ Tier 5: scripting
@gen("linux.script.basics")
def make_it_run(r):
    name = r.choice(["ward.sh", "bells.sh", "count.sh", "lamps.sh"])
    msg = r.choice(["The ward holds.", "Bells rung.", "Lamps lit."])
    return {"type": "shell",
            "prompt": f"{name} won't run (\"Permission denied\"). Make it executable for you, then run it.",
            "setup": {"files": {f"/home/hero/{name}": {"content": f"#!/bin/bash\necho '{msg}'\n", "mode": "644"}}},
            "check": {"output_contains": [msg], "mode": {f"/home/hero/{name}": "--x------"}},
            "accepted_examples": [f"chmod +x {name} && ./{name}", f"chmod u+x {name}; ./{name}"],
            "explanation": "A script needs x permission to run as ./script. (bash script.sh would run it without x.)"}


@gen("linux.script.vars")
def quote_or_not(r):
    val = r.choice(["Old  Bram", "two  spaces", "a   gap"])
    form, why = r.choice([("echo $v", "Unquoted, the value splits into words; echo joins them with ONE space."),
                          ("echo \"$v\"", "Double quotes keep the value exactly, spaces and all."),
                          ("echo '$v'", "Single quotes stop expansion: you get $v itself.")])
    src = f"v=\"{val}\"\n{form}"
    out = _out(src)
    return {"type": "trace", "label": "Predict", "difficulty": 2,
            "prompt": "What does the second line print? (Count the spaces!)", "code": src, "answers": [out],
            "explanation": why}


@gen("linux.script.vars")
def arithmetic(r):
    a, b = r.randint(2, 9), r.randint(2, 9)
    op = r.choice(["+", "*", "-", "/", "%"])
    src = f"a={a * (3 if op == '/' else 1)}\nb={b}\necho $((a {op} b))"
    out = _out(src)
    return {"type": "trace", "label": "Predict", "difficulty": 1, "prompt": "What does this print?",
            "code": src, "answers": [out],
            "explanation": "$(( )) does whole-number arithmetic. / drops the remainder; % is the remainder."}


@gen("linux.script.exit_codes")
def and_or_chain(r):
    a = r.choice(["true", "false"])
    b = r.choice(["true", "false"])
    src = f"{a} && echo one || echo two\n{b} || echo three; echo four"
    out = _out(src)
    return {"type": "trace", "label": "Predict", "difficulty": 2,
            "prompt": "true always succeeds and false always fails. What does this print? (Separate lines with spaces.)",
            "code": src, "answers": [out.replace("\n", " "), out],
            "explanation": "&& runs the next part only after success, || only after failure, and ; always."}


@gen("linux.script.exit_codes")
def last_status(r):
    cmd, status, why = r.choice([("true", "0", "true always exits 0."), ("false", "1", "false always exits 1."),
                                 ("ls /no/such/place", "2", "ls uses 2 for serious trouble, like a missing path."),
                                 ("grep zzz /etc/hostname", "1", "grep exits 1 when nothing matched."),
                                 ("frobnicate", "127", "127 means \"command not found\".")])
    out = _out(f"{cmd} 2>/dev/null; echo $?")
    return {"type": "fill", "label": "Predict", "difficulty": 2,
            "prompt": f"What does  {cmd}; echo $?  print as its last line?", "answers": [out.split("\n")[-1]],
            "explanation": why}


@gen("linux.script.conditionals")
def test_trace(r):
    x, y = r.randint(1, 20), r.randint(1, 20)
    op = r.choice(["-lt", "-gt", "-eq", "-ge"])
    s = r.choice(["warden", "smith"])
    src = (f"gold={x}\nneed={y}\nrank={s}\nif [ \"$gold\" {op} \"$need\" ] && [ \"$rank\" = warden ]; then\n"
           f"    echo enter\nelif [ \"$gold\" {op} \"$need\" ]; then\n    echo wait\nelse\n    echo turn back\nfi")
    out = _out(src)
    return {"type": "trace", "label": "Predict", "difficulty": 2, "prompt": "What does this print?",
            "code": src, "answers": [out],
            "explanation": f"{x} {op} {y} is {'true' if out != 'turn back' else 'false'}; "
                           f"rank is {s}. The first branch whose test succeeds runs."}


@gen("linux.script.conditionals")
def which_test(r):
    what, right, wrong = r.choice([
        ("$f is an existing regular file", "[ -f \"$f\" ]", ["[ -d \"$f\" ]", "[ -z \"$f\" ]", "[ -n \"$f\" ]"]),
        ("$dir is an existing folder", "[ -d \"$dir\" ]", ["[ -f \"$dir\" ]", "[ -e $dir/ ]", "[ -x \"$dir\" ]"]),
        ("$name is empty", "[ -z \"$name\" ]", ["[ -n \"$name\" ]", "[ $name = \"\" ]", "[ -e \"$name\" ]"]),
        ("the number $n is at least 10", "[ \"$n\" -ge 10 ]", ["[ \"$n\" >= 10 ]", "[ \"$n\" -gt 10 ]", "[ $n => 10 ]"]),
        ("$a and $b are the same text", "[ \"$a\" = \"$b\" ]", ["[ \"$a\" -eq \"$b\" ]", "[ $a == $b", "[ \"$a\" := \"$b\" ]"]),
    ])
    return mc(r, f"Which test is true when {what}?", right, wrong,
              "-f file, -d folder, -z empty, -n non-empty; numbers -eq -ne -lt -le -gt -ge; text = and !=.",
              difficulty=2)


@gen("linux.script.loops")
def loop_trace(r):
    kind = r.choice(["for", "while", "seq"])
    if kind == "for":
        words = r.sample(["ash", "oak", "elm", "yew"], 3)
        src = f"for t in {' '.join(words)}; do\n    echo \"$t\"\ndone | tail -n 1"
    elif kind == "while":
        n = r.randint(3, 6)
        step = r.choice([1, 2])
        src = f"n={n}\ntotal=0\nwhile [ $n -gt 0 ]; do\n    total=$((total + n))\n    n=$((n - {step}))\ndone\necho $total"
    else:
        a = r.randint(2, 5)
        src = f"count=0\nfor i in $(seq 1 {a}); do\n    count=$((count + i * i))\ndone\necho $count"
    out = _out(src)
    return {"type": "trace", "label": "Predict", "difficulty": 2, "prompt": "What does this print?",
            "code": src, "answers": [out], "explanation": f"Walk the loop one turn at a time. It ends with {out}."}


@gen("linux.script.loops")
def loop_files(r):
    ext = r.choice(["txt", "log", "md"])
    suffix = r.choice(["bak", "old", "orig"])
    names = [f"{w}.{ext}" for w in r.sample(WORDS, 3)]
    other = f"{r.choice(WORDS)}.png"
    return {"type": "shell", "difficulty": 2,
            "prompt": f"With a for loop, copy every .{ext} file here to NAME.{suffix} (e.g. {names[0]} -> {names[0]}.{suffix}).",
            "setup": {"files": {**{f"/home/hero/{n}": "x" for n in names}, f"/home/hero/{other}": "p"}},
            "check": {"is_file": [f"/home/hero/{n}.{suffix}" for n in names] + [f"/home/hero/{n}" for n in names],
                      "absent": [f"/home/hero/{other}.{suffix}"], "must_use": ["for"]},
            "accepted_examples": [f"for f in *.{ext}; do cp \"$f\" \"$f.{suffix}\"; done"],
            "explanation": f"for f in *.{ext} runs the body once per match, with $f set to each name."}


@gen("linux.script.functions")
def args_trace(r):
    args = r.sample(["red", "green", "blue", "gold", "ash"], r.randint(2, 4))
    expr, why = r.choice([("$#", "$# is how many arguments."), ("$1", "$1 is the first."),
                          ("$2 $1", "$2 then $1."), ("$#-$1", "$# is the count; $1 the first."),
                          ("shift; echo $1", "shift drops $1, so the old $2 becomes $1.")])
    body = expr if expr.startswith("shift") else f"echo {expr}"
    src = f"#!/bin/bash\n{body}"
    fs = build_fs({"files": {"/home/hero/args.sh": {"content": src + "\n", "mode": "755"}}})
    out, _, _ = fs.capture("./args.sh " + " ".join(args))
    return {"type": "trace", "label": "Predict", "difficulty": 2,
            "prompt": f"args.sh is run as  ./args.sh {' '.join(args)}.  What does it print?",
            "code": src, "answers": [out.strip()], "explanation": why}


@gen("linux.script.functions")
def function_trace(r):
    a, b = r.randint(2, 9), r.randint(2, 9)
    src = (f"double() {{\n    echo $(( $1 * 2 ))\n}}\nx=$(double {a})\ny=$(double $x)\necho \"$x $y {b}\"")
    out = _out(src)
    return {"type": "trace", "label": "Predict", "difficulty": 2, "prompt": "What does this print?",
            "code": src, "answers": [out],
            "explanation": "A function's output can be captured with $( ). Inside it, $1 is the function's own argument."}


@gen("linux.script.strict")
def strict_flags(r):
    flag, right, wrong = r.choice([
        ("-e", "exit as soon as a command fails", ["print each command first", "fail on unset variables", "run as root"]),
        ("-u", "treat an unset variable as an error", ["exit on any failure", "print each command first", "ignore errors"]),
        ("-o pipefail", "make a pipeline fail if ANY command in it fails",
         ["run pipelines in parallel", "exit on unset variables", "stop at the first pipe"]),
        ("-x", "print each command before running it", ["exit on failure", "treat unset variables as errors",
                                                        "make the script executable"]),
    ])
    return mc(r, f"In a bash script, what does  set {flag}  do?", right, wrong,
              "set -e: stop on failure. -u: unset variables are errors. -o pipefail: any failing stage fails "
              "the pipeline. -x: trace each command.")


@gen("linux.script.strict")
def strict_trace(r):
    strict = r.random() < 0.5
    first, last = r.sample(["start", "ready", "lamps lit", "begin", "bells rung", "gate open"], 2)
    fail = r.choice(["ls /no/such/scroll 2>/dev/null", "false", "grep zzz /etc/hostname", "cd /no/such/hall 2>/dev/null"])
    src = ("set -e\n" if strict else "") + f"echo {first}\n{fail}\necho {last}"
    out = _out(src)
    return {"type": "trace", "label": "Predict", "difficulty": 2,
            "prompt": "What does this script print? (Separate lines with spaces.)", "code": src,
            "answers": [out.replace("\n", " "), out],
            "explanation": f"set -e stops at the failing command, so \"{last}\" never prints." if strict else
                           "Without set -e, bash carries on after a failed command."}


CRON_CASES = [("0 * * * *", "at the start of every hour"), ("*/10 * * * *", "every 10 minutes"),
              ("30 2 * * *", "every day at 02:30"), ("0 9 * * 1-5", "at 09:00, Monday to Friday"),
              ("0 0 1 * *", "at midnight on the 1st of every month"), ("15 18 * * 0", "at 18:15 every Sunday"),
              ("0 */6 * * *", "every 6 hours, on the hour"), ("45 23 * * 6", "at 23:45 every Saturday")]


@gen("linux.script.cron")
def read_cron(r):
    k = r.randrange(len(CRON_CASES))
    sched, right = CRON_CASES[k]
    wrong = [d for s, d in CRON_CASES if s != sched]
    return mc(r, f"When does this crontab line run?   {sched}  /usr/local/bin/task.sh", right, wrong,
              "The fields are minute, hour, day of month, month, day of week.")


@gen("linux.script.cron")
def write_cron(r):
    sched, words = r.choice(CRON_CASES)
    script = r.choice(["sweep.sh", "backup.sh", "ring.sh", "tally.sh"])
    return {"type": "shell", "difficulty": 3,
            "prompt": f"Install a crontab that runs /usr/local/bin/{script} {words}. (Pipe the line into `crontab -`.)",
            "check": {"cron": [{"schedule": sched, "command": f"/usr/local/bin/{script}"}]},
            "accepted_examples": [f"echo '{sched} /usr/local/bin/{script}' | crontab -"],
            "explanation": f"{sched}: minute, hour, day of month, month, day of week.",
            "hint": "* means every; */N means every Nth."}


# ================================================================ Tier 6: services
PACKAGES = {"tree": "list folders as a tree", "htop": "a friendlier top", "farlight": "a lighthouse beacon daemon",
            "inkpot": "a tiny text editor", "bellwright": "rings the hours", "jq": "slice and filter JSON"}


@gen("linux.sys.packages")
def install_package(r):
    name = r.choice(list(PACKAGES))
    tool = r.choice(["apt", "dnf"])
    remove = r.random() < 0.3
    setup = {"repo": {n: {"version": "1.0", "summary": s} for n, s in PACKAGES.items()}}
    if remove:
        setup["packages"] = [name]
        return {"type": "shell", "difficulty": 1,
                "prompt": f"This {'Debian' if tool == 'apt' else 'Fedora'} keep no longer needs {name}. Remove it.",
                "setup": setup, "check": {"not_installed": [name]},
                "accepted_examples": [f"sudo {tool} remove {name}", f"sudo {tool} remove -y {name}"],
                "explanation": f"{tool} remove uninstalls a package. It changes the system, so it needs sudo."}
    return {"type": "shell", "difficulty": 1,
            "prompt": f"This is a {'Debian' if tool == 'apt' else 'Fedora'} keep. Install the package {name}.",
            "setup": setup, "check": {"installed": [name]},
            "accepted_examples": [f"sudo {tool} install {name}", f"sudo {tool} install -y {name}"],
            "explanation": f"{tool} install fetches a package and its dependencies. It needs sudo."}


@gen("linux.sys.packages")
def which_family(r):
    distro, right = r.choice([("Ubuntu", "apt"), ("Debian", "apt"), ("Fedora", "dnf"), ("Rocky Linux", "dnf")])
    wrong = [x for x in ["apt", "dnf", "pacman", "brew"] if x != right]
    return mc(r, f"Which package manager do you use on {distro}?", right, wrong,
              "Debian and Ubuntu use apt (.deb packages); Fedora, RHEL and Rocky use dnf (.rpm).")


@gen("linux.sys.units")
def unit_lines(r):
    want, right, wrong, why = r.choice([
        ("which program the service runs", "ExecStart=", ["WantedBy=", "After=", "Description="],
         "ExecStart= is the command systemd runs."),
        ("that it should start after the network is up", "After=network.target",
         ["WantedBy=network.target", "Requires=boot", "Restart=network"], "After= orders startup."),
        ("that it's restarted when it crashes", "Restart=on-failure",
         ["After=failure", "WantedBy=restart", "ExecReload="], "Restart= tells systemd to bring it back."),
        ("which target pulls it in when enabled", "WantedBy=multi-user.target",
         ["After=multi-user.target", "ExecStart=multi-user", "Target=boot"], "WantedBy= in [Install] is used by enable."),
        ("which user it runs as", "User=lantern", ["Owner=lantern", "RunAs=lantern", "ExecStart=sudo -u lantern"],
         "User= drops root privileges for the service."),
    ])
    return mc(r, f"Which unit-file line says {want}?", right, wrong, why, difficulty=2)


@gen("linux.sys.systemctl")
def service_task(r):
    name = r.choice(["bellringer", "watchfire", "drawbridge", "cistern", "ferryman"])
    task = r.choice(["start", "stop", "enable", "both"])
    states = {"start": ("inactive", True), "stop": ("active", True), "enable": ("active", False),
              "both": ("inactive", False)}
    active, enabled = states[task]
    want = {"start": {"active": True}, "stop": {"active": False}, "enable": {"enabled": True},
            "both": {"active": True, "enabled": True}}[task]
    words = {"start": "is stopped. Start it now", "stop": "must be stopped right now",
             "enable": "is running, but won't come back after a reboot. Make it start at boot",
             "both": "should run now AND at every boot. Make it so, in one command"}[task]
    cmd = {"start": f"sudo systemctl start {name}", "stop": f"sudo systemctl stop {name}",
           "enable": f"sudo systemctl enable {name}", "both": f"sudo systemctl enable --now {name}"}[task]
    return {"type": "shell", "difficulty": 2 if task == "both" else 1, "prompt": f"The {name} service {words}.",
            "setup": {"services": {name: {"description": name.title(), "active": active, "enabled": enabled}}},
            "check": {"service": {name: want}}, "accepted_examples": [cmd],
            "explanation": "start/stop = now; enable/disable = at boot. enable --now does both. Changes need sudo."}


@gen("linux.sys.systemctl")
def now_or_boot(r):
    verb, right, wrong = r.choice([
        ("enable", "start it automatically at boot", ["start it right now", "restart it", "reload its config"]),
        ("start", "run it right now (not at boot)", ["start it at every boot", "install it", "reload its config"]),
        ("reload", "make it re-read its config without stopping", ["stop and start it", "start it at boot",
                                                                   "reload the unit files"]),
        ("disable", "stop it from starting at boot", ["stop it right now", "uninstall it", "hide its logs"]),
    ])
    return mc(r, f"What does  sudo systemctl {verb} lantern  do?", right, wrong,
              "start/stop act now; enable/disable act at boot; reload re-reads config in place.")


@gen("linux.sys.journal")
def read_journal(r):
    units = r.sample(["drawbridge", "bellringer", "cistern", "ferryman", "watchfire"], 3)
    target = units[0]
    msgs = r.sample(["chain jammed at link 40", "water level low", "rope frayed", "flame guttered",
                     "gears grinding", "bell cracked", "toll unpaid"], 5)
    journal = [[units[k % 3], r.choice(["info", "err", "warning"]), m] for k, m in enumerate(msgs)]
    journal.append([target, "err", msgs[0] if journal[0][0] == target else "seized at dawn"])
    setup = {"services": {u: {"description": u.title(), "active": "active", "enabled": True} for u in units},
             "journal": journal}
    if r.random() < 0.5:
        cmd = f"journalctl -u {target}"
        task = f"Show the journal for the {target} unit only."
    else:
        cmd = "journalctl -p err"
        task = "Show only the error-level (and worse) messages."
    want = _out(cmd, setup)
    return {"type": "shell", "difficulty": 2, "prompt": task, "setup": setup,
            "check": {"output_equals": want}, "accepted_examples": [cmd],
            "explanation": "journalctl -u UNIT filters by service; -p err keeps priority err and more severe."}


@gen("linux.sys.journal")
def priority_order(r):
    a, b = r.sample(["emerg", "alert", "crit", "err", "warning", "notice", "info", "debug"], 2)
    order = ["emerg", "alert", "crit", "err", "warning", "notice", "info", "debug"]
    worse = a if order.index(a) < order.index(b) else b
    return mc(r, f"Which is MORE severe: {a} or {b}?", worse, [x for x in (a, b) if x != worse] + ["They're equal"],
              "Most severe first: emerg, alert, crit, err, warning, notice, info, debug.", n=2)


@gen("linux.sys.boot")
def boot_next(r):
    stages = ["the firmware (UEFI/BIOS)", "the bootloader (GRUB)", "the kernel and initramfs", "systemd (PID 1)",
              "the default target (multi-user)"]
    k = r.randrange(len(stages) - 1)
    return mc(r, f"During boot, what comes right AFTER {stages[k]}?", stages[k + 1],
              [s for i, s in enumerate(stages) if i != k + 1 and i != k],
              "Firmware → GRUB → kernel + initramfs → systemd → target.")
