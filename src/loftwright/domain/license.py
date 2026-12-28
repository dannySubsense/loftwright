"""Rights records attached to hulls, artifacts, and revisions."""

from __future__ import annotations

from dataclasses import dataclass

from loftwright.domain.serialize import CanonicalRecord
from loftwright.domain.validate import require_non_empty_str


# Licenses that this repository must not ingest as product geometry.
FORBIDDEN_LICENSE_MARKERS = (
    "AGPL",
    "GPL-2",
    "GPL-3",
    "LGPL",
    "CC-BY-SA",
    "CC BY-SA",
)


@dataclass(frozen=True)
class SourceLicense(CanonicalRecord):
    """Provenance and license for a hull, artifact, or analysis input.

    ``restricted_data`` is always false: Loftwright records original or
    clearly licensed inputs only.
    """

    origin: str
    license: str
    rights: str
    restricted_data: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "origin", require_non_empty_str("origin", self.origin))
        object.__setattr__(self, "license", require_non_empty_str("license", self.license))
        object.__setattr__(self, "rights", require_non_empty_str("rights", self.rights))
        if self.restricted_data is not False:
            raise ValueError("restricted_data must be false.")
        upper = self.license.upper()
        for marker in FORBIDDEN_LICENSE_MARKERS:
            if marker.upper() in upper:
                raise ValueError(
                    f"license {self.license!r} is not accepted for Loftwright product records."
                )


ORIGINAL_APACHE = SourceLicense(
    origin="loftwright",
    license="Apache-2.0",
    rights="Original Loftwright work. No upstream hull geometry is included.",
)
