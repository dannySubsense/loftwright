"""Headless .3dm reader and canonical geometry backend using rhino3dm 9."""
from __future__ import annotations

from dataclasses import dataclass, replace
from importlib.metadata import version
from pathlib import Path
import hashlib
import json
import math

import rhino3dm as r

from .ir import *
from .meshops import Welder, analyze, clip_closed, integrate, require_solid, slice_mesh

UNITS_TO_M = {
    "Millimeters": 0.001,
    "Centimeters": 0.01,
    "Meters": 1.0,
    "Inches": 0.0254,
    "Feet": 0.3048,
}
CANONICAL_FRAME = "x_forward_y_port_z_up"


def xyz(p) -> Vec3:
    return (float(p.X), float(p.Y), float(p.Z))


def extract_patch(surface, face=None) -> NurbsPatch:
    n = surface.ToNurbsSurface()
    if n is None or not n.IsValid:
        raise GeometryError("invalid_geometry", "Surface could not be converted to a valid NURBS surface.")
    domain_source = face if face is not None else surface
    du, dv = domain_source.Domain(0), domain_source.Domain(1)
    ndu, ndv = n.Domain(0), n.Domain(1)
    domains = ((du.T0, du.T1), (dv.T0, dv.T1))
    if any(abs(a-b) > 1e-10 * max(1.0, abs(a), abs(b))
           for a, b in zip(domains[0] + domains[1], (ndu.T0, ndu.T1, ndv.T0, ndv.T1))):
        raise GeometryError("unsupported_parameterization", "NURBS conversion changed the surface parameter domain.")

    pts, weights = [], []
    for i in range(n.Points.CountU):
        row, wr = [], []
        for j in range(n.Points.CountV):
            ok, p = n.Points.GetPoint(i, j)
            if not ok:
                raise GeometryError("invalid_geometry", "Could not read NURBS control point.")
            w = float(n.Points.GetWeight(i, j)) if n.IsRational else 1.0
            if not math.isfinite(w) or w <= 0:
                raise GeometryError("unsupported_geometry", "Only positive finite NURBS weights are supported.")
            row.append(finite_vec(xyz(p)))
            wr.append(w)
        pts.append(tuple(row))
        weights.append(tuple(wr))

    reversed_ = False
    trimmed = False
    if face is not None:
        reversed_ = bool(face.OrientationIsReversed)
        loops = list(face.Loops)
        trimmed = len(loops) != 1 or not all(loop.IsSurfaceBoundary for loop in loops)

    return NurbsPatch(
        int(n.OrderU), int(n.OrderV), tuple(pts), tuple(weights),
        tuple(float(n.KnotsU[i]) for i in range(n.KnotsU.Count)),
        tuple(float(n.KnotsV[i]) for i in range(n.KnotsV.Count)),
        domains[0], domains[1], reversed_, trimmed,
    )


def rebuild(p: NurbsPatch):
    rational = any(w != 1.0 for row in p.weights for w in row)
    n = r.NurbsSurface.Create(
        3, rational, p.order_u, p.order_v,
        len(p.control_points), len(p.control_points[0]),
    )
    for i, row in enumerate(p.control_points):
        for j, pt in enumerate(row):
            if rational:
                n.Points.SetPoint(i, j, r.Point3d(*pt), p.weights[i][j])
            else:
                n.Points.SetPoint(i, j, r.Point3d(*pt))
    for i, k in enumerate(p.knots_u):
        n.KnotsU[i] = k
    for i, k in enumerate(p.knots_v):
        n.KnotsV[i] = k
    if not n.IsValid:
        raise GeometryError("invalid_geometry", "Canonical NURBS patch is invalid.")
    return n


class MeshBuilder:
    def __init__(self, tolerance):
        self.weld = Welder(tolerance)
        self.triangles = []
        self.faces = []
        self.removed = 0

    def triangle(self, a, b, c, face=-1):
        t = (self.weld.index(a), self.weld.index(b), self.weld.index(c))
        if len(set(t)) < 3:
            self.removed += 1
            return
        p, q, s = (self.weld.vertices[i] for i in t)
        if norm(cross(sub(q, p), sub(s, p))) <= 1e-14:
            self.removed += 1
            return
        self.triangles.append(t)
        self.faces.append(face)

    def build(self):
        return TriangleMesh(tuple(self.weld.vertices), tuple(self.triangles), tuple(self.faces))


