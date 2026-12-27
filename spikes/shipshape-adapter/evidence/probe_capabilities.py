"""Record installed rhino3dm capabilities. Run with either spike virtualenv."""
from pathlib import Path
import importlib.metadata
import json
import platform
import re
import rhino3dm as r

ROOT = Path(__file__).resolve().parents[1]
ver = importlib.metadata.version("rhino3dm")

classes = ["File3dm", "NurbsSurface", "Surface", "Brep", "BrepFace", "Mesh", "Intersection", "Curve", "NurbsCurve"]
inventory = {}
for c in classes:
    obj = getattr(r, c, None)
    inventory[c] = sorted(n for n in dir(obj) if not n.startswith("_")) if obj else []

patterns = re.compile(r"boolean|intersect|trim|split|cap|join|mesh|fair|loft|sweep|volume|area|mass", re.I)
matching = {
    c: [n for n in names if patterns.search(n)]
    for c, names in inventory.items()
}

results = {}
def run(name, fn):
    try:
        value = fn()
        results[name] = {"ok": True, "result": value}
    except Exception as e:
        results[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"}

def read_fixture(name):
    f = r.File3dm.Read(str(ROOT/"fixtures"/name))
    if f is None:
        raise RuntimeError("Read returned None")
    return f

for name in ["barge_m.3dm", "barge_mesh.3dm", "parabolic_hull.3dm", "rational_surface.3dm"]:
    def check(name=name):
        f = read_fixture(name)
        objects = []
        for o in f.Objects:
            g = o.Geometry
            item = {"type": type(g).__name__, "valid": bool(g.IsValid)}
            if isinstance(g, r.Brep):
                item.update(faces=len(g.Faces), solid=bool(g.IsSolid),
                            solid_orientation=str(getattr(g, "SolidOrientation", "not exposed")))
                face = g.Faces[0]
                u = (face.Domain(0).T0 + face.Domain(0).T1)/2
                v = (face.Domain(1).T0 + face.Domain(1).T1)/2
                p = face.PointAt(u,v)
                n = face.NormalAt(u,v)
                item.update(point=[p.X,p.Y,p.Z], normal=[n.X,n.Y,n.Z])
            elif isinstance(g, r.Mesh):
                item.update(vertices=len(g.Vertices), faces=len(g.Faces), closed=bool(g.IsClosed))
            elif isinstance(g, r.NurbsSurface):
                p=g.PointAt(.5,.5)
                item.update(rational=bool(g.IsRational), point=[p.X,p.Y,p.Z])
            objects.append(item)
        return {"units": str(f.Settings.ModelUnitSystem), "archive_version": f.ArchiveVersion, "objects": objects}
    run("read_"+name, check)

run("line_plane_intersection", lambda: str(r.Intersection.LinePlane(
    r.Line(r.Point3d(0,0,-1), r.Point3d(0,0,1)), r.Plane(r.Point3d(0,0,0), r.Vector3d(0,0,1)))))

report = {
    "python": platform.python_version(),
    "platform": platform.platform(),
    "rhino3dm": ver,
    "results": results,
    "matching_api_members": matching,
    "intersection_members": inventory["Intersection"],
    "module_members_matching": sorted(n for n in dir(r) if not n.startswith("_") and
        re.search(r"intersect|boolean|mass|volume|area|mesh|fair", n, re.I)),
}
out = ROOT/"evidence"/f"capabilities-rhino3dm-{ver}.json"
out.write_text(json.dumps(report, indent=2, default=str) + chr(10))
print(json.dumps(report, indent=2, default=str))
