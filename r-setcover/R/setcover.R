#' Greedy Set Cover
#'
#' High-performance greedy set cover solver backed by Rust (`setcover-core`).
#' Accepts either a long-form `data.frame`/`data.table` or a named `list` of
#' element vectors, with optional per-set weights for Chvátal's weighted greedy
#' algorithm.
#'
#' Results come back in greedy selection order, so any prefix is itself a good
#' partial cover: take the first `k` rows for the best `k`-set prefix. When
#' weights are supplied, each step picks the unused set with positive marginal
#' gain minimizing `weight / gain` (zero-weight sets with positive gain are
#' preferred first, breaking ties by largest gain then lowest set label).
#'
#' @param x A `data.frame`/`data.table` in long format with one column of set
#'   labels and one of elements (extra columns are ignored), or a named `list`
#'   mapping set labels to vectors of elements.
#' @param set_col Column holding set labels, by name or 1-based position
#'   (data.frame input only). Defaults to `1L`.
#' @param el_col Column holding elements, by name or 1-based position
#'   (data.frame input only). Defaults to `2L`.
#' @param output Return shape: `"sets"` (default) returns one row per chosen
#'   set with columns `set`, `step` (1-based selection order), `n_new`
#'   (marginal gain), and `n_cum` (running total); when weighted, also includes
#'   `weight` and `weight_cum` (cumulative cost). `"pairs"` returns one row
#'   per unique element with columns `set` and `element`, partitioned by
#'   whichever chosen set covered each element first.
#' @param weight_col Optional column holding non-negative finite set weights,
#'   by name or 1-based position (data.frame input only). Rows with `NA` in
#'   `weight_col` are ignored; conflicting weights for the same set raise an
#'   error. Mutually exclusive with `weights`.
#' @param weights Optional numeric vector of non-negative finite set weights.
#'   Must be a named vector matching set labels for `data.frame` input; for
#'   `list` input, may be either a named vector matching `names(x)` or an
#'   unnamed vector of length `length(x)`. Mutually exclusive with `weight_col`.
#' @return A `data.table`.
#' @useDynLib setcovering, .registration = TRUE
#' @importFrom data.table data.table as.data.table
#' @export
#' @examples
#' df <- data.frame(
#'   set = c("A", "A", "B", "B", "B", "C", "C"),
#'   element = c(10L, 20L, 10L, 20L, 30L, 40L, 50L)
#' )
#' setcover(df)
#' setcover(df, output = "pairs")
#' setcover(list(A = c(1L, 2L), B = 2L, C = 3L))
#'
#' # Weighted set cover
#' wdf <- data.frame(
#'   set = c("A", "A", "A", "B", "B", "C"),
#'   element = c(1L, 2L, 3L, 1L, 2L, 3L),
#'   cost = c(10, 10, 10, 2, 2, 2)
#' )
#' setcover(wdf, weight_col = "cost")
#' setcover(list(A = 1:3, B = 1:2, C = 3L), weights = c(A = 10, B = 2, C = 2))
setcover <- function(
  x,
  set_col = 1L,
  el_col = 2L,
  output = c("sets", "pairs"),
  weight_col = NULL,
  weights = NULL
) {
  output <- match.arg(output)

  if (!is.null(weight_col) && !is.null(weights)) {
    stop("Specify at most one of 'weight_col' or 'weights', not both.", call. = FALSE)
  }

  if (is.data.frame(x)) {
    return(.setcover_dataframe(
      x,
      set_col = set_col,
      el_col = el_col,
      output = output,
      weight_col = weight_col,
      weights = weights
    ))
  }
  if (is.list(x)) {
    return(.setcover_list(x, output = output, weight_col = weight_col, weights = weights))
  }

  stop(
    "Unsupported input: provide a data.frame/data.table or a named list of element vectors.",
    call. = FALSE
  )
}

