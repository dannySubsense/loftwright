"""Stage 0 Parametric Study precedents: dataset, loader, study, and CLI."""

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
    ParametricStudyFilter,
    PrecedentDatasetError,
    compare_candidate,
    default_dataset_path,
    default_schema_path,
    load_precedents,
    run_parametric_study,
    summarize_values,
    validate_dataset,
)
from loftwright.precedents.loader import vessel_from_record


REPO_ROOT = Path(__file__).resolve().parents[1]
SEED_SHA256 = "73ac5a7f6516e90c7e7aacce85ac65f59e20ceebb0845eddda2ab66f9d3b6d28"
SCHEMA_SHA256 = "c02018ce60f1efc30d4d8328a5922ad7c3591a375fdf1984ebb013f6e2db99b0"


def _sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _load_raw() -> tuple[dict, dict]:
    data = json.loads(default_dataset_path().read_text(encoding="utf-8"))
    schema = json.loads(default_schema_path().read_text(encoding="utf-8"))
    return data, schema


def _run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "loftwright", *args],
        check=False,
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
    )


def test_seed_dataset_sha256_and_class_counts():
    dataset = default_dataset_path()
    schema = default_schema_path()
    assert dataset == REPO_ROOT / "data" / "precedents" / "seed_vessels.json"
    assert schema == REPO_ROOT / "data" / "precedents" / "schema.json"
    assert _sha256(dataset) == SEED_SHA256
    assert _sha256(schema) == SCHEMA_SHA256
    data, schema_obj = _load_raw()
    errors = validate_dataset(data, schema_obj)
    assert errors == []
    vessels = load_precedents()
    assert len(vessels) == 48
    counts = {name: 0 for name in ("racing_sail", "racer_cruiser", "cruising_sail", "powerboat")}
    for vessel in vessels:
        counts[vessel.vessel_class] += 1
        assert vessel.provenance["source_url"].startswith("http")
    assert counts == {
        "racing_sail": 12,
        "racer_cruiser": 12,
        "cruising_sail": 12,
        "powerboat": 12,
    }
    regimes = {vessel.powerboat_hull_type for vessel in vessels if vessel.vessel_class == "powerboat"}
    assert regimes == {"displacement", "semi_displacement", "planing"}


def test_validate_rejects_duplicate_id_lwl_over_loa_nan_missing_url_and_unknown_class():
    data, schema = _load_raw()

    duplicate = deepcopy(data)
    duplicate["vessels"][1]["id"] = duplicate["vessels"][0]["id"]
    errors = validate_dataset(duplicate, schema)
    assert any("duplicate id" in item for item in errors)

    swapped = deepcopy(data)
    swapped["vessels"][0]["dimensions"]["lwl_m"] = swapped["vessels"][0]["dimensions"]["loa_m"] + 1.0
    errors = validate_dataset(swapped, schema)
    assert any("lwl_m" in item and "loa_m" in item for item in errors)

    negative = deepcopy(data)
    negative["vessels"][0]["dimensions"]["beam_m"] = -1.0
    errors = validate_dataset(negative, schema)
    assert any("beam_m" in item for item in errors)

    nan_dim = deepcopy(data)
    nan_dim["vessels"][0]["dimensions"]["draft_m"] = math.nan
    errors = validate_dataset(nan_dim, schema)
    assert any("draft_m" in item or "non-finite" in item for item in errors)

    missing_url = deepcopy(data)
    missing_url["vessels"][0]["provenance"]["source_url"] = ""
    errors = validate_dataset(missing_url, schema)
    assert any("source_url" in item for item in errors)

    unknown = deepcopy(data)
    unknown["vessels"][0]["category"] = "hydrofoil"
    errors = validate_dataset(unknown, schema)
    assert any("unknown class" in item or "hydrofoil" in item for item in errors)


