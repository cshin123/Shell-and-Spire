import random

from game import saveio
from game.config import CONTENT_DIR
from game.learning import judge, session
from game.learning.content import load_content
from game.state import GameState
from tools.validate_content import validate


def test_content_is_valid():
    assert validate() == []


def test_both_regions_have_their_hand_written_core():
    c = load_content(CONTENT_DIR)
    for region, n_concepts, n_min in (("linux", 58, 140), ("sd", 42, 54), ("ops", 69, 260)):
        concepts = c.region_concepts(region)
        regular = [ch for ch in c.challenges.values() if not ch.data.get("scenario") and ch.concept in concepts]
        assert len(concepts) == n_concepts
        assert len(regular) >= n_min


def test_judges():
    c = load_content(CONTENT_DIR)
    mc = c.challenges["linux.fs.hierarchy.001"]
    assert judge.check_mc(mc, "/etc")[0]
    ok, why = judge.check_mc(mc, "/var")
    assert not ok and "logs" in why
    fill = c.challenges["linux.perm.chmod_octal.001"]
    assert judge.check_fill(fill, " 600 ")[0]
    ok, why = judge.check_fill(fill, "644")
    assert not ok and "READ" in why
    order = c.challenges["linux.perm.rwx.003"]
    assert judge.check_order(order, ["owner (u)", "group (g)", "others (o)"])[0]


def test_concept_picking_prefers_due():
    c = load_content(CONTENT_DIR)
    st = GameState.new("T", "rootholm", 1, 1)
    ids = ["linux.fs.paths", "linux.nav.ls"]
    for cid in ids:
        st.card(cid).first_seen = 0
        st.card(cid).graduated = True
    st.card("linux.fs.paths").due = 0          # due
    st.card("linux.nav.ls").due = 10 ** 12     # far future
    rng = random.Random(1)
    picks = [session.pick_concept(st, ids, now=100, rng=rng) for _ in range(200)]
    assert picks.count("linux.fs.paths") > 150
    ch = session.pick_challenge(c, "linux.fs.paths", "recall", rng=rng)
    assert ch.is_recall


def test_grades():
    assert session.grade_for(True, True, False) == "good"
    assert session.grade_for(True, True, True) == "hard"
    assert session.grade_for(False, True, False) == "again"


def test_level_up_and_items():
    st = GameState.new("T", "rootholm", 1, 1)
    msgs = st.gain_xp(25)
    assert st.level == 2 and msgs
    st.add_item("potion", 2)
    assert st.use_item("potion") and st.inventory["potion"] == 4


def test_save_roundtrip_backups_and_codes(tmp_path):
    settings = saveio.Settings(tmp_path / "settings.json")
    settings.save_dir = str(tmp_path / "saves")
    st = GameState.new("Rin", "rootholm", 3, 4)
    st.card("linux.fs.paths").attempts = 3
    st.set("maren_joined")
    for _ in range(7):
        saveio.save(st, settings)
    loaded = saveio.load(settings)
    assert loaded.name == "Rin" and loaded.has("maren_joined")
    assert loaded.cards["linux.fs.paths"].attempts == 3
    assert len(list((tmp_path / "saves" / "backups").glob("*.json"))) <= saveio.MAX_BACKUPS
    meta = saveio.peek(settings)
    assert meta["name"] == "Rin" and not meta["from_other_device"]
    code = saveio.export_code(st)
    again = saveio.import_code(code)
    assert again.to_dict()["cards"] == st.to_dict()["cards"]
