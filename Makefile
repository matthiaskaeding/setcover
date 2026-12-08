.PHONY: venv ctest reqs pytest rtest rcheck rcran parity test pyinstall pyinstall-rel rsyn pydebug clean pylint \
	prep-bench bench bench_alot pytime rtime time help

# Defaults for benchmark parameters (override on command line)
N_SETS ?= 100000
N_ELEMENTS ?= 2000
N_ROWS ?= 10000000
SEED ?= 333

help:
	@echo "Common targets:"
	@echo "  make test            # Run Rust + Python tests"
	@echo "  make rtest           # Run r-setcover testthat suite"
	@echo "  make rcheck          # Stage tarball and run R CMD check on r-setcover"
	@echo "  make parity          # Verify identical results across Python, R Rust, and Rcpp"
	@echo "  make pyinstall       # Dev install Python extension"
	@echo "  make pyinstall-rel   # Release-mode dev install"
	@echo "  make pylint          # Format + lint Python"
	@echo "  make prep-bench      # Generate benchmark data (override N_* vars)"
	@echo "  make bench           # Prep data, time Python+R, clean up"
	@echo "  make bench_alot      # Run several benchmark scenarios"

venv:
	uv venv && source .venv/bin/activate

ctest:
	cargo test

# Run from py-setcover: --group resolves against the working directory, not
# against the -r path, so this fails from the repo root.
reqs:
	cd py-setcover && uv pip install -r pyproject.toml --all-extras --group dev

# --reinstall-package is load-bearing: uv keys its cached wheel on the package
# version, so without it a warm cache serves an extension built from stale
# Rust source and the suite tests the wrong binary. See AGENTS.md.
pytest:
	cd py-setcover && uv run --reinstall-package setcovering pytest

rtest:
	Rscript -e 'devtools::test("r-setcover")'

rcheck:
	bash scripts/check_r_setcover.sh

rcran:
	bash scripts/check_r_setcover.sh --out dist

parity:
	cd py-setcover && uv run --reinstall-package setcovering pytest -v ../tests/test_cross_backend_parity.py

test: ctest pytest

# maturin needs an explicit VIRTUAL_ENV, and the project venv lives under
# py-setcover/ (that is the one `uv run` provisions). The old `--uv` form ran
# from the repo root, where uv cannot resolve --group and there is no .venv.
VENV = $(CURDIR)/py-setcover/.venv

pyinstall:
	@echo "Installing in development mode"
	cd py-setcover && uv sync -q && VIRTUAL_ENV=$(VENV) uv tool run maturin develop -m Cargo.toml

pyinstall-rel:
	@echo "Installing in release mode"
	cd py-setcover && uv sync -q && VIRTUAL_ENV=$(VENV) uv tool run maturin develop --release -m Cargo.toml

rsyn:
	reposyn -i rcpp_greedy_set_cover/ -c

pydebug: pyinstall
	uv run python -c "import sys; print(sys.path)"
	uv run python -c "import setcovering; print('Success!')"

clean:
	rm -rf py-setcover/target/
	rm -rf .venv/lib/python*/site-packages/setcover*
	rm -rf .venv/lib/python*/site-packages/_setcover*
	rm -f scripts/benchmark/data.csv

# Keep in sync with RUFF_VERSION in .github/workflows/ci.yml. ruff changes its
# default rule set between minor releases, so an unpinned ruff lints
# differently here than in CI.
RUFF ?= ruff@0.16.0

pylint:
	uv tool run $(RUFF) format py-setcover tests
	uv tool run $(RUFF) check --fix py-setcover tests

prep-bench:
	@echo "Creating simulation data with:"
	@echo "  Number of sets: $(N_SETS)"
	@echo "  Number of elements: $(N_ELEMENTS)"
	@echo "  Number of rows: $(N_ROWS)"
	@echo "  Seed: $(SEED)"
	uv run scripts/benchmark/make_data.py --n-sets $(N_SETS) --n-elements $(N_ELEMENTS) --n-rows $(N_ROWS) --seed $(SEED) --output scripts/benchmark/data.csv

bench:
	@$(MAKE) prep-bench N_SETS=$(N_SETS) N_ELEMENTS=$(N_ELEMENTS) N_ROWS=$(N_ROWS) SEED=$(SEED)
	@$(MAKE) pytime
	@$(MAKE) rtime
	@echo "Deleting simulation data"
	rm -f scripts/benchmark/data.csv

bench_alot:
	@$(MAKE) bench N_SETS=150000 N_ELEMENTS=2000 N_ROWS=12000000 SEED=111
	@$(MAKE) bench N_SETS=40000 N_ELEMENTS=8000 N_ROWS=9000000 SEED=222
	@$(MAKE) bench N_SETS=80000 N_ELEMENTS=4000 N_ROWS=10000000 SEED=333

# Separate processes so neither mode benefits from the other's warm cache.
pytime: pyinstall-rel
	uv run scripts/benchmark/time_py.py --data-csv scripts/benchmark/data.csv --mode pairs
	uv run scripts/benchmark/time_py.py --data-csv scripts/benchmark/data.csv --mode picks

# greedySetCover() is the published baseline -- the only function CRAN 0.1.0
# exports. Install that release to reproduce the documented numbers:
#   install.packages("RcppGreedySetCover")
rtime:
	Rscript scripts/benchmark/time_r.r scripts/benchmark/data.csv pairs

time: pytime rtime