def add_rhino_mesh(builder: MeshBuilder, mesh, matrix: Matrix, face=-1):
    _, det = validate_matrix(matrix)
    vertices = [apply_point(matrix, xyz(mesh.Vertices.Point3dAt(i))) for i in range(mesh.Vertices.Count)]
    for k in range(mesh.Faces.Count):
        f = mesh.Faces[k]
        ids = [f.A, f.B, f.C] if not f.IsQuad else [f.A, f.B, f.C, f.D]
        local = [(ids[0], ids[1], ids[2])]
        if len(ids) == 4:
            local.append((ids[0], ids[2], ids[3]))
        for a, b, c in local:
            if det < 0:
                b, c = c, b
            builder.triangle(vertices[a], vertices[b], vertices[c], face)


def sample_parameters(surface, direction, subdivisions):
    spans = list(surface.GetSpanVector(direction) or [])
    d = surface.Domain(direction)
    if len(spans) < 2:
        spans = [d.T0, d.T1]
    spans = sorted(set([d.T0, d.T1] + [s for s in spans if d.T0 < s < d.T1]))
    values = []
    for a, b in zip(spans, spans[1:]):
        values.extend(a + (b-a) * i / subdivisions for i in range(subdivisions))
    values.append(spans[-1])
    return values


def add_patch(builder, patch, subdivisions, face):
    s = rebuild(patch)
    us = sample_parameters(s, 0, subdivisions)
    vs = sample_parameters(s, 1, subdivisions)
    grid = [[xyz(s.PointAt(u, v)) for v in vs] for u in us]
    for i in range(len(us)-1):
        for j in range(len(vs)-1):
            a, b = grid[i][j], grid[i+1][j]
            c, d = grid[i+1][j+1], grid[i][j+1]
            for t in ((a, b, c), (a, c, d)):
                if patch.reversed:
                    t = (t[0], t[2], t[1])
                builder.triangle(*t, face=face)


def transform_patch(p: NurbsPatch, m: Matrix) -> NurbsPatch:
    _, det = validate_matrix(m)
    # A reflection reverses the cross product of transformed partial derivatives.
    return replace(
        p,
        control_points=tuple(tuple(apply_point(m, x) for x in row) for row in p.control_points),
        reversed=(not p.reversed) if det < 0 else p.reversed,
    )


@dataclass(frozen=True)
class SkippedObject:
    object_id: str
    name: str
    source_type: str
    reason: str


class RhinoDocument:
    def __init__(self, artifacts, skipped):
        self._artifacts = tuple(artifacts)
        self._skipped = tuple(skipped)
        self._closed = False

    def _check(self):
        if self._closed:
            raise GeometryError("document_closed", "Document is closed.")

    def artifacts(self):
        self._check()
        return self._artifacts

    def skipped(self):
        self._check()
        return self._skipped

    def close(self):
        self._artifacts = ()
        self._skipped = ()
        self._closed = True

    def __enter__(self):
        self._check()
        return self

    def __exit__(self, *args):
        self.close()


