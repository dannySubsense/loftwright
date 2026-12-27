# Phase 0 analytic hydrostatics benchmarks B01–B05

Run completed 2026-12-28T04:09:25.434312+08:00 (Asia/Singapore). The corpus contains 65 original fixtures.

The clean-room mesh baseline passed every gated benchmark. NavalToolbox and FreeCAD Ship each failed some cases, for different reasons described below. These are numerical verification results against analytic geometry, not validation against physical measurements.

## Summary

Each cell gives the benchmark outcome and the number of passing / failing / unsupported fixtures. For B04, the outcome uses the finest ellipsoid mesh, the planar barge meshes, and the convergence order. Coarse ellipsoid results remain listed as failures where they exceed the accuracy tolerance.

| Benchmark | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep | FreeCAD Ship faceted |
| --- | --- | --- | --- | --- |
| B01 | **PASS** (19 / 0 / 0) | **FAIL** (12 / 7 / 0) | **FAIL** (14 / 4 / 1) | **FAIL** (14 / 4 / 1) |
| B02 | **PASS** (10 / 0 / 0) | **FAIL** (6 / 4 / 0) | **FAIL** (7 / 3 / 0) | **FAIL** (3 / 2 / 0) |
| B03 | **PASS** (14 / 0 / 0) | **FAIL** (7 / 7 / 0) | **FAIL** (8 / 6 / 0) | not run |
| B04 | **PASS** (5 / 4 / 0) | **FAIL** (3 / 6 / 0) | **PASS** (9 / 0 / 0) | **FAIL** (3 / 4 / 0) |
| B05 | **PASS** (13 / 0 / 0) | **FAIL** (9 / 4 / 0) | not run | **FAIL** (6 / 7 / 0) |

FreeCAD Ship B05 used the faceted path because the invalid inputs are defective meshes. The faceted FreeCAD path also ran planar B01/B02 cases and the first four ellipsoid refinement levels; converting finer ellipsoid meshes into individual CAD faces is slow.

## Environment and provenance

- Platform: Linux-6.12.115+-x86_64-with-glibc2.41. Core environment: .venv-bench, Python 3.13.
- NavalToolbox: PyPI prebuilt wheel navaltoolbox-0.10.0-cp313-cp313-manylinux_2_28_x86_64.whl, installed in the separate environment /tmp/batten-bench-venv. Wheel SHA-256: d11317426c2831727223c2600087c9722cd4528c4a3dc5b2cf96676024aed231. The installed extension binary matches this wheel. The upstream annotated tag v0.10.0 resolves to the pinned commit 6802d75ae8a977ec6c503c6464b8a1bd2fce858c. The published binary was not independently proven to be bit-for-bit identical to a build of that commit.
- Building NavalToolbox from the pinned source failed because the box has no C++ compiler. A retry with a local Zig compiler failed at linking because -lstdc++ is unavailable. See logs/navaltoolbox_build_initial_failure.log, logs/navaltoolbox_build_zig_initial_failure.log, and logs/navaltoolbox_build.log.
- NavalToolbox is AGPL-3.0-or-later and ran only as an external subprocess exchanging JSON files. The core reference and schema packages do not import it. Process separation alone does not settle licensing obligations for a distributed product.
- FreeCAD: no system freecad or freecadcmd was installed, and Docker, Conda, and Flatpak were unavailable. The official FreeCAD 26.3 Linux x86_64 AppImage was downloaded and extracted to /tmp/batten-bench-venv/freecad-runtime/ without sudo or FUSE. Its SHA-256 matched the GitHub release digest: e2028091b1e4168ce75f62f49e9a6694932f7865911a712efed1368ee96c39b2.
- FreeCAD Ship commit 8ddc63c726779d339680ad9e42cee2be0bd2e1a9 (LGPL-2.1-or-later) ran unmodified in that headless runtime. The runner loaded the numerical modules without executing the workbench's GUI package initializers and supplied simple ship and weight objects. FreeCAD Ship hydrostatics depends on FreeCAD Part and document objects; it was not run as standalone pure Python.
- All fixtures are original analytic geometry. No Island or ORC data were used.

## Conventions and tolerances

+x is forward, +y is port, +z is up, and the keel is z=0. Units are SI. Positive heel lowers starboard; positive trim lowers the bow. Buoyancy and flotation centers are reported in the canonical body frame. KB is the body-frame VCB above z=0, and KM = KB + BM; this reporting convention is also used for inclined cases. Waterplane second moments are centroidal and measured in the waterplane.

The Phase 0 brief does not specify numerical tolerances and requires a naval architect to establish them. These provisional tolerances were set before the runs:

- Planar bodies: absolute error ≤ max(2×10⁻⁵ × |reference|, 2×10⁻⁵ × (1 m)^p), allowing for NavalToolbox's float32 STL input.
- Curved bodies: absolute error ≤ max(0.5% × |reference|, 0.002 × (1 m)^p).
- p is the length dimension of the quantity. Relative error is undefined and shown as — when the reference is zero.
- B04 convergence gate: final observed volume-error order between 1.5 and 2.5.

Some reported quantities are algebraic derivatives of solver outputs, such as inertia = BM × volume, or the righting arm at a fixed waterplane from the solver's center of buoyancy. The JSON records the source of every value. Constant-volume GZ uses each external solver's own stability routine. NavalToolbox does not expose the transverse flotation center, and its longitudinal flotation center was not reconstructed for heeled cases; those entries are unsupported.

The reference is closed-form for upright polyhedra and uses exact clipping of the analytic polyhedron for inclined polyhedra. Ellipsoid volume, centers, and waterplane properties are closed-form; only the general ellipsoid's wetted area uses high-order quadrature. Constant-volume references solve for the waterline by bisection.

## Findings

### NavalToolbox

- **Waterlines through mesh vertices:** NavalToolbox rejected valid closed meshes with a waterline clipping error stating that a cut loop did not close, including the nominal B01 barge. The default planar mesh has two divisions per edge, placing vertices at z=1 m. The clean-room baseline solved the same meshes exactly.
- **Supplementary tessellation check:** 18 of 18 failed planar fixtures passed when the same polyhedron was supplied with one division per edge. These supplementary results do not change the primary outcomes.
- **Constant-volume accuracy:** in B02_wedge_gz, NavalToolbox returned 15.0009155 m³ instead of 15 m³, a relative error of 6.10×10⁻⁵, above the 2×10⁻⁵ planar tolerance.
- **90° heel:** on the canonical two-division barge, the 90° case failed at the hydrostatics evaluation following the stability calculation. In a supplementary check, NavalToolbox returned GZ=0 for 2 and 4 divisions and GZ=0.2 m for 1 and 3 divisions. The analytic value is 0.2 m.
- **Invalid geometry:** it accepted disconnected shells, overlapping shells, a closed self-intersecting shell, and the near-tangent case. Disconnected multihulls can be intentional in a general naval solver, but the single-hull fixture policy rejects them.
- **Repeatability:** some repeated results differed at floating-point roundoff level. The nominal barge clipping error message also changed between runs, although both runs raised the same error.

### FreeCAD Ship

- **Transverse metacentric radius at heel:** BMT() has no roll argument and divides the heeled waterplane inertia by the volume at zero roll. Every tested fixed case with nonzero heel returned an incorrect transverse BM. Longitudinal BM, volume, and buoyancy centers were otherwise consistent.
- **Density:** FreeCAD Ship assumes 1025 kg/m³. The fresh-water displacement reported here is the FreeCAD volume multiplied by the fixture density.
- **GZ trim:** the GZ routine supports free trim or zero trim only. The fixed nonzero-trim GZ case is marked unsupported.
- **Ellipsoid construction:** applying an affine transform to a whole sphere in FreeCAD 26.3 produced a defective B-spline solid and inaccurate hydrostatics. The final runs use a native sphere for the sphere fixture and eight separately transformed and fused octants for the ellipsoid, which removed this conversion error.
- **Invalid geometry:** FreeCAD Ship returned numerical results for inverted normals, a flipped face, disconnected and overlapping shells, one degenerate-triangle case, and tangent or near-tangent waterplanes. For the tangent case, its fallback randomly perturbs the free surface, so repeated runs returned different volumes.
- **Empty mesh:** the empty-mesh rejection in the FreeCAD column was raised by the benchmark adapter before calling FreeCAD Ship.

## B04 convergence

Ellipsoid at 1.3 m draft. Each refinement halves the characteristic mesh size. Order = log2(previous error / current error).

| Solver | Triangles | Volume (m³) | Absolute volume error (m³) | Relative volume error | Volume order |
| --- | --- | --- | --- | --- | --- |
| Clean-room mesh | 20 | 14.37316 | 8.191328 | 0.3630185 | — |
| Clean-room mesh | 80 | 19.96211 | 2.602377 | 0.1153306 | 1.654268 |
| Clean-room mesh | 320 | 21.87492 | 0.6895697 | 0.03055995 | 1.916061 |
| Clean-room mesh | 1280 | 22.38907 | 0.1754235 | 0.007774317 | 1.974854 |
| Clean-room mesh | 5120 | 22.52041 | 0.04408112 | 0.001953561 | 1.992609 |
| Clean-room mesh | 20480 | 22.55346 | 0.01102779 | 4.8872e-04 | 1.999018 |
| NavalToolbox | 20 | 14.37316 | 8.191328 | 0.3630185 | — |
| NavalToolbox | 80 | 19.96211 | 2.602376 | 0.1153306 | 1.654268 |
| NavalToolbox | 320 | 21.87492 | 0.6895698 | 0.03055996 | 1.916061 |
| NavalToolbox | 1280 | 22.38907 | 0.1754236 | 0.00777432 | 1.974854 |
| NavalToolbox | 5120 | 22.52041 | 0.04408119 | 0.001953564 | 1.992608 |
| NavalToolbox | 20480 | 22.55346 | 0.01102781 | 4.8872e-04 | 1.999017 |
| FreeCAD Ship BRep | 20 | 22.56449 | 2.5139e-06 | 1.1141e-07 | n/a |
| FreeCAD Ship BRep | 80 | 22.56449 | 2.5139e-06 | 1.1141e-07 | n/a |
| FreeCAD Ship BRep | 320 | 22.56449 | 2.5139e-06 | 1.1141e-07 | n/a |
| FreeCAD Ship BRep | 1280 | 22.56449 | 2.5139e-06 | 1.1141e-07 | n/a |
| FreeCAD Ship BRep | 5120 | 22.56449 | 2.5139e-06 | 1.1141e-07 | n/a |
| FreeCAD Ship BRep | 20480 | 22.56449 | 2.5139e-06 | 1.1141e-07 | n/a |
| FreeCAD Ship faceted | 20 | 14.37316 | 8.191328 | 0.3630185 | — |
| FreeCAD Ship faceted | 80 | 19.96211 | 2.602377 | 0.1153306 | 1.654268 |
| FreeCAD Ship faceted | 320 | 21.87492 | 0.6895697 | 0.03055995 | 1.916061 |
| FreeCAD Ship faceted | 1280 | 22.3891 | 0.1753891 | 0.007772791 | 1.975138 |

Final observed orders:

| Solver | volume | vcb | waterplane_area | i_t | i_l | wetted_surface |
| --- | --- | --- | --- | --- | --- | --- |
| Clean-room mesh | 1.999018 | 1.997221 | 2.134886 | 2.245652 | 2.017606 | 1.948248 |
| NavalToolbox | 1.999017 | 1.997222 | 2.134891 | 2.24564 | 2.017627 | 1.948239 |
| FreeCAD Ship BRep | n/a | n/a | n/a | n/a | n/a | n/a |
| FreeCAD Ship faceted | 1.975138 | 1.992878 | 1.921285 | 1.847045 | 1.968917 | 1.994914 |

The exact FreeCAD BRep is independent of mesh refinement and provides the exact-geometry comparison. Planar barge refinement:

| Fixture | Triangles | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep | FreeCAD Ship faceted |
| --- | --- | --- | --- | --- | --- |
| B04_barge_level_1 | 12 | pass; ΔV=0 m³ | pass; ΔV=7.1054e-15 m³ | pass; ΔV=0 m³ | pass; ΔV=0 m³ |
| B04_barge_level_2 | 48 | pass; ΔV=0 m³ | rejected | pass; ΔV=0 m³ | pass; ΔV=0 m³ |
| B04_barge_level_4 | 192 | pass; ΔV=0 m³ | rejected | pass; ΔV=0 m³ | pass; ΔV=0 m³ |

## B03 invariance

Each transformed result is compared with the same solver's result on the base fixture. The doubled-size case is scaled back to the original size. Unavailable means at least one of the two calculations failed.

| Fixture | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- |
| B03_barge_gz_translation | pass | pass | pass |
| B03_barge_scale2 | pass | unavailable | pass |
| B03_barge_translation | pass | unavailable | pass |
| B03_barge_unit_cm | pass | unavailable | pass |
| B03_barge_unit_ft | pass | unavailable | pass |
| B03_barge_unit_mm | pass | unavailable | pass |
| B03_barge_yaw90 | pass | unavailable | pass |
| B03_ellipsoid_translation | pass | pass | pass |
| B03_wedge_mirror_x | pass | pass | pass |
| B03_wedge_mirror_y | pass | pass | pass |
| B03_wedge_translation_tilted | pass | pass | pass |
| B03_wedge_yaw180 | pass | pass | pass |
| B03_wedge_yaw37 | pass | unavailable | pass |
| B03_wedge_yaw37_normalized | pass | pass | pass |

Unit fixtures were converted to metres by the adapter. Other spatial transforms were passed directly to the solvers, except B03_wedge_yaw37_normalized. For the native 37° yaw case, directional waterplane moments refer to different axes, so only invariant quantities and mapped centers were compared.

## B05 rejection matrix

External solvers received the invalid geometry directly, without the clean-room validator. PASS means the input was rejected consistently; FAIL means it was accepted or the rejection was inconsistent.

| Fixture | Expected baseline code | Clean-room mesh | NavalToolbox | FreeCAD Ship faceted |
| --- | --- | --- | --- | --- |
| B05_degenerate_collinear | DEGENERATE | **PASS**: rejected; DEGENERATE: 1 zero-area triangle(s); first face 12 | **PASS**: rejected; Failed to load STL: IO error: Mesh topology error: 4 directed edge(s) fail the pairing check. The mesh is n... | **PASS**: rejected; FreeCAD Ship returned zero submerged volume |
| B05_degenerate_repeated | DEGENERATE | **PASS**: rejected; DEGENERATE: 1 zero-area triangle(s); first face 12 | **PASS**: rejected; Failed to load STL: IO error: Mesh topology error: 2 directed edge(s) fail the pairing check. The mesh is n... | **FAIL**: accepted, V=30 m³ |
| B05_disconnected | DISCONNECTED | **PASS**: rejected; DISCONNECTED: 2 disconnected surface components; fixture requires one hull | **FAIL**: accepted, V=60 m³ | **FAIL**: accepted, V=60 m³ |
| B05_duplicate_face | NONMANIFOLD | **PASS**: rejected; NONMANIFOLD: 3 edge(s) shared by more than two faces | **PASS**: rejected; Failed to load STL: IO error: Mesh topology error: 6 directed edge(s) fail the pairing check. The mesh is n... | **PASS**: rejected; FreeCAD Ship returned zero submerged volume |
| B05_empty | EMPTY | **PASS**: rejected; EMPTY: mesh has no vertices or faces | **PASS**: rejected; Failed to load STL: IO error: No geometry data in STL file | **PASS**: rejected; empty mesh |
| B05_flipped_face | INCONSISTENT_ORIENTATION | **PASS**: rejected; INCONSISTENT_ORIENTATION: 3 edge(s) with inconsistent winding | **PASS**: rejected; Failed to load STL: IO error: Mesh topology error: 3 directed edge(s) fail the pairing check. The mesh is n... | **FAIL**: accepted, V=30 m³ |
| B05_inverted | INVERTED | **PASS**: rejected; INVERTED: signed volume is -60; normals must point outward | **PASS**: rejected; Failed to load STL: IO error: Mesh orientation error: signed volume is -6.000000e1 m³. The mesh is inside-o... | **FAIL**: accepted, V=30 m³ |
| B05_near_tangent | NEAR_TANGENT | **PASS**: rejected; NEAR_TANGENT: waterplane is within 0.1% of the curved body's vertical extent from an extremum | **FAIL**: accepted, V=3.5242e-08 m³ | **FAIL**: accepted, V=3.5242e-08 m³ |
| B05_open_bottom | OPEN | **PASS**: rejected; OPEN: 3 boundary edge(s); mesh is not watertight | **PASS**: rejected; Failed to load STL: IO error: Mesh topology error: 3 directed edge(s) fail the pairing check. The mesh is n... | **PASS**: rejected; FreeCAD Ship returned zero submerged volume |
| B05_open_deck | OPEN | **PASS**: rejected; OPEN: 4 boundary edge(s); mesh is not watertight | **PASS**: rejected; Failed to load STL: IO error: Mesh topology error: 4 directed edge(s) fail the pairing check. The mesh is n... | **PASS**: rejected; FreeCAD Ship returned zero submerged volume |
| B05_overlapping | DISCONNECTED | **PASS**: rejected; DISCONNECTED: 2 disconnected surface components; fixture requires one hull | **FAIL**: accepted, V=54 m³ | **FAIL**: accepted, V=30 m³ |
| B05_self_intersecting | SELF_INTERSECTION | **PASS**: rejected; SELF_INTERSECTION: triangles 0 and 12 intersect | **FAIL**: accepted, V=6.516756 m³ | **PASS**: rejected; FreeCAD Ship returned zero submerged volume |
| B05_tangent_bottom | DRY_OR_TANGENT | **PASS**: rejected; DRY_OR_TANGENT: waterplane does not immerse the body | **PASS**: rejected; No submerged volume at this draft | **FAIL**: accepted, V=1.1947e-04 m³ |

The near-tangent case is a project policy: a valid curved body immersed by less than 0.1% of its extent is rejected as ill-conditioned. A solver returning a small positive volume is not necessarily computing that volume incorrectly.

## Runtime and repeatability

Solvers ran concurrently, so timings are indicative only. Runtime includes input conversion and, for the baseline, geometry validation.

| Solver | Cases | Total runtime (s) | Median runtime (s) | Repeated cases | Bitwise identical | Numerically repeatable |
| --- | --- | --- | --- | --- | --- | --- |
| Clean-room mesh | 65 | 69.410 | 0.0285 | 18 | 18 | 18 |
| NavalToolbox | 65 | 2.495 | 0.0027 | 18 | 13 | 16 |
| FreeCAD Ship BRep | 52 | 20.186 | 0.0487 | 5 | 5 | 5 |
| FreeCAD Ship faceted | 44 | 15.229 | 0.2121 | 18 | 17 | 17 |

## Recommendations

1. Keep the independent analytic fixtures and the clean-room validator as regression gates. Validate every imported hull before sending it to an external solver, and require explicit handling of multihulls.
2. FreeCAD Ship is suitable as an external exact-geometry reference for upright hydrostatics and zero-trim GZ, provided ellipsoid construction is checked. Do not use its BMT() result for heeled waterplanes without correcting the volume used.
3. NavalToolbox agrees closely with the clean-room mesh solver when its clipping succeeds, but it needs a fix or a controlled preprocessing step for waterlines that pass through mesh vertices. Do not silently perturb the waterline without recording the change.
4. Control mesh refinement for curved hulls. The ellipsoid volume error was about 0.78% at 1,280 triangles and 0.049% at 20,480 triangles.
5. Have a naval architect approve tolerances before treating any result as an accuracy claim. No result here establishes safety or regulatory compliance.

## Reproduction

    cd /workspace/batten-phase0/benchmarks
    .venv-bench/bin/python -m reference.generate_fixtures
    .venv-bench/bin/python -m runners.run_suite
    /tmp/batten-bench-venv/bin/python runners/naval_supplement.py
    .venv-bench/bin/python -m pytest -q tests
    .venv-bench/bin/python -m runners.write_report

Latest test result: **109 passed in 5.64s**. Tests verify the schema, reference calculations, mesh handling, and harness; they do not require external solvers to pass every benchmark.

## Numerical comparisons

These tables include every compared quantity for the baseline, NavalToolbox, and FreeCAD Ship BRep. Faceted FreeCAD values are in results/b01_b05_comparisons.csv and the JSON results. At 90° heel, the canonical draft is undefined because the waterplane is parallel to the body z axis; that quantity is excluded from comparison.

### B01

#### B01_barge_combined

Combined heel and trim with offset center of gravity. Reference: Exact clipping of the analytic convex polyhedron by the waterplane; no mesh discretization.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **fail**; FreeCAD Ship faceted: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 0; rel 0; pass | 30; abs 1.4211e-14; rel 4.7370e-16; pass | 30; abs 0; rel 0; pass |
| displacement | kg | 30750 | 30750; abs 0; rel 0; pass | 30750; abs 1.4552e-11; rel 4.7323e-16; pass | 30750; abs 0; rel 0; pass |
| lcb | m | -0.2938663 | -0.2938663; abs 6.1062e-16; rel 2.0779e-15; pass | -0.2938663; abs 2.2204e-16; rel 7.5560e-16; pass | -0.2938663; abs 3.3307e-16; rel 1.1334e-15; pass |
| tcb | m | -0.1054056 | -0.1054056; abs 1.2490e-16; rel 1.1849e-15; pass | -0.1054056; abs 9.7145e-17; rel 9.2163e-16; pass | -0.1054056; abs 6.9389e-17; rel 6.5830e-16; pass |
| vcb | m | 0.5125883 | 0.5125883; abs 1.1102e-16; rel 2.1659e-16; pass | 0.5125883; abs 2.2204e-16; rel 4.3318e-16; pass | 0.5125883; abs 1.1102e-16; rel 2.1659e-16; pass |
| waterplane_area | m^2 | 30.31329 | 30.31329; abs 3.5527e-15; rel 1.1720e-16; pass | 30.31329; abs 3.5527e-15; rel 1.1720e-16; pass | 30.31329; abs 0; rel 0; pass |
| lcf | m | 0 | 2.4905e-16; abs 2.4905e-16; rel —; pass | unsupported | -2.0848e-17; abs 2.0848e-17; rel —; pass |
| tcf | m | 0 | 1.4055e-16; abs 1.4055e-16; rel —; pass | unsupported | -2.6633e-16; abs 2.6633e-16; rel —; pass |
| i_t | m^4 | 23.19011 | 23.19011; abs 7.1054e-15; rel 3.0640e-16; pass | 23.19011; abs 3.5527e-15; rel 1.5320e-16; pass | 19.34076; abs 3.849348; rel 0.1659909; fail |
| i_l | m^4 | 252.9188 | 252.9188; abs 0; rel 0; pass | 252.9188; abs 0; rel 0; pass | 252.9188; abs 2.8422e-14; rel 1.1237e-16; pass |
| bm_t | m | 0.7730036 | 0.7730036; abs 2.2204e-16; rel 2.8725e-16; pass | 0.7730036; abs 3.3307e-16; rel 4.3087e-16; pass | 0.6446921; abs 0.1283116; rel 0.1659909; fail |
| bm_l | m | 8.430628 | 8.430628; abs 0; rel 0; pass | 8.430628; abs 3.5527e-15; rel 4.2141e-16; pass | 8.430628; abs 0; rel 0; pass |
| kb | m | 0.5125883 | 0.5125883; abs 1.1102e-16; rel 2.1659e-16; pass | 0.5125883; abs 2.2204e-16; rel 4.3318e-16; pass | 0.5125883; abs 1.1102e-16; rel 2.1659e-16; pass |
| km_t | m | 1.285592 | 1.285592; abs 2.2204e-16; rel 1.7272e-16; pass | 1.285592; abs 6.6613e-16; rel 5.1815e-16; pass | 1.15728; abs 0.1283116; rel 0.0998074; fail |
| km_l | m | 8.943216 | 8.943216; abs 1.7764e-15; rel 1.9863e-16; pass | 8.943216; abs 3.5527e-15; rel 3.9725e-16; pass | 8.943216; abs 0; rel 0; pass |
| gm_t | m | 0.385592 | 0.385592; abs 2.2204e-16; rel 5.7585e-16; pass | 0.385592; abs 6.6613e-16; rel 1.7276e-15; pass | 0.2572804; abs 0.1283116; rel 0.3327652; fail |
| gm_l | m | 8.043216 | 8.043216; abs 1.7764e-15; rel 2.2085e-16; pass | 8.043216; abs 3.5527e-15; rel 4.4170e-16; pass | 8.043216; abs 0; rel 0; pass |
| wetted_surface | m^2 | 56 | 56; abs 0; rel 0; pass | 56; abs 7.1054e-15; rel 1.2688e-16; pass | 56; abs 7.1054e-15; rel 1.2688e-16; pass |
| gz | m | -0.09807767 | -0.09807767; abs 1.1102e-16; rel 1.1320e-15; pass | -0.09807767; abs 5.5511e-17; rel 5.6599e-16; pass | -0.09807767; abs 4.1633e-17; rel 4.2449e-16; pass |
| longitudinal_arm | m | -0.6802713 | -0.6802713; abs 5.5511e-16; rel 8.1601e-16; pass | -0.6802713; abs 2.2204e-16; rel 3.2641e-16; pass | -0.6802713; abs 3.3307e-16; rel 4.8961e-16; pass |

#### B01_barge_deep

Deep draft in seawater. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 48 | 48; abs 1.4211e-14; rel 2.9606e-16; pass | 48; abs 7.1054e-15; rel 1.4803e-16; pass | 48; abs 0; rel 0; pass |
| displacement | kg | 49200 | 49200; abs 1.4552e-11; rel 2.9577e-16; pass | 49200; abs 7.2760e-12; rel 1.4789e-16; pass | 49200; abs 0; rel 0; pass |
| lcb | m | 0 | -1.8504e-17; abs 1.8504e-17; rel —; pass | -3.7007e-17; abs 3.7007e-17; rel —; pass | 0; abs 0; rel —; pass |
| tcb | m | 0 | 2.3997e-17; abs 2.3997e-17; rel —; pass | 2.3130e-17; abs 2.3130e-17; rel —; pass | -5.5879e-18; abs 5.5879e-18; rel —; pass |
| vcb | m | 0.8 | 0.8; abs 5.5511e-16; rel 6.9389e-16; pass | 0.8; abs 2.2204e-16; rel 2.7756e-16; pass | 0.8; abs 0; rel 0; pass |
| waterplane_area | m^2 | 30 | 30; abs 0; rel 0; pass | 30; abs 0; rel 0; pass | 30; abs 0; rel 0; pass |
| lcf | m | 0 | 0; abs 0; rel —; pass | -1.9737e-17; abs 1.9737e-17; rel —; pass | -1.7764e-17; abs 1.7764e-17; rel —; pass |
| tcf | m | 0 | -2.2204e-17; abs 2.2204e-17; rel —; pass | unsupported | -3.4925e-17; abs 3.4925e-17; rel —; pass |
| i_t | m^4 | 22.5 | 22.5; abs 0; rel 0; pass | 22.5; abs 0; rel 0; pass | 22.5; abs 0; rel 0; pass |
| i_l | m^4 | 250 | 250; abs 0; rel 0; pass | 250; abs 0; rel 0; pass | 250; abs 2.8422e-14; rel 1.1369e-16; pass |
| bm_t | m | 0.46875 | 0.46875; abs 1.1102e-16; rel 2.3685e-16; pass | 0.46875; abs 5.5511e-17; rel 1.1842e-16; pass | 0.46875; abs 0; rel 0; pass |
| bm_l | m | 5.208333 | 5.208333; abs 8.8818e-16; rel 1.7053e-16; pass | 5.208333; abs 8.8818e-16; rel 1.7053e-16; pass | 5.208333; abs 8.8818e-16; rel 1.7053e-16; pass |
| kb | m | 0.8 | 0.8; abs 5.5511e-16; rel 6.9389e-16; pass | 0.8; abs 2.2204e-16; rel 2.7756e-16; pass | 0.8; abs 0; rel 0; pass |
| km_t | m | 1.26875 | 1.26875; abs 6.6613e-16; rel 5.2503e-16; pass | 1.26875; abs 2.2204e-16; rel 1.7501e-16; pass | 1.26875; abs 0; rel 0; pass |
| km_l | m | 6.008333 | 6.008333; abs 8.8818e-16; rel 1.4782e-16; pass | 6.008333; abs 8.8818e-16; rel 1.4782e-16; pass | 6.008333; abs 8.8818e-16; rel 1.4782e-16; pass |
| gm_t | m | 0.46875 | 0.46875; abs 6.6613e-16; rel 1.4211e-15; pass | 0.46875; abs 2.2204e-16; rel 4.7370e-16; pass | 0.46875; abs 0; rel 0; pass |
| gm_l | m | 5.208333 | 5.208333; abs 8.8818e-16; rel 1.7053e-16; pass | 5.208333; abs 8.8818e-16; rel 1.7053e-16; pass | 5.208333; abs 8.8818e-16; rel 1.7053e-16; pass |
| wetted_surface | m^2 | 71.6 | 71.6; abs 0; rel 0; pass | 71.6; abs 5.6843e-14; rel 7.9390e-16; pass | 71.6; abs 0; rel 0; pass |
| gz | m | 0 | -2.3997e-17; abs 2.3997e-17; rel —; pass | -2.3130e-17; abs 2.3130e-17; rel —; pass | 5.5879e-18; abs 5.5879e-18; rel —; pass |
| longitudinal_arm | m | 0 | -1.8504e-17; abs 1.8504e-17; rel —; pass | -3.7007e-17; abs 3.7007e-17; rel —; pass | 0; abs 0; rel —; pass |

