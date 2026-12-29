"""Construction and boundary checks for canonical domain records."""

from __future__ import annotations

import math

import pytest

from loftwright.domain.conventions import CANONICAL_FRAME, SI_UNITS, CoordinateFrame, Units
from loftwright.domain.geometry import GeometryArtifact
from loftwright.domain.hull import HullDefinition, HullParameters
from loftwright.domain.hydrostatics import (
    FairnessDiagnostics,
    HydrostaticState,
    RunResult,
    SectionCurve,
    SectionSet,
    StabilityCurve,
    StabilityPoint,
    Waterplane,
)
from loftwright.domain.license import ORIGINAL_APACHE, SourceLicense
from tests.helpers import exact_artifact, mesh_artifact, sample_fairness, sample_hydrostatics


def test_canonical_frame_and_units_match_adr_001():
    assert CANONICAL_FRAME.id == "x_forward_y_port_z_up"
    assert CANONICAL_FRAME.handedness == "right"
    assert CANONICAL_FRAME.x_positive == "bow"
    assert CANONICAL_FRAME.y_positive == "port"
    assert CANONICAL_FRAME.z_positive == "up"
    assert CANONICAL_FRAME.positive_heel == "lowers_starboard"
    assert CANONICAL_FRAME.positive_trim == "raises_bow"
    assert SI_UNITS.length == "m"
    assert SI_UNITS.mass == "kg"
    assert SI_UNITS.force == "N"
    assert "raises the bow" in Waterplane(waterline_z_m=2.2).definition
    assert "Phase 0" in Waterplane(waterline_z_m=2.2).definition


def test_coordinate_frame_rejects_foreign_convention():
    with pytest.raises(ValueError, match="x_forward_y_port_z_up"):
        CoordinateFrame(id="x_starboard_y_forward_z_up")
    with pytest.raises(ValueError, match="Units.length"):
        Units(length="mm")


def test_reference_39ft_hull_defaults():
    params = HullParameters.reference_39ft()
    assert params.loa_m == pytest.approx(11.90)
    assert 11.8 <= params.loa_m <= 12.0
    assert params.lwl_m <= params.loa_m
    assert params.draft_m == pytest.approx(2.20)
    assert params.canoe_body_draft_m == pytest.approx(0.557)
    assert params.canoe_body_draft_m <= params.draft_m
    hull = HullDefinition.reference_39ft()
    assert hull.vessel_type == "offshore_performance_cruiser_monohull"
    assert hull.coordinate_frame == CANONICAL_FRAME
    assert hull.parameters == params
    assert hull.provenance.license == "Apache-2.0"


@pytest.mark.parametrize(
    "field,value,match",
    [
        ("loa_m", math.nan, "loa_m must be a finite number"),
        ("lwl_m", math.inf, "lwl_m must be a finite number"),
        ("beam_m", -math.inf, "beam_m must be a finite number"),
        ("draft_m", 0.0, "draft_m must be positive"),
        ("loa_m", -11.9, "loa_m must be positive"),
        ("freeboard_bow_m", 0.0, "freeboard_bow_m must be positive"),
        ("freeboard_mid_m", -0.1, "freeboard_mid_m must be positive"),
        ("lwl_m", 12.5, "lwl_m .* must be <= loa_m"),
        ("beam_m", 11.90, "beam_m .* must be < loa_m"),
        ("deadrise_mid_deg", -0.1, "deadrise_mid_deg must be in"),
        ("deadrise_mid_deg", 45.1, "deadrise_mid_deg must be in"),
        ("transom_beam_ratio", 0.0, "transom_beam_ratio must be in"),
        ("transom_beam_ratio", 1.01, "transom_beam_ratio must be in"),
        ("bow_entry_half_angle_deg", 0.0, "bow_entry_half_angle_deg must be in"),
        ("bow_entry_half_angle_deg", 45.0, "bow_entry_half_angle_deg must be in"),
        ("rocker_bow_m", -0.01, "rocker_bow_m must be non-negative"),
        ("rocker_stern_m", 2.20, "rocker_stern_m .* must be < draft_m"),
        ("canoe_body_draft_m", 0.0, "canoe_body_draft_m must be positive"),
        ("canoe_body_draft_m", 2.21, "canoe_body_draft_m .* must be <= draft_m"),
        ("prismatic_target", 0.0, "prismatic_target must be in"),
        ("prismatic_target", 1.0, "prismatic_target must be in"),
        ("midship_coeff_target", 1.2, "midship_coeff_target must be in"),
        ("loa_m", True, "loa_m must be a finite number"),
    ],
)
def test_hull_parameters_reject_illegal_values(field, value, match):
    data = HullParameters.reference_39ft().to_dict()
    data[field] = value
    with pytest.raises(ValueError, match=match):
        HullParameters(**data)


