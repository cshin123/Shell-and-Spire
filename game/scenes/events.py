"""Scripts for NPCs and world objects. Each is a generator run by common.Runner."""
from __future__ import annotations

import math
import random
import time

from .. import saveio
from ..learning import session, srs
from ..state import Member



def _the(name: str) -> str:
    """'the Idle Crane', but 'The Rusted Portcullis' as it is."""
    return name if name.startswith("The ") else "the " + name

def _fmt_wait(seconds: float) -> str:
    if seconds < 60:
        return "under a minute"
    if seconds < 3600:
        return f"{int(seconds // 60)} min"
    if seconds < 86400:
        return f"{seconds / 3600:.1f} h"
    return f"{seconds / 86400:.1f} days"


def try_save(app) -> str:
    try:
        path = saveio.save(app.state, app.settings)
        return f"Journey saved. ({path.parent})"
    except OSError as e:
        return f"Could not save: {e}"


# ---------------------------------------------------------------- NPCs
def npc_script(app, explore, npc):
    action = npc.get("action", "talk")
    name = npc["name"]
    st = app.state
    if action == "talk":
        yield ("say", npc.get("lines", ["..."]), name)
    elif action == "mentor":
        yield from mentor(app, explore, name)
    elif action == "inn":
        pick = yield ("choice", "Welcome, traveler. A warm bed is 10 gold. You'll wake fully rested, "
                                "and your journey will be recorded (saved).", ["Rest (10 gold)", "No thanks"], name)
        if pick == 0:
            if st.gold < 10:
                yield ("say", ["Ah... you're short on coin. Come back when you've hunted a bit."], name)
            else:
                st.gold -= 10
                st.heal_all()
                app.audio.play("heal")
                yield ("say", ["You sleep soundly. HP and Focus restored.", try_save(app)], None)
    elif action == "shop":
        yield from shop(app, npc)
    elif action == "recruit":
        yield from recruit(app, npc)
    elif action == "quest":
        yield from quest(app, npc)
    elif action == "trials":
        yield from forge_trials(app, npc)


def forge_trials(app, npc):
    """The Real Forge Trials (opens once the Broken Conveyor falls)."""
    from .trials import TrialScene
    name = npc["name"]
    st = app.state
    if not st.has("boss_broken_conveyor_defeated"):
        yield ("say", ["I test Forgewrights. Real ones, with real tools, not the ghosts of tools the isles use.",
                       "But not while the Great Conveyor is still red. Mend it first, then come and see me."], name)
        return
    if not st.has("met_forge_trials"):
        st.set("met_forge_trials")
        yield ("say", ["You mended the Conveyor. Everyone's talking about it. Now: was that skill, or was it the isles?",
                       "I keep three trials. Each one you do on your own machine, outside these isles, with the real "
                       "docker, a real GitHub workflow, and, once you've passed the Hive Gate, a real cluster.",
                       "I'll put a small app in a folder for you: Tallow Scales, the Port's weighing service. "
                       "You ship it. Then come back, and I'll check the real thing."], name)
    yield ("scene", TrialScene(app, name))


