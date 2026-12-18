"""Build a printable study guide and week-by-week plan from the game's own content.

usage: python -m tools.study_guide out.html
Every concept's lesson, plus up to two worked questions with the reasoning
behind the right answer and the wrong ones. Print the HTML to PDF with a browser.
"""
from __future__ import annotations

import html
import math
import sys
from pathlib import Path

from game.learning.content import load_content

ORDER = ["linux", "sd", "alg", "ops"]
WEEK_LIMIT = 13  # concepts in one week, about an hour a day for five days
PRINTABLE = ("mc", "multi", "shell", "fill", "estimate", "trace", "order", "complexity", "fix")
RECOGNISE = ("mc", "multi", "fix", "order")
HANDS_ON = ("shell", "fill", "estimate", "trace", "complexity")
REGION_WHY = {
    "linux": "The command line is where every other skill here gets used: servers, containers and pipelines all run on Linux. "
             "Learn to move around, read files, chain tools with pipes, control processes and write small scripts.",
    "sd": "Systems design is reasoning about load: how many requests, how fast, what breaks when a machine dies, and what it costs. "
          "The numbers matter more than the box names.",
    "alg": "Algorithms here are about reading the cost of code and knowing a handful of patterns well: hashing, prefix sums, "
           "two pointers and sliding windows solve a large share of everyday problems.",
    "ops": "DevOps ties it together: version control, builds and tests, containers, pipelines, infrastructure as code, "
           "orchestration, observability and security, in the order a real team adopts them.",
}

e = html.escape


def pick_questions(chs):
    """Up to two worked examples: one to recognise the idea, one to do it by hand."""
    usable = [c for c in chs if c.type in PRINTABLE and not c.id.startswith("scn")]
    usable.sort(key=lambda c: (c.difficulty, -len(c.data.get("wrong_explanations", {}) or {}), c.id))
    out = []
    for group in (RECOGNISE, HANDS_ON):
        for c in usable:
            if c.type in group:
                out.append(c)
                break
    if not out and usable:
        out.append(usable[0])
    return out


def answer_html(ch) -> str:
    d = ch.data
    t = ch.type
    parts = []
    if t in ("mc", "multi", "fix"):
        opts = d.get("options") or d.get("fixes") or []
        if t == "mc":
            right = {opts[d["answer"]]} if isinstance(d.get("answer"), int) else {d.get("answer")}
        elif t == "multi":
            right = set(d.get("answers", []))
        else:
            right = {d.get("answer")}
        if t == "fix" and d.get("code"):
            parts.append(f"<pre>{e(d['code'])}</pre><p class=small>The bug is on line {d.get('bug_line')}.</p>")
        items = "".join(f"<li class={'right' if o in right else 'wrong'}><code>{e(str(o))}</code>"
                        f"{' <b>&#10003;</b>' if o in right else ''}</li>" for o in opts)
        parts.append(f"<ul class=opts>{items}</ul>")
        wrong = d.get("wrong_explanations") or {}
        if wrong:
            parts.append("<p class=label>Why the others are wrong</p><ul class=why>"
                         + "".join(f"<li><code>{e(str(k))}</code>: {e(v)}</li>" for k, v in wrong.items()) + "</ul>")
    elif t == "shell":
        ex = d.get("accepted_examples") or []
        parts.append(f"<p class=label>A command that works</p><pre>$ {e(str(ex[0]))}</pre>" if ex else "")
        if len(ex) > 1:
            parts.append("<p class=small>Also accepted: " + ", ".join(f"<code>{e(str(x))}</code>" for x in ex[1:4]) + "</p>")
    elif t in ("fill", "trace", "complexity"):
        if t == "trace" and d.get("code"):
            parts.append(f"<pre>{e(d['code'])}</pre>")
        ans = d.get("answers") or []
        if t == "complexity":
            ans = [f"O({a})" for a in ans]
        parts.append(f"<p class=label>Answer</p><p><code>{e(str(ans[0]))}</code>"
                     + (" (also: " + ", ".join(f"<code>{e(str(a))}</code>" for a in ans[1:3]) + ")" if len(ans) > 1 else "") + "</p>")
    elif t == "order":
        parts.append("<p class=label>Correct order</p><ol class=order>" + "".join(f"<li><code>{e(str(i))}</code></li>" for i in d["items"]) + "</ol>")
    elif t == "estimate":
        parts.append(f"<p class=label>Answer</p><p><b>{e(str(d['answer']))} {e(str(d.get('unit', '')))}</b> "
                     f"(within {int(d.get('tolerance', 0) * 100)}% counts)</p>")
    return "".join(parts)


