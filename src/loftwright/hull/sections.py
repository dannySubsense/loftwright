"""Family-driven half-section curves for the classical loft.

Each station is one continuous curve from keel to sheer. The default loft
uses the mean recorded station of the chosen family, fitted to the local
keel, waterline, deck, and sheer. A deadrise change warps that same curve,
so the handle range stays continuous. The tangent schedule is the path used
when a caller supplies explicit handles. Family blending is deferred.

A straight deadrise run is allowed. The performance-cruiser relatives used
here do not keep one: curvature starts at the keel and the turn runs through
the waterline.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
import math

import numpy as np

from loftwright.precedent_sections.loader import load_precedent_sections

DEFAULT_SECTION_FAMILY = "modern_performance_cruiser"
FAMILY_LWL_M = 10.0
N_SCHEDULE = 81
N_SECTION = 97


@dataclass(frozen=True)
class SectionHandles:
    """Designer handles for one half-section."""

    deadrise_deg: float
    bilge_radius_m: float
    turn_girth_m: float
    turn_z_over_depth: float
    flare_dwl_deg: float
    flare_sheer_deg: float
    hollow_garboard: bool = False


@dataclass(frozen=True)
class FamilyStationSchedule:
    """Mean family tangent schedule and handles at one LWL station."""

    station: int
    girth_frac: tuple[float, ...]
    theta_rad: tuple[float, ...]
    handles: SectionHandles
    y_wl_over_bwl: float
    depth_over_tc: float
    freeboard_over_tc: float


def _as_yz(
    station: dict | list[float] | np.ndarray,
    z: list[float] | np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    if z is None:
        y = np.asarray(station["half_breadth_m"], dtype=np.float64)  # type: ignore[index]
        z_arr = np.asarray(station["z_m"], dtype=np.float64)  # type: ignore[index]
    else:
        y = np.asarray(station, dtype=np.float64)
        z_arr = np.asarray(z, dtype=np.float64)
    z = z_arr
    if z[-1] < z[0]:
        y, z = y[::-1], z[::-1]
    keep = np.ones(len(z), dtype=bool)
    keep[1:] = np.hypot(np.diff(y), np.diff(z)) > 1e-9
    return y[keep], z[keep]


def _girth(y: np.ndarray, z: np.ndarray) -> np.ndarray:
    ds = np.hypot(np.diff(y), np.diff(z))
    return np.concatenate([[0.0], np.cumsum(ds)])


def resample_arc_length(
    y: np.ndarray,
    z: np.ndarray,
    n: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Resample a half-section to ``n`` points equally spaced in arc length."""
    s = _girth(y, z)
    if float(s[-1]) <= 1e-12 or n < 2:
        return np.array(y, dtype=np.float64), np.array(z, dtype=np.float64), s
    grid = np.linspace(0.0, float(s[-1]), n)
    return np.interp(grid, s, y), np.interp(grid, s, z), grid