#### B01_barge_gz_0

Constant-displacement barge righting arm at 0 degrees heel. Reference: Exact analytic geometry; bisection for constant displaced volume at fixed heel and trim.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 7.1054e-11; rel 2.3685e-12; pass | 30; abs 1.7124e-12; rel 5.7080e-14; pass | 30; abs 3.5527e-15; rel 1.1842e-16; pass |
| displacement | kg | 30750 | 30750; abs 7.2832e-08; rel 2.3685e-12; pass | 30750; abs 1.7535e-09; rel 5.7025e-14; pass | 30750; abs 3.6380e-12; rel 1.1831e-16; pass |
| lcb | m | 0 | 0; abs 0; rel —; pass | 5.9212e-17; abs 5.9212e-17; rel —; pass | 0; abs 0; rel —; pass |
| tcb | m | 0 | 0; abs 0; rel —; pass | 1.8504e-17; abs 1.8504e-17; rel —; pass | -1.4901e-18; abs 1.4901e-18; rel —; pass |
| vcb | m | 0.5 | 0.5; abs 1.1842e-12; rel 2.3684e-12; pass | 0.5; abs 2.8644e-14; rel 5.7288e-14; pass | 0.5; abs 1.1102e-16; rel 2.2204e-16; pass |
| waterplane_area | m^2 | 30 | 30; abs 0; rel 0; pass | 30; abs 0; rel 0; pass | unsupported |
| lcf | m | 0 | 0; abs 0; rel —; pass | -1.9737e-17; abs 1.9737e-17; rel —; pass | unsupported |
| tcf | m | 0 | 0; abs 0; rel —; pass | unsupported | unsupported |
| i_t | m^4 | 22.5 | 22.5; abs 0; rel 0; pass | 22.5; abs 0; rel 0; pass | unsupported |
| i_l | m^4 | 250 | 250; abs 0; rel 0; pass | 250; abs 2.8422e-14; rel 1.1369e-16; pass | unsupported |
| bm_t | m | 0.75 | 0.75; abs 1.7764e-12; rel 2.3685e-12; pass | 0.75; abs 4.2855e-14; rel 5.7139e-14; pass | unsupported |
| bm_l | m | 8.333333 | 8.333333; abs 1.9737e-11; rel 2.3685e-12; pass | 8.333333; abs 4.7429e-13; rel 5.6914e-14; pass | unsupported |
| kb | m | 0.5 | 0.5; abs 1.1842e-12; rel 2.3684e-12; pass | 0.5; abs 2.8644e-14; rel 5.7288e-14; pass | 0.5; abs 1.1102e-16; rel 2.2204e-16; pass |
| km_t | m | 1.25 | 1.25; abs 5.9219e-13; rel 4.7375e-13; pass | 1.25; abs 1.4211e-14; rel 1.1369e-14; pass | unsupported |
| km_l | m | 8.833333 | 8.833333; abs 1.8552e-11; rel 2.1003e-12; pass | 8.833333; abs 4.4587e-13; rel 5.0475e-14; pass | unsupported |
| gm_t | m | 0.45 | 0.45; abs 5.9219e-13; rel 1.3160e-12; pass | 0.45; abs 1.4211e-14; rel 3.1580e-14; pass | unsupported |
| gm_l | m | 8.033333 | 8.033333; abs 1.8552e-11; rel 2.3094e-12; pass | 8.033333; abs 4.4587e-13; rel 5.5502e-14; pass | unsupported |
| wetted_surface | m^2 | 56 | 56; abs 1.4779e-12; rel 2.6392e-14; pass | 56; abs 1.4495e-12; rel 2.5884e-14; pass | unsupported |
| gz | m | 0 | 0; abs 0; rel —; pass | -1.8504e-17; abs 1.8504e-17; rel —; pass | 1.4901e-18; abs 1.4901e-18; rel —; pass |
| longitudinal_arm | m | 0 | 0; abs 0; rel —; pass | 5.9212e-17; abs 5.9212e-17; rel —; pass | unsupported |
| equilibrium_draft | m | 1 | 1; abs 7.2191e-12; rel 7.2191e-12; pass | 1; abs 5.7510e-14; rel 5.7510e-14; pass | 1; abs 0; rel 0; pass |

#### B01_barge_gz_10

Constant-displacement barge righting arm at 10 degrees heel. Reference: Exact analytic geometry; bisection for constant displaced volume at fixed heel and trim.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 2.3669e-10; rel 7.8897e-12; pass | 30; abs 2.1778e-12; rel 7.2594e-14; pass | 30; abs 3.5527e-15; rel 1.1842e-16; pass |
| displacement | kg | 30750 | 30750; abs 2.4261e-07; rel 7.8897e-12; pass | 30750; abs 2.2337e-09; rel 7.2641e-14; pass | 30750; abs 3.6380e-12; rel 1.1831e-16; pass |
| lcb | m | -8.8818e-17 | 8.0264e-13; abs 8.0272e-13; rel 9037.875; pass | 2.7386e-16; abs 3.6267e-16; rel 4.083333; pass | 0; abs 8.8818e-17; rel 1; pass |
| tcb | m | -0.1322452 | -0.1322452; abs 1.0434e-12; rel 7.8902e-12; pass | -0.1322452; abs 9.6867e-15; rel 7.3248e-14; pass | -0.1322452; abs 5.5511e-17; rel 4.1976e-16; pass |
| vcb | m | 0.5116592 | 0.5116592; abs 3.8529e-12; rel 7.5302e-12; pass | 0.5116592; abs 3.5860e-14; rel 7.0086e-14; pass | 0.5116592; abs 1.1102e-16; rel 2.1698e-16; pass |
| waterplane_area | m^2 | 30.4628 | 30.4628; abs 3.5527e-15; rel 1.1662e-16; pass | 30.4628; abs 3.5527e-15; rel 1.1662e-16; pass | unsupported |
| lcf | m | 0 | 1.9752e-16; abs 1.9752e-16; rel —; pass | unsupported | unsupported |
| tcf | m | 0 | 4.3734e-17; abs 4.3734e-17; rel —; pass | unsupported | unsupported |
| i_t | m^4 | 23.55744 | 23.55744; abs 3.5527e-15; rel 1.5081e-16; pass | 23.55744; abs 0; rel 0; pass | unsupported |
| i_l | m^4 | 253.8567 | 253.8567; abs 0; rel 0; pass | 253.8567; abs 2.8422e-14; rel 1.1196e-16; pass | unsupported |
| bm_t | m | 0.7852481 | 0.7852481; abs 6.1955e-12; rel 7.8898e-12; pass | 0.7852481; abs 5.6954e-14; rel 7.2531e-14; pass | unsupported |
| bm_l | m | 8.461888 | 8.461888; abs 6.6761e-11; rel 7.8896e-12; pass | 8.461888; abs 6.1284e-13; rel 7.2424e-14; pass | unsupported |
| kb | m | 0.5116592 | 0.5116592; abs 3.8529e-12; rel 7.5302e-12; pass | 0.5116592; abs 3.5860e-14; rel 7.0086e-14; pass | 0.5116592; abs 1.1102e-16; rel 2.1698e-16; pass |
| km_t | m | 1.296907 | 1.296907; abs 2.3426e-12; rel 1.8063e-12; pass | 1.296907; abs 2.1316e-14; rel 1.6436e-14; pass | unsupported |
| km_l | m | 8.973548 | 8.973548; abs 6.2908e-11; rel 7.0104e-12; pass | 8.973548; abs 5.7732e-13; rel 6.4335e-14; pass | unsupported |
| gm_t | m | 0.4969073 | 0.4969073; abs 2.3426e-12; rel 4.7143e-12; pass | 0.4969073; abs 2.1316e-14; rel 4.2898e-14; pass | unsupported |
| gm_l | m | 8.173548 | 8.173548; abs 6.2908e-11; rel 7.6965e-12; pass | 8.173548; abs 5.7732e-13; rel 7.0632e-14; pass | unsupported |
| wetted_surface | m^2 | 56 | 56; abs 2.1637e-10; rel 3.8637e-12; pass | 56; abs 1.8616e-12; rel 3.3243e-14; pass | unsupported |
| gz | m | 0.08016628 | 0.08016628; abs 3.5855e-13; rel 4.4725e-12; pass | 0.08016628; abs 3.3307e-15; rel 4.1547e-14; pass | 0.08016628; abs 2.7756e-17; rel 3.4623e-16; pass |
| longitudinal_arm | m | -8.8818e-17 | 8.0264e-13; abs 8.0272e-13; rel 9037.875; pass | 2.7386e-16; abs 3.6267e-16; rel 4.083333; pass | unsupported |
| equilibrium_draft | m | 1 | 1; abs 9.2724e-12; rel 9.2724e-12; pass | 1; abs 7.2831e-14; rel 7.2831e-14; pass | 1; abs 1.1102e-16; rel 1.1102e-16; pass |

#### B01_barge_gz_20

Constant-displacement barge righting arm at 20 degrees heel. Reference: Exact analytic geometry; bisection for constant displaced volume at fixed heel and trim.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 3.3482e-10; rel 1.1161e-11; pass | 30; abs 2.6539e-12; rel 8.8463e-14; pass | 30; abs 3.5527e-15; rel 1.1842e-16; pass |
| displacement | kg | 30750 | 30750; abs 3.4319e-07; rel 1.1161e-11; pass | 30750; abs 2.7212e-09; rel 8.8495e-14; pass | 30750; abs 3.6380e-12; rel 1.1831e-16; pass |
| lcb | m | -4.1942e-17 | -4.4409e-16; abs 4.0215e-16; rel 9.588235; pass | 1.7023e-16; abs 2.1218e-16; rel 5.058824; pass | 0; abs 4.1942e-17; rel 1; pass |
| tcb | m | -0.2729777 | -0.2729777; abs 3.0468e-12; rel 1.1162e-11; pass | -0.2729777; abs 2.3925e-14; rel 8.7646e-14; pass | -0.2729777; abs 1.6653e-16; rel 6.1006e-16; pass |
| vcb | m | 0.5496779 | 0.5496779; abs 5.0260e-12; rel 9.1435e-12; pass | 0.5496779; abs 3.9302e-14; rel 7.1500e-14; pass | 0.5496779; abs 1.1102e-16; rel 2.0198e-16; pass |
| waterplane_area | m^2 | 31.92533 | 31.92533; abs 0; rel 0; pass | 31.92533; abs 0; rel 0; pass | unsupported |
| lcf | m | 0 | -2.2256e-16; abs 2.2256e-16; rel —; pass | unsupported | unsupported |
| tcf | m | 0 | -1.3910e-17; abs 1.3910e-17; rel —; pass | unsupported | unsupported |
| i_t | m^4 | 27.11597 | 27.11597; abs 0; rel 0; pass | 27.11597; abs 1.0658e-14; rel 3.9306e-16; pass | unsupported |
| i_l | m^4 | 266.0444 | 266.0444; abs 0; rel 0; pass | 266.0444; abs 0; rel 0; pass | unsupported |
| bm_t | m | 0.9038655 | 0.9038655; abs 1.0088e-11; rel 1.1161e-11; pass | 0.9038655; abs 7.9603e-14; rel 8.8070e-14; pass | unsupported |
| bm_l | m | 8.868148 | 8.868148; abs 9.8975e-11; rel 1.1161e-11; pass | 8.868148; abs 7.8515e-13; rel 8.8536e-14; pass | unsupported |
| kb | m | 0.5496779 | 0.5496779; abs 5.0260e-12; rel 9.1435e-12; pass | 0.5496779; abs 3.9302e-14; rel 7.1500e-14; pass | 0.5496779; abs 1.1102e-16; rel 2.0198e-16; pass |
| km_t | m | 1.453543 | 1.453543; abs 5.0617e-12; rel 3.4823e-12; pass | 1.453543; abs 4.0412e-14; rel 2.7802e-14; pass | unsupported |
| km_l | m | 9.417826 | 9.417826; abs 9.3948e-11; rel 9.9755e-12; pass | 9.417826; abs 7.4607e-13; rel 7.9219e-14; pass | unsupported |
| gm_t | m | 0.6535434 | 0.6535434; abs 5.0617e-12; rel 7.7451e-12; pass | 0.6535434; abs 4.0412e-14; rel 6.1835e-14; pass | unsupported |
| gm_l | m | 8.617826 | 8.617826; abs 9.3948e-11; rel 1.0902e-11; pass | 8.617826; abs 7.4607e-13; rel 8.6573e-14; pass | unsupported |
| wetted_surface | m^2 | 56 | 56; abs 2.9018e-10; rel 5.1818e-12; pass | 56; abs 2.2737e-12; rel 4.0602e-14; pass | unsupported |
| gz | m | 0.1708999 | 0.1708999; abs 1.1441e-12; rel 6.6946e-12; pass | 0.1708999; abs 9.0206e-15; rel 5.2783e-14; pass | 0.1708999; abs 1.9429e-16; rel 1.1369e-15; pass |
| longitudinal_arm | m | -4.1942e-17 | -4.4409e-16; abs 4.0215e-16; rel 9.588235; pass | 1.7023e-16; abs 2.1218e-16; rel 5.058824; pass | unsupported |
| equilibrium_draft | m | 1 | 1; abs 1.1161e-11; rel 1.1161e-11; pass | 1; abs 8.8374e-14; rel 8.8374e-14; pass | 1; abs 1.1102e-16; rel 1.1102e-16; pass |

#### B01_barge_gz_60

Constant-displacement barge righting arm at 60 degrees heel. Reference: Exact analytic geometry; bisection for constant displaced volume at fixed heel and trim.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 3.1250e-10; rel 1.0417e-11; pass | 30; abs 2.3448e-12; rel 7.8160e-14; pass | 30; abs 7.1054e-15; rel 2.3685e-16; pass |
| displacement | kg | 30750 | 30750; abs 3.2032e-07; rel 1.0417e-11; pass | 30750; abs 2.4047e-09; rel 7.8202e-14; pass | 30750; abs 7.2760e-12; rel 2.3662e-16; pass |
| lcb | m | 0 | -1.0264e-12; abs 1.0264e-12; rel —; pass | 2.2019e-16; abs 2.2019e-16; rel —; pass | 0; abs 0; rel —; pass |
| tcb | m | -0.712963 | -0.712963; abs 7.3284e-12; rel 1.0279e-11; pass | -0.712963; abs 5.5844e-14; rel 7.8327e-14; pass | -0.712963; abs 2.2204e-16; rel 3.1144e-16; pass |
| vcb | m | 0.8716999 | 0.8716999; abs 1.3367e-12; rel 1.5335e-12; pass | 0.8716999; abs 9.9920e-15; rel 1.1463e-14; pass | 0.8716999; abs 2.2204e-16; rel 2.5473e-16; pass |
| waterplane_area | m^2 | 23.09401 | 23.09401; abs 3.5527e-15; rel 1.5384e-16; pass | 23.09401; abs 0; rel 0; pass | unsupported |
| lcf | m | 1.5384e-16 | -2.3076e-16; abs 3.8459e-16; rel 2.5; pass | unsupported | unsupported |
| tcf | m | 1.1790e-13 | -1.5115e-11; abs 1.5233e-11; rel 129.2032; pass | unsupported | unsupported |
| i_t | m^4 | 10.264 | 10.264; abs 3.5527e-15; rel 3.4613e-16; pass | 10.264; abs 3.5527e-15; rel 3.4613e-16; pass | unsupported |
| i_l | m^4 | 192.4501 | 192.4501; abs 2.8422e-14; rel 1.4768e-16; pass | 192.4501; abs 2.8422e-14; rel 1.4768e-16; pass | unsupported |
| bm_t | m | 0.3421335 | 0.3421335; abs 3.5638e-12; rel 1.0416e-11; pass | 0.3421335; abs 2.6867e-14; rel 7.8529e-14; pass | unsupported |
| bm_l | m | 6.415003 | 6.415003; abs 6.6823e-11; rel 1.0417e-11; pass | 6.415003; abs 5.0004e-13; rel 7.7949e-14; pass | unsupported |
| kb | m | 0.8716999 | 0.8716999; abs 1.3367e-12; rel 1.5335e-12; pass | 0.8716999; abs 9.9920e-15; rel 1.1463e-14; pass | 0.8716999; abs 2.2204e-16; rel 2.5473e-16; pass |
| km_t | m | 1.213833 | 1.213833; abs 2.2271e-12; rel 1.8348e-12; pass | 1.213833; abs 1.6875e-14; rel 1.3903e-14; pass | unsupported |
| km_l | m | 7.286703 | 7.286703; abs 6.5486e-11; rel 8.9871e-12; pass | 7.286703; abs 4.9027e-13; rel 6.7283e-14; pass | unsupported |
| gm_t | m | 0.4138334 | 0.4138334; abs 2.2271e-12; rel 5.3817e-12; pass | 0.4138334; abs 1.6875e-14; rel 4.0778e-14; pass | unsupported |
| gm_l | m | 6.486703 | 6.486703; abs 6.5486e-11; rel 1.0095e-11; pass | 6.486703; abs 4.9027e-13; rel 7.5581e-14; pass | unsupported |
| wetted_surface | m^2 | 56 | 56; abs 3.7104e-10; rel 6.6257e-12; pass | 56; abs 2.8137e-12; rel 5.0246e-14; pass | unsupported |
| gz | m | 0.4185755 | 0.4185755; abs 2.5066e-12; rel 5.9883e-12; pass | 0.4185755; abs 1.9318e-14; rel 4.6151e-14; pass | 0.4185755; abs 2.2204e-16; rel 5.3048e-16; pass |
| longitudinal_arm | m | 0 | -1.0264e-12; abs 1.0264e-12; rel —; pass | 2.2019e-16; abs 2.2019e-16; rel —; pass | unsupported |
| equilibrium_draft | m | 1 | 1; abs 2.6384e-11; rel 2.6384e-11; pass | 1; abs 2.0339e-13; rel 2.0339e-13; pass | 1; abs 0; rel 0; pass |

#### B01_barge_gz_90

Constant-displacement barge righting arm at 90 degrees heel. Reference: Exact analytic geometry; bisection for constant displaced volume at fixed heel and trim.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 2.1657e-10; rel 7.2191e-12; pass | fail | 30; abs 3.5527e-15; rel 1.1842e-16; pass |
| displacement | kg | 30750 | 30750; abs 2.2199e-07; rel 7.2192e-12; pass | fail | 30750; abs 3.6380e-12; rel 1.1831e-16; pass |
| lcb | m | 5.9212e-17 | -6.9153e-18; abs 6.6127e-17; rel 1.116789; pass | fail | 0; abs 5.9212e-17; rel 1; pass |
| tcb | m | -0.75 | -0.75; abs 5.4142e-12; rel 7.2190e-12; pass | fail | -0.75; abs 1.1102e-16; rel 1.4803e-16; pass |
| vcb | m | 1 | 1; abs 0; rel 0; pass | fail | 1; abs 2.2204e-16; rel 2.2204e-16; pass |
| waterplane_area | m^2 | 20 | 20; abs 0; rel 0; pass | fail | unsupported |
| lcf | m | 0 | -2.9606e-17; abs 2.9606e-17; rel —; pass | fail | unsupported |
| tcf | m | 8.5117e-14 | 1.0914e-11; abs 1.0829e-11; rel 127.2218; pass | fail | unsupported |
| i_t | m^4 | 6.666667 | 6.666667; abs 0; rel 0; pass | fail | unsupported |
| i_l | m^4 | 166.6667 | 166.6667; abs 0; rel 0; pass | fail | unsupported |
| bm_t | m | 0.2222222 | 0.2222222; abs 1.6042e-12; rel 7.2191e-12; pass | fail | unsupported |
| bm_l | m | 5.555556 | 5.555556; abs 4.0106e-11; rel 7.2190e-12; pass | fail | unsupported |
| kb | m | 1 | 1; abs 0; rel 0; pass | fail | 1; abs 2.2204e-16; rel 2.2204e-16; pass |
| km_t | m | 1.222222 | 1.222222; abs 1.6043e-12; rel 1.3126e-12; pass | fail | unsupported |
| km_l | m | 6.555556 | 6.555556; abs 4.0106e-11; rel 6.1178e-12; pass | fail | unsupported |
| gm_t | m | 0.4222222 | 0.4222222; abs 1.6043e-12; rel 3.7996e-12; pass | fail | unsupported |
| gm_l | m | 5.755556 | 5.755556; abs 4.0106e-11; rel 6.9682e-12; pass | fail | unsupported |
| wetted_surface | m^2 | 56 | 56; abs 2.5989e-10; rel 4.6409e-12; pass | fail | unsupported |
| gz | m | 0.2 | 0.2; abs 0; rel 0; pass | fail | 0.2; abs 2.7756e-16; rel 1.3878e-15; pass |
| longitudinal_arm | m | 5.9212e-17 | -6.9153e-18; abs 6.6127e-17; rel 1.116789; pass | fail | unsupported |

#### B01_barge_gz_m10

Constant-displacement barge righting arm at -10 degrees heel. Reference: Exact analytic geometry; bisection for constant displaced volume at fixed heel and trim.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 2.3670e-10; rel 7.8899e-12; pass | 30; abs 2.1814e-12; rel 7.2712e-14; pass | 30; abs 7.1054e-15; rel 2.3685e-16; pass |
| displacement | kg | 30750 | 30750; abs 2.4261e-07; rel 7.8899e-12; pass | 30750; abs 2.2374e-09; rel 7.2760e-14; pass | 30750; abs 7.2760e-12; rel 2.3662e-16; pass |
| lcb | m | 0 | -8.0286e-13; abs 8.0286e-13; rel —; pass | -1.0732e-16; abs 1.0732e-16; rel —; pass | 0; abs 0; rel —; pass |
| tcb | m | 0.1322452 | 0.1322452; abs 1.0434e-12; rel 7.8896e-12; pass | 0.1322452; abs 9.7700e-15; rel 7.3878e-14; pass | 0.1322452; abs 1.1102e-16; rel 8.3952e-16; pass |
| vcb | m | 0.5116592 | 0.5116592; abs 3.8530e-12; rel 7.5305e-12; pass | 0.5116592; abs 3.5749e-14; rel 6.9869e-14; pass | 0.5116592; abs 1.1102e-16; rel 2.1698e-16; pass |
| waterplane_area | m^2 | 30.4628 | 30.4628; abs 3.5527e-15; rel 1.1662e-16; pass | 30.4628; abs 0; rel 0; pass | unsupported |
| lcf | m | 0 | -2.3844e-16; abs 2.3844e-16; rel —; pass | unsupported | unsupported |
| tcf | m | 0 | -2.1867e-17; abs 2.1867e-17; rel —; pass | unsupported | unsupported |
| i_t | m^4 | 23.55744 | 23.55744; abs 3.5527e-15; rel 1.5081e-16; pass | 23.55744; abs 0; rel 0; pass | unsupported |
| i_l | m^4 | 253.8567 | 253.8567; abs 2.8422e-14; rel 1.1196e-16; pass | 253.8567; abs 0; rel 0; pass | unsupported |
| bm_t | m | 0.7852481 | 0.7852481; abs 6.1956e-12; rel 7.8900e-12; pass | 0.7852481; abs 5.7065e-14; rel 7.2672e-14; pass | unsupported |
| bm_l | m | 8.461888 | 8.461888; abs 6.6764e-11; rel 7.8900e-12; pass | 8.461888; abs 6.1462e-13; rel 7.2634e-14; pass | unsupported |
| kb | m | 0.5116592 | 0.5116592; abs 3.8530e-12; rel 7.5305e-12; pass | 0.5116592; abs 3.5749e-14; rel 6.9869e-14; pass | 0.5116592; abs 1.1102e-16; rel 2.1698e-16; pass |
| km_t | m | 1.296907 | 1.296907; abs 2.3426e-12; rel 1.8063e-12; pass | 1.296907; abs 2.1316e-14; rel 1.6436e-14; pass | unsupported |
| km_l | m | 8.973548 | 8.973548; abs 6.2911e-11; rel 7.0108e-12; pass | 8.973548; abs 5.7909e-13; rel 6.4533e-14; pass | unsupported |
| gm_t | m | 0.4969073 | 0.4969073; abs 2.3426e-12; rel 4.7143e-12; pass | 0.4969073; abs 2.1316e-14; rel 4.2898e-14; pass | unsupported |
| gm_l | m | 8.173548 | 8.173548; abs 6.2911e-11; rel 7.6970e-12; pass | 8.173548; abs 5.7909e-13; rel 7.0850e-14; pass | unsupported |
| wetted_surface | m^2 | 56 | 56; abs 2.1637e-10; rel 3.8637e-12; pass | 56; abs 1.8758e-12; rel 3.3497e-14; pass | unsupported |
| gz | m | -0.08016628 | -0.08016628; abs 3.5844e-13; rel 4.4712e-12; pass | -0.08016628; abs 3.4139e-15; rel 4.2586e-14; pass | -0.08016628; abs 1.3878e-16; rel 1.7311e-15; pass |
| longitudinal_arm | m | 0 | -8.0286e-13; abs 8.0286e-13; rel —; pass | -1.0732e-16; abs 1.0732e-16; rel —; pass | unsupported |
| equilibrium_draft | m | 1 | 1; abs 9.2724e-12; rel 9.2724e-12; pass | 1; abs 7.2831e-14; rel 7.2831e-14; pass | 1; abs 1.1102e-16; rel 1.1102e-16; pass |

#### B01_barge_gz_m20

Constant-displacement barge righting arm at -20 degrees heel. Reference: Exact analytic geometry; bisection for constant displaced volume at fixed heel and trim.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 3.3482e-10; rel 1.1161e-11; pass | 30; abs 2.6468e-12; rel 8.8226e-14; pass | 30; abs 7.1054e-15; rel 2.3685e-16; pass |
| displacement | kg | 30750 | 30750; abs 3.4319e-07; rel 1.1161e-11; pass | 30750; abs 2.7139e-09; rel 8.8258e-14; pass | 30750; abs 7.2760e-12; rel 2.3662e-16; pass |
| lcb | m | 5.9212e-17 | -1.1102e-16; abs 1.7023e-16; rel 2.875; pass | -1.1102e-16; abs 1.7023e-16; rel 2.875; pass | 0; abs 5.9212e-17; rel 1; pass |
| tcb | m | 0.2729777 | 0.2729777; abs 3.0468e-12; rel 1.1162e-11; pass | 0.2729777; abs 2.3925e-14; rel 8.7646e-14; pass | 0.2729777; abs 0; rel 0; pass |
| vcb | m | 0.5496779 | 0.5496779; abs 5.0259e-12; rel 9.1433e-12; pass | 0.5496779; abs 3.9413e-14; rel 7.1702e-14; pass | 0.5496779; abs 1.1102e-16; rel 2.0198e-16; pass |
| waterplane_area | m^2 | 31.92533 | 31.92533; abs 0; rel 0; pass | 31.92533; abs 3.5527e-15; rel 1.1128e-16; pass | unsupported |
| lcf | m | 0 | -3.3385e-16; abs 3.3385e-16; rel —; pass | unsupported | unsupported |
| tcf | m | 0 | 5.2163e-17; abs 5.2163e-17; rel —; pass | unsupported | unsupported |
| i_t | m^4 | 27.11597 | 27.11597; abs 3.5527e-15; rel 1.3102e-16; pass | 27.11597; abs 3.5527e-15; rel 1.3102e-16; pass | unsupported |
| i_l | m^4 | 266.0444 | 266.0444; abs 5.6843e-14; rel 2.1366e-16; pass | 266.0444; abs 0; rel 0; pass | unsupported |
| bm_t | m | 0.9038655 | 0.9038655; abs 1.0088e-11; rel 1.1161e-11; pass | 0.9038655; abs 7.9603e-14; rel 8.8070e-14; pass | unsupported |
| bm_l | m | 8.868148 | 8.868148; abs 9.8973e-11; rel 1.1161e-11; pass | 8.868148; abs 7.8160e-13; rel 8.8135e-14; pass | unsupported |
| kb | m | 0.5496779 | 0.5496779; abs 5.0259e-12; rel 9.1433e-12; pass | 0.5496779; abs 3.9413e-14; rel 7.1702e-14; pass | 0.5496779; abs 1.1102e-16; rel 2.0198e-16; pass |
| km_t | m | 1.453543 | 1.453543; abs 5.0620e-12; rel 3.4825e-12; pass | 1.453543; abs 4.0190e-14; rel 2.7650e-14; pass | unsupported |
| km_l | m | 9.417826 | 9.417826; abs 9.3948e-11; rel 9.9755e-12; pass | 9.417826; abs 7.4252e-13; rel 7.8842e-14; pass | unsupported |
| gm_t | m | 0.6535434 | 0.6535434; abs 5.0620e-12; rel 7.7454e-12; pass | 0.6535434; abs 4.0190e-14; rel 6.1496e-14; pass | unsupported |
| gm_l | m | 8.617826 | 8.617826; abs 9.3948e-11; rel 1.0902e-11; pass | 8.617826; abs 7.4252e-13; rel 8.6161e-14; pass | unsupported |
| wetted_surface | m^2 | 56 | 56; abs 2.9018e-10; rel 5.1818e-12; pass | 56; abs 2.2879e-12; rel 4.0856e-14; pass | unsupported |
| gz | m | -0.1708999 | -0.1708999; abs 1.1442e-12; rel 6.6950e-12; pass | -0.1708999; abs 8.9651e-15; rel 5.2458e-14; pass | -0.1708999; abs 8.3267e-17; rel 4.8723e-16; pass |
| longitudinal_arm | m | 5.9212e-17 | -1.1102e-16; abs 1.7023e-16; rel 2.875; pass | -1.1102e-16; abs 1.7023e-16; rel 2.875; pass | unsupported |
| equilibrium_draft | m | 1 | 1; abs 1.1161e-11; rel 1.1161e-11; pass | 1; abs 8.8374e-14; rel 8.8374e-14; pass | 1; abs 1.1102e-16; rel 1.1102e-16; pass |

