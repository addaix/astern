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

Filing is a separate step through `ge file-batch`: one batch per repository, label
`mined`, the candidate id as the idempotency key *and* as a hidden marker in the body
(so a lost map file cannot file a pattern twice). At most `max_issues` per run; the
remaining candidates stay `new` for the next run.

**Privacy.** Target repositories may be public. For a public (or unverifiable)
repository the body carries only the judge’s generic description, the scores and
`candidate <id>`: no session ids, no paths, no raw snippet. For a private repository it
also carries `astern show` pointers and the signature. Every body passes
`openloops.egress.scrub` (home paths rewritten, credentials raise).

Seams (keyword arguments): `judge`, `file` (a callable `(repo, records) -> {key: url}`),
`visibility` (a callable `repo -> 'public'|'private'`), `owner_of` (a callable
`(kind, verdict, candidate) -> repo`), `open_issues` (a callable
`(repo, terms) -> [str]`).

```pycon
>>> classify_prompt_key = 'x'
>>> marker('rewrite-abc')
'<!-- astern-candidate:rewrite-abc -->'
```

### Module Attributes

| [`DFLT_PRIVATE_REPO`](#astern.propose.DFLT_PRIVATE_REPO)   | private, titled `[owner/repo] ...`.                                                  |
|----------------------------------------------------------------------|--------------------------------------------------------------------------------------|
| [`DFLT_OWNERS`](#astern.propose.DFLT_OWNERS)         | Only these owners' repositories receive a direct issue; anything else is redirected. |

### Functions

| `build_prompt`(cand, snippets, related)                                                       |                                                                                                                                                                           |
|-----------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `default_open_issues`(repo, terms)                                                            |                                                                                                                                                                           |
| `default_open_mined`(repo)                                                                    |                                                                                                                                                                           |
| [`default_owner_of`](#astern.propose.default_owner_of)(store, \*[, setup_repo])    | Setup gaps and inferred rules → `setup_repo`; component gaps → the named package's checkout's remote, else the repo of the evidence sessions' dominant working directory. |
| [`default_visibility`](#astern.propose.default_visibility)(repo)                     | `'private'` only when GitHub says so; anything else (including failure) is public.                                                                                        |
| [`ge_file`](#astern.propose.ge_file)(repo, records, \*, map_dir)          | File with `ge file-batch` (idempotent through its map file); return `{key: url}`.                                                                                         |
| `marker`(candidate_id)                                                                        |                                                                                                                                                                           |
| [`propose`](#astern.propose.propose)(\*[, top_k, max_issues, model, ...]) | Judge the top `top_k` new candidates; file at most `max_issues` issues.                                                                                                   |
| [`render_issue`](#astern.propose.render_issue)(cand, verdict, \*, private)     | The record `ge file-batch` takes: key, title, body, labels.                                                                                                               |

### astern.propose.DFLT_OWNERS *= ('thorwhalen', 'reeleehq', 'i2mint', 'otosense', 'addaix', 'Trufflepig-Travel')*

Only these owners’ repositories receive a direct issue; anything else is redirected.

### astern.propose.DFLT_PRIVATE_REPO *= 'thorwhalen/_private-issues'*

private, titled `[owner/repo] ...`.

* **Type:**
  Where a finding about a public or foreign repository goes instead

### astern.propose.default_owner_of(store, , setup_repo='thorwhalen/my_skills')

Setup gaps and inferred rules → `setup_repo`; component gaps → the named package’s
checkout’s remote, else the repo of the evidence sessions’ dominant working directory.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)

### astern.propose.default_visibility(repo)

`'private'` only when GitHub says so; anything else (including failure) is public.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.propose.ge_file(repo, records, , map_dir)

File with `ge file-batch` (idempotent through its map file); return `{key: url}`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.propose.propose(\*, top_k=10, max_issues=5, model='sonnet', dry_run=False, setup_repo='thorwhalen/my_skills', private_repo='thorwhalen/_private-issues', owners=('thorwhalen', 'reeleehq', 'i2mint', 'otosense', 'addaix', 'Trufflepig-Travel'), min_sessions=5, per_repo=3, open_mined_limit=10, store=None, judge=None, file=None, visibility=<function default_visibility>, owner_of=None, open_issues=<function default_open_issues>, open_mined=None)

Judge the top `top_k` new candidates; file at most `max_issues` issues.

Backpressure instead of a bare cap: a candidate needs `min_sessions`; at most
`per_repo` issues per repository per run; no filing into a repository already
holding `open_mined_limit` open `mined` issues. A repository that is public, or
owned outside `owners`, receives nothing: the issue goes to `private_repo`
titled `[owner/repo] ...` with the full evidence, for a human to promote.

`dry_run` judges and writes the records but files nothing and marks nothing filed
(noise verdicts are still recorded: they cost tokens and are not worth buying twice).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### astern.propose.render_issue(cand, verdict, , private)

The record `ge file-batch` takes: key, title, body, labels. Scrubbed.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)
