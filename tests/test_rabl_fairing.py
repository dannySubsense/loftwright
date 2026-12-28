"""Analytic and displaced-station checks for the Rabl fairing module."""

from __future__ import annotations

import math

import numpy as np
import pytest

from loftwright.domain.hydrostatics import SectionCurve
from loftwright.fairing.rabl import (
    DEFAULT_DIAGONALS,
    RABL_MENU_ITEMS,
    DiagonalSpec,
    batten_residual_test,
    conic_projection_sections,
    extract_buttocks,
    extract_diagonal_curves,
    extract_waterlines,
    lines_consistency,
    rabl_offset_table,
    section_family_spread,
)


def _station(x: float, yz: list[tuple[float, float]]) -> SectionCurve:
    points = tuple((x, y, z) for y, z in yz)
    return SectionCurve(kind="station", offset_m=x, points=points)


def _box_stations(
    *,
    n: int = 9,
    length: float = 8.0,
    half_beam: float = 1.2,
    keel_z: float = -0.8,
    sheer_z: float = 0.6,
    bump_index: int | None = None,
    bump_y: float = 0.0,
) -> tuple[SectionCurve, ...]:
    stations = []
    xs = np.linspace(0.0, length, n)
    for i, x in enumerate(xs):
        beam = half_beam + (bump_y if bump_index is not None and i == bump_index else 0.0)
        yz = [
            (0.0, keel_z),
            (beam, keel_z),
            (beam, sheer_z),
        ]
        stations.append(_station(float(x), yz))
    return tuple(stations)


def _cylinder_stations(
    *,
    n: int = 9,
    length: float = 8.0,
    radius: float = 1.0,
    n_pts: int = 25,
) -> tuple[SectionCurve, ...]:
    stations = []
    xs = np.linspace(0.0, length, n)
    # Half-circle from keel (0, -R) to sheer (R, 0), then a short topside to (R, 0.4).
    angles = np.linspace(-0.5 * math.pi, 0.0, n_pts)
    for x in xs:
        yz = [(float(radius * math.cos(a)), float(radius * math.sin(a))) for a in angles]
        yz.append((radius, 0.4))
        stations.append(_station(float(x), yz))
    return tuple(stations)


def test_default_diagonals_and_menu_catalog():
    assert tuple(spec.name for spec in DEFAULT_DIAGONALS) == ("D1", "D2", "D3", "D4")
    labels = [item.label for item in RABL_MENU_ITEMS]
    assert labels == [
        "Diagonals plan",
        "Fairness report",
        "Contracted view 2x",
        "Batten test",
        "Conic projection sections",
        "Offset table",
        "Fairing pass suggestions",
    ]
    assert any(item.contracted for item in RABL_MENU_ITEMS)


def test_box_diagonal_true_distance_and_zero_unfairness():
    stations = _box_stations()
    spec = DiagonalSpec("Dbox", 0.20, 40.0)
    curves = extract_diagonal_curves(stations, (spec,))
    assert len(curves) == 1
    curve = curves[0]
    assert curve.multi_intersection_stations == ()
    assert len(curve.points) >= 4
    for hit in curve.points:
        expected = math.hypot(hit.y_m, hit.z_m - spec.z0_m)
        assert hit.s_m == pytest.approx(expected, abs=1e-12)
        assert hit.hit_count == 1
        assert hit.multi_intersection is False
    xs = [hit.station_x_m for hit in curve.points]
    ss = [hit.s_m for hit in curve.points]
    report = batten_residual_test(xs, ss, line_name="Dbox")
    assert report.max_abs_residual_m < 1e-12
    waterlines = extract_waterlines(stations, (-0.4, 0.0))
    for waterline in waterlines:
        wl_report = batten_residual_test(
            [p[0] for p in waterline.points],
            [p[1] for p in waterline.points],
            line_name="WL",
        )
        assert wl_report.max_abs_residual_m < 1e-12


