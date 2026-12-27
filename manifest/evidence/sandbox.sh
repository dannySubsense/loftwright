#!/usr/bin/env bash
# Run reviewed upstream code without network access or access to the user's home.
set -u
source /workspace/batten-phase0/manifest/evidence/env.sh
name="$1"; workdir="$2"; shift 2
log="/workspace/batten-phase0/manifest/evidence/logs/$name.log"
mkdir -p /tmp/batten-phase0/home /tmp/batten-phase0/work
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
  --bind /tmp/batten-phase0 /tmp/batten-phase0 \
  --bind /workspace/batten-phase0/venvs /workspace/batten-phase0/venvs \
  --ro-bind /workspace/batten-phase0/upstream /workspace/batten-phase0/upstream \
  --clearenv \
  --setenv HOME /tmp/batten-phase0/home \
  --setenv PATH /tmp/batten-phase0/toolchain/wrappers:/workspace/batten-phase0/venvs/shipshape/bin:/tmp/batten-phase0/freecad/bin:/usr/local/bin:/usr/bin:/bin \
  --setenv CARGO_HOME /tmp/batten-phase0/cargo \
  --setenv CARGO_TARGET_DIR /tmp/batten-phase0/cargo-target \
  --setenv CARGO_NET_OFFLINE true \
  --setenv CARGO_TERM_COLOR never \
  --setenv PYTHONDONTWRITEBYTECODE 1 \
  --setenv MPLCONFIGDIR /tmp/batten-phase0/mpl \
  --setenv CXX /tmp/batten-phase0/toolchain/wrappers/c++   --setenv ZIG_GLOBAL_CACHE_DIR /tmp/batten-phase0/zig-cache   --setenv ZIG_LOCAL_CACHE_DIR /tmp/batten-phase0/zig-local   --setenv LANG C.UTF-8 \
  --chdir "$workdir" \
  "$@" >> "$log" 2>&1
rc=$?
{
 printf '\nfinished: %s\nexit_code: %s\n' "$(TZ=Asia/Singapore date '+%Y-%m-%d %H:%M:%S %z')" "$rc"
} >> "$log"
exit "$rc"
