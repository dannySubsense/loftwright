"""Generate original analytic hull fixtures. No third-party vessel geometry."""
from __future__ import annotations

from pathlib import Path
import json
import math
import uuid

import rhino3dm as r

from .ir import *
from .reader import CANONICAL_FRAME, UNITS_TO_M, xyz


def _attrs(name, role="hull", local=None):
    a = r.ObjectAttributes()
    a.Name = name
    a.ObjectId = uuid.uuid5(uuid.NAMESPACE_URL, "batten-original-fixture/" + name)
    a.SetUserString("batten.role", role)
    if local is not None:
        a.SetUserString("batten.local_to_model", json.dumps(local))
    return a


def _model(units="Meters", frame=CANONICAL_FRAME):
    f = r.File3dm()
    f.Settings.ModelUnitSystem = getattr(r.UnitSystem, units)
    f.Settings.ModelAbsoluteTolerance = 1e-6 / UNITS_TO_M.get(units, 1.0)
    if frame is not None:
        f.Strings.SetString("batten.frame", frame)
    f.Strings.SetString("batten.revision", "fixture-r1")
    f.Strings.SetString("batten.provenance", "Original Batten analytic fixture")
    return f


def _mapping(units, frame):
    """Canonical metres to source coordinates."""
    scale = 1.0 / UNITS_TO_M.get(units, 1.0)
    if frame == "x_starboard_y_forward_z_up":
        return lambda p: (-p[1]*scale, p[0]*scale, p[2]*scale)
    return lambda p: tuple(x*scale for x in p)


def _write(f, path, version=8):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not f.Write(str(path), version):
        raise GeometryError("file_write_error", str(path))
    return path


def nurbs(grid, order_u, order_v, weights=None):
    nu, nv = len(grid), len(grid[0])
    if nu != order_u or nv != order_v:
        raise ValueError("Fixture helper creates single-span Bezier patches only.")
    rational = weights is not None
    s = r.NurbsSurface.Create(3, rational, order_u, order_v, nu, nv)
    for i in range(nu):
        for j in range(nv):
            if rational:
                s.Points.SetPoint(i, j, r.Point3d(*grid[i][j]), weights[i][j])
            else:
                s.Points.SetPoint(i, j, r.Point3d(*grid[i][j]))
    for i in range(s.KnotsU.Count):
        s.KnotsU[i] = 0.0 if i < order_u-1 else 1.0
    for i in range(s.KnotsV.Count):
        s.KnotsV[i] = 0.0 if i < order_v-1 else 1.0
    if not s.IsValid:
        raise GeometryError("invalid_geometry", "Generated NURBS fixture is invalid.")
    return s


def write_barge(path, *, length=10.0, beam=3.0, depth=2.0, units="Meters",
                frame=CANONICAL_FRAME, local_offset=None, inverted=False,
                representation="brep", version=8):
    if not all(math.isfinite(x) and x > 0 for x in (length, beam, depth)):
        raise ValueError("Barge dimensions must be positive and finite.")
    f = _model(units, frame)
    mapping = _mapping(units, frame)
    corners = [mapping((x, y, z)) for x in (0., length) for y in (-beam/2, beam/2) for z in (0., depth)]
    lo = tuple(min(p[k] for p in corners) for k in range(3))
    hi = tuple(max(p[k] for p in corners) for k in range(3))

    if representation == "brep":
        geo = r.Brep.CreateFromBox(r.BoundingBox(r.Point3d(*lo), r.Point3d(*hi)))
    elif representation == "mesh":
        geo = barge_mesh(length, beam, depth, mapping)
    else:
        raise ValueError(representation)
    if inverted:
        if representation == "brep":
            geo.Flip()
        else:
            geo.Flip(True, True, True)

    local = None
    if local_offset is not None:
        local = translation(mapping(local_offset))
    attrs = _attrs("Original barge", local=local)
    if representation == "brep":
        f.Objects.AddBrep(geo, attrs)
    else:
        f.Objects.AddMesh(geo, attrs)
    f.Objects.AddPoint(r.Point3d(0, 0, 0), _attrs("Reference point", role="reference"))
    return _write(f, path, version)


