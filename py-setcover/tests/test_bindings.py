import random

import pandas as pd
import polars as pl
import pytest
from setcovering import Step, WeightedStep, map_to_ints, setcover


def test_map_to_ints_dense_ids_with_pandas():
    df = pd.DataFrame(
        {
            "set_name": ["alpha", "beta", "alpha", "gamma"],
            "element": ["foo", "foo", "bar", "baz"],
        }
    )

    result = map_to_ints(df, "set_name", "element").to_native()
    assert list(result.columns) == ["set", "set_int", "element", "element_int"]

    # Both id columns must be dense: exactly 0..n-1 for n unique input values.
    assert set(result["set_int"]) == set(range(df["set_name"].nunique()))
    assert set(result["element_int"]) == set(range(df["element"].nunique()))


def _series_to_list(series):
    if hasattr(series, "tolist"):
        return series.tolist()
    if hasattr(series, "to_list"):
        return series.to_list()
    return list(series)


def _col(frame, name):
    return _series_to_list(frame[name])


def test_set_cover_basic_dataframe():
    df = pd.DataFrame(
        {
            "set_name": ["A", "A", "B", "C"],
            "element": [1, 2, 2, 3],
        }
    )
    result = setcover(df, "set_name", "element")

    assert isinstance(result, pd.DataFrame)
    assert list(result.columns) == ["set", "step", "n_new", "n_cum"]
    assert _col(result, "set") == ["A", "C"]
    assert _col(result, "step") == [0, 1]
    assert _col(result, "n_new") == [2, 1]
    assert _col(result, "n_cum") == [2, 3]


def test_set_cover_polars_dataframe():
    df = pl.DataFrame(
        {
            "bucket": ["X", "Y", "Z", "X"],
            "item": ["hat", "hat", "scarf", "glove"],
        }
    )
    result = setcover(df, "bucket", "item")

    assert isinstance(result, pl.DataFrame)
    assert _col(result, "set") == ["X", "Z"]
    assert _col(result, "n_new") == [2, 1]


def test_set_cover_returns_greedy_order_not_sorted():
    # B is the best first pick (3 new elements), then C. Sorting alphabetically
    # would put A first, which is exactly the information we want preserved.
    df = pd.DataFrame(
        {
            "set_name": ["A", "A", "B", "B", "B", "C", "C"],
            "element": [10, 20, 10, 20, 30, 40, 50],
        }
    )
    result = setcover(df, "set_name", "element")

    assert _col(result, "set") == ["B", "C"]
    assert _col(result, "n_new") == [3, 2]
    assert _col(result, "n_cum") == [3, 5]


def test_n_cum_reaches_universe_size():
    df = pd.DataFrame(
        {
            "set_name": ["A", "A", "A", "B", "B", "B", "C", "C", "C"],
            "element": [1, 2, 3, 3, 4, 5, 5, 6, 7],
        }
    )
    result = setcover(df, "set_name", "element")

    assert _col(result, "n_cum")[-1] == df["element"].nunique()


def test_set_cover_ignores_missing_rows():
    df = pd.DataFrame(
        {
            "bucket": ["north", "south", None, "west"],
            "element": [1, None, 2, 3],
        }
    )
    result = setcover(df, "bucket", "element")
    assert sorted(_col(result, "set")) == ["north", "west"]


def test_map_to_ints_drops_duplicate_pairs():
    df = pd.DataFrame(
        {
            "set_name": ["A", "A", "A", "B"],
            "element": ["x", "x", "y", "x"],
        }
    )
    result = map_to_ints(df, "set_name", "element").to_native()
    assert result.shape[0] == 3


