"""Write-a-script problems for the Scriptorium of the Wardens (Linux Tier 5).

The player writes a bash script in the code editor. It runs in the simulated
shell against several hidden setups (files, arguments, stdin), and passes when
its output, exit status and resulting files match what's asked.
"""
from __future__ import annotations

import shlex
from dataclasses import dataclass, field

from .coderun import Verdict
from .shell import build_fs, check_state
from .shellparse import ParseError, parse


@dataclass
class ScriptTest:
    args: list[str] = field(default_factory=list)
    files: dict = field(default_factory=dict)
    stdin: str | None = None
    out: str | None = None            # exact stdout (trailing spaces and blank last lines ignored)
    status: int | str | None = 0      # an exit status, "nonzero", or None for "don't care"
    check: dict = field(default_factory=dict)
    out_excludes: list[str] = field(default_factory=list)
    visible: bool = False             # shown as an example in the prompt


@dataclass
class ScriptProblem:
    id: str
    concept: str
    title: str
    file: str
    prompt: str
    starter: str
    solution: str
    tests: list[ScriptTest]
    hint: str = ""
    explanation: str = ""
    difficulty: int = 2
    lang: str = "bash"

    def full_prompt(self) -> str:
        ex = [t for t in self.tests if t.visible]
        lines = [self.prompt.strip()]
        if ex:
            lines += ["", "Examples:"]
            for t in ex:
                files = ", ".join(sorted(p.rsplit("/", 1)[-1] for p in t.files)) if t.files else ""
                cmd = f"./{self.file}" + "".join(" " + shlex.quote(a) for a in t.args)
                if t.stdin is not None:
                    cmd = f"(input: {t.stdin.strip()!r})  {cmd}"
                lines.append(f"$ {cmd}" + (f"     [files here: {files}]" if files else ""))
                if t.out:
                    lines += t.out.rstrip("\n").split("\n")
                if t.status not in (0, None):
                    lines.append(f"(exit status {t.status})")
        return "\n".join(lines)

    def judge(self, code: str) -> Verdict:
        return run_script_problem(self, code)


def _norm(s: str) -> str:
    return "\n".join(x.rstrip() for x in s.rstrip("\n").split("\n")).strip("\n")


def run_script_problem(p: ScriptProblem, code: str) -> Verdict:
    try:
        parse(code)
    except ParseError as e:
        return Verdict(False, f"Syntax error{f' on line {e.line}' if e.line else ''}: {e}", line=e.line or None)
    total = len(p.tests)
    for k, t in enumerate(p.tests):
        setup = {"cwd": "/home/hero", "files": dict(t.files)}
        setup["files"][f"/home/hero/{p.file}"] = {"content": code, "mode": "755"}
        fs = build_fs(setup)
        cmd = f"./{p.file}" + "".join(" " + shlex.quote(a) for a in t.args)
        out, err, status = fs.capture(cmd, t.stdin)
        problem = None
        if "ran too long" in err:
            problem = "Your script ran too long and was stopped. Does a loop never end?"
        elif t.out is not None and _norm(out) != _norm(t.out):
            problem = "The output is different."
        elif t.status == "nonzero" and status == 0:
            problem = "It should fail (a non-zero exit status), but it exited 0."
        elif isinstance(t.status, int) and status != t.status:
            problem = f"The exit status should be {t.status}, but it was {status}."
        elif any(x in out for x in t.out_excludes):
            problem = "It printed something it shouldn't have."
        elif t.check:
            ok, why = check_state(fs, t.check, out)
            if not ok:
                problem = why
        if problem:
            details = [f"Test {k + 1} of {total}: $ {cmd}"]
            if t.files:
                details.append("Files: " + ", ".join(sorted(f.replace("/home/hero/", "") for f in t.files)))
            if t.stdin is not None:
                details.append("Input: " + repr(t.stdin))
            if t.out is not None:
                details.append("Expected: " + (" / ".join(_norm(t.out).split("\n")) or "(nothing)"))
            details.append("Got: " + (" / ".join(_norm(out).split("\n")) or "(nothing)")
                           + (f"   (exit {status})" if status else ""))
            if err.strip():
                details.append("Errors: " + " / ".join(err.strip().split("\n")[:2]))
            line = None
            if "line " in err:
                try:
                    line = int(err.split("line ", 1)[1].split(":", 1)[0])
                except ValueError:
                    line = None
            return Verdict(False, problem, details, line, tests=k, total=total)
    return Verdict(True, f"All {total} tests passed.", tests=total, total=total)


def T(**kw) -> ScriptTest:
    return ScriptTest(**kw)


SCRIPTS: dict[str, ScriptProblem] = {}


def _add(p: ScriptProblem):
    SCRIPTS[p.id] = p


