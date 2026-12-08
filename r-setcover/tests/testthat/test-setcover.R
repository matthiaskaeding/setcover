# Independent pure-R textbook greedy oracle used to verify the Rust backend.
textbook_greedy_df <- function(df, set_col = 1L, el_col = 2L) {
  n1 <- if (is.character(set_col)) set_col else names(df)[[set_col]]
  n2 <- if (is.character(el_col)) el_col else names(df)[[el_col]]

  s_vals <- df[[n1]]
  e_vals <- df[[n2]]
  keep <- !is.na(s_vals) & !is.na(e_vals)
  s_vals <- s_vals[keep]
  e_vals <- e_vals[keep]

  if (length(s_vals) == 0L) {
    return(list(
      sets = data.frame(
        set = s_vals[0],
        step = integer(0),
        n_new = integer(0),
        n_cum = integer(0),
        stringsAsFactors = FALSE
      ),
      pairs = data.frame(
        set = s_vals[0],
        element = e_vals[0],
        stringsAsFactors = FALSE
      )
    ))
  }

  # Sort unique sets and elements in C/radix order to match dense ranking.
  uniq_sets <- sort(unique(s_vals), method = "radix")
  uniq_els <- sort(unique(e_vals), method = "radix")

  s_idx <- match(s_vals, uniq_sets)
  e_idx <- match(e_vals, uniq_els)

  # Deduplicate (set, element) pairs.
  members <- lapply(seq_along(uniq_sets), function(i) unique(e_idx[s_idx == i]))
  uncovered <- rep(TRUE, length(uniq_els))
  used <- rep(FALSE, length(uniq_sets))
  owner <- integer(length(uniq_els))

  chosen <- integer(0)
  gains <- integer(0)

  while (any(uncovered)) {
    best_i <- NA_integer_
    best_gain <- 0L
    for (i in seq_along(members)) {
      if (used[[i]]) next
      g <- sum(uncovered[members[[i]]])
      if (g > best_gain) {
        best_gain <- g
        best_i <- i
      }
    }
    if (is.na(best_i) || best_gain == 0L) break
    used[[best_i]] <- TRUE
    newly <- members[[best_i]][uncovered[members[[best_i]]]]
    uncovered[newly] <- FALSE
    owner[newly] <- best_i
    chosen <- c(chosen, best_i)
    gains <- c(gains, length(newly))
  }

  step_of_set <- match(owner, chosen)
  pair_ord <- order(step_of_set, seq_along(uniq_els))

  list(
    sets = data.frame(
      set = uniq_sets[chosen],
      step = seq_along(chosen),
      n_new = gains,
      n_cum = cumsum(gains),
      stringsAsFactors = FALSE
    ),
    pairs = data.frame(
      set = uniq_sets[owner[pair_ord]],
      element = uniq_els[pair_ord],
      stringsAsFactors = FALSE
    )
  )
}

test_that("setcover returns picks in selection order with marginal gains", {
  df <- data.frame(
    set = c("A", "A", "B", "C"),
    element = c(1L, 2L, 2L, 3L),
    stringsAsFactors = FALSE
  )

  res <- setcover(df)

  expect_s3_class(res, "data.table")
  expect_identical(names(res), c("set", "step", "n_new", "n_cum"))
  expect_identical(res$set, c("A", "C"))
  expect_identical(res$step, 1:2)
  expect_identical(res$n_new, c(2L, 1L))
  expect_identical(res$n_cum, c(2L, 3L))
})

test_that("setcover orders by greedy gain rather than alphabetically", {
  df <- data.frame(
    set = c("A", "A", "B", "B", "B", "C", "C"),
    element = c(10L, 20L, 10L, 20L, 30L, 40L, 50L),
    stringsAsFactors = FALSE
  )

  res <- setcover(df)

  expect_identical(res$set, c("B", "C"))
  expect_identical(res$step, 1:2)
  expect_identical(res$n_new, c(3L, 2L))
  expect_identical(res$n_cum, c(3L, 5L))
})

test_that("setcover works with data.table input and ignores extra columns", {
  dt <- data.table::data.table(
    extra = 1:4,
    bucket = c("X", "Y", "Z", "X"),
    item = c("hat", "hat", "scarf", "glove")
  )

  by_name <- setcover(dt, set_col = "bucket", el_col = "item")
  by_pos <- setcover(dt, set_col = 2L, el_col = 3L)

  expect_s3_class(by_name, "data.table")
  expect_identical(by_name$set, c("X", "Z"))
  expect_identical(by_name$n_new, c(2L, 1L))
  expect_equal(as.data.frame(by_name), as.data.frame(by_pos))
})

