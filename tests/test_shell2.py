"""The shell's deeper tiers: pipes, text tools, scripts, processes, services, packages, cron."""
from game.learning.shell import FileSystem, build_fs, judge_line

LOG = "09:01 gate opened\n09:05 ERROR rune faded\n09:07 bell rang\n09:09 error seal cracked\n09:12 ERROR rune faded\n"


def run(fs, line):
    out, ok = fs.run(line)
    return out


def test_pipes_and_redirection():
    fs = build_fs({"files": {"/home/hero/watch.log": LOG}})
    assert run(fs, "grep ERROR watch.log | wc -l") == "2"
    assert run(fs, "grep -i error watch.log | cut -d' ' -f3- | sort | uniq -c") == "      2 rune faded\n      1 seal cracked"
    out = run(fs, "grep -ci error watch.log")
    assert out == "3"
    fs.run("grep ERROR watch.log > errors.txt")
    assert fs.get("errors.txt").content.count("\n") == 2
    out, ok = fs.run("cat nothere 2> /dev/null")
    assert out == "" and not ok
    fs.run("cat watch.log nothere > all.txt 2>&1")
    assert "No such file" in fs.get("all.txt").content
    fs.run("ls nothere 2> err.txt")
    assert "No such file" in fs.get("err.txt").content
    assert run(fs, "wc -l < watch.log") == "5"
    assert run(fs, "echo a && false || echo b") == "a\nb"


def test_text_tools():
    fs = build_fs({"files": {"/home/hero/roster.csv": "name,guild,gold\nmaren,wardens,40\nbram,smiths,15\nwren,wardens,90\n"}})
    assert run(fs, "cut -d, -f1 roster.csv | tail -n +2") == "maren\nbram\nwren"
    assert run(fs, "tail -n +2 roster.csv | sort -t, -k3 -n | head -1") == "bram,smiths,15"
    assert run(fs, "awk -F, 'NR > 1 {s += $3} END {print s}' roster.csv") == "145"
    assert run(fs, "awk -F, '$2 == \"wardens\" {print $1}' roster.csv") == "maren\nwren"
    assert run(fs, "awk -F, 'NR>1 {c[$2]++} END {for (g in c) print g, c[g]}' roster.csv") == "wardens 2\nsmiths 1"
    assert run(fs, "sed 's/wardens/WARDENS/g' roster.csv | grep -c WARDENS") == "2"
    assert run(fs, "sed -n '2p' roster.csv") == "maren,wardens,40"
    assert run(fs, "sed '1d' roster.csv | wc -l") == "3"
    fs.run("sed -i 's/bram/Bram/' roster.csv")
    assert "Bram,smiths" in fs.get("roster.csv").content
    assert run(fs, "echo Hello World | tr a-z A-Z") == "HELLO WORLD"
    assert run(fs, "echo 'a  b   c' | tr -s ' '") == "a b c"
    assert run(fs, "printf '3\\n1\\n2\\n' | sort -rn") == "3\n2\n1"
    assert run(fs, "grep -E 'wardens|smiths' roster.csv | wc -l") == "3"
    assert run(fs, "grep 'w\\(a\\)r' roster.csv | wc -l") == "2"
    assert run(fs, "echo one two three | awk '{print $NF, NF}'") == "three 3"


def test_find_and_xargs():
    fs = build_fs({"files": {"/home/hero/a/x.tmp": "1", "/home/hero/a/b/y.tmp": "22", "/home/hero/keep.txt": "k",
                             "/home/hero/old.log": {"content": "o", "age": 40}},
                   "dirs": ["/home/hero/empty"]})
    assert run(fs, "find . -name '*.tmp'") == "./a/b/y.tmp\n./a/x.tmp"
    assert run(fs, "find . -type d -empty") == "./empty"
    assert run(fs, "find . -mtime +30") == "./old.log"
    fs.run("find . -name '*.tmp' | xargs rm")
    assert fs.get("a/x.tmp") is None and fs.get("a/b/y.tmp") is None
    fs.run("find . -name '*.log' -delete")
    assert fs.get("old.log") is None
    fs2 = build_fs({"files": {"/srv/locked/secret": {"content": "s", "owner": "root"}, "/srv/open/map.txt": "m"},
                    "modes": {"/srv/locked": "700"}})
    out, ok = fs2.run("find /srv -name '*.txt'")
    assert "Permission denied" in out and "/srv/open/map.txt" in out
    out, _ = fs2.run("find /srv -name '*.txt' 2>/dev/null")
    assert out == "/srv/open/map.txt"


def test_variables_quoting_and_expansion():
    fs = FileSystem()
    assert run(fs, 'name="Old Bram"; echo "hi $name"') == "hi Old Bram"
    assert run(fs, "name='x'; echo '$name'") == "$name"
    assert run(fs, "n=4; echo $((n * 3 + 1))") == "13"
    assert run(fs, 'f=report.txt; echo ${f%.txt}.bak') == "report.bak"
    assert run(fs, "echo $(echo inner) outer") == "inner outer"
    assert run(fs, "x=''; [ -z \"$x\" ] && echo empty") == "empty"
    out, ok = fs.run('x=""; [ $x = yes ]')
    assert not ok and "unary operator expected" in out
    fs.run("export GUILD=wardens")
    assert run(fs, "printenv GUILD") == "wardens"
    fs.run("LOCALONLY=1")
    assert run(fs, "printenv LOCALONLY") == ""


