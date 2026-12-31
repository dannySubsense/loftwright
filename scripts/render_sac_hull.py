#!/usr/bin/env python3
"""Publication renders of the classical SAC 39 ft offshore monohull."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

from loftwright.domain.hull import HullParameters
from loftwright.fairing.rabl import default_diagonals, extract_diagonal_curves, stations_from_generated
from loftwright.hull.generator import generate_hull, keel_z, sheer_z, station_abscissae
from loftwright.hull.nurbs import evaluate_surface
from loftwright.hull.parametric import (
    classical_design,
    evaluate_sac,
    primary_targets,
    sac_area_at,
)
from loftwright.hydrostatics.ratios import compute_yacht_ratios
from loftwright.hydrostatics.solver import compute_hydrostatics
from loftwright.hydrostatics.stability import MassProperties, compute_stability_curve


ARTIFACT_DIR = Path("/opt/cursor/artifacts")
VIEWS_PATH = ARTIFACT_DIR / "loftwright_39ft_sac_3d_views.png"
LINES_PATH = ARTIFACT_DIR / "loftwright_39ft_sac_lines_plan_rabl.png"
CONTRACTED_PATH = ARTIFACT_DIR / "loftwright_39ft_sac_contracted.png"
SAC_PATH = ARTIFACT_DIR / "loftwright_39ft_sac_sectional_area_curve.png"
GZ_PATH = ARTIFACT_DIR / "loftwright_39ft_sac_gz_stability_curve.png"
DIAGONAL_COLORS = {"D1": "#9b2226", "D2": "#bb3e03", "D3": "#ca6702", "D4": "#ee9b00"}


def _sample_curve(surface, u: float, n: int = 90) -> np.ndarray:
    vs = np.linspace(0.0, 1.0, n)
    return np.vstack([evaluate_surface(surface, u, float(v)) for v in vs])


def _u_for_x(surface, x: float, n: int = 90) -> float:
    us = np.linspace(0.0, 1.0, n)
    xs = np.array([evaluate_surface(surface, float(u), 0.0)[0] for u in us])
    return float(np.interp(x, xs, us))


def _section_at_y(curve: np.ndarray, y_target: float) -> float | None:
    order = np.argsort(curve[:, 1])
    ys, zs = curve[order, 1], curve[order, 2]
    if y_target < float(ys.min()) - 1e-9 or y_target > float(ys.max()) + 1e-9:
        return None
    return float(np.interp(y_target, ys, zs))


def _section_at_z(curve: np.ndarray, z_target: float) -> float | None:
    hits = []
    for i in range(len(curve) - 1):
        z0, z1 = curve[i, 2], curve[i + 1, 2]
        if (z0 - z_target) * (z1 - z_target) <= 0.0 and z0 != z1:
            t = (z_target - z0) / (z1 - z0)
            hits.append(float(curve[i, 1] + t * (curve[i + 1, 1] - curve[i, 1])))
    return max(hits) if hits else None


def _equal_2d(ax, xs, ys, pad=0.08) -> None:
    xmin, xmax = float(np.min(xs)), float(np.max(xs))
    ymin, ymax = float(np.min(ys)), float(np.max(ys))
    dx = max(xmax - xmin, 1e-6)
    dy = max(ymax - ymin, 1e-6)
    ax.set_xlim(xmin - pad * dx, xmax + pad * dx)
    ax.set_ylim(ymin - pad * dy, ymax + pad * dy)
    ax.set_aspect("equal", adjustable="box")


def _style(ax) -> None:
    ax.set_facecolor("#fbfaf6")
    ax.grid(True, color="#d9d3c5", linewidth=0.6)
    ax.tick_params(labelsize=8, colors="#333333")
    for spine in ax.spines.values():
        spine.set_color("#8a8478")


def render_3d_views(path: Path, generated) -> None:
    fig = plt.figure(figsize=(18.8, 11.2), facecolor="#f4f1ea")
    mesh = generated.mesh
    triangles = mesh.vertices[mesh.faces]
    colors = []
    for tri in triangles:
        z = float(tri[:, 2].mean())
        if z < -0.02:
            colors.append((0.55, 0.38, 0.28, 0.96))
        elif z < 0.04:
            colors.append((0.33, 0.48, 0.58, 0.96))
        else:
            colors.append((0.22, 0.36, 0.50, 0.96))

    def _draw_3d(ax, elev, azim, title):
        collection = Poly3DCollection(
            triangles, facecolors=colors, edgecolor="#d7e2ea", linewidths=0.03, alpha=0.97
        )
        ax.add_collection3d(collection)
        port = generated.surfaces["port"]
        for u in np.linspace(0.0, 0.96, 12):
            curve = _sample_curve(port, float(u), 56)
            if float(np.max(np.abs(curve[:, 1]))) < 1e-4:
                continue
            ax.plot(curve[:, 0], curve[:, 1], curve[:, 2], color="#10263d", lw=0.65)
            ax.plot(curve[:, 0], -curve[:, 1], curve[:, 2], color="#10263d", lw=0.65)
        keel = np.vstack([evaluate_surface(port, float(u), 0.0) for u in np.linspace(0.0, 1.0, 120)])
        ax.plot(keel[:, 0], keel[:, 1], keel[:, 2], color="#6d4c41", lw=1.6)
        lo, hi = mesh.bounds()
        pad = 0.04 * (hi - lo)
        ax.set_xlim(lo[0] - pad[0], hi[0] + pad[0])
        ax.set_ylim(lo[1] - pad[1], hi[1] + pad[1])
        ax.set_zlim(lo[2] - pad[2], hi[2] + pad[2])
        ax.set_box_aspect((float(hi[0] - lo[0]), float(hi[1] - lo[1]), float(hi[2] - lo[2])))
        ax.view_init(elev=elev, azim=azim)
        ax.set_title(title, fontsize=11, color="#1d3557")
        ax.set_xlabel("X bow")
        ax.set_ylabel("Y port")
        ax.set_zlabel("Z up")
        ax.tick_params(labelsize=7)
        ax.xaxis.pane.fill = False
        ax.yaxis.pane.fill = False
        ax.zaxis.pane.fill = False

    ax_persp = fig.add_subplot(2, 3, 1, projection="3d", facecolor="#fbfaf6")
    _draw_3d(ax_persp, 22, -48, "3D perspective")
    ax_bow = fig.add_subplot(2, 3, 2, projection="3d", facecolor="#fbfaf6")
    _draw_3d(ax_bow, 12, 180, "Bow view")
    ax_stern = fig.add_subplot(2, 3, 3, projection="3d", facecolor="#fbfaf6")
    _draw_3d(ax_stern, 12, 0, "Stern view")

    params = generated.parameters
    ax_profile = fig.add_subplot(2, 3, 4)
    _style(ax_profile)
    xs = np.linspace(0.0, params.loa_m, 240)
    sheer = [sheer_z(params, float(x)) for x in xs]
    keel = [keel_z(params, float(x)) for x in xs]
    ax_profile.plot(xs, sheer, color="#1d3557", lw=1.8, label="Sheer")
    ax_profile.plot(xs, keel, color="#6d4c41", lw=2.0, label="Keel / rocker")
    ax_profile.axhline(0.0, color="#1d6fa5", lw=1.2, ls="--", label="DWL")
    ax_profile.set_title("Profile  ·  convex rocker and single-concave sheer", loc="left", fontsize=12, color="#1d3557")
    ax_profile.set_xlabel("X (m, bow +)")
    ax_profile.set_ylabel("Z (m)")
    ax_profile.legend(fontsize=8, frameon=False, loc="lower right")
    _equal_2d(ax_profile, xs, np.concatenate([sheer, keel, [0.0]]))

    ax_plan = fig.add_subplot(2, 3, (5, 6))
    _style(ax_plan)
    port = generated.surfaces["port"]
    dwl = []
    deck = []
    for x in xs:
        curve = _sample_curve(port, _u_for_x(port, float(x)), 80)
        y_wl = _section_at_z(curve, 0.0)
        if y_wl is not None:
            dwl.append((float(x), y_wl))
        deck.append((float(x), float(curve[-1, 1])))
    dwl_arr = np.asarray(dwl)
    deck_arr = np.asarray(deck)
    ax_plan.plot(deck_arr[:, 0], deck_arr[:, 1], color="#1d3557", lw=1.8, label="Deck edge")
    ax_plan.plot(deck_arr[:, 0], -deck_arr[:, 1], color="#1d3557", lw=1.8)
    if len(dwl_arr):
        ax_plan.plot(dwl_arr[:, 0], dwl_arr[:, 1], color="#1d6fa5", lw=1.4, label="DWL")
        ax_plan.plot(dwl_arr[:, 0], -dwl_arr[:, 1], color="#1d6fa5", lw=1.4)
    ax_plan.axhline(0.0, color="#8a8478", lw=0.8)
    ax_plan.set_title("Plan", loc="left", fontsize=12, color="#1d3557")
    ax_plan.set_xlabel("X (m, bow +)")
    ax_plan.set_ylabel("Y (m)")
    ax_plan.legend(fontsize=8, frameon=False, loc="upper right")
    _equal_2d(ax_plan, xs, np.concatenate([deck_arr[:, 1], -deck_arr[:, 1], [0.0]]))

    fig.suptitle(
        "Loftwright 39 ft offshore monohull  ·  classical SAC loft",
        fontsize=15,
        color="#1d3557",
        x=0.02,
        ha="left",
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=180, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)


def render_lines_plan(path: Path, generated, hydro, *, contracted: bool) -> None:
    params = generated.parameters
    port = generated.surfaces["port"]
    x_scale = 0.5 if contracted else 1.0
    fig = plt.figure(figsize=(16.8, 13.4), facecolor="#f4f1ea")
    grid = fig.add_gridspec(3, 2, width_ratios=[1.35, 1.0], height_ratios=[1.0, 1.0, 0.95])
    ax_profile = fig.add_subplot(grid[0, 0])
    ax_half = fig.add_subplot(grid[1, 0])
    ax_diag = fig.add_subplot(grid[2, 0])
    ax_body = fig.add_subplot(grid[:, 1])
    for ax in (ax_profile, ax_half, ax_diag, ax_body):
        _style(ax)

    xs = np.linspace(0.0, params.loa_m, 200)
    sheer = [sheer_z(params, float(x)) for x in xs]
    keel = [keel_z(params, float(x)) for x in xs]
    ax_profile.plot(xs * x_scale, sheer, color="#1d3557", lw=1.8, label="Sheer")
    ax_profile.plot(xs * x_scale, keel, color="#6d4c41", lw=2.0, label="Keel / rocker")
    ax_profile.axhline(0.0, color="#1d6fa5", lw=1.2, ls="--", label="DWL")
    for buttock_y in (0.4, 0.8, 1.2):
        pts = []
        for x in np.linspace(0.0, params.loa_m, 120):
            curve = _sample_curve(port, _u_for_x(port, float(x)), 80)
            z_hit = _section_at_y(curve, buttock_y)
            if z_hit is not None:
                pts.append((float(x), z_hit))
        if len(pts) >= 2:
            arr = np.asarray(pts)
            ax_profile.plot(arr[:, 0] * x_scale, arr[:, 1], color="#457b9d", lw=1.15)
    ax_profile.set_title(
        "Profile" if not contracted else "Profile  ·  contracted 2x",
        loc="left",
        fontsize=12,
        color="#1d3557",
    )
    ax_profile.set_xlabel("X (m, bow +)" if not contracted else "X / 2 (m, contracted)")
    ax_profile.set_ylabel("Z (m)")
    ax_profile.legend(fontsize=8, frameon=False, loc="lower right")
    _equal_2d(ax_profile, xs * x_scale, np.concatenate([sheer, keel, [0.0]]))

    deck_y, dwl_y = [], []
    for x in xs:
        curve = _sample_curve(port, _u_for_x(port, float(x)), 80)
        deck_y.append(float(curve[-1, 1]))
        y_wl = _section_at_z(curve, 0.0)
        dwl_y.append(0.0 if y_wl is None else y_wl)
    ax_half.plot(xs * x_scale, deck_y, color="#1d3557", lw=1.8, label="Deck edge")
    ax_half.plot(xs * x_scale, dwl_y, color="#1d6fa5", lw=1.4, label="DWL")
    for z_wl in (-0.45, -0.28, -0.12):
        pts = []
        for x in np.linspace(0.0, params.loa_m, 120):
            curve = _sample_curve(port, _u_for_x(port, float(x)), 80)
            y_hit = _section_at_z(curve, z_wl)
            if y_hit is not None:
                pts.append((float(x), y_hit))
        if len(pts) >= 2:
            arr = np.asarray(pts)
            ax_half.plot(arr[:, 0] * x_scale, arr[:, 1], color="#2a9d8f", lw=0.9)
    ax_half.axhline(0.0, color="#8a8478", lw=0.8)
    ax_half.set_title(
        "Half-breadth plan" if not contracted else "Half-breadth plan  ·  contracted 2x",
        loc="left",
        fontsize=12,
        color="#1d3557",
    )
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
            arr_x = np.array([hit.station_x_m for hit in curve.points]) * x_scale
            arr_s = np.array([hit.s_m for hit in curve.points])
            ax_diag.plot(arr_x, baseline + arr_s, color=color, lw=1.25, label=curve.spec.name)
            diag_x.extend(arr_x.tolist())
            diag_y.extend((baseline + arr_s).tolist())
            baseline += float(np.max(arr_s)) + 0.28
        theta = np.deg2rad(curve.spec.angle_deg)
        ray_s = np.linspace(0.0, 2.2, 20)
        ax_body.plot(
            ray_s * np.cos(theta),
            curve.spec.z0_m - ray_s * np.sin(theta),
            color=color,
            lw=0.8,
            ls=":",
        )
    ax_diag.set_title("S. S. Rabl diagonals", loc="left", fontsize=12, color="#1d3557")
    if diag_x:
        _equal_2d(ax_diag, diag_x, diag_y + [0.0])

    stations_x = station_abscissae(params, 11)
    mid = 0.5 * params.loa_m
    body_x, body_y = [], []
    for x in stations_x:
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
    ax_body.set_title("Body plan  ·  round bilges, aft left, forward right", loc="left", fontsize=12, color="#1d3557")
    _equal_2d(ax_body, body_x, body_y)

    title = "Loftwright 39 ft offshore monohull  ·  S. S. Rabl lines plan"
    if contracted:
        title = "Loftwright 39 ft offshore monohull  ·  contracted 2x fairing view"
    fig.suptitle(title, fontsize=15, color="#1d3557", x=0.02, ha="left")
    fig.text(
        0.62,
        0.035,
        (
            f"LOA {params.loa_m:.2f} m\nLWL {params.lwl_m:.2f} m\n"
            f"Disp. {hydro.displacement_kg:.1f} kg\nLCB {hydro.lcb_m:.3f} m\n"
            f"Cb {hydro.cb:.3f}   Cp {hydro.cp:.3f}\nCm {hydro.cm:.3f}   Cwp {hydro.cwp:.3f}\n"
            f"Mesh {generated.n_stations} × {generated.n_points_per_half_station}"
        ),
        fontsize=8.5,
        family="DejaVu Sans Mono",
        color="#1d3557",
        va="bottom",
        bbox={"boxstyle": "round,pad=0.45", "facecolor": "#fffdf8", "edgecolor": "#c9c1b2"},
    )
    fig.subplots_adjust(left=0.07, right=0.98, top=0.92, bottom=0.18, hspace=0.38, wspace=0.24)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=180, facecolor=fig.get_facecolor())
    plt.close(fig)


def render_gz(path: Path, generated, hydro) -> None:
    mass = MassProperties(hydro.displacement_kg, hydro.lcb_m, -0.35, 0.0)
    curve = compute_stability_curve(
        generated.mesh,
        mass,
        heel_max_deg=150.0,
        heel_step_deg=5.0,
        free_to_trim=True,
    )
    heels = [point.heel_deg for point in curve.points]
    gzs = [point.gz_m for point in curve.points]
    fig, ax = plt.subplots(figsize=(12.4, 7.2), facecolor="#f4f1ea")
    ax.set_facecolor("#fbfaf6")
    ax.plot(heels, gzs, color="#1d3557", lw=2.2, label="GZ free-to-trim")
    ax.axhline(0.0, color="#8a8478", lw=0.9)
    ax.axvline(0.0, color="#8a8478", lw=0.9)
    ax.scatter([0.0], [0.0], color="#1d6fa5", zorder=3)
    ax.annotate(
        f"GM = {curve.initial_gm_m:.3f} m",
        xy=(4.0, 0.08),
        fontsize=11,
        color="#1d3557",
    )
    ax.scatter([curve.angle_of_max_gz_deg], [curve.max_gz_m], color="#9b2226", zorder=3)
    ax.annotate(
        f"peak GZ = {curve.max_gz_m:.3f} m @ {curve.angle_of_max_gz_deg:.1f}°",
        xy=(curve.angle_of_max_gz_deg, curve.max_gz_m),
        xytext=(curve.angle_of_max_gz_deg + 6.0, curve.max_gz_m + 0.04),
        fontsize=11,
        color="#9b2226",
        arrowprops={"arrowstyle": "->", "color": "#9b2226"},
    )
    if curve.avs_deg is not None:
        ax.axvline(curve.avs_deg, color="#bb3e03", lw=1.2, ls="--")
        ax.annotate(
            f"AVS = {curve.avs_deg:.2f}°",
            xy=(curve.avs_deg, 0.0),
            xytext=(curve.avs_deg - 28.0, 0.18),
            fontsize=11,
            color="#bb3e03",
            arrowprops={"arrowstyle": "->", "color": "#bb3e03"},
        )
    ax.set_xlabel("Heel (deg)")
    ax.set_ylabel("GZ (m)")
    ax.set_title(
        "Loftwright 39 ft SAC monohull  ·  free-to-trim GZ and AVS   VCG = −0.35 m",
        loc="left",
        fontsize=13,
        color="#1d3557",
    )
    ax.grid(True, color="#d9d3c5", linewidth=0.6)
    ax.legend(frameon=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=180, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    print(
        f"GZ GM={curve.initial_gm_m:.4f} peak={curve.max_gz_m:.4f} "
        f"at {curve.angle_of_max_gz_deg:.2f} AVS={curve.avs_deg}"
    )


def render_sac(path: Path, generated, hydro, ratios) -> None:
    params = generated.parameters
    design = classical_design(params)
    targets = primary_targets(params)
    evaluation = evaluate_sac(
        params,
        ratios.sectional_area_x_m,
        ratios.sectional_area_m2,
        actual_cp=hydro.cp,
        actual_cm=hydro.cm,
        actual_lcb_pct_lwl=ratios.lcb_pct_lwl,
    )
    fig, ax = plt.subplots(figsize=(12.6, 7.4), facecolor="#f4f1ea")
    ax.set_facecolor("#fbfaf6")
    xs = np.linspace(design.layout.x_ap, design.layout.x_fp, 161)
    target = [sac_area_at(params, float(x)) for x in xs]
    ax.plot(xs, target, color="#1d3557", lw=2.0, label="Target SAC")
    ax.plot(
        ratios.sectional_area_x_m,
        ratios.sectional_area_m2,
        color="#9b2226",
        lw=1.4,
        marker="o",
        ms=3.5,
        label="Actual immersed station areas",
    )
    ax.scatter(
        design.sac.x_m,
        design.sac.area_m2,
        color="#1d6fa5",
        zorder=3,
        label="Stations 0–10",
    )
    ax.axhline(targets.ax_m2, color="#bb3e03", lw=1.0, ls="--", label=f"Ax = {targets.ax_m2:.3f} m²")
    lcb_x = design.layout.x_fp - (ratios.lcb_pct_lwl / 100.0) * params.lwl_m
    ax.axvline(lcb_x, color="#2a9d8f", lw=1.1, ls=":", label=f"LCB {ratios.lcb_pct_lwl:.2f}% LWL")
    ax.set_xlabel("X (m, bow +)")
    ax.set_ylabel("Immersed sectional area (m²)")
    ax.set_title(
        "Sectional Area Curve  ·  10 stations, master section Ax, Cp and LCB",
        loc="left",
        fontsize=13,
        color="#1d3557",
    )
    ax.grid(True, color="#d9d3c5", linewidth=0.6)
    ax.legend(frameon=False, fontsize=8)
    ax.text(
        0.02,
        0.98,
        (
            f"Family SAC Cp {design.sac.cp:.3f}   actual Cp {hydro.cp:.3f}\n"
            f"Target Cm {targets.cm:.3f}   actual Cm {hydro.cm:.3f}\n"
            f"Family SAC LCB {design.sac.lcb_pct_lwl:.2f}%   actual {ratios.lcb_pct_lwl:.2f}%\n"
            f"Ax {targets.ax_m2:.3f} m²   RMS area error {evaluation.rms_area_error_m2:.3f} m²\n"
            f"Mesh {generated.n_stations} × {generated.n_points_per_half_station}"
        ),
        transform=ax.transAxes,
        va="top",
        fontsize=9,
        family="DejaVu Sans Mono",
        color="#1d3557",
        bbox={"boxstyle": "round,pad=0.4", "facecolor": "#fffdf8", "edgecolor": "#c9c1b2"},
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=180, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> None:
    params = HullParameters.reference_39ft()
    generated = generate_hull(params, n_stations=31, n_points_per_half_station=19)
    hydro = compute_hydrostatics(generated.mesh)
    ratios = compute_yacht_ratios(params, hydro, generated.mesh)
    render_3d_views(VIEWS_PATH, generated)
    render_lines_plan(LINES_PATH, generated, hydro, contracted=False)
    render_lines_plan(CONTRACTED_PATH, generated, hydro, contracted=True)
    render_sac(SAC_PATH, generated, hydro, ratios)
    render_gz(GZ_PATH, generated, hydro)
    print(f"wrote {VIEWS_PATH}")
    print(f"wrote {LINES_PATH}")
    print(f"wrote {CONTRACTED_PATH}")
    print(f"wrote {SAC_PATH}")
    print(f"wrote {GZ_PATH}")
    print(
        "hydrostatics "
        f"disp_kg={hydro.displacement_kg:.3f} lcb={hydro.lcb_m:.4f} "
        f"cb={hydro.cb:.4f} cp={hydro.cp:.4f} cm={hydro.cm:.4f} cwp={hydro.cwp:.4f}"
    )


if __name__ == "__main__":
    main()
