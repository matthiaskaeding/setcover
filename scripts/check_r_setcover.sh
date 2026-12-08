#!/usr/bin/env bash
set -euo pipefail

# Build a CRAN-compliant, offline-vendored source tarball for r-setcover
# (bundling crates/setcover-core and vendoring all Rust crates into
# src/rust/vendor.tar.xz) and run R CMD check --as-cran.
#
# Usage:
#   bash scripts/check_r_setcover.sh              # vendor, build, and check
#   bash scripts/check_r_setcover.sh --out dist   # also copy tarball to dist/
#   bash scripts/check_r_setcover.sh --build-only --out dist

OUT_DIR=""
RUN_CHECK=1
while [[ $# -gt 0 ]]; do
  case "$1" in
    --out)
      OUT_DIR="$2"
      shift 2
      ;;
    --build-only)
      RUN_CHECK=0
      shift
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAGING="$(mktemp -d)"
trap 'rm -rf "$STAGING"' EXIT

mkdir -p "$STAGING/setcovering"
rsync -a \
  --exclude 'src/rust/target' \
  --exclude 'src/rust/vendor' \
  --exclude 'src/rust/vendor.tar.xz' \
  --exclude 'src/rust/vendor-config.toml' \
  --exclude 'src/rust/Cargo.lock' \
  --exclude 'src/.cargo' \
  --exclude 'src/*.o' \
  --exclude 'src/*.so' \
  --exclude 'src/*.dll' \
  --exclude '.DS_Store' \
  "$REPO_ROOT/r-setcover/" "$STAGING/setcovering/"

# Bundle the shared Rust core inside the package so the tarball is self-contained.
mkdir -p "$STAGING/setcovering/src/rust/setcover-core"
rsync -a \
  --exclude 'target' \
  --exclude '.DS_Store' \
  "$REPO_ROOT/crates/setcover-core/" "$STAGING/setcovering/src/rust/setcover-core/"

sed -i.bak 's|path = "../../../crates/setcover-core"|path = "./setcover-core"|' \
  "$STAGING/setcovering/src/rust/Cargo.toml"
rm -f "$STAGING/setcovering/src/rust/Cargo.toml.bak"

# Vendor all Rust dependencies for offline CRAN builds.
RUST_DIR="$STAGING/setcovering/src/rust"
cargo vendor --manifest-path "$RUST_DIR/Cargo.toml" "$RUST_DIR/vendor" >/dev/null

cat > "$RUST_DIR/vendor-config.toml" <<'EOF'
[source.crates-io]
replace-with = "vendored-sources"

[source.vendored-sources]
directory = "rust/vendor"
EOF

# Generate inst/AUTHORS from cargo metadata (CRAN requirement for vendored crates).
mkdir -p "$STAGING/setcovering/inst"
python3 - "$RUST_DIR/Cargo.toml" "$STAGING/setcovering/inst/AUTHORS" <<'PY'
import json
import subprocess
import sys

manifest, out_path = sys.argv[1], sys.argv[2]
meta = json.loads(
    subprocess.check_output(
        ["cargo", "metadata", "--manifest-path", manifest, "--format-version", "1"],
        text=True,
    )
)

lines = [
    "Authors of the setcovering R package:",
    "  Matthias Kaeding <kaedingmatthias@gmail.com>",
    "",
    "Vendored Rust crate dependencies (in src/rust/vendor.tar.xz):",
    "",
]
pkgs = sorted(meta["packages"], key=lambda p: (p["name"], p["version"]))
for pkg in pkgs:
    if pkg["name"] in ("setcovering", "setcover-core"):
        continue
    authors = ", ".join(pkg.get("authors") or []) or "see crate repository"
    lic = pkg.get("license") or "see crate LICENSE"
    lines.append(f"- {pkg['name']} {pkg['version']} ({lic}): {authors}")

with open(out_path, "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
PY

# Compress vendor directory and remove the uncompressed copy before R CMD build.
tar -C "$RUST_DIR" -cJf "$RUST_DIR/vendor.tar.xz" vendor
rm -rf "$RUST_DIR/vendor"

cd "$STAGING"
R CMD build --no-manual setcovering
TARBALL="$(ls setcovering_*.tar.gz)"
ls -lh "$TARBALL"

if [[ -n "$OUT_DIR" ]]; then
  mkdir -p "$REPO_ROOT/$OUT_DIR"
  cp "$TARBALL" "$REPO_ROOT/$OUT_DIR/"
  echo "Copied $TARBALL to $REPO_ROOT/$OUT_DIR/$TARBALL"
fi

if [[ "$RUN_CHECK" -eq 1 ]]; then
  # Skip CRAN incoming web check in offline/CI environments while keeping all
  # local --as-cran checks active (override with _R_CHECK_CRAN_INCOMING_=true).
  _R_CHECK_CRAN_INCOMING_="${_R_CHECK_CRAN_INCOMING_:-false}" \
    R CMD check --no-manual --as-cran "$TARBALL"
fi
