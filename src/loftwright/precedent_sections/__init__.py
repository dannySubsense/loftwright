"""Precedent section geometry, shape descriptors, and family envelopes."""

from loftwright.precedent_sections.analysis import (
    current_hull_stations,
    family_envelope,
    family_groups,
)
from loftwright.precedent_sections.descriptors import (
    SectionDescriptors,
    describe_half_section,
    describe_hull_stations,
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
    "SectionDescriptors",
    "describe_half_section",
    "describe_hull_stations",
    "load_precedent_sections",
    "signed_curvature_along_girth",
]
