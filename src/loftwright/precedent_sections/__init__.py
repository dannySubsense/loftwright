"""Precedent section geometry, shape descriptors, and family envelopes."""

from loftwright.precedent_sections.analysis import (
    current_hull_stations,
    family_envelope,
    family_groups,
    scale_factor_to_lwl,
    scaled_station_yz,
)
from loftwright.precedent_sections.descriptors import (
    SectionDescriptors,
    describe_half_section,
    describe_hull_stations,
    max_area_cm,
    signed_curvature_along_girth,
)
from loftwright.precedent_sections.loader import (
    PrecedentSectionHull,
    load_precedent_sections,
)

__all__ = [
    "PrecedentSectionHull",
    "current_hull_stations",
    "family_envelope",
    "family_groups",
    "scale_factor_to_lwl",
    "scaled_station_yz",
    "SectionDescriptors",
    "describe_half_section",
    "describe_hull_stations",
    "max_area_cm",
    "load_precedent_sections",
    "signed_curvature_along_girth",
]
