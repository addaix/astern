# About this build

This documentation was built on **2026-12-21 21:28 UTC** from commit 625f0a0 on branch main, for **astern 0.0.63** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.63) is behind the latest release on PyPI (0.0.64): `pip install astern` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 625f0a009c94ca156ffaa54cb94ad7227dc1c0ca |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/astern         |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/astern                                                                 |
| Run          | 50902983500                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 625f0a009c94ca156ffaa54cb94ad7227dc1c0ca (in the history of the built commit) |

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

Latest release: 0.0.64, newer than the documented version (0.0.63).

## Reproduce

```bash
git clone https://github.com/addaix/astern && cd astern
git checkout 625f0a009c94ca156ffaa54cb94ad7227dc1c0ca
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
