"""Minimal IGES rational B-spline reader used to extract DSYHS stations.

The Delft geometry files are IGES entity 128 surfaces. This module evaluates
those surfaces so station offsets can be derived without a CAD kernel.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np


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


def _iges_sections(path: Path) -> tuple[list[str], list[str]]:
    lines = path.read_text(encoding="latin1").splitlines()
    directory: list[str] = []
    parameter: list[str] = []
    for line in lines:
        if len(line) < 73:
            continue
        section = line[72]
        if section == "D":
            directory.append(line[:72])
        elif section == "P":
            parameter.append(line[:64])
    return directory, parameter


def _parameter_text(parameter_lines: list[str], start_line: int, line_count: int) -> str:
    chunk = parameter_lines[start_line - 1 : start_line - 1 + line_count]
    text = "".join(chunk)
    if ";" in text:
        text = text[: text.rfind(";") + 1]
    return text.replace("D", "E").replace("d", "E")


def load_nurbs_surfaces(path: str | Path) -> list[NurbsSurface]:
    """Load every IGES type-128 surface from ``path``."""
    directory, parameter = _iges_sections(Path(path))
    surfaces: list[NurbsSurface] = []
    for i in range(0, len(directory), 2):
        line1 = directory[i]
        line2 = directory[i + 1]
        if int(line1[0:8]) != 128:
            continue
        param_start = int(line1[8:16])
        param_count = int(line2[24:32])
        text = _parameter_text(parameter, param_start, param_count)
        tokens = [tok.strip() for tok in text.replace(";", ",").split(",") if tok.strip()]
        if not tokens or tokens[0] != "128":
            raise ValueError(f"unexpected IGES parameter record in {path}")
        vals = [float(tok) for tok in tokens[1:]]
        k1, k2, m1, m2 = (int(vals[0]), int(vals[1]), int(vals[2]), int(vals[3]))
        nu, nv = k1 + 1, k2 + 1
        nku, nkv = k1 + m1 + 2, k2 + m2 + 2
        idx = 9
        knots_u = np.asarray(vals[idx : idx + nku], dtype=np.float64)
        idx += nku
        knots_v = np.asarray(vals[idx : idx + nkv], dtype=np.float64)
        idx += nkv
        # IGES stores W with the U index varying fastest.
        weights = np.asarray(vals[idx : idx + nu * nv], dtype=np.float64).reshape(nu, nv, order="F")
        idx += nu * nv
        ctrl = np.zeros((nu, nv, 3), dtype=np.float64)
        for v in range(nv):
            for u in range(nu):
                ctrl[u, v] = vals[idx : idx + 3]
                idx += 3
        u0, u1, v0, v1 = (float(x) for x in vals[idx : idx + 4])
        surfaces.append(NurbsSurface(m1, m2, knots_u, knots_v, weights, ctrl, u0, u1, v0, v1))
    if not surfaces:
        raise ValueError(f"no IGES type-128 surfaces in {path}")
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
    """Evaluate one rational B-spline surface point."""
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
