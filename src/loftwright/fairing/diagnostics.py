"""Mathematical fairness diagnostics for lines-plan curves.

Numerical fairness tolerances in this module are explicit Loftwright
engineering choices. S. S. Rabl's 1941 fairing book is graphical: it
teaches diagonals, battens, and the eye, and it does not publish numerical
curvature, residual, or consistency tolerances. The values below are
therefore Loftwright defaults, not historical constants.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from typing import Sequence

import numpy as np

from loftwright.domain.hydrostatics import FairnessDiagnostics, SectionCurve, SectionSet
from loftwright.fairing.rabl import (
    DEFAULT_DIAGONALS,
    DiagonalSpec,
    batten_residual_test,
    extract_buttocks,
    extract_diagonal_curves,
    extract_waterlines,
    lines_consistency,
)

# Loftwright engineering choices. Not taken from Rabl (1941).
CURVATURE_NOISE_TOL_1_M = 0.015
CURVATURE_SPIKE_RATIO_WARN = 4.0
BATTEN_RESIDUAL_WARN_MM = 2.0
CONSISTENCY_TOL_M = 0.002

FAIRNESS_TOLERANCE_NOTES = (
    "Numerical fairness tolerances are explicit Loftwright engineering choices. "
    "Rabl's 1941 book is graphical and gives no numerical tolerances. "
    f"Curvature sign changes ignore |kappa| < {CURVATURE_NOISE_TOL_1_M} 1/m. "
    f"Batten residuals above {BATTEN_RESIDUAL_WARN_MM} mm and cross-view errors "
    f"above {CONSISTENCY_TOL_M * 1000.0:.1f} mm are treated as unfair for reporting."
)


@dataclass(frozen=True)
class LineFairness:
    """Per-line discrete fairness metrics."""

    name: str
    kind: str
    max_abs_curvature_1_m: float
    rms_curvature_1_m: float
    inflection_count: int
    max_curvature_jump_1_m: float
    spike_ratio: float
    strain_energy: float
    max_batten_residual_mm: float
    worst_station_x_m: float | None


@dataclass(frozen=True)
class FairnessReport:
    """Aggregate fairness report plus the ADR-001 summary record."""

    diagnostics: FairnessDiagnostics
    lines: tuple[LineFairness, ...]
    max_curvature_jump_1_m: float
    max_spike_ratio: float
    total_strain_energy: float
    max_batten_residual_mm: float
    worst_batten_line: str | None
    worst_batten_station_x_m: float | None
    consistency_max_error_mm: float
    notes: str
    sac: LineFairness | None = None
    sac_max_batten_residual_m2: float = 0.0


def _as_xy(curve_x: np.ndarray, curve_v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    order = np.argsort(curve_x, kind="mergesort")
    xs = np.asarray(curve_x, dtype=np.float64)[order]
    vs = np.asarray(curve_v, dtype=np.float64)[order]
    keep = np.ones(len(xs), dtype=bool)
    keep[1:] = np.diff(xs) > 1e-12
    return xs[keep], vs[keep]


def discrete_curvature(x: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return interior abscissae and signed discrete curvature (1/m).

    Curvature uses the three-point Menger formula on the polyline ``(x, v)``.
    """
    xs, vs = _as_xy(x, v)
    if len(xs) < 3:
        return np.zeros(0, dtype=np.float64), np.zeros(0, dtype=np.float64)
    kappas = []
    positions = []
    for i in range(1, len(xs) - 1):
        ax, ay = xs[i] - xs[i - 1], vs[i] - vs[i - 1]
        bx, by = xs[i + 1] - xs[i], vs[i + 1] - vs[i]
        cx, cy = xs[i + 1] - xs[i - 1], vs[i + 1] - vs[i - 1]
        la = math.hypot(ax, ay)
        lb = math.hypot(bx, by)
        lc = math.hypot(cx, cy)
        denom = la * lb * lc
        if denom <= 1e-18:
            kappa = 0.0
        else:
            kappa = 2.0 * (ax * by - ay * bx) / denom
        kappas.append(kappa)
        positions.append(xs[i])
    return np.asarray(positions, dtype=np.float64), np.asarray(kappas, dtype=np.float64)


def _inflection_count(kappa: np.ndarray, noise: float) -> int:
    signs: list[int] = []
    for value in kappa:
        if abs(float(value)) < noise:
            continue
        signs.append(1 if value > 0.0 else -1)
    count = 0
    for i in range(1, len(signs)):
        if signs[i] != signs[i - 1]:
            count += 1
    return count


def _strain_energy(x: np.ndarray, v: np.ndarray, kappa_x: np.ndarray, kappa: np.ndarray) -> float:
    if len(kappa) == 0:
        return 0.0
    xs, vs = _as_xy(x, v)
    energy = 0.0
    for i, kx in enumerate(kappa_x):
        # Arc length of the two adjacent segments, split evenly.
        idx = int(np.argmin(np.abs(xs - kx)))
        ds = 0.0
        if idx > 0:
            ds += 0.5 * math.hypot(xs[idx] - xs[idx - 1], vs[idx] - vs[idx - 1])
        if idx < len(xs) - 1:
            ds += 0.5 * math.hypot(xs[idx + 1] - xs[idx], vs[idx + 1] - vs[idx])
        energy += float(kappa[i] ** 2) * ds
    return energy


