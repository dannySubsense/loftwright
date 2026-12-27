"""Run the B01-B05 corpus and collect machine-readable results."""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np

from reference import analytic, mesh_solver
from reference.mesh import GeometryError, file_hash, read_obj, validate
from runners.common import assemble, clean_json, dump, prepare, world_plane
from schema.fixture import LENGTH_POWER, UNITS, canonical_hash, load_all, metric_tolerance

SOLVERS = ["baseline", "navaltoolbox", "freecad_ship", "freecad_ship_mesh"]


def env_path(name, default):
    return Path(os.environ.get(name, default))


def bench_venv():
    return env_path("LOFTWRIGHT_BENCH_VENV", ROOT/".venv-bench")


def naval_python():
    return env_path("LOFTWRIGHT_NAVAL_PYTHON", ROOT/".venv-naval"/"bin"/"python")


def freecad_cmd():
    return env_path("LOFTWRIGHT_FREECAD", ROOT/".freecad"/"usr"/"bin"/"freecadcmd")


def freecad_home():
    return env_path("LOFTWRIGHT_FREECAD_HOME", ROOT/".freecad"/"home")


def baseline_eval(f, intersection_cache=None):
    mesh, a, t = prepare(f)
    nw, hw, heel, trim = world_plane(f, a, t)
    # Native transformed input: solve in the input world frame.
    key = f.geometry.geometry_sha256
    if intersection_cache is not None and key in intersection_cache:
        validate(mesh, check_intersections=False)
    else:
        validate(mesh, check_intersections=True)
        if intersection_cache is not None:
            intersection_cache[key] = True

    cog = a @ np.asarray(f.loading.cog_m, dtype=float)+t
    # World waterline z at world x=y=0.
    draft = float(hw/nw[2])
    if f.calculation == "constant_volume_gz":
        draft, res = mesh_solver.constant_volume_mesh(
            mesh, f.loading.target_volume_m3, heel, trim, f.loading.density_kg_m3, cog, check=False)
    else:
        res = mesh_solver.solve_mesh(
            mesh, draft, heel, trim, f.loading.density_kg_m3, cog, check=False,
            curved=f.hull.shape == "ellipsoid")

    values, sources = assemble(
        f, a, t, volume=res["volume"], displacement=res["displacement"],
        cob_world=[res["lcb"], res["tcb"], res["vcb"]],
        area=res["waterplane_area"],
        fc_world=[res["lcf"], res["tcf"], 0.0],
        it_world=res["i_t"], il_world=res["i_l"],
        wet=res["wetted_surface"],
    )
    # assemble maps only x/y of the waterplane centroid; recover the third
    # coordinate from the waterplane to transform the full point correctly.
    fx, fy = res["lcf"], res["tcf"]
    fz = (hw-nw[0]*fx-nw[1]*fy)/nw[2]
    fc = a.T @ (np.array([fx, fy, fz])-t)
    values["lcf"], values["tcf"] = float(fc[0]), float(fc[1])
    if f.calculation == "constant_volume_gz":
        h_can = nw[2]*draft-float(nw @ t)
        nc = analytic.rotation(f.waterplane.heel_deg, f.waterplane.trim_deg)[2]
        values["equilibrium_draft"] = float(h_can/nc[2])
        sources["equilibrium_draft"] = "native bisection"
    return {"status": "ok", "values": values, "sources": sources}


def run_baseline(items):
    results = []
    cache = {}
    for item in items:
        f = item["fixture_obj"]
        for attempt in range(item["repeats"]):
            start = time.perf_counter()
            try:
                res = baseline_eval(f, cache)
            except GeometryError as e:
                res = {"status": "rejected", "values": {}, "error_code": e.code,
                       "error_type": type(e).__name__, "message": str(e)}
            except Exception as e:
                res = {"status": "error", "values": {}, "error_code": type(e).__name__,
                       "error_type": type(e).__name__, "message": str(e),
                       "traceback": traceback.format_exc()}
            res.update(fixture_id=f.id, attempt=attempt, runtime_s=time.perf_counter()-start)
            results.append(res)
            print(f"baseline {f.id} attempt={attempt} {res['status']} {res['runtime_s']:.3f}s", flush=True)
    return {"solver": {"name": "Batten clean-room mesh baseline", "version": mesh_solver.VERSION,
                       "license": "Original project code", "python": sys.version},
            "results": results}


def include(solver, f):
    if solver == "freecad_ship":
        return f.benchmark != "B05"
    if solver == "freecad_ship_mesh":
        if f.benchmark == "B05":
            return True
        if f.hull.shape != "ellipsoid":
            return f.benchmark in ("B01", "B02", "B04")
        return f.benchmark == "B04" and f.geometry.refinement <= 4
    return True


