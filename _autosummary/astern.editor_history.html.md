# astern.editor_history

When did a text first appear in a file, according to the editor’s own history?

Some code never passed through an agent: it was typed, or pasted, in an editor. Then no
transcript holds it, and git only knows the day it was committed. VS Code (and its forks)
keep a *local history*: a copy of the file at each save, with a label naming what made
the save. An AI edit is labelled (`Chat Edit: '<prompt>'`); an ordinary save is not.

That makes it a second witness for [`astern.tools.why()`](astern.tools.html.md#astern.tools.why), in both directions: it can
date a text to before its first commit (even in another folder, outside any repository),
and it can say whether an AI edit wrote it. The editor prunes this history (by default,
50 entries a file), so finding nothing here proves nothing.

```pycon
>>> label_kind(None), label_kind("Chat Edit: 'add a test'"), label_kind('undoRedo.source')
('save', 'Chat Edit', 'undoRedo.source')
```

### Module Attributes

| [`EDITORS`](#astern.editor_history.EDITORS)            | The application folders whose `User/History` is read, in this order.   |
|---------------------------------------------------------------------|------------------------------------------------------------------------|
| [`MAX_SNAPSHOT_BYTES`](#astern.editor_history.MAX_SNAPSHOT_BYTES) | it is a dataset, not source.                                           |

### Functions

| [`default_history_dirs`](#astern.editor_history.default_history_dirs)()                             | The local-history folder of each installed editor, on this platform.               |
|-----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------|
| [`first_seen`](#astern.editor_history.first_seen)(needles, \*, filenames[, history_dirs]) | Every file with one of these names whose saved copies hold a needle, oldest first. |
| [`label_kind`](#astern.editor_history.label_kind)(source)                                 | What made a save, without the prompt an AI edit's label carries.                   |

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
