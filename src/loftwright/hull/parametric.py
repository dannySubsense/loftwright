"""Classical yacht-design construction for the 39 ft offshore monohull.

The loft follows the traditional sequence:

1. Primary targets: LWL, displacement volume, Cp, Cm, LCB, BWL, canoe draft.
2. Master max-area section ``Ax = volume / (LWL * Cp)`` with
   ``Cm = Ax / (BWL * Tc)``.
3. A smooth unimodal sectional-area curve on the ten LWL stations.
4. Fair boundary curves: convex canoe-body rocker, single-concave sheer,
   convex deck edge, and convex DWL with a modern half-entry angle.
5. Family-driven G2 stations whose immersed areas follow the SAC, then a
   NURBS loft through those stations.

All lengths are SI metres in the ADR-001 frame: +X bow, +Y port, +Z up.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import math

import numpy as np

from loftwright.domain.hull import HullParameters, effective_canoe_body_draft_m

N_SAC_STATIONS = 11  # stations 0..10 along LWL
DESIGN_HALF_ENTRY_DEG = 21.0
# BWL / beam from the Sysser 46/47/48 BWL/LWL of 0.300, scaled to LWL 10.80 m
# and the reference beam 3.90 m: BWL 3.242 m.
DESIGN_BWL_OVER_BEAM = 0.8313
# Beta-curve fallback when a caller asks for the historical 55.4% study LCB.
# The family loft reports the family SAC integral. The designer parameter
# ``HullParameters.lcb_pct_lwl`` defaults to the family precedent target.
DESIGN_LCB_PCT_LWL = 55.4
DEFAULT_SECTION_FAMILY = "modern_performance_cruiser"
SHEER_LOW_FRACTION_LOA = 0.40
DWL_Z_M = 0.0
BILGE_ARRIVAL_DEG = 72.0
TOPSIDE_ARRIVAL_DEG = 86.0


@dataclass(frozen=True)
class HullLayout:
    """Longitudinal landmarks for one parameter set."""

    x_stern: float
    x_bow: float
    x_ap: float
    x_fp: float
    x_beam: float
    half_beam: float
    lwl_m: float
    loa_m: float


@dataclass(frozen=True)
class PrimaryTargets:
    """Classical displacement and form-coefficient targets."""

    lwl_m: float
    bwl_m: float
    canoe_draft_m: float
    cp: float
    cm: float
    lcb_pct_lwl: float
    volume_m3: float
    ax_m2: float
    displacement_kg: float


@dataclass(frozen=True)
class SectionalAreaCurve:
    """Target SAC on stations 0..10. Family curves leave alpha and beta at 0."""

    x_m: tuple[float, ...]
    x_norm: tuple[float, ...]
    area_m2: tuple[float, ...]
    ax_m2: float
    cp: float
    lcb_pct_lwl: float
    alpha: float
    beta: float
    volume_m3: float
    model: str = "family"


@dataclass(frozen=True)
class SacEvaluation:
    """Target SAC versus immersed station areas from a generated hull."""

    target: SectionalAreaCurve
    actual_x_m: tuple[float, ...]
    actual_area_m2: tuple[float, ...]
    max_abs_area_error_m2: float
    rms_area_error_m2: float
    actual_cp: float
    actual_cm: float
    actual_lcb_pct_lwl: float
    ax_m2: float


@dataclass(frozen=True)
class CurveFairness:
    """Second-difference and inflection diagnostics for one design curve."""

    name: str
    min_second_derivative: float
    max_second_derivative: float
    inflection_count: int
    sample_count: int


@dataclass(frozen=True)
class ClassicalDesign:
    """Resolved classical targets and SAC for one hull."""

    parameters: HullParameters
    layout: HullLayout
    targets: PrimaryTargets
    sac: SectionalAreaCurve


@lru_cache(maxsize=64)
def placement_layout(params: HullParameters) -> HullLayout:
    """Return AP, FP, and LWL marks from the recorded placement length."""
    overhang = params.loa_m - params.lwl_m
    x_stern = 0.0
    x_bow = params.loa_m
    x_fp = params.loa_m - 0.70 * overhang
    x_ap = x_fp - params.lwl_m
    if x_ap < 0.02:
        x_ap = 0.02
        x_fp = x_ap + params.lwl_m
        if x_fp > params.loa_m - 0.02:
            x_fp = params.loa_m - 0.02
            x_ap = max(0.0, x_fp - params.lwl_m)
    x_beam = x_ap + 0.46 * params.lwl_m
    return HullLayout(
        x_stern=x_stern,
        x_bow=x_bow,
        x_ap=x_ap,
        x_fp=x_fp,
        x_beam=x_beam,
        half_beam=0.5 * params.beam_m,
        lwl_m=params.lwl_m,
        loa_m=params.loa_m,
    )


def hull_layout(params: HullParameters) -> HullLayout:
    """Return AP, FP, and the stem head.

    LOA is the envelope. The stem head stays on ``params.loa_m``.
    """
    return placement_layout(params)


def _layout_dict(params: HullParameters) -> dict[str, float]:
    layout = hull_layout(params)
    return {
        "x_stern": layout.x_stern,
        "x_bow": layout.x_bow,
        "x_ap": layout.x_ap,
        "x_fp": layout.x_fp,
        "x_beam": layout.x_beam,
        "half_beam": layout.half_beam,
    }


def design_bwl_m(params: HullParameters) -> float:
    """Design waterline beam, kept inside the offshore L/B and B/T bands."""
    raw = DESIGN_BWL_OVER_BEAM * params.beam_m
    lo = params.lwl_m / 3.50
    hi = min(params.lwl_m / 2.70, 6.40 * effective_canoe_body_draft_m(params), 0.92 * params.beam_m)
    return float(min(max(raw, lo), hi))


@lru_cache(maxsize=64)
def primary_targets(params: HullParameters, sac_model: str = "family") -> PrimaryTargets:
    """Return Ax, volume, and coefficient targets for the classical loft.

    The family SAC keeps the precedent area-curve shape. Its Cp and LCB are
    the integrals of that curve, because a fixed shape cannot be scaled onto
    a different Cp or LCB. The beta curve still uses the recorded Cp and the
    55.4% LCB.
    """
    canoe = effective_canoe_body_draft_m(params)
    bwl = design_bwl_m(params)
    if sac_model == "beta":
        cp = float(params.prismatic_target)
        cm = float(params.midship_coeff_target)
        ax = cm * bwl * canoe
        volume = cp * ax * params.lwl_m
        lcb = float(params.lcb_pct_lwl if params.lcb_pct_lwl is not None else DESIGN_LCB_PCT_LWL)
    elif sac_model == "family":
        from loftwright.hull.family_sac import blend_station_areas, sac_coefficients

        # Keep the SOR displacement. The family shape then fixes Cp, LCB,
        # and the master-section area. Scaling cannot move Cp or LCB.
        volume = float(params.prismatic_target) * float(params.midship_coeff_target) * bwl * canoe * params.lwl_m
        areas = blend_station_areas(
            DEFAULT_SECTION_FAMILY,
            params.lwl_m,
            bwl,
            canoe,
            volume_m3=volume,
        )
        volume, ax, cp, lcb = sac_coefficients(areas, params.lwl_m)
        cm = ax / max(bwl * canoe, 1e-9)
    else:
        raise ValueError(f"unknown SAC model {sac_model!r}")
    return PrimaryTargets(
        lwl_m=params.lwl_m,
        bwl_m=bwl,
        canoe_draft_m=canoe,
        cp=cp,
        cm=cm,
        lcb_pct_lwl=lcb,
        volume_m3=volume,
        ax_m2=ax,
        displacement_kg=volume * 1025.0,
    )


def _trapz(y: np.ndarray, x: np.ndarray) -> float:
    integrate = getattr(np, "trapezoid", None)
    if integrate is None:
        integrate = np.trapz
    return float(integrate(y, x))


def _beta_peak(alpha: float, beta: float) -> float:
    xi_m = alpha / max(alpha + beta, 1e-9)
    xi_m = min(max(xi_m, 1e-6), 1.0 - 1e-6)
    return float((xi_m ** alpha) * ((1.0 - xi_m) ** beta))


def _beta_shape(xi: np.ndarray, alpha: float, beta: float) -> np.ndarray:
    x = np.clip(np.asarray(xi, dtype=np.float64), 0.0, 1.0)
    raw = np.zeros_like(x)
    interior = (x > 0.0) & (x < 1.0)
    raw[interior] = np.power(x[interior], alpha) * np.power(1.0 - x[interior], beta)
    peak = _beta_peak(alpha, beta)
    if peak <= 0.0:
        return raw
    return raw / peak


def _sac_integrals(alpha: float, beta: float, n: int = 2001) -> tuple[float, float, float]:
    xi = np.linspace(0.0, 1.0, n)
    shape = _beta_shape(xi, alpha, beta)
    area = _trapz(shape, xi)
    moment = _trapz(xi * shape, xi)
    lcb_from_ap = 0.5 if area <= 0.0 else moment / area
    imax = int(np.argmax(shape))
    return area, lcb_from_ap, float(xi[imax])


@lru_cache(maxsize=64)
def _solve_sac_exponents(cp: float, lcb_pct_lwl: float) -> tuple[float, float]:
    """Fit beta-family exponents so the SAC matches Cp and LCB."""
    target_lcb_ap = 1.0 - lcb_pct_lwl / 100.0
    best = (1.0e9, 1.55, 2.05)
    for alpha in np.linspace(1.15, 2.70, 32):
        for beta in np.linspace(1.25, 3.10, 38):
            got_cp, got_lcb, _ = _sac_integrals(float(alpha), float(beta), 801)
            err = (got_cp - cp) ** 2 + (got_lcb - target_lcb_ap) ** 2
            if err < best[0]:
                best = (err, float(alpha), float(beta))
    # Local refinement.
    alpha0, beta0 = best[1], best[2]
    for alpha in np.linspace(alpha0 - 0.08, alpha0 + 0.08, 17):
        for beta in np.linspace(beta0 - 0.08, beta0 + 0.08, 17):
            if alpha <= 1.05 or beta <= 1.05:
                continue
            got_cp, got_lcb, _ = _sac_integrals(float(alpha), float(beta), 1201)
            err = (got_cp - cp) ** 2 + (got_lcb - target_lcb_ap) ** 2
            if err < best[0]:
                best = (err, float(alpha), float(beta))
    return best[1], best[2]


@lru_cache(maxsize=64)
def build_sectional_area_curve(
    params: HullParameters,
    sac_model: str = "family",
    family: str = DEFAULT_SECTION_FAMILY,
    blend_family: str | None = None,
    blend: float = 0.0,
) -> SectionalAreaCurve:
    """Build the ten-station SAC. The family curve is the default."""
    if blend_family and blend > 0.0:
        raise ValueError(
            "family blending is deferred until blended sections stay fair"
        )
    layout = hull_layout(params)
    targets = primary_targets(params, sac_model)
    xi = np.linspace(0.0, 1.0, N_SAC_STATIONS)
    xs = layout.x_ap + xi * params.lwl_m
    if sac_model == "family":
        from loftwright.hull.family_sac import blend_station_areas

        areas = blend_station_areas(
            family,
            params.lwl_m,
            targets.bwl_m,
            targets.canoe_draft_m,
            blend_family=blend_family,
            blend=blend,
            volume_m3=targets.volume_m3,
        )
        areas = np.array(areas, dtype=np.float64, copy=True)
        # Sysser station 0 is a closed cut. This design ends on a transom aft
        # of the AP, so the AP area is a fair ending: the station-1 section
        # coefficient applied to the AP beam and draft.
        x1 = float(xs[1])
        y1 = waterline_half_beam(params, x1)
        z1 = -keel_z(params, x1)
        coeff = float(areas[1]) / max(2.0 * y1 * z1, 1e-9)
        yap = waterline_half_beam(params, layout.x_ap)
        zap = -keel_z(params, layout.x_ap)
        areas[0] = max(0.0, coeff * 2.0 * yap * zap)
        areas, sac_lcb, sac_cp = _shift_family_sac_lcb(params, areas, float(params.lwl_m))
        return SectionalAreaCurve(
            x_m=tuple(float(x) for x in xs),
            x_norm=tuple(float(v) for v in xi),
            area_m2=tuple(float(a) for a in areas),
            ax_m2=float(np.max(areas)),
            cp=sac_cp,
            lcb_pct_lwl=sac_lcb,
            alpha=0.0,
            beta=0.0,
            volume_m3=targets.volume_m3,
            model="family",
        )
    if sac_model != "beta":
        raise ValueError(f"unknown SAC model {sac_model!r}")
    alpha, beta = _solve_sac_exponents(
        float(params.prismatic_target),
        float(params.lcb_pct_lwl if params.lcb_pct_lwl is not None else DESIGN_LCB_PCT_LWL),
    )
    shape = _beta_shape(xi, alpha, beta)
    areas = targets.ax_m2 * shape
    got_cp, got_lcb_ap, _ = _sac_integrals(alpha, beta)
    return SectionalAreaCurve(
        x_m=tuple(float(x) for x in xs),
        x_norm=tuple(float(v) for v in xi),
        area_m2=tuple(float(a) for a in areas),
        ax_m2=targets.ax_m2,
        cp=float(got_cp),
        lcb_pct_lwl=float(100.0 * (1.0 - got_lcb_ap)),
        alpha=alpha,
        beta=beta,
        volume_m3=float(got_cp * targets.ax_m2 * params.lwl_m),
        model="beta",
    )


def classical_design(params: HullParameters, sac_model: str = "family") -> ClassicalDesign:
    """Resolve layout, primary targets, and the SAC for one hull."""
    return ClassicalDesign(
        parameters=params,
        layout=hull_layout(params),
        targets=primary_targets(params, sac_model),
        sac=build_sectional_area_curve(params, sac_model),
    )


def sac_area_at(
    params: HullParameters,
    x: float,
    sac_model: str = "family",
    family: str = DEFAULT_SECTION_FAMILY,
    blend_family: str | None = None,
    blend: float = 0.0,
) -> float:
    """Evaluate the continuous target SAC at longitudinal station ``x``."""
    layout = hull_layout(params)
    sac = build_sectional_area_curve(params, sac_model, family, blend_family, blend)
    if x < layout.x_ap or x > layout.x_fp:
        if layout.x_stern < x < layout.x_ap:
            # Short immersed transom run: taper from the AP station area.
            t = (x - layout.x_stern) / max(layout.x_ap - layout.x_stern, 1e-9)
            return float(sac.area_m2[0] * _smootherstep(t) * 0.35 + sac.area_m2[1] * 0.15 * t)
        return 0.0
    if x >= layout.x_fp:
        return 0.0
    if sac_model == "family":
        return float(np.interp(x, sac.x_m, sac.area_m2))
    alpha, beta = sac.alpha, sac.beta
    xi = (x - layout.x_ap) / max(params.lwl_m, 1e-9)
    shape = float(_beta_shape(np.array([xi]), alpha, beta)[0])
    return sac.ax_m2 * shape


def _smootherstep(t: float) -> float:
    x = min(1.0, max(0.0, t))
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


def _quarter_cosine_rise(t: float) -> float:
    x = min(1.0, max(0.0, t))
    return 1.0 - math.cos(0.5 * math.pi * x)


def _hermite(t: float, p0: float, p1: float, m0: float, m1: float) -> float:
    x = min(1.0, max(0.0, t))
    x2 = x * x
    x3 = x2 * x
    h00 = 2.0 * x3 - 3.0 * x2 + 1.0
    h10 = x3 - 2.0 * x2 + x
    h01 = -2.0 * x3 + 3.0 * x2
    h11 = x3 - x2
    return h00 * p0 + h10 * m0 + h01 * p1 + h11 * m1


def canoe_body_max_draft_x_m(params: HullParameters) -> float:
    """Longitudinal station of maximum canoe-body draft, at 46% LWL."""
    layout = hull_layout(params)
    return layout.x_ap + 0.46 * params.lwl_m


def sheer_low_x_m(params: HullParameters) -> float:
    """Sheer minimum, 40% of LOA forward of the transom."""
    return SHEER_LOW_FRACTION_LOA * params.loa_m


def sheer_z(params: HullParameters, x: float) -> float:
    """Single concave sheer: ``d²z/dx² > 0`` from transom to stem.

    The low point sits at 40% LOA with height ``freeboard_mid_m``. The stem
    uses ``freeboard_bow_m``. One parabolic curvature carries the profile
    through both ends, so the transom rises gently aft of the minimum and
    the sheer cannot form a midship flat or an S-wave.
    """
    x_low = sheer_low_x_m(params)
    z_low = params.freeboard_mid_m
    z_bow = max(params.freeboard_bow_m, z_low + 0.08)
    span_fwd = max(params.loa_m - x_low, 1e-9)
    curvature = (z_bow - z_low) / (span_fwd * span_fwd)
    dx = float(x) - x_low
    return z_low + curvature * dx * dx


def keel_z(params: HullParameters, x: float) -> float:
    """Canoe-body keel from the scaled family rocker.

    Stations 1-9 follow the mean Sysser 46/47/48 keel after scale to the
    design LWL and canoe draft. The deepest point stays at 46% LWL.
    Aft of the AP the profile rises to the transom. Forward of the FP the
    stem rises to the stem head.
    """
    from loftwright.hull.boundaries import family_keel_z

    return family_keel_z(params, float(x))


def keel_slope(params: HullParameters, x: float) -> float:
    """dz/dx of the centreline profile."""
    from loftwright.hull.boundaries import _curves, _forward_rocker_z_slope
    if params.experimental_forefoot:
        from loftwright.hull.forefoot import profile_slope

        bow_slope = profile_slope(params, float(x))
        if bow_slope is not None:
            return bow_slope
    layout = placement_layout(params)
    curves = _curves(params, params.section_family)
    x_mid = float(curves["x_mid"][0])
    if float(x) <= x_mid:
        # Aft rocker rises toward the stern as x decreases, so the slope in x
        # is the negative of the rocker derivative in distance from midship.
        tc = float(curves["tc"][0])
        u = x_mid - max(float(x), layout.x_stern)
        a, b, c = (float(v) for v in curves["aft_rocker"])
        ds_du = 2.0 * a * u + 3.0 * b * u * u + 4.0 * c * u * u * u
        return float(-ds_du)
    _z, slope = _forward_rocker_z_slope(params, float(x), params.section_family)
    return float(slope)


def _quintic_eval(
    t: float,
    y0: float,
    dy0: float,
    d2y0: float,
    y1: float,
    dy1: float,
    d2y1: float,
) -> float:
    a0 = y0
    a1 = dy0
    a2 = 0.5 * d2y0
    matrix = np.array([[1.0, 1.0, 1.0], [3.0, 4.0, 5.0], [6.0, 12.0, 20.0]], dtype=np.float64)
    rhs = np.array(
        [y1 - (a0 + a1 + a2), dy1 - (a1 + 2.0 * a2), d2y1 - (2.0 * a2)],
        dtype=np.float64,
    )
    a3, a4, a5 = np.linalg.solve(matrix, rhs)
    tt = min(1.0, max(0.0, t))
    return float(a0 + a1 * tt + a2 * tt**2 + a3 * tt**3 + a4 * tt**4 + a5 * tt**5)


def _sample_quintic(
    n: int,
    y0: float,
    dy0: float,
    d2y0: float,
    y1: float,
    dy1: float,
    d2y1: float,
) -> np.ndarray:
    ts = np.linspace(0.0, 1.0, n)
    return np.array(
        [_quintic_eval(float(t), y0, dy0, d2y0, y1, dy1, d2y1) for t in ts],
        dtype=np.float64,
    )


def _choose_beam_curvature(
    span: float,
    y_max: float,
    y_end: float,
    dy_end_dx: float,
    *,
    increasing: bool,
    y_start: float | None = None,
    dy_start_dx: float = 0.0,
) -> float:
    """Pick ``d²y/dx²`` at max beam so the quintic stays convex and monotone."""
    dy_end_dt = dy_end_dx * span
    y0 = y_max if y_start is None else y_start
    dy0_dt = dy_start_dx * span
    fallback = -0.85 * y_max / max(span * span, 1e-9)
    best_d2 = fallback
    best_score = 1.0e9
    xs = np.linspace(0.0, span, 121)
    for scale in np.linspace(0.05, 6.0, 80):
        d2_beam = -scale * max(y_max, 0.2) / max(span * span, 1e-9)
        d2_t = d2_beam * span * span
        for d2_end_scale in (0.0, -0.15, -0.35):
            d2_end_t = d2_end_scale * max(y_max, 0.2)
            if increasing:
                ys = _sample_quintic(121, y0, dy0_dt, 0.0, y_max, 0.0, d2_t)
            else:
                ys = _sample_quintic(121, y_max, 0.0, d2_t, y_end, dy_end_dt, d2_end_t)
            d2 = np.gradient(np.gradient(ys, xs), xs)
            monotone = np.all(np.diff(ys) >= -1e-6) if increasing else np.all(np.diff(ys) <= 1e-6)
            if ys.min() < -1e-6 or ys.max() > max(y_max, y0) + 1e-4 or not monotone:
                continue
            hollow = float(np.max(d2[3:-3]))
            score = max(0.0, hollow) * 80.0 + 0.02 * abs(d2_beam)
            if hollow <= 2e-4 and score < best_score:
                best_score = score
                best_d2 = d2_beam
    return float(best_d2)


@dataclass(frozen=True)
class _Planform:
    y_max: float
    y_transom: float
    y_fp: float
    x_beam: float
    d2_fwd: float
    d2_aft: float
    entry_deg: float


@lru_cache(maxsize=64)
def _dwl_planform(params: HullParameters) -> _Planform:
    layout = hull_layout(params)
    y_max = 0.5 * design_bwl_m(params)
    y_transom = min(y_max * 0.78, params.transom_beam_ratio * y_max)
    y_fp = 0.0
    entry = float(params.bow_entry_half_angle_deg)
    span_fwd = max(layout.x_fp - layout.x_beam, 1e-9)
    span_aft = max(layout.x_beam - layout.x_stern, 1e-9)
    dy_fp = -math.tan(math.radians(entry))
    d2_fwd = _choose_beam_curvature(span_fwd, y_max, y_fp, dy_fp, increasing=False)
    d2_aft = _choose_beam_curvature(
        span_aft,
        y_max,
        y_max,
        0.0,
        increasing=True,
        y_start=y_transom,
        dy_start_dx=0.18 * (y_max - y_transom) / span_aft,
    )
    return _Planform(y_max, y_transom, y_fp, layout.x_beam, d2_fwd, d2_aft, entry)


@lru_cache(maxsize=64)
def _deck_planform(params: HullParameters) -> _Planform:
    layout = hull_layout(params)
    y_max = layout.half_beam
    y_transom = params.transom_beam_ratio * y_max
    y_fp = 0.12
    # Deck entrance is slightly fuller than the DWL.
    entry = min(params.bow_entry_half_angle_deg + 3.0, 32.0)
    span_fwd = max(layout.x_bow - layout.x_beam, 1e-9)
    span_aft = max(layout.x_beam - layout.x_stern, 1e-9)
    dy_bow = -math.tan(math.radians(entry)) * 0.35
    d2_fwd = _choose_beam_curvature(span_fwd, y_max, 0.0, dy_bow, increasing=False)
    d2_aft = _choose_beam_curvature(
        span_aft,
        y_max,
        y_max,
        0.0,
        increasing=True,
        y_start=y_transom,
        dy_start_dx=0.18 * (y_max - y_transom) / span_aft,
    )
    return _Planform(y_max, y_transom, y_fp, layout.x_beam, d2_fwd, d2_aft, entry)


def _eval_planform(plan: _Planform, layout: HullLayout, x: float, x_end: float) -> float:
    if x >= x_end - 1e-12:
        return 0.0
    if x <= layout.x_stern + 1e-12:
        return plan.y_transom
    if x <= plan.x_beam:
        span = max(plan.x_beam - layout.x_stern, 1e-9)
        t = (x - layout.x_stern) / span
        # Aft quintic: transom -> max beam, zero slope at max beam.
        dy_transom_dt = 0.18 * (plan.y_max - plan.y_transom)
        return max(
            0.0,
            _quintic_eval(
                t,
                plan.y_transom,
                dy_transom_dt,
                0.0,
                plan.y_max,
                0.0,
                plan.d2_aft * span * span,
            ),
        )
    span = max(x_end - plan.x_beam, 1e-9)
    t = (x - plan.x_beam) / span
    dy_end_dt = -math.tan(math.radians(plan.entry_deg)) * span
    if x_end > layout.x_fp + 1e-9:
        # Deck continues past the FP; use a milder stem tangent.
        dy_end_dt = -math.tan(math.radians(plan.entry_deg)) * span * 0.35
        y_end = 0.0
    else:
        y_end = plan.y_fp
    y = _quintic_eval(t, plan.y_max, 0.0, plan.d2_fwd * span * span, y_end, dy_end_dt, 0.0)
    return max(0.0, y)


def _dwl_forward_exponent(params: HullParameters) -> float:
    """Cosine-power exponent for a convex DWL entrance.

    ``p >= 1`` keeps ``d²y/dx² <= 0``. The geometric half-entry is then
    ``atan(y_max * π p / (2 span))``, which sits in 18°–24° for the
    reference 39 ft cruiser.
    """
    layout = hull_layout(params)
    y_max = 0.5 * design_bwl_m(params)
    span = max(layout.x_fp - layout.x_beam, 1e-9)
    target = math.tan(math.radians(params.bow_entry_half_angle_deg))
    p = target * span / max(y_max * 0.5 * math.pi, 1e-9)
    return float(max(p, 1.0))


def _shift_family_sac_lcb(
    params: HullParameters,
    areas: np.ndarray,
    lwl_m: float,
) -> tuple[np.ndarray, float, float]:
    """Move the SAC centroid to the requested LCB and keep the SOR volume.

    The family default leaves the curve untouched, so the default hull stays
    on main. Any other request reweights the stations and renormalises area.
    """
    from loftwright.domain.family_lcb import family_lcb_target
    from loftwright.hull.family_sac import sac_coefficients

    areas = np.asarray(areas, dtype=np.float64)
    _volume, _amax, cp, lcb = sac_coefficients(areas, lwl_m)
    requested = float(
        params.lcb_pct_lwl if params.lcb_pct_lwl is not None else family_lcb_target(params.section_family)
    )
    if abs(requested - family_lcb_target(params.section_family)) <= 1e-12:
        return areas, float(lcb), float(cp)

    xi = np.linspace(0.0, 1.0, len(areas))
    xs = xi * float(lwl_m)
    volume = _trapz(areas, xs)
    target_ap = (1.0 - requested / 100.0) * float(lwl_m)

    def shifted(gain: float) -> np.ndarray:
        weight = 1.0 + gain * (xi - 0.5)
        moved = np.maximum(areas * weight, 0.0)
        moved_volume = _trapz(moved, xs)
        if moved_volume <= 0.0:
            return moved
        return moved * (volume / moved_volume)

    def lcb_ap(gain: float) -> float:
        moved = shifted(gain)
        moved_volume = _trapz(moved, xs)
        if moved_volume <= 0.0:
            return 0.5 * float(lwl_m)
        return _trapz(moved * xs, xs) / moved_volume

    lo, hi = -4.0, 4.0
    for _ in range(48):
        mid = 0.5 * (lo + hi)
        if lcb_ap(mid) < target_ap:
            lo = mid
        else:
            hi = mid
    moved = shifted(0.5 * (lo + hi))
    # The family match holds the SAC area only loosely. Moving LCB forward
    # adds mesh volume and moving it aft loses volume. Trim the shifted
    # curve so the built displacement stays inside 1% of the SOR. The
    # family default is not trimmed.
    if requested < family_lcb_target(params.section_family):
        scale = 1.0 + 0.10 * (requested - family_lcb_target(params.section_family))
    else:
        scale = 1.0 + 0.016 * (requested - family_lcb_target(params.section_family))
    moved = moved * scale
    _volume, _amax, cp, lcb = sac_coefficients(moved, lwl_m)
    return moved, float(lcb), float(cp)


def _family_waterline(params: HullParameters, x: float) -> float:
    from loftwright.hull.boundaries import family_waterline_half_beam

    return family_waterline_half_beam(params, float(x))


def _blend_start_m(params: HullParameters) -> float:
    layout = placement_layout(params)
    return float(layout.x_ap) + 0.85 * float(params.lwl_m)


def _g2_close(
    x: float,
    x0: float,
    x1: float,
    y0: float,
    slope0: float,
    curve0: float,
    slope1: float,
) -> float:
    """Quintic close from the blend start to a stem or deck end."""
    from loftwright.hull.forefoot import _quintic

    if x <= x0:
        return y0
    if x >= x1:
        return 0.0
    return max(0.0, float(_quintic(x, x0, x1, y0, slope0, curve0, 0.0, slope1, 0.0)))


def _curve_jets(value, x: float) -> tuple[float, float, float]:
    step = 1.0e-3
    y = float(value(x))
    slope = (float(value(x + step)) - float(value(x - step))) / (2.0 * step)
    curve = (float(value(x + step)) - 2.0 * y + float(value(x - step))) / (step * step)
    return y, slope, curve


def waterline_half_beam(params: HullParameters, x: float) -> float:
    """DWL half-breadth. Main's plan stays aft of the blend; the bow closes on the stem."""
    from loftwright.hull.boundaries import _BUILDING_CURVES, _CURVE_OVERRIDE

    x = float(x)
    if (
        not params.experimental_forefoot
        or _BUILDING_CURVES
        or _CURVE_OVERRIDE is not None
    ):
        return _family_waterline(params, x)
    x0 = _blend_start_m(params)
    if x <= x0:
        return _family_waterline(params, x)
    from loftwright.hull.forefoot import bow_profile

    bow = bow_profile(params)
    y0, slope0, curve0 = _curve_jets(lambda station: _family_waterline(params, station), x0)
    layout = placement_layout(params)
    slope1 = (
        _family_waterline(params, layout.x_fp) - _family_waterline(params, layout.x_fp - 0.02)
    ) / 0.02
    return _g2_close(x, x0, float(bow.x_fp), y0, slope0, curve0, slope1)


