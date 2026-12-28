#!/usr/bin/env python3
"""Headless lines-plan and 3D preview renders of the default 39 ft cruiser."""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

from loftwright.domain.hull import HullParameters
from loftwright.fairing.rabl import (
    default_diagonals,
    extract_diagonal_curves,
    stations_from_generated,
)
from loftwright.hull.generator import (
    deck_half_beam,
    generate_hull,
    keel_z,
    sheer_z,
    station_abscissae,
    waterline_half_beam,
)
from loftwright.hull.nurbs import evaluate_surface
from loftwright.hydrostatics.solver import compute_hydrostatics


ARTIFACT_DIR = Path("/opt/cursor/artifacts")
LINES_PATH = ARTIFACT_DIR / "loftwright_39ft_lines_plan_rabl.png"
VIEWS_PATH = ARTIFACT_DIR / "loftwright_39ft_3d_views_v3.png"
CONTRACTED_PATH = ARTIFACT_DIR / "loftwright_39ft_contracted.png"
DIAGONAL_COLORS = {
    "D1": "#9b2226",
    "D2": "#bb3e03",
    "D3": "#ca6702",
    "D4": "#ee9b00",
}


def _sample_curve(surface, u: float, n: int = 80) -> np.ndarray:
    vs = np.linspace(0.0, 1.0, n)
    return np.vstack([evaluate_surface(surface, u, float(v)) for v in vs])


def _u_for_x(surface, x: float, n: int = 80) -> float:
    """Invert the NURBS longitudinal parameter so a station is taken at true X."""
    us = np.linspace(0.0, 1.0, n)
    xs = np.array([evaluate_surface(surface, float(u), 0.0)[0] for u in us])
    return float(np.interp(x, xs, us))


def _sample_iso_v(surface, v: float, n: int = 120) -> np.ndarray:
    us = np.linspace(0.0, 1.0, n)
    return np.vstack([evaluate_surface(surface, float(u), v) for u in us])


def _equal_2d(ax, xs, ys, pad=0.08) -> None:
    xmin, xmax = float(np.min(xs)), float(np.max(xs))
    ymin, ymax = float(np.min(ys)), float(np.max(ys))
    dx = max(xmax - xmin, 1e-6)
    dy = max(ymax - ymin, 1e-6)
    ax.set_xlim(xmin - pad * dx, xmax + pad * dx)
    ax.set_ylim(ymin - pad * dy, ymax + pad * dy)
    ax.set_aspect("equal", adjustable="box")


def _section_at_y(curve: np.ndarray, y_target: float) -> float | None:
    order = np.argsort(curve[:, 1])
    ys, zs = curve[order, 1], curve[order, 2]
    if y_target < float(ys.min()) - 1e-9 or y_target > float(ys.max()) + 1e-9:
        return None
    return float(np.interp(y_target, ys, zs))


def _section_at_z(curve: np.ndarray, z_target: float) -> float | None:
    # Use the underwater / topside branch with the largest y at this z.
    hits = []
    for i in range(len(curve) - 1):
        z0, z1 = curve[i, 2], curve[i + 1, 2]
        if (z0 - z_target) * (z1 - z_target) <= 0.0 and z0 != z1:
            t = (z_target - z0) / (z1 - z0)
            hits.append(float(curve[i, 1] + t * (curve[i + 1, 1] - curve[i, 1])))
    if not hits:
        return None
    return max(hits)


