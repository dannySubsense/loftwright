# Loftwright

Loftwright is independent ship hull development software for Rhino 3D.

This repository currently holds the Phase 0 foundation and the Phase 1 Unit 1 package scaffold. The Rhino workbench is not in this tree yet.

## Layout

- `src/loftwright/` is the installable package. `domain/` holds the canonical SI contracts; `revisions.py` stores immutable named design revisions.
- `tests/` holds Phase 1 unit tests for those contracts and the revision store.
- `manifest/` pins the upstream repositories inspected in Phase 0. It also records the file-level license review and the subsystem and test map.
- `benchmarks/` holds 65 original B01 to B05 hydrostatics fixtures, the analytic reference solver, runners, tests, and recorded results.
- `spikes/shipshape-adapter/` holds ADR-001, a clean-room canonical geometry IR, a `rhino3dm` adapter, original `.3dm` fixtures, and adapter tests.

Canonical Phase 1 conventions follow ADR-001: SI metres, kilograms, and newtons; right-handed frame `+X` bow, `+Y` port, `+Z` up; positive heel lowers starboard; positive trim raises the bow. Phase 0 benchmark fixtures use the opposite trim sign and must be converted at the adapter boundary.

## License boundaries

The files in this repository are original work. They do not vendor FreeCAD Ship, Shipshape, Solar Proa, or NavalToolbox.

- FreeCAD Ship is LGPL-2.1-or-later. Keep it as an external comparator.
- NavalToolbox is AGPL-3.0-or-later. Do not copy it into this repository or link it into the product.
- Shipshape declares Apache-2.0 in `LICENSE` and MIT in packaging metadata. Keep it out of the product until the maintainer clarifies.
- Solar Proa code is Apache-2.0. Treat its generated models as CC-BY-SA-4.0 and keep them out of original hull designs.

Read `manifest/LICENSE_AND_RIGHTS_MANIFEST.md` for the file-level review.

## License

Loftwright is licensed under the Apache License, Version 2.0. See `LICENSE`.

## Tests

Create a virtual environment at the repository root, then install the test dependencies.

```sh
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pip install numpy pydantic jsonschema trimesh rhino3dm==9.2.0
```

Run the Phase 1 unit tests from the repository root.

```sh
.venv/bin/python -m pytest tests/
```

Run the benchmark suite from the repository root.

```sh
PYTHONPATH=benchmarks .venv/bin/python -m pytest benchmarks/tests
```

Run the adapter suite from the repository root.

```sh
.venv/bin/python -m pytest spikes/shipshape-adapter/tests
```

`test_compatibility_signatures_against_pinned_source_without_import` looks for `shipshape/src/shipshape/physics/geometry.py` under `LOFTWRIGHT_UPSTREAM_DIR`, or under `upstream/` at the repository root when that variable is unset. The test skips when that file is absent. This repository does not vendor Shipshape.
