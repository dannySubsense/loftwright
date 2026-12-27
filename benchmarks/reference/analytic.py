"""Independent analytic hydrostatics for original canonical bodies.

Canonical frame: +x forward, +y port, +z up, keel at z=0, SI units.
Submerged half-space: n . p <= n . (0, 0, draft).
R = Ry(trim) @ Rx(heel); positive heel lowers starboard (-y), positive trim
lowers the bow (+x).
"""
from __future__ import annotations

import math
import numpy as np

VERSION = "1.0.0"


def rotation(heel_deg: float = 0.0, trim_deg: float = 0.0) -> np.ndarray:
    p, t = np.deg2rad([heel_deg, trim_deg])
    cp, sp, ct, st = np.cos(p), np.sin(p), np.cos(t), np.sin(t)
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]], dtype=float)
    ry = np.array([[ct, 0, st], [0, 1, 0], [-st, 0, ct]], dtype=float)
    return ry @ rx


def plane(heel_deg: float, trim_deg: float, draft: float):
    r = rotation(heel_deg, trim_deg)
    n = r[2].copy()
    return n, float(n @ np.array([0.0, 0.0, draft]))


def _orient(face, interior):
    f = np.asarray(face, dtype=float)
    normal = np.cross(f[1] - f[0], f[2] - f[0])
    if np.dot(normal, f.mean(axis=0) - interior) < 0:
        f = f[::-1]
    return [v.copy() for v in f]


def polyhedron(shape: str, dims: dict):
    """Exact boundary polygons of a convex polyhedral body."""
    L, B, D = dims["length"], dims["beam"], dims["depth"]
    if shape == "barge":
        xy = [(-L/2, -B/2), (L/2, -B/2), (L/2, B/2), (-L/2, B/2)]
    elif shape == "wedge":
        # Vertical-sided triangular prism: flat stern at -L/2, bow point at +L/2.
        xy = [(-L/2, -B/2), (L/2, 0.0), (-L/2, B/2)]
    elif shape == "vwedge":
        # V-bottom prism, constant along x, keel line at y=z=0.
        yz = [(0.0, 0.0), (B/2, D), (-B/2, D)]
        interior = np.array([0.0, 0.0, 2*D/3])
        aft = [np.array([-L/2, y, z]) for y, z in yz]
        fwd = [np.array([L/2, y, z]) for y, z in yz]
        faces = [aft, fwd]
        for i in range(3):
            j = (i + 1) % 3
            faces.append([aft[i], aft[j], fwd[j], fwd[i]])
        return [_orient(f, interior) for f in faces]
    else:
        raise ValueError(f"not a polyhedron: {shape}")
    interior = np.array([0.0 if shape == "barge" else -L/6, 0.0, D/2])
    bottom = [np.array([x, y, 0.0]) for x, y in xy]
    top = [np.array([x, y, D]) for x, y in xy]
    faces = [bottom, top]
    for i in range(len(xy)):
        j = (i + 1) % len(xy)
        faces.append([bottom[i], bottom[j], top[j], top[i]])
    return [_orient(f, interior) for f in faces]


def polygon_area(poly) -> float:
    if len(poly) < 3:
        return 0.0
    p0 = np.asarray(poly[0])
    v = np.zeros(3)
    for i in range(1, len(poly)-1):
        v += np.cross(np.asarray(poly[i])-p0, np.asarray(poly[i+1])-p0)
    return float(np.linalg.norm(v)/2)


def clip_polygon(poly, n, h, eps=1e-12):
    """Clip a polygon to n.p <= h."""
    if not len(poly):
        return []
    out = []
    for i, a in enumerate(poly):
        b = poly[(i+1) % len(poly)]
        da, db = float(np.dot(n, a)-h), float(np.dot(n, b)-h)
        ina, inb = da <= eps, db <= eps
        if ina:
            out.append(np.asarray(a, dtype=float))
        if (da < -eps and db > eps) or (da > eps and db < -eps):
            out.append(np.asarray(a) + (b-a) * (da/(da-db)))
    clean = []
    for p in out:
        if not clean or np.linalg.norm(p-clean[-1]) > 1e-11:
            clean.append(p)
    if len(clean) > 1 and np.linalg.norm(clean[0]-clean[-1]) <= 1e-11:
        clean.pop()
    return clean


def triangle_moments(tris, ex, ey):
    """Area, first moments and second moments of planar triangles in (ex, ey)."""
    if len(tris) == 0:
        return 0.0, np.zeros(3), np.zeros((3, 3))
    t = np.asarray(tris, dtype=float)
    area = 0.5*np.linalg.norm(np.cross(t[:, 1]-t[:, 0], t[:, 2]-t[:, 0]), axis=1)
    s = t.sum(axis=1)
    first = (area[:, None]*s/3).sum(axis=0)
    # Integral over triangle of p p^T = A/12 * (sum_i p_i p_i^T + s s^T)
    second = np.einsum("k,kij->ij", area/12,
                       np.einsum("kai,kaj->kij", t, t) + np.einsum("ki,kj->kij", s, s))
    return float(area.sum()), first, second


