"""The ``rg`` prefilter keeps every line whose text matches, also where one space of the text
stands for more in the raw line: line breaks, stripped tags, two text blocks, a tool's name."""

import json
import re
import shutil

import pytest

from astern.grep import grep_sessions, raw_prefilter_pattern

pytestmark = pytest.mark.skipif(not shutil.which("rg"), reason="rg not installed")

TAGGED = "fix the <system-reminder>\nnot said\n</system-reminder>\n\nparser"
CLOSED = "fix the </system-reminder> parser"
BLOCKS = [
    {"type": "text", "text": "fix the", "cache_control": {"type": "ephemeral"}},
    {"type": "image", "source": {"data": "aGk="}},
    {"type": "text", "text": "parser"},
]


def _home(tmp_path, content, *, ascii_only=True, **more):
    record = {
        "type": "user", "sessionId": "s1", "cwd": "/p/x",
        "timestamp": "2026-11-01T10:00:00Z",
        "message": {"role": "user", "content": content}, **more,
    }  # fmt: skip
    folder = tmp_path / ".claude" / "projects" / "-p-x"
    folder.mkdir(parents=True)
    line = json.dumps(record, ensure_ascii=ascii_only)
    (folder / "s1.jsonl").write_text(line + "\n", encoding="utf-8")
    return tmp_path / ".claude"


def _both(home, pattern, **kw):
    """Sessions found without ``rg`` and with it (which must really have been used)."""
    slow = grep_sessions(pattern, home=home, use_rg=False, **kw)
    fast = grep_sessions(pattern, home=home, use_rg=True, **kw)
    return slow["n_sessions"], fast["n_sessions"], fast["prefilter"]


@pytest.mark.parametrize("ascii_only", [True, False], ids=["escaped", "raw"])
@pytest.mark.parametrize(
    "said",
    [
        "fix the parser",
        "fix the\nparser",
        "fix the\r\n\r\n\t  parser",
        "fix the\u00a0parser",
        "fix the \u2028 parser",
        "fix the\x0bparser",
        TAGGED,
        CLOSED,
        BLOCKS,
    ],
    ids=[
        "space",
        "line",
        "lines",
        "nbsp",
        "separator",
        "vt",
        "tag",
        "half-tag",
        "blocks",
    ],
)
@pytest.mark.parametrize(
    "pattern",
    [
        "fix the parser",
        r"fix the\ parser",
        r"fix\sthe\sparser",
        r"fix\s+the\s+parser",
        "fix the.parser",
        "the[ -]parser",
        r"the[^\w]parser",
        r"the\Wparser",
        r"the\Dparser",
        r"the\x20parser",
        "the {1}parser",
        "the( |-)?parser",
    ],
)
def test_one_space_of_the_text_is_any_gap_of_the_line(
    tmp_path, pattern, said, ascii_only
):
    home = _home(tmp_path, said, ascii_only=ascii_only)
    assert _both(home, pattern) == (1, 1, "rg")


def test_a_tab_typed_in_the_pattern_finds_a_tab(tmp_path):
    content = [{"type": "text", "text": "a\tb"}]
    home = _home(tmp_path, None, type="assistant", message={"content": content})
    assert _both(home, "a\tb") == (1, 1, "rg")


@pytest.mark.parametrize("pattern", ["fix the parsers", "fixthe parser", "the  parser"])
def test_what_the_text_does_not_say_is_not_found(tmp_path, pattern):
    slow, fast, _ = _both(_home(tmp_path, "fix the\nparser"), pattern)
    assert (slow, fast) == (0, 0)


def test_the_prefilter_still_leaves_lines_out():
    raw = re.compile(raw_prefilter_pattern("fix the parser"))
    assert raw.search(r"fix\nthe\n\n  parser")
    assert not raw.search("fix then parser") and not raw.search("fix, the parser")


@pytest.mark.parametrize(
    "pattern",
    [r"\[Bash\] git status", "Bash] git", r"^\[Bash", " git status", r"[\[]Bash[\]] git"],
)
def test_a_pattern_on_the_tool_name_before_an_input(tmp_path, pattern):
    use = {"type": "tool_use", "id": "t1", "name": "Bash",
           "input": {"command": "git status"}}  # fmt: skip
    home = _home(tmp_path, None, type="assistant", message={"content": [use]})
    slow, fast, _ = _both(home, pattern, roles="tool")
    assert (slow, fast) == (1, 1)


@pytest.mark.parametrize(
    "pattern",
    [r"(?x) the \  parser", "(?x) the \\  parser  # words", "(?x:the[ ]parser)"],
)
def test_a_verbose_pattern_ignores_its_own_spaces(tmp_path, pattern):
    slow, fast, _ = _both(_home(tmp_path, "fix the\nparser"), pattern)
    assert (slow, fast) == (1, 1)


def test_a_character_class_alone_does_not_switch_the_prefilter_off(tmp_path):
    home = _home(tmp_path, "fix the\nparser")
    assert _both(home, "[Tt]he [p]arser", roles="all") == (1, 1, "rg")


@pytest.mark.parametrize(
    "pattern, raw_line",
    [
        ("fix.{0,80}parser", r"fix the\n\n\u001b parser"),
        ('fix[^"]{3,}parser', r"fix the\nparser"),
        ("fix {2}the", r"fix\n\nthe"),
        (r"fix\s{,3}the", r"fix\tthe"),
        (r"fix.{4}?p\w{5}", r"fix the parser"),
    ],
)
def test_a_counted_wildcard_is_not_copied_for_each_time(pattern, raw_line):
    """``rg`` compiles a copy of a repeated atom for each time: a widened one is long."""
    raw = raw_prefilter_pattern(pattern)
    assert re.search(raw, raw_line)
    assert not re.search(r"\)\{[\d,]+\}", raw)  # no count after a widened atom
    assert (r"\w{5}" in raw) == (
        r"\w{5}" in pattern
    )  # one that is not widened keeps its count


@pytest.mark.parametrize("pattern", ["a{b}", "f {x}", "f {}", r"a.\{2}"])
def test_a_brace_that_counts_nothing_is_left_alone(pattern):
    text = pattern.replace("\\", "").replace(".", " ")
    assert re.search(pattern, text) and re.search(raw_prefilter_pattern(pattern), text)


def test_a_control_character_typed_in_the_pattern_finds_its_escape():
    assert re.search(raw_prefilter_pattern("a\x1b\\[0m"), r"a\u001b[0m")


@pytest.mark.parametrize(
    "pattern", ["a\U0001f600b", r"a\Sb", "a[^ ]b", "a[\U0001f600]b", "a.b"]
)
@pytest.mark.parametrize("ascii_only", [True, False], ids=["escaped", "raw"])
def test_an_emoji_is_one_character(tmp_path, pattern, ascii_only):
    slow, fast, _ = _both(_home(tmp_path, "a\U0001f600b", ascii_only=ascii_only), pattern)
    assert (slow, fast) == (1, 1)


def test_the_prefilter_adds_no_word_boundary():
    """In ``rg`` one slows every line with a non-ASCII letter down, many times over."""
    assert r"\b" not in raw_prefilter_pattern(r"fix the.{0,80}\sparser")
