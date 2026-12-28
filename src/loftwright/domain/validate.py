"""Shared boundary checks for canonical domain records."""

from __future__ import annotations

import math
import re
from typing import Iterable

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
UTC_RE = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z$"
)


def require_finite(name: str, value: object) -> float:
    """Return ``value`` as float, rejecting bools, NaN, and infinities."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number, got {value!r}.")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number, got {value!r}.")
    return 0.0 if number == 0.0 else number


def require_positive(name: str, value: object) -> float:
    number = require_finite(name, value)
    if number <= 0.0:
        raise ValueError(f"{name} must be positive, got {number}.")
    return number


def require_non_negative(name: str, value: object) -> float:
    number = require_finite(name, value)
    if number < 0.0:
        raise ValueError(f"{name} must be non-negative, got {number}.")
    return number


def require_closed_open_unit(name: str, value: object) -> float:
    """Reject values outside (0, 1]."""
    number = require_finite(name, value)
    if number <= 0.0 or number > 1.0:
        raise ValueError(f"{name} must be in (0, 1], got {number}.")
    return number


def require_open_unit(name: str, value: object) -> float:
    """Reject values outside (0, 1)."""
    number = require_finite(name, value)
    if number <= 0.0 or number >= 1.0:
        raise ValueError(f"{name} must be in (0, 1), got {number}.")
    return number


def require_range(name: str, value: object, lo: float, hi: float, *, inclusive: bool = True) -> float:
    number = require_finite(name, value)
    if inclusive:
        ok = lo <= number <= hi
        bound = f"[{lo}, {hi}]"
    else:
        ok = lo < number < hi
        bound = f"({lo}, {hi})"
    if not ok:
        raise ValueError(f"{name} must be in {bound}, got {number}.")
    return number


def require_non_empty_str(name: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string.")
    if "\x00" in value:
        raise ValueError(f"{name} must not contain a NUL byte.")
    return value


def require_id(name: str, value: object) -> str:
    text = require_non_empty_str(name, value)
    if not ID_RE.fullmatch(text):
        raise ValueError(
            f"{name} must match {ID_RE.pattern} and must not contain path separators, got {text!r}."
        )
    return text


def require_sha256(name: str, value: object) -> str:
    if not isinstance(value, str) or not SHA256_RE.fullmatch(value):
        raise ValueError(f"{name} must be a lowercase 64-character SHA-256 hex digest.")
    return value


def require_utc(name: str, value: object) -> str:
    text = require_non_empty_str(name, value)
    if not UTC_RE.fullmatch(text):
        raise ValueError(f"{name} must be an ISO-8601 UTC timestamp ending in Z, got {text!r}.")
    return text


def require_relative_path(name: str, value: object) -> str:
    text = require_non_empty_str(name, value)
    if text.startswith(("/", "\\")) or (len(text) >= 2 and text[1] == ":"):
        raise ValueError(f"{name} must be a relative path, got {text!r}.")
    parts = text.replace("\\", "/").split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"{name} must not contain empty, '.', or '..' segments, got {text!r}.")
    if "\\" in text:
        raise ValueError(f"{name} must use POSIX separators, got {text!r}.")
    return text


def require_choice(name: str, value: object, allowed: Iterable[str]) -> str:
    allowed_set = frozenset(allowed)
    if not isinstance(value, str) or value not in allowed_set:
        raise ValueError(f"{name} must be one of {sorted(allowed_set)}, got {value!r}.")
    return value


def require_vec3(name: str, value: object) -> tuple[float, float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"{name} must be a length-3 coordinate triple.")
    return (
        require_finite(f"{name}[0]", value[0]),
        require_finite(f"{name}[1]", value[1]),
        require_finite(f"{name}[2]", value[2]),
    )
