#!/usr/bin/env bash
EVIDENCE_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$EVIDENCE_DIR/env.sh"
S="$EVIDENCE_DIR/sandbox.sh"
W="$BATTEN_TMP/work/solar-proa"
P="$BATTEN_TMP/solar-bin:$BATTEN_TMP/toolchain/wrappers:$BATTEN_TMP/freecad/bin:/usr/local/bin:/usr/bin:/bin"
for stage in design step mass buoyancy gz validate-structure; do
  BATTEN_TIMEOUT=300 $S solar-proa-$stage $W env PATH=$P make $stage BOAT=rp2 CONFIGURATION=closehaul
  rc=$?
  echo "$stage exit $rc"
  if [ $rc -ne 0 ]; then
    case $stage in
      step) ;;
      *) exit $rc ;;
    esac
  fi
done
