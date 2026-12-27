from __future__ import annotations

import ast
import copy
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

import jsonschema
import numpy as np
import pytest
from pydantic import ValidationError

from reference import analytic
from reference.mesh import GeometryError, Mesh, generate, read_obj, read_stl, validate, write_obj, write_stl
from reference.mesh_solver import solve_mesh
from runners.common import prepare, world_plane
from runners.run_suite import baseline_eval, case_status, compare, numerically_repeatable, verify_artifacts
from schema.fixture import ROOT, UNITS, Fixture, load_all, load_fixture, metric_tolerance

FIXTURES = load_all()
BY_ID = {f.id: f for f in FIXTURES}
DIMS = {"length": 10.0, "beam": 3.0, "depth": 2.0}


def test_corpus_and_hashes():
    assert {f.benchmark for f in FIXTURES} == {"B01", "B02", "B03", "B04", "B05"}
    assert len(BY_ID) == len(FIXTURES)
    verify_artifacts(FIXTURES)


def test_json_schema():
    schema = json.loads((ROOT/"schema"/"fixture.schema.json").read_text())
    assert schema == Fixture.model_json_schema()
    for f in FIXTURES:
        jsonschema.validate(json.loads((ROOT/"fixtures"/f"{f.id}.json").read_text()), schema)


@pytest.mark.parametrize("mutation", [
    lambda d: d.update(unknown_field=1),
    lambda d: d["hull"]["parameters"].update(length=-1),
    lambda d: d["loading"].update(density_kg_m3=0),
    lambda d: d["expected_units"].update(volume="ft^3"),
    lambda d: d["transform"].update(linear=[[2, 0, 0], [0, 1, 0], [0, 0, 1]]),
    lambda d: d.update(id="B02_wrong"),
    lambda d: d["source"].update(restricted_data=True),
])
def test_schema_rejects_invalid_data(mutation):
    d = BY_ID["B01_barge_nominal"].model_dump(mode="json")
    mutation(d)
    with pytest.raises(ValidationError):
        Fixture.model_validate(d)


def test_brief_b01_values():
    r = analytic.solve("barge", DIMS, 1.0)
    expected = {
        "volume": 30.0, "displacement": 30750.0, "lcb": 0.0, "tcb": 0.0,
        "vcb": 0.5, "waterplane_area": 30.0, "lcf": 0.0, "wetted_surface": 56.0,
        "i_t": 22.5, "i_l": 250.0, "bm_t": 0.75, "bm_l": 25/3,
        "kb": 0.5, "km_t": 1.25, "km_l": 0.5+25/3, "gz": 0.0,
    }
    for k, v in expected.items():
        assert r[k] == pytest.approx(v, abs=1e-12)


@pytest.mark.parametrize("shape", ["barge", "wedge", "vwedge"])
def test_polytope_clipping_matches_upright_formulas(shape):
    a = analytic.poly_solve(shape, DIMS, 1.1, heel=1e-9)
    b = analytic.closed_form_upright(shape, DIMS, 1.1)
    for k in a:
        assert a[k] == pytest.approx(b[k], rel=1e-7, abs=1e-7), k


@pytest.mark.parametrize("f", [f for f in FIXTURES if f.benchmark != "B05"], ids=lambda f: f.id)
def test_stored_reference_values(f):
    dims = f.hull.parameters.model_dump()
    w = f.waterplane
    if f.calculation == "constant_volume_gz":
        draft, r = analytic.constant_volume(
            f.hull.shape, dims, f.loading.target_volume_m3, w.heel_deg, w.trim_deg,
            f.loading.density_kg_m3, f.loading.cog_m)
        r["equilibrium_draft"] = draft
        assert r["volume"] == pytest.approx(f.loading.target_volume_m3, rel=1e-9)
    else:
        r = analytic.solve(f.hull.shape, dims, w.draft_m, w.heel_deg, w.trim_deg,
                           f.loading.density_kg_m3, f.loading.cog_m)
    for k, v in f.expected.items():
        assert r[k] == pytest.approx(v, rel=1e-10, abs=1e-10), k
        assert f.expected_units[k] == UNITS[k]


@pytest.mark.parametrize("heel", [-10.0, -5.0, 5.0, 10.0])
def test_barge_wall_sided_gz(heel):
    _, r = analytic.constant_volume("barge", DIMS, 30.0, heel=heel, cog=(0, 0, 0.8))
    assert r["gz"] == pytest.approx(analytic.barge_wall_sided_gz(DIMS, 1.0, heel, 0.8), abs=1e-10)


