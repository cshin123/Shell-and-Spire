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
    linked: tuple[int, ...] = ()    # arguments passed as chains of Node (written as lists in tests)
    linked_ret: bool = False        # the function returns a chain (judged as the list of its values)
    _ref: Callable | None = field(default=None, repr=False)

    # ----- the model solution
    def namespace(self) -> dict[str, Any]:
        """What the code sees before it runs: the Node class, for linked-list problems."""
        return {"Node": LINKED["Node"]} if self.linked or self.linked_ret else {}

    def invoke(self, fn: Callable, args: Args):
        """Call fn on test args, turning lists into chains of Node (and a returned chain back into a list)."""
        if self.linked or self.linked_ret:
            return LINKED["_invoke"](fn, args, list(self.linked), self.linked_ret)
        return fn(*args)

    def reference(self) -> Callable:
        if self._ref is None:
            ns: dict[str, Any] = self.namespace()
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
        ret = self.invoke(self.reference(), a)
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


# Linked lists. Tests are JSON, so a chain is written as the list of its values; this code (run
# both here and inside the player's sandbox) turns those lists into Node chains and back.
LINKED_PRELUDE = '''
class Node:
    """One link of a chain: a value and the next link (None at the end)."""
    __slots__ = ("val", "next")

    def __init__(self, val, next=None):
        self.val = val
        self.next = next

    def __repr__(self):
        return "Node(" + repr(self.val) + ")"


def _chain(values):
    head = None
    for v in reversed(values):
        head = Node(v, head)
    return head


def _unchain(node, limit):
    out = []
    while node is not None and len(out) <= limit:
        if not isinstance(node, Node):
            raise TypeError("expected a Node (or None) but got " + type(node).__name__)
        out.append(node.val)
        node = node.next
    return out


def _invoke(fn, args, linked, linked_ret):
    args = list(args)
    total = 0
    for i in linked:
        total += len(args[i])
        args[i] = _chain(args[i])
    ret = fn(*args)
    if linked_ret:
        ret = _unchain(ret, total + 1)  # a chain that loops back shows up as one item too many
    return ret
'''
LINKED: dict[str, Any] = {}
exec(compile(LINKED_PRELUDE, "<prelude>", "exec"), LINKED)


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


# ===================================================================== Tier 4
def _seals(r, n, good=None):
    """A string of brackets: balanced (a random nesting) or, half the time, broken in one place."""
    pairs = {"(": ")", "[": "]", "{": "}"}
    out, stack = [], []
    while len(out) + len(stack) < n:
        if stack and (r.random() < 0.45 or len(out) + 2 * len(stack) >= n):
            out.append(pairs[stack.pop()])
        else:
            ch = r.choice("([{")
            stack.append(ch)
            out.append(ch)
    out.extend(pairs[c] for c in reversed(stack))
    if (good is False or (good is None and r.random() < 0.5)) and out:
        i = r.randrange(len(out))
        kind = r.randrange(3)
        if kind == 0:
            out[i] = r.choice("()[]{}")
        elif kind == 1:
            del out[i]
        else:
            out.insert(i, r.choice("([{)]}"))
    return "".join(out)


problem(
    id="balanced_seals", concept="alg.stack", title="The Caravan Seals", func="balanced_seals", params=["s"],
    prompt="Every crate on the Caravan Road is sealed with brackets: ( ), [ ] and { }. A seal string is sound "
           "when every opener is closed by the matching closer, in the right order: '([]{})' is sound, "
           "'([)]' is not. Return True if s is sound, False otherwise. (An empty string is sound.)",
    solution='''
def balanced_seals(s):
    match = {")": "(", "]": "[", "}": "{"}
    stack = []
    for ch in s:
        if ch in match:
            if not stack or stack.pop() != match[ch]:
                return False
        else:
            stack.append(ch)
    return not stack
''',
    explanation="A stack of openers still waiting to be closed. Each closer must match the opener on top; at "
                "the end, nothing may be left waiting. O(n) time, O(n) space.",
    examples=[["([]{})"], ["([)]"], ["(("]], edge=[[""], [")"], ["{}"], ["]["]],
    rand=lambda r: [_seals(r, r.randint(0, 12))],
    large=lambda r: ["(" * 100_000 + ")" * 100_000],
    speed_hint="don't search and replace '()' over and over; push openers on a stack and pop on each closer.",
    hint="Push each opener. On a closer, the top of the stack must be its partner.",
    distractor="            if stack.pop() != match[ch]:", difficulty=2)


