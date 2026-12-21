# PRD: Working title "Shell & Spire"

*A retro 8/16-bit turn-based RPG for learning Linux and systems design, and later algorithms and DevOps.*

| | |
|---|---|
| **Owner / sole player** | You |
| **Builder** | Claude (you review and learn from the code) |
| **Status** | Draft v0.2, 2026-12-14 (adds the Cipher Wastes and the Forge Isles) |
| **Cost** | Free: no paid services, assets, or APIs |

---

## 1. Vision

A serious-fantasy RPG in the style of handheld and console JRPGs from the early '90s. You explore a world, fight turn-based battles, and grow a party. Every fight, locked door, and boss is really a technical challenge. It is **a learning tool dressed up as a game**: the learning has to be real, and the game has to make an hour a day something you look forward to.

The game must be original: its own world, characters, story, and art drawn from free asset packs. It takes inspiration from the genre, not from any specific game.

## 2. Goals

### Primary goals
1. **Build real skill**, measured by:
   - **Linux:** comfortable in a real shell. Can navigate, manage files and permissions, process text, manage processes and services, troubleshoot networking, and write scripts without looking things up constantly.
   - **Systems design:** can design a **URL shortener** end-to-end (requirements → estimation → API → data model → architecture → deep dives) in about 45 minutes, and then move on to harder designs.
   - **Algorithms (later, the Cipher Wastes):** can recognise the pattern behind an unfamiliar interview problem and solve a typical *medium* problem in Python in about 30 minutes, stating its time and space complexity. Can do the same for easy problems in Java and C.
   - **DevOps (later, the Forge Isles):** can take a small app from a Git repository to production: write a Dockerfile, a CI pipeline that tests, builds and scans it, a deployment with a safe rollout and rollback, basic infrastructure as code, and the monitoring that tells you when it breaks.
2. **Be fun.** You should want to come back each day.

### Bonus goals
- Prepare for interviews and a job (systems design interviews, DevOps/SRE roles).
- Building the game teaches Python, and later DevOps: a CI pipeline, automated content validation, and build artifacts.

### Out of scope (for now)
- Multiplayer, leaderboards, accounts, online services
- Paid assets or APIs, and AI-generated content during play
- Exporting progress to outside tools
- Building the Cipher Wastes and the Forge Isles before the two v1 regions are complete (they are specified now, in §6.3–6.4, §9.2 and §10.2, and built from M7 on: see §11)

## 3. Player profile

- **Level:** beginner who leans intermediate. Knows DSA concepts but can't recall them instantly. Beginner in systems design and DevOps, with some CI/CD exposure.
- **Languages:** Python, Java, C. Python is the main one.
- **Play pattern:** about 1 hour a day. Sessions need natural stopping points every 15–20 minutes.
- **Devices:** desktop (main) and phone (secondary).

## 4. Design pillars

1. **Every action is practice.** Combat, doors, puzzles, shops, and side quests all run on challenges.
2. **Fail forward.** A wrong answer costs HP but always shows an explanation and gives you a retry. Failing never feels like wasted time.
3. **Spaced repetition drives the world.** The enemies you meet are the concepts you're due to review.
4. **Mastery gates progress.** You open new regions by proving knowledge, not by grinding XP.
5. **Content is data.** All lessons, challenges, enemies, and quests live in plain YAML files that are easy to extend.

---

## 5. World and story

**Tone:** serious fantasy. Tech terms appear as in-world arcana: commands are incantations, systems are fortresses and cities. Never jokey.

**Premise (draft):** The realm of **Hollowmere** once ran on *the Lattice*, an ancient web of runes that carried messages, stored memory, and kept the cities alive. An event called the *Sundering* fractured it. Corrupted manifestations now roam the land, and the old orders that kept the Lattice running have scattered. You are a new initiate who can still speak the old tongues. You set out to restore each region by relearning its lost discipline.

**Regions (each subject is its own region):**

| Region | Subject | Theme | Version |
|---|---|---|---|
| **The Rootlands** | Linux | Wardens who command the earth through spoken incantations (the shell). Caverns, roots, stone halls built in a hierarchy (the filesystem). | **v1 (MVP)** |
| **The Spire of Architects** | Systems Design | A ruined sky-city whose towers, aqueducts, and messenger guilds must be redesigned to survive the floods of travelers. | **v1** |
| **The Cipher Wastes** | Algorithms and data structures, interview-style problems (Python, Java, C) | A desert of buried logic-engines left by the *Cipherwrights*, who wrote the Lattice's first procedures. Sand-choked ruins, mirage-oases, and the clockwork Oracle at the heart of it all. | **v2** (M7–M8) |
| **The Forge Isles** | DevOps | A volcanic archipelago of foundries, conveyor-pipelines, shipyards and lighthouses. The *Forgewrights* once shipped every new rune safely to every city; since the Sundering, every shipment either never leaves or arrives broken. | **v2** (M9–M10) |

Each region has towns (inns, shops, mentor, side quests), overworld paths with random encounters, dungeons, and a boss. Regions are **locked** until you meet the mastery requirements (§7.6).

**How the v2 regions fit the story.** The Sundering didn't only break the Lattice's cities (the Rootlands' filesystems, the Spire's architecture). It also broke the *procedures* that ran inside it (the Cipher Wastes) and the *way new runes were forged and shipped* (the Forge Isles). Thessaly sends you east to the Wastes after the Spire's first capstone, and the Forgewrights' lighthouse beacon starts calling once you've beaten a capstone in each of the first three regions. The final arc can join all four: a citadel that needs commands, design, algorithms and a safe deploy to restore.

---

## 6. Proposed syllabus

Each region is split into **tiers**. Each tier is one area of the region (a town plus a dungeon, or a dungeon floor) and ends with a boss or gate. Tiers run from beginner to advanced. Each **concept** is a unit with a lesson, several challenges, and its own spaced-repetition tracking.

### 6.1 Linux: The Rootlands

| Tier | Area (draft) | Concepts |
|---|---|---|
| **1. Foundations** | Rootholm village, the Hollow Directory | FHS layout (`/etc`, `/var`, `/home`, `/usr`, `/tmp`); absolute vs relative paths; `pwd`, `ls` (flags), `cd`, `~`, `.`, `..`; `mkdir`, `touch`, `cp`, `mv`, `rm` (`-r`, `-i`); `cat`, `less`, `head`, `tail`; `man`, `--help`; globbing (`*`, `?`) |
| **2. Permissions and users** | The Sealed Vaults | rwx model; `chmod` symbolic and octal; `chown`/`chgrp`; users, groups, `/etc/passwd`, `/etc/group`; `sudo`; `umask`; setuid/setgid/sticky bit |
| **3. Text and pipes** | The Flowing Channels | stdin/stdout/stderr; `>`, `>>`, `2>`, `2>&1`; pipes; `grep` (+ regex); `find`; `sort`, `uniq`, `wc`, `cut`, `tr`; `sed` basics; `awk` basics; `xargs` |
| **4. Processes** | The Restless Barrows | processes and PIDs; `ps`, `top`/`htop`; signals and `kill`; jobs, `&`, `bg`, `fg`, `nohup`; process states, zombies and orphans; environment variables |
| **5. Shell scripting** | Scriptorium of the Wardens | shebang; variables and quoting; `$?` and exit codes; `if`/`test`/`[[ ]]`; loops; functions; arguments; `set -euo pipefail`; `cron` and crontab |
| **6. Packages, services, logs** | The Keep of Daemons | `apt`/`dnf`; systemd units; `systemctl`; `journalctl`; `/var/log`; boot process overview |
| **7. Networking** | The Signal Towers | IP, ports, TCP vs UDP; `ip`, `ss`; `ping`, `traceroute`; `curl`; DNS and `dig`; `/etc/hosts`; `ssh`, key auth, `scp`/`rsync`; firewalls (`ufw`, nftables concepts) |
| **8. Storage** | The Deep Strata | disks, partitions, filesystems; `mount`, `/etc/fstab`; `df`, `du`; inodes; hard vs soft links; LVM concepts |
| **9. Internals (advanced)** | The Kernel's Heart | syscalls and `strace`; `/proc` and `/sys`; file descriptors; namespaces and cgroups (how containers work); performance triage (`vmstat`, `iostat`, the USE method); hardening (SSH config, SELinux/AppArmor concepts) |

**Region boss / graduation:** a multi-phase incident. A "server" (in-world: a dying citadel) is failing. You must find the disk-full log, the runaway process, the wrong permissions, and the dead service, using everything you've learned.

### 6.2 Systems Design: The Spire of Architects

Every design fight follows the **interview framework**, and boss phases map onto it: *Requirements → Estimation → API → Data model → High-level design → Deep dives → Bottlenecks.*

