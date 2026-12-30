#!/usr/bin/env python3
"""True-scale fairness review renders for the 39 ft loft."""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from loftwright.domain.hull import HullParameters
from loftwright.fairing.baseline import (
    DENSE_SAMPLES,
    WATERLINE_Z_M,
    _nurbs_waterline,
    curve_fairness_sample,
)
from loftwright.fairing.rabl import default_diagonals, extract_diagonal_curves, stations_from_generated
from loftwright.hull.generator import generate_hull, keel_z, sheer_z
from loftwright.hull.lines_stations import lines_station_fractions
from loftwright.hull.nurbs import evaluate_surface, sample_surface
from loftwright.hull.parametric import half_section_yz, hull_layout

ROOT = Path(__file__).resolve().parents[1]
WL_COLORS = {
    -0.40: "#1d3557",
    -0.30: "#457b9d",
    -0.20: "#2a9d8f",
    -0.10: "#e9c46a",
    0.00: "#e76f51",
    0.40: "#9b2226",
    0.90: "#6d597a",
}
DIAGONAL_COLORS = {"D1": "#9b2226", "D2": "#bb3e03", "D3": "#ca6702", "D4": "#ee9b00"}


def _equal(ax, xlabel: str, ylabel: str) -> None:
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, color="#d9d3c5", linewidth=0.5)
    ax.set_facecolor("#fbfaf6")


def _comb(ax, x, v, kappa, scale: float, *, color: str) -> None:
    if len(kappa) == 0:
        return
    xs = np.asarray(x, dtype=np.float64)
    vs = np.asarray(v, dtype=np.float64)
    n = min(len(kappa), max(len(xs) - 2, 0))
    for i in range(1, n - 1, 2):
        x0, v0 = float(xs[i + 1]), float(vs[i + 1])
        tx, tv = float(xs[i + 2] - xs[i]), float(vs[i + 2] - vs[i])
        length = math_hypot(tx, tv)
        if length <= 1e-12:
            continue
        nx, nv = -tv / length, tx / length
        k = float(np.clip(kappa[i], -2.5, 2.5))
        ax.plot([x0, x0 + scale * k * nx], [v0, v0 + scale * k * nv], color=color, lw=0.6)


def math_hypot(a: float, b: float) -> float:
    return float(np.hypot(a, b))


def render_lines(params: HullParameters, out_dir: Path) -> None:
    layout = hull_layout(params)
    fig, axes = plt.subplots(2, 2, figsize=(14.5, 10.5))
    ax_p, ax_h, ax_b, ax_d = axes[0, 0], axes[0, 1], axes[1, 0], axes[1, 1]

    xs = np.linspace(0.0, params.loa_m, 241)
    ax_p.plot(xs, [keel_z(params, float(x)) for x in xs], color="#1d3557", lw=1.4, label="keel")
    ax_p.plot(xs, [sheer_z(params, float(x)) for x in xs], color="#9b2226", lw=1.4, label="sheer")
    ax_p.axhline(0.0, color="#1f4e79", lw=0.8)
    ax_p.axvline(layout.x_ap, color="#888", lw=0.6, ls=":")
    ax_p.axvline(layout.x_fp, color="#888", lw=0.6, ls=":")
    _equal(ax_p, "x (m)", "z (m)")
    ax_p.set_title("Profile, true scale")
    ax_p.legend(loc="lower right", fontsize=8)

    generated = generate_hull(params, n_stations=21, n_points_per_half_station=13)
    port = generated.surfaces["port"]
    for z in WATERLINE_Z_M:
        wx, wy = _nurbs_waterline(port, z, DENSE_SAMPLES)
        ax_h.plot(wx, wy, color=WL_COLORS[z], lw=1.1, label=f"z={z:.2f}")
    _equal(ax_h, "x (m)", "half-breadth y (m)")
    ax_h.set_title("Half-breadth waterlines, true scale")
    ax_h.legend(loc="upper right", fontsize=7, ncol=2)

    for frac in lines_station_fractions("lwl11"):
        x = layout.x_ap + frac * params.lwl_m
        section = half_section_yz(params, float(x))
        color = "#1d3557" if frac >= 0.5 else "#9b2226"
        ax_b.plot(section[:, 0], section[:, 1], color=color, lw=0.9)
        ax_b.plot(-section[:, 0], section[:, 1], color=color, lw=0.9)
    _equal(ax_b, "y (m)", "z (m)")
    ax_b.set_title("Body plan, 11 LWL stations")

    stations = stations_from_generated(generated)
    diagonals = extract_diagonal_curves(stations, default_diagonals())
    for curve in diagonals:
        ax_d.plot(
            [hit.station_x_m for hit in curve.points],
            [hit.s_m for hit in curve.points],
            color=DIAGONAL_COLORS[curve.spec.name],
            lw=1.2,
            label=curve.spec.name,
        )
    _equal(ax_d, "x (m)", "developed s (m)")
    ax_d.set_title("Rabl diagonals, true scale")
    ax_d.legend(loc="upper right", fontsize=8)

    fig.tight_layout()
    fig.savefig(out_dir / "fairness_lines.png", dpi=140)
    plt.close(fig)


