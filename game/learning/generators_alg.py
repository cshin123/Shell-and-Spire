"""Generators for the Cipher Wastes (Algorithms, Tiers 1-3).

Every answer is computed: snippets are built from templates and then actually
executed (in-process: it's our own code) to count steps or produce outputs, and
"fix the line" puzzles plant a known bug in a model solution and keep it only if
the hidden tests really catch it.
"""
from __future__ import annotations

import difflib
import random
import re

from .generators import gen, mc
from .problems import PROBLEMS, pyshow

NAMES = ["nums", "dunes", "relics", "sightings", "costs", "glyphs", "coins", "stones"]
LETTERS = "abcdefgh"


def run_src(src: str, fn: str, *args):
    ns: dict = {}
    exec(compile(src, "<generated>", "exec"), ns)
    return ns[fn](*args)


def listing(v) -> list[str]:
    """The accepted ways to type a list answer: '1, 2, 3', '[1, 2, 3]', '1,2,3'."""
    a = ", ".join(map(str, v))
    return [a, f"[{a}]", a.replace(", ", ","), f"[{a.replace(', ', ',')}]"]


def code_challenge(r, concept: str) -> dict:
    pid = r.choice([p.id for p in PROBLEMS.values() if p.concept == concept])
    return {"type": "code", "problem": pid}


def parsons_challenge(r, concept: str) -> dict:
    pid = r.choice([p.id for p in PROBLEMS.values() if p.concept == concept and p.distractor])
    return {"type": "parsons", "problem": pid}


# ======================================================================== Tier 1
GROWTH = [("1", "O(1)"), ("log n", "O(log n)"), ("√n", "O(√n)"), ("n", "O(n)"), ("n log n", "O(n log n)"),
          ("n²", "O(n²)"), ("n³", "O(n³)"), ("2ⁿ", "O(2ⁿ)"), ("n!", "O(n!)")]


@gen("alg.big_o")
def simplify(r):
    terms = sorted(r.sample(range(len(GROWTH) - 1), r.randint(2, 4)), reverse=True)
    parts = []
    for i in terms:
        sym = GROWTH[i][0]
        c = r.choice([1, 2, 3, 5, 7, 12, 40, 100])
        parts.append(str(c) if sym == "1" else (sym if c == 1 else f"{c}{sym}" if sym[0] != "l" else f"{c}·{sym}"))
    r.shuffle(parts)
    top = GROWTH[terms[0]][1]
    wrong = [GROWTH[i][1] for i in terms[1:]] + [GROWTH[min(terms[0] + 1, len(GROWTH) - 1)][1]] + \
        [g[1] for g in GROWTH if g[1] != top]
    return mc(r, f"A procedure takes {' + '.join(parts)} steps. What's its Big-O?", top, wrong,
              f"Keep only the fastest-growing term and drop its constant: {top}.")


@gen("alg.big_o")
def scale_up(r):
    sym, label, f = r.choice([("n", "O(n)", lambda k: k), ("n²", "O(n²)", lambda k: k * k),
                              ("n³", "O(n³)", lambda k: k ** 3), ("log n", "O(log n)", None)])
    if f is None:
        n = r.choice([1_000, 1_000_000])
        return {"type": "mc", "prompt": f"An O(log n) search takes 20 steps at n = {n:,}. About how many at n = "
                                        f"{n * n:,} (n squared)?",
                "options": ["40", "400", "20", f"{n:,}"], "answer": "40",
                "explanation": "log(n²) = 2·log n: squaring n only doubles the steps of an O(log n) algorithm."}
    k = r.choice([2, 3, 10])
    t = r.choice([1, 2, 3, 5])
    ans = t * f(k)
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0.25, "unit": "seconds",
            "prompt": f"An {label} procedure takes {t} s on {r.choice(NAMES)} of size n. Roughly how long on an "
                      f"input {k} times bigger?",
            "explanation": f"{label}: multiplying n by {k} multiplies the work by {f(k)}. So about {ans:g} s."}


@gen("alg.big_o")
def space_cost(r):
    case, ans, why = r.choice([
        ("builds a new list holding every item doubled", "O(n)", "The new list has n items."),
        ("keeps only a running total and a counter", "O(1)", "A fixed number of variables, whatever n is."),
        ("builds an n × n grid of distances", "O(n²)", "n rows of n cells."),
        ("stores each distinct item in a set (all items could be distinct)", "O(n)",
         "In the worst case every item is distinct, so the set holds n items."),
        ("swaps items in place with two pointers", "O(1)", "Just two indexes: in place means O(1) extra space."),
    ])
    return {"type": "mc", "prompt": f"How much EXTRA space does a procedure use that {case}?",
            "options": ["O(1)", "O(n)", "O(n²)", "O(log n)"], "answer": ans, "explanation": why}


