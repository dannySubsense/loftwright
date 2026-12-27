"""External FreeCAD Ship benchmark process. Never imported by the core package."""
from __future__ import annotations

import contextlib
import importlib
import io
import json
import math
import os
import sys
import time
import traceback
import types
from pathlib import Path

ROOT = Path("/workspace/batten-phase0/benchmarks")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/"external"/"freecad.ship"))

import numpy as np
import FreeCAD as App
import Part

# Avoid GUI-only workbench package initializers while executing the original,
# unmodified numerical modules.
for name in ["freecad", "freecad.ship", "freecad.ship.shipHydrostatics", "freecad.ship.shipGZ"]:
    p = ROOT/"external"/"freecad.ship"
    for part in name.split("."):
        p = p/part
    m = types.ModuleType(name)
    m.__path__ = [str(p)]
    m.__package__ = name
    sys.modules[name] = m

from freecad.ship.shipHydrostatics import Tools as H
from freecad.ship.shipGZ import Tools as GZ

from runners.common import assemble, dump, prepare, to_canonical, world_plane
from reference.analytic import rotation

MM = 1000.0


class Obj(types.SimpleNamespace):
    def __getitem__(self, key):
        return getattr(self, key)


def obj(d):
    if isinstance(d, dict):
        return Obj(**{k: obj(v) for k, v in d.items()})
    if isinstance(d, list):
        return [obj(v) for v in d]
    return d


def vec(p):
    return App.Vector(float(p[0]), float(p[1]), float(p[2]))


def arr(v):
    return np.array([v.x, v.y, v.z], dtype=float)


def exact_shape(f):
    p = f.hull.parameters
    L, B, D = p.length*MM, p.beam*MM, p.depth*MM
    shape = f.hull.shape
    if shape == "barge":
        return Part.makeBox(L, B, D, App.Vector(-L/2, -B/2, 0))
    if shape == "wedge":
        pts = [(-L/2, -B/2, 0), (L/2, 0, 0), (-L/2, B/2, 0)]
        wire = Part.makePolygon([vec(q) for q in pts+[pts[0]]])
        return Part.Face(wire).extrude(App.Vector(0, 0, D))
    if shape == "vwedge":
        pts = [(-L/2, 0, 0), (-L/2, B/2, D), (-L/2, -B/2, D)]
        wire = Part.makePolygon([vec(q) for q in pts+[pts[0]]])
        return Part.Face(wire).extrude(App.Vector(L, 0, 0))
    if shape == "ellipsoid":
        if L == B == D:
            return Part.makeSphere(L/2, App.Vector(0, 0, D/2))
        # Transforming a whole sphere produces a defective B-spline in FreeCAD
        # 26.3. Transform eight octants separately and fuse them instead.
        s = Part.makeSphere(1000.0)
        m = App.Matrix()
        m.scale(L/2000.0, B/2000.0, D/2000.0)
        parts = []
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    box = Part.makeBox(1000, 1000, 1000, App.Vector(
                        0 if sx > 0 else -1000,
                        0 if sy > 0 else -1000,
                        0 if sz > 0 else -1000))
                    parts.append(s.common(box).transformGeometry(m))
        s = parts[0].multiFuse(parts[1:])
        s.translate(App.Vector(0, 0, D/2))
        return s
    raise ValueError(shape)


def mesh_shape(mesh):
    if len(mesh.faces) == 0:
        raise ValueError("empty mesh")
    faces = []
    for face in mesh.faces:
        pts = [vec(mesh.vertices[int(i)]*MM) for i in face]
        faces.append(Part.Face(Part.makePolygon(pts+[pts[0]])))
    shell = Part.Shell(faces)
    # Sewing is a conversion step only; do not fix missing faces or orientation.
    shell.sewShape(1e-5)
    if shell.isClosed():
        solid = Part.Solid(shell)
        return solid
    return shell


def transform_shape(shape, a, t):
    if np.allclose(a, np.eye(3)) and np.allclose(t, 0):
        return shape
    m = App.Matrix(
        float(a[0, 0]), float(a[0, 1]), float(a[0, 2]), float(t[0]*MM),
        float(a[1, 0]), float(a[1, 1]), float(a[1, 2]), float(t[1]*MM),
        float(a[2, 0]), float(a[2, 1]), float(a[2, 2]), float(t[2]*MM),
        0, 0, 0, 1,
    )
    if np.linalg.det(a) < 0:
        return shape.transformGeometry(m)
    return shape.transformShape(m, True) if hasattr(shape, "transformShape") else shape.copy().transformShape(m)


