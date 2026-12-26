# astern.tools

The SSOT of what astern does: plain functions, JSON-able in, JSON-able dict out.

Every surface — the `astern` CLI (`cw` over `_dispatch_funcs`), a future MCP
server (`py2mcp` over string refs to these names), a skill’s prose — wraps these
functions and nothing else. Nothing here prints or exits; nothing here knows what
called it.

The one-command test of v1: `astern sync && astern report friction`.

### Module Attributes

| [`LATE_SUBAGENT_SECONDS`](#astern.tools.LATE_SUBAGENT_SECONDS)   | A subagent that ends at most this long after its session keeps its family in a `--since` cut (it was still at work when the session's last turn was written).   |
|--------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------|

### Functions

| [`chat_import`](#astern.tools.chat_import)([export, source, folder, complete])    | Make an assistant's chat export searchable as its home (`claude-ai`, `chatgpt` or `gemini`): `astern chat-import -e <export>`.                                                                                                     |
|-----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`chatgpt_import`](#astern.tools.chatgpt_import)([export, folder])                   | Make a ChatGPT data export searchable as home `chatgpt`.                                                                                                                                                                           |
| [`claude_ai_import`](#astern.tools.claude_ai_import)([export, folder])                 | Make a claude.ai data export searchable as home `claude-ai`.                                                                                                                                                                       |
| [`corrections`](#astern.tools.corrections)(\*[, store, project, since_days, ...]) | Themes the user corrected in two or more sessions: rules that did not stick.                                                                                                                                                       |
| [`entire_enable`](#astern.tools.entire_enable)([repo, push_sessions, ...])          | Enable the Entire CLI's Claude Code hooks in `repo`, safe by default.                                                                                                                                                              |
| [`entire_status`](#astern.tools.entire_status)([repo])                              | Is Entire installed and enabled in `repo`, and is it safe? Read-only.                                                                                                                                                              |
| [`estimate`](#astern.tools.estimate)(\*[, store, lens, model, home])           | Fit the cost model on what has been judged, then price what has not.                                                                                                                                                               |
| [`grep`](#astern.tools.grep)(pattern, \*[, home, project, ...])            | Regex search over the raw transcripts of every home -- no sync, no index.                                                                                                                                                          |
| [`index`](#astern.tools.index)([grain, store, embedder, refresh])           | Index the synced store into `ir` corpora, so `recall` can search it.                                                                                                                                                               |
| [`install_skills`](#astern.tools.install_skills)(\*[, target, only, force, dry_run]) | Link the skills astern ships into an agent host (default `~/.claude`).                                                                                                                                                             |
| [`instructions`](#astern.tools.instructions)(when, \*[, repo, homes, every])       | Which agent instructions existed at a date: the repo's, and each Claude home's.                                                                                                                                                    |
| [`item_stats`](#astern.tools.item_stats)(records_file, \*[, by, metric, min_n])  | n, median and percentiles of `metric` per kind, from `items` output.                                                                                                                                                               |
| [`items`](#astern.tools.items)(items_file, \*[, store, idle, owner_window]) | What each item of work cost in agent work: one record per item, each with its join rule.                                                                                                                                           |
| [`judge`](#astern.tools.judge)([lens, session_id, max_sessions, ...])       | Run an LLM lens over the synced sessions, newest first, under the ledger.                                                                                                                                                          |
| [`lenses`](#astern.tools.lenses)()                                           | The registered lenses: name, kind (H = heuristic, L = LLM-judged), version, one line.                                                                                                                                              |
| [`recall`](#astern.tools.recall)(query, \*[, grains, project, ...])          | What past sessions already thought, tried and decided about `query`.                                                                                                                                                               |
| [`report`](#astern.tools.report)(lens, \*[, store, project, ...])            | Cross-session report for one lens, over what has already been synced.                                                                                                                                                              |
| [`sessions`](#astern.tools.sessions)(\*[, store, project, limit])              | List synced sessions, newest first, with title, project, turns, and lens coverage.                                                                                                                                                 |
| [`show`](#astern.tools.show)(session_id, \*[, store, turns, from_turn])    | One session: its meta, ledger entry, and `turns` turns (prompt + summary).                                                                                                                                                         |
| [`spend`](#astern.tools.spend)(\*[, store, settings, now, dry_run])         | Check recent sessions and projects against the spend thresholds (warn and hard).                                                                                                                                                   |
| [`spend_events`](#astern.tools.spend_events)(\*[, store, since, limit])            | The spend events written so far, newest first (`since`: an ISO time).                                                                                                                                                              |
| [`sync`](#astern.tools.sync)([home, since_days, projects, ...])            | Read new or changed transcripts into the store and run the heuristic lenses.                                                                                                                                                       |
| [`time_ledger`](#astern.tools.time_ledger)(since, \*[, until, home, root, ...])   | Where the owner's time and the agents' time went, per bucket, since `since` (ISO date).                                                                                                                                            |
| [`topic_page`](#astern.tools.topic_page)(topic_id, \*[, store])                  | One topic's living page (markdown), by its id or a prefix of it.                                                                                                                                                                   |
| [`topic_rename`](#astern.tools.topic_rename)(topic_id, name, \*[, store])          | Name a topic; the name stays with the topic while a group still holds at least half of its sessions and no closer match claims them; a dropped topic keeps it, and gets it back when it returns ('' returns to the automatic one). |
| [`topics`](#astern.tools.topics)(\*[, refresh, since, threshold, store])     | The topics past sessions (imported chats included) fall into, each with a living page: decisions, what may be open, sources.                                                                                                       |
| [`why`](#astern.tools.why)(target, \*[, line, commit, store, repo, ...])  | Why does this line exist? — the commit, the session, and the turn that wrote it.                                                                                                                                                   |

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
`telemetry=False` stops PostHog reporting. See [`astern.entire.entire_enable()`](astern.entire.html.md#astern.entire.entire_enable).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.entire_status(repo='.')

Is Entire installed and enabled in `repo`, and is it safe? Read-only.

See [`astern.entire.entire_status()`](astern.entire.html.md#astern.entire.entire_status) for the full field list, including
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
folders (default: the local Claude homes). See [`astern.instructions`](astern.instructions.html.md#module-astern.instructions).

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

`strict_schema` (default `False`, see [`astern.judge`](astern.judge.html.md#module-astern.judge)) passes the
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
[`astern.spend`](astern.spend.html.md#module-astern.spend)). Each crossing writes one event under `<store>/events/spend/`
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
the lenses, never the LLM ones — those go through [`judge()`](#astern.tools.judge)). `lenses` is
`'H'` (all heuristic lenses), `'none'`, or a comma-separated list of names.

`kinds` defaults to `'session'` — top-level transcripts only — on measurement,
not on principle. [`why()`](#astern.tools.why) genuinely needs `'session,subagent'` (a delegating
session’s own turns never contain the code its subagents wrote), but on this
machine’s corpus (290 top-level sessions, 4547 nested transcripts, 2.1 GB of
JSONL) that is 50.7 s and a 330 MB store — 442 MB on disk, because 36,000 small
JSON files round up hard — against 7.6 s and 87 MB for sessions alone. Too big to
impose on every `sync`, so [`why()`](#astern.tools.why) says when it needs it instead.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.tools.time_ledger(since, `*`, until=None, home=None, root=None, buckets=None, owner=None, idle=300, windows='2,5,10', with_commits=True)

Where the owner’s time and the agents’ time went, per bucket, since `since` (ISO date).

`home`: the transcripts’ home(s) (`all` for every account and mirrored machine).
`root`: the projects folder; repositories under it give the commits, and `buckets`
prefixes are relative to it. `buckets`: a JSON file `{"rules": [[prefix, bucket], ...]}`
(first match wins); without one, each project folder is its own bucket. `owner`: a regex
for the owner’s commit identity (default: this machine’s git `user.name` and
`user.email`). `windows`: owner-time caps in minutes (see [`astern.timeledger`](astern.timeledger.html.md#module-astern.timeledger)).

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