LOOPS = [  # (code template, Big-O answers, explanation)
    ("for i in range(n):\n    {body}", ["n"], "One loop over n: O(n)."),
    ("for i in range(n):\n    for j in range(n):\n        {body}", ["n^2"], "n × n: O(n²)."),
    ("for i in range(n):\n    for j in range(i, n):\n        {body}", ["n^2"],
     "n + (n-1) + ... + 1 ≈ n²/2: still O(n²)."),
    ("i = n\nwhile i > 1:\n    i //= 2\n    {body}", ["log n"], "i halves each time: O(log n)."),
    ("i = 1\nwhile i < n:\n    i *= 3\n    {body}", ["log n"], "i triples each time until it reaches n: O(log n)."),
    ("for i in range(n):\n    j = n\n    while j > 0:\n        j //= 2\n        {body}", ["n log n"],
     "n outer steps × log n halvings: O(n log n)."),
    ("for i in range(n):\n    {body}\nfor j in range(n):\n    {body}", ["n"],
     "Two loops one AFTER the other ADD: n + n = O(n)."),
    ("for i in range(n):\n    for j in range(10):\n        {body}", ["n"],
     "The inner loop always runs 10 times, a constant: O(10n) = O(n)."),
    ("for i in range(n):\n    for j in range(n):\n        for k in range(n):\n            {body}", ["n^3"],
     "Three nested loops over n: O(n³)."),
    ("# seen_list is a list of about n items\nfor i in range(n):\n    if i in seen_list:\n        {body}", ["n^2"],
     "`in` on a LIST is a hidden O(n) scan, done n times: O(n²). (seen_list has about n items.)"),
    ("i = 1\nwhile i * i < n:\n    i += 1\n    {body}", ["sqrt n", "√n", "n^0.5", "n^(1/2)", "sqrt(n)"],
     "i stops at √n: O(√n)."),
]
BODIES = ["total += 1", "marks += 1", "steps += 1", "count += 1"]


@gen("alg.loop_counting")
def loop_complexity(r):
    tpl, ans, why = r.choice(LOOPS)
    body = r.choice(BODIES)
    return {"type": "complexity", "difficulty": 1, "prompt": "What's the time complexity of this procedure?",
            "code": tpl.format(body=body), "answers": ans, "explanation": why}


@gen("alg.loop_counting")
def exact_count(r):
    tpl, _, _ = r.choice(LOOPS[:9])
    n = r.choice([4, 5, 6, 8, 10, 16])
    body = "count += 1"
    src = "def f(n):\n    count = 0\n" + "\n".join("    " + ln for ln in tpl.format(body=body).split("\n")) + \
          "\n    return count"
    ans = run_src(src, "f", n)
    return {"type": "trace", "difficulty": 2, "prompt": f"For n = {n}, how many times does `count += 1` run?",
            "code": tpl.format(body=body), "answers": [str(ans)],
            "explanation": f"Counting it out for n = {n} gives {ans}. Counting small cases by hand is a good way "
                           f"to check a Big-O guess."}


@gen("alg.cases")
def search_checks(r):
    items = r.sample(range(1, 40), r.randint(5, 9))
    present = r.random() < 0.6
    target = r.choice(items) if present else r.choice([x for x in range(1, 40) if x not in items])
    checks = items.index(target) + 1 if present else len(items)
    return {"type": "trace", "difficulty": 1,
            "prompt": f"Searching {pyshow(items)} front to back for {target}: how many items are compared with "
                      f"the target before the search stops?",
            "answers": [str(checks)],
            "explanation": (f"{target} is at index {checks - 1}, so {checks} comparisons." if present else
                            f"{target} isn't there, so every item is compared: {checks}. The worst case.")}


