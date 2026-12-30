# Loftwright specification

Status: planning lock for work after `main` `8ff9cb6` (PR #10).  
Every **built** claim below is grounded in the tree at that commit. **Planned** items have no implementing module yet.

Companion: [`BUILD_PLAN.md`](BUILD_PLAN.md). Rights: [`../manifest/LICENSE_AND_RIGHTS_MANIFEST.md`](../manifest/LICENSE_AND_RIGHTS_MANIFEST.md). Frame: ADR-001 in [`../spikes/shipshape-adapter/ADR-001-shipshape-geometry-adapter.md`](../spikes/shipshape-adapter/ADR-001-shipshape-geometry-adapter.md). Agent boundary: [`adr/002-agentic-fairing-loop.md`](adr/002-agentic-fairing-loop.md).

## 1. Premise

Loftwright is an original, Apache-2.0, AI-native hull development workbench for Rhino 8. The product is a C# RhinoCommon plug-in plus a Python core. Analysis and mutation go through a JSON CLI (`python -m loftwright`). The C# `RevisionStoreReader` also loads hashed `revision.json` files and verifies artifact SHA-256 before import.

The first vessel is an original ~11.9 m (39 ft) offshore sailing monohull (`HullDefinition.reference_39ft()`). Phase 0 and Phase 1 (PRs #1–#10) landed as vertical slices. This document records what those slices actually implement and what remains planned.

Hullwright (`dannySubsense/hullwright`, separate repository) is the planned browser workbench. Boundary:

| Concern | Loftwright (this repo) | Hullwright (planned) |
|---|---|---|
| Geometry, hydrostatics, fairing, revisions, precedents | Python core | Consumes the same JSON contracts |
| Persistence | `RevisionStore` on disk | Same records, different host |
| UI | Rhino 8 Eto panel + Rhino commands | Browser UI |
| License of the shared core | Apache-2.0 | Must not pull GPL/AGPL into the served core |

The shared surface is the versioned JSON already emitted by the CLI (`inspect`, `propose`, `accept`, `rabl-lines`, `precedents`, `stability`, `fair`, `export-rabl-menu`) and the hashed `DesignRevision` records. UI code stays out of `src/loftwright/`.

## 2. Open design questions (locked as questions, not as features)

These are unresolved on `main`. BUILD_PLAN lists the owner decisions.

1. Displacement is derived today: `volume = Cp * Cm * BWL * Tc * LWL`. The classical sequence treats displacement / D/L as a primary target. Which is authoritative?
2. LCB is the constant `DESIGN_LCB_PCT_LWL = 55.4`, not a `HullParameters` field.

Owner-delegated LCB decision, 2026-12-30: the allowed band is 53.0–55.5% of LWL from the FP. Each section family carries its own target. ND41 is 54.3%. The default family, Sysser modern performance cruiser, is 53.25%, which is why the SOR records 53.25. The IOR family sits on the band edge at 53.0%. `lcb_pct_lwl` shifts the family SAC centroid and holds displacement. The default target leaves the SAC on the main hull.

The default hull is main `5e980f4` geometry. Its built LCB is about 53.74% of LWL from the FP, against the 53.25% family target. The default target is met only after the designer applies the LCB handle.

The LCB response has a low-end bias. A request of 53.00 builds about 53.37, and the default request of 53.25 builds about 53.74, both near the edge of the ±0.5% tolerance. A request of 55.5 builds 55.50. The SAC shift itself lands on the requested centroid. The lofted hull stays aft of that curve because the family match pins maximum beam and caps the station-6 waterline, so a forward shift is only partly taken up. The gap closes as the request moves aft. On the 41 and 81 grids, the built error stays under 0.1% of LWL for requests from 54.75% through 55.50%.
3. `draft_m` is total draft including a future fin keel. The generator immerses `canoe_body_draft_m` and refuses a missing canoe draft. No appendage geometry exists.
4. The generator lofts `DEFAULT_N_STATIONS = 21` samples along LOA. The classical SAC is 11 stations (`N_SAC_STATIONS = 11`, stations 0..10 along LWL).
5. Stability requires `--vcg-m`. There is no mass model. Tests use `VCG = -0.35 m`.
6. B06 and B07 do not exist in this repository. The numbered suite on `main` is B01–B05, B08, B09.
7. ADR-001 is still marked “Proposed for adoption”.
8. Learn Mode and Hullwright have no code in this tree.

## 3. Product and scope

**Built**

- Installable package `loftwright` (`src/loftwright/`), Python `>=3.11`, runtime deps `numpy`, `rhino3dm==9.2.0`.
- Canonical SI records, immutable revision store, 39 ft NURBS generator, closed-mesh hydrostatics, yacht ratios, Rabl diagonals, fairness diagnostics, hull-class envelopes, staged agent edits, Rhino 8 workbench scaffold, Stage 0 precedents study, free-to-trim GZ/AVS, iterative NURBS fairing, classical SAC loft.

**Out of this repository’s current product**

- Hullwright browser UI.
- Resistance, VPP, scantlings, Learn Mode.
- Live Rhino 8 load (CI compiles against RhinoCommon 8.x; a live install is required only to load the `.rhp`).

Canonical Phase 1 conventions (ADR-001): SI metres, kilograms, newtons; right-handed `+X` bow, `+Y` port, `+Z` up; positive heel lowers starboard; positive trim raises the bow. Phase 0 fixtures use the opposite trim sign and convert at the adapter boundary (`src/loftwright/domain/conventions.py`).

## 4. Hard constraints

1. Clean-room original work. Do not vendor FreeCAD Ship, Shipshape, Solar Proa, or NavalToolbox (`README.md`, rights manifest).
2. Core product records accept Apache-2.0 original provenance. `SourceLicense` rejects GPL, LGPL, AGPL, and CC-BY-SA markers and requires `restricted_data is False` (`src/loftwright/domain/license.py`, `tests/test_domain.py::test_source_license_rejects_restricted_and_copyleft`).
3. GPL/AGPL tools stay isolated comparators. NavalToolbox is AGPL-3.0-or-later. FreeCAD Ship is LGPL-2.1-or-later. Shipshape’s Apache-2.0 / MIT conflict is unresolved. None of these is a product dependency.
4. No ORC Sailor Services data, rating files, or VPP tables without a formal developer license recorded in the rights manifest (ADR-002, `data/precedents/README.md`).
5. No proprietary or employer code or data.
6. Precedents come only from publicly published builder, designer, class-rule, or open-archive specifications. Missing values stay `null`.

## 5. Classical design sequence (domain backbone)

Status is **built** only when a named module, type, and (where applicable) CLI command exist on `main`.

| Step | Intent | Status | Module / type / command | Gate on `main` |
|---|---|---|---|---|
| 1 | Statement of Requirements | **Planned** | No `StatementOfRequirements` type | — |
| 2 | Parametric Study against precedents (Stage 0) | **Built** | `loftwright.precedents`, `python -m loftwright precedents` | `tests/test_precedents.py` |
| 3 | Primary targets: LWL, displacement / D/L, Cp, Cm, LCB, BWL, canoe-body draft | **Partial** | `PrimaryTargets`, `primary_targets()` | `test_primary_targets_and_master_section_follow_classical_identities` |
| 4 | Master section `Ax = volume / (LWL * Cp)`, drawn first | **Partial** | `PrimaryTargets.ax_m2`; `half_section_yz` at max beam | same test: `Ax == volume / (LWL * Cp)` and `Cm == Ax / (BWL * Tc)` |
| 5 | 10 stations along LWL; fair profile (sheer, keel/rocker, stem, transom) and plan (deck edge, DWL) | **Partial** | `build_sectional_area_curve` (11 samples); `sheer_z`, `keel_z`, `deck_half_beam`, `waterline_half_beam`; loft uses 21 LOA stations | `test_keel_rocker_and_sheer_are_single_fair_curves`, `test_forward_planform_is_convex_and_entry_angle_is_in_band` |
| 6 | SAC matching target volume, Cp, LCB; stations shaped to land on it | **Built** for the reference hull | `SectionalAreaCurve`, `sac_area_at`, `_match_section_area`, `evaluate_sac` | `test_generated_hull_matches_sac_envelope_and_stability` |
| 7 | Fairing with stations, waterlines, buttocks, Rabl diagonals; NURBS optimizer | **Built** | `fairing.rabl`, `fairing.diagnostics`, `fair_hull_surface`, `python -m loftwright fair` | `tests/test_rabl_fairing.py`, `tests/test_fairing_optimizer.py` |
| 8 | Hydrostatics, free-to-trim GZ / AVS, class-envelope checks | **Built** as analysis; **partial** as a stored revision | `compute_hydrostatics`, `compute_yacht_ratios`, `compute_stability_curve`, `compare_to_envelope`, CLI `stability` | `tests/test_hull_generator.py`, `tests/test_stability.py`, `tests/test_ratios_envelopes.py` |
| 9 | Design Spiral: repeat with revision tracking until converged | **Partial** | `RevisionStore.get_lineage`, staged accept writes a child revision | `tests/test_revisions.py::test_lineage_walks_parent_revision_id`. No spiral controller, no SoR, no convergence predicate |

Step 3 notes, from `primary_targets()`:

- `lwl_m` comes from `HullParameters`.
- `cp` is `prismatic_target`; `cm` is `midship_coeff_target`.
- `bwl_m` is `design_bwl_m()` (`0.795 * beam_m`, clamped).
- `canoe_draft_m` is `canoe_body_draft_m`.
- `lcb_pct_lwl` is the constant `55.4`.
- `ax_m2 = cm * bwl * canoe`; `volume_m3 = cp * ax * lwl`; `displacement_kg = volume * 1025`.
- D/L is computed later by `compute_yacht_ratios` (`dl_ratio`), not stored on `PrimaryTargets`.

There is no CLI command that prints `PrimaryTargets` or the SAC. Those types are library-only.

## 6. Core types and data contracts

Signatures below are the live constructors / fields. Frozen dataclasses reject illegal values at construction.

### 6.1 Hull identity

```text
HullParameters(
    loa_m=11.90, lwl_m=10.80, beam_m=3.90, draft_m=2.20,
    freeboard_bow_m=1.38, freeboard_mid_m=1.08, freeboard_stern_m=0.98,
    deadrise_mid_deg=14.0, transom_beam_ratio=0.74,
    bow_entry_half_angle_deg=21.0, rocker_bow_m=0.16, rocker_stern_m=0.07,
    prismatic_target=0.55, midship_coeff_target=0.68,
    canoe_body_draft_m=0.62,
)
HullParameters.reference_39ft() -> HullParameters
HullDefinition(hull_id, name, vessel_type, parameters,
               coordinate_frame=CANONICAL_FRAME, provenance=ORIGINAL_APACHE, notes="")
HullDefinition.reference_39ft()  # hull_id "offshore-cruiser-39ft"
VESSEL_TYPES = {"offshore_performance_cruiser_monohull"}
effective_canoe_body_draft_m(params)  # raises if canoe_body_draft_m is None
```

Legacy `loftwright.revision.v1` payloads that omit `canoe_body_draft_m` deserialize as `None` and keep the original `content_sha256`. Generation refuses `None` (`CANOE_BODY_DRAFT_REQUIRED`).

On the current loft, `freeboard_stern_m` and `rocker_bow_m` are stored parameters with no vertex effect (`sheer_z` is a single parabola from `freeboard_mid_m` / `freeboard_bow_m`; `keel_z` uses `rocker_stern_m` only at the transom). `bow_entry_half_angle_deg <= 22.66` floors at `22.662°` because `_dwl_forward_exponent` clamps `p >= 1`.

### 6.2 Geometry artifacts and revisions

```text
GeometryArtifact(artifact_id, kind, relative_path, sha256, unit_system,
                 provenance, meshing_tolerance_m=None, source_sha256=None)
# unit_system is required and must be "m"
# kind in {exact_nurbs_3dm, exact_step, derived_mesh}

DesignRevision.issue(*, revision_id, name, parent_revision_id, created_at_utc,
                     author, message, hull, artifacts=(), hydrostatics=None,
                     fairness=None, schema_version="loftwright.revision.v1")
revision_payload_sha256(record)  # SHA-256 of canonical JSON excluding content_sha256

RevisionStore(root)
  save(revision, artifact_files=None) -> Path
  load(revision_id) -> DesignRevision
  list_revisions() -> tuple[str, ...]
  get_lineage(revision_id) -> tuple[DesignRevision, ...]
  resolve_artifact(revision_id, relative_path) -> Path
  verify(revision | revision_id) -> bool
```

`DesignRevision` stores upright `HydrostaticState` and summary `FairnessDiagnostics`. It does not store `StabilityCurve`, `YachtRatios`, SAC evaluation, or optimizer output. `RunResult` exists as a domain record and is unused by the pipeline.

### 6.3 Hydrostatics, SAC, stability, fairness summary

```text
HydrostaticState(displacement_m3, displacement_kg, rho_kg_m3,
                 lcb_m, tcb_m, vcb_m, waterplane_area_m2, lcf_m,
                 bmt_m, bml_m, kmt_m, kml_m, cb, cp, cm, cwp,
                 heel_deg, trim_deg, waterline_z_m)

YachtRatios(dl_ratio, volume_over_lwl_cubed, lwl_to_bwl, bwl_to_canoe_draft,
            lcb_pct_lwl, lcf_pct_lwl, lcb_minus_lcf_pct_lwl,
            wetted_surface_m2, wetted_surface_ratio,
            sectional_area_x_m, sectional_area_m2, sectional_area_x_norm,
            cb, cp, cm, cwp, lwl_m, bwl_m, canoe_draft_m)

PrimaryTargets(lwl_m, bwl_m, canoe_draft_m, cp, cm, lcb_pct_lwl,
               volume_m3, ax_m2, displacement_kg)
SectionalAreaCurve(x_m, x_norm, area_m2, ax_m2, cp, lcb_pct_lwl,
                   alpha, beta, volume_m3)
SacEvaluation(target, actual_x_m, actual_area_m2, max_abs_area_error_m2,
              rms_area_error_m2, actual_cp, actual_cm, actual_lcb_pct_lwl, ax_m2)

MassProperties(displacement_kg, lcg_m, vcg_m, tcg_m=0.0)
StabilityCurveResult(... initial_gm_m, max_gz_m, avs_deg, area_0_30_m_rad,
                     area_0_40_m_rad, area_0_avs_m_rad, all_converged ...)

FairnessDiagnostics(max_abs_curvature_1_m, rms_curvature_1_m,
                    inflection_count, notes="")
```

`YachtRatios.sectional_area_*` is the measured immersed-area curve of the generated mesh (`n_sac_stations=21` by default). `SectionalAreaCurve` is the classical target on stations 0..10. They are different objects.

### 6.4 Precedents schema 1.0

`data/precedents/schema.json` (`schema_version: "1.0"`, JSON Schema draft 2020-12). Seed: 48 vessels, 12 each of `racing_sail`, `racer_cruiser`, `cruising_sail`, `powerboat`. Loader: `load_precedents()`. Study: `run_parametric_study()`, `compare_candidate()`. CLI: `python -m loftwright precedents`. File hashes are pinned by `tests/test_precedents.py::test_seed_dataset_sha256_and_class_counts`.

### 6.5 Staged agent edit boundary (ADR-002)

```text
inspect_revision(store, revision_id, *, class_name="offshore_cruiser")
    -> RevisionInspection   # read-only
propose_staged_edit(store, base_revision_id, param_overrides, rationale, *, class_name=...)
    -> StagedProposal       # must not write RevisionStore
accept_staged_edit(store, staged_proposal, ...)
    -> DesignRevision       # only commit path; parent_revision_id = base
```

CLI: `inspect`, `propose`, `accept`. Accept recomputes `proposal_sha256`, `base_content_sha256`, and `after_parameters`. Unknown parameter names are rejected. `propose_staged_edit` requires a non-empty rationale. The CLI `propose --reason` is optional; if omitted or blank, the CLI records `Loftwright staged edit`.

`propose` currently overrides `HullParameters` fields only. It does not move NURBS control points and does not call `fair_hull_surface`.

## 7. Numerical correctness contract

| ID | What it proves | Where | CI |
|---|---|---|---|
| B01 | Planar barge hydrostatics vs closed form, including heel/trim/GZ poses |  `benchmarks/fixtures/B01_*` | `PYTHONPATH=benchmarks pytest benchmarks/tests` |
| B02 | Curved / wedge / sphere / ellipsoid hydrostatics | `B02_*` | same |
| B03 | Invariance under unit, scale, translation, yaw, mirror | `B03_*` | same |
| B04 | Mesh-refinement convergence (ellipsoid order gate 1.5–2.5) | `B04_*` | same |
| B05 | Rejection of empty, open, inverted, disconnected, duplicate, self-intersecting, tangent meshes | `B05_*` | same |
| B06 | **Not in this repository** | — | — |
| B07 | **Not in this repository** | — | — |
| B08 | 39 ft generator: beam/draft/LWL/deadrise move displacement, Cm, VCB, BMT, BML in the expected direction; mesh refinement converges | `tests/test_b08_hull_variations.py` | `pytest tests/` |
| B09 | Wall-sided box GZ vs `GZ = (GM + 0.5 BM tan²φ) sinφ` until deck-edge immersion; homogeneous box AVS = 90° | `benchmarks/b09_wall_sided_gz.py` | **not in CI**; `tests/test_stability.py` covers the same identities |

Phase 0 corpus: 65 fixtures. `test_corpus_and_hashes` asserts the fixture set is exactly `{B01,B02,B03,B04,B05}`.

Phase 0 provisional tolerances (`benchmarks/REPORT_B01_B05.md`): planar absolute error `<= max(2e-5 |ref|, 2e-5 (1 m)^p)`; curved `<= max(0.5% |ref|, 0.002 (1 m)^p)`.

B09 gates: wall-sided GZ error `< 1e-5 m` on the listed heels; `|GZ(1°)/sin(1°) - GM| < 1e-3`; `GZ(-φ) = -GZ(φ)` to `1e-9`; homogeneous AVS within `0.05°` of 90°.

Determinism and hashing:

- `canonical_json`: sorted keys, compact separators, NaN/Inf rejected, `-0.0` stored as `0.0` (`src/loftwright/domain/serialize.py`).
- Identical hull inputs produce byte-identical derived meshes (`test_derived_mesh_is_byte_identical_for_identical_inputs`) and byte-identical revisions (`test_identical_revisions_are_byte_identical`).
- `.3dm` export rewrites path/timestamp fields so identical inputs hash identically.

Golden-pin policy (from PR #9 / PR #10 reviews):

- Pins that encode hull shape (example: BWL `3.28 m` at `z = 0.25 m` and `2.93 m` at `z = -0.15 m`, tolerance `±0.05 m` in `test_bwl_matches_waterplane_edge_intersections`) may move only when the loft changes on purpose.
- The PR that moves a pin must name the old value, the new value, and keep or justify the tolerance.
- Precedents file SHA-256 pins move only with a dataset change.

Reference 39 ft checks on the canonical `21×13` grid (`test_generated_hull_matches_sac_envelope_and_stability`): closed mesh; `offshore_cruiser` `all_in_band`; SAC `max_abs_area_error_m2 < 0.12` and `rms < 0.06`; `Cp` within `0.03` of `prismatic_target`; `Cm` within `0.05`; LCB within `1.5` of `55.4%`; free-to-trim GM `> 0`, AVS `>= 120°`, max GZ `> 0.4 m` at `VCG = -0.35 m`.

## 8. Fairness definition

Numerical tolerances are Loftwright engineering choices. Rabl (1941) is graphical and publishes none (`FAIRNESS_TOLERANCE_NOTES`).

| Rule | Implementation | Gate |
|---|---|---|
| Immersed keel/rocker convex, no inflection | `keel_z`: quarter-cosine arcs, max draft at 46% LWL | `keel_fairness`: `min_second_derivative >= -1e-4`, `inflection_count == 0` |
| Sheer single concave | `sheer_z`: parabola, low at 40% LOA | `sheer_fairness`: `min_second_derivative > 0`, `inflection_count == 0` |
| Forward DWL and deck planform convex | cosine / cosine-power laws | `planform_fairness`: `max_second_derivative <= 1e-4`, `inflection_count == 0` |
| DWL half-entry band | `waterline_half_entry_angle_deg` | reference hull in `[18, 24]` deg |
| C2 round bilge | `round_bilge_half_section` smootherstep tangent-angle turn | midship radius `>= 0.20 m`; peak/median `|κ| < 6`; adjacent-station radius ratio `< 8` |
| Rabl diagonals | `DEFAULT_DIAGONALS` D1..D4 | `tests/test_rabl_fairing.py` |
| Strain energy | `∫ κ² ds` on waterlines, buttocks, diagonals | reported on `FairnessReport.total_strain_energy` |

Exact diagnostics:

- Per line (`LineFairness`): `max_abs_curvature_1_m`, `rms_curvature_1_m`, `inflection_count`, `max_curvature_jump_1_m`, `spike_ratio`, `strain_energy`, `max_batten_residual_mm`, `worst_station_x_m`.
- Aggregate (`FairnessReport`): those maxima, `total_strain_energy`, `consistency_max_error_mm`, optional SAC line (`sac_max_batten_residual_m2`).
- Stored on the revision: only `FairnessDiagnostics` (`max_abs`, `rms`, `inflection_count`, `notes` JSON).
- Default waterlines `z = (-0.45, -0.28, -0.12, 0.0)` m; buttocks `y = (0.4, 0.8, 1.2)` m.
- Warn thresholds: `|κ| < 0.015 1/m` ignored for sign changes; batten residual `> 2.0 mm`; cross-view error `> 2.0 mm`; spike ratio warn `4.0`.

Optimizer (`FairingOptimizerConfig` defaults): 25 iterations, `max_delta_m = 0.025`, volume drift `<= 0.5%`, LCB drift `<= 0.5%` of LWL. A step is accepted only when control-net energy falls, Rabl strain energy does not rise, the mesh stays watertight, and those drifts hold. `FairingOptimizationResult.converged` is currently hardcoded `True`.

## 9. Three-layer AI fairing assistant

ADR-002. Built as inspect / propose / accept. The agent proposes; a human accepts.

1. **Geometry fairness.** Stations, waterlines, buttocks, D1..D4, curvature, inflections, strain energy, leave-one-out batten residuals, cross-view consistency. Built in `fairing/`.
2. **Live hydrostatics coupling.** After every staged parameter change, recompute upright DWL hydrostatics and yacht ratios (`Cb`, `Cp`, `Cm`, `Cwp`, D/L, L/B, B/T, LCB, LCF, wetted-surface ratio, sectional-area curve). Built in `agent/tools.py::_analyse`. No resistance or VPP in this layer.
3. **Class envelopes and open datasets.** `HULL_CLASS_ENVELOPES`: `offshore_cruiser`, `cruiser_racer`, `light_racer`, `heavy_traditional_cruiser`. Eleven bands each. Stage 0 precedents are a separate dataset, not an envelope. ORC data excluded.

The Rhino panel stages Accept / Reject through the Python bridge. Accept is the only write.

## 10. Rhino 8 plug-in UX

**Built** (`src/rhino/`):

- Projects: `Loftwright.Core` (`net7.0`, no Rhino runtime), `Loftwright.Rhino` (RhinoCommon + Eto), `Loftwright.Core.Tests`.
- Commands: `LoftwrightWorkbench` (toggle dockable panel), `LoftwrightImportRevision`, `LoftwrightRabl`.
- Panel: store path, revision picker, SHA-256 status, hydrostatics / ratios / envelope text, S. S. Rabl menu, staged override JSON, rationale, Propose / Accept / Reject.
- Import layers: `Loftwright::Hull`, `Loftwright::Rabl::Stations`, `Waterlines`, `Buttocks`, `Diagonals`.
- `RABL_MENU_ITEMS` action ids, order-locked with the C# fixture: `rabl.diagonals_plan`, `rabl.fairness_report`, `rabl.contracted_view_2x`, `rabl.batten_test`, `rabl.conic_projection_sections`, `rabl.offset_table`, `rabl.fairing_pass_suggestions`.
- Environment: `LOFTWRIGHT_PYTHON`, `LOFTWRIGHT_ROOT`, `LOFTWRIGHT_STORE`.

Current Rabl command behaviour: every menu item inspects the revision and plots `rabl-lines` (contracted when the item says so). Distinct report / batten / offset / suggestion payloads are not yet separate CLI commands.

Security already in place:

- Store and artifact paths: no symlinks, containment under the revision directory, artifact paths cannot overwrite `revision.json`.
- `content_sha256` recomputed on load; C# `VerifyArtifactFile` hashes the `.3dm` before `File3dm.Read`.
- `PythonBridgeClient`: `ArgumentList` (no shell), stdout cap 4 MiB, stderr cap 1 MiB, process-tree kill on overflow or timeout.
- CLI `--output-3dm` rejects symlink hops and directory targets.
- Precedents loader rejects symlink and directory dataset paths.

## 11. Learn Mode (planned add-on)

**Planned.** No module, CLI, or Rhino command exists.

Learn Mode is an interactive classical yacht-design lesson set built on the live geometry. The first lesson is the mathematics and history of the Sectional Area Curve: Chapman, Simpson’s rules, the planimeter, wave-line theories, Taylor series, and a worked Simpson-versus-mesh comparison against the generated hull.

Repo docs for Learn Mode must not name an individual instructor.

Exit gate when built: a lesson runner that, given the reference revision, prints the Simpson stations-0..10 integral, the mesh SAC integral, and the absolute difference, with a named test that pins those three numbers.

## 12. Non-goals (current horizon)

- Replacing Rhino as the modeller.
- Shipping Hullwright from this repository.
- Ingesting ORC, employer, or other restricted datasets.
- Linking NavalToolbox, FreeCAD Ship, or Shipshape into the product.
- Autonomous geometry mutation without human accept.
- A certified stability booklet or class approval.
- Fin-keel, rudder, or rig geometry.
- Powerboat hull generation (precedents include powerboats for Stage 0 comparison only).
- Learn Mode content beyond the planned first lesson until Phase 3 starts.
- Claiming B06 or B07 until those benchmarks are defined and landed.
