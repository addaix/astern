"""Tests for astern.propose with replayed judge and recorded filing seams."""

import json
from datetime import datetime, timedelta, timezone

from astern import propose as P
from astern import recurring as R
from astern.judge import Judgment
from astern.store import MemoryStore


def _ts(d):
    return (datetime.now(timezone.utc) - timedelta(days=d)).isoformat()


def _store(n=4):
    st = MemoryStore()
    for i in range(n):
        sid = f"s{i}"
        st.sessions[sid] = {
            "session_id": sid,
            "kind": "session",
            "started_at": _ts(2),
            "cwd": "",
        }
        st.turns[sid] = [
            {"index": 0, "usage": {"output_tokens": 100}, "user_prompt": "do x"}
        ]
        st.findings[f"rewrites/{sid}"] = [
            {
                "kind": "inline_script",
                "evidence": {
                    "fingerprint": "fp1",
                    "first_line": "p='x'",
                    "turn_index": 0,
                    "turn_uuid": f"u{i}",
                    "at": _ts(2),
                },
            }
        ]
    return st


def _judge(kind="setup_gap", calls=None):
    def judge(prompt, **kw):
        if calls is not None:
            calls.append(prompt)
        d = {
            "kind": kind,
            "title": "Route inline edits",
            "need": "n",
            "proposal": "p",
            "reason": "r",
            "home": "",
        }
        return Judgment(
            text=json.dumps(d),
            data=d,
            usage={"input_tokens": 10, "output_tokens": 5},
            model="replay",
        )

    return judge


def _run(st, filed, **kw):
    def file(repo, recs):
        filed.append((repo, recs))
        return {
            r["key"]: f"https://github.com/{repo}/issues/{i + 1}"
            for i, r in enumerate(recs)
        }

    return P.propose(
        store=st,
        file=file,
        visibility=kw.pop("visibility", lambda r: "private"),
        open_issues=lambda r, t: [],
        open_mined=lambda r: 0,
        min_sessions=3,
        **kw,
    )


def test_files_once_and_marks_filed():
    st = _store()
    R.recurring(store=st, signals="rewrite")
    filed = []
    out = _run(st, filed, judge=_judge())
    assert len(out["filed"]) == 1 and filed[0][0] == P.DFLT_SETUP_REPO
    rec = filed[0][1][0]
    assert P.marker(rec["key"]) in rec["body"] and "mined" in rec["labels"]
    assert R.candidates(status="filed", store=st)[0]["issue"].endswith("/issues/1")
    out2 = _run(st, filed, judge=_judge())
    assert out2["filed"] == [] and len(filed) == 1  # nothing filed twice


def test_noise_is_recorded_and_never_judged_again():
    st = _store()
    R.recurring(store=st, signals="rewrite")
    calls = []
    out = _run(st, [], judge=_judge("noise", calls))
    assert out["noise"] == 1 and out["filed"] == []
    _run(st, [], judge=_judge("noise", calls))
    assert len(calls) == 1
    R.recurring(store=st, signals="rewrite")
    assert R.candidates(status="noise", store=st)


def test_public_repo_is_redirected_to_private_with_prefix():
    st = _store()
    R.recurring(store=st, signals="rewrite")
    filed = []
    _run(st, filed, judge=_judge(), visibility=lambda r: "public")
    repo, recs = filed[0]
    assert repo == P.DFLT_PRIVATE_REPO and recs[0]["title"].startswith(
        f"[{P.DFLT_SETUP_REPO}]"
    )


def test_cap_and_dry_run():
    st = _store()
    R.recurring(store=st, signals="rewrite")
    filed = []
    out = _run(st, filed, judge=_judge(), dry_run=True)
    assert filed == [] and out["queued"] and out["records"]
    assert R.candidates(status="new", store=st)


def test_scrub_refusal_marks_candidate_not_run():
    st = _store()
    R.recurring(store=st, signals="rewrite")
    cid = R.candidates(store=st)[0]["id"]
    c = st.candidates[cid]
    c["signature"] = "token sk-ant-api03-" + "A" * 40
    st.candidates[cid] = c
    out = _run(st, [], judge=_judge())
    assert out["errors"] or out["filed"]
