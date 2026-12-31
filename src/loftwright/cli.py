"""JSON command-line bridge for the Rhino workbench.

Every mathematical check stays in the existing Python modules. This CLI
only parses arguments, calls those modules, and prints structured JSON.
"""

from __future__ import annotations

from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import Any, Mapping
import argparse
import json
import sys

import numpy as np

from loftwright.agent.tools import (
    StagedProposal,
    accept_staged_edit,
    inspect_revision,
    propose_staged_edit,
)
from loftwright.domain.hull import HullParameters
from loftwright.domain.hydrostatics import FairnessDiagnostics, HydrostaticState, SectionCurve
from loftwright.domain.serialize import to_plain
from loftwright.envelopes.classes import EnvelopeComparison, MetricComparison
from loftwright.fairing.optimizer import (
    FairingOptimizerConfig,
    FairingOptimizerError,
    fair_hull_surface,
)
from loftwright.fairing.rabl import (
    DEFAULT_DIAGONALS,
    RABL_MENU_ITEMS,
    DiagonalCurve,
    extract_buttocks,
    extract_diagonal_curves,
    extract_waterlines,
    stations_from_generated,
)
from loftwright.hull.forefoot import bow_profile_warnings
from loftwright.hydrostatics.ratios import report_built_lcb
from loftwright.hull.generator import (
    DEFAULT_N_POINTS_PER_HALF_STATION,
    DEFAULT_N_STATIONS,
    generate_hull,
    write_hull_3dm,
)
from loftwright.hydrostatics.ratios import YachtRatios
from loftwright.hydrostatics.solver import SEAWATER_RHO_KG_M3, compute_hydrostatics
from loftwright.hydrostatics.stability import (
    MassProperties,
    StabilityError,
    compute_stability_curve,
)
from loftwright.precedents import (
    ParametricStudyFilter,
    PrecedentsError,
    load_precedents,
    run_parametric_study,
)
from loftwright.revisions import RevisionIntegrityError, RevisionStore, RevisionStoreError


WATERLINE_LEVELS_M = (-0.45, -0.28, -0.12, 0.0)
BUTTOCK_LEVELS_M = (0.4, 0.8, 1.2)
CONTRACTED_X_SCALE = 0.5
DEFAULT_PROPOSE_REASON = "Loftwright staged edit"


class JsonArgumentParser(argparse.ArgumentParser):
    """Argument parser that raises ``CliError`` instead of printing usage text."""

    def error(self, message: str) -> None:
        raise CliError(message, error_type="ArgumentError")


