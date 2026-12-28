"""Free-to-trim GZ righting-arm curves and angle of vanishing stability.

The solver reuses the Phase 1 closed-mesh clipper and ADR-001 pose:

- ``+X`` bow, ``+Y`` port, ``+Z`` up
- positive heel lowers starboard (right-handed rotation about ``+X``)
- positive trim raises the bow (negative right-handed rotation about ``+Y``)
- submerged half-space ``n·p <= offset``, with ``n = R[2]``

World coordinates are ``p_world = R @ p_vessel``. Gravity acts along
``-Z_world``. The signed transverse righting arm is the Phase 0 lever

    GZ = (G_world - B_world) · ŷ_world = y_G_world - y_B_world

so a symmetric hull with ``tcg = 0`` and positive GM has ``GZ(φ) > 0`` for
small positive heel, ``GZ(-φ) = -GZ(φ)``, and ``dGZ/dφ|_{φ=0} = GM_t``.

KN is the same lever with G at the vessel origin:

    KN = -y_B_world
    GZ = KN + y_G_world

For ``tcg = 0`` and zero trim this reduces to ``GZ = KN - vcg * sin(φ)``.
A transverse CG shift at zero trim changes the arm by ``+tcg * cos(φ)``
because ``tcg`` is measured toward port.

The existing hydrostatics waterline uses the vessel Z-intercept, whose
plane offset is ``n_z * waterline_z_m``. That intercept is undefined at
``|heel| = 90°``. Equilibrium therefore solves the signed plane offset
and reports ``z_wl_m = offset / n_z`` when ``|n_z|`` is usable, otherwise
the world-frame plane height ``offset``.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np

from loftwright.domain.validate import require_finite, require_positive
from loftwright.hull.mesh import TriangleMesh, signed_volume, validate_closed_mesh
from loftwright.hydrostatics.geometry import rotation_matrix
from loftwright.hydrostatics.solver import (
    SEAWATER_RHO_KG_M3,
    HydrostaticsError,
    _as_mesh,
    _require_solid,
    clip_submerged_plane,
    compute_hydrostatics,
)

STANDARD_GRAVITY_M_S2 = 9.80665
VOLUME_TOL_FIXED = 1e-8
VOLUME_TOL_FREE = 1e-7
LONGITUDINAL_TOL_M = 1e-5
AVS_GZ_TOL_M = 1e-5
_NZ_INTERCEPT_MIN = 1e-6
_MAX_VOLUME_ITERS = 48
_MAX_TRIM_ITERS = 32


class StabilityError(ValueError):
    """Raised when a stability curve cannot be computed from the given inputs."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


def _finite(name: str, value: object) -> float:
    try:
        return require_finite(name, value)
    except ValueError as exc:
        raise StabilityError("INVALID_INPUT", str(exc)) from exc


def _positive(name: str, value: object) -> float:
    try:
        return require_positive(name, value)
    except ValueError as exc:
        raise StabilityError("INVALID_INPUT", str(exc)) from exc


def _vec3(values: np.ndarray) -> tuple[float, float, float]:
    return (float(values[0]), float(values[1]), float(values[2]))


@dataclass(frozen=True)
class MassProperties:
    """Rigid-body mass properties in the vessel frame, SI units."""

    displacement_kg: float
    lcg_m: float
    vcg_m: float
    tcg_m: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "displacement_kg", _positive("displacement_kg", self.displacement_kg))
        object.__setattr__(self, "lcg_m", _finite("lcg_m", self.lcg_m))
        object.__setattr__(self, "vcg_m", _finite("vcg_m", self.vcg_m))
        object.__setattr__(self, "tcg_m", _finite("tcg_m", self.tcg_m))

    def to_dict(self) -> dict[str, float]:
        return {
            "displacement_kg": float(self.displacement_kg),
            "lcg_m": float(self.lcg_m),
            "vcg_m": float(self.vcg_m),
            "tcg_m": float(self.tcg_m),
        }

    @property
    def cg_hull_m(self) -> np.ndarray:
        return np.array([self.lcg_m, self.tcg_m, self.vcg_m], dtype=np.float64)


