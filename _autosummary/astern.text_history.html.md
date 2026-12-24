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

| [`MIN_NEEDLE_CHARS`](#astern.text_history.MIN_NEEDLE_CHARS)   | A line shorter than this (whitespace collapsed) is in too many places to trace.   |
|---------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`MAX_NEEDLES`](#astern.text_history.MAX_NEEDLES)        | How many lines of one text are traced, longest first.                             |
| [`SCAN_SECONDS`](#astern.text_history.SCAN_SECONDS)       | How long the pass over the history may take before it is given up, loudly.        |

### Functions

| [`needles_of`](#astern.text_history.needles_of)(text, \*[, limit])                    | The lines of `text` to trace, each with its equivalent forms, and how many not.   |
|---------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`text_history`](#astern.text_history.text_history)(repo, needles, \*[, path, seconds]) | The commits that added or took out `needles`, oldest first, and what is left.     |

### Exceptions

| [`HistoryError`](#astern.text_history.HistoryError)   | The history could not be read to the end, so there is no answer.   |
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
