"""Generated challenges, estimation and the design simulation."""
import random

import pytest

from game.learning import designsim as D
from game.learning import generators, judge, session
from game.learning.content import challenge_from_raw
from game.learning.shell import build_fs, judge_line


def test_every_generator_makes_varied_challenges():
    for concept, name, _ in generators.all_generators():
        seen = set()
        for s in range(25):
            ch = generators.generate(concept, random.Random(s), name=name)
            d = ch.data
            seen.add((ch.prompt, ch.code, str(d.get("options")), str(d.get("answer")), str(d.get("answers")),
                      str(d.get("items")), str(d.get("setup"))))
        if ch.type in ("code", "parsons"):
            continue  # a problem's hidden tests are freshly random on every run instead
        assert len(seen) >= 3, f"{concept}.{name} barely varies"


def test_generated_ids_are_marked():
    ch = generators.generate("linux.perm.chmod_octal", random.Random(1))
    assert ch.generated and ch.id.startswith("gen.linux.perm.chmod_octal.")


def test_symbolic_fill_accepts_any_valid_spec():
    raw = {"id": "t", "concept": "linux.perm.chmod_symbolic", "type": "fill", "prompt": "p", "explanation": "e",
           "answers": ["u+x"], "symbolic": {"from": "644", "to": "744"}}
    ch = challenge_from_raw(raw)
    assert judge.check_fill(ch, "u+x")[0]
    assert judge.check_fill(ch, "u=rwx")[0]
    assert not judge.check_fill(ch, "a+x")[0]
    assert not judge.check_fill(ch, "banana")[0]


def test_relative_only_and_forbid_octal():
    fs = build_fs({"cwd": "/home/hero/a", "dirs": ["/home/hero/b"]})
    check = {"cwd": "/home/hero/b", "relative_only": True}
    assert judge_line(fs, check, "cd /home/hero/b")[0] == "wrong"
    fs = build_fs({"cwd": "/home/hero/a", "dirs": ["/home/hero/b"]})
    assert judge_line(fs, check, "cd ../b")[0] == "correct"
    fs = build_fs({"cwd": "/home/hero", "files": {"/home/hero/x.sh": {"content": "", "mode": "644"}}})
    check = {"mode": {"/home/hero/x.sh": "744"}, "forbid_octal": True}
    assert judge_line(fs, check, "chmod 744 x.sh")[0] == "wrong"
    assert judge_line(fs, check, "chmod u+x x.sh")[0] == "correct"


@pytest.mark.parametrize("text,value", [
    ("1200", 1200), ("1,200", 1200), ("1.2k", 1200), ("3 million", 3e6), ("2e6", 2e6),
    ("500GB", 5e11), ("2 TB", 2e12), ("12%", 0.12), ("40 req/s", 40), ("0.25", 0.25),
])
def test_parse_number(text, value):
    assert judge.parse_number(text) == pytest.approx(value)


def test_estimate_tolerance():
    ch = challenge_from_raw({"id": "t", "concept": "sd.estimation", "type": "estimate", "prompt": "p",
                             "explanation": "e", "answer": 1000})
    assert judge.check_estimate(ch, "1k")[0]
    assert judge.check_estimate(ch, "1400")[0]
    assert not judge.check_estimate(ch, "1600")[0]
    ok, why = judge.check_estimate(ch, "100000")
    assert not ok and "magnitude" in why
    assert not judge.check_estimate(ch, "lots")[0]


def test_design_simulation_shapes():
    spec = D.Spec(peak_rps=1000, survive_failure=True, palette=["lb", "app"], budget=99)
    # more servers without a load balancer don't help
    assert D.run(spec, D.Design(app=6)).error == D.run(spec, D.Design(app=1)).error > 0
    # with a load balancer, enough servers clear the load
    assert D.run(spec, D.Design(lb=True, app=4)).error == 0
    # exactly enough servers fail the "one dies" test; one spare passes
    assert D.run(spec, D.Design(lb=True, app=3), failure=True).error > 0
    assert D.evaluate(spec, D.Design(lb=True, app=4)).ok
    # a CDN takes static traffic off the app tier
    s2 = D.Spec(peak_rps=2000, static_ratio=0.5, palette=["cdn", "lb", "app"])
    a = next(t for t in D.run(s2, D.Design(lb=True, app=3)).tiers if t.name == "app")
    b = next(t for t in D.run(s2, D.Design(cdn=True, lb=True, app=3)).tiers if t.name == "app")
    assert b.load == a.load / 2


def test_design_hints_name_the_problem():
    spec = D.Spec(peak_rps=1500, static_ratio=0.6, palette=["cdn", "lb", "app"], budget=20)
    rep = D.evaluate(spec, D.Design(app=5))
    assert not rep.ok
    text = " ".join(rep.hints)
    assert "load balancer" in text and "CDN" in text


def test_pick_challenge_mixes_generated(app_content):
    rng = random.Random(3)
    picks = [session.pick_challenge(app_content, "linux.perm.chmod_octal", "recall", rng=rng) for _ in range(60)]
    gen = sum(1 for c in picks if c.generated)
    assert 20 < gen < 55  # mostly fresh questions, still some hand-written ones
    assert all(c.is_recall for c in picks)
    skill = [session.pick_challenge(app_content, "sd.load_balancer", "skill", rng=rng) for _ in range(30)]
    assert any(c.type == "design" for c in skill)


def test_sd_concepts_all_have_material(app_content):
    for cid, c in app_content.concepts.items():
        if c.region == "sd":
            assert cid in generators.GENERATORS, cid
            assert app_content.challenges_for(cid), cid
