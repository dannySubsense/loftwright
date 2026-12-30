"""Drawing-station schedules along the design waterline.

The mesh loft stays on its own station count. These fractions only choose
which stations a lines plan draws.
"""

from __future__ import annotations

LINES_STATION_MODES = ("lwl11", "ends_half", "lwl21")
DEFAULT_LINES_STATION_MODE = "lwl11"


def lines_station_fractions(mode: str = DEFAULT_LINES_STATION_MODE) -> tuple[float, ...]:
    """Return LWL station fractions, 0 at the AP and 1 at the FP."""
    if mode == "lwl11":
        return tuple(i / 10.0 for i in range(11))
    if mode == "lwl21":
        return tuple(i / 20.0 for i in range(21))
    if mode == "ends_half":
        base = [i / 10.0 for i in range(11)]
        extra = [0.05, 0.15, 0.85, 0.95]
        return tuple(sorted(set(base + extra)))
    raise ValueError(f"unknown lines station mode {mode!r}")
