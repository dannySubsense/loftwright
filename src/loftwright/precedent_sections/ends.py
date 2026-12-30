"""Bow and stern descriptors measured from precedent hull geometry.

DSYHS values come from the CC0 IGES surfaces (DOI 10.4121/21501330).
HAER values come from the transcribed offset tables. A quantity that the
source cannot support is stored as null, never filled in.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from loftwright.precedent_sections.iges import NurbsSurface, evaluate_surface, load_nurbs_surfaces

ENDS_PATH = Path(__file__).resolve().parents[3] / "data" / "precedent_sections" / "ends.json"
MODERN_ENDS_PATH = Path(__file__).resolve().parents[3] / "data" / "precedent_sections" / "modern_ends.json"
END_SECTIONS_PATH = Path(__file__).resolve().parents[3] / "data" / "precedent_sections" / "end_sections.json"

# Model-scale upright hydrostatics, same source as scripts/extract_dsyhs_sections.py
# (DOI 10.4121/21501375).
MODEL_HYDRO = {
    1: {"lwl_m": 1.6, "bwl_m": 0.5072, "tc_m": 0.12704},
    25: {"lwl_m": 2.0, "bwl_m": 0.5000, "tc_m": 0.0928},
    32: {"lwl_m": 2.0, "bwl_m": 0.5000, "tc_m": 0.0460},
    44: {"lwl_m": 1.71, "bwl_m": 0.515223, "tc_m": 0.116451},
    46: {"lwl_m": 1.71, "bwl_m": 0.515223, "tc_m": 0.092511},
    47: {"lwl_m": 1.71, "bwl_m": 0.512487, "tc_m": 0.084816},
    48: {"lwl_m": 1.71, "bwl_m": 0.512487, "tc_m": 0.088407},
    50: {"lwl_m": 2.0, "bwl_m": 0.6000, "tc_m": 0.0946},
}

FULLSCALE_LWL_M = 10.0
N_U = 180
N_V = 240


def _null(reason: str) -> dict[str, Any]:
    return {"value": None, "unmeasured": reason}


def _val(value: float | None, unit: str, reason: str | None = None) -> dict[str, Any]:
    if value is None or not math.isfinite(float(value)):
        return {"value": None, "unit": unit, "unmeasured": reason or "not measurable"}
    return {"value": float(value), "unit": unit}


def _sample_grid(surf: NurbsSurface, n_u: int, n_v: int) -> np.ndarray:
    us = np.linspace(surf.u0, surf.u1, n_u)
    vs = np.linspace(surf.v0, surf.v1, n_v)
    grid = np.zeros((n_u, n_v, 3), dtype=np.float64)
    for i, u in enumerate(us):
        for j, v in enumerate(vs):
            grid[i, j] = evaluate_surface(surf, float(u), float(v))
    return grid


def _crossings(grid: np.ndarray, *, axis: int, target: float) -> list[np.ndarray]:
    hits: list[np.ndarray] = []
    nu, nv, _ = grid.shape
    for i in range(nu - 1):
        for j in range(nv):
            a = float(grid[i, j, axis])
            b = float(grid[i + 1, j, axis])
            if (a - target) * (b - target) > 0.0 or abs(b - a) < 1e-14:
                continue
            t = (target - a) / (b - a)
            if -1e-9 <= t <= 1.0 + 1e-9:
                hits.append((1.0 - t) * grid[i, j] + t * grid[i + 1, j])
    for i in range(nu):
        for j in range(nv - 1):
            a = float(grid[i, j, axis])
            b = float(grid[i, j + 1, axis])
            if (a - target) * (b - target) > 0.0 or abs(b - a) < 1e-14:
                continue
            t = (target - a) / (b - a)
            if -1e-9 <= t <= 1.0 + 1e-9:
                hits.append((1.0 - t) * grid[i, j] + t * grid[i, j + 1])
    return hits


def _centreline_profile(grids: list[np.ndarray], n_bins: int = 320) -> np.ndarray:
    pts = []
    for grid in grids:
        flat = grid.reshape(-1, 3)
        near = np.abs(flat[:, 1]) <= 0.0035
        if np.any(near):
            pts.append(flat[near])
    if not pts:
        raise RuntimeError("no centreline samples")
    cloud = np.vstack(pts)
    xs = cloud[:, 0]
    bins = np.linspace(float(xs.min()), float(xs.max()), n_bins)
    profile = []
    for i in range(len(bins) - 1):
        band = (xs >= bins[i]) & (xs < bins[i + 1])
        if not np.any(band):
            continue
        j = int(np.argmin(cloud[band, 2]))
        profile.append(cloud[band][j])
    arr = np.asarray(profile, dtype=np.float64)
    order = np.argsort(arr[:, 0])
    return arr[order]


def _sheer_profile(grids: list[np.ndarray], n_bins: int = 240) -> np.ndarray:
    pts = []
    for grid in grids:
        flat = grid.reshape(-1, 3)
        # Deck edge is the highest z at each x, not necessarily on centreline.
        pts.append(flat)
    cloud = np.vstack(pts)
    xs = cloud[:, 0]
    bins = np.linspace(float(xs.min()), float(xs.max()), n_bins)
    profile = []
    for i in range(len(bins) - 1):
        band = (xs >= bins[i]) & (xs < bins[i + 1])
        if not np.any(band):
            continue
        j = int(np.argmax(cloud[band, 2]))
        profile.append((float(cloud[band][j, 0]), float(cloud[band][j, 2]), float(np.max(np.abs(cloud[band, 1])))))
    return np.asarray(profile, dtype=np.float64)


def _lwl_ends(profile: np.ndarray, z_dwl: float) -> tuple[float, float]:
    x = profile[:, 0]
    z = profile[:, 2]
    crossings = []
    for i in range(len(x) - 1):
        z0, z1 = float(z[i] - z_dwl), float(z[i + 1] - z_dwl)
        if z0 == 0.0:
            crossings.append(float(x[i]))
        elif z0 * z1 < 0.0:
            t = z0 / (z0 - z1)
            crossings.append(float(x[i] + t * (x[i + 1] - x[i])))
    if len(crossings) < 2:
        wet = x[z <= z_dwl + 0.001]
        if len(wet) < 2:
            raise RuntimeError("could not locate LWL ends")
        return float(wet.min()), float(wet.max())
    return float(min(crossings)), float(max(crossings))


def _circle_fit(x: np.ndarray, z: np.ndarray) -> tuple[float, float, float] | None:
    """Algebraic circle fit. Returns (xc, zc, radius) or None."""
    if len(x) < 5:
        return None
    a = np.column_stack([2.0 * x, 2.0 * z, np.ones(len(x))])
    b = x * x + z * z
    try:
        sol, *_ = np.linalg.lstsq(a, b, rcond=None)
    except np.linalg.LinAlgError:
        return None
    xc, zc, c = (float(v) for v in sol)
    r2 = c + xc * xc + zc * zc
    if r2 <= 1e-12:
        return None
    radius = math.sqrt(r2)
    rms = float(np.sqrt(np.mean((np.hypot(x - xc, z - zc) - radius) ** 2)))
    if rms > 0.08 * radius:
        return None
    return xc, zc, radius


def _profile_curvature(x: np.ndarray, z: np.ndarray) -> np.ndarray:
    dx = np.gradient(x)
    dz = np.gradient(z)
    ddx = np.gradient(dx)
    ddz = np.gradient(dz)
    denom = np.power(dx * dx + dz * dz, 1.5)
    kappa = np.zeros_like(x)
    ok = denom > 1e-16
    kappa[ok] = (dx[ok] * ddz[ok] - dz[ok] * ddx[ok]) / denom[ok]
    return kappa


def _smooth(v: np.ndarray, k: int = 5) -> np.ndarray:
    if k < 3 or len(v) < k:
        return v
    kernel = np.ones(k, dtype=np.float64) / float(k)
    return np.convolve(v, kernel, mode="same")


def _order_section(points: np.ndarray) -> np.ndarray:
    y = np.maximum(-points[:, 1], 0.0)
    z = points[:, 2]
    keyed = np.round(np.column_stack([y, z]), 6)
    _, idx = np.unique(keyed, axis=0, return_index=True)
    y, z = y[idx], z[idx]
    start = int(np.argmin(z + 0.15 * y))
    remaining = set(range(len(y)))
    order = [start]
    remaining.remove(start)
    while remaining:
        last = order[-1]
        cand = np.fromiter(remaining, dtype=int)
        dist = np.hypot(y[cand] - y[last], z[cand] - z[last])
        nxt = int(cand[int(np.argmin(dist))])
        if float(np.min(dist)) > 0.045 and len(order) > 8:
            break
        order.append(nxt)
        remaining.remove(nxt)
    section = np.column_stack([y[order], z[order]])
    if section[-1, 1] < section[0, 1]:
        section = section[::-1]
    return section


def _resample_yz(section: np.ndarray, n: int = 49) -> np.ndarray:
    y, z = section[:, 0], section[:, 1]
    ds = np.hypot(np.diff(y), np.diff(z))
    s = np.concatenate([[0.0], np.cumsum(ds)])
    if float(s[-1]) <= 1e-9:
        return section
    t = np.linspace(0.0, float(s[-1]), n)
    return np.column_stack([np.interp(t, s, y), np.interp(t, s, z)])


def _waterline_half_breadths(grids: list[np.ndarray], z_target: float, n: int = 80) -> tuple[np.ndarray, np.ndarray]:
    hits: list[np.ndarray] = []
    for grid in grids:
        hits.extend(_crossings(grid, axis=2, target=z_target))
    if len(hits) < 8:
        return np.zeros(0), np.zeros(0)
    arr = np.vstack(hits)
    # Keep the outer envelope: max |y| in x bins, starboard/port averaged via |y|.
    xs = arr[:, 0]
    bins = np.linspace(float(xs.min()), float(xs.max()), n)
    ox, oy = [], []
    for i in range(len(bins) - 1):
        band = (xs >= bins[i]) & (xs < bins[i + 1])
        if int(np.count_nonzero(band)) < 1:
            continue
        ox.append(0.5 * (bins[i] + bins[i + 1]))
        oy.append(float(np.max(np.abs(arr[band, 1]))))
    return np.asarray(ox), np.asarray(oy)


def _buttock_profile(grids: list[np.ndarray], y_target: float, n: int = 80) -> tuple[np.ndarray, np.ndarray]:
    hits: list[np.ndarray] = []
    for grid in grids:
        # Surfaces are starboard (y <= 0). Intersect |y|.
        shifted = grid.copy()
        shifted[:, :, 1] = np.abs(grid[:, :, 1])
        hits.extend(_crossings(shifted, axis=1, target=abs(y_target)))
    if len(hits) < 6:
        return np.zeros(0), np.zeros(0)
    arr = np.vstack(hits)
    xs = arr[:, 0]
    bins = np.linspace(float(xs.min()), float(xs.max()), n)
    ox, oz = [], []
    for i in range(len(bins) - 1):
        band = (xs >= bins[i]) & (xs < bins[i + 1])
        if not np.any(band):
            continue
        ox.append(0.5 * (bins[i] + bins[i + 1]))
        oz.append(float(np.min(arr[band, 2])))
    return np.asarray(ox), np.asarray(oz)


def _angle_from_slope(dz_dx: float) -> float:
    return float(math.degrees(math.atan(dz_dx)))


def measure_dsyhs_ends(iges_path: str | Path, sysser: int) -> dict[str, Any]:
    """Measure bow and stern descriptors of one DSYHS IGES hull, then scale to 10 m LWL."""
    hydro = MODEL_HYDRO[sysser]
    surfaces = load_nurbs_surfaces(iges_path)
    grids = [_sample_grid(surf, N_U, N_V) for surf in surfaces]
    profile = _centreline_profile(grids)
    sheer = _sheer_profile(grids)
    z_keel = float(np.min(profile[:, 2]))
    z_dwl = z_keel + float(hydro["tc_m"])
    x_ap, x_fp = _lwl_ends(profile, z_dwl)
    measured_lwl = x_fp - x_ap
    scale = FULLSCALE_LWL_M / float(hydro["lwl_m"])
    x = profile[:, 0]
    z = profile[:, 2]

    # Stem: profile from a little aft of the FP to the stem head.
    bow = (x >= x_fp - 0.18 * measured_lwl) & (x <= float(x.max()) + 1e-9)
    xb, zb = x[bow], z[bow]
    kappa = _smooth(_profile_curvature(xb, zb), 7)
    # Forefoot radius: circle-fit the high-curvature band around the peak.
    # A window that also covers the straight stem inflates the radius.
    i_peak = int(np.argmax(np.abs(kappa[2:-2]))) + 2 if len(xb) >= 8 else len(xb) // 2
    peak = abs(float(kappa[i_peak]))
    band = np.abs(kappa) >= 0.45 * peak if peak > 1e-9 else np.zeros(len(kappa), dtype=bool)
    # Keep the contiguous band that contains the peak.
    i_start = i_peak
    i_end = i_peak
    while i_start > 0 and band[i_start - 1]:
        i_start -= 1
    while i_end < len(band) - 1 and band[i_end + 1]:
        i_end += 1
    if i_end - i_start < 4:
        i_start = max(0, i_peak - 5)
        i_end = min(len(xb) - 1, i_peak + 5)
    fit = _circle_fit(xb[i_start : i_end + 1], zb[i_start : i_end + 1])
    peak_radius = None if peak <= 1e-6 else 1.0 / peak
    # Stem rake: line fit on the upper stem, from DWL + 35% of remaining freeboard.
    z_head = float(zb[-1])
    z_rake0 = z_dwl + 0.35 * max(z_head - z_dwl, 1e-6)
    rake_pts = (zb >= z_rake0) & (zb <= z_head - 0.04 * max(z_head - z_dwl, 1e-6))
    if int(np.count_nonzero(rake_pts)) >= 3:
        coef = np.polyfit(zb[rake_pts], xb[rake_pts], 1)
        # dx/dz; rake from vertical. Positive means the stem falls aft as z rises
        # in the DSYHS frame (+X toward the bow), so a raked stem has dx/dz < 0
        # if the head is aft of a plumb line... actually +X is bow, a raked
        # stem has the head forward of the FP, so x increases with z, dx/dz > 0
        # for a forward-raked / overhanging stem, and a plumb stem has dx/dz ~ 0.
        dx_dz = float(coef[0])
        rake_from_vertical = float(math.degrees(math.atan(dx_dz)))
    else:
        rake_from_vertical = None
        dx_dz = None

    # Where rocker meets the stem: first station forward of 0.75 LWL where
    # |kappa| exceeds 3x the median canoe-body |kappa|.
    canoe = (x >= x_ap + 0.35 * measured_lwl) & (x <= x_ap + 0.75 * measured_lwl)
    kappa_all = _smooth(_profile_curvature(x, z), 7)
    canoe_med = float(np.median(np.abs(kappa_all[canoe]))) if np.any(canoe) else 0.0
    meet_x = None
    meet_z = None
    for i in range(len(x)):
        if x[i] < x_ap + 0.78 * measured_lwl:
            continue
        if abs(float(kappa_all[i])) > max(3.0 * canoe_med, 0.8):
            meet_x = float(x[i])
            meet_z = float(z[i])
            break
    if meet_x is None and fit is not None:
        meet_x = float(xb[i0])
        meet_z = float(zb[i0])

    forefoot_height = None if meet_z is None else float(meet_z - z_keel)

    # DWL entry.
    wx, wy = _waterline_half_breadths(grids, z_dwl, n=120)
    entry = None
    wl_curvature = None
    if len(wx) >= 8:
        # Half-entry from a 2% LWL chord aft of the FP.
        dx = 0.02 * measured_lwl
        y_dx = float(np.interp(x_fp - dx, wx, wy))
        entry = float(math.degrees(math.atan2(y_dx, dx)))
        near = (wx >= x_fp - 0.12 * measured_lwl) & (wx <= x_fp - 0.01 * measured_lwl)
        if int(np.count_nonzero(near)) >= 5:
            # Curvature of y(x) near the bow, 1/m, model scale.
            xx, yy = wx[near], wy[near]
            d1 = np.gradient(yy, xx)
            d2 = np.gradient(d1, xx)
            wl_curvature = float(np.median(d2))

    # Forward stations.
    stations = {}
    for label, frac in (("9", 0.90), ("10", 1.00), ("95", 0.95), ("97.5", 0.975)):
        x_st = x_ap + frac * measured_lwl
        hits: list[np.ndarray] = []
        for grid in grids:
            hits.extend(_crossings(grid, axis=0, target=x_st))
        if len(hits) < 6:
            stations[label] = {"unmeasured": f"station cut at {frac:.3f} LWL had too few hits"}
            continue
        section = _resample_yz(_order_section(np.vstack(hits)))
        y_s = section[:, 0] * scale
        z_s = (section[:, 1] - z_dwl) * scale
        stations[label] = {
            "x_over_lwl": frac,
            "half_breadth_m": [round(float(v), 5) for v in y_s],
            "z_m": [round(float(v), 5) for v in z_s],
            "keel_z_m": float(np.min(z_s)),
            "max_half_breadth_m": float(np.max(y_s)),
        }

    # Stern type: a transom would keep substantial beam at the aft-most x.
    x_aft = float(np.min([grid[:, :, 0].min() for grid in grids]))
    aft_hits: list[np.ndarray] = []
    for grid in grids:
        aft_hits.extend(_crossings(grid, axis=0, target=x_aft + 0.004))
    aft_beam = 0.0
    if aft_hits:
        aft_beam = 2.0 * float(np.max(np.abs(np.vstack(aft_hits)[:, 1])))
    bwl_model = float(hydro["bwl_m"])
    has_transom = aft_beam > 0.35 * bwl_model and (x_ap - x_aft) < 0.04 * measured_lwl

    # Run / buttock at AP.
    run_angle = None
    ap_band = (x >= x_ap - 0.03 * measured_lwl) & (x <= x_ap + 0.03 * measured_lwl)
    if int(np.count_nonzero(ap_band)) >= 3:
        run_angle = _angle_from_slope(float(np.polyfit(x[ap_band], z[ap_band], 1)[0]))
        # DSYHS +X is toward the bow, so a rising run toward the stern is dz/dx < 0
        # when moving forward. Report the sternward rise as a positive run angle
        # of the buttock going aft: -dz/dx.
        run_angle = -run_angle

    buttock_y = 0.25 * 0.5 * bwl_model
    bx, bz = _buttock_profile(grids, buttock_y, n=100)
    buttock_angle = None
    if len(bx) >= 6:
        band = (bx >= x_ap - 0.04 * measured_lwl) & (bx <= x_ap + 0.04 * measured_lwl)
        if int(np.count_nonzero(band)) >= 3:
            buttock_angle = -_angle_from_slope(float(np.polyfit(bx[band], bz[band], 1)[0]))

    # Last stations close.
    station0_hits: list[np.ndarray] = []
    for grid in grids:
        station0_hits.extend(_crossings(grid, axis=0, target=x_ap))
    st0_half = None
    st0_keel = None
    if len(station0_hits) >= 4:
        sec0 = _order_section(np.vstack(station0_hits))
        st0_half = float(np.max(sec0[:, 0]) * scale)
        st0_keel = float((np.min(sec0[:, 1]) - z_dwl) * scale)

    # Deck camber at the aft end: sheer profile stores max half-beam in column 2.
    deck_camber = None
    if len(sheer) >= 4:
        # Camber cannot be read from the outer envelope alone.
        deck_camber = None

    radius_m = None if fit is None else float(fit[2] * scale)
    payload = {
        "hull_id": f"dsyhs-sysser-{sysser:02d}",
        "source": "DSYHS IGES DOI 10.4121/21501330; hydrostatics DOI 10.4121/21501375",
        "license": "CC0-1.0",
        "model_lwl_m": float(hydro["lwl_m"]),
        "measured_model_lwl_m": float(measured_lwl),
        "scale_to_10m_lwl": float(scale),
        "z_dwl_model_m": float(z_dwl),
        "z_keel_model_m": float(z_keel),
        "bow": {
            "stem_rake_from_vertical_deg": _val(
                rake_from_vertical,
                "deg",
                "upper-stem samples insufficient for a rake fit",
            ),
            "stem_dx_dz": _val(dx_dz, "1", "upper-stem samples insufficient"),
            "forefoot_radius_m_at_10m_lwl": _val(
                radius_m,
                "m",
                "circle fit to the forefoot profile failed the residual gate",
            ),
            "forefoot_peak_curvature_radius_m_at_10m_lwl": _val(
                None if peak_radius is None else peak_radius * scale,
                "m",
                "profile curvature peak was not isolated",
            ),
            "rocker_meets_stem_x_over_lwl": _val(
                None if meet_x is None else (meet_x - x_ap) / measured_lwl,
                "1",
                "profile curvature did not isolate a forefoot",
            ),
            "forefoot_height_above_canoe_bottom_m_at_10m_lwl": _val(
                None if forefoot_height is None else forefoot_height * scale,
                "m",
                "forefoot station not isolated",
            ),
            "dwl_entry_half_angle_deg": _val(entry, "deg", "DWL cut failed"),
            "dwl_curvature_near_bow_1_m_at_10m_lwl": _val(
                None if wl_curvature is None else wl_curvature / scale,
                "1/m",
                "DWL samples near the bow insufficient",
            ),
            "forward_stations": stations,
        },
        "stern": {
            "stern_type": "transom" if has_transom else "canoe_or_counter",
            "transom_immersion_m": _null(
                "DSYHS canoe body has no transom; the IGES ends on a closed or counter stern"
            )
            if not has_transom
            else _val(None, "m"),
            "transom_beam_over_bwl": _null("no transom on this DSYHS hull")
            if not has_transom
            else _val(aft_beam / bwl_model, "1"),
            "transom_rake_deg": _null("no transom on this DSYHS hull"),
            "transom_plan_shape": _null("no transom on this DSYHS hull"),
            "transom_section_shape": _null("no transom on this DSYHS hull"),
            "transom_deck_camber_m": _null("no transom; deck camber at a transom edge is undefined"),
            "transom_corner_radius_m": _null("no transom/hull corner on a canoe stern"),
            "run_angle_at_ap_deg": _val(run_angle, "deg", "AP profile samples insufficient"),
            "buttock_angle_at_ap_deg": _val(
                buttock_angle,
                "deg",
                f"buttock at y={buttock_y:.4f} m model scale did not cross the AP",
            ),
            "ap_station_max_half_breadth_m_at_10m_lwl": _val(st0_half, "m", "AP station cut failed"),
            "ap_station_keel_z_m_at_10m_lwl": _val(st0_keel, "m", "AP station cut failed"),
            "aft_overhang_m_at_10m_lwl": float((x_ap - x_aft) * scale),
            "aft_end_beam_m_at_10m_lwl": float(aft_beam * scale),
            "notes": (
                "Station 0 of the committed section dataset is the AP cut. "
                "These Series models finish on a canoe or counter stern, not a transom."
            ),
        },
        "profile_10m": {
            "x_m": [round(float((v - x_ap) * scale), 5) for v in x[::2]],
            "z_m": [round(float((v - z_dwl) * scale), 5) for v in z[::2]],
        },
    }
    return payload


def _parse_fie(text: str | None) -> float | None:
    if text is None:
        return None
    raw = str(text).strip()
    if not raw:
        return None
    plus = raw.endswith("+")
    raw = raw[:-1] if plus else raw
    parts = raw.split("-")
    if len(parts) != 3:
        return None
    feet, inches, eighths = (int(parts[0]), int(parts[1]), int(parts[2]))
    value = feet + inches / 12.0 + eighths / 96.0
    if plus:
        value += 1.0 / 192.0
    return value * 0.3048


def measure_pirate_ends(path: str | Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    stations = data["stations"]
    # Native x increases toward the stern. Rabbet height is the profile.
    xs = np.array([float(st["x_ft"]) * 0.3048 for st in stations])
    rabbet = np.array([_parse_fie(st["rabbet_h"]) for st in stations], dtype=np.float64)
    lwl_z = float(data["lwl_mapping"]["lwl_height_above_baseline_ft"]) * 0.3048
    fwd = xs <= xs.min() + 0.45 * (xs.max() - xs.min())
    z_bottom = float(np.nanmin(rabbet))
    # Native x grows toward the stern. Convert the forward rabbet to a +X-bow
    # frame before fitting. The table is coarse, so a failed or huge radius
    # is stored as unmeasured.
    x_bow = float(xs.max()) - xs
    fit = _circle_fit(x_bow[fwd], rabbet[fwd]) if int(np.count_nonzero(fwd)) >= 5 else None
    if fit is not None and (fit[2] > 8.0 or fit[2] < 0.05):
        fit = None
    rake = None
    if np.isfinite(rabbet[0]) and np.isfinite(rabbet[1]) and rabbet[0] != rabbet[1]:
        # Head is native station 1. In +X-bow, dx/dz of the stem.
        dx_dz = (x_bow[0] - x_bow[1]) / (rabbet[0] - rabbet[1])
        rake = float(math.degrees(math.atan(dx_dz)))
    scale = 10.80 / (float(data["lwl_mapping"]["measured_drawing_lwl_ft"]) * 0.3048)
    return {
        "hull_id": "haer-wa-187-pirate",
        "source": data["source"],
        "license": data["license"],
        "bow": {
            "stem_rake_from_vertical_deg": _null(
                "two forward rabbet stations 3.5 ft apart mix stem and topside; rake is not isolated"
            ),
            "forefoot_radius_m_native": _val(
                None if fit is None else fit[2],
                "m",
                "rabbet table is too sparse for a stable circle fit",
            ),
            "rocker_meets_stem_x_over_lwl": _null("offset stations are too coarse to isolate the tangent point"),
            "forefoot_height_above_canoe_bottom_m": _val(
                float(rabbet[0] - z_bottom) if np.isfinite(rabbet[0]) else None,
                "m",
                "forward rabbet missing",
            ),
            "dwl_entry_half_angle_deg": _null("HAER table does not give a dense DWL near the stem"),
            "dwl_curvature_near_bow_1_m": _null("HAER table does not give a dense DWL near the stem"),
            "forward_stations": _null("use committed sections.json stations 9 and 10; 95% and 97.5% cuts are not in the table"),
        },
        "stern": {
            "stern_type": "canoe",
            "transom_immersion_m": _null("Pirate is an R-boat with a canoe stern"),
            "transom_beam_over_bwl": _null("Pirate is an R-boat with a canoe stern"),
            "transom_rake_deg": _null("Pirate is an R-boat with a canoe stern"),
            "transom_plan_shape": _null("no transom"),
            "transom_section_shape": _null("no transom"),
            "transom_deck_camber_m": _null("no transom"),
            "transom_corner_radius_m": _null("no transom"),
            "run_angle_at_ap_deg": _null("offset spacing is too coarse for a reliable AP tangent"),
            "buttock_angle_at_ap_deg": _null("offset spacing is too coarse for a reliable AP buttock tangent"),
            "notes": "HAER WA-187 table of offsets. Profile radius from a circle fit is reported only as a coarse check.",
        },
        "scale_to_10_80_lwl": scale,
        "lwl_z_m": lwl_z,
    }


def measure_kathleen_ends(path: str | Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    stations = data["stations_native_bow0"]
    # Native 0 is the bow. Rabbet heights averaged port/starboard.
    def _avg(pair):
        vals = [_parse_fie(v) for v in pair if v is not None]
        vals = [v for v in vals if v is not None]
        return None if not vals else float(sum(vals) / len(vals))

    rabbets = [_avg(st["rabbet_h"]) for st in stations]
    fwl = float(data["fwl_height_in"]) * 0.0254
    rake = None
    if rabbets[0] is not None and rabbets[1] is not None:
        # Native stations are equally spaced along LOA; spacing is not recorded
        # as x in this transcription. Rake needs x, so leave it unmeasured.
        rake = None
    return {
        "hull_id": "haer-ca-2299-kathleen",
        "source": data["source"],
        "license": data["license"],
        "bow": {
            "stem_rake_from_vertical_deg": _null(
                "the committed transcription records rabbet heights but not native station x"
            ),
            "forefoot_radius_m": _null("native station spacing is not in the transcription, so a profile radius cannot be fitted"),
            "rocker_meets_stem_x_over_lwl": _null("native station x is not in the transcription"),
            "forefoot_height_above_canoe_bottom_m": _val(
                None
                if rabbets[0] is None or all(v is None for v in rabbets)
                else float(rabbets[0] - min(v for v in rabbets if v is not None)),
                "m",
                "rabbet heights incomplete",
            ),
            "dwl_entry_half_angle_deg": _null("FWL offsets at native station 0 exist, but station x is missing"),
            "dwl_curvature_near_bow_1_m": _null("station x is missing"),
            "forward_stations": _null("use committed sections.json; intermediate 95% cuts are not tabulated"),
        },
        "stern": {
            "stern_type": "canoe_or_counter",
            "transom_immersion_m": _null("HAER note 6 places station 10 at the horn-timber / FWL intersection, not a transom"),
            "transom_beam_over_bwl": _null("no transom recorded"),
            "transom_rake_deg": _null("no transom recorded"),
            "transom_plan_shape": _null("no transom recorded"),
            "transom_section_shape": _null("no transom recorded"),
            "transom_deck_camber_m": _null("body plan does not record deck camber"),
            "transom_corner_radius_m": _null("no transom recorded"),
            "run_angle_at_ap_deg": _null("station x is missing"),
            "buttock_angle_at_ap_deg": _null("station x is missing"),
            "notes": data.get("notes", ""),
        },
        "fwl_z_m": fwl,
    }


def load_ends(path: str | Path | None = None) -> dict[str, Any]:
    data_path = Path(path) if path is not None else ENDS_PATH
    return json.loads(data_path.read_text(encoding="utf-8"))


def load_modern_ends(path: str | Path | None = None) -> dict[str, Any]:
    """Modern 37-42 ft ends table. Numbers only; source drawings are not stored."""
    data_path = Path(path) if path is not None else MODERN_ENDS_PATH
    return json.loads(data_path.read_text(encoding="utf-8"))


def load_end_sections(path: str | Path | None = None) -> dict[str, Any]:
    """ND41 and YD-41 end-section descriptors. Numbers only; drawings are not stored."""
    data_path = Path(path) if path is not None else END_SECTIONS_PATH
    return json.loads(data_path.read_text(encoding="utf-8"))


def family_end_values(family_hull_ids: list[str], getter) -> list[float]:
    payload = load_ends()
    by_id = {row["hull_id"]: row for row in payload["hulls"]}
    values = []
    for hull_id in family_hull_ids:
        row = by_id.get(hull_id)
        if row is None:
            continue
        item = getter(row)
        if isinstance(item, dict) and item.get("value") is not None:
            values.append(float(item["value"]))
        elif isinstance(item, (int, float)):
            values.append(float(item))
    return values
