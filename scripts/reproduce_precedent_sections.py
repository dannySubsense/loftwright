#!/usr/bin/env python3
"""Reproduce data/precedent_sections/sections.json from the CC0 DSYHS IGES files.

    PYTHONPATH=src python scripts/extract_dsyhs_sections.py \\
        --iges-dir /path/to/IGS --out /tmp/dsyhs_sections.json
    PYTHONPATH=src python scripts/build_precedent_sections.py \\
        --dsyhs-json /tmp/dsyhs_sections.json --out /tmp/sections.json
    cmp data/precedent_sections/sections.json /tmp/sections.json
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--iges-dir", required=True)
    parser.add_argument("--work", default="/tmp/loftwright-precedent-repro")
    args = parser.parse_args()
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    extracted = work / "dsyhs_sections.json"
    rebuilt = work / "sections.json"
    env = dict(**{k: v for k, v in __import__("os").environ.items()})
    env["PYTHONPATH"] = str(ROOT / "src")
    subprocess.check_call(
        [sys.executable, str(ROOT / "scripts" / "extract_dsyhs_sections.py"), "--iges-dir", args.iges_dir, "--out", str(extracted)],
        env=env,
    )
    subprocess.check_call(
        [sys.executable, str(ROOT / "scripts" / "build_precedent_sections.py"), "--dsyhs-json", str(extracted), "--out", str(rebuilt)],
        env=env,
    )
    committed = (ROOT / "data" / "precedent_sections" / "sections.json").read_bytes()
    if rebuilt.read_bytes() != committed:
        raise SystemExit("rebuilt sections.json does not match the committed dataset")
    print(f"reproduced {ROOT / 'data' / 'precedent_sections' / 'sections.json'}")


if __name__ == "__main__":
    main()
