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
([`CUES`](#astern.corrections.CUES); never a session’s first prompt, which is the task statement or a dispatch brief, unless `first_turns=True`), clusters them by *subject* (the owner rarely says “I already told you”;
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

| [`CUES`](#astern.corrections.CUES)               | a restated rule, a redirect, a complaint.                                                                   |
|---------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------|
| [`MAX_PROMPT_CHARS`](#astern.corrections.MAX_PROMPT_CHARS)   | Prompts above this length are briefs or pasted material, not corrections.                                   |
| [`MIN_PROMPT_CHARS`](#astern.corrections.MIN_PROMPT_CHARS)   | Prompts below this length carry no subject.                                                                 |
| [`BRIEF_MARKERS`](#astern.corrections.BRIEF_MARKERS)      | Dispatch briefs carry the reply contract; they are agent-written, never corrections.                        |
| [`DFLT_THRESHOLD`](#astern.corrections.DFLT_THRESHOLD)     | Cosine similarity at or above which two corrections are the same theme.                                     |
| [`DFLT_RULE_COVERAGE`](#astern.corrections.DFLT_RULE_COVERAGE) | A rule line matches a cluster when it covers at least this share of the cluster's top terms (idf-weighted). |
| [`N_THEME_TERMS`](#astern.corrections.N_THEME_TERMS)      | How many terms describe a cluster's subject.                                                                |

### Functions

| [`corrections`](#astern.corrections.corrections)(\*[, store, project, since_days, ...])   | Themes the user corrected in at least `min_sessions` distinct sessions.   |
|-------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------|
| [`is_correction`](#astern.corrections.is_correction)(prompt, \*[, cues])                    | A typed prompt that reads as a correction or a restated rule.             |
| [`match_rule`](#astern.corrections.match_rule)(theme, idf, rule_lines, \*[, coverage])   | The rule line covering most of a theme's idf weight, if it covers enough. |
| [`pairwise_similarity`](#astern.corrections.pairwise_similarity)(texts, \*[, embedder])           | `sim(i, j)`: cosine of `texts[i]` and `texts[j]`.                         |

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
