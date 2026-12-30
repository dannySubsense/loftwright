"""Family LCB targets. Percent of LWL from the forward perpendicular."""

from __future__ import annotations

# Allowed band for the LCB parameter on this hull.
LCB_BAND_PCT = (53.0, 55.5)

# Precedent target and the source it comes from. Families whose measured
# integrals sit outside the band use the near edge of that band.
FAMILY_LCB = {
    "modern_performance_cruiser": (
        53.47561151386415,
        "Natural LCB of the built family SAC at LWL 10.80 m, including the AP ending: 53.4756% LWL from the FP. The closed Sysser 46/47/48 integrals alone give 53.25%.",
    ),
    "ims_cruiser_racer": (
        53.25,
        "DSYHS Sysser 44 station integrals scaled to LWL 10.80 m; shape LCB 53.25% from the FP.",
    ),
    "wineglass_r_class": (
        54.16,
        "HAER WA-187 Pirate offset integrals scaled to LWL 10.80 m; shape LCB 54.16% from the FP.",
    ),
    "ior_cruiser_racer": (
        53.0,
        "Measured IOR family SAC integrates to 52.13% LWL from the FP, outside the 53.0-55.5 band; the default is the near edge of that band.",
    ),
    "light_modern_cruiser_racer": (
        53.0,
        "DSYHS Sysser 25 station integrals give 51.98% LWL from the FP, outside the 53.0-55.5 band; the default is the near edge of that band.",
    ),
    "firm_bilge_performance": (
        55.5,
        "DSYHS Sysser 50 station integrals give 57.83% LWL from the FP, outside the 53.0-55.5 band; the default is the near edge of that band.",
    ),
    "shallow_firm_bilge": (
        53.0,
        "DSYHS Sysser 32 station integrals give 52.11% LWL from the FP, outside the 53.0-55.5 band; the default is the near edge of that band.",
    ),
    "shoal_centerboard": (
        53.0,
        "HAER CA-2299 Kathleen offset integrals give 49.96% LWL from the FP, outside the 53.0-55.5 band; the default is the near edge of that band.",
    ),
    "nd41_performance_cruiser": (
        54.3,
        "Allroth & Wu 2013, Chalmers ND41, published LCB 0.457 LWL from the AP, 54.3% from the FP.",
    ),
}


def family_lcb_target(section_family: str) -> float:
    """Return the default LCB target for a section family."""
    try:
        target, _source = FAMILY_LCB[section_family]
    except KeyError as exc:
        raise ValueError(f"unknown section family {section_family!r}") from exc
    return float(target)


def lcb_target_warning(requested_pct: float, built_pct: float) -> dict[str, object] | None:
    """Warn when the built LCB misses the requested target by more than 0.5% LWL."""
    gap = float(built_pct) - float(requested_pct)
    if abs(gap) <= 0.5:
        return None
    return {
        "parameter": "lcb_pct_lwl",
        "requested": float(requested_pct),
        "used": float(built_pct),
        "reason": "the generator builds the family natural LCB; move LCB by hand fairing in Rhino",
        "message": (
            f"lcb_pct_lwl requested {float(requested_pct):.4f} but the hull builds "
            f"{float(built_pct):.4f}: the generator does not reshape the SAC"
        ),
    }


def family_lcb_source(section_family: str) -> str:
    """Return the precedent source for a family's LCB target."""
    try:
        _target, source = FAMILY_LCB[section_family]
    except KeyError as exc:
        raise ValueError(f"unknown section family {section_family!r}") from exc
    return source