def fan(poly):
    return [[poly[0], poly[i], poly[i+1]] for i in range(1, len(poly)-1)]


def tetra_integrals(tris, origin=None):
    t = np.asarray(tris, dtype=float)
    if len(t) == 0:
        return 0.0, np.zeros(3)
    o = np.zeros(3) if origin is None else np.asarray(origin, dtype=float)
    q = t-o
    v = np.einsum("ij,ij->i", q[:, 0], np.cross(q[:, 1], q[:, 2]))/6
    vol = float(v.sum())
    if vol == 0:
        return 0.0, o.copy()
    c = (v[:, None]*q.sum(axis=1)/4).sum(axis=0)/vol + o
    return vol, c


def _finish(volume, cob, cap_area, cap_center, cov, wet, heel, trim, density, cog):
    r = rotation(heel, trim)
    ex, ey, n = r[0], r[1], r[2]
    it = float(ey @ cov @ ey)
    il = float(ex @ cov @ ex)
    bmt, bml = it/volume, il/volume
    kb = float(cob[2])
    g = np.asarray(cog, dtype=float)
    # Restoring arm: positive when buoyancy torque opposes positive heel.
    gz = float((g-cob) @ ey)
    longitudinal_arm = float((cob-g) @ ex)
    return {
        "volume": float(volume),
        "displacement": float(volume*density),
        "lcb": float(cob[0]),
        "tcb": float(cob[1]),
        "vcb": float(cob[2]),
        "waterplane_area": float(cap_area),
        "lcf": float(cap_center[0]),
        "tcf": float(cap_center[1]),
        "i_t": it,
        "i_l": il,
        "bm_t": float(bmt),
        "bm_l": float(bml),
        "kb": kb,
        "km_t": float(kb+bmt),
        "km_l": float(kb+bml),
        "gm_t": float(kb+bmt-g[2]),
        "gm_l": float(kb+bml-g[2]),
        "wetted_surface": float(wet),
        "gz": gz,
        "longitudinal_arm": longitudinal_arm,
    }


def poly_solve(shape, dims, draft, heel=0.0, trim=0.0, density=1025.0, cog=(0, 0, 0.8)):
    faces = polyhedron(shape, dims)
    r = rotation(heel, trim)
    n, h = plane(heel, trim, draft)
    pts = np.array([p for f in faces for p in f])
    scale = max(1.0, float(np.max(np.abs(pts))))
    eps = 1e-12*scale
    dist = pts @ n-h
    if np.max(dist) <= eps or np.min(dist) >= -eps:
        raise ValueError("reference requires a partially immersed body")

    clipped, cap_pts = [], []
    wet = 0.0
    for f in faces:
        c = clip_polygon(f, n, h, eps)
        if len(c) >= 3:
            clipped.extend(fan(c))
            wet += polygon_area(c)
        for p in c:
            if abs(float(n @ p-h)) <= 10*eps:
                if not any(np.linalg.norm(p-q) <= 1e-10*scale for q in cap_pts):
                    cap_pts.append(p)
    if len(cap_pts) < 3:
        raise ValueError("no waterplane polygon")
    cp = np.array(cap_pts)
    center = cp.mean(axis=0)
    ang = np.arctan2((cp-center) @ r[1], (cp-center) @ r[0])
    cp = cp[np.argsort(ang)]
    cap = fan(list(cp))
    vol, cob = tetra_integrals(clipped+cap, origin=center)
    area, first, second = triangle_moments(cap, r[0], r[1])
    fc = first/area
    cov = second-area*np.outer(fc, fc)
    return _finish(vol, cob, area, fc, cov, wet, heel, trim, density, cog)


def ellipsoid_solve(dims, draft, heel=0.0, trim=0.0, density=1025.0, cog=(0, 0, 0.8)):
    a, b, c = dims["length"]/2, dims["beam"]/2, dims["depth"]/2
    axes = np.array([a, b, c], dtype=float)
    center = np.array([0.0, 0.0, c])
    r = rotation(heel, trim)
    n, h = plane(heel, trim, draft)
    m = axes*n
    norm = float(np.linalg.norm(m))
    mhat = m/norm
    s = float((h-n @ center)/norm)
    if not -1 < s < 1:
        raise ValueError("reference requires a partially immersed ellipsoid")

    # Unit ball: integrate circular slices along mhat.
    vu = math.pi*(2/3+s-s**3/3)
    mu = math.pi*(s*s/2-s**4/4-0.25)
    vol = a*b*c*vu
    cob = center+axes*(mhat*(mu/vu))

    helper = np.eye(3)[int(np.argmin(np.abs(mhat)))]
    u = np.cross(mhat, helper)
    u /= np.linalg.norm(u)
    v = np.cross(mhat, u)
    p, q = axes*u, axes*v
    rad2 = 1-s*s
    area = math.pi*rad2*float(np.linalg.norm(np.cross(p, q)))
    fc = center+axes*(s*mhat)
    cov = math.pi*rad2**2/4*float(np.linalg.norm(np.cross(p, q)))*(np.outer(p, p)+np.outer(q, q))

    if math.isclose(a, b, rel_tol=0, abs_tol=1e-14) and math.isclose(a, c, rel_tol=0, abs_tol=1e-14):
        wet = 2*math.pi*a*a*(1+s)
    else:
        # General ellipsoid surface area has no elementary closed form.
        # Use tensor Gauss-Legendre quadrature on the unit-sphere surface.
        x, w = np.polynomial.legendre.leggauss(96)
        ww = (s+1)/2*x+(s-1)/2
        weights = (s+1)/2*w
        na = 192
        alpha = 2*np.pi*np.arange(na)/na
        ring = np.cos(alpha)[:, None]*u+np.sin(alpha)[:, None]*v
        qq = ww[:, None, None]*mhat+np.sqrt(np.maximum(0, 1-ww**2))[:, None, None]*ring[None, :, :]
        jac = np.sqrt((b*c*qq[..., 0])**2+(c*a*qq[..., 1])**2+(a*b*qq[..., 2])**2)
        wet = float(np.sum(weights[:, None]*jac)*(2*np.pi/na))
    return _finish(vol, cob, area, fc, cov, wet, heel, trim, density, cog)


