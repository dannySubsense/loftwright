import os, json, subprocess, re, hashlib
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
M = str(HERE.parent)
E = str(HERE)
B = str(HERE.parents[1])
UPSTREAM = os.environ.get("LOFTWRIGHT_UPSTREAM_DIR", str(Path(B) / "upstream"))
VENVS = os.environ.get("LOFTWRIGHT_VENV_DIR", str(Path(B) / "venvs"))
BATTEN_TMP = os.environ.get("BATTEN_TMP", "/tmp/batten-phase0")
BRIEF = os.environ.get("LOFTWRIGHT_BRIEF", "")
L=E+"/logs"
TZ=timezone(timedelta(hours=8))
now=datetime.now(TZ).isoformat(timespec="seconds")

def git(n,*a):
 return subprocess.check_output(["git","-C",f"{UPSTREAM}/{n}",*a],text=True).strip()
def sha(p):
 return hashlib.sha256(open(p,"rb").read()).hexdigest()
def log(name):
 p=f"{L}/{name}.log"
 return open(p,errors="replace").read() if os.path.exists(p) else ""
def exitcode(name):
 m=re.findall(r"^exit_code: (\d+)$",log(name),re.M)
 return int(m[-1]) if m else None
def date(s):
 return datetime.fromisoformat(s).astimezone(TZ).isoformat()

repos=[
 ("freecad.ship","FreeCAD/freecad.ship","8ddc63c726779d339680ad9e42cee2be0bd2e1a9","LGPL-2.1-or-later","audited_with_asset_exceptions","reference_and_local_comparator"),
 ("solar-proa","shipshape-marine/solar-proa","72e98b6660767bfa8a43fbd749e1bf95af28b150","Apache-2.0","audited_with_asset_exceptions","architecture_reference_and_interoperability"),
 ("shipshape","shipshape-marine/shipshape","aedce8178745debd6534cd16bc01006e6eed82b2","NOASSERTION","blocked_license_conflict","local_evaluation_only_pending_maintainer_clarification"),
 ("navaltoolbox-lib","NavalToolbox/navaltoolbox-lib","6802d75ae8a977ec6c503c6464b8a1bd2fce858c","AGPL-3.0-or-later","audited_copyleft","local_benchmark_comparator_only"),
]
rust=[]
current=None
for line in log("navaltoolbox-rust-test").splitlines():
 m=re.match(r"\s*Running (?:unittests )?(\S+)",line)
 if m: current=m.group(1)
 elif line.strip().startswith("Doc-tests"): current="doc-tests"
 m=re.match(r"test result: (\w+)\. (\d+) passed; (\d+) failed; (\d+) ignored;",line)
 if m: rust.append(dict(suite=current,status=m.group(1),passed=int(m.group(2)),failed=int(m.group(3)),ignored=int(m.group(4))))
rt={k:sum(x[k] for x in rust) for k in ["passed","failed","ignored"]}
py=log("navaltoolbox-python-pypi-test-retry")
def pcount(word):
 m=re.findall(r"(\d+) "+word,py)
 return int(m[-1]) if m else 0
pyt=dict(passed=pcount("passed"),failed=pcount("failed"),skipped=pcount("skipped"))

solar=[]
artifacts={"parameter":"parameter.json","design":"design.FCStd","step":"step.step","mass":"mass.json","buoyancy":"buoyancy.json","gz":"gz.json","validate-structure":"validate_structure.json"}
os.makedirs(E+"/solar-proa-artifacts",exist_ok=True)
for stage,suffix in artifacts.items():
 name="solar-proa-"+stage
 txt=log(name)
 p=f"{BATTEN_TMP}/work/solar-proa/artifact/rp2.closehaul.{suffix}"
 rc=exitcode(name)
 if not txt: status="not_run"
 elif rc is None: status="incomplete_at_snapshot"
 elif rc==0 and os.path.exists(p) and os.path.getsize(p)>0: status="passed"
 else: status="failed"
 item=dict(stage=stage,status=status,exit_code=rc,log=f"evidence/logs/{name}.log" if txt else None)
 if os.path.exists(p):
  item.update(artifact=os.path.basename(p),artifact_bytes=os.path.getsize(p),artifact_sha256=sha(p))
  if p.endswith(".json") and status=="passed":
   with open(p,"rb") as f,open(E+"/solar-proa-artifacts/"+os.path.basename(p),"wb") as g: g.write(f.read())
 solar.append(item)
smoke=json.load(open(E+"/freecad-ship-smoke.json"))

