# Precedent sections for the 39 ft reference hull

Status: research unit. The generator is unchanged.

The owner’s critique is that the current sections do not look like a performance
cruiser: the turn of the bilge reads as a tight knuckle, and the forward
stations carry a flare break above the DWL. This note checks that critique
against real section geometry. It does not redesign the loft.

## Design sequence this overlay belongs to

Shape has to follow the boat, not a coefficient target alone.

1. **Statement of Requirements.** `data/sor/offshore-39.yaml` is a DRAFT filled
   only from facts already in the repository. Open fields are blank.
2. **Parametric study.** Comparable boats are selected by type, LWL,
   displacement / D/L, and SA/D where the seed records those values.
3. **Precedent family and hulls.** Section shape is taken from that family,
   including the spread from bow to stern.
4. **Sections and SAC.** Stations and the sectional-area curve are judged
   against the chosen hulls.
5. **Fairing and hydrostatics.** Fairness and hydrostatics come after the
   sections look like the intended type.
6. **Design spiral.** Requirements, ratios, sections, and hydrostatics are
   revised together.

The acceptance gate proposed for the next unit is: the new sections sit inside
the envelope of the chosen precedent family. A single universal descriptor band
is the wrong gate, because bilge character changes with purpose.

## Working target used for this overlay

Until the owner edits the SOR, the comparison uses a mid-class 39 ft offshore
performance cruiser: Arcona 385/415, X-Yachts X4⁰, and Solaris 40, with J/121
and JPK 1180 as the lighter bound and Hallberg-Rassy 370 as the cruiser bound.
Those boats are in `data/precedents/seed_vessels.json`. Their published lines
are not in this dataset.

The closest openly licensed section geometry in the same D/L and Cp region is
the Delft Systematic Yacht Hull Series, Series 4, Sysser 46, 47, and 48
(CC0-1.0, DOI 10.4121/21501375). They are relatives, not copies of the named
production boats.

| Peer | LWL m | Disp. kg | D/L | SA/D |
|---|---:|---:|---:|---:|
| Arcona 385 | 10.60 | 6850 | 160.3 | 24.80 |
| Arcona 415 | 11.20 | 8370 | 166.0 | 25.15 |
| X-Yachts X4⁰ | 10.40 | 8100 | 200.7 | blank |
| Solaris 40 | 11.70 | 9400 | 163.6 | 22.82 |
| JPK 1180 | 10.39 | 5900 | 146.6 | 27.71 |
| J/121 | 11.06 | 5851 | 120.4 | 23.53 |
| Hallberg-Rassy 370 | 10.59 | 8000 | 187.7 | 19.57 |
| Current reference hull, derived | 10.80 | 7959 | 176.1 | blank |

X4⁰ has no sail area in the seed, so its SA/D stays blank. The current hull has
no sail-area or ballast figures in the repository.

Plots: `docs/renders/parametric_dl_sad.png`, `docs/renders/parametric_lwl_disp.png`.

The current hull’s derived D/L, 176, sits inside the mid-class D/L band. The
section question is separate: do the stations look like that type?

## What section character means for purpose

A straight deadrise run is legitimate when it turns through the waterline on a
generous curve. The defect is a tight radius, not straightness itself.

Two useful poles, both present in the precedents:

- **Wide and flat.** Higher BWL/Tc, a firm but generous turn near or above the
  waterline, and usually a lower or moderate Cm. This supports speed: less
  wetted depth for the beam, a longer waterline beam, and a turn that does not
  dump volume into a hard corner. The cost is less interior volume low down and
  a quicker roll unless the keel and ballast do that work.
- **Full and round.** Lower BWL/Tc, higher Cm, and a slack turn. This supports
  cruising load, tankage, equipment, and easier motion. The cost is more
  canoe-body drag and a heavier, slower boat for the same length.

Purpose shows up in the numbers, not in one canonical midship.

Read the station descriptors against that purpose:

- **BWL/Tc.** A high ratio is a wide, shallow canoe body. It helps initial
  stability and waterline beam for speed, and it reduces canoe-body depth.
- **Cm.** Higher Cm carries volume for load, tanks, and equipment. Lower Cm
  sheds immersed area and usually goes with a faster, lighter boat.
- **Deadrise.** A straight floor is acceptable. What matters is the radius and
  length of the turn that follows it.
- **Turn location relative to the DWL.** A performance section often finishes
  the turn near or above the waterline. A slack cruising turn usually sits
  lower and rounder.