def test_set_cover_unaffected_by_duplicate_rows():
    # A covers {1,2}, B covers {1,2,3}, C covers {4,5}. Greedy should take B
    # then C. Repeating the (A,1) row must not inflate A's apparent gain to 4
    # and pull it into the cover.
    rows = {
        "set_name": ["A", "A", "A", "A", "B", "B", "B", "C", "C"],
        "element": [1, 1, 1, 2, 1, 2, 3, 4, 5],
    }
    with_dups = setcover(pd.DataFrame(rows), "set_name", "element")
    deduped = setcover(pd.DataFrame(rows).drop_duplicates(), "set_name", "element")

    assert _col(with_dups, "set") == ["B", "C"]
    assert _col(with_dups, "n_new") == [3, 2]
    assert _col(with_dups, "set") == _col(deduped, "set")


def test_set_cover_with_mapping_returns_steps():
    sets = {"A": [1, 2], "B": [2], "C": [3]}
    res = setcover(sets)

    assert res == [
        Step(set="A", step=0, n_new=2, n_cum=2),
        Step(set="C", step=1, n_new=1, n_cum=3),
    ]
    # Named tuples stay tuple-like, so a prefix is a partial cover.
    assert res[0].set == "A"
    assert [s.set for s in res[:1]] == ["A"]


def test_empty_dataframe_returns_empty_result():
    # An empty frame has no max element_int: pandas gives NaN, Polars gives
    # None, and both used to reach the binding and raise TypeError.
    for empty in (pd.DataFrame({"s": [], "e": []}), pl.DataFrame({"s": [], "e": []})):
        result = setcover(empty, "s", "e")
        assert result.shape[0] == 0
        assert list(result.columns) == ["set", "step", "n_new", "n_cum"]


def test_all_null_rows_are_treated_as_empty():
    df = pd.DataFrame({"s": [None, None], "e": [None, None]})
    result = setcover(df, "s", "e")

    assert result.shape[0] == 0
    assert list(result.columns) == ["set", "step", "n_new", "n_cum"]


def test_empty_mapping_returns_no_picks():
    assert setcover({}) == []


def test_mapping_of_only_empty_sets_returns_no_picks():
    assert setcover({"A": [], "B": []}) == []


def test_mapping_skips_empty_sets():
    res = setcover({"A": [], "B": [1]})

    assert [s.set for s in res] == ["B"]
    assert res[0].n_new == 1


def test_pairs_expands_the_cover_to_one_row_per_element():
    df = pd.DataFrame(
        {
            "set_name": ["A", "A", "B", "B", "B", "C", "C"],
            "element": [10, 20, 10, 20, 30, 40, 50],
        }
    )
    result = setcover(df, "set_name", "element", output="pairs")

    assert list(result.columns) == ["set", "element"]
    assert _col(result, "set") == ["B", "B", "B", "C", "C"]
    assert _col(result, "element") == [10, 20, 30, 40, 50]


def test_pairs_partitions_the_universe():
    # Every element exactly once, attributed to whichever chosen set reached it
    # first -- a partition, not a join. 20 is in both A and B but appears once.
    df = pd.DataFrame(
        {
            "set_name": ["A", "A", "B", "B", "B", "C", "C"],
            "element": [10, 20, 10, 20, 30, 40, 50],
        }
    )
    result = setcover(df, "set_name", "element", output="pairs")
    elements = _col(result, "element")

    assert sorted(elements) == sorted(df["element"].unique())
    assert len(elements) == len(set(elements))

    # Every emitted pair must actually exist in the input.
    real = set(map(tuple, df.drop_duplicates().to_numpy()))
    assert all((s, e) in real for s, e in zip(_col(result, "set"), elements))


def test_pairs_agrees_with_the_picks_table():
    df = pd.DataFrame(
        {
            "set_name": ["A", "A", "A", "B", "B", "B", "C", "C", "C"],
            "element": [1, 2, 3, 3, 4, 5, 5, 6, 7],
        }
    )
    picks = setcover(df, "set_name", "element")
    prs = setcover(df, "set_name", "element", output="pairs")

    # Same sets, same order, and each set owns exactly n_new elements.
    assert _col(prs, "set")[:1] == _col(picks, "set")[:1]
    counts = pd.Series(_col(prs, "set")).value_counts()
    for label, n_new in zip(_col(picks, "set"), _col(picks, "n_new")):
        assert counts[label] == n_new


