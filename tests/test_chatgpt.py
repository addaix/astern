"""A ChatGPT export becomes a home that grep, sync and discovery already understand."""

import json
import os
import zipfile

import pytest

from astern import chatgpt, tools
from astern.sources import discover_homes


def _node(nid, parent, role, text, *, t=None, children=(), **extra):
    message = None
    if role:
        message = {
            "id": nid,
            "author": {"role": role},
            "create_time": t,
            "content": {"content_type": "text", "parts": [text]},
            **extra,
        }
    return {"id": nid, "parent": parent, "children": list(children), "message": message}


def _conv(cid="c1", title="Lyon trip", updated=1764583500.0):
    mapping = {
        "root": _node("root", None, None, None, children=["sys"]),
        "sys": _node(
            "sys",
            "root",
            "system",
            "You are ChatGPT.",
            children=["u1"],
            metadata={"is_visually_hidden_from_conversation": True},
        ),
        "u1": _node(
            "u1",
            "sys",
            "user",
            "Where to eat near Croix-Rousse?",
            t=1764583200.0,
            children=["a-old", "a1"],
        ),
        "a-old": _node("a-old", "u1", "assistant", "A regenerated answer the user left"),
        "a1": _node(
            "a1",
            "u1",
            "assistant",
            "Try a bouchon on rue d'Austerlitz.",
            t=1764583260.0,
            children=["tool"],
        ),
        "tool": _node(
            "tool",
            "a1",
            "assistant",
            "search('bouchon')",
            children=["u2"],
            recipient="browser",
        ),
        "u2": {
            "id": "u2",
            "parent": "tool",
            "children": ["code"],
            "message": {
                "id": "u2",
                "author": {"role": "user"},
                "create_time": 1764583300.0,
                "content": {
                    "content_type": "multimodal_text",
                    "parts": [{"asset_pointer": "file-service://x"}, "And this menu?"],
                },
            },
        },
        "code": {
            "id": "code",
            "parent": "u2",
            "children": [],
            "message": {
                "id": "code",
                "author": {"role": "assistant"},
                "create_time": 1764583400.0,
                "content": {"content_type": "code", "text": "print('menu')"},
            },
        },
    }
    return {
        "id": cid,
        "title": title,
        "create_time": 1764583200.0,
        "update_time": updated,
        "current_node": "code",
        "mapping": mapping,
    }


def _zip(tmp_path, parts, name="a1b2c3-2026-12-16.zip"):
    z = tmp_path / name
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("chat.html", "<html></html>")
        for member, convs in parts.items():
            f.writestr(member, json.dumps(convs))
    return z


def test_only_the_branch_the_user_ended_on_and_only_words_are_kept():
    shaped = chatgpt.to_claude_ai_shape(_conv())
    said = [(m["sender"], m["text"]) for m in shaped["chat_messages"]]
    assert said == [
        ("human", "Where to eat near Croix-Rousse?"),
        ("assistant", "Try a bouchon on rue d'Austerlitz."),
        ("human", "And this menu?"),
        ("assistant", "print('menu')"),
    ]
    assert shaped["uuid"] == "c1" and shaped["updated_at"].endswith("Z")


def test_numbered_parts_are_joined_and_ingest_is_idempotent(tmp_path):
    z = _zip(
        tmp_path,
        {
            "conversations-000.json": [_conv("c1")],
            "conversations-001.json": [_conv("c2", "Second")],
        },
    )
    dest = tmp_path / "home"
    assert chatgpt.ingest(z, dest=dest)["written"] == 2
    again = chatgpt.ingest(z, dest=dest)
    assert (again["written"], again["unchanged"]) == (0, 2)
    z2 = _zip(
        tmp_path,
        {
            "conversations.json": [
                _conv("c1", updated=1764590000.0),
                _conv("c2", "Second"),
            ]
        },
        name="later.zip",
    )
    assert chatgpt.ingest(z2, dest=dest)["written"] == 1
    first = (dest / "projects" / "chatgpt" / "c1.jsonl").read_text().splitlines()
    meta = json.loads(first[0])
    assert meta["type"] == "chatgpt-meta" and meta["href"] == "https://chatgpt.com/c/c1"


