"""Staged-edit immutability and deterministic accept hashes."""

from __future__ import annotations

from pathlib import Path

import pytest

from loftwright.agent.tools import accept_staged_edit, inspect_revision, propose_staged_edit
from loftwright.domain.hull import HullDefinition
from loftwright.pipeline import build_hull_revision
from loftwright.revisions import RevisionStore


FAST = {"n_stations": 15, "n_points_per_half_station": 11}


def test_inspect_revision_returns_analysis_bundle(tmp_path: Path):
    store = RevisionStore(tmp_path)
    build_hull_revision(
        store,
        HullDefinition.reference_39ft(),
        "base",
        "baseline",
        "danny",
        "unit 3 inspect",
        created_at_utc="2026-12-28T05:00:00Z",
        **FAST,
    )
    inspection = inspect_revision(store, "base")
    assert inspection.revision.revision_id == "base"
    assert inspection.hydrostatics.displacement_kg > 0.0
    assert inspection.ratios.dl_ratio > 0.0
    assert inspection.fairness.max_abs_curvature_1_m >= 0.0
    assert inspection.envelope.class_name == "offshore_cruiser"


def test_propose_does_not_mutate_store_and_accept_creates_child(tmp_path: Path):
    store = RevisionStore(tmp_path)
    base = build_hull_revision(
        store,
        HullDefinition.reference_39ft(),
        "base",
        "baseline",
        "danny",
        "unit 3 staged edit",
        created_at_utc="2026-12-28T05:00:00Z",
        **FAST,
    )
    before_ids = store.list_revisions()
    before_hash = store.load("base").content_sha256
    proposal = propose_staged_edit(
        store,
        "base",
        {"beam_m": 3.80},
        "narrow the midship belly slightly",
    )
    assert store.list_revisions() == before_ids
    assert store.load("base").content_sha256 == before_hash
    assert proposal.after_parameters.beam_m == pytest.approx(3.80)
    assert proposal.before_parameters.beam_m == pytest.approx(base.hull.parameters.beam_m)
    assert proposal.after_hydrostatics.displacement_kg != proposal.before_hydrostatics.displacement_kg

    accepted = accept_staged_edit(
        store,
        proposal,
        revision_id="child",
        created_at_utc="2026-12-28T05:10:00Z",
    )
    assert accepted.parent_revision_id == "base"
    assert accepted.revision_id == "child"
    assert store.list_revisions() == ("base", "child")
    assert store.get_lineage("child")[1].revision_id == "base"
    assert store.load("base").content_sha256 == before_hash

    store_b = RevisionStore(tmp_path / "replay")
    build_hull_revision(
        store_b,
        HullDefinition.reference_39ft(),
        "base",
        "baseline",
        "danny",
        "unit 3 staged edit",
        created_at_utc="2026-12-28T05:00:00Z",
        **FAST,
    )
    proposal_b = propose_staged_edit(
        store_b,
        "base",
        {"beam_m": 3.80},
        "narrow the midship belly slightly",
    )
    accepted_b = accept_staged_edit(
        store_b,
        proposal_b,
        revision_id="child",
        created_at_utc="2026-12-28T05:10:00Z",
    )
    assert proposal_b.proposal_sha256 == proposal.proposal_sha256
    assert accepted_b.content_sha256 == accepted.content_sha256