def repeats(solver, f):
    if f.benchmark == "B05":
        return 2
    if f.id in ("B01_barge_nominal", "B01_barge_combined", "B01_barge_gz_10",
                "B02_wedge_upright", "B04_ellipsoid_level_3"):
        return 2
    return 1


def verify_artifacts(fixtures):
    index = json.loads((ROOT/"fixtures"/"index.json").read_text())
    for f in fixtures:
        p = ROOT/"fixtures"/f"{f.id}.json"
        if file_hash(p) != index["fixtures"][f.id]:
            raise RuntimeError(f"fixture hash mismatch: {f.id}")
        for art in f.geometry.files.values():
            if file_hash(ROOT/art.path) != art.sha256:
                raise RuntimeError(f"geometry hash mismatch: {art.path}")
        if read_obj(ROOT/f.geometry.files["obj"].path).digest() != f.geometry.geometry_sha256:
            raise RuntimeError(f"geometry content mismatch: {f.id}")


def launch(solver, fixtures):
    items = []
    for f in fixtures:
        if include(solver, f):
            items.append({
                "fixture": f.model_dump(mode="json"),
                "mode": "brep" if solver == "freecad_ship" else "mesh",
                "repeats": repeats(solver, f),
            })
    req = ROOT/"results"/f"request_{solver}.json"
    out = ROOT/"results"/f"raw_{solver}.json"
    log = ROOT/"logs"/f"run_{solver}.log"
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if solver == "navaltoolbox":
        python = naval_python()
        if not python.exists():
            raise FileNotFoundError(
                f"NavalToolbox Python not found at {python}. Set LOFTWRIGHT_NAVAL_PYTHON.")
        cmd = [str(python), str(ROOT/"runners"/"naval_worker.py"), str(req), str(out)]
    else:
        freecad = freecad_cmd()
        if not freecad.exists():
            raise FileNotFoundError(
                f"FreeCAD command not found at {freecad}. Set LOFTWRIGHT_FREECAD.")
        home = freecad_home()
        home.mkdir(parents=True, exist_ok=True)
        env.update(HOME=str(home), BATTEN_REQUEST=str(req), BATTEN_OUTPUT=str(out))
        cmd = [str(freecad), str(ROOT/"runners"/"freecad_worker.py")]
    if out.exists():
        out.unlink()
    dump(req, {"items": items})
    (ROOT/"logs").mkdir(exist_ok=True)
    fh = log.open("w")
    p = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=fh, stderr=subprocess.STDOUT)
    return p, fh, cmd


def compare(f, solver, res):
    rows = []
    metrics = f.compare_metrics if f.compare_metrics is not None else list(f.expected)
    values = res.get("values", {})
    for k in metrics:
        expected = float(f.expected[k])
        actual = values.get(k)
        tol = metric_tolerance(f.tolerance, k, expected)
        if actual is None:
            status = "unsupported" if res["status"] in ("ok", "unsupported") else "fail"
            absolute = relative = None
        else:
            actual = float(actual)
            absolute = abs(actual-expected)
            relative = absolute/abs(expected) if expected != 0 else None
            status = "pass" if math.isfinite(actual) and absolute <= tol else "fail"
        rows.append({
            "metric": k, "unit": UNITS[k], "expected": expected, "actual": actual,
            "absolute_error": absolute, "relative_error": relative,
            "tolerance": tol, "status": status,
            "source": res.get("sources", {}).get(k),
        })
    return rows


def is_coarse(f):
    return f.benchmark == "B04" and f.hull.shape == "ellipsoid" and f.geometry.refinement < 6


def case_status(f, solver, res, rows, deterministic):
    if f.benchmark == "B05":
        if res["status"] != "rejected":
            return "fail"
        if solver == "baseline" and res.get("error_code") != f.expected_rejection.code:
            return "fail"
        return "pass" if deterministic else "fail"
    if res["status"] == "unsupported":
        return "unsupported"
    if res["status"] != "ok":
        return "fail"
    if any(r["status"] == "fail" for r in rows) or deterministic is False:
        return "fail"
    if rows and all(r["status"] == "unsupported" for r in rows):
        return "fail"
    return "pass"


def signature(res):
    return {
        "status": res.get("status"),
        "values": res.get("values", {}),
        "error_code": res.get("error_code"),
        "message": res.get("message"),
    }


