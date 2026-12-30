"""JSON CLI bridge for the Rhino workbench."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from loftwright.cli import dispatch, rabl_menu_payload, staged_proposal_from_dict
from loftwright.domain.hull import HullDefinition
from loftwright.domain.serialize import canonical_json, to_plain
from loftwright.fairing.rabl import RABL_MENU_ITEMS
from loftwright.pipeline import build_hull_revision
from loftwright.revisions import RevisionStore


def _run(args: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "loftwright", *args],
        check=False,
        capture_output=True,
        text=True,
        cwd=cwd,
    )


def _build_store(tmp_path: Path, revision_id: str = "base") -> RevisionStore:
    store = RevisionStore(tmp_path)
    build_hull_revision(
        store,
        HullDefinition.reference_39ft(),
        revision_id,
        "baseline",
        "danny",
        "cli fixture",
        created_at_utc="2026-12-28T05:00:00Z",
    )
    return store


def test_export_rabl_menu_matches_python_catalog():
    expected = [to_plain(item) for item in RABL_MENU_ITEMS]
    assert rabl_menu_payload() == expected
    result = _run(["export-rabl-menu"])
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload == expected
    assert [item["label"] for item in payload] == [
        "Diagonals plan",
        "Fairness report",
        "Contracted view 2x",
        "Batten test",
        "Conic projection sections",
        "Offset table",
        "Fairing pass suggestions",
    ]
    assert payload[2]["contracted"] is True
    assert result.stdout.strip() == canonical_json(expected)


def test_inspect_returns_verified_revision_bundle(tmp_path: Path):
    store = _build_store(tmp_path)
    revision = store.load("base")
    result = _run(["inspect", "--store", str(tmp_path), "--revision", "base"])
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["sha256_verified"] is True
    assert payload["content_sha256"] == revision.content_sha256
    assert payload["revision"]["revision_id"] == "base"
    assert payload["parameters"]["loa_m"] == pytest.approx(11.90)
    assert payload["hydrostatics"]["displacement_kg"] > 0.0
    assert payload["ratios"]["dl_ratio"] > 0.0
    assert payload["lcb"]["grid"] == "81x49"
    assert payload["lcb"]["built"] == pytest.approx(53.741448469552, abs=1e-6)
    assert payload["lcb"]["convergence_grid"] == "41x25"
    assert payload["fairness"]["max_abs_curvature_1_m"] >= 0.0
    assert payload["envelope"]["class_name"] == "offshore_cruiser"
    assert payload["hull_3dm"].endswith("geometry/hull.3dm")
    assert Path(payload["hull_3dm"]).is_file()


def test_inspect_rejects_missing_revision(tmp_path: Path):
    _build_store(tmp_path)
    result = _run(["inspect", "--store", str(tmp_path), "--revision", "missing"])
    assert result.returncode != 0
    payload = json.loads(result.stderr)
    assert payload["ok"] is False
    assert "missing" in payload["error"]


def test_inspect_rejects_tampered_revision(tmp_path: Path):
    store = _build_store(tmp_path)
    path = tmp_path / "base" / "revision.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["name"] = "tampered"
    path.write_text(json.dumps(raw), encoding="utf-8")
    result = _run(["inspect", "--store", str(tmp_path), "--revision", "base"])
    assert result.returncode != 0
    payload = json.loads(result.stderr)
    assert payload["ok"] is False
    assert payload["error"]


def test_propose_does_not_mutate_store_and_accept_commits(tmp_path: Path):
    store = _build_store(tmp_path)
    before = store.list_revisions()
    before_hash = store.load("base").content_sha256
    propose = _run(
        [
            "propose",
            "--store",
            str(tmp_path),
            "--revision",
            "base",
            "--overrides-json",
            json.dumps({"beam_m": 3.80}),
            "--reason",
            "narrow the midship belly slightly",
        ]
    )
    assert propose.returncode == 0, propose.stderr
    proposal = json.loads(propose.stdout)
    assert proposal["ok"] is True
    assert proposal["schema"] == "loftwright.staged_proposal.v1"
    assert proposal["after_parameters"]["beam_m"] == pytest.approx(3.80)
    assert proposal["before_parameters"]["beam_m"] == pytest.approx(3.90)
    assert store.list_revisions() == before
    assert store.load("base").content_sha256 == before_hash

    proposal_path = tmp_path / "proposal.json"
    proposal_path.write_text(json.dumps(proposal), encoding="utf-8")
    rebuilt = staged_proposal_from_dict(proposal)
    assert rebuilt.proposal_sha256 == proposal["proposal_sha256"]

    accept = _run(["accept", "--store", str(tmp_path), "--proposal-file", str(proposal_path)])
    assert accept.returncode == 0, accept.stderr
    accepted = json.loads(accept.stdout)
    assert accepted["ok"] is True
    assert accepted["parent_revision_id"] == "base"
    assert accepted["revision_id"] != "base"
    assert store.list_revisions() == ("base", accepted["revision_id"])
    child = store.load(accepted["revision_id"])
    assert child.hull.parameters.beam_m == pytest.approx(3.80)
    assert store.load("base").content_sha256 == before_hash


def test_propose_rejects_unknown_parameter(tmp_path: Path):
    _build_store(tmp_path)
    result = _run(
        [
            "propose",
            "--store",
            str(tmp_path),
            "--revision",
            "base",
            "--overrides-json",
            json.dumps({"not_a_parameter": 1.0}),
            "--reason",
            "invalid override",
        ]
    )
    assert result.returncode != 0
    payload = json.loads(result.stderr)
    assert payload["ok"] is False
    assert "unknown" in payload["error"]


def test_accept_rejects_tampered_proposal_hash(tmp_path: Path):
    store = _build_store(tmp_path)
    propose = _run(
        [
            "propose",
            "--store",
            str(tmp_path),
            "--revision",
            "base",
            "--overrides-json",
            json.dumps({"beam_m": 3.80}),
            "--reason",
            "narrow the midship belly slightly",
        ]
    )
    proposal = json.loads(propose.stdout)
    proposal["proposal_sha256"] = "0" * 64
    proposal_path = tmp_path / "tampered-proposal.json"
    proposal_path.write_text(json.dumps(proposal), encoding="utf-8")
    result = _run(["accept", "--store", str(tmp_path), "--proposal-file", str(proposal_path)])
    assert result.returncode != 0
    payload = json.loads(result.stderr)
    assert payload["ok"] is False
    assert "proposal_sha256" in payload["error"]
    assert store.list_revisions() == ("base",)


def test_accept_rejects_tampered_after_parameters(tmp_path: Path):
    store = _build_store(tmp_path)
    propose = _run(
        [
            "propose",
            "--store",
            str(tmp_path),
            "--revision",
            "base",
            "--overrides-json",
            json.dumps({"beam_m": 3.80}),
            "--reason",
            "narrow the midship belly slightly",
        ]
    )
    proposal = json.loads(propose.stdout)
    proposal["after_parameters"]["beam_m"] = 3.10
    proposal_path = tmp_path / "tampered-params.json"
    proposal_path.write_text(json.dumps(proposal), encoding="utf-8")
    result = _run(["accept", "--store", str(tmp_path), "--proposal-file", str(proposal_path)])
    assert result.returncode != 0
    payload = json.loads(result.stderr)
    assert payload["ok"] is False
    assert store.list_revisions() == ("base",)


def test_rabl_lines_exports_stations_waterlines_buttocks_and_diagonals(tmp_path: Path):
    _build_store(tmp_path)
    result = _run(["rabl-lines", "--store", str(tmp_path), "--revision", "base"])
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["contracted"] is False
    assert payload["x_scale"] == pytest.approx(1.0)
    assert payload["diagonal_names"] == ["D1", "D2", "D3", "D4"]
    assert len(payload["stations"]) == 22  # 11 LWL stations, port and starboard
    assert {curve["kind"] for curve in payload["stations"]} == {"station"}
    assert {curve["kind"] for curve in payload["waterlines"]} == {"waterline"}
    assert {curve["kind"] for curve in payload["buttocks"]} == {"buttock"}
    names = {curve["name"] for curve in payload["diagonals"]}
    assert names == {"D1", "D2", "D3", "D4"}
    port_station = next(curve for curve in payload["stations"] if curve["side"] == "port")
    starboard_station = next(curve for curve in payload["stations"] if curve["side"] == "starboard")
    assert port_station["points"][0][1] >= 0.0
    assert starboard_station["points"][0][1] <= 0.0
    assert Path(payload["hull_3dm"]).is_file()


def test_rabl_lines_contracted_halves_longitudinal_coordinates(tmp_path: Path):
    _build_store(tmp_path)
    full = json.loads(_run(["rabl-lines", "--store", str(tmp_path), "--revision", "base"]).stdout)
    contracted = json.loads(
        _run(["rabl-lines", "--store", str(tmp_path), "--revision", "base", "--contracted"]).stdout
    )
    assert contracted["contracted"] is True
    assert contracted["x_scale"] == pytest.approx(0.5)
    full_x = full["stations"][0]["points"][0][0]
    half_x = contracted["stations"][0]["points"][0][0]
    assert half_x == pytest.approx(full_x * 0.5)
    assert contracted["stations"][0]["points"][0][1] == pytest.approx(full["stations"][0]["points"][0][1])


def test_dispatch_export_rabl_menu_in_process():
    code, payload = dispatch(["export-rabl-menu"])
    assert code == 0
    assert json.loads(payload) == rabl_menu_payload()


def test_inspect_and_rabl_lines_reject_symlinked_hull_artifact(tmp_path: Path):
    _build_store(tmp_path)
    secret = tmp_path / "secret.txt"
    secret.write_text("outside-store", encoding="utf-8")
    artifact = tmp_path / "base" / "geometry" / "hull.3dm"
    artifact.unlink()
    artifact.symlink_to(secret)
    for command in ("inspect", "rabl-lines"):
        result = _run([command, "--store", str(tmp_path), "--revision", "base"])
        assert result.returncode != 0
        assert result.stdout == ""
        payload = json.loads(result.stderr)
        assert payload["ok"] is False
        assert "symlink" in payload["error"] or "regular file" in payload["error"]
        assert "secret.txt" not in payload["error"]


def test_inspect_and_rabl_lines_reject_symlinked_geometry_directory(tmp_path: Path):
    _build_store(tmp_path)
    outside = tmp_path / "outside-geometry"
    outside.mkdir()
    (outside / "hull.3dm").write_text("not-a-real-3dm", encoding="utf-8")
    geometry = tmp_path / "base" / "geometry"
    for child in geometry.iterdir():
        child.unlink()
    geometry.rmdir()
    geometry.symlink_to(outside)
    for command in ("inspect", "rabl-lines"):
        result = _run([command, "--store", str(tmp_path), "--revision", "base"])
        assert result.returncode != 0
        payload = json.loads(result.stderr)
        assert payload["ok"] is False
        assert "symlink" in payload["error"]


def test_missing_command_returns_json_error():
    result = _run([])
    assert result.returncode != 0
    assert result.stdout == ""
    assert "usage:" not in result.stderr
    payload = json.loads(result.stderr)
    assert payload["ok"] is False
    assert payload["error_type"] == "ArgumentError"
