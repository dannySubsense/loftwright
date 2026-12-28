"""Exact CAD artifacts and derived tessellations, kept as distinct kinds."""

from __future__ import annotations

from dataclasses import dataclass

from loftwright.domain.license import SourceLicense
from loftwright.domain.serialize import CanonicalRecord
from loftwright.domain.validate import (
    require_choice,
    require_id,
    require_positive,
    require_relative_path,
    require_sha256,
)

ARTIFACT_KINDS = frozenset({"exact_nurbs_3dm", "exact_step", "derived_mesh"})
EXACT_KINDS = frozenset({"exact_nurbs_3dm", "exact_step"})
UNIT_SYSTEMS = frozenset({"m"})


@dataclass(frozen=True)
class GeometryArtifact(CanonicalRecord):
    """One stored geometry file belonging to a design revision.

    Exact CAD (`exact_nurbs_3dm`, `exact_step`) is authoritative. A
    `derived_mesh` is a tessellation of that exact source and must record
    ``meshing_tolerance_m`` and ``source_sha256``, the SHA-256 of the exact
    geometry it was generated from. Exact artifacts must leave both of
    those fields unset. Derived meshes never replace the exact file.

    ``relative_path`` is a POSIX path relative to the revision directory.
    ``unit_system`` is canonical SI metres (``m``).
    """

    artifact_id: str
    kind: str
    relative_path: str
    sha256: str
    unit_system: str
    provenance: SourceLicense
    meshing_tolerance_m: float | None = None
    source_sha256: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "artifact_id", require_id("artifact_id", self.artifact_id))
        object.__setattr__(self, "kind", require_choice("kind", self.kind, ARTIFACT_KINDS))
        object.__setattr__(
            self, "relative_path", require_relative_path("relative_path", self.relative_path)
        )
        object.__setattr__(self, "sha256", require_sha256("sha256", self.sha256))
        object.__setattr__(
            self, "unit_system", require_choice("unit_system", self.unit_system, UNIT_SYSTEMS)
        )
        if not isinstance(self.provenance, SourceLicense):
            raise ValueError("provenance must be a SourceLicense record.")

        if self.kind in EXACT_KINDS:
            if self.meshing_tolerance_m is not None:
                raise ValueError(
                    f"{self.kind} is exact CAD and must not carry meshing_tolerance_m."
                )
            if self.source_sha256 is not None:
                raise ValueError(
                    f"{self.kind} is exact CAD and must not carry source_sha256."
                )
        elif self.kind == "derived_mesh":
            if self.meshing_tolerance_m is None:
                raise ValueError("derived_mesh requires meshing_tolerance_m.")
            object.__setattr__(
                self,
                "meshing_tolerance_m",
                require_positive("meshing_tolerance_m", self.meshing_tolerance_m),
            )
            if self.source_sha256 is None:
                raise ValueError("derived_mesh requires source_sha256 of the exact source geometry.")
            object.__setattr__(
                self, "source_sha256", require_sha256("source_sha256", self.source_sha256)
            )