def test_ellipsoid_complement_and_sphere():
    a = analytic.solve("ellipsoid", DIMS, 0.7, heel=12, trim=4)
    # Complement across the same plane is obtained by reflecting the body
    # through its center. Check the upright complement directly.
    lo = analytic.solve("ellipsoid", DIMS, 0.7)
    hi = analytic.solve("ellipsoid", DIMS, 1.3)
    full = 4/3*math.pi*5*1.5*1
    assert lo["volume"]+hi["volume"] == pytest.approx(full)
    assert a["volume"] > 0
    sphere = {"length": 2.0, "beam": 2.0, "depth": 2.0}
    h = 0.8
    s = analytic.solve("ellipsoid", sphere, h, heel=20, trim=-10)
    # Use upright sphere for elementary formulas.
    s = analytic.solve("ellipsoid", sphere, h)
    assert s["volume"] == pytest.approx(math.pi*h*h*(3-h)/3)
    assert s["wetted_surface"] == pytest.approx(2*math.pi*h)
    assert s["i_t"] == pytest.approx(math.pi*(1-(h-1)**2)**2/4)


def test_derivative_of_volume_is_waterplane_area():
    for shape in ["barge", "wedge", "vwedge", "ellipsoid"]:
        eps = 1e-5
        a = analytic.solve(shape, DIMS, 1.2-eps, heel=8, trim=3)
        b = analytic.solve(shape, DIMS, 1.2+eps, heel=8, trim=3)
        m = analytic.solve(shape, DIMS, 1.2, heel=8, trim=3)
        nz = analytic.rotation(8, 3)[2, 2]
        assert (b["volume"]-a["volume"])/(2*eps) == pytest.approx(m["waterplane_area"]*nz, rel=1e-6)


@pytest.mark.parametrize("shape", ["barge", "wedge", "vwedge", "ellipsoid"])
def test_mesh_roundtrip(shape, tmp_path):
    m = generate(shape, DIMS, 2)
    info = validate(m)
    assert info["components"] == 1 and info["signed_volume"] > 0
    write_obj(m, tmp_path/"m.obj")
    write_stl(m, tmp_path/"m.stl")
    assert read_obj(tmp_path/"m.obj").digest() == m.digest()
    stl = read_stl(tmp_path/"m.stl")
    assert validate(stl)["signed_volume"] == pytest.approx(info["signed_volume"])
    tm = m.to_trimesh()
    assert tm.is_watertight
    assert tm.volume == pytest.approx(info["signed_volume"])


@pytest.mark.parametrize("f", [f for f in FIXTURES if f.benchmark == "B05"], ids=lambda f: f.id)
def test_invalid_geometry_rejected_deterministically(f):
    errors = []
    for _ in range(2):
        with pytest.raises(GeometryError) as e:
            baseline_eval(f)
        errors.append((e.value.code, str(e.value)))
    assert errors[0] == errors[1]
    assert errors[0][0] == f.expected_rejection.code


def test_self_intersecting_fixture_is_closed_manifold():
    f = BY_ID["B05_self_intersecting"]
    m = read_obj(ROOT/f.geometry.files["obj"].path)
    assert validate(m, check_intersections=False)["components"] == 1
    with pytest.raises(GeometryError, match="SELF_INTERSECTION"):
        validate(m)


def test_nonfinite_mesh_rejected():
    m = generate("barge", DIMS, 1)
    m.vertices[0, 0] = np.nan
    with pytest.raises(GeometryError, match="NONFINITE"):
        validate(m)


@pytest.mark.parametrize("fid", [
    "B01_barge_nominal", "B01_barge_combined", "B01_barge_gz_60",
    "B02_wedge_combined", "B02_vwedge_combined",
    "B03_wedge_mirror_y", "B03_wedge_yaw180", "B03_barge_yaw90",
    "B03_wedge_yaw37", "B03_wedge_yaw37_normalized", "B03_barge_unit_ft",
    "B03_barge_gz_translation", "B03_barge_scale2",
])
def test_baseline_harness(fid):
    f = BY_ID[fid]
    res = baseline_eval(f)
    rows = compare(f, "baseline", res)
    assert case_status(f, "baseline", res, rows, None) == "pass", [
        r for r in rows if r["status"] != "pass"]


def test_transformed_plane_preserves_membership():
    f = BY_ID["B03_wedge_mirror_x"]
    mesh, a, t = prepare(f)
    nw, hw, _, _ = world_plane(f, a, t)
    m = generate(f.hull.shape, f.hull.parameters.model_dump(), 2)
    n, h = analytic.plane(f.waterplane.heel_deg, f.waterplane.trim_deg, f.waterplane.draft_m)
    np.testing.assert_allclose(mesh.vertices @ nw-hw, m.vertices @ n-h, atol=1e-12)


def test_ellipsoid_mesh_convergence():
    errors = []
    exact = analytic.solve("ellipsoid", DIMS, 1.3)["volume"]
    for level in [2, 3, 4]:
        m = generate("ellipsoid", DIMS, level)
        errors.append(abs(solve_mesh(m, 1.3, check=False)["volume"]-exact))
    assert errors[2] < errors[1] < errors[0]
    assert 1.7 < math.log2(errors[1]/errors[2]) < 2.3


