"""Independent triangle-mesh operations on the canonical IR."""
from __future__ import annotations

from collections import defaultdict
from itertools import product
import math

from .ir import (
    GeometryError, MassProperties, Plane, Section, Submerged, Topology,
    TriangleMesh, add, cross, dot, finite_vec, mul, norm, sub,
)


class Welder:
    def __init__(self, tolerance: float):
        if not math.isfinite(tolerance) or tolerance <= 0:
            raise GeometryError("invalid_tolerance", "Welding tolerance must be positive and finite.")
        self.tol = tolerance
        self.vertices: list[tuple[float, float, float]] = []
        self.grid = defaultdict(list)

    def index(self, p) -> int:
        p = finite_vec(p)
        key = tuple(math.floor(x / self.tol) for x in p)
        best = None
        best_d = math.inf
        for delta in product((-1, 0, 1), repeat=3):
            for i in self.grid.get(tuple(key[k] + delta[k] for k in range(3)), ()):
                d = norm(sub(self.vertices[i], p))
                if d <= self.tol and d < best_d:
                    best, best_d = i, d
        if best is not None:
            return best
        i = len(self.vertices)
        self.vertices.append(p)
        self.grid[key].append(i)
        return i


def triangle_normal_raw(mesh: TriangleMesh, t):
    a, b, c = (mesh.vertices[i] for i in t)
    return cross(sub(b, a), sub(c, a))


def integrate(mesh: TriangleMesh) -> MassProperties:
    if not mesh.triangles:
        raise GeometryError("empty_geometry", "Mesh has no triangles.")
    o = mesh.vertices[mesh.triangles[0][0]]
    volumes, moments = [], [[], [], []]
    for t in mesh.triangles:
        a, b, c = (sub(mesh.vertices[i], o) for i in t)
        v = dot(a, cross(b, c)) / 6.0
        volumes.append(v)
        for k in range(3):
            moments[k].append(v * (a[k] + b[k] + c[k]) / 4.0)
    volume = math.fsum(volumes)
    if abs(volume) < 1e-18:
        return MassProperties(volume, o)
    centroid = tuple(o[k] + math.fsum(moments[k]) / volume for k in range(3))
    return MassProperties(volume, centroid)


