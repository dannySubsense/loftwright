"""Immutable named revision store.

Each revision is written once to ``<root>/<revision_id>/revision.json``.
Existing revision ids cannot be overwritten. Loads recompute
``content_sha256`` and reject tampered records. Saves publish a fully
written sibling directory with an atomic rename so a failed write never
occupies the revision id. Symlinks under the store root are rejected.
"""

from __future__ import annotations

from pathlib import Path
import json
import os
import shutil
import tempfile

from loftwright.domain.revision import DesignRevision, revision_payload_sha256
from loftwright.domain.serialize import canonical_json
from loftwright.domain.validate import ID_RE, require_relative_path


class RevisionStoreError(Exception):
    """Base error for revision-store operations."""


class RevisionExistsError(RevisionStoreError):
    """Raised when ``save`` is asked to overwrite an existing revision id."""


class RevisionNotFoundError(RevisionStoreError):
    """Raised when a requested revision id is not present in the store."""


class RevisionIntegrityError(RevisionStoreError):
    """Raised when a stored revision fails hash, identity, or path checks."""


class UnsafeRevisionIdError(RevisionStoreError, ValueError):
    """Raised when a revision id is empty, reserved, or path-like."""


def require_artifact_relative_path(relative_path: object) -> str:
    """Return a store-safe artifact path that cannot overwrite ``revision.json``."""
    safe = require_relative_path("artifact path", relative_path)
    first = safe.split("/", 1)[0]
    if first.lower() == "revision.json":
        raise ValueError("artifact path must not overwrite revision.json")
    return safe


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

    def _root_resolved(self) -> Path:
        return self.root.resolve()

    def _unresolved_paths(self, revision_id: str) -> tuple[Path, Path, Path]:
        safe_id = validate_revision_id(revision_id)
        root = self._root_resolved()
        revision_dir = root / safe_id
        return root, revision_dir, revision_dir / "revision.json"

    def _reject_symlink(self, path: Path, label: str) -> None:
        if path.is_symlink():
            raise RevisionIntegrityError(f"{label} must not be a symlink: {path.name!r}.")

    def _assert_contained(self, root: Path, path: Path, label: str) -> Path:
        resolved = path.resolve()
        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise RevisionIntegrityError(
                f"{label} resolves outside the store root."
            ) from exc
        return resolved

    def _guard_existing_revision(self, revision_id: str) -> tuple[Path, Path]:
        """Return contained, non-symlink revision dir and file paths."""
        root, revision_dir, revision_file = self._unresolved_paths(revision_id)
        self._reject_symlink(revision_dir, "revision directory")
        if revision_dir.exists():
            resolved_dir = self._assert_contained(root, revision_dir, "revision directory")
            if resolved_dir.parent != root:
                raise RevisionIntegrityError(
                    f"revision directory must be a direct child of the store root: {revision_id!r}."
                )
        self._reject_symlink(revision_file, "revision.json")
        if revision_file.exists() or revision_file.is_symlink():
            self._assert_contained(root, revision_file, "revision.json")
        return revision_dir, revision_file

    def _artifact_bytes(self, source: bytes | str | os.PathLike[str]) -> bytes:
        if isinstance(source, (bytes, bytearray)):
            return bytes(source)
        path = Path(source)
        if path.is_symlink():
            raise RevisionIntegrityError(f"artifact source must not be a symlink: {path.name!r}.")
        if not path.is_file():
            raise RevisionIntegrityError(f"artifact source is not a file: {path}.")
        return path.read_bytes()

    def _stage_artifact(self, tmp_dir: Path, relative_path: str, source: bytes | str | os.PathLike[str]) -> None:
        safe = require_artifact_relative_path(relative_path)
        destination = tmp_dir / safe
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.parent.is_symlink() or destination.is_symlink():
            raise RevisionIntegrityError(f"artifact path must not use a symlink: {safe!r}.")
        self._assert_contained(tmp_dir.resolve(), destination, "artifact")
        payload = self._artifact_bytes(source)
        destination.write_bytes(payload)
        with destination.open("rb") as handle:
            os.fsync(handle.fileno())

    def save(
        self,
        revision: DesignRevision,
        artifact_files: dict[str, bytes | str | os.PathLike[str]] | None = None,
    ) -> Path:
        """Persist ``revision`` and optional artifacts in one atomic rename."""
        if not isinstance(revision, DesignRevision):
            raise TypeError("save expects a DesignRevision.")
        root, revision_dir, revision_file = self._unresolved_paths(revision.revision_id)
        if revision_dir.is_symlink() or revision_file.is_symlink():
            raise RevisionIntegrityError(
                f"revision_id {revision.revision_id!r} is a symlink and cannot be saved."
            )
        if revision_dir.exists() or revision_file.exists():
            raise RevisionExistsError(
                f"revision_id {revision.revision_id!r} already exists and cannot be overwritten."
            )
        expected = revision_payload_sha256(revision)
        if revision.content_sha256 != expected:
            raise RevisionIntegrityError(
                f"content_sha256 mismatch for {revision.revision_id!r}: "
                f"expected {expected}, got {revision.content_sha256}."
            )
        staged = dict(artifact_files or {})
        for relative_path in staged:
            require_artifact_relative_path(relative_path)

        root.mkdir(parents=True, exist_ok=True)
        tmp_dir = Path(tempfile.mkdtemp(prefix=f".tmp-{revision.revision_id}-", dir=root))
        published = False
        try:
            self._reject_symlink(tmp_dir, "temporary revision directory")
            self._assert_contained(root, tmp_dir, "temporary revision directory")
            tmp_file = tmp_dir / "revision.json"
            payload = canonical_json(revision.to_dict()) + "\n"
            tmp_file.write_text(payload, encoding="utf-8")
            with tmp_file.open("rb") as handle:
                os.fsync(handle.fileno())
            for relative_path, source in staged.items():
                self._stage_artifact(tmp_dir, relative_path, source)
            dir_fd = os.open(tmp_dir, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
            if revision_dir.exists() or revision_dir.is_symlink():
                raise RevisionExistsError(
                    f"revision_id {revision.revision_id!r} already exists and cannot be overwritten."
                )
            os.rename(tmp_dir, revision_dir)
            published = True
        except Exception:
            if not published and tmp_dir.exists() and not tmp_dir.is_symlink():
                shutil.rmtree(tmp_dir, ignore_errors=True)
            raise
        self._reject_symlink(revision_dir, "revision directory")
        self._reject_symlink(revision_file, "revision.json")
        self._assert_contained(root, revision_file, "revision.json")
        return revision_file

    def load(self, revision_id: str) -> DesignRevision:
        """Load a revision and verify its content hash."""
        revision_dir, path = self._guard_existing_revision(revision_id)
        if not revision_dir.is_dir() or not path.is_file():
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

    def resolve_artifact(self, revision_id: str, relative_path: str) -> Path:
        """Return a contained regular artifact file, rejecting every symlink hop."""
        safe_relative = require_artifact_relative_path(relative_path)
        revision_dir, _revision_file = self._guard_existing_revision(revision_id)
        self._reject_symlink(revision_dir, "revision directory")
        if not revision_dir.is_dir():
            raise RevisionNotFoundError(f"revision_id {revision_id!r} was not found.")
        current = revision_dir
        for part in safe_relative.split("/"):
            current = current / part
            self._reject_symlink(current, "artifact path")
        if current.is_symlink() or not current.is_file():
            raise RevisionIntegrityError(
                f"artifact {safe_relative!r} must be a regular file inside the revision directory."
            )
        resolved = current.resolve()
        revision_resolved = revision_dir.resolve()
        try:
            resolved.relative_to(revision_resolved)
        except ValueError as exc:
            raise RevisionIntegrityError(
                f"artifact {safe_relative!r} resolves outside the revision directory."
            ) from exc
        if resolved == revision_resolved or not resolved.is_file() or resolved.is_symlink():
            raise RevisionIntegrityError(
                f"artifact {safe_relative!r} must be a regular file strictly inside the revision directory."
            )
        return resolved

    def list_revisions(self) -> tuple[str, ...]:
        """Return stored revision ids in sorted order."""
        if not self.root.exists():
            return ()
        root = self._root_resolved()
        found: list[str] = []
        for child in root.iterdir():
            if child.is_symlink() or not child.is_dir():
                continue
            try:
                revision_id = validate_revision_id(child.name)
            except UnsafeRevisionIdError:
                continue
            revision_file = child / "revision.json"
            if revision_file.is_symlink() or not revision_file.is_file():
                continue
            try:
                self._assert_contained(root, child, "revision directory")
                self._assert_contained(root, revision_file, "revision.json")
            except RevisionIntegrityError:
                continue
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
            self._guard_existing_revision(revision)
            self.load(revision)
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
