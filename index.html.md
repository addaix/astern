# astern

`crowsnest` watches the sessions running right now; `astern` looks back at the wake they left — the transcripts Claude Code already keeps under `~/.claude/projects/`. It mines them for what problems recur, where agents get stuck, what one-off code keeps being rewritten, and which words you and your agents don’t share, without spending a token twice.

## Start here

```bash
pip install astern

astern grep 'acme[- ]?corp|\bac\b'  # regex over every home's raw transcripts: no sync, no index
astern sync                        # read new or changed transcripts, run the free (heuristic) lenses
astern sessions                    # what's synced, newest first
astern show <sid-prefix>           # one session: meta, ledger state, last turns, findings
astern why <file>:<line>           # which session turn wrote this line (see below)
astern report friction             # a lens's findings as a markdown report
astern judge                       # run the LLM-judged lenses over what's synced
astern estimate                    # token/cost estimate before a judge batch runs

pip install "astern[recall]"       # + ir, for searching what past sessions already know
astern index                       # index the store into ir corpora (idempotent)
astern recall "what did we decide about the ledger"    # ...and ask it
astern install-skills              # link the shipped skills into ~/.claude/skills
```

`sync`, `sessions`, `show`, `why`, `report`, `judge` and `estimate` are shipped, so the one-command loop is `astern sync && astern judge && astern report friction`.

## What it extracts

Each **lens** asks one question of a session and returns typed, evidence-backed findings — every finding points back at the turn it came from. Method: **H** = deterministic heuristic, zero tokens; **L** = LLM-judged, spends subscription tokens via the local `claude` CLI; **H→L** = a heuristic shortlist that only the survivors get judged on.

**Registered today** (`astern lenses` lists them):

| Lens       | Question                                                                                                                                                                                                                                                                 | Method   |
|------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|----------|
| `stats`    | The shape of a session in numbers — the cost model’s own features                                                                                                                                                                                                        | H        |
| `rewrites` | What one-off code keeps being rewritten?                                                                                                                                                                                                                                 | H→L      |
| `friction` | Where do agents get stuck, and what would remove the obstacle?                                                                                                                                                                                                           | H→L      |
| `cost`     | Where do the tokens and hours go, by project / task / model?                                                                                                                                                                                                             | H        |
| `timeline` | What did I work on this week, and what landed?                                                                                                                                                                                                                           | H→L      |
| `tooling`  | Which skills/subagents/MCP tools are used, unused, or missing?                                                                                                                                                                                                           | H        |
| `routing`  | When the owner asked a question of kind K, did the purpose-built command answer it, or did the session improvise?                                                                                                                                                        | H        |
| `hygiene`  | Do agents read before they edit, and does that change over time?                                                                                                                                                                                                         | H        |
| `synopsis` | What was this session for, what went wrong, and what does it suggest building?                                                                                                                                                                                           | L        |
| `episodes` | Which runs of consecutive turns share one topic (the grain `astern recall` indexes)?                                                                                                                                                                                     | H        |
| `hooks`    | Which hooks fired, which blocked, and did the session act on the blocks?                                                                                                                                                                                                 | H        |
| `reach`    | Which packages did each session work on, read, run or load a skill from?                                                                                                                                                                                                 | H        |
| `use`      | Which skills were loaded (by the model or by a slash command), which listed skills never were, and per sub-agent type: spawns, runs, median duration, and what it spent and its share of the session’s whole family when its transcript was synced (`astern report use`) | H        |

**Planned** (designed in the plan, not yet in the registry; `astern lenses` will not list them):

| Lens                | Question                                                                | Method   |
|---------------------|-------------------------------------------------------------------------|----------|
| `problems`          | What problem was each session solving, and how was it solved?           | L        |
| `jargon-in`         | Which of my phrasings point to an established term I don’t use?         | L        |
| `jargon-out`        | Which terms do agents use that I don’t?                                 | H→L      |
| `prompt-quality`    | Which prompt shapes lead to clean turns, which to flailing ones?        | H→L      |
| `decisions`         | Which decisions were made, and why?                                     | L        |
| `claims`            | Where did an agent claim “done” and a later turn show otherwise?        | H→L      |
| `questions`         | What do agents keep asking me, and what did I answer?                   | H→L      |
| `memory-candidates` | Which restated facts should become memory, and where does memory drift? | H→L      |
| `evals`             | Which (prompt, outcome) pairs make a regression test for a skill?       | H        |
| `regression`        | Did the harness or model change behaviour?                              | H        |
| `adherence`         | Which CLAUDE.md/skill rules are followed, ignored, or fought?           | L        |
| `subagents`         | Which subagent / `Workflow` spawns paid for themselves?                 | H        |