# ---------------------------------------------------------------- basics
_add(ScriptProblem(
    "lantern_count", "linux.script.basics", "The Lamplighter's Tally", "tally.sh",
    "Write tally.sh. It prints how many .lamp files are in the current folder, as:\n"
    "Lanterns lit: N",
    "#!/bin/bash\n# count the .lamp files here\n",
    "#!/bin/bash\ncount=$(ls *.lamp 2>/dev/null | wc -l)\necho \"Lanterns lit: $count\"\n",
    [T(files={"/home/hero/north.lamp": "", "/home/hero/south.lamp": "", "/home/hero/map.txt": ""},
       out="Lanterns lit: 2", visible=True),
     T(files={"/home/hero/a.lamp": "", "/home/hero/b.lamp": "", "/home/hero/c.lamp": "", "/home/hero/x.lampx": ""},
       out="Lanterns lit: 3"),
     T(files={"/home/hero/notes.txt": ""}, out="Lanterns lit: 0")],
    hint="ls *.lamp lists them; pipe that into wc -l. $( ... ) captures a command's output.",
    explanation="$(ls *.lamp | wc -l) runs the pipeline and drops its output into the string. "
                "2>/dev/null hides the error when there are no .lamp files at all.",
    difficulty=2))

# ---------------------------------------------------------------- variables and quoting
_add(ScriptProblem(
    "oath", "linux.script.vars", "The Warden's Oath", "oath.sh",
    "Write oath.sh. It takes a name as its first argument and prints:\n"
    "Hail, NAME of Rootholm!\n"
    "The name may contain spaces (it arrives as ONE argument).",
    "#!/bin/bash\n",
    "#!/bin/bash\nname=\"$1\"\necho \"Hail, $name of Rootholm!\"\n",
    [T(args=["Maren"], out="Hail, Maren of Rootholm!", visible=True),
     T(args=["Old  Bram"], out="Hail, Old  Bram of Rootholm!", visible=True),
     T(args=["*"], files={"/home/hero/oath.txt": ""}, out="Hail, * of Rootholm!")],
    hint="$1 is the first argument. Keep it in double quotes so its spaces (and any *) survive.",
    explanation="Double quotes keep a variable as one word, exactly as it is. Without them, bash splits "
                "\"Old  Bram\" into two words (echo then joins them with ONE space) and expands * into file names.",
    difficulty=2))

# ---------------------------------------------------------------- exit codes
_add(ScriptProblem(
    "gatecheck", "linux.script.exit_codes", "The Gate Check", "gatecheck.sh",
    "Write gatecheck.sh FILE.\n"
    "If FILE exists and you can read it: print \"open\" and exit 0.\n"
    "Otherwise: print \"sealed\" and exit 1.",
    "#!/bin/bash\n",
    "#!/bin/bash\nif [ -r \"$1\" ]; then\n    echo open\n    exit 0\nfi\necho sealed\nexit 1\n",
    [T(args=["gate.txt"], files={"/home/hero/gate.txt": "x"}, out="open", status=0, visible=True),
     T(args=["nowhere.txt"], out="sealed", status=1, visible=True),
     T(args=["vault.txt"], files={"/home/hero/vault.txt": {"content": "x", "mode": "000", "owner": "root"}},
       out="sealed", status=1)],
    hint="[ -r FILE ] is true when FILE exists and is readable. exit N ends the script with status N.",
    explanation="Every command returns an exit status: 0 means success, anything else means failure. "
                "A script's status is what it passes to exit (or the last command's). Other scripts and "
                "&& / || read it.",
    difficulty=2))

# ---------------------------------------------------------------- conditionals
_add(ScriptProblem(
    "tide_level", "linux.script.conditionals", "The Tide Gauge", "tide.sh",
    "Write tide.sh LEVEL (a whole number).\n"
    "LEVEL 10 or more: print \"flood\". 5 to 9: print \"high\". Below 5: print \"low\".\n"
    "With no argument: print \"usage: tide.sh LEVEL\" and exit 2.",
    "#!/bin/bash\n",
    "#!/bin/bash\nif [ $# -eq 0 ]; then\n    echo \"usage: tide.sh LEVEL\"\n    exit 2\nfi\n"
    "if [ \"$1\" -ge 10 ]; then\n    echo flood\nelif [ \"$1\" -ge 5 ]; then\n    echo high\nelse\n    echo low\nfi\n",
    [T(args=["12"], out="flood", visible=True), T(args=["7"], out="high", visible=True),
     T(args=["10"], out="flood"), T(args=["5"], out="high"), T(args=["4"], out="low"), T(args=["0"], out="low"),
     T(args=[], out="usage: tide.sh LEVEL", status=2, visible=True)],
    hint="$# is the number of arguments. Numbers compare with -ge, -lt and friends, not >= (that's for strings).",
    explanation="if / elif / else picks the first test that succeeds. Inside [ ], -ge compares numbers; "
                "> would compare text (and inside [ ] it's even a redirection!).",
    difficulty=2))

