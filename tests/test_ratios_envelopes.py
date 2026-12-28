"""Yacht ratios, hull-class envelopes, and the default 39 ft cruiser."""

from __future__ import annotations

import pytest

from loftwright.domain.hull import HullParameters
from loftwright.envelopes.classes import HULL_CLASS_ENVELOPES, compare_to_envelope
from loftwright.fairing.diagnostics import FAIRNESS_TOLERANCE_NOTES, compute_fairness_diagnostics
from loftwright.fairing.rabl import default_diagonals, stations_from_generated
from loftwright.hull.generator import generate_hull
from loftwright.hydrostatics.ratios import compute_yacht_ratios
from loftwright.hydrostatics.solver import compute_hydrostatics


def test_default_39ft_ratios_and_offshore_cruiser_envelope():
    params = HullParameters.reference_39ft()
    generated = generate_hull(params, n_stations=21, n_points_per_half_station=13)
    hydro = compute_hydrostatics(generated.mesh)
    ratios = compute_yacht_ratios(params, hydro, generated.mesh)
    assert 7000.0 <= hydro.displacement_kg <= 8500.0
    assert ratios.dl_ratio > 0.0
    assert ratios.volume_over_lwl_cubed == pytest.approx(hydro.displacement_m3 / params.lwl_m ** 3)
    assert ratios.lwl_to_bwl == pytest.approx(params.lwl_m / ratios.bwl_m)
    assert ratios.bwl_to_canoe_draft == pytest.approx(ratios.bwl_m / params.canoe_body_draft_m)
    assert 50.0 < ratios.lcb_pct_lwl < 60.0
    assert ratios.lcb_minus_lcf_pct_lwl == pytest.approx(ratios.lcb_pct_lwl - ratios.lcf_pct_lwl)
    assert ratios.wetted_surface_m2 > 10.0
    assert ratios.wetted_surface_ratio == pytest.approx(
        ratios.wetted_surface_m2 / hydro.displacement_m3 ** (2.0 / 3.0)
    )
    assert len(ratios.sectional_area_m2) == 21
    assert max(ratios.sectional_area_m2) > 0.5
    comparison = compare_to_envelope(hydro, ratios, "offshore_cruiser")
    assert comparison.all_in_band is True
    assert comparison.n_below == 0
    assert comparison.n_above == 0
    for metric in comparison.metrics:
        assert metric.status == "in_band"


def test_envelope_reports_below_and_above_with_signed_deltas():
    params = HullParameters.reference_39ft()
    generated = generate_hull(params, n_stations=15, n_points_per_half_station=11)
    hydro = compute_hydrostatics(generated.mesh)
    ratios = compute_yacht_ratios(params, hydro, generated.mesh)
    light = compare_to_envelope(hydro, ratios, "light_racer")
    heavy = compare_to_envelope(hydro, ratios, "heavy_traditional_cruiser")
    assert light.all_in_band is False or heavy.all_in_band is False
    statuses = {row.status for row in light.metrics + heavy.metrics}
    assert statuses <= {"in_band", "below", "above"}
    for row in light.metrics:
        if row.status == "below":
            assert row.delta_to_nearest_bound < 0.0
            assert row.value < row.low
        elif row.status == "above":
            assert row.delta_to_nearest_bound > 0.0
            assert row.value > row.high
        else:
            assert row.low <= row.value <= row.high


def test_known_hull_classes_are_transparent_and_complete():
    assert set(HULL_CLASS_ENVELOPES) == {
        "offshore_cruiser",
        "cruiser_racer",
        "light_racer",
        "heavy_traditional_cruiser",
    }
    with pytest.raises(ValueError, match="unknown hull class"):
        compare_to_envelope(
            compute_hydrostatics(generate_hull(n_stations=11, n_points_per_half_station=9).mesh),
            compute_yacht_ratios(
                HullParameters.reference_39ft(),
                compute_hydrostatics(generate_hull(n_stations=11, n_points_per_half_station=9).mesh),
                generate_hull(n_stations=11, n_points_per_half_station=9).mesh,
            ),
            "orc_mystery",
        )


def test_fairness_diagnostics_document_loftwright_tolerances():
    generated = generate_hull(n_stations=15, n_points_per_half_station=11)
    stations = stations_from_generated(generated)
    diagnostics = compute_fairness_diagnostics(stations, default_diagonals())
    assert diagnostics.max_abs_curvature_1_m >= diagnostics.rms_curvature_1_m
    assert diagnostics.inflection_count >= 0
    assert "Loftwright engineering choices" in FAIRNESS_TOLERANCE_NOTES
    assert "Rabl" in FAIRNESS_TOLERANCE_NOTES
    assert "max_batten_residual_mm" in diagnostics.notes
    assert "consistency_max_error_mm" in diagnostics.notes
