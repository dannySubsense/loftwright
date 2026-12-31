"""Classic yacht design ratios derived from a hydrostatic solution.

``dl_ratio`` uses the customary imperial definition
``Disp_long_tons / (0.01 * LWL_ft)^3``. ``volume_over_lwl_cubed`` is the
SI volumetric counterpart ``volume_m3 / lwl_m^3``. Longitudinal centres
are reported as percentages of LWL measured from the bow forward
perpendicular, matching the usual yacht-design convention.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from loftwright.domain.hull import HullParameters
from loftwright.domain.hydrostatics import HydrostaticState
from loftwright.hull.mesh import TriangleMesh
from loftwright.hydrostatics.geometry import clip_polygon, rotation_matrix, waterplane_normal_offset
from loftwright.hydrostatics.solver import _section_area

METRES_PER_FOOT = 0.3048
KG_PER_LONG_TON = 1016.0469088


@dataclass(frozen=True)
class YachtRatios:
    """Dimensionless yacht ratios and the sectional-area curve."""

    dl_ratio: float
    volume_over_lwl_cubed: float
    lwl_to_bwl: float
    bwl_to_canoe_draft: float
    lcb_pct_lwl: float
    lcf_pct_lwl: float
    lcb_minus_lcf_pct_lwl: float
    wetted_surface_m2: float
    wetted_surface_ratio: float
    sectional_area_x_m: tuple[float, ...]
    sectional_area_m2: tuple[float, ...]
    sectional_area_x_norm: tuple[float, ...]
    cb: float
    cp: float
    cm: float
    cwp: float
    lwl_m: float
    bwl_m: float
    canoe_draft_m: float


def _layout_fp_ap(params: HullParameters) -> tuple[float, float]:
    overhang = params.loa_m - params.lwl_m
    x_fp = params.loa_m - 0.70 * overhang
    x_ap = x_fp - params.lwl_m
    if x_ap < 0.02:
        x_ap = 0.02
        x_fp = x_ap + params.lwl_m
        if x_fp > params.loa_m - 0.02:
            x_fp = params.loa_m - 0.02
            x_ap = max(0.0, x_fp - params.lwl_m)
    return x_fp, x_ap


def waterplane_intersection_points(
    mesh: TriangleMesh,
    *,
    waterline_z_m: float = 0.0,
    heel_deg: float = 0.0,
    trim_deg: float = 0.0,
) -> np.ndarray:
    """Intersect mesh edges with the waterplane and return the hit points."""
    normal, offset = waterplane_normal_offset(waterline_z_m, heel_deg, trim_deg)
    vertices = mesh.vertices
    scale = max(1.0, float(np.max(vertices.max(axis=0) - vertices.min(axis=0))))
    eps = 1e-12 * scale
    hits: list[np.ndarray] = []
    seen: set[tuple[int, int]] = set()
    for face in mesh.faces:
        for i in range(3):
            a_idx = int(face[i])
            b_idx = int(face[(i + 1) % 3])
            edge = (a_idx, b_idx) if a_idx < b_idx else (b_idx, a_idx)
            if edge in seen:
                continue
            seen.add(edge)
            a = vertices[a_idx]
            b = vertices[b_idx]
            da = float(np.dot(normal, a) - offset)
            db = float(np.dot(normal, b) - offset)
            if abs(da) <= eps:
                hits.append(a.copy())
            if abs(db) <= eps:
                hits.append(b.copy())
            if da * db < 0.0:
                t = da / (da - db)
                hits.append(a + t * (b - a))
    if not hits:
        return np.zeros((0, 3), dtype=np.float64)
    return np.vstack(hits)


def waterplane_principal_dims(
    mesh: TriangleMesh,
    *,
    waterline_z_m: float = 0.0,
    heel_deg: float = 0.0,
    trim_deg: float = 0.0,
) -> tuple[float, float]:
    """Return ``(lwl, bwl)`` in the waterplane frame.

    Intersection points are projected onto the orthonormal waterplane axes
    ``(rot[0], rot[1])``. At zero heel and trim those axes coincide with
    hull-frame X and Y, so upright values stay bit-for-bit identical to a
    hull-frame span.
    """
    hits = waterplane_intersection_points(
        mesh,
        waterline_z_m=waterline_z_m,
        heel_deg=heel_deg,
        trim_deg=trim_deg,
    )
    if len(hits) < 2:
        return 0.0, 0.0
    rot = rotation_matrix(heel_deg, trim_deg)
    u = hits @ rot[0]
    v = hits @ rot[1]
    lwl = float(u.max() - u.min())
    bwl = float(v.max() - v.min())
    return lwl, bwl


def wetted_surface_m2(
    mesh: TriangleMesh,
    *,
    waterline_z_m: float = 0.0,
    heel_deg: float = 0.0,
    trim_deg: float = 0.0,
) -> float:
    """Area of the hull surface on the submerged side of the waterplane."""
    normal, offset = waterplane_normal_offset(waterline_z_m, heel_deg, trim_deg)
    vertices = mesh.vertices
    scale = max(1.0, float(np.max(vertices.max(axis=0) - vertices.min(axis=0))))
    eps = 1e-12 * scale
    triangles = vertices[mesh.faces]
    dist = triangles @ normal - offset
    area = 0.0
    for index, tri in enumerate(triangles):
        below = dist[index] <= eps
        if np.all(below):
            area += 0.5 * float(np.linalg.norm(np.cross(tri[1] - tri[0], tri[2] - tri[0])))
            continue
        if not np.any(below):
            continue
        clipped = clip_polygon(list(tri), normal, offset, eps)
        if len(clipped) < 3:
            continue
        origin = clipped[0]
        for i in range(1, len(clipped) - 1):
            area += 0.5 * float(np.linalg.norm(np.cross(clipped[i] - origin, clipped[i + 1] - origin)))
    return area


def sectional_area_curve(
    mesh: TriangleMesh,
    params: HullParameters,
    *,
    waterline_z_m: float = 0.0,
    n_stations: int = 21,
) -> tuple[tuple[float, ...], tuple[float, ...], tuple[float, ...]]:
    """Return station X, submerged area, and X normalized on [0, 1] from AP to FP."""
    x_fp, x_ap = _layout_fp_ap(params)
    xs = np.linspace(x_ap, x_fp, n_stations)
    areas = tuple(float(_section_area(mesh, float(x), waterline_z_m)) for x in xs)
    span = max(x_fp - x_ap, 1e-12)
    x_norm = tuple(float((x - x_ap) / span) for x in xs)
    return tuple(float(x) for x in xs), areas, x_norm


def compute_yacht_ratios(
    params: HullParameters,
    hydro: HydrostaticState,
    mesh: TriangleMesh,
    *,
    waterline_z_m: float = 0.0,
    n_sac_stations: int = 21,
) -> YachtRatios:
    """Compute classic yacht ratios for one upright hydrostatic solution."""
    if params.canoe_body_draft_m is None:
        raise ValueError("canoe_body_draft_m is required to compute yacht ratios.")
    lwl = float(params.lwl_m)
    _measured_lwl, bwl = waterplane_principal_dims(
        mesh,
        waterline_z_m=waterline_z_m,
        heel_deg=hydro.heel_deg,
        trim_deg=hydro.trim_deg,
    )
    if bwl <= 0.0:
        bwl = float(params.beam_m)
    canoe = float(params.canoe_body_draft_m)
    x_fp, _x_ap = _layout_fp_ap(params)
    lcb_pct = 100.0 * (x_fp - hydro.lcb_m) / lwl
    lcf_pct = 100.0 * (x_fp - hydro.lcf_m) / lwl
    disp_long_tons = hydro.displacement_kg / KG_PER_LONG_TON
    lwl_ft = lwl / METRES_PER_FOOT
    dl = disp_long_tons / (0.01 * lwl_ft) ** 3
    sw = wetted_surface_m2(mesh, waterline_z_m=waterline_z_m, heel_deg=hydro.heel_deg, trim_deg=hydro.trim_deg)
    vol = hydro.displacement_m3
    sac_x, sac_a, sac_n = sectional_area_curve(
        mesh, params, waterline_z_m=waterline_z_m, n_stations=n_sac_stations
    )
    return YachtRatios(
        dl_ratio=float(dl),
        volume_over_lwl_cubed=float(vol / (lwl ** 3)),
        lwl_to_bwl=float(lwl / bwl),
        bwl_to_canoe_draft=float(bwl / canoe),
        lcb_pct_lwl=float(lcb_pct),
        lcf_pct_lwl=float(lcf_pct),
        lcb_minus_lcf_pct_lwl=float(lcb_pct - lcf_pct),
        wetted_surface_m2=float(sw),
        wetted_surface_ratio=float(sw / (vol ** (2.0 / 3.0))),
        sectional_area_x_m=sac_x,
        sectional_area_m2=sac_a,
        sectional_area_x_norm=sac_n,
        cb=float(hydro.cb),
        cp=float(hydro.cp),
        cm=float(hydro.cm),
        cwp=float(hydro.cwp),
        lwl_m=lwl,
        bwl_m=float(bwl),
        canoe_draft_m=canoe,
    )


LCB_REPORT_GRID = (81, 49)
LCB_CONVERGENCE_GRID = (41, 25)


@lru_cache(maxsize=32)
def _report_built_lcb_cached(params: HullParameters) -> dict[str, object]:
    """Measure built LCB on the 81x49 grid and the 41x25 convergence grid."""
    from loftwright.hull.generator import generate_hull
    from loftwright.hydrostatics.solver import compute_hydrostatics

    def measure(n_stations: int, n_points: int) -> float:
        generated = generate_hull(
            params,
            n_stations=n_stations,
            n_points_per_half_station=n_points,
        )
        hydro = compute_hydrostatics(generated.mesh)
        return float(compute_yacht_ratios(params, hydro, generated.mesh).lcb_pct_lwl)

    built = measure(*LCB_REPORT_GRID)
    coarser = measure(*LCB_CONVERGENCE_GRID)
    return {
        "requested": float(params.lcb_pct_lwl),
        "built": built,
        "grid": "81x49",
        "convergence_grid": "41x25",
        "convergence_error_pct": abs(built - coarser),
    }


def report_built_lcb(params: HullParameters) -> dict[str, object]:
    """Return a copy of the cached built-LCB report."""
    return dict(_report_built_lcb_cached(params))
