"""Family LCB targets. Percent of LWL from the forward perpendicular."""

from __future__ import annotations

# Allowed band for the LCB parameter on this hull.
LCB_BAND_PCT = (53.0, 55.5)

# Precedent target and the source it comes from. IOR sections integrate to
# 52.13, outside the band, so that family's default sits on the near edge.
FAMILY_LCB = {
    "modern_performance_cruiser": (
        53.25,
        "Closed Sysser 46/47/48 station integrals; blended shape LCB 53.25% LWL from the FP.",
    ),
    "nd41_performance_cruiser": (
        54.3,
        "Allroth & Wu 2013, Chalmers ND41, published LCB 0.457 LWL from the AP, 54.3% from the FP.",
    ),
    "ior_cruiser_racer": (
        53.0,
        "Measured IOR family SAC integrates to 52.13% LWL from the FP, outside the 53.0-55.5 band; the default is the near edge of that band.",
    ),
}


def family_lcb_target(section_family: str) -> float:
    """Return the default LCB target for a section family."""
    try:
        target, _source = FAMILY_LCB[section_family]
    except KeyError as exc:
        raise ValueError(f"unknown section family {section_family!r}") from exc
    return float(target)


def family_lcb_source(section_family: str) -> str:
    """Return the precedent source for a family's LCB target."""
    try:
        _target, source = FAMILY_LCB[section_family]
    except KeyError as exc:
        raise ValueError(f"unknown section family {section_family!r}") from exc
    return source
