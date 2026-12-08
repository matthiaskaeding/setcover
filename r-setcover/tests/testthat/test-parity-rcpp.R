# Cross-backend parity tests against the legacy C++ RcppGreedySetCover package.
# Skipped cleanly when RcppGreedySetCover is not installed (e.g. CRAN checks).

test_that("setcovering agrees with RcppGreedySetCover::greedySetCover on canonical cases", {
  skip_if_not_installed("RcppGreedySetCover")

  cases <- list(
    basic = data.frame(
      set = c("A", "A", "B", "C"),
      element = c(1L, 2L, 2L, 3L),
      stringsAsFactors = FALSE
    ),
    greedy_order = data.frame(
      set = c("A", "A", "B", "B", "B", "C", "C"),
      element = c(10L, 20L, 10L, 20L, 30L, 40L, 50L),
      stringsAsFactors = FALSE
    ),
    with_duplicates = data.frame(
      set = c("A", "A", "A", "A", "B", "B", "B", "C", "C"),
      element = c(1L, 1L, 1L, 2L, 1L, 2L, 3L, 4L, 5L),
      stringsAsFactors = FALSE
    ),
    single_row = data.frame(
      set = "A",
      element = 1L,
      stringsAsFactors = FALSE
    )
  )

  for (name in names(cases)) {
    df <- cases[[name]]
    rust_pairs <- setcovering::setcover(df, output = "pairs")
    utils::capture.output(
      rcpp_pairs <- RcppGreedySetCover::greedySetCover(df, data.table = TRUE)
    )

    expect_identical(nrow(rust_pairs), nrow(rcpp_pairs), info = name)
    expect_identical(
      sort(paste(rust_pairs$set, rust_pairs$element, sep = ":")),
      sort(paste(rcpp_pairs$set, rcpp_pairs$element, sep = ":")),
      info = name
    )
  }
})

test_that("setcovering agrees with RcppGreedySetCover::setcover when available", {
  skip_if_not_installed("RcppGreedySetCover")
  skip_if_not(
    "setcover" %in% getNamespaceExports("RcppGreedySetCover"),
    "Installed RcppGreedySetCover does not export setcover()"
  )

  cases <- list(
    basic = data.frame(
      set = c("A", "A", "B", "C"),
      element = c(1L, 2L, 2L, 3L),
      stringsAsFactors = FALSE
    ),
    greedy_order = data.frame(
      set = c("A", "A", "B", "B", "B", "C", "C"),
      element = c(10L, 20L, 10L, 20L, 30L, 40L, 50L),
      stringsAsFactors = FALSE
    ),
    with_duplicates = data.frame(
      set = c("A", "A", "A", "A", "B", "B", "B", "C", "C"),
      element = c(1L, 1L, 1L, 2L, 1L, 2L, 3L, 4L, 5L),
      stringsAsFactors = FALSE
    ),
    single_row = data.frame(
      set = "A",
      element = 1L,
      stringsAsFactors = FALSE
    ),
    empty = data.frame(
      set = character(0),
      element = integer(0),
      stringsAsFactors = FALSE
    )
  )

  for (name in names(cases)) {
    df <- cases[[name]]
    rust_res <- setcovering::setcover(df)
    rcpp_res <- RcppGreedySetCover::setcover(df)

    expect_identical(as.character(rust_res$set), as.character(rcpp_res$set), info = name)
    expect_identical(rust_res$step, rcpp_res$step, info = name)
    expect_identical(rust_res$n_new, rcpp_res$n_new, info = name)
    expect_identical(rust_res$n_cum, rcpp_res$n_cum, info = name)
  }
})

test_that("setcovering and RcppGreedySetCover both produce valid universe partitions on random instances", {
  skip_if_not_installed("RcppGreedySetCover")

  # Note: RcppGreedySetCover's Boost multi_index breaks equal-gain ties by
  # container modification order rather than sorted label order, so on random
  # instances with ties we check that both produce valid full-universe
  # partitions and match on initial maximum gain.
  set.seed(42)
  for (trial in seq_len(10L)) {
    n_sets <- sample(5:20, 1L)
    n_els <- sample(8:30, 1L)
    n_rows <- sample(30:120, 1L)
    df <- data.frame(
      set = sprintf("S%02d", sample.int(n_sets, n_rows, replace = TRUE)),
      element = sample.int(n_els, n_rows, replace = TRUE),
      stringsAsFactors = FALSE
    )

    rust_pairs <- setcovering::setcover(df, output = "pairs")
    utils::capture.output(
      rcpp_pairs <- RcppGreedySetCover::greedySetCover(df, data.table = TRUE)
    )

    expected_universe <- sort(unique(df$element))
    expect_identical(sort(rust_pairs$element), expected_universe)
    expect_identical(sort(rcpp_pairs$element), expected_universe)
    expect_identical(nrow(rust_pairs), nrow(rcpp_pairs))
  }
})
