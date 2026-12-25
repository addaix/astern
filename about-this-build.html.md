# About this build

This documentation was built on **2026-12-25 21:31 UTC** from commit ca30b95 on branch main, for **astern 0.0.97** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.97) is ahead of the latest release on PyPI (0.0.96): these docs describe unreleased code.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | ca30b9545d18c0e1ac526a21738b9f3c170b2c73 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/astern         |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/astern                                                                 |
| Run          | 51850708104                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | ca30b9545d18c0e1ac526a21738b9f3c170b2c73 (in the history of the built commit) |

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

Latest release: 0.0.96, older than the documented version (0.0.97).

## Reproduce

```bash
git clone https://github.com/addaix/astern && cd astern
git checkout ca30b9545d18c0e1ac526a21738b9f3c170b2c73
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
