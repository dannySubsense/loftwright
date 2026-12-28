"""Load and validate the Stage 0 precedents dataset."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping
import json
import math
import os
import re

from loftwright.precedents.models import (
    POWERBOAT_HULL_TYPES,
    VESSEL_CLASSES,
    PrecedentVessel,
)

SCHEMA_VERSION = "1.0"
DATASET_FILENAME = "seed_vessels.json"
SCHEMA_FILENAME = "schema.json"
VESSEL_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SOURCE_URL_RE = re.compile(r"^https?://")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

KG_PER_LONG_TON = 1016.0469088
M_PER_FT = 0.3048
SEAWATER_KG_M3 = 1025.0

DIMENSION_KEYS = (
    "loa_m",
    "lwl_m",
    "beam_m",
    "bwl_m",
    "draft_m",
    "canoe_body_draft_m",
    "freeboard_mid_m",
    "hull_length_m",
)
REQUIRED_DIMENSION_KEYS = (
    "loa_m",
    "lwl_m",
    "beam_m",
    "bwl_m",
    "draft_m",
    "canoe_body_draft_m",
    "freeboard_mid_m",
)
SAIL_NUMERIC_KEYS = ("sail_area_m2", "i_m", "j_m", "p_m", "e_m")
POWER_NUMERIC_KEYS = (
    "deadrise_transom_deg",
    "deadrise_mid_deg",
    "power_kw",
    "cruise_speed_kts",
    "max_speed_kts",
    "fuel_l",
    "range_nm",
)
COEFFICIENT_UNIT_KEYS = ("cb", "cp", "cm", "cwp")
SOURCE_TYPES = ("builder_spec", "designer_spec", "class_rule", "open_dataset")
CONFIDENCE_LEVELS = ("high", "medium")
DISPLACEMENT_BASES = (
    "lightship",
    "dry",
    "half_load",
    "full_load",
    "builder_stated",
    None,
)


class PrecedentsError(ValueError):
    """Raised when a precedents path, payload, or query is invalid."""


def _package_file() -> Path:
    return Path(__file__).resolve()


def _candidate_data_dirs() -> list[Path]:
    dirs: list[Path] = []
    env_root = os.environ.get("LOFTWRIGHT_ROOT")
    if env_root:
        dirs.append(Path(env_root) / "data" / "precedents")
    here = _package_file()
    for parent in here.parents:
        dirs.append(parent / "data" / "precedents")
    dirs.append(Path.cwd() / "data" / "precedents")
    unique: list[Path] = []
    seen: set[str] = set()
    for item in dirs:
        key = str(item)
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def _first_existing_data_dir() -> Path:
    for directory in _candidate_data_dirs():
        dataset = directory / DATASET_FILENAME
        schema = directory / SCHEMA_FILENAME
        if dataset.is_file() and schema.is_file():
            return directory
    raise PrecedentsError(
        "could not locate data/precedents/seed_vessels.json from the repository "
        "checkout or editable install."
    )


def default_dataset_path() -> Path:
    """Return ``data/precedents/seed_vessels.json`` for checkout or editable install."""
    return _first_existing_data_dir() / DATASET_FILENAME


def default_schema_path() -> Path:
    """Return ``data/precedents/schema.json`` for checkout or editable install."""
    return _first_existing_data_dir() / SCHEMA_FILENAME


def require_regular_file(path: str | os.PathLike[str], *, label: str) -> Path:
    """Return ``path`` if it is a regular file and not a symlink or directory."""
    candidate = Path(path)
    _reject_symlink_hops(candidate, label)
    if candidate.is_symlink():
        raise PrecedentsError(f"{label} must not be a symlink: {candidate}.")
    if candidate.is_dir():
        raise PrecedentsError(f"{label} must be a regular file, not a directory: {candidate}.")
    if not candidate.exists():
        raise PrecedentsError(f"{label} was not found: {candidate}.")
    if not candidate.is_file() or candidate.is_symlink():
        raise PrecedentsError(f"{label} must be a regular file: {candidate}.")
    return candidate


def _reject_symlink_hops(path: Path, label: str) -> None:
    current = path
    seen: set[str] = set()
    while True:
        marker = str(current)
        if marker in seen:
            break
        seen.add(marker)
        if current.is_symlink():
            raise PrecedentsError(f"{label} must not be a symlink: {path}.")
        parent = current.parent
        if parent == current:
            break
        current = parent


def _read_json(path: Path, *, label: str) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PrecedentsError(f"{label} could not be read: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise PrecedentsError(f"{label} is not valid JSON: {exc}") from exc


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _finite_number(value: object) -> bool:
    return _is_number(value) and math.isfinite(float(value))


def _walk_nonfinite(value: object, path: str, errors: list[str]) -> None:
    if isinstance(value, float) and not math.isfinite(value):
        errors.append(f"[sanity] {path}: non-finite number {value!r}")
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            child = f"{path}.{key}" if path else str(key)
            _walk_nonfinite(item, child, errors)
        return
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _walk_nonfinite(item, f"{path}[{index}]", errors)


def _schema_errors_with_jsonschema(data: object, schema: Mapping[str, Any]) -> list[str] | None:
    try:
        import jsonschema
    except ImportError:
        return None
    errors: list[str] = []
    try:
        validator_cls = jsonschema.validators.validator_for(schema)
        validator_cls.check_schema(schema)
        validator = validator_cls(schema)
        for err in sorted(validator.iter_errors(data), key=lambda item: list(item.path)):
            loc = ".".join(str(part) for part in err.path) or "<root>"
            errors.append(f"[schema] {loc}: {err.message}")
    except jsonschema.exceptions.SchemaError as exc:
        errors.append(f"[schema] invalid schema: {exc.message}")
    return errors


def _require_mapping(value: object, path: str, errors: list[str]) -> Mapping[str, Any] | None:
    if not isinstance(value, Mapping):
        errors.append(f"[schema] {path}: expected object")
        return None
    return value


def _structural_schema_errors(data: object, schema: Mapping[str, Any]) -> list[str]:
    """Strict fallback when ``jsonschema`` is not installed."""
    errors: list[str] = []
    if schema.get("properties", {}).get("schema_version", {}).get("const") != SCHEMA_VERSION:
        errors.append("[schema] schema.json is not the expected 1.0 contract")
    root = _require_mapping(data, "<root>", errors)
    if root is None:
        return errors
    if root.get("schema_version") != SCHEMA_VERSION:
        errors.append(
            f"[schema] schema_version: expected {SCHEMA_VERSION!r}, got {root.get('schema_version')!r}"
        )
    vessels = root.get("vessels")
    if not isinstance(vessels, list):
        errors.append("[schema] vessels: expected array")
        return errors
    required = (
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
    for index, vessel in enumerate(vessels):
        prefix = f"vessels[{index}]"
        item = _require_mapping(vessel, prefix, errors)
        if item is None:
            continue
        for key in required:
            if key not in item:
                errors.append(f"[schema] {prefix}: missing {key}")
        vessel_id = item.get("id")
        if not isinstance(vessel_id, str) or not VESSEL_ID_RE.fullmatch(vessel_id):
            errors.append(f"[schema] {prefix}.id: invalid vessel id {vessel_id!r}")
        if not isinstance(item.get("name"), str) or not str(item.get("name")).strip():
            errors.append(f"[schema] {prefix}.name: expected non-empty string")
        if item.get("category") not in VESSEL_CLASSES:
            errors.append(f"[schema] {prefix}.category: unknown class {item.get('category')!r}")
        dims = _require_mapping(item.get("dimensions"), f"{prefix}.dimensions", errors)
        if dims is not None:
            for key in REQUIRED_DIMENSION_KEYS:
                if key not in dims:
                    errors.append(f"[schema] {prefix}.dimensions: missing {key}")
        mass = _require_mapping(item.get("mass"), f"{prefix}.mass", errors)
        if mass is not None:
            for key in ("displacement_kg", "displacement_basis", "ballast_kg"):
                if key not in mass:
                    errors.append(f"[schema] {prefix}.mass: missing {key}")
        provenance = _require_mapping(item.get("provenance"), f"{prefix}.provenance", errors)
        if provenance is not None:
            for key in (
                "source_url",
                "source_name",
                "source_type",
                "retrieved_date",
                "confidence",
                "notes",
            ):
                if key not in provenance:
                    errors.append(f"[schema] {prefix}.provenance: missing {key}")
        category = item.get("category")
        if category == "powerboat":
            if not isinstance(item.get("power"), Mapping):
                errors.append(f"[schema] {prefix}.power: powerboat requires a power object")
            if item.get("sail") is not None:
                errors.append(f"[schema] {prefix}.sail: powerboat sail must be null")
        elif category in VESSEL_CLASSES:
            if not isinstance(item.get("sail"), Mapping):
                errors.append(f"[schema] {prefix}.sail: sailing vessel requires a sail object")
    return errors


def _check_optional_positive(value: object, path: str, errors: list[str]) -> float | None:
    if value is None:
        return None
    if not _finite_number(value):
        errors.append(f"[sanity] {path}: expected a finite number, got {value!r}")
        return None
    number = float(value)
    if number <= 0.0:
        errors.append(f"[sanity] {path}: non-positive value ({number})")
        return None
    return number


def _check_optional_finite(value: object, path: str, errors: list[str]) -> float | None:
    if value is None:
        return None
    if not _finite_number(value):
        errors.append(f"[sanity] {path}: expected a finite number, got {value!r}")
        return None
    return float(value)


def _provenance_errors(vid: str, provenance: object, errors: list[str]) -> None:
    if not isinstance(provenance, Mapping):
        errors.append(f"[sanity] {vid}: missing provenance object")
        return
    src_url = provenance.get("source_url")
    url_text = src_url.strip() if isinstance(src_url, str) else ""
    if not SOURCE_URL_RE.match(url_text):
        errors.append(f"[sanity] {vid}: invalid or empty source_url={src_url!r}")
    source_name = provenance.get("source_name")
    if not isinstance(source_name, str) or not source_name.strip():
        errors.append(f"[sanity] {vid}: empty provenance source_name")
    if provenance.get("source_type") not in SOURCE_TYPES:
        errors.append(f"[sanity] {vid}: unknown source_type {provenance.get('source_type')!r}")
    retrieved = provenance.get("retrieved_date")
    if not isinstance(retrieved, str) or not DATE_RE.fullmatch(retrieved):
        errors.append(f"[sanity] {vid}: invalid retrieved_date {retrieved!r}")
    if provenance.get("confidence") not in CONFIDENCE_LEVELS:
        errors.append(f"[sanity] {vid}: unknown confidence {provenance.get('confidence')!r}")
    extra = provenance.get("additional_sources")
    if extra is None:
        return
    if not isinstance(extra, list):
        errors.append(f"[sanity] {vid}: additional_sources must be an array")
        return
    for index, source in enumerate(extra):
        if not isinstance(source, Mapping):
            errors.append(f"[sanity] {vid}: additional_sources[{index}] must be an object")
            continue
        extra_url = source.get("source_url")
        extra_text = extra_url.strip() if isinstance(extra_url, str) else ""
        if not SOURCE_URL_RE.match(extra_text):
            errors.append(
                f"[sanity] {vid}: additional_sources[{index}] invalid or empty source_url={extra_url!r}"
            )


def _domain_errors(data: object) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, Mapping):
        errors.append("[sanity] dataset root must be an object")
        return errors
    if data.get("schema_version") != SCHEMA_VERSION:
        errors.append(
            f"[sanity] schema_version must be {SCHEMA_VERSION!r}, got {data.get('schema_version')!r}"
        )
    vessels = data.get("vessels")
    if not isinstance(vessels, list):
        errors.append("[sanity] vessels must be an array")
        return errors

    _walk_nonfinite(data, "dataset", errors)
    seen_ids: set[str] = set()

    for index, vessel in enumerate(vessels):
        if not isinstance(vessel, Mapping):
            errors.append(f"[sanity] vessels[{index}] must be an object")
            continue
        vid = vessel.get("id")
        if not isinstance(vid, str) or not vid:
            vid = f"<index {index}>"
            errors.append(f"[sanity] vessels[{index}]: missing vessel_id")
        elif vid in seen_ids:
            errors.append(f"[sanity] duplicate vessel_id: {vid}")
        else:
            seen_ids.add(vid)

        category = vessel.get("category")
        if category not in VESSEL_CLASSES:
            errors.append(f"[sanity] {vid}: unknown class {category!r}")
        subcategory = vessel.get("subcategory")
        if not isinstance(subcategory, str) or not subcategory.strip():
            errors.append(f"[sanity] {vid}: empty subtype/subcategory")

        dims = vessel.get("dimensions") if isinstance(vessel.get("dimensions"), Mapping) else {}
        mass = vessel.get("mass") if isinstance(vessel.get("mass"), Mapping) else {}
        sail = vessel.get("sail")
        power = vessel.get("power")
        coefficients = vessel.get("coefficients")

        _provenance_errors(str(vid), vessel.get("provenance"), errors)

        if category == "powerboat":
            if not isinstance(power, Mapping):
                errors.append(f"[sanity] {vid}: powerboat missing power block")
            elif power.get("hull_regime") not in POWERBOAT_HULL_TYPES:
                errors.append(
                    f"[sanity] {vid}: unknown powerboat hull type {power.get('hull_regime')!r}"
                )
            if sail is not None:
                errors.append(f"[sanity] {vid}: powerboat has non-null sail block")
        elif category in VESSEL_CLASSES:
            if not isinstance(sail, Mapping):
                errors.append(f"[sanity] {vid}: sailing vessel missing sail block")
            if power is not None:
                errors.append(f"[sanity] {vid}: sailing vessel has non-null power block")

        loa = _check_optional_positive(dims.get("loa_m"), f"{vid}.dimensions.loa_m", errors)
        hull_len = _check_optional_positive(
            dims.get("hull_length_m"), f"{vid}.dimensions.hull_length_m", errors
        )
        lwl = _check_optional_positive(dims.get("lwl_m"), f"{vid}.dimensions.lwl_m", errors)
        beam = _check_optional_positive(dims.get("beam_m"), f"{vid}.dimensions.beam_m", errors)
        bwl = _check_optional_positive(dims.get("bwl_m"), f"{vid}.dimensions.bwl_m", errors)
        draft = dims.get("draft_m")
        if draft is not None:
            draft_value = _check_optional_finite(draft, f"{vid}.dimensions.draft_m", errors)
            if draft_value is not None and draft_value <= 0.0:
                errors.append(f"[sanity] {vid}: non-positive draft_m ({draft_value})")
        for key in ("canoe_body_draft_m", "freeboard_mid_m"):
            _check_optional_positive(dims.get(key), f"{vid}.dimensions.{key}", errors)

        if loa is not None and lwl is not None and lwl > loa:
            errors.append(f"[sanity] {vid}: lwl_m ({lwl}) > loa_m ({loa})")
        if loa is None and hull_len is not None and lwl is not None and lwl > hull_len:
            errors.append(f"[sanity] {vid}: lwl_m ({lwl}) > hull_length_m ({hull_len})")
        if beam is not None and bwl is not None and bwl > beam:
            errors.append(f"[sanity] {vid}: bwl_m ({bwl}) > beam_m ({beam})")
        if beam is not None and loa is not None and beam >= loa:
            errors.append(f"[sanity] {vid}: beam_m ({beam}) >= loa_m ({loa})")

        disp = mass.get("displacement_kg")
        ballast = mass.get("ballast_kg")
        disp_value = None
        if disp is not None:
            disp_value = _check_optional_finite(disp, f"{vid}.mass.displacement_kg", errors)
            if disp_value is not None and disp_value <= 0.0:
                errors.append(f"[sanity] {vid}: non-positive displacement_kg ({disp_value})")
        if mass.get("displacement_basis") not in DISPLACEMENT_BASES:
            errors.append(
                f"[sanity] {vid}: unknown displacement_basis {mass.get('displacement_basis')!r}"
            )
        ballast_value = None
        if ballast is not None:
            ballast_value = _check_optional_finite(ballast, f"{vid}.mass.ballast_kg", errors)
        if ballast_value is not None and disp_value is not None:
            if ballast_value < 0.0 or ballast_value >= disp_value:
                errors.append(
                    f"[sanity] {vid}: ballast_kg ({ballast_value}) must satisfy "
                    f"0 <= ballast < displacement_kg ({disp_value})"
                )

        if isinstance(coefficients, Mapping):
            for key in COEFFICIENT_UNIT_KEYS:
                value = coefficients.get(key)
                number = _check_optional_finite(value, f"{vid}.coefficients.{key}", errors)
                if number is not None and not (0.0 < number <= 1.0):
                    errors.append(f"[sanity] {vid}: {key} ({number}) must lie in (0, 1]")
            lcb = _check_optional_finite(
                coefficients.get("lcb_pct_lwl"), f"{vid}.coefficients.lcb_pct_lwl", errors
            )
            if lcb is not None and not (-100.0 <= lcb <= 100.0):
                errors.append(f"[sanity] {vid}: lcb_pct_lwl ({lcb}) must lie in [-100, 100]")

        if isinstance(sail, Mapping):
            for key in SAIL_NUMERIC_KEYS:
                _check_optional_positive(sail.get(key), f"{vid}.sail.{key}", errors)

        if isinstance(power, Mapping):
            for key in ("power_kw", "cruise_speed_kts", "max_speed_kts", "fuel_l", "range_nm"):
                _check_optional_positive(power.get(key), f"{vid}.power.{key}", errors)
            for key in ("deadrise_transom_deg", "deadrise_mid_deg"):
                number = _check_optional_finite(power.get(key), f"{vid}.power.{key}", errors)
                if number is not None and not (0.0 <= number <= 60.0):
                    errors.append(f"[sanity] {vid}: {key} ({number}) must lie in [0, 60]")

        year = vessel.get("year_introduced")
        if year is not None:
            if not isinstance(year, int) or isinstance(year, bool) or not (1800 <= year <= 2100):
                errors.append(f"[sanity] {vid}: invalid year_introduced {year!r}")

        if disp_value is not None and lwl is not None:
            lwl_ft = lwl / M_PER_FT
            dl = (disp_value / KG_PER_LONG_TON) / ((0.01 * lwl_ft) ** 3)
            if not math.isfinite(dl) or dl <= 0.0:
                errors.append(f"[sanity] {vid}: invalid D/L ({dl})")

        if isinstance(sail, Mapping) and disp_value is not None and sail.get("sail_area_m2") is not None:
            sail_area = sail.get("sail_area_m2")
            if _finite_number(sail_area):
                vol_m3 = disp_value / SEAWATER_KG_M3
                sad = float(sail_area) / (vol_m3 ** (2.0 / 3.0))
                if not math.isfinite(sad) or sad <= 0.0:
                    errors.append(f"[sanity] {vid}: invalid SA/D ({sad})")

        if lwl is not None and beam is not None:
            lwl_beam = lwl / beam
            if not math.isfinite(lwl_beam) or lwl_beam <= 0.0:
                errors.append(f"[sanity] {vid}: invalid LWL/Beam ({lwl_beam})")

        if isinstance(power, Mapping) and lwl is not None:
            lwl_ft = lwl / M_PER_FT
            for speed_key, label in (
                ("cruise_speed_kts", "SLR_cruise"),
                ("max_speed_kts", "SLR_max"),
            ):
                speed = power.get(speed_key)
                if speed is None:
                    continue
                if not _finite_number(speed):
                    continue
                slr = float(speed) / math.sqrt(lwl_ft)
                if not math.isfinite(slr) or slr <= 0.0:
                    errors.append(f"[sanity] {vid}: invalid {label} ({slr})")

    return errors


def validate_dataset(data: object, schema: Mapping[str, Any]) -> list[str]:
    """Return JSON Schema and domain-invariant errors for one dataset payload."""
    if not isinstance(schema, Mapping):
        return ["[schema] schema must be an object"]
    schema_errors = _schema_errors_with_jsonschema(data, schema)
    if schema_errors is None:
        schema_errors = _structural_schema_errors(data, schema)
    domain = _domain_errors(data)
    # Keep schema errors first, then domain errors that are not already covered.
    seen = set(schema_errors)
    combined = list(schema_errors)
    for item in domain:
        if item not in seen:
            combined.append(item)
            seen.add(item)
    return combined


def load_schema(schema_path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    path = default_schema_path() if schema_path is None else Path(schema_path)
    regular = require_regular_file(path, label="schema path")
    payload = _read_json(regular, label="schema")
    if not isinstance(payload, dict):
        raise PrecedentsError("schema must be a JSON object.")
    return payload


def load_precedents(
    dataset_path: str | os.PathLike[str] | None = None,
    *,
    validate: bool = True,
    schema_path: str | os.PathLike[str] | None = None,
) -> list[PrecedentVessel]:
    """Load precedent vessels from the default seed or a custom JSON file."""
    path = default_dataset_path() if dataset_path is None else Path(dataset_path)
    regular = require_regular_file(path, label="dataset path")
    payload = _read_json(regular, label="dataset")
    if validate:
        schema = load_schema(schema_path)
        errors = validate_dataset(payload, schema)
        if errors:
            preview = "; ".join(errors[:8])
            extra = "" if len(errors) <= 8 else f" (+{len(errors) - 8} more)"
            raise PrecedentsError(f"dataset failed validation: {preview}{extra}")
    if not isinstance(payload, Mapping) or not isinstance(payload.get("vessels"), list):
        raise PrecedentsError("dataset must contain a vessels array.")
    vessels: list[PrecedentVessel] = []
    for index, record in enumerate(payload["vessels"]):
        if not isinstance(record, Mapping):
            raise PrecedentsError(f"vessels[{index}] must be an object.")
        vessels.append(PrecedentVessel.from_record(record))
    return vessels
