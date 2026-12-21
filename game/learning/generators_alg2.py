"""Generators for the Cipher Wastes, Tiers 4-5: stacks, queues and linked lists; binary search and sorting.

As in generators_alg, every answer is computed by running the problem's model solution
(or a short snippet) on freshly made inputs, so nothing is stored by hand.
"""
from __future__ import annotations

from .generators import gen, mc
from .generators_alg import code_challenge, listing, parsons_challenge, run_src
from .problems import PROBLEMS, _rpn_case, _seals, pyshow


def model(pid: str, *args):
    p = PROBLEMS[pid]
    return p.expected(list(args))


def chain_text(vals) -> str:
    return " → ".join(map(str, vals)) if vals else "(empty)"


# ======================================================================== name the pattern
PATTERN_CASES2 = [
    ("alg.stack", "Check that every <tag> in a long scroll is closed in the right order.",
     "A stack of tags still open"),
    ("alg.stack", "An editor's undo button: undo the most recent change first.", "A stack of changes"),
    ("alg.monotonic_stack", "For each day's price, how many days back was the last HIGHER price?",
     "A monotonic stack of days, popping lower prices"),
    ("alg.monotonic_stack", "For every tower, the first tower to its right that's SHORTER.",
     "A monotonic stack of towers waiting for a shorter one"),
    ("alg.deque", "The smallest reading in every window of k readings, in one pass.",
     "A monotonic deque of indexes, smallest at the front"),
    ("alg.deque", "Serve couriers in the order they arrived, a million of them.", "A deque: append, then popleft"),
    ("alg.linked_lists", "Remove every node with a given value from a chain, including the head.",
     "A dummy head before the chain, and look one node ahead"),
    ("alg.linked_lists", "Join two sorted chains into one sorted chain without making new nodes.",
     "A dummy head and a tail pointer, taking the smaller front node"),
    ("alg.linked_reverse", "Make the last wagon of a chain the first, in O(1) extra space.",
     "Three pointers: prev, cur and the saved next"),
    ("alg.binary_search", "Is the number 7,341 in a SORTED list of ten million numbers?",
     "Binary search: halve the range each step"),
    ("alg.binary_search", "The first day the sorted water levels reach at least 40.",
     "Binary search for the lower bound"),
    ("alg.search_answer", "The slowest pace that still crosses 400 dunes within H hours.",
     "Binary search on the pace, with a greedy check"),
    ("alg.search_answer", "Split the ledger into k runs so the biggest run total is as small as possible.",
     "Binary search on the biggest total, with a greedy check"),
    ("alg.sorting", "Sort a million records in O(n log n) even in the worst case.", "Merge sort"),
    ("alg.sorting", "Count how many pairs in a list are out of order (n = 100,000).",
     "Merge sort, counting as it merges"),
    ("alg.stability", "Sort by surname, keeping people with the same surname in their old order.",
     "A stable sort on the surname"),
    ("alg.stability", "Sort a million ages, each from 0 to 120, in O(n).", "Counting sort"),
    ("alg.sort_first", "Do any two caravans arrive within 5 minutes of each other? (unsorted times)",
     "Sort first, then compare neighbours"),
    ("alg.sort_first", "Pair up travellers two to a raft, fewest rafts.",
     "Sort first, then pair heaviest with lightest from both ends"),
    ("alg.intervals", "Merge overlapping market bookings into free and busy blocks.",
     "Sort by start, then sweep, stretching the last block"),
    ("alg.intervals", "The most guests in the caravanserai at the same moment.",
     "Sort arrivals and departures, then sweep through time"),
]


def pattern_gen2(concept: str):
    def make(r):
        _, case, ans = r.choice([c for c in PATTERN_CASES2 if c[0] == concept])
        wrong = sorted({c[2] for c in PATTERN_CASES2 if c[0] != concept} | {"Check every pair (nested loops)"})
        return mc(r, f"Which approach fits best (n is large)?  {case}", ans, wrong,
                  f"{ans}: the pattern this kind of question is asking for.", label="Name the pattern")
    make.__name__ = "name_the_pattern"
    gen(concept)(make)


for _c in sorted({c[0] for c in PATTERN_CASES2}):
    pattern_gen2(_c)


def code_gen(concept: str):
    def make(r):
        return code_challenge(r, concept)
    make.__name__ = "write_the_code"
    gen(concept)(make)

    def make_p(r):
        return parsons_challenge(r, concept)
    make_p.__name__ = "parsons"
    if any(p.concept == concept and p.distractor for p in PROBLEMS.values()):
        gen(concept)(make_p)


