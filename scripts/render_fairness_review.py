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

    bow_x = float(layout.x_bow)
    xs = np.linspace(0.0, bow_x, 241)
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


def _surface_normals(grid: np.ndarray) -> np.ndarray:
    """Unit normals from central differences on a dense surface grid."""
    du = np.gradient(grid, axis=0)
    dv = np.gradient(grid, axis=1)
    normals = np.cross(du, dv)
    length = np.linalg.norm(normals, axis=2, keepdims=True)
    length = np.maximum(length, 1e-12)
    return normals / length


def render_zebra(params: HullParameters, out_dir: Path) -> None:
    generated = generate_hull(params, n_stations=41, n_points_per_half_station=25)
    grid = sample_surface(generated.surfaces["port"], 400, 120)
    normals = _surface_normals(grid)
    # Side reflection: the light is nearly vertical, so the bands run with the waterlines.
    light = np.array([0.04, -0.18, 0.98], dtype=np.float64)
    light /= np.linalg.norm(light)
    phase = np.tensordot(normals, light, axes=([2], [0]))
    shade = 0.5 + 0.5 * np.sin(32.0 * 2.0 * np.pi * phase)

    fig, ax = plt.subplots(figsize=(12.5, 4.8))
    ax.pcolormesh(grid[:, :, 0], grid[:, :, 2], shade, shading="gouraud", cmap="gray", vmin=0.0, vmax=1.0)
    _equal(ax, "x (m)", "z (m)")
    ax.set_title("Port zebra from abeam, 400 x 120, 32 stripes, true scale")
    fig.tight_layout()
    fig.savefig(out_dir / "fairness_zebra.png", dpi=150)
    plt.close(fig)

    fig = plt.figure(figsize=(8.4, 6.2))
    ax = fig.add_subplot(111, projection="3d")
    ax.plot_surface(
        grid[:, :, 0],
        grid[:, :, 1],
        grid[:, :, 2],
        facecolors=plt.cm.gray(shade),
        rstride=1,
        cstride=1,
        linewidth=0,
        antialiased=False,
        shade=False,
    )
    ax.view_init(elev=-28, azim=128)
    ax.set_box_aspect((np.ptp(grid[:, :, 0]), max(np.ptp(grid[:, :, 1]), 0.4), np.ptp(grid[:, :, 2])))
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    ax.set_zlabel("z (m)")
    ax.set_title("Port zebra from below-forward")
    fig.tight_layout()
    fig.savefig(out_dir / "fairness_zebra_below.png", dpi=140)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(12.2, 4.4))
    ax.contour(grid[:, :, 0], grid[:, :, 1], phase, levels=np.linspace(-0.95, 0.95, 17), colors="#1d3557", linewidths=0.6)
    _equal(ax, "x (m)", "y (m)")
    ax.set_title("Half-breadth reflection lines, side light")
    fig.tight_layout()
    fig.savefig(out_dir / "fairness_reflection.png", dpi=140)
    plt.close(fig)

    from loftwright.hull.forefoot import bow_profile

    bow = bow_profile(params)
    layout = hull_layout(params)
    fig, ax = plt.subplots(figsize=(8.6, 6.4))
    xs = np.linspace(10.80, 11.30, 500)
    zs = np.array([keel_z(params, float(x)) for x in xs])
    rocker = xs <= bow.x_start
    blend = (xs >= bow.x_start) & (xs <= bow.x_join)
    stem = xs >= bow.x_join
    ax.plot(xs[rocker], zs[rocker], color="#1d3557", lw=2.0, label="rocker")
    ax.plot(xs[blend], zs[blend], color="#c45c26", lw=2.4, label="fillet")
    ax.plot(xs[stem], zs[stem], color="#2a6f4e", lw=2.0, label="straight stem")
    ax.plot([bow.x_p], [bow.z_p], "o", color="#9b2226", label="P")
    ax.plot([bow.x_start, bow.x_join], [bow.z_start, bow.z_join], "o", color="#c45c26")
    ax.annotate("P", (bow.x_p + 0.008, bow.z_p - 0.025), color="#9b2226")
    ax.annotate("rocker tangent", (bow.x_start - 0.07, bow.z_start - 0.03), color="#c45c26", fontsize=8)
    ax.annotate("stem tangent", (bow.x_join + 0.008, bow.z_join + 0.02), color="#c45c26", fontsize=8)
    ax.axhline(0.0, color="#1f4e79", lw=0.7)
    ax.axvline(layout.x_fp, color="#888", lw=0.6, ls=":")
    ax.set_xlim(10.80, 11.30)
    ax.set_ylim(-0.40, 0.30)
    ax.text(
        0.02,
        0.98,
        "YD-41 measured: rake 2.9 +/- 1.5 deg, radius 0.20 m\n"
        "scaled to LWL 10.80 m: rake 2.9 deg, radius 0.18 m\n"
        f"built: rake {bow.rake_deg:.1f} deg, R {bow.radius_m:.2f} m, "
        f"Rmin {bow.min_radius_m:.3f} m, P depth {bow.depth_m:.2f} m",
        transform=ax.transAxes,
        va="top",
        fontsize=8,
        bbox={"facecolor": "#fbfaf6", "edgecolor": "#d9d3c5"},
    )
    _equal(ax, "x (m)", "z (m)")
    ax.set_title("Forefoot profile, true scale")
    ax.legend(loc="lower right", fontsize=8)
    fig.tight_layout()
    fig.savefig(out_dir / "fairness_forefoot.png", dpi=140)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(12.2, 4.6))
    xs = np.linspace(0.0, bow.x_head, 400)
    ax.plot(xs, [keel_z(params, float(x)) for x in xs], color="#1d3557", lw=1.5, label="keel and stem")
    ax.plot(xs, [sheer_z(params, float(x)) for x in xs], color="#9b2226", lw=1.3, label="sheer")
    ax.axhline(0.0, color="#1f4e79", lw=0.7)
    ax.axvline(layout.x_fp, color="#888", lw=0.6, ls=":")
    ax.annotate("FP", (layout.x_fp, 0.05), fontsize=8)
    ax.annotate("stem head", (bow.x_head - 0.35, bow.z_head + 0.04), fontsize=8)
    _equal(ax, "x (m)", "z (m)")
    ax.set_title(f"Profile, true scale, built LOA {bow.loa_m:.3f} m")
    ax.legend(loc="lower right", fontsize=8)
    fig.tight_layout()
    fig.savefig(out_dir / "fairness_profile.png", dpi=140)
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
        for name in (
            "fairness_lines.png",
            "fairness_combs.png",
            "fairness_zebra.png",
            "fairness_zebra_below.png",
            "fairness_forefoot.png",
            "fairness_profile.png",
        ):
            src = out_dir / name
            src.replace(out_dir / f"{args.prefix}{name}")


if __name__ == "__main__":
    main()