KIND = {"mc": "Choose one", "multi": "Choose all that apply", "shell": "Type the command", "fill": "Fill in the blank",
        "estimate": "Estimate", "trace": "Trace the code", "order": "Put in order", "complexity": "Name the Big-O",
        "fix": "Find the fix"}


def question_html(ch, n) -> str:
    hint = f"<p class=hint><b>Hint:</b> {e(ch.hint)}</p>" if ch.hint else ""
    expl = f"<div class=explain><b>Why:</b> {e(ch.explanation)}</div>" if ch.explanation else ""
    return (f"<div class=q><p class=qhead>Worked question {n} &middot; {KIND[ch.type]}</p>"
            f"<p class=prompt>{e(ch.prompt)}</p>{hint}{answer_html(ch)}{expl}</div>")


def build(out: Path):
    c = load_content(Path("content"))
    weeks = []
    for rid in ORDER:
        r = c.regions[rid]
        cur = []
        for t in r.tiers:
            if cur and sum(len(x.concepts) for x in cur) + len(t.concepts) > WEEK_LIMIT:
                weeks.append((r, cur))
                cur = []
            cur.append(t)
        if cur:
            weeks.append((r, cur))

    total_q = 0
    plan_rows, body = [], []
    region_seen = set()
    for wi, (r, tiers) in enumerate(weeks, 1):
        concepts = [c.concepts[cid] for t in tiers for cid in t.concepts]
        per_day = math.ceil(len(concepts) / 4)
        days = [concepts[i:i + per_day] for i in range(0, len(concepts), per_day)]
        plan_rows.append(f"<tr><td>Week {wi}</td><td>{e(r.name)}</td><td>{'<br>'.join(e(t.name) for t in tiers)}</td>"
                         f"<td>{len(concepts)}</td></tr>")
        if r.id not in region_seen:
            region_seen.add(r.id)
            body.append(f"<h1 class=region>{e(r.name)}</h1><p class=why-region>{e(REGION_WHY[r.id])}</p>")
        sched = "".join(f"<li><b>Day {di}:</b> " + ", ".join(e(x.name) for x in day) + "</li>" for di, day in enumerate(days, 1))
        sched += (f"<li><b>Day {len(days) + 1}:</b> review. Open the Atlas of Mastery, replay anything marked "
                  f"<i>Learning</i> or <i>Due</i>, then take on the tier's boss or trial.</li>")
        body.append(f"<section class=week><h2>Week {wi}: {' + '.join(e(t.name) for t in tiers)}</h2>"
                    f"<ul class=sched>{sched}</ul></section>")
        for co in concepts:
            qs = pick_questions(c.challenges_for(co.id) if callable(getattr(c, "challenges_for", None))
                                else [x for x in c.challenges.values() if x.concept == co.id])
            total_q += len(qs)
            body.append(
                f"<article class=concept><h3>{e(co.name)}</h3><p class=summary>{e(co.summary)}</p>"
                f"<details open><summary>Lesson</summary><pre class=lesson>{e(co.lesson.strip())}</pre></details>"
                + "".join(question_html(q, i) for i, q in enumerate(qs, 1))
                + "<p class=check>Check yourself: explain this idea in two sentences without looking, then do one question in the game.</p>"
                "</article>")

    n_concepts = sum(len(t.concepts) for r in c.regions.values() for t in r.tiers)
    doc = f"""<!DOCTYPE html><html><head><meta charset=utf-8><title>Shell &amp; Spire Study Guide</title>
<style>
@page {{ size: A4; margin: 16mm 15mm; }}
body {{ font-family: "Segoe UI", system-ui, sans-serif; color: #1f1d2b; font-size: 10.5pt; line-height: 1.45; }}
h1 {{ font-size: 24pt; margin: 0 0 6px; color: #2b2266; }}
h1.region {{ page-break-before: always; border-bottom: 3px solid #6a5acd; padding-bottom: 4px; }}
h2 {{ font-size: 15pt; color: #3c2f8f; margin: 18px 0 6px; }}
h3 {{ font-size: 12.5pt; margin: 0 0 2px; color: #222; }}
.cover {{ height: 255mm; display: flex; flex-direction: column; justify-content: center; }}
.cover p {{ font-size: 12pt; max-width: 150mm; }}
.week {{ background: #f1effa; border-left: 4px solid #6a5acd; padding: 6px 12px; margin: 14px 0; page-break-inside: avoid; }}
.sched {{ margin: 4px 0; padding-left: 18px; }}
.concept {{ border-top: 1px solid #d8d4ea; padding: 10px 0 6px; }}
.summary {{ color: #4a4560; margin: 0 0 6px; font-style: italic; }}
details summary {{ font-weight: 600; color: #6a5acd; }}
pre {{ font-family: Consolas, monospace; font-size: 9pt; background: #f7f6fb; border: 1px solid #e3e0f0; padding: 6px 8px;
       white-space: pre-wrap; margin: 4px 0; page-break-inside: avoid; }}
code {{ font-family: Consolas, monospace; font-size: 9.2pt; background: #f1effa; padding: 0 3px; border-radius: 3px; }}
.q {{ margin: 8px 0 4px 0; padding: 6px 10px; border: 1px solid #e3e0f0; border-radius: 6px; page-break-inside: avoid; }}
.qhead {{ margin: 0; font-size: 8.5pt; text-transform: uppercase; letter-spacing: .05em; color: #8a84a8; }}
.prompt {{ margin: 2px 0 6px; font-weight: 600; }}
.opts {{ list-style: none; padding-left: 0; margin: 2px 0; }}
.opts li {{ margin: 1px 0; }}
.opts li.right code {{ background: #d9f2dc; }}
.opts li.right b {{ color: #2e8b3e; }}
.label {{ margin: 6px 0 2px; font-size: 9pt; font-weight: 600; color: #555; }}
.why {{ margin: 0; padding-left: 18px; font-size: 9.6pt; }}
.explain {{ background: #fff7e0; border-left: 3px solid #e8b53a; padding: 4px 8px; margin-top: 6px; }}
.hint {{ font-size: 9.5pt; color: #555; margin: 0 0 4px; }}
.small {{ font-size: 9pt; color: #666; margin: 2px 0; }}
.check {{ font-size: 9pt; color: #6a5acd; margin: 6px 0 0; }}
table {{ border-collapse: collapse; width: 100%; font-size: 9.5pt; }}
td, th {{ border: 1px solid #d8d4ea; padding: 4px 6px; vertical-align: top; text-align: left; }}
th {{ background: #ece9f8; }}
.method li {{ margin: 3px 0; }}
.why-region {{ font-size: 11pt; }}
</style></head><body>
<div class=cover>
<h1>Shell &amp; Spire<br>Study Guide and Plan</h1>
<p>A {len(weeks)}-week plan through all four realms: Linux, systems design, algorithms and DevOps.
It covers {n_concepts} concepts, each with its lesson from the game and {total_q} worked questions in all,
with the reasoning behind each answer.</p>
<p>Pace: about an hour a day, five days a week. Going faster is fine; just keep the review day.</p>
</div>
<h1>How to study with this guide</h1>
<ol class=method>
<li><b>Read the lesson first</b> (here, or in the game's Codex). Say the idea out loud in your own words.</li>
<li><b>Try the worked question before reading the answer.</b> Cover the answer, commit to a choice, then check the <i>Why</i>.
Read why the wrong options are wrong: that is where most of the learning is.</li>
<li><b>Then play the tier.</b> The game's questions are new each time, so you practise the idea, not memorise one answer.</li>
<li><b>Review day.</b> The Atlas of Mastery shows each concept as Learning, Familiar, Proficient or Mastered, and marks what is due.
The game brings back what you missed sooner, so a short review beats a long cram.</li>
<li><b>Use hints, not answers.</b> A hint costs a little, but it leaves the thinking to you.</li>
<li><b>Type real commands.</b> For the Linux and DevOps weeks, try the shell answers in a real terminal too.</li>
</ol>
<h2>The plan at a glance</h2>
<table><tr><th>Week</th><th>Realm</th><th>Tiers</th><th>Concepts</th></tr>{''.join(plan_rows)}</table>
{''.join(body)}
<p class=small style="margin-top:20px">Generated from the game's content by tools/study_guide.py.</p>
</body></html>"""
    out.write_text(doc, encoding="utf-8")
    print(f"wrote {out}: {len(weeks)} weeks, {n_concepts} concepts, {total_q} worked questions")


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else "study_guide.html"))
