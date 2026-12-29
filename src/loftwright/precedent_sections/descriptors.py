"""Deterministic half-section shape descriptors.

Coordinates follow the hull convention: half-breadth ``y`` is positive to port,
``z`` is positive up, and the design waterline is ``z = 0``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np


@dataclass(frozen=True)
class SectionDescriptors:
    """Shape numbers for one half-section polyline from keel to sheer."""

    deadrise_deg: float
    max_curvature_per_m: float
    max_curvature_girth_frac: float
    curvature_spike_ratio: float
    bilge_slackness: float
    flare_dwl_deg: float
    flare_sheer_deg: float
    curvature_sign_changes: int
    section_area_coeff: float
    local_beam_m: float
    local_depth_m: float
    local_beam_over_depth: float
    turn_z_m: float
    turn_z_over_depth: float
    turn_above_dwl: bool
    min_bilge_radius_m: float
    turn_girth_m: float
    turn_girth_frac: float
    n_points: int

    def to_dict(self) -> dict[str, float | int]:
        return asdict(self)


def _as_arrays(half_breadth: list[float] | np.ndarray, z: list[float] | np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    y = np.asarray(half_breadth, dtype=np.float64)
    zz = np.asarray(z, dtype=np.float64)
    if y.shape != zz.shape or y.ndim != 1 or len(y) < 4:
        raise ValueError("half-section needs at least 4 matching y/z samples")
    # Keep keel-to-sheer order. Sorting by z would erase hollow garboards
    # and reverse-curvature wineglass sections.
    if zz[-1] < zz[0]:
        y, zz = y[::-1], zz[::-1]
    keep = np.ones(len(zz), dtype=bool)
    keep[1:] = np.hypot(np.diff(y), np.diff(zz)) > 1e-9
    return y[keep], zz[keep]


def _girth(y: np.ndarray, z: np.ndarray) -> np.ndarray:
    ds = np.hypot(np.diff(y), np.diff(z))
    return np.concatenate([[0.0], np.cumsum(ds)])


def signed_curvature_along_girth(
    half_breadth: list[float] | np.ndarray,
    z: list[float] | np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Return girth ``s`` and signed curvature for one half-section."""
    y, zz = _as_arrays(half_breadth, z)
    s = _girth(y, zz)
    return s, _signed_curvature(y, zz, s)


def _signed_curvature(y: np.ndarray, z: np.ndarray, s: np.ndarray) -> np.ndarray:
    """Signed curvature from finite differences of the tangent angle."""
    dy = np.gradient(y, s)
    dz = np.gradient(z, s)
    theta = np.arctan2(dy, dz)
    dtheta = np.gradient(np.unwrap(theta), s)
    return dtheta


def _polyline_crossings(y: np.ndarray, z: np.ndarray, z_query: float) -> list[tuple[int, float, float]]:
    hits: list[tuple[int, float, float]] = []
    for i in range(len(z) - 1):
        z0 = float(z[i] - z_query)
        z1 = float(z[i + 1] - z_query)
        if z0 == 0.0:
            hits.append((i, float(y[i]), float(z[i])))
        elif z0 * z1 < 0.0:
            t = z0 / (z0 - z1)
            hits.append((i, float(y[i] + t * (y[i + 1] - y[i])), float(z_query)))
    if abs(float(z[-1] - z_query)) <= 1e-12:
        hits.append((len(z) - 2, float(y[-1]), float(z[-1])))
    return hits


def _angle_from_vertical(y: np.ndarray, z: np.ndarray, z_query: float) -> float:
    """Flare: degrees from vertical, positive when half-breadth grows upward."""
    hits = _polyline_crossings(y, z, z_query)
    if hits:
        i, _, _ = hits[-1]
        i1 = min(i + 1, len(z) - 1)
        dy = float(y[i1] - y[i])
        dz = float(z[i1] - z[i])
    elif z_query <= float(np.min(z)):
        dy = float(y[1] - y[0])
        dz = float(z[1] - z[0])
    else:
        dy = float(y[-1] - y[-2])
        dz = float(z[-1] - z[-2])
    if abs(dz) < 1e-12 and abs(dy) < 1e-12:
        return 0.0
    return float(np.degrees(np.arctan2(dy, dz)))


def _immersed_half_area(y: np.ndarray, z: np.ndarray, z_dwl: float) -> tuple[float, float, float]:
    """Return immersed half-area, waterline half-breadth, and local depth."""
    keel_z = float(np.min(z))
    depth = float(z_dwl - keel_z)
    hits = _polyline_crossings(y, z, z_dwl)
    y_wl = float(hits[-1][1]) if hits else float(y[int(np.argmin(np.abs(z - z_dwl)))])
    # Clip the polyline at the DWL, then close to the centreline with shoelace.
    pts: list[tuple[float, float]] = []
    for i in range(len(z)):
        if z[i] <= z_dwl + 1e-12:
            pts.append((float(y[i]), float(z[i])))
        if i < len(z) - 1 and (z[i] - z_dwl) * (z[i + 1] - z_dwl) < 0.0:
            t = (z_dwl - z[i]) / (z[i + 1] - z[i])
            pts.append((float(y[i] + t * (y[i + 1] - y[i])), float(z_dwl)))
    if len(pts) < 2 or depth <= 1e-9 or y_wl <= 1e-9:
        return 0.0, y_wl, depth
    poly = pts + [(0.0, pts[-1][1]), (0.0, pts[0][1])]
    area = 0.0
    for i in range(len(poly) - 1):
        area += poly[i][0] * poly[i + 1][1] - poly[i + 1][0] * poly[i][1]
    return abs(area) * 0.5, y_wl, depth