| Tier | Area (draft) | Concepts |
|---|---|---|
| **1. Foundations** | Lowtown | client–server; HTTP methods and status codes; DNS resolution; latency vs throughput; "latency numbers every programmer should know"; back-of-envelope estimation (QPS, storage, bandwidth) |
| **2. Scaling out** | The Gatehouse | vertical vs horizontal scaling; stateless services; load balancers (L4/L7, round-robin, least-connections); CDNs; reverse proxies |
| **3. Data** | The Archive Vaults | SQL vs NoSQL; indexes; replication (leader–follower, multi-leader); partitioning and sharding; consistent hashing; ID generation (auto-increment, UUID, Snowflake, base62) |
| **4. Caching** | The Mirror Halls | cache-aside, write-through, write-back; eviction (LRU/LFU); TTLs and invalidation; hot keys; Redis/Memcached concepts |
| **★ Capstone 1** | **The Shortened Road (boss)** | **Design a URL shortener** using Tiers 1–4 |
| **5. Async and flow control** | The Messenger Guild | message queues; pub/sub; Kafka concepts; idempotency; retries with backoff and jitter; rate limiting (token bucket, leaky bucket, sliding window) |
| **6. Distributed systems** | The Council of Nodes | CAP and PACELC; consistency models; quorums; leader election; Raft (overview); 2PC vs sagas; clocks and ordering |
| **7. Reliability** | The Bulwark | availability math ("nines"); SLI/SLO/SLA; redundancy and failover; circuit breakers; bulkheads; observability (logs/metrics/traces); disaster recovery (RPO/RTO) |
| **8. APIs and security** | The Embassy | REST vs gRPC vs GraphQL; pagination; API gateways; authn/authz, OAuth2, JWT; TLS basics |
| **9. Case studies (advanced)** | The High Spire | rate limiter, pastebin, news feed, chat, notification system, web crawler, typeahead, distributed key-value store, video streaming, ride-sharing |

### 6.3 Algorithms: The Cipher Wastes

The player already knows the data structures and patterns by name but can't recall them on demand (§3). So this region drills **recognition** (which pattern fits?), **analysis** (what does this cost?), **tracing** (what does this code do, step by step?) and **writing** (code that passes the tests). All problems are original, written in the style of classic interview patterns; the game never copies problems from LeetCode or any other site.

Every concept follows the same ladder: *recognise the pattern → trace a worked solution → fill in the missing line → write it yourself → do it in another language.*

| Tier | Area (draft) | Concepts |
|---|---|---|
| **1. Reading the runes** | Duneward (the oasis town), the Glyph Market | Big-O for time and space; counting loops; best/average/worst case; amortised cost (dynamic arrays); comparing growth rates; reading constraints ("n ≤ 10⁵ means O(n log n) is fine") |
| **2. Arrays, strings, hashing** | The Sunken Bazaar | array and string traversal; in-place updates; prefix sums; hash maps and sets (counting, seen-before, grouping); two-sum style lookups; string building in each language (immutability in Python and Java, `char[]` in C) |
| **3. Two pointers and sliding windows** | The Twin Colonnades | opposite-end pointers; fast/slow pointers; fixed and variable windows; "longest/shortest subarray with…"; deduplication in place |
| **4. Stacks, queues, linked lists** | The Caravan Road | stack (brackets, monotonic stack, next-greater); queue and deque (sliding-window max); linked lists (reverse, merge, cycle detection, dummy heads); pointers and memory in C |
| **5. Binary search and sorting** | The Hourglass Ruins | binary search on arrays and on the answer; off-by-one rules (`lo ≤ hi` vs `lo < hi`); merge sort, quicksort, counting sort; stability; "sort first, then…" problems; intervals (merge, insert, meeting rooms) |
| **★ Capstone 1** | **The Oracle's Ledger (boss)** | A multi-phase problem using Tiers 1–5: choose the approach, state its cost, trace it, write it, then optimise it under a tightened constraint |
| **6. Trees** | The Petrified Grove | binary trees; DFS (pre/in/post-order, recursive and iterative); BFS level order; BST rules and operations; height/diameter/LCA; serialisation; tries |
| **7. Heaps and greedy** | The Furnace of Kings | heaps and priority queues (`heapq`, `PriorityQueue`, a hand-written heap in C); top-k; merge k sorted lists; scheduling; greedy choice and when it fails (exchange arguments, counter-examples) |
| **8. Graphs** | The Starmap Observatory | representations (adjacency list/matrix); BFS shortest path on unweighted graphs; DFS and connected components; grids as graphs; topological sort; union-find; Dijkstra; cycle detection |
| **9. Backtracking and dynamic programming** | The Labyrinth of Echoes | recursion trees; subsets, permutations, combinations; pruning; memoisation vs tabulation; 1-D DP (stairs, house-robber shape); 2-D DP (grid paths, edit distance, LCS); knapsack; state design ("what does `dp[i]` mean?") |
| **★ Capstone 2** | **The Clockwork Oracle (region boss)** | A timed "interview": an unseen problem from any tier. Clarify → examples → brute force → optimise → code → test → complexity, scored against a rubric |

**Languages.** Python is the default for every challenge. Java and C versions unlock per concept once it reaches *Familiar* in Python, as a separate track (*"Speak it in the Northern tongue"*). C challenges add memory concerns (bounds, `malloc`/`free`, strings as `char*`) that Python hides.

**Region boss / graduation:** the Clockwork Oracle asks for three unseen problems: one from Tiers 2–5, one tree/graph problem and one DP problem, each on a time limit. Beating it opens the Hall of Echoes rematch, which re-generates the problems each time.

### 6.4 DevOps: The Forge Isles

The player has some CI/CD exposure (§3), and the game's own build (§8.2, §12) already uses GitHub Actions, so this region can point at real examples. Every tier ends with something that ships. The isles are linked by ferries; each island's foundry is one stage of a pipeline, and the shipments travelling between them are your builds.

| Tier | Area (draft) | Concepts |
|---|---|---|
| **1. Version control** | Port Tallow (harbour town), the Ledger Docks | Git model (commits, the DAG, `HEAD`, refs); staging and committing; branches, merge vs rebase; resolving conflicts; `.gitignore`; tags; reading `git log`/`diff`; trunk-based vs feature-branch flow; pull requests and code review |
| **2. Build and test** | The Assay Works | build tools and dependency files (`pyproject.toml`, `requirements.txt`, Maven/Gradle, `make`); lockfiles and reproducible builds; unit vs integration vs end-to-end tests; the test pyramid; linting and formatting; artifacts and versioning (SemVer) |
| **3. Containers** | The Crate Yards | images vs containers; Dockerfile instructions; layers and build cache; multi-stage builds; small, non-root images; tags vs digests; volumes, ports, environment; `docker` and `docker compose`; registries |
| **4. Continuous integration** | The Conveyor Foundry | pipeline triggers (push, PR, schedule, tag); jobs, steps, stages; caching and matrices; secrets handling; flaky tests; branch protection and required checks; GitHub Actions YAML (with GitLab CI and Jenkins as comparisons) |
| **★ Capstone 1** | **The Broken Conveyor (boss)** | Repair a failing pipeline: find why the build is red, make it reproducible, containerise the app, and gate merges on the checks |
| **5. Delivery and deployment** | The Shipwright's Slip | continuous delivery vs deployment; environments (dev/staging/prod); config vs code (12-factor); rolling, blue-green and canary releases; feature flags; database migrations without downtime; rollback |
| **6. Infrastructure as code** | The Cartographers' Isle | why IaC; declarative vs imperative; Terraform model (providers, resources, state, plan/apply, drift); modules and variables; Ansible-style configuration management; immutable infrastructure |
| **7. Orchestration** | The Hive Docks | why orchestration; Kubernetes objects (Pod, Deployment, ReplicaSet, Service, Ingress, ConfigMap, Secret); readiness vs liveness probes; resource requests and limits; scaling (HPA); `kubectl` basics; Helm (overview) |
| **8. Observability and on-call** | The Lighthouse Watch | logs, metrics, traces; the four golden signals and RED/USE; dashboards; alerting on symptoms not causes; SLOs and error budgets (links to SD Tier 7); runbooks; incident response and blameless post-mortems |
| **9. Security and cost (advanced)** | The Bastion Reef | supply-chain security (dependency scanning, SBOMs, signed images); secrets management (vaults, rotation, never in Git); least-privilege IAM; policy as code; image and IaC scanning; cloud cost basics and right-sizing; DevSecOps in the pipeline |
| **★ Capstone 2** | **The Burning Fleet (region boss)** | An incident during a release: production errors spike after a deploy. Read the dashboards, find the bad change, roll back safely, fix forward through the pipeline, and write the post-mortem's action items |

**Region boss / graduation:** "ship it": take a small app from a bare repository to a canary release with automated rollback, through every stage of your own pipeline, with the Burning Fleet's incidents thrown at it along the way.

---

## 7. Gameplay mechanics

### 7.1 Exploration
- Top-down tile movement on a 16×16 tile grid. Overworld, towns, and dungeons.
- Talk to NPCs, open chests, read signs and lore.
- **Random encounters** on the overworld and in dungeons. The encounter rate can be changed in Options (Low / Normal / High) so you can grind or not.
- Save at inns and save points. The game also auto-saves when you change areas.

### 7.2 Turn-based combat
Classic menu: **Attack / Skill / Item / Run.**

| Command | What it does | Learning mechanic |
|---|---|---|
| **Attack** | Light, quick damage | A fast **recall** challenge (flashcard-style multiple choice or short answer) about the enemy's concept. No cost. |
| **Skill** | Heavy damage or effects | A harder challenge: typing a command, predicting output, a placement puzzle, an estimate. Costs **Focus** (MP). Party members' skills draw on their own specialty. |
| **Item** | Use an item | Healing potions, Focus tonics, and *study items* (see §7.5) |
| **Run** | Try to flee | Always works on normal encounters. The concept stays due for review. |