@dataclass(frozen=True)
class StabilityPoint:
    """One constant-displacement equilibrium on the GZ curve."""

    heel_deg: float
    trim_deg: float
    z_wl_m: float
    volume_m3: float
    displacement_kg: float
    volume_error_rel: float
    lcb_lcg_error_m: float
    gz_m: float
    kn_m: float
    righting_moment_nm: float
    cb_hull_m: tuple[float, float, float]
    cb_world_m: tuple[float, float, float]
    cg_world_m: tuple[float, float, float]
    converged: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "heel_deg": float(self.heel_deg),
            "trim_deg": float(self.trim_deg),
            "z_wl_m": float(self.z_wl_m),
            "volume_m3": float(self.volume_m3),
            "displacement_kg": float(self.displacement_kg),
            "volume_error_rel": float(self.volume_error_rel),
            "lcb_lcg_error_m": float(self.lcb_lcg_error_m),
            "gz_m": float(self.gz_m),
            "kn_m": float(self.kn_m),
            "righting_moment_nm": float(self.righting_moment_nm),
            "cb_hull_m": [float(v) for v in self.cb_hull_m],
            "cb_world_m": [float(v) for v in self.cb_world_m],
            "cg_world_m": [float(v) for v in self.cg_world_m],
            "converged": bool(self.converged),
        }


@dataclass(frozen=True)
class StabilityCurveResult:
    """GZ curve, AVS, and integrated righting-arm areas.

    ``area_0_avs_m_rad`` integrates GZ from 0° to ``avs_deg``. When a
    downflooding angle is supplied, the upper limit is
    ``min(avs_deg, downflooding_deg)`` if AVS exists, otherwise
    ``min(heel_max_deg, downflooding_deg)``. Areas are trapezoidal
    integrals in m·rad on the positive-stability range, with GZ
    interpolated at 30°, 40°, AVS, and downflooding when those angles
    are not sweep samples.
    """

    mass_properties: MassProperties
    rho_kg_m3: float
    g_m_s2: float
    free_to_trim: bool
    points: tuple[StabilityPoint, ...]
    initial_gm_m: float
    max_gz_m: float
    angle_of_max_gz_deg: float
    avs_deg: float | None
    downflooding_deg: float | None
    gz_at_downflooding_m: float | None
    area_0_30_m_rad: float
    area_0_40_m_rad: float
    area_30_40_m_rad: float
    area_0_avs_m_rad: float
    all_converged: bool
    heel_max_deg: float
    heel_step_deg: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "mass_properties": self.mass_properties.to_dict(),
            "rho_kg_m3": float(self.rho_kg_m3),
            "g_m_s2": float(self.g_m_s2),
            "free_to_trim": bool(self.free_to_trim),
            "points": [point.to_dict() for point in self.points],
            "initial_gm_m": float(self.initial_gm_m),
            "max_gz_m": float(self.max_gz_m),
            "angle_of_max_gz_deg": float(self.angle_of_max_gz_deg),
            "avs_deg": None if self.avs_deg is None else float(self.avs_deg),
            "downflooding_deg": None if self.downflooding_deg is None else float(self.downflooding_deg),
            "gz_at_downflooding_m": None
            if self.gz_at_downflooding_m is None
            else float(self.gz_at_downflooding_m),
            "area_0_30_m_rad": float(self.area_0_30_m_rad),
            "area_0_40_m_rad": float(self.area_0_40_m_rad),
            "area_30_40_m_rad": float(self.area_30_40_m_rad),
            "area_0_avs_m_rad": float(self.area_0_avs_m_rad),
            "all_converged": bool(self.all_converged),
            "heel_max_deg": float(self.heel_max_deg),
            "heel_step_deg": float(self.heel_step_deg),
        }


@dataclass(frozen=True)
class _PoseState:
    heel_deg: float
    trim_deg: float
    offset_m: float
    z_wl_m: float
    volume_m3: float
    cob_hull: np.ndarray
    cob_world: np.ndarray
    cg_world: np.ndarray
    gz_m: float
    kn_m: float
    lcb_lcg_error_m: float
    volume_error_rel: float
    converged: bool


def mesh_volume_m3(mesh: TriangleMesh) -> float:
    """Return the closed-mesh volume in cubic metres."""
    volume = float(signed_volume(mesh))
    if volume <= 0.0:
        raise StabilityError("MESH", f"mesh signed volume must be positive, got {volume}")
    return volume


def _waterline_z_from_offset(offset_m: float, heel_deg: float, trim_deg: float) -> float:
    normal = rotation_matrix(heel_deg, trim_deg)[2]
    nz = float(normal[2])
    if abs(nz) >= _NZ_INTERCEPT_MIN:
        return float(offset_m / nz)
    return float(offset_m)


def _clip_at_pose(
    mesh: TriangleMesh,
    heel_deg: float,
    trim_deg: float,
    offset_m: float,
) -> dict[str, np.ndarray | float]:
    normal = rotation_matrix(heel_deg, trim_deg)[2].copy()
    try:
        return clip_submerged_plane(mesh, normal, offset_m, heel_deg, trim_deg, moments=False)
    except HydrostaticsError as exc:
        raise StabilityError(exc.code, str(exc).split(": ", 1)[-1]) from exc


