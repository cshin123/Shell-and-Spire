"""Problems for "write the code" challenges in the Cipher Wastes.

Every problem is original. Each one holds:
  * a model solution, as source text. The game runs it to compute every expected
    answer, and shows it to the player after the challenge;
  * visible examples, edge cases, a random-test maker and one large input. The
    large input is sized so that the slow, obvious solution can't finish in time
    but the intended pattern finishes in milliseconds.

A challenge points at a problem by id ({type: code, problem: longest_run}), and
the content validator runs every model solution through the real runner.
"""
from __future__ import annotations

import copy
import json
import random
from dataclasses import dataclass, field
from typing import Any, Callable

Args = list[Any]


@dataclass
class Problem:
    id: str
    concept: str
    title: str
    prompt: str
    func: str
    params: list[str]
    solution: str
    explanation: str
    examples: list[Args]
    edge: list[Args]
    rand: Callable[[random.Random], Args]
    large: Callable[[random.Random], Args] | None = None
    n_random: int = 25
    time_limit: float = 2.0
    speed_hint: str = ""
    hint: str = ""
    compare: str = "exact"          # exact | unordered (a list in any order)
    inplace: bool = False           # judged on the (mutated) first argument
    inplace_k: bool = False         # judged on (k, the first k items of the first argument)
    distractor: str = ""            # a plausible wrong line for the Parsons version
    difficulty: int = 2
    _ref: Callable | None = field(default=None, repr=False)

    # ----- the model solution
    def reference(self) -> Callable:
        if self._ref is None:
            ns: dict[str, Any] = {}
            exec(compile(self.solution, f"<model {self.id}>", "exec"), ns)
            self._ref = ns[self.func]
        return self._ref

    def view(self, ret, args):
        if self.inplace_k:
            return [ret, list(args[0])[:ret] if isinstance(ret, int) else None]
        if self.inplace:
            return args[0]
        return ret

    def expected(self, args: Args):
        a = copy.deepcopy(args)
        ret = self.reference()(*a)
        return _plain(self.view(ret, a))

    def same(self, have, want) -> bool:
        have, want = _plain(have), _plain(want)
        if self.compare == "unordered" and isinstance(have, list) and isinstance(want, list):
            return sorted(map(json.dumps, have)) == sorted(map(json.dumps, want))
        return have == want

    # ----- tests
    def test_cases(self, rng: random.Random) -> list[Args]:
        return [copy.deepcopy(a) for a in self.examples + self.edge] + \
               [self.rand(rng) for _ in range(self.n_random)]

    def size_of(self, args: Args) -> int:
        first = args[0]
        return len(first) if hasattr(first, "__len__") else int(first)

    # ----- presentation
    @property
    def starter(self) -> str:
        return f"def {self.func}({', '.join(self.params)}):\n    "

    def call_text(self, args: Args) -> str:
        return f"{self.func}({', '.join(pyshow(a) for a in args)})"

    def example_lines(self) -> list[str]:
        out = []
        for a in self.examples:
            want = self.expected(a)
            if self.inplace:
                out.append(f"{self.call_text(a)}  → the list becomes {pyshow(want)}")
            elif self.inplace_k:
                out.append(f"{self.call_text(a)}  → returns {pyshow(want[0])}; the list starts {pyshow(want[1])}")
            else:
                out.append(f"{self.call_text(a)}  → {pyshow(want)}")
        return out

    def full_prompt(self) -> str:
        return self.prompt.strip() + "\n\nExamples:\n" + "\n".join(self.example_lines())

    def solution_lines(self) -> list[str]:
        return [ln for ln in self.solution.strip("\n").split("\n") if ln.strip()]


def pyshow(v, limit: int = 0) -> str:
    """A value as Python would print it (True, 'text', [1, 2]), cut to `limit` characters."""
    s = repr(v)
    return s if not limit or len(s) <= limit else s[:limit] + "…"


def _plain(v):
    return json.loads(json.dumps(v, default=lambda o: sorted(o) if isinstance(o, set) else str(o)))


PROBLEMS: dict[str, Problem] = {}


def problem(**kw) -> Problem:
    p = Problem(**kw)
    p.solution = p.solution.strip("\n") + "\n"
    PROBLEMS[p.id] = p
    return p


