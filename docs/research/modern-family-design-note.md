# Modern family design note

The 39 ft loft will keep two selectable section families. The present generator stays the Sysser canoe-stern family. The new family is the modern performance cruiser, built from one ND41 station-descriptor schedule. It becomes the default for the 39 ft offshore performance cruiser SOR after PR #13 lands. Until then this note and the data are the preparation. No generator code is changed here.

LCB is percent of LWL from the forward perpendicular. ND41 publishes LCB 0.457 LWL from the AP, which is 54.3 percent from the FP.

## Flare definition

The Sysser descriptor `flare_dwl_deg` is the section tangent at the DWL, in degrees from vertical, positive when half-breadth grows upward. The earlier ND41 comparison used a chord from 0.04 m to 0.18 m above the DWL. That was a different angle, and it produced the 9-15 deg versus 32-45 deg gap.

Recomputed on the tangent definition, Sysser stations 3 to 7 remain 31.8 to 45.0 deg. ND41 forward and midship curves, measured at two zooms, are about 21 to 36 deg. The two zooms differ by about 1 to 4 deg on most curves. The midship ND41 tangent is about 28 to 36 deg, close to the low end of the Sysser band, not 20 deg below it.

## Bilge radius

The earlier 0.16-0.25 m radii were pixel fits and are withdrawn. A circle fit on the widest immersed turns gives 0.80-1.02 m at the lower zoom and 0.53-1.03 m at the higher zoom. The spread is about 0.5 m, and the traces did not reach the published canoe draft. Sysser midship radius is 0.82-1.39 m. On this measurement the ND41 midship radius overlaps the lower Sysser band. It is not a tight number.

## Profile, coefficients, and volume

The profile station curves still cross the keel and the sheer, so those lines were not separated. Keel and sheer stay null.

ND41 does not publish Cm. Displacement 7742 kg, Cp 0.562, LWL 11.10 m, BWL 3.38 m, and canoe draft 0.47 m imply Cm 0.762. The station traces did not reach the keel consistently, so a measured station Cm cannot confirm that value. Cp and LCB stay the published values.

Volume map: scale x by 10.80/11.10, scale y by SOR BWL 3.242 / 3.38, then scale canoe depth so displacement is 8059 kg. The immersed vertical scale is 1.115. Canoe draft becomes 0.524 m. A uniform immersed vertical scale keeps Cp, Cm, and LCB. The SOR canoe draft is 0.557 m. ND41's own draft, scaled only with LWL, is 0.457 m. A 0.524 m canoe draft sits between those and is plausible for this hull. It is 0.033 m shallower than the SOR draft.

## Family schedule

The ND41 family data shape, to be filled when the generator is written:

- `family_id`: `nd41_performance_cruiser`
- `source`: citation, LWL scale, BWL scale, immersed depth scale
- `stations`: 11 rows from the AP to the FP, each with `x_over_lwl`, `dwl_half_breadth_m`, `deck_half_breadth_m`, `canoe_depth_m`, `flare_dwl_deg`, `bilge_radius_m`, `turn_z_m`, `cm`, and uncertainty
- `profile`: `keel_z_m` and `sheer_z_m` at the same stations, null until the profile can be separated
- `hydro_targets`: displacement 8059 kg, Cp 0.562, LCB 54.3 percent from the FP, Cm 0.762
- `sysser_cross_check`: stations 3 to 7 reported against the Sysser envelope, not gated

## Tests to gate on

- Every station is G1, angle jump at most 2 deg, at 21x13 and 41x25, except a declared chine.
- Each scheduled descriptor stays inside the measured value plus its uncertainty.
- The built SAC matches the schedule SAC within RMS 0.02 m2 at two grids.
- Displacement is 8059 kg within 1 percent. Cp stays within 0.005 of 0.562. LCB stays within 0.5 percent of 54.3 from the FP.
- Sysser midship radius, flare, and girth are reported for the ND41 family and do not fail the loft.

## Decision

Use option B as a second family, and make it the default for this SOR. Keep the Sysser path selectable. PR #13 is on main. The ND41 generator is `nd41_performance_cruiser`.

## Lower-section reconstruction

The ND41 body-plan traces stopped above the keel. A flat floor drawn under those traces made the sections about 12 percent too full: Cm read 0.853 against the 0.762 implied by the published displacement, Cp, LWL, BWL, and canoe draft.

The reconstruction keeps the measured DWL half-breadth and the measured DWL tangent. Below that, each station is a deadrise floor, a circular bilge, and a flare that meets the waterline. The floor angle is solved so the station area matches a local Cm. Midship Cm is 0.762. The run is slacker, and the entrance is a little fuller, so the SAC stays near the published Cp and the LCB stays near 54.3 percent from the FP.

The garboard angle is estimated. The traces did not support a measured deadrise. The bilge radius stays inside the two-zoom measurement spread of about 0.5 m. Canoe draft is not locked at 0.524 m. It is solved so displacement is 8059 kg, and the built draft is reported from that solve.

LCB and LCF are measured from the ND41 forward perpendicular, the same mark the loft uses. The earlier Sysser bow mark is not used for this family. The SOR LCB field stays 55.4.