def analyze(mesh: TriangleMesh, removed_degenerate: int = 0) -> Topology:
    edges = defaultdict(list)
    parent = list(range(len(mesh.vertices)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    degenerate = removed_degenerate
    used = set()
    for t in mesh.triangles:
        if len(t) != 3 or any(i < 0 or i >= len(mesh.vertices) for i in t):
            raise GeometryError("invalid_mesh", "Triangle index is out of range.")
        if len(set(t)) < 3 or norm(triangle_normal_raw(mesh, t)) <= 1e-14:
            degenerate += 1
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            edges[(min(a, b), max(a, b))].append(1 if a < b else -1)
            parent[find(a)] = find(b)
        used.update(t)

    boundary = sum(1 for e in edges.values() if len(e) == 1)
    nonmanifold = sum(1 for e in edges.values() if len(e) > 2)
    inconsistent = sum(1 for e in edges.values() if len(e) == 2 and sum(e) != 0)
    components = len({find(i) for i in used})

    # Check vertex links: two fans touching at one vertex are non-manifold.
    if mesh.triangles:
        links = defaultdict(lambda: defaultdict(set))
        for a, b, c in mesh.triangles:
            for v, x, y in ((a, b, c), (b, c, a), (c, a, b)):
                links[v][x].add(y)
                links[v][y].add(x)
        bad_vertices = 0
        for v, graph in links.items():
            seen = set()
            stack = [next(iter(graph))]
            while stack:
                x = stack.pop()
                if x in seen:
                    continue
                seen.add(x)
                stack.extend(graph[x] - seen)
            if len(seen) != len(graph):
                bad_vertices += 1
        nonmanifold += bad_vertices

    closed = bool(mesh.triangles) and boundary == 0 and nonmanifold == 0 and inconsistent == 0 and degenerate == 0 and components == 1
    signed = integrate(mesh).volume_m3 if closed else None
    outward = bool(closed and signed is not None and signed > 0)
    return Topology(boundary, nonmanifold, inconsistent, components, degenerate, signed, closed, outward)


def require_solid(topology: Topology):
    if not topology.closed:
        raise GeometryError("not_watertight", "Operation requires a closed, consistently oriented manifold mesh.")
    if not topology.outward:
        raise GeometryError("inward_orientation", "Closed mesh does not have positive outward-oriented volume.")


def default_tolerance(mesh: TriangleMesh) -> float:
    if not mesh.vertices:
        return 1e-9
    extent = max(
        max(p[k] for p in mesh.vertices) - min(p[k] for p in mesh.vertices)
        for k in range(3)
    )
    magnitude = max(abs(x) for p in mesh.vertices for x in p)
    return max(1e-9, extent * 1e-10, magnitude * 1e-14)


def _distances(mesh, plane, tol):
    out = []
    for p in mesh.vertices:
        d = plane.distance(p)
        out.append(0.0 if abs(d) <= tol else d)
    return out


def _intersection(mesh, dist, i, j):
    if dist[i] == 0:
        return mesh.vertices[i]
    if dist[j] == 0:
        return mesh.vertices[j]
    if i > j:
        i, j = j, i
    t = dist[i] / (dist[i] - dist[j])
    a, b = mesh.vertices[i], mesh.vertices[j]
    return add(a, mul(sub(b, a), t))


def slice_mesh(mesh: TriangleMesh, plane: Plane, closed: bool = True) -> Section:
    tol = default_tolerance(mesh)
    dist = _distances(mesh, plane, tol)
    weld = Welder(tol * 10)
    segments = []
    coplanar = 0
    coplanar_edges = {}

    for t in mesh.triangles:
        ds = [dist[i] for i in t]
        if all(d == 0 for d in ds):
            coplanar += 1
            oriented = t if dot(triangle_normal_raw(mesh, t), plane.normal) >= 0 else (t[0], t[2], t[1])
            for k in range(3):
                a = weld.index(mesh.vertices[oriented[k]])
                b = weld.index(mesh.vertices[oriented[(k+1) % 3]])
                coplanar_edges.setdefault((min(a,b), max(a,b)), []).append((a,b))
            continue
        pts = []
        for k in range(3):
            i, j = t[k], t[(k + 1) % 3]
            if (dist[i] >= 0) != (dist[j] >= 0):
                pts.append(_intersection(mesh, dist, i, j))
        if len(pts) != 2:
            continue
        a, b = weld.index(pts[0]), weld.index(pts[1])
        if a == b:
            continue
        direction = cross(plane.normal, triangle_normal_raw(mesh, t))
        if dot(sub(weld.vertices[b], weld.vertices[a]), direction) < 0:
            a, b = b, a
        segments.append((a, b))

    if coplanar:
        boundary = [v[0] for v in coplanar_edges.values() if len(v) == 1]
        boundary_keys = {(min(a,b), max(a,b)) for a,b in boundary}
        segment_keys = {(min(a,b), max(a,b)) for a,b in segments}
        if not segments:
            segments = boundary
        elif not boundary_keys <= segment_keys:
            raise GeometryError(
                "ambiguous_section",
                "Cutting plane partially coincides with mesh faces; offset the plane or use a CAD kernel.",
            )

    adjacency = defaultdict(list)
    for si, (a, b) in enumerate(segments):
        adjacency[a].append(si)
        adjacency[b].append(si)
    if any(len(v) > 2 for v in adjacency.values()):
        raise GeometryError("ambiguous_section", "Section branches or touches itself; perturb the plane or use a CAD kernel.")

    unused = set(range(len(segments)))
    loops, chains = [], []

    def walk(start):
        path = [start]
        current = start
        while True:
            options = [s for s in adjacency[current] if s in unused]
            if not options:
                break
            s = options[0]
            unused.remove(s)
            a, b = segments[s]
            current = b if a == current else a
            if current == start:
                return path, True
            path.append(current)
        return path, False

    # Open chains first, starting at their endpoints.
    for v in sorted(adjacency):
        if len(adjacency[v]) == 1 and any(s in unused for s in adjacency[v]):
            start = v
            s = adjacency[v][0]
            # Preserve segment orientation for open chains.
            if segments[s][1] == v:
                continue
            path, _ = walk(start)
            chains.append(tuple(weld.vertices[i] for i in path))
    while unused:
        s = min(unused)
        path, is_loop = walk(segments[s][0])
        pts = tuple(weld.vertices[i] for i in path)
        (loops if is_loop else chains).append(pts)

    area = None
    if closed and not chains:
        total = 0.0
        for loop in loops:
            o = loop[0]
            acc = (0.0, 0.0, 0.0)
            for i in range(1, len(loop) - 1):
                acc = add(acc, cross(sub(loop[i], o), sub(loop[i + 1], o)))
            total += 0.5 * dot(acc, plane.normal)
        area = abs(total)
    return Section(plane, tuple(loops), tuple(chains), area, coplanar)


def clip_closed(mesh: TriangleMesh, topology: Topology, plane: Plane) -> Submerged:
    """Keep the half-space dot(normal, p) <= offset and cap the cut.

    The cap is an algebraic fan over oriented boundary edges. It preserves
    integrated volume and first moments, including for concave or holed cuts,
    but cap triangles may overlap; it is an integration mesh, not a display mesh.
    """
    require_solid(topology)
    tol = default_tolerance(mesh)
    dist = _distances(mesh, plane, tol)
    if all(d >= 0 for d in dist):
        return Submerged(0.0, None, None)
    if all(d <= 0 for d in dist):
        mp = integrate(mesh)
        return Submerged(mp.volume_m3, mp.centroid, mesh)

    weld = Welder(tol * 10)
    tris = []

    def emit(poly):
        ids = []
        for p in poly:
            i = weld.index(p)
            if not ids or ids[-1] != i:
                ids.append(i)
        if len(ids) > 1 and ids[0] == ids[-1]:
            ids.pop()
        for k in range(1, len(ids) - 1):
            t = (ids[0], ids[k], ids[k + 1])
            if len(set(t)) < 3:
                continue
            a, b, c = (weld.vertices[i] for i in t)
            if norm(cross(sub(b, a), sub(c, a))) <= 1e-14:
                continue
            tris.append(t)

    for t in mesh.triangles:
        poly = []
        for k in range(3):
            i, j = t[k], t[(k + 1) % 3]
            inside_i, inside_j = dist[i] <= 0, dist[j] <= 0
            if inside_i:
                poly.append(mesh.vertices[i])
            if inside_i != inside_j:
                poly.append(_intersection(mesh, dist, i, j))
        if len(poly) >= 3:
            emit(poly)

    directed = defaultdict(int)
    for a, b, c in tris:
        for e in ((a, b), (b, c), (c, a)):
            directed[e] += 1
    boundary = []
    for (a, b), count in directed.items():
        reverse = directed.get((b, a), 0)
        if count > reverse:
            boundary.extend([(a, b)] * (count - reverse))

    if boundary:
        ids = sorted({i for e in boundary for i in e})
        center = tuple(math.fsum(weld.vertices[i][k] for i in ids) / len(ids) for k in range(3))
        ci = len(weld.vertices)
        weld.vertices.append(center)
        for a, b in boundary:
            if abs(plane.distance(weld.vertices[a])) > tol * 100 or abs(plane.distance(weld.vertices[b])) > tol * 100:
                raise GeometryError("clipping_failed", "Clipping produced an unexpected boundary away from the cutting plane.")
            tris.append((ci, b, a))

    result = TriangleMesh(tuple(weld.vertices), tuple(tris))
    mp = integrate(result)
    if mp.volume_m3 < -max(1e-10, abs(topology.signed_volume_m3 or 0) * 1e-10):
        raise GeometryError("clipping_failed", "Clipping produced a negative volume.")
    if mp.volume_m3 <= 0:
        return Submerged(0.0, None, None)
    return Submerged(mp.volume_m3, mp.centroid, result)
