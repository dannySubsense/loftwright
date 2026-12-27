"""Shared input preparation. Contains no third-party solver imports."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from reference.analytic import plane, rotation
from reference.mesh import Mesh, read_obj
ROOT = Path(__file__).resolve().parents[1]
UNIT_TO_M = {"m": 1.0, "mm": 0.001, "cm": 0.01, "ft": 0.3048}


def prepare(f):
    """Return solver-input mesh in metres and the effective fixture transform."""
    stored = read_obj(ROOT/f.geometry.files["obj"].path)
    tr = f.transform
    a = np.asarray(tr.linear, dtype=float)
    t = np.asarray(tr.translation_m, dtype=float)
    vertices = stored.vertices*UNIT_TO_M[tr.input_unit]
    faces = stored.faces.copy()
    if tr.mode == "normalize":
        vertices = (vertices-t) @ a
        if np.linalg.det(a) < 0:
            faces = faces[:, [0, 2, 1]]
        a = np.eye(3)
        t = np.zeros(3)
    return Mesh(vertices, faces), a, t


def world_plane(f, a, t):
    w = f.waterplane
    n, h = plane(w.heel_deg, w.trim_deg, w.draft_m)
    nw = a @ n
    hw = float(h+nw @ t)
    trim = math.degrees(math.asin(float(np.clip(-nw[0], -1, 1))))
    heel = math.degrees(math.atan2(float(nw[1]), float(nw[2])))
    if np.array_equal(a, np.eye(3)):
        return nw, hw, float(f.waterplane.heel_deg), float(f.waterplane.trim_deg)
    # Preserve exact zeros for upright cases.
    if abs(trim) < 1e-13:
        trim = 0.0
    if abs(heel) < 1e-13:
        heel = 0.0
    return nw, hw, heel, trim


def to_canonical(p, a, t):
    return a.T @ (np.asarray(p, dtype=float)-t)


def axis_mapping(a):
    """Map solver inertia axes to canonical axes.

    Returns 'same', 'swap', or None when solver axes are not aligned.
    """
    if abs(a[0, 1]) < 1e-12 and abs(a[1, 0]) < 1e-12:
        return "same"
    if abs(a[0, 0]) < 1e-12 and abs(a[1, 1]) < 1e-12:
        return "swap"
    return None


def assemble(f, a, t, *, volume, displacement, cob_world, area, fc_world,
             it_world, il_world, wet, derived=()):
    """Convert solver outputs to canonical body coordinates.

    Only quantities actually returned by the solver, or explicitly labelled
    algebraic derivatives of those quantities, are included.
    """
    out = {}
    sources = {}

    def put(k, v, source="native"):
        if v is not None:
            out[k] = float(v)
            sources[k] = source

    put("volume", volume)
    put("displacement", displacement)
    cob = None
    if cob_world is not None:
        cob = to_canonical(cob_world, a, t)
        put("lcb", cob[0]); put("tcb", cob[1]); put("vcb", cob[2])
        put("kb", cob[2], "derived: body-frame VCB relative to canonical keel z=0")
    put("waterplane_area", area)
    if fc_world is not None:
        fc = to_canonical(fc_world, a, t)
        put("lcf", fc[0]); put("tcf", fc[1])

    mapping = axis_mapping(a)
    if mapping == "swap":
        it, il = il_world, it_world
    elif mapping == "same":
        it, il = it_world, il_world
    else:
        it = il = None

    for name, val in [("i_t", it), ("i_l", il)]:
        put(name, val, "derived: BM * volume" if name in derived else "native")
    if volume:
        for suffix, val in [("t", it), ("l", il)]:
            if val is not None:
                bm = val/volume
                put("bm_"+suffix, bm, "derived: inertia / volume")
                if cob is not None:
                    put("km_"+suffix, cob[2]+bm, "derived: KB + BM")
                    put("gm_"+suffix, cob[2]+bm-f.loading.cog_m[2], "derived: KM - KG")
    put("wetted_surface", wet)
    if cob is not None:
        r = rotation(f.waterplane.heel_deg, f.waterplane.trim_deg)
        g = np.asarray(f.loading.cog_m, dtype=float)
        put("gz", (g-cob) @ r[1], "derived: horizontal arm between solver COB and specified COG")
        put("longitudinal_arm", (cob-g) @ r[0], "derived: horizontal arm between solver COB and specified COG")
    return out, sources


def clean_json(x):
    if isinstance(x, dict):
        return {str(k): clean_json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean_json(v) for v in x]
    if isinstance(x, np.ndarray):
        return clean_json(x.tolist())
    if isinstance(x, (np.floating,)):
        x = float(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x


def dump(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(clean_json(data), indent=2, allow_nan=False)+"\n")