def render_lines_plan(path: Path, generated, hydro, *, contracted: bool = False) -> None:
    params = generated.parameters
    port = generated.surfaces["port"]
    x_scale = 0.5 if contracted else 1.0
    fig = plt.figure(figsize=(16.5, 13.2), facecolor="#f4f1ea")
    grid = fig.add_gridspec(
        3,
        2,
        width_ratios=[1.35, 1.0],
        height_ratios=[1.0, 1.0, 0.95],
        hspace=0.32,
        wspace=0.22,
    )
    ax_profile = fig.add_subplot(grid[0, 0])
    ax_half = fig.add_subplot(grid[1, 0])
    ax_diag = fig.add_subplot(grid[2, 0])
    ax_body = fig.add_subplot(grid[:, 1])
    for ax in (ax_profile, ax_half, ax_diag, ax_body):
        ax.set_facecolor("#fbfaf6")
        ax.grid(True, color="#d9d3c5", linewidth=0.6)
        ax.tick_params(labelsize=8, colors="#333333")
        for spine in ax.spines.values():
            spine.set_color("#8a8478")

    xs = np.linspace(0.0, params.loa_m, 160)
    sheer = [sheer_z(params, float(x)) for x in xs]
    keel = [keel_z(params, float(x)) for x in xs]
    ax_profile.plot(xs * x_scale, sheer, color="#1d3557", lw=1.8, label="Sheer")
    ax_profile.plot(xs * x_scale, keel, color="#6d4c41", lw=1.8, label="Keel / rocker")
    ax_profile.axhline(0.0, color="#1d6fa5", lw=1.2, ls="--", label="DWL")
    for buttock_y in (0.4, 0.8, 1.2):
        pts = []
        for x in np.linspace(0.0, params.loa_m, 100):
            curve = _sample_curve(port, _u_for_x(port, float(x)), 80)
            z_hit = _section_at_y(curve, buttock_y)
            if z_hit is not None:
                pts.append((float(x), z_hit))
        if len(pts) >= 2:
            arr = np.asarray(pts)
            ax_profile.plot(arr[:, 0] * x_scale, arr[:, 1], color="#457b9d", lw=1.15, alpha=0.95)
    profile_title = "Profile" if not contracted else "Profile  ·  contracted 2x"
    ax_profile.set_title(profile_title, loc="left", fontsize=12, color="#1d3557")
    ax_profile.set_xlabel("X (m, bow +)" if not contracted else "X / 2 (m, contracted)")
    ax_profile.set_ylabel("Z (m)")
    ax_profile.legend(fontsize=8, frameon=False, loc="lower right")
    _equal_2d(ax_profile, xs * x_scale, np.concatenate([sheer, keel, [0.0]]))

    deck_y = [deck_half_beam(params, float(x)) for x in xs]
    dwl_y = [waterline_half_beam(params, float(x)) for x in xs]
    ax_half.plot(xs * x_scale, deck_y, color="#1d3557", lw=1.8, label="Deck edge")
    ax_half.plot(xs * x_scale, dwl_y, color="#1d6fa5", lw=1.4, label="DWL")
    for z_wl in (-0.45, -0.28, -0.12):
        pts = []
        for x in np.linspace(0.0, params.loa_m, 110):
            curve = _sample_curve(port, _u_for_x(port, float(x)), 80)
            y_hit = _section_at_z(curve, z_wl)
            if y_hit is not None:
                pts.append((float(x), y_hit))
        if len(pts) >= 2:
            arr = np.asarray(pts)
            ax_half.plot(arr[:, 0] * x_scale, arr[:, 1], color="#2a9d8f", lw=0.9)
    ax_half.axhline(0.0, color="#8a8478", lw=0.8)
    half_title = "Half-breadth plan" if not contracted else "Half-breadth plan  ·  contracted 2x"
    ax_half.set_title(half_title, loc="left", fontsize=12, color="#1d3557")
    ax_half.set_xlabel("X (m, bow +)" if not contracted else "X / 2 (m, contracted)")
    ax_half.set_ylabel("Y port (m)")
    ax_half.legend(fontsize=8, frameon=False, loc="upper right")
    _equal_2d(ax_half, xs * x_scale, np.concatenate([deck_y, dwl_y, [0.0]]))

    stations = stations_from_generated(generated)
    diagonal_curves = extract_diagonal_curves(stations, default_diagonals())
    baseline = 0.0
    diag_x: list[float] = []
    diag_y: list[float] = []
    for curve in diagonal_curves:
        color = DIAGONAL_COLORS.get(curve.spec.name, "#6d4c41")
        ax_diag.axhline(baseline, color="#c9c1b2", lw=0.7)
        if curve.points:
            arr_x = np.array([hit.station_x_m for hit in curve.points], dtype=np.float64) * x_scale
            arr_s = np.array([hit.s_m for hit in curve.points], dtype=np.float64)
            ax_diag.plot(arr_x, baseline + arr_s, color=color, lw=1.25, label=curve.spec.name)
            ax_diag.text(
                float(arr_x[0]),
                baseline + 0.04,
                curve.spec.name,
                color=color,
                fontsize=8,
                va="bottom",
            )
            diag_x.extend(arr_x.tolist())
            diag_y.extend((baseline + arr_s).tolist())
            baseline += float(np.max(arr_s)) + 0.28
        # Body-plan ray for this diagonal.
        theta = np.deg2rad(curve.spec.angle_deg)
        ray_s = np.linspace(0.0, 2.2, 20)
        ax_body.plot(ray_s * np.cos(theta), curve.spec.z0_m - ray_s * np.sin(theta), color=color, lw=0.8, ls=":")
    ax_diag.set_title(
        "S. S. Rabl diagonals  ·  true distance on stacked baselines",
        loc="left",
        fontsize=12,
        color="#1d3557",
    )
    ax_diag.set_xlabel("X (m, bow +)" if not contracted else "X / 2 (m, contracted)")
    ax_diag.set_ylabel("s along diagonal (m)")
    if diag_x:
        _equal_2d(ax_diag, diag_x, diag_y + [0.0])

    stations = station_abscissae(params, 11)
    mid = 0.5 * params.loa_m
    body_x, body_y = [], []
    for x in stations:
        curve = _sample_curve(port, _u_for_x(port, float(x)), 90)
        if x < mid - 1e-9:
            ax_body.plot(-curve[:, 1], curve[:, 2], color="#1d3557", lw=1.0)
            body_x.extend((-curve[:, 1]).tolist())
        elif x > mid + 1e-9:
            ax_body.plot(curve[:, 1], curve[:, 2], color="#9b2226", lw=1.0)
            body_x.extend(curve[:, 1].tolist())
        else:
            ax_body.plot(-curve[:, 1], curve[:, 2], color="#1d3557", lw=1.2)
            ax_body.plot(curve[:, 1], curve[:, 2], color="#9b2226", lw=1.2)
            body_x.extend((-curve[:, 1]).tolist() + curve[:, 1].tolist())
        body_y.extend(curve[:, 2].tolist())
    ax_body.axvline(0.0, color="#8a8478", lw=0.8)
    ax_body.axhline(0.0, color="#1d6fa5", lw=1.1, ls="--")
    ax_body.set_title("Body plan  ·  aft left, forward right", loc="left", fontsize=12, color="#1d3557")
    ax_body.set_xlabel("Y (m)   − starboard    + port")
    ax_body.set_ylabel("Z (m)")
    _equal_2d(ax_body, body_x, body_y)

    box = (
        f"LOA {params.loa_m:.2f} m\n"
        f"LWL {params.lwl_m:.2f} m\n"
        f"Beam {params.beam_m:.2f} m\n"
        f"Draft {params.draft_m:.2f} m\n"
        f"Canoe draft {params.canoe_body_draft_m:.2f} m\n"
        f"Disp. {hydro.displacement_kg:.1f} kg\n"
        f"LCB {hydro.lcb_m:.3f} m\n"
        f"VCB {hydro.vcb_m:.3f} m\n"
        f"BMT {hydro.bmt_m:.3f} m\n"
        f"BML {hydro.bml_m:.3f} m\n"
        f"Cb {hydro.cb:.3f}   Cp {hydro.cp:.3f}\n"
        f"Cm {hydro.cm:.3f}   Cwp {hydro.cwp:.3f}\n"
        f"Grid {generated.n_stations}x{generated.n_points_per_half_station}"
    )
    title = "Loftwright 39 ft offshore performance cruiser  ·  lines plan with S. S. Rabl diagonals"
    if contracted:
        title = "Loftwright 39 ft offshore performance cruiser  ·  contracted 2x fairing view"
    fig.suptitle(
        title,
        fontsize=15,
        color="#1d3557",
        x=0.02,
        ha="left",
    )
    fig.subplots_adjust(left=0.07, right=0.98, top=0.92, bottom=0.20, hspace=0.42, wspace=0.28)
    fig.text(
        0.62,
        0.035,
        box,
        fontsize=8.5,
        family="DejaVu Sans Mono",
        color="#1d3557",
        va="bottom",
        bbox={"boxstyle": "round,pad=0.45", "facecolor": "#fffdf8", "edgecolor": "#c9c1b2"},
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160, facecolor=fig.get_facecolor())
    plt.close(fig)


