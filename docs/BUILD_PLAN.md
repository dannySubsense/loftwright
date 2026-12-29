# Loftwright build plan

Status: remaining work after `main` `8ff9cb6` (PR #10). Spec: [`SPEC.md`](SPEC.md).

Every unit below is one PR. Exit gates are commands or named tests. Do not start a later unit until its listed predecessors are on `main`.

## 1. Landed PRs

Merge commits are the squash commits on `main`. PR #7 was closed without merge; Unit 5 landed as PR #6.

| PR | Title | Delivered | Merge commit |
|---|---|---|---|
| #1 | feat(phase0): add manifests, B01-B05 hydrostatics benchmarks, and rhino3dm adapter spike | Phase 0 rights manifests, 65 B01–B05 fixtures, clean-room mesh solver, rhino3dm adapter spike, ADR-001 | `226bbf5fb2ebfaebbbcae59c1483af84aab11c6b` |
| #2 | feat(phase1): scaffold loftwright domain contracts and revision store | Package, SI contracts, `RevisionStore`, CI | `13f2876f3df45f40df012dfff83b820e01918bf5` |
| #3 | feat(phase1): add 39 ft NURBS hull generator, hydrostatics, and B08 | `generate_hull`, closed-mesh hydrostatics, `build_hull_revision`, B08 | `bb42d1030a6bf167cc50e02aa60bd618b42fc74f` |
| #4 | feat(phase1): add Rabl fairing, yacht ratios, and staged agent edits | Rabl lines, fairness, ratios, envelopes, inspect/propose/accept | `094b4e49595caaa53d0a96a850fb0d04c508cc23` |
| #5 | feat(phase1): add Rhino 8 workbench scaffold and JSON CLI bridge | `python -m loftwright`, Core + Rhino plug-in, Eto panel | `e9ce60d0a37544191cc5325c8e091f1023e29582` |
| #6 | feat(phase1): add Stage 0 precedents seed and parametric study | 48-vessel seed, schema 1.0, `precedents` CLI | `0742087e20982612fb80731f6e56a0c3d30fbf0f` |
| #7 | feat(phase1): add Stage 0 precedents dataset and parametric study | Duplicate of Unit 5; **closed, not merged** | — |
| #8 | Phase 1 Unit 6: free-to-trim GZ curve and AVS solver | `compute_stability_curve`, B09 script, `stability` CLI | `026691029834ef4fbf20150dd588a1fd247ee2ca` |
| #9 | Phase 1 Unit 7: fair keel rocker and iterative NURBS fairing optimizer | Convex rocker, `fair_hull_surface`, `fair` CLI | `09f69a77644bc59540b1715df42635cd88ce9667` |
| #10 | Phase 1 Unit 8: classical SAC loft for the 39 ft offshore monohull | `hull/parametric.py` SAC construction, C2 round bilge, fair planform | `8ff9cb6b046f97dd3c5fc65f5bbb2467d06ccb90` |

This docs PR is #11. It adds no runtime behaviour.

## 2. Remaining Phase 1 units

Dependency order: U9 → U10 → U11 → U12 → U13 → U14. U15 can follow U12.

### U9 — Close PR #10 / #9 non-blocking debt

**Goal.** Remove dead planform helpers, restore SAC continuity at the AP, make unused parameters either live or documented as inert, speed the bilge solve, and stop reporting false optimizer convergence.

**Inputs / outputs.** Same `HullParameters` → same `GeneratedHull` contract. Golden pins move only if the loft changes; this unit should keep the reference hull hydrostatics inside the existing classical-hull test windows.

**Touched.** `hull/parametric.py`, `hull/generator.py`, `fairing/optimizer.py`, `tests/test_classical_hull.py`, `tests/test_fairing_optimizer.py`.

**Exit gates.**

- `pytest tests/test_classical_hull.py tests/test_fairing_optimizer.py tests/test_review_round2_unit3.py`
- New tests: `test_sac_area_at_is_continuous_at_ap`; `test_unused_quintic_planform_helpers_are_gone` (or equivalent import check); `test_fairing_converged_false_when_iteration_budget_exhausted`
- `generate_hull` wall time on the canonical `21×13` grid is recorded in the PR; target is a measured drop from the ~2.3 s PR #10 review figure, without loosening SAC error gates
- Full suites in §6

**Risks.** Changing `_solve_floor_frac` / `_angle_turn` can move SAC error and bilge radius. Keep `test_round_bilge_section_has_no_pseudo_chine_spike` and the SAC RMS gate.

### U10 — Statement of Requirements and first-class primary targets

**Goal.** Add a hashed `StatementOfRequirements` record and make LCB, and optionally displacement, explicit targets instead of a constant and a derived volume.

**Inputs / outputs.** SoR JSON in; `PrimaryTargets` out, including the fields the classical sequence names. CLI: `python -m loftwright targets --sor <file>` (planned name; lock the name in the PR).

**Touched.** `domain/` (new record), `hull/parametric.py`, `cli.py`, `tests/`.

**Exit gates.**

- Named tests for SoR validation, hash stability, and `primary_targets` reading LCB from the SoR / parameters
- `python -m loftwright targets` emits single-line JSON, `ok: true` on stdout
- Existing `test_primary_targets_and_master_section_follow_classical_identities` still holds for the reference hull
- Schema bump policy: if `HullParameters` gains `lcb_pct_lwl`, legacy revisions without the field must keep their `content_sha256` (same pattern as `canoe_body_draft_m`)

**Risks.** Changing LCB or displacement changes the loft and every golden pin. Land U9 first so the loft is the one being retargeted.

### U11 — Persist stability, ratios, and SAC on the revision

**Goal.** `inspect` and `DesignRevision` carry the numbers the spiral needs: yacht ratios, SAC evaluation, and a GZ/AVS summary for a recorded mass case.

**Inputs / outputs.** Revision JSON gains optional hashed fields. Missing fields remain readable (legacy).

**Touched.** `domain/revision.py`, `pipeline.py`, `agent/tools.py`, `cli.py`, C# DTOs if the panel displays the new fields.

**Exit gates.**

- `test_design_revision_round_trip_preserves_hash` extended for the new fields
- `python -m loftwright inspect` includes the new objects
- `dotnet test src/rhino/Loftwright.Core.Tests --configuration Release`
- Legacy v1 revision without the new fields still loads (`test_legacy_v1_revision_without_canoe_body_draft_loads`)

**Risks.** Hash coverage. Any new field must be inside `content_sha256`. C# reader must ignore or require the fields consistently.

### U12 — Bind Rabl menu items to distinct operations

**Goal.** Each `RABL_MENU_ITEMS` action runs its named operation. Today every item plots `rabl-lines`.

**Inputs / outputs.** New CLI commands or a `rabl` subcommand that returns fairness report, batten residuals, offset table, conic sections, and fairing-pass suggestions as JSON. The Rhino command dispatches on `action_id`.

**Touched.** `cli.py`, `fairing/`, `LoftwrightRablCommand.cs`, `LoftwrightPanel.cs`, Core tests, `Fixtures/rabl_menu.json` only if the catalog changes.

**Exit gates.**

- `python -m loftwright export-rabl-menu` still equals `src/rhino/Loftwright.Core.Tests/Fixtures/rabl_menu.json`
- One CLI contract test per action id
- `test_export_rabl_menu_matches_python_catalog`
- CI job `rhino-dotnet` green

**Risks.** Expanding the C# bridge without bounded IO. Reuse `PythonBridgeClient` caps.

### U13 — Stage a faired surface as a revision

**Goal.** `fair` can propose a child revision. Accept remains the only write. The faired `.3dm` hash is stored as `exact_nurbs_3dm`.

**Inputs / outputs.** Base revision + `FairingOptimizerConfig` → staged proposal with before/after fairness and hydrostatics → accepted child revision.

**Touched.** `fairing/optimizer.py`, `agent/tools.py`, `pipeline.py`, `cli.py`.

**Exit gates.**

- Propose does not change `RevisionStore.list_revisions()`
- Accept writes a child whose parent is the base and whose mesh stays watertight
- Volume drift `<= 0.5%` and LCB drift `<= 0.5%` LWL, matching optimizer defaults
- `test_cli_fair_store_revision_and_symlink_output` still passes

**Risks.** The optimizer currently returns geometry without writing the store. Mixing that path with `accept_staged_edit` must not overwrite the base id.

### U14 — Design Spiral controller

**Goal.** Repeat generate → analyse → compare to SoR / envelope / SAC until a written convergence predicate holds, recording each accepted revision.

**Inputs / outputs.** SoR + store → lineage of revisions + a spiral report JSON.

**Touched.** New `src/loftwright/spiral.py`, `cli.py`, `tests/test_spiral.py`.

**Exit gates.**

- Named test: reference SoR converges within N iterations or stops with a structured reason
- Each step is an immutable revision; `get_lineage` reconstructs the spiral
- CLI `python -m loftwright spiral --store ... --sor ...` JSON contract

**Risks.** Hidden non-convergence if the predicate is only “envelope in band”. The predicate must name numeric tolerances (Cp, LCB, SAC RMS, fairness inflections).

### U15 — Put B09 on CI; define or retire B06/B07

**Goal.** `benchmarks/b09_wall_sided_gz.py` runs in CI. B06 and B07 are either specified and landed or explicitly retired in SPEC.

**Exit gates.** `.github/workflows/ci.yml` runs `python benchmarks/b09_wall_sided_gz.py`; SPEC table updated in the same PR.

**Risks.** None technical. Do not invent B06/B07 content without an owner definition.

## 3. Phase 2

Starts only after U14, unless the owner reorders.

### P2-U1 — DSYHS resistance regression (clean-room)

**Goal.** Implement the published Delft Systematic Yacht Hull Series resistance regression from the papers, not from GPL/AGPL code.

**Inputs / outputs.** `HydrostaticState` + `YachtRatios` + speed → residuary / frictional components JSON.

**Touched.** New `src/loftwright/hydrodynamics/`, tests with published sample points, CLI `resistance`.

**Exit gates.** Named tests against published DSYHS sample cases within a stated tolerance; B01–B05 unchanged; no new copyleft dependency.

**Risks.** Series applicability limits (Cp, LCB, B/T). The CLI must reject out-of-range hulls instead of extrapolating silently. Rights: cite the papers; do not copy a third-party implementation.

### P2-U2 — VPP coupling without ORC data

**Goal.** Couple resistance, sail coefficients from open sources, and GZ to a simple VPP. No ORC Sailor Services data.

**Exit gates.** Named test: reference hull polar JSON is deterministic; missing sail data fails closed; ORC ingest remains impossible (`restricted_data` stays false).

**Risks.** Sail-model provenance. Record every coefficient source in the rights manifest.

### P2-U3 — Hullwright browser workbench

**Goal.** Separate repo `dannySubsense/hullwright` consumes the Loftwright JSON contracts. This repo freezes those contracts and adds compatibility tests.

**Inputs / outputs.** Documented JSON schemas for `inspect`, `propose`, `accept`, `rabl-lines`, `precedents`, `stability`, `fair`, plus any U10–U14 commands.

**Touched (this repo).** `docs/`, CLI golden JSON fixtures, CI contract tests. UI lives in the other repo.

**Exit gates.** Fixture files of CLI stdout for the reference revision; a test that fails if a required key disappears.

**Risks.** AGPL contamination if a browser build vendors NavalToolbox. Hullwright must call the Apache-2.0 core only.

### P2-U4 — Scantlings: ISO 12215 and Gerr Scantling Number

**Goal.** Compute Gerr Scantling Number from published formulae and record ISO 12215 checks only from a licensed copy of the standard. Do not paste standard text into the repo.

**Exit gates.** Named tests for the Gerr number on the reference hull; ISO path refuses to run without a recorded license; no standard PDF in git.

**Risks.** ISO 12215 is copyrighted (rights manifest already notes this for Solar Proa’s citation JSON). Owner must obtain the standard before any ISO unit starts.

## 4. Phase 3 — Learn Mode

### P3-U1 — Lesson runner on live geometry

**Goal.** A CLI / panel mode that loads the active revision and runs a lesson against that mesh.

**Exit gates.** `python -m loftwright learn --lesson sac --default-hull` JSON; named test that the runner reads the generated SAC, not a canned curve.

### P3-U2 — First lesson: Sectional Area Curve

**Goal.** Interactive lesson covering Chapman, Simpson’s rules, the planimeter, wave-line theories, Taylor series, and a worked Simpson-versus-mesh comparison.

**Exit gates.** Named test `test_learn_sac_simpson_vs_mesh` pins Simpson stations-0..10 integral, mesh integral, and absolute difference for the reference hull. Lesson text in-repo names methods and history only; it does not name an individual instructor.

**Risks.** Historical claims need sources. Keep the numerical comparison as the merge gate.

## 5. Known non-blocking debt

Schedule after U9 unless a unit already touches the file.

| Source | Item | Suggested unit |
|---|---|---|
| PR #10 review | `sac_area_at` jump at `x == x_ap` (`0.059 m²` → `0.0`) | U9 |
| PR #10 review | 3D Cp saturates near `0.573` for `prismatic_target >= 0.58`; `_solve_sac_exponents` hits `alpha > 1.05` floor at `>= 0.62` and LCB shifts toward `53.7%` | U9 / U10 |
| PR #10 review | Unused quintic helpers (`_quintic_eval`, `_sample_quintic`, `_choose_beam_curvature`, `_dwl_planform`, `_deck_planform`, `_eval_planform`) and unused import `deck_half_beam_at_fp` | U9 |
| PR #10 review | Slow `_angle_turn` Python loops inside nested bisections; `generate_hull` ~2.26 s | U9 |
| PR #10 review | `freeboard_stern_m` and `rocker_bow_m` have no vertex effect; entry angle floors at `22.662°` | U9 (document or wire) |
| PR #9 review | `converged=True` hardcoded | U9 |
| PR #9 review | Degenerate `NurbsSurface` inputs leak `MeshError` / `RuntimeError` / `ValueError` instead of `FairingOptimizerError` | U9 |
| PR #9 review | Render scripts hardcode `/opt/cursor/artifacts` | U9 or a docs/scripts chore |
| Code on `main` | B09 is not in CI | U15 |
| Code on `main` | `DesignRevision` does not store stability, ratios, or SAC | U11 |
| Code on `main` | Rabl menu items all plot `rabl-lines` | U12 |
| Code on `main` | `fair` does not write a revision | U13 |
| Code on `main` | `RunResult` is unused | U11 or U14 |
| Code on `main` | No Statement of Requirements; LCB hardcoded `55.4` | U10 |
| ADR-001 | Status still “Proposed for adoption” | owner decision |
| PR #2 notes | Calendar-strict timestamps, SPDX allowlisting, Windows reserved names | later chore |

PR #9 blocking items (NurbsSurface fairing path; `--output-3dm` directory JSON error) were fixed before merge.

## 6. Workflow rules

1. Every PR gets independent code review before merge.
2. Only the owner merges.
3. CI jobs `test` and `rhino-dotnet` must be green.
4. Required local suites, from the repository root:

```sh
pytest tests/
PYTHONPATH=benchmarks pytest benchmarks/tests
pytest spikes/shipshape-adapter/tests
dotnet build src/rhino/Loftwright.sln --configuration Release
dotnet test src/rhino/Loftwright.Core.Tests --configuration Release
```

5. No outside sends, spending, or registrations (no package publish, no domain purchase, no third-party account signup) without the owner.
6. Golden-pin updates follow SPEC §7.
7. GPL/AGPL comparators stay out of the product tree.

## 7. Open questions for the owner

1. Should displacement / D/L become an input target, or stay derived from Cp, Cm, BWL, and canoe draft?
2. Should `lcb_pct_lwl` become a `HullParameters` / SoR field, replacing the `55.4` constant?
3. Is a fin keel in Phase 1 remaining work, or deferred until after the canoe-body spiral converges?
4. Keep the 21-station LOA loft, or add an explicit 11-station LWL construction grid?
5. What default mass case (VCG, LCG, displacement margin) should stability use when the CLI is not given `--vcg-m`?
6. Define B06 and B07, or retire those IDs in SPEC?
7. Adopt ADR-001 formally?
8. Should `freeboard_stern_m` and `rocker_bow_m` drive geometry again, or be removed from the public parameter set?
9. When does Hullwright start, and does it live only in `dannySubsense/hullwright`?
10. Is a licensed ISO 12215 copy available before P2-U4?
11. Confirm Learn Mode stays Phase 3 and that the first lesson is the SAC lesson in SPEC §11.

Proposed next three units after this docs PR: **U9** (debt), **U10** (SoR and primary targets), **U11** (persist analysis on the revision).