RECRUITS = {
    "maren": {
        "name": "Maren", "hp": 34, "fp": 14, "robe": [40, 110, 90],
        "lines": [
            "You're the one Thessaly told me about? Good. I'm Maren, the last Warden of Roots in Rootholm.",
            "The Hollow Directory won't open to just anyone. Its halls answer to the old tongue: the shell.",
            "I'll come with you. In battle, call on my Root Incantation and I'll chant with you. "
            "And when the halls block our way, assign me to the obstacle. I'll find the words, "
            "but YOU will have to speak them.",
        ]},
    "sefa": {
        "name": "Sefa", "hp": 28, "fp": 20, "robe": [40, 128, 128],
        "lines": [
            "You're staring at the stair. Everyone does. It's buried in glyphs, and the glyphs are procedures.",
            "I'm Sefa. I read them. The Cipherwrights wrote every one of these engines, and most of them still "
            "run, if you know what they're asking.",
            "Since the Sundering they've gone strange. Loops that never end. Engines that check every pair of "
            "everything, forever. And the Mirage Engine, deep in the Colonnades, timing every procedure it sees.",
            "Take me with you. In battle, call my Recurrence: I'll read the pattern, and you'll trace it or write it. "
            "When a glyph-lock bars the way, assign me. I'll read the procedure aloud; you find what it does, or "
            "what's wrong with it.",
            "And when you write code down there, it's REAL code. The engines run it. They don't care how it looks, "
            "only whether it's right, and fast enough.",
        ],
    },
    "bryn": {
        "name": "Bryn", "hp": 36, "fp": 16, "robe": [120, 84, 56],
        "lines": [
            "Mind the sparks. You're the Warden who woke the Keep? Then you know what a stalled thing looks like.",
            "I'm Bryn Ashlock, Forgewright of Port Tallow. Everything on these isles is built, tested, crated and "
            "shipped down the Great Conveyor. Or it was.",
            "Since the Sundering, nobody can say which ledger is the true one, builds pass on Monday and fail on "
            "Friday, the crates come out twice the size they went in, and the Conveyor's been red for a month.",
            "Come with me. In battle, call my Temper: we'll shape a config or a pipeline together, and it had better "
            "hold. When a conveyor jams or a ferry runs aground, assign me. I'll find the fault. YOU fix it.",
            "And one rule of the Forge: if it only works on your machine, it doesn't work.",
        ]},
    "ilias": {
        "name": "Ilias", "hp": 30, "fp": 18, "robe": [70, 96, 132],
        "lines": [
            "A Warden from the Rootlands? In the Spire? Huh. You'll want to keep your voice down.",
            "I'm Ilias. I was an Architect here, until I told the Council their Gatehouse would fall "
            "the first time the whole city knocked at once. They didn't like the arithmetic. So: exile.",
            "Now the Thronging Tide is battering that very gate, and the Council has sealed itself inside.",
            "The Spire doesn't answer to incantations. It answers to DESIGNS: how many, how big, what goes "
            "where, and what happens when something breaks.",
            "Take me with you. In battle, call my Blueprint and we'll draft one together. When something's "
            "broken, assign me and I'll lay out the parts. You decide how to put them together.",
        ],
    },
}


def recruit(app, npc):
    st = app.state
    rid = npc["id"]
    info = RECRUITS.get(rid, {"name": npc["name"], "hp": 30, "fp": 12, "lines": ["I'll come with you."]})
    yield ("say", info["lines"], npc["name"])
    st.party.append(Member(rid, info["name"], info["hp"], info["hp"], info["fp"], info["fp"],
                           list(npc.get("robe", info.get("robe", [100, 100, 100])))))
    m = st.member(rid)
    for _ in range(st.level - 1):
        m.max_hp += 6
        m.max_fp += 2
    m.hp, m.fp = m.max_hp, m.max_fp
    st.set(f"{rid}_joined")
    app.audio.play("levelup")
    yield ("say", [f"{info['name']} joins your party!"], None)


def mentor(app, explore, name):
    st = app.state
    if not st.has("met_thessaly"):
        st.set("met_thessaly")
        yield ("say", [
            "So. You came.",
            "I am Thessaly, the last Lorekeeper. I remember the old tongues, but my voice is too weak to command the Lattice now.",
            "Yours isn't. Every creature in the Hollow is a piece of forgotten knowledge. Answer what they ask and they come undone.",
            "Whenever you meet something new, I will teach it to you first. If you answer wrong, you'll be hurt, "
            "but I'll explain why and let you try again. That is how Wardens learned.",
            "And the knowledge you've seen will come back to you, again and again, just as it starts to fade. Let it.",
            "Take this Echo Stone. Use it in battle to hear a lesson again.",
            "Maren waits by the mouth of the Hollow, north of the village. Go.",
        ], name)
        st.add_item("echo", 1)
        app.audio.play("item")
        yield ("say", ["You received an Echo Stone."], None)
    while True:
        pick = yield ("choice", "What do you seek, Warden?",
                      ["Lessons (the Codex)", "My progress (the Atlas)", "What should I do next?", "Farewell"], name)
        if pick == 0:
            from .menus import CodexScene
            yield ("scene", CodexScene(app))
        elif pick == 1:
            from .menus import AtlasScene
            yield ("scene", AtlasScene(app))
        elif pick == 2:
            yield ("say", advice(app, explore.map.data.get("region", "linux")), name)
        else:
            return


