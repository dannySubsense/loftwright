"""Immutable named revision store.

Each revision is written once to ``<root>/<revision_id>/revision.json``.
Existing revision ids cannot be overwritten. Loads recompute
``content_sha256`` and reject tampered records.
"""

from __future__ import annotations

from pathlib import Path
import json
import os

from loftwright.domain.revision import DesignRevision, revision_payload_sha256
from loftwright.domain.serialize import canonical_json
from loftwright.domain.validate import ID_RE


class RevisionStoreError(Exception):
    """Base error for revision-store operations."""


class RevisionExistsError(RevisionStoreError):
    """Raised when ``save`` is asked to overwrite an existing revision id."""


class RevisionNotFoundError(RevisionStoreError):
    """Raised when a requested revision id is not present in the store."""


class RevisionIntegrityError(RevisionStoreError):
    """Raised when a stored revision fails hash or identity checks."""


class UnsafeRevisionIdError(RevisionStoreError, ValueError):
    """Raised when a revision id is empty, reserved, or path-like."""


def validate_revision_id(revision_id: object) -> str:
    """Return a store-safe revision id or raise ``UnsafeRevisionIdError``."""
    if not isinstance(revision_id, str) or not revision_id:
        raise UnsafeRevisionIdError("revision_id must be a non-empty string.")
    if "\x00" in revision_id or "/" in revision_id or "\\" in revision_id:
        raise UnsafeRevisionIdError(f"revision_id contains a path separator or NUL: {revision_id!r}.")
    if revision_id in {".", ".."} or revision_id.startswith("."):
        raise UnsafeRevisionIdError(f"revision_id is reserved or hidden: {revision_id!r}.")
    if not ID_RE.fullmatch(revision_id):
        raise UnsafeRevisionIdError(
            f"revision_id must match {ID_RE.pattern}, got {revision_id!r}."
        )
    return revision_id


class RevisionStore:
    """Filesystem store of immutable ``DesignRevision`` records."""

    def __init__(self, root: str | os.PathLike[str]) -> None:
        self.root = Path(root)

    def _revision_dir(self, revision_id: str) -> Path:
        safe_id = validate_revision_id(revision_id)
        root = self.root.resolve()
        target = (root / safe_id).resolve()
        try:
            target.relative_to(root)
        except ValueError as exc:
            raise UnsafeRevisionIdError(
                f"revision_id escapes the store root: {revision_id!r}."
            ) from exc
        if target.parent != root:
            raise UnsafeRevisionIdError(
                f"revision_id must name a direct child of the store root: {revision_id!r}."
            )
        return target

    def _revision_file(self, revision_id: str) -> Path:
        return self._revision_dir(revision_id) / "revision.json"

    def save(self, revision: DesignRevision) -> Path:
        """Persist ``revision``. Refuse to overwrite an existing id."""
        if not isinstance(revision, DesignRevision):
            raise TypeError("save expects a DesignRevision.")
        path = self._revision_file(revision.revision_id)
        if path.exists() or path.parent.exists():
            raise RevisionExistsError(
                f"revision_id {revision.revision_id!r} already exists and cannot be overwritten."
            )
        expected = revision_payload_sha256(revision)
        if revision.content_sha256 != expected:
            raise RevisionIntegrityError(
                f"content_sha256 mismatch for {revision.revision_id!r}: "
                f"expected {expected}, got {revision.content_sha256}."
            )
        path.parent.mkdir(parents=True, exist_ok=False)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(canonical_json(revision.to_dict()) + "\n", encoding="utf-8")
        tmp.replace(path)
        return path

    def load(self, revision_id: str) -> DesignRevision:
        """Load a revision and verify its content hash."""
        path = self._revision_file(revision_id)
        if not path.is_file():
            raise RevisionNotFoundError(f"revision_id {revision_id!r} was not found.")
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise RevisionIntegrityError(
                f"revision {revision_id!r} is not valid JSON."
            ) from exc
        try:
            revision = DesignRevision.from_dict(raw)
        except (TypeError, ValueError) as exc:
            raise RevisionIntegrityError(
                f"revision {revision_id!r} failed validation: {exc}"
            ) from exc
        if revision.revision_id != revision_id:
            raise RevisionIntegrityError(
                f"stored revision_id {revision.revision_id!r} does not match directory {revision_id!r}."
            )
        self.verify(revision)
        return revision

    def list_revisions(self) -> tuple[str, ...]:
        """Return stored revision ids in sorted order."""
        if not self.root.exists():
            return ()
        found: list[str] = []
        for child in self.root.iterdir():
            if not child.is_dir():
                continue
            try:
                revision_id = validate_revision_id(child.name)
            except UnsafeRevisionIdError:
                continue
            if (child / "revision.json").is_file():
                found.append(revision_id)
        return tuple(sorted(found))

    def get_lineage(self, revision_id: str) -> tuple[DesignRevision, ...]:
        """Walk ``parent_revision_id`` from ``revision_id`` back to the root.

        The returned tuple starts with the named revision and ends with the
        oldest ancestor.
        """
        lineage: list[DesignRevision] = []
        seen: set[str] = set()
        current_id: str | None = revision_id
        while current_id is not None:
            if current_id in seen:
                raise RevisionIntegrityError(
                    f"revision lineage contains a cycle at {current_id!r}."
                )
            seen.add(current_id)
            revision = self.load(current_id)
            lineage.append(revision)
            current_id = revision.parent_revision_id
        return tuple(lineage)

    def verify(self, revision: DesignRevision | str) -> bool:
        """Recompute ``content_sha256`` and confirm it matches the record."""
        if isinstance(revision, str):
            revision = self.load(revision)
            return True
        if not isinstance(revision, DesignRevision):
            raise TypeError("verify expects a DesignRevision or revision id.")
        expected = revision_payload_sha256(revision)
        if revision.content_sha256 != expected:
            raise RevisionIntegrityError(
                f"content_sha256 mismatch for {revision.revision_id!r}: "
                f"expected {expected}, got {revision.content_sha256}."
            )
        return True
