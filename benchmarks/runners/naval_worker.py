"""External NavalToolbox benchmark process.

NavalToolbox is AGPL-3.0-or-later. This worker and naval_supplement.py are
local benchmark comparators only. Do not import them from product code, and
do not distribute them as part of the Rhino workbench.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
import navaltoolbox as nt

from reference.analytic import rotation
from reference.mesh import write_stl
from runners.common import assemble, dump, prepare, to_canonical, world_plane


class Obj(types.SimpleNamespace):
    def __getitem__(self, key):
        return getattr(self, key)


def obj(d):
    if isinstance(d, dict):
        return Obj(**{k: obj(v) for k, v in d.items()})
    if isinstance(d, list):
        return [obj(v) for v in d]
    return d


def get(s, name):
    x = getattr(s, name)
    return x() if callable(x) else x


def evaluate(f):
    mesh, a, t = prepare(f)
    nw, hw, heel, trim = world_plane(f, a, t)
    with tempfile.TemporaryDirectory(prefix="batten-nt-") as td:
        path = Path(td)/"input.stl"
        write_stl(mesh, path)
        hull = nt.Hull(str(path))
    vessel = nt.Vessel(hull)
    bounds = vessel.get_bounds()
    px = (get(vessel, 'ap')+get(vessel, 'fp'))/2
    py = (bounds[2]+bounds[3])/2
    loaded = np.asarray(hull.get_vertices(), dtype=float)
    diagnostics = {
        "loaded_triangles": hull.num_triangles(),
        "loaded_vertices": hull.num_vertices(),
        "bounds": list(bounds),
        "heel_deg": heel,
        "trim_deg": trim,
    }
    if len(loaded) and len(mesh.vertices):
        # STL readers store float32 coordinates. Report the maximum distance
        # from each loaded vertex to the nearest stored input vertex is costly;
        # use the float32 rounding of the input as the conversion estimate.
        diagnostics["max_float32_rounding_m"] = float(
            np.max(np.abs(mesh.vertices.astype(np.float32).astype(float)-mesh.vertices)))

    density = f.loading.density_kg_m3
    calc = nt.HydrostaticsCalculator(vessel, density)
    cog = a @ np.asarray(f.loading.cog_m, dtype=float)+t

    native_gz = None
    if f.calculation == "constant_volume_gz":
        mass = f.loading.target_volume_m3*density
        stab = nt.StabilityCalculator(vessel, density)
        curve = stab.gz_curve(float(mass), tuple(float(x) for x in cog), [float(heel)], fixed_trim=float(trim))
        points = curve.get_stability_points()
        if not points:
            raise ValueError("NavalToolbox returned no GZ point")
        p = points[0]
        draft = float(p.draft)
        native_gz = float(p.gz)
        diagnostics["stability_point"] = {"heel": p.heel, "draft": p.draft, "trim": p.trim, "gz": p.gz}
        if abs(float(p.trim)-trim) > 1e-8:
            raise ValueError(f"NavalToolbox returned unexpected trim {p.trim}")
    else:
        draft = float((hw-nw[0]*px-nw[1]*py)/nw[2])

    diagnostics["draft"] = draft
    s = calc.from_draft(draft, float(trim), float(heel))
    r = rotation(heel, trim)
    pivot = np.array([px, py, draft])

    def inverse(p):
        return pivot+r.T @ (np.asarray(p, dtype=float)-pivot)

    cob = inverse(get(s, "cob"))
    volume = float(s.volume)
    # NavalToolbox exposes only the longitudinal waterplane centroid.
    values, sources = assemble(
        f, a, t,
        volume=volume,
        displacement=float(s.displacement),
        cob_world=cob,
        area=float(s.waterplane_area),
        fc_world=None,
        it_world=float(s.bmt)*volume,
        il_world=float(s.bml)*volume,
        wet=float(s.wetted_surface_area),
        derived=("i_t", "i_l"),
    )
    lcf_world = float(s.lcf)
    diagnostics["native_lcf_rotated_frame"] = lcf_world
    diagnostics["native_cob_rotated_frame"] = list(get(s, "cob"))

    # Recover LCF when the canonical x axis aligns with the solver x axis and
    # the solver's reported LCF is sufficient. In general one coordinate is
    # insufficient to invert a 3D rotation.
    if heel == 0 and trim == 0 and abs(a[0, 1]) < 1e-12:
        # x_world = a00*x + a01*y + tx
        values["lcf"] = float((lcf_world-t[0])/a[0, 0])
        sources["lcf"] = "native"
    elif heel == 0 and abs(a[0, 1]) < 1e-12:
        # Pure trim: z in rotated frame equals draft. y is unchanged.
        x_rot = lcf_world
        q = np.array([x_rot, py, draft])
        world = inverse(q)
        values["lcf"] = float(to_canonical(world, a, t)[0])
        sources["lcf"] = "native, inverse-rotated to body frame"

    if f.calculation == "constant_volume_gz":
        values["gz"] = native_gz
        sources["gz"] = "native StabilityCalculator.gz_curve"
        h_actual = float(nw @ pivot)
        h_can = h_actual-float(nw @ t)
        nc = rotation(f.waterplane.heel_deg, f.waterplane.trim_deg)[2]
        values["equilibrium_draft"] = float(h_can/nc[2])
        sources["equilibrium_draft"] = "derived: converted NavalToolbox draft to canonical waterplane"

    return {"status": "ok", "values": values, "sources": sources, "diagnostics": diagnostics}


def run_one(item, attempt):
    f = obj(item["fixture"])
    start = time.perf_counter()
    try:
        res = evaluate(f)
    except BaseException as e:
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        res = {"status": "error" if isinstance(e, (TypeError, AttributeError, KeyError)) else "rejected", "values": {}, "error_type": type(e).__name__,
               "error_code": type(e).__name__, "message": str(e),
               "traceback": traceback.format_exc(limit=5)}
    res.update(fixture_id=f.id, attempt=attempt, runtime_s=time.perf_counter()-start)
    return res


def main():
    request = json.loads(Path(sys.argv[1]).read_text())
    output = Path(sys.argv[2])
    if request.get("single"):
        dump(output, run_one(request["items"][0], request.get("attempt", 0)))
        return
    results = []
    for item in request["items"]:
        for attempt in range(item.get("repeats", 1)):
            if item["fixture"]["benchmark"] == "B05":
                with tempfile.TemporaryDirectory(prefix="batten-nt-case-") as td:
                    req = Path(td)/"req.json"
                    out = Path(td)/"res.json"
                    req.write_text(json.dumps({"single": True, "items": [item], "attempt": attempt}))
                    try:
                        stdout_path = Path(td)/"stdout.txt"
                        stderr_path = Path(td)/"stderr.txt"
                        with stdout_path.open("w") as stdout_fh, stderr_path.open("w") as stderr_fh:
                            p = subprocess.run([sys.executable, __file__, str(req), str(out)],
                                               stdout=stdout_fh, stderr=stderr_fh, text=True, timeout=30)
                        if p.returncode == 0 and out.exists():
                            res = json.loads(out.read_text())
                        else:
                            err = stderr_path.read_text(errors="replace")[-2000:]
                            res = {"status": "crash", "values": {}, "error_code": "CRASH",
                                   "message": f"process exit {p.returncode}: {err}",
                                   "fixture_id": item["fixture"]["id"], "attempt": attempt, "runtime_s": None}
                    except subprocess.TimeoutExpired:
                        res = {"status": "crash", "values": {}, "error_code": "TIMEOUT",
                               "message": "timeout after 30 s", "fixture_id": item["fixture"]["id"],
                               "attempt": attempt, "runtime_s": 30.0}
            else:
                res = run_one(item, attempt)
            results.append(res)
            print(f"naval {res['fixture_id']} attempt={attempt} {res['status']} {res['runtime_s']}", flush=True)

    dist = importlib.metadata.distribution("navaltoolbox")
    ext = Path(nt.__file__).parent
    binaries = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in ext.glob("*.so")}
    wheel = dist.read_text("WHEEL")
    dump(output, {
        "solver": {
            "name": "NavalToolbox",
            "version": dist.version,
            "commit": "6802d75ae8a977ec6c503c6464b8a1bd2fce858c",
            "tag": "v0.10.0",
            "installation": "PyPI prebuilt wheel navaltoolbox==0.10.0",
            "wheel_metadata": wheel,
            "binary_sha256": binaries,
            "license": "AGPL-3.0-or-later",
            "python": sys.version,
        },
        "results": results,
    })


if __name__ == "__main__":
    main()
