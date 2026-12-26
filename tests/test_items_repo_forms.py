"""How an item may write its repository: what is read, and what is refused."""

from pathlib import Path

import pytest
from test_items_repo import SHOP, _store

from astern import items as it

ITEM = {"branch": "fix/issue-12"}


@pytest.mark.parametrize(
    "repo",
    [
        "https://github.com/acme/shop/issues/12",
        "https://github.com/acme/shop/pull/12/files#diff-1",
        "http://github.com/acme/shop/issues/12",
        "https://github.com:/acme/shop/issues/12",
        "github.com/acme/shop/issues/12",
        "www.github.com/acme/shop/pull/3",
        "https://www.github.com/Acme/Shop?tab=readme",
        "http://token@github.com/acme/shop.git/",
        "github.com/acme/shop",
        "git@github.com:acme/shop.git",
        "ssh://git@github.com/acme/shop.GIT",
        "ssh://git@github.com:22/acme/shop.git",
        "ssh://git@ssh.github.com:443/acme/shop.git",
        "https://github.com:443/acme/shop",
        "https://api.github.com/repos/acme/shop",
        "git@github.com-work:acme/shop.git",
        "git@github.com:/acme/shop.git",
        "git+https://github.com/acme/shop.git",
        "https://github.example.com/acme/shop",
        "https://gitlab.com/acme/group/shop.git",
        "git@bitbucket.org:acme/shop.git",
        "acme/group/shop",
        "https://api.github.com:443/repos/acme/shop",
        "https://github.com//acme/shop",
        "git@github.com:22/acme/shop.git",
        "git@ssh.github.com:443/acme/shop.git",
        "github.com:443/acme/shop",
        "github.com:acme/shop",
        "git@github.com:123/shop.git",  # an owner may be a number
        "git@github.com-mirror.corp.net:mirrors/acme/shop.git",
        # a sign that a web address gives a meaning, in a folder
        "me@box:/srv/C# projects/shop.git",
        "file:///srv/a?b/shop",
        # a folder above may have any name, that of a kind of page too
        "me@box:/home/me/src/shop.git",
        "ssh://me@box/home/me/src/shop.git",
        "file:///home/me/src/shop",
        "home/me/src/shop",
        "https://gitlab.com/acme/tree/shop",
        "ssh://git@github.com:/acme/shop.git",
        "https://github.com:/acme/shop",
        Path("/home/x/shop"),
        "~/shop/",
        "../shop",
        "/home/x/my proj/shop",
        r"C:\x\proj\shop",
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
        "https://github.com:443/acme",
        "https://github.com/orgs/acme/projects/3",
        "https://github.com/users/acme/projects/3",
        "acme/shop:main",
        ".",
        Path("."),
        "/work/shop/.git",
        "https://github.com",
        "~",
        "..",
        "C:\\",
        "https://gitlab.com/acme/shop?tab=readme",
        " ",
        {"nameWithOwner": "acme/shop"},
        12,
    ],
)
def test_anything_else_is_refused(repo):
    with pytest.raises(ValueError, match="owner/name"):
        it.join_item(_store(shop=SHOP), {**ITEM, "repo": repo})


@pytest.mark.parametrize("name", ["my shop", "c++", "shop (copy)", "cafe\u0301", "C#"])
def test_a_folder_may_have_any_name(name):
    s = _store(a=f"/w/C# projects/{name}")
    for repo in (f"/w/C# projects/{name}", Path(name)):
        assert it.join_item(s, {**ITEM, "repo": repo})[1] == ["a"]


@pytest.mark.parametrize(
    "repo",
    [
        "https://hidden@github.com/acme",
        "hidden@github.com",
        "https://gitlab.com/acme/shop?private_token=hidden",
        "acme/shop#token=hidden",
        {"url": "hidden"},
    ],
)
def test_the_error_names_the_item_and_repeats_nothing_of_the_repo(repo):
    with pytest.raises(ValueError, match="item 'i7': its repo is not") as error:
        it.item_records(_store(shop=SHOP), [{**ITEM, "id": "i7", "repo": repo}])
    assert "hidden" not in str(error.value)


@pytest.mark.parametrize(
    "repo", ["/w/C#", "~/C#", "./C#", "../C#", "C:\\w\\C#", "C:/w/C#"]
)
def test_a_path_may_end_in_a_sign_an_address_gives_a_meaning(repo):
    assert it.join_item(_store(a="/w/C#"), {**ITEM, "repo": repo})[1] == ["a"]


@pytest.mark.parametrize("repo", ["", None])
def test_no_repository_is_no_limit(repo):
    s = _store(shop=SHOP, blog="/w/blog")
    assert it.join_item(s, {**ITEM, "repo": repo})[1] == ["shop", "blog", "sub"]


def test_a_path_is_never_read_as_an_address():
    s = _store(shop=SHOP, api="/go/src/github.com/acme/shop/cmd/api")
    folder = Path("github.com/acme/shop/cmd/api")
    assert it.join_item(s, {**ITEM, "repo": folder})[1] == ["api"]