def test_hull_definition_rejects_bad_identity_and_type():
    params = HullParameters.reference_39ft()
    with pytest.raises(ValueError, match="hull_id"):
        HullDefinition(
            hull_id="../x",
            name="bad",
            vessel_type="offshore_performance_cruiser_monohull",
            parameters=params,
        )
    with pytest.raises(ValueError, match="vessel_type"):
        HullDefinition(
            hull_id="ok-id",
            name="bad",
            vessel_type="proa",
            parameters=params,
        )


def test_source_license_rejects_restricted_and_copyleft():
    with pytest.raises(ValueError, match="restricted_data"):
        SourceLicense(origin="x", license="Apache-2.0", rights="ok", restricted_data=True)
    with pytest.raises(ValueError, match="not accepted"):
        SourceLicense(origin="x", license="AGPL-3.0", rights="no")
    with pytest.raises(ValueError, match="not accepted"):
        SourceLicense(origin="x", license="CC-BY-SA-4.0", rights="no")


def test_exact_and_derived_artifacts_are_distinct():
    exact = exact_artifact()
    mesh = mesh_artifact()
    assert exact.kind == "exact_nurbs_3dm"
    assert exact.meshing_tolerance_m is None
    assert mesh.kind == "derived_mesh"
    assert mesh.meshing_tolerance_m == pytest.approx(0.002)


@pytest.mark.parametrize(
    "kwargs,match",
    [
        ({"kind": "exact_nurbs_3dm", "meshing_tolerance_m": 0.01}, "must not carry meshing_tolerance_m"),
        ({"kind": "exact_step", "meshing_tolerance_m": 0.01, "relative_path": "geometry/hull.step"}, "must not carry"),
        ({"kind": "derived_mesh", "meshing_tolerance_m": None, "relative_path": "geometry/hull.stl"}, "requires meshing_tolerance_m"),
        ({"kind": "derived_mesh", "meshing_tolerance_m": 0.0, "relative_path": "geometry/hull.stl"}, "meshing_tolerance_m must be positive"),
        ({"kind": "nurbs"}, "kind must be one of"),
        ({"relative_path": "/abs/hull.3dm"}, "relative path"),
        ({"relative_path": "../hull.3dm"}, r"\.\."),
        ({"relative_path": "geometry/../../hull.3dm"}, r"\.\."),
        ({"sha256": "ABC"}, "SHA-256"),
        ({"sha256": "g" * 64}, "SHA-256"),
        ({"unit_system": "mm"}, "unit_system"),
        ({"artifact_id": "bad/id"}, "artifact_id"),
        ({"kind": "derived_mesh", "source_sha256": None, "relative_path": "geometry/hull.stl"}, "source_sha256"),
        ({"kind": "derived_mesh", "source_sha256": "ABC", "relative_path": "geometry/hull.stl"}, "source_sha256"),
        ({"kind": "exact_nurbs_3dm", "source_sha256": "a" * 64}, "must not carry source_sha256"),
        ({"kind": "exact_step", "source_sha256": "a" * 64, "relative_path": "geometry/hull.step"}, "must not carry source_sha256"),
    ],
)
def test_geometry_artifact_rejects_illegal_combinations(kwargs, match):
    base = exact_artifact().to_dict()
    if kwargs.get("kind") == "derived_mesh" or "meshing_tolerance_m" in kwargs:
        base = mesh_artifact().to_dict()
        if kwargs.get("kind") in {"exact_nurbs_3dm", "exact_step"}:
            base = exact_artifact().to_dict()
    base.update(kwargs)
    if base["kind"] in {"exact_nurbs_3dm", "exact_step"} and "meshing_tolerance_m" not in kwargs:
        base["meshing_tolerance_m"] = None
    with pytest.raises(ValueError, match=match):
        GeometryArtifact.from_dict(base)


