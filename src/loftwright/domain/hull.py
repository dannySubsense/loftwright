"""Parametric hull definition for an original offshore performance cruiser."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Mapping

from loftwright.domain.serialize import from_plain, to_plain

from loftwright.domain.conventions import CANONICAL_FRAME, CoordinateFrame
from loftwright.domain.license import ORIGINAL_APACHE, SourceLicense
from loftwright.domain.serialize import CanonicalRecord
from loftwright.domain.validate import (
    require_choice,
    require_closed_open_unit,
    require_finite,
    require_id,
    require_non_empty_str,
    require_non_negative,
    require_open_unit,
    require_positive,
    require_range,
)

VESSEL_TYPES = frozenset({"offshore_performance_cruiser_monohull"})


@dataclass(frozen=True)
class HullParameters(CanonicalRecord):
    """Principal dimensions and form targets for one monohull family.

    Lengths are metres. Angles are degrees and named ``*_deg``. Defaults
    describe an original ~11.9 m (39 ft) LOA offshore performance cruiser.
    They are not taken from any upstream vessel model.

    Bounds enforced at construction:
        - every numeric field is finite
        - ``loa_m``, ``lwl_m``, ``beam_m``, ``draft_m`` and freeboards are > 0
        - ``lwl_m <= loa_m``
        - ``beam_m < loa_m`` and ``draft_m < loa_m``
        - ``0 <= deadrise_mid_deg <= 45``
        - ``0 < transom_beam_ratio <= 1``
        - ``0 < bow_entry_half_angle_deg < 45``
        - rocker offsets are >= 0 and strictly less than ``draft_m``
        - when set, ``canoe_body_draft_m`` is > 0 and <= ``draft_m``
        - form-coefficient targets lie in (0, 1)
        - ``lcb_pct_lwl`` lies in the 53.0-55.5 band when set; ``None``
          selects the family precedent target

    ``draft_m`` is the total vessel draft, including a future fin-keel
    appendage. ``canoe_body_draft_m`` is the immersed canoe-body depth
    used by the hull generator. Direct construction defaults it to
    ``0.557`` m. A ``None`` value means the field was absent from a
    legacy ``loftwright.revision.v1`` payload; serializers omit it so
    those revisions keep their original ``content_sha256``. Hull
    generation refuses a ``None`` canoe-body draft rather than
    substituting ``draft_m``.
    """

    loa_m: float = 11.90
    lwl_m: float = 10.80
    beam_m: float = 3.90
    draft_m: float = 2.20
    freeboard_bow_m: float = 1.38
    freeboard_mid_m: float = 1.16
    freeboard_stern_m: float = 1.20
    deadrise_mid_deg: float = 0.5
    transom_beam_ratio: float = 0.50
    bow_entry_half_angle_deg: float = 21.0
    rocker_bow_m: float = 0.16
    rocker_stern_m: float = 0.07
    prismatic_target: float = 0.553
    midship_coeff_target: float = 0.729
    canoe_body_draft_m: float | None = 0.557
    section_family: str = "modern_performance_cruiser"
    transom_variant: str = "family"
    # Percent of LWL from the FP. None means the selected family's precedent target.
    lcb_pct_lwl: float | None = None
    # Stem-to-rocker transition radius, metres. Default is the YD-41 value scaled to LWL 10.80.
    forefoot_radius_m: float = 0.18
    # Stem rake from vertical, degrees. Default is the modern_ends median, 6 deg.
    stem_rake_deg: float = 6.0
    # Depth below the DWL where the straight stem meets the forefoot blend.
    # Default 0.15 m is the earlier forefoot decision.
    forefoot_depth_m: float = 0.15
    # Opt-in forefoot radius bow. Default hull stays the main 5e980f4 geometry.
    experimental_forefoot: bool = False
    # Opt-in local bow edit on the already-faired default hull.
    bow_method: str = "loft"
    # Distance aft of the FP where the tapered wedge starts. Default, not precedent.
    wedge_start_aft_of_fp_m: float = 0.45
    # Plan opening of the wedge at the sheer, metres. Default, not precedent.
    wedge_offset_sheer_m: float = 0.045
    # Profile offset from the stem at the sheer, metres. Default, not precedent.
    profile_offset_m: float = 0.070
    # Height where the profile offset tapers to zero, metres. Default, not precedent.
    profile_taper_end_z_m: float = -0.16
    # Waterplane spacing through the cut zone, metres. Default, not precedent.
    blend_section_spacing_m: float = 0.040

    def __post_init__(self) -> None:
        loa = require_positive("loa_m", self.loa_m)
        lwl = require_positive("lwl_m", self.lwl_m)
        beam = require_positive("beam_m", self.beam_m)
        draft = require_positive("draft_m", self.draft_m)
        fb = require_positive("freeboard_bow_m", self.freeboard_bow_m)
        fm = require_positive("freeboard_mid_m", self.freeboard_mid_m)
        fs = require_positive("freeboard_stern_m", self.freeboard_stern_m)
        deadrise = require_range("deadrise_mid_deg", self.deadrise_mid_deg, 0.0, 45.0)
        transom = require_closed_open_unit("transom_beam_ratio", self.transom_beam_ratio)
        entry = require_finite("bow_entry_half_angle_deg", self.bow_entry_half_angle_deg)
        if entry <= 0.0 or entry >= 45.0:
            raise ValueError(
                f"bow_entry_half_angle_deg must be in (0, 45), got {entry}."
            )
        rocker_bow = require_non_negative("rocker_bow_m", self.rocker_bow_m)
        rocker_stern = require_non_negative("rocker_stern_m", self.rocker_stern_m)
        cp = require_open_unit("prismatic_target", self.prismatic_target)
        cm = require_open_unit("midship_coeff_target", self.midship_coeff_target)
        canoe: float | None
        if self.canoe_body_draft_m is None:
            canoe = None
        else:
            canoe = require_positive("canoe_body_draft_m", self.canoe_body_draft_m)

        if lwl > loa:
            raise ValueError(f"lwl_m ({lwl}) must be <= loa_m ({loa}).")
        if beam >= loa:
            raise ValueError(f"beam_m ({beam}) must be < loa_m ({loa}).")
        if draft >= loa:
            raise ValueError(f"draft_m ({draft}) must be < loa_m ({loa}).")
        if canoe is not None and canoe > draft:
            raise ValueError(
                f"canoe_body_draft_m ({canoe}) must be <= draft_m ({draft})."
            )
        if rocker_bow >= draft:
            raise ValueError(f"rocker_bow_m ({rocker_bow}) must be < draft_m ({draft}).")
        if rocker_stern >= draft:
            raise ValueError(f"rocker_stern_m ({rocker_stern}) must be < draft_m ({draft}).")

        object.__setattr__(self, "loa_m", loa)
        object.__setattr__(self, "lwl_m", lwl)
        object.__setattr__(self, "beam_m", beam)
        object.__setattr__(self, "draft_m", draft)
        object.__setattr__(self, "freeboard_bow_m", fb)
        object.__setattr__(self, "freeboard_mid_m", fm)
        object.__setattr__(self, "freeboard_stern_m", fs)
        object.__setattr__(self, "deadrise_mid_deg", deadrise)
        object.__setattr__(self, "transom_beam_ratio", transom)
        object.__setattr__(self, "bow_entry_half_angle_deg", entry)
        object.__setattr__(self, "rocker_bow_m", rocker_bow)
        object.__setattr__(self, "rocker_stern_m", rocker_stern)
        object.__setattr__(self, "prismatic_target", cp)
        object.__setattr__(self, "midship_coeff_target", cm)
        object.__setattr__(self, "canoe_body_draft_m", canoe)
        from loftwright.domain.family_lcb import LCB_BAND_PCT, family_lcb_target

        family = require_choice(
            "section_family",
            self.section_family,
            (
                "modern_performance_cruiser",
                "ims_cruiser_racer",
                "wineglass_r_class",
                "ior_cruiser_racer",
                "light_modern_cruiser_racer",
                "firm_bilge_performance",
                "shallow_firm_bilge",
                "shoal_centerboard",
                "nd41_performance_cruiser",
            ),
        )
        object.__setattr__(self, "section_family", family)
        if not isinstance(self.transom_variant, str) or not self.transom_variant:
            raise ValueError("transom_variant must be a non-empty string.")
        if self.lcb_pct_lwl is None:
            lcb = family_lcb_target(family)
        else:
            lcb = require_range("lcb_pct_lwl", self.lcb_pct_lwl, LCB_BAND_PCT[0], LCB_BAND_PCT[1])
        object.__setattr__(self, "lcb_pct_lwl", lcb)
        radius = require_range("forefoot_radius_m", self.forefoot_radius_m, 0.08, 0.28)
        object.__setattr__(self, "forefoot_radius_m", radius)
        rake = require_range("stem_rake_deg", self.stem_rake_deg, 0.0, 15.0)
        object.__setattr__(self, "stem_rake_deg", rake)
        depth = require_range("forefoot_depth_m", self.forefoot_depth_m, 0.08, 0.36)
        object.__setattr__(self, "forefoot_depth_m", depth)
        if not isinstance(self.experimental_forefoot, bool):
            raise ValueError("experimental_forefoot must be a bool.")
        method = require_choice("bow_method", self.bow_method, ("loft", "trim_blend"))
        object.__setattr__(self, "bow_method", method)
        if method == "trim_blend" and self.experimental_forefoot:
            raise ValueError("bow_method trim_blend cannot be combined with experimental_forefoot.")
        object.__setattr__(
            self,
            "wedge_start_aft_of_fp_m",
            require_range("wedge_start_aft_of_fp_m", self.wedge_start_aft_of_fp_m, 0.25, 0.50),
        )
        object.__setattr__(
            self,
            "wedge_offset_sheer_m",
            require_range("wedge_offset_sheer_m", self.wedge_offset_sheer_m, 0.020, 0.045),
        )
        object.__setattr__(
            self,
            "profile_offset_m",
            require_range("profile_offset_m", self.profile_offset_m, 0.040, 0.070),
        )
        object.__setattr__(
            self,
            "profile_taper_end_z_m",
            require_range("profile_taper_end_z_m", self.profile_taper_end_z_m, -0.25, 0.40),
        )
        object.__setattr__(
            self,
            "blend_section_spacing_m",
            require_range("blend_section_spacing_m", self.blend_section_spacing_m, 0.040, 0.060),
        )

    def to_dict(self) -> dict[str, object]:
        payload = {item.name: to_plain(getattr(self, item.name)) for item in fields(self)}
        if self.canoe_body_draft_m is None:
            payload.pop("canoe_body_draft_m", None)
        # Legacy revisions predate these fields. Omitting them keeps the
        # stored content hash valid.
        for name in getattr(self, "_legacy_absent", ()):
            payload.pop(name, None)
        return payload

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> "HullParameters":
        """Deserialize parameters, keeping a missing legacy canoe draft as ``None``."""
        if not isinstance(data, Mapping):
            raise ValueError("HullParameters expects an object.")
        payload = dict(data)
        if "canoe_body_draft_m" not in payload:
            payload["canoe_body_draft_m"] = None
        restored = from_plain(cls, payload)
        if not isinstance(restored, cls):
            raise TypeError("HullParameters.from_dict did not return HullParameters.")
        absent = tuple(
            name
            for name in (
                "section_family",
                "transom_variant",
                "lcb_pct_lwl",
                "forefoot_radius_m",
                "stem_rake_deg",
                "forefoot_depth_m",
                "experimental_forefoot",
                "bow_method",
                "wedge_start_aft_of_fp_m",
                "wedge_offset_sheer_m",
                "profile_offset_m",
                "profile_taper_end_z_m",
                "blend_section_spacing_m",
            )
            if name not in data
        )
        if absent:
            object.__setattr__(restored, "_legacy_absent", absent)
        return restored

    @classmethod
    def reference_39ft(cls) -> "HullParameters":
        """Return the default ~11.9 m / 39 ft offshore cruiser parameters."""
        return cls()


CANOE_BODY_DRAFT_REQUIRED = (
    "canoe_body_draft_m must be set explicitly before hull generation; "
    "draft_m includes the keel appendage"
)


def effective_canoe_body_draft_m(params: HullParameters) -> float:
    """Return the immersed canoe-body draft used by the hull generator."""
    if params.canoe_body_draft_m is None:
        raise ValueError(CANOE_BODY_DRAFT_REQUIRED)
    return params.canoe_body_draft_m


# Module-level alias for the same original reference hull.
REFERENCE_39FT = HullParameters.reference_39ft()


@dataclass(frozen=True)
class HullDefinition(CanonicalRecord):
    """Named hull identity plus validated parameters and frame."""

    hull_id: str
    name: str
    vessel_type: str
    parameters: HullParameters
    coordinate_frame: CoordinateFrame = field(default_factory=CoordinateFrame)
    provenance: SourceLicense = field(default_factory=lambda: ORIGINAL_APACHE)
    notes: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "hull_id", require_id("hull_id", self.hull_id))
        object.__setattr__(self, "name", require_non_empty_str("name", self.name))
        object.__setattr__(
            self,
            "vessel_type",
            require_choice("vessel_type", self.vessel_type, VESSEL_TYPES),
        )
        if not isinstance(self.parameters, HullParameters):
            raise ValueError("parameters must be a HullParameters record.")
        if not isinstance(self.coordinate_frame, CoordinateFrame):
            raise ValueError("coordinate_frame must be a CoordinateFrame record.")
        if self.coordinate_frame != CANONICAL_FRAME:
            raise ValueError("coordinate_frame must be the canonical ADR-001 vessel frame.")
        if not isinstance(self.provenance, SourceLicense):
            raise ValueError("provenance must be a SourceLicense record.")
        if not isinstance(self.notes, str):
            raise ValueError("notes must be a string.")
        if "\x00" in self.notes:
            raise ValueError("notes must not contain a NUL byte.")

    @classmethod
    def reference_39ft(cls) -> "HullDefinition":
        return cls(
            hull_id="offshore-cruiser-39ft",
            name="Loftwright 39 ft offshore performance cruiser",
            vessel_type="offshore_performance_cruiser_monohull",
            parameters=HullParameters.reference_39ft(),
            notes="Original Phase 1 reference hull. Dimensions are independent of upstream models.",
        )
