"""Deterministic half-section shape descriptors.

Coordinates follow the hull convention: half-breadth ``y`` is positive to port,
``z`` is positive up, and the design waterline is ``z = 0``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np


@dataclass(frozen=True)
class SectionDescriptors:
    """Shape numbers for one half-section polyline from keel to sheer."""

    deadrise_deg: float
    max_curvature_per_m: float
    max_curvature_girth_frac: float
    curvature_spike_ratio: float
    bilge_slackness: float
    flare_dwl_deg: float
    flare_sheer_deg: float
    curvature_sign_changes: int
    section_area_coeff: float
    n_points: int

    def to_dict(self) -> dict[str, float | int]:
        return asdict(self)


def _as_arrays(half_breadth: list[float] | np.ndarray, z: list[float] | np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    y = np.asarray(half_breadth, dtype=np.float64)
    zz = np.asarray(z, dtype=np.float64)
    if y.shape != zz.shape or y.ndim != 1 or len(y) < 4:
        raise ValueError("half-section needs at least 4 matching y/z samples")
    # Keep keel-to-sheer order. Sorting by z would erase hollow garboards
    # and reverse-curvature wineglass sections.
    if zz[-1] < zz[0]:
        y, zz = y[::-1], zz[::-1]
    keep = np.ones(len(zz), dtype=bool)
    keep[1:] = np.hypot(np.diff(y), np.diff(zz)) > 1e-9
    return y[keep], zz[keep]


def _girth(y: np.ndarray, z: np.ndarray) -> np.ndarray:
    ds = np.hypot(np.diff(y), np.diff(z))
    return np.concatenate([[0.0], np.cumsum(ds)])


def _signed_curvature(y: np.ndarray, z: np.ndarray, s: np.ndarray) -> np.ndarray:
    """Signed curvature from finite differences of the tangent angle."""
    dy = np.gradient(y, s)
    dz = np.gradient(z, s)
    theta = np.arctan2(dy, dz)
    dtheta = np.gradient(np.unwrap(theta), s)
    return dtheta


def _angle_from_vertical(y: np.ndarray, z: np.ndarray, z_query: float) -> float:
    """Flare: degrees from vertical, positive when half-breadth grows upward."""
    if z_query <= z[0]:
        i0, i1 = 0, 1
    elif z_query >= z[-1]:
        i0, i1 = len(z) - 2, len(z) - 1
    else:
        i1 = int(np.searchsorted(z, z_query))
        i0 = max(i1 - 1, 0)
        i1 = min(i1, len(z) - 1)
        if i0 == i1:
            i1 = min(i0 + 1, len(z) - 1)
    dy = float(y[i1] - y[i0])
    dz = float(z[i1] - z[i0])
    if abs(dz) < 1e-12 and abs(dy) < 1e-12:
        return 0.0
    return float(np.degrees(np.arctan2(dy, dz)))


def describe_half_section(
    half_breadth: list[float] | np.ndarray,
    z: list[float] | np.ndarray,
    *,
    z_dwl: float = 0.0,
) -> SectionDescriptors:
    """Compute bilge, flare, and curvature descriptors for one half-section."""
    y, zz = _as_arrays(half_breadth, z)
    s = _girth(y, zz)
    if float(s[-1]) <= 1e-9:
        raise ValueError("half-section has zero girth")
    kappa = _signed_curvature(y, zz, s)
    abs_k = np.abs(kappa)
    peak_i = int(np.argmax(abs_k))
    median_k = float(np.median(abs_k))
    spike = float(abs_k[peak_i] / median_k) if median_k > 1e-12 else float("inf")

    # Deadrise at the centreline: angle of the first segment above horizontal.
    dy0 = float(y[1] - y[0])
    dz0 = float(zz[1] - zz[0])
    deadrise = float(np.degrees(np.arctan2(dz0, max(dy0, 1e-12))))

    immersed = zz <= z_dwl + 1e-9
    if int(np.count_nonzero(immersed)) < 2:
        immersed = np.ones(len(zz), dtype=bool)
        immersed[-1] = True
    y_wl = float(np.interp(z_dwl, zz, y)) if zz[0] <= z_dwl <= zz[-1] else float(y[immersed][-1])
    depth = float(z_dwl - zz[0])
    if depth <= 1e-9 or y_wl <= 1e-9:
        area_coeff = 0.0
        slack = 0.0
    else:
        area = float(np.trapezoid(y[immersed], zz[immersed]))
        # trapezoid of y vs z is the half-section area if y is half-breadth.
        area_coeff = area / (y_wl * depth)
        slack = area_coeff

    # Sign changes of smoothed curvature, ignoring tiny numerical wiggles.
    smooth = np.convolve(kappa, np.ones(3) / 3.0, mode="same")
    thresh = 0.15 * float(np.max(np.abs(smooth))) if float(np.max(np.abs(smooth))) > 0 else 0.0
    signs = np.sign(smooth)
    signs[np.abs(smooth) < thresh] = 0.0
    nonzero = signs[signs != 0.0]
    changes = int(np.count_nonzero(np.diff(nonzero))) if len(nonzero) > 1 else 0

    return SectionDescriptors(
        deadrise_deg=deadrise,
        max_curvature_per_m=float(abs_k[peak_i]),
        max_curvature_girth_frac=float(s[peak_i] / s[-1]),
        curvature_spike_ratio=spike,
        bilge_slackness=float(slack),
        flare_dwl_deg=_angle_from_vertical(y, zz, z_dwl),
        flare_sheer_deg=_angle_from_vertical(y, zz, float(zz[-1])),
        curvature_sign_changes=changes,
        section_area_coeff=float(area_coeff),
        n_points=int(len(y)),
    )


def describe_hull_stations(stations: list[dict]) -> list[dict]:
    """Describe every station dict that contains ``half_breadth_m`` and ``z_m``."""
    out = []
    for st in stations:
        desc = describe_half_section(st["half_breadth_m"], st["z_m"])
        row = {"station": st["station"], **desc.to_dict()}
        out.append(row)
    return out
