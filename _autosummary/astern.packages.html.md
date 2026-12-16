# astern.packages

The package universe: which repositories exist, what they ship, and how a path maps to one.

A seam for lenses that need to say *which package* something touched (`astern.lenses.reach`).
[`Universe`](#astern.packages.Universe) is plain data (package roots with their console scripts and importable
names, plus the skills, subagents and MCP servers each package serves); anything can build one.
[`discover_universe()`](#astern.packages.discover_universe) is the default builder: git repositories under the projects
folder (`$PP`), the scripts of their `pyproject.toml` / `package.json`, and the skills
and agents linked from the Claude home. A lens takes `packages=` (a [`Universe`](#astern.packages.Universe), or a
zero-argument callable returning one) and never reads a manifest itself.

Paths are compared after [`normalize()`](#astern.packages.normalize), which rewrites every machine’s project root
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

| [`SKIP_DIRS`](#astern.packages.SKIP_DIRS)      | Folders never searched for repositories.                              |
|-----------------------------------------------------------------|-----------------------------------------------------------------------|
| [`MAX_ROOT_PARTS`](#astern.packages.MAX_ROOT_PARTS) | Deepest package root, in path parts below `$PP` (`i/o/pkg` is three). |

### Functions

| [`default_universe`](#astern.packages.default_universe)()                              | [`discover_universe()`](#astern.packages.discover_universe) with the environment's folders, once per process.            |
|--------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------|
| [`discover_universe`](#astern.packages.discover_universe)([pp, claude_home, max_depth]) | Build a [`Universe`](#astern.packages.Universe) from the git repositories under `pp` (`$PP`) and a Claude home. |
| [`normalize`](#astern.packages.normalize)(text)                                 | Rewrite every machine's projects folder to `$PP` (see the module docstring).                                                      |

### Classes

| [`Package`](#astern.packages.Package)(name, root[, scripts, modules])   | One repository: `root` is relative to `$PP` (`t/astern`).                   |
|--------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------|
| [`Universe`](#astern.packages.Universe)([packages, skills, agents, mcp]) | The packages, and which package serves each skill, subagent and MCP server. |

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

[`discover_universe()`](#astern.packages.discover_universe) with the environment’s folders, once per process.

* **Return type:**
  [`Universe`](#astern.packages.Universe)

### astern.packages.discover_universe(pp=None, `*`, claude_home=None, max_depth=3)

Build a [`Universe`](#astern.packages.Universe) from the git repositories under `pp` (`$PP`) and a Claude home.

Skills and subagents come from each repository’s `skills/` and `.claude/skills/` and
`agents/`, and from the Claude home’s `skills/` and `agents/` entries, which are
usually links into a repository (their real path decides the owner).

* **Return type:**
  [`Universe`](#astern.packages.Universe)

### astern.packages.normalize(text)

Rewrite every machine’s projects folder to `$PP` (see the module docstring).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
