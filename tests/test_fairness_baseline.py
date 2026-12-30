"""Fairness baseline non-regression for the 39 ft loft."""

from __future__ import annotations

import json
from pathlib import Path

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
