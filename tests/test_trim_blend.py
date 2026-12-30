"""Opt-in girth-setback cut on the already-faired default hull."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pytest
import rhino3dm

from loftwright.domain.hull import HullParameters
from loftwright.fairing.baseline import compare_to_baseline, measure_hull_fairness
from loftwright.hull.generator import generate_hull, station_abscissae
from loftwright.hull.nurbs import evaluate_surface
from loftwright.hull.trim_blend import apply_trim_blend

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


def test_trim_blend_cut_setback_and_plan_gate():
    generated = generate_hull(_trim_params())
    result = generated.trim_blend
    assert result is not None
    assert result.loa_m == pytest.approx(11.90)
    assert result.stem_curve[-1, 0] == pytest.approx(11.90, abs=1e-6)
    assert result.plan.setback_monotone
    assert result.plan.forefoot_local_minima == 0
    assert result.plan.closing_rises == 0
    assert result.plan.closing_reversal_required
    assert result.notices == ()
    assert not hasattr(result, "patch_port")
    assert not hasattr(result, "blend_curves")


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
        "wedge_offset_sheer_m": (0.040, 0.080, 0.090),
        "profile_offset_m": (0.070, 0.100, 0.120),
        "profile_taper_end_z_m": (-0.16, -0.08, 0.0),
    }
    for name, values in sweeps.items():
        previous = None
        for value in values:
            result = apply_trim_blend(replace(base, **{name: value}), hull.surfaces["port"])
            assert result.plan.setback_monotone
            assert result.plan.forefoot_local_minima == 0
            assert result.plan.closing_rises == 0
            if previous is not None:
                move = float(np.max(np.abs(result.cut_port[-1] - previous.cut_port[-1])))
                assert move < 0.08
            previous = result


def test_trim_blend_rejects_combination_with_experimental_forefoot():
    with pytest.raises(ValueError, match="trim_blend"):
        HullParameters(bow_method="trim_blend", experimental_forefoot=True)
