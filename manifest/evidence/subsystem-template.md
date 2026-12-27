# Subsystem and upstream test map

Snapshot: {{NOW}}. All runs used the pinned commits in §repos.lock.json§. Line counts include every decodable tracked file, so translations inflate some rows. Detailed imports and test locations are in §evidence/subsystem-inventory.json§.

## Results summary

| Repository | Upstream automated tests | Observed result |
|---|---|---|
| FreeCAD/freecad.ship | None found | Pytest collected 0 tests (exit 5). Supplementary smoke checks: 67 module imports passed and 2 failed; 4/4 examples opened; 4/4 resistance examples ran. |
| shipshape-marine/solar-proa | No unit-test suite found | Pytest collected 0 tests (exit 5). RP2 closehaul pipeline: {{SOLAR_COUNT}} of 7 selected stages completed successfully. |
| shipshape-marine/shipshape | None found | Pytest collected 0 tests (exit 5). Exercised indirectly by the Solar Proa pipeline. |
| NavalToolbox/navaltoolbox-lib | Rust and Python tests | Rust: 118 passed, 0 failed, 2 ignored. Python: 58 passed, 0 failed, 0 skipped, using the published 0.10.0 wheel. |

Pytest exit code 5 means no tests were collected. These results do not establish yacht-specific accuracy or safety.

## Execution environment