# Per region: who you need, which tiers the big gate checks, and what to say.
# Per region: who you need, then the stages in order (which tiers each gate checks, the flag that
# means the stage is done, and what to say). Advice talks about the first stage not yet done.
REGION_GUIDE = {
    "linux": {
        "companion": "maren", "find": "Find Maren at the mouth of the Hollow, to the north. You must not go in alone.",
        "done": "The Kernel's Heart beats again, and the Rootlands know you, from the root to the Heart. Keep your "
                "knowledge fresh: return when the Board calls. The Spire and the Wastes still need a Warden.",
        "stages": [
            {"tiers": ["linux.t1", "linux.t2"], "flag": "boss_gatekeeper_defeated", "gate": "the Vault Gate",
             "ready": "Your knowledge is strong enough for the Vault Gate. Face the Gatekeeper, in the deepest hall.",
             "deeper": "Go deeper into the Hollow."},
            {"tiers": ["linux.t3"], "flag": "cleared_channel_gate", "gate": "the Weir Gate",
             "ready": "You know the streams well enough for the Weir Gate. Beyond it, a stair leads down to the Barrows.",
             "deeper": "The stair behind the Gatekeeper's hall leads down to the Flowing Channels. "
                       "(The south road to the Spire is open too, whenever you like.)"},
            {"tiers": ["linux.t3", "linux.t4"], "flag": "boss_hydra_of_forks_defeated", "gate": "the Mound Gate",
             "ready": "You're ready for the Mound Gate. The Hydra of Forks waits inside: pipes, PIDs, signals and "
                      "zombies. Rest first.",
             "deeper": "The Restless Barrows, below the Channels, hold the rest."},
            {"tiers": ["linux.t5"], "flag": "cleared_scriptorium_gate", "gate": "the Lectern Gate",
             "ready": "You write scripts well enough for the Lectern Gate. Beyond it, the stair climbs to the Keep.",
             "deeper": "The Scriptorium of the Wardens, up the stair behind the Hydra's mound, holds them."},
            {"tiers": ["linux.t5", "linux.t6"], "flag": "boss_unwaking_daemon_defeated", "gate": "the Daemon Gate",
             "ready": "You're ready for the Daemon Gate. The Unwaking Daemon stands within: read its log, fix its "
                      "config, free its port, wake it. Rest first.",
             "deeper": "The Keep of Daemons, above the Scriptorium, holds the rest."},
            {"tiers": ["linux.t7"], "flag": "cleared_towers_gate", "gate": "the Mast Gate",
             "ready": "You know the network well enough for the Mast Gate. Beyond it, a stair goes down to the Strata.",
             "deeper": "The Signal Towers, up the stair behind the Daemon, hold them."},
            {"tiers": ["linux.t8"], "flag": "cleared_strata_gate", "gate": "the Seam Gate",
             "ready": "You know disks and links well enough for the Seam Gate. The Kernel's Heart lies below it.",
             "deeper": "The Deep Strata, below the Towers, hold them."},
            {"tiers": ["linux.t8", "linux.t9"], "flag": "boss_oom_reaper_defeated", "gate": "the Heart Gate",
             "ready": "You're ready for the Heart Gate. The Oom Reaper waits beyond it: the kernel's log, a full disk, "
                      "a false address, a leash too short, an open door. Rest first.",
             "deeper": "The Kernel's Heart, below the Strata, holds the rest."},
        ]},
    "alg": {
        "companion": "sefa", "find": "In Duneward there's a scholar who reads the old engines' procedures aloud. "
                                     "Sefa. You'll need her to get past the glyphs on the Bazaar stair.",
        "done": "The Oracle's Ledger lies closed and in order, and the second seal of the Wastes is broken. The "
                "Petrified Grove is still sealed. Keep your knowledge fresh: return when the Board calls.",
        "stages": [
            {"tiers": ["alg.t1", "alg.t2"], "flag": "cleared_bazaar_gate", "gate": "the Bazaar Gate",
             "ready": "You read the runes and the Bazaar well enough now. Its gate will open, and beyond it, the "
                      "stair down to the Twin Colonnades.",
             "deeper": "The Glyph Market south of Duneward and the Sunken Bazaar beneath it hold them."},
            {"tiers": ["alg.t1", "alg.t2", "alg.t3"], "flag": "boss_mirage_engine_defeated", "gate": "the Engine Gate",
             "ready": "You're ready for the Engine Gate. The Mirage Engine waits beyond it: clarify, examples, brute "
                      "force, optimise, code, complexity. The whole interview. Rest first.",
             "deeper": "The Twin Colonnades, below the Bazaar, hold the rest."},
            {"tiers": ["alg.t4"], "flag": "cleared_wagon_gate", "gate": "the Wagon Gate",
             "ready": "You know stacks, queues and chains well enough for the Wagon Gate. Beyond it, a stair climbs "
                      "to the Hourglass Ruins.",
             "deeper": "The Caravan Road, down the stair behind the Mirage Engine, holds them."},
            {"tiers": ["alg.t4", "alg.t5"], "flag": "boss_oracle_ledger_defeated", "gate": "the Oracle's Gate",
             "ready": "You're ready for the Oracle's Gate. The Ledger waits beyond it: choose, cost, trace, write, "
                      "and then it changes the question. Listen to what it tells you. Rest first.",
             "deeper": "The Hourglass Ruins, above the Caravan Road, hold the rest."},
        ]},
    "ops": {
        "companion": "bryn", "find": "Bryn Ashlock, the Forgewright, works the forge in Port Tallow. Nothing on "
                                    "the isles moves without her.",
        "done": "The Burning Fleet is out, the Lighthouse watches the whole sea, and every crate ships the same "
                "way twice. Keep your knowledge fresh: return when the Board calls.",
        "stages": [
            {"tiers": ["ops.t1"], "flag": "cleared_ledger_gate", "gate": "the Tally Gate",
             "ready": "You keep a ledger well enough for the Tally Gate. Beyond it, the road to the Assay Works.",
             "deeper": "The Ledger Docks, north of Port Tallow, hold them."},
            {"tiers": ["ops.t1", "ops.t2"], "flag": "cleared_assay_gate", "gate": "the Assay Gate",
             "ready": "Your builds are sound enough for the Assay Gate. The Crate Yards lie past it.",
             "deeper": "The Assay Works, past the Docks, hold the rest."},
            {"tiers": ["ops.t3"], "flag": "cleared_crate_gate", "gate": "the Crane Gate",
             "ready": "You crate things properly now. The Crane Gate will lift, and the Foundry is beyond.",
             "deeper": "The Crate Yards, past the Assay Works, hold them."},
            {"tiers": ["ops.t3", "ops.t4"], "flag": "boss_broken_conveyor_defeated", "gate": "the Conveyor Gate",
             "ready": "You're ready for the Conveyor Gate. The Broken Conveyor waits beyond it: find why the build is "
                      "red, make it reproducible, crate it, and gate it so it never breaks again. Rest first.",
             "deeper": "The Conveyor Foundry, past the Crate Yards, holds the rest."},
            {"tiers": ["ops.t5"], "flag": "cleared_slip_gate", "gate": "the Launch Gate",
             "ready": "You launch hulls safely now. The Launch Gate will rise, and the Cartographers' Isle is beyond.",
             "deeper": "The Shipwright's Slip, up the stair behind the Conveyor, holds them."},
            {"tiers": ["ops.t6"], "flag": "cleared_chart_gate", "gate": "the Survey Gate",
             "ready": "You draw the isles in code well enough for the Survey Gate. The Hive Docks lie past it.",
             "deeper": "The Cartographers' Isle, past the Slip, holds them."},
            {"tiers": ["ops.t7"], "flag": "cleared_hive_gate", "gate": "the Hive Gate",
             "ready": "The Hive answers to you now. Its gate will open on the path to the Lighthouse.",
             "deeper": "The Hive Docks, past the Cartographers' Isle, hold them."},
            {"tiers": ["ops.t8"], "flag": "cleared_watch_gate", "gate": "the Lamp Gate",
             "ready": "You can keep the watch. The Lamp Gate will open, and the Bastion Reef is beyond.",
             "deeper": "The Lighthouse Watch, past the Hive, holds them."},
            {"tiers": ["ops.t8", "ops.t9"], "flag": "boss_burning_fleet_defeated", "gate": "the Fleet Gate",
             "ready": "You're ready for the Fleet Gate. The Burning Fleet waits on the reef: find when it caught, "
                      "which ship is burning, put the fire out, mend it, and make sure it never happens again. Rest first.",
             "deeper": "The Bastion Reef, past the Lighthouse, holds the rest."},
        ]},
    "sd": {
        "companion": "ilias", "find": "There's an exiled Architect in Lowtown, by the Gatehouse doors. Ilias. "
                                      "The Gatehouse won't open without someone who knows its plans.",
        "done": "The Bulwark holds, and the Spire stands whole, from its first request to its outermost wall. Keep "
                "your knowledge fresh: return when the Board calls. And the Cipher Wastes, far to the east, are waking.",
        "stages": [
            {"tiers": ["sd.t1", "sd.t2"], "flag": "boss_thronging_tide_defeated", "gate": "the Tide Gate",
             "ready": "Your designs are sound enough for the Tide Gate. The Thronging Tide waits beyond it, "
                      "in the Throne of Requests.",
             "deeper": "The Lowtown streets and the Gatehouse halls hold them."},
            {"tiers": ["sd.t3"], "flag": "cleared_archive_gate", "gate": "the Archive Gate",
             "ready": "You know the Archive well enough. Its gate will open, and beyond it, the stairs to the "
                      "Mirror Halls.",
             "deeper": "Climb the stairs behind the Tide's throne, into the Archive Vaults."},
            {"tiers": ["sd.t3", "sd.t4"], "flag": "boss_abridger_defeated", "gate": "the Mirror Gate",
             "ready": "You're ready for the Mirror Gate. Beyond it the Abridger waits: the whole design, from "
                      "requirements to deep dive. Rest first.",
             "deeper": "The Mirror Halls, above the Archive, hold the rest."},
            {"tiers": ["sd.t5"], "flag": "cleared_guild_gate", "gate": "the Seal Gate",
             "ready": "You know the post well enough for the Seal Gate. Beyond it, the stair to the Council of Nodes.",
             "deeper": "The Messenger Guild, up the stair behind the Abridger, holds them."},
            {"tiers": ["sd.t6"], "flag": "cleared_council_gate", "gate": "the Ballot Gate",
             "ready": "The Council would follow you now. The Ballot Gate will open on the stair to the Bulwark.",
             "deeper": "The Council of Nodes, above the Guild, holds them."},
            {"tiers": ["sd.t6", "sd.t7"], "flag": "boss_cascade_defeated", "gate": "the Rampart Gate",
             "ready": "You're ready for the Rampart Gate. The Cascade waits on the wall: availability, slow stones, "
                      "retry storms, double tolls, a split council and a fallen rampart. Rest first.",
             "deeper": "The Bulwark, above the Council, holds the rest."},
        ]},
}


