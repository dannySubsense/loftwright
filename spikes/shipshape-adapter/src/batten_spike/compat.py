"""Optional structural compatibility wrapper for Shipshape-style Python callers.

This module does not import Shipshape. It exposes the same method names using
Shipshape's millimetre frame: +X starboard, +Y forward, +Z up.
"""
from __future__ import annotations

from dataclasses import dataclass

from .ir import *
from .meshops import Welder, analyze, integrate, require_solid, clip_closed
from .reader import CanonicalBackend, Rhino3dmReader

C_TO_S: Matrix = (
    (0., -1000., 0., 0.),
    (1000., 0., 0., 0.),
    (0., 0., 1000., 0.),
    (0., 0., 0., 1.),
)
S_TO_C: Matrix = (
    (0., .001, 0., 0.),
    (-.001, 0., 0., 0.),
    (0., 0., .001, 0.),
    (0., 0., 0., 1.),
)


@dataclass
class CompatShape:
    artifact: GeometryArtifact
    # Clipped results are integration meshes; retain their topology separately.
    integration_only: bool = False


class ShipshapeCompatibleBackend:
    def __init__(self):
        self.core = CanonicalBackend()

    def volume(self, shape: CompatShape) -> float:
        return self.core.mass_properties(shape.artifact).volume_m3 * 1e9

    def centroid(self, shape: CompatShape):
        return apply_point(C_TO_S, self.core.mass_properties(shape.artifact).centroid)

    def bounding_box(self, shape: CompatShape):
        pts = [apply_point(C_TO_S, p) for p in shape.artifact.mesh.vertices]
        return tuple(min(p[k] for p in pts) for k in range(3)) + tuple(max(p[k] for p in pts) for k in range(3))

    def copy(self, shape: CompatShape):
        # Canonical artifacts are immutable, so a separate wrapper is sufficient.
        return CompatShape(shape.artifact, shape.integration_only)

    def transform(self, shape: CompatShape, matrix_4x4):
        m, _ = validate_matrix(matrix_4x4)
        if shape.integration_only:
            raise GeometryError("unsupported_capability", "Transform the original solid before clipping.")
        canonical = matmul(S_TO_C, matmul(m, C_TO_S))
        return CompatShape(self.core.transform(shape.artifact, canonical))

    def translate(self, shape: CompatShape, dx: float, dy: float, dz: float) -> None:
        moved = self.transform(shape, translation((dx, dy, dz)))
        shape.artifact = moved.artifact

    def intersect_with_box(self, shape: CompatShape, origin, size):
        """Intersect with an axis-aligned box in Shipshape millimetres.

        Successive clipping uses algebraic caps. Intermediate caps are not
        guaranteed to be geometrically clean for nonconvex cuts, so this wrapper
        restricts repeated clipping to cases where the intermediate mesh remains
        a valid closed manifold. Fully contained solids avoid unnecessary cuts.
        """
        o, s = finite_vec(origin), finite_vec(size)
        if any(x <= 0 for x in s):
            raise GeometryError("invalid_input", "Box dimensions must be positive.")
        if shape.integration_only:
            raise GeometryError("unsupported_capability", "Repeated intersection of clipped compatibility shapes is unsupported.")
        g = shape.artifact
        require_solid(g.topology)
        bb = self.bounding_box(shape)
        eps = 1e-7  # mm
        for k in range(3):
            if bb[k+3] <= o[k] or bb[k] >= o[k] + s[k]:
                return None

        cuts = []
        for k in range(3):
            axis = tuple(1.0 if j == k else 0.0 for j in range(3))
            if bb[k+3] > o[k] + s[k] + eps:
                cuts.append((axis, o[k] + s[k]))
            if bb[k] < o[k] - eps:
                cuts.append((tuple(-x for x in axis), -o[k]))

        mesh, topo = g.mesh, g.topology
        for idx, (normal_s, offset_s) in enumerate(cuts):
            # Plane in Shipshape coordinates: n_s dot p_s <= d_s.
            # p_s = linear(C_TO_S) p_c.
            n_c = tuple(sum(normal_s[i] * C_TO_S[i][j] for i in range(3)) for j in range(3))
            plane = Plane(n_c, offset_s)
            result = clip_closed(mesh, topo, plane)
            if result.mesh is None:
                return None
            mesh = result.mesh
            mp = integrate(mesh)
            topo = analyze(mesh)
            if not topo.valid_solid:
                raise GeometryError("requires_rhino", "Clipped compatibility mesh is not a valid closed manifold.")
            if abs((topo.signed_volume_m3 or 0) - mp.volume_m3) > 1e-8:
                raise GeometryError("clipping_failed", "Clipped volume is inconsistent.")

        if not cuts:
            return self.copy(shape)
        from dataclasses import replace
        clipped = replace(g, patches=(), mesh=mesh, topology=topo,
                          provenance=replace(g.provenance, mesh_method=g.provenance.mesh_method + "+box_clip"))
        return CompatShape(clipped, integration_only=True)


class ShipshapeCompatibleReader:
    def __init__(self, reader: Rhino3dmReader | None = None):
        self.reader = reader or Rhino3dmReader()
        self.backend = ShipshapeCompatibleBackend()

    def open(self, path: str):
        return self.reader.open(path)

    def close(self, doc):
        doc.close()

    def get_objects(self, doc):
        result = []
        for g in doc.artifacts():
            shape = CompatShape(g)
            cog = self.backend.centroid(shape) if g.topology.valid_solid else None
            result.append({"label": g.name, "has_shape": True, "shape": shape, "global_cog": cog})
        for s in doc.skipped():
            result.append({"label": s.name, "has_shape": False, "shape": None, "global_cog": None})
        return result