#### B01_barge_gz_m60

Constant-displacement barge righting arm at -60 degrees heel. Reference: Exact analytic geometry; bisection for constant displaced volume at fixed heel and trim.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 3.0778e-10; rel 1.0259e-11; pass | 30; abs 2.3768e-12; rel 7.9226e-14; pass | 30; abs 1.0658e-14; rel 3.5527e-16; pass |
| displacement | kg | 30750 | 30750; abs 3.1547e-07; rel 1.0259e-11; pass | 30750; abs 2.4374e-09; rel 7.9267e-14; pass | 30750; abs 1.0914e-11; rel 3.5492e-16; pass |
| lcb | m | -5.9212e-17 | 1.0262e-12; abs 1.0262e-12; rel 17331.62; pass | -3.9228e-16; abs 3.3307e-16; rel 5.625; pass | 0; abs 5.9212e-17; rel 1; pass |
| tcb | m | 0.712963 | 0.712963; abs 7.2160e-12; rel 1.0121e-11; pass | 0.712963; abs 5.6399e-14; rel 7.9106e-14; pass | 0.712963; abs 1.1102e-16; rel 1.5572e-16; pass |
| vcb | m | 0.8716999 | 0.8716999; abs 1.3164e-12; rel 1.5101e-12; pass | 0.8716999; abs 1.0214e-14; rel 1.1717e-14; pass | 0.8716999; abs 4.4409e-16; rel 5.0945e-16; pass |
| waterplane_area | m^2 | 23.09401 | 23.09401; abs 3.5527e-15; rel 1.5384e-16; pass | 23.09401; abs 0; rel 0; pass | unsupported |
| lcf | m | -1.5384e-16 | 2.6921e-16; abs 4.2305e-16; rel 2.75; pass | unsupported | unsupported |
| tcf | m | 1.1820e-13 | 1.5115e-11; abs 1.4997e-11; rel 126.8694; pass | unsupported | unsupported |
| i_t | m^4 | 10.264 | 10.264; abs 7.1054e-15; rel 6.9227e-16; pass | 10.264; abs 3.5527e-15; rel 3.4613e-16; pass | unsupported |
| i_l | m^4 | 192.4501 | 192.4501; abs 2.8422e-14; rel 1.4768e-16; pass | 192.4501; abs 2.8422e-14; rel 1.4768e-16; pass | unsupported |
| bm_t | m | 0.3421335 | 0.3421335; abs 3.5099e-12; rel 1.0259e-11; pass | 0.3421335; abs 2.6978e-14; rel 7.8853e-14; pass | unsupported |
| bm_l | m | 6.415003 | 6.415003; abs 6.5813e-11; rel 1.0259e-11; pass | 6.415003; abs 5.0715e-13; rel 7.9057e-14; pass | unsupported |
| kb | m | 0.8716999 | 0.8716999; abs 1.3164e-12; rel 1.5101e-12; pass | 0.8716999; abs 1.0214e-14; rel 1.1717e-14; pass | 0.8716999; abs 4.4409e-16; rel 5.0945e-16; pass |
| km_t | m | 1.213833 | 1.213833; abs 2.1934e-12; rel 1.8070e-12; pass | 1.213833; abs 1.6875e-14; rel 1.3903e-14; pass | unsupported |
| km_l | m | 7.286703 | 7.286703; abs 6.4497e-11; rel 8.8513e-12; pass | 7.286703; abs 4.9649e-13; rel 6.8137e-14; pass | unsupported |
| gm_t | m | 0.4138334 | 0.4138334; abs 2.1934e-12; rel 5.3001e-12; pass | 0.4138334; abs 1.6875e-14; rel 4.0778e-14; pass | unsupported |
| gm_l | m | 6.486703 | 6.486703; abs 6.4497e-11; rel 9.9429e-12; pass | 6.486703; abs 4.9649e-13; rel 7.6540e-14; pass | unsupported |
| wetted_surface | m^2 | 56 | 56; abs 3.6538e-10; rel 6.5247e-12; pass | 56; abs 2.8635e-12; rel 5.1134e-14; pass | unsupported |
| gz | m | -0.4185755 | -0.4185755; abs 2.4680e-12; rel 5.8961e-12; pass | -0.4185755; abs 1.9373e-14; rel 4.6284e-14; pass | -0.4185755; abs 3.3307e-16; rel 7.9572e-16; pass |
| longitudinal_arm | m | -5.9212e-17 | 1.0262e-12; abs 1.0262e-12; rel 17331.62; pass | -3.9228e-16; abs 3.3307e-16; rel 5.625; pass | unsupported |
| equilibrium_draft | m | 1 | 1; abs 2.5975e-11; rel 2.5975e-11; pass | 1; abs 2.0561e-13; rel 2.0561e-13; pass | 1; abs 1.1102e-16; rel 1.1102e-16; pass |

#### B01_barge_gz_offset

Constant-displacement righting arm with transverse offset loading. Reference: Exact analytic geometry; bisection for constant displaced volume at fixed heel and trim.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 2.3669e-10; rel 7.8897e-12; pass | 30; abs 2.1778e-12; rel 7.2594e-14; pass | 30; abs 3.5527e-15; rel 1.1842e-16; pass |
| displacement | kg | 30750 | 30750; abs 2.4261e-07; rel 7.8897e-12; pass | 30750; abs 2.2337e-09; rel 7.2641e-14; pass | 30750; abs 3.6380e-12; rel 1.1831e-16; pass |
| lcb | m | -8.8818e-17 | 8.0264e-13; abs 8.0272e-13; rel 9037.875; pass | 2.7386e-16; abs 3.6267e-16; rel 4.083333; pass | 0; abs 8.8818e-17; rel 1; pass |
| tcb | m | -0.1322452 | -0.1322452; abs 1.0434e-12; rel 7.8902e-12; pass | -0.1322452; abs 9.6867e-15; rel 7.3248e-14; pass | -0.1322452; abs 5.5511e-17; rel 4.1976e-16; pass |
| vcb | m | 0.5116592 | 0.5116592; abs 3.8529e-12; rel 7.5302e-12; pass | 0.5116592; abs 3.5860e-14; rel 7.0086e-14; pass | 0.5116592; abs 1.1102e-16; rel 2.1698e-16; pass |
| waterplane_area | m^2 | 30.4628 | 30.4628; abs 3.5527e-15; rel 1.1662e-16; pass | 30.4628; abs 3.5527e-15; rel 1.1662e-16; pass | unsupported |
| lcf | m | 0 | 1.9752e-16; abs 1.9752e-16; rel —; pass | unsupported | unsupported |
| tcf | m | 0 | 4.3734e-17; abs 4.3734e-17; rel —; pass | unsupported | unsupported |
| i_t | m^4 | 23.55744 | 23.55744; abs 3.5527e-15; rel 1.5081e-16; pass | 23.55744; abs 0; rel 0; pass | unsupported |
| i_l | m^4 | 253.8567 | 253.8567; abs 0; rel 0; pass | 253.8567; abs 2.8422e-14; rel 1.1196e-16; pass | unsupported |
| bm_t | m | 0.7852481 | 0.7852481; abs 6.1955e-12; rel 7.8898e-12; pass | 0.7852481; abs 5.6954e-14; rel 7.2531e-14; pass | unsupported |
| bm_l | m | 8.461888 | 8.461888; abs 6.6761e-11; rel 7.8896e-12; pass | 8.461888; abs 6.1284e-13; rel 7.2424e-14; pass | unsupported |
| kb | m | 0.5116592 | 0.5116592; abs 3.8529e-12; rel 7.5302e-12; pass | 0.5116592; abs 3.5860e-14; rel 7.0086e-14; pass | 0.5116592; abs 1.1102e-16; rel 2.1698e-16; pass |
| km_t | m | 1.296907 | 1.296907; abs 2.3426e-12; rel 1.8063e-12; pass | 1.296907; abs 2.1316e-14; rel 1.6436e-14; pass | unsupported |
| km_l | m | 8.973548 | 8.973548; abs 6.2908e-11; rel 7.0104e-12; pass | 8.973548; abs 5.7732e-13; rel 6.4335e-14; pass | unsupported |
| gm_t | m | 0.4969073 | 0.4969073; abs 2.3426e-12; rel 4.7143e-12; pass | 0.4969073; abs 2.1316e-14; rel 4.2898e-14; pass | unsupported |
| gm_l | m | 8.173548 | 8.173548; abs 6.2908e-11; rel 7.6965e-12; pass | 8.173548; abs 5.7732e-13; rel 7.0632e-14; pass | unsupported |
| wetted_surface | m^2 | 56 | 56; abs 2.1637e-10; rel 3.8637e-12; pass | 56; abs 1.8616e-12; rel 3.3243e-14; pass | unsupported |
| gz | m | -0.1167953 | -0.1167953; abs 3.5853e-13; rel 3.0698e-12; pass | -0.1167953; abs 3.3168e-15; rel 2.8398e-14; pass | -0.1167953; abs 5.5511e-17; rel 4.7529e-16; pass |
| longitudinal_arm | m | -8.8818e-17 | 8.0264e-13; abs 8.0272e-13; rel 9037.875; pass | 2.7386e-16; abs 3.6267e-16; rel 4.083333; pass | unsupported |
| equilibrium_draft | m | 1 | 1; abs 9.2724e-12; rel 9.2724e-12; pass | 1; abs 7.2831e-14; rel 7.2831e-14; pass | 1; abs 1.1102e-16; rel 1.1102e-16; pass |

#### B01_barge_gz_trim

Constant-displacement righting arm at fixed nonzero trim. Reference: Exact analytic geometry; bisection for constant displaced volume at fixed heel and trim.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **unsupported (unsupported)**; FreeCAD Ship faceted: **unsupported (unsupported)**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 3.4277e-10; rel 1.1426e-11; pass | 30; abs 2.6716e-12; rel 8.9055e-14; pass | unsupported |
| displacement | kg | 30750 | 30750; abs 3.5134e-07; rel 1.1426e-11; pass | 30750; abs 2.7394e-09; rel 8.9086e-14; pass | unsupported |
| lcb | m | 0.301272 | 0.301272; abs 3.4422e-12; rel 1.1426e-11; pass | 0.301272; abs 2.6812e-14; rel 8.8996e-14; pass | unsupported |
| tcb | m | -0.2009619 | -0.2009619; abs 2.2961e-12; rel 1.1425e-11; pass | -0.2009619; abs 1.7875e-14; rel 8.8945e-14; pass | unsupported |
| vcb | m | 0.5323697 | 0.5323697; abs 5.3431e-12; rel 1.0036e-11; pass | 0.5323697; abs 4.1522e-14; rel 7.7995e-14; pass | unsupported |
| waterplane_area | m^2 | 31.07722 | 31.07722; abs 7.1054e-15; rel 2.2864e-16; pass | 31.07722; abs 1.0658e-14; rel 3.4296e-16; pass | unsupported |
| lcf | m | -1.1432e-16 | 1.7148e-16; abs 2.8580e-16; rel 2.5; pass | unsupported | unsupported |
| tcf | m | 0 | -1.4290e-16; abs 1.4290e-16; rel —; pass | unsupported | unsupported |
| i_t | m^4 | 25.00402 | 25.00402; abs 3.5527e-15; rel 1.4209e-16; pass | 25.00402; abs 3.5527e-15; rel 1.4209e-16; pass | unsupported |
| i_l | m^4 | 259.2926 | 259.2926; abs 0; rel 0; pass | 259.2926; abs 5.6843e-14; rel 2.1922e-16; pass | unsupported |
| bm_t | m | 0.8334673 | 0.8334673; abs 9.5228e-12; rel 1.1426e-11; pass | 0.8334673; abs 7.4385e-14; rel 8.9248e-14; pass | unsupported |
| bm_l | m | 8.643087 | 8.643087; abs 9.8753e-11; rel 1.1426e-11; pass | 8.643087; abs 7.6916e-13; rel 8.8992e-14; pass | unsupported |
| kb | m | 0.5323697 | 0.5323697; abs 5.3431e-12; rel 1.0036e-11; pass | 0.5323697; abs 4.1522e-14; rel 7.7995e-14; pass | unsupported |
| km_t | m | 1.365837 | 1.365837; abs 4.1798e-12; rel 3.0602e-12; pass | 1.365837; abs 3.2863e-14; rel 2.4060e-14; pass | unsupported |
| km_l | m | 9.175457 | 9.175457; abs 9.3410e-11; rel 1.0180e-11; pass | 9.175457; abs 7.2653e-13; rel 7.9182e-14; pass | unsupported |
| gm_t | m | 0.565837 | 0.565837; abs 4.1798e-12; rel 7.3869e-12; pass | 0.565837; abs 3.2863e-14; rel 5.8078e-14; pass | unsupported |
| gm_l | m | 8.375457 | 8.375457; abs 9.3410e-11; rel 1.1153e-11; pass | 8.375457; abs 7.2653e-13; rel 8.6745e-14; pass | unsupported |
| wetted_surface | m^2 | 56 | 56; abs 2.9707e-10; rel 5.3048e-12; pass | 56; abs 2.3306e-12; rel 4.1618e-14; pass | unsupported |
| gz | m | 0.1248465 | 0.1248465; abs 8.3497e-13; rel 6.6880e-12; pass | 0.1248465; abs 6.5226e-15; rel 5.2245e-14; pass | unsupported |
| longitudinal_arm | m | 0.2902514 | 0.2902514; abs 3.2394e-12; rel 1.1161e-11; pass | 0.2902514; abs 2.5202e-14; rel 8.6828e-14; pass | unsupported |
| equilibrium_draft | m | 1 | 1; abs 1.1426e-11; rel 1.1426e-11; pass | 1; abs 8.9040e-14; rel 8.9040e-14; pass | unsupported |

#### B01_barge_heel_neg

Fixed waterplane, negative heel. Reference: Exact clipping of the analytic convex polyhedron by the waterplane; no mesh discretization.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **fail**; FreeCAD Ship faceted: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| displacement | kg | 30750 | 30750; abs 0; rel 0; pass | fail | 30750; abs 0; rel 0; pass |
| lcb | m | -1.1842e-16 | 7.2164e-16; abs 8.4007e-16; rel 7.09375; pass | fail | 0; abs 1.1842e-16; rel 1; pass |
| tcb | m | 0.1322452 | 0.1322452; abs 2.7756e-17; rel 2.0988e-16; pass | fail | 0.1322452; abs 1.9429e-16; rel 1.4692e-15; pass |
| vcb | m | 0.5116592 | 0.5116592; abs 0; rel 0; pass | fail | 0.5116592; abs 0; rel 0; pass |
| waterplane_area | m^2 | 30.4628 | 30.4628; abs 3.5527e-15; rel 1.1662e-16; pass | fail | 30.4628; abs 7.1054e-15; rel 2.3325e-16; pass |
| lcf | m | 0 | 2.3325e-16; abs 2.3325e-16; rel —; pass | fail | -1.7764e-17; abs 1.7764e-17; rel —; pass |
| tcf | m | 0 | 0; abs 0; rel —; pass | fail | 2.7168e-16; abs 2.7168e-16; rel —; pass |
| i_t | m^4 | 23.55744 | 23.55744; abs 3.5527e-15; rel 1.5081e-16; pass | fail | 18.91739; abs 4.640057; rel 0.1969678; fail |
| i_l | m^4 | 253.8567 | 253.8567; abs 2.8422e-14; rel 1.1196e-16; pass | fail | 253.8567; abs 5.6843e-14; rel 2.2392e-16; pass |
| bm_t | m | 0.7852481 | 0.7852481; abs 1.1102e-16; rel 1.4139e-16; pass | fail | 0.6305795; abs 0.1546686; rel 0.1969678; fail |
| bm_l | m | 8.461888 | 8.461888; abs 1.7764e-15; rel 2.0992e-16; pass | fail | 8.461888; abs 1.7764e-15; rel 2.0992e-16; pass |
| kb | m | 0.5116592 | 0.5116592; abs 0; rel 0; pass | fail | 0.5116592; abs 0; rel 0; pass |
| km_t | m | 1.296907 | 1.296907; abs 0; rel 0; pass | fail | 1.142239; abs 0.1546686; rel 0.1192595; fail |
| km_l | m | 8.973548 | 8.973548; abs 1.7764e-15; rel 1.9795e-16; pass | fail | 8.973548; abs 1.7764e-15; rel 1.9795e-16; pass |
| gm_t | m | 0.4969073 | 0.4969073; abs 0; rel 0; pass | fail | 0.3422387; abs 0.1546686; rel 0.3112624; fail |
| gm_l | m | 8.173548 | 8.173548; abs 1.7764e-15; rel 2.1733e-16; pass | fail | 8.173548; abs 1.7764e-15; rel 2.1733e-16; pass |
| wetted_surface | m^2 | 56 | 56; abs 0; rel 0; pass | fail | 56; abs 0; rel 0; pass |
| gz | m | -0.08016628 | -0.08016628; abs 2.7756e-17; rel 3.4623e-16; pass | fail | -0.08016628; abs 1.9429e-16; rel 2.4236e-15; pass |
| longitudinal_arm | m | -1.1842e-16 | 7.2164e-16; abs 8.4007e-16; rel 7.09375; pass | fail | 0; abs 1.1842e-16; rel 1; pass |

#### B01_barge_heel_pos

Fixed waterplane, positive heel. Reference: Exact clipping of the analytic convex polyhedron by the waterplane; no mesh discretization.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **fail**; FreeCAD Ship faceted: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| displacement | kg | 30750 | 30750; abs 0; rel 0; pass | fail | 30750; abs 0; rel 0; pass |
| lcb | m | 6.2296e-17 | -5.5511e-16; abs 6.1741e-16; rel 9.910891; pass | fail | 0; abs 6.2296e-17; rel 1; pass |
| tcb | m | -0.1322452 | -0.1322452; abs 8.3267e-17; rel 6.2964e-16; pass | fail | -0.1322452; abs 8.3267e-17; rel 6.2964e-16; pass |
| vcb | m | 0.5116592 | 0.5116592; abs 0; rel 0; pass | fail | 0.5116592; abs 1.1102e-16; rel 2.1698e-16; pass |
| waterplane_area | m^2 | 30.4628 | 30.4628; abs 3.5527e-15; rel 1.1662e-16; pass | fail | 30.4628; abs 7.1054e-15; rel 2.3325e-16; pass |
| lcf | m | 0 | -2.3325e-16; abs 2.3325e-16; rel —; pass | fail | -1.7764e-17; abs 1.7764e-17; rel —; pass |
| tcf | m | 0 | 4.3734e-17; abs 4.3734e-17; rel —; pass | fail | 3.5360e-16; abs 3.5360e-16; rel —; pass |
| i_t | m^4 | 23.55744 | 23.55744; abs 3.5527e-15; rel 1.5081e-16; pass | fail | 18.91739; abs 4.640057; rel 0.1969678; fail |
| i_l | m^4 | 253.8567 | 253.8567; abs 0; rel 0; pass | fail | 253.8567; abs 5.6843e-14; rel 2.2392e-16; pass |
| bm_t | m | 0.7852481 | 0.7852481; abs 1.1102e-16; rel 1.4139e-16; pass | fail | 0.6305795; abs 0.1546686; rel 0.1969678; fail |
| bm_l | m | 8.461888 | 8.461888; abs 0; rel 0; pass | fail | 8.461888; abs 1.7764e-15; rel 2.0992e-16; pass |
| kb | m | 0.5116592 | 0.5116592; abs 0; rel 0; pass | fail | 0.5116592; abs 1.1102e-16; rel 2.1698e-16; pass |
| km_t | m | 1.296907 | 1.296907; abs 2.2204e-16; rel 1.7121e-16; pass | fail | 1.142239; abs 0.1546686; rel 0.1192595; fail |
| km_l | m | 8.973548 | 8.973548; abs 0; rel 0; pass | fail | 8.973548; abs 1.7764e-15; rel 1.9795e-16; pass |
| gm_t | m | 0.4969073 | 0.4969073; abs 2.2204e-16; rel 4.4685e-16; pass | fail | 0.3422387; abs 0.1546686; rel 0.3112624; fail |
| gm_l | m | 8.173548 | 8.173548; abs 0; rel 0; pass | fail | 8.173548; abs 1.7764e-15; rel 2.1733e-16; pass |
| wetted_surface | m^2 | 56 | 56; abs 0; rel 0; pass | fail | 56; abs 0; rel 0; pass |
| gz | m | 0.08016628 | 0.08016628; abs 8.3267e-17; rel 1.0387e-15; pass | fail | 0.08016628; abs 9.7145e-17; rel 1.2118e-15; pass |
| longitudinal_arm | m | 6.2296e-17 | -5.5511e-16; abs 6.1741e-16; rel 9.910891; pass | fail | 0; abs 6.2296e-17; rel 1; pass |

#### B01_barge_large_heel

Large heel exposing the bilge and immersing the deck edge. Reference: Exact clipping of the analytic convex polyhedron by the waterplane; no mesh discretization.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **fail**; FreeCAD Ship faceted: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| displacement | kg | 30750 | 30750; abs 0; rel 0; pass | fail | 30750; abs 0; rel 0; pass |
| lcb | m | 3.7007e-17 | 1.6653e-16; abs 1.2953e-16; rel 3.5; pass | fail | 0; abs 3.7007e-17; rel 1; pass |
| tcb | m | -0.5921915 | -0.5921915; abs 1.1102e-16; rel 1.8748e-16; pass | fail | -0.5921915; abs 1.1102e-16; rel 1.8748e-16; pass |
| vcb | m | 0.7351659 | 0.7351659; abs 1.1102e-16; rel 1.5102e-16; pass | fail | 0.7351659; abs 2.2204e-16; rel 3.0203e-16; pass |
| waterplane_area | m^2 | 31.11448 | 31.11448; abs 0; rel 0; pass | fail | 31.11448; abs 3.5527e-15; rel 1.1418e-16; pass |
| lcf | m | 0 | -1.1418e-16; abs 1.1418e-16; rel —; pass | fail | -1.7764e-17; abs 1.7764e-17; rel —; pass |
| tcf | m | 0 | 0; abs 0; rel —; pass | fail | 4.1342e-16; abs 4.1342e-16; rel —; pass |
| i_t | m^4 | 25.10188 | 25.10188; abs 7.1054e-15; rel 2.8306e-16; pass | fail | 14.50786; abs 10.59402; rel 0.4220408; fail |
| i_l | m^4 | 259.2873 | 259.2873; abs 0; rel 0; pass | fail | 259.2873; abs 1.1369e-13; rel 4.3846e-16; pass |
| bm_t | m | 0.8367293 | 0.8367293; abs 2.2204e-16; rel 2.6537e-16; pass | fail | 0.4835954; abs 0.3531339; rel 0.4220408; fail |
| bm_l | m | 8.64291 | 8.64291; abs 0; rel 0; pass | fail | 8.64291; abs 3.5527e-15; rel 4.1106e-16; pass |
| kb | m | 0.7351659 | 0.7351659; abs 1.1102e-16; rel 1.5102e-16; pass | fail | 0.7351659; abs 2.2204e-16; rel 3.0203e-16; pass |
| km_t | m | 1.571895 | 1.571895; abs 2.2204e-16; rel 1.4126e-16; pass | fail | 1.218761; abs 0.3531339; rel 0.2246549; fail |
| km_l | m | 9.378076 | 9.378076; abs 0; rel 0; pass | fail | 9.378076; abs 3.5527e-15; rel 3.7883e-16; pass |
| gm_t | m | 0.7718952 | 0.7718952; abs 2.2204e-16; rel 2.8766e-16; pass | fail | 0.4187613; abs 0.3531339; rel 0.4574894; fail |
| gm_l | m | 8.578076 | 8.578076; abs 0; rel 0; pass | fail | 8.578076; abs 3.5527e-15; rel 4.1416e-16; pass |
| wetted_surface | m^2 | 56 | 56; abs 0; rel 0; pass | fail | 56; abs 0; rel 0; pass |
| gz | m | 0.4119704 | 0.4119704; abs 1.1102e-16; rel 2.6949e-16; pass | fail | 0.4119704; abs 1.6653e-16; rel 4.0424e-16; pass |
| longitudinal_arm | m | 3.7007e-17 | 1.6653e-16; abs 1.2953e-16; rel 3.5; pass | fail | 0; abs 3.7007e-17; rel 1; pass |

#### B01_barge_nominal

Nominal B01 barge from the Phase 0 brief. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| displacement | kg | 30750 | 30750; abs 0; rel 0; pass | fail | 30750; abs 0; rel 0; pass |
| lcb | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |
| tcb | m | 0 | 0; abs 0; rel —; pass | fail | -7.4506e-19; abs 7.4506e-19; rel —; pass |
| vcb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| waterplane_area | m^2 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| lcf | m | 0 | 0; abs 0; rel —; pass | fail | -1.7764e-17; abs 1.7764e-17; rel —; pass |
| tcf | m | 0 | 0; abs 0; rel —; pass | fail | -3.4925e-17; abs 3.4925e-17; rel —; pass |
| i_t | m^4 | 22.5 | 22.5; abs 0; rel 0; pass | fail | 22.5; abs 0; rel 0; pass |
| i_l | m^4 | 250 | 250; abs 0; rel 0; pass | fail | 250; abs 2.8422e-14; rel 1.1369e-16; pass |
| bm_t | m | 0.75 | 0.75; abs 0; rel 0; pass | fail | 0.75; abs 0; rel 0; pass |
| bm_l | m | 8.333333 | 8.333333; abs 0; rel 0; pass | fail | 8.333333; abs 0; rel 0; pass |
| kb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| km_t | m | 1.25 | 1.25; abs 0; rel 0; pass | fail | 1.25; abs 0; rel 0; pass |
| km_l | m | 8.833333 | 8.833333; abs 0; rel 0; pass | fail | 8.833333; abs 0; rel 0; pass |
| gm_t | m | 0.45 | 0.45; abs 0; rel 0; pass | fail | 0.45; abs 0; rel 0; pass |
| gm_l | m | 8.033333 | 8.033333; abs 0; rel 0; pass | fail | 8.033333; abs 0; rel 0; pass |
| wetted_surface | m^2 | 56 | 56; abs 0; rel 0; pass | fail | 56; abs 0; rel 0; pass |
| gz | m | 0 | 0; abs 0; rel —; pass | fail | 7.4506e-19; abs 7.4506e-19; rel —; pass |
| longitudinal_arm | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |

#### B01_barge_shallow_fresh