def convergence(fixtures, cases):
    out = []
    fs = {f.id: f for f in fixtures}
    for solver in SOLVERS:
        seq = []
        for c in cases:
            f = fs[c["fixture_id"]]
            if c["solver"] == solver and f.benchmark == "B04" and f.hull.shape == "ellipsoid":
                seq.append((f, c))
        seq.sort(key=lambda x: x[0].geometry.refinement)
        for metric in ["volume", "vcb", "waterplane_area", "i_t", "i_l", "wetted_surface"]:
            levels = []
            prev = None
            for f, c in seq:
                row = next((r for r in c["comparisons"] if r["metric"] == metric), None)
                if row is None or row["actual"] is None:
                    levels.append({"fixture_id": f.id, "refinement": f.geometry.refinement,
                                   "triangles": f.geometry.triangles, "error": None, "order": None})
                    prev = None
                    continue
                err = row["absolute_error"]
                order = None
                if prev is not None and err > 1e-12 and prev[1] > 1e-12:
                    # Each icosphere subdivision halves the characteristic edge length.
                    order = math.log(prev[1]/err)/math.log(2**(f.geometry.refinement-prev[0]))
                levels.append({
                    "fixture_id": f.id, "refinement": f.geometry.refinement,
                    "triangles": f.geometry.triangles, "actual": row["actual"],
                    "expected": row["expected"], "error": err,
                    "relative_error": row["relative_error"], "order": order,
                })
                prev = (f.geometry.refinement, err)
            if seq:
                out.append({"solver": solver, "metric": metric, "levels": levels})
    return out


def environment():
    def freeze(py):
        try:
            p = subprocess.run(["uv", "pip", "freeze", "--python", str(py)],
                               capture_output=True, text=True, timeout=30)
            return p.stdout.splitlines()
        except Exception as e:
            return [str(e)]
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": sys.version,
        "cpu_count": os.cpu_count(),
        "core_packages": freeze(bench_venv()/"bin"/"python"),
        "navaltoolbox_packages": freeze(naval_python()),
    }


def numerically_repeatable(a, b):
    """Bitwise identity is recorded separately; gate repeatability at roundoff level."""
    if a.get("status") != b.get("status"):
        return False
    if a.get("error_code") != b.get("error_code") or a.get("message") != b.get("message"):
        return False
    av, bv = a.get("values", {}), b.get("values", {})
    if av.keys() != bv.keys():
        return False
    for k in av:
        if av[k] is None or bv[k] is None:
            if av[k] != bv[k]:
                return False
        elif not math.isclose(av[k], bv[k], rel_tol=1e-12, abs_tol=1e-12):
            return False
    return True


