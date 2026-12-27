"""Generate the Markdown benchmark report and a flat CSV from recorded results."""
from __future__ import annotations

import csv
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from runners.common import dump
from schema.fixture import load_all

SOLVERS = ["baseline", "navaltoolbox", "freecad_ship", "freecad_ship_mesh"]
NAMES = {
    "baseline": "Clean-room mesh",
    "navaltoolbox": "NavalToolbox",
    "freecad_ship": "FreeCAD Ship BRep",
    "freecad_ship_mesh": "FreeCAD Ship faceted",
}


def num(x):
    if x is None:
        return "—"
    if x == 0:
        return "0"
    if abs(x) >= 1e5 or abs(x) < 1e-3:
        return f"{x:.4e}"
    return f"{x:.7g}"


def esc(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def main():
    path = ROOT/"results"/"b01_b05_results.json"
    d = json.loads(path.read_text())
    fixtures = load_all()
    cases = {(c["solver"], c["fixture_id"]): c for c in d["cases"]}
    supp = json.loads((ROOT/"results"/"naval_supplement.json").read_text())
    d["supplementary"] = {"navaltoolbox": supp}
    d["installation_provenance"] = {
        "navaltoolbox_wheel": "external/prebuilt/navaltoolbox-0.10.0-cp313-cp313-manylinux_2_28_x86_64.whl",
        "navaltoolbox_wheel_sha256": "d11317426c2831727223c2600087c9722cd4528c4a3dc5b2cf96676024aed231",
        "freecad_appimage": "FreeCAD_26.3-Linux-x86_64.AppImage",
        "freecad_appimage_sha256": "e2028091b1e4168ce75f62f49e9a6694932f7865911a712efed1368ee96c39b2",
    }
    pytest_log_path = ROOT/"logs"/"pytest.log"
    if pytest_log_path.exists():
        pytest_log = pytest_log_path.read_text().strip().splitlines()
        summary = pytest_log[-1] if pytest_log else "pytest log is empty"
    else:
        summary = "pytest log was not generated"
    d["tests"] = {"command": ".venv-bench/bin/python -m pytest -q tests", "summary": summary}
    dump(path, d)

    with (ROOT/"results"/"b01_b05_comparisons.csv").open("w", newline="") as fh:
        fields = ["benchmark", "fixture_id", "solver", "case_status", "metric", "unit",
                  "expected", "actual", "absolute_error", "relative_error", "tolerance", "status", "source"]
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for c in d["cases"]:
            for r in c["comparisons"]:
                w.writerow({"benchmark": c["benchmark"], "fixture_id": c["fixture_id"],
                            "solver": c["solver"], "case_status": c["status"], **r})

    L = []
    add = L.append

    def row(cells):
        add("| " + " | ".join(esc(c) for c in cells) + " |")

    def table(headers):
        row(headers)
        row(["---"]*len(headers))

    add("# Phase 0 analytic hydrostatics benchmarks B01–B05")
    add("")
    add(f"Run completed {d['generated_at']} (Asia/Singapore). The corpus contains {len(fixtures)} original fixtures.")
    add("")
    add("The clean-room mesh baseline passed every gated benchmark. NavalToolbox and FreeCAD Ship each failed some cases, for different reasons described below. These are numerical verification results against analytic geometry, not validation against physical measurements.")
    add("")
    add("## Summary")
    add("")
    add("Each cell gives the benchmark outcome and the number of passing / failing / unsupported fixtures. For B04, the outcome uses the finest ellipsoid mesh, the planar barge meshes, and the convergence order. Coarse ellipsoid results remain listed as failures where they exceed the accuracy tolerance.")
    add("")
    table(["Benchmark"]+[NAMES[s] for s in SOLVERS])
    for b in ["B01", "B02", "B03", "B04", "B05"]:
        cells = []
        for s in SOLVERS:
            v = d["summary"][s][b]
            cells.append("not run" if v["status"] == "not_run" else
                         f"**{v['status'].upper()}** ({v['pass']} / {v['fail']} / {v['unsupported']})")
        row([b]+cells)
    add("")
    add("FreeCAD Ship B05 used the faceted path because the invalid inputs are defective meshes. The faceted FreeCAD path also ran planar B01/B02 cases and the first four ellipsoid refinement levels; converting finer ellipsoid meshes into individual CAD faces is slow.")
    add("")

    notes = (ROOT/"runners"/"report_notes.md").read_text()
    ok = sum(x["all_returned_metrics_pass"] for x in supp["alternative_tessellations"])
    notes = notes.replace("{{SUPPLEMENT}}", f"{ok} of {len(supp['alternative_tessellations'])}")
    notes = notes.replace("{{PLATFORM}}", d["environment"]["platform"])
    add(notes.rstrip())
    add("")

    add("## B04 convergence")
    add("")
    add("Ellipsoid at 1.3 m draft. Each refinement halves the characteristic mesh size. Order = log2(previous error / current error).")
    add("")
    table(["Solver", "Triangles", "Volume (m³)", "Absolute volume error (m³)", "Relative volume error", "Volume order"])
    for cv in d["convergence"]:
        if cv["metric"] == "volume":
            for l in cv["levels"]:
                row([NAMES[cv["solver"]], l["triangles"], num(l.get("actual")), num(l.get("error")),
                     num(l.get("relative_error")),
                     "n/a" if cv["solver"] == "freecad_ship" else num(l.get("order"))])
    add("")
    add("Final observed orders:")
    add("")
    metrics = ["volume", "vcb", "waterplane_area", "i_t", "i_l", "wetted_surface"]
    table(["Solver"]+metrics)
    for s in SOLVERS:
        orders = d["summary"][s]["B04"].get("final_orders", {})
        row([NAMES[s]]+["n/a" if s == "freecad_ship" else num(orders.get(m)) for m in metrics])
    add("")
    add("The exact FreeCAD BRep is independent of mesh refinement and provides the exact-geometry comparison. Planar barge refinement:")
    add("")
    table(["Fixture", "Triangles"]+[NAMES[s] for s in SOLVERS])
    for f in fixtures:
        if f.id.startswith("B04_barge"):
            cells = []
            for s in SOLVERS:
                c = cases.get((s, f.id))
                if not c:
                    cells.append("not run")
                elif c["solver_status"] != "ok":
                    cells.append(c["solver_status"])
                else:
                    r = next(r for r in c["comparisons"] if r["metric"] == "volume")
                    cells.append(f"{c['status']}; ΔV={num(r['absolute_error'])} m³")
            row([f.id, f.geometry.triangles]+cells)
    add("")

    add("## B03 invariance")
    add("")
    add("Each transformed result is compared with the same solver's result on the base fixture. The doubled-size case is scaled back to the original size. Unavailable means at least one of the two calculations failed.")
    add("")
    table(["Fixture"]+[NAMES[s] for s in SOLVERS[:3]])
    inv = {(i["solver"], i["fixture_id"]): i for i in d["invariance"]}
    for f in fixtures:
        if f.benchmark == "B03":
            row([f.id]+[inv.get((s, f.id), {}).get("status", "not run") for s in SOLVERS[:3]])
    add("")
    add("Unit fixtures were converted to metres by the adapter. Other spatial transforms were passed directly to the solvers, except B03_wedge_yaw37_normalized. For the native 37° yaw case, directional waterplane moments refer to different axes, so only invariant quantities and mapped centers were compared.")
    add("")

    add("## B05 rejection matrix")
    add("")
    add("External solvers received the invalid geometry directly, without the clean-room validator. PASS means the input was rejected consistently; FAIL means it was accepted or the rejection was inconsistent.")
    add("")
    b5s = ["baseline", "navaltoolbox", "freecad_ship_mesh"]
    table(["Fixture", "Expected baseline code"]+[NAMES[s] for s in b5s])
    for f in fixtures:
        if f.benchmark != "B05":
            continue
        cells = []
        for s in b5s:
            c = cases.get((s, f.id))
            if not c:
                cells.append("not run")
            elif c["solver_status"] == "ok":
                cells.append(f"**{c['status'].upper()}**: accepted, V={num(c['values'].get('volume'))} m³")
            else:
                msg = c.get("message") or c.get("error_code") or ""
                if len(msg) > 110:
                    msg = msg[:107]+"..."
                cells.append(f"**{c['status'].upper()}**: {c['solver_status']}; {msg}")
        row([f.id, f.expected_rejection.code]+cells)
    add("")
    add("The near-tangent case is a project policy: a valid curved body immersed by less than 0.1% of its extent is rejected as ill-conditioned. A solver returning a small positive volume is not necessarily computing that volume incorrectly.")
    add("")

    add("## Runtime and repeatability")
    add("")
    add("Solvers ran concurrently, so timings are indicative only. Runtime includes input conversion and, for the baseline, geometry validation.")
    add("")
    table(["Solver", "Cases", "Total runtime (s)", "Median runtime (s)", "Repeated cases",
           "Bitwise identical", "Numerically repeatable"])
    for s in SOLVERS:
        cc = [c for c in d["cases"] if c["solver"] == s]
        ts = [c["runtime_s"] for c in cc if c["runtime_s"] is not None]
        rep = [c for c in cc if c["determinism"]["runs"] > 1]
        row([NAMES[s], len(cc), f"{sum(ts):.3f}", f"{statistics.median(ts):.4f}", len(rep),
             sum(c["determinism"]["identical"] is True for c in rep),
             sum(c["determinism"]["numerically_repeatable"] is True for c in rep)])
    add("")
    add((ROOT/"runners"/"report_recommendations.md").read_text().rstrip())
    add("")
    add(f"Latest test result: **{pytest_log[-1]}**. Tests verify the schema, reference calculations, mesh handling, and harness; they do not require external solvers to pass every benchmark.")
    add("")
    add("## Numerical comparisons")
    add("")
    add("These tables include every compared quantity for the baseline, NavalToolbox, and FreeCAD Ship BRep. Faceted FreeCAD values are in results/b01_b05_comparisons.csv and the JSON results. At 90° heel, the canonical draft is undefined because the waterplane is parallel to the body z axis; that quantity is excluded from comparison.")
    add("")
    for b in ["B01", "B02", "B03", "B04"]:
        add(f"### {b}")
        add("")
        for f in fixtures:
            if f.benchmark != b:
                continue
            add(f"#### {f.id}")
            add("")
            add(f"{f.description} Reference: {f.reference_method}")
            add("")
            statuses = []
            for s in SOLVERS:
                c = cases.get((s, f.id))
                if c:
                    st = c["status"]
                    if c["solver_status"] != "ok":
                        st += f" ({c['solver_status']})"
                    statuses.append(f"{NAMES[s]}: **{st}**")
            add("; ".join(statuses)+".")
            add("")
            table(["Quantity", "Unit", "Reference"]+[NAMES[s] for s in SOLVERS[:3]])
            for k in (f.compare_metrics if f.compare_metrics is not None else list(f.expected)):
                cells = []
                for s in SOLVERS[:3]:
                    c = cases.get((s, f.id))
                    r = next((r for r in c["comparisons"] if r["metric"] == k), None) if c else None
                    if r is None:
                        cells.append("not run")
                    elif r["actual"] is None:
                        cells.append(r["status"])
                    else:
                        rel = "—" if r["relative_error"] is None else num(r["relative_error"])
                        cells.append(f"{num(r['actual'])}; abs {num(r['absolute_error'])}; rel {rel}; {r['status']}")
                row([k, f.expected_units[k], num(f.expected[k])]+cells)
            add("")
    (ROOT/"REPORT_B01_B05.md").write_text("\n".join(L)+"\n")
    print(f"Wrote report: {len(L)} lines")


if __name__ == "__main__":
    main()