Shallow draft in fresh water. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 12 | 12; abs 3.5527e-15; rel 2.9606e-16; pass | 12; abs 7.1054e-15; rel 5.9212e-16; pass | 12; abs 0; rel 0; pass |
| displacement | kg | 12000 | 12000; abs 3.6380e-12; rel 3.0316e-16; pass | 12000; abs 7.2760e-12; rel 6.0633e-16; pass | 12000; abs 0; rel 0; pass |
| lcb | m | 0 | -7.4015e-17; abs 7.4015e-17; rel —; pass | 2.7756e-17; abs 2.7756e-17; rel —; pass | 0; abs 0; rel —; pass |
| tcb | m | 0 | -5.8981e-17; abs 5.8981e-17; rel —; pass | -5.5511e-17; abs 5.5511e-17; rel —; pass | -5.5879e-18; abs 5.5879e-18; rel —; pass |
| vcb | m | 0.2 | 0.2; abs 2.7756e-17; rel 1.3878e-16; pass | 0.2; abs 5.5511e-17; rel 2.7756e-16; pass | 0.2; abs 0; rel 0; pass |
| waterplane_area | m^2 | 30 | 30; abs 0; rel 0; pass | 30; abs 0; rel 0; pass | 30; abs 0; rel 0; pass |
| lcf | m | 0 | -2.9606e-17; abs 2.9606e-17; rel —; pass | 0; abs 0; rel —; pass | -1.7764e-17; abs 1.7764e-17; rel —; pass |
| tcf | m | 0 | -9.2519e-18; abs 9.2519e-18; rel —; pass | unsupported | -3.4925e-17; abs 3.4925e-17; rel —; pass |
| i_t | m^4 | 22.5 | 22.5; abs 0; rel 0; pass | 22.5; abs 0; rel 0; pass | 22.5; abs 0; rel 0; pass |
| i_l | m^4 | 250 | 250; abs 0; rel 0; pass | 250; abs 0; rel 0; pass | 250; abs 2.8422e-14; rel 1.1369e-16; pass |
| bm_t | m | 1.875 | 1.875; abs 4.4409e-16; rel 2.3685e-16; pass | 1.875; abs 1.1102e-15; rel 5.9212e-16; pass | 1.875; abs 0; rel 0; pass |
| bm_l | m | 20.83333 | 20.83333; abs 3.5527e-15; rel 1.7053e-16; pass | 20.83333; abs 1.0658e-14; rel 5.1159e-16; pass | 20.83333; abs 3.5527e-15; rel 1.7053e-16; pass |
| kb | m | 0.2 | 0.2; abs 2.7756e-17; rel 1.3878e-16; pass | 0.2; abs 5.5511e-17; rel 2.7756e-16; pass | 0.2; abs 0; rel 0; pass |
| km_t | m | 2.075 | 2.075; abs 4.4409e-16; rel 2.1402e-16; pass | 2.075; abs 1.3323e-15; rel 6.4206e-16; pass | 2.075; abs 0; rel 0; pass |
| km_l | m | 21.03333 | 21.03333; abs 3.5527e-15; rel 1.6891e-16; pass | 21.03333; abs 1.0658e-14; rel 5.0673e-16; pass | 21.03333; abs 3.5527e-15; rel 1.6891e-16; pass |
| gm_t | m | 1.275 | 1.275; abs 4.4409e-16; rel 3.4831e-16; pass | 1.275; abs 1.3323e-15; rel 1.0449e-15; pass | 1.275; abs 0; rel 0; pass |
| gm_l | m | 20.23333 | 20.23333; abs 3.5527e-15; rel 1.7559e-16; pass | 20.23333; abs 1.0658e-14; rel 5.2676e-16; pass | 20.23333; abs 3.5527e-15; rel 1.7559e-16; pass |
| wetted_surface | m^2 | 40.4 | 40.4; abs 0; rel 0; pass | 40.4; abs 2.1316e-14; rel 5.2763e-16; pass | 40.4; abs 0; rel 0; pass |
| gz | m | 0 | 5.8981e-17; abs 5.8981e-17; rel —; pass | 5.5511e-17; abs 5.5511e-17; rel —; pass | 5.5879e-18; abs 5.5879e-18; rel —; pass |
| longitudinal_arm | m | 0 | -7.4015e-17; abs 7.4015e-17; rel —; pass | 2.7756e-17; abs 2.7756e-17; rel —; pass | 0; abs 0; rel —; pass |

#### B01_barge_trim_neg

Fixed waterplane, bow-up trim. Reference: Exact clipping of the analytic convex polyhedron by the waterplane; no mesh discretization.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 3.5527e-15; rel 1.1842e-16; pass | fail | 30; abs 7.1054e-15; rel 2.3685e-16; pass |
| displacement | kg | 30750 | 30750; abs 3.6380e-12; rel 1.1831e-16; pass | fail | 30750; abs 7.2760e-12; rel 2.3662e-16; pass |
| lcb | m | -0.4367315 | -0.4367315; abs 1.1102e-16; rel 2.5421e-16; pass | fail | -0.4367315; abs 3.3307e-16; rel 7.6264e-16; pass |
| tcb | m | -1.5266e-17 | -4.1633e-17; abs 2.6368e-17; rel 1.727273; pass | fail | -7.4506e-19; abs 1.4521e-17; rel 0.9511936; pass |
| vcb | m | 0.5114441 | 0.5114441; abs 2.2204e-16; rel 4.3415e-16; pass | fail | 0.5114441; abs 0; rel 0; pass |
| waterplane_area | m^2 | 30.04117 | 30.04117; abs 0; rel 0; pass | fail | 30.04117; abs 3.5527e-15; rel 1.1826e-16; pass |
| lcf | m | 0 | 1.1826e-16; abs 1.1826e-16; rel —; pass | fail | -1.4772e-16; abs 1.4772e-16; rel —; pass |
| tcf | m | 0 | 5.0815e-17; abs 5.0815e-17; rel —; pass | fail | -4.6502e-17; abs 4.6502e-17; rel —; pass |
| i_t | m^4 | 22.53088 | 22.53088; abs 7.1054e-15; rel 3.1536e-16; pass | fail | 22.53088; abs 0; rel 0; pass |
| i_l | m^4 | 251.0307 | 251.0307; abs 0; rel 0; pass | fail | 251.0307; abs 5.6843e-14; rel 2.2644e-16; pass |
| bm_t | m | 0.7510293 | 0.7510293; abs 2.2204e-16; rel 2.9565e-16; pass | fail | 0.7510293; abs 1.1102e-16; rel 1.4783e-16; pass |
| bm_l | m | 8.367689 | 8.367689; abs 0; rel 0; pass | fail | 8.367689; abs 0; rel 0; pass |
| kb | m | 0.5114441 | 0.5114441; abs 2.2204e-16; rel 4.3415e-16; pass | fail | 0.5114441; abs 0; rel 0; pass |
| km_t | m | 1.262473 | 1.262473; abs 0; rel 0; pass | fail | 1.262473; abs 0; rel 0; pass |
| km_l | m | 8.879133 | 8.879133; abs 0; rel 0; pass | fail | 8.879133; abs 0; rel 0; pass |
| gm_t | m | 0.4624733 | 0.4624733; abs 0; rel 0; pass | fail | 0.4624733; abs 0; rel 0; pass |
| gm_l | m | 8.079133 | 8.079133; abs 0; rel 0; pass | fail | 8.079133; abs 0; rel 0; pass |
| wetted_surface | m^2 | 56 | 56; abs 7.1054e-15; rel 1.2688e-16; pass | fail | 56; abs 0; rel 0; pass |
| gz | m | 1.5266e-17 | 4.1633e-17; abs 2.6368e-17; rel 1.727273; pass | fail | 7.4506e-19; abs 1.4521e-17; rel 0.9511936; pass |
| longitudinal_arm | m | -0.4210311 | -0.4210311; abs 1.1102e-16; rel 2.6369e-16; pass | fail | -0.4210311; abs 3.3307e-16; rel 7.9107e-16; pass |

#### B01_barge_trim_pos

Fixed waterplane, bow-down trim. Reference: Exact clipping of the analytic convex polyhedron by the waterplane; no mesh discretization.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 7.1054e-15; rel 2.3685e-16; pass |
| displacement | kg | 30750 | 30750; abs 0; rel 0; pass | fail | 30750; abs 7.2760e-12; rel 2.3662e-16; pass |
| lcb | m | 0.4367315 | 0.4367315; abs 2.2204e-16; rel 5.0842e-16; pass | fail | 0.4367315; abs 1.6653e-16; rel 3.8132e-16; pass |
| tcb | m | -1.8041e-17 | -1.2490e-16; abs 1.0686e-16; rel 5.923077; pass | fail | 8.1956e-18; abs 2.6237e-17; rel 1.454275; pass |
| vcb | m | 0.5114441 | 0.5114441; abs 1.1102e-16; rel 2.1708e-16; pass | fail | 0.5114441; abs 0; rel 0; pass |
| waterplane_area | m^2 | 30.04117 | 30.04117; abs 0; rel 0; pass | fail | 30.04117; abs 3.5527e-15; rel 1.1826e-16; pass |
| lcf | m | 0 | -1.7739e-16; abs 1.7739e-16; rel —; pass | fail | 9.0879e-17; abs 9.0879e-17; rel —; pass |
| tcf | m | 0 | -1.1457e-16; abs 1.1457e-16; rel —; pass | fail | -4.6502e-17; abs 4.6502e-17; rel —; pass |
| i_t | m^4 | 22.53088 | 22.53088; abs 3.5527e-15; rel 1.5768e-16; pass | fail | 22.53088; abs 0; rel 0; pass |
| i_l | m^4 | 251.0307 | 251.0307; abs 5.6843e-14; rel 2.2644e-16; pass | fail | 251.0307; abs 8.5265e-14; rel 3.3966e-16; pass |
| bm_t | m | 0.7510293 | 0.7510293; abs 1.1102e-16; rel 1.4783e-16; pass | fail | 0.7510293; abs 2.2204e-16; rel 2.9565e-16; pass |
| bm_l | m | 8.367689 | 8.367689; abs 1.7764e-15; rel 2.1229e-16; pass | fail | 8.367689; abs 0; rel 0; pass |
| kb | m | 0.5114441 | 0.5114441; abs 1.1102e-16; rel 2.1708e-16; pass | fail | 0.5114441; abs 0; rel 0; pass |
| km_t | m | 1.262473 | 1.262473; abs 0; rel 0; pass | fail | 1.262473; abs 2.2204e-16; rel 1.7588e-16; pass |
| km_l | m | 8.879133 | 8.879133; abs 1.7764e-15; rel 2.0006e-16; pass | fail | 8.879133; abs 0; rel 0; pass |
| gm_t | m | 0.4624733 | 0.4624733; abs 0; rel 0; pass | fail | 0.4624733; abs 2.2204e-16; rel 4.8012e-16; pass |
| gm_l | m | 8.079133 | 8.079133; abs 1.7764e-15; rel 2.1987e-16; pass | fail | 8.079133; abs 0; rel 0; pass |
| wetted_surface | m^2 | 56 | 56; abs 7.1054e-15; rel 1.2688e-16; pass | fail | 56; abs 0; rel 0; pass |
| gz | m | 1.8041e-17 | 1.2490e-16; abs 1.0686e-16; rel 5.923077; pass | fail | -8.1956e-18; abs 2.6237e-17; rel 1.454275; pass |
| longitudinal_arm | m | 0.4210311 | 0.4210311; abs 2.2204e-16; rel 5.2738e-16; pass | fail | 0.4210311; abs 1.6653e-16; rel 3.9554e-16; pass |

### B02

#### B02_ellipsoid_combined

Ellipsoid under combined heel and trim. Reference: Affine mapping of a spherical cap; closed-form volume, moments and waterplane. Wetted area only: tensor Gauss-Legendre quadrature (96 x 192).

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 22.06651 | 22.02313; abs 0.04337234; rel 0.001965528; pass | 22.02313; abs 0.04337242; rel 0.001965532; pass | 22.0665; abs 3.9470e-07; rel 1.7887e-08; pass |
| displacement | kg | 22618.17 | 22573.71; abs 44.45665; rel 0.001965528; pass | 22573.71; abs 44.45673; rel 0.001965532; pass | 22618.17; abs 4.0457e-04; rel 1.7887e-08; pass |
| lcb | m | -0.28139 | -0.2810684; abs 3.2158e-04; rel 0.001142826; pass | -0.2810684; abs 3.2158e-04; rel 0.001142827; pass | -0.2813898; abs 1.9161e-07; rel 6.8094e-07; pass |
| tcb | m | -0.1004695 | -0.1003513; abs 1.1819e-04; rel 0.001176328; pass | -0.1003513; abs 1.1819e-04; rel 0.001176347; pass | -0.1004696; abs 8.1482e-08; rel 8.1101e-07; pass |
| vcb | m | 0.7899236 | 0.7901659; abs 2.4227e-04; rel 3.0670e-04; pass | 0.7901659; abs 2.4227e-04; rel 3.0670e-04; pass | 0.7899236; abs 1.3883e-08; rel 1.7575e-08; pass |
| waterplane_area | m^2 | 20.55979 | 20.52823; abs 0.03155856; rel 0.001534966; pass | 20.52823; abs 0.03155862; rel 0.001534969; pass | 20.5598; abs 1.4559e-05; rel 7.0813e-07; pass |
| lcf | m | 0.3424509 | 0.3422872; abs 1.6367e-04; rel 4.7794e-04; pass | unsupported | 0.3424506; abs 2.9024e-07; rel 8.4754e-07; pass |
| tcf | m | 0.1222711 | 0.1222787; abs 7.5152e-06; rel 6.1463e-05; pass | unsupported | 0.1222712; abs 4.6520e-08; rel 3.8046e-07; pass |
| i_t | m^4 | 10.14827 | 10.11771; abs 0.03056696; rel 0.003012036; pass | 10.11771; abs 0.03056697; rel 0.003012037; pass | 8.115331; abs 2.032942; rel 0.2003239; fail |
| i_l | m^4 | 111.6927 | 111.3444; abs 0.3482452; rel 0.003117887; pass | 111.3444; abs 0.3482465; rel 0.003117899; pass | 111.6928; abs 8.4492e-05; rel 7.5647e-07; pass |
| bm_t | m | 0.4598949 | 0.4594126; abs 4.8223e-04; rel 0.001048568; pass | 0.4594126; abs 4.8223e-04; rel 0.001048566; pass | 0.3677669; abs 0.09212793; rel 0.2003239; fail |
| bm_l | m | 5.061639 | 5.055795; abs 0.005844313; rel 0.001154629; pass | 5.055795; abs 0.005844354; rel 0.001154637; pass | 5.061643; abs 3.9195e-06; rel 7.7436e-07; pass |
| kb | m | 0.7899236 | 0.7901659; abs 2.4227e-04; rel 3.0670e-04; pass | 0.7901659; abs 2.4227e-04; rel 3.0670e-04; pass | 0.7899236; abs 1.3883e-08; rel 1.7575e-08; pass |
| km_t | m | 1.249818 | 1.249578; abs 2.3996e-04; rel 1.9200e-04; pass | 1.249578; abs 2.3996e-04; rel 1.9200e-04; pass | 1.157691; abs 0.09212794; rel 0.07371306; fail |
| km_l | m | 5.851563 | 5.845961; abs 0.005602043; rel 9.5736e-04; pass | 5.845961; abs 0.005602085; rel 9.5737e-04; pass | 5.851567; abs 3.9056e-06; rel 6.6745e-07; pass |
| gm_t | m | 0.4498185 | 0.4495785; abs 2.3996e-04; rel 5.3346e-04; pass | 0.4495785; abs 2.3996e-04; rel 5.3346e-04; pass | 0.3576905; abs 0.09212794; rel 0.2048114; fail |
| gm_l | m | 5.051563 | 5.045961; abs 0.005602043; rel 0.001108972; pass | 5.045961; abs 0.005602085; rel 0.001108981; pass | 5.051567; abs 3.9056e-06; rel 7.7316e-07; pass |
| wetted_surface | m^2 | 38.90347 | 38.86284; abs 0.04063467; rel 0.0010445; pass | 38.86284; abs 0.04063477; rel 0.001044502; pass | 38.90346; abs 1.1446e-05; rel 2.9423e-07; pass |
| gz | m | 0.09617901 | 0.09611378; abs 6.5232e-05; rel 6.7823e-04; pass | 0.09611378; abs 6.5234e-05; rel 6.7825e-04; pass | 0.09617909; abs 7.6815e-08; rel 7.9866e-07; pass |
| longitudinal_arm | m | -0.2793953 | -0.2790878; abs 3.0745e-04; rel 0.001100415; pass | -0.2790878; abs 3.0745e-04; rel 0.001100416; pass | -0.2793951; abs 1.9294e-07; rel 6.9057e-07; pass |

#### B02_ellipsoid_gz

Constant-displacement ellipsoid righting arm. Reference: Exact analytic geometry; bisection for constant displaced volume at fixed heel and trim.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 18 | 18; abs 4.5038e-11; rel 2.5021e-12; pass | 17.99895; abs 0.001047245; rel 5.8180e-05; pass | 18; abs 3.2179e-06; rel 1.7877e-07; pass |
| displacement | kg | 18450 | 18450; abs 4.6162e-08; rel 2.5020e-12; pass | 18448.93; abs 1.073426; rel 5.8180e-05; pass | 18450; abs 0.003298361; rel 1.7877e-07; pass |
| lcb | m | 0 | -8.3561e-16; abs 8.3561e-16; rel —; pass | -1.2630e-15; abs 1.2630e-15; rel —; pass | 3.5759e-07; abs 3.5759e-07; rel —; pass |
| tcb | m | -0.2307635 | -0.2299471; abs 8.1641e-04; rel 0.00353788; pass | -0.2299646; abs 7.9889e-04; rel 0.003461952; pass | -0.2307637; abs 2.3861e-07; rel 1.0340e-06; pass |
| vcb | m | 0.7182145 | 0.7192114; abs 9.9695e-04; rel 0.001388099; pass | 0.71919; abs 9.7555e-04; rel 0.001358301; pass | 0.7182146; abs 1.1355e-07; rel 1.5810e-07; pass |
| waterplane_area | m^2 | 21.79822 | 21.7577; abs 0.04052133; rel 0.001858928; pass | 21.75789; abs 0.04032923; rel 0.001850116; pass | unsupported |
| lcf | m | 0 | 2.3472e-16; abs 2.3472e-16; rel —; pass | unsupported | unsupported |
| tcf | m | 0.07014408 | 0.07127165; abs 0.001127572; rel 0.01607508; pass | unsupported | unsupported |
| i_t | m^4 | 10.59544 | 10.55674; abs 0.03870508; rel 0.003652994; pass | 10.55692; abs 0.03851791; rel 0.003635328; pass | unsupported |
| i_l | m^4 | 134.9414 | 134.432; abs 0.5094791; rel 0.003775557; pass | 134.4343; abs 0.507115; rel 0.003758038; pass | unsupported |
| bm_t | m | 0.5886356 | 0.5864853; abs 0.002150282; rel 0.003652994; pass | 0.5865299; abs 0.002105759; rel 0.003577356; pass | unsupported |
| bm_l | m | 7.496747 | 7.468443; abs 0.0283044; rel 0.003775557; pass | 7.469009; abs 0.02773851; rel 0.003700073; pass | unsupported |
| kb | m | 0.7182145 | 0.7192114; abs 9.9695e-04; rel 0.001388099; pass | 0.71919; abs 9.7555e-04; rel 0.001358301; pass | 0.7182146; abs 1.1355e-07; rel 1.5810e-07; pass |
| km_t | m | 1.30685 | 1.305697; abs 0.001153329; rel 8.8253e-04; pass | 1.30572; abs 0.001130208; rel 8.6483e-04; pass | unsupported |
| km_l | m | 8.214962 | 8.187654; abs 0.02730744; rel 0.003324111; pass | 8.188199; abs 0.02676296; rel 0.003257831; pass | unsupported |
| gm_t | m | 0.5068501 | 0.5056968; abs 0.001153329; rel 0.002275484; pass | 0.5057199; abs 0.001130208; rel 0.002229866; pass | unsupported |
| gm_l | m | 7.414962 | 7.387654; abs 0.02730744; rel 0.003682749; pass | 7.388199; abs 0.02676296; rel 0.003609318; pass | unsupported |
| wetted_surface | m^2 | 34.29375 | 34.29471; abs 9.6631e-04; rel 2.8178e-05; pass | 34.2936; abs 1.4450e-04; rel 4.2137e-06; pass | unsupported |
| gz | m | 0.1888744 | 0.1884482; abs 4.2620e-04; rel 0.002256524; pass | 0.1884574; abs 4.1705e-04; rel 0.002208105; pass | 0.1888747; abs 2.6306e-07; rel 1.3928e-06; pass |
| longitudinal_arm | m | 0 | -8.3561e-16; abs 8.3561e-16; rel —; pass | -1.2630e-15; abs 1.2630e-15; rel —; pass | unsupported |
| equilibrium_draft | m | 1.111183 | 1.113009; abs 0.001826106; rel 0.001643389; pass | 1.112958; abs 0.001774889; rel 0.001597296; pass | 1.111183; abs 2.2204e-16; rel 1.9983e-16; pass |

#### B02_ellipsoid_half

Ellipsoid immersed to its midplane. Reference: Affine mapping of a spherical cap; closed-form volume, moments and waterplane. Wetted area only: tensor Gauss-Legendre quadrature (96 x 192).

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 15.70796 | 15.67402; abs 0.03394221; rel 0.002160828; pass | fail | 15.70796; abs 8.5278e-09; rel 5.4289e-10; pass |
| displacement | kg | 16100.66 | 16065.87; abs 34.79077; rel 0.002160828; pass | fail | 16100.66; abs 8.7409e-06; rel 5.4289e-10; pass |
| lcb | m | 0 | -3.5620e-16; abs 3.5620e-16; rel —; pass | fail | 0; abs 0; rel —; pass |
| tcb | m | 0 | -5.4948e-16; abs 5.4948e-16; rel —; pass | fail | 3.1085e-17; abs 3.1085e-17; rel —; pass |
| vcb | m | 0.625 | 0.6252705; abs 2.7050e-04; rel 4.3281e-04; pass | fail | 0.625; abs 4.6989e-10; rel 7.5182e-10; pass |
| waterplane_area | m^2 | 23.56194 | 23.53196; abs 0.02998348; rel 0.001272538; pass | fail | 23.56194; abs 2.1917e-10; rel 9.3019e-12; pass |
| lcf | m | 0 | 1.0379e-16; abs 1.0379e-16; rel —; pass | fail | -1.6190e-16; abs 1.6190e-16; rel —; pass |
| tcf | m | 0 | -7.7846e-17; abs 7.7846e-17; rel —; pass | fail | 1.6190e-16; abs 1.6190e-16; rel —; pass |
| i_t | m^4 | 13.25359 | 13.22633; abs 0.02726389; rel 0.002057094; pass | fail | 13.25359; abs 2.3749e-06; rel 1.7919e-07; pass |
| i_l | m^4 | 147.2622 | 146.8161; abs 0.4460613; rel 0.003029029; pass | fail | 147.2622; abs 8.7943e-06; rel 5.9718e-08; pass |
| bm_t | m | 0.84375 | 0.8438377; abs 8.7715e-05; rel 1.0396e-04; pass | fail | 0.8437498; abs 1.5165e-07; rel 1.7974e-07; pass |
| bm_l | m | 9.375 | 9.366843; abs 0.008157004; rel 8.7008e-04; pass | fail | 9.375001; abs 5.5477e-07; rel 5.9175e-08; pass |
| kb | m | 0.625 | 0.6252705; abs 2.7050e-04; rel 4.3281e-04; pass | fail | 0.625; abs 4.6989e-10; rel 7.5182e-10; pass |
| km_t | m | 1.46875 | 1.469108; abs 3.5822e-04; rel 2.4389e-04; pass | fail | 1.46875; abs 1.5212e-07; rel 1.0357e-07; pass |
| km_l | m | 10 | 9.992113; abs 0.0078865; rel 7.8865e-04; pass | fail | 10; abs 5.5430e-07; rel 5.5430e-08; pass |
| gm_t | m | 0.66875 | 0.6691082; abs 3.5822e-04; rel 5.3566e-04; pass | fail | 0.6687498; abs 1.5212e-07; rel 2.2747e-07; pass |
| gm_l | m | 9.2 | 9.192113; abs 0.0078865; rel 8.5723e-04; pass | fail | 9.200001; abs 5.5430e-07; rel 6.0250e-08; pass |
| wetted_surface | m^2 | 31.89472 | 31.85638; abs 0.0383443; rel 0.001202214; pass | fail | 31.89472; abs 8.4982e-06; rel 2.6645e-07; pass |
| gz | m | 0 | 5.4948e-16; abs 5.4948e-16; rel —; pass | fail | -3.1085e-17; abs 3.1085e-17; rel —; pass |
| longitudinal_arm | m | 0 | -3.5620e-16; abs 3.5620e-16; rel —; pass | fail | 0; abs 0; rel —; pass |

#### B02_ellipsoid_shallow

Ellipsoid at shallow immersion. Reference: Affine mapping of a spherical cap; closed-form volume, moments and waterplane. Wetted area only: tensor Gauss-Legendre quadrature (96 x 192).

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 6.78584 | 6.765369; abs 0.02047097; rel 0.003016718; pass | 6.765369; abs 0.02047099; rel 0.003016722; pass | 6.785839; abs 1.3195e-06; rel 1.9445e-07; pass |
| displacement | kg | 6955.486 | 6934.503; abs 20.98274; rel 0.003016718; pass | 6934.503; abs 20.98277; rel 0.003016722; pass | 6955.485; abs 0.001352471; rel 1.9445e-07; pass |
| lcb | m | 0 | 5.2848e-16; abs 5.2848e-16; rel —; pass | 3.7744e-16; abs 3.7744e-16; rel —; pass | 3.7705e-14; abs 3.7705e-14; rel —; pass |
| tcb | m | 0 | 1.5476e-16; abs 1.5476e-16; rel —; pass | 8.8462e-17; abs 8.8462e-17; rel —; pass | 1.2435e-07; abs 1.2435e-07; rel —; pass |
| vcb | m | 0.3875 | 0.3877585; abs 2.5851e-04; rel 6.6713e-04; pass | 0.3877585; abs 2.5851e-04; rel 6.6713e-04; pass | 0.3875; abs 2.9674e-08; rel 7.6579e-08; pass |
| waterplane_area | m^2 | 19.79203 | 19.75936; abs 0.03267452; rel 0.001650893; pass | 19.75936; abs 0.0326744; rel 0.001650886; pass | 19.79202; abs 1.6493e-05; rel 8.3329e-07; pass |
| lcf | m | 0 | 0; abs 0; rel —; pass | 9.3645e-19; abs 9.3645e-19; rel —; pass | -1.0042e-13; abs 1.0042e-13; rel —; pass |
| tcf | m | 0 | -1.9841e-16; abs 1.9841e-16; rel —; pass | unsupported | 7.1059e-07; abs 7.1059e-07; rel —; pass |
| i_t | m^4 | 9.351736 | 9.321135; abs 0.03060079; rel 0.003272204; pass | 9.321135; abs 0.03060087; rel 0.003272213; pass | 9.351736; abs 2.8143e-07; rel 3.0094e-08; pass |
| i_l | m^4 | 103.9082 | 103.5626; abs 0.3455443; rel 0.003325478; pass | 103.5626; abs 0.3455408; rel 0.003325443; pass | 103.9081; abs 1.1441e-04; rel 1.1010e-06; pass |
| bm_t | m | 1.378125 | 1.377772; abs 3.5316e-04; rel 2.5626e-04; pass | 1.377772; abs 3.5316e-04; rel 2.5626e-04; pass | 1.378125; abs 2.2650e-07; rel 1.6435e-07; pass |
| bm_l | m | 15.3125 | 15.30776; abs 0.004742186; rel 3.0969e-04; pass | 15.30776; abs 0.0047416; rel 3.0966e-04; pass | 15.31249; abs 1.3882e-05; rel 9.0658e-07; pass |
| kb | m | 0.3875 | 0.3877585; abs 2.5851e-04; rel 6.6713e-04; pass | 0.3877585; abs 2.5851e-04; rel 6.6713e-04; pass | 0.3875; abs 2.9674e-08; rel 7.6579e-08; pass |
| km_t | m | 1.765625 | 1.76553; abs 9.4644e-05; rel 5.3604e-05; pass | 1.76553; abs 9.4651e-05; rel 5.3608e-05; pass | 1.765625; abs 1.9682e-07; rel 1.1148e-07; pass |
| km_l | m | 15.7 | 15.69552; abs 0.004483673; rel 2.8558e-04; pass | 15.69552; abs 0.004483087; rel 2.8555e-04; pass | 15.69999; abs 1.3912e-05; rel 8.8609e-07; pass |
| gm_t | m | 0.965625 | 0.9655304; abs 9.4644e-05; rel 9.8013e-05; pass | 0.9655303; abs 9.4651e-05; rel 9.8020e-05; pass | 0.9656252; abs 1.9682e-07; rel 2.0383e-07; pass |
| gm_l | m | 14.9 | 14.89552; abs 0.004483673; rel 3.0092e-04; pass | 14.89552; abs 0.004483087; rel 3.0088e-04; pass | 14.89999; abs 1.3912e-05; rel 9.3367e-07; pass |
| wetted_surface | m^2 | 22.24761 | 22.21105; abs 0.03656258; rel 0.001643438; pass | 22.21105; abs 0.03656246; rel 0.001643433; pass | 22.24761; abs 2.5577e-09; rel 1.1496e-10; pass |
| gz | m | 0 | -1.5476e-16; abs 1.5476e-16; rel —; pass | -8.8462e-17; abs 8.8462e-17; rel —; pass | -1.2435e-07; abs 1.2435e-07; rel —; pass |
| longitudinal_arm | m | 0 | 5.2848e-16; abs 5.2848e-16; rel —; pass | 3.7744e-16; abs 3.7744e-16; rel —; pass | 3.7705e-14; abs 3.7705e-14; rel —; pass |