def advice(app, region: str = "linux") -> list[str]:
    st = app.state
    now = time.time()
    lines = []
    g = REGION_GUIDE.get(region, REGION_GUIDE["linux"])
    if not st.has(f"{g['companion']}_joined"):
        return [g["find"]]
    due = session.due_concepts(st, app.content, now)
    if due:
        names = ", ".join(app.content.concepts[c].name for c in due[:4])
        lines.append(f"{len(due)} piece(s) of knowledge are ready for review: {names}. "
                     "The Bounty Board will send you after them, or just meet them on your travels.")
    stage = next((sg for sg in g["stages"] if not st.has(sg["flag"])
                  and all(t in app.content.tiers for t in sg["tiers"])), None)
    if stage is None:
        lines.append(g["done"])
        return lines
    group = [c for t in stage["tiers"] for c in app.content.tiers[t].concepts]
    fam = session.familiar_count(st, group)
    need = math.ceil(0.8 * len(group))
    if fam >= need:
        lines.append(stage["ready"])
    else:
        gate = stage["gate"][0].upper() + stage["gate"][1:]
        lines.append(f"{gate} needs {need} of {len(group)} concepts at Familiar or better. You have {fam}.")
        upcoming = [st.cards[c].due - now for c in group if c in st.cards and st.cards[c].first_seen
                    and not st.cards[c].graduated and st.cards[c].due > now]
        if upcoming:
            lines.append(f"Some lessons are still settling. The next is ready in {_fmt_wait(min(upcoming))}. "
                         "Each needs three correct answers, spaced out, before it takes root.")
        unseen = [c for c in group if srs.mastery(st.cards.get(c)) == "Unseen"]
        if unseen:
            lines.append(f"{len(unseen)} concept(s) you haven't met yet. {stage['deeper']}")
    return lines


