#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NAVAL_VENV="${LOFTWRIGHT_NAVAL_VENV:-$ROOT/.venv-naval}"
CACHE="${LOFTWRIGHT_BENCH_CACHE:-$ROOT/.cache}"
export UV_CACHE_DIR="$CACHE/uv"
export CARGO_HOME="$CACHE/cargo"
export CARGO_TARGET_DIR="$CACHE/cargo-target"
export ZIG_GLOBAL_CACHE_DIR="$CACHE/zig"
uv pip install --python "$NAVAL_VENV/bin/python" ziglang
mkdir -p "$NAVAL_VENV/compiler"
cat > "$NAVAL_VENV/compiler/c++" <<EOF
#!/usr/bin/env bash
exec "$NAVAL_VENV/bin/python" "$ROOT/runners/zig_cxx.py" "\$@"
EOF
chmod +x "$NAVAL_VENV/compiler/c++"
export CXX="$NAVAL_VENV/compiler/c++"
cd "$ROOT/external/navaltoolbox-lib/python"
"$NAVAL_VENV/bin/maturin" build --release --locked -o "$ROOT/external/wheels" -i "$NAVAL_VENV/bin/python"
uv pip install --python "$NAVAL_VENV/bin/python" "$ROOT"/external/wheels/navaltoolbox-*.whl
