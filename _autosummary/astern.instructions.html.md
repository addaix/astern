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

| [`REPO_INSTRUCTIONS`](#astern.instructions.REPO_INSTRUCTIONS)   | What a repository can hold that instructs a coding agent (git pathspecs).   |
|----------------------------------------------------------------------|-----------------------------------------------------------------------------|
| [`HOME_FILES`](#astern.instructions.HOME_FILES)          | The home's single files, and its folders of installed primitives.           |

### Functions

| [`commit_dated`](#astern.instructions.commit_dated)(repo, revision)                  | `{commit, date}` of a revision, dated by when it was committed.                                            |
|------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------|
| [`count_states`](#astern.instructions.count_states)(rows)                            | `{kind: {state: n}}`, the summary of [`home_instructions()`](#astern.instructions.home_instructions). |
| [`home_instructions`](#astern.instructions.home_instructions)(home, when)                 | The state at `when` of each primitive installed in one Claude home.                                        |
| [`parse_when`](#astern.instructions.parse_when)(when)                              | An aware datetime; a bare date means the end of that day, UTC.                                             |
| [`repo_instructions`](#astern.instructions.repo_instructions)(repo, when, \*[, revision]) | The instruction files in `repo`'s tree at `when`, with the commit to read.                                 |

### astern.instructions.HOME_FILES *= ('CLAUDE.md', 'settings.json', 'settings.local.json')*

The home’s single files, and its folders of installed primitives.

### astern.instructions.REPO_INSTRUCTIONS *= (':(glob)\*\*/CLAUDE.md', ':(glob)\*\*/CLAUDE.local.md', ':(glob)\*\*/AGENTS.md', ':(glob)\*\*/GEMINI.md', '.claude', '.cursor/rules', '.cursorrules', '.github/copilot-instructions.md', '.github/instructions', '.mcp.json')*

What a repository can hold that instructs a coding agent (git pathspecs).

### astern.instructions.commit_dated(repo, revision)

`{commit, date}` of a revision, dated by when it was committed.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.instructions.count_states(rows)

`{kind: {state: n}}`, the summary of [`home_instructions()`](#astern.instructions.home_instructions).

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