- **Minimum bilge radius and turn girth.** A generous radius spread over a long
  girth is a fair bilge. A small radius over a short girth is the knuckle in
  the current loft.
- **Flare at the waterline.** Flare affects reserve buoyancy, spray, and the
  topside line. A sudden change from a wall-sided waterline to a flared sheer
  reads as a knuckle above the DWL.

Those numbers also map to resistance, rolling, and volume. Wide beam and a
firm generous turn favour speed and form stability. Full round sections favour
volume and a slower roll. A tight bilge corner adds neither the speed of a
fair performance section nor the volume of a slack cruising section.

## Precedent families

Stations run from 0 at the aft end of the LWL to 10 at the forward end.
Each station records BWL/Tc, Cm, deadrise, turn location relative to the DWL,
minimum bilge radius, the girth over which that turn happens, and flare at the
waterline. Station beam/depth and immersed fullness are kept beside the hull
BWL/Tc and Cm. Descriptors below are midship, station 5, unless noted. HAER
curvature is limited by offset spacing; Delft stations come from the CC0 NURBS
surfaces. Kathleen stations start at the recorded half-siding, so the body-plan
overlay does not invent a centreline closure.

| Family | Hull | BWL/Tc | Cm | Deadrise deg | Turn z/depth | Min bilge radius m | Turn girth m | Flare at WL deg | Section fullness |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Modern performance cruiser | Sysser 46 | 5.57 | 0.712 | 0.4 | +0.04 | 0.899 | 1.238 | 37.4 | 0.730 |
| Modern performance cruiser | Sysser 47 | 6.08 | 0.749 | 0.5 | -0.36 | 0.954 | 0.938 | 35.0 | 0.748 |
| Modern performance cruiser | Sysser 48 | 5.81 | 0.725 | 0.5 | -0.14 | 0.920 | 1.007 | 35.2 | 0.755 |
| Light modern cruiser-racer | Sysser 25 | 5.35 | 0.727 | 0.8 | -0.33 | 0.577 | 0.543 | 30.8 | 0.743 |
| IMS cruiser-racer | Sysser 44 | 4.42 | 0.712 | 0.4 | +0.01 | 1.139 | 1.766 | 32.0 | 0.731 |
| IOR cruiser-racer | Sysser 01 | 4.01 | 0.646 | 12.9 | +0.04 | 1.125 | 1.461 | 36.8 | 0.641 |
| Firm-bilge performance | Sysser 50 | 6.37 | 0.777 | 1.5 | -0.45 | 0.953 | 0.946 | 37.1 | 0.742 |
| Shallow firm bilge | Sysser 32 | 10.94 | 0.751 | 0.2 | -0.09 | 0.398 | 0.396 | 45.5 | 0.764 |
| Wineglass R-class | Pirate | 1.32 | 0.264 | 79.9 | -0.41 | 0.401 | 0.161 | 36.0 | 0.316 |
| Shoal centerboard | Kathleen | 4.12 | 0.508 | 29.9 | +0.04 | 0.419 | 0.200 | 46.5 | 0.496 |
| Current 39 ft | reference loft | 5.00 | 0.68 target | 14.9 | -0.32 | 0.240 | 0.236 | 18.3 | 0.655 |

`turn z/depth` is 0 at the DWL and -1 at the local keel. A positive value means
the tightest part of the turn sits above the waterline.

The modern performance-cruiser relatives are wide and nearly flat in the floor,
then turn over about 0.9–1.2 m of girth with a radius near 0.9 m. The turn
finishes near the waterline. Flare at the DWL is about 35–37°. That is a
speed-oriented canoe body with enough fullness for a cruiser-racer, not a
slack wineglass and not a hard chine.

Sysser 01 is the older IOR pole: more deadrise, lower BWL/Tc, lower fullness,
and still a generous radius. Pirate is a deep wineglass with a hollow garboard
into the ballast keel. Kathleen is a shoal centerboard hull with a firm turn
and a wide, shallow body. Sysser 32 is the extreme shallow end of the Delft
range. None of those is the mid-class target, and the current hull does not
match them either.

## Where the current sections miss the target type

Overlay: `docs/renders/overlay_target_performance_cruiser.png` and
`docs/renders/overlay_modern_performance_cruiser.png`.
Curvature: `docs/renders/curvature_along_girth.png`.

The current midship is not a performance-cruiser section of the Sysser 46/47/48
type.

- **Bilge radius.** Current station 5 radius is 0.240 m. The target family
  spans 0.899–0.954 m. The current turn is about one quarter of that radius.