for _c in ("alg.stack", "alg.monotonic_stack", "alg.deque", "alg.linked_lists", "alg.linked_reverse",
           "alg.binary_search", "alg.search_answer", "alg.sorting", "alg.stability", "alg.sort_first",
           "alg.intervals"):
    code_gen(_c)


# ======================================================================== Tier 4
@gen("alg.stack")
def trace_postfix(r):
    for _ in range(200):  # keep it short enough to do in your head
        toks = _rpn_case(r, r.randint(2, 4))[0]
        ans = model("rune_eval", toks)
        if len(toks) <= 9 and abs(ans) <= 99:
            break
    return {"type": "trace", "difficulty": 2,
            "prompt": f"Evaluate the postfix sum {pyshow(toks)}. (For '-', the earlier number minus the later one.)",
            "answers": [str(ans)],
            "explanation": "Push each number; an operator pops two (the later one first) and pushes the result. "
                           f"The last value left is {ans}."}


@gen("alg.stack")
def seals_left(r):
    s = _seals(r, r.randint(6, 10), good=True)
    cut = r.randint(2, len(s) - 1)
    part = s[:cut]
    stack = []
    for ch in part:
        if ch in "([{":
            stack.append(ch)
        else:
            stack.pop()
    return {"type": "trace", "difficulty": 1,
            "prompt": f"balanced_seals reads {part!r} (the start of a longer seal). How many openers are on the "
                      f"stack now?",
            "answers": [str(len(stack))],
            "explanation": f"Each opener is pushed; each closer pops its partner. Still waiting: "
                           f"{''.join(stack) or 'nothing'}, so {len(stack)}."}


@gen("alg.stack")
def which_sound(r):
    good = _seals(r, r.choice([6, 8]), good=True)
    bad = set()
    while len(bad) < 3:
        b = _seals(r, r.choice([6, 8]), good=False)
        if not model("balanced_seals", b) and b:
            bad.add(b)
    return mc(r, "Which of these seals is sound (every opener closed, in the right order)?", good, sorted(bad),
              f"{good} closes every bracket against the most recent unclosed opener. Each of the others has a "
              f"closer that doesn't match the top of the stack, or something left open.")


@gen("alg.monotonic_stack")
def trace_taller(r):
    h = [r.randint(1, 9) for _ in range(r.randint(5, 7))]
    ans = model("next_taller", h)
    return {"type": "trace", "difficulty": 2,
            "prompt": f"next_taller({pyshow(h)}): for each dune, how far to the next STRICTLY taller one (0 if "
                      f"none)? (comma-separated)",
            "answers": listing(ans),
            "explanation": f"Each dune waits on the stack until a taller one arrives and settles it: {pyshow(ans)}."}


@gen("alg.monotonic_stack")
def still_waiting(r):
    h = [r.randint(1, 9) for _ in range(r.randint(5, 7))]
    waiting = []
    for i, x in enumerate(h):
        while waiting and h[waiting[-1]] < x:
            waiting.pop()
        waiting.append(i)
    return {"type": "trace", "difficulty": 2,
            "prompt": f"After next_taller has read every dune of {pyshow(h)}, which INDEXES are still on the "
                      f"waiting stack, bottom to top? (comma-separated)",
            "answers": listing(waiting),
            "explanation": f"They're the dunes no later dune ever beat: heights {pyshow([h[i] for i in waiting])}, "
                           f"never increasing from bottom to top."}


@gen("alg.deque")
def trace_window_max(r):
    n = r.randint(5, 7)
    a = [r.randint(0, 9) for _ in range(n)]
    k = r.randint(2, 3)
    ans = model("window_max", a, k)
    return {"type": "trace", "difficulty": 2,
            "prompt": f"window_max({pyshow(a)}, {k}): the highest level in each run of {k} days. "
                      f"(comma-separated)",
            "answers": listing(ans),
            "explanation": f"Window by window: {pyshow(ans)}."}


@gen("alg.deque")
def queue_costs(r):
    op, ans, why = r.choice([
        ("list.pop(0) on a list of n items", "O(n)", "Every remaining item shifts down one place."),
        ("deque.popleft() on a deque of n items", "O(1)", "A deque is built to change both ends cheaply."),
        ("list.append(x)", "O(1) amortised", "Appending at the end touches one slot (with an occasional resize)."),
        ("deque.appendleft(x)", "O(1)", "Both ends of a deque are O(1)."),
        ("list.insert(0, x) on a list of n items", "O(n)", "Every item moves up one place to make room."),
        ("reading q[n // 2] in a deque of n items", "O(n)", "A deque is fast at its ENDS; the middle takes a walk."),
    ])
    return mc(r, f"What does {op} cost?", ans, ["O(1)", "O(n)", "O(log n)", "O(n²)", "O(1) amortised"], why)