def _rpn_case(r, n_ops):
    toks, depth = [], 0
    while n_ops > 0 or depth != 1:
        if depth >= 2 and (n_ops <= 0 or r.random() < 0.45):
            toks.append(r.choice("+-*"))
            depth -= 1
            n_ops -= 1
        else:
            toks.append(str(r.randint(-9, 9)))
            depth += 1
    return [toks]


problem(
    id="rune_eval", concept="alg.stack", title="The Courier's Reckoning", func="rune_eval", params=["tokens"],
    prompt="Couriers write sums in postfix: the operator comes AFTER its two numbers. ['3', '4', '+', '2', '*'] "
           "means (3 + 4) * 2 = 14. Tokens are whole numbers (maybe negative, like '-3') or one of '+', '-', "
           "'*'. For '-', the earlier number minus the later one. Return the value. The input is always valid.",
    solution='''
def rune_eval(tokens):
    stack = []
    for t in tokens:
        if t in ("+", "-", "*"):
            b = stack.pop()
            a = stack.pop()
            if t == "+":
                stack.append(a + b)
            elif t == "-":
                stack.append(a - b)
            else:
                stack.append(a * b)
        else:
            stack.append(int(t))
    return stack[-1]
''',
    explanation="Push numbers. An operator pops the two most recent (the LATER one comes off first), and "
                "pushes the result. O(n).",
    examples=[[["3", "4", "+", "2", "*"]], [["9", "2", "-"]]], edge=[[["7"]], [["-3", "-4", "*"]]],
    rand=lambda r: _rpn_case(r, r.randint(0, 6)),
    large=lambda r: [["1"] + ["1", "+"] * 100_000],
    hint="The first number popped is the RIGHT-hand side: a = second pop, b = first pop.",
    distractor="            a = stack.pop(0)", difficulty=2)

problem(
    id="next_taller", concept="alg.monotonic_stack", title="The Lookout's Dunes", func="next_taller",
    params=["heights"],
    prompt="heights[i] is the height of the i-th dune along the road. For each dune, how many dunes further "
           "on is the first one that's STRICTLY taller? Return a list of those distances, with 0 where no "
           "taller dune ever comes.",
    solution='''
def next_taller(heights):
    out = [0] * len(heights)
    waiting = []
    for i, h in enumerate(heights):
        while waiting and heights[waiting[-1]] < h:
            j = waiting.pop()
            out[j] = i - j
        waiting.append(i)
    return out
''',
    explanation="A monotonic stack of dunes still waiting for a taller one (their heights never increase from "
                "bottom to top). Each new dune settles every shorter dune on top. Every index is pushed and "
                "popped once: O(n).",
    examples=[[[3, 1, 4, 1, 5]], [[5, 4, 3]]], edge=[[[]], [[2]], [[2, 2, 3]]],
    rand=lambda r: [ints(r, r.randint(0, 12), 0, 9)],
    large=lambda r: [list(range(200_000, 0, -1))],
    speed_hint="don't scan ahead from every dune; keep a stack of dunes that haven't found a taller one yet.",
    hint="While the dune on top of the stack is shorter than this one, pop it: its answer is i - j.",
    distractor="        while waiting and heights[waiting[-1]] <= h:", difficulty=3)