def barge_mesh(length=10., beam=3., depth=2., mapping=lambda p: p, omit_face=None):
    m = r.Mesh()
    m.Vertices.UseDoublePrecisionVertices = True
    for x, y, z in [
        (0, -beam/2, 0), (length, -beam/2, 0), (length, beam/2, 0), (0, beam/2, 0),
        (0, -beam/2, depth), (length, -beam/2, depth), (length, beam/2, depth), (0, beam/2, depth),
    ]:
        m.Vertices.Add(r.Point3d(*mapping((x, y, z))))
    faces = [(0,3,2,1), (4,5,6,7), (0,1,5,4), (1,2,6,5), (2,3,7,6), (3,0,4,7)]
    for i, face in enumerate(faces):
        if i != omit_face:
            m.Faces.AddFace(*face)
    return m


def write_open_barge(path):
    f = _model()
    f.Objects.AddMesh(barge_mesh(omit_face=1), _attrs("Open barge"))
    return _write(f, path)


def parabolic_surfaces(length=12.0, beam=4.0, depth=2.0, taper=0.5):
    """Tapered hull with parabolic transverse sections.

    s(x) = 1 - taper*x/L
    z = depth * (y / (s(x)*beam/2))**2, within the hull.
    """
    b = beam / 2
    ends = (0.0, length)
    scales = (1.0, 1.0-taper)

    def bottom(i):
        w = b * scales[i]
        return [(ends[i], -w, depth), (ends[i], 0., -depth), (ends[i], w, depth)]

    def top(i):
        w = b * scales[i]
        return [(ends[i], -w, depth), (ends[i], 0., depth), (ends[i], w, depth)]

    # Each patch: (grid, order_u, order_v, desired outward normal at midpoint)
    patches = [
        ([bottom(0), bottom(1)], 2, 3, (0., 0., -1.)),
        ([top(0), top(1)], 2, 3, (0., 0., 1.)),
        ([bottom(0), top(0)], 2, 3, (-1., 0., 0.)),
        ([bottom(1), top(1)], 2, 3, (1., 0., 0.)),
    ]
    result = []
    for grid, ou, ov, desired in patches:
        s = nurbs(grid, ou, ov)
        br = s.ToBrep()
        n = xyz(br.Faces[0].NormalAt(.5, .5))
        if dot(n, desired) < 0:
            br.Flip()
        result.append(br)
    return result


def write_parabolic_hull(path, *, units="Meters", frame=CANONICAL_FRAME, omit_deck=False):
    f = _model(units, frame)
    mapping = _mapping(units, frame)
    combined = None
    patches = parabolic_surfaces()
    if omit_deck:
        patches = [p for i, p in enumerate(patches) if i != 1]
    for br in patches:
        # Convert control data directly to avoid relying on native transform orientation.
        face = br.Faces[0]
        n = face.ToNurbsSurface()
        grid = [[mapping(xyz(n.Points.GetPoint(i, j)[1])) for j in range(n.Points.CountV)]
                for i in range(n.Points.CountU)]
        converted = nurbs(grid, n.OrderU, n.OrderV).ToBrep()
        converted.Faces[0].OrientationIsReversed = face.OrientationIsReversed
        if combined is None:
            combined = converted
        else:
            combined.Append(converted)
    f.Objects.AddBrep(combined, _attrs("Original parabolic hull"))
    return _write(f, path)


def write_rational_surface(path):
    """Quarter-cylinder radius 2 m, length 5 m."""
    f = _model()
    w = math.sqrt(0.5)
    grid = [
        [(0., 2., 0.), (0., 2., 2.), (0., 0., 2.)],
        [(5., 2., 0.), (5., 2., 2.), (5., 0., 2.)],
    ]
    s = nurbs(grid, 2, 3, [[1., w, 1.], [1., w, 1.]])
    f.Objects.AddSurface(s, _attrs("Rational quarter cylinder"))
    return _write(f, path)


def generate_all(directory):
    d = Path(directory)
    return {
        "barge_m": write_barge(d/"barge_m.3dm"),
        "barge_mm_shipshape": write_barge(d/"barge_mm_shipshape.3dm", units="Millimeters",
                                         frame="x_starboard_y_forward_z_up"),
        "barge_mesh": write_barge(d/"barge_mesh.3dm", representation="mesh"),
        "parabolic_hull": write_parabolic_hull(d/"parabolic_hull.3dm"),
        "open_barge": write_open_barge(d/"open_barge.3dm"),
        "rational_surface": write_rational_surface(d/"rational_surface.3dm"),
    }


if __name__ == "__main__":
    for key, value in generate_all(Path(__file__).resolve().parents[2]/"fixtures").items():
        print(key, value)
