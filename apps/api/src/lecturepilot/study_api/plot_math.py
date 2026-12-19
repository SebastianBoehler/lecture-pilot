"""Numeric evaluation of plot trees (see `plot_expression.py`), mirrored by `plotMath.ts`.

The server evaluates a tree only to check that a lesson visual draws something at its
starting values; the browser draws it. Both use the same algorithms for the special
functions (Acklam's normal quantile, the incomplete-beta continued fraction for Student's t;
gamma and erf come from `math` here and from close approximations there), so the two agree to
display precision. Every failure (a domain error, an overflow, an unknown node) is NaN, never an
exception.
"""

from __future__ import annotations

import math

from lecturepilot.study_api.plot_expression import Node

NAN = math.nan


def _safe(fn):
    def wrapped(*args: float) -> float:
        try:
            value = fn(*args)
        except (ValueError, OverflowError, ZeroDivisionError):
            return NAN
        return float(value)

    return wrapped


def _choose(n: float, k: float) -> float:
    if k < 0 or k > n or n < 0:
        return 0.0
    value = math.exp(math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1))
    integral = n == math.floor(n) and k == math.floor(k)
    return float(round(value)) if integral and value < 2**52 else value


def norm_inv(p: float) -> float:
    """Acklam's rational approximation of the standard normal quantile."""
    if not 0 < p < 1:
        return NAN
    a = (-39.69683028665376, 220.9460984245205, -275.9285104469687,
         138.357751867269, -30.66479806614716, 2.506628277459239)  # fmt: skip
    b = (-54.47609879822406, 161.5858368580409, -155.6989798598866,
         66.80131188771972, -13.28068155288572)  # fmt: skip
    c = (-0.007784894002430293, -0.3223964580411365, -2.400758277161838,
         -2.549732539343734, 4.374664141464968, 2.938163982698783)  # fmt: skip
    d = (0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416)
    low = 0.02425
    if p < low or p > 1 - low:
        q = math.sqrt(-2 * math.log(p if p < low else 1 - p))
        num = ((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]
        value = num / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
        return value if p < low else -value
    q = p - 0.5
    r = q * q
    num = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q
    return num / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def _beta_cf(a: float, b: float, x: float) -> float:
    tiny, qab, qap, qam = 1e-300, a + b, a + 1, a - 1
    c, d = 1.0, 1 - qab * x / qap
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((qam + m2) * (a + m2)),
                   -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):  # fmt: skip
            d = 1 + aa * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + aa / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1) < 3e-14:
            break
    return h


def _beta_inc(a: float, b: float, x: float) -> float:
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(
        math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x)
    )
    if x < (a + 1) / (a + b + 2):
        return front * _beta_cf(a, b, x) / a
    return 1 - front * _beta_cf(b, a, 1 - x) / b


def t_cdf(t: float, df: float) -> float:
    if not df > 0 or math.isnan(t):
        return NAN
    if math.isinf(t):
        return 1.0 if t > 0 else 0.0
    tail = 0.5 * _beta_inc(df / 2, 0.5, df / (df + t * t))
    return 1 - tail if t > 0 else tail


def t_inv(p: float, df: float) -> float:
    if not 0 < p < 1 or not df > 0:
        return NAN
    lo, hi = -1.0, 1.0
    for _ in range(80):
        if t_cdf(lo, df) <= p:
            break
        lo *= 2
    for _ in range(80):
        if t_cdf(hi, df) >= p:
            break
        hi *= 2
    for _ in range(100):
        mid = (lo + hi) / 2
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


UNARY = {
    "neg": lambda v: -v, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "tanh": math.tanh, "exp": math.exp, "log": math.log, "sqrt": math.sqrt, "abs": abs,
    "floor": math.floor, "ceil": math.ceil, "round": lambda v: math.floor(v + 0.5),
    "sign": lambda v: (v > 0) - (v < 0), "step": lambda v: 1.0 if v >= 0 else 0.0,
    "gamma": math.gamma, "lgamma": math.lgamma, "fact": lambda v: math.gamma(v + 1),
    "erf": math.erf, "norm_cdf": lambda v: 0.5 * (1 + math.erf(v / math.sqrt(2))),
    "norm_inv": norm_inv,
}  # fmt: skip
BINARY = {
    "+": lambda u, v: u + v, "-": lambda u, v: u - v, "*": lambda u, v: u * v,
    "/": lambda u, v: u / v, "^": math.pow, "max": max, "min": min,
    "choose": _choose, "t_cdf": t_cdf, "t_inv": t_inv,
}  # fmt: skip
_UNARY = {k: _safe(f) for k, f in UNARY.items()}
_BINARY = {k: _safe(f) for k, f in BINARY.items()}
CONSTANTS = {"pi": math.pi, "e": math.e}


def evaluate(node: Node, env: dict[str, float]) -> float:
    """The tree's value with names bound by `env` (NaN on any failure)."""
    if isinstance(node, (int, float)):
        return float(node)
    if isinstance(node, str):
        return float(env.get(node, CONSTANTS.get(node, NAN)))
    op, *args = node
    values = [evaluate(arg, env) for arg in args]
    if any(math.isnan(v) for v in values):
        return NAN
    if len(values) == 1 and op in _UNARY:
        return _UNARY[op](values[0])
    if len(values) == 2 and op in _BINARY:
        return _BINARY[op](values[0], values[1])
    return NAN
