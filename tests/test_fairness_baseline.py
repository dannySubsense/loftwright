"""Fairness baseline non-regression for the 39 ft loft."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from loftwright.fairing.baseline import RELATIVE_TOLERANCE, compare_to_baseline, measure_hull_fairness

BASELINE = Path(__file__).resolve().parents[1] / "data" / "fairness" / "baseline_main_5e980f4.json"


def test_fairness_baseline_file_documents_the_tolerance():
    payload = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert payload["schema"] == "loftwright.fairness.baseline.v1"
    assert payload["relative_tolerance"] == RELATIVE_TOLERANCE
    assert payload["dense_samples"] == 360
    assert payload["interior"]["end_zone_m"] == 0.30
    assert "end_features" in payload
    assert payload["waterline_z_m"] == [-0.40, -0.30, -0.20, -0.10, 0.0, 0.40, 0.90]
    kinds = {curve["kind"] for curve in payload["curves"]}
    assert {"waterline", "waterline_nurbs", "station", "u_isocurve", "v_isocurve", "diagonal", "keel"} <= kinds
    waterlines = [curve for curve in payload["curves"] if curve["kind"] == "waterline_nurbs"]
    assert len(waterlines) == 7
    assert all(len(curve["abscissa"]) >= 80 for curve in waterlines)
    assert all("curvature_1_m" in curve and "abscissa" in curve for curve in payload["curves"])


def test_current_hull_does_not_regress_the_fairness_baseline():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    current = measure_hull_fairness()
    failures = compare_to_baseline(current, baseline)
    assert failures == []
    # Sheer landing is an end feature and must stay on the baseline.
    # The forward keel-junction angle is reported separately: those stations
    # sit on the reshaped rocker.
    assert current["end_features"]["sheer_g1_deg"] <= baseline["end_features"]["sheer_g1_deg"] * 1.05 + 0.05


def _sample_kappa(x, z) -> float:
    import math
    import numpy as np

    heading = np.arctan2(np.diff(z), np.diff(x))
    ds = np.hypot(np.diff(x), np.diff(z))
    return float((heading[-1] - heading[0]) / max(float(np.sum(ds)), 1e-9))


def test_lofted_centreline_follows_the_profile():
    import numpy as np
    from loftwright.domain.hull import HullParameters
    from loftwright.hull.generator import generate_hull
    from loftwright.hull.nurbs import evaluate_surface
    from loftwright.hull.parametric import keel_z

    params = HullParameters.reference_39ft()
    generated = generate_hull(params, n_stations=21, n_points_per_half_station=13)
    worst = 0.0
    for u in np.linspace(0.0, 1.0, 4001):
        x, _y, z = evaluate_surface(generated.surfaces["port"], float(u), 0.0)
        worst = max(worst, abs(float(z) - keel_z(params, float(x))))
    assert worst <= 0.002


def test_forefoot_blend_is_g1_and_g2_at_both_ends():
    import math
    import numpy as np
    from loftwright.domain.hull import HullParameters
    from loftwright.hull.forefoot import bow_profile
    from loftwright.hull.parametric import keel_z

    params = HullParameters.reference_39ft()
    bow = bow_profile(params)
    assert bow.z_p == pytest.approx(-params.forefoot_depth_m, abs=1e-9)
    assert keel_z(params, bow.x_fp) == pytest.approx(0.0, abs=1e-9)
    # The straight stem is visible only above the stem tangent point.
    stem_show = bow.z_p + bow.tangent_m * math.cos(math.radians(params.stem_rake_deg))
    assert bow.z_join == pytest.approx(stem_show, abs=5e-4)

    xs = np.linspace(bow.x_local, bow.x_head, 5000)
    zs = np.array([keel_z(params, float(x)) for x in xs])
    arc = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(xs), np.diff(zs)))])
    sample_s = np.arange(0.0, float(arc[-1]), 0.002)
    sample_x = np.interp(sample_s, arc, xs)
    sample_z = np.interp(sample_s, arc, zs)
    heading = np.degrees(np.arctan2(np.diff(sample_z), np.diff(sample_x)))
    # A 0.8 R fillet turns about 0.8 deg per 2 mm. A knuckle is a jump above
    # that smooth turn. The review's 0.5 deg bound is the allowance past it.
    smooth_turn = math.degrees(0.002 / (0.8 * params.forefoot_radius_m))
    assert float(np.max(np.abs(np.diff(heading)))) < smooth_turn + 0.5

    mid_x = sample_x[:-1]
    fillet = (mid_x >= bow.x_start) & (mid_x <= bow.x_join)
    fillet_heading = np.unwrap(np.radians(heading[fillet]))
    fillet_s = sample_s[:-1][fillet]
    kappa = np.abs(np.diff(fillet_heading) / np.maximum(np.diff(fillet_s), 1e-9))
    min_radius = 1.0 / max(float(np.max(kappa)), 1e-9)
    assert min_radius >= 0.8 * params.forefoot_radius_m
    sampled_length = float(sample_s[sample_x <= bow.x_join][-1] - sample_s[sample_x >= bow.x_start][0])
    assert sampled_length == pytest.approx(bow.analytic_arc_length_m, rel=0.10)

    def heading_kappa(x0, x1, x2):
        h0 = math.atan2(keel_z(params, x1) - keel_z(params, x0), x1 - x0)
        h1 = math.atan2(keel_z(params, x2) - keel_z(params, x1), x2 - x1)
        ds = math.hypot(x1 - x0, keel_z(params, x1) - keel_z(params, x0))
        return math.degrees(h0), (h1 - h0) / max(ds, 1e-9)

    rocker_heading = math.degrees(
        math.atan2(bow.rocker_z[-1] - bow.rocker_z[-2], bow.rocker_x[-1] - bow.rocker_x[-2])
    )
    blend_start_heading = math.degrees(
        math.atan2(bow.blend_z[1] - bow.blend_z[0], bow.blend_x[1] - bow.blend_x[0])
    )
    blend_end_heading = math.degrees(
        math.atan2(bow.blend_z[-1] - bow.blend_z[-2], bow.blend_x[-1] - bow.blend_x[-2])
    )
    assert abs(blend_start_heading - rocker_heading) < 0.2
    assert abs(blend_end_heading - (90.0 - params.stem_rake_deg)) < 0.2
    blend_x = np.asarray(bow.blend_x)
    blend_z = np.asarray(bow.blend_z)
    start_kappa = _sample_kappa(blend_x[:4], blend_z[:4])
    end_kappa = _sample_kappa(blend_x[-4:], blend_z[-4:])
    rocker_kappa = _sample_kappa(np.asarray(bow.rocker_x[-4:]), np.asarray(bow.rocker_z[-4:]))
    assert abs(start_kappa - rocker_kappa) < 0.25
    assert abs(end_kappa) < 0.15