#### B02_sphere

Sphere with exact spherical-zone wetted area. Reference: Affine mapping of a spherical cap; closed-form volume, moments and waterplane. Exact spherical-zone wetted area.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 1.474454 | 1.470832; abs 0.003622007; rel 0.002456507; pass | 1.470832; abs 0.003622016; rel 0.002456513; pass | 1.474454; abs 2.2204e-16; rel 1.5059e-16; pass |
| displacement | kg | 1511.316 | 1507.603; abs 3.712557; rel 0.002456507; pass | 1507.603; abs 3.712566; rel 0.002456513; pass | 1511.316; abs 2.2737e-13; rel 1.5045e-16; pass |
| lcb | m | 0 | 1.2593e-17; abs 1.2593e-17; rel —; pass | 9.7947e-18; abs 9.7947e-18; rel —; pass | -1.6558e-16; abs 1.6558e-16; rel —; pass |
| tcb | m | 0 | 9.3646e-17; abs 9.3646e-17; rel —; pass | 8.8456e-17; abs 8.8456e-17; rel —; pass | -3.7983e-17; abs 3.7983e-17; rel —; pass |
| vcb | m | 0.5090909 | 0.5093592; abs 2.6825e-04; rel 5.2692e-04; pass | 0.5093592; abs 2.6825e-04; rel 5.2692e-04; pass | 0.5090909; abs 0; rel 0; pass |
| waterplane_area | m^2 | 3.015929 | 3.011907; abs 0.004021882; rel 0.001333547; pass | 3.011907; abs 0.004021878; rel 0.001333545; pass | 3.015929; abs 4.4409e-16; rel 1.4725e-16; pass |
| lcf | m | 0 | 2.3038e-18; abs 2.3038e-18; rel —; pass | -2.6878e-18; abs 2.6878e-18; rel —; pass | 1.1369e-16; abs 1.1369e-16; rel —; pass |
| tcf | m | 0 | 7.3722e-17; abs 7.3722e-17; rel —; pass | unsupported | -8.0152e-17; abs 8.0152e-17; rel —; pass |
| i_t | m^4 | 0.7238229 | 0.7220646; abs 0.001758318; rel 0.00242921; pass | 0.7220646; abs 0.001758319; rel 0.002429211; pass | 0.7238229; abs 5.7399e-14; rel 7.9299e-14; pass |
| i_l | m^4 | 0.7238229 | 0.7217232; abs 0.002099753; rel 0.002900921; pass | 0.7217232; abs 0.002099748; rel 0.002900913; pass | 0.7238229; abs 1.8541e-14; rel 2.5615e-14; pass |
| bm_t | m | 0.4909091 | 0.4909225; abs 1.3433e-05; rel 2.7364e-05; pass | 0.4909225; abs 1.3436e-05; rel 2.7369e-05; pass | 0.4909091; abs 3.8969e-14; rel 7.9381e-14; pass |
| bm_l | m | 0.4909091 | 0.4906904; abs 2.1870e-04; rel 4.4551e-04; pass | 0.4906904; abs 2.1870e-04; rel 4.4549e-04; pass | 0.4909091; abs 1.2546e-14; rel 2.5556e-14; pass |
| kb | m | 0.5090909 | 0.5093592; abs 2.6825e-04; rel 5.2692e-04; pass | 0.5093592; abs 2.6825e-04; rel 5.2692e-04; pass | 0.5090909; abs 0; rel 0; pass |
| km_t | m | 1 | 1.000282; abs 2.8168e-04; rel 2.8168e-04; pass | 1.000282; abs 2.8169e-04; rel 2.8169e-04; pass | 1; abs 3.8858e-14; rel 3.8858e-14; pass |
| km_l | m | 1 | 1.00005; abs 4.9547e-05; rel 4.9547e-05; pass | 1.00005; abs 4.9554e-05; rel 4.9554e-05; pass | 1; abs 1.2657e-14; rel 1.2657e-14; pass |
| gm_t | m | 0.2 | 0.2002817; abs 2.8168e-04; rel 0.001408424; pass | 0.2002817; abs 2.8169e-04; rel 0.001408437; pass | 0.2; abs 3.8858e-14; rel 1.9429e-13; pass |
| gm_l | m | 0.2 | 0.2000495; abs 4.9547e-05; rel 2.4774e-04; pass | 0.2000496; abs 4.9554e-05; rel 2.4777e-04; pass | 0.2; abs 1.2657e-14; rel 6.3283e-14; pass |
| wetted_surface | m^2 | 5.026548 | 5.019733; abs 0.0068156; rel 0.001355921; pass | 5.019733; abs 0.006815617; rel 0.001355924; pass | 5.026548; abs 0; rel 0; pass |
| gz | m | 0 | -9.3646e-17; abs 9.3646e-17; rel —; pass | -8.8456e-17; abs 8.8456e-17; rel —; pass | 3.7983e-17; abs 3.7983e-17; rel —; pass |
| longitudinal_arm | m | 0 | 1.2593e-17; abs 1.2593e-17; rel —; pass | 9.7947e-18; abs 9.7947e-18; rel —; pass | -1.6558e-16; abs 1.6558e-16; rel —; pass |

#### B02_vwedge_combined

V-bottom wedge under combined heel and trim. Reference: Exact clipping of the analytic convex polyhedron by the waterplane; no mesh discretization.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **fail**; FreeCAD Ship faceted: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 7.87967 | 7.87967; abs 1.7764e-15; rel 2.2544e-16; pass | 7.87967; abs 8.8818e-16; rel 1.1272e-16; pass | 7.87967; abs 5.3291e-15; rel 6.7631e-16; pass |
| displacement | kg | 8076.662 | 8076.662; abs 1.8190e-12; rel 2.2522e-16; pass | 8076.662; abs 9.0949e-13; rel 1.1261e-16; pass | 8076.662; abs 5.4570e-12; rel 6.7565e-16; pass |
| lcb | m | 0.8721138 | 0.8721138; abs 0; rel 0; pass | 0.8721138; abs 2.2204e-16; rel 2.5461e-16; pass | 0.8721138; abs 1.2212e-15; rel 1.4003e-15; pass |
| tcb | m | 0.08560889 | 0.08560889; abs 0; rel 0; pass | 0.08560889; abs 5.5511e-17; rel 6.4843e-16; pass | 0.08560889; abs 2.9143e-16; rel 3.4042e-15; pass |
| vcb | m | 0.7160145 | 0.7160145; abs 0; rel 0; pass | 0.7160145; abs 0; rel 0; pass | 0.7160145; abs 0; rel 0; pass |
| waterplane_area | m^2 | 15.75659 | 15.75659; abs 0; rel 0; pass | 15.75659; abs 1.7764e-15; rel 1.1274e-16; pass | 15.75659; abs 1.7764e-15; rel 1.1274e-16; pass |
| lcf | m | 0.4464883 | 0.4464883; abs 1.6653e-16; rel 3.7299e-16; pass | unsupported | 0.4464883; abs 2.2204e-16; rel 4.9731e-16; pass |
| tcf | m | 0.1256157 | 0.1256157; abs 2.7756e-17; rel 2.2096e-16; pass | unsupported | 0.1256157; abs 1.1102e-16; rel 8.8383e-16; pass |
| i_t | m^4 | 3.525172 | 3.525172; abs 4.4409e-16; rel 1.2598e-16; pass | 3.525172; abs 4.4409e-16; rel 1.2598e-16; pass | 3.780518; abs 0.255346; rel 0.07243506; fail |
| i_l | m^4 | 128.5158 | 128.5158; abs 0; rel 0; pass | 128.5158; abs 2.8422e-14; rel 2.2115e-16; pass | 128.5158; abs 0; rel 0; pass |
| bm_t | m | 0.4473756 | 0.4473756; abs 0; rel 0; pass | 0.4473756; abs 0; rel 0; pass | 0.4797812; abs 0.03240568; rel 0.07243506; fail |
| bm_l | m | 16.3098 | 16.3098; abs 3.5527e-15; rel 2.1783e-16; pass | 16.3098; abs 0; rel 0; pass | 16.3098; abs 1.0658e-14; rel 6.5348e-16; pass |
| kb | m | 0.7160145 | 0.7160145; abs 0; rel 0; pass | 0.7160145; abs 0; rel 0; pass | 0.7160145; abs 0; rel 0; pass |
| km_t | m | 1.16339 | 1.16339; abs 0; rel 0; pass | 1.16339; abs 0; rel 0; pass | 1.195796; abs 0.03240568; rel 0.02785453; fail |
| km_l | m | 17.02581 | 17.02581; abs 3.5527e-15; rel 2.0867e-16; pass | 17.02581; abs 0; rel 0; pass | 17.02581; abs 1.0658e-14; rel 6.2600e-16; pass |
| gm_t | m | 0.36339 | 0.36339; abs 0; rel 0; pass | 0.36339; abs 0; rel 0; pass | 0.3957957; abs 0.03240568; rel 0.08917602; fail |
| gm_l | m | 16.22581 | 16.22581; abs 3.5527e-15; rel 2.1895e-16; pass | 16.22581; abs 0; rel 0; pass | 16.22581; abs 1.0658e-14; rel 6.5686e-16; pass |
| wetted_surface | m^2 | 27.30149 | 27.30149; abs 0; rel 0; pass | 27.30149; abs 1.4211e-14; rel 5.2052e-16; pass | 27.30149; abs 1.0658e-14; rel 3.9039e-16; pass |
| gz | m | -0.06627656 | -0.06627656; abs 0; rel 0; pass | -0.06627656; abs 5.5511e-17; rel 8.3757e-16; pass | -0.06627656; abs 2.7756e-16; rel 4.1878e-15; pass |
| longitudinal_arm | m | 0.8656876 | 0.8656876; abs 0; rel 0; pass | 0.8656876; abs 2.2204e-16; rel 2.5650e-16; pass | 0.8656876; abs 1.2212e-15; rel 1.4107e-15; pass |

#### B02_vwedge_upright

V-bottom wedge, upright. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 7.5 | 7.5; abs 0; rel 0; pass | fail | 7.5; abs 0; rel 0; pass |
| displacement | kg | 7687.5 | 7687.5; abs 0; rel 0; pass | fail | 7687.5; abs 0; rel 0; pass |
| lcb | m | 0 | 0; abs 0; rel —; pass | fail | -2.9802e-17; abs 2.9802e-17; rel —; pass |
| tcb | m | 0 | 0; abs 0; rel —; pass | fail | -2.4414e-17; abs 2.4414e-17; rel —; pass |
| vcb | m | 0.6666667 | 0.6666667; abs 1.1102e-16; rel 1.6653e-16; pass | fail | 0.6666667; abs 0; rel 0; pass |
| waterplane_area | m^2 | 15 | 15; abs 0; rel 0; pass | fail | 15; abs 0; rel 0; pass |
| lcf | m | 0 | 0; abs 0; rel —; pass | fail | -1.7764e-17; abs 1.7764e-17; rel —; pass |
| tcf | m | 0 | 0; abs 0; rel —; pass | fail | 5.8208e-18; abs 5.8208e-18; rel —; pass |
| i_t | m^4 | 2.8125 | 2.8125; abs 0; rel 0; pass | fail | 2.8125; abs 0; rel 0; pass |
| i_l | m^4 | 125 | 125; abs 0; rel 0; pass | fail | 125; abs 1.4211e-14; rel 1.1369e-16; pass |
| bm_t | m | 0.375 | 0.375; abs 0; rel 0; pass | fail | 0.375; abs 0; rel 0; pass |
| bm_l | m | 16.66667 | 16.66667; abs 0; rel 0; pass | fail | 16.66667; abs 0; rel 0; pass |
| kb | m | 0.6666667 | 0.6666667; abs 1.1102e-16; rel 1.6653e-16; pass | fail | 0.6666667; abs 0; rel 0; pass |
| km_t | m | 1.041667 | 1.041667; abs 2.2204e-16; rel 2.1316e-16; pass | fail | 1.041667; abs 0; rel 0; pass |
| km_l | m | 17.33333 | 17.33333; abs 0; rel 0; pass | fail | 17.33333; abs 0; rel 0; pass |
| gm_t | m | 0.2416667 | 0.2416667; abs 2.2204e-16; rel 9.1881e-16; pass | fail | 0.2416667; abs 0; rel 0; pass |
| gm_l | m | 16.53333 | 16.53333; abs 0; rel 0; pass | fail | 16.53333; abs 0; rel 0; pass |
| wetted_surface | m^2 | 26.5 | 26.5; abs 0; rel 0; pass | fail | 26.5; abs 0; rel 0; pass |
| gz | m | 0 | 0; abs 0; rel —; pass | fail | 2.4414e-17; abs 2.4414e-17; rel —; pass |
| longitudinal_arm | m | 0 | 0; abs 0; rel —; pass | fail | -2.9802e-17; abs 2.9802e-17; rel —; pass |

#### B02_wedge_combined

Triangular wedge under combined heel and trim. Reference: Exact clipping of the analytic convex polyhedron by the waterplane; no mesh discretization.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **fail**; FreeCAD Ship faceted: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 14.1184 | 14.1184; abs 1.7764e-15; rel 1.2582e-16; pass | 14.1184; abs 1.7764e-15; rel 1.2582e-16; pass | 14.1184; abs 1.7764e-15; rel 1.2582e-16; pass |
| displacement | kg | 14471.36 | 14471.36; abs 1.8190e-12; rel 1.2570e-16; pass | 14471.36; abs 1.8190e-12; rel 1.2570e-16; pass | 14471.36; abs 1.8190e-12; rel 1.2570e-16; pass |
| lcb | m | -1.458522 | -1.458522; abs 2.2204e-16; rel 1.5224e-16; pass | -1.458522; abs 2.2204e-16; rel 1.5224e-16; pass | -1.458522; abs 6.6613e-16; rel 4.5672e-16; pass |
| tcb | m | -0.05599375 | -0.05599375; abs 6.9389e-17; rel 1.2392e-15; pass | -0.05599375; abs 0; rel 0; pass | -0.05599375; abs 6.9389e-18; rel 1.2392e-16; pass |
| vcb | m | 0.4782181 | 0.4782181; abs 5.5511e-17; rel 1.1608e-16; pass | 0.4782181; abs 0; rel 0; pass | 0.4782181; abs 1.1102e-16; rel 2.3216e-16; pass |
| waterplane_area | m^2 | 15.15665 | 15.15665; abs 1.7764e-15; rel 1.1720e-16; pass | 15.15665; abs 1.7764e-15; rel 1.1720e-16; pass | 15.15665; abs 1.7764e-15; rel 1.1720e-16; pass |
| lcf | m | -1.666667 | -1.666667; abs 2.2204e-16; rel 1.3323e-16; pass | unsupported | -1.666667; abs 8.8818e-16; rel 5.3291e-16; pass |
| tcf | m | 0 | -4.7612e-17; abs 4.7612e-17; rel —; pass | unsupported | -1.0531e-17; abs 1.0531e-17; rel —; pass |
| i_t | m^4 | 5.798034 | 5.798034; abs 8.8818e-16; rel 1.5319e-16; pass | 5.798034; abs 0; rel 0; pass | 4.783607; abs 1.014428; rel 0.1749606; fail |
| i_l | m^4 | 84.30628 | 84.30628; abs 1.4211e-14; rel 1.6856e-16; pass | 84.30628; abs 1.4211e-14; rel 1.6856e-16; pass | 84.30628; abs 1.4211e-14; rel 1.6856e-16; pass |
| bm_t | m | 0.4106722 | 0.4106722; abs 1.1102e-16; rel 2.7034e-16; pass | 0.4106722; abs 5.5511e-17; rel 1.3517e-16; pass | 0.3388207; abs 0.07185146; rel 0.1749606; fail |
| bm_l | m | 5.971376 | 5.971376; abs 1.7764e-15; rel 2.9748e-16; pass | 5.971376; abs 8.8818e-16; rel 1.4874e-16; pass | 5.971376; abs 0; rel 0; pass |
| kb | m | 0.4782181 | 0.4782181; abs 5.5511e-17; rel 1.1608e-16; pass | 0.4782181; abs 0; rel 0; pass | 0.4782181; abs 1.1102e-16; rel 2.3216e-16; pass |
| km_t | m | 0.8888902 | 0.8888902; abs 0; rel 0; pass | 0.8888902; abs 0; rel 0; pass | 0.8170388; abs 0.07185146; rel 0.08083277; fail |
| km_l | m | 6.449594 | 6.449594; abs 1.7764e-15; rel 2.7542e-16; pass | 6.449594; abs 8.8818e-16; rel 1.3771e-16; pass | 6.449594; abs 0; rel 0; pass |
| gm_t | m | 0.08889023 | 0.08889023; abs 0; rel 0; pass | 0.08889023; abs 0; rel 0; pass | 0.01703878; abs 0.07185146; rel 0.8083166; fail |
| gm_l | m | 5.649594 | 5.649594; abs 1.7764e-15; rel 3.1442e-16; pass | 5.649594; abs 8.8818e-16; rel 1.5721e-16; pass | 5.649594; abs 0; rel 0; pass |
| wetted_surface | m^2 | 37.69479 | 37.69479; abs 0; rel 0; pass | 37.69479; abs 0; rel 0; pass | 37.69479; abs 0; rel 0; pass |
| gz | m | 0.01066543 | 0.01066543; abs 6.0715e-17; rel 5.6927e-15; pass | 0.01066543; abs 0; rel 0; pass | 0.01066543; abs 2.2551e-17; rel 2.1144e-15; pass |
| longitudinal_arm | m | 0.1966247 | 0.1966247; abs 2.2204e-16; rel 1.1293e-15; pass | 0.1966247; abs 2.2204e-16; rel 1.1293e-15; pass | 0.1966247; abs 6.6613e-16; rel 3.3878e-15; pass |

#### B02_wedge_gz

Constant-displacement wedge righting arm. Reference: Exact analytic geometry; bisection for constant displaced volume at fixed heel and trim.

Clean-room mesh: **pass**; NavalToolbox: **fail**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 15 | 15; abs 1.1887e-10; rel 7.9249e-12; pass | 15.00092; abs 9.1553e-04; rel 6.1035e-05; fail | 15; abs 5.3291e-15; rel 3.5527e-16; pass |
| displacement | kg | 15375 | 15375; abs 1.2185e-07; rel 7.9249e-12; pass | 15375.94; abs 0.9384155; rel 6.1035e-05; fail | 15375; abs 5.4570e-12; rel 3.5492e-16; pass |
| lcb | m | -1.666667 | -1.666667; abs 3.8902e-13; rel 2.3341e-13; pass | -1.666667; abs 6.6613e-16; rel 3.9968e-16; pass | -1.666667; abs 6.6613e-16; rel 3.9968e-16; pass |
| tcb | m | -0.1004809 | -0.1004809; abs 7.9631e-13; rel 7.9250e-12; pass | -0.1004748; abs 6.1325e-06; rel 6.1031e-05; pass | -0.1004809; abs 1.6653e-16; rel 1.6574e-15; pass |
| vcb | m | 0.5134619 | 0.5134619; abs 3.8557e-12; rel 7.5092e-12; pass | 0.5134916; abs 2.9696e-05; rel 5.7835e-05; fail | 0.5134619; abs 2.2204e-16; rel 4.3245e-16; pass |
| waterplane_area | m^2 | 15.52914 | 15.52914; abs 0; rel 0; pass | 15.52914; abs 0; rel 0; pass | unsupported |
| lcf | m | -1.666667 | -1.666667; abs 2.2204e-16; rel 1.3323e-16; pass | unsupported | unsupported |
| tcf | m | 0 | 4.2896e-17; abs 4.2896e-17; rel —; pass | unsupported | unsupported |
| i_t | m^4 | 6.241532 | 6.241532; abs 8.8818e-16; rel 1.4230e-16; pass | 6.241532; abs 8.8818e-16; rel 1.4230e-16; pass | unsupported |
| i_l | m^4 | 86.27302 | 86.27302; abs 1.4211e-14; rel 1.6472e-16; pass | 86.27302; abs 0; rel 0; pass | unsupported |
| bm_t | m | 0.4161021 | 0.4161021; abs 3.2975e-12; rel 7.9247e-12; pass | 0.4160767; abs 2.5395e-05; rel 6.1031e-05; fail | unsupported |
| bm_l | m | 5.751534 | 5.751534; abs 4.5580e-11; rel 7.9248e-12; pass | 5.751183; abs 3.5102e-04; rel 6.1031e-05; fail | unsupported |
| kb | m | 0.5134619 | 0.5134619; abs 3.8557e-12; rel 7.5092e-12; pass | 0.5134916; abs 2.9696e-05; rel 5.7835e-05; fail | 0.5134619; abs 2.2204e-16; rel 4.3245e-16; pass |
| km_t | m | 0.929564 | 0.929564; abs 5.5822e-13; rel 6.0052e-13; pass | 0.9295683; abs 4.3007e-06; rel 4.6265e-06; pass | unsupported |
| km_l | m | 6.264996 | 6.264996; abs 4.1723e-11; rel 6.6597e-12; pass | 6.264675; abs 3.2133e-04; rel 5.1289e-05; fail | unsupported |
| gm_t | m | 0.129564 | 0.129564; abs 5.5822e-13; rel 4.3085e-12; pass | 0.1295683; abs 4.3007e-06; rel 3.3193e-05; pass | unsupported |
| gm_l | m | 5.464996 | 5.464996; abs 4.1723e-11; rel 7.6346e-12; pass | 5.464675; abs 3.2133e-04; rel 5.8798e-05; fail | unsupported |
| wetted_surface | m^2 | 38.22375 | 38.22375; abs 1.7679e-10; rel 4.6251e-12; pass | 38.22517; abs 0.001417465; rel 3.7083e-05; fail | unsupported |
| gz | m | 0.02289562 | 0.02289562; abs 2.2875e-13; rel 9.9910e-12; pass | 0.02289739; abs 1.7623e-06; rel 7.6973e-05; pass | 0.02289562; abs 8.3267e-17; rel 3.6368e-15; pass |
| longitudinal_arm | m | 2.2204e-16 | 3.8924e-13; abs 3.8902e-13; rel 1752; pass | 8.8818e-16; abs 6.6613e-16; rel 3; pass | unsupported |
| equilibrium_draft | m | 1 | 1; abs 1.0120e-11; rel 1.0120e-11; pass | 1.000061; abs 6.1035e-05; rel 6.1035e-05; fail | 1; abs 1.1102e-16; rel 1.1102e-16; pass |

#### B02_wedge_upright

Triangular waterplane wedge, upright. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 15 | 15; abs 0; rel 0; pass | fail | 15; abs 0; rel 0; pass |
| displacement | kg | 15375 | 15375; abs 0; rel 0; pass | fail | 15375; abs 0; rel 0; pass |
| lcb | m | -1.666667 | -1.666667; abs 0; rel 0; pass | fail | -1.666667; abs 2.2204e-16; rel 1.3323e-16; pass |
| tcb | m | 0 | 0; abs 0; rel —; pass | fail | 1.8358e-16; abs 1.8358e-16; rel —; pass |
| vcb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| waterplane_area | m^2 | 15 | 15; abs 0; rel 0; pass | fail | 15; abs 0; rel 0; pass |
| lcf | m | -1.666667 | -1.666667; abs 4.4409e-16; rel 2.6645e-16; pass | fail | -1.666667; abs 2.2204e-16; rel 1.3323e-16; pass |
| tcf | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |
| i_t | m^4 | 5.625 | 5.625; abs 0; rel 0; pass | fail | 5.625; abs 1.7764e-15; rel 3.1580e-16; pass |
| i_l | m^4 | 83.33333 | 83.33333; abs 1.4211e-14; rel 1.7053e-16; pass | fail | 83.33333; abs 1.4211e-14; rel 1.7053e-16; pass |
| bm_t | m | 0.375 | 0.375; abs 0; rel 0; pass | fail | 0.375; abs 1.1102e-16; rel 2.9606e-16; pass |
| bm_l | m | 5.555556 | 5.555556; abs 8.8818e-16; rel 1.5987e-16; pass | fail | 5.555556; abs 8.8818e-16; rel 1.5987e-16; pass |
| kb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| km_t | m | 0.875 | 0.875; abs 0; rel 0; pass | fail | 0.875; abs 1.1102e-16; rel 1.2688e-16; pass |
| km_l | m | 6.055556 | 6.055556; abs 8.8818e-16; rel 1.4667e-16; pass | fail | 6.055556; abs 8.8818e-16; rel 1.4667e-16; pass |
| gm_t | m | 0.075 | 0.075; abs 0; rel 0; pass | fail | 0.075; abs 1.1102e-16; rel 1.4803e-15; pass |
| gm_l | m | 5.255556 | 5.255556; abs 8.8818e-16; rel 1.6900e-16; pass | fail | 5.255556; abs 8.8818e-16; rel 1.6900e-16; pass |
| wetted_surface | m^2 | 38.22375 | 38.22375; abs 0; rel 0; pass | fail | 38.22375; abs 0; rel 0; pass |
| gz | m | 0 | 0; abs 0; rel —; pass | fail | -1.8358e-16; abs 1.8358e-16; rel —; pass |
| longitudinal_arm | m | -1.666667 | -1.666667; abs 0; rel 0; pass | fail | -1.666667; abs 2.2204e-16; rel 1.3323e-16; pass |

### B03

#### B03_barge_gz_translation

Constant-displacement righting arm after translation. Reference: Exact analytic geometry; bisection for constant displaced volume at fixed heel and trim.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 2.3672e-10; rel 7.8907e-12; pass | 30; abs 2.1885e-12; rel 7.2949e-14; pass | 30; abs 3.5527e-15; rel 1.1842e-16; pass |
| displacement | kg | 30750 | 30750; abs 2.4264e-07; rel 7.8907e-12; pass | 30750; abs 2.2446e-09; rel 7.2996e-14; pass | 30750; abs 3.6380e-12; rel 1.1831e-16; pass |
| lcb | m | -8.8818e-17 | 8.0291e-13; abs 8.0300e-13; rel 9041; pass | 3.5527e-15; abs 3.6415e-15; rel 41; pass | 0; abs 8.8818e-17; rel 1; pass |
| tcb | m | -0.1322452 | -0.1322452; abs 1.0437e-12; rel 7.8921e-12; pass | -0.1322452; abs 9.8532e-15; rel 7.4507e-14; pass | -0.1322452; abs 8.0491e-16; rel 6.0865e-15; pass |
| vcb | m | 0.5116592 | 0.5116592; abs 3.8533e-12; rel 7.5309e-12; pass | 0.5116592; abs 3.4972e-14; rel 6.8350e-14; pass | 0.5116592; abs 1.1102e-16; rel 2.1698e-16; pass |
| waterplane_area | m^2 | 30.4628 | 30.4628; abs 7.1054e-15; rel 2.3325e-16; pass | 30.4628; abs 1.4211e-14; rel 4.6650e-16; pass | unsupported |
| lcf | m | 0 | 1.7764e-15; abs 1.7764e-15; rel —; pass | unsupported | unsupported |
| tcf | m | 0 | 8.8818e-16; abs 8.8818e-16; rel —; pass | unsupported | unsupported |
| i_t | m^4 | 23.55744 | 23.55744; abs 5.4001e-13; rel 2.2923e-14; pass | 23.55744; abs 4.4054e-13; rel 1.8701e-14; pass | unsupported |
| i_l | m^4 | 253.8567 | 253.8567; abs 9.0949e-13; rel 3.5827e-15; pass | 253.8567; abs 8.8107e-13; rel 3.4708e-15; pass | unsupported |
| bm_t | m | 0.7852481 | 0.7852481; abs 6.1781e-12; rel 7.8677e-12; pass | 0.7852481; abs 4.2522e-14; rel 5.4150e-14; pass | unsupported |
| bm_l | m | 8.461888 | 8.461888; abs 6.6800e-11; rel 7.8942e-12; pass | 8.461888; abs 6.4659e-13; rel 7.6412e-14; pass | unsupported |
| kb | m | 0.5116592 | 0.5116592; abs 3.8533e-12; rel 7.5309e-12; pass | 0.5116592; abs 3.4972e-14; rel 6.8350e-14; pass | 0.5116592; abs 1.1102e-16; rel 2.1698e-16; pass |
| km_t | m | 1.296907 | 1.296907; abs 2.3248e-12; rel 1.7926e-12; pass | 1.296907; abs 7.5495e-15; rel 5.8212e-15; pass | unsupported |
| km_l | m | 8.973548 | 8.973548; abs 6.2945e-11; rel 7.0145e-12; pass | 8.973548; abs 6.1107e-13; rel 6.8096e-14; pass | unsupported |
| gm_t | m | 0.4969073 | 0.4969073; abs 2.3248e-12; rel 4.6786e-12; pass | 0.4969073; abs 7.5495e-15; rel 1.5193e-14; pass | unsupported |
| gm_l | m | 8.173548 | 8.173548; abs 6.2945e-11; rel 7.7011e-12; pass | 8.173548; abs 6.1107e-13; rel 7.4762e-14; pass | unsupported |
| wetted_surface | m^2 | 56 | 56; abs 2.1637e-10; rel 3.8638e-12; pass | 56; abs 1.8900e-12; rel 3.3751e-14; pass | unsupported |
| gz | m | 0.08016628 | 0.08016628; abs 3.5874e-13; rel 4.4750e-12; pass | 0.08016628; abs 2.7478e-15; rel 3.4276e-14; pass | 0.08016628; abs 7.3552e-16; rel 9.1750e-15; pass |
| longitudinal_arm | m | -8.8818e-17 | 8.0291e-13; abs 8.0300e-13; rel 9041; pass | 3.5527e-15; abs 3.6415e-15; rel 41; pass | unsupported |
| equilibrium_draft | m | 1 | 1; abs 9.2728e-12; rel 9.2728e-12; pass | 1; abs 7.3275e-14; rel 7.3275e-14; pass | 1; abs 3.3307e-16; rel 3.3307e-16; pass |