def test_load_precedents_rejects_invalid_custom_paths(tmp_path: Path):
    directory = tmp_path / "dataset-dir"
    directory.mkdir()
    with pytest.raises(PrecedentDatasetError, match="directory"):
        load_precedents(directory)

    missing = tmp_path / "missing.json"
    with pytest.raises(PrecedentDatasetError, match="not found"):
        load_precedents(missing)

    real = tmp_path / "real.json"
    real.write_text(default_dataset_path().read_text(encoding="utf-8"), encoding="utf-8")
    linked = tmp_path / "linked.json"
    linked.symlink_to(real)
    with pytest.raises(PrecedentDatasetError, match="symlink"):
        load_precedents(linked)

    nested = tmp_path / "nested"
    nested.mkdir()
    hop = tmp_path / "hop"
    hop.symlink_to(nested)
    target = nested / "seed.json"
    target.write_text(default_dataset_path().read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(PrecedentDatasetError, match="symlink"):
        load_precedents(hop / "seed.json")


def test_parametric_study_filters_class_loa_hull_type_designer_and_query():
    vessels = load_precedents()
    racing = run_parametric_study(vessels, ParametricStudyFilter(vessel_class="racing_sail"))
    assert racing.count == 12
    assert all(vessel.vessel_class == "racing_sail" for vessel in racing.vessels)

    window = run_parametric_study(
        vessels,
        ParametricStudyFilter(vessel_class="cruising_sail", loa_min_m=10.0, loa_max_m=14.0),
    )
    assert window.count >= 1
    for vessel in window.vessels:
        assert vessel.loa_m is not None
        assert 10.0 <= vessel.loa_m <= 14.0

    planing = run_parametric_study(
        vessels,
        ParametricStudyFilter(vessel_class="powerboat", powerboat_hull_type="planing"),
    )
    assert planing.count == 6
    assert all(vessel.powerboat_hull_type == "planing" for vessel in planing.vessels)

    farr = run_parametric_study(vessels, ParametricStudyFilter(designer="Farr"))
    assert farr.count >= 1
    assert all(vessel.designer is not None and "farr" in vessel.designer.casefold() for vessel in farr.vessels)

    query = run_parametric_study(vessels, ParametricStudyFilter(query="nordhavn"))
    assert query.count == 3
    assert {vessel.vessel_id for vessel in query.vessels} == {
        "nordhavn-41",
        "nordhavn-47",
        "nordhavn-60",
    }


def test_quantile_math_and_missing_metric_exclusion():
    summary = summarize_values([1.0, 2.0, 3.0, 4.0])
    assert summary.count == 4
    assert summary.min == pytest.approx(1.0)
    assert summary.p25 == pytest.approx(1.75)
    assert summary.median == pytest.approx(2.5)
    assert summary.p75 == pytest.approx(3.25)
    assert summary.max == pytest.approx(4.0)
    assert summary.mean == pytest.approx(2.5)

    data, _schema = _load_raw()
    base = data["vessels"][0]
    peers = []
    for index, loa in enumerate((8.0, 10.0, 12.0, 14.0)):
        record = deepcopy(base)
        record["id"] = f"peer-{index}"
        record["dimensions"]["loa_m"] = loa
        record["dimensions"]["lwl_m"] = loa - 0.5
        record["dimensions"]["bwl_m"] = None if index == 0 else 3.0
        peers.append(vessel_from_record(record))
    study = run_parametric_study(peers, ParametricStudyFilter())
    assert study.summary["loa_m"].count == 4
    assert study.summary["loa_m"].p25 == pytest.approx(9.5)
    assert study.summary["loa_m"].median == pytest.approx(11.0)
    assert study.summary["loa_m"].p75 == pytest.approx(12.5)
    assert study.summary["bwl_m"].count == 3
    assert "bwl_m" in study.summary


def test_compare_candidate_boundary_classifications():
    data, _schema = _load_raw()
    base = data["vessels"][0]
    peers = []
    for index, loa in enumerate((1.0, 2.0, 3.0, 4.0)):
        record = deepcopy(base)
        record["id"] = f"bound-{index}"
        record["dimensions"]["loa_m"] = loa
        record["dimensions"]["lwl_m"] = loa
        record["dimensions"]["beam_m"] = 0.4
        peers.append(vessel_from_record(record))
    study = run_parametric_study(peers, ParametricStudyFilter())
    classified = {
        item.value: item.classification
        for item in compare_candidate(
            study,
            {
                "loa_m": 0.5,
            },
        )
    }
    assert classified[0.5] == "below_min"
    mapping = {
        1.0: "below_p25",
        1.75: "in_iqr",
        2.5: "in_iqr",
        3.25: "in_iqr",
        3.5: "above_p75",
        4.0: "above_p75",
        4.5: "above_max",
    }
    for value, expected in mapping.items():
        result = compare_candidate(study, {"loa_m": value})[0]
        assert result.classification == expected, (value, result.classification)

    small = run_parametric_study(peers[:2], ParametricStudyFilter())
    assert compare_candidate(small, {"loa_m": 1.5})[0].classification == "insufficient_data"
    missing = compare_candidate(study, {"loa_m": None})[0]
    assert missing.classification == "insufficient_data"


def test_cli_precedents_success_and_json_errors():
    result = _run(["precedents", "--class", "racing_sail", "--summary-only"])
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "precedents"
    assert payload["count"] == 12
    assert payload["vessels"] == []
    assert payload["summary"]["loa_m"]["count"] >= 1
    assert "\n" not in result.stdout.strip()

    included = _run(["precedents", "--class", "powerboat", "--hull-type", "planing", "--query", "sabre"])
    assert included.returncode == 0, included.stderr
    body = json.loads(included.stdout)
    assert body["count"] == 3
    assert len(body["vessels"]) == 3

    bad_class = _run(["precedents", "--class", "hydrofoil"])
    assert bad_class.returncode != 0
    assert bad_class.stdout == ""
    error = json.loads(bad_class.stderr)
    assert error["ok"] is False
    assert "hydrofoil" in error["error"] or "unknown" in error["error"]

    bad_path = _run(["precedents", "--dataset", str(REPO_ROOT / "data" / "precedents" / "missing.json")])
    assert bad_path.returncode != 0
    assert bad_path.stdout == ""
    path_error = json.loads(bad_path.stderr)
    assert path_error["ok"] is False
    assert path_error["error"]


def test_unknown_class_filter_raises():
    vessels = load_precedents()
    with pytest.raises(ValueError, match="unknown vessel class"):
        run_parametric_study(vessels, ParametricStudyFilter(vessel_class="hydrofoil"))
