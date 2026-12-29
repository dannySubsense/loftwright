#!/usr/bin/env python3
"""True-scale bow and stern renders for the family loft."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from loftwright.domain.hull import HullParameters
from loftwright.fairing.rabl import default_diagonals, extract_diagonal_curves, stations_from_generated
from loftwright.hull.ends import TransomHandles, default_transom_handles, family_stem_handles, resolve_stem_handles
from loftwright.hull.generator import build_transom_grid, generate_hull, keel_z, sheer_z, station_abscissae
from loftwright.hull.parametric import half_section_yz, hull_layout
from loftwright.precedent_sections.ends import load_ends, load_modern_ends
from loftwright.precedent_sections.loader import load_precedent_sections

ROOT = Path(__file__).resolve().parents[1]
RENDER_DIR = ROOT / "docs" / "renders"
BEFORE = Path("/tmp/loftwright-before/ends_before.json")


def _equal(ax, xlabel, ylabel) -> None:
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, alpha=0.25)
    ax.axhline(0.0, color="#1f4e79", lw=0.8)


def _family_profiles(lwl_m: float):
    payload = load_ends()
    rows = []
    for row in payload["hulls"]:
        if row["hull_id"] not in {"dsyhs-sysser-46", "dsyhs-sysser-47", "dsyhs-sysser-48"}:
            continue
        scale = lwl_m / 10.0
        x = np.asarray(row["profile_10m"]["x_m"], dtype=float) * scale
        z = np.asarray(row["profile_10m"]["z_m"], dtype=float) * scale
        rows.append((row["hull_id"], x, z))
    return rows


def render_profile_closeups(params, path_bow: Path, path_stern: Path) -> None:
    layout = hull_layout(params)
    fig, ax = plt.subplots(figsize=(8.4, 5.6))
    for hull_id, x, z in _family_profiles(params.lwl_m):
        bow = x >= 0.82 * params.lwl_m
        ax.plot(x[bow], z[bow], lw=1.2, label=hull_id)
    xs = np.linspace(layout.x_ap + 0.82 * params.lwl_m, params.loa_m, 180)
    ax.plot(xs - layout.x_ap, [keel_z(params, float(x)) for x in xs], color="#9b2226", lw=2.2, label="39 ft stem")
    ax.plot(xs - layout.x_ap, [sheer_z(params, float(x)) for x in xs], color="#1d3557", lw=1.4, label="39 ft sheer")
    # Modern rake chords, true scale, from the DWL at this boat's FP.
    z_head = float(sheer_z(params, params.loa_m))
    x_fp = params.lwl_m
    for boat in load_modern_ends()["boats"]:
        rake = boat["stem_rake_from_vertical_deg"]["value"]
        if rake is None:
            continue
        dx = z_head * np.tan(np.deg2rad(float(rake)))
        ax.plot([x_fp, x_fp + dx], [0.0, z_head], lw=1.0, ls="--", label=f"{boat['name']} {rake:.0f} deg")
    ax.set_xlim(0.82 * params.lwl_m, max(params.loa_m - layout.x_ap, 12.2))
    ax.set_ylim(-0.50, 1.50)
    _equal(ax, "X from AP (m)", "Z (m), DWL = 0")
    ax.set_title("Bow profile, Sysser stems and modern rake chords")
    ax.legend(fontsize=7, frameon=False)
    fig.tight_layout()
    fig.savefig(path_bow, dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8.4, 5.6))
    for hull_id, x, z in _family_profiles(params.lwl_m):
        stern = x <= 0.18 * params.lwl_m
        ax.plot(x[stern], z[stern], lw=1.2, label=hull_id)
    xs = np.linspace(0.0, layout.x_ap + 0.18 * params.lwl_m, 120)
    ax.plot(xs - layout.x_ap, [keel_z(params, float(x)) for x in xs], color="#9b2226", lw=2.2, label="39 ft run")
    ax.plot(xs - layout.x_ap, [sheer_z(params, float(x)) for x in xs], color="#1d3557", lw=1.4, label="39 ft sheer")
    _equal(ax, "X from AP (m)", "Z (m), DWL = 0")
    ax.set_title("Stern profile, family canoe sterns vs transom run")
    ax.legend(fontsize=7, frameon=False)
    fig.tight_layout()
    fig.savefig(path_stern, dpi=150)
    plt.close(fig)


def render_plan_closeups(params, path_entry: Path, path_transom: Path) -> None:
    layout = hull_layout(params)
    from loftwright.hull.parametric import deck_half_beam, waterline_half_beam

    fig, ax = plt.subplots(figsize=(8.2, 5.2))
    xs = np.linspace(layout.x_ap + 0.82 * params.lwl_m, params.loa_m, 160)
    ax.plot(xs, [waterline_half_beam(params, float(x)) for x in xs], color="#1d6fa5", lw=1.8, label="DWL")
    ax.plot(xs, [deck_half_beam(params, float(x)) for x in xs], color="#1d3557", lw=1.6, label="Deck")
    _equal(ax, "X (m)", "half-breadth (m)")
    ax.set_title("Entrance plan, true scale")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path_entry, dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8.2, 5.2))
    xs = np.linspace(0.0, layout.x_ap + 0.18 * params.lwl_m, 120)
    ax.plot(xs, [waterline_half_beam(params, float(x)) for x in xs], color="#1d6fa5", lw=1.8, label="DWL")
    ax.plot(xs, [deck_half_beam(params, float(x)) for x in xs], color="#1d3557", lw=1.6, label="Deck")
    handles = default_transom_handles(params)
    ax.plot([0.0, 0.0], [0.0, deck_half_beam(params, 0.0)], color="#9b2226", lw=2.0, label=f"transom {handles.style}")
    half_beam = 0.5 * params.beam_m
    for boat in load_modern_ends()["boats"]:
        ratio = boat["transom_beam_deck_over_bmax"]["value"]
        if ratio is None:
            continue
        y = float(ratio) * half_beam
        ax.plot([-0.15, 0.0], [y, y], lw=1.0, label=f"{boat['name']} deck {ratio:.2f}")
    _equal(ax, "X (m)", "half-breadth (m)")
    ax.set_title("Transom and run plan, true scale")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path_transom, dpi=150)
    plt.close(fig)


def render_body_ends(params, path: Path) -> None:
    layout = hull_layout(params)
    fig, ax = plt.subplots(figsize=(9.2, 6.2))
    stations = [0.0, 0.05, 0.10, 0.90, 0.95, 0.975, 1.0]
    for frac in stations:
        x = layout.x_ap + frac * params.lwl_m if frac > 0 else 0.0
        if frac == 0.0:
            x = 0.0
        section = half_section_yz(params, float(x))
        if frac < 0.5:
            ax.plot(-section[:, 0], section[:, 1], lw=1.3, label=f"{frac:.3f} LWL" if frac else "transom")
        else:
            ax.plot(section[:, 0], section[:, 1], lw=1.3, label=f"{frac:.3f} LWL")
    # stem stations
    for x, label in ((layout.x_fp, "FP"), (0.5 * (layout.x_fp + params.loa_m), "mid-stem")):
        section = half_section_yz(params, float(x))
        ax.plot(section[:, 0], section[:, 1], lw=1.5, ls="--", label=label)
    _equal(ax, "half-breadth (m); aft left, forward right", "Z (m)")
    ax.set_title("Body plan with extra end stations, true scale")
    ax.legend(fontsize=7, frameon=False, ncol=2)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def render_before_after(params, path: Path) -> None:
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    layout = hull_layout(params)
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 5.4), sharey=True)
    bx = [p[0] for p in before["profile"]]
    bz = [p[1] for p in before["profile"]]
    axes[0].plot(bx, bz, color="#9b2226", lw=2.0)
    axes[0].set_title("Before: Hermite stem")
    xs = np.linspace(0.0, params.loa_m, 241)
    axes[1].plot(xs, [keel_z(params, float(x)) for x in xs], color="#1f4e79", lw=2.0)
    axes[1].set_title("After: radiused forefoot and raked stem")
    for ax in axes:
        ax.set_xlim(9.2, 12.05)
        ax.set_ylim(-0.45, 1.50)
        _equal(ax, "X (m)", "Z (m)")
    fig.suptitle("Bow profile before and after, true scale")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def render_rabl_and_3d(generated, path_lines: Path, path_3d: Path) -> None:
    import sys

    sys.path.insert(0, str(ROOT))
    from scripts.render_family_loft import render_3d, render_lines

    render_lines(path_lines, generated)
    render_3d(path_3d, generated)


def render_transom_options(params, path: Path) -> None:
    generated = generate_hull(params, n_stations=15, n_points_per_half_station=11)
    port = generated.station_grids["port"][0]
    fig, axes = plt.subplots(1, 3, figsize=(11.4, 4.4))
    styles = (
        default_transom_handles(params),
        TransomHandles(style="radiused_plan", plan_radius_m=2.2, beam_ratio=params.transom_beam_ratio),
        TransomHandles(style="radiused_section", section_radius_m=0.22, beam_ratio=params.transom_beam_ratio),
    )
    for ax, handles in zip(axes, styles):
        grid = build_transom_grid(port, handles)
        ax.plot(grid[grid.shape[0] // 2, :, 1], grid[grid.shape[0] // 2, :, 2], color="#1d3557", lw=1.6)
        ax.plot(grid[:, -1, 1], grid[:, -1, 0], color="#9b2226", lw=1.4)
        ax.set_title(handles.style)
        ax.set_aspect("equal", adjustable="box")
        ax.grid(True, alpha=0.25)
        ax.set_xlabel("Y or plan X (m)")
    fig.suptitle("Transom options, true scale")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    params = HullParameters.reference_39ft()
    generated = generate_hull(params, n_stations=21, n_points_per_half_station=13)
    paths = {
        "bow": RENDER_DIR / "ends_bow_profile.png",
        "stern": RENDER_DIR / "ends_stern_profile.png",
        "entry": RENDER_DIR / "ends_entry_plan.png",
        "transom_plan": RENDER_DIR / "ends_transom_plan.png",
        "body": RENDER_DIR / "ends_body_plan.png",
        "before_after": RENDER_DIR / "ends_before_after_bow.png",
        "lines": RENDER_DIR / "loft_39ft_lines_rabl.png",
        "3d": RENDER_DIR / "loft_39ft_3d.png",
        "transom_opts": RENDER_DIR / "ends_transom_options.png",
    }
    render_profile_closeups(params, paths["bow"], paths["stern"])
    render_plan_closeups(params, paths["entry"], paths["transom_plan"])
    render_body_ends(params, paths["body"])
    if BEFORE.exists():
        render_before_after(params, paths["before_after"])
    render_rabl_and_3d(generated, paths["lines"], paths["3d"])
    render_transom_options(params, paths["transom_opts"])
    handles = resolve_stem_handles(params)
    family = family_stem_handles("modern_performance_cruiser", params.lwl_m)
    print("family stem", family)
    print("resolved stem", handles)
    print("wrote", ", ".join(str(p.relative_to(ROOT)) for p in paths.values() if p.exists() or True))


if __name__ == "__main__":
    main()