@gen("alg.cases")
def case_facts(r):
    q, ans, wrong, why = r.choice([
        ("What's insertion sort's BEST case, and when?", "O(n), when the list is already sorted",
         ["O(n²), when the list is already sorted", "O(n log n), always", "O(1), when the list is empty"],
         "On sorted input, each item is compared once with its neighbour and stays put: O(n)."),
        ("What's a dict lookup's WORST case?", "O(n), if every key lands in the same bucket",
         ["O(1), always", "O(log n)", "O(n²)"],
         "Average O(1), but if every key collides the lookup walks all n entries."),
        ("Quicksort with a RANDOM pivot: what's its expected (average) time?", "O(n log n)",
         ["O(n²)", "O(n)", "O(log n)"],
         "Random pivots make lopsided splits unlikely: O(n log n) expected, though O(n²) is still possible."),
        ("Binary search for a value in a sorted list of n: worst case?", "O(log n)",
         ["O(n)", "O(1)", "O(n log n)"], "Each step halves what's left: about log₂ n steps at most."),
    ])
    return mc(r, q, ans, wrong, why)


@gen("alg.amortized")
def copies_count(r):
    start = r.choice([1, 2, 4])
    n = r.randint(6, 40)
    cap, copies, size = start, 0, 0
    for _ in range(n):
        if size == cap:
            copies += size
            cap *= 2
        size += 1
    return {"type": "trace", "difficulty": 2,
            "prompt": f"A growable array starts empty with room for {start}. Whenever it's full, it doubles its "
                      f"room and copies every item across. After {n} appends, how many item-copies in total?",
            "answers": [str(copies)],
            "explanation": f"Copies happen each time the array fills: {copies} in total for {n} appends, which is "
                           f"less than 2 × {n}. That's why append is O(1) amortized."}


@gen("alg.amortized")
def op_cost(r):
    ops = [("list.append(x)", "O(1) amortized"), ("list.pop()", "O(1)"), ("list.pop(0)", "O(n)"),
           ("list.insert(0, x)", "O(n)"), ("x in list", "O(n)"), ("x in set", "O(1) average"),
           ("deque.appendleft(x)", "O(1)"), ("deque.popleft()", "O(1)"), ("dict[key] = value", "O(1) average"),
           ("list[i]", "O(1)"), ("list.remove(x)", "O(n)"), ("sorted(list)", "O(n log n)")]
    op, ans = r.choice(ops)
    return {"type": "mc", "prompt": f"On a collection of n items, what does `{op}` cost?",
            "options": ["O(1)", "O(1) amortized", "O(1) average", "O(n)", "O(n log n)"], "answer": ans,
            "explanation": {"O(n)": "It touches (or shifts) up to every item.",
                            "O(1) amortized": "Usually O(1); an occasional resize costs O(n), averaged out.",
                            "O(1) average": "A hash lookup: O(1) on average, O(n) only if everything collides.",
                            "O(1)": "A fixed amount of work, whatever n is.",
                            "O(n log n)": "A comparison sort."}[ans]}


LADDER = [(10, "O(n!)"), (20, "O(2ⁿ)"), (500, "O(n³)"), (5_000, "O(n²)"), (1_000_000, "O(n log n)"),
          (10 ** 18, "O(log n)")]


@gen("alg.constraints")
def slowest_ok(r):
    n, ans = r.choice(LADDER)
    opts = [b for _, b in LADDER]
    return {"type": "mc", "difficulty": 1,
            "prompt": f"The inscription says n ≤ {n:,}. About how slow can your algorithm be and still finish in "
                      f"a second or so?", "options": opts, "answer": ans,
            "explanation": f"Roughly 10⁷–10⁸ simple steps a second. At n = {n:,}, {ans} fits; the next step up "
                           f"the ladder doesn't."}


@gen("alg.constraints")
def runtime_estimate(r):
    n = r.choice([10_000, 30_000, 100_000, 300_000, 1_000_000])
    label, f = r.choice([("O(n²)", lambda n: n * n), ("O(n log n)", lambda n: n * (n.bit_length())),
                         ("O(n)", lambda n: n)])
    rate = 10 ** 7
    ans = f(n) / rate
    return {"type": "estimate", "difficulty": 2, "answer": ans, "tolerance": 0.5, "unit": "seconds",
            "prompt": f"Python does about 10 million simple steps a second. Roughly how long does an {label} "
                      f"procedure take at n = {n:,}? (Seconds; fractions are fine.)",
            "explanation": f"{label} at n = {n:,} is about {f(n):.2g} steps. ÷ 10⁷ ≈ {ans:.3g} s."}


@gen("alg.constraints")
def growth_order(r):
    picks = sorted(r.sample(range(len(GROWTH)), 5))
    return {"type": "order", "prompt": "Order these from SLOWEST-growing to FASTEST-growing.",
            "items": [GROWTH[i][1] for i in picks],
            "explanation": "1 < log n < √n < n < n log n < n² < n³ < 2ⁿ < n!"}