#### B03_barge_scale2

Physical similarity: double every dimension and draft; density unchanged. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 240 | 240; abs 0; rel 0; pass | fail | 240; abs 0; rel 0; pass |
| displacement | kg | 2.4600e+05 | 2.4600e+05; abs 0; rel 0; pass | fail | 2.4600e+05; abs 0; rel 0; pass |
| lcb | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |
| tcb | m | 0 | 0; abs 0; rel —; pass | fail | -1.4901e-18; abs 1.4901e-18; rel —; pass |
| vcb | m | 1 | 1; abs 0; rel 0; pass | fail | 1; abs 0; rel 0; pass |
| waterplane_area | m^2 | 120 | 120; abs 0; rel 0; pass | fail | 120; abs 0; rel 0; pass |
| lcf | m | 0 | 0; abs 0; rel —; pass | fail | -3.5527e-17; abs 3.5527e-17; rel —; pass |
| tcf | m | 0 | 0; abs 0; rel —; pass | fail | -6.9849e-17; abs 6.9849e-17; rel —; pass |
| i_t | m^4 | 360 | 360; abs 0; rel 0; pass | fail | 360; abs 0; rel 0; pass |
| i_l | m^4 | 4000 | 4000; abs 0; rel 0; pass | fail | 4000; abs 4.5475e-13; rel 1.1369e-16; pass |
| bm_t | m | 1.5 | 1.5; abs 0; rel 0; pass | fail | 1.5; abs 0; rel 0; pass |
| bm_l | m | 16.66667 | 16.66667; abs 0; rel 0; pass | fail | 16.66667; abs 0; rel 0; pass |
| kb | m | 1 | 1; abs 0; rel 0; pass | fail | 1; abs 0; rel 0; pass |
| km_t | m | 2.5 | 2.5; abs 0; rel 0; pass | fail | 2.5; abs 0; rel 0; pass |
| km_l | m | 17.66667 | 17.66667; abs 0; rel 0; pass | fail | 17.66667; abs 0; rel 0; pass |
| gm_t | m | 0.9 | 0.9; abs 0; rel 0; pass | fail | 0.9; abs 0; rel 0; pass |
| gm_l | m | 16.06667 | 16.06667; abs 0; rel 0; pass | fail | 16.06667; abs 0; rel 0; pass |
| wetted_surface | m^2 | 224 | 224; abs 0; rel 0; pass | fail | 224; abs 0; rel 0; pass |
| gz | m | 0 | 0; abs 0; rel —; pass | fail | 1.4901e-18; abs 1.4901e-18; rel —; pass |
| longitudinal_arm | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |

#### B03_barge_translation

Translate barge in all three axes. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| displacement | kg | 30750 | 30750; abs 0; rel 0; pass | fail | 30750; abs 0; rel 0; pass |
| lcb | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |
| tcb | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |
| vcb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| waterplane_area | m^2 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| lcf | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |
| tcf | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |
| i_t | m^4 | 22.5 | 22.5; abs 0; rel 0; pass | fail | 22.5; abs 0; rel 0; pass |
| i_l | m^4 | 250 | 250; abs 0; rel 0; pass | fail | 250; abs 2.8422e-14; rel 1.1369e-16; pass |
| bm_t | m | 0.75 | 0.75; abs 0; rel 0; pass | fail | 0.75; abs 0; rel 0; pass |
| bm_l | m | 8.333333 | 8.333333; abs 0; rel 0; pass | fail | 8.333333; abs 0; rel 0; pass |
| kb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| km_t | m | 1.25 | 1.25; abs 0; rel 0; pass | fail | 1.25; abs 0; rel 0; pass |
| km_l | m | 8.833333 | 8.833333; abs 0; rel 0; pass | fail | 8.833333; abs 0; rel 0; pass |
| gm_t | m | 0.45 | 0.45; abs 0; rel 0; pass | fail | 0.45; abs 0; rel 0; pass |
| gm_l | m | 8.033333 | 8.033333; abs 0; rel 0; pass | fail | 8.033333; abs 0; rel 0; pass |
| wetted_surface | m^2 | 56 | 56; abs 0; rel 0; pass | fail | 56; abs 0; rel 0; pass |
| gz | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |
| longitudinal_arm | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |

#### B03_barge_unit_cm

Input stored in cm; convert to SI before solving. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| displacement | kg | 30750 | 30750; abs 0; rel 0; pass | fail | 30750; abs 0; rel 0; pass |
| lcb | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |
| tcb | m | 0 | 0; abs 0; rel —; pass | fail | -7.4506e-19; abs 7.4506e-19; rel —; pass |
| vcb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| waterplane_area | m^2 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| lcf | m | 0 | 0; abs 0; rel —; pass | fail | -1.7764e-17; abs 1.7764e-17; rel —; pass |
| tcf | m | 0 | 0; abs 0; rel —; pass | fail | -3.4925e-17; abs 3.4925e-17; rel —; pass |
| i_t | m^4 | 22.5 | 22.5; abs 0; rel 0; pass | fail | 22.5; abs 0; rel 0; pass |
| i_l | m^4 | 250 | 250; abs 0; rel 0; pass | fail | 250; abs 2.8422e-14; rel 1.1369e-16; pass |
| bm_t | m | 0.75 | 0.75; abs 0; rel 0; pass | fail | 0.75; abs 0; rel 0; pass |
| bm_l | m | 8.333333 | 8.333333; abs 0; rel 0; pass | fail | 8.333333; abs 0; rel 0; pass |
| kb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| km_t | m | 1.25 | 1.25; abs 0; rel 0; pass | fail | 1.25; abs 0; rel 0; pass |
| km_l | m | 8.833333 | 8.833333; abs 0; rel 0; pass | fail | 8.833333; abs 0; rel 0; pass |
| gm_t | m | 0.45 | 0.45; abs 0; rel 0; pass | fail | 0.45; abs 0; rel 0; pass |
| gm_l | m | 8.033333 | 8.033333; abs 0; rel 0; pass | fail | 8.033333; abs 0; rel 0; pass |
| wetted_surface | m^2 | 56 | 56; abs 0; rel 0; pass | fail | 56; abs 0; rel 0; pass |
| gz | m | 0 | 0; abs 0; rel —; pass | fail | 7.4506e-19; abs 7.4506e-19; rel —; pass |
| longitudinal_arm | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |

#### B03_barge_unit_ft

Input stored in ft; convert to SI before solving. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| displacement | kg | 30750 | 30750; abs 0; rel 0; pass | fail | 30750; abs 0; rel 0; pass |
| lcb | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |
| tcb | m | 0 | 7.2974e-17; abs 7.2974e-17; rel —; pass | fail | -7.4506e-19; abs 7.4506e-19; rel —; pass |
| vcb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| waterplane_area | m^2 | 30 | 30; abs 3.5527e-15; rel 1.1842e-16; pass | fail | 30; abs 0; rel 0; pass |
| lcf | m | 0 | -4.6259e-17; abs 4.6259e-17; rel —; pass | fail | -1.7764e-17; abs 1.7764e-17; rel —; pass |
| tcf | m | 0 | -2.9606e-17; abs 2.9606e-17; rel —; pass | fail | -3.4925e-17; abs 3.4925e-17; rel —; pass |
| i_t | m^4 | 22.5 | 22.5; abs 3.5527e-15; rel 1.5790e-16; pass | fail | 22.5; abs 0; rel 0; pass |
| i_l | m^4 | 250 | 250; abs 0; rel 0; pass | fail | 250; abs 2.8422e-14; rel 1.1369e-16; pass |
| bm_t | m | 0.75 | 0.75; abs 1.1102e-16; rel 1.4803e-16; pass | fail | 0.75; abs 0; rel 0; pass |
| bm_l | m | 8.333333 | 8.333333; abs 0; rel 0; pass | fail | 8.333333; abs 0; rel 0; pass |
| kb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| km_t | m | 1.25 | 1.25; abs 0; rel 0; pass | fail | 1.25; abs 0; rel 0; pass |
| km_l | m | 8.833333 | 8.833333; abs 0; rel 0; pass | fail | 8.833333; abs 0; rel 0; pass |
| gm_t | m | 0.45 | 0.45; abs 0; rel 0; pass | fail | 0.45; abs 0; rel 0; pass |
| gm_l | m | 8.033333 | 8.033333; abs 0; rel 0; pass | fail | 8.033333; abs 0; rel 0; pass |
| wetted_surface | m^2 | 56 | 56; abs 0; rel 0; pass | fail | 56; abs 0; rel 0; pass |
| gz | m | 0 | -7.2974e-17; abs 7.2974e-17; rel —; pass | fail | 7.4506e-19; abs 7.4506e-19; rel —; pass |
| longitudinal_arm | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |

#### B03_barge_unit_mm

Input stored in mm; convert to SI before solving. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| displacement | kg | 30750 | 30750; abs 0; rel 0; pass | fail | 30750; abs 0; rel 0; pass |
| lcb | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |
| tcb | m | 0 | 0; abs 0; rel —; pass | fail | -7.4506e-19; abs 7.4506e-19; rel —; pass |
| vcb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| waterplane_area | m^2 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| lcf | m | 0 | 0; abs 0; rel —; pass | fail | -1.7764e-17; abs 1.7764e-17; rel —; pass |
| tcf | m | 0 | 0; abs 0; rel —; pass | fail | -3.4925e-17; abs 3.4925e-17; rel —; pass |
| i_t | m^4 | 22.5 | 22.5; abs 0; rel 0; pass | fail | 22.5; abs 0; rel 0; pass |
| i_l | m^4 | 250 | 250; abs 0; rel 0; pass | fail | 250; abs 2.8422e-14; rel 1.1369e-16; pass |
| bm_t | m | 0.75 | 0.75; abs 0; rel 0; pass | fail | 0.75; abs 0; rel 0; pass |
| bm_l | m | 8.333333 | 8.333333; abs 0; rel 0; pass | fail | 8.333333; abs 0; rel 0; pass |
| kb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| km_t | m | 1.25 | 1.25; abs 0; rel 0; pass | fail | 1.25; abs 0; rel 0; pass |
| km_l | m | 8.833333 | 8.833333; abs 0; rel 0; pass | fail | 8.833333; abs 0; rel 0; pass |
| gm_t | m | 0.45 | 0.45; abs 0; rel 0; pass | fail | 0.45; abs 0; rel 0; pass |
| gm_l | m | 8.033333 | 8.033333; abs 0; rel 0; pass | fail | 8.033333; abs 0; rel 0; pass |
| wetted_surface | m^2 | 56 | 56; abs 0; rel 0; pass | fail | 56; abs 0; rel 0; pass |
| gz | m | 0 | 0; abs 0; rel —; pass | fail | 7.4506e-19; abs 7.4506e-19; rel —; pass |
| longitudinal_arm | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |

#### B03_barge_yaw90

Yaw upright barge by 90 degrees; interchange longitudinal and transverse moments. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| displacement | kg | 30750 | 30750; abs 0; rel 0; pass | fail | 30750; abs 0; rel 0; pass |
| lcb | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |
| tcb | m | 0 | 0; abs 0; rel —; pass | fail | 7.4506e-19; abs 7.4506e-19; rel —; pass |
| vcb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| waterplane_area | m^2 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| lcf | m | 0 | 0; abs 0; rel —; pass | fail | 3.8805e-17; abs 3.8805e-17; rel —; pass |
| tcf | m | 0 | 0; abs 0; rel —; pass | fail | -1.7764e-17; abs 1.7764e-17; rel —; pass |
| i_t | m^4 | 22.5 | 22.5; abs 0; rel 0; pass | fail | 22.5; abs 0; rel 0; pass |
| i_l | m^4 | 250 | 250; abs 0; rel 0; pass | fail | 250; abs 2.8422e-14; rel 1.1369e-16; pass |
| bm_t | m | 0.75 | 0.75; abs 0; rel 0; pass | fail | 0.75; abs 0; rel 0; pass |
| bm_l | m | 8.333333 | 8.333333; abs 0; rel 0; pass | fail | 8.333333; abs 0; rel 0; pass |
| kb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| km_t | m | 1.25 | 1.25; abs 0; rel 0; pass | fail | 1.25; abs 0; rel 0; pass |
| km_l | m | 8.833333 | 8.833333; abs 0; rel 0; pass | fail | 8.833333; abs 0; rel 0; pass |
| gm_t | m | 0.45 | 0.45; abs 0; rel 0; pass | fail | 0.45; abs 0; rel 0; pass |
| gm_l | m | 8.033333 | 8.033333; abs 0; rel 0; pass | fail | 8.033333; abs 0; rel 0; pass |
| wetted_surface | m^2 | 56 | 56; abs 0; rel 0; pass | fail | 56; abs 0; rel 0; pass |
| gz | m | 0 | 0; abs 0; rel —; pass | fail | -7.4506e-19; abs 7.4506e-19; rel —; pass |
| longitudinal_arm | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |

#### B03_ellipsoid_translation

Translate ellipsoid. Reference: Affine mapping of a spherical cap; closed-form volume, moments and waterplane. Wetted area only: tensor Gauss-Legendre quadrature (96 x 192).

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 22.06651 | 22.02313; abs 0.04337234; rel 0.001965528; pass | 22.02313; abs 0.04337252; rel 0.001965536; pass | 22.0665; abs 3.9470e-07; rel 1.7887e-08; pass |
| displacement | kg | 22618.17 | 22573.71; abs 44.45665; rel 0.001965528; pass | 22573.71; abs 44.45683; rel 0.001965536; pass | 22618.17; abs 4.0457e-04; rel 1.7887e-08; pass |
| lcb | m | -0.28139 | -0.2810684; abs 3.2158e-04; rel 0.001142826; pass | -0.2810684; abs 3.2158e-04; rel 0.001142817; pass | -0.2813898; abs 1.9161e-07; rel 6.8094e-07; pass |
| tcb | m | -0.1004695 | -0.1003513; abs 1.1819e-04; rel 0.001176328; pass | -0.1003513; abs 1.1818e-04; rel 0.001176325; pass | -0.1004696; abs 8.1482e-08; rel 8.1101e-07; pass |
| vcb | m | 0.7899236 | 0.7901659; abs 2.4227e-04; rel 3.0670e-04; pass | 0.7901659; abs 2.4228e-04; rel 3.0671e-04; pass | 0.7899236; abs 1.3883e-08; rel 1.7575e-08; pass |
| waterplane_area | m^2 | 20.55979 | 20.52823; abs 0.03155856; rel 0.001534966; pass | 20.52823; abs 0.03155867; rel 0.001534971; pass | 20.5598; abs 1.4559e-05; rel 7.0813e-07; pass |
| lcf | m | 0.3424509 | 0.3422872; abs 1.6367e-04; rel 4.7794e-04; pass | unsupported | 0.3424506; abs 2.9024e-07; rel 8.4754e-07; pass |
| tcf | m | 0.1222711 | 0.1222787; abs 7.5152e-06; rel 6.1463e-05; pass | unsupported | 0.1222712; abs 4.6520e-08; rel 3.8047e-07; pass |
| i_t | m^4 | 10.14827 | 10.11771; abs 0.03056696; rel 0.003012036; pass | 10.11771; abs 0.03056722; rel 0.003012061; pass | 8.115331; abs 2.032942; rel 0.2003239; fail |
| i_l | m^4 | 111.6927 | 111.3444; abs 0.3482452; rel 0.003117887; pass | 111.3444; abs 0.3482448; rel 0.003117884; pass | 111.6928; abs 8.4492e-05; rel 7.5647e-07; pass |
| bm_t | m | 0.4598949 | 0.4594126; abs 4.8223e-04; rel 0.001048568; pass | 0.4594126; abs 4.8224e-04; rel 0.001048586; pass | 0.3677669; abs 0.09212793; rel 0.2003239; fail |
| bm_l | m | 5.061639 | 5.055795; abs 0.005844313; rel 0.001154629; pass | 5.055795; abs 0.005844254; rel 0.001154617; pass | 5.061643; abs 3.9195e-06; rel 7.7436e-07; pass |
| kb | m | 0.7899236 | 0.7901659; abs 2.4227e-04; rel 3.0670e-04; pass | 0.7901659; abs 2.4228e-04; rel 3.0671e-04; pass | 0.7899236; abs 1.3883e-08; rel 1.7575e-08; pass |
| km_t | m | 1.249818 | 1.249578; abs 2.3996e-04; rel 1.9200e-04; pass | 1.249578; abs 2.3996e-04; rel 1.9200e-04; pass | 1.157691; abs 0.09212794; rel 0.07371306; fail |
| km_l | m | 5.851563 | 5.845961; abs 0.005602043; rel 9.5736e-04; pass | 5.845961; abs 0.005601979; rel 9.5735e-04; pass | 5.851567; abs 3.9056e-06; rel 6.6745e-07; pass |
| gm_t | m | 0.4498185 | 0.4495785; abs 2.3996e-04; rel 5.3346e-04; pass | 0.4495785; abs 2.3996e-04; rel 5.3347e-04; pass | 0.3576905; abs 0.09212794; rel 0.2048114; fail |
| gm_l | m | 5.051563 | 5.045961; abs 0.005602043; rel 0.001108972; pass | 5.045961; abs 0.005601979; rel 0.00110896; pass | 5.051567; abs 3.9056e-06; rel 7.7315e-07; pass |
| wetted_surface | m^2 | 38.90347 | 38.86284; abs 0.04063467; rel 0.0010445; pass | 38.86284; abs 0.04063467; rel 0.0010445; pass | 38.90346; abs 1.1446e-05; rel 2.9423e-07; pass |
| gz | m | 0.09617901 | 0.09611378; abs 6.5232e-05; rel 6.7823e-04; pass | 0.09611378; abs 6.5230e-05; rel 6.7822e-04; pass | 0.09617909; abs 7.6815e-08; rel 7.9866e-07; pass |
| longitudinal_arm | m | -0.2793953 | -0.2790878; abs 3.0745e-04; rel 0.001100415; pass | -0.2790878; abs 3.0745e-04; rel 0.001100404; pass | -0.2793951; abs 1.9294e-07; rel 6.9057e-07; pass |

#### B03_wedge_mirror_x

Mirror longitudinal axis and reverse face winding. Reference: Exact clipping of the analytic convex polyhedron by the waterplane; no mesh discretization.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 14.1184 | 14.1184; abs 1.7764e-15; rel 1.2582e-16; pass | 14.1184; abs 1.7764e-15; rel 1.2582e-16; pass | 14.1184; abs 3.5527e-15; rel 2.5164e-16; pass |
| displacement | kg | 14471.36 | 14471.36; abs 1.8190e-12; rel 1.2570e-16; pass | 14471.36; abs 1.8190e-12; rel 1.2570e-16; pass | 14471.36; abs 3.6380e-12; rel 2.5139e-16; pass |
| lcb | m | -1.458522 | -1.458522; abs 0; rel 0; pass | -1.458522; abs 2.2204e-16; rel 1.5224e-16; pass | -1.458522; abs 0; rel 0; pass |
| tcb | m | -0.05599375 | -0.05599375; abs 6.9389e-17; rel 1.2392e-15; pass | -0.05599375; abs 7.6328e-17; rel 1.3631e-15; pass | -0.05599375; abs 2.4980e-16; rel 4.4612e-15; pass |
| vcb | m | 0.4782181 | 0.4782181; abs 5.5511e-17; rel 1.1608e-16; pass | 0.4782181; abs 3.3307e-16; rel 6.9647e-16; pass | 0.4782181; abs 2.2204e-16; rel 4.6432e-16; pass |
| waterplane_area | m^2 | 15.15665 | 15.15665; abs 3.5527e-15; rel 2.3440e-16; pass | 15.15665; abs 1.7764e-15; rel 1.1720e-16; pass | 15.15665; abs 3.5527e-15; rel 2.3440e-16; pass |
| lcf | m | -1.666667 | -1.666667; abs 4.4409e-16; rel 2.6645e-16; pass | unsupported | -1.666667; abs 0; rel 0; pass |
| tcf | m | 0 | -3.2962e-17; abs 3.2962e-17; rel —; pass | unsupported | -2.0948e-16; abs 2.0948e-16; rel —; pass |
| i_t | m^4 | 5.798034 | 5.798034; abs 8.8818e-16; rel 1.5319e-16; pass | 5.798034; abs 0; rel 0; pass | 4.783607; abs 1.014428; rel 0.1749606; fail |
| i_l | m^4 | 84.30628 | 84.30628; abs 4.2633e-14; rel 5.0569e-16; pass | 84.30628; abs 4.2633e-14; rel 5.0569e-16; pass | 84.30628; abs 1.4211e-14; rel 1.6856e-16; pass |
| bm_t | m | 0.4106722 | 0.4106722; abs 1.1102e-16; rel 2.7034e-16; pass | 0.4106722; abs 5.5511e-17; rel 1.3517e-16; pass | 0.3388207; abs 0.07185146; rel 0.1749606; fail |
| bm_l | m | 5.971376 | 5.971376; abs 3.5527e-15; rel 5.9496e-16; pass | 5.971376; abs 1.7764e-15; rel 2.9748e-16; pass | 5.971376; abs 0; rel 0; pass |
| kb | m | 0.4782181 | 0.4782181; abs 5.5511e-17; rel 1.1608e-16; pass | 0.4782181; abs 3.3307e-16; rel 6.9647e-16; pass | 0.4782181; abs 2.2204e-16; rel 4.6432e-16; pass |
| km_t | m | 0.8888902 | 0.8888902; abs 0; rel 0; pass | 0.8888902; abs 4.4409e-16; rel 4.9960e-16; pass | 0.8170388; abs 0.07185146; rel 0.08083277; fail |
| km_l | m | 6.449594 | 6.449594; abs 3.5527e-15; rel 5.5084e-16; pass | 6.449594; abs 8.8818e-16; rel 1.3771e-16; pass | 6.449594; abs 8.8818e-16; rel 1.3771e-16; pass |
| gm_t | m | 0.08889023 | 0.08889023; abs 0; rel 0; pass | 0.08889023; abs 4.4409e-16; rel 4.9959e-15; pass | 0.01703878; abs 0.07185146; rel 0.8083166; fail |
| gm_l | m | 5.649594 | 5.649594; abs 3.5527e-15; rel 6.2884e-16; pass | 5.649594; abs 8.8818e-16; rel 1.5721e-16; pass | 5.649594; abs 8.8818e-16; rel 1.5721e-16; pass |
| wetted_surface | m^2 | 37.69479 | 37.69479; abs 0; rel 0; pass | 37.69479; abs 1.4211e-14; rel 3.7700e-16; pass | 37.69479; abs 0; rel 0; pass |
| gz | m | 0.01066543 | 0.01066543; abs 6.0715e-17; rel 5.6927e-15; pass | 0.01066543; abs 2.9490e-17; rel 2.7650e-15; pass | 0.01066543; abs 2.1164e-16; rel 1.9843e-14; pass |
| longitudinal_arm | m | 0.1966247 | 0.1966247; abs 0; rel 0; pass | 0.1966247; abs 2.2204e-16; rel 1.1293e-15; pass | 0.1966247; abs 0; rel 0; pass |

#### B03_wedge_mirror_y

Mirror transverse axis and reverse face winding. Reference: Exact clipping of the analytic convex polyhedron by the waterplane; no mesh discretization.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 14.1184 | 14.1184; abs 1.7764e-15; rel 1.2582e-16; pass | 14.1184; abs 1.7764e-15; rel 1.2582e-16; pass | 14.1184; abs 3.5527e-15; rel 2.5164e-16; pass |
| displacement | kg | 14471.36 | 14471.36; abs 1.8190e-12; rel 1.2570e-16; pass | 14471.36; abs 1.8190e-12; rel 1.2570e-16; pass | 14471.36; abs 3.6380e-12; rel 2.5139e-16; pass |
| lcb | m | -1.458522 | -1.458522; abs 0; rel 0; pass | -1.458522; abs 2.2204e-16; rel 1.5224e-16; pass | -1.458522; abs 0; rel 0; pass |
| tcb | m | -0.05599375 | -0.05599375; abs 6.9389e-17; rel 1.2392e-15; pass | -0.05599375; abs 6.2450e-17; rel 1.1153e-15; pass | -0.05599375; abs 2.0123e-16; rel 3.5938e-15; pass |
| vcb | m | 0.4782181 | 0.4782181; abs 5.5511e-17; rel 1.1608e-16; pass | 0.4782181; abs 2.2204e-16; rel 4.6432e-16; pass | 0.4782181; abs 1.1102e-16; rel 2.3216e-16; pass |
| waterplane_area | m^2 | 15.15665 | 15.15665; abs 3.5527e-15; rel 2.3440e-16; pass | 15.15665; abs 1.7764e-15; rel 1.1720e-16; pass | 15.15665; abs 1.7764e-15; rel 1.1720e-16; pass |
| lcf | m | -1.666667 | -1.666667; abs 4.4409e-16; rel 2.6645e-16; pass | unsupported | -1.666667; abs 0; rel 0; pass |
| tcf | m | 0 | -3.2962e-17; abs 3.2962e-17; rel —; pass | unsupported | -2.0948e-16; abs 2.0948e-16; rel —; pass |
| i_t | m^4 | 5.798034 | 5.798034; abs 8.8818e-16; rel 1.5319e-16; pass | 5.798034; abs 0; rel 0; pass | 4.783607; abs 1.014428; rel 0.1749606; fail |
| i_l | m^4 | 84.30628 | 84.30628; abs 4.2633e-14; rel 5.0569e-16; pass | 84.30628; abs 1.4211e-14; rel 1.6856e-16; pass | 84.30628; abs 4.2633e-14; rel 5.0569e-16; pass |
| bm_t | m | 0.4106722 | 0.4106722; abs 1.1102e-16; rel 2.7034e-16; pass | 0.4106722; abs 5.5511e-17; rel 1.3517e-16; pass | 0.3388207; abs 0.07185146; rel 0.1749606; fail |
| bm_l | m | 5.971376 | 5.971376; abs 3.5527e-15; rel 5.9496e-16; pass | 5.971376; abs 1.7764e-15; rel 2.9748e-16; pass | 5.971376; abs 4.4409e-15; rel 7.4370e-16; pass |
| kb | m | 0.4782181 | 0.4782181; abs 5.5511e-17; rel 1.1608e-16; pass | 0.4782181; abs 2.2204e-16; rel 4.6432e-16; pass | 0.4782181; abs 1.1102e-16; rel 2.3216e-16; pass |
| km_t | m | 0.8888902 | 0.8888902; abs 0; rel 0; pass | 0.8888902; abs 2.2204e-16; rel 2.4980e-16; pass | 0.8170388; abs 0.07185146; rel 0.08083277; fail |
| km_l | m | 6.449594 | 6.449594; abs 3.5527e-15; rel 5.5084e-16; pass | 6.449594; abs 8.8818e-16; rel 1.3771e-16; pass | 6.449594; abs 4.4409e-15; rel 6.8855e-16; pass |
| gm_t | m | 0.08889023 | 0.08889023; abs 0; rel 0; pass | 0.08889023; abs 2.2204e-16; rel 2.4980e-15; pass | 0.01703878; abs 0.07185146; rel 0.8083166; fail |
| gm_l | m | 5.649594 | 5.649594; abs 3.5527e-15; rel 6.2884e-16; pass | 5.649594; abs 8.8818e-16; rel 1.5721e-16; pass | 5.649594; abs 4.4409e-15; rel 7.8606e-16; pass |
| wetted_surface | m^2 | 37.69479 | 37.69479; abs 0; rel 0; pass | 37.69479; abs 1.4211e-14; rel 3.7700e-16; pass | 37.69479; abs 0; rel 0; pass |
| gz | m | 0.01066543 | 0.01066543; abs 6.0715e-17; rel 5.6927e-15; pass | 0.01066543; abs 3.1225e-17; rel 2.9277e-15; pass | 0.01066543; abs 1.7868e-16; rel 1.6753e-14; pass |
| longitudinal_arm | m | 0.1966247 | 0.1966247; abs 0; rel 0; pass | 0.1966247; abs 2.2204e-16; rel 1.1293e-15; pass | 0.1966247; abs 0; rel 0; pass |

