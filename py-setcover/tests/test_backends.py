import warnings

import narwhals as nw
import pandas as pd
import polars as pl
import pyarrow as pa
import pytest
from setcovering import map_to_ints, setcover


def _as_nw(frame):
    return nw.from_native(frame, eager_only=True)


def _col(frame, name: str) -> list:
    return _as_nw(frame).get_column(name).to_list()


def _columns(frame) -> list[str]:
    return list(_as_nw(frame).columns)


def _nrows(frame) -> int:
    return _as_nw(frame).shape[0]


def _make_frame(backend: str, data: dict):
    if backend == "pandas":
        return pd.DataFrame(data)
    if backend == "polars":
        return pl.DataFrame(data)
    if backend == "pyarrow":
        return pa.table(data)
    if backend == "narwhals-pandas":
        return nw.from_native(pd.DataFrame(data))
    if backend == "narwhals-polars":
        return nw.from_native(pl.DataFrame(data))
    if backend == "narwhals-pyarrow":
        return nw.from_native(pa.table(data))
    raise AssertionError(f"unknown backend {backend!r}")


def _make_typed_frame(backend: str, sets: list, elements: list):
    if backend in ("pandas", "narwhals-pandas"):
        native = pd.DataFrame(
            {
                "s": pd.Series(sets, dtype="object"),
                "e": pd.Series(elements, dtype="Int64"),
            }
        )
    elif backend in ("polars", "narwhals-polars"):
        native = pl.DataFrame(
            {
                "s": pl.Series("s", sets, dtype=pl.String),
                "e": pl.Series("e", elements, dtype=pl.Int64),
            }
        )
    elif backend in ("pyarrow", "narwhals-pyarrow"):
        native = pa.table(
            {
                "s": pa.array(sets, type=pa.string()),
                "e": pa.array(elements, type=pa.int64()),
            }
        )
    else:
        raise AssertionError(f"unknown backend {backend!r}")
    return nw.from_native(native) if backend.startswith("narwhals-") else native


EAGER_BACKENDS = [
    ("pandas", pd.DataFrame),
    ("polars", pl.DataFrame),
    ("pyarrow", pa.Table),
    ("narwhals-pandas", nw.DataFrame),
    ("narwhals-polars", nw.DataFrame),
    ("narwhals-pyarrow", nw.DataFrame),
]

NATIVE_EAGER_BACKENDS = [
    ("pandas", pd.DataFrame),
    ("polars", pl.DataFrame),
    ("pyarrow", pa.Table),
]

PARITY_CASES = [
    (
        "basic",
        {"s": ["A", "A", "B", "C"], "e": [1, 2, 2, 3]},
    ),
    (
        "greedy_order",
        {"s": ["A", "A", "B", "B", "B", "C", "C"], "e": [10, 20, 10, 20, 30, 40, 50]},
    ),
    (
        "duplicates",
        {
            "s": ["A", "A", "A", "A", "B", "B", "B", "C", "C"],
            "e": [1, 1, 1, 2, 1, 2, 3, 4, 5],
        },
    ),
    (
        "nulls",
        {"s": ["north", "south", None, "west"], "e": [1, None, 2, 3]},
    ),
    (
        "ties_string_unsorted",
        {"s": ["Z", "Z", "A", "A", "M", "M"], "e": [5, 6, 1, 2, 3, 4]},
    ),
    (
        "ties_int_labels",
        {"s": [100, 10, 9, 10, 9], "e": [3, 2, 1, 4, 5]},
    ),
    (
        "string_elements",
        {"s": ["X", "Y", "Z", "X"], "e": ["hat", "hat", "scarf", "glove"]},
    ),
]


@pytest.mark.parametrize(("backend", "expected_type"), EAGER_BACKENDS)
@pytest.mark.parametrize("output", ["sets", "pairs"])
def test_return_type_matches_input_backend(backend, expected_type, output):
    frame = _make_frame(backend, {"s": ["A", "A", "B", "C"], "e": [1, 2, 2, 3]})
    result = setcover(frame, "s", "e", output=output)

    assert isinstance(result, expected_type)
    if backend.startswith("narwhals-"):
        assert result.implementation is frame.implementation


