# About this build

This documentation was built on **2026-12-24 10:09 UTC** from commit 0f88667 on branch main, for **astern 0.0.83** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.83) is behind the latest release on PyPI (0.0.84): `pip install astern` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 0f886673edb5cf86ecb158bbe37784139a92521c |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/astern         |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/astern                                                                 |
| Run          | 51562275798                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 0f886673edb5cf86ecb158bbe37784139a92521c (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                                         |
|---------------|-----------------------------------------|
| theme         | auto (Sphinx theme sphinxawesome_theme) |
| accent        | #006391                                 |
| api_generator | autosummary                             |
| ignore        | tests/, scrap/, examples/               |
| agent_outputs | true                                    |
| aggregates    | md                                      |
| ai_artifacts  | true                                    |

## Package on PyPI

Latest release: 0.0.84, newer than the documented version (0.0.83).

## Reproduce

```bash
git clone https://github.com/addaix/astern && cd astern
git checkout 0f886673edb5cf86ecb158bbe37784139a92521c
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
