use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use setcover_core::{
    greedy_set_cover_dense, greedy_set_cover_dense_weighted,
    greedy_set_cover_dense_weighted_with_owner, greedy_set_cover_dense_with_owner,
};

/// `(set_index, n_new)` pairs in selection order.
type Picks = Vec<(usize, usize)>;
/// `(set_index, n_new, weight)` triples in selection order.
type WeightedPicks = Vec<(usize, usize, f64)>;
/// Indexed by element: the index of the chosen set that first covered it.
type Owner = Vec<usize>;

/// Returns `(set_index, n_new)` pairs in greedy selection order.
#[pyfunction]
fn greedy_set_cover_dense_py(universe_size: usize, sets: Vec<Vec<usize>>) -> PyResult<Picks> {
    let picks = greedy_set_cover_dense(universe_size, &sets).ok_or_else(|| {
        PyValueError::new_err("Unable to find a set cover for the provided dataset.")
    })?;
    Ok(picks.into_iter().map(|p| (p.set, p.n_new)).collect())
}

/// As `greedy_set_cover_dense_py`, plus the element-to-set assignment.
#[pyfunction]
fn greedy_set_cover_dense_with_owner_py(
    universe_size: usize,
    sets: Vec<Vec<usize>>,
) -> PyResult<(Picks, Owner)> {
    let (picks, owner) =
        greedy_set_cover_dense_with_owner(universe_size, &sets).ok_or_else(|| {
            PyValueError::new_err("Unable to find a set cover for the provided dataset.")
        })?;
    Ok((picks.into_iter().map(|p| (p.set, p.n_new)).collect(), owner))
}

/// Returns `(set_index, n_new, weight)` triples in weighted greedy selection order.
#[pyfunction]
fn greedy_set_cover_dense_weighted_py(
    universe_size: usize,
    sets: Vec<Vec<usize>>,
    weights: Vec<f64>,
) -> PyResult<WeightedPicks> {
    let picks = greedy_set_cover_dense_weighted(universe_size, &sets, &weights)
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok(picks
        .into_iter()
        .map(|p| (p.set, p.n_new, p.weight))
        .collect())
}

/// As `greedy_set_cover_dense_weighted_py`, plus the element-to-set assignment.
#[pyfunction]
fn greedy_set_cover_dense_weighted_with_owner_py(
    universe_size: usize,
    sets: Vec<Vec<usize>>,
    weights: Vec<f64>,
) -> PyResult<(WeightedPicks, Owner)> {
    let (picks, owner) = greedy_set_cover_dense_weighted_with_owner(universe_size, &sets, &weights)
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok((
        picks
            .into_iter()
            .map(|p| (p.set, p.n_new, p.weight))
            .collect(),
        owner,
    ))
}

/// A Python module implemented in Rust.
#[pymodule]
fn _setcover_lib(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(greedy_set_cover_dense_py, m)?)?;
    m.add_function(wrap_pyfunction!(greedy_set_cover_dense_with_owner_py, m)?)?;
    m.add_function(wrap_pyfunction!(greedy_set_cover_dense_weighted_py, m)?)?;
    m.add_function(wrap_pyfunction!(
        greedy_set_cover_dense_weighted_with_owner_py,
        m
    )?)?;
    Ok(())
}
