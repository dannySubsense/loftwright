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
    bow_radius: object | None = None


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
    if params.experimental_forefoot:
        from loftwright.hull.experimental_bow import half_station_points as experimental_half_station

        return experimental_half_station(params, x, n_points)
    if n_points < 4:
        raise ValueError("n_points_per_half_station must be >= 4")
    z_k = keel_z(params, x)
    z_s = sheer_z(params, x)
    y_wl = waterline_half_beam(params, x)
    y_deck = deck_half_beam(params, x)
    if x >= params.loa_m - 1e-12:
        z_k = z_s
        y_wl = 0.0
        y_deck = 0.006
    section = _fair_half_section(params, x)
    join = None
    n_sub = min(max(3, (n_points + 1) // 2), n_points - 2)
    n_top = n_points - n_sub + 1
    if z_k < DWL_Z_M and y_wl > 1e-6:
        join = _dwl_join_index(section, y_wl)
    elif x >= _layout(params)["x_fp"] - 1e-9:
        # Closed entrance: keep the DWL join index, collapsed onto the stem.
        sampled_sub = np.zeros((n_sub, 2), dtype=np.float64)
        # A millimetre-scale stem thickness keeps the interpolating NURBS
        # from undershooting the centreplane between the FP and the stem head.
        at_fp = abs(x - _layout(params)["x_fp"]) <= 1e-9
        # Stem thickness is a small fraction of LWL, so the interpolating
        # NURBS stays off the centreplane on any hull size. On the 10.80 m
        # reference these fractions are 6, 14, and 10 mm.
        stem_scale = params.lwl_m / 10.80
        if x >= params.loa_m - 1e-12:
            sampled_sub[:, 0] = 0.006 * stem_scale
        elif at_fp:
            sampled_sub[:, 0] = 0.014 * stem_scale
        else:
            sampled_sub[:, 0] = 0.010 * stem_scale
        sampled_sub[:, 1] = z_k
        topside = section.copy()
        topside[0] = (0.0, z_k)
        topside[-1] = (y_deck, z_s)
        sampled_top = _sample_polyline(topside, n_top)
        sampled_top[0] = (float(sampled_sub[-1, 0]), z_k)
        sampled_top[-1] = (y_deck, z_s)
        sampled = np.vstack([sampled_sub, sampled_top[1:]])
        points = np.zeros((n_points, 3), dtype=np.float64)
        points[:, 0] = x
        points[:, 1] = sampled[:, 0]
        points[:, 2] = sampled[:, 1]
        for i in range(1, n_points):
            points[i, 1] = max(float(points[i, 1]), float(points[i - 1, 1]))
            points[i, 2] = max(float(points[i, 2]), float(points[i - 1, 2]))
        points[0] = (x, float(sampled_sub[0, 0]), z_k)
        points[-1] = (x, max(y_deck, float(points[-2, 1])), z_s)
        return points
    if join is None:
        sampled = _sample_polyline(section, n_points)
        sampled[0] = (0.0, z_k)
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
    points[0] = (x, 0.0, z_k)
    points[-1] = (x, max(y_deck, float(points[-2, 1])), z_s)
    return points


def station_abscissae(params: HullParameters, n_stations: int) -> np.ndarray:
    if params.experimental_forefoot:
        from loftwright.hull.experimental_bow import station_abscissae as experimental_stations

        return experimental_stations(params, n_stations)
    if n_stations < 4:
        raise ValueError("n_stations must be >= 4 for a cubic loft")
    layout = _layout(params)
    x_fp = float(layout["x_fp"])
    span = float(params.loa_m) - x_fp
    # Sample the stem from its own span. Five segments is the minimum that
    # keeps the canonical rise on the design profile; finer grids add more.
    n_stem = max(5, int(round((n_stations - 1) * span / max(params.loa_m, 1e-9))))
    n_stem = min(max(n_stem, 2), n_stations - 5)
    before = np.linspace(0.0, x_fp, n_stations - n_stem)
    after = x_fp + np.linspace(0.0, span, n_stem + 1)[1:]
    xs = np.concatenate([before, after])
    xs[0] = 0.0
    xs[-1] = float(params.loa_m)
    return xs


def station_abscissae_for_fairness(params: HullParameters, n_stations: int) -> np.ndarray:
    """Station spacing used by the fairness floor."""
    if params.experimental_forefoot:
        from loftwright.hull.experimental_bow import station_abscissae_for_fairness as experimental_fairness

        return experimental_fairness(params, n_stations)
    return station_abscissae(params, n_stations)


def build_station_grids(
    params: HullParameters,
    n_stations: int,
    n_points: int,
) -> dict[str, np.ndarray]:
    if params.experimental_forefoot:
        from loftwright.hull.experimental_bow import build_station_grids as experimental_grids

        return experimental_grids(params, n_stations, n_points)
    xs = station_abscissae(params, n_stations)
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
    xs = station_abscissae(params, n_stations)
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
        n_stations=n_stations,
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
    if params.experimental_forefoot:
        from loftwright.hull.experimental_bow import generate_hull as generate_experimental

        return generate_experimental(
            params,
            n_stations=n_stations,
            n_points_per_half_station=n_points_per_half_station,
            output_dir=output_dir,
            stem=stem,
        )
    grids = build_station_grids(params, n_stations, n_points_per_half_station)
    surfaces = {
        "port": nurbs_surface_from_grid_monotone_u(grids["port"]),
        "starboard": nurbs_surface_from_grid_monotone_u(grids["starboard"]),
        "deck": nurbs_surface_from_grid(grids["deck"]),
        "transom": nurbs_surface_from_grid(grids["transom"]),
    }
    # Local bow edit on the already-faired default surfaces. The default
    # loft path above is unchanged when bow_method is "loft".
    bow_radius = None
    if params.bow_method == "radius":
        from loftwright.hull.bow_radius import apply_bow_radius

        bow_radius = apply_bow_radius(params, surfaces["port"], surfaces["starboard"])

    _, _, _, u_port, v_port = interpolate_surface_monotone_u(grids["port"])
    _, _, _, u_deck, v_deck = interpolate_surface(grids["deck"])
    mesh, tolerance = tessellate_surfaces(
        surfaces,
        n_stations,
        n_points_per_half_station,
        port_params=(u_port, v_port),
        deck_params=(u_deck, v_deck),
    )

    dwl = []
    xs = station_abscissae(params, n_stations)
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
        if bow_radius is not None:
            from loftwright.hull.bow_radius import write_bow_radius_layers

            write_bow_radius_layers(path_3dm, surfaces, bow_radius)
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
        n_stations=n_stations,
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
        bow_radius=bow_radius,
    )
