"""When ``estimate.fit`` trusts a line (the slope's significance), and the ratio fallback."""

import pytest

from astern.estimate import MIN_SLOPE_T, _line, _ratio, fit, predict


def _call(x, tokens):
    return {
        "features": {"view_chars": x, "n_turns": 2},
        "num_turns": 1,
        "usage": {"input_tokens": tokens, "output_tokens": 800},
    }


def test_views_bunched_near_the_ceiling_still_fit_a_sure_line():
    # 30 views uniform in [20000, 24000] chars, true cost 3000 + 0.25 x, a little noise
    xs = [20000 + i * 4000 / 29 for i in range(30)]
    calls = [
        _call(x, round(3000 + 0.25 * x + ((i * 7) % 5 - 2) * 20))
        for i, x in enumerate(xs)
    ]
    model = fit(calls)
    assert model["method"] == "ols" and model["slope_t"] >= MIN_SLOPE_T
    assert "input_single_pass" in model
    for x, want in ((500, 3125), (4000, 4000)):
        assert predict(model, {"view_chars": x})["input_tokens"] == pytest.approx(
            want, rel=0.1
        )


def test_a_slope_levered_by_one_far_view_is_not_trusted():
    calls = [_call(4000, 2200)] * 11 + [_call(6000, 2210)]
    model = fit(calls)
    assert model["method"] == "ratio"
    # 24000 chars cost far more than 2300 tokens (the weak line's answer)
    assert predict(model, {"view_chars": 24000})["input_tokens"] > 5000


def test_a_near_perfect_but_weak_line_with_three_sizes_is_not_trusted_either():
    calls = [_call(4000, 2200)] * 10 + [_call(4001, 2200), _call(6000, 2210)]
    assert fit(calls)["method"] == "ratio"


def test_noise_at_nearly_one_size_is_not_a_slope():
    ys = [2200, 2900, 2100, 3100, 2000, 2800, 2300, 2950]
    xs = [4000 + 10 * i for i in range(8)]
    assert _line([float(x) for x in xs], [float(y) for y in ys]) is None


def test_the_ratio_fallback_anchors_its_intercept_in_the_data():
    # the smallest cost less what the anchor slope says the smallest view adds; one
    # view size has no slope of its own, so the anchor is the prior's
    b0, b1 = _ratio([4000.0] * 3, [2200.0] * 3)
    assert b0 == pytest.approx(2200 - 0.27 * 4000) and b1 == pytest.approx(0.27)
    # two sizes: the data's own slope (0.3 here) anchors, not the prior's
    b0, b1 = _ratio([20000.0, 21000.0], [9000.0, 9300.0])
    assert b0 == pytest.approx(9000 - 0.3 * 20000) and b1 == pytest.approx(0.3)
    # a flat slope is raised to the plausible minimum (1/6 token per char)
    b0, b1 = _ratio([4000.0] * 11 + [6000.0], [2200.0] * 11 + [2210.0])
    assert b0 == pytest.approx(2200 - 4000 / 6) and b1 > 0
    # far views cheaper than that still clamp the intercept at zero (#99's item 3 is
    # the case where the data's slope keeps it above zero)
    b0, b1 = _ratio([10000.0, 20000.0], [1000.0, 2000.0])
    assert b0 == 0.0 and b1 == pytest.approx(0.1)
    b0, _ = _ratio([2000.0, 24000.0, 24000.0], [1500.0, 4900.0, 5100.0])
    assert b0 > 500  # the prior's slope priced a 1-char view at 0 here


def test_near_equal_far_views_lever_as_one_size():
    # a cluster at 4000-4010 plus two far views a few chars apart is the same data as
    # the cluster at exactly 4000: both are refused as a line one far place decides
    xs_exact = [4000.0] * 10 + [23990.0, 24000.0]
    xs_near = [4000.0 + i for i in range(10)] + [23990.0, 24000.0]
    wobble = [5.0, -5.0] * 6

    def costs(xs):
        return [1100 + 0.27 * x + w for x, w in zip(xs, wobble)]

    assert _line(xs_exact, costs(xs_exact)) is None
    assert _line(xs_near, costs(xs_near)) is None  # was trusted: each size levered alone


def test_a_line_one_far_view_decides_is_refused_even_when_plausible():
    # exact fit (no standard error) and a slope of 0.1 tok/char: only the lever test catches it
    calls = [_call(4000, 2200)] * 11 + [_call(6000, 2400)]
    model = fit(calls)
    assert model["method"] == "ratio"
    assert predict(model, {"view_chars": 24000})["input_tokens"] > 5000