def _frame_hull_3d(ax, vertices: np.ndarray) -> None:
    lo, hi = vertices.min(axis=0), vertices.max(axis=0)
    pad = 0.04 * (hi - lo)
    lo = lo - pad
    hi = hi + pad
    ax.set_xlim(lo[0], hi[0])
    ax.set_ylim(lo[1], hi[1])
    ax.set_zlim(lo[2], hi[2])
    ax.set_box_aspect((float(hi[0] - lo[0]), float(hi[1] - lo[1]), float(hi[2] - lo[2])))


def _face_colors(triangles: np.ndarray) -> list[tuple[float, float, float, float]]:
    colors = []
    for tri in triangles:
        z = float(tri[:, 2].mean())
        if z < -0.02:
            colors.append((0.55, 0.38, 0.28, 0.96))
        elif z < 0.04:
            colors.append((0.33, 0.48, 0.58, 0.96))
        else:
            colors.append((0.22, 0.36, 0.50, 0.96))
    return colors


def _draw_hull(ax, generated, elev: float, azim: float, title: str) -> None:
    mesh = generated.mesh
    triangles = mesh.vertices[mesh.faces]
    collection = Poly3DCollection(
        triangles,
        facecolors=_face_colors(triangles),
        edgecolor="#d7e2ea",
        linewidths=0.03,
        alpha=0.97,
    )
    ax.add_collection3d(collection)
    port = generated.surfaces["port"]
    params = generated.parameters
    for u in np.linspace(0.0, 0.96, 12):
        curve = _sample_curve(port, float(u), 56)
        if float(np.max(np.abs(curve[:, 1]))) < 1e-4:
            continue
        ax.plot(curve[:, 0], curve[:, 1], curve[:, 2], color="#10263d", lw=0.65)
        ax.plot(curve[:, 0], -curve[:, 1], curve[:, 2], color="#10263d", lw=0.65)
    # Sheer, stem, and design waterline.
    us = np.linspace(0.0, 1.0, 80)
    sheer = np.vstack([evaluate_surface(port, float(u), 1.0) for u in us])
    ax.plot(sheer[:, 0], sheer[:, 1], sheer[:, 2], color="#0b1f33", lw=1.15)
    ax.plot(sheer[:, 0], -sheer[:, 1], sheer[:, 2], color="#0b1f33", lw=1.15)
    stem = _sample_curve(port, 1.0, 24)
    ax.plot(stem[:, 0], stem[:, 1], stem[:, 2], color="#0b1f33", lw=1.2)
    dwl = []
    for u in us:
        curve = _sample_curve(port, float(u), 60)
        y_hit = _section_at_z(curve, 0.0)
        if y_hit is not None and curve[0, 0] <= params.loa_m:
            dwl.append((curve[0, 0], y_hit, 0.0))
    if len(dwl) >= 2:
        dwl_arr = np.asarray(dwl)
        ax.plot(dwl_arr[:, 0], dwl_arr[:, 1], dwl_arr[:, 2], color="#1d6fa5", lw=1.0)
        ax.plot(dwl_arr[:, 0], -dwl_arr[:, 1], dwl_arr[:, 2], color="#1d6fa5", lw=1.0)
    lo, hi = mesh.bounds()
    xx, yy = np.meshgrid(
        np.linspace(lo[0], hi[0], 2),
        np.linspace(lo[1], hi[1], 2),
    )
    zz = np.zeros_like(xx)
    ax.plot_surface(xx, yy, zz, color="#4ea8de", alpha=0.22, linewidth=0, shade=False)
    _frame_hull_3d(ax, mesh.vertices)
    ax.view_init(elev=elev, azim=azim)
    ax.set_title(title, fontsize=11, color="#1d3557")
    ax.set_xlabel("X bow")
    ax.set_ylabel("Y port")
    ax.set_zlabel("Z up")
    ax.tick_params(labelsize=7)
    ax.locator_params(nbins=4)
    ax.xaxis.pane.fill = False
    ax.yaxis.pane.fill = False
    ax.zaxis.pane.fill = False


