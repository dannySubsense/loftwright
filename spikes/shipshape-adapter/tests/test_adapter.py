import ast
from dataclasses import FrozenInstanceError, replace
import hashlib
import inspect
import math
import os
from pathlib import Path

import pytest
import rhino3dm as r

from batten_spike.ir import *
from batten_spike.reader import Rhino3dmReader, CanonicalBackend
from batten_spike.compat import ShipshapeCompatibleBackend, ShipshapeCompatibleReader, C_TO_S, S_TO_C
from batten_spike import fixtures as fx
from batten_spike.meshops import analyze

ROOT = Path(__file__).resolve().parents[1]
B = CanonicalBackend()


def load(path, **kwargs):
    with Rhino3dmReader(**kwargs).open(str(path)) as doc:
        return doc.artifacts()[0]


@pytest.fixture
def barge():
    return load(ROOT/"fixtures/barge_m.3dm", subdivisions=1)


def error(code):
    return pytest.raises(GeometryError, match=f"^{code}:")


def test_barge_roundtrip_and_provenance(tmp_path):
    p = fx.write_barge(tmp_path/"barge.3dm")
    g = load(p, subdivisions=2)
    assert g.units == "m" and g.frame == "x_forward_y_port_z_up"
    assert len(g.patches) == 6
    assert B.bounds(g) == ((0., -1.5, 0.), (10., 1.5, 2.))
    mp = B.mass_properties(g)
    assert mp.volume_m3 == pytest.approx(60.)
    assert mp.centroid == pytest.approx((5., 0., 1.))
    assert g.topology.closed and g.topology.outward
    assert g.source_brep_solid is True
    assert not g.topology.self_intersection_checked
    assert g.provenance.source_sha256 == hashlib.sha256(p.read_bytes()).hexdigest()
    assert g.provenance.design_revision == "fixture-r1"
    assert g.provenance.mesh_method == "nurbs_span_sampling"
    assert g.object_id == g.provenance.source_object_id
    with pytest.raises(FrozenInstanceError):
        g.name = "changed"


@pytest.mark.parametrize("units", ["Meters", "Millimeters", "Centimeters", "Inches", "Feet"])
@pytest.mark.parametrize("frame", ["x_forward_y_port_z_up", "x_starboard_y_forward_z_up"])
def test_units_and_frames_normalize(tmp_path, units, frame):
    p = fx.write_barge(tmp_path/"converted.3dm", units=units, frame=frame, local_offset=(2., 3., 4.))
    g = load(p, subdivisions=1)
    assert B.bounds(g)[0] == pytest.approx((2., 1.5, 4.))
    assert B.bounds(g)[1] == pytest.approx((12., 4.5, 6.))
    assert B.mass_properties(g).volume_m3 == pytest.approx(60.)
    assert B.mass_properties(g).centroid == pytest.approx((7., 3., 5.))
    assert g.provenance.source_units == units
    assert g.provenance.source_frame == frame
    assert g.provenance.source_tolerance_m == pytest.approx(1e-6)


def test_mesh_roundtrip_preserves_double_precision(tmp_path):
    p = fx.write_barge(tmp_path/"mesh.3dm", length=10.123456789123, representation="mesh")
    g = load(p)
    assert not g.patches
    assert len(g.mesh.triangles) == 12
    assert B.bounds(g)[1][0] == pytest.approx(10.123456789123, abs=1e-12)
    assert B.mass_properties(g).volume_m3 == pytest.approx(10.123456789123*6)
    assert g.provenance.mesh_method == "stored_mesh"


def test_barge_normals_are_outward(barge):
    center = (5., 0., 1.)
    normals = []
    for i, p in enumerate(barge.patches):
        u = sum(p.domain_u)/2
        v = sum(p.domain_v)/2
        sample = B.evaluate(barge, i, u, v)
        assert norm(sample.normal) == pytest.approx(1.)
        assert dot(sample.normal, sub(sample.point, center)) > 0
        normals.append(tuple(round(x) for x in sample.normal))
    assert set(normals) == {(1,0,0), (-1,0,0), (0,1,0), (0,-1,0), (0,0,1), (0,0,-1)}
    for i, t in enumerate(barge.mesh.triangles):
        a, b, c = (barge.mesh.vertices[k] for k in t)
        n = unit(cross(sub(b,a), sub(c,a)))
        centroid = tuple((a[k]+b[k]+c[k])/3 for k in range(3))
        assert dot(n, sub(centroid, center)) > 0