def test_an_exact_fit_reports_no_t_and_stays_json():
    import json

    xs = [1000, 2000, 3000, 4000]
    model = fit([_call(x, 1000 + x // 4) for x in xs])
    assert model["method"] == "ols" and model["slope_t"] is None
    json.dumps(model, allow_nan=False)


def test_three_points_are_never_a_line():
    # one of three always has the leverage to be set aside, and two make no line
    xs = [1000.0, 5000.0, 9000.0]
    assert _line(xs, [1100 + 0.27 * x for x in xs]) is None


def test_four_points_whose_rest_has_one_degree_of_freedom_need_its_t():
    # set aside the far view: three left, 1 df, so the rest's t must reach 12.71
    xs = [1000.0, 1500.0, 2000.0, 9000.0]
    assert _line(xs, [1370.0, 1535.0, 1640.0, 3530.0]) is None  # rest t ≈ 7.8 < 12.71
    assert _line(xs, [1370.0, 1510.0, 1640.0, 3530.0]) is not None  # rest t ≈ 47


def test_a_jittered_cluster_plus_one_far_view_is_refused():
    xs = [4000.0 + d for d in (-300, -240, -180, -120, -60, 0, 60, 120, 180, 240, 300)]
    ys = [1100 + 0.27 * x + (30 if i % 2 else -30) for i, x in enumerate(xs)]
    assert _line(xs + [6000.0], ys + [2400.0]) is None


def test_a_far_view_that_pulls_a_clean_line_is_refused():
    xs = [1000.0 + 400 * i for i in range(11)]
    ys = [1100 + 0.27 * x for x in xs]
    assert _line(xs, ys) is not None
    assert _line(xs + [20000.0], ys + [(1100 + 0.27 * 20000) / 2]) is None


def test_two_far_reruns_lever_together():
    calls = [_call(4000, 2200)] * 10 + [_call(6000, 2400)] * 2
    assert fit(calls)["method"] == "ratio"


def test_a_far_view_on_the_line_is_kept():
    xs = [1000.0 + 400 * i for i in range(11)] + [20000.0]
    assert _line(xs, [1100 + 0.27 * x for x in xs]) is not None


def test_evenly_spread_sizes_do_not_chain_into_one_group():
    from astern.estimate import _size_groups

    xs = [1000.0 + 230.0 * i for i in range(101)]  # 1% of the range apart
    assert len(set(_size_groups(xs).values())) > 50
    assert _line(xs, [1100 + 0.27 * x + (-1) ** i * 20 for i, x in enumerate(xs)])


def test_a_far_cluster_wider_than_a_size_group_still_levers_as_one():
    # one far view 250 chars below the others split the cluster into two size groups,
    # neither of which had the leverage to be set aside
    near = [
        3500.0,
        3610.0,
        3720.0,
        3830.0,
        3940.0,
        4050.0,
        4160.0,
        4270.0,
        4380.0,
        4490.0,
    ]
    xs = near + [23750.0, 23990.0, 24000.0]
    wobble = [250.0, -250.0, 200.0, -300.0, 280.0] * 3
    ys = [1100 + 0.27 * x + w for x, w in zip(xs, wobble)]
    assert _line(xs, ys) is None


def _retried(x, tokens):
    return {**_call(x, round(tokens * 2.1)), "num_turns": 2}


def test_a_smallest_view_that_retried_does_not_price_small_views():
    def cost(x):
        return 1100 + 0.27 * x

    calls = [_retried(2500, cost(2500))]
    calls += [_call(x, round(cost(x))) for x in (15000, 24000, 24000, 24000)]
    model = fit(calls)
    assert model["method"] == "ratio"
    small = predict(model, {"view_chars": 2000})["input_tokens"]
    assert small == pytest.approx(cost(2000), rel=0.15)  # was more than twice that


def test_retries_are_still_paid_for_by_the_views_they_resend():
    calls = [_call(4000, 2200), _call(4000, 2200), _retried(4000, 2200)]
    model = fit(calls)
    assert model["method"] == "ratio"
    total = 3 * predict(model, {"view_chars": 4000})["input_tokens"]
    assert total == pytest.approx(2200 * 4.1, rel=0.01)


def test_when_every_call_retried_the_fallback_uses_them_all():
    model = fit([_retried(4000, 2200), _retried(4000, 2200)])
    assert predict(model, {"view_chars": 4000})["input_tokens"] == round(2200 * 2.1)


def test_a_near_bulk_is_not_set_aside_for_one_far_view():
    # 30 honest views in 4000-4500 and one at the cap: the bulk spans little of the gap,
    # but it is what the line is checked against, not what is set aside
    xs = [4000.0 + 500 * i / 29 for i in range(30)] + [24000.0]
    wobble = [40.0, -35.0, 20.0, -30.0, 10.0] * 7
    assert _line(xs, [1100 + 0.27 * x + w for x, w in zip(xs, wobble)]) is not None


NEAR = [3500.0 + 110 * i for i in range(10)]  # ten views at 3500 to 4490
FAR = [23750.0 + 25 * i for i in range(11)]  # eleven at 23750 to 24000
WOBBLE = [5.0, -4.0, 3.0, -5.0, 4.0, -3.0, 2.0]


def _costs(xs, slope=0.27):
    return [1100 + slope * x + WOBBLE[i % len(WOBBLE)] for i, x in enumerate(xs)]


def test_a_far_majority_that_costs_more_does_not_decide_the_slope():
    # a far cluster was tested only when it held at most half of the views (#134)
    far_costs = _costs(FAR, 0.27 * 1.6)
    for near, far in ((10, 10), (10, 11), (9, 11), (5, 11)):
        ys = _costs(NEAR[:near]) + far_costs[:far]
        assert _line(NEAR[:near] + FAR[:far], ys) is None, (near, far)
    # the same with the majority at the near end
    assert _line(FAR[:9] + NEAR, _costs(FAR[:9], 0.27 * 1.6) + _costs(NEAR)) is None


def test_a_far_majority_that_agrees_with_the_near_views_is_kept():
    fitted = _line(NEAR + FAR, _costs(NEAR + FAR))
    assert fitted is not None and fitted["coef"][1] == pytest.approx(0.27, abs=0.01)


@pytest.mark.parametrize(
    "near_cost",
    [lambda x: 2200, lambda x: 1700 + 0.12 * x, lambda x: 3000 - 0.2 * x, lambda x: 0.7 * x - 600],
    ids=["flat", "weak", "falling", "below zero at 0"],
)  # fmt: skip
def test_near_views_whose_slope_is_no_line_to_trust_still_contradict(near_cost):
    near = [near_cost(x) + WOBBLE[i % len(WOBBLE)] for i, x in enumerate(NEAR)]
    assert _line(NEAR + FAR, near + _costs(FAR, 0.27 * 1.6)) is None
    assert _line(NEAR + FAR, near + _costs(FAR)) is None


def test_re_runs_of_a_near_view_are_one_witness():
    xs = [4000.0] * 4 + [4001.0] + FAR  # whole tokens: 2180 each, 2180 for one char more
    assert _line(xs, [float(round(1100 + 0.27 * x)) for x in xs]) is not None


@pytest.mark.parametrize(
    "near", [[3000.0, 5000.0, 8000.0], [3000.0, 3000.0, 6000.0, 9000.0]]
)
def test_near_views_that_fit_exactly_do_not_refuse_rounded_far_ones(near):
    xs = [*near, *FAR]
    assert _line(xs, [float(round(1100 + 0.27 * x)) for x in xs]) is not None


def test_two_near_sizes_with_re_runs_are_heard():
    xs = [3500.0] * 5 + [4490.0] * 5 + [23750.0 + 20 * k for k in range(13)]
    off = [-5, 3, 0, 4, -2]
    ys = [
        (1100 + 0.27 * x) * (1.6 if x > 9000 else 1) + off[i % 5]
        for i, x in enumerate(xs)
    ]
    assert _line(xs, ys) is None


def test_near_views_with_no_line_of_their_own_contradict_nothing():
    xs = [3000.0, 9000.0] + FAR
    assert _line(xs, _costs(xs)) is not None


@pytest.mark.parametrize(
    "far",
    [
        [23750.0 + 25 * k for k in range(10)] + [23000.0],
        [23000.0 + 100 * k for k in range(11)],
        [23000.0, 23750.0, 23800.0, 23900.0, 24000.0],
    ],
)
def test_a_far_cluster_with_a_nearer_view_does_not_decide_the_line(far):
    near = [3500.0 + 110 * k for k in range(10)]
    off = [-5, 3, 0, 4, -2]

    def line(dearer):
        ys = [1100 + 0.27 * x * (dearer if x > 9000 else 1) for x in near + far]
        return _line(near + far, [y + off[i % 5] for i, y in enumerate(ys)])

    assert line(1.6) is None
    assert line(1.0)["coef"][1] == pytest.approx(0.27, abs=0.001)