class Rhino3dmReader:
    """Read selected hull objects into immutable canonical artifacts.

    By default only objects tagged batten.role=hull are imported. Pass
    include_untagged=True to import all supported geometry. Unsupported selected
    objects fail closed; unsupported unselected objects are reported as skipped.
    """

    def __init__(self, *, frame: str | None = None, subdivisions: int = 8,
                 weld_tolerance_m: float = 1e-7, include_untagged: bool = False):
        if not isinstance(subdivisions, int) or isinstance(subdivisions, bool) or not 1 <= subdivisions <= 128:
            raise GeometryError("invalid_input", "subdivisions must be an integer from 1 to 128.")
        if not math.isfinite(weld_tolerance_m) or weld_tolerance_m <= 0:
            raise GeometryError("invalid_tolerance", "Welding tolerance must be positive and finite.")
        self.frame = frame
        self.subdivisions = subdivisions
        self.weld_tolerance_m = weld_tolerance_m
        self.include_untagged = include_untagged

    def open(self, path: str) -> RhinoDocument:
        p = Path(path)
        if p.suffix.lower() != ".3dm":
            raise GeometryError("unsupported_format", f"Expected a .3dm file: {p}")
        try:
            data = p.read_bytes()
        except FileNotFoundError as e:
            raise GeometryError("file_not_found", str(p)) from e
        except OSError as e:
            raise GeometryError("file_read_error", f"{p}: {e}") from e
        try:
            model = r.File3dm.FromByteArray(data)
        except Exception as e:
            raise GeometryError("invalid_file", f"Could not read {p}: {e}") from e
        if model is None:
            raise GeometryError("invalid_file", f"Could not read {p}.")

        unit_name = model.Settings.ModelUnitSystem.name
        if unit_name not in UNITS_TO_M:
            raise GeometryError("unsupported_units", f"Model units are missing or unsupported: {unit_name}.")
        scale = UNITS_TO_M[unit_name]
        stored_frame = model.Strings.GetValue("batten.frame") or None
        if self.frame and stored_frame and self.frame != stored_frame:
            raise GeometryError("frame_conflict", "Caller-supplied frame conflicts with the frame stored in the file.")
        frame = stored_frame or self.frame
        if not frame:
            raise GeometryError("unknown_frame", "File has no coordinate-frame metadata; supply an explicit frame.")
        to_canonical = frame_matrix(frame, scale)

        source_tol = float(model.Settings.ModelAbsoluteTolerance) * scale
        if not math.isfinite(source_tol) or source_tol <= 0:
            raise GeometryError("invalid_tolerance", "Model absolute tolerance is invalid.")
        revision = model.Strings.GetValue("batten.revision") or "unspecified"
        digest = hashlib.sha256(data).hexdigest()

        artifacts, skipped = [], []
        for obj in model.Objects:
            attrs, geo = obj.Attributes, obj.Geometry
            oid = str(attrs.ObjectId)
            name = attrs.Name or ""
            role = attrs.GetUserString("batten.role") or ""
            kind = type(geo).__name__
            selected = role == "hull" or (self.include_untagged and not role)
            if not selected:
                skipped.append(SkippedObject(oid, name, kind, "not selected as hull"))
                continue
            if geo is None or not geo.IsValid:
                raise GeometryError("invalid_geometry", f"Object {oid} ({name}) is invalid.")
            if not isinstance(geo, (r.Brep, r.Surface, r.Mesh)):
                raise GeometryError("unsupported_geometry", f"Object {oid} ({name}) has unsupported type {kind}.")

            local = IDENTITY
            raw_local = attrs.GetUserString("batten.local_to_model")
            if raw_local:
                try:
                    local, _ = validate_matrix(json.loads(raw_local))
                except (ValueError, TypeError) as e:
                    raise GeometryError("invalid_transform", f"Object {oid} has invalid local transform metadata.") from e
            matrix, det = validate_matrix(matmul(to_canonical, local))

            builder = MeshBuilder(self.weld_tolerance_m)
            patches = []
            methods = set()
            source_solid = None

            if isinstance(geo, r.Mesh):
                add_rhino_mesh(builder, geo, matrix)
                methods.add("stored_mesh")
            else:
                if isinstance(geo, r.Brep):
                    brep = geo
                elif isinstance(geo, r.Extrusion):
                    brep = geo.ToBrep(True)
                else:
                    brep = geo.ToBrep()
                if brep is None:
                    raise GeometryError("invalid_geometry", f"Object {oid} could not be converted to Brep.")
                source_solid = bool(brep.IsSolid)
                for fi in range(brep.Faces.Count):
                    face = brep.Faces[fi]
                    patch = transform_patch(extract_patch(face.UnderlyingSurface(), face), matrix)
                    patches.append(patch)
                    if patch.trimmed:
                        cached = face.GetMesh(r.MeshType.Analysis)
                        method = "cached_analysis_mesh"
                        if cached is None or cached.Faces.Count == 0:
                            cached = face.GetMesh(r.MeshType.Render)
                            method = "cached_render_mesh"
                        if cached is None or cached.Faces.Count == 0:
                            raise GeometryError(
                                "requires_rhino",
                                f"Object {oid} face {fi} is trimmed and has no cached mesh; tessellate it with RhinoCommon.",
                            )
                        add_rhino_mesh(builder, cached, matrix, fi)
                        methods.add(method)
                    else:
                        add_patch(builder, patch, self.subdivisions, fi)
                        methods.add("nurbs_span_sampling")

            mesh = builder.build()
            if not mesh.triangles:
                raise GeometryError("empty_geometry", f"Object {oid} produced no triangles.")
            # Collapsed triangles at singular surface boundaries are discarded
            # during construction; topology describes the resulting mesh.
            topology = analyze(mesh)

            prov = Provenance(
                str(p.resolve()), digest, oid, kind, unit_name, frame, revision,
                "+".join(sorted(methods)), self.subdivisions, self.weld_tolerance_m,
                source_tol, f"rhino3dm=={version('rhino3dm')}",
            )
            artifacts.append(GeometryArtifact(oid, name, role or "unspecified", tuple(patches),
                                              mesh, topology, prov, source_solid))
        return RhinoDocument(artifacts, skipped)