def ints(r: random.Random, n: int, lo: int = -9, hi: int = 9) -> list[int]:
    return [r.randint(lo, hi) for _ in range(n)]


# ===================================================================== Tier 2
problem(
    id="longest_run", concept="alg.traversal", title="The Longest Run", func="longest_run", params=["nums"],
    prompt="The well-keeper logs the water level each dawn. Return the length of the longest run of "
           "equal values next to each other. An empty log has a longest run of 0.",
    solution='''
def longest_run(nums):
    best = 0
    run = 0
    for i in range(len(nums)):
        if i > 0 and nums[i] == nums[i - 1]:
            run += 1
        else:
            run = 1
        best = max(best, run)
    return best
''',
    explanation="One pass: extend the current run while a value matches the one before it, start a new run "
                "when it doesn't, and remember the best. O(n) time, O(1) space.",
    examples=[[[3, 3, 1, 1, 1, 2]], [[5, 6, 7]]], edge=[[[]], [[4]], [[2, 2, 2, 2]]],
    rand=lambda r: [[r.randint(1, 3) for _ in range(r.randint(0, 15))]],
    large=lambda r: [[r.randint(1, 2) for _ in range(200_000)]],
    hint="Keep two numbers as you walk the list: the current run and the best run so far.",
    distractor="        run = 0", difficulty=1)

problem(
    id="sink_the_sand", concept="alg.traversal", title="Sink the Sand", func="sink_the_sand", params=["nums"],
    prompt="Grains of sand (the zeros) must sink to the END of the list, and every other value must keep its "
           "order. Change the list in place; you don't need to return anything.",
    solution='''
def sink_the_sand(nums):
    write = 0
    for x in nums:
        if x != 0:
            nums[write] = x
            write += 1
    for i in range(write, len(nums)):
        nums[i] = 0
''',
    explanation="A write pointer: copy each non-zero value forward to the next free slot, then fill the rest "
                "with zeros. One pass, in place, and the order is kept. Removing zeros with list.remove "
                "would be O(n²).",
    examples=[[[0, 4, 0, 2, 7]], [[1, 2, 0]]], edge=[[[]], [[0, 0]], [[3]]],
    rand=lambda r: [[r.choice([0, 0, r.randint(1, 9)]) for _ in range(r.randint(0, 14))]],
    large=lambda r: [[r.choice([0, r.randint(1, 9)]) for _ in range(200_000)]],
    speed_hint="removing or inserting in the middle of a list is O(n) each time. Write forward instead.",
    hint="Keep a 'write' index. Every non-zero value goes to nums[write], then write moves on.",
    inplace=True, distractor="            nums.remove(x)", difficulty=2)

problem(
    id="range_sums", concept="alg.prefix_sums", title="The Caravan Ledger", func="range_sums",
    params=["nums", "queries"],
    prompt="nums[i] is the water a caravan drew on day i. Each query is [lo, hi]: how much water was drawn "
           "from day lo to day hi, inclusive? Return a list with one total per query.",
    solution='''
def range_sums(nums, queries):
    prefix = [0]
    for x in nums:
        prefix.append(prefix[-1] + x)
    return [prefix[hi + 1] - prefix[lo] for lo, hi in queries]
''',
    explanation="prefix[i] is the total of the first i days. Any range lo..hi is then "
                "prefix[hi + 1] - prefix[lo]: O(n) to build, O(1) per query. Summing each range again is "
                "O(n) per query, too slow for many queries.",
    examples=[[[2, 5, 1, 4], [[0, 1], [1, 3], [2, 2]]]], edge=[[[7], [[0, 0]]], [[1, 2, 3], []]],
    rand=lambda r: _range_case(r, r.randint(1, 12), r.randint(0, 8)),
    large=lambda r: _range_case(r, 100_000, 100_000, wide=True),
    speed_hint="build running totals once, then answer each query with one subtraction.",
    hint="Build prefix with prefix[0] = 0 and prefix[i + 1] = prefix[i] + nums[i].",
    distractor="    return [sum(nums[lo:hi]) for lo, hi in queries]", difficulty=2)


