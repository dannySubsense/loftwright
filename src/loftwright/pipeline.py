"""End-to-end hull revision builder."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import tempfile

from loftwright.domain.geometry import GeometryArtifact
from loftwright.domain.hull import HullDefinition, HullParameters, effective_canoe_body_draft_m
from loftwright.domain.license import ORIGINAL_APACHE
from loftwright.domain.revision import DesignRevision
from loftwright.hull.generator import (
    DEFAULT_N_POINTS_PER_HALF_STATION,
    DEFAULT_N_STATIONS,
    generate_hull,
)
from loftwright.fairing.diagnostics import compute_fairness_diagnostics
from loftwright.fairing.rabl import default_diagonals, stations_from_generated
from loftwright.hull.mesh import file_sha256
from loftwright.hydrostatics.ratios import compute_yacht_ratios
from loftwright.hydrostatics.solver import SEAWATER_RHO_KG_M3, compute_hydrostatics
from loftwright.revisions import RevisionStore, validate_revision_id


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _as_definition(hull: HullDefinition | HullParameters) -> HullDefinition:
    if isinstance(hull, HullDefinition):
        return hull
    if isinstance(hull, HullParameters):
        return HullDefinition(
            hull_id="offshore-cruiser-39ft",
            name="Loftwright 39 ft offshore performance cruiser",
            vessel_type="offshore_performance_cruiser_monohull",
            parameters=hull,
        )
    raise TypeError("hull must be a HullDefinition or HullParameters record")


def build_hull_revision(
    store: RevisionStore,
    hull: HullDefinition | HullParameters,
    revision_id: str,
    name: str,
    author: str,
    message: str,
    parent_revision_id: str | None = None,
    *,
    created_at_utc: str | None = None,
    n_stations: int = DEFAULT_N_STATIONS,
    n_points_per_half_station: int = DEFAULT_N_POINTS_PER_HALF_STATION,
    rho_kg_m3: float = SEAWATER_RHO_KG_M3,
    waterline_z_m: float = 0.0,
) -> DesignRevision:
    """Generate geometry, compute hydrostatics, and persist an immutable revision."""
    if not isinstance(store, RevisionStore):
        raise TypeError("store must be a RevisionStore")
    safe_id = validate_revision_id(revision_id)
    definition = _as_definition(hull)
    effective_canoe_body_draft_m(definition.parameters)
    store.root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=f"loftwright-{safe_id}-") as tmp:
        generated = generate_hull(
            definition,
            n_stations=n_stations,
            n_points_per_half_station=n_points_per_half_station,
            output_dir=tmp,
            stem="hull",
        )
        if generated.path_3dm is None or generated.sha256_3dm is None:
            raise RuntimeError("hull generator did not write a .3dm artifact")
        hydro = compute_hydrostatics(
            generated.mesh,
            waterline_z_m=waterline_z_m,
            heel_deg=0.0,
            trim_deg=0.0,
            rho_kg_m3=rho_kg_m3,
        )
        ratios = compute_yacht_ratios(
            definition.parameters,
            hydro,
            generated.mesh,
            waterline_z_m=waterline_z_m,
        )
        fairness = compute_fairness_diagnostics(
            stations_from_generated(generated),
            default_diagonals(),
            sectional_area_x_m=ratios.sectional_area_x_m,
            sectional_area_m2=ratios.sectional_area_m2,
        )
        exact = GeometryArtifact(
            artifact_id="hull-3dm",
            kind="exact_nurbs_3dm",
            relative_path="geometry/hull.3dm",
            sha256=generated.sha256_3dm,
            unit_system="m",
            provenance=ORIGINAL_APACHE,
        )
        derived = GeometryArtifact(
            artifact_id="hull-mesh",
            kind="derived_mesh",
            relative_path="geometry/hull.mesh.json",
            sha256=generated.sha256_mesh_json or file_sha256(generated.path_mesh_json),
            unit_system="m",
            provenance=ORIGINAL_APACHE,
            meshing_tolerance_m=generated.meshing_tolerance_m,
            source_sha256=generated.sha256_3dm,
        )
        revision = DesignRevision.issue(
            revision_id=safe_id,
            name=name,
            parent_revision_id=parent_revision_id,
            created_at_utc=created_at_utc or _utc_now(),
            author=author,
            message=message,
            hull=definition,
            artifacts=(exact, derived),
            hydrostatics=hydro,
            fairness=fairness,
        )
        artifact_files: dict[str, Path] = {
            "geometry/hull.3dm": generated.path_3dm,
            "geometry/hull.mesh.json": generated.path_mesh_json,
        }
        if generated.path_mesh_stl is not None:
            artifact_files["geometry/hull.stl"] = generated.path_mesh_stl
        store.save(revision, artifact_files=artifact_files)
        destination = store.root / safe_id
        if file_sha256(destination / "geometry" / "hull.3dm") != exact.sha256:
            raise RuntimeError("staged .3dm hash does not match the revision artifact")
        if file_sha256(destination / "geometry" / "hull.mesh.json") != derived.sha256:
            raise RuntimeError("staged mesh hash does not match the revision artifact")
    return store.load(safe_id)
