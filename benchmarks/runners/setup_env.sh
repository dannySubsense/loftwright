#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
BENCH_VENV="${LOFTWRIGHT_BENCH_VENV:-$ROOT/.venv-bench}"
NAVAL_VENV="${LOFTWRIGHT_NAVAL_VENV:-$ROOT/.venv-naval}"
CACHE="${LOFTWRIGHT_BENCH_CACHE:-$ROOT/.cache}"
export UV_CACHE_DIR="$CACHE/uv"
export CARGO_HOME="$CACHE/cargo"
export CARGO_TARGET_DIR="$CACHE/cargo-target"
uv venv --python /usr/bin/python3 "$BENCH_VENV"
uv venv --python /usr/bin/python3 "$NAVAL_VENV"
uv pip install --python "$BENCH_VENV/bin/python" numpy scipy trimesh pydantic jsonschema pytest sympy networkx matplotlib
uv pip install --python "$NAVAL_VENV/bin/python" numpy plotly maturin
