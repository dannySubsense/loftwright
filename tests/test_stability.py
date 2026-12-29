"""Free-to-trim GZ curve, AVS, wall-sided box, and 39 ft hull checks."""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

from loftwright.domain.hull import HullDefinition
from loftwright.hull.generator import generate_hull
from loftwright.hull.mesh import signed_volume
from loftwright.hydrostatics.solver import SEAWATER_RHO_KG_M3, compute_hydrostatics
from loftwright.hydrostatics.stability import (
    MassProperties,
    StabilityError,
    compute_stability_curve,
    rectangular_box_mesh,
    solve_equilibrium,
    wall_sided_box_gz,
)
from loftwright.pipeline import build_hull_revision
from loftwright.revisions import RevisionStore

BOX_L = 10.0
BOX_B = 4.0
BOX_D = 2.0
BOX_T = 1.0
BOX_KG = 0.8
BOX_VOLUME = BOX_L * BOX_B * BOX_T
BOX_BM = BOX_B**2 / (12.0 * BOX_T)
BOX_GM = BOX_T / 2.0 + BOX_BM - BOX_KG


def _box_mass(**overrides: float) -> MassProperties:
    payload = {
        "displacement_kg": BOX_VOLUME * SEAWATER_RHO_KG_M3,
        "lcg_m": 0.0,
        "vcg_m": BOX_KG,
        "tcg_m": 0.0,
    }
    payload.update(overrides)
    return MassProperties(**payload)


def _run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "loftwright", *args],
        check=False,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("free_to_trim", [True, False])
def test_wall_sided_box_matches_closed_form(free_to_trim: bool):
    mesh = rectangular_box_mesh(BOX_L, BOX_B, BOX_D)
    mass = _box_mass()
    for heel in (0.0, 5.0, 10.0, 15.0, 20.0, 25.0):
        point = solve_equilibrium(mesh, mass, heel, free_to_trim=free_to_trim)
        expected = wall_sided_box_gz(heel, BOX_GM, BOX_BM)
        assert point.gz_m == pytest.approx(expected, abs=1e-5)
        assert point.converged
        assert point.volume_error_rel < (1e-7 if free_to_trim else 1e-8) or point.volume_error_rel < 1e-8


def test_wall_sided_small_angle_slope_symmetry_and_full_sweep():
    mesh = rectangular_box_mesh(BOX_L, BOX_B, BOX_D)
    mass = _box_mass()
    slope = solve_equilibrium(mesh, mass, 1.0).gz_m / math.sin(math.radians(1.0))
    assert slope == pytest.approx(BOX_GM, abs=1e-3)
    for heel in (5.0, 12.0, 40.0, 90.0):
        plus = solve_equilibrium(mesh, mass, heel).gz_m
        minus = solve_equilibrium(mesh, mass, -heel).gz_m
        assert plus == pytest.approx(-minus, abs=1e-9)
    curve = compute_stability_curve(mesh, mass, heel_max_deg=180.0, heel_step_deg=10.0)
    assert curve.all_converged
    assert curve.initial_gm_m == pytest.approx(BOX_GM, abs=1e-6)
    assert curve.avs_deg is not None
    assert abs(solve_equilibrium(mesh, mass, curve.avs_deg).gz_m) < 1e-5
    assert abs(curve.points[-1].gz_m) < 1e-6
    assert curve.area_0_30_m_rad > 0.0
    assert curve.area_0_40_m_rad > curve.area_0_30_m_rad
    assert curve.area_30_40_m_rad == pytest.approx(curve.area_0_40_m_rad - curve.area_0_30_m_rad)


def test_homogeneous_half_immersed_box_avs_is_90_degrees():
    mesh = rectangular_box_mesh(BOX_L, BOX_B, BOX_D)
    mass = _box_mass(vcg_m=1.0)
    curve = compute_stability_curve(mesh, mass, heel_max_deg=180.0, heel_step_deg=10.0)
    assert curve.avs_deg == pytest.approx(90.0, abs=0.05)
    assert abs(solve_equilibrium(mesh, mass, 90.0).gz_m) < 1e-9


def test_tcg_shift_and_lcg_free_trim():
    mesh = rectangular_box_mesh(BOX_L, BOX_B, BOX_D)
    base = _box_mass()
    shifted = _box_mass(tcg_m=0.15)
    for heel in (0.0, 10.0, 20.0):
        gz0 = solve_equilibrium(mesh, base, heel).gz_m
        gz_shift = solve_equilibrium(mesh, shifted, heel).gz_m
        # +Y is port, and GZ = y_G_world - y_B_world, so a port TCG adds tcg*cos(phi).
        assert gz_shift == pytest.approx(gz0 + 0.15 * math.cos(math.radians(heel)), abs=1e-9)
    moved = _box_mass(lcg_m=1.0)
    point = solve_equilibrium(mesh, moved, 0.0, free_to_trim=True)
    assert abs(point.trim_deg) > 1.0
    assert abs(point.lcb_lcg_error_m) < 1e-5
    fixed = solve_equilibrium(mesh, moved, 0.0, free_to_trim=False, trim_deg=0.0)
    assert abs(fixed.lcb_lcg_error_m) > 0.5


