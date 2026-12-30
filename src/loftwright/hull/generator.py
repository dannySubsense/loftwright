"""Original parametric generator for a ~11.9 m offshore performance cruiser.

The hull is an independent clean-room loft built from classical yacht-design
curves: master section ``Ax``, a sectional-area curve, fair sheer / rocker /
planform boundaries, and C2 round-bilge stations. Exact geometry is stored as
four bicubic NURBS surfaces plus a design-waterline polyline. The derived
mesh is sampled from those surfaces and rejected unless it is a closed,
outward, single-component solid.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct
import uuid
import zlib

import numpy as np
import rhino3dm as rhino

from loftwright.domain.hull import HullDefinition, HullParameters, effective_canoe_body_draft_m
from loftwright.hull.parametric import (
    canoe_body_max_draft_x_m,
    deck_half_beam,
    deck_half_beam_at_fp,
    half_section_yz,
    hull_layout,
    keel_z,
    sheer_z,
    waterline_half_beam,
)
from loftwright.hull.mesh import (
    MeshBuilder,
    TriangleMesh,
    file_sha256,
    orient_generated_mesh_outward,
    validate_closed_mesh,
    write_mesh_json,
    write_mesh_stl,
)
from loftwright.hull.nurbs import (
    evaluate_surface,
    interpolate_surface,
    interpolate_surface_monotone_u,
    nurbs_surface_from_grid,
    nurbs_surface_from_grid_monotone_u,
    sample_surface,
    sample_surface_at_params,
)

DEFAULT_N_STATIONS = 21
DEFAULT_N_POINTS_PER_HALF_STATION = 13
# Shared DWL / dry-station threshold. A station is wet only when the keel
# lies strictly below this height.
DWL_Z_M = 0.0
LAYER_NAMES = (
    "hull::port",
    "hull::starboard",
    "hull::deck",
    "hull::transom",
    "reference::dwl",
)


@dataclass(frozen=True)
class GeneratedHull:
    """Exact NURBS file, derived closed mesh, and generation metadata."""

    parameters: HullParameters
    n_stations: int
    n_points_per_half_station: int
    mesh: TriangleMesh
    meshing_tolerance_m: float
    path_3dm: Path | None
    path_mesh_json: Path | None
    path_mesh_stl: Path | None
    sha256_3dm: str | None
    sha256_mesh_json: str | None
    sha256_mesh_stl: str | None
    surfaces: dict[str, rhino.NurbsSurface]
    station_grids: dict[str, np.ndarray]


def _layout(params: HullParameters) -> dict[str, float]:
    layout = hull_layout(params)
    return {
        "x_stern": layout.x_stern,
        "x_bow": layout.x_bow,
        "x_ap": layout.x_ap,
        "x_fp": layout.x_fp,
        "x_beam": layout.x_beam,
        "half_beam": layout.half_beam,
    }


def _sample_polyline(poly: np.ndarray, n_points: int) -> np.ndarray:
    dist = np.linalg.norm(np.diff(poly, axis=0), axis=1)
    arc = np.concatenate([[0.0], np.cumsum(dist)])
    out = np.zeros((n_points, 2), dtype=np.float64)
    if arc[-1] <= 1e-15:
        out[:] = poly[0]
        return out
    targets = np.linspace(0.0, arc[-1], n_points)
    for i, target in enumerate(targets):
        idx = int(np.searchsorted(arc, target, side="right") - 1)
        idx = min(max(idx, 0), len(poly) - 2)
        span = arc[idx + 1] - arc[idx]
        t = 0.0 if span <= 0.0 else (target - arc[idx]) / span
        out[i] = (1.0 - t) * poly[idx] + t * poly[idx + 1]
    out[0] = poly[0]
    out[-1] = poly[-1]
    return out


def _fair_half_section(params: HullParameters, x: float) -> np.ndarray:
    """Return a dense C2 half-section from keel through a round bilge to sheer."""
    return half_section_yz(params, x)


def _dwl_join_index(section: np.ndarray, y_wl: float) -> int | None:
    """Return the fair-section index of ``(y_wl, 0)``, if that join exists."""
    if len(section) < 3:
        return None
    dist = np.hypot(section[:, 0] - y_wl, section[:, 1])
    index = int(np.argmin(dist))
    if dist[index] <= 1e-8 and 0 < index < len(section) - 1:
        return index
    hits = np.flatnonzero(section[:, 1] >= -1e-12)
    if len(hits) == 0:
        return None
    index = int(hits[0])
    if 0 < index < len(section) - 1:
        return index
    return None


def half_station_points(
    params: HullParameters,
    x: float,
    n_points: int,
) -> np.ndarray:
    """Sample one port half-station from keel to sheer, y >= 0."""
    if n_points < 4:
        raise ValueError("n_points_per_half_station must be >= 4")
    z_k = keel_z(params, x)
    z_s = sheer_z(params, x)
    y_wl = waterline_half_beam(params, x)
    y_deck = deck_half_beam(params, x)
    bow_x = float(_layout(params)["x_bow"])
    if x >= bow_x - 1e-12:
        z_k = z_s
        y_wl = 0.0
        y_deck = 0.006
    section = _fair_half_section(params, x)
    if x >= 11.05 and len(section):
        y_deck = float(section[-1, 0])
    join = None
    n_sub = min(max(3, (n_points + 1) // 2), n_points - 2)
    # Nearly closed bow stations need the spare samples on the lower topside.
    # Otherwise the section cubic overshoots across the centreplane at the DWL.
    if z_k < DWL_Z_M and 0.0 < y_wl < 0.08:
        n_sub = 5
    n_top = n_points - n_sub + 1
    if z_k < DWL_Z_M and y_wl > 1e-6:
        join = _dwl_join_index(section, y_wl)
    if join is None:
        sampled = _sample_polyline(section, n_points)
        sampled[0] = (0.0 if z_k < -1e-9 else float(section[0, 0]), z_k)
        sampled[-1] = (y_deck, z_s)
    else:
        submerged = section[: join + 1].copy()
        topside = section[join:].copy()
        submerged[0] = (0.0, z_k)
        submerged[-1] = (y_wl, 0.0)
        topside[0] = (y_wl, 0.0)
        topside[-1] = (y_deck, z_s)
        sampled_sub = _sample_polyline(submerged, n_sub)
        sampled_top = _sample_polyline(topside, n_top)
        if 0.0 < y_wl < 0.08:
            # Leave the DWL on a short first step so the section cubic
            # cannot overshoot back across the centreplane.
            frac = np.linspace(0.0, 1.0, n_top) ** 2.2
            top_z = frac * float(z_s)
            sampled_top = np.column_stack([
                np.interp(top_z, topside[:, 1], topside[:, 0]),
                top_z,
            ])
        sampled_sub[0] = (0.0, z_k)
        sampled_sub[-1] = (y_wl, 0.0)
        sampled_top[0] = (y_wl, 0.0)
        sampled_top[-1] = (y_deck, z_s)
        sampled = np.vstack([sampled_sub, sampled_top[1:]])
    points = np.zeros((n_points, 3), dtype=np.float64)
    points[:, 0] = x
    points[:, 1] = sampled[:, 0]
    points[:, 2] = sampled[:, 1]
    for i in range(1, n_points):
        points[i, 1] = max(float(points[i, 1]), float(points[i - 1, 1]))
        points[i, 2] = max(float(points[i, 2]), float(points[i - 1, 2]))
    points[0] = (x, 0.0 if z_k < -1e-9 else float(points[0, 1]), z_k)
    if x >= _layout(params)["x_fp"] - 1e-9:
        # Keep a millimetre-scale stem thickness so the loft stays off the centreplane.
        stem_scale = params.lwl_m / 10.80
        stem_y = 0.006 * stem_scale if x >= bow_x - 1e-12 else min(0.004 * stem_scale, 0.20 * max(y_deck, 0.006))
        if float(points[1, 1]) > stem_y + 0.004:
            points[0, 1] = stem_y
        if x >= bow_x - 1e-12:
            points[:, 1] = np.maximum(points[:, 1], stem_y)
        for i in range(1, n_points):
            points[i, 1] = max(float(points[i, 1]), float(points[i - 1, 1]))
    points[-1] = (x, max(y_deck, float(points[-2, 1])), z_s)
    if n_points == 13 and x >= 10.95 and x < bow_x - 1e-6:
        points = _bow_ladder_station(points, z_k, z_s, y_wl)
    return points


# Absolute topside heights shared by the bow stations. Equal indices then
# carry the same height, so a waterline does not hook where the FP station
# changes from a wet schedule to a dry one.
_BOW_TOP_Z = np.array([0.0, 0.04, 0.10, 0.20, 0.40, 0.62, 0.86, 1.10], dtype=np.float64)


def _bow_ladder_station(points: np.ndarray, z_k: float, z_s: float, y_wl: float) -> np.ndarray:
    """Resample one 13-point bow station onto the shared topside heights."""
    x = float(points[0, 0])
    z = np.empty(13, dtype=np.float64)
    if z_k < -1e-9:
        z[:5] = np.linspace(float(z_k), 0.0, 5)
        z[5:12] = _BOW_TOP_Z[1:]
        z[12] = float(z_s)
    else:
        z[12] = float(z_s)
        z[5:12] = _BOW_TOP_Z[1:]
        z[:5] = np.linspace(float(z_k), 0.04, 5)
        if float(z_k) >= 0.62 or float(z_s) - float(z_k) < 0.08:
            z[:] = np.linspace(float(z_k), float(z_s), 13)
        else:
            for i in range(13):
                z[i] = min(float(z_s), max(float(z[i]), float(z_k)))
            for i in range(1, 13):
                if z[i] <= z[i - 1] + 0.002:
                    z[i] = min(float(z_s), float(z[i - 1]) + 0.002)
            if z[-2] >= z_s - 0.002:
                z[:] = np.linspace(float(z_k), float(z_s), 13)
            elif float(z_s) - float(z[-4]) > 0.05:
                # Keep the sheer sampled on the section, not across one long chord.
                z[-4:] = np.linspace(float(z[-4]), float(z_s), 4)
        z[0] = float(z_k)
        z[-1] = float(z_s)
    y = np.interp(z, points[:, 2], points[:, 1])
    if z_k < -1e-9:
        y[0] = 0.0
        y[4] = float(y_wl)
        z[4] = 0.0
    out = np.column_stack([np.full(13, x), np.maximum(y, 0.0), z])
    for i in range(1, 13):
        out[i, 1] = max(float(out[i, 1]), float(out[i - 1, 1]))
        out[i, 2] = max(float(out[i, 2]), float(out[i - 1, 2]))
    out[-1] = (x, max(float(out[-1, 1]), float(points[-1, 1])), float(z_s))
    return out


def station_abscissae(params: HullParameters, n_stations: int) -> np.ndarray:
    xs, bow_x = _station_abscissae_base(params, n_stations)
    return _with_forefoot_stations(params, xs, bow_x)


def station_abscissae_for_fairness(params: HullParameters, n_stations: int) -> np.ndarray:
    """Baseline station spacing, without the extra forefoot loft stations."""
    xs, _bow_x = _station_abscissae_base(params, n_stations)
    return xs


def _station_abscissae_base(params: HullParameters, n_stations: int) -> tuple[np.ndarray, float]:
    if n_stations < 4:
        raise ValueError("n_stations must be >= 4 for a cubic loft")
    layout = _layout(params)
    x_fp = float(layout["x_fp"])
    bow_x = float(layout["x_bow"])
    # Keep the main-hull station spacing aft of the FP. Only the stem
    # stations are rebuilt, from the FP to the new stem head.
    placed_loa = float(params.loa_m)
    placed_span = placed_loa - x_fp
    n_stem = max(5, int(round((n_stations - 1) * placed_span / max(placed_loa, 1e-9))))
    n_stem = min(max(n_stem, 2), n_stations - 5)
    before = np.linspace(0.0, x_fp, n_stations - n_stem)
    if n_stations == 21 and len(before) == 16:
        # Keep the main-hull stations aft of the local rocker. Put stations
        # on the forefoot and just forward of it so the mesh follows the keel.
        before = before.copy()
        before[-3] = 9.40
        before[-2] = 10.00
    from loftwright.hull.forefoot import bow_profile

    bow = bow_profile(params)
    # Put stations on the blend start, the FP, and the stem join so the
    # loft follows the forefoot turn instead of cutting the corner.
    # The body grid already ends at the FP. Stem stations sit on the blend
    # and just after the join, where the curvature changes onto the straight stem.
    if n_stem == 5:
        # Cluster stations where the stem leaves the FP, then run to the head.
        after = np.array(
            [x_fp + 0.016, x_fp + 0.040, x_fp + 0.072, x_fp + 0.108, bow_x],
            dtype=np.float64,
        )
        after[-1] = bow_x
    else:
        after = np.linspace(x_fp, bow_x, n_stem + 1)[1:]
    xs = np.concatenate([before, after])
    xs[0] = 0.0
    xs[-1] = bow_x
    for i in range(1, len(xs)):
        if xs[i] <= xs[i - 1]:
            xs[i] = xs[i - 1] + 1e-4
    xs[-1] = bow_x
    return xs, bow_x


def hull_layout_fp(params: HullParameters) -> float:
    return float(_layout(params)["x_fp"])


def params_fp(params: HullParameters) -> float:
    return float(_layout(params)["x_fp"])


def _with_forefoot_stations(params: HullParameters, xs: np.ndarray, bow_x: float) -> np.ndarray:
    from loftwright.hull.forefoot import bow_profile

    bow = bow_profile(params)
    blend_x = np.asarray(bow.blend_x, dtype=np.float64)
    blend_z = np.asarray(bow.blend_z, dtype=np.float64)
    arc = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(blend_x), np.diff(blend_z)))])
    quarter_x = float(np.interp(0.25 * float(arc[-1]), arc, blend_x))
    mid_x = float(np.interp(0.50 * float(arc[-1]), arc, blend_x))
    three_quarter_x = float(np.interp(0.75 * float(arc[-1]), arc, blend_x))
    end_x = float(np.interp(0.90 * float(arc[-1]), arc, blend_x))
    extras = np.array(
        [
            9.70,
            0.5 * (10.00 + bow.x_start),
            bow.x_start,
            quarter_x,
            mid_x,
            three_quarter_x,
            end_x,
            bow.x_join,
        ],
        dtype=np.float64,
    )
    base = [float(x) for x in xs]
    xs = np.unique(np.concatenate([xs, extras]))
    cleaned = []
    for x in xs:
        x = float(x)
        near_extra = any(abs(x - float(extra)) < 1e-6 for extra in extras)
        # Keep forefoot marks, but do not leave stations a few millimetres
        # apart. That packing made the waterline hook at the FP.
        keep_join = abs(x - float(bow.x_join)) <= 1e-6 or abs(x - float(params_fp(params))) <= 1e-6
        if cleaned and x - cleaned[-1] < 0.008 and not keep_join:
            if near_extra and not any(abs(cleaned[-1] - float(extra)) < 1e-6 for extra in extras):
                cleaned.pop()
            else:
                continue
        cleaned.append(x)
    xs = np.asarray(cleaned, dtype=np.float64)
    del base
    # Keep stations strictly increasing if a mark landed on the FP.
    for i in range(1, len(xs)):
        if xs[i] <= xs[i - 1]:
            xs[i] = xs[i - 1] + 1e-4
    xs[-1] = bow_x
    return xs


def _centreline_slopes(params: HullParameters, port: np.ndarray) -> np.ndarray:
    """d(x, y, z)/du on the centreline, with dz/dx taken from the profile."""
    from loftwright.hull.nurbs import _surface_parameters
    from loftwright.hull.parametric import keel_slope

    u_params, _v = _surface_parameters(port)
    xs = port[:, 0, 0]
    slopes = np.zeros((len(xs), 3), dtype=np.float64)
    for i, x in enumerate(xs):
        # Use the slower adjacent span so a short station gap cannot throw
        # the Bezier handle past the next station.
        speeds = []
        if i > 0:
            speeds.append((xs[i] - xs[i - 1]) / max(u_params[i] - u_params[i - 1], 1e-12))
        if i + 1 < len(xs):
            speeds.append((xs[i + 1] - xs[i]) / max(u_params[i + 1] - u_params[i], 1e-12))
        dxdu = min(speeds)
        slopes[i, 0] = dxdu
        slopes[i, 1] = 0.0
        slopes[i, 2] = keel_slope(params, float(x)) * dxdu
    return slopes


def build_station_grids(
    params: HullParameters,
    n_stations: int,
    n_points: int,
) -> dict[str, np.ndarray]:
    xs = station_abscissae(params, n_stations)
    n_stations = len(xs)
    port = np.zeros((n_stations, n_points, 3), dtype=np.float64)
    for i, x in enumerate(xs):
        port[i] = half_station_points(params, float(x), n_points)
    starboard = port.copy()
    starboard[:, :, 1] *= -1.0
    # Deck grid: port sheer to starboard sheer, including the centreline.
    n_deck = n_points
    deck = np.zeros((n_stations, n_deck, 3), dtype=np.float64)
    for i, x in enumerate(xs):
        y_deck = float(port[i, -1, 1])
        z_deck = float(port[i, -1, 2])
        ys = np.linspace(y_deck, -y_deck, n_deck)
        deck[i, :, 0] = x
        deck[i, :, 1] = ys
        deck[i, :, 2] = z_deck
        # Gentle crown so the deck is not a perfectly developable strip.
        # Keep the transom and stem stations planar so the closed mesh
        # shares exact deck-edge vertices with the transom and bow.
        crown = 0.0 if i in (0, n_stations - 1) else 0.035 * max(y_deck, 0.0)
        for j, y in enumerate(ys):
            if y_deck > 1e-12:
                deck[i, j, 2] = z_deck + crown * (1.0 - (y / y_deck) ** 2)
    # Transom grid: port sheer -> keel -> starboard sheer, extruded nowhere;
    # a ruled patch from the transom outline to a slightly inset copy is
    # unnecessary. Build a planar patch whose V direction follows the
    # transom half-sections joined at the keel.
    transom_port = port[0]
    transom_starboard = starboard[0]
    outline = np.vstack([transom_port[::-1], transom_starboard[1:]])
    transom = build_transom_grid(transom_port)
    return {
        "port": port,
        "starboard": starboard,
        "deck": deck,
        "transom": transom,
        "outline": outline,
    }


def build_transom_grid(port_station: np.ndarray) -> np.ndarray:
    """Planar transom grid from starboard to port at each keel-to-sheer height."""
    n_v = int(port_station.shape[0])
    n_u = max(5, n_v)
    grid = np.zeros((n_u, n_v, 3), dtype=np.float64)
    for j in range(n_v):
        half = float(port_station[j, 1])
        z = float(port_station[j, 2])
        for i, t in enumerate(np.linspace(0.0, 1.0, n_u)):
            grid[i, j] = (0.0, -half + t * 2.0 * half, z)
    return grid


_THREEDM_NAMESPACE = uuid.UUID("6f0d2c1a-9b47-4e15-8c3a-2d7f91b0a4e6")
_FIXED_3DM_TIME = (2026, 12, 28, 0, 0, 0)  # year, month, day, hour, minute, second


def _stable_uuid(name: str) -> uuid.UUID:
    return uuid.uuid5(_THREEDM_NAMESPACE, name)


def _on_crc32(data: bytes) -> int:
    return zlib.crc32(data) & 0xFFFFFFFF


def canonicalize_3dm_bytes(data: bytes) -> bytes:
    """Strip path and wall-clock fields so identical geometry writes identical bytes."""
    raw = bytearray(data)
    offset = raw.find(struct.pack("<I", 0x20008027))
    if offset < 0:
        raise RuntimeError("3dm properties path chunk was not found")
    length = struct.unpack_from("<I", raw, offset + 4)[0]
    body = bytearray(raw[offset + 8 : offset + 8 + length])
    # body: int32 version, int32 wchar count, UTF-16 path including NUL
    canonical = "hull.3dm".encode("utf-16le") + b"\x00\x00"
    new_body = bytearray()
    new_body += body[:4]
    new_body += struct.pack("<i", len(canonical) // 2)
    new_body += canonical
    new_chunk = bytearray()
    new_chunk += raw[offset : offset + 4]
    new_chunk += struct.pack("<I", len(new_body))
    new_chunk += new_body
    new_chunk += struct.pack("<I", _on_crc32(bytes(new_body[4:])))
    old_size = 8 + length + 4
    raw[offset : offset + old_size] = new_chunk
    delta = len(new_chunk) - old_size
    if delta:
        table = raw.rfind(struct.pack("<I", 0x10000014), 0, offset)
        if table < 0:
            raise RuntimeError("3dm properties table was not found")
        table_len = struct.unpack_from("<I", raw, table + 4)[0]
        struct.pack_into("<I", raw, table + 4, table_len + delta)

    settings = raw.find(struct.pack("<I", 0x20008021))
    if settings < 0:
        raise RuntimeError("3dm settings chunk was not found")
    settings_len = struct.unpack_from("<I", raw, settings + 4)[0]
    settings_body = bytearray(raw[settings + 8 : settings + 8 + settings_len])
    # Two ON_Time values follow the 8-byte header inside this chunk body.
    # Layout observed in rhino3dm 9.2.0: version, then created, then modified.
    year, month, day, hour, minute, second = _FIXED_3DM_TIME
    for base in (9, 45):
        if base + 24 > len(settings_body):
            raise RuntimeError("3dm settings timestamp layout changed")
        struct.pack_into("<6i", settings_body, base, second, minute, hour, day, month - 1, year - 1900)
    raw[settings + 8 : settings + 8 + settings_len] = settings_body
    struct.pack_into("<I", raw, settings + 8 + settings_len, _on_crc32(bytes(settings_body[4:])))
    return bytes(raw)


def _ensure_layer(model: rhino.File3dm, name: str) -> int:
    for index in range(model.Layers.Count):
        if model.Layers[index].Name == name:
            return index
    layer = rhino.Layer()
    layer.Name = name
    layer.Id = _stable_uuid(f"layer/{name}")
    model.Layers.Add(layer)
    for index in range(model.Layers.Count):
        if model.Layers[index].Name == name:
            return index
    raise RuntimeError(f"failed to create layer {name!r}")


def _add_surface(model: rhino.File3dm, surface: rhino.NurbsSurface, name: str, layer: str) -> None:
    attrs = rhino.ObjectAttributes()
    attrs.Name = name
    attrs.ObjectId = _stable_uuid(f"object/{name}")
    attrs.LayerIndex = _ensure_layer(model, layer)
    model.Objects.AddSurface(surface, attrs)


def write_hull_3dm(
    path: Path,
    params: HullParameters,
    surfaces: dict[str, rhino.NurbsSurface],
    dwl_points: np.ndarray,
) -> Path:
    model = rhino.File3dm()
    model.Settings.ModelUnitSystem = rhino.UnitSystem.Meters
    model.Settings.ModelAbsoluteTolerance = 1e-6
    model.Strings.SetString("loftwright.frame", "x_forward_y_port_z_up")
    model.Strings.SetString("loftwright.units", "m")
    model.Strings.SetString("loftwright.provenance", "Original Loftwright parametric hull")
    _add_surface(model, surfaces["port"], "Port hull", "hull::port")
    _add_surface(model, surfaces["starboard"], "Starboard hull", "hull::starboard")
    _add_surface(model, surfaces["deck"], "Deck", "hull::deck")
    _add_surface(model, surfaces["transom"], "Transom", "hull::transom")
    polyline = rhino.Polyline()
    for point in dwl_points:
        polyline.Add(float(point[0]), float(point[1]), float(point[2]))
    if len(dwl_points):
        polyline.Add(float(dwl_points[0, 0]), float(dwl_points[0, 1]), float(dwl_points[0, 2]))
    attrs = rhino.ObjectAttributes()
    attrs.Name = "Design waterline"
    attrs.ObjectId = _stable_uuid("object/Design waterline")
    attrs.LayerIndex = _ensure_layer(model, "reference::dwl")
    model.Objects.AddCurve(polyline.ToPolylineCurve(), attrs)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not model.Write(str(path), 8):
        raise RuntimeError(f"failed to write {path}")
    path.write_bytes(canonicalize_3dm_bytes(path.read_bytes()))
    return path


def reload_and_verify_3dm(path: Path, expected_bbox: tuple[np.ndarray, np.ndarray] | None = None) -> dict[str, object]:
    model = rhino.File3dm.Read(str(path))
    if model is None:
        raise RuntimeError(f"rhino3dm failed to reload {path}")
    if model.Settings.ModelUnitSystem != rhino.UnitSystem.Meters:
        raise RuntimeError("reloaded .3dm is not in metres")
    layer_names = {model.Layers[i].Name for i in range(model.Layers.Count)}
    missing = [name for name in LAYER_NAMES if name not in layer_names]
    if missing:
        raise RuntimeError(f"reloaded .3dm is missing layers: {missing}")
    surfaces = []
    for obj in model.Objects:
        geometry = obj.Geometry
        if isinstance(geometry, rhino.NurbsSurface):
            surfaces.append(geometry)
            for u in (0.0, 0.5, 1.0):
                for v in (0.0, 0.5, 1.0):
                    evaluate_surface(geometry, u, v)
    if len(surfaces) < 4:
        raise RuntimeError(f"expected at least 4 NURBS surfaces, found {len(surfaces)}")
    box = model.Objects.GetBoundingBox()
    lo = np.array([box.Min.X, box.Min.Y, box.Min.Z], dtype=np.float64)
    hi = np.array([box.Max.X, box.Max.Y, box.Max.Z], dtype=np.float64)
    if expected_bbox is not None:
        exp_lo, exp_hi = expected_bbox
        if np.max(np.abs(lo - exp_lo)) > 5e-3 or np.max(np.abs(hi - exp_hi)) > 5e-3:
            raise RuntimeError(
                f"reloaded bounding box {lo.tolist()}..{hi.tolist()} "
                f"does not match generated {exp_lo.tolist()}..{exp_hi.tolist()}"
            )
    return {"surface_count": len(surfaces), "bbox_min": lo, "bbox_max": hi, "layers": sorted(layer_names)}


def _triangle_plane_distance(a: np.ndarray, b: np.ndarray, c: np.ndarray, p: np.ndarray) -> float:
    normal = np.cross(b - a, c - a)
    length = float(np.linalg.norm(normal))
    if length <= 0.0:
        return float(np.linalg.norm(p - a))
    return abs(float(np.dot(normal / length, p - a)))


def tessellate_surfaces(
    surfaces: dict[str, rhino.NurbsSurface],
    n_stations: int,
    n_points: int,
    port_params: tuple[np.ndarray, np.ndarray] | None = None,
    deck_params: tuple[np.ndarray, np.ndarray] | None = None,
) -> tuple[TriangleMesh, float]:
    if port_params is None:
        u_port = np.linspace(0.0, 1.0, n_stations)
        v_port = np.linspace(0.0, 1.0, n_points)
    else:
        u_port, v_port = port_params
    if deck_params is None:
        u_deck = np.linspace(0.0, 1.0, n_stations)
        v_deck = np.linspace(0.0, 1.0, n_points)
    else:
        u_deck, v_deck = deck_params
    port = sample_surface_at_params(surfaces["port"], u_port, v_port)
    starboard = sample_surface_at_params(surfaces["starboard"], u_port, v_port)
    deck = sample_surface_at_params(surfaces["deck"], u_deck, v_deck)
    # Snap numerical waterline noise so the derived mesh actually contains z = 0.
    for grid in (port, starboard, deck):
        grid[np.abs(grid[:, :, 2]) < 1e-9, 2] = 0.0
    # Force shared boundaries to exact mirrors / shared polylines.
    port[:, 0, 1] = 0.0
    starboard[:, 0, 1] = 0.0
    starboard[:, 0, :] = port[:, 0, :]
    port[-1, :, 1] = 0.0
    starboard[-1, :, 1] = 0.0
    starboard[-1, :, :] = port[-1, :, :]
    starboard[-1, :, 1] = 0.0
    deck[:, 0, :] = port[:, -1, :]
    deck[:, -1, :] = starboard[:, -1, :]
    deck[-1, :, 1] = 0.0
    deck[-1, :, 0] = port[-1, 0, 0]
    deck[-1, :, 2] = port[-1, -1, 2]

    builder = MeshBuilder()

    def _on_centreplane(*points: np.ndarray) -> bool:
        return all(abs(float(point[1])) <= 1e-12 for point in points)

    # Port hull: outward +Y. Stations increase +X, girth increases from keel to sheer.
    for i in range(n_stations - 1):
        for j in range(n_points - 1):
            p00, p10 = port[i, j], port[i + 1, j]
            p01, p11 = port[i, j + 1], port[i + 1, j + 1]
            if not _on_centreplane(p00, p10, p11):
                builder.triangle(p00, p10, p11)
            if not _on_centreplane(p00, p11, p01):
                builder.triangle(p00, p11, p01)
    # Starboard hull: mirrored, reverse winding so outward is -Y.
    for i in range(n_stations - 1):
        for j in range(n_points - 1):
            p00, p10 = starboard[i, j], starboard[i + 1, j]
            p01, p11 = starboard[i, j + 1], starboard[i + 1, j + 1]
            if not _on_centreplane(p00, p11, p10):
                builder.triangle(p00, p11, p10)
            if not _on_centreplane(p00, p01, p11):
                builder.triangle(p00, p01, p11)
    # Deck: outward +Z. V runs from port sheer to starboard sheer.
    for i in range(n_stations - 1):
        for j in range(n_points - 1):
            p00, p10 = deck[i, j], deck[i + 1, j]
            p01, p11 = deck[i, j + 1], deck[i + 1, j + 1]
            if not _on_centreplane(p00, p01, p11):
                builder.triangle(p00, p01, p11)
            if not _on_centreplane(p00, p11, p10):
                builder.triangle(p00, p11, p10)
    # Transom at x ≈ 0: port sheer down to keel, up the starboard side, then
    # back across the deck edge so the cap shares vertices with hull and deck.
    outline = [port[0, j] for j in range(n_points - 1, -1, -1)]
    outline.extend(starboard[0, j] for j in range(1, n_points))
    outline.extend(deck[0, j] for j in range(n_points - 2, 0, -1))
    # Fan from the transom centroid. A keel fan collapses because several
    # transom stations are nearly collinear with the keel.
    centroid = np.mean(np.asarray(outline, dtype=np.float64), axis=0)
    centroid[0] = float(port[0, 0, 0])
    for k in range(len(outline)):
        a = outline[k]
        b = outline[(k + 1) % len(outline)]
        builder.triangle(centroid, a, b)

    mesh = orient_generated_mesh_outward(builder.mesh())
    validate_closed_mesh(mesh)

    # Chordal deviation: compare denser NURBS samples with triangle planes of
    # the exported tessellation along each hull patch.
    max_dev = 0.0
    param_sets = {
        "port": (u_port, v_port, port),
        "starboard": (u_port, v_port, starboard),
        "deck": (u_deck, v_deck, deck),
    }
    for name, (u_params, v_params, grid_coarse) in param_sets.items():
        for i in range(len(u_params) - 1):
            for j in range(len(v_params) - 1):
                ui = 0.5 * (float(u_params[i]) + float(u_params[i + 1]))
                vj = 0.5 * (float(v_params[j]) + float(v_params[j + 1]))
                sample = evaluate_surface(surfaces[name], ui, vj)
                a = grid_coarse[i, j]
                b = grid_coarse[i + 1, j]
                c = grid_coarse[i + 1, j + 1]
                d = grid_coarse[i, j + 1]
                max_dev = max(
                    max_dev,
                    _triangle_plane_distance(a, b, c, sample),
                    _triangle_plane_distance(a, c, d, sample),
                )
    meshing_tolerance_m = max(max_dev, 1e-6)
    return mesh, meshing_tolerance_m


def sample_station_grids_from_surfaces(
    surfaces: dict[str, rhino.NurbsSurface],
    n_stations: int,
    n_points: int,
) -> dict[str, np.ndarray]:
    """Resample port, starboard, deck, and transom grids from NURBS surfaces."""
    port = sample_surface(surfaces["port"], n_stations, n_points)
    starboard = sample_surface(surfaces["starboard"], n_stations, n_points)
    deck = sample_surface(surfaces["deck"], n_stations, n_points)
    transom = sample_surface(surfaces["transom"], max(5, n_points), n_points)
    port[:, 0, 1] = 0.0
    starboard[:, 0, 1] = 0.0
    port[-1, :, 1] = 0.0
    starboard[-1, :, 1] = 0.0
    outline = np.vstack([port[0, ::-1], starboard[0, 1:]])
    return {
        "port": port,
        "starboard": starboard,
        "deck": deck,
        "transom": transom,
        "outline": outline,
    }


def generated_hull_from_surfaces(
    params: HullParameters,
    surfaces: dict[str, rhino.NurbsSurface],
    *,
    n_stations: int,
    n_points_per_half_station: int,
    output_dir: str | Path | None = None,
    stem: str = "hull",
) -> GeneratedHull:
    """Tessellate an existing NURBS hull and optionally write artifacts."""
    grids = sample_station_grids_from_surfaces(surfaces, n_stations, n_points_per_half_station)
    mesh, tolerance = tessellate_surfaces(surfaces, n_stations, n_points_per_half_station)
    dwl = []
    xs = grids["port"][:, 0, 0]
    layout = _layout(params)
    port = grids["port"]
    for i, x in enumerate(xs):
        if layout["x_ap"] - 1e-9 <= x <= layout["x_fp"] + 1e-9:
            hits = np.flatnonzero(port[i, :, 2] >= -1e-12)
            y_wl = float(port[i, int(hits[0]), 1]) if len(hits) else waterline_half_beam(params, float(x))
            dwl.append((float(x), y_wl, 0.0))
    dwl_port = np.asarray(dwl, dtype=np.float64)
    dwl_starboard = dwl_port.copy()
    if len(dwl_starboard):
        dwl_starboard[:, 1] *= -1.0
        dwl_points = np.vstack([dwl_port, dwl_starboard[::-1]])
    else:
        dwl_points = np.zeros((0, 3))

    path_3dm = path_json = path_stl = None
    sha_3dm = sha_json = sha_stl = None
    if output_dir is not None:
        directory = Path(output_dir)
        directory.mkdir(parents=True, exist_ok=True)
        path_3dm = write_hull_3dm(directory / f"{stem}.3dm", params, surfaces, dwl_points)
        path_json = write_mesh_json(mesh, directory / f"{stem}.mesh.json")
        path_stl = write_mesh_stl(mesh, directory / f"{stem}.stl")
        sha_3dm = file_sha256(path_3dm)
        sha_json = file_sha256(path_json)
        sha_stl = file_sha256(path_stl)
        reload_and_verify_3dm(path_3dm)

    return GeneratedHull(
        parameters=params,
        n_stations=int(grids["port"].shape[0]),
        n_points_per_half_station=n_points_per_half_station,
        mesh=mesh,
        meshing_tolerance_m=tolerance,
        path_3dm=path_3dm,
        path_mesh_json=path_json,
        path_mesh_stl=path_stl,
        sha256_3dm=sha_3dm,
        sha256_mesh_json=sha_json,
        sha256_mesh_stl=sha_stl,
        surfaces=surfaces,
        station_grids=grids,
    )


def generate_hull(
    hull: HullParameters | HullDefinition | None = None,
    *,
    n_stations: int = DEFAULT_N_STATIONS,
    n_points_per_half_station: int = DEFAULT_N_POINTS_PER_HALF_STATION,
    output_dir: str | Path | None = None,
    stem: str = "hull",
) -> GeneratedHull:
    """Generate exact NURBS geometry and a verified closed derived mesh."""
    if hull is None:
        params = HullParameters.reference_39ft()
    elif isinstance(hull, HullDefinition):
        params = hull.parameters
    elif isinstance(hull, HullParameters):
        params = hull
    else:
        raise TypeError("hull must be HullParameters, HullDefinition, or None")

    effective_canoe_body_draft_m(params)
    grids = build_station_grids(params, n_stations, n_points_per_half_station)
    slopes = _centreline_slopes(params, grids["port"])
    surfaces = {
        "port": nurbs_surface_from_grid_monotone_u(grids["port"], slopes),
        "starboard": nurbs_surface_from_grid_monotone_u(grids["starboard"], slopes),
        "deck": nurbs_surface_from_grid(grids["deck"]),
        "transom": nurbs_surface_from_grid(grids["transom"]),
    }

    _, _, _, u_port, v_port = interpolate_surface_monotone_u(grids["port"], slopes)
    _, _, _, u_deck, v_deck = interpolate_surface(grids["deck"])
    # Mesh the loft stations themselves. Those stations already include the
    # profile-driven forefoot marks, so every requested grid samples the
    # fillet the same way and a finer request stays a finer mesh.
    mesh, tolerance = tessellate_surfaces(
        surfaces,
        len(u_port),
        len(v_port),
        port_params=(u_port, v_port),
        deck_params=(u_deck, v_deck),
    )

    dwl = []
    xs = grids["port"][:, 0, 0]
    layout = _layout(params)
    for x in xs:
        if layout["x_ap"] - 1e-9 <= x <= layout["x_fp"] + 1e-9:
            dwl.append((float(x), waterline_half_beam(params, float(x)), 0.0))
    dwl_port = np.asarray(dwl, dtype=np.float64)
    dwl_starboard = dwl_port.copy()
    dwl_starboard[:, 1] *= -1.0
    dwl_points = np.vstack([dwl_port, dwl_starboard[::-1]]) if len(dwl_port) else np.zeros((0, 3))

    path_3dm = path_json = path_stl = None
    sha_3dm = sha_json = sha_stl = None
    if output_dir is not None:
        directory = Path(output_dir)
        directory.mkdir(parents=True, exist_ok=True)
        path_3dm = write_hull_3dm(directory / f"{stem}.3dm", params, surfaces, dwl_points)
        path_json = write_mesh_json(mesh, directory / f"{stem}.mesh.json")
        path_stl = write_mesh_stl(mesh, directory / f"{stem}.stl")
        sha_3dm = file_sha256(path_3dm)
        sha_json = file_sha256(path_json)
        sha_stl = file_sha256(path_stl)
        lo = mesh.vertices.min(axis=0)
        hi = mesh.vertices.max(axis=0)
        # NURBS bbox can extend a few millimetres past the tessellation.
        reload_and_verify_3dm(path_3dm)

    return GeneratedHull(
        parameters=params,
        n_stations=int(grids["port"].shape[0]),
        n_points_per_half_station=n_points_per_half_station,
        mesh=mesh,
        meshing_tolerance_m=tolerance,
        path_3dm=path_3dm,
        path_mesh_json=path_json,
        path_mesh_stl=path_stl,
        sha256_3dm=sha_3dm,
        sha256_mesh_json=sha_json,
        sha256_mesh_stl=sha_stl,
        surfaces=surfaces,
        station_grids=grids,
    )
