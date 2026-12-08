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
```