def test_default_39ft_gz_sweep_is_physically_reasonable():
    generated = generate_hull(n_stations=21, n_points_per_half_station=13)
    lo, hi = generated.mesh.bounds()
    assert lo[2] == pytest.approx(-0.557, abs=0.04)
    hydro = compute_hydrostatics(generated.mesh, waterline_z_m=0.0)
    mass = MassProperties(hydro.displacement_kg, hydro.lcb_m, -0.35, 0.0)
    curve = compute_stability_curve(
        generated.mesh,
        mass,
        heel_max_deg=150.0,
        heel_step_deg=5.0,
    )
    assert curve.all_converged
    assert curve.initial_gm_m > 0.0
    assert 0.4 < curve.max_gz_m < 2.5
    assert curve.avs_deg is not None and 90.0 < curve.avs_deg < 180.0
    assert curve.area_0_30_m_rad > 0.0
    assert curve.area_0_avs_m_rad > curve.area_0_40_m_rad
    assert all(point.converged for point in curve.points)
    assert abs(solve_equilibrium(generated.mesh, mass, curve.avs_deg).gz_m) < 1e-5


@pytest.mark.parametrize(
    "kwargs",
    [
        {"displacement_kg": -1.0, "lcg_m": 0.0, "vcg_m": 0.8},
        {"displacement_kg": 0.0, "lcg_m": 0.0, "vcg_m": 0.8},
        {"displacement_kg": math.nan, "lcg_m": 0.0, "vcg_m": 0.8},
        {"displacement_kg": True, "lcg_m": 0.0, "vcg_m": 0.8},
        {"displacement_kg": math.inf, "lcg_m": 0.0, "vcg_m": 0.8},
    ],
)
def test_mass_properties_reject_invalid_displacement(kwargs: dict[str, object]):
    with pytest.raises(StabilityError):
        MassProperties(**kwargs)  # type: ignore[arg-type]


def test_high_immersion_volume_solve_converges_on_box_and_39ft_hull():
    box = rectangular_box_mesh(BOX_L, BOX_B, BOX_D)
    box_mass = MassProperties(BOX_L * BOX_B * 1.98 * SEAWATER_RHO_KG_M3, 0.0, BOX_KG)
    box_point = solve_equilibrium(box, box_mass, 15.0, free_to_trim=False)
    assert box_point.converged
    assert box_point.volume_error_rel <= 1e-8
    assert box_point.volume_m3 == pytest.approx(BOX_L * BOX_B * 1.98, rel=1e-8)

    generated = generate_hull(n_stations=21, n_points_per_half_station=13)
    total_volume = float(signed_volume(generated.mesh))
    hull_mass = MassProperties(0.95 * total_volume * SEAWATER_RHO_KG_M3, 0.0, 0.0)
    hull_point = solve_equilibrium(generated.mesh, hull_mass, 30.0, free_to_trim=False)
    assert hull_point.converged
    assert hull_point.volume_error_rel <= 1e-8
    assert hull_point.volume_m3 == pytest.approx(0.95 * total_volume, rel=1e-8)


@pytest.mark.parametrize(
    ("lcg_m", "free_to_trim", "trim_deg"),
    [
        (1.5, True, 0.0),
        (2.5, True, 0.0),
        (0.0, False, 10.0),
    ],
)
def test_initial_gm_matches_small_angle_gz_slope_when_trimmed(
    lcg_m: float, free_to_trim: bool, trim_deg: float
):
    mesh = rectangular_box_mesh(BOX_L, BOX_B, BOX_D)
    mass = _box_mass(lcg_m=lcg_m)
    curve = compute_stability_curve(
        mesh,
        mass,
        free_to_trim=free_to_trim,
        trim_deg=trim_deg,
        heel_max_deg=10.0,
        heel_step_deg=5.0,
    )
    delta_deg = 0.5
    plus = solve_equilibrium(
        mesh, mass, delta_deg, free_to_trim=free_to_trim, trim_deg=trim_deg
    )
    minus = solve_equilibrium(
        mesh, mass, -delta_deg, free_to_trim=free_to_trim, trim_deg=trim_deg
    )
    slope = (plus.gz_m - minus.gz_m) / (2.0 * math.radians(delta_deg))
    assert abs(curve.points[0].trim_deg) > 5.0 or abs(trim_deg) > 5.0
    assert curve.initial_gm_m == pytest.approx(slope, abs=1e-4)


def _gz_slope_at_upright(mesh, mass, *, free_to_trim: bool, trim_deg: float) -> float:
    delta_deg = 0.5
    plus = solve_equilibrium(
        mesh, mass, delta_deg, free_to_trim=free_to_trim, trim_deg=trim_deg
    )
    minus = solve_equilibrium(
        mesh, mass, -delta_deg, free_to_trim=free_to_trim, trim_deg=trim_deg
    )
    return (plus.gz_m - minus.gz_m) / (2.0 * math.radians(delta_deg))


