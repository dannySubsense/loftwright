"""Family-driven section loft, envelope gates, and SAC landing."""

from __future__ import annotations

import math

import numpy as np
import pytest

from loftwright.domain.hull import HullParameters
from loftwright.envelopes.classes import compare_to_envelope
from loftwright.fairing.diagnostics import compute_fairness_report
from loftwright.fairing.rabl import default_diagonals, extract_buttocks, extract_waterlines, stations_from_generated
from loftwright.hull.generator import generate_hull
from loftwright.hull.mesh import validate_closed_mesh
from loftwright.hull.parametric import (
    build_sectional_area_curve,
    evaluate_sac,
    half_section_yz,
    hull_layout,
    keel_fairness,
    planform_fairness,
    primary_targets,
    sheer_fairness,
)
from loftwright.hull.sections import (
    available_section_families,
    curvature_along_arc_length,
    generate_half_section,
    station_handles,
)
from loftwright.hydrostatics.ratios import compute_yacht_ratios
from loftwright.hydrostatics.solver import compute_hydrostatics
from loftwright.hydrostatics.stability import MassProperties, compute_stability_curve
from loftwright.precedent_sections.analysis import scale_factor_to_lwl
from loftwright.precedent_sections.descriptors import describe_half_section
from loftwright.precedent_sections.loader import load_precedent_sections

# Corrected descriptors, family stations scaled uniformly to the 10.80 m LWL.
# Tolerances are stated Loftwright choices for a fourth hull against a
# three-hull min/max envelope.
# New descriptor pipeline on the unchanged Sysser offsets. The family mean
# station-7 girth is 1.466 m against a three-hull maximum of 1.381 m, and the
# station-5 mean girth is 1.194 m against 1.164 m. The gate therefore allows
# 0.03 m on radius, 0.10 m on girth, and 0.5 deg on flare.
RADIUS_TOL_M = 0.03
GIRTH_TOL_M = 0.10
FLARE_TOL_DEG = 0.5
CURVATURE_PEAK_FACTOR = 1.5
GATED_STATIONS = (1, 2, 3, 4, 5, 6, 7, 8, 9)

CANONICAL = {"n_stations": 21, "n_points_per_half_station": 13}


def test_primary_targets_follow_the_parametric_study():
    params = HullParameters.reference_39ft()
    targets = primary_targets(params)
    assert params.lwl_m == pytest.approx(10.80)
    assert params.canoe_body_draft_m == pytest.approx(0.557)
    assert params.prismatic_target == pytest.approx(0.553)
    assert params.midship_coeff_target == pytest.approx(0.729)
    assert targets.bwl_m == pytest.approx(3.242, abs=0.002)
    # Closed DSYHS sections give family LCB 53.25% from the FP. SOR LCB 55.4%
    # stays in the SOR; the loft follows the family shape until that is signed off.
    assert targets.lcb_pct_lwl == pytest.approx(53.25035624658552, abs=0.05)
    assert targets.cp == pytest.approx(0.566, abs=0.002)
    assert targets.displacement_kg == pytest.approx(8059.0, abs=2.0)
    hulls = {hull.hull_id: hull for hull in load_precedent_sections()}
    cps = [hulls[name].cp for name in ("dsyhs-sysser-46", "dsyhs-sysser-47", "dsyhs-sysser-48")]
    cms = [hulls[name].cm for name in ("dsyhs-sysser-46", "dsyhs-sysser-47", "dsyhs-sysser-48")]
    assert params.prismatic_target == pytest.approx(sum(cps) / 3.0, abs=0.001)
    assert params.midship_coeff_target == pytest.approx(sum(cms) / 3.0, abs=0.001)