class CanonicalBackend:
    CAPABILITIES = frozenset({
        "bounds", "evaluate_surface", "affine_transform", "mesh_section",
        "mesh_volume", "mesh_halfspace_clip",
    })

    def capabilities(self):
        return self.CAPABILITIES

    def require(self, capability: str):
        if capability not in self.CAPABILITIES:
            raise GeometryError("unsupported_capability", f"{capability} is not available in the headless adapter.")

    def bounds(self, g):
        # Bounds of the derived mesh; exact curved-surface bounds may extend beyond them.
        vs = g.mesh.vertices
        return (tuple(min(p[k] for p in vs) for k in range(3)),
                tuple(max(p[k] for p in vs) for k in range(3)))

    def evaluate(self, g, face, u, v):
        if not isinstance(face, int) or not 0 <= face < len(g.patches):
            raise GeometryError("no_surface", f"No NURBS face {face}.")
        p = g.patches[face]
        if p.trimmed:
            raise GeometryError("requires_rhino", "Evaluation on trimmed faces requires trim classification.")
        if not (math.isfinite(u) and math.isfinite(v)
                and p.domain_u[0] <= u <= p.domain_u[1]
                and p.domain_v[0] <= v <= p.domain_v[1]):
            raise GeometryError("out_of_domain", "Surface parameters are outside the face domain.")
        s = rebuild(p)
        ok, point, deriv = s.Evaluate(u, v, 1)
        if not ok:
            raise GeometryError("evaluation_failed", "NURBS evaluation failed.")
        n = cross(xyz(deriv[0]), xyz(deriv[1]))
        if norm(n) <= 1e-12:
            raise GeometryError("singular_normal", "Surface normal is undefined at this parameter.")
        n = unit(n)
        if p.reversed:
            n = mul(n, -1)
        return SurfaceSample(xyz(point), n)

    def transform(self, g, matrix):
        m, det = validate_matrix(matrix)
        vertices = tuple(apply_point(m, p) for p in g.mesh.vertices)
        triangles = tuple((a, c, b) if det < 0 else (a, b, c) for a, b, c in g.mesh.triangles)
        mesh = TriangleMesh(vertices, triangles, g.mesh.triangle_faces)
        return replace(g, patches=tuple(transform_patch(p, m) for p in g.patches),
                       mesh=mesh, topology=analyze(mesh))

    def section(self, g, plane):
        return slice_mesh(g.mesh, plane, closed=g.topology.valid_solid)

    def mass_properties(self, g):
        require_solid(g.topology)
        return integrate(g.mesh)

    def submerged(self, g, waterplane):
        return clip_closed(g.mesh, g.topology, waterplane)