# ======================================================================== Tier 2
ONE_PASS = [  # (name, source, what it computes)
    ("biggest_climb", "def biggest_climb(a):\n    best = 0\n    for i in range(1, len(a)):\n"
                      "        best = max(best, a[i] - a[i - 1])\n    return best", "the biggest rise"),
    ("count_rises", "def count_rises(a):\n    rises = 0\n    for i in range(1, len(a)):\n"
                    "        if a[i] > a[i - 1]:\n            rises += 1\n    return rises", "how many rises"),
    ("running_peak", "def running_peak(a):\n    peak = a[0]\n    out = []\n    for x in a:\n"
                     "        peak = max(peak, x)\n        out.append(peak)\n    return out", "the running maximum"),
    ("longest_run", "def longest_run(a):\n    best = run = 0\n    for i in range(len(a)):\n"
                    "        if i > 0 and a[i] == a[i - 1]:\n            run += 1\n        else:\n"
                    "            run = 1\n        best = max(best, run)\n    return best", "the longest run"),
]


@gen("alg.traversal")
def trace_pass(r):
    name, src, _ = r.choice(ONE_PASS)
    a = [r.randint(1, 9) for _ in range(r.randint(5, 7))]
    if name == "longest_run":
        a = [r.choice([2, 2, 5, 7]) for _ in range(7)]
    ans = run_src(src, name, a)
    answers = listing(ans) if isinstance(ans, list) else [str(ans)]
    return {"type": "trace", "difficulty": 1, "prompt": f"What does this return for a = {pyshow(a)}?"
            + (" (comma-separated)" if isinstance(ans, list) else ""), "code": src, "answers": answers,
            "explanation": f"Walking the list once gives {pyshow(ans)}."}


@gen("alg.traversal")
def traversal_code(r):
    return code_challenge(r, "alg.traversal")


@gen("alg.traversal")
def write_pointer(r):
    a = [r.choice([0, 0, r.randint(1, 9)]) for _ in range(r.randint(6, 8))]
    if 0 not in a:
        a[r.randrange(len(a))] = 0
    write = sum(1 for x in a if x != 0)
    return {"type": "trace", "difficulty": 2,
            "prompt": f"sink_the_sand moves the non-zero values forward with a write pointer. For "
                      f"{pyshow(a)}, what is write when the first loop ends?",
            "code": "write = 0\nfor x in nums:\n    if x != 0:\n        nums[write] = x\n        write += 1",
            "answers": [str(write)],
            "explanation": f"write counts the non-zero values kept: {write}. Everything from index {write} on "
                           f"is then filled with zeros."}


@gen("alg.prefix_sums")
def build_prefix(r):
    a = [r.randint(-3, 9) for _ in range(r.randint(4, 6))]
    pre = [0]
    for x in a:
        pre.append(pre[-1] + x)
    return {"type": "trace", "difficulty": 1,
            "prompt": f"nums = {pyshow(a)}. Write out the prefix array (prefix[0] = 0), comma-separated.",
            "answers": listing(pre), "explanation": f"Keep a running total starting from 0: {pyshow(pre)}."}


@gen("alg.prefix_sums")
def range_from_prefix(r):
    a = [r.randint(0, 9) for _ in range(r.randint(6, 8))]
    pre = [0]
    for x in a:
        pre.append(pre[-1] + x)
    lo = r.randint(0, len(a) - 2)
    hi = r.randint(lo, len(a) - 1)
    return {"type": "trace", "difficulty": 2,
            "prompt": f"prefix = {pyshow(pre)} (prefix[i] = the sum of the first i values). What's the sum of "
                      f"nums[{lo}] through nums[{hi}], inclusive?",
            "answers": [str(pre[hi + 1] - pre[lo])],
            "explanation": f"prefix[{hi + 1}] - prefix[{lo}] = {pre[hi + 1]} - {pre[lo]} = {pre[hi + 1] - pre[lo]}."}


@gen("alg.prefix_sums")
def prefix_code(r):
    return code_challenge(r, "alg.prefix_sums")