def test_pairs_on_polars_and_empty_input():
    result = setcover(
        pl.DataFrame({"s": ["A", "A", "B"], "e": [1, 2, 2]}), "s", "e", output="pairs"
    )
    assert isinstance(result, pl.DataFrame)
    assert _col(result, "set") == ["A", "A"]

    empty = setcover(pd.DataFrame({"s": [], "e": []}), "s", "e", output="pairs")
    assert empty.shape[0] == 0
    assert list(empty.columns) == ["set", "element"]


def test_pairs_from_a_mapping():
    res = setcover({"A": [10, 20], "B": [10, 20, 30], "C": [40, 50]}, output="pairs")
    assert res == [("B", 10), ("B", 20), ("B", 30), ("C", 40), ("C", 50)]


def test_unknown_output_mode_is_rejected():
    with pytest.raises(ValueError, match="output must be"):
        setcover({"A": [1]}, output="labels")


def test_mapping_and_dataframe_paths_agree():
    sets = {"A": [10, 20], "B": [10, 20, 30], "C": [40, 50]}
    rows = [(label, el) for label, els in sets.items() for el in els]
    df = pd.DataFrame(rows, columns=["set_name", "element"])

    from_mapping = setcover(sets)
    from_frame = setcover(df, "set_name", "element")

    assert [s.set for s in from_mapping] == _col(from_frame, "set")
    assert [s.n_new for s in from_mapping] == _col(from_frame, "n_new")
    assert [s.n_cum for s in from_mapping] == _col(from_frame, "n_cum")


def test_one_column_name_without_the_other_is_rejected():
    df = pd.DataFrame({"s": ["A"], "e": [1]})

    with pytest.raises(ValueError, match="set_col was given without el_col"):
        setcover(df, "s")
    with pytest.raises(ValueError, match="el_col was given without set_col"):
        setcover(df, el_col="e")


def test_missing_columns_are_named_alongside_what_is_available():
    df = pd.DataFrame({"s": ["A"], "e": [1]})

    with pytest.raises(ValueError, match=r"\['nope'\] not found"):
        setcover(df, "nope", "e")
    with pytest.raises(ValueError, match=r"available columns are \['s', 'e'\]"):
        setcover(df, "s", "nope")


def test_the_same_column_for_sets_and_elements_is_rejected():
    df = pd.DataFrame({"s": ["A"], "e": [1]})

    with pytest.raises(ValueError, match="must name different columns"):
        setcover(df, "s", "s")


def test_column_names_with_a_mapping_are_rejected():
    with pytest.raises(TypeError, match="but data is a mapping"):
        setcover({"A": [1, 2]}, "s", "e")


def test_a_dataframe_without_column_names_says_so():
    df = pd.DataFrame({"s": ["A"], "e": [1]})

    with pytest.raises(TypeError, match="pass set_col and el_col"):
        setcover(df)


def test_a_wholly_wrong_type_is_rejected():
    with pytest.raises(TypeError, match="got list"):
        setcover([("A", 1), ("A", 2)])


def test_mapping_values_must_be_iterables_of_elements():
    with pytest.raises(TypeError, match="iterable of elements"):
        setcover({"A": 1})
    # A string is iterable but almost never what the caller meant.
    with pytest.raises(TypeError, match="iterable of elements"):
        setcover({"A": "abc"})


