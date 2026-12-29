#!/usr/bin/env python3
"""True-scale renders of the ND41 39 ft loft."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

from loftwright.domain.hull import HullParameters
from loftwright.hull.generator import generate_hull
from loftwright.hull.nd41 import nd41_schedule
from loftwright.hull.parametric import half_section_yz, hull_layout, keel_z, sheer_z, waterline_half_beam

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "renders"


def _equal(ax, xlabel, ylabel):
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, alpha=0.25)
    ax.axhline(0.0, color="#1f4e79", lw=0.8)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    params = HullParameters.nd41_39ft()
    layout = hull_layout(params)
    generated = generate_hull(params, n_stations=41, n_points_per_half_station=25)

    fig, ax = plt.subplots(figsize=(8.5, 7.5))
    for i in range(11):
        x = layout.x_ap + i / 10.0 * params.lwl_m
        section = half_section_yz(params, float(x))
        sign = 1.0 if i >= 5 else -1.0
        ax.plot(sign * section[:, 0], section[:, 1], color="#1f4e79", lw=1.0)
    _equal(ax, "half-breadth (m)", "z (m)")
    ax.set_title("ND41 body plan, 11 LWL stations")
    fig.tight_layout()
    fig.savefig(OUT / "nd41_body_plan.png", dpi=140)
    plt.close(fig)

    fig, axes = plt.subplots(3, 1, figsize=(10, 9), sharex=True)
    xs = np.linspace(0.0, params.loa_m, 240)
    axes[0].plot(xs, [sheer_z(params, float(x)) for x in xs], color="#1f4e79")
    axes[0].plot(xs, [keel_z(params, float(x)) for x in xs], color="#9b2226")
    axes[0].set_ylabel("profile z (m)")
    axes[1].plot(xs, [waterline_half_beam(params, float(x)) for x in xs], color="#1f4e79")
    axes[1].set_ylabel("DWL half-breadth (m)")
    for z, color in ((-0.2, "#bb3e03"), (0.4, "#2a9d8f"), (0.9, "#6d597a")):
        ys = []
        for x in xs:
            section = half_section_yz(params, float(x))
            if z < section[0, 1] or z > section[-1, 1]:
                ys.append(np.nan)
            else:
                ys.append(float(np.interp(z, section[:, 1], section[:, 0])))
        axes[2].plot(xs, ys, color=color, label=f"z={z:.1f}")
    axes[2].set_ylabel("half-breadth (m)")
    axes[2].set_xlabel("x (m)")
    axes[2].legend(loc="upper right", fontsize=8)
    for ax in axes:
        ax.set_aspect("equal", adjustable="box")
        ax.grid(True, alpha=0.25)
    fig.suptitle("ND41 lines, true scale")
    fig.tight_layout()
    fig.savefig(OUT / "nd41_lines.png", dpi=140)
    plt.close(fig)

    fig = plt.figure(figsize=(9, 6))
    ax = fig.add_subplot(111, projection="3d")
    port = generated.station_grids["port"]
    faces = []
    for i in range(len(port) - 1):
        for j in range(port.shape[1] - 1):
            faces.append([port[i, j], port[i + 1, j], port[i + 1, j + 1], port[i, j + 1]])
            faces.append(
                [
                    [p[0], -p[1], p[2]] for p in (port[i, j], port[i + 1, j], port[i + 1, j + 1], port[i, j + 1])
                ]
            )
    mesh = Poly3DCollection(faces, alpha=0.92, linewidths=0.05, edgecolors="#234")
    mesh.set_facecolor("#8fb8d6")
    ax.add_collection3d(mesh)
    ax.set_xlim(0, params.loa_m)
    ax.set_ylim(-2.2, 2.2)
    ax.set_zlim(-0.7, 1.6)
    ax.set_box_aspect((params.loa_m, 4.4, 2.3))
    ax.view_init(18, -60)
    ax.set_title("ND41 loft")
    fig.tight_layout()
    fig.savefig(OUT / "nd41_3d.png", dpi=140)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2))
    bow_x = np.linspace(layout.x_fp - 0.8, params.loa_m, 160)
    axes[0].plot(bow_x, [keel_z(params, float(x)) for x in bow_x], color="#9b2226", label="keel")
    axes[0].plot(bow_x, [sheer_z(params, float(x)) for x in bow_x], color="#1f4e79", label="stem/sheer")
    axes[0].set_title("Bow profile")
    stern_x = np.linspace(0.0, layout.x_ap + 1.6, 160)
    axes[1].plot(stern_x, [keel_z(params, float(x)) for x in stern_x], color="#9b2226")
    axes[1].plot(stern_x, [sheer_z(params, float(x)) for x in stern_x], color="#1f4e79")
    axes[1].set_title("Stern profile")
    for ax in axes:
        _equal(ax, "x (m)", "z (m)")
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "nd41_bow_stern.png", dpi=140)
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(11, 4.2))
    schedule = {round(row.xi, 2): row for row in nd41_schedule(params.transom_variant)}
    for ax, xi, title in (
        (axes[0], 0.0, "Transom"),
        (axes[1], 0.5, "Midship"),
        (axes[2], 0.9, "Entrance"),
    ):
        x = layout.x_ap + xi * params.lwl_m
        section = half_section_yz(params, float(x))
        ax.plot(section[:, 0], section[:, 1], color="#1f4e79", label="loft")
        row = schedule.get(round(xi, 2))
        if row is not None:
            ax.plot([row.y_wl_m], [0.0], "o", color="#9b2226", label="ND41 DWL")
            ax.plot([row.y_deck_m], [sheer_z(params, float(x))], "s", color="#2a9d8f", label="ND41 deck")
            flare = np.deg2rad(row.flare_deg)
            z_flare = np.linspace(-0.12, 0.18, 8)
            ax.plot(row.y_wl_m + z_flare * np.tan(flare), z_flare, color="#9b2226", lw=0.8, label="ND41 flare")
        _equal(ax, "y (m)", "z (m)")
        ax.set_title(title)
        ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(OUT / "nd41_section_overlay.png", dpi=140)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4.6))
    xs = np.linspace(layout.x_ap, layout.x_fp, 160)
    for z, color in ((0.0, "#1f4e79"), (-0.15, "#bb3e03"), (-0.30, "#2a9d8f"), (0.40, "#6d597a")):
        ys = []
        for x in xs:
            section = half_section_yz(params, float(x))
            if z < section[0, 1] or z > section[-1, 1]:
                ys.append(np.nan)
            else:
                ys.append(float(np.interp(z, section[:, 1], section[:, 0])))
        ax.plot(xs, ys, color=color, label=f"z={z:.2f}")
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("x (m)")
    ax.set_ylabel("half-breadth (m)")
    ax.set_title("ND41 half-breadth plan")
    ax.legend(fontsize=8)
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    fig.savefig(OUT / "nd41_half_breadth.png", dpi=140)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4.6))
    for slope, color in ((0.35, "#1f4e79"), (0.55, "#bb3e03"), (0.80, "#2a9d8f")):
        ys = []
        for x in xs:
            section = half_section_yz(params, float(x))
            keel = float(section[0, 1])
            target = slope * (section[:, 1] - keel)
            hit = np.where(section[:, 0] >= target)[0]
            ys.append(float(section[hit[0], 0]) if len(hit) else np.nan)
        ax.plot(xs, ys, color=color, label=f"diagonal {slope:.2f}")
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("x (m)")
    ax.set_ylabel("half-breadth (m)")
    ax.set_title("ND41 Rabl diagonals")
    ax.legend(fontsize=8)
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    fig.savefig(OUT / "nd41_diagonals.png", dpi=140)
    plt.close(fig)


if __name__ == "__main__":
    main()
