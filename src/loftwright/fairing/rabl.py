"""Clean-room implementation of classical graphical fairing lines.

The methods follow the public geometric ideas in S. S. Rabl, *Ship and
Aircraft Fairing and Development* (1941): body-plan diagonals, developed
diagonal distances, waterlines, buttocks, the nail-pulling / batten test,
conic (affine) projection of a master section, and a classical offset
table. No text, tables, or figures from that book are copied here.

A diagonal plane contains a line parallel to +X. In the body plan it
appears as a ray from ``(y, z) = (0, z0_m)`` at ``angle_deg`` below the
horizontal. True distance along the diagonal is
``s = sqrt(y^2 + (z - z0_m)^2)``.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable, Sequence

import numpy as np

from loftwright.domain.hydrostatics import SectionCurve, SectionSet
from loftwright.fairing.spline import leave_one_out_residuals

# Intersection uniqueness and on-curve tolerances, metres.
_HIT_EPS_M = 1e-9
_MULTI_SEP_M = 1e-6


@dataclass(frozen=True)
class DiagonalSpec:
    """One body-plan diagonal ray.

    ``angle_deg`` is measured below the horizontal. The ray starts at
    ``(y, z) = (0, z0_m)`` and runs toward increasing |Y| and decreasing Z.
    """

    name: str
    z0_m: float
    angle_deg: float

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip() or "\x00" in self.name:
            raise ValueError("DiagonalSpec.name must be a non-empty string.")
        if not math.isfinite(self.z0_m):
            raise ValueError("DiagonalSpec.z0_m must be finite.")
        if not math.isfinite(self.angle_deg) or self.angle_deg <= 0.0 or self.angle_deg >= 90.0:
            raise ValueError("DiagonalSpec.angle_deg must be in (0, 90).")

    @property
    def direction_yz(self) -> tuple[float, float]:
        theta = math.radians(self.angle_deg)
        return (math.cos(theta), -math.sin(theta))


# Defaults chosen so D1..D4 cross a typical midship bilge roughly normal
# to the sections of the 39 ft reference canoe body. They are Loftwright
# layout choices, not transcribed plate coordinates.
DEFAULT_DIAGONALS: tuple[DiagonalSpec, ...] = (
    DiagonalSpec("D1", 0.42, 18.0),
    DiagonalSpec("D2", 0.18, 32.0),
    DiagonalSpec("D3", -0.02, 46.0),
    DiagonalSpec("D4", -0.22, 62.0),
)


def default_diagonals() -> tuple[DiagonalSpec, ...]:
    """Return the four default Rabl diagonals ``D1``..``D4``."""
    return DEFAULT_DIAGONALS


@dataclass(frozen=True)
class DiagonalIntersection:
    """One station / diagonal hit in the body plan."""

    station_x_m: float
    y_m: float
    z_m: float
    s_m: float
    hit_count: int
    multi_intersection: bool
    hits: tuple[tuple[float, float, float], ...]


@dataclass(frozen=True)
class DiagonalCurve:
    """Developed diagonal: true distance ``s`` versus station X."""

    spec: DiagonalSpec
    points: tuple[DiagonalIntersection, ...]
    ending_fwd_x_m: float | None
    ending_aft_x_m: float | None
    multi_intersection_stations: tuple[float, ...]


@dataclass(frozen=True)
class BattenResidual:
    """Leave-one-out residual at one interior station of one line."""

    line_name: str
    station_x_m: float
    residual_m: float
    residual_mm: float
    abs_residual_m: float
    abs_residual_mm: float


@dataclass(frozen=True)
class BattenResidualReport:
    """Rabl nail-pulling / batten residuals for one faired line."""

    line_name: str
    residuals: tuple[BattenResidual, ...]
    max_abs_residual_m: float
    max_abs_residual_mm: float
    worst_station_x_m: float | None
    worst_residual_m: float


@dataclass(frozen=True)
class LinesConsistencyReport:
    """Cross-view projection agreement among the lines-plan views."""

    max_error_m: float
    max_error_mm: float
    station_waterline_max_m: float
    station_buttock_max_m: float
    station_diagonal_max_m: float
    n_comparisons: int
    notes: str


@dataclass(frozen=True)
class OffsetTable:
    """Deterministic classical offset table.

    Rows follow increasing station X. Half-breadths and heights are metres.
    Missing intersections are stored as ``None``.
    """

    station_x_m: tuple[float, ...]
    waterline_z_m: tuple[float, ...]
    buttock_y_m: tuple[float, ...]
    diagonal_names: tuple[str, ...]
    waterline_half_breadths_m: tuple[tuple[float | None, ...], ...]
    buttock_heights_m: tuple[tuple[float | None, ...], ...]
    diagonal_s_m: tuple[tuple[float | None, ...], ...]
    sheer_y_m: tuple[float, ...]
    sheer_z_m: tuple[float, ...]
    keel_z_m: tuple[float, ...]


@dataclass(frozen=True)
class SectionFamilySpread:
    """How closely stations belong to one affine geometric family."""

    rms_normalized_error: float
    max_normalized_error: float
    n_stations: int
    notes: str


@dataclass(frozen=True)
class RablMenuSpec:
    """One declarative S. S. Rabl menu action for a later Eto workbench."""

    action_id: str
    label: str
    description: str
    requires_diagonals: bool
    contracted: bool = False


RABL_MENU_ITEMS: tuple[RablMenuSpec, ...] = (
    RablMenuSpec(
        "rabl.diagonals_plan",
        "Diagonals plan",
        "Develop D1..D4 true distances on stacked baselines below the half-breadth plan.",
        True,
    ),
    RablMenuSpec(
        "rabl.fairness_report",
        "Fairness report",
        "Report curvature, inflection, strain energy, and cross-view consistency.",
        True,
    ),
    RablMenuSpec(
        "rabl.contracted_view_2x",
        "Contracted view 2x",
        "Redraw the lines plan with 2x longitudinal compression so unfairness is visible.",
        True,
        contracted=True,
    ),
    RablMenuSpec(
        "rabl.batten_test",
        "Batten test",
        "Leave-one-out natural cubic spline residuals (nail-pulling test) on every faired line.",
        True,
    ),
    RablMenuSpec(
        "rabl.conic_projection_sections",
        "Conic projection sections",
        "Affine-scale a master section to each station width and depth.",
        False,
    ),
    RablMenuSpec(
        "rabl.offset_table",
        "Offset table",
        "Write the classical stations-by-waterlines, buttocks, diagonals, sheer, and keel table.",
        True,
    ),
    RablMenuSpec(
        "rabl.fairing_pass_suggestions",
        "Fairing pass suggestions",
        "Name the worst unfair stations from the batten test without mutating geometry.",
        True,
    ),
)


def stations_from_generated(generated: object) -> tuple[SectionCurve, ...]:
    """Convert generated port station grids into ADR-001 station curves."""
    grids = getattr(generated, "station_grids")
    port = np.asarray(grids["port"], dtype=np.float64)
    stations: list[SectionCurve] = []
    for row in port:
        points = tuple((float(p[0]), float(p[1]), float(p[2])) for p in row)
        stations.append(SectionCurve(kind="station", offset_m=float(row[0, 0]), points=points))
    return tuple(stations)


def _as_stations(sections: SectionSet | Sequence[SectionCurve]) -> tuple[SectionCurve, ...]:
    if isinstance(sections, SectionSet):
        stations = sections.stations
    else:
        stations = tuple(sections)
    if not stations:
        raise ValueError("at least one station curve is required.")
    cleaned: list[SectionCurve] = []
    for index, curve in enumerate(stations):
        if not isinstance(curve, SectionCurve) or curve.kind != "station":
            raise ValueError(f"stations[{index}] must be a station SectionCurve.")
        cleaned.append(curve)
    cleaned.sort(key=lambda item: item.offset_m)
    return tuple(cleaned)


def _station_yz(curve: SectionCurve) -> np.ndarray:
    pts = np.asarray(curve.points, dtype=np.float64)
    # Port half-section: keep y >= 0 and sort from keel toward sheer by arc.
    yz = np.column_stack([np.abs(pts[:, 1]), pts[:, 2]])
    return yz


def _polyline_hits_horizontal(yz: np.ndarray, z_target: float) -> list[float]:
    hits: list[float] = []
    for i in range(len(yz) - 1):
        y0, z0 = float(yz[i, 0]), float(yz[i, 1])
        y1, z1 = float(yz[i + 1, 0]), float(yz[i + 1, 1])
        if abs(z0 - z_target) <= _HIT_EPS_M:
            hits.append(y0)
        dz = z1 - z0
        if abs(dz) <= 1e-15:
            continue
        t = (z_target - z0) / dz
        if 0.0 < t < 1.0 - 1e-15:
            hits.append(y0 + t * (y1 - y0))
    if abs(float(yz[-1, 1]) - z_target) <= _HIT_EPS_M:
        hits.append(float(yz[-1, 0]))
    return _unique_sorted(hits)


def _polyline_hits_vertical(yz: np.ndarray, y_target: float) -> list[float]:
    hits: list[float] = []
    for i in range(len(yz) - 1):
        y0, z0 = float(yz[i, 0]), float(yz[i, 1])
        y1, z1 = float(yz[i + 1, 0]), float(yz[i + 1, 1])
        if abs(y0 - y_target) <= _HIT_EPS_M:
            hits.append(z0)
        dy = y1 - y0
        if abs(dy) <= 1e-15:
            continue
        t = (y_target - y0) / dy
        if 0.0 < t < 1.0 - 1e-15:
            hits.append(z0 + t * (z1 - z0))
    if abs(float(yz[-1, 0]) - y_target) <= _HIT_EPS_M:
        hits.append(float(yz[-1, 1]))
    return _unique_sorted(hits)


def _unique_sorted(values: Iterable[float], sep: float = _MULTI_SEP_M) -> list[float]:
    ordered = sorted(float(v) for v in values)
    unique: list[float] = []
    for value in ordered:
        if not unique or abs(value - unique[-1]) > sep:
            unique.append(value)
    return unique


def _ray_segment_hit(
    origin: np.ndarray,
    direction: np.ndarray,
    a: np.ndarray,
    b: np.ndarray,
) -> tuple[float, float, float] | None:
    """Intersect a 2D ray with a segment. Returns ``(s, y, z)`` or ``None``."""
    edge = b - a
    matrix = np.array([[direction[0], -edge[0]], [direction[1], -edge[1]]], dtype=np.float64)
    det = float(matrix[0, 0] * matrix[1, 1] - matrix[0, 1] * matrix[1, 0])
    if abs(det) <= 1e-15:
        return None
    rhs = a - origin
    s = float((rhs[0] * matrix[1, 1] - matrix[0, 1] * rhs[1]) / det)
    t = float((matrix[0, 0] * rhs[1] - rhs[0] * matrix[1, 0]) / det)
    if s < -_HIT_EPS_M or t < -_HIT_EPS_M or t > 1.0 + _HIT_EPS_M:
        return None
    s = max(0.0, s)
    t = min(1.0, max(0.0, t))
    point = a + t * edge
    return s, float(point[0]), float(point[1])


def _diagonal_hits(yz: np.ndarray, spec: DiagonalSpec) -> list[tuple[float, float, float]]:
    origin = np.array([0.0, spec.z0_m], dtype=np.float64)
    direction = np.array(spec.direction_yz, dtype=np.float64)
    hits: list[tuple[float, float, float]] = []
    for i in range(len(yz) - 1):
        hit = _ray_segment_hit(origin, direction, yz[i], yz[i + 1])
        if hit is None:
            continue
        s, y, z = hit
        true_s = math.hypot(y, z - spec.z0_m)
        hits.append((true_s, y, z))
    unique: list[tuple[float, float, float]] = []
    for item in sorted(hits, key=lambda row: row[0]):
        if not unique or abs(item[0] - unique[-1][0]) > _MULTI_SEP_M:
            unique.append(item)
    return unique


def _centreline_profile(stations: Sequence[SectionCurve]) -> tuple[np.ndarray, np.ndarray]:
    xs = []
    zs = []
    for curve in stations:
        pts = np.asarray(curve.points, dtype=np.float64)
        keel = pts[np.argmin(np.abs(pts[:, 1]))]
        xs.append(float(curve.offset_m))
        zs.append(float(keel[2]))
    return np.asarray(xs, dtype=np.float64), np.asarray(zs, dtype=np.float64)


def _profile_crossings(xs: np.ndarray, zs: np.ndarray, z0: float) -> list[float]:
    hits: list[float] = []
    for i in range(len(xs) - 1):
        z_a, z_b = float(zs[i]), float(zs[i + 1])
        if abs(z_a - z0) <= _HIT_EPS_M:
            hits.append(float(xs[i]))
        dz = z_b - z_a
        if abs(dz) <= 1e-15:
            continue
        t = (z0 - z_a) / dz
        if 0.0 < t < 1.0:
            hits.append(float(xs[i] + t * (xs[i + 1] - xs[i])))
    if abs(float(zs[-1]) - z0) <= _HIT_EPS_M:
        hits.append(float(xs[-1]))
    return _unique_sorted(hits, sep=1e-9)


def _classify_diagonal_endings(
    points: Sequence[DiagonalIntersection],
    crossings: Sequence[float],
    station_x: np.ndarray,
) -> tuple[float | None, float | None]:
    """Assign aft and forward endings from the wetted span and keel crossings.

    A diagonal that still has breadth at the aft-most station exits the
    transom: the aft ending is that station (typically ``x = 0``) unless a
    keel crossing lies further aft. A closed diagonal uses the keel
    crossing aft of the wetted span. The forward ending is the keel
    crossing on the bow side of the span.
    """
    if not points:
        if not crossings:
            return None, None
        if len(crossings) == 1:
            return None, float(crossings[0])
        return float(crossings[0]), float(crossings[-1])
    span_aft = float(points[0].station_x_m)
    span_fwd = float(points[-1].station_x_m)
    aft_limit = float(station_x[0]) if len(station_x) else span_aft
    aft_crossings = [float(x) for x in crossings if x <= span_aft + 1e-9]
    fwd_crossings = [float(x) for x in crossings if x >= span_fwd - 1e-9]
    if aft_crossings:
        ending_aft = aft_crossings[-1]
    elif span_aft <= aft_limit + 1e-6:
        ending_aft = aft_limit
    else:
        ending_aft = None
    ending_fwd = fwd_crossings[0] if fwd_crossings else None
    if ending_fwd is None and span_fwd >= float(station_x[-1]) - 1e-6:
        ending_fwd = float(station_x[-1])
    return ending_aft, ending_fwd


def extract_diagonal_curves(
    sections: SectionSet | Sequence[SectionCurve],
    diagonals: Sequence[DiagonalSpec] | None = None,
) -> tuple[DiagonalCurve, ...]:
    """Intersect each station with each diagonal and measure true distance ``s``.

    Multi-intersection stations are recorded on the curve and flagged; the
    stored sample uses the outermost hit (largest ``s``) so a lines plan can
    still be drawn, but callers must inspect ``multi_intersection``.
    """
    stations = _as_stations(sections)
    specs = tuple(diagonals) if diagonals is not None else DEFAULT_DIAGONALS
    xs, keel_z = _centreline_profile(stations)
    curves: list[DiagonalCurve] = []
    for spec in specs:
        if not isinstance(spec, DiagonalSpec):
            raise ValueError("diagonals must be DiagonalSpec records.")
        points: list[DiagonalIntersection] = []
        multi: list[float] = []
        for curve in stations:
            hits = _diagonal_hits(_station_yz(curve), spec)
            if not hits:
                continue
            chosen = hits[-1]
            flagged = len(hits) > 1
            if flagged:
                multi.append(float(curve.offset_m))
            points.append(
                DiagonalIntersection(
                    station_x_m=float(curve.offset_m),
                    y_m=chosen[1],
                    z_m=chosen[2],
                    s_m=chosen[0],
                    hit_count=len(hits),
                    multi_intersection=flagged,
                    hits=tuple(hits),
                )
            )
        crossings = _profile_crossings(xs, keel_z, spec.z0_m)
        ending_aft, ending_fwd = _classify_diagonal_endings(points, crossings, xs)
        curves.append(
            DiagonalCurve(
                spec=spec,
                points=tuple(points),
                ending_fwd_x_m=ending_fwd,
                ending_aft_x_m=ending_aft,
                multi_intersection_stations=tuple(multi),
            )
        )
    return tuple(curves)


def extract_waterlines(
    sections: SectionSet | Sequence[SectionCurve],
    z_levels: Sequence[float],
) -> tuple[SectionCurve, ...]:
    """Intersect stations with horizontal waterplanes and return waterline curves."""
    stations = _as_stations(sections)
    curves: list[SectionCurve] = []
    for z_level in z_levels:
        z = float(z_level)
        if not math.isfinite(z):
            raise ValueError("waterline z levels must be finite.")
        points: list[tuple[float, float, float]] = []
        for curve in stations:
            hits = _polyline_hits_horizontal(_station_yz(curve), z)
            if not hits:
                continue
            y = max(hits)
            points.append((float(curve.offset_m), float(y), z))
        if len(points) >= 2:
            curves.append(SectionCurve(kind="waterline", offset_m=z, points=tuple(points)))
    return tuple(curves)


def extract_buttocks(
    sections: SectionSet | Sequence[SectionCurve],
    y_levels: Sequence[float],
) -> tuple[SectionCurve, ...]:
    """Intersect stations with vertical buttock planes and return buttock curves."""
    stations = _as_stations(sections)
    curves: list[SectionCurve] = []
    for y_level in y_levels:
        y = float(y_level)
        if not math.isfinite(y) or y < 0.0:
            raise ValueError("buttock y levels must be finite and non-negative.")
        points: list[tuple[float, float, float]] = []
        for curve in stations:
            hits = _polyline_hits_vertical(_station_yz(curve), y)
            if not hits:
                continue
            z = min(hits)
            points.append((float(curve.offset_m), y, float(z)))
        if len(points) >= 2:
            curves.append(SectionCurve(kind="buttock", offset_m=y, points=tuple(points)))
    return tuple(curves)


def _interp_xy(points: Sequence[tuple[float, float, float]], x: float, value_index: int) -> float | None:
    if len(points) < 2:
        return None
    xs = np.array([p[0] for p in points], dtype=np.float64)
    vs = np.array([p[value_index] for p in points], dtype=np.float64)
    if x < float(xs.min()) - 1e-12 or x > float(xs.max()) + 1e-12:
        return None
    return float(np.interp(x, xs, vs))


def lines_consistency(
    sections: SectionSet | Sequence[SectionCurve],
    waterlines: Sequence[SectionCurve] | None = None,
    buttocks: Sequence[SectionCurve] | None = None,
    diagonals: Sequence[DiagonalCurve] | Sequence[DiagonalSpec] | None = None,
    *,
    tolerance_m: float = 0.002,
) -> LinesConsistencyReport:
    """Verify that stations, waterlines, buttocks, and diagonals agree.

    ``tolerance_m`` is an explicit Loftwright engineering choice used only
    for the notes string; the returned errors are the measured maxima.
    """
    stations = _as_stations(sections)
    if waterlines is None:
        if isinstance(sections, SectionSet) and sections.waterlines:
            waterlines = sections.waterlines
        else:
            zs = sorted({round(float(p[2]), 6) for curve in stations for p in curve.points})
            waterlines = extract_waterlines(stations, zs[:: max(1, len(zs) // 6)])
    if buttocks is None:
        if isinstance(sections, SectionSet) and sections.buttocks:
            buttocks = sections.buttocks
        else:
            buttocks = extract_buttocks(stations, (0.4, 0.8, 1.2))
    diagonal_curves: tuple[DiagonalCurve, ...]
    if diagonals is None:
        diagonal_curves = extract_diagonal_curves(stations)
    elif diagonals and isinstance(diagonals[0], DiagonalSpec):
        diagonal_curves = extract_diagonal_curves(stations, diagonals)  # type: ignore[arg-type]
    else:
        diagonal_curves = tuple(diagonals)  # type: ignore[arg-type]

    wl_err = 0.0
    bt_err = 0.0
    dg_err = 0.0
    n = 0
    station_yz = {float(curve.offset_m): _station_yz(curve) for curve in stations}

    for waterline in waterlines:
        z = float(waterline.offset_m)
        for x, y, _z in waterline.points:
            yz = station_yz.get(float(x))
            if yz is None:
                # Nearest station if the waterline was sampled independently.
                nearest = min(station_yz, key=lambda sx: abs(sx - float(x)))
                if abs(nearest - float(x)) > 1e-6:
                    continue
                yz = station_yz[nearest]
            hits = _polyline_hits_horizontal(yz, z)
            if not hits:
                continue
            wl_err = max(wl_err, abs(max(hits) - float(y)))
            n += 1

    for buttock in buttocks:
        y = float(buttock.offset_m)
        for x, _y, z in buttock.points:
            yz = station_yz.get(float(x))
            if yz is None:
                nearest = min(station_yz, key=lambda sx: abs(sx - float(x)))
                if abs(nearest - float(x)) > 1e-6:
                    continue
                yz = station_yz[nearest]
            hits = _polyline_hits_vertical(yz, y)
            if not hits:
                continue
            bt_err = max(bt_err, abs(min(hits) - float(z)))
            n += 1

    for diagonal in diagonal_curves:
        for hit in diagonal.points:
            yz = station_yz.get(hit.station_x_m)
            if yz is None:
                continue
            found = _diagonal_hits(yz, diagonal.spec)
            if not found:
                continue
            dg_err = max(dg_err, abs(found[-1][0] - hit.s_m))
            n += 1

    max_err = max(wl_err, bt_err, dg_err)
    status = "within" if max_err <= float(tolerance_m) else "outside"
    notes = (
        f"cross-view max error {max_err * 1000.0:.4f} mm is {status} "
        f"the {float(tolerance_m) * 1000.0:.3f} mm Loftwright tolerance"
    )
    return LinesConsistencyReport(
        max_error_m=max_err,
        max_error_mm=max_err * 1000.0,
        station_waterline_max_m=wl_err,
        station_buttock_max_m=bt_err,
        station_diagonal_max_m=dg_err,
        n_comparisons=n,
        notes=notes,
    )


def batten_residual_test(x: Sequence[float], v: Sequence[float], *, line_name: str = "line") -> BattenResidualReport:
    """Rabl nail-pulling test: leave-one-out natural cubic spline residuals.

    Interior stations are released one at a time. A fair line has residuals
    near zero; a displaced station produces a residual of the same order as
    the displacement. Residuals are reported in metres and millimetres.
    """
    xs = np.asarray(x, dtype=np.float64).reshape(-1)
    vs = np.asarray(v, dtype=np.float64).reshape(-1)
    if xs.shape != vs.shape:
        raise ValueError("x and v must have the same length.")
    if len(xs) < 4:
        raise ValueError("batten_residual_test needs at least four samples.")
    order = np.argsort(xs, kind="mergesort")
    xs = xs[order]
    vs = vs[order]
    raw = leave_one_out_residuals(xs, vs)
    residuals: list[BattenResidual] = []
    worst_abs = -1.0
    worst_x: float | None = None
    worst_signed = 0.0
    for i in range(1, len(xs) - 1):
        signed = float(raw[i])
        item = BattenResidual(
            line_name=line_name,
            station_x_m=float(xs[i]),
            residual_m=signed,
            residual_mm=signed * 1000.0,
            abs_residual_m=abs(signed),
            abs_residual_mm=abs(signed) * 1000.0,
        )
        residuals.append(item)
        if item.abs_residual_m > worst_abs:
            worst_abs = item.abs_residual_m
            worst_x = item.station_x_m
            worst_signed = signed
    if worst_abs < 0.0:
        worst_abs = 0.0
    return BattenResidualReport(
        line_name=line_name,
        residuals=tuple(residuals),
        max_abs_residual_m=worst_abs,
        max_abs_residual_mm=worst_abs * 1000.0,
        worst_station_x_m=worst_x,
        worst_residual_m=worst_signed,
    )


def _section_width_depth(yz: np.ndarray, z_ref: float) -> tuple[float, float, float]:
    width = float(np.max(yz[:, 0]))
    z_keel = float(np.min(yz[:, 1]))
    z_sheer = float(np.max(yz[:, 1]))
    depth = max(z_sheer - z_ref, z_ref - z_keel, 1e-12)
    return width, depth, z_keel


def _as_yz_section(section: SectionCurve | np.ndarray | Sequence[tuple[float, float]]) -> np.ndarray:
    if isinstance(section, SectionCurve):
        return _station_yz(section)
    array = np.asarray(section, dtype=np.float64)
    if array.ndim != 2 or array.shape[1] not in (2, 3):
        raise ValueError("master_section must be a station curve or an (n, 2) / (n, 3) array.")
    if array.shape[1] == 3:
        return np.column_stack([np.abs(array[:, 1]), array[:, 2]])
    return np.column_stack([np.abs(array[:, 0]), array[:, 1]])


def conic_projection_sections(
    master_section: SectionCurve | np.ndarray | Sequence[tuple[float, float]],
    target_half_widths: Sequence[float],
    target_depths: Sequence[float],
    z_ref: float = 0.0,
) -> tuple[np.ndarray, ...]:
    """Affine-scale a master section to each station width and depth.

    This is the classical conic / proportional-section construction: Y is
    scaled by the station half-width ratio and Z by the station depth ratio
    about ``z_ref``. Intermediate stations of an ellipsoid are reproduced
    exactly because an ellipsoid's parallel sections are affine images of
    the master ellipse.
    """
    master = _as_yz_section(master_section)
    if len(target_half_widths) != len(target_depths):
        raise ValueError("target_half_widths and target_depths must have the same length.")
    master_width, master_depth, _ = _section_width_depth(master, z_ref)
    if master_width <= 1e-12 or master_depth <= 1e-12:
        raise ValueError("master section must have positive width and depth.")
    projected: list[np.ndarray] = []
    for width, depth in zip(target_half_widths, target_depths):
        w = float(width)
        d = float(depth)
        if not math.isfinite(w) or not math.isfinite(d) or w < 0.0 or d <= 0.0:
            raise ValueError("target half-widths must be >= 0 and depths must be > 0.")
        scale_y = 0.0 if master_width <= 0.0 else w / master_width
        scale_z = d / master_depth
        yz = np.column_stack(
            [
                master[:, 0] * scale_y,
                z_ref + (master[:, 1] - z_ref) * scale_z,
            ]
        )
        projected.append(yz)
    return tuple(projected)


def section_family_spread(
    sections: SectionSet | Sequence[SectionCurve],
    master_section: SectionCurve | np.ndarray | None = None,
    z_ref: float = 0.0,
) -> SectionFamilySpread:
    """Measure how closely stations are affine images of one master section."""
    stations = _as_stations(sections)
    usable = [curve for curve in stations if float(np.max(np.abs(np.asarray(curve.points)[:, 1]))) > 1e-6]
    if len(usable) < 2:
        raise ValueError("section_family_spread needs at least two non-degenerate stations.")
    if master_section is None:
        master_curve = max(usable, key=lambda curve: float(np.max(np.abs(np.asarray(curve.points)[:, 1]))))
        master = _station_yz(master_curve)
    else:
        master = _as_yz_section(master_section)
    master_width, master_depth, _ = _section_width_depth(master, z_ref)
    errors: list[float] = []
    for curve in usable:
        yz = _station_yz(curve)
        width, depth, _ = _section_width_depth(yz, z_ref)
        projected = conic_projection_sections(master, (width,), (depth,), z_ref=z_ref)[0]
        # Compare normalized shapes on a shared arc-length parameter.
        def _normalize(poly: np.ndarray) -> np.ndarray:
            w = max(float(np.max(poly[:, 0])), 1e-12)
            d = max(float(np.max(np.abs(poly[:, 1] - z_ref))), 1e-12)
            return np.column_stack([poly[:, 0] / w, (poly[:, 1] - z_ref) / d])

        a = _normalize(yz)
        b = _normalize(projected)
        n = min(len(a), len(b), 32)
        ia = np.linspace(0, len(a) - 1, n)
        ib = np.linspace(0, len(b) - 1, n)
        sa = np.vstack([np.interp(ia, np.arange(len(a)), a[:, 0]), np.interp(ia, np.arange(len(a)), a[:, 1])]).T
        sb = np.vstack([np.interp(ib, np.arange(len(b)), b[:, 0]), np.interp(ib, np.arange(len(b)), b[:, 1])]).T
        errors.append(float(np.sqrt(np.mean(np.sum((sa - sb) ** 2, axis=1)))))
    rms = float(math.sqrt(sum(e * e for e in errors) / len(errors)))
    peak = float(max(errors))
    return SectionFamilySpread(
        rms_normalized_error=rms,
        max_normalized_error=peak,
        n_stations=len(usable),
        notes=(
            "Normalized RMS/max deviation of stations from the affine master-section "
            f"family (master width {master_width:.4f} m, depth {master_depth:.4f} m)."
        ),
    )


def rabl_offset_table(
    sections: SectionSet | Sequence[SectionCurve],
    waterlines: Sequence[SectionCurve] | Sequence[float],
    buttocks: Sequence[SectionCurve] | Sequence[float],
    diagonals: Sequence[DiagonalCurve] | Sequence[DiagonalSpec] | None = None,
) -> OffsetTable:
    """Build a deterministic classical offset table.

    ``waterlines`` and ``buttocks`` may be extracted curves or the raw Z / Y
    levels. Stations are sorted by increasing X. Missing hits are ``None``.
    """
    stations = _as_stations(sections)
    if waterlines and isinstance(waterlines[0], SectionCurve):
        wl_curves = tuple(waterlines)  # type: ignore[arg-type]
        z_levels = tuple(float(curve.offset_m) for curve in wl_curves)
    else:
        z_levels = tuple(float(z) for z in waterlines)  # type: ignore[arg-type]
        wl_curves = extract_waterlines(stations, z_levels)
        z_levels = tuple(float(curve.offset_m) for curve in wl_curves) or z_levels
    if buttocks and isinstance(buttocks[0], SectionCurve):
        bt_curves = tuple(buttocks)  # type: ignore[arg-type]
        y_levels = tuple(float(curve.offset_m) for curve in bt_curves)
    else:
        y_levels = tuple(float(y) for y in buttocks)  # type: ignore[arg-type]
        bt_curves = extract_buttocks(stations, y_levels)
        y_levels = tuple(float(curve.offset_m) for curve in bt_curves) or y_levels
    if diagonals is None:
        dg_curves = extract_diagonal_curves(stations)
    elif diagonals and isinstance(diagonals[0], DiagonalSpec):
        dg_curves = extract_diagonal_curves(stations, diagonals)  # type: ignore[arg-type]
    else:
        dg_curves = tuple(diagonals)  # type: ignore[arg-type]

    station_x = tuple(float(curve.offset_m) for curve in stations)
    wl_map = {float(curve.offset_m): {float(p[0]): float(p[1]) for p in curve.points} for curve in wl_curves}
    bt_map = {float(curve.offset_m): {float(p[0]): float(p[2]) for p in curve.points} for curve in bt_curves}
    dg_map = {
        curve.spec.name: {hit.station_x_m: hit.s_m for hit in curve.points} for curve in dg_curves
    }

    waterline_rows: list[tuple[float | None, ...]] = []
    buttock_rows: list[tuple[float | None, ...]] = []
    diagonal_rows: list[tuple[float | None, ...]] = []
    sheer_y: list[float] = []
    sheer_z: list[float] = []
    keel_z: list[float] = []
    for curve in stations:
        x = float(curve.offset_m)
        yz = _station_yz(curve)
        waterline_rows.append(tuple(wl_map.get(z, {}).get(x) for z in z_levels))
        buttock_rows.append(tuple(bt_map.get(y, {}).get(x) for y in y_levels))
        diagonal_rows.append(tuple(dg_map.get(curve_d.spec.name, {}).get(x) for curve_d in dg_curves))
        sheer_y.append(float(yz[-1, 0]))
        sheer_z.append(float(yz[-1, 1]))
        keel_z.append(float(yz[0, 1]))

    return OffsetTable(
        station_x_m=station_x,
        waterline_z_m=tuple(float(z) for z in z_levels),
        buttock_y_m=tuple(float(y) for y in y_levels),
        diagonal_names=tuple(curve.spec.name for curve in dg_curves),
        waterline_half_breadths_m=tuple(waterline_rows),
        buttock_heights_m=tuple(buttock_rows),
        diagonal_s_m=tuple(diagonal_rows),
        sheer_y_m=tuple(sheer_y),
        sheer_z_m=tuple(sheer_z),
        keel_z_m=tuple(keel_z),
    )
