use crate::{Pick, SetCoverError, WeightedPick};

/// Outcome of a greedy run.
pub(crate) struct Run {
    pub picks: Vec<Pick>,
    /// Elements still uncovered when greedy ran out of useful sets.
    pub remaining: usize,
    /// `owner[e]` is the index into `sets` of the pick that first covered `e`,
    /// or `usize::MAX` if `e` was never covered. Only present when requested,
    /// since it costs a `usize` per element rather than the scan's `bool`.
    pub owner: Option<Vec<usize>>,
}

/// Normalize `-0.0` to `+0.0` so callers never see signed zero weights.
#[inline]
pub(crate) fn normalize_zero(w: f64) -> f64 {
    if w == 0.0 {
        0.0
    } else {
        w
    }
}

/// Validate that `weights` has one finite, non-negative entry per set.
pub(crate) fn validate_weights(n_sets: usize, weights: &[f64]) -> Result<(), SetCoverError> {
    if weights.len() != n_sets {
        return Err(SetCoverError::WeightLengthMismatch {
            n_sets,
            n_weights: weights.len(),
        });
    }
    for (index, &weight) in weights.iter().enumerate() {
        if !weight.is_finite() || weight < 0.0 {
            return Err(SetCoverError::InvalidWeight { index, weight });
        }
    }
    Ok(())
}

/// Returns true if candidate `(w, g)` has a strictly better cost-per-element
/// ratio than `(best_w, best_g)`.
///
/// Assumes `g > 0`, `best_g > 0`, and both weights are finite and `>= 0.0`.
///
/// - Any 0-weight set with `g > 0` beats any positive-weight set.
/// - Between two 0-weight sets, larger gain wins (matching unweighted greedy);
///   equal gain keeps the earlier (lower index) set.
/// - For positive weights, compares `w * best_g < best_w * g` when finite
///   (exact for integer weights up to `2^53` and identical to `g > best_g`
///   when all weights are equal), falling back to division if products overflow.
/// - Strict `<` ensures ties break deterministically toward the lower set index.
#[inline]
fn is_better_weighted(w: f64, g: usize, best_w: f64, best_g: usize) -> bool {
    if w == 0.0 && best_w == 0.0 {
        return g > best_g;
    }
    let lhs = w * (best_g as f64);
    let rhs = best_w * (g as f64);
    if lhs.is_finite() && rhs.is_finite() {
        lhs < rhs
    } else {
        (w / (g as f64)) < (best_w / (best_g as f64))
    }
}

fn best_unweighted_set(
    sets: &[Vec<usize>],
    used: &[bool],
    uncovered: &[bool],
    universe_size: usize,
) -> Option<usize> {
    let mut best_idx: Option<usize> = None;
    let mut best_cover = 0usize;

    for (i, s) in sets.iter().enumerate() {
        if used[i] {
            continue;
        }
        let mut cover = 0usize;
        for &e in s {
            if e < universe_size && uncovered[e] {
                cover += 1;
            }
        }
        if cover > best_cover {
            best_cover = cover;
            best_idx = Some(i);
        }
    }

    best_idx
}

fn best_weighted_set(
    sets: &[Vec<usize>],
    weights: &[f64],
    used: &[bool],
    uncovered: &[bool],
    universe_size: usize,
) -> Option<usize> {
    let mut best_idx: Option<usize> = None;
    let mut best_cover = 0usize;
    let mut best_weight = 0.0f64;

    for (i, s) in sets.iter().enumerate() {
        if used[i] {
            continue;
        }
        let mut cover = 0usize;
        for &e in s {
            if e < universe_size && uncovered[e] {
                cover += 1;
            }
        }
        if cover == 0 {
            continue;
        }
        let w = weights[i];
        let take = match best_idx {
            None => true,
            Some(_) => is_better_weighted(w, cover, best_weight, best_cover),
        };
        if take {
            best_idx = Some(i);
            best_cover = cover;
            best_weight = w;
        }
    }

    best_idx
}

