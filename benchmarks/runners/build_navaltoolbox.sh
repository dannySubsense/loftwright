#!/usr/bin/env bash
set -euo pipefail
ROOT=/workspace/batten-phase0/benchmarks
export UV_CACHE_DIR=/tmp/batten-bench-cache/uv
export CARGO_HOME=/tmp/batten-bench-cache/cargo
export CARGO_TARGET_DIR=/tmp/batten-bench-cache/cargo-target
export ZIG_GLOBAL_CACHE_DIR=/tmp/batten-bench-cache/zig
uv pip install --python /tmp/batten-bench-venv/bin/python ziglang
mkdir -p /tmp/batten-bench-venv/compiler
cat > /tmp/batten-bench-venv/compiler/c++ <<'EOF'
#!/usr/bin/env bash
exec /tmp/batten-bench-venv/bin/python /workspace/batten-phase0/benchmarks/runners/zig_cxx.py "$@"
EOF
chmod +x /tmp/batten-bench-venv/compiler/c++
export CXX=/tmp/batten-bench-venv/compiler/c++
cd "$ROOT/external/navaltoolbox-lib/python"
/tmp/batten-bench-venv/bin/maturin build --release --locked -o "$ROOT/external/wheels" -i /tmp/batten-bench-venv/bin/python
uv pip install --python /tmp/batten-bench-venv/bin/python "$ROOT"/external/wheels/navaltoolbox-*.whl
