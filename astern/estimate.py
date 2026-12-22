"""What will judging this batch cost? — features, a fitted model, a prediction.

The point of the whole package is to burn fewer tokens, so it must be able to say
what a run *will* burn before it burns it. Every judged session stores its
:func:`features` (all computable with no model at all) next to the usage the judge
actually reported, which makes the cost model a plain regression of a measured
quantity on free ones. :func:`fit` reads those pairs, :func:`predict` applies them,
and ``astern judge --dry-run`` prices a batch without calling anything.

Three decisions:

- **The regressor is ``view_chars``, not ``bytes``.** The judge never sees the
  transcript; it sees the view :mod:`astern.views` renders, and the view has a
  ceiling. Session bytes vary 100x, view chars vary ~3x, and the second is what is
  actually sent. ``bytes`` stays in the feature dict as the fallback proxy for
  sessions with no view yet.
- **Ordinary least squares, in stdlib.** ``numpy`` is not a dependency and three
  columns do not justify one; the normal equations solved by Gaussian elimination
  are twenty lines and exact enough for a token budget.
- **The intercept is real and must not be forced through zero.** A tool-less call
  with our own system prompt still costs ~1.1k input tokens before the view is
  added, so a proportional model under-prices short sessions by a factor of two.
- **Retries, not view size, are what the residual is made of.** Measured over ten
  real sessions on haiku, two views within 6% of each other cost 4.8k and 20.8k
  input tokens; the difference is the number of API round trips, because a
  structured answer the schema rejects is retried with the whole conversation
  resent. Restricted to the calls that took one round trip the same regression has
  R² = 0.995 — so ``fit`` reports ``input_single_pass`` and ``retry_rate`` beside
  the headline line. ``astern.judge.claude_judge`` now defaults to
  ``strict_schema=False``, which is what makes a 0% retry rate the normal case
  rather than the exception: :func:`predict` uses the ``input_single_pass`` line
  whenever the stored judgments' ``retry_rate`` for the current settings is 0 (a
  batch that has not retried once) and that line could be fitted (see :func:`_line`), and falls back to the all-calls ``input`` line
  the moment even one retry is on record — a low overall R² then has an
  explanation instead of a shrug, and a prediction says in its own output
  (``input_model``) which line priced it.

>>> pts = [{'features': {'view_chars': c, 'n_turns': 2}, 'usage':
...         {'input_tokens': 1000 + c // 4, 'output_tokens': 300}}
...        for c in (2000, 6000, 12000, 20000)]
>>> m = fit(pts)
>>> m['n'], round(m['input']['per_1k_chars']), round(m['input']['r2'], 3)
(4, 250, 1.0)
>>> p = predict(m, {'view_chars': 8000, 'n_turns': 3})
>>> p['input_tokens'], p['output_tokens']
(3000, 300)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from statistics import mean, pstdev
from typing import Any

from astern.judge import input_tokens, total_tokens
from astern.views import DFLT_MAX_CHARS

#: What one tool-less ``claude -p`` call costs before the view is added, and roughly
#: how many input tokens a char of view buys (measured 2026-09-07 on haiku). Used
#: only when nothing has been judged yet — a prior, replaced by the first real fit.
PRIOR_INPUT_INTERCEPT = 1100.0
PRIOR_INPUT_PER_CHAR = 0.27
PRIOR_OUTPUT_TOKENS = 900.0

#: Below this many observations a slope is noise; :func:`fit` reports a ratio model
#: instead and says so in ``method``.
MIN_POINTS_FOR_OLS = 3
#: ... and a slope is trusted only when the data pin it down: its t-statistic (slope over
#: its standard error) must reach this, or the two-sided 95% point of Student's t at the
#: fit's degrees of freedom when that is higher (:data:`T_CRIT_95`). Re-runs of one
#: session, or one whose last turn grew a little, sit at nearly one size, and a line
#: through them can point anywhere; a tight cluster is fine when the line through it is sure.
MIN_SLOPE_T = 3.0
#: Two-sided 95% points of Student's t for 1, 2, 3 degrees of freedom; from 4 on they are
#: under :data:`MIN_SLOPE_T`.
T_CRIT_95 = (12.71, 4.30, 3.18)
#: ... and no fewer view tokens per char than this. Every view char is sent to the judge
#: (cache reads included in the input count); prose and code run about 3.5 to 4 chars
#: per token, and no tokenizer averages six, so a weaker slope is not what a char costs
#: but a line levered by a few far views.
MIN_TOKENS_PER_VIEW_CHAR = 1 / 6
#: ... and no one view size may decide the slope. The size whose views have the most
#: leverage together (``1/n + (x - mean)² / sxx`` summed over its re-runs) is set aside
#: when that is above this, and the rest must fit a line of their own that the whole
#: line agrees with: eleven re-runs at one size plus one far view fit any line through
#: the far one exactly. A far end (:data:`FAR_CLUSTER_FRACTION`) with more than half of
#: the views, or one a little wider (:data:`APART_GAP`), is never set aside so, but the line
#: must agree with the slope of the other views (re-runs of one averaged), as far as that
#: slope is known: with three near sizes that is little, and a dear far end can pass.
MAX_LEVERAGE = 0.5
#: How far the whole slope may sit from the rest's when the rest fit exactly (no
#: standard error to judge by), as a fraction of the rest's slope.
EXACT_SLOPE_TOLERANCE = 0.1
#: A line that misses its points by less than this many tokens fits them exactly: costs are
#: whole tokens, and a fit leaves a rounding residue. No fit is surer than that: two sizes
#: one char apart say nothing of the slope.
WHOLE_TOKEN = 0.5
#: View sizes closer than this fraction of the whole range of sizes lever as one size
#: (:data:`MAX_LEVERAGE`): two far views a few chars apart are one far place, not two.
SAME_SIZE_FRACTION = 0.01
#: ... and so do the sizes at one end of the range when they span less than this fraction
#: of the gap to the next size: a far cluster is one far place however its sizes fall into
#: groups. Evenly spread sizes never do (the gap there is no wider than the span).
FAR_CLUSTER_FRACTION = 0.03
#: A wider cluster stands apart when the gap to the next size is more than this many times
#: its span. It is never set aside (that would ask the few views left for a sure line of their
#: own): the line must only agree with their slope, as far as that slope is known, as with a
#: far end that holds more than half of the views.
APART_GAP = 7.0


def _size_groups(xs: list[float]) -> dict[float, float]:
    """Each view size mapped to the smallest size of its group: sizes in sorted order
    join a group while within :data:`SAME_SIZE_FRACTION` of the range of its first
    size (not of the size before, which would chain an evenly spread run into one).

    >>> sorted(set(_size_groups([4000.0, 4010.0, 23990.0, 24000.0, 9000.0]).values()))
    [4000.0, 9000.0, 23990.0]
    """
    sizes = sorted(set(xs))
    gap = SAME_SIZE_FRACTION * (sizes[-1] - sizes[0]) if sizes else 0.0
    group: dict[float, float] = {}
    first = None
    for x in sizes:
        if first is None or x - first > gap:
            first = x
        group[x] = first
    return group


def _far_ends(
    sizes: list[float], *, fraction: float = FAR_CLUSTER_FRACTION
) -> list[set[float]]:
    """The sets of sizes at either end of *sizes* that stand far from the rest: narrower
    than *fraction* of the gap to the next size.

    >>> [sorted(place) for place in _far_ends([4000.0, 9000.0, 23700.0, 23950.0, 24000.0])]
    [[4000.0], [24000.0], [23700.0, 23950.0, 24000.0]]
    """
    sizes = sorted(set(sizes))
    ends = []
    for run in (sizes, sizes[::-1]):
        for i in range(1, len(run)):
            if abs(run[i - 1] - run[0]) < fraction * abs(run[i] - run[i - 1]):
                ends.append(set(run[:i]))
    return ends


def _least_squares(xs: list[float], ys: list[float]) -> dict[str, Any] | None:
    """The least-squares line, sure or not; ``None`` with too few points or one size."""
    if len(xs) < MIN_POINTS_FOR_OLS:
        return None
    xbar = mean(xs)
    sxx = sum((x - xbar) ** 2 for x in xs)
    fitted = _ols([[1.0, x] for x in xs], ys) if sxx > 0 else None
    return {**fitted, "sxx": sxx, "xbar": xbar} if fitted else None


def _slope_check(xs: list[float], ys: list[float]) -> dict[str, Any] | None:
    """The least-squares line if its slope is positive, significant and plausible and its
    intercept is not negative; else ``None``. ``slope_t`` is ``None`` for an exact fit."""
    fitted = _least_squares(xs, ys)
    if fitted is None:
        return None
    b0, b1 = fitted["coef"]
    if b1 < MIN_TOKENS_PER_VIEW_CHAR or b0 < 0:
        return None
    se = fitted["resid_std"] / fitted["sxx"] ** 0.5
    t = b1 / se if se > 0 else None  # None: an exact fit, as sure as data get
    df = len(xs) - 2
    need = max(MIN_SLOPE_T, T_CRIT_95[df - 1] if df <= len(T_CRIT_95) else 0.0)
    if t is not None and t < need:
        return None
    return {**fitted, "slope_t": t}


def _line(xs: list[float], ys: list[float]) -> dict[str, Any] | None:
    """The least-squares line of ``ys`` on ``xs``, or ``None`` when it would not mean
    anything: fewer than :data:`MIN_POINTS_FOR_OLS` points, one view size, a slope that
    is not significant (:data:`MIN_SLOPE_T`, :data:`T_CRIT_95`), weaker than
    :data:`MIN_TOKENS_PER_VIEW_CHAR`, or decided by one view size (:data:`MAX_LEVERAGE`),
    or a negative intercept (a small view never costs nothing). The result carries
    ``slope_t``. In practice four points are the fewest: of three, one always has the
    leverage to be set aside, and two make no line.

    >>> _line([4000.0] * 11 + [4050.0], [2200.0] * 11 + [1990.0]) is None  # not positive
    True
    >>> _line([4000.0] * 10 + [6000.0] * 2, [2200.0] * 10 + [2800.0] * 2) is None  # a lever
    True
    >>> xs = [1000.0, 2000.0, 3000.0, 4000.0]
    >>> round(_line(xs, [1000 + 0.3 * x for x in xs])['coef'][1], 3)
    0.3
    """
    fitted = _slope_check(xs, ys)
    if fitted is None:
        return None
    n, xbar, sxx = len(xs), fitted.pop("xbar"), fitted.pop("sxx")
    group = _size_groups(xs)
    # re-runs at one size, or at nearly one, lever together, and so does a far cluster
    places = [{x for x in group if group[x] == g} for g in set(group.values())]

    def leverage(place: set[float]) -> float:
        return sum(1 / n + (x - xbar) ** 2 / sxx for x in xs if x in place)

    def without(place: set[float]) -> dict[str, Any] | None:
        rest = [(x, y) for x, y in zip(xs, ys) if x not in place]
        return _slope_check([x for x, _ in rest], [y for _, y in rest])

    def agrees(alone: dict[str, Any], views: int) -> bool:
        """Whether the whole line has the slope of *alone*, a line through *views*."""
        b_rest, b_all = alone["coef"][1], fitted["coef"][1]
        se_rest = max(alone["resid_std"], WHOLE_TOKEN) / alone["sxx"] ** 0.5
        df = views - 2
        crit = max(MIN_SLOPE_T, T_CRIT_95[df - 1] if df <= len(T_CRIT_95) else 0.0)
        exact = alone["resid_std"] < WHOLE_TOKEN  # nothing but rounding to judge by
        allowed = EXACT_SLOPE_TOLERANCE * abs(b_rest) if exact else 0.0
        return abs(b_all - b_rest) <= max(allowed, crit * se_rest)

    def size(place: set[float]) -> int:
        return sum(x in place for x in xs)

    # a far end is set aside, never the bulk of the views the rest stands far from
    far = _far_ends(xs)
    lever = max(places + [p for p in far if 2 * size(p) <= n], key=leverage)
    if leverage(lever) > MAX_LEVERAGE:
        alone = without(lever)
        if alone is None or not agrees(alone, n - size(lever)):
            return None
    # an end that holds more than half of the views, or that stands apart without being tight
    # (one view of a far cluster a little nearer), is heard against the slope of the others,
    # whatever it is (flat, falling, too weak to trust): the less sure it is, the more it
    # allows, so a few near views that show no slope contradict nothing
    for bulk in _far_ends(xs, fraction=1 / APART_GAP):
        if bulk not in far or 2 * size(bulk) > n:
            costs: dict[float, list[float]] = {}  # re-runs of one view are one witness
            for x, y in zip(xs, ys):
                if x not in bulk:
                    costs.setdefault(x, []).append(y)
            alone = _least_squares(list(costs), [mean(c) for c in costs.values()])
            views = len(costs)
            if alone is None:  # two sizes: only their re-runs say how sure the slope is
                rest = [(x, y) for x, y in zip(xs, ys) if x not in bulk]
                alone = _least_squares([x for x, _ in rest], [y for _, y in rest])
                views = len(rest)
            if alone is not None and not agrees(alone, views):
                return None
    return fitted


def _anchor_slope(xs: list[float], ys: list[float]) -> float:
    """The slope :func:`_ratio` anchors its intercept with: with two view sizes or more,
    the data's own least-squares slope (not sure enough to trust as a line, but theirs),
    raised to :data:`MIN_TOKENS_PER_VIEW_CHAR` when weaker, flat or falling; with one
    size, the prior's :data:`PRIOR_INPUT_PER_CHAR`. A smallest view that retried would flatten
    the slope and over-price small views, so :func:`_ratio` gives it the calls that took
    one round trip."""
    if len(set(xs)) >= 2:
        xbar, ybar = mean(xs), mean(ys)
        sxx = sum((x - xbar) ** 2 for x in xs)
        slope = sum((x - xbar) * (y - ybar) for x, y in zip(xs, ys)) / sxx
        return max(slope, MIN_TOKENS_PER_VIEW_CHAR)
    return PRIOR_INPUT_PER_CHAR


def _ratio(
    xs: list[float], ys: list[float], *, trips: list[float] | None = None
) -> tuple[float, float]:
    """The fallback line: an intercept anchored in the data, the smallest cost less what
    the anchor slope (:func:`_anchor_slope`: the data's own when they have one, else the
    prior's) says the smallest view adds, then the slope as a ratio of sums through it,
    so one tiny view does not set the slope for all of them. (The intercept used to be
    the most under *every* point's cost less its view's share: the minimum of noisy
    points, which under-priced small views by half on a few noisy calls.) With views
    cheaper than the anchor slope implies, the intercept is 0.

    *trips*, the round trips of each call (:func:`round_trips`), keeps retries out of the
    anchor: a retry resends the whole view, which made a small view that retried look as
    dear as a big one. The intercept then comes from the calls that took one round trip,
    when any did, and what the retries cost goes to the per-char part, with the views
    they resent.

    >>> b0, b1 = _ratio([4000.0], [2200.0])
    >>> b0, round(b1, 2)
    (1120.0, 0.27)
    >>> b0, b1 = _ratio([2000.0, 24000.0, 24000.0], [1500.0, 4900.0, 5100.0])
    >>> round(b0), round(b1, 3)  # not the prior's slope, which gave (0, 0.23)
    (1167, 0.16)
    """
    once = [(x, y) for x, y, t in zip(xs, ys, trips or [1.0] * len(xs)) if t <= 1]
    ax, ay = map(list, zip(*once)) if once else (xs, ys)
    slope = _anchor_slope(ax, ay)
    b0 = max(0.0, min(ay) - slope * min(ax)) if ax else 0.0
    b1 = max(0.0, (sum(ys) - b0 * len(ys)) / sum(xs)) if sum(xs) else 0.0
    return b0, b1


def features(
    session: dict[str, Any], turns: list[dict[str, Any]], view_text: str
) -> dict[str, Any]:
    """Everything about a session that costs no tokens to know.

    ``turns`` is the scope actually rendered (the new turns, on an incremental run),
    so the features describe the same thing the usage will.

    >>> f = features({'source': {'size': 4096}}, [{'user_prompt': 'hi', 'assistant_chars': 10,
    ...     'n_tool_calls': 2, 'n_errors': 1, 'tool_result_chars': 99, 'tools': []}], 'x' * 40)
    >>> f['bytes'], f['n_turns'], f['prose_chars'], f['view_chars'], f['view_tokens_est']
    (4096, 1, 12, 40, 10)
    """
    prompt_chars = sum(len(t.get("user_prompt", "")) for t in turns)
    assistant_chars = sum(int(t.get("assistant_chars") or 0) for t in turns)
    return {
        "bytes": int((session.get("source") or {}).get("size") or 0),
        "n_turns": len(turns),
        "n_tool_calls": sum(int(t.get("n_tool_calls") or 0) for t in turns),
        "n_errors": sum(int(t.get("n_errors") or 0) for t in turns),
        "prompt_chars": prompt_chars,
        "assistant_chars": assistant_chars,
        "prose_chars": prompt_chars + assistant_chars,
        "tool_result_chars": sum(int(t.get("tool_result_chars") or 0) for t in turns),
        "view_chars": len(view_text),
        "view_tokens_est": len(view_text) // 4,
    }


def _solve(a: list[list[float]], b: list[float]) -> list[float] | None:
    """Gaussian elimination with partial pivoting; ``None`` if singular.

    >>> _solve([[2.0, 0.0], [0.0, 4.0]], [2.0, 8.0])
    [1.0, 2.0]
    """
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            return None
        m[col], m[piv] = m[piv], m[col]
        for r in range(n):
            if r == col:
                continue
            f = m[r][col] / m[col][col]
            for c in range(col, n + 1):
                m[r][c] -= f * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


def _ols(rows: list[list[float]], y: list[float]) -> dict[str, Any] | None:
    """Least squares of ``y`` on ``rows`` (each row already carries its 1 intercept).

    >>> r = _ols([[1.0, 0.0], [1.0, 1.0], [1.0, 2.0]], [1.0, 3.0, 5.0])
    >>> [round(c, 6) for c in r['coef']], round(r['r2'], 6)
    ([1.0, 2.0], 1.0)
    """
    n, k = len(rows), len(rows[0])
    if n <= k:
        return None
    xtx = [
        [sum(rows[i][a] * rows[i][b] for i in range(n)) for b in range(k)]
        for a in range(k)
    ]
    xty = [sum(rows[i][a] * y[i] for i in range(n)) for a in range(k)]
    coef = _solve(xtx, xty)
    if coef is None:
        return None
    pred = [sum(c * v for c, v in zip(coef, row)) for row in rows]
    resid = [yi - pi for yi, pi in zip(y, pred)]
    ybar = mean(y)
    ss_tot = sum((yi - ybar) ** 2 for yi in y)
    ss_res = sum(r * r for r in resid)
    dof = max(1, n - k)
    return {
        "coef": coef,
        "n": n,
        "r2": 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0,
        "resid_std": (ss_res / dof) ** 0.5,
    }


def _points(judgments) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """(features, usage) pairs from stored judgment records; errored calls dropped."""
    out = []
    for j in judgments:
        if not isinstance(j, dict) or j.get("error"):
            continue
        f, u = j.get("features") or {}, j.get("usage") or {}
        if f.get("view_chars") and total_tokens(u):
            out.append((f, u))
    return out


#: A *non-zero* cache read does not mean a retry. Two consecutive judge calls that each
#: took exactly one round trip still read ~1.3k cached tokens: the system prompt and the
#: schema are identical between invocations and the CLI's cache window outlives one call.
#: Only a read comfortably above that block means the *conversation* was re-sent.
FIXED_CACHE_TOKENS = 2000


def round_trips(judgment: dict[str, Any]) -> int:
    """How many API calls one judge call took — recorded, else inferred from the cache.

    ``n_iterations`` (recorded since the CLI's ``usage.iterations`` was captured) is
    authoritative. Older records have only the cache read to go on, and the threshold
    it is compared against is :data:`FIXED_CACHE_TOKENS`, not zero — see there.

    >>> round_trips({'usage': {'n_iterations': 3}})
    3
    >>> round_trips({'usage': {'cache_read_input_tokens': 5197}})
    2
    >>> round_trips({'usage': {'cache_read_input_tokens': 1319}})
    1
    """
    n = (judgment.get("usage") or {}).get("n_iterations") or judgment.get("num_turns")
    if n:
        return int(n)
    cached = (judgment.get("usage") or {}).get("cache_read_input_tokens") or 0
    return 2 if cached > FIXED_CACHE_TOKENS else 1


def _spread(values: list[float]) -> dict[str, Any]:
    return {
        "mean": mean(values),
        "std": pstdev(values) if len(values) > 1 else 0.0,
        "n": len(values),
    }


def fit(judgments: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Fit input tokens on view size; summarise output tokens, totals and cost.

    ``judgments`` are the records :mod:`astern.lenses.synopsis` stores (each with
    ``features`` and ``usage``). When no line can be trusted (:func:`_line`: too few
    points, a slope the data do not pin down, implausibly weak or decided by one view, a
    negative intercept) the line is :func:`_ratio`'s, anchored in the data, and
    ``method`` says so.

    >>> fit([])['method']
    'prior'
    >>> fit([{'features': {'view_chars': 4000, 'n_turns': 2},
    ...       'usage': {'input_tokens': 2200, 'output_tokens': 800}}])['method']
    'ratio'
    """
    pts = _points(judgments)
    n = len(pts)
    xs = [float(f["view_chars"]) for f, _ in pts]
    ins = [float(input_tokens(u)) for _, u in pts]
    outs = [float(u.get("output_tokens") or 0) for _, u in pts]
    tots = [i + o for i, o in zip(ins, outs)]
    ok = [
        j
        for j in judgments
        if isinstance(j, dict)
        and not j.get("error")
        and (j.get("features") or {}).get("view_chars")
        and total_tokens(j.get("usage") or {})
    ]
    trips = [float(round_trips(j)) for j in ok]
    costs = [
        float(j.get("cost_usd") or 0.0)
        for j in judgments
        if isinstance(j, dict) and not j.get("error") and j.get("cost_usd") is not None
    ]
    model: dict[str, Any] = {
        "n": n,
        "method": "prior",
        "models": sorted(
            {
                str(j.get("model"))
                for j in judgments
                if isinstance(j, dict) and j.get("model")
            }
        ),
    }
    if n == 0:
        b0, b1, resid = PRIOR_INPUT_INTERCEPT, PRIOR_INPUT_PER_CHAR, PRIOR_INPUT_INTERCEPT
        r2 = None
    elif (simple := _line(xs, ins)) is None:  # too few points, or no slope to fit
        model["method"] = "ratio"
        b0, b1 = _ratio(xs, ins, trips=trips)
        resid = pstdev(ins) if n > 1 else 0.25 * mean(ins)
        r2 = None
    else:
        model["method"] = "ols"
        b0, b1 = simple["coef"]
        resid, r2 = simple["resid_std"], simple["r2"]
        model["slope_t"] = simple["slope_t"]
        multi = _ols([[1.0, x, float(f["n_turns"])] for (f, _), x in zip(pts, xs)], ins)
        if multi:
            model["input_multi"] = {
                "names": ["1", "view_chars", "n_turns"],
                "coef": multi["coef"],
                "r2": multi["r2"],
                "resid_std": multi["resid_std"],
            }
    model["input"] = {
        "intercept": b0,
        "per_char": b1,
        "per_1k_chars": b1 * 1000,
        "r2": r2,
        "resid_std": resid,
        "reads_as": f"≈ {b1 * 1000:.0f} input tokens per 1k view chars + {b0:.0f}",
    }
    model["output"] = (
        _spread(outs) if outs else {"mean": PRIOR_OUTPUT_TOKENS, "std": 0.0, "n": 0}
    )
    model["total"] = (
        _spread(tots)
        if tots
        else {"mean": PRIOR_INPUT_INTERCEPT + PRIOR_OUTPUT_TOKENS, "std": 0.0, "n": 0}
    )
    model["cost_usd"] = _spread(costs) if costs else {"mean": 0.0, "std": 0.0, "n": 0}
    # Round trips are the variance nobody sees: a structured answer the schema rejects
    # is retried with the whole conversation resent, so one session's input can be four
    # times the view it was built from. Reported separately, so a low overall R² has an
    # explanation rather than a shrug — and so the fix (fewer retries) is measurable.
    if ok:
        model["iterations"] = _spread(trips)
        model["retry_rate"] = sum(1 for t in trips if t > 1) / len(trips)
        one = [(f, u) for (f, u), t in zip(pts, trips) if t <= 1]
        if len(one) >= MIN_POINTS_FOR_OLS:
            single = _line(
                [float(f["view_chars"]) for f, _ in one],
                [float(input_tokens(u)) for _, u in one],
            )
            if single:
                b = single["coef"]
                model["input_single_pass"] = {
                    "n": len(one),
                    "intercept": b[0],
                    "per_char": b[1],
                    "per_1k_chars": b[1] * 1000,
                    "r2": single["r2"],
                    "resid_std": single["resid_std"],
                    "reads_as": f"≈ {b[1] * 1000:.0f} input tokens per 1k view chars"
                    f" + {b[0]:.0f}, on calls that took one round trip",
                }
    tot_tokens = sum(tots)
    model["cost_per_total_token"] = (
        (sum(costs) / tot_tokens) if (costs and tot_tokens) else 0.0
    )
    # view_chars per source byte: the proxy for a session that has never been viewed.
    src = [float(f.get("bytes") or 0) for f, _ in pts]
    model["view_chars_per_byte"] = (sum(xs) / sum(src)) if sum(src) else 0.0
    return model


def _input_model(model: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Which input-token regression :func:`predict` prices with, and its name.

    The single-pass line only when every judged call *on record* took one round
    trip (``retry_rate == 0``) — the moment even one retry shows up, pricing with
    the single-pass line would under-price the batch it was measured on, so the
    all-calls ``input`` line (which already bakes retries in) is the honest default.

    >>> _input_model({'input': {'per_char': 1}, 'retry_rate': 0.0,
    ...               'input_single_pass': {'per_char': 2}})[1]
    'single_pass'
    >>> _input_model({'input': {'per_char': 1}, 'retry_rate': 0.4,
    ...               'input_single_pass': {'per_char': 2}})[1]
    'all_calls'
    >>> _input_model({'input': {'per_char': 1}})[1]
    'all_calls'
    """
    single = model.get("input_single_pass")
    if single and model.get("retry_rate") == 0.0:
        return single, "single_pass"
    return model["input"], "all_calls"


def predict(model: dict[str, Any], features: dict[str, Any]) -> dict[str, Any]:
    """Predicted tokens (and cost) of judging one session, with a ±1σ band.

    ``input_model`` in the result says which regression priced it — ``single_pass``
    when the judged batch this model was fit on never retried, ``all_calls``
    otherwise (see :func:`_input_model`).

    >>> m = fit([])
    >>> p = predict(m, {'view_chars': 10000})
    >>> p['input_tokens'], p['total_tokens'] == p['input_tokens'] + p['output_tokens']
    (3800, True)
    >>> p['low'] <= p['total_tokens'] <= p['high']
    True
    >>> p['input_model']
    'all_calls'
    """
    x = float(features.get("view_chars") or 0)
    if not x and model.get("view_chars_per_byte"):
        # The bytes proxy must respect the ceiling the view itself has, or a 17 MB
        # session is priced as if the judge would read all of it. It never does.
        x = min(
            float(features.get("bytes") or 0) * model["view_chars_per_byte"],
            float(DFLT_MAX_CHARS),
        )
    inp, used = _input_model(model)
    y_in = max(0.0, inp["intercept"] + inp["per_char"] * x)
    y_out = max(0.0, float(model["output"]["mean"]))
    total = y_in + y_out
    band = float(inp["resid_std"] or 0.0) + float(model["output"]["std"] or 0.0)
    return {
        "input_tokens": round(y_in),
        "output_tokens": round(y_out),
        "total_tokens": round(total),
        "low": round(max(0.0, total - band)),
        "high": round(total + band),
        "cost_usd": round(total * model.get("cost_per_total_token", 0.0), 6),
        "input_model": used,
    }