/// Run greedy until no unused set covers anything new.
///
/// When `weights` is `Some`, runs Chvátal's weighted greedy heuristic
/// (minimizing `weight / gain` at each step). Callers must validate `weights`
/// before calling this function.
///
/// A non-zero `remaining` means the sets do not span the universe; whether
/// that is an error depends on where `universe_size` came from, which is the
/// caller's business.
pub(crate) fn greedy_picks(
    universe_size: usize,
    sets: &[Vec<usize>],
    weights: Option<&[f64]>,
    track_owner: bool,
) -> Run {
    let mut uncovered = vec![true; universe_size];
    let mut owner = track_owner.then(|| vec![usize::MAX; universe_size]);
    let mut remaining = universe_size;
    let mut chosen_sets = Vec::new();
    let mut used = vec![false; sets.len()];

    while remaining > 0 {
        let best_idx = match weights {
            None => best_unweighted_set(sets, &used, &uncovered, universe_size),
            Some(w) => best_weighted_set(sets, w, &used, &uncovered, universe_size),
        };

        let idx = match best_idx {
            Some(i) => i,
            // Nothing left to gain: the remaining elements are unreachable.
            None => break,
        };

        used[idx] = true;

        // Count while marking rather than trusting `best_cover`: the scan above
        // counts a duplicated element once per occurrence, this cannot.
        let mut n_new = 0usize;
        for &e in &sets[idx] {
            if e < universe_size && uncovered[e] {
                uncovered[e] = false;
                if let Some(owner) = owner.as_mut() {
                    owner[e] = idx;
                }
                remaining -= 1;
                n_new += 1;
                if remaining == 0 {
                    break;
                }
            }
        }

        chosen_sets.push(Pick { set: idx, n_new });
    }

    Run {
        picks: chosen_sets,
        remaining,
        owner,
    }
}

pub(crate) fn to_weighted_picks(picks: Vec<Pick>, weights: &[f64]) -> Vec<WeightedPick> {
    picks
        .into_iter()
        .map(|p| WeightedPick {
            set: p.set,
            n_new: p.n_new,
            weight: normalize_zero(weights[p.set]),
        })
        .collect()
}

/// Greedy set cover on a dense universe {0, 1, ..., universe_size - 1}.
///
/// `sets[i]` is a list of elements in set i (each in 0..universe_size).
/// Returns the picks in selection order, or None when `sets` does not span the
/// universe. That is reachable here precisely because the caller supplies
/// `universe_size` independently of the sets — see
/// [`crate::greedy_set_cover_dense_generic`] for the variant that derives it
/// and therefore cannot fail.
pub fn greedy_set_cover_dense(universe_size: usize, sets: &[Vec<usize>]) -> Option<Vec<Pick>> {
    let run = greedy_picks(universe_size, sets, None, false);
    if run.remaining == 0 {
        Some(run.picks)
    } else {
        None
    }
}

/// As [`greedy_set_cover_dense`], plus the element-to-set assignment.
///
/// The second element of the pair is indexed by element: `owner[e]` is the
/// index into `sets` of the chosen set that first covered `e`. Every element
/// appears exactly once, which is what makes it a partition of the universe
/// rather than a join — an element covered by several chosen sets is
/// attributed only to the one that reached it first.
pub fn greedy_set_cover_dense_with_owner(
    universe_size: usize,
    sets: &[Vec<usize>],
) -> Option<(Vec<Pick>, Vec<usize>)> {
    let run = greedy_picks(universe_size, sets, None, true);
    if run.remaining == 0 {
        Some((run.picks, run.owner.expect("requested above")))
    } else {
        None
    }
}

/// Weighted greedy set cover (Chvátal's heuristic) on a dense universe
/// `{0, 1, ..., universe_size - 1}`.
///
/// At each step, picks the unused set with `gain > 0` minimizing `weight / gain`.
/// Weights must be finite and non-negative (`>= 0.0`). Zero-weight sets with
/// positive gain are always preferred over positive-weight sets (ties among
/// zero-weight sets break by largest gain, then lowest set index). Ties among
/// positive-weight sets break deterministically toward the lowest set index.
pub fn greedy_set_cover_dense_weighted(
    universe_size: usize,
    sets: &[Vec<usize>],
    weights: &[f64],
) -> Result<Vec<WeightedPick>, SetCoverError> {
    validate_weights(sets.len(), weights)?;
    let run = greedy_picks(universe_size, sets, Some(weights), false);
    if run.remaining == 0 {
        Ok(to_weighted_picks(run.picks, weights))
    } else {
        Err(SetCoverError::Uncoverable {
            remaining: run.remaining,
        })
    }
}

