"""B09 analytic wall-sided GZ benchmark for a rectangular box.

Box: L=10 m, B=4 m, D=2 m, floating at T=1.0 m so KB=0.5 m and
BM_t = B^2/(12 T) = 4/3 m. With KG=0.8 m, GM_0 = 1.0333... m.

The wall-sided formula
    GZ = (GM_0 + 0.5 * BM_0 * tan^2(phi)) * sin(phi)
is valid until the deck edge immerses at atan(1/2) = 26.565 deg.

A homogeneous sister case with KG = 1.0 m (T = D/2) has AVS = 90 deg
by central symmetry of the half-immersed box.
"""

from __future__ import annotations

import math
import sys

from loftwright.hydrostatics.solver import SEAWATER_RHO_KG_M3
from loftwright.hydrostatics.stability import (
    MassProperties,
    compute_stability_curve,
    rectangular_box_mesh,
    solve_equilibrium,
    wall_sided_box_gz,
)

LENGTH_M = 10.0
BEAM_M = 4.0
DEPTH_M = 2.0
DRAFT_M = 1.0
KG_M = 0.8
VOLUME_M3 = LENGTH_M * BEAM_M * DRAFT_M
BM_M = BEAM_M**2 / (12.0 * DRAFT_M)
GM_M = DRAFT_M / 2.0 + BM_M - KG_M
DECK_EDGE_DEG = math.degrees(math.atan((DEPTH_M - DRAFT_M) / (0.5 * BEAM_M)))


def run_b09() -> dict[str, float]:
    mesh = rectangular_box_mesh(LENGTH_M, BEAM_M, DEPTH_M)
    mass = MassProperties(VOLUME_M3 * SEAWATER_RHO_KG_M3, 0.0, KG_M, 0.0)
    max_wall_err = 0.0
    for heel in (0.0, 5.0, 10.0, 15.0, 20.0, 25.0, -10.0, -20.0):
        point = solve_equilibrium(mesh, mass, heel, free_to_trim=True)
        expected = wall_sided_box_gz(heel, GM_M, BM_M)
        err = abs(point.gz_m - expected)
        max_wall_err = max(max_wall_err, err)
        if err >= 1e-5:
            raise AssertionError(f"wall-sided GZ mismatch at {heel} deg: {point.gz_m} vs {expected}")
        if not point.converged:
            raise AssertionError(f"equilibrium did not converge at {heel} deg")

    slope = solve_equilibrium(mesh, mass, 1.0).gz_m / math.sin(math.radians(1.0))
    if abs(slope - GM_M) >= 1e-3:
        raise AssertionError(f"small-angle GM mismatch: {slope} vs {GM_M}")

    for heel in (5.0, 15.0, 40.0, 90.0):
        plus = solve_equilibrium(mesh, mass, heel).gz_m
        minus = solve_equilibrium(mesh, mass, -heel).gz_m
        if abs(plus + minus) >= 1e-9:
            raise AssertionError(f"GZ symmetry failed at {heel} deg: {plus} vs {minus}")

    curve = compute_stability_curve(mesh, mass, heel_max_deg=180.0, heel_step_deg=10.0)
    if not curve.all_converged:
        raise AssertionError("0..180 deg box sweep did not converge at every heel")
    if abs(curve.points[-1].gz_m) >= 1e-6:
        raise AssertionError(f"GZ(180) is {curve.points[-1].gz_m}, expected 0")
    if curve.avs_deg is None:
        raise AssertionError("box GZ curve did not find an AVS")
    avs_gz = solve_equilibrium(mesh, mass, curve.avs_deg).gz_m
    if abs(avs_gz) >= 1e-5:
        raise AssertionError(f"GZ(AVS) is {avs_gz}")

    homogeneous = MassProperties(VOLUME_M3 * SEAWATER_RHO_KG_M3, 0.0, 1.0, 0.0)
    homo_curve = compute_stability_curve(mesh, homogeneous, heel_max_deg=180.0, heel_step_deg=10.0)
    if homo_curve.avs_deg is None or abs(homo_curve.avs_deg - 90.0) >= 0.05:
        raise AssertionError(f"homogeneous box AVS is {homo_curve.avs_deg}, expected 90 deg")

    return {
        "gm_m": GM_M,
        "bm_m": BM_M,
        "deck_edge_deg": DECK_EDGE_DEG,
        "max_wall_sided_err_m": max_wall_err,
        "small_angle_gm_m": slope,
        "avs_deg": float(curve.avs_deg),
        "gz_180_m": float(curve.points[-1].gz_m),
        "homogeneous_avs_deg": float(homo_curve.avs_deg),
        "max_gz_m": float(curve.max_gz_m),
    }


def main() -> int:
    result = run_b09()
    for key, value in result.items():
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