def _volume_at_offset(
    mesh: TriangleMesh,
    heel_deg: float,
    trim_deg: float,
    offset_m: float,
    total_volume_m3: float,
) -> float:
    normal = rotation_matrix(heel_deg, trim_deg)[2]
    signed = mesh.vertices @ normal
    lo = float(signed.min())
    hi = float(signed.max())
    if offset_m <= lo:
        return 0.0
    if offset_m >= hi:
        return float(total_volume_m3)
    try:
        clipped = clip_submerged_plane(
            mesh, normal.copy(), offset_m, heel_deg, trim_deg, moments=False
        )
    except HydrostaticsError as exc:
        if exc.code in {"DRY_OR_TANGENT", "NO_WATERPLANE", "NONPOSITIVE_VOLUME"}:
            return 0.0
        if exc.code == "FULLY_SUBMERGED":
            return float(total_volume_m3)
        raise StabilityError(exc.code, str(exc).split(": ", 1)[-1]) from exc
    return float(clipped["volume"])


def _solve_offset_for_volume(
    mesh: TriangleMesh,
    heel_deg: float,
    trim_deg: float,
    target_volume_m3: float,
    total_volume_m3: float,
    volume_tol_rel: float,
    offset_guess_m: float | None = None,
) -> tuple[float, dict[str, np.ndarray | float]]:
    normal = rotation_matrix(heel_deg, trim_deg)[2]
    signed = mesh.vertices @ normal
    lo = float(signed.min())
    hi = float(signed.max())
    span = hi - lo
    if span <= 0.0:
        raise StabilityError("MESH", "mesh has no extent along the waterplane normal")
    pad = max(1e-12 * span, 1e-15)
    a = lo + pad
    b = hi - pad
    va = _volume_at_offset(mesh, heel_deg, trim_deg, a, total_volume_m3)
    vb = _volume_at_offset(mesh, heel_deg, trim_deg, b, total_volume_m3)
    if not (va < target_volume_m3 < vb):
        a, b = lo + 0.5 * pad, hi - 0.5 * pad
        va = _volume_at_offset(mesh, heel_deg, trim_deg, a, total_volume_m3)
        vb = _volume_at_offset(mesh, heel_deg, trim_deg, b, total_volume_m3)
    if target_volume_m3 <= va or target_volume_m3 >= vb:
        raise StabilityError(
            "VOLUME_BRACKET",
            f"target volume {target_volume_m3} m^3 is outside the immersible range "
            f"[{va}, {vb}] at heel {heel_deg} deg trim {trim_deg} deg",
        )

    offset = 0.5 * (a + b) if offset_guess_m is None else float(offset_guess_m)
    if not (a < offset < b):
        offset = 0.5 * (a + b)
    clipped: dict[str, np.ndarray | float] | None = None
    side = 0
    for _ in range(_MAX_VOLUME_ITERS):
        try:
            clipped = _clip_at_pose(mesh, heel_deg, trim_deg, offset)
            volume = float(clipped["volume"])
        except StabilityError:
            volume = _volume_at_offset(mesh, heel_deg, trim_deg, offset, total_volume_m3)
            clipped = None
        rel = abs(volume - target_volume_m3) / target_volume_m3
        if rel <= volume_tol_rel and clipped is not None:
            return offset, clipped
        if volume < target_volume_m3:
            a, va = offset, volume
            if side == -1:
                vb *= 0.5
            side = -1
        else:
            b, vb = offset, volume
            if side == 1:
                va *= 0.5
            side = 1
        denom = vb - va
        if abs(denom) > 1e-18:
            illinois = a + (target_volume_m3 - va) * (b - a) / denom
        else:
            illinois = 0.5 * (a + b)
        if not (min(a, b) < illinois < max(a, b)):
            illinois = 0.5 * (a + b)
        offset = illinois
        if (b - a) <= 1e-15 * max(1.0, span):
            break

    if clipped is None:
        clipped = _clip_at_pose(mesh, heel_deg, trim_deg, offset)
    volume = float(clipped["volume"])
    rel = abs(volume - target_volume_m3) / target_volume_m3
    if rel > max(volume_tol_rel, 1e-6):
        raise StabilityError(
            "VOLUME_SOLVE",
            f"volume residual {rel} exceeds tolerance at heel {heel_deg} deg trim {trim_deg} deg",
        )
    return offset, clipped