def test_cylinder_diagonal_true_distance_and_zero_unfairness():
    stations = _cylinder_stations()
    spec = DiagonalSpec("Dcyl", 0.0, 45.0)
    curves = extract_diagonal_curves(stations, (spec,))
    curve = curves[0]
    assert curve.points
    for hit in curve.points:
        expected = math.hypot(hit.y_m, hit.z_m - spec.z0_m)
        assert hit.s_m == pytest.approx(expected, abs=1e-9)
        # 45 deg from the origin meets the unit circle at s = 1.
        assert hit.s_m == pytest.approx(1.0, abs=2e-3)
    report = batten_residual_test(
        [hit.station_x_m for hit in curve.points],
        [hit.s_m for hit in curve.points],
        line_name="Dcyl",
    )
    assert report.max_abs_residual_m < 1e-9


def test_displaced_station_flagged_on_diagonal_and_waterline():
    stations = _box_stations(bump_index=4, bump_y=0.025)
    # 25 deg from z0=0.35 hits the vertical box wall, so a half-beam bump
    # changes the developed diagonal distance.
    spec = DiagonalSpec("Dbox", 0.35, 25.0)
    curve = extract_diagonal_curves(stations, (spec,))[0]
    diag = batten_residual_test(
        [hit.station_x_m for hit in curve.points],
        [hit.s_m for hit in curve.points],
        line_name="Dbox",
    )
    assert diag.worst_station_x_m == pytest.approx(4.0)
    assert diag.max_abs_residual_mm > 5.0

    waterline = extract_waterlines(stations, (0.0,))[0]
    wl = batten_residual_test(
        [p[0] for p in waterline.points],
        [p[1] for p in waterline.points],
        line_name="DWL",
    )
    assert wl.worst_station_x_m == pytest.approx(4.0)
    assert wl.max_abs_residual_mm > 5.0


def test_multi_intersection_is_flagged_explicitly():
    # A re-entrant notch produces two hits on a 45 deg diagonal from the origin.
    yz = [
        (0.0, -1.0),
        (0.9, -1.0),
        (0.9, -0.7),
        (0.4, -0.7),
        (0.4, -0.2),
        (0.9, -0.2),
        (0.9, 0.4),
    ]
    stations = tuple(_station(float(x), yz) for x in (0.0, 1.0, 2.0, 3.0))
    spec = DiagonalSpec("Dnotch", 0.0, 45.0)
    curve = extract_diagonal_curves(stations, (spec,))[0]
    assert curve.multi_intersection_stations
    assert all(hit.multi_intersection for hit in curve.points)
    assert all(hit.hit_count >= 2 for hit in curve.points)


def test_ellipsoid_sections_reproduced_by_conic_projection():
    a, b, c = 4.0, 1.5, 1.0
    ts = np.linspace(-0.5 * math.pi, 0.5 * math.pi, 41)
    master = np.column_stack([b * np.cos(ts), c * np.sin(ts)])
    xs = (-2.0, -1.0, 0.0, 1.0, 2.0)
    widths = []
    depths = []
    expected = []
    for x in xs:
        scale = math.sqrt(max(0.0, 1.0 - (x / a) ** 2))
        widths.append(b * scale)
        depths.append(c * scale)
        expected.append(np.column_stack([b * scale * np.cos(ts), c * scale * np.sin(ts)]))
    projected = conic_projection_sections(master, widths, depths, z_ref=0.0)
    for got, want in zip(projected, expected):
        np.testing.assert_allclose(got, want, atol=1e-12)

    stations = []
    for x, poly in zip(xs, expected):
        stations.append(_station(float(x + 4.0), [(float(y), float(z)) for y, z in poly]))
    spread = section_family_spread(tuple(stations), master, z_ref=0.0)
    assert spread.rms_normalized_error < 1e-9
    assert spread.max_normalized_error < 1e-9


def test_offset_table_and_lines_consistency_on_box():
    stations = _box_stations()
    waterlines = extract_waterlines(stations, (-0.4, 0.0, 0.3))
    buttocks = extract_buttocks(stations, (0.4, 0.8))
    diagonals = extract_diagonal_curves(stations, DEFAULT_DIAGONALS[:2])
    table = rabl_offset_table(stations, waterlines, buttocks, diagonals)
    assert table.station_x_m[0] == pytest.approx(0.0)
    assert table.station_x_m[-1] == pytest.approx(8.0)
    assert table.diagonal_names == ("D1", "D2")
    assert all(y == pytest.approx(1.2) for y in table.sheer_y_m)
    consistency = lines_consistency(stations, waterlines, buttocks, diagonals)
    assert consistency.max_error_m < 1e-9
    assert consistency.n_comparisons > 0
