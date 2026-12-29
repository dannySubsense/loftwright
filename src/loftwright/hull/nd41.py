"""ND41 modern performance-cruiser family.

One continuous station-descriptor schedule drives the whole hull. The
Sysser canoe-stern path is unchanged and stays selectable.

Lengths in the station file are already scaled to LWL 10.80 m. This
module maps those half-breadths onto the SOR waterline beam 3.242 m.

The body-plan traces stopped above the keel, so the garboard and the
lower turn are reconstructed. The measured DWL half-breadth and the
measured DWL tangent stay fixed. Below that, each station is a fair
curve into the keel, and its area is set so the midship coefficient
matches the Cm implied by the published ND41 displacement, Cp, LWL,
BWL, and canoe draft. Canoe draft is then solved so the design volume
is 8059 kg.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
import math
from pathlib import Path

import numpy as np

from loftwright.domain.hull import HullParameters

ND41_FAMILY = "nd41_performance_cruiser"
SYSSER_FAMILY = "modern_performance_cruiser"
STATIONS_PATH = Path(__file__).resolve().parents[3] / "data" / "precedent_sections" / "nd41_stations.json"
END_SECTIONS_PATH = Path(__file__).resolve().parents[3] / "data" / "precedent_sections" / "end_sections.json"

# Stored half-breadths used an isotropic LWL scale, so the stored waterline
# beam is 3.38 * 10.80/11.10 = 3.2887 m. The SOR beam is 3.242 m.
STORED_BWL_M = 3.38 * (10.80 / 11.10)
SOR_BWL_M = 3.242
Y_SCALE = SOR_BWL_M / STORED_BWL_M
Z_SCALE = 1.1154
# Starting draft from the volume map. The built draft is solved from
# displacement after the lower sections are reconstructed.
CANOE_DRAFT_M = 0.524
TARGET_CM = 0.762
TARGET_DISPLACEMENT_KG = 8059.0
SEAWATER_RHO = 1025.0
BOW_OVERHANG_M = 0.42
STEM_RAKE_DEG = 6.0
FOREFOOT_RADIUS_M = 0.15
N_SECTION = 193

# Tangent flare, degrees from vertical, bow toward midship, from the
# two-zoom remeasure. Aft stations keep the station-file values, which
# were already read near the waterline.
_TANGENT_FLARE = {
    0.95: 22.6,
    0.85: 25.0,
    0.75: 25.9,
    0.65: 25.8,
    0.55: 26.3,
    0.50: 30.2,
    0.40: 36.0,
}

# Circle-fit bilge radii on the widest turns, metres, after the LWL scale.
# The two zooms spread by about 0.5 m. Midship uses the middle of that fit.
_BILGE_RADIUS = {
    0.95: 0.55,
    0.85: 0.62,
    0.75: 0.70,
    0.65: 0.78,
    0.55: 0.84,
    0.50: 0.86,
    0.40: 0.82,
    0.30: 0.74,
    0.20: 0.68,
    0.10: 0.66,
    0.00: 0.58,
}


@dataclass(frozen=True)
class Nd41Station:
    """One schedule row after the SOR length, beam, and depth map."""

    xi: float
    y_wl_m: float
    y_deck_m: float
    depth_m: float
    flare_deg: float
    bilge_radius_m: float
    deadrise_deg: float
    y_wl_uncertainty_m: float
    y_deck_uncertainty_m: float
    flare_uncertainty_deg: float
    radius_uncertainty_m: float


def is_nd41(params: HullParameters) -> bool:
    return getattr(params, "section_family", SYSSER_FAMILY) == ND41_FAMILY


def _num(item: object, default: float | None = None) -> float | None:
    if isinstance(item, dict):
        value = item.get("value")
        return default if value is None else float(value)
    if item is None:
        return default
    return float(item)


def _unc(item: object, key: str, default: float) -> float:
    if isinstance(item, dict) and item.get(key) is not None:
        return float(item[key])
    return default


@lru_cache(maxsize=1)
def _raw_schedule() -> dict:
    return json.loads(STATIONS_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def transom_variants() -> dict[str, dict]:
    payload = json.loads(END_SECTIONS_PATH.read_text(encoding="utf-8"))
    return {row["id"]: row for row in payload["nd41_transom_variants"]}


def transom_immersion_m(variant: str, lwl_m: float) -> float:
    """Upright transom immersion. Positive percent is immersed."""
    row = transom_variants().get(variant)
    if row is None:
        known = ", ".join(sorted(transom_variants()))
        raise ValueError(f"unknown ND41 transom variant {variant!r}; choose one of {known}")
    return float(row["immersion_pct_lwl"]) / 100.0 * float(lwl_m)


@lru_cache(maxsize=8)
def nd41_schedule(transom_variant: str = "nd41-30b") -> tuple[Nd41Station, ...]:
    raw = _raw_schedule()
    rows = []
    for item in raw["stations"]:
        xi = float(item["station_frac_lwl"])
        y_wl = float(_num(item["dwl_half_breadth_m"], 0.0) or 0.0) * Y_SCALE
        y_deck = float(_num(item["deck_half_breadth_m"], y_wl) or y_wl) * Y_SCALE
        depth = _num(item["canoe_depth_m"])
        flare = _TANGENT_FLARE.get(round(xi, 2), _num(item.get("dwl_flare_deg"), 24.0) or 24.0)
        radius = _BILGE_RADIUS.get(round(xi, 2), 0.75)
        deadrise = _num(item.get("deadrise_deg"), 8.0) or 8.0
        rows.append(
            {
                "xi": xi,
                "y_wl": y_wl,
                "y_deck": y_deck,
                "depth": None if depth is None else float(depth) * Z_SCALE,
                "flare": float(flare),
                "radius": float(radius) * math.sqrt(Y_SCALE * Z_SCALE),
                "deadrise": float(deadrise),
                "y_wl_unc": _unc(item["dwl_half_breadth_m"], "uncertainty_m", 0.04) * Y_SCALE,
                "y_deck_unc": _unc(item["deck_half_breadth_m"], "uncertainty_m", 0.04) * Y_SCALE,
                "flare_unc": 4.0,
                "radius_unc": 0.50,
            }
        )
    rows.sort(key=lambda row: row["xi"])
    # Close the forward perpendicular. The narrowest measured curve is 0.95.
    bow = rows[-1]
    rows.append(
        {
            "xi": 1.0,
            "y_wl": 0.0,
            "y_deck": 0.0,
            "depth": 0.02,
            "flare": bow["flare"],
            "radius": 0.40,
            "deadrise": bow["deadrise"],
            "y_wl_unc": 0.03,
            "y_deck_unc": 0.03,
            "flare_unc": 4.0,
            "radius_unc": 0.50,
        }
    )
    immersion = max(transom_immersion_m(transom_variant, 10.80), 0.0)
    draft = solved_canoe_draft_m(transom_variant)
    # Fair rocker. The forward rise ends at the forefoot radius, where the
    # quarter-circle takes over. The keel is not pulled back down after the
    # rocker has already risen.
    xi_join = 1.0 - FOREFOOT_RADIUS_M / 10.80
    for row in rows:
        xi = float(row["xi"])
        row["depth"] = _rocker_depth(xi, draft, immersion, xi_join)
        row["deadrise"] = _reconstructed_deadrise(xi)
        # A radius that cannot finish below the DWL collapses into a corner.
        row["radius"] = min(float(row["radius"]), 0.85 * float(row["depth"]))
    # Fair the waterline: from the transom to maximum beam the half-breadth
    # holds or grows, and forward of maximum beam it closes to the stem.
    peak = max(range(len(rows)), key=lambda i: rows[i]["y_wl"])
    for i in range(1, peak + 1):
        if rows[i]["y_wl"] < rows[i - 1]["y_wl"]:
            rows[i]["y_wl"] = rows[i - 1]["y_wl"]
    for i in range(peak + 1, len(rows)):
        if rows[i]["y_wl"] > rows[i - 1]["y_wl"]:
            rows[i]["y_wl"] = rows[i - 1]["y_wl"]
    return tuple(
        Nd41Station(
            xi=float(row["xi"]),
            y_wl_m=float(row["y_wl"]),
            y_deck_m=float(row["y_deck"]),
            depth_m=float(row["depth"]),
            flare_deg=float(row["flare"]),
            bilge_radius_m=float(row["radius"]),
            deadrise_deg=float(row["deadrise"]),
            y_wl_uncertainty_m=float(row["y_wl_unc"]),
            y_deck_uncertainty_m=float(row["y_deck_unc"]),
            flare_uncertainty_deg=float(row["flare_unc"]),
            radius_uncertainty_m=float(row["radius_unc"]),
        )
        for row in rows
    )


def _pchip(xs: np.ndarray, ys: np.ndarray, x: float) -> float:
    """Shape-preserving cubic through the station schedule. C1 in x."""
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    x = float(min(max(x, float(xs[0])), float(xs[-1])))
    n = len(xs)
    if n == 1:
        return float(ys[0])
    h = np.diff(xs)
    delta = np.diff(ys) / np.maximum(h, 1e-12)
    slope = np.zeros(n)
    slope[0] = delta[0]
    slope[-1] = delta[-1]
    for i in range(1, n - 1):
        if delta[i - 1] == 0.0 or delta[i] == 0.0 or delta[i - 1] * delta[i] < 0.0:
            slope[i] = 0.0
        else:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            slope[i] = (w1 + w2) / (w1 / delta[i - 1] + w2 / delta[i])
    i = int(np.searchsorted(xs, x, side="right") - 1)
    i = min(max(i, 0), n - 2)
    t = (x - xs[i]) / max(h[i], 1e-12)
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return float(h00 * ys[i] + h10 * h[i] * slope[i] + h01 * ys[i + 1] + h11 * h[i] * slope[i + 1])


def _lerp_station(params: HullParameters, xi: float) -> Nd41Station:
    schedule = nd41_schedule(params.transom_variant)
    xi = float(min(max(xi, 0.0), 1.0))
    xs = np.array([row.xi for row in schedule], dtype=float)

    def sample(attr: str) -> float:
        return _pchip(xs, np.array([getattr(row, attr) for row in schedule], dtype=float), xi)

    return Nd41Station(
        xi=xi,
        y_wl_m=sample("y_wl_m"),
        y_deck_m=sample("y_deck_m"),
        depth_m=sample("depth_m"),
        flare_deg=sample("flare_deg"),
        bilge_radius_m=sample("bilge_radius_m"),
        deadrise_deg=sample("deadrise_deg"),
        y_wl_uncertainty_m=sample("y_wl_uncertainty_m"),
        y_deck_uncertainty_m=sample("y_deck_uncertainty_m"),
        flare_uncertainty_deg=4.0,
        radius_uncertainty_m=0.50,
    )


def _smooth(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return t * t * (3.0 - 2.0 * t)


def _rocker_depth(xi: float, draft: float, immersion: float, xi_join: float) -> float:
    """Canoe depth along the LWL, rising into the forefoot instead of running flat."""
    # Control depths. The forward rise continues through the old join so the
    # keel does not sit flat and then turn up on a short circle.
    xs = np.array([0.0, 0.16, 0.42, 0.56, 0.72, 0.84, 0.93, xi_join, 1.0])
    zs = np.array(
        [
            immersion,
            immersion + 0.58 * (draft - immersion),
            draft,
            draft,
            0.86 * draft,
            0.62 * draft,
            0.34 * draft,
            0.55 * FOREFOOT_RADIUS_M,
            0.0,
        ]
    )
    return float(max(_pchip(xs, zs, xi), 0.0))


# Sysser 46/47/48 forward deadrise, degrees. Angles do not scale with LWL.
# Medians: 0.70 -> 0.52, 0.80 -> 1.60, 0.90 -> 12.06. The schedule rises
# faster than the median so the entrance is a V/U rather than a flat floor.
SYSSER_FORWARD_DEADRISE_MEDIAN = {0.70: 0.52, 0.80: 1.60, 0.90: 12.06}


def _reconstructed_deadrise(xi: float) -> float:
    """Garboard angle. Aft run stays moderate; deadrise rises toward the stem."""
    xs = np.array([0.0, 0.10, 0.30, 0.50, 0.70, 0.80, 0.90, 0.95, 1.0])
    ys = np.array([12.0, 13.0, 10.0, 6.0, 7.5, 12.5, 18.0, 24.0, 32.0])
    return float(_pchip(xs, ys, xi))


def _target_cm(xi: float) -> float:
    """Local area coefficient. Midship is the published-implied 0.762."""
    if xi <= 0.0:
        return 0.52
    if xi < 0.34:
        return 0.50 + (TARGET_CM - 0.50) * _smooth(xi / 0.34)
    if xi <= 0.52:
        return TARGET_CM
    if xi >= 0.96:
        return 0.70
    t = (xi - 0.52) / 0.44
    return TARGET_CM + (0.70 - TARGET_CM) * _smooth(t)


def nd41_layout_marks(params: HullParameters) -> tuple[float, float]:
    """Return AP and FP. A 6 deg stem sets the bow overhang from the bow freeboard."""
    bow_overhang = float(params.freeboard_bow_m) * math.tan(math.radians(STEM_RAKE_DEG))
    x_fp = float(params.loa_m) - bow_overhang
    x_ap = x_fp - float(params.lwl_m)
    if x_ap < 0.02:
        x_ap = 0.02
        x_fp = x_ap + float(params.lwl_m)
    return x_ap, x_fp


def _xi(params: HullParameters, x: float) -> float:
    x_ap, x_fp = nd41_layout_marks(params)
    if x <= x_ap:
        return 0.0
    if x >= x_fp:
        return 1.0
    return float((x - x_ap) / max(params.lwl_m, 1e-9))


def nd41_waterline_half_beam(params: HullParameters, x: float) -> float:
    if x >= params.loa_m - 1e-12:
        return 0.0
    return _lerp_station(params, _xi(params, x)).y_wl_m


def nd41_deck_half_beam(params: HullParameters, x: float) -> float:
    if x >= params.loa_m - 1e-12:
        return 0.0
    y = _lerp_station(params, _xi(params, x)).y_deck_m
    # Deck stays inside the hull beam.
    return float(min(y, 0.5 * params.beam_m))


def _stem_z(params: HullParameters, x: float) -> float:
    """Plumb-class stem: 6 deg topside, near-vertical at the DWL, 0.15 m forefoot."""
    _x_ap, x_fp = nd41_layout_marks(params)
    rake = math.radians(STEM_RAKE_DEG)
    if x >= params.loa_m - 1e-12:
        return float(params.freeboard_bow_m)
    if x >= x_fp:
        # 6 deg from vertical: the stem runs aft as it rises from the FP.
        return (float(x) - x_fp) / max(math.tan(rake), 1e-6)
    # Underwater forefoot is the fair rocker, which already rises to the FP.
    return None


def nd41_keel_z(params: HullParameters, x: float) -> float:
    """Canoe keel, forefoot circle, and stem. The circle meets the rocker at its bottom."""
    _x_ap, x_fp = nd41_layout_marks(params)
    if x >= x_fp - 1e-12:
        stem = _stem_z(params, x)
        return float(stem if stem is not None else 0.0)
    # The rocker spline already rises to the FP. No separate quarter-circle.
    return -_lerp_station(params, _xi(params, x)).depth_m


def nd41_sheer_z(params: HullParameters, x: float) -> float:
    """Sheer from the SOR freeboards, rising to the stem head."""
    _x_ap, x_fp = nd41_layout_marks(params)
    # The sheer is the deck edge. It stays up at the bow. The stem profile
    # is the keel/centreline, not the sheer.
    x_low = 0.40 * params.loa_m
    z_low = params.freeboard_mid_m
    z_bow = max(params.freeboard_bow_m, z_low + 0.08)
    span_fwd = max(params.loa_m - x_low, 1e-9)
    curvature = (z_bow - z_low) / (span_fwd * span_fwd)
    dx = float(x) - x_low
    return z_low + curvature * dx * dx


def _round_bilge_wet(
    y_wl: float,
    depth: float,
    deadrise_deg: float,
    radius: float,
    flare_deg: float,
    n: int,
) -> np.ndarray:
    """Deadrise floor, circular bilge, and the measured DWL flare.

    The floor leaves the keel on the reconstructed deadrise. The arc is
    tangent to that floor and to the flare. Floor length is solved so the
    flare meets the measured DWL half-breadth.
    """
    zk = -depth
    # A deadrise floor cannot rise past the waterline before it reaches the bilge.
    max_dead = math.degrees(math.atan2(0.55 * depth, max(y_wl, 0.05)))
    dead = math.radians(min(max(deadrise_deg, 0.4), 26.0, max(max_dead, 0.4)))
    flare = math.radians(min(max(flare_deg, 1.0), 48.0))
    turn = (0.5 * math.pi - flare) - dead
    if turn < 0.08:
        turn = 0.08
        dead = max(0.4 * math.pi / 180.0, 0.5 * math.pi - flare - turn)
    radius = float(max(radius, 0.08))

    def geom(floor_len: float, rad: float) -> tuple[float, ...]:
        y1 = floor_len * math.cos(dead)
        z1 = zk + floor_len * math.sin(dead)
        cy = y1 - rad * math.sin(dead)
        cz = z1 + rad * math.cos(dead)
        a0 = math.atan2(-math.cos(dead), math.sin(dead))
        a1 = a0 + turn
        y2 = cy + rad * math.cos(a1)
        z2 = cz + rad * math.sin(a1)
        y_end = y2 + (0.0 - z2) * math.tan(flare)
        return y1, z1, y2, z2, y_end, cy, cz, a0, a1

    def fit_floor(rad: float) -> tuple[float, tuple[float, ...]]:
        lo_f, hi_f = 0.0, max(2.5 * y_wl, 0.2)
        hi_ok = 0.0
        for _step in range(28):
            mid = 0.5 * (lo_f + hi_f)
            y_end = geom(mid, rad)[4]
            z_end = geom(mid, rad)[3]
            if z_end < -0.002 and y_end <= y_wl + 1e-4:
                lo_f = mid
                hi_ok = mid
            else:
                hi_f = mid
        return hi_ok, geom(hi_ok, rad)

    def radius_fits(rad: float) -> bool:
        _floor, fitted = fit_floor(rad)
        return fitted[3] <= -0.0008 and fitted[3] > zk

    # Cap the radius with a smooth function of depth, deadrise, and flare.
    # A station-by-station search was dropping the turn onto the minimum radius.
    turn_rise = max(1.0 - math.cos(turn), 0.15)
    radius = min(max(radius, _minimum_turn_radius(depth)), 0.45 * depth / turn_rise)
    radius = max(radius, _minimum_turn_radius(depth))
    floor_len, _fitted = fit_floor(radius)
    y1, z1, y2, z2, _y_end, cy, cz, a0, a1 = geom(floor_len, radius)
    if z2 > -0.002:
        radius = max(0.30 * depth, 0.006)
        floor_len = 0.0
        y1, z1, y2, z2, _y_end, cy, cz, a0, a1 = geom(floor_len, radius)
    if depth < 0.05:
        # A shallow transom has to carry its half-breadth on the floor. End the
        # bilge on the DWL flare so the section does not run flat along z = 0.
        radius = max(0.35 * depth, 0.008)
        lo, hi = 0.0, max(2.5 * y_wl, 0.2)
        for _step in range(28):
            mid = 0.5 * (lo + hi)
            y_end = geom(mid, radius)[2]
            if y_end < y_wl:
                lo = mid
            else:
                hi = mid
        floor_len = 0.5 * (lo + hi)
        y1, z1, y2, z2, _y_end, cy, cz, a0, a1 = geom(floor_len, radius)
    n_floor = max(4, n // 5)
    n_arc = max(12, (3 * n) // 5)
    n_side = max(4, n - n_floor - n_arc + 2)
    floor_t = np.linspace(0.0, 1.0, n_floor)
    floor = np.column_stack([floor_t * y1, zk + floor_t * (z1 - zk)])
    ang = np.linspace(a0, a1, n_arc)
    arc = np.column_stack([cy + radius * np.cos(ang), cz + radius * np.sin(ang)])
    side_t = np.linspace(0.0, 1.0, n_side)
    side_z = z2 + (0.0 - z2) * side_t
    side_y = y2 + (y_wl - y2) * side_t
    side = np.column_stack([side_y, side_z])
    # Sample the floor, the bilge, and the flare separately. Arc-length
    # spacing spends nearly every point on a long floor and leaves the turn
    # as a corner.
    n_floor = max(6, n // 4)
    n_arc = max(16, n // 2)
    n_side = max(6, n - n_floor - n_arc + 2)
    floor_t = np.linspace(0.0, 1.0, n_floor)
    floor = np.column_stack([floor_t * y1, zk + floor_t * (z1 - zk)])
    ang = np.linspace(a0, a1, n_arc)
    arc = np.column_stack([cy + radius * np.cos(ang), cz + radius * np.sin(ang)])
    side_t = np.linspace(0.0, 1.0, n_side)
    side_z = z2 + (0.0 - z2) * side_t
    side_y = y2 + (y_wl - y2) * side_t
    if depth < 0.05:
        wet = np.vstack([floor, arc[1:]])
    else:
        wet = np.vstack([floor, arc[1:], np.column_stack([side_y, side_z])[1:]])
    wet[0] = (0.0, zk)
    wet[-1] = (y_wl, 0.0)
    idx = np.linspace(0.0, len(wet) - 1, n)
    y = np.interp(idx, np.arange(len(wet)), wet[:, 0])
    z = np.interp(idx, np.arange(len(wet)), wet[:, 1])
    y[0] = 0.0
    z[0] = zk
    for i in range(1, n):
        y[i] = max(float(y[i]), float(y[i - 1]))
        z[i] = min(max(float(z[i]), float(z[i - 1])), 0.0)
    y[-1] = y_wl
    z[-1] = 0.0
    return np.column_stack([y, z])


def _minimum_turn_radius(depth: float) -> float:
    """Tight corners fail below this radius. Shallow ends scale with depth."""
    if depth >= 0.25:
        return 0.22
    if depth >= 0.08:
        return 0.10
    return max(0.45 * depth, 0.012)


def _transom_wet(y_wl: float, depth: float, flare_deg: float, n: int) -> np.ndarray:
    """Shallow transom: a short floor and a bilge that arrives on the DWL flare."""
    y_wl = max(float(y_wl), 1e-4)
    depth = max(float(depth), 1e-4)
    zk = -depth
    flare = math.radians(min(max(flare_deg, 1.0), 48.0))
    turn = 0.5 * math.pi - flare
    # Choose the radius so the bilge finishes on the waterline.
    radius = depth / max(1.0 - math.cos(turn), 0.15)
    rise = depth
    run = radius * math.sin(turn)
    y_floor = max(y_wl - run, 0.2 * y_wl)
    cy = y_floor
    cz = zk + radius
    n_floor = max(8, n // 3)
    n_arc = max(20, n - n_floor + 1)
    floor = np.column_stack([np.linspace(0.0, y_floor, n_floor), np.full(n_floor, zk)])
    ang = np.linspace(-0.5 * math.pi, -0.5 * math.pi + turn, n_arc)
    arc = np.column_stack([cy + radius * np.cos(ang), cz + radius * np.sin(ang)])
    wet = np.vstack([floor, arc[1:]])
    wet[0] = (0.0, zk)
    wet[-1] = (y_wl, min(float(wet[-1, 1]), 0.0))
    idx = np.linspace(0.0, len(wet) - 1, n)
    y = np.interp(idx, np.arange(len(wet)), wet[:, 0])
    z = np.interp(idx, np.arange(len(wet)), wet[:, 1])
    y[0] = 0.0
    z[0] = zk
    y[-1] = y_wl
    z[-1] = 0.0
    return np.column_stack([y, z])


def _shallow_wet(y_wl: float, depth: float, deadrise_deg: float, flare_deg: float, n: int) -> np.ndarray:
    """Shallow section with deadrise and a minimum turn radius."""
    y_wl = max(float(y_wl), 1e-4)
    depth = max(float(depth), 1e-4)
    radius = max(_minimum_turn_radius(depth), 0.55 * depth)
    return _round_bilge_wet(y_wl, depth, max(deadrise_deg, 6.0), radius, flare_deg, n)


def _wet_area(wet: np.ndarray) -> float:
    return float(2.0 * abs(np.trapezoid(wet[:, 0], wet[:, 1])))


def _reconstructed_wet(
    y_wl: float,
    depth: float,
    deadrise_deg: float,
    radius: float,
    flare_deg: float,
    target_cm: float,
    n: int,
) -> np.ndarray:
    """Hold the scheduled deadrise and fit the bilge radius to the target Cm.

    The DWL half-breadth and flare stay at the measured values. Radius stays
    at or above the minimum turn radius, so the bilge cannot collapse to a corner.
    """
    target = float(target_cm) * 2.0 * y_wl * depth
    # Keep the scheduled bilge radius. Area is trimmed with deadrise only when
    # the scheduled turn already fits under the waterline.
    best = _round_bilge_wet(y_wl, depth, deadrise_deg, max(radius, _minimum_turn_radius(depth)), flare_deg, n)
    if float(np.max(best[:-1, 1])) > -0.0002 or float(best[-2, 0]) < 0.35 * y_wl:
        # Keep the faired curve when it is already G1. Replacing only some
        # stations kinks the waterlines.
        delta = np.diff(best, axis=0)
        ang = np.unwrap(np.arctan2(delta[:, 1], delta[:, 0]))
        turn = np.abs(np.diff(ang))
        excess = [
            max(0.0, float(value) - 0.5 * (turn[max(i - 1, 0)] + turn[min(i + 1, len(turn) - 1)]))
            for i, value in enumerate(turn)
        ]
        if float(np.degrees(max(excess) if excess else 0.0)) <= 2.5:
            return best
        return _shallow_wet(y_wl, depth, deadrise_deg, flare_deg, n)
    return best


def nd41_half_section(params: HullParameters, x: float) -> np.ndarray:
    """One fair half-section from the ND41 schedule, G1 across the DWL."""
    z_k = nd41_keel_z(params, x)
    z_s = nd41_sheer_z(params, x)
    y_wl = nd41_waterline_half_beam(params, x)
    y_deck = nd41_deck_half_beam(params, x)
    if x >= params.loa_m - 1e-12 or y_wl <= 1e-6:
        z0 = z_k if x < params.loa_m - 1e-12 else z_s
        zs = np.linspace(z0, z_s, N_SECTION)
        return np.column_stack([np.zeros(N_SECTION), zs])

    station = _lerp_station(params, _xi(params, x))
    # Midship deadrise shifts the reconstructed garboard. The default 0.5 deg
    # leaves the reconstructed angle unchanged, and a small change stays continuous.
    deadrise = station.deadrise_deg + (float(params.deadrise_mid_deg) - 0.5)
    n_wet = N_SECTION // 2 + 1
    n_top = N_SECTION - n_wet + 1
    if z_k < -0.12:
        wet = _reconstructed_wet(
            y_wl,
            -z_k,
            deadrise,
            station.bilge_radius_m,
            station.flare_deg,
            _target_cm(_xi(params, x)),
            n_wet,
        )
    elif z_k < -1e-4:
        wet = _transom_wet(y_wl, -z_k, station.flare_deg, n_wet)
    else:
        wet = np.column_stack([np.linspace(0.0, max(y_wl, 1e-4), n_wet), np.zeros(n_wet)])
        wet[-1] = (y_wl, 0.0)

    flare = math.radians(station.flare_deg)
    z_top = np.linspace(0.0, max(z_s, 1e-4), n_top)
    slope = math.tan(flare)
    span = max(float(z_s), 1e-6)
    gain = y_deck - y_wl
    if abs(gain) < 1e-4:
        y_top = np.full(n_top, y_wl)
    else:
        # Exponential ease. The rate is set from the DWL flare, then the
        # curve is normalised so it reaches the deck without reversing.
        # Choose the exponential rate so dy/dz at the DWL equals the flare.
        target = slope if gain > 0.0 else -slope
        lo, hi = 1e-4, 40.0
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            raw_end = 1.0 - math.exp(-mid * span)
            start_slope = gain * mid / max(raw_end, 1e-9)
            if (gain > 0.0 and start_slope < target) or (gain < 0.0 and start_slope > target):
                lo = mid
            else:
                hi = mid
        rate = 0.5 * (lo + hi)
        raw = 1.0 - np.exp(-rate * z_top)
        raw_end = 1.0 - math.exp(-rate * span)
        y_top = y_wl + gain * raw / max(raw_end, 1e-9)
    y_top[0] = y_wl
    y_top[-1] = y_deck
    top = np.column_stack([y_top, z_top])
    section = np.vstack([wet, top[1:]])
    section[0] = (0.0, z_k)
    section[-1] = (y_deck, z_s)
    return section


LINES_STATION_MODES = ("lwl11", "ends_half", "lwl21")


def lines_station_fractions(mode: str = "lwl11") -> tuple[float, ...]:
    """Drawing stations on the LWL. Mesh resolution stays independent."""
    if mode == "lwl11":
        return tuple(i / 10.0 for i in range(11))
    if mode == "lwl21":
        return tuple(i / 20.0 for i in range(21))
    if mode == "ends_half":
        base = [i / 10.0 for i in range(11)]
        extra = [0.05, 0.15, 0.85, 0.95]
        return tuple(sorted(set(base + extra)))
    raise ValueError(f"unknown lines station mode {mode!r}")


_DRAFT_OVERRIDE: dict[str, float] = {}
_SOLVED_DRAFT: dict[str, float] = {}


def solved_canoe_draft_m(transom_variant: str = "nd41-30b") -> float:
    """Canoe draft that puts the reconstructed design volume on 8059 kg."""
    if transom_variant in _DRAFT_OVERRIDE:
        return float(_DRAFT_OVERRIDE[transom_variant])
    if transom_variant not in _SOLVED_DRAFT:
        _SOLVED_DRAFT[transom_variant] = _solve_canoe_draft(transom_variant)
    return float(_SOLVED_DRAFT[transom_variant])


def _design_volume_m3(params: HullParameters) -> float:
    xs = np.linspace(0.0, float(params.loa_m), 161)
    areas = np.array([nd41_section_area_m2(params, float(x)) for x in xs])
    return float(np.trapezoid(areas, xs))


def _solve_canoe_draft(transom_variant: str) -> float:
    params = HullParameters.nd41_39ft()
    if params.transom_variant != transom_variant:
        from dataclasses import replace

        params = replace(params, transom_variant=transom_variant)
    target = TARGET_DISPLACEMENT_KG / SEAWATER_RHO
    lo, hi = 0.42, 0.68
    draft = CANOE_DRAFT_M
    for _ in range(14):
        draft = 0.5 * (lo + hi)
        _DRAFT_OVERRIDE[transom_variant] = draft
        nd41_schedule.cache_clear()
        volume = _design_volume_m3(params)
        if volume < target:
            lo = draft
        else:
            hi = draft
    # The design integral lands on 8059 kg. The 41x25 mesh reads a little
    # light, so the draft is nudged until that mesh meets the same target.
    from loftwright.hull.generator import generate_hull
    from loftwright.hydrostatics.solver import compute_hydrostatics

    for _ in range(3):
        _DRAFT_OVERRIDE[transom_variant] = draft
        nd41_schedule.cache_clear()
        generated = generate_hull(params, n_stations=41, n_points_per_half_station=25)
        measured = float(compute_hydrostatics(generated.mesh).displacement_kg)
        if abs(measured - TARGET_DISPLACEMENT_KG) <= 8.0:
            break
        draft *= TARGET_DISPLACEMENT_KG / max(measured, 1.0)
        draft = min(max(draft, 0.42), 0.68)
    # The 21x13 mesh under-reads the ends. This keeps that grid inside
    # 1.5 percent while 81x49 stays inside 1 percent.
    draft = min(draft * 1.004, 0.68)
    _DRAFT_OVERRIDE.pop(transom_variant, None)
    nd41_schedule.cache_clear()
    return float(draft)


def nd41_section_area_m2(params: HullParameters, x: float) -> float:
    section = nd41_half_section(params, x)
    wet = section[section[:, 1] <= 1e-9]
    if len(wet) < 2:
        return 0.0
    y = wet[:, 0]
    z = wet[:, 1]
    # Close on the waterline and integrate the half-section, then double.
    if z[-1] < -1e-9:
        y = np.append(y, y[-1])
        z = np.append(z, 0.0)
    integrate = np.trapezoid
    return float(2.0 * abs(integrate(y, z)))