#### B03_wedge_translation_tilted

Translate tilted wedge. Reference: Exact clipping of the analytic convex polyhedron by the waterplane; no mesh discretization.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 14.1184 | 14.1184; abs 1.7764e-15; rel 1.2582e-16; pass | 14.1184; abs 5.3291e-15; rel 3.7746e-16; pass | 14.1184; abs 8.8818e-15; rel 6.2909e-16; pass |
| displacement | kg | 14471.36 | 14471.36; abs 1.8190e-12; rel 1.2570e-16; pass | 14471.36; abs 5.4570e-12; rel 3.7709e-16; pass | 14471.36; abs 9.0949e-12; rel 6.2848e-16; pass |
| lcb | m | -1.458522 | -1.458522; abs 6.6613e-16; rel 4.5672e-16; pass | -1.458522; abs 1.1102e-15; rel 7.6120e-16; pass | -1.458522; abs 2.8866e-15; rel 1.9791e-15; pass |
| tcb | m | -0.05599375 | -0.05599375; abs 1.3878e-17; rel 2.4785e-16; pass | -0.05599375; abs 8.7430e-16; rel 1.5614e-14; pass | -0.05599375; abs 9.0206e-16; rel 1.6110e-14; pass |
| vcb | m | 0.4782181 | 0.4782181; abs 2.2204e-16; rel 4.6432e-16; pass | 0.4782181; abs 2.2204e-16; rel 4.6432e-16; pass | 0.4782181; abs 2.2204e-16; rel 4.6432e-16; pass |
| waterplane_area | m^2 | 15.15665 | 15.15665; abs 1.7764e-15; rel 1.1720e-16; pass | 15.15665; abs 1.7764e-15; rel 1.1720e-16; pass | 15.15665; abs 5.3291e-15; rel 3.5160e-16; pass |
| lcf | m | -1.666667 | -1.666667; abs 6.6613e-16; rel 3.9968e-16; pass | unsupported | -1.666667; abs 6.6613e-16; rel 3.9968e-16; pass |
| tcf | m | 0 | 1.7764e-15; abs 1.7764e-15; rel —; pass | unsupported | 8.8818e-16; abs 8.8818e-16; rel —; pass |
| i_t | m^4 | 5.798034 | 5.798034; abs 3.1086e-13; rel 5.3615e-14; pass | 5.798034; abs 1.0747e-13; rel 1.8536e-14; pass | 4.783607; abs 1.014428; rel 0.1749606; fail |
| i_l | m^4 | 84.30628 | 84.30628; abs 5.2580e-13; rel 6.2368e-15; pass | 84.30628; abs 6.3949e-13; rel 7.5853e-15; pass | 84.30628; abs 4.5475e-13; rel 5.3940e-15; pass |
| bm_t | m | 0.4106722 | 0.4106722; abs 2.1982e-14; rel 5.3528e-14; pass | 0.4106722; abs 7.4385e-15; rel 1.8113e-14; pass | 0.3388207; abs 0.07185146; rel 0.1749606; fail |
| bm_l | m | 5.971376 | 5.971376; abs 3.7303e-14; rel 6.2471e-15; pass | 5.971376; abs 4.2633e-14; rel 7.1395e-15; pass | 5.971376; abs 3.5527e-14; rel 5.9496e-15; pass |
| kb | m | 0.4782181 | 0.4782181; abs 2.2204e-16; rel 4.6432e-16; pass | 0.4782181; abs 2.2204e-16; rel 4.6432e-16; pass | 0.4782181; abs 2.2204e-16; rel 4.6432e-16; pass |
| km_t | m | 0.8888902 | 0.8888902; abs 2.2204e-14; rel 2.4980e-14; pass | 0.8888902; abs 7.2164e-15; rel 8.1185e-15; pass | 0.8170388; abs 0.07185146; rel 0.08083277; fail |
| km_l | m | 6.449594 | 6.449594; abs 3.6415e-14; rel 5.6461e-15; pass | 6.449594; abs 4.1744e-14; rel 6.4724e-15; pass | 6.449594; abs 3.4639e-14; rel 5.3707e-15; pass |
| gm_t | m | 0.08889023 | 0.08889023; abs 2.2204e-14; rel 2.4980e-13; pass | 0.08889023; abs 7.2164e-15; rel 8.1184e-14; pass | 0.01703878; abs 0.07185146; rel 0.8083166; fail |
| gm_l | m | 5.649594 | 5.649594; abs 3.6415e-14; rel 6.4457e-15; pass | 5.649594; abs 4.1744e-14; rel 7.3889e-15; pass | 5.649594; abs 3.4639e-14; rel 6.1312e-15; pass |
| wetted_surface | m^2 | 37.69479 | 37.69479; abs 7.1054e-15; rel 1.8850e-16; pass | 37.69479; abs 2.1316e-14; rel 5.6550e-16; pass | 37.69479; abs 7.1054e-15; rel 1.8850e-16; pass |
| gz | m | 0.01066543 | 0.01066543; abs 4.5103e-17; rel 4.2289e-15; pass | 0.01066543; abs 8.2920e-16; rel 7.7746e-14; pass | 0.01066543; abs 9.2634e-16; rel 8.6855e-14; pass |
| longitudinal_arm | m | 0.1966247 | 0.1966247; abs 6.6613e-16; rel 3.3878e-15; pass | 0.1966247; abs 1.1102e-15; rel 5.6464e-15; pass | 0.1966247; abs 2.8866e-15; rel 1.4681e-14; pass |

#### B03_wedge_yaw180

Reverse both horizontal axes by 180 degree yaw. Reference: Exact clipping of the analytic convex polyhedron by the waterplane; no mesh discretization.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 14.1184 | 14.1184; abs 1.7764e-15; rel 1.2582e-16; pass | 14.1184; abs 1.7764e-15; rel 1.2582e-16; pass | 14.1184; abs 0; rel 0; pass |
| displacement | kg | 14471.36 | 14471.36; abs 1.8190e-12; rel 1.2570e-16; pass | 14471.36; abs 1.8190e-12; rel 1.2570e-16; pass | 14471.36; abs 0; rel 0; pass |
| lcb | m | -1.458522 | -1.458522; abs 2.2204e-16; rel 1.5224e-16; pass | -1.458522; abs 2.2204e-16; rel 1.5224e-16; pass | -1.458522; abs 6.6613e-16; rel 4.5672e-16; pass |
| tcb | m | -0.05599375 | -0.05599375; abs 6.9389e-17; rel 1.2392e-15; pass | -0.05599375; abs 2.7756e-17; rel 4.9569e-16; pass | -0.05599375; abs 6.2450e-17; rel 1.1153e-15; pass |
| vcb | m | 0.4782181 | 0.4782181; abs 5.5511e-17; rel 1.1608e-16; pass | 0.4782181; abs 1.1102e-16; rel 2.3216e-16; pass | 0.4782181; abs 1.1102e-16; rel 2.3216e-16; pass |
| waterplane_area | m^2 | 15.15665 | 15.15665; abs 1.7764e-15; rel 1.1720e-16; pass | 15.15665; abs 1.7764e-15; rel 1.1720e-16; pass | 15.15665; abs 1.7764e-15; rel 1.1720e-16; pass |
| lcf | m | -1.666667 | -1.666667; abs 2.2204e-16; rel 1.3323e-16; pass | unsupported | -1.666667; abs 4.4409e-16; rel 2.6645e-16; pass |
| tcf | m | 0 | -4.7612e-17; abs 4.7612e-17; rel —; pass | unsupported | -2.6633e-16; abs 2.6633e-16; rel —; pass |
| i_t | m^4 | 5.798034 | 5.798034; abs 8.8818e-16; rel 1.5319e-16; pass | 5.798034; abs 2.6645e-15; rel 4.5956e-16; pass | 4.783607; abs 1.014428; rel 0.1749606; fail |
| i_l | m^4 | 84.30628 | 84.30628; abs 1.4211e-14; rel 1.6856e-16; pass | 84.30628; abs 4.2633e-14; rel 5.0569e-16; pass | 84.30628; abs 1.4211e-14; rel 1.6856e-16; pass |
| bm_t | m | 0.4106722 | 0.4106722; abs 1.1102e-16; rel 2.7034e-16; pass | 0.4106722; abs 2.2204e-16; rel 5.4069e-16; pass | 0.3388207; abs 0.07185146; rel 0.1749606; fail |
| bm_l | m | 5.971376 | 5.971376; abs 1.7764e-15; rel 2.9748e-16; pass | 5.971376; abs 2.6645e-15; rel 4.4622e-16; pass | 5.971376; abs 8.8818e-16; rel 1.4874e-16; pass |
| kb | m | 0.4782181 | 0.4782181; abs 5.5511e-17; rel 1.1608e-16; pass | 0.4782181; abs 1.1102e-16; rel 2.3216e-16; pass | 0.4782181; abs 1.1102e-16; rel 2.3216e-16; pass |
| km_t | m | 0.8888902 | 0.8888902; abs 0; rel 0; pass | 0.8888902; abs 1.1102e-16; rel 1.2490e-16; pass | 0.8170388; abs 0.07185146; rel 0.08083277; fail |
| km_l | m | 6.449594 | 6.449594; abs 1.7764e-15; rel 2.7542e-16; pass | 6.449594; abs 2.6645e-15; rel 4.1313e-16; pass | 6.449594; abs 8.8818e-16; rel 1.3771e-16; pass |
| gm_t | m | 0.08889023 | 0.08889023; abs 0; rel 0; pass | 0.08889023; abs 1.1102e-16; rel 1.2490e-15; pass | 0.01703878; abs 0.07185146; rel 0.8083166; fail |
| gm_l | m | 5.649594 | 5.649594; abs 1.7764e-15; rel 3.1442e-16; pass | 5.649594; abs 2.6645e-15; rel 4.7163e-16; pass | 5.649594; abs 8.8818e-16; rel 1.5721e-16; pass |
| wetted_surface | m^2 | 37.69479 | 37.69479; abs 0; rel 0; pass | 37.69479; abs 1.4211e-14; rel 3.7700e-16; pass | 37.69479; abs 7.1054e-15; rel 1.8850e-16; pass |
| gz | m | 0.01066543 | 0.01066543; abs 6.0715e-17; rel 5.6927e-15; pass | 0.01066543; abs 1.2143e-17; rel 1.1385e-15; pass | 0.01066543; abs 7.8063e-17; rel 7.3192e-15; pass |
| longitudinal_arm | m | 0.1966247 | 0.1966247; abs 2.2204e-16; rel 1.1293e-15; pass | 0.1966247; abs 2.2204e-16; rel 1.1293e-15; pass | 0.1966247; abs 6.6613e-16; rel 3.3878e-15; pass |

#### B03_wedge_yaw37

Arbitrary yaw of upright wedge; compare coordinate-independent quantities. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 15 | 15; abs 1.7764e-15; rel 1.1842e-16; pass | fail | 15; abs 0; rel 0; pass |
| displacement | kg | 15375 | 15375; abs 1.8190e-12; rel 1.1831e-16; pass | fail | 15375; abs 0; rel 0; pass |
| lcb | m | -1.666667 | -1.666667; abs 2.2204e-16; rel 1.3323e-16; pass | fail | -1.666667; abs 2.2204e-16; rel 1.3323e-16; pass |
| tcb | m | 0 | -6.4741e-17; abs 6.4741e-17; rel —; pass | fail | 6.7880e-17; abs 6.7880e-17; rel —; pass |
| vcb | m | 0.5 | 0.5; abs 1.1102e-16; rel 2.2204e-16; pass | fail | 0.5; abs 1.1102e-16; rel 2.2204e-16; pass |
| waterplane_area | m^2 | 15 | 15; abs 0; rel 0; pass | fail | 15; abs 7.1054e-15; rel 4.7370e-16; pass |
| lcf | m | -1.666667 | -1.666667; abs 4.4409e-16; rel 2.6645e-16; pass | fail | -1.666667; abs 1.7764e-15; rel 1.0658e-15; pass |
| tcf | m | 0 | 4.6282e-17; abs 4.6282e-17; rel —; pass | fail | 2.1959e-15; abs 2.1959e-15; rel —; pass |
| kb | m | 0.5 | 0.5; abs 1.1102e-16; rel 2.2204e-16; pass | fail | 0.5; abs 1.1102e-16; rel 2.2204e-16; pass |
| wetted_surface | m^2 | 38.22375 | 38.22375; abs 0; rel 0; pass | fail | 38.22375; abs 0; rel 0; pass |
| gz | m | 0 | 6.4741e-17; abs 6.4741e-17; rel —; pass | fail | -6.7880e-17; abs 6.7880e-17; rel —; pass |
| longitudinal_arm | m | -1.666667 | -1.666667; abs 2.2204e-16; rel 1.3323e-16; pass | fail | -1.666667; abs 2.2204e-16; rel 1.3323e-16; pass |

#### B03_wedge_yaw37_normalized

Arbitrary yaw and translation normalized to canonical frame by the adapter. Reference: Exact clipping of the analytic convex polyhedron by the waterplane; no mesh discretization.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 14.1184 | 14.1184; abs 1.7764e-15; rel 1.2582e-16; pass | 14.1184; abs 1.7764e-15; rel 1.2582e-16; pass | 14.1184; abs 1.7764e-15; rel 1.2582e-16; pass |
| displacement | kg | 14471.36 | 14471.36; abs 1.8190e-12; rel 1.2570e-16; pass | 14471.36; abs 1.8190e-12; rel 1.2570e-16; pass | 14471.36; abs 1.8190e-12; rel 1.2570e-16; pass |
| lcb | m | -1.458522 | -1.458522; abs 2.2204e-16; rel 1.5224e-16; pass | -1.458522; abs 0; rel 0; pass | -1.458522; abs 6.6613e-16; rel 4.5672e-16; pass |
| tcb | m | -0.05599375 | -0.05599375; abs 3.4694e-17; rel 6.1961e-16; pass | -0.05599375; abs 6.9389e-18; rel 1.2392e-16; pass | -0.05599375; abs 6.9389e-18; rel 1.2392e-16; pass |
| vcb | m | 0.4782181 | 0.4782181; abs 5.5511e-17; rel 1.1608e-16; pass | 0.4782181; abs 1.1102e-16; rel 2.3216e-16; pass | 0.4782181; abs 1.1102e-16; rel 2.3216e-16; pass |
| waterplane_area | m^2 | 15.15665 | 15.15665; abs 3.5527e-15; rel 2.3440e-16; pass | 15.15665; abs 1.7764e-15; rel 1.1720e-16; pass | 15.15665; abs 1.7764e-15; rel 1.1720e-16; pass |
| lcf | m | -1.666667 | -1.666667; abs 2.2204e-16; rel 1.3323e-16; pass | unsupported | -1.666667; abs 8.8818e-16; rel 5.3291e-16; pass |
| tcf | m | 0 | -4.0287e-17; abs 4.0287e-17; rel —; pass | unsupported | -1.0531e-17; abs 1.0531e-17; rel —; pass |
| i_t | m^4 | 5.798034 | 5.798034; abs 1.7764e-15; rel 3.0637e-16; pass | 5.798034; abs 0; rel 0; pass | 4.783607; abs 1.014428; rel 0.1749606; fail |
| i_l | m^4 | 84.30628 | 84.30628; abs 1.4211e-14; rel 1.6856e-16; pass | 84.30628; abs 1.4211e-14; rel 1.6856e-16; pass | 84.30628; abs 1.4211e-14; rel 1.6856e-16; pass |
| bm_t | m | 0.4106722 | 0.4106722; abs 1.6653e-16; rel 4.0551e-16; pass | 0.4106722; abs 5.5511e-17; rel 1.3517e-16; pass | 0.3388207; abs 0.07185146; rel 0.1749606; fail |
| bm_l | m | 5.971376 | 5.971376; abs 1.7764e-15; rel 2.9748e-16; pass | 5.971376; abs 1.7764e-15; rel 2.9748e-16; pass | 5.971376; abs 0; rel 0; pass |
| kb | m | 0.4782181 | 0.4782181; abs 5.5511e-17; rel 1.1608e-16; pass | 0.4782181; abs 1.1102e-16; rel 2.3216e-16; pass | 0.4782181; abs 1.1102e-16; rel 2.3216e-16; pass |
| km_t | m | 0.8888902 | 0.8888902; abs 1.1102e-16; rel 1.2490e-16; pass | 0.8888902; abs 2.2204e-16; rel 2.4980e-16; pass | 0.8170388; abs 0.07185146; rel 0.08083277; fail |
| km_l | m | 6.449594 | 6.449594; abs 1.7764e-15; rel 2.7542e-16; pass | 6.449594; abs 1.7764e-15; rel 2.7542e-16; pass | 6.449594; abs 0; rel 0; pass |
| gm_t | m | 0.08889023 | 0.08889023; abs 1.1102e-16; rel 1.2490e-15; pass | 0.08889023; abs 2.2204e-16; rel 2.4980e-15; pass | 0.01703878; abs 0.07185146; rel 0.8083166; fail |
| gm_l | m | 5.649594 | 5.649594; abs 1.7764e-15; rel 3.1442e-16; pass | 5.649594; abs 1.7764e-15; rel 3.1442e-16; pass | 5.649594; abs 0; rel 0; pass |
| wetted_surface | m^2 | 37.69479 | 37.69479; abs 0; rel 0; pass | 37.69479; abs 1.4211e-14; rel 3.7700e-16; pass | 37.69479; abs 0; rel 0; pass |
| gz | m | 0.01066543 | 0.01066543; abs 2.6021e-17; rel 2.4397e-15; pass | 0.01066543; abs 8.6736e-18; rel 8.1325e-16; pass | 0.01066543; abs 2.2551e-17; rel 2.1144e-15; pass |
| longitudinal_arm | m | 0.1966247 | 0.1966247; abs 2.2204e-16; rel 1.1293e-15; pass | 0.1966247; abs 0; rel 0; pass | 0.1966247; abs 6.6613e-16; rel 3.3878e-15; pass |

### B04

#### B04_barge_level_1

Planar barge refinement with 1 divisions per edge. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 0; rel 0; pass | 30; abs 7.1054e-15; rel 2.3685e-16; pass | 30; abs 0; rel 0; pass |
| displacement | kg | 30750 | 30750; abs 0; rel 0; pass | 30750; abs 7.2760e-12; rel 2.3662e-16; pass | 30750; abs 0; rel 0; pass |
| lcb | m | 0 | 0; abs 0; rel —; pass | 0; abs 0; rel —; pass | 0; abs 0; rel —; pass |
| tcb | m | 0 | 0; abs 0; rel —; pass | 0; abs 0; rel —; pass | -7.4506e-19; abs 7.4506e-19; rel —; pass |
| vcb | m | 0.5 | 0.5; abs 0; rel 0; pass | 0.5; abs 0; rel 0; pass | 0.5; abs 0; rel 0; pass |
| waterplane_area | m^2 | 30 | 30; abs 0; rel 0; pass | 30; abs 0; rel 0; pass | 30; abs 0; rel 0; pass |
| lcf | m | 0 | 0; abs 0; rel —; pass | 0; abs 0; rel —; pass | -1.7764e-17; abs 1.7764e-17; rel —; pass |
| tcf | m | 0 | 0; abs 0; rel —; pass | unsupported | -3.4925e-17; abs 3.4925e-17; rel —; pass |
| i_t | m^4 | 22.5 | 22.5; abs 0; rel 0; pass | 22.5; abs 0; rel 0; pass | 22.5; abs 0; rel 0; pass |
| i_l | m^4 | 250 | 250; abs 0; rel 0; pass | 250; abs 2.8422e-14; rel 1.1369e-16; pass | 250; abs 2.8422e-14; rel 1.1369e-16; pass |
| bm_t | m | 0.75 | 0.75; abs 0; rel 0; pass | 0.75; abs 2.2204e-16; rel 2.9606e-16; pass | 0.75; abs 0; rel 0; pass |
| bm_l | m | 8.333333 | 8.333333; abs 0; rel 0; pass | 8.333333; abs 1.7764e-15; rel 2.1316e-16; pass | 8.333333; abs 0; rel 0; pass |
| kb | m | 0.5 | 0.5; abs 0; rel 0; pass | 0.5; abs 0; rel 0; pass | 0.5; abs 0; rel 0; pass |
| km_t | m | 1.25 | 1.25; abs 0; rel 0; pass | 1.25; abs 2.2204e-16; rel 1.7764e-16; pass | 1.25; abs 0; rel 0; pass |
| km_l | m | 8.833333 | 8.833333; abs 0; rel 0; pass | 8.833333; abs 1.7764e-15; rel 2.0110e-16; pass | 8.833333; abs 0; rel 0; pass |
| gm_t | m | 0.45 | 0.45; abs 0; rel 0; pass | 0.45; abs 2.2204e-16; rel 4.9343e-16; pass | 0.45; abs 0; rel 0; pass |
| gm_l | m | 8.033333 | 8.033333; abs 0; rel 0; pass | 8.033333; abs 1.7764e-15; rel 2.2112e-16; pass | 8.033333; abs 0; rel 0; pass |
| wetted_surface | m^2 | 56 | 56; abs 0; rel 0; pass | 56; abs 0; rel 0; pass | 56; abs 0; rel 0; pass |
| gz | m | 0 | 0; abs 0; rel —; pass | 0; abs 0; rel —; pass | 7.4506e-19; abs 7.4506e-19; rel —; pass |
| longitudinal_arm | m | 0 | 0; abs 0; rel —; pass | 0; abs 0; rel —; pass | 0; abs 0; rel —; pass |

#### B04_barge_level_2

Planar barge refinement with 2 divisions per edge. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| displacement | kg | 30750 | 30750; abs 0; rel 0; pass | fail | 30750; abs 0; rel 0; pass |
| lcb | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |
| tcb | m | 0 | 0; abs 0; rel —; pass | fail | -7.4506e-19; abs 7.4506e-19; rel —; pass |
| vcb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| waterplane_area | m^2 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| lcf | m | 0 | 0; abs 0; rel —; pass | fail | -1.7764e-17; abs 1.7764e-17; rel —; pass |
| tcf | m | 0 | 0; abs 0; rel —; pass | fail | -3.4925e-17; abs 3.4925e-17; rel —; pass |
| i_t | m^4 | 22.5 | 22.5; abs 0; rel 0; pass | fail | 22.5; abs 0; rel 0; pass |
| i_l | m^4 | 250 | 250; abs 0; rel 0; pass | fail | 250; abs 2.8422e-14; rel 1.1369e-16; pass |
| bm_t | m | 0.75 | 0.75; abs 0; rel 0; pass | fail | 0.75; abs 0; rel 0; pass |
| bm_l | m | 8.333333 | 8.333333; abs 0; rel 0; pass | fail | 8.333333; abs 0; rel 0; pass |
| kb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| km_t | m | 1.25 | 1.25; abs 0; rel 0; pass | fail | 1.25; abs 0; rel 0; pass |
| km_l | m | 8.833333 | 8.833333; abs 0; rel 0; pass | fail | 8.833333; abs 0; rel 0; pass |
| gm_t | m | 0.45 | 0.45; abs 0; rel 0; pass | fail | 0.45; abs 0; rel 0; pass |
| gm_l | m | 8.033333 | 8.033333; abs 0; rel 0; pass | fail | 8.033333; abs 0; rel 0; pass |
| wetted_surface | m^2 | 56 | 56; abs 0; rel 0; pass | fail | 56; abs 0; rel 0; pass |
| gz | m | 0 | 0; abs 0; rel —; pass | fail | 7.4506e-19; abs 7.4506e-19; rel —; pass |
| longitudinal_arm | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |

#### B04_barge_level_4

Planar barge refinement with 4 divisions per edge. Reference: Elementary closed-form upright hydrostatics.

Clean-room mesh: **pass**; NavalToolbox: **fail (rejected)**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| displacement | kg | 30750 | 30750; abs 0; rel 0; pass | fail | 30750; abs 0; rel 0; pass |
| lcb | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |
| tcb | m | 0 | 0; abs 0; rel —; pass | fail | -7.4506e-19; abs 7.4506e-19; rel —; pass |
| vcb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| waterplane_area | m^2 | 30 | 30; abs 0; rel 0; pass | fail | 30; abs 0; rel 0; pass |
| lcf | m | 0 | 0; abs 0; rel —; pass | fail | -1.7764e-17; abs 1.7764e-17; rel —; pass |
| tcf | m | 0 | 0; abs 0; rel —; pass | fail | -3.4925e-17; abs 3.4925e-17; rel —; pass |
| i_t | m^4 | 22.5 | 22.5; abs 0; rel 0; pass | fail | 22.5; abs 0; rel 0; pass |
| i_l | m^4 | 250 | 250; abs 0; rel 0; pass | fail | 250; abs 2.8422e-14; rel 1.1369e-16; pass |
| bm_t | m | 0.75 | 0.75; abs 0; rel 0; pass | fail | 0.75; abs 0; rel 0; pass |
| bm_l | m | 8.333333 | 8.333333; abs 0; rel 0; pass | fail | 8.333333; abs 0; rel 0; pass |
| kb | m | 0.5 | 0.5; abs 0; rel 0; pass | fail | 0.5; abs 0; rel 0; pass |
| km_t | m | 1.25 | 1.25; abs 0; rel 0; pass | fail | 1.25; abs 0; rel 0; pass |
| km_l | m | 8.833333 | 8.833333; abs 0; rel 0; pass | fail | 8.833333; abs 0; rel 0; pass |
| gm_t | m | 0.45 | 0.45; abs 0; rel 0; pass | fail | 0.45; abs 0; rel 0; pass |
| gm_l | m | 8.033333 | 8.033333; abs 0; rel 0; pass | fail | 8.033333; abs 0; rel 0; pass |
| wetted_surface | m^2 | 56 | 56; abs 0; rel 0; pass | fail | 56; abs 0; rel 0; pass |
| gz | m | 0 | 0; abs 0; rel —; pass | fail | 7.4506e-19; abs 7.4506e-19; rel —; pass |
| longitudinal_arm | m | 0 | 0; abs 0; rel —; pass | fail | 0; abs 0; rel —; pass |

#### B04_ellipsoid_level_1

Icosphere refinement level 1, ellipsoid at 1.3 m draft. Reference: Affine mapping of a spherical cap; closed-form volume, moments and waterplane. Wetted area only: tensor Gauss-Legendre quadrature (96 x 192).

