#!/usr/bin/env python3
"""Surface-quality renders of the ND41 canoe body.

Cameras are orthographic and equal-aspect. Zebra bands come from per-pixel
normals interpolated across the projected surface. If the fairing QP is
infeasible, the fitted start surface is rendered and the title says so.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import TwoSlopeNorm

from loftwright.domain.hull import HullParameters
from loftwright.hull.nd41_fair import HullSurface, _fit_surface, evaluate, faired_surface

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "renders"
N_ZEBRA = 24
IMAGE_WIDTH = 1600


def _surface(params: HullParameters) -> tuple[HullSurface, str]:
    try:
        surface = faired_surface(
            float(params.loa_m),
            float(params.lwl_m),
            str(params.transom_variant),
            float(params.deadrise_mid_deg),
        )
        return surface, "faired"
    except RuntimeError as exc:
        knots_u, knots_v, y, z, x_ap, x_fp = _fit_surface(params)
        surface = HullSurface(knots_u, knots_v, x_ap, x_fp, y, z, y, z, 0.0, 0.0)
        return surface, "start surface, fairing infeasible at 70 mm"


def _point(surface: HullSurface, u: float, v: float) -> np.ndarray:
    x, y, z = evaluate(surface, float(u), float(v))
    return np.array([x, y, z], dtype=np.float64)


def _curve_comb(points: np.ndarray, scale: float) -> tuple[np.ndarray, np.ndarray]:
    tangent = np.gradient(points, axis=0)
    speed = np.linalg.norm(tangent, axis=1)
    speed = np.maximum(speed, 1e-9)
    unit = tangent / speed[:, None]
    curvature = np.gradient(unit, axis=0)
    kappa = np.linalg.norm(curvature, axis=1) / speed
    kappa = np.clip(kappa, 0.0, 8.0)
    normal = curvature / np.maximum(np.linalg.norm(curvature, axis=1)[:, None], 1e-9)
    tips = points + normal * (scale * kappa)[:, None]
    return tips, kappa


def render_combs(surface: HullSurface, label: str) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(11.0, 8.5))
    for i in range(11):
        u = i / 10.0
        pts = np.vstack([_point(surface, u, v) for v in np.linspace(0.0, 1.0, 80)])
        tips, _kappa = _curve_comb(pts, 0.08)
        axes[0].plot(pts[:, 1], pts[:, 2], color="#1f4e79", lw=1.0)
        for p, tip in zip(pts[::3], tips[::3]):
            axes[0].plot([p[1], tip[1]], [p[2], tip[2]], color="#bb3e03", lw=0.6)
    axes[0].set_aspect("equal", adjustable="box")
    axes[0].set_title(f"Station curvature combs ({label})")
    axes[0].set_xlabel("y (m)")
    axes[0].set_ylabel("z (m)")
    axes[0].grid(True, alpha=0.25)

    for z_level, color in (
        (-0.30, "#1f4e79"),
        (-0.20, "#bb3e03"),
        (-0.15, "#2a9d8f"),
        (0.0, "#6d597a"),
        (0.40, "#9b2226"),
    ):
        pts = []
        for u in np.linspace(0.0, 1.0, 160):
            best = None
            prev = _point(surface, float(u), 0.0)
            for v in np.linspace(0.01, 1.0, 80):
                cur = _point(surface, float(u), float(v))
                if prev[2] < z_level <= cur[2]:
                    frac = (z_level - prev[2]) / max(cur[2] - prev[2], 1e-12)
                    best = prev + frac * (cur - prev)
                    break
                prev = cur
            if best is not None:
                pts.append(best)
        if len(pts) < 8:
            continue
        curve = np.vstack(pts)
        tips, _kappa = _curve_comb(curve, 0.12)
        axes[1].plot(curve[:, 0], curve[:, 1], color=color, lw=1.0, label=f"z={z_level:.2f}")
        for p, tip in zip(curve[::4], tips[::4]):
            axes[1].plot([p[0], tip[0]], [p[1], tip[1]], color=color, lw=0.5, alpha=0.8)
    axes[1].set_aspect("equal", adjustable="box")
    axes[1].set_title("Waterline curvature combs")
    axes[1].set_xlabel("x (m)")
    axes[1].set_ylabel("y (m)")
    axes[1].legend(fontsize=8)
    axes[1].grid(True, alpha=0.25)
    fig.tight_layout()
    fig.savefig(OUT / "nd41_combs.png", dpi=160)
    plt.close(fig)


def _sample(surface: HullSurface, nu: int = 160, nv: int = 80):
    us = np.linspace(0.0, 1.0, nu)
    vs = np.linspace(0.0, 1.0, nv)
    xyz = np.zeros((nu, nv, 3))
    normals = np.zeros((nu, nv, 3))
    gaussian = np.zeros((nu, nv))
    mean = np.zeros((nu, nv))
    du = 1.0 / (nu - 1)
    dv = 1.0 / (nv - 1)
    for i, u in enumerate(us):
        for j, v in enumerate(vs):
            p = _point(surface, float(u), float(v))
            pu = (_point(surface, min(float(u) + du, 1.0), float(v)) - _point(surface, max(float(u) - du, 0.0), float(v))) / (
                min(float(u) + du, 1.0) - max(float(u) - du, 0.0)
            )
            pv = (_point(surface, float(u), min(float(v) + dv, 1.0)) - _point(surface, float(u), max(float(v) - dv, 0.0))) / (
                min(float(v) + dv, 1.0) - max(float(v) - dv, 0.0)
            )
            xyz[i, j] = p
            normal = np.cross(pu, pv)
            norm = np.linalg.norm(normal)
            normals[i, j] = normal / norm if norm > 1e-12 else np.array([0.0, -1.0, 0.0])
    # Second derivatives for curvature, same stencil.
    for i, u in enumerate(us):
        for j, v in enumerate(vs):
            p = xyz[i, j]
            pu = (_point(surface, min(float(u) + du, 1.0), float(v)) - _point(surface, max(float(u) - du, 0.0), float(v))) / (
                min(float(u) + du, 1.0) - max(float(u) - du, 0.0)
            )
            pv = (_point(surface, float(u), min(float(v) + dv, 1.0)) - _point(surface, float(u), max(float(v) - dv, 0.0))) / (
                min(float(v) + dv, 1.0) - max(float(v) - dv, 0.0)
            )
            puu = (
                _point(surface, min(float(u) + du, 1.0), float(v))
                - 2.0 * p
                + _point(surface, max(float(u) - du, 0.0), float(v))
            ) / (du * du)
            pvv = (
                _point(surface, float(u), min(float(v) + dv, 1.0))
                - 2.0 * p
                + _point(surface, float(u), max(float(v) - dv, 0.0))
            ) / (dv * dv)
            puv = (
                _point(surface, min(float(u) + du, 1.0), min(float(v) + dv, 1.0))
                - _point(surface, min(float(u) + du, 1.0), max(float(v) - dv, 0.0))
                - _point(surface, max(float(u) - du, 0.0), min(float(v) + dv, 1.0))
                + _point(surface, max(float(u) - du, 0.0), max(float(v) - dv, 0.0))
            ) / (4.0 * du * dv)
            normal = normals[i, j]
            e = float(pu @ pu)
            f = float(pu @ pv)
            g = float(pv @ pv)
            ell = float(puu @ normal)
            m = float(puv @ normal)
            n = float(pvv @ normal)
            denom = e * g - f * f
            if abs(denom) < 1e-12:
                continue
            gaussian[i, j] = (ell * n - m * m) / denom
            mean[i, j] = (e * n + g * ell - 2.0 * f * m) / (2.0 * denom)
    return xyz, normals, gaussian, mean


def _cameras() -> tuple[tuple[str, np.ndarray, np.ndarray], ...]:
    """Orthographic cameras: abeam, below 30 deg forward, aft quarter below."""
    abeam_dir = np.array([0.0, -1.0, 0.0])
    # Below the hull, 30 deg toward the bow, and enough outboard that the half hull stays broadside.
    below_fwd = np.array([np.sin(np.radians(30.0)), -0.45, -np.cos(np.radians(30.0))])
    below_fwd = below_fwd / np.linalg.norm(below_fwd)
    aft_quarter = np.array([-0.50, -0.62, -0.60])
    aft_quarter = aft_quarter / np.linalg.norm(aft_quarter)
    return (
        ("abeam", abeam_dir, np.array([0.0, 0.0, 1.0])),
        ("below 30 deg forward", below_fwd, np.array([0.0, 0.0, 1.0])),
        ("aft quarter below", aft_quarter, np.array([0.0, 0.0, 1.0])),
    )


def _basis(view_from_hull: np.ndarray, up_hint: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    forward = -view_from_hull / np.linalg.norm(view_from_hull)
    right = np.cross(forward, up_hint)
    if np.linalg.norm(right) < 1e-8:
        right = np.cross(forward, np.array([1.0, 0.0, 0.0]))
    right = right / np.linalg.norm(right)
    up = np.cross(right, forward)
    up = up / np.linalg.norm(up)
    return right, up, forward


def _raster(xyz, normals, values, view_from_hull, up_hint):
    right, up, forward = _basis(view_from_hull, up_hint)
    pts = xyz.reshape(-1, 3)
    sx = pts @ right
    sy = pts @ up
    depth = pts @ forward
    pad = 0.04 * max(float(np.ptp(sx)), float(np.ptp(sy)), 0.2)
    xmin, xmax = float(sx.min()) - pad, float(sx.max()) + pad
    ymin, ymax = float(sy.min()) - pad, float(sy.max()) + pad
    span = max(xmax - xmin, ymax - ymin)
    width = IMAGE_WIDTH
    height = max(int(round(width * (ymax - ymin) / max(xmax - xmin, 1e-6))), 240)
    # Equal aspect: metres per pixel identical on both axes.
    scale = width / (xmax - xmin)
    height = max(int(round((ymax - ymin) * scale)), 240)
    image_n = np.zeros((height, width, 3))
    image_v = np.full((height, width), np.nan)
    zbuf = np.full((height, width), -np.inf)
    nu, nv = xyz.shape[:2]
    nrm = normals.reshape(-1, 3)
    val = None if values is None else values.reshape(-1)

    def pix(i: int) -> tuple[float, float, float]:
        return (sx[i] - xmin) * scale, (ymax - sy[i]) * scale, depth[i]

    for i in range(nu - 1):
        for j in range(nv - 1):
            ids = (
                i * nv + j,
                i * nv + j + 1,
                (i + 1) * nv + j,
                (i + 1) * nv + j + 1,
            )
            for tri in ((ids[0], ids[1], ids[2]), (ids[1], ids[3], ids[2])):
                p0, p1, p2 = pix(tri[0]), pix(tri[1]), pix(tri[2])
                minx = max(int(np.floor(min(p0[0], p1[0], p2[0]))), 0)
                maxx = min(int(np.ceil(max(p0[0], p1[0], p2[0]))), width - 1)
                miny = max(int(np.floor(min(p0[1], p1[1], p2[1]))), 0)
                maxy = min(int(np.ceil(max(p0[1], p1[1], p2[1]))), height - 1)
                denom = (p1[1] - p2[1]) * (p0[0] - p2[0]) + (p2[0] - p1[0]) * (p0[1] - p2[1])
                if abs(denom) < 1e-9:
                    continue
                for py in range(miny, maxy + 1):
                    for px in range(minx, maxx + 1):
                        w0 = ((p1[1] - p2[1]) * (px - p2[0]) + (p2[0] - p1[0]) * (py - p2[1])) / denom
                        w1 = ((p2[1] - p0[1]) * (px - p2[0]) + (p0[0] - p2[0]) * (py - p2[1])) / denom
                        w2 = 1.0 - w0 - w1
                        if w0 < -1e-4 or w1 < -1e-4 or w2 < -1e-4:
                            continue
                        z = w0 * p0[2] + w1 * p1[2] + w2 * p2[2]
                        if z < zbuf[py, px]:
                            continue
                        zbuf[py, px] = z
                        normal = w0 * nrm[tri[0]] + w1 * nrm[tri[1]] + w2 * nrm[tri[2]]
                        nn = np.linalg.norm(normal)
                        image_n[py, px] = normal / nn if nn > 1e-12 else normal
                        if val is not None:
                            image_v[py, px] = w0 * val[tri[0]] + w1 * val[tri[1]] + w2 * val[tri[2]]
    _ = span
    return image_n, image_v, np.isfinite(image_v) if values is not None else np.linalg.norm(image_n, axis=2) > 0.5


def _save_views(xyz, normals, values, path: Path, title: str, zebra: bool) -> None:
    fig, axes = plt.subplots(3, 1, figsize=(14.5, 12.5))
    light = np.array([0.25, -0.55, 0.80])
    light = light / np.linalg.norm(light)
    last = None
    for ax, (name, view, up) in zip(axes, _cameras()):
        image_n, image_v, mask = _raster(xyz, normals, values, view, up)
        if zebra:
            nd = image_n @ light
            visible = nd[mask]
            lo = float(np.min(visible)) if visible.size else -1.0
            hi = float(np.max(visible)) if visible.size else 1.0
            span_nd = max(hi - lo, 1e-6)
            band = np.floor(N_ZEBRA * (nd - lo) / span_nd)
            stripe = np.mod(band, 2.0) < 1.0
            rgb = np.ones((*mask.shape, 3))
            rgb[mask & stripe] = 0.08
            rgb[mask & ~stripe] = 0.93
            rgb[~mask] = 1.0
            ax.imshow(rgb, interpolation="nearest")
        else:
            finite = image_v[mask]
            limit = float(np.nanpercentile(np.abs(finite), 98)) if finite.size else 1.0
            limit = max(limit, 1e-4)
            norm = TwoSlopeNorm(vmin=-limit, vcenter=0.0, vmax=limit)
            rgba = plt.cm.coolwarm(norm(np.nan_to_num(image_v, nan=0.0)))
            rgba[~mask] = (1.0, 1.0, 1.0, 1.0)
            ax.imshow(rgba, interpolation="nearest")
            last = plt.cm.ScalarMappable(norm=norm, cmap="coolwarm")
            last.set_array(finite)
        ax.set_title(name)
        ax.set_axis_off()
        ax.set_aspect("equal")
    if last is not None:
        fig.colorbar(last, ax=axes.ravel().tolist(), shrink=0.72, label="1/m" if "Mean" in title else "1/m^2")
    fig.tight_layout()
    fig.suptitle(title)
    fig.savefig(path, dpi=140)
    plt.close(fig)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    params = HullParameters.nd41_39ft()
    surface, label = _surface(params)
    render_combs(surface, label)
    xyz, normals, gaussian, mean = _sample(surface)
    _save_views(xyz, normals, None, OUT / "nd41_zebra.png", f"Zebra, {N_ZEBRA} bands ({label})", True)
    _save_views(xyz, normals, gaussian, OUT / "nd41_gaussian.png", f"Gaussian curvature ({label})", False)
    _save_views(xyz, normals, mean, OUT / "nd41_mean_curvature.png", f"Mean curvature ({label})", False)


if __name__ == "__main__":
    main()
