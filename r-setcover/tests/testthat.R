library(testthat)
library(setcovering)

data.table::setDTthreads(2L)

test_check("setcovering")