@gen("alg.hash_counting")
def trace_counts(r):
    word = "".join(r.choice("aabbcdes") for _ in range(r.randint(6, 9)))
    counts: dict = {}
    for ch in word:
        counts[ch] = counts.get(ch, 0) + 1
    q = r.choice(["len", "max", "letter"])
    code = "counts = {}\nfor ch in word:\n    counts[ch] = counts.get(ch, 0) + 1"
    if q == "len":
        ans, ask = len(counts), "len(counts)"
    elif q == "max":
        ans, ask = max(counts.values()), "max(counts.values())"
    else:
        letter = r.choice(sorted(counts))
        ans, ask = counts[letter], f"counts[{letter!r}]"
    return {"type": "trace", "difficulty": 1, "prompt": f"word = {word!r}. After this runs, what is {ask}?",
            "code": code, "answers": [str(ans)],
            "explanation": f"The counts are {pyshow(counts)}, so {ask} = {ans}."}


PATTERN_CASES = [
    ("alg.hash_counting", "Group a million scrolls by their first word.", "A dict of lists, keyed by the first word"),
    ("alg.hash_counting", "Which caravan visited the most oases? (a log of a million visits)",
     "A dict counting visits per caravan"),
    ("alg.hash_counting", "Is every glyph in the message also on the key-tablet? (both long)",
     "Put the key-tablet's glyphs in a set, then check each glyph"),
    ("alg.two_sum", "Two unsorted shipments whose weights add to exactly W.", "A dict of weights seen so far, looking up W - w"),
    ("alg.two_sum", "Count pairs of days whose rainfall sums to a multiple of 7.",
     "A dict counting remainders mod 7, looking up the complementary remainder"),
    ("alg.opposite_pointers", "Reverse a scroll's glyphs in place.", "Two pointers from both ends, swapping"),
    ("alg.opposite_pointers", "In a SORTED list, count pairs with sum below a limit, in O(1) space.",
     "Two pointers from both ends"),
    ("alg.fast_slow", "Find the middle stop of a one-way caravan route without counting its length first.",
     "A slow pointer and a fast pointer"),
    ("alg.fixed_window", "The busiest 7-day stretch of a year of market days.", "A fixed sliding window of 7"),
    ("alg.fixed_window", "Does any 5 consecutive glyphs contain exactly 3 vowels?",
     "A fixed sliding window of 5, counting vowels"),
    ("alg.variable_window", "The shortest stretch of days whose rainfall reaches at least R (rain is never negative).",
     "A variable sliding window, shrinking while the total is still at least R"),
    ("alg.variable_window", "The longest stretch of a message with at most 3 different glyphs.",
     "A variable sliding window with a dict of counts"),
    ("alg.prefix_sums", "Answer 100,000 questions of the form 'total rainfall between day a and day b'.",
     "Prefix sums, then one subtraction per question"),
    ("alg.dedup_inplace", "Remove repeated values from a SORTED list in place.", "A slow write pointer and a fast read pointer"),
]


def pattern_gen(concept: str):
    def make(r):
        mine = [c for c in PATTERN_CASES if c[0] == concept]
        _, case, ans = r.choice(mine)
        wrong = sorted({c[2] for c in PATTERN_CASES if c[0] != concept} | {"Check every pair (nested loops)"})
        return mc(r, f"Which approach fits best (n is large)?  {case}", ans, wrong,
                  f"{ans}: the pattern that turns the obvious O(n²) into O(n).", label="Name the pattern")
    make.__name__ = "name_the_pattern"
    gen(concept)(make)


for _c in sorted({c[0] for c in PATTERN_CASES}):
    pattern_gen(_c)


@gen("alg.hash_counting")
def hash_code(r):
    return code_challenge(r, "alg.hash_counting")


@gen("alg.two_sum")
def trace_two_sum(r):
    for _ in range(100):
        a = r.sample(range(1, 20), r.randint(5, 7))
        i, j = sorted(r.sample(range(len(a)), 2))
        target = a[i] + a[j]
        src = PROBLEMS["find_pair"].solution
        got = run_src(src, "find_pair", a, target)
        if got:
            break
    return {"type": "trace", "difficulty": 2, "code": src.rstrip(),
            "prompt": f"What does find_pair({pyshow(a)}, {target}) return? (Like: 1, 3)",
            "answers": listing(got),
            "explanation": f"Walking left to right, the first coin whose partner (fare - c) was already seen is at "
                           f"index {got[1]}; its partner is at {got[0]}."}


@gen("alg.two_sum")
def two_sum_code(r):
    return code_challenge(r, "alg.two_sum")