# ---------------------------------------------------------------- loops
_add(ScriptProblem(
    "line_census", "linux.script.loops", "The Scroll Census", "census.sh",
    "Write census.sh. For every .txt file in the current folder (in name order), print\n"
    "NAME: N lines\n"
    "Then a last line: total: T",
    "#!/bin/bash\ntotal=0\n",
    "#!/bin/bash\ntotal=0\nfor f in *.txt; do\n    n=$(wc -l < \"$f\")\n    echo \"$f: $n lines\"\n"
    "    total=$((total + n))\ndone\necho \"total: $total\"\n",
    [T(files={"/home/hero/a.txt": "1\n2\n", "/home/hero/b.txt": "1\n2\n3\n", "/home/hero/c.log": "x\n"},
       out="a.txt: 2 lines\nb.txt: 3 lines\ntotal: 5", visible=True),
     T(files={"/home/hero/oath.txt": "one\n", "/home/hero/roll.txt": "a\nb\nc\nd\n", "/home/hero/map.txt": ""},
       out="map.txt: 0 lines\noath.txt: 1 lines\nroll.txt: 4 lines\ntotal: 5")],
    hint="for f in *.txt loops over the names. wc -l < \"$f\" gives just the number. $((a + b)) adds.",
    explanation="A for loop walks the glob's matches in name order. wc -l < FILE prints only the count "
                "(wc -l FILE would add the name). $(( )) does whole-number arithmetic.",
    difficulty=3))

_add(ScriptProblem(
    "rich_wardens", "linux.script.loops", "The Gold Roll", "roll.sh",
    "Write roll.sh FILE. Each line of FILE is \"NAME GOLD\". Print the name of everyone with MORE than 50 gold, "
    "in file order. Read the file line by line with while read.",
    "#!/bin/bash\n",
    "#!/bin/bash\nwhile read name gold; do\n    if [ \"$gold\" -gt 50 ]; then\n        echo \"$name\"\n    fi\n"
    "done < \"$1\"\n",
    [T(args=["roll.txt"], files={"/home/hero/roll.txt": "maren 90\nbram 15\nwren 51\n"}, out="maren\nwren",
       visible=True),
     T(args=["guild.txt"], files={"/home/hero/guild.txt": "ivo 50\npell 300\nhollis 7\n"}, out="pell"),
     T(args=["empty.txt"], files={"/home/hero/empty.txt": ""}, out="")],
    hint="while read name gold; do ... done < \"$1\" reads one line per turn, splitting it into the two names.",
    explanation="read takes one line from its input and splits it on spaces into the variables you name. "
                "The < \"$1\" after done feeds the whole file to the loop.",
    difficulty=3))

# ---------------------------------------------------------------- functions and arguments
_add(ScriptProblem(
    "tally_args", "linux.script.functions", "The Toll Counter", "toll.sh",
    "Write toll.sh with a function named add that prints the sum of all the numbers it's given. "
    "The script passes ALL its own arguments to add, then prints \"tolls: N\" where N is how many "
    "arguments there were. With no arguments, add prints 0.",
    "#!/bin/bash\nadd() {\n    \n}\n",
    "#!/bin/bash\nadd() {\n    local sum=0\n    for n in \"$@\"; do\n        sum=$((sum + n))\n    done\n"
    "    echo \"$sum\"\n}\nadd \"$@\"\necho \"tolls: $#\"\n",
    [T(args=["3", "4", "5"], out="12\ntolls: 3", visible=True), T(args=["10"], out="10\ntolls: 1"),
     T(args=[], out="0\ntolls: 0", visible=True)],
    hint="Inside a function, \"$@\" is ITS arguments. Outside, \"$@\" and $# are the script's.",
    explanation="A function gets its own $1, $2, \"$@\" and $#. \"$@\" passes every argument along, each still "
                "one word. local keeps sum from leaking out of the function.",
    difficulty=3))

# ---------------------------------------------------------------- strict mode
_add(ScriptProblem(
    "safe_backup", "linux.script.strict", "The Careful Copyist", "backup.sh",
    "Write backup.sh SRC DEST: copy SRC to DEST, then print \"backup complete\".\n"
    "If the copy fails, the script must STOP: no \"backup complete\", and a non-zero exit status. "
    "(Hint: one line near the top can do this for every command.)",
    "#!/bin/bash\n\ncp \"$1\" \"$2\"\necho \"backup complete\"\n",
    "#!/bin/bash\nset -euo pipefail\ncp \"$1\" \"$2\"\necho \"backup complete\"\n",
    [T(args=["ledger.txt", "ledger.bak"], files={"/home/hero/ledger.txt": "gold\n"}, out="backup complete",
       check={"is_file": ["/home/hero/ledger.bak"]}, visible=True),
     T(args=["missing.txt", "x.bak"], status="nonzero", out_excludes=["backup complete"], visible=True),
     T(args=["ledger.txt", "/root/ledger.bak"], files={"/home/hero/ledger.txt": "gold\n"}, status="nonzero",
       out_excludes=["backup complete"])],
    hint="set -e makes the script exit as soon as a command fails. (So would cp ... || exit 1.)",
    explanation="Without set -e, bash shrugs and carries on after a failure, so the script claims success. "
                "set -euo pipefail: -e stop on errors, -u treat unset variables as errors, "
                "pipefail fail a pipeline if any part fails.",
    difficulty=2))
