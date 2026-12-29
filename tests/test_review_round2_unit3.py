"""Round 2 regression tests for the PR #4 review blockers."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from loftwright.agent.tools import StagedProposal, accept_staged_edit, inspect_revision, propose_staged_edit
from loftwright.domain.hull import HullDefinition, HullParameters
from loftwright.fairing.diagnostics import compute_fairness_report
from loftwright.fairing.rabl import default_diagonals, extract_diagonal_curves, stations_from_generated
from loftwright.hull.generator import (
    DEFAULT_N_POINTS_PER_HALF_STATION,
    DEFAULT_N_STATIONS,
    _layout,
    generate_hull,
    waterline_half_beam,
)
from loftwright.hull.mesh import TriangleMesh
from loftwright.hydrostatics.geometry import rotation_matrix
from loftwright.hydrostatics.ratios import (
    compute_yacht_ratios,
    waterplane_intersection_points,
    waterplane_principal_dims,
)
from loftwright.hydrostatics.solver import compute_hydrostatics
from loftwright.pipeline import build_hull_revision
from loftwright.revisions import RevisionStore


def test_waterline_half_beam_is_continuous_across_ap_and_fp():
    params = HullParameters.reference_39ft()
    layout = _layout(params)
    for x_end in (layout["x_ap"], layout["x_fp"]):
        left = waterline_half_beam(params, x_end - 1e-6)
        mid = waterline_half_beam(params, x_end)
        right = waterline_half_beam(params, min(params.loa_m, x_end + 1e-6))
        assert abs(mid - left) < 1e-6
        assert abs(right - mid) < 1e-6
    xs = np.linspace(0.0, params.loa_m, 2001)
    ys = np.array([waterline_half_beam(params, float(x)) for x in xs])
    assert float(np.max(np.abs(np.diff(ys)))) < 0.005


def test_accept_rejects_tampered_proposal_fields(tmp_path: Path):
    store = RevisionStore(tmp_path)
    build_hull_revision(
        store,
        HullDefinition.reference_39ft(),
        "rev-001",
        "baseline",
        "danny",
        "round 2 integrity",
        created_at_utc="2026-12-28T05:00:00Z",
    )
    proposal = propose_staged_edit(store, "rev-001", {"beam_m": 4.0}, "widen")
    forged_hash = replace(proposal, proposal_sha256="0" * 64)
    with pytest.raises(ValueError, match="proposal_sha256"):
        accept_staged_edit(store, forged_hash, revision_id="rev-forged-hash")
    forged_after = replace(
        proposal,
        after_parameters=HullParameters(beam_m=5.0, loa_m=15.0, lwl_m=13.5),
    )
    with pytest.raises(ValueError, match="after_parameters"):
        accept_staged_edit(store, forged_after, revision_id="rev-forged-after")
    forged_base = replace(proposal, base_content_sha256="f" * 64)
    with pytest.raises(ValueError, match="base_content_sha256"):
        accept_staged_edit(store, forged_base, revision_id="rev-forged-base")
    assert store.list_revisions() == ("rev-001",)


def test_inspect_propose_accept_share_canonical_grid(tmp_path: Path):
    store = RevisionStore(tmp_path)
    revision = build_hull_revision(
        store,
        HullDefinition.reference_39ft(),
        "rev-001",
        "baseline",
        "danny",
        "round 2 grid",
        created_at_utc="2026-12-28T05:00:00Z",
    )
    inspection = inspect_revision(store, "rev-001")
    assert revision.hydrostatics is not None
    assert inspection.hydrostatics.displacement_kg == pytest.approx(
        revision.hydrostatics.displacement_kg, rel=0.0, abs=1e-9
    )
    assert inspection.hydrostatics.cb == pytest.approx(revision.hydrostatics.cb, abs=1e-12)
    assert inspection.ratios.cb == pytest.approx(inspection.hydrostatics.cb, abs=1e-12)
    proposal = propose_staged_edit(store, "rev-001", {"beam_m": 4.0}, "widen beam")
    assert proposal.before_hydrostatics.displacement_kg == pytest.approx(
        revision.hydrostatics.displacement_kg, abs=1e-9
    )
    child = accept_staged_edit(
        store,
        proposal,
        revision_id="rev-002",
        created_at_utc="2026-12-28T05:10:00Z",
    )
    generated = generate_hull(
        child.hull.parameters,
        n_stations=DEFAULT_N_STATIONS,
        n_points_per_half_station=DEFAULT_N_POINTS_PER_HALF_STATION,
    )
    expected = compute_hydrostatics(generated.mesh)
    assert child.hydrostatics is not None
    assert child.hydrostatics.displacement_kg == pytest.approx(expected.displacement_kg, abs=1e-9)


@pytest.mark.parametrize("wl_z", [0.0, -0.15, -0.35, 0.25])
def test_bwl_matches_waterplane_edge_intersections(wl_z: float):
    params = HullParameters.reference_39ft()
    generated = generate_hull(params, n_stations=21, n_points_per_half_station=13)
    hydro = compute_hydrostatics(generated.mesh, waterline_z_m=wl_z)
    ratios = compute_yacht_ratios(params, hydro, generated.mesh, waterline_z_m=wl_z)
    _lwl, bwl = waterplane_principal_dims(generated.mesh, waterline_z_m=wl_z)
    assert ratios.bwl_m == pytest.approx(bwl, abs=1e-9)
    assert ratios.bwl_m > 1.0
    if wl_z == 0.25:
        # Pin moved with the family loft: old 3.28 m, new 3.508 m, same ±0.05 m.
        assert ratios.bwl_m == pytest.approx(3.508, abs=0.05)
    if wl_z == -0.15:
        # Pin moved with the family loft: old 2.93 m, new 2.949 m, same ±0.05 m.
        assert ratios.bwl_m == pytest.approx(2.949, abs=0.05)


def _barge_mesh() -> TriangleMesh:
    verts = np.array(
        [
            [0.0, -2.0, -2.0],
            [10.0, -2.0, -2.0],
            [10.0, 2.0, -2.0],
            [0.0, 2.0, -2.0],
            [0.0, -2.0, 2.0],
            [10.0, -2.0, 2.0],
            [10.0, 2.0, 2.0],
            [0.0, 2.0, 2.0],
        ],
        dtype=np.float64,
    )
    faces = np.array(
        [
            [0, 2, 1],
            [0, 3, 2],
            [4, 5, 6],
            [4, 6, 7],
            [0, 1, 5],
            [0, 5, 4],
            [2, 3, 7],
            [2, 7, 6],
            [0, 4, 7],
            [0, 7, 3],
            [1, 2, 6],
            [1, 6, 5],
        ],
        dtype=np.int64,
    )
    return TriangleMesh(verts, faces)


def test_upright_waterplane_dims_match_hull_frame_span():
    generated = generate_hull(HullParameters.reference_39ft(), n_stations=21, n_points_per_half_station=13)
    hits = waterplane_intersection_points(generated.mesh, waterline_z_m=0.0)
    lwl, bwl = waterplane_principal_dims(generated.mesh, waterline_z_m=0.0)
    assert lwl == float(hits[:, 0].max() - hits[:, 0].min())
    assert bwl == float(hits[:, 1].max() - hits[:, 1].min())


def test_heeled_barge_bwl_is_measured_in_the_waterplane_frame():
    mesh = _barge_mesh()
    lwl, bwl = waterplane_principal_dims(mesh, heel_deg=30.0)
    assert bwl == pytest.approx(4.0 / np.cos(np.deg2rad(30.0)), abs=1e-9)
    assert lwl == pytest.approx(10.0, abs=1e-9)
    trimmed_lwl, trimmed_bwl = waterplane_principal_dims(mesh, trim_deg=5.0)
    assert trimmed_lwl == pytest.approx(10.0 / np.cos(np.deg2rad(5.0)), abs=1e-9)
    assert trimmed_bwl == pytest.approx(4.0, abs=1e-9)


def test_heeled_and_trimmed_hull_bwl_matches_waterplane_projection():
    params = HullParameters.reference_39ft()
    generated = generate_hull(params, n_stations=21, n_points_per_half_station=13)
    hydro = compute_hydrostatics(generated.mesh, heel_deg=15.0, trim_deg=2.0)
    ratios = compute_yacht_ratios(params, hydro, generated.mesh)
    hits = waterplane_intersection_points(generated.mesh, heel_deg=15.0, trim_deg=2.0)
    rot = rotation_matrix(15.0, 2.0)
    expected_bwl = float((hits @ rot[1]).max() - (hits @ rot[1]).min())
    expected_lwl = float((hits @ rot[0]).max() - (hits @ rot[0]).min())
    measured_lwl, measured_bwl = waterplane_principal_dims(
        generated.mesh, heel_deg=15.0, trim_deg=2.0
    )
    assert ratios.bwl_m == pytest.approx(expected_bwl, abs=1e-12)
    assert measured_bwl == pytest.approx(expected_bwl, abs=1e-12)
    assert measured_lwl == pytest.approx(expected_lwl, abs=1e-12)
    hull_frame_bwl = float(hits[:, 1].max() - hits[:, 1].min())
    assert measured_bwl > hull_frame_bwl + 0.05


def test_diagonal_endings_distinguish_transom_and_closed_curves():
    generated = generate_hull(HullParameters.reference_39ft(), n_stations=21, n_points_per_half_station=13)
    curves = extract_diagonal_curves(stations_from_generated(generated), default_diagonals())
    by_name = {curve.spec.name: curve for curve in curves}
    for name in ("D1", "D2", "D3"):
        curve = by_name[name]
        assert curve.ending_aft_x_m is not None
        assert curve.ending_fwd_x_m is not None
        assert curve.ending_aft_x_m == pytest.approx(0.0, abs=1e-9)
        assert curve.ending_fwd_x_m > 8.0
        assert curve.ending_fwd_x_m != pytest.approx(curve.ending_aft_x_m)
    d4 = by_name["D4"]
    assert d4.ending_aft_x_m is not None and d4.ending_fwd_x_m is not None
    assert d4.ending_aft_x_m > 0.5
    assert d4.ending_fwd_x_m > d4.ending_aft_x_m
    assert d4.ending_aft_x_m != pytest.approx(d4.ending_fwd_x_m)


def test_sac_perturbation_does_not_pollute_length_fairness_aggregates():
    params = HullParameters.reference_39ft()
    generated = generate_hull(params, n_stations=21, n_points_per_half_station=13)
    hydro = compute_hydrostatics(generated.mesh)
    ratios = compute_yacht_ratios(params, hydro, generated.mesh)
    stations = stations_from_generated(generated)
    baseline = compute_fairness_report(
        stations,
        default_diagonals(),
        sectional_area_x_m=ratios.sectional_area_x_m,
        sectional_area_m2=ratios.sectional_area_m2,
    )
    bumped = list(ratios.sectional_area_m2)
    bumped[10] = bumped[10] + 0.5
    perturbed = compute_fairness_report(
        stations,
        default_diagonals(),
        sectional_area_x_m=ratios.sectional_area_x_m,
        sectional_area_m2=tuple(bumped),
    )
    assert perturbed.max_batten_residual_mm == pytest.approx(baseline.max_batten_residual_mm)
    assert perturbed.diagnostics.max_abs_curvature_1_m == pytest.approx(
        baseline.diagnostics.max_abs_curvature_1_m
    )
    assert perturbed.diagnostics.rms_curvature_1_m == pytest.approx(baseline.diagnostics.rms_curvature_1_m)
    assert perturbed.total_strain_energy == pytest.approx(baseline.total_strain_energy)
    assert perturbed.worst_batten_line != "SAC"
    assert perturbed.sac_max_batten_residual_m2 > baseline.sac_max_batten_residual_m2 + 0.1
    assert perturbed.sac is not None
    assert perturbed.sac.worst_station_x_m == pytest.approx(ratios.sectional_area_x_m[10])
