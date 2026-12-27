# Subsystem and upstream test map

Snapshot: 2026-12-28T04:04:28+08:00. All runs used the pinned commits in `repos.lock.json`. Line counts include every decodable tracked file, so translations inflate some rows. Detailed imports and test locations are in `evidence/subsystem-inventory.json`.

## Results summary

| Repository | Upstream automated tests | Observed result |
|---|---|---|
| FreeCAD/freecad.ship | None found | Pytest collected 0 tests (exit 5). Supplementary smoke checks: 67 module imports passed and 2 failed; 4/4 examples opened; 4/4 resistance examples ran. |
| shipshape-marine/solar-proa | No unit-test suite found | Pytest collected 0 tests (exit 5). RP2 closehaul pipeline: 5 of 7 selected stages completed successfully. |
| shipshape-marine/shipshape | None found | Pytest collected 0 tests (exit 5). Exercised indirectly by the Solar Proa pipeline. |
| NavalToolbox/navaltoolbox-lib | Rust and Python tests | Rust: 118 passed, 0 failed, 2 ignored. Python: 58 passed, 0 failed, 0 skipped, using the published 0.10.0 wheel. |

Pytest exit code 5 means no tests were collected. These results do not establish yacht-specific accuracy or safety.

## Execution environment

- Four separate Python 3.12.16 virtual environments are under `/workspace/batten-phase0/venvs/`. Installed versions are recorded in `evidence/*.python-freeze.txt`.
- Upstream code ran in disposable copies under `/tmp/batten-phase0/work/`, inside bubblewrap with no network, a cleared environment, and no access to the user's home directory. The wrapper is `evidence/sandbox.sh`. The original clones remain unchanged.
- FreeCAD 1.0.0 was used, matching Solar Proa's CI. The official AppImage was extracted into `/tmp/batten-phase0/freecad-runtime/`; its SHA-256 is in the lock file. Its bundled Python is 3.11.9 with NumPy 2.2.0. Additional dependencies were installed in `/tmp/batten-phase0/fc-deps/`.
- The system initially lacked FreeCAD, GNU Make, and a C++ compiler. GNU Make 4.4.1 was extracted locally from a Debian package, and Zig 0.17.1 from PyPI supplied the C++ compiler. No system-wide packages were installed. Caches were kept in `/tmp/batten-phase0/`.

## FreeCAD/freecad.ship

| Path | Files | Lines | Role |
|---|---:|---:|---|
| `(root)` | 8 | 1046 | Packaging, CMake installation, license, documentation, and Travis linting. |
| `freecad/ship` | 9 | 1642 | Ship, weight, and tank document objects; workbench and GUI registration. |
| `freecad/ship/resistanceAmadeo` | 4 | 701 | Amadeo resistance. |
| `freecad/ship/resistanceBlountFox` | 4 | 859 | Blount-Fox planing resistance. |
| `freecad/ship/resistanceHoltrop` | 4 | 896 | Holtrop resistance. |
| `freecad/ship/resistanceSavitsky` | 4 | 812 | Savitsky planing resistance. |
| `freecad/ship/resources` | 129 | 72731 | Icons, Qt UI definitions, translations, and four example vessels. |
| `freecad/ship/seakeepingRAOs` | 4 | 574 | Response amplitude operators using Capytaine. |
| `freecad/ship/seakeepingSetMesh` | 2 | 171 | Prepare meshes for seakeeping analysis. |
| `freecad/ship/shipAreasCurve` | 4 | 536 | Transverse sectional area curves. |
| `freecad/ship/shipCapacityCurve` | 4 | 423 | Tank capacity curves. |
| `freecad/ship/shipCreateLoadCondition` | 2 | 163 | Combine weights and tanks into load conditions. |
| `freecad/ship/shipCreateShip` | 4 | 520 | Create a ship instance from hull geometry. |
| `freecad/ship/shipCreateTank` | 3 | 220 | Create tanks. |
| `freecad/ship/shipCreateWeight` | 3 | 359 | Create point, line, surface, and solid weights. |
| `freecad/ship/shipGZ` | 4 | 740 | Righting-arm curves. |
| `freecad/ship/shipHydrostatics` | 4 | 1494 | Displacement, sectional areas, wetted area, waterplane, and metacentric calculations. |
| `freecad/ship/shipLoadExample` | 2 | 145 | Load bundled example vessels. |
| `freecad/ship/shipSinkAndTrim` | 3 | 375 | Static sinkage and trim. |
| `freecad/ship/shipUtils` | 7 | 678 | Load conditions, math, paths, locale, selection, and serialization. |

