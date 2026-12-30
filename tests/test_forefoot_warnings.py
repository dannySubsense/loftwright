"""Bow handles must not be changed without a structured warning."""

from __future__ import annotations

from dataclasses import replace
import json
import warnings

import pytest

from loftwright.domain.hull import HullDefinition, HullParameters
from loftwright.hull.forefoot import (
    BowHandleWarning,
    _EMITTED_WARNINGS,
    _solve_bow_profile,
    bow_profile,
)
from loftwright.pipeline import build_hull_revision
from loftwright.revisions import RevisionStore


def _fresh(params: HullParameters):
    _solve_bow_profile.cache_clear()
    _EMITTED_WARNINGS.clear()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", BowHandleWarning)
        bow = bow_profile(params)
    return bow, caught


def test_default_bow_handles_stay_as_requested():
    params = replace(HullParameters.reference_39ft(), experimental_forefoot=True)
    bow, caught = _fresh(params)
    assert bow.x_head == pytest.approx(params.loa_m, abs=0.005)
    assert bow.requested_radius_m == bow.radius_m == 0.18
    assert bow.requested_rake_deg == bow.rake_deg == 6.0
    # The 6 deg stem reaches LOA 11.90 m only if the DWL crossing moves
    # forward. That stem cannot keep the 0.15 m depth, and the solver says so.
    assert bow.requested_depth_m == 0.15
    assert bow.depth_m != bow.requested_depth_m
    assert len(bow.warnings) == 1
    assert bow.warnings[0].parameter == "forefoot_depth_m"
    assert len(caught) == 1


def test_unmet_forefoot_depth_warns_and_keeps_both_values():
    params = replace(
        HullParameters.reference_39ft(),
        experimental_forefoot=True,
        forefoot_depth_m=0.20,
    )
    bow, caught = _fresh(params)
    assert bow.requested_depth_m == 0.20
    assert bow.depth_m < bow.requested_depth_m
    assert bow.depth_m != bow.requested_depth_m
    assert len(bow.warnings) == 1
    notice = bow.warnings[0]
    assert notice.parameter == "forefoot_depth_m"
    assert notice.requested == 0.20
    assert notice.used == bow.depth_m
    assert notice.reason == "no rocker heading"
    assert bow.x_head == pytest.approx(11.90, abs=0.005)
    assert len(caught) == 1
    warning = caught[0].message
    assert isinstance(warning, BowHandleWarning)
    assert warning.parameter == "forefoot_depth_m"
    assert warning.requested == 0.20
    assert warning.used == bow.depth_m
    assert warning.reason == "no rocker heading"


def test_rake_and_radius_are_not_silently_replaced():
    params = replace(
        HullParameters.reference_39ft(),
        experimental_forefoot=True,
        stem_rake_deg=4.0,
        forefoot_radius_m=0.22,
    )
    bow, caught = _fresh(params)
    assert bow.requested_rake_deg == bow.rake_deg == 4.0
    assert bow.requested_radius_m == bow.radius_m == 0.22
    assert bow.x_head == pytest.approx(11.90, abs=0.005)
    assert all(notice.parameter != "stem_rake_deg" for notice in bow.warnings)
    assert all(notice.parameter != "forefoot_radius_m" for notice in bow.warnings)
    with pytest.raises(ValueError, match="stem_rake_deg"):
        HullParameters(stem_rake_deg=16.0)
    with pytest.raises(ValueError, match="forefoot_radius_m"):
        HullParameters(forefoot_radius_m=0.29)


def test_inspect_reports_the_depth_warning(tmp_path):
    import subprocess
    import sys

    store = RevisionStore(tmp_path)
    params = replace(
        HullParameters.reference_39ft(),
        experimental_forefoot=True,
        forefoot_depth_m=0.20,
    )
    build_hull_revision(
        store,
        HullDefinition(
            hull_id="offshore-cruiser-39ft",
            name="depth warning",
            vessel_type="offshore_performance_cruiser_monohull",
            parameters=params,
        ),
        "deep",
        "depth warning",
        "danny",
        "requested depth the solver cannot meet",
        created_at_utc="2026-12-30T10:00:00Z",
    )
    result = subprocess.run(
        [sys.executable, "-m", "loftwright", "inspect", "--store", str(tmp_path), "--revision", "deep"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["parameters"]["forefoot_depth_m"] == 0.20
    assert len(payload["warnings"]) == 1
    warning = payload["warnings"][0]
    assert warning["parameter"] == "forefoot_depth_m"
    assert warning["requested"] == 0.20
    assert warning["used"] < warning["requested"]
    assert warning["reason"] == "no rocker heading"
