"""Keel-rocker fairness, NURBS control-point optimizer, and fair CLI."""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from loftwright.domain.hull import HullParameters
from loftwright.envelopes.classes import compare_to_envelope
from loftwright.fairing.diagnostics import (
    CURVATURE_NOISE_TOL_1_M,
    _inflection_count,
    discrete_curvature,
)
from loftwright.fairing.optimizer import (
    FairingOptimizerConfig,
    FairingOptimizerError,
    fair_hull_surface,
    perturb_interior_controls,
)
from loftwright.hull.generator import canoe_body_max_draft_x_m, generate_hull, keel_z
from loftwright.hull.mesh import validate_closed_mesh
from loftwright.hull.nurbs import control_net_from_surface, surface_from_control_net
from loftwright.hydrostatics.ratios import compute_yacht_ratios
from loftwright.hydrostatics.solver import compute_hydrostatics
from loftwright.pipeline import build_hull_revision
from loftwright.domain.hull import HullDefinition
from loftwright.revisions import RevisionStore


CANONICAL = {"n_stations": 21, "n_points_per_half_station": 13}


def _run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "loftwright", *args],
        check=False,
        capture_output=True,
        text=True,
    )


def test_default_39ft_keel_rocker_is_strictly_fair_and_in_envelope():
    params = HullParameters.reference_39ft()
    generated = generate_hull(params, **CANONICAL)
    validate_closed_mesh(generated.mesh)
    hydro = compute_hydrostatics(generated.mesh)
    ratios = compute_yacht_ratios(params, hydro, generated.mesh)
    comparison = compare_to_envelope(hydro, ratios, "offshore_cruiser")
    assert comparison.all_in_band is True
    assert comparison.n_in_band == 11
    assert comparison.n_below == 0
    assert comparison.n_above == 0

    xs = np.linspace(0.0, params.loa_m, 481)
    zs = np.array([keel_z(params, float(x)) for x in xs], dtype=np.float64)
    wet = zs < -1e-6
    d2 = np.gradient(np.gradient(zs, xs), xs)
    assert float(np.min(d2[wet])) >= -1e-4
    _, kappa = discrete_curvature(xs[wet], zs[wet])
    assert _inflection_count(kappa, CURVATURE_NOISE_TOL_1_M) == 0

    x_mid = canoe_body_max_draft_x_m(params)
    layout_ap = params.loa_m - 0.70 * (params.loa_m - params.lwl_m) - params.lwl_m
    frac_lwl = (x_mid - max(layout_ap, 0.02)) / params.lwl_m
    assert 0.42 <= frac_lwl <= 0.50
    assert keel_z(params, canoe_body_max_draft_x_m(params)) == pytest.approx(
        -params.canoe_body_draft_m, abs=1e-12
    )
    assert zs.min() == pytest.approx(-params.canoe_body_draft_m, abs=1e-4)
    assert float(generated.mesh.bounds()[0][2]) == pytest.approx(-0.557, abs=0.01)

    grid_x = generated.station_grids["port"][:, 0, 0]
    grid_z = generated.station_grids["port"][:, 0, 2]
    wet_grid = grid_z < -1e-6
    _, grid_kappa = discrete_curvature(grid_x[wet_grid], grid_z[wet_grid])
    assert _inflection_count(grid_kappa, CURVATURE_NOISE_TOL_1_M) == 0


def test_synthetic_bumpy_hull_fairing_reduces_energy_and_preserves_constraints():
    generated = generate_hull(**CANONICAL)
    native = control_net_from_surface(generated.surfaces["port"])
    bumped = perturb_interior_controls(native, amplitude_m=0.020)
    result = fair_hull_surface(
        generated,
        FairingOptimizerConfig(iterations=25, max_delta_m=0.025),
        control_points=bumped,
    )
    assert result.energy_reduction_pct >= 30.0
    assert result.after_fairness["reversal_count"] <= result.before_fairness["reversal_count"]
    assert result.max_point_shift_m <= 0.025 + 1e-12
    assert float(np.max(np.abs(result.faired_control_points[:, 0, 1]))) <= 1e-12
    assert float(np.min(result.faired_control_points[:, :, 1])) >= -1e-12
    validate_closed_mesh(result.faired_hull.mesh)
    volume_drift = abs(
        result.after_hydrostatics["volume_m3"] - result.before_hydrostatics["volume_m3"]
    ) / result.before_hydrostatics["volume_m3"]
    lcb_drift = abs(result.after_hydrostatics["lcb_m"] - result.before_hydrostatics["lcb_m"])
    assert volume_drift <= 0.005
    assert lcb_drift <= 0.005 * generated.parameters.lwl_m
    payload = result.to_dict()
    json.dumps(payload, allow_nan=False)
    assert "faired_control_points" in payload
    assert payload["before_hydrostatics"]["gm_m"] == pytest.approx(
        result.before_hydrostatics["gm_m"]
    )