@pytest.mark.parametrize("plane,area", [
    (Plane.station(3.), 6.),
    (Plane.station(0.), 6.),
    (Plane.station(10.), 6.),
    (Plane.waterline(.7), 30.),
    (Plane.waterline(0.), 30.),
    (Plane.waterline(2.), 30.),
    (Plane.buttock(.5), 20.),
    (Plane.buttock(-1.5), 20.),
])
def test_barge_sections(plane, area):
    g = load(ROOT/"fixtures/barge_m.3dm", subdivisions=3)
    s = B.section(g, plane)
    assert len(s.loops) == 1
    assert not s.open_chains
    assert s.area_m2 == pytest.approx(area)
    assert all(abs(plane.distance(p)) < 1e-8 for loop in s.loops for p in loop)


def test_sections_outside_and_through_mesh_vertices():
    g = load(ROOT/"fixtures/barge_m.3dm", subdivisions=4)
    assert B.section(g, Plane.station(11.)).loops == ()
    assert B.section(g, Plane.station(11.)).area_m2 == 0
    # x=2.5 and z=1 pass through tessellation vertices.
    assert B.section(g, Plane.station(2.5)).area_m2 == pytest.approx(6.)
    assert B.section(g, Plane.waterline(1.)).area_m2 == pytest.approx(30.)
    diagonal = B.section(g, Plane((1., 0., 1.), 6.))
    # At x+z=6, z ranges 0..2: rectangle with width 2*sqrt(2), length 3.
    assert diagonal.area_m2 == pytest.approx(6*math.sqrt(2))


@pytest.mark.parametrize("z,volume", [(-1.,0.), (0.,0.), (.7,21.), (2.,60.), (3.,60.)])
def test_barge_submerged_volume(barge, z, volume):
    s = B.submerged(barge, Plane.waterline(z))
    assert s.volume_m3 == pytest.approx(volume)
    if volume:
        assert s.centroid == pytest.approx((5., 0., min(z,2.)/2))
    else:
        assert s.centroid is None and s.mesh is None


def test_heeled_barge_matches_analytic_volume(barge):
    # Positive heel about +X lowers starboard (-Y).
    angle = math.radians(10.)
    c, s = math.cos(angle), math.sin(angle)
    # Rotate about the center of the barge.
    rot = ((1.,0.,0.,0.), (0.,c,-s,0.), (0.,s,c,0.), (0.,0.,0.,1.))
    m = matmul(translation((0,0,1)), matmul(rot, translation((0,0,-1))))
    heeled = B.transform(barge, m)
    starboard = apply_point(m, (5., -1.5, 1.))
    assert starboard[2] < 1.
    # Waterplane through the original center: half the symmetric barge remains.
    subm = B.submerged(heeled, Plane.waterline(1.))
    assert subm.volume_m3 == pytest.approx(30.)
    assert subm.centroid[1] < 0.


def parabolic_area(x, h):
    w = 2. * (1. - .5*x/12.)
    return (4./3.) * w * h * math.sqrt(h/2.)


def test_parabolic_nurbs_hull_and_convergence():
    p = ROOT/"fixtures/parabolic_hull.3dm"
    errors = []
    for n in (2, 4, 8):
        g = load(p, subdivisions=n)
        assert g.topology.valid_solid
        # The fixture stores appended patches, not a topologically joined Brep.
        assert g.source_brep_solid is False
        errors.append(abs(B.mass_properties(g).volume_m3 - 48.) / 48.)
    assert errors[2] < errors[1] < errors[0]
    assert errors[1] / errors[2] == pytest.approx(4., rel=.05)
    assert errors[2] < .02

    station = B.section(g, Plane.station(3.))
    assert station.area_m2 == pytest.approx(parabolic_area(3.,2.), rel=.02)
    water = B.section(g, Plane.waterline(.7))
    expected_water = 2*math.sqrt(.7/2.) * 2. * 9.
    assert water.area_m2 == pytest.approx(expected_water, rel=.03)

    # Shallow drafts converge more slowly because the bottom is curved.
    expected = parabolic_area(0.,.7)*9.
    sub_errors = []
    for n in (8, 16):
        refined = g if n == 8 else load(p, subdivisions=n)
        sub_errors.append(abs(B.submerged(refined, Plane.waterline(.7)).volume_m3 - expected) / expected)
    assert sub_errors[0] < .05
    assert sub_errors[1] < .015
    assert sub_errors[1] < sub_errors[0] / 3

    keel = B.evaluate(g, 0, .5, .5)
    assert keel.point == pytest.approx((6.,0.,0.))
    assert keel.normal == pytest.approx((0.,0.,-1.))
    deck = B.evaluate(g, 1, .5, .5)
    assert deck.normal == pytest.approx((0.,0.,1.))
    assert B.evaluate(g, 2, .5, .5).normal == pytest.approx((-1.,0.,0.))
    assert B.evaluate(g, 3, .5, .5).normal == pytest.approx((1.,0.,0.))


