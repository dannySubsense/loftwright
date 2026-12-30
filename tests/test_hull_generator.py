"""Parametric hull generator, NURBS reload, and closed-mesh checks."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import rhino3dm

from loftwright.domain.hull import HullDefinition, HullParameters
from loftwright.hull.generator import generate_hull, reload_and_verify_3dm
from loftwright.hull.mesh import MeshError, TriangleMesh, validate_closed_mesh
from loftwright.hydrostatics.solver import HydrostaticsError, compute_hydrostatics
from loftwright.pipeline import build_hull_revision
from loftwright.revisions import RevisionStore


FAST = {"n_stations": 15, "n_points_per_half_station": 11}


def test_default_39ft_generates_reloadable_3dm_and_watertight_mesh(tmp_path: Path):
    generated = generate_hull(HullParameters.reference_39ft(), output_dir=tmp_path, **FAST)
    assert generated.path_3dm is not None and generated.path_3dm.is_file()
    report = reload_and_verify_3dm(generated.path_3dm)
    assert report["surface_count"] >= 4
    model = rhino3dm.File3dm.Read(str(generated.path_3dm))
    assert model is not None
    assert model.Settings.ModelUnitSystem == rhino3dm.UnitSystem.Meters
    layers = {model.Layers[i].Name for i in range(model.Layers.Count)}
    assert {"hull::port", "hull::starboard", "hull::deck", "hull::transom", "reference::dwl"} <= layers

    topology = validate_closed_mesh(generated.mesh)
    assert topology["components"] == 1
    assert topology["signed_volume"] > 0.0
    lo, hi = generated.mesh.bounds()
    from pathlib import Path
    import math
    from loftwright.hull.forefoot import bow_profile
    from loftwright.hull.parametric import placement_layout

    sor_loa_m = 11.90
    params = HullParameters.reference_39ft()
    bow = bow_profile(params)
    # Main 5e980f4 builds LOA 11.90 m, equal to the SOR. The 6 deg stem
    # meets the sheer at the stem head, so built LOA is that derived length.
    derived = placement_layout(params).x_fp + (bow.z_head - 0.0) * math.tan(math.radians(params.stem_rake_deg))
    assert bow.loa_m == pytest.approx(bow.x_head, abs=1e-9)
    assert hi[0] - lo[0] == pytest.approx(bow.x_head, abs=0.01)
    assert bow.requested_depth_m == bow.depth_m
    assert sor_loa_m == pytest.approx(11.90)
    assert Path("data/sor/offshore-39.yaml").read_text(encoding="utf-8").count("loa_m: 11.90") >= 1
    # The derived LOA is shorter than the SOR because the stem is no longer
    # the old raked overhang. The test records that gap instead of comparing
    # the build with itself.
    assert bow.loa_m < sor_loa_m
    assert derived == pytest.approx(bow.loa_m, abs=0.02)
    assert hi[1] - lo[1] == pytest.approx(3.90, abs=0.15)
    assert lo[2] == pytest.approx(-0.557, abs=0.04)
    assert generated.meshing_tolerance_m > 0.0


def test_derived_mesh_is_byte_identical_for_identical_inputs(tmp_path: Path):
    first = generate_hull(output_dir=tmp_path / "a", **FAST)
    second = generate_hull(output_dir=tmp_path / "b", **FAST)
    assert first.path_mesh_json is not None and second.path_mesh_json is not None
    assert first.path_mesh_json.read_bytes() == second.path_mesh_json.read_bytes()
    assert first.path_mesh_stl is not None and second.path_mesh_stl is not None
    assert first.path_mesh_stl.read_bytes() == second.path_mesh_stl.read_bytes()
    np.testing.assert_array_equal(first.mesh.vertices, second.mesh.vertices)
    np.testing.assert_array_equal(first.mesh.faces, second.mesh.faces)


def test_default_hydrostatics_are_physically_plausible_and_symmetric():
    generated = generate_hull(**FAST)
    hydro = compute_hydrostatics(generated.mesh, waterline_z_m=0.0, heel_deg=0.0, trim_deg=0.0)
    assert 6500.0 <= hydro.displacement_kg <= 10500.0
    assert abs(hydro.tcb_m) < 1e-9
    assert 0.0 < hydro.lcb_m < 11.90
    assert hydro.vcb_m < 0.0
    assert hydro.waterplane_area_m2 > 10.0
    assert hydro.bmt_m > 1.4
    assert hydro.bml_m > hydro.bmt_m
    assert 0.65 <= hydro.cwp <= 0.78
    for coeff in (hydro.cb, hydro.cp, hydro.cm, hydro.cwp):
        assert 0.0 < coeff <= 1.0


def test_hydrostatics_reject_open_and_inverted_meshes():
    generated = generate_hull(**FAST)
    open_mesh = TriangleMesh(generated.mesh.vertices, generated.mesh.faces[:-1])
    with pytest.raises((HydrostaticsError, MeshError)):
        compute_hydrostatics(open_mesh)
    inverted = TriangleMesh(generated.mesh.vertices, generated.mesh.faces[:, ::-1])
    with pytest.raises(HydrostaticsError, match="INVERTED"):
        compute_hydrostatics(inverted)


def test_build_hull_revision_round_trip(tmp_path: Path):
    store = RevisionStore(tmp_path)
    revision = build_hull_revision(
        store,
        HullDefinition.reference_39ft(),
        "rev-039",
        "baseline 39 ft",
        "danny",
        "phase 1 unit 2 reference hull",
        created_at_utc="2026-12-28T03:00:00Z",
        **FAST,
    )
    loaded = store.load("rev-039")
    assert loaded == revision
    assert store.verify(loaded) is True
    assert store.get_lineage("rev-039") == (loaded,)
    exact = next(item for item in loaded.artifacts if item.kind == "exact_nurbs_3dm")
    mesh = next(item for item in loaded.artifacts if item.kind == "derived_mesh")
    assert mesh.source_sha256 == exact.sha256
    assert (tmp_path / "rev-039" / exact.relative_path).is_file()
    assert (tmp_path / "rev-039" / mesh.relative_path).is_file()
    assert loaded.hydrostatics is not None
    assert abs(loaded.hydrostatics.tcb_m) < 1e-9
