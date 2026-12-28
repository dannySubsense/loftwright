"""Plane clipping and divergence-theorem integrals for closed triangle meshes."""

from __future__ import annotations

import math

import numpy as np


def rotation_matrix(heel_deg: float, trim_deg: float) -> np.ndarray:
    """ADR-001 pose: positive heel lowers starboard; positive trim raises the bow."""
    heel, trim = np.deg2rad([heel_deg, trim_deg])
    ch, sh = math.cos(heel), math.sin(heel)
    ct, st = math.cos(trim), math.sin(trim)
    rx = np.array([[1.0, 0.0, 0.0], [0.0, ch, -sh], [0.0, sh, ch]], dtype=np.float64)
    # Negative right-handed rotation about +Y raises the bow.
    ry = np.array([[ct, 0.0, -st], [0.0, 1.0, 0.0], [st, 0.0, ct]], dtype=np.float64)
    return ry @ rx


def waterplane_normal_offset(
    waterline_z_m: float, heel_deg: float, trim_deg: float
) -> tuple[np.ndarray, float]:
    rotation = rotation_matrix(heel_deg, trim_deg)
    normal = rotation[2].copy()
    offset = float(normal[2] * waterline_z_m)
    return normal, offset


def clip_polygon(poly: list[np.ndarray], normal: np.ndarray, offset: float, eps: float) -> list[np.ndarray]:
    if not poly:
        return []
    out: list[np.ndarray] = []
    for i, a in enumerate(poly):
        b = poly[(i + 1) % len(poly)]
        da = float(np.dot(normal, a) - offset)
        db = float(np.dot(normal, b) - offset)
        ina, inb = da <= eps, db <= eps
        if ina:
            out.append(np.asarray(a, dtype=np.float64))
        if (da < -eps and db > eps) or (da > eps and db < -eps):
            out.append(np.asarray(a, dtype=np.float64) + (b - a) * (da / (da - db)))
    clean: list[np.ndarray] = []
    for point in out:
        if not clean or float(np.linalg.norm(point - clean[-1])) > 1e-11:
            clean.append(point)
    if len(clean) > 1 and float(np.linalg.norm(clean[0] - clean[-1])) <= 1e-11:
        clean.pop()
    return clean


def fan(poly: list[np.ndarray]) -> list[list[np.ndarray]]:
    return [[poly[0], poly[i], poly[i + 1]] for i in range(1, len(poly) - 1)]


def tetra_integrals(triangles: np.ndarray, origin: np.ndarray) -> tuple[float, np.ndarray]:
    if len(triangles) == 0:
        return 0.0, origin.copy()
    q = triangles - origin
    volumes = np.einsum("ij,ij->i", q[:, 0], np.cross(q[:, 1], q[:, 2])) / 6.0
    volume = float(volumes.sum())
    if volume == 0.0:
        return 0.0, origin.copy()
    centroid = (volumes[:, None] * q.sum(axis=1) / 4.0).sum(axis=0) / volume + origin
    return volume, centroid
