#!/usr/bin/env python3
"""Build data/precedent_sections/sections.json from DSYHS extracts and HAER offsets.

DSYHS IGES files are CC0 and are not committed. Pass a previously extracted
station JSON from scripts/extract_dsyhs_sections.py:

    PYTHONPATH=src python scripts/build_precedent_sections.py \\
        --dsyhs-json /tmp/precedent-src/dsyhs_sections.json
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OFFSET_DIR = ROOT / "data" / "precedent_sections" / "offsets"
OUT_PATH = ROOT / "data" / "precedent_sections" / "sections.json"
FT = 0.3048
N_SAMPLES = 49

DSYHS_META = {
    1: {
        "hull_id": "dsyhs-sysser-01",
        "name": "DSYHS Sysser 01, Series 1 parent",
        "family": "ior_cruiser_racer",
        "role": "family_example",
        "designer": "Frans Maas",
        "year": 1973,
        "parent": "Standfast 43",
        "cm": 0.646,
        "cp": 0.564,
        "dl": 262.3,
        "notes": "IOR-era moderate-displacement cruiser-racer parent. Not the 39 ft performance-cruiser target.",
    },
    25: {
        "hull_id": "dsyhs-sysser-25",
        "name": "DSYHS Sysser 25, Series 2/3 parent",
        "family": "light_modern_cruiser_racer",
        "role": "lighter_bound_relative",
        "designer": "Van de Stadt / Cees van Tongeren",
        "year": 1978,
        "parent": "Series 2/3 parent",
        "cm": 0.727,
        "cp": 0.548,
        "dl": 132.1,
        "notes": "Light modern cruiser-racer. Geometry relative for the J/121 / JPK 1180 lighter bound; published lines of those boats are not in this dataset.",
    },
    32: {
        "hull_id": "dsyhs-sysser-32",
        "name": "DSYHS Sysser 32, Series 3 shallow canoe body",
        "family": "shallow_firm_bilge",
        "role": "extreme_bound",
        "designer": "Delft Systematic Yacht Hull Series",
        "year": None,
        "parent": "Series 3 shallow variant",
        "cm": 0.751,
        "cp": 0.549,
        "dl": 67.8,
        "notes": "Extreme shallow, high BWL/Tc canoe body. Included to show the firm-bilge end of the Delft range, not as a 39 ft cruiser.",
    },
    44: {
        "hull_id": "dsyhs-sysser-44",
        "name": "DSYHS Sysser 44, Series 4 parent",
        "family": "ims_cruiser_racer",
        "role": "family_example",
        "designer": "Sparkman & Stephens / Jim Teeters",
        "year": 1988,
        "parent": "Series 4 parent",
        "cm": 0.712,
        "cp": 0.554,
        "dl": 231.0,
        "notes": "IMS cruiser-racer parent, heavier than the mid-class 39 ft target.",
    },
    46: {
        "hull_id": "dsyhs-sysser-46",
        "name": "DSYHS Sysser 46, Series 4 performance-cruiser relative",
        "family": "modern_performance_cruiser",
        "role": "target_relative",
        "designer": "Delft Systematic Yacht Hull Series, Series 4",
        "year": 1988,
        "parent": "Series 4 variant of the S&S IMS parent",
        "cm": 0.712,
        "cp": 0.553,
        "dl": 183.5,
        "notes": "Closest openly licensed section geometry to the mid-class target: D/L 183.5, Cp 0.553. Not an Arcona, X-Yachts, or Solaris hull.",
    },
    47: {
        "hull_id": "dsyhs-sysser-47",
        "name": "DSYHS Sysser 47, Series 4 performance-cruiser relative",
        "family": "modern_performance_cruiser",
        "role": "target_relative",
        "designer": "Delft Systematic Yacht Hull Series, Series 4",
        "year": 1988,
        "parent": "Series 4 variant of the S&S IMS parent",
        "cm": 0.749,
        "cp": 0.548,
        "dl": 174.1,
        "notes": "Series 4 variant inside the target D/L band, with a firmer midship coefficient than Sysser 46.",
    },
    48: {
        "hull_id": "dsyhs-sysser-48",
        "name": "DSYHS Sysser 48, Series 4 performance-cruiser relative",
        "family": "modern_performance_cruiser",
        "role": "target_relative",
        "designer": "Delft Systematic Yacht Hull Series, Series 4",
        "year": 1988,
        "parent": "Series 4 variant of the S&S IMS parent",
        "cm": 0.725,
        "cp": 0.557,
        "dl": 178.8,
        "notes": "Series 4 variant inside the target D/L and Cp band.",
    },
    50: {
        "hull_id": "dsyhs-sysser-50",
        "name": "DSYHS Sysser 50, Series 4 firm-bilge variant",
        "family": "firm_bilge_performance",
        "role": "family_example",
        "designer": "Delft Systematic Yacht Hull Series, Series 4",
        "year": 1988,
        "parent": "Series 4 flat-bottom variant",
        "cm": 0.777,
        "cp": 0.539,
        "dl": 169.7,
        "notes": "D/L sits in the target band, but Cm 0.777 and a flatter floor mark a firmer, more race-oriented section than the mid-class cruiser target.",
    },
}


def parse_fie(text: str | None) -> float | None:
    """Parse feet-inches-eighths. A trailing + means plus one-sixteenth inch."""
    if text is None:
        return None
    raw = str(text).strip()
    if not raw:
        return None
    plus = raw.endswith("+")
    raw = raw[:-1] if plus else raw
    parts = raw.split("-")
    if len(parts) != 3:
        raise ValueError(f"bad feet-inches-eighths value: {text}")
    feet, inches, eighths = (float(p) for p in parts)
    value = feet + inches / 12.0 + eighths / 96.0
    if plus:
        value += 0.5 / 96.0
    return value


def _avg_pair(pair: list[str | None] | None) -> float | None:
    if not pair:
        return None
    vals = [parse_fie(v) for v in pair]
    finite = [v for v in vals if v is not None]
    if not finite:
        return None
    return float(sum(finite) / len(finite))


def _catmull_rom(y: np.ndarray, z: np.ndarray, n_per_span: int = 8) -> tuple[np.ndarray, np.ndarray]:
    """Fair a sparse offset polyline without pulling the tabulated points off the curve."""
    if len(y) < 4:
        return y, z
    ys = [float(y[0])]
    zs = [float(z[0])]
    for i in range(len(y) - 1):
        p0 = max(i - 1, 0)
        p1 = i
        p2 = i + 1
        p3 = min(i + 2, len(y) - 1)
        for k in range(1, n_per_span + 1):
            t = k / n_per_span
            t2 = t * t
            t3 = t2 * t
            ys.append(
                0.5
                * (
                    (2 * y[p1])
                    + (-y[p0] + y[p2]) * t
                    + (2 * y[p0] - 5 * y[p1] + 4 * y[p2] - y[p3]) * t2
                    + (-y[p0] + 3 * y[p1] - 3 * y[p2] + y[p3]) * t3
                )
            )
            zs.append(
                0.5
                * (
                    (2 * z[p1])
                    + (-z[p0] + z[p2]) * t
                    + (2 * z[p0] - 5 * z[p1] + 4 * z[p2] - z[p3]) * t2
                    + (-z[p0] + 3 * z[p1] - 3 * z[p2] + z[p3]) * t3
                )
            )
    yy = np.maximum(np.asarray(ys, dtype=float), 0.0)
    return yy, np.asarray(zs, dtype=float)


def _resample(y: np.ndarray, z: np.ndarray, n: int = N_SAMPLES) -> tuple[list[float], list[float]]:
    ds = np.hypot(np.diff(y), np.diff(z))
    s = np.concatenate([[0.0], np.cumsum(ds)])
    if float(s[-1]) <= 1e-12:
        return [float(y[0])] * n, [float(z[0])] * n
    targets = np.linspace(0.0, float(s[-1]), n)
    return (
        [round(float(v), 5) for v in np.interp(targets, s, y)],
        [round(float(v), 5) for v in np.interp(targets, s, z)],
    )


def _station_payload(station: int, y: np.ndarray, z: np.ndarray, bwl: float, tc: float) -> dict:
    yr, zr = _resample(y, z)
    half = 0.5 * bwl
    return {
        "station": station,
        "x_over_lwl": station / 10.0,
        "half_breadth_m": yr,
        "z_m": zr,
        "y_over_bwl": [round(v / bwl, 5) for v in yr],
        "z_over_tc": [round(v / tc, 5) for v in zr],
        "y_over_half_bwl": [round(v / half, 5) for v in yr],
    }


def _measure_bwl_tc(stations_yz: list[tuple[np.ndarray, np.ndarray]]) -> tuple[float, float]:
    max_half = 0.0
    tc = 0.0
    for y, z in stations_yz:
        tc = max(tc, float(-np.min(z)))
        for i in range(len(z) - 1):
            if (z[i] - 0.0) * (z[i + 1] - 0.0) <= 0.0 and abs(z[i + 1] - z[i]) > 1e-12:
                t = (0.0 - z[i]) / (z[i + 1] - z[i])
                max_half = max(max_half, float(y[i] + t * (y[i + 1] - y[i])))
    return 2.0 * max_half, tc


def _max_area_cm(stations_yz: list[tuple[np.ndarray, np.ndarray]], bwl: float, tc: float) -> float:
    from loftwright.precedent_sections.descriptors import max_area_cm

    stations = [
        {"half_breadth_m": y.tolist(), "z_m": z.tolist()}
        for y, z in stations_yz
    ]
    return max_area_cm(stations, bwl, tc)


def build_dsyhs(dsyhs_json: Path) -> list[dict]:
    payload = json.loads(dsyhs_json.read_text(encoding="utf-8"))
    hulls = []
    for raw in payload["hulls"]:
        sysser = int(raw["sysser"])
        meta = DSYHS_META[sysser]
        stations_yz = []
        for st in raw["stations"]:
            stations_yz.append(
                (np.asarray(st["half_breadth_m"], dtype=float), np.asarray(st["z_m"], dtype=float))
            )
        bwl, tc = _measure_bwl_tc(stations_yz)
        stations = [
            _station_payload(i, y, z, bwl, tc) for i, (y, z) in enumerate(stations_yz)
        ]
        hulls.append(
            {
                "hull_id": meta["hull_id"],
                "name": meta["name"],
                "family": meta["family"],
                "role": meta["role"],
                "license": "CC0-1.0",
                "source": "Delft Systematic Yacht Hull Series IGES geometries, 4TU.ResearchData DOI 10.4121/21501330; hydrostatics DOI 10.4121/21501375",
                "source_url": "https://doi.org/10.4121/21501330",
                "geometry_method": "Clean-room IGES NURBS evaluation and plane-station intersection, scaled to 10 m LWL",
                "designer": meta["designer"],
                "year": meta["year"],
                "lwl_m": 10.0,
                "bwl_m": round(bwl, 4),
                "tc_m": round(tc, 4),
                "bwl_over_tc": round(bwl / tc, 3),
                "cm": meta["cm"],
                "cm_measured": round(_max_area_cm(stations_yz, bwl, tc), 3),
                "cp": meta["cp"],
                "dl_ratio": meta["dl"],
                "stations": stations,
                "notes": meta["notes"],
                "hydrostatics_url": "https://doi.org/10.4121/21501375",
            }
        )
    return hulls


def _kathleen_native_polyline(st: dict, fwl_ft: float) -> tuple[np.ndarray, np.ndarray]:
    rabbet_h = _avg_pair(st["rabbet_h"])
    sheer_h = _avg_pair(st["sheer_h"])
    half_siding = _avg_pair(st.get("half_siding"))
    sheer_y = _avg_pair(st["sheer_y"])
    if sheer_h is None or sheer_y is None:
        raise ValueError(f"Kathleen station {st['native']} is missing sheer")
    # A blank rabbet is a real sheet cell, not a missing transcription.
    # HAER note 6 places native station 10 at the horn-timber/FWL
    # intersection, so that station starts at the FWL on the centreline.
    if rabbet_h is None:
        start_y = 0.0 if half_siding is None else half_siding
        start_h = fwl_ft
    else:
        start_y = 0.0 if half_siding is None else half_siding
        start_h = rabbet_h
    pts = [(start_y, start_h)]
    for inches in (10, 16, 22, 28, 34, 40, 46, 52):
        y = _avg_pair(st["wl_in"][str(inches)])
        h = inches / 12.0
        if y is None or h + 1e-9 < start_h:
            continue
        pts.append((y, h))
    pts.append((sheer_y, sheer_h))
    # Drop duplicates and convert to metres, z relative to FWL.
    cleaned = [pts[0]]
    for y, h in pts[1:]:
        if abs(y - cleaned[-1][0]) > 1e-6 or abs(h - cleaned[-1][1]) > 1e-6:
            cleaned.append((y, h))
    y = np.array([p[0] * FT for p in cleaned], dtype=float)
    z = np.array([(p[1] - fwl_ft) * FT for p in cleaned], dtype=float)
    return _catmull_rom(y, z)


def build_kathleen() -> dict:
    raw = json.loads((OFFSET_DIR / "kathleen_ca2299.json").read_text(encoding="utf-8"))
    fwl_ft = float(raw["fwl_height_in"]) / 12.0
    native = {int(st["native"]): st for st in raw["stations_native_bow0"]}
    # Remap native bow-0 to dataset station 0 = AP.
    stations_yz = []
    for dataset_station in range(11):
        native_id = 10 - dataset_station
        stations_yz.append(_kathleen_native_polyline(native[native_id], fwl_ft))
    bwl, tc = _measure_bwl_tc(stations_yz)
    stations = [_station_payload(i, y, z, bwl, tc) for i, (y, z) in enumerate(stations_yz)]
    lwl = float(raw["fwl_length_ft"]) * FT
    disp_kg = float(raw["displacement_lb_approx"]) * 0.45359237
    lwl_ft = float(raw["fwl_length_ft"])
    dl = (float(raw["displacement_lb_approx"]) / 2240.0) / (0.01 * lwl_ft) ** 3
    return {
        "hull_id": raw["hull_id"],
        "name": "Sloop Kathleen, HAER CA-2299",
        "family": "shoal_centerboard",
        "role": "family_example",
        "license": raw["license"],
        "source": raw["source"],
        "source_url": raw["source_url"],
        "geometry_method": "Transcribed HAER as-is offset table; port/starboard averaged; stations remapped to LWL",
        "designer": "Salvatore Pasquinucci",
        "year": 1904,
        "lwl_m": round(lwl, 4),
        "bwl_m": round(bwl, 4),
        "tc_m": round(tc, 4),
        "bwl_over_tc": round(bwl / tc, 3),
        "cm": round(_max_area_cm(stations_yz, bwl, tc), 3),
        "cm_measured": round(_max_area_cm(stations_yz, bwl, tc), 3),
        "cp": None,
        "dl_ratio": round(dl, 1),
        "displacement_kg": round(disp_kg, 1),
        "stations": stations,
        "notes": raw["notes"] + " HAER note 11 gives about 23,500 lb displacement from the scanned volume below the scum line.",
        "haer_sheet": raw.get("haer_sheet", ""),
    }


def _pirate_native_polyline(st: dict, lwl_h_ft: float) -> tuple[np.ndarray, np.ndarray]:
    rabbet_h = parse_fie(st["rabbet_h"])
    sheer_h = parse_fie(st["sheer_h"])
    rabbet_y = parse_fie(st["rabbet_y"]) or 0.0
    sheer_y = parse_fie(st["sheer_y"])
    keel_h = parse_fie(st["keel_h"])
    if rabbet_h is None or sheer_h is None or sheer_y is None:
        raise ValueError(f"Pirate station {st['native']} is missing rabbet or sheer")
    pts: list[tuple[float, float]] = []
    if keel_h is not None and keel_h < rabbet_h - 1e-6:
        pts.append((0.0, keel_h))
    pts.append((rabbet_y, rabbet_h))
    for label, height in (
        ("0-8-2", 0.0 + 8.0 / 12.0 + 2.0 / 96.0),
        ("1-8-2", 1.0 + 8.0 / 12.0 + 2.0 / 96.0),
        ("2-8-2", 2.0 + 8.0 / 12.0 + 2.0 / 96.0),
        ("3-8-2", 3.0 + 8.0 / 12.0 + 2.0 / 96.0),
        ("4-8-2", 4.0 + 8.0 / 12.0 + 2.0 / 96.0),
        ("5-8-2", 5.0 + 8.0 / 12.0 + 2.0 / 96.0),
        ("6-8-2", 6.0 + 8.0 / 12.0 + 2.0 / 96.0),
    ):
        y = parse_fie(st["wl"].get(label))
        if y is None or height + 1e-9 < rabbet_h:
            continue
        pts.append((y, height))
    pts.append((sheer_y, sheer_h))
    cleaned = [pts[0]]
    for y, h in pts[1:]:
        if abs(y - cleaned[-1][0]) > 1e-6 or abs(h - cleaned[-1][1]) > 1e-6:
            cleaned.append((y, h))
    y = np.array([p[0] * FT for p in cleaned], dtype=float)
    z = np.array([(p[1] - lwl_h_ft) * FT for p in cleaned], dtype=float)
    return _catmull_rom(y, z)


def _interp_polyline(a: tuple[np.ndarray, np.ndarray], b: tuple[np.ndarray, np.ndarray], t: float) -> tuple[np.ndarray, np.ndarray]:
    ya, za = a
    yb, zb = b
    # Resample both to a common girth parameter, then blend.
    def resample(y, z, n=41):
        ds = np.hypot(np.diff(y), np.diff(z))
        s = np.concatenate([[0.0], np.cumsum(ds)])
        u = np.linspace(0.0, 1.0, n)
        if float(s[-1]) <= 1e-12:
            return np.full(n, y[0]), np.full(n, z[0])
        return np.interp(u * s[-1], s, y), np.interp(u * s[-1], s, z)

    ya, za = resample(ya, za)
    yb, zb = resample(yb, zb)
    return (1.0 - t) * ya + t * yb, (1.0 - t) * za + t * zb


def build_pirate() -> dict:
    raw = json.loads((OFFSET_DIR / "pirate_wa187.json").read_text(encoding="utf-8"))
    mapping = raw["lwl_mapping"]
    lwl_h = float(mapping["lwl_height_above_baseline_ft"])
    fp = float(mapping["fp_x_ft"])
    ap = float(mapping["ap_x_ft"])
    native = []
    for st in raw["stations"]:
        native.append((float(st["x_ft"]), _pirate_native_polyline(st, lwl_h)))
    native.sort(key=lambda item: item[0])
    stations_yz = []
    for i in range(11):
        # Dataset station 0 = AP, station 10 = FP. Drawing x increases aft.
        x = ap - (i / 10.0) * (ap - fp)
        if x <= native[0][0]:
            stations_yz.append(native[0][1])
            continue
        if x >= native[-1][0]:
            stations_yz.append(native[-1][1])
            continue
        for (x0, p0), (x1, p1) in zip(native, native[1:]):
            if x0 <= x <= x1:
                t = 0.0 if abs(x1 - x0) < 1e-12 else (x - x0) / (x1 - x0)
                stations_yz.append(_interp_polyline(p0, p1, t))
                break
    bwl, tc = _measure_bwl_tc(stations_yz)
    stations = [_station_payload(i, y, z, bwl, tc) for i, (y, z) in enumerate(stations_yz)]
    lwl_ft = float(mapping["ap_x_ft"]) - float(mapping["fp_x_ft"])
    disp_lb = 10900.0
    dl = (disp_lb / 2240.0) / (0.01 * float(mapping["rated_lwl_ft"])) ** 3
    return {
        "hull_id": raw["hull_id"],
        "name": "R-Boat Pirate, HAER WA-187",
        "family": "wineglass_r_class",
        "role": "family_example",
        "license": raw["license"],
        "source": raw["source"],
        "source_url": raw["source_url"],
        "geometry_method": "Transcribed HAER offset table; native stations interpolated onto the drawn LWL",
        "designer": "L. E. Ted Geary",
        "year": 1926,
        "lwl_m": round(lwl_ft * FT, 4),
        "rated_lwl_m": round(float(mapping["rated_lwl_ft"]) * FT, 4),
        "bwl_m": round(bwl, 4),
        "tc_m": round(tc, 4),
        "bwl_over_tc": round(bwl / tc, 3),
        "cm": round(_max_area_cm(stations_yz, bwl, tc), 3),
        "cm_measured": round(_max_area_cm(stations_yz, bwl, tc), 3),
        "cp": None,
        "dl_ratio": round(dl, 1),
        "displacement_kg": round(disp_lb * 0.45359237, 1),
        "stations": stations,
        "notes": mapping["method"] + " HAER descriptive data lists LOA 40 ft 3 in, beam 8 ft 6 in, draft 5 ft 5 in, displacement 10,900 lb. The 1927 certificate rates LWL 23 ft 7 in.",
        "haer_sheet": raw.get("haer_sheet", ""),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dsyhs-json", required=True)
    parser.add_argument("--out", default=str(OUT_PATH))
    args = parser.parse_args()
    hulls = build_dsyhs(Path(args.dsyhs_json))
    hulls.append(build_pirate())
    hulls.append(build_kathleen())
    payload = {
        "schema_version": "1.0",
        "station_convention": "Station 0 is the aft end of the LWL; station 10 is the forward end. z = 0 at the design or floating waterline, z negative below.",
        "nondimensional": "y_over_bwl = half-breadth / BWL; z_over_tc = z / Tc.",
        "hulls": hulls,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out} with {len(hulls)} hulls")


if __name__ == "__main__":
    main()