def _textbook_weighted_greedy(sets: dict, weights: dict) -> list[WeightedStep]:
    """Independent pure-Python textbook Chvátal greedy oracle."""
    labels = list(sets.keys())
    members = [list(dict.fromkeys(sets[k])) for k in labels]
    w_list = [0.0 if float(weights[k]) == 0.0 else float(weights[k]) for k in labels]
    uncovered = {e for m in members for e in m}
    used = [False] * len(labels)
    out: list[WeightedStep] = []
    n_cum = 0
    w_cum = 0.0

    while uncovered:
        best_i = None
        best_g = 0
        best_w = 0.0
        for i, m in enumerate(members):
            if used[i]:
                continue
            g = sum(1 for e in m if e in uncovered)
            if g == 0:
                continue
            w = w_list[i]
            if best_i is None:
                take = True
            elif w == 0.0 and best_w == 0.0:
                take = g > best_g
            else:
                take = (w * best_g) < (best_w * g)
            if take:
                best_i = i
                best_g = g
                best_w = w
        if best_i is None:
            break
        used[best_i] = True
        newly = [e for e in members[best_i] if e in uncovered]
        for e in newly:
            uncovered.remove(e)
        n_new = len(newly)
        n_cum += n_new
        w_cum += w_list[best_i]
        out.append(
            WeightedStep(
                set=labels[best_i],
                step=len(out),
                n_new=n_new,
                n_cum=n_cum,
                weight=w_list[best_i],
                weight_cum=w_cum,
            )
        )
    return out


def test_weighted_dataframe_pandas_and_polars():
    # A covers {1,2,3} at cost 10 (3.33/el); B covers {1,2} at cost 2 (1.0/el);
    # C covers {3} at cost 2 (2.0/el). Weighted greedy picks B then C (cost 4).
    rows = {
        "set_name": ["A", "A", "A", "B", "B", "C"],
        "element": [1, 2, 3, 1, 2, 3],
        "cost": [10.0, 10.0, 10.0, 2.0, 2.0, 2.0],
    }
    for cls in (pd.DataFrame, pl.DataFrame):
        df = cls(rows)
        res = setcover(df, "set_name", "element", weight_col="cost")
        assert isinstance(res, cls)
        assert list(res.columns) == [
            "set",
            "step",
            "n_new",
            "n_cum",
            "weight",
            "weight_cum",
        ]
        assert _col(res, "set") == ["B", "C"]
        assert _col(res, "step") == [0, 1]
        assert _col(res, "n_new") == [2, 1]
        assert _col(res, "n_cum") == [2, 3]
        assert _col(res, "weight") == [2.0, 2.0]
        assert _col(res, "weight_cum") == [2.0, 4.0]

        prs = setcover(df, "set_name", "element", weight_col="cost", output="pairs")
        assert isinstance(prs, cls)
        assert list(prs.columns) == ["set", "element"]
        assert _col(prs, "set") == ["B", "B", "C"]
        assert _col(prs, "element") == [1, 2, 3]


def test_weighted_dataframe_with_weights_mapping():
    rows = {
        "set_name": ["A", "A", "A", "B", "B", "C"],
        "element": [1, 2, 3, 1, 2, 3],
    }
    weights = {"A": 10.0, "B": 2.0, "C": 2.0, "UNUSED": 99.0}
    for cls in (pd.DataFrame, pl.DataFrame):
        df = cls(rows)
        res = setcover(df, "set_name", "element", weights=weights)
        assert _col(res, "set") == ["B", "C"]
        assert _col(res, "weight") == [2.0, 2.0]
        assert _col(res, "weight_cum") == [2.0, 4.0]

        prs = setcover(df, "set_name", "element", weights=weights, output="pairs")
        assert _col(prs, "set") == ["B", "B", "C"]
        assert _col(prs, "element") == [1, 2, 3]


def test_weighted_mapping_sets_and_pairs():
    sets = {"A": [1, 2, 3], "B": [1, 2], "C": [2, 3]}
    weights = {"A": 10.0, "B": 2.0, "C": 2.5}

    res = setcover(sets, weights=weights)
    assert res == [
        WeightedStep(set="B", step=0, n_new=2, n_cum=2, weight=2.0, weight_cum=2.0),
        WeightedStep(set="C", step=1, n_new=1, n_cum=3, weight=2.5, weight_cum=4.5),
    ]

    prs = setcover(sets, weights=weights, output="pairs")
    assert prs == [("B", 1), ("B", 2), ("C", 3)]


