# About this build

This documentation was built on **2026-12-26 07:47 UTC** from commit 21857bc on branch main, for **astern 0.0.103** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.103) is behind the latest release on PyPI (0.0.104): `pip install astern` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 21857bcbf3393c4c9bd10b4329b7cd43b2d2ebd5 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/astern         |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/astern                                                                 |
| Run          | 51917279467                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 21857bcbf3393c4c9bd10b4329b7cd43b2d2ebd5 (in the history of the built commit) |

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

Latest release: 0.0.104, newer than the documented version (0.0.103).

## Reproduce

```bash
git clone https://github.com/addaix/astern && cd astern
git checkout 21857bcbf3393c4c9bd10b4329b7cd43b2d2ebd5
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
