"""STEP 0 plumbing: hashes, LCB parameter, lines stations, main offsets."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from loftwright.domain.family_lcb import (
    LCB_BAND_PCT,
    family_lcb_source,
    family_lcb_target,
)
from loftwright.domain.hull import HullParameters
from loftwright.domain.serialize import compute_sha256
from loftwright.hull.generator import generate_hull, station_abscissae
from loftwright.hull.lines_stations import lines_station_fractions
from loftwright.revisions import RevisionStore
from tests.helpers import reference_hull
from tests.test_review_blockers import _legacy_v1_payload, _write_legacy

MAIN_OFFSETS = Path(__file__).resolve().parent / "fixtures" / "main_5e980f4_offsets.json"


def test_legacy_revision_without_new_hull_fields_keeps_hash(tmp_path: Path):
    payload = _legacy_v1_payload(draft_m=2.20, revision_id="legacy-fields")
    params = payload["hull"]["parameters"]
    assert "section_family" not in params
    assert "transom_variant" not in params
    assert "lcb_pct_lwl" not in params
    assert "forefoot_radius_m" not in params
    _write_legacy(tmp_path, payload)
    store = RevisionStore(tmp_path)
    loaded = store.load("legacy-fields")
    assert loaded.content_sha256 == payload["content_sha256"]
    restored = loaded.hull.parameters.to_dict()
    assert "section_family" not in restored
    assert "transom_variant" not in restored
    assert "lcb_pct_lwl" not in restored
    assert "forefoot_radius_m" not in restored
    assert store.verify("legacy-fields") is True
    assert compute_sha256({k: v for k, v in payload.items() if k != "content_sha256"}) == payload[
        "content_sha256"
    ]


def test_lcb_is_a_banded_parameter_with_family_default():
    params = HullParameters.reference_39ft()
    assert LCB_BAND_PCT == (53.0, 55.5)
    assert params.lcb_pct_lwl == pytest.approx(family_lcb_target("modern_performance_cruiser"))
    assert params.lcb_pct_lwl == pytest.approx(53.47561151386415)
    assert "Sysser 46/47/48" in family_lcb_source("modern_performance_cruiser")
    HullParameters(lcb_pct_lwl=53.0)
    HullParameters(lcb_pct_lwl=55.5)
    with pytest.raises(ValueError, match="lcb_pct_lwl"):
        HullParameters(lcb_pct_lwl=52.9)
    with pytest.raises(ValueError, match="lcb_pct_lwl"):
        HullParameters(lcb_pct_lwl=55.6)


def test_lines_station_modes():
    assert lines_station_fractions() == tuple(i / 10.0 for i in range(11))
    assert lines_station_fractions("lwl21") == tuple(i / 20.0 for i in range(21))
    ends = lines_station_fractions("ends_half")
    assert ends[0] == 0.0 and ends[-1] == 1.0
    assert 0.05 in ends and 0.95 in ends
    assert len(ends) == 15
    with pytest.raises(ValueError, match="unknown lines station mode"):
        lines_station_fractions("loa21")


def test_main_hull_offsets_are_bit_identical():
    """Default hull stays on main 5e980f4. The experimental bow is opt-in."""
    golden = json.loads(MAIN_OFFSETS.read_text(encoding="utf-8"))
    params = HullParameters.reference_39ft()
    assert params.experimental_forefoot is False
    generated = generate_hull(
        params,
        n_stations=int(golden["n_stations"]),
        n_points_per_half_station=int(golden["n_points_per_half_station"]),
    )
    xs = station_abscissae(params, int(golden["n_stations"]))
    port = np.asarray(generated.station_grids["port"], dtype=np.float64)
    assert len(xs) == len(golden["station_x_m"])
    for i, row in enumerate(golden["port_yz_m"]):
        assert float(xs[i]) == float(golden["station_x_m"][i])
        got = port[i, :, 1:]
        expect = np.asarray(row, dtype=np.float64)
        np.testing.assert_allclose(got, expect, rtol=0.0, atol=1e-9)


def test_lcb_handle_does_not_reshape_the_family_loft():
    from dataclasses import replace
    from loftwright.domain.family_lcb import lcb_target_warning
    from loftwright.hull.generator import generate_hull
    from loftwright.hydrostatics.ratios import compute_yacht_ratios
    from loftwright.hydrostatics.solver import compute_hydrostatics

    base = HullParameters.reference_39ft()
    default = generate_hull(base, n_stations=41, n_points_per_half_station=25)
    default_grid = np.asarray(default.station_grids["port"], dtype=np.float64)
    for lcb in (53.0, base.lcb_pct_lwl, 54.3, 55.5):
        params = replace(base, lcb_pct_lwl=lcb)
        generated = generate_hull(params, n_stations=41, n_points_per_half_station=25)
        grid = np.asarray(generated.station_grids["port"], dtype=np.float64)
        np.testing.assert_allclose(grid, default_grid, rtol=0.0, atol=1e-9)
        hydro = compute_hydrostatics(generated.mesh)
        ratios = compute_yacht_ratios(params, hydro, generated.mesh)
        warning = lcb_target_warning(lcb, ratios.lcb_pct_lwl)
        if abs(ratios.lcb_pct_lwl - lcb) > 0.5:
            assert warning is not None
            assert warning["requested"] == lcb
            assert warning["used"] == pytest.approx(ratios.lcb_pct_lwl)
        else:
            assert warning is None


@pytest.mark.parametrize("lcb", (53.0, 53.47561151386415, 54.3, 55.5))
def test_lcb_requests_keep_the_default_fairness_gate(lcb):
    from dataclasses import replace
    from loftwright.fairing.baseline import compare_to_baseline, measure_hull_fairness

    baseline = json.loads(
        (Path(__file__).resolve().parents[1] / "data" / "fairness" / "baseline_main_5e980f4.json").read_text(
            encoding="utf-8"
        )
    )
    params = replace(HullParameters.reference_39ft(), lcb_pct_lwl=lcb)
    assert compare_to_baseline(measure_hull_fairness(params), baseline) == []


def test_forefoot_radius_is_a_bounded_parameter():
    params = HullParameters.reference_39ft()
    assert params.forefoot_radius_m == pytest.approx(0.18)
    assert params.stem_rake_deg == pytest.approx(6.0)
    assert params.forefoot_depth_m == pytest.approx(0.15)
    HullParameters(forefoot_depth_m=0.08)
    HullParameters(forefoot_depth_m=0.36)
    with pytest.raises(ValueError, match="forefoot_depth_m"):
        HullParameters(forefoot_depth_m=0.07)
    with pytest.raises(ValueError, match="forefoot_depth_m"):
        HullParameters(forefoot_depth_m=0.37)
    HullParameters(forefoot_radius_m=0.08)
    HullParameters(forefoot_radius_m=0.28)
    with pytest.raises(ValueError, match="forefoot_radius_m"):
        HullParameters(forefoot_radius_m=0.07)
    with pytest.raises(ValueError, match="forefoot_radius_m"):
        HullParameters(forefoot_radius_m=0.29)


def test_reference_hull_round_trip_keeps_new_fields():
    hull = reference_hull()
    restored = type(hull).from_dict(hull.to_dict())
    assert restored.parameters.section_family == "modern_performance_cruiser"
    assert restored.parameters.transom_variant == "family"
    assert restored.parameters.lcb_pct_lwl == pytest.approx(53.47561151386415)