@gen("alg.linked_lists")
def trace_drop(r):
    vals = [r.randint(1, 4) for _ in range(r.randint(4, 7))]
    v = r.choice(vals)
    ans = model("drop_value", vals, v)
    return {"type": "trace", "difficulty": 1,
            "prompt": f"drop_value runs on the chain {chain_text(vals)} with v = {v}. List the values left, in "
                      f"order (comma-separated; 'none' if empty).",
            "answers": listing(ans) if ans else ["none", "[]", "empty"],
            "explanation": f"Every node with val {v} is unlinked, the head included (thanks to the dummy): "
                           f"{chain_text(ans)}."}


@gen("alg.linked_lists")
def trace_merge(r):
    a = sorted(r.randint(0, 9) for _ in range(r.randint(2, 4)))
    b = sorted(r.randint(0, 9) for _ in range(r.randint(2, 4)))
    takes = []
    i = j = 0
    while i < len(a) and j < len(b):
        if a[i] <= b[j]:
            takes.append("a")
            i += 1
        else:
            takes.append("b")
            j += 1
    return {"type": "trace", "difficulty": 2,
            "prompt": f"merge_chains joins a = {chain_text(a)} and b = {chain_text(b)}. How many times does the "
                      f"while loop run before one chain is used up?",
            "answers": [str(len(takes))],
            "explanation": f"It takes the smaller front node each time ({''.join(takes)}) until one chain is "
                           f"empty; then the rest of the other is attached in ONE step, no more loop."}


@gen("alg.linked_reverse")
def reverse_midway(r):
    vals = r.sample(range(1, 10), r.randint(4, 6))
    k = r.randint(1, len(vals) - 1)
    done = list(reversed(vals[:k]))
    return {"type": "trace", "difficulty": 2,
            "prompt": f"reverse_chain runs on {chain_text(vals)}. After the loop body has run {k} time"
                      f"{'s' if k > 1 else ''}, what does the chain starting at prev hold? (comma-separated)",
            "code": PROBLEMS["reverse_chain"].solution.rstrip(),
            "answers": listing(done),
            "explanation": f"Each pass moves one node from the front of the old chain onto the front of the "
                           f"reversed part. After {k}: {chain_text(done)}; cur is at {vals[k]}."}


@gen("alg.linked_reverse")
def reverse_space(r):
    return mc(r, "What does the loop version of reverse_chain cost on a chain of n nodes?",
              "O(n) time, O(1) extra space",
              ["O(n) time, O(n) extra space", "O(n²) time, O(1) extra space", "O(log n) time, O(1) extra space",
               "O(1) time, O(1) extra space"],
              "Every node is visited once, and only three pointers are kept, however long the chain is. (The "
              "recursive version needs O(n) stack space.)")


# ======================================================================== Tier 5
BS_SRC = '''
def search(a, x):
    lo, hi = 0, len(a) - 1
    steps = 0
    while lo <= hi:
        steps += 1
        mid = (lo + hi) // 2
        if a[mid] == x:
            return mid, steps
        if a[mid] < x:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1, steps
'''


@gen("alg.binary_search")
def bs_steps(r):
    a = sorted(r.sample(range(1, 60), r.randint(7, 12)))
    x = r.choice(a) if r.random() < 0.7 else r.randint(0, 60)
    idx, steps = run_src(BS_SRC, "search", a, x)
    shown = BS_SRC.strip().replace("    steps = 0\n", "").replace("        steps += 1\n", "") \
        .replace("return mid, steps", "return mid").replace("return -1, steps", "return -1")
    return {"type": "trace", "difficulty": 2, "code": shown,
            "prompt": f"search({pyshow(a)}, {x}): how many times does the while loop's body run?",
            "answers": [str(steps)],
            "explanation": f"Each pass looks at the middle and throws away half: {steps} pass"
                           f"{'es' if steps != 1 else ''}, returning {idx}."}


@gen("alg.binary_search")
def lower_bound(r):
    a = sorted(r.randint(0, 9) for _ in range(r.randint(6, 9)))
    q = r.randint(0, 10)
    ans = model("count_below", a, [q])[0]
    return {"type": "trace", "difficulty": 1,
            "prompt": f"count_below({pyshow(a)}, [{q}]): how many marks are strictly below {q}? (The function "
                      f"returns the first position whose mark is ≥ {q}.)",
            "answers": [str(ans), f"[{ans}]"],
            "explanation": f"The lower bound of {q} is index {ans}: everything before it is smaller."}


