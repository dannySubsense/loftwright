"""Clean-room hydrostatics for a closed, outward, single-component hull mesh.

The integrator is an independent implementation of the same divergence-theorem
closed-mesh method verified on the Phase 0 B01–B05 fixtures. Phase 1 uses
ADR-001 heel and trim signs. Meshes that are open, inverted, or multi-body
are rejected before any hydrostatic number is returned.
"""

from __future__ import annotations

import math

import numpy as np

from loftwright.domain.hydrostatics import HydrostaticState
from loftwright.hull.mesh import MeshError, TriangleMesh, validate_closed_mesh
from loftwright.hydrostatics.geometry import (
    clip_polygon,
    fan,
    rotation_matrix,
    tetra_integrals,
    waterplane_normal_offset,
)

SEAWATER_RHO_KG_M3 = 1025.0


class HydrostaticsError(ValueError):
    """Raised when hydrostatics cannot be computed from the given mesh or pose."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


def _as_mesh(mesh: TriangleMesh | tuple[np.ndarray, np.ndarray]) -> TriangleMesh:
    if isinstance(mesh, TriangleMesh):
        return mesh
    vertices, faces = mesh
    return TriangleMesh(vertices, faces)


def _require_solid(mesh: TriangleMesh) -> None:
    try:
        validate_closed_mesh(mesh)
    except MeshError as exc:
        raise HydrostaticsError(exc.code, exc.args[0].split(": ", 1)[-1]) from exc


def clip_submerged_plane(
    mesh: TriangleMesh,
    normal: np.ndarray,
    offset: float,
    heel_deg: float,
    trim_deg: float,
    *,
    moments: bool = True,
) -> dict[str, np.ndarray | float]:
    """Clip a closed mesh to the half-space ``n·p <= offset``.

    ``normal`` and the heel/trim pose must come from the ADR-001 rotation
    used by ``waterplane_normal_offset``. The signed offset is the plane
    constant in that same convention, so a Z-intercept waterline is
    recovered by ``offset = n_z * waterline_z_m``.

    When ``moments`` is false, only submerged volume and centre of buoyancy
    are returned. Stability equilibrium solves use that cheaper path.
    """
    vertices = mesh.vertices
    scale = max(1.0, float(np.max(vertices.max(axis=0) - vertices.min(axis=0))))
    eps = 1e-12 * scale
    signed = vertices @ normal - offset
    lo, hi = float(signed.min()), float(signed.max())
    if lo >= 0.0:
        raise HydrostaticsError("DRY_OR_TANGENT", "waterplane does not immerse the body")
    if hi <= 0.0:
        raise HydrostaticsError("FULLY_SUBMERGED", "waterplane is at or above the entire body")

    triangles = vertices[mesh.faces]
    dist = triangles @ normal - offset
    inside = np.all(dist <= eps, axis=1)
    outside = np.all(dist > eps, axis=1)
    wet: list[np.ndarray] = [tri for tri in triangles[inside]]
    below = dist <= 0.0
    mixed = np.any(below, axis=1) & ~np.all(below, axis=1)

    for index in np.flatnonzero(~inside & ~outside):
        clipped = clip_polygon(list(triangles[index]), normal, offset, eps)
        if len(clipped) >= 3:
            wet.extend(fan(clipped))

    oriented: list[list[np.ndarray]] = []
    contour: list[np.ndarray] = []
    for index in np.flatnonzero(mixed):
        tri = triangles[index]
        hits: list[np.ndarray] = []
        for i in range(3):
            j = (i + 1) % 3
            if bool(below[index, i]) != bool(below[index, j]):
                a, b = tri[i], tri[j]
                da, db = dist[index, i], dist[index, j]
                hits.append(a + (b - a) * (da / (da - db)))
        if len(hits) == 2 and float(np.linalg.norm(hits[1] - hits[0])) > 0.0:
            a, b = hits
            face_normal = np.cross(tri[1] - tri[0], tri[2] - tri[0])
            outward = np.cross(b - a, normal)
            if float(np.dot(outward, face_normal)) < 0.0:
                a, b = b, a
            contour.extend([a, b])
            oriented.append([a, b])

    if not oriented:
        raise HydrostaticsError("NO_WATERPLANE", "no waterplane contour found")

    origin = np.mean(np.vstack(contour), axis=0)
    cap = np.asarray([[origin, a, b] for a, b in oriented], dtype=np.float64)
    wet_tris = np.asarray(wet, dtype=np.float64).reshape(-1, 3, 3)
    volume, cob = tetra_integrals(np.concatenate([wet_tris, cap], axis=0), origin)
    if volume <= 0.0:
        raise HydrostaticsError("NONPOSITIVE_VOLUME", f"submerged signed volume is {volume}")
    if not moments:
        return {
            "volume": volume,
            "cob": cob,
            "contour": np.vstack(contour),
            "normal": normal,
            "offset": float(offset),
        }

    signed_area = 0.5 * (np.cross(cap[:, 1] - cap[:, 0], cap[:, 2] - cap[:, 0]) @ normal)
    summed = cap.sum(axis=1)
    area = float(signed_area.sum())
    if area <= 0.0:
        raise HydrostaticsError("NO_WATERPLANE", f"waterplane area is {area}")
    first = (signed_area[:, None] * summed / 3.0).sum(axis=0)
    second = np.einsum(
        "k,kij->ij",
        signed_area / 12.0,
        np.einsum("kai,kaj->kij", cap, cap) + np.einsum("ki,kj->kij", summed, summed),
    )
    centroid = first / area
    covariance = second - area * np.outer(centroid, centroid)
    rotation = rotation_matrix(heel_deg, trim_deg)
    i_t = float(rotation[1] @ covariance @ rotation[1])
    i_l = float(rotation[0] @ covariance @ rotation[0])
    return {
        "volume": volume,
        "cob": cob,
        "area": area,
        "lcf": float(centroid[0]),
        "tcf": float(centroid[1]),
        "bmt": i_t / volume,
        "bml": i_l / volume,
        "contour": np.vstack(contour),
        "normal": normal,
        "offset": float(offset),
    }


def _clip_submerged(
    mesh: TriangleMesh,
    waterline_z_m: float,
    heel_deg: float,
    trim_deg: float,
) -> dict[str, np.ndarray | float]:
    normal, offset = waterplane_normal_offset(waterline_z_m, heel_deg, trim_deg)
    return clip_submerged_plane(mesh, normal, offset, heel_deg, trim_deg)


def _coeff(value: float, name: str) -> float:
    if not math.isfinite(value) or value <= 0.0:
        raise HydrostaticsError("COEFFICIENT", f"{name} is not a positive finite coefficient: {value}")
    return min(1.0, float(value))


def _principal_submerged(
    mesh: TriangleMesh,
    contour: np.ndarray,
    waterline_z_m: float,
) -> tuple[float, float, float, float]:
    xs = contour[:, 0]
    ys = contour[:, 1]
    length = float(xs.max() - xs.min())
    beam = float(ys.max() - ys.min())
    submerged = mesh.vertices[mesh.vertices[:, 2] <= waterline_z_m + 1e-9]
    if len(submerged) == 0:
        keel_z = float(mesh.vertices[:, 2].min())
    else:
        keel_z = float(min(submerged[:, 2].min(), mesh.vertices[:, 2].min()))
    draft = float(waterline_z_m - keel_z)
    if length <= 0.0 or beam <= 0.0 or draft <= 0.0:
        raise HydrostaticsError("PRINCIPAL", "submerged principal dimensions are not positive")
    # Midship section area: integrate the closed submerged contour at mid-LWL
    # by clipping triangles with the plane x = mid and measuring the wet polygon.
    mid_x = 0.5 * (float(xs.min()) + float(xs.max()))
    area_mid = _section_area(mesh, mid_x, waterline_z_m)
    if area_mid <= 0.0:
        # Fall back to the maximum station area if the geometric midplane misses.
        samples = np.linspace(float(xs.min()) + 0.05 * length, float(xs.max()) - 0.05 * length, 9)
        area_mid = max(_section_area(mesh, float(x), waterline_z_m) for x in samples)
    if area_mid <= 0.0:
        raise HydrostaticsError("MIDSHIP", "midship submerged section area is not positive")
    return length, beam, draft, area_mid


def _clip_segment_below(
    a: np.ndarray, b: np.ndarray, waterline_z_m: float
) -> tuple[np.ndarray, np.ndarray] | None:
    """Clip a section segment to ``z <= waterline_z_m``."""
    a = np.asarray(a, dtype=np.float64).copy()
    b = np.asarray(b, dtype=np.float64).copy()
    a_in = a[2] <= waterline_z_m + 1e-12
    b_in = b[2] <= waterline_z_m + 1e-12
    if a_in and b_in:
        return a, b
    if not a_in and not b_in:
        return None
    if abs(b[2] - a[2]) <= 1e-15:
        return None
    t = (waterline_z_m - a[2]) / (b[2] - a[2])
    hit = a + t * (b - a)
    hit[2] = waterline_z_m
    if a_in:
        return a, hit
    return hit, b


def _section_area(mesh: TriangleMesh, x: float, waterline_z_m: float) -> float:
    """Area of the submerged hull section at station ``x``, closed by the waterplane."""
    triangles = mesh.vertices[mesh.faces]
    segments: list[tuple[np.ndarray, np.ndarray]] = []
    for tri in triangles:
        hits: list[np.ndarray] = []
        for i in range(3):
            a, b = tri[i], tri[(i + 1) % 3]
            da, db = a[0] - x, b[0] - x
            if abs(da) <= 1e-12 and abs(db) <= 1e-12:
                continue
            if abs(da) <= 1e-12:
                hits.append(a.copy())
            elif abs(db) <= 1e-12:
                hits.append(b.copy())
            elif da * db < 0.0:
                hits.append(a + (b - a) * (da / (da - db)))
        unique: list[np.ndarray] = []
        for point in hits:
            if not any(float(np.linalg.norm(point - other)) <= 1e-10 for other in unique):
                unique.append(np.asarray(point, dtype=np.float64))
        if len(unique) < 2:
            continue
        clipped = _clip_segment_below(unique[0], unique[1], waterline_z_m)
        if clipped is not None and float(np.linalg.norm(clipped[1] - clipped[0])) > 1e-12:
            segments.append(clipped)
    if len(segments) < 2:
        return 0.0
    points = np.vstack([np.vstack(seg) for seg in segments])
    waterline = points[np.abs(points[:, 2] - waterline_z_m) <= 1e-6]
    if len(waterline) >= 2:
        order = np.argsort(waterline[:, 1])
        left, right = waterline[order[0]], waterline[order[-1]]
    else:
        order = np.argsort(points[:, 1])
        left, right = points[order[0]].copy(), points[order[-1]].copy()
        left[2] = waterline_z_m
        right[2] = waterline_z_m
    hull_pts = points[points[:, 2] <= waterline_z_m + 1e-9]
    if len(hull_pts) == 0:
        return 0.0
    cloud = np.vstack([hull_pts, left, right])
    centre = cloud.mean(axis=0)
    angles = np.arctan2(cloud[:, 2] - centre[2], cloud[:, 1] - centre[1])
    ordered = cloud[np.argsort(angles)]
    y = ordered[:, 1]
    z = ordered[:, 2]
    return float(0.5 * abs(np.dot(y, np.roll(z, -1)) - np.dot(z, np.roll(y, -1))))


def compute_hydrostatics(
    mesh: TriangleMesh | tuple[np.ndarray, np.ndarray],
    *,
    waterline_z_m: float = 0.0,
    heel_deg: float = 0.0,
    trim_deg: float = 0.0,
    rho_kg_m3: float = SEAWATER_RHO_KG_M3,
) -> HydrostaticState:
    """Return a canonical ``HydrostaticState`` for a closed hull mesh."""
    solid = _as_mesh(mesh)
    _require_solid(solid)
    if not math.isfinite(rho_kg_m3) or rho_kg_m3 <= 0.0:
        raise HydrostaticsError("DENSITY", f"rho_kg_m3 must be positive, got {rho_kg_m3}")
    clipped = _clip_submerged(solid, waterline_z_m, heel_deg, trim_deg)
    volume = float(clipped["volume"])
    cob = np.asarray(clipped["cob"], dtype=np.float64)
    area = float(clipped["area"])
    bmt = float(clipped["bmt"])
    bml = float(clipped["bml"])
    keel_z = float(solid.vertices[:, 2].min())
    kb = float(cob[2] - keel_z)
    length, beam, draft, area_mid = _principal_submerged(
        solid, np.asarray(clipped["contour"], dtype=np.float64), waterline_z_m
    )
    cb = _coeff(volume / (length * beam * draft), "cb")
    cm = _coeff(area_mid / (beam * draft), "cm")
    cp = _coeff(volume / (area_mid * length), "cp")
    cwp = _coeff(area / (length * beam), "cwp")
    displacement_kg = volume * rho_kg_m3
    return HydrostaticState(
        displacement_m3=volume,
        displacement_kg=displacement_kg,
        rho_kg_m3=float(rho_kg_m3),
        lcb_m=float(cob[0]),
        tcb_m=float(cob[1]),
        vcb_m=float(cob[2]),
        waterplane_area_m2=area,
        lcf_m=float(clipped["lcf"]),
        bmt_m=bmt,
        bml_m=bml,
        kmt_m=kb + bmt,
        kml_m=kb + bml,
        cb=cb,
        cp=cp,
        cm=cm,
        cwp=cwp,
        heel_deg=float(heel_deg),
        trim_deg=float(trim_deg),
        waterline_z_m=float(waterline_z_m),
    )