.resolve_col <- function(col, col_names, arg_name) {
  if (length(col) != 1L || is.na(col)) {
    stop(sprintf("'%s' must be a single column name or position.", arg_name), call. = FALSE)
  }
  if (is.character(col)) {
    if (!col %in% col_names) {
      stop(
        sprintf(
          "%s = \"%s\" is not a column of x; available: %s",
          arg_name,
          col,
          paste(col_names, collapse = ", ")
        ),
        call. = FALSE
      )
    }
    return(col)
  }
  if (is.numeric(col)) {
    idx <- as.integer(col)
    if (is.na(idx) || idx < 1L || idx > length(col_names)) {
      stop(
        sprintf(
          "%s = %s is out of range; x has %d columns.",
          arg_name,
          as.character(col),
          length(col_names)
        ),
        call. = FALSE
      )
    }
    return(col_names[[idx]])
  }
  stop(sprintf("'%s' must be a column name or integer position.", arg_name), call. = FALSE)
}

.validate_weight_values <- function(w) {
  if (any(is.na(w)) || any(!is.finite(w)) || any(w < 0)) {
    stop("Weights must be finite and non-negative.", call. = FALSE)
  }
  w[w == 0] <- 0
  w
}

.resolve_weights_vector <- function(weights, labels, allow_unnamed) {
  if (!is.numeric(weights)) {
    stop("'weights' must be a numeric vector.", call. = FALSE)
  }
  w_nms <- names(weights)
  if (is.null(w_nms)) {
    if (!allow_unnamed) {
      if (length(weights) == 0L && length(labels) == 0L) {
        return(numeric(0))
      }
      stop("'weights' must be a named numeric vector for data.frame input.", call. = FALSE)
    }
    if (length(weights) != length(labels)) {
      stop(
        sprintf(
          "Unnamed 'weights' length (%d) must match number of sets (%d).",
          length(weights),
          length(labels)
        ),
        call. = FALSE
      )
    }
    return(.validate_weight_values(as.numeric(weights)))
  }

  if (any(is.na(w_nms)) || any(!nzchar(w_nms))) {
    stop("Named 'weights' vector must have non-empty names.", call. = FALSE)
  }
  dup_idx <- anyDuplicated(w_nms)
  if (dup_idx > 0L) {
    stop(sprintf("Duplicate name '%s' in 'weights'.", w_nms[[dup_idx]]), call. = FALSE)
  }
  if (length(labels) == 0L) {
    return(numeric(0))
  }

  label_chr <- as.character(labels)
  idx <- .match_fast(label_chr, w_nms)
  if (any(is.na(idx))) {
    missing_label <- label_chr[[which(is.na(idx))[[1L]]]]
    stop(sprintf("Missing weight for set '%s'.", missing_label), call. = FALSE)
  }
  .validate_weight_values(as.numeric(weights[idx]))
}

.match_fast <- function(x, table) {
  if (is.character(x)) {
    data.table::chmatch(x, table)
  } else {
    match(x, table)
  }
}

.empty_result <- function(s_proto, e_proto, output, weighted = FALSE) {
  if (output == "pairs") {
    return(data.table::data.table(set = s_proto[0], element = e_proto[0]))
  }
  if (weighted) {
    return(data.table::data.table(
      set = s_proto[0],
      step = integer(0),
      n_new = integer(0),
      n_cum = integer(0),
      weight = numeric(0),
      weight_cum = numeric(0)
    ))
  }
  data.table::data.table(
    set = s_proto[0],
    step = integer(0),
    n_new = integer(0),
    n_cum = integer(0)
  )
}

.format_result <- function(res, uniq_sets, uniq_els, output, weighted = FALSE) {
  if (output == "pairs") {
    step_of_set <- match(res$owner, res$set)
    ord <- order(step_of_set, seq_along(uniq_els), method = "radix")
    return(data.table::data.table(
      set = uniq_sets[res$owner[ord]],
      element = uniq_els[ord]
    ))
  }

  if (weighted) {
    return(data.table::data.table(
      set = uniq_sets[res$set],
      step = seq_along(res$set),
      n_new = res$n_new,
      n_cum = cumsum(res$n_new),
      weight = res$weight,
      weight_cum = cumsum(res$weight)
    ))
  }

  data.table::data.table(
    set = uniq_sets[res$set],
    step = seq_along(res$set),
    n_new = res$n_new,
    n_cum = cumsum(res$n_new)
  )
}

