"""Load and validate the Stage 0 precedents dataset.

Default files live in ``data/precedents/`` at the repository root. Custom
paths must be regular files: directories, symlink hops, and path escape
are rejected. JSON Schema is applied when ``jsonschema`` is installed;
structural checks and every domain invariant from the seed validator
always run so a minimal install still fails closed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping
import json
import math
import os
import re

from loftwright.precedents.models import (
    SCHEMA_VERSION,
    VESSEL_CLASSES,
    PrecedentVessel,
)

KG_PER_LONG_TON = 1016.0469088
M_PER_FT = 0.3048
SEAWATER_KG_M3 = 1025.0

VESSEL_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
SOURCE_TYPES = frozenset(
    {"builder_spec", "designer_spec", "class_rule", "open_dataset"}
)
CONFIDENCE_LEVELS = frozenset({"high", "medium"})
DISPLACEMENT_BASES = frozenset(
    {"lightship", "dry", "half_load", "full_load", "builder_stated"}
)
POWER_HULL_REGIMES = frozenset({"displacement", "semi_displacement", "planing"})
DIMENSION_KEYS = (
    "loa_m",
    "lwl_m",
    "beam_m",
    "bwl_m",
    "draft_m",
    "canoe_body_draft_m",
    "freeboard_mid_m",
)
SAIL_REQUIRED = (
    "sail_area_m2",
    "sail_area_basis",
    "i_m",
    "j_m",
    "p_m",
    "e_m",
    "keel_type",
    "rudder_type",
)
POWER_REQUIRED = (
    "hull_regime",
    "deadrise_transom_deg",
    "deadrise_mid_deg",
    "power_kw",
    "cruise_speed_kts",
    "max_speed_kts",
    "fuel_l",
    "range_nm",
)
PROVENANCE_REQUIRED = (
    "source_url",
    "source_name",
    "source_type",
    "retrieved_date",
    "confidence",
    "notes",
)
VESSEL_REQUIRED = (
    "id",
    "name",
    "designer",
    "builder",
    "year_introduced",
    "category",
    "subcategory",
    "hull_material",
    "dimensions",
    "mass",
    "sail",
    "power",
    "provenance",
    "extensions",
)


class PrecedentDatasetError(ValueError):
    """Raised when a precedents dataset path or payload is unusable."""


def default_dataset_path() -> Path:
    """Return ``data/precedents/seed_vessels.json`` from the repo or install."""
    return _precedents_dir() / "seed_vessels.json"


def default_schema_path() -> Path:
    """Return ``data/precedents/schema.json`` from the repo or install."""
    return _precedents_dir() / "schema.json"


def _precedents_dir() -> Path:
    candidates: list[Path] = []
    env_root = os.environ.get("LOFTWRIGHT_ROOT")
    if env_root:
        candidates.append(Path(env_root) / "data" / "precedents")
    here = Path(__file__).resolve()
    # Editable / checkout layout: <root>/src/loftwright/precedents/loader.py
    if len(here.parents) >= 4:
        candidates.append(here.parents[3] / "data" / "precedents")
    candidates.append(Path.cwd() / "data" / "precedents")
    seen: set[Path] = set()
    for directory in candidates:
        resolved = directory if directory.is_absolute() else directory.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        dataset = resolved / "seed_vessels.json"
        schema = resolved / "schema.json"
        if dataset.is_file() and schema.is_file():
            return resolved
    raise PrecedentDatasetError(
        "could not locate data/precedents/seed_vessels.json and schema.json."
    )


def _reject_unsafe_path(path: Path, *, label: str) -> Path:
    if "\x00" in str(path):
        raise PrecedentDatasetError(f"{label} contains a NUL byte.")
    current = path if path.is_absolute() else Path.cwd() / path
    hops: list[Path] = []
    probe = current
    while True:
        hops.append(probe)
        if probe.parent == probe:
            break
        probe = probe.parent
    for hop in reversed(hops):
        if hop.is_symlink():
            raise PrecedentDatasetError(f"{label} must not use a symlink: {hop}.")
    if current.is_symlink():
        raise PrecedentDatasetError(f"{label} must not be a symlink: {current}.")
    if current.is_dir():
        raise PrecedentDatasetError(f"{label} is a directory, not a regular file: {current}.")
    if not current.exists():
        raise PrecedentDatasetError(f"{label} was not found: {current}.")
    if not current.is_file():
        raise PrecedentDatasetError(f"{label} is not a regular file: {current}.")
    resolved = current.resolve()
    if resolved.is_symlink() or not resolved.is_file():
        raise PrecedentDatasetError(f"{label} is not a regular file: {current}.")
    return resolved


def _read_json(path: Path, *, label: str) -> Any:
    safe = _reject_unsafe_path(path, label=label)
    try:
        text = safe.read_text(encoding="utf-8")
    except OSError as exc:
        raise PrecedentDatasetError(f"could not read {label}: {exc}") from exc
    try:
        return json.loads(text, parse_constant=_reject_json_constant)
    except json.JSONDecodeError as exc:
        raise PrecedentDatasetError(f"{label} is not valid JSON: {exc}") from exc


def _reject_json_constant(name: str) -> None:
    raise PrecedentDatasetError(f"JSON constant {name} is not allowed.")


def validate_dataset(data: object, schema: object) -> list[str]:
    """Return schema and domain errors. An empty list means the dataset is valid."""
    errors: list[str] = []
    if not isinstance(schema, Mapping):
        errors.append("[schema] schema must be an object")
        schema_map: Mapping[str, Any] = {}
    else:
        schema_map = schema
    if not isinstance(data, Mapping):
        errors.append("[schema] dataset must be an object")
        return errors

    errors.extend(_jsonschema_errors(data, schema_map))
    errors.extend(_structural_errors(data))
    errors.extend(_domain_errors(data))
    return errors


def _jsonschema_errors(data: Mapping[str, Any], schema: Mapping[str, Any]) -> list[str]:
    try:
        import jsonschema
    except ImportError:
        return []
    errors: list[str] = []
    try:
        validator_cls = jsonschema.validators.validator_for(schema)
        validator_cls.check_schema(schema)
        validator = validator_cls(schema)
        for err in sorted(validator.iter_errors(data), key=lambda item: list(item.path)):
            loc = ".".join(str(part) for part in err.path) or "<root>"
            errors.append(f"[schema] {loc}: {err.message}")
    except Exception as exc:  # jsonschema.SchemaError and unexpected validator failures
        errors.append(f"[schema] {exc}")
    return errors


def _structural_errors(data: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    version = data.get("schema_version")
    if version != SCHEMA_VERSION:
        errors.append(
            f"[schema] schema_version must be {SCHEMA_VERSION!r}, got {version!r}"
        )
    vessels = data.get("vessels")
    if not isinstance(vessels, list):
        errors.append("[schema] vessels must be an array")
        return errors
    for index, vessel in enumerate(vessels):
        loc = f"vessels[{index}]"
        if not isinstance(vessel, Mapping):
            errors.append(f"[schema] {loc} must be an object")
            continue
        for key in VESSEL_REQUIRED:
            if key not in vessel:
                errors.append(f"[schema] {loc}: missing {key}")
        vid = vessel.get("id")
        if not isinstance(vid, str) or not VESSEL_ID_RE.fullmatch(vid):
            errors.append(f"[schema] {loc}: invalid id {vid!r}")
        name = vessel.get("name")
        if not isinstance(name, str) or not name:
            errors.append(f"[schema] {loc}: name must be a non-empty string")
        for optional_str in ("designer", "builder", "hull_material"):
            value = vessel.get(optional_str)
            if value is not None and (not isinstance(value, str) or not value):
                errors.append(f"[schema] {loc}: {optional_str} must be a non-empty string or null")
        year = vessel.get("year_introduced")
        if year is not None and (isinstance(year, bool) or not isinstance(year, int) or year < 1800 or year > 2100):
            errors.append(f"[schema] {loc}: year_introduced must be an integer in 1800..2100 or null")
        category = vessel.get("category")
        if category not in VESSEL_CLASSES:
            errors.append(f"[schema] {loc}: unknown class {category!r}")
        subcategory = vessel.get("subcategory")
        if not isinstance(subcategory, str) or not subcategory:
            errors.append(f"[schema] {loc}: subcategory must be a non-empty string")
        errors.extend(_dimensions_structure(loc, vessel.get("dimensions")))
        errors.extend(_mass_structure(loc, vessel.get("mass")))
        errors.extend(_coefficients_structure(loc, vessel.get("coefficients")))
        errors.extend(_sail_structure(loc, vessel.get("sail"), category))
        errors.extend(_power_structure(loc, vessel.get("power"), category))
        errors.extend(_provenance_structure(loc, vessel.get("provenance")))
        if "extensions" in vessel and not isinstance(vessel.get("extensions"), Mapping):
            errors.append(f"[schema] {loc}: extensions must be an object")
    return errors


def _optional_number(loc: str, name: str, value: object, *, exclusive_min: float | None = None, minimum: float | None = None, maximum: float | None = None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return [f"[schema] {loc}: {name} must be a number or null"]
    number = float(value)
    if not math.isfinite(number):
        return [f"[sanity] {loc}: {name} is not finite ({value!r})"]
    errors: list[str] = []
    if exclusive_min is not None and number <= exclusive_min:
        errors.append(f"[schema] {loc}: {name} must be > {exclusive_min}")
    if minimum is not None and number < minimum:
        errors.append(f"[schema] {loc}: {name} must be >= {minimum}")
    if maximum is not None and number > maximum:
        errors.append(f"[schema] {loc}: {name} must be <= {maximum}")
    return errors


def _dimensions_structure(loc: str, dimensions: object) -> list[str]:
    if not isinstance(dimensions, Mapping):
        return [f"[schema] {loc}: dimensions must be an object"]
    errors: list[str] = []
    for key in DIMENSION_KEYS:
        if key not in dimensions:
            errors.append(f"[schema] {loc}: dimensions missing {key}")
        else:
            errors.extend(_optional_number(f"{loc}.dimensions", key, dimensions.get(key), exclusive_min=0.0))
    if "hull_length_m" in dimensions:
        errors.extend(
            _optional_number(f"{loc}.dimensions", "hull_length_m", dimensions.get("hull_length_m"), exclusive_min=0.0)
        )
    return errors


def _mass_structure(loc: str, mass: object) -> list[str]:
    if not isinstance(mass, Mapping):
        return [f"[schema] {loc}: mass must be an object"]
    errors: list[str] = []
    for key in ("displacement_kg", "displacement_basis", "ballast_kg"):
        if key not in mass:
            errors.append(f"[schema] {loc}: mass missing {key}")
    errors.extend(_optional_number(f"{loc}.mass", "displacement_kg", mass.get("displacement_kg"), exclusive_min=0.0))
    errors.extend(_optional_number(f"{loc}.mass", "ballast_kg", mass.get("ballast_kg"), minimum=0.0))
    basis = mass.get("displacement_basis")
    if basis is not None and basis not in DISPLACEMENT_BASES:
        errors.append(f"[schema] {loc}: invalid displacement_basis {basis!r}")
    return errors


def _coefficients_structure(loc: str, coefficients: object) -> list[str]:
    if coefficients is None:
        return []
    if not isinstance(coefficients, Mapping):
        return [f"[schema] {loc}: coefficients must be an object or null"]
    errors: list[str] = []
    for key in ("cb", "cp", "cm", "cwp"):
        if key in coefficients:
            errors.extend(
                _optional_number(
                    f"{loc}.coefficients",
                    key,
                    coefficients.get(key),
                    exclusive_min=0.0,
                    maximum=1.0,
                )
            )
    if "lcb_pct_lwl" in coefficients:
        errors.extend(
            _optional_number(
                f"{loc}.coefficients",
                "lcb_pct_lwl",
                coefficients.get("lcb_pct_lwl"),
                minimum=-100.0,
                maximum=100.0,
            )
        )
    return errors


def _sail_structure(loc: str, sail: object, category: object) -> list[str]:
    if category == "powerboat":
        return []
    if sail is None:
        return []
    if not isinstance(sail, Mapping):
        return [f"[schema] {loc}: sail must be an object or null"]
    errors: list[str] = []
    for key in SAIL_REQUIRED:
        if key not in sail:
            errors.append(f"[schema] {loc}: sail missing {key}")
    for key in ("sail_area_m2", "i_m", "j_m", "p_m", "e_m"):
        if key in sail:
            errors.extend(_optional_number(f"{loc}.sail", key, sail.get(key), exclusive_min=0.0))
    for key in ("sail_area_basis", "keel_type", "rudder_type"):
        value = sail.get(key)
        if value is not None and (not isinstance(value, str) or not value):
            errors.append(f"[schema] {loc}: sail.{key} must be a non-empty string or null")
    return errors


def _power_structure(loc: str, power: object, category: object) -> list[str]:
    if category != "powerboat":
        return []
    if power is None:
        return []
    if not isinstance(power, Mapping):
        return [f"[schema] {loc}: power must be an object or null"]
    errors: list[str] = []
    for key in POWER_REQUIRED:
        if key not in power:
            errors.append(f"[schema] {loc}: power missing {key}")
    regime = power.get("hull_regime")
    if regime not in POWER_HULL_REGIMES:
        errors.append(f"[schema] {loc}: invalid hull_regime {regime!r}")
    for key in ("deadrise_transom_deg", "deadrise_mid_deg"):
        if key in power:
            errors.extend(
                _optional_number(f"{loc}.power", key, power.get(key), minimum=0.0, maximum=60.0)
            )
    for key in ("power_kw", "cruise_speed_kts", "max_speed_kts", "fuel_l", "range_nm"):
        if key in power:
            errors.extend(_optional_number(f"{loc}.power", key, power.get(key), exclusive_min=0.0))
    return errors


def _provenance_structure(loc: str, provenance: object) -> list[str]:
    if not isinstance(provenance, Mapping):
        return [f"[schema] {loc}: provenance must be an object"]
    errors: list[str] = []
    for key in PROVENANCE_REQUIRED:
        if key not in provenance:
            errors.append(f"[schema] {loc}: provenance missing {key}")
    source_name = provenance.get("source_name")
    if source_name is not None and (not isinstance(source_name, str) or not source_name):
        errors.append(f"[schema] {loc}: provenance.source_name must be a non-empty string")
    source_type = provenance.get("source_type")
    if source_type is not None and source_type not in SOURCE_TYPES:
        errors.append(f"[schema] {loc}: invalid source_type {source_type!r}")
    retrieved = provenance.get("retrieved_date")
    if retrieved is not None and (not isinstance(retrieved, str) or not DATE_RE.fullmatch(retrieved)):
        errors.append(f"[schema] {loc}: retrieved_date must be YYYY-MM-DD")
    confidence = provenance.get("confidence")
    if confidence is not None and confidence not in CONFIDENCE_LEVELS:
        errors.append(f"[schema] {loc}: invalid confidence {confidence!r}")
    notes = provenance.get("notes")
    if notes is not None and not isinstance(notes, str):
        errors.append(f"[schema] {loc}: provenance.notes must be a string or null")
    additional = provenance.get("additional_sources")
    if additional is not None:
        if not isinstance(additional, list):
            errors.append(f"[schema] {loc}: additional_sources must be an array")
        else:
            for index, item in enumerate(additional):
                if not isinstance(item, Mapping):
                    errors.append(f"[schema] {loc}: additional_sources[{index}] must be an object")
                    continue
                url = (item.get("source_url") or "")
                if not isinstance(url, str) or not (url.startswith("https://") or url.startswith("http://")):
                    errors.append(
                        f"[sanity] {loc}: additional_sources[{index}] invalid or empty source_url={url!r}"
                    )
    return errors


def _finite_or_none(value: object) -> float | None:
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def _domain_errors(data: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    vessels = data.get("vessels")
    if not isinstance(vessels, list):
        return errors
    seen_ids: set[str] = set()
    for index, vessel in enumerate(vessels):
        if not isinstance(vessel, Mapping):
            continue
        vid = vessel.get("id", f"<index {index}>")
        if not isinstance(vid, str):
            vid = f"<index {index}>"
        if vid in seen_ids:
            errors.append(f"[sanity] duplicate id: {vid}")
        seen_ids.add(vid)

        category = vessel.get("category")
        dims = vessel.get("dimensions") if isinstance(vessel.get("dimensions"), Mapping) else {}
        mass = vessel.get("mass") if isinstance(vessel.get("mass"), Mapping) else {}
        sail = vessel.get("sail")
        power = vessel.get("power")
        prov = vessel.get("provenance") if isinstance(vessel.get("provenance"), Mapping) else {}

        src_url = (prov.get("source_url") or "")
        if not isinstance(src_url, str):
            src_url = ""
        src_url = src_url.strip()
        if not (src_url.startswith("https://") or src_url.startswith("http://")):
            errors.append(f"[sanity] {vid}: invalid or empty source_url={src_url!r}")

        if category == "powerboat":
            if power is None:
                errors.append(f"[sanity] {vid}: powerboat missing power block")
            if sail is not None:
                errors.append(f"[sanity] {vid}: powerboat has non-null sail block")
        elif category in VESSEL_CLASSES:
            if sail is None:
                errors.append(f"[sanity] {vid}: sailing vessel missing sail block")
            if power is not None:
                errors.append(f"[sanity] {vid}: sailing vessel has non-null power block")

        loa = _finite_or_none(dims.get("loa_m")) if isinstance(dims, Mapping) else None
        hull_len = _finite_or_none(dims.get("hull_length_m")) if isinstance(dims, Mapping) else None
        lwl = _finite_or_none(dims.get("lwl_m")) if isinstance(dims, Mapping) else None
        beam = _finite_or_none(dims.get("beam_m")) if isinstance(dims, Mapping) else None
        bwl = _finite_or_none(dims.get("bwl_m")) if isinstance(dims, Mapping) else None
        draft = dims.get("draft_m") if isinstance(dims, Mapping) else None

        if loa is not None and lwl is not None and lwl > loa:
            errors.append(f"[sanity] {vid}: lwl_m ({lwl}) > loa_m ({loa})")
        if loa is None and hull_len is not None and lwl is not None and lwl > hull_len:
            errors.append(f"[sanity] {vid}: lwl_m ({lwl}) > hull_length_m ({hull_len})")
        if beam is not None and bwl is not None and bwl > beam:
            errors.append(f"[sanity] {vid}: bwl_m ({bwl}) > beam_m ({beam})")
        if beam is not None and loa is not None and beam >= loa:
            errors.append(f"[sanity] {vid}: beam_m ({beam}) >= loa_m ({loa})")
        if draft is not None:
            if isinstance(draft, bool) or not isinstance(draft, (int, float)) or not math.isfinite(float(draft)):
                errors.append(f"[sanity] {vid}: non-finite draft_m ({draft!r})")
            elif float(draft) <= 0:
                errors.append(f"[sanity] {vid}: non-positive draft_m ({draft})")

        disp_raw = mass.get("displacement_kg") if isinstance(mass, Mapping) else None
        ballast_raw = mass.get("ballast_kg") if isinstance(mass, Mapping) else None
        disp = _finite_or_none(disp_raw)
        ballast = _finite_or_none(ballast_raw)
        if disp_raw is not None and disp is None:
            errors.append(f"[sanity] {vid}: non-finite displacement_kg ({disp_raw!r})")
        if disp is not None and disp <= 0:
            errors.append(f"[sanity] {vid}: non-positive displacement_kg ({disp})")
        if ballast is not None and disp is not None:
            if ballast < 0 or ballast >= disp:
                errors.append(
                    f"[sanity] {vid}: ballast_kg ({ballast}) must satisfy 0 <= ballast < displacement_kg ({disp})"
                )

        if disp is not None and lwl is not None:
            lwl_ft = lwl / M_PER_FT
            dl = (disp / KG_PER_LONG_TON) / ((0.01 * lwl_ft) ** 3)
            if not math.isfinite(dl) or dl <= 0:
                errors.append(f"[sanity] {vid}: invalid D/L ({dl})")

        if isinstance(sail, Mapping) and disp is not None and sail.get("sail_area_m2") is not None:
            sail_area = _finite_or_none(sail.get("sail_area_m2"))
            if sail_area is not None:
                vol_m3 = disp / SEAWATER_KG_M3
                sad = sail_area / (vol_m3 ** (2.0 / 3.0))
                if not math.isfinite(sad) or sad <= 0:
                    errors.append(f"[sanity] {vid}: invalid SA/D ({sad})")

        if lwl is not None and beam is not None:
            lwl_beam = lwl / beam
            if not math.isfinite(lwl_beam) or lwl_beam <= 0:
                errors.append(f"[sanity] {vid}: invalid LWL/Beam ({lwl_beam})")

        if isinstance(power, Mapping) and lwl is not None:
            lwl_ft = lwl / M_PER_FT
            for sp_key, label in (("cruise_speed_kts", "SLR_cruise"), ("max_speed_kts", "SLR_max")):
                sp = _finite_or_none(power.get(sp_key))
                if power.get(sp_key) is not None and sp is None:
                    errors.append(f"[sanity] {vid}: non-finite {sp_key}")
                elif sp is not None:
                    slr = sp / math.sqrt(lwl_ft)
                    if not math.isfinite(slr) or slr <= 0:
                        errors.append(f"[sanity] {vid}: invalid {label} ({slr})")

        _collect_nonfinite(vid, vessel, errors)
    return errors


def _collect_nonfinite(vid: str, value: object, errors: list[str], path: str = "") -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            child = f"{path}.{key}" if path else str(key)
            _collect_nonfinite(vid, item, errors, child)
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _collect_nonfinite(vid, item, errors, f"{path}[{index}]")
        return
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return
    if isinstance(value, (int, float)) and not math.isfinite(float(value)):
        errors.append(f"[sanity] {vid}: non-finite number at {path} ({value!r})")


def vessel_from_record(record: Mapping[str, Any]) -> PrecedentVessel:
    """Build a ``PrecedentVessel`` from one validated dataset record."""
    coefficients = record.get("coefficients")
    sail = record.get("sail")
    power = record.get("power")
    extensions = record.get("extensions") or {}
    return PrecedentVessel(
        vessel_id=str(record["id"]),
        name=str(record["name"]),
        designer=record.get("designer") if isinstance(record.get("designer"), str) else None,
        builder=record.get("builder") if isinstance(record.get("builder"), str) else None,
        year_introduced=record.get("year_introduced") if isinstance(record.get("year_introduced"), int) else None,
        vessel_class=str(record["category"]),
        subcategory=str(record["subcategory"]),
        hull_material=record.get("hull_material") if isinstance(record.get("hull_material"), str) else None,
        dimensions=dict(record.get("dimensions") or {}),
        mass=dict(record.get("mass") or {}),
        coefficients=dict(coefficients) if isinstance(coefficients, Mapping) else None,
        sail=dict(sail) if isinstance(sail, Mapping) else None,
        power=dict(power) if isinstance(power, Mapping) else None,
        provenance=dict(record.get("provenance") or {}),
        extensions=dict(extensions) if isinstance(extensions, Mapping) else {},
        record=dict(record),
    )


def load_precedents(
    dataset_path: str | os.PathLike[str] | None = None,
    *,
    validate: bool = True,
    schema_path: str | os.PathLike[str] | None = None,
) -> tuple[PrecedentVessel, ...]:
    """Load precedent vessels from the default seed or a custom JSON file."""
    custom = dataset_path is not None
    path = Path(dataset_path) if custom else default_dataset_path()
    data = _read_json(path, label="dataset path")
    schema_file = Path(schema_path) if schema_path is not None else default_schema_path()
    schema = _read_json(schema_file, label="schema path")
    if validate:
        errors = validate_dataset(data, schema)
        if errors:
            preview = "; ".join(errors[:8])
            extra = "" if len(errors) <= 8 else f" ({len(errors)} errors)"
            raise PrecedentDatasetError(f"precedent dataset failed validation: {preview}{extra}")
    if not isinstance(data, Mapping) or not isinstance(data.get("vessels"), list):
        raise PrecedentDatasetError("precedent dataset must contain a vessels array.")
    vessels = []
    for index, record in enumerate(data["vessels"]):
        if not isinstance(record, Mapping):
            raise PrecedentDatasetError(f"vessels[{index}] must be an object.")
        vessels.append(vessel_from_record(record))
    return tuple(vessels)