def test_section_api_selects_a_family_and_rejects_blending():
    assert "modern_performance_cruiser" in available_section_families()
    assert "ior_cruiser_racer" in available_section_families()
    params = HullParameters.reference_39ft()
    layout = hull_layout(params)
    mid = half_section_yz(params, layout.x_beam)
    with pytest.raises(ValueError, match="blending is deferred"):
        half_section_yz(
            params,
            layout.x_beam,
            blend_family="ior_cruiser_racer",
            blend=1.0,
        )
    with pytest.raises(ValueError, match="blending is deferred"):
        station_handles(0.4, blend_family="ior_cruiser_racer", blend=0.5)
    with pytest.raises(ValueError, match="blending is deferred"):
        build_sectional_area_curve(params, blend_family="ior_cruiser_racer", blend=0.5)
    dry = generate_half_section(-0.2, 1.0, 1.2, 1.5, xi=0.5, lwl_m=10.8)
    assert dry[0, 0] == pytest.approx(0.0)
    assert dry[-1, 0] == pytest.approx(1.5)
    assert mid[-1, 0] > 0.0


def _scaled_family_descriptors(station: int, lwl_m: float):
    rows = []
    for hull in load_precedent_sections():
        if hull.family != "modern_performance_cruiser":
            continue
        scale = scale_factor_to_lwl(hull.lwl_m, lwl_m)
        st = hull.stations[station]
        rows.append(
            describe_half_section(
                [v * scale for v in st["half_breadth_m"]],
                [v * scale for v in st["z_m"]],
            )
        )
    return rows


def test_gated_stations_sit_in_the_scaled_family_envelope():
    params = HullParameters.reference_39ft()
    layout = hull_layout(params)
    for station in GATED_STATIONS:
        family = _scaled_family_descriptors(station, params.lwl_m)
        x = layout.x_ap + (station / 10.0) * params.lwl_m
        section = half_section_yz(params, float(x))
        desc = describe_half_section(section[:, 0], section[:, 1])
        r_lo = min(item.min_bilge_radius_m for item in family) - RADIUS_TOL_M
        r_hi = max(item.min_bilge_radius_m for item in family) + RADIUS_TOL_M
        g_lo = min(item.turn_girth_m for item in family) - GIRTH_TOL_M
        g_hi = max(item.turn_girth_m for item in family) + GIRTH_TOL_M
        f_lo = min(item.flare_dwl_deg for item in family) - FLARE_TOL_DEG
        f_hi = max(item.flare_dwl_deg for item in family) + FLARE_TOL_DEG
        k_max = max(item.max_curvature_per_m for item in family)
        assert r_lo <= desc.min_bilge_radius_m <= r_hi, (station, desc.min_bilge_radius_m, r_lo, r_hi)
        assert g_lo <= desc.turn_girth_m <= g_hi, (station, desc.turn_girth_m, g_lo, g_hi)
        assert f_lo <= desc.flare_dwl_deg <= f_hi, (station, desc.flare_dwl_deg, f_lo, f_hi)
        assert desc.max_curvature_per_m <= CURVATURE_PEAK_FACTOR * k_max, (
            station,
            desc.max_curvature_per_m,
            k_max,
        )


def _sign_changes(y, z) -> int:
    from loftwright.precedent_sections.descriptors import signed_curvature_along_girth

    _, kappa = signed_curvature_along_girth(y, z)
    sig = np.sign(kappa[np.abs(kappa) > 0.08])
    if len(sig) < 2:
        return 0
    return int(np.sum(sig[1:] * sig[:-1] < 0.0))


