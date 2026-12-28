"""Round 2 regressions for schema version, mesh binding, save rollback, and symlinks."""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import pytest

from loftwright.domain.revision import SCHEMA_VERSION, DesignRevision
from loftwright.revisions import (
    RevisionExistsError,
    RevisionIntegrityError,
    RevisionStore,
)
from tests.helpers import exact_artifact, issue_revision, mesh_artifact


def test_revision_requires_supported_schema_version():
    revision = issue_revision()
    payload = revision.to_dict()
    assert payload["schema_version"] == SCHEMA_VERSION
    assert revision.compute_sha256() == revision.content_sha256

    missing = dict(payload)
    missing.pop("schema_version")
    with pytest.raises(ValueError, match="schema_version is required"):
        DesignRevision.from_dict(missing)

    with pytest.raises(ValueError, match="schema_version"):
        DesignRevision.from_dict({**payload, "schema_version": 2})

    with pytest.raises(ValueError, match="unsupported schema_version"):
        DesignRevision.from_dict({**payload, "schema_version": "loftwright.revision.v0"})

    with pytest.raises(ValueError, match="schema_version is required"):
        DesignRevision(
            revision_id=revision.revision_id,
            name=revision.name,
            parent_revision_id=revision.parent_revision_id,
            created_at_utc=revision.created_at_utc,
            author=revision.author,
            message=revision.message,
            hull=revision.hull,
            artifacts=revision.artifacts,
            content_sha256=revision.content_sha256,
        )


def test_schema_version_is_covered_by_content_hash():
    revision = issue_revision()
    payload = revision.to_dict()
    digest = payload.pop("content_sha256")
    assert revision.compute_sha256() == digest
    payload["schema_version"] = "loftwright.revision.v0"
    from loftwright.domain.serialize import compute_sha256

    assert compute_sha256(payload) != digest


def test_derived_mesh_must_match_exact_source_in_revision():
    mesh = mesh_artifact()
    assert mesh.source_sha256 == exact_artifact().sha256

    with pytest.raises(ValueError, match="source_sha256 must match"):
        issue_revision(
            artifacts=(exact_artifact(sha256="c" * 64), mesh_artifact()),
        )

    with pytest.raises(ValueError, match="source_sha256 must match"):
        issue_revision(artifacts=(mesh_artifact(),))

    rebound = issue_revision(
        artifacts=(
            exact_artifact(sha256="c" * 64),
            mesh_artifact(source_sha256="c" * 64),
        )
    )
    assert rebound.artifacts[1].source_sha256 == "c" * 64


def test_failed_save_does_not_brick_revision_id(tmp_path):
    store = RevisionStore(tmp_path)
    revision = issue_revision()
    with mock.patch.object(Path, "write_text", side_effect=OSError("disk full")):
        with pytest.raises(OSError, match="disk full"):
            store.save(revision)
    leftover = [path.name for path in tmp_path.iterdir()]
    assert "rev-001" not in leftover
    assert not (tmp_path / "rev-001").exists()
    path = store.save(revision)
    assert path == tmp_path / "rev-001" / "revision.json"
    assert store.load("rev-001") == revision


def test_failed_save_does_not_remove_preexisting_revision(tmp_path):
    store = RevisionStore(tmp_path)
    original = issue_revision()
    store.save(original)
    with mock.patch.object(Path, "write_text", side_effect=OSError("disk full")):
        with pytest.raises(RevisionExistsError, match="already exists"):
            store.save(issue_revision(message="second write"))
    assert store.load("rev-001").message == "initial reference hull"


def test_symlinked_revision_json_is_rejected(tmp_path):
    outside = RevisionStore(tmp_path / "out")
    outside_path = outside.save(issue_revision(name="outside data"))
    store = RevisionStore(tmp_path / "store")
    store.root.mkdir(parents=True)
    revision_dir = store.root / "rev-001"
    revision_dir.mkdir()
    (revision_dir / "revision.json").symlink_to(outside_path)

    with pytest.raises(RevisionIntegrityError, match="symlink"):
        store.load("rev-001")
    with pytest.raises(RevisionIntegrityError, match="symlink"):
        store.verify("rev-001")
    with pytest.raises(RevisionIntegrityError, match="symlink"):
        store.get_lineage("rev-001")
    assert store.list_revisions() == ()


def test_symlinked_revision_directory_is_rejected(tmp_path):
    outside = RevisionStore(tmp_path / "out")
    outside.save(issue_revision(name="outside data"))
    store = RevisionStore(tmp_path / "store")
    store.root.mkdir(parents=True)
    (store.root / "rev-001").symlink_to(outside.root / "rev-001")

    with pytest.raises(RevisionIntegrityError, match="symlink"):
        store.load("rev-001")
    with pytest.raises(RevisionIntegrityError, match="symlink"):
        store.verify("rev-001")
    with pytest.raises(RevisionIntegrityError, match="symlink"):
        store.get_lineage("rev-001")
    with pytest.raises(RevisionIntegrityError, match="symlink"):
        store.save(issue_revision())
    assert store.list_revisions() == ()
    assert (outside.root / "rev-001" / "revision.json").is_file()


def test_dangling_directory_symlink_is_rejected_on_save(tmp_path):
    store = RevisionStore(tmp_path / "store")
    store.root.mkdir(parents=True)
    dangling_target = store.root / "newtarget"
    (store.root / "rev-001").symlink_to(dangling_target)

    with pytest.raises(RevisionIntegrityError, match="symlink"):
        store.save(issue_revision())
    assert not dangling_target.exists()
    assert (store.root / "rev-001").is_symlink()
    assert store.list_revisions() == ()
