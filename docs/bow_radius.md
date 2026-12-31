# Bow radius in Rhino 8

The bow is defined by radius anchors on the stem edge. Each anchor is a normalised stem station `t` and a radius `R`. The cut is a result of that radius. The generator does not trim the hull.

`R(t)` between anchors is a PCHIP interpolant. The default anchors are non-decreasing, so the interpolant does not overshoot:

| t | R |
|---|---|
| 0.00 | 0.000 m |
| 0.25 | 0.012 m |
| 0.50 | 0.024 m |
| 0.75 | 0.034 m |
| 1.00 | 0.040 m |

`t = 0` is the stem station at the forefoot depth, `z = -0.15 m`. `t = 1` is the stem head. These radii are construction defaults, not precedent measurements. `R = 0` at the forefoot leaves the stem sharp there. `R = 0.040 m` at the sheer is a small rolled stem.

At each station the included angle is the angle between the port and starboard face directions. The rolling-ball setback is

```
setback = R / tan(included angle / 2)
```

The contact is the point on that side's surface at this surface distance from the stem edge. Above the stem-head station `u = 0.988` the surface parameterisation collapses, so the angle is taken from `u = 0.988`.

```
plan, looking down

        stem edge
            |
    --------+--------  port rail
   /        |        \
  /   R(t)  |         \
 /          |          \
port face   |    starboard face

profile

sheer  *  small R
       |
       |   rails follow the rolling-ball contacts
       |
forefoot *  R = 0
```

The included angle used for the setback is the angle between the faces. It is not the angle between the face normals. On the default hull at z = 0.013 m, the face angle is 128.6 deg and the angle between the outward normals is 51.4 deg.

The waterline half-angle of entry is measured separately, from the port waterline tangent at the stem. The design DWL half-angle at the forward perpendicular is 22.25 deg. The built stem waterline does not keep that angle:

| z m | waterline half-entry deg | included face angle deg |
|---|---|---|
| -0.150 | 24.80 | 127.98 |
| 0.013 | 4.10 | 128.62 |
| 0.190 | 39.12 | 98.43 |
| 0.371 | 71.08 | 150.55 |
| 0.535 | 83.47 | 169.90 |
| 0.699 | 89.08 | 178.87 |
| 0.863 | 88.65 | 176.58 |
| 1.049 | 87.69 | 175.28 |
| 1.208 | 89.63 | 178.84 |
| 1.380 | 28.90 | 167.80 |

At z = 0.013 m the waterline half-entry is 4.10 deg, so the waterlines meet at about 8 deg. That is not the 128.6 deg face angle. The stem is raked, and the waterplane cut is not the plane normal to the stem edge. Above about z = 0.5 m the waterline half-entry is 83 to 90 deg, and the face angle is 170 to 179 deg. That is a blunt entry. A half-entry near 90 deg means the waterline leaves the stem nearly athwartships. It does not mean the faces are parallel to the centreplane.

The rolling-ball setback therefore rises to about 18.7 mm and then falls below 1 mm. The measured drop below the running maximum is about 18.4 mm. That drop is reported. It is not clamped away. The inherited stem half-breadth rise to 14 mm near z = 0 and fall to 10 mm remains a fairing-tool target.

Where the face derivative collapses, the included angle is bridged from the neighbouring stations that still have a usable face angle. That keeps a bad derivative from throwing the rail off the stem.

Each rail sample is the surface evaluated at its solved `(u, v)`. The default rails lie on the hull within 1e-6 m.

## Files the generator writes

Generate with `bow_method="radius"`. The `.3dm` then contains:

- `bow::rails`: port and starboard 3D rails, their UV polylines, and the stem edge
- `bow::anchors`: one point per anchor, with user text `t=...;R=...;z=...`
- `bow::reference_hull`: a locked copy of the untrimmed sides

The hull layers are unchanged. `rhino3dm` cannot fillet or trim.

## Run the command

1. Open the `.3dm`.
2. Move an anchor, or edit its `R` user text. Keep `t` increasing and `R` non-decreasing.
3. Run `LoftwrightBowRadius`. The default action writes a preview on `bow::preview` and leaves the hull unchanged. Running the command again replaces that preview.
4. Set `Commit` to `Commit` to write the joined result on `bow::result`. The original hull stays in the document. If the commit build fails, `bow::result` is not written.

The primary preview route is `Brep.CreateFilletEdgesVariableRadius`, which RhinoCommon 8.36 provides, with `BlendType.Fillet` and `RailType.RollingBall`. If the port and starboard sides do not join on a stem edge, or the fillet returns nothing, the command trims at the rails and blends with `Brep.CreateBlendSurface`.

## Read the report

- `route`: the fillet route, or the rail-trim fallback
- `max seam normal-angle jump deg`
- `max seam curvature mismatch 1/m`
- `max reference deviation outside rails m`
- requested `R` and built `R` at each anchor

These numbers are measured only when the command runs in Rhino 8. CI compiles the command and checks the rail samples. It does not run the fillet.

## What CI checks

CI checks the PCHIP radius law, the setback formula, the rail-to-surface distance, the reported setback drop, the anchor sweep, and the report text.