def test_curved_surface_normal_matches_analytic_gradient():
    g = load(ROOT/"fixtures/parabolic_hull.3dm", subdivisions=2)
    sample = B.evaluate(g, 0, .25, .75)
    x, y, z = sample.point
    w = 2.*(1.-.5*x/12.)
    assert z == pytest.approx(2.*(y/w)**2)
    dw = -2.*.5/12.
    dzdx = -4.*y*y/w**3 * dw
    dzdy = 4.*y/w**2
    expected = unit((dzdx, dzdy, -1.))
    assert sample.normal == pytest.approx(expected)


def test_rational_nurbs_roundtrip():
    g = load(ROOT/"fixtures/rational_surface.3dm", subdivisions=4)
    p = g.patches[0]
    assert p.weights[0][1] == pytest.approx(math.sqrt(.5))
    for v in (0., .2, .5, .8, 1.):
        s = B.evaluate(g, 0, .3, v)
        assert s.point[0] == pytest.approx(1.5)
        assert math.hypot(s.point[1], s.point[2]) == pytest.approx(2.)
        radial = (0., s.point[1]/2., s.point[2]/2.)
        assert abs(dot(radial, s.normal)) == pytest.approx(1.)
    assert not g.topology.closed


def test_affine_transform_and_reflection(barge):
    # Nonuniform scaling and reflection.
    m = ((2.,0.,0.,3.), (0.,-3.,0.,0.), (0.,0.,.5,-1.), (0.,0.,0.,1.))
    t = B.transform(barge, m)
    assert t.topology.valid_solid
    assert B.mass_properties(t).volume_m3 == pytest.approx(180.)
    assert B.mass_properties(t).centroid == pytest.approx((13.,0.,-.5))
    for i,p in enumerate(barge.patches):
        u, v = sum(p.domain_u)/2, sum(p.domain_v)/2
        a, b = B.evaluate(barge,i,u,v), B.evaluate(t,i,u,v)
        assert b.point == pytest.approx(apply_point(m,a.point))
        assert b.normal == pytest.approx(apply_normal(m,a.normal))
    assert B.mass_properties(barge).volume_m3 == pytest.approx(60.)


@pytest.mark.parametrize("representation", ["brep", "mesh"])
def test_inverted_geometry_is_reported_and_rejected(tmp_path, representation):
    g = load(fx.write_barge(tmp_path/"inverted.3dm", inverted=True, representation=representation), subdivisions=1)
    assert g.topology.closed
    assert not g.topology.outward
    assert g.topology.signed_volume_m3 == pytest.approx(-60.)
    with error("inward_orientation"):
        B.mass_properties(g)


def test_open_geometry_is_not_used_for_volume():
    g = load(ROOT/"fixtures/open_barge.3dm")
    assert not g.topology.closed
    assert g.topology.boundary_edges == 4
    assert g.topology.signed_volume_m3 is None
    with error("not_watertight"):
        B.mass_properties(g)
    with error("not_watertight"):
        B.submerged(g, Plane.waterline(1.))
    section = B.section(g, Plane.station(3.))
    assert section.area_m2 is None
    assert len(section.open_chains) == 1


def test_missing_deck_on_nurbs_hull(tmp_path):
    g = load(fx.write_parabolic_hull(tmp_path/"open.3dm", omit_deck=True), subdivisions=2)
    assert not g.topology.closed
    assert g.topology.boundary_edges > 0


def test_nonmanifold_mesh_detection():
    vertices = ((0.,0.,0.), (1.,0.,0.), (0.,1.,0.), (0.,-1.,0.), (0.,0.,1.))
    mesh = TriangleMesh(vertices, ((0,1,2),(1,0,3),(0,1,4)))
    t = analyze(mesh)
    assert t.nonmanifold_edges == 1
    assert not t.closed