.setcover_dataframe <- function(x, set_col, el_col, output, weight_col = NULL, weights = NULL) {
  if (ncol(x) < 2L) {
    stop(
      sprintf("x must have at least two columns, but has %d.", ncol(x)),
      call. = FALSE
    )
  }
  col_names <- names(x)
  n1 <- .resolve_col(set_col, col_names, "set_col")
  n2 <- .resolve_col(el_col, col_names, "el_col")
  if (identical(n1, n2)) {
    stop(
      sprintf("set_col and el_col must name different columns, both are \"%s\".", n1),
      call. = FALSE
    )
  }

  is_weighted <- !is.null(weight_col) || !is.null(weights)

  nw_col <- NULL
  if (!is.null(weight_col)) {
    nw_col <- .resolve_col(weight_col, col_names, "weight_col")
    if (identical(nw_col, n1) || identical(nw_col, n2)) {
      stop(
        sprintf("weight_col must name a different column from set_col and el_col; got \"%s\".", nw_col),
        call. = FALSE
      )
    }
  } else if (!is.null(weights)) {
    # Validate shape/type of weights upfront even if the data frame is empty.
    if (!is.numeric(weights)) {
      stop("'weights' must be a numeric vector.", call. = FALSE)
    }
    if (is.null(names(weights)) && length(weights) > 0L) {
      stop("'weights' must be a named numeric vector for data.frame input.", call. = FALSE)
    }
  }

  s_raw <- x[[n1]]
  e_raw <- x[[n2]]

  if (!is.null(nw_col)) {
    w_raw <- x[[nw_col]]
    if (!is.numeric(w_raw) && !(is.logical(w_raw) && all(is.na(w_raw)))) {
      stop(sprintf("weight_col = \"%s\" must be numeric.", nw_col), call. = FALSE)
    }
    se_keep <- !is.na(s_raw) & !is.na(e_raw)
    if (is.numeric(w_raw) && any(is.nan(w_raw[se_keep]))) {
      stop("Weights must be finite and non-negative (found NaN).", call. = FALSE)
    }
    keep <- se_keep & !is.na(w_raw)
    s_vals <- s_raw[keep]
    e_vals <- e_raw[keep]
    w_vals <- as.numeric(w_raw[keep])

    if (length(s_vals) == 0L) {
      return(.empty_result(s_raw, e_raw, output, weighted = TRUE))
    }

    w_vals <- .validate_weight_values(w_vals)

    # Sort before deduplicating (s, e) so conflicting weights on duplicate rows
    # are caught as well as across different elements of the same set.
    dt <- data.table::data.table(s = s_vals, e = e_vals, w = w_vals)
    data.table::setorderv(dt, c("s", "e"))
    set_ids_all <- data.table::rleid(dt$s) - 1L
    first_idx <- !duplicated(set_ids_all)
    first_w <- dt$w[first_idx]
    mismatch <- dt$w != first_w[set_ids_all + 1L]
    if (any(mismatch)) {
      bad_pos <- which(mismatch)[[1L]]
      bad_set <- dt$s[[bad_pos]]
      stop(
        sprintf(
          "Conflicting weights for set '%s': found both %g and %g.",
          as.character(bad_set),
          first_w[[set_ids_all[[bad_pos]] + 1L]],
          dt$w[[bad_pos]]
        ),
        call. = FALSE
      )
    }

    dt <- unique(dt, by = c("s", "e"))
    set_ids <- data.table::rleid(dt$s) - 1L
    uniq_sets <- dt$s[!duplicated(set_ids)]
    set_weights <- first_w
  } else {
    keep <- !is.na(s_raw) & !is.na(e_raw)
    s_vals <- s_raw[keep]
    e_vals <- e_raw[keep]

    if (length(s_vals) == 0L) {
      if (!is.null(weights)) {
        .resolve_weights_vector(weights, character(0), allow_unnamed = FALSE)
      }
      return(.empty_result(s_raw, e_raw, output, weighted = is_weighted))
    }

    # Deduplicate (set, element) pairs and sort in C/radix order so dense ranks
    # and tie-breaks match the Python bindings deterministically across locales.
    dt <- unique(data.table::data.table(s = s_vals, e = e_vals))
    data.table::setorderv(dt, c("s", "e"))

    set_ids <- data.table::rleid(dt$s) - 1L
    uniq_sets <- dt$s[!duplicated(set_ids)]
    set_weights <- if (!is.null(weights)) {
      .resolve_weights_vector(weights, uniq_sets, allow_unnamed = FALSE)
    } else {
      NULL
    }
  }

  uniq_els <- sort(unique(dt$e), method = "radix")
  el_ids <- .match_fast(dt$e, uniq_els) - 1L

  if (is_weighted) {
    solver <- if (output == "pairs") {
      greedy_set_cover_dense_weighted_with_owner_r
    } else {
      greedy_set_cover_dense_weighted_r
    }
    res <- solver(set_ids, el_ids, set_weights, length(uniq_sets), length(uniq_els))
  } else {
    solver <- if (output == "pairs") {
      greedy_set_cover_dense_with_owner_r
    } else {
      greedy_set_cover_dense_r
    }
    res <- solver(set_ids, el_ids, length(uniq_sets), length(uniq_els))
  }
  .format_result(res, uniq_sets, uniq_els, output, weighted = is_weighted)
}