problem(
    id="window_max", concept="alg.deque", title="The Highest Water", func="window_max",
    params=["levels", "k"],
    prompt="levels[i] is the well's water level on day i. For every run of k consecutive days (in order), "
           "report the highest level in it. Return the list of maxima. (1 ≤ k ≤ len(levels).)",
    solution='''
from collections import deque


def window_max(levels, k):
    dq = deque()
    out = []
    for i, v in enumerate(levels):
        while dq and levels[dq[-1]] <= v:
            dq.pop()
        dq.append(i)
        if dq[0] <= i - k:
            dq.popleft()
        if i >= k - 1:
            out.append(levels[dq[0]])
    return out
''',
    explanation="A monotonic deque of day indexes, highest level at the front. A new day removes every day "
                "behind it that's no higher (they can never be the max again); the front leaves when it "
                "slides out of the window. Each day goes in and out once: O(n).",
    examples=[[[1, 3, 2, 5, 4], 2], [[4, 2, 1], 3]], edge=[[[7], 1], [[2, 2, 2], 2]],
    rand=lambda r: _window_case(r, r.randint(1, 12)),
    large=lambda r: [list(range(200_000, 0, -1)), 100_000],
    speed_hint="max() over every window is O(n·k). Keep a deque of candidates, biggest at the front.",
    hint="Pop from the back while the back's level ≤ v; pop from the front when it's left the window.",
    distractor="        if dq[0] < i - k:", difficulty=3)

problem(
    id="drop_value", concept="alg.linked_lists", title="Unhitch the Lame Camels", func="drop_value",
    params=["head", "v"], linked=(0,), linked_ret=True,
    prompt="The caravan is a chain of Node objects: each has .val and .next (None after the last one). "
           "Remove every node whose val equals v, and return the head of what's left (None if nothing is). "
           "Node(val, next) makes a new node. (Tests write a chain as the list of its values.)",
    solution='''
def drop_value(head, v):
    dummy = Node(0, head)
    prev = dummy
    while prev.next is not None:
        if prev.next.val == v:
            prev.next = prev.next.next
        else:
            prev = prev.next
    return dummy.next
''',
    explanation="A dummy node in front of the head means the head is removed like any other node. Look one "
                "ahead: if the next node must go, skip it (don't advance); otherwise step forward. O(n), O(1).",
    examples=[[[3, 1, 3, 2], 3], [[5, 5], 5]], edge=[[[], 1], [[1], 2], [[2, 2, 1, 2], 2]],
    rand=lambda r: [ints(r, r.randint(0, 10), 0, 3), r.randint(0, 3)],
    large=lambda r: [ints(r, 200_000, 0, 3), 1],
    speed_hint="walk the chain once, unlinking as you go.",
    hint="Start prev at a dummy node before the head. Compare prev.next.val, not prev.val.",
    distractor="            prev.next = None", difficulty=2)

problem(
    id="merge_chains", concept="alg.linked_lists", title="Two Caravans Become One", func="merge_chains",
    params=["a", "b"], linked=(0, 1), linked_ret=True,
    prompt="Two caravans arrive at the junction, each a chain of Node objects (.val, .next) sorted by val. "
           "Join them into ONE sorted chain by relinking the nodes you have, and return its head. "
           "(Tests write a chain as the list of its values.)",
    solution='''
def merge_chains(a, b):
    dummy = Node(0)
    tail = dummy
    while a is not None and b is not None:
        if a.val <= b.val:
            tail.next = a
            a = a.next
        else:
            tail.next = b
            b = b.next
        tail = tail.next
    tail.next = a if a is not None else b
    return dummy.next
''',
    explanation="A dummy head and a tail pointer: take the smaller front node each time and hook it on. When "
                "one caravan runs out, attach the rest of the other in one step. O(n + m), O(1) extra.",
    examples=[[[1, 4, 6], [2, 3, 7]], [[], [5]]], edge=[[[], []], [[2, 2], [2]], [[1], [0, 9]]],
    rand=lambda r: [sorted(ints(r, r.randint(0, 6), 0, 9)), sorted(ints(r, r.randint(0, 6), 0, 9))],
    large=lambda r: [sorted(ints(r, 100_000, 0, 10 ** 6)), sorted(ints(r, 100_000, 0, 10 ** 6))],
    speed_hint="a recursive merge is elegant but 200,000 calls deep; walk with a tail pointer instead.",
    hint="dummy = Node(0); tail = dummy. Each step, hook the smaller front node onto tail.next.",
    distractor="        tail = a", difficulty=3)

