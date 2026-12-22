# About this build

This documentation was built on **2026-12-22 07:39 UTC** from commit cdfc146 on branch main, for **astern 0.0.76** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.76) is behind the latest release on PyPI (0.0.77): `pip install astern` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | cdfc146f5a713d45ed58053e8d0cd2afda535d3b |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/astern         |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/astern                                                                 |
| Run          | 51001931176                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | cdfc146f5a713d45ed58053e8d0cd2afda535d3b (in the history of the built commit) |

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

Latest release: 0.0.77, newer than the documented version (0.0.76).

## Reproduce

```bash
git clone https://github.com/addaix/astern && cd astern
git checkout cdfc146f5a713d45ed58053e8d0cd2afda535d3b
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
