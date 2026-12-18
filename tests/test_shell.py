from game.learning.shell import FileSystem, apply_symbolic, build_fs, judge_line, mode_string


def test_navigation_and_paths():
    fs = FileSystem()
    assert fs.run("pwd") == ("/home/hero", True)
    fs.run("mkdir -p maps/north")
    fs.run("cd maps/north")
    assert fs.cwd == "/home/hero/maps/north"
    fs.run("cd ../..")
    assert fs.cwd == "/home/hero"
    fs.run("cd /var/log")
    fs.run("cd")
    assert fs.cwd == "/home/hero"
    out, ok = fs.run("cd nowhere")
    assert not ok and "No such file" in out


def test_mkdir_requires_p_for_parents():
    fs = FileSystem()
    out, ok = fs.run("mkdir a/b/c")
    assert not ok
    assert fs.run("mkdir -p a/b/c")[1]
    assert fs.get("/home/hero/a/b/c").is_dir


def test_cp_mv_rm():
    fs = build_fs({"files": {"/home/hero/maps/n.txt": "north"}})
    out, ok = fs.run("cp maps copy")
    assert not ok and "-r not specified" in out
    assert fs.run("cp -r maps copy")[1]
    assert fs.get("/home/hero/copy/n.txt").content == "north"
    assert fs.run("mv copy/n.txt renamed.txt")[1]
    assert fs.get("/home/hero/renamed.txt") and not fs.get("/home/hero/copy/n.txt")
    out, ok = fs.run("rm copy")
    assert not ok and "Is a directory" in out
    assert fs.run("rm -r copy")[1]
    assert fs.get("/home/hero/copy") is None


def test_head_tail_and_redirect():
    fs = build_fs({"files": {"/home/hero/log": "1\n2\n3\n4\n5\n"}})
    assert fs.run("tail -n 2 log")[0] == "4\n5"
    assert fs.run("tail -2 log")[0] == "4\n5"
    assert fs.run("head -n 1 log")[0] == "1"
    fs.run("echo hello > note.txt")
    fs.run("echo again >> note.txt")
    assert fs.get("/home/hero/note.txt").content == "hello\nagain\n"


def test_chmod_and_permissions():
    assert apply_symbolic(0o644, "u+x") == 0o744
    assert apply_symbolic(0o666, "go-w") == 0o644
    assert apply_symbolic(0o777, "a=r") == 0o444
    fs = build_fs({"files": {"/home/hero/s": {"content": "x", "mode": "000"}}})
    out, ok = fs.run("cat s")
    assert not ok and "Permission denied" in out
    assert fs.run("chmod 400 s && cat s") == ("x", True)
    assert mode_string(fs.get("/home/hero/s")) == "-r--------"
    out, ok = fs.run("chmod 644 /etc/passwd")
    assert not ok and "not permitted" in out


def test_hidden_files_and_globs():
    fs = build_fs({"files": {"/home/hero/.secret": "", "/home/hero/a.txt": "", "/home/hero/b.txt": ""}})
    assert ".secret" not in fs.run("ls")[0]
    assert ".secret" in fs.run("ls -a")[0]
    fs.run("rm *.txt")
    assert fs.get("/home/hero/a.txt") is None and fs.get("/home/hero/.secret") is not None


def test_judge_line_peeks_and_verdicts():
    check = {"cwd": "/var/log"}
    fs = FileSystem()
    assert judge_line(fs, check, "ls")[0] == "peek"
    assert judge_line(fs, check, "cd /tmp")[0] == "wrong"
    assert judge_line(fs, check, "cd /var/log")[0] == "correct"
    # output checks: a silent successful step is a peek, then the output is judged
    fs = build_fs({"files": {"/vault/.sigil": {"content": "NAME", "mode": "000"}}})
    out_check = {"output_contains": ["NAME"]}
    assert judge_line(fs, out_check, "cd /vault")[0] == "peek"
    assert judge_line(fs, out_check, "cat .sigil")[0] == "wrong"
    assert judge_line(fs, out_check, "chmod u+r .sigil && cat .sigil")[0] == "correct"


def test_unknown_commands_are_friendly():
    fs = FileSystem()
    out, ok = fs.run("frobnicate")
    assert not ok and "command not found" in out
    out, ok = fs.run("echo 'unclosed")
    assert not ok and "bash:" in out
