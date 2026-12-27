# Resolve the repository from this file so the scripts run on any machine.
EVIDENCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MANIFEST_DIR="$(dirname "$EVIDENCE_DIR")"
REPO_ROOT="$(dirname "$MANIFEST_DIR")"
export LOFTWRIGHT_ROOT="${LOFTWRIGHT_ROOT:-$REPO_ROOT}"
export LOFTWRIGHT_UPSTREAM_DIR="${LOFTWRIGHT_UPSTREAM_DIR:-$LOFTWRIGHT_ROOT/upstream}"
export LOFTWRIGHT_VENV_DIR="${LOFTWRIGHT_VENV_DIR:-$LOFTWRIGHT_ROOT/venvs}"
export BATTEN_TMP="${BATTEN_TMP:-/tmp/batten-phase0}"
export CARGO_HOME="${CARGO_HOME:-$BATTEN_TMP/cargo}"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$BATTEN_TMP/cargo-target}"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$BATTEN_TMP/uv-cache}"
export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$BATTEN_TMP/uv-python}"
export PIP_CACHE_DIR="${PIP_CACHE_DIR:-$BATTEN_TMP/pip-cache}"
export PIP_NO_CACHE_DIR=1
export PYTHONDONTWRITEBYTECODE=1
export MPLCONFIGDIR="${MPLCONFIGDIR:-$BATTEN_TMP/mpl}"
export CARGO_TERM_COLOR=never
mkdir -p "$BATTEN_TMP" "$LOFTWRIGHT_VENV_DIR" "$EVIDENCE_DIR/logs"