.setcover_list <- function(x, output, weight_col = NULL, weights = NULL) {
  if (!is.null(weight_col)) {
    stop("'weight_col' is only supported for data.frame input; pass 'weights' instead.", call. = FALSE)
  }

  is_weighted <- !is.null(weights)

  if (length(x) == 0L) {
    if (is_weighted) {
      .resolve_weights_vector(weights, character(0), allow_unnamed = TRUE)
    }
    return(.empty_result(character(0), integer(0), output, weighted = is_weighted))
  }

  nms <- names(x)
  if (is.null(nms) || any(is.na(nms)) || any(!nzchar(nms))) {
    stop("List input must be a named list with non-empty names.", call. = FALSE)
  }

  set_weights <- if (is_weighted) {
    .resolve_weights_vector(weights, nms, allow_unnamed = TRUE)
  } else {
    NULL
  }

  cleaned <- lapply(x, function(v) {
    if (length(v) == 0L) return(v)
    unique(v[!is.na(v)])
  })
  lens <- lengths(cleaned)
  if (sum(lens) == 0L) {
    proto <- if (length(cleaned) > 0L) cleaned[[1L]] else integer(0)
    return(.empty_result(character(0), proto, output, weighted = is_weighted))
  }

  all_els <- unlist(cleaned, use.names = FALSE)
  uniq_els <- unique(all_els)
  el_ids <- .match_fast(all_els, uniq_els) - 1L
  set_ids <- rep(seq_along(x) - 1L, times = lens)

  if (is_weighted) {
    solver <- if (output == "pairs") {
      greedy_set_cover_dense_weighted_with_owner_r
    } else {
      greedy_set_cover_dense_weighted_r
    }
    res <- solver(set_ids, el_ids, set_weights, length(x), length(uniq_els))
  } else {
    solver <- if (output == "pairs") {
      greedy_set_cover_dense_with_owner_r
    } else {
      greedy_set_cover_dense_r
    }
    res <- solver(set_ids, el_ids, length(x), length(uniq_els))
  }
  .format_result(res, nms, uniq_els, output, weighted = is_weighted)
}
