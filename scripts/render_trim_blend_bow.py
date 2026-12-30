#!/usr/bin/env python3
"""True-scale bow renders for the trim-blend edit."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from loftwright.domain.hull import HullParameters
from loftwright.hull.generator import generate_hull
from loftwright.hull.nurbs import evaluate_surface, sample_surface
from loftwright.hull.parametric import hull_layout, keel_z, sheer_z

OUT = Path("/opt/cursor/artifacts")


def _equal(ax, xlabel: str, ylabel: str) -> None:
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, color="#d9d3c5", linewidth=0.5)
    ax.set_facecolor("#fbfaf6")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    params = replace(HullParameters.reference_39ft(), bow_method="trim_blend")
    generated = generate_hull(params)
    result = generated.trim_blend
    layout = hull_layout(params)
    port = generated.surfaces["port"]

    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    xs = np.linspace(layout.x_fp - 0.8, params.loa_m, 240)
    ax.plot(xs, [keel_z(params, float(x)) for x in xs], color="#1d3557", lw=1.4, label="stem profile")
    ax.plot(xs, [sheer_z(params, float(x)) for x in xs], color="#9b2226", lw=1.2, label="sheer")
    ax.plot(result.cut_port[:, 0], result.cut_port[:, 2], color="#e76f51", lw=1.3, label="cut")
    ax.plot(result.stem_curve[:, 0], result.stem_curve[:, 2], color="#2a9d8f", lw=1.0, label="kept stem")
    _equal(ax, "X (m)", "Z (m)")
    ax.set_title("Trim-blend bow profile")
    ax.legend(frameon=False, fontsize=8)
    fig.savefig(OUT / "trim_blend_profile.png", dpi=160, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    ax.plot(result.cut_port[:, 0], result.cut_port[:, 1], color="#e76f51", lw=1.3, label="port cut")
    for curve in result.blend_curves[::3]:
        ax.plot(curve[:, 0], curve[:, 1], color="#1d3557", lw=0.7)
    ax.plot(result.stem_curve[:, 0], result.stem_curve[:, 1], color="#2a9d8f", lw=1.0)
    _equal(ax, "X (m)", "Y (m)")
    ax.set_title("Trim-blend bow plan")
    ax.legend(frameon=False, fontsize=8)
    fig.savefig(OUT / "trim_blend_plan.png", dpi=160, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.4, 6.4))
    patch = sample_surface(result.patch_port, 36, 24)
    for i in range(0, patch.shape[0], 2):
        ax.plot(patch[i, :, 1], patch[i, :, 2], color="#1d3557", lw=0.8)
    ax.plot(result.cut_port[:, 1], result.cut_port[:, 2], color="#e76f51", lw=1.1, label="cut")
    _equal(ax, "Y (m)", "Z (m)")
    ax.set_xlim(-0.01, 0.20)
    ax.set_title("Trim-blend body plan, bow")
    ax.legend(frameon=False, fontsize=8)
    fig.savefig(OUT / "trim_blend_body.png", dpi=160, bbox_inches="tight")
    plt.close(fig)

    patch = sample_surface(result.patch_port, 80, 40)
    fig, ax = plt.subplots(figsize=(7.2, 6.4))
    # Zebra: stripe by a fixed direction projected onto the plan/profile.
    shade = np.sin(18.0 * (patch[:, :, 0] + 0.35 * patch[:, :, 1] + 0.15 * patch[:, :, 2]))
    ax.contourf(patch[:, :, 0], patch[:, :, 2], shade, levels=16, cmap="gray")
    ax.plot(result.cut_port[:, 0], result.cut_port[:, 2], color="#e76f51", lw=1.0)
    _equal(ax, "X (m)", "Z (m)")
    ax.set_title("Bow patch zebra, profile")
    fig.savefig(OUT / "trim_blend_zebra.png", dpi=160, bbox_inches="tight")
    plt.close(fig)
    print(OUT / "trim_blend_profile.png")
    print(OUT / "trim_blend_plan.png")
    print(OUT / "trim_blend_body.png")
    print(OUT / "trim_blend_zebra.png")
    print("seam", result.seam)
    print("centreline", result.centreline)
    print("fairness", result.fairness)


if __name__ == "__main__":
    main()
