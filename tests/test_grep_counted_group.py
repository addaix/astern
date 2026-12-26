"""The ``rg`` prefilter repeats a group freely when what it holds was widened."""

import re

import pytest

from astern.grep import raw_prefilter_pattern


@pytest.mark.parametrize(
    "pattern, text",
    [
        ("(a b ){0,200}z", "a b a b z"),
        ("(a b ){2}z", "a b a b z"),
        ("(?:a b ){2,}?z", "a b a b z"),
        ("(?i:a b ){2}z", "A b a B z"),
        ("(?P<x>a b ){,3}z", "a b z"),
        ("((a b){1,2} c ){2}z", "a b c a b c z"),
        ("(x(.)){3}z", "xaxbxcz"),
        ("(ab){2}(c d){2}", "ababc dc d"),
        (r"(\(a b\)){2}", "(a b)(a b)"),
        ("([)] ){2}z", ") ) z"),
    ],
)
def test_a_counted_group_with_a_space_has_no_upper_count(pattern, text):
    raw = raw_prefilter_pattern(pattern)
    assert re.search(pattern, text) and re.search(raw, text)
    counts = re.findall(r"\)(\{\d*,?\d*\})", raw)
    counts.remove("{2}") if pattern.startswith("(ab)") else None  # nothing widened in it
    assert set(counts) <= {"{2,}", "{3,}"}


@pytest.mark.parametrize(
    "pattern", ["(ab){2,5}z", r"(\d-){3}", "((ab){2}c){3}", "(a|b){2}"]
)
def test_a_group_with_nothing_widened_keeps_its_count(pattern):
    assert raw_prefilter_pattern(pattern) == pattern


@pytest.mark.parametrize(
    "pattern",
    [r"(\w ){8}", "(. ){15}", "( ){8}", r"(\d+ ){6}", "(the ){3}", "(x ){3,9}"],
)
def test_a_line_with_fewer_times_the_group_is_not_kept(pattern):
    raw = raw_prefilter_pattern(pattern)
    assert not re.search(raw, "the x is on the line, a 1 too")


def test_a_high_least_count_is_cut():
    assert raw_prefilter_pattern("(a b ){200}").endswith("){8,}")


@pytest.mark.parametrize(
    "pattern, empty",
    [
        ("(a b ){2}", False),
        ("(a b ?){1,2}", False),
        (r"(\w+ b ){02,}", False),
        (".{3}", False),
        ("(a b ){0,2}", True),
        ("(a b ){,2}", True),
        ("(a b ){00}", True),
    ],
)
def test_a_group_wanted_at_least_once_does_not_keep_every_line(pattern, empty):
    assert bool(re.search(raw_prefilter_pattern(pattern), "")) is empty


@pytest.mark.parametrize("pattern", ["a b){3}", "(a b", ")", "(", "a{2}"])
def test_half_a_group_is_left_to_the_real_pattern(pattern):
    assert isinstance(raw_prefilter_pattern(pattern), str)
