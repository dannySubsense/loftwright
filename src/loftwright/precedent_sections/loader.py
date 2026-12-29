"""Load the committed precedent-section dataset."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "data" / "precedent_sections" / "sections.json"


@dataclass(frozen=True)
class PrecedentSectionHull:
    hull_id: str
    name: str
    family: str
    role: str
    license: str
    source: str
    geometry_method: str
    lwl_m: float
    bwl_m: float
    tc_m: float
    stations: list[dict[str, Any]]
    notes: str
    cm: float | None = None
    cp: float | None = None
    dl_ratio: float | None = None
    bwl_over_tc: float | None = None


def load_precedent_sections(path: str | Path | None = None) -> list[PrecedentSectionHull]:
    data_path = Path(path) if path is not None else DEFAULT_PATH
    payload = json.loads(data_path.read_text(encoding="utf-8"))
    hulls: list[PrecedentSectionHull] = []
    for raw in payload["hulls"]:
        hulls.append(
            PrecedentSectionHull(
                hull_id=raw["hull_id"],
                name=raw["name"],
                family=raw["family"],
                role=raw["role"],
                license=raw["license"],
                source=raw["source"],
                geometry_method=raw["geometry_method"],
                lwl_m=float(raw["lwl_m"]),
                bwl_m=float(raw["bwl_m"]),
                tc_m=float(raw["tc_m"]),
                stations=raw["stations"],
                notes=raw.get("notes", ""),
                cm=None if raw.get("cm") is None else float(raw["cm"]),
                cp=None if raw.get("cp") is None else float(raw["cp"]),
                dl_ratio=None if raw.get("dl_ratio") is None else float(raw["dl_ratio"]),
                bwl_over_tc=float(raw["bwl_m"]) / float(raw["tc_m"]),
            )
        )
    return hulls