problem(
    id="reverse_chain", concept="alg.linked_reverse", title="Turn the Caravan Around", func="reverse_chain",
    params=["head"], linked=(0,), linked_ret=True,
    prompt="The road ahead is blocked, so the caravan must turn around: the last wagon leads. head is a chain "
           "of Node objects (.val, .next). Reverse it in place by turning every .next around, and return "
           "the new head. (Tests write a chain as the list of its values.)",
    solution='''
def reverse_chain(head):
    prev = None
    cur = head
    while cur is not None:
        nxt = cur.next
        cur.next = prev
        prev = cur
        cur = nxt
    return prev
''',
    explanation="Three pointers: prev (the reversed part), cur, and nxt (saved BEFORE you overwrite "
                "cur.next, or the rest of the chain is lost). Each node is turned once: O(n), O(1).",
    examples=[[[1, 2, 3, 4]], [[7]]], edge=[[[]], [[5, 6]]],
    rand=lambda r: [ints(r, r.randint(0, 10), 0, 9)],
    large=lambda r: [ints(r, 200_000, 0, 9)],
    speed_hint="recursion goes 200,000 calls deep and overflows; turn the pointers in a loop.",
    hint="Save nxt = cur.next first. Then point cur back at prev, and step both forward.",
    distractor="        cur.next = None", difficulty=2)


# ===================================================================== Tier 5
problem(
    id="count_below", concept="alg.binary_search", title="The Sand-Clock Census", func="count_below",
    params=["marks", "queries"],
    prompt="marks is sorted (lowest first). For each q in queries, how many marks are STRICTLY less than q? "
           "Return the answers as a list, in the order of the queries.",
    solution='''
def count_below(marks, queries):
    out = []
    for q in queries:
        lo, hi = 0, len(marks)
        while lo < hi:
            mid = (lo + hi) // 2
            if marks[mid] < q:
                lo = mid + 1
            else:
                hi = mid
        out.append(lo)
    return out
''',
    explanation="For each query, binary-search the first position whose mark is ≥ q (a 'lower bound'); "
                "everything before it is below q. With hi = len(marks) and lo < hi, the loop always ends "
                "with lo == hi. O(q log n). (bisect.bisect_left does the same.)",
    examples=[[[1, 3, 3, 8], [3, 0, 9]], [[], [5]]], edge=[[[2], [2]], [[4, 4, 4], [4, 5, 3]]],
    rand=lambda r: [sorted(ints(r, r.randint(0, 10), 0, 12)), ints(r, r.randint(1, 5), -1, 13)],
    large=lambda r: [sorted(ints(r, 200_000, 0, 10 ** 6)), ints(r, 100_000, 0, 10 ** 6)],
    speed_hint="the marks are sorted: halve the range instead of counting along it.",
    hint="lo, hi = 0, len(marks). If marks[mid] < q the answer is right of mid: lo = mid + 1; else hi = mid.",
    distractor="            if marks[mid] <= q:", difficulty=2)