def test_zero_iteration_and_already_fair_hull_are_stable():
    generated = generate_hull(**CANONICAL)
    zero = fair_hull_surface(generated, FairingOptimizerConfig(iterations=0))
    assert zero.iterations == 0
    assert zero.max_point_shift_m == pytest.approx(0.0)
    assert zero.energy_reduction_pct == pytest.approx(0.0)
    assert zero.before_hydrostatics["volume_m3"] == pytest.approx(
        zero.after_hydrostatics["volume_m3"]
    )
    stable = fair_hull_surface(generated, FairingOptimizerConfig(iterations=8))
    assert stable.max_point_shift_m <= 0.025 + 1e-12
    assert stable.after_fairness["control_net_energy"] <= stable.before_fairness["control_net_energy"] + 1e-12
    assert stable.after_fairness["fairness_energy"] <= stable.before_fairness["fairness_energy"] + 1e-9
    validate_closed_mesh(stable.faired_hull.mesh)


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"max_delta_m": 0.0}, "max_delta_m"),
        ({"max_delta_m": -0.01}, "max_delta_m"),
        ({"iterations": -1}, "iterations"),
        ({"max_delta_m": math.nan}, "max_delta_m"),
        ({"weight_u": math.nan}, "weight_u"),
        ({"iterations": True}, "iterations"),
        ({"max_delta_m": True}, "max_delta_m"),
        ({"weight_v": False}, "weight_v"),
    ],
)
def test_fairing_config_rejects_invalid_inputs(kwargs: dict[str, object], match: str):
    with pytest.raises(FairingOptimizerError, match=match):
        FairingOptimizerConfig(**kwargs)  # type: ignore[arg-type]


def test_cli_fair_default_hull_emits_json_and_rejects_invalid_args():
    result = _run(["fair", "--default-hull", "--iterations", "2"])
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "fair"
    assert payload["hull"] == "default_39ft"
    assert payload["iterations_requested"] == 2
    assert payload["max_point_shift_m"] <= 0.025 + 1e-12
    assert "before_fairness" in payload and "after_fairness" in payload
    assert "before_hydrostatics" in payload and "after_hydrostatics" in payload
    assert result.stdout.strip() == json.dumps(payload, sort_keys=True, separators=(",", ":"))

    bad = _run(["fair", "--default-hull", "--max-delta-m", "0"])
    assert bad.returncode != 0
    assert bad.stdout == ""
    error = json.loads(bad.stderr)
    assert error["ok"] is False
    assert "max_delta_m" in error["error"]

    missing = _run(["fair"])
    assert missing.returncode != 0
    assert missing.stdout == ""
    missing_payload = json.loads(missing.stderr)
    assert missing_payload["ok"] is False


def test_cli_fair_store_revision_and_symlink_output(tmp_path: Path):
    store = RevisionStore(tmp_path / "store")
    build_hull_revision(
        store,
        HullDefinition.reference_39ft(),
        "base",
        "baseline",
        "danny",
        "fair cli fixture",
        created_at_utc="2026-12-28T05:00:00Z",
        **CANONICAL,
    )
    out = tmp_path / "faired.3dm"
    result = _run(
        [
            "fair",
            "--store",
            str(tmp_path / "store"),
            "--revision",
            "base",
            "--iterations",
            "1",
            "--output-3dm",
            str(out),
        ]
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["revision_id"] == "base"
    assert Path(payload["output_3dm"]).is_file()

    target = tmp_path / "real.3dm"
    target.write_bytes(b"placeholder")
    link = tmp_path / "link.3dm"
    link.symlink_to(target)
    blocked = _run(
        [
            "fair",
            "--store",
            str(tmp_path / "store"),
            "--revision",
            "base",
            "--iterations",
            "0",
            "--output-3dm",
            str(link),
        ]
    )
    assert blocked.returncode != 0
    error = json.loads(blocked.stderr)
    assert error["ok"] is False
    assert "symlink" in error["error"]


@pytest.mark.parametrize(
    "n_stations, n_points, expected_vertices",
    [
        (21, 13, 1010),
        (31, 19, 2054),
    ],
)
def test_fair_hull_surface_accepts_bumped_nurbs_surface_inputs(
    n_stations: int, n_points: int, expected_vertices: int
):
    generated = generate_hull(n_stations=n_stations, n_points_per_half_station=n_points)
    native = control_net_from_surface(generated.surfaces["port"])
    bumped = perturb_interior_controls(native, amplitude_m=0.020)
    bumped_surface = surface_from_control_net(generated.surfaces["port"], bumped)
    result = fair_hull_surface(
        bumped_surface,
        FairingOptimizerConfig(iterations=15, max_delta_m=0.025),
    )
    assert result.accepted_steps > 0
    assert result.energy_reduction_pct > 0.0
    assert result.after_fairness["control_net_energy"] < result.before_fairness["control_net_energy"]
    assert result.faired_control_points.shape == bumped.shape
    assert result.faired_surface.Points.CountU == bumped.shape[0]
    assert result.faired_surface.Points.CountV == bumped.shape[1]
    assert len(result.faired_hull.mesh.vertices) == expected_vertices
    assert result.faired_hull.n_stations == len(result.faired_hull.station_grids["port"])
    assert result.faired_hull.n_points_per_half_station == n_points
    validate_closed_mesh(result.faired_hull.mesh)


def test_cli_fair_rejects_output_3dm_directory(tmp_path: Path):
    blocked = _run(
        [
            "fair",
            "--default-hull",
            "--iterations",
            "0",
            "--output-3dm",
            str(tmp_path),
        ]
    )
    assert blocked.returncode != 0
    assert blocked.stdout == ""
    assert "Traceback" not in blocked.stderr
    error = json.loads(blocked.stderr)
    assert error["ok"] is False
    assert "directory" in error["error"]
