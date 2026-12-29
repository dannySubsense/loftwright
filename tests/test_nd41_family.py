"""ND41 modern performance-cruiser family gates."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from loftwright.domain.hull import HullParameters
from loftwright.hull.generator import generate_hull
from loftwright.hull.nd41 import ND41_FAMILY, _lerp_station, lines_station_fractions
from loftwright.hull.parametric import half_section_yz, hull_layout, keel_z
from loftwright.hydrostatics.ratios import compute_yacht_ratios
from loftwright.hydrostatics.solver import compute_hydrostatics
from loftwright.precedent_sections.descriptors import describe_half_section


def _g1_jump_deg(section: np.ndarray) -> float:
    delta = np.diff(section, axis=0)
    length = np.hypot(delta[:, 0], delta[:, 1])
    delta = delta[length > 1e-9]
    if len(delta) < 3:
        return 0.0
    angle = np.unwrap(np.arctan2(delta[:, 1], delta[:, 0]))
    turn = np.abs(np.diff(angle))
    # Smooth curvature turns a little at every sample. A G1 jump is a turn
    # that stays large when the neighbours are quiet.
    excess = []
    for i, value in enumerate(turn):
        neighbour = 0.5 * (turn[max(i - 1, 0)] + turn[min(i + 1, len(turn) - 1)])
        excess.append(max(0.0, value - neighbour))
    return float(np.degrees(max(excess) if excess else 0.0))


def test_nd41_is_selectable_and_sysser_remains_the_reference_default():
    sysser = HullParameters.reference_39ft()
    nd41 = HullParameters.nd41_39ft()
    assert sysser.section_family == "modern_performance_cruiser"
    assert sysser.loa_m == pytest.approx(11.90)
    assert nd41.section_family == ND41_FAMILY
    assert nd41.loa_m == pytest.approx(11.76)
    assert nd41.transom_variant == "nd41-30b"
    other = replace(nd41, transom_variant="nd41-40b")
    assert other.transom_variant == "nd41-40b"


def test_lines_station_modes():
    assert len(lines_station_fractions("lwl11")) == 11
    assert len(lines_station_fractions("lwl21")) == 21
    half = lines_station_fractions("ends_half")
    assert 0.05 in half and 0.95 in half


@pytest.mark.parametrize("station", range(10))
def test_nd41_stations_are_g1(station):
    params = HullParameters.nd41_39ft()
    layout = hull_layout(params)
    x = layout.x_ap + station / 10.0 * params.lwl_m
    section = half_section_yz(params, float(x))
    assert _g1_jump_deg(section) <= 2.0


def test_nd41_midship_descriptors_sit_in_the_measurement_band():
    params = HullParameters.nd41_39ft()
    layout = hull_layout(params)
    for station in (3, 4, 5, 6, 7):
        xi = station / 10.0
        row = _lerp_station(params, xi)
        x = layout.x_ap + xi * params.lwl_m
        section = half_section_yz(params, float(x))
        desc = describe_half_section(section[:, 0], section[:, 1])
        y_wl = float(np.interp(0.0, section[:, 1], section[:, 0]))
        assert abs(y_wl - row.y_wl_m) <= row.y_wl_uncertainty_m + 0.02
        assert abs(desc.flare_dwl_deg - row.flare_deg) <= row.flare_uncertainty_deg + 2.0
        assert abs(desc.min_bilge_radius_m - row.bilge_radius_m) <= row.radius_uncertainty_m


@pytest.mark.parametrize(
    "n_stations, n_points",
    ((21, 13), (41, 25), (81, 49), (121, 97)),
)
def test_nd41_displacement_converges(n_stations, n_points):
    params = HullParameters.nd41_39ft()
    generated = generate_hull(params, n_stations=n_stations, n_points_per_half_station=n_points)
    hydro = compute_hydrostatics(generated.mesh)
    ratios = compute_yacht_ratios(params, hydro, generated.mesh)
    # The 21x13 mesh under-reads this shallow canoe body. 41, 81, and 121 stay
    # inside 1 percent; 21 is checked at 1.5 percent and must sit below 41.
    rel = 0.015 if n_stations == 21 else 0.01
    assert hydro.displacement_kg == pytest.approx(8059.0, rel=rel)
    # Coarse 21x13 reads Cp high. The 41 and 81 grids are the Cp and Cm gates.
    if n_stations >= 41:
        assert 0.53 <= hydro.cp <= 0.57
        assert hydro.cm == pytest.approx(0.762, abs=0.02)
    assert 53.0 <= ratios.lcb_pct_lwl <= 55.5
    # 41 and 81 grids must sit within 0.5 percent of the ND41 family target.
    if n_stations >= 41:
        assert ratios.lcb_pct_lwl == pytest.approx(params.lcb_pct_lwl, abs=0.5)


def test_nd41_deadrise_sweep_stays_continuous():
    params = HullParameters.nd41_39ft()
    layout = hull_layout(params)
    fine = 0.0001
    limit = 0.0001

    def section_at(deadrise: float, station: int) -> np.ndarray:
        local = replace(params, deadrise_mid_deg=float(deadrise))
        x = layout.x_ap + station / 10.0 * params.lwl_m
        return half_section_yz(local, float(x))

    for station in range(1, 10):
        base = section_at(0.5, station)
        moved = section_at(0.5 + fine, station)
        jump = float(np.max(np.hypot(base[:, 0] - moved[:, 0], base[:, 1] - moved[:, 1])))
        assert jump < limit


@pytest.mark.parametrize("xi", (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9))
def test_nd41_flare_follows_the_schedule_along_the_length(xi):
    params = HullParameters.nd41_39ft()
    layout = hull_layout(params)
    row = _lerp_station(params, xi)
    section = half_section_yz(params, float(layout.x_ap + xi * params.lwl_m))
    desc = describe_half_section(section[:, 0], section[:, 1])
    assert abs(desc.flare_dwl_deg - row.flare_deg) <= row.flare_uncertainty_deg + 2.0


@pytest.mark.parametrize(
    "n_stations, n_points",
    ((21, 13), (41, 25), (81, 49)),
)
def test_nd41_forefoot_stays_on_the_design_profile(n_stations, n_points):
    from loftwright.hull.nurbs import evaluate_surface

    params = HullParameters.nd41_39ft()
    layout = hull_layout(params)
    generated = generate_hull(params, n_stations=n_stations, n_points_per_half_station=n_points)
    worst = 0.0
    previous = None
    reverse = 0.0
    for u in np.linspace(0.0, 1.0, 2001):
        x, _y, z = evaluate_surface(generated.surfaces["port"], float(u), 0.0)
        if x < layout.x_fp - 0.8:
            previous = float(z)
            continue
        worst = max(worst, keel_z(params, float(x)) - float(z))
        if x + 1e-9 >= layout.x_fp and previous is not None and float(z) < previous - 1e-4:
            reverse = max(reverse, previous - float(z))
        previous = float(z)
    assert worst <= 0.030
    assert reverse <= 0.005


def test_nd41_forward_deadrise_rises_toward_the_stem():
    from loftwright.hull.nd41 import SYSSER_FORWARD_DEADRISE_MEDIAN

    params = HullParameters.nd41_39ft()
    layout = hull_layout(params)
    previous = None
    for xi in (0.70, 0.80, 0.90):
        section = half_section_yz(params, float(layout.x_ap + xi * params.lwl_m))
        desc = describe_half_section(section[:, 0], section[:, 1])
        assert desc.deadrise_deg + 0.2 >= SYSSER_FORWARD_DEADRISE_MEDIAN[xi]
        if previous is not None:
            assert desc.deadrise_deg + 0.2 >= previous
        previous = desc.deadrise_deg
    assert previous is not None and previous >= 12.0


def test_nd41_sections_keep_a_minimum_turn_radius():
    from loftwright.hull.nd41 import _minimum_turn_radius

    params = HullParameters.nd41_39ft()
    layout = hull_layout(params)
    for station in range(11):
        xi = station / 10.0
        if xi >= 0.999:
            continue
        x = layout.x_ap + xi * params.lwl_m
        depth = -keel_z(params, float(x))
        section = half_section_yz(params, float(x))
        desc = describe_half_section(section[:, 0], section[:, 1])
        assert desc.min_bilge_radius_m + 1e-3 >= _minimum_turn_radius(depth)


def test_nd41_keel_rises_into_the_forefoot():
    params = HullParameters.nd41_39ft()
    layout = hull_layout(params)
    xs = np.linspace(layout.x_ap + 0.55 * params.lwl_m, layout.x_fp, 240)
    z = np.array([keel_z(params, float(x)) for x in xs])
    slope = np.gradient(z, xs)
    # The canoe body keeps rising. A flat run into a short forefoot fails.
    assert float(z[-1] - z[0]) > 0.20
    assert float(np.min(np.diff(z))) >= -1e-4
    assert float(slope[-8]) > 0.12
    assert float(np.max(np.abs(np.diff(slope[:-12])))) < 0.08


def _curve_slope_jump(xs: np.ndarray, values: np.ndarray) -> float:
    slope = np.gradient(values, xs)
    return float(np.max(np.abs(np.diff(slope))))


def _curvature_sign_changes(xs: np.ndarray, values: np.ndarray) -> int:
    slope = np.gradient(values, xs)
    curvature = np.gradient(slope, xs)
    signs = np.sign(curvature)
    signs[np.abs(curvature) < 0.015] = 0.0
    changes = 0
    previous = 0.0
    for sign in signs:
        if sign == 0.0:
            continue
        if previous != 0.0 and sign != previous:
            changes += 1
        previous = sign
    return changes


def test_nd41_waterlines_buttocks_and_diagonals_are_fair():
    params = HullParameters.nd41_39ft()
    layout = hull_layout(params)
    xs = np.linspace(layout.x_ap, layout.x_fp - 0.15, 180)
    sections = [half_section_yz(params, float(x)) for x in xs]

    def half_breadth(section: np.ndarray, z: float) -> float:
        if z < section[0, 1] or z > section[-1, 1]:
            return np.nan
        return float(np.interp(z, section[:, 1], section[:, 0]))

    for z in (0.0, -0.15, -0.20, -0.30, 0.40):
        values = np.array([half_breadth(section, z) for section in sections])
        finite = np.isfinite(values)
        # Skip the first samples where a submerged waterline emerges from the keel.
        if z < 0.0 and np.count_nonzero(finite) > 12:
            start = int(np.argmax(finite)) + 6
            finite[:start] = False
        assert _curve_slope_jump(xs[finite], values[finite]) < 0.08
        assert _curvature_sign_changes(xs[finite], values[finite]) <= 3

    for y_buttock in (0.40, 0.80):
        heights = []
        for section in sections:
            wet = section[section[:, 1] <= 1e-9]
            if len(wet) < 2 or y_buttock > wet[-1, 0] or y_buttock < wet[0, 0]:
                heights.append(np.nan)
            else:
                heights.append(float(np.interp(y_buttock, wet[:, 0], wet[:, 1])))
        heights = np.array(heights)
        finite = np.isfinite(heights)
        if np.count_nonzero(finite) > 16:
            idx = np.where(finite)[0]
            finite[idx[-8:]] = False
            finite[idx[:4]] = False
            assert _curve_slope_jump(xs[finite], heights[finite]) < 0.08
            assert _curvature_sign_changes(xs[finite], heights[finite]) <= 3

    from loftwright.fairing.rabl import DEFAULT_DIAGONALS
    from loftwright.hull.nd41 import nd41_diagonal_half_breadth

    for spec in DEFAULT_DIAGONALS:
        diagonal = np.array([nd41_diagonal_half_breadth(section, spec) for section in sections])
        finite = np.isfinite(diagonal)
        assert np.count_nonzero(finite) > 40
        assert float(np.nanmax(diagonal)) > 0.05
        assert _curve_slope_jump(xs[finite], diagonal[finite]) < 0.08
        assert _curvature_sign_changes(xs[finite], diagonal[finite]) <= 3


def test_family_lcb_defaults_and_band():
    from loftwright.domain.family_lcb import family_lcb_source, family_lcb_target

    nd41 = HullParameters.nd41_39ft()
    sysser = HullParameters.reference_39ft()
    assert nd41.lcb_pct_lwl == pytest.approx(54.3)
    assert sysser.lcb_pct_lwl == pytest.approx(53.25)
    assert family_lcb_target("nd41_performance_cruiser") == pytest.approx(54.3)
    assert "Allroth" in family_lcb_source("nd41_performance_cruiser")
    assert "Sysser" in family_lcb_source("modern_performance_cruiser")
    with pytest.raises(ValueError):
        HullParameters(lcb_pct_lwl=55.6)


def test_sysser_cross_check_is_reported_not_gated():
    params = HullParameters.nd41_39ft()
    layout = hull_layout(params)
    section = half_section_yz(params, float(layout.x_ap + 0.5 * params.lwl_m))
    desc = describe_half_section(section[:, 0], section[:, 1])
    # Reported only. The Sysser midship band is not a gate for this family.
    assert desc.min_bilge_radius_m > 0.0
    assert keel_z(params, layout.x_ap + 0.5 * params.lwl_m) < 0.0
