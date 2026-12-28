# ADR-002: Three-layer agentic fairing loop

- Status: Accepted for Phase 1 Unit 3
- Date: 28 December 2026
- Scope: Loftwright hull fairing, analysis, and staged agent edits

## Decision

Fair a hull through three independent layers that an agent may read and
propose against, but may not silently rewrite:

1. **Mathematical fairness and S. S. Rabl diagonals.** Extract stations,
   waterlines, buttocks, and body-plan diagonals. Measure discrete
   curvature, inflection counts, curvature jumps, strain energy
   (`integral of kappa^2 ds`), leave-one-out batten residuals, and
   cross-view consistency. Rabl's 1941 methods are graphical; every
   numerical tolerance used here is an explicit Loftwright engineering
   choice, documented beside the diagnostic.
2. **Live hydrostatics and hydrodynamics coupling.** Recompute upright
   DWL hydrostatics and classic yacht ratios (`Cb`, `Cp`, `Cm`, `Cwp`,
   D/L, L/B, B/T, LCB, LCF, wetted-surface ratio, sectional-area curve)
   after every staged parameter change. Layer 2 reports the numbers; it
   does not invent a resistance or VPP model in this unit.
3. **Curated hull-class envelopes and verified open datasets.** Compare
   the live coefficients with transparent, editable bands for
   `offshore_cruiser`, `cruiser_racer`, `light_racer`, and
   `heavy_traditional_cruiser`. The bands are public design targets.
   They are not fitted by opaque machine learning.

ORC certificate data are **explicitly excluded**. Loftwright will not
ingest, scrape, or reconstruct ORC rating files, VPP tables, or other
restricted ORC datasets unless a formal license is obtained and recorded
in the rights manifest.

## Agent tool boundary

The agent surface is three tools:

- `inspect_revision(store, revision_id)` reads one stored revision and
  returns parameters, hydrostatics, yacht ratios, `FairnessDiagnostics`,
  and the hull-class envelope comparison. It does not write.
- `propose_staged_edit(store, base_revision_id, param_overrides, rationale)`
  builds a candidate in memory. It must not mutate `base_revision_id` and
  must not commit to `RevisionStore`. The return value is a side-by-side
  before/after of hydrostatics, ratios, fairness, and envelope deltas.
- `accept_staged_edit(store, staged_proposal)` is the only commit path.
  It writes a new immutable `DesignRevision` whose `parent_revision_id`
  is the inspected base. Existing revision ids remain unwritable.

A rationale is required. Unknown parameter names are rejected. Legacy
`loftwright.revision.v1` records stay readable; generation still refuses
a missing `canoe_body_draft_m`.

## Consequences

- Fairing suggestions name stations and metrics; they do not move NURBS
  control points until a later unit binds the Rhino workbench to
  `RABL_MENU_ITEMS`.
- Envelope bands can be edited in `src/loftwright/envelopes/classes.py`
  without retraining a model.
- Any future hydrodynamic layer (resistance, seakeeping, or a licensed
  VPP) must consume the same SI / ADR-001 records and must not weaken
  the ORC exclusion.
