## R CMD check results

0 errors | 0 warnings | 1 note

* This is a new release.

## Notes for CRAN reviewers

* `setcovering` is a Rust-backed greedy set cover package built on the shared
  `setcover-core` crate (also powering the `setcovering` Python package on PyPI).
  It supersedes the older C++ `RcppGreedySetCover` package with a ~5x faster
  Rust solver and a new API returning greedy selection order with marginal
  gains (`step`, `n_new`, `n_cum`) as well as `output = "pairs"`.
* All Rust crate dependencies are vendored in `src/rust/vendor.tar.xz` and
  built completely offline with `-j 2` inside a package-local `CARGO_HOME`.
* Authors and licenses of all vendored Rust crates are documented in
  `inst/AUTHORS`.