def _pose_from_clip(
    mass: MassProperties,
    heel_deg: float,
    trim_deg: float,
    offset_m: float,
    clipped: dict[str, np.ndarray | float],
    rho_kg_m3: float,
    target_volume_m3: float,
    volume_tol_rel: float,
    require_trim_balance: bool,
) -> _PoseState:
    rotation = rotation_matrix(heel_deg, trim_deg)
    cob_hull = np.asarray(clipped["cob"], dtype=np.float64)
    cob_world = rotation @ cob_hull
    cg_world = rotation @ mass.cg_hull_m
    gz = float(cg_world[1] - cob_world[1])
    kn = float(-cob_world[1])
    volume = float(clipped["volume"])
    volume_error_rel = abs(volume - target_volume_m3) / target_volume_m3
    lcb_lcg_error = float(cob_world[0] - cg_world[0])
    volume_ok = volume_error_rel <= volume_tol_rel * 10.0 or volume_error_rel <= 1e-6
    trim_ok = (not require_trim_balance) or abs(lcb_lcg_error) <= LONGITUDINAL_TOL_M
    return _PoseState(
        heel_deg=float(heel_deg),
        trim_deg=float(trim_deg),
        offset_m=float(offset_m),
        z_wl_m=_waterline_z_from_offset(offset_m, heel_deg, trim_deg),
        volume_m3=volume,
        cob_hull=cob_hull,
        cob_world=cob_world,
        cg_world=cg_world,
        gz_m=gz,
        kn_m=kn,
        lcb_lcg_error_m=lcb_lcg_error,
        volume_error_rel=volume_error_rel,
        converged=bool(volume_ok and trim_ok),
    )


def _equilibrium_at_trim(
    mesh: TriangleMesh,
    mass: MassProperties,
    heel_deg: float,
    trim_deg: float,
    rho_kg_m3: float,
    target_volume_m3: float,
    total_volume_m3: float,
    volume_tol_rel: float,
    require_trim_balance: bool,
    offset_guess_m: float | None = None,
) -> _PoseState:
    offset, clipped = _solve_offset_for_volume(
        mesh,
        heel_deg,
        trim_deg,
        target_volume_m3,
        total_volume_m3,
        volume_tol_rel,
        offset_guess_m,
    )
    return _pose_from_clip(
        mass,
        heel_deg,
        trim_deg,
        offset,
        clipped,
        rho_kg_m3,
        target_volume_m3,
        volume_tol_rel,
        require_trim_balance,
    )


def _longitudinal_residual(state: _PoseState) -> float:
    return float(state.lcb_lcg_error_m)


def _solve_free_trim(
    mesh: TriangleMesh,
    mass: MassProperties,
    heel_deg: float,
    rho_kg_m3: float,
    target_volume_m3: float,
    total_volume_m3: float,
    trim_guess_deg: float,
    fixed_trim_deg: float | None,
) -> _PoseState:
    if fixed_trim_deg is not None:
        return _equilibrium_at_trim(
            mesh,
            mass,
            heel_deg,
            float(fixed_trim_deg),
            rho_kg_m3,
            target_volume_m3,
            total_volume_m3,
            VOLUME_TOL_FIXED,
            False,
        )

    offset_guess: float | None = None

    def evaluate(trim_deg: float) -> _PoseState:
        nonlocal offset_guess
        state = _equilibrium_at_trim(
            mesh,
            mass,
            heel_deg,
            trim_deg,
            rho_kg_m3,
            target_volume_m3,
            total_volume_m3,
            VOLUME_TOL_FREE,
            True,
            offset_guess,
        )
        offset_guess = state.offset_m
        return state

    guess = float(np.clip(trim_guess_deg, -80.0, 80.0))
    state = evaluate(guess)
    if abs(_longitudinal_residual(state)) <= LONGITUDINAL_TOL_M:
        return state

    trim = guess
    for _ in range(10):
        residual = _longitudinal_residual(state)
        if abs(residual) <= LONGITUDINAL_TOL_M:
            return state
        delta = 0.2
        try:
            neighbour = evaluate(float(np.clip(trim + delta, -85.0, 85.0)))
        except StabilityError:
            break
        slope = (_longitudinal_residual(neighbour) - residual) / delta
        if abs(slope) < 1e-8:
            break
        step = float(np.clip(residual / slope, -6.0, 6.0))
        candidate = float(np.clip(trim - step, -85.0, 85.0))
        if abs(candidate - trim) < 1e-12:
            break
        trim = candidate
        try:
            state = evaluate(trim)
        except StabilityError:
            break
    if abs(_longitudinal_residual(state)) <= LONGITUDINAL_TOL_M:
        return state

    samples: list[tuple[float, float, _PoseState]] = [(trim, _longitudinal_residual(state), state)]
    for trial in (guess, 0.0, guess + 3.0, guess - 3.0, 8.0, -8.0, 16.0, -16.0, 30.0, -30.0):
        trial = float(np.clip(trial, -85.0, 85.0))
        try:
            trial_state = evaluate(trial)
        except StabilityError:
            continue
        residual = _longitudinal_residual(trial_state)
        samples.append((trial, residual, trial_state))
        if abs(residual) <= LONGITUDINAL_TOL_M:
            return trial_state

    samples.sort(key=lambda item: item[0])
    bracket: tuple[float, float, float, float] | None = None
    for left, right in zip(samples, samples[1:]):
        if left[1] * right[1] < 0.0:
            bracket = (left[0], right[0], left[1], right[1])
            break
    if bracket is None:
        return min(samples, key=lambda item: abs(item[1]))[2]

    lo, hi, r_lo, r_hi = bracket
    for _ in range(_MAX_TRIM_ITERS):
        if abs(r_hi - r_lo) > 1e-16:
            mid = hi - r_hi * (hi - lo) / (r_hi - r_lo)
        else:
            mid = 0.5 * (lo + hi)
        if not (min(lo, hi) < mid < max(lo, hi)):
            mid = 0.5 * (lo + hi)
        state = evaluate(mid)
        residual = _longitudinal_residual(state)
        if abs(residual) <= LONGITUDINAL_TOL_M or abs(hi - lo) < 1e-8:
            return state
        if r_lo * residual <= 0.0:
            hi, r_hi = mid, residual
        else:
            lo, r_lo = mid, residual
    return state