Most calculation modules have a `Tools.py` or solver module and a separate GUI `TaskPanel.py`. The upstream `.travis.yml` runs only Flake8 linting; its test script is `true` (line 16). No unittest, pytest, or doctest cases were found.

~~~bash
S=/workspace/batten-phase0/manifest/evidence/sandbox.sh
$S freecad.ship-pytest-discovery /tmp/batten-phase0/work/freecad.ship /workspace/batten-phase0/venvs/freecad.ship/bin/python -m pytest -p no:cacheprovider -q
$S freecad-ship-smoke /tmp/batten-phase0/work/freecad.ship freecad-python /tmp/batten-phase0/freecad-ship-smoke.py
~~~

The supplementary smoke script is `evidence/freecad-ship-smoke.py`; results are in `evidence/freecad-ship-smoke.json`. It attempted 69 imports, covering 70 of the 71 Python files because the package and its initializer are one import, and excluding the GUI initializer `init_gui.py`. The four resistance examples plot demonstration results and contain no assertions.

Failures and limitations:
- `freecad/ship/Ship.py:32` imports `moment` from `freecad/ship/shipHydrostatics/Tools.py`, which does not define it. Importing `freecad.ship.Ship` therefore fails. This is a defect in the pinned source.
- `freecad/ship/ShipGui.py` failed without the GUI because `FreeCADGui` has no `addLanguagePath` attribute in this headless session.
- Legacy `setup.py:3` imports `freecad.ship.compile_resources`, which is absent from the repository. The README directs users to FreeCAD's Addon Manager.
- `freecad/ship/shipUtils/Serialize.py:46` uses `pickle.loads`; do not pass untrusted serialized data to it.

## shipshape-marine/shipshape

| Path | Files | Lines | Role |
|---|---:|---:|---|
| `(root)` | 4 | 330 | Packaging, license, and documentation. |
| `.github` | 1 | 34 | PyPI publishing workflow; no test job. |
| `src/shipshape` | 1 | 3 | Package root. |
| `src/shipshape/buoyancy` | 3 | 582 | Newton-Raphson equilibrium for sinkage, pitch, and roll. |
| `src/shipshape/gz` | 3 | 768 | GZ righting-arm curve and optional plotting. |
| `src/shipshape/mass` | 3 | 158 | Component masses and mass properties. |
| `src/shipshape/parameter` | 2 | 41 | Merge boat and configuration JSON and call a derived-parameter plugin. |
| `src/shipshape/physics` | 6 | 1274 | Center of mass and buoyancy; GeometryBackend and CadReader protocols (geometry.py:24, 64); FreeCAD implementation (geometry_freecad.py). |

No tests were found in the 23 tracked files. The only workflow, `.github/workflows/publish.yml`, builds and publishes tagged releases. The README says mass, buoyancy, GZ, and physics require FreeCAD; the parameter module does not. According to the brief, Shipshape uses X transverse, Y longitudinal, and millimetre units.

~~~bash
$S shipshape-pytest-discovery /tmp/batten-phase0/work/shipshape /workspace/batten-phase0/venvs/shipshape/bin/python -m pytest -p no:cacheprovider -q
~~~

The Solar Proa pipeline used this pinned Shipshape source through `PYTHONPATH`. `src/shipshape/physics/geometry.py` remains the candidate interface for a Rhino adapter, subject to the license conflict.

## shipshape-marine/solar-proa

