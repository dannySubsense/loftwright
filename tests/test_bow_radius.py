"""Bow-radius rails on the already-faired default hull."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pytest
import rhino3dm

from loftwright.domain.hull import HullParameters
from loftwright.fairing.baseline import compare_to_baseline, measure_hull_fairness
from loftwright.hull.bow_radius import (
    apply_bow_radius,
    pchip_radius,
    rolling_ball_setback_m,
)
from loftwright.hull.generator import generate_hull
from loftwright.hull.nurbs import evaluate_surface
from loftwright.hydrostatics.ratios import report_built_lcb

BASELINE = Path(__file__).resolve().parents[1] / "data" / "fairness" / "baseline_main_5e980f4.json"
OFFSETS = Path(__file__).resolve().parent / "fixtures" / "main_5e980f4_offsets.json"


def _radius_params(**overrides) -> HullParameters:
    payload = {"bow_method": "radius"}
    payload.update(overrides)
    return replace(HullParameters.reference_39ft(), **payload)


def test_default_hull_stays_bit_identical_with_bow_radius_available():
    golden = json.loads(OFFSETS.read_text(encoding="utf-8"))
    params = HullParameters.reference_39ft()
    assert params.bow_method == "loft"
    generated = generate_hull(
        params,
        n_stations=int(golden["n_stations"]),
        n_points_per_half_station=int(golden["n_points_per_half_station"]),
    )
    assert generated.bow_radius is None
    port = np.asarray(generated.station_grids["port"], dtype=np.float64)
    for i, row in enumerate(golden["port_yz_m"]):
        np.testing.assert_allclose(port[i, :, 1:], np.asarray(row), rtol=0.0, atol=1e-9)


def test_bow_radius_leaves_the_hull_surfaces_unchanged():
    base = generate_hull(HullParameters.reference_39ft(), n_stations=21, n_points_per_half_station=13)
    edited = generate_hull(_radius_params(), n_stations=21, n_points_per_half_station=13)
    assert edited.bow_radius is not None
    for side in ("port", "starboard"):
        for u in np.linspace(0.0, 1.0, 9):
            for v in (0.0, 0.5, 1.0):
                a = evaluate_surface(base.surfaces[side], float(u), float(v))
                b = evaluate_surface(edited.surfaces[side], float(u), float(v))
                assert float(np.max(np.abs(a - b))) == 0.0


def test_pchip_radius_does_not_overshoot_non_decreasing_anchors():
    anchors = HullParameters.reference_39ft().bow_radius_anchors
    previous = -1.0
    for t in np.linspace(0.0, 1.0, 41):
        radius = pchip_radius(anchors, float(t))
        assert radius + 1e-15 >= previous
        previous = radius
        assert 0.0 <= radius <= 0.040 + 1e-15


def test_reported_angle_is_the_face_angle_not_the_normal_angle():
    from loftwright.hull.bow_radius import _HullSurface, waterline_half_entry_deg

    hull = generate_hull(HullParameters.reference_39ft())
    port = _HullSurface(hull.surfaces["port"], 1)
    star = _HullSurface(hull.surfaces["starboard"], -1)
    generated = generate_hull(_radius_params())
    result = generated.bow_radius
    assert result is not None
    dwl = min(result.report, key=lambda sample: abs(sample.z_m - 0.0))
    u = 0.8953
    _, port_ders = port.evaluate(u, 0.0, 1)
    _, star_ders = star.evaluate(u, 0.0, 1)
    port_normal = np.cross(port_ders[0], port_ders[1])
    star_normal = np.cross(star_ders[0], star_ders[1])
    port_normal = port_normal / np.linalg.norm(port_normal)
    star_normal = star_normal / np.linalg.norm(star_normal)
    if port_normal[1] < 0.0:
        port_normal = -port_normal
    if star_normal[1] > 0.0:
        star_normal = -star_normal
    normal_angle = float(np.degrees(np.arccos(np.clip(np.dot(port_normal, star_normal), -1.0, 1.0))))
    face_angle = 180.0 - normal_angle
    assert dwl.included_angle_deg == pytest.approx(face_angle, abs=2.0)
    assert abs(dwl.included_angle_deg - normal_angle) > 40.0
    half = waterline_half_entry_deg(port, dwl.z_m)
    assert 3.0 < half < 12.0
    assert dwl.waterline_half_entry_deg == pytest.approx(half, abs=0.2)
    high = max(result.report, key=lambda sample: sample.z_m if sample.z_m < 1.3 else -1.0)
    assert high.waterline_half_entry_deg > 80.0
    assert high.included_angle_deg > 160.0


def test_rolling_ball_setback_follows_radius_and_included_angle():
    # A 90 degree corner: setback equals the radius.
    assert rolling_ball_setback_m(0.030, 90.0) == pytest.approx(0.030, abs=1e-12)
    assert rolling_ball_setback_m(0.0, 120.0) == 0.0
    sharper = rolling_ball_setback_m(0.030, 60.0)
    blunter = rolling_ball_setback_m(0.030, 120.0)
    assert sharper > blunter


def test_default_rails_lie_on_the_surface_and_report_setback():
    generated = generate_hull(_radius_params())
    result = generated.bow_radius
    assert result is not None
    assert result.max_surface_distance_m < 1e-6
    assert result.stem_curve[-1, 0] == pytest.approx(11.90, abs=1e-6)
    assert len(result.report) == 10
    assert result.samples[0].radius_m == pytest.approx(0.0)
    assert result.samples[0].setback_m == pytest.approx(0.0)
    assert result.samples[-1].radius_m == pytest.approx(0.040)
    # The default hull stem opens toward a flat face above the waterline, so
    # the rolling-ball setback is not monotone up to the sheer. The drop is
    # measured and reported. It is not clamped away.
    assert result.setback_monotone is False
    assert result.max_setback_drop_m > 0.001


def test_each_radius_anchor_changes_the_rail():
    hull = generate_hull(HullParameters.reference_39ft())
    base = apply_bow_radius(_radius_params(), hull.surfaces["port"], hull.surfaces["starboard"])
    anchors = list(HullParameters.reference_39ft().bow_radius_anchors)
    for index in range(len(anchors)):
        changed = list(anchors)
        t, radius = changed[index]
        changed[index] = (t, radius + 0.003)
        for later in range(index + 1, len(changed)):
            if changed[later][1] < changed[later - 1][1]:
                changed[later] = (changed[later][0], changed[later - 1][1])
        result = apply_bow_radius(
            _radius_params(bow_radius_anchors=tuple(changed)),
            hull.surfaces["port"],
            hull.surfaces["starboard"],
        )
        move = float(np.max(np.linalg.norm(result.rail_port - base.rail_port, axis=1)))
        assert move > 1e-5


def test_out_of_range_radius_is_rejected():
    with pytest.raises(ValueError, match="bow_radius_anchors"):
        _radius_params(bow_radius_anchors=((0.0, 0.0), (1.0, 0.20)))


def test_default_bow_radius_inspect_reports_the_setback_drop(tmp_path: Path):
    import subprocess
    import sys

    from loftwright.domain.hull import HullDefinition
    from loftwright.pipeline import build_hull_revision
    from loftwright.revisions import RevisionStore

    store = RevisionStore(tmp_path)
    build_hull_revision(
        store,
        HullDefinition(
            hull_id="offshore-cruiser-39ft",
            name="bow radius",
            vessel_type="offshore_performance_cruiser_monohull",
            parameters=_radius_params(),
        ),
        "radius",
        "bow radius",
        "danny",
        "default bow-radius inspect",
        created_at_utc="2026-12-31T10:00:00Z",
    )
    result = subprocess.run(
        [sys.executable, "-m", "loftwright", "inspect", "--store", str(tmp_path), "--revision", "radius"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["parameters"]["bow_method"] == "radius"
    assert any("setback" in str(item.get("message", "")) for item in payload["warnings"])


def test_default_fairness_harness_still_passes():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert compare_to_baseline(measure_hull_fairness(), baseline) == []


def test_bow_radius_3dm_layers_and_locked_reference(tmp_path: Path):
    generated = generate_hull(_radius_params(), output_dir=tmp_path, n_stations=15, n_points_per_half_station=11)
    model = rhino3dm.File3dm.Read(str(generated.path_3dm))
    assert model is not None
    layers = {model.Layers[i].Name: model.Layers[i] for i in range(model.Layers.Count)}
    for name in ("bow::rails", "bow::anchors", "bow::reference_hull"):
        assert name in layers
    assert layers["bow::reference_hull"].IsLocked is True
    texts = []
    for obj in model.Objects:
        if obj.Attributes.GetUserString("bow_radius"):
            texts.append(obj.Attributes.GetUserString("bow_radius"))
    assert len(texts) == 5
    assert texts[0].startswith("t=0.000000;R=0.000000")


def test_bow_radius_rejects_combination_with_experimental_forefoot():
    with pytest.raises(ValueError, match="radius"):
        HullParameters(bow_method="radius", experimental_forefoot=True)


def test_report_built_lcb_returns_a_copy():
    params = HullParameters.reference_39ft()
    first = report_built_lcb(params)
    built = float(first["built"])
    first["built"] = -1
    second = report_built_lcb(params)
    assert second["built"] == pytest.approx(built)
    assert second is not first