def _line_metrics(name: str, kind: str, x: np.ndarray, v: np.ndarray) -> LineFairness:
    xs, vs = _as_xy(x, v)
    kx, kappa = discrete_curvature(xs, vs)
    abs_k = np.abs(kappa) if len(kappa) else np.zeros(1)
    max_abs = float(np.max(abs_k)) if len(kappa) else 0.0
    rms = float(math.sqrt(float(np.mean(kappa ** 2)))) if len(kappa) else 0.0
    jumps = np.abs(np.diff(kappa)) if len(kappa) >= 2 else np.zeros(1)
    max_jump = float(np.max(jumps)) if len(kappa) >= 2 else 0.0
    median = float(np.median(abs_k)) if len(kappa) else 0.0
    spike = 0.0 if median <= 1e-12 else max_abs / median
    energy = _strain_energy(xs, vs, kx, kappa)
    if len(xs) >= 4:
        batten = batten_residual_test(xs, vs, line_name=name)
        max_res = batten.max_abs_residual_mm
        worst = batten.worst_station_x_m
    else:
        max_res = 0.0
        worst = None
    return LineFairness(
        name=name,
        kind=kind,
        max_abs_curvature_1_m=max_abs,
        rms_curvature_1_m=min(rms, max_abs) if max_abs > 0.0 else 0.0,
        inflection_count=_inflection_count(kappa, CURVATURE_NOISE_TOL_1_M),
        max_curvature_jump_1_m=max_jump,
        spike_ratio=spike,
        strain_energy=energy,
        max_batten_residual_mm=max_res,
        worst_station_x_m=worst,
    )


def _stations_of(sections: SectionSet | Sequence[SectionCurve]) -> tuple[SectionCurve, ...]:
    if isinstance(sections, SectionSet):
        return sections.stations
    return tuple(sections)


def compute_fairness_report(
    sections: SectionSet | Sequence[SectionCurve],
    diagonals: Sequence[DiagonalSpec] | None = None,
    *,
    waterline_z_m: Sequence[float] | None = None,
    buttock_y_m: Sequence[float] | None = None,
    sectional_area_x_m: Sequence[float] | None = None,
    sectional_area_m2: Sequence[float] | None = None,
) -> FairnessReport:
    """Compute per-line and aggregate fairness metrics."""
    stations = _stations_of(sections)
    if not stations:
        raise ValueError("fairness diagnostics require station curves.")
    specs = tuple(diagonals) if diagonals is not None else DEFAULT_DIAGONALS
    if isinstance(sections, SectionSet) and sections.waterlines:
        waterlines = sections.waterlines
    else:
        levels = tuple(waterline_z_m) if waterline_z_m is not None else (-0.45, -0.28, -0.12, 0.0)
        waterlines = extract_waterlines(stations, levels)
    if isinstance(sections, SectionSet) and sections.buttocks:
        buttocks = sections.buttocks
    else:
        levels_y = tuple(buttock_y_m) if buttock_y_m is not None else (0.4, 0.8, 1.2)
        buttocks = extract_buttocks(stations, levels_y)
    diagonal_curves = extract_diagonal_curves(stations, specs)

    lines: list[LineFairness] = []
    for curve in waterlines:
        xs = np.array([p[0] for p in curve.points], dtype=np.float64)
        ys = np.array([p[1] for p in curve.points], dtype=np.float64)
        if len(xs) >= 3:
            lines.append(_line_metrics(f"WL z={curve.offset_m:.3f}", "waterline", xs, ys))
    for curve in buttocks:
        xs = np.array([p[0] for p in curve.points], dtype=np.float64)
        zs = np.array([p[2] for p in curve.points], dtype=np.float64)
        if len(xs) >= 3:
            lines.append(_line_metrics(f"BT y={curve.offset_m:.3f}", "buttock", xs, zs))
    for curve in diagonal_curves:
        if len(curve.points) < 3:
            continue
        xs = np.array([hit.station_x_m for hit in curve.points], dtype=np.float64)
        ss = np.array([hit.s_m for hit in curve.points], dtype=np.float64)
        lines.append(_line_metrics(curve.spec.name, "diagonal", xs, ss))
    sac_line: LineFairness | None = None
    sac_residual_m2 = 0.0
    if sectional_area_x_m is not None and sectional_area_m2 is not None:
        sac_x = np.asarray(sectional_area_x_m, dtype=np.float64)
        sac_a = np.asarray(sectional_area_m2, dtype=np.float64)
        if len(sac_x) >= 4:
            sac_line = _line_metrics("SAC", "sectional_area", sac_x, sac_a)
            sac_residual_m2 = sac_line.max_batten_residual_mm / 1000.0

    if not lines:
        raise ValueError("no fairable lines could be extracted from the sections.")

    max_abs = max(line.max_abs_curvature_1_m for line in lines)
    rms_vals = [line.rms_curvature_1_m for line in lines]
    rms = float(math.sqrt(sum(v * v for v in rms_vals) / len(rms_vals)))
    if rms > max_abs:
        rms = max_abs
    inflections = int(sum(line.inflection_count for line in lines))
    max_jump = max(line.max_curvature_jump_1_m for line in lines)
    max_spike = max(line.spike_ratio for line in lines)
    energy = float(sum(line.strain_energy for line in lines))
    worst_line = max(lines, key=lambda item: item.max_batten_residual_mm)
    consistency = lines_consistency(stations, waterlines, buttocks, diagonal_curves, tolerance_m=CONSISTENCY_TOL_M)

    payload = {
        "max_curvature_jump_1_m": max_jump,
        "max_spike_ratio": max_spike,
        "total_strain_energy": energy,
        "max_batten_residual_mm": worst_line.max_batten_residual_mm,
        "worst_batten_line": worst_line.name,
        "worst_batten_station_x_m": worst_line.worst_station_x_m,
        "consistency_max_error_mm": consistency.max_error_mm,
        "sac_max_batten_residual_m2": sac_residual_m2,
        "sac": None
        if sac_line is None
        else {
            "max_batten_residual_m2": sac_residual_m2,
            "worst_station_x_m": sac_line.worst_station_x_m,
            "max_abs_curvature": sac_line.max_abs_curvature_1_m,
        },
        "tolerances": FAIRNESS_TOLERANCE_NOTES,
        "lines": [
            {
                "name": line.name,
                "kind": line.kind,
                "max_abs_curvature_1_m": line.max_abs_curvature_1_m,
                "rms_curvature_1_m": line.rms_curvature_1_m,
                "inflection_count": line.inflection_count,
                "max_curvature_jump_1_m": line.max_curvature_jump_1_m,
                "spike_ratio": line.spike_ratio,
                "strain_energy": line.strain_energy,
                "max_batten_residual_mm": line.max_batten_residual_mm,
                "worst_station_x_m": line.worst_station_x_m,
            }
            for line in lines
        ],
    }
    notes = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    diagnostics = FairnessDiagnostics(
        max_abs_curvature_1_m=max_abs,
        rms_curvature_1_m=rms,
        inflection_count=inflections,
        notes=notes,
    )
    return FairnessReport(
        diagnostics=diagnostics,
        lines=tuple(lines),
        max_curvature_jump_1_m=max_jump,
        max_spike_ratio=max_spike,
        total_strain_energy=energy,
        max_batten_residual_mm=worst_line.max_batten_residual_mm,
        worst_batten_line=worst_line.name,
        worst_batten_station_x_m=worst_line.worst_station_x_m,
        consistency_max_error_mm=consistency.max_error_mm,
        notes=FAIRNESS_TOLERANCE_NOTES,
        sac=sac_line,
        sac_max_batten_residual_m2=sac_residual_m2,
    )


