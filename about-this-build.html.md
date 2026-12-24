# About this build

This documentation was built on **2026-12-24 13:22 UTC** from commit 4c5d86a on branch main, for **astern 0.0.87** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.87) is behind the latest release on PyPI (0.0.88): `pip install astern` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 4c5d86a5fa94fc044a1d386e9d9af407bc490125 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/astern         |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/astern                                                                 |
| Run          | 51593496520                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 4c5d86a5fa94fc044a1d386e9d9af407bc490125 (in the history of the built commit) |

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

Latest release: 0.0.88, newer than the documented version (0.0.87).

## Reproduce

```bash
git clone https://github.com/addaix/astern && cd astern
git checkout 4c5d86a5fa94fc044a1d386e9d9af407bc490125
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
