"""Cross-backend parity test suite.

Verifies that the Python Rust bindings (`py-setcover` / `setcovering`),
the R Rust bindings (`r-setcover` / `setcovering`), and the legacy R C++
package (`rcpp_greedy_set_cover` / `RcppGreedySetCover`) produce identical
results across shared deterministic and randomized fixtures.
"""

from __future__ import annotations

import json
import random
import shutil
import subprocess
from pathlib import Path

import pandas as pd
import polars as pl
import pyarrow as pa
import pytest
from setcovering import setcover as py_setcover

REPO_ROOT = Path(__file__).resolve().parents[1]
R_RUST_PKG = REPO_ROOT / "r-setcover"
R_RCPP_PKG = REPO_ROOT / "rcpp_greedy_set_cover"


def _col(frame, name: str) -> list:
    series = frame[name]
    if hasattr(series, "to_pylist"):
        return series.to_pylist()
    if hasattr(series, "to_list"):
        return series.to_list()
    return series.tolist()


def _run_r_batch(payload: dict) -> dict:
    """Run all fixtures through R (`r-setcover` and `RcppGreedySetCover`) in one Rscript call."""
    rscript = shutil.which("Rscript")
    if rscript is None:
        pytest.skip("Rscript not available on PATH")

    r_code = r"""
    suppressPackageStartupMessages({
      library(jsonlite)
      library(data.table)
      pkgload::load_all(Sys.getenv("R_RUST_PKG"), quiet = TRUE)
      rcpp_loaded <- FALSE
      if (nzchar(Sys.getenv("R_RCPP_PKG")) && dir.exists(Sys.getenv("R_RCPP_PKG"))) {
        rcpp_loaded <- tryCatch({
          pkgload::load_all(Sys.getenv("R_RCPP_PKG"), quiet = TRUE)
          TRUE
        }, error = function(e) FALSE)
      }
    })

    input <- fromJSON(paste(readLines("stdin", warn = FALSE), collapse = "\n"), simplifyVector = FALSE)

    to_vec <- function(lst, type) {
      if (length(lst) == 0L) {
        if (type == "int") return(integer(0))
        return(character(0))
      }
      if (type == "int") {
        vapply(lst, function(x) if (is.null(x)) NA_integer_ else as.integer(x), integer(1))
      } else {
        vapply(lst, function(x) if (is.null(x)) NA_character_ else as.character(x), character(1))
      }
    }

    out <- list(rcpp_available = rcpp_loaded, df_cases = list(), mapping_cases = list())

    for (name in names(input$df_cases)) {
      c <- input$df_cases[[name]]
      df <- data.frame(
        set = to_vec(c$set, c$set_type),
        element = to_vec(c$element, c$el_type),
        stringsAsFactors = FALSE
      )

      r_sets <- setcovering::setcover(df, "set", "element", output = "sets")
      r_pairs <- setcovering::setcover(df, "set", "element", output = "pairs")
      r_dt_sets <- setcovering::setcover(data.table::as.data.table(df), "set", "element", output = "sets")

      entry <- list(
        rust_sets = list(
          set = as.list(r_sets$set),
          step = as.list(r_sets$step),
          n_new = as.list(r_sets$n_new),
          n_cum = as.list(r_sets$n_cum)
        ),
        rust_dt_sets = list(
          set = as.list(r_dt_sets$set),
          step = as.list(r_dt_sets$step),
          n_new = as.list(r_dt_sets$n_new),
          n_cum = as.list(r_dt_sets$n_cum)
        ),
        rust_pairs = list(
          set = as.list(r_pairs$set),
          element = as.list(r_pairs$element)
        )
      )

      if (rcpp_loaded && isTRUE(c$check_rcpp)) {
        rcpp_sets <- RcppGreedySetCover::setcover(df, set_col = "set", el_col = "element")
        entry$rcpp_sets <- list(
          set = as.list(as.character(rcpp_sets$set)),
          step = as.list(rcpp_sets$step),
          n_new = as.list(rcpp_sets$n_new),
          n_cum = as.list(rcpp_sets$n_cum)
        )
      }

      out$df_cases[[name]] <- entry
    }

    for (name in names(input$mapping_cases)) {
      m <- input$mapping_cases[[name]]
      r_list <- setNames(
        lapply(m$values, function(v) to_vec(v, m$el_type)),
        unlist(m$keys)
      )
      r_sets <- setcovering::setcover(r_list, output = "sets")
      r_pairs <- setcovering::setcover(r_list, output = "pairs")
      out$mapping_cases[[name]] <- list(
        rust_sets = list(
          set = as.list(r_sets$set),
          step = as.list(r_sets$step),
          n_new = as.list(r_sets$n_new),
          n_cum = as.list(r_sets$n_cum)
        ),
        rust_pairs = list(
          set = as.list(r_pairs$set),
          element = as.list(r_pairs$element)
        )
      )
    }

    cat(toJSON(out, auto_unbox = TRUE))
    """

    env = {
        **dict(__import__("os").environ),
        "R_RUST_PKG": str(R_RUST_PKG),
        "R_RCPP_PKG": str(R_RCPP_PKG),
    }
    proc = subprocess.run(
        [rscript, "-e", r_code],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )
    if proc.returncode != 0:
        pytest.fail(
            f"R parity runner failed (exit {proc.returncode}):\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


def _build_fixtures() -> dict:
    df_cases = {
        "basic": {
            "set": ["A", "A", "B", "C"],
            "element": [1, 2, 2, 3],
            "set_type": "str",
            "el_type": "int",
            "check_rcpp": True,
        },
        "greedy_order": {
            "set": ["A", "A", "B", "B", "B", "C", "C"],
            "element": [10, 20, 10, 20, 30, 40, 50],
            "set_type": "str",
            "el_type": "int",
            "check_rcpp": True,
        },
        "overlapping": {
            "set": ["A", "A", "A", "B", "B", "B", "C", "C", "C"],
            "element": [1, 2, 3, 3, 4, 5, 5, 6, 7],
            "set_type": "str",
            "el_type": "int",
            "check_rcpp": True,
        },
        "duplicates_do_not_inflate_gain": {
            "set": ["A", "A", "A", "A", "B", "B", "B", "C", "C"],
            "element": [1, 1, 1, 2, 1, 2, 3, 4, 5],
            "set_type": "str",
            "el_type": "int",
            "check_rcpp": True,
        },
        "missing_values_dropped": {
            "set": ["north", "south", None, "west"],
            "element": [1, None, 2, 3],
            "set_type": "str",
            "el_type": "int",
            "check_rcpp": False,
        },
        "ties_string_unsorted_input": {
            "set": ["Z", "Z", "A", "A", "M", "M"],
            "element": [5, 6, 1, 2, 3, 4],
            "set_type": "str",
            "el_type": "int",
            "check_rcpp": False,
        },
        "ties_int_labels": {
            "set": [100, 10, 9, 10, 9],
            "element": [3, 2, 1, 4, 5],
            "set_type": "int",
            "el_type": "int",
            "check_rcpp": False,
        },
        "string_elements": {
            "set": ["X", "Y", "Z", "X"],
            "element": ["hat", "hat", "scarf", "glove"],
            "set_type": "str",
            "el_type": "str",
            "check_rcpp": True,
        },
        "single_row": {
            "set": ["only"],
            "element": [7],
            "set_type": "str",
            "el_type": "int",
            "check_rcpp": True,
        },
        "empty": {
            "set": [],
            "element": [],
            "set_type": "str",
            "el_type": "int",
            "check_rcpp": True,
        },
        "all_null": {
            "set": [None, None],
            "element": [None, None],
            "set_type": "str",
            "el_type": "int",
            "check_rcpp": False,
        },
    }

    # Add deterministic random datasets of varying sizes and densities.
    rng = random.Random(2026)
    for seed_idx in range(10):
        n_sets = rng.randint(5, 30)
        n_els = rng.randint(10, 50)
        n_rows = rng.randint(40, 200)
        pairs = [
            (f"S{rng.randint(1, n_sets):02d}", rng.randint(1, n_els))
            for _ in range(n_rows)
        ]
        # Half unsorted, half sorted; both verify Rust Python == Rust R exactly,
        # and sorted cases also cross-check greedy invariants against RcppGreedySetCover.
        check_rcpp_invariants = seed_idx % 2 == 0
        if check_rcpp_invariants:
            pairs.sort()
        df_cases[f"random_{seed_idx}"] = {
            "set": [p[0] for p in pairs],
            "element": [p[1] for p in pairs],
            "set_type": "str",
            "el_type": "int",
            "check_rcpp": check_rcpp_invariants,
            "rcpp_exact": False,
        }

    mapping_cases = {
        "basic_mapping": {
            "keys": ["A", "B", "C"],
            "values": [[1, 2], [2], [3]],
            "el_type": "int",
        },
        "greedy_order_mapping": {
            "keys": ["A", "B", "C"],
            "values": [[10, 20], [10, 20, 30], [40, 50]],
            "el_type": "int",
        },
        "skips_empty_sets": {
            "keys": ["A", "B", "C"],
            "values": [[], [1, 1, 2], [2, 3]],
            "el_type": "int",
        },
        "empty_mapping": {
            "keys": [],
            "values": [],
            "el_type": "int",
        },
    }

    return {"df_cases": df_cases, "mapping_cases": mapping_cases}


@pytest.fixture(scope="module")
def parity_results():
    fixtures = _build_fixtures()
    r_results = _run_r_batch(fixtures)
    return fixtures, r_results


def test_dataframe_parity_python_pandas_polars_pyarrow_and_r_rust(parity_results):
    fixtures, r_results = parity_results

    for name, case in fixtures["df_cases"].items():
        # Build pandas, Polars, and PyArrow frames with explicit dtypes for empty/null cases.
        if case["set_type"] == "int":
            s_pd = pd.Series(case["set"], dtype="Int64")
            s_pl = pl.Series("set", case["set"], dtype=pl.Int64)
            s_pa = pa.array(case["set"], type=pa.int64())
        else:
            s_pd = pd.Series(case["set"], dtype="object")
            s_pl = pl.Series("set", case["set"], dtype=pl.String)
            s_pa = pa.array(case["set"], type=pa.string())

        if case["el_type"] == "int":
            e_pd = pd.Series(case["element"], dtype="Int64")
            e_pl = pl.Series("element", case["element"], dtype=pl.Int64)
            e_pa = pa.array(case["element"], type=pa.int64())
        else:
            e_pd = pd.Series(case["element"], dtype="object")
            e_pl = pl.Series("element", case["element"], dtype=pl.String)
            e_pa = pa.array(case["element"], type=pa.string())

        pdf = pd.DataFrame({"set": s_pd, "element": e_pd})
        pldf = pl.DataFrame({"set": s_pl, "element": e_pl})
        patbl = pa.table({"set": s_pa, "element": e_pa})

        py_pd_sets = py_setcover(pdf, "set", "element", output="sets")
        py_pl_sets = py_setcover(pldf, "set", "element", output="sets")
        py_pa_sets = py_setcover(patbl, "set", "element", output="sets")
        py_pd_pairs = py_setcover(pdf, "set", "element", output="pairs")
        py_pl_pairs = py_setcover(pldf, "set", "element", output="pairs")
        py_pa_pairs = py_setcover(patbl, "set", "element", output="pairs")

        r_entry = r_results["df_cases"][name]
        r_sets = r_entry["rust_sets"]
        r_dt_sets = r_entry["rust_dt_sets"]
        r_pairs = r_entry["rust_pairs"]

        # 1. Python pandas == Python Polars == Python PyArrow
        for other_sets, other_pairs in (
            (py_pl_sets, py_pl_pairs),
            (py_pa_sets, py_pa_pairs),
        ):
            assert _col(py_pd_sets, "set") == _col(other_sets, "set"), name
            assert _col(py_pd_sets, "step") == _col(other_sets, "step"), name
            assert _col(py_pd_sets, "n_new") == _col(other_sets, "n_new"), name
            assert _col(py_pd_sets, "n_cum") == _col(other_sets, "n_cum"), name
            assert _col(py_pd_pairs, "set") == _col(other_pairs, "set"), name
            assert _col(py_pd_pairs, "element") == _col(other_pairs, "element"), name

        # 2. R data.frame == R data.table
        assert r_sets == r_dt_sets, name

        # 3. Python (Rust) == R (Rust) on output="sets"
        # Note: Python step is 0-based; R step is 1-based.
        assert r_sets["set"] == _col(py_pl_sets, "set"), name
        assert r_sets["step"] == [s + 1 for s in _col(py_pl_sets, "step")], name
        assert r_sets["n_new"] == _col(py_pl_sets, "n_new"), name
        assert r_sets["n_cum"] == _col(py_pl_sets, "n_cum"), name

        # 4. Python (Rust) == R (Rust) on output="pairs" (exact row-for-row match!)
        assert r_pairs["set"] == _col(py_pl_pairs, "set"), name
        assert r_pairs["element"] == _col(py_pl_pairs, "element"), name

        # 5. R (Rust) vs RcppGreedySetCover (C++)
        if r_results["rcpp_available"] and case["check_rcpp"]:
            rcpp_sets = r_entry["rcpp_sets"]
            if case.get("rcpp_exact", True):
                assert [str(x) for x in r_sets["set"]] == rcpp_sets["set"], name
                assert r_sets["step"] == rcpp_sets["step"], name
                assert r_sets["n_new"] == rcpp_sets["n_new"], name
                assert r_sets["n_cum"] == rcpp_sets["n_cum"], name
            else:
                # RcppGreedySetCover's Boost multi_index breaks equal-gain ties
                # by container modification order rather than sorted label order;
                # verify full universe coverage, initial max gain, and monotone gains.
                assert r_sets["n_cum"][-1] == rcpp_sets["n_cum"][-1], name
                assert r_sets["n_new"][0] == rcpp_sets["n_new"][0], name
                assert rcpp_sets["n_new"] == sorted(rcpp_sets["n_new"], reverse=True), (
                    name
                )


def test_mapping_parity_python_dict_and_r_named_list(parity_results):
    fixtures, r_results = parity_results

    for name, case in fixtures["mapping_cases"].items():
        py_dict = dict(zip(case["keys"], case["values"]))

        py_sets = py_setcover(py_dict, output="sets")
        py_pairs = py_setcover(py_dict, output="pairs")

        r_entry = r_results["mapping_cases"][name]
        r_sets = r_entry["rust_sets"]
        r_pairs = r_entry["rust_pairs"]

        assert r_sets["set"] == [s.set for s in py_sets], name
        assert r_sets["step"] == [s.step + 1 for s in py_sets], name
        assert r_sets["n_new"] == [s.n_new for s in py_sets], name
        assert r_sets["n_cum"] == [s.n_cum for s in py_sets], name

        assert list(zip(r_pairs["set"], r_pairs["element"])) == [
            (s, e) for s, e in py_pairs
        ], name
