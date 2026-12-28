# Stage 0 precedents dataset

This directory holds the Stage 0 Parametric Study seed used before a hull
enters the Design Spiral. The study compares a candidate against published
built vessels: principal dimensions, displacement, ballast, sail area,
reported coefficients, and derived ratios such as D/L, SA/D, LWL/Beam, and
speed-length ratio. Those peer ranges are starting targets, not a substitute
for later hydrostatic or fairing work.

## Schema version 1.0

`schema.json` is JSON Schema draft 2020-12 with `schema_version: "1.0"`.
Unknown or unpublished values are stored as `null`. Additional properties
are allowed so later vessel types can grow without breaking readers;
prefer namespaced keys under `extensions`.

The seed file `seed_vessels.json` contains 48 records:

- 12 `racing_sail`
- 12 `racer_cruiser`
- 12 `cruising_sail`
- 12 `powerboat`, covering `displacement`, `semi_displacement`, and `planing`

SI units are used except speeds (knots) and range (nautical miles). Each
record keeps the original published figures in `provenance.original_values`.

## Provenance and legal policy

Every vessel carries a source URL, source name, source type, retrieval date,
confidence, and measurement notes. Records are taken only from publicly
published builder, designer, class-rule, or open-archive specifications.

Do not scrape permission-gated databases such as ORC Sailor Services, and do
not reconstruct restricted rating files, unless a formal developer
authorization is obtained and recorded in the rights manifest. Missing
measurements stay `null`; they are never filled from a gated source or from
an inferred sister ship.

Load and query the dataset with `loftwright.precedents` or
`python -m loftwright precedents`.