problem(
    id="min_capacity", concept="alg.search_answer", title="The Smallest Camel", func="min_capacity",
    params=["loads", "days"],
    prompt="The loads must travel in this order. Each day one camel carries a run of consecutive loads whose "
           "total is at most its capacity. What's the SMALLEST capacity that gets every load there within "
           "the given number of days? (1 ≤ days ≤ len(loads); every load is positive.)",
    solution='''
def min_capacity(loads, days):
    def days_needed(cap):
        used, carried = 1, 0
        for w in loads:
            if carried + w > cap:
                used += 1
                carried = 0
            carried += w
        return used

    lo, hi = max(loads), sum(loads)
    while lo < hi:
        mid = (lo + hi) // 2
        if days_needed(mid) <= days:
            hi = mid
        else:
            lo = mid + 1
    return lo
''',
    explanation="Binary search on the ANSWER: the capacity lies between the heaviest load and the total, and "
                "'can it be done in time?' is false then true as capacity grows. Each check is a greedy O(n) "
                "pass, so it's O(n log(sum)).",
    examples=[[[3, 2, 2, 4, 1, 4], 3], [[5, 5, 5], 1]], edge=[[[7], 1], [[1, 9], 2], [[2, 2, 2, 2], 4]],
    rand=lambda r: (lambda a: [a, r.randint(1, len(a))])(ints(r, r.randint(1, 10), 1, 9)),
    large=lambda r: [ints(r, 100_000, 1, 10_000), 50],
    speed_hint="don't try every capacity from max(loads) up; binary-search it between max(loads) and sum(loads).",
    hint="lo = max(loads), hi = sum(loads). If mid is enough (days_needed(mid) <= days), hi = mid; else lo = mid + 1.",
    distractor="        if days_needed(mid) < days:", difficulty=3)

problem(
    id="widest_spacing", concept="alg.search_answer", title="The Watchfires", func="widest_spacing",
    params=["posts", "k"],
    prompt="posts holds the positions of possible watchfire posts along the road (distinct, in any order). "
           "Light exactly k of them so that the SMALLEST gap between two lit fires is as large as possible. "
           "Return that smallest gap. (2 ≤ k ≤ len(posts).)",
    solution='''
def widest_spacing(posts, k):
    posts = sorted(posts)

    def fits(gap):
        lit, last = 1, posts[0]
        for p in posts[1:]:
            if p - last >= gap:
                lit += 1
                last = p
        return lit >= k

    lo, hi = 0, posts[-1] - posts[0]
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if fits(mid):
            lo = mid
        else:
            hi = mid - 1
    return lo
''',
    explanation="Binary search on the answer again, but searching for the LARGEST gap that still fits. "
                "Sort, then greedily light every post at least `gap` past the last fire. Because it moves "
                "lo = mid, mid rounds UP, or the loop could stick. O(n log n + n log(range)).",
    examples=[[[1, 2, 8, 4, 9], 3], [[0, 10], 2]], edge=[[[5, 6, 7], 3], [[0, 3, 100], 2]],
    rand=lambda r: (lambda a: [a, r.randint(2, len(a))])(r.sample(range(0, 40), r.randint(2, 9))),
    large=lambda r: [r.sample(range(0, 10 ** 9), 100_000), 1000],
    speed_hint="search the gap, not the posts: halve between 0 and the full width.",
    hint="If fits(mid), the answer is mid or more: lo = mid. Round mid up: (lo + hi + 1) // 2.",
    distractor="            if p - last > gap:", difficulty=3)


def _inversions_case(r):
    return [ints(r, r.randint(0, 10), 0, 9)]


