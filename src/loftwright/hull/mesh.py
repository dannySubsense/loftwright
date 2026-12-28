"""Triangle mesh records, deterministic export, and closed-solid checks."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import json
import math

import numpy as np

from loftwright.domain.serialize import canonical_json


class MeshError(ValueError):
    """Raised when a mesh is empty, open, inverted, or otherwise unusable."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


@dataclass(frozen=True)
class TriangleMesh:
    """Indexed triangle mesh in SI metres."""

    vertices: np.ndarray
    faces: np.ndarray

    def __post_init__(self) -> None:
        vertices = np.asarray(self.vertices, dtype=np.float64).reshape(-1, 3)
        faces = np.asarray(self.faces, dtype=np.int64).reshape(-1, 3)
        object.__setattr__(self, "vertices", vertices)
        object.__setattr__(self, "faces", faces)

    def copy(self) -> "TriangleMesh":
        return TriangleMesh(self.vertices.copy(), self.faces.copy())

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        return self.vertices.min(axis=0), self.vertices.max(axis=0)

    def canonical_payload(self) -> dict[str, object]:
        return {
            "faces": [[int(a), int(b), int(c)] for a, b, c in self.faces],
            "vertices": [
                [0.0 if float(x) == 0.0 else float(x) for x in point]
                for point in self.vertices
            ],
        }

    def canonical_json(self) -> str:
        return canonical_json(self.canonical_payload())

    def sha256(self) -> str:
        return sha256(self.canonical_json().encode("utf-8")).hexdigest()


class MeshBuilder:
    """Weld coincident vertices and accumulate oriented triangles."""

    def __init__(self, decimals: int = 12) -> None:
        self.decimals = decimals
        self.vertices: list[np.ndarray] = []
        self.index: dict[tuple[float, float, float], int] = {}
        self.faces: list[tuple[int, int, int]] = []

    def add(self, point: np.ndarray | tuple[float, float, float]) -> int:
        p = np.asarray(point, dtype=np.float64).reshape(3)
        key = tuple(0.0 if v == 0.0 else float(round(float(v), self.decimals)) for v in p)
        existing = self.index.get(key)
        if existing is not None:
            return existing
        idx = len(self.vertices)
        self.index[key] = idx
        self.vertices.append(np.array(key, dtype=np.float64))
        return idx

    def triangle(
        self,
        a: np.ndarray | tuple[float, float, float],
        b: np.ndarray | tuple[float, float, float],
        c: np.ndarray | tuple[float, float, float],
    ) -> None:
        ia, ib, ic = self.add(a), self.add(b), self.add(c)
        if len({ia, ib, ic}) < 3:
            return
        pa, pb, pc = self.vertices[ia], self.vertices[ib], self.vertices[ic]
        if float(np.linalg.norm(np.cross(pb - pa, pc - pa))) <= 1e-16:
            return
        self.faces.append((ia, ib, ic))

    def mesh(self) -> TriangleMesh:
        if not self.vertices or not self.faces:
            raise MeshError("EMPTY", "mesh builder produced no triangles")
        return TriangleMesh(np.vstack(self.vertices), np.asarray(self.faces, dtype=np.int64))


def orient_generated_mesh_outward(mesh: TriangleMesh) -> TriangleMesh:
    """Make a freshly generated closed hull consistently wound and outward.

    Adjacent faces are walked so skinny bow triangles do not depend on a
    fragile local normal test. Imported meshes are not passed through this
    helper; analysis still rejects inverted solids.
    """
    faces = [tuple(int(i) for i in face) for face in mesh.faces]
    edge_faces: dict[tuple[int, int], list[int]] = defaultdict(list)
    for index, (a, b, c) in enumerate(faces):
        for u, v in ((a, b), (b, c), (c, a)):
            edge_faces[(min(u, v), max(u, v))].append(index)

    visited = [False] * len(faces)
    oriented = faces[:]
    for start in range(len(faces)):
        if visited[start]:
            continue
        visited[start] = True
        stack = [start]
        while stack:
            current = stack.pop()
            a, b, c = oriented[current]
            for u, v in ((a, b), (b, c), (c, a)):
                for neighbour in edge_faces[(min(u, v), max(u, v))]:
                    if neighbour == current or visited[neighbour]:
                        continue
                    na, nb, nc = oriented[neighbour]
                    directed = {(na, nb), (nb, nc), (nc, na)}
                    if (u, v) in directed:
                        oriented[neighbour] = (na, nc, nb)
                    visited[neighbour] = True
                    stack.append(neighbour)

    candidate = TriangleMesh(mesh.vertices, np.asarray(oriented, dtype=np.int64))
    if signed_volume(candidate) < 0.0:
        flipped = np.asarray([(a, c, b) for a, b, c in oriented], dtype=np.int64)
        candidate = TriangleMesh(mesh.vertices, flipped)
    return candidate