Clean-room mesh: **fail**; NavalToolbox: **fail**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 22.56449 | 14.37316; abs 8.191328; rel 0.3630185; fail | 14.37316; abs 8.191328; rel 0.3630185; fail | 22.56449; abs 2.5139e-06; rel 1.1141e-07; pass |
| displacement | kg | 23128.6 | 14732.49; abs 8396.111; rel 0.3630185; fail | 14732.49; abs 8396.111; rel 0.3630185; fail | 23128.6; abs 0.002576758; rel 1.1141e-07; pass |
| lcb | m | 0 | -1.5543e-16; abs 1.5543e-16; rel —; pass | -2.1725e-17; abs 2.1725e-17; rel —; pass | -3.5705e-15; abs 3.5705e-15; rel —; pass |
| tcb | m | 0 | 7.7243e-18; abs 7.7243e-18; rel —; pass | 9.6553e-18; abs 9.6553e-18; rel —; pass | 7.4183e-08; abs 7.4183e-08; rel —; pass |
| vcb | m | 0.7838235 | 0.8388084; abs 0.05498488; rel 0.07014956; fail | 0.8388084; abs 0.05498488; rel 0.07014956; fail | 0.7838235; abs 4.5237e-08; rel 5.7713e-08; pass |
| waterplane_area | m^2 | 21.44137 | 14.405; abs 7.036367; rel 0.3281678; fail | 14.405; abs 7.036367; rel 0.3281678; fail | 21.44135; abs 1.7867e-05; rel 8.3329e-07; pass |
| lcf | m | 0 | -6.1658e-17; abs 6.1658e-17; rel —; pass | 0; abs 0; rel —; pass | 2.2488e-13; abs 2.2488e-13; rel —; pass |
| tcf | m | 0 | -1.7341e-17; abs 1.7341e-17; rel —; pass | unsupported | 7.3960e-07; abs 7.3960e-07; rel —; pass |
| i_t | m^4 | 10.9753 | 4.642854; abs 6.332447; rel 0.5769725; fail | 4.642854; abs 6.332448; rel 0.5769725; fail | 10.9753; abs 3.3031e-07; rel 3.0095e-08; pass |
| i_l | m^4 | 121.9478 | 58.97417; abs 62.97362; rel 0.5163982; fail | 58.97417; abs 62.97363; rel 0.5163982; fail | 121.9477; abs 1.3427e-04; rel 1.1010e-06; pass |
| bm_t | m | 0.4863971 | 0.3230225; abs 0.1633746; rel 0.3358873; fail | 0.3230224; abs 0.1633746; rel 0.3358873; fail | 0.4863971; abs 3.9551e-08; rel 8.1315e-08; pass |
| bm_l | m | 5.404412 | 4.103076; abs 1.301336; rel 0.2407914; fail | 4.103075; abs 1.301336; rel 0.2407915; fail | 5.404406; abs 5.3483e-06; rel 9.8962e-07; pass |
| kb | m | 0.7838235 | 0.8388084; abs 0.05498488; rel 0.07014956; fail | 0.8388084; abs 0.05498488; rel 0.07014956; fail | 0.7838235; abs 4.5237e-08; rel 5.7713e-08; pass |
| km_t | m | 1.270221 | 1.161831; abs 0.1083897; rel 0.08533142; fail | 1.161831; abs 0.1083897; rel 0.08533143; fail | 1.270221; abs 5.6856e-09; rel 4.4761e-09; pass |
| km_l | m | 6.188235 | 4.941884; abs 1.246351; rel 0.2014066; fail | 4.941884; abs 1.246351; rel 0.2014066; fail | 6.18823; abs 5.3935e-06; rel 8.7158e-07; pass |
| gm_t | m | 0.4702206 | 0.3618309; abs 0.1083897; rel 0.2305083; fail | 0.3618309; abs 0.1083897; rel 0.2305083; fail | 0.4702206; abs 5.6856e-09; rel 1.2091e-08; pass |
| gm_l | m | 5.388235 | 4.141884; abs 1.246351; rel 0.2313097; fail | 4.141884; abs 1.246351; rel 0.2313098; fail | 5.38823; abs 5.3935e-06; rel 1.0010e-06; pass |
| wetted_surface | m^2 | 38.86395 | 30.95568; abs 7.908271; rel 0.203486; fail | 30.95568; abs 7.908272; rel 0.203486; fail | 38.86394; abs 8.2405e-06; rel 2.1203e-07; pass |
| gz | m | 0 | -7.7243e-18; abs 7.7243e-18; rel —; pass | -9.6553e-18; abs 9.6553e-18; rel —; pass | -7.4183e-08; abs 7.4183e-08; rel —; pass |
| longitudinal_arm | m | 0 | -1.5543e-16; abs 1.5543e-16; rel —; pass | -2.1725e-17; abs 2.1725e-17; rel —; pass | -3.5705e-15; abs 3.5705e-15; rel —; pass |

#### B04_ellipsoid_level_2

Icosphere refinement level 2, ellipsoid at 1.3 m draft. Reference: Affine mapping of a spherical cap; closed-form volume, moments and waterplane. Wetted area only: tensor Gauss-Legendre quadrature (96 x 192).

Clean-room mesh: **fail**; NavalToolbox: **fail**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 22.56449 | 19.96211; abs 2.602377; rel 0.1153306; fail | 19.96211; abs 2.602376; rel 0.1153306; fail | 22.56449; abs 2.5139e-06; rel 1.1141e-07; pass |
| displacement | kg | 23128.6 | 20461.17; abs 2667.436; rel 0.1153306; fail | 20461.17; abs 2667.436; rel 0.1153306; fail | 23128.6; abs 0.002576758; rel 1.1141e-07; pass |
| lcb | m | 0 | 2.2023e-17; abs 2.2023e-17; rel —; pass | 1.5138e-16; abs 1.5138e-16; rel —; pass | -3.5705e-15; abs 3.5705e-15; rel —; pass |
| tcb | m | 0 | 7.7901e-18; abs 7.7901e-18; rel —; pass | 3.8932e-17; abs 3.8932e-17; rel —; pass | 7.4183e-08; abs 7.4183e-08; rel —; pass |
| vcb | m | 0.7838235 | 0.7996123; abs 0.01578877; rel 0.02014327; fail | 0.7996123; abs 0.01578877; rel 0.02014327; fail | 0.7838235; abs 4.5237e-08; rel 5.7713e-08; pass |
| waterplane_area | m^2 | 21.44137 | 19.37601; abs 2.065358; rel 0.09632584; fail | 19.37601; abs 2.065358; rel 0.09632585; fail | 21.44135; abs 1.7867e-05; rel 8.3329e-07; pass |
| lcf | m | 0 | -7.8786e-17; abs 7.8786e-17; rel —; pass | 0; abs 0; rel —; pass | 2.2488e-13; abs 2.2488e-13; rel —; pass |
| tcf | m | 0 | 5.1748e-17; abs 5.1748e-17; rel —; pass | unsupported | 7.3960e-07; abs 7.3960e-07; rel —; pass |
| i_t | m^4 | 10.9753 | 8.833074; abs 2.142227; rel 0.1951862; fail | 8.833074; abs 2.142227; rel 0.1951862; fail | 10.9753; abs 3.3031e-07; rel 3.0095e-08; pass |
| i_l | m^4 | 121.9478 | 101.2358; abs 20.71199; rel 0.1698431; fail | 101.2358; abs 20.712; rel 0.1698432; fail | 121.9477; abs 1.3427e-04; rel 1.1010e-06; pass |
| bm_t | m | 0.4863971 | 0.4424919; abs 0.04390511; rel 0.09026599; fail | 0.442492; abs 0.0439051; rel 0.09026597; fail | 0.4863971; abs 3.9551e-08; rel 8.1315e-08; pass |
| bm_l | m | 5.404412 | 5.071397; abs 0.3330148; rel 0.06161907; fail | 5.071397; abs 0.3330151; rel 0.06161912; fail | 5.404406; abs 5.3483e-06; rel 9.8962e-07; pass |
| kb | m | 0.7838235 | 0.7996123; abs 0.01578877; rel 0.02014327; fail | 0.7996123; abs 0.01578877; rel 0.02014327; fail | 0.7838235; abs 4.5237e-08; rel 5.7713e-08; pass |
| km_t | m | 1.270221 | 1.242104; abs 0.02811634; rel 0.022135; fail | 1.242104; abs 0.02811633; rel 0.022135; fail | 1.270221; abs 5.6856e-09; rel 4.4761e-09; pass |
| km_l | m | 6.188235 | 5.871009; abs 0.3172261; rel 0.05126277; fail | 5.871009; abs 0.3172264; rel 0.05126281; fail | 6.18823; abs 5.3935e-06; rel 8.7158e-07; pass |
| gm_t | m | 0.4702206 | 0.4421043; abs 0.02811634; rel 0.05979393; fail | 0.4421043; abs 0.02811633; rel 0.05979391; fail | 0.4702206; abs 5.6856e-09; rel 1.2091e-08; pass |
| gm_l | m | 5.388235 | 5.071009; abs 0.3172261; rel 0.05887383; fail | 5.071009; abs 0.3172264; rel 0.05887389; fail | 5.38823; abs 5.3935e-06; rel 1.0010e-06; pass |
| wetted_surface | m^2 | 38.86395 | 36.51811; abs 2.345841; rel 0.06036033; fail | 36.51811; abs 2.345841; rel 0.06036032; fail | 38.86394; abs 8.2405e-06; rel 2.1203e-07; pass |
| gz | m | 0 | -7.7901e-18; abs 7.7901e-18; rel —; pass | -3.8932e-17; abs 3.8932e-17; rel —; pass | -7.4183e-08; abs 7.4183e-08; rel —; pass |
| longitudinal_arm | m | 0 | 2.2023e-17; abs 2.2023e-17; rel —; pass | 1.5138e-16; abs 1.5138e-16; rel —; pass | -3.5705e-15; abs 3.5705e-15; rel —; pass |

#### B04_ellipsoid_level_3

Icosphere refinement level 3, ellipsoid at 1.3 m draft. Reference: Affine mapping of a spherical cap; closed-form volume, moments and waterplane. Wetted area only: tensor Gauss-Legendre quadrature (96 x 192).

Clean-room mesh: **fail**; NavalToolbox: **fail**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 22.56449 | 21.87492; abs 0.6895697; rel 0.03055995; fail | 21.87492; abs 0.6895698; rel 0.03055996; fail | 22.56449; abs 2.5139e-06; rel 1.1141e-07; pass |
| displacement | kg | 23128.6 | 22421.79; abs 706.809; rel 0.03055995; fail | 22421.79; abs 706.809; rel 0.03055996; fail | 23128.6; abs 0.002576758; rel 1.1141e-07; pass |
| lcb | m | 0 | -1.7055e-16; abs 1.7055e-16; rel —; pass | -7.8668e-17; abs 7.8668e-17; rel —; pass | -3.5705e-15; abs 3.5705e-15; rel —; pass |
| tcb | m | 0 | 1.4754e-16; abs 1.4754e-16; rel —; pass | -5.0753e-18; abs 5.0753e-18; rel —; pass | 7.4183e-08; abs 7.4183e-08; rel —; pass |
| vcb | m | 0.7838235 | 0.7880211; abs 0.004197584; rel 0.005355266; fail | 0.7880211; abs 0.004197582; rel 0.005355264; fail | 0.7838235; abs 4.5237e-08; rel 5.7713e-08; pass |
| waterplane_area | m^2 | 21.44137 | 20.92221; abs 0.5191579; rel 0.02421291; fail | 20.92221; abs 0.5191582; rel 0.02421292; fail | 21.44135; abs 1.7867e-05; rel 8.3329e-07; pass |
| lcf | m | 0 | -9.1536e-17; abs 9.1536e-17; rel —; pass | -2.1226e-17; abs 2.1226e-17; rel —; pass | 2.2488e-13; abs 2.2488e-13; rel —; pass |
| tcf | m | 0 | -3.3663e-17; abs 3.3663e-17; rel —; pass | unsupported | 7.3960e-07; abs 7.3960e-07; rel —; pass |
| i_t | m^4 | 10.9753 | 10.45423; abs 0.5210694; rel 0.04747655; fail | 10.45423; abs 0.52107; rel 0.0474766; fail | 10.9753; abs 3.3031e-07; rel 3.0095e-08; pass |
| i_l | m^4 | 121.9478 | 116.0825; abs 5.865268; rel 0.04809655; fail | 116.0825; abs 5.865268; rel 0.04809655; fail | 121.9477; abs 1.3427e-04; rel 1.1010e-06; pass |
| bm_t | m | 0.4863971 | 0.4779095; abs 0.008487562; rel 0.01744986; fail | 0.4779095; abs 0.008487586; rel 0.01744991; fail | 0.4863971; abs 3.9551e-08; rel 8.1315e-08; pass |
| bm_l | m | 5.404412 | 5.306649; abs 0.09776259; rel 0.0180894; fail | 5.306649; abs 0.09776258; rel 0.0180894; fail | 5.404406; abs 5.3483e-06; rel 9.8962e-07; pass |
| kb | m | 0.7838235 | 0.7880211; abs 0.004197584; rel 0.005355266; fail | 0.7880211; abs 0.004197582; rel 0.005355264; fail | 0.7838235; abs 4.5237e-08; rel 5.7713e-08; pass |
| km_t | m | 1.270221 | 1.265931; abs 0.004289978; rel 0.003377349; pass | 1.265931; abs 0.004290004; rel 0.003377369; pass | 1.270221; abs 5.6856e-09; rel 4.4761e-09; pass |
| km_l | m | 6.188235 | 6.09467; abs 0.09356501; rel 0.01511982; fail | 6.09467; abs 0.093565; rel 0.01511982; fail | 6.18823; abs 5.3935e-06; rel 8.7158e-07; pass |
| gm_t | m | 0.4702206 | 0.4659306; abs 0.004289978; rel 0.009123331; fail | 0.4659306; abs 0.004290004; rel 0.009123386; fail | 0.4702206; abs 5.6856e-09; rel 1.2091e-08; pass |
| gm_l | m | 5.388235 | 5.29467; abs 0.09356501; rel 0.01736468; fail | 5.29467; abs 0.093565; rel 0.01736468; fail | 5.38823; abs 5.3935e-06; rel 1.0010e-06; pass |
| wetted_surface | m^2 | 38.86395 | 38.24597; abs 0.6179805; rel 0.01590112; fail | 38.24597; abs 0.6179808; rel 0.01590113; fail | 38.86394; abs 8.2405e-06; rel 2.1203e-07; pass |
| gz | m | 0 | -1.4754e-16; abs 1.4754e-16; rel —; pass | 5.0753e-18; abs 5.0753e-18; rel —; pass | -7.4183e-08; abs 7.4183e-08; rel —; pass |
| longitudinal_arm | m | 0 | -1.7055e-16; abs 1.7055e-16; rel —; pass | -7.8668e-17; abs 7.8668e-17; rel —; pass | -3.5705e-15; abs 3.5705e-15; rel —; pass |

#### B04_ellipsoid_level_4

Icosphere refinement level 4, ellipsoid at 1.3 m draft. Reference: Affine mapping of a spherical cap; closed-form volume, moments and waterplane. Wetted area only: tensor Gauss-Legendre quadrature (96 x 192).

Clean-room mesh: **fail**; NavalToolbox: **fail**; FreeCAD Ship BRep: **pass**; FreeCAD Ship faceted: **fail**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 22.56449 | 22.38907; abs 0.1754235; rel 0.007774317; fail | 22.38907; abs 0.1754236; rel 0.00777432; fail | 22.56449; abs 2.5139e-06; rel 1.1141e-07; pass |
| displacement | kg | 23128.6 | 22948.79; abs 179.8091; rel 0.007774317; fail | 22948.79; abs 179.8092; rel 0.00777432; fail | 23128.6; abs 0.002576758; rel 1.1141e-07; pass |
| lcb | m | 0 | -3.8552e-16; abs 3.8552e-16; rel —; pass | 2.2865e-16; abs 2.2865e-16; rel —; pass | -3.5705e-15; abs 3.5705e-15; rel —; pass |
| tcb | m | 0 | 2.6082e-16; abs 2.6082e-16; rel —; pass | -5.5786e-17; abs 5.5786e-17; rel —; pass | 7.4183e-08; abs 7.4183e-08; rel —; pass |
| vcb | m | 0.7838235 | 0.7848776; abs 0.001054035; rel 0.001344735; pass | 0.7848776; abs 0.001054035; rel 0.001344735; pass | 0.7838235; abs 4.5237e-08; rel 5.7713e-08; pass |
| waterplane_area | m^2 | 21.44137 | 21.3043; abs 0.1370677; rel 0.006392675; fail | 21.3043; abs 0.1370675; rel 0.006392667; fail | 21.44135; abs 1.7867e-05; rel 8.3329e-07; pass |
| lcf | m | 0 | 1.3028e-17; abs 1.3028e-17; rel —; pass | -5.2113e-17; abs 5.2113e-17; rel —; pass | 2.2488e-13; abs 2.2488e-13; rel —; pass |
| tcf | m | 0 | -6.4489e-17; abs 6.4489e-17; rel —; pass | unsupported | 7.3960e-07; abs 7.3960e-07; rel —; pass |
| i_t | m^4 | 10.9753 | 10.83046; abs 0.144837; rel 0.01319663; fail | 10.83046; abs 0.1448371; rel 0.01319664; fail | 10.9753; abs 3.3031e-07; rel 3.0095e-08; pass |
| i_l | m^4 | 121.9478 | 120.4495; abs 1.498251; rel 0.01228601; fail | 120.4495; abs 1.498246; rel 0.01228597; fail | 121.9477; abs 1.3427e-04; rel 1.1010e-06; pass |
| bm_t | m | 0.4863971 | 0.483739; abs 0.002658063; rel 0.005464801; fail | 0.483739; abs 0.002658067; rel 0.005464809; fail | 0.4863971; abs 3.9551e-08; rel 8.1315e-08; pass |
| bm_l | m | 5.404412 | 5.379838; abs 0.02457408; rel 0.004547041; pass | 5.379838; abs 0.02457384; rel 0.004546996; pass | 5.404406; abs 5.3483e-06; rel 9.8962e-07; pass |
| kb | m | 0.7838235 | 0.7848776; abs 0.001054035; rel 0.001344735; pass | 0.7848776; abs 0.001054035; rel 0.001344735; pass | 0.7838235; abs 4.5237e-08; rel 5.7713e-08; pass |
| km_t | m | 1.270221 | 1.268617; abs 0.001604028; rel 0.001262795; pass | 1.268617; abs 0.001604032; rel 0.001262798; pass | 1.270221; abs 5.6856e-09; rel 4.4761e-09; pass |
| km_l | m | 6.188235 | 6.164715; abs 0.02352004; rel 0.003800768; pass | 6.164715; abs 0.0235198; rel 0.003800729; pass | 6.18823; abs 5.3935e-06; rel 8.7158e-07; pass |
| gm_t | m | 0.4702206 | 0.4686166; abs 0.001604028; rel 0.003411225; pass | 0.4686166; abs 0.001604032; rel 0.003411234; pass | 0.4702206; abs 5.6856e-09; rel 1.2091e-08; pass |
| gm_l | m | 5.388235 | 5.364715; abs 0.02352004; rel 0.004365074; pass | 5.364715; abs 0.0235198; rel 0.004365029; pass | 5.38823; abs 5.3935e-06; rel 1.0010e-06; pass |
| wetted_surface | m^2 | 38.86395 | 38.70961; abs 0.1543465; rel 0.003971457; pass | 38.7096; abs 0.1543468; rel 0.003971463; pass | 38.86394; abs 8.2405e-06; rel 2.1203e-07; pass |
| gz | m | 0 | -2.6082e-16; abs 2.6082e-16; rel —; pass | 5.5786e-17; abs 5.5786e-17; rel —; pass | -7.4183e-08; abs 7.4183e-08; rel —; pass |
| longitudinal_arm | m | 0 | -3.8552e-16; abs 3.8552e-16; rel —; pass | 2.2865e-16; abs 2.2865e-16; rel —; pass | -3.5705e-15; abs 3.5705e-15; rel —; pass |

#### B04_ellipsoid_level_5

Icosphere refinement level 5, ellipsoid at 1.3 m draft. Reference: Affine mapping of a spherical cap; closed-form volume, moments and waterplane. Wetted area only: tensor Gauss-Legendre quadrature (96 x 192).

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 22.56449 | 22.52041; abs 0.04408112; rel 0.001953561; pass | 22.52041; abs 0.04408119; rel 0.001953564; pass | 22.56449; abs 2.5139e-06; rel 1.1141e-07; pass |
| displacement | kg | 23128.6 | 23083.42; abs 45.18314; rel 0.001953561; pass | 23083.42; abs 45.18321; rel 0.001953564; pass | 23128.6; abs 0.002576758; rel 1.1141e-07; pass |
| lcb | m | 0 | -5.9952e-16; abs 5.9952e-16; rel —; pass | 7.7892e-16; abs 7.7892e-16; rel —; pass | -3.5705e-15; abs 3.5705e-15; rel —; pass |
| tcb | m | 0 | -4.1197e-17; abs 4.1197e-17; rel —; pass | 2.1198e-16; abs 2.1198e-16; rel —; pass | 7.4183e-08; abs 7.4183e-08; rel —; pass |
| vcb | m | 0.7838235 | 0.7840866; abs 2.6307e-04; rel 3.3563e-04; pass | 0.7840866; abs 2.6307e-04; rel 3.3563e-04; pass | 0.7838235; abs 4.5237e-08; rel 5.7713e-08; pass |
| waterplane_area | m^2 | 21.44137 | 21.4064; abs 0.03496509; rel 0.00163073; pass | 21.4064; abs 0.03496519; rel 0.001630735; pass | 21.44135; abs 1.7867e-05; rel 8.3329e-07; pass |
| lcf | m | 0 | 5.1864e-18; abs 5.1864e-18; rel —; pass | -6.2237e-17; abs 6.2237e-17; rel —; pass | 2.2488e-13; abs 2.2488e-13; rel —; pass |
| tcf | m | 0 | -4.9271e-17; abs 4.9271e-17; rel —; pass | unsupported | 7.3960e-07; abs 7.3960e-07; rel —; pass |
| i_t | m^4 | 10.9753 | 10.93741; abs 0.03789273; rel 0.003452546; pass | 10.93741; abs 0.03789291; rel 0.003452562; pass | 10.9753; abs 3.3031e-07; rel 3.0095e-08; pass |
| i_l | m^4 | 121.9478 | 121.5741; abs 0.3737321; rel 0.00306469; pass | 121.5741; abs 0.3737324; rel 0.003064692; pass | 121.9477; abs 1.3427e-04; rel 1.1010e-06; pass |
| bm_t | m | 0.4863971 | 0.4856665; abs 7.3053e-04; rel 0.001501918; pass | 0.4856665; abs 7.3054e-04; rel 0.001501931; pass | 0.4863971; abs 3.9551e-08; rel 8.1315e-08; pass |
| bm_l | m | 5.404412 | 5.398395; abs 0.006016748; rel 0.001113303; pass | 5.398395; abs 0.006016745; rel 0.001113302; pass | 5.404406; abs 5.3483e-06; rel 9.8962e-07; pass |
| kb | m | 0.7838235 | 0.7840866; abs 2.6307e-04; rel 3.3563e-04; pass | 0.7840866; abs 2.6307e-04; rel 3.3563e-04; pass | 0.7838235; abs 4.5237e-08; rel 5.7713e-08; pass |
| km_t | m | 1.270221 | 1.269753; abs 4.6746e-04; rel 3.6801e-04; pass | 1.269753; abs 4.6746e-04; rel 3.6802e-04; pass | 1.270221; abs 5.6856e-09; rel 4.4761e-09; pass |
| km_l | m | 6.188235 | 6.182482; abs 0.005753675; rel 9.2978e-04; pass | 6.182482; abs 0.005753672; rel 9.2978e-04; pass | 6.18823; abs 5.3935e-06; rel 8.7158e-07; pass |
| gm_t | m | 0.4702206 | 0.4697531; abs 4.6746e-04; rel 9.9412e-04; pass | 0.4697531; abs 4.6746e-04; rel 9.9413e-04; pass | 0.4702206; abs 5.6856e-09; rel 1.2091e-08; pass |
| gm_l | m | 5.388235 | 5.382482; abs 0.005753675; rel 0.001067822; pass | 5.382482; abs 0.005753672; rel 0.001067821; pass | 5.38823; abs 5.3935e-06; rel 1.0010e-06; pass |
| wetted_surface | m^2 | 38.86395 | 38.82535; abs 0.0386039; rel 9.9331e-04; pass | 38.82535; abs 0.03860398; rel 9.9331e-04; pass | 38.86394; abs 8.2405e-06; rel 2.1203e-07; pass |
| gz | m | 0 | 4.1197e-17; abs 4.1197e-17; rel —; pass | -2.1198e-16; abs 2.1198e-16; rel —; pass | -7.4183e-08; abs 7.4183e-08; rel —; pass |
| longitudinal_arm | m | 0 | -5.9952e-16; abs 5.9952e-16; rel —; pass | 7.7892e-16; abs 7.7892e-16; rel —; pass | -3.5705e-15; abs 3.5705e-15; rel —; pass |

#### B04_ellipsoid_level_6

Finest icosphere refinement level. Reference: Affine mapping of a spherical cap; closed-form volume, moments and waterplane. Wetted area only: tensor Gauss-Legendre quadrature (96 x 192).

Clean-room mesh: **pass**; NavalToolbox: **pass**; FreeCAD Ship BRep: **pass**.

| Quantity | Unit | Reference | Clean-room mesh | NavalToolbox | FreeCAD Ship BRep |
| --- | --- | --- | --- | --- | --- |
| volume | m^3 | 22.56449 | 22.55346; abs 0.01102779; rel 4.8872e-04; pass | 22.55346; abs 0.01102781; rel 4.8872e-04; pass | 22.56449; abs 2.5139e-06; rel 1.1141e-07; pass |
| displacement | kg | 23128.6 | 23117.3; abs 11.30348; rel 4.8872e-04; pass | 23117.3; abs 11.3035; rel 4.8872e-04; pass | 23128.6; abs 0.002576758; rel 1.1141e-07; pass |
| lcb | m | 0 | 4.9209e-15; abs 4.9209e-15; rel —; pass | 2.9782e-16; abs 2.9782e-16; rel —; pass | -3.5705e-15; abs 3.5705e-15; rel —; pass |
| tcb | m | 0 | 8.2259e-18; abs 8.2259e-18; rel —; pass | -6.4733e-16; abs 6.4733e-16; rel —; pass | 7.4183e-08; abs 7.4183e-08; rel —; pass |
| vcb | m | 0.7838235 | 0.7838894; abs 6.5895e-05; rel 8.4069e-05; pass | 0.7838894; abs 6.5895e-05; rel 8.4069e-05; pass | 0.7838235; abs 4.5237e-08; rel 5.7713e-08; pass |
| waterplane_area | m^2 | 21.44137 | 21.43341; abs 0.007961041; rel 3.7129e-04; pass | 21.43341; abs 0.007961035; rel 3.7129e-04; pass | 21.44135; abs 1.7867e-05; rel 8.3329e-07; pass |
| lcf | m | 0 | -1.5281e-16; abs 1.5281e-16; rel —; pass | 2.7626e-17; abs 2.7626e-17; rel —; pass | 2.2488e-13; abs 2.2488e-13; rel —; pass |
| tcf | m | 0 | 1.3662e-16; abs 1.3662e-16; rel —; pass | unsupported | 7.3960e-07; abs 7.3960e-07; rel —; pass |
| i_t | m^4 | 10.9753 | 10.96731; abs 0.007990011; rel 7.2800e-04; pass | 10.96731; abs 0.007990112; rel 7.2801e-04; pass | 10.9753; abs 3.3031e-07; rel 3.0095e-08; pass |
| i_l | m^4 | 121.9478 | 121.8555; abs 0.09229975; rel 7.5688e-04; pass | 121.8555; abs 0.09229848; rel 7.5687e-04; pass | 121.9477; abs 1.3427e-04; rel 1.1010e-06; pass |
| bm_t | m | 0.4863971 | 0.4862806; abs 1.1644e-04; rel 2.3939e-04; pass | 0.4862806; abs 1.1644e-04; rel 2.3940e-04; pass | 0.4863971; abs 3.9551e-08; rel 8.1315e-08; pass |
| bm_l | m | 5.404412 | 5.402962; abs 0.001449935; rel 2.6829e-04; pass | 5.402962; abs 0.001449873; rel 2.6828e-04; pass | 5.404406; abs 5.3483e-06; rel 9.8962e-07; pass |
| kb | m | 0.7838235 | 0.7838894; abs 6.5895e-05; rel 8.4069e-05; pass | 0.7838894; abs 6.5895e-05; rel 8.4069e-05; pass | 0.7838235; abs 4.5237e-08; rel 5.7713e-08; pass |
| km_t | m | 1.270221 | 1.27017; abs 5.0545e-05; rel 3.9792e-05; pass | 1.27017; abs 5.0549e-05; rel 3.9796e-05; pass | 1.270221; abs 5.6856e-09; rel 4.4761e-09; pass |
| km_l | m | 6.188235 | 6.186851; abs 0.00138404; rel 2.2366e-04; pass | 6.186851; abs 0.001383978; rel 2.2365e-04; pass | 6.18823; abs 5.3935e-06; rel 8.7158e-07; pass |
| gm_t | m | 0.4702206 | 0.47017; abs 5.0545e-05; rel 1.0749e-04; pass | 0.47017; abs 5.0549e-05; rel 1.0750e-04; pass | 0.4702206; abs 5.6856e-09; rel 1.2091e-08; pass |
| gm_l | m | 5.388235 | 5.386851; abs 0.00138404; rel 2.5686e-04; pass | 5.386851; abs 0.001383978; rel 2.5685e-04; pass | 5.38823; abs 5.3935e-06; rel 1.0010e-06; pass |
| wetted_surface | m^2 | 38.86395 | 38.85395; abs 0.01000346; rel 2.5740e-04; pass | 38.85395; abs 0.01000354; rel 2.5740e-04; pass | 38.86394; abs 8.2405e-06; rel 2.1203e-07; pass |
| gz | m | 0 | -8.2259e-18; abs 8.2259e-18; rel —; pass | 6.4733e-16; abs 6.4733e-16; rel —; pass | -7.4183e-08; abs 7.4183e-08; rel —; pass |
| longitudinal_arm | m | 0 | 4.9209e-15; abs 4.9209e-15; rel —; pass | 2.9782e-16; abs 2.9782e-16; rel —; pass | -3.5705e-15; abs 3.5705e-15; rel —; pass |

