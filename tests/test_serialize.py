"""Canonical JSON round-trip and hash determinism."""

from __future__ import annotations

import json

import pytest

from loftwright.domain.hull import HullParameters
from loftwright.domain.revision import DesignRevision
from loftwright.domain.serialize import canonical_json, compute_sha256
from tests.helpers import issue_revision, reference_hull, sample_hydrostatics


def test_hull_parameters_from_dict_defaults_missing_canoe_body_draft():
    data = HullParameters.reference_39ft().to_dict()
    data.pop("canoe_body_draft_m")
    restored = HullParameters.from_dict(data)
    assert restored.canoe_body_draft_m is None
    assert restored.draft_m == pytest.approx(2.20)
    assert "canoe_body_draft_m" not in restored.to_dict()


def test_hull_parameters_round_trip_and_hash():
    params = HullParameters.reference_39ft()
    encoded = params.canonical_json()
    restored = HullParameters.from_dict(json.loads(encoded))
    assert restored == params
    assert restored.canonical_json() == encoded
    assert restored.compute_sha256() == params.compute_sha256()


def test_canonical_json_is_independent_of_key_order():
    params = HullParameters.reference_39ft()
    ordered = params.to_dict()
    reversed_keys = {key: ordered[key] for key in reversed(list(ordered))}
    assert list(reversed_keys) != list(ordered)
    assert canonical_json(ordered) == canonical_json(reversed_keys)
    assert compute_sha256(ordered) == compute_sha256(reversed_keys)
    assert compute_sha256(ordered) == params.compute_sha256()


def test_canonical_json_sorts_keys_and_rejects_nan():
    payload = {"b": 1.0, "a": 2.0}
    assert canonical_json(payload) == '{"a":2.0,"b":1.0}'
    with pytest.raises(ValueError, match="NaN"):
        canonical_json({"x": float("nan")})


def test_design_revision_round_trip_preserves_hash():
    revision = issue_revision()
    restored = DesignRevision.from_dict(revision.to_dict())
    assert restored == revision
    assert restored.schema_version == "loftwright.revision.v1"
    assert "schema_version" in revision.to_dict()
    assert restored.canonical_json() == revision.canonical_json()
    assert restored.compute_sha256() == revision.content_sha256
    assert restored.hull == reference_hull()
    assert restored.hydrostatics == sample_hydrostatics()


def test_design_revision_hash_covers_payload_not_the_digest_field():
    revision = issue_revision()
    payload = revision.to_dict()
    digest = payload.pop("content_sha256")
    shuffled = {key: payload[key] for key in reversed(list(payload))}
    assert compute_sha256(payload) == digest
    assert compute_sha256(shuffled) == digest
    tampered = dict(payload)
    tampered["message"] = "changed"
    assert compute_sha256(tampered) != digest


def test_from_dict_rejects_unknown_fields():
    data = HullParameters.reference_39ft().to_dict()
    data["mystery"] = 1
    with pytest.raises(ValueError, match="unknown fields"):
        HullParameters.from_dict(data)


def test_negative_zero_normalizes_in_canonical_json():
    left = {"heel_deg": -0.0}
    right = {"heel_deg": 0.0}
    assert canonical_json(left) == canonical_json(right)
    assert compute_sha256(left) == compute_sha256(right)
