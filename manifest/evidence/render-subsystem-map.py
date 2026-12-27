import json, subprocess
from pathlib import Path
M = str(Path(__file__).resolve().parents[1])
E=M+"/evidence"
subprocess.check_call(["python3",E+"/write-lock.py"])
lock=json.load(open(M+"/repos.lock.json"))
inv=json.load(open(E+"/subsystem-inventory.json"))
desc={}
raw="""
freecad.ship|freecad/ship|Ship, weight, and tank document objects; workbench and GUI registration.
freecad.ship|freecad/ship/shipCreateShip|Create a ship instance from hull geometry.
freecad.ship|freecad/ship/shipHydrostatics|Displacement, sectional areas, wetted area, waterplane, and metacentric calculations.
freecad.ship|freecad/ship/shipSinkAndTrim|Static sinkage and trim.
freecad.ship|freecad/ship/shipGZ|Righting-arm curves.
freecad.ship|freecad/ship/shipAreasCurve|Transverse sectional area curves.
freecad.ship|freecad/ship/shipCapacityCurve|Tank capacity curves.
freecad.ship|freecad/ship/shipCreateLoadCondition|Combine weights and tanks into load conditions.
freecad.ship|freecad/ship/shipCreateTank|Create tanks.
freecad.ship|freecad/ship/shipCreateWeight|Create point, line, surface, and solid weights.
freecad.ship|freecad/ship/shipLoadExample|Load bundled example vessels.
freecad.ship|freecad/ship/shipUtils|Load conditions, math, paths, locale, selection, and serialization.
freecad.ship|freecad/ship/seakeepingSetMesh|Prepare meshes for seakeeping analysis.
freecad.ship|freecad/ship/seakeepingRAOs|Response amplitude operators using Capytaine.
freecad.ship|freecad/ship/resistanceAmadeo|Amadeo resistance.
freecad.ship|freecad/ship/resistanceBlountFox|Blount-Fox planing resistance.
freecad.ship|freecad/ship/resistanceHoltrop|Holtrop resistance.
freecad.ship|freecad/ship/resistanceSavitsky|Savitsky planing resistance.
freecad.ship|freecad/ship/resources|Icons, Qt UI definitions, translations, and four example vessels.
freecad.ship|(root)|Packaging, CMake installation, license, documentation, and Travis linting.
shipshape|src/shipshape|Package root.
shipshape|src/shipshape/parameter|Merge boat and configuration JSON and call a derived-parameter plugin.
shipshape|src/shipshape/mass|Component masses and mass properties.
shipshape|src/shipshape/physics|Center of mass and buoyancy; GeometryBackend and CadReader protocols (geometry.py:24, 64); FreeCAD implementation (geometry_freecad.py).
shipshape|src/shipshape/buoyancy|Newton-Raphson equilibrium for sinkage, pitch, and roll.
shipshape|src/shipshape/gz|GZ righting-arm curve and optional plotting.
shipshape|.github|PyPI publishing workflow; no test job.
shipshape|(root)|Packaging, license, and documentation.
solar-proa|(root)|Makefile pipeline, FreeCAD macro, license, requirements, and notes.
solar-proa|.github|GitHub Pages workflow that builds designs and deploys the website.
solar-proa|constant|Shared hull groups and view settings.
solar-proa|constant/boat|RP1, RP2, and RP3 specifications.
solar-proa|constant/configuration|Six sailing and beaching configurations.
solar-proa|constant/electrical|Circuit, component, and voyage inputs.
solar-proa|constant/material|Material and wiring properties.
solar-proa|constant/standards|ISO 12215 bibliographic traceability data.
solar-proa|scripts|Stale manual physics diagnostic script.
solar-proa|src|Source package root.
solar-proa|src/parameter|Derived parameters and unit conversion.
solar-proa|src/design|FreeCAD geometry generation, mirroring, and rotation.
solar-proa|src/color|Apply material colors.
solar-proa|src/power_cables|Power cable routing.
solar-proa|src/step|STEP export.
solar-proa|src/lines|Lines plans using TechDraw.
solar-proa|src/render|Render images.
solar-proa|src/buoyancy_design|Position the model at equilibrium.
solar-proa|src/structural|Structural checks for akas, mast, spine, braces, capsize, and ISO-related loads.
solar-proa|src/electrical_simulation|PySpice/ngspice electrical simulation.
navaltoolbox-lib|(root)|License, documentation, Docker, Makefile, and release configuration.
navaltoolbox-lib|.github|CI, documentation, and publishing workflows.
navaltoolbox-lib|rust|Core hull, vessel, appendage, and deck-edge types; PyO3 bindings; integration tests; Cargo metadata.
navaltoolbox-lib|rust/src/mesh|Mesh loading, clipping, transforms, and waterplanes.
navaltoolbox-lib|rust/src/hydrostatics|Hydrostatic calculations.
navaltoolbox-lib|rust/src/stability|Stability, GZ, and criteria calculations.
navaltoolbox-lib|rust/src/tanks|Tanks, filling, and free-surface effects.
navaltoolbox-lib|rust/src/loading|Loading conditions.
navaltoolbox-lib|rust/src/downflooding|Downflooding data and loading.
navaltoolbox-lib|rust/src/scripting|Rhai scripting for stability criteria.
navaltoolbox-lib|rust/src/silhouette|Silhouette and windage calculations.
navaltoolbox-lib|rust/tests/data|Box and DTMB 5415 STL fixtures.
navaltoolbox-lib|python|Python package, type stubs, plotting, visualization, examples, and tests.
navaltoolbox-lib|rules|Rhai stability criteria scripts.
navaltoolbox-lib|docs|Documentation build.
navaltoolbox-lib|docs/source|Sphinx documentation and loading-condition CSV template.
"""
for l in raw.strip().splitlines():
 n,k,v=l.split("|",2); desc[n,k]=v