@pytest.mark.parametrize(("case_name", "rows"), PARITY_CASES)
def test_all_eager_backends_produce_identical_results(case_name, rows):
    ref_sets = setcover(pd.DataFrame(rows), "s", "e", output="sets")
    ref_pairs = setcover(pd.DataFrame(rows), "s", "e", output="pairs")

    for backend, _ in EAGER_BACKENDS:
        frame = _make_frame(backend, rows)
        res_sets = setcover(frame, "s", "e", output="sets")
        res_pairs = setcover(frame, "s", "e", output="pairs")

        assert _columns(res_sets) == ["set", "step", "n_new", "n_cum"], (
            case_name,
            backend,
        )
        for col in ("set", "step", "n_new", "n_cum"):
            assert _col(res_sets, col) == _col(ref_sets, col), (case_name, backend, col)

        assert _columns(res_pairs) == ["set", "element"], (case_name, backend)
        for col in ("set", "element"):
            assert _col(res_pairs, col) == _col(ref_pairs, col), (
                case_name,
                backend,
                col,
            )


@pytest.mark.parametrize(("backend", "expected_type"), EAGER_BACKENDS)
@pytest.mark.parametrize(
    "case",
    [
        "empty_untyped",
        "empty_typed",
        "all_null_untyped",
        "all_null_typed",
        "one_col_all_null",
    ],
)
def test_empty_and_all_null_frames_across_backends(backend, expected_type, case):
    if case == "empty_untyped":
        frame = _make_frame(backend, {"s": [], "e": []})
    elif case == "empty_typed":
        frame = _make_typed_frame(backend, [], [])
    elif case == "all_null_untyped":
        frame = _make_frame(backend, {"s": [None, None], "e": [None, None]})
    elif case == "all_null_typed":
        frame = _make_typed_frame(backend, [None, None], [None, None])
    elif case == "one_col_all_null":
        frame = _make_frame(backend, {"s": ["A", "B"], "e": [None, None]})
    else:
        raise AssertionError(case)

    sets_res = setcover(frame, "s", "e", output="sets")
    assert isinstance(sets_res, expected_type)
    assert _nrows(sets_res) == 0
    assert _columns(sets_res) == ["set", "step", "n_new", "n_cum"]
    sets_schema = _as_nw(sets_res).schema
    assert sets_schema["step"] == nw.Int64
    assert sets_schema["n_new"] == nw.Int64
    assert sets_schema["n_cum"] == nw.Int64

    pairs_res = setcover(frame, "s", "e", output="pairs")
    assert isinstance(pairs_res, expected_type)
    assert _nrows(pairs_res) == 0
    assert _columns(pairs_res) == ["set", "element"]


@pytest.mark.parametrize(("backend", "_"), NATIVE_EAGER_BACKENDS)
def test_map_to_ints_across_backends(backend, _):
    frame = _make_frame(
        backend,
        {
            "s": ["alpha", "alpha", "beta", None, "gamma"],
            "e": ["foo", "foo", "foo", "bar", "baz"],
        },
    )
    mapped = map_to_ints(frame, "s", "e")
    assert list(mapped.columns) == ["set", "set_int", "element", "element_int"]
    assert mapped.shape[0] == 3
    assert set(mapped.get_column("set_int").to_list()) == {0, 1, 2}
    assert set(mapped.get_column("element_int").to_list()) == {0, 1}

    empty_mapped = map_to_ints(_make_frame(backend, {"s": [], "e": []}), "s", "e")
    assert empty_mapped.shape == (0, 4)
    assert list(empty_mapped.columns) == ["set", "set_int", "element", "element_int"]
    assert empty_mapped.schema["set_int"] == nw.Int64
    assert empty_mapped.schema["element_int"] == nw.Int64


