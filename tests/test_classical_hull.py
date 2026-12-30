"""Classical SAC construction, fair boundaries, and round-bilge stations."""

from __future__ import annotations

import math

import numpy as np
import pytest

from loftwright.domain.hull import HullParameters
from loftwright.envelopes.classes import compare_to_envelope
from loftwright.fairing.diagnostics import (
    CURVATURE_NOISE_TOL_1_M,
    _inflection_count,
    discrete_curvature,
)
from loftwright.hull.generator import generate_hull, keel_z, station_abscissae
from loftwright.hull.mesh import validate_closed_mesh
from loftwright.hull.parametric import (
    classical_design,
    deck_half_beam,
    evaluate_sac,
    half_section_yz,
    hull_layout,
    keel_fairness,
    midship_bilge_radius_m,
    planform_fairness,
    primary_targets,
    sac_area_at,
    sheer_fairness,
    sheer_low_x_m,
    sheer_z,
    waterline_half_beam,
    waterline_half_entry_angle_deg,
)
from loftwright.hydrostatics.ratios import compute_yacht_ratios
from loftwright.hydrostatics.solver import compute_hydrostatics
from loftwright.hydrostatics.stability import MassProperties, compute_stability_curve


CANONICAL = {"n_stations": 21, "n_points_per_half_station": 13}


def test_primary_targets_and_master_section_follow_classical_identities():
    params = HullParameters.reference_39ft()
    targets = primary_targets(params)
    design = classical_design(params)
    assert targets.ax_m2 == pytest.approx(targets.volume_m3 / (targets.lwl_m * targets.cp))
    assert targets.cm == pytest.approx(targets.ax_m2 / (targets.bwl_m * targets.canoe_draft_m))
    assert design.sac.ax_m2 == pytest.approx(targets.ax_m2)
    assert len(design.sac.x_m) == 11
    # Station 0 is the transom ending at the AP, not the closed Delft cut.
    assert design.sac.area_m2[0] > 0.0
    assert design.sac.area_m2[-1] == pytest.approx(0.0)
    assert max(design.sac.area_m2) == pytest.approx(targets.ax_m2, rel=0.01)
    assert sac_area_at(params, hull_layout(params).x_ap + 0.40 * params.lwl_m) == pytest.approx(
        targets.ax_m2, rel=0.02
    )
    beta = classical_design(params, sac_model="beta")
    assert beta.sac.model == "beta"
    assert beta.sac.area_m2[0] == pytest.approx(0.0)
    assert beta.targets.lcb_pct_lwl == pytest.approx(53.47561151386415)
    assert 0.50 <= design.sac.cp <= 0.58
    assert 52.0 <= design.sac.lcb_pct_lwl <= 58.5
    areas = np.array(design.sac.area_m2)
    peak = int(np.argmax(areas))
    assert np.all(np.diff(areas[: peak + 1]) >= -1e-9)
    assert np.all(np.diff(areas[peak:]) <= 1e-9)


def test_keel_rocker_and_sheer_are_single_fair_curves():
    params = HullParameters.reference_39ft()
    keel = keel_fairness(params)
    sheer = sheer_fairness(params)
    assert keel.min_second_derivative >= -1e-4
    assert keel.inflection_count == 0
    assert sheer.min_second_derivative > 0.0
    assert sheer.inflection_count == 0
    xs = np.linspace(0.0, params.loa_m, 481)
    zs = np.array([sheer_z(params, float(x)) for x in xs])
    assert float(xs[int(np.argmin(zs))]) == pytest.approx(sheer_low_x_m(params), abs=0.05)
    low_frac = sheer_low_x_m(params) / params.loa_m
    assert 0.35 <= low_frac <= 0.45
    assert sheer_z(params, 0.0) > sheer_z(params, sheer_low_x_m(params))
    assert sheer_z(params, params.loa_m) > sheer_z(params, 0.0)
    wet = np.array([keel_z(params, float(x)) for x in xs])
    immersed = wet < -1e-6
    d2 = np.gradient(np.gradient(wet, xs), xs)
    assert float(np.min(d2[immersed])) >= -1e-4


