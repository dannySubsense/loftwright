"""Bow radius rails on the already-faired default hull.

The bow is defined by radius anchors along the stem edge. ``R(t)`` between
anchors is a Fritsch-Carlson PCHIP interpolant, so a non-decreasing anchor
list stays non-decreasing and does not overshoot. At each station the
rolling-ball setback follows from ``R`` and the local included angle between
the port and starboard faces:

    setback = R / tan(included_angle / 2)

The contact is then solved on the NURBS surface. The rails are a result of
the radius. This module does not trim the hull and does not build the rolled
stem. That preview is made in Rhino by ``LoftwrightBowRadius``.

Anchor defaults are construction choices, not precedent measurements.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import rhino3dm as rhino

from loftwright.domain.hull import HullParameters
from loftwright.hull.nurbs import evaluate_surface, interpolate_curve, pchip_slopes

BOW_METHOD_LOFT = "loft"
BOW_METHOD_RADIUS = "radius"

RAIL_SAMPLES = 81
REPORT_HEIGHTS = 10
SURFACE_TOL_M = 1.0e-6
SETBACK_TOL_M = 1.0e-4
ANGLE_STEP_M = 0.001

ANCHOR_NOTE = (
    "Default anchors: R = 0 at the forefoot end of the stem, rising to 0.040 m "
    "at the sheer. A few centimetres is a small rolled stem. These are "
    "construction defaults, not precedent measurements."
)


@dataclass(frozen=True)
class RadiusAnchor:
    t: float
    radius_m: float
    point: np.ndarray
    z_m: float


@dataclass(frozen=True)
class RadiusSample:
    t: float
    z_m: float
    radius_m: float
    included_angle_deg: float
    waterline_half_entry_deg: float
    setback_m: float
    port_point: np.ndarray
    starboard_point: np.ndarray
    port_uv: tuple[float, float]
    starboard_uv: tuple[float, float]


@dataclass(frozen=True)
class BowRadiusResult:
    anchors: tuple[RadiusAnchor, ...]
    samples: tuple[RadiusSample, ...]
    report: tuple[RadiusSample, ...]
    rail_port: np.ndarray
    rail_starboard: np.ndarray
    rail_uv_port: np.ndarray
    rail_uv_starboard: np.ndarray
    stem_curve: np.ndarray
    rail_nurbs_port: rhino.NurbsCurve
    rail_nurbs_starboard: rhino.NurbsCurve
    stem_nurbs: rhino.NurbsCurve
    max_surface_distance_m: float
    max_setback_drop_m: float
    setback_monotone: bool
    stem_length_m: float
    loa_m: float
    note: str


def _as_xyz(point: rhino.Point3d) -> np.ndarray:
    return np.array([float(point.X), float(point.Y), float(point.Z)], dtype=np.float64)


def _as_vec(vector: rhino.Vector3d) -> np.ndarray:
    return np.array([float(vector.X), float(vector.Y), float(vector.Z)], dtype=np.float64)


class _HullSurface:
    """NURBS evaluator for one hull side."""

    def __init__(self, surface: rhino.NurbsSurface, side: int) -> None:
        self.surface = surface
        self.side = 1 if side >= 0 else -1
        self._u_domain = surface.Domain(0)
        self._v_domain = surface.Domain(1)

    def evaluate(self, u: float, v: float, n: int = 0) -> tuple[np.ndarray, list[np.ndarray]]:
        uu = self._u_domain.ParameterAt(float(np.clip(u, 0.0, 1.0)))
        vv = self._v_domain.ParameterAt(float(np.clip(v, 0.0, 1.0)))
        ok, point, ders = self.surface.Evaluate(uu, vv, n)
        if not ok:
            raise RuntimeError(f"surface evaluate failed at ({u}, {v})")
        derivatives = [_as_vec(item) for item in ders] if n > 0 else []
        return _as_xyz(point), derivatives

    def closest_distance(
        self,
        point: np.ndarray,
        seed: tuple[float, float] | None = None,
    ) -> float:
        """Distance from a point to the surface, by a coarse search and Newton."""
        target = np.asarray(point, dtype=np.float64)
        seeds: list[tuple[float, float, float]] = []
        if seed is not None:
            sample, _ = self.evaluate(float(seed[0]), float(seed[1]), 0)
            seeds.append((float(np.linalg.norm(sample - target)), float(seed[0]), float(seed[1])))
        for u in np.linspace(0.80, 1.0, 81):
            for v in np.linspace(0.0, 1.0, 41):
                sample, _ = self.evaluate(float(u), float(v), 0)
                seeds.append((float(np.linalg.norm(sample - target)), float(u), float(v)))
        seeds.sort(key=lambda item: item[0])
        best = seeds[0][0]
        for _, u0, v0 in seeds[:8]:
            u, v = u0, v0
            for _ in range(25):
                sample, ders = self.evaluate(u, v, 1)
                residual = sample - target
                dist = float(np.linalg.norm(residual))
                if dist < best:
                    best = dist
                su, sv = ders[0], ders[1]
                gram = np.array(
                    [[float(su @ su), float(su @ sv)], [float(sv @ su), float(sv @ sv)]],
                    dtype=np.float64,
                )
                rhs = -np.array([float(su @ residual), float(sv @ residual)], dtype=np.float64)
                try:
                    step = np.linalg.solve(gram, rhs)
                except np.linalg.LinAlgError:
                    break
                scale = 1.0
                improved = False
                for _ in range(8):
                    cand_u = float(np.clip(u + scale * step[0], 0.0, 1.0))
                    cand_v = float(np.clip(v + scale * step[1], 0.0, 1.0))
                    cand, _ = self.evaluate(cand_u, cand_v, 0)
                    cand_dist = float(np.linalg.norm(cand - target))
                    if cand_dist <= dist:
                        u, v = cand_u, cand_v
                        improved = True
                        if cand_dist < best:
                            best = cand_dist
                        break
                    scale *= 0.5
                if not improved or float(np.linalg.norm(step)) < 1e-14:
                    break
        return float(best)


def pchip_radius(anchors: tuple[tuple[float, float], ...], t: float) -> float:
    """Evaluate the PCHIP radius law at normalised stem station t."""
    ts = np.array([item[0] for item in anchors], dtype=np.float64)
    rs = np.array([item[1] for item in anchors], dtype=np.float64)
    slopes = pchip_slopes(ts, rs)
    t = float(t)
    if t <= float(ts[0]):
        return float(rs[0])
    if t >= float(ts[-1]):
        return float(rs[-1])
    index = int(np.searchsorted(ts, t) - 1)
    h = float(ts[index + 1] - ts[index])
    s = (t - float(ts[index])) / h
    h00 = 2.0 * s**3 - 3.0 * s**2 + 1.0
    h10 = s**3 - 2.0 * s**2 + s
    h01 = -2.0 * s**3 + 3.0 * s**2
    h11 = s**3 - s**2
    return float(
        h00 * rs[index]
        + h10 * h * slopes[index]
        + h01 * rs[index + 1]
        + h11 * h * slopes[index + 1]
    )


def rolling_ball_setback_m(radius_m: float, included_angle_deg: float) -> float:
    """Setback from the stem implied by radius and the included face angle."""
    radius = float(radius_m)
    if radius <= 0.0:
        return 0.0
    angle = float(included_angle_deg)
    if angle <= 0.5 or angle >= 179.99:
        raise RuntimeError(
            f"included angle {angle:.3f} deg cannot support a rolling-ball setback"
        )
    half = np.deg2rad(0.5 * angle)
    return float(radius / np.tan(half))


class _StemEdge:
    """Port stem edge, parameterised by normalised arc length from the forefoot."""

    def __init__(self, port: _HullSurface, z_start: float) -> None:
        self.port = port
        us = np.linspace(0.70, 1.0, 1201)
        points = np.array([port.evaluate(float(u), 0.0, 0)[0] for u in us], dtype=np.float64)
        # Forefoot end: first station at or above the requested start height,
        # walking forward from the keel.
        start = 0
        for index, point in enumerate(points):
            if float(point[2]) >= float(z_start) - 1e-9:
                start = index
                break
        self.us = us[start:]
        self.points = points[start:]
        steps = np.linalg.norm(np.diff(self.points, axis=0), axis=1)
        self.arc = np.concatenate([[0.0], np.cumsum(steps)])
        self.length = float(self.arc[-1])
        if self.length <= 1e-6:
            raise RuntimeError("stem edge is too short to place radius anchors")

    def u_at_t(self, t: float) -> float:
        station = float(np.clip(t, 0.0, 1.0)) * self.length
        return float(np.interp(station, self.arc, self.us))

    def point_at_t(self, t: float) -> np.ndarray:
        u = self.u_at_t(t)
        point, _ = self.port.evaluate(u, 0.0, 0)
        return point


def _section_point_at_girth(
    surface: _HullSurface,
    u: float,
    girth: float,
) -> tuple[np.ndarray, float]:
    """Point on the constant-u section at this surface distance from the stem edge."""
    target = float(girth)
    stem, _ = surface.evaluate(float(u), 0.0, 0)
    if target <= 1e-12:
        return stem, 0.0
    samples_v = np.linspace(0.0, 1.0, 801)
    previous = stem
    travelled = 0.0
    previous_v = 0.0
    for v in samples_v[1:]:
        point, _ = surface.evaluate(float(u), float(v), 0)
        step = float(np.linalg.norm(point - previous))
        if travelled + step >= target and step > 1e-14:
            fraction = (target - travelled) / step
            v_hit = previous_v + fraction * (float(v) - previous_v)
            # Refine onto the surface at the interpolated parameter, then
            # correct the parameter so the arc length matches.
            return _refine_section_girth(surface, float(u), target, v_hit)
        travelled += step
        previous = point
        previous_v = float(v)
    raise RuntimeError(
        f"section at u={u:.4f} is shorter than rolling-ball setback {target:.6f} m"
    )


def _section_girth(surface: _HullSurface, u: float, v_end: float) -> float:
    samples = [surface.evaluate(float(u), 0.0, 0)[0]]
    count = max(8, int(np.ceil(float(v_end) * 400.0)) + 1)
    for v in np.linspace(0.0, float(v_end), count)[1:]:
        samples.append(surface.evaluate(float(u), float(v), 0)[0])
    points = np.vstack(samples)
    return float(np.sum(np.linalg.norm(np.diff(points, axis=0), axis=1)))


def _refine_section_girth(
    surface: _HullSurface,
    u: float,
    target: float,
    v_guess: float,
) -> tuple[np.ndarray, float]:
    lo = 0.0
    hi = 1.0
    v = float(np.clip(v_guess, 0.0, 1.0))
    for _ in range(40):
        girth = _section_girth(surface, u, v)
        if abs(girth - target) <= 1e-9:
            point, _ = surface.evaluate(u, v, 0)
            return point, v
        if girth < target:
            lo = v
        else:
            hi = v
        v = 0.5 * (lo + hi)
        if hi - lo < 1e-12:
            break
    point, _ = surface.evaluate(u, v, 0)
    girth = _section_girth(surface, u, v)
    if abs(girth - target) > 1e-6:
        raise RuntimeError(
            f"section girth solve missed {target:.6f} m; reached {girth:.6f} m"
        )
    return point, v


def _sheer_point_at_girth(surface: _HullSurface, girth: float) -> tuple[np.ndarray, float, float]:
    """Sheer-edge point at this surface distance aft of the stem head."""
    target = float(girth)
    head, _ = surface.evaluate(1.0, 1.0, 0)
    if target <= 1e-12:
        return head, 1.0, 1.0
    previous = head
    travelled = 0.0
    previous_u = 1.0
    for u in np.linspace(1.0, 0.80, 401)[1:]:
        point, _ = surface.evaluate(float(u), 1.0, 0)
        step = float(np.linalg.norm(point - previous))
        if travelled + step >= target and step > 1e-14:
            fraction = (target - travelled) / step
            u_hit = previous_u + fraction * (float(u) - previous_u)
            point, _ = surface.evaluate(u_hit, 1.0, 0)
            return point, float(u_hit), 1.0
        travelled += step
        previous = point
        previous_u = float(u)
    raise RuntimeError(f"sheer edge is shorter than rolling-ball setback {target:.6f} m")


def _face_direction(surface: _HullSurface, u: float, v: float) -> np.ndarray | None:
    point, ders = surface.evaluate(u, v, 1)
    tangent = ders[0]
    norm_t = float(np.linalg.norm(tangent))
    if norm_t < 1e-12:
        # At the sheer head the u derivative can vanish. Use the stem direction
        # from a nearby station.
        ahead, ahead_ders = surface.evaluate(max(0.0, u - 1e-3), 0.0, 1)
        tangent = ahead_ders[0]
        norm_t = float(np.linalg.norm(tangent))
        if norm_t < 1e-12:
            return None
    tangent = tangent / norm_t
    direction = ders[1] - float(ders[1] @ tangent) * tangent
    if surface.side * float(direction[1]) < 0.0:
        direction = -direction
    norm = float(np.linalg.norm(direction))
    if norm < 1e-8:
        return None
    return direction / norm


def included_angle_deg(port: _HullSurface, starboard: _HullSurface, u: float) -> float:
    """Included angle between the port and starboard faces at this stem station."""
    face_angle = _face_direction_angle(port, starboard, u)
    if face_angle is not None and 20.0 <= face_angle <= 179.5:
        return face_angle
    return _normal_included_angle(port, starboard, u)


def _face_direction_angle(port: _HullSurface, starboard: _HullSurface, u: float) -> float | None:
    port_dir = None
    star_dir = None
    for girth in (0.0, ANGLE_STEP_M, 0.002, 0.004):
        try:
            _, v_port = _section_point_at_girth(port, u, girth) if girth > 0.0 else (None, 0.0)
            _, v_star = (
                _section_point_at_girth(starboard, u, girth) if girth > 0.0 else (None, 0.0)
            )
        except RuntimeError:
            continue
        port_dir = _face_direction(port, u, float(v_port))
        star_dir = _face_direction(starboard, u, float(v_star))
        if port_dir is not None and star_dir is not None:
            break
    if port_dir is None or star_dir is None:
        return None
    cosine = float(np.clip(np.dot(port_dir, star_dir), -1.0, 1.0))
    return float(np.rad2deg(np.arccos(cosine)))


def _normal_included_angle(port: _HullSurface, starboard: _HullSurface, u: float) -> float:
    """Included face angle from outward normals, used when the face derivative fails."""
    try:
        _, v_port = _section_point_at_girth(port, u, ANGLE_STEP_M)
        _, v_star = _section_point_at_girth(starboard, u, ANGLE_STEP_M)
    except RuntimeError:
        v_port = 0.0
        v_star = 0.0
    _, port_ders = port.evaluate(u, float(v_port), 1)
    _, star_ders = starboard.evaluate(u, float(v_star), 1)
    port_normal = np.cross(port_ders[0], port_ders[1])
    star_normal = np.cross(star_ders[0], star_ders[1])
    if float(np.linalg.norm(port_normal)) < 1e-12 or float(np.linalg.norm(star_normal)) < 1e-12:
        raise RuntimeError(f"cannot measure the included face angle at u={u:.4f}")
    port_normal = port_normal / float(np.linalg.norm(port_normal))
    star_normal = star_normal / float(np.linalg.norm(star_normal))
    if float(port_normal[1]) < 0.0:
        port_normal = -port_normal
    if float(star_normal[1]) > 0.0:
        star_normal = -star_normal
    cosine = float(np.clip(np.dot(port_normal, star_normal), -1.0, 1.0))
    return 180.0 - float(np.rad2deg(np.arccos(cosine)))


def waterline_half_entry_deg(port: _HullSurface, z: float, girth_m: float = 0.020) -> float:
    """Half-angle between the waterline tangent and the centreplane, at the stem.

    The trace follows the constant-z curve on the port surface. The angle is
    measured from the chord over the first ``girth_m`` of that curve.
    """
    z = float(z)
    target = float(girth_m)
    sheer_z = float(port.evaluate(1.0, 1.0, 0)[0][2])
    if z >= sheer_z - 0.002:
        head = port.evaluate(1.0, 1.0, 0)[0]
        aft = port.evaluate(0.995, 1.0, 0)[0]
        delta = aft - head
        return float(np.degrees(np.arctan2(abs(float(delta[1])), abs(float(delta[0])))))
    # Stem station at this height, from the v=0 edge.
    lo, hi = 0.70, 1.0
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        if float(port.evaluate(mid, 0.0, 0)[0][2]) < z:
            lo = mid
        else:
            hi = mid
    u = 0.5 * (lo + hi)
    v = 0.0
    point = port.evaluate(u, v, 0)[0]
    stem = point.copy()
    travelled = 0.0
    for _ in range(800):
        _, ders = port.evaluate(u, v, 1)
        su, sv = ders
        du, dv = float(sv[2]), float(-su[2])
        tangent = su * du + sv * dv
        norm = float(np.linalg.norm(tangent))
        step = 0.0004
        if norm < 1e-10:
            u = float(np.clip(u - 0.0003, 0.0, 1.0))
        else:
            du, dv = du / norm * step, dv / norm * step
            moved = su * du + sv * dv
            if float(moved[1]) < 0.0:
                du, dv = -du, -dv
            u = float(np.clip(u + du, 0.0, 1.0))
            v = float(np.clip(v + dv, 0.0, 1.0))
        solved = _waterline_point_near(port, u, z, point)
        if solved is None:
            break
        nxt, v, ders = solved
        jump = float(np.linalg.norm(nxt - point))
        if jump > 0.008 or jump < 1e-8:
            # The stem band is degenerate in v. Step aft in u and keep the
            # waterline crossing nearest the previous point.
            found = None
            for du in (-0.0002, -0.0005, -0.001, -0.002, 0.0002):
                trial_u = float(np.clip(u + du, 0.0, 1.0))
                trial = _waterline_point_near(port, trial_u, z, point)
                if trial is None:
                    continue
                trial_jump = float(np.linalg.norm(trial[0] - point))
                if 1e-7 < trial_jump <= 0.008 and float(trial[0][1]) + 1e-6 >= float(point[1]):
                    found = (trial_u, trial[1], trial[0], trial[2])
                    break
            if found is None:
                break
            u, v, nxt, ders = found
            jump = float(np.linalg.norm(nxt - point))
        travelled += jump
        point = nxt
        if travelled >= target:
            tangent = _waterline_tangent(ders)
            if tangent is not None:
                return float(np.degrees(np.arctan2(abs(float(tangent[1])), abs(float(tangent[0])))))
            break
    delta = point - stem
    if travelled < 0.008 or float(np.linalg.norm(delta[:2])) < 1e-6:
        raise RuntimeError(f"waterline at z={z:.4f} did not leave the stem")
    return float(np.degrees(np.arctan2(abs(float(delta[1])), abs(float(delta[0])))))


def _waterline_tangent(ders: list[np.ndarray]) -> np.ndarray | None:
    su, sv = ders
    du, dv = float(sv[2]), float(-su[2])
    tangent = su * du + sv * dv
    if float(np.linalg.norm(tangent)) < 1e-10:
        return None
    return tangent


def _waterline_point_near(
    port: _HullSurface,
    u: float,
    z: float,
    previous: np.ndarray,
) -> tuple[np.ndarray, float, list[np.ndarray]] | None:
    best = None
    prev_v = 0.0
    prev_p = port.evaluate(u, 0.0, 0)[0]
    for v in np.linspace(0.0, 1.0, 161)[1:]:
        point = port.evaluate(u, float(v), 0)[0]
        if (float(prev_p[2]) - z) * (float(point[2]) - z) <= 0.0 and abs(float(point[2]) - float(prev_p[2])) > 1e-14:
            frac = (z - float(prev_p[2])) / (float(point[2]) - float(prev_p[2]))
            v_hit = prev_v + frac * (float(v) - prev_v)
            hit, ders = port.evaluate(u, v_hit, 1)
            dist = float(np.linalg.norm(hit - previous))
            if best is None or dist < best[0]:
                best = (dist, hit, v_hit, ders)
        prev_v = float(v)
        prev_p = point
    if best is None:
        return None
    return best[1], best[2], best[3]


def _bridge_failed_angles(angles: list[float]) -> list[float]:
    """Replace a collapsed face-angle reading with the neighbouring valid angles."""
    fixed = list(angles)
    valid = [20.0 <= angle <= 179.5 for angle in fixed]
    if not any(valid):
        raise RuntimeError("no station has a usable included face angle")
    for index, ok in enumerate(valid):
        if ok:
            continue
        left = index - 1
        while left >= 0 and not valid[left]:
            left -= 1
        right = index + 1
        while right < len(fixed) and not valid[right]:
            right += 1
        if left < 0:
            fixed[index] = fixed[right]
        elif right >= len(fixed):
            fixed[index] = fixed[left]
        else:
            span = right - left
            fixed[index] = fixed[left] + (fixed[right] - fixed[left]) * (index - left) / span
    return fixed


def _contact_at(
    port: _HullSurface,
    starboard: _HullSurface,
    stem: _StemEdge,
    t: float,
    radius_m: float,
    angle: float,
) -> RadiusSample:
    u = stem.u_at_t(t)
    stem_point = stem.point_at_t(t)
    setback = rolling_ball_setback_m(radius_m, angle)
    if abs(t - 1.0) <= 1e-12 or u >= 1.0 - 1e-8:
        port_point, port_u, port_v = _sheer_point_at_girth(port, setback)
        star_point, star_u, star_v = _sheer_point_at_girth(starboard, setback)
    else:
        port_point, port_v = _section_point_at_girth(port, u, setback)
        star_point, star_v = _section_point_at_girth(starboard, u, setback)
        port_u = u
        star_u = u
    return RadiusSample(
        t=float(t),
        z_m=float(stem_point[2]),
        radius_m=float(radius_m),
        included_angle_deg=float(angle),
        waterline_half_entry_deg=float("nan"),
        setback_m=float(setback),
        port_point=port_point,
        starboard_point=star_point,
        port_uv=(float(port_u), float(port_v)),
        starboard_uv=(float(star_u), float(star_v)),
    )


def _nurbs_curve_from_points(points: np.ndarray) -> rhino.NurbsCurve:
    samples = np.asarray(points, dtype=np.float64)
    if len(samples) < 4:
        raise RuntimeError("a rail curve needs at least four points")
    controls, knots = interpolate_curve(samples)
    packed = [
        rhino.Point3d(float(point[0]), float(point[1]), float(point[2]))
        for point in controls
    ]
    curve = rhino.NurbsCurve.Create(False, 3, packed)
    if curve is None:
        raise RuntimeError("rhino3dm failed to allocate a NurbsCurve")
    if curve.Knots.Count != len(knots) - 2:
        raise RuntimeError("unexpected NurbsCurve knot count")
    for i in range(curve.Knots.Count):
        curve.Knots[i] = float(knots[i + 1])
    if not curve.IsValid:
        raise RuntimeError(f"rail NURBS curve is invalid: {curve.IsValidWithLog()}")
    return curve


def _report_samples(samples: tuple[RadiusSample, ...], port: _HullSurface) -> tuple[RadiusSample, ...]:
    zs = np.array([sample.z_m for sample in samples], dtype=np.float64)
    targets = np.linspace(float(zs[0]), float(zs[-1]), REPORT_HEIGHTS)
    chosen: list[RadiusSample] = []
    for z in targets:
        index = int(np.argmin(np.abs(zs - z)))
        sample = samples[index]
        try:
            half = waterline_half_entry_deg(port, sample.z_m)
        except RuntimeError:
            half = float("nan")
        chosen.append(
            RadiusSample(
                t=sample.t,
                z_m=sample.z_m,
                radius_m=sample.radius_m,
                included_angle_deg=sample.included_angle_deg,
                waterline_half_entry_deg=half,
                setback_m=sample.setback_m,
                port_point=sample.port_point,
                starboard_point=sample.starboard_point,
                port_uv=sample.port_uv,
                starboard_uv=sample.starboard_uv,
            )
        )
    return tuple(chosen)


def apply_bow_radius(
    params: HullParameters,
    port_surface: rhino.NurbsSurface,
    starboard_surface: rhino.NurbsSurface,
) -> BowRadiusResult:
    """Build on-surface rolling-ball rails from the radius anchors."""
    if params.experimental_forefoot:
        raise ValueError("bow radius cannot be combined with experimental_forefoot")
    port = _HullSurface(port_surface, 1)
    starboard = _HullSurface(starboard_surface, -1)
    stem = _StemEdge(port, -float(params.forefoot_depth_m))
    anchors = tuple(
        RadiusAnchor(
            t=float(t),
            radius_m=float(radius),
            point=np.array(
                [float(stem.point_at_t(t)[0]), 0.0, float(stem.point_at_t(t)[2])],
                dtype=np.float64,
            ),
            z_m=float(stem.point_at_t(t)[2]),
        )
        for t, radius in params.bow_radius_anchors
    )
    stations = [float(t) for t in np.linspace(0.0, 1.0, RAIL_SAMPLES)]
    angles = []
    for t in stations:
        u = min(stem.u_at_t(t), 0.988)
        angles.append(included_angle_deg(port, starboard, u))
    angles = _bridge_failed_angles(angles)
    samples = tuple(
        _contact_at(
            port,
            starboard,
            stem,
            t,
            pchip_radius(params.bow_radius_anchors, t),
            angle,
        )
        for t, angle in zip(stations, angles)
    )
    rail_port = np.vstack([sample.port_point for sample in samples])
    rail_starboard = np.vstack([sample.starboard_point for sample in samples])
    rail_uv_port = np.array([sample.port_uv for sample in samples], dtype=np.float64)
    rail_uv_starboard = np.array([sample.starboard_uv for sample in samples], dtype=np.float64)
    surface_distance = 0.0
    for sample in samples:
        surface_distance = max(
            surface_distance,
            port.closest_distance(sample.port_point, sample.port_uv),
            starboard.closest_distance(sample.starboard_point, sample.starboard_uv),
        )
    if surface_distance > SURFACE_TOL_M:
        raise RuntimeError(
            f"bow-radius rail leaves the hull surface by {surface_distance:.6e} m"
        )
    running = float(samples[0].setback_m)
    max_drop = 0.0
    for sample in samples:
        running = max(running, float(sample.setback_m))
        max_drop = max(max_drop, running - float(sample.setback_m))
    stem_curve = np.array(
        [
            [float(stem.point_at_t(float(t))[0]), 0.0, float(stem.point_at_t(float(t))[2])]
            for t in np.linspace(0.0, 1.0, RAIL_SAMPLES)
        ],
        dtype=np.float64,
    )
    stem_curve[-1, 0] = float(params.loa_m)
    return BowRadiusResult(
        anchors=anchors,
        samples=samples,
        report=_report_samples(samples, port),
        rail_port=rail_port,
        rail_starboard=rail_starboard,
        rail_uv_port=rail_uv_port,
        rail_uv_starboard=rail_uv_starboard,
        stem_curve=stem_curve,
        rail_nurbs_port=_nurbs_curve_from_points(rail_port),
        rail_nurbs_starboard=_nurbs_curve_from_points(rail_starboard),
        stem_nurbs=_nurbs_curve_from_points(stem_curve),
        max_surface_distance_m=float(surface_distance),
        max_setback_drop_m=float(max_drop),
        setback_monotone=bool(max_drop <= SETBACK_TOL_M),
        stem_length_m=float(stem.length),
        loa_m=float(params.loa_m),
        note=ANCHOR_NOTE,
    )


def sample_untrimmed_point(surface: rhino.NurbsSurface, u: float, v: float) -> np.ndarray:
    """Evaluate the original hull. Used by the outside-the-rail identity gate."""
    return evaluate_surface(surface, float(u), float(v))


def bow_radius_export_payload(result: BowRadiusResult) -> dict[str, object]:
    """Rail samples for the headless contract test."""
    return {
        "loa_m": float(result.loa_m),
        "stem_length_m": float(result.stem_length_m),
        "max_rail_surface_distance_m": float(result.max_surface_distance_m),
        "max_setback_drop_m": float(result.max_setback_drop_m),
        "setback_monotone": bool(result.setback_monotone),
        "anchors": [
            {"t": anchor.t, "radius_m": anchor.radius_m, "z_m": anchor.z_m}
            for anchor in result.anchors
        ],
        "report": [
            {
                "t": sample.t,
                "z_m": sample.z_m,
                "radius_m": sample.radius_m,
                "included_angle_deg": sample.included_angle_deg,
                "waterline_half_entry_deg": sample.waterline_half_entry_deg,
                "setback_m": sample.setback_m,
            }
            for sample in result.report
        ],
        "rail_port": result.rail_port.tolist(),
        "setback_m": [float(sample.setback_m) for sample in result.samples],
        "stem_head": [
            float(result.stem_curve[-1, 0]),
            0.0,
            float(result.stem_curve[-1, 2]),
        ],
    }


def _uv_curve(uv: np.ndarray) -> rhino.NurbsCurve:
    points = np.column_stack([uv[:, 0], uv[:, 1], np.zeros(len(uv))])
    return _nurbs_curve_from_points(points)


def write_bow_radius_layers(path, surfaces: dict, result: BowRadiusResult) -> None:
    """Write rails, anchors, and the locked reference hull. Does not trim."""
    from pathlib import Path

    from loftwright.hull.generator import (
        _ensure_layer,
        _stable_uuid,
        canonicalize_3dm_bytes,
    )

    path = Path(path)
    model = rhino.File3dm.Read(str(path))
    if model is None:
        raise RuntimeError(f"rhino3dm failed to reload {path}")

    def add_surface(surface, name: str, layer: str, *, locked: bool = False) -> None:
        attrs = rhino.ObjectAttributes()
        attrs.Name = name
        attrs.ObjectId = _stable_uuid(f"object/{name}")
        attrs.LayerIndex = _ensure_layer(model, layer)
        if locked:
            attrs.Mode = rhino.ObjectMode.Locked
        model.Objects.AddSurface(surface, attrs)

    def add_curve(curve, name: str, layer: str) -> None:
        attrs = rhino.ObjectAttributes()
        attrs.Name = name
        attrs.ObjectId = _stable_uuid(f"object/{name}")
        attrs.LayerIndex = _ensure_layer(model, layer)
        model.Objects.AddCurve(curve, attrs)

    def add_point(point: np.ndarray, name: str, layer: str, text: str) -> None:
        attrs = rhino.ObjectAttributes()
        attrs.Name = name
        attrs.ObjectId = _stable_uuid(f"object/{name}")
        attrs.LayerIndex = _ensure_layer(model, layer)
        attrs.SetUserString("bow_radius", text)
        model.Objects.AddPoint(
            rhino.Point3d(float(point[0]), float(point[1]), float(point[2])),
            attrs,
        )

    add_curve(result.rail_nurbs_port, "Port radius rail", "bow::rails")
    add_curve(result.rail_nurbs_starboard, "Starboard radius rail", "bow::rails")
    add_curve(_uv_curve(result.rail_uv_port), "Port radius rail UV", "bow::rails")
    add_curve(_uv_curve(result.rail_uv_starboard), "Starboard radius rail UV", "bow::rails")
    add_curve(result.stem_nurbs, "Stem edge", "bow::rails")
    for index, anchor in enumerate(result.anchors):
        text = f"t={anchor.t:.6f};R={anchor.radius_m:.6f};z={anchor.z_m:.6f}"
        add_point(anchor.point, f"Radius anchor {index}", "bow::anchors", text)
    add_surface(surfaces["port"], "Reference port hull", "bow::reference_hull", locked=True)
    add_surface(surfaces["starboard"], "Reference starboard hull", "bow::reference_hull", locked=True)
    for index in range(model.Layers.Count):
        if model.Layers[index].Name == "bow::reference_hull":
            model.Layers[index].IsLocked = True
    if not model.Write(str(path), 8):
        raise RuntimeError(f"failed to write {path}")
    path.write_bytes(canonicalize_3dm_bytes(path.read_bytes()))