def compute_fairness_diagnostics(
    sections: SectionSet | Sequence[SectionCurve],
    diagonals: Sequence[DiagonalSpec] | None = None,
    **kwargs: object,
) -> FairnessDiagnostics:
    """Return ADR-001 ``FairnessDiagnostics`` populated from the fairness report.

    Extra per-line metrics are stored as deterministic JSON in ``notes``.
    """
    report = compute_fairness_report(sections, diagonals, **kwargs)  # type: ignore[arg-type]
    return report.diagnostics


def compute_rabl_diagnostics(
    sections: SectionSet | Sequence[SectionCurve],
    diagonals: Sequence[DiagonalSpec] | None = None,
    **kwargs: object,
) -> dict[str, object]:
    """Return JSON-ready Rabl fairness energy and curvature-reversal counts."""
    report = compute_fairness_report(sections, diagonals, **kwargs)  # type: ignore[arg-type]
    reversals = {
        "station": 0,
        "waterline": 0,
        "buttock": 0,
        "diagonal": 0,
    }
    stations = _stations_of(sections)
    for curve in stations:
        ys = np.array([p[1] for p in curve.points], dtype=np.float64)
        zs = np.array([p[2] for p in curve.points], dtype=np.float64)
        if len(zs) >= 3:
            _, kappa = discrete_curvature(zs, ys)
            reversals["station"] += _inflection_count(kappa, CURVATURE_NOISE_TOL_1_M)
    for line in report.lines:
        if line.kind in reversals:
            reversals[line.kind] += int(line.inflection_count)
    return {
        "fairness_energy": float(report.total_strain_energy),
        "reversal_count": int(sum(reversals.values())),
        "reversals": reversals,
        "max_abs_curvature_1_m": float(report.diagnostics.max_abs_curvature_1_m),
        "rms_curvature_1_m": float(report.diagnostics.rms_curvature_1_m),
        "inflection_count": int(report.diagnostics.inflection_count),
        "max_batten_residual_mm": float(report.max_batten_residual_mm),
        "consistency_max_error_mm": float(report.consistency_max_error_mm),
        "worst_batten_line": report.worst_batten_line,
    }
