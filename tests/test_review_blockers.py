"""Regression tests for the six PR #3 review blockers."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import rhino3dm

from loftwright.domain.hull import HullDefinition, HullParameters, effective_canoe_body_draft_m
from loftwright.domain.revision import DesignRevision, revision_payload_sha256
from loftwright.domain.serialize import compute_sha256
from loftwright.hull.generator import (
    build_station_grids,
    generate_hull,
    keel_z,
    station_abscissae,
    waterline_half_beam,
)
from loftwright.hull.mesh import TriangleMesh
from loftwright.hull.nurbs import evaluate_surface, interpolate_surface_monotone_u, sample_surface_at_params
from loftwright.hydrostatics.solver import _section_area, compute_hydrostatics
from loftwright.pipeline import build_hull_revision
from loftwright.revisions import RevisionExistsError, RevisionStore
from tests.helpers import reference_hull


FAST = {"n_stations": 15, "n_points_per_half_station": 11}


def _legacy_v1_payload(*, draft_m: float, revision_id: str) -> dict[str, object]:
    hull = reference_hull().to_dict()
    parameters = dict(hull["parameters"])
    parameters.pop("canoe_body_draft_m", None)
    parameters.pop("section_family", None)
    parameters.pop("transom_variant", None)
    parameters.pop("lcb_pct_lwl", None)
    parameters.pop("forefoot_radius_m", None)
    parameters.pop("stem_rake_deg", None)
    parameters.pop("forefoot_depth_m", None)
    parameters.pop("experimental_forefoot", None)
    parameters.pop("bow_method", None)
    parameters.pop("wedge_start_aft_of_fp_m", None)
    parameters.pop("wedge_offset_sheer_m", None)
    parameters.pop("profile_offset_m", None)
    parameters.pop("profile_taper_end_z_m", None)
    parameters.pop("blend_section_spacing_m", None)
    parameters["draft_m"] = draft_m
    if parameters["rocker_bow_m"] >= draft_m:
        parameters["rocker_bow_m"] = 0.05
    if parameters["rocker_stern_m"] >= draft_m:
        parameters["rocker_stern_m"] = 0.04
    hull["parameters"] = parameters
    payload = {
        "schema_version": "loftwright.revision.v1",
        "revision_id": revision_id,
        "name": "legacy",
        "parent_revision_id": None,
        "created_at_utc": "2026-12-28T02:00:00Z",
        "author": "loftwright",
        "message": "main-era revision",
        "hull": hull,
        "artifacts": [],
        "hydrostatics": None,
        "fairness": None,
    }
    payload["content_sha256"] = compute_sha256(payload)
    return payload


def _write_legacy(store_root: Path, payload: dict[str, object]) -> None:
    revision_dir = store_root / str(payload["revision_id"])
    revision_dir.mkdir(parents=True)
    (revision_dir / "revision.json").write_text(
        json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize("draft_m", [2.20, 0.40])
def test_legacy_v1_revision_without_canoe_body_draft_loads(tmp_path: Path, draft_m: float):
    payload = _legacy_v1_payload(draft_m=draft_m, revision_id="legacy")
    _write_legacy(tmp_path, payload)
    store = RevisionStore(tmp_path)
    loaded = store.load("legacy")
    assert loaded.content_sha256 == payload["content_sha256"]
    assert loaded.hull.parameters.canoe_body_draft_m is None
    assert loaded.hull.parameters.draft_m == pytest.approx(draft_m)
    assert "canoe_body_draft_m" not in loaded.hull.parameters.to_dict()
    assert store.verify("legacy") is True
    assert store.get_lineage("legacy") == (loaded,)
    assert revision_payload_sha256(loaded) == payload["content_sha256"]


def test_failed_artifact_stage_leaves_revision_id_reusable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    store = RevisionStore(tmp_path)
    original = RevisionStore._stage_artifact

    def boom(self, tmp_dir, relative_path, source):
        if str(relative_path).endswith("hull.mesh.json"):
            raise OSError("disk full")
        return original(self, tmp_dir, relative_path, source)

    monkeypatch.setattr(RevisionStore, "_stage_artifact", boom)
    with pytest.raises(OSError, match="disk full"):
        build_hull_revision(
            store,
            HullDefinition.reference_39ft(),
            "r1",
            "n",
            "a",
            "m",
            created_at_utc="2026-12-28T02:00:00Z",
            **FAST,
        )
    assert not (tmp_path / "r1").exists()
    monkeypatch.setattr(RevisionStore, "_stage_artifact", original)
    revision = build_hull_revision(
        store,
        HullDefinition.reference_39ft(),
        "r1",
        "n",
        "a",
        "m",
        created_at_utc="2026-12-28T02:00:00Z",
        **FAST,
    )
    assert revision.revision_id == "r1"
    assert (tmp_path / "r1" / "geometry" / "hull.mesh.json").is_file()
    with pytest.raises(RevisionExistsError):
        build_hull_revision(
            store,
            HullDefinition.reference_39ft(),
            "r1",
            "n",
            "a",
            "m",
            created_at_utc="2026-12-28T02:00:00Z",
            **FAST,
        )


def _surface_area(surface: rhino3dm.NurbsSurface, n_u: int = 24, n_v: int = 36) -> float:
    grid = np.zeros((n_u, n_v, 3), dtype=np.float64)
    for i in range(n_u):
        for j in range(n_v):
            grid[i, j] = evaluate_surface(surface, i / (n_u - 1), j / (n_v - 1))
    area = 0.0
    for i in range(n_u - 1):
        for j in range(n_v - 1):
            p00, p10 = grid[i, j], grid[i + 1, j]
            p01, p11 = grid[i, j + 1], grid[i + 1, j + 1]
            area += 0.5 * float(np.linalg.norm(np.cross(p10 - p00, p11 - p00)))
            area += 0.5 * float(np.linalg.norm(np.cross(p11 - p00, p01 - p00)))
    return area


def test_exported_transom_surface_has_positive_area(tmp_path: Path):
    generated = generate_hull(output_dir=tmp_path, **FAST)
    model = rhino3dm.File3dm.Read(str(generated.path_3dm))
    assert model is not None
    transom = None
    for obj in model.Objects:
        if obj.Attributes.Name == "Transom":
            transom = obj.Geometry
    assert isinstance(transom, rhino3dm.NurbsSurface)
    samples = [
        evaluate_surface(transom, u, v)
        for u in (0.0, 0.5, 1.0)
        for v in (0.0, 0.25, 0.5, 0.75, 1.0)
    ]
    ys = [point[1] for point in samples]
    assert max(ys) - min(ys) > 0.5
    nurbs_area = _surface_area(transom)
    mesh = generated.mesh
    transom_faces = []
    for face in mesh.faces:
        pts = mesh.vertices[face]
        if np.all(np.abs(pts[:, 0]) <= 1e-8):
            transom_faces.append(pts)
    mesh_area = 0.0
    for pts in transom_faces:
        mesh_area += 0.5 * float(np.linalg.norm(np.cross(pts[1] - pts[0], pts[2] - pts[0])))
    assert nurbs_area > 0.5
    assert mesh_area > 0.5
    assert abs(nurbs_area - mesh_area) / mesh_area < 0.02


def test_reloaded_hull_surfaces_do_not_cross_centerline(tmp_path: Path):
    generated = generate_hull(output_dir=tmp_path, n_stations=21, n_points_per_half_station=13)
    model = rhino3dm.File3dm.Read(str(generated.path_3dm))
    assert model is not None
    surfaces = {}
    for obj in model.Objects:
        if obj.Attributes.Name == "Port hull":
            surfaces["port"] = obj.Geometry
        elif obj.Attributes.Name == "Starboard hull":
            surfaces["starboard"] = obj.Geometry
    port_y = []
    starboard_y = []
    for i in range(101):
        u = 0.8 + 0.2 * i / 100
        for j in range(41):
            v = j / 40
            port_y.append(evaluate_surface(surfaces["port"], u, v)[1])
            starboard_y.append(evaluate_surface(surfaces["starboard"], u, v)[1])
    assert min(port_y) >= -1e-9
    assert max(starboard_y) <= 1e-9


def _trapezoid_prism() -> TriangleMesh:
    profile = [(-1.0, -1.0), (1.0, -1.0), (3.0, 1.0), (-3.0, 1.0)]
    vertices = []
    for x in (0.0, 10.0):
        for y, z in profile:
            vertices.append((x, y, z))
    faces = []
    # sides
    for i in range(4):
        a = i
        b = (i + 1) % 4
        faces.append((a, b, b + 4))
        faces.append((a, b + 4, a + 4))
    # caps, outward
    faces.append((0, 2, 1))
    faces.append((0, 3, 2))
    faces.append((4, 5, 6))
    faces.append((4, 6, 7))
    mesh = TriangleMesh(vertices, faces)
    # Ensure outward orientation.
    from loftwright.hull.mesh import orient_generated_mesh_outward, validate_closed_mesh

    mesh = orient_generated_mesh_outward(mesh)
    validate_closed_mesh(mesh)
    return mesh


def test_section_area_clips_waterline_between_vertices():
    mesh = _trapezoid_prism()
    area = _section_area(mesh, 5.0, -0.5)
    assert area == pytest.approx(1.25, abs=1e-6)
    hydro = compute_hydrostatics(mesh, waterline_z_m=-0.5)
    assert hydro.cm == pytest.approx(0.833333333333, abs=1e-6)
    assert hydro.cp == pytest.approx(1.0, abs=1e-6)


def test_identical_revisions_are_byte_identical(tmp_path: Path):
    kwargs = dict(
        hull=HullParameters.reference_39ft(),
        revision_id="r1",
        name="n",
        author="a",
        message="m",
        created_at_utc="2026-12-28T02:00:00Z",
        **FAST,
    )
    first = build_hull_revision(RevisionStore(tmp_path / "a"), **kwargs)
    second = build_hull_revision(RevisionStore(tmp_path / "b"), **kwargs)
    bytes_a = (tmp_path / "a" / "r1" / "geometry" / "hull.3dm").read_bytes()
    bytes_b = (tmp_path / "b" / "r1" / "geometry" / "hull.3dm").read_bytes()
    assert bytes_a == bytes_b
    exact_a = next(item for item in first.artifacts if item.kind == "exact_nurbs_3dm")
    exact_b = next(item for item in second.artifacts if item.kind == "exact_nurbs_3dm")
    mesh_a = next(item for item in first.artifacts if item.kind == "derived_mesh")
    mesh_b = next(item for item in second.artifacts if item.kind == "derived_mesh")
    assert exact_a.sha256 == exact_b.sha256
    assert mesh_a.sha256 == mesh_b.sha256
    assert first.content_sha256 == second.content_sha256


def test_direct_hull_parameters_default_canoe_body_draft(tmp_path: Path):
    default = HullParameters()
    wider = HullParameters(beam_m=4.0)
    assert default.canoe_body_draft_m == pytest.approx(0.557)
    assert wider.canoe_body_draft_m == pytest.approx(0.557)
    assert default.to_dict()["canoe_body_draft_m"] == pytest.approx(0.557)
    for index, params in enumerate((default, wider)):
        revision = build_hull_revision(
            RevisionStore(tmp_path / f"draft-{index}"),
            params,
            "r1",
            "n",
            "a",
            "m",
            created_at_utc="2026-12-28T02:00:00Z",
            **FAST,
        )
        assert revision.hull.parameters.canoe_body_draft_m == pytest.approx(0.557)
        assert revision.hydrostatics is not None
        assert 7.0 <= revision.hydrostatics.displacement_m3 <= 8.5
        assert 7000.0 <= revision.hydrostatics.displacement_kg <= 8500.0


def test_legacy_v1_json_keeps_missing_canoe_body_draft_and_hash():
    data = HullParameters.reference_39ft().to_dict()
    data.pop("canoe_body_draft_m")
    restored = HullParameters.from_dict(data)
    assert restored.canoe_body_draft_m is None
    assert "canoe_body_draft_m" not in restored.to_dict()
    payload = _legacy_v1_payload(draft_m=2.20, revision_id="legacy-hash")
    loaded = DesignRevision.from_dict(payload)
    assert loaded.hull.parameters.canoe_body_draft_m is None
    assert loaded.content_sha256 == payload["content_sha256"]
    assert revision_payload_sha256(loaded) == payload["content_sha256"]


def test_generation_refuses_missing_canoe_body_draft(tmp_path: Path):
    data = HullParameters.reference_39ft().to_dict()
    data.pop("canoe_body_draft_m")
    legacy = HullParameters.from_dict(data)
    assert legacy.canoe_body_draft_m is None
    with pytest.raises(ValueError, match="canoe_body_draft_m must be set explicitly"):
        effective_canoe_body_draft_m(legacy)
    with pytest.raises(ValueError, match="canoe_body_draft_m must be set explicitly"):
        generate_hull(legacy, **FAST)
    with pytest.raises(ValueError, match="canoe_body_draft_m must be set explicitly"):
        build_hull_revision(
            RevisionStore(tmp_path),
            legacy,
            "r1",
            "n",
            "a",
            "m",
            created_at_utc="2026-12-28T02:00:00Z",
            **FAST,
        )
    assert not (tmp_path / "r1").exists()


def _bow_entry_parameters(angle_deg: float) -> HullParameters:
    payload = HullParameters.reference_39ft().to_dict()
    payload["bow_entry_half_angle_deg"] = angle_deg
    return HullParameters.from_dict(payload)


@pytest.mark.parametrize("angle_deg", [17.5, 20.0, 40.0])
def test_bow_nurbs_interpolates_stations_without_centerline_crossing(angle_deg: float):
    params = _bow_entry_parameters(angle_deg)
    generated = generate_hull(params, n_stations=21, n_points_per_half_station=13)
    _, _, _, u_port, v_port = interpolate_surface_monotone_u(generated.station_grids["port"])
    port = generated.surfaces["port"]
    starboard = generated.surfaces["starboard"]
    intended = generated.station_grids["port"][19, :, 1]
    evaluated = np.array(
        [evaluate_surface(port, float(u_port[19]), float(v_port[j]))[1] for j in range(len(v_port))]
    )
    assert np.max(np.abs(evaluated - intended)) < 1e-3
    for i in range(generated.n_stations):
        for j in range(generated.n_points_per_half_station):
            port_point = evaluate_surface(port, float(u_port[i]), float(v_port[j]))
            starboard_point = evaluate_surface(starboard, float(u_port[i]), float(v_port[j]))
            assert np.linalg.norm(port_point - generated.station_grids["port"][i, j]) < 1e-3
            assert np.linalg.norm(starboard_point - generated.station_grids["starboard"][i, j]) < 1e-3
    port_y = []
    starboard_y = []
    for i in range(81):
        u = 0.75 + 0.25 * i / 80
        for j in range(61):
            v = j / 60
            port_y.append(evaluate_surface(port, u, v)[1])
            starboard_y.append(evaluate_surface(starboard, u, v)[1])
    assert min(port_y) >= -1e-9
    assert max(starboard_y) <= 1e-9


@pytest.mark.parametrize(
    "artifact_path",
    ["revision.json", "REVISION.JSON", "revision.json/sub.txt"],
)
def test_artifact_cannot_overwrite_revision_json(tmp_path: Path, artifact_path: str):
    revision = build_hull_revision(
        RevisionStore(tmp_path / "src"),
        HullParameters.reference_39ft(),
        "r1",
        "n",
        "a",
        "m",
        created_at_utc="2026-12-28T02:00:00Z",
        **FAST,
    )
    store = RevisionStore(tmp_path / "dst")
    with pytest.raises(ValueError, match="revision.json"):
        store.save(revision, artifact_files={artifact_path: b"evil"})
    leftovers = [path for path in (tmp_path / "dst").rglob("*") if path.is_file() or path.is_dir()]
    assert leftovers == []
    assert store.list_revisions() == ()
    saved = store.save(revision, artifact_files={"geometry/note.txt": b"ok"})
    assert saved.is_file()
    assert store.load("r1").revision_id == "r1"


def _assert_half_stations_are_monotone(params: HullParameters, n_stations: int, n_points: int) -> None:
    grids = build_station_grids(params, n_stations, n_points)
    port = grids["port"]
    assert float(np.diff(port[:, :, 1], axis=1).min()) >= -1e-9
    assert float(np.diff(port[:, :, 2], axis=1).min()) >= -1e-12
    xs = station_abscissae(params, n_stations)
    for i, x in enumerate(xs):
        z_k = keel_z(params, float(x))
        y_wl = waterline_half_beam(params, float(x))
        if z_k >= 0.0 or y_wl <= 1e-6 or float(x) >= params.loa_m - 1e-12:
            continue
        hits = np.flatnonzero(
            (np.abs(port[i, :, 1] - y_wl) <= 1e-9) & (np.abs(port[i, :, 2]) <= 1e-9)
        )
        assert len(hits) == 1
        join = int(hits[0])
        assert 0 < join < n_points - 1
        assert np.all(np.diff(port[i, : join + 1, 1]) >= -1e-12)
        assert np.all(port[i, : join + 1, 2] <= 1e-12)
        assert np.all(port[i, join:, 2] >= -1e-12)


def _assert_exported_sides_stay_on_half_spaces(params: HullParameters, tmp_path: Path) -> None:
    generated = generate_hull(params, output_dir=tmp_path, n_stations=21, n_points_per_half_station=13)
    model = rhino3dm.File3dm.Read(str(generated.path_3dm))
    assert model is not None
    surfaces = {obj.Attributes.Name: obj.Geometry for obj in model.Objects}
    u = np.linspace(0.0, 1.0, 80)
    v = np.linspace(0.0, 1.0, 50)
    port = sample_surface_at_params(surfaces["Port hull"], u, v)
    starboard = sample_surface_at_params(surfaces["Starboard hull"], u, v)
    assert float(port[:, :, 1].min()) >= -1e-9
    assert float(starboard[:, :, 1].max()) <= 1e-9


@pytest.mark.parametrize("n_points", [9, 13])
def test_default_half_stations_keep_dwl_join_without_z_fold(n_points: int):
    _assert_half_stations_are_monotone(HullParameters(), 21, n_points)
    _assert_half_stations_are_monotone(HullParameters.reference_39ft(), 21, n_points)


def test_shallow_high_deadrise_stations_and_nurbs_do_not_cross_centerline(tmp_path: Path):
    params = HullParameters(
        canoe_body_draft_m=0.25,
        beam_m=2.5,
        deadrise_mid_deg=45.0,
        rocker_bow_m=0.10,
        rocker_stern_m=0.05,
    )
    _assert_half_stations_are_monotone(params, 21, 13)
    _assert_exported_sides_stay_on_half_spaces(params, tmp_path)


@pytest.mark.parametrize(
    "overrides",
    [
        {"beam_m": 4.0},
        {"canoe_body_draft_m": 0.40, "beam_m": 3.2, "deadrise_mid_deg": 30.0},
        {"canoe_body_draft_m": 0.78, "beam_m": 4.3, "deadrise_mid_deg": 8.0},
        {"lwl_m": 11.2, "bow_entry_half_angle_deg": 40.0},
        {"transom_beam_ratio": 0.55, "deadrise_mid_deg": 22.0},
        {
            "canoe_body_draft_m": 0.30,
            "beam_m": 2.8,
            "deadrise_mid_deg": 40.0,
            "rocker_stern_m": 0.02,
        },
    ],
)
def test_parameter_sweep_has_no_station_fold_or_nurbs_centerline_crossing(
    tmp_path: Path, overrides: dict[str, float]
):
    payload = HullParameters.reference_39ft().to_dict()
    payload.update(overrides)
    params = HullParameters.from_dict(payload)
    _assert_half_stations_are_monotone(params, 21, 9)
    _assert_half_stations_are_monotone(params, 21, 13)
    _assert_exported_sides_stay_on_half_spaces(params, tmp_path)
