"""An item that names its repository is joined only to sessions that worked in it."""

import pytest

from astern import items as it
from astern.store import MemoryStore


def _store(**cwd_of):
    s = MemoryStore()
    for sid, cwd in cwd_of.items():
        s.sessions[sid] = {"git_branch": "fix/issue-12", "cwd": cwd}
    s.sessions["sub"] = {"parent_id": "shop", "git_branch": "", "cwd": "/w/elsewhere"}
    return s


SHOP, BLOG = "/home/x/proj/shop", "/home/x/proj/blog"


@pytest.mark.parametrize(
    "item, rule",
    [
        ({"branch": "fix/issue-12"}, "branch"),
        ({"branch": "feat/y", "text": "closes #12"}, "issue"),
    ],
)
def test_the_same_branch_in_another_repository_does_not_count(item, rule):
    s = _store(shop=SHOP, blog=BLOG)
    assert it.join_item(s, {**item, "repo": "acme/shop"}) == (rule, ["shop", "sub"])
    assert it.join_item(s, {**item, "repo": "acme/other"}) == (None, [])
    # an item that names no repository is joined as before
    assert it.join_item(s, item) == (rule, ["shop", "blog", "sub"])


@pytest.mark.parametrize(
    "cwd, inside",
    [
        (SHOP, True),
        (SHOP + "/src/cart", True),
        ("/home/x/worktrees/t/shop/w1", True),
        (SHOP + "/.claude/worktrees/fix-12", True),
        ("C:\\Users\\x\\proj\\Shop", True),
        ("/home/x/proj/shop-old", False),
        ("/home/x/proj", False),
        ("", False),
        (None, False),
    ],
)
@pytest.mark.parametrize(
    "repo", ["acme/shop", "shop", "https://github.com/acme/shop.git", "acme/shop/"]
)
def test_a_session_is_in_a_repository_by_a_folder_of_its_name(cwd, inside, repo):
    found = it.join_item(_store(shop=cwd), {"branch": "fix/issue-12", "repo": repo})
    assert found[0] == ("branch" if inside else None)


def test_the_trailer_needs_no_repository():
    s = _store(shop=SHOP)
    s.sessions["shop"] = {**s.sessions["shop"], "bridge_session_id": "cse_B1"}
    item = {"repo": "acme/other", "trailer_sessions": ["B1"]}
    assert it.join_item(s, item) == ("trailer", ["shop", "sub"])