| Path | Files | Lines | Role |
|---|---:|---:|---|
| `(root)` | 9 | 1641 | Makefile pipeline, FreeCAD macro, license, requirements, and notes. |
| `.github` | 1 | 276 | GitHub Pages workflow that builds designs and deploys the website. |
| `constant` | 2 | 22 | Shared hull groups and view settings. |
| `constant/boat` | 3 | 453 | RP1, RP2, and RP3 specifications. |
| `constant/configuration` | 6 | 188 | Six sailing and beaching configurations. |
| `constant/electrical` | 6 | 219 | Circuit, component, and voyage inputs. |
| `constant/material` | 2 | 237 | Material and wiring properties. |
| `constant/standards` | 1 | 98 | ISO 12215 bibliographic traceability data. |
| `scripts` | 1 | 137 | Stale manual physics diagnostic script. |
| `src` | 2 | 3 | Source package root. |
| `src/buoyancy_design` | 3 | 745 | Position the model at equilibrium. |
| `src/color` | 3 | 420 | Apply material colors. |
| `src/design` | 8 | 2533 | FreeCAD geometry generation, mirroring, and rotation. |
| `src/electrical_simulation` | 20 | 1906 | PySpice/ngspice electrical simulation. |
| `src/lines` | 3 | 1668 | Lines plans using TechDraw. |
| `src/parameter` | 2 | 139 | Derived parameters and unit conversion. |
| `src/power_cables` | 3 | 445 | Power cable routing. |
| `src/render` | 3 | 363 | Render images. |
| `src/step` | 3 | 181 | STEP export. |
| `src/structural` | 18 | 6153 | Structural checks for akas, mast, spine, braces, capsize, and ISO-related loads. |
| `docs/` | 44 | 4900 | English and Indonesian website, images, logos, and documentation generators. |

No unit-test suite was found. `scripts/test_physics.sh` is a stale diagnostic: it calls `src.physics` and `src.buoyancy`, which are absent because those functions moved to Shipshape. It was not run. The main verification path is the Makefile pipeline.

~~~bash
$S solar-proa-pytest-discovery /tmp/batten-phase0/work/solar-proa /workspace/batten-phase0/venvs/solar-proa/bin/python -m pytest -p no:cacheprovider -q
# In the disposable copy, an empty .deps file prevented the Makefile from running pip.
# python3 was pointed at the FreeCAD Python wrapper.
make parameter BOAT=rp2 CONFIGURATION=closehaul
/workspace/batten-phase0/manifest/evidence/run-solar-pipeline.sh
~~~

The pipeline runner invokes each remaining stage separately as `make <stage> BOAT=rp2 CONFIGURATION=closehaul`. Exact commands are in `evidence/logs/solar-proa-*.log`.

| Stage | Result | Exit code | Artifact |
|---|---|---:|---|
| `parameter` | passed | 0 | `rp2.closehaul.parameter.json` |
| `design` | passed | 0 | `rp2.closehaul.design.FCStd` |
| `step` | passed | 0 | `rp2.closehaul.step.step` |
| `mass` | passed | 0 | `rp2.closehaul.mass.json` |
| `buoyancy` | passed | 0 | `rp2.closehaul.buoyancy.json` |
| `gz` | incomplete_at_snapshot |  |  |
| `validate-structure` | not_run |  |  |

Design generation exported 371 objects to STEP. Mass analysis reported 2,460.81 kg across 315 components. Buoyancy converged after 4 iterations, with a submerged volume of 2,399.78 litres. These are observed upstream outputs, not independently validated values. Completed JSON outputs are copied to `evidence/solar-proa-artifacts/`.

Not attempted: rendering, lines plans, power cables, electrical simulation, and website generation. These need additional tools such as ImageMagick, TeX, PySpice, ngspice, and Jekyll. Design generation used `xvfb-run`; the other completed analysis stages used FreeCAD's bundled Python without a display.

Portability notes: `Makefile:101`, `112`, and `114` ignore failures in aggregate builds, so a successful aggregate run can hide failed stages. Individual stages were therefore run separately. `Makefile:29-30` contains a developer-specific macOS path. The README uses `CONFIG=` in some examples, whereas the Makefile uses `CONFIGURATION`.

## NavalToolbox/navaltoolbox-lib

