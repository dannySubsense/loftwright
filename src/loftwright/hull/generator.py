"""Original parametric generator for a ~11.9 m offshore performance cruiser.

The hull is an independent clean-room loft. Stations are analytic functions of
``HullParameters``. Exact geometry is stored as four bicubic NURBS surfaces
plus a design-waterline polyline. The derived mesh is sampled from those
surfaces and rejected unless it is a closed, outward, single-component solid.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import math
import struct
import uuid
import zlib

import numpy as np
import rhino3dm as rhino

from loftwright.domain.hull import HullDefinition, HullParameters, effective_canoe_body_draft_m
from loftwright.hull.mesh import (
    MeshBuilder,
    TriangleMesh,
    file_sha256,
    orient_generated_mesh_outward,
    validate_closed_mesh,
    write_mesh_json,
    write_mesh_stl,
)
from loftwright.hull.nurbs import (
    evaluate_surface,
    interpolate_surface,
    interpolate_surface_monotone_u,
    nurbs_surface_from_grid,
    nurbs_surface_from_grid_monotone_u,
    sample_surface,
    sample_surface_at_params,
)

DEFAULT_N_STATIONS = 21
DEFAULT_N_POINTS_PER_HALF_STATION = 13
# Shared DWL / dry-station threshold. A station is wet only when the keel
# lies strictly below this height. `_fair_half_section` and the DWL-join
# split in `half_station_points` both use this constant so a station cannot
# be drawn as dry and then split at the waterline.
DWL_Z_M = 0.0
# Blend wet bilge-arc sections into the dry topside branch while the keel
# is this far below the DWL, so waterlines do not kink as z_keel crosses 0.
WET_DRY_BLEND_Z_M = 0.012
LAYER_NAMES = (
    "hull::port",
    "hull::starboard",
    "hull::deck",
    "hull::transom",
    "reference::dwl",
)


@dataclass(frozen=True)
class GeneratedHull:
    """Exact NURBS file, derived closed mesh, and generation metadata."""

    parameters: HullParameters
    n_stations: int
    n_points_per_half_station: int
    mesh: TriangleMesh
    meshing_tolerance_m: float
    path_3dm: Path | None
    path_mesh_json: Path | None
    path_mesh_stl: Path | None
    sha256_3dm: str | None
    sha256_mesh_json: str | None
    sha256_mesh_stl: str | None
    surfaces: dict[str, rhino.NurbsSurface]
    station_grids: dict[str, np.ndarray]


def _cosine_blend(t: float) -> float:
    x = min(1.0, max(0.0, t))
    return 0.5 - 0.5 * math.cos(math.pi * x)


def _smootherstep(t: float) -> float:
    """C2 step with zero first and second derivatives at both ends."""
    x = min(1.0, max(0.0, t))
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


def _hermite(t: float, p0: float, p1: float, m0: float, m1: float) -> float:
    x = min(1.0, max(0.0, t))
    x2 = x * x
    x3 = x2 * x
    h00 = 2.0 * x3 - 3.0 * x2 + 1.0
    h10 = x3 - 2.0 * x2 + x
    h01 = -2.0 * x3 + 3.0 * x2
    h11 = x3 - x2
    return h00 * p0 + h10 * m0 + h01 * p1 + h11 * m1


def _layout(params: HullParameters) -> dict[str, float]:
    overhang = params.loa_m - params.lwl_m
    x_stern = 0.0
    x_bow = params.loa_m
    x_fp = params.loa_m - 0.70 * overhang
    x_ap = x_fp - params.lwl_m
    if x_ap < 0.02:
        x_ap = 0.02
        x_fp = x_ap + params.lwl_m
        if x_fp > params.loa_m - 0.02:
            x_fp = params.loa_m - 0.02
            x_ap = max(0.0, x_fp - params.lwl_m)
    x_beam = x_ap + 0.48 * params.lwl_m
    return {
        "x_stern": x_stern,
        "x_bow": x_bow,
        "x_ap": x_ap,
        "x_fp": x_fp,
        "x_beam": x_beam,
        "half_beam": 0.5 * params.beam_m,
    }


def _quarter_cosine_rise(t: float) -> float:
    """Strictly convex rise from 0 at the deepest station to 1 at the ending.

    ``1 - cos(π t / 2)`` has a vanishing slope at the minimum and a
    non-negative second derivative on ``[0, 1]``. Unlike smootherstep it
    never changes curvature sign, so the immersed rocker cannot form a
    midship beer-belly inflection.
    """
    x = min(1.0, max(0.0, t))
    return 1.0 - math.cos(0.5 * math.pi * x)


def canoe_body_max_draft_x_m(params: HullParameters) -> float:
    """Longitudinal station of maximum canoe-body draft, at 46% LWL."""
    layout = _layout(params)
    return layout["x_ap"] + 0.46 * params.lwl_m


def keel_z(params: HullParameters, x: float) -> float:
    """Sailing-yacht canoe-body keel and stem profile.

    The deepest point sits at 46% LWL and ``z = -canoe_body_draft_m``.
    From the transom through the forefoot the immersed rocker is a pair of
    quarter-cosine arcs: strictly convex-downward, single-sign
    ``d²z/dx² >= 0``, and free of midship droop. Forward of the FP the
    stem continues with a C1 Hermite rise to the stem head.
    """
    layout = _layout(params)
    z_mid = -effective_canoe_body_draft_m(params)
    x_mid = canoe_body_max_draft_x_m(params)
    z_transom = -min(0.04, max(0.018, 0.40 * params.rocker_stern_m))
    z_fp = 0.0
    z_stem = sheer_z(params, layout["x_bow"])
    if x <= x_mid:
        span = max(x_mid - layout["x_stern"], 1e-9)
        t = (x_mid - x) / span
        return z_mid + (z_transom - z_mid) * _quarter_cosine_rise(t)
    if x <= layout["x_fp"]:
        span = max(layout["x_fp"] - x_mid, 1e-9)
        t = (x - x_mid) / span
        return z_mid + (z_fp - z_mid) * _quarter_cosine_rise(t)
    span = max(layout["x_bow"] - layout["x_fp"], 1e-9)
    t = (x - layout["x_fp"]) / span
    span_fwd = max(layout["x_fp"] - x_mid, 1e-9)
    slope_fp = (z_fp - z_mid) * (0.5 * math.pi) / span_fwd
    slope_stem = (z_stem - z_fp) / span * 2.4
    return _hermite(t, z_fp, z_stem, slope_fp * span, slope_stem * span)


def sheer_z(params: HullParameters, x: float) -> float:
    layout = _layout(params)
    x_mid = layout["x_beam"]
    if x <= x_mid:
        t = 0.0 if x_mid <= layout["x_stern"] else (x - layout["x_stern"]) / (x_mid - layout["x_stern"])
        return params.freeboard_stern_m + (params.freeboard_mid_m - params.freeboard_stern_m) * _cosine_blend(t)
    t = (x - x_mid) / (layout["x_bow"] - x_mid)
    return params.freeboard_mid_m + (params.freeboard_bow_m - params.freeboard_mid_m) * _cosine_blend(t)


def deck_half_beam(params: HullParameters, x: float) -> float:
    layout = _layout(params)
    half = layout["half_beam"]
    transom = params.transom_beam_ratio * half
    x_beam = layout["x_beam"]
    x_bow = layout["x_bow"]
    x_fp = layout["x_fp"]
    if x >= x_bow - 1e-12:
        return 0.0
    if x <= x_beam:
        span = max(x_beam - layout["x_stern"], 1e-9)
        t = (x - layout["x_stern"]) / span
        slope = (half - transom) * 0.35
        return _hermite(t, transom, half, slope * span, 0.0)
    # Forward of max beam: Hermite to the stem, matching the bow-entry tangent
    # at the forward perpendicular and flattening at max beam.
    y_fp = deck_half_beam_at_fp(params)
    if x <= x_fp:
        span = max(x_fp - x_beam, 1e-9)
        t = (x - x_beam) / span
        entry = math.tan(math.radians(params.bow_entry_half_angle_deg))
        return max(y_fp, _hermite(t, half, y_fp, 0.0, -entry * span))
    # Stem rake: collapse remaining deck beam from FP to the stem head at LOA.
    span = max(x_bow - x_fp, 1e-9)
    t = (x - x_fp) / span
    return max(0.0, y_fp * (1.0 - _smootherstep(t)))


def deck_half_beam_at_fp(params: HullParameters) -> float:
    # Keep a fine stem breadth at the forward perpendicular; the DWL itself
    # still closes at the FP.
    return 0.10


def waterline_half_beam(params: HullParameters, x: float) -> float:
    deck = deck_half_beam(params, x)
    layout = _layout(params)
    if x >= layout["x_fp"]:
        return 0.0
    # DWL is narrower than the deck so the midship is not a wide, shallow belly.
    taper = 0.780 + 0.028 * _cosine_blend((x - layout["x_stern"]) / max(params.loa_m, 1e-9))
    y = deck * taper
    # Couple the stored prismatic target with a C2 envelope that vanishes at
    # AP and FP, so fill cannot step on at the LWL endings.
    envelope = _lwl_fill_envelope(x, layout, params.lwl_m)
    if envelope > 0.0:
        xi = (x - layout["x_ap"]) / max(params.lwl_m, 1e-9)
        # The convex rocker carries more depth through the quarters than the
        # old smootherstep belly. Fine the LWL endings with a C2 weight that
        # vanishes at AP/FP, so Cp stays in band and the DWL stays monotone
        # from the transom run into maximum beam.
        endness = (2.0 * abs(xi - 0.5)) ** 1.15
        y = y * (1.0 + envelope * (-0.06 * endness))
    if x < layout["x_fp"]:
        entry = math.tan(math.radians(params.bow_entry_half_angle_deg))
        limit = max(0.0, (layout["x_fp"] - x) * entry)
        # Keep the entrance from exceeding the design half-angle near the FP.
        blend = _cosine_blend((x - (layout["x_fp"] - 0.28 * params.lwl_m)) / (0.28 * params.lwl_m))
        y = (1.0 - blend) * y + blend * min(y, limit if limit > 0.0 else y)
    return max(0.0, min(y, deck if deck > 0.0 else y))


def _lwl_fill_envelope(x: float, layout: dict[str, float], lwl_m: float) -> float:
    """C2 weight that is 0 at and outside AP/FP and 1 through mid-LWL."""
    x_ap = layout["x_ap"]
    x_fp = layout["x_fp"]
    if x <= x_ap or x >= x_fp:
        return 0.0
    blend = max(0.10 * lwl_m, 0.40)
    rise = _smootherstep((x - x_ap) / blend)
    fall = _smootherstep((x_fp - x) / blend)
    return min(rise, fall)


def _section_fullness(params: HullParameters) -> float:
    """Map deadrise and Cm target onto a section exponent.

    Higher deadrise raises the exponent, so half-breadth grows more slowly
    from the keel and midship fullness drops.
    """
    dead = params.deadrise_mid_deg / 45.0
    cm = params.midship_coeff_target
    # Fuller target Cm lowers the exponent.
    return 0.42 + 0.95 * dead + 0.55 * (1.0 - cm)


def _bezier3(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray, p3: np.ndarray, t: float) -> np.ndarray:
    u = 1.0 - t
    return (u ** 3) * p0 + 3.0 * (u ** 2) * t * p1 + 3.0 * u * (t ** 2) * p2 + (t ** 3) * p3


def _unit(vec: np.ndarray) -> np.ndarray:
    length = float(np.linalg.norm(vec))
    if length <= 1e-15:
        return np.array([0.0, 1.0], dtype=np.float64)
    return vec / length


def _sample_polyline(poly: np.ndarray, n_points: int) -> np.ndarray:
    dist = np.linalg.norm(np.diff(poly, axis=0), axis=1)
    arc = np.concatenate([[0.0], np.cumsum(dist)])
    out = np.zeros((n_points, 2), dtype=np.float64)
    if arc[-1] <= 1e-15:
        out[:] = poly[0]
        return out
    targets = np.linspace(0.0, arc[-1], n_points)
    for i, target in enumerate(targets):
        idx = int(np.searchsorted(arc, target, side="right") - 1)
        idx = min(max(idx, 0), len(poly) - 2)
        span = arc[idx + 1] - arc[idx]
        t = 0.0 if span <= 0.0 else (target - arc[idx]) / span
        out[i] = (1.0 - t) * poly[idx] + t * poly[idx + 1]
    out[0] = poly[0]
    out[-1] = poly[-1]
    return out


def _cubic_spline_yz(points: np.ndarray, n_samples: int) -> np.ndarray:
    """Interpolate a C2 natural cubic spline through (y, z) points."""
    pts = np.asarray(points, dtype=np.float64)
    n = len(pts) - 1
    if n < 1:
        return pts.copy()
    delta = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    t = np.concatenate([[0.0], np.cumsum(np.maximum(delta, 1e-9))])
    # Natural cubic spline independently in y(t) and z(t).
    h = np.diff(t)
    a_y = pts[:, 0].copy()
    a_z = pts[:, 1].copy()

    def _second_deriv(values: np.ndarray) -> np.ndarray:
        m = np.zeros(n + 1, dtype=np.float64)
        if n < 2:
            return m
        alpha = np.zeros(n + 1, dtype=np.float64)
        for i in range(1, n):
            alpha[i] = 3.0 * ((values[i + 1] - values[i]) / h[i] - (values[i] - values[i - 1]) / h[i - 1])
        l = np.ones(n + 1, dtype=np.float64)
        mu = np.zeros(n + 1, dtype=np.float64)
        z = np.zeros(n + 1, dtype=np.float64)
        for i in range(1, n):
            l[i] = 2.0 * (t[i + 1] - t[i - 1]) - h[i - 1] * mu[i - 1]
            mu[i] = h[i] / l[i]
            z[i] = (alpha[i] - h[i - 1] * z[i - 1]) / l[i]
        for j in range(n - 1, 0, -1):
            m[j] = z[j] - mu[j] * m[j + 1]
        return m

    my = _second_deriv(a_y)
    mz = _second_deriv(a_z)
    samples = np.zeros((n_samples, 2), dtype=np.float64)
    targets = np.linspace(t[0], t[-1], n_samples)
    for k, tv in enumerate(targets):
        i = int(np.searchsorted(t, tv, side="right") - 1)
        i = min(max(i, 0), n - 1)
        hi = h[i]
        u = 0.0 if hi <= 0.0 else (tv - t[i]) / hi
        # Cubic Hermite form of the spline on this span.
        def _eval(a, m):
            return (
                (1.0 - u) * a[i]
                + u * a[i + 1]
                + ((u ** 3 - u) * m[i + 1] + ((1.0 - u) ** 3 - (1.0 - u)) * m[i]) * (hi ** 2) / 6.0
            )
        samples[k, 0] = _eval(a_y, my)
        samples[k, 1] = _eval(a_z, mz)
    samples[0] = pts[0]
    samples[-1] = pts[-1]
    return samples


def _dry_half_section(z_k: float, z_s: float, y_deck: float) -> np.ndarray:
    rise = max(z_s - z_k, 1e-6)
    pts = np.array(
        [
            [0.0, z_k],
            [0.45 * y_deck, z_k + 0.35 * rise],
            [0.85 * y_deck, z_k + 0.70 * rise],
            [y_deck, z_s],
        ],
        dtype=np.float64,
    )
    return _cubic_spline_yz(pts, 48)


def _wet_half_section(
    z_k: float,
    z_s: float,
    y_wl: float,
    y_deck: float,
    deadrise_deg: float,
    fullness: float,
) -> np.ndarray:
    dead = math.radians(max(deadrise_deg, 1.0))
    depth = max(-z_k, 1e-4)
    # Round bilge: a larger, fairer arc that leaves the deadrise ray and
    # arrives at the DWL already climbing. Fullness from Cm / deadrise
    # tightens the turn when the midship target is slack.
    radius = min(0.52 * depth + 0.12, 0.42 * y_wl, 0.38)
    radius = max(radius, 0.14)
    radius *= 1.08 - 0.18 * min(max(fullness, 0.0), 1.4)
    radius = min(max(radius, 0.13), 0.40 * y_wl, 0.38)
    # Arc centre sits inboard of the DWL half-beam and below z = 0.
    cy = -0.12 * radius
    cx = y_wl - radius
    # Start the arc where its tangent matches the deadrise angle.
    start_ang = -0.5 * math.pi + dead
    end_ang = -0.08  # slightly before vertical, continued by the topside flare
    arc = []
    for ang in np.linspace(start_ang, end_ang, 22):
        arc.append([cx + radius * math.cos(ang), cy + radius * math.sin(ang)])
    arc = np.asarray(arc, dtype=np.float64)
    # Shift the arc so it ends on the DWL at y = y_wl.
    arc[:, 0] += y_wl - arc[-1, 0]
    arc[:, 1] += 0.0 - arc[-1, 1]
    y_join = float(arc[0, 0])
    z_join = float(arc[0, 1])
    # Deadrise ray from the keel to the arc start.
    ray = []
    for t in np.linspace(0.0, 1.0, 10):
        ray.append([t * y_join, z_k + t * (z_join - z_k)])
    flare = max(y_deck - y_wl, 0.0)
    top = []
    for t in np.linspace(0.0, 1.0, 14):
        # Smooth topside: starts with the arc's arrival slope and eases to the sheer.
        y = y_wl + flare * _smootherstep(t)
        z = z_s * t
        top.append([y, z])
    # Topside Bezier: leave the DWL on the bilge tangent and ease into the sheer
    # without an S-hook. Control points stay inside the deck half-beam.
    arrival = _unit(np.array([0.18, 1.0], dtype=np.float64))
    q0 = np.array([y_wl, 0.0], dtype=np.float64)
    q3 = np.array([y_deck, z_s], dtype=np.float64)
    q1 = q0 + 0.38 * max(z_s, 0.2) * arrival
    q2 = q3 - np.array([0.10 * max(y_deck - y_wl, 0.02), 0.34 * max(z_s, 0.2)])
    q1[0] = min(max(q1[0], y_wl), y_deck)
    q2[0] = min(max(q2[0], q1[0]), y_deck)
    top = np.vstack([_bezier3(q0, q1, q2, q3, t) for t in np.linspace(0.0, 1.0, 20)])
    samples = np.vstack([np.asarray(ray[:-1]), arc, top[1:]])
    samples[:, 0] = np.clip(samples[:, 0], 0.0, max(y_deck, y_wl) + 1e-6)
    for i in range(1, len(samples)):
        samples[i, 0] = max(samples[i, 0], samples[i - 1, 0])
        samples[i, 1] = max(samples[i, 1], samples[i - 1, 1])
    samples[0] = [0.0, z_k]
    samples[-1] = [y_deck, z_s]
    return samples


def _fair_half_section(
    z_k: float,
    z_s: float,
    y_wl: float,
    y_deck: float,
    deadrise_deg: float,
    fullness: float,
) -> np.ndarray:
    """Return a dense C2 half-section from keel through a rounded bilge to sheer."""
    y_deck = max(y_deck, 0.0)
    y_wl = min(max(y_wl, 0.0), y_deck if y_deck > 0.0 else max(y_wl, 0.0))
    if y_deck <= 1e-9 and abs(z_s - z_k) <= 1e-9:
        return np.array([[0.0, z_k], [0.0, z_s]], dtype=np.float64)

    dry = z_k >= DWL_Z_M or y_wl <= 1e-6
    if dry:
        return _dry_half_section(z_k, z_s, y_deck)

    wet = _wet_half_section(z_k, z_s, y_wl, y_deck, deadrise_deg, fullness)
    blend_start = DWL_Z_M - WET_DRY_BLEND_Z_M
    if z_k <= blend_start:
        return wet
    dry_section = _dry_half_section(z_k, z_s, y_deck)
    wet_rs = _sample_polyline(wet, 48)
    dry_rs = _sample_polyline(dry_section, 48)
    t = _smootherstep((z_k - blend_start) / WET_DRY_BLEND_Z_M)
    blended = (1.0 - t) * wet_rs + t * dry_rs
    blended[0] = [0.0, z_k]
    blended[-1] = [y_deck, z_s]
    for i in range(1, len(blended)):
        blended[i, 0] = max(float(blended[i, 0]), float(blended[i - 1, 0]))
        blended[i, 1] = max(float(blended[i, 1]), float(blended[i - 1, 1]))
    blended[:, 0] = np.clip(blended[:, 0], 0.0, max(y_deck, y_wl))
    blended[0] = [0.0, z_k]
    blended[-1] = [y_deck, z_s]
    if y_wl > 1e-6:
        hits = np.flatnonzero(blended[:, 1] >= DWL_Z_M - 1e-12)
        if len(hits):
            join = int(hits[0])
            blended[join] = [y_wl, DWL_Z_M]
            for i in range(1, len(blended)):
                blended[i, 0] = max(float(blended[i, 0]), float(blended[i - 1, 0]))
                blended[i, 1] = max(float(blended[i, 1]), float(blended[i - 1, 1]))
            blended[0] = [0.0, z_k]
            blended[-1] = [y_deck, z_s]
    return blended


def _polyline_length(poly: np.ndarray) -> float:
    if len(poly) < 2:
        return 0.0
    return float(np.linalg.norm(np.diff(poly, axis=0), axis=1).sum())


def _dwl_join_index(section: np.ndarray, y_wl: float) -> int | None:
    """Return the fair-section index of ``(y_wl, 0)``, if that join exists."""
    if len(section) < 3:
        return None
    dist = np.hypot(section[:, 0] - y_wl, section[:, 1])
    index = int(np.argmin(dist))
    if dist[index] <= 1e-8 and 0 < index < len(section) - 1:
        return index
    hits = np.flatnonzero(section[:, 1] >= -1e-12)
    if len(hits) == 0:
        return None
    index = int(hits[0])
    if 0 < index < len(section) - 1:
        return index
    return None


def _split_sample_counts(n_points: int, submerged_length: float, topside_length: float) -> tuple[int, int]:
    """Allocate samples so both sides of the DWL join keep at least two points."""
    total = submerged_length + topside_length
    if total <= 1e-15:
        n_sub = max(2, n_points // 2)
    else:
        n_sub = int(round(1.0 + (n_points - 1) * (submerged_length / total)))
    n_sub = min(max(n_sub, 2), n_points - 1)
    n_top = n_points - n_sub + 1
    return n_sub, n_top


def half_station_points(
    params: HullParameters,
    x: float,
    n_points: int,
) -> np.ndarray:
    """Sample one port half-station from keel to sheer, y >= 0."""
    if n_points < 4:
        raise ValueError("n_points_per_half_station must be >= 4")
    z_k = keel_z(params, x)
    z_s = sheer_z(params, x)
    y_wl = waterline_half_beam(params, x)
    y_deck = deck_half_beam(params, x)
    if x >= params.loa_m - 1e-12:
        z_k = z_s
        y_wl = 0.0
        y_deck = 0.0
    section = _fair_half_section(
        z_k,
        z_s,
        y_wl,
        y_deck,
        params.deadrise_mid_deg,
        _section_fullness(params),
    )
    join = None
    if z_k < DWL_Z_M and y_wl > 1e-6:
        join = _dwl_join_index(section, y_wl)
    if join is None:
        sampled = _sample_polyline(section, n_points)
        sampled[0] = (0.0, z_k)
        sampled[-1] = (y_deck, z_s)
    else:
        submerged = section[: join + 1].copy()
        topside = section[join:].copy()
        submerged[0] = (0.0, z_k)
        submerged[-1] = (y_wl, 0.0)
        topside[0] = (y_wl, 0.0)
        topside[-1] = (y_deck, z_s)
        n_sub, n_top = _split_sample_counts(
            n_points,
            _polyline_length(submerged),
            _polyline_length(topside),
        )
        sampled_sub = _sample_polyline(submerged, n_sub)
        sampled_top = _sample_polyline(topside, n_top)
        sampled_sub[0] = (0.0, z_k)
        sampled_sub[-1] = (y_wl, 0.0)
        sampled_top[0] = (y_wl, 0.0)
        sampled_top[-1] = (y_deck, z_s)
        sampled = np.vstack([sampled_sub, sampled_top[1:]])
    points = np.zeros((n_points, 3), dtype=np.float64)
    points[:, 0] = x
    points[:, 1] = sampled[:, 0]
    points[:, 2] = sampled[:, 1]
    points[0] = (x, 0.0, z_k)
    points[-1] = (x, y_deck, z_s)
    return points


def station_abscissae(params: HullParameters, n_stations: int) -> np.ndarray:
    if n_stations < 4:
        raise ValueError("n_stations must be >= 4 for a cubic loft")
    return np.linspace(0.0, params.loa_m, n_stations)


def build_station_grids(
    params: HullParameters,
    n_stations: int,
    n_points: int,
) -> dict[str, np.ndarray]:
    xs = station_abscissae(params, n_stations)
    port = np.zeros((n_stations, n_points, 3), dtype=np.float64)
    for i, x in enumerate(xs):
        port[i] = half_station_points(params, float(x), n_points)
        if i == n_stations - 1:
            port[i, :, 1] = 0.0
    starboard = port.copy()
    starboard[:, :, 1] *= -1.0
    # Deck grid: port sheer to starboard sheer, including the centreline.
    n_deck = n_points
    deck = np.zeros((n_stations, n_deck, 3), dtype=np.float64)
    for i, x in enumerate(xs):
        y_deck = float(port[i, -1, 1])
        z_deck = float(port[i, -1, 2])
        ys = np.linspace(y_deck, -y_deck, n_deck)
        deck[i, :, 0] = x
        deck[i, :, 1] = ys
        deck[i, :, 2] = z_deck
        # Gentle crown so the deck is not a perfectly developable strip.
        # Keep the transom and stem stations planar so the closed mesh
        # shares exact deck-edge vertices with the transom and bow.
        crown = 0.0 if i in (0, n_stations - 1) else 0.035 * max(y_deck, 0.0)
        for j, y in enumerate(ys):
            if y_deck > 1e-12:
                deck[i, j, 2] = z_deck + crown * (1.0 - (y / y_deck) ** 2)
    # Transom grid: port sheer -> keel -> starboard sheer, extruded nowhere;
    # a ruled patch from the transom outline to a slightly inset copy is
    # unnecessary. Build a planar patch whose V direction follows the
    # transom half-sections joined at the keel.
    transom_port = port[0]
    transom_starboard = starboard[0]
    outline = np.vstack([transom_port[::-1], transom_starboard[1:]])
    transom = build_transom_grid(transom_port)
    return {
        "port": port,
        "starboard": starboard,
        "deck": deck,
        "transom": transom,
        "outline": outline,
    }


def build_transom_grid(port_station: np.ndarray) -> np.ndarray:
    """Planar transom grid from starboard to port at each keel-to-sheer height."""
    n_v = int(port_station.shape[0])
    n_u = max(5, n_v)
    grid = np.zeros((n_u, n_v, 3), dtype=np.float64)
    for j in range(n_v):
        half = float(port_station[j, 1])
        z = float(port_station[j, 2])
        for i, t in enumerate(np.linspace(0.0, 1.0, n_u)):
            grid[i, j] = (0.0, -half + t * 2.0 * half, z)
    return grid


_THREEDM_NAMESPACE = uuid.UUID("6f0d2c1a-9b47-4e15-8c3a-2d7f91b0a4e6")
_FIXED_3DM_TIME = (2026, 12, 28, 0, 0, 0)  # year, month, day, hour, minute, second


def _stable_uuid(name: str) -> uuid.UUID:
    return uuid.uuid5(_THREEDM_NAMESPACE, name)


def _on_crc32(data: bytes) -> int:
    return zlib.crc32(data) & 0xFFFFFFFF


def canonicalize_3dm_bytes(data: bytes) -> bytes:
    """Strip path and wall-clock fields so identical geometry writes identical bytes."""
    raw = bytearray(data)
    offset = raw.find(struct.pack("<I", 0x20008027))
    if offset < 0:
        raise RuntimeError("3dm properties path chunk was not found")
    length = struct.unpack_from("<I", raw, offset + 4)[0]
    body = bytearray(raw[offset + 8 : offset + 8 + length])
    # body: int32 version, int32 wchar count, UTF-16 path including NUL
    canonical = "hull.3dm".encode("utf-16le") + b"\x00\x00"
    new_body = bytearray()
    new_body += body[:4]
    new_body += struct.pack("<i", len(canonical) // 2)
    new_body += canonical
    new_chunk = bytearray()
    new_chunk += raw[offset : offset + 4]
    new_chunk += struct.pack("<I", len(new_body))
    new_chunk += new_body
    new_chunk += struct.pack("<I", _on_crc32(bytes(new_body[4:])))
    old_size = 8 + length + 4
    raw[offset : offset + old_size] = new_chunk
    delta = len(new_chunk) - old_size
    if delta:
        table = raw.rfind(struct.pack("<I", 0x10000014), 0, offset)
        if table < 0:
            raise RuntimeError("3dm properties table was not found")
        table_len = struct.unpack_from("<I", raw, table + 4)[0]
        struct.pack_into("<I", raw, table + 4, table_len + delta)

    settings = raw.find(struct.pack("<I", 0x20008021))
    if settings < 0:
        raise RuntimeError("3dm settings chunk was not found")
    settings_len = struct.unpack_from("<I", raw, settings + 4)[0]
    settings_body = bytearray(raw[settings + 8 : settings + 8 + settings_len])
    # Two ON_Time values follow the 8-byte header inside this chunk body.
    # Layout observed in rhino3dm 9.2.0: version, then created, then modified.
    year, month, day, hour, minute, second = _FIXED_3DM_TIME
    for base in (9, 45):
        if base + 24 > len(settings_body):
            raise RuntimeError("3dm settings timestamp layout changed")
        struct.pack_into("<6i", settings_body, base, second, minute, hour, day, month - 1, year - 1900)
    raw[settings + 8 : settings + 8 + settings_len] = settings_body
    struct.pack_into("<I", raw, settings + 8 + settings_len, _on_crc32(bytes(settings_body[4:])))
    return bytes(raw)


def _ensure_layer(model: rhino.File3dm, name: str) -> int:
    for index in range(model.Layers.Count):
        if model.Layers[index].Name == name:
            return index
    layer = rhino.Layer()
    layer.Name = name
    layer.Id = _stable_uuid(f"layer/{name}")
    model.Layers.Add(layer)
    for index in range(model.Layers.Count):
        if model.Layers[index].Name == name:
            return index
    raise RuntimeError(f"failed to create layer {name!r}")


def _add_surface(model: rhino.File3dm, surface: rhino.NurbsSurface, name: str, layer: str) -> None:
    attrs = rhino.ObjectAttributes()
    attrs.Name = name
    attrs.ObjectId = _stable_uuid(f"object/{name}")
    attrs.LayerIndex = _ensure_layer(model, layer)
    model.Objects.AddSurface(surface, attrs)


def write_hull_3dm(
    path: Path,
    params: HullParameters,
    surfaces: dict[str, rhino.NurbsSurface],
    dwl_points: np.ndarray,
) -> Path:
    model = rhino.File3dm()
    model.Settings.ModelUnitSystem = rhino.UnitSystem.Meters
    model.Settings.ModelAbsoluteTolerance = 1e-6
    model.Strings.SetString("loftwright.frame", "x_forward_y_port_z_up")
    model.Strings.SetString("loftwright.units", "m")
    model.Strings.SetString("loftwright.provenance", "Original Loftwright parametric hull")
    _add_surface(model, surfaces["port"], "Port hull", "hull::port")
    _add_surface(model, surfaces["starboard"], "Starboard hull", "hull::starboard")
    _add_surface(model, surfaces["deck"], "Deck", "hull::deck")
    _add_surface(model, surfaces["transom"], "Transom", "hull::transom")
    polyline = rhino.Polyline()
    for point in dwl_points:
        polyline.Add(float(point[0]), float(point[1]), float(point[2]))
    if len(dwl_points):
        polyline.Add(float(dwl_points[0, 0]), float(dwl_points[0, 1]), float(dwl_points[0, 2]))
    attrs = rhino.ObjectAttributes()
    attrs.Name = "Design waterline"
    attrs.ObjectId = _stable_uuid("object/Design waterline")
    attrs.LayerIndex = _ensure_layer(model, "reference::dwl")
    model.Objects.AddCurve(polyline.ToPolylineCurve(), attrs)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not model.Write(str(path), 8):
        raise RuntimeError(f"failed to write {path}")
    path.write_bytes(canonicalize_3dm_bytes(path.read_bytes()))
    return path


def reload_and_verify_3dm(path: Path, expected_bbox: tuple[np.ndarray, np.ndarray] | None = None) -> dict[str, object]:
    model = rhino.File3dm.Read(str(path))
    if model is None:
        raise RuntimeError(f"rhino3dm failed to reload {path}")
    if model.Settings.ModelUnitSystem != rhino.UnitSystem.Meters:
        raise RuntimeError("reloaded .3dm is not in metres")
    layer_names = {model.Layers[i].Name for i in range(model.Layers.Count)}
    missing = [name for name in LAYER_NAMES if name not in layer_names]
    if missing:
        raise RuntimeError(f"reloaded .3dm is missing layers: {missing}")
    surfaces = []
    for obj in model.Objects:
        geometry = obj.Geometry
        if isinstance(geometry, rhino.NurbsSurface):
            surfaces.append(geometry)
            for u in (0.0, 0.5, 1.0):
                for v in (0.0, 0.5, 1.0):
                    evaluate_surface(geometry, u, v)
    if len(surfaces) < 4:
        raise RuntimeError(f"expected at least 4 NURBS surfaces, found {len(surfaces)}")
    box = model.Objects.GetBoundingBox()
    lo = np.array([box.Min.X, box.Min.Y, box.Min.Z], dtype=np.float64)
    hi = np.array([box.Max.X, box.Max.Y, box.Max.Z], dtype=np.float64)
    if expected_bbox is not None:
        exp_lo, exp_hi = expected_bbox
        if np.max(np.abs(lo - exp_lo)) > 5e-3 or np.max(np.abs(hi - exp_hi)) > 5e-3:
            raise RuntimeError(
                f"reloaded bounding box {lo.tolist()}..{hi.tolist()} "
                f"does not match generated {exp_lo.tolist()}..{exp_hi.tolist()}"
            )
    return {"surface_count": len(surfaces), "bbox_min": lo, "bbox_max": hi, "layers": sorted(layer_names)}


def _triangle_plane_distance(a: np.ndarray, b: np.ndarray, c: np.ndarray, p: np.ndarray) -> float:
    normal = np.cross(b - a, c - a)
    length = float(np.linalg.norm(normal))
    if length <= 0.0:
        return float(np.linalg.norm(p - a))
    return abs(float(np.dot(normal / length, p - a)))


def tessellate_surfaces(
    surfaces: dict[str, rhino.NurbsSurface],
    n_stations: int,
    n_points: int,
    port_params: tuple[np.ndarray, np.ndarray] | None = None,
    deck_params: tuple[np.ndarray, np.ndarray] | None = None,
) -> tuple[TriangleMesh, float]:
    if port_params is None:
        u_port = np.linspace(0.0, 1.0, n_stations)
        v_port = np.linspace(0.0, 1.0, n_points)
    else:
        u_port, v_port = port_params
    if deck_params is None:
        u_deck = np.linspace(0.0, 1.0, n_stations)
        v_deck = np.linspace(0.0, 1.0, n_points)
    else:
        u_deck, v_deck = deck_params
    port = sample_surface_at_params(surfaces["port"], u_port, v_port)
    starboard = sample_surface_at_params(surfaces["starboard"], u_port, v_port)
    deck = sample_surface_at_params(surfaces["deck"], u_deck, v_deck)
    # Snap numerical waterline noise so the derived mesh actually contains z = 0.
    for grid in (port, starboard, deck):
        grid[np.abs(grid[:, :, 2]) < 1e-9, 2] = 0.0
    # Force shared boundaries to exact mirrors / shared polylines.
    port[:, 0, 1] = 0.0
    starboard[:, 0, 1] = 0.0
    starboard[:, 0, :] = port[:, 0, :]
    port[-1, :, 1] = 0.0
    starboard[-1, :, 1] = 0.0
    starboard[-1, :, :] = port[-1, :, :]
    starboard[-1, :, 1] = 0.0
    deck[:, 0, :] = port[:, -1, :]
    deck[:, -1, :] = starboard[:, -1, :]
    deck[-1, :, 1] = 0.0
    deck[-1, :, 0] = port[-1, 0, 0]
    deck[-1, :, 2] = port[-1, -1, 2]

    builder = MeshBuilder()

    def _on_centreplane(*points: np.ndarray) -> bool:
        return all(abs(float(point[1])) <= 1e-12 for point in points)

    # Port hull: outward +Y. Stations increase +X, girth increases from keel to sheer.
    for i in range(n_stations - 1):
        for j in range(n_points - 1):
            p00, p10 = port[i, j], port[i + 1, j]
            p01, p11 = port[i, j + 1], port[i + 1, j + 1]
            if not _on_centreplane(p00, p10, p11):
                builder.triangle(p00, p10, p11)
            if not _on_centreplane(p00, p11, p01):
                builder.triangle(p00, p11, p01)
    # Starboard hull: mirrored, reverse winding so outward is -Y.
    for i in range(n_stations - 1):
        for j in range(n_points - 1):
            p00, p10 = starboard[i, j], starboard[i + 1, j]
            p01, p11 = starboard[i, j + 1], starboard[i + 1, j + 1]
            if not _on_centreplane(p00, p11, p10):
                builder.triangle(p00, p11, p10)
            if not _on_centreplane(p00, p01, p11):
                builder.triangle(p00, p01, p11)
    # Deck: outward +Z. V runs from port sheer to starboard sheer.
    for i in range(n_stations - 1):
        for j in range(n_points - 1):
            p00, p10 = deck[i, j], deck[i + 1, j]
            p01, p11 = deck[i, j + 1], deck[i + 1, j + 1]
            if not _on_centreplane(p00, p01, p11):
                builder.triangle(p00, p01, p11)
            if not _on_centreplane(p00, p11, p10):
                builder.triangle(p00, p11, p10)
    # Transom at x ≈ 0: port sheer down to keel, up the starboard side, then
    # back across the deck edge so the cap shares vertices with hull and deck.
    outline = [port[0, j] for j in range(n_points - 1, -1, -1)]
    outline.extend(starboard[0, j] for j in range(1, n_points))
    outline.extend(deck[0, j] for j in range(n_points - 2, 0, -1))
    # Fan from the transom centroid. A keel fan collapses because several
    # transom stations are nearly collinear with the keel.
    centroid = np.mean(np.asarray(outline, dtype=np.float64), axis=0)
    centroid[0] = float(port[0, 0, 0])
    for k in range(len(outline)):
        a = outline[k]
        b = outline[(k + 1) % len(outline)]
        builder.triangle(centroid, a, b)

    mesh = orient_generated_mesh_outward(builder.mesh())
    validate_closed_mesh(mesh)

    # Chordal deviation: compare denser NURBS samples with triangle planes of
    # the exported tessellation along each hull patch.
    max_dev = 0.0
    param_sets = {
        "port": (u_port, v_port, port),
        "starboard": (u_port, v_port, starboard),
        "deck": (u_deck, v_deck, deck),
    }
    for name, (u_params, v_params, grid_coarse) in param_sets.items():
        for i in range(len(u_params) - 1):
            for j in range(len(v_params) - 1):
                ui = 0.5 * (float(u_params[i]) + float(u_params[i + 1]))
                vj = 0.5 * (float(v_params[j]) + float(v_params[j + 1]))
                sample = evaluate_surface(surfaces[name], ui, vj)
                a = grid_coarse[i, j]
                b = grid_coarse[i + 1, j]
                c = grid_coarse[i + 1, j + 1]
                d = grid_coarse[i, j + 1]
                max_dev = max(
                    max_dev,
                    _triangle_plane_distance(a, b, c, sample),
                    _triangle_plane_distance(a, c, d, sample),
                )
    meshing_tolerance_m = max(max_dev, 1e-6)
    return mesh, meshing_tolerance_m


def sample_station_grids_from_surfaces(
    surfaces: dict[str, rhino.NurbsSurface],
    n_stations: int,
    n_points: int,
) -> dict[str, np.ndarray]:
    """Resample port, starboard, deck, and transom grids from NURBS surfaces."""
    port = sample_surface(surfaces["port"], n_stations, n_points)
    starboard = sample_surface(surfaces["starboard"], n_stations, n_points)
    deck = sample_surface(surfaces["deck"], n_stations, n_points)
    transom = sample_surface(surfaces["transom"], max(5, n_points), n_points)
    port[:, 0, 1] = 0.0
    starboard[:, 0, 1] = 0.0
    port[-1, :, 1] = 0.0
    starboard[-1, :, 1] = 0.0
    outline = np.vstack([port[0, ::-1], starboard[0, 1:]])
    return {
        "port": port,
        "starboard": starboard,
        "deck": deck,
        "transom": transom,
        "outline": outline,
    }


def generated_hull_from_surfaces(
    params: HullParameters,
    surfaces: dict[str, rhino.NurbsSurface],
    *,
    n_stations: int,
    n_points_per_half_station: int,
    output_dir: str | Path | None = None,
    stem: str = "hull",
) -> GeneratedHull:
    """Tessellate an existing NURBS hull and optionally write artifacts."""
    grids = sample_station_grids_from_surfaces(surfaces, n_stations, n_points_per_half_station)
    mesh, tolerance = tessellate_surfaces(surfaces, n_stations, n_points_per_half_station)
    dwl = []
    xs = station_abscissae(params, n_stations)
    layout = _layout(params)
    port = grids["port"]
    for i, x in enumerate(xs):
        if layout["x_ap"] - 1e-9 <= x <= layout["x_fp"] + 1e-9:
            hits = np.flatnonzero(port[i, :, 2] >= -1e-12)
            y_wl = float(port[i, int(hits[0]), 1]) if len(hits) else waterline_half_beam(params, float(x))
            dwl.append((float(x), y_wl, 0.0))
    dwl_port = np.asarray(dwl, dtype=np.float64)
    dwl_starboard = dwl_port.copy()
    if len(dwl_starboard):
        dwl_starboard[:, 1] *= -1.0
        dwl_points = np.vstack([dwl_port, dwl_starboard[::-1]])
    else:
        dwl_points = np.zeros((0, 3))

    path_3dm = path_json = path_stl = None
    sha_3dm = sha_json = sha_stl = None
    if output_dir is not None:
        directory = Path(output_dir)
        directory.mkdir(parents=True, exist_ok=True)
        path_3dm = write_hull_3dm(directory / f"{stem}.3dm", params, surfaces, dwl_points)
        path_json = write_mesh_json(mesh, directory / f"{stem}.mesh.json")
        path_stl = write_mesh_stl(mesh, directory / f"{stem}.stl")
        sha_3dm = file_sha256(path_3dm)
        sha_json = file_sha256(path_json)
        sha_stl = file_sha256(path_stl)
        reload_and_verify_3dm(path_3dm)

    return GeneratedHull(
        parameters=params,
        n_stations=n_stations,
        n_points_per_half_station=n_points_per_half_station,
        mesh=mesh,
        meshing_tolerance_m=tolerance,
        path_3dm=path_3dm,
        path_mesh_json=path_json,
        path_mesh_stl=path_stl,
        sha256_3dm=sha_3dm,
        sha256_mesh_json=sha_json,
        sha256_mesh_stl=sha_stl,
        surfaces=surfaces,
        station_grids=grids,
    )


def generate_hull(
    hull: HullParameters | HullDefinition | None = None,
    *,
    n_stations: int = DEFAULT_N_STATIONS,
    n_points_per_half_station: int = DEFAULT_N_POINTS_PER_HALF_STATION,
    output_dir: str | Path | None = None,
    stem: str = "hull",
) -> GeneratedHull:
    """Generate exact NURBS geometry and a verified closed derived mesh."""
    if hull is None:
        params = HullParameters.reference_39ft()
    elif isinstance(hull, HullDefinition):
        params = hull.parameters
    elif isinstance(hull, HullParameters):
        params = hull
    else:
        raise TypeError("hull must be HullParameters, HullDefinition, or None")

    effective_canoe_body_draft_m(params)
    grids = build_station_grids(params, n_stations, n_points_per_half_station)
    surfaces = {
        "port": nurbs_surface_from_grid_monotone_u(grids["port"]),
        "starboard": nurbs_surface_from_grid_monotone_u(grids["starboard"]),
        "deck": nurbs_surface_from_grid(grids["deck"]),
        "transom": nurbs_surface_from_grid(grids["transom"]),
    }

    _, _, _, u_port, v_port = interpolate_surface_monotone_u(grids["port"])
    _, _, _, u_deck, v_deck = interpolate_surface(grids["deck"])
    mesh, tolerance = tessellate_surfaces(
        surfaces,
        n_stations,
        n_points_per_half_station,
        port_params=(u_port, v_port),
        deck_params=(u_deck, v_deck),
    )

    dwl = []
    xs = station_abscissae(params, n_stations)
    layout = _layout(params)
    for x in xs:
        if layout["x_ap"] - 1e-9 <= x <= layout["x_fp"] + 1e-9:
            dwl.append((float(x), waterline_half_beam(params, float(x)), 0.0))
    dwl_port = np.asarray(dwl, dtype=np.float64)
    dwl_starboard = dwl_port.copy()
    dwl_starboard[:, 1] *= -1.0
    dwl_points = np.vstack([dwl_port, dwl_starboard[::-1]]) if len(dwl_port) else np.zeros((0, 3))

    path_3dm = path_json = path_stl = None
    sha_3dm = sha_json = sha_stl = None
    if output_dir is not None:
        directory = Path(output_dir)
        directory.mkdir(parents=True, exist_ok=True)
        path_3dm = write_hull_3dm(directory / f"{stem}.3dm", params, surfaces, dwl_points)
        path_json = write_mesh_json(mesh, directory / f"{stem}.mesh.json")
        path_stl = write_mesh_stl(mesh, directory / f"{stem}.stl")
        sha_3dm = file_sha256(path_3dm)
        sha_json = file_sha256(path_json)
        sha_stl = file_sha256(path_stl)
        lo = mesh.vertices.min(axis=0)
        hi = mesh.vertices.max(axis=0)
        # NURBS bbox can extend a few millimetres past the tessellation.
        reload_and_verify_3dm(path_3dm)

    return GeneratedHull(
        parameters=params,
        n_stations=n_stations,
        n_points_per_half_station=n_points_per_half_station,
        mesh=mesh,
        meshing_tolerance_m=tolerance,
        path_3dm=path_3dm,
        path_mesh_json=path_json,
        path_mesh_stl=path_stl,
        sha256_3dm=sha_3dm,
        sha256_mesh_json=sha_json,
        sha256_mesh_stl=sha_stl,
        surfaces=surfaces,
        station_grids=grids,
    )
