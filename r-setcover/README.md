# setcovering (R)

R bindings for the high-performance Rust greedy set cover solver in
`setcover-core`.

## Usage

```r
library(setcovering)

df <- data.frame(
  set = c("A", "A", "B", "B", "B", "C", "C"),
  element = c(10L, 20L, 10L, 20L, 30L, 40L, 50L)
)

# Chosen sets in greedy selection order with marginal gains
setcover(df)
#       set  step n_new n_cum
#    <char> <int> <int> <int>
# 1:      B     1     3     3
# 2:      C     2     2     5

# Expanded universe partition (one row per element)
setcover(df, output = "pairs")

# Named list input
setcover(list(A = c(1L, 2L), B = 2L, C = 3L))

# Weighted set cover (Chvátal's heuristic: minimize weight / n_new)
wdf <- data.frame(
  set = c("A", "A", "A", "B", "B", "C"),
  element = c(1L, 2L, 3L, 1L, 2L, 3L),
  cost = c(10, 10, 10, 2, 2, 2)
)
setcover(wdf, weight_col = "cost")
#       set  step n_new n_cum weight weight_cum
#    <char> <int> <int> <int>  <num>      <num>
# 1:      B     1     2     2      2          2
# 2:      C     2     1     3      2          4

setcover(list(A = 1:3, B = 1:2, C = 3L), weights = c(A = 10, B = 2, C = 2))
```