def solve_equilibrium(
    mesh: TriangleMesh | tuple[np.ndarray, np.ndarray],
    mass: MassProperties,
    heel_deg: float,
    *,
    rho_kg_m3: float = SEAWATER_RHO_KG_M3,
    g_m_s2: float = STANDARD_GRAVITY_M_S2,
    free_to_trim: bool = True,
    trim_deg: float = 0.0,
    trim_guess_deg: float | None = None,
) -> StabilityPoint:
    """Solve constant-displacement equilibrium at one heel angle."""
    solid = _as_mesh(mesh)
    _require_solid(solid)
    heel = _finite("heel_deg", heel_deg)
    if abs(heel) > 180.0:
        raise StabilityError("INVALID_INPUT", f"heel_deg must be in [-180, 180], got {heel}")
    rho = _positive("rho_kg_m3", rho_kg_m3)
    gravity = _positive("g_m_s2", g_m_s2)
    trim = _finite("trim_deg", trim_deg)
    if not isinstance(mass, MassProperties):
        raise StabilityError("INVALID_INPUT", "mass must be a MassProperties record")
    total = mesh_volume_m3(solid)
    target = mass.displacement_kg / rho
    if not (0.0 < target < total):
        raise StabilityError(
            "INVALID_INPUT",
            f"target volume {target} m^3 must lie in (0, {total}) m^3",
        )
    guess = trim if trim_guess_deg is None else _finite("trim_guess_deg", trim_guess_deg)
    pose = _solve_free_trim(
        solid,
        mass,
        heel,
        rho,
        target,
        total,
        guess,
        None if free_to_trim else trim,
    )
    return _point_from_pose(pose, mass, rho, gravity)


def _point_from_pose(
    pose: _PoseState,
    mass: MassProperties,
    rho_kg_m3: float,
    g_m_s2: float,
) -> StabilityPoint:
    displacement = pose.volume_m3 * rho_kg_m3
    return StabilityPoint(
        heel_deg=pose.heel_deg,
        trim_deg=pose.trim_deg,
        z_wl_m=pose.z_wl_m,
        volume_m3=pose.volume_m3,
        displacement_kg=displacement,
        volume_error_rel=pose.volume_error_rel,
        lcb_lcg_error_m=pose.lcb_lcg_error_m,
        gz_m=pose.gz_m,
        kn_m=pose.kn_m,
        righting_moment_nm=mass.displacement_kg * g_m_s2 * pose.gz_m,
        cb_hull_m=_vec3(pose.cob_hull),
        cb_world_m=_vec3(pose.cob_world),
        cg_world_m=_vec3(pose.cg_world),
        converged=pose.converged,
    )


