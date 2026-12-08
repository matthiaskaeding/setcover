import math
import numbers
from collections.abc import Iterable, Mapping
from itertools import accumulate
from typing import Any, Literal, NamedTuple

import narwhals as nw
from narwhals.typing import IntoFrame

from setcovering._setcover_lib import (
    greedy_set_cover_dense_py,
    greedy_set_cover_dense_weighted_py,
    greedy_set_cover_dense_weighted_with_owner_py,
    greedy_set_cover_dense_with_owner_py,
)


class Step(NamedTuple):
    """One greedy selection, in the order the solver made it."""

    set: Any
    step: int
    n_new: int
    n_cum: int


class WeightedStep(NamedTuple):
    """One weighted greedy selection, in the order the solver made it."""

    set: Any
    step: int
    n_new: int
    n_cum: int
    weight: float
    weight_cum: float


def _dense_rank_expr(expr: nw.Expr) -> nw.Expr:
    ranked = expr.rank(method="dense") - 1
    return ranked.cast(nw.Int64)


def _validate_weight_value(label: Any, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise TypeError(
            f"Weight for set {label!r} must be a real number; got {type(value).__name__}"
        )
    w = float(value)
    if not math.isfinite(w) or w < 0.0:
        raise ValueError(
            f"Invalid weight for set {label!r}: {value!r} "
            "(weights must be finite and non-negative)"
        )
    return 0.0 if w == 0.0 else w


def _extract_weights_from_mapping(
    labels: list[Any], weights: Mapping[Any, float]
) -> list[float]:
    if not isinstance(weights, Mapping):
        raise TypeError(
            "weights must be a mapping from set labels to numbers; "
            f"got {type(weights).__name__}"
        )
    result: list[float] = []
    for label in labels:
        if label not in weights:
            raise ValueError(f"Missing weight for set {label!r}")
        result.append(_validate_weight_value(label, weights[label]))
    return result


def map_to_ints(df_native: IntoFrame, set_col: str, el_col: str) -> nw.DataFrame:
    """
    Map arbitrary set/element identifiers to contiguous integer IDs.

    Returns the original labels alongside their ids — `set`, `set_int`,
    `element`, `element_int` — so callers can map results back.

    The mapping is generated via dense ranking so that each unique value maps to
    a stable integer in the range [0, n-1].
    This will drop missing values and duplicate (set, element) pairs silently.
    Duplicates must go: the solver scores a candidate set by counting its
    elements, so a repeated pair would inflate that set's apparent gain.
    """
    df = nw.from_native(df_native, eager_only=True)
    sets = nw.col(set_col)
    elements = nw.col(el_col)

    return (
        df.select(set_col, el_col)
        .drop_nulls()
        .unique([set_col, el_col])
        .select(
            sets.alias("set"),
            _dense_rank_expr(sets).alias("set_int"),
            elements.alias("element"),
            _dense_rank_expr(elements).alias("element_int"),
        )
    )


def _map_to_ints_weighted(
    df_native: IntoFrame, set_col: str, el_col: str, weight_col: str
) -> nw.DataFrame:
    df = nw.from_native(df_native, eager_only=True)
    valid = df.select(set_col, el_col, weight_col).drop_nulls()

    if valid.shape[0] == 0:
        return nw.DataFrame.from_dict(
            {
                "set": [],
                "set_int": [],
                "element": [],
                "element_int": [],
                "weight": [],
            },
            backend=df.implementation,
        )

    w_dtype = valid.schema[weight_col]
    if not w_dtype.is_numeric():
        raise TypeError(f"weight_col {weight_col!r} must be numeric; got {w_dtype}")

    valid = valid.with_columns(nw.col(weight_col).cast(nw.Float64).alias("_weight"))

    if not valid.select(nw.col("_weight").is_finite().all()).item():
        raise ValueError("Weights must be finite and non-negative (found NaN or Inf)")
    if valid.select((nw.col("_weight") < 0.0).any()).item():
        raise ValueError(
            "Weights must be finite and non-negative (found negative weight)"
        )

    # Check for conflicting weights across rows of the same set before
    # deduplicating (set, element) pairs so conflicting duplicates are caught.
    per_set_w = valid.group_by(set_col).agg(
        nw.col("_weight").min().alias("w_min"),
        nw.col("_weight").max().alias("w_max"),
    )
    conflicts = per_set_w.filter(nw.col("w_min") != nw.col("w_max"))
    if conflicts.shape[0] > 0:
        bad_set = conflicts.get_column(set_col).to_list()[0]
        w_min = conflicts.get_column("w_min").to_list()[0]
        w_max = conflicts.get_column("w_max").to_list()[0]
        raise ValueError(
            f"Conflicting weights for set {bad_set!r}: found both {w_min} and {w_max}"
        )

    sets = nw.col(set_col)
    elements = nw.col(el_col)

    return (
        valid.unique([set_col, el_col])
        .select(
            sets.alias("set"),
            _dense_rank_expr(sets).alias("set_int"),
            elements.alias("element"),
            _dense_rank_expr(elements).alias("element_int"),
            nw.col("_weight").alias("weight"),
        )
        .sort("set_int", "element_int")
    )


def setcover(
    data: IntoFrame | Mapping[Any, Iterable[Any]],
    set_col: str | None = None,
    el_col: str | None = None,
    output: Literal["sets", "pairs"] = "sets",
    weight_col: str | None = None,
    weights: Mapping[Any, float] | None = None,
):
    """
    Greedy set cover solver (unweighted or weighted via Chvátal's heuristic).

    Accepts either a DataFrame-like (pandas/polars via Narwhals) with `set_col`
    and `el_col`, or a mapping from set labels to iterables of elements. The
    mapping path assumes no DataFrame backend is installed.

    When `weight_col` (DataFrame input) or `weights` (mapping from set label to
    non-negative finite weight, supported for both mapping and DataFrame inputs)
    is provided, runs Chvátal's weighted greedy heuristic, choosing the unused
    set minimizing `weight / gain` at each step. Zero-weight sets with positive
    gain are preferred over positive-weight sets (ties among zero-weight sets
    break by largest gain, then lowest set label).

    Results come back in greedy selection order, so any prefix is itself a good
    partial cover.

    `output` selects the return shape:

    - `"sets"` (default) — one row per chosen set, with `step`, `n_new` (that
      pick's marginal gain) and `n_cum` (the running total). When weighted, also
      includes `weight` and `weight_cum` (cumulative cost). A native DataFrame
      in the input's backend, or a list of `Step` / `WeightedStep` named tuples
      from a mapping.
    - `"pairs"` — the cover expanded to one row per element, columns `set` and
      `element`, matching what `RcppGreedySetCover`'s `greedySetCover()`
      returns. Each element appears exactly once, attributed to whichever
      chosen set reached it first, so it is a partition of the universe rather
      than a join. A native DataFrame, or a list of tuples.
    """
    if output not in ("sets", "pairs"):
        raise ValueError(f"output must be 'sets' or 'pairs', got {output!r}")

    if weight_col is not None and weights is not None:
        raise ValueError("Specify at most one of weight_col or weights, not both")

    # Both column names or neither: one alone is always a mistake, and without
    # this check it falls through to the mapping path and reports the wrong
    # problem.
    if (set_col is None) != (el_col is None):
        given, missing = (
            ("set_col", "el_col") if el_col is None else ("el_col", "set_col")
        )
        raise ValueError(
            f"{given} was given without {missing}; pass both for a DataFrame, "
            "or neither for a mapping"
        )

    is_weighted = weight_col is not None or weights is not None

    # DataFrame path
    if set_col is not None and el_col is not None:
        if isinstance(data, Mapping):
            raise TypeError(
                "set_col and el_col are for DataFrame input, but data is a "
                "mapping; drop them to solve the mapping directly"
            )
        if set_col == el_col:
            raise ValueError(
                f"set_col and el_col must name different columns, both are {set_col!r}"
            )
        if weight_col is not None and weight_col in (set_col, el_col):
            raise ValueError(
                f"weight_col must name a different column from set_col and el_col; "
                f"got {weight_col!r}"
            )

        available = list(nw.from_native(data, eager_only=True).columns)
        required = (
            (set_col, el_col, weight_col)
            if weight_col is not None
            else (set_col, el_col)
        )
        absent = [c for c in required if c not in available]
        if absent:
            raise ValueError(
                f"column(s) {absent} not found in data; available columns are {available}"
            )

        if weights is not None and not isinstance(weights, Mapping):
            raise TypeError(
                "weights must be a mapping from set labels to numbers; "
                f"got {type(weights).__name__}"
            )

        if weight_col is not None:
            df = _map_to_ints_weighted(data, set_col, el_col, weight_col)
            dfl = (
                df.group_by("set", "set_int")
                .agg(
                    nw.col("element_int").len().alias("n"),
                    nw.col("weight").min().alias("weight"),
                )
                .sort("set_int")
            )
            labels = dfl.get_column("set").to_list()
            set_weights: list[float] | None = dfl.get_column("weight").to_list()
        else:
            df = map_to_ints(data, set_col, el_col).sort("set_int", "element_int")
            dfl = (
                df.group_by("set", "set_int")
                .agg(nw.col("element_int").len().alias("n"))
                .sort("set_int")
            )
            labels = dfl.get_column("set").to_list()
            set_weights = (
                _extract_weights_from_mapping(labels, weights)
                if weights is not None
                else None
            )

        # Build sets as list of lists. We know element_int are dense integers without nulls
        sets = []
        start = 0
        elements_int = df.get_column("element_int").to_list()
        for n in dfl.get_column("n"):
            sets.append(elements_int[start : start + n])
            start += n

        # An empty frame — no rows, or every row dropped as null — has no max.
        # pandas returns NaN and Polars returns None, and both blow up in the
        # binding rather than yielding an empty cover. The universe is empty, so
        # the solver has nothing to pick.
        if df.shape[0]:
            universe_size = int(df.get_column("element_int").max()) + 1
        else:
            universe_size = 0

        if is_weighted:
            assert set_weights is not None
            if output == "pairs":
                w_picks, owner = greedy_set_cover_dense_weighted_with_owner_py(
                    universe_size, sets, set_weights
                )
                step_of_set = {
                    set_idx: step for step, (set_idx, _, _) in enumerate(w_picks)
                }
            else:
                w_picks = greedy_set_cover_dense_weighted_py(
                    universe_size, sets, set_weights
                )
        else:
            if output == "pairs":
                picks, owner = greedy_set_cover_dense_with_owner_py(universe_size, sets)
                step_of_set = {set_idx: step for step, (set_idx, _) in enumerate(picks)}
            else:
                picks = greedy_set_cover_dense_py(universe_size, sets)

        if output == "pairs":
            # element_int is a dense rank, so sorting by it lines the labels up
            # with owner, which the solver indexed by element.
            el_labels = (
                df.unique(["element_int"])
                .sort("element_int")
                .get_column("element")
                .to_list()
            )
            order = sorted(
                range(universe_size), key=lambda e: (step_of_set[owner[e]], e)
            )
            return nw.DataFrame.from_dict(
                {
                    "set": [labels[owner[e]] for e in order],
                    "element": [el_labels[e] for e in order],
                },
                backend=df.implementation,
            ).to_native()

        if is_weighted:
            n_new = [gain for _, gain, _ in w_picks]
            chosen_weights = [w for _, _, w in w_picks]
            solution = nw.DataFrame.from_dict(
                {
                    "set": [labels[idx] for idx, _, _ in w_picks],
                    "step": list(range(len(w_picks))),
                    "n_new": n_new,
                    "n_cum": list(accumulate(n_new)),
                    "weight": chosen_weights,
                    "weight_cum": list(accumulate(chosen_weights)),
                },
                backend=df.implementation,
            )
            return solution.to_native()

        n_new = [gain for _, gain in picks]
        solution = nw.DataFrame.from_dict(
            {
                "set": [labels[idx] for idx, _ in picks],
                "step": list(range(len(picks))),
                "n_new": n_new,
                "n_cum": list(accumulate(n_new)),
            },
            backend=df.implementation,
        )
        return solution.to_native()

    # Mapping path (set_label -> iterable of elements)
    if not isinstance(data, Mapping):
        # A DataFrame reaching here means the caller forgot the column names.
        if hasattr(data, "columns"):
            raise TypeError(
                "data looks like a DataFrame; pass set_col and el_col to name "
                "the set and element columns"
            )
        raise TypeError(
            "data must be a DataFrame with set_col/el_col, or a mapping of "
            f"set -> elements; got {type(data).__name__}"
        )

    if weight_col is not None:
        raise ValueError(
            "weight_col is only supported for DataFrame input; "
            "pass weights as a mapping instead"
        )

    elem_to_id: dict[Any, int] = {}
    labels = []
    sets_int: list[list[int]] = []
    for label, subset in data.items():
        if not isinstance(subset, Iterable) or isinstance(subset, (str, bytes)):
            raise TypeError("each mapping value must be an iterable of elements")
        labels.append(label)
        ids = []
        for el in subset:
            if el not in elem_to_id:
                elem_to_id[el] = len(elem_to_id)
            ids.append(elem_to_id[el])
        # De-duplicate within a set while preserving insertion order
        deduped = list(dict.fromkeys(ids))
        sets_int.append(deduped)

    universe_size = len(elem_to_id)

    if weights is not None:
        set_weights = _extract_weights_from_mapping(labels, weights)
        if output == "pairs":
            w_picks, owner = greedy_set_cover_dense_weighted_with_owner_py(
                universe_size, sets_int, set_weights
            )
            el_labels = list(elem_to_id)  # insertion order matches the assigned ids
            step_of_set = {
                set_idx: step for step, (set_idx, _, _) in enumerate(w_picks)
            }
            order = sorted(
                range(universe_size), key=lambda e: (step_of_set[owner[e]], e)
            )
            return [(labels[owner[e]], el_labels[e]) for e in order]

        w_picks = greedy_set_cover_dense_weighted_py(
            universe_size, sets_int, set_weights
        )
        cum_n = accumulate(gain for _, gain, _ in w_picks)
        cum_w = accumulate(w for _, _, w in w_picks)
        return [
            WeightedStep(
                set=labels[idx],
                step=step,
                n_new=gain,
                n_cum=n_cum,
                weight=w,
                weight_cum=w_cum,
            )
            for step, ((idx, gain, w), n_cum, w_cum) in enumerate(
                zip(w_picks, cum_n, cum_w)
            )
        ]

    if output == "pairs":
        picks, owner = greedy_set_cover_dense_with_owner_py(universe_size, sets_int)
        el_labels = list(elem_to_id)  # insertion order matches the assigned ids
        step_of_set = {set_idx: step for step, (set_idx, _) in enumerate(picks)}
        order = sorted(range(universe_size), key=lambda e: (step_of_set[owner[e]], e))
        return [(labels[owner[e]], el_labels[e]) for e in order]

    picks = greedy_set_cover_dense_py(universe_size, sets_int)

    cumulative = accumulate(gain for _, gain in picks)
    return [
        Step(set=labels[idx], step=step, n_new=gain, n_cum=n_cum)
        for step, ((idx, gain), n_cum) in enumerate(zip(picks, cumulative))
    ]


__all__ = ["Step", "WeightedStep", "setcover"]