@gen("alg.string_building")
def trace_pack(r):
    s = "".join(r.choice("abz") * r.randint(1, 4) for _ in range(r.randint(3, 5)))
    ans = run_src(PROBLEMS["pack_runs"].solution, "pack_runs", s)
    return {"type": "trace", "difficulty": 1,
            "prompt": f"Scribes pack runs of letters: 'aaab' → 'a3b'. What is {s!r} packed?",
            "answers": [ans, repr(ans), f'"{ans}"'],
            "explanation": f"Each run becomes its letter plus its length (if more than 1): {ans}."}


@gen("alg.string_building")
def concat_cost(r):
    lang = r.choice(["Python", "Java"])
    n = r.choice(["n", "10,000"])
    return mc(r, f"In {lang}, a loop does s = s + piece for {n} small pieces. Without any special optimisation, "
                 f"what does building the string cost?",
              "O(n²) in total: each + copies everything so far",
              ["O(n) in total", "O(1) per piece", "O(log n) per piece"],
              "Strings are immutable, so every + makes a new copy of the whole string: 1 + 2 + ... + n. Collect "
              "pieces in a list (StringBuilder in Java) and join once for O(n).")


@gen("alg.string_building")
def string_code(r):
    return code_challenge(r, "alg.string_building")


# ======================================================================== Tier 3
@gen("alg.opposite_pointers")
def trace_pair_steps(r):
    a = sorted(r.sample(range(1, 30), r.randint(5, 7)))
    target = r.randint(a[0] + a[1], a[-1] + a[-2])
    lo, hi, steps, found = 0, len(a) - 1, 0, False
    while lo < hi:
        steps += 1
        s = a[lo] + a[hi]
        if s == target:
            found = True
            break
        if s < target:
            lo += 1
        else:
            hi -= 1
    return {"type": "trace", "difficulty": 2,
            "prompt": f"weights = {pyshow(a)}, target = {target}. How many times is a pair's sum checked before "
                      f"the search stops?",
            "code": PROBLEMS["sorted_pair_exists"].solution.rstrip(), "answers": [str(steps)],
            "explanation": f"The pointers walk inwards one step per check, and the search "
                           + ("finds the pair" if found else "ends with no pair") + f" after {steps} checks."}


@gen("alg.opposite_pointers")
def pointers_code(r):
    return code_challenge(r, "alg.opposite_pointers")


@gen("alg.opposite_pointers")
def pointers_parsons(r):
    return parsons_challenge(r, "alg.opposite_pointers")


@gen("alg.fast_slow")
def trace_middle(r):
    n = r.randint(4, 9)
    order = list(range(n))
    r.shuffle(order)
    nxt = [-1] * n
    for a, b in zip(order, order[1:]):
        nxt[a] = b
    slow = fast = order[0]
    while fast != -1 and nxt[fast] != -1:
        slow, fast = nxt[slow], nxt[nxt[fast]]
    return {"type": "trace", "difficulty": 2,
            "prompt": f"nxt = {pyshow(nxt)}, starting at oasis {order[0]}. Each round slow takes 1 step and fast "
                      f"takes 2, while fast can still take 2 steps (nxt[x] = -1 means the end). Where is slow "
                      f"when it stops?",
            "answers": [str(slow)],
            "explanation": f"The route is {' → '.join(map(str, order))}. When fast can't take two more steps, "
                           f"slow is in the middle: oasis {slow}."}


@gen("alg.fast_slow")
def meet_round(r):
    tail = r.randint(0, 3)
    loop = r.randint(2, 5)
    n = tail + loop
    nxt = list(range(1, n)) + [tail]
    slow = fast = 0
    rounds = 0
    while True:
        slow, fast = nxt[slow], nxt[nxt[fast]]
        rounds += 1
        if slow == fast:
            break
    return {"type": "trace", "difficulty": 3,
            "prompt": f"nxt = {pyshow(nxt)}, both pointers start at 0. Each round slow moves 1 step and fast moves "
                      f"2. After how many rounds do they first meet?",
            "answers": [str(rounds)],
            "explanation": f"0 → ... → {n - 1} → back to {tail} is a loop of {loop}. Stepping it out, they meet "
                           f"after {rounds} round(s), at oasis {slow}. Meeting proves there's a loop."}


@gen("alg.fast_slow")
def fast_slow_code(r):
    return code_challenge(r, "alg.fast_slow")


