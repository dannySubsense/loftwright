#!/usr/bin/env python3
"""Write the fairness baseline JSON for the current reference hull."""

from __future__ import annotations

import json
from pathlib import Path

from loftwright.fairing.baseline import measure_hull_fairness

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "fairness" / "baseline_main_5e980f4.json"


def main() -> None:
    payload = measure_hull_fairness()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(OUT)
    print(json.dumps(payload["summary"], indent=2))


if __name__ == "__main__":
    main()
