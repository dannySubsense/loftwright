#!/usr/bin/env python3
"""True-scale rail renders for the bow-radius definition."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from loftwright.domain.hull import HullParameters
from loftwright.hull.generator import generate_hull
from loftwright.hull.parametric import keel_z, sheer_z

OUT = Path("/opt/cursor/artifacts")


def _equal(ax, xlabel: str, ylabel: str) -> None:
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, color="#d9d3c5", linewidth=0.5)
    ax.set_facecolor("#fbfaf6")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    params = replace(HullParameters.reference_39ft(), bow_method="radius")
    generated = generate_hull(params)
    result = generated.bow_radius
    xs = np.linspace(params.loa_m - 1.4, params.loa_m, 240)

    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    ax.plot(xs, [keel_z(params, float(x)) for x in xs], color="#1d3557", lw=1.4, label="stem profile")
    ax.plot(xs, [sheer_z(params, float(x)) for x in xs], color="#9b2226", lw=1.2, label="sheer")
    ax.plot(result.rail_port[:, 0], result.rail_port[:, 2], color="#e76f51", lw=1.3, label="port rail")
    ax.plot(result.stem_curve[:, 0], result.stem_curve[:, 2], color="#2a9d8f", lw=1.0, label="stem")
    _equal(ax, "X (m)", "Z (m)")
    ax.set_title("Bow-radius rail profile")
    ax.legend(frameon=False, fontsize=8)
    fig.savefig(OUT / "bow_radius_rail_profile.png", dpi=160, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8.5, 3.6))
    ax.plot(result.rail_port[:, 0], result.rail_port[:, 1], color="#e76f51", lw=1.3, label="port rail")
    ax.plot(result.rail_starboard[:, 0], result.rail_starboard[:, 1], color="#c44536", lw=1.3, label="starboard rail")
    ax.plot(result.stem_curve[:, 0], result.stem_curve[:, 1], color="#2a9d8f", lw=1.0, label="centreplane")
    ax.set_ylim(-0.04, 0.04)
    _equal(ax, "X (m)", "Y (m)")
    ax.set_title("Bow-radius rail plan")
    ax.legend(frameon=False, fontsize=8)
    fig.savefig(OUT / "bow_radius_rail_plan.png", dpi=160, bbox_inches="tight")
    plt.close(fig)
    print("max setback drop m", result.max_setback_drop_m)
    print(OUT / "bow_radius_rail_profile.png")
    print(OUT / "bow_radius_rail_plan.png")


if __name__ == "__main__":
    main()
