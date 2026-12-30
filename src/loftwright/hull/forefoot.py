"""Local stem transition above the forward perpendicular.

The underwater rocker stays the family curve. The stem leaves the FP on the
rocker tangent. The forefoot radius sets the stem-head slope so the head
does not flatten. A larger radius keeps the head closer to the old ease-out.
"""

from __future__ import annotations

from loftwright.domain.hull import HullParameters
from loftwright.hull.parametric import hull_layout, sheer_z

DEFAULT_FOREFOOT_RADIUS_M = 0.16
FOREFOOT_RADIUS_RANGE_M = (0.08, 0.28)


def _cubic(x: float, x0: float, z0: float, slope0: float, x1: float, z1: float, slope1: float) -> float:
    span = max(x1 - x0, 1e-9)
    t = min(1.0, max(0.0, (x - x0) / span))
    t2 = t * t
    t3 = t2 * t
    return float(
        (2.0 * t3 - 3.0 * t2 + 1.0) * z0
        + (t3 - 2.0 * t2 + t) * slope0 * span
        + (-2.0 * t3 + 3.0 * t2) * z1
        + (t3 - t2) * slope1 * span
    )


def stem_z(params: HullParameters, x: float, *, rocker_slope_fp: float) -> float:
    """Stem height forward of the FP."""
    layout = hull_layout(params)
    x_fp = float(layout.x_fp)
    x_head = float(layout.x_bow)
    z_head = float(sheer_z(params, layout.x_bow))
    # Main used end slope 0, which flattened the stem head. The radius sets
    # a modest non-zero head slope. Default 0.16 m gives 0.75.
    slope_head = min(1.2, max(0.45, 0.12 / max(float(params.forefoot_radius_m), 1e-6)))
    return _cubic(
        float(x),
        x_fp,
        0.0,
        float(rocker_slope_fp),
        x_head,
        z_head,
        slope_head,
    )