def test_the_newest_chatgpt_export_in_a_folder_is_the_default(tmp_path):
    other = tmp_path / "data-2026-11-30.zip"  # a claude.ai export: no chat.html
    with zipfile.ZipFile(other, "w") as f:
        f.writestr("conversations.json", "[]")
    _zip(tmp_path, {"conversations.json": [_conv()]})
    r = chatgpt.ingest(folder=tmp_path, dest=tmp_path / "home")
    assert r["n_conversations"] == 1 and r["export"].endswith("a1b2c3-2026-12-16.zip")
    with pytest.raises(FileNotFoundError, match="no ChatGPT export"):
        chatgpt.ingest(folder=tmp_path / "nowhere", dest=tmp_path / "home2")


def test_the_home_is_discoverable_and_grep_sees_it(tmp_path, monkeypatch):
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("ASTERN_HOME", raising=False)
    tools.chatgpt_import(str(_zip(tmp_path, {"conversations.json": [_conv()]})))
    names = [
        h.name
        for h in discover_homes(
            root=tmp_path / "empty",
            mirrors=tmp_path / "nomirrors",
            imported=tmp_path / "data" / "homes",
        )
    ]
    assert names == ["chatgpt"]
    hit = tools.grep(
        "Austerlitz", home=str(tmp_path / "data" / "homes" / "chatgpt"), offline=True
    )
    s = hit["sessions"][0]
    assert s["home"] == "chatgpt" and s["title"] == "Lyon trip"
    assert "regenerated" not in json.dumps(hit)


def test_voice_transcripts_are_kept_and_citation_markers_removed():
    conv = _conv()
    conv["mapping"]["u1"]["message"]["content"] = {
        "content_type": "multimodal_text",
        "parts": [
            {
                "content_type": "audio_transcription",
                "text": "Where to eat near Croix-Rousse?",
                "direction": "in",
            },
            {"content_type": "audio_asset_pointer", "asset_pointer": "sediment://x"},
        ],
    }
    conv["mapping"]["a1"]["message"]["content"]["parts"] = [
        "Try a bouchonciteturn0search0."
    ]
    said = [m["text"] for m in chatgpt.to_claude_ai_shape(conv)["chat_messages"]]
    assert said[:2] == ["Where to eat near Croix-Rousse?", "Try a bouchon."]


def test_a_conversation_without_times_is_rewritten_when_its_last_message_changes(
    tmp_path,
):
    conv = _conv()
    conv["create_time"] = conv["update_time"] = None
    dest = tmp_path / "home"
    assert (
        chatgpt.ingest(_zip(tmp_path, {"conversations.json": [conv]}), dest=dest)[
            "written"
        ]
        == 1
    )
    conv["mapping"]["code"]["children"] = ["more"]
    conv["mapping"]["more"] = _node("more", "code", "user", "one more question", t=None)
    conv["current_node"] = "more"
    assert (
        chatgpt.ingest(
            _zip(tmp_path, {"conversations.json": [conv]}, name="b.zip"), dest=dest
        )["written"]
        == 1
    )


def test_an_id_that_is_not_a_plain_name_is_skipped(tmp_path):
    r = chatgpt.ingest(
        _zip(tmp_path, {"conversations.json": [_conv("../escape")]}),
        dest=tmp_path / "home",
    )
    assert (r["written"], r["skipped"]) == (0, 1)


def test_a_complete_export_retires_the_chats_it_lacks(tmp_path):
    dest = tmp_path / "home"
    both = {"conversations.json": [_conv("c1"), _conv("c2", "Second")]}
    chatgpt.ingest(_zip(tmp_path, both), dest=dest)
    one = _zip(tmp_path, {"conversations.json": [_conv("c1")]}, name="later.zip")
    assert chatgpt.ingest(one, dest=dest)["absent"] == 1
    assert chatgpt.ingest(one, dest=dest, complete=True)["retired"] == 1
    assert [p.stem for p in (dest / "projects" / "chatgpt").iterdir()] == ["c1"]


