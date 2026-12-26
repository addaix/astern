"""How an item may write its repository: what is read, and what is refused."""

import pytest
from test_items_repo import SHOP, _store

from astern import items as it

ITEM = {"branch": "fix/issue-12"}


@pytest.mark.parametrize(
    "repo",
    [
        "https://github.com/acme/shop/issues/12",
        "https://github.com/acme/shop/pull/12/files#diff-1",
        "https://www.github.com/Acme/Shop?tab=readme",
        "http://token@github.com/acme/shop.git/",
        "github.com/acme/shop",
        "git@github.com:acme/shop.git",
        "ssh://git@github.com/acme/shop.GIT",
        "acme/shop.GIT",
        " Acme/Shop ",
    ],
)
def test_a_repository_is_read_from_a_url_and_in_any_case(repo):
    assert it.join_item(_store(shop=SHOP), {**ITEM, "repo": repo}) == (
        "branch",
        ["shop", "sub"],
    )


@pytest.mark.parametrize("name", ["shop.js", ".github", "git"])
def test_dots_in_a_name_stay(name):
    s = _store(a=f"/w/{name}")
    for repo in (f"acme/{name}", f"https://github.com/acme/{name}.git"):
        assert it.join_item(s, {**ITEM, "repo": repo})[0] == "branch"


@pytest.mark.parametrize(
    "repo",
    [
        "acme/shop#12",
        "git@github.com:shop",
        "https://github.com/acme",
        "/home/x/proj/shop",
        "acme shop",
        " ",
        {"nameWithOwner": "acme/shop"},
        12,
    ],
)
def test_anything_else_is_refused(repo):
    with pytest.raises(ValueError, match="owner/name"):
        it.join_item(_store(shop=SHOP), {**ITEM, "repo": repo})


@pytest.mark.parametrize("repo", ["", None])
def test_no_repository_is_no_limit(repo):
    s = _store(shop=SHOP, blog="/w/blog")
    assert it.join_item(s, {**ITEM, "repo": repo})[1] == ["shop", "blog", "sub"]
