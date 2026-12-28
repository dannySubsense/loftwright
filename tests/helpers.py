"""Shared builders for Phase 1 domain tests."""

from __future__ import annotations

from loftwright.domain.geometry import GeometryArtifact
from loftwright.domain.hull import HullDefinition, HullParameters
from loftwright.domain.hydrostatics import FairnessDiagnostics, HydrostaticState
from loftwright.domain.license import ORIGINAL_APACHE
from loftwright.domain.revision import DesignRevision

SHA_A = "a" * 64
SHA_B = "b" * 64


def reference_hull() -> HullDefinition:
    return HullDefinition.reference_39ft()


def exact_artifact(**overrides: object) -> GeometryArtifact:
    payload = {
        "artifact_id": "hull-3dm",
        "kind": "exact_nurbs_3dm",
        "relative_path": "geometry/hull.3dm",
        "sha256": SHA_A,
        "unit_system": "m",
        "provenance": ORIGINAL_APACHE,
        "meshing_tolerance_m": None,
        "source_sha256": None,
    }
    payload.update(overrides)
    return GeometryArtifact(**payload)  # type: ignore[arg-type]


def mesh_artifact(**overrides: object) -> GeometryArtifact:
    payload = {
        "artifact_id": "hull-mesh",
        "kind": "derived_mesh",
        "relative_path": "geometry/hull.stl",
        "sha256": SHA_B,
        "unit_system": "m",
        "provenance": ORIGINAL_APACHE,
        "meshing_tolerance_m": 0.002,
        "source_sha256": SHA_A,
    }
    payload.update(overrides)
    return GeometryArtifact(**payload)  # type: ignore[arg-type]


def sample_hydrostatics(**overrides: object) -> HydrostaticState:
    displacement_m3 = 18.4
    rho = 1025.0
    payload = {
        "displacement_m3": displacement_m3,
        "displacement_kg": displacement_m3 * rho,
        "rho_kg_m3": rho,
        "lcb_m": 5.35,
        "tcb_m": 0.0,
        "vcb_m": 1.42,
        "waterplane_area_m2": 28.6,
        "lcf_m": 5.10,
        "bmt_m": 1.85,
        "bml_m": 22.4,
        "kmt_m": 3.27,
        "kml_m": 23.82,
        "cb": 0.42,
        "cp": 0.56,
        "cm": 0.67,
        "cwp": 0.72,
        "heel_deg": 0.0,
        "trim_deg": 0.0,
        "waterline_z_m": 2.20,
    }
    payload.update(overrides)
    return HydrostaticState(**payload)  # type: ignore[arg-type]


def sample_fairness(**overrides: object) -> FairnessDiagnostics:
    payload = {
        "max_abs_curvature_1_m": 0.42,
        "rms_curvature_1_m": 0.11,
        "inflection_count": 2,
        "notes": "original fairness sample",
    }
    payload.update(overrides)
    return FairnessDiagnostics(**payload)  # type: ignore[arg-type]


def issue_revision(**overrides: object) -> DesignRevision:
    payload = {
        "revision_id": "rev-001",
        "name": "baseline",
        "parent_revision_id": None,
        "created_at_utc": "2026-12-28T02:00:00Z",
        "author": "loftwright",
        "message": "initial reference hull",
        "hull": reference_hull(),
        "artifacts": (exact_artifact(), mesh_artifact()),
        "hydrostatics": sample_hydrostatics(),
        "fairness": sample_fairness(),
    }
    payload.update(overrides)
    return DesignRevision.issue(**payload)  # type: ignore[arg-type]


def mutated_parameters(**overrides: object) -> HullParameters:
    data = HullParameters.reference_39ft().to_dict()
    data.update(overrides)
    return HullParameters.from_dict(data)