def test_stations_nest_and_keep_family_curvature_sign():
    params = HullParameters.reference_39ft()
    layout = hull_layout(params)
    sections = [
        half_section_yz(params, float(layout.x_ap + (i / 10.0) * params.lwl_m))
        for i in range(11)
    ]
    for station in range(1, 10):
        family_changes = [
            _sign_changes(
                np.asarray(hull.stations[station]["half_breadth_m"]),
                np.asarray(hull.stations[station]["z_m"]),
            )
            for hull in load_precedent_sections()
            if hull.family == "modern_performance_cruiser"
        ]
        allowed = max(family_changes)
        assert _sign_changes(sections[station][:, 0], sections[station][:, 1]) <= allowed

    # Fair endings: the transom stays inside station 1, and the FP stays
    # inside station 9, wherever the cuts share a height.
    for zq in np.linspace(-0.05, 1.05, 12):
        def _y(section, z_query):
            if z_query < section[0, 1] - 1e-9 or z_query > section[-1, 1] + 1e-9:
                return None
            return float(np.interp(z_query, section[:, 1], section[:, 0]))

        y0, y1 = _y(sections[0], float(zq)), _y(sections[1], float(zq))
        y9, y10 = _y(sections[9], float(zq)), _y(sections[10], float(zq))
        if y0 is not None and y1 is not None:
            assert y0 <= y1 + 1e-3
        if y9 is not None and y10 is not None:
            assert y10 <= y9 + 1e-3
    for i in range(2, 5):
        for zq in np.linspace(-0.4, 1.0, 15):
            ya = float(np.interp(zq, sections[i - 1][:, 1], sections[i - 1][:, 0])) if sections[i - 1][0, 1] <= zq <= sections[i - 1][-1, 1] else None
            yb = float(np.interp(zq, sections[i][:, 1], sections[i][:, 0])) if sections[i][0, 1] <= zq <= sections[i][-1, 1] else None
            if ya is not None and yb is not None:
                assert yb + 1e-3 >= ya
    for i in range(6, 11):
        for zq in np.linspace(-0.3, 1.0, 14):
            ya = float(np.interp(zq, sections[i - 1][:, 1], sections[i - 1][:, 0])) if sections[i - 1][0, 1] <= zq <= sections[i - 1][-1, 1] else None
            yb = float(np.interp(zq, sections[i][:, 1], sections[i][:, 0])) if sections[i][0, 1] <= zq <= sections[i][-1, 1] else None
            if ya is not None and yb is not None:
                assert yb <= ya + 1e-3


def test_midship_curve_is_continuous_and_curvature_is_arc_length_based():
    params = HullParameters.reference_39ft()
    layout = hull_layout(params)
    section = half_section_yz(params, layout.x_ap + 0.5 * params.lwl_m)
    # Envelope gates wait for the resampled descriptor fix on the base branch.
    # This check only asks that the midship is one monotone curve and that
    # curvature taken on an arc-length resample has no knuckle spike.
    assert np.all(np.diff(section[:, 0]) >= -1e-9)
    assert np.all(np.diff(section[:, 1]) >= -1e-9)
    _, kappa = curvature_along_arc_length(section[:, 0], section[:, 1], n=161, smooth=5)
    # Sparse quarter-circle plus a vertical topside must not collapse the radius.
    ang = np.linspace(0.0, 0.5 * np.pi, 20)
    y = 2.0 * np.sin(ang)
    z = -2.0 * np.cos(ang)
    y = np.concatenate([y, [2.0, 2.0]])
    z = np.concatenate([z, [0.6, 1.2]])
    s_arc, kappa_arc = curvature_along_arc_length(y, z, n=161, smooth=5)
    # Read the circular part only. The join to the vertical topside is a
    # real curvature change and is not the arc radius.
    arc = (s_arc > 0.25 * s_arc[-1]) & (s_arc < 0.55 * s_arc[-1])
    radius = 1.0 / max(float(np.median(np.abs(kappa_arc[arc]))), 1e-9)
    assert radius == pytest.approx(2.0, rel=0.12)
    peak = float(np.max(np.abs(kappa)))
    median = float(np.median(np.abs(kappa)))
    assert peak > 0.0
    assert peak / max(median, 1e-9) < 6.0
    assert 1.0 / peak >= 0.50