def rewrite(tmp_path, change, source="barge_m.3dm"):
    model = r.File3dm.Read(str(ROOT/"fixtures"/source))
    out = r.File3dm()
    out.Settings.ModelUnitSystem = model.Settings.ModelUnitSystem
    out.Settings.ModelAbsoluteTolerance = model.Settings.ModelAbsoluteTolerance
    for i in range(model.Strings.Count):
        out.Strings.SetString(model.Strings.GetKey(i), model.Strings.GetValue(i))
    for obj in model.Objects:
        g = obj.Geometry
        if isinstance(g, r.Brep):
            out.Objects.AddBrep(g, obj.Attributes)
        elif isinstance(g, r.Mesh):
            out.Objects.AddMesh(g, obj.Attributes)
    change(out)
    p = tmp_path/"changed.3dm"
    assert out.Write(str(p), 8)
    return p


def test_missing_units_fail_closed(tmp_path):
    def change(f):
        f.Settings.ModelUnitSystem = r.UnitSystem.None_
    p = rewrite(tmp_path, change)
    with error("unsupported_units"):
        load(p)


@pytest.mark.parametrize("unit_name", ["Unset", "CustomUnits"])
def test_unsupported_units_fail_closed(tmp_path, monkeypatch, unit_name):
    from types import SimpleNamespace
    from batten_spike import reader

    # rhino3dm 9.2.0 resets these two values to Metres when they are assigned.
    # Inject them at the reader boundary to verify that the adapter rejects them.
    p = fx.write_barge(tmp_path/"units.3dm")
    model = r.File3dm.Read(str(p))
    settings = SimpleNamespace(
        ModelUnitSystem=getattr(r.UnitSystem, unit_name),
        ModelAbsoluteTolerance=model.Settings.ModelAbsoluteTolerance,
    )
    wrapped = SimpleNamespace(Settings=settings, Strings=model.Strings, Objects=model.Objects)
    monkeypatch.setattr(reader, "r", SimpleNamespace(
        File3dm=SimpleNamespace(FromByteArray=lambda data: wrapped),
        UnitSystem=r.UnitSystem,
    ))
    with error("unsupported_units"):
        load(p)


def test_frame_must_be_explicit_and_consistent(tmp_path):
    p = rewrite(tmp_path, lambda f: f.Strings.Delete("batten.frame"))
    with error("unknown_frame"):
        load(p)
    assert load(p, frame="x_forward_y_port_z_up", subdivisions=1).topology.valid_solid
    with error("frame_conflict"):
        load(ROOT/"fixtures/barge_m.3dm", frame="x_starboard_y_forward_z_up")


def test_file_and_document_errors(tmp_path):
    with error("file_not_found"):
        load(tmp_path/"missing.3dm")
    bad = tmp_path/"bad.3dm"
    bad.write_text("not a 3dm")
    with error("invalid_file"):
        load(bad)
    with error("unsupported_format"):
        load(tmp_path/"model.step")
    doc = Rhino3dmReader(subdivisions=1).open(str(ROOT/"fixtures/barge_m.3dm"))
    g = doc.artifacts()[0]
    assert [s.name for s in doc.skipped()] == ["Reference point"]
    doc.close()
    doc.close()
    with error("document_closed"):
        doc.artifacts()
    assert B.mass_properties(g).volume_m3 == pytest.approx(60.)


def test_invalid_operations(barge):
    with error("invalid_transform"):
        B.transform(barge, ((0.,)*4,)*4)
    with error("invalid_plane"):
        Plane((0.,0.,0.), 0.)
    with error("out_of_domain"):
        B.evaluate(barge, 0, -100., -100.)
    with error("unsupported_capability"):
        B.require("exact_brep_boolean")
    with error("invalid_input"):
        Rhino3dmReader(subdivisions=0)


def trimmed_disk_file(path, cached):
    f = fx._model()
    circle = r.Circle(r.Point3d(0,0,0), 2.).ToNurbsCurve()
    disk = r.Brep.CreateTrimmedPlane(r.Plane.WorldXY, circle)
    assert disk.IsValid
    if cached:
        m = r.Mesh()
        m.Vertices.UseDoublePrecisionVertices = True
        m.Vertices.Add(r.Point3d(0,0,0))
        count = 32
        for i in range(count):
            a = 2*math.pi*i/count
            m.Vertices.Add(r.Point3d(2*math.cos(a), 2*math.sin(a), 0))
        for i in range(count):
            m.Faces.AddFace(0, 1+i, 1+(i+1)%count)
        assert disk.Faces[0].SetMesh(r.MeshType.Analysis, m)
    f.Objects.AddBrep(disk, fx._attrs("Trimmed disk"))
    return fx._write(f, path)


