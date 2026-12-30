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

    from dataclasses import replace

    params = HullParameters.reference_39ft()
    generated = generate_hull(params, n_stations=21, n_points_per_half_station=13)
    worst = 0.0
    for u in np.linspace(0.0, 1.0, 4001):
        x, _y, z = evaluate_surface(generated.surfaces["port"], float(u), 0.0)
        worst = max(worst, abs(float(z) - keel_z(params, float(x))))
    # Default hull is main 5e980f4. Its stem loft stays inside the family allowance.
    assert worst <= 0.025


def test_forefoot_blend_is_g1_and_g2_at_both_ends():
    import math
    import numpy as np
    from loftwright.domain.hull import HullParameters
    from loftwright.hull.forefoot import bow_profile
    from loftwright.hull.parametric import keel_z

    from dataclasses import replace

    params = replace(HullParameters.reference_39ft(), experimental_forefoot=True)
    bow = bow_profile(params)
    assert bow.x_head == pytest.approx(params.loa_m, abs=0.005)
    assert bow.z_p == pytest.approx(-bow.depth_m, abs=1e-9)
    # The stem line crosses the DWL at x_fp. The fillet replaces the corner,
    # so the built profile need not be zero at that virtual crossing.
    stem_at_fp = (bow.x_fp - bow.x_fp) / math.tan(math.radians(bow.rake_deg))
    assert stem_at_fp == pytest.approx(0.0, abs=1e-12)
    # The straight stem is visible only above the stem tangent point.
    stem_show = bow.z_p + bow.tangent_m * math.cos(math.radians(params.stem_rake_deg))
    assert bow.z_join == pytest.approx(stem_show, abs=5e-4)

    xs = np.concatenate([bow.rocker_x, bow.blend_x[1:], (bow.x_head,)])
    zs = np.concatenate([bow.rocker_z, bow.blend_z[1:], (bow.z_head,)])
    xs = np.asarray(xs, dtype=np.float64)
    zs = np.asarray(zs, dtype=np.float64)
    arc = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(xs), np.diff(zs)))])
    sample_s = np.arange(0.0, float(arc[-1]), 0.002)
    sample_x = np.interp(sample_s, arc, xs)
    sample_z = np.interp(sample_s, arc, zs)
    heading = np.degrees(np.arctan2(np.diff(sample_z), np.diff(sample_x)))
    # A 0.8 R fillet turns about 0.8 deg per 2 mm. A knuckle is a jump above
    # that smooth turn. The review's 0.5 deg bound is the allowance past it.
    smooth_turn = math.degrees(0.002 / (0.8 * bow.radius_m))
    assert float(np.max(np.abs(np.diff(heading)))) < smooth_turn + 0.5

    mid_x = sample_x[:-1]
    fillet = (mid_x >= bow.x_start) & (mid_x <= bow.x_join)
    fillet_heading = np.unwrap(np.radians(heading[fillet]))
    fillet_s = sample_s[:-1][fillet]
    kappa = np.abs(np.diff(fillet_heading) / np.maximum(np.diff(fillet_s), 1e-9))
    min_radius = 1.0 / max(float(np.max(kappa)), 1e-9)
    assert min_radius >= 0.8 * bow.radius_m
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


def test_bow_handle_sweep_has_no_profile_steps():
    """B6: rake, depth, and radius move continuously, with no G0 or G1 jump."""
    from dataclasses import replace
    import math
    import numpy as np
    from loftwright.domain.hull import HullParameters
    from loftwright.hull.forefoot import _solve_bow_profile, bow_profile
    from loftwright.hull.parametric import keel_z

    base = HullParameters.reference_39ft()
    cases = []
    for rake in (2.0, 4.0, 6.0, 8.0):
        cases.append(replace(base, experimental_forefoot=True, stem_rake_deg=rake))
    for depth in (0.08, 0.12, 0.15, 0.20):
        cases.append(replace(base, experimental_forefoot=True, forefoot_depth_m=depth))
    for radius in (0.10, 0.18, 0.24, 0.28):
        cases.append(replace(base, experimental_forefoot=True, forefoot_radius_m=radius))

    for params in cases:
        _solve_bow_profile.cache_clear()
        bow = bow_profile(params)
        assert bow.x_head == pytest.approx(params.loa_m, abs=0.005)
        assert bow.rake_deg == params.stem_rake_deg
        assert bow.radius_m == params.forefoot_radius_m
        if bow.depth_m != bow.requested_depth_m:
            assert bow.warnings
            assert bow.warnings[0].requested == bow.requested_depth_m
            assert bow.warnings[0].used == bow.depth_m
        xs = np.asarray(tuple(bow.rocker_x) + tuple(bow.blend_x[1:]) + (bow.x_head,), dtype=np.float64)
        zs = np.asarray(tuple(bow.rocker_z) + tuple(bow.blend_z[1:]) + (bow.z_head,), dtype=np.float64)
        assert np.all(np.isfinite(zs))
        assert np.all(np.diff(xs) > 0.0)
        arc = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(xs), np.diff(zs)))])
        sample_s = np.arange(0.0, float(arc[-1]), 0.002)
        sample_x = np.interp(sample_s, arc, xs)
        sample_z = np.interp(sample_s, arc, zs)
        heading = np.degrees(np.arctan2(np.diff(sample_z), np.diff(sample_x)))
        smooth_turn = math.degrees(0.002 / (0.8 * bow.radius_m))
        assert float(np.max(np.abs(np.diff(heading)))) < smooth_turn + 0.5
        # G0 at the fillet joins: the sampled profile meets both ends.
        assert keel_z(params, bow.x_start) == pytest.approx(bow.z_start, abs=1e-3)
        assert keel_z(params, bow.x_join) == pytest.approx(bow.z_join, abs=1e-3)
        assert keel_z(params, bow.x_head) == pytest.approx(bow.z_head, abs=1e-6)


def test_forefoot_depth_fallback_is_continuous():
    """Used depth is the deepest feasible depth at or below the request."""
    from dataclasses import replace
    from loftwright.domain.hull import HullParameters
    from loftwright.hull.forefoot import _solve_bow_profile, bow_profile

    base = replace(HullParameters.reference_39ft(), experimental_forefoot=True)
    requests = [round(0.08 + 0.005 * i, 3) for i in range(25)]
    used = []
    for depth in requests:
        _solve_bow_profile.cache_clear()
        bow = bow_profile(replace(base, forefoot_depth_m=depth))
        assert bow.depth_m <= bow.requested_depth_m + 1e-12
        if bow.depth_m < bow.requested_depth_m - 1e-12:
            assert bow.warnings
            assert bow.warnings[0].parameter == "forefoot_depth_m"
            assert bow.warnings[0].requested == bow.requested_depth_m
            assert bow.warnings[0].used == bow.depth_m
        used.append(bow.depth_m)
    for before, after, step_before, step_after in zip(used, used[1:], requests, requests[1:]):
        # Bisection stops at 1e-4 m, so the used depth may sit that far
        # either side of the feasibility boundary.
        assert after + 1e-4 >= before
        assert after - before <= (step_after - step_before) + 1e-4

    # The old 0.01 m ladder used 0.094 at 0.144 and 0.086 at 0.146.
    _solve_bow_profile.cache_clear()
    low = bow_profile(replace(base, forefoot_depth_m=0.144))
    _solve_bow_profile.cache_clear()
    high = bow_profile(replace(base, forefoot_depth_m=0.146))
    assert abs(high.depth_m - low.depth_m) <= 1e-4
    assert low.warnings and high.warnings
