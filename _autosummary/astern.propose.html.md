# astern.propose

`propose`: triage new `recurring` candidates and file them where they belong.

A candidate list nobody reads is the same as no list. For each of the top K `new`
candidates, one headless judge call (the `judge=` seam; default Sonnet) decides:

- `component_gap`  code to write once (a function, a CLI verb, a seam);
- `setup_gap`      a skill, rule, hook or routing document failed to fire or to route;
- `inferred_rule`  a behavioural rule nobody stated (goes to a human; never installed);
- `noise`          not a pattern worth acting on. Recorded on the candidate and
  : never judged again.

The judge is tool-less (see [`astern.judge`](astern.judge.html.md#module-astern.judge)): instead of letting it explore, this
module hands it what an explorer would have fetched — the evidence turns’ text, and the
open issues of the target repository that already mention the pattern.

**One pattern, one issue.** Fingerprints differ per file shape, so one underlying pattern
can arrive as several candidates. After judging, candidates of the same kind whose
judged title, need and proposal read alike *and* that hit the same sessions, with the same
signal, kind and owning repository ([`group_alike()`](#astern.propose.group_alike): tf-idf cosine, or the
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

**Privacy.** Target repositories may be public. [`propose()`](#astern.propose.propose) sends a public, an
unverifiable or an outside repository nothing: what is meant for one is filed in
`private_repo` instead, titled `[owner/repo] ...`, for a human to promote. A body
carries `astern show` pointers and the signature because it stays private
([`render_issue()`](#astern.propose.render_issue) with `private=False` leaves them out), and every body passes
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

| [`DFLT_PRIVATE_REPO`](#astern.propose.DFLT_PRIVATE_REPO)    | private, titled `[owner/repo] ...`.                                                  |
|-----------------------------------------------------------------------|--------------------------------------------------------------------------------------|
| [`DFLT_OWNERS`](#astern.propose.DFLT_OWNERS)          | Only these owners' repositories receive a direct issue; anything else is redirected. |
| [`DFLT_MERGE_THRESHOLD`](#astern.propose.DFLT_MERGE_THRESHOLD) | Cosine (tf-idf) of the judged texts above which two candidates may be one pattern... |
| [`DFLT_MERGE_OVERLAP`](#astern.propose.DFLT_MERGE_OVERLAP)   | ...when also at least this share of the smaller one's sessions is shared...          |
| [`DFLT_MAX_GROUP`](#astern.propose.DFLT_MAX_GROUP)       | ...and a group never holds more than this many candidates.                           |

### Functions

| `build_prompt`(cand, snippets, related)                                                             |                                                                                                                                                                           |
|-----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`default_comment`](#astern.propose.default_comment)(issue_url, body)                   | Comment on an existing issue with `gh`; raises when it fails.                                                                                                             |
| `default_open_issues`(repo, terms)                                                                  |                                                                                                                                                                           |
| `default_open_mined`(repo)                                                                          |                                                                                                                                                                           |
| [`default_owner_of`](#astern.propose.default_owner_of)(store, \*[, setup_repo])          | Setup gaps and inferred rules → `setup_repo`; component gaps → the named package's checkout's remote, else the repo of the evidence sessions' dominant working directory. |
| [`default_visibility`](#astern.propose.default_visibility)(repo)                           | `'private'` only when GitHub says so; anything else (including failure) is public.                                                                                        |
| [`ge_file`](#astern.propose.ge_file)(repo, records, \*, map_dir)                | File with `ge file-batch` (idempotent through its map file); return `{key: url}`.                                                                                         |
| [`group_alike`](#astern.propose.group_alike)(items, \*[, threshold, ...])           | Group judged `(candidate, verdict)` pairs that describe one pattern.                                                                                                      |
| `marker`(candidate_id)                                                                              |                                                                                                                                                                           |
| [`propose`](#astern.propose.propose)(\*[, top_k, max_issues, model, ...])       | Judge the top `top_k` new candidates seen in at least `min_sessions` sessions; file at most `max_issues` issues.                                                          |
| [`render_anchor_comment`](#astern.propose.render_anchor_comment)(anchor, joined)              | The comment for an issue already filed: counts only, plus a marker per candidate.                                                                                         |
| [`render_issue`](#astern.propose.render_issue)(cand, verdict, \*, private[, merged]) | The record `ge file-batch` takes: key, title, body, labels.                                                                                                               |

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
