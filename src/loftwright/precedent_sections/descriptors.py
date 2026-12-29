"""Deterministic half-section shape descriptors.

Coordinates follow the hull convention: half-breadth ``y`` is positive to port,
``z`` is positive up, and the design waterline is ``z = 0``.

Curvature is measured on a faired, arc-length resample of the section so the
bilge radius does not depend on how many raw samples the polyline happens to
carry. A sharp corner is reported as the finite radius of the fit window, not
as infinity.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

RESAMPLE_COUNT = 401
FIT_WINDOW_M = 0.18
SMOOTH_SIGMA_M = 0.010
FLAT_CURVATURE_FRACTION = 0.12


@dataclass(frozen=True)
class SectionDescriptors:
    """Shape numbers for one half-section polyline from keel to sheer."""

    deadrise_deg: float
    max_curvature_per_m: float
    max_curvature_girth_frac: float
    curvature_spike_ratio: float
    bilge_slackness: float
    flare_dwl_deg: float
    flare_sheer_deg: float
    curvature_sign_changes: int
    section_area_coeff: float
    local_beam_m: float
    local_depth_m: float
    local_beam_over_depth: float
    turn_z_m: float
    turn_z_over_depth: float
    turn_above_dwl: bool
    turn_location_defined: bool
    min_bilge_radius_m: float
    turn_girth_m: float
    turn_girth_frac: float
    n_points: int

    def to_dict(self) -> dict[str, float | int | bool]:
        return asdict(self)


def _as_arrays(half_breadth: list[float] | np.ndarray, z: list[float] | np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    y = np.asarray(half_breadth, dtype=np.float64)
    zz = np.asarray(z, dtype=np.float64)
    if y.shape != zz.shape or y.ndim != 1 or len(y) < 4:
        raise ValueError("half-section needs at least 4 matching y/z samples")
    # Keep keel-to-sheer order. Sorting by z would erase hollow garboards
    # and reverse-curvature wineglass sections.
    if zz[-1] < zz[0]:
        y, zz = y[::-1], zz[::-1]
    keep = np.ones(len(zz), dtype=bool)
    keep[1:] = np.hypot(np.diff(y), np.diff(zz)) > 1e-9
    y, zz = y[keep], zz[keep]
    if len(y) < 4:
        raise ValueError("half-section needs at least 4 distinct samples")
    return y, zz


def _girth(y: np.ndarray, z: np.ndarray) -> np.ndarray:
    ds = np.hypot(np.diff(y), np.diff(z))
    return np.concatenate([[0.0], np.cumsum(ds)])


def _centripetal_catmull_rom(
    y: np.ndarray,
    z: np.ndarray,
    n_per: int = 16,
    alpha: float = 0.5,
) -> tuple[np.ndarray, np.ndarray]:
    """Interpolate with centripetal Catmull-Rom (alpha=0.5).

    Centripetal spacing cannot form a cusp or loop when a short bilge arc
    is followed by a long topside segment. Endpoints are reflected so the
    spline still interpolates the first and last samples.
    """
    pts = np.column_stack([y, z]).astype(np.float64)
    if len(pts) < 2:
        return y.copy(), z.copy()
    start = pts[0] - (pts[1] - pts[0])
    end = pts[-1] + (pts[-1] - pts[-2])
    ctrl = np.vstack([start, pts, end])

    def next_t(ti: float, a: np.ndarray, b: np.ndarray) -> float:
        dist = float(np.hypot(*(b - a)))
        return ti + max(dist, 1e-12) ** alpha

    ys: list[float] = []
    zs: list[float] = []
    for i in range(1, len(ctrl) - 2):
        p0, p1, p2, p3 = ctrl[i - 1], ctrl[i], ctrl[i + 1], ctrl[i + 2]
        t0 = 0.0
        t1 = next_t(t0, p0, p1)
        t2 = next_t(t1, p1, p2)
        t3 = next_t(t2, p2, p3)
        last = i == len(ctrl) - 3
        steps = n_per + (1 if last else 0)
        for k in range(steps):
            t = t1 + (t2 - t1) * (k / n_per)
            a1 = ((t1 - t) / (t1 - t0)) * p0 + ((t - t0) / (t1 - t0)) * p1
            a2 = ((t2 - t) / (t2 - t1)) * p1 + ((t - t1) / (t2 - t1)) * p2
            a3 = ((t3 - t) / (t3 - t2)) * p2 + ((t - t2) / (t3 - t2)) * p3
            b1 = ((t2 - t) / (t2 - t0)) * a1 + ((t - t0) / (t2 - t0)) * a2
            b2 = ((t3 - t) / (t3 - t1)) * a2 + ((t - t1) / (t3 - t1)) * a3
            c = ((t2 - t) / (t2 - t1)) * b1 + ((t - t1) / (t2 - t1)) * b2
            ys.append(float(c[0]))
            zs.append(float(c[1]))
    return np.asarray(ys, dtype=np.float64), np.asarray(zs, dtype=np.float64)


def _resample_arc(y: np.ndarray, z: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    s = _girth(y, z)
    if float(s[-1]) <= 1e-12:
        raise ValueError("half-section has zero girth")
    targets = np.linspace(0.0, float(s[-1]), n)
    return np.interp(targets, s, y), np.interp(targets, s, z), targets


def _smooth_along_girth(y: np.ndarray, z: np.ndarray, s: np.ndarray, sigma_m: float) -> tuple[np.ndarray, np.ndarray]:
    ds = float(s[1] - s[0]) if len(s) > 1 else sigma_m
    sigma = max(sigma_m / max(ds, 1e-9), 0.6)
    radius = int(np.ceil(3.0 * sigma))
    grid = np.arange(-radius, radius + 1, dtype=np.float64)
    kernel = np.exp(-0.5 * (grid / sigma) ** 2)
    kernel /= float(kernel.sum())
    y_pad = np.pad(y, radius, mode="edge")
    z_pad = np.pad(z, radius, mode="edge")
    return np.convolve(y_pad, kernel, mode="valid"), np.convolve(z_pad, kernel, mode="valid")


def fair_section(
    half_breadth: list[float] | np.ndarray,
    z: list[float] | np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return a faired arc-length sample used for every curvature descriptor."""
    y, zz = _as_arrays(half_breadth, z)
    # Interpolate the tabulated / sampled vertices first. A linear
    # arc-length resample of a sparse arc sits on the chords and reads a
    # small radius. Centripetal Catmull-Rom (alpha=0.5) recovers the arc
    # and cannot loop when the last topside segment is long.
    n_per = max(4, int(np.ceil(RESAMPLE_COUNT / max(len(y) - 1, 1))))
    y_s, z_s = _centripetal_catmull_rom(y, zz, n_per=n_per, alpha=0.5)
    y_r, z_r, s = _resample_arc(y_s, z_s, RESAMPLE_COUNT)
    y_f, z_f = _smooth_along_girth(y_r, z_r, s, SMOOTH_SIGMA_M)
    return _resample_arc(y_f, z_f, RESAMPLE_COUNT)