def signed_volume(mesh: TriangleMesh) -> float:
    origin = mesh.vertices.mean(axis=0)
    tri = mesh.vertices[mesh.faces] - origin
    return float(np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])).sum() / 6.0)


def validate_closed_mesh(mesh: TriangleMesh) -> dict[str, float | int]:
    """Reject open, non-manifold, inverted, or multi-component meshes.

    Never repairs, flips, or silently accepts invalid geometry.
    """
    vertices, faces = mesh.vertices, mesh.faces
    if len(vertices) == 0 or len(faces) == 0:
        raise MeshError("EMPTY", "mesh has no vertices or faces")
    if not np.all(np.isfinite(vertices)):
        raise MeshError("NONFINITE", "mesh contains non-finite coordinates")
    if np.any(faces < 0) or np.any(faces >= len(vertices)):
        raise MeshError("INDEX", "face index outside vertex array")

    scale = float(np.max(vertices.max(axis=0) - vertices.min(axis=0)))
    if scale <= 0.0:
        raise MeshError("DEGENERATE", "mesh has zero extent")
    tri = vertices[faces]
    areas2 = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    bad = np.flatnonzero(areas2 <= 1e-14 * scale * scale)
    if len(bad):
        raise MeshError("DEGENERATE", f"{len(bad)} zero-area triangle(s); first face {int(bad[0])}")

    edges: dict[tuple[int, int], list[tuple[int, int, int]]] = defaultdict(list)
    for face_index, face in enumerate(faces):
        for i in range(3):
            a, b = int(face[i]), int(face[(i + 1) % 3])
            edges[(min(a, b), max(a, b))].append((face_index, a, b))
    boundary = [edge for edge, uses in edges.items() if len(uses) == 1]
    nonmanifold = [edge for edge, uses in edges.items() if len(uses) > 2]
    if boundary:
        raise MeshError("OPEN", f"{len(boundary)} boundary edge(s); mesh is not watertight")
    if nonmanifold:
        raise MeshError("NONMANIFOLD", f"{len(nonmanifold)} edge(s) shared by more than two faces")
    inconsistent = [edge for edge, uses in edges.items() if uses[0][1:] == uses[1][1:]]
    if inconsistent:
        raise MeshError(
            "INCONSISTENT_ORIENTATION",
            f"{len(inconsistent)} edge(s) with inconsistent winding",
        )

    adjacency: list[list[int]] = [[] for _ in range(len(faces))]
    for uses in edges.values():
        i, j = uses[0][0], uses[1][0]
        adjacency[i].append(j)
        adjacency[j].append(i)
    seen = np.zeros(len(faces), dtype=bool)
    components = 0
    for start in range(len(faces)):
        if seen[start]:
            continue
        components += 1
        seen[start] = True
        queue = deque([start])
        while queue:
            for neighbour in adjacency[queue.popleft()]:
                if not seen[neighbour]:
                    seen[neighbour] = True
                    queue.append(neighbour)
    if components != 1:
        raise MeshError("DISCONNECTED", f"{components} disconnected surface components")

    volume = signed_volume(mesh)
    if volume <= 0.0:
        raise MeshError("INVERTED", f"signed volume is {volume:.9g}; normals must point outward")
    return {
        "vertices": int(len(vertices)),
        "triangles": int(len(faces)),
        "components": components,
        "signed_volume": volume,
    }


def write_mesh_json(mesh: TriangleMesh, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(mesh.canonical_json() + "\n", encoding="utf-8")
    return target


def write_mesh_stl(mesh: TriangleMesh, path: str | Path) -> Path:
    """Write a deterministic ASCII STL with outward facet normals."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = ["solid loftwright"]
    for face in mesh.faces:
        pts = mesh.vertices[face]
        normal = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        length = float(np.linalg.norm(normal))
        if length > 0.0:
            normal = normal / length
        lines.append("  facet normal " + " ".join(format(float(x), ".17g") for x in normal))
        lines.append("    outer loop")
        for point in pts:
            lines.append("      vertex " + " ".join(format(float(x), ".17g") for x in point))
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append("endsolid loftwright")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def read_mesh_json(path: str | Path) -> TriangleMesh:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return TriangleMesh(payload["vertices"], payload["faces"])


def file_sha256(path: str | Path) -> str:
    digest = sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def chordal_deviation(
    mesh: TriangleMesh,
    samples: np.ndarray,
) -> float:
    """Return the max distance from sample points to the nearest mesh vertex.

    Used as a conservative stand-in when a denser NURBS sample is compared
    with the exported tessellation vertices that were taken from that surface.
    """
    if len(samples) == 0:
        return 0.0
    # Brute force is acceptable at the resolutions used here.
    delta = samples[:, None, :] - mesh.vertices[None, :, :]
    dist = np.sqrt(np.min(np.sum(delta * delta, axis=2), axis=1))
    value = float(np.max(dist))
    return value if math.isfinite(value) else 0.0
