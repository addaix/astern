> built 2026-12-26 07:47 UTC from 21857bc (main) · astern 0.0.103. Details: build_info.json

# index.html.md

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


# api.html.md

# API reference

| [`astern`](_autosummary/astern.html.md#module-astern)   | astern — look astern: mine your past Claude Code sessions.   |
|-------------------------------------------------------------------------|--------------------------------------------------------------|


# _autosummary/astern.html.md

# astern

astern — look astern: mine your past Claude Code sessions.

The crow’s nest (`crowsnest`) watches the sessions that are running now; astern
looks back at the wake they left. It reads the transcripts Claude Code already writes,
keeps its own store of turns and findings, and answers, without spending tokens twice:
what problems recur, where agents get stuck, what one-off code keeps being rewritten,
what words you and your agents do not share.

Core contract: [`astern.tools`](_autosummary/astern.tools.html.md#module-astern.tools) (plain functions, JSON in, JSON out) over
[`astern.sources`](_autosummary/astern.sources.html.md#module-astern.sources) → [`astern.turns`](_autosummary/astern.turns.html.md#module-astern.turns) → [`astern.store`](_autosummary/astern.store.html.md#module-astern.store) with
[`astern.ledger`](_autosummary/astern.ledger.html.md#module-astern.ledger) deciding what still needs analyzing, [`astern.lenses`](_autosummary/astern.lenses.html.md#astern.lenses)
answering the questions, [`astern.provenance`](_autosummary/astern.provenance.html.md#module-astern.provenance) tracing a line of code back to the
turn that wrote it, and [`astern.judge`](_autosummary/astern.judge.html.md#module-astern.judge) the one LLM seam.

### Modules

| [`chatgpt`](_autosummary/astern.chatgpt.html.md#module-astern.chatgpt)               | ChatGPT chats as a searchable home, from the official data export.                          |
|----------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------|
| [`claude_ai`](_autosummary/astern.claude_ai.html.md#module-astern.claude_ai)           | claude.ai chats as a searchable home, from the official data export.                        |
| [`context`](_autosummary/astern.context.html.md#module-astern.context)               | How large a live session has become: the tokens its last request carried.                   |
| [`conversations`](_autosummary/astern.conversations.html.md#module-astern.conversations)   | The chats of an assistant's data export as plain records, without the Claude Code shape.    |
| [`corrections`](_autosummary/astern.corrections.html.md#module-astern.corrections)       | Corrections the user had to repeat: themes corrected in two or more sessions.               |
| [`editor_history`](_autosummary/astern.editor_history.html.md#module-astern.editor_history) | When did a text first appear in a file, according to the editor's own history?              |
| [`effect`](_autosummary/astern.effect.html.md#module-astern.effect)                 | `effect`: after a fix, re-run the candidate's detector and say whether the pattern fell.    |
| [`entire`](_autosummary/astern.entire.html.md#module-astern.entire)                 | Enable and inspect the [Entire CLI](https://github.com/entireio/cli) safely, per repo.      |
| [`estimate`](_autosummary/astern.estimate.html.md#module-astern.estimate)             | What will judging this batch cost? — features, a fitted model, a prediction.                |
| [`facts`](_autosummary/astern.facts.html.md#module-astern.facts)                   | A metadata-only index over every transcript: what was called, by which model, who wrote.    |
| [`gemini`](_autosummary/astern.gemini.html.md#module-astern.gemini)                 | Gemini chats as a searchable home, from Google Takeout.                                     |
| [`grep`](_autosummary/astern.grep.html.md#module-astern.grep)                     | Regex search over raw transcripts, across every home, with no index to maintain.            |
| [`importers`](_autosummary/astern.importers.html.md#module-astern.importers)           | The chat importers: one registry, so a new assistant's export is one entry.                 |
| [`improve`](_autosummary/astern.improve.html.md#module-astern.improve)               | `improve`: one pass of the improvement loop, after a refresh.                               |
| [`instructions`](_autosummary/astern.instructions.html.md#module-astern.instructions)     | Which agent instructions were in force at a date?                                           |
| [`items`](_autosummary/astern.items.html.md#module-astern.items)                   | What one item of work (an issue, a pull request) cost in agent work.                        |
| [`judge`](_autosummary/astern.judge.html.md#module-astern.judge)                   | The `judge=` seam: an LLM call that returns text or JSON *and says what it cost*.           |
| [`ledger`](_autosummary/astern.ledger.html.md#module-astern.ledger)                 | Idempotency: what has already been analyzed, so no token is spent twice.                    |
| [`lenses`](_autosummary/astern.lenses.html.md#astern.lenses)()                      | The registered lenses: name, kind (H = heuristic, L = LLM-judged), version, one line.       |
| [`packages`](_autosummary/astern.packages.html.md#module-astern.packages)             | The package universe: which repositories exist, what they ship, and how a path maps to one. |
| [`propose`](_autosummary/astern.propose.html.md#module-astern.propose)               | `propose`: triage new `recurring` candidates and file them where they belong.               |
| [`provenance`](_autosummary/astern.provenance.html.md#module-astern.provenance)         | From a line of code back to the session turn that wrote it.                                 |
| [`recall`](_autosummary/astern.recall.html.md#module-astern.recall)                 | Recall: what did past sessions already think, try and decide about X?                       |
| [`recurring`](_autosummary/astern.recurring.html.md#module-astern.recurring)           | `recurring`: what keeps happening across sessions, as scored, stable candidates.            |
| [`refresh`](_autosummary/astern.refresh.html.md#module-astern.refresh)               | Keep astern's store and recall index fresh, and say so when they are not.                   |
| [`report`](_autosummary/astern.report.html.md#module-astern.report)                 | Cross-session reports: one aggregator + markdown renderer per lens.                         |
| [`skills`](_autosummary/astern.skills.html.md#module-astern.skills)                 | The skills astern ships, and the command that makes an agent host see them.                 |
| [`sources`](_autosummary/astern.sources.html.md#module-astern.sources)               | Where the transcripts are: homes, session files, raw records.                               |
| [`spend`](_autosummary/astern.spend.html.md#module-astern.spend)                   | Spend thresholds: a warning level and a hard level per session or per project.              |
| [`store`](_autosummary/astern.store.html.md#module-astern.store)                   | Where records, findings and the ledger live: one directory, several JSON stores.            |
| [`text_history`](_autosummary/astern.text_history.html.md#module-astern.text_history)     | Which commits brought a text into a repository, and which took it out?                      |
| [`timeledger`](_autosummary/astern.timeledger.html.md#module-astern.timeledger)         | Time ledger: where the owner's time and the agents' time went, per bucket, over a window.   |
| [`tools`](_autosummary/astern.tools.html.md#module-astern.tools)                   | The SSOT of what astern does: plain functions, JSON-able in, JSON-able dict out.            |
| [`topics`](_autosummary/astern.topics.html.md#module-astern.topics)                 | Living topic pages: sessions grouped by topic, one short page each, kept current.           |
| [`turns`](_autosummary/astern.turns.html.md#module-astern.turns)                   | From raw transcript records to one record per user→assistant turn, plus session meta.       |
| [`views`](_autosummary/astern.views.html.md#module-astern.views)                   | The compressed markdown a judge reads instead of a transcript.                              |


# _autosummary/astern.chatgpt.html.md

# astern.chatgpt

ChatGPT chats as a searchable home, from the official data export.

ChatGPT’s Settings → Data controls → Export data emails a ZIP holding
`conversations.json` (large accounts get numbered parts, `conversations-000.json`,
`conversations-001.json`…) beside `chat.html`. This module turns such an export
into a home `chatgpt` (`<data_dir>/homes/chatgpt/`), the same way
[`astern.claude_ai`](_autosummary/astern.claude_ai.html.md#module-astern.claude_ai) does for claude.ai: each conversation is reduced to the
branch the user ended on and written as Claude Code-shaped records, so `grep`,
`sync`, `recall` and [`astern.sources.discover_homes()`](_autosummary/astern.sources.html.md#astern.sources.discover_homes) work on it unchanged.

- A ChatGPT conversation is a tree (`mapping`): an edited or regenerated message
  leaves its other branches in it. Only the branch from `current_node` up to the
  root is kept, oldest first, so a message is never counted twice.
- Kept: what the user and the assistant said, as text: `text`, the string parts of
  `multimodal_text`, voice-mode transcriptions (`audio_transcription` parts), and
  `code`. Left out: system messages; tool calls and tool results (web search quotes,
  browsing, code execution output); reasoning summaries (`thoughts`,
  `reasoning_recap`); canvas documents; messages hidden from the conversation;
  images, audio and files, which the export holds apart. Citation markers that web
  search leaves in the assistant’s text are removed.
- Read one part at a time, so a large export (split into numbered parts) is never
  held in memory whole.
- Idempotent like the claude.ai import: a conversation is rewritten only when its
  `update_time` changed (with neither time, when its last message changed). Each
  session’s link is `https://chatgpt.com/c/<id>`.

Not this: scraping the web app, its cookies or internal endpoints.

```pycon
>>> import json, tempfile
>>> conv = {"id": "c1", "title": "Lyon", "create_time": 1764583200.0,
...         "update_time": 1764583500.0, "current_node": "a1", "mapping": {
...   "root": {"id": "root", "message": None, "parent": None, "children": ["u1"]},
...   "u1": {"id": "u1", "parent": "root", "children": ["a0", "a1"], "message": {
...       "author": {"role": "user"}, "create_time": 1764583200.0,
...       "content": {"content_type": "text", "parts": ["Where to eat in Lyon?"]}}},
...   "a0": {"id": "a0", "parent": "u1", "children": [], "message": {
...       "author": {"role": "assistant"}, "content": {"content_type": "text", "parts": ["(regenerated away)"]}}},
...   "a1": {"id": "a1", "parent": "u1", "children": [], "message": {
...       "author": {"role": "assistant"}, "create_time": 1764583260.0,
...       "content": {"content_type": "text", "parts": ["Try a bouchon."]}}}}}
>>> [(m["sender"], m["text"]) for m in to_claude_ai_shape(conv)["chat_messages"]]
[('human', 'Where to eat in Lyon?'), ('assistant', 'Try a bouchon.')]
```

### Module Attributes

| [`HOME_NAME`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.HOME_NAME)   | The home's directory name under `<data_dir>/homes/`, and so the `home` of every hit.   |
|--------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`PROJECT_DIR`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.PROJECT_DIR) | The one project directory inside the home (ChatGPT chats have no cwd).                 |
| [`HREF`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.HREF)        | The page a conversation lives at.                                                      |
| [`META_TYPE`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.META_TYPE)   | The record type that marks a session as imported from ChatGPT.                         |
| [`DFLT_FOLDER`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.DFLT_FOLDER) | Where exports land unless told otherwise.                                              |

### Functions

| [`default_dest`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.default_dest)()                           | `<data_dir>/homes/chatgpt`: the synthetic home (follows `$ASTERN_DATA_DIR`).                                                                                                                |
|-------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`find_exports`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.find_exports)([folder])                   | ChatGPT export archives in `folder`, newest first: ZIPs that hold `chat.html` and `conversations.json` (or its numbered parts).                                                             |
| [`ingest`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.ingest)([export, folder, dest, complete]) | Render a ChatGPT export into the `chatgpt` home; rewrite only what changed.                                                                                                                 |
| [`iter_conversations`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.iter_conversations)(export, \*[, strict]) | Every conversation of an export, one part at a time: a ZIP, a folder, or a `conversations*.json` file.                                                                                      |
| [`read_conversations`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.read_conversations)(export)               | Every conversation of an export, as a list ([`iter_conversations()`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.iter_conversations)).                                                                         |
| [`read_threads`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.read_threads)(export, \*[, strict])       | Every conversation of an export ([`iter_conversations()`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.iter_conversations)), as [`to_claude_ai_shape()`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.to_claude_ai_shape) gives it. |
| [`thread`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.thread)(conv)                             | The messages of the branch the user ended on, oldest first.                                                                                                                                 |
| [`to_claude_ai_shape`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.to_claude_ai_shape)(conv)                 | One ChatGPT conversation in the shape [`astern.claude_ai`](_autosummary/astern.claude_ai.html.md#module-astern.claude_ai) writes from.                                                |

### astern.chatgpt.DFLT_FOLDER *= '~/Downloads'*

Where exports land unless told otherwise.

### astern.chatgpt.HOME_NAME *= 'chatgpt'*

The home’s directory name under `<data_dir>/homes/`, and so the `home` of every hit.

### astern.chatgpt.HREF *= 'https://chatgpt.com/c/{uuid}'*

The page a conversation lives at.

### astern.chatgpt.META_TYPE *= 'chatgpt-meta'*

The record type that marks a session as imported from ChatGPT.

### astern.chatgpt.PROJECT_DIR *= 'chatgpt'*

The one project directory inside the home (ChatGPT chats have no cwd).

### astern.chatgpt.default_dest()

`<data_dir>/homes/chatgpt`: the synthetic home (follows `$ASTERN_DATA_DIR`).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.chatgpt.find_exports(folder='~/Downloads')

ChatGPT export archives in `folder`, newest first: ZIPs that hold `chat.html`
and `conversations.json` (or its numbered parts). Only the archive’s list of
names is read.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)]

### astern.chatgpt.ingest(export=None, `*`, folder='~/Downloads', dest=None, complete=False)

Render a ChatGPT export into the `chatgpt` home; rewrite only what changed.

`export`: a ZIP, a folder, or a `conversations*.json` file; without one, the
newest ChatGPT export ZIP in `folder`. `complete=True` says that the export holds
every chat of the account, so that one it lacks was deleted and leaves the home
([`astern.claude_ai.ingest()`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.ingest)); without it they are only counted (`absent`). It is
refused when the numbers of the export’s parts show that one is missing, or when a part
was not read as a list of conversations.
Returns counts and the home’s path.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.chatgpt.iter_conversations(export, `*`, strict=False)

Every conversation of an export, one part at a time: a ZIP, a folder, or a
`conversations*.json` file. Numbered parts are read in order. A part that holds no
list of conversations counts as empty; with `strict` it raises.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.chatgpt.read_conversations(export)

Every conversation of an export, as a list ([`iter_conversations()`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.iter_conversations)).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.chatgpt.read_threads(export, `*`, strict=False)

Every conversation of an export ([`iter_conversations()`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.iter_conversations)), as
[`to_claude_ai_shape()`](_autosummary/astern.chatgpt.html.md#astern.chatgpt.to_claude_ai_shape) gives it.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.chatgpt.thread(conv)

The messages of the branch the user ended on, oldest first.

From `current_node` up to the root; a conversation without a usable
`current_node` falls back to every message, ordered by time.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.chatgpt.to_claude_ai_shape(conv)

One ChatGPT conversation in the shape [`astern.claude_ai`](_autosummary/astern.claude_ai.html.md#module-astern.claude_ai) writes from.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/astern.claude_ai.html.md

# astern.claude_ai

claude.ai chats as a searchable home, from the official data export.

A personal claude.ai account has no API for its chat history; the fair route is
Settings → Privacy → Export data, which emails a ZIP holding `conversations.json`.
This module turns such an export into a *home*: a synthetic `~/.claude`-shaped
directory (`<data_dir>/homes/claude-ai/projects/claude-ai/<uuid>.jsonl`) whose
transcripts use Claude Code’s record shapes. Everything astern already does over
homes (`grep`, `sync`, `recall` through the store) then works on it unchanged;
[`astern.sources.discover_homes()`](_autosummary/astern.sources.html.md#astern.sources.discover_homes) lists it as home `claude-ai`.

- Ingesting is idempotent: a conversation is rewritten only when its
  `(uuid, updated_at)` changed (a manifest in the home).
- An export need not hold every chat (it can be asked for a time range, and newer chats
  may come in a separate ZIP), so a chat missing from one is counted (`absent`), never
  taken for deleted, unless you say the export is `complete`.
- Each session gets `cwd=''`, `title=name` and `href=https://claude.ai/chat/<uuid>`
  (a `claude-ai-meta` record), and its file mtime is the conversation’s `updated_at`.
- Tolerant: a message’s text is `text`, else the text blocks of `content[]`;
  `messages` is accepted for `chat_messages`.

Not this: scraping cookies or internal endpoints, or mining the desktop app’s cache.

```pycon
>>> import json, tempfile
>>> conv = [{"uuid": "c1", "name": "Trip plan", "created_at": "2026-11-01T10:00:00Z",
...          "updated_at": "2026-11-01T10:05:00Z", "chat_messages": [
...   {"uuid": "m1", "sender": "human", "text": "Where to eat in Lyon?",
...    "created_at": "2026-11-01T10:00:00Z"},
...   {"uuid": "m2", "sender": "assistant", "text": "",
...    "content": [{"type": "text", "text": "Try a bouchon."}],
...    "created_at": "2026-11-01T10:01:00Z"}]}]
>>> with tempfile.TemporaryDirectory() as d:
...     Path(d, "conversations.json").write_text(json.dumps(conv)) and None
...     r = ingest(Path(d, "conversations.json"), dest=Path(d, "home"))
...     again = ingest(Path(d, "conversations.json"), dest=Path(d, "home"))
...     (r["written"], again["written"], again["unchanged"])
(1, 0, 1)
```

### Module Attributes

| [`HOME_NAME`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.HOME_NAME)   | The home's directory name under `<data_dir>/homes/`, and so the `home` of every hit.   |
|--------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`PROJECT_DIR`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.PROJECT_DIR) | The one project directory inside the home (claude.ai chats have no cwd).               |
| [`HREF`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.HREF)        | The page a conversation lives at.                                                      |
| [`DFLT_FOLDER`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.DFLT_FOLDER) | Where exports land unless told otherwise, and what their archive is called.            |

### Functions

| [`conversation_records`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.conversation_records)(conv, \*[, href, meta_type])   | One conversation as Claude Code-shaped transcript records.                                                                                                                                                                                                                                    |
|------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`default_dest`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.default_dest)()                                      | `<data_dir>/homes/claude-ai`: the synthetic home (follows `$ASTERN_DATA_DIR`).                                                                                                                                                                                                                |
| [`find_exports`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.find_exports)([folder])                              | Export archives (`data-*.zip`) in `folder`, newest first.                                                                                                                                                                                                                                     |
| [`home`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.home)([dest])                                        | The `claude-ai` [`Home`](_autosummary/astern.sources.html.md#astern.sources.Home) if an export was ingested.                                                                                                                                                                          |
| [`ingest`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.ingest)([export, folder, dest, ...])                 | Render an export into the `claude-ai` home; rewrite only what changed.                                                                                                                                                                                                                        |
| [`is_imported_home`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.is_imported_home)(home)                              | `home` was written by an importer ([`ingest()`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.ingest) keeps its manifest there), so its files are the only copy of the chats it holds: a session no imported home holds any more is gone from the source (retired by a re-import, or removed by hand). |
| [`iter_messages`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.iter_messages)(conv)                                 | `(who, text, message)` of each message of *conv* that says something, in order; `who` is `user` or `assistant`.                                                                                                                                                                               |
| [`read_conversations`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.read_conversations)(export, \*[, strict])            | The conversation list of an export: a ZIP, a folder, or `conversations.json` itself.                                                                                                                                                                                                          |
| [`read_manifest`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.read_manifest)(home)                                 | `{conversation id: stamp}` of what was last written into `home` (empty if none).                                                                                                                                                                                                              |
| [`refuse_incomplete`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.refuse_incomplete)(export, \*, reads)                | Raise if *export* holds a conversations file that an importer does not read; else the names of those it does.                                                                                                                                                                                 |
| [`refuse_unread_conversations`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.refuse_unread_conversations)(names, read, \*)        | Raise if an export holds a conversations file (`conversations*.json`, any case, also one still downloading) beyond those *read*: the chats in it would pass for deleted ones in a complete import.                                                                                            |

### astern.claude_ai.DFLT_FOLDER *= '~/Downloads'*

Where exports land unless told otherwise, and what their archive is called.

### astern.claude_ai.HOME_NAME *= 'claude-ai'*

The home’s directory name under `<data_dir>/homes/`, and so the `home` of every hit.

### astern.claude_ai.HREF *= 'https://claude.ai/chat/{uuid}'*

The page a conversation lives at.

### astern.claude_ai.PROJECT_DIR *= 'claude-ai'*

The one project directory inside the home (claude.ai chats have no cwd).

### astern.claude_ai.conversation_records(conv, `*`, href='https://claude.ai/chat/{uuid}', meta_type='claude-ai-meta')

One conversation as Claude Code-shaped transcript records.

`href` (a format string with `{uuid}`) and `meta_type` name where the
conversation lives and which export it came from; another assistant’s importer
([`astern.chatgpt`](_autosummary/astern.chatgpt.html.md#module-astern.chatgpt)) passes its own and reuses everything else.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.claude_ai.default_dest()

`<data_dir>/homes/claude-ai`: the synthetic home (follows `$ASTERN_DATA_DIR`).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.claude_ai.find_exports(folder='~/Downloads')

Export archives (`data-*.zip`) in `folder`, newest first.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)]

### astern.claude_ai.home(dest=None)

The `claude-ai` [`Home`](_autosummary/astern.sources.html.md#astern.sources.Home) if an export was ingested.

* **Return type:**
  [`Home`](_autosummary/astern.sources.html.md#astern.sources.Home) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.claude_ai.ingest(export=None, `*`, folder='~/Downloads', dest=None, conversations=None, href='https://claude.ai/chat/{uuid}', meta_type='claude-ai-meta', project_dir='claude-ai', stamp=None, retire=None, complete=False)

Render an export into the `claude-ai` home; rewrite only what changed.

`export`: a ZIP, a folder, or `conversations.json`; without one, the newest
`data-*.zip` in `folder`. `conversations` bypasses reading (already-parsed
list, in this module’s shape). `href` and `meta_type` are passed to
[`conversation_records()`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.conversation_records); `project_dir` names the home’s one project
directory. `stamp(conv)` is what says a conversation changed (default its
`updated_at`). `retire(uuid, old_stamp)` is asked about each conversation of an
earlier import that this one did not produce; a `True` moves its file out of the
home’s projects, to `<home>/retired/` (an importer whose session ids can change
between imports passes one). Without one, `absent` counts the conversations of
earlier imports that this export would hold if it were complete; `complete=True` says
that it is (one ZIP, of all time, of the only account imported here), and retires
them: they were deleted from the account. An export with a conversation that has no id
retires nothing: that one may be any of them. Returns counts and the home’s path.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.claude_ai.is_imported_home(home)

`home` was written by an importer ([`ingest()`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.ingest) keeps its manifest there), so its
files are the only copy of the chats it holds: a session no imported home holds any
more is gone from the source (retired by a re-import, or removed by hand).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.claude_ai.iter_messages(conv)

`(who, text, message)` of each message of *conv* that says something, in order;
`who` is `user` or `assistant`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]]

### astern.claude_ai.read_conversations(export, `*`, strict=False)

The conversation list of an export: a ZIP, a folder, or `conversations.json` itself.
An entry that is no conversation comes back as `{}`: one without an id, which
[`ingest()`](_autosummary/astern.claude_ai.html.md#astern.claude_ai.ingest) counts as skipped. An object that names no conversations counts as an
empty list; with `strict` it raises.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.claude_ai.read_manifest(home)

`{conversation id: stamp}` of what was last written into `home` (empty if none).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.claude_ai.refuse_incomplete(export, `*`, reads)

Raise if *export* holds a conversations file that an importer does not read; else the
names of those it does. `reads` picks them from the names of a ZIP or a folder. A
loose file is judged by the files beside it and by its number; when it is a link, where
the link is, where the file is, and at each link in between. So is a link in a folder.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.claude_ai.refuse_unread_conversations(names, read, `*`, hidden=())

Raise if an export holds a conversations file (`conversations*.json`, any case, also
one still downloading) beyond those *read*: the chats in it would pass for deleted ones
in a complete import. A name listed in *names* more often than in *read* counts as
unread; so does everything in *hidden*, whatever its name.

```pycon
>>> refuse_unread_conversations(["a/conversations.json"], ["a/conversations.json"])
>>> refuse_unread_conversations(["Conversations-001.JSON"], [])
Traceback (most recent call last):
...
ValueError: complete=True needs every chat to be read, and these were not: Conversations-001.JSON (remove duplicates, give the folder that holds them all, or import without complete=True)
```

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/astern.context.html.md

# astern.context

How large a live session has become: the tokens its last request carried.

Every request of a session reads the whole conversation again, so its cost follows its size, and
nothing tells the session what that size is. [`context_size()`](_autosummary/astern.context.html.md#astern.context.context_size) reads it from the end of the
session’s own transcript (the usage record of the last answer), so it takes milliseconds however
long the transcript is, and needs no sync and no index.

Inside a session, Claude Code sets `$CLAUDE_CODE_SESSION_ID` for the commands it runs, so
`astern context-size` with no argument answers for the session that asks.

```pycon
>>> carried({"input_tokens": 2, "cache_creation_input_tokens": 500, "cache_read_input_tokens": 90_000})
90502
```

### Module Attributes

| [`SESSION_ID_VAR`](_autosummary/astern.context.html.md#astern.context.SESSION_ID_VAR)   | The environment variable that names the session a command runs in.   |
|-------------------------------------------------------------------|----------------------------------------------------------------------|
| [`CARRIED_KEYS`](_autosummary/astern.context.html.md#astern.context.CARRIED_KEYS)     | the parts of its input, whatever each of them costs.                 |

### Functions

| [`carried`](_autosummary/astern.context.html.md#astern.context.carried)(usage)                    | The tokens one request carried, from its `usage` record; output is not counted.      |
|------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------|
| [`context_size`](_autosummary/astern.context.html.md#astern.context.context_size)([session_id, home])  | How many tokens a session's last request carried, by default for the session asking. |
| [`last_request`](_autosummary/astern.context.html.md#astern.context.last_request)(path)                | The last answered request of a transcript: `{"tokens", "at", "model"}`, or `None`.   |
| [`lines_from_end`](_autosummary/astern.context.html.md#astern.context.lines_from_end)(path, \*[, block]) | The lines of a file, last first, reading no more of it than is asked for.            |

### astern.context.CARRIED_KEYS *= ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')*

the parts of its input, whatever each of them costs.

* **Type:**
  What a request carried

### astern.context.SESSION_ID_VAR *= 'CLAUDE_CODE_SESSION_ID'*

The environment variable that names the session a command runs in.

### astern.context.carried(usage)

The tokens one request carried, from its `usage` record; output is not counted.

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### astern.context.context_size(session_id=None, `*`, home=None)

How many tokens a session’s last request carried, by default for the session asking.

`session_id` may be left out inside a Claude Code session. `home` is where to look: this
machine’s accounts, unless given (`$ASTERN_HOME` pins one, as everywhere).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.context.last_request(path)

The last answered request of a transcript: `{"tokens", "at", "model"}`, or `None`.

A subagent’s records and the messages Claude Code writes itself (no usage) are passed over.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.context.lines_from_end(path, `*`, block=65536)

The lines of a file, last first, reading no more of it than is asked for.

```pycon
>>> import tempfile
>>> with tempfile.TemporaryDirectory() as d:
...     p = Path(d) / "a"
...     _ = p.write_bytes(b"one\ntwo\nthree")
...     list(lines_from_end(p, block=4))
[b'three', b'two', b'one']
```

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)]


# _autosummary/astern.conversations.html.md

# astern.conversations

The chats of an assistant’s data export as plain records, without the Claude Code shape.

The importers ([`astern.importers`](_autosummary/astern.importers.html.md#module-astern.importers)) turn an export into a searchable home. This is the
same reading for a tool that only wants the chats: [`iter_conversations()`](_autosummary/astern.conversations.html.md#astern.conversations.iter_conversations) yields one
[`Conversation`](_autosummary/astern.conversations.html.md#astern.conversations.Conversation) per chat, with its source, id, time, title and what the user wrote.
Nothing is stored.

- claude.ai and ChatGPT: one record per conversation, on the branch the user ended on
  ([`astern.claude_ai`](_autosummary/astern.claude_ai.html.md#module-astern.claude_ai), [`astern.chatgpt`](_autosummary/astern.chatgpt.html.md#module-astern.chatgpt)).
- Gemini: Google Takeout has no conversations, so turns are grouped into sessions by time
  ([`astern.gemini`](_autosummary/astern.gemini.html.md#module-astern.gemini)); `gap_minutes=0` gives one record per prompt (two sent at the
  very same time stay together), and `prompt_prefixes` names the title prefixes of the account’s language.
- A conversation that comes twice (the same id in two parts) is given once, as it first
  comes. A record that says nothing at all is left out.
- ChatGPT’s numbered parts are read one at a time; the other two exports are one file each,
  read whole.

A copy of this parsing that must live elsewhere (a stdlib-only script vendored into a
skill, say) can be checked against it on the exports and the expected records in
`tests/data/exports/`.

```pycon
>>> import json, tempfile
>>> chat = {"uuid": "c1", "name": "Trip plan", "created_at": "2026-11-01T10:00:00Z",
...         "chat_messages": [{"sender": "human", "text": "Where to eat in Lyon?"},
...                           {"sender": "assistant", "text": "Try a bouchon."}]}
>>> with tempfile.TemporaryDirectory() as d:
...     _ = Path(d, "conversations.json").write_text(json.dumps([chat]))
...     (c,) = iter_conversations(d)
>>> c.source, c.id, c.title, c.user_texts, c.created.year
('claude-ai', 'c1', 'Trip plan', ('Where to eat in Lyon?',), 2026)
```

### Functions

| [`iter_conversations`](_autosummary/astern.conversations.html.md#astern.conversations.iter_conversations)(export, \*[, source, ...])   | Every conversation of `export` (a ZIP, a folder or the JSON file), each once.   |
|--------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|

### Classes

| [`Conversation`](_autosummary/astern.conversations.html.md#astern.conversations.Conversation)(source, id, created, title, ...)   | One chat, reduced to what the user asked.   |
|--------------------------------------------------------------------------------------------------|---------------------------------------------|

### *class* astern.conversations.Conversation(source, id, created, title, user_texts)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One chat, reduced to what the user asked.

#### created *: [datetime](https://docs.python.org/3/library/datetime.html#datetime.datetime) | [None](https://docs.python.org/3/builtins/constants.html#None)*

when it started, in UTC; `None` when the export does not say

#### id *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

the conversation’s id in its export; `""` when it has none

#### source *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

`claude-ai`, `chatgpt` or `gemini`

* **Type:**
  the importer’s name

#### user_texts *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]*

what the user wrote, one text per message, oldest first

### astern.conversations.iter_conversations(export, \*, source=None, importers=(Importer(name='claude-ai', home='claude-ai', is_export=<function \_is_claude_ai>, find_exports=<function find_exports>, ingest=<function ingest>, doc='claude.ai: Settings → Privacy → Export data', can_be_complete=True, read=<function read_conversations>), Importer(name='chatgpt', home='chatgpt', is_export=<function \_is_chatgpt>, find_exports=<function find_exports>, ingest=<function ingest>, doc='ChatGPT: Settings → Data controls → Export data', can_be_complete=True, read=<function read_threads>), Importer(name='gemini', home='gemini', is_export=<function \_is_gemini>, find_exports=<function find_exports>, ingest=<function ingest>, doc='Gemini: Google Takeout → My Activity → Gemini Apps', can_be_complete=False, read=<function read_sessions>)), \*\*options)

Every conversation of `export` (a ZIP, a folder or the JSON file), each once.

`source` names the importer; without it, the one that recognises the export.
`options` go to that importer’s reader ([`astern.importers.Importer.read`](_autosummary/astern.importers.html.md#astern.importers.Importer.read)):
`gap_minutes` and `prompt_prefixes` for Gemini. An unknown `source` or a path no
importer recognises raises here, not at the first conversation.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Conversation`](_autosummary/astern.conversations.html.md#astern.conversations.Conversation)]


# _autosummary/astern.corrections.html.md

# astern.corrections

Corrections the user had to repeat: themes corrected in two or more sessions.

A correction that recurs is a rule that did not stick. This is the *reading* of that: which
subject came back, in which sessions, and, given `rules=`, whether a rule already covered it.
The *measure*, one value for each week with enough folders, is `corrections_held` of `opsward
weekly`, which counts folders in the log of a write-back hook. It does not depend on how texts
cluster; this module sees what the log cannot, whether two corrections are about the same
thing. So a change in the number is read here, and the count of clusters is not tracked as a
second number. Zero tokens, no API key: it reads the turn store
(prompts the human typed), keeps the ones shaped like a correction or a restated rule
([`CUES`](_autosummary/astern.corrections.html.md#astern.corrections.CUES); never a session’s first prompt, which is the task statement or a dispatch brief, unless `first_turns=True`), clusters them by *subject* (the owner rarely says “I already told you”;
they restate the rule), and keeps the clusters that span at least `min_sessions`
distinct sessions.

Clustering is single-linkage over cosine similarity of tf-idf vectors. The vectors are
a seam: pass `embedder=` (a callable `list[str] -> list[list[float]]`, unit-norm
rows) to cluster on real embeddings instead, e.g. ir’s local MiniLM.

With `rules=` (files or folders of markdown), each cluster is matched to the rule
line that covers it best, the rule is dated from git history (first commit that added
the line; file mtime as fallback) and a cluster whose sessions continue after that date
is flagged `recurred_after_rule`: the rule exists and the correction came back anyway.

```pycon
>>> from astern.store import MemoryStore
>>> store = MemoryStore()
>>> for sid, day in (('s1', '01'), ('s2', '05')):
...     store.sessions[sid] = {'session_id': sid, 'cwd': '/p/x', 'kind': 'session'}
...     store.turns[sid] = [{'index': 1, 'uuid': 'u' + sid, 'timestamp': f'2026-11-{day}T10:00:00Z',
...         'user_prompt': 'Always use deferred disclosure in the readme, never dump everything up front'}]
>>> out = corrections(store=store)
>>> out['n_clusters'], out['clusters'][0]['n_sessions']
(1, 2)
```

### Module Attributes

| [`CUES`](_autosummary/astern.corrections.html.md#astern.corrections.CUES)               | a restated rule, a redirect, a complaint.                                                                   |
|---------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------|
| [`MAX_PROMPT_CHARS`](_autosummary/astern.corrections.html.md#astern.corrections.MAX_PROMPT_CHARS)   | Prompts above this length are briefs or pasted material, not corrections.                                   |
| [`MIN_PROMPT_CHARS`](_autosummary/astern.corrections.html.md#astern.corrections.MIN_PROMPT_CHARS)   | Prompts below this length carry no subject.                                                                 |
| [`BRIEF_MARKERS`](_autosummary/astern.corrections.html.md#astern.corrections.BRIEF_MARKERS)      | Dispatch briefs carry the reply contract; they are agent-written, never corrections.                        |
| [`DFLT_THRESHOLD`](_autosummary/astern.corrections.html.md#astern.corrections.DFLT_THRESHOLD)     | Cosine similarity at or above which two corrections are the same theme.                                     |
| [`DFLT_RULE_COVERAGE`](_autosummary/astern.corrections.html.md#astern.corrections.DFLT_RULE_COVERAGE) | A rule line matches a cluster when it covers at least this share of the cluster's top terms (idf-weighted). |
| [`N_THEME_TERMS`](_autosummary/astern.corrections.html.md#astern.corrections.N_THEME_TERMS)      | How many terms describe a cluster's subject.                                                                |

### Functions

| [`corrections`](_autosummary/astern.corrections.html.md#astern.corrections.corrections)(\*[, store, project, since_days, ...])   | Themes the user corrected in at least `min_sessions` distinct sessions.   |
|-------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------|
| [`is_correction`](_autosummary/astern.corrections.html.md#astern.corrections.is_correction)(prompt, \*[, cues])                    | A typed prompt that reads as a correction or a restated rule.             |
| [`match_rule`](_autosummary/astern.corrections.html.md#astern.corrections.match_rule)(theme, idf, rule_lines, \*[, coverage])   | The rule line covering most of a theme's idf weight, if it covers enough. |
| [`pairwise_similarity`](_autosummary/astern.corrections.html.md#astern.corrections.pairwise_similarity)(texts, \*[, embedder])           | `sim(i, j)`: cosine of `texts[i]` and `texts[j]`.                         |

### astern.corrections.BRIEF_MARKERS *= re.compile('reply in at most five lines|reply contract|you are worker|your ledger|\\\\bhandoff\\\\b', re.IGNORECASE)*

Dispatch briefs carry the reply contract; they are agent-written, never corrections.

### astern.corrections.CUES *= ('\\\\balways\\\\b', '\\\\bnever\\\\b', "\\\\bdon'?t\\\\b", '\\\\bdo not\\\\b', '\\\\bstop\\\\b', '\\\\bas (?:always|usual)\\\\b', '\\\\bi (?:already )?(?:told|said|asked)\\\\b', '\\\\bnot what i\\\\b', '\\\\bfleet rule\\\\b', "\\\\bthat'?s not\\\\b")*

a restated rule, a redirect, a
complaint. Lowercase regexes, matched against the lowercased prompt.

* **Type:**
  Phrases that make a typed prompt correction-shaped

### astern.corrections.DFLT_RULE_COVERAGE *= 0.5*

A rule line matches a cluster when it covers at least this share of the cluster’s
top terms (idf-weighted).

### astern.corrections.DFLT_THRESHOLD *= 0.3*

Cosine similarity at or above which two corrections are the same theme.

### astern.corrections.MAX_PROMPT_CHARS *= 700*

Prompts above this length are briefs or pasted material, not corrections.

### astern.corrections.MIN_PROMPT_CHARS *= 20*

Prompts below this length carry no subject.

### astern.corrections.N_THEME_TERMS *= 6*

How many terms describe a cluster’s subject.

### astern.corrections.corrections(`*`, store=None, project=None, since_days=None, min_sessions=2, rules=None, threshold=0.3, embedder=None, cues=('\\\\balways\\\\b', '\\\\bnever\\\\b', "\\\\bdon'?t\\\\b", '\\\\bdo not\\\\b', '\\\\bstop\\\\b', '\\\\bas (?:always|usual)\\\\b', '\\\\bi (?:already )?(?:told|said|asked)\\\\b', '\\\\bnot what i\\\\b', '\\\\bfleet rule\\\\b', "\\\\bthat'?s not\\\\b"), first_turns=False, max_quotes=3)

Themes the user corrected in at least `min_sessions` distinct sessions.

Reads only the turn store (`astern sync` first). Each cluster carries its theme
terms, session count, dates, session ids, cwds, and a few short quotes with the
turn they came from. With `rules` (files or folders of markdown), also the rule
covering the theme, its date, and `recurred_after_rule`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.corrections.is_correction(prompt, `*`, cues=('\\\\balways\\\\b', '\\\\bnever\\\\b', "\\\\bdon'?t\\\\b", '\\\\bdo not\\\\b', '\\\\bstop\\\\b', '\\\\bas (?:always|usual)\\\\b', '\\\\bi (?:already )?(?:told|said|asked)\\\\b', '\\\\bnot what i\\\\b', '\\\\bfleet rule\\\\b', "\\\\bthat'?s not\\\\b"))

A typed prompt that reads as a correction or a restated rule.

```pycon
>>> is_correction('Please never hardcode paths, as always')
True
>>> is_correction('Reply in at most five lines. Always report.')
False
>>> is_correction('looks good, thanks for that nice work today')
False
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.corrections.match_rule(theme, idf, rule_lines, `*`, coverage=0.5)

The rule line covering most of a theme’s idf weight, if it covers enough.

```pycon
>>> rules = [{'path': 'p', 'line': 1, 'text': 'Use deferred disclosure in every readme'}]
>>> match_rule(['deferred', 'disclosure', 'readme'], {}, rules)['line']
1
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.corrections.pairwise_similarity(texts, `*`, embedder=None)

`sim(i, j)`: cosine of `texts[i]` and `texts[j]`.

tf-idf over the texts by default; `embedder` (unit-norm rows) swaps in real
embeddings. The two backends sit on different scales (embeddings of same-domain
sentences are rarely below 0.4), so a threshold belongs to its backend.

```pycon
>>> sim = pairwise_similarity(['add edit helper', 'add edit helper', 'cache model'])
>>> round(sim(0, 1), 2), sim(0, 2) < 0.2
(1.0, True)
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]


# _autosummary/astern.editor_history.html.md

# astern.editor_history

When did a text first appear in a file, according to the editor’s own history?

Some code never passed through an agent: it was typed, or pasted, in an editor. Then no
transcript holds it, and git only knows the day it was committed. VS Code (and its forks)
keep a *local history*: a copy of the file at each save, with a label naming what made
the save. An AI edit is labelled (`Chat Edit: '<prompt>'`); an ordinary save is not.

That makes it a second witness for [`astern.tools.why()`](_autosummary/astern.tools.html.md#astern.tools.why), in both directions: it can
date a text to before its first commit (even in another folder, outside any repository),
and it can say whether an AI edit wrote it. The editor prunes this history (by default,
50 entries a file), so finding nothing here proves nothing.

```pycon
>>> label_kind(None), label_kind("Chat Edit: 'add a test'"), label_kind('undoRedo.source')
('save', 'Chat Edit', 'undoRedo.source')
```

### Module Attributes

| [`EDITORS`](_autosummary/astern.editor_history.html.md#astern.editor_history.EDITORS)            | The application folders whose `User/History` is read, in this order.   |
|---------------------------------------------------------------------|------------------------------------------------------------------------|
| [`MAX_SNAPSHOT_BYTES`](_autosummary/astern.editor_history.html.md#astern.editor_history.MAX_SNAPSHOT_BYTES) | it is a dataset, not source.                                           |

### Functions

| [`default_history_dirs`](_autosummary/astern.editor_history.html.md#astern.editor_history.default_history_dirs)()                             | The local-history folder of each installed editor, on this platform.               |
|-----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------|
| [`first_seen`](_autosummary/astern.editor_history.html.md#astern.editor_history.first_seen)(needles, \*, filenames[, history_dirs]) | Every file with one of these names whose saved copies hold a needle, oldest first. |
| [`label_kind`](_autosummary/astern.editor_history.html.md#astern.editor_history.label_kind)(source)                                 | What made a save, without the prompt an AI edit's label carries.                   |

### astern.editor_history.EDITORS *= ('Code', 'Code - Insiders', 'VSCodium', 'Cursor', 'Windsurf')*

The application folders whose `User/History` is read, in this order.

### astern.editor_history.MAX_SNAPSHOT_BYTES *= 20000000*

it is a dataset, not source.

* **Type:**
  A snapshot larger than this is skipped

### astern.editor_history.default_history_dirs()

The local-history folder of each installed editor, on this platform.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)]

### astern.editor_history.first_seen(needles, `*`, filenames, history_dirs=None)

Every file with one of these names whose saved copies hold a needle, oldest first.

`needles` is a list of texts, or of tuples of equivalent forms of one text. Each
row says when the first of them appeared (`first`), when the most were present
(`fullest`), how many that was, and what made the saves in which the count grew
(`grew_by`): `{'save': 9}` is typing, `{'Chat Edit': 1}` is an AI edit.
`in_oldest` means the oldest copy kept already held some, so the text is older
than this history and `first` is only an upper bound.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.editor_history.label_kind(source)

What made a save, without the prompt an AI edit’s label carries.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/astern.effect.html.md

# astern.effect

`effect`: after a fix, re-run the candidate’s detector and say whether the pattern fell.

Fixes land quickly, and then nobody looks again. This is the last link of the chain
`sync → recurring → propose → file → (a fix lands) → effect`. The check is a tool
re-running a detector, never the proposer judging its own fix.

Steps of one [`effect()`](_autosummary/astern.effect.html.md#astern.effect.effect) run:

1. **Sync issue state** for every `filed` candidate (`gh issue view`): closed as
   completed → `closed` (with `closed_at`); closed as not planned → `noise`;
   reopened → back to `filed`. One whose issue was closed a second time is `closed`
   again as of that date, so the second fix is measured too (`past_effects` keeps the
   first verdict); so is a `recurred` one marked `closed` by hand.
2. For each `closed` candidate with at least `min_sessions_after` sessions started
   since the close date (default 100), re-run its detector spec
   ([`astern.recurring.detect_many()`](_autosummary/astern.recurring.html.md#astern.recurring.detect_many)) on the window after the close and the
   same-length window before it, and compute the rate per 100 sessions on both sides.
   When that window before has no hit, the baseline is the whole period since the pattern
   was mined, up to the close (`baseline` says which of the two it was).
3. The verdict: `verified` when the rate fell by at least `min_drop` (default 50%),
   `recurred` when it did not, or when the pattern is there after the fix and in none of
   the sessions before it, `inconclusive` when it was on neither side, or no session was
   there to look at. One comment with the numbers on the issue;
   `recurred` reopens it (reversible). Candidates keep the verdict in `effect`. What
   `gh` could not do for one issue is listed in `errors` and tried again by the next
   run, unless the candidate was marked otherwise since; the other candidates go on.

Pair every rate with its gaming counterpart: [`effect_report()`](_autosummary/astern.effect.html.md#astern.effect.effect_report) also reports how many
issues were filed against how many closed, and how many candidates a human marked noise.

Seams: `gh` (a callable `(args: list[str]) -> str`) and `now`.

```pycon
>>> verdict(before=4.0, after=1.0)
'verified'
>>> verdict(before=4.0, after=3.0)
'recurred'
>>> verdict(before=0.0, after=0.0)
'inconclusive'
>>> verdict(before=0.0, after=2.0), verdict(before=None, after=2.0)
('recurred', 'inconclusive')
```

### Module Attributes

| [`SHARES_NOTE`](_autosummary/astern.effect.html.md#astern.effect.SHARES_NOTE)   | a change in how they are counted is no progress.   |
|----------------------------------------------------------------|----------------------------------------------------|

### Functions

| [`effect`](_autosummary/astern.effect.html.md#astern.effect.effect)(\*[, min_sessions_after, min_drop, ...])   | Give every closed candidate with enough later sessions a verdict; comment; reopen on recurrence.                                      |
|----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------|
| [`effect_report`](_autosummary/astern.effect.html.md#astern.effect.effect_report)(\*[, store])                        | Shares of closed candidates with a verdict and with a reduction; the gaming counterparts.                                             |
| [`sync_issue_states`](_autosummary/astern.effect.html.md#astern.effect.sync_issue_states)(store, \*[, gh])                | Move `filed`, `closed` and `recurred` candidates, and any whose verdict is still to be sent, according to their GitHub issue's state. |
| `verdict`(\*, before, after[, min_drop])                                                           |                                                                                                                                       |

### astern.effect.SHARES_NOTE *= 'share_with_verdict and share_reduced are not comparable with those of astern 0.0.98 or earlier: since then a fix is also judged by the longer period its pattern was found in, so more fixes get a verdict'*

a change in how they are counted is no progress.

* **Type:**
  Beside the shares of [`effect_report()`](_autosummary/astern.effect.html.md#astern.effect.effect_report)

### astern.effect.effect(\*, min_sessions_after=100, min_drop=0.5, dry_run=False, sync_issues=True, store=None, gh=<function \_default_gh>, now=None)

Give every closed candidate with enough later sessions a verdict; comment; reopen on recurrence.

`dry_run` measures and returns the numbers but changes nothing (no comment, no
reopen, no verdict stored). `errors` lists the issues `gh` could not comment on or
reopen: their verdict is stored, and the next run tries what is left again. A `gh` that
cannot run at all is one error of its own, and so is a candidate whose `closed_at` is
no date.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.effect.effect_report(`*`, store=None)

Shares of closed candidates with a verdict and with a reduction; the gaming counterparts.

`note` says since when the two shares are counted this way: do not compare them with
those of an earlier version.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.effect.sync_issue_states(store, \*, gh=<function \_default_gh>)

Move `filed`, `closed` and `recurred` candidates, and any whose verdict is still
to be sent, according to their GitHub issue’s state. `errors` counts the issues `gh`
could not show, `unseen` names their candidates, and `gh_error` says why it could not
run at all. `not_planned` marks a candidate closed by hand on an issue that was closed as
not planned: its verdict is kept here and not sent there.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/astern.entire.html.md

# astern.entire

Enable and inspect the [Entire CLI](https://github.com/entireio/cli) safely, per repo.

`entire agent add claude-code` is one command, but two of its defaults are unsafe
for a public repo: it installs a `pre-push` git hook that, by default, pushes
`refs/entire/checkpoints/*` — verbatim Claude Code transcripts, absolute paths
unscrubbed — to origin on every ordinary `git push`, and it opts into PostHog
telemetry. Neither shows up in `git config --get-all remote.origin.push` or
`git push --dry-run`: the push happens from a git hook, not a refspec, so the usual
way of auditing what a push sends says nothing about it.

This module exists to make enabling Entire safe *by default*: [`entire_enable()`](_autosummary/astern.entire.html.md#astern.entire.entire_enable)
runs the same `entire agent add claude-code` the docs tell you to run, then turns
both defaults off unless asked otherwise, and reports exactly what changed.
[`entire_status()`](_autosummary/astern.entire.html.md#astern.entire.entire_status) answers what is already true of a repo — without invoking
`entire` itself — so it works offline and never mutates anything.

Measured against Entire CLI 0.10.5 (2026-09-07, in a throwaway clone, never a real
repo — see `tests/test_entire.py`):

- `entire agent add claude-code` writes 8 hook entries into `.claude/settings.json`
  (`PreToolUse`, two under `PostToolUse`, `SessionStart`, `SessionEnd`,
  `Stop`, `SubagentStop`, `UserPromptSubmit`) and five git hooks
  (`commit-msg`, `post-commit`, `post-rewrite`, `pre-push`,
  `prepare-commit-msg`) — the `pre-push` one runs
  `entire hooks git pre-push "$1"` unconditionally whenever `entire` is on PATH.
- `entire configure --skip-push-sessions` writes
  `strategy_options.push_sessions: false` into `.entire/settings.json`.
- `entire configure --telemetry=false` writes `telemetry: false` into the same
  file. (`--telemetry` is a bool flag; `entire configure --help` documents both
  defaulting to enabled/true when unset.)

```pycon
>>> _hook_slugs({'hooks': {'Stop': [{'matcher': ''}], 'PostToolUse': [{'matcher': 'Agent'}, {'matcher': 'TaskCreate'}]}})
['PostToolUse/Agent', 'PostToolUse/TaskCreate', 'Stop/*']
>>> _is_github_origin('git@github.com:thorwhalen/astern.git')
True
>>> _is_github_origin('https://gitlab.com/x/y.git')
False
```

### Functions

| [`entire_enable`](_autosummary/astern.entire.html.md#astern.entire.entire_enable)([repo, push_sessions, ...])   | Enable Entire's Claude Code hooks in `repo`, safe by default.                    |
|----------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------|
| [`entire_status`](_autosummary/astern.entire.html.md#astern.entire.entire_status)([repo])                       | What is already true of `repo`'s Entire setup — reads only, never runs `entire`. |

### astern.entire.entire_enable(repo='.', `*`, push_sessions=False, telemetry=False, dry_run=False)

Enable Entire’s Claude Code hooks in `repo`, safe by default.

Runs `entire agent add claude-code`, then — unless told otherwise —
`entire configure --skip-push-sessions` (so checkpoints stay local) and
`entire configure --telemetry=false` (so nothing phones PostHog). Pass
`push_sessions=True` or `telemetry=True` to keep either of Entire’s own
(opt-in) defaults; doing so on a github.com origin adds a plain-language entry
to `warnings` rather than silently proceeding.

`dry_run=True` reports the commands that would run and returns before running
anything. Idempotent either way — `entire agent add` and `entire configure`
are themselves idempotent, so re-running this changes nothing that already
matches.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.entire.entire_status(repo='.')

What is already true of `repo`’s Entire setup — reads only, never runs `entire`.

`enabled` means both halves are present: hooks in `.claude/settings.json` *and*
a `pre-push` git hook that mentions `entire` — either alone (a manually edited
settings file, a hook removed by hand) is not really enabled. `push_sessions` and
`telemetry` fall back to Entire’s own defaults (both `True`) when
`.entire/settings.json` doesn’t mention them. `remote_checkpoints` is `None`,
not `False`, when the remote can’t be reached — offline is not evidence of
nothing being pushed.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/astern.estimate.html.md

# astern.estimate

What will judging this batch cost? — features, a fitted model, a prediction.

The point of the whole package is to burn fewer tokens, so it must be able to say
what a run *will* burn before it burns it. Every judged session stores its
[`features()`](_autosummary/astern.estimate.html.md#astern.estimate.features) (all computable with no model at all) next to the usage the judge
actually reported, which makes the cost model a plain regression of a measured
quantity on free ones. [`fit()`](_autosummary/astern.estimate.html.md#astern.estimate.fit) reads those pairs, [`predict()`](_autosummary/astern.estimate.html.md#astern.estimate.predict) applies them,
and `astern judge --dry-run` prices a batch without calling anything.

Three decisions:

- \*\*The regressor is `view_chars`, not `bytes`.\*\* The judge never sees the
  transcript; it sees the view [`astern.views`](_autosummary/astern.views.html.md#module-astern.views) renders, and the view has a
  ceiling. Session bytes vary 100x, view chars vary ~3x, and the second is what is
  actually sent. `bytes` stays in the feature dict as the fallback proxy for
  sessions with no view yet.
- **Ordinary least squares, in stdlib.** `numpy` is not a dependency and three
  columns do not justify one; the normal equations solved by Gaussian elimination
  are twenty lines and exact enough for a token budget.
- **The intercept is real and must not be forced through zero.** A tool-less call
  with our own system prompt still costs ~1.1k input tokens before the view is
  added, so a proportional model under-prices short sessions by a factor of two.
- **Retries, not view size, are what the residual is made of.** Measured over ten
  real sessions on haiku, two views within 6% of each other cost 4.8k and 20.8k
  input tokens; the difference is the number of API round trips, because a
  structured answer the schema rejects is retried with the whole conversation
  resent. Restricted to the calls that took one round trip the same regression has
  R² = 0.995 — so `fit` reports `input_single_pass` and `retry_rate` beside
  the headline line. `astern.judge.claude_judge` now defaults to
  `strict_schema=False`, which is what makes a 0% retry rate the normal case
  rather than the exception: [`predict()`](_autosummary/astern.estimate.html.md#astern.estimate.predict) uses the `input_single_pass` line
  whenever the stored judgments’ `retry_rate` for the current settings is 0 (a
  batch that has not retried once) and that line could be fitted (see `_line()`), and falls back to the all-calls `input` line
  the moment even one retry is on record — a low overall R² then has an
  explanation instead of a shrug, and a prediction says in its own output
  (`input_model`) which line priced it.

```pycon
>>> pts = [{'features': {'view_chars': c, 'n_turns': 2}, 'usage':
...         {'input_tokens': 1000 + c // 4, 'output_tokens': 300}}
...        for c in (2000, 6000, 12000, 20000)]
>>> m = fit(pts)
>>> m['n'], round(m['input']['per_1k_chars']), round(m['input']['r2'], 3)
(4, 250, 1.0)
>>> p = predict(m, {'view_chars': 8000, 'n_turns': 3})
>>> p['input_tokens'], p['output_tokens']
(3000, 300)
```

### Module Attributes

| [`PRIOR_INPUT_INTERCEPT`](_autosummary/astern.estimate.html.md#astern.estimate.PRIOR_INPUT_INTERCEPT)    | What one tool-less `claude -p` call costs before the view is added, and roughly how many input tokens a char of view buys (measured 2026-09-07 on haiku).                                                                    |
|---------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`MIN_POINTS_FOR_OLS`](_autosummary/astern.estimate.html.md#astern.estimate.MIN_POINTS_FOR_OLS)       | Below this many observations a slope is noise; [`fit()`](_autosummary/astern.estimate.html.md#astern.estimate.fit) reports a ratio model instead and says so in `method`.                                                                 |
| [`MIN_SLOPE_T`](_autosummary/astern.estimate.html.md#astern.estimate.MIN_SLOPE_T)              | its t-statistic (slope over its standard error) must reach this, or the two-sided 95% point of Student's t at the fit's degrees of freedom when that is higher ([`T_CRIT_95`](_autosummary/astern.estimate.html.md#astern.estimate.T_CRIT_95)). |
| [`T_CRIT_95`](_autosummary/astern.estimate.html.md#astern.estimate.T_CRIT_95)                | Two-sided 95% points of Student's t for 1, 2, 3 degrees of freedom; from 4 on they are under [`MIN_SLOPE_T`](_autosummary/astern.estimate.html.md#astern.estimate.MIN_SLOPE_T).                                                                   |
| [`MIN_TOKENS_PER_VIEW_CHAR`](_autosummary/astern.estimate.html.md#astern.estimate.MIN_TOKENS_PER_VIEW_CHAR) |                                                                                                                                                                                                                              |
| [`MAX_LEVERAGE`](_autosummary/astern.estimate.html.md#astern.estimate.MAX_LEVERAGE)             |                                                                                                                                                                                                                              |
| [`EXACT_SLOPE_TOLERANCE`](_autosummary/astern.estimate.html.md#astern.estimate.EXACT_SLOPE_TOLERANCE)    | How far the whole slope may sit from the rest's when the rest fit exactly (no standard error to judge by), as a fraction of the rest's slope.                                                                                |
| [`WHOLE_TOKEN`](_autosummary/astern.estimate.html.md#astern.estimate.WHOLE_TOKEN)              | costs are whole tokens, and a fit leaves a rounding residue.                                                                                                                                                                 |
| [`SAME_SIZE_FRACTION`](_autosummary/astern.estimate.html.md#astern.estimate.SAME_SIZE_FRACTION)       | View sizes closer than this fraction of the whole range of sizes lever as one size ([`MAX_LEVERAGE`](_autosummary/astern.estimate.html.md#astern.estimate.MAX_LEVERAGE)): two far views a few chars apart are one far place, not two.              |
| [`FAR_CLUSTER_FRACTION`](_autosummary/astern.estimate.html.md#astern.estimate.FAR_CLUSTER_FRACTION)     |                                                                                                                                                                                                                              |
| [`APART_GAP`](_autosummary/astern.estimate.html.md#astern.estimate.APART_GAP)                | A wider cluster stands apart when the gap to the next size is more than this many times its span.                                                                                                                            |
| [`FIXED_CACHE_TOKENS`](_autosummary/astern.estimate.html.md#astern.estimate.FIXED_CACHE_TOKENS)       | A *non-zero* cache read does not mean a retry.                                                                                                                                                                               |

### Functions

| [`features`](_autosummary/astern.estimate.html.md#astern.estimate.features)(session, turns, view_text)   | Everything about a session that costs no tokens to know.                         |
|----------------------------------------------------------------------------------------|----------------------------------------------------------------------------------|
| [`fit`](_autosummary/astern.estimate.html.md#astern.estimate.fit)(judgments)                        | Fit input tokens on view size; summarise output tokens, totals and cost.         |
| [`predict`](_autosummary/astern.estimate.html.md#astern.estimate.predict)(model, features)              | Predicted tokens (and cost) of judging one session, with a ±1σ band.             |
| [`round_trips`](_autosummary/astern.estimate.html.md#astern.estimate.round_trips)(judgment)                 | How many API calls one judge call took — recorded, else inferred from the cache. |

### astern.estimate.APART_GAP *= 7.0*

A wider cluster stands apart when the gap to the next size is more than this many times
its span. It is never set aside (that would ask the few views left for a sure line of their
own): the line must only agree with their slope, as far as that slope is known, as with a
far end that holds more than half of the views.

### astern.estimate.EXACT_SLOPE_TOLERANCE *= 0.1*

How far the whole slope may sit from the rest’s when the rest fit exactly (no
standard error to judge by), as a fraction of the rest’s slope.

### astern.estimate.FAR_CLUSTER_FRACTION *= 0.03*

… and so do the sizes at one end of the range when they span less than this fraction
of the gap to the next size: a far cluster is one far place however its sizes fall into
groups. Evenly spread sizes never do (the gap there is no wider than the span).

### astern.estimate.FIXED_CACHE_TOKENS *= 2000*

A *non-zero* cache read does not mean a retry. Two consecutive judge calls that each
took exactly one round trip still read ~1.3k cached tokens: the system prompt and the
schema are identical between invocations and the CLI’s cache window outlives one call.
Only a read comfortably above that block means the *conversation* was re-sent.

### astern.estimate.MAX_LEVERAGE *= 0.5*

… and no one view size may decide the slope. The size whose views have the most
leverage together (`1/n + (x - mean)² / sxx` summed over its re-runs) is set aside
when that is above this, and the rest must fit a line of their own that the whole
line agrees with: eleven re-runs at one size plus one far view fit any line through
the far one exactly. A far end ([`FAR_CLUSTER_FRACTION`](_autosummary/astern.estimate.html.md#astern.estimate.FAR_CLUSTER_FRACTION)) with more than half of
the views, or one a little wider ([`APART_GAP`](_autosummary/astern.estimate.html.md#astern.estimate.APART_GAP)), is never set aside so, but the line
must agree with the slope of the other views (re-runs of one averaged), as far as that
slope is known: with three near sizes that is little, and a dear far end can pass.

### astern.estimate.MIN_POINTS_FOR_OLS *= 3*

Below this many observations a slope is noise; [`fit()`](_autosummary/astern.estimate.html.md#astern.estimate.fit) reports a ratio model
instead and says so in `method`.

### astern.estimate.MIN_SLOPE_T *= 3.0*

its t-statistic (slope over
its standard error) must reach this, or the two-sided 95% point of Student’s t at the
fit’s degrees of freedom when that is higher ([`T_CRIT_95`](_autosummary/astern.estimate.html.md#astern.estimate.T_CRIT_95)). Re-runs of one
session, or one whose last turn grew a little, sit at nearly one size, and a line
through them can point anywhere; a tight cluster is fine when the line through it is sure.

* **Type:**
  … and a slope is trusted only when the data pin it down

### astern.estimate.MIN_TOKENS_PER_VIEW_CHAR *= 0.16666666666666666*

… and no fewer view tokens per char than this. Every view char is sent to the judge
(cache reads included in the input count); prose and code run about 3.5 to 4 chars
per token, and no tokenizer averages six, so a weaker slope is not what a char costs
but a line levered by a few far views.

### astern.estimate.PRIOR_INPUT_INTERCEPT *= 1100.0*

What one tool-less `claude -p` call costs before the view is added, and roughly
how many input tokens a char of view buys (measured 2026-09-07 on haiku). Used
only when nothing has been judged yet — a prior, replaced by the first real fit.

### astern.estimate.SAME_SIZE_FRACTION *= 0.01*

View sizes closer than this fraction of the whole range of sizes lever as one size
([`MAX_LEVERAGE`](_autosummary/astern.estimate.html.md#astern.estimate.MAX_LEVERAGE)): two far views a few chars apart are one far place, not two.

### astern.estimate.T_CRIT_95 *= (12.71, 4.3, 3.18)*

Two-sided 95% points of Student’s t for 1, 2, 3 degrees of freedom; from 4 on they are
under [`MIN_SLOPE_T`](_autosummary/astern.estimate.html.md#astern.estimate.MIN_SLOPE_T).

### astern.estimate.WHOLE_TOKEN *= 0.5*

costs are
whole tokens, and a fit leaves a rounding residue. No fit is surer than that: two sizes
one char apart say nothing of the slope.

* **Type:**
  A line that misses its points by less than this many tokens fits them exactly

### astern.estimate.features(session, turns, view_text)

Everything about a session that costs no tokens to know.

`turns` is the scope actually rendered (the new turns, on an incremental run),
so the features describe the same thing the usage will.

```pycon
>>> f = features({'source': {'size': 4096}}, [{'user_prompt': 'hi', 'assistant_chars': 10,
...     'n_tool_calls': 2, 'n_errors': 1, 'tool_result_chars': 99, 'tools': []}], 'x' * 40)
>>> f['bytes'], f['n_turns'], f['prose_chars'], f['view_chars'], f['view_tokens_est']
(4096, 1, 12, 40, 10)
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.estimate.fit(judgments)

Fit input tokens on view size; summarise output tokens, totals and cost.

`judgments` are the records `astern.lenses.synopsis` stores (each with
`features` and `usage`). When no line can be trusted (`_line()`: too few
points, a slope the data do not pin down, implausibly weak or decided by one view, a
negative intercept) the line is `_ratio()`’s, anchored in the data, and
`method` says so.

```pycon
>>> fit([])['method']
'prior'
>>> fit([{'features': {'view_chars': 4000, 'n_turns': 2},
...       'usage': {'input_tokens': 2200, 'output_tokens': 800}}])['method']
'ratio'
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.estimate.predict(model, features)

Predicted tokens (and cost) of judging one session, with a ±1σ band.

`input_model` in the result says which regression priced it — `single_pass`
when the judged batch this model was fit on never retried, `all_calls`
otherwise (see `_input_model()`).

```pycon
>>> m = fit([])
>>> p = predict(m, {'view_chars': 10000})
>>> p['input_tokens'], p['total_tokens'] == p['input_tokens'] + p['output_tokens']
(3800, True)
>>> p['low'] <= p['total_tokens'] <= p['high']
True
>>> p['input_model']
'all_calls'
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.estimate.round_trips(judgment)

How many API calls one judge call took — recorded, else inferred from the cache.

`n_iterations` (recorded since the CLI’s `usage.iterations` was captured) is
authoritative. Older records have only the cache read to go on, and the threshold
it is compared against is [`FIXED_CACHE_TOKENS`](_autosummary/astern.estimate.html.md#astern.estimate.FIXED_CACHE_TOKENS), not zero — see there.

```pycon
>>> round_trips({'usage': {'n_iterations': 3}})
3
>>> round_trips({'usage': {'cache_read_input_tokens': 5197}})
2
>>> round_trips({'usage': {'cache_read_input_tokens': 1319}})
1
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)


# _autosummary/astern.facts.html.md

# astern.facts

A metadata-only index over every transcript: what was called, by which model, who wrote.

`sync` keeps what a session *said* (turns, with their text). Measuring the agent setup over
months needs the opposite: every transcript, subagents included, and no text at all. This
module reads each transcript once and keeps, per transcript, a few small tables that
*reducers* extract from its records:

- `messages`: one row per API message, `[time, id, model, effort, input, cache write,
  cache read, output, cache write kept an hour]` (one message spans several lines; it is counted
  once). The last is a part of `cache write`, with a price of its own: 0 where a record does not say,
  and missing from the row of a transcript deleted before version 4, which has eight columns;
- `calls`: one row per tool call, `[time, id, tool, target, lines, cwd]`. The target is the
  file path, the skill, the subagent type, or the *programs* of a Bash command
  ([`command_programs()`](_autosummary/astern.facts.html.md#astern.facts.command_programs)), never the command; `lines` is how many lines an edit adds;
  `cwd` is given when it changes, else `None`;
- `imports`: one row per source file written whole and not read or edited before,
  `[time, id, path, lines, names]`: the top-level modules or packages it imports, never its
  text, so that reuse can be told from rewriting;
- `prompts`: one row per message that starts work, `[time, id, writer, characters]`, with
  who wrote it ([`writer()`](_autosummary/astern.facts.html.md#astern.facts.writer)), never what;
- `landed`: one row per commit made (`["commit", time, call id, short hash, cwd]`) and per
  pull request linked or merged (`["pr"/"merge", time, call id, "owner/repo#n", cwd]`), read
  from the results of the calls, so a commit joins its session with no trailer (a commit made
  with `git commit -q` prints no hash and is missed);
- `listings`: one row per list of skills the session was shown, `[time, id, skills,
  characters, first list?, names]`: which skills were installed, and what listing them costs;
- `about`: the session’s cwd, branch, version, entry point and bridge id, its tool results
  and how many were errors.

The index is one SQLite file (`<data dir>/facts.sqlite`), keyed by transcript, and
incremental: a transcript whose size and time did not change is not read again. `reducers=`
is the seam: another tool adds its own table to the same pass instead of reading the
transcripts a second time.

A resumed or forked session repeats the records of the one it came from, so rows carry a short
hash of the record’s id and [`rows()`](_autosummary/astern.facts.html.md#astern.facts.rows) drops repeats across transcripts.

```pycon
>>> command_programs("cd /x && git commit -m 'a note' | cat", programs={"cd", "git", "cat"})
'cd && git commit | cat'
>>> writer({"origin": {"kind": "human"}, "promptSource": "typed"}, "do it")
'person'
```

### Module Attributes

| [`FACTS_VERSION`](_autosummary/astern.facts.html.md#astern.facts.FACTS_VERSION)   | every transcript still on disk is then read again.                                       |
|------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| [`SUBCOMMANDS`](_autosummary/astern.facts.html.md#astern.facts.SUBCOMMANDS)     | Programs whose first word (two for `gh`) is a subcommand worth keeping, not an argument. |
| [`WRITER_OPENINGS`](_autosummary/astern.facts.html.md#astern.facts.WRITER_OPENINGS) | Text openings that say who wrote a message whose record does not (older Claude Code).    |

### Functions

| [`about`](_autosummary/astern.facts.html.md#astern.facts.about)(records)                              | The transcript's own facts: first and last time, cwd, branch, version, entry point, bridge id, tool results.                                                                                                                                                                                                                                                                               |
|----------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`calls`](_autosummary/astern.facts.html.md#astern.facts.calls)(records)                              | One row per tool call: the tool, its target (no text), the lines an edit adds, the cwd when it changed.                                                                                                                                                                                                                                                                                    |
| [`command_programs`](_autosummary/astern.facts.html.md#astern.facts.command_programs)(command, \*[, programs])   | A Bash command reduced to its programs, each with its subcommand, and the separators between them; a segment that starts with no known program (prose in a heredoc, code) is `_`.                                                                                                                                                                                                          |
| [`facts_path`](_autosummary/astern.facts.html.md#astern.facts.facts_path)([db])                            | `db`, else `facts.sqlite` in astern's data folder.                                                                                                                                                                                                                                                                                                                                         |
| [`imported_names`](_autosummary/astern.facts.html.md#astern.facts.imported_names)(path, text)                  | The top-level modules (Python) or packages (JS/TS) a source file imports, sorted.                                                                                                                                                                                                                                                                                                          |
| [`imports`](_autosummary/astern.facts.html.md#astern.facts.imports)(records)                            | One row per new source file: a Write of a file the transcript had not touched before.                                                                                                                                                                                                                                                                                                      |
| [`landed`](_autosummary/astern.facts.html.md#astern.facts.landed)(records)                             | The commits made, and the pull requests linked and merged, each once.                                                                                                                                                                                                                                                                                                                      |
| [`light_records`](_autosummary/astern.facts.html.md#astern.facts.light_records)(path)                         | The records of a transcript the reducers read.                                                                                                                                                                                                                                                                                                                                             |
| [`listings`](_autosummary/astern.facts.html.md#astern.facts.listings)(records)                           | Each list of skills the session was shown: how many, how long, their names.                                                                                                                                                                                                                                                                                                                |
| [`messages`](_autosummary/astern.facts.html.md#astern.facts.messages)(records)                           | One row per API message: its model, effort and tokens (the last line's figures).                                                                                                                                                                                                                                                                                                           |
| [`path_programs`](_autosummary/astern.facts.html.md#astern.facts.path_programs)()                             | The names of the executables on `$PATH`, and the shell's own that matter here.                                                                                                                                                                                                                                                                                                             |
| [`prompts`](_autosummary/astern.facts.html.md#astern.facts.prompts)(records)                            | One row per message that starts or feeds work: when, who wrote it, how long it is.                                                                                                                                                                                                                                                                                                         |
| [`rows`](_autosummary/astern.facts.html.md#astern.facts.rows)(table, \*[, db, id_column])            | `(transcript, row)` for every row of one table, a repeated record given once: the earliest transcript that holds it keeps it.                                                                                                                                                                                                                                                              |
| [`scan`](_autosummary/astern.facts.html.md#astern.facts.scan)([home, db, reducers, since_days, ...]) | Bring the index up to date: read each new or changed transcript once.                                                                                                                                                                                                                                                                                                                      |
| [`short_id`](_autosummary/astern.facts.html.md#astern.facts.short_id)(text)                              | A short hash of a record's id: enough to drop repeats, nothing to read back.                                                                                                                                                                                                                                                                                                               |
| [`transcripts`](_autosummary/astern.facts.html.md#astern.facts.transcripts)(\*[, db, tables, kinds])        | Each indexed transcript, oldest first: its facts (`session`, `parent`, `kind`, `home`, `project`, `mtime`) and the named tables (default: all, those of added reducers too).                                                                                                                                                                                                               |
| [`writer`](_autosummary/astern.facts.html.md#astern.facts.writer)(record, text)                        | Who wrote a `user` record: `person`, `session` (another one), `connector` (a person, through an app that relays to the session), `task` (a background task's notice, or the report of a subagent of this session), `schedule`, `program` (a headless run), `harness` (the summary of a compacted context too), `unknown`, or `""` for a line that asks nothing (a local command's output). |

### astern.facts.FACTS_VERSION *= 4*

every transcript still on disk is then
read again. One deleted since keeps the rows it had.

* **Type:**
  Raise it when a reducer’s rows change shape or meaning

### astern.facts.SUBCOMMANDS *= {'annals': 1, 'astern': 1, 'aws': 1, 'brew': 1, 'bun': 1, 'cargo': 1, 'correspond': 1, 'crowsnest': 1, 'docker': 1, 'equerry': 1, 'gh': 2, 'git': 1, 'ir': 1, 'npm': 1, 'ol': 1, 'opsward': 1, 'pip': 1, 'pnpm': 1, 'priv': 1, 'projreg': 1, 'skill': 1, 'systemctl': 1, 'uv': 1, 'wads': 1, 'whenthen': 1, 'yarn': 1}*

Programs whose first word (two for `gh`) is a subcommand worth keeping, not an argument.

### astern.facts.WRITER_OPENINGS *= (('<task-notification', 'task'), ('<cross-session-message', 'session'), ('Another Claude session sent', 'session'), ('From "', 'session'), ('<local-command', ''), ('<command-', 'person'), ('<bash-', 'person'), ('<system-reminder', 'harness'))*

Text openings that say who wrote a message whose record does not (older Claude Code).

### astern.facts.about(records)

The transcript’s own facts: first and last time, cwd, branch, version, entry point, bridge id, tool results.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.facts.calls(records)

One row per tool call: the tool, its target (no text), the lines an edit adds, the cwd
when it changed.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### astern.facts.command_programs(command, `*`, programs=None)

A Bash command reduced to its programs, each with its subcommand, and the separators
between them; a segment that starts with no known program (prose in a heredoc, code) is `_`.
Arguments are dropped, but for the path of a `SKILL.md` a segment names.

```pycon
>>> p = {"rg", "gh", "cat"}
>>> command_programs("gh search issues 'private words'; rg secret", programs=p)
'gh search issues ; rg'
>>> command_programs("cat ~/.claude/skills/a/SKILL.md | head", programs=p | {"head"})
'cat ~/.claude/skills/a/SKILL.md | head'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.facts.facts_path(db=None)

`db`, else `facts.sqlite` in astern’s data folder.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.facts.imported_names(path, text)

The top-level modules (Python) or packages (JS/TS) a source file imports, sorted.

```pycon
>>> imported_names("a.py", "import os.path, json as j\nfrom dol.base import Store\nfrom . import x")
['dol', 'json', 'os']
>>> imported_names("a.ts", "import {z} from 'zod'; import x from './x'; import '@a/b/c'")
['@a/b', 'zod']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.facts.imports(records)

One row per new source file: a Write of a file the transcript had not touched before.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### astern.facts.landed(records)

The commits made, and the pull requests linked and merged, each once.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### astern.facts.light_records(path)

The records of a transcript the reducers read. A line is decoded only when it is an
assistant line, a prompt, a `bridge-session`, a `pr-link` or a skill listing; a tool result (most of the
bytes) becomes `{"type": "tool_result", "error": bool}`, decoded only when it reports a
commit or a merge (then with `landed`, `timestamp`, `cwd` and `call`).

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.facts.listings(records)

Each list of skills the session was shown: how many, how long, their names.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### astern.facts.messages(records)

One row per API message: its model, effort and tokens (the last line’s figures).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### astern.facts.path_programs()

The names of the executables on `$PATH`, and the shell’s own that matter here.

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.facts.prompts(records)

One row per message that starts or feeds work: when, who wrote it, how long it is.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### astern.facts.rows(table, `*`, db=None, id_column=1)

`(transcript, row)` for every row of one table, a repeated record given once: the
earliest transcript that holds it keeps it.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]]

### astern.facts.scan(home='all', `*`, db=None, reducers=None, since_days=None, kinds=('session', 'subagent', 'workflow'), workers=1, budget=None)

Bring the index up to date: read each new or changed transcript once.

`reducers` adds or replaces tables (name to a function of the records); a transcript that
lacks one of them is read again. `budget` stops after that many seconds (the rest is read
by the next call, newest first). Returns counts: read, unchanged, left, bytes, seconds.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.facts.short_id(text)

A short hash of a record’s id: enough to drop repeats, nothing to read back.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.facts.transcripts(`*`, db=None, tables=None, kinds=('session', 'subagent', 'workflow'))

Each indexed transcript, oldest first: its facts (`session`, `parent`, `kind`,
`home`, `project`, `mtime`) and the named tables (default: all, those of added reducers too). `kinds` keeps only those transcripts.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.facts.writer(record, text)

Who wrote a `user` record: `person`, `session` (another one), `connector` (a person,
through an app that relays to the session), `task` (a background
task’s notice, or the report of a subagent of this session), `schedule`, `program` (a
headless run), `harness` (the summary of a compacted context too), `unknown`, or
`""` for a line that asks nothing (a local command’s output). A slash command is a person’s.

The record says so since mid 2026 (`origin.kind`, `turnOrigin`, `promptSource`); before,
only the opening of the text does ([`WRITER_OPENINGS`](_autosummary/astern.facts.html.md#astern.facts.WRITER_OPENINGS)), else it is `unknown`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/astern.gemini.html.md

# astern.gemini

Gemini chats as a searchable home, from Google Takeout.

Google Takeout’s *My Activity → Gemini Apps* gives `MyActivity.json`: one flat list
of activity entries, newest first, each a **single turn**. The prompt is the entry’s
`title` after a prefix in the account’s language (“Prompted “, “Eingegebener
Prompt: “…), the answer is HTML in `safeHtmlItem[].html`. This module turns such
an export into a home `gemini` (`<data_dir>/homes/gemini/`), the same way
[`astern.chatgpt`](_autosummary/astern.chatgpt.html.md#module-astern.chatgpt) and [`astern.claude_ai`](_autosummary/astern.claude_ai.html.md#module-astern.claude_ai) do, so `grep`, `sync` and
`recall` work on it unchanged.

- The export has no conversation ids, so turns are grouped into sessions by time:
  a gap longer than `gap_minutes` (default [`DFLT_GAP_MINUTES`](_autosummary/astern.gemini.html.md#astern.gemini.DFLT_GAP_MINUTES)) starts a new
  one. A session’s id is its first turn’s time, so a re-import that adds turns to the
  last session rewrites that session in place.
- Kept: the prompt and the answer as text (tags stripped, paragraphs kept). Left out:
  every other activity (feedback, Gems, extensions used, settings), attached files,
  images, and anything not in the export.
- Prompt prefixes are a seam (`prompt_prefixes=`, default [`PROMPT_PREFIXES`](_autosummary/astern.gemini.html.md#astern.gemini.PROMPT_PREFIXES));
  an entry with an answer whose title has no known prefix is kept with its title whole.
- Idempotent like the other imports: a session is rewritten only when one of its
  turns changed. A re-import that groups turns differently (a turn joining two
  sessions, a first turn aged out, another `gap_minutes`) moves the sessions it
  replaced to `<home>/retired/`; only sessions inside the export’s time span are
  touched, and a session a newer export wrote is never downgraded by an older one.
- **One Google account per home.** Takeout says nothing of the account, so a second
  account’s export would read as replacing the first’s sessions: import it into its
  own home (`dest=`). Sessions that only an older export holds stay in the home
  (auto-deleted activity is not removed). A retired session leaves the store at the
  next `sync` and the recall index at the next `index`.
- **Newer and older exports.** A Takeout ZIP’s name says when it was exported
  (`takeout-<UTC stamp>-NNN.zip`, [`export_time()`](_autosummary/astern.gemini.html.md#astern.gemini.export_time)); the home keeps the newest
  such time and that export’s first activity (`.exports.json`). A ZIP exported later
  rewrites its sessions even where they end after its own last activity (a deleted last
  turn shortens its session), but never one whose last turn is later than both the
  moment it was exported and its own last activity (another import knew of more). One exported earlier changes nothing from
  the newest export’s first activity on: it adds or rewrites only sessions that end
  before it (activity the newer export aged out). A session that straddles it is added
  up to it, so its earlier turns are searchable, unless the home holds a session of that
  time already: then it is left out whole. Two exports older than the newest are not told
  apart: import them oldest first too. A folder, a loose `MyActivity.json` or a ZIP renamed since keeps the rule
  below, and resets the record, so the next named ZIP is compared to nothing and keeps
  the rule below too.
- **Known limits of re-importing** (for an export whose time is not known, these
  cannot be told apart from an older export’s import): a session whose last turn was
  deleted is kept as it was (`kept_newer`) when that turn was later than anything the
  newer export still holds, until a later export has activity after it; a session that straddles
  the export’s start (its first turn aged out) is retired whole (a newer named export
  does this too), so its aged-out turns
  move to `retired/` with it rather than staying searchable; and re-importing an
  older export after a newer one can put a turn in two sessions or bring back an
  answer as the older export had it, inside the older export’s span. Import exports
  oldest first.

Not this: scraping gemini.google.com, its cookies or internal endpoints.

```pycon
>>> entries = [
...   {"header": "Gemini Apps", "title": "Prompted Where to eat in Lyon?",
...    "time": "2026-11-01T10:00:00.000Z", "products": ["Gemini Apps"],
...    "safeHtmlItem": [{"html": "<p>Try a <b>bouchon</b>.</p>"}]},
...   {"header": "Gemini Apps", "title": "Gave feedback: Good response",
...    "time": "2026-11-01T10:01:00.000Z", "products": ["Gemini Apps"]}]
>>> (s,) = sessions(entries)
>>> [(m["sender"], m["text"]) for m in s["chat_messages"]]
[('human', 'Where to eat in Lyon?'), ('assistant', 'Try a bouchon.')]
```

### Module Attributes

| [`HOME_NAME`](_autosummary/astern.gemini.html.md#astern.gemini.HOME_NAME)        | The home's directory name under `<data_dir>/homes/`, and so the `home` of every hit.                            |
|-------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------|
| [`PROJECT_DIR`](_autosummary/astern.gemini.html.md#astern.gemini.PROJECT_DIR)      | The one project directory inside the home (Gemini chats have no cwd).                                           |
| [`HREF`](_autosummary/astern.gemini.html.md#astern.gemini.HREF)             | Takeout gives no link to a chat; this is where its activity is listed.                                          |
| [`META_TYPE`](_autosummary/astern.gemini.html.md#astern.gemini.META_TYPE)        | The record type that marks a session as imported from Gemini.                                                   |
| [`DFLT_FOLDER`](_autosummary/astern.gemini.html.md#astern.gemini.DFLT_FOLDER)      | Where exports land unless told otherwise.                                                                       |
| [`DFLT_GAP_MINUTES`](_autosummary/astern.gemini.html.md#astern.gemini.DFLT_GAP_MINUTES) | A pause longer than this between two turns starts a new session.                                                |
| [`PROMPT_PREFIXES`](_autosummary/astern.gemini.html.md#astern.gemini.PROMPT_PREFIXES)  | The title prefixes Takeout puts before a prompt, by account language (English and German seen in real exports). |
| [`SID_PREFIX`](_autosummary/astern.gemini.html.md#astern.gemini.SID_PREFIX)       | this prefix and its first turn's UTC time.                                                                      |
| [`TITLE_CHARS`](_autosummary/astern.gemini.html.md#astern.gemini.TITLE_CHARS)      | How much of the first prompt names its session.                                                                 |
| [`HTML_HINT`](_autosummary/astern.gemini.html.md#astern.gemini.HTML_HINT)        | What to tell someone whose Takeout holds HTML.                                                                  |

### Functions

| [`default_dest`](_autosummary/astern.gemini.html.md#astern.gemini.default_dest)()                                   | `<data_dir>/homes/gemini`: the synthetic home (follows `$ASTERN_DATA_DIR`).                                                                                                                                         |
|---------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`export_time`](_autosummary/astern.gemini.html.md#astern.gemini.export_time)(export)                              | When a Takeout ZIP was exported, from its name (`takeout-20261216T100000Z-001.zip`); `None` for any other name, a folder or a loose file.                                                                           |
| [`find_exports`](_autosummary/astern.gemini.html.md#astern.gemini.find_exports)([folder])                           | Takeout archives in `folder` holding Gemini activity, newest first (by the time in a Takeout name, else the file's own).                                                                                            |
| [`html_only`](_autosummary/astern.gemini.html.md#astern.gemini.html_only)(names)                                 | Whether a Takeout holds Gemini activity as HTML only (Takeout's default), which this importer cannot read: the export has to be redone choosing JSON.                                                               |
| [`html_text`](_autosummary/astern.gemini.html.md#astern.gemini.html_text)(html)                                  | The text of an answer's HTML: tags dropped, blocks on their own lines, code in `<pre>` as written, table cells separated, scripts and styles left out.                                                              |
| [`ingest`](_autosummary/astern.gemini.html.md#astern.gemini.ingest)([export, folder, dest, gap_minutes, ...]) | Render a Gemini Takeout export into the `gemini` home; rewrite only what changed.                                                                                                                                   |
| [`iter_entries`](_autosummary/astern.gemini.html.md#astern.gemini.iter_entries)(export)                             | Every Gemini activity entry of an export: a Takeout ZIP, a folder holding `MyActivity.json` (searched below it), or that file.                                                                                      |
| [`parse_time`](_autosummary/astern.gemini.html.md#astern.gemini.parse_time)(value)                                | An ISO 8601 time, with any number of decimals, in UTC (one without a zone is read as UTC); `None` when it is not one.                                                                                               |
| [`read_sessions`](_autosummary/astern.gemini.html.md#astern.gemini.read_sessions)(export, \*\*options)               | The [`sessions()`](_autosummary/astern.gemini.html.md#astern.gemini.sessions) of an export's entries ([`iter_entries()`](_autosummary/astern.gemini.html.md#astern.gemini.iter_entries)).                                                           |
| [`sessions`](_autosummary/astern.gemini.html.md#astern.gemini.sessions)(entries, \*[, gap_minutes, ...])        | Group single-turn entries into sessions (a pause over `gap_minutes` splits), oldest first, each in the shape [`astern.claude_ai`](_autosummary/astern.claude_ai.html.md#module-astern.claude_ai) writes from. |

### astern.gemini.DFLT_FOLDER *= '~/Downloads'*

Where exports land unless told otherwise.

### astern.gemini.DFLT_GAP_MINUTES *= 30.0*

A pause longer than this between two turns starts a new session.

### astern.gemini.HOME_NAME *= 'gemini'*

The home’s directory name under `<data_dir>/homes/`, and so the `home` of every hit.

### astern.gemini.HREF *= 'https://myactivity.google.com/product/gemini'*

Takeout gives no link to a chat; this is where its activity is listed.

### astern.gemini.HTML_HINT *= 'this Takeout holds Gemini activity as HTML; export again choosing JSON under My Activity → Multiple formats'*

What to tell someone whose Takeout holds HTML.

### astern.gemini.META_TYPE *= 'gemini-meta'*

The record type that marks a session as imported from Gemini.

### astern.gemini.PROJECT_DIR *= 'gemini'*

The one project directory inside the home (Gemini chats have no cwd).

### astern.gemini.PROMPT_PREFIXES *= ('Prompted ', 'Eingegebener Prompt: ')*

The title prefixes Takeout puts before a prompt, by account language (English and
German seen in real exports). Extend through `prompt_prefixes=` for another one;
without it, a turn that has an answer is still kept, its title whole.

### astern.gemini.SID_PREFIX *= 'gemini-'*

this prefix and its first turn’s UTC time.

* **Type:**
  A session’s id

### astern.gemini.TITLE_CHARS *= 80*

How much of the first prompt names its session.

### astern.gemini.default_dest()

`<data_dir>/homes/gemini`: the synthetic home (follows `$ASTERN_DATA_DIR`).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.gemini.export_time(export)

When a Takeout ZIP was exported, from its name (`takeout-20261216T100000Z-001.zip`);
`None` for any other name, a folder or a loose file.

```pycon
>>> export_time("takeout-20261216T100000Z-001.zip").isoformat()
'2026-12-16T10:00:00+00:00'
>>> export_time("MyActivity.json") is None
True
```

* **Return type:**
  [`datetime`](https://docs.python.org/3/library/datetime.html#datetime.datetime) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.gemini.find_exports(folder='~/Downloads')

Takeout archives in `folder` holding Gemini activity, newest first (by the time
in a Takeout name, else the file’s own). Only the archive’s list of names is read.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)]

### astern.gemini.html_only(names)

Whether a Takeout holds Gemini activity as HTML only (Takeout’s default), which
this importer cannot read: the export has to be redone choosing JSON.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.gemini.html_text(html)

The text of an answer’s HTML: tags dropped, blocks on their own lines, code in
`<pre>` as written, table cells separated, scripts and styles left out.

```pycon
>>> html_text("<p>One &amp; two</p><ul><li>a</li><li>b</li></ul>")
'One & two\na\nb'
>>> html_text("<pre>def f():\n    return 1</pre><table><tr><td>x</td><td>y</td></tr></table>")
'def f():\n    return 1\nx | y'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.gemini.ingest(export=None, `*`, folder='~/Downloads', dest=None, gap_minutes=30.0, prompt_prefixes=('Prompted ', 'Eingegebener Prompt: '))

Render a Gemini Takeout export into the `gemini` home; rewrite only what changed.

`export`: a Takeout ZIP, a folder, or `MyActivity.json`; without one, the newest
Takeout ZIP holding Gemini activity in `folder`. Returns counts and the home’s path.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.gemini.iter_entries(export)

Every Gemini activity entry of an export: a Takeout ZIP, a folder holding
`MyActivity.json` (searched below it), or that file.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.gemini.parse_time(value)

An ISO 8601 time, with any number of decimals, in UTC (one without a zone is read as
UTC); `None` when it is not one.

```pycon
>>> parse_time("2026-11-01T11:00:00.5+01:00") == parse_time("2026-11-01T10:00:00.500Z")
True
```

* **Return type:**
  [`datetime`](https://docs.python.org/3/library/datetime.html#datetime.datetime) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.gemini.read_sessions(export, \*\*options)

The [`sessions()`](_autosummary/astern.gemini.html.md#astern.gemini.sessions) of an export’s entries ([`iter_entries()`](_autosummary/astern.gemini.html.md#astern.gemini.iter_entries)).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.gemini.sessions(entries, `*`, gap_minutes=30.0, prompt_prefixes=('Prompted ', 'Eingegebener Prompt: '), before=None)

Group single-turn entries into sessions (a pause over `gap_minutes` splits),
oldest first, each in the shape [`astern.claude_ai`](_autosummary/astern.claude_ai.html.md#module-astern.claude_ai) writes from. `before` leaves
out the turns from that time on.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]


# _autosummary/astern.grep.html.md

# astern.grep

Regex search over raw transcripts, across every home, with no index to maintain.

The index-backed route ([`astern.tools.recall()`](_autosummary/astern.tools.html.md#astern.tools.recall), over `ir`) needs `sync` and
`index` to have run and finds paraphrases; this one reads the JSONL files where
they lie and finds exact things: a name, an identifier, an error string, a URL, a
phrase. It is *structure-aware*: the pattern is matched against the text of the
conversational fields only (the human prompt, the assistant’s prose, optionally the
tool inputs and session titles), never against the raw JSON line, so the
`CLAUDE.md` attachment every session carries, JSON escapes and record keys do not
produce hits.

Two stages keep it fast on gigabytes: `rg -l` picks the files whose raw bytes
could match (a superset, see [`raw_prefilter_pattern()`](_autosummary/astern.grep.html.md#astern.grep.raw_prefilter_pattern)), then only those files
are parsed and matched field by field. Without `rg` every candidate is parsed.

```pycon
>>> import json, tempfile
>>> recs = [
...   {"type": "user", "sessionId": "s1", "cwd": "/p/shop", "timestamp": "2026-10-01T10:00:00Z",
...    "message": {"role": "user", "content": "Where is the Acme-corp agreement?"}},
...   {"type": "assistant", "timestamp": "2026-10-01T10:01:00Z",
...    "message": {"content": [{"type": "text", "text": "In the agreement folder."}]}},
... ]
>>> with tempfile.TemporaryDirectory() as d:
...     p = Path(d, ".claude", "projects", "-p-shop"); p.mkdir(parents=True)
...     _ = Path(p, "s1.jsonl").write_text("\n".join(json.dumps(r) for r in recs))
...     r = grep_sessions("acme\\w*", home=Path(d, ".claude"), use_rg=False)
>>> r["n_sessions"], r["sessions"][0]["n_hits"], r["sessions"][0]["hits"][0]["role"]
(1, 1, 'user')
```

### Module Attributes

| [`ROLES`](_autosummary/astern.grep.html.md#astern.grep.ROLES)   | The fields a hit can come from.   |
|----------------------------------------------------------|-----------------------------------|

### Functions

| [`grep_sessions`](_autosummary/astern.grep.html.md#astern.grep.grep_sessions)(pattern, \*[, home, project, ...])   | Sessions whose conversational text matches the regex `pattern`, best first.     |
|-----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`raw_prefilter_pattern`](_autosummary/astern.grep.html.md#astern.grep.raw_prefilter_pattern)(pattern)                     | Widen `pattern` so it matches the *raw JSON line* wherever it matches the text. |

### astern.grep.ROLES *= ('user', 'assistant', 'tool', 'title')*

The fields a hit can come from. `user` is the human prompt (wrapper tags and
system reminders stripped), `assistant` the assistant’s prose, `tool` the
tool inputs (commands, file bodies, queries), `title` the session’s titles.

### astern.grep.grep_sessions(pattern, `*`, home='all', project=None, since_days=None, roles='user,assistant,title', kinds='session', ignore_case=True, k=20, context=100, max_snippets=3, sort='recent', use_rg=True)

Sessions whose conversational text matches the regex `pattern`, best first.

`home` defaults to every home ([`ALL_HOMES`](_autosummary/astern.sources.html.md#astern.sources.ALL_HOMES)). `project`
is a case-insensitive substring of the session’s cwd (or project slug).
`roles` picks the fields ([`ROLES`](_autosummary/astern.grep.html.md#astern.grep.ROLES); `all` for every one). `sort` is
`recent` (last activity first) or `hits` (most matches first). The pattern is
a Python regex; `ignore_case` is on by default.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.grep.raw_prefilter_pattern(pattern)

Widen `pattern` so it matches the *raw JSON line* wherever it matches the text.

The real pattern runs on the decoded text of a field; this one only picks the
raw lines worth decoding, so it may over-match but must never under-match. In
JSON a quote, a backslash and control characters are escaped (`\"`, `\\`,
`\n`, `\u001b`), so every atom that could match one of those (`.`, `\s`,
`\W`, `\S`, `\D`, a character class, a literal `"` or `\\`, a control
escape) also accepts any JSON escape. An atom that could match a space also accepts
all that one space of the text may stand for (`_GAP`), since a prompt is searched
with its line breaks and tags turned into single spaces. Such a widened atom, and a group
that holds one, has no upper count, and a lower one of at most `_MAX_COPIES`, where
the pattern counts (`.{0,80}`, `(a b){3}`): `rg` compiles a copy of it for each time,
which made such a pattern many times slower. Assertions that cannot hold inside a JSON string
(`\b`, `\B`, `^`, `$`, `\A`, `\Z`) are dropped. Constructs `rg` cannot compile
(lookarounds, backreferences) make the caller fall back to decoding every line, and so do
the patterns `_prefilter_applies()` names.

Known limits: a letter written as `\uXXXX` that only `\w` stands for; and,
with the `tool` role, a wildcard for the brackets around a tool’s name
(`Bash\W+git`), and a tool input of no known shape, which is searched as re-written
JSON, whose key order and spaces the raw line need not have.

```pycon
>>> bool(re.search(raw_prefilter_pattern('foo bar'), r'foo\n\n  bar'))
True
>>> raw_prefilter_pattern(r'^\bac\b$')
'ac'
>>> raw_prefilter_pattern(r'ab\d+')
'ab\\d+'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/astern.importers.html.md

# astern.importers

The chat importers: one registry, so a new assistant’s export is one entry.

Each importer turns an assistant’s official data export into a searchable home
([`astern.claude_ai`](_autosummary/astern.claude_ai.html.md#module-astern.claude_ai), [`astern.chatgpt`](_autosummary/astern.chatgpt.html.md#module-astern.chatgpt), [`astern.gemini`](_autosummary/astern.gemini.html.md#module-astern.gemini)). An
[`Importer`](_autosummary/astern.importers.html.md#astern.importers.Importer) names its home, says whether a path is one of its exports, finds its
exports in a folder, and ingests one. [`chat_import()`](_autosummary/astern.importers.html.md#astern.importers.chat_import) loops over `IMPORTERS`:
it takes the importer asked for, else the one that recognises the path, else the
newest export any of them finds.

```pycon
>>> [i.name for i in IMPORTERS]
['claude-ai', 'chatgpt', 'gemini']
>>> importer_for('gemini').home
'gemini'
```

### Module Attributes

| [`HEAD_BYTES`](_autosummary/astern.importers.html.md#astern.importers.HEAD_BYTES)   | How much of a loose `conversations.json` is read to tell its maker.   |
|---------------------------------------------------------------|-----------------------------------------------------------------------|

### Functions

| [`chat_import`](_autosummary/astern.importers.html.md#astern.importers.chat_import)([export, source, folder, ...])   | Make an assistant's chat export searchable as its home.   |
|-----------------------------------------------------------------------------------------------|-----------------------------------------------------------|
| [`detect`](_autosummary/astern.importers.html.md#astern.importers.detect)(export, \*[, importers])              | The importer whose export `export` is.                    |
| [`importer_for`](_autosummary/astern.importers.html.md#astern.importers.importer_for)(source, \*[, importers])        | The importer named `source` (its name or its home).       |

### Classes

| [`Importer`](_autosummary/astern.importers.html.md#astern.importers.Importer)(name, home, is_export, ...[, doc, ...])   | One assistant's export: its home, how to recognise and find it, how to read it.   |
|-----------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|

### astern.importers.HEAD_BYTES *= 65536*

How much of a loose `conversations.json` is read to tell its maker.

### *class* astern.importers.Importer(name, home, is_export, find_exports, ingest, doc='', can_be_complete=False, read=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One assistant’s export: its home, how to recognise and find it, how to read it.

#### can_be_complete *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

an export can hold every chat there is (a Google Takeout
holds a span of time, and [`astern.gemini`](_autosummary/astern.gemini.html.md#module-astern.gemini) retires what it replaces by itself)

* **Type:**
  `ingest` takes `complete`

#### read *: [Callable](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[..., [Iterable](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable)[[dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]]] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

The conversations of one export, in the shape [`astern.claude_ai`](_autosummary/astern.claude_ai.html.md#module-astern.claude_ai) writes from
([`astern.conversations.iter_conversations()`](_autosummary/astern.conversations.html.md#astern.conversations.iter_conversations) makes plain records of them)

### astern.importers.chat_import(export=None, \*, source=None, folder='~/Downloads', complete=False, importers=(Importer(name='claude-ai', home='claude-ai', is_export=<function \_is_claude_ai>, find_exports=<function find_exports>, ingest=<function ingest>, doc='claude.ai: Settings → Privacy → Export data', can_be_complete=True, read=<function read_conversations>), Importer(name='chatgpt', home='chatgpt', is_export=<function \_is_chatgpt>, find_exports=<function find_exports>, ingest=<function ingest>, doc='ChatGPT: Settings → Data controls → Export data', can_be_complete=True, read=<function read_threads>), Importer(name='gemini', home='gemini', is_export=<function \_is_gemini>, find_exports=<function find_exports>, ingest=<function ingest>, doc='Gemini: Google Takeout → My Activity → Gemini Apps', can_be_complete=False, read=<function read_sessions>)))

Make an assistant’s chat export searchable as its home.

`source` names the importer (`claude-ai`, `chatgpt`, `gemini`); without it,
the importer that recognises `export`; without `export` either, the newest
export any importer finds in `folder`. `complete=True`: the export holds every chat
of the account, so a stored one it lacks was deleted there and is retired.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.importers.detect(export, \*, importers=(Importer(name='claude-ai', home='claude-ai', is_export=<function \_is_claude_ai>, find_exports=<function find_exports>, ingest=<function ingest>, doc='claude.ai: Settings → Privacy → Export data', can_be_complete=True, read=<function read_conversations>), Importer(name='chatgpt', home='chatgpt', is_export=<function \_is_chatgpt>, find_exports=<function find_exports>, ingest=<function ingest>, doc='ChatGPT: Settings → Data controls → Export data', can_be_complete=True, read=<function read_threads>), Importer(name='gemini', home='gemini', is_export=<function \_is_gemini>, find_exports=<function find_exports>, ingest=<function ingest>, doc='Gemini: Google Takeout → My Activity → Gemini Apps', can_be_complete=False, read=<function read_sessions>)))

The importer whose export `export` is.

* **Return type:**
  [`Importer`](_autosummary/astern.importers.html.md#astern.importers.Importer)

### astern.importers.importer_for(source, \*, importers=(Importer(name='claude-ai', home='claude-ai', is_export=<function \_is_claude_ai>, find_exports=<function find_exports>, ingest=<function ingest>, doc='claude.ai: Settings → Privacy → Export data', can_be_complete=True, read=<function read_conversations>), Importer(name='chatgpt', home='chatgpt', is_export=<function \_is_chatgpt>, find_exports=<function find_exports>, ingest=<function ingest>, doc='ChatGPT: Settings → Data controls → Export data', can_be_complete=True, read=<function read_threads>), Importer(name='gemini', home='gemini', is_export=<function \_is_gemini>, find_exports=<function find_exports>, ingest=<function ingest>, doc='Gemini: Google Takeout → My Activity → Gemini Apps', can_be_complete=False, read=<function read_sessions>)))

The importer named `source` (its name or its home).

* **Return type:**
  [`Importer`](_autosummary/astern.importers.html.md#astern.importers.Importer)


# _autosummary/astern.improve.html.md

# astern.improve

`improve`: one pass of the improvement loop, after a refresh.

`recurring` (cluster what keeps happening) → `propose` (triage, file at most a few
issues) → `effect` (re-measure fixes that landed). Each step is guarded: a failure is
recorded and the next step still runs, then the pass raises so the scheduler’s failure
handling sees a non-zero exit. `effect` goes on past an issue `gh` fails for and lists it
in `errors`: that is a failure too. The steps are the plain functions of their own modules;
this one only sequences them.

### Functions

| [`improve`](_autosummary/astern.improve.html.md#astern.improve.improve)(\*[, max_issues, window_days, store])   | Run `recurring`, `propose` and `effect` in order; raise [`StepFailed`](_autosummary/astern.improve.html.md#astern.improve.StepFailed) at the end if any failed.   |
|--------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------|

### Exceptions

| [`StepFailed`](_autosummary/astern.improve.html.md#astern.improve.StepFailed)   | One or more steps of the pass raised; `args[0]` lists them.   |
|---------------------------------------------------------------|---------------------------------------------------------------|

### *exception* astern.improve.StepFailed

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

One or more steps of the pass raised; `args[0]` lists them.

### astern.improve.improve(`*`, max_issues=5, window_days=30, store=None)

Run `recurring`, `propose` and `effect` in order; raise [`StepFailed`](_autosummary/astern.improve.html.md#astern.improve.StepFailed) at the end if any failed.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/astern.instructions.html.md

# astern.instructions

Which agent instructions were in force at a date?

Asking *why did the agent do that* ends at what it had been told: the project’s
`CLAUDE.md` and rules, and the global file, skills, sub-agents, hooks and settings of
the Claude home. This module answers for a past date, from what is still on disk:

- a file inside a git repository: its state at the last commit before the date, on the
  current branch. For the home’s skills, agents and hooks, that means following the links
  that install them to the repository that holds them;
- a file outside any repository: the file itself when it has not changed since, else its
  dated backups (`<name>.bak…`) on each side of the date. When those two differ, the
  content changed at an unknown moment between them, and the row says so;
- otherwise `unknown`, which is reported and never guessed.

Two limits, stated in the result’s `notes`: the links are *today’s* links, so a skill
that was installed then and has since been removed does not appear; and “in force” means
“existed in that state”, not “was read”. Which skills a session loaded and which hooks
fired is what the transcripts say (`astern lenses hooks`).

```pycon
>>> parse_when('2026-03-01').isoformat()
'2026-03-01T23:59:59+00:00'
>>> parse_when('2026-03-01T10:00:00+02:00').isoformat()
'2026-03-01T10:00:00+02:00'
```

### Module Attributes

| [`REPO_INSTRUCTIONS`](_autosummary/astern.instructions.html.md#astern.instructions.REPO_INSTRUCTIONS)   | What a repository can hold that instructs a coding agent (git pathspecs).   |
|----------------------------------------------------------------------|-----------------------------------------------------------------------------|
| [`HOME_FILES`](_autosummary/astern.instructions.html.md#astern.instructions.HOME_FILES)          | The home's single files, and its folders of installed primitives.           |

### Functions

| [`commit_dated`](_autosummary/astern.instructions.html.md#astern.instructions.commit_dated)(repo, revision)                  | `{commit, date}` of a revision, dated by when it was committed.                                            |
|------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------|
| [`count_states`](_autosummary/astern.instructions.html.md#astern.instructions.count_states)(rows)                            | `{kind: {state: n}}`, the summary of [`home_instructions()`](_autosummary/astern.instructions.html.md#astern.instructions.home_instructions). |
| [`home_instructions`](_autosummary/astern.instructions.html.md#astern.instructions.home_instructions)(home, when)                 | The state at `when` of each primitive installed in one Claude home.                                        |
| [`parse_when`](_autosummary/astern.instructions.html.md#astern.instructions.parse_when)(when)                              | An aware datetime; a bare date means the end of that day, UTC.                                             |
| [`repo_instructions`](_autosummary/astern.instructions.html.md#astern.instructions.repo_instructions)(repo, when, \*[, revision]) | The instruction files in `repo`'s tree at `when`, with the commit to read.                                 |

### astern.instructions.HOME_FILES *= ('CLAUDE.md', 'settings.json', 'settings.local.json')*

The home’s single files, and its folders of installed primitives.

### astern.instructions.REPO_INSTRUCTIONS *= (':(glob)\*\*/CLAUDE.md', ':(glob)\*\*/CLAUDE.local.md', ':(glob)\*\*/AGENTS.md', ':(glob)\*\*/GEMINI.md', '.claude', '.cursor/rules', '.cursorrules', '.github/copilot-instructions.md', '.github/instructions', '.mcp.json')*

What a repository can hold that instructs a coding agent (git pathspecs).

### astern.instructions.commit_dated(repo, revision)

`{commit, date}` of a revision, dated by when it was committed.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.instructions.count_states(rows)

`{kind: {state: n}}`, the summary of [`home_instructions()`](_autosummary/astern.instructions.html.md#astern.instructions.home_instructions).

```pycon
>>> count_states([{'kind': 'skills', 'state': 'unknown'}] * 2)
{'skills': {'unknown': 2}}
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`int`](https://docs.python.org/3/builtins/functions.html#int)]]

### astern.instructions.home_instructions(home, when)

The state at `when` of each primitive installed in one Claude home.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.instructions.parse_when(when)

An aware datetime; a bare date means the end of that day, UTC.

* **Return type:**
  [`datetime`](https://docs.python.org/3/library/datetime.html#datetime.datetime)

### astern.instructions.repo_instructions(repo, when, `*`, revision=None)

The instruction files in `repo`’s tree at `when`, with the commit to read.

That commit is the last one of the current branch before `when`, by its own line
of history (a side branch merged later was not in force); or `revision`, if given.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/astern.items.html.md

# astern.items

What one item of work (an issue, a pull request) cost in agent work.

Two grains already exist: the time ledger (hours per project folder) and the `stats`
lens (size of one session). This is the grain between them: **one record per item**, so
a plan that sizes an item can cite a measurement instead of “a guess”, and a
distribution per *kind* of item (“a small PR in a Python package”) can say n, median
and spread.

Deterministic, no model call. Three steps, each usable alone:

- [`join_item()`](_autosummary/astern.items.html.md#astern.items.join_item) finds the stored sessions that worked an item and says **which rule
  matched**, strongest first: `trailer` (the merged commit’s `Claude-Session:` id,
  through the bridge id), `branch` (the item’s branch is the session’s `git_branch`),
  `issue` (the item’s issue number is a token of the session’s `git_branch`). The
  first rule that finds anything wins; weaker rules never widen a stronger match. With
  the item’s `repo`, `branch` and `issue` look only at sessions that ran in it.
- [`item_record()`](_autosummary/astern.items.html.md#astern.items.item_record) sums the matched sessions *and their subagents*: agent active
  seconds (consecutive turn starts, each gap capped at `idle`, the time ledger’s rule
  at turn grain), tokens by model, the owner’s prompts and minutes (a prompt counts
  `min(window, minutes since the previous one)`, dispatch briefs excluded), and the
  interval from the first turn to `merged_at` so waits show apart from work.
- [`distribution()`](_autosummary/astern.items.html.md#astern.items.distribution) groups records by a key and reports n, median and percentiles,
  **refusing to print a percentile below a minimum n**.

An *item* is a plain dict the caller supplies (from `gh`, a fixture, anything):
`{"id", "repo", "branch", "text", "merged_at", "trailer_sessions", "kind": {...}}`.
Give `repo` (`owner/name`, its address or its folder) when the store holds more than one
repository: issue 12 and its branch exist in many. A session is in it when a folder of its
path has the repository’s name (`_sessions_of()` says what that cannot tell apart).
Nothing here talks to GitHub: the merge time and the trailer live there, not in transcripts.

```pycon
>>> join_rule_names()
('trailer', 'branch', 'issue')
>>> sorted(_issue_numbers("fix/issue-12-and-34"))
['12', '34']
>>> _percentile([1, 2, 3, 4], 50)
2.5
```

### Module Attributes

| [`MIN_N`](_autosummary/astern.items.html.md#astern.items.MIN_N)      | Below this many records a distribution prints counts only, never percentiles.   |
|-------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`TOKEN_KEYS`](_autosummary/astern.items.html.md#astern.items.TOKEN_KEYS) | Token fields summed per model; `api_calls` is kept as a count of calls.         |
| [`JOIN_RULES`](_autosummary/astern.items.html.md#astern.items.JOIN_RULES) | pass your own `rules=` of `(name, fn(store, item))`.                            |

### Functions

| [`distribution`](_autosummary/astern.items.html.md#astern.items.distribution)(records, \*[, by, metric, ...])   | n, median and percentiles of `metric` per value of `kind[by]` (all if `by` is None).    |
|-------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------|
| [`item_record`](_autosummary/astern.items.html.md#astern.items.item_record)(store, item, \*[, idle, ...])      | The measured cost of one item: see the module docstring for each field's rule.          |
| [`item_records`](_autosummary/astern.items.html.md#astern.items.item_records)(store, items, \*\*kw)             | [`item_record()`](_autosummary/astern.items.html.md#astern.items.item_record) for each item, in order. |
| [`join_item`](_autosummary/astern.items.html.md#astern.items.join_item)(store, item, \*[, rules])            | `(rule, session_ids)` of the first rule that matches; subagents included.               |
| `join_rule_names`()                                                                             |                                                                                         |
| [`turn_model`](_autosummary/astern.items.html.md#astern.items.turn_model)(turn)                               | The model a turn's tokens are filed under: its first model, else `unknown`.             |

### astern.items.JOIN_RULES *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Callable](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[Store](_autosummary/astern.store.html.md#astern.store.Store), [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]], [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]]], ...]* *= (('trailer', <function \_by_trailer>), ('branch', <function \_by_branch>), ('issue', <function \_by_issue>))*

pass your own `rules=` of `(name, fn(store, item))`.

* **Type:**
  Strongest first. The seam

### astern.items.MIN_N *= 5*

Below this many records a distribution prints counts only, never percentiles.

### astern.items.TOKEN_KEYS *= ('input_tokens', 'output_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')*

Token fields summed per model; `api_calls` is kept as a count of calls.

### astern.items.distribution(records, `*`, by=None, metric='agent_seconds', min_n=5, percentiles=(25, 50, 75, 90))

n, median and percentiles of `metric` per value of `kind[by]` (all if `by` is None).

Unjoined records (no sessions) are counted separately and never enter a sample: a zero
for “we could not find the work” would drag every median down. A group with fewer than
`min_n` joined records reports `n` and `"refused": "n < min_n"` and **no
percentile**, because a percentile of three numbers is a story, not a measurement.

```pycon
>>> rs = [{"id": i, "kind": {"size": "s"}, "sessions": ["x"], "agent_seconds": 10 * i} for i in (1, 2, 3)]
>>> distribution(rs, by="size", min_n=5)["groups"]["s"]
{'n': 3, 'refused': 'n < 5'}
>>> distribution(rs, by="size", min_n=3)["groups"]["s"]["median"]
20.0
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.items.item_record(store, item, \*, idle=300, owner_window=5, dispatch_markers=('Reply in at most five lines', ), rules=(('trailer', <function \_by_trailer>), ('branch', <function \_by_branch>), ('issue', <function \_by_issue>)))

The measured cost of one item: see the module docstring for each field’s rule.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.items.item_records(store, items, \*\*kw)

[`item_record()`](_autosummary/astern.items.html.md#astern.items.item_record) for each item, in order. One whose `repo` is needed for its join
and cannot be read raises `ValueError` with its id, and no record is returned.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.items.join_item(store, item, \*, rules=(('trailer', <function \_by_trailer>), ('branch', <function \_by_branch>), ('issue', <function \_by_issue>)))

`(rule, session_ids)` of the first rule that matches; subagents included.

`(None, [])` when no rule matches: the item is reported as unjoined, never guessed.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### astern.items.turn_model(turn)

The model a turn’s tokens are filed under: its first model, else `unknown`.

```pycon
>>> turn_model({'models': ['m1', 'm2']}), turn_model({})
('m1', 'unknown')
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/astern.judge.html.md

# astern.judge

The `judge=` seam: an LLM call that returns text or JSON *and says what it cost*.

The default judge is the local `claude` CLI run headless (`claude -p`). That is a
deliberate choice, not a shortcut: astern is used from Claude Code, by someone on a
Claude subscription, so the subscription is the budget and the CLI is the only
client that draws on it. `--output-format json` reports the usage of every call,
which is exactly the dependent variable the cost model in [`astern.estimate`](_autosummary/astern.estimate.html.md#module-astern.estimate)
needs. `--no-session-persistence` keeps the judge’s own calls out of
`~/.claude/projects` (verified by counting transcripts before and after), so the
miner does not grow the corpus it mines.

Five things about the flags, each measured against the real CLI on 2026-09-07 and
each load-bearing:

- **Not** `--bare`. Its own help says Anthropic auth is *strictly*
  `ANTHROPIC_API_KEY` or an `apiKeyHelper` — “OAuth and keychain are never
  read” — so on a subscription every `--bare` call comes back
  `"Not logged in · Please run /login"`. [`SANDBOX_FLAGS`](_autosummary/astern.judge.html.md#astern.judge.SANDBOX_FLAGS) uses
  `--safe-mode` instead, which disables the same customizations (CLAUDE.md,
  skills, hooks, plugins, MCP) and leaves authentication alone.
- `--tools ""` really does empty the tool set: same prompt, same system prompt,
  1,109 input tokens with it against 14,925 without. (Asking the model what tools
  it has is not a test — it confidently lists six it does not have.)
- A failed call **exits 0**. The “not logged in” answer above came back on
  `returncode == 0` with `is_error: true` in the JSON, so the return code alone
  is not a success check.
- `--json-schema` is honoured and the parsed object lands under
  `structured_output`; `result` still holds the text. Passing our own
  `--system-prompt` also removes the ~4k-token default preamble from every call
  and moves the whole input into `input_tokens` (nothing is prompt-cached), which
  is what makes the regression in [`astern.estimate`](_autosummary/astern.estimate.html.md#module-astern.estimate) a straight line.
- **\`\`–json-schema\`\` is the retry driver, not a safety net.** When the model’s
  structured answer fails the CLI’s own schema validation, the CLI retries by
  re-sending the *whole* conversation — measured at a 40% retry rate on plain
  haiku calls and 100% on `--effort low` ones, multiplying input tokens 3-4x for
  work a single pass does for a fraction of the cost. [`claude_judge()`](_autosummary/astern.judge.html.md#astern.judge.claude_judge) defaults
  to `strict_schema=False`: the schema is embedded in the prompt as an
  instruction instead of passed as `--json-schema`, and the answer is parsed
  with `_parse_json_loose()`. There is no CLI-side retry to fail, so a slightly
  malformed answer costs one round trip and a `judge_error` finding — not three
  round trips and the same finding. `strict_schema=True` restores the old
  behaviour for callers that need CLI-side schema enforcement more than they need
  a predictable bill.

The call runs in an environment without the variables that would bill an API key or
send it to another endpoint (`_plan_env()`): a shell that exports one for its own
programs does not move the judge off the subscription.

A replacement is any callable with the same signature returning a [`Judgment`](_autosummary/astern.judge.html.md#astern.judge.Judgment)
— an `aix.prompt_func` for API billing, or a recorded-replay judge for tests.

```pycon
>>> j = replay_judge({'hello': '{"answer": 1}'})
>>> r = j('hello', schema={'type': 'object'})
>>> r.data, r.usage['input_tokens'] > 0, r.error
({'answer': 1}, True, None)
>>> total_tokens(r.usage) == r.usage['input_tokens'] + r.usage['output_tokens']
True
```

### Module Attributes

| [`DFLT_JUDGE_CWD`](_autosummary/astern.judge.html.md#astern.judge.DFLT_JUDGE_CWD)   | an empty folder of its own, created on each call if missing.                    |
|-------------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`SANDBOX_FLAGS`](_autosummary/astern.judge.html.md#astern.judge.SANDBOX_FLAGS)    | Flags that make one headless call a stateless, tool-less, corpus-neutral judge. |
| [`INPUT_KEYS`](_autosummary/astern.judge.html.md#astern.judge.INPUT_KEYS)       | The usage keys that are billed as input.                                        |

### Functions

| [`claude_judge`](_autosummary/astern.judge.html.md#astern.judge.claude_judge)(prompt, \*[, schema, model, ...])   | Run `claude -p` headless on `prompt` and return a [`Judgment`](_autosummary/astern.judge.html.md#astern.judge.Judgment).                                                                           |
|---------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`input_tokens`](_autosummary/astern.judge.html.md#astern.judge.input_tokens)(usage)                              | Billed input of one call: fresh input plus both halves of the cache.                                                                                                                   |
| [`judge_cwd`](_autosummary/astern.judge.html.md#astern.judge.judge_cwd)([cwd])                                 | The folder a judge call runs in: `cwd` as given, [`DFLT_JUDGE_CWD`](_autosummary/astern.judge.html.md#astern.judge.DFLT_JUDGE_CWD) (created if missing) for the default, `None` to inherit the caller's. |
| [`replay_judge`](_autosummary/astern.judge.html.md#astern.judge.replay_judge)(answers, \*[, default])             | A judge that answers from a mapping of prompt → text; for tests and dry runs.                                                                                                          |
| [`total_tokens`](_autosummary/astern.judge.html.md#astern.judge.total_tokens)(usage)                              | Input (all three flavours) plus output.                                                                                                                                                |

### Classes

| [`Judgment`](_autosummary/astern.judge.html.md#astern.judge.Judgment)(text[, data, usage, cost_usd, ...])   | What one judge call returned and what it cost.   |
|-------------------------------------------------------------------------------------------------|--------------------------------------------------|

### astern.judge.DFLT_JUDGE_CWD *= PosixPath('/home/runner/.local/share/astern/judge-cwd')*

an empty folder of its own,
created on each call if missing. The caller’s own folder is wrong twice: a project’s
`.claude` settings and hooks would apply to the judge, and a batch launched from
a folder that is later removed (a worktree) fails every call that follows with
“the current directory no longer exists” (2026-12-06: 953 calls of one batch). A
temp folder is no better: a Claude Code session’s `TMPDIR` is per session.

* **Type:**
  Where the judge’s `claude` runs unless told otherwise

### astern.judge.INPUT_KEYS *= ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')*

The usage keys that are billed as input. `input_tokens` alone under-reports by
an order of magnitude whenever the default system prompt is cached.

### *class* astern.judge.Judgment(text, data=None, usage=dict(), cost_usd=None, duration_ms=None, model='', prompt_chars=0, num_turns=1, raw=None, error=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What one judge call returned and what it cost.

#### num_turns *: [int](https://docs.python.org/3/builtins/functions.html#int)* *= 1*

How many API round trips the CLI made for this one call. It is normally 1, but a
structured answer the schema rejects is retried with the whole conversation
resent, so this is the multiplier on the input the view actually explains — the
single largest source of variance in the cost model, and invisible without it.

### astern.judge.SANDBOX_FLAGS *= ('--safe-mode', '--no-session-persistence', '--tools', '')*

Flags that make one headless call a stateless, tool-less, corpus-neutral judge.
`--safe-mode` (not `--bare`: see the module docstring) drops CLAUDE.md, skills,
hooks, plugins and MCP; `--tools ""` empties the tool set; the persistence flag
keeps the call out of `~/.claude/projects`.

### astern.judge.claude_judge(prompt, `*`, schema=None, model='haiku', effort=None, system=None, timeout_s=900, claude_bin='claude', strict_schema=False, cwd='stable')

Run `claude -p` headless on `prompt` and return a [`Judgment`](_autosummary/astern.judge.html.md#astern.judge.Judgment).

`cwd` is the folder `claude` runs in (default: [`DFLT_JUDGE_CWD`](_autosummary/astern.judge.html.md#astern.judge.DFLT_JUDGE_CWD), never
the caller’s; `None` inherits it). A folder that cannot be made or entered is
a failed judgment, never an exception. The environment is the caller’s without the
variables that would take the call off the signed-in plan (`_plan_env()`).

Tools are disabled and customizations skipped ([`SANDBOX_FLAGS`](_autosummary/astern.judge.html.md#astern.judge.SANDBOX_FLAGS)): the judge
reads what it is given and answers; it never explores. `schema` requests
structured output.

By default (`strict_schema=False`, see the module docstring) `schema` is
never passed to the CLI as `--json-schema` — that is what triggers the CLI’s
own retry-with-full-conversation behaviour on a rejected answer. Instead the
schema is embedded in the prompt (or the system prompt, when one is given) as a
terse instruction, and the answer is parsed with `_parse_json_loose()`. An
answer that still does not parse is not retried; it comes back as a
`Judgment` with `error='unparseable JSON'` and `data=None` — the usage the
call actually spent is still recorded, because the call still happened.

With `strict_schema=True`, `schema` is passed as `--json-schema` and the
parsed object comes back under `structured_output` — today’s behaviour,
retries included.

* **Return type:**
  [`Judgment`](_autosummary/astern.judge.html.md#astern.judge.Judgment)

### astern.judge.input_tokens(usage)

Billed input of one call: fresh input plus both halves of the cache.

```pycon
>>> input_tokens({'input_tokens': 9, 'cache_creation_input_tokens': 4241})
4250
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### astern.judge.judge_cwd(cwd='stable')

The folder a judge call runs in: `cwd` as given, [`DFLT_JUDGE_CWD`](_autosummary/astern.judge.html.md#astern.judge.DFLT_JUDGE_CWD)
(created if missing) for the default, `None` to inherit the caller’s.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.judge.replay_judge(answers, `*`, default=None)

A judge that answers from a mapping of prompt → text; for tests and dry runs.

A prompt with no recorded answer is an *error* judgment unless `default` is
given — silently answering `""` would let a test mistake a missing recording
for a real (empty) verdict, which is the one thing a replay judge must not do.

```pycon
>>> replay_judge({})('unseen').error
'no recorded answer'
>>> replay_judge({}, default='{}')('unseen').error is None
True
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Judgment`](_autosummary/astern.judge.html.md#astern.judge.Judgment)]

### astern.judge.total_tokens(usage)

Input (all three flavours) plus output.

```pycon
>>> total_tokens({'input_tokens': 10, 'output_tokens': 5})
15
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)


# _autosummary/astern.ledger.html.md

# astern.ledger

Idempotency: what has already been analyzed, so no token is spent twice.

One ledger entry per session. It records the source file’s fingerprint (size and
mtime) and, per lens, the lens version and the last turn index the lens has seen.
[`plan()`](_autosummary/astern.ledger.html.md#astern.ledger.plan) turns that into one of three actions:

- `skip`        — this lens version already covered every turn that exists; or, for
  : an `L` (judged) lens, the store holds an older copy of the session
    (fewer turns, same split, same first turn; a shorter copy is trusted
    to be a prefix without checking) or there are no turns: an `L` lens
    never pays a judge for nothing.
- `incremental` — the session grew (it was resumed); analyze only the new turns,
  : from `from_index`, and the last turn seen again when it grew since
    (read while live). Only lenses that declare `incremental=True`
    get this; the rest fall back to `full`.
- `full`        — never analyzed, analyzed by an older lens version, or the turns the
  : lens saw are no longer the first ones (a re-split, caught by a digest
    of their uuids).

A heuristic (`H`) lens costs nothing, so it re-runs (`full`) whenever its findings
could point past the stored turns or were computed from another shape of them: on any
shrink, to no turns included, on a new turn split, and on a version change even with no
turns, or when never run on the session. The ledger earns its keep on the LLM lenses,
where a resumed session must not pay again for the turns it already paid for.

```pycon
>>> e = {}
>>> ten = [{'uuid': f'u{i + 1}'} for i in range(10)]
>>> plan(e, lens='problems', version=1, turns=ten, incremental=True).action
'full'
>>> mark(e, lens='problems', version=1, through_index=10, through_uuid='u10')
>>> plan(e, lens='problems', version=1, turns=ten, incremental=True).action
'skip'
>>> grown = [{'uuid': f'u{i + 1}'} for i in range(14)]  # u10 is still turn 10: just grew
>>> p = plan(e, lens='problems', version=1, turns=grown, incremental=True); p.action, p.from_index
('incremental', 10)
>>> plan(e, lens='problems', version=2, turns=grown, incremental=True).action
'full'
>>> plan(e, lens='problems', version=1, turns=grown, incremental=False).action
'full'
>>> shifted = [{'uuid': 'new'}] + grown[:-1]  # a turn was inserted before it
>>> plan(e, lens='problems', version=1, turns=shifted, incremental=True).action
'full'
```

### Functions

| `get_entry`(ledger, session_id)                                                                     |                                                                                                                                                                                                                                                                                               |
|-----------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`mark`](_autosummary/astern.ledger.html.md#astern.ledger.mark)(entry, \*, lens, version, through_index)      | Record that `lens` (at `version`) has now seen turns `[0, through_index)`.                                                                                                                                                                                                                    |
| [`plan`](_autosummary/astern.ledger.html.md#astern.ledger.plan)(entry, \*, lens, version, turns, incremental) | Decide what a lens has to do for a session, given its ledger entry and its turns.                                                                                                                                                                                                             |
| [`source_changed`](_autosummary/astern.ledger.html.md#astern.ledger.source_changed)(entry, fingerprint, \*[, ...])      | Has the transcript file changed since the ledger last saw it, or were its turns extracted in an older shape (`turns_version`, default the current [`astern.turns.TURNS_VERSION`](_autosummary/astern.turns.html.md#astern.turns.TURNS_VERSION); an entry without one is version 1)? |
| `touch_source`(entry, \*, path, home, ...)                                                          |                                                                                                                                                                                                                                                                                               |
| [`turns_digest`](_autosummary/astern.ledger.html.md#astern.ledger.turns_digest)(turns)                                | A short fingerprint of the turn uuids, in order: what a lens saw, cheaply comparable.                                                                                                                                                                                                         |

### Classes

| [`Plan`](_autosummary/astern.ledger.html.md#astern.ledger.Plan)(action, from_index, reason)   |    |
|-------------------------------------------------------------------------------------|----|

### *class* astern.ledger.Plan(action, from_index, reason)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

### astern.ledger.mark(entry, `*`, lens, version, through_index, through_uuid='', through_digest='', through_ended_at='', first_uuid='', turns_version=None, usage=None)

Record that `lens` (at `version`) has now seen turns `[0, through_index)`.

`through_uuid` is the last of them, `through_ended_at` when that last turn ended
then (a turn read while live grows later under the same uuid), `first_uuid` the
first and `through_digest` ([`turns_digest()`](_autosummary/astern.ledger.html.md#astern.ledger.turns_digest)) all of them; with `turns_version`, the split of the stored turns
the lens saw (the entry’s `source`), they let [`plan()`](_autosummary/astern.ledger.html.md#astern.ledger.plan) tell a re-split from growth
or from an older copy.

`usage` accumulates across incremental runs so the entry always says what the
session has cost this lens in total.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.ledger.plan(entry, `*`, lens, version, turns, incremental, kind='L')

Decide what a lens has to do for a session, given its ledger entry and its turns.

What the lens saw is checked against `turns` (the session’s current turn list): when
the turns up to `through_index` are not the ones recorded, the turn list changed
under the lens, so it starts over (`full`) instead of trusting shifted indexes. When
the last turn it saw has grown since (`ended_at` moved: it was read while live), that
turn is analyzed again: `incremental` from it, or `full` (a lens that is not
incremental re-reads the session each time its last turn grows). A later `ended_at`
after a new turn split, with no new turn, is not taken for growth: the split may
compute it another way.
Fewer turns than the lens saw, with the same turn split, is an older copy of the
transcript in the store (another home, a lagging mirror), not a change: `skip` for a
judged lens (`kind` `'L'`), so a lagging copy never pays a judge again.

A heuristic lens (`kind` `'H'`) costs nothing and must not keep findings that point
past the stored turns or were computed from another shape of them, so it re-runs
(`full`) on any shrink and whenever the turns were split by another
[`TURNS_VERSION`](_autosummary/astern.turns.html.md#astern.turns.TURNS_VERSION) than the one it saw. A judged lens is not re-run for
a new split alone (that would pay for every session at each bump); it is when the split
moved the turns it saw.

No turns (an empty `turns`) never replaces a judged lens’s result and never pays a
judge: `skip`. A heuristic lens never run on the session, run at another
`version`, or run on turns that are gone, costs nothing and may report on the
session itself: `full` (heuristic lenses run in `sync`, which re-reads a session
whose turns record is missing, so no turns there means none).

* **Return type:**
  [`Plan`](_autosummary/astern.ledger.html.md#astern.ledger.Plan)

### astern.ledger.source_changed(entry, fingerprint, `*`, turns_version=None)

Has the transcript file changed since the ledger last saw it, or were its turns
extracted in an older shape (`turns_version`, default the current
[`astern.turns.TURNS_VERSION`](_autosummary/astern.turns.html.md#astern.turns.TURNS_VERSION); an entry without one is version 1)?

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.ledger.turns_digest(turns)

A short fingerprint of the turn uuids, in order: what a lens saw, cheaply comparable.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/astern.lenses.html.md

# astern.lenses

### astern.lenses()

The registered lenses: name, kind (H = heuristic, L = LLM-judged), version, one line.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/astern.packages.html.md

# astern.packages

The package universe: which repositories exist, what they ship, and how a path maps to one.

A seam for lenses that need to say *which package* something touched (`astern.lenses.reach`).
[`Universe`](_autosummary/astern.packages.html.md#astern.packages.Universe) is plain data (package roots with their console scripts and importable
names, plus the skills, subagents and MCP servers each package serves); anything can build one.
[`discover_universe()`](_autosummary/astern.packages.html.md#astern.packages.discover_universe) is the default builder: git repositories under the projects
folder (`$PP`), the scripts of their `pyproject.toml` / `package.json`, and the skills
and agents linked from the Claude home. A lens takes `packages=` (a [`Universe`](_autosummary/astern.packages.html.md#astern.packages.Universe), or a
zero-argument callable returning one) and never reads a manifest itself.

Paths are compared after [`normalize()`](_autosummary/astern.packages.html.md#astern.packages.normalize), which rewrites every machine’s project root
(`/Users/<me>/Dropbox/py/proj`, `/root/py/proj`, `~/py/proj`) to `$PP`: a
transcript mirrored from another machine matches the same packages.

```pycon
>>> normalize('cd /Users/me/Dropbox/py/proj/t/astern && ls /root/py/proj/i/dol')
'cd $PP/t/astern && ls $PP/i/dol'
>>> u = Universe(packages={'t/astern': Package('astern', 't/astern')})
>>> u.package_of('$PP/t/astern/astern/turns.py'), u.package_of('/root/worktrees/t/astern-38/x.py')
('t/astern', 't/astern')
>>> u.package_of('$PP/t/other/x.py') is None
True
```

### Module Attributes

| [`SKIP_DIRS`](_autosummary/astern.packages.html.md#astern.packages.SKIP_DIRS)      | Folders never searched for repositories.                              |
|-----------------------------------------------------------------|-----------------------------------------------------------------------|
| [`MAX_ROOT_PARTS`](_autosummary/astern.packages.html.md#astern.packages.MAX_ROOT_PARTS) | Deepest package root, in path parts below `$PP` (`i/o/pkg` is three). |

### Functions

| [`default_universe`](_autosummary/astern.packages.html.md#astern.packages.default_universe)()                              | [`discover_universe()`](_autosummary/astern.packages.html.md#astern.packages.discover_universe) with the environment's folders, once per process.            |
|--------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------|
| [`discover_universe`](_autosummary/astern.packages.html.md#astern.packages.discover_universe)([pp, claude_home, max_depth]) | Build a [`Universe`](_autosummary/astern.packages.html.md#astern.packages.Universe) from the git repositories under `pp` (`$PP`) and a Claude home. |
| [`normalize`](_autosummary/astern.packages.html.md#astern.packages.normalize)(text)                                 | Rewrite every machine's projects folder to `$PP` (see the module docstring).                                                      |

### Classes

| [`Package`](_autosummary/astern.packages.html.md#astern.packages.Package)(name, root[, scripts, modules])   | One repository: `root` is relative to `$PP` (`t/astern`).                   |
|--------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------|
| [`Universe`](_autosummary/astern.packages.html.md#astern.packages.Universe)([packages, skills, agents, mcp]) | The packages, and which package serves each skill, subagent and MCP server. |

### astern.packages.MAX_ROOT_PARTS *= 4*

Deepest package root, in path parts below `$PP` (`i/o/pkg` is three).

### *class* astern.packages.Package(name, root, scripts=frozenset({}), modules=frozenset({}))

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One repository: `root` is relative to `$PP` (`t/astern`).

### astern.packages.SKIP_DIRS *= frozenset({'.venv', '_\_pycache_\_', '_agent_work', '_tmp', 'node_modules', 'venv'})*

Folders never searched for repositories.

### *class* astern.packages.Universe(packages=dict(), skills=dict(), agents=dict(), mcp=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The packages, and which package serves each skill, subagent and MCP server.

#### package_of(path)

The root of the package a path lies in (`$PP/...`, or a worktree), else `None`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### unique_map(attr)

`{name: root}` over every package for `scripts` or `modules`, ambiguous names dropped.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.packages.default_universe()

[`discover_universe()`](_autosummary/astern.packages.html.md#astern.packages.discover_universe) with the environment’s folders, once per process.

* **Return type:**
  [`Universe`](_autosummary/astern.packages.html.md#astern.packages.Universe)

### astern.packages.discover_universe(pp=None, `*`, claude_home=None, max_depth=3)

Build a [`Universe`](_autosummary/astern.packages.html.md#astern.packages.Universe) from the git repositories under `pp` (`$PP`) and a Claude home.

Skills and subagents come from each repository’s `skills/` and `.claude/skills/` and
`agents/`, and from the Claude home’s `skills/` and `agents/` entries, which are
usually links into a repository (their real path decides the owner).

* **Return type:**
  [`Universe`](_autosummary/astern.packages.html.md#astern.packages.Universe)

### astern.packages.normalize(text)

Rewrite every machine’s projects folder to `$PP` (see the module docstring).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/astern.propose.html.md

# astern.propose

`propose`: triage new `recurring` candidates and file them where they belong.

A candidate list nobody reads is the same as no list. For each of the top K `new`
candidates, one headless judge call (the `judge=` seam; default Sonnet) decides:

- `component_gap`  code to write once (a function, a CLI verb, a seam);
- `setup_gap`      a skill, rule, hook or routing document failed to fire or to route;
- `inferred_rule`  a behavioural rule nobody stated (goes to a human; never installed);
- `noise`          not a pattern worth acting on. Recorded on the candidate and
  : never judged again.

The judge is tool-less (see [`astern.judge`](_autosummary/astern.judge.html.md#module-astern.judge)): instead of letting it explore, this
module hands it what an explorer would have fetched — the evidence turns’ text, and the
open issues of the target repository that already mention the pattern.

**One pattern, one issue.** Fingerprints differ per file shape, so one underlying pattern
can arrive as several candidates. After judging, candidates of the same kind whose
judged title, need and proposal read alike *and* that hit the same sessions, with the same
signal, kind and owning repository ([`group_alike()`](_autosummary/astern.propose.html.md#astern.propose.group_alike): tf-idf cosine, or the
`embedder=` seam, at `merge_threshold`) become one group: one issue in the owner of
its highest-scoring member, listing the others; the others are marked `merged` (with
`merged_into` and the issue link) so a second run files nothing, and the group’s
detector specs are kept together in `detectors` so `effect` measures the whole
pattern. `merge_threshold` above 1 turns grouping off.

A candidate that only appears in a later run is checked against the candidates already
`filed` (their judged verdicts are **anchors**, compared pair by pair under the
same rule). One that joins an anchor’s group files nothing: it is marked `merged` into
the anchor, its detector joins the anchor’s `detectors`, and a comment on the existing
issue (the `comment=` seam) says so. The comment carries only counts, never evidence.

Filing is a separate step through `ge file-batch`: one batch per repository, label
`mined`, the candidate id as the idempotency key *and* as a hidden marker in the body
(so a lost map file cannot file a pattern twice). At most `max_issues` per run; the
remaining candidates stay `new` for the next run.

**Privacy.** Target repositories may be public. [`propose()`](_autosummary/astern.propose.html.md#astern.propose.propose) sends a public, an
unverifiable or an outside repository nothing: what is meant for one is filed in
`private_repo` instead, titled `[owner/repo] ...`, for a human to promote. A body
carries `astern show` pointers and the signature because it stays private
([`render_issue()`](_autosummary/astern.propose.html.md#astern.propose.render_issue) with `private=False` leaves them out), and every body passes
`openloops.egress.scrub` (home paths rewritten, credentials raise).

Seams (keyword arguments): `judge`, `file` (a callable `(repo, records) -> {key: url}`),
`visibility` (a callable `repo -> 'public'|'private'`), `owner_of` (a callable
`(kind, verdict, candidate) -> repo`), `open_issues` (a callable
`(repo, terms) -> [str]`), `comment` (a callable `(issue_url, body) -> None`).

```pycon
>>> classify_prompt_key = 'x'
>>> marker('rewrite-abc')
'<!-- astern-candidate:rewrite-abc -->'
```

### Module Attributes

| [`DFLT_PRIVATE_REPO`](_autosummary/astern.propose.html.md#astern.propose.DFLT_PRIVATE_REPO)    | private, titled `[owner/repo] ...`.                                                  |
|-----------------------------------------------------------------------|--------------------------------------------------------------------------------------|
| [`DFLT_OWNERS`](_autosummary/astern.propose.html.md#astern.propose.DFLT_OWNERS)          | Only these owners' repositories receive a direct issue; anything else is redirected. |
| [`DFLT_MERGE_THRESHOLD`](_autosummary/astern.propose.html.md#astern.propose.DFLT_MERGE_THRESHOLD) | Cosine (tf-idf) of the judged texts above which two candidates may be one pattern... |
| [`DFLT_MERGE_OVERLAP`](_autosummary/astern.propose.html.md#astern.propose.DFLT_MERGE_OVERLAP)   | ...when also at least this share of the smaller one's sessions is shared...          |
| [`DFLT_MAX_GROUP`](_autosummary/astern.propose.html.md#astern.propose.DFLT_MAX_GROUP)       | ...and a group never holds more than this many candidates.                           |

### Functions

| `build_prompt`(cand, snippets, related)                                                             |                                                                                                                                                                           |
|-----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`default_comment`](_autosummary/astern.propose.html.md#astern.propose.default_comment)(issue_url, body)                   | Comment on an existing issue with `gh`; raises when it fails.                                                                                                             |
| `default_open_issues`(repo, terms)                                                                  |                                                                                                                                                                           |
| `default_open_mined`(repo)                                                                          |                                                                                                                                                                           |
| [`default_owner_of`](_autosummary/astern.propose.html.md#astern.propose.default_owner_of)(store, \*[, setup_repo])          | Setup gaps and inferred rules → `setup_repo`; component gaps → the named package's checkout's remote, else the repo of the evidence sessions' dominant working directory. |
| [`default_visibility`](_autosummary/astern.propose.html.md#astern.propose.default_visibility)(repo)                           | `'private'` only when GitHub says so; anything else (including failure) is public.                                                                                        |
| [`ge_file`](_autosummary/astern.propose.html.md#astern.propose.ge_file)(repo, records, \*, map_dir)                | File with `ge file-batch` (idempotent through its map file); return `{key: url}`.                                                                                         |
| [`group_alike`](_autosummary/astern.propose.html.md#astern.propose.group_alike)(items, \*[, threshold, ...])           | Group judged `(candidate, verdict)` pairs that describe one pattern.                                                                                                      |
| `marker`(candidate_id)                                                                              |                                                                                                                                                                           |
| [`propose`](_autosummary/astern.propose.html.md#astern.propose.propose)(\*[, top_k, max_issues, model, ...])       | Judge the top `top_k` new candidates seen in at least `min_sessions` sessions; file at most `max_issues` issues.                                                          |
| [`render_anchor_comment`](_autosummary/astern.propose.html.md#astern.propose.render_anchor_comment)(anchor, joined)              | The comment for an issue already filed: counts only, plus a marker per candidate.                                                                                         |
| [`render_issue`](_autosummary/astern.propose.html.md#astern.propose.render_issue)(cand, verdict, \*, private[, merged]) | The record `ge file-batch` takes: key, title, body, labels.                                                                                                               |

### astern.propose.DFLT_MAX_GROUP *= 6*

…and a group never holds more than this many candidates.

### astern.propose.DFLT_MERGE_OVERLAP *= 0.5*

…when also at least this share of the smaller one’s sessions is shared…

### astern.propose.DFLT_MERGE_THRESHOLD *= 0.3*

Cosine (tf-idf) of the judged texts above which two candidates may be one pattern…

### astern.propose.DFLT_OWNERS *= ('thorwhalen', 'reeleehq', 'i2mint', 'addaix', 'Trufflepig-Travel')*

Only these owners’ repositories receive a direct issue; anything else is redirected.

### astern.propose.DFLT_PRIVATE_REPO *= 'thorwhalen/_private-issues'*

private, titled `[owner/repo] ...`.

* **Type:**
  Where a finding about a public or foreign repository goes instead

### astern.propose.default_comment(issue_url, body)

Comment on an existing issue with `gh`; raises when it fails.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.propose.default_owner_of(store, `*`, setup_repo='thorwhalen/my_skills')

Setup gaps and inferred rules → `setup_repo`; component gaps → the named package’s
checkout’s remote, else the repo of the evidence sessions’ dominant working directory.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.propose.default_visibility(repo)

`'private'` only when GitHub says so; anything else (including failure) is public.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.propose.ge_file(repo, records, `*`, map_dir)

File with `ge file-batch` (idempotent through its map file); return `{key: url}`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.propose.group_alike(items, \*, threshold=0.3, min_overlap=0.5, max_group=6, embedder=None, key=<function <lambda>>)

Group judged `(candidate, verdict)` pairs that describe one pattern.

Wording alone cannot tell “a safe edit helper for files” from “a safe edit helper
for git commits” (the same words) nor the same pattern in two file shapes (other
words), so two candidates merge only when **all** of these hold: the same `kind`,
the same detector `signal` and the same `key(cand, verdict)` (the caller passes
the owning repository), their sessions overlap by `min_overlap` of the smaller
set (the same sessions doing it two ways), and the judge’s title, need and proposal
are alike (cosine at `threshold`; `embedder` swaps tf-idf for embeddings, whose
scale is higher). A candidate joins a group only if it is similar to **every**
member (no chaining), and groups hold at most `max_group`. Each group is ordered by
score, highest first (its first member files); groups keep the order of their best.

```pycon
>>> v = lambda t: {'kind': 'component_gap', 'title': t, 'proposal': t}
>>> c = lambda i, s, ses: {'id': i, 'score': s, 'signal': 'rewrite', 'sessions': ses}
>>> g = group_alike([(c('a', 5, ['s1', 's2']), v('Add a safe file edit helper')),
...                  (c('b', 9, ['s2', 's3']), v('Add a safe file edit helper command')),
...                  (c('c', 1, ['s9']), v('Add a safe file edit helper tool'))])
>>> [[x[0]['id'] for x in grp] for grp in g]
[['b', 'a'], ['c']]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]]]

### astern.propose.propose(\*, top_k=10, max_issues=5, model='sonnet', dry_run=False, setup_repo='thorwhalen/my_skills', private_repo='thorwhalen/_private-issues', owners=('thorwhalen', 'reeleehq', 'i2mint', 'addaix', 'Trufflepig-Travel'), min_sessions=5, per_repo=3, open_mined_limit=10, store=None, judge=None, file=None, visibility=<function default_visibility>, owner_of=None, open_issues=<function default_open_issues>, open_mined=None, merge_threshold=0.3, merge_overlap=0.5, max_group=6, embedder=None, comment=<function default_comment>)

Judge the top `top_k` new candidates seen in at least `min_sessions` sessions;
file at most `max_issues` issues.

All `top_k` are judged before anything is filed, because candidates the judge
describes alike are filed as one issue (see the module docstring).

Backpressure instead of a bare cap: a candidate needs `min_sessions`; at most
`per_repo` issues per repository per run; no filing into a repository already
holding `open_mined_limit` open `mined` issues. A repository that is public, or
owned outside `owners`, receives nothing: the issue goes to `private_repo`
titled `[owner/repo] ...` with the full evidence, for a human to promote.

`dry_run` judges and writes the records but files nothing and marks nothing filed
(noise verdicts are still recorded: they cost tokens and are not worth buying twice).

A candidate whose issue exists already (its marker is in the body) is not filed again:
it becomes `filed`, linked to that issue, and stops taking one of the `top_k`.

A new candidate judged alike to one already `filed` is not filed: it is merged into
that one and `comment(issue_url, body)` is called (`anchored` in the result).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.propose.render_anchor_comment(anchor, joined)

The comment for an issue already filed: counts only, plus a marker per candidate.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.propose.render_issue(cand, verdict, `*`, private, merged=None)

The record `ge file-batch` takes: key, title, body, labels. Scrubbed.

`merged`: the other candidates of the group this issue stands for. Each gets a
hidden marker (so a lost map file cannot file it again) and one evidence line.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/astern.provenance.html.md

# astern.provenance

From a line of code back to the session turn that wrote it.

The chain, and why each link is needed:

1. **git** — `git blame -L` names the *last* commit to touch the line, which after
   a CI `ruff format` pass is a bot; `git log -S` names the commit that
   *introduced* the text. Both are reported, because when they differ the second is
   almost always the one you wanted.
2. **the trailer** — a `Claude-Session: https://claude.ai/code/session_<id>` line in
   the commit message. That `<id>` is the *claude.ai* session id, which is **not**
   the local transcript’s `sessionId`: the transcript carries a `bridge-session`
   record (`{"sessionId": <uuid>, "bridgeSessionId": "cse_<id>"}`) that joins the
   two, and [`astern.turns.session_meta()`](_autosummary/astern.turns.html.md#astern.turns.session_meta) keeps it as `bridge_session_id`.
3. **the store** — the session’s turns *and its subagents’* turns are searched for the
   `Edit` / `Write` / `Bash` call whose `input_text` contains the line. The
   subagent half is not optional: an agent that delegates writes the code from the
   subagent transcript, and the parent’s turns never contain the line.

With no trailer (older work, another machine) step 2 has nothing to say, so step 3
runs over every session whose `cwd` is inside the repo, narrowed to a date window
around the commit.

```pycon
>>> normalize('  return  sum(x)   ')
'return sum(x)'
>>> loose("f('a', 12)")
"f('a', 0)"
>>> session_id_from_trailer('feat: x\n\nClaude-Session: https://claude.ai/code/session_01ABC')
'01ABC'
```

### Module Attributes

| [`WRITE_TOOLS`](_autosummary/astern.provenance.html.md#astern.provenance.WRITE_TOOLS)          | The tools whose `input_text` can carry a line of source, best first.                   |
|-----------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`PROMPT_CHARS`](_autosummary/astern.provenance.html.md#astern.provenance.PROMPT_CHARS)         | How much of the turn's prose to carry back, per the answer's contract.                 |
| [`MIN_NEEDLE_CHARS`](_autosummary/astern.provenance.html.md#astern.provenance.MIN_NEEDLE_CHARS)     | A line shorter than this matches too much to be evidence of anything.                  |
| [`MIN_PATH_CHARS`](_autosummary/astern.provenance.html.md#astern.provenance.MIN_PATH_CHARS)       | The same floor for a *path* needle, which is specific at a length a line is not.       |
| [`MIN_SUBJECT_CHARS`](_autosummary/astern.provenance.html.md#astern.provenance.MIN_SUBJECT_CHARS)    | A commit subject shorter than this is shared by too many commits.                      |
| [`COMMIT_SLACK_MINUTES`](_autosummary/astern.provenance.html.md#astern.provenance.COMMIT_SLACK_MINUTES) | A commit is dated within its session's records, give or take a clock.                  |
| [`AFTER_COMMIT`](_autosummary/astern.provenance.html.md#astern.provenance.AFTER_COMMIT)         | A line is written before its commit, give or take a day (an author date can be older). |
| [`MIN_LOOSE_LETTERS`](_autosummary/astern.provenance.html.md#astern.provenance.MIN_LOOSE_LETTERS)    | How many letters a line needs for its digits to be safely ignored.                     |

### Functions

| [`blame_commit`](_autosummary/astern.provenance.html.md#astern.provenance.blame_commit)(repo, rel_path, line)                 | The sha of the commit that last touched `line` (`''` when blame fails).                                                                                                                          |
|-----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`bridge_key`](_autosummary/astern.provenance.html.md#astern.provenance.bridge_key)(raw)                                    | The comparable half of a bridge id: `cse_01AB` and `session_01AB` agree.                                                                                                                         |
| [`changed_files`](_autosummary/astern.provenance.html.md#astern.provenance.changed_files)(repo, sha)                           | The paths one commit touched.                                                                                                                                                                    |
| [`commit_record`](_autosummary/astern.provenance.html.md#astern.provenance.commit_record)(repo, sha)                           | One commit as `{sha, short_sha, subject, author, date, session_id}`.                                                                                                                             |
| [`committed_by`](_autosummary/astern.provenance.html.md#astern.provenance.committed_by)(store, commit, session_ids)           | Shell calls that carry a commit's subject: who typed the commit, or its PR title.                                                                                                                |
| [`entire_available`](_autosummary/astern.provenance.html.md#astern.provenance.entire_available)(repo)                             | Is the `entire` binary on PATH *and* enabled in this repo?                                                                                                                                       |
| [`entire_why`](_autosummary/astern.provenance.html.md#astern.provenance.entire_why)(repo, rel_path, line, \*[, timeout])    | `entire why <file>:<line> --json`, verbatim; `None` when unavailable.                                                                                                                            |
| [`introducing_commit`](_autosummary/astern.provenance.html.md#astern.provenance.introducing_commit)(repo, rel_path, text)           | The oldest commit whose diff changed the count of `text` in `rel_path`.                                                                                                                          |
| [`iter_hits`](_autosummary/astern.provenance.html.md#astern.provenance.iter_hits)(store, session_ids, text, \*[, ...])     | Every tool call in those sessions whose input text contains `text`.                                                                                                                              |
| [`line_text`](_autosummary/astern.provenance.html.md#astern.provenance.line_text)(repo, rel_path, line)                    | Line `line` of the working-tree file (1-based), or `''`.                                                                                                                                         |
| [`loose`](_autosummary/astern.provenance.html.md#astern.provenance.loose)(text)                                        | [`normalize()`](_autosummary/astern.provenance.html.md#astern.provenance.normalize), then flatten quote style and every integer literal.                                                                                |
| [`n_calls`](_autosummary/astern.provenance.html.md#astern.provenance.n_calls)(hits)                                      | How many tool calls the hits come from, at least: a call that matches several of the lines, or of the files, asked about is a hit for each, and two edits of one file in one turn look the same. |
| [`normalize`](_autosummary/astern.provenance.html.md#astern.provenance.normalize)(text)                                    | Collapse every run of whitespace, so indentation and reflow stop mattering.                                                                                                                      |
| [`rank_hits`](_autosummary/astern.provenance.html.md#astern.provenance.rank_hits)(hits)                                    | Best evidence first: an exact match, from a writing tool, earliest in time.                                                                                                                      |
| [`redact`](_autosummary/astern.provenance.html.md#astern.provenance.redact)(result, \*[, forms])                        | `why`'s answer without the text, the subjects, the prompts or the prose.                                                                                                                         |
| [`repo_root`](_autosummary/astern.provenance.html.md#astern.provenance.repo_root)(path)                                    | The work tree containing `path` (a file or a directory), or `None`.                                                                                                                              |
| [`session_id_from_trailer`](_autosummary/astern.provenance.html.md#astern.provenance.session_id_from_trailer)(message)                   | The claude.ai session id in a commit message's `Claude-Session:` trailer.                                                                                                                        |
| [`sessions_for_bridge`](_autosummary/astern.provenance.html.md#astern.provenance.sessions_for_bridge)(store, bridge_id)              | Local session ids whose `bridge_session_id` is the trailer's claude.ai id.                                                                                                                       |
| [`sessions_in_repo`](_autosummary/astern.provenance.html.md#astern.provenance.sessions_in_repo)(store, repo, \*[, around, ...])   | Session ids whose `cwd` is inside `repo`, optionally near a commit date: those open at any time from `window_days` before it to a day after it, however long they went on.                       |
| [`sessions_open_at`](_autosummary/astern.provenance.html.md#astern.provenance.sessions_open_at)(store, when, \*[, slack_minutes]) | Sessions of any folder whose first and last records surround `when`.                                                                                                                             |
| [`store_span`](_autosummary/astern.provenance.html.md#astern.provenance.store_span)(store)                                  | When the store's first session started and its last one ended (ISO, or `None`).                                                                                                                  |
| [`with_subagents`](_autosummary/astern.provenance.html.md#astern.provenance.with_subagents)(store, session_ids)                 | `session_ids` plus every stored transcript nested under one of them.                                                                                                                             |
| [`written_by_then`](_autosummary/astern.provenance.html.md#astern.provenance.written_by_then)(hits, when)                        | The hits that can have written a commit of `when`: not those of a later turn, which a session that went on after it holds too.                                                                   |

### astern.provenance.AFTER_COMMIT *= datetime.timedelta(days=1)*

A line is written before its commit, give or take a day (an author date can be older).

### astern.provenance.COMMIT_SLACK_MINUTES *= 10.0*

A commit is dated within its session’s records, give or take a clock.

### astern.provenance.MIN_LOOSE_LETTERS *= 5*

How many letters a line needs for its digits to be safely ignored.

### astern.provenance.MIN_NEEDLE_CHARS *= 8*

A line shorter than this matches too much to be evidence of anything.

### astern.provenance.MIN_PATH_CHARS *= 4*

The same floor for a *path* needle, which is specific at a length a line is not.

### astern.provenance.MIN_SUBJECT_CHARS *= 16*

A commit subject shorter than this is shared by too many commits.

### astern.provenance.PROMPT_CHARS *= 300*

How much of the turn’s prose to carry back, per the answer’s contract.

### astern.provenance.WRITE_TOOLS *= ('Write', 'Edit', 'MultiEdit', 'NotebookEdit')*

The tools whose `input_text` can carry a line of source, best first. A `Write`
or `Edit` *is* the line; a `Bash` heredoc merely might be, so it ranks lower.

### astern.provenance.blame_commit(repo, rel_path, line)

The sha of the commit that last touched `line` (`''` when blame fails).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.provenance.bridge_key(raw)

The comparable half of a bridge id: `cse_01AB` and `session_01AB` agree.

The transcript’s `bridge-session` record prefixes the id `cse_`; the commit
trailer’s URL prefixes the same id `session_`. Only the tail is the identity.

```pycon
>>> bridge_key('cse_01AB'), bridge_key('session_01AB'), bridge_key('01AB')
('01AB', '01AB', '01AB')
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.provenance.changed_files(repo, sha)

The paths one commit touched.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.provenance.commit_record(repo, sha)

One commit as `{sha, short_sha, subject, author, date, session_id}`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.provenance.committed_by(store, commit, session_ids)

Shell calls that carry a commit’s subject: who typed the commit, or its PR title.

The way to a session when the message holds no trailer (a public repository may strip
it on purpose). GitHub’s \`\` (#12)\`\` suffix is dropped first, since a squash merge adds
it after the session wrote the title. A short subject proves nothing and finds none.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.provenance.entire_available(repo)

Is the `entire` binary on PATH *and* enabled in this repo?

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.provenance.entire_why(repo, rel_path, line, `*`, timeout=60.0)

`entire why <file>:<line> --json`, verbatim; `None` when unavailable.

Generation-time provenance, and therefore the better answer when it exists —
Entire recorded the checkpoint as the line was written. It only speaks for work
done after the repo was enabled, which is why astern’s own chain runs regardless.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### astern.provenance.introducing_commit(repo, rel_path, text)

The oldest commit whose diff changed the count of `text` in `rel_path`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.provenance.iter_hits(store, session_ids, text, `*`, fields=('input_text',), min_chars=8, keep_input=False)

Every tool call in those sessions whose input text contains `text`.

Two passes over each candidate: the whitespace-normalized line (`match='exact'`)
and then [`loose()`](_autosummary/astern.provenance.html.md#astern.provenance.loose) (`match='loose'`), so a reformatted or renumbered line is
still found, and the answer says which pass found it.

`fields` says which part of the recorded tool call to search. `input_text` is
the body a `Write` wrote or an `Edit` inserted, and is what a *line* is found
in; `digest` is the call’s short label (a path, a command), and is what a *file*
is found in — a `Write`’s body never contains its own path.

`min_chars` is the floor below which a needle matches too much to be evidence.
It is lower for a path than for a line: `mod.py` is short but still specific,
where a six-character *line* is not.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.provenance.line_text(repo, rel_path, line)

Line `line` of the working-tree file (1-based), or `''`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.provenance.loose(text)

[`normalize()`](_autosummary/astern.provenance.html.md#astern.provenance.normalize), then flatten quote style and every integer literal.

A formatter rewrites `'x'` to `"x"` and a refactor renumbers a constant
without either being a different line; this is the second pass that still finds it.

```pycon
>>> loose('assert n == 42, "boom"')
"assert n == 0, 'boom'"
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.provenance.n_calls(hits)

How many tool calls the hits come from, at least: a call that matches several of the
lines, or of the files, asked about is a hit for each, and two edits of one file in one
turn look the same.

```pycon
>>> hit = {"session_id": "s", "turn_index": 3, "tool": "Edit", "digest": "mod.py"}
>>> n_calls([hit, hit, {**hit, "turn_index": 4}])
2
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### astern.provenance.normalize(text)

Collapse every run of whitespace, so indentation and reflow stop mattering.

```pycon
>>> normalize('a\t b\n  c ')
'a b c'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.provenance.rank_hits(hits)

Best evidence first: an exact match, from a writing tool, earliest in time.

Earliest wins because the question is *who wrote this line*, and a later turn
that merely re-wrote the same file is the answer to a different question.

```pycon
>>> a = {'match': 'loose', 'tool': 'Write', 'timestamp': '2026-01-01'}
>>> b = {'match': 'exact', 'tool': 'Bash', 'timestamp': '2026-01-02'}
>>> c = {'match': 'exact', 'tool': 'Write', 'timestamp': '2026-01-03'}
>>> [h['tool'] for h in rank_hits([a, b, c])]
['Write', 'Bash', 'Write']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.provenance.redact(result, `*`, forms=())

`why`’s answer without the text, the subjects, the prompts or the prose.

Lengths stand in for them, and each of `forms` (the text’s lines) is blanked
wherever else it occurs, a path or a note included. For tracing something that must
not be repeated, a secret or personal data, into a terminal, a transcript or an
issue. Ids, dates and paths stay: a file *named* after part of the text still shows.

```pycon
>>> redact({'text': 'abc', 'hits': [{'tool': 'Bash', 'digest': 'xy'}], 'entire': {}})
{'text': '<3 chars>', 'hits': [{'tool': 'Bash', 'digest': '<2 chars>'}], 'entire': None}
>>> redact({'notes': ['see tok_12345']}, forms=['tok_12345'])
{'notes': ['see <text>'], 'entire': None}
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.provenance.repo_root(path)

The work tree containing `path` (a file or a directory), or `None`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.provenance.session_id_from_trailer(message)

The claude.ai session id in a commit message’s `Claude-Session:` trailer.

Accepts the URL form and a bare `session_<id>`; returns the id without prefix.

```pycon
>>> session_id_from_trailer('no trailer here') is None
True
>>> session_id_from_trailer('x\n\nClaude-Session: session_01Z9')
'01Z9'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.provenance.sessions_for_bridge(store, bridge_id)

Local session ids whose `bridge_session_id` is the trailer’s claude.ai id.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.provenance.sessions_in_repo(store, repo, `*`, around=None, window_days=14.0)

Session ids whose `cwd` is inside `repo`, optionally near a commit date: those
open at any time from `window_days` before it to a day after it, however long they went on.

A worktree session’s `cwd` is still under the repo root, so this keeps them;
a session that edited the repo from somewhere else is what the date window and
the whole-store scan are for.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.provenance.sessions_open_at(store, when, `*`, slack_minutes=10.0)

Sessions of any folder whose first and last records surround `when`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.provenance.store_span(store)

When the store’s first session started and its last one ended (ISO, or `None`).

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)]

### astern.provenance.with_subagents(store, session_ids)

`session_ids` plus every stored transcript nested under one of them.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.provenance.written_by_then(hits, when)

The hits that can have written a commit of `when`: not those of a later turn, which
a session that went on after it holds too. One without a time stays.

```pycon
>>> when = _iso("2026-11-10T10:00:00Z")
>>> hits = [{"timestamp": t} for t in ("2026-11-09T10:00:00Z", "2026-12-19T10:00:00Z", "")]
>>> [h["timestamp"] for h in written_by_then(hits, when)]
['2026-11-09T10:00:00Z', '']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]


# _autosummary/astern.recall.html.md

# astern.recall

Recall: what did past sessions already think, try and decide about X?

astern is the **record source**; `ir` owns indexing and search; the multi-hop
loop belongs to `raglab`. This module is that seam, and nothing more: it
renders the store into JSON-able records ([`records()`](_autosummary/astern.recall.html.md#astern.recall.records)), registers them with
`ir` as named corpora and builds them ([`index()`](_autosummary/astern.recall.html.md#astern.recall.index)), and asks `ir` to
search them ([`recall()`](_autosummary/astern.recall.html.md#astern.recall.recall)).

Four grains, deliberately separate corpora rather than one mixed pile:

- `session_synopses` — one record per session, from the `synopsis` lens’s
  findings: goal, problems and their solutions, decisions, corrections, rendered
  as short prose. Small, LLM-distilled, and the best hit for *what was decided*.
- `session_turns` — one record per turn (prompt + the assistant’s closing
  text) of a top-level session (`kind == "session"`). Free, fine-grained, and
  the best hit for *what was actually tried*; this is the shape `ir`’s
  `ir.ClaudeTurn` strategy already indexes.
- `subagent_turns` — the same shape as `session_turns`, but for the
  transcripts a session delegates to (`kind in ("subagent", "workflow")`).
  A subagent’s “user prompt” is the *parent’s* task instruction, not a human
  asking a question, so unfiltered it duplicates the parent’s own content and
  drowns it out — indexing it as a **separate** corpus keeps that duplication
  from ever reaching `session_turns` while still making it searchable on
  purpose. It answers *what did an agent do*, which is a different question
  from *what did we decide*; [`recall()`](_autosummary/astern.recall.html.md#astern.recall.recall) therefore excludes it by default
  and includes it only when asked (`grains` names it, or
  `include_subagents=True`).
- `episodes` — one record per run of consecutive turns on one topic, as the
  `episodes` lens cuts a top-level session (on compactions, away summaries, time
  gaps and file-set changes): the prompts, the closing answer and any recap. The
  natural unit for *the thinking around X*. Searched by default since astern#55,
  beside the other two.

`ir` (and its `ef` / `vd` dependencies) is an optional extra:
`pip install "astern[recall]"`. Every import of it is lazy and inside
`_ir()`, so `import astern` stays as light as it was.

```pycon
>>> from astern.store import MemoryStore
>>> store = MemoryStore()
>>> store.sessions['s1'] = {'session_id': 's1', 'title': 'Fix CI', 'project': 'astern'}
>>> store.turns['s1'] = [{'index': 0, 'uuid': 'u0', 'user_prompt': 'why is CI red?',
...                       'assistant_summary': 'a stale lockfile', 'tools': []}]
>>> [r['id'] for r in records('session_turns', store=store)]
['s1:u0']
```

### Module Attributes

| [`GRAINS`](_autosummary/astern.recall.html.md#astern.recall.GRAINS)                 | The grains astern indexes, and the ir corpus name each becomes.                                                                                                                                                                                                        |
|-------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`SESSION_KINDS`](_autosummary/astern.recall.html.md#astern.recall.SESSION_KINDS)          | A session's own `kind` field (see `astern.sources.KINDS`) selects which grain its turns feed.                                                                                                                                                                          |
| [`DFLT_RECALL_GRAINS`](_autosummary/astern.recall.html.md#astern.recall.DFLT_RECALL_GRAINS)     | The grains [`recall()`](_autosummary/astern.recall.html.md#astern.recall.recall) searches when `grains="all"` (the default) and `include_subagents` is not set — the ones that answer "what was decided" / "what was actually tried" by *this* session.                            |
| [`EPISODE_TEXT_CHARS`](_autosummary/astern.recall.html.md#astern.recall.EPISODE_TEXT_CHARS)     | the recap first (the best summary there is), then the prompts, then the closing answer.                                                                                                                                                                                |
| [`DFLT_EMBEDDER`](_autosummary/astern.recall.html.md#astern.recall.DFLT_EMBEDDER)          | The embedder every astern corpus is built with unless told otherwise.                                                                                                                                                                                                  |
| [`DFLT_MODE`](_autosummary/astern.recall.html.md#astern.recall.DFLT_MODE)              | dense + BM25, fused.                                                                                                                                                                                                                                                   |
| [`SNIPPET_CHARS`](_autosummary/astern.recall.html.md#astern.recall.SNIPPET_CHARS)          | How much of a hit's text a recall result carries.                                                                                                                                                                                                                      |
| [`DEDUP_OVERFETCH`](_autosummary/astern.recall.html.md#astern.recall.DEDUP_OVERFETCH)        | How many times k hits [`recall()`](_autosummary/astern.recall.html.md#astern.recall.recall) first asks `ir` for when it keeps one hit per session (`dedup`).                                                                                                                       |
| [`ALSO_MAX`](_autosummary/astern.recall.html.md#astern.recall.ALSO_MAX)               | At most this many other matching grains are listed on a hit as `also`.                                                                                                                                                                                                 |
| [`METADATA_KEYS`](_autosummary/astern.recall.html.md#astern.recall.METADATA_KEYS)          | Record fields lifted into ir's hard-filter metadata, per grain.                                                                                                                                                                                                        |
| [`DFLT_TURN_VECTOR_KINDS`](_autosummary/astern.recall.html.md#astern.recall.DFLT_TURN_VECTOR_KINDS) | the prompt only, measured on a real store (astern#54): the assistant's summary adds a vector to continuation turns, which then read as a new topic about half the time                                                                                                 |
| [`DFLT_TOPIC_DISTANCE`](_autosummary/astern.recall.html.md#astern.recall.DFLT_TOPIC_DISTANCE)    | the cosine distance between two prompts over which the episodes lens starts a new topic; measured on 150 sessions (1332 turns, 80 cuts by the other rules), vectors carried over continuation turns: 14 more cuts, of which 9 were real changes of subject (astern#54) |
| [`CORPUS_SPECS`](_autosummary/astern.recall.html.md#astern.recall.CORPUS_SPECS)           | grain -> the registry entry `ir` persists for it.                                                                                                                                                                                                                      |
| [`REGISTRY_SETTINGS`](_autosummary/astern.recall.html.md#astern.recall.REGISTRY_SETTINGS)      | What an ir registry entry holds beside its spec, set on this machine (`ir` settings).                                                                                                                                                                                  |

### Functions

| [`episode_records`](_autosummary/astern.recall.html.md#astern.recall.episode_records)()                            | Every episode record of the top-level sessions in the default store — `ir`'s fetcher.                                                                                                                        |
|-----------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`episode_text`](_autosummary/astern.recall.html.md#astern.recall.episode_text)(evidence, \*[, max_chars, ...]) | The prose an episode finding becomes: its recap, prompts and closing answer.                                                                                                                                 |
| [`index`](_autosummary/astern.recall.html.md#astern.recall.index)([grain, store, embedder, refresh])     | Register the astern corpora with `ir` and build them.                                                                                                                                                        |
| [`recall`](_autosummary/astern.recall.html.md#astern.recall.recall)(query, \*[, grains, project, ...])    | What past sessions already thought about `query` — `ir` federated over the grains.                                                                                                                           |
| [`records`](_autosummary/astern.recall.html.md#astern.recall.records)(grain, \*[, store, project, ...])    | Yield the JSON-able records of one `grain`, in the shape `ir` indexes.                                                                                                                                       |
| [`subagent_turn_records`](_autosummary/astern.recall.html.md#astern.recall.subagent_turn_records)()                      | Every subagent/workflow turn record in the default store — `ir`'s fetcher.                                                                                                                                   |
| [`synopsis_records`](_autosummary/astern.recall.html.md#astern.recall.synopsis_records)()                           | Every session-synopsis record in the default store — `ir`'s fetcher.                                                                                                                                         |
| [`synopsis_text`](_autosummary/astern.recall.html.md#astern.recall.synopsis_text)(evidence)                      | The prose a synopsis finding becomes: goal, outcome, problems, decisions.                                                                                                                                    |
| [`topic_split`](_autosummary/astern.recall.html.md#astern.recall.topic_split)(sid, turns, \*[, max_distance])  | A `split_on` for the episodes lens (`ctx["split_on"]`) that cuts where two prompts of a session are further apart than `max_distance`, with [`turn_vectors()`](_autosummary/astern.recall.html.md#astern.recall.turn_vectors). |
| [`turn_records`](_autosummary/astern.recall.html.md#astern.recall.turn_records)()                               | Every top-level-session turn record in the default store — `ir`'s fetcher.                                                                                                                                   |
| [`turn_vectors`](_autosummary/astern.recall.html.md#astern.recall.turn_vectors)(sid, turns, \*[, kinds, ...])   | Each turn's vector, from recall's `session_turns` corpus: the mean of its surfaces of `kinds`, keyed as `astern.lenses.episodes.turn_key()` keys it.                                                         |

### astern.recall.ALSO_MAX *= 5*

At most this many other matching grains are listed on a hit as `also`.

### astern.recall.CORPUS_SPECS *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]]* *= {'episodes': {'fetcher': 'astern.recall:episode_records', 'kind': 'records', 'metadata_keys': ['session_id', 'title', 'project', 'cwd', 'started_at', 'ended_at', 'timestamp', 'turn_index', 'start_index', 'n_turns', 'starts_on', 'files', 'pointer'], 'strategy': {'name': 'Chunked', 'params': {'text_key': 'text'}}}, 'session_synopses': {'fetcher': 'astern.recall:synopsis_records', 'kind': 'records', 'metadata_keys': ['session_id', 'title', 'project', 'cwd', 'started_at', 'ended_at', 'timestamp', 'outcome', 'prs', 'n_turns'], 'strategy': {'name': 'Chunked', 'params': {'text_key': 'text'}}}, 'session_turns': {'fetcher': 'astern.recall:turn_records', 'kind': 'records', 'metadata_keys': ['turn_index', 'pointer', 'n_errors', 'n_tool_calls', 'tools', 'files', 'title'], 'strategy': {'name': 'ClaudeTurn', 'params': {'include_full': False}}}, 'subagent_turns': {'fetcher': 'astern.recall:subagent_turn_records', 'kind': 'records', 'metadata_keys': ['turn_index', 'pointer', 'n_errors', 'n_tool_calls', 'tools', 'files', 'title', 'kind', 'parent_id', 'parent_title', 'parent_project'], 'strategy': {'name': 'ClaudeTurn', 'params': {'include_full': False}}}}*

grain -> the registry entry `ir` persists for it. The fetchers are named,
never passed: an entry that held a callable could not be written to disk.

### astern.recall.DEDUP_OVERFETCH *= 3*

How many times k hits [`recall()`](_autosummary/astern.recall.html.md#astern.recall.recall) first asks `ir` for when it keeps one hit per
session (`dedup`). One session can fill many slots (every matching turn is a hit), so
when that yields fewer than k sessions the ask doubles, up to `DEDUP_MAX_FETCH` hits.

### astern.recall.DFLT_EMBEDDER *= 'default'*

The embedder every astern corpus is built with unless told otherwise.
`ir`’s local `all-MiniLM-L6-v2` — offline after a one-time model
download, **no API key, no per-query cost**. `embedder="light"` selects
ir’s numpy-only hashing embedder instead: zero download (what the tests use),
at the price of dense scores that carry almost no semantics — with `light`
prefer `mode="lexical"`.

### astern.recall.DFLT_MODE *= 'hybrid'*

dense + BM25, fused. Session prose is
long-form, but the queries that matter carry identifiers (“json schema
retries”, “ledger”), which is exactly where the lexical leg earns its keep.

* **Type:**
  Retrieval mode for [`recall()`](_autosummary/astern.recall.html.md#astern.recall.recall)

### astern.recall.DFLT_RECALL_GRAINS *= ('session_synopses', 'session_turns', 'episodes')*

The grains [`recall()`](_autosummary/astern.recall.html.md#astern.recall.recall) searches when `grains="all"` (the default) and
`include_subagents` is not set — the ones that answer “what was decided” /
“what was actually tried” by *this* session. `episodes` joined after a
comparison on real questions (astern#55). The grains are fused rank by rank, ties
broken in this tuple’s order (so the order is part of the contract): when each grain
has at least k/3 hits, `episodes` holds every third slot (the 3rd and 6th at the
default k=8), and a grain that runs dry gives its slots to the others. Over 8
hand-judged questions the episode hits answered the question about as often as the
hits they displaced, slightly more (4 against 3 at k=8, 3 against 2 at k=5), often
naming the event where the other grains name only the session; the cost is that one
session could fill several slots, which `recall` now collapses to one hit (astern#74).
`subagent_turns` joins only when named explicitly or `include_subagents=True`.

### astern.recall.DFLT_TOPIC_DISTANCE *= 0.7*

the cosine distance between two prompts over which the episodes lens starts a new topic;
measured on 150 sessions (1332 turns, 80 cuts by the other rules), vectors carried over
continuation turns: 14 more cuts, of which 9 were real changes of subject (astern#54)

### astern.recall.DFLT_TURN_VECTOR_KINDS *= ('user_prompt',)*

the prompt
only, measured on a real store (astern#54): the assistant’s summary adds a vector to
continuation turns, which then read as a new topic about half the time

* **Type:**
  the surfaces of a `session_turns` record whose vectors stand for its turn

### astern.recall.EPISODE_TEXT_CHARS *= 4000*

the recap
first (the best summary there is), then the prompts, then the closing answer.

* **Type:**
  How much of an episode’s text a record carries, and of each part of it

### astern.recall.GRAINS *= ('session_synopses', 'session_turns', 'subagent_turns', 'episodes')*

The grains astern indexes, and the ir corpus name each becomes.

### astern.recall.METADATA_KEYS *= {'episodes': ('session_id', 'title', 'project', 'cwd', 'started_at', 'ended_at', 'timestamp', 'turn_index', 'start_index', 'n_turns', 'starts_on', 'files', 'pointer'), 'session_synopses': ('session_id', 'title', 'project', 'cwd', 'started_at', 'ended_at', 'timestamp', 'outcome', 'prs', 'n_turns'), 'session_turns': ('turn_index', 'pointer', 'n_errors', 'n_tool_calls', 'tools', 'files', 'title'), 'subagent_turns': ('turn_index', 'pointer', 'n_errors', 'n_tool_calls', 'tools', 'files', 'title', 'kind', 'parent_id', 'parent_title', 'parent_project')}*

Record fields lifted into ir’s hard-filter metadata, per grain. This is the
JSON-friendly stand-in for a `metadata_of` callable (which a registry entry
could not carry) — see `ir.CorpusSource.from_records`.

### astern.recall.REGISTRY_SETTINGS *= ('maintenance', 'storage', 'search_defaults')*

What an ir registry entry holds beside its spec, set on this machine (`ir` settings).

### astern.recall.SESSION_KINDS *= frozenset({'session'})*

A session’s own `kind` field (see `astern.sources.KINDS`) selects which
grain its turns feed. Missing/empty defaults to `"session"` — older stores,
and every synthetic test fixture, never set it.

### astern.recall.SNIPPET_CHARS *= 600*

How much of a hit’s text a recall result carries. Enough to judge relevance;
the full record is one `astern show` away, which is what `pointer` says.

### astern.recall.episode_records()

Every episode record of the top-level sessions in the default store — `ir`’s fetcher.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.recall.episode_text(evidence, `*`, max_chars=4000, part_chars=None)

The prose an episode finding becomes: its recap, prompts and closing answer.

Each part has its own budget (`part_chars`, default `EPISODE_PART_CHARS`),
so a long closing answer can never push the recap out.

```pycon
>>> print(episode_text({'prompts': ['fix the parser', 'and its test'],
...                     'closing_summary': 'Both pass.', 'recap': 'Parser fixed.'}))
Recap: Parser fixed.
Asked:
- fix the parser
- and its test
Ended with: Both pass.
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.recall.index(grain='all', `*`, store=None, embedder='default', refresh=False)

Register the astern corpora with `ir` and build them. Idempotent.

Registration writes `ir`’s corpora config (`~/.config/ir/corpora.json`);
the build embeds only what changed, because `ir` keys every artifact on a
content hash — so re-running after a `sync` costs the new records only.
`refresh=True` re-registers first, which is how an embedder change takes
effect (`ir` then re-embeds everything, its ledger having pinned the old
embedder id).

`store=` is honoured by pointing `$ASTERN_DATA_DIR` at it for the build,
because the fetcher `ir` calls back is a *name*, resolved in a process
that never saw this call’s arguments.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.recall.recall(query, `*`, grains='all', project=None, since_days=None, k=8, mode=None, store=None, include_subagents=False, dedup=True)

What past sessions already thought about `query` — `ir` federated over the grains.

Searches `session_synopses`, `session_turns` and `episodes` (whichever are
built) by default. The `skills` and `reports` corpora are not searched: `ir`
has no relevance floor for a single corpus (its selector always commits the top hit),
and fused with the sessions their score never cleared the cutoff (astern#75); search
them with `ir` directly.

`subagent_turns` (what a delegated agent did, not what was decided) is
excluded by default — a subagent’s “user prompt” is the parent’s task
instruction, and unfiltered it duplicates the parent’s own turns and drowns
them out. Name it in `grains` or pass `include_subagents=True` to search
it too.

With `dedup` (the default) the k slots name k sessions: after fusion only a session’s
best hit stays, and its other matching grains are listed on it (`also`: grain, turn and
pointer of each). `ir` is asked for more hits, doubling while fewer than k sessions
came back and more exist. `n_retrieved` and `notes` describe that whole pool, not the
hits returned. `dedup=False` returns the fused hits as they come, where one session
can take several slots.

Returns hits with a `pointer` — the command that fetches the full record —
because the point is to read the few that matter, not to paste prose here.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.recall.records(grain, `*`, store=None, project=None, since_days=None, include_full=False)

Yield the JSON-able records of one `grain`, in the shape `ir` indexes.

Ids are stable, because they are what the index keys on: `<sid>` for a
synopsis, `<sid>:<turn_uuid>` for a turn. `project` / `since_days`
narrow the *source*; the same filters exist at query time in [`recall()`](_autosummary/astern.recall.html.md#astern.recall.recall),
where they are hard metadata filters and cost nothing to change.

```pycon
>>> from astern.store import MemoryStore
>>> store = MemoryStore()
>>> store.sessions['s1'] = {'session_id': 's1', 'project': 'astern'}
>>> store.findings['synopsis/s1'] = [
...     {'kind': 'synopsis', 'evidence': {'goal': 'ship recall', 'outcome': 'done'}}]
>>> rec = next(records('session_synopses', store=store))
>>> rec['id'], rec['outcome'], rec['text'].splitlines()[0]
('s1', 'done', 'Goal: ship recall')
```

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.recall.subagent_turn_records()

Every subagent/workflow turn record in the default store — `ir`’s fetcher.

Kept as its own corpus (never merged into [`turn_records()`](_autosummary/astern.recall.html.md#astern.recall.turn_records)) so a
subagent’s turns — whose “user prompt” is the parent session’s task
instruction, not a human asking a question — never dilute `session_turns`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.recall.synopsis_records()

Every session-synopsis record in the default store — `ir`’s fetcher.

A registry entry is JSON, so `ir` holds a *reference* to this function
(`"astern.recall:synopsis_records"`) rather than an object: that is what
lets `ir build session_synopses`, in a process that knows nothing about
this one, rebuild the corpus. `$ASTERN_DATA_DIR` therefore selects the
store here exactly as it does for every other astern verb.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.recall.synopsis_text(evidence)

The prose a synopsis finding becomes: goal, outcome, problems, decisions.

Only the fields that answer *what was decided and what went wrong* — the
session’s vocabulary and skill candidates are for the reports, not for
recall, and padding the embedded text with them dilutes the signal.

```pycon
>>> print(synopsis_text({'goal': 'unred the CI', 'outcome': 'done',
...                      'problems': [{'problem': 'stale lockfile',
...                                    'solution': 'regenerated it'}],
...                      'notable_decisions': ['pin numpy below 2']}))
Goal: unred the CI
Outcome: done
Problems and solutions:
- stale lockfile — regenerated it
Decisions:
- pin numpy below 2
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.recall.topic_split(sid, turns, `*`, max_distance=0.7, \*\*vector_kw)

A `split_on` for the episodes lens (`ctx["split_on"]`) that cuts where two prompts
of a session are further apart than `max_distance`, with [`turn_vectors()`](_autosummary/astern.recall.html.md#astern.recall.turn_vectors).

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]

### astern.recall.turn_records()

Every top-level-session turn record in the default store — `ir`’s fetcher.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.recall.turn_vectors(sid, turns, `*`, kinds=('user_prompt',), records_of=None, carry=True)

Each turn’s vector, from recall’s `session_turns` corpus: the mean of its surfaces of
`kinds`, keyed as `astern.lenses.episodes.turn_key()` keys it.

A turn with no surface of those kinds (a continuation, with no prompt of its own) takes
the vector of the last turn before it that had one when `carry` is on, so the episodes
lens, which compares a turn with the last one before it that has prose, compares prompt
with prompt. A turn before any vector has none; a compaction summary neither has one nor
passes one on. The carry runs across cuts made by the other rules: a continuation just
after such a cut carries the prompt from before it, so the next prompt can still cut on
topic, leaving that continuation an episode of its own.

`records_of(artifact_id)` gives an artifact’s stored records (each with
`surface_kind` and `vector`); the default reads the local corpus through `ir`’s
ledger, never embeds anything, and raises [`FileNotFoundError`](https://docs.python.org/3/builtins/exceptions.html#FileNotFoundError) when the corpus was
never built (`astern index`) rather than creating it empty.

```pycon
>>> from types import SimpleNamespace as R
>>> stored = {"s:u1": [R(surface_kind="user_prompt", vector=[1.0, 0.0]),
...                    R(surface_kind="assistant_summary", vector=[0.0, 1.0])],
...           "s:u2": [R(surface_kind="assistant_summary", vector=[0.0, 1.0])]}
>>> turns = [{"uuid": "u0"}, {"uuid": "u1"}, {"uuid": "u2"}]
>>> turn_vectors("s", turns, records_of=lambda a: stored.get(a, []))
{'u1': [1.0, 0.0], 'u2': [1.0, 0.0]}
>>> turn_vectors("s", turns, records_of=lambda a: stored.get(a, []), carry=False)
{'u1': [1.0, 0.0]}
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`Hashable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Hashable), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]]


# _autosummary/astern.recurring.html.md

# astern.recurring

`recurring`: what keeps happening across sessions, as scored, stable candidates.

Per-session lenses say “this session rewrote a script” or “this command failed”;
nothing said “this fragment was rewritten in 62 sessions”. This module reads the
findings the heuristic lenses already stored (plus `corrections`), groups them across
sessions, and keeps one **candidate** per pattern in `store.candidates`. No transcript
is re-parsed and no token is spent.

Four signals (the first three come from stored findings, the last from the turn store):

- `rewrite`    a `rewrites` fingerprint: the same inline script written again.
- `error`      a `friction` `tool_error` with the same tool + normalized command.
- `retry`      a `friction` `retry` with the same tool + normalized command.
- `correction` a `corrections` theme: the owner corrected the same thing again.

A candidate has:

- a **stable id** (`signal` + a hash of the signature; corrections reuse the id of a
  stored candidate whose theme terms overlap ≥ [`THEME_OVERLAP`](_autosummary/astern.recurring.html.md#astern.recurring.THEME_OVERLAP), since themes drift);
- a **detector spec**, a small JSON dict that [`detect()`](_autosummary/astern.recurring.html.md#astern.recurring.detect) re-runs on *any* window
  (this is what the `effect` lens needs: the same question asked before and after a fix);
- a **score** = sessions × mean tokens of the affected turns (the cost, not just the count);
- evidence pointers (session, turn index, turn uuid), and a `status`:
  `new | filed | noise | closed | verified | recurred` with an `issue` link.

The unit of “session” is the top-level session: a subagent’s hits count for its parent.

Detector specs:

```default
{"signal": "rewrite", "key": "<fingerprint>"}
{"signal": "error", "key": "<tool>:<hash>"}      # likewise "retry"
{"signal": "correction", "terms": ["worktree", "merge", ...]}
```

```pycon
>>> candidate_id("rewrite", "abc") == candidate_id("rewrite", "abc")
True
```

### Module Attributes

| [`THEME_OVERLAP`](_autosummary/astern.recurring.html.md#astern.recurring.THEME_OVERLAP)   | Jaccard overlap of theme terms above which a correction theme is "the same" candidate.   |
|------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| [`MAX_EVIDENCE`](_autosummary/astern.recurring.html.md#astern.recurring.MAX_EVIDENCE)    | Evidence pointers kept per candidate (the rest are counted, not stored).                 |

### Functions

| `candidate_id`(signal, signature)                                                                   |                                                                                                  |
|-----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------|
| [`candidate_mark`](_autosummary/astern.recurring.html.md#astern.recurring.candidate_mark)(id, status, \*[, issue, note, ...]) | Set a candidate's `status` (and optionally its `issue` link and `note`).                         |
| [`candidates`](_autosummary/astern.recurring.html.md#astern.recurring.candidates)(\*[, status, top, signal, store])       | Stored candidates, highest score first; `status` and `signal` filter.                            |
| [`detect`](_autosummary/astern.recurring.html.md#astern.recurring.detect)(spec, \*\*kw)                               | [`detect_many()`](_autosummary/astern.recurring.html.md#astern.recurring.detect_many) for one spec.                     |
| [`detect_many`](_autosummary/astern.recurring.html.md#astern.recurring.detect_many)(specs, \*[, since, until, store, ...]) | Re-run detector specs on a window `[since, until)`: hits, sessions hit, sessions seen.           |
| [`detect_union`](_autosummary/astern.recurring.html.md#astern.recurring.detect_union)(specs, \*\*kw)                        | One row for a pattern that several specs describe: their sessions, counted once.                 |
| [`mined_since`](_autosummary/astern.recurring.html.md#astern.recurring.mined_since)(c)                                     | Where the period a candidate was found in starts: `mined_since`, noted when it was first stored. |
| [`recurring`](_autosummary/astern.recurring.html.md#astern.recurring.recurring)(\*[, window_days, min_sessions, ...])    | Cluster findings across sessions into scored candidates; store them; return the top.             |
| [`scan`](_autosummary/astern.recurring.html.md#astern.recurring.scan)(store, \*[, signals, since, until])           | Every hit of the finding-based signals whose timestamp is in `[since, until)`.                   |

### astern.recurring.MAX_EVIDENCE *= 5*

Evidence pointers kept per candidate (the rest are counted, not stored).

### astern.recurring.THEME_OVERLAP *= 0.5*

Jaccard overlap of theme terms above which a correction theme is “the same” candidate.

### astern.recurring.candidate_mark(id, status, `*`, issue=None, note=None, store=None)

Set a candidate’s `status` (and optionally its `issue` link and `note`).

`noise` is sticky: later `recurring` runs refresh numbers but never reset it.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.recurring.candidates(`*`, status=None, top=20, signal=None, store=None)

Stored candidates, highest score first; `status` and `signal` filter.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.recurring.detect(spec, \*\*kw)

[`detect_many()`](_autosummary/astern.recurring.html.md#astern.recurring.detect_many) for one spec.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.recurring.detect_many(specs, `*`, since=None, until=None, store=None, union=False)

Re-run detector specs on a window `[since, until)`: hits, sessions hit, sessions seen.

With `union=True` the result is one row for the specs together: a session hit by
several of them counts once (a merged pattern, see [`detect_union()`](_autosummary/astern.recurring.html.md#astern.recurring.detect_union)).

`rate_per_100` is sessions hit per 100 sessions that *started* in the window, the
unit `effect` compares before and after a fix.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.recurring.detect_union(specs, \*\*kw)

One row for a pattern that several specs describe: their sessions, counted once.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.recurring.mined_since(c)

Where the period a candidate was found in starts: `mined_since`, noted when it was
first stored. A record from before that was noted gives its `first_seen` less the
window of its last run, the nearest there is.

```pycon
>>> mined_since({"first_seen": "2026-11-10T00:00:00+00:00", "window_days": 9})
'2026-11-01T00:00:00+00:00'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.recurring.recurring(`*`, window_days=30, min_sessions=3, signals='rewrite,error,retry,correction', top=20, store=None)

Cluster findings across sessions into scored candidates; store them; return the top.

Idempotent: a second run keeps every id, status, issue link and note; only counts,
scores and evidence are refreshed. Candidates seen earlier and not in this window
stay as they were (a pattern that fell silent is information, not garbage).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.recurring.scan(store, `*`, signals=('rewrite', 'error', 'retry', 'correction'), since=None, until=None)

Every hit of the finding-based signals whose timestamp is in `[since, until)`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]


# _autosummary/astern.refresh.html.md

# astern.refresh

Keep astern’s store and recall index fresh, and say so when they are not.

The first link of the improvement chain `sync → recurring → propose → effect`: every
later lens assumes a fresh corpus, and on one real installation nothing ran
`astern sync` for 23 days while `astern recall` kept answering from the old index.

Three verbs, all plain functions (`astern.tools` re-exports them):

- [`refresh()`](_autosummary/astern.refresh.html.md#astern.refresh.refresh) — `sync` over every home, then the incremental index build, then
  the spend-threshold check ([`astern.spend`](_autosummary/astern.spend.html.md#module-astern.spend), when thresholds are configured; the
  subagent transcripts of its window are synced for it), then
  the topic pages ([`astern.topics`](_autosummary/astern.topics.html.md#module-astern.topics), rewriting only the topics that changed), then
  [`status()`](_autosummary/astern.refresh.html.md#astern.refresh.status) as the verdict (it raises [`Stale`](_autosummary/astern.refresh.html.md#astern.refresh.Stale) when something is too old, so
  > the scheduler’s failure handling sees a non-zero exit).
- [`status()`](_autosummary/astern.refresh.html.md#astern.refresh.status) — newest sync, newest index build, and their ages; read-only.
- [`install_schedule()`](_autosummary/astern.refresh.html.md#astern.refresh.install_schedule) — register the shipped `astern-refresh` intent with
  `whenthen` and add the nightly job. Idempotent. The clock is whenthen’s: astern
  writes no launchd plist and no crontab line.

The two timestamps live in one small `refresh.json` beside the store (a heartbeat,
because a sync that finds nothing new rewrites no session record, so the per-session
`synced_at` cannot say “I ran last night”).

```pycon
>>> import tempfile, pathlib
>>> d = tempfile.mkdtemp()
>>> status(store=d)['ok']
False
>>> stamp('synced_at', store=d); stamp('indexed_at', store=d)
>>> status(store=d)['ok']
True
```

### Functions

| [`install_schedule`](_autosummary/astern.refresh.html.md#astern.refresh.install_schedule)(\*[, at, improve_at, delay, ...])   | Register the intents and add the nightly jobs to `whenthen`.                                                 |
|-------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------|
| [`refresh`](_autosummary/astern.refresh.html.md#astern.refresh.refresh)(\*[, index, spend, topics, settings, ...])   | `sync` every home, rebuild the recall index (incremental), check the spend thresholds; raise if stale after. |
| [`stamp`](_autosummary/astern.refresh.html.md#astern.refresh.stamp)(key, \*[, store])                              | Record that `key` (`synced_at` or `indexed_at`) happened just now.                                           |
| [`status`](_autosummary/astern.refresh.html.md#astern.refresh.status)(\*[, max_age_hours, strict, store])           | Newest sync and index build with their ages; `ok` when both are under the limit.                             |

### Exceptions

| [`Stale`](_autosummary/astern.refresh.html.md#astern.refresh.Stale)   | The store or the index is older than the threshold (or has never been built).   |
|----------------------------------------------------------|---------------------------------------------------------------------------------|

### *exception* astern.refresh.Stale

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

The store or the index is older than the threshold (or has never been built).

### astern.refresh.install_schedule(`*`, at='03:00', improve_at='03:30', delay='30s', source=None, quote=None, dry_run=False)

Register the intents and add the nightly jobs to `whenthen`. Idempotent.

Two jobs: `astern-refresh` at `at` (sync + index) and, unless `improve_at` is
`None`, `astern-improve` at `improve_at` (recurring → propose → effect), half
an hour later so the refresh has finished.

`source` and `quote` are whenthen’s audit pair: the session the owner spoke to
and their words. Pass them when the owner asked; whenthen stores them with the job.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.refresh.refresh(`*`, index=True, spend=True, topics=True, settings=None, max_age_hours=26.0, store=None)

`sync` every home, rebuild the recall index (incremental), check the spend
thresholds; raise if stale after.

`index=False` skips the index build (it needs the optional `astern[recall]`).
`spend` runs the spend-threshold check ([`astern.spend`](_autosummary/astern.spend.html.md#module-astern.spend)) when the settings
(`settings`, a JSON file; default `~/.config/astern/settings.json`) configure any
threshold; its crossings become events, see `astern spend-events`. A session’s spend
includes its subagents, so their transcripts written inside the spend window are
synced just before it, into a store of the check’s own that no other verb reads.
It runs after the sync and the index and cannot stop them: a bad settings file is raised only
after the status has been checked. `topics` regroups the sessions into topics and
rewrites the page of each topic whose sessions changed (zero tokens). When not one of the
transcripts written since the last sync could be read, that is raised last; one that
stays unreadable is named in `unreadable` each time, and raised only the first.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.refresh.stamp(key, `*`, store=None)

Record that `key` (`synced_at` or `indexed_at`) happened just now.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.refresh.status(`*`, max_age_hours=26.0, strict=False, store=None)

Newest sync and index build with their ages; `ok` when both are under the limit.

`strict=True` raises [`Stale`](_autosummary/astern.refresh.html.md#astern.refresh.Stale) instead of returning `ok: False`, which is
what turns staleness into a non-zero exit for the scheduler.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/astern.report.html.md

# astern.report

Cross-session reports: one aggregator + markdown renderer per lens.

Every heuristic lens produces findings *per session*; this module is where the
fleet-wide answer comes from — what recurs, what’s expensive, what’s newest. Each
lens has its own reporter function (`kind` → shape → question, so the aggregate
worth showing differs per lens); a lens with no dedicated reporter falls back to
`_generic_report()`, a plain count of finding kinds, so a new lens is never
reportless.

[`aggregate()`](_autosummary/astern.report.html.md#astern.report.aggregate) returns the JSON-able dict; [`render()`](_autosummary/astern.report.html.md#astern.report.render) formats it as markdown.
Both take the same `findings_by_session` shape astern.tools builds:
`{session_id: [finding, ...]}`.

```pycon
>>> from astern.store import MemoryStore
>>> store = MemoryStore()
>>> store.sessions['s1'] = {'title': 'Fix CI', 'project': 'p'}
>>> findings = {'s1': [{'kind': 'session_stats', 'evidence': {'n_turns': 3,
...   'n_tool_calls': 5, 'n_errors': 1, 'duration_ms': 2000}}]}
>>> text = render('stats', findings, store=store)
>>> 'Fix CI' in text
True
>>> aggregate('stats', findings, store=store)['sessions'][0]['n_turns']
3
```

### Module Attributes

| [`SUBAGENT_KEY`](_autosummary/astern.report.html.md#astern.report.SUBAGENT_KEY)   | its file stem.   |
|-----------------------------------------------------------------|------------------|

### Functions

| [`aggregate`](_autosummary/astern.report.html.md#astern.report.aggregate)(lens_name, findings_by_session, \*, ...)   | The JSON-able cross-session aggregate for one lens.                                                               |
|-------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------|
| [`render`](_autosummary/astern.report.html.md#astern.report.render)(lens_name, findings_by_session, \*, store)    | The markdown report for one lens, built from [`aggregate()`](_autosummary/astern.report.html.md#astern.report.aggregate)'s data. |

### astern.report.SUBAGENT_KEY *= 'agent-{agent_id}'*

its file stem.

* **Type:**
  The key of a subagent transcript in the store

### astern.report.aggregate(lens_name, findings_by_session, `*`, store, top=20)

The JSON-able cross-session aggregate for one lens.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.report.render(lens_name, findings_by_session, `*`, store, top=20)

The markdown report for one lens, built from [`aggregate()`](_autosummary/astern.report.html.md#astern.report.aggregate)’s data.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/astern.skills.html.md

# astern.skills

The skills astern ships, and the command that makes an agent host see them.

The real files live in `astern/data/skills/<name>/SKILL.md` — inside the
package, so `pip install astern` carries them and `gh skill` (which matches
any non-hidden `**/skills/*/SKILL.md`) discovers them. Claude Code reads only
`.claude/skills/`, so this repo keeps a relative symlink there, and a *user*
gets the same bridge from [`install_skills()`](_autosummary/astern.skills.html.md#astern.skills.install_skills).

Assets are **discovered from the directory**, never listed here: shipping a new
skill is adding a directory. Installing one is a symlink, so upgrading the
package upgrades the skill; where symlinks are unavailable, a copy, and the plan
says which happened. What somebody else put at a destination, or a copy somebody edited,
reads `conflict` and stays as it was until `force`; our own unedited copy and a dead link
are replaced. The placing itself is `skill.install_bundled()`, the one installer of
bundled skills this package shares with the others; this module keeps the plan’s shape.

```pycon
>>> [asset.name for asset in bundled()]
['astern-recall']
```

### Functions

| [`bundled`](_autosummary/astern.skills.html.md#astern.skills.bundled)()                                          | Every skill this package ships, discovered from `astern/data/skills`.     |
|-----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------|
| [`claude_home`](_autosummary/astern.skills.html.md#astern.skills.claude_home)([target])                              | Where an agent host looks: `target` → `$CLAUDE_CONFIG_DIR` → `~/.claude`. |
| [`install_skills`](_autosummary/astern.skills.html.md#astern.skills.install_skills)(\*[, target, only, force, dry_run]) | Make the bundled skills visible to Claude Code.                           |

### Classes

| [`Asset`](_autosummary/astern.skills.html.md#astern.skills.Asset)(kind, name, source)   | One installable thing: a skill directory shipped inside the package.   |
|------------------------------------------------------------------------------|------------------------------------------------------------------------|

### *class* astern.skills.Asset(kind, name, source)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One installable thing: a skill directory shipped inside the package.

### astern.skills.bundled()

Every skill this package ships, discovered from `astern/data/skills`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Asset`](_autosummary/astern.skills.html.md#astern.skills.Asset)]

### astern.skills.claude_home(target=None)

Where an agent host looks: `target` → `$CLAUDE_CONFIG_DIR` → `~/.claude`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.skills.install_skills(`*`, target=None, only=None, force=False, dry_run=False)

Make the bundled skills visible to Claude Code. Idempotent.

Links each into `target` (default `$CLAUDE_CONFIG_DIR` or `~/.claude`).
Returns the plan: one row per asset with its action — `install`, `ok`
(already ours) or `conflict` (something else is there; left alone unless
`force`). `only` names the skills to install; an unknown name raises
`ValueError`. A skill that could not be looked at or placed raises `OSError`, once
the others are placed (`dry_run` too).

```pycon
>>> plan = install_skills(target='/nonexistent/host', dry_run=True)
>>> plan['counts']
{'install': 1, 'ok': 0, 'conflict': 0}
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/astern.sources.html.md

# astern.sources

Where the transcripts are: homes, session files, raw records.

A *home* is one `~/.claude`-shaped directory. The default is the one home this
process would use; a second account (`~/.claude-iq`) or a synced copy of another
machine’s home is just another entry in the list. Nothing here interprets a record;
that is [`astern.turns`](_autosummary/astern.turns.html.md#module-astern.turns) (turn pairs) and, for session-level meaning,
`openloops.transcripts`.

```pycon
>>> h = homes()
>>> [sf.session_id for sf in iter_session_files(h, max_sessions=2)]
```

### Module Attributes

| [`ALL_HOMES`](_autosummary/astern.sources.html.md#astern.sources.ALL_HOMES)              | each local `~/.claude*` account home and each mirror of another machine's home (see [`discover_homes()`](_autosummary/astern.sources.html.md#astern.sources.discover_homes)).        |
|-------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`DFLT_XA_CONFIG`](_autosummary/astern.sources.html.md#astern.sources.DFLT_XA_CONFIG)         | `xa` rsyncs each configured SSH host's `~/.claude` into `<cache_dir>/<host>/`.                                                                                 |
| [`KINDS`](_autosummary/astern.sources.html.md#astern.sources.KINDS)                  | How a nested transcript relates to its parent session.                                                                                                         |
| [`DFLT_PULL_MIN_INTERVAL`](_autosummary/astern.sources.html.md#astern.sources.DFLT_PULL_MIN_INTERVAL) | After a failed or timed-out refresh, do not try again for this many seconds, so an unreachable host costs one `timeout` wait per interval, not one per search. |

### Functions

| [`discover_homes`](_autosummary/astern.sources.html.md#astern.sources.discover_homes)(\*[, root, mirrors, imported])    | Every home this machine can see: local accounts first, then mirrors.                                                                                                                                                        |
|---------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`fast_loads`](_autosummary/astern.sources.html.md#astern.sources.fast_loads)(line)                                 | Decode one JSON line: orjson where it provably agrees with `json.loads`.                                                                                                                                                    |
| [`homes`](_autosummary/astern.sources.html.md#astern.sources.homes)([home])                                    | Resolve the `home=` seam to a list of [`Home`](_autosummary/astern.sources.html.md#astern.sources.Home).                                                                                                                                |
| [`imported_homes_dir`](_autosummary/astern.sources.html.md#astern.sources.imported_homes_dir)()                             | Where synthetic homes built from other sources live: `<data_dir>/homes/<name>/`.                                                                                                                                            |
| [`iter_session_files`](_autosummary/astern.sources.html.md#astern.sources.iter_session_files)([home, since_days, ...])      | Yield transcript files across the given homes, newest first.                                                                                                                                                                |
| [`load_records`](_autosummary/astern.sources.html.md#astern.sources.load_records)(path, \*[, loads, strict])          | Parse one JSONL transcript, tolerating blank and malformed lines.                                                                                                                                                           |
| [`local_homes`](_autosummary/astern.sources.html.md#astern.sources.local_homes)()                                    | The accounts of this machine: a mirror or an import holds transcripts, not setup.                                                                                                                                           |
| [`mirrors_dir`](_autosummary/astern.sources.html.md#astern.sources.mirrors_dir)()                                    | The directory holding mirrors of other machines' homes, one subdir per host.                                                                                                                                                |
| [`pull_mirrors`](_autosummary/astern.sources.html.md#astern.sources.pull_mirrors)(\*[, force, timeout, min_interval]) | Refresh the mirrors of other machines' homes (`xa sync`), best effort.                                                                                                                                                      |
| [`spawned_by`](_autosummary/astern.sources.html.md#astern.sources.spawned_by)(transcript)                           | What spawned the subagent of *transcript* (`agent-<id>.jsonl`), from the `agent-<id>.meta.json` Claude Code writes beside it: the `tool_use_id` of the call, the `agent_type` and, for a nested one, the `parent_agent_id`. |

### Classes

| [`Home`](_autosummary/astern.sources.html.md#astern.sources.Home)(name, path)                         | One `~/.claude`-shaped directory, named so records can say where they came from.   |
|-------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------|
| [`SessionFile`](_autosummary/astern.sources.html.md#astern.sources.SessionFile)(path, home, session_id, ...) | One transcript on disk, with the facts the ledger keys on (`size`, `mtime`).       |

### astern.sources.ALL_HOMES *= 'all'*

each local
`~/.claude*` account home and each mirror of another machine’s home (see
[`discover_homes()`](_autosummary/astern.sources.html.md#astern.sources.discover_homes)). `$ASTERN_HOME`, when set, still pins the homes.

* **Type:**
  The `home=` value meaning “every home this machine can see”

### astern.sources.DFLT_PULL_MIN_INTERVAL *= 600.0*

After a failed or timed-out refresh, do not try again for this many seconds, so an
unreachable host costs one `timeout` wait per interval, not one per search.
A *successful* refresh needs no throttle of ours: `xa sync` itself skips a host
whose `.xa-synced-at` marker is fresh (xa 0.1.19 and later).

### astern.sources.DFLT_XA_CONFIG *= PosixPath('~/.config/xa/config.toml')*

`xa`
rsyncs each configured SSH host’s `~/.claude` into `<cache_dir>/<host>/`.

* **Type:**
  Where mirrors of other machines’ homes live when nothing says otherwise

### *class* astern.sources.Home(name, path)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One `~/.claude`-shaped directory, named so records can say where they came from.

### astern.sources.KINDS *= ('session', 'subagent', 'workflow')*

How a nested transcript relates to its parent session. `session` is a top-level
transcript; `subagent` lives under `<sid>/subagents/`; `workflow` under a
`<sid>/wf_*/` directory (the `Workflow` tool’s runs).

### *class* astern.sources.SessionFile(path, home, session_id, project_slug, kind, parent_id, size, mtime)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One transcript on disk, with the facts the ledger keys on (`size`, `mtime`).

### astern.sources.discover_homes(`*`, root=None, mirrors=None, imported=None)

Every home this machine can see: local accounts first, then mirrors.

Local: each `<root>/.claude*` directory with a `projects/` subdir (`root`
defaults to `~`), named as [`homes()`](_autosummary/astern.sources.html.md#astern.sources.homes) names them (`claude`,
`claude-iq`). Mirrors: each `<mirrors>/<host>/` with a `projects/` subdir
(`mirrors` defaults to [`mirrors_dir()`](_autosummary/astern.sources.html.md#astern.sources.mirrors_dir)), named after the host. Imported:
each `<imported>/<name>/` with a `projects/` subdir (see
[`imported_homes_dir()`](_autosummary/astern.sources.html.md#astern.sources.imported_homes_dir), the default; none when `root` is given and
`imported` is not, so a test pointing `root` at a sandbox stays in it).

```pycon
>>> import tempfile
>>> with tempfile.TemporaryDirectory() as d:
...     for sub in ('.claude/projects', '.claude-iq/projects', 'm/host1/projects'):
...         Path(d, sub).mkdir(parents=True)
...     [h.name for h in discover_homes(root=d, mirrors=Path(d, 'm'))]
['claude', 'claude-iq', 'host1']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Home`](_autosummary/astern.sources.html.md#astern.sources.Home)]

### astern.sources.fast_loads(line)

Decode one JSON line: orjson where it provably agrees with `json.loads`.

Falls back to `json.loads` when orjson is not installed, when the line has a run
of 19+ digits (orjson would silently turn a huge int into a float), and when orjson
rejects the line (`NaN`/`Infinity`/`-Infinity`, a lone surrogate escape or an
overflowing exponent are valid to `json.loads` only). A line neither decoder
accepts raises `ValueError`, as `json.loads` does.

```pycon
>>> fast_loads('{"a": [1, 2.5, null]}')
{'a': [1, 2.5, None]}
>>> fast_loads('{"n": 18446744073709551616}')["n"] == 2**64
True
>>> fast_loads('[NaN]')[0] != fast_loads('[NaN]')[0]
True
```

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### astern.sources.homes(home=None)

Resolve the `home=` seam to a list of [`Home`](_autosummary/astern.sources.html.md#astern.sources.Home).

`None` → the one default home (`$ASTERN_HOME` or `~/.claude`).
`"all"` ([`ALL_HOMES`](_autosummary/astern.sources.html.md#astern.sources.ALL_HOMES)) → `$ASTERN_HOME` if set, else every home
[`discover_homes()`](_autosummary/astern.sources.html.md#astern.sources.discover_homes) finds (both accounts, plus mirrors of other machines).
A string or path → that one home. An iterable → several. A home’s name is its
directory name with the leading dot dropped (`claude`, `claude-iq`).

```pycon
>>> homes('/tmp/.claude-x')[0].name
'claude-x'
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Home`](_autosummary/astern.sources.html.md#astern.sources.Home)]

### astern.sources.imported_homes_dir()

Where synthetic homes built from other sources live: `<data_dir>/homes/<name>/`.

The claude.ai data export ([`astern.claude_ai`](_autosummary/astern.claude_ai.html.md#module-astern.claude_ai)) was the first; the ChatGPT
export ([`astern.chatgpt`](_autosummary/astern.chatgpt.html.md#module-astern.chatgpt)) is the second.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.sources.iter_session_files(home=None, `*`, since_days=None, projects=None, max_sessions=None, kinds=('session',))

Yield transcript files across the given homes, newest first.

`since_days` keeps files modified within that window; `projects` keeps only
project dirs whose slug contains one of the substrings; `kinds` selects
top-level sessions and/or their nested `subagent` / `workflow` transcripts.
`max_sessions` caps the count after sorting, so it means “the N most recent”.
A transcript present in several homes is yielded once, from its newest copy.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`SessionFile`](_autosummary/astern.sources.html.md#astern.sources.SessionFile)]

### astern.sources.load_records(path, `*`, loads=None, strict=False)

Parse one JSONL transcript, tolerating blank and malformed lines.

Unknown record types are kept as-is: the format drifts between Claude Code
versions and a parser that drops what it does not recognise loses data silently.

`loads` decodes one stripped, non-empty line (default: [`fast_loads()`](_autosummary/astern.sources.html.md#astern.sources.fast_loads));
a line it rejects with `ValueError` is skipped, as is any non-object value.
A file that cannot be read has no records, unless `strict`: then the `OSError` is
raised, for a caller that would store “nothing” over what it holds.

```pycon
>>> import json, tempfile
>>> with tempfile.TemporaryDirectory() as d:
...     p = Path(d) / "t.jsonl"
...     _ = p.write_text('{"type": "x"}\n\noops\n[1]\n')
...     load_records(p, loads=json.loads)
[{'type': 'x'}]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.sources.local_homes()

The accounts of this machine: a mirror or an import holds transcripts, not setup.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Home`](_autosummary/astern.sources.html.md#astern.sources.Home)]

### astern.sources.mirrors_dir()

The directory holding mirrors of other machines’ homes, one subdir per host.

`$ASTERN_MIRRORS` wins; else `xa`’s `[settings] cache_dir` (from
`$XA_CONFIG` or `~/.config/xa/config.toml`); else `~/.cache/xa/remotes`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.sources.pull_mirrors(`*`, force=False, timeout=120.0, min_interval=600.0)

Refresh the mirrors of other machines’ homes (`xa sync`), best effort.

A no-op returning `{"pulled": False, ...}` when `xa` is not installed, so
nothing here depends on it. Which hosts are stale is `xa`’s call (it keeps a
`.xa-synced-at` marker per host), so calling this often is cheap. What `xa`
cannot remember is a failure: after one (or a timeout) the next try waits
`min_interval` seconds (`force` overrides, and is passed on to `xa`). Never
prompts: stdin is closed, so an ssh asking for a password fails instead of
waiting, and `timeout` bounds an unreachable host.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.sources.spawned_by(transcript)

What spawned the subagent of *transcript* (`agent-<id>.jsonl`), from the
`agent-<id>.meta.json` Claude Code writes beside it: the `tool_use_id` of the call,
the `agent_type` and, for a nested one, the `parent_agent_id`. `{}` when there is
no such file (an older Claude Code) or it cannot be read; a value that is no plain name
(not text, too long, unprintable) is left out.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]


# _autosummary/astern.spend.html.md

# astern.spend

Spend thresholds: a warning level and a hard level per session or per project.

`astern` already reads token use per session, but a runaway session used to be
noticed only in a later report. [`check()`](_autosummary/astern.spend.html.md#astern.spend.check) compares the running totals of live and
recent sessions, and of each project over a window, to thresholds from the settings,
and writes **one event per crossing**. An event is not repeated until the level clears:
`none → warn` emits `warn`, `warn → hard` emits `hard`, `none → hard` emits
`hard` once; falling back below a level clears it silently, so a later crossing emits
again.

Delivery is another tool’s job. Events are JSON files under `<store>/events/spend/`
that any notifier can read, and [`check()`](_autosummary/astern.spend.html.md#astern.spend.check) takes a `notify=` callback called once
per new event. `astern refresh` runs the check after sync and index when thresholds
are configured.

Settings (the `spend` section of `$ASTERN_SETTINGS`, else
`$XDG_CONFIG_HOME/astern/settings.json`, else `~/.config/astern/settings.json`; or
pass the mapping as `settings=`):

```default
{"spend": {
  "window_hours": 24,                 # recent sessions, and the project window
  "session": {"warn": {"tokens": 2e7}, "hard": {"tokens": 6e7}},
  "project": {"warn": {"cost_usd": 50}},
  "projects": {"astern": {"session": {"hard": {"tokens": 1e8}}},   # merged per level;
               "scratch": {"session": {"warn": null}, "project": null}},  # null = off
  "prices": {"claude-opus-*": {"input_tokens": 15, "output_tokens": 75,
                               "cache_creation_input_tokens": 18.75,
                               "cache_read_input_tokens": 1.5}},   # USD per million
  "token_keys": ["input_tokens", "output_tokens",
                 "cache_creation_input_tokens", "cache_read_input_tokens"]
}}
```

A level is crossed when any of its metrics (`tokens`, `cost_usd`) reaches its
limit. A session’s total is the whole session, its subagents and workflows included;
a project’s is every turn of the project whose timestamp falls in the window. Cost is
an estimate from `prices` (USD per million tokens of each usage kind it names, matched
to the model by `fnmatch`); a model with no price adds nothing and is named in the
event’s `unpriced_models`. A session’s figures also carry Claude Code’s own
`reported_cost_usd` when its transcript has one. A project with no turn left in the
window clears its level.

```pycon
>>> from astern.store import MemoryStore
>>> s = MemoryStore()
>>> s.sessions['a'] = {'project': 'p', 'ended_at': '2026-09-01T10:00:00Z'}
>>> s.turns['a'] = [{'timestamp': '2026-09-01T10:00:00Z', 'models': ['m'],
...                  'usage': {'input_tokens': 900, 'output_tokens': 200}}]
>>> cfg = {'session': {'warn': {'tokens': 1000}}}
>>> out = check(store=s, settings=cfg, now='2026-09-01T12:00:00Z')
>>> [(e['scope'], e['id'], e['level'], e['figures']['tokens']) for e in out['events']]
[('session', 'a', 'warn', 1100)]
>>> check(store=s, settings=cfg, now='2026-09-01T12:00:00Z')['events']  # not repeated
[]
```

### Module Attributes

| [`NESTED_KEEP_DAYS`](_autosummary/astern.spend.html.md#astern.spend.NESTED_KEEP_DAYS)   | How long `refresh` keeps the subagent transcripts of a session gone quiet (or the window, if longer): a session resumed later still counts what its earlier subagents spent.   |
|---------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`MAX_TOKEN_COUNT`](_autosummary/astern.spend.html.md#astern.spend.MAX_TOKEN_COUNT)    | A stored token count above this is damage, not use, and counts as 0 (a far larger one would not even convert to a float for the cost).                                         |
| [`EVENT_WRITE_TRIES`](_autosummary/astern.spend.html.md#astern.spend.EVENT_WRITE_TRIES)  | How many keys an event tries when its own is blocked (a directory in its place), before it is named unreadable instead.                                                        |
| [`EVENT_MAX_SUFFIX`](_autosummary/astern.spend.html.md#astern.spend.EVENT_MAX_SUFFIX)   | The most suffixes an event looks through for a free key (crossings in one second).                                                                                             |

### Functions

| [`check`](_autosummary/astern.spend.html.md#astern.spend.check)(\*[, store, settings, notify, now, dry_run])   | Compare recent running totals to the thresholds; write one event per crossing.   |
|-------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------|
| [`configured`](_autosummary/astern.spend.html.md#astern.spend.configured)(section)                                  | Whether any threshold is set (prices alone do not make a check worth running).   |
| [`events`](_autosummary/astern.spend.html.md#astern.spend.events)(\*[, store, since, limit])                    | Spend events written so far, newest first (`since`: an ISO time to keep after).  |
| [`level_of`](_autosummary/astern.spend.html.md#astern.spend.level_of)(figures, levels)                            | The highest level whose limits `figures` reach, and the metric that reached it.  |
| [`load_settings`](_autosummary/astern.spend.html.md#astern.spend.load_settings)([settings])                            | The validated `spend` section; `{}` when nothing is configured.                  |
| [`settings_path`](_autosummary/astern.spend.html.md#astern.spend.settings_path)()                                      | `$ASTERN_SETTINGS` → `$XDG_CONFIG_HOME/astern/settings.json` → `~/.config/...`.  |
| [`totals`](_autosummary/astern.spend.html.md#astern.spend.totals)(store, \*, since[, until, token_keys, ...])   | Running figures of recent sessions and of each project's window.                 |

### astern.spend.EVENT_MAX_SUFFIX *= 1000*

The most suffixes an event looks through for a free key (crossings in one second).

### astern.spend.EVENT_WRITE_TRIES *= 3*

How many keys an event tries when its own is blocked (a directory in its place),
before it is named unreadable instead.

### astern.spend.MAX_TOKEN_COUNT *= 1000000000000000*

A stored token count above this is damage, not use, and counts as 0 (a far larger one
would not even convert to a float for the cost).

### astern.spend.NESTED_KEEP_DAYS *= 30.0*

How long `refresh` keeps the subagent transcripts of a session gone quiet (or the window,
if longer): a session resumed later still counts what its earlier subagents spent.

### astern.spend.check(`*`, store=None, settings=None, notify=None, now=None, dry_run=False)

Compare recent running totals to the thresholds; write one event per crossing.

Returns `configured` (`False` when no threshold is set: stored levels are then
cleared only when the settings hold a `spend` section, so a run that cannot see
the settings, such as a scheduled one without `$ASTERN_SETTINGS`, leaves them), the
`window`, every session and project currently at a level (`at_level`), and the
`events` written by this call. `notify(event)` is called once per new event,
as soon as it and its level are written; its failure is reported in `notify_errors` and does not undo
the event. `unreadable` lists stored entries that are not objects: a session’s
is left out, a level entry is read as no level and rewritten; an event no key can be
written under (a directory in its place) is named `events/<key>`, still returned and
notified. `dry_run` computes everything and writes nothing (so it cannot tell an event
that would be blocked).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.spend.configured(section)

Whether any threshold is set (prices alone do not make a check worth running).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.spend.events(`*`, store=None, since=None, limit=50)

Spend events written so far, newest first (`since`: an ISO time to keep after).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.spend.level_of(figures, levels)

The highest level whose limits `figures` reach, and the metric that reached it.

```pycon
>>> level_of({'tokens': 50, 'cost_usd': 2.0}, {'warn': {'tokens': 40}, 'hard': {'cost_usd': 3}})
('warn', {'metric': 'tokens', 'value': 50, 'limit': 40})
>>> level_of({'tokens': 5}, {'warn': {'tokens': 40}})
(None, {})
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### astern.spend.load_settings(settings=None)

The validated `spend` section; `{}` when nothing is configured.

`settings` is the section itself, a whole settings mapping holding a `spend`
key, a path to a JSON file, or `None` for [`settings_path()`](_autosummary/astern.spend.html.md#astern.spend.settings_path) (absent → `{}`).
A file holds the whole app’s settings, so one without a `spend` key reads as
`{}`; a mapping without one is read as the section itself, so a key it does not
know is an error (a typo must not pass for “no thresholds”).

```pycon
>>> load_settings({'spend': {'session': {'warn': {'tokens': 5}}}})['session']
{'warn': {'tokens': 5}}
>>> load_settings({'session': {'warn': {'tokn': 5}}})
Traceback (most recent call last):
...
ValueError: spend.session.warn: unknown metric 'tokn' (known: tokens, cost_usd)
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### astern.spend.settings_path()

`$ASTERN_SETTINGS` → `$XDG_CONFIG_HOME/astern/settings.json` → `~/.config/...`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.spend.totals(store, `*`, since, until=None, token_keys=('input_tokens', 'output_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'), prices=None, unreadable=None)

Running figures of recent sessions and of each project’s window.

`session`: each top-level session that it or any of its subagents was active in
since `since`, with its *whole* total (subagents included, as far back as the store
holds them: `refresh` keeps those of a session quiet for [`NESTED_KEEP_DAYS`](_autosummary/astern.spend.html.md#astern.spend.NESTED_KEEP_DAYS) no
longer). A turn several
transcripts of it hold, as a fork repeats its parent’s, counts once, with
the work each adds to it (`_uncounted()`). `project`: per
project, every turn timestamped at or after `since` and, given `until` (a
back-dated check), not after it. A session whose stored meta is not a readable
mapping is left out, a parent id that is not a string is read as none, and a damaged
turn list or turn is left out: each noted in `unreadable`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]]


# _autosummary/astern.store.html.md

# astern.store

Where records, findings and the ledger live: one directory, several JSON stores.

The `store=` seam. The default is files under `~/.local/share/astern/` (or
`$ASTERN_DATA_DIR`) through `dol.JsonFiles`, which is a real store, not a stub:
it survives restarts, is greppable, and a session’s turns are one file you can open.
Any other `MutableMapping` of the same key shape serves the same code — a dict for
tests, an S3 store when the corpus outgrows a laptop.

Key shapes (all end in `.json` on disk; keys are relative paths):

- `sessions`   `<sid>`                   session meta (see [`astern.turns.session_meta()`](_autosummary/astern.turns.html.md#astern.turns.session_meta)) + source facts
- `turns`      `<sid>`                   the list of turn records of that session
- `findings`   `<lens>/<sid>`            the list of findings one lens produced for one session
- `ledger`     `<sid>`                   what has been analyzed, by which lens version, through which turn
- `judgments`  `<lens>/<sid>/<n>`        raw judge calls: prompt size, output, usage — the cost model’s data (the latest call from turn `n`; earlier ones from that turn are `<n>-<k>`)
- `candidates` `<candidate id>`          cross-session recurring patterns ([`astern.recurring`](_autosummary/astern.recurring.html.md#module-astern.recurring)): score, detector spec, status, issue link
- `events`     `<source>/<event id>`     records another tool delivers ([`astern.spend`](_autosummary/astern.spend.html.md#module-astern.spend) writes `spend/<time>-<scope>-<id>-<level>`)
- `levels`     `<source>/<scope>/<id>`   the level each watched thing is at, so an event is written once per crossing
- `topics`     `<topic id>`              a topic’s members, names and digest ([`astern.topics`](_autosummary/astern.topics.html.md#module-astern.topics))
- `pages`      `<topic id>`              a topic’s living page, markdown (`.md` on disk, a `str` value)

```pycon
>>> s = MemoryStore()
>>> s.sessions['abc'] = {'title': 'x'}; s.sessions['abc']['title']
'x'
```

### Functions

| [`data_dir`](_autosummary/astern.store.html.md#astern.store.data_dir)([root])   | `root` → `$ASTERN_DATA_DIR` → `~/.local/share/astern`.                                                            |
|---------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------|
| [`mk_store`](_autosummary/astern.store.html.md#astern.store.mk_store)([store])  | Resolve the `store=` seam: a [`Store`](_autosummary/astern.store.html.md#astern.store.Store), a directory, or the default. |

### Classes

| [`MemoryStore`](_autosummary/astern.store.html.md#astern.store.MemoryStore)()   | The same stores as dicts; what tests and dry runs use.         |
|------------------------------------------------------------------|----------------------------------------------------------------|
| [`Store`](_autosummary/astern.store.html.md#astern.store.Store)([root])   | The stores of `KINDS`, lazily opened under one data directory. |

### *class* astern.store.MemoryStore

Bases: [`Store`](_autosummary/astern.store.html.md#astern.store.Store)

The same stores as dicts; what tests and dry runs use.

### *class* astern.store.Store(root=data_dir())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The stores of `KINDS`, lazily opened under one data directory.

### astern.store.data_dir(root=None)

`root` → `$ASTERN_DATA_DIR` → `~/.local/share/astern`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.store.mk_store(store=None)

Resolve the `store=` seam: a [`Store`](_autosummary/astern.store.html.md#astern.store.Store), a directory, or the default.

* **Return type:**
  [`Store`](_autosummary/astern.store.html.md#astern.store.Store)


# _autosummary/astern.text_history.html.md

# astern.text_history

Which commits brought a text into a repository, and which took it out?

`git log -S<text>` answers this for one string at a time, puts the string in a process
argument (which any process listing shows), skips merges, and calls two branches one line
of history. This module reads the history once (`git log -p`) and matches in Python, so

- the text never leaves this process;
- any number of lines costs one pass;
- each commit is compared with its own parents: a text a merge merely carries over is
  credited to the commit of the side branch, and one that a merge itself drops or brings
  back is credited to the merge;
- a file that moves takes its text along, and a path is followed through its renames;
- a git failure, or output this module cannot account for, raises, since “no commit”
  would be read as an all-clear.

The history read is that of `HEAD`. Files git treats as binary are not searched, and
the answer counts them.

```pycon
>>> [n[0] for n in needles_of('short\nhello there')[0]]
['hello there']
```

### Module Attributes

| [`MIN_NEEDLE_CHARS`](_autosummary/astern.text_history.html.md#astern.text_history.MIN_NEEDLE_CHARS)   | A line shorter than this (whitespace collapsed) is in too many places to trace.   |
|---------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`MAX_NEEDLES`](_autosummary/astern.text_history.html.md#astern.text_history.MAX_NEEDLES)        | How many lines of one text are traced, longest first.                             |
| [`SCAN_SECONDS`](_autosummary/astern.text_history.html.md#astern.text_history.SCAN_SECONDS)       | How long the pass over the history may take before it is given up, loudly.        |

### Functions

| [`needles_of`](_autosummary/astern.text_history.html.md#astern.text_history.needles_of)(text, \*[, limit])                    | The lines of `text` to trace, each with its equivalent forms, and how many not.   |
|---------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`text_history`](_autosummary/astern.text_history.html.md#astern.text_history.text_history)(repo, needles, \*[, path, seconds]) | The commits that added or took out `needles`, oldest first, and what is left.     |

### Exceptions

| [`HistoryError`](_autosummary/astern.text_history.html.md#astern.text_history.HistoryError)   | The history could not be read to the end, so there is no answer.   |
|-----------------------------------------------------------------|--------------------------------------------------------------------|

### *exception* astern.text_history.HistoryError

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

The history could not be read to the end, so there is no answer.

### astern.text_history.MAX_NEEDLES *= 400*

How many lines of one text are traced, longest first.

### astern.text_history.MIN_NEEDLE_CHARS *= 8*

A line shorter than this (whitespace collapsed) is in too many places to trace.

### astern.text_history.SCAN_SECONDS *= 600.0*

How long the pass over the history may take before it is given up, loudly.

### astern.text_history.needles_of(text, `*`, limit=400)

The lines of `text` to trace, each with its equivalent forms, and how many not.

The forms are what the same line looks like inside a JSON file or a notebook, and in
the two Unicode normal forms. The second value counts the lines left out: too short,
or past `limit`.

```pycon
>>> needles_of('print("hello there")\nx = 1')
([('print("hello there")', 'print(\\"hello there\\")')], 1)
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]], [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### astern.text_history.text_history(repo, needles, `*`, path=None, seconds=600.0)

The commits that added or took out `needles`, oldest first, and what is left.

- `touched`: a row per commit, `{sha, added, removed, paths}`: how many needles it
  made present or absent, and the files it added them to;
- `introduced`: the commit that brought most of the text. A line written many times
  in the history (an import, a brace) weighs little, the earliest commit wins a tie;
- `removed`: the last commit that took out a needle that is still gone;
- `present`: how many needles are in the tree of `HEAD`;
- `also`: the other names under which the files of `path` were followed;
- `binary`: how many times a commit changed a file git treats as binary;
- `shallow`: the clone’s history is cut, so its oldest commit is credited with
  everything before it.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/astern.timeledger.html.md

# astern.timeledger

Time ledger: where the owner’s time and the agents’ time went, per bucket, over a window.

Three steps, each usable alone:

- [`activity()`](_autosummary/astern.timeledger.html.md#astern.timeledger.activity) reads transcripts (any homes, so several machines) and returns, per
  top-level session, the agent’s **active seconds** as runs of `[cwd, day, seconds]`, and
  every **owner prompt** (time, cwd, length). Active time is the sum of gaps between
  consecutive events, each gap counted only up to `idle` seconds. An owner prompt is a
  `user` line the transcript marks `origin.kind == "human"` (typed by a person, locally
  or by remote control), minus briefs another agent sent that way (`dispatch_markers`).
  Events are deduplicated by `(sessionId, uuid)` across files: a session whose repository
  moved leaves a second transcript copy holding the same events.
- [`commits()`](_autosummary/astern.timeledger.html.md#astern.timeledger.commits) reads `git log` of the repositories under a root and classes each
  commit `bot`, `others` (not the owner’s identity: collaborators in shared repos),
  `agent` (a Claude trailer or session link in the message), else `unmarked` (agents
  commit under the owner’s identity too, so unmarked is not proof of a hand commit).
  Dated by author date. `git log --all` overstates distinct changes: a branch commit later
  repeated by a squash merge counts twice.
- [`rollup()`](_autosummary/astern.timeledger.html.md#astern.timeledger.rollup) groups both by an injected `bucket(cwd) -> str | None` (see
  [`prefix_bucket()`](_autosummary/astern.timeledger.html.md#astern.timeledger.prefix_bucket)). `None` means “outside every bucket”: that time counts for the
  > session’s previous bucket (a scratchpad in `/tmp` belongs to the project that used it).

  Owner time is credited per prompt as `min(W, minutes since the previous owner prompt on
  any machine)`, so parallel sessions never double-count one person; `W` is reported for
  each of `windows` (5 minutes, with 2 and 10 as the sensitivity range).

Agent hours are session-hours, not wall-clock: parallel sessions add up. Nothing here reads
prompt text beyond its length and the dispatch markers, and nothing is written anywhere.

```pycon
>>> bucket = prefix_bucket([("t/astern", "astern"), ("t/", "tools")], root="/p")
>>> bucket("/p/t/astern/docs"), bucket("/p/t/ir"), bucket("/p/misc/x"), bucket("/tmp/s")
('astern', 'tools', 'unmapped', None)
```

### Module Attributes

| [`DISPATCH_MARKERS`](_autosummary/astern.timeledger.html.md#astern.timeledger.DISPATCH_MARKERS)   | Text that marks a prompt as a brief another agent wrote (sent through a human-kind prompt, as a spawn does): the fleet's reply contract.   |
|---------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------|
| [`UNMAPPED`](_autosummary/astern.timeledger.html.md#astern.timeledger.UNMAPPED)           | The bucket of a cwd that is inside the root but matches no rule.                                                                           |
| [`OTHER`](_autosummary/astern.timeledger.html.md#astern.timeledger.OTHER)              | The bucket of time no rule and no previous bucket claims.                                                                                  |
| [`DFLT_EXCLUDE`](_autosummary/astern.timeledger.html.md#astern.timeledger.DFLT_EXCLUDE)       | other people's histories are not the owner's work.                                                                                         |

### Functions

| [`activity`](_autosummary/astern.timeledger.html.md#astern.timeledger.activity)([home, until, idle, ...])              | Agent active time and owner prompts from the transcripts of `home` (see [`astern.sources.homes()`](_autosummary/astern.sources.html.md#astern.sources.homes); `"all"` covers every account and mirrored machine).                               |
|--------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`commit_kind`](_autosummary/astern.timeledger.html.md#astern.timeledger.commit_kind)(email, name, body, \*, owner)       | `bot`, `others`, `agent` or `unmarked`, in that order of precedence.                                                                                                                                                                                    |
| [`commits`](_autosummary/astern.timeledger.html.md#astern.timeledger.commits)(root, \*, since[, until, exclude, ...]) | Commits by author date in `[since, until)` across the repositories under `root`.                                                                                                                                                                        |
| [`is_owner_prompt`](_autosummary/astern.timeledger.html.md#astern.timeledger.is_owner_prompt)(record)                         | A prompt a person typed: `origin.kind == "human"` (not a peer message or a notification).                                                                                                                                                               |
| [`merge`](_autosummary/astern.timeledger.html.md#astern.timeledger.merge)(\*found)                                  | Several [`activity()`](_autosummary/astern.timeledger.html.md#astern.timeledger.activity) results (one per machine, e.g. run over ssh) as one.                                                                                                                                |
| [`prefix_bucket`](_autosummary/astern.timeledger.html.md#astern.timeledger.prefix_bucket)(rules, \*, root[, root_bucket])   | A bucket map from `(prefix, bucket)` rules, prefixes relative to `root`; first match wins.                                                                                                                                                              |
| [`project_bucket`](_autosummary/astern.timeledger.html.md#astern.timeledger.project_bucket)(cwd)                             | The default bucket: the cwd's own folder name (one bucket per project folder).                                                                                                                                                                          |
| [`rollup`](_autosummary/astern.timeledger.html.md#astern.timeledger.rollup)(found[, found_commits, bucket, ...])     | One row per bucket from [`activity()`](_autosummary/astern.timeledger.html.md#astern.timeledger.activity)'s result (`found`, or several merged with [`merge()`](_autosummary/astern.timeledger.html.md#astern.timeledger.merge)) and [`commits()`](_autosummary/astern.timeledger.html.md#astern.timeledger.commits). |

### astern.timeledger.DFLT_EXCLUDE *= ('forks/',)*

other people’s histories are not the owner’s work.

* **Type:**
  Repositories skipped by default

### astern.timeledger.DISPATCH_MARKERS *= ('Reply in at most five lines',)*

Text that marks a prompt as a brief another agent wrote (sent through a human-kind prompt,
as a spawn does): the fleet’s reply contract. Pass your own with `dispatch_markers=`.

### astern.timeledger.OTHER *= 'other'*

The bucket of time no rule and no previous bucket claims.

### astern.timeledger.UNMAPPED *= 'unmapped'*

The bucket of a cwd that is inside the root but matches no rule.

### astern.timeledger.activity(home=None, `*`, since, until=None, idle=300, dispatch_markers=('Reply in at most five lines',), files=None)

Agent active time and owner prompts from the transcripts of `home` (see
[`astern.sources.homes()`](_autosummary/astern.sources.html.md#astern.sources.homes); `"all"` covers every account and mirrored machine).

`since` / `until` are ISO dates or times (UTC; `until` exclusive). `files` overrides
the transcripts read (tests pass fixtures). Returns `{"since", "until", "sessions",
"prompts"}`: a session is `{"session", "home", "active": [[cwd, day, seconds], ...]}`
with consecutive events in the same cwd and day merged into one run, in order; a prompt is
`{"ts", "cwd", "chars", "session", "dispatched"}`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.timeledger.commit_kind(email, name, body, `*`, owner)

`bot`, `others`, `agent` or `unmarked`, in that order of precedence.

```pycon
>>> me = re.compile("ada", re.IGNORECASE)
>>> commit_kind("ci@x", "github-actions[bot]", "", owner=me)
'bot'
>>> commit_kind("bob@x", "Bob", "Claude-Session: x", owner=me)
'others'
>>> commit_kind("ada@x", "Ada", "fix\n\nCo-Authored-By: Claude <noreply@anthropic.com>", owner=me)
'agent'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.timeledger.commits(root, \*, since, until=None, owner, exclude=('forks/', ), depth=3, timeout=60, run=<function run>)

Commits by author date in `[since, until)` across the repositories under `root`.

`owner` is a regex (or a pattern) matched against the author’s email and name.
Repositories whose path relative to `root` starts with one of `exclude` are skipped.
Each commit is `{"hash", "date", "repo", "path", "kind"}`, once per hash.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.timeledger.is_owner_prompt(record)

A prompt a person typed: `origin.kind == "human"` (not a peer message or a notification).

```pycon
>>> is_owner_prompt({"type": "user", "origin": {"kind": "human"}, "message": {"content": "hi"}})
True
>>> is_owner_prompt({"type": "user", "origin": {"kind": "peer"}, "message": {"content": "hi"}})
False
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.timeledger.merge(\*found)

Several [`activity()`](_autosummary/astern.timeledger.html.md#astern.timeledger.activity) results (one per machine, e.g. run over ssh) as one.

Prompts seen twice (same session and time) are kept once.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.timeledger.prefix_bucket(rules, `*`, root, root_bucket='unmapped')

A bucket map from `(prefix, bucket)` rules, prefixes relative to `root`; first match wins.

A cwd outside `root` (or none) maps to `None`; `root` itself to `root_bucket`; a
cwd inside it that no rule matches to [`UNMAPPED`](_autosummary/astern.timeledger.html.md#astern.timeledger.UNMAPPED). Put longer prefixes first.
A rule matches whole path parts: `t/ast` does not match `t/astern`.

```pycon
>>> b = prefix_bucket([["a/b", "B"]], root="/r", root_bucket="lookout")
>>> b("/r"), b("/r/a/b/c"), b("/r/a/bc"), b(None)
('lookout', 'B', 'unmapped', None)
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)]

### astern.timeledger.project_bucket(cwd)

The default bucket: the cwd’s own folder name (one bucket per project folder).

```pycon
>>> project_bucket("/home/me/proj/astern"), project_bucket(None)
('astern', None)
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.timeledger.rollup(found, found_commits=(), \*, bucket=<function project_bucket>, windows=(2, 5, 10), weeks=None)

One row per bucket from [`activity()`](_autosummary/astern.timeledger.html.md#astern.timeledger.activity)’s result (`found`, or several merged with
[`merge()`](_autosummary/astern.timeledger.html.md#astern.timeledger.merge)) and [`commits()`](_autosummary/astern.timeledger.html.md#astern.timeledger.commits).

`weeks` divides the per-week columns (default: the window’s length, from `since` to
`until` or the last event).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/astern.tools.html.md

# astern.tools

The SSOT of what astern does: plain functions, JSON-able in, JSON-able dict out.

Every surface — the `astern` CLI (`cw` over `_dispatch_funcs`), a future MCP
server (`py2mcp` over string refs to these names), a skill’s prose — wraps these
functions and nothing else. Nothing here prints or exits; nothing here knows what
called it.

The one-command test of v1: `astern sync && astern report friction`.

### Module Attributes

| [`LATE_SUBAGENT_SECONDS`](_autosummary/astern.tools.html.md#astern.tools.LATE_SUBAGENT_SECONDS)   | A subagent that ends at most this long after its session keeps its family in a `--since` cut (it was still at work when the session's last turn was written).   |
|--------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------|

### Functions

| [`chat_import`](_autosummary/astern.tools.html.md#astern.tools.chat_import)([export, source, folder, complete])    | Make an assistant's chat export searchable as its home (`claude-ai`, `chatgpt` or `gemini`): `astern chat-import -e <export>`.                                                                                                     |
|-----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`chatgpt_import`](_autosummary/astern.tools.html.md#astern.tools.chatgpt_import)([export, folder])                   | Make a ChatGPT data export searchable as home `chatgpt`.                                                                                                                                                                           |
| [`claude_ai_import`](_autosummary/astern.tools.html.md#astern.tools.claude_ai_import)([export, folder])                 | Make a claude.ai data export searchable as home `claude-ai`.                                                                                                                                                                       |
| [`corrections`](_autosummary/astern.tools.html.md#astern.tools.corrections)(\*[, store, project, since_days, ...]) | Themes the user corrected in two or more sessions: rules that did not stick.                                                                                                                                                       |
| [`entire_enable`](_autosummary/astern.tools.html.md#astern.tools.entire_enable)([repo, push_sessions, ...])          | Enable the Entire CLI's Claude Code hooks in `repo`, safe by default.                                                                                                                                                              |
| [`entire_status`](_autosummary/astern.tools.html.md#astern.tools.entire_status)([repo])                              | Is Entire installed and enabled in `repo`, and is it safe? Read-only.                                                                                                                                                              |
| [`estimate`](_autosummary/astern.tools.html.md#astern.tools.estimate)(\*[, store, lens, model, home])           | Fit the cost model on what has been judged, then price what has not.                                                                                                                                                               |
| [`grep`](_autosummary/astern.tools.html.md#astern.tools.grep)(pattern, \*[, home, project, ...])            | Regex search over the raw transcripts of every home -- no sync, no index.                                                                                                                                                          |
| [`index`](_autosummary/astern.tools.html.md#astern.tools.index)([grain, store, embedder, refresh])           | Index the synced store into `ir` corpora, so `recall` can search it.                                                                                                                                                               |
| [`install_skills`](_autosummary/astern.tools.html.md#astern.tools.install_skills)(\*[, target, only, force, dry_run]) | Link the skills astern ships into an agent host (default `~/.claude`).                                                                                                                                                             |
| [`instructions`](_autosummary/astern.tools.html.md#astern.tools.instructions)(when, \*[, repo, homes, every])       | Which agent instructions existed at a date: the repo's, and each Claude home's.                                                                                                                                                    |
| [`item_stats`](_autosummary/astern.tools.html.md#astern.tools.item_stats)(records_file, \*[, by, metric, min_n])  | n, median and percentiles of `metric` per kind, from `items` output.                                                                                                                                                               |
| [`items`](_autosummary/astern.tools.html.md#astern.tools.items)(items_file, \*[, store, idle, owner_window]) | What each item of work cost in agent work: one record per item, each with its join rule.                                                                                                                                           |
| [`judge`](_autosummary/astern.tools.html.md#astern.tools.judge)([lens, session_id, max_sessions, ...])       | Run an LLM lens over the synced sessions, newest first, under the ledger.                                                                                                                                                          |
| [`lenses`](_autosummary/astern.tools.html.md#astern.tools.lenses)()                                           | The registered lenses: name, kind (H = heuristic, L = LLM-judged), version, one line.                                                                                                                                              |
| [`recall`](_autosummary/astern.tools.html.md#astern.tools.recall)(query, \*[, grains, project, ...])          | What past sessions already thought, tried and decided about `query`.                                                                                                                                                               |
| [`report`](_autosummary/astern.tools.html.md#astern.tools.report)(lens, \*[, store, project, ...])            | Cross-session report for one lens, over what has already been synced.                                                                                                                                                              |
| [`sessions`](_autosummary/astern.tools.html.md#astern.tools.sessions)(\*[, store, project, limit])              | List synced sessions, newest first, with title, project, turns, and lens coverage.                                                                                                                                                 |
| [`show`](_autosummary/astern.tools.html.md#astern.tools.show)(session_id, \*[, store, turns, from_turn])    | One session: its meta, ledger entry, and `turns` turns (prompt + summary).                                                                                                                                                         |
| [`spend`](_autosummary/astern.tools.html.md#astern.tools.spend)(\*[, store, settings, now, dry_run])         | Check recent sessions and projects against the spend thresholds (warn and hard).                                                                                                                                                   |
| [`spend_events`](_autosummary/astern.tools.html.md#astern.tools.spend_events)(\*[, store, since, limit])            | The spend events written so far, newest first (`since`: an ISO time).                                                                                                                                                              |
| [`sync`](_autosummary/astern.tools.html.md#astern.tools.sync)([home, since_days, projects, ...])            | Read new or changed transcripts into the store and run the heuristic lenses.                                                                                                                                                       |
| [`time_ledger`](_autosummary/astern.tools.html.md#astern.tools.time_ledger)(since, \*[, until, home, root, ...])   | Where the owner's time and the agents' time went, per bucket, since `since` (ISO date).                                                                                                                                            |
| [`topic_page`](_autosummary/astern.tools.html.md#astern.tools.topic_page)(topic_id, \*[, store])                  | One topic's living page (markdown), by its id or a prefix of it.                                                                                                                                                                   |
| [`topic_rename`](_autosummary/astern.tools.html.md#astern.tools.topic_rename)(topic_id, name, \*[, store])          | Name a topic; the name stays with the topic while a group still holds at least half of its sessions and no closer match claims them; a dropped topic keeps it, and gets it back when it returns ('' returns to the automatic one). |
| [`topics`](_autosummary/astern.tools.html.md#astern.tools.topics)(\*[, refresh, since, threshold, store])     | The topics past sessions (imported chats included) fall into, each with a living page: decisions, what may be open, sources.                                                                                                       |
| [`why`](_autosummary/astern.tools.html.md#astern.tools.why)(target, \*[, line, commit, store, repo, ...])  | Why does this line exist? — the commit, the session, and the turn that wrote it.                                                                                                                                                   |

### astern.tools.LATE_SUBAGENT_SECONDS *= 3600*

A subagent that ends at most this long after its session keeps its family in a
`--since` cut (it was still at work when the session’s last turn was written).

### astern.tools.chat_import(export=None, `*`, source=None, folder='~/Downloads', complete=False)

Make an assistant’s chat export searchable as its home (`claude-ai`,
`chatgpt` or `gemini`): `astern chat-import -e <export>`.

`source` names the assistant; without it, the export says which (claude.ai’s
ZIP, ChatGPT’s with `chat.html`, Google Takeout’s with Gemini’s
`MyActivity.json`); without `export` either, the newest export any of them
finds in `folder` (`~/Downloads`). Idempotent: only what changed is rewritten.
Then `astern grep ... --home all` and `astern sync` see the chats. Gemini’s
export has no conversations, so its turns are grouped into sessions by time.

A chat you deleted from claude.ai or ChatGPT stays here until you say an export is
`complete` (one ZIP, of all time, and of the only account you import here: another
account’s chats would look deleted): an export can also cover a time range or come in
several ZIPs, so a chat missing from it is only counted (`absent`). With `complete`,
those chats move to `<home>/retired/` and the next `astern sync` forgets them.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.chatgpt_import(export=None, `*`, folder='~/Downloads')

Make a ChatGPT data export searchable as home `chatgpt`.

`export`: the ZIP from ChatGPT’s Settings → Data controls → Export data, a folder
holding its `conversations.json` (or numbered parts), or that file; without one,
the newest ChatGPT export ZIP in `folder` (`~/Downloads`). Only the branch each
conversation ended on is kept, and only what the user and the assistant wrote.
Idempotent: only conversations whose `update_time` changed are rewritten. Then
`astern grep ... --home all` and `astern sync` see the chats.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.claude_ai_import(export=None, `*`, folder='~/Downloads')

Make a claude.ai data export searchable as home `claude-ai`.

`export`: the ZIP from Settings → Privacy → Export data, a folder holding it, or
`conversations.json`; without one, the newest `data-*.zip` in `folder`
(`~/Downloads`). Idempotent: only conversations whose `updated_at` changed are
rewritten. Then `astern grep ... --home all` and `astern sync` see the chats
(`sync` is what lets `recall` index them).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.corrections(`*`, store=None, project=None, since_days=None, min_sessions=2, rules=None, threshold=0.3)

Themes the user corrected in two or more sessions: rules that did not stick.

Zero tokens, over the synced turn store (`astern sync` first). `rules`: markdown
files or folders (comma-separated on the CLI); each theme is then matched to the rule
covering it, the rule is dated from git, and `recurred_after_rule` says the
correction came back after it. `threshold`: cosine similarity that makes two
corrections one theme (lower merges more).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.entire_enable(repo='.', `*`, push_sessions=False, telemetry=False, dry_run=False)

Enable the Entire CLI’s Claude Code hooks in `repo`, safe by default.

Runs `entire agent add claude-code`, then turns off Entire’s own (opt-in)
defaults unless told otherwise: `push_sessions=False` (the default here) stops
the `pre-push` hook from pushing `refs/entire/checkpoints/*` — verbatim
transcripts, absolute paths unscrubbed — to origin on every `git push`;
`telemetry=False` stops PostHog reporting. See [`astern.entire.entire_enable()`](_autosummary/astern.entire.html.md#astern.entire.entire_enable).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.entire_status(repo='.')

Is Entire installed and enabled in `repo`, and is it safe? Read-only.

See [`astern.entire.entire_status()`](_autosummary/astern.entire.html.md#astern.entire.entire_status) for the full field list, including
`risk` — set when checkpoints will be pushed on the next `git push`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.estimate(`*`, store=None, lens='synopsis', model='haiku', home=None)

Fit the cost model on what has been judged, then price what has not.

Two prices, each saying which proxy it used: the *pending* one is exact about
its input (the views are built from the store), the *corpus* one multiplies file
bytes by the measured view-chars-per-byte ratio, because a session that was
never synced has no view to measure.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.grep(pattern, `*`, home='all', project=None, since_days=None, roles='user,assistant,title', kinds='session', case_sensitive=False, k=20, context=100, max_snippets=3, sort='recent', offline=False)

Regex search over the raw transcripts of every home – no sync, no index.

The fast route for exact things (a name, an identifier, an error, a URL, a
phrase), and the one that sees a session that ended a minute ago. Matches the
conversational text only (prompt, assistant prose, titles; `roles=all` adds
tool inputs), never the raw JSON, so attachments and keys don’t produce hits.
Widen a term with alternation and stems: `'acmecorp|acme[- ]?corp|\bac\b'`.

`home` defaults to `all` (both local accounts and the mirrors of other
machines, refreshed first unless `offline`). `project` is a substring of the cwd;
`since_days` keeps recently modified transcripts; `kinds` adds `subagent`
or `workflow` transcripts; `sort` is `recent` or `hits`. Each session
carries its home (which machine/account), cwd and path; read it with
`astern show <id>` once synced, or open the path.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.index(grain='all', `*`, store=None, embedder='default', refresh=False)

Index the synced store into `ir` corpora, so `recall` can search it.

One corpus per grain (`grain='all'`: all four): `session_synopses` (one
record per session, from the `synopsis` findings), `session_turns` (one per
turn of a top-level session), `subagent_turns` (one per turn of a delegated
transcript) and `episodes` (one per run of turns on one topic, about a quarter
as many records as turns; the first build embeds them all once).
Idempotent — `ir` embeds only what changed since the last run, so this is
the natural thing to run after every `astern sync`.

`embedder` is `ir`’s spec: the default is its local `all-MiniLM-L6-v2`
(offline, no API key, no per-query cost); `light` is ir’s numpy-only
hashing embedder (no model download, much weaker semantics). Changing it
re-embeds the corpus.

Needs the optional extra: `pip install "astern[recall]"`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.install_skills(`*`, target=None, only=None, force=False, dry_run=False)

Link the skills astern ships into an agent host (default `~/.claude`).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.instructions(when, `*`, repo=None, homes=None, every=False)

Which agent instructions existed at a date: the repo’s, and each Claude home’s.

`when` is an ISO date or datetime, or a commit of the repo (the date it was committed). The
answer gives, for the repo, the commit to read and its instruction files; for each
home, a count by state and the single files (`CLAUDE.md`, settings) in full;
`--every` lists each skill, agent and hook too. Read a file as it was with
`git -C <repo> show <commit>:<path>`. `homes` is a comma-separated list of
folders (default: the local Claude homes). See [`astern.instructions`](_autosummary/astern.instructions.html.md#module-astern.instructions).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.item_stats(records_file, `*`, by=None, metric='agent_seconds', min_n=5)

n, median and percentiles of `metric` per kind, from `items` output.

A group with fewer than `min_n` joined records prints its count and no percentile.
`metric`: `agent_seconds`, `owner_minutes`, `elapsed_seconds` or `tokens`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.items(items_file, `*`, store=None, idle=300, owner_window=5)

What each item of work cost in agent work: one record per item, each with its join rule.

`items_file` is a JSON list of `{"id", "repo", "branch", "text", "merged_at",
"trailer_sessions", "commit_messages", "kind": {...}}` (from `gh` or anywhere; nothing
here calls GitHub). Sessions are joined by the commit trailer, then the branch, then an
issue number in the branch, the last two only among sessions that ran in `repo`
(`owner/name`, its address or its folder) when it is given; a `repo` that is none of
these is an error when the join needs it. An item no rule matches has `join_rule: null`.
Run `sync` first: this reads the store, never the transcripts.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.judge(lens='synopsis', session_id=None, `*`, max_sessions=None, since_days=None, projects=None, homes=None, kinds=None, model='haiku', effort=None, max_chars=None, strict_schema=False, workers=1, store=None, dry_run=False, judge_fn=None)

Run an LLM lens over the synced sessions, newest first, under the ledger.

`workers` runs that many judge calls at once (each is its own `claude`
process; a call takes 30–150 s, so a 280-session batch is hours serial and
well under one hour at 8). Every session writes only its own store keys, and
the ledger is per session, so concurrent runs never contend.

Idempotent by construction: a session this lens version already covered is
`skip` and costs nothing; a session that was resumed is `incremental` and
pays for its new turns only. `dry_run` builds every view and prices the batch
from the fitted cost model without calling the judge once — run it before a
batch, not after.

`strict_schema` (default `False`, see [`astern.judge`](_autosummary/astern.judge.html.md#module-astern.judge)) passes the
schema to the CLI as `--json-schema`; a rejected answer then costs a CLI-side
retry (the whole conversation resent). The default embeds the schema in the
prompt instead and parses loosely, trading strict validation for a predictable,
single-pass bill.

`homes` and `kinds` narrow the batch to some homes (`claude` for this
machine’s main account) and record kinds (`session` for top-level transcripts,
leaving subagents out); comma-separated, default every one.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.lenses()

The registered lenses: name, kind (H = heuristic, L = LLM-judged), version, one line.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.recall(query, `*`, grains='all', project=None, since_days=None, k=8, mode=None, store=None, all_hits=False)

What past sessions already thought, tried and decided about `query`.

Runs `ir`’s `discover` across the astern corpora and returns a
few high-precision hits, each with the `pointer` — an `astern show`
command — that fetches the full record. Reading those is the caller’s job:
a hit is an address, not an answer. One hit per session (the others it matched
are on it as `also`) unless `all_hits`.

Needs `astern index` to have run at least once.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.report(lens, `*`, store=None, project=None, since_days=None, top=20, fmt='md')

Cross-session report for one lens, over what has already been synced.

`fmt='md'` (default) puts a markdown report in `text`; `fmt='json'` puts
the same underlying aggregate dict there instead.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.sessions(`*`, store=None, project=None, limit=50)

List synced sessions, newest first, with title, project, turns, and lens coverage.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.show(session_id, `*`, store=None, turns=5, from_turn=None)

One session: its meta, ledger entry, and `turns` turns (prompt + summary).

The last `turns` turns, or, given `from_turn`, the `turns` turns starting at
that turn index (what a recall hit’s pointer names).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.spend(`*`, store=None, settings=None, now=None, dry_run=False)

Check recent sessions and projects against the spend thresholds (warn and hard).

Thresholds come from the `spend` section of the settings (`settings`: a JSON
file; default `$ASTERN_SETTINGS`, else `~/.config/astern/settings.json`; see
[`astern.spend`](_autosummary/astern.spend.html.md#module-astern.spend)). Each crossing writes one event under `<store>/events/spend/`
for a notifier to deliver, and is not repeated until its level clears.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.spend_events(`*`, store=None, since=None, limit=50)

The spend events written so far, newest first (`since`: an ISO time).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.sync(home='all', `*`, since_days=None, projects=None, max_sessions=None, kinds='session', lenses='H', force=False, offline=False, store=None)

Read new or changed transcripts into the store and run the heuristic lenses.

`home` defaults to `all`: both local accounts (`~/.claude`, `~/.claude-iq`)
and the mirrors of other machines’ homes. With `home='all'` the mirrors are
refreshed first (`xa sync`, a no-op without `xa`; `offline` skips it), so a
session on another machine is in the store after one command.

A transcript that cannot be read or parsed is skipped and named in `unreadable`, with
the reason; what the store holds of it stays, and the next sync tries it again.

Idempotent: a transcript whose size and mtime the ledger already knows is not
re-read; a lens that already covered every turn is not re-run (`force` re-runs
the lenses, never the LLM ones — those go through [`judge()`](_autosummary/astern.tools.html.md#astern.tools.judge)). `lenses` is
`'H'` (all heuristic lenses), `'none'`, or a comma-separated list of names.

`kinds` defaults to `'session'` — top-level transcripts only — on measurement,
not on principle. [`why()`](_autosummary/astern.tools.html.md#astern.tools.why) genuinely needs `'session,subagent'` (a delegating
session’s own turns never contain the code its subagents wrote), but on this
machine’s corpus (290 top-level sessions, 4547 nested transcripts, 2.1 GB of
JSONL) that is 50.7 s and a 330 MB store — 442 MB on disk, because 36,000 small
JSON files round up hard — against 7.6 s and 87 MB for sessions alone. Too big to
impose on every `sync`, so [`why()`](_autosummary/astern.tools.html.md#astern.tools.why) says when it needs it instead.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.time_ledger(since, `*`, until=None, home=None, root=None, buckets=None, owner=None, idle=300, windows='2,5,10', with_commits=True)

Where the owner’s time and the agents’ time went, per bucket, since `since` (ISO date).

`home`: the transcripts’ home(s) (`all` for every account and mirrored machine).
`root`: the projects folder; repositories under it give the commits, and `buckets`
prefixes are relative to it. `buckets`: a JSON file `{"rules": [[prefix, bucket], ...]}`
(first match wins); without one, each project folder is its own bucket. `owner`: a regex
for the owner’s commit identity (default: this machine’s git `user.name` and
`user.email`). `windows`: owner-time caps in minutes (see [`astern.timeledger`](_autosummary/astern.timeledger.html.md#module-astern.timeledger)).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.topic_page(topic_id, `*`, store=None)

One topic’s living page (markdown), by its id or a prefix of it.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.topic_rename(topic_id, name, `*`, store=None)

Name a topic; the name stays with the topic while a group still holds at least half of its sessions and no closer match claims them; a dropped topic keeps it, and gets it back when it returns (’’ returns to the automatic one). The page follows at the next `astern topics` or `astern refresh`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.topics(`*`, refresh=True, since=None, threshold=None, store=None)

The topics past sessions (imported chats included) fall into, each with a living
page: decisions, what may be open, sources. Zero tokens: it reads the `synopsis`
lens’s judgments where there are some, titles and first prompts elsewhere.

`refresh` regroups first and rewrites the page of every topic that changed (the
nightly `astern refresh` does this too); `refresh=False` lists what is stored.
`since` (an ISO date) or `threshold` (mean tf-idf cosine, default 0.2) make it a
preview: the grouping they give is returned and nothing is stored, so the stored
topics keep following the nightly run. Pages are `<data_dir>/pages/<topic id>.md`;
`astern topic-page <id>` prints one.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.why(target, `*`, line=None, commit=False, store=None, repo=None, window_days=14.0, max_hits=10, entire=True, text_file=None, no_editor=False, redacted=False)

Why does this line exist? — the commit, the session, and the turn that wrote it.

`target` is `<file>:<line>` (a file plus `--line` works too) or, with
`--commit`, a commit-ish. A target that names no readable file and *does*
resolve as a revision is read as a commit without the flag, so
`astern why 589f17a` and `astern why HEAD --commit` are the same question:
the commit’s trailer names the session, and the hits are that session’s tool
calls against the files the commit touched.

(`target` is positional and therefore required, which is why `--commit` is a
flag over it rather than an option carrying the sha: argh’s grammar — the one
`cw` reproduces — makes any parameter with a default an *option*, and
`astern why -t astern/judge.py:115` is the wrong headline.)

Two commits are reported, never one: `blame` is the last hand to touch the line
(a CI `ruff format` pass owns a lot of them) and `introduced` is the commit
whose diff first contained the text. When they differ, `introduced` is the one
whose `Claude-Session:` trailer is worth following.

`--text-file` asks about a *text* instead of a line (`-` reads it from stdin),
and `target` is then the file or folder to look under. The text need not be in the
tree any more: `commits.introduced` is the commit that added most of it (common lines
weigh less), `commits.removed` the last that took out a line that is still gone,
`commits.touched` lists them all with counts, and `in_tree_now` says how
many lines are still there. The text is matched in this process and is never an
argument of another. `--redacted` answers with lengths in place of the text, the
commit subjects, the prompts and the prose; ids, dates and paths stay.

Without a trailer, `committed_by` lists the shell calls that carry the commit’s
subject, in any session open at that moment. When no agent wrote it, `editor` says
when the text first appeared in VS Code’s local history (`--no-editor` skips it). When the commit is older
than every transcript, `notes` says so: finding no session then proves nothing.

When the Entire CLI is installed and this repo is enabled, its generation-time
answer is included verbatim under `entire`; astern’s own retroactive chain runs
either way, because Entire only speaks for work done after it was enabled.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/astern.topics.html.md

# astern.topics

Living topic pages: sessions grouped by topic, one short page each, kept current.

`recall` answers a query; nothing kept a standing page per theme across many
sessions, so a reader re-queried or reopened transcripts. [`refresh_topics()`](_autosummary/astern.topics.html.md#astern.topics.refresh_topics) groups
the top-level sessions (imported chats included) into topics and keeps one markdown
page per topic: its decisions, what may still be open, its sources. Zero tokens: it
reads what the `synopsis` lens already judged and, for a session never judged, its
title and first prompts.

- **Grouping**: average linkage over the tf-idf cosine of each session’s text (two
  groups join while their sessions are, on average, at least `threshold` alike). Single
  linkage chains sessions into one giant group. `embedder=` swaps in real embeddings,
  with a threshold on their scale. A topic needs [`MIN_MEMBERS`](_autosummary/astern.topics.html.md#astern.topics.MIN_MEMBERS) sessions.
- **A brief is not a topic**: terms in more than [`MAX_DF`](_autosummary/astern.topics.html.md#astern.topics.MAX_DF) of the sessions are left out
  (a brief every worker gets, a greeting, work words). A theme can be in more than that
  share too (the main project), and by its words alone it cannot be told from a brief in
  several wordings. Where they stand tells them apart: a brief is in the prompts, a subject
  is in the title the session was given or the goal a judge read. So a common term is kept
  when it is in one of those in [`SUBJECT_SHARE`](_autosummary/astern.topics.html.md#astern.topics.SUBJECT_SHARE) of the sessions that have it, unless
  it nearly always comes with the same word there ([`TEMPLATE_SHARE`](_autosummary/astern.topics.html.md#astern.topics.TEMPLATE_SHARE) beside it,
  [`TOGETHER_SHARE`](_autosummary/astern.topics.html.md#astern.topics.TOGETHER_SHARE) anywhere): that is a
  > stock phrase (“Fix the failing test in …”). A theme of sessions with neither, or one
  > always named by the same phrase, can still come out in pieces. Two limits the other way:
  > a few work words in ever new combinations (“X: fix test”, “X: review fix”) can group
  > sessions that say little else, and only English small words are left out, so those of
  > another language count as terms.
- **Cost**: pairs are scored through an inverted index, so pairs that share no term cost
  nothing. Over [`EXACT_UP_TO`](_autosummary/astern.topics.html.md#astern.topics.EXACT_UP_TO) sessions, pairs under [`PAIR_FLOOR`](_autosummary/astern.topics.html.md#astern.topics.PAIR_FLOOR) of
  `threshold` count as 0. Time and memory still grow with the square of the sessions
  when every session shares terms with every other: a warning says so before a grouping
  that will take long ([`SLOW_PRODUCTS`](_autosummary/astern.topics.html.md#astern.topics.SLOW_PRODUCTS)), not with `embedder=`.
- **Limits**: a session never judged is read by its title and first prompts, so
  sessions started by one templated brief can group by the brief rather than the
  subject; judged sessions group by what they were about.
- **Stable between runs**: a new group can take the id (and the name) of a stored topic
  it keeps at least [`MATCH_KEPT`](_autosummary/astern.topics.html.md#astern.topics.MATCH_KEPT) of, so a topic that grows keeps both. Ids are
  handed out over all such pairs at once, the closest (Jaccard) first, so a big topic
  that absorbs a small one keeps its own name and a dropped topic that returns whole
  gets its id back. A renamed topic left without a group then takes the free group that is
  mostly its sessions, if there is one ([`NAME_KEPT`](_autosummary/astern.topics.html.md#astern.topics.NAME_KEPT)), and remembers the sessions it
  had, so the name goes back to them when they come together again. A group that matches
  none is a new topic, under an id no stored topic has.
- **Renames survive** while the topic does: [`rename()`](_autosummary/astern.topics.html.md#astern.topics.rename) sets a topic’s `name`;
  regeneration keeps it with the id (see above) and only refreshes `auto_name` (the
  group’s commonest terms). When two topics merge, one name stays.
- **Rewritten, never appended**, and only when the page would read differently. When
  nothing the grouping reads changed, the grouping is not run at all.
- **Writing is a seam**: every page is kept in the store’s `pages`
  (`<data_dir>/pages/<topic id>.md`), and `write(topic, markdown)` is also handed
  each page that changed in the run (a publisher that needs every page reads
  `pages`). The markdown is not scrubbed: a writer that sends it off the machine
  passes it through `openloops.egress.scrub` first.

```pycon
>>> from astern.store import MemoryStore
>>> s = MemoryStore()
>>> for sid, title in [('a', 'fix the lockfile in CI'), ('b', 'CI lockfile broken again'),
...                    ('c', 'plan a trip to Lyon')]:
...     s.sessions[sid] = {'session_id': sid, 'title': title, 'kind': 'session', 'ended_at': '2026-09-01'}
>>> pages = {}
>>> out = refresh_topics(store=s, write=lambda t, md: pages.__setitem__(t['id'], md))
>>> [sorted(t['members']) for t in out['topics']]
[['a', 'b']]
>>> refresh_topics(store=s, write=lambda t, md: pages.__setitem__(t['id'], md))['rewritten']
[]
```

### Module Attributes

| [`MIN_MEMBERS`](_autosummary/astern.topics.html.md#astern.topics.MIN_MEMBERS)    | Fewer sessions than this are not a topic.                                                                                                                                                                     |
|-----------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`DFLT_THRESHOLD`](_autosummary/astern.topics.html.md#astern.topics.DFLT_THRESHOLD) | Mean tf-idf cosine at or above which two groups of sessions are one topic.                                                                                                                                    |
| [`MAX_DF`](_autosummary/astern.topics.html.md#astern.topics.MAX_DF)         | A term in more than this share of the sessions is left out of the grouping (a brief most sessions start from), unless it is their subject ([`SUBJECT_SHARE`](_autosummary/astern.topics.html.md#astern.topics.SUBJECT_SHARE))... |
| [`MIN_DF_CUT`](_autosummary/astern.topics.html.md#astern.topics.MIN_DF_CUT)     |                                                                                                                                                                                                               |
| [`SUBJECT_SHARE`](_autosummary/astern.topics.html.md#astern.topics.SUBJECT_SHARE)  | A term is the subject of the sessions that have it, not a brief's word, when this share of them has it in the title they were given or in a judged goal.                                                      |
| [`TEMPLATE_SHARE`](_autosummary/astern.topics.html.md#astern.topics.TEMPLATE_SHARE) |                                                                                                                                                                                                               |
| [`TOGETHER_SHARE`](_autosummary/astern.topics.html.md#astern.topics.TOGETHER_SHARE) | a stock phrase in several wordings.                                                                                                                                                                           |
| [`GROUPING`](_autosummary/astern.topics.html.md#astern.topics.GROUPING)       | a new one groups every store again.                                                                                                                                                                           |
| [`MATCH_KEPT`](_autosummary/astern.topics.html.md#astern.topics.MATCH_KEPT)     | A new group can take a stored topic's id only when it holds at least this share of the topic's sessions (so a topic that grows keeps its id and name); see `_match`.                                          |
| [`NAME_KEPT`](_autosummary/astern.topics.html.md#astern.topics.NAME_KEPT)      | A renamed topic no group matched keeps its name on a free group that holds this share of its sessions, when they are at least half of the group.                                                              |
| [`EXACT_UP_TO`](_autosummary/astern.topics.html.md#astern.topics.EXACT_UP_TO)    | Up to this many sessions every pair counts in the averages...                                                                                                                                                 |
| [`PAIR_FLOOR`](_autosummary/astern.topics.html.md#astern.topics.PAIR_FLOOR)     | near-exact average linkage, without every faint pair in memory.                                                                                                                                               |
| [`SLOW_PRODUCTS`](_autosummary/astern.topics.html.md#astern.topics.SLOW_PRODUCTS)  | about 1,800 sessions that all draw on one small vocabulary, half a minute.                                                                                                                                    |
| [`PAGE_FORMAT`](_autosummary/astern.topics.html.md#astern.topics.PAGE_FORMAT)    | a new one rewrites every page once.                                                                                                                                                                           |
| [`N_PROMPTS`](_autosummary/astern.topics.html.md#astern.topics.N_PROMPTS)      | How many first prompts stand for a session never judged...                                                                                                                                                    |
| [`PROMPT_CHARS`](_autosummary/astern.topics.html.md#astern.topics.PROMPT_CHARS)   |                                                                                                                                                                                                               |
| [`PAGE_ITEMS`](_autosummary/astern.topics.html.md#astern.topics.PAGE_ITEMS)     | How many items of each kind a page lists (newest sessions first).                                                                                                                                             |
| [`STATE_KEY`](_autosummary/astern.topics.html.md#astern.topics.STATE_KEY)      | The key, in the `topics` store, of what the last grouping read (not a topic).                                                                                                                                 |

### Functions

| [`page`](_autosummary/astern.topics.html.md#astern.topics.page)(topic, members, \*[, items])              | The markdown page of a topic: what it is about, decisions, what may be open, sources.                                                                                                                                                                                                                                                                                                                                                                 |
|-------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`refresh_topics`](_autosummary/astern.topics.html.md#astern.topics.refresh_topics)(\*[, store, write, since, ...]) | Group sessions into topics and rewrite the page of every topic that changed.                                                                                                                                                                                                                                                                                                                                                                          |
| [`rename`](_autosummary/astern.topics.html.md#astern.topics.rename)(topic_id, name, \*[, store])            | Name a topic, the sessions it has now; the name stays with the topic while a group still holds at least half of its sessions and no closer match claims them; when the topic splits, it stays on the part that is mostly its own ([`NAME_KEPT`](_autosummary/astern.topics.html.md#astern.topics.NAME_KEPT)) and returns to the whole when that is together again; a dropped topic keeps it, and gets it back when it returns (`''` goes back to the automatic one). |
| [`stored_topics`](_autosummary/astern.topics.html.md#astern.topics.stored_topics)(store)                           | The stored topics by id (the grouping's own state left out).                                                                                                                                                                                                                                                                                                                                                                                          |

### astern.topics.DFLT_THRESHOLD *= 0.2*

Mean tf-idf cosine at or above which two groups of sessions are one topic.

### astern.topics.EXACT_UP_TO *= 500*

Up to this many sessions every pair counts in the averages…

### astern.topics.GROUPING *= 3*

a new one groups every store again.

* **Type:**
  The grouping’s version

### astern.topics.MATCH_KEPT *= 0.5*

A new group can take a stored topic’s id only when it holds at least this share of
the topic’s sessions (so a topic that grows keeps its id and name); see `_match`.

### astern.topics.MAX_DF *= 0.4*

A term in more than this share of the sessions is left out of the grouping (a brief
most sessions start from), unless it is their subject ([`SUBJECT_SHARE`](_autosummary/astern.topics.html.md#astern.topics.SUBJECT_SHARE))…

### astern.topics.MIN_DF_CUT *= 5*

… once it is in more sessions than this (a small corpus keeps every term).

### astern.topics.MIN_MEMBERS *= 2*

Fewer sessions than this are not a topic.

### astern.topics.NAME_KEPT *= 0.3*

A renamed topic no group matched keeps its name on a free group that holds this share of
its sessions, when they are at least half of the group.

### astern.topics.N_PROMPTS *= 3*

How many first prompts stand for a session never judged…

### astern.topics.PAGE_FORMAT *= 2*

a new one rewrites every page once.

* **Type:**
  The page’s format

### astern.topics.PAGE_ITEMS *= 12*

How many items of each kind a page lists (newest sessions first).

### astern.topics.PAIR_FLOOR *= 0.25*

near-exact
average linkage, without every faint pair in memory.

* **Type:**
  … and over it, pairs this fraction of `threshold` alike or more (weaker ones count as 0)

### astern.topics.PROMPT_CHARS *= 400*

… and how much of each (a long brief should not outweigh the title).

### astern.topics.SLOW_PRODUCTS *= 8000000*

about
1,800 sessions that all draw on one small vocabulary, half a minute.

* **Type:**
  A grouping that takes more products of term weights than this is announced as slow

### astern.topics.STATE_KEY *= '_state'*

The key, in the `topics` store, of what the last grouping read (not a topic).

### astern.topics.SUBJECT_SHARE *= 0.5*

A term is the subject of the sessions that have it, not a brief’s word, when this share of
them has it in the title they were given or in a judged goal.

### astern.topics.TEMPLATE_SHARE *= 0.8*

… unless one and the same word stands next to it in this share of those titles and goals:
then it belongs to a stock phrase.

### astern.topics.TOGETHER_SHARE *= 0.9*

a stock
phrase in several wordings.

* **Type:**
  … or unless one and the same other common word is anywhere in this share of them

### astern.topics.page(topic, members, `*`, items=12)

The markdown page of a topic: what it is about, decisions, what may be open,
sources. A problem is listed as possibly open when a session left it unsolved and
no session of the topic solved it.

```pycon
>>> print(page({'id': 't-1', 'name': 'CI', 'terms': ['lockfil']},
...            [{'sid': 'abcdef123', 'title': 'Fix CI', 'home': 'claude', 'ended_at': '2026-09-01T10:00:00Z',
...              'goals': ['unred CI'], 'decisions': ['pin uv'], 'open_questions': ['flaky'], 'solved': ['flaky']}]))
# CI

1 session, last 2026-09-01. Terms: lockfil.

## Decisions

- pin uv (`abcdef12`)

## Possibly open

- none recorded

## Sources

- `abcdef12` 2026-09-01 Fix CI (claude): unred CI

`astern show <id>` opens a session.
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.topics.refresh_topics(`*`, store=None, write=None, since=None, threshold=0.2, embedder=None, min_members=2, max_df=0.4, dry_run=False)

Group sessions into topics and rewrite the page of every topic that changed.

`since` (an ISO date) keeps sessions that ended after it. Returns the topics, the
ids whose page was rewritten, and the ids that no longer have enough sessions
(`dropped`: their record is kept, marked `active: False`, so a rename survives
their return). `dry_run` groups and returns without storing or writing anything:
a one-off `since` or `threshold` would otherwise rewrite the stored topics, and
the next regular run rewrite them back. When nothing the grouping reads changed
since the last run (`skipped: True`), nothing is regrouped.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.topics.rename(topic_id, name, `*`, store=None)

Name a topic, the sessions it has now; the name stays with the topic while a group still holds at least half of its sessions and no closer match claims them; when the topic splits, it stays on the part that is mostly its own ([`NAME_KEPT`](_autosummary/astern.topics.html.md#astern.topics.NAME_KEPT)) and returns to the whole when that is together again; a dropped topic keeps it, and gets it back when it returns (`''` goes back to the automatic one). The page is rewritten at the next [`refresh_topics()`](_autosummary/astern.topics.html.md#astern.topics.refresh_topics).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.topics.stored_topics(store)

The stored topics by id (the grouping’s own state left out).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]


# _autosummary/astern.turns.html.md

# astern.turns

From raw transcript records to one record per user→assistant turn, plus session meta.

The turn record is the unit every lens works on. Its shape is the one `priv`’s
`claude_transcripts` established and `ir` indexes, extended with what the mining
lenses need and the indexer did not: the tool calls of the turn (name, a short
digest of the input, whether the result was an error), the `system` records that
fell inside the turn (`turn_duration`, `compact_boundary`), the injected (`isMeta`)
user records that did (`injected`: another session’s message, a task notification, each
with the time of the work before it), and API usage
de-duplicated by `message.id` (one API turn spans several `assistant` lines that
repeat the same `usage`; summing per line overcounts by an order of magnitude).

```pycon
>>> recs = [
...   {"type": "user", "uuid": "u1", "sessionId": "s", "cwd": "/p/x", "timestamp": "t0",
...    "message": {"role": "user", "content": "fix the bug"}},
...   {"type": "assistant", "uuid": "a1", "sessionId": "s", "message": {"id": "m1",
...    "model": "claude-x", "usage": {"input_tokens": 10, "output_tokens": 5},
...    "content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "pytest"}}]}},
...   {"type": "user", "uuid": "u2", "sessionId": "s", "message": {"role": "user",
...    "content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": True, "content": "boom"}]}},
...   {"type": "assistant", "uuid": "a2", "sessionId": "s", "message": {"id": "m2",
...    "model": "claude-x", "usage": {"input_tokens": 20, "output_tokens": 7},
...    "content": [{"type": "text", "text": "Fixed."}]}},
... ]
>>> t = list(iter_turns(recs))[0]
>>> t["index"], t["user_prompt"], t["assistant_summary"], t["n_errors"]
(0, 'fix the bug', 'Fixed.', 1)
>>> t["tools"][0]["name"], t["tools"][0]["is_error"], t["usage"]["input_tokens"]
('Bash', True, 30)
>>> t["tools"][0]["input_text"], t["tools"][0]["input_chars"]
('pytest', 6)
```

### Module Attributes

| [`WRAPPER_TAGS`](_autosummary/astern.turns.html.md#astern.turns.WRAPPER_TAGS)         | XML-ish wrapper tags the CLI logs around non-prose user lines — slash-command echoes, local-command stdout, injected reminders.                                                                        |
|-----------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`KEPT_SYSTEM_SUBTYPES`](_autosummary/astern.turns.html.md#astern.turns.KEPT_SYSTEM_SUBTYPES) | Which `system` subtypes are kept on the turn record (others are counted only).                                                                                                                         |
| [`META_TYPES`](_autosummary/astern.turns.html.md#astern.turns.META_TYPES)           | Session-level records that are worth keeping as metadata, keyed by their type.                                                                                                                         |
| [`AGENT_TOOLS`](_autosummary/astern.turns.html.md#astern.turns.AGENT_TOOLS)          | The tools that spawn a subagent, and the type Claude Code runs when a spawn names none.                                                                                                                |
| [`MAX_INPUT_TEXT_CHARS`](_autosummary/astern.turns.html.md#astern.turns.MAX_INPUT_TEXT_CHARS) | How much of a tool's full input text (a Bash command, a Write's content) to keep verbatim on the turn record.                                                                                          |
| [`BRIEF_MARKERS`](_autosummary/astern.turns.html.md#astern.turns.BRIEF_MARKERS)        | Openings and phrases that mark a "user" prompt as written by an agent or the harness, not by a person: a dispatch brief's reply contract, a relayed cross-session message, a background task's result. |
| [`WORK_SYSTEM_SUBTYPES`](_autosummary/astern.turns.html.md#astern.turns.WORK_SYSTEM_SUBTYPES) | `system` subtypes written as the turn's work ends.                                                                                                                                                     |
| [`INJECTED_TEXT_CHARS`](_autosummary/astern.turns.html.md#astern.turns.INJECTED_TEXT_CHARS)  | How much of an injected message's text a turn keeps (`_injected()`).                                                                                                                                   |
| [`TURNS_VERSION`](_autosummary/astern.turns.html.md#astern.turns.TURNS_VERSION)        | The shape of the turns [`iter_turns()`](_autosummary/astern.turns.html.md#astern.turns.iter_turns) extracts.                                                                                                         |
| [`MAX_HOOK_TEXT_CHARS`](_autosummary/astern.turns.html.md#astern.turns.MAX_HOOK_TEXT_CHARS)  | Characters of a hook's output kept on its turn record (the message the agent saw).                                                                                                                     |

### Functions

| [`agent_results`](_autosummary/astern.turns.html.md#astern.turns.agent_results)(records)                 | What a transcript says about finished or launched subagents: metadata only.                                                   |
|-----------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------|
| [`clean_prompt`](_autosummary/astern.turns.html.md#astern.turns.clean_prompt)(text)                     | Strip CLI wrapper tags (and their content) from a user line → prose only.                                                     |
| [`is_human_prompt`](_autosummary/astern.turns.html.md#astern.turns.is_human_prompt)(prompt, \*[, markers]) | Did a person write this prompt, as opposed to a dispatch brief or a relayed message?                                          |
| `is_tool_result`(msg)                                                                   |                                                                                                                               |
| [`is_user_prompt`](_autosummary/astern.turns.html.md#astern.turns.is_user_prompt)(msg)                    | A real human prompt: a `user` line that is neither meta nor a tool result.                                                    |
| [`is_work_record`](_autosummary/astern.turns.html.md#astern.turns.is_work_record)(msg)                    | Whether a record of a turn is its work: the assistant's lines, tool results, and the `system` lines written as the turn ends. |
| [`iter_turn_pairs`](_autosummary/astern.turns.html.md#astern.turns.iter_turn_pairs)(records)               | Yield `(user_prompt_record, [records of the turn])` up to the next real prompt.                                               |
| [`iter_turns`](_autosummary/astern.turns.html.md#astern.turns.iter_turns)(records)                    | Yield one JSON-able record per turn.                                                                                          |
| [`session_meta`](_autosummary/astern.turns.html.md#astern.turns.session_meta)(records)                  | Session-level facts from the non-conversational records (last occurrence wins).                                               |
| [`tool_digest`](_autosummary/astern.turns.html.md#astern.turns.tool_digest)(name, inp)                 | A short, comparable summary of a tool input: the command, the path, or the query.                                             |
| [`tool_input_text`](_autosummary/astern.turns.html.md#astern.turns.tool_input_text)(name, inp)             | The full text of a tool input worth keeping verbatim: a command, a file body.                                                 |

### astern.turns.AGENT_TOOLS *= ('Agent', 'Task')*

The tools that spawn a subagent, and the type Claude Code runs when a spawn names none.

### astern.turns.BRIEF_MARKERS *= ('Reply in at most five lines', '<task-notification', '<cross-session-message', '[Message from', 'status request from')*

Openings and phrases that mark a “user” prompt as written by an agent or the harness, not by a
person: a dispatch brief’s reply contract, a relayed cross-session message, a background
task’s result. Pass your own with `markers=`; matching is by substring on the cleaned prompt.

### astern.turns.INJECTED_TEXT_CHARS *= 300*

How much of an injected message’s text a turn keeps (`_injected()`).

### astern.turns.KEPT_SYSTEM_SUBTYPES *= ('turn_duration', 'compact_boundary', 'away_summary', 'stop_hook_summary')*

Which `system` subtypes are kept on the turn record (others are counted only).

### astern.turns.MAX_HOOK_TEXT_CHARS *= 600*

Characters of a hook’s output kept on its turn record (the message the agent saw).

### astern.turns.MAX_INPUT_TEXT_CHARS *= 20000*

How much of a tool’s full input text (a Bash command, a Write’s content) to keep
verbatim on the turn record. Big enough for real scripts, capped so one pasted
blob can’t blow up the store.

### astern.turns.META_TYPES *= ('ai-title', 'custom-title', 'agent-name', 'pr-link', 'cost-state', 'permission-mode', 'worktree-state', 'frame-link', 'bridge-session')*

Session-level records that are worth keeping as metadata, keyed by their type.

### astern.turns.TURNS_VERSION *= 4*

The shape of the turns [`iter_turns()`](_autosummary/astern.turns.html.md#astern.turns.iter_turns) extracts. Raise it when a field is added that
lenses read (2: `injected`): `astern sync` then re-reads every transcript once, even
unchanged ones, so stored turns gain the field. Re-reading itself costs no tokens (`sync`
runs only H lenses). A transcript last read by an older turn split may come back with
more turns, shifting indexes that an L lens’s `through_index` points at.

### astern.turns.WORK_SYSTEM_SUBTYPES *= ('turn_duration', 'stop_hook_summary')*

`system` subtypes written as the turn’s work ends. Others (an `away_summary`, a
`bridge_status` or `informational` line, an idle compaction) can be written when
the person comes back, hours later, so they never say when the turn ended.

### astern.turns.WRAPPER_TAGS *= ('command-name', 'command-message', 'command-args', 'local-command-stdout', 'local-command-stderr', 'local-command-caveat', 'bash-input', 'bash-stdout', 'bash-stderr', 'system-reminder', 'user-prompt-submit-hook', 'task-notification')*

XML-ish wrapper tags the CLI logs around non-prose user lines — slash-command
echoes, local-command stdout, injected reminders. Stripped from the *user prompt*
so it carries the human’s words, not tooling noise.

### astern.turns.agent_results(records)

What a transcript says about finished or launched subagents: metadata only.

Two sources, keyed by the spawning `tool_use_id`: an Agent tool result’s
`toolUseResult` (a foreground run’s totals, or a background launch’s agent id),
and a `<task-notification>` (a background run’s totals, arriving later, as a user
line or, mid-turn, as a queued-command attachment; the copies are merged; a run
continued by `SendMessage` notifies again under the same `task-id`, which is the
agent id). A note is a subagent’s when it carries a `<usage>` block, or when its
tool-use id is an Agent call of this transcript or its task id an agent this
transcript launched (a killed continuation has neither usage nor tool-use id, and its
status is still recorded), or when its task id has an agent’s shape (a nested spawn’s
failed note, which only the top level saw); a background shell’s or monitor’s note is
none of these, and is dropped. Tags are read only outside a note’s `<result>`
(`_notifications()`). The token figure is Claude Code’s own (`totalTokens` /
`subagent_tokens`): the size of the run’s *last* API call, its final context, not
what the run spent, which only the subagent’s own transcript can say.

```pycon
>>> note = ("<task-notification><task-id>a1</task-id><tool-use-id>t9</tool-use-id>"
...   "<status>completed</status><usage><subagent_tokens>120</subagent_tokens>"
...   "<tool_uses>3</tool_uses><duration_ms>4000</duration_ms></usage></task-notification>")
>>> shell = ("<task-notification><task-id>b7</task-id><tool-use-id>t5</tool-use-id>"
...   "<status>completed</status></task-notification>")
>>> recs = [{"type": "queue-operation", "operation": "enqueue", "content": note},
...         {"type": "attachment", "attachment": {"type": "queued_command", "prompt": note}},
...         {"type": "user", "message": {"content": shell}}]
>>> [(r["tool_use_id"], r["final_context_tokens"]) for r in agent_results(recs)]
[('t9', 120)]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.turns.clean_prompt(text)

Strip CLI wrapper tags (and their content) from a user line → prose only.

```pycon
>>> clean_prompt('<system-reminder>x</system-reminder> hello  world')
'hello world'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.turns.is_human_prompt(prompt, `*`, markers=('Reply in at most five lines', '<task-notification', '<cross-session-message', '[Message from', 'status request from'))

Did a person write this prompt, as opposed to a dispatch brief or a relayed message?

Spawned sessions’ first prompts and relayed messages are `user` records too; counting
them as questions inflates every question-shaped measurement (in one trial 706 regex hits
were 185 human candidates).

```pycon
>>> is_human_prompt("what is blocked right now?")
True
>>> is_human_prompt("Do X. Reply in at most five lines to boss.")
False
>>> is_human_prompt("   ")
False
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.turns.is_user_prompt(msg)

A real human prompt: a `user` line that is neither meta nor a tool result.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.turns.is_work_record(msg)

Whether a record of a turn is its work: the assistant’s lines, tool results, and
the `system` lines written as the turn ends. Hook attachments, queued or injected
(`isMeta`) prompts and other system lines are not: a resumed session files its
SessionStart hooks in the previous turn.

```pycon
>>> is_work_record({"type": "assistant"}), is_work_record({"type": "attachment"})
(True, False)
>>> is_work_record({"type": "system", "subtype": "bridge_status"})
False
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.turns.iter_turn_pairs(records)

Yield `(user_prompt_record, [records of the turn])` up to the next real prompt.

The turn’s records include assistant lines, the `tool_result` user lines that
continue the same turn, and `system` lines that fell inside it.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]]]

### astern.turns.iter_turns(records)

Yield one JSON-able record per turn. See the module docstring for the shape.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.turns.session_meta(records)

Session-level facts from the non-conversational records (last occurrence wins).

```pycon
>>> session_meta([{"type": "ai-title", "aiTitle": "Fix CI"}, {"type": "pr-link",
...   "prNumber": 3, "prUrl": "u", "prRepository": "o/r"}, {"type": "user", "sessionId": "s",
...   "cwd": "/p/x", "timestamp": "t", "version": "2.1", "message": {"content": "hi"}}])["title"]
'Fix CI'
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.turns.tool_digest(name, inp)

A short, comparable summary of a tool input: the command, the path, or the query.

```pycon
>>> tool_digest('Bash', {'command': 'ls -la'})
'ls -la'
>>> tool_digest('Edit', {'file_path': '/a/b.py', 'old_string': 'x'})
'/a/b.py'
>>> tool_digest('SendMessage', {'to': 'a', 'message': 'hi'})
'{"message": "hi", "to": "a"}'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.turns.tool_input_text(name, inp)

The full text of a tool input worth keeping verbatim: a command, a file body.

Unlike [`tool_digest()`](_autosummary/astern.turns.html.md#astern.turns.tool_digest) (a short label for display) this is uncapped source
text — a rewrites lens needs the whole script, not its first 200 chars.

```pycon
>>> tool_input_text('Bash', {'command': 'ls -la'})
'ls -la'
>>> tool_input_text('Write', {'file_path': '/tmp/x.py', 'content': 'print(1)'})
'print(1)'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/astern.views.html.md

# astern.views

The compressed markdown a judge reads instead of a transcript.

A session file here is a median 1.2 MB and 88% of it is tool I/O. A judge does not
need the tool I/O: it needs what was asked, what was done, and whether it worked.
[`session_view()`](_autosummary/astern.views.html.md#astern.views.session_view) renders that — a header, then one block per turn carrying the
human’s prompt, a one-line tool summary and the assistant’s closing text — and
guarantees a ceiling on its own size, which is what makes the cost of a batch
predictable at all.

Shrinking happens in a fixed order, and the view says what it did, because a judge
that is silently handed half a session will confidently synopsise half a session:

1. per-turn budgets are scaled down proportionally (never below `MIN_*`),
2. then middle turns are dropped, keeping the first and the last ones — the goal is
   usually stated at the start and the outcome shown at the end,
3. and an explicit `turns … omitted` line goes into the view either way.

When `prior` is given — the synopsis a previous run produced for the same session
— the view opens with a short “Previously in this session” recap and then covers
only the new turns. That is the incremental path: a resumed session pays for its
new turns only.

```pycon
>>> turns = [{'index': 0, 'timestamp': '2026-09-01T10:00:00Z', 'user_prompt': 'fix the build',
...           'assistant_full': 'Fixed it.', 'tools': [
...              {'name': 'Bash', 'digest': 'uv build', 'is_error': True},
...              {'name': 'Bash', 'digest': 'uv build', 'is_error': False}]}]
>>> v = session_view({'session_id': 'abc123', 'title': 'Build fix'}, turns)
>>> print(v)
# Session abc123 — Build fix

turns: 1 (showing 1)

### turn 0 (2026-09-01T10:00:00Z)
user: fix the build
tools: Bash×2, 1 error: Bash "uv build"
assistant: Fixed it.
>>> view_stats(v)['n_turns_shown'], view_stats(v)['n_turns_dropped']
(1, 0)
```

### Module Attributes

| [`DFLT_MAX_CHARS`](_autosummary/astern.views.html.md#astern.views.DFLT_MAX_CHARS)   | under the plan's ≤8k-per-synopsis budget with room for the schema and the system prompt.   |
|-------------------------------------------------------------------|--------------------------------------------------------------------------------------------|
| [`MIN_PROMPT_CHARS`](_autosummary/astern.views.html.md#astern.views.MIN_PROMPT_CHARS) | Floors for the proportional-shrink step.                                                   |

### Functions

| [`session_view`](_autosummary/astern.views.html.md#astern.views.session_view)(session, turns, \*[, max_chars, ...])   | A judge-sized markdown view of `turns`, never longer than `max_chars`.   |
|-------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------|
| [`tool_summary`](_autosummary/astern.views.html.md#astern.views.tool_summary)(turn, \*[, max_errors, digest_chars])   | One line for a turn's tool calls: the mix, then the errors that matter.  |
| [`view_stats`](_autosummary/astern.views.html.md#astern.views.view_stats)(text)                                     | Size and coverage of a rendered view — the cost model's cheap regressor. |

### astern.views.DFLT_MAX_CHARS *= 24000*

under
the plan’s ≤8k-per-synopsis budget with room for the schema and the system prompt.

* **Type:**
  A judge call is ~4 chars per token, so a 24k-char view is ~6k input tokens

### astern.views.MIN_PROMPT_CHARS *= 160*

Floors for the proportional-shrink step. Below these a turn stops being evidence
and becomes noise, so the next step (dropping whole turns) is the honest one.

### astern.views.session_view(session, turns, `*`, max_chars=24000, prompt_chars=1200, reply_chars=1500, prior=None)

A judge-sized markdown view of `turns`, never longer than `max_chars`.

`prior` is the previous synopsis dict for the same session; when given, the
view recaps it and `turns` should be the new turns only.

```pycon
>>> ts = [{'index': i, 'user_prompt': 'x' * 400, 'assistant_full': 'y' * 400,
...        'tools': []} for i in range(20)]
>>> v = session_view({'session_id': 's'}, ts, max_chars=2000)
>>> len(v) <= 2000, view_stats(v)['n_turns_dropped'] > 0
(True, True)
>>> 'Previously in this session' in session_view({'session_id': 's'}, ts[:1],
...                                              prior={'goal': 'ship it'})
True
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.views.tool_summary(turn, `*`, max_errors=3, digest_chars=70)

One line for a turn’s tool calls: the mix, then the errors that matter.

```pycon
>>> tool_summary({'tools': [{'name': 'Bash', 'digest': 'ls', 'is_error': False},
...                         {'name': 'Bash', 'digest': 'uv build', 'is_error': True},
...                         {'name': 'Edit', 'digest': '/a.py', 'is_error': False}]})
'Bash×2 Edit, 1 error: Bash "uv build"'
>>> tool_summary({'tools': []})
''
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.views.view_stats(text)

Size and coverage of a rendered view — the cost model’s cheap regressor.

```pycon
>>> view_stats('# Session s\n\n### turn 0\nuser: hi\n')
{'chars': 33, 'tokens_est': 8, 'n_turns_shown': 1, 'n_turns_dropped': 0}
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# ai-agents.html.md

# For AI agents

`astern` ships artifacts for coding agents alongside its code. This page lists
them, says where each lives in the repository, and points at the
machine-readable copies of this documentation.

## Skills

Skills are folders holding a `SKILL.md` (the [Agent Skills](https://agentskills.io) format): a description that tells an agent when to use it and a body with the procedure. Install one into your agent with `gh skill` (any host: `--agent claude-code`, `copilot`, `cursor`, `codex`, `gemini`), or use the copy bundled in the wheel.

### `astern-recall`

Find past Claude Code sessions, on every machine and account, and say what they decided, tried and produced. Use whenever the user refers to earlier work, however casually: “we did X”, “remember when we”, “that old session”, “the session where”, “last week/month we”, “find the work on X”, “where did we leave X”, “what did we decide about X”, “did we ever look at X”, “why did we do X that way”, “catch me up on project X”, “what happened last time”, “find that conversation”, “it was on the server / another machine” — and proactively before re-deriving a decision on a project untouched for weeks. Searches both local accounts (~/.claude, ~/.claude-iq) and mirrors of the other machines automatically: `astern grep` (regex over raw transcripts, no index, seconds) for names, identifiers and phrases, `astern recall` (ir hybrid search over the synced store) for paraphrases and decisions. Reads the hits with `astern show`; writes a briefing when asked. Read-only on the sessions.

```bash
gh skill install addaix/astern astern-recall --agent claude-code
```

Source: [`astern/data/skills/astern-recall`](https://github.com/addaix/astern/tree/HEAD/astern/data/skills/astern-recall) (bundled with the pip package).

The bundled skills are also on disk after `pip install astern`, under the package’s `data/skills/` directory; link them into an agent without network access with `skill link-skills <that directory>`.

## Instruction files

Files agents read before working in this repository.

- [`CLAUDE.md`](https://github.com/addaix/astern/tree/HEAD/CLAUDE.md): read by Claude Code

## Machine-readable documentation

This site publishes the same documentation in forms that fit an agent’s context window:

- [`llms.txt`](https://addaix.github.io/astern/llms.txt): an index of every page with a one-line description ([llms.txt](https://llmstxt.org) format)
- [`astern.md`](https://addaix.github.io/astern/astern.md): the whole documentation as one Markdown file
- `<page>.html.md`: a rendered Markdown twin of every page, advertised from each page’s `<head>` with `<link rel="alternate" type="text/markdown">`
- [`objects.inv`](https://addaix.github.io/astern/objects.inv): the Sphinx inventory: a symbol-to-URL index (`sphobjinv convert plain objects.inv -`)


# about-this-build.html.md

# About this build

This documentation was built on **2026-12-26 07:47 UTC** from commit 21857bc on branch main, for **astern 0.0.103** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.103) is behind the latest release on PyPI (0.0.104): `pip install astern` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 21857bcbf3393c4c9bd10b4329b7cd43b2d2ebd5 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/astern         |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/astern                                                                 |
| Run          | 51917279467                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 21857bcbf3393c4c9bd10b4329b7cd43b2d2ebd5 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                                         |
|---------------|-----------------------------------------|
| theme         | auto (Sphinx theme sphinxawesome_theme) |
| accent        | #006391                                 |
| api_generator | autosummary                             |
| ignore        | tests/, scrap/, examples/               |
| agent_outputs | true                                    |
| aggregates    | md                                      |
| ai_artifacts  | true                                    |

## Package on PyPI

Latest release: 0.0.104, newer than the documented version (0.0.103).

## Reproduce

```bash
git clone https://github.com/addaix/astern && cd astern
git checkout 21857bcbf3393c4c9bd10b4329b7cd43b2d2ebd5
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).


