"""Deterministic mesh generation, file I/O and validation."""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

import numpy as np

from .analytic import polyhedron


@dataclass
class Mesh:
    vertices: np.ndarray
    faces: np.ndarray

    def __post_init__(self):
        self.vertices = np.asarray(self.vertices, dtype=float).reshape(-1, 3)
        self.faces = np.asarray(self.faces, dtype=np.int64).reshape(-1, 3)

    def copy(self):
        return Mesh(self.vertices.copy(), self.faces.copy())

    def to_trimesh(self):
        import trimesh
        return trimesh.Trimesh(vertices=self.vertices.copy(), faces=self.faces.copy(), process=False)

    def digest(self):
        payload = {
            "vertices": self.vertices.tolist(),
            "faces": self.faces.tolist(),
        }
        return hashlib.sha256(json.dumps(payload, separators=(",", ":"), allow_nan=True).encode()).hexdigest()


class MeshBuilder:
    def __init__(self):
        self.vertices = []
        self.index = {}
        self.faces = []

    def add(self, p):
        p = np.asarray(p, dtype=float)
        key = tuple(float(round(x, 12)) + 0.0 for x in p)
        if key not in self.index:
            self.index[key] = len(self.vertices)
            self.vertices.append(p.copy())
        return self.index[key]

    def tri(self, a, b, c):
        self.faces.append([self.add(a), self.add(b), self.add(c)])

    def mesh(self):
        return Mesh(np.array(self.vertices), np.array(self.faces))


def _subdivide_face(builder, face, n):
    f = [np.asarray(p, dtype=float) for p in face]
    if len(f) == 4:
        a, b, c, d = f
        def pt(i, j):
            u, v = i/n, j/n
            return (1-u)*(1-v)*a + u*(1-v)*b + u*v*c + (1-u)*v*d
        for i in range(n):
            for j in range(n):
                p00, p10, p11, p01 = pt(i, j), pt(i+1, j), pt(i+1, j+1), pt(i, j+1)
                builder.tri(p00, p10, p11)
                builder.tri(p00, p11, p01)
    elif len(f) == 3:
        a, b, c = f
        def pt(i, j):
            return a+(b-a)*(i/n)+(c-a)*(j/n)
        for i in range(n):
            for j in range(n-i):
                builder.tri(pt(i, j), pt(i+1, j), pt(i, j+1))
                if i+j <= n-2:
                    builder.tri(pt(i+1, j), pt(i+1, j+1), pt(i, j+1))
    else:
        raise ValueError("unsupported face")