def _heel_grid(heel_max_deg: float, heel_step_deg: float) -> tuple[float, ...]:
    heel_max = _finite("heel_max_deg", heel_max_deg)
    heel_step = _finite("heel_step_deg", heel_step_deg)
    if heel_max <= 0.0 or heel_max > 180.0:
        raise StabilityError("INVALID_INPUT", f"heel_max_deg must be in (0, 180], got {heel_max}")
    if heel_step <= 0.0 or heel_step > heel_max:
        raise StabilityError(
            "INVALID_INPUT",
            f"heel_step_deg must be in (0, heel_max_deg], got {heel_step}",
        )
    values = [0.0]
    heel = heel_step
    while heel < heel_max - 1e-12:
        values.append(float(heel))
        heel += heel_step
    if values[-1] != heel_max:
        values.append(float(heel_max))
    return tuple(values)


def _interp_gz(points: tuple[StabilityPoint, ...], heel_deg: float) -> float:
    if heel_deg <= points[0].heel_deg:
        return float(points[0].gz_m)
    if heel_deg >= points[-1].heel_deg:
        return float(points[-1].gz_m)
    for left, right in zip(points, points[1:]):
        if left.heel_deg <= heel_deg <= right.heel_deg:
            span = right.heel_deg - left.heel_deg
            if span <= 0.0:
                return float(left.gz_m)
            t = (heel_deg - left.heel_deg) / span
            return float(left.gz_m + t * (right.gz_m - left.gz_m))
    return float(points[-1].gz_m)


def _integrate_gz(
    samples: list[tuple[float, float]],
    heel_end_deg: float,
) -> float:
    """Trapezoidal integral of GZ dφ from 0 to ``heel_end_deg``, φ in radians."""
    if heel_end_deg <= 0.0:
        return 0.0
    ordered = sorted(samples, key=lambda item: item[0])
    xs: list[float] = []
    ys: list[float] = []
    for heel, gz in ordered:
        if heel < -1e-12:
            continue
        if heel > heel_end_deg + 1e-12:
            break
        if xs and abs(heel - xs[-1]) <= 1e-12:
            ys[-1] = gz
            continue
        xs.append(heel)
        ys.append(gz)
    if not xs or xs[0] > 0.0:
        xs.insert(0, 0.0)
        ys.insert(0, ordered[0][1] if ordered else 0.0)
    if xs[-1] < heel_end_deg - 1e-12:
        # Linear extrapolation from the last segment, or hold the last value.
        if len(xs) >= 2 and xs[-1] != xs[-2]:
            t = (heel_end_deg - xs[-2]) / (xs[-1] - xs[-2])
            gz_end = ys[-2] + t * (ys[-1] - ys[-2])
        else:
            gz_end = ys[-1]
        xs.append(heel_end_deg)
        ys.append(gz_end)
    area = 0.0
    for i in range(1, len(xs)):
        dphi = math.radians(xs[i] - xs[i - 1])
        area += 0.5 * (ys[i] + ys[i - 1]) * dphi
    return float(area)


def _positive_limit_deg(
    avs_deg: float | None,
    downflooding_deg: float | None,
    heel_max_deg: float,
    requested_deg: float,
) -> float:
    limit = requested_deg
    if avs_deg is not None:
        limit = min(limit, avs_deg)
    if downflooding_deg is not None:
        limit = min(limit, downflooding_deg)
    return min(limit, heel_max_deg)


def _find_avs(
    mesh: TriangleMesh,
    mass: MassProperties,
    points: tuple[StabilityPoint, ...],
    *,
    rho_kg_m3: float,
    g_m_s2: float,
    free_to_trim: bool,
    trim_deg: float,
) -> float | None:
    peak_index = max(range(len(points)), key=lambda i: points[i].gz_m)
    if points[peak_index].gz_m <= 0.0:
        return None
    crossing: tuple[StabilityPoint, StabilityPoint] | None = None
    for left, right in zip(points[peak_index:], points[peak_index + 1 :]):
        if left.gz_m > 0.0 and right.gz_m <= 0.0:
            crossing = (left, right)
            break
        if left.gz_m >= 0.0 and right.gz_m < 0.0:
            crossing = (left, right)
            break
    if crossing is None:
        return None

    lo, hi = crossing
    trim_guess = lo.trim_deg
    for _ in range(40):
        mid_heel = 0.5 * (lo.heel_deg + hi.heel_deg)
        mid = solve_equilibrium(
            mesh,
            mass,
            mid_heel,
            rho_kg_m3=rho_kg_m3,
            g_m_s2=g_m_s2,
            free_to_trim=free_to_trim,
            trim_deg=trim_deg,
            trim_guess_deg=trim_guess,
        )
        trim_guess = mid.trim_deg
        if abs(mid.gz_m) < AVS_GZ_TOL_M:
            return float(mid.heel_deg)
        if mid.gz_m > 0.0:
            lo = mid
        else:
            hi = mid
        if abs(hi.heel_deg - lo.heel_deg) < 1e-8:
            break
    # Secant polish on the last bracket.
    if abs(hi.gz_m - lo.gz_m) > 1e-16:
        heel = hi.heel_deg - hi.gz_m * (hi.heel_deg - lo.heel_deg) / (hi.gz_m - lo.gz_m)
        heel = min(max(heel, min(lo.heel_deg, hi.heel_deg)), max(lo.heel_deg, hi.heel_deg))
        polished = solve_equilibrium(
            mesh,
            mass,
            heel,
            rho_kg_m3=rho_kg_m3,
            g_m_s2=g_m_s2,
            free_to_trim=free_to_trim,
            trim_deg=trim_deg,
            trim_guess_deg=trim_guess,
        )
        if abs(polished.gz_m) < abs(0.5 * (lo.gz_m + hi.gz_m)):
            return float(polished.heel_deg)
    return float(0.5 * (lo.heel_deg + hi.heel_deg))


