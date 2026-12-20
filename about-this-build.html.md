# About this build

This documentation was built on **2026-12-20 16:21 UTC** from commit 31f9861 on branch main, for **astern 0.0.56** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.56) is behind the latest release on PyPI (0.0.57): `pip install astern` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 31f986132af3d19f8b057979d1ad540f4073dd92 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/astern         |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/astern                                                                 |
| Run          | 50649379262                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 31f986132af3d19f8b057979d1ad540f4073dd92 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.26  |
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

Latest release: 0.0.57, newer than the documented version (0.0.56).

## Reproduce

```bash
git clone https://github.com/addaix/astern && cd astern
git checkout 31f986132af3d19f8b057979d1ad540f4073dd92
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
