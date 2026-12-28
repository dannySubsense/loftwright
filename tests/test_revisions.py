"""Immutable revision store: save, lineage, overwrite, tamper, unsafe ids."""

from __future__ import annotations

import json

import pytest

from loftwright.domain.revision import DesignRevision
from loftwright.revisions import (
    RevisionExistsError,
    RevisionIntegrityError,
    RevisionNotFoundError,
    RevisionStore,
    UnsafeRevisionIdError,
)
from tests.helpers import issue_revision


def test_save_load_list_and_verify(tmp_path):
    store = RevisionStore(tmp_path)
    revision = issue_revision()
    path = store.save(revision)
    assert path == tmp_path / "rev-001" / "revision.json"
    loaded = store.load("rev-001")
    assert loaded == revision
    assert store.list_revisions() == ("rev-001",)
    assert store.verify(loaded) is True
    assert store.verify("rev-001") is True


def test_lineage_walks_parent_revision_id(tmp_path):
    store = RevisionStore(tmp_path)
    root = issue_revision(revision_id="rev-001", parent_revision_id=None, name="root")
    mid = issue_revision(
        revision_id="rev-002",
        parent_revision_id="rev-001",
        name="mid",
        message="beam tweak",
    )
    tip = issue_revision(
        revision_id="rev-003",
        parent_revision_id="rev-002",
        name="tip",
        message="fairing pass",
    )
    store.save(root)
    store.save(mid)
    store.save(tip)
    lineage = store.get_lineage("rev-003")
    assert [item.revision_id for item in lineage] == ["rev-003", "rev-002", "rev-001"]
    assert store.list_revisions() == ("rev-001", "rev-002", "rev-003")


def test_save_refuses_overwrite(tmp_path):
    store = RevisionStore(tmp_path)
    revision = issue_revision()
    store.save(revision)
    with pytest.raises(RevisionExistsError, match="already exists"):
        store.save(revision)
    mutated = issue_revision(message="second write")
    with pytest.raises(RevisionExistsError, match="cannot be overwritten"):
        store.save(mutated)
    assert store.load("rev-001").message == "initial reference hull"


def test_load_detects_tampering(tmp_path):
    store = RevisionStore(tmp_path)
    store.save(issue_revision())
    path = tmp_path / "rev-001" / "revision.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["message"] = "tampered"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(RevisionIntegrityError, match="failed validation|content_sha256"):
        store.load("rev-001")


def test_load_detects_hash_mismatch_without_schema_break(tmp_path):
    store = RevisionStore(tmp_path)
    store.save(issue_revision())
    path = tmp_path / "rev-001" / "revision.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["content_sha256"] = "c" * 64
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(RevisionIntegrityError, match="content_sha256|failed validation"):
        store.load("rev-001")


@pytest.mark.parametrize(
    "revision_id",
    [
        "",
        ".",
        "..",
        "../escape",
        "foo/bar",
        "foo\\bar",
        "/abs",
        ".hidden",
        "rev 001",
        "rev\x0001",
    ],
)
def test_unsafe_revision_ids_are_rejected(tmp_path, revision_id):
    store = RevisionStore(tmp_path)
    with pytest.raises((UnsafeRevisionIdError, ValueError)):
        store.load(revision_id)
    with pytest.raises((UnsafeRevisionIdError, ValueError)):
        store.get_lineage(revision_id)


def test_missing_revision_and_missing_parent(tmp_path):
    store = RevisionStore(tmp_path)
    with pytest.raises(RevisionNotFoundError):
        store.load("rev-missing")
    child = issue_revision(revision_id="rev-002", parent_revision_id="rev-001")
    store.save(child)
    with pytest.raises(RevisionNotFoundError):
        store.get_lineage("rev-002")


def test_design_revision_rejects_self_parent_and_bad_hash():
    with pytest.raises(ValueError, match="must not equal"):
        issue_revision(revision_id="rev-001", parent_revision_id="rev-001")
    revision = issue_revision()
    data = revision.to_dict()
    data["content_sha256"] = "d" * 64
    with pytest.raises(ValueError, match="content_sha256"):
        DesignRevision.from_dict(data)
