"""An issue is a candidate's own only when it holds the marker as ``propose`` writes it."""

import time

import pytest

from astern import propose as P

ID, OTHER = "rewrite-0123456789", "error-0123456789"
M = P.marker(ID)
BY = "_Filed by `astern propose` (component gap): why_"


@pytest.mark.parametrize(
    "body, own",
    [
        (M, True),
        (f"text\n\n_Filed by x_\n{M}\n{P.marker(OTHER)}", True),
        (f"text\r\n{M}\r\n", True),
        (f"```py\ncode\n```\n{M}", True),
        (f"half a fence\n```py\nnever closed\n{M}", True),
        (f"```one line``` of code\n{M}\n```\nmore\n```", True),
        (f"````\n```\ninner\n````\n{M}", True),
        (f"quoted `{M}` in a sentence", False),
        (f"> {M}", False),
        (f"    {M}", False),
        (f"```\n{M}\n```", False),
        (f"text\n```html\nx\n{M}\n```\nmore", False),
        (f"```\r\n{M}\r\n```\r\n", False),
        (f"~~~\n```\n{M}\n~~~", False),
        (f"````\n```\n{M}\n````", False),
        # edited by hand: half a fence above our lines, and a block added below them
        (f"do\n```py\nx\n\n{BY}\n{M}\n\n```\nlog\n```", True),
        (f"{BY}\n{M} still happens", True),
        (f"{BY}\n   {M}", True),
        (f"{BY} {M}", True),
        (f"{BY}\n{P.marker(OTHER)} {M}", True),
        # a block that a list item opens
        (f"- ```\n  {M}\n  ```", False),
        (f"1. ```\n   {BY}\n   {M}\n   ```\nmore", False),
        (f"- a point\n- ```\n  code\n  ```\n{BY}\n{M}", True),
        # quoted whole in a block, alone or before another block
        (f"see\n```\n{BY}\n{M}\n```", False),
        (f"see\n```\n{BY}\n{M}\n```\n```\nlog\n```", False),
        (f"see\n~~~ `a`\n{BY}\n{M}\n~~~", False),
        (P.marker(OTHER), False),
        ("", False),
    ],
)
def test_a_marker_counts_on_a_line_of_its_own_outside_code(monkeypatch, body, own):
    issue = {"number": 7, "title": "T", "body": body}
    monkeypatch.setattr(P, "_gh_json", lambda *a: [issue])
    lines = P.default_open_issues("o/r", [ID])
    assert lines == ([f"#7 T {ID}"] if own else ["#7 T"])
    url = "https://github.com/o/r/issues/7"
    assert P._issue_of(ID, "o/r", lines) == (url if own else None)


@pytest.mark.parametrize("line", ["```a ", "~", "~~~", "`" * 9, "- " * 99])
def test_a_long_body_of_open_fences_is_read_fast(line):
    body = "\n".join([line] * (65_000 // len(line))) + f"\n{M}"
    start = time.perf_counter()
    P._has_marker(body, ID)
    assert time.perf_counter() - start < 2


def test_a_filed_issue_holds_its_own_marker_and_those_merged_into_it():
    cand = {
        "id": ID, "signal": "rewrite", "n_sessions": 5, "n_hits": 9, "signature": "x",
    }  # fmt: skip
    verdict = {"kind": "component_gap", "title": "T", "proposal": "do\n```py\nx = 1"}
    merged = [{**cand, "id": OTHER}]
    body = P.render_issue(cand, verdict, private=True, merged=merged)["body"]
    assert P._has_marker(body, ID) and P._has_marker(body, OTHER)
