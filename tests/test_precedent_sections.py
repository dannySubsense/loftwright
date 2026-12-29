"""Precedent section dataset, descriptors, and family envelopes."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from loftwright.precedent_sections import (
    describe_half_section,
    describe_hull_stations,
    load_precedent_sections,
    max_area_cm,
)
from loftwright.precedent_sections.analysis import (
    current_hull_stations,
    family_envelope,
    family_groups,
    scale_factor_to_lwl,
    scaled_station_yz,
)

REPO = Path(__file__).resolve().parents[1]
DATASET = REPO / "data" / "precedent_sections" / "sections.json"
SOR = REPO / "data" / "sor" / "offshore-39.yaml"


def test_dataset_has_families_licenses_and_eleven_stations() -> None:
    hulls = load_precedent_sections()
    assert len(hulls) >= 5
    families = {hull.family for hull in hulls}
    assert "modern_performance_cruiser" in families
    assert "wineglass_r_class" in families
    assert "shoal_centerboard" in families
    assert "ior_cruiser_racer" in families
    licenses = {hull.license for hull in hulls}
    assert licenses <= {"CC0-1.0", "public-domain-us-federal"}
    for hull in hulls:
        assert [st["station"] for st in hull.stations] == list(range(11))
        assert hull.bwl_m > 0.0 and hull.tc_m > 0.0
        assert "orc" not in hull.source.lower()


def test_descriptors_are_deterministic_and_keep_wineglass_order() -> None:
    hull = next(item for item in load_precedent_sections() if item.hull_id == "haer-wa-187-pirate")
    mid = hull.stations[5]
    first = describe_half_section(mid["half_breadth_m"], mid["z_m"])
    second = describe_half_section(mid["half_breadth_m"], mid["z_m"])
    assert first == second
    assert first.min_bilge_radius_m > 0.0
    assert first.turn_girth_m > 0.0
    # A wineglass keel run is steep; the descriptor must not flatten the section
    # by sorting solely on z.
    assert min(mid["z_m"]) < -1.0
    assert first.section_area_coeff < 0.5


def test_target_family_envelope_is_a_spread_not_one_band() -> None:
    groups = family_groups()
    target = groups["modern_performance_cruiser"]
    assert len(target) >= 3
    envelope = family_envelope(target)
    radii = envelope["envelope"]["5"]["min_bilge_radius_m"]
    assert radii["max"] > radii["min"]
    assert len(radii["values"]) == len(target)
    current_hull = current_hull_stations()
    current = describe_hull_stations(
        current_hull["stations"],
        bwl_m=current_hull["bwl_m"],
        tc_m=current_hull["tc_m"],
        cm=current_hull["cm"],
    )[5]
    assert current["bwl_over_tc"] == pytest.approx(current_hull["bwl_over_tc"])
    assert current["cm"] == pytest.approx(0.68)
    assert "local_beam_over_depth" in current
    assert "turn_z_over_depth" in current
    assert "flare_dwl_deg" in current
    assert current["min_bilge_radius_m"] < radii["min"]
    assert current["curvature_spike_ratio"] > envelope["envelope"]["5"]["curvature_spike_ratio"]["max"]
    assert current["flare_dwl_deg"] < envelope["envelope"]["5"]["flare_dwl_deg"]["min"]


def test_straight_floor_with_tight_radius_is_the_current_midship_signature() -> None:
    current = describe_hull_stations(current_hull_stations()["stations"])
    mid = current[5]
    assert 10.0 <= mid["deadrise_deg"] <= 20.0
    assert mid["min_bilge_radius_m"] < 0.35
    assert mid["turn_girth_m"] < 0.40
    forward = current[8]
    assert forward["min_bilge_radius_m"] < mid["min_bilge_radius_m"]


def test_draft_sor_leaves_unknown_requirements_blank() -> None:
    text = SOR.read_text(encoding="utf-8")
    assert "status: DRAFT" in text
    assert "offshore_category:" in text
    assert "sail_area_m2:" in text
    payload = json.loads(DATASET.read_text(encoding="utf-8"))
    blob = json.dumps(payload).lower()
    assert "orc" not in blob
    assert payload["hulls"]


def test_loader_rejects_missing_dataset(tmp_path: Path) -> None:
    missing = tmp_path / "missing.json"
    with pytest.raises(FileNotFoundError):
        load_precedent_sections(missing)


def test_uniform_lwl_scale_uses_one_factor_on_both_axes() -> None:
    hull = next(item for item in load_precedent_sections() if item.hull_id == "dsyhs-sysser-46")
    current = current_hull_stations()
    scale = scale_factor_to_lwl(hull.lwl_m, current["lwl_m"])
    y, z = scaled_station_yz(hull.stations[5], scale)
    native_y = np.asarray(hull.stations[5]["half_breadth_m"], dtype=float)
    native_z = np.asarray(hull.stations[5]["z_m"], dtype=float)
    assert scale == pytest.approx(current["lwl_m"] / hull.lwl_m)
    assert y == pytest.approx(native_y * scale)
    assert z == pytest.approx(native_z * scale)
    # A BWL/Tc split would change the midship beam-to-depth ratio; uniform scale must not.
    native_ratio = (2.0 * float(np.max(native_y))) / (0.0 - float(np.min(native_z)))
    scaled_ratio = (2.0 * float(np.max(y))) / (0.0 - float(np.min(z)))
    assert scaled_ratio == pytest.approx(native_ratio)


def _quarter_circle(radius: float, n: int, noise: float = 0.0, seed: int = 1) -> tuple[np.ndarray, np.ndarray]:
    theta = np.linspace(0.0, 0.5 * np.pi, n)
    y = radius * np.sin(theta)
    z = -radius * np.cos(theta)
    if noise:
        rng = np.random.default_rng(seed)
        y = y + rng.normal(0.0, noise, n)
        z = z + rng.normal(0.0, noise, n)
    return y, z


def _floor_with_arc(radius: float, n: int) -> tuple[np.ndarray, np.ndarray]:
    n_leg = max(n // 3, 6)
    floor_y = np.linspace(0.0, 0.8, n_leg)
    floor_z = np.full(n_leg, -0.6)
    theta = np.linspace(-0.5 * np.pi, 0.0, max(n_leg, 8))
    arc_y = 0.8 + radius * np.cos(theta)
    arc_z = -0.3 + radius * np.sin(theta)
    side_y = np.full(n_leg, 0.8 + radius)
    side_z = np.linspace(-0.3, 0.4, n_leg)
    return np.concatenate([floor_y, arc_y, side_y]), np.concatenate([floor_z, arc_z, side_z])


def _box(n: int) -> tuple[np.ndarray, np.ndarray]:
    half = max(n // 2, 3)
    y = np.concatenate([np.linspace(0.0, 1.0, half), np.full(n - half, 1.0)])
    z = np.concatenate([np.full(half, -0.5), np.linspace(-0.5, 0.5, n - half)])
    return y, z


def _superellipse(n: int) -> tuple[np.ndarray, np.ndarray]:
    theta = np.linspace(0.0, 0.5 * np.pi, n)
    y = 1.2 * np.sin(theta) ** (2.0 / 3.0)
    z = -0.6 * np.cos(theta) ** (2.0 / 3.0)
    return y, z


@pytest.mark.parametrize("n", [17, 33, 49, 97])
def test_quarter_circle_radius_converges(n: int) -> None:
    desc = describe_half_section(*_quarter_circle(1.0, n))
    assert desc.min_bilge_radius_m == pytest.approx(1.0, rel=0.08, abs=0.08)


@pytest.mark.parametrize("n", [33, 49, 97])
def test_noisy_quarter_circle_radius_converges(n: int) -> None:
    desc = describe_half_section(*_quarter_circle(1.0, n, noise=0.0005, seed=n))
    assert desc.min_bilge_radius_m == pytest.approx(1.0, rel=0.15, abs=0.12)
    assert desc.turn_location_defined is False


@pytest.mark.parametrize("n", [24, 48, 96])
def test_floor_arc_radius_converges(n: int) -> None:
    desc = describe_half_section(*_floor_with_arc(0.3, n))
    assert desc.min_bilge_radius_m == pytest.approx(0.3, rel=0.12, abs=0.04)


@pytest.mark.parametrize("n", [9, 21, 81])
def test_box_corner_radius_is_finite_and_stable(n: int) -> None:
    desc = describe_half_section(*_box(n))
    assert np.isfinite(desc.min_bilge_radius_m)
    assert 0.0 < desc.min_bilge_radius_m < 0.20
    again = describe_half_section(*_box(n))
    assert again.min_bilge_radius_m == pytest.approx(desc.min_bilge_radius_m)


def test_box_radius_agrees_across_point_counts() -> None:
    radii = [describe_half_section(*_box(n)).min_bilge_radius_m for n in (9, 21, 81)]
    assert max(radii) - min(radii) < 0.04


@pytest.mark.parametrize("n", [25, 49, 97])
def test_superellipse_radius_is_stable_across_point_counts(n: int) -> None:
    desc = describe_half_section(*_superellipse(n))
    reference = describe_half_section(*_superellipse(97)).min_bilge_radius_m
    assert desc.min_bilge_radius_m == pytest.approx(reference, rel=0.12, abs=0.03)


def _quarter_circle_with_topside(
    n: int,
    noise: float = 0.0,
    seed: int = 1,
    *,
    long_final_segment: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    if long_final_segment:
        n_arc = max(n - 1, 16)
        theta = np.linspace(0.0, 0.5 * np.pi, n_arc)
        y = np.sin(theta)
        z = -np.cos(theta)
        y = np.concatenate([y, [1.0]])
        z = np.concatenate([z, [1.0]])
    else:
        n_arc = max(n - 8, 16)
        theta = np.linspace(0.0, 0.5 * np.pi, n_arc)
        y = np.sin(theta)
        z = -np.cos(theta)
        n_side = max(n - n_arc, 4)
        y = np.concatenate([y, np.full(n_side, 1.0)])
        z = np.concatenate([z, np.linspace(0.0, 1.0, n_side + 1)[1:]])
    if noise:
        rng = np.random.default_rng(seed)
        y = y + rng.normal(0.0, noise, len(y))
        z = z + rng.normal(0.0, noise, len(z))
    return y, z


@pytest.mark.parametrize("radius", [1.0, 2.0, 3.0])
@pytest.mark.parametrize("n", [20, 24, 28, 32])
@pytest.mark.parametrize("noise", [0.0, 0.0005])
def test_sparse_arc_radius_recovers_true_radius(radius: float, n: int, noise: float) -> None:
    desc = describe_half_section(*_quarter_circle(radius, n, noise=noise, seed=n + int(10 * radius)))
    tol = 0.12 * radius if noise else 0.08 * radius
    assert desc.min_bilge_radius_m == pytest.approx(radius, rel=0.08 if not noise else 0.12, abs=tol)


@pytest.mark.parametrize("n", [28, 40, 49, 73])
def test_quarter_circle_with_vertical_topside_keeps_radius(n: int) -> None:
    desc = describe_half_section(*_quarter_circle_with_topside(n))
    assert desc.min_bilge_radius_m == pytest.approx(1.0, rel=0.08, abs=0.08)


@pytest.mark.parametrize("n", [28, 40, 49, 73])
def test_quarter_circle_topside_sampled_by_angle_keeps_radius(n: int) -> None:
    n_arc = max(int(round(0.75 * n)), 16)
    theta = np.linspace(0.0, 0.5 * np.pi, n_arc)
    y = np.sin(theta)
    z = -np.cos(theta)
    n_side = max(n - n_arc, 2)
    y = np.concatenate([y, np.full(n_side, 1.0)])
    z = np.concatenate([z, np.linspace(0.0, 1.0, n_side + 1)[1:]])
    desc = describe_half_section(y, z)
    assert desc.min_bilge_radius_m == pytest.approx(1.0, rel=0.08, abs=0.08)


@pytest.mark.parametrize("n", [28, 40, 49, 73])
def test_quarter_circle_with_single_long_topside_segment_keeps_radius(n: int) -> None:
    desc = describe_half_section(*_quarter_circle_with_topside(n, long_final_segment=True))
    assert desc.min_bilge_radius_m == pytest.approx(1.0, rel=0.08, abs=0.08)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_noisy_quarter_circle_with_topside_keeps_radius(seed: int) -> None:
    desc = describe_half_section(*_quarter_circle_with_topside(49, noise=0.0005, seed=seed))
    assert desc.min_bilge_radius_m == pytest.approx(1.0, rel=0.12, abs=0.10)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_noisy_quarter_circle_with_long_topside_keeps_radius(seed: int) -> None:
    desc = describe_half_section(
        *_quarter_circle_with_topside(49, noise=0.0005, seed=seed, long_final_segment=True)
    )
    assert desc.min_bilge_radius_m == pytest.approx(1.0, rel=0.12, abs=0.10)


def test_circle_turn_location_is_stable_or_undefined() -> None:
    locations = []
    for n in (33, 49, 97):
        desc = describe_half_section(*_quarter_circle(1.0, n))
        locations.append(desc.turn_z_over_depth)
        assert desc.turn_location_defined is False
    assert max(locations) - min(locations) < 0.15


def test_published_dsyhs_cm_matches_max_area_section() -> None:
    payload = json.loads(DATASET.read_text(encoding="utf-8"))
    checked = 0
    for hull in payload["hulls"]:
        if not str(hull["hull_id"]).startswith("dsyhs-"):
            continue
        measured = max_area_cm(hull["stations"], float(hull["bwl_m"]), float(hull["tc_m"]))
        assert measured == pytest.approx(float(hull["cm"]), rel=0.04, abs=0.025)
        assert float(hull["cm_measured"]) == pytest.approx(measured, abs=0.002)
        checked += 1
    assert checked == 8


def test_kathleen_offsets_match_sheet3_corrected_cells() -> None:
    raw = json.loads((REPO / "data" / "precedent_sections" / "offsets" / "kathleen_ca2299.json").read_text(encoding="utf-8"))
    stations = {int(st["native"]): st for st in raw["stations_native_bow0"]}
    assert stations[6]["rabbet_h"] == ["0-1-0", "0-0-3"]
    assert stations[7]["rabbet_h"] == ["0-1-7", "0-2-0"]
    assert stations[8]["rabbet_h"] == ["0-11-2", "0-10-7"]
    assert stations[9]["rabbet_h"] == ["2-0-5", "2-0-5"]
    assert stations[10]["rabbet_h"] == [None, None]
    assert stations[7]["wl_in"]["34"] == ["5-2-2", "5-3-5"]
    assert stations[0]["wl_in"]["34"] == ["0-2-4", None]
    assert stations[6]["half_siding"] == ["0-5-0", "0-4-7"]
    assert stations[7]["wl_in"]["22"] == ["2-11-5", "3-2-2"]
    assert stations[7]["wl_in"]["16"] == ["1-11-5", "2-1-4"]
    assert stations[6]["wl_in"]["22"] == ["3-5-4", "3-8-5"]
    assert stations[6]["wl_in"]["10"] == ["1-6-3", "1-8-7"]
    assert stations[10]["wl_in"]["46"] == ["4-1-3", "4-1-5"]
    assert stations[5]["sheer_y"] == ["6-6-4", "6-5-4"]
    assert stations[10]["half_siding"] == [None, None]


def test_half_section_needs_four_points() -> None:
    with pytest.raises(ValueError):
        describe_half_section([0.0, 0.1], [0.0, -0.1])
    y = np.linspace(0.0, 1.0, 8)
    z = -0.5 + 0.5 * y
    desc = describe_half_section(y, z)
    assert desc.n_points == 8
