"""Stage 0 precedents dataset, loader, parametric study, and CLI."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import math
import subprocess
import sys

import pytest

from loftwright.precedents import (
    MetricSummary,
    ParametricStudyFilter,
    PrecedentVessel,
    PrecedentsError,
    compare_candidate,
    default_dataset_path,
    default_schema_path,
    linear_percentile,
    load_precedents,
    load_schema,
    run_parametric_study,
    summarize_metric,
    validate_dataset,
    vessel_metrics,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = REPO_ROOT / "data" / "precedents" / "seed_vessels.json"
SCHEMA_PATH = REPO_ROOT / "data" / "precedents" / "schema.json"
DATASET_SHA256 = "73ac5a7f6516e90c7e7aacce85ac65f59e20ceebb0845eddda2ab66f9d3b6d28"
SCHEMA_SHA256 = "c02018ce60f1efc30d4d8328a5922ad7c3591a375fdf1984ebb013f6e2db99b0"


def _sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _load_raw() -> tuple[dict, dict]:
    data = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return data, schema


def _run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "loftwright", *args],
        check=False,
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
    )


def _write_dataset(path: Path, data: dict) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_seed_dataset_sha256_and_class_counts():
    assert _sha256(DATASET_PATH) == DATASET_SHA256
    assert _sha256(SCHEMA_PATH) == SCHEMA_SHA256
    data, schema = _load_raw()
    errors = validate_dataset(data, schema)
    assert errors == []
    vessels = data["vessels"]
    assert len(vessels) == 48
    counts = {}
    for vessel in vessels:
        counts[vessel["category"]] = counts.get(vessel["category"], 0) + 1
    assert counts == {
        "racing_sail": 12,
        "racer_cruiser": 12,
        "cruising_sail": 12,
        "powerboat": 12,
    }
    regimes = {}
    for vessel in vessels:
        if vessel["category"] == "powerboat":
            regime = vessel["power"]["hull_regime"]
            regimes[regime] = regimes.get(regime, 0) + 1
    assert set(regimes) == {"displacement", "semi_displacement", "planing"}
    assert sum(regimes.values()) == 12


def test_default_paths_resolve_from_checkout_and_loader():
    assert default_dataset_path() == DATASET_PATH
    assert default_schema_path() == SCHEMA_PATH
    vessels = load_precedents()
    assert len(vessels) == 48
    assert vessels[0].vessel_id == "j-70"
    assert vessels[0].vessel_class == "racing_sail"
    assert vessels[0].to_dict()["id"] == "j-70"
    schema = load_schema()
    assert schema["properties"]["schema_version"]["const"] == "1.0"


def test_duplicate_vessel_id_is_rejected():
    data, schema = _load_raw()
    data["vessels"][1]["id"] = data["vessels"][0]["id"]
    errors = validate_dataset(data, schema)
    assert any("duplicate vessel_id" in item for item in errors)


def test_lwl_greater_than_loa_is_rejected():
    data, schema = _load_raw()
    vessel = data["vessels"][0]
    vessel["dimensions"]["lwl_m"] = vessel["dimensions"]["loa_m"] + 1.0
    errors = validate_dataset(data, schema)
    assert any("lwl_m" in item and "loa_m" in item for item in errors)


def test_negative_and_nan_dimensions_are_rejected():
    data, schema = _load_raw()
    negative = deepcopy(data)
    negative["vessels"][0]["dimensions"]["loa_m"] = -3.0
    errors = validate_dataset(negative, schema)
    assert any("loa_m" in item or "non-positive" in item or "exclusiveMinimum" in item for item in errors)

    nan_data = deepcopy(data)
    nan_data["vessels"][0]["dimensions"]["beam_m"] = math.nan
    errors = validate_dataset(nan_data, schema)
    assert any("beam_m" in item or "non-finite" in item or "NaN" in item for item in errors)


def test_missing_provenance_url_is_rejected():
    data, schema = _load_raw()
    data["vessels"][0]["provenance"]["source_url"] = ""
    errors = validate_dataset(data, schema)
    assert any("source_url" in item for item in errors)


def test_unknown_class_is_rejected():
    data, schema = _load_raw()
    data["vessels"][0]["category"] = "hydrofoil"
    errors = validate_dataset(data, schema)
    assert any("hydrofoil" in item or "category" in item or "unknown class" in item for item in errors)


def test_load_rejects_symlinked_and_directory_dataset_paths(tmp_path: Path):
    real = tmp_path / "seed.json"
    real.write_bytes(DATASET_PATH.read_bytes())
    linked = tmp_path / "linked.json"
    linked.symlink_to(real)
    with pytest.raises(PrecedentsError, match="symlink"):
        load_precedents(linked)
    directory = tmp_path / "dataset-dir"
    directory.mkdir()
    with pytest.raises(PrecedentsError, match="directory"):
        load_precedents(directory)


def test_parametric_study_filters_class_loa_hull_type_designer_and_query():
    vessels = load_precedents()
    racing = run_parametric_study(vessels, ParametricStudyFilter(vessel_class="racing_sail"))
    assert racing.count == 12
    assert {item.vessel_class for item in racing.vessels} == {"racing_sail"}

    window = run_parametric_study(
        vessels,
        ParametricStudyFilter(loa_min_m=6.0, loa_max_m=8.0),
    )
    assert window.count >= 1
    for item in window.vessels:
        loa = item.dimensions["loa_m"]
        assert loa is not None
        assert 6.0 <= loa <= 8.0
    assert all(item.dimensions["loa_m"] is not None for item in window.vessels)

    planing = run_parametric_study(
        vessels,
        ParametricStudyFilter(vessel_class="powerboat", powerboat_hull_type="planing"),
    )
    assert planing.count == 6
    assert {item.powerboat_hull_type for item in planing.vessels} == {"planing"}

    designed = run_parametric_study(vessels, ParametricStudyFilter(designer="Farr"))
    assert designed.count >= 1
    assert all(item.designer is not None and "farr" in item.designer.casefold() for item in designed.vessels)

    queried = run_parametric_study(vessels, ParametricStudyFilter(query="J/70"))
    assert queried.count == 1
    assert queried.vessels[0].vessel_id == "j-70"


def test_unknown_class_filter_raises():
    vessels = load_precedents()
    with pytest.raises(PrecedentsError, match="unknown vessel class"):
        run_parametric_study(vessels, ParametricStudyFilter(vessel_class="hydrofoil"))


def test_exact_quantile_math_and_missing_metric_exclusion():
    values = [1.0, 2.0, 3.0, 4.0]
    summary = summarize_metric(values)
    assert summary.count == 4
    assert summary.min == pytest.approx(1.0)
    assert summary.p25 == pytest.approx(1.75)
    assert summary.median == pytest.approx(2.5)
    assert summary.p75 == pytest.approx(3.25)
    assert summary.max == pytest.approx(4.0)
    assert summary.mean == pytest.approx(2.5)
    assert linear_percentile(values, 25.0) == pytest.approx(1.75)

    vessels = load_precedents()
    racing = run_parametric_study(vessels, ParametricStudyFilter(vessel_class="racing_sail"))
    loa_values = [
        item.dimensions["loa_m"]
        for item in racing.vessels
        if item.dimensions["loa_m"] is not None
    ]
    assert racing.summary["loa_m"].count == len(loa_values)
    assert racing.summary["loa_m"].count < racing.count  # Farr 40 has null LOA
    expected = summarize_metric(loa_values)
    assert racing.summary["loa_m"].median == pytest.approx(expected.median)
    assert racing.summary["loa_m"].p25 == pytest.approx(expected.p25)
    assert racing.summary["loa_m"].mean == pytest.approx(expected.mean)

    # Missing sail area must not be zero-filled into the summary.
    sail_count = sum(1 for item in racing.vessels if item.sail and item.sail.get("sail_area_m2") is not None)
    assert racing.summary["sail_area_m2"].count == sail_count
    powerboats = run_parametric_study(vessels, ParametricStudyFilter(vessel_class="powerboat"))
    assert "sail_area_m2" not in powerboats.summary
    assert "dl_ratio" in powerboats.summary


def test_compare_candidate_boundary_classifications():
    summary = MetricSummary(
        count=5,
        min=10.0,
        p25=20.0,
        median=30.0,
        p75=40.0,
        max=50.0,
        mean=30.0,
    )
    vessels = (
        PrecedentVessel.from_record(
            {
                "id": f"peer-{index}",
                "name": f"Peer {index}",
                "designer": None,
                "builder": "Yard",
                "year_introduced": 2000,
                "category": "racing_sail",
                "subcategory": "one_design",
                "hull_material": None,
                "dimensions": {
                    "loa_m": 10.0 + index,
                    "lwl_m": 9.0,
                    "beam_m": 3.0,
                    "bwl_m": None,
                    "draft_m": 1.5,
                    "canoe_body_draft_m": None,
                    "freeboard_mid_m": None,
                },
                "mass": {
                    "displacement_kg": 1000.0,
                    "displacement_basis": "builder_stated",
                    "ballast_kg": 400.0,
                },
                "coefficients": None,
                "sail": {
                    "sail_area_m2": 40.0,
                    "sail_area_basis": "builder_stated",
                    "i_m": None,
                    "j_m": None,
                    "p_m": None,
                    "e_m": None,
                    "keel_type": None,
                    "rudder_type": None,
                },
                "power": None,
                "provenance": {
                    "source_url": "https://example.com/peer",
                    "source_name": "example",
                    "source_type": "builder_spec",
                    "retrieved_date": "2026-12-28",
                    "confidence": "high",
                    "notes": None,
                },
                "extensions": {},
            }
        )
        for index in range(5)
    )
    study = run_parametric_study(tuple(vessels), ParametricStudyFilter())
    # Overwrite loa summary with the controlled boundaries.
    object.__setattr__(study, "summary", {**study.summary, "loa_m": summary})

    cases = {
        9.0: "below_min",
        10.0: "below_p25",
        19.9: "below_p25",
        20.0: "in_iqr",
        30.0: "in_iqr",
        40.0: "in_iqr",
        40.1: "above_p75",
        50.0: "above_p75",
        50.1: "above_max",
    }
    for value, status in cases.items():
        compared = compare_candidate(study, {"loa_m": value})
        assert compared["loa_m"].status == status

    small = MetricSummary(count=2, min=1.0, p25=1.0, median=1.5, p75=2.0, max=2.0, mean=1.5)
    object.__setattr__(study, "summary", {"loa_m": small})
    compared = compare_candidate(study, {"loa_m": 1.5})
    assert compared["loa_m"].status == "insufficient_data"


def test_vessel_metrics_omit_null_fields():
    vessels = load_precedents()
    farr = next(item for item in vessels if item.vessel_id == "farr-40")
    metrics = vessel_metrics(farr)
    assert "loa_m" not in metrics
    assert "lwl_m" in metrics
    assert "dl_ratio" in metrics


def test_cli_precedents_success_and_summary_only():
    result = _run(["precedents", "--class", "racing_sail", "--loa-min", "6", "--loa-max", "8"])
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "precedents"
    assert payload["count"] == len(payload["vessels"])
    assert payload["count"] >= 1
    assert "loa_m" in payload["summary"]
    assert payload["summary"]["loa_m"]["count"] >= 1
    assert result.stdout.strip() == json.dumps(payload, sort_keys=True, separators=(",", ":"))

    summary_only = _run(["precedents", "--class", "powerboat", "--hull-type", "planing", "--summary-only"])
    assert summary_only.returncode == 0, summary_only.stderr
    summary_payload = json.loads(summary_only.stdout)
    assert summary_payload["ok"] is True
    assert summary_payload["count"] == 6
    assert summary_payload["vessels"] == []
    assert "cruise_speed_kts" in summary_payload["summary"]


def test_cli_precedents_rejects_invalid_class_and_path(tmp_path: Path):
    bad_class = _run(["precedents", "--class", "hydrofoil"])
    assert bad_class.returncode == 1
    assert bad_class.stdout == ""
    payload = json.loads(bad_class.stderr)
    assert payload["ok"] is False
    assert "unknown vessel class" in payload["error"]

    missing = _run(["precedents", "--dataset", str(tmp_path / "missing.json")])
    assert missing.returncode == 1
    assert missing.stdout == ""
    missing_payload = json.loads(missing.stderr)
    assert missing_payload["ok"] is False
    assert missing_payload["error"]

    real = tmp_path / "seed.json"
    real.write_bytes(DATASET_PATH.read_bytes())
    linked = tmp_path / "linked.json"
    linked.symlink_to(real)
    linked_result = _run(["precedents", "--dataset", str(linked)])
    assert linked_result.returncode == 1
    linked_payload = json.loads(linked_result.stderr)
    assert linked_payload["ok"] is False
    assert "symlink" in linked_payload["error"]


def test_cli_precedents_custom_dataset(tmp_path: Path):
    custom = tmp_path / "custom.json"
    custom.write_bytes(DATASET_PATH.read_bytes())
    result = _run(["precedents", "--dataset", str(custom), "--query", "eastbay"])
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["count"] == 1
    assert payload["vessels"][0]["id"] == "eastbay-44"
