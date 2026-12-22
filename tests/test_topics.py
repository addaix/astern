"""Topic pages: stable ids, renames that survive, rewrites only on change."""

import pytest

from astern import refresh as _refresh
from astern import tools, topics
from astern.store import MemoryStore, Store


def _session(store, sid, title, *, ended="2026-09-01T10:00:00Z", **meta):
    store.sessions[sid] = {
        "session_id": sid,
        "title": title,
        "kind": "session",
        "ended_at": ended,
        **meta,
    }


def _synopsis(store, sid, goal, *, decisions=(), problems=()):
    store.findings[f"synopsis/{sid}"] = [
        {
            "kind": "synopsis",
            "evidence": {
                "goal": goal,
                "notable_decisions": list(decisions),
                "problems": list(problems),
            },
        }
    ]


def _corpus():
    s = MemoryStore()
    _session(s, "a1", "lockfile drift breaks CI on windows")
    _session(s, "a2", "CI red again: lockfile drift")
    _session(s, "a3", "windows CI lockfile pin")
    _session(s, "b1", "plan a trip to Lyon bouchon")
    _session(s, "b2", "Lyon trip: where to eat, bouchon or brasserie")
    _session(s, "z9", "hello")
    return s


def _pages():
    out = {}
    return out, lambda t, md: out.__setitem__(t["id"], md)


def test_sessions_group_by_topic_and_a_lone_session_is_no_topic():
    out = topics.refresh_topics(store=_corpus(), write=lambda t, md: None)
    groups = sorted(sorted(t["members"]) for t in out["topics"])
    assert groups == [["a1", "a2", "a3"], ["b1", "b2"]]


def test_a_new_session_keeps_the_topic_id_and_rewrites_only_its_page():
    s = _corpus()
    pages, write = _pages()
    first = {
        tuple(t["members"]): t["id"]
        for t in topics.refresh_topics(store=s, write=write)["topics"]
    }
    ci_id = first[("a1", "a2", "a3")]
    _session(s, "a4", "lockfile drift on windows CI, again", ended="2026-09-02T10:00:00Z")
    out = topics.refresh_topics(store=s, write=write)
    assert out["rewritten"] == [ci_id]
    assert ci_id in {t["id"] for t in out["topics"]}
    assert "a4" in s.topics[ci_id]["members"]


def test_a_new_synopsis_rewrites_the_page_with_decisions_and_open_questions():
    s = _corpus()
    pages, write = _pages()
    topics.refresh_topics(store=s, write=write)
    _synopsis(
        s,
        "a2",
        "unred CI",
        decisions=["pin uv in the lockfile"],
        problems=[
            {"problem": "windows path in lockfile", "solution": "unclear"},
            {"problem": "stale cache", "solution": "cleared it"},
        ],
    )
    out = topics.refresh_topics(store=s, write=write)
    (tid,) = out["rewritten"]
    md = pages[tid]
    assert "- pin uv in the lockfile (`a2`)" in md
    assert "windows path in lockfile" in md and "stale cache" not in md
    assert "unred CI" in md  # the goal, in the sources list


def test_a_rename_survives_regeneration_and_rewrites_the_page():
    s = _corpus()
    pages, write = _pages()
    tid = topics.refresh_topics(store=s, write=write)["topics"][0]["id"]
    topics.rename(tid, "CI lockfile", store=s)
    out = topics.refresh_topics(store=s, write=write)
    assert out["rewritten"] == [tid] and pages[tid].startswith("# CI lockfile\n")
    _session(s, "a4", "lockfile drift on windows CI, again")
    topics.refresh_topics(store=s, write=write)
    assert s.topics[tid]["name"] == "CI lockfile"
    with pytest.raises(KeyError):
        topics.rename("t-nope", "x", store=s)