| Path | Files | Lines | Role |
|---|---:|---:|---|
| `(root)` | 7 | 1416 | License, documentation, Docker, Makefile, and release configuration. |
| `.github` | 4 | 520 | CI, documentation, and publishing workflows. |
| `docs` | 1 | 14 | Documentation build. |
| `docs/source` | 26 | 3997 | Sphinx documentation and loading-condition CSV template. |
| `python` | 13 | 5539 | Python package, type stubs, plotting, visualization, examples, and tests. |
| `rules` | 6 | 1465 | Rhai stability criteria scripts. |
| `rust` | 13 | 8854 | Core hull, vessel, appendage, and deck-edge types; PyO3 bindings; integration tests; Cargo metadata. |
| `rust/src/downflooding` | 2 | 667 | Downflooding data and loading. |
| `rust/src/hydrostatics` | 3 | 2398 | Hydrostatic calculations. |
| `rust/src/loading` | 2 | 487 | Loading conditions. |
| `rust/src/mesh` | 5 | 1412 | Mesh loading, clipping, transforms, and waterplanes. |
| `rust/src/scripting` | 4 | 1651 | Rhai scripting for stability criteria. |
| `rust/src/silhouette` | 3 | 1017 | Silhouette and windage calculations. |
| `rust/src/stability` | 4 | 1561 | Stability, GZ, and criteria calculations. |
| `rust/src/tanks` | 3 | 781 | Tanks, filling, and free-surface effects. |
| `rust/tests/data` | 2 | 24140 | Box and DTMB 5415 STL fixtures. |

Rust tests comprise 82 unit tests in `rust/src/` and 36 integration tests in `rust/tests/`. Integration coverage includes DTMB 5415, analytic box hydrostatics, density, displacement, tanks, free-surface moments, stability, and waterplane distribution. Python tests in `python/tests/` are `test_bindings.py` (28), `test_loading.py` (18), `test_rhai_scripting.py` (4), and `test_silhouette_integrity.py` (8).

~~~bash
source /workspace/batten-phase0/manifest/evidence/env.sh
cd /workspace/batten-phase0/upstream/navaltoolbox-lib/rust
cargo fetch --locked
$S navaltoolbox-rust-test /tmp/batten-phase0/work/navaltoolbox-lib/rust cargo test --locked --offline

uv pip install --python /workspace/batten-phase0/venvs/navaltoolbox-lib/bin/python --only-binary navaltoolbox navaltoolbox==0.10.0
cp /workspace/batten-phase0/venvs/navaltoolbox-lib/lib/python3.12/site-packages/navaltoolbox/navaltoolbox*.so /tmp/batten-phase0/work/navaltoolbox-lib/python/navaltoolbox/
$S navaltoolbox-python-pypi-test-retry /tmp/batten-phase0/work/navaltoolbox-lib/python /workspace/batten-phase0/venvs/navaltoolbox-lib/bin/python -m pytest tests/ -q -p no:cacheprovider -rs
~~~

Rust 1.85.1 results, final exit code 0:

| Suite | Passed | Failed | Ignored |
|---|---:|---:|---:|
| `src/lib.rs` | 82 | 0 | 0 |
| `tests/dtmb_validation.rs` | 3 | 0 | 0 |
| `tests/extended_hydrostatics.rs` | 2 | 0 | 0 |
| `tests/integration_tests.rs` | 21 | 0 | 0 |
| `tests/tank_stability.rs` | 3 | 0 | 0 |
| `tests/waterplane_distribution_tests.rs` | 7 | 0 | 0 |
| `doc-tests` | 0 | 0 | 2 |
| **Total** | **118** | **0** | **2** |

The two ignored cases are doctests. The first Rust attempt failed because `meshopt` needs a C++ compiler (`evidence/logs/navaltoolbox-rust-test-initial-missing-cxx.log`). The second failed because Zig did not accept `--target=x86_64-unknown-linux-gnu`. The successful retry used a wrapper that removes that argument. Its log, `evidence/logs/navaltoolbox-rust-test.log`, contains a few overlapping lines from the preceding attempt, which was still shutting down. The final exit code and test summaries are from the successful run.

Python bindings were **not compiled locally**. The Python tests used the published PyPI `navaltoolbox==0.10.0` wheel, whose Python source files are identical to the pinned repository. The first attempt had 2 collection errors because the local `python/navaltoolbox` package shadowed the installed package and lacked the compiled extension. Copying the wheel's extension into the disposable working copy resolved this: 58 passed, 0 failed, 0 skipped. The manual scripts `python/test.py` and `python/examples/viz_demo.py` were not run.

## Implications for Phase 0

Only NavalToolbox provides a conventional regression suite. Shipshape and FreeCAD Ship need independent analytic benchmarks before their numerical results can be treated as verified. The existing upstream tests mostly cover generic ships and meshes; none validates an original sailing monohull.