def test_weighted_unit_weights_match_unweighted():
    df = pd.DataFrame(
        {
            "s": ["A", "A", "B", "B", "B", "C", "C"],
            "e": [10, 20, 10, 20, 30, 40, 50],
            "w": [1, 1, 1, 1, 1, 1, 1],
        }
    )
    unw = setcover(df, "s", "e")
    wgt = setcover(df, "s", "e", weight_col="w")

    assert _col(wgt, "set") == _col(unw, "set")
    assert _col(wgt, "step") == _col(unw, "step")
    assert _col(wgt, "n_new") == _col(unw, "n_new")
    assert _col(wgt, "n_cum") == _col(unw, "n_cum")
    assert _col(wgt, "weight") == [1.0, 1.0]
    assert _col(wgt, "weight_cum") == [1.0, 2.0]


def test_weighted_zero_cost_sets_and_ties():
    # Both B and C have weight 0; C covers 2 elements vs B's 1, so C is picked first.
    # D is empty with weight 0 and must be skipped.
    sets = {"A": [1, 2, 3], "B": [1], "C": [1, 2], "D": [], "E": [3]}
    weights = {"A": 10.0, "B": 0.0, "C": -0.0, "D": 0.0, "E": 4.0}
    res = setcover(sets, weights=weights)
    assert res == [
        WeightedStep(set="C", step=0, n_new=2, n_cum=2, weight=0.0, weight_cum=0.0),
        WeightedStep(set="E", step=1, n_new=1, n_cum=3, weight=4.0, weight_cum=4.0),
    ]

    # Exact ratio tie: A has 2/2 = 1.0, B has 3/3 = 1.0 -> A wins by sorted label order.
    df = pd.DataFrame(
        {
            "s": ["B", "B", "B", "A", "A"],
            "e": [3, 4, 5, 1, 2],
            "w": [3.0, 3.0, 3.0, 2.0, 2.0],
        }
    )
    tie_res = setcover(df, "s", "e", weight_col="w")
    assert _col(tie_res, "set") == ["A", "B"]


def test_weighted_dataframe_ignores_missing_and_duplicate_rows():
    # Missing weight row drops only that row; consistent duplicate rows are deduped.
    for cls in (pd.DataFrame, pl.DataFrame):
        df = cls(
            {
                "s": ["A", "A", "A", "B", "C"],
                "e": [1, 1, 2, 2, 3],
                "w": [2.0, 2.0, 2.0, None, 1.0],
            }
        )
        res = setcover(df, "s", "e", weight_col="w")
        assert _col(res, "set") == ["A", "C"]
        assert _col(res, "n_new") == [2, 1]
        assert _col(res, "weight_cum") == [2.0, 3.0]


def test_weighted_empty_and_all_null_inputs():
    for empty in (
        pd.DataFrame({"s": [], "e": [], "w": []}),
        pl.DataFrame({"s": [], "e": [], "w": []}),
        pd.DataFrame({"s": [None, None], "e": [None, None], "w": [None, None]}),
        pl.DataFrame({"s": [None, None], "e": [None, None], "w": [None, None]}),
    ):
        res = setcover(empty, "s", "e", weight_col="w")
        assert res.shape[0] == 0
        assert list(res.columns) == [
            "set",
            "step",
            "n_new",
            "n_cum",
            "weight",
            "weight_cum",
        ]
        prs = setcover(empty, "s", "e", weight_col="w", output="pairs")
        assert prs.shape[0] == 0
        assert list(prs.columns) == ["set", "element"]

    assert setcover({}, weights={}) == []
    assert setcover({"A": []}, weights={"A": 1.0}) == []
    assert setcover({}, weights={}, output="pairs") == []


