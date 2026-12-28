"""Fairness diagnostics on analytic prismatic bodies."""

from __future__ import annotations

from loftwright.fairing.diagnostics import compute_fairness_report
from loftwright.fairing.rabl import DiagonalSpec
from tests.test_rabl_fairing import _box_stations, _cylinder_stations


def test_box_and_cylinder_have_near_zero_batten_residual():
    box = compute_fairness_report(_box_stations(), (DiagonalSpec("Dbox", 0.20, 40.0),))
    assert box.max_batten_residual_mm < 1e-6
    assert box.diagnostics.rms_curvature_1_m <= box.diagnostics.max_abs_curvature_1_m
    cyl = compute_fairness_report(_cylinder_stations(), (DiagonalSpec("Dcyl", 0.0, 45.0),))
    assert cyl.max_batten_residual_mm < 1e-3