- Four separate Python 3.12.16 virtual environments are under §/workspace/batten-phase0/venvs/§. Installed versions are recorded in §evidence/*.python-freeze.txt§.
- Upstream code ran in disposable copies under §/tmp/batten-phase0/work/§, inside bubblewrap with no network, a cleared environment, and no access to the user's home directory. The wrapper is §evidence/sandbox.sh§. The original clones remain unchanged.
- FreeCAD 1.0.0 was used, matching Solar Proa's CI. The official AppImage was extracted into §/tmp/batten-phase0/freecad-runtime/§; its SHA-256 is in the lock file. Its bundled Python is 3.11.9 with NumPy 2.2.0. Additional dependencies were installed in §/tmp/batten-phase0/fc-deps/§.
- The system initially lacked FreeCAD, GNU Make, and a C++ compiler. GNU Make 4.4.1 was extracted locally from a Debian package, and Zig 0.17.1 from PyPI supplied the C++ compiler. No system-wide packages were installed. Caches were kept in §/tmp/batten-phase0/§.

## FreeCAD/freecad.ship

{{TABLE_freecad.ship}}

Most calculation modules have a §Tools.py§ or solver module and a separate GUI §TaskPanel.py§. The upstream §.travis.yml§ runs only Flake8 linting; its test script is §true§ (line 16). No unittest, pytest, or doctest cases were found.

~~~bash
S=/workspace/batten-phase0/manifest/evidence/sandbox.sh
$S freecad.ship-pytest-discovery /tmp/batten-phase0/work/freecad.ship /workspace/batten-phase0/venvs/freecad.ship/bin/python -m pytest -p no:cacheprovider -q
$S freecad-ship-smoke /tmp/batten-phase0/work/freecad.ship freecad-python /tmp/batten-phase0/freecad-ship-smoke.py
~~~

The supplementary smoke script is §evidence/freecad-ship-smoke.py§; results are in §evidence/freecad-ship-smoke.json§. It attempted 69 imports, covering 70 of the 71 Python files because the package and its initializer are one import, and excluding the GUI initializer §init_gui.py§. The four resistance examples plot demonstration results and contain no assertions.

Failures and limitations:
- §freecad/ship/Ship.py:32§ imports §moment§ from §freecad/ship/shipHydrostatics/Tools.py§, which does not define it. Importing §freecad.ship.Ship§ therefore fails. This is a defect in the pinned source.
- §freecad/ship/ShipGui.py§ failed without the GUI because §FreeCADGui§ has no §addLanguagePath§ attribute in this headless session.
- Legacy §setup.py:3§ imports §freecad.ship.compile_resources§, which is absent from the repository. The README directs users to FreeCAD's Addon Manager.
- §freecad/ship/shipUtils/Serialize.py:46§ uses §pickle.loads§; do not pass untrusted serialized data to it.

## shipshape-marine/shipshape

{{TABLE_shipshape}}

No tests were found in the 23 tracked files. The only workflow, §.github/workflows/publish.yml§, builds and publishes tagged releases. The README says mass, buoyancy, GZ, and physics require FreeCAD; the parameter module does not. According to the brief, Shipshape uses X transverse, Y longitudinal, and millimetre units.

~~~bash
$S shipshape-pytest-discovery /tmp/batten-phase0/work/shipshape /workspace/batten-phase0/venvs/shipshape/bin/python -m pytest -p no:cacheprovider -q
~~~

The Solar Proa pipeline used this pinned Shipshape source through §PYTHONPATH§. §src/shipshape/physics/geometry.py§ remains the candidate interface for a Rhino adapter, subject to the license conflict.

## shipshape-marine/solar-proa

{{TABLE_solar-proa}}

No unit-test suite was found. §scripts/test_physics.sh§ is a stale diagnostic: it calls §src.physics§ and §src.buoyancy§, which are absent because those functions moved to Shipshape. It was not run. The main verification path is the Makefile pipeline.

~~~bash
$S solar-proa-pytest-discovery /tmp/batten-phase0/work/solar-proa /workspace/batten-phase0/venvs/solar-proa/bin/python -m pytest -p no:cacheprovider -q
# In the disposable copy, an empty .deps file prevented the Makefile from running pip.
# python3 was pointed at the FreeCAD Python wrapper.
make parameter BOAT=rp2 CONFIGURATION=closehaul
/workspace/batten-phase0/manifest/evidence/run-solar-pipeline.sh
~~~

The pipeline runner invokes each remaining stage separately as §make <stage> BOAT=rp2 CONFIGURATION=closehaul§. Exact commands are in §evidence/logs/solar-proa-*.log§.

{{SOLAR_TABLE}}

Design generation exported 371 objects to STEP. Mass analysis reported 2,460.81 kg across 315 components. Buoyancy converged after 4 iterations, with a submerged volume of 2,399.78 litres. These are observed upstream outputs, not independently validated values. Completed JSON outputs are copied to §evidence/solar-proa-artifacts/§.

Not attempted: rendering, lines plans, power cables, electrical simulation, and website generation. These need additional tools such as ImageMagick, TeX, PySpice, ngspice, and Jekyll. Design generation used §xvfb-run§; the other completed analysis stages used FreeCAD's bundled Python without a display.

Portability notes: §Makefile:101§, §112§, and §114§ ignore failures in aggregate builds, so a successful aggregate run can hide failed stages. Individual stages were therefore run separately. §Makefile:29-30§ contains a developer-specific macOS path. The README uses §CONFIG=§ in some examples, whereas the Makefile uses §CONFIGURATION§.

## NavalToolbox/navaltoolbox-lib

{{TABLE_navaltoolbox-lib}}

Rust tests comprise 82 unit tests in §rust/src/§ and 36 integration tests in §rust/tests/§. Integration coverage includes DTMB 5415, analytic box hydrostatics, density, displacement, tanks, free-surface moments, stability, and waterplane distribution. Python tests in §python/tests/§ are §test_bindings.py§ (28), §test_loading.py§ (18), §test_rhai_scripting.py§ (4), and §test_silhouette_integrity.py§ (8).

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

{{RUST_TABLE}}

The two ignored cases are doctests. The first Rust attempt failed because §meshopt§ needs a C++ compiler (§evidence/logs/navaltoolbox-rust-test-initial-missing-cxx.log§). The second failed because Zig did not accept §--target=x86_64-unknown-linux-gnu§. The successful retry used a wrapper that removes that argument. Its log, §evidence/logs/navaltoolbox-rust-test.log§, contains a few overlapping lines from the preceding attempt, which was still shutting down. The final exit code and test summaries are from the successful run.

Python bindings were **not compiled locally**. The Python tests used the published PyPI §navaltoolbox==0.10.0§ wheel, whose Python source files are identical to the pinned repository. The first attempt had 2 collection errors because the local §python/navaltoolbox§ package shadowed the installed package and lacked the compiled extension. Copying the wheel's extension into the disposable working copy resolved this: 58 passed, 0 failed, 0 skipped. The manual scripts §python/test.py§ and §python/examples/viz_demo.py§ were not run.

## Implications for Phase 0

Only NavalToolbox provides a conventional regression suite. Shipshape and FreeCAD Ship need independent analytic benchmarks before their numerical results can be treated as verified. The existing upstream tests mostly cover generic ships and meshes; none validates an original sailing monohull.
