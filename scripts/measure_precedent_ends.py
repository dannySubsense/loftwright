#!/usr/bin/env python3
"""Measure bow and stern descriptors from DSYHS IGES and HAER offsets.

    PYTHONPATH=src python scripts/measure_precedent_ends.py --iges-dir /path/to/IGS
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from loftwright.precedent_sections.ends import (
    measure_dsyhs_ends,
    measure_kathleen_ends,
    measure_pirate_ends,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "precedent_sections" / "ends.json"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--iges-dir", required=True)
    parser.add_argument("--out", default=str(OUT))
    args = parser.parse_args()
    iges_dir = Path(args.iges_dir)
    hulls = []
    for sysser in (1, 25, 32, 44, 46, 47, 48, 50):
        hulls.append(measure_dsyhs_ends(iges_dir / f"SYSSER{sysser:02d}_surface.igs", sysser))
        print(f"measured sysser {sysser}", flush=True)
    hulls.append(measure_pirate_ends(ROOT / "data/precedent_sections/offsets/pirate_wa187.json"))
    hulls.append(measure_kathleen_ends(ROOT / "data/precedent_sections/offsets/kathleen_ca2299.json"))
    payload = {
        "schema_version": "1.0",
        "notes": (
            "Bow and stern descriptors. DSYHS values are measured on the CC0 IGES "
            "surfaces and scaled uniformly to 10 m LWL. HAER values use the "
            "transcribed offset tables. Null means the source cannot support the quantity."
        ),
        "hulls": hulls,
    }
    Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print("wrote", args.out)


if __name__ == "__main__":
    main()