def test_categorical_dictionary_arrow_dtypes_and_chunked_tables():
    variants = [
        pd.DataFrame(
            {
                "s": pd.Categorical(["A", "A", "B", "C"]),
                "e": pd.Categorical(["x", "y", "y", "z"]),
            }
        ),
        pd.DataFrame(
            {
                "s": pd.Series(["A", "A", "B", "C"], dtype="string[pyarrow]"),
                "e": pd.Series(["x", "y", "y", "z"], dtype="string[pyarrow]"),
            }
        ),
        pl.DataFrame(
            {
                "s": pl.Series(["A", "A", "B", "C"], dtype=pl.Categorical),
                "e": pl.Series(["x", "y", "y", "z"], dtype=pl.Categorical),
            }
        ),
        pl.DataFrame(
            {
                "s": pl.Series(["A", "A", "B", "C"], dtype=pl.Enum(["A", "B", "C"])),
                "e": ["x", "y", "y", "z"],
            }
        ),
        pa.table(
            {
                "s": pa.array(["A", "A", "B", "C"]).dictionary_encode(),
                "e": pa.array(["x", "y", "y", "z"]).dictionary_encode(),
            }
        ),
        pa.Table.from_pandas(
            pd.DataFrame(
                {
                    "s": pd.Categorical(["A", "A", "B", "C"]),
                    "e": ["x", "y", "y", "z"],
                }
            )
        ),
        pa.concat_tables(
            [
                pa.table({"s": ["A", "A"], "e": ["x", "y"]}),
                pa.table({"s": ["B", "C"], "e": ["y", "z"]}),
            ]
        ),
    ]

    for frame in variants:
        res_sets = setcover(frame, "s", "e", output="sets")
        assert _col(res_sets, "set") == ["A", "C"]
        assert _col(res_sets, "n_new") == [2, 1]
        assert _col(res_sets, "n_cum") == [2, 3]

        res_pairs = setcover(frame, "s", "e", output="pairs")
        assert _col(res_pairs, "set") == ["A", "A", "C"]
        assert _col(res_pairs, "element") == ["x", "y", "z"]


def test_custom_narwhals_dataframe_protocol():
    class CustomTable:
        def __init__(self, inner: pa.Table):
            self._inner = inner

        def __narwhals_dataframe__(self):
            return nw.from_native(self._inner)._compliant_frame

    wrapped = CustomTable(pa.table({"s": ["A", "A", "B", "C"], "e": [1, 2, 2, 3]}))
    result = setcover(wrapped, "s", "e")
    assert isinstance(result, pa.Table)
    assert _col(result, "set") == ["A", "C"]

    with pytest.raises(TypeError, match="pass set_col and el_col"):
        setcover(wrapped)


@pytest.mark.parametrize(("backend", "_"), NATIVE_EAGER_BACKENDS)
def test_input_validation_across_eager_backends(backend, _):
    frame = _make_frame(backend, {"s": ["A"], "e": [1]})

    with pytest.raises(ValueError, match=r"available columns are \['s', 'e'\]"):
        setcover(frame, "missing", "e")
    with pytest.raises(ValueError, match="must name different columns"):
        setcover(frame, "s", "s")
    with pytest.raises(TypeError, match="pass set_col and el_col"):
        setcover(frame)


def test_non_dataframe_with_column_names_is_rejected():
    batch = pa.record_batch([pa.array(["A"]), pa.array([1])], names=["s", "e"])
    with pytest.raises(TypeError, match="eager DataFrame.*RecordBatch"):
        setcover(batch, "s", "e")
    with pytest.raises(TypeError, match="eager DataFrame.*list"):
        setcover([("A", 1)], "s", "e")


@pytest.mark.parametrize(
    "lazy_frame",
    [
        pl.LazyFrame({"s": ["A", "A", "B"], "e": [1, 2, 2]}),
        nw.from_native(pl.LazyFrame({"s": ["A", "A", "B"], "e": [1, 2, 2]})),
    ],
)
def test_lazy_frames_are_rejected_cleanly_without_warnings(lazy_frame):
    with warnings.catch_warnings():
        warnings.simplefilter("error")

        with pytest.raises(TypeError, match="lazy .* not supported.*materialize"):
            setcover(lazy_frame, "s", "e")

        with pytest.raises(TypeError, match="lazy .* not supported.*materialize"):
            setcover(lazy_frame)

        with pytest.raises(TypeError, match="lazy .* not supported.*materialize"):
            map_to_ints(lazy_frame, "s", "e")