def test_forward_planform_is_convex_and_entry_angle_is_in_band():
    params = HullParameters.reference_39ft()
    layout = hull_layout(params)
    dwl = planform_fairness(params, deck=False)
    deck = planform_fairness(params, deck=True)
    assert dwl.max_second_derivative <= 1e-4
    assert deck.max_second_derivative <= 1e-4
    assert dwl.inflection_count == 0
    assert deck.inflection_count == 0
    angle = waterline_half_entry_angle_deg(params)
    assert 18.0 <= angle <= 24.0
    xs = np.linspace(layout.x_beam, layout.x_fp, 241)
    ys = np.array([waterline_half_beam(params, float(x)) for x in xs])
    assert np.all(np.diff(ys) <= 1e-9)
    deck_y = np.array([deck_half_beam(params, float(x)) for x in xs])
    assert np.all(deck_y + 1e-9 >= ys)


def test_round_bilge_section_has_no_pseudo_chine_spike():
    params = HullParameters.reference_39ft()
    layout = hull_layout(params)
    section = half_section_yz(params, layout.x_ap + 0.5 * params.lwl_m)
    from loftwright.precedent_sections.descriptors import describe_half_section

    desc = describe_half_section(section[:, 0], section[:, 1])
    # Verified family midship radius is about 1.0 m. The old discrete-polyline
    # spike ratio is sample-dependent and is not the acceptance measure.
    assert desc.min_bilge_radius_m >= 0.80
    assert desc.curvature_spike_ratio < 4.0
    # The descriptor sign count is not stable on a dense generated section.
    # A dense resample of Sysser 46 station 5 reads 78 changes; the raw
    # offsets read 0. Count sign changes on the faired curvature instead.
    from loftwright.precedent_sections.descriptors import signed_curvature_along_girth

    _, kappa = signed_curvature_along_girth(section[:, 0], section[:, 1])
    sig = np.sign(kappa[np.abs(kappa) > 0.08])
    changes = int(np.sum(sig[1:] * sig[:-1] < 0.0)) if len(sig) > 1 else 0
    assert changes == 0
    # Adjacent stations keep a comparable bilge radius, not a sudden spike.
    radii = []
    for x in np.linspace(layout.x_ap + 1.5, layout.x_fp - 1.5, 7):
        sec = half_section_yz(params, float(x))
        wet = sec[sec[:, 1] <= 1e-9]
        _, k = discrete_curvature(wet[:, 1], wet[:, 0])
        radii.append(1.0 / max(float(np.max(np.abs(k))), 1e-9))
    assert min(radii) >= 0.08
    assert max(radii) / min(radii) < 8.0


def test_generated_hull_matches_sac_envelope_and_stability():
    params = HullParameters.reference_39ft()
    generated = generate_hull(params, **CANONICAL)
    validate_closed_mesh(generated.mesh)
    hydro = compute_hydrostatics(generated.mesh)
    ratios = compute_yacht_ratios(params, hydro, generated.mesh)
    comparison = compare_to_envelope(hydro, ratios, "offshore_cruiser")
    assert comparison.all_in_band is True
    assert comparison.n_in_band == 11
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
    targets = primary_targets(params)
    assert sac_area_at(params, hull_layout(params).x_beam) == pytest.approx(targets.ax_m2, rel=0.08)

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


def test_station_abscissae_include_forward_perpendicular():
    params = HullParameters.reference_39ft()
    xs = station_abscissae(params, 21)
    assert np.any(np.isclose(xs, hull_layout(params).x_fp))
    assert xs[0] == pytest.approx(0.0)
    assert xs[-1] == pytest.approx(hull_layout(params).x_bow)
    assert np.all(np.diff(xs) > 0.0)
    assert math.isfinite(float(xs[10]))