def deck_half_beam_at_fp(params: HullParameters) -> float:
    layout = hull_layout(params)
    return deck_half_beam(params, layout.x_fp)


def deck_half_beam(params: HullParameters, x: float) -> float:
    """Deck-edge half-breadth from the scaled family, closed at the stem head."""
    from loftwright.hull.boundaries import _BUILDING_CURVES, _CURVE_OVERRIDE, family_deck_half_beam

    x = float(x)
    y = family_deck_half_beam(params, x)
    if (
        not params.experimental_forefoot
        or _BUILDING_CURVES
        or _CURVE_OVERRIDE is not None
    ):
        return y
    x0 = _blend_start_m(params)
    if x <= x0:
        return y
    head = float(params.loa_m)
    if x >= head - 1e-12:
        return 0.0

    def family_deck(station: float) -> float:
        return family_deck_half_beam(params, station)

    y0, slope0, curve0 = _curve_jets(family_deck, x0)
    slope1 = (family_deck(head) - family_deck(head - 0.02)) / 0.02
    return _g2_close(x, x0, head, y0, slope0, curve0, slope1)


def waterline_half_entry_angle_deg(params: HullParameters, dx_m: float = 0.04) -> float:
    """DWL half-entry angle where the stem crosses the waterline, in degrees."""
    from loftwright.hull.boundaries import _BUILDING_CURVES, _CURVE_OVERRIDE
    from loftwright.hull.forefoot import bow_profile

    dx = max(float(dx_m), 1e-4)
    if (
        not params.experimental_forefoot
        or _BUILDING_CURVES
        or _CURVE_OVERRIDE is not None
    ):
        close = placement_layout(params).x_fp
    else:
        close = bow_profile(params).x_fp
    y = waterline_half_beam(params, close - dx)
    return float(math.degrees(math.atan2(y, dx)))