lock=dict(
 schema_version=1,generated_at=now,
 source_brief=BRIEF or "handoff-2026-12-28.md",
 source_brief_sha256=sha(BRIEF) if BRIEF else json.load(open(M+"/repos.lock.json")).get("source_brief_sha256"),
 repositories=[],
 bookmarks=[
  dict(name="FreeCAD",url="https://github.com/FreeCAD/FreeCAD",cloned=False,default_branch="main",observed_head="5fdeec487b4be79854696a26c225680e7b4398bd",spdx_license="LGPL-2.1-only",license_note="Root LICENSE is the LGPL 2.1 text. Whether later versions are permitted project-wide was not verified; components may differ.",role="Geometry and architecture reference; external runtime for upstream tests."),
  dict(name="FREE!ship",url="https://sourceforge.net/projects/freeship/",cloned=False,spdx_license="GPL-2.0-only",license_note="SourceForge lists GPLv2 without specifying only or later.",role="Subdivision-surface hull modelling reference."),
  dict(name="ShipCAD",url="https://github.com/gpgreen/ShipCAD",cloned=False,default_branch="master",observed_head="4d89e1498cbcea7b2c0c6b26aa7c8964b42279cd",spdx_license="GPL-2.0-or-later",license_note="Root LICENSE is GPLv2; inspected source headers permit version 2 or later.",role="C++/Qt port of FREE!ship; subdivision modelling reference.")
 ],
 external_rights=dict(
  ORC=dict(status="blocked_without_prior_written_permission",terms="https://orc.org/offshore-racing-congress---website-terms-of-use"),
  Orca3D=dict(status="optional_commercial_comparator_subject_to_eula",terms="https://orca3d.com/pages/end-user-license-agreement")),
 documents=dict(licenses="LICENSE_AND_RIGHTS_MANIFEST.md",subsystems_and_tests="SUBSYSTEM_AND_TEST_MAP.md")
)
for n,full,pin,lic,audit,use in repos:
 remote=open(f"{E}/{n}.ls-remote.txt").read().splitlines()
 branch=remote[0].split()[1].replace("refs/heads/","")
 head=remote[1].split()[0]
 checked=git(n,"rev-parse","HEAD")
 r=dict(name=full,url="https://github.com/"+full,clone_url=git(n,"remote","get-url","origin"),
  path=f"upstream/{n}",default_branch=branch,brief_pinned_commit=pin,
  commit=checked,tree=git(n,"rev-parse","HEAD^{tree}"),
  commit_date=date(git(n,"show","-s","--format=%cI","HEAD")),
  author_date=date(git(n,"show","-s","--format=%aI","HEAD")),
  commit_subject=git(n,"show","-s","--format=%s","HEAD"),
  upstream_head_at_acquisition=head,matches_brief=checked==pin,
  delta_from_brief=None if checked==pin else "differs",
  tags_at_commit=git(n,"tag","--points-at","HEAD").split(),checkout="detached",
  working_tree_clean=git(n,"status","--porcelain")=="",
  tracked_files=len(git(n,"ls-files").splitlines()),
  spdx_license=lic,license_file="LICENSE",license_sha256=sha(f"{UPSTREAM}/{n}/LICENSE"),
  audit_status=audit,permitted_project_use=use,
  python_environment=f"venvs/{n}",
  python_freeze=f"evidence/{n}.python-freeze.txt")
 if n=="freecad.ship":
  r["license_exceptions"]=[
   dict(paths="freecad/ship/resources/examples/*.fcstd",spdx_license="CC-BY-3.0"),
   dict(paths="freecad/ship/resources/icons/Ship_LoadCondition.svg",spdx_license="NOASSERTION",note="Mixed LGPL-3.0 and LGPL2+ metadata, plus an unlinked CC-BY-SA-3.0 definition.")]
 if n=="solar-proa":
  r["license_exceptions"]=[dict(paths="generated FCStd and STEP models",spdx_license="CC-BY-SA-4.0",evidence="docs/design_rp2.md:115")]
 if n=="shipshape":
  r["conflicting_license_declarations"]=[
   dict(location="LICENSE:1-3",spdx_license="Apache-2.0"),
   dict(location="README.md:88",spdx_license="Apache-2.0"),
   dict(location="pyproject.toml:10",spdx_license="MIT"),
   dict(location="pyproject.toml:19",spdx_license="MIT")]
 if n=="navaltoolbox-lib":
  r["upstream_dependency_lock"]=dict(path="rust/Cargo.lock",sha256=sha(f"{UPSTREAM}/{n}/rust/Cargo.lock"))
 lock["repositories"].append(r)

def discovery(n):
 return dict(collected=0,passed=0,failed=0,skipped=0,exit_code=exitcode(n+"-pytest-discovery"))
lock["test_results"]={
 "freecad.ship":dict(upstream_pytest=discovery("freecad.ship"),supplementary_smoke_checks=smoke["counts"]),
 "shipshape":dict(upstream_pytest=discovery("shipshape"),supplementary_checks="Exercised through the Solar Proa pipeline."),
 "solar-proa":dict(upstream_pytest=discovery("solar-proa"),pipeline=solar),
 "navaltoolbox-lib":dict(
   rust=dict(**rt,exit_code=exitcode("navaltoolbox-rust-test"),suites=rust),
   python=dict(**pyt,exit_code=exitcode("navaltoolbox-python-pypi-test-retry"),binary="PyPI navaltoolbox 0.10.0 wheel; not built locally from source"))
}
lock["test_runtime"]=dict(rust="1.85.1",python_venvs="3.12.16",freecad="1.0.0",freecad_python="3.11.9",
 freecad_appimage_url="https://github.com/FreeCAD/FreeCAD-Bundle/releases/download/1.0.0/FreeCAD_1.0.0-conda-Linux-x86_64-py311.AppImage",
 freecad_appimage_sha256="71119e48d5a46148d453f800d26145b5623e7899461208398746d2840d480bc0")
with open(M+"/repos.lock.json","w") as f:
 json.dump(lock,f,indent=2,ensure_ascii=False); f.write("\n")
print(json.dumps(dict(rust=rt,python=pyt,solar=[(x["stage"],x["status"]) for x in solar])))
