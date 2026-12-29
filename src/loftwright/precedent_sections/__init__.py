"""Precedent section geometry, shape descriptors, and family envelopes."""

from loftwright.precedent_sections.descriptors import (
    SectionDescriptors,
    describe_half_section,
    describe_hull_stations,
)
from loftwright.precedent_sections.loader import (
    PrecedentSectionHull,
    load_precedent_sections,
)

__all__ = [
    "PrecedentSectionHull",
    "SectionDescriptors",
    "describe_half_section",
    "describe_hull_stations",
    "load_precedent_sections",
]
