# Precedent section geometry

This directory holds real canoe-body stations used to judge whether a generated
hull looks like a boat of a stated type. It is research data for the classical
sequence, not a generator input.

## Contents

- `schema.json` — dataset contract
- `sections.json` — stations 0..10 of LWL, station 0 aft, with half-breadth and
  `z` in metres. Overlay drawings scale each hull uniformly to the 39 ft LWL
  and keep equal aspect. They do not divide `y` by BWL and `z` by Tc.
- `offsets/` — transcribed public-domain HAER offset tables used to build the
  historic hulls
- `ends.json`, `end_sections.json`, `modern_ends.json`, `nd41_stations.json`,
  `yd41_closing_slopes.json`, `yd41_forefoot.json` — measure-only bow, stern,
  and family numbers. They are reference data, not generator inputs.

## Licenses

| Hull | Source | License | Geometry |
|---|---|---|---|
| DSYHS Sysser 01, 25, 32, 44, 46, 47, 48, 50 | IGES geometry DOI 10.4121/21501330; hydrostatics DOI 10.4121/21501375 | CC0-1.0 | IGES NURBS stations, scaled to 10 m LWL |
| R-Boat *Pirate*, HAER WA-187 | [LoC wa0864](https://www.loc.gov/item/wa0864/) | US federal public domain | HAER WA-187 sheet 2 of 8, table of offsets |
| Sloop *Kathleen*, HAER CA-2299 | [LoC ca3967](https://www.loc.gov/pictures/item/ca3967/); TIFF [00003a.tif](https://cdn.loc.gov/master/pnp/habshaer/ca/ca3900/ca3967/sheet/00003a.tif) | US federal public domain | HAER CA-2299 sheet 3, As-Is Body Plan (2012). A readable copy is `sources/kathleen_ca2299_sheet3.jpg`. |

Reproduce the DSYHS stations from the CC0 IGES archive with
`scripts/reproduce_precedent_sections.py --iges-dir /path/to/IGS`. The rebuilt
`sections.json` matches the committed file.

Kathleen offsets are transcribed from HAER CA-2299 sheet 3. Native station 10
(dataset station 0 after the bow-to-stern remap) has a blank rabbet and a
blank half-siding on that sheet. HAER note 6 places station 10 at the
horn-timber / FWL intersection, so a station with a blank rabbet starts at
the FWL (34 in) on the centreline. Waterline offsets below that start, and
blank waterline cells, are omitted. The first tabulated half-breadth on
station 10 is the 40 in waterline. Station 5 starboard deck sheer is 6-5-4
in the forebody table and 6-5-5 in the afterbody table; the offsets use
6-5-4.

The Delft IGES files and HAER scans are not committed. No ORC data are used.

`ends.json` records bow and stern descriptors. DSYHS values are measured
from the IGES surfaces. A quantity the source cannot support is null.
These files are reference measurements. They are not generator inputs.

`dsyhs_stem_entry.json` records stem waterline half-entry on Sysser 01, 25,
44, 46, 47 and 48, scaled to LWL 10.80 m. The half-entry is the chord angle
over 50, 100 and 200 mm of arc aft of the stem. The per-height bands in that
file are the target for the local bow rebuild.

## Families

Sections vary. The dataset keeps families separate:

- `modern_performance_cruiser` — DSYHS Series 4 relatives with D/L about 174–184
- `light_modern_cruiser_racer` — DSYHS Sysser 25
- `ims_cruiser_racer` — DSYHS Sysser 44
- `ior_cruiser_racer` — DSYHS Sysser 01
- `firm_bilge_performance` — DSYHS Sysser 50
- `shallow_firm_bilge` — DSYHS Sysser 32
- `wineglass_r_class` — *Pirate*
- `shoal_centerboard` — *Kathleen*

Published lines for Arcona, X-Yachts, Solaris, J/121, JPK 1180, and
Hallberg-Rassy 370 are not openly available here. Those boats set the
parametric peer set. The section overlay uses the closest open geometry.
