#!/usr/bin/env python3
"""True-scale renders of the family-driven 39 ft loft.

Every section and body-plan axes uses one length scale and equal aspect.
Precedent stations are multiplied by 10.80 / LWL on both y and z.
"""

from __future__ import annotations

import json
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
from loftwright.hull.parametric import evaluate_sac, hull_layout, sac_area_at
from loftwright.hydrostatics.ratios import compute_yacht_ratios
from loftwright.hydrostatics.solver import compute_hydrostatics
from loftwright.hydrostatics.stability import MassProperties, compute_stability_curve
from loftwright.precedent_sections.analysis import current_hull_stations, scale_factor_to_lwl, scaled_station_yz
from loftwright.hull.sections import curvature_along_arc_length
from loftwright.precedent_sections.loader import load_precedent_sections

ROOT = Path(__file__).resolve().parents[1]
RENDER_DIR = ROOT / "docs" / "renders"
BEFORE_PATH = Path("/tmp/loftwright-before/current_stations.json")
DIAGONAL_COLORS = {"D1": "#9b2226", "D2": "#bb3e03", "D3": "#ca6702", "D4": "#ee9b00"}


def _equal(ax, xlabel: str, ylabel: str) -> None:
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, alpha=0.25)
    ax.axhline(0.0, color="#1f4e79", lw=0.8)
    ax.axvline(0.0, color="#444444", lw=0.6)


def _plot_yz(ax, y, z, *, color, lw, label=None, side="both") -> None:
    y = np.asarray(y, dtype=float)
    z = np.asarray(z, dtype=float)
    if side in ("both", "starboard"):
        ax.plot(y, z, color=color, lw=lw, label=label)
    if side in ("both", "port"):
        ax.plot(-y, z, color=color, lw=lw, label=None if side == "both" else label)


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


