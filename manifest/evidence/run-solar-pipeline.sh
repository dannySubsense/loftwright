#!/usr/bin/env bash
S=/workspace/batten-phase0/manifest/evidence/sandbox.sh
W=/tmp/batten-phase0/work/solar-proa
P=/tmp/batten-phase0/solar-bin:/tmp/batten-phase0/toolchain/wrappers:/tmp/batten-phase0/freecad/bin:/usr/local/bin:/usr/bin:/bin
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