def test_a_topic_that_falls_apart_is_kept_inactive_and_comes_back_with_its_name():
    s = _corpus()
    out = topics.refresh_topics(store=s, write=lambda t, md: None)
    lyon = next(t["id"] for t in out["topics"] if "b1" in t["members"])
    topics.rename(lyon, "Lyon", store=s)
    gone = s.sessions["b2"]
    del s.sessions["b2"]
    out = topics.refresh_topics(store=s, write=lambda t, md: None)
    assert out["dropped"] == [lyon] and s.topics[lyon]["active"] is False
    s.sessions["b2"] = gone
    out = topics.refresh_topics(store=s, write=lambda t, md: None)
    assert lyon in out["rewritten"] and s.topics[lyon]["name"] == "Lyon"


def test_subagents_are_not_sessions_and_since_filters():
    s = _corpus()
    _session(s, "agent-x", "lockfile drift CI windows", kind="subagent", parent_id="a1")
    _session(s, "old", "lockfile drift CI windows", ended="2025-01-01T00:00:00Z")
    out = topics.refresh_topics(store=s, write=lambda t, md: None, since="2026-01-01")
    members = {m for t in out["topics"] for m in t["members"]}
    assert "agent-x" not in members and "old" not in members


def test_boilerplate_shared_by_every_session_does_not_make_one_topic():
    s = MemoryStore()
    brief = "you are a worker read your rules ledger reply in five lines "
    for i, theme in enumerate(
        ["lockfile drift", "lyon bouchon", "tmux prefix", "pdf render"] * 3
    ):
        _session(s, f"s{i}", brief + theme)
    out = topics.refresh_topics(store=s, write=lambda t, md: None)
    assert sorted(len(t["members"]) for t in out["topics"]) == [3, 3, 3, 3]


def test_the_default_writer_puts_pages_in_the_store_and_tools_list_them(tmp_path):
    st = Store(root=tmp_path)
    for sid in ("a1", "a2", "a3"):
        _session(st, sid, f"lockfile drift breaks windows CI {sid}")
    listed = tools.topics(store=str(tmp_path))
    (row,) = listed["topics"]
    assert row["n_sessions"] == 3
    assert (tmp_path / "pages" / f"{row['id']}.md").read_text().startswith("# ")
    page = tools.topic_page(row["id"][:5], store=str(tmp_path))
    assert "## Sources" in page["markdown"]
    tools.topic_rename(row["id"], "CI", store=str(tmp_path))
    assert tools.topics(refresh=False, store=str(tmp_path))["topics"][0]["name"] == "CI"


def test_refresh_regenerates_topics(tmp_path, monkeypatch):
    st = Store(root=tmp_path)
    for sid in ("a1", "a2"):
        _session(st, sid, "lockfile drift breaks windows CI")
    monkeypatch.setattr(tools, "sync", lambda **kw: {"n_sessions": 0})
    _refresh.stamp("indexed_at", store=str(tmp_path))
    _refresh.stamp("synced_at", store=str(tmp_path))
    out = _refresh.refresh(index=False, spend=False, store=str(tmp_path))
    assert out["topics"]["n_topics"] == 1 and len(out["topics"]["rewritten"]) == 1


# --- review round 1


def test_a_new_group_never_takes_an_id_a_stored_topic_has():
    s = MemoryStore()
    for sid in "ab":
        _session(s, sid, "lockfile drift windows CI pin")
    first = topics.refresh_topics(store=s, write=lambda t, md: None)["topics"][0]["id"]
    # the topic grows from {a, b} to {a..f}; then {a, b} splits off on their own
    for sid in "cdef":
        _session(s, sid, "lockfile drift windows CI pin")
    topics.refresh_topics(store=s, write=lambda t, md: None)
    for sid in "cdefg":
        _session(s, sid, "tmux prefix detach client session")
    out = topics.refresh_topics(store=s, write=lambda t, md: None)
    ids = [t["id"] for t in out["topics"]]
    assert len(ids) == len(set(ids)) == 2 and first in ids


def test_a_preview_stores_nothing_and_the_regular_run_rewrites_nothing(tmp_path):
    st = Store(root=tmp_path)
    for sid in ("a1", "a2", "a3"):
        _session(st, sid, f"lockfile drift breaks windows CI {sid}")
    tools.topics(store=str(tmp_path))
    before = {k: st.topics[k] for k in st.topics}
    preview = tools.topics(threshold=0.9, store=str(tmp_path))
    assert preview["preview"] and {k: st.topics[k] for k in st.topics} == before
    again = topics.refresh_topics(store=st)
    assert again["skipped"] and again["rewritten"] == []


