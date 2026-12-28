"""Transparent hull-class target envelopes.

The bands below are editable Loftwright design targets assembled from
public yacht-design practice (form coefficients, displacement-length,
and centre locations). They are not fitted by machine learning and they
do not use restricted ORC certificate data. Each band is a closed
interval ``[low, high]``.
"""

from __future__ import annotations

from dataclasses import dataclass

from loftwright.domain.hydrostatics import HydrostaticState
from loftwright.hydrostatics.ratios import YachtRatios


@dataclass(frozen=True)
class MetricBand:
    """Closed target interval for one named metric."""

    name: str
    low: float
    high: float

    def __post_init__(self) -> None:
        if self.high < self.low:
            raise ValueError(f"{self.name} band high must be >= low.")


@dataclass(frozen=True)
class HullClassEnvelope:
    """Named collection of coefficient bands for one hull class."""

    class_name: str
    description: str
    bands: tuple[MetricBand, ...]


@dataclass(frozen=True)
class MetricComparison:
    """One metric against its class band."""

    name: str
    value: float
    low: float
    high: float
    status: str
    delta_to_nearest_bound: float


@dataclass(frozen=True)
class EnvelopeComparison:
    """Deterministic comparison of a design against one hull class."""

    class_name: str
    metrics: tuple[MetricComparison, ...]
    n_in_band: int
    n_below: int
    n_above: int
    all_in_band: bool


def _bands(**pairs: tuple[float, float]) -> tuple[MetricBand, ...]:
    return tuple(MetricBand(name, low, high) for name, (low, high) in pairs.items())


# Canoe-body analysis: D/L uses canoe-body displacement, so the bands sit
# lower than keel-inclusive published D/L figures for the same class.
HULL_CLASS_ENVELOPES: dict[str, HullClassEnvelope] = {
    "offshore_cruiser": HullClassEnvelope(
        class_name="offshore_cruiser",
        description="Moderate-displacement offshore cruiser, canoe-body coefficients.",
        bands=_bands(
            cb=(0.30, 0.42),
            cp=(0.50, 0.58),
            cm=(0.62, 0.76),
            cwp=(0.68, 0.80),
            dl_ratio=(140.0, 240.0),
            volume_over_lwl_cubed=(0.0045, 0.0080),
            lwl_to_bwl=(2.60, 3.60),
            bwl_to_canoe_draft=(4.40, 6.80),
            lcb_pct_lwl=(52.0, 58.5),
            lcf_pct_lwl=(54.0, 63.0),
            wetted_surface_ratio=(5.5, 8.5),
        ),
    ),
    "cruiser_racer": HullClassEnvelope(
        class_name="cruiser_racer",
        description="Lighter cruiser-racer with finer ends and a lower D/L.",
        bands=_bands(
            cb=(0.28, 0.40),
            cp=(0.52, 0.58),
            cm=(0.60, 0.74),
            cwp=(0.66, 0.78),
            dl_ratio=(90.0, 180.0),
            volume_over_lwl_cubed=(0.0032, 0.0062),
            lwl_to_bwl=(2.80, 3.80),
            bwl_to_canoe_draft=(4.20, 6.40),
            lcb_pct_lwl=(51.5, 57.5),
            lcf_pct_lwl=(53.0, 61.0),
            wetted_surface_ratio=(5.8, 9.0),
        ),
    ),
    "light_racer": HullClassEnvelope(
        class_name="light_racer",
        description="Light-displacement racer, fine canoe body.",
        bands=_bands(
            cb=(0.24, 0.36),
            cp=(0.53, 0.60),
            cm=(0.55, 0.70),
            cwp=(0.64, 0.76),
            dl_ratio=(50.0, 140.0),
            volume_over_lwl_cubed=(0.0020, 0.0048),
            lwl_to_bwl=(3.00, 4.20),
            bwl_to_canoe_draft=(3.80, 6.00),
            lcb_pct_lwl=(51.0, 56.5),
            lcf_pct_lwl=(52.0, 59.5),
            wetted_surface_ratio=(6.2, 9.5),
        ),
    ),
    "heavy_traditional_cruiser": HullClassEnvelope(
        class_name="heavy_traditional_cruiser",
        description="Heavy traditional cruiser with a fuller canoe body.",
        bands=_bands(
            cb=(0.36, 0.50),
            cp=(0.52, 0.62),
            cm=(0.68, 0.85),
            cwp=(0.70, 0.84),
            dl_ratio=(220.0, 400.0),
            volume_over_lwl_cubed=(0.0070, 0.0140),
            lwl_to_bwl=(2.40, 3.30),
            bwl_to_canoe_draft=(3.60, 5.80),
            lcb_pct_lwl=(52.5, 59.0),
            lcf_pct_lwl=(54.0, 63.5),
            wetted_surface_ratio=(5.0, 7.8),
        ),
    ),
}


def envelope_for(class_name: str) -> HullClassEnvelope:
    try:
        return HULL_CLASS_ENVELOPES[class_name]
    except KeyError as exc:
        known = ", ".join(sorted(HULL_CLASS_ENVELOPES))
        raise ValueError(f"unknown hull class {class_name!r}; expected one of: {known}.") from exc


def _metric_values(hydrostatics: HydrostaticState, ratios: YachtRatios) -> dict[str, float]:
    return {
        "cb": float(hydrostatics.cb),
        "cp": float(hydrostatics.cp),
        "cm": float(hydrostatics.cm),
        "cwp": float(hydrostatics.cwp),
        "dl_ratio": float(ratios.dl_ratio),
        "volume_over_lwl_cubed": float(ratios.volume_over_lwl_cubed),
        "lwl_to_bwl": float(ratios.lwl_to_bwl),
        "bwl_to_canoe_draft": float(ratios.bwl_to_canoe_draft),
        "lcb_pct_lwl": float(ratios.lcb_pct_lwl),
        "lcf_pct_lwl": float(ratios.lcf_pct_lwl),
        "wetted_surface_ratio": float(ratios.wetted_surface_ratio),
    }


def compare_to_envelope(
    hydrostatics: HydrostaticState,
    ratios: YachtRatios,
    class_name: str,
) -> EnvelopeComparison:
    """Compare hydrostatics and yacht ratios with one hull-class envelope.

    Status is ``in_band``, ``below``, or ``above``. ``delta_to_nearest_bound``
    is signed: negative when below the band, positive when above, and the
    signed distance to the nearer bound when inside (negative toward the
    low bound, positive toward the high bound, zero at a bound).
    """
    envelope = envelope_for(class_name)
    values = _metric_values(hydrostatics, ratios)
    rows: list[MetricComparison] = []
    n_in = n_below = n_above = 0
    for band in envelope.bands:
        value = values[band.name]
        if value < band.low:
            status = "below"
            delta = value - band.low
            n_below += 1
        elif value > band.high:
            status = "above"
            delta = value - band.high
            n_above += 1
        else:
            status = "in_band"
            dist_low = value - band.low
            dist_high = band.high - value
            delta = -dist_low if dist_low <= dist_high else dist_high
            n_in += 1
        rows.append(
            MetricComparison(
                name=band.name,
                value=value,
                low=band.low,
                high=band.high,
                status=status,
                delta_to_nearest_bound=float(delta),
            )
        )
    return EnvelopeComparison(
        class_name=class_name,
        metrics=tuple(rows),
        n_in_band=n_in,
        n_below=n_below,
        n_above=n_above,
        all_in_band=n_below == 0 and n_above == 0,
    )