def shop(app, npc):
    st = app.state
    content = app.content
    stock = npc.get("stock", [])
    while True:
        labels = [f"{content.items[i].name}: {content.items[i].price}g (have {st.inventory.get(i, 0)})" for i in stock]
        enabled = [st.gold >= content.items[i].price for i in stock]
        pick = yield ("choice", f"Gold: {st.gold}. What'll it be?", labels + ["Leave"], npc["name"], )
        if pick is None or pick == len(stock):
            yield ("say", ["Safe travels, Warden."], npc["name"])
            return
        item = content.items[stock[pick]]
        if not enabled[pick]:
            yield ("say", ["Not enough gold for that one."], npc["name"])
            continue
        st.gold -= item.price
        st.add_item(item.id)
        app.audio.play("item")
        yield ("say", [f"Bought {item.name}. {item.description}"], None)


def quest(app, npc):
    st = app.state
    q = app.content.quests[npc["quest"]]
    flag = f"quest_{q['id']}_done"
    if st.has(flag):
        yield ("say", [q.get("after_line", "Thanks again!")], npc["name"])
        return
    yield ("say", q.get("intro", []), npc["name"])
    pick = yield ("choice", "Help them?", ["I'll help", "Not now"], npc["name"])
    if pick != 0:
        yield ("say", ["Come back if you change your mind."], npc["name"])
        return
    ch = app.content.challenges[q["challenge"]]
    res = yield ("challenge", ch, {"title": f"Side quest: {npc['name']}"})
    if res.correct:
        st.set(flag)
        reward = q.get("reward", {})
        st.gold += reward.get("gold", 0)
        for item_id, n in (reward.get("items") or {}).items():
            st.add_item(item_id, n)
        app.audio.play("levelup")
        got = [f"{reward.get('gold', 0)} gold"] + [f"{app.content.items[i].name} ×{n}"
                                                    for i, n in (reward.get('items') or {}).items()]
        yield ("say", [q.get("done_line", "Thank you!"), "Received: " + ", ".join(got) + "."], npc["name"])
    else:
        yield ("say", ["Hmm, not quite. No harm done. Come back and try again anytime."], npc["name"])