def test_nothing_changed_skips_the_grouping_and_a_rename_does_not():
    s = _corpus()
    topics.refresh_topics(store=s, write=lambda t, md: None)
    assert topics.refresh_topics(store=s, write=lambda t, md: None)["skipped"]
    tid = topics.stored_topics(s) and next(iter(topics.stored_topics(s)))
    topics.rename(tid, "named", store=s)
    out = topics.refresh_topics(store=s, write=lambda t, md: None)
    assert not out["skipped"] and out["rewritten"] == [tid]


def test_odd_synopses_are_read_and_a_solved_problem_is_not_open():
    s = _corpus()
    s.findings["synopsis/a1"] = [
        {"kind": "synopsis", "evidence": {"goal": {"x": 1}, "notable_decisions": "pin",
                                           "problems": [{"problem": "flaky lockfile", "solution": "unclear"}]}},
        "junk",
    ]  # fmt: skip
    _synopsis(
        s, "a2", "CI", problems=[{"problem": "Flaky  lockfile", "solution": "pinned uv"}]
    )
    pages, write = _pages()
    out = topics.refresh_topics(store=s, write=write)
    md = next(pages[t["id"]] for t in out["topics"] if "a1" in t["members"])
    assert "## Possibly open\n\n- none recorded" in md


def test_refresh_reports_a_topics_failure_after_the_status(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "sync", lambda **kw: {"n_sessions": 0})
    monkeypatch.setattr(topics, "refresh_topics", lambda **kw: 1 / 0)
    _refresh.stamp("indexed_at", store=str(tmp_path))
    _refresh.stamp("synced_at", store=str(tmp_path))
    with pytest.raises(ZeroDivisionError):
        _refresh.refresh(index=False, spend=False, store=str(tmp_path))