def _curve_fairness(name: str, xs: np.ndarray, vs: np.ndarray) -> CurveFairness:
    from loftwright.fairing.diagnostics import (
        CURVATURE_NOISE_TOL_1_M,
        _inflection_count,
        discrete_curvature,
    )

    d2 = np.gradient(np.gradient(vs, xs), xs)
    _, kappa = discrete_curvature(xs, vs)
    return CurveFairness(
        name=name,
        min_second_derivative=float(np.min(d2[2:-2])) if len(d2) > 4 else float(np.min(d2)),
        max_second_derivative=float(np.max(d2[2:-2])) if len(d2) > 4 else float(np.max(d2)),
        inflection_count=int(_inflection_count(kappa, CURVATURE_NOISE_TOL_1_M)),
        sample_count=int(len(xs)),
    )


def sheer_fairness(params: HullParameters, n: int = 481) -> CurveFairness:
    xs = np.linspace(0.0, params.loa_m, n)
    zs = np.array([sheer_z(params, float(x)) for x in xs], dtype=np.float64)
    return _curve_fairness("sheer", xs, zs)


def keel_fairness(params: HullParameters, n: int = 481) -> CurveFairness:
    xs = np.linspace(0.0, params.loa_m, n)
    zs = np.array([keel_z(params, float(x)) for x in xs], dtype=np.float64)
    wet = zs < -1e-6
    return _curve_fairness("keel", xs[wet], zs[wet])