def test_trimmed_face_requires_cached_mesh(tmp_path):
    with error("requires_rhino"):
        load(trimmed_disk_file(tmp_path/"trim.3dm", False))
    g = load(trimmed_disk_file(tmp_path/"cached.3dm", True))
    assert g.patches[0].trimmed
    assert g.provenance.mesh_method == "cached_analysis_mesh"
    assert len(g.mesh.triangles) == 32
    assert not g.topology.closed
    with error("requires_rhino"):
        B.evaluate(g, 0, 0., 0.)


def test_unsupported_selected_instance_fails(tmp_path):
    f = fx._model()
    box = r.Brep.CreateFromBox(r.BoundingBox(0,0,0,1,1,1))
    idx = f.InstanceDefinitions.Add("block", "", r.Point3d(0,0,0), [box], [r.ObjectAttributes()])
    assert idx >= 0
    f.Objects.AddInstanceObject(idx, r.Transform.Translation(2,0,0), fx._attrs("Instance hull"))
    p = fx._write(f, tmp_path/"instance.3dm")
    with error("unsupported_geometry"):
        load(p)


def test_compatibility_wrapper_roundtrip():
    reader = ShipshapeCompatibleReader(Rhino3dmReader(subdivisions=1))
    backend = ShipshapeCompatibleBackend()
    doc = reader.open(str(ROOT/"fixtures/barge_m.3dm"))
    objects = reader.get_objects(doc)
    reader.close(doc)
    shape = objects[0]["shape"]
    assert set(objects[0]) == {"label","has_shape","shape","global_cog"}
    assert backend.volume(shape) == pytest.approx(60e9)
    assert backend.centroid(shape) == pytest.approx((0.,5000.,1000.))
    assert objects[0]["global_cog"] == pytest.approx((0.,5000.,1000.))
    assert backend.bounding_box(shape) == pytest.approx((-1500.,0.,0.,1500.,10000.,2000.))
    assert objects[1]["has_shape"] is False

    copied = backend.copy(shape)
    backend.translate(copied, 100., 200., 300.)
    assert backend.centroid(copied) == pytest.approx((100.,5200.,1300.))
    assert backend.centroid(shape) == pytest.approx((0.,5000.,1000.))

    cut = backend.intersect_with_box(shape, (-2000.,-1000.,-1000.), (4000.,12000.,1700.))
    assert backend.volume(cut) == pytest.approx(21e9)
    assert backend.centroid(cut) == pytest.approx((0.,5000.,350.))
    assert backend.intersect_with_box(shape, (5000.,0.,0.), (100.,100.,100.)) is None

    p = (1.2, -3.4, 5.6)
    assert apply_point(S_TO_C, apply_point(C_TO_S,p)) == pytest.approx(p)
    assert apply_point(C_TO_S,(0.,1.,0.)) == pytest.approx((-1000.,0.,0.))


def _shipshape_geometry_source():
    upstream = Path(os.environ.get("LOFTWRIGHT_UPSTREAM_DIR", ROOT.parents[1]/"upstream"))
    return upstream/"shipshape"/"src"/"shipshape"/"physics"/"geometry.py"


def test_compatibility_signatures_against_pinned_source_without_import():
    source = _shipshape_geometry_source()
    if not source.exists():
        pytest.skip("Pinned Shipshape reference checkout is not present.")
    tree = ast.parse(source.read_text())
    classes = {n.name:n for n in tree.body if isinstance(n,ast.ClassDef)}
    for protocol, implementation in [
        ("GeometryBackend", ShipshapeCompatibleBackend),
        ("CadReader", ShipshapeCompatibleReader),
    ]:
        methods = [n for n in classes[protocol].body if isinstance(n,ast.FunctionDef)]
        assert methods
        for method in methods:
            expected = [a.arg for a in method.args.args]
            actual = list(inspect.signature(getattr(implementation,method.name)).parameters)
            assert actual == expected, (protocol,method.name,actual,expected)


def test_adapter_does_not_import_shipshape():
    for p in (ROOT/"src").rglob("*.py"):
        tree = ast.parse(p.read_text())
        for n in ast.walk(tree):
            if isinstance(n,ast.Import):
                assert all(a.name.split(".")[0] != "shipshape" for a in n.names)
            elif isinstance(n,ast.ImportFrom) and n.module:
                assert n.module.split(".")[0] != "shipshape"