def test_a_few_thousand_sessions_group_in_seconds():
    import random
    import time

    rng = random.Random(0)
    letters = "abcdefghijklmnopqrstuvwxyz"
    words = [
        "".join(letters[(i // 26**k) % 26] for k in range(3)) + "x" for i in range(3000)
    ]
    s = MemoryStore()
    for i in range(2000):
        theme = rng.randrange(100)
        text = " ".join(words[theme * 30 + rng.randrange(30)] for _ in range(12))
        _session(s, f"s{i:04d}", text)
    t = time.time()
    out = topics.refresh_topics(store=s, write=lambda tp, md: None)
    assert time.time() - t < 20 and len(out["topics"]) >= 50


# --- review round 2


def _quiet(store, **kw):
    return topics.refresh_topics(store=store, write=lambda t, md: None, **kw)


def test_a_renamed_topic_keeps_its_id_and_name_as_it_grows():
    s = MemoryStore()
    for sid in "ab":
        _session(s, sid, "lockfile drift windows CI pin")
    for i in range(12):  # the theme stays under MAX_DF of the corpus
        _session(s, f"x{i}", f"tmux{i % 4} prefix{i % 4} detach{i % 4} client{i % 4}")
    tid = next(t["id"] for t in _quiet(s)["topics"] if "a" in t["members"])
    topics.rename(tid, "CI pins", store=s)
    for sid in "cdef":
        _session(s, sid, "lockfile drift windows CI pin")
    grown = next(t for t in _quiet(s)["topics"] if "a" in t["members"])
    assert (
        grown["id"] == tid and grown["name"] == "CI pins" and len(grown["members"]) == 6
    )


def test_a_theme_in_a_third_of_the_sessions_stays_one_topic():
    import random

    rng = random.Random(1)
    s = MemoryStore()
    big = ["lockfile", "drift", "windows", "pin", "resolver", "wheel"]
    for i in range(30):
        _session(s, f"b{i:02d}", " ".join(rng.sample(big, 4)))
    for i in range(60):
        _session(s, f"o{i:02d}", f"other{i % 15} thing{i % 15} misc{i}")
    sizes = sorted((len(t["members"]) for t in _quiet(s)["topics"]), reverse=True)
    assert sizes[0] >= 27


def test_a_removed_page_is_written_again(tmp_path):
    st = Store(root=tmp_path)
    for sid in ("a1", "a2", "a3"):
        _session(st, sid, f"lockfile drift breaks windows CI {sid}")
    tid = topics.refresh_topics(store=st)["topics"][0]["id"]
    del st.pages[tid]
    out = topics.refresh_topics(store=st)
    assert not out["skipped"] and tid in out["rewritten"] and tid in st.pages


# --- review round 3


def test_a_big_topic_that_absorbs_a_small_one_keeps_its_own_name():
    s = MemoryStore()
    ci = "lockfile drift windows CI pin resolver"
    for i in range(10):
        _session(s, f"c{i}", ci)
    for sid in ("l1", "l2"):
        _session(s, sid, "lyon trip train hotel museum")
    for i in range(20):
        _session(s, f"x{i}", f"tmux{i % 5} prefix{i % 5} detach{i % 5} client{i % 5}")
    out = _quiet(s)
    ci_id = next(t["id"] for t in out["topics"] if "c0" in t["members"])
    lyon_id = next(t["id"] for t in out["topics"] if "l1" in t["members"])
    topics.rename(ci_id, "CI work", store=s)
    topics.rename(lyon_id, "Lyon trip", store=s)
    del s.sessions["c9"]
    for sid in ("l1", "l2"):
        _session(s, sid, ci)
    merged = next(t for t in _quiet(s)["topics"] if "l1" in t["members"])
    assert (merged["id"], merged["name"]) == (ci_id, "CI work")


def test_a_custom_writer_gets_the_changed_pages_and_the_store_keeps_them_all(tmp_path):
    st = Store(root=tmp_path)
    for sid in ("a1", "a2", "a3"):
        _session(st, sid, f"lockfile drift breaks windows CI {sid}")
    sent = []
    out = topics.refresh_topics(store=st, write=lambda t, md: sent.append(t["id"]))
    assert sent == out["rewritten"] and all(t["id"] in st.pages for t in out["topics"])
    sent.clear()
    assert topics.refresh_topics(store=st, write=lambda t, md: sent.append(t["id"]))[
        "skipped"
    ]
    assert sent == []


def test_a_dropped_topic_never_takes_a_live_topic_s_place():
    stored = {
        "old": {
            "members": [f"s{i}" for i in range(20)],
            "active": False,
            "name": "Old CI",
        },
        "alpha": {
            "members": [f"s{i}" for i in range(8)],
            "active": True,
            "name": "Alpha work",
        },
    }
    group = [f"s{i}" for i in range(8)] + ["s10", "s11"]  # 10/20 of old, 8/8 of alpha
    assert topics._match([group], stored) == {0: "alpha"}


def test_a_dropped_topic_that_returns_whole_gets_its_id_back():
    old = [f"s{i}" for i in range(20)]
    stored = {
        "old": {"members": old, "active": False, "name": "Old CI"},
        "f1": {"members": old[:8], "active": True},
        "f2": {"members": old[8:16], "active": True},
    }
    assert topics._match([old], stored) == {0: "old"}


def test_a_topic_splitting_out_of_the_one_that_absorbed_it_gets_its_id_back():
    d = [f"d{i}" for i in range(20)]
    rest = [f"r{i}" for i in range(20)]
    stored = {
        "D": {"members": d, "active": False},
        "L": {"members": d + rest, "active": True},
    }
    assert topics._match([d, rest], stored) == {0: "D", 1: "L"}


# --- briefs, exact averages, slow runs and names after a split (#104)


def test_a_brief_with_a_different_job_each_time_is_no_topic():
    s = MemoryStore()
    for i in range(26):
        job = " ".join(f"job{k}{chr(97 + i)}" for k in "abc")
        _session(
            s, f"s{i}", f"worker {job} read your rules file ledger reply lines hello"
        )
    assert _quiet(s)["topics"] == []


def _titles(titles):
    s = MemoryStore()
    for i, title in enumerate(titles):
        _session(s, f"s{i:03d}", title)
    return s


def _word(i):
    return "".join(chr(97 + (i // 26**k) % 26) for k in range(3)) + "q"


THEMES = [[_word(t * 10 + k) for k in range(5)] for t in range(12)]


@pytest.mark.parametrize("share", [1.0, 0.6])
def test_a_brief_with_its_blanks_filled_in_does_not_merge_the_themes(share):
    import random

    rng, fixed = random.Random(5), [_word(1000 + k) for k in range(20)]

    def brief():
        out = []
        for k in range(0, 20, 2):  # two fixed words, then one of six values
            out += [*fixed[k : k + 2], _word(2000 + 10 * k + rng.randrange(6))]
        return out

    titles = [
        " ".join([*(brief() if i % 10 < 10 * share else []), *THEMES[i % 12]])
        for i in range(120)
    ]
    sizes = [len(t["members"]) for t in _quiet(_titles(titles))["topics"]]
    assert max(sizes) <= 10


@pytest.mark.parametrize("share", [1.0, 0.6])
def test_work_words_in_any_order_do_not_merge_the_themes(share):
    import random

    rng, work = random.Random(5), [_word(3000 + k) for k in range(30)]
    titles = [
        " ".join(
            [*(rng.sample(work, 20) if i % 10 < 10 * share else []), *THEMES[i % 12]]
        )
        for i in range(120)
    ]
    sizes = [len(t["members"]) for t in _quiet(_titles(titles))["topics"]]
    assert max(sizes) <= 10


@pytest.mark.parametrize("title", ["hello claude, can you help me please with {}", "fix failing test in {}"])  # fmt: skip
def test_a_greeting_is_no_topic_in_a_small_corpus(title):
    titles = [title.format(_word(4000 + i)) for i in range(12)]
    assert _quiet(_titles(titles))["topics"] == []


def test_a_small_corpus_is_grouped_by_the_exact_average(monkeypatch):
    # two pairs, alike by 0.37 and 0.04 across: 0.205 on average, over the threshold
    rows = {"a": (1.0, 0.0), "b": (1.0, 0.0), "c": (0.37, 0.93), "d": (0.04, 0.99)}
    s = MemoryStore()
    for sid in rows:
        _session(s, sid, f"session {sid}")

    def embedder(texts):
        return [rows[t.split()[1]] for t in texts]

    kw = {"embedder": embedder, "dry_run": True}
    assert [len(t["members"]) for t in _quiet(s, **kw)["topics"]] == [4]
    monkeypatch.setattr(topics, "EXACT_UP_TO", 3)
    assert [len(t["members"]) for t in _quiet(s, **kw)["topics"]] == [2, 2]


def test_a_grouping_that_will_be_slow_says_so(monkeypatch, recwarn):
    _quiet(_corpus())
    assert not recwarn.list
    monkeypatch.setattr(topics, "SLOW_PRODUCTS", 3)
    with pytest.warns(UserWarning, match="6 sessions"):
        _quiet(_corpus())


def test_a_renamed_topic_keeps_its_name_when_what_it_absorbed_splits_out():
    stored = {
        "D": {"members": list("abc"), "active": False},
        "T": {"members": list("abcdefg"), "active": True, "name": "CI"},
    }
    assert topics._match([list("abcd"), list("efg")], stored) == {0: "D", 1: "T"}
    stored["T"]["name"] = ""  # an automatic name is not worth a weaker match
    assert topics._match([list("abcd"), list("efg")], stored) == {0: "D"}


def test_a_name_does_not_move_to_a_group_that_is_mostly_something_else():
    stored = {"T": {"members": list("abcdefg"), "active": True, "name": "CI"}}
    assert topics._match([[*"abc", *"wxyz"]], stored) == {}
    assert topics._match([["a", "x"]], stored) == {}
    assert topics._match([list("ab"), list("cde")], stored) == {1: "T"}


def _runs(sequence, name_at):
    """The names after a sequence of groupings (each a list of groups of session letters),
    the topic of ``name_at``'s first group renamed "CI" after that step."""
    stored = {}
    for step, groups in enumerate(sequence):
        got = topics._match([sorted(g) for g in groups], stored)
        for n, g in enumerate(groups):
            tid = got.get(n) or f"t{step}{n}"
            prior = stored.get(tid) or {}
            stored[tid] = {"members": sorted(g), "active": True, "name": prior.get("name", "")}  # fmt: skip
            if anchor := topics._anchor(sorted(g), prior):
                stored[tid]["anchor"] = anchor
            got[n] = tid
        for tid in stored.keys() - set(got.values()):
            stored[tid] = {**stored[tid], "active": False}
        if step == name_at:
            stored[got[0]]["name"] = "CI"
    return {g: stored[got[n]]["name"] for n, g in enumerate(sequence[-1])}


def test_a_name_returns_to_its_sessions_when_they_are_together_again():
    whole = [["abc", "defg"], ["abcdefg"], ["abcd", "efg"]]
    assert _runs(whole, 1) == {"abcd": "", "efg": "CI"}
    assert _runs([*whole, ["abcdefg"]], 1) == {"abcdefg": "CI"}
    assert _runs([*whole, ["abcdefg"], ["abcdefgh"]], 1) == {"abcdefgh": "CI"}
    dwindling = [["abcdefghij"], ["abcwxy"], ["awxy"], ["abcdefghij", "wxy"]]
    assert _runs(dwindling, 0) == {"abcdefghij": "CI", "wxy": ""}


def test_a_new_version_of_the_grouping_groups_a_store_again(monkeypatch):
    s = _corpus()
    _quiet(s)
    assert _quiet(s)["skipped"]
    monkeypatch.setattr(topics, "GROUPING", topics.GROUPING + 1)
    assert not _quiet(s)["skipped"]


def test_a_new_name_is_for_the_sessions_it_is_given_to():
    names = ["CI", "Drift", "Ops"]
    held = {
        "members": list("fgh"),
        "anchor": list("abcdefgh"),
        "active": True,
        "name": names[0],
    }
    s = MemoryStore()
    s.topics["t1"] = held
    renamed = topics.rename("t1", names[1], store=s)
    assert "anchor" not in renamed
    stored = {
        "t1": renamed,
        "t2": {"members": list("abcd"), "active": True, "name": names[2]},
    }
    assert topics._match([list("abcdef"), list("gh")], stored) == {0: "t2", 1: "t1"}


def test_a_name_in_use_is_not_replaced_by_one_that_returns():
    old = {
        "members": list("abc"),
        "anchor": list("abcdefgh"),
        "active": True,
        "name": "CI",
    }
    live = {"members": list("defgh"), "active": True, "name": "Drift"}
    assert topics._match([list("cdefgh"), list("ab")], {"t1": old, "t2": live}) == {0: "t2", 1: "t1"}  # fmt: skip


# --- a theme in most of the sessions (#104)


def _titled(rows):
    """A store of ``(title, first prompt, judged goal)``."""
    s = MemoryStore()
    for i, (title, prompt, goal) in enumerate(rows):
        _session(s, f"s{i:03d}", title)
        s.turns[f"s{i:03d}"] = [{"user_prompt": prompt}]
        if goal:
            _synopsis(s, f"s{i:03d}", goal)
    return s


@pytest.mark.parametrize("share", [0.6, 0.7])
@pytest.mark.parametrize("judged", [False, True])
def test_a_theme_in_most_sessions_is_one_topic_by_its_titles_or_goals(share, judged):
    import random

    rng, main = random.Random(3), [_word(5000 + k) for k in range(6)]
    rows = []
    for i in range(100):
        mine = i < 100 * share
        about = rng.sample(main, 4) if mine else [_word(5100 + 10 * k + i % 10) for k in range(3)]  # fmt: skip
        prompt = [_word(6000 + 2 * i), _word(6001 + 2 * i), *(about if mine else [])]
        about = " ".join(about)
        rows.append(("" if judged else about, " ".join(prompt), about if judged else ""))
    sizes = sorted((len(t["members"]) for t in _quiet(_titled(rows))["topics"]), reverse=True)  # fmt: skip
    assert sizes[0] == 100 * share and max(sizes[1:]) <= 10


@pytest.mark.parametrize("n_themes", [12, 60])
def test_a_brief_in_the_prompts_does_not_merge_themes_that_have_titles(n_themes):
    import random

    rng, brief = random.Random(5), [_word(3000 + k) for k in range(30)]
    themes = [[_word(7000 + 10 * t + k) for k in range(4)] for t in range(n_themes)]
    rows = [
        (
            " ".join(
                [*brief[:3], *themes[i % n_themes][:2]]
            ),  # three words in each title
            " ".join([*rng.sample(brief, 20), *themes[i % n_themes]]),
            "",
        )
        for i in range(120)
    ]
    sizes = [len(t["members"]) for t in _quiet(_titled(rows))["topics"]]
    assert max(sizes) <= 120 // n_themes


@pytest.mark.parametrize("phrase", ["Fix the failing test in", "Token burn worker for", "Review pull request 12 of"])  # fmt: skip
@pytest.mark.parametrize("share", [0.45, 0.6, 0.95])
@pytest.mark.parametrize("judged", [False, True])
def test_a_stock_phrase_in_the_titles_or_goals_merges_nothing(phrase, share, judged):
    """Sessions named by a template and one word of their theme, the others by their theme."""
    themes = [[_word(7000 + 10 * t + k) for k in range(3)] for t in range(25)]
    rows = []
    for i in range(100):
        theme = themes[i % 25]
        about = f"{phrase} {theme[i % 3]}" if (i * 37) % 100 < 100 * share else " ".join(theme)  # fmt: skip
        rows.append(("" if judged else about, "go on", about if judged else ""))
    sizes = [len(t["members"]) for t in _quiet(_titled(rows))["topics"]]
    assert max(sizes, default=0) <= 4


_REWORDED = [
    ["Review and merge the {} pull request", "Merge {} pull request after review", "Pull request review for {}, then merge", "Review {} request, pull and merge"],
    ["Token burn worker for {}", "Worker for the {} token burn", "Burn token worker {}", "{} burn worker, token 12"],
]  # fmt: skip


@pytest.mark.parametrize("wordings", _REWORDED)
@pytest.mark.parametrize("judged", [False, True])
def test_a_stock_phrase_in_several_wordings_merges_nothing(wordings, judged):
    themes = [[_word(7000 + 10 * t + k) for k in range(3)] for t in range(25)]
    rows = []
    for i in range(100):
        theme = themes[i % 25]
        stock = wordings[(i // 25 + i) % 4].format(theme[i % 3])
        about = stock if (i * 37) % 100 < 60 else " ".join(theme)
        rows.append(("" if judged else about, "go on", about if judged else ""))
    assert max(len(t["members"]) for t in _quiet(_titled(rows))["topics"]) <= 8


@pytest.mark.parametrize("wordings", [["Fix failing test in {}"], *_REWORDED])
def test_six_sessions_named_by_a_stock_phrase_are_no_topic(wordings):
    rows = [
        (wordings[i % len(wordings)].format(_word(8000 + i)), "go on", "")
        for i in range(6)
    ]
    assert (
        max((len(t["members"]) for t in _quiet(_titled(rows))["topics"]), default=0) <= 3
    )


def test_a_title_copied_from_a_prompt_keeps_no_brief():
    brief = " ".join(_word(3000 + k) for k in range(12))
    prompts = [f"{brief} {_word(8000 + i)}" for i in range(20)]
    for title in (
        "{}",
        "{:.30}…",
        "{:.30}...",
        '"{}"',
    ):  # an import cuts a long one short
        rows = [(title.format(p), p, "") for p in prompts]
        assert _quiet(_titled(rows))["topics"] == [], title