@gen("alg.binary_search")
def max_steps(r):
    n, steps = r.choice([(1_000, 10), (1_000_000, 20), (1_000_000_000, 30), (1_024, 11), (100, 7)])
    return {"type": "trace", "difficulty": 2,
            "prompt": f"About how many times at most does binary search halve a sorted list of {n:,} items "
                      f"before it's down to nothing? (to the nearest whole number)",
            "answers": [str(steps), str(steps - 1), str(steps + 1)],
            "explanation": f"Each step halves the range, so it takes about log₂({n:,}) ≈ {steps} steps."}


@gen("alg.search_answer")
def trace_days_needed(r):
    loads = [r.randint(1, 6) for _ in range(r.randint(5, 7))]
    cap = r.randint(max(loads), max(loads) + 5)
    used, carried = 1, 0
    for w in loads:
        if carried + w > cap:
            used += 1
            carried = 0
        carried += w
    return {"type": "trace", "difficulty": 1,
            "prompt": f"With capacity {cap}, a camel carries the loads {pyshow(loads)} in order, starting a new "
                      f"day whenever the next load won't fit. How many days does it take?",
            "answers": [str(used)],
            "explanation": f"Fill each day greedily until the next load would go over {cap}: {used} days."}


@gen("alg.search_answer")
def trace_min_capacity(r):
    loads = [r.randint(1, 6) for _ in range(r.randint(4, 6))]
    days = r.randint(2, len(loads) - 1)
    ans = model("min_capacity", loads, days)
    return {"type": "trace", "difficulty": 3,
            "prompt": f"min_capacity({pyshow(loads)}, {days}): the smallest camel capacity that carries every "
                      f"load, in order, within {days} days?",
            "answers": [str(ans)],
            "explanation": f"Somewhere between max = {max(loads)} and total = {sum(loads)}; {ans} is the first "
                           f"capacity whose greedy pass needs ≤ {days} days."}


@gen("alg.search_answer")
def search_bounds(r):
    return mc(r, "When binary-searching the smallest camel capacity that works, what are the right lo and hi?",
              "lo = the heaviest load, hi = the total of all loads",
              ["lo = 0, hi = the number of loads", "lo = the lightest load, hi = the heaviest load",
               "lo = 1, hi = the number of days", "lo = the average load, hi = the heaviest load"],
              "Below the heaviest load, that load can never be carried; at the total, one day carries "
              "everything. The answer is always in between.")


MERGE_SRC = '''
def merge(left, right):
    out = []
    i = j = 0
    while i < len(left) and j < len(right):
        if left[i] <= right[j]:
            out.append(left[i])
            i += 1
        else:
            out.append(right[j])
            j += 1
    return out + left[i:] + right[j:]
'''


@gen("alg.sorting")
def trace_merge_step(r):
    left = sorted(r.randint(0, 20) for _ in range(r.randint(2, 4)))
    right = sorted(r.randint(0, 20) for _ in range(r.randint(2, 4)))
    k = r.randint(2, len(left) + len(right) - 1)
    ans = run_src(MERGE_SRC, "merge", left, right)[:k]
    return {"type": "trace", "difficulty": 1, "code": MERGE_SRC.strip(),
            "prompt": f"merge({pyshow(left)}, {pyshow(right)}): what are the first {k} items of the result? "
                      f"(comma-separated)",
            "answers": listing(ans),
            "explanation": f"Compare the two fronts and take the smaller each time: {pyshow(ans)}."}


@gen("alg.sorting")
def trace_inversions(r):
    a = [r.randint(0, 9) for _ in range(r.randint(4, 6))]
    ans = model("count_inversions", a)
    return {"type": "trace", "difficulty": 2,
            "prompt": f"How many pairs (i, j) with i < j have nums[i] > nums[j], for nums = {pyshow(a)}?",
            "answers": [str(ans)],
            "explanation": f"Count, for each item, the smaller items AFTER it (equal ones don't count): {ans}."}


@gen("alg.sorting")
def sort_facts(r):
    fact, ans, why = r.choice([
        ("Which sort is O(n log n) even in its WORST case?", "Merge sort",
         "Merge sort always splits in half. Quicksort's worst case (bad pivots every time) is O(n²)."),
        ("Which sort can hit O(n²) when its pivots keep landing at the ends?", "Quicksort",
         "If every pivot is the smallest or largest item, each partition only removes one item."),
        ("Which sort needs O(n) extra memory for the merging?", "Merge sort",
         "It merges into a new list. Quicksort and heapsort sort in place."),
        ("Which sort is O(n + k), where every value is a whole number from 0 to k?", "Counting sort",
         "It counts each value in an array of size k + 1, then writes them out. No comparisons at all."),
        ("Which simple sort is O(n²) but very fast on lists that are already nearly sorted?", "Insertion sort",
         "Each item only moves as far as it's out of place, so a nearly sorted list is close to O(n)."),
    ])
    return mc(r, fact, ans, ["Merge sort", "Quicksort", "Counting sort", "Insertion sort", "Selection sort"], why)


