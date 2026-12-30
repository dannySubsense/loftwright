#!/usr/bin/env python3
"""Surface-quality renders of the faired ND41 canoe body."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import TwoSlopeNorm

from loftwright.domain.hull import HullParameters
from loftwright.hull.nd41_fair import evaluate, faired_surface
from loftwright.hull.parametric import hull_layout

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "renders"


def _surface(params: HullParameters):
    return faired_surface(
        float(params.loa_m),
        float(params.lwl_m),
        str(params.transom_variant),
        float(params.deadrise_mid_deg),
    )


def _point(surface, u: float, v: float) -> np.ndarray:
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


def render_combs(params: HullParameters, surface) -> None:
    layout = hull_layout(params)
    fig, axes = plt.subplots(2, 1, figsize=(11.0, 8.5))
    for i in range(11):
        u = i / 10.0
        pts = np.vstack([_point(surface, u, v) for v in np.linspace(0.0, 1.0, 80)])
        tips, _kappa = _curve_comb(pts, 0.08)
        axes[0].plot(pts[:, 1], pts[:, 2], color="#1f4e79", lw=1.0)
        for p, tip in zip(pts[::3], tips[::3]):
            axes[0].plot([p[1], tip[1]], [p[2], tip[2]], color="#bb3e03", lw=0.6)
    axes[0].set_aspect("equal", adjustable="box")
    axes[0].set_title("Station curvature combs")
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
    fig.savefig(OUT / "nd41_combs.png", dpi=140)
    plt.close(fig)
    _ = layout


def _derivatives(surface, u: float, v: float, du: float = 1e-3, dv: float = 1e-3):
    p = _point(surface, u, v)
    pu = (_point(surface, min(u + du, 1.0), v) - _point(surface, max(u - du, 0.0), v)) / (
        min(u + du, 1.0) - max(u - du, 0.0)
    )
    pv = (_point(surface, u, min(v + dv, 1.0)) - _point(surface, u, max(v - dv, 0.0))) / (
        min(v + dv, 1.0) - max(v - dv, 0.0)
    )
    puu = (
        _point(surface, min(u + du, 1.0), v)
        - 2.0 * p
        + _point(surface, max(u - du, 0.0), v)
    ) / (du * du)
    pvv = (
        _point(surface, u, min(v + dv, 1.0))
        - 2.0 * p
        + _point(surface, u, max(v - dv, 0.0))
    ) / (dv * dv)
    puv = (
        _point(surface, min(u + du, 1.0), min(v + dv, 1.0))
        - _point(surface, min(u + du, 1.0), max(v - dv, 0.0))
        - _point(surface, max(u - du, 0.0), min(v + dv, 1.0))
        + _point(surface, max(u - du, 0.0), max(v - dv, 0.0))
    ) / (4.0 * du * dv)
    return p, pu, pv, puu, puv, pvv


def _curvatures(surface, nu: int = 70, nv: int = 36):
    us = np.linspace(0.02, 0.98, nu)
    vs = np.linspace(0.04, 0.96, nv)
    xyz = np.zeros((nu, nv, 3))
    gaussian = np.zeros((nu, nv))
    mean = np.zeros((nu, nv))
    normals = np.zeros((nu, nv, 3))
    for i, u in enumerate(us):
        for j, v in enumerate(vs):
            p, pu, pv, puu, puv, pvv = _derivatives(surface, float(u), float(v))
            xyz[i, j] = p
            normal = np.cross(pu, pv)
            norm = np.linalg.norm(normal)
            if norm < 1e-12:
                continue
            normal = normal / norm
            normals[i, j] = normal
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
    return xyz, gaussian, mean, normals


def _plot_curvature(xyz, values, path: Path, title: str) -> None:
    fig = plt.figure(figsize=(10.5, 6.2))
    ax = fig.add_subplot(111, projection="3d")
    limit = float(np.nanpercentile(np.abs(values), 98))
    limit = max(limit, 1e-4)
    norm = TwoSlopeNorm(vmin=-limit, vcenter=0.0, vmax=limit)
    surf = ax.plot_surface(
        xyz[:, :, 0],
        xyz[:, :, 1],
        xyz[:, :, 2],
        facecolors=plt.cm.coolwarm(norm(values)),
        linewidth=0,
        antialiased=False,
        shade=False,
    )
    mapped = plt.cm.ScalarMappable(norm=norm, cmap="coolwarm")
    mapped.set_array(values)
    fig.colorbar(mapped, ax=ax, shrink=0.7, label="1/m" if "Mean" in title else "1/m^2")
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    ax.set_zlabel("z (m)")
    ax.set_title(title)
    ax.set_box_aspect((np.ptp(xyz[:, :, 0]), max(np.ptp(xyz[:, :, 1]), 0.2), max(np.ptp(xyz[:, :, 2]), 0.2)))
    ax.view_init(elev=22, azim=-38)
    fig.tight_layout()
    fig.savefig(path, dpi=140)
    plt.close(fig)
    _ = surf


def render_zebra(xyz, normals) -> None:
    light = np.array([0.2, -0.7, 0.7])
    light = light / np.linalg.norm(light)
    band = np.sin(28.0 * (normals @ light))
    stripe = band >= 0.0
    fig = plt.figure(figsize=(11.0, 5.2))
    views = ((6, -78, "abeam"), (-18, -32, "below-forward"))
    for index, (elev, azim, title) in enumerate(views, start=1):
        ax = fig.add_subplot(1, 2, index, projection="3d")
        colors = np.where(stripe[:, :, None], 0.15, 0.92)
        colors = np.repeat(colors, 3, axis=2)
        ax.plot_surface(
            xyz[:, :, 0],
            xyz[:, :, 1],
            xyz[:, :, 2],
            facecolors=colors,
            linewidth=0,
            antialiased=False,
            shade=False,
        )
        ax.view_init(elev=elev, azim=azim)
        ax.set_title(title)
        ax.set_xlabel("x (m)")
        ax.set_ylabel("y (m)")
        ax.set_zlabel("z (m)")
        ax.set_box_aspect((np.ptp(xyz[:, :, 0]), max(np.ptp(xyz[:, :, 1]), 0.2), max(np.ptp(xyz[:, :, 2]), 0.2)))
    fig.tight_layout()
    fig.savefig(OUT / "nd41_zebra.png", dpi=140)
    plt.close(fig)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    params = HullParameters.nd41_39ft()
    surface = _surface(params)
    render_combs(params, surface)
    xyz, gaussian, mean, normals = _curvatures(surface, nu=110, nv=56)
    _plot_curvature(xyz, gaussian, OUT / "nd41_gaussian.png", "Gaussian curvature")
    _plot_curvature(xyz, mean, OUT / "nd41_mean_curvature.png", "Mean curvature")
    render_zebra(xyz, normals)


if __name__ == "__main__":
    main()