**Enemy turn:** the enemy "casts" a challenge at you (a defensive prompt). Answer correctly to block or dodge it.

**Wrong answers (any challenge):**
1. You take damage (scaled by challenge difficulty).
2. An **explanation panel** opens: why the right answer is right, why your answer was wrong if it's a common mistake, and a link to the concept's lesson.
3. **Retry:** the same challenge or a close variant. A correct retry still deals damage, but less, and gives less XP. It is logged as a "lapse" for spaced repetition.

**Defeat (HP reaches 0):** you wake at the last inn. You lose some gold, but no XP or mastery. (To confirm: see §15.)

**Enemies are concepts.** Each enemy type is tied to one or more concepts (e.g., a *Stray Pointer* wisp asks path questions, a *Lockjaw Gargoyle* asks permission questions). Encounter tables are weighted by which concepts are due in spaced repetition (§7.4).

### 7.3 Challenge types

| Type | Subjects | Description | Example |
|---|---|---|---|
| **Multiple choice** | Both | 2–4 options, with explanations for each wrong one | "Which directory holds system config files?" |
| **Type the command** | Linux | Typed into a **simulated shell**. Checked against accepted answers *and/or* by running against a virtual filesystem and checking the result. | "Make `deploy.sh` executable by its owner only." |
| **Predict the output** | Linux | Given a filesystem state and a command, what prints? | `ls -a` in a given folder |
| **Fill in the blank** | Both | Complete a command, config, or statement | `chmod ___ secret.txt` → `600` |
| **Order the steps** | Both | Drag or arrange into the correct order | DNS resolution steps; boot order |
| **Estimation** | Systems Design | Enter a number; accepted within a tolerance (e.g., ±50% or the right order of magnitude) | "100M new URLs/month: writes per second?" |
| **Trade-off choice** | Systems Design | Choose a design option for a scenario and justify it from a list | "Read-heavy, slightly stale data OK: which cache strategy?" |
| **Placement puzzle** | Systems Design | Place components (LB, app server, cache, DB, replica, queue, CDN) on a grid and connect them. A **traffic simulation** checks whether the design meets the requirements. | Used to open sealed doors and in boss fights |
| **Name the pattern** | Algorithms | Read a problem statement and pick the technique that fits (or the data structure it needs). Wrong options explain why they're too slow or don't apply. | "Longest substring with at most k distinct letters": sliding window |
| **Complexity** | Algorithms | Give the time and/or space complexity of a snippet or an approach (multiple choice, or typed as `O(n log n)`) | Nested loop where the inner loop halves: `O(n log n)` |
| **Trace** | Algorithms | Step through code by hand: give a variable's value after the loop, the order nodes are visited, the state of a stack, or the next row of a DP table | "BFS from A: which node is visited 4th?" |
| **Fix the line** | Algorithms | A solution with one bug (off-by-one, wrong comparison, missing base case, a leak in C). Pick or retype the faulty line. | `while lo < hi` that should be `lo <= hi` |
| **Write the code** | Algorithms | Write a function in the in-game editor; it runs against **visible examples** and **hidden, generated tests**, including edge cases and a large input that catches the slow solution (§9.2). | "Return the length of the longest run of equal values." |
| **Config craft** | DevOps | Write or complete a config file (Dockerfile, CI workflow, Kubernetes manifest, Terraform resource, `.gitignore`). Checked by a structural checker, not by exact text, so any correct layout passes. | Add a cache step and a test job to a workflow |
| **Repo puzzle** | DevOps | Typed Git commands in a **simulated repository**, checked by the resulting history (like the simulated shell, §9) | "Bring the hotfix onto `main` without the experiment commits." |
| **Pipeline builder** | DevOps | Assemble and order pipeline stages and gates, choose a release strategy, then run a **shipment simulation** with incidents (§10.2) | The build ships a bug: does your canary catch it? |
| **Incident triage** | DevOps (also Linux) | Given logs, metrics graphs and a recent change list, pick the likely cause and the safest next action | Error rate jumped at 14:02, right after deploy 41 |

All of these follow the dynamic-challenge rule (§15, Decisions, 2026-12-14): generators produce new problem statements, inputs, code snippets, configs and incidents, and answers are computed rather than stored.

**Mobile note:** typing commands on a phone is painful. On touch devices, "type the command" challenges switch to **command-builder tiles**: you tap tokens like `chmod`, `u+x`, and `deploy.sh` in order. Desktop always uses real typing.
The same goes for the v2 types: on a phone, **Write the code** becomes **Parsons puzzles** (arrange shuffled lines of a solution, including indentation, with one distractor line), and **Config craft** becomes choosing the right line for each slot. Full writing stays a desktop feature.

### 7.4 Spaced repetition
- Each **concept** has its own review schedule, using a simplified **SM-2** algorithm (ease factor, interval, due date).
- A correct first try counts as "good." A correct answer after a hint counts as "hard." A wrong answer counts as a "lapse": the interval resets and the concept is due again soon.
- **What spaced repetition controls:**
  - Random encounter tables lean heavily toward concepts that are due.
  - A daily **"Bounty Board"** in each town lists due concepts as hunts. Clearing them rewards gold and items, so daily review feels like a quest.
  - Concepts you haven't unlocked yet never appear.
- Each concept has a **mastery level**: *Unseen → Learning → Familiar → Proficient → Mastered*. The level is based on interval length and recent accuracy.

### 7.5 Items and economy
- **Gold** comes from battles and quests. Shops sell consumables and gear.
- **Study items:**
  - *Man-Page Scroll:* reveals a hint (a correct answer counts as "hard")
  - *Lens of Elimination:* removes one wrong multiple-choice option
  - *Echo Stone:* replays the concept's lesson mid-battle