def test_trimmed_39ft_curve_survives_zwl_below_keel():
    generated = generate_hull(n_stations=21, n_points_per_half_station=13)
    hydro = compute_hydrostatics(generated.mesh, waterline_z_m=0.0)
    keel_z = float(generated.mesh.bounds()[0][2])

    free_mass = MassProperties(hydro.displacement_kg, 7.12, -0.35)
    free_curve = compute_stability_curve(
        generated.mesh,
        free_mass,
        heel_max_deg=30.0,
        heel_step_deg=30.0,
    )
    assert free_curve.all_converged
    assert free_curve.points[0].z_wl_m < keel_z
    assert free_curve.initial_gm_m == pytest.approx(
        _gz_slope_at_upright(generated.mesh, free_mass, free_to_trim=True, trim_deg=0.0),
        abs=1e-3,
    )

    fixed_mass = MassProperties(hydro.displacement_kg, hydro.lcb_m, -0.35)
    fixed_curve = compute_stability_curve(
        generated.mesh,
        fixed_mass,
        free_to_trim=False,
        trim_deg=-10.0,
        heel_max_deg=30.0,
        heel_step_deg=30.0,
    )
    assert fixed_curve.all_converged
    assert fixed_curve.points[0].z_wl_m < keel_z
    assert fixed_curve.initial_gm_m == pytest.approx(
        _gz_slope_at_upright(generated.mesh, fixed_mass, free_to_trim=False, trim_deg=-10.0),
        abs=1e-3,
    )


def test_cli_stability_accepts_steep_negative_trim_lcg():
    result = _run(
        [
            "stability",
            "--default-hull",
            "--vcg-m",
            "-0.35",
            "--lcg-m",
            "7.12",
            "--heel-step-deg",
            "30",
        ]
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "stability"
    assert payload["all_converged"] is True
    assert payload["points"][0]["z_wl_m"] < -0.62
    assert payload["initial_gm_m"] > 0.0


def test_curve_rejects_overdisplacement_and_invalid_heel_grid():
    mesh = rectangular_box_mesh(BOX_L, BOX_B, BOX_D)
    too_heavy = MassProperties(BOX_L * BOX_B * BOX_D * SEAWATER_RHO_KG_M3, 0.0, BOX_KG)
    with pytest.raises(StabilityError, match="target volume"):
        compute_stability_curve(mesh, too_heavy)
    mass = _box_mass()
    with pytest.raises(StabilityError, match="heel_step_deg"):
        compute_stability_curve(mesh, mass, heel_max_deg=30.0, heel_step_deg=0.0)
    with pytest.raises(StabilityError, match="heel_max_deg"):
        compute_stability_curve(mesh, mass, heel_max_deg=0.0, heel_step_deg=5.0)
    with pytest.raises(StabilityError, match="heel_max_deg"):
        compute_stability_curve(mesh, mass, heel_max_deg=181.0, heel_step_deg=10.0)


def test_cli_stability_default_hull_and_errors(tmp_path: Path):
    ok = _run(
        [
            "stability",
            "--default-hull",
            "--vcg-m",
            "-0.35",
            "--heel-max-deg",
            "20",
            "--heel-step-deg",
            "10",
        ]
    )
    assert ok.returncode == 0, ok.stderr
    payload = json.loads(ok.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "stability"
    assert payload["hull"] == "default_39ft"
    assert payload["free_to_trim"] is True
    assert payload["initial_gm_m"] > 0.0
    assert len(payload["points"]) == 3
    assert payload["points"][0]["heel_deg"] == 0.0

    missing = _run(["stability", "--default-hull"])
    assert missing.returncode == 1
    err = json.loads(missing.stderr)
    assert err["ok"] is False

    bad = _run(["stability", "--default-hull", "--vcg-m", "-0.35", "--heel-step-deg", "0"])
    assert bad.returncode == 1
    assert json.loads(bad.stderr)["ok"] is False

    store = RevisionStore(tmp_path)
    build_hull_revision(
        store,
        HullDefinition.reference_39ft(),
        "base",
        "baseline",
        "danny",
        "stability fixture",
        created_at_utc="2026-12-28T05:00:00Z",
    )
    stored = _run(
        [
            "stability",
            "--store",
            str(tmp_path),
            "--revision",
            "base",
            "--vcg-m",
            "-0.35",
            "--heel-max-deg",
            "10",
            "--heel-step-deg",
            "10",
            "--fixed-trim",
        ]
    )
    assert stored.returncode == 0, stored.stderr
    stored_payload = json.loads(stored.stdout)
    assert stored_payload["revision_id"] == "base"
    assert stored_payload["free_to_trim"] is False

    missing_rev = _run(
        ["stability", "--store", str(tmp_path), "--revision", "missing", "--vcg-m", "-0.35"]
    )
    assert missing_rev.returncode == 1
    missing_payload = json.loads(missing_rev.stderr)
    assert missing_payload["ok"] is False
    assert "missing" in missing_payload["error"]
