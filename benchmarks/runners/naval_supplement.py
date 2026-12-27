"""Supplementary NavalToolbox checks on alternative tessellations.

These runs do not replace the canonical fixture results.
NavalToolbox is AGPL-3.0-or-later. Keep this script out of any distributed product.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
import navaltoolbox as nt

from reference.mesh import Mesh, file_hash, generate, write_stl
from runners.common import UNIT_TO_M
from runners.common import dump
from runners.naval_worker import obj, evaluate
from reference.analytic import solve


def main():
    raw = json.loads((ROOT/"results"/"raw_navaltoolbox.json").read_text())
    failed = sorted({r["fixture_id"] for r in raw["results"]
                     if r["status"] != "ok" and not r["fixture_id"].startswith("B05")})
    out = []
    tmp = ROOT/"results"/"supplement_meshes"
    tmp.mkdir(exist_ok=True)
    for fid in failed:
        data = json.loads((ROOT/"fixtures"/f"{fid}.json").read_text())
        shape = data["hull"]["shape"]
        dims = data["hull"]["parameters"]
        if shape == "ellipsoid":
            continue
        m = generate(shape, dims, 1)
        tr = data["transform"]
        a = np.asarray(tr["linear"], dtype=float)
        t = np.asarray(tr["translation_m"], dtype=float)
        faces = m.faces.copy()
        if np.linalg.det(a) < 0:
            faces = faces[:, [0, 2, 1]]
        stored = Mesh((m.vertices @ a.T+t)/UNIT_TO_M[tr["input_unit"]], faces)
        from reference.mesh import write_obj
        p = tmp/f"{fid}.obj"
        write_obj(stored, p)
        d = copy.deepcopy(data)
        d["geometry"]["files"]["obj"] = {"path": str(p.relative_to(ROOT)), "sha256": file_hash(p)}
        try:
            res = evaluate(obj(d))
        except Exception as e:
            res = {"status": "error", "values": {}, "message": str(e)}
        metrics = data.get("compare_metrics") or list(data["expected"])
        errors = {}
        tol = data["tolerance"]
        for k in metrics:
            if k in res.get("values", {}):
                e = data["expected"][k]
                power = {"volume": 3, "displacement": 3, "waterplane_area": 2,
                         "wetted_surface": 2, "i_t": 4, "i_l": 4}.get(k, 1)
                limit = max(tol["relative"]*abs(e), tol["absolute_scale"]*tol["characteristic_length_m"]**power)
                errors[k] = {"expected": e, "actual": res["values"][k],
                             "absolute_error": abs(res["values"][k]-e),
                             "pass": abs(res["values"][k]-e) <= limit}
        out.append({
            "fixture_id": fid,
            "description": "Same analytic polyhedron, one division per edge (minimal tessellation).",
            "triangles": len(m.faces),
            "status": res["status"],
            "message": res.get("message"),
            "all_returned_metrics_pass": bool(errors) and all(v["pass"] for v in errors.values()),
            "comparisons": errors,
        })

    stability = []
    dims = {"length": 10.0, "beam": 3.0, "depth": 2.0}
    for n in [1, 2, 3, 4]:
        p = tmp/f"barge_gz_{n}.stl"
        write_stl(generate("barge", dims, n), p)
        v = nt.Vessel(nt.Hull(str(p)))
        st = nt.StabilityCalculator(v, 1025.0)
        curve = st.gz_curve(30750.0, (0.0, 0.0, 0.8), [90.0], fixed_trim=0.0)
        stability.append({"refinement": n, "heel_deg": 90.0, "points": curve.points()})
    dump(ROOT/"results"/"naval_supplement.json", {"alternative_tessellations": out, "gz_90": stability})
    for p in tmp.iterdir():
        p.unlink()
    tmp.rmdir()


if __name__ == "__main__":
    main()
