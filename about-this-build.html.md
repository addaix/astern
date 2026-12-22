# About this build

This documentation was built on **2026-12-22 00:11 UTC** from commit 7f0c0fa on branch main, for **astern 0.0.67** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.67) is ahead of the latest release on PyPI (0.0.66): these docs describe unreleased code.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 7f0c0faf2b9dd82ce456742fda822944c96ed359 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/astern         |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/astern                                                                 |
| Run          | 50932151854                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 7f0c0faf2b9dd82ce456742fda822944c96ed359 (in the history of the built commit) |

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

Latest release: 0.0.66, older than the documented version (0.0.67).

## Reproduce

```bash
git clone https://github.com/addaix/astern && cd astern
git checkout 7f0c0faf2b9dd82ce456742fda822944c96ed359
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
