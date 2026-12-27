#!/usr/bin/env bash
# Run reviewed upstream code without network access or access to the user's home.
set -u
EVIDENCE_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$EVIDENCE_DIR/env.sh"
name="$1"; workdir="$2"; shift 2
log="$EVIDENCE_DIR/logs/$name.log"
mkdir -p "$BATTEN_TMP/home" "$BATTEN_TMP/work"
{
  printf 'workdir: %s\ncommand:' "$workdir"
  printf ' %q' "$@"
  printf '\nstarted: %s\n' "$(TZ=Asia/Singapore date '+%Y-%m-%d %H:%M:%S %z')"
} > "$log"
timeout "${BATTEN_TIMEOUT:-900}" bwrap \
  --unshare-all --die-with-parent --new-session \
  --ro-bind /usr /usr \
  --ro-bind /bin /bin \
  --ro-bind /sbin /sbin \
  --ro-bind /lib /lib \
  --ro-bind-try /lib64 /lib64 \
  --ro-bind /etc /etc \
  --ro-bind-try /home/box/.local /home/box/.local \
  --proc /proc --dev /dev --tmpfs /tmp \
  --bind "$BATTEN_TMP" "$BATTEN_TMP" \
  --bind "$LOFTWRIGHT_VENV_DIR" "$LOFTWRIGHT_VENV_DIR" \
  --ro-bind "$LOFTWRIGHT_UPSTREAM_DIR" "$LOFTWRIGHT_UPSTREAM_DIR" \
  --clearenv \
  --setenv HOME "$BATTEN_TMP/home" \
  --setenv PATH "$BATTEN_TMP/toolchain/wrappers:$LOFTWRIGHT_VENV_DIR/shipshape/bin:$BATTEN_TMP/freecad/bin:/usr/local/bin:/usr/bin:/bin" \
  --setenv CARGO_HOME "$CARGO_HOME" \
  --setenv CARGO_TARGET_DIR "$CARGO_TARGET_DIR" \
  --setenv CARGO_NET_OFFLINE true \
  --setenv CARGO_TERM_COLOR never \
  --setenv PYTHONDONTWRITEBYTECODE 1 \
  --setenv MPLCONFIGDIR "$MPLCONFIGDIR" \
  --setenv CXX "$BATTEN_TMP/toolchain/wrappers/c++"   --setenv ZIG_GLOBAL_CACHE_DIR "$BATTEN_TMP/zig-cache"   --setenv ZIG_LOCAL_CACHE_DIR "$BATTEN_TMP/zig-local"   --setenv LANG C.UTF-8 \
  --chdir "$workdir" \
  "$@" >> "$log" 2>&1
rc=$?
{
 printf '\nfinished: %s\nexit_code: %s\n' "$(TZ=Asia/Singapore date '+%Y-%m-%d %H:%M:%S %z')" "$rc"
} >> "$log"
exit "$rc"