@gen("alg.fixed_window")
def window_sums(r):
    a = [r.randint(0, 9) for _ in range(r.randint(5, 7))]
    k = r.randint(2, 3)
    sums = [sum(a[i:i + k]) for i in range(len(a) - k + 1)]
    return {"type": "trace", "difficulty": 1,
            "prompt": f"a = {pyshow(a)}, k = {k}. List the sum of every window of {k} consecutive items, in "
                      f"order (comma-separated).", "answers": listing(sums),
            "explanation": f"Start with {sums[0]}, then each slide adds the new item and subtracts the one leaving: "
                           f"{pyshow(sums)}."}


@gen("alg.fixed_window")
def window_leaving(r):
    k = r.randint(2, 6)
    i = r.randint(k, k + 10)
    return {"type": "fill", "label": "Compute", "difficulty": 2,
            "prompt": f"A window of k = {k} items has just been extended to end at index {i}. Which index just "
                      f"LEFT the window?", "answers": [str(i - k)],
            "explanation": f"It now covers {i - k + 1}..{i}, so the index that dropped out is {i} - {k} = {i - k}."}


@gen("alg.fixed_window")
def window_code(r):
    return code_challenge(r, "alg.fixed_window")


@gen("alg.variable_window")
def trace_budget(r):
    costs = [r.randint(0, 6) for _ in range(r.randint(5, 8))]
    budget = r.randint(4, 10)
    ans = run_src(PROBLEMS["longest_within_budget"].solution, "longest_within_budget", costs, budget)
    return {"type": "trace", "difficulty": 2,
            "prompt": f"costs = {pyshow(costs)}, budget = {budget}. How long is the longest run of consecutive "
                      f"days whose total is at most the budget?", "answers": [str(ans)],
            "explanation": f"Growing on the right and shrinking from the left while over budget, the widest "
                           f"window ever seen has {ans} days."}


@gen("alg.variable_window")
def trace_distinct(r):
    s = "".join(r.choice("abcd") for _ in range(r.randint(6, 9)))
    ans = run_src(PROBLEMS["longest_distinct"].solution, "longest_distinct", s)
    return {"type": "trace", "difficulty": 2,
            "prompt": f"How long is the longest stretch of {s!r} with no glyph repeated?", "answers": [str(ans)],
            "explanation": f"Sliding a window and jumping its left edge past each repeat, the longest is {ans}."}


@gen("alg.variable_window")
def variable_code(r):
    return code_challenge(r, "alg.variable_window")


@gen("alg.dedup_inplace")
def trace_dedupe(r):
    a = sorted(r.randint(1, 6) for _ in range(r.randint(5, 8)))
    keep = r.choice([1, 2])
    if keep == 1:
        k = len(set(a))
        prompt = f"After dedupe_sorted({pyshow(a)}) runs (one of each value), what k does it return?"
        why = f"The distinct values are {pyshow(sorted(set(a)))}: k = {k}."
    else:
        k = sum(min(2, a.count(v)) for v in set(a))
        prompt = (f"A version that keeps AT MOST TWO of each value runs on {pyshow(a)}. What k (new length) does it "
                  f"return?")
        why = f"Each value keeps min(2, its count) copies: k = {k}."
    return {"type": "trace", "difficulty": 1, "prompt": prompt, "answers": [str(k)], "explanation": why}


@gen("alg.dedup_inplace")
def dedupe_code(r):
    return code_challenge(r, "alg.dedup_inplace")


# ======================================================================== fix the line
MUTATIONS = [(r"\+ 1\b", ""), (r"- 1\b", ""), (r"<=", "<"), (r"(?<![<>=!])<(?!=)", "<="), (r">=", ">"),
             (r"(?<![<>=!-])>(?!=)", ">="), (r"\bmax\b", "min"), (r"\+=", "-="), (r"\blo\b", "hi"),
             (r"\[k - 1\]", "[k]"), (r"!=", "=="), (r" - ", " + "), (r"\bhi\b", "lo"),
             # for stacks, chains and searches (Tiers 4-5)
             (r"(?<![<>=!])<(?!=)", ">"), (r"<=", ">="), (r">=", "<="), (r"\.pop\(\)", "[-1]"),
             (r"\bprev\.next = ", "prev = "), (r"\.next\b", ""), (r"\bnxt\b", "head")]
_FIX_CACHE: dict[str, list[dict]] = {}


class _TooLong(Exception):
    pass


def _guarded(fn, args, limit: int = 20_000):
    """Call fn(*args), but give up after `limit` lines of variant code: a planted bug may loop forever."""
    import sys
    steps = [0]

    def local(frame, event, arg):
        if event == "line":
            steps[0] += 1
            if steps[0] > limit:
                raise _TooLong()
        return local

    def tracer(frame, event, arg):
        return local if frame.f_code.co_filename == "<variant>" else None

    old = sys.gettrace()
    sys.settrace(tracer)
    try:
        return fn(*args)
    finally:
        sys.settrace(old)


