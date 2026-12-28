# Stage 0 precedents

This directory holds the built-vessel precedent dataset used by Loftwright
Stage 0 Parametric Study. Designers consult comparable published vessels
before entering the Design Spiral: principal dimensions, displacement,
ballast, sail area or power, and the ratios and coefficients those figures
imply. The study returns peer-set quantiles so starting targets can be
chosen from real boats rather than from an empty page.

## Schema version 1.0

`schema.json` is the JSON Schema (`schema_version: "1.0"`). Unknown or
unpublished values are `null`. Additional properties are allowed so later
vessel types can grow without breaking readers; prefer namespaced keys
under `extensions`.

The seed file `seed_vessels.json` contains 48 records:

- 12 `racing_sail`
- 12 `racer_cruiser`
- 12 `cruising_sail`
- 12 `powerboat`, covering `displacement`, `semi_displacement`, and
  `planing` hull regimes

SI units are used except speeds (knots) and range (nautical miles). Each
record keeps the original published figures in `provenance.original_values`.

## Provenance and legal policy

Every vessel is taken from publicly published builder, designer, class, or
archive specifications. Each record carries a source URL, source name,
source type, retrieval date, confidence, and the measurement basis for
displacement and sail area.

Do not scrape permission-gated databases such as ORC Sailor Services
without formal developer authorization. ORC certificate files, rating
tables, and other restricted ORC datasets stay excluded, matching
`docs/adr/002-agentic-fairing-loop.md`.

Load and query the dataset with `loftwright.precedents` or:

```sh
python -m loftwright precedents --class cruising_sail --loa-min 10 --loa-max 14
```
