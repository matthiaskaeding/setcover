use extendr_api::prelude::*;
use setcover_core::{
    greedy_set_cover_dense, greedy_set_cover_dense_weighted,
    greedy_set_cover_dense_weighted_with_owner, greedy_set_cover_dense_with_owner,
};

/// Group flat 0-based `(set_id, element_id)` slices into dense `Vec<Vec<usize>>`.
fn build_dense_sets(
    set_ids: &[i32],
    el_ids: &[i32],
    n_sets: i32,
    universe_size: i32,
) -> extendr_api::Result<(usize, Vec<Vec<usize>>)> {
    if set_ids.len() != el_ids.len() {
        return Err(Error::Other(
            "set_ids and el_ids must have the same length.".into(),
        ));
    }
    if n_sets < 0 || universe_size < 0 {
        return Err(Error::Other(
            "n_sets and universe_size must be non-negative.".into(),
        ));
    }

    let n_sets_usize = n_sets as usize;
    let universe_usize = universe_size as usize;

    let mut counts = vec![0usize; n_sets_usize];
    for (&s, &e) in set_ids.iter().zip(el_ids.iter()) {
        if s < 0 || (s as usize) >= n_sets_usize {
            return Err(Error::Other(format!(
                "set_id {s} out of bounds for n_sets={n_sets_usize}."
            )));
        }
        if e < 0 || (e as usize) >= universe_usize {
            return Err(Error::Other(format!(
                "el_id {e} out of bounds for universe_size={universe_usize}."
            )));
        }
        counts[s as usize] += 1;
    }

    let mut sets: Vec<Vec<usize>> = counts.into_iter().map(Vec::with_capacity).collect();
    for (&s, &e) in set_ids.iter().zip(el_ids.iter()) {
        sets[s as usize].push(e as usize);
    }

    Ok((universe_usize, sets))
}

/// Run dense greedy set cover and return 1-based set indices and marginal gains.
#[extendr]
fn greedy_set_cover_dense_r(
    set_ids: &[i32],
    el_ids: &[i32],
    n_sets: i32,
    universe_size: i32,
) -> extendr_api::Result<List> {
    let (u, sets) = build_dense_sets(set_ids, el_ids, n_sets, universe_size)?;
    let picks = greedy_set_cover_dense(u, &sets).ok_or_else(|| {
        Error::Other("Unable to find a set cover for the provided dataset.".into())
    })?;

    let chosen: Vec<i32> = picks.iter().map(|p| (p.set + 1) as i32).collect();
    let gains: Vec<i32> = picks.iter().map(|p| p.n_new as i32).collect();

    Ok(list!(set = chosen, n_new = gains))
}

/// Run dense greedy set cover and also return 1-based owner set index per element.
#[extendr]
fn greedy_set_cover_dense_with_owner_r(
    set_ids: &[i32],
    el_ids: &[i32],
    n_sets: i32,
    universe_size: i32,
) -> extendr_api::Result<List> {
    let (u, sets) = build_dense_sets(set_ids, el_ids, n_sets, universe_size)?;
    let (picks, owner) = greedy_set_cover_dense_with_owner(u, &sets).ok_or_else(|| {
        Error::Other("Unable to find a set cover for the provided dataset.".into())
    })?;

    let chosen: Vec<i32> = picks.iter().map(|p| (p.set + 1) as i32).collect();
    let gains: Vec<i32> = picks.iter().map(|p| p.n_new as i32).collect();
    let owners: Vec<i32> = owner.into_iter().map(|o| (o + 1) as i32).collect();

    Ok(list!(set = chosen, n_new = gains, owner = owners))
}

/// Run dense weighted greedy set cover and return 1-based set indices,
/// marginal gains, and chosen set weights.
#[extendr]
fn greedy_set_cover_dense_weighted_r(
    set_ids: &[i32],
    el_ids: &[i32],
    weights: &[f64],
    n_sets: i32,
    universe_size: i32,
) -> extendr_api::Result<List> {
    let (u, sets) = build_dense_sets(set_ids, el_ids, n_sets, universe_size)?;
    let picks = greedy_set_cover_dense_weighted(u, &sets, weights)
        .map_err(|e| Error::Other(e.to_string()))?;

    let chosen: Vec<i32> = picks.iter().map(|p| (p.set + 1) as i32).collect();
    let gains: Vec<i32> = picks.iter().map(|p| p.n_new as i32).collect();
    let chosen_weights: Vec<f64> = picks.iter().map(|p| p.weight).collect();

    Ok(list!(set = chosen, n_new = gains, weight = chosen_weights))
}

/// Run dense weighted greedy set cover and also return 1-based owner set index per element.
#[extendr]
fn greedy_set_cover_dense_weighted_with_owner_r(
    set_ids: &[i32],
    el_ids: &[i32],
    weights: &[f64],
    n_sets: i32,
    universe_size: i32,
) -> extendr_api::Result<List> {
    let (u, sets) = build_dense_sets(set_ids, el_ids, n_sets, universe_size)?;
    let (picks, owner) = greedy_set_cover_dense_weighted_with_owner(u, &sets, weights)
        .map_err(|e| Error::Other(e.to_string()))?;

    let chosen: Vec<i32> = picks.iter().map(|p| (p.set + 1) as i32).collect();
    let gains: Vec<i32> = picks.iter().map(|p| p.n_new as i32).collect();
    let chosen_weights: Vec<f64> = picks.iter().map(|p| p.weight).collect();
    let owners: Vec<i32> = owner.into_iter().map(|o| (o + 1) as i32).collect();

    Ok(list!(
        set = chosen,
        n_new = gains,
        weight = chosen_weights,
        owner = owners
    ))
}

extendr_module! {
    mod setcovering;
    fn greedy_set_cover_dense_r;
    fn greedy_set_cover_dense_with_owner_r;
    fn greedy_set_cover_dense_weighted_r;
    fn greedy_set_cover_dense_weighted_with_owner_r;
}
