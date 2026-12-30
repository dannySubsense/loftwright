"""Deterministic iterative NURBS control-point fairing.

The solver moves interior port-side control points in ``(y, z)`` to reduce a
weighted second- and third-difference fairness energy. Boundary invariants,
a hard movement cap, watertightness, and hydrostatic drift limits are
enforced by projection and damped step acceptance. Starboard geometry is
rebuilt as the exact mirror of the faired port net.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

import numpy as np
import rhino3dm as rhino

from loftwright.domain.hull import HullParameters
from loftwright.fairing.diagnostics import compute_rabl_diagnostics
from loftwright.fairing.rabl import stations_from_generated
from loftwright.hull.generator import (
    DEFAULT_N_POINTS_PER_HALF_STATION,
    DEFAULT_N_STATIONS,
    GeneratedHull,
    build_transom_grid,
    generate_hull,
    generated_hull_from_surfaces,
    station_abscissae,
)
from loftwright.hull.mesh import MeshError, validate_closed_mesh
from loftwright.hull.nurbs import (
    control_net_from_surface,
    evaluate_surface,
    nurbs_surface_from_grid,
    surface_from_control_net,
)
from loftwright.hydrostatics.solver import SEAWATER_RHO_KG_M3, compute_hydrostatics

DEFAULT_MAX_DELTA_M = 0.025
DEFAULT_ITERATIONS = 25
DEFAULT_WEIGHT_U = 1.0
DEFAULT_WEIGHT_V = 1.0
DEFAULT_VCG_M = -0.35
VOLUME_DRIFT_TOL = 0.005
LCB_DRIFT_TOL_FRAC_LWL = 0.005
_THIRD_WEIGHT = 0.35
_STEP0 = 0.25
_MIN_STEP = 1e-4
_ENERGY_TOL = 1e-12


class FairingOptimizerError(ValueError):
    """Raised when fairing inputs or intermediate geometry are invalid."""


def _require_real(name: str, value: object, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FairingOptimizerError(f"{name} must be a real number, got {value!r}.")
    number = float(value)
    if not math.isfinite(number):
        raise FairingOptimizerError(f"{name} must be finite, got {value!r}.")
    if allow_zero:
        if number < 0.0:
            raise FairingOptimizerError(f"{name} must be >= 0, got {number}.")
    elif number <= 0.0:
        raise FairingOptimizerError(f"{name} must be > 0, got {number}.")
    return number


def _require_iterations(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise FairingOptimizerError(f"iterations must be an integer >= 0, got {value!r}.")
    iterations = int(value)
    if iterations < 0:
        raise FairingOptimizerError(f"iterations must be >= 0, got {iterations}.")
    return iterations


@dataclass(frozen=True)
class FairingOptimizerConfig:
    """Weights, movement cap, and hydrostatic tolerances for one fairing pass."""

    iterations: int = DEFAULT_ITERATIONS
    max_delta_m: float = DEFAULT_MAX_DELTA_M
    weight_u: float = DEFAULT_WEIGHT_U
    weight_v: float = DEFAULT_WEIGHT_V
    pin_ends: bool = True
    vcg_m: float = DEFAULT_VCG_M
    volume_drift_tol: float = VOLUME_DRIFT_TOL
    lcb_drift_tol_frac_lwl: float = LCB_DRIFT_TOL_FRAC_LWL

    def __post_init__(self) -> None:
        object.__setattr__(self, "iterations", _require_iterations(self.iterations))
        object.__setattr__(self, "max_delta_m", _require_real("max_delta_m", self.max_delta_m))
        object.__setattr__(self, "weight_u", _require_real("weight_u", self.weight_u))
        object.__setattr__(self, "weight_v", _require_real("weight_v", self.weight_v))
        if not isinstance(self.pin_ends, bool):
            raise FairingOptimizerError("pin_ends must be a bool.")
        vcg = self.vcg_m
        if isinstance(vcg, bool) or not isinstance(vcg, (int, float)) or not math.isfinite(float(vcg)):
            raise FairingOptimizerError(f"vcg_m must be a finite real number, got {vcg!r}.")
        object.__setattr__(self, "vcg_m", float(vcg))
        object.__setattr__(
            self, "volume_drift_tol", _require_real("volume_drift_tol", self.volume_drift_tol)
        )
        object.__setattr__(
            self,
            "lcb_drift_tol_frac_lwl",
            _require_real("lcb_drift_tol_frac_lwl", self.lcb_drift_tol_frac_lwl),
        )


@dataclass
class FairingOptimizationResult:
    """Before/after fairing report plus the faired control net."""

    faired_surface: rhino.NurbsSurface
    faired_control_points: np.ndarray
    faired_hull: GeneratedHull
    iterations: int
    converged: bool
    max_point_shift_m: float
    before_fairness: dict[str, object]
    after_fairness: dict[str, object]
    energy_reduction_pct: float
    before_hydrostatics: dict[str, float]
    after_hydrostatics: dict[str, float]
    accepted_steps: int = 0
    notes: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        before_fairness = dict(self.before_fairness)
        after_fairness = dict(self.after_fairness)
        return {
            "faired_control_points": np.asarray(self.faired_control_points, dtype=np.float64).tolist(),
            "iterations": int(self.iterations),
            "converged": bool(self.converged),
            "max_point_shift_m": float(self.max_point_shift_m),
            "before_fairness": before_fairness,
            "after_fairness": after_fairness,
            "energy_reduction_pct": float(self.energy_reduction_pct),
            "before_hydrostatics": dict(self.before_hydrostatics),
            "after_hydrostatics": dict(self.after_hydrostatics),
            "accepted_steps": int(self.accepted_steps),
            "notes": self.notes,
        }


def control_net_fairness_energy(
    controls: np.ndarray,
    *,
    weight_u: float,
    weight_v: float,
) -> float:
    """Weighted second- and third-difference energy on control-net ``(y, z)``."""
    yz = np.asarray(controls, dtype=np.float64)[:, :, 1:]
    energy = 0.0
    if yz.shape[0] >= 3:
        energy += weight_u * float(np.sum(np.diff(yz, n=2, axis=0) ** 2))
    if yz.shape[0] >= 4:
        energy += weight_u * _THIRD_WEIGHT * float(np.sum(np.diff(yz, n=3, axis=0) ** 2))
    if yz.shape[1] >= 3:
        energy += weight_v * float(np.sum(np.diff(yz, n=2, axis=1) ** 2))
    if yz.shape[1] >= 4:
        energy += weight_v * _THIRD_WEIGHT * float(np.sum(np.diff(yz, n=3, axis=1) ** 2))
    return energy


def _fairness_gradient(controls: np.ndarray, weight_u: float, weight_v: float) -> np.ndarray:
    yz = np.asarray(controls, dtype=np.float64)[:, :, 1:]
    grad = np.zeros_like(yz)

    def _accum_second(axis: int, weight: float) -> None:
        if yz.shape[axis] < 3 or weight == 0.0:
            return
        d2 = np.diff(yz, n=2, axis=axis)
        if axis == 0:
            for i in range(d2.shape[0]):
                grad[i] += weight * 2.0 * d2[i]
                grad[i + 1] += weight * -4.0 * d2[i]
                grad[i + 2] += weight * 2.0 * d2[i]
        else:
            for j in range(d2.shape[1]):
                grad[:, j] += weight * 2.0 * d2[:, j]
                grad[:, j + 1] += weight * -4.0 * d2[:, j]
                grad[:, j + 2] += weight * 2.0 * d2[:, j]

    def _accum_third(axis: int, weight: float) -> None:
        if yz.shape[axis] < 4 or weight == 0.0:
            return
        d3 = np.diff(yz, n=3, axis=axis)
        scale = weight * _THIRD_WEIGHT
        if axis == 0:
            for i in range(d3.shape[0]):
                grad[i] += scale * -2.0 * d3[i]
                grad[i + 1] += scale * 6.0 * d3[i]
                grad[i + 2] += scale * -6.0 * d3[i]
                grad[i + 3] += scale * 2.0 * d3[i]
        else:
            for j in range(d3.shape[1]):
                grad[:, j] += scale * -2.0 * d3[:, j]
                grad[:, j + 1] += scale * 6.0 * d3[:, j]
                grad[:, j + 2] += scale * -6.0 * d3[:, j]
                grad[:, j + 3] += scale * 2.0 * d3[:, j]

    _accum_second(0, weight_u)
    _accum_second(1, weight_v)
    _accum_third(0, weight_u)
    _accum_third(1, weight_v)
    return grad


def _movable_mask(nu: int, nv: int, *, pin_ends: bool) -> np.ndarray:
    mask = np.ones((nu, nv), dtype=bool)
    if pin_ends:
        mask[0, :] = False
        mask[-1, :] = False
    return mask


def _project_controls(
    proposed: np.ndarray,
    original: np.ndarray,
    *,
    max_delta_m: float,
    pin_ends: bool,
) -> np.ndarray:
    out = np.asarray(proposed, dtype=np.float64).copy()
    out[:, :, 0] = original[:, :, 0]
    out[:, 0, 1] = 0.0
    out[:, :, 1] = np.maximum(out[:, :, 1], 0.0)
    out[-1, :, 1] = 0.0
    if pin_ends:
        out[0] = original[0]
        out[-1] = original[-1]
        out[-1, :, 1] = 0.0
    sheer_z = original[:, -1, 2]
    floor = np.where(sheer_z > 0.05, np.maximum(0.85 * sheer_z, sheer_z - max_delta_m), sheer_z - max_delta_m)
    out[:, -1, 2] = np.maximum(out[:, -1, 2], floor)
    delta = out - original
    shift = np.linalg.norm(delta, axis=2)
    overflow = shift > max_delta_m + 1e-15
    if np.any(overflow):
        scale = np.ones_like(shift)
        scale[overflow] = max_delta_m / np.maximum(shift[overflow], 1e-15)
        out = original + delta * scale[:, :, None]
        out[:, :, 0] = original[:, :, 0]
        out[:, 0, 1] = 0.0
        out[:, :, 1] = np.maximum(out[:, :, 1], 0.0)
        out[-1, :, 1] = 0.0
        if pin_ends:
            out[0] = original[0]
            out[-1] = original[-1]
    # Half-space and end constraints can push a scaled point back over the cap.
    # Apply the cap last so the reported shift cannot exceed max_delta_m.
    delta = out - original
    shift = np.linalg.norm(delta, axis=2)
    overflow = shift > max_delta_m
    if np.any(overflow):
        scale = np.ones_like(shift)
        scale[overflow] = max_delta_m / np.maximum(shift[overflow], 1e-15)
        out = original + delta * scale[:, :, None]
        if pin_ends:
            out[0] = original[0]
            out[-1] = original[-1]
    return out


def _u_for_x(surface: rhino.NurbsSurface, x: float, n: int = 80) -> float:
    us = np.linspace(0.0, 1.0, n)
    xs = np.array([evaluate_surface(surface, float(u), 0.0)[0] for u in us], dtype=np.float64)
    order = np.argsort(xs, kind="mergesort")
    return float(np.interp(x, xs[order], us[order]))


def _station_grids_from_port_surface(
    port_surface: rhino.NurbsSurface,
    params: HullParameters,
    n_stations: int,
    n_points: int,
    station_x: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    if station_x is None:
        xs = station_abscissae(params, n_stations)
        if len(xs) != n_stations:
            # The surface already contains the forefoot stations. Sample those
            # abscissae from the surface instead of inserting them again.
            xs = np.array(
                [evaluate_surface(port_surface, float(u), 0.0)[0] for u in np.linspace(0.0, 1.0, n_stations)],
                dtype=np.float64,
            )
    else:
        xs = np.asarray(station_x, dtype=np.float64)
    n_stations = len(xs)
    vs = np.linspace(0.0, 1.0, n_points)
    port = np.zeros((n_stations, n_points, 3), dtype=np.float64)
    for i, x in enumerate(xs):
        u = 0.0 if i == 0 else (1.0 if i == n_stations - 1 else _u_for_x(port_surface, float(x)))
        for j, v in enumerate(vs):
            port[i, j] = evaluate_surface(port_surface, u, float(v))
        port[i, :, 0] = float(x)
        port[i, 0, 1] = 0.0
        if i == n_stations - 1:
            port[i, :, 1] = 0.0
    starboard = port.copy()
    starboard[:, :, 1] *= -1.0
    deck = np.zeros((n_stations, n_points, 3), dtype=np.float64)
    for i, x in enumerate(xs):
        y_deck = float(port[i, -1, 1])
        z_deck = float(port[i, -1, 2])
        ys = np.linspace(y_deck, -y_deck, n_points)
        deck[i, :, 0] = float(x)
        deck[i, :, 1] = ys
        crown = 0.0 if i in (0, n_stations - 1) else 0.035 * max(y_deck, 0.0)
        for j, y in enumerate(ys):
            deck[i, j, 2] = z_deck if y_deck <= 1e-12 else z_deck + crown * (1.0 - (y / y_deck) ** 2)
    transom = build_transom_grid(port[0])
    outline = np.vstack([port[0, ::-1], starboard[0, 1:]])
    return {
        "port": port,
        "starboard": starboard,
        "deck": deck,
        "transom": transom,
        "outline": outline,
    }


def _grid_shape_from_surface(surface: rhino.NurbsSurface) -> tuple[int, int]:
    """Infer the station tessellation that matches a generated hull surface."""
    nu = int(surface.Points.CountU)
    nv = int(surface.Points.CountV)
    if nv < 4:
        raise FairingOptimizerError(f"port surface V count must be >= 4, got {nv}.")
    if (nu - 1) % 3 == 0:
        n_stations = (nu - 1) // 3 + 1
    else:
        n_stations = nu
    if n_stations < 4:
        raise FairingOptimizerError(f"port surface U count {nu} cannot form a cubic station grid.")
    return n_stations, nv


def _parameters_from_surface(surface: rhino.NurbsSurface) -> HullParameters:
    controls = control_net_from_surface(surface)
    loa = float(np.max(controls[:, :, 0]) - min(float(np.min(controls[:, :, 0])), 0.0))
    if not math.isfinite(loa) or loa <= 0.0:
        raise FairingOptimizerError("port surface control net has no usable length.")
    reference = HullParameters.reference_39ft()
    if abs(loa - reference.loa_m) <= 1e-6:
        return reference
    lwl = min(reference.lwl_m * (loa / reference.loa_m), loa)
    beam = max(2.0 * float(np.max(np.abs(controls[:, :, 1]))), 0.5)
    draft = max(reference.draft_m, abs(float(np.min(controls[:, :, 2]))) + 0.2)
    canoe = min(reference.canoe_body_draft_m or 0.62, draft)
    return HullParameters(
        loa_m=loa,
        lwl_m=lwl,
        beam_m=beam,
        draft_m=draft,
        canoe_body_draft_m=canoe,
    )


def _generated_hull_from_port_surface(port: rhino.NurbsSurface) -> GeneratedHull:
    """Build a closed hull from one port NURBS surface and its mirrored starboard."""
    n_stations, n_points = _grid_shape_from_surface(port)
    params = _parameters_from_surface(port)
    controls = control_net_from_surface(port)
    starboard_controls = controls.copy()
    starboard_controls[:, :, 1] *= -1.0
    starboard = surface_from_control_net(port, starboard_controls)
    grids = _station_grids_from_port_surface(port, params, n_stations, n_points)
    surfaces = {
        "port": port,
        "starboard": starboard,
        "deck": nurbs_surface_from_grid(grids["deck"]),
        "transom": nurbs_surface_from_grid(grids["transom"]),
    }
    rebuilt = generated_hull_from_surfaces(
        params,
        surfaces,
        n_stations=n_stations,
        n_points_per_half_station=n_points,
    )
    return GeneratedHull(
        parameters=rebuilt.parameters,
        n_stations=rebuilt.n_stations,
        n_points_per_half_station=rebuilt.n_points_per_half_station,
        mesh=rebuilt.mesh,
        meshing_tolerance_m=rebuilt.meshing_tolerance_m,
        path_3dm=None,
        path_mesh_json=None,
        path_mesh_stl=None,
        sha256_3dm=None,
        sha256_mesh_json=None,
        sha256_mesh_stl=None,
        surfaces=rebuilt.surfaces,
        station_grids=grids,
    )


def _rebuild_surfaces(
    generated: GeneratedHull,
    port_controls: np.ndarray,
) -> dict[str, rhino.NurbsSurface]:
    port_surface = surface_from_control_net(generated.surfaces["port"], port_controls)
    starboard_controls = np.asarray(port_controls, dtype=np.float64).copy()
    starboard_controls[:, :, 1] *= -1.0
    # Mirror onto the port template so a lone NurbsSurface input does not
    # depend on a default-hull starboard net of a different (nu, nv).
    starboard_surface = surface_from_control_net(port_surface, starboard_controls)
    grids = _station_grids_from_port_surface(
        port_surface,
        generated.parameters,
        generated.n_stations,
        generated.n_points_per_half_station,
        station_x=generated.station_grids["port"][:, 0, 0],
    )
    return {
        "port": port_surface,
        "starboard": starboard_surface,
        "deck": nurbs_surface_from_grid(grids["deck"]),
        "transom": nurbs_surface_from_grid(grids["transom"]),
    }


def _hydro_snapshot(generated: GeneratedHull, vcg_m: float) -> dict[str, float]:
    hydro = compute_hydrostatics(generated.mesh, waterline_z_m=0.0, rho_kg_m3=SEAWATER_RHO_KG_M3)
    return {
        "volume_m3": float(hydro.displacement_m3),
        "displacement_kg": float(hydro.displacement_kg),
        "lcb_m": float(hydro.lcb_m),
        "cb": float(hydro.cb),
        "cp": float(hydro.cp),
        "cm": float(hydro.cm),
        "cwp": float(hydro.cwp),
        "gm_m": float(hydro.kmt_m - vcg_m),
        "vcb_m": float(hydro.vcb_m),
        "kmt_m": float(hydro.kmt_m),
    }


def _rabl_from_hull(generated: GeneratedHull, controls: np.ndarray, config: FairingOptimizerConfig) -> dict[str, object]:
    payload = compute_rabl_diagnostics(stations_from_generated(generated))
    payload["control_net_energy"] = float(
        control_net_fairness_energy(controls, weight_u=config.weight_u, weight_v=config.weight_v)
    )
    return payload


def _assemble_from_controls(generated: GeneratedHull, port_controls: np.ndarray) -> GeneratedHull | None:
    try:
        surfaces = _rebuild_surfaces(generated, port_controls)
        rebuilt = generated_hull_from_surfaces(
            generated.parameters,
            surfaces,
            n_stations=generated.n_stations,
            n_points_per_half_station=generated.n_points_per_half_station,
        )
        grids = _station_grids_from_port_surface(
            surfaces["port"],
            generated.parameters,
            generated.n_stations,
            generated.n_points_per_half_station,
        )
        rebuilt = GeneratedHull(
            parameters=rebuilt.parameters,
            n_stations=rebuilt.n_stations,
            n_points_per_half_station=rebuilt.n_points_per_half_station,
            mesh=rebuilt.mesh,
            meshing_tolerance_m=rebuilt.meshing_tolerance_m,
            path_3dm=rebuilt.path_3dm,
            path_mesh_json=rebuilt.path_mesh_json,
            path_mesh_stl=rebuilt.path_mesh_stl,
            sha256_3dm=rebuilt.sha256_3dm,
            sha256_mesh_json=rebuilt.sha256_mesh_json,
            sha256_mesh_stl=rebuilt.sha256_mesh_stl,
            surfaces=rebuilt.surfaces,
            station_grids=grids,
        )
        validate_closed_mesh(rebuilt.mesh)
        if float(np.min(rebuilt.station_grids["port"][:, :, 1])) < -1e-9:
            return None
        return rebuilt
    except (MeshError, RuntimeError, ValueError):
        return None


def _as_generated(hull: GeneratedHull | HullParameters | None) -> GeneratedHull:
    if hull is None:
        return generate_hull(
            n_stations=DEFAULT_N_STATIONS,
            n_points_per_half_station=DEFAULT_N_POINTS_PER_HALF_STATION,
        )
    if isinstance(hull, GeneratedHull):
        return hull
    if isinstance(hull, HullParameters):
        return generate_hull(hull)
    raise FairingOptimizerError("hull must be a GeneratedHull, HullParameters, or None.")


def _controls_unchanged(a: np.ndarray, b: np.ndarray) -> bool:
    return bool(np.max(np.abs(a - b)) <= 1e-15)


def fair_hull_surface(
    hull: GeneratedHull | HullParameters | rhino.NurbsSurface | None = None,
    config: FairingOptimizerConfig | None = None,
    *,
    control_points: np.ndarray | None = None,
) -> FairingOptimizationResult:
    """Fair a hull NURBS control net and return before/after diagnostics."""
    cfg = config if config is not None else FairingOptimizerConfig()
    if not isinstance(cfg, FairingOptimizerConfig):
        raise FairingOptimizerError("config must be a FairingOptimizerConfig.")

    from_surface = isinstance(hull, rhino.NurbsSurface)
    if from_surface:
        generated = _generated_hull_from_port_surface(hull)
        original = (
            np.asarray(control_points, dtype=np.float64)
            if control_points is not None
            else control_net_from_surface(hull)
        )
    else:
        generated = _as_generated(hull)
        original = (
            np.asarray(control_points, dtype=np.float64)
            if control_points is not None
            else control_net_from_surface(generated.surfaces["port"])
        )

    if original.ndim != 3 or original.shape[2] != 3:
        raise FairingOptimizerError("control_points must have shape (nu, nv, 3).")
    if not np.all(np.isfinite(original)):
        raise FairingOptimizerError("control_points must be finite.")

    native = control_net_from_surface(generated.surfaces["port"])
    if original.shape != native.shape:
        raise FairingOptimizerError(
            f"control_points shape {original.shape} does not match port surface {native.shape}."
        )

    if from_surface or not (control_points is None or _controls_unchanged(original, native)):
        assembled = _assemble_from_controls(generated, original)
        if assembled is None:
            raise FairingOptimizerError("input control net does not rebuild a watertight hull.")
        current_hull = assembled
    else:
        current_hull = generated
        try:
            validate_closed_mesh(current_hull.mesh)
        except MeshError as exc:
            raise FairingOptimizerError(f"input hull is not watertight: {exc}") from exc

    before_fairness = _rabl_from_hull(current_hull, original, cfg)
    before_hydro = _hydro_snapshot(current_hull, cfg.vcg_m)
    current = original.copy()
    current_energy = float(before_fairness["control_net_energy"])
    current_rabl = float(before_fairness["fairness_energy"])
    accepted = 0
    step = _STEP0
    movable = _movable_mask(current.shape[0], current.shape[1], pin_ends=cfg.pin_ends)
    # The stem is a designed profile. Fairing may move the canoe body, but
    # moving controls at or forward of the FP kinks the bow diagonals.
    from loftwright.hull.parametric import hull_layout

    x_fp = float(hull_layout(generated.parameters).x_fp)
    movable[current[:, 0, 0] >= x_fp - 1e-6, :] = False
    lcb_tol = cfg.lcb_drift_tol_frac_lwl * float(generated.parameters.lwl_m)

    for _ in range(cfg.iterations):
        grad = _fairness_gradient(current, cfg.weight_u, cfg.weight_v)
        accepted_this_iter = False
        trial_step = step
        while trial_step >= _MIN_STEP:
            proposed = current.copy()
            proposed[:, :, 1:] = current[:, :, 1:] - trial_step * grad
            proposed[~movable] = current[~movable]
            proposed = _project_controls(
                proposed,
                original,
                max_delta_m=cfg.max_delta_m,
                pin_ends=cfg.pin_ends,
            )
            new_energy = control_net_fairness_energy(
                proposed, weight_u=cfg.weight_u, weight_v=cfg.weight_v
            )
            if new_energy > current_energy - _ENERGY_TOL:
                trial_step *= 0.5
                continue
            rebuilt = _assemble_from_controls(generated, proposed)
            if rebuilt is None:
                trial_step *= 0.5
                continue
            hydro = _hydro_snapshot(rebuilt, cfg.vcg_m)
            volume_drift = abs(hydro["volume_m3"] - before_hydro["volume_m3"]) / max(
                before_hydro["volume_m3"], 1e-12
            )
            lcb_drift = abs(hydro["lcb_m"] - before_hydro["lcb_m"])
            if volume_drift > cfg.volume_drift_tol or lcb_drift > lcb_tol:
                trial_step *= 0.5
                continue
            trial_fairness = _rabl_from_hull(rebuilt, proposed, cfg)
            if float(trial_fairness["fairness_energy"]) > current_rabl + 1e-9:
                trial_step *= 0.5
                continue
            current = proposed
            current_hull = rebuilt
            current_energy = new_energy
            current_rabl = float(trial_fairness["fairness_energy"])
            accepted += 1
            accepted_this_iter = True
            step = min(_STEP0, trial_step * 1.1)
            break
        if not accepted_this_iter:
            break

    after_fairness = _rabl_from_hull(current_hull, current, cfg)
    after_hydro = _hydro_snapshot(current_hull, cfg.vcg_m)
    before_net = float(before_fairness["control_net_energy"])
    after_net = float(after_fairness["control_net_energy"])
    before_rabl = float(before_fairness["fairness_energy"])
    after_rabl = float(after_fairness["fairness_energy"])
    net_reduction = 0.0 if before_net <= 1e-18 else 100.0 * (before_net - after_net) / before_net
    rabl_reduction = 0.0 if before_rabl <= 1e-18 else 100.0 * (before_rabl - after_rabl) / before_rabl
    shift = float(np.max(np.linalg.norm(current - original, axis=2)))
    return FairingOptimizationResult(
        faired_surface=current_hull.surfaces["port"],
        faired_control_points=current,
        faired_hull=current_hull,
        iterations=int(accepted),
        converged=True,
        max_point_shift_m=shift,
        before_fairness=before_fairness,
        after_fairness=after_fairness,
        energy_reduction_pct=float(net_reduction),
        before_hydrostatics=before_hydro,
        after_hydrostatics=after_hydro,
        accepted_steps=accepted,
        notes=(
            "Control-net energy uses weighted second/third differences on (y, z). "
            "Rabl fairness_energy is the lines-plan strain energy. "
            "A step is accepted only when control-net energy falls, Rabl energy "
            "does not rise, the mesh stays watertight, and hydrostatic drift stays "
            "inside the configured tolerances."
        ),
        extra={
            "control_net_energy_reduction_pct": float(net_reduction),
            "rabl_energy_reduction_pct": float(rabl_reduction),
        },
    )


def perturb_interior_controls(
    controls: np.ndarray,
    *,
    amplitude_m: float = 0.020,
) -> np.ndarray:
    """Inject a deterministic high-frequency interior bump for the fairing test."""
    amplitude = _require_real("amplitude_m", amplitude_m)
    if amplitude < 0.015 or amplitude > 0.025:
        raise FairingOptimizerError("amplitude_m must lie in [0.015, 0.025].")
    net = np.asarray(controls, dtype=np.float64).copy()
    nu, nv, _ = net.shape
    if nu < 6 or nv < 6:
        raise FairingOptimizerError("control net is too small to perturb.")
    for i in range(2, nu - 2):
        for j in range(2, nv - 2):
            sign = 1.0 if ((i + j) % 2 == 0) else -1.0
            net[i, j, 1] += 0.25 * sign * amplitude
            net[i, j, 2] += sign * amplitude
    net[:, 0, 1] = 0.0
    net[:, :, 1] = np.maximum(net[:, :, 1], 0.0)
    net[-1, :, 1] = 0.0
    return net
