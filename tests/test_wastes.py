"""The Cipher Wastes: the code runner, the problem bank and the new challenge types."""
import random

import pytest

from game.learning import coderun, judge
from game.learning.content import challenge_from_raw
from game.learning.problems import PROBLEMS


def test_every_model_solution_passes():
    for p in PROBLEMS.values():
        v = coderun.run(p, p.solution, seed=3)
        assert v.passed, (p.id, v.summary, v.details)


def test_wrong_answer_reports_the_failing_test():
    v = coderun.run("longest_run", "def longest_run(nums):\n    return len(set(nums))\n")
    assert not v.passed and "wrong answer" in v.summary
    assert any(d.startswith("Expected") for d in v.details) and any(d.startswith("Got") for d in v.details)


def test_slow_solution_is_caught_by_the_large_input():
    brute = (
        "def range_sums(nums, queries):\n"
        "    return [sum(nums[lo:hi + 1]) for lo, hi in queries]\n")
    v = coderun.run("range_sums", brute)
    assert not v.passed and "Too slow" in v.summary, v.summary
    assert v.tests == v.total - 1  # every small test passed


def test_errors_point_at_the_line():
    v = coderun.run("find_pair", "def find_pair(coins, fare):\n    x = 1\n    return coins[99]\n")
    assert not v.passed and v.line == 3 and "IndexError" in " ".join(v.details)
    v = coderun.run("find_pair", "def find_pair(coins, fare)\n    return []\n")
    assert not v.passed and v.line == 1 and "SyntaxError" in v.details[0]
    v = coderun.run("find_pair", "def pair(coins, fare):\n    return []\n")
    assert not v.passed and "No function named find_pair" in v.summary


def test_endless_loop_is_stopped():
    v = coderun.run("longest_run", "def longest_run(nums):\n    while True:\n        pass\n")
    assert not v.passed


def test_no_network_in_the_runner():
    code = ("def longest_run(nums):\n    import socket\n    socket.socket()\n    return 0\n")
    v = coderun.run("longest_run", code)
    assert not v.passed and "network" in " ".join(v.details)


def test_in_place_problems_are_judged_on_the_list():
    ok = PROBLEMS["sink_the_sand"].solution
    assert coderun.run("sink_the_sand", ok).passed
    returns_new = "def sink_the_sand(nums):\n    return [x for x in nums if x] + [0] * nums.count(0)\n"
    assert not coderun.run("sink_the_sand", returns_new).passed


@pytest.mark.parametrize("text,ok", [("O(n log n)", True), ("n*log(n)", True), ("nlogn", True),
                                     ("O(N lg N)", True), ("O(n)", False), ("O(n^2)", False)])
def test_complexity_answers(text, ok):
    ch = challenge_from_raw({"id": "t", "concept": "alg.big_o", "type": "complexity", "prompt": "p",
                             "explanation": "e", "answers": ["n log n"]})
    assert judge.check_complexity(ch, text)[0] is ok


def test_parsons_accepts_independent_lines_in_either_order():
    ch = challenge_from_raw({"id": "t", "concept": "alg.traversal", "type": "parsons", "problem": "longest_run"})
    want, distractors = judge.parsons_lines(ch)
    assert judge.check_parsons(ch, want)[0]
    swapped = want[:]
    i = swapped.index("    best = 0")
    swapped[i], swapped[i + 1] = swapped[i + 1], swapped[i]  # best = 0 / run = 0
    assert judge.check_parsons(ch, swapped)[0]
    misplaced = want[:-2] + [want[-1], want[-2]]  # return before the last update
    assert not judge.check_parsons(ch, misplaced)[0]
    assert not judge.check_parsons(ch, want[:-1] + distractors[:1])[0]


def test_fix_the_line():
    ch = challenge_from_raw({"id": "t", "concept": "alg.fixed_window", "type": "fix", "prompt": "p",
                             "explanation": "e", "code": "a\nb\nc", "bug_line": 2, "fixes": ["x", "y"],
                             "answer": "x"})
    assert judge.check_fix(ch, 2, "x")[0]
    assert not judge.check_fix(ch, 1, "x")[0]
    assert not judge.check_fix(ch, 2, "y")[0]


def test_every_problem_has_a_large_test_and_examples():
    r = random.Random(1)
    for p in PROBLEMS.values():
        assert p.examples and p.large is not None, p.id
        assert p.size_of(p.large(r)) >= 50_000, p.id


def test_editor_keeps_python_indentation():
    import pygame
    from game.engine.editor import CodeEditor
    ed = CodeEditor("")
    ed.armed = 5

    def typ(s):
        for ch in s:
            ed.handle(pygame.event.Event(pygame.TEXTINPUT, text=ch))

    def key(k, mod=0):
        return ed.handle(pygame.event.Event(pygame.KEYDOWN, key=k, mod=mod, unicode=""))

    typ("def f(xs):")
    key(pygame.K_RETURN)
    typ("for x in xs:")
    key(pygame.K_RETURN)
    typ("print(x)")
    key(pygame.K_RETURN)
    key(pygame.K_BACKSPACE)  # one whole indent level
    typ("return 0")
    assert ed.value == "def f(xs):\n    for x in xs:\n        print(x)\n    return 0"
    key(pygame.K_z, pygame.KMOD_CTRL)
    assert ed.value.endswith("    return ")
    assert key(pygame.K_RETURN, pygame.KMOD_CTRL) == "run"
    assert key(pygame.K_F5) == "run"
