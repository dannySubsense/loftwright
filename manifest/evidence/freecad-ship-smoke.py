import os, sys, importlib, traceback, runpy, json, glob

sys.path.insert(0, os.getcwd())
import FreeCAD
import Part

# Expose the workbench as part of FreeCAD's namespace package.
import freecad
local = os.path.join(os.getcwd(), "freecad")
if hasattr(freecad, "__path__") and local not in list(freecad.__path__):
    freecad.__path__.insert(0, local)

results = []
def record(kind, name, fn):
    try:
        value = fn()
        results.append({"kind": kind, "name": name, "status": "pass", "detail": value})
        print("PASS", kind, name, "" if value is None else value, flush=True)
    except BaseException as e:
        results.append({"kind": kind, "name": name, "status": "fail", "detail": repr(e)})
        print("FAIL", kind, name, repr(e), flush=True)
        traceback.print_exc(limit=4)

for path in sorted(glob.glob("freecad/ship/**/*.py", recursive=True)):
    mod = path[:-3].replace("/", ".")
    if mod.endswith(".__init__"):
        mod = mod[:-9]
    if mod.endswith("init_gui"):
        continue
    record("import", mod, lambda mod=mod: (importlib.import_module(mod), None)[1])

for path in sorted(glob.glob("freecad/ship/resources/examples/*.fcstd")):
    def load(path=path):
        doc = FreeCAD.openDocument(os.path.abspath(path))
        try:
            doc.recompute()
            return {"objects": len(doc.Objects), "license": doc.License}
        finally:
            FreeCAD.closeDocument(doc.Name)
    record("example", path, load)

for name in ["resistanceAmadeo.Amadeo", "resistanceBlountFox.BlountFox", "resistanceHoltrop.Holtrop", "resistanceSavitsky.Savitsky"]:
    mod = "freecad.ship." + name
    def run(mod=mod):
        runpy.run_module(mod, run_name="__main__")
        return None
    record("upstream-example-main", mod, run)

counts = {}
for r in results:
    c = counts.setdefault(r["kind"], {"pass": 0, "fail": 0})
    c[r["status"]] += 1
print("SUMMARY", json.dumps(counts))
with open("/tmp/batten-phase0/freecad-ship-smoke.json", "w") as f:
    json.dump({"counts": counts, "results": results}, f, indent=2)