def _fit_radius(y: np.ndarray, z: np.ndarray) -> float:
    if len(y) < 3:
        return float("inf")
    design = np.column_stack([y, z, np.ones(len(y))])
    rhs = -(y * y + z * z)
    try:
        d_coef, e_coef, f_coef = np.linalg.lstsq(design, rhs, rcond=None)[0]
    except np.linalg.LinAlgError:
        return float("inf")
    radius_sq = (d_coef / 2.0) ** 2 + (e_coef / 2.0) ** 2 - f_coef
    if not np.isfinite(radius_sq) or radius_sq <= 1e-12:
        return float("inf")
    return float(np.sqrt(radius_sq))


def _median_filter_radii(radii: np.ndarray, width: int = 7) -> np.ndarray:
    """Suppress isolated fit spikes without moving a sustained bilge minimum."""
    out = radii.copy()
    half = width // 2
    for i in range(len(radii)):
        window = radii[max(0, i - half) : min(len(radii), i + half + 1)]
        finite = window[np.isfinite(window)]
        if len(finite):
            out[i] = float(np.median(finite))
    return out


def fitted_radius_along_girth(y: np.ndarray, z: np.ndarray, s: np.ndarray) -> np.ndarray:
    """Circle-fit radius in a fixed arc-length window. Ends without a full window stay infinite."""
    radii = np.full(len(s), np.inf, dtype=np.float64)
    half = 0.5 * FIT_WINDOW_M
    for i, girth in enumerate(s):
        if girth < half or girth > float(s[-1]) - half:
            continue
        mask = np.abs(s - girth) <= half
        if int(np.count_nonzero(mask)) < 8:
            continue
        radii[i] = float("inf") if _window_is_straight(y[mask], z[mask]) else _fit_radius(y[mask], z[mask])
    return radii