def test_comparison_detects_errors_and_missing_values():
    f = BY_ID["B01_barge_nominal"]
    values = dict(f.expected)
    values["volume"] += 0.1
    del values["tcf"]
    res = {"status": "ok", "values": values}
    rows = {r["metric"]: r for r in compare(f, "baseline", res)}
    assert rows["volume"]["status"] == "fail"
    assert rows["tcf"]["status"] == "unsupported"
    assert rows["lcb"]["relative_error"] is None
    assert case_status(f, "baseline", res, list(rows.values()), None) == "fail"
    assert metric_tolerance(f.tolerance, "volume", 30) == pytest.approx(0.0006)


def test_repeatability_distinguishes_roundoff_and_real_changes():
    a = {"status": "ok", "values": {"volume": 30.0}}
    b = {"status": "ok", "values": {"volume": 30.0+1e-13}}
    c = {"status": "ok", "values": {"volume": 30.001}}
    assert numerically_repeatable(a, b)
    assert not numerically_repeatable(a, c)


def test_core_does_not_import_external_solvers():
    forbidden = {"navaltoolbox", "FreeCAD", "Part", "freecad"}
    for folder in ["reference", "schema"]:
        for p in (ROOT/folder).glob("*.py"):
            tree = ast.parse(p.read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [n.name.split(".")[0] for n in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [(node.module or "").split(".")[0]]
                else:
                    continue
                assert not forbidden.intersection(names), str(p)


def test_recorded_results_are_consistent():
    path = ROOT/"results"/"b01_b05_results.json"
    if not path.exists():
        pytest.skip("benchmark results have not been generated")
    data = json.loads(path.read_text())
    assert set(data["solvers"]) == {"baseline", "navaltoolbox", "freecad_ship", "freecad_ship_mesh"}
    for c in data["cases"]:
        f = BY_ID[c["fixture_id"]]
        assert c["geometry_sha256"] == f.geometry.geometry_sha256
        if f.benchmark != "B05":
            res = {"status": c["solver_status"], "values": c["values"],
                   "sources": {r["metric"]: r["source"] for r in c["comparisons"]}}
            rows = compare(f, c["solver"], res)
            assert [r["status"] for r in rows] == [r["status"] for r in c["comparisons"]]
        if c["solver"] == "baseline":
            assert c["solver_status"] in ("ok", "rejected")


def _restore_tree(paths):
    for path, data in paths.items():
        if data is None:
            if path.exists():
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)


def test_write_report_succeeds_without_pytest_log():
    report = ROOT/"REPORT_B01_B05.md"
    results = ROOT/"results"/"b01_b05_results.json"
    csv_path = ROOT/"results"/"b01_b05_comparisons.csv"
    log = ROOT/"logs"/"pytest.log"
    saved = {
        report: report.read_bytes(),
        results: results.read_bytes(),
        csv_path: csv_path.read_bytes(),
        log: log.read_bytes() if log.exists() else None,
    }
    try:
        if log.exists():
            log.unlink()
        proc = subprocess.run(
            [sys.executable, "-m", "runners.write_report"],
            cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        text = report.read_text()
        assert "Latest test result: **pytest log was not generated**." in text
    finally:
        _restore_tree(saved)


def test_baseline_subset_preserves_recorded_solvers():
    results = ROOT/"results"/"b01_b05_results.json"
    commands = ROOT/"results"/"commands.json"
    raw_baseline = ROOT/"results"/"raw_baseline.json"
    logs = ROOT/"logs"
    saved_files = {
        results: results.read_bytes(),
        commands: commands.read_bytes(),
        raw_baseline: raw_baseline.read_bytes() if raw_baseline.exists() else None,
    }
    logs_existed = logs.exists()
    raw_present = {p.name for p in (ROOT/"results").glob("raw_*.json")}
    try:
        if logs.exists():
            shutil.rmtree(logs)
        for path in (ROOT/"results").glob("raw_*.json"):
            path.unlink()
        proc = subprocess.run(
            [sys.executable, "-m", "runners.run_suite", "--solvers", "baseline"],
            cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        data = json.loads(results.read_text())
        counts = {}
        for case in data["cases"]:
            counts[case["solver"]] = counts.get(case["solver"], 0) + 1
        assert counts == {"baseline": 65, "navaltoolbox": 65, "freecad_ship": 52, "freecad_ship_mesh": 44}
        assert set(data["solvers"]) == {"baseline", "navaltoolbox", "freecad_ship", "freecad_ship_mesh"}
    finally:
        _restore_tree(saved_files)
        if not logs_existed and logs.exists():
            shutil.rmtree(logs)
        for path in (ROOT/"results").glob("raw_*.json"):
            if path.name not in raw_present:
                path.unlink()
