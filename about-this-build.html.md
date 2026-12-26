# About this build

This documentation was built on **2026-12-26 07:08 UTC** from commit ed4a191 on branch main, for **astern 0.0.98** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | ed4a1918f9e69e31d52545182d015d2cf1524d04 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/astern         |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/astern                                                                 |
| Run          | 51913269312                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | ed4a1918f9e69e31d52545182d015d2cf1524d04 (in the history of the built commit) |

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

Latest release: 0.0.98, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/addaix/astern && cd astern
git checkout ed4a1918f9e69e31d52545182d015d2cf1524d04
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
