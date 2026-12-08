# Low-level wrappers for Rust functions exposed via extendr.

greedy_set_cover_dense_r <- function(set_ids, el_ids, n_sets, universe_size) {
  .Call(
    wrap__greedy_set_cover_dense_r,
    set_ids,
    el_ids,
    n_sets,
    universe_size
  )
}

greedy_set_cover_dense_with_owner_r <- function(set_ids, el_ids, n_sets, universe_size) {
  .Call(
    wrap__greedy_set_cover_dense_with_owner_r,
    set_ids,
    el_ids,
    n_sets,
    universe_size
  )
}

greedy_set_cover_dense_weighted_r <- function(set_ids, el_ids, weights, n_sets, universe_size) {
  .Call(
    wrap__greedy_set_cover_dense_weighted_r,
    set_ids,
    el_ids,
    weights,
    n_sets,
    universe_size
  )
}

greedy_set_cover_dense_weighted_with_owner_r <- function(set_ids, el_ids, weights, n_sets, universe_size) {
  .Call(
    wrap__greedy_set_cover_dense_weighted_with_owner_r,
    set_ids,
    el_ids,
    weights,
    n_sets,
    universe_size
  )
}