test_that("n_cum reaches universe size", {
  df <- data.frame(
    set = c("A", "A", "A", "B", "B", "B", "C", "C", "C"),
    element = c(1L, 2L, 3L, 3L, 4L, 5L, 5L, 6L, 7L),
    stringsAsFactors = FALSE
  )

  res <- setcover(df)

  expect_identical(res$n_cum[nrow(res)], length(unique(df$element)))
})

test_that("setcover drops NA rows and duplicate (set, element) pairs", {
  df_na <- data.frame(
    bucket = c("north", "south", NA, "west"),
    element = c(1L, NA, 2L, 3L),
    stringsAsFactors = FALSE
  )
  res_na <- setcover(df_na)
  expect_identical(sort(res_na$set), c("north", "west"))

  # Repeating (A, 1) must not inflate A's gain above B's.
  df_dup <- data.frame(
    set = c("A", "A", "A", "A", "B", "B", "B", "C", "C"),
    element = c(1L, 1L, 1L, 2L, 1L, 2L, 3L, 4L, 5L),
    stringsAsFactors = FALSE
  )
  with_dups <- setcover(df_dup)
  deduped <- setcover(unique(df_dup))

  expect_identical(with_dups$set, c("B", "C"))
  expect_identical(with_dups$n_new, c(3L, 2L))
  expect_equal(as.data.frame(with_dups), as.data.frame(deduped))
})

test_that("setcover handles empty, all-NA, and single-row data.frames", {
  empty <- data.frame(
    set = character(0),
    element = integer(0),
    stringsAsFactors = FALSE
  )
  res_empty <- setcover(empty)
  expect_s3_class(res_empty, "data.table")
  expect_identical(names(res_empty), c("set", "step", "n_new", "n_cum"))
  expect_identical(nrow(res_empty), 0L)
  expect_type(res_empty$set, "character")

  all_na <- data.frame(
    set = c(NA_character_, NA_character_),
    element = c(NA_integer_, NA_integer_),
    stringsAsFactors = FALSE
  )
  res_na <- setcover(all_na)
  expect_identical(nrow(res_na), 0L)
  expect_identical(names(res_na), c("set", "step", "n_new", "n_cum"))

  single <- data.frame(set = "only", element = 42L, stringsAsFactors = FALSE)
  res_single <- setcover(single)
  expect_identical(res_single$set, "only")
  expect_identical(res_single$step, 1L)
  expect_identical(res_single$n_new, 1L)
  expect_identical(res_single$n_cum, 1L)
})

test_that("setcover breaks ties deterministically by sorted label order", {
  # Equal-size disjoint sets: input order is reversed, but sorted label order
  # must win ties (matching Python setcovering).
  df <- data.frame(
    set = c("C", "C", "A", "A", "B", "B"),
    element = c(5L, 6L, 1L, 2L, 3L, 4L),
    stringsAsFactors = FALSE
  )
  res <- setcover(df)
  expect_identical(res$set, c("A", "B", "C"))

  # Integer set labels sort numerically (9 before 10 before 100).
  df_int <- data.frame(set = c(100L, 10L, 9L), element = c(1L, 2L, 3L))
  res_int <- setcover(df_int)
  expect_identical(res_int$set, c(9L, 10L, 100L))
})

test_that("setcover preserves label types (integer, numeric, factor)", {
  df_int <- data.frame(set = c(10L, 10L, 20L), element = c(1L, 2L, 3L))
  res_int <- setcover(df_int)
  expect_type(res_int$set, "integer")
  expect_identical(res_int$set, c(10L, 20L))

  df_num <- data.frame(set = c(1.5, 1.5, 2.5), element = c(0.1, 0.2, 0.3))
  res_num <- setcover(df_num)
  expect_type(res_num$set, "double")
  expect_identical(res_num$set, c(1.5, 2.5))

  df_fac <- data.frame(
    set = factor(c("A", "A", "B", "C")),
    element = c(1L, 2L, 2L, 3L)
  )
  res_fac <- setcover(df_fac)
  expect_identical(as.character(res_fac$set), c("A", "C"))
})