def render_combs(params: HullParameters, out_dir: Path) -> None:
    layout = hull_layout(params)
    generated = generate_hull(params, n_stations=21, n_points_per_half_station=13)
    fig, axes = plt.subplots(1, 2, figsize=(14.5, 6.2))
    ax_s, ax_w = axes
    for frac in lines_station_fractions("ends_half"):
        x = layout.x_ap + frac * params.lwl_m
        section = half_section_yz(params, float(x))
        sample = curve_fairness_sample("station", "station", section[:, 0], section[:, 1])
        ax_s.plot(section[:, 0], section[:, 1], color="#1d3557", lw=0.9)
        _comb(ax_s, sample.abscissa, sample.ordinate, sample.curvature_1_m, 0.08, color="#e76f51")
    _equal(ax_s, "y (m)", "z (m)")
    ax_s.set_title("Station curvature combs")

    for z in WATERLINE_Z_M:
        wx, wy = _nurbs_waterline(generated.surfaces["port"], z, DENSE_SAMPLES)
        sample = curve_fairness_sample("wl", "waterline", wx, wy)
        ax_w.plot(wx, wy, color=WL_COLORS[z], lw=1.0)
        _comb(ax_w, sample.abscissa, sample.ordinate, sample.curvature_1_m, 0.35, color="#264653")
    _equal(ax_w, "x (m)", "y (m)")
    ax_w.set_title("Waterline curvature combs")
    fig.tight_layout()
    fig.savefig(out_dir / "fairness_combs.png", dpi=140)
    plt.close(fig)


def render_zebra(params: HullParameters, out_dir: Path) -> None:
    generated = generate_hull(params, n_stations=41, n_points_per_half_station=25)
    grid = sample_surface(generated.surfaces["port"], 140, 70)
    fig, ax = plt.subplots(figsize=(12.5, 4.6))
    light = np.array([0.20, -0.85, 0.48], dtype=np.float64)
    light /= np.linalg.norm(light)
    nu, nv, _ = grid.shape
    for i in range(nu - 1):
        for j in range(nv - 1):
            p00, p10 = grid[i, j], grid[i + 1, j]
            p01, p11 = grid[i, j + 1], grid[i + 1, j + 1]
            nrm = np.cross(p10 - p00, p01 - p00)
            nn = float(np.linalg.norm(nrm))
            ndot = 0.0 if nn <= 1e-12 else float(np.dot(nrm / nn, light))
            stripe = 0.5 + 0.5 * np.sin(56.0 * ndot)
            ax.fill(
                [p00[0], p10[0], p11[0], p01[0]],
                [p00[2], p10[2], p11[2], p01[2]],
                color=(stripe, stripe, stripe),
                lw=0.0,
            )
    _equal(ax, "x (m)", "z (m)")
    ax.set_title("Port zebra, fine stripes, true scale")
    fig.tight_layout()
    fig.savefig(out_dir / "fairness_zebra.png", dpi=150)
    plt.close(fig)

    # Profile and bow close-up of the keel, equal aspect.
    fig, ax = plt.subplots(figsize=(10.5, 4.2))
    xs = np.linspace(layout_fp_window(params), params.loa_m, 180)
    ax.plot(xs, [keel_z(params, float(x)) for x in xs], color="#1d3557", lw=1.5)
    _equal(ax, "x (m)", "z (m)")
    ax.set_title("Forefoot profile, true scale")
    fig.tight_layout()
    fig.savefig(out_dir / "fairness_forefoot.png", dpi=140)
    plt.close(fig)


def layout_fp_window(params: HullParameters) -> float:
    return hull_layout(params).x_fp - 1.4


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=str(ROOT / "docs" / "renders"))
    parser.add_argument("--prefix", default="")
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    params = HullParameters.reference_39ft()
    render_lines(params, out_dir)
    render_combs(params, out_dir)
    render_zebra(params, out_dir)
    if args.prefix:
        for name in ("fairness_lines.png", "fairness_combs.png", "fairness_zebra.png", "fairness_forefoot.png"):
            src = out_dir / name
            src.replace(out_dir / f"{args.prefix}{name}")


if __name__ == "__main__":
    main()