- **Gear** gives small stat bonuses. Gear is themed (the *Root Key* staff, the *Load-Balancer's Aegis*) and some is tied to concepts: you can only equip it once that concept is Proficient.

### 7.6 Stats, leveling, and gating
- **Character level and XP:** HP, Focus, and base damage. These come from ordinary play.
- **Discipline stats** follow your actual knowledge:
  - **Shellcraft** (Linux) and **Architecture** (Systems Design). In v2: **Logic** (Algorithms, the Cipher Wastes) and **Forgecraft** (DevOps, the Forge Isles).
  - Each one is computed from your mastery of that subject's concepts. These stats raise damage on that subject's skills and unlock that subject's spells.
- **Region and tier gating:** a tier's boss gate opens when enough of the tier's concepts are **Familiar** or higher (default: 80%). A new region opens after you beat the previous region's capstone boss, or straight away for the second v1 region (see §11).
- **Spells unlock from concepts.** Mastering a concept teaches a related spell. For example, mastering `grep` teaches *Seek*, a skill that reveals hidden chests in dungeons.

### 7.7 Party and tasking
- Companions join as you progress. Each one specializes in a discipline:
  - **Maren, Warden of Roots** (Linux), who joins in the Rootlands
  - **Ilias, Exiled Architect** (Systems Design), who joins in the Spire
  - **Sefa, the Cipher-Reader** (Algorithms), who joins in the Cipher Wastes. A scholar who reads the buried engines' procedures aloud and argues about their cost. Battle skill: *Recurrence* (name-the-pattern, trace and write-the-code challenges). Field skill: decodes **glyph-locks** (trace and fix-the-line challenges).
  - **Bryn Ashlock, the Forgewright** (DevOps), who joins in the Forge Isles. A shipwright with burn-scarred gloves who refuses to ship anything untested. Battle skill: *Temper* (config craft, repo puzzles and pipeline builds). Field skill: repairs **stalled conveyors and ferries** (pipeline builder and incident triage).
- **In battle:** each companion has their own Skill menu with their discipline's challenges. Picking a companion's skill gives you that subject's challenge.
- **Tasking (gating in the field):** obstacles in the world need a specialist. You **assign** a companion to the obstacle, and you answer the challenge in their place.
  - *Sealed rune-door* → assign Maren → permissions challenge
  - *Collapsed aqueduct* → assign Ilias → placement puzzle
  - *Glyph-lock on a buried engine* → assign Sefa → trace or fix-the-line challenge
  - *Jammed conveyor or grounded ferry* → assign Bryn → pipeline builder or repo puzzle
  - A companion's options on an obstacle depend on how well you've mastered the related concepts. Locked options show a "needs mastery of X" hint.
- **Expeditions (side practice):** at an inn, send a companion on a timed expedition (e.g., "patrol the Hollow Directory"). When they return, you answer a short batch of due challenges to resolve it, and get rewards. This gives you a quick 5-minute review mode.

### 7.8 Bosses
- One boss at the end of each tier, plus a region capstone. Bosses are **multi-phase exams**:
  - **Linux bosses:** phases of command challenges, often a chained scenario (find the file → fix its permissions → restart the service).
  - **Systems design bosses:** follow the interview framework. Example, **URL Shortener capstone:**
    1. *Requirements:* pick the functional and non-functional requirements from a list
    2. *Estimation:* QPS and storage for 5 years
    3. *API:* choose and complete the endpoints
    4. *Data model and ID generation:* choose a schema and a key-generation strategy (base62 / counter / hash plus collision handling)
    5. *Architecture:* a placement puzzle. The boss attacks with **traffic spikes, a node failure, and hot keys**, and your design has to survive the simulation. You add a cache, replicas, and an LB to counter.
    6. *Deep dive:* trade-off questions on redirects (301 vs 302), analytics, and expiry
  - **Algorithm bosses:** follow the interview loop: *clarify (pick the constraints and edge cases) → examples (predict outputs) → brute force (name it and its cost) → optimise (name the pattern) → code (pass the tests) → complexity (state it)*. The boss "counters" a slow solution with a huge input that times it out, which forces the optimisation.
  - **DevOps bosses:** an incident or a broken release in phases: *detect (read the dashboard) → diagnose (logs, recent changes) → mitigate (roll back or flag off) → fix forward (repair the pipeline or config) → prevent (choose the post-mortem actions)*.
- Bosses can be re-fought from a "Hall of Echoes" for practice.

### 7.9 Side quests
- Optional practice framed as story quests, e.g., "The innkeeper's ledger is scattered across the cellar. Find every `.log` file larger than 1 MB" (a `find` challenge).
- Each tier has 2–4 side quests that reward gear, gold, or lore.

### 7.10 The Mentor
- **Old Thessaly**, the last Lorekeeper. She is a scripted NPC who appears in every town (through a waystone).
- **Lessons:** each concept has a short lesson (about 150–400 words, with examples and a diagram where helpful). She teaches it when you first meet the concept, and you can replay it any time.
- **The Codex:** an in-game library of every unlocked lesson, searchable, with a "cheat sheet" view per tier.
- **Hints:** in battle she offers progressive hints (with costs: Focus, or a Man-Page Scroll).
- Everything is pre-written and offline. No AI needed. (An optional AI mentor could be added later.)

### 7.11 Skill dashboard (in-game)
A menu screen called **"The Atlas of Mastery"**:
- Mastery heatmap per region → tier → concept
- Concepts due today, and your review streak
- Accuracy trend, weakest concepts, and time played
- Progress to the next gate

---

## 8. Content system

### 8.1 Content is data
All learning content lives in `content/` as YAML. Claude writes it, and you can edit or add to it without touching code.

```
content/
  regions/linux/region.yaml
  regions/linux/tiers/01_foundations/
    concepts.yaml      # concept ids, lessons, prerequisites
    challenges.yaml    # all challenges for those concepts
    enemies.yaml       # enemy types → concept mapping
    quests.yaml
  regions/systems_design/...
  items.yaml
  dialogue/...
```

**Example challenge:**
```yaml
- id: linux.perm.chmod_octal.003
  concept: linux.perm.chmod_octal
  type: fill_blank
  difficulty: 2
  prompt: "Owner can read and write; nobody else can do anything. chmod ___ secret.txt"
  answers: ["600"]
  explanation: |
    Octal digits are owner/group/other. r=4, w=2, x=1.
    Owner rw = 4+2 = 6; group and other = 0 → 600.
  wrong_explanations:
    "644": "644 still lets group and others read the file."
    "700": "700 gives the owner execute, which the file doesn't need."
  tags: [interview, security]
```

**Example simulated-shell challenge:**
```yaml
- id: linux.fs.mkdir_p.001
  concept: linux.fs.mkdir
  type: shell
  prompt: "Create the nested path logs/2026/dec in one command."
  fs_initial: { cwd: /home/hero, tree: {} }
  check:
    fs_exists: [/home/hero/logs/2026/dec]
  accepted_examples: ["mkdir -p logs/2026/dec"]
  explanation: "`-p` creates parent directories as needed and doesn't error if they exist."
```

### 8.2 Content pipeline
- A **validator script** (`tools/validate_content.py`) checks the schema, unique IDs, that every concept has a lesson and at least N challenges, that every enemy maps to an existing concept, and that shell challenges are solvable (it runs `accepted_examples` through the simulated shell).
- A build step compiles the YAML into one JSON bundle that the game loads (faster, and works in the web build).
- Runs in **CI** (GitHub Actions, free) on every commit. This doubles as DevOps practice.

### 8.3 Content volume targets
- About 5–8 challenges per concept (variants stop you memorizing a single question).
- Linux: about 90 concepts and 500+ challenges across all 9 tiers.
- Systems Design: about 80 concepts and 450+ challenges, plus 10+ case-study bosses.
- Algorithms: about 70 concepts, each with generators, and about 150 original hand-written problems with reference solutions in Python (Java and C for the language tracks).
- DevOps: about 70 concepts and 400+ challenges, plus about 30 shipment and incident scenarios.

---

## 9. Simulated shell (Linux)
- A Python **virtual filesystem**: directories, files with contents, permissions, owners, and symlinks.
- It parses a growing subset of commands. The MVP needs `pwd ls cd mkdir touch cp mv rm cat head tail less(view) echo chmod chown whoami id`, plus `man`/`--help` stubs.
- Later tiers add pipes and redirection, `grep find sort uniq wc cut sed(subset) awk(subset)`, and simulated `ps`/`kill`/`systemctl`/`ip`.
- A challenge is checked by **resulting state** (files exist, permissions match) and/or **output**, so several correct commands are all accepted.
- Unsupported commands get an in-world reply ("That incantation is unknown in these halls"), not a crash.
- Optional, later: **"Real Shell Trials"**. Graduation exercises at the end of each tier that you run in real Linux (WSL on your PC) and check off by pasting the output.

### 9.1 Simulated tools for the Forge Isles
The shell grows into the Forge Isles' tools the same way, **simulated**, not real:
- **`git`** in a simulated repository: commits, branches, merges (with conflicts you resolve), rebase, `log`/`diff`/`status`, tags and remotes. Checked by the resulting history.
- **`docker`** and **`kubectl`** that act on a simulated engine and cluster: `build` reads your Dockerfile and reports layers, cache hits and image size; `kubectl apply/get/describe/rollout` act on simulated objects whose pods start, fail probes or crash-loop according to your manifest.
- A **YAML/HCL checker** for config-craft challenges: it parses the file and checks its structure (the right keys, ordering where it matters, no secrets in plain text), so any correct layout passes.

### 9.2 Code execution (the Cipher Wastes)
"Write the code" challenges run **your real code**:
- **Python** (desktop and web): runs in a separate process with a time limit (about 2 seconds), a memory cap, no network and no file access outside a temporary folder. The web build runs Python inside the browser's own WebAssembly interpreter, with the same time limit.
- **Java and C** (desktop only): use a JDK and a C compiler (`gcc` or `clang`) **if they're installed**. The game checks for them in Options and explains how to install them for free. Without them, Java and C challenges fall back to trace, fix-the-line and Parsons formats.
- **Tests:** every problem has a few visible examples, plus **hidden generated tests**: random inputs checked against a reference solution, edge cases (empty, one element, duplicates, negatives, maximum size), and one large input that only an efficient solution finishes in time.
- **Feedback** shows the first failing test (input, expected, got) or "too slow on n = 100,000", the run time, and then the model solution with its explanation. A pass on the first run counts as "good" for spaced repetition, a pass after a hint or failed runs as "hard".
- The code you write never leaves your machine. It's your own code, run locally, the same as running it in a terminal.

## 10. Simulations

### 10.1 Systems design: the traffic simulation
- The placement grid supports these components: Client, DNS, CDN, Load Balancer, App Server, Cache, SQL DB (primary/replica), NoSQL DB, Queue, Worker, Object Store, and Rate Limiter. More unlock by tier.
- Each component has simple stats: capacity (QPS), latency, cost, and availability.
- A **traffic simulation** sends a request mix (read/write ratio, peak QPS, hot keys) through the graph. It reports p99 latency, errors, availability, and cost against the challenge's requirements.
- The simulation is deliberately simplified. It teaches intuition (caches absorb reads, replicas scale reads, queues smooth spikes, single points of failure are fatal), not exact numbers.
- **As built in M2** (`game/learning/designsim.py`, `game/scenes/design.py`): the "placement grid" is a fixed pipeline (Users → CDN → LB → app servers ×N → cache → DB + replicas) with knobs for each stage, so it plays well on a keyboard. A challenge's `palette` decides which knobs are unlocked (cache and replicas wait for later tiers). After each run, every requirement shows PASS/FAIL, each node is coloured by load, and hints name the bottleneck. An optional "one app server dies" run tests for single points of failure.

### 10.2 Shipment simulation (the Forge Isles)
The Forge Isles' equivalent of the traffic simulation:
- A **pipeline** is a chain of stages you choose and order: checkout, lint, unit tests, integration tests, build image, scan, push to registry, deploy to staging, smoke test, manual approval, deploy to production. A **release strategy** (all-at-once, rolling, blue-green, canary with a % and a watch time) and a **rollback rule** finish it.
- Each scenario sends a stream of **changes** through it. Some changes carry hidden problems: a failing test, a flaky test, a vulnerable dependency, a leaked secret, a config that only breaks in production, a slow memory leak, a bad database migration.
- The simulation reports which problems were **caught and where**, which reached users, the **blast radius** (how many users saw errors, and for how long), lead time, and cost. Each requirement shows PASS/FAIL, with hints in the style of the design board ("the leaked key reached the registry: nothing scans for secrets before push").
- Like the design board, it teaches the shape of the trade-offs (catch problems early; canaries limit blast radius; more gates slow you down), not exact numbers.

---

## 11. MVP and milestones

### M0: Engine skeleton
Window and scaling; scene manager; tile maps from Tiled; player movement and collision; dialogue boxes; menus; content loader and validator; save/load. Placeholder art.

### M1: **MVP, Linux Tier 1–2 slice** ✅ first playable
- **1 town:** Rootholm (inn, shop, mentor, bounty board, 1–2 NPC side quests)
- **1 dungeon:** The Hollow Directory (3 floors, built to mirror a real directory tree)
- **30 challenges** across about 12 concepts:
  - Navigation and paths (8), file operations (8), viewing files and help (4), permissions basics (10)
- About 5 enemy types, plus **1 boss:** *The Gatekeeper of the Sealed Vault* (a 3-phase permissions/navigation scenario)
- Combat (Attack/Skill/Item/Run), wrong answer → explanation → retry, spaced repetition, the mentor and Codex, a basic Atlas of Mastery dashboard
- 1 companion (Maren) with tasking on at least 2 obstacles
- Simulated shell covering the MVP command set
- Desktop build, plus a web build that is playable on a phone
- Save file with cloud-folder sync (§12.3)

**Definition of done:** you can play from a new game to the boss in about 2–3 hours. Every challenge has an explanation. Spaced repetition brings back missed concepts the next day. The content validator passes in CI.

**Status (2026-12-13):** M0 and the desktop part of M1 are built and tested, including a headless play-through from new game to defeating the boss. Still to do for M1: the pygbag web/phone build with touch controls and command-builder tiles. Not in M1 yet: gear, and the expeditions and "Real Shell Trials" from §7.7 and §9.

### M2: Systems Design slice ✅
- Spire Lowtown and a dungeon covering SD Tiers 1–2, with 30 challenges, the placement puzzle and traffic simulation, and 1 boss. Ilias joins.
- The Spire region is unlocked from the start (for v1, both regions are open, so you can switch subjects when you want).

**Status (2026-12-14):** Built and tested.
- **The Spire.** Spire Lowtown (inn, shop, Thessaly's waystone, Bounty Board, 2 side quests) sits on the south road from Rootholm. The Gatehouse is 2 floors: the Collapsed Aqueduct obstacle for Ilias, then the Tide Gate (80%) and the 3-phase boss *The Thronging Tide*.
- **Content.** 13 SD concepts with lessons and 27 hand-written challenges, plus scenarios. New challenge types: `estimate` (±50% tolerance by default; accepts 3.5k, 2 million, 500GB) and `design` (the simulation).
- **Ilias** joins in Lowtown. His Blueprint skill draws design and estimate challenges.
- **Engine.** Companions and followers are generic. Respawn and mentor advice depend on the region. A boss's win flag and ending come from its data.
- **Dynamic challenges** (added at the player's request, see Decisions): 67 generators across all 25 concepts.
- **Tests.** The headless play-through now continues through Chapter Two to the Tide.

### M3: SD Tiers 3–4 + **URL Shortener capstone** ✅
**Status (2026-12-14):** Built and tested.
- **The upper Gatehouse.** Stairs behind the Tide's throne open once the Tide falls.
  - The **Archive Vaults** (Tier 3: Data) hold the Toppled Ledger-Stacks obstacle for Ilias (sharding), Archivist Pell-Ruun's read-replica quest, and the Archive Gate.
  - The **Mirror Halls** (Tier 4: Caching) hold the Shattered Great Mirror obstacle (a hot key), Mirror-keeper Ysolde's LRU riddle, the Mirror Gate (Tiers 3–4 at 80%), and the capstone boss.
- **The capstone.** *The Abridger* is a 6-phase URL-shortener interview: requirements (choose all), storage estimate (about 3 TB), API, base62 code length, the architecture design (3,000 rps, viral hot links, survives a failure), and the 301 vs 302 deep dive. Its health can't drop below 1 until every seal breaks, so all 6 phases always get played. Winning sets `chapter3_complete` and plays the Chapter Three ending.
- **Content.** 11 new concepts (SQL vs NoSQL, indexes, replication, sharding, consistent hashing, id generation, cache patterns, eviction, TTL and invalidation, hot keys, Redis) with lessons, 28 hand-written challenges, 6 enemies, and generators for every concept (97 in total across both regions).
- **Simulation.** Adds DB shards and hot keys. Hot-key reads land on one shard unless cached; replicas copy every write; only shards split writes. The design board shows only the knobs a puzzle uses.
- **New challenge type.** `multi` (choose all that apply). Fill-in answers can also accept a list in any order.
- **Engine.** Mentor advice works in stages (Tide Gate → Archive Gate → Mirror Gate). The Atlas lists every gate found on the maps. There are new archive and mirror tile themes, battle backdrops, and enemy art.
- **Tests.** 41 pass. The headless play-through continues through Chapter Three and checks that all 6 capstone phases are played.
### M4: Linux Tiers 3–6 ✅
**Status (2026-12-15):** Built and tested.
- **The world.** A stair behind the Gatekeeper's hall (open once it falls) leads down through four new areas. Maren does every obstacle.
  - The **Flowing Channels** (Tier 3: Text and pipes): a sluice-gate (`grep … > file`), Sluicewarden Hollis's quest (`sort | uniq -c | sort -rn | head`), and the Weir Gate (Tier 3).
  - The **Restless Barrows** (Tier 4: Processes): a burial seal (`bg`), Gravekeeper Corvin's quest (`nohup … &`), the Mound Gate (Tiers 3–4), and the boss *The Hydra of Forks*. Its 4 phases are: count the heads, find the heart's PID, `pkill -9` heads that ignore TERM, and kill a zombie's parent. It sets `chapter_root2_complete`, and a stair behind its mound opens.
  - The **Scriptorium of the Wardens** (Tier 5: Shell scripting): a door run by a script (satisfy its `if [ -f … ] && [ … = … ]`), Scribe Ottoline's cron quest, and the Lectern Gate (Tier 5).
  - The **Keep of Daemons** (Tier 6: Packages, services, logs): a portcullis service (`systemctl enable --now`), Castellan Brune's `apt install` quest, the Daemon Gate (Tiers 5–6), and the region boss *The Unwaking Daemon*. Its 4 phases are a real incident: read its journal, fix the config with `sed -i` (without touching the other 80), kill the process squatting on :8080, then start and enable it. It sets `chapter_root3_complete` and plays the Rootlands ending.
  - Mentor advice now runs through all five Rootlands stages.
- **The shell (§9).** Rewritten as a real parser and executor.
  - **Syntax:** pipes, `&& || ;`, redirection (`> >> 2> 2>&1 &> <`, `/dev/null`), `$(…)`, `$((…))`, `${x%pat}`, globs, quoting and word splitting, `if`, `for`, `while`, functions, `local`, `[ ]` / `[[ ]]` / `test`, `set -euo pipefail`, and real scripts with arguments and exit codes, run in a child shell.
  - **Text tools:** grep, find, sort, uniq, wc, cut, tr, sed, tee, xargs, and a small awk interpreter.
  - **Simulated processes:** ps, top, pgrep, kill and its signals, jobs, bg, fg, nohup, zombies and orphans, and env/export.
  - **Simulated system:** systemd (systemctl, units, enable vs start, failed units with logged causes), journalctl (-u, -p, -n, -g), apt/dnf/dpkg, and crontab.
  - Challenge checks can test processes, services, packages, cron (compared by meaning), environment, file contents, `must_use` and `forbid`.
- **Write the script.** `type: code` with `script:` opens the editor in bash mode. The player's script runs in the simulated shell against hidden setups, with its own arguments, files and stdin. There are 8 original script problems; every model solution passes and every starter fails (the validator checks both).
- **Content.** 27 concepts with lessons, 110 hand-written challenges, 51 generators, 12 enemies, 4 quests, 2 bosses, and new tile themes, battle backdrops and monster art (eel, spider, ghoul, candle, hydra, daemon). Every shell answer and every bash trace answer comes from running it in the simulated shell.
- **Tests.** 66 pass. The headless play-through continues from the Cipher Wastes through all four areas: both bosses, every gate, obstacle and quest, and a script written in the editor.
### M5: SD Tiers 5–7; Linux Tiers 7–9 ✅
**Status (2026-12-17):** Built and tested.
- **The deep Rootlands.** A stair behind the Unwaking Daemon (open once it falls) climbs into three new areas. Maren does every obstacle.
  - The **Signal Towers** (Tier 7: Networking): a silent mast with a wrong default route (`ip route replace`), Signalwright Oriel's quest (`scp` with key login), and the Mast Gate.
  - The **Deep Strata** (Tier 8: Storage): a stalled ore cart (an `/etc/fstab` line by UUID with `nofail`, proved with `mount -a`), Delver Hask's symlink quest, and the Seam Gate.
  - The **Kernel's Heart** (Tier 9: Internals): a choked furnace (`strace` finds the missing file), Forgekeeper Ilse's persistent `sysctl` quest, the Heart Gate (Tiers 8–9), and the boss *The Oom Reaper*. Its 5 phases are a real incident: find the OOM kill in `dmesg`, free a disk held by a deleted-but-open file, remove a stale `/etc/hosts` line, fix a cgroup memory limit, and close the firewall to all but SSH and HTTPS. It sets `chapter_root4_complete`.
- **The upper Spire.** A stair behind the Abridger leads up. Ilias does every obstacle.
  - The **Messenger Guild** (Tier 5: Messaging): a heap of undelivered letters (how many couriers keep up), Postmistress Wynn's token-bucket quest, and the Seal Gate.
  - The **Council of Nodes** (Tier 6: Consensus): a sundered council table (only the majority may decide), Elder Corwen's vector-clock quest, and the Ballot Gate.
  - The **Bulwark** (Tier 7: Reliability): a breach in the rampart (find every single point of failure), Captain Sorrel's error-budget quest, the Rampart Gate (Tiers 6–7), and the boss *The Cascade*. Its 6 phases: nines in series, a slow dependency (timeouts, breakers, fallbacks), a retry storm, double charges (idempotency), a split cluster (majority quorum and fencing), and a lost region (warm standby). It sets `chapter4_complete`.
  - Mentor advice runs through all the new stages in both regions.
- **The shell (§9).** Three new simulated layers.
  - **Networking:** interfaces and routes (`ip`), sockets (`ss`, `netstat`), `ping`, `traceroute`, DNS (`dig`, `host`, `nslookup`, `getent`, `/etc/hosts` first), `curl` with real exit codes (6, 7, 22, 28), redirects and headers, `ssh` with keys, `ssh-keygen`, `ssh-copy-id`, `scp`, `rsync`, and `ufw`.
  - **Storage:** disks and partitions (`lsblk`, `blkid`, `mkfs`), `mount`, `umount` (with busy checks), `/etc/fstab` and `mount -a`, `df -h -i -T`, `du`, inodes and link counts, hard and symbolic links (`ln`, `readlink`, `realpath`, `stat`), and space held by deleted-but-open files.
  - **Internals:** a live `/proc` (per-process cmdline, environ, limits, cgroup, fd links; meminfo, loadavg, mounts, `/proc/sys`) and `/sys`, `strace` (with `-e`, `-c`, `-p`), `lsof` (including `+L1`), `sysctl` and `/etc/sysctl.d`, `ulimit`, `free`, `vmstat`, `iostat`, `dmesg`, `lsns`, SELinux and AppArmor status, and `sshd -t / -T`.
  - Config checks for `sshd_config` (first value wins) and `fstab`.
- **Content.** 37 concepts with lessons, 6 tiers of hand-written challenges, 59 new generators, 18 enemies, 6 quests, 2 bosses, 6 maps, and new tile tints, battle backdrops, obstacle art and monster art (reaper, cascade).
- **Polish.** The shell accepts lines up to 240 characters, and each estimate shows the range it really accepts.
- **Tests.** 106 pass. The headless play-through now also climbs the upper Spire and the deep Rootlands: every gate, obstacle and quest, and both bosses through every phase.
### M6: SD Tiers 8–9 case studies; polish; full story
### M7: **Cipher Wastes slice** (Algorithms Tiers 1–3) ✅
- Duneward (town), the Sunken Bazaar and the Twin Colonnades (dungeons), and a tier boss. Sefa joins.
- The new challenge types: name the pattern, complexity, trace, fix the line, write the code (Python), and Parsons on phones.
- The **code runner** (§9.2), with generated hidden tests, a time limit and feedback.
- About 15 concepts with lessons, and generators for each.

**Status (2026-12-14):** Built and tested (Python; Java and C stay in M8).
- **The world.**
  - The east road from Rootholm leads to **Duneward**, an oasis town with an inn, a shop, Thessaly's waystone, the Bounty Board, Sefa and Surveyor Hadi's quest. The Glyph Market to the south (Tier 1) has encounters.
  - The **Sunken Bazaar** (Tier 2) holds a glyph-lock for Sefa (trace), Spice-merchant Lutfa's code quest, and the Bazaar Gate (Tiers 1–2 at 80%).
  - The **Twin Colonnades** (Tier 3) hold a window-lock for Sefa (fix the line), Twin-keeper Ossa's code quest, the Engine Gate (Tiers 1–3), and the tier boss *The Mirage Engine*.
  - For now the road is open from the start, like the Spire. Gating it behind the Spire capstone (§5) is one `requires_flag` on the warp.
- **The boss.** The Mirage Engine runs the interview loop in 6 phases: clarify (choose all), examples (trace), brute force and its cost, optimise (name the pattern), code (real tests, with a 200,000-day input that times out the O(n²) answer), and complexity. Its health can't drop below 1 until every phase is played.
- **The code runner (§9.2).** The player's Python runs in a separate process, in a throwaway folder, with the socket module disabled. It has a 6 s limit on the small tests and a 2 s limit on the large one. Each problem's expected answers come from running its model solution, so nothing is typed in by hand. Tests are the visible examples, edge cases, about 25 random tests, and one large input. Feedback shows the first failing test (input, expected, got), errors with line numbers (highlighted in the editor), "too slow on n = 200,000", or the run time.
  - A pass on the first run counts as "good"; a pass after failed runs counts as "hard".
  - F4 gives up and shows the model solution.
  - The editor keeps Python indentation (auto-indent after a colon, Tab and Shift+Tab, Backspace removes a whole level), has undo and paste, and uses syntax colours. F3 shows the full problem.
  - There's no memory cap on Windows (only on Linux and macOS).
- **New challenge types:** `trace`, `complexity` (accepts O(n log n), n*log(n), nlogn, n²…), `fix` (pick the line, then its replacement), `parsons` (arrange lines plus one distractor; independent assignments may come in either order), and `code`. "Name the pattern" is `mc` with that label.
- **Content.**
  - 15 concepts with lessons, 48 hand-written challenges, 9 enemies, 3 quests, and 15 original problems (`game/learning/problems.py`).
  - 52 generators. Their snippets are executed to compute answers. Fix-the-line puzzles plant a known bug in a model solution and are kept only if the hidden tests really catch it. A step limit guards against planted endless loops.
- **Sefa** joins in Duneward. Her *Recurrence* skill draws code, trace, fix, Parsons and name-the-pattern challenges. Battles now fit a party of four.
- **Tests.**
  - 58 pass. They include runner tests (a wrong answer, too slow, errors with line numbers, endless loops, no network, in-place judging) and editor indentation tests.
  - The validator runs every model solution through the real runner.
  - The headless play-through now goes on through the whole Wastes slice. It submits an O(n²) answer and checks that it's caught as too slow, then fights all 6 phases of the Engine.
- **Not yet:** Parsons as the automatic phone fallback for code (it's waiting on the web build), and the Java and C tracks (M8).

### M8: Algorithms Tiers 4–9 + both capstones, plus the Java and C tracks
**Status, part one (2026-12-20):** Tiers 4–5 and the Oracle's Ledger are built and tested. Tiers 6–9, the Clockwork Oracle, and the Java and C tracks are still to do.
- **The world.**
  - A stair behind the Mirage Engine opens once it falls and leads down to the **Caravan Road** (Tier 4: Stacks, queues, linked lists). It holds the Tangled Wagon-Train for Sefa (fix a chain reversal whose prev runs ahead of cur), Lookout Teodor's quest (`next_taller`, a monotonic stack), and the Wagon Gate.
  - The **Hourglass Ruins** (Tier 5: Binary search and sorting) hold the Stopped Hourglass for Sefa (a lower bound with `hi = mid - 1`), Sandwarden Nasrin's quest (`merge_bookings`), the Oracle's Gate (Tiers 4–5 at 80%), and the capstone.
  - There are 2 new tile themes with battle backdrops (walls of stacked crates over a rutted road; buried hourglass halls), 2 obstacle sprites, and monster art (crate stacker, queue camel, sand sentinel, the Ledger). Sefa's guide knows both new gates.
- **The capstone.** *The Oracle's Ledger* follows §6.3's plan in 6 phases: choose (sort, then compare neighbours), cost (O(n log n)), trace (a page of arrivals), write (`smallest_gap`, with a 150,000-arrival test that times out the O(n²) answer), tighten (five million arrivals, but every one is a minute of the day: count instead of sorting, and more than 1,440 arrivals means a gap of 0), then fix the counting version's off-by-one (`[False] * 1439`). It sets `chapter_wastes2_complete` and plays the second Wastes ending.
- **Linked lists in the code runner.** A problem can mark arguments as chains (`linked`) and say it returns one (`linked_ret`). Tests stay JSON lists; the runner turns them into real `Node(val, next)` objects inside the sandbox, and turns the returned chain back into a list to judge it. A chain that loops back is reported as a wrong answer, not a hang. A recursive solution fails the 200,000-node test with a RecursionError, which teaches why the loop version matters.
- **Content.** 11 concepts with lessons, 51 hand-written challenges, 6 scenarios, 6 enemies, 2 quests, and 16 original problems: `balanced_seals`, `rune_eval`, `next_taller`, `window_max`, `drop_value`, `merge_chains`, `reverse_chain`, `count_below`, `min_capacity`, `widest_spacing`, `count_inversions`, `sort_by_rank`, `smallest_gap`, `fewest_rafts`, `merge_bookings`, `rooms_needed`.
  - Every new concept has 5–7 generators (`game/learning/generators_alg2.py`): traces computed by running the model solutions, name the pattern, write the code, Parsons, and fix-the-line. Fix-the-line gained mutations for stacks, chains and searches (`.pop()` → `[-1]`, `<=` ↔ `>=`, `prev.next =` → `prev =`, and so on), so 14 of the 16 problems make bug puzzles.
- **Tests.** 115 pass (1 skipped), with new runner tests for Node chains, deep recursion, looped chains, a too-slow capacity search and two-variable complexities (`O(q log n)`, `O(n + k)`). The headless play-through now goes from the Mirage Engine down the new stair, through both maps (every obstacle, quest and gate), and through all 6 phases of the Ledger.
### M9: **Forge Isles slice** (DevOps Tiers 1–4 + the Broken Conveyor capstone) ✅
- Port Tallow, the Ledger Docks, the Assay Works, the Crate Yards and the Conveyor Foundry. Bryn joins.
- The simulated `git` and `docker` (§9.1), the config checker, and the **shipment simulation** (§10.2).
- Optional "Real Forge Trials": build and push a real container and a real GitHub Actions workflow for a tiny sample app (the same idea as Real Shell Trials).

**Status (2026-12-16):** Built and tested.
- **The world.**
  - Rootholm's west road opens once the Gatekeeper falls and leads to **Port Tallow**, the harbour town. It has Bryn Ashlock the Forgewright, an inn, a shop and Clerk Sabine's `git commit` quest. The Docks stay closed until Bryn joins.
  - The **Ledger Docks** (Tier 1: Version control) hold the grounded ferry (resolve a real merge conflict), Harbourmaster Quill's tags quest, and the Tally Gate.
  - The **Assay Works** (Tier 2: Build and test) hold a jammed belt (make), Assayer Fenn's requirements quest (a config file), and the Assay Gate.
  - The **Crate Yards** (Tier 3: Containers) hold an idle crane (`docker run -p`, logs), Kesh's Dockerfile quest, and the Crane Gate.
  - The **Conveyor Foundry** (Tier 4: CI) holds a feeder belt, the Conveyor Gate, and the capstone *The Broken Conveyor*. Its 5 phases are detect, mitigate, fix forward, gate merges, and prevent, and the last phase is a full pipeline design. It sets `chapter_forge1_complete` and plays the Forge ending.
  - There are 4 new tile themes and battle backdrops, plus monster art (gull, crab, knight, imp, whale, rat, mimic, conveyor).
- **Bryn** joins in Port Tallow. Her *Temper* skill draws config, pipeline and DevOps shell challenges, and she clears the ferry and conveyor obstacles. Battle and status screens now fit a party of five.
- **Simulators (§9.1).**
  - **Simulated `git`:** commits, branches, merge (fast-forward, conflicts with markers), rebase, stash, reset, revert, reflog, tags, remotes (push rejected, then `pull --rebase`), and `.gitignore`.
  - **Simulated `docker`:** a real layer cache, `run -p/-e/-d`, exec, logs, curl to published ports, tag/login/push, history, and `compose up`.
  - **`make`:** with the gcc stand-in, it does incremental rebuilds by file age.
  - **Multi-step shell puzzles:** each command is a step; F5 starts over and F4 gives up.
- **The config checker** (`type: config`). The player writes a workflow, Dockerfile, compose file, `.gitignore`, requirements, pyproject or Makefile in the editor. Rules check behaviour rather than text: which events and branches trigger the workflow, whether the image builds and runs as non-root, whether a second `make` rebuilds only what changed, and so on. Every model solution passes and every starter fails (the validator checks both).
- **The shipment simulation (§10.2)** (`type: pipeline`). The player orders stages and picks a release strategy (all at once, rolling, blue-green, canary with size and watch time), a rollback mode and a flaky-test policy. Then "run the week" sends that week's changes (broken tests, flaky tests, vulnerable libraries, leaked secrets, slow leaks…) through the pipeline and reports lead time, harm to users, and pass/fail on each goal.
- **Content.** 33 concepts with lessons, 122 hand-written challenges (39 shell, 22 config, 5 pipeline…), 13 boss and quest scenarios, 15 generators, 13 enemies and 4 quests.
- **Tests.** 93 pass (1 skipped: the real-Docker trial test), including 16 simulator tests and 7 trial-checker tests. The headless play-through continues from the Keep of Daemons through all of the Forge Isles: every gate, obstacle and quest, a config file in the editor, a pipeline on the board, all 5 phases of the Conveyor, and the trials hall (copy the app, read a brief, run a real check). The validator now also rejects duplicate challenge and concept ids.
- **The Real Forge Trials** (added 2026-12-16). Forgemaster Hale in Port Tallow opens them once the Broken Conveyor falls. She copies *Tallow Scales* (a tiny standard-library web app with tests, a `.env` that must stay private, and a brief, TRIALS.md) to `Documents/Shell and Spire Trials/tallow-scales`, which `SHELL_SPIRE_TRIALS` can override. She never overwrites the player's files. "Check my work" runs real checks in the background:
  - **The Crate Trial:** the Dockerfile's base is pinned; the real `docker build` succeeds; the image is under 250 MB and runs as a user other than root; there's no `.env` or `.git` inside (read from `docker export`); it has a HEALTHCHECK; on a random port it answers `/health` and `/weigh`; its HEALTHCHECK passes when run inside it; and it's pushed with a version tag to a local registry on localhost:5000 (or 5001).
  - **The Conveyor Trial:** the workflow runs on pushes to main and on pull requests; it checks out, sets up Python and runs the tests; it builds the image only after the tests pass; actions have versions; there are no secrets in plain text. Also: `.env` isn't committed; the latest commit's run is green on GitHub; and an earlier run went red. It reads the public GitHub API (a `GITHUB_TOKEN` in the environment covers private repos; it's only sent to api.github.com).
  - Each trial rewards 300 gold and an item. The checker's tests use a fake docker and a fake GitHub. A test against the real Docker runs with `SHELL_SPIRE_REAL_DOCKER=1`.
  - **Not yet verified against a live Docker engine:** this machine's Docker Desktop (4.23) started but its engine never answered.

### M10: DevOps Tiers 5–9 + the Burning Fleet, with simulated `kubectl` and Terraform plans, plus the real local-cluster trial ✅

**Status (2026-12-16):** Built and tested.
- **The world.** A stair north of the Conveyor Foundry opens once the Broken Conveyor falls. It leads through five new maps, each with a Bryn obstacle, a quest, a tier gate, a save point and chests:
  - The **Shipwright's Slip** (Tier 5: Delivery): a half-launched hull (a canary with automatic rollback, on the pipeline board) and Corra's zero-downtime table migration.
  - The **Cartographers' Isle** (Tier 6: Infrastructure as code): a disputed chart (find drift with `terraform plan`, then apply it away) and Venn's `for_each` buckets.
  - The **Hive Docks** (Tier 7: Orchestration): a sealed cell (a readiness probe on the wrong port leaves a service with no endpoints) and Isolde's autoscaler showing `<unknown>`.
  - The **Lighthouse Watch** (Tier 8: Observability): a dark lamp (read a dashboard: the flag flip, not the deploy, caused it) and Brannock's noisy pages.
  - The **Bastion Reef** (Tier 9: Security and cost): a rusted portcullis (cut a wildcard IAM policy down to two actions) and Mabli's oversized server.
  - **The Burning Fleet** waits behind the Fleet Gate (Tiers 8 and 9). Its five phases are detect (a dashboard), diagnose (count errors by version in a log), mitigate (`kubectl rollout undo`), fix forward (a manifest with probes, resources and `maxUnavailable: 0`) and prevent (post-mortem actions). It sets `chapter_forge2_complete` and plays the new ending.
  - There are 5 new tile themes with battle backdrops, 5 obstacle sprites and the fleet's art. Bryn's guide knows every new gate.
- **Simulated Terraform** (`tfsim.py`).
  - **Language:** a real HCL subset with variables (validation, `TF_VAR_`, `-var`, `-var-file`), locals, `count`/`for_each`, local modules, outputs, splats and the common functions.
  - **Plan:** create, update, replace and delete, with `(known after apply)` values, `prevent_destroy`, `ignore_changes`, `-target` and `-replace`. Saved plans go stale. A held state lock can be cleared with `force-unlock`.
  - **The isles cloud:** six resource types, drift from hand edits, `refresh`, `import`, `state list/show/rm/mv`, and monthly costs. An `isles` CLI makes hand changes for drift puzzles.
- **`kubectl`.** M9's cluster simulation (`kubesim.py`) now runs the T7 and boss puzzles. Changes this milestone: `deploy/x` picks pods of the newest ReplicaSet, apply prints `deployment.apps/x created`, and restart times stay within the pod's age.
- **Config checker.**
  - **New kinds:** `k8s` (checks that the manifests apply, become ready and serve, plus probes, resources, env from secrets, the update strategy, endpoints, HPA, ingress and image), `terraform` (plan results, replacements, variables, modules, tags, private buckets, no secrets) and `iam` (a policy evaluator with allows/denies and no wildcards).
  - **Dashboards** on multiple-choice questions: up to three time series with warning lines and numbered change markers, and a changes/logs pane toggled with Tab.
- **Content.** 36 new concepts (69 for the region) and 150+ new hand-written challenges, with 276 regular ops challenges in all. There are 15 new scenarios, 12 new generators, 15 new enemies and 5 quests. The validator now catches duplicate enemy ids, a map NPC whose quest belongs to another region, and malformed dashboards.
- **The Hive Trial** (the third Real Forge Trial; it opens once the Hive Gate is cleared; 400 gold).
  - **What the player does:** on a local cluster (kind, minikube, k3d or Docker Desktop), run Tallow Scales with ≥2 ready replicas, a pinned image, probes, a memory limit and a Service with endpoints. Then break the liveness probe and watch it restart, roll out a new version, and roll it back.
  - **What the checker does:** it only reads (`kubectl get … -o json`), refuses any context that doesn't look local, and finds the broken probe and the rollback in the ReplicaSet history. The brief is Trial 3 in TRIALS.md.
- **Tests.**
  - 106 pass (1 skipped), with 9 new simulator tests and 4 Hive Trial tests using a fake kubectl.
  - The headless play-through goes on from the Foundry through all five maps (every obstacle, quest and gate) and all 5 Fleet phases, then opens the Hive Trial's brief.
  - **Not yet verified against a real cluster:** this machine's Docker engine doesn't answer, so kind can't run here.

### Later: the joined final arc across all four regions, optional AI mentor

---

## 12. Technical design

### 12.1 Stack
| Concern | Choice | Why |
|---|---|---|
| Language | **Python 3.12** | Your main language; you learn by reading the code |
| Engine | **pygame-ce** (Community Edition) | Actively maintained fork of Pygame, good 2D support |
| Mobile / web | **pygbag** | Compiles the same pygame-ce game to WebAssembly so it runs in a browser and on a phone |
| Maps | **Tiled** editor (free) → JSON export, loaded by a small custom loader | Industry-standard tile editor |
| Content | YAML (authored) → JSON (built) | Readable to write, fast to load |
| Tests | pytest | Simulated shell, spaced repetition, combat math, content validation |
| CI | GitHub Actions (free) | Validate content, run tests, build the web version |
| Packaging | PyInstaller for a Windows .exe (optional) | Desktop distribution |
| Code runner (v2) | Python `subprocess` with time and memory limits; optional free JDK and `gcc`/`clang` for Java and C | Run the player's own solutions locally, offline (§9.2) |

### 12.2 Rendering
- Internal resolution **320×180**, scaled to the window in whole-number steps (16:9, crisp pixels). 16×16 tiles.
- A bitmap pixel font that stays readable for text-heavy challenges. Text speed and size are adjustable.
- Touch controls on mobile: a virtual d-pad and A/B buttons, plus tap targets in menus.

### 12.3 Saves and sync (offline-first)
- The save is a single **JSON file** holding progress, spaced-repetition state, inventory, and settings, with a schema version for migrations.
- **Desktop:** you choose the save folder in Options. Point it at a Google Drive, Dropbox, OneDrive, or Syncthing folder and your existing sync app moves it between machines. The game never goes online.
- **Phone (web build):** the save lives in browser storage. **Export/Import Save Code** (a copy-pasteable compressed string) or file download/upload moves it between the phone and desktop. (A browser can't read your Drive folder directly.)
- **Conflict safety:** every save carries a timestamp and device ID. On load, if the file is newer than your local cache, the game asks which one to keep. It keeps the last 5 backups.

### 12.4 Code layout (proposed)
```
game/
  main.py
  engine/      # scenes, input, rendering, audio, tilemap, ui widgets
  world/       # overworld, npc, encounters, triggers
  battle/      # battle state machine, enemies, party, damage
  learning/    # challenge types, srs.py, mastery.py, mentor, codex
  sim/shell/   # virtual filesystem + command interpreter
  sim/design/  # component graph + traffic simulation
  sim/code/    # (v2) code runner, test generators, reference solutions
  sim/forge/   # (v2) simulated git/docker/kubectl, config checker, shipment simulation
  save/
content/       # YAML (see §8)
assets/        # sprites, tiles, music, sfx (+ CREDITS.md)
tools/         # validate_content.py, build_content.py
tests/
```

---

## 13. Art and audio
- **Style:** broader 8/16-bit (limited but rich palette), not the 4-color handheld look.
- **Sources (free only):** Kenney.nl (CC0), OpenGameArt.org, and itch.io free packs. Check each pack's license before use.
- **Music:** free chiptune tracks (CC0/CC-BY) from OpenGameArt and itch.io. **SFX:** generated with jsfxr/bfxr (free).
- All assets and licenses are tracked in `assets/CREDITS.md`. Attribution appears in the in-game credits where required.
- Placeholder art is fine for M0–M1. Do an art pass once the gameplay loop is fun.

## 14. Success metrics
| Metric | Target |
|---|---|
| Habit | Playing on 5+ days a week |
| Retention | ≥85% first-try accuracy on due spaced-repetition reviews |
| Linux outcome | Complete all 9 tiers, then do the Real Shell Trials in WSL without reference material |
| SD outcome | Beat the URL Shortener capstone, then whiteboard it from scratch in ≤45 min (self-check against a rubric) |
| Algorithms outcome | Beat the Clockwork Oracle, then solve 3 unseen medium problems on a real practice site in Python within 30 min each, stating the complexity |
| DevOps outcome | Beat the Burning Fleet, then set up CI, a container build and a staged deploy for a small real project of your own, without a tutorial |
| Fun | You *want* to play on days you have time. If not, change the design, not the content |

## 15. Open questions and assumptions

**Assumptions I made (change any of these):**
1. Working title "Shell & Spire", world "Hollowmere", and character names are placeholders.
2. Defeat = return to the inn and lose 10% of gold. No permanent loss.
3. A tier's boss gate opens at **80% of the tier's concepts at Familiar or higher**.
4. Both v1 regions are open from the start. Region 3+ needs the previous capstone: the Cipher Wastes open after the Spire's first capstone (the URL Shortener), and the Forge Isles after you've beaten a capstone in each of the first three regions.
5. One fixed hero (name chosen at a new game), no class choice.
6. A GitHub repo (private, free) for code and CI.

**Decisions:**
- *2026-12-13:* **Claude builds everything.** No "build it yourself" tasks in the code. The code should still be readable and commented, so you can learn from it.
- *2026-12-13:* For M0–M1, maps are written as ASCII grids in YAML (`content/maps/`), not Tiled. This keeps content editable as plain text. Tiled can come in with the art pass.
- *2026-12-13:* M0–M1 use procedurally drawn placeholder art and sound (no downloaded assets yet). The free-asset pass comes later.
- *2026-12-13:* Art direction: a classic 16-bit JRPG feel, with original art (no sprites, characters or logos from existing games). This means chibi pixel sprites on a chunky 2x pixel grid, side-view battles with the party in a column on the right, blue gradient windows, textured terrain with mountains, and a pale ink-wash title screen with the party lined up. Music is calm and generated, so it never loops the same way (battles too).

- *2026-12-14:* **Dynamic challenges.** After the MVP, the player found they were recognising answers instead of working them out. Now every concept has generators (`game/learning/generators.py`, `generators_sd.py`) that build fresh challenges each time:
  - new file trees, permission bits, paths and numbers;
  - answers computed rather than stored;
  - for chmod, any spec that produces the target mode is accepted.

  About 65% of the challenges a battle asks are generated; the hand-written ones stay as the teaching core. A wrong answer's retry is a fresh **variant** of the same question, so reading the explanation and copying it doesn't work. The content validator runs every generator 40 times through the real judge, shell and simulation.

- *2026-12-14:* **v2 region order: the Cipher Wastes come before the Forge Isles** (your choice). Milestones M7–M8 (algorithms) are built before M9–M10 (DevOps).
- *2026-12-14:* **Real Java and C.** A free JDK and a free C compiler are installed on the desktop, so the Cipher Wastes' Java and C tracks run real code (§9.2). The trace and fix-the-line fallback stays for the phone build. Installed the same day: **GCC 16.2** (WinLibs, via winget) and **Microsoft OpenJDK 21** (already present; `JAVA_HOME` points to it).
- *2026-12-14:* **A real Kubernetes trial.** The Forge Isles' Tier 7 (orchestration) ends with an optional "Real Forge Trial" on a free local cluster (kind or minikube, running in Docker): deploy the sample app, break a probe, watch it restart, roll out a new version and roll it back. The simulated `kubectl` stays for in-game challenges.

**Questions for you:**
1. **Difficulty feel:** relaxed (generous HP, unlimited retries) or tense (real risk of defeat, so preparation matters)?
2. **Real Shell Trials:** do you want the optional real-Linux graduation exercises in WSL?
3. **Session shape:** should there be a "Daily Quest" mode (about 20 minutes: due reviews plus one new concept) for days you're short on time?
4. **Game title / names:** any preferences, or keep the placeholders?