class CliError(Exception):
    """Raised for CLI usage or contract errors that should become JSON."""

    def __init__(self, message: str, *, error_type: str = "CliError") -> None:
        super().__init__(message)
        self.error_type = error_type


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, float):
        return to_plain(value)
    if is_dataclass(value) and not isinstance(value, type):
        custom = getattr(type(value), "to_dict", None)
        if callable(custom):
            payload = value.to_dict()
            if isinstance(payload, dict):
                return payload
        return {field.name: _plain(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    raise TypeError(f"Cannot serialize value of type {type(value).__name__}.")


def _dump(payload: Any) -> str:
    return json.dumps(_plain(payload), sort_keys=True, separators=(",", ":"), allow_nan=False)


def rabl_menu_payload() -> list[dict[str, object]]:
    """Return the canonical ``RABL_MENU_ITEMS`` records as JSON-ready dicts."""
    return [_plain(item) for item in RABL_MENU_ITEMS]


def _store(path: str) -> RevisionStore:
    if not path:
        raise CliError("--store is required.")
    return RevisionStore(path)


def inspect_payload(store_dir: str, revision_id: str) -> dict[str, object]:
    inspection = inspect_revision(_store(store_dir), revision_id)
    revision = inspection.revision
    hull_3dm = _hull_3dm_path(store_dir, revision)
    lcb_report = report_built_lcb(inspection.parameters)
    return {
        "ok": True,
        "revision": revision.to_dict(),
        "parameters": inspection.parameters.to_dict(),
        "hydrostatics": inspection.hydrostatics.to_dict(),
        "ratios": _plain(inspection.ratios),
        "lcb": lcb_report,
        "fairness": inspection.fairness.to_dict(),
        "fairness_report": _plain(inspection.fairness_report),
        "envelope": _plain(inspection.envelope),
        "hull_3dm": hull_3dm,
        "content_sha256": revision.content_sha256,
        "sha256_verified": True,
        "warnings": _hull_warnings(inspection.parameters, float(lcb_report["built"])),
    }


def _parse_overrides(raw: str) -> dict[str, object]:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CliError(f"--overrides-json is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict) or not payload:
        raise CliError("--overrides-json must be a non-empty JSON object.")
    return payload


def propose_payload(
    store_dir: str,
    revision_id: str,
    overrides_json: str,
    reason: str | None,
) -> dict[str, object]:
    rationale = (reason or "").strip() or DEFAULT_PROPOSE_REASON
    proposal = propose_staged_edit(
        _store(store_dir),
        revision_id,
        _parse_overrides(overrides_json),
        rationale,
    )
    payload = _plain(proposal)
    if not isinstance(payload, dict):
        raise CliError("staged proposal did not serialize to an object.")
    payload["ok"] = True
    payload["schema"] = "loftwright.staged_proposal.v1"
    lcb_report = report_built_lcb(proposal.after_parameters)
    payload["lcb"] = lcb_report
    payload["warnings"] = _hull_warnings(proposal.after_parameters, float(lcb_report["built"]))
    return payload


def _hull_warnings(params, built_lcb_pct: float) -> list[dict[str, object]]:
    from loftwright.domain.family_lcb import lcb_target_warning

    warnings = [notice.to_dict() for notice in bow_profile_warnings(params)]
    notice = lcb_target_warning(float(params.lcb_pct_lwl), float(built_lcb_pct))
    if notice is not None:
        warnings.append(notice)
    if params.bow_method == "radius":
        generated = generate_hull(params)
        if generated.bow_radius is not None and not generated.bow_radius.setback_monotone:
            warnings.append(
                {
                    "parameter": "bow_radius_anchors",
                    "message": (
                        "bow-radius rail setback falls "
                        f"{generated.bow_radius.max_setback_drop_m:.6f} m "
                        "below its running maximum"
                    ),
                }
            )
    return warnings


def _require_mapping(name: str, value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise CliError(f"{name} must be an object.")
    return value


def _yacht_ratios_from_dict(data: Mapping[str, object]) -> YachtRatios:
    kwargs: dict[str, object] = {}
    for field in fields(YachtRatios):
        if field.name not in data:
            raise CliError(f"YachtRatios missing field {field.name}.")
        value = data[field.name]
        if field.name.startswith("sectional_area_"):
            if not isinstance(value, (list, tuple)):
                raise CliError(f"{field.name} must be an array.")
            kwargs[field.name] = tuple(float(item) for item in value)
        else:
            kwargs[field.name] = float(value)  # type: ignore[arg-type]
    return YachtRatios(**kwargs)  # type: ignore[arg-type]


def _envelope_from_dict(data: Mapping[str, object]) -> EnvelopeComparison:
    metrics_raw = data.get("metrics")
    if not isinstance(metrics_raw, (list, tuple)):
        raise CliError("envelope.metrics must be an array.")
    metrics = []
    for index, item in enumerate(metrics_raw):
        row = _require_mapping(f"envelope.metrics[{index}]", item)
        metrics.append(
            MetricComparison(
                name=str(row["name"]),
                value=float(row["value"]),  # type: ignore[arg-type]
                low=float(row["low"]),  # type: ignore[arg-type]
                high=float(row["high"]),  # type: ignore[arg-type]
                status=str(row["status"]),
                delta_to_nearest_bound=float(row["delta_to_nearest_bound"]),  # type: ignore[arg-type]
            )
        )
    return EnvelopeComparison(
        class_name=str(data["class_name"]),
        metrics=tuple(metrics),
        n_in_band=int(data["n_in_band"]),  # type: ignore[arg-type]
        n_below=int(data["n_below"]),  # type: ignore[arg-type]
        n_above=int(data["n_above"]),  # type: ignore[arg-type]
        all_in_band=bool(data["all_in_band"]),
    )


def staged_proposal_from_dict(data: Mapping[str, object]) -> StagedProposal:
    """Rebuild a ``StagedProposal`` from CLI JSON without skipping hash fields."""
    overrides = data.get("param_overrides")
    if not isinstance(overrides, Mapping):
        raise CliError("param_overrides must be an object.")
    return StagedProposal(
        proposal_id=str(data["proposal_id"]),
        base_revision_id=str(data["base_revision_id"]),
        rationale=str(data["rationale"]),
        param_overrides=dict(overrides),
        before_parameters=HullParameters.from_dict(_require_mapping("before_parameters", data["before_parameters"])),
        after_parameters=HullParameters.from_dict(_require_mapping("after_parameters", data["after_parameters"])),
        before_hydrostatics=HydrostaticState.from_dict(
            _require_mapping("before_hydrostatics", data["before_hydrostatics"])
        ),
        after_hydrostatics=HydrostaticState.from_dict(
            _require_mapping("after_hydrostatics", data["after_hydrostatics"])
        ),
        before_ratios=_yacht_ratios_from_dict(_require_mapping("before_ratios", data["before_ratios"])),
        after_ratios=_yacht_ratios_from_dict(_require_mapping("after_ratios", data["after_ratios"])),
        before_fairness=FairnessDiagnostics.from_dict(
            _require_mapping("before_fairness", data["before_fairness"])
        ),
        after_fairness=FairnessDiagnostics.from_dict(
            _require_mapping("after_fairness", data["after_fairness"])
        ),
        before_envelope=_envelope_from_dict(_require_mapping("before_envelope", data["before_envelope"])),
        after_envelope=_envelope_from_dict(_require_mapping("after_envelope", data["after_envelope"])),
        proposal_sha256=str(data["proposal_sha256"]),
        base_content_sha256=str(data["base_content_sha256"]),
    )


def accept_payload(store_dir: str, proposal_file: str) -> dict[str, object]:
    path = Path(proposal_file)
    if not path.is_file():
        raise CliError(f"proposal file was not found: {proposal_file}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CliError(f"proposal file is not valid JSON: {exc}") from exc
    if not isinstance(raw, Mapping):
        raise CliError("proposal file must contain a JSON object.")
    proposal = staged_proposal_from_dict(raw)
    revision = accept_staged_edit(_store(store_dir), proposal)
    lcb_report = report_built_lcb(revision.hull.parameters)
    return {
        "ok": True,
        "revision": revision.to_dict(),
        "revision_id": revision.revision_id,
        "parent_revision_id": revision.parent_revision_id,
        "content_sha256": revision.content_sha256,
        "lcb": lcb_report,
        "warnings": _hull_warnings(revision.hull.parameters, float(lcb_report["built"])),
    }


def _scale_x(point: tuple[float, float, float], contracted: bool) -> list[float]:
    x, y, z = point
    if contracted:
        x = x * CONTRACTED_X_SCALE
    return [float(x), float(y), float(z)]


def _curve_payload(curve: SectionCurve, *, contracted: bool, starboard: bool = False) -> dict[str, object]:
    points = []
    for point in curve.points:
        x, y, z = point
        if starboard:
            y = -abs(y)
        points.append(_scale_x((x, y, z), contracted))
    offset = float(curve.offset_m)
    return {
        "kind": curve.kind,
        "offset_m": offset,
        "side": "starboard" if starboard else "port",
        "points": points,
    }


def _diagonal_payload(curve: DiagonalCurve, *, contracted: bool, starboard: bool = False) -> dict[str, object]:
    points = []
    for hit in curve.points:
        y = -abs(hit.y_m) if starboard else abs(hit.y_m)
        points.append(
            {
                "station_x_m": float(hit.station_x_m * CONTRACTED_X_SCALE if contracted else hit.station_x_m),
                "y_m": float(y),
                "z_m": float(hit.z_m),
                "s_m": float(hit.s_m),
                "xyz": _scale_x((hit.station_x_m, y, hit.z_m), contracted),
                "hit_count": int(hit.hit_count),
                "multi_intersection": bool(hit.multi_intersection),
            }
        )
    return {
        "name": curve.spec.name,
        "z0_m": float(curve.spec.z0_m),
        "angle_deg": float(curve.spec.angle_deg),
        "side": "starboard" if starboard else "port",
        "ending_fwd_x_m": None
        if curve.ending_fwd_x_m is None
        else float(curve.ending_fwd_x_m * CONTRACTED_X_SCALE if contracted else curve.ending_fwd_x_m),
        "ending_aft_x_m": None
        if curve.ending_aft_x_m is None
        else float(curve.ending_aft_x_m * CONTRACTED_X_SCALE if contracted else curve.ending_aft_x_m),
        "multi_intersection_stations": [
            float(x * CONTRACTED_X_SCALE if contracted else x) for x in curve.multi_intersection_stations
        ],
        "points": points,
    }


def rabl_lines_payload(
    store_dir: str,
    revision_id: str,
    *,
    contracted: bool,
    stations_mode: str = "lwl11",
) -> dict[str, object]:
    store = _store(store_dir)
    revision = store.load(revision_id)
    params = revision.hull.parameters
    generated = generate_hull(
        params,
        n_stations=DEFAULT_N_STATIONS,
        n_points_per_half_station=DEFAULT_N_POINTS_PER_HALF_STATION,
    )
    from loftwright.hull.lines_stations import lines_station_fractions
    from loftwright.hull.parametric import half_section_yz, hull_layout

    layout = hull_layout(params)
    stations = []
    for frac in lines_station_fractions(stations_mode):
        x = float(layout.x_ap + frac * params.lwl_m)
        section = half_section_yz(params, x)
        points = tuple((x, float(y), float(z)) for y, z in section)
        stations.append(SectionCurve(kind="station", offset_m=x, points=points))
    stations = tuple(stations)
    waterlines = extract_waterlines(stations, WATERLINE_LEVELS_M)
    buttocks = extract_buttocks(stations, BUTTOCK_LEVELS_M)
    diagonals = extract_diagonal_curves(stations, DEFAULT_DIAGONALS)
    hull_3dm = _hull_3dm_path(store_dir, revision)
    return {
        "ok": True,
        "revision_id": revision.revision_id,
        "content_sha256": revision.content_sha256,
        "contracted": bool(contracted),
        "x_scale": CONTRACTED_X_SCALE if contracted else 1.0,
        "waterline_z_m": list(WATERLINE_LEVELS_M),
        "buttock_y_m": list(BUTTOCK_LEVELS_M),
        "diagonal_names": [spec.name for spec in DEFAULT_DIAGONALS],
        "stations": [_curve_payload(curve, contracted=contracted) for curve in stations]
        + [_curve_payload(curve, contracted=contracted, starboard=True) for curve in stations],
        "waterlines": [_curve_payload(curve, contracted=contracted) for curve in waterlines]
        + [_curve_payload(curve, contracted=contracted, starboard=True) for curve in waterlines],
        "buttocks": [_curve_payload(curve, contracted=contracted) for curve in buttocks]
        + [_curve_payload(curve, contracted=contracted, starboard=True) for curve in buttocks],
        "diagonals": [_diagonal_payload(curve, contracted=contracted) for curve in diagonals]
        + [_diagonal_payload(curve, contracted=contracted, starboard=True) for curve in diagonals],
        "hull_3dm": hull_3dm,
        "artifacts": [item.to_dict() for item in revision.artifacts],
    }


def _stability_mesh(args: argparse.Namespace):
    if args.default_hull:
        if args.store or args.revision:
            raise CliError("use either --default-hull or --store/--revision, not both.")
        generated = generate_hull(
            n_stations=DEFAULT_N_STATIONS,
            n_points_per_half_station=DEFAULT_N_POINTS_PER_HALF_STATION,
        )
        return generated.mesh, None
    if not args.store or not args.revision:
        raise CliError("stability requires --default-hull or both --store and --revision.")
    revision = _store(args.store).load(args.revision)
    generated = generate_hull(
        revision.hull.parameters,
        n_stations=DEFAULT_N_STATIONS,
        n_points_per_half_station=DEFAULT_N_POINTS_PER_HALF_STATION,
    )
    return generated.mesh, revision


def stability_payload(args: argparse.Namespace) -> dict[str, object]:
    mesh, revision = _stability_mesh(args)
    hydro = compute_hydrostatics(mesh, waterline_z_m=0.0, rho_kg_m3=SEAWATER_RHO_KG_M3)
    lcg = hydro.lcb_m if args.lcg_m is None else args.lcg_m
    mass = MassProperties(
        displacement_kg=hydro.displacement_kg,
        lcg_m=lcg,
        vcg_m=args.vcg_m,
        tcg_m=args.tcg_m,
    )
    curve = compute_stability_curve(
        mesh,
        mass,
        rho_kg_m3=SEAWATER_RHO_KG_M3,
        free_to_trim=not args.fixed_trim,
        heel_max_deg=args.heel_max_deg,
        heel_step_deg=args.heel_step_deg,
        downflooding_deg=args.downflooding_deg,
    )
    payload = curve.to_dict()
    payload["ok"] = True
    payload["command"] = "stability"
    payload["upright_hydrostatics"] = hydro.to_dict()
    if revision is not None:
        payload["revision_id"] = revision.revision_id
        payload["content_sha256"] = revision.content_sha256
    else:
        payload["hull"] = "default_39ft"
    return payload


def _reject_symlink_output(path: Path) -> None:
    current = path
    seen: set[Path] = set()
    while True:
        if current in seen:
            break
        seen.add(current)
        if current.exists() or current.is_symlink():
            if current.is_symlink():
                raise CliError(f"output path must not use a symlink: {path}")
        if current.parent == current:
            break
        current = current.parent


def _fair_generated(args: argparse.Namespace):
    if args.default_hull:
        if args.store or args.revision:
            raise CliError("use either --default-hull or --store/--revision, not both.")
        return generate_hull(
            n_stations=DEFAULT_N_STATIONS,
            n_points_per_half_station=DEFAULT_N_POINTS_PER_HALF_STATION,
        ), None
    if not args.store or not args.revision:
        raise CliError("fair requires --default-hull or both --store and --revision.")
    revision = _store(args.store).load(args.revision)
    generated = generate_hull(
        revision.hull.parameters,
        n_stations=DEFAULT_N_STATIONS,
        n_points_per_half_station=DEFAULT_N_POINTS_PER_HALF_STATION,
    )
    return generated, revision


def fair_payload(args: argparse.Namespace) -> dict[str, object]:
    generated, revision = _fair_generated(args)
    config = FairingOptimizerConfig(
        iterations=args.iterations,
        max_delta_m=args.max_delta_m,
        weight_u=args.weight_u,
        weight_v=args.weight_v,
    )
    result = fair_hull_surface(generated, config)
    payload = result.to_dict()
    payload["ok"] = True
    payload["command"] = "fair"
    payload["iterations_requested"] = int(config.iterations)
    payload["max_delta_m"] = float(config.max_delta_m)
    payload["weight_u"] = float(config.weight_u)
    payload["weight_v"] = float(config.weight_v)
    if revision is not None:
        payload["revision_id"] = revision.revision_id
        payload["content_sha256"] = revision.content_sha256
    else:
        payload["hull"] = "default_39ft"
    if args.output_3dm:
        target = Path(args.output_3dm)
        _reject_symlink_output(target)
        if target.exists() and target.is_dir():
            raise CliError(f"--output-3dm must be a file path, not a directory: {target}")
        if target.parent.exists() and not target.parent.is_dir():
            raise CliError(f"--output-3dm parent must be a directory: {target.parent}")
        target.parent.mkdir(parents=True, exist_ok=True)
        _reject_symlink_output(target)
        if target.exists() and target.is_dir():
            raise CliError(f"--output-3dm must be a file path, not a directory: {target}")
        dwl_port: list[tuple[float, float, float]] = []
        port = result.faired_hull.station_grids["port"]
        for row in port:
            hit = next((point for point in row if float(point[2]) >= -1e-12), None)
            if hit is not None:
                dwl_port.append((float(row[0, 0]), float(hit[1]), 0.0))
        dwl_points = np.asarray(
            dwl_port + [(x, -y, z) for x, y, z in reversed(dwl_port)],
            dtype=np.float64,
        )
        write_hull_3dm(target, result.faired_hull.parameters, result.faired_hull.surfaces, dwl_points)
        payload["output_3dm"] = str(target)
    return payload


def precedents_payload(args: argparse.Namespace) -> dict[str, object]:
    vessels = load_precedents(args.dataset)
    study = run_parametric_study(
        vessels,
        ParametricStudyFilter(
            vessel_class=args.vessel_class,
            powerboat_hull_type=args.hull_type,
            loa_min_m=args.loa_min,
            loa_max_m=args.loa_max,
            lwl_min_m=args.lwl_min,
            lwl_max_m=args.lwl_max,
            draft_max_m=args.draft_max,
            query=args.query,
        ),
    )
    payload: dict[str, object] = {
        "ok": True,
        "command": "precedents",
        "count": study.count,
        "summary": {name: item.to_dict() for name, item in study.summary.items()},
        "vessels": []
        if args.summary_only
        else [vessel.record for vessel in study.vessels],
    }
    return payload


def _hull_3dm_path(store_dir: str, revision: object) -> str | None:
    artifacts = getattr(revision, "artifacts")
    revision_id = getattr(revision, "revision_id")
    artifact_3dm = next(
        (item.relative_path for item in artifacts if item.kind == "exact_nurbs_3dm"),
        None,
    )
    if artifact_3dm is None:
        return None
    return str(_store(store_dir).resolve_artifact(revision_id, artifact_3dm))


def _build_parser() -> JsonArgumentParser:
    parser = JsonArgumentParser(
        prog="loftwright",
        description="JSON CLI bridge for the Loftwright Rhino workbench.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("export-rabl-menu", help="Print canonical RABL_MENU_ITEMS JSON.")

    inspect = sub.add_parser("inspect", help="Inspect one stored revision.")
    inspect.add_argument("--store", required=True)
    inspect.add_argument("--revision", required=True)

    propose = sub.add_parser("propose", help="Propose a staged parameter edit.")
    propose.add_argument("--store", required=True)
    propose.add_argument("--revision", required=True)
    propose.add_argument("--overrides-json", required=True)
    propose.add_argument("--reason", default=None)

    accept = sub.add_parser("accept", help="Accept a staged proposal file.")
    accept.add_argument("--store", required=True)
    accept.add_argument("--proposal-file", required=True)

    lines = sub.add_parser("rabl-lines", help="Export Rabl stations, waterlines, buttocks, and diagonals.")
    lines.add_argument("--store", required=True)
    lines.add_argument("--revision", required=True)
    lines.add_argument("--contracted", action="store_true")
    lines.add_argument("--stations", default="lwl11", choices=("lwl11", "ends_half", "lwl21"))

    precedents = sub.add_parser("precedents", help="Run a Stage 0 Parametric Study against built-vessel precedents.")
    precedents.add_argument("--class", dest="vessel_class", default=None)
    precedents.add_argument("--hull-type", dest="hull_type", default=None)
    precedents.add_argument("--loa-min", dest="loa_min", type=float, default=None)
    precedents.add_argument("--loa-max", dest="loa_max", type=float, default=None)
    precedents.add_argument("--lwl-min", dest="lwl_min", type=float, default=None)
    precedents.add_argument("--lwl-max", dest="lwl_max", type=float, default=None)
    precedents.add_argument("--draft-max", dest="draft_max", type=float, default=None)
    precedents.add_argument("--query", default=None)
    precedents.add_argument("--dataset", default=None)
    precedents.add_argument("--summary-only", action="store_true")

    stability = sub.add_parser("stability", help="Compute a free-to-trim GZ curve and AVS.")
    stability.add_argument("--store", default=None)
    stability.add_argument("--revision", default=None)
    stability.add_argument("--default-hull", action="store_true")
    stability.add_argument("--vcg-m", dest="vcg_m", type=float, required=True)
    stability.add_argument("--lcg-m", dest="lcg_m", type=float, default=None)
    stability.add_argument("--tcg-m", dest="tcg_m", type=float, default=0.0)
    stability.add_argument("--heel-max-deg", dest="heel_max_deg", type=float, default=150.0)
    stability.add_argument("--heel-step-deg", dest="heel_step_deg", type=float, default=10.0)
    stability.add_argument("--fixed-trim", action="store_true")
    stability.add_argument("--downflooding-deg", dest="downflooding_deg", type=float, default=None)

    fair = sub.add_parser("fair", help="Fair a hull NURBS control net and report before/after diagnostics.")
    fair.add_argument("--store", default=None)
    fair.add_argument("--revision", default=None)
    fair.add_argument("--default-hull", action="store_true")
    fair.add_argument("--iterations", type=int, default=25)
    fair.add_argument("--max-delta-m", dest="max_delta_m", type=float, default=0.025)
    fair.add_argument("--weight-u", dest="weight_u", type=float, default=1.0)
    fair.add_argument("--weight-v", dest="weight_v", type=float, default=1.0)
    fair.add_argument("--output-3dm", dest="output_3dm", default=None)
    return parser


def dispatch(argv: list[str] | None = None) -> tuple[int, str]:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
        if args.command == "export-rabl-menu":
            return 0, _dump(rabl_menu_payload())
        if args.command == "inspect":
            return 0, _dump(inspect_payload(args.store, args.revision))
        if args.command == "propose":
            return 0, _dump(propose_payload(args.store, args.revision, args.overrides_json, args.reason))
        if args.command == "accept":
            return 0, _dump(accept_payload(args.store, args.proposal_file))
        if args.command == "rabl-lines":
            return 0, _dump(
                rabl_lines_payload(
                    args.store,
                    args.revision,
                    contracted=args.contracted,
                    stations_mode=args.stations,
                )
            )
        if args.command == "precedents":
            return 0, _dump(precedents_payload(args))
        if args.command == "stability":
            return 0, _dump(stability_payload(args))
        if args.command == "fair":
            return 0, _dump(fair_payload(args))
        raise CliError(f"unknown command {args.command!r}.")
    except SystemExit as exc:
        code = int(exc.code) if isinstance(exc.code, int) else 1
        if code == 0:
            return 0, ""
        return code, _dump({"ok": False, "error": "invalid CLI arguments.", "error_type": "ArgumentError"})
    except CliError as exc:
        return 1, _dump({"ok": False, "error": str(exc), "error_type": exc.error_type})
    except RevisionStoreError as exc:
        return 1, _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})
    except PrecedentsError as exc:
        return 1, _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})
    except StabilityError as exc:
        return 1, _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})
    except FairingOptimizerError as exc:
        return 1, _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})
    except (TypeError, ValueError, KeyError, OSError, RuntimeError) as exc:
        return 1, _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})


def main(argv: list[str] | None = None) -> int:
    code, payload = dispatch(argv)
    stream = sys.stdout if code == 0 else sys.stderr
    if payload:
        stream.write(payload + "\n")
    return code
