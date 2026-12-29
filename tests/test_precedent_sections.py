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
)
from loftwright.precedent_sections.analysis import current_hull_stations, family_envelope, family_groups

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


def test_half_section_needs_four_points() -> None:
    with pytest.raises(ValueError):
        describe_half_section([0.0, 0.1], [0.0, -0.1])
    y = np.linspace(0.0, 1.0, 8)
    z = -0.5 + 0.5 * y
    desc = describe_half_section(y, z)
    assert desc.n_points == 8