def test_generated_hull_meets_sac_envelope_fairness_and_stability():
    params = HullParameters.reference_39ft()
    generated = generate_hull(params, **CANONICAL)
    validate_closed_mesh(generated.mesh)
    hydro = compute_hydrostatics(generated.mesh)
    ratios = compute_yacht_ratios(params, hydro, generated.mesh)
    comparison = compare_to_envelope(hydro, ratios, "offshore_cruiser")
    assert comparison.all_in_band is True
    evaluation = evaluate_sac(
        params,
        ratios.sectional_area_x_m,
        ratios.sectional_area_m2,
        actual_cp=hydro.cp,
        actual_cm=hydro.cm,
        actual_lcb_pct_lwl=ratios.lcb_pct_lwl,
    )
    targets = primary_targets(params)
    assert evaluation.rms_area_error_m2 <= 0.02
    assert hydro.cp == pytest.approx(targets.cp, abs=0.005)
    assert hydro.cm == pytest.approx(params.midship_coeff_target, abs=0.05)
    from loftwright.hull.family_sac import sac_coefficients
    from loftwright.hull.parametric import build_sectional_area_curve

    _volume, _amax, _cp, built_lcb = sac_coefficients(
        np.asarray(build_sectional_area_curve(params).area_m2), params.lwl_m
    )
    assert ratios.lcb_pct_lwl == pytest.approx(built_lcb, abs=0.5)

    keel = keel_fairness(params)
    sheer = sheer_fairness(params)
    dwl = planform_fairness(params, deck=False)
    deck = planform_fairness(params, deck=True)
    assert keel.min_second_derivative >= -1e-4
    assert keel.inflection_count == 0
    assert sheer.inflection_count == 0
    assert dwl.inflection_count == 0
    assert deck.inflection_count == 0

    stations = stations_from_generated(generated)
    waterlines = extract_waterlines(stations, (-0.28, -0.12, 0.0))
    buttocks = extract_buttocks(stations, (0.4, 0.8, 1.2))
    assert len(waterlines) == 3
    assert len(buttocks) == 3
    report = compute_fairness_report(
        stations,
        default_diagonals(),
        sectional_area_x_m=ratios.sectional_area_x_m,
        sectional_area_m2=ratios.sectional_area_m2,
    )
    assert report.diagnostics.max_abs_curvature_1_m >= 0.0
    assert math.isfinite(report.max_batten_residual_mm)

    mass = MassProperties(hydro.displacement_kg, hydro.lcb_m, -0.35, 0.0)
    curve = compute_stability_curve(
        generated.mesh,
        mass,
        heel_max_deg=150.0,
        heel_step_deg=10.0,
        free_to_trim=True,
    )
    assert curve.initial_gm_m > 0.0
    assert curve.avs_deg is not None and curve.avs_deg >= 120.0
    assert curve.max_gz_m > 0.4


# Published DSYHS hydrostatics, DOI 10.4121/21501375, at 10 m LWL.
PUBLISHED_DSYHS = {
    "dsyhs-sysser-46": 6.424,
    "dsyhs-sysser-47": 6.096,
    "dsyhs-sysser-48": 6.260,
}


def test_closed_dsyhs_volumes_match_published_hydrostatics():
    from loftwright.hull.family_sac import sac_coefficients, scaled_hull_areas

    for hull_id, published in PUBLISHED_DSYHS.items():
        areas = np.asarray(scaled_hull_areas(hull_id, 10.0))
        volume, _, _, _ = sac_coefficients(areas, 10.0)
        assert volume == pytest.approx(published, rel=0.01)


def test_default_section_path_is_continuous_in_deadrise():
    from dataclasses import replace

    from loftwright.hull.sections import mean_family_section

    params = HullParameters.reference_39ft()
    layout = hull_layout(params)
    x = layout.x_ap + 0.1 * params.lwl_m
    base = half_section_yz(params, float(x))
    family_y, family_z = mean_family_section(0.1, lwl_m=params.lwl_m)
    # The default station is the fitted family curve, not the tangent schedule.
    assert base.shape[0] == len(family_y)

    radii = []
    for deadrise in np.linspace(0.40, 0.80, 9):
        trial = replace(params, deadrise_mid_deg=float(deadrise))
        section = half_section_yz(trial, float(x))
        radii.append(describe_half_section(section[:, 0], section[:, 1]).min_bilge_radius_m)
    steps = np.abs(np.diff(radii))
    assert float(np.max(steps)) < 0.04
    near = replace(params, deadrise_mid_deg=0.60)
    next_step = replace(params, deadrise_mid_deg=0.61)
    r0 = describe_half_section(half_section_yz(near, float(x))[:, 0], half_section_yz(near, float(x))[:, 1]).min_bilge_radius_m
    r1 = describe_half_section(half_section_yz(next_step, float(x))[:, 0], half_section_yz(next_step, float(x))[:, 1]).min_bilge_radius_m
    assert abs(r1 - r0) < 0.02


