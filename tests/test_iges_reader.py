"""IGES reader units, transforms, malformed records, and Fortran exponents."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from loftwright.precedent_sections.iges import evaluate_surface, load_nurbs_surfaces


def _iges_line(payload: str, section: str, sequence: int) -> str:
    return f"{payload[:72]:<72}{section}{sequence:7d}"


def _write_iges(
    path: Path,
    *,
    units_flag: int = 2,
    units_name: str = "MM",
    points: list[tuple[float, float, float]] | None = None,
    transform: tuple[float, ...] | None = None,
    hollerith: str | None = None,
    short_line: bool = False,
    bad_number: bool = False,
) -> None:
    points = points or [(0.0, 0.0, 0.0), (1000.0, 0.0, 0.0), (0.0, 1000.0, 0.0), (1000.0, 1000.0, 0.0)]
    global_body = (
        f"1H,,1H;,,8HSYSSER46,11Hsurface.igs,6HRhino3,32,38,6,308,15,,1.0,{units_flag},"
        f"{len(units_name)}H{units_name},1,0.254,13H121122.132143,0.001,1907.6,,,10,0,13H121122.132143;"
    )
    lines = [
        _iges_line("test fixture", "S", 1),
        _iges_line(global_body[:72], "G", 1),
        _iges_line(global_body[72:144], "G", 2),
        _iges_line(global_body[144:216], "G", 3),
    ]
    if len(global_body) > 216:
        lines.append(_iges_line(global_body[216:], "G", 4))

    directory_seq = 1
    param_lines: list[str] = []

    def add_param(text: str) -> tuple[int, int]:
        start = len(param_lines) + 1
        padded = text
        count = 0
        while padded:
            chunk = padded[:64]
            padded = padded[64:]
            count += 1
            param_lines.append(chunk)
        return start, count

    transform_de = 0
    if transform is not None:
        t_text = "124," + ",".join(f"{v:.6f}" for v in transform) + ";"
        t_start, t_count = add_param(t_text)
        lines.append(_iges_line(f"{124:8d}{t_start:8d}{0:8d}{0:8d}{0:8d}{0:8d}{0:8d}{0:8d}{0:08d}", "D", directory_seq))
        directory_seq += 1
        lines.append(_iges_line(f"{124:8d}{0:8d}{0:8d}{t_count:8d}{0:8d}", "D", directory_seq))
        directory_seq += 1
        transform_de = directory_seq - 2

    ctrl = ",".join(f"{c:.6f}" for point in points for c in point)
    extra = f",{len(hollerith)}H{hollerith}" if hollerith else ""
    number = "1.0D0" if not bad_number else "1.0Q0"
    surf = (
        f"128,1,1,1,1,0,0,1,0,0,0.0,0.0,{number},{number},0.0,0.0,1.0,1.0,"
        f"1.0,1.0,1.0,1.0,{ctrl},0.0,1.0,0.0,1.0{extra};"
    )
    s_start, s_count = add_param(surf)
    lines.append(
        _iges_line(
            f"{128:8d}{s_start:8d}{0:8d}{0:8d}{0:8d}{0:8d}{transform_de:8d}{0:8d}{0:08d}",
            "D",
            directory_seq,
        )
    )
    directory_seq += 1
    lines.append(_iges_line(f"{128:8d}{0:8d}{0:8d}{s_count:8d}{0:8d}", "D", directory_seq))

    for i, chunk in enumerate(param_lines, start=1):
        lines.append(f"{chunk:<64}{0:8d}P{i:7d}")
    lines.append(_iges_line("terminate", "T", 1))
    if short_line:
        lines.insert(2, "short")
    path.write_text("\n".join(lines) + "\n", encoding="latin1")


def test_iges_units_flag_scales_millimetres_to_metres(tmp_path: Path) -> None:
    path = tmp_path / "mm.igs"
    _write_iges(path, units_flag=2, units_name="MM")
    surf = load_nurbs_surfaces(path)[0]
    point = evaluate_surface(surf, 1.0, 1.0)
    assert point[0] == pytest.approx(1.0, abs=1e-6)
    assert point[1] == pytest.approx(1.0, abs=1e-6)


def test_iges_metre_units_are_not_treated_as_millimetres(tmp_path: Path) -> None:
    path = tmp_path / "m.igs"
    _write_iges(
        path,
        units_flag=6,
        units_name="M",
        points=[(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (1.0, 1.0, 0.0)],
    )
    surf = load_nurbs_surfaces(path)[0]
    point = evaluate_surface(surf, 1.0, 1.0)
    assert point[0] == pytest.approx(1.0, abs=1e-6)


def test_iges_type_124_transform_is_applied(tmp_path: Path) -> None:
    path = tmp_path / "xf.igs"
    # Identity rotation, translation of 500 mm in x.
    transform = (1, 0, 0, 500, 0, 1, 0, 0, 0, 0, 1, 0)
    _write_iges(path, transform=transform)
    surf = load_nurbs_surfaces(path)[0]
    point = evaluate_surface(surf, 0.0, 0.0)
    assert point[0] == pytest.approx(0.5, abs=1e-6)


def test_iges_short_line_raises(tmp_path: Path) -> None:
    path = tmp_path / "short.igs"
    _write_iges(path, short_line=True)
    with pytest.raises(ValueError, match="shorter than 73"):
        load_nurbs_surfaces(path)


def test_iges_d_exponent_and_hollerith_d_are_distinct(tmp_path: Path) -> None:
    path = tmp_path / "dexp.igs"
    _write_iges(path, hollerith="DWL")
    surf = load_nurbs_surfaces(path)[0]
    point = evaluate_surface(surf, 1.0, 0.0)
    assert point[0] == pytest.approx(1.0, abs=1e-6)


def test_real_dsyhs_global_section_keeps_empty_fields_and_millimetre_units() -> None:
    fixture = Path(__file__).resolve().parent / "fixtures" / "dsyhs_sysser46_global.igs.txt"
    lines = fixture.read_text(encoding="latin1").splitlines()
    # The fixture stores the 72-column global payloads plus the section column.
    global_lines = [line[:72] for line in lines]
    from loftwright.precedent_sections.iges import _global_fields, _global_units_to_m

    fields = _global_fields(global_lines)
    assert fields[0] == ","
    assert fields[1] == ";"
    assert fields[2] == ""
    assert fields[11] == ""
    assert fields[13] == "2"
    assert fields[14] == "MM"
    assert _global_units_to_m(global_lines) == pytest.approx(0.001)


def test_iges_malformed_number_raises(tmp_path: Path) -> None:
    path = tmp_path / "bad.igs"
    _write_iges(path, bad_number=True)
    with pytest.raises(ValueError, match="malformed"):
        load_nurbs_surfaces(path)