def placement_offset(shape, roll_deg, trim_fc_deg):
    """World vertical offset: z_placed = n.p - offset(draft)."""
    s = shape.copy()
    s.rotate(App.Vector(0, 0, 0), App.Vector(1, 0, 0), roll_deg)
    return s.BoundBox.ZMin


def freecad_draft(shape, hw, heel, trim):
    base = placement_offset(shape, heel, -trim)
    return hw*MM-math.cos(math.radians(trim))*base


def canonical_draft_from_fc(shape, draft_mm, a, t, heel, trim, f):
    base = placement_offset(shape, heel, -trim)
    hw = (draft_mm+math.cos(math.radians(trim))*base)/MM
    nw = rotation(heel, trim)[2]
    h = hw-float(nw @ t)
    nc = rotation(f.waterplane.heel_deg, f.waterplane.trim_deg)[2]
    return float(h/nc[2])


def evaluate(f, mode):
    mesh, a, t = prepare(f)
    if mode == "brep":
        shape = transform_shape(exact_shape(f), a, t)
    else:
        shape = mesh_shape(mesh)

    nw, hw, heel, trim = world_plane(f, a, t)
    roll_q = App.Units.Quantity(float(heel), App.Units.Angle)
    trim_q = App.Units.Quantity(float(-trim), App.Units.Angle)
    draft_mm = freecad_draft(shape, hw, heel, trim)
    draft_q = App.Units.Quantity(float(draft_mm), App.Units.Length)
    ship = types.SimpleNamespace(
        Shape=shape, Draft=draft_q,
        Length=App.Units.Quantity(float(f.hull.parameters.length*MM), App.Units.Length),
    )
    notes = []
    diagnostics = {
        "input_volume_m3": float(shape.Volume)/MM**3,
        "shape_type": shape.ShapeType,
        "shape_valid": bool(shape.isValid()),
        "shape_closed": bool(shape.isClosed()),
        "solids": len(shape.Solids),
        "freecad_draft_mm": float(draft_mm),
        "freecad_roll_deg": float(heel),
        "freecad_trim_deg": float(-trim),
    }

    if f.calculation == "constant_volume_gz":
        mass = f.loading.target_volume_m3*f.loading.density_kg_m3
        cog = a @ np.asarray(f.loading.cog_m, dtype=float)+t

        class Weight:
            def getMass(self, _):
                return App.Units.Quantity(float(mass), App.Units.Mass)

            def getMoment(self, _):
                return [App.Units.Quantity(float(mass*c*MM), App.Units.Mass*App.Units.Length) for c in cog]

        weight = types.SimpleNamespace(Proxy=Weight())
        if abs(trim) > 1e-12:
            return {"status": "unsupported", "values": {}, "diagnostics": diagnostics,
                    "message": "FreeCAD Ship GZ API supports free trim or zero trim, not a prescribed nonzero fixed trim."}
        if f.loading.density_kg_m3 != 1025.0:
            notes.append("FreeCAD GZ uses fixed seawater density.")
        points = GZ.solve(ship, [weight], [], [roll_q], var_trim=False)
        if not points:
            raise ValueError("FreeCAD Ship GZ returned no solution")
        gz, eq_draft, eq_trim = points[0]
        disp, b, _ = H.displacement(ship, eq_draft, roll_q, eq_trim)
        volume = float((disp/H.DENS).getValueAs("m^3"))
        values = {
            "gz": float(gz.getValueAs("m")),
            "volume": volume,
            "displacement": volume*f.loading.density_kg_m3,
            "equilibrium_draft": canonical_draft_from_fc(shape, float(eq_draft.Value), a, t, heel, trim, f),
        }
        cob = to_canonical(arr(b)/MM, a, t)
        values.update(lcb=float(cob[0]), tcb=float(cob[1]), vcb=float(cob[2]), kb=float(cob[2]))
        sources = {k: "native" for k in values}
        sources["displacement"] = "derived: FreeCAD volume * fixture density"
        sources["kb"] = "derived: body-frame VCB"
        sources["equilibrium_draft"] = "derived: converted FreeCAD placement draft to canonical waterplane"
        diagnostics["gz_iterations_limit"] = GZ.MAX_EQUILIBRIUM_ITERS
        return {"status": "ok", "values": values, "sources": sources, "diagnostics": diagnostics, "notes": notes}

    disp, b, cb = H.displacement(ship, draft_q, roll_q, trim_q)
    volume = float((disp/H.DENS).getValueAs("m^3"))
    if volume == 0:
        raise ValueError("FreeCAD Ship returned zero submerged volume")
    area_q, _, fs = H.floatingArea(ship, draft_q, roll_q, trim_q)
    area = float(area_q.getValueAs("m^2"))
    fc = None
    it = il = None
    if fs is not None and area > 0:
        # Recover the waterplane centroid in the original body coordinates.
        placed, base = H.placeShipShape(shape.copy(), draft_q, roll_q, trim_q)
        rw = rotation(heel, trim)
        # Determine translation from a known point using the same placement.
        # placeShipShape requires a shape; use a small vertex? Apply transform
        # directly to the centroid by reconstructing the forward translation.
        center_placed = arr(fs.CenterOfMass)
        # Forward placement:
        # p1 = Rx p + (0, d sin(roll), -base)
        # p2 = Ry(-trim_fc) p1 + (d sin(trim_fc), 0, -d)
        d = float(draft_mm)
        rx = rotation(heel, 0.0)
        ry = rotation(0.0, trim)
        shift = ry @ np.array([0.0, d*math.sin(math.radians(heel)), -base])
        shift += np.array([d*math.sin(math.radians(-trim)), 0.0, -d])
        fc = rw.T @ (center_placed-shift)/MM

        bmt = H.BMT(ship, fs, draft=draft_q, trim=trim_q)
        bml, _ = H.BML(ship, fs, draft=draft_q, roll=roll_q, trim=trim_q)
        it = float(bmt.getValueAs("m"))*volume
        il = float(bml.getValueAs("m"))*volume

    wet = float(H.wettedArea(shape, draft_q, roll_q, trim_q).getValueAs("m^2"))
    values, sources = assemble(
        f, a, t, volume=volume, displacement=volume*f.loading.density_kg_m3,
        cob_world=arr(b)/MM, area=area, fc_world=fc, it_world=it, il_world=il,
        wet=wet, derived=("i_t", "i_l"),
    )
    sources["displacement"] = (
        "native" if f.loading.density_kg_m3 == 1025.0
        else "derived: FreeCAD volume * fixture density; FreeCAD Ship displacement assumes 1025 kg/m^3"
    )
    return {"status": "ok", "values": values, "sources": sources, "diagnostics": diagnostics, "notes": notes}


