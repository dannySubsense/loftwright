# Fairness observations on main 5e980f4

These notes are inputs for a later incremental fairing tool. They record
features that are already on the accepted main hull at `5e980f4`. The bow
forefoot change does not fair them.

The comparison used the same 400 by 120 zebra and reflection sampling on
main and on the forefoot hull, with 32 stripes and light direction
`[0.04, -0.18, 0.98]`.

## Design-waterline knot

The section polyline is joined at the design waterline. Across that knot
the section tangent changes by up to 5.5 deg. A nearby knot changes by
2.1 deg.

Surface normals sampled about 10 mm above and below `z = 0` change by up
to 7.0 deg, with a median near 3 deg. The same band is visible in the
zebra render on main. It is the local section turning through the
waterline, not a hard patch seam.

## Topside lumps

The topside zebra and reflection renders show lumps near `x = 3.3 m`,
`x = 6.0 m`, and `x = 8.0 m`. The same lumps are present on main.

## Topside ripple

A curvature spectrum of the `z = 0.40 m` waterline peaks at a wavelength
of 0.69 m. The 21-station body spacing is about 0.74 m, so this ripple
sits near the station spacing. Lower waterlines do not: the `z = -0.30 m`
peak is 7.84 m, and the design-waterline peak is 8.99 m. The `y = 0.40 m`
buttock peak is 4.49 m.

## Reflection loops

The half-breadth reflection lines close into loops near `x = 5–7 m`. The
same loops are present on main.

## What a later fairing pass should measure

A nudge tool should be able to show, before and after a control-point or
section-point move:

- section tangent change across the design-waterline knot, against the
  2.1 deg nearby-knot figure
- normal change across `z = 0`
- curvature along the `z = 0.40 m` waterline, including the 0.69 m peak
- the reflection-line loops near `x = 5–7 m`
