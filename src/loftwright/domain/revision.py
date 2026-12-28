"""Immutable named design revision records."""

from __future__ import annotations

from dataclasses import dataclass, replace

from loftwright.domain.geometry import GeometryArtifact
from loftwright.domain.hull import HullDefinition
from loftwright.domain.hydrostatics import FairnessDiagnostics, HydrostaticState
from loftwright.domain.serialize import CanonicalRecord, compute_sha256, to_plain
from loftwright.domain.validate import require_id, require_non_empty_str, require_sha256, require_utc


def revision_payload_sha256(record: "DesignRevision") -> str:
    """Hash the revision content, excluding ``content_sha256`` itself."""
    payload = record.to_dict()
    payload.pop("content_sha256", None)
    return compute_sha256(payload)


def _payload_dict(
    *,
    revision_id: str,
    name: str,
    parent_revision_id: str | None,
    created_at_utc: str,
    author: str,
    message: str,
    hull: HullDefinition,
    artifacts: tuple[GeometryArtifact, ...],
    hydrostatics: HydrostaticState | None,
    fairness: FairnessDiagnostics | None,
) -> dict[str, object]:
    return {
        "revision_id": revision_id,
        "name": name,
        "parent_revision_id": parent_revision_id,
        "created_at_utc": created_at_utc,
        "author": author,
        "message": message,
        "hull": to_plain(hull),
        "artifacts": to_plain(artifacts),
        "hydrostatics": to_plain(hydrostatics),
        "fairness": to_plain(fairness),
    }


@dataclass(frozen=True)
class DesignRevision(CanonicalRecord):
    """One immutable named snapshot of a hull design.

    ``content_sha256`` covers every field except itself, using canonical
    JSON. ``parent_revision_id`` is null for a root revision.
    """

    revision_id: str
    name: str
    parent_revision_id: str | None
    created_at_utc: str
    author: str
    message: str
    hull: HullDefinition
    artifacts: tuple[GeometryArtifact, ...]
    content_sha256: str
    hydrostatics: HydrostaticState | None = None
    fairness: FairnessDiagnostics | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "revision_id", require_id("revision_id", self.revision_id))
        object.__setattr__(self, "name", require_non_empty_str("name", self.name))
        if self.parent_revision_id is not None:
            parent = require_id("parent_revision_id", self.parent_revision_id)
            if parent == self.revision_id:
                raise ValueError("parent_revision_id must not equal revision_id.")
            object.__setattr__(self, "parent_revision_id", parent)
        object.__setattr__(self, "created_at_utc", require_utc("created_at_utc", self.created_at_utc))
        object.__setattr__(self, "author", require_non_empty_str("author", self.author))
        object.__setattr__(self, "message", require_non_empty_str("message", self.message))
        if not isinstance(self.hull, HullDefinition):
            raise ValueError("hull must be a HullDefinition record.")
        if not isinstance(self.artifacts, tuple):
            raise ValueError("artifacts must be a tuple of GeometryArtifact records.")
        seen_ids: set[str] = set()
        seen_paths: set[str] = set()
        cleaned: list[GeometryArtifact] = []
        for index, artifact in enumerate(self.artifacts):
            if not isinstance(artifact, GeometryArtifact):
                raise ValueError(f"artifacts[{index}] must be a GeometryArtifact.")
            if artifact.artifact_id in seen_ids:
                raise ValueError(f"duplicate artifact_id {artifact.artifact_id!r}.")
            if artifact.relative_path in seen_paths:
                raise ValueError(f"duplicate artifact path {artifact.relative_path!r}.")
            seen_ids.add(artifact.artifact_id)
            seen_paths.add(artifact.relative_path)
            cleaned.append(artifact)
        object.__setattr__(self, "artifacts", tuple(cleaned))
        if self.hydrostatics is not None and not isinstance(self.hydrostatics, HydrostaticState):
            raise ValueError("hydrostatics must be a HydrostaticState or null.")
        if self.fairness is not None and not isinstance(self.fairness, FairnessDiagnostics):
            raise ValueError("fairness must be a FairnessDiagnostics or null.")
        digest = require_sha256("content_sha256", self.content_sha256)
        object.__setattr__(self, "content_sha256", digest)
        expected = revision_payload_sha256(self)
        if digest != expected:
            raise ValueError(
                f"content_sha256 does not match revision payload: expected {expected}, got {digest}."
            )

    def compute_sha256(self) -> str:
        return revision_payload_sha256(self)

    @classmethod
    def issue(
        cls,
        *,
        revision_id: str,
        name: str,
        parent_revision_id: str | None,
        created_at_utc: str,
        author: str,
        message: str,
        hull: HullDefinition,
        artifacts: tuple[GeometryArtifact, ...] = (),
        hydrostatics: HydrostaticState | None = None,
        fairness: FairnessDiagnostics | None = None,
    ) -> "DesignRevision":
        """Build a revision and fill ``content_sha256`` from the payload."""
        payload = _payload_dict(
            revision_id=revision_id,
            name=name,
            parent_revision_id=parent_revision_id,
            created_at_utc=created_at_utc,
            author=author,
            message=message,
            hull=hull,
            artifacts=artifacts,
            hydrostatics=hydrostatics,
            fairness=fairness,
        )
        digest = compute_sha256(payload)
        return cls(
            revision_id=revision_id,
            name=name,
            parent_revision_id=parent_revision_id,
            created_at_utc=created_at_utc,
            author=author,
            message=message,
            hull=hull,
            artifacts=artifacts,
            content_sha256=digest,
            hydrostatics=hydrostatics,
            fairness=fairness,
        )


def rehash(record: DesignRevision) -> DesignRevision:
    """Return a copy whose ``content_sha256`` matches the current payload."""
    return replace(record, content_sha256=revision_payload_sha256(record))