def test_weighted_conflicting_and_invalid_weights_rejected():
    # Conflicting weights across different elements of the same set.
    for cls in (pd.DataFrame, pl.DataFrame):
        df_conflict = cls({"s": ["A", "A"], "e": [1, 2], "w": [1.0, 2.0]})
        with pytest.raises(ValueError, match="Conflicting weights"):
            setcover(df_conflict, "s", "e", weight_col="w")

        # Conflicting weights on duplicate (set, element) pair must still error.
        df_dup_conflict = cls({"s": ["A", "A"], "e": [1, 1], "w": [1.0, 2.0]})
        with pytest.raises(ValueError, match="Conflicting weights"):
            setcover(df_dup_conflict, "s", "e", weight_col="w")

        # Negative and infinite weights rejected.
        with pytest.raises(ValueError, match="finite and non-negative"):
            setcover(cls({"s": ["A"], "e": [1], "w": [-1.0]}), "s", "e", weight_col="w")
        with pytest.raises(ValueError, match="finite and non-negative"):
            setcover(
                cls({"s": ["A"], "e": [1], "w": [float("inf")]}),
                "s",
                "e",
                weight_col="w",
            )
        with pytest.raises(ValueError, match="finite and non-negative"):
            setcover(
                cls({"s": ["A"], "e": [1], "w": [float("-inf")]}),
                "s",
                "e",
                weight_col="w",
            )

        # Non-numeric weight columns rejected.
        with pytest.raises(TypeError, match="must be numeric"):
            setcover(
                cls({"s": ["A"], "e": [1], "w": ["cheap"]}), "s", "e", weight_col="w"
            )
        with pytest.raises(TypeError, match="must be numeric"):
            setcover(cls({"s": ["A"], "e": [1], "w": [True]}), "s", "e", weight_col="w")

    # Polars distinguishes NaN from null: NaN must be rejected.
    pl_nan = pl.DataFrame({"s": ["A"], "e": [1], "w": [float("nan")]})
    with pytest.raises(ValueError, match="finite and non-negative"):
        setcover(pl_nan, "s", "e", weight_col="w")

    # Mapping weight errors (including on empty sets).
    for bad_w in (-1.0, float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="Invalid weight"):
            setcover({"A": [1]}, weights={"A": bad_w})
    with pytest.raises(ValueError, match="Invalid weight"):
        setcover({"A": []}, weights={"A": -1.0})
    with pytest.raises(TypeError, match="must be a real number"):
        setcover({"A": [1]}, weights={"A": True})
    with pytest.raises(TypeError, match="must be a real number"):
        setcover({"A": [1]}, weights={"A": "1.0"})
    with pytest.raises(ValueError, match="Missing weight"):
        setcover({"A": [1], "B": [2]}, weights={"A": 1.0})
    with pytest.raises(TypeError, match="weights must be a mapping"):
        setcover({"A": [1]}, weights=[1.0])

    # Misconfigured combinations.
    df = pd.DataFrame({"s": ["A"], "e": [1], "w": [1.0]})
    with pytest.raises(ValueError, match="at most one"):
        setcover(df, "s", "e", weight_col="w", weights={"A": 1.0})
    with pytest.raises(ValueError, match="weight_col is only supported"):
        setcover({"A": [1]}, weight_col="w")
    with pytest.raises(ValueError, match="weight_col must name a different column"):
        setcover(df, "s", "e", weight_col="e")
    with pytest.raises(ValueError, match=r"\['missing'\] not found"):
        setcover(df, "s", "e", weight_col="missing")


def test_weighted_matches_textbook_oracle_on_random_instances():
    rng = random.Random(2026)
    for _ in range(20):
        n_sets = rng.randint(3, 14)
        n_els = rng.randint(4, 20)
        sets = {
            f"S{i:02d}": [rng.randint(1, n_els) for _ in range(rng.randint(0, 7))]
            for i in range(n_sets)
        }
        weights = {
            k: 0.0 if rng.random() < 0.15 else round(rng.uniform(0.5, 10.0), 1)
            for k in sets
        }

        expected = _textbook_weighted_greedy(sets, weights)
        got = setcover(sets, weights=weights)
        assert got == expected