/// As [`greedy_set_cover_dense_weighted`], plus the element-to-set assignment.
///
/// `owner[e]` is the index into `sets` of the chosen set that first covered `e`.
pub fn greedy_set_cover_dense_weighted_with_owner(
    universe_size: usize,
    sets: &[Vec<usize>],
    weights: &[f64],
) -> Result<(Vec<WeightedPick>, Vec<usize>), SetCoverError> {
    validate_weights(sets.len(), weights)?;
    let run = greedy_picks(universe_size, sets, Some(weights), true);
    if run.remaining == 0 {
        Ok((
            to_weighted_picks(run.picks, weights),
            run.owner.expect("requested above"),
        ))
    } else {
        Err(SetCoverError::Uncoverable {
            remaining: run.remaining,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn returns_none_when_sets_do_not_span_the_universe() {
        // Element 2 appears in no set, so a universe of size 3 is not coverable.
        assert_eq!(greedy_set_cover_dense(3, &[vec![0], vec![1]]), None);
    }

    #[test]
    fn empty_universe_is_trivially_covered() {
        assert_eq!(greedy_set_cover_dense(0, &[]), Some(Vec::new()));
        assert_eq!(greedy_set_cover_dense(0, &[vec![]]), Some(Vec::new()));
    }

    #[test]
    fn owner_attributes_each_element_to_the_pick_that_reached_it_first() {
        // Set 0 is picked first (3 new), so it owns 0,1,2 even though set 1
        // also contains 2. Set 1 then owns only 3.
        let (picks, owner) =
            greedy_set_cover_dense_with_owner(4, &[vec![0, 1, 2], vec![2, 3]]).unwrap();

        assert_eq!(picks[0].set, 0);
        assert_eq!(owner, vec![0, 0, 0, 1]);
        // Every element attributed exactly once, so the counts match the gains.
        for pick in &picks {
            assert_eq!(owner.iter().filter(|&&o| o == pick.set).count(), pick.n_new);
        }
    }

    #[test]
    fn owner_is_absent_when_no_cover_exists() {
        assert_eq!(
            greedy_set_cover_dense_with_owner(3, &[vec![0], vec![1]]),
            None
        );
    }

    #[test]
    fn out_of_range_elements_are_ignored() {
        // 9 is outside the universe and must not be counted as a gain.
        let picks = greedy_set_cover_dense(2, &[vec![0, 9], vec![1]]).unwrap();
        assert_eq!(picks.iter().map(|p| p.n_new).sum::<usize>(), 2);
    }

    #[test]
    fn weighted_prefers_lower_cost_per_element() {
        // Set 0 covers {0, 1, 2} for cost 10 (3.33/el).
        // Set 1 covers {0, 1} for cost 2 (1.0/el).
        // Set 2 covers {2} for cost 2 (2.0/el).
        // Weighted greedy must pick Set 1 then Set 2 (total cost 4) instead of Set 0 (cost 10).
        let sets = vec![vec![0, 1, 2], vec![0, 1], vec![2]];
        let weights = vec![10.0, 2.0, 2.0];

        let picks = greedy_set_cover_dense_weighted(3, &sets, &weights).unwrap();
        assert_eq!(
            picks,
            vec![
                WeightedPick {
                    set: 1,
                    n_new: 2,
                    weight: 2.0
                },
                WeightedPick {
                    set: 2,
                    n_new: 1,
                    weight: 2.0
                },
            ]
        );
    }

    #[test]
    fn weighted_with_owner_partitions_universe() {
        let sets = vec![vec![0, 1, 2], vec![0, 1], vec![1, 2]];
        let weights = vec![10.0, 2.0, 2.0];

        let (picks, owner) =
            greedy_set_cover_dense_weighted_with_owner(3, &sets, &weights).unwrap();
        assert_eq!(picks.iter().map(|p| p.set).collect::<Vec<_>>(), vec![1, 2]);
        assert_eq!(owner, vec![1, 1, 2]);
        for pick in &picks {
            assert_eq!(owner.iter().filter(|&&o| o == pick.set).count(), pick.n_new);
        }
    }

    #[test]
    fn weighted_zero_cost_sets_preferred_and_useless_zero_sets_skipped() {
        // Set 0: empty, weight 0 -> must never be picked
        // Set 1: {0}, weight 0 -> free, gain 1
        // Set 2: {0, 1}, weight 0 -> free, gain 2 (wins tie among 0-weight sets!)
        // Set 3: {2}, weight 5 -> picked after free sets
        let sets = vec![vec![], vec![0], vec![0, 1], vec![2]];
        let weights = vec![0.0, -0.0, 0.0, 5.0];

        let picks = greedy_set_cover_dense_weighted(3, &sets, &weights).unwrap();
        assert_eq!(
            picks,
            vec![
                WeightedPick {
                    set: 2,
                    n_new: 2,
                    weight: 0.0
                },
                WeightedPick {
                    set: 3,
                    n_new: 1,
                    weight: 5.0
                },
            ]
        );
        // -0.0 normalized to +0.0
        assert!(picks[0].weight.is_sign_positive());
    }

    #[test]
    fn weighted_negative_zero_normalizes_to_positive_zero() {
        let picks = greedy_set_cover_dense_weighted(1, &[vec![0]], &[-0.0]).unwrap();
        assert_eq!(picks[0].weight, 0.0);
        assert!(picks[0].weight.is_sign_positive());
    }

    #[test]
    fn weighted_handles_extreme_weights_without_overflow() {
        let sets = vec![vec![0, 1], vec![0, 1, 2]];
        let weights = vec![1e308, 1e308];

        let picks = greedy_set_cover_dense_weighted(3, &sets, &weights).unwrap();
        assert_eq!(picks.len(), 1);
        assert_eq!(picks[0].set, 1);
    }

    #[test]
    fn weighted_rejects_invalid_weights_and_mismatches() {
        assert_eq!(
            greedy_set_cover_dense_weighted(1, &[vec![0]], &[]),
            Err(SetCoverError::WeightLengthMismatch {
                n_sets: 1,
                n_weights: 0
            })
        );
        assert_eq!(
            greedy_set_cover_dense_weighted(1, &[vec![0]], &[-1.0]),
            Err(SetCoverError::InvalidWeight {
                index: 0,
                weight: -1.0
            })
        );
        assert!(matches!(
            greedy_set_cover_dense_weighted(1, &[vec![0]], &[f64::NAN]),
            Err(SetCoverError::InvalidWeight { index: 0, .. })
        ));
        assert_eq!(
            greedy_set_cover_dense_weighted(1, &[vec![0]], &[f64::INFINITY]),
            Err(SetCoverError::InvalidWeight {
                index: 0,
                weight: f64::INFINITY
            })
        );
        assert_eq!(
            greedy_set_cover_dense_weighted(1, &[vec![0]], &[f64::NEG_INFINITY]),
            Err(SetCoverError::InvalidWeight {
                index: 0,
                weight: f64::NEG_INFINITY
            })
        );
        // Validation runs even on an empty universe.
        assert_eq!(
            greedy_set_cover_dense_weighted(0, &[vec![]], &[-0.5]),
            Err(SetCoverError::InvalidWeight {
                index: 0,
                weight: -0.5
            })
        );
    }

    #[test]
    fn weighted_returns_uncoverable_error() {
        assert_eq!(
            greedy_set_cover_dense_weighted(3, &[vec![0], vec![1]], &[1.0, 2.0]),
            Err(SetCoverError::Uncoverable { remaining: 1 })
        );
        assert_eq!(
            greedy_set_cover_dense_weighted_with_owner(3, &[vec![0], vec![1]], &[1.0, 2.0]),
            Err(SetCoverError::Uncoverable { remaining: 1 })
        );
    }
}