problem(
    id="count_inversions", concept="alg.sorting", title="How Shuffled Is the Ledger?", func="count_inversions",
    params=["nums"],
    prompt="A ledger should be in order, but the Sundering shuffled it. Count the pairs (i, j) with i < j "
           "but nums[i] > nums[j]. (Equal values don't count.)",
    solution='''
def count_inversions(nums):
    def sort(a):
        if len(a) <= 1:
            return a, 0
        mid = len(a) // 2
        left, x = sort(a[:mid])
        right, y = sort(a[mid:])
        merged, count = [], x + y
        i = j = 0
        while i < len(left) and j < len(right):
            if left[i] <= right[j]:
                merged.append(left[i])
                i += 1
            else:
                merged.append(right[j])
                j += 1
                count += len(left) - i
        merged += left[i:] + right[j:]
        return merged, count

    return sort(nums)[1]
''',
    explanation="Merge sort, counting as it merges: when an item from the right half is taken before the "
                "items still waiting in the left half, it forms a pair with every one of them "
                "(len(left) - i). O(n log n), where checking every pair is O(n²).",
    examples=[[[3, 1, 2]], [[1, 2, 3]]], edge=[[[]], [[5, 5]], [[4, 3, 2, 1]]],
    rand=_inversions_case,
    large=lambda r: [ints(r, 100_000, 0, 10 ** 6)],
    speed_hint="checking every pair is O(n²); count while you merge-sort.",
    hint="When right[j] is taken first, it's smaller than all len(left) - i items left in the left half.",
    distractor="                count += len(right) - j", difficulty=3)

problem(
    id="sort_by_rank", concept="alg.stability", title="The Order of March", func="sort_by_rank",
    params=["caravans"],
    prompt="caravans is a list of [name, rank] pairs, in the order they reached the gate. Return them sorted "
           "by rank, HIGHEST first. Caravans with the same rank keep the order they arrived in.",
    solution='''
def sort_by_rank(caravans):
    return sorted(caravans, key=lambda c: -c[1])
''',
    explanation="Python's sort is STABLE: items with equal keys keep their original order. So one sort on "
                "-rank does it. (reverse=True on rank is also stable in Python: it keeps ties in order "
                "too.) O(n log n).",
    examples=[[[["Asha", 2], ["Bel", 5], ["Cyr", 2]]], [[["Dov", 1]]]], edge=[[[]], [[["a", 3], ["b", 3]]]],
    rand=lambda r: [[[r.choice("ABCDEFGH") + str(i), r.randint(0, 3)] for i in range(r.randint(0, 8))]],
    large=lambda r: [[[f"c{i}", r.randint(0, 50)] for i in range(200_000)]],
    speed_hint="one sorted() call is O(n log n); a hand-written selection sort is O(n²).",
    hint="sorted(caravans, key=lambda c: -c[1])", difficulty=1)

problem(
    id="smallest_gap", concept="alg.sort_first", title="The Oracle's Closest Call", func="smallest_gap",
    params=["times"],
    prompt="times holds the minute each caravan reached the Oracle's gate (at least two of them, in no "
           "particular order). What's the smallest gap, in minutes, between any two arrivals? (Two "
           "caravans arriving in the same minute have a gap of 0.)",
    solution='''
def smallest_gap(times):
    times = sorted(times)
    best = times[1] - times[0]
    for i in range(2, len(times)):
        best = min(best, times[i] - times[i - 1])
    return best
''',
    explanation="Sort first: the closest pair is always next to each other in sorted order, so only n - 1 "
                "neighbours need checking instead of n² pairs. O(n log n).",
    examples=[[[50, 12, 31, 40]], [[9, 9, 2]]], edge=[[[0, 1439]], [[5, 3]]],
    rand=lambda r: [ints(r, r.randint(2, 10), 0, 60)],
    large=lambda r: [r.sample(range(0, 10 ** 9), 150_000)],
    speed_hint="sort first; then the closest pair are neighbours.",
    hint="After sorting, compare each time with the one just before it.",
    distractor="        best = min(best, times[i] - times[0])", difficulty=2)