md=open(E+"/subsystem-template.md").read()
for n,data in inv.items():
 rows=["| Path | Files | Lines | Role |","|---|---:|---:|---|"]
 docs=[]
 for k,v in data["directories"].items():
  if n=="solar-proa" and (k=="docs" or k.startswith("docs/")):
   docs.append(v); continue
  assert (n,k) in desc,(n,k)
  rows.append(f"| §{k}§ | {v['files']} | {v['lines']} | {desc[n,k]} |")
 if docs:
  rows.append(f"| §docs/§ | {sum(v['files'] for v in docs)} | {sum(v['lines'] for v in docs)} | English and Indonesian website, images, logos, and documentation generators. |")
 md=md.replace("{{TABLE_"+n+"}}","\n".join(rows))

solar=lock["test_results"]["solar-proa"]["pipeline"]
rows=["| Stage | Result | Exit code | Artifact |","|---|---|---:|---|"]
for x in solar:
 rc="" if x["exit_code"] is None else str(x["exit_code"])
 art="§"+x["artifact"]+"§" if x.get("artifact") else ""
 rows.append(f"| §{x['stage']}§ | {x['status']} | {rc} | {art} |")
md=md.replace("{{SOLAR_TABLE}}","\n".join(rows))
md=md.replace("{{SOLAR_COUNT}}",str(sum(x["status"]=="passed" for x in solar)))
r=lock["test_results"]["navaltoolbox-lib"]["rust"]
rows=["| Suite | Passed | Failed | Ignored |","|---|---:|---:|---:|"]
for x in r["suites"]:
 rows.append(f"| §{x['suite']}§ | {x['passed']} | {x['failed']} | {x['ignored']} |")
rows.append(f"| **Total** | **{r['passed']}** | **{r['failed']}** | **{r['ignored']}** |")
md=md.replace("{{RUST_TABLE}}","\n".join(rows))
md=md.replace("{{NOW}}",lock["generated_at"]).replace("§",chr(96))
assert "{{" not in md
open(M+"/SUBSYSTEM_AND_TEST_MAP.md","w").write(md)
