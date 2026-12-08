#' Greedy Set Cover
#'
#' High-performance greedy set cover solver backed by Rust (`setcover-core`).
#' Accepts either a long-form `data.frame`/`data.table` or a named `list` of
#' element vectors.
#'
#' Results come back in greedy selection order, highest-gain set first, so any
#' prefix is itself a good partial cover: take the first `k` rows for the `k`
#' sets that cover the most.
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
#'   (marginal gain), and `n_cum` (running total). `"pairs"` returns one row
#'   per unique element with columns `set` and `element`, partitioned by
#'   whichever chosen set covered each element first.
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
setcover <- function(x, set_col = 1L, el_col = 2L, output = c("sets", "pairs")) {
  output <- match.arg(output)

  if (is.data.frame(x)) {
    return(.setcover_dataframe(x, set_col = set_col, el_col = el_col, output = output))
  }
  if (is.list(x)) {
    return(.setcover_list(x, output = output))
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

.match_fast <- function(x, table) {
  if (is.character(x)) {
    data.table::chmatch(x, table)
  } else {
    match(x, table)
  }
}

.empty_result <- function(s_proto, e_proto, output) {
  if (output == "pairs") {
    return(data.table::data.table(set = s_proto[0], element = e_proto[0]))
  }
  data.table::data.table(
    set = s_proto[0],
    step = integer(0),
    n_new = integer(0),
    n_cum = integer(0)
  )
}

.format_result <- function(res, uniq_sets, uniq_els, output) {
  if (output == "pairs") {
    step_of_set <- match(res$owner, res$set)
    ord <- order(step_of_set, seq_along(uniq_els), method = "radix")
    return(data.table::data.table(
      set = uniq_sets[res$owner[ord]],
      element = uniq_els[ord]
    ))
  }

  data.table::data.table(
    set = uniq_sets[res$set],
    step = seq_along(res$set),
    n_new = res$n_new,
    n_cum = cumsum(res$n_new)
  )
}

.setcover_dataframe <- function(x, set_col, el_col, output) {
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

  s_raw <- x[[n1]]
  e_raw <- x[[n2]]

  keep <- !is.na(s_raw) & !is.na(e_raw)
  s_vals <- s_raw[keep]
  e_vals <- e_raw[keep]

  if (length(s_vals) == 0L) {
    return(.empty_result(s_raw, e_raw, output))
  }

  # Deduplicate (set, element) pairs and sort in C/radix order so dense ranks
  # and tie-breaks match the Python bindings deterministically across locales.
  dt <- unique(data.table::data.table(s = s_vals, e = e_vals))
  data.table::setorderv(dt, c("s", "e"))

  set_ids <- data.table::rleid(dt$s) - 1L
  uniq_sets <- dt$s[!duplicated(set_ids)]

  uniq_els <- sort(unique(dt$e), method = "radix")
  el_ids <- .match_fast(dt$e, uniq_els) - 1L

  solver <- if (output == "pairs") {
    greedy_set_cover_dense_with_owner_r
  } else {
    greedy_set_cover_dense_r
  }
  res <- solver(set_ids, el_ids, length(uniq_sets), length(uniq_els))
  .format_result(res, uniq_sets, uniq_els, output)
}

.setcover_list <- function(x, output) {
  if (length(x) == 0L) {
    return(.empty_result(character(0), integer(0), output))
  }

  nms <- names(x)
  if (is.null(nms) || any(is.na(nms)) || any(!nzchar(nms))) {
    stop("List input must be a named list with non-empty names.", call. = FALSE)
  }

  cleaned <- lapply(x, function(v) {
    if (length(v) == 0L) return(v)
    unique(v[!is.na(v)])
  })
  lens <- lengths(cleaned)
  if (sum(lens) == 0L) {
    proto <- if (length(cleaned) > 0L) cleaned[[1L]] else integer(0)
    return(.empty_result(character(0), proto, output))
  }

  all_els <- unlist(cleaned, use.names = FALSE)
  uniq_els <- unique(all_els)
  el_ids <- .match_fast(all_els, uniq_els) - 1L
  set_ids <- rep(seq_along(x) - 1L, times = lens)

  solver <- if (output == "pairs") {
    greedy_set_cover_dense_with_owner_r
  } else {
    greedy_set_cover_dense_r
  }
  res <- solver(set_ids, el_ids, length(x), length(uniq_els))
  .format_result(res, nms, uniq_els, output)
}