def _window_is_straight(y: np.ndarray, z: np.ndarray, tol_m: float = 0.0008) -> bool:
    """A window is straight when every point lies within ``tol_m`` of its chord."""
    p0 = np.array([y[0], z[0]], dtype=np.float64)
    p1 = np.array([y[-1], z[-1]], dtype=np.float64)
    chord = p1 - p0
    length = float(np.hypot(chord[0], chord[1]))
    if length <= 1e-12:
        return True
    pts = np.column_stack([y, z])
    offset = pts - p0
    cross = np.abs(offset[:, 0] * chord[1] - offset[:, 1] * chord[0]) / length
    return float(np.max(cross)) <= tol_m


def signed_curvature_along_girth(
    half_breadth: list[float] | np.ndarray,
    z: list[float] | np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Return girth ``s`` and signed curvature on the faired arc-length sample."""
    y, zz, s = fair_section(half_breadth, z)
    radii = _median_filter_radii(fitted_radius_along_girth(y, zz, s))
    kappa = np.zeros(len(s), dtype=np.float64)
    finite = np.isfinite(radii) & (radii > 1e-9) & (radii < 50.0)
    dy = np.gradient(y, s)
    dz = np.gradient(zz, s)
    theta = np.unwrap(np.arctan2(dy, dz))
    turn = np.convolve(np.gradient(theta, s), np.ones(9) / 9.0, mode="same")
    sign = np.sign(turn)
    sign[sign == 0.0] = 1.0
    kappa[finite] = sign[finite] * (1.0 / radii[finite])
    return s, kappa


def _polyline_crossings(y: np.ndarray, z: np.ndarray, z_query: float) -> list[tuple[int, float, float]]:
    hits: list[tuple[int, float, float]] = []
    for i in range(len(z) - 1):
        z0 = float(z[i] - z_query)
        z1 = float(z[i + 1] - z_query)
        if z0 == 0.0:
            hits.append((i, float(y[i]), float(z[i])))
        elif z0 * z1 < 0.0:
            t = z0 / (z0 - z1)
            hits.append((i, float(y[i] + t * (y[i + 1] - y[i])), float(z_query)))
    if abs(float(z[-1] - z_query)) <= 1e-12:
        hits.append((len(z) - 2, float(y[-1]), float(z[-1])))
    return hits


def _angle_from_vertical(y: np.ndarray, z: np.ndarray, z_query: float) -> float:
    """Flare: degrees from vertical, positive when half-breadth grows upward."""
    hits = _polyline_crossings(y, z, z_query)
    if hits:
        i, _, _ = hits[-1]
        i1 = min(i + 1, len(z) - 1)
        dy = float(y[i1] - y[i])
        dz = float(z[i1] - z[i])
    elif z_query <= float(np.min(z)):
        dy = float(y[1] - y[0])
        dz = float(z[1] - z[0])
    else:
        dy = float(y[-1] - y[-2])
        dz = float(z[-1] - z[-2])
    if abs(dz) < 1e-12 and abs(dy) < 1e-12:
        return 0.0
    return float(np.degrees(np.arctan2(dy, dz)))


def immersed_half_area(
    half_breadth: list[float] | np.ndarray,
    z: list[float] | np.ndarray,
    z_dwl: float = 0.0,
) -> tuple[float, float, float]:
    """Return immersed half-area, waterline half-breadth, and local depth, clipped at ``z_dwl``."""
    y, zz = _as_arrays(half_breadth, z)
    return _immersed_half_area(y, zz, z_dwl)


def _immersed_half_area(y: np.ndarray, z: np.ndarray, z_dwl: float) -> tuple[float, float, float]:
    keel_z = float(np.min(z))
    depth = float(z_dwl - keel_z)
    hits = _polyline_crossings(y, z, z_dwl)
    y_wl = float(hits[-1][1]) if hits else float(y[int(np.argmin(np.abs(z - z_dwl)))])
    pts: list[tuple[float, float]] = []
    for i in range(len(z)):
        if z[i] <= z_dwl + 1e-12:
            pts.append((float(y[i]), float(z[i])))
        if i < len(z) - 1 and (z[i] - z_dwl) * (z[i + 1] - z_dwl) < 0.0:
            t = (z_dwl - z[i]) / (z[i + 1] - z[i])
            pts.append((float(y[i] + t * (y[i + 1] - y[i])), float(z_dwl)))
    if len(pts) < 2 or depth <= 1e-9 or y_wl <= 1e-9:
        return 0.0, y_wl, depth
    poly = pts + [(0.0, pts[-1][1]), (0.0, pts[0][1])]
    area = 0.0
    for i in range(len(poly) - 1):
        area += poly[i][0] * poly[i + 1][1] - poly[i + 1][0] * poly[i][1]
    return abs(area) * 0.5, y_wl, depth


def max_area_cm(stations: list[dict], bwl_m: float, tc_m: float, z_dwl: float = 0.0) -> float:
    """Midship coefficient from the maximum immersed section area, clipped at the waterline."""
    if bwl_m <= 0.0 or tc_m <= 0.0:
        return 0.0
    best = 0.0
    for station in stations:
        area, _, _ = immersed_half_area(station["half_breadth_m"], station["z_m"], z_dwl)
        best = max(best, (2.0 * area) / (bwl_m * tc_m))
    return float(best)


def describe_half_section(
    half_breadth: list[float] | np.ndarray,
    z: list[float] | np.ndarray,
    *,
    z_dwl: float = 0.0,
) -> SectionDescriptors:
    """Compute bilge, flare, and curvature descriptors for one half-section."""
    y_raw, z_raw = _as_arrays(half_breadth, z)
    y, zz, s = fair_section(y_raw, z_raw)
    radii = fitted_radius_along_girth(y, zz, s)
    radii = _median_filter_radii(radii)
    finite = np.isfinite(radii) & (radii > 1e-9)
    if not np.any(finite):
        # A straight or nearly straight polyline has no bilge. Report a large
        # finite radius so callers can still tabulate the section.
        radii = np.full(len(s), 1.0e6, dtype=np.float64)
        finite = np.ones(len(s), dtype=bool)
    kappa = np.zeros(len(s), dtype=np.float64)
    kappa[finite] = 1.0 / radii[finite]
    peak_i = int(np.argmax(kappa))
    finite_k = kappa[finite]
    median_k = float(np.median(finite_k))
    spike = float(kappa[peak_i] / median_k) if median_k > 1e-12 else float("inf")

    i0 = 0
    while i0 < len(y_raw) - 2 and y_raw[i0 + 1] < 0.04 * max(float(np.max(y_raw)), 1e-6):
        dy_k = float(y_raw[i0 + 1] - y_raw[i0])
        dz_k = float(z_raw[i0 + 1] - z_raw[i0])
        if abs(dy_k) > 1e-9 and abs(dz_k / dy_k) < 4.0:
            break
        i0 += 1
    dy0 = float(y_raw[i0 + 1] - y_raw[i0])
    dz0 = float(z_raw[i0 + 1] - z_raw[i0])
    deadrise = float(np.degrees(np.arctan2(dz0, dy0 if abs(dy0) > 1e-12 else 1e-12)))

    area, y_wl, depth = _immersed_half_area(y_raw, z_raw, z_dwl)
    area_coeff = 0.0 if depth <= 1e-9 or y_wl <= 1e-9 else area / (y_wl * depth)

    smooth = np.convolve(np.where(finite, kappa, 0.0), np.ones(5) / 5.0, mode="same")
    thresh = 0.15 * float(np.max(smooth)) if float(np.max(smooth)) > 0 else 0.0
    signs = np.sign(np.gradient(np.unwrap(np.arctan2(np.gradient(y, s), np.gradient(zz, s))), s))
    signs[smooth < thresh] = 0.0
    nonzero = signs[signs != 0.0]
    changes = int(np.count_nonzero(np.diff(nonzero))) if len(nonzero) > 1 else 0

    # Bilge radius is the immersed turn. A separate flare knuckle above the
    # DWL is left to the flare descriptors.
    keel = float(np.min(zz))
    bilge_band = finite & (zz <= z_dwl + 0.02) & (zz >= keel + 0.04 * max(depth, 1e-6))
    if int(np.count_nonzero(bilge_band)) < 3:
        bilge_band = finite
    band_idx = np.flatnonzero(bilge_band)
    band_radii = radii[band_idx]
    median_radius = float(np.median(band_radii))
    curvature_span = float(np.percentile(band_radii, 90) - np.percentile(band_radii, 10))
    raw_min = float(np.min(band_radii))
    near_min_frac = float(np.mean(band_radii <= raw_min * 1.08))
    flat = curvature_span <= 0.50 * max(median_radius, 1e-9)
    # Noise on a large sparse arc can drop one window just outside the
    # flat-span test. An isolated dip on an otherwise circular band still
    # reports the median radius.
    if (
        not flat
        and near_min_frac < 0.04
        and curvature_span <= 0.65 * max(median_radius, 1e-9)
    ):
        flat = True
    # On a circular section the local minima are noise. Report the median
    # fitted radius, which stays at the true radius under sampling and noise.
    min_radius = median_radius if flat else raw_min
    near = band_idx[band_radii <= min_radius * 1.08]
    # Flat curvature, as on a circular section, has no unique bilge. The tie
    # rule picks the near-minimum point closest to the DWL and marks the
    # location undefined so callers do not treat it as a design feature.
    if flat or len(near) > 0.30 * len(band_idx):
        turn_i = int(near[int(np.argmin(np.abs(zz[near] - z_dwl)))])
        turn_defined = False
    else:
        turn_i = int(near[int(np.argmin(radii[near]))])
        if len(near) > 1:
            tied = near[np.abs(radii[near] - float(np.min(radii[near]))) <= 1e-6]
            turn_i = int(tied[int(np.argmin(np.abs(zz[tied] - z_dwl)))])
        turn_defined = True

    half_level = 2.0 * min_radius
    left = turn_i
    while left > 0 and radii[left - 1] <= half_level:
        left -= 1
    right = turn_i
    while right < len(radii) - 1 and radii[right + 1] <= half_level:
        right += 1
    turn_girth = float(s[right] - s[left])
    turn_z = float(zz[turn_i])
    local_beam = 2.0 * y_wl

    return SectionDescriptors(
        deadrise_deg=deadrise,
        max_curvature_per_m=float(kappa[peak_i]),
        max_curvature_girth_frac=float(s[peak_i] / s[-1]),
        curvature_spike_ratio=spike,
        bilge_slackness=float(area_coeff),
        flare_dwl_deg=_angle_from_vertical(y_raw, z_raw, z_dwl),
        flare_sheer_deg=_angle_from_vertical(y_raw, z_raw, float(z_raw[-1])),
        curvature_sign_changes=changes,
        section_area_coeff=float(area_coeff),
        local_beam_m=float(local_beam),
        local_depth_m=float(depth),
        local_beam_over_depth=float(local_beam / depth) if depth > 1e-9 else 0.0,
        turn_z_m=turn_z,
        turn_z_over_depth=float((turn_z - z_dwl) / depth) if depth > 1e-9 else 0.0,
        turn_above_dwl=bool(turn_z > z_dwl + 1e-6),
        turn_location_defined=turn_defined,
        min_bilge_radius_m=min_radius,
        turn_girth_m=turn_girth,
        turn_girth_frac=float(turn_girth / s[-1]),
        n_points=int(len(y_raw)),
    )


def describe_hull_stations(
    stations: list[dict],
    *,
    bwl_m: float | None = None,
    tc_m: float | None = None,
    cm: float | None = None,
) -> list[dict]:
    """Describe every station dict that contains ``half_breadth_m`` and ``z_m``."""
    out = []
    bwl_over_tc = None if bwl_m is None or tc_m is None or tc_m == 0.0 else float(bwl_m) / float(tc_m)
    for st in stations:
        desc = describe_half_section(st["half_breadth_m"], st["z_m"])
        row = {"station": st["station"], **desc.to_dict()}
        if bwl_over_tc is not None:
            row["bwl_over_tc"] = bwl_over_tc
        if cm is not None:
            row["cm"] = float(cm)
        out.append(row)
    return out
