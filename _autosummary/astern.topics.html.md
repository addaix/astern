# astern.topics

Living topic pages: sessions grouped by topic, one short page each, kept current.

`recall` answers a query; nothing kept a standing page per theme across many
sessions, so a reader re-queried or reopened transcripts. [`refresh_topics()`](#astern.topics.refresh_topics) groups
the top-level sessions (imported chats included) into topics and keeps one markdown
page per topic: its decisions, what may still be open, its sources. Zero tokens: it
reads what the `synopsis` lens already judged and, for a session never judged, its
title and first prompts.

- **Grouping**: average linkage over the tf-idf cosine of each session’s text (two
  groups join while their sessions are, on average, at least `threshold` alike). Single
  linkage chains sessions into one giant group. `embedder=` swaps in real embeddings,
  with a threshold on their scale. A topic needs [`MIN_MEMBERS`](#astern.topics.MIN_MEMBERS) sessions.
- **A brief is not a topic**: terms in more than [`MAX_DF`](#astern.topics.MAX_DF) of the sessions are left out
  (a brief every worker gets, a greeting, work words). A theme can be in more than that
  share too (the main project), and by its words alone it cannot be told from a brief in
  several wordings. Where they stand tells them apart: a brief is in the prompts, a subject
  is in the title the session was given or the goal a judge read. So a common term is kept
  when it is in one of those in [`SUBJECT_SHARE`](#astern.topics.SUBJECT_SHARE) of the sessions that have it, unless
  it nearly always comes with the same word there ([`TEMPLATE_SHARE`](#astern.topics.TEMPLATE_SHARE) beside it,
  [`TOGETHER_SHARE`](#astern.topics.TOGETHER_SHARE) anywhere): that is a
  > stock phrase (“Fix the failing test in …”). A theme of sessions with neither, or one
  > always named by the same phrase, can still come out in pieces. Two limits the other way:
  > a few work words in ever new combinations (“X: fix test”, “X: review fix”) can group
  > sessions that say little else, and only English small words are left out, so those of
  > another language count as terms.
- **Cost**: pairs are scored through an inverted index, so pairs that share no term cost
  nothing. Over [`EXACT_UP_TO`](#astern.topics.EXACT_UP_TO) sessions, pairs under [`PAIR_FLOOR`](#astern.topics.PAIR_FLOOR) of
  `threshold` count as 0. Time and memory still grow with the square of the sessions
  when every session shares terms with every other: a warning says so before a grouping
  that will take long ([`SLOW_PRODUCTS`](#astern.topics.SLOW_PRODUCTS)), not with `embedder=`.
- **Limits**: a session never judged is read by its title and first prompts, so
  sessions started by one templated brief can group by the brief rather than the
  subject; judged sessions group by what they were about.
- **Stable between runs**: a new group can take the id (and the name) of a stored topic
  it keeps at least [`MATCH_KEPT`](#astern.topics.MATCH_KEPT) of, so a topic that grows keeps both. Ids are
  handed out over all such pairs at once, the closest (Jaccard) first, so a big topic
  that absorbs a small one keeps its own name and a dropped topic that returns whole
  gets its id back. A renamed topic left without a group then takes the free group that is
  mostly its sessions, if there is one ([`NAME_KEPT`](#astern.topics.NAME_KEPT)), and remembers the sessions it
  had, so the name goes back to them when they come together again. A group that matches
  none is a new topic, under an id no stored topic has.
- **Renames survive** while the topic does: [`rename()`](#astern.topics.rename) sets a topic’s `name`;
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

| [`MIN_MEMBERS`](#astern.topics.MIN_MEMBERS)    | Fewer sessions than this are not a topic.                                                                                                                                                                     |
|-----------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`DFLT_THRESHOLD`](#astern.topics.DFLT_THRESHOLD) | Mean tf-idf cosine at or above which two groups of sessions are one topic.                                                                                                                                    |
| [`MAX_DF`](#astern.topics.MAX_DF)         | A term in more than this share of the sessions is left out of the grouping (a brief most sessions start from), unless it is their subject ([`SUBJECT_SHARE`](#astern.topics.SUBJECT_SHARE))... |
| [`MIN_DF_CUT`](#astern.topics.MIN_DF_CUT)     |                                                                                                                                                                                                               |
| [`SUBJECT_SHARE`](#astern.topics.SUBJECT_SHARE)  | A term is the subject of the sessions that have it, not a brief's word, when this share of them has it in the title they were given or in a judged goal.                                                      |
| [`TEMPLATE_SHARE`](#astern.topics.TEMPLATE_SHARE) |                                                                                                                                                                                                               |
| [`TOGETHER_SHARE`](#astern.topics.TOGETHER_SHARE) | a stock phrase in several wordings.                                                                                                                                                                           |
| [`GROUPING`](#astern.topics.GROUPING)       | a new one groups every store again.                                                                                                                                                                           |
| [`MATCH_KEPT`](#astern.topics.MATCH_KEPT)     | A new group can take a stored topic's id only when it holds at least this share of the topic's sessions (so a topic that grows keeps its id and name); see `_match`.                                          |
| [`NAME_KEPT`](#astern.topics.NAME_KEPT)      | A renamed topic no group matched keeps its name on a free group that holds this share of its sessions, when they are at least half of the group.                                                              |
| [`EXACT_UP_TO`](#astern.topics.EXACT_UP_TO)    | Up to this many sessions every pair counts in the averages...                                                                                                                                                 |
| [`PAIR_FLOOR`](#astern.topics.PAIR_FLOOR)     | near-exact average linkage, without every faint pair in memory.                                                                                                                                               |
| [`SLOW_PRODUCTS`](#astern.topics.SLOW_PRODUCTS)  | about 1,800 sessions that all draw on one small vocabulary, half a minute.                                                                                                                                    |
| [`PAGE_FORMAT`](#astern.topics.PAGE_FORMAT)    | a new one rewrites every page once.                                                                                                                                                                           |
| [`N_PROMPTS`](#astern.topics.N_PROMPTS)      | How many first prompts stand for a session never judged...                                                                                                                                                    |
| [`PROMPT_CHARS`](#astern.topics.PROMPT_CHARS)   |                                                                                                                                                                                                               |
| [`PAGE_ITEMS`](#astern.topics.PAGE_ITEMS)     | How many items of each kind a page lists (newest sessions first).                                                                                                                                             |
| [`STATE_KEY`](#astern.topics.STATE_KEY)      | The key, in the `topics` store, of what the last grouping read (not a topic).                                                                                                                                 |

### Functions

| [`page`](#astern.topics.page)(topic, members, \*[, items])              | The markdown page of a topic: what it is about, decisions, what may be open, sources.                                                                                                                                                                                                                                                                                                                                                                 |
|-------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`refresh_topics`](#astern.topics.refresh_topics)(\*[, store, write, since, ...]) | Group sessions into topics and rewrite the page of every topic that changed.                                                                                                                                                                                                                                                                                                                                                                          |
| [`rename`](#astern.topics.rename)(topic_id, name, \*[, store])            | Name a topic, the sessions it has now; the name stays with the topic while a group still holds at least half of its sessions and no closer match claims them; when the topic splits, it stays on the part that is mostly its own ([`NAME_KEPT`](#astern.topics.NAME_KEPT)) and returns to the whole when that is together again; a dropped topic keeps it, and gets it back when it returns (`''` goes back to the automatic one). |
| [`stored_topics`](#astern.topics.stored_topics)(store)                           | The stored topics by id (the grouping's own state left out).                                                                                                                                                                                                                                                                                                                                                                                          |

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
most sessions start from), unless it is their subject ([`SUBJECT_SHARE`](#astern.topics.SUBJECT_SHARE))…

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

Name a topic, the sessions it has now; the name stays with the topic while a group still holds at least half of its sessions and no closer match claims them; when the topic splits, it stays on the part that is mostly its own ([`NAME_KEPT`](#astern.topics.NAME_KEPT)) and returns to the whole when that is together again; a dropped topic keeps it, and gets it back when it returns (`''` goes back to the automatic one). The page is rewritten at the next [`refresh_topics()`](#astern.topics.refresh_topics).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.topics.stored_topics(store)

The stored topics by id (the grouping’s own state left out).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]