problem(
    id="fewest_rafts", concept="alg.sort_first", title="Across the Salt Lake", func="fewest_rafts",
    params=["weights", "limit"],
    prompt="Each raft carries at most TWO travellers whose weights add up to at most limit. No traveller "
           "weighs more than limit. What's the fewest rafts that gets everyone across?",
    solution='''
def fewest_rafts(weights, limit):
    w = sorted(weights)
    lo, hi = 0, len(w) - 1
    rafts = 0
    while lo <= hi:
        if w[lo] + w[hi] <= limit:
            lo += 1
        hi -= 1
        rafts += 1
    return rafts
''',
    explanation="Sort, then pair the heaviest traveller left with the lightest if they fit together; "
                "otherwise the heaviest goes alone (nobody lighter-than-lightest exists to pair with). Sort "
                "first, then opposite-end pointers: O(n log n).",
    examples=[[[3, 5, 3, 4], 5], [[1, 2], 3]], edge=[[[], 4], [[4], 4], [[2, 2, 2], 4]],
    rand=lambda r: (lambda lim: [ints(r, r.randint(0, 10), 1, lim), lim])(r.randint(2, 10)),
    large=lambda r: [ints(r, 200_000, 1, 1000), 1000],
    speed_hint="sort once, then walk inwards from both ends.",
    hint="If the lightest and heaviest fit, both go (lo += 1). The heaviest always goes (hi -= 1).",
    distractor="    while lo < hi:", difficulty=3)

problem(
    id="merge_bookings", concept="alg.intervals", title="The Chronicler's Calendar", func="merge_bookings",
    params=["bookings"],
    prompt="bookings is a list of [start, end] times (start ≤ end), in no order. Merge every pair that "
           "overlaps or touches ([1, 3] and [3, 5] become [1, 5]). Return the merged bookings sorted by start.",
    solution='''
def merge_bookings(bookings):
    out = []
    for s, e in sorted(bookings):
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out
''',
    explanation="Sort by start, then sweep: each booking either overlaps the last merged one (stretch its end, "
                "using max in case it lies wholly inside) or starts a new one. O(n log n).",
    examples=[[[[1, 3], [8, 9], [2, 5]]], [[[1, 3], [3, 4]]]], edge=[[[]], [[[4, 6]]], [[[1, 10], [2, 3]]]],
    rand=lambda r: [[sorted([r.randint(0, 20), r.randint(0, 20)]) for _ in range(r.randint(0, 8))]],
    large=lambda r: [[(lambda s: [s, s + r.randint(0, 30)])(r.randint(0, 10 ** 7)) for _ in range(150_000)]],
    speed_hint="sort by start once, then a single sweep.",
    hint="Sort. If s <= the last merged end, extend it with max(); else start a new one.",
    distractor="            out[-1][1] = e", difficulty=2)

problem(
    id="rooms_needed", concept="alg.intervals", title="Rooms at the Caravanserai", func="rooms_needed",
    params=["stays"],
    prompt="stays is a list of [arrive, leave] times. A guest leaving at time t frees the room for a guest "
           "arriving at t. What's the fewest rooms that fits everyone?",
    solution='''
def rooms_needed(stays):
    starts = sorted(s for s, e in stays)
    ends = sorted(e for s, e in stays)
    rooms = best = 0
    j = 0
    for s in starts:
        while j < len(ends) and ends[j] <= s:
            rooms -= 1
            j += 1
        rooms += 1
        best = max(best, rooms)
    return best
''',
    explanation="Sort the arrivals and the departures separately, then sweep through time: every departure at "
                "or before an arrival frees a room first. The most rooms in use at once is the answer. "
                "O(n log n).",
    examples=[[[[0, 30], [5, 10], [15, 20]]], [[[1, 4], [4, 6]]]], edge=[[[]], [[[2, 3]]], [[[1, 5], [1, 5]]]],
    rand=lambda r: [[(lambda s: [s, s + r.randint(1, 8)])(r.randint(0, 20)) for _ in range(r.randint(0, 8))]],
    large=lambda r: [[(lambda s: [s, s + r.randint(1, 5000)])(r.randint(0, 10 ** 6)) for _ in range(150_000)]],
    speed_hint="sort arrivals and departures, then sweep once; don't compare every pair of stays.",
    hint="Before counting an arrival, free every room whose guest leaves at or before it.",
    distractor="        while j < len(ends) and ends[j] < s:", difficulty=3)
