"""IGES rational B-spline reader used to extract DSYHS stations.

The reader honours the global units flag, applies type-124 transforms, rejects
short or malformed records, and converts Fortran ``D`` exponents only inside
numeric parameter fields. Coordinates are returned in metres.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

_UNIT_TO_M = {
    1: 0.0254,  # inch
    2: 0.001,  # millimetre
    4: 0.3048,  # foot
    6: 1.0,  # metre
    7: 1000.0,  # kilometre
    8: 0.0254e-3,  # mil
    9: 1.0e-6,  # micron
    10: 0.01,  # centimetre
    11: 0.0254e-6,  # microinch
}

_NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[DEde][+-]?\d+)?$")


@dataclass(frozen=True)
class NurbsSurface:
    degree_u: int
    degree_v: int
    knots_u: np.ndarray
    knots_v: np.ndarray
    weights: np.ndarray
    ctrl: np.ndarray
    u0: float
    u1: float
    v0: float
    v1: float


@dataclass(frozen=True)
class _DirectoryEntry:
    entity_type: int
    param_start: int
    transform: int
    param_count: int
    sequence: int


def _read_records(path: Path) -> tuple[list[str], list[str], list[str]]:
    raw_lines = path.read_text(encoding="latin1").splitlines()
    start: list[str] = []
    global_lines: list[str] = []
    directory: list[str] = []
    parameter: list[str] = []
    for index, line in enumerate(raw_lines, start=1):
        if not line.strip():
            continue
        if len(line) < 73:
            raise ValueError(f"{path}: IGES line {index} is shorter than 73 characters")
        section = line[72]
        payload = line[:72]
        if section == "S":
            start.append(payload)
        elif section == "G":
            global_lines.append(payload)
        elif section == "D":
            directory.append(line[:80].ljust(80))
        elif section == "P":
            parameter.append(payload[:64])
        elif section == "T":
            continue
        else:
            raise ValueError(f"{path}: IGES line {index} has unknown section '{section}'")
    if len(directory) % 2 != 0:
        raise ValueError(f"{path}: IGES directory section has an odd line count")
    return global_lines, directory, parameter


def _split_iges_fields(text: str) -> list[str]:
    """Split IGES parameter text, leaving Hollerith strings intact."""
    fields: list[str] = []
    buf: list[str] = []
    i = 0
    while i < len(text):
        char = text[i]
        if char in ",;":
            fields.append("".join(buf).strip())
            buf = []
            if char == ";":
                break
            i += 1
            continue
        if char.isdigit():
            j = i
            while j < len(text) and text[j].isdigit():
                j += 1
            if j < len(text) and text[j] in "Hh" and j > i:
                count = int(text[i:j])
                start = j + 1
                end = start + count
                if end > len(text):
                    raise ValueError("truncated IGES Hollerith string")
                if buf:
                    raise ValueError("IGES Hollerith string is not a whole field")
                fields.append(text[start:end])
                i = end
                continue
        buf.append(char)
        i += 1
    if buf:
        fields.append("".join(buf).strip())
    return [field for field in fields if field != ""]


def _parse_number(token: str) -> float:
    text = token.strip()
    if not _NUMBER.match(text):
        raise ValueError(f"IGES numeric field is malformed: {token!r}")
    return float(text.replace("D", "E").replace("d", "E"))


def _global_units_to_m(global_lines: list[str]) -> float:
    text = "".join(global_lines)
    fields = _split_iges_fields(text if text.endswith(";") else text + ";")
    if len(fields) < 14:
        raise ValueError("IGES global section is missing the units flag")
    flag = int(_parse_number(fields[13]))
    if flag == 3:
        name = fields[14].strip().upper() if len(fields) > 14 else ""
        named = {"IN": 0.0254, "INCH": 0.0254, "MM": 0.001, "MILLIMETER": 0.001, "MILLIMETRE": 0.001, "M": 1.0, "METER": 1.0, "METRE": 1.0}
        if name not in named:
            raise ValueError(f"unsupported IGES units name {name!r}")
        return named[name]
    if flag not in _UNIT_TO_M:
        raise ValueError(f"unsupported IGES units flag {flag}")
    return _UNIT_TO_M[flag]


def _directory_entries(directory: list[str]) -> list[_DirectoryEntry]:
    entries: list[_DirectoryEntry] = []
    for i in range(0, len(directory), 2):
        line1 = directory[i]
        line2 = directory[i + 1]
        try:
            entity_type = int(line1[0:8])
            param_start = int(line1[8:16])
            transform = int(line1[48:56] or "0")
            param_count = int(line2[24:32])
            sequence = int(line1[73:80])
        except ValueError as exc:
            raise ValueError("malformed IGES directory entry") from exc
        entries.append(_DirectoryEntry(entity_type, param_start, transform, param_count, sequence))
    return entries


def _parameter_fields(parameter_lines: list[str], start_line: int, line_count: int) -> list[str]:
    if start_line < 1 or line_count < 1:
        raise ValueError("IGES parameter pointer is out of range")
    chunk = parameter_lines[start_line - 1 : start_line - 1 + line_count]
    if len(chunk) != line_count:
        raise ValueError("IGES parameter record is truncated")
    return _split_iges_fields("".join(chunk))


def _transform_matrix(fields: list[str]) -> np.ndarray:
    if not fields or fields[0] != "124":
        raise ValueError("IGES transform pointer does not reference a type-124 entity")
    values = [_parse_number(tok) for tok in fields[1:13]]
    if len(values) != 12:
        raise ValueError("IGES type-124 transform is incomplete")
    matrix = np.eye(4, dtype=np.float64)
    matrix[0, 0:3] = values[0:3]
    matrix[0, 3] = values[3]
    matrix[1, 0:3] = values[4:7]
    matrix[1, 3] = values[7]
    matrix[2, 0:3] = values[8:11]
    matrix[2, 3] = values[11]
    return matrix


def _resolve_transform(entries: list[_DirectoryEntry], parameter: list[str], pointer: int) -> np.ndarray:
    if pointer == 0:
        return np.eye(4, dtype=np.float64)
    # IGES transform pointers are directory sequence numbers.
    match = next((entry for entry in entries if entry.sequence == pointer), None)
    if match is None and 1 <= pointer <= len(entries):
        match = entries[pointer - 1]
    if match is None:
        raise ValueError(f"IGES transform pointer {pointer} does not match a directory entry")
    if match.entity_type != 124:
        raise ValueError(f"IGES transform pointer {pointer} is entity {match.entity_type}, not 124")
    matrix = _transform_matrix(_parameter_fields(parameter, match.param_start, match.param_count))
    if match.transform:
        matrix = _resolve_transform(entries, parameter, match.transform) @ matrix
    return matrix


def _parse_surface(fields: list[str], matrix: np.ndarray, scale_m: float) -> NurbsSurface:
    if not fields or fields[0] != "128":
        raise ValueError("unexpected IGES parameter record for a type-128 surface")
    numeric: list[str] = []
    for tok in fields[1:]:
        if _NUMBER.match(tok.strip()):
            numeric.append(tok)
        elif numeric:
            break
        else:
            raise ValueError(f"IGES numeric field is malformed: {tok!r}")
    if len(numeric) < 10:
        bad = next((tok for tok in fields[1:] if not _NUMBER.match(tok.strip())), "")
        raise ValueError(f"IGES numeric field is malformed: {bad!r}")
    vals = [_parse_number(tok) for tok in numeric]
    k1, k2, m1, m2 = (int(vals[0]), int(vals[1]), int(vals[2]), int(vals[3]))
    expected = 9 + (k1 + m1 + 2) + (k2 + m2 + 2) + (k1 + 1) * (k2 + 1) + 3 * (k1 + 1) * (k2 + 1) + 4
    if len(vals) < expected:
        bad = next((tok for tok in fields[1:] if not _NUMBER.match(tok.strip())), "")
        raise ValueError(f"IGES numeric field is malformed: {bad!r}")
    nu, nv = k1 + 1, k2 + 1
    nku, nkv = k1 + m1 + 2, k2 + m2 + 2
    idx = 9
    knots_u = np.asarray(vals[idx : idx + nku], dtype=np.float64)
    idx += nku
    knots_v = np.asarray(vals[idx : idx + nkv], dtype=np.float64)
    idx += nkv
    weights = np.asarray(vals[idx : idx + nu * nv], dtype=np.float64).reshape(nu, nv, order="F")
    idx += nu * nv
    ctrl = np.zeros((nu, nv, 3), dtype=np.float64)
    for v in range(nv):
        for u in range(nu):
            point = np.array([vals[idx], vals[idx + 1], vals[idx + 2], 1.0], dtype=np.float64)
            transformed = matrix @ point
            ctrl[u, v] = transformed[:3] * scale_m
            idx += 3
    u0, u1, v0, v1 = (float(x) for x in vals[idx : idx + 4])
    return NurbsSurface(m1, m2, knots_u, knots_v, weights, ctrl, u0, u1, v0, v1)


def load_nurbs_surfaces(path: str | Path) -> list[NurbsSurface]:
    """Load every IGES type-128 surface from ``path``, in metres."""
    iges_path = Path(path)
    global_lines, directory, parameter = _read_records(iges_path)
    scale_m = _global_units_to_m(global_lines)
    entries = _directory_entries(directory)
    surfaces: list[NurbsSurface] = []
    for entry in entries:
        if entry.entity_type != 128:
            continue
        fields = _parameter_fields(parameter, entry.param_start, entry.param_count)
        matrix = _resolve_transform(entries, parameter, entry.transform)
        surfaces.append(_parse_surface(fields, matrix, scale_m))
    if not surfaces:
        raise ValueError(f"no IGES type-128 surfaces in {iges_path}")
    return surfaces


def _find_span(n: int, degree: int, u: float, knots: np.ndarray) -> int:
    if u >= knots[n + 1]:
        return n
    if u <= knots[degree]:
        return degree
    low = degree
    high = n + 1
    mid = (low + high) // 2
    while u < knots[mid] or u >= knots[mid + 1]:
        if u < knots[mid]:
            high = mid
        else:
            low = mid
        mid = (low + high) // 2
    return mid


def _basis(span: int, u: float, degree: int, knots: np.ndarray) -> np.ndarray:
    left = np.zeros(degree + 1)
    right = np.zeros(degree + 1)
    basis = np.zeros(degree + 1)
    basis[0] = 1.0
    for j in range(1, degree + 1):
        left[j] = u - knots[span + 1 - j]
        right[j] = knots[span + j] - u
        saved = 0.0
        for r in range(j):
            denom = right[r + 1] + left[j - r]
            temp = 0.0 if denom == 0.0 else basis[r] / denom
            basis[r] = saved + right[r + 1] * temp
            saved = left[j - r] * temp
        basis[j] = saved
    return basis


def evaluate_surface(surf: NurbsSurface, u: float, v: float) -> np.ndarray:
    """Evaluate one rational B-spline surface point, in metres."""
    uu = min(max(float(u), surf.u0), surf.u1)
    vv = min(max(float(v), surf.v0), surf.v1)
    nu = int(surf.ctrl.shape[0])
    nv = int(surf.ctrl.shape[1])
    span_u = _find_span(nu - 1, surf.degree_u, uu, surf.knots_u)
    span_v = _find_span(nv - 1, surf.degree_v, vv, surf.knots_v)
    nu_basis = _basis(span_u, uu, surf.degree_u, surf.knots_u)
    nv_basis = _basis(span_v, vv, surf.degree_v, surf.knots_v)
    acc = np.zeros(4, dtype=np.float64)
    for j in range(surf.degree_v + 1):
        v_idx = span_v - surf.degree_v + j
        tmp = np.zeros(4, dtype=np.float64)
        for i in range(surf.degree_u + 1):
            u_idx = span_u - surf.degree_u + i
            weight = float(surf.weights[u_idx, v_idx])
            tmp[0:3] += nu_basis[i] * weight * surf.ctrl[u_idx, v_idx]
            tmp[3] += nu_basis[i] * weight
        acc += nv_basis[j] * tmp
    if abs(float(acc[3])) < 1e-18:
        return acc[0:3]
    return acc[0:3] / acc[3]


def sample_surface(surf: NurbsSurface, n_u: int, n_v: int) -> np.ndarray:
    us = np.linspace(surf.u0, surf.u1, n_u)
    vs = np.linspace(surf.v0, surf.v1, n_v)
    pts = np.zeros((n_u * n_v, 3), dtype=np.float64)
    k = 0
    for u in us:
        for v in vs:
            pts[k] = evaluate_surface(surf, float(u), float(v))
            k += 1
    return pts