def _range_case(r, n, q, wide=False):
    nums = [r.randint(-20, 20) for _ in range(n)]
    queries = []
    for _ in range(q):
        if wide:
            lo = r.randint(0, n // 10)
            hi = r.randint(n - n // 10, n - 1)
        else:
            lo = r.randint(0, n - 1)
            hi = r.randint(lo, n - 1)
        queries.append([lo, hi])
    return [nums, queries]


problem(
    id="first_lone_glyph", concept="alg.hash_counting", title="The Lone Glyph", func="first_lone_glyph",
    params=["s"],
    prompt="A rune-string is carved on a tablet. Return the index of the first glyph (character) that "
           "appears exactly once in the whole string, or -1 if every glyph repeats.",
    solution='''
def first_lone_glyph(s):
    counts = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    for i, ch in enumerate(s):
        if counts[ch] == 1:
            return i
    return -1
''',
    explanation="Count every glyph in one pass with a dict, then walk the string again and return the first "
                "glyph whose count is 1. O(n). Calling s.count(ch) for every position is O(n²).",
    examples=[["sandstorm"], ["abab"]], edge=[[""], ["z"], ["aabbc"]],
    rand=lambda r: ["".join(r.choice("abcde") for _ in range(r.randint(0, 12)))],
    large=lambda r: ["".join(r.choice("abcdefghijklmnopqrstuvwxy") for _ in range(150_000)) + "z"],
    speed_hint="count each glyph once with a dictionary (or collections.Counter).",
    hint="Two passes: the first counts, the second finds.",
    distractor="        if s.count(ch) == 1:", difficulty=2)

problem(
    id="matching_pairs", concept="alg.hash_counting", title="Matching Talismans", func="matching_pairs",
    params=["nums"],
    prompt="Each talisman has a number. Two talismans (at different positions) match if their numbers are "
           "equal. How many matching pairs are there in total?",
    solution='''
def matching_pairs(nums):
    seen = {}
    pairs = 0
    for x in nums:
        pairs += seen.get(x, 0)
        seen[x] = seen.get(x, 0) + 1
    return pairs
''',
    explanation="Each new talisman matches every earlier one with the same number, so add how many of that "
                "number you've seen so far, then count it. One pass with a dict: O(n). Checking every pair "
                "is O(n²).",
    examples=[[[1, 2, 1, 1]], [[4, 5, 6]]], edge=[[[]], [[7, 7]]],
    rand=lambda r: [ints(r, r.randint(0, 14), 1, 4)],
    large=lambda r: [ints(r, 100_000, 1, 1000)],
    speed_hint="count how many of each number you've seen in a dict as you go.",
    hint="When you meet x, it pairs with every x you've already seen.", difficulty=2)

problem(
    id="find_pair", concept="alg.two_sum", title="Two Coins for the Ferryman", func="find_pair",
    params=["coins", "fare"],
    prompt="Exactly two coins in the purse add up to the ferryman's fare. Return their positions as "
           "[i, j] with i < j.",
    solution='''
def find_pair(coins, fare):
    where = {}
    for j, c in enumerate(coins):
        if fare - c in where:
            return [where[fare - c], j]
        where[c] = j
    return []
''',
    explanation="For each coin, the coin you need is fare - c. Keep a dict of values you've already passed "
                "(value → index) and look the complement up in O(1). One pass, O(n).",
    examples=[[[4, 9, 2, 7], 9], [[3, 3], 6]], edge=[[[1, 5, -2], 3]],
    rand=lambda r: _pair_case(r, r.randint(2, 12)),
    large=lambda r: _pair_case(r, 100_000, late=True),
    speed_hint="store the coins you've seen in a dict, and look up fare - coin.",
    hint="For each coin c, is fare - c already in your dict?", difficulty=2,
    distractor="        where[fare - c] = j")


def _pair_case(r, n, late=False):
    """A purse where exactly one pair sums to the fare: every other coin is a multiple of 4, and the
    pair is one coin ≡ 1 and one ≡ 2 (mod 4), so only they can make a fare ≡ 3 (mod 4)."""
    others = [4 * v for v in r.sample(range(-3 * n, 3 * n), n - 2)]
    a, b = 4 * r.randint(-3 * n, 3 * n) + 1, 4 * r.randint(-3 * n, 3 * n) + 2
    if r.random() < 0.5:
        a, b = b, a
    if late:
        coins = others + [a, b]
    else:
        coins = others[:]
        i = r.randint(0, len(coins))
        coins.insert(i, a)
        coins.insert(r.randint(i + 1, len(coins)), b)
    return [coins, a + b]


problem(
    id="pack_runs", concept="alg.string_building", title="Packing the Scroll", func="pack_runs", params=["s"],
    prompt="Scribes pack a scroll by writing each run of a repeated letter as the letter followed by the run's "
           "length. A run of length 1 is just the letter. Return the packed string.",
    solution='''
def pack_runs(s):
    parts = []
    i = 0
    while i < len(s):
        j = i
        while j < len(s) and s[j] == s[i]:
            j += 1
        parts.append(s[i] + (str(j - i) if j - i > 1 else ""))
        i = j
    return "".join(parts)
''',
    explanation="Walk the runs with two indexes, collect the pieces in a list, and join once at the end. "
                "Strings are immutable in Python (and Java), so the list-then-join habit keeps building O(n).",
    examples=[["aaabcc"], ["dune"]], edge=[[""], ["x"], ["zzzz"]],
    rand=lambda r: ["".join(r.choice("ab") * r.randint(1, 3) for _ in range(r.randint(0, 6)))],
    large=lambda r: ["".join(r.choice("abc") * r.randint(1, 4) for _ in range(60_000))],
    hint="Find where each run ends (j), append s[i] plus the count, jump i to j.",
    distractor="        parts.append(s[i] + str(j - i))", difficulty=2)

# ===================================================================== Tier 3
problem(
    id="sorted_pair_exists", concept="alg.opposite_pointers", title="The Balanced Scales",
    func="sorted_pair_exists", params=["weights", "target"],
    prompt="weights is sorted from lightest to heaviest. Is there a pair of weights (at two different "
           "positions) that adds up to exactly target? Return True or False, using O(1) extra space.",
    solution='''
def sorted_pair_exists(weights, target):
    lo, hi = 0, len(weights) - 1
    while lo < hi:
        total = weights[lo] + weights[hi]
        if total == target:
            return True
        if total < target:
            lo += 1
        else:
            hi -= 1
    return False
''',
    explanation="Pointers at both ends. Too light? Move the left one right (the only way to get heavier). "
                "Too heavy? Move the right one left. Each step rules out a weight for good: O(n), O(1) space.",
    examples=[[[1, 3, 4, 6, 9], 10], [[2, 4, 8], 7]], edge=[[[], 0], [[5], 10], [[5, 5], 10]],
    rand=lambda r: [sorted(ints(r, r.randint(0, 10), 0, 20)), r.randint(0, 40)],
    large=lambda r: [sorted(r.sample(range(0, 10_000_000, 2), 150_000)), 3],
    speed_hint="sorted input: start one pointer at each end and walk them inwards.",
    hint="If weights[lo] + weights[hi] is too small, which pointer should move?",
    distractor="            lo -= 1", difficulty=2)

problem(
    id="is_mirror_rune", concept="alg.opposite_pointers", title="The Mirror Rune", func="is_mirror_rune",
    params=["s"],
    prompt="A rune reads the same both ways if, ignoring everything that isn't a letter or digit and "
           "ignoring case, it's a palindrome. Return True or False.",
    solution='''
def is_mirror_rune(s):
    lo, hi = 0, len(s) - 1
    while lo < hi:
        if not s[lo].isalnum():
            lo += 1
        elif not s[hi].isalnum():
            hi -= 1
        elif s[lo].lower() != s[hi].lower():
            return False
        else:
            lo += 1
            hi -= 1
    return True
''',
    explanation="Two pointers walk inwards, skipping anything that isn't a letter or digit and comparing the "
                "rest case-insensitively. O(n) time and O(1) extra space.",
    examples=[["Nomad, a Mon!"], ["dune"]], edge=[[""], ["!!"], ["Aa"]],
    rand=lambda r: [_mirror_case(r)],
    large=lambda r: [_mirror_large(r)],
    hint="Skip non-letters on either side before you compare.", difficulty=2,
    distractor="        if s[lo] != s[hi]:")


def _mirror_large(r):
    half = "".join(r.choice("abcXYZ, !") for _ in range(100_000))
    return half + half[::-1]


def _mirror_case(r):
    half = "".join(r.choice("abAB1 ,") for _ in range(r.randint(0, 6)))
    if r.random() < 0.5:
        return half + r.choice(["", "x", "!"]) + half[::-1]
    return half + "".join(r.choice("abc") for _ in range(r.randint(0, 3)))


problem(
    id="caravan_loops", concept="alg.fast_slow", title="Does the Caravan Loop?", func="caravan_loops",
    params=["nxt", "start"],
    prompt="Oases are numbered 0..n-1. From oasis i the caravan always travels to nxt[i], or stops if "
           "nxt[i] is -1. Starting at start, does the caravan travel forever in a loop? Return True or "
           "False, using O(1) extra space (no set of visited oases).",
    solution='''
def caravan_loops(nxt, start):
    slow = fast = start
    while fast != -1 and nxt[fast] != -1:
        slow = nxt[slow]
        fast = nxt[nxt[fast]]
        if slow == fast:
            return True
    return False
''',
    explanation="Floyd's tortoise and hare: slow moves one step, fast moves two. If there's a loop, fast "
                "laps slow and they meet; if not, fast reaches -1. O(n) time, O(1) space.",
    examples=[[[1, 2, 0], 0], [[1, 2, -1], 0]], edge=[[[-1], 0], [[0], 0]],
    rand=lambda r: _chain_case(r, r.randint(1, 10)),
    large=lambda r: _chain_case(r, 200_000, loop=True),
    hint="Move one pointer one step and another two steps at a time. Do they ever meet?",
    distractor="        fast = nxt[fast]", difficulty=3)


def _chain_case(r, n, loop=None):
    order = list(range(n))
    r.shuffle(order)
    nxt = [-1] * n
    for a, b in zip(order, order[1:]):
        nxt[a] = b
    if loop if loop is not None else r.random() < 0.5:
        nxt[order[-1]] = order[r.randrange(n)]
    return [nxt, order[0]]


problem(
    id="best_window", concept="alg.fixed_window", title="The Best Watch", func="best_window",
    params=["sightings", "k"],
    prompt="sightings[i] counts the beasts seen in hour i. A watch lasts exactly k hours in a row. "
           "Return the most beasts any single watch could see. (1 ≤ k ≤ len(sightings).)",
    solution='''
def best_window(sightings, k):
    window = sum(sightings[:k])
    best = window
    for i in range(k, len(sightings)):
        window += sightings[i] - sightings[i - k]
        best = max(best, window)
    return best
''',
    explanation="Sum the first k hours, then slide: add the hour entering the window and subtract the one "
                "leaving. Each slide is O(1), so the whole thing is O(n) instead of O(n·k).",
    examples=[[[1, 4, 2, 0, 5], 2], [[3, 1], 1]], edge=[[[7], 1], [[-2, -1, -3], 2]],
    rand=lambda r: _window_case(r, r.randint(1, 12)),
    large=lambda r: [ints(r, 200_000, 0, 50), 100_000],
    speed_hint="don't re-add the whole window; add the hour coming in and subtract the hour going out.",
    hint="window += sightings[i] - sightings[i - k]", difficulty=2,
    distractor="        window += sightings[i] - sightings[i - k + 1]")


def _window_case(r, n):
    return [ints(r, n, -5, 9), r.randint(1, n)]


problem(
    id="longest_within_budget", concept="alg.variable_window", title="The Water Budget",
    func="longest_within_budget", params=["costs", "budget"],
    prompt="costs[i] (never negative) is the water the caravan needs on day i. What is the longest run of "
           "consecutive days whose total stays within budget? Return its length (0 if no day fits).",
    solution='''
def longest_within_budget(costs, budget):
    best = 0
    total = 0
    lo = 0
    for hi, c in enumerate(costs):
        total += c
        while total > budget:
            total -= costs[lo]
            lo += 1
        best = max(best, hi - lo + 1)
    return best
''',
    explanation="A variable window: grow it on the right, and while it's over budget shrink it from the "
                "left. Costs are never negative, so shrinking always helps. Each day enters and leaves "
                "once: O(n).",
    examples=[[[2, 1, 3, 1, 1, 4], 5], [[6, 7], 5]], edge=[[[], 3], [[0, 0, 0], 0], [[5], 5]],
    rand=lambda r: [ints(r, r.randint(0, 12), 0, 6), r.randint(0, 12)],
    large=lambda r: [ints(r, 200_000, 0, 10), 300_000],
    speed_hint="grow the window on the right; shrink it from the left only while it's over budget.",
    hint="Grow hi every step; while total > budget, remove costs[lo] and move lo.",
    distractor="        if total > budget:", difficulty=3)

problem(
    id="longest_distinct", concept="alg.variable_window", title="Glyphs Without Echo", func="longest_distinct",
    params=["s"],
    prompt="Return the length of the longest stretch of s in which no glyph appears twice.",
    solution='''
def longest_distinct(s):
    last = {}
    lo = 0
    best = 0
    for hi, ch in enumerate(s):
        if ch in last and last[ch] >= lo:
            lo = last[ch] + 1
        last[ch] = hi
        best = max(best, hi - lo + 1)
    return best
''',
    explanation="A window plus a dict of where each glyph was last seen. When a glyph repeats inside the "
                "window, jump the left edge just past its last position. O(n).",
    examples=[["dunesand"], ["aaaa"]], edge=[[""], ["ab"], ["abba"]],
    rand=lambda r: ["".join(r.choice("abcd") for _ in range(r.randint(0, 12)))],
    large=lambda r: ["".join(r.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(200_000))],
    hint="When ch was last seen at or after lo, move lo to just after that spot.", difficulty=3,
    distractor="        if ch in last:")

problem(
    id="dedupe_sorted", concept="alg.dedup_inplace", title="One of Each Relic", func="dedupe_sorted",
    params=["relics"],
    prompt="relics is sorted. Remove duplicates IN PLACE so that each value appears once, at the front of "
           "the list, in order. Return k, the number of distinct values. (Whatever is left after the first "
           "k items doesn't matter.)",
    solution='''
def dedupe_sorted(relics):
    if not relics:
        return 0
    k = 1
    for i in range(1, len(relics)):
        if relics[i] != relics[k - 1]:
            relics[k] = relics[i]
            k += 1
    return k
''',
    explanation="A slow write pointer k and a fast read pointer i. Since the list is sorted, a value is new "
                "exactly when it differs from the last value written. One pass, O(1) extra space.",
    examples=[[[1, 1, 2, 3, 3, 3]], [[4, 5]]], edge=[[[]], [[9]], [[2, 2, 2]]],
    rand=lambda r: [sorted(ints(r, r.randint(0, 12), 0, 6))],
    large=lambda r: [sorted(ints(r, 200_000, 0, 50_000))],
    speed_hint="pop() from the middle of a list is O(n). Overwrite instead.",
    hint="Compare relics[i] with relics[k - 1], the last value you kept.", inplace_k=True,
    distractor="            relics.pop(i)", difficulty=2)

problem(
    id="closest_sum", concept="alg.opposite_pointers", title="The Nearest Balance", func="closest_sum",
    params=["weights", "target"],
    prompt="weights is sorted and has at least two items. Choose two weights (at different positions) whose "
           "sum is as close as possible to target, and return that sum. If two sums are equally close, "
           "return the smaller one.",
    solution='''
def closest_sum(weights, target):
    lo, hi = 0, len(weights) - 1
    best = weights[lo] + weights[hi]
    while lo < hi:
        total = weights[lo] + weights[hi]
        if abs(total - target) < abs(best - target) or (
                abs(total - target) == abs(best - target) and total < best):
            best = total
        if total < target:
            lo += 1
        elif total > target:
            hi -= 1
        else:
            return total
    return best
''',
    explanation="Opposite-end pointers again: record the closest sum seen, then move lo up if the sum is "
                "too small or hi down if it's too big. Every pair that could be closest gets a look. O(n).",
    examples=[[[1, 4, 6, 10], 12], [[2, 3], 100]], edge=[[[5, 5], 10], [[-4, 1, 3], 0]],
    rand=lambda r: [sorted(ints(r, r.randint(2, 10), -20, 20)), r.randint(-30, 30)],
    large=lambda r: [sorted(r.sample(range(0, 10_000_000, 2), 150_000)), 7_777_777],
    speed_hint="sorted input: one pointer at each end, walking inwards.",
    hint="Track the best sum so far; move lo if the sum is below target, hi if it's above.",
    distractor="        if total > target:", difficulty=3)