# ---------------------------------------------------------------- objects
def object_script(app, explore, o):
    st = app.state
    t = o["type"]
    if t == "sign":
        yield ("say", o.get("lines", []), None)
    elif t == "chest":
        flag = f"chest_{o['id']}"
        if st.has(flag):
            yield ("say", ["The chest is empty."], None)
            return
        st.set(flag)
        st.add_item(o["item"], o.get("qty", 1))
        app.audio.play("item")
        yield ("say", [f"Found {app.content.items[o['item']].name} ×{o.get('qty', 1)}!"], None)
    elif t == "savepoint":
        pick = yield ("choice", "A crystal hums with old light. Rest here and record your journey?", ["Yes", "No"])
        if pick == 0:
            st.heal_all()
            app.audio.play("heal")
            yield ("say", ["HP and Focus restored.", try_save(app)], None)
    elif t == "board":
        yield from bounty_board(app, explore)
    elif t == "waystone":
        yield ("say", o.get("lines", ["A waystone hums. Through it, Thessaly's voice is faint but clear."]), None)
    elif t == "obstacle":
        yield from obstacle(app, o)
    elif t == "gate":
        yield from gate(app, o)
    elif t == "boss":
        yield from boss(app, explore, o)


def obstacle(app, o):
    st = app.state
    yield ("say", o.get("lines", []), None)
    comp = st.member(o.get("companion", ""))
    if comp is None:
        yield ("say", ["You can't do this alone. A companion who knows the old tongue might."], None)
        return
    unseen = [c for c in o.get("requires", []) if srs.mastery(st.cards.get(c)) == "Unseen"]
    if unseen:
        names = ", ".join(app.content.concepts[c].name for c in unseen)
        yield ("say", [f"I can feel the words this needs, but you haven't learned them yet: {names}.",
                       "The creatures of this hall carry that knowledge. Face them, then come back."], comp.name)
        return
    pick = yield ("choice", f"Assign {comp.name} to {_the(o['name'])}?", ["Assign", "Not yet"])
    if pick != 0:
        return
    ch = app.content.challenges[o["challenge"]]
    res = yield ("challenge", ch, {"title": f"{comp.name} studies {_the(o['name'])}. Speak the words!"})
    if res.correct:
        st.set(f"cleared_{o['id']}")
        st.set(f"cleared_{o['id']}_by_{comp.id}")
        app.audio.play("door")
        yield ("say", o.get("cleared_lines", ["It gives way."]), None)
    else:
        yield ("say", ["It resisted. We'll try again when you're ready."], comp.name)