def closed_form_upright(shape, dims, draft, density=1025.0, cog=(0, 0, 0.8)):
    """Elementary upright formulas, independent of polytope clipping."""
    L, B, D = dims["length"], dims["beam"], dims["depth"]
    T = draft
    if shape == "barge":
        aw = L*B
        vol = aw*T
        lcb = lcf = 0.0
        vcb = T/2
        it, il = L*B**3/12, B*L**3/12
        wet = L*B+2*(L+B)*T
    elif shape == "wedge":
        aw = L*B/2
        vol = aw*T
        lcb = lcf = -L/6
        vcb = T/2
        it, il = L*B**3/48, B*L**3/36
        wet = L*B/2+B*T+2*T*math.hypot(L, B/2)
    elif shape == "vwedge":
        width = B*T/D
        aw = L*width
        vol = L*width*T/2
        lcb = lcf = 0.0
        vcb = 2*T/3
        it, il = L*width**3/12, width*L**3/12
        wet = 2*L*math.hypot(T, width/2)+width*T
    else:
        return None
    cov = np.diag([il, it, 0.0])
    return _finish(vol, np.array([lcb, 0.0, vcb]), aw, np.array([lcf, 0.0, T]),
                   cov, wet, 0.0, 0.0, density, cog)


def solve(shape, dims, draft, heel=0.0, trim=0.0, density=1025.0, cog=(0.0, 0.0, 0.8)):
    if shape == "ellipsoid":
        return ellipsoid_solve(dims, draft, heel, trim, density, cog)
    if heel == 0 and trim == 0:
        if not 0 < draft < dims["depth"]:
            raise ValueError("reference requires a partially immersed body")
        return closed_form_upright(shape, dims, draft, density, cog)
    return poly_solve(shape, dims, draft, heel, trim, density, cog)


def support_range(shape, dims, heel=0.0, trim=0.0):
    n, _ = plane(heel, trim, 0.0)
    if shape == "ellipsoid":
        axes = np.array([dims["length"]/2, dims["beam"]/2, dims["depth"]/2])
        c = n[2]*axes[2]
        rad = np.linalg.norm(axes*n)
        lo, hi = c-rad, c+rad
    else:
        pts = np.array([p for f in polyhedron(shape, dims) for p in f])
        lo, hi = float(np.min(pts @ n)), float(np.max(pts @ n))
    return float(lo/n[2]), float(hi/n[2])


def constant_volume(shape, dims, target_volume, heel=0.0, trim=0.0,
                    density=1025.0, cog=(0.0, 0.0, 0.8)):
    """Find the waterline at fixed heel/trim enclosing target_volume."""
    lo, hi = support_range(shape, dims, heel, trim)
    span = hi-lo
    lo += span*1e-10
    hi -= span*1e-10
    for _ in range(100):
        mid = (lo+hi)/2
        res = solve(shape, dims, mid, heel, trim, density, cog)
        if res["volume"] < target_volume:
            lo = mid
        else:
            hi = mid
        if hi-lo < 1e-13*max(1.0, span):
            break
    draft = (lo+hi)/2
    res = solve(shape, dims, draft, heel, trim, density, cog)
    if abs(res["volume"]-target_volume) > 1e-6*max(1.0, abs(target_volume)):
        raise ValueError(
            f"target volume {target_volume} m^3 is not achievable; reached {res['volume']} m^3")
    return draft, res


def barge_wall_sided_gz(dims, draft, heel, kg):
    """Wall-sided barge formula; valid before bilge emergence or deck immersion."""
    p = math.radians(heel)
    bm = dims["beam"]**2/(12*draft)
    gm = draft/2+bm-kg
    return math.sin(p)*(gm+0.5*bm*math.tan(p)**2)