def generate(shape: str, dims: dict, refinement: int = 1) -> Mesh:
    """Generate an outward-oriented closed mesh.

    For polyhedra, refinement is the number of divisions per edge.
    For ellipsoids, refinement is the number of icosahedral subdivisions + 1.
    """
    if refinement < 1:
        raise ValueError("refinement must be >= 1")
    if shape != "ellipsoid":
        b = MeshBuilder()
        for f in polyhedron(shape, dims):
            _subdivide_face(b, f, refinement)
        return b.mesh()

    t = (1+math_sqrt5())/2
    verts = [
        (-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0),
        (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
        (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1),
    ]
    v = [np.asarray(p, dtype=float)/np.linalg.norm(p) for p in verts]
    faces = [
        (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
        (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
        (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
        (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1),
    ]
    for _ in range(refinement-1):
        cache = {}
        def mid(i, j):
            key = (min(i, j), max(i, j))
            if key not in cache:
                p = v[i]+v[j]
                v.append(p/np.linalg.norm(p))
                cache[key] = len(v)-1
            return cache[key]
        new = []
        for a, b, c in faces:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            new.extend([(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)])
        faces = new
    arr = np.array(v)
    axes = np.array([dims["length"]/2, dims["beam"]/2, dims["depth"]/2])
    arr = arr*axes+np.array([0.0, 0.0, axes[2]])
    return Mesh(arr, np.array(faces, dtype=np.int64))


def math_sqrt5():
    return 5.0**0.5


def combine(a: Mesh, b: Mesh) -> Mesh:
    return Mesh(np.vstack([a.vertices, b.vertices]), np.vstack([a.faces, b.faces+len(a.vertices)]))


def write_obj(mesh: Mesh, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Batten original analytic benchmark mesh"]
    lines += ["v " + " ".join(format(float(x), ".17g") for x in p) for p in mesh.vertices]
    lines += [f"f {a+1} {b+1} {c+1}" for a, b, c in mesh.faces]
    path.write_text("\n".join(lines)+"\n")


def read_obj(path) -> Mesh:
    v, f = [], []
    for line in Path(path).read_text().splitlines():
        s = line.split()
        if not s:
            continue
        if s[0] == "v":
            v.append([float(x) for x in s[1:4]])
        elif s[0] == "f":
            if len(s) != 4:
                raise ValueError("only triangular OBJ faces are supported")
            f.append([int(x.split("/")[0])-1 for x in s[1:]])
    return Mesh(np.array(v, dtype=float).reshape(-1, 3), np.array(f, dtype=np.int64).reshape(-1, 3))


def write_stl(mesh: Mesh, path):
    """ASCII STL, preserving coordinates as decimal text."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["solid batten"]
    for face in mesh.faces:
        p = mesh.vertices[face]
        n = np.cross(p[1]-p[0], p[2]-p[0])
        ln = np.linalg.norm(n)
        if ln > 0:
            n = n/ln
        lines.append("  facet normal " + " ".join(format(float(x), ".17g") for x in n))
        lines.append("    outer loop")
        for q in p:
            lines.append("      vertex " + " ".join(format(float(x), ".17g") for x in q))
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append("endsolid batten")
    path.write_text("\n".join(lines)+"\n")


def read_stl(path) -> Mesh:
    """Read ASCII STL and weld exactly coincident vertices."""
    verts, faces, index = [], [], {}
    tri = []
    for line in Path(path).read_text().splitlines():
        s = line.split()
        if s and s[0] == "vertex":
            p = tuple(float(x) for x in s[1:4])
            key = tuple(0.0 if x == 0 else x for x in p)
            if key not in index:
                index[key] = len(verts)
                verts.append(p)
            tri.append(index[key])
            if len(tri) == 3:
                faces.append(tri)
                tri = []
    return Mesh(np.array(verts, dtype=float).reshape(-1, 3), np.array(faces, dtype=np.int64).reshape(-1, 3))


def save_mesh(mesh: Mesh, base: Path, root: Path, stl=True):
    base = Path(base)
    obj = base.with_suffix(".obj")
    write_obj(mesh, obj)
    artifacts = {"obj": {"path": str(obj.relative_to(root)), "sha256": file_hash(obj)}}
    if stl:
        p = base.with_suffix(".stl")
        write_stl(mesh, p)
        artifacts["stl"] = {"path": str(p.relative_to(root)), "sha256": file_hash(p)}
    return artifacts


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class GeometryError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


def _orient2(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])


def _clip2(subject, clip):
    """Intersect two convex 2D polygons."""
    out = [np.asarray(p, dtype=float) for p in subject]
    area = sum(_orient2(np.zeros(2), clip[i], clip[(i+1) % len(clip)]) for i in range(len(clip)))
    if area < 0:
        clip = list(reversed(clip))
    for i in range(len(clip)):
        a, b = clip[i], clip[(i+1) % len(clip)]
        inp, out = out, []
        if not inp:
            break
        for j, p in enumerate(inp):
            q = inp[(j+1) % len(inp)]
            dp, dq = _orient2(a, b, p), _orient2(a, b, q)
            if dp >= -1e-12:
                out.append(p)
            if (dp > 1e-12 and dq < -1e-12) or (dp < -1e-12 and dq > 1e-12):
                out.append(p+(q-p)*(dp/(dp-dq)))
    return out


def _coplanar_overlap(t1, t2, normal, tol):
    axis = int(np.argmax(np.abs(normal)))
    keep = [i for i in range(3) if i != axis]
    a = [p[keep] for p in t1]
    b = [p[keep] for p in t2]
    poly = _clip2(a, b)
    if len(poly) < 3:
        return False
    area = abs(sum(_orient2(np.zeros(2), poly[i], poly[(i+1) % len(poly)]) for i in range(len(poly))))/2
    return area > tol


def _segment_triangle(p, q, tri, normal, tol):
    """Intersection point of segment and triangle, or None."""
    dp = float(np.dot(p-tri[0], normal))
    dq = float(np.dot(q-tri[0], normal))
    if (dp > tol and dq > tol) or (dp < -tol and dq < -tol):
        return None
    if abs(dp-dq) <= tol:
        return None
    s = dp/(dp-dq)
    if s < -1e-10 or s > 1+1e-10:
        return None
    x = p+s*(q-p)
    # Barycentric test
    v0, v1, v2 = tri[1]-tri[0], tri[2]-tri[0], x-tri[0]
    d00, d01, d11 = v0 @ v0, v0 @ v1, v1 @ v1
    d20, d21 = v2 @ v0, v2 @ v1
    den = d00*d11-d01*d01
    if den == 0:
        return None
    bv = (d11*d20-d01*d21)/den
    bw = (d00*d21-d01*d20)/den
    bu = 1-bv-bw
    if min(bu, bv, bw) >= -1e-9:
        return x
    return None


def triangles_intersect(t1, t2, shared=(), tol=1e-9):
    n1 = np.cross(t1[1]-t1[0], t1[2]-t1[0])
    n2 = np.cross(t2[1]-t2[0], t2[2]-t2[0])
    n1 /= np.linalg.norm(n1)
    n2 /= np.linalg.norm(n2)
    d12 = (t2-t1[0]) @ n1
    d21 = (t1-t2[0]) @ n2
    if np.all(d12 > tol) or np.all(d12 < -tol) or np.all(d21 > tol) or np.all(d21 < -tol):
        return False
    if np.all(np.abs(d12) <= tol):
        return _coplanar_overlap(t1, t2, n1, tol*tol)

    points = []
    for i in range(3):
        x = _segment_triangle(t1[i], t1[(i+1) % 3], t2, n2, tol)
        if x is not None:
            points.append(x)
        y = _segment_triangle(t2[i], t2[(i+1) % 3], t1, n1, tol)
        if y is not None:
            points.append(y)
    if not points:
        return False
    if not len(shared):
        return True

    # Adjacent triangles may only meet on their shared vertex or edge.
    sh = np.asarray(shared, dtype=float)
    for p in points:
        if len(sh) == 1:
            dist = np.linalg.norm(p-sh[0])
        else:
            e = sh[1]-sh[0]
            u = np.clip(np.dot(p-sh[0], e)/np.dot(e, e), 0, 1)
            dist = np.linalg.norm(p-(sh[0]+u*e))
        if dist > 100*tol:
            return True
    return False


def find_self_intersection(mesh: Mesh):
    v = mesh.vertices
    lo_all, hi_all = v.min(axis=0), v.max(axis=0)
    scale = max(float(np.max(hi_all-lo_all)), 1e-30)
    vn = (v-lo_all)/scale
    tri = vn[mesh.faces]
    lo, hi = tri.min(axis=1), tri.max(axis=1)
    order = np.argsort(lo[:, 0], kind="stable")
    tol = 1e-9
    for oi, i in enumerate(order):
        for oj in range(oi+1, len(order)):
            j = order[oj]
            if lo[j, 0] > hi[i, 0]+tol:
                break
            if np.any(lo[j] > hi[i]+tol) or np.any(lo[i] > hi[j]+tol):
                continue
            fi, fj = mesh.faces[i], mesh.faces[j]
            common = [int(k) for k in fi if k in fj]
            if triangles_intersect(tri[i], tri[j], vn[common], tol):
                return int(min(i, j)), int(max(i, j))
    return None


def validate(mesh: Mesh, check_intersections=True):
    """Reject invalid single-hull meshes. Never repair geometry silently."""
    v, f = mesh.vertices, mesh.faces
    if len(v) == 0 or len(f) == 0:
        raise GeometryError("EMPTY", "mesh has no vertices or faces")
    if not np.all(np.isfinite(v)):
        raise GeometryError("NONFINITE", "mesh contains non-finite coordinates")
    if np.any(f < 0) or np.any(f >= len(v)):
        raise GeometryError("INDEX", "face index outside vertex array")

    scale = float(np.max(v.max(axis=0)-v.min(axis=0)))
    if scale <= 0:
        raise GeometryError("DEGENERATE", "mesh has zero extent")
    tri = v[f]
    areas2 = np.linalg.norm(np.cross(tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0]), axis=1)
    bad = np.flatnonzero(areas2 <= 1e-12*scale*scale)
    if len(bad):
        raise GeometryError("DEGENERATE", f"{len(bad)} zero-area triangle(s); first face {int(bad[0])}")

    edges = defaultdict(list)
    for k, face in enumerate(f):
        for i in range(3):
            a, b = int(face[i]), int(face[(i+1) % 3])
            edges[(min(a, b), max(a, b))].append((k, a, b))
    boundary = [e for e, uses in edges.items() if len(uses) == 1]
    nonmanifold = [e for e, uses in edges.items() if len(uses) > 2]
    if boundary:
        raise GeometryError("OPEN", f"{len(boundary)} boundary edge(s); mesh is not watertight")
    if nonmanifold:
        raise GeometryError("NONMANIFOLD", f"{len(nonmanifold)} edge(s) shared by more than two faces")
    inconsistent = [e for e, uses in edges.items() if uses[0][1:] == uses[1][1:]]
    if inconsistent:
        raise GeometryError("INCONSISTENT_ORIENTATION", f"{len(inconsistent)} edge(s) with inconsistent winding")

    adj = [[] for _ in range(len(f))]
    for uses in edges.values():
        i, j = uses[0][0], uses[1][0]
        adj[i].append(j)
        adj[j].append(i)
    seen = np.zeros(len(f), dtype=bool)
    components = 0
    for start in range(len(f)):
        if seen[start]:
            continue
        components += 1
        seen[start] = True
        queue = deque([start])
        while queue:
            for j in adj[queue.popleft()]:
                if not seen[j]:
                    seen[j] = True
                    queue.append(j)

    origin = v.mean(axis=0)
    q = tri-origin
    signed = float(np.einsum("ij,ij->i", q[:, 0], np.cross(q[:, 1], q[:, 2])).sum()/6)
    if components > 1:
        raise GeometryError("DISCONNECTED", f"{components} disconnected surface components; fixture requires one hull")
    if signed <= 0:
        raise GeometryError("INVERTED", f"signed volume is {signed:.9g}; normals must point outward")
    if check_intersections:
        hit = find_self_intersection(mesh)
        if hit is not None:
            raise GeometryError("SELF_INTERSECTION", f"triangles {hit[0]} and {hit[1]} intersect")
    return {"vertices": len(v), "triangles": len(f), "components": components, "signed_volume": signed}