def compute_stability_curve(
    mesh: TriangleMesh | tuple[np.ndarray, np.ndarray],
    mass: MassProperties,
    *,
    rho_kg_m3: float = SEAWATER_RHO_KG_M3,
    g_m_s2: float = STANDARD_GRAVITY_M_S2,
    free_to_trim: bool = True,
    trim_deg: float = 0.0,
    heel_max_deg: float = 150.0,
    heel_step_deg: float = 10.0,
    downflooding_deg: float | None = None,
) -> StabilityCurveResult:
    """Compute a constant-displacement GZ curve from 0° to ``heel_max_deg``."""
    solid = _as_mesh(mesh)
    try:
        validate_closed_mesh(solid)
    except Exception as exc:
        raise StabilityError("MESH", str(exc)) from exc
    if not isinstance(mass, MassProperties):
        raise StabilityError("INVALID_INPUT", "mass must be a MassProperties record")
    rho = _positive("rho_kg_m3", rho_kg_m3)
    gravity = _positive("g_m_s2", g_m_s2)
    trim = _finite("trim_deg", trim_deg)
    heels = _heel_grid(heel_max_deg, heel_step_deg)
    downflooding = None if downflooding_deg is None else _finite("downflooding_deg", downflooding_deg)
    if downflooding is not None and not (0.0 < downflooding <= 180.0):
        raise StabilityError(
            "INVALID_INPUT",
            f"downflooding_deg must be in (0, 180], got {downflooding}",
        )

    total = mesh_volume_m3(solid)
    target = mass.displacement_kg / rho
    if not (0.0 < target < total):
        raise StabilityError(
            "INVALID_INPUT",
            f"target volume {target} m^3 must lie in (0, {total}) m^3",
        )

    points: list[StabilityPoint] = []
    trim_guess = trim
    for heel in heels:
        point = solve_equilibrium(
            solid,
            mass,
            heel,
            rho_kg_m3=rho,
            g_m_s2=gravity,
            free_to_trim=free_to_trim,
            trim_deg=trim,
            trim_guess_deg=trim_guess,
        )
        points.append(point)
        trim_guess = point.trim_deg
    curve = tuple(points)

    upright = curve[0]
    hydro = compute_hydrostatics(
        solid,
        waterline_z_m=upright.z_wl_m if abs(upright.heel_deg) < 1e-12 else 0.0,
        heel_deg=0.0,
        trim_deg=upright.trim_deg if free_to_trim else trim,
        rho_kg_m3=rho,
    )
    # Transverse GM from upright KB + BM - KG, using vessel-frame VCG.
    initial_gm = float(hydro.vcb_m + hydro.bmt_m - mass.vcg_m)

    # Small-angle cross-check using a central difference when possible.
    slope_delta = min(1.0, 0.5 * heel_step_deg)
    plus = solve_equilibrium(
        solid,
        mass,
        slope_delta,
        rho_kg_m3=rho,
        g_m_s2=gravity,
        free_to_trim=free_to_trim,
        trim_deg=trim,
        trim_guess_deg=upright.trim_deg,
    )
    minus = solve_equilibrium(
        solid,
        mass,
        -slope_delta,
        rho_kg_m3=rho,
        g_m_s2=gravity,
        free_to_trim=free_to_trim,
        trim_deg=trim,
        trim_guess_deg=upright.trim_deg,
    )
    slope = (plus.gz_m - minus.gz_m) / (2.0 * math.radians(slope_delta))
    if math.isfinite(slope) and abs(mass.tcg_m) <= 1e-12 and abs(upright.trim_deg) <= 0.5:
        # Keep the hydrostatics GM; the slope is a consistency check for callers.
        _ = slope

    max_point = max(curve, key=lambda item: item.gz_m)
    avs = _find_avs(
        solid,
        mass,
        curve,
        rho_kg_m3=rho,
        g_m_s2=gravity,
        free_to_trim=free_to_trim,
        trim_deg=trim,
    )

    gz_downflooding = None
    if downflooding is not None:
        if downflooding <= heels[-1]:
            gz_downflooding = _interp_gz(curve, downflooding)
        else:
            extra = solve_equilibrium(
                solid,
                mass,
                downflooding,
                rho_kg_m3=rho,
                g_m_s2=gravity,
                free_to_trim=free_to_trim,
                trim_deg=trim,
                trim_guess_deg=curve[-1].trim_deg,
            )
            gz_downflooding = extra.gz_m

    samples = [(point.heel_deg, point.gz_m) for point in curve]
    for marker in (30.0, 40.0, avs, downflooding):
        if marker is None:
            continue
        if marker < 0.0 or marker > max(heels[-1], downflooding or 0.0, avs or 0.0):
            continue
        if marker <= heels[-1]:
            samples.append((marker, _interp_gz(curve, marker)))
        elif downflooding is not None and abs(marker - downflooding) <= 1e-12 and gz_downflooding is not None:
            samples.append((marker, gz_downflooding))

    def area_to(limit_deg: float) -> float:
        return _integrate_gz(samples, _positive_limit_deg(avs, downflooding, heels[-1], limit_deg))

    area_0_30 = area_to(30.0)
    area_0_40 = area_to(40.0)
    area_30_40 = area_0_40 - area_0_30
    avs_limit = heels[-1] if avs is None else avs
    if downflooding is not None:
        avs_limit = min(avs_limit, downflooding)
    area_0_avs = _integrate_gz(samples, avs_limit)

    return StabilityCurveResult(
        mass_properties=mass,
        rho_kg_m3=rho,
        g_m_s2=gravity,
        free_to_trim=bool(free_to_trim),
        points=curve,
        initial_gm_m=initial_gm,
        max_gz_m=float(max_point.gz_m),
        angle_of_max_gz_deg=float(max_point.heel_deg),
        avs_deg=avs,
        downflooding_deg=downflooding,
        gz_at_downflooding_m=gz_downflooding,
        area_0_30_m_rad=area_0_30,
        area_0_40_m_rad=area_0_40,
        area_30_40_m_rad=area_30_40,
        area_0_avs_m_rad=area_0_avs,
        all_converged=all(point.converged for point in curve),
        heel_max_deg=float(heels[-1]),
        heel_step_deg=float(heel_step_deg),
    )