def collect(fixtures, raw, commands):
    fs = {f.id: f for f in fixtures}
    cases = []
    env = environment()
    for solver in SOLVERS:
        if solver not in raw:
            continue
        data = raw[solver]
        grouped = {}
        for r in data["results"]:
            grouped.setdefault(r["fixture_id"], []).append(r)
        for f in fixtures:
            if f.id not in grouped:
                continue
            attempts = sorted(grouped[f.id], key=lambda x: x["attempt"])
            res = attempts[0]
            deterministic = None
            repeatable = None
            if len(attempts) > 1:
                deterministic = all(signature(r) == signature(res) for r in attempts[1:])
                repeatable = all(numerically_repeatable(res, r) for r in attempts[1:])
            rows = [] if f.benchmark == "B05" else compare(f, solver, res)
            status = case_status(f, solver, res, rows, repeatable)
            geometry_mode = (
                "exact BRep" if solver == "freecad_ship" else
                "ASCII STL (NavalToolbox stores float32)" if solver == "navaltoolbox" else
                "faceted BRep converted from OBJ" if solver == "freecad_ship_mesh" else "OBJ float64"
            )
            cases.append({
                "test_id": f"{f.id}:{solver}",
                "fixture_id": f.id,
                "benchmark": f.benchmark,
                "solver": solver,
                "source_rights": f.source.model_dump(),
                "fixture_sha256": file_hash(ROOT/"fixtures"/f"{f.id}.json"),
                "geometry_sha256": f.geometry.geometry_sha256,
                "geometry_files": {k: v.model_dump() for k, v in f.geometry.files.items()},
                "geometry_mode": geometry_mode,
                "mesh": {"triangles": f.geometry.triangles, "refinement": f.geometry.refinement,
                         "sampled_deviation_m": f.geometry.max_vertex_deviation_m,
                         "tolerance_note": f.geometry.tolerance_note},
                "reference": {"method": f.reference_method, "version": analytic.VERSION},
                "solver_version": data["solver"],
                "solver_config": {"transform_mode": f.transform.mode,
                                  "input_unit": f.transform.input_unit,
                                  "external_prevalidation": False if solver != "baseline" else None},
                "status": status,
                "coarse_convergence_level": is_coarse(f),
                "solver_status": res["status"],
                "error_code": res.get("error_code"),
                "message": res.get("message"),
                "expected_rejection": f.expected_rejection.model_dump() if f.expected_rejection else None,
                "values": res.get("values", {}),
                "comparisons": rows,
                "diagnostics": res.get("diagnostics", {}),
                "runtime_s": res.get("runtime_s"),
                "determinism": {"runs": len(attempts), "identical": deterministic, "numerically_repeatable": repeatable},
                "log": f"logs/run_{solver}.log",
                "review": {"status": "pending", "reviewer": None,
                           "note": "Provisional tolerances; naval architect review required."},
            })

    conv = convergence(fixtures, cases)

    # Compare external mesh solvers with the baseline on the same mesh to
    # separate solver differences from tessellation error.
    base = {c["fixture_id"]: c for c in cases if c["solver"] == "baseline"}
    for c in cases:
        b = base.get(c["fixture_id"])
        if c["solver"] in ("navaltoolbox", "freecad_ship_mesh") and b and b["solver_status"] == "ok":
            diffs = {}
            for k, v in c["values"].items():
                if k in b["values"] and v is not None:
                    diffs[k] = abs(v-b["values"][k])
            c["absolute_difference_from_same_mesh_baseline"] = diffs

    # Invariance against each solver's own base fixture.
    lookup = {(c["solver"], c["fixture_id"]): c for c in cases}
    invariance = []
    for c in cases:
        f = fs[c["fixture_id"]]
        if f.benchmark != "B03" or not f.base_fixture:
            continue
        b = lookup.get((c["solver"], f.base_fixture))
        if not b:
            continue
        entry = {"solver": c["solver"], "fixture_id": f.id, "base_fixture": f.base_fixture,
                 "status": "unavailable", "max_scaled_difference": None, "differences": {}}
        if c["solver_status"] == "ok" and b["solver_status"] == "ok":
            scale = f.hull.parameters.length/fs[f.base_fixture].hull.parameters.length
            metrics = f.compare_metrics or list(f.expected)
            worst = 0.0
            ok = True
            for k in metrics:
                if k in c["values"] and k in b["values"]:
                    power = LENGTH_POWER.get(k, 1)
                    normalized = c["values"][k]/scale**power
                    diff = abs(normalized-b["values"][k])
                    tol = metric_tolerance(f.tolerance, k, b["values"][k])
                    entry["differences"][k] = diff
                    worst = max(worst, diff/tol)
                    ok = ok and diff <= tol
            entry["status"] = "pass" if ok else "fail"
            entry["max_scaled_difference"] = worst
        invariance.append(entry)

    summary = {}
    for solver in SOLVERS:
        summary[solver] = {}
        for bench in ["B01", "B02", "B03", "B04", "B05"]:
            cc = [c for c in cases if c["solver"] == solver and c["benchmark"] == bench]
            if not cc:
                summary[solver][bench] = {"status": "not_run", "cases": 0}
                continue
            gated = [c for c in cc if not c["coarse_convergence_level"]]
            if solver == "freecad_ship_mesh" and bench == "B04":
                # Faceted FreeCAD is limited to level 4; assess its finest executed level.
                ell = [c for c in cc if fs[c["fixture_id"]].hull.shape == "ellipsoid"]
                finest = max(ell, key=lambda c: fs[c["fixture_id"]].geometry.refinement) if ell else None
                gated = [c for c in cc if fs[c["fixture_id"]].hull.shape != "ellipsoid"]
                if finest:
                    gated.append(finest)
            counts = {s: sum(c["status"] == s for c in cc)
                      for s in ["pass", "fail", "unsupported"]}
            failed = [c["fixture_id"] for c in gated if c["status"] == "fail"]
            status = "fail" if failed else "pass"
            extra = {}
            if bench == "B04":
                orders = {}
                for cv in conv:
                    if cv["solver"] == solver:
                        valid = [l["order"] for l in cv["levels"] if l["order"] is not None]
                        orders[cv["metric"]] = valid[-1] if valid else None
                extra["final_orders"] = orders
                if solver != "freecad_ship":
                    vo = orders.get("volume")
                    if vo is None or not 1.5 <= vo <= 2.5:
                        status = "fail"
                        extra["convergence_gate"] = "fail"
                    else:
                        extra["convergence_gate"] = "pass"
            if bench == "B03":
                inv_fail = [i["fixture_id"] for i in invariance
                            if i["solver"] == solver and i["status"] == "fail"]
                extra["invariance_failures"] = inv_fail
                if inv_fail:
                    status = "fail"
            summary[solver][bench] = {
                "status": status, "cases": len(cc), **counts,
                "gated_cases": len(gated), "gated_failures": failed, **extra,
            }

    return {
        "schema_version": "1.0.0",
        "generated_at": datetime.now(ZoneInfo("Asia/Singapore")).isoformat(),
        "tolerance_policy": {
            "status": "provisional_pending_naval_architect_review",
            "planar": {"relative": 2e-5, "absolute_scale": 2e-5},
            "curved": {"relative": 0.005, "absolute_scale": 0.002},
            "definition": "abs(actual-expected) <= max(relative*abs(expected), absolute_scale*characteristic_length**power)",
            "relative_error": "null when expected value is exactly zero",
        },
        "environment": env,
        "commands": commands,
        "solvers": {s: raw[s]["solver"] for s in raw},
        "summary": summary,
        "convergence": conv,
        "invariance": invariance,
        "cases": cases,
    }