def test_section_points_stay_continuous_through_deadrise():
    from dataclasses import replace

    params = HullParameters.reference_39ft()
    layout = hull_layout(params)
    fine_step = 0.0001
    jump_limit_m = 0.0001  # 0.1 mm
    # Bisect any interval whose station points move by at least 0.1 mm.
    bisect_threshold_m = jump_limit_m

    cache: dict[float, dict[int, np.ndarray]] = {}

    def sections_at(deadrise: float) -> dict[int, np.ndarray]:
        key = round(float(deadrise), 10)
        cached = cache.get(key)
        if cached is not None:
            return cached
        local = replace(params, deadrise_mid_deg=key)
        sampled = {}
        for station in range(1, 10):
            x = float(layout.x_ap + station / 10.0 * params.lwl_m)
            sampled[station] = half_section_yz(local, x)
        cache[key] = sampled
        return sampled

    def point_move(left: np.ndarray, right: np.ndarray) -> float:
        return float(np.max(np.hypot(left[:, 0] - right[:, 0], left[:, 1] - right[:, 1])))

    def jump(station: int, centre: float, step: float) -> float:
        left = sections_at(centre - 0.5 * step)[station]
        right = sections_at(centre + 0.5 * step)[station]
        return point_move(left, right)

    # Larry's round 3, 4, and 5 points, including the active-set jumps.
    for station, centre in (
        (6, 0.393),
        (8, 0.634725),
        (5, 0.039725),
        (7, 1.730225),
        (5, 2.245025),
        (7, 2.4649),
        (8, 0.1477),
        (6, 2.245025),
        (5, 1.72),
        (5, 1.90185),
        (5, 2.01295),
        (9, 0.1757),
        (7, 0.1757),
        (7, 1.90185),
    ):
        assert jump(station, centre, fine_step) < jump_limit_m

    def bisect(station: int, lo: float, hi: float, moved: float) -> None:
        step = hi - lo
        if step <= fine_step + 1e-15:
            assert moved < jump_limit_m, (station, lo, hi, moved)
            return
        if moved < bisect_threshold_m:
            return
        mid = 0.5 * (lo + hi)
        left = point_move(sections_at(lo)[station], sections_at(mid)[station])
        right = point_move(sections_at(mid)[station], sections_at(hi)[station])
        # A jump keeps most of the move in one half. A smooth slope splits
        # it, and the move at a 0.0001 deg step is then the coarse move
        # scaled by the step ratio.
        shrunk = left <= 0.60 * moved and right <= 0.60 * moved
        scaled = moved * (fine_step / step)
        if shrunk and scaled < jump_limit_m:
            return
        bisect(station, lo, mid, left)
        bisect(station, mid, hi, right)

    grid = np.linspace(0.0, 3.0, 61)
    samples = [sections_at(float(deadrise)) for deadrise in grid]
    for station in range(1, 10):
        for index in range(len(grid) - 1):
            lo = float(grid[index])
            hi = float(grid[index + 1])
            moved = point_move(samples[index][station], samples[index + 1][station])
            bisect(station, lo, hi, moved)

def test_canonical_forefoot_follows_the_design_stem():
    from loftwright.hull.generator import keel_z
    from loftwright.hull.nurbs import evaluate_surface

    params = HullParameters.reference_39ft()
    layout = hull_layout(params)
    generated = generate_hull(params, **CANONICAL)
    surface = generated.surfaces["port"]
    worst = 0.0
    previous = None
    for u in np.linspace(0.0, 1.0, 401):
        x, _y, z = evaluate_surface(surface, float(u), 0.0)
        if x < layout.x_fp - 1e-6:
            previous = float(z)
            continue
        worst = max(worst, keel_z(params, float(x)) - float(z))
        if previous is not None:
            assert float(z) + 1e-4 >= previous
        previous = float(z)
    assert worst <= 0.025