- **Turn length.** Current turn girth is 0.236 m. The target family spans
  0.938–1.238 m. The current curve is a short corner, not a long turn.
- **Curvature spike.** Current station 5 spike ratio is 16.5. The target family
  spans 2.2–2.9. The curvature plot shows a narrow spike where the Delft
  sections carry a broad, low hump.
- **Floor.** Current deadrise is 14.9°. The target relatives are essentially
  flat, 0.4–0.5°. A 14° floor could still be legitimate if the turn were
  generous. Here the straight floor meets a tight radius, so the eye reads a
  knuckle.
- **Fullness and beam.** Current station fullness is 0.655 and BWL/Tc is 5.00.
  The target family is fuller, 0.730–0.755, and wider for its canoe draft,
  BWL/Tc 5.57–6.08. The current body is neither the wide flat performance
  section nor a slack cruising section.
- **Flare at the DWL.** Current flare stays near 18° from station 1 through
  station 9. The target family is about 35–37° at midship. The current topside
  then stiffens toward the sheer, which is the flare break the owner marked on
  the forward stations.
- **Forward stations.** At station 8 the current radius falls to 0.122 m and
  the spike ratio rises to 28.3. The target relatives still turn over 0.6 m or
  more of girth. The knuckle is stronger forward, not only at midship.
- **Ends.** Station 0 spike ratio is 917 because the aft station collapses onto
  a tiny immersed corner. That is a generator end condition, not a canoe-body
  family trait.

The same current stations also fall outside the IOR, IMS, wineglass, and
centerboard families. The closest numerical neighbour on radius alone is the
shallow Sysser 32, and that hull is a different type: BWL/Tc 10.9 and a much
flatter, wider body. Resemblance to a shallow skiff section is not a pass.

Family overlays:

- `docs/renders/overlay_light_modern_cruiser_racer.png`
- `docs/renders/overlay_ims_cruiser_racer.png`
- `docs/renders/overlay_ior_cruiser_racer.png`
- `docs/renders/overlay_firm_bilge_performance.png`
- `docs/renders/overlay_shallow_firm_bilge.png`
- `docs/renders/overlay_wineglass_r_class.png`
- `docs/renders/overlay_shoal_centerboard.png`

## Proposed acceptance gate for step 2

After a family is chosen from the SOR and the parametric study, each station
descriptor should lie inside that family’s observed min/max envelope, reported
per station and per hull. For the working target family, station 5 currently
fails radius, turn girth, spike ratio, deadrise, fullness, BWL/Tc, and flare.

The gate is the chosen family envelope. It is not a universal band copied from
one Delft parent.

## Step 2 proposal

Replace the primitive stack — straight deadrise, short bilge turn, straight
flared topside — with one fair master-section curve and a small set of handles:

- floor angle, including a nearly flat floor
- turn start and turn end, so the curve can run through the waterline
- minimum turn radius and the girth of the turn
- waterline half-breadth and flare
- section fullness

Those handles have to span the recorded families: wineglass with hollow
garboard, slack IOR/IMS turn, and the wide firm-but-generous performance
cruiser turn. The designer, or the SOR, picks or blends a family. The current
14° floor is allowed only if the following turn is as generous as the chosen
family.

## Gaps

- No open lines were found for Arcona 385/415, X-Yachts X4⁰, Solaris 40, J/121,
  JPK 1180, or Hallberg-Rassy 370. The overlay uses Delft relatives.
- Kathleen and Pirate offsets are as-measured HAER tables, then lightly faired
  through the tabulated points. Their curvature is coarser than the Delft
  surfaces.
- Current-hull SA/D, ballast ratio, VCG, and AVS targets are blank in the DRAFT
  SOR because the repository does not record them.
- Cp and Cm for the production peers are unpublished in the seed and stay null.

## Provenance

| Hull | Source | License | How geometry was obtained |
|---|---|---|---|
| DSYHS Sysser 01, 25, 32, 44, 46, 47, 48, 50 | 4TU.ResearchData DOI 10.4121/21501375 | CC0-1.0 | IGES NURBS evaluation and station cuts, scaled to 10 m LWL |
| R-Boat Pirate, HAER WA-187 | Library of Congress | US federal public domain | Transcribed table of offsets |
| Sloop Kathleen, HAER CA-2299 | Library of Congress | US federal public domain | Transcribed as-is offset table |

No ORC files, rating data, or copyrighted production lines drawings are in this
dataset.