def preserve_unselected_solvers(result, raw, args):
    """Keep recorded entries for solvers that were not rerun and have no local raw file."""
    path = ROOT/"results"/"b01_b05_results.json"
    if not path.exists():
        return
    previous = json.loads(path.read_text())
    selected = set(SOLVERS if args.collect_only else args.solvers)
    missing = [s for s in SOLVERS if s not in raw and s not in selected]
    if not missing:
        return
    result["cases"] = [c for c in result["cases"] if c["solver"] not in missing]
    result["cases"].extend(c for c in previous.get("cases", []) if c.get("solver") in missing)
    result["convergence"] = [c for c in result["convergence"] if c.get("solver") not in missing]
    result["convergence"].extend(c for c in previous.get("convergence", []) if c.get("solver") in missing)
    result["invariance"] = [c for c in result["invariance"] if c.get("solver") not in missing]
    result["invariance"].extend(c for c in previous.get("invariance", []) if c.get("solver") in missing)
    for solver in missing:
        if solver in previous.get("solvers", {}):
            result["solvers"][solver] = previous["solvers"][solver]
        if solver in previous.get("summary", {}):
            result["summary"][solver] = previous["summary"][solver]
        if solver in previous.get("commands", {}):
            result["commands"][solver] = previous["commands"][solver]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--solvers", nargs="+", choices=SOLVERS, default=SOLVERS)
    ap.add_argument("--collect-only", action="store_true")
    ap.add_argument("--reuse", action="store_true", help="reuse raw results for solvers not selected")
    args = ap.parse_args()
    if set(args.solvers) != set(SOLVERS):
        args.reuse = True
    fixtures = load_all()
    verify_artifacts(fixtures)
    (ROOT/"results").mkdir(exist_ok=True)
    (ROOT/"logs").mkdir(exist_ok=True)
    raw = {}
    commands = {}
    cmdfile = ROOT/"results"/"commands.json"
    if (args.collect_only or args.reuse) and cmdfile.exists():
        commands = json.loads(cmdfile.read_text())

    if not args.collect_only:
        running = {}
        for s in args.solvers:
            if s != "baseline":
                running[s] = launch(s, fixtures)
                commands[s] = running[s][2]
        if "baseline" in args.solvers:
            items = [{"fixture_obj": f, "repeats": repeats("baseline", f)} for f in fixtures]
            commands["baseline"] = [str(bench_venv()/"bin"/"python"), "-m", "runners.run_suite"]
            with (ROOT/"logs"/"run_baseline.log").open("w") as log:
                old = sys.stdout
                sys.stdout = log
                try:
                    raw["baseline"] = run_baseline(items)
                finally:
                    sys.stdout = old
            dump(ROOT/"results"/"raw_baseline.json", raw["baseline"])
        for s, (p, fh, cmd) in running.items():
            try:
                code = p.wait(timeout=1200)
            except subprocess.TimeoutExpired:
                p.kill()
                code = p.wait()
            fh.close()
            print(f"{s} exited {code}", flush=True)
        dump(cmdfile, commands)

    for s in SOLVERS:
        p = ROOT/"results"/f"raw_{s}.json"
        if s not in raw and p.exists() and (args.collect_only or args.reuse or s in args.solvers):
            data = json.loads(p.read_text())
            if "solver" not in data:
                print(f"warning: incomplete raw results for {s}", file=sys.stderr)
                continue
            raw[s] = data
    result = collect(fixtures, raw, commands)
    preserve_unselected_solvers(result, raw, args)
    dump(ROOT/"results"/"b01_b05_results.json", result)
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
