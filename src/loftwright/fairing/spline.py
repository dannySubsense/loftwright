"""Deterministic natural cubic splines used by the batten residual test.

The interpolant is the classical natural cubic spline: second derivatives
vanish at the two ends. Knots must be strictly increasing. Evaluation and
leave-one-out residuals use only IEEE-754 float64 arithmetic so results are
independent of hash seed, timezone, and process identity.
"""

from __future__ import annotations

import numpy as np


def _as_strictly_increasing(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    xs = np.asarray(x, dtype=np.float64).reshape(-1)
    ys = np.asarray(y, dtype=np.float64).reshape(-1)
    if xs.shape != ys.shape:
        raise ValueError("x and v must have the same length.")
    if len(xs) < 2:
        raise ValueError("a spline needs at least two samples.")
    if not np.all(np.isfinite(xs)) or not np.all(np.isfinite(ys)):
        raise ValueError("spline samples must be finite.")
    order = np.argsort(xs, kind="mergesort")
    xs = xs[order]
    ys = ys[order]
    if np.any(np.diff(xs) <= 0.0):
        raise ValueError("spline abscissae must be strictly increasing.")
    return xs, ys


def natural_cubic_second_derivatives(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Return natural-spline second derivatives at the knots."""
    xs, ys = _as_strictly_increasing(x, y)
    n = len(xs) - 1
    m = np.zeros(n + 1, dtype=np.float64)
    if n < 2:
        return m
    h = np.diff(xs)
    alpha = np.zeros(n + 1, dtype=np.float64)
    for i in range(1, n):
        alpha[i] = 3.0 * ((ys[i + 1] - ys[i]) / h[i] - (ys[i] - ys[i - 1]) / h[i - 1])
    ell = np.ones(n + 1, dtype=np.float64)
    mu = np.zeros(n + 1, dtype=np.float64)
    z = np.zeros(n + 1, dtype=np.float64)
    for i in range(1, n):
        ell[i] = 2.0 * (xs[i + 1] - xs[i - 1]) - h[i - 1] * mu[i - 1]
        mu[i] = h[i] / ell[i]
        z[i] = (alpha[i] - h[i - 1] * z[i - 1]) / ell[i]
    for j in range(n - 1, 0, -1):
        m[j] = z[j] - mu[j] * m[j + 1]
    return m


def evaluate_natural_cubic(
    x: np.ndarray,
    y: np.ndarray,
    x_query: float | np.ndarray,
    second: np.ndarray | None = None,
) -> np.ndarray:
    """Evaluate the natural cubic spline at one or more query abscissae."""
    xs, ys = _as_strictly_increasing(x, y)
    moments = natural_cubic_second_derivatives(xs, ys) if second is None else np.asarray(second, dtype=np.float64)
    queries = np.atleast_1d(np.asarray(x_query, dtype=np.float64))
    out = np.zeros(len(queries), dtype=np.float64)
    n = len(xs) - 1
    h = np.diff(xs)
    for k, xv in enumerate(queries):
        if xv <= xs[0]:
            out[k] = ys[0]
            continue
        if xv >= xs[-1]:
            out[k] = ys[-1]
            continue
        i = int(np.searchsorted(xs, xv, side="right") - 1)
        i = min(max(i, 0), n - 1)
        hi = h[i]
        u = 0.0 if hi <= 0.0 else (xv - xs[i]) / hi
        out[k] = (
            (1.0 - u) * ys[i]
            + u * ys[i + 1]
            + ((u ** 3 - u) * moments[i + 1] + ((1.0 - u) ** 3 - (1.0 - u)) * moments[i]) * (hi ** 2) / 6.0
        )
    return out


def leave_one_out_residuals(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Signed leave-one-out residuals at every interior knot.

    Residual ``r_i = v_i - S_{-i}(x_i)``, where ``S_{-i}`` is the natural
    cubic spline through every sample except station ``i``. End stations
    are omitted because a batten is pinned at the endings.
    """
    xs, ys = _as_strictly_increasing(x, y)
    residuals = np.zeros(len(xs), dtype=np.float64)
    if len(xs) < 4:
        return residuals
    for i in range(1, len(xs) - 1):
        mask = np.ones(len(xs), dtype=bool)
        mask[i] = False
        predicted = float(evaluate_natural_cubic(xs[mask], ys[mask], xs[i])[0])
        residuals[i] = ys[i] - predicted
    return residuals