def _all_fails(p, src: str, cases, limit: int = 8) -> list:
    """Up to `limit` small tests the code gets wrong, as (args, expected, got)."""
    out = []
    for c in cases:
        f = _fails(p, src, [c])
        if f and f[0]:
            out.append(f)
            if len(out) >= limit:
                break
    return out


def _fails(p, src: str, cases) -> tuple[list, object, object] | None:
    """The first test the code gets wrong, as (args, expected, got), or None if it passes them all."""
    import copy
    ns: dict = p.namespace()
    try:
        exec(compile(src, "<variant>", "exec"), ns)
    except SyntaxError:
        return ([], None, "SyntaxError")
    for c in cases:
        want = p.expected(c)
        a = copy.deepcopy(c)
        try:
            got = p.view(_guarded(lambda *xs: p.invoke(ns[p.func], xs), a), a)
        except _TooLong:
            return None  # an endless loop: not a puzzle anyone should get
        except Exception as e:
            return (c, want, type(e).__name__)
        if not p.same(got, want):
            return (c, want, got)
    return None


def fix_puzzles(pid: str) -> list[dict]:
    """Bug-and-fix puzzles for a problem: its distractor planted on the line it imitates, checked
    against small tests (never the large one: a buggy loop could spin)."""
    if pid in _FIX_CACHE:
        return _FIX_CACHE[pid]
    p = PROBLEMS[pid]
    out: list[dict] = []
    lines = p.solution.rstrip("\n").split("\n")
    if p.distractor:
        cands = [i for i, ln in enumerate(lines) if ln.strip() and not ln.lstrip().startswith("def ")]
        best = max(cands, key=lambda i: difflib.SequenceMatcher(None, lines[i], p.distractor).ratio())
        buggy = lines[:]
        buggy[best] = p.distractor
        cases = [c for c in p.test_cases(random.Random(7)) if p.size_of(c) <= 20]
        if p.distractor.strip() != lines[best].strip() and len(lines[best]) - len(lines[best].lstrip()) == \
                len(p.distractor) - len(p.distractor.lstrip()):
            fail = _fails(p, "\n".join(buggy), cases)
            if fail and fail[0]:
                right = lines[best].strip()
                wrong = []
                for pat, rep in MUTATIONS:
                    m = re.sub(r"\s+\]", "]", re.sub(pat, rep, right, count=1))
                    if m != right and m not in wrong and m != p.distractor.strip():
                        variant = lines[:]
                        variant[best] = lines[best][:len(lines[best]) - len(right)] + m
                        if _fails(p, "\n".join(variant), cases):
                            wrong.append(m)
                wrong.append(p.distractor.strip() + "   (leave it as it is)")
                if len(wrong) >= 2:
                    fails = [f for f in _all_fails(p, "\n".join(buggy), cases) if p.size_of(f[0]) <= 8] or [fail]
                    out.append({"line": best + 1, "code": "\n".join(buggy), "fix": right, "wrong": wrong,
                                "fails": fails})
    _FIX_CACHE[pid] = out
    return out


def fix_gen(concept: str):
    def make(r):
        options = [(pid, f) for pid, p in PROBLEMS.items() if p.concept == concept for f in fix_puzzles(pid)]
        pid, f = r.choice(options)
        p = PROBLEMS[pid]
        args, want, got = r.choice(f["fails"])
        call = f"{p.func}({', '.join(pyshow(a, 40) for a in args)})"
        return {"type": "fix", "difficulty": 2, "code": f["code"], "bug_line": f["line"], "answer": f["fix"],
                "fixes": [f["fix"]] + r.sample(f["wrong"], min(3, len(f["wrong"]))),
                "prompt": f"{p.title}: {call} should give {pyshow(want, 40)}, but this version gives "
                          f"{pyshow(got, 40)}. Which line is wrong, and what should it be?",
                "explanation": f"Line {f['line']} should read: {f['fix']}. {p.explanation}"}
    make.__name__ = "fix_the_line"
    if any(fix_puzzles(pid) for pid, p in PROBLEMS.items() if p.concept == concept):
        gen(concept)(make)


for _c in sorted({p.concept for p in PROBLEMS.values()}):
    fix_gen(_c)
