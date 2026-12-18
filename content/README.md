# Adding content

No code changes needed. Edit YAML, then run `python tools/validate_content.py`.

```
content/
  regions/<region>/region.yaml            id, name, stat
  regions/<region>/tiers/<NN_name>/
    tier.yaml                             id, name
    concepts.yaml                         concepts + lessons
    challenges.yaml                       challenges used in battles
    scenarios.yaml                        challenges used by obstacles, quests, bosses
    enemies.yaml                          enemies and the concepts they carry
  bosses.yaml   items.yaml   quests.yaml   story.yaml
  maps/<id>.yaml                          ASCII layout + npcs, objects, warps, encounters
```

## A concept

```yaml
- id: linux.perm.chmod_octal        # region.topic.name, unique
  name: chmod with Numbers (Octal)
  summary: One line for the Codex.
  lesson: |
    Shown the first time the player meets this concept,
    and in the Codex afterwards. Monospace text, so ASCII diagrams work.
```

## Challenges (every one needs `explanation`, `difficulty` 1–3, and optionally `hint`)

```yaml
- id: linux.x.001
  concept: linux.perm.chmod_octal
  type: mc                  # options + answer (index or text)
  prompt: Question?
  code: "optional monospace block"
  options: [right, wrong1, wrong2]
  answer: 0
  wrong_explanations: {wrong1: why it's wrong}
  explanation: Why the right answer is right.

- type: fill                # answers: list of accepted strings (whitespace-normalized)
  answers: ["600", "0600"]

- type: order               # items listed in the CORRECT order; shown shuffled
  items: [first, second, third]

- type: shell               # typed into the simulated shell
  setup:
    cwd: /home/hero
    dirs: [/home/hero/maps]
    files:
      /home/hero/a.txt: "contents"
      /home/hero/s.sh: {content: "...", mode: "644"}
  check:                    # any of:
    exists: [...]   absent: [...]   is_dir: [...]   is_file: [...]
    cwd: /path
    mode: {/home/hero/s.sh: "744"}       # octal, or a mask like "--x------"
    content: {/path: "substring"}
    output_equals: "exact output"        # or output_contains: [..]
  accepted_examples: ["chmod u+x s.sh"]  # the validator runs these to check they pass
```

For a state check, read-only commands (`ls`, `cat`, `pwd`, ...) are free "peeks". For an output check, a silent command that succeeds (`cd`, `chmod`) is a peek too.

## Maps

All rows must be the same width. The legend is at the top of `maps/rootholm.yaml`. Object types are `sign`, `chest`, `board` (bounty board), `savepoint`, `obstacle` (companion task), `gate` (mastery gate) and `boss`. NPC actions are `talk`, `mentor`, `inn`, `shop`, `recruit` and `quest`.