def _stem_deviation_m(params, n_stations: int, n_points: int) -> tuple[float, float]:
    from loftwright.hull.generator import keel_z
    from loftwright.hull.nurbs import evaluate_surface

    layout = hull_layout(params)
    generated = generate_hull(params, n_stations=n_stations, n_points_per_half_station=n_points)
    worst = 0.0
    reverse = 0.0
    previous = None
    # Sample the lofted centreline between stations, including the forefoot
    # just aft of the FP. Station vertices sit on the design profile.
    for u in np.linspace(0.0, 1.0, 2001):
        x, _y, z = evaluate_surface(generated.surfaces["port"], float(u), 0.0)
        if x < layout.x_fp - 0.8:
            previous = float(z)
            continue
        worst = max(worst, keel_z(params, float(x)) - float(z))
        if x + 1e-9 >= layout.x_fp and previous is not None and float(z) < previous - 1e-4:
            reverse = max(reverse, previous - float(z))
        previous = float(z)
    return worst, reverse


@pytest.mark.parametrize("loa_m", (11.90, 11.76))
@pytest.mark.parametrize(
    "n_stations, n_points",
    ((21, 13), (22, 13), (31, 19), (41, 25), (81, 49)),
)
def test_stem_follows_the_design_profile_on_each_grid(loa_m, n_stations, n_points):
    from dataclasses import replace

    params = replace(HullParameters.reference_39ft(), loa_m=loa_m)
    worst, reverse = _stem_deviation_m(params, n_stations, n_points)
    assert worst <= 0.030
    assert reverse <= 0.005


@pytest.mark.parametrize(
    "n_stations, n_points, displacement_tol",
    ((21, 13, 0.020), (41, 25, 0.010), (81, 49, 0.005)),
)
def test_mesh_converges_to_the_built_sac(n_stations, n_points, displacement_tol):
    from loftwright.hull.family_sac import sac_coefficients
    from loftwright.hull.parametric import build_sectional_area_curve

    params = HullParameters.reference_39ft()
    generated = generate_hull(params, n_stations=n_stations, n_points_per_half_station=n_points)
    hydro = compute_hydrostatics(generated.mesh)
    ratios = compute_yacht_ratios(params, hydro, generated.mesh)
    evaluation = evaluate_sac(
        params,
        ratios.sectional_area_x_m,
        ratios.sectional_area_m2,
        actual_cp=hydro.cp,
        actual_cm=hydro.cm,
        actual_lcb_pct_lwl=ratios.lcb_pct_lwl,
    )
    sac = build_sectional_area_curve(params)
    volume, _amax, _cp, lcb = sac_coefficients(np.asarray(sac.area_m2), params.lwl_m)
    targets = primary_targets(params)
    assert evaluation.rms_area_error_m2 <= 0.02
    assert hydro.cp == pytest.approx(targets.cp, abs=0.005)
    # The built curve includes the AP ending, which moves LCB aft of the
    # closed family shape. The mesh is gated against that built curve.
    assert ratios.lcb_pct_lwl == pytest.approx(lcb, abs=0.5)
    assert hydro.displacement_m3 == pytest.approx(volume, rel=displacement_tol)


def test_default_sections_are_monotone_and_keep_family_curvature():
    params = HullParameters.reference_39ft()
    layout = hull_layout(params)
    for station in range(1, 10):
        section = half_section_yz(params, float(layout.x_ap + (station / 10.0) * params.lwl_m))
        assert np.all(np.diff(section[:, 0]) >= -1e-9)
        assert np.all(np.diff(section[:, 1]) >= -1e-9)
        family_changes = []
        for hull in load_precedent_sections():
            if hull.family != "modern_performance_cruiser":
                continue
            family_changes.append(
                _sign_changes(
                    np.asarray(hull.stations[station]["half_breadth_m"]),
                    np.asarray(hull.stations[station]["z_m"]),
                )
            )
        assert _sign_changes(section[:, 0], section[:, 1]) <= max(family_changes)