def _centripetal_catmull_rom(
    y: np.ndarray,
    z: np.ndarray,
    n_per: int = 8,
) -> tuple[np.ndarray, np.ndarray]:
    """Open centripetal Catmull-Rom. Endpoints are reflected, never looped."""
    pts = np.column_stack([np.asarray(y, dtype=np.float64), np.asarray(z, dtype=np.float64)])
    if len(pts) < 2:
        return pts[:, 0], pts[:, 1]
    start = 2.0 * pts[0] - pts[1]
    end = 2.0 * pts[-1] - pts[-2]
    ext = np.vstack([start, pts, end])
    out = [pts[0]]
    alpha = 0.5
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        t0 = 0.0
        t1 = t0 + max(float(np.linalg.norm(p1 - p0)), 1e-12) ** alpha
        t2 = t1 + max(float(np.linalg.norm(p2 - p1)), 1e-12) ** alpha
        t3 = t2 + max(float(np.linalg.norm(p3 - p2)), 1e-12) ** alpha
        for k in range(1, n_per + 1):
            t = t1 + (t2 - t1) * (k / n_per)
            a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
            a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
            a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
            b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
            b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
            c = (t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2
            out.append(c)
    arr = np.asarray(out, dtype=np.float64)
    return arr[:, 0], arr[:, 1]


def curvature_along_arc_length(
    half_breadth: list[float] | np.ndarray,
    z: list[float] | np.ndarray,
    *,
    n: int = 161,
    smooth: int = 5,
) -> tuple[np.ndarray, np.ndarray]:
    """Signed curvature from a centripetal spline on arc-length samples.

    The raw offsets are first resampled to equal girth. A non-looping
    centripetal Catmull-Rom is then fitted, resampled again, and curvature
    is taken from the tangent angle.
    """
    y, zz = _as_yz(half_breadth, z)
    y, zz, _ = resample_arc_length(y, zz, max(n, 41))
    y, zz = _centripetal_catmull_rom(y, zz, n_per=6)
    y, zz, s = resample_arc_length(y, zz, n)
    if float(s[-1]) <= 1e-12 or len(s) < 5:
        return s, np.zeros_like(s)
    # Curvature from a baseline of several samples. Adjacent spline samples
    # pick up the C1 knot jumps; a longer baseline reads the arc.
    span = max(4, n // 40)
    kappa = np.zeros_like(s)
    for i in range(span, len(s) - span):
        x1, y1 = float(y[i - span]), float(zz[i - span])
        x2, y2 = float(y[i]), float(zz[i])
        x3, y3 = float(y[i + span]), float(zz[i + span])
        a = math.hypot(x2 - x1, y2 - y1)
        b = math.hypot(x3 - x2, y3 - y2)
        c = math.hypot(x3 - x1, y3 - y1)
        area2 = (x2 - x1) * (y3 - y1) - (y2 - y1) * (x3 - x1)
        if a * b * c <= 1e-16:
            continue
        kappa[i] = 2.0 * area2 / (a * b * c)
    kappa[:span] = kappa[span]
    kappa[-span:] = kappa[-span - 1]
    if smooth >= 3 and smooth % 2 == 1 and len(kappa) >= smooth:
        kernel = np.ones(smooth, dtype=np.float64) / float(smooth)
        kappa = np.convolve(kappa, kernel, mode="same")
    return s, kappa


def _theta_along_girth(y: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    s = _girth(y, z)
    dy = np.gradient(y, s)
    dz = np.gradient(z, s)
    theta = np.arctan2(dy, dz)
    return s, theta


def _sample_theta(station: dict, n: int = N_SCHEDULE) -> tuple[np.ndarray, np.ndarray]:
    y, z = _as_yz(station)
    y, z, s = resample_arc_length(y, z, max(n, 81))
    if float(s[-1]) <= 1e-9:
        frac = np.linspace(0.0, 1.0, n)
        return frac, np.full(n, 0.5 * math.pi)
    _, theta = _theta_along_girth(y, z)
    frac = s / s[-1]
    grid = np.linspace(0.0, 1.0, n)
    return grid, np.interp(grid, frac, theta)


def _angle_from_vertical(y: np.ndarray, z: np.ndarray, z_query: float) -> float:
    for i in range(len(z) - 1):
        if (z[i] - z_query) * (z[i + 1] - z_query) <= 0.0 and z[i] != z[i + 1]:
            dy = float(y[i + 1] - y[i])
            dz = float(z[i + 1] - z[i])
            return float(np.degrees(np.arctan2(dy, dz)))
    dy = float(y[-1] - y[-2])
    dz = float(z[-1] - z[-2])
    return float(np.degrees(np.arctan2(dy, dz if abs(dz) > 1e-12 else 1e-12)))


def _handles_from_station(station: dict, scale: float) -> SectionHandles:
    """Handles from an arc-length resample, not from the raw offset spacing."""
    y, z = _as_yz(station)
    y, z, s = resample_arc_length(y, z, 161)
    _, kappa = curvature_along_arc_length(y, z, n=161, smooth=5)
    abs_k = np.abs(kappa)
    depth = max(-float(np.min(z)), 1e-6)
    bilge = z <= max(0.20 * depth, 0.08)
    if int(np.count_nonzero(bilge)) < 3:
        bilge = np.ones(len(z), dtype=bool)
    band = np.flatnonzero(bilge)
    turn_i = int(band[int(np.argmax(abs_k[band]))])
    peak = float(abs_k[turn_i])
    radius = 1.0e6 if peak <= 1e-9 else 1.0 / peak
    half = 0.5 * peak
    left = turn_i
    while left > 0 and abs_k[left - 1] >= half:
        left -= 1
    right = turn_i
    while right < len(abs_k) - 1 and abs_k[right + 1] >= half:
        right += 1
    dy0 = float(y[1] - y[0])
    dz0 = float(z[1] - z[0])
    deadrise = float(np.degrees(np.arctan2(dz0, dy0 if abs(dy0) > 1e-12 else 1e-12)))
    smooth = kappa
    thresh = 0.15 * float(np.max(np.abs(smooth))) if float(np.max(np.abs(smooth))) > 0 else 0.0
    signs = np.sign(smooth)
    signs[np.abs(smooth) < thresh] = 0.0
    nonzero = signs[signs != 0.0]
    changes = int(np.count_nonzero(np.diff(nonzero))) if len(nonzero) > 1 else 0
    return SectionHandles(
        deadrise_deg=deadrise,
        bilge_radius_m=float(radius) * scale,
        turn_girth_m=float(s[right] - s[left]) * scale,
        turn_z_over_depth=float(z[turn_i] / depth),
        flare_dwl_deg=_angle_from_vertical(y, z, 0.0),
        flare_sheer_deg=_angle_from_vertical(y, z, float(z[-1])),
        hollow_garboard=changes > 0,
    )


def _mean_handles(items: list[SectionHandles]) -> SectionHandles:
    n = max(len(items), 1)
    return SectionHandles(
        deadrise_deg=sum(item.deadrise_deg for item in items) / n,
        bilge_radius_m=sum(item.bilge_radius_m for item in items) / n,
        turn_girth_m=sum(item.turn_girth_m for item in items) / n,
        turn_z_over_depth=sum(item.turn_z_over_depth for item in items) / n,
        flare_dwl_deg=sum(item.flare_dwl_deg for item in items) / n,
        flare_sheer_deg=sum(item.flare_sheer_deg for item in items) / n,
        hollow_garboard=any(item.hollow_garboard for item in items),
    )


@lru_cache(maxsize=16)
def family_station_schedules(family: str, lwl_m: float = FAMILY_LWL_M) -> tuple[FamilyStationSchedule, ...]:
    """Return the mean tangent schedule of ``family`` at stations 0..10."""
    hulls = [hull for hull in load_precedent_sections() if hull.family == family]
    if not hulls:
        known = sorted({hull.family for hull in load_precedent_sections()})
        raise ValueError(f"unknown section family {family!r}; known: {known}")
    scale = float(lwl_m) / FAMILY_LWL_M
    out: list[FamilyStationSchedule] = []
    grid = np.linspace(0.0, 1.0, N_SCHEDULE)
    for station_id in range(11):
        thetas = []
        handles = []
        y_wl_ratios = []
        depth_ratios = []
        freeboard_ratios = []
        for hull in hulls:
            station = hull.stations[station_id]
            _, theta = _sample_theta(station)
            thetas.append(theta)
            handles.append(_handles_from_station(station, scale=1.0))
            y = np.asarray(station["half_breadth_m"], dtype=np.float64)
            z = np.asarray(station["z_m"], dtype=np.float64)
            depth = max(-float(np.min(z)), 1e-6)
            hits = np.where(z >= 0.0)[0]
            y_wl = float(y[int(hits[0])]) if len(hits) else float(np.max(y))
            y_wl_ratios.append(y_wl / max(hull.bwl_m, 1e-9))
            depth_ratios.append(depth / max(hull.tc_m, 1e-9))
            freeboard_ratios.append(max(float(np.max(z)), 0.0) / max(hull.tc_m, 1e-9))
        mean_theta = np.mean(np.vstack(thetas), axis=0)
        mean_h = _mean_handles(handles)
        scaled = replace(
            mean_h,
            bilge_radius_m=mean_h.bilge_radius_m * scale,
            turn_girth_m=mean_h.turn_girth_m * scale,
        )
        out.append(
            FamilyStationSchedule(
                station=station_id,
                girth_frac=tuple(float(v) for v in grid),
                theta_rad=tuple(float(v) for v in mean_theta),
                handles=scaled,
                y_wl_over_bwl=float(np.mean(y_wl_ratios)),
                depth_over_tc=float(np.mean(depth_ratios)),
                freeboard_over_tc=float(np.mean(freeboard_ratios)),
            )
        )
    return tuple(out)


def available_section_families() -> tuple[str, ...]:
    return tuple(sorted({hull.family for hull in load_precedent_sections()}))


@lru_cache(maxsize=16)
def family_mean_sections(
    family: str,
    lwl_m: float = FAMILY_LWL_M,
    hull_id: str | None = None,
) -> tuple[tuple[tuple[float, ...], tuple[float, ...]], ...]:
    """Family half-sections scaled to ``lwl_m``. ``hull_id`` selects one hull; otherwise the family mean."""
    hulls = [hull for hull in load_precedent_sections() if hull.family == family]
    if hull_id is not None:
        hulls = [hull for hull in hulls if hull.hull_id == hull_id]
    if not hulls:
        raise ValueError(f"unknown section family {family!r}")
    n = N_SECTION
    out = []
    for station in range(11):
        curves = []
        for hull in hulls:
            scale = float(lwl_m) / float(hull.lwl_m)
            y = np.asarray(hull.stations[station]["half_breadth_m"], dtype=np.float64) * scale
            z = np.asarray(hull.stations[station]["z_m"], dtype=np.float64) * scale
            s = _girth(y, z)
            grid = np.linspace(0.0, float(s[-1]), n)
            curves.append((np.interp(grid, s, y), np.interp(grid, s, z)))
        y = np.mean([curve[0] for curve in curves], axis=0)
        z = np.mean([curve[1] for curve in curves], axis=0)
        out.append((tuple(float(v) for v in y), tuple(float(v) for v in z)))
    return tuple(out)


def mean_family_section(
    xi: float,
    *,
    family: str = DEFAULT_SECTION_FAMILY,
    blend_family: str | None = None,
    blend: float = 0.0,
    lwl_m: float = 10.8,
    hull_id: str | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Interpolate the mean family half-section at LWL fraction ``xi``."""
    def _at(name: str) -> tuple[np.ndarray, np.ndarray]:
        tables = family_mean_sections(name, lwl_m=float(lwl_m), hull_id=hull_id)
        x = min(1.0, max(0.0, float(xi))) * 10.0
        # Station 0 on the Delft relatives is a closed cut. Use station 1
        # as the aft shape and let the local beam and draft set the ending.
        if x < 1.0:
            x = 1.0
        i0 = int(math.floor(x))
        i1 = min(10, i0 + 1)
        t = x - i0
        y = (1.0 - t) * np.asarray(tables[i0][0]) + t * np.asarray(tables[i1][0])
        z = (1.0 - t) * np.asarray(tables[i0][1]) + t * np.asarray(tables[i1][1])
        return y, z

    y, z = _at(family)
    if blend_family and blend > 0.0:
        raise ValueError(
            "family blending is deferred until blended sections stay fair"
        )
    return y, z


def _warp_deadrise(y: np.ndarray, z: np.ndarray, delta_deg: float) -> tuple[np.ndarray, np.ndarray]:
    """Steepen or flatten the floor by ``delta_deg``, fading out at the DWL."""
    y = np.array(y, dtype=np.float64, copy=True)
    z = np.array(z, dtype=np.float64, copy=True)
    depth = max(0.0 - float(z[0]), 1e-9)
    weight = np.clip((0.0 - z) / depth, 0.0, 1.0)
    weight = weight * weight * (3.0 - 2.0 * weight)
    z_sheer = float(z[-1])
    z = z + y * math.tan(math.radians(float(delta_deg))) * weight
    for i in range(1, len(z)):
        z[i] = max(float(z[i]), float(z[i - 1]))
    z[-1] = z_sheer
    return y, z


def _fit_family_curve(
    y: np.ndarray,
    z: np.ndarray,
    z_k: float,
    z_s: float,
    y_wl: float,
    y_deck: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Place a family curve on the local keel, waterline, deck, and sheer."""
    y = np.array(y, dtype=np.float64, copy=True)
    z = np.array(z, dtype=np.float64, copy=True)
    hits = np.flatnonzero(z >= -1e-12)
    iwl = int(hits[0]) if len(hits) else len(z) - 1
    y_wl_f = max(float(y[iwl]), 1e-9)
    # Keep the immersed family curve. A uniform beam scale preserves the
    # bilge; the keel is landed by a correction that fades out at the DWL.
    scale = y_wl / y_wl_f if y_wl > 1e-9 else 1.0
    y *= scale
    z *= scale
    wet = z <= 1e-12
    if np.any(wet):
        z_k_now = float(z[0])
        weight = np.clip((0.0 - z) / max(0.0 - z_k_now, 1e-9), 0.0, 1.0)
        z = np.where(wet, z + weight * (z_k - z_k_now), z)
    dry = z > 1e-12
    if np.any(dry):
        z_s_now = max(float(z[-1]), 1e-9)
        z[dry] = z[dry] * (z_s / z_s_now)
        y_deck_now = float(y[-1])
        t = np.clip(z[dry] / max(z_s, 1e-9), 0.0, 1.0)
        y[dry] = y[dry] + t * (y_deck - y_deck_now)
    y[0] = 0.0
    z[0] = z_k
    y[-1] = y_deck
    z[-1] = z_s
    for i in range(1, len(y)):
        y[i] = max(float(y[i]), float(y[i - 1]))
        z[i] = max(float(z[i]), float(z[i - 1]))
    y[-1] = y_deck
    z[-1] = z_s
    return y, z


def blend_handles(a: SectionHandles, b: SectionHandles, t: float) -> SectionHandles:
    w = min(1.0, max(0.0, float(t)))
    return SectionHandles(
        deadrise_deg=(1.0 - w) * a.deadrise_deg + w * b.deadrise_deg,
        bilge_radius_m=(1.0 - w) * a.bilge_radius_m + w * b.bilge_radius_m,
        turn_girth_m=(1.0 - w) * a.turn_girth_m + w * b.turn_girth_m,
        turn_z_over_depth=(1.0 - w) * a.turn_z_over_depth + w * b.turn_z_over_depth,
        flare_dwl_deg=(1.0 - w) * a.flare_dwl_deg + w * b.flare_dwl_deg,
        flare_sheer_deg=(1.0 - w) * a.flare_sheer_deg + w * b.flare_sheer_deg,
        hollow_garboard=a.hollow_garboard if w < 0.5 else b.hollow_garboard,
    )


def _interp_schedule(
    family: str,
    xi: float,
    lwl_m: float,
) -> tuple[np.ndarray, np.ndarray, SectionHandles]:
    tables = family_station_schedules(family, lwl_m=FAMILY_LWL_M)
    x = min(1.0, max(0.0, float(xi))) * 10.0
    i0 = int(math.floor(x))
    i1 = min(10, i0 + 1)
    t = x - i0
    a = tables[i0]
    b = tables[i1]
    frac = np.asarray(a.girth_frac, dtype=np.float64)
    theta = (1.0 - t) * np.asarray(a.theta_rad) + t * np.asarray(b.theta_rad)
    handles = blend_handles(a.handles, b.handles, t)
    scale = float(lwl_m) / FAMILY_LWL_M
    handles = replace(
        handles,
        bilge_radius_m=handles.bilge_radius_m * scale,
        turn_girth_m=handles.turn_girth_m * scale,
    )
    return frac, theta, handles


def station_handles(
    xi: float,
    *,
    family: str = DEFAULT_SECTION_FAMILY,
    blend_family: str | None = None,
    blend: float = 0.0,
    lwl_m: float = 10.8,
    overrides: SectionHandles | None = None,
) -> SectionHandles:
    """Handles at LWL fraction ``xi`` for one family or the family mean."""
    if blend_family and blend > 0.0:
        raise ValueError(
            "family blending is deferred until blended sections stay fair"
        )
    _, _, handles = _interp_schedule(family, xi, lwl_m)
    if overrides is not None:
        handles = overrides
    return handles


def _apply_handle_warp(
    frac: np.ndarray,
    theta: np.ndarray,
    base: SectionHandles,
    target: SectionHandles,
) -> np.ndarray:
    """Warp a family tangent schedule toward the requested handles."""
    out = np.array(theta, dtype=np.float64, copy=True)
    # Deadrise: rotate the keel tangent and ease the correction out by mid-girth.
    d_keel = math.radians((90.0 - target.deadrise_deg) - (90.0 - base.deadrise_deg))
    keel_w = np.clip(1.0 - frac / 0.35, 0.0, 1.0)
    keel_w = keel_w * keel_w * (3.0 - 2.0 * keel_w)
    out = out + d_keel * keel_w

    # Waterline and sheer flare: pin the tangent at those girth fractions.
    # DWL sits near the curvature peak on this family, around 0.55-0.62 girth.
    wl_frac = 0.58
    d_wl = math.radians(target.flare_dwl_deg - base.flare_dwl_deg)
    wl_w = np.exp(-0.5 * ((frac - wl_frac) / 0.12) ** 2)
    out = out + d_wl * wl_w
    d_sh = math.radians(target.flare_sheer_deg - base.flare_sheer_deg)
    sh_w = np.clip((frac - 0.72) / 0.28, 0.0, 1.0)
    sh_w = sh_w * sh_w * (3.0 - 2.0 * sh_w)
    out = out + d_sh * sh_w

    # Radius / girth: scale the turning rate around the peak.
    if base.bilge_radius_m > 1e-6 and target.bilge_radius_m > 1e-6:
        peak_scale = base.bilge_radius_m / target.bilge_radius_m
        girth_scale = target.turn_girth_m / max(base.turn_girth_m, 1e-6)
        # Convert theta slope change into a local theta offset about the peak.
        peak_frac = float(frac[int(np.argmax(np.abs(np.gradient(out, frac))))])
        width = 0.18 * max(girth_scale, 0.4)
        bump = np.exp(-0.5 * ((frac - peak_frac) / width) ** 2)
        # Larger radius → slower turn → theta stays higher for longer.
        out = out + (1.0 - peak_scale) * 0.08 * bump
    if target.hollow_garboard and not base.hollow_garboard:
        hollow = np.clip(1.0 - frac / 0.18, 0.0, 1.0)
        out = out + math.radians(8.0) * hollow
    return np.clip(out, math.radians(-5.0), math.radians(95.0))


def _integrate(theta: np.ndarray, girth: float, z_k: float) -> tuple[np.ndarray, np.ndarray]:
    n = len(theta)
    ds = girth / max(n - 1, 1)
    y = np.zeros(n, dtype=np.float64)
    z = np.zeros(n, dtype=np.float64)
    z[0] = z_k
    for i in range(1, n):
        y[i] = y[i - 1] + 0.5 * (math.sin(theta[i]) + math.sin(theta[i - 1])) * ds
        z[i] = z[i - 1] + 0.5 * (math.cos(theta[i]) + math.cos(theta[i - 1])) * ds
    return y, z


def _dwl_half_breadth(y: np.ndarray, z: np.ndarray) -> float | None:
    for i in range(len(z) - 1):
        if z[i] == 0.0:
            return float(y[i])
        if z[i] * z[i + 1] < 0.0:
            t = (0.0 - z[i]) / (z[i + 1] - z[i])
            return float(y[i] + t * (y[i + 1] - y[i]))
    if abs(float(z[-1])) <= 1e-12:
        return float(y[-1])
    return None


def _section_area(y: np.ndarray, z: np.ndarray) -> float:
    immersed = z <= 1e-12
    if int(np.count_nonzero(immersed)) < 2:
        return 0.0
    yy = y[immersed]
    zz = z[immersed]
    order = np.argsort(zz, kind="mergesort")
    trap = getattr(np, "trapezoid", None) or np.trapz
    return float(2.0 * trap(yy[order], zz[order]))


def _smootherstep_arr(t: np.ndarray) -> np.ndarray:
    x = np.clip(t, 0.0, 1.0)
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


def _force_endpoints(
    y: np.ndarray,
    z: np.ndarray,
    z_k: float,
    z_s: float,
    y_wl: float,
    y_deck: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Land the integrated curve on the keel, DWL, and sheer.

    The immersed curve is scaled uniformly in y so the waterline beam is
    met without a local knuckle. The topside then eases onto the deck edge
    with a C2 weight that is zero at the DWL.
    """
    y = np.array(y, dtype=np.float64, copy=True)
    z = np.array(z, dtype=np.float64, copy=True)
    y[0] = 0.0
    z[0] = z_k
    if abs(z[-1] - z_s) > 1e-9 and abs(z[-1] - z_k) > 1e-9:
        z = z_k + (z - z_k) * ((z_s - z_k) / (z[-1] - z_k))
    z[-1] = z_s
    y_now = _dwl_half_breadth(y, z)
    if y_now is not None and y_now > 1e-9 and y_wl > 1e-9:
        y *= y_wl / y_now
    elif y_wl <= 1e-9 and y[-1] > 1e-9:
        y *= max(y_deck, 1e-6) / y[-1]
    # Remap the topside about the DWL so the sheer lands on the deck edge
    # and beam keeps growing. The remap weight is zero at the DWL so the
    # waterline tangent stays continuous.
    if y_deck > 1e-9 and y_wl > 1e-9:
        above = np.flatnonzero(z >= -1e-12)
        if len(above) >= 2:
            span = float(y[above[-1]] - y_wl)
            if abs(span) > 1e-9:
                remapped = y_wl + (y[above] - y_wl) * ((y_deck - y_wl) / span)
                w = _smootherstep_arr(np.maximum(z[above], 0.0) / max(z_s, 1e-6))
                blended = (1.0 - w) * y[above] + w * remapped
                # Blend keeps the DWL tangent. If that blend still overshoots
                # the deck, keep the remapped topside instead of hooking in.
                y[above] = remapped if float(np.max(blended)) > y_deck + 1e-6 else blended
    elif y_deck > 1e-9 and float(y[-1]) > 1e-9:
        y *= y_deck / float(y[-1])
    y[0] = 0.0
    z[0] = z_k
    for i in range(1, len(y)):
        y[i] = max(float(y[i]), float(y[i - 1]))
        z[i] = max(float(z[i]), float(z[i - 1]))
    y[-1] = y_deck if y_deck > 1e-9 else float(y[-1])
    z[-1] = z_s
    y[0] = 0.0
    z[0] = z_k
    if y_deck > 1e-9:
        # A stalled topside reads as a flare knuckle. Carry the last rising
        # slope through to the sheer instead of holding half-breadth fixed.
        stall = None
        for i in range(1, len(y)):
            if z[i] > 0.05 and abs(float(y[i] - y[i - 1])) < 0.0025:
                stall = i - 1
                break
        if stall is not None and stall >= 1 and z[-1] > z[stall] + 1e-6:
            y0 = float(y[stall])
            z0 = float(z[stall])
            for i in range(stall + 1, len(y)):
                t = (float(z[i]) - z0) / (z_s - z0)
                y[i] = y0 + (y_deck - y0) * t
            y[-1] = y_deck
    return y, z


def _choose_girth(theta: np.ndarray, z_k: float, z_s: float) -> float:
    rise = max(z_s - z_k, 1e-4)
    lo = 0.55 * rise
    hi = 4.5 * rise + 1.5
    best = 0.5 * (lo + hi)
    for _ in range(28):
        mid = 0.5 * (lo + hi)
        _, z = _integrate(theta, mid, z_k)
        best = mid
        if z[-1] < z_s:
            lo = mid
        else:
            hi = mid
    return best


def _fullness_warp(y: np.ndarray, z: np.ndarray, amount: float) -> np.ndarray:
    """Push the immersed curve out or in while holding keel and DWL."""
    if abs(amount) < 1e-9:
        return y
    z_k = float(z[0])
    depth = max(-z_k, 1e-6)
    w = np.clip((z - z_k) / depth, 0.0, 1.0)
    bump = np.sin(math.pi * w)
    bump[z > 0.0] = 0.0
    return np.maximum(y * (1.0 + amount * bump), 0.0)


def generate_half_section(
    z_k: float,
    z_s: float,
    y_wl: float,
    y_deck: float,
    *,
    xi: float = 0.5,
    lwl_m: float = 10.8,
    family: str = DEFAULT_SECTION_FAMILY,
    blend_family: str | None = None,
    blend: float = 0.0,
    handles: SectionHandles | None = None,
    target_area: float | None = None,
    deadrise_deg: float | None = None,
) -> np.ndarray:
    """Return one G2 half-section from keel to sheer.

    ``xi`` is the LWL fraction, 0 at the AP and 1 at the FP. Stations outside
    the LWL use the nearest end schedule, compressed to the local depth.
    """
    y_deck = max(float(y_deck), 0.0)
    y_wl = min(max(float(y_wl), 0.0), y_deck if y_deck > 0.0 else max(float(y_wl), 0.0))
    if y_deck <= 1e-9 and abs(z_s - z_k) <= 1e-9:
        return np.array([[0.0, z_k], [0.0, z_s]], dtype=np.float64)

    frac, theta, base = _interp_schedule(family, xi, lwl_m)
    if blend_family and blend > 0.0:
        raise ValueError(
            "family blending is deferred until blended sections stay fair"
        )
    target = handles if handles is not None else base
    if deadrise_deg is not None:
        target = replace(target, deadrise_deg=float(deadrise_deg))
    if handles is None:
        # Default loft: one family curve. Deadrise warps that curve instead of
        # switching to the tangent schedule at a fixed threshold.
        y, z = mean_family_section(
            xi, family=family, blend_family=blend_family, blend=blend, lwl_m=lwl_m
        )
        y, z = _fit_family_curve(y, z, z_k, z_s, y_wl, y_deck)
        delta = float(target.deadrise_deg) - float(base.deadrise_deg)
        if abs(delta) > 1e-9:
            y, z = _warp_deadrise(y, z, delta)
    else:
        theta = _apply_handle_warp(frac, theta, base, target)
        girth = _choose_girth(theta, z_k, z_s)
        y, z = _integrate(theta, girth, z_k)
        y, z = _force_endpoints(y, z, z_k, z_s, y_wl, y_deck)

    dry = z_k >= -1e-6 or y_wl <= 1e-6
    if (not dry) and target_area is not None and target_area > 1e-6:
        best_y = y
        best_z = z
        best_err = abs(_section_area(y, z) - target_area)
        lo, hi = -0.06, 0.08
        for _ in range(14):
            mid = 0.5 * (lo + hi)
            yw = _fullness_warp(y, z, mid)
            yw, zw = _force_endpoints(yw, z, z_k, z_s, y_wl, y_deck)
            area = _section_area(yw, zw)
            err = abs(area - target_area)
            if err < best_err:
                best_err = err
                best_y = yw
                best_z = zw
            if area > target_area:
                hi = mid
            else:
                lo = mid
        y, z = best_y, best_z

    if len(y) != N_SECTION:
        s = _girth(y, z)
        grid = np.linspace(0.0, float(s[-1]), N_SECTION)
        y = np.interp(grid, s, y)
        z = np.interp(grid, s, z)
        y, z = _force_endpoints(y, z, z_k, z_s, y_wl, y_deck)
    return np.column_stack([y, z])
