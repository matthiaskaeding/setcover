#!/usr/bin/env bash
set -euo pipefail

# Stage r-setcover with crates/setcover-core bundled inside src/rust/ so that
# R CMD build and R CMD check run in a self-contained source tarball (matching
# how a CRAN tarball is built, without duplicating setcover-core in git).
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAGING="$(mktemp -d)"
trap 'rm -rf "$STAGING"' EXIT

mkdir -p "$STAGING/setcovering"
rsync -a \
  --exclude 'src/rust/target' \
  --exclude 'src/rust/Cargo.lock' \
  --exclude 'src/*.o' \
  --exclude 'src/*.so' \
  --exclude 'src/*.dll' \
  --exclude '.DS_Store' \
  "$REPO_ROOT/r-setcover/" "$STAGING/setcovering/"

mkdir -p "$STAGING/setcovering/src/rust/setcover-core"
rsync -a \
  --exclude 'target' \
  --exclude '.DS_Store' \
  "$REPO_ROOT/crates/setcover-core/" "$STAGING/setcovering/src/rust/setcover-core/"

sed -i.bak 's|path = "../../../crates/setcover-core"|path = "./setcover-core"|' \
  "$STAGING/setcovering/src/rust/Cargo.toml"
rm -f "$STAGING/setcovering/src/rust/Cargo.toml.bak"

cd "$STAGING"
R CMD build --no-manual setcovering
TARBALL="$(ls setcovering_*.tar.gz)"
R CMD check --no-manual "$TARBALL"