`recurring`, `corrections` and `effect` were planned as lenses and ship as commands over the store and ledger instead (`astern recurring`, `astern corrections`, `astern effect`), so they are not in the registry.

Session handoffs (`Q`) are deliberately not a lens here — that’s `openloops`, linked rather than re-derived. The full catalogue, with the signal each lens reads and the sink it feeds, is plan §2 (see “The seams” below).

## Every home: both accounts and the other machines

`sync` and `grep` read **every home this machine can see** by default (`home='all'`): each local `~/.claude*` account home (`~/.claude`, `~/.claude-iq`) and each mirror of another machine’s home under xa’s cache (`~/.cache/xa/remotes/<host>/`, one per SSH host in `~/.config/xa/config.toml`). Before reading, they refresh those mirrors with `xa sync` (skip with `--offline`; a no-op without `xa`). Every result names its `home`, so you know which machine and account a session came from. `$ASTERN_HOME` pins the homes, `$ASTERN_MIRRORS` moves the mirror directory, and `--home <dir>` reads one home only. Chats from the assistants’ apps join as imported homes from their official data exports: `astern chat-import [-e <export>]` tells claude.ai’s export (home `claude-ai`), ChatGPT’s (home `chatgpt`, the branch each conversation ended on, the user’s and the assistant’s words only) and Google Takeout’s Gemini activity (home `gemini`; Takeout keeps single turns, so turns less than 30 minutes apart make one session) apart, or takes `--source`; without an export it imports the newest one in `~/Downloads`. Each rewrites only what changed since the last import. A claude.ai or ChatGPT chat that an export lacks is counted (`absent`) and kept, because an export can cover a time range or come in several ZIPs; `--complete` says that this one holds every chat, of the only account imported here (another account’s chats would look deleted), so those were deleted in the app and leave the home (to `<home>/retired/`) and, at the next `astern sync`, the store. `astern claude-ai-import` and `astern chatgpt-import` still work. A new assistant is one entry in `astern.importers.IMPORTERS`. For the chats alone, with no home and nothing stored, `astern.conversations.iter_conversations(export)` yields one plain record per chat: source, id, time, title and what the user wrote.

## Grep — exact things, no index

`astern grep PATTERN` is a Python regex over the conversational text of the raw transcripts (human prompts, assistant prose, session titles; `--roles all` adds tool inputs), never over the raw JSON, so the `CLAUDE.md` attachment every session carries and the JSON keys produce no hits. `rg` narrows the lines first, so a 20 GB set of homes takes seconds. It is the right first move for anything with a rare token (a name, an identifier, an error string, a path, an issue number) and the only route that sees a session that ended a minute ago. Filters: `--project` (a substring of the cwd), `--since-days`, `--kinds session,subagent`, `--sort recent|hits`, `--case-sensitive`.

`astern context-size` says how many tokens a session’s last request carried. Run inside a Claude Code session it answers for that session; elsewhere, give a session id. Every request reads the whole conversation again, so this is the number that decides what the next one costs, and when to hand over to a fresh session. It reads the end of the transcript only: no sync, no index.

## Measuring over months: the metadata index

`sync` keeps what a session said. To count how agents worked over months (which tools, skills and subagents, which model and effort, how many tokens, who wrote the prompts, what new source files import, what was committed), `astern.facts` reads every transcript once, subagents included, and keeps small tables with no text at all: times, tool names, file paths, skill names, program names, token counts.

```python
from astern import facts

facts.scan(workers=2)  # the first run reads everything; later ones only what changed
for transcript, row in facts.rows("messages"):
    # a record repeated by a resumed session is given once; `hour` is the part of `write` kept
    # for an hour, and is missing from the row of a transcript deleted before version 4
    time, _, model, effort, new, write, read, out, *hour = row
```

The index is one SQLite file, `facts.sqlite` in the data folder. `facts.scan(reducers={"mine": f})` adds a table of your own to the same pass, where `f` takes a transcript’s records and returns anything JSON can hold. `budget=60` stops after a minute and leaves the rest, oldest last, to the next call. The columns of each table are in the module’s docstring.

