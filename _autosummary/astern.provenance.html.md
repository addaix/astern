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
   two, and [`astern.turns.session_meta()`](astern.turns.html.md#astern.turns.session_meta) keeps it as `bridge_session_id`.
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

| [`WRITE_TOOLS`](#astern.provenance.WRITE_TOOLS)          | The tools whose `input_text` can carry a line of source, best first.                   |
|-----------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`PROMPT_CHARS`](#astern.provenance.PROMPT_CHARS)         | How much of the turn's prose to carry back, per the answer's contract.                 |
| [`MIN_NEEDLE_CHARS`](#astern.provenance.MIN_NEEDLE_CHARS)     | A line shorter than this matches too much to be evidence of anything.                  |
| [`MIN_PATH_CHARS`](#astern.provenance.MIN_PATH_CHARS)       | The same floor for a *path* needle, which is specific at a length a line is not.       |
| [`MIN_SUBJECT_CHARS`](#astern.provenance.MIN_SUBJECT_CHARS)    | A commit subject shorter than this is shared by too many commits.                      |
| [`COMMIT_SLACK_MINUTES`](#astern.provenance.COMMIT_SLACK_MINUTES) | A commit is dated within its session's records, give or take a clock.                  |
| [`AFTER_COMMIT`](#astern.provenance.AFTER_COMMIT)         | A line is written before its commit, give or take a day (an author date can be older). |
| [`MIN_LOOSE_LETTERS`](#astern.provenance.MIN_LOOSE_LETTERS)    | How many letters a line needs for its digits to be safely ignored.                     |

### Functions

| [`blame_commit`](#astern.provenance.blame_commit)(repo, rel_path, line)                 | The sha of the commit that last touched `line` (`''` when blame fails).                                                                                                                          |
|-----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`bridge_key`](#astern.provenance.bridge_key)(raw)                                    | The comparable half of a bridge id: `cse_01AB` and `session_01AB` agree.                                                                                                                         |
| [`changed_files`](#astern.provenance.changed_files)(repo, sha)                           | The paths one commit touched.                                                                                                                                                                    |
| [`commit_record`](#astern.provenance.commit_record)(repo, sha)                           | One commit as `{sha, short_sha, subject, author, date, session_id}`.                                                                                                                             |
| [`committed_by`](#astern.provenance.committed_by)(store, commit, session_ids)           | Shell calls that carry a commit's subject: who typed the commit, or its PR title.                                                                                                                |
| [`entire_available`](#astern.provenance.entire_available)(repo)                             | Is the `entire` binary on PATH *and* enabled in this repo?                                                                                                                                       |
| [`entire_why`](#astern.provenance.entire_why)(repo, rel_path, line, \*[, timeout])    | `entire why <file>:<line> --json`, verbatim; `None` when unavailable.                                                                                                                            |
| [`introducing_commit`](#astern.provenance.introducing_commit)(repo, rel_path, text)           | The oldest commit whose diff changed the count of `text` in `rel_path`.                                                                                                                          |
| [`iter_hits`](#astern.provenance.iter_hits)(store, session_ids, text, \*[, ...])     | Every tool call in those sessions whose input text contains `text`.                                                                                                                              |
| [`line_text`](#astern.provenance.line_text)(repo, rel_path, line)                    | Line `line` of the working-tree file (1-based), or `''`.                                                                                                                                         |
| [`loose`](#astern.provenance.loose)(text)                                        | [`normalize()`](#astern.provenance.normalize), then flatten quote style and every integer literal.                                                                                |
| [`n_calls`](#astern.provenance.n_calls)(hits)                                      | How many tool calls the hits come from, at least: a call that matches several of the lines, or of the files, asked about is a hit for each, and two edits of one file in one turn look the same. |
| [`normalize`](#astern.provenance.normalize)(text)                                    | Collapse every run of whitespace, so indentation and reflow stop mattering.                                                                                                                      |
| [`rank_hits`](#astern.provenance.rank_hits)(hits)                                    | Best evidence first: an exact match, from a writing tool, earliest in time.                                                                                                                      |
| [`redact`](#astern.provenance.redact)(result, \*[, forms])                        | `why`'s answer without the text, the subjects, the prompts or the prose.                                                                                                                         |
| [`repo_root`](#astern.provenance.repo_root)(path)                                    | The work tree containing `path` (a file or a directory), or `None`.                                                                                                                              |
| [`session_id_from_trailer`](#astern.provenance.session_id_from_trailer)(message)                   | The claude.ai session id in a commit message's `Claude-Session:` trailer.                                                                                                                        |
| [`sessions_for_bridge`](#astern.provenance.sessions_for_bridge)(store, bridge_id)              | Local session ids whose `bridge_session_id` is the trailer's claude.ai id.                                                                                                                       |
| [`sessions_in_repo`](#astern.provenance.sessions_in_repo)(store, repo, \*[, around, ...])   | Session ids whose `cwd` is inside `repo`, optionally near a commit date: those open at any time from `window_days` before it to a day after it, however long they went on.                       |
| [`sessions_open_at`](#astern.provenance.sessions_open_at)(store, when, \*[, slack_minutes]) | Sessions of any folder whose first and last records surround `when`.                                                                                                                             |
| [`store_span`](#astern.provenance.store_span)(store)                                  | When the store's first session started and its last one ended (ISO, or `None`).                                                                                                                  |
| [`with_subagents`](#astern.provenance.with_subagents)(store, session_ids)                 | `session_ids` plus every stored transcript nested under one of them.                                                                                                                             |
| [`written_by_then`](#astern.provenance.written_by_then)(hits, when)                        | The hits that can have written a commit of `when`: not those of a later turn, which a session that went on after it holds too.                                                                   |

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
and then [`loose()`](#astern.provenance.loose) (`match='loose'`), so a reformatted or renumbered line is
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

[`normalize()`](#astern.provenance.normalize), then flatten quote style and every integer literal.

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
