"""Opt-in plan-half-breadth cut on the already-faired default hull."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pytest
import rhino3dm

from loftwright.cli import _hull_warnings
from loftwright.domain.hull import HullParameters
from loftwright.fairing.baseline import compare_to_baseline, measure_hull_fairness
from loftwright.hull.generator import generate_hull, station_abscissae
from loftwright.hull.nurbs import evaluate_surface
from loftwright.hull.parametric import keel_z
from loftwright.hull.trim_blend import apply_trim_blend, measure_cut_plan, resolve_handles
from loftwright.hydrostatics.ratios import report_built_lcb

BASELINE = Path(__file__).resolve().parents[1] / "data" / "fairness" / "baseline_main_5e980f4.json"
OFFSETS = Path(__file__).resolve().parent / "fixtures" / "main_5e980f4_offsets.json"


def _trim_params(**overrides) -> HullParameters:
    payload = {"bow_method": "trim_blend"}
    payload.update(overrides)
    return replace(HullParameters.reference_39ft(), **payload)


def test_default_hull_stays_bit_identical_with_trim_blend_available():
    golden = json.loads(OFFSETS.read_text(encoding="utf-8"))
    params = HullParameters.reference_39ft()
    assert params.bow_method == "loft"
    generated = generate_hull(
        params,
        n_stations=int(golden["n_stations"]),
        n_points_per_half_station=int(golden["n_points_per_half_station"]),
    )
    assert generated.trim_blend is None
    port = np.asarray(generated.station_grids["port"], dtype=np.float64)
    for i, row in enumerate(golden["port_yz_m"]):
        np.testing.assert_allclose(port[i, :, 1:], np.asarray(row), rtol=0.0, atol=1e-9)


def test_trim_blend_leaves_untrimmed_offsets_unchanged():
    base = generate_hull(HullParameters.reference_39ft(), n_stations=21, n_points_per_half_station=13)
    edited = generate_hull(_trim_params(), n_stations=21, n_points_per_half_station=13)
    assert edited.trim_blend is not None
    start = edited.trim_blend.handles.wedge_start_x_m
    xs = station_abscissae(HullParameters.reference_39ft(), 21)
    base_port = np.asarray(base.station_grids["port"])
    edit_port = np.asarray(edited.station_grids["port"])
    aft = xs < start - 1e-12
    np.testing.assert_allclose(edit_port[aft], base_port[aft], rtol=0.0, atol=1e-9)
    for u in np.linspace(0.0, 0.75, 9):
        for v in (0.0, 0.5, 1.0):
            a = evaluate_surface(base.surfaces["port"], float(u), float(v))
            b = evaluate_surface(edited.surfaces["port"], float(u), float(v))
            assert float(np.max(np.abs(a - b))) == 0.0


def test_plan_gate_measures_drop_below_the_running_maximum():
    # A 3.01 mm dip whose steps are about 0.07 mm. The old per-step 1e-4
    # check counted no local minimum on a curve like this.
    def ramp(start: float, end: float) -> np.ndarray:
        count = int(np.ceil(abs(end - start) / 7.0e-5)) + 1
        return np.linspace(start, end, count)

    rise = ramp(0.00600, 0.01401)
    fall = ramp(0.01401, 0.01100)[1:]
    recover = ramp(0.01100, 0.02979)[1:]
    close = ramp(0.02979, 0.01400)[1:]
    y = np.concatenate([rise, fall, recover, close])
    z = np.linspace(-0.16, 1.38, len(y))
    cut = np.column_stack([np.zeros_like(y), y, z])
    report = measure_cut_plan(cut, np.zeros_like(y))
    step = float(np.max(np.abs(np.diff(y[: len(rise) + len(fall)]))))
    assert step < 1.0e-4
    assert report.max_forefoot_drop_m == pytest.approx(0.00301, abs=2.0e-5)
    assert report.forefoot_local_minima > 0
    assert report.peak_z_m == pytest.approx(float(z[int(np.argmax(y))]))


def test_trim_blend_cut_plan_is_monotone_to_the_peak():
    generated = generate_hull(_trim_params())
    result = generated.trim_blend
    assert result is not None
    assert result.loa_m == pytest.approx(11.90)
    assert result.stem_curve[-1, 0] == pytest.approx(11.90, abs=1e-6)
    assert result.plan.max_forefoot_drop_m == pytest.approx(0.0, abs=1e-6)
    assert result.plan.forefoot_local_minima == 0
    assert result.plan.max_closing_rise_m == pytest.approx(0.0, abs=1e-6)
    assert result.plan.closing_rises == 0
    assert result.plan.closing_reversal_required
    y = result.cut_port[:, 1]
    peak = int(np.argmax(y))
    running = y[0]
    measured = 0.0
    for value in y[: peak + 1]:
        running = max(running, float(value))
        measured = max(measured, running - float(value))
    assert measured == pytest.approx(result.plan.max_forefoot_drop_m, abs=1e-15)
    assert measured < 1e-6
    assert result.plan.peak_z_m == pytest.approx(1.24, abs=1e-9)
    assert float(np.max(y)) == pytest.approx(0.03398064408743466, abs=1e-6)
    assert not hasattr(result, "patch_port")
    assert not hasattr(result, "blend_curves")


def test_default_trim_blend_emits_no_taper_clamp():
    params = _trim_params()
    assert params.profile_taper_end_z_m == pytest.approx(-0.15)
    handles = resolve_handles(params)
    keel = float(keel_z(params, handles.wedge_start_x_m))
    assert params.profile_taper_end_z_m > keel
    generated = generate_hull(params)
    result = generated.trim_blend
    assert result is not None
    assert result.notices == ()
    assert result.cut_port[0, 2] == pytest.approx(-0.15, abs=1e-9)


def test_requested_taper_end_below_the_keel_is_reported():
    params = _trim_params(profile_taper_end_z_m=-0.16)
    handles = resolve_handles(params)
    used = float(keel_z(params, handles.wedge_start_x_m))
    generated = generate_hull(params)
    result = generated.trim_blend
    assert result is not None
    notice = next(item for item in result.notices if item.parameter == "profile_taper_end_z_m")
    assert notice.requested == pytest.approx(-0.16)
    assert notice.used == pytest.approx(used)
    assert notice.used > notice.requested
    assert "keel z at the wedge start" in notice.reason
    assert result.cut_port[0, 2] == pytest.approx(used, abs=1e-9)
    warnings = _hull_warnings(params, 53.74)
    surfaced = [item for item in warnings if item["parameter"] == "profile_taper_end_z_m"]
    assert len(surfaced) == 1
    assert surfaced[0]["requested"] == pytest.approx(-0.16)
    assert surfaced[0]["used"] == pytest.approx(used)


def test_forward_wedge_start_reports_the_larger_taper_clamp():
    params = _trim_params(wedge_start_aft_of_fp_m=0.25)
    hull = generate_hull(HullParameters.reference_39ft())
    result = apply_trim_blend(params, hull.surfaces["port"])
    notice = next(item for item in result.notices if item.parameter == "profile_taper_end_z_m")
    assert notice.requested == pytest.approx(-0.15)
    assert notice.used == pytest.approx(-0.09245619778303604, abs=1e-6)
    assert notice.used - notice.requested == pytest.approx(0.0575, abs=5e-4)


def test_default_trim_blend_inspect_has_empty_warnings(tmp_path: Path):
    import subprocess
    import sys

    from loftwright.domain.hull import HullDefinition
    from loftwright.pipeline import build_hull_revision
    from loftwright.revisions import RevisionStore

    store = RevisionStore(tmp_path)
    params = _trim_params()
    build_hull_revision(
        store,
        HullDefinition(
            hull_id="offshore-cruiser-39ft",
            name="trim blend",
            vessel_type="offshore_performance_cruiser_monohull",
            parameters=params,
        ),
        "trim",
        "trim blend",
        "danny",
        "default trim-blend inspect",
        created_at_utc="2026-12-30T10:00:00Z",
    )
    result = subprocess.run(
        [sys.executable, "-m", "loftwright", "inspect", "--store", str(tmp_path), "--revision", "trim"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["parameters"]["bow_method"] == "trim_blend"
    assert payload["parameters"]["profile_taper_end_z_m"] == pytest.approx(-0.15)
    assert payload["warnings"] == []


def test_default_fairness_harness_still_passes():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert compare_to_baseline(measure_hull_fairness(), baseline) == []


def test_trim_blend_3dm_layers_and_locked_reference(tmp_path: Path):
    generated = generate_hull(_trim_params(), output_dir=tmp_path, n_stations=15, n_points_per_half_station=11)
    model = rhino3dm.File3dm.Read(str(generated.path_3dm))
    assert model is not None
    layers = {model.Layers[i].Name: model.Layers[i] for i in range(model.Layers.Count)}
    for name in ("bow::trimmed_hull", "bow::cut", "bow::reference_hull"):
        assert name in layers
    assert "bow::patch" not in layers
    assert "bow::blend" not in layers
    assert layers["bow::reference_hull"].IsLocked is True


def test_trim_blend_cut_handle_sweep_keeps_the_plan_gate():
    base = _trim_params()
    hull = generate_hull(HullParameters.reference_39ft())
    sweeps = {
        "wedge_start_aft_of_fp_m": (0.25, 0.45, 0.50),
        "wedge_offset_sheer_m": (0.008, 0.014, 0.020),
        "profile_offset_m": (0.012, 0.020, 0.030),
        "profile_taper_end_z_m": (-0.16, -0.08, 0.0),
    }
    for name, values in sweeps.items():
        previous = None
        for value in values:
            result = apply_trim_blend(replace(base, **{name: value}), hull.surfaces["port"])
            assert result.plan.max_forefoot_drop_m == pytest.approx(0.0, abs=1e-6)
            assert result.plan.forefoot_local_minima == 0
            assert result.plan.max_closing_rise_m == pytest.approx(0.0, abs=1e-6)
            assert result.plan.closing_rises == 0
            if previous is not None:
                move = float(np.max(np.abs(result.cut_port[-1] - previous.cut_port[-1])))
                assert move < 0.08
            previous = result


def test_trim_blend_rejects_combination_with_experimental_forefoot():
    with pytest.raises(ValueError, match="trim_blend"):
        HullParameters(bow_method="trim_blend", experimental_forefoot=True)


def test_report_built_lcb_returns_a_copy():
    params = HullParameters.reference_39ft()
    first = report_built_lcb(params)
    built = float(first["built"])
    first["built"] = -1
    second = report_built_lcb(params)
    assert second["built"] == pytest.approx(built)
    assert second is not first