def gate(app, o):
    st = app.state
    concepts = [c for t in o.get("tiers", []) for c in app.content.tiers[t].concepts]
    need = math.ceil(o.get("threshold", 0.8) * len(concepts))
    fam = session.familiar_count(st, concepts)
    yield ("say", o.get("lines", []) + [f"Sockets lit: {fam} / {len(concepts)}  (needs {need})"], None)
    if fam >= need:
        st.set(f"cleared_{o['id']}")
        app.audio.play("door")
        yield ("say", o.get("cleared_lines", ["The gate opens."]), None)
        return
    now = time.time()
    rows = []
    for c in concepts:
        m = srs.mastery(st.cards.get(c))
        if m in ("Unseen", "Learning"):
            card = st.cards.get(c)
            when = ""
            if card and card.first_seen and card.due > now:
                when = f", ready again in {_fmt_wait(card.due - now)}"
            rows.append(f"{app.content.concepts[c].name}: {m}{when}")
    yield ("say", ["Still dark:"] + ["  " + r for r in rows[:6]] +
           ["A concept takes root after three correct answers, spaced a little apart (1 min, then 10 min)."], None)


def boss(app, explore, o):
    from .battle import BattleScene
    st = app.state
    enemy = app.content.enemies[o["enemy"]]
    yield ("say", [o.get("taunt", f"{enemy.name}: \"Another would-be Warden. Show me what you KNOW.\"")], enemy.name)
    pick = yield ("choice", f"Fight {enemy.name}?", ["Fight", "Not yet"])
    if pick != 0:
        return
    result = yield ("scene", BattleScene(app, [enemy.id], theme=explore.map.theme, can_run=False))
    if result == "win":
        st.set(f"boss_{o['id']}_defeated")
        if enemy.win_flag:
            st.set(enemy.win_flag)
        yield ("say", app.content.story.get(enemy.ending or "ending", []), None)
        yield ("say", [try_save(app)], None)
    elif result == "lose":
        yield from explore.defeat()


def bounty_board(app, explore):
    from .battle import BattleScene
    st = app.state
    now = time.time()
    due = session.due_concepts(st, app.content, now)
    if not due:
        upcoming = [c.due - now for c in st.cards.values() if c.first_seen]
        msg = "No bounties posted. Nothing you've learned is due for review."
        if upcoming:
            msg += f" Next one in {_fmt_wait(min(upcoming))}."
        yield ("say", [msg], "Bounty Board")
        return
    names = [app.content.concepts[c].name for c in due]
    yield ("say", ["WANTED: creatures carrying knowledge you're about to forget:", ", ".join(names[:6])],
           "Bounty Board")
    pick = yield ("choice", f"Take the hunt? Bonus: {5 * len(due)} gold.", ["Hunt", "Later"], "Bounty Board")
    if pick != 0:
        return
    candidates = [e.id for e in app.content.enemies.values() if not e.boss and set(e.concepts) & set(due)]
    foes = random.sample(candidates, k=min(2, len(candidates))) if candidates else []
    if not foes:
        return
    theme = explore.map.theme if explore.map.theme in ("town", "spire") else "town"
    result = yield ("scene", BattleScene(app, foes, concepts=due, bonus_gold=5 * len(due), theme=theme))
    if result == "lose":
        yield from explore.defeat()
