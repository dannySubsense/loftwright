#!/usr/bin/env python3
"""Extract nondimensional LWL stations from CC0 DSYHS IGES surfaces.

The IGES files are not committed. Download the 4TU CC0 archive, then:

    PYTHONPATH=src python scripts/extract_dsyhs_sections.py --iges-dir /path/to/IGS --out /tmp/dsyhs_sections.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from loftwright.precedent_sections.iges import NurbsSurface, evaluate_surface, load_nurbs_surfaces

# Model-scale upright hydrostatics from the CC0 4TU workbook
# DSYHS_hydrostatics_modelscale.xlsx (DOI 10.4121/21501375).
MODEL_HYDRO = {
    1: {"lwl_m": 1.6, "bwl_m": 0.5072, "tc_m": 0.12704, "cm": 0.6464, "cp": 0.5644, "series": 1},
    25: {"lwl_m": 2.0, "bwl_m": 0.5000, "tc_m": 0.0928, "cm": 0.7267, "cp": 0.5484, "series": 2},
    32: {"lwl_m": 2.0, "bwl_m": 0.5000, "tc_m": 0.0460, "cm": 0.7513, "cp": 0.5491, "series": 3},
    44: {"lwl_m": 1.71, "bwl_m": 0.515223, "tc_m": 0.116451, "cm": 0.7116, "cp": 0.5539, "series": 4},
    46: {"lwl_m": 1.71, "bwl_m": 0.515223, "tc_m": 0.092511, "cm": 0.7123, "cp": 0.5533, "series": 4},
    47: {"lwl_m": 1.71, "bwl_m": 0.512487, "tc_m": 0.084816, "cm": 0.7487, "cp": 0.5477, "series": 4},
    48: {"lwl_m": 1.71, "bwl_m": 0.512487, "tc_m": 0.088407, "cm": 0.7254, "cp": 0.5569, "series": 4},
    50: {"lwl_m": 2.0, "bwl_m": 0.6000, "tc_m": 0.0946, "cm": 0.7773, "cp": 0.5387, "series": 4},
}

FULLSCALE_LWL_M = 10.0
N_STATIONS = 11
N_U = 160
N_V = 220
N_SECTION_SAMPLES = 49


def _sample_grid(surf: NurbsSurface, n_u: int, n_v: int) -> np.ndarray:
    us = np.linspace(surf.u0, surf.u1, n_u)
    vs = np.linspace(surf.v0, surf.v1, n_v)
    grid = np.zeros((n_u, n_v, 3), dtype=np.float64)
    for i, u in enumerate(us):
        for j, v in enumerate(vs):
            grid[i, j] = evaluate_surface(surf, float(u), float(v))
    return grid


def _crossings(grid: np.ndarray, x_target: float) -> list[np.ndarray]:
    """Collect plane-x intersections from a sampled surface grid."""
    hits: list[np.ndarray] = []
    nu, nv, _ = grid.shape
    # Edges in u
    for i in range(nu - 1):
        for j in range(nv):
            x0 = float(grid[i, j, 0])
            x1 = float(grid[i + 1, j, 0])
            if (x0 - x_target) * (x1 - x_target) > 0.0:
                continue
            if abs(x1 - x0) < 1e-12:
                continue
            t = (x_target - x0) / (x1 - x0)
            if t < -1e-9 or t > 1.0 + 1e-9:
                continue
            hits.append((1.0 - t) * grid[i, j] + t * grid[i + 1, j])
    # Edges in v
    for i in range(nu):
        for j in range(nv - 1):
            x0 = float(grid[i, j, 0])
            x1 = float(grid[i, j + 1, 0])
            if (x0 - x_target) * (x1 - x_target) > 0.0:
                continue
            if abs(x1 - x0) < 1e-12:
                continue
            t = (x_target - x0) / (x1 - x0)
            if t < -1e-9 or t > 1.0 + 1e-9:
                continue
            hits.append((1.0 - t) * grid[i, j] + t * grid[i, j + 1])
    return hits


def _order_section(points_mm: np.ndarray) -> np.ndarray:
    """Order a station slice from centreline keel toward the sheer."""
    if len(points_mm) < 4:
        raise RuntimeError("station slice has too few points")
    y = np.maximum(-points_mm[:, 1], 0.0)
    z = points_mm[:, 2]
    # Drop near-duplicates.
    keyed = np.round(np.column_stack([y, z]), 3)
    _, idx = np.unique(keyed, axis=0, return_index=True)
    y, z = y[idx], z[idx]
    # Start at the lowest centreline-near point, then walk by nearest neighbour
    # with a preference for increasing girth away from the keel.
    start = int(np.argmin(z + 0.15 * y))
    remaining = set(range(len(y)))
    order = [start]
    remaining.remove(start)
    while remaining:
        last = order[-1]
        cand = np.fromiter(remaining, dtype=int)
        dist = np.hypot(y[cand] - y[last], z[cand] - z[last])
        nxt = int(cand[int(np.argmin(dist))])
        # Stop if the nearest unused point is a jump across the hull.
        if float(np.min(dist)) > 40.0 and len(order) > 8:
            break
        order.append(nxt)
        remaining.remove(nxt)
    section = np.column_stack([y[order], z[order]])
    # Keep the polyline progressing from keel to sheer: z should generally rise
    # after the bilge. If the walk went the wrong way, reverse.
    if section[-1, 1] < section[0, 1]:
        section = section[::-1]
    return section


def _resample_section(section_m: np.ndarray, n: int) -> np.ndarray:
    y = section_m[:, 0]
    z = section_m[:, 1]
    ds = np.hypot(np.diff(y), np.diff(z))
    s = np.concatenate([[0.0], np.cumsum(ds)])
    if float(s[-1]) <= 1e-9:
        return section_m
    targets = np.linspace(0.0, float(s[-1]), n)
    yr = np.interp(targets, s, y)
    zr = np.interp(targets, s, z)
    return np.column_stack([yr, zr])


def _centreline_profile(grids: list[np.ndarray]) -> np.ndarray:
    pts = []
    for grid in grids:
        flat = grid.reshape(-1, 3)
        near = np.abs(flat[:, 1]) <= 3.0
        if np.any(near):
            pts.append(flat[near])
    if not pts:
        raise RuntimeError("no centreline samples")
    cloud = np.vstack(pts)
    # Lowest z at each x bin.
    xs = cloud[:, 0]
    bins = np.linspace(float(xs.min()), float(xs.max()), 240)
    profile = []
    for i in range(len(bins) - 1):
        band = (xs >= bins[i]) & (xs < bins[i + 1])
        if not np.any(band):
            continue
        j = int(np.argmin(cloud[band, 2]))
        profile.append(cloud[band][j])
    return np.asarray(profile)


def _lwl_ends(profile: np.ndarray, z_dwl_mm: float) -> tuple[float, float]:
    x = profile[:, 0]
    z = profile[:, 2]
    order = np.argsort(x)
    x, z = x[order], z[order]
    crossings = []
    for i in range(len(x) - 1):
        z0, z1 = float(z[i] - z_dwl_mm), float(z[i + 1] - z_dwl_mm)
        if z0 == 0.0:
            crossings.append(float(x[i]))
        elif z0 * z1 < 0.0:
            t = z0 / (z0 - z1)
            crossings.append(float(x[i] + t * (x[i + 1] - x[i])))
    if len(crossings) < 2:
        # Fallback: x-range of centreline points below DWL.
        wet = x[z <= z_dwl_mm + 1.0]
        if len(wet) < 2:
            raise RuntimeError("could not locate LWL ends")
        return float(wet.min()), float(wet.max())
    return float(min(crossings)), float(max(crossings))


def extract_hull(iges_path: Path, sysser: int) -> dict:
    hydro = MODEL_HYDRO[sysser]
    surfaces = load_nurbs_surfaces(iges_path)
    grids = [_sample_grid(surf, N_U, N_V) for surf in surfaces]
    profile = _centreline_profile(grids)
    z_keel_mm = float(np.min(profile[:, 2]))
    z_dwl_mm = z_keel_mm + hydro["tc_m"] * 1000.0
    x_ap, x_fp = _lwl_ends(profile, z_dwl_mm)
    measured_lwl = (x_fp - x_ap) / 1000.0
    scale = FULLSCALE_LWL_M / hydro["lwl_m"]
    stations = []
    for i in range(N_STATIONS):
        x_mm = x_ap + (i / 10.0) * (x_fp - x_ap)
        hits: list[np.ndarray] = []
        for grid in grids:
            hits.extend(_crossings(grid, x_mm))
        if len(hits) < 6:
            raise RuntimeError(f"sysser {sysser} station {i}: only {len(hits)} hits")
        section_mm = _order_section(np.vstack(hits))
        section_m = section_mm / 1000.0
        section_m = _resample_section(section_m, N_SECTION_SAMPLES)
        y = section_m[:, 0] * scale
        z = (section_m[:, 1] - z_dwl_mm / 1000.0) * scale
        stations.append(
            {
                "station": i,
                "x_over_lwl": i / 10.0,
                "half_breadth_m": [round(float(v), 5) for v in y],
                "z_m": [round(float(v), 5) for v in z],
            }
        )
    max_half = 0.0
    tc = 0.0
    for st in stations:
        ys = np.asarray(st["half_breadth_m"])
        zs = np.asarray(st["z_m"])
        tc = max(tc, float(-np.min(zs)))
        for i in range(len(zs) - 1):
            if (zs[i] - 0.0) * (zs[i + 1] - 0.0) <= 0.0 and abs(zs[i + 1] - zs[i]) > 1e-12:
                t = (0.0 - zs[i]) / (zs[i + 1] - zs[i])
                max_half = max(max_half, float(ys[i] + t * (ys[i + 1] - ys[i])))
    bwl = 2.0 * max_half
    return {
        "sysser": sysser,
        "model_lwl_m": hydro["lwl_m"],
        "measured_model_lwl_m": measured_lwl,
        "published_model_bwl_m": hydro["bwl_m"],
        "published_model_tc_m": hydro["tc_m"],
        "published_cm": hydro["cm"],
        "published_cp": hydro["cp"],
        "series": hydro["series"],
        "scale_to_10m_lwl": scale,
        "z_dwl_model_m": z_dwl_mm / 1000.0,
        "z_keel_model_m": z_keel_mm / 1000.0,
        "measured_bwl_m_at_10m_lwl": bwl,
        "measured_tc_m_at_10m_lwl": tc,
        "stations": stations,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--iges-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--sysser", nargs="+", type=int, default=[1, 25, 32, 44, 46, 47, 48, 50])
    args = parser.parse_args()
    iges_dir = Path(args.iges_dir)
    payload = {"hulls": []}
    for sysser in args.sysser:
        path = iges_dir / f"SYSSER{sysser:02d}_surface.igs"
        payload["hulls"].append(extract_hull(path, sysser))
        print(f"extracted sysser {sysser}", flush=True)
    Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