@gen("alg.stability")
def trace_stable(r):
    names = r.sample(["Asha", "Bel", "Cyr", "Dov", "Ela", "Fen", "Gil"], r.randint(4, 6))
    recs = [[n, r.randint(1, 3)] for n in names]
    ans = [n for n, _ in model("sort_by_rank", recs)]
    return {"type": "trace", "difficulty": 2,
            "prompt": f"sorted(caravans, key=lambda c: -c[1]) on {pyshow(recs)}. List the names in the result, "
                      f"in order. (comma-separated)",
            "answers": listing(ans) + [", ".join(f"'{n}'" for n in ans)],
            "explanation": f"Highest rank first; Python's sort is stable, so equal ranks keep their arrival "
                           f"order: {', '.join(ans)}."}


@gen("alg.stability")
def trace_counting(r):
    a = [r.randint(0, 4) for _ in range(r.randint(6, 9))]
    counts = [a.count(v) for v in range(5)]
    return {"type": "trace", "difficulty": 1,
            "prompt": f"Counting sort on {pyshow(a)} (values 0 to 4) first builds counts, where counts[v] is how "
                      f"many times v appears. What is counts? (comma-separated)",
            "answers": listing(counts),
            "explanation": f"counts = {pyshow(counts)}. Writing each v out counts[v] times gives the sorted list "
                           f"in O(n + k)."}


@gen("alg.stability")
def stable_or_not(r):
    algo, stable = r.choice([("merge sort", True), ("Python's sorted()", True), ("insertion sort", True),
                             ("quicksort (the usual in-place version)", False), ("heapsort", False),
                             ("selection sort (swapping)", False)])
    ans = "Stable" if stable else "Not stable"
    return mc(r, f"Is {algo} stable? (Do equal items keep their original order?)", ans,
              ["Stable", "Not stable"],
              f"{algo[0].upper() + algo[1:]} is {'stable: it never jumps an item over an equal one' if stable else 'not stable: its long-distance swaps can jump an item over an equal one'}.",
              n=2)


@gen("alg.sort_first")
def trace_gap(r):
    t = r.sample(range(0, 60), r.randint(4, 6))
    ans = model("smallest_gap", t)
    return {"type": "trace", "difficulty": 1,
            "prompt": f"Arrivals at minutes {pyshow(t)}. What's the smallest gap between any two arrivals?",
            "answers": [str(ans)],
            "explanation": f"Sorted: {pyshow(sorted(t))}. The closest pair are neighbours: gap {ans}."}


@gen("alg.sort_first")
def trace_rafts(r):
    lim = r.randint(5, 9)
    w = [r.randint(1, lim) for _ in range(r.randint(4, 7))]
    ans = model("fewest_rafts", w, lim)
    return {"type": "trace", "difficulty": 2,
            "prompt": f"Rafts carry at most two travellers, weighing at most {lim} together. Weights "
                      f"{pyshow(w)}: the fewest rafts?",
            "answers": [str(ans)],
            "explanation": f"Sorted: {pyshow(sorted(w))}. The heaviest goes each time, with the lightest when "
                           f"they fit: {ans} rafts."}


@gen("alg.intervals")
def trace_merge_bookings(r):
    b = [sorted([r.randint(0, 15), r.randint(0, 15)]) for _ in range(r.randint(3, 5))]
    ans = model("merge_bookings", b)
    flat = ", ".join(f"[{s}, {e}]" for s, e in ans)
    return {"type": "trace", "difficulty": 2,
            "prompt": f"merge_bookings({pyshow(b)}): how many bookings are left after merging every overlap "
                      f"(touching counts)?",
            "answers": [str(len(ans))],
            "explanation": f"Sorted by start and swept: {flat}."}


@gen("alg.intervals")
def trace_rooms(r):
    stays = [(lambda s: [s, s + r.randint(1, 6)])(r.randint(0, 10)) for _ in range(r.randint(3, 5))]
    ans = model("rooms_needed", stays)
    return {"type": "trace", "difficulty": 2,
            "prompt": f"Stays {pyshow(stays)} as [arrive, leave]. A room freed at time t can take a guest "
                      f"arriving at t. The fewest rooms?",
            "answers": [str(ans)],
            "explanation": f"Sweep through time: the most guests in at once is {ans}."}