def test_one_numbered_part_is_not_a_complete_export(tmp_path):
    part = tmp_path / "conversations-000.json"
    part.write_text("[]")
    with pytest.raises(ValueError, match="one part"):
        chatgpt.ingest(part, dest=tmp_path / "h", complete=True)
    assert not (tmp_path / "h").exists()


@pytest.mark.parametrize(
    "numbers", [(0, 2), (3, 4), (1, 3), (2,), (1, 2), (1,), (0, 20261222)]
)
@pytest.mark.parametrize("zipped", [False, True])
def test_an_export_that_lacks_a_part_is_not_complete(tmp_path, numbers, zipped):
    parts = {f"conversations-{n:03}.json": [_conv(f"c{n}")] for n in numbers}
    if zipped:
        export = _zip(tmp_path, parts)
    else:
        export = tmp_path / "parts"
        export.mkdir()
        for name, data in parts.items():
            (export / name).write_text(json.dumps(data))
    with pytest.raises(ValueError, match="lacks part"):
        chatgpt.ingest(export, dest=tmp_path / "h", complete=True)
    assert not (tmp_path / "h").exists()
    assert chatgpt.ingest(export, dest=tmp_path / "h")["written"] == len(numbers)


@pytest.mark.parametrize(
    "names",
    [
        ["conversations.json"],
        ["conversations-000.json", "conversations-001.json"],
        ["conversations-1.json", "conversations-2.json"],
        ["conversations.json", "conversations-1.json"],
    ],
)
def test_an_export_with_every_part_can_be_complete(tmp_path, names):
    export = _zip(tmp_path, {n: [_conv(f"c{i}")] for i, n in enumerate(names)})
    r = chatgpt.ingest(export, dest=tmp_path / "h", complete=True)
    assert r["written"] == len(names)


def test_the_suffix_of_an_export_may_be_in_capitals(tmp_path):
    export = _zip(tmp_path, {"conversations.json": [_conv("c1")]}, name="EXPORT.ZIP")
    assert chatgpt.ingest(export, dest=tmp_path / "h", complete=True)["written"] == 1


def test_the_command_the_texts_give_runs(tmp_path):
    """README and skill name the export as the command line takes it (astern#131)."""
    import re
    import shlex
    import subprocess
    import sys
    from pathlib import Path

    import astern

    pkg = Path(astern.__file__).parent
    export = _zip(tmp_path, {"conversations.json": [_conv("c1")]})
    env = {**os.environ, "ASTERN_DATA_DIR": str(tmp_path / "data")}
    for text in (pkg / "data/skills/astern-recall/SKILL.md", pkg.parent / "README.md"):
        if not text.exists():  # an installed package has no README beside it
            continue
        (given,) = {
            c
            for c in re.findall(
                r"`astern (chat-import [^`]*<export>[^`]*)`", text.read_text("utf-8")
            )
        }
        args = [
            str(export) if a == "<export>" else a
            for a in shlex.split(re.sub(r"[\[\]]", "", given))
        ]
        done = subprocess.run(
            [sys.executable, "-m", "astern", *args],
            env=env,
            capture_output=True,
            text=True,
        )
        assert done.returncode == 0, done.stderr
        assert "chatgpt" in done.stdout


def test_an_entry_that_is_no_conversation_stops_a_complete_import(tmp_path):
    dest = tmp_path / "home"
    both = {"conversations.json": [_conv("c1"), _conv("c2", "Second")]}
    chatgpt.ingest(_zip(tmp_path, both), dest=dest)
    odd = _zip(tmp_path, {"conversations.json": [_conv("c1"), None]}, name="odd.zip")
    r = chatgpt.ingest(odd, dest=dest, complete=True)
    assert (r["skipped"], r["retired"], r["absent"]) == (1, 0, 1)


def test_the_short_flag_of_folder_is_still_f():
    import inspect

    from astern import tools

    # the CLI drops a short flag two options claim
    names = inspect.signature(tools.chat_import).parameters
    assert [n for n in names if n.startswith("f")] == ["folder"]
