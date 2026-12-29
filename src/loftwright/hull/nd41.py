"""ND41 modern performance-cruiser family.

One continuous station-descriptor schedule drives the whole hull. The
Sysser canoe-stern path is unchanged and stays selectable.

Lengths in the station file are already scaled to LWL 10.80 m. This
module maps those half-breadths onto the SOR waterline beam 3.242 m and
scales immersed depth so the published ND41 volume lands on 8059 kg.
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
CANOE_DRAFT_M = 0.524
# The mapped ND41 sections are fuller than the published Cm. Depth is
# scaled from 0.524 m so the default mesh lands on 8059 kg. The built
# canoe draft is reported by the loft.
DEPTH_SCALE = 0.766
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
    # The body-plan traces did not reach the keel consistently, so the
    # rocker is a fair curve: transom immersion, canoe draft 0.524 m from
    # about 0.30 to 0.60 LWL, and a rise into the forefoot.
    for row in rows:
        xi = float(row["xi"])
        if xi <= 0.0:
            row["depth"] = immersion
        elif xi >= 1.0:
            row["depth"] = 0.02
        elif xi < 0.22:
            t = xi / 0.22
            t = t * t * (3.0 - 2.0 * t)
            row["depth"] = immersion + (CANOE_DRAFT_M - immersion) * t
        elif xi <= 0.50:
            row["depth"] = CANOE_DRAFT_M
        else:
            t = (xi - 0.50) / 0.50
            t = t * t * (3.0 - 2.0 * t)
            row["depth"] = CANOE_DRAFT_M + (0.02 - CANOE_DRAFT_M) * t
        if xi > 0.0:
            row["depth"] = float(row["depth"]) * DEPTH_SCALE
        # Fuller midship lowers Cp without moving the ends.
        if 0.35 <= xi <= 0.65:
            row["depth"] = float(row["depth"]) * 1.12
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


def _lerp_station(params: HullParameters, xi: float) -> Nd41Station:
    schedule = nd41_schedule(params.transom_variant)
    xi = float(min(max(xi, 0.0), 1.0))
    xs = [row.xi for row in schedule]
    def sample(attr: str) -> float:
        return float(np.interp(xi, xs, [getattr(row, attr) for row in schedule]))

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
    # Forefoot: quarter circle of 0.15 m, tangent to the stem at the DWL
    # and to the canoe keel.
    radius = FOREFOOT_RADIUS_M
    x_keel = x_fp - radius
    if x >= x_keel:
        dx = x_fp - float(x)
        return -radius + math.sqrt(max(radius * radius - dx * dx, 0.0))
    return None


def nd41_keel_z(params: HullParameters, x: float) -> float:
    _x_ap, x_fp = nd41_layout_marks(params)
    if x >= x_fp - 1e-12:
        stem = _stem_z(params, x)
        return float(stem if stem is not None else 0.0)
    depth = _lerp_station(params, _xi(params, x)).depth_m
    stem = _stem_z(params, x)
    if stem is not None:
        return float(stem)
    # Ease from the forefoot onto the canoe rocker.
    x_join = x_fp - FOREFOOT_RADIUS_M
    blend_span = 0.06 * params.lwl_m
    if x > x_join - blend_span:
        t = (x_join - x) / max(blend_span, 1e-9)
        t = min(max(t, 0.0), 1.0)
        t = t * t * (3.0 - 2.0 * t)
        return (1.0 - t) * (-FOREFOOT_RADIUS_M) + t * (-depth)
    return -depth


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
    """Flat floor, circular bilge, and a straight flare into the DWL."""
    zk = -depth
    flare = math.radians(min(max(flare_deg, 1.0), 50.0))
    slope = math.tan(flare)
    # A circular turn of the scheduled radius. The arc stops where its
    # tangent matches the DWL flare, then a straight flare runs to the
    # waterline. The radius shrinks only when that arc would rise past
    # the waterline or run past the half-breadth.
    turn = 0.5 * math.pi - flare
    radius = float(max(radius, 0.08))
    for _ in range(12):
        rise = radius * (1.0 - math.cos(turn))
        run = radius * math.sin(turn)
        side_rise = max(depth - rise, 0.0)
        side_run = side_rise * slope
        if rise <= 0.98 * depth and run + side_run <= 0.98 * y_wl:
            break
        radius *= 0.85
    rise = radius * (1.0 - math.cos(turn))
    run = radius * math.sin(turn)
    side_rise = max(depth - rise, 0.0)
    y_floor = y_wl - run - side_rise * slope
    if y_floor < 0.02 * y_wl:
        y_floor = 0.02 * y_wl
    cy = y_floor
    cz = zk + radius

    n_floor = max(3, n // 5)
    n_arc = max(10, (3 * n) // 5)
    n_side = max(3, n - n_floor - n_arc + 2)
    floor = np.column_stack([np.linspace(0.0, y_floor, n_floor), np.full(n_floor, zk)])
    ang = np.linspace(-0.5 * math.pi, -0.5 * math.pi + turn, n_arc)
    arc = np.column_stack([cy + radius * np.cos(ang), cz + radius * np.sin(ang)])
    side_z = np.linspace(float(arc[-1, 1]), 0.0, n_side)
    side_y = float(arc[-1, 0]) + (side_z - float(arc[-1, 1])) * slope
    side_y[-1] = y_wl
    side = np.column_stack([side_y, side_z])
    wet = np.vstack([floor, arc[1:], side[1:]])
    wet[0] = (0.0, zk)
    wet[-1] = (y_wl, 0.0)
    # Arc-length resample. Height stays non-decreasing because the floor,
    # the bilge, and the flare each rise.
    dist = np.linalg.norm(np.diff(wet, axis=0), axis=1)
    arc_len = np.concatenate([[0.0], np.cumsum(dist)])
    targets = np.linspace(0.0, float(arc_len[-1]), n)
    y = np.interp(targets, arc_len, wet[:, 0])
    z = np.interp(targets, arc_len, wet[:, 1])
    y[0] = 0.0
    z[0] = zk
    y[-1] = y_wl
    z[-1] = 0.0
    for i in range(1, n):
        y[i] = max(float(y[i]), float(y[i - 1]))
        z[i] = max(float(z[i]), float(z[i - 1]))
    y[-1] = y_wl
    z[-1] = 0.0
    return np.column_stack([y, z])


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
    deadrise = max(0.0, float(params.deadrise_mid_deg))
    n_wet = N_SECTION // 2 + 1
    n_top = N_SECTION - n_wet + 1
    if z_k < -0.04:
        wet = _round_bilge_wet(y_wl, -z_k, deadrise, station.bilge_radius_m, station.flare_deg, n_wet)
    elif z_k < -1e-4:
        # Shallow ending: keep the DWL flare and a short round rise.
        depth = -z_k
        z = np.linspace(z_k, 0.0, n_wet)
        flare = math.radians(station.flare_deg)
        gain = y_wl
        span = depth
        slope = math.tan(flare)
        # Rise quickly off the keel, then follow the flare into the DWL.
        u = np.clip((z - z_k) / span, 0.0, 1.0)
        y = y_wl * (1.0 - (1.0 - u) ** 2)
        flare_y = y_wl + z * slope
        w = np.clip((u - 0.25) / 0.75, 0.0, 1.0)
        w = w * w * w * (w * (w * 6.0 - 15.0) + 10.0)
        y = (1.0 - w) * y + w * np.clip(flare_y, 0.0, y_wl)
        y[0] = 0.0
        y[-1] = y_wl
        y = np.maximum.accumulate(y)
        y[-1] = y_wl
        wet = np.column_stack([y, z])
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