test_that("output = 'pairs' expands the cover into a universe partition", {
  df <- data.frame(
    set = c("A", "A", "B", "B", "B", "C", "C"),
    element = c(10L, 20L, 10L, 20L, 30L, 40L, 50L),
    stringsAsFactors = FALSE
  )

  prs <- setcover(df, output = "pairs")
  expect_s3_class(prs, "data.table")
  expect_identical(names(prs), c("set", "element"))
  expect_identical(prs$set, c("B", "B", "B", "C", "C"))
  expect_identical(prs$element, c(10L, 20L, 30L, 40L, 50L))

  # Every element appears once, attributed to the first pick that covered it.
  df_overlap <- data.frame(
    set = c("A", "A", "A", "B", "B", "B", "C", "C", "C"),
    element = c(1L, 2L, 3L, 3L, 4L, 5L, 5L, 6L, 7L),
    stringsAsFactors = FALSE
  )
  picks <- setcover(df_overlap, output = "sets")
  prs_ov <- setcover(df_overlap, output = "pairs")

  expect_identical(sort(prs_ov$element), sort(unique(df_overlap$element)))
  expect_identical(nrow(prs_ov), length(unique(df_overlap$element)))

  # Counts per set match n_new and ordering matches selection order.
  runs <- rle(prs_ov$set)
  expect_identical(runs$values, picks$set)
  expect_identical(runs$lengths, picks$n_new)

  # Empty input in pairs mode.
  empty_prs <- setcover(
    data.frame(set = character(0), element = integer(0), stringsAsFactors = FALSE),
    output = "pairs"
  )
  expect_s3_class(empty_prs, "data.table")
  expect_identical(names(empty_prs), c("set", "element"))
  expect_identical(nrow(empty_prs), 0L)
})

test_that("setcover accepts named list input for both sets and pairs output", {
  sets <- list(A = c(10L, 20L), B = c(10L, 20L, 30L), C = c(40L, 50L))

  res <- setcover(sets)
  expect_s3_class(res, "data.table")
  expect_identical(res$set, c("B", "C"))
  expect_identical(res$step, 1:2)
  expect_identical(res$n_new, c(3L, 2L))
  expect_identical(res$n_cum, c(3L, 5L))

  prs <- setcover(sets, output = "pairs")
  expect_identical(names(prs), c("set", "element"))
  expect_identical(prs$set, c("B", "B", "B", "C", "C"))
  expect_identical(prs$element, c(10L, 20L, 30L, 40L, 50L))

  # Empty list & list of empty sets.
  expect_identical(nrow(setcover(list())), 0L)
  expect_identical(nrow(setcover(list(A = integer(0), B = integer(0)))), 0L)
  expect_identical(nrow(setcover(list(), output = "pairs")), 0L)

  # Empty sets are skipped.
  skip_res <- setcover(list(A = integer(0), B = c(1L, 1L, NA_integer_)))
  expect_identical(skip_res$set, "B")
  expect_identical(skip_res$n_new, 1L)
})

test_that("setcover rejects invalid arguments cleanly", {
  df <- data.frame(set = c("A", "B"), element = c(1L, 2L))

  expect_error(setcover(df, output = "labels"))
  expect_error(setcover(data.frame(set = c("A", "B"))), "at least two columns")
  expect_error(setcover(df, set_col = "missing", el_col = "element"), "available: set, element")
  expect_error(setcover(df, set_col = "set", el_col = "missing"), "available: set, element")
  expect_error(setcover(df, set_col = "set", el_col = "set"), "must name different columns")
  expect_error(setcover(df, set_col = "set", el_col = 1L), "must name different columns")
  expect_error(setcover(df, set_col = 5L, el_col = 2L), "out of range")
  expect_error(setcover(df, set_col = 0L, el_col = 2L), "out of range")
  expect_error(setcover(df, set_col = c(1L, 2L), el_col = 2L), "single column name or position")
  expect_error(setcover(df, set_col = NA, el_col = 2L), "single column name or position")
  expect_error(setcover(list(c(1L, 2L), c(2L, 3L))))
  expect_error(setcover(42))
})

test_that("setcover agrees with independent pure-R textbook oracle on random instances", {
  set.seed(2026)
  for (trial in seq_len(15L)) {
    n_sets <- sample(3:15, 1L)
    n_els <- sample(4:25, 1L)
    n_rows <- sample(15:80, 1L)
    df <- data.frame(
      set = paste0("S", sample.int(n_sets, n_rows, replace = TRUE)),
      element = sample.int(n_els, n_rows, replace = TRUE),
      stringsAsFactors = FALSE
    )

    oracle <- textbook_greedy_df(df)
    got_sets <- setcover(df, output = "sets")
    got_pairs <- setcover(df, output = "pairs")

    expect_equal(as.data.frame(got_sets), oracle$sets)
    expect_equal(as.data.frame(got_pairs), oracle$pairs)
  }
})
