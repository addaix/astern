# About this build

This documentation was built on **2026-12-22 00:29 UTC** from commit 488b4cb on branch main, for **astern 0.0.68** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.68) is behind the latest release on PyPI (0.0.69): `pip install astern` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 488b4cb90610ac06ef18ff0a46e16415bbe59b3b |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/astern         |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/astern                                                                 |
| Run          | 50935171797                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 488b4cb90610ac06ef18ff0a46e16415bbe59b3b (in the history of the built commit) |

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

Latest release: 0.0.69, newer than the documented version (0.0.68).

## Reproduce

```bash
git clone https://github.com/addaix/astern && cd astern
git checkout 488b4cb90610ac06ef18ff0a46e16415bbe59b3b
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
