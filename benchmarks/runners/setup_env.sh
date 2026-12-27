#!/usr/bin/env bash
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export UV_CACHE_DIR=/tmp/batten-bench-cache/uv
export CARGO_HOME=/tmp/batten-bench-cache/cargo
export CARGO_TARGET_DIR=/tmp/batten-bench-cache/cargo-target
uv venv --python /usr/bin/python3 "$ROOT/.venv-bench"
uv venv --python /usr/bin/python3 /tmp/batten-bench-venv
uv pip install --python "$ROOT/.venv-bench/bin/python" numpy scipy trimesh pydantic jsonschema pytest sympy networkx matplotlib
uv pip install --python /tmp/batten-bench-venv/bin/python numpy plotly maturin
