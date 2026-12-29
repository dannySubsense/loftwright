#!/usr/bin/env python3
"""Write precedent-section overlays, curvature plots, and the SOR parametric study."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from loftwright.precedent_sections.analysis import (
    current_hull_stations,
    family_envelope,
    family_groups,
    hull_descriptor_table,
)
from loftwright.precedent_sections.descriptors import signed_curvature_along_girth
from loftwright.precedent_sections.loader import load_precedent_sections
from loftwright.precedents import load_precedents, vessel_metrics

ROOT = Path(__file__).resolve().parents[1]
RENDER_DIR = ROOT / "docs" / "renders"
STUDY_IDS = (
    "arcona-385",
    "arcona-415",
    "x-yachts-x4-0",
    "solaris-40",
    "j-121",
    "jpk-1180",
    "hallberg-rassy-370",
)
FAMILY_COLORS = {
    "modern_performance_cruiser": "#1f4e79",
    "light_modern_cruiser_racer": "#2e7d4f",
    "ims_cruiser_racer": "#8a5a00",
    "ior_cruiser_racer": "#6b3fa0",
    "firm_bilge_performance": "#b85c38",
    "shallow_firm_bilge": "#888888",
    "wineglass_r_class": "#0b6e4f",
    "shoal_centerboard": "#3d5a80",
}


def _plot_section(ax, station: dict, *, color: str, label: str | None, lw: float, alpha: float = 1.0) -> None:
    y = np.asarray(station["half_breadth_m"], dtype=float)
    z = np.asarray(station["z_m"], dtype=float)
    ax.plot(y, z, color=color, lw=lw, alpha=alpha, label=label)
    ax.plot(-y, z, color=color, lw=lw, alpha=alpha)


def render_family_overlays(current: dict, groups: dict) -> list[Path]:
    paths = []
    for family, hulls in groups.items():
        fig, axes = plt.subplots(1, 3, figsize=(12.5, 4.6), sharey=True)
        for ax, station_id, title in zip(axes, (2, 5, 8), ("Station 2", "Station 5", "Station 8")):
            for hull in hulls:
                _plot_section(
                    ax,
                    hull.stations[station_id],
                    color=FAMILY_COLORS.get(family, "#333333"),
                    label=hull.hull_id,
                    lw=1.4,
                    alpha=0.9,
                )
            _plot_section(ax, current["stations"][station_id], color="#c0392b", label="current 39 ft", lw=2.2)
            ax.axhline(0.0, color="#444444", lw=0.6)
            ax.set_aspect("equal", adjustable="box")
            ax.set_title(title)
            ax.set_xlabel("half-breadth (m)")
            ax.grid(True, alpha=0.25)
        axes[0].set_ylabel("z (m), DWL = 0")
        axes[-1].legend(fontsize=7, loc="lower right")
        fig.suptitle(f"Current 39 ft sections vs {family.replace('_', ' ')}")
        fig.tight_layout()
        path = RENDER_DIR / f"overlay_{family}.png"
        fig.savefig(path, dpi=140)
        plt.close(fig)
        paths.append(path)
    return paths


def render_target_overlay(current: dict, groups: dict) -> Path:
    fig, axes = plt.subplots(2, 3, figsize=(12.5, 8.2))
    target = groups["modern_performance_cruiser"]
    for ax, station_id in zip(axes.ravel(), (1, 2, 4, 5, 7, 8)):
        for hull in target:
            y = np.asarray(hull.stations[station_id]["half_breadth_m"]) / hull.bwl_m
            z = np.asarray(hull.stations[station_id]["z_m"]) / hull.tc_m
            ax.plot(y, z, color="#1f4e79", lw=1.3, alpha=0.85, label=hull.hull_id)
            ax.plot(-y, z, color="#1f4e79", lw=1.3, alpha=0.85)
        y = np.asarray(current["stations"][station_id]["half_breadth_m"]) / current["bwl_m"]
        z = np.asarray(current["stations"][station_id]["z_m"]) / current["tc_m"]
        ax.plot(y, z, color="#c0392b", lw=2.2, label="current 39 ft")
        ax.plot(-y, z, color="#c0392b", lw=2.2)
        ax.axhline(0.0, color="#444444", lw=0.6)
        ax.set_aspect("equal", adjustable="box")
        ax.set_title(f"Station {station_id}")
        ax.set_xlabel("y / BWL")
        ax.set_ylabel("z / Tc")
        ax.grid(True, alpha=0.25)
    axes[0, -1].legend(fontsize=7)
    fig.suptitle("Do the current sections look like a modern performance cruiser?\nNondimensional overlay vs DSYHS Series 4 relatives, Sysser 46/47/48")
    fig.tight_layout()
    path = RENDER_DIR / "overlay_target_performance_cruiser.png"
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return path


def render_curvature(current: dict, groups: dict) -> Path:
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 8.0))
    pairs = ((5, axes[0, 0], "Station 5 curvature"), (8, axes[0, 1], "Station 8 curvature"), (2, axes[1, 0], "Station 2 curvature"))
    target = groups["modern_performance_cruiser"]
    for station_id, ax, title in pairs:
        for hull in target:
            s, kappa = signed_curvature_along_girth(
                hull.stations[station_id]["half_breadth_m"], hull.stations[station_id]["z_m"]
            )
            ax.plot(s / s[-1], kappa, lw=1.2, label=hull.hull_id)
        s, kappa = signed_curvature_along_girth(
            current["stations"][station_id]["half_breadth_m"], current["stations"][station_id]["z_m"]
        )
        ax.plot(s / s[-1], kappa, color="#c0392b", lw=2.0, label="current 39 ft")
        ax.set_title(title)
        ax.set_xlabel("girth fraction, keel to sheer")
        ax.set_ylabel("signed curvature (1/m)")
        ax.grid(True, alpha=0.25)
        ax.legend(fontsize=7)
    ax = axes[1, 1]
    families = [
        "modern_performance_cruiser",
        "light_modern_cruiser_racer",
        "ims_cruiser_racer",
        "ior_cruiser_racer",
        "wineglass_r_class",
        "shoal_centerboard",
    ]
    labels = []
    radii = []
    for family in families:
        vals = []
        for hull in groups[family]:
            row = hull_descriptor_table(hull.stations)[5]
            vals.append(row["min_bilge_radius_m"])
        labels.append(family.replace("_", "\n"))
        radii.append(vals)
    current_r = hull_descriptor_table(current["stations"])[5]["min_bilge_radius_m"]
    ax.boxplot(radii, tick_labels=labels)
    ax.axhline(current_r, color="#c0392b", lw=1.6, label=f"current midship radius {current_r:.2f} m")
    ax.set_ylabel("midship min bilge radius (m)")
    ax.set_title("Turn radius by family, station 5")
    ax.legend(fontsize=7)
    ax.tick_params(axis="x", labelsize=7)
    fig.tight_layout()
    path = RENDER_DIR / "curvature_along_girth.png"
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return path


def render_parametric_study() -> tuple[Path, Path, dict]:
    vessels = [v for v in load_precedents() if v.vessel_id in STUDY_IDS]
    rows = []
    for vessel in vessels:
        metrics = vessel_metrics(vessel)
        rows.append(
            {
                "id": vessel.vessel_id,
                "name": vessel.name,
                "lwl_m": metrics.get("lwl_m"),
                "displacement_kg": metrics.get("displacement_kg"),
                "dl_ratio": metrics.get("dl_ratio"),
                "sa_d_ratio": metrics.get("sa_d_ratio"),
                "sail_area_m2": metrics.get("sail_area_m2"),
                "beam_m": metrics.get("beam_m"),
            }
        )
    fig, ax = plt.subplots(figsize=(7.6, 5.4))
    for row in rows:
        if row["dl_ratio"] is None or row["sa_d_ratio"] is None:
            ax.scatter([], [])
            continue
        ax.scatter(row["dl_ratio"], row["sa_d_ratio"], s=42)
        ax.annotate(row["name"], (row["dl_ratio"], row["sa_d_ratio"]), fontsize=7, xytext=(4, 3), textcoords="offset points")
    ax.axvspan(160, 200, color="#1f4e79", alpha=0.08)
    ax.axvline(176.1, color="#b42318", linestyle="--", linewidth=1.0, label="current hull D/L 176; SA/D blank")
    ax.set_xlim(115, 210)
    ax.set_xlabel("D/L")
    ax.set_ylabel("SA/D")
    ax.set_title("Working peer set: D/L vs SA/D\nblank SA/D means the seed record has no sail area")
    ax.legend(fontsize=7, loc="lower right")
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    scatter = RENDER_DIR / "parametric_dl_sad.png"
    fig.savefig(scatter, dpi=140)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.6, 5.4))
    for row in rows:
        if row["lwl_m"] is None or row["displacement_kg"] is None:
            continue
        ax.scatter(row["lwl_m"], row["displacement_kg"], s=42)
        ax.annotate(row["name"], (row["lwl_m"], row["displacement_kg"]), fontsize=7, xytext=(4, 3), textcoords="offset points")
    ax.scatter([10.80], [7958.7], s=54, marker="x", color="#b42318")
    ax.annotate("current 39 ft", (10.80, 7958.7), fontsize=7, xytext=(4, 3), textcoords="offset points", color="#b42318")
    ax.set_xlabel("LWL (m)")
    ax.set_ylabel("displacement (kg)")
    ax.set_title("Working peer set: LWL vs displacement")
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    scatter2 = RENDER_DIR / "parametric_lwl_disp.png"
    fig.savefig(scatter2, dpi=140)
    plt.close(fig)
    return scatter, scatter2, {"peers": rows}


def main() -> None:
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    hulls = load_precedent_sections()
    groups = family_groups(hulls)
    current = current_hull_stations()
    paths = []
    paths.extend(render_family_overlays(current, groups))
    paths.append(render_target_overlay(current, groups))
    paths.append(render_curvature(current, groups))
    scatter, scatter2, study = render_parametric_study()
    paths.extend([scatter, scatter2])

    current_rows = hull_descriptor_table(
        current["stations"],
        bwl_m=current["bwl_m"],
        tc_m=current["tc_m"],
        cm=current["cm"],
    )
    families = {name: family_envelope(members) for name, members in groups.items()}
    summary = {
        "current": {
            "bwl_m": current["bwl_m"],
            "tc_m": current["tc_m"],
            "bwl_over_tc": current["bwl_over_tc"],
            "cm_target": current["cm"],
            "stations": current_rows,
        },
        "families": {
            name: {
                "hull_ids": [h.hull_id for h in groups[name]],
                "bwl_over_tc": [h.bwl_m / h.tc_m for h in groups[name]],
                "station_5": [
                    {"hull_id": item["hull_id"], **next(row for row in item["stations"] if row["station"] == 5)}
                    for item in payload["hulls"]
                ],
                "envelope_station_5": payload["envelope"]["5"],
            }
            for name, payload in families.items()
        },
        "parametric_study": study,
        "renders": [str(path.relative_to(ROOT)) for path in paths],
    }
    out = RENDER_DIR / "precedent_section_summary.json"
    out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(paths)} renders and {out}")


if __name__ == "__main__":
    main()