def render_3d_views(path: Path, generated) -> None:
    fig = plt.figure(figsize=(16.5, 6.2), facecolor="#f4f1ea")
    views = (
        (22, -48, "Bow three-quarter"),
        (20, 132, "Stern three-quarter"),
        (6, -90, "Beam profile"),
    )
    for index, (elev, azim, title) in enumerate(views, start=1):
        ax = fig.add_subplot(1, 3, index, projection="3d", facecolor="#fbfaf6")
        _draw_hull(ax, generated, elev, azim, title)
    fig.suptitle(
        "Loftwright 39 ft offshore performance cruiser  ·  shaded stations and DWL",
        fontsize=14,
        color="#1d3557",
        x=0.02,
        ha="left",
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ARTIFACT_DIR)
    parser.add_argument(
        "--contracted",
        action="store_true",
        help="Draw the lines plan with 2x longitudinal compression.",
    )
    args = parser.parse_args()
    generated = generate_hull(
        HullParameters.reference_39ft(),
        n_stations=31,
        n_points_per_half_station=19,
    )
    hydro = compute_hydrostatics(generated.mesh)
    lines = args.output_dir / LINES_PATH.name
    views = args.output_dir / VIEWS_PATH.name
    contracted = args.output_dir / CONTRACTED_PATH.name
    render_lines_plan(lines, generated, hydro, contracted=False)
    render_3d_views(views, generated)
    render_lines_plan(contracted, generated, hydro, contracted=True)
    if args.contracted:
        render_lines_plan(lines, generated, hydro, contracted=True)
    print(f"wrote {lines}")
    print(f"wrote {views}")
    print(f"wrote {contracted}")
    print(
        "hydrostatics "
        f"disp_kg={hydro.displacement_kg:.3f} lcb={hydro.lcb_m:.4f} "
        f"vcb={hydro.vcb_m:.4f} wpa={hydro.waterplane_area_m2:.4f} "
        f"bmt={hydro.bmt_m:.4f} bml={hydro.bml_m:.4f} "
        f"cb={hydro.cb:.4f} cp={hydro.cp:.4f} cm={hydro.cm:.4f} cwp={hydro.cwp:.4f}"
    )


if __name__ == "__main__":
    main()