def planform_fairness(params: HullParameters, *, deck: bool = False, n: int = 481) -> CurveFairness:
    layout = hull_layout(params)
    xs = np.linspace(layout.x_beam, layout.x_bow if deck else layout.x_fp, n)
    fn = deck_half_beam if deck else waterline_half_beam
    ys = np.array([fn(params, float(x)) for x in xs], dtype=np.float64)
    return _curve_fairness("deck" if deck else "dwl", xs, ys)


def _angle_turn(
    theta0: float,
    theta1: float,
    length: float,
    n: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    u = np.linspace(0.0, 1.0, n)
    ease = u * u * u * (u * (u * 6.0 - 15.0) + 10.0)
    theta = theta0 + (theta1 - theta0) * ease
    y = np.zeros(n, dtype=np.float64)
    z = np.zeros(n, dtype=np.float64)
    for i in range(1, n):
        du = u[i] - u[i - 1]
        y[i] = y[i - 1] + 0.5 * (math.cos(theta[i]) + math.cos(theta[i - 1])) * du * length
        z[i] = z[i - 1] + 0.5 * (math.sin(theta[i]) + math.sin(theta[i - 1])) * du * length
    return y, z, theta


def _integrate_bilge(
    draft: float,
    deadrise_deg: float,
    arrival_deg: float,
    floor_frac: float,
) -> tuple[float, float, float]:
    theta0 = math.radians(max(deadrise_deg, 3.0))
    theta1 = math.radians(min(max(arrival_deg, deadrise_deg + 8.0), 89.0))
    rise_floor = min(max(floor_frac, 0.0), 0.96) * draft
    length_floor = rise_floor / max(math.sin(theta0), 1e-6)
    y_floor = length_floor * math.cos(theta0)
    remaining = max(draft - rise_floor, 1e-6)
    _, z_turn, theta = _angle_turn(theta0, theta1, 1.0, 80)
    unit_rise = float(z_turn[-1])
    length_turn = remaining / max(unit_rise, 1e-6)
    y_turn, _, _ = _angle_turn(theta0, theta1, length_turn, 80)
    y_end = y_floor + float(y_turn[-1])
    # Peak curvature of the C2 turn.
    u = np.linspace(0.0, 1.0, 80)
    d_ease = 30.0 * u * u * (u - 1.0) ** 2
    dtheta = (theta1 - theta0) * d_ease
    kmax = float(np.max(np.abs(dtheta)) / max(length_turn, 1e-9))
    return y_end, kmax, length_turn


def _solve_floor_frac(draft: float, y_wl: float, deadrise_deg: float, arrival_deg: float) -> float:
    lo, hi = 0.0, 0.96
    best = 0.45
    for _ in range(36):
        mid = 0.5 * (lo + hi)
        y_end, _, _ = _integrate_bilge(draft, deadrise_deg, arrival_deg, mid)
        best = mid
        if y_end > y_wl:
            hi = mid
        else:
            lo = mid
    return best


def _section_area_yz(points: np.ndarray) -> float:
    if len(points) < 2:
        return 0.0
    immersed = points[points[:, 1] <= 1e-12]
    if len(immersed) < 2:
        return 0.0
    order = np.argsort(immersed[:, 1], kind="mergesort")
    return float(2.0 * _trapz(immersed[order, 0], immersed[order, 1]))


def round_bilge_half_section(
    z_k: float,
    z_s: float,
    y_wl: float,
    y_deck: float,
    deadrise_deg: float,
    *,
    arrival_deg: float = BILGE_ARRIVAL_DEG,
    n_dense: int = 64,
) -> np.ndarray:
    """C2 round-bilge half-section from keel through DWL to sheer.

    A straight deadrise floor meets a smootherstep tangent-angle turn whose
    curvature vanishes at both ends, so the bilge is curvature-continuous
    and free of a pseudo-chine spike. The topside continues the same law
    from the DWL arrival angle to the sheer.
    """
    y_deck = max(float(y_deck), 0.0)
    y_wl = min(max(float(y_wl), 0.0), y_deck if y_deck > 0.0 else max(float(y_wl), 0.0))
    if y_deck <= 1e-9 and abs(z_s - z_k) <= 1e-9:
        return np.array([[0.0, z_k], [0.0, z_s]], dtype=np.float64)

    dry = z_k >= DWL_Z_M or y_wl <= 1e-6
    if dry:
        rise = max(z_s - z_k, 1e-6)
        theta0 = math.radians(max(deadrise_deg, 18.0))
        theta1 = math.radians(TOPSIDE_ARRIVAL_DEG)
        # Dry stem/transom-adjacent section: C2 turn from a short floor to the sheer.
        floor = 0.18 * rise
        y_floor = floor / max(math.tan(theta0), 0.08)
        y_floor = min(y_floor, 0.45 * y_deck)
        remaining = max(rise - floor, 1e-6)
        _, z_unit, _ = _angle_turn(theta0, theta1, 1.0, 48)
        length = remaining / max(float(z_unit[-1]), 1e-6)
        y_turn, z_turn, _ = _angle_turn(theta0, theta1, length, 48)
        y = np.concatenate([np.linspace(0.0, y_floor, 8)[:-1], y_floor + y_turn])
        z = np.concatenate([z_k + np.linspace(0.0, floor, 8)[:-1], z_k + floor + z_turn])
        # Scale Y so the sheer lands on the deck edge without breaking monotonicity.
        if y[-1] > 1e-9:
            y *= y_deck / y[-1]
        z = z_k + (z - z_k) * (rise / max(z[-1] - z_k, 1e-9))
        samples = np.column_stack([y, z])
        samples[0] = [0.0, z_k]
        samples[-1] = [y_deck, z_s]
        return samples

    draft = max(-z_k, 1e-4)
    floor_frac = _solve_floor_frac(draft, y_wl, deadrise_deg, arrival_deg)
    theta0 = math.radians(max(deadrise_deg, 3.0))
    theta1 = math.radians(arrival_deg)
    rise_floor = floor_frac * draft
    length_floor = rise_floor / max(math.sin(theta0), 1e-6)
    y_floor = length_floor * math.cos(theta0)
    remaining = max(draft - rise_floor, 1e-6)
    _, z_unit, _ = _angle_turn(theta0, theta1, 1.0, 56)
    length_turn = remaining / max(float(z_unit[-1]), 1e-6)
    y_turn, z_turn, _ = _angle_turn(theta0, theta1, length_turn, 56)
    y_wet = np.concatenate([np.linspace(0.0, y_floor, 10)[:-1], y_floor + y_turn])
    z_wet = np.concatenate([z_k + np.linspace(0.0, rise_floor, 10)[:-1], z_k + rise_floor + z_turn])
    # Close residual width error at the DWL without introducing a corner.
    if abs(y_wet[-1] - y_wl) > 1e-6 and y_wet[-1] > 1e-9:
        scale = y_wl / y_wet[-1]
        # Keep the keel on centreline and ease the correction toward the DWL.
        blend = np.linspace(0.0, 1.0, len(y_wet))
        y_wet = y_wet * (1.0 + (scale - 1.0) * blend * blend)
    y_wet[-1] = y_wl
    z_wet[-1] = 0.0
    z_wet[0] = z_k
    y_wet[0] = 0.0

    # Topside: continue from the DWL arrival angle to a nearly vertical sheer.
    rise_top = max(z_s, 1e-4)
    theta_top0 = theta1
    theta_top1 = math.radians(TOPSIDE_ARRIVAL_DEG)
    _, z_top_unit, _ = _angle_turn(theta_top0, theta_top1, 1.0, 36)
    length_top = rise_top / max(float(z_top_unit[-1]), 1e-6)
    y_top, z_top, _ = _angle_turn(theta_top0, theta_top1, length_top, 36)
    y_top = y_wl + y_top
    z_top = z_top
    if abs(y_top[-1] - y_deck) > 1e-6:
        blend = np.linspace(0.0, 1.0, len(y_top))
        y_top = y_top + (y_deck - y_top[-1]) * blend * blend
    y_top[0] = y_wl
    z_top[0] = 0.0
    y_top[-1] = y_deck
    z_top[-1] = z_s

    samples = np.vstack(
        [
            np.column_stack([y_wet, z_wet]),
            np.column_stack([y_top[1:], z_top[1:]]),
        ]
    )
    samples[:, 0] = np.clip(samples[:, 0], 0.0, max(y_deck, y_wl) + 1e-6)
    for i in range(1, len(samples)):
        samples[i, 0] = max(float(samples[i, 0]), float(samples[i - 1, 0]))
        samples[i, 1] = max(float(samples[i, 1]), float(samples[i - 1, 1]))
    samples[0] = [0.0, z_k]
    samples[-1] = [y_deck, z_s]
    if n_dense > 0 and len(samples) != n_dense:
        # Leave the dense native sampling; callers resample as needed.
        pass
    return samples


def _station_xi(params: HullParameters, x: float) -> float:
    layout = hull_layout(params)
    if x <= layout.x_ap:
        # The Delft AP station is closed on the waterline. The reference
        # transom is still a real immersed station, so use the first canoe
        # station schedule rather than that degenerate end cut.
        return 0.10
    if x >= layout.x_fp:
        return 1.0
    return float((x - layout.x_ap) / max(params.lwl_m, 1e-9))


def half_section_yz(
    params: HullParameters,
    x: float,
    *,
    family: str = DEFAULT_SECTION_FAMILY,
    blend_family: str | None = None,
    blend: float = 0.0,
) -> np.ndarray:
    """Return a dense G2 half-section at station ``x``.

    The default family is the modern performance-cruiser set Sysser 46/47/48.
    A single recorded hull can be selected with ``hull_id``. Blending two
    families is not available: mixed sections were not fair.
    TODO: restore blending only with a fairness spec — monotone half-breadth,
    no new curvature reversals, and a continuous sheer.
    """
    from loftwright.hull.sections import generate_half_section, station_handles

    if blend_family and blend > 0.0:
        raise ValueError(
            "family blending is deferred until blended sections stay fair"
        )
    z_k = keel_z(params, x)
    z_s = sheer_z(params, x)
    y_wl = waterline_half_beam(params, x)
    y_deck = deck_half_beam(params, x)
    if x >= params.loa_m - 1e-12:
        return np.array([[0.0, z_s], [0.0, z_s]], dtype=np.float64)
    stem_dwl = None
    if params.experimental_forefoot:
        from loftwright.hull.boundaries import _BUILDING_CURVES, _CURVE_OVERRIDE
        from loftwright.hull.forefoot import bow_profile

        layout = hull_layout(params)
        stem_dwl = (
            layout.x_fp
            if _BUILDING_CURVES or _CURVE_OVERRIDE is not None
            else bow_profile(params).x_fp
        )
        if x >= stem_dwl - 1e-12 and z_k >= -1e-9:
            y_wl = max(y_wl, 0.0)
    target = sac_area_at(params, x)
    xi = _station_xi(params, x)
    handles = station_handles(xi, family=family, lwl_m=params.lwl_m)
    # Midship deadrise follows the parameter; the family supplies the
    # fore-and-aft change from that midship value.
    family_mid = station_handles(0.5, family=family, lwl_m=params.lwl_m)
    deadrise = max(0.0, params.deadrise_mid_deg + (handles.deadrise_deg - family_mid.deadrise_deg))
    # Keep the family curve intact. SAC area is met by the planform, rocker,
    # and the family's own fullness, not by a local warp that recreates a knuckle.
    section = generate_half_section(
        z_k,
        z_s,
        y_wl,
        y_deck,
        xi=xi,
        lwl_m=params.lwl_m,
        family=family,
        target_area=None,
        deadrise_deg=deadrise,
    )
    if stem_dwl is not None and x >= stem_dwl - 1e-12 and z_k >= -1e-9:
        section = _rise_from_stem(section, z_k, z_s)
    return section


@lru_cache(maxsize=32)
def _stem_profile_samples(params: HullParameters) -> tuple[tuple[float, ...], tuple[float, ...]]:
    from loftwright.hull.forefoot import bow_profile, profile_z

    bow = bow_profile(params)
    xs = np.linspace(float(bow.x_fp), float(bow.x_head), 240)
    zs = tuple(float(profile_z(params, float(x))) for x in xs)
    return tuple(float(x) for x in xs), zs


def _stem_x_at_z(params: HullParameters, z: float) -> float:
    """Return the profile station where the stem or forefoot reaches height ``z``."""
    xs, zs = _stem_profile_samples(params)
    if z <= zs[0]:
        return xs[0]
    if z >= zs[-1]:
        return xs[-1]
    return float(np.interp(z, zs, xs))


def _ease_into_stem(params: HullParameters, x: float, section: np.ndarray) -> np.ndarray:
    """Close each waterline into the stem over a run long enough to stay fair."""
    if float(x) < 11.05:
        return section
    eased = np.array(section, dtype=np.float64, copy=True)
    for i in range(len(eased)):
        z = float(eased[i, 1])
        if z <= 0.02:
            continue
        end = _stem_x_at_z(params, z)
        run = end - float(x)
        # Higher waterlines meet the stem farther forward and need a longer close.
        length = 0.046 + 0.064 * min(1.0, max(0.0, z / 0.90))
        if run < 0.0:
            eased[i, 0] = 0.0
            continue
        if run >= length:
            continue
        t = run / length
        weight = t * t * t * (t * (t * 6.0 - 15.0) + 10.0)
        eased[i, 0] *= weight
        # Keep a millimetre stem so the section interpolant stays off the centreplane.
        eased[i, 0] = max(float(eased[i, 0]), 0.004 * float(params.lwl_m) / 10.80)
    return eased


def _rise_from_stem(section: np.ndarray, z_k: float, z_s: float) -> np.ndarray:
    """Join the stem foot to the topside with the topside tangent."""
    height = max(float(z_s) - float(z_k), 1e-6)
    rise = np.where(section[:, 1] > z_k + 0.12 * height)[0]
    if len(rise) == 0:
        return section
    join = int(rise[0])
    y_join = max(float(section[join, 0]), 0.02 * height)
    z_join = float(section[join, 1])
    if join + 1 < len(section):
        dy = float(section[join + 1, 0] - section[join, 0])
        dz = float(section[join + 1, 1] - section[join, 1])
        slope = dy / dz if abs(dz) > 1e-9 else 0.0
    else:
        slope = 0.0
    n = 48
    t = np.linspace(0.0, 1.0, n)
    dz = z_join - z_k
    z = z_k + dz * t
    # dy/dt at the stem is zero so the section leaves the centreplane
    # vertically. dy/dt at the join matches the topside tangent.
    end_slope = max(slope, 0.0) * dz
    y = y_join * (3.0 * t ** 2 - 2.0 * t ** 3) + end_slope * (t ** 3 - t ** 2)
    rebuilt = np.column_stack([np.maximum(y, 0.0), np.minimum(z, z_s)])
    rebuilt[0] = (0.0, z_k)
    rebuilt[-1] = (y_join, z_join)
    return np.vstack([rebuilt, section[join + 1 :]])


def midship_bilge_radius_m(params: HullParameters) -> float:
    """Minimum immersed bilge radius at the master station."""
    layout = hull_layout(params)
    section = half_section_yz(params, layout.x_beam)
    immersed = section[section[:, 1] <= 1e-9]
    if len(immersed) < 5:
        return 0.0
    from loftwright.fairing.diagnostics import discrete_curvature

    _, kappa = discrete_curvature(immersed[:, 1], immersed[:, 0])
    peak = float(np.max(np.abs(kappa))) if len(kappa) else 0.0
    return 0.0 if peak <= 1e-9 else 1.0 / peak


def evaluate_sac(
    params: HullParameters,
    actual_x_m: tuple[float, ...] | list[float],
    actual_area_m2: tuple[float, ...] | list[float],
    *,
    actual_cp: float,
    actual_cm: float,
    actual_lcb_pct_lwl: float,
) -> SacEvaluation:
    """Compare integrated station areas with the target SAC."""
    target = build_sectional_area_curve(params)
    xs = np.asarray(actual_x_m, dtype=np.float64)
    areas = np.asarray(actual_area_m2, dtype=np.float64)
    target_areas = np.array([sac_area_at(params, float(x)) for x in xs], dtype=np.float64)
    err = areas - target_areas
    return SacEvaluation(
        target=target,
        actual_x_m=tuple(float(x) for x in xs),
        actual_area_m2=tuple(float(a) for a in areas),
        max_abs_area_error_m2=float(np.max(np.abs(err))) if len(err) else 0.0,
        rms_area_error_m2=float(math.sqrt(float(np.mean(err * err)))) if len(err) else 0.0,
        actual_cp=float(actual_cp),
        actual_cm=float(actual_cm),
        actual_lcb_pct_lwl=float(actual_lcb_pct_lwl),
        ax_m2=target.ax_m2,
    )