def main():
    request = json.loads(Path(os.environ["BATTEN_REQUEST"]).read_text())
    output = Path(os.environ["BATTEN_OUTPUT"])
    results = []
    for item in request["items"]:
        f = obj(item["fixture"])
        mode = item["mode"]
        for attempt in range(item.get("repeats", 1)):
            doc = App.newDocument("bench")
            start = time.perf_counter()
            try:
                res = evaluate(f, mode)
            except Exception as e:
                res = {"status": "rejected", "values": {}, "error_type": type(e).__name__,
                       "error_code": type(e).__name__, "message": str(e),
                       "traceback": traceback.format_exc(limit=5)}
            elapsed = time.perf_counter()-start
            try:
                App.closeDocument(doc.Name)
            except Exception:
                pass
            res.update(fixture_id=f.id, attempt=attempt, runtime_s=elapsed)
            results.append(res)
            print(f"{mode} {f.id} attempt={attempt} {res['status']} {elapsed:.3f}s", flush=True)
            # Save incrementally so a native crash does not lose all results.
            if len(results) % 10 == 0:
                dump(output, {"results": results})
    dump(output, {
        "solver": {
            "name": "FreeCAD Ship",
            "version": ".".join(App.Version()[:3]),
            "freecad_revision": App.Version()[3],
            "freecad_commit": App.Version()[6] if len(App.Version()) > 6 else None,
            "commit": "8ddc63c726779d339680ad9e42cee2be0bd2e1a9",
            "license": "LGPL-2.1-or-later",
            "python": sys.version,
        },
        "results": results,
    })


if os.environ.get("BATTEN_REQUEST"):
    main()