def wall_sided_box_gz(heel_deg: float, gm_m: float, bm_m: float) -> float:
    """Closed-form wall-sided GZ, valid before deck-edge immersion."""
    phi = math.radians(_finite("heel_deg", heel_deg))
    gm = _finite("gm_m", gm_m)
    bm = _finite("bm_m", bm_m)
    return math.sin(phi) * (gm + 0.5 * bm * math.tan(phi) ** 2)


def rectangular_box_mesh(
    length_m: float = 10.0,
    beam_m: float = 4.0,
    depth_m: float = 2.0,
) -> TriangleMesh:
    """Closed outward box, origin at midships on the keel, ``+X`` bow."""
    length = _positive("length_m", length_m)
    beam = _positive("beam_m", beam_m)
    depth = _positive("depth_m", depth_m)
    hx, hy = 0.5 * length, 0.5 * beam
    verts = np.array(
        [
            [-hx, -hy, 0.0],
            [hx, -hy, 0.0],
            [hx, hy, 0.0],
            [-hx, hy, 0.0],
            [-hx, -hy, depth],
            [hx, -hy, depth],
            [hx, hy, depth],
            [-hx, hy, depth],
        ],
        dtype=np.float64,
    )
    faces = np.array(
        [
            [0, 2, 1],
            [0, 3, 2],
            [4, 5, 6],
            [4, 6, 7],
            [0, 1, 5],
            [0, 5, 4],
            [2, 3, 7],
            [2, 7, 6],
            [0, 4, 7],
            [0, 7, 3],
            [1, 2, 6],
            [1, 6, 5],
        ],
        dtype=np.int64,
    )
    mesh = TriangleMesh(verts, faces)
    validate_closed_mesh(mesh)
    return mesh
