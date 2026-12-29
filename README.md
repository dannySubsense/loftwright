# Loftwright

Loftwright is independent ship hull development software for Rhino 3D.

This repository currently holds the Phase 0 foundation, the Phase 1 domain contracts, the classical SAC parametric hull generator, Rabl fairing, staged agent edits, the Rhino 8 workbench scaffold, the Stage 0 Parametric Study precedents dataset, free-to-trim GZ / AVS stability, and the iterative NURBS fairing optimizer.

Planning documents:

- [`docs/SPEC.md`](docs/SPEC.md) locks product scope, the classical design sequence, data contracts, numerical gates, and what is built versus planned.
- [`docs/BUILD_PLAN.md`](docs/BUILD_PLAN.md) records landed PRs #1–#10 and the remaining Phase 1–3 units.

## Layout

- `src/loftwright/` is the installable package. `domain/` holds the canonical SI contracts; `revisions.py` stores immutable named design revisions; `hull/` generates the original 39 ft NURBS hull from classical yacht-design curves (`parametric.py`: master section `Ax`, sectional-area curve, fair sheer / rocker / planform, and C2 round-bilge stations) and the derived mesh; `hydrostatics/` computes closed-mesh hydrostatics, yacht ratios, and free-to-trim GZ / AVS stability curves; `fairing/` implements S. S. Rabl diagonals, mathematical fairness diagnostics, and the iterative NURBS control-point fairing optimizer; `envelopes/` holds curated hull-class coefficient bands; `precedents/` loads the built-vessel seed and runs the Stage 0 Parametric Study; `agent/` exposes the inspect / propose / accept tool boundary; `pipeline.py` writes a verified revision; `cli.py` is the JSON bridge used by Rhino (`python -m loftwright`), including `precedents`, `stability`, and `fair`.
- `data/precedents/` holds `schema.json`, the 48-vessel `seed_vessels.json` seed, and the provenance policy for Stage 0 research.
- `data/precedent_sections/` holds open canoe-body stations, family labels, and HAER offset transcriptions used to judge whether a hull looks like a real boat of a stated type.
- `data/sor/offshore-39.yaml` is the DRAFT Statement of Requirements for the current 39 ft reference hull. Unknown fields stay blank.
- `docs/research/precedent-sections.md` records the precedent-section overlay, family envelopes, and the proposed acceptance gate.
- `src/rhino/` holds the Rhino 8 C# plug-in, the Rhino-independent Core library, and xUnit tests. See `src/rhino/README.md`.
- `docs/SPEC.md` and `docs/BUILD_PLAN.md` are the planning lock for work after Phase 1 Unit 8. `docs/adr/002-agentic-fairing-loop.md` records the three-layer fairing architecture and the ORC exclusion.
- `tests/` holds Phase 1 unit tests for the contracts, revision store, hull generator, classical SAC construction, B08 parameter variations, Rabl fairing, yacht ratios, staged edits, GZ / AVS stability, the Stage 0 precedents study, and the NURBS fairing optimizer.
- `scripts/render_hull_preview.py` writes the default 39 ft lines plan with Rabl diagonals, a contracted 2x fairing view, and 3D preview PNGs. Pass `--contracted` to redraw the primary lines plan in the compressed view.
- `scripts/render_faired_hull.py` writes high-resolution 3D, Rabl lines-plan, contracted, and GZ stability PNGs of the faired 39 ft hull.
- `scripts/render_sac_hull.py` writes the classical SAC 39 ft views, Rabl lines plan, contracted fairing view, sectional-area curve, and GZ stability PNGs.
- `manifest/` pins the upstream repositories inspected in Phase 0. It also records the file-level license review and the subsystem and test map.
- `benchmarks/` holds 65 original B01 to B05 hydrostatics fixtures, the analytic reference solver, runners, tests, recorded results, and the B09 wall-sided GZ check in `benchmarks/b09_wall_sided_gz.py`.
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
.venv/bin/pip install pydantic jsonschema trimesh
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

Run the B09 wall-sided GZ check (not currently a CI job):

```sh
.venv/bin/python benchmarks/b09_wall_sided_gz.py
```

Build the Rhino workbench libraries and run the Core tests:

```sh
dotnet build src/rhino/Loftwright.sln
dotnet test src/rhino/Loftwright.Core.Tests
```

`test_compatibility_signatures_against_pinned_source_without_import` looks for `shipshape/src/shipshape/physics/geometry.py` under `LOFTWRIGHT_UPSTREAM_DIR`, or under `upstream/` at the repository root when that variable is unset. The test skips when that file is absent. This repository does not vendor Shipshape.