def test_hydrostatic_state_and_related_records_construct():
    state = sample_hydrostatics()
    assert state.displacement_kg == pytest.approx(state.displacement_m3 * state.rho_kg_m3)
    waterplane = Waterplane(waterline_z_m=2.2, heel_deg=10.0, trim_deg=1.5)
    assert waterplane.heel_deg == 10.0
    curve = StabilityCurve(
        points=(
            StabilityPoint(heel_deg=0.0, gz_m=0.0),
            StabilityPoint(heel_deg=10.0, gz_m=0.18),
        ),
        displacement_kg=state.displacement_kg,
        rho_kg_m3=state.rho_kg_m3,
        waterline_z_m=state.waterline_z_m,
    )
    assert len(curve.points) == 2
    sections = SectionSet(
        stations=(
            SectionCurve(kind="station", offset_m=5.0, points=((5.0, 0.0, 0.0), (5.0, 1.2, 1.4))),
        ),
        waterlines=(
            SectionCurve(kind="waterline", offset_m=2.2, points=((0.0, 0.0, 2.2), (11.0, 0.4, 2.2))),
        ),
        buttocks=(
            SectionCurve(kind="buttock", offset_m=0.5, points=((0.2, 0.5, 0.3), (10.4, 0.5, 0.4))),
        ),
    )
    assert sections.stations[0].kind == "station"
    fairness = sample_fairness()
    run = RunResult(
        run_id="run-001",
        revision_id="rev-001",
        status="ok",
        started_at_utc="2026-12-28T02:00:00Z",
        finished_at_utc="2026-12-28T02:00:01Z",
        hydrostatics=state,
        fairness=fairness,
        stability=curve,
        sections=sections,
    )
    assert run.status == "ok"


@pytest.mark.parametrize(
    "factory,match",
    [
        (lambda: sample_hydrostatics(displacement_m3=math.nan), "displacement_m3"),
        (lambda: HydrostaticState(**{**sample_hydrostatics().to_dict(), "rho_kg_m3": math.inf}), "rho_kg_m3"),
        (lambda: sample_hydrostatics(cb=0.0), "cb must be in"),
        (lambda: sample_hydrostatics(displacement_kg=1.0), "displacement_kg must equal"),
        (lambda: Waterplane(waterline_z_m=math.nan), "waterline_z_m"),
        (lambda: Waterplane(waterline_z_m=1.0, heel_deg=181.0), "heel_deg"),
        (lambda: StabilityCurve(points=(StabilityPoint(0.0, 0.0),), displacement_kg=1.0, rho_kg_m3=1025.0, waterline_z_m=1.0), "at least two"),
        (
            lambda: StabilityCurve(
                points=(StabilityPoint(10.0, 0.1), StabilityPoint(0.0, 0.0)),
                displacement_kg=1.0,
                rho_kg_m3=1025.0,
                waterline_z_m=1.0,
            ),
            "strictly increasing",
        ),
        (lambda: SectionCurve(kind="station", offset_m=1.0, points=((0.0, 0.0, 0.0),)), "at least two"),
        (lambda: SectionSet(stations=(SectionCurve(kind="waterline", offset_m=1.0, points=((0, 0, 1), (1, 0, 1))),), waterlines=(), buttocks=()), "kind must be"),
        (lambda: FairnessDiagnostics(max_abs_curvature_1_m=0.1, rms_curvature_1_m=0.2, inflection_count=0), "rms_curvature"),
        (lambda: FairnessDiagnostics(max_abs_curvature_1_m=0.1, rms_curvature_1_m=0.05, inflection_count=-1), "inflection_count"),
        (
            lambda: RunResult(
                run_id="run-001",
                revision_id="rev-001",
                status="ok",
                started_at_utc="2026-12-28T02:00:00Z",
                finished_at_utc="2026-12-28T02:00:01Z",
            ),
            "must include hydrostatics",
        ),
        (
            lambda: RunResult(
                run_id="run-001",
                revision_id="rev-001",
                status="error",
                started_at_utc="2026-12-28T02:00:00Z",
                finished_at_utc="2026-12-28T02:00:01Z",
            ),
            "must include a message",
        ),
    ],
)
def test_analysis_records_reject_illegal_states(factory, match):
    with pytest.raises(ValueError, match=match):
        factory()


def test_records_are_frozen():
    params = HullParameters.reference_39ft()
    with pytest.raises(Exception):
        params.loa_m = 12.0  # type: ignore[misc]
    assert ORIGINAL_APACHE.restricted_data is False
    assert HydrostaticState.from_dict(sample_hydrostatics().to_dict()) == sample_hydrostatics()