## Recall — what past sessions already know

`astern recall "<query>"` answers *what did we already think, try and decide about X* without re-reading a transcript. astern is only the **record source** here: `ir` owns the indexing and the search, and the multi-hop search loop belongs to `raglab`. Install the extra (`pip install "astern[recall]"`), run `astern index` after a `sync`, and ask.

Four grains, indexed as four `ir` corpora because they answer different questions:

| Corpus             | One record is                                                                                                                                                                                                                                                                                                                                                                                                          | Best for                    |
|--------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------|
| `session_synopses` | a whole session as the `synopsis` lens distilled it — goal, problems and solutions, decisions, corrections                                                                                                                                                                                                                                                                                                             | **what was decided**        |
| `session_turns`    | one turn of a top-level session (`kind == "session"`): the prompt and the assistant’s closing text                                                                                                                                                                                                                                                                                                                     | **what was actually tried** |
| `subagent_turns`   | one turn of a delegated transcript (`kind in ("subagent", "workflow")`), carrying `parent_id` and the parent’s title/project                                                                                                                                                                                                                                                                                           | **what an agent did**       |
| `episodes`         | a run of consecutive turns on one topic, as the `episodes` lens cuts a top-level session (on compactions, away summaries, time gaps (also inside a turn, where a message from another session or a task notification arrives hours after its work) and file-set changes; `segment(split_on=vector_jump(...))` adds an opt-in `topic` cut from per-turn vectors you supply): the prompts, the closing answer, any recap | **the thinking around X**   |

