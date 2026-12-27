"""Original canonical geometry IR. Lengths are metres; vectors are column vectors.

Canonical frame: right-handed, +X toward the bow, +Y toward port, +Z up.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable
import math

Vec3 = tuple[float, float, float]
Matrix = tuple[tuple[float, float, float, float], ...]
Triangle = tuple[int, int, int]

IDENTITY: Matrix = (
    (1.0, 0.0, 0.0, 0.0),
    (0.0, 1.0, 0.0, 0.0),
    (0.0, 0.0, 1.0, 0.0),
    (0.0, 0.0, 0.0, 1.0),
)


class GeometryError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def add(a, b): return tuple(x + y for x, y in zip(a, b))
def sub(a, b): return tuple(x - y for x, y in zip(a, b))
def mul(a, s): return tuple(x * s for x in a)
def dot(a, b): return sum(x * y for x, y in zip(a, b))
def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
def norm(a): return math.sqrt(dot(a, a))

def unit(a):
    n = norm(a)
    if not math.isfinite(n) or n <= 1e-14:
        raise GeometryError("degenerate_vector", "Cannot normalize a zero or non-finite vector.")
    return tuple(x / n for x in a)

def finite_vec(v, size=3):
    try:
        out = tuple(float(x) for x in v)
    except (TypeError, ValueError) as e:
        raise GeometryError("invalid_input", f"Expected {size} finite numbers.") from e
    if len(out) != size or not all(math.isfinite(x) for x in out):
        raise GeometryError("invalid_input", f"Expected {size} finite numbers.")
    return out


def validate_matrix(m) -> tuple[Matrix, float]:
    try:
        rows = tuple(finite_vec(row, 4) for row in m)
    except TypeError as e:
        raise GeometryError("invalid_transform", "Expected a 4x4 affine matrix.") from e
    if len(rows) != 4:
        raise GeometryError("invalid_transform", "Expected a 4x4 affine matrix.")
    if any(abs(rows[3][i] - IDENTITY[3][i]) > 1e-12 for i in range(4)):
        raise GeometryError("invalid_transform", "Only affine transforms are supported.")
    a = rows
    det = dot(a[0][:3], cross(a[1][:3], a[2][:3]))
    scale = max(abs(a[i][j]) for i in range(3) for j in range(3))
    if scale == 0 or abs(det) <= 1e-14 * scale**3:
        raise GeometryError("invalid_transform", "Transform is singular or nearly singular.")
    return rows, det


def apply_point(m, p) -> Vec3:
    return tuple(sum(m[i][j] * p[j] for j in range(3)) + m[i][3] for i in range(3))

def apply_vector(m, p) -> Vec3:
    return tuple(sum(m[i][j] * p[j] for j in range(3)) for i in range(3))

def matmul(a, b) -> Matrix:
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)) for i in range(4))

def translation(d) -> Matrix:
    x, y, z = finite_vec(d)
    return ((1., 0., 0., x), (0., 1., 0., y), (0., 0., 1., z), (0., 0., 0., 1.))

def apply_normal(m, n) -> Vec3:
    """Inverse-transpose action, computed with cofactors."""
    _, det = validate_matrix(m)
    r0, r1, r2 = (tuple(m[i][:3]) for i in range(3))
    # Cofactor matrix C satisfies A C^T = det(A) I.
    c = (cross(r1, r2), cross(r2, r0), cross(r0, r1))
    v = tuple(sum(c[i][j] * n[j] for j in range(3)) for i in range(3))
    if det < 0:
        v = mul(v, -1)
    return unit(v)


# Canonical -> Shipshape: X_s = -Y_c (starboard), Y_s = X_c (bow), Z_s = Z_c.
def frame_matrix(source_frame: str, scale: float) -> Matrix:
    if source_frame == "x_forward_y_port_z_up":
        rot = ((1., 0., 0.), (0., 1., 0.), (0., 0., 1.))
    elif source_frame == "x_starboard_y_forward_z_up":
        rot = ((0., 1., 0.), (-1., 0., 0.), (0., 0., 1.))
    else:
        raise GeometryError("unknown_frame", f"Unsupported or missing coordinate frame: {source_frame!r}.")
    return tuple(tuple(scale * rot[i][j] for j in range(3)) + (0.,) for i in range(3)) + ((0., 0., 0., 1.),)


@dataclass(frozen=True)
class Plane:
    """dot(normal, p) = offset. The negative side is the submerged side."""
    normal: Vec3
    offset: float

    def __post_init__(self):
        n = finite_vec(self.normal)
        length = norm(n)
        if length <= 1e-14 or not math.isfinite(self.offset):
            raise GeometryError("invalid_plane", "Plane needs a nonzero normal and finite offset.")
        object.__setattr__(self, "normal", unit(n))
        object.__setattr__(self, "offset", float(self.offset) / length)

    def distance(self, p) -> float:
        return dot(self.normal, p) - self.offset

    @staticmethod
    def station(x: float) -> "Plane": return Plane((1., 0., 0.), x)
    @staticmethod
    def buttock(y: float) -> "Plane": return Plane((0., 1., 0.), y)
    @staticmethod
    def waterline(z: float) -> "Plane": return Plane((0., 0., 1.), z)


@dataclass(frozen=True)
class NurbsPatch:
    """Exact tensor-product NURBS. Control points are Euclidean (not premultiplied).

    Knot vectors retain openNURBS convention: length = control count + order - 2.
    """
    order_u: int
    order_v: int
    control_points: tuple[tuple[Vec3, ...], ...]
    weights: tuple[tuple[float, ...], ...]
    knots_u: tuple[float, ...]
    knots_v: tuple[float, ...]
    domain_u: tuple[float, float]
    domain_v: tuple[float, float]
    reversed: bool = False
    trimmed: bool = False


@dataclass(frozen=True)
class TriangleMesh:
    vertices: tuple[Vec3, ...]
    triangles: tuple[Triangle, ...]
    triangle_faces: tuple[int, ...] = ()


@dataclass(frozen=True)
class Topology:
    boundary_edges: int
    nonmanifold_edges: int
    inconsistent_edges: int
    components: int
    degenerate_triangles: int
    signed_volume_m3: float | None
    closed: bool
    outward: bool
    self_intersection_checked: bool = False

    @property
    def valid_solid(self) -> bool:
        return self.closed and self.outward


@dataclass(frozen=True)
class Provenance:
    source_path: str
    source_sha256: str
    source_object_id: str
    source_type: str
    source_units: str
    source_frame: str
    design_revision: str
    mesh_method: str
    subdivisions: int
    weld_tolerance_m: float
    source_tolerance_m: float
    library: str


@dataclass(frozen=True)
class GeometryArtifact:
    object_id: str
    name: str
    role: str
    patches: tuple[NurbsPatch, ...]
    mesh: TriangleMesh
    topology: Topology
    provenance: Provenance
    source_brep_solid: bool | None = None
    schema_version: str = "batten.geometry.v0"
    units: str = "m"
    frame: str = "x_forward_y_port_z_up"


@dataclass(frozen=True)
class SurfaceSample:
    point: Vec3
    normal: Vec3


@dataclass(frozen=True)
class Section:
    plane: Plane
    loops: tuple[tuple[Vec3, ...], ...]
    open_chains: tuple[tuple[Vec3, ...], ...]
    area_m2: float | None
    coplanar_triangles: int = 0


@dataclass(frozen=True)
class MassProperties:
    volume_m3: float
    centroid: Vec3


@dataclass(frozen=True)
class Submerged:
    volume_m3: float
    centroid: Vec3 | None
    mesh: TriangleMesh | None


@runtime_checkable
class GeometryReader(Protocol):
    def open(self, path: str) -> "GeometryDocument": ...


@runtime_checkable
class GeometryDocument(Protocol):
    def artifacts(self) -> tuple[GeometryArtifact, ...]: ...
    def close(self) -> None: ...


@runtime_checkable
class HullGeometryBackend(Protocol):
    def capabilities(self) -> frozenset[str]: ...
    def bounds(self, g: GeometryArtifact) -> tuple[Vec3, Vec3]: ...
    def evaluate(self, g: GeometryArtifact, face: int, u: float, v: float) -> SurfaceSample: ...
    def transform(self, g: GeometryArtifact, matrix: Matrix) -> GeometryArtifact: ...
    def section(self, g: GeometryArtifact, plane: Plane) -> Section: ...
    def mass_properties(self, g: GeometryArtifact) -> MassProperties: ...
    def submerged(self, g: GeometryArtifact, waterplane: Plane) -> Submerged: ...
    def require(self, capability: str) -> None: ...
