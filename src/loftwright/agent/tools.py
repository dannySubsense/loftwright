"""Narrow, auditable tools for the three-layer agentic fairing loop.

``inspect_revision`` is read-only. ``propose_staged_edit`` builds a candidate
in memory and never writes the revision store. ``accept_staged_edit`` is the
only tool that commits, and it always creates a new immutable revision whose
``parent_revision_id`` is the inspected base.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from loftwright.domain.hull import HullDefinition, HullParameters
from loftwright.domain.hydrostatics import FairnessDiagnostics, HydrostaticState
from loftwright.domain.revision import DesignRevision
from loftwright.domain.serialize import compute_sha256
from loftwright.envelopes.classes import EnvelopeComparison, compare_to_envelope
from loftwright.fairing.diagnostics import FairnessReport, compute_fairness_report
from loftwright.fairing.rabl import default_diagonals, stations_from_generated
from loftwright.hull.generator import (
    DEFAULT_N_POINTS_PER_HALF_STATION,
    DEFAULT_N_STATIONS,
    generate_hull,
)
from loftwright.hydrostatics.ratios import YachtRatios, compute_yacht_ratios
from loftwright.hydrostatics.solver import compute_hydrostatics
from loftwright.pipeline import build_hull_revision
from loftwright.revisions import RevisionStore


_DEFAULT_CLASS = "offshore_cruiser"


@dataclass(frozen=True)
class RevisionInspection:
    """Read-only snapshot of one stored revision plus derived analysis."""

    revision: DesignRevision
    parameters: HullParameters
    hydrostatics: HydrostaticState
    ratios: YachtRatios
    fairness: FairnessDiagnostics
    fairness_report: FairnessReport
    envelope: EnvelopeComparison


@dataclass(frozen=True)
class StagedProposal:
    """In-memory candidate that has not been written to the store."""

    proposal_id: str
    base_revision_id: str
    rationale: str
    param_overrides: dict[str, object]
    before_parameters: HullParameters
    after_parameters: HullParameters
    before_hydrostatics: HydrostaticState
    after_hydrostatics: HydrostaticState
    before_ratios: YachtRatios
    after_ratios: YachtRatios
    before_fairness: FairnessDiagnostics
    after_fairness: FairnessDiagnostics
    before_envelope: EnvelopeComparison
    after_envelope: EnvelopeComparison
    proposal_sha256: str
    base_content_sha256: str


def _analyse(parameters: HullParameters, class_name: str) -> tuple[
    HydrostaticState, YachtRatios, FairnessReport, EnvelopeComparison
]:
    generated = generate_hull(
        parameters,
        n_stations=DEFAULT_N_STATIONS,
        n_points_per_half_station=DEFAULT_N_POINTS_PER_HALF_STATION,
    )
    hydro = compute_hydrostatics(generated.mesh)
    ratios = compute_yacht_ratios(parameters, hydro, generated.mesh)
    stations = stations_from_generated(generated)
    fairness = compute_fairness_report(
        stations,
        default_diagonals(),
        sectional_area_x_m=ratios.sectional_area_x_m,
        sectional_area_m2=ratios.sectional_area_m2,
    )
    envelope = compare_to_envelope(hydro, ratios, class_name)
    return hydro, ratios, fairness, envelope


def inspect_revision(
    store: RevisionStore,
    revision_id: str,
    *,
    class_name: str = _DEFAULT_CLASS,
) -> RevisionInspection:
    """Return parameters, hydrostatics, ratios, fairness, and envelope status."""
    if not isinstance(store, RevisionStore):
        raise TypeError("store must be a RevisionStore")
    revision = store.load(revision_id)
    parameters = revision.hull.parameters
    hydro, ratios, fairness, envelope = _analyse(parameters, class_name)
    return RevisionInspection(
        revision=revision,
        parameters=parameters,
        hydrostatics=hydro,
        ratios=ratios,
        fairness=fairness.diagnostics,
        fairness_report=fairness,
        envelope=envelope,
    )


def _apply_overrides(base: HullParameters, overrides: Mapping[str, object]) -> HullParameters:
    payload = base.to_dict()
    unknown = sorted(set(overrides) - set(payload) - {"canoe_body_draft_m"})
    if unknown:
        raise ValueError(f"unknown HullParameters overrides: {unknown}.")
    payload.update(dict(overrides))
    if "canoe_body_draft_m" not in payload and base.canoe_body_draft_m is not None:
        payload["canoe_body_draft_m"] = base.canoe_body_draft_m
    return HullParameters.from_dict(payload)


def propose_staged_edit(
    store: RevisionStore,
    base_revision_id: str,
    param_overrides: Mapping[str, object],
    rationale: str,
    *,
    class_name: str = _DEFAULT_CLASS,
) -> StagedProposal:
    """Build a staged candidate without mutating ``base_revision_id`` or the store."""
    if not isinstance(store, RevisionStore):
        raise TypeError("store must be a RevisionStore")
    if not isinstance(rationale, str) or not rationale.strip() or "\x00" in rationale:
        raise ValueError("rationale must be a non-empty string.")
    if not isinstance(param_overrides, Mapping) or not param_overrides:
        raise ValueError("param_overrides must be a non-empty mapping.")
    before_ids = store.list_revisions()
    base = store.load(base_revision_id)
    before_params = base.hull.parameters
    after_params = _apply_overrides(before_params, param_overrides)
    before_hydro, before_ratios, before_fair, before_env = _analyse(before_params, class_name)
    after_hydro, after_ratios, after_fair, after_env = _analyse(after_params, class_name)
    payload = _proposal_payload(
        base_revision_id=base_revision_id,
        base_content_sha256=base.content_sha256,
        param_overrides=dict(param_overrides),
        rationale=rationale.strip(),
        after_parameters=after_params,
    )
    digest = compute_sha256(payload)
    proposal = StagedProposal(
        proposal_id=f"staged-{digest[:16]}",
        base_revision_id=base_revision_id,
        rationale=rationale.strip(),
        param_overrides=dict(param_overrides),
        before_parameters=before_params,
        after_parameters=after_params,
        before_hydrostatics=before_hydro,
        after_hydrostatics=after_hydro,
        before_ratios=before_ratios,
        after_ratios=after_ratios,
        before_fairness=before_fair.diagnostics,
        after_fairness=after_fair.diagnostics,
        before_envelope=before_env,
        after_envelope=after_env,
        proposal_sha256=digest,
        base_content_sha256=base.content_sha256,
    )
    if store.list_revisions() != before_ids:
        raise RuntimeError("propose_staged_edit mutated the revision store.")
    reloaded = store.load(base_revision_id)
    if reloaded.content_sha256 != base.content_sha256:
        raise RuntimeError("propose_staged_edit mutated the base revision.")
    return proposal


def _proposal_payload(
    *,
    base_revision_id: str,
    base_content_sha256: str,
    param_overrides: dict[str, object],
    rationale: str,
    after_parameters: HullParameters,
) -> dict[str, object]:
    return {
        "base_revision_id": base_revision_id,
        "base_content_sha256": base_content_sha256,
        "param_overrides": dict(param_overrides),
        "rationale": rationale,
        "after_parameters": after_parameters.to_dict(),
    }


def accept_staged_edit(
    store: RevisionStore,
    staged_proposal: StagedProposal,
    *,
    revision_id: str | None = None,
    name: str | None = None,
    author: str = "loftwright-agent",
    created_at_utc: str | None = None,
    class_name: str = _DEFAULT_CLASS,
) -> DesignRevision:
    """Commit an accepted candidate as a new revision linked to the base."""
    if not isinstance(store, RevisionStore):
        raise TypeError("store must be a RevisionStore")
    if not isinstance(staged_proposal, StagedProposal):
        raise TypeError("staged_proposal must be a StagedProposal")
    base = store.load(staged_proposal.base_revision_id)
    if staged_proposal.base_content_sha256 != base.content_sha256:
        raise ValueError(
            "staged proposal base_content_sha256 does not match the stored base revision."
        )
    expected_after = _apply_overrides(base.hull.parameters, staged_proposal.param_overrides)
    if expected_after != staged_proposal.after_parameters:
        raise ValueError(
            "staged proposal after_parameters do not match param_overrides applied to the base revision."
        )
    expected_digest = compute_sha256(
        _proposal_payload(
            base_revision_id=base.revision_id,
            base_content_sha256=base.content_sha256,
            param_overrides=dict(staged_proposal.param_overrides),
            rationale=staged_proposal.rationale,
            after_parameters=expected_after,
        )
    )
    if staged_proposal.proposal_sha256 != expected_digest:
        raise ValueError("staged proposal_sha256 does not match the recomputed proposal digest.")
    new_id = revision_id or f"{staged_proposal.base_revision_id}-{staged_proposal.proposal_sha256[:10]}"
    hull = HullDefinition(
        hull_id=base.hull.hull_id,
        name=base.hull.name,
        vessel_type=base.hull.vessel_type,
        parameters=expected_after,
        notes=base.hull.notes,
    )
    revision = build_hull_revision(
        store,
        hull,
        new_id,
        name or f"{base.name} staged edit",
        author,
        staged_proposal.rationale,
        parent_revision_id=base.revision_id,
        created_at_utc=created_at_utc,
        n_stations=DEFAULT_N_STATIONS,
        n_points_per_half_station=DEFAULT_N_POINTS_PER_HALF_STATION,
    )
    # class_name is accepted so callers can keep inspect/propose/accept aligned;
    # the committed revision stores hydrostatics and fairness from the pipeline.
    _ = class_name
    return revision