`astern index` (`grain='all'`) builds all four; `astern recall` searches `session_synopses`, `session_turns` and `episodes` by default. `subagent_turns` is opt-in (name it in `--grains`, e.g. `--grains subagent_turns`, or pass `include_subagents=True` to `astern.recall.recall`): a subagent’s “user prompt” is the *parent* session’s task instruction, not a human asking a question, so mixed in unfiltered it duplicates the parent’s own content and drowns it out — it answers *what did an agent do*, not *what did we decide*. `episodes` joined the defaults after a comparison on real questions (#55): fused rank by rank with the other two, it holds every third slot while each grain has hits to give (the 3rd and 6th at the default `--k 8`), and over 8 questions its hits answered about as often as the ones they displaced, slightly more (4 against 3), and the hits are collapsed to the best one per session, the session’s other matches listed on it as `also` (`--all-hits` turns that off, #74); a machine whose `episodes` corpus is not built yet searches the others and says so.

A recall searches session history only: the `skills` and `reports` corpora are left out, because `ir` has no relevance floor for a single corpus (it always returns its top hit) and fused with the sessions they never cleared the cutoff (#75); search them with `ir` directly. `--project X` and `--since-days N` are hard metadata filters; a project is resolved *through the store* into its session ids, because a session about a project often runs from a group dir or a worktree whose name says nothing about it.

Embedding is local and offline: ir’s `all-MiniLM-L6-v2` by default — **no API key, no per-query cost** — with `--embedder light` (numpy-only hashing) for a build with no model download. Each hit carries a `pointer`, the `astern show` command that fetches the full record: a hit is an address, not an answer. The shipped `astern-recall` skill drives the whole loop, ending in a briefing written to the repo the question was about.

## Topic pages — one living page per theme

`astern topics` groups past sessions (imported chats included) into topics and keeps one short markdown page per topic: its decisions, what may still be open (problems the `synopsis` lens found unsolved that no session of the topic solved), and its sources, newest first, each a link back to a session. Zero tokens: it reads what `synopsis` already judged, and a title and first prompts where nothing was judged. Grouping is average linkage over tf-idf with the terms most sessions share left out (a brief every worker gets is not a topic), unless the sessions’ own titles or judged goals name them with ever different words around them (the main project is one); a topic can keep its id only while a group holds at least half of its sessions (0.3 of them when a renamed one splits) (the closest match wins, so a big topic that absorbs a small one keeps its own, and a dropped topic that comes back whole gets its id back; a renamed topic that splits stays with the part that is mostly its own, and goes back to the whole), so a name set with `astern topic-rename <id> "<name>"` stays across regenerations (a merge keeps one of two names). A page is rewritten, never appended to, and only when its sessions or their synopses changed; the nightly `astern refresh` does this after its sync, and skips the grouping when nothing it reads changed. `--since` or `--threshold` give a preview that stores nothing. A session never judged is read by its title and first prompts, so sessions started from one templated brief can group by the brief. Pages live in the store (`<data_dir>/pages/<id>.md`; `astern topic-page <id>` prints one); publishing them anywhere else is another tool’s job: the `write=` seam of `astern.topics.refresh_topics` is handed each page that changed in a run, and a publisher that needs every page reads them from the store.

## Never spending a token twice

Every lens run goes through the **ledger**: one entry per session, keyed on the transcript file’s fingerprint (size + mtime) and, per lens, its version and the last turn index it has seen. From that, `ledger.plan()` picks one of three actions:

- **skip** — this lens version already covered every turn that exists in the transcript, or, for a judged lens, the store holds an older copy of it (fewer turns, same turn split: another home, a lagging mirror) or there are no turns at all. None of these pays a judge. A heuristic lens costs nothing, so it re-runs on any shrink, to no turns included (its findings must not point past the stored turns), on a new turn split (`TURNS_VERSION`), and on no turns when it was never run or its version changed; `--force` never sends a judge an empty session.
- **incremental** — the session grew (it was resumed); only lenses that declare `incremental=True` get handed just the new turns (`from_index` onward) plus their own prior findings, and extend rather than redo. A last turn read while the session was live, which got its answer later under the same uuid (its `ended_at` moved), is handed again with the new turns (only when its `ended_at` moved later, and not for a new turn split alone); findings anchored at that turn are dropped and found again, while a synopsis anchored earlier keeps its partial reading of it.
- **full** — never analyzed, or analyzed by an older lens version, or the turns up to the lens’s stopping point are no longer the ones it saw (a re-read split the transcript differently and shifted the indexes: the ledger keeps a digest of their uuids and the turn-split version); everything is reprocessed.

A heuristic lens (`kind='H'`) costs nothing, so paying for `full` on every source change is fine. The ledger earns its keep on the LLM lenses (`kind='L'`): a resumed session must not pay again for turns it already paid for, and `astern sync` never re-reads a transcript whose size and mtime it already has on file.

## Spend thresholds — a runaway session, noticed while it runs

Set a warning and a hard level, in tokens or estimated cost, per session or per project, in the `spend` section of `~/.config/astern/settings.json` (or `$ASTERN_SETTINGS`):

```json
{"spend": {"session": {"warn": {"tokens": 20000000}, "hard": {"tokens": 60000000}},
           "project": {"warn": {"cost_usd": 50}},
           "prices": {"claude-opus-*": {"input_tokens": 15, "output_tokens": 75}}}}
```

`astern spend` (and `astern refresh`, after its sync and index) compares the running totals of the sessions active in the last `window_hours` (24 by default; a session’s subagents count toward it) and of each project’s turns in that window to those levels. Each crossing writes **one event** under `~/.local/share/astern/events/spend/`, not repeated until the level clears; `astern spend-events` lists them. Delivering an event (a push, a message) is another tool’s job: it reads that folder, or passes `notify=` to `astern.spend.check`. Prices are USD per million tokens, matched to the model by glob; a model without one is named in the event’s `unpriced_models`. `projects` overrides either level per project.

## Tracing a line back to the session

```bash
astern sync --kinds session,subagent            # why needs the subagent transcripts
astern why astern/judge.py:115                  # a line
astern why 589f17a --commit                     # or a whole commit
```

`astern why` answers *which session turn wrote this line*, after the fact, from transcripts you already have. The chain has three links, and each one exists because the link before it is not enough:

1. **git.** `git blame -L` names the *last* commit to touch the line — which, after a CI `ruff format` pass, is the bot. `git log -S` names the commit whose diff first contained the text. Both are reported; when they differ, the second is the one you wanted.
2. **The commit trailer.** `Claude-Session: https://claude.ai/code/session_<id>` names the **claude.ai** session, which is *not* the local transcript’s `sessionId`. The join lives in the transcript itself, as a `bridge-session` record (`{"sessionId": "<uuid>", "bridgeSessionId": "cse_<id>"}`), which `astern sync` keeps as `bridge_session_id`. (The live registry under `~/.claude/sessions/<pid>.json` carries the same pair, but dies with the process, so it cannot answer about last month.)
3. **The store.** The session’s turns **and its subagents’** are searched for the `Edit` / `Write` / `Bash` call whose input contains the line, whitespace-normalized first and then with quotes and integers flattened, so a reformatted line is still found. Each hit reports session, subagent, turn index, the prompt that led to it, and the assistant’s prose around it.

The subagent half is not a refinement — it is usually the whole answer. A session that delegates never has the code in its own turns, so `sync` must have been run with `--kinds session,subagent`; `why` says so in `notes` when it wasn’t. That is not the default because on a real corpus (290 sessions, 4547 nested transcripts) it is 50.7 s and a 330 MB store against 7.6 s and 87 MB for sessions alone.

With no trailer (older work, another machine, another account) step 2 has nothing to say and step 3 runs over every session whose `cwd` is inside the repo, inside a date window around the commit. If that still finds nothing, the usual reason is a home that was not synced: `sync` reads every home by default, so check that the account or machine is listed in its `homes` output.

### Tracing a text that is no longer there

```bash
astern why . --text-file needle.txt             # any text, in the tree or taken out of it
pbpaste | astern why . --text-file - --redacted # from stdin, and never repeated in the answer
```

A line number only works for a line you can still see. `--text-file` takes the text itself, from a file or stdin, and reports the commit that added most of it (`commits.introduced`), the last that took out a line that is still gone (`commits.removed`), every commit that did either, with counts (`commits.touched`), and how many lines are still there (`in_tree_now`). A line that is common in the history, such as an import, counts for little in choosing the first. Each commit is compared with its own parents, so a merge is named only for what it changed itself, and a path is followed through its renames. `notes` says what was not searched: other branches, uncommitted changes, files git treats as binary, the part of the history a shallow clone lacks. If git fails, takes too long, or prints something `astern` cannot account for, `why` raises, rather than say that there is no such commit.

The text is matched inside `astern` and is never passed to another process. `--redacted` puts lengths in place of the text, commit subjects, prompts and prose, and blanks any line of the text found elsewhere in the answer; commit ids, dates and file paths stay, so check the paths before you share it. (With `<file>:<line>` instead of `--text-file`, the line is an argument of a local `git log -S`.)

Three more things `why` says when the chain is broken:

- **No trailer.** A public repository may strip `Claude-Session:` on purpose. `committed_by` then lists the shell calls that made a commit or pull request with the commit’s subject, in any session that was open at that moment, whatever its folder.
- **No agent.** `editor` says when the text first appeared in VS Code’s local history, in which file, and whether plain saves or AI edits brought it in. This often dates a text to before its first commit.
- **Out of range.** When the commit is older or newer than every transcript in the store, `notes` says so, because finding no session then proves nothing.

### What was the agent told at the time?

```bash
astern instructions 2026-09-10                  # a date, or a commit
astern instructions 589f17a --every             # each skill, agent and hook too
```

For the repository, `astern instructions` names the commit to read and its instruction files (`CLAUDE.md`, `AGENTS.md`, `.claude/`, Cursor and Copilot files) at that date. For each Claude home, it follows the links of the installed skills, agents and hooks to the repositories that hold them, and falls back to dated backups for files no repository holds. What cannot be known is counted as `unknown`. It says what existed, not what a session read.

### astern and Entire

[Entire CLI](https://github.com/entireio/cli) (MIT) answers the same question from the other end: it hooks into Claude Code as the work happens and writes a **checkpoint** — transcript, prompt, token usage, file attribution — into a git ref, so `entire why file:line` is exact and travels with the repo. astern is the retroactive reader for everything Entire did not record: work done before it was enabled, in repos where it never was, and on the second account. When `entire` is installed and the repo is enabled, `astern why` runs it first and includes its answer verbatim under `entire`; astern’s own chain runs regardless.

Two rules if you adopt it:

- **Entire’s refs are never pushed.** Checkpoints hold the verbatim transcript, and its redaction is best-effort for secrets and does nothing at all about absolute paths — the `cwd` of every record is in there. Entire pushes them by default: it installs a `pre-push` hook that pushes `refs/entire/checkpoints/*` to the elected remote alongside your own push (no `remote.*.push` refspec is involved, so `git config --get-all remote.origin.push` shows nothing and `git push --dry-run` is silent about it). Turn it off per repo with `entire configure --skip-push-sessions`, which writes `strategy_options.push_sessions: false` into `.entire/settings.json`.
- **The Claude Code hook is per repo, and the user’s own call.** `entire agent add claude-code` writes eight hooks into the **repository’s** `.claude/settings.json` and leaves `~/.claude/settings.json` alone. There is no global install; enabling it for every repo is a decision to make once, deliberately, not a side effect.

### Enabling Entire safely

```bash
astern entire-enable --repo .              # push off, telemetry off, by default
astern entire-enable --repo . --dry-run    # see the commands first, run nothing
astern entire-status --repo .              # is it enabled here, and is it safe?
```

`astern entire-enable` runs the same `entire agent add claude-code` the Entire docs tell you to run, then immediately turns off both unsafe defaults above — `entire configure --skip-push-sessions` and `entire configure --telemetry=false` — unless you pass `--push-sessions` or `--telemetry` to keep either on. It reports exactly what changed: the hooks added to `.claude/settings.json`, the git hooks installed, and the resulting `.entire/settings.json` values. Turning `push_sessions` back on for a repo whose origin is github.com adds a plain warning to the result rather than proceeding quietly — that combination is the pre-push hook above.

`astern entire-status` is read-only and never invokes `entire` at all — hook presence, `push_sessions`/`telemetry`, a count of local `refs/entire/checkpoints/*`, and whether any exist on origin already (tolerating being offline). Its `risk` field reads `"checkpoints will be pushed on next git push"` exactly when the repo is enabled, `push_sessions` is on, and the origin is github.com. `astern why` folds that same `risk` into its `notes` whenever it runs `entire why` for you, so the warning surfaces on the command you were already running rather than a separate one you’d have to remember to run.

## Where things live

The store is `dol`-backed JSON files under `~/.local/share/astern/` (`sessions`, `turns`, `findings`, `ledger`, `judgments`, `candidates`, `events`, `levels`, `topics`, and `pages` as markdown) — override with `$ASTERN_DATA_DIR` to keep an experiment out of the real store. `sync` and `grep` read every home by default (see “Every home” above); `$ASTERN_HOME` pins one. Both are seams: any `MutableMapping` serves as a store, and `homes()` takes a single dir, an iterable of dirs, `None` (the one default home) or `'all'`.

## The seams

Five things in astern are deliberately swappable, each with a strong out-of-the-box default and a named replacement:

| Seam                                            | v1 default                                                       | Replacement                                                          |
|-------------------------------------------------|------------------------------------------------------------------|----------------------------------------------------------------------|
| `home=` — which `~/.claude`-shaped dirs to read | `'all'`: every local account plus xa’s mirrors of other machines | one home, or an explicit list                                        |
| `store=` — where records and findings live      | `dol` JSON files under `~/.local/share/astern/`                  | any `MutableMapping` — S3, SQLite, a dict for tests                  |
| `judge=` — the LLM callable for `L` lenses      | the local `claude` CLI, headless, no session persisted           | `aix.prompt_func` for API billing; a recorded-replay judge for tests |
| `similar=` — how findings group across sessions | normalized-string near match                                     | `ir` corpus + embeddings, for real semantic clustering               |
| `turns=` — the transcript-to-turns fetcher      | astern’s own `openloops`-backed iterator                         | `priv.claude_transcripts.turn_pair_records` by injection             |
| `embedder=` — how `astern index` embeds         | `ir`’s local `all-MiniLM-L6-v2` (offline, no key)                | `light` (numpy-only), or any embedder spec `ir` understands          |

What’s deliberately **not** a seam: the lens registry (a module-level dict), report templates, the finding dict shape, and the `openloops.egress` scrub step on every sink — none of these are meant to vary.

## Not in astern

- **Live sessions** — that’s `crowsnest`’s axis (*this minute*), not astern’s (*the wake*).
- **Obligation tracking** — what’s owed, blocked, or open — that’s `openloops`.
- **Transcript viewers, full-text search, cost dashboards** — `claude-code-log`, `cc-transcript`, `episodic-memory` and `ccusage` already do these well; install them alongside astern rather than rebuilding them here.
- **Writing into `CLAUDE.md`, skills, or memory.** Every lens emits *candidates* — mined skill/rule/function/memory suggestions — for a human to accept through `skill`, `opsward`, `coact`, or `ge.memory`. Nothing here writes automatically; that’s the same “report, never repair” invariant `priv upkeep` carries.

## Development

```bash
pip install -e ".[dev]"
pytest -q                            # the test suite
pytest --doctest-modules astern      # every module's own doctest
```
