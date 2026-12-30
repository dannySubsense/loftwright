# Trim-blend bow in Rhino 8

The cut half-breadth rises through the forefoot to one maximum near z = 1.09 m. Above that height the bow closes toward the stem head, so the plan half-breadth must fall. That closing reversal is required. A dip before the maximum is not.

At a fixed small girth the default hull waterline half-breadth itself dips near z = 0. If `profile_taper_end_z_m` is below -0.16 m, `s(z)` is still only a few millimetres there, the cut follows that dip, and the plan half-breadth gets a local minimum. The validated taper range therefore starts at -0.16 m.

The Python generator does not build the bow surface. It writes the girth-setback cut, the hull surfaces the command will split, and a locked copy of the untrimmed hull. `rhino3dm` cannot split a surface, so `bow::trimmed_hull` still holds the untrimmed NURBS until the command runs.

RhinoCommon cannot run on the CI agent. The blend surface, the seam angles, and the curvature mismatch are verified only when this command is run in Rhino 8.

## Run the command

1. Generate a hull with `bow_method="trim_blend"` and open the `.3dm`.
2. Confirm these layers exist: `bow::trimmed_hull`, `bow::cut`, and the locked `bow::reference_hull`.
3. Run `LoftwrightTrimBlendBow`.
4. Optional settings, shown before the build:
   - `BulgeTrimmed` and `BulgeRibbon`: requested BlendSrf tangent magnitudes. Default 1. The pinned RhinoCommon 8.36 `CreateBlendSurface` overload has no bulge argument, so the command records the request and builds the blend with Rhino's default shape.
   - `RibbonWidth`: half-breadth of the stem ribbon, metres. Default 0.020.
5. The command splits each side, deletes the nose, builds a ribbon off the stem curve along Y, blends the trimmed edge to the ribbon edge, and joins the result onto `bow::result`.
6. Waterplane sections of the blend are added on `bow::sections`. Select one and run `CurvatureGraph`.

The command asks for G2 (`Curvature`) first. If `CreateBlendSurface` returns nothing, it retries G1 (`Tangency`) and says so in the report.

## Read the report

The command window prints, for port and starboard:

- `continuity`: `Curvature` if G2 succeeded, otherwise `Tangency`.
- `max seam normal-angle jump deg`: largest angle between the trimmed-hull normal and the blend normal along the cut.
- `max seam curvature mismatch 1/m`: largest absolute difference of mean curvature across that seam.
- `max reference deviation outside cut m`: largest distance from the trimmed hull to the locked reference, ignoring points on the cut edge.

A usable seam is a small angle and a small curvature mismatch. The numbers are whatever Rhino measures on that run. They are not CI results.

## What CI checks

CI checks the cut samples, the ribbon rulings, and the report text. It does not run `Brep.Split`, `Brep.CreateBlendSurface`, or the seam measurement.