def test_scripts():
    script = ("#!/bin/bash\nset -euo pipefail\n"
              "count=0\nfor f in \"$@\"; do\n  if [ -f \"$f\" ]; then\n    count=$((count + 1))\n  else\n"
              "    echo \"missing: $f\" >&2\n  fi\ndone\necho \"$count found\"\n")
    fs = build_fs({"files": {"/home/hero/check.sh": {"content": script, "mode": "644"}, "/home/hero/a": "1"}})
    out, ok = fs.run("./check.sh a b")
    assert not ok and "Permission denied" in out
    fs.run("chmod +x check.sh")
    out, ok = fs.run("./check.sh a b")
    assert ok and out == "missing: b\n1 found"
    assert run(fs, "bash check.sh a; echo $?") == "1 found\n0"
    fs.run("cd /tmp")
    # functions, while read, exit codes
    fs2 = build_fs({"files": {"/home/hero/names": "maren\nbram\n",
                              "/home/hero/greet.sh": {"content": "greet() {\n  local who=$1\n  echo \"hail, $who\"\n}\n"
                                                      "while read n; do greet \"$n\"; done < names\nexit 3\n",
                                                      "mode": "755"}}})
    out, ok = fs2.run("./greet.sh; echo status=$?")
    assert out == "hail, maren\nhail, bram\nstatus=3"
    # set -e stops at the first failure; cd in a script doesn't leak
    fs3 = build_fs({"files": {"/home/hero/s.sh": {"content": "set -e\ncd /tmp\nfalse\necho never\n", "mode": "755"}}})
    out, ok = fs3.run("./s.sh")
    assert "never" not in out and not ok and fs3.cwd == "/home/hero"
    # a script error names the line
    fs4 = build_fs({"files": {"/home/hero/t.sh": {"content": "echo hi\nfrobnicate\n", "mode": "755"}}})
    out, _ = fs4.run("./t.sh")
    assert "line 2: frobnicate: command not found" in out
    out, ok = FileSystem().run("while true; do :; done")
    assert not ok and "too long" in out


def test_processes_and_jobs():
    fs = build_fs({"procs": [{"pid": 4242, "cmd": "miner --dig", "user": "hero", "cpu": 98.0, "state": "R"},
                             {"pid": 4300, "cmd": "stubborn", "user": "hero", "ignores": ["TERM"]},
                             {"pid": 5000, "cmd": "rootd", "user": "root"},
                             {"pid": 6000, "cmd": "parent", "user": "hero"},
                             {"pid": 6001, "cmd": "child", "user": "hero", "ppid": 6000, "state": "Z"}]})
    assert "miner --dig" in run(fs, "ps aux | grep miner")
    assert run(fs, "pgrep miner") == "4242"
    fs.run("kill 4242")
    assert 4242 not in fs.procs
    fs.run("kill 4300")
    assert 4300 in fs.procs
    fs.run("kill -9 4300")
    assert 4300 not in fs.procs
    out, ok = fs.run("kill 5000")
    assert not ok and "Operation not permitted" in out
    fs.run("kill -9 6001")
    assert 6001 in fs.procs  # you can't kill a zombie
    fs.run("kill 6000")
    assert 6001 not in fs.procs  # init reaps it once the parent is gone
    out = run(fs, "sleep 500 &")
    assert out.startswith("[1] ")
    assert "Running" in run(fs, "jobs")
    fs.run("kill %1")
    assert run(fs, "jobs") == ""
    fs.run("nohup ./long.sh &")
    ok, _ = judge_line(fs, {"nohup": ["long.sh"]}, "jobs")[0], 0
    assert ok == "correct"


def test_services_journal_packages_cron():
    setup = {"services": {"lantern": {"description": "Lantern beacon", "active": "failed", "enabled": False,
                                      "needs": [{"file_contains": ["/etc/lantern.conf", "flame=on"],
                                                 "log": "lantern.conf: flame is off"}]}},
             "files": {"/etc/lantern.conf": {"content": "flame=off\n", "owner": "root"}},
             "journal": [["lantern", "err", "lantern.conf: flame is off"], ["sshd", "info", "Accepted key"]],
             "repo": {"tree": {"version": "2.1", "summary": "list folders as a tree",
                               "files": {"/usr/bin/tree": "#!/bin/bash\necho tree\n"}}}}
    fs = build_fs(setup)
    assert "failed" in run(fs, "systemctl status lantern")
    assert run(fs, "journalctl -u lantern -p err") .endswith("lantern.conf: flame is off")
    out, ok = fs.run("systemctl restart lantern")
    assert not ok and "sudo" in out
    out, ok = fs.run("sudo systemctl restart lantern")
    assert not ok and "journalctl" in out
    fs.run("sudo sed -i 's/flame=off/flame=on/' /etc/lantern.conf")
    assert fs.run("sudo systemctl restart lantern")[1]
    fs.run("sudo systemctl enable lantern")
    assert judge_line(fs, {"service": {"lantern": {"active": True, "enabled": True}}}, "true")[0] == "correct"
    out, ok = fs.run("apt install tree")
    assert not ok and "are you root" in out
    fs.run("sudo apt install tree")
    assert "tree" in fs.installed and run(fs, "tree") == "tree"
    fs.run("echo '30 2 * * 1-5 /usr/local/bin/backup.sh' | crontab -")
    check = {"cron": [{"schedule": "30 2 * * mon-fri", "command": "backup.sh"}]}
    assert judge_line(fs, check, "crontab -l")[0] == "correct"
    out, ok = fs.run("echo '61 * * * * x' | crontab -")
    assert not ok


def test_judge_peeks_on_new_tools():
    fs = build_fs({"procs": [{"pid": 4242, "cmd": "miner", "user": "hero", "cpu": 99}]})
    check = {"proc_absent": ["miner"]}
    assert judge_line(fs, check, "ps aux | grep miner")[0] == "peek"
    assert judge_line(fs, check, "top")[0] == "peek"
    assert judge_line(fs, check, "kill 4242")[0] == "correct"