def render_3d(path: Path, generated) -> None:
    fig = plt.figure(figsize=(11.5, 7.2), facecolor="#f4f1ea")
    ax = fig.add_subplot(111, projection="3d", facecolor="#fbfaf6")
    triangles = generated.mesh.vertices[generated.mesh.faces]
    colors = []
    for tri in triangles:
        z = float(tri[:, 2].mean())
        colors.append((0.55, 0.38, 0.28, 0.96) if z < -0.02 else (0.22, 0.36, 0.50, 0.96))
    ax.add_collection3d(Poly3DCollection(triangles, facecolors=colors, edgecolor="#d7e2ea", linewidths=0.03))
    lo, hi = generated.mesh.bounds()
    pad = 0.04 * (hi - lo)
    ax.set_xlim(lo[0] - pad[0], hi[0] + pad[0])
    ax.set_ylim(lo[1] - pad[1], hi[1] + pad[1])
    ax.set_zlim(lo[2] - pad[2], hi[2] + pad[2])
    ax.set_box_aspect((float(hi[0] - lo[0]), float(hi[1] - lo[1]), float(hi[2] - lo[2])))
    ax.view_init(elev=22, azim=-48)
    ax.set_title("39 ft family loft, 3D view")
    ax.set_xlabel("X bow (m)")
    ax.set_ylabel("Y port (m)")
    ax.set_zlabel("Z up (m)")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def render_lines(path: Path, generated) -> None:
    params = generated.parameters
    port = generated.surfaces["port"]
    fig = plt.figure(figsize=(16.4, 12.6), facecolor="#f4f1ea")
    grid = fig.add_gridspec(3, 2, width_ratios=[1.35, 1.0])
    ax_profile = fig.add_subplot(grid[0, 0])
    ax_half = fig.add_subplot(grid[1, 0])
    ax_diag = fig.add_subplot(grid[2, 0])
    ax_body = fig.add_subplot(grid[:, 1])

    xs = np.linspace(0.0, params.loa_m, 200)
    sheer = [sheer_z(params, float(x)) for x in xs]
    keel = [keel_z(params, float(x)) for x in xs]
    ax_profile.plot(xs, sheer, color="#1d3557", lw=1.8, label="Sheer")
    ax_profile.plot(xs, keel, color="#6d4c41", lw=2.0, label="Keel")
    ax_profile.axhline(0.0, color="#1d6fa5", lw=1.1, ls="--", label="DWL")
    for buttock_y in (0.4, 0.8, 1.2):
        pts = []
        for x in np.linspace(0.0, params.loa_m, 120):
            curve = _sample_curve(port, _u_for_x(port, float(x)), 80)
            z_hit = _section_at_y(curve, buttock_y)
            if z_hit is not None:
                pts.append((float(x), z_hit))
        if len(pts) >= 2:
            arr = np.asarray(pts)
            ax_profile.plot(arr[:, 0], arr[:, 1], color="#457b9d", lw=1.1)
    ax_profile.set_title("Profile")
    _equal(ax_profile, "X (m, bow +)", "Z (m)")
    ax_profile.legend(fontsize=8, frameon=False)

    deck_y, dwl_y = [], []
    for x in xs:
        curve = _sample_curve(port, _u_for_x(port, float(x)), 80)
        deck_y.append(float(curve[-1, 1]))
        y_wl = _section_at_z(curve, 0.0)
        dwl_y.append(0.0 if y_wl is None else y_wl)
    ax_half.plot(xs, deck_y, color="#1d3557", lw=1.8, label="Deck edge")
    ax_half.plot(xs, dwl_y, color="#1d6fa5", lw=1.4, label="DWL")
    for z_wl in (-0.40, -0.25, -0.12):
        pts = []
        for x in np.linspace(0.0, params.loa_m, 120):
            curve = _sample_curve(port, _u_for_x(port, float(x)), 80)
            y_hit = _section_at_z(curve, z_wl)
            if y_hit is not None:
                pts.append((float(x), y_hit))
        if len(pts) >= 2:
            arr = np.asarray(pts)
            ax_half.plot(arr[:, 0], arr[:, 1], color="#2a9d8f", lw=0.9)
    ax_half.set_title("Half-breadth plan")
    _equal(ax_half, "X (m, bow +)", "Y (m)")
    ax_half.legend(fontsize=8, frameon=False)

    stations = stations_from_generated(generated)
    diagonal_curves = extract_diagonal_curves(stations, default_diagonals())
    baseline = 0.0
    diag_x, diag_y = [], []
    for curve in diagonal_curves:
        color = DIAGONAL_COLORS.get(curve.spec.name, "#6d4c41")
        if curve.points:
            arr_x = np.array([hit.station_x_m for hit in curve.points])
            arr_s = np.array([hit.s_m for hit in curve.points])
            ax_diag.plot(arr_x, baseline + arr_s, color=color, lw=1.2, label=curve.spec.name)
            diag_x.extend(arr_x.tolist())
            diag_y.extend((baseline + arr_s).tolist())
            baseline += float(np.max(arr_s)) + 0.28
        theta = np.deg2rad(curve.spec.angle_deg)
        ray_s = np.linspace(0.0, 2.2, 20)
        ax_body.plot(ray_s * np.cos(theta), curve.spec.z0_m - ray_s * np.sin(theta), color=color, lw=0.8, ls=":")
    ax_diag.set_title("Rabl diagonals")
    ax_diag.set_aspect("equal", adjustable="box")
    ax_diag.set_xlabel("X (m)")
    ax_diag.set_ylabel("developed diagonal (m)")
    ax_diag.grid(True, alpha=0.25)
    ax_diag.legend(fontsize=8, frameon=False)

    stations_x = station_abscissae(params, 11)
    mid = 0.5 * params.loa_m
    body_x, body_y = [], []
    for index, x in enumerate(stations_x):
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
    for z_wl in (-0.40, -0.25, -0.12, 0.0):
        ax_body.axhline(z_wl, color="#7a8aa0", lw=0.6, ls=":")
    ax_body.axvline(0.0, color="#222222", lw=0.9)
    ax_body.set_title("Body plan, aft left, forward right")
    _equal(ax_body, "half-breadth (m)", "Z (m)")
    fig.suptitle("39 ft family loft, Rabl lines, true scale")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def render_body_plan(path: Path, stations: list[dict], title: str, color: str) -> None:
    fig, ax = plt.subplots(figsize=(10.4, 6.4))
    half_ys, zs = [], []
    for station in stations:
        station_id = int(station["station"])
        y = np.asarray(station["half_breadth_m"], dtype=float)
        z = np.asarray(station["z_m"], dtype=float)
        half_ys.extend(y.tolist())
        zs.extend(z.tolist())
        if station_id < 5:
            _plot_yz(ax, y, z, color=color, lw=1.3, side="port")
        elif station_id > 5:
            _plot_yz(ax, y, z, color=color, lw=1.3, side="starboard")
        else:
            _plot_yz(ax, y, z, color=color, lw=1.8, side="both")
    beam = max(half_ys) if half_ys else 1.0
    for z_wl in (-0.40, -0.25, -0.12):
        ax.axhline(z_wl, color="#7a8aa0", lw=0.6, ls=":")
    ax.set_xlim(-beam * 1.18, beam * 1.18)
    ax.set_ylim(min(zs) - 0.12, max(zs) + 0.18)
    _equal(ax, "half-breadth (m); aft stations left, forward stations right", "z (m), DWL = 0")
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def render_overlay(path: Path, current: dict, target_hulls) -> None:
    target_lwl = float(current["lwl_m"])
    fig, axes = plt.subplots(2, 3, figsize=(12.8, 8.6))
    for ax, station_id in zip(axes.ravel(), (1, 2, 4, 5, 7, 8)):
        for hull in target_hulls:
            y, z = scaled_station_yz(hull.stations[station_id], scale_factor_to_lwl(hull.lwl_m, target_lwl))
            _plot_yz(ax, y, z, color="#1f4e79", lw=1.3, label=hull.hull_id)
        st = current["stations"][station_id]
        _plot_yz(ax, st["half_breadth_m"], st["z_m"], color="#c0392b", lw=2.2, label="rebuilt 39 ft")
        _equal(ax, f"half-breadth (m) at {target_lwl:.2f} m LWL", "z (m), DWL = 0")
        ax.set_title(f"Station {station_id}")
    axes[0, -1].legend(fontsize=7)
    fig.suptitle(
        "Rebuilt 39 ft sections vs Sysser 46/47/48\n"
        f"Uniform scale to {target_lwl:.2f} m LWL; equal aspect, metres"
    )
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def render_before_after(path: Path, before: dict, after: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12.6, 6.2), sharex=True, sharey=True)
    for ax, hull, title, color in (
        (axes[0], before, "Before: PR #12 reference loft", "#c0392b"),
        (axes[1], after, "After: family-driven loft", "#1f4e79"),
    ):
        half_ys, zs = [], []
        for station in hull["stations"]:
            station_id = int(station["station"])
            y = station["half_breadth_m"]
            z = station["z_m"]
            half_ys.extend(y)
            zs.extend(z)
            if station_id < 5:
                _plot_yz(ax, y, z, color=color, lw=1.2, side="port")
            elif station_id > 5:
                _plot_yz(ax, y, z, color=color, lw=1.2, side="starboard")
            else:
                _plot_yz(ax, y, z, color=color, lw=1.7, side="both")
        beam = max(half_ys)
        ax.set_xlim(-beam * 1.18, beam * 1.18)
        ax.set_ylim(min(zs) - 0.12, max(zs) + 0.18)
        _equal(ax, "half-breadth (m); aft left, forward right", "z (m)")
        ax.set_title(title)
    fig.suptitle("Body plan before and after, true scale, equal aspect")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def render_curvature(path: Path, current: dict, target_hulls) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(12.8, 4.4))
    target_lwl = float(current["lwl_m"])
    for ax, station_id in zip(axes, (2, 5, 8)):
        for hull in target_hulls:
            y, z = scaled_station_yz(hull.stations[station_id], scale_factor_to_lwl(hull.lwl_m, target_lwl))
            s, kappa = curvature_along_arc_length(y, z, n=161, smooth=5)
            ax.plot(s / s[-1], kappa, lw=1.2, label=hull.hull_id)
        st = current["stations"][station_id]
        s, kappa = curvature_along_arc_length(st["half_breadth_m"], st["z_m"], n=161, smooth=5)
        ax.plot(s / s[-1], kappa, color="#c0392b", lw=2.0, label="rebuilt 39 ft")
        ax.set_title(f"Station {station_id}")
        ax.set_xlabel("girth fraction")
        ax.set_ylabel("signed curvature (1/m)")
        ax.grid(True, alpha=0.25)
        ax.legend(fontsize=7)
    fig.suptitle("Curvature along girth, family scaled uniformly to 10.80 m LWL")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def render_sac(path: Path, params, ratios) -> None:
    fig, ax = plt.subplots(figsize=(10.5, 5.6))
    xs = np.linspace(hull_layout(params).x_ap, hull_layout(params).x_fp, 161)
    ax.plot(xs, [sac_area_at(params, float(x)) for x in xs], color="#1d3557", lw=2.0, label="Family SAC target")
    ax.plot(ratios.sectional_area_x_m, ratios.sectional_area_m2, color="#c0392b", lw=1.6, label="Mesh SAC")
    ax.set_xlabel("X (m)")
    ax.set_ylabel("immersed area (m²)")
    ax.set_title("Sectional area curve, family target and mesh")
    ax.grid(True, alpha=0.25)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def render_family_sac_overlay(path: Path, params, ratios) -> None:
    """Overlay the mesh SAC on Sysser 46/47/48 curves scaled to the design LWL."""
    from loftwright.hull.family_sac import scaled_hull_areas
    from loftwright.hull.parametric import build_sectional_area_curve, primary_targets

    layout = hull_layout(params)
    targets = primary_targets(params)
    sac = build_sectional_area_curve(params)
    fig, ax = plt.subplots(figsize=(10.5, 5.6))
    colors = {"dsyhs-sysser-46": "#2a6f97", "dsyhs-sysser-47": "#52796f", "dsyhs-sysser-48": "#bc6c25"}
    for hull_id, color in colors.items():
        areas = np.asarray(scaled_hull_areas(hull_id, params.lwl_m), dtype=np.float64)
        # Scale each measured curve to the same displacement as the target so
        # the overlay compares shape. Cp and LCB stay those of the measured curve.
        xi = np.arange(11, dtype=np.float64) / 10.0
        volume = float(np.trapezoid(areas, xi * params.lwl_m))
        areas *= targets.volume_m3 / max(volume, 1e-9)
        ax.plot(layout.x_ap + xi * params.lwl_m, areas, color=color, lw=1.3, label=hull_id)
    ax.plot(sac.x_m, sac.area_m2, color="#1d3557", lw=2.2, label="family target")
    ax.plot(ratios.sectional_area_x_m, ratios.sectional_area_m2, color="#c0392b", lw=1.6, label="rebuilt 39 ft")
    ax.set_xlabel("X (m)")
    ax.set_ylabel("immersed area (m²)")
    ax.set_title("SAC overlay, Sysser curves scaled to LWL 10.80 m and the target volume")
    ax.grid(True, alpha=0.25)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def render_gz(path: Path, generated, hydro) -> None:
    mass = MassProperties(hydro.displacement_kg, hydro.lcb_m, -0.35, 0.0)
    curve = compute_stability_curve(generated.mesh, mass, heel_max_deg=150.0, heel_step_deg=5.0, free_to_trim=True)
    fig, ax = plt.subplots(figsize=(10.5, 5.8))
    ax.plot([p.heel_deg for p in curve.points], [p.gz_m for p in curve.points], color="#1d3557", lw=2.0)
    ax.axhline(0.0, color="#8a8478", lw=0.8)
    ax.set_xlabel("Heel (deg)")
    ax.set_ylabel("GZ (m)")
    ax.set_title(f"Free-to-trim GZ, VCG = -0.35 m, GM = {curve.initial_gm_m:.3f} m, AVS = {curve.avs_deg:.1f} deg")
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    params = HullParameters.reference_39ft()
    generated = generate_hull(params, n_stations=21, n_points_per_half_station=13)
    hydro = compute_hydrostatics(generated.mesh)
    ratios = compute_yacht_ratios(params, hydro, generated.mesh)
    current = current_hull_stations(params)
    target = [hull for hull in load_precedent_sections() if hull.family == "modern_performance_cruiser"]
    before = json.loads(BEFORE_PATH.read_text(encoding="utf-8"))["hull"]

    paths = {
        "3d": RENDER_DIR / "loft_39ft_3d.png",
        "lines": RENDER_DIR / "loft_39ft_lines_rabl.png",
        "body": RENDER_DIR / "body_plan_rebuilt_39ft.png",
        "overlay": RENDER_DIR / "overlay_rebuilt_vs_sysser_46_47_48.png",
        "before_after": RENDER_DIR / "body_plan_before_after.png",
        "curvature": RENDER_DIR / "curvature_rebuilt_vs_family.png",
        "sac": RENDER_DIR / "sac_target_vs_actual.png",
        "sac_overlay": RENDER_DIR / "sac_family_overlay.png",
        "gz": RENDER_DIR / "gz_curve_rebuilt.png",
    }
    render_3d(paths["3d"], generated)
    render_lines(paths["lines"], generated)
    render_body_plan(paths["body"], current["stations"], "Rebuilt 39 ft body plan, true scale, LWL 10.80 m", "#1f4e79")
    render_overlay(paths["overlay"], current, target)
    render_before_after(paths["before_after"], before, current)
    render_curvature(paths["curvature"], current, target)
    render_sac(paths["sac"], params, ratios)
    render_family_sac_overlay(paths["sac_overlay"], params, ratios)
    render_gz(paths["gz"], generated, hydro)
    print("wrote", ", ".join(str(path.relative_to(ROOT)) for path in paths.values()))


if __name__ == "__main__":
    main()
