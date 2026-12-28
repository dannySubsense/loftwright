"""Deterministic canonical JSON for frozen domain records.

Identical data always produces byte-identical UTF-8 JSON: object keys are
sorted, separators are compact, NaN/Inf are rejected, and ``-0.0`` is stored
as ``0.0``. SHA-256 is computed over those exact bytes.
"""

from __future__ import annotations

from dataclasses import fields, is_dataclass
from enum import Enum
from hashlib import sha256
from typing import Any, Mapping, Union, get_args, get_origin, get_type_hints
import json
import math
import types


def _normalize_float(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("canonical JSON rejects NaN and Inf.")
    return 0.0 if value == 0.0 else value


def to_plain(value: Any) -> Any:
    """Convert a domain value into JSON-ready Python data."""
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, float):
        return _normalize_float(value)
    if isinstance(value, Enum):
        return to_plain(value.value)
    if is_dataclass(value) and not isinstance(value, type):
        custom = getattr(type(value), "to_dict", None)
        if custom is not None and custom is not CanonicalRecord.to_dict:
            payload = value.to_dict()
            if not isinstance(payload, dict):
                raise TypeError(f"{type(value).__name__}.to_dict() did not return an object.")
            return payload
        return {field.name: to_plain(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, Mapping):
        return {str(key): to_plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_plain(item) for item in value]
    raise TypeError(f"Cannot serialize value of type {type(value).__name__}.")


def canonical_json(value: Any) -> str:
    """Return compact, key-sorted JSON with no NaN/Inf."""
    return json.dumps(
        to_plain(value),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        ensure_ascii=True,
    )


def compute_sha256(value: Any) -> str:
    """SHA-256 of the canonical JSON encoding of ``value``."""
    return sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _is_union(origin: Any) -> bool:
    return origin is Union or origin is types.UnionType


def _coerce(annotation: Any, value: Any, name: str) -> Any:
    if annotation is Any:
        return value
    origin = get_origin(annotation)
    args = get_args(annotation)

    if origin is None and annotation is type(None):
        if value is not None:
            raise ValueError(f"{name} must be null.")
        return None

    if _is_union(origin):
        if value is None and type(None) in args:
            return None
        errors: list[str] = []
        for option in args:
            if option is type(None):
                continue
            try:
                return _coerce(option, value, name)
            except (TypeError, ValueError) as exc:
                errors.append(str(exc))
        raise ValueError(f"{name} does not match any allowed type: {'; '.join(errors)}")

    if origin is tuple:
        if not isinstance(value, (list, tuple)):
            raise ValueError(f"{name} must be an array.")
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_coerce(args[0], item, f"{name}[{i}]") for i, item in enumerate(value))
        if len(args) != len(value):
            raise ValueError(f"{name} must have length {len(args)}.")
        return tuple(_coerce(arg, item, f"{name}[{i}]") for i, (arg, item) in enumerate(zip(args, value)))

    if origin is list:
        if not isinstance(value, list):
            raise ValueError(f"{name} must be an array.")
        inner = args[0] if args else Any
        return [_coerce(inner, item, f"{name}[{i}]") for i, item in enumerate(value)]

    if origin is dict:
        if not isinstance(value, Mapping):
            raise ValueError(f"{name} must be an object.")
        key_t, val_t = args if args else (str, Any)
        return {
            _coerce(key_t, key, f"{name} key"): _coerce(val_t, item, f"{name}.{key}")
            for key, item in value.items()
        }

    if isinstance(annotation, type) and is_dataclass(annotation):
        if not isinstance(value, Mapping):
            raise ValueError(f"{name} must be an object for {annotation.__name__}.")
        loader = getattr(annotation, "from_dict", None)
        if callable(loader) and loader is not CanonicalRecord.from_dict:
            return loader(value)
        return from_plain(annotation, value)

    if annotation is float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} must be a number.")
        number = float(value)
        return 0.0 if number == 0.0 else number
    if annotation is int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} must be an integer.")
        return value
    if annotation is str:
        if not isinstance(value, str):
            raise ValueError(f"{name} must be a string.")
        return value
    if annotation is bool:
        if not isinstance(value, bool):
            raise ValueError(f"{name} must be a boolean.")
        return value
    if value is None:
        return None
    return value


def from_plain(cls: type, data: Mapping[str, Any]) -> Any:
    """Reconstruct a frozen dataclass from a mapping, rejecting unknown keys."""
    if not isinstance(data, Mapping):
        raise ValueError(f"{cls.__name__} expects an object.")
    hints = get_type_hints(cls)
    declared = {field.name: field for field in fields(cls)}
    extra = sorted(set(data) - set(declared))
    if extra:
        raise ValueError(f"{cls.__name__} got unknown fields: {extra}.")
    kwargs: dict[str, Any] = {}
    for name, field in declared.items():
        if name not in data:
            from dataclasses import MISSING

            if field.default is not MISSING or field.default_factory is not MISSING:
                continue
            raise ValueError(f"{cls.__name__} missing field {name}.")
        kwargs[name] = _coerce(hints.get(name, Any), data[name], f"{cls.__name__}.{name}")
    return cls(**kwargs)


class CanonicalRecord:
    """Mixin providing deterministic serialization for frozen dataclasses."""

    def to_dict(self) -> dict[str, Any]:
        payload = to_plain(self)
        if not isinstance(payload, dict):
            raise TypeError(f"{type(self).__name__} did not serialize to an object.")
        return payload

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Any:
        return from_plain(cls, data)

    def canonical_json(self) -> str:
        return canonical_json(self.to_dict())

    def compute_sha256(self) -> str:
        return compute_sha256(self.to_dict())
