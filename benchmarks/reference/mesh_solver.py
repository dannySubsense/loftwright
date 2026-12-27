"""Clean-room divergence-theorem hydrostatics on validated triangle meshes."""
from __future__ import annotations

import numpy as np

from .analytic import _finish, clip_polygon, fan, plane, rotation, tetra_integrals, triangle_moments
from .mesh import GeometryError, Mesh, validate

VERSION = "1.0.0"
NEAR_TANGENT_FRACTION = 1e-3


def check_waterplane(mesh: Mesh, draft: float, heel=0.0, trim=0.0, curved=False):
    n, h = plane(heel, trim, draft)
    d = mesh.vertices @ n-h
    lo, hi = float(d.min()), float(d.max())
    span = hi-lo
    if lo >= 0:
        raise GeometryError("DRY_OR_TANGENT", "waterplane does not immerse the body")
    if hi <= 0:
        raise GeometryError("FULLY_SUBMERGED", "waterplane is at or above the entire body")
    if curved and min(-lo, hi) <= NEAR_TANGENT_FRACTION*span:
        raise GeometryError("NEAR_TANGENT", "waterplane is within 0.1% of the curved body's vertical extent from an extremum")


def solve_mesh(mesh: Mesh, draft: float, heel=0.0, trim=0.0, density=1025.0,
               cog=(0.0, 0.0, 0.8), check=True, curved=False, check_intersections=True):
    if check:
        validate(mesh, check_intersections=check_intersections)
    check_waterplane(mesh, draft, heel, trim, curved)
    r = rotation(heel, trim)
    n, h = plane(heel, trim, draft)
    v = mesh.vertices
    scale = max(1.0, float(np.max(v.max(axis=0)-v.min(axis=0))))
    eps = 1e-12*scale

    # Vectorized clipping is preferable for refined meshes, but retain a direct
    # implementation for clarity. Fully submerged triangles are handled in bulk.
    tri = v[mesh.faces]
    dist = tri @ n-h
    inside = np.all(dist <= eps, axis=1)
    outside = np.all(dist > eps, axis=1)
    wet_tris = [t for t in tri[inside]]
    crossing = np.flatnonzero(~inside & ~outside)

    segments = []
    for k in crossing:
        c = clip_polygon(list(tri[k]), n, h, eps)
        if len(c) >= 3:
            wet_tris.extend(fan(c))

    # Extract oriented cut segments from every triangle that meets the plane.
    # Use a consistent half-open classification to avoid duplicate edges.
    signed = dist
    below = signed <= 0
    mixed = np.any(below, axis=1) & ~np.all(below, axis=1)
    for k in np.flatnonzero(mixed):
        t = tri[k]
        hits = []
        for i in range(3):
            j = (i+1) % 3
            if below[k, i] != below[k, j]:
                a, b = t[i], t[j]
                da, db = signed[k, i], signed[k, j]
                hits.append(a+(b-a)*(da/(da-db)))
        if len(hits) == 2 and np.linalg.norm(hits[1]-hits[0]) > 0:
            segments.append(hits)

    wet = np.asarray(wet_tris, dtype=float).reshape(-1, 3, 3)
    wet_area = float(0.5*np.linalg.norm(np.cross(wet[:, 1]-wet[:, 0], wet[:, 2]-wet[:, 0]), axis=1).sum())
    if not segments:
        raise GeometryError("NO_WATERPLANE", "no waterplane contour found")
    seg = np.asarray(segments, dtype=float)

    # Orient each segment so the cap normal is +n. The cap lies to the left
    # when viewed along -n, i.e. cross(direction, outward_surface_normal) ...
    # Determine orientation from the plane: for a convex body, compare with
    # the contour centroid. Use the underlying surface orientation generally.
    origin = seg.reshape(-1, 3).mean(axis=0)

    # Recompute orientation per crossing triangle using its outward normal.
    oriented = []
    idx = 0
    for k in np.flatnonzero(mixed):
        t = tri[k]
        hits = []
        for i in range(3):
            j = (i+1) % 3
            if below[k, i] != below[k, j]:
                a, b = t[i], t[j]
                da, db = signed[k, i], signed[k, j]
                hits.append(a+(b-a)*(da/(da-db)))
        if len(hits) == 2 and np.linalg.norm(hits[1]-hits[0]) > 0:
            a, b = hits
            normal = np.cross(t[1]-t[0], t[2]-t[0])
            # Cap boundary direction should satisfy cross(n, direction) pointing
            # inward, hence cross(direction, n) points outward.
            outward = np.cross(b-a, n)
            if np.dot(outward, normal) < 0:
                a, b = b, a
            oriented.append([origin, a, b])
    cap = np.asarray(oriented, dtype=float)

    all_tris = np.concatenate([wet, cap], axis=0)
    vol, cob = tetra_integrals(all_tris, origin=origin)
    if vol <= 0:
        raise GeometryError("NONPOSITIVE_VOLUME", f"submerged signed volume is {vol}")

    # Signed cap moments: fan triangles may have negative orientation for
    # non-convex sections.
    signed_area = 0.5*((np.cross(cap[:, 1]-cap[:, 0], cap[:, 2]-cap[:, 0])) @ n)
    s = cap.sum(axis=1)
    area = float(signed_area.sum())
    first = (signed_area[:, None]*s/3).sum(axis=0)
    second = np.einsum("k,kij->ij", signed_area/12,
                       np.einsum("kai,kaj->kij", cap, cap)+np.einsum("ki,kj->kij", s, s))
    if area <= 0:
        raise GeometryError("NO_WATERPLANE", f"waterplane area is {area}")
    fc = first/area
    cov = second-area*np.outer(fc, fc)
    return _finish(vol, cob, area, fc, cov, wet_area, heel, trim, density, cog)


def constant_volume_mesh(mesh: Mesh, target_volume: float, heel=0.0, trim=0.0,
                         density=1025.0, cog=(0.0, 0.0, 0.8), check=True):
    if check:
        validate(mesh)
    n, _ = plane(heel, trim, 0)
    d = mesh.vertices @ n/n[2]
    lo, hi = float(d.min()), float(d.max())
    span = hi-lo
    lo += span*1e-9
    hi -= span*1e-9
    for _ in range(80):
        mid = (lo+hi)/2
        res = solve_mesh(mesh, mid, heel, trim, density, cog, check=False)
        if res["volume"] < target_volume:
            lo = mid
        else:
            hi = mid
        if hi-lo < 1e-11*max(1.0, span):
            break
    draft = (lo+hi)/2
    res = solve_mesh(mesh, draft, heel, trim, density, cog, check=False)
    if abs(res["volume"]-target_volume) > 1e-6*max(1.0, abs(target_volume)):
        raise GeometryError(
            "UNACHIEVABLE_VOLUME",
            f"target volume {target_volume} m^3 is not achievable; reached {res['volume']} m^3")
    return draft, res