def describe_half_section(
    half_breadth: list[float] | np.ndarray,
    z: list[float] | np.ndarray,
    *,
    z_dwl: float = 0.0,
) -> SectionDescriptors:
    """Compute bilge, flare, and curvature descriptors for one half-section."""
    y, zz = _as_arrays(half_breadth, z)
    s = _girth(y, zz)
    if float(s[-1]) <= 1e-9:
        raise ValueError("half-section has zero girth")
    kappa = _signed_curvature(y, zz, s)
    abs_k = np.abs(kappa)
    peak_i = int(np.argmax(abs_k))
    median_k = float(np.median(abs_k))
    spike = float(abs_k[peak_i] / median_k) if median_k > 1e-12 else float("inf")

    # Deadrise of the canoe-body floor. A wineglass keel side is nearly vertical;
    # skip that short centreline run and measure the first garboard segment.
    i0 = 0
    while i0 < len(y) - 2 and y[i0 + 1] < 0.04 * max(float(np.max(y)), 1e-6):
        dy_k = float(y[i0 + 1] - y[i0])
        dz_k = float(zz[i0 + 1] - zz[i0])
        if abs(dy_k) > 1e-9 and abs(dz_k / dy_k) < 4.0:
            break
        i0 += 1
    dy0 = float(y[i0 + 1] - y[i0])
    dz0 = float(zz[i0 + 1] - zz[i0])
    deadrise = float(np.degrees(np.arctan2(dz0, dy0 if abs(dy0) > 1e-12 else 1e-12)))

    area, y_wl, depth = _immersed_half_area(y, zz, z_dwl)
    if depth <= 1e-9 or y_wl <= 1e-9:
        area_coeff = 0.0
    else:
        area_coeff = area / (y_wl * depth)

    # Sign changes of smoothed curvature, ignoring tiny numerical wiggles.
    smooth = np.convolve(kappa, np.ones(3) / 3.0, mode="same")
    thresh = 0.15 * float(np.max(np.abs(smooth))) if float(np.max(np.abs(smooth))) > 0 else 0.0
    signs = np.sign(smooth)
    signs[np.abs(smooth) < thresh] = 0.0
    nonzero = signs[signs != 0.0]
    changes = int(np.count_nonzero(np.diff(nonzero))) if len(nonzero) > 1 else 0

    # Bilge turn: peak curvature from the keel up to a short band above the DWL.
    # A straight deadrise is legitimate; the diagnostic is how tight and how
    # short the turn is, and whether that turn sits near or above the waterline.
    bilge_band = zz <= z_dwl + max(0.20 * max(depth, 1e-6), 0.08)
    if int(np.count_nonzero(bilge_band)) < 3:
        bilge_band = np.ones(len(zz), dtype=bool)
    band_idx = np.flatnonzero(bilge_band)
    turn_i = int(band_idx[int(np.argmax(abs_k[band_idx]))])
    peak_turn = float(abs_k[turn_i])
    radius = float("inf") if peak_turn <= 1e-9 else 1.0 / peak_turn
    half = 0.5 * peak_turn
    left = turn_i
    while left > 0 and abs_k[left - 1] >= half:
        left -= 1
    right = turn_i
    while right < len(abs_k) - 1 and abs_k[right + 1] >= half:
        right += 1
    turn_girth = float(s[right] - s[left])
    turn_z = float(zz[turn_i])
    local_beam = 2.0 * y_wl

    return SectionDescriptors(
        deadrise_deg=deadrise,
        max_curvature_per_m=float(abs_k[peak_i]),
        max_curvature_girth_frac=float(s[peak_i] / s[-1]),
        curvature_spike_ratio=spike,
        bilge_slackness=float(area_coeff),
        flare_dwl_deg=_angle_from_vertical(y, zz, z_dwl),
        flare_sheer_deg=_angle_from_vertical(y, zz, float(zz[-1])),
        curvature_sign_changes=changes,
        section_area_coeff=float(area_coeff),
        local_beam_m=float(local_beam),
        local_depth_m=float(depth),
        local_beam_over_depth=float(local_beam / depth) if depth > 1e-9 else 0.0,
        turn_z_m=turn_z,
        turn_z_over_depth=float(turn_z / depth) if depth > 1e-9 else 0.0,
        turn_above_dwl=bool(turn_z > z_dwl + 1e-6),
        min_bilge_radius_m=float(radius if np.isfinite(radius) else 1.0e6),
        turn_girth_m=turn_girth,
        turn_girth_frac=float(turn_girth / s[-1]),
        n_points=int(len(y)),
    )


def describe_hull_stations(
    stations: list[dict],
    *,
    bwl_m: float | None = None,
    tc_m: float | None = None,
    cm: float | None = None,
) -> list[dict]:
    """Describe every station dict that contains ``half_breadth_m`` and ``z_m``.

    Hull BWL/Tc and Cm are copied onto each station row when supplied. Station
    beam/depth and immersed fullness remain the local section numbers.
    """
    out = []
    bwl_over_tc = None if bwl_m is None or tc_m is None or tc_m == 0.0 else float(bwl_m) / float(tc_m)
    for st in stations:
        desc = describe_half_section(st["half_breadth_m"], st["z_m"])
        row = {"station": st["station"], **desc.to_dict()}
        if bwl_over_tc is not None:
            row["bwl_over_tc"] = bwl_over_tc
        if cm is not None:
            row["cm"] = float(cm)
        out.append(row)
    return out
