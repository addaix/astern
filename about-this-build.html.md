# About this build

This documentation was built on **2026-12-25 21:01 UTC** from commit 7f6b3cc on branch main, for **astern 0.0.93** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.93) is behind the latest release on PyPI (0.0.94): `pip install astern` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 7f6b3cc80faeeb7f00fb5db3cc7d4549aff9fee7 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/astern         |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/astern                                                                 |
| Run          | 51847210496                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 7f6b3cc80faeeb7f00fb5db3cc7d4549aff9fee7 (in the history of the built commit) |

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

Latest release: 0.0.94, newer than the documented version (0.0.93).

## Reproduce

```bash
git clone https://github.com/addaix/astern && cd astern
git checkout 7f6b3cc80faeeb7f00fb5db3cc7d4549aff9fee7
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
