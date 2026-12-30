# Trim-blend bow in Rhino 8

The cut is defined by plan half-breadth `h(z)`. On the default hull the stem half-breadth itself rises to about 14 mm near z = 0 and then falls to 10 mm. That stem shape is inherited from main. The stem half-breadth fall remains a target for the fairing tool.

`wedge_start_aft_of_fp_m` places the lower end of the cut. At the taper height, that end sits at `x = stem x - wedge_start_aft_of_fp_m`. On the default handles the start is x = 10.303 m, 0.45 m aft of the stem, at half-breadth 190.9 mm. `h(z)` starts at that half-breadth, rises by `profile_offset_m + wedge_offset_sheer_m` to the plan peak, and closes only above that peak. On the default handles the peak is at z = 1.240 m and the peak half-breadth is 210.9 mm. Above that height the bow closes toward the stem head, so the plan half-breadth must fall. That closing reversal is required. A dip before the maximum is not.

Each cut point is solved on the NURBS surface: the surface parameters `(u, v)` satisfy the sample height and `y = h(z)`, and the stored point is the surface evaluated there. The default cut and every handle-range corner lie on the surface within 1e-6 m.

The dip is measured as the drop below the running maximum half-breadth from the forefoot to the peak. A slow dip whose neighbouring steps are smaller than 0.1 mm still counts.

The default `profile_taper_end_z_m` is -0.15 m. With the wedge start placed aft of the stem, the keel at every allowed start is below -0.16 m, so the validated taper range does not clamp. If a requested taper end were below the keel at the placed start, the cut would start at that keel height and record the requested value, the used value, and the reason.

The default peak opening is 0.020 m of plan half-breadth: `profile_offset_m` 0.012 m plus `wedge_offset_sheer_m` 0.008 m. Girth from the stem is the surface distance from the stem to the cut point. It is reported with the cut and is not the quantity that defines the cut.

The Python generator does not build the bow surface. It writes the cut, the hull surfaces the command will split, and a locked copy of the untrimmed hull. `rhino3dm` cannot split a surface, so `bow::trimmed_hull` still holds the untrimmed NURBS until the command runs.

RhinoCommon cannot run on the CI agent. The blend surface, the seam angles, and the curvature mismatch are verified only when this command is run in Rhino 8.

## Run the command

1. Generate a hull with `bow_method="trim_blend"` and open the `.3dm`.
2. Confirm these layers exist: `bow::trimmed_hull`, `bow::cut`, and the locked `bow::reference_hull`.
3. Run `LoftwrightTrimBlendBow`.
4. Optional setting, shown before the build:
   - `RibbonWidth`: half-breadth of the stem ribbon, metres. Default 0.020.
5. The command does not expose bulge. The pinned RhinoCommon 8.36 `CreateBlendSurface` overload has no bulge argument, so a bulge option would not change the surface. After the command finishes, the designer can rebuild the blend with Rhino's interactive `_BlendSrf`, which has bulge sliders.
6. The command builds port and starboard before it adds either side to the document. If either side fails, the document is left unchanged. The `bow::result` and `bow::sections` layers are created only after both sides have built. On success it splits each side, deletes the nose, builds a ribbon off the stem curve along Y, blends the trimmed edge to the ribbon edge, and joins the result onto `bow::result`.
7. Waterplane sections of the blend are added on `bow::sections`. Select one and run `CurvatureGraph`.

The command asks for G2 (`Curvature`) first. If `CreateBlendSurface` returns nothing, it retries G1 (`Tangency`) and says so in the report.

## Read the report

The command window prints, for port and starboard:

- `continuity`: `Curvature` if G2 succeeded, otherwise `Tangency`.
- `max seam normal-angle jump deg`: largest angle between the trimmed-hull normal and the blend normal along the cut.
- `max seam curvature mismatch 1/m`: largest absolute difference of mean curvature across that seam.
- `max reference deviation outside cut m`: largest distance from the trimmed hull to the locked reference, ignoring points on the cut edge.

A usable seam is a small angle and a small curvature mismatch. The numbers are whatever Rhino measures on that run. They are not CI results.

## What CI checks

CI checks the cut samples, including the drop below the running maximum plan half-breadth and the distance from each cut sample to the hull surface, the ribbon rulings, and the report text. It does not run `Brep.Split`, `Brep.CreateBlendSurface`, or the seam measurement.
