"""Final-answer checks for mathematics and physics: symbolic equivalence and units.

Expressions come from `math_parse` (restricted grammar, explicit construction). Equivalence
is decided by evaluating both sides at fixed pseudo-random points across three magnitude
bands (0.3..3, 3..30, 30..300, both signs) with 30-digit precision, the sampling approach of
established answer checkers, and comparing in that precision with a relative tolerance. A
difference at a valid point refutes equivalence. Agreement at every valid point is accepted
as equal for a final answer (it can never certify a proof), except for piecewise functions
(`abs`), whose pieces sampling cannot cover: agreement there is inconclusive unless both
sides are structurally identical. Points where either side is undefined, or both are below
`ABS_FLOOR`, are skipped; with fewer than `MIN_VALID` usable points the check is
inconclusive and the criterion is left to the rubric grader. Removable singularities (x/x
vs 1) are not distinguished.

Units use pint with our own unit grammar: unit names are looked up one by one and combined
with bounded integer powers; pint's string evaluator never sees learner text.
"""

from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

import sympy

from lecturepilot.study.math_parse import (
    CONSTANTS,
    FUNCTIONS,
    MathInputError,
    build,
    parse,
)

SAMPLES = 12
MIN_VALID = 4
PRECISION = 30
REL_TOL = 1e-15  # relative, in 30-digit arithmetic
ABS_FLOOR = 1e-25  # both sides this small: the point cannot tell them apart
BANDS = ((0.3, 3.0), (3.0, 30.0), (30.0, 300.0))
PIECEWISE = (sympy.Abs,)
DEFAULT_RELATIVE_TOLERANCE = 0.005  # rounded numeric answers; an item tolerance wins
ZERO_SCALE = 1e-12  # below this a nonzero answer to a zero reference is not decided
MAX_UNIT_POWER = 4
_SUPERSCRIPT = re.compile("⁻?[⁰¹²³⁴⁵⁶⁷⁸⁹]+")
_SUPER_DIGITS = str.maketrans("⁻⁰¹²³⁴⁵⁶⁷⁸⁹", "-0123456789")
_UNIT_WORD = re.compile(r"[A-Za-zµμΩ°%]+")

Result = Literal["equal", "different", "inconclusive", "invalid"]


@dataclass(frozen=True)
class MathCheck:
    result: Result
    reason: str = ""


def expression(text: str) -> tuple:
    """(kind, sympy objects): ("expr", e) or ("eq", lhs, rhs). Raises `MathInputError`."""
    node = parse(text)
    if node[0] == "eq":
        return ("eq", build(node[1]), build(node[2]))
    return ("expr", build(node))


def check_expression(given: str, reference: str) -> MathCheck:
    try:
        want = expression(reference)
    except MathInputError:
        return MathCheck("inconclusive", "reference not checkable")
    try:
        got = expression(given)
    except MathInputError as error:
        return MathCheck("invalid", str(error))
    if want[0] == "expr" and got[0] == "eq":
        lone = [side for other, side in ((got[1], got[2]), (got[2], got[1])) if other.is_Symbol]
        if not lone:
            return MathCheck("different", "expected an expression, not an equation")
        got = ("expr", lone[0])
    if want[0] != got[0]:
        return MathCheck("different", "expected an equation")
    if want[0] == "expr":
        return _same(got[1], want[1], ratio=False)
    return _same(got[1] - got[2], want[1] - want[2], ratio=True)


def _same(given: sympy.Expr, wanted: sympy.Expr, *, ratio: bool) -> MathCheck:
    extra = sorted(str(s) for s in given.free_symbols - wanted.free_symbols)
    differs = "not equivalent to the expected answer"
    if extra:
        differs += " (unexpected symbols: " + ", ".join(extra) + ")"
    symbols = sorted(wanted.free_symbols | given.free_symbols, key=str)
    rng = random.Random(1729)
    valid, ratios = 0, []
    for index in range(SAMPLES):
        point = {s: sympy.Float(_sample(rng, index), PRECISION) for s in symbols}
        a, b = _value(given, point), _value(wanted, point)
        if a is None or b is None:
            continue
        if ratio:
            if abs(b) < ABS_FLOOR:
                continue
            ratios.append(a / b)
            valid += 1
            continue
        scale = max(abs(a), abs(b))
        if scale < ABS_FLOOR:
            continue
        valid += 1
        if abs(a - b) > REL_TOL * scale:
            return MathCheck("different", differs)
    if valid < MIN_VALID:
        return MathCheck("inconclusive", "too few points where both sides are defined")
    if ratio:
        first = ratios[0]
        if abs(first) < ABS_FLOOR or any(abs(r - first) > REL_TOL * abs(first) for r in ratios):
            return MathCheck("different", "not equivalent to the expected equation")
    if (given.has(*PIECEWISE) or wanted.has(*PIECEWISE)) and (given - wanted) != 0:
        return MathCheck("inconclusive", "piecewise answers are not decided by sampling")
    return MathCheck("equal")


def _sample(rng: random.Random, index: int) -> float:
    low, high = BANDS[index % len(BANDS)]
    magnitude = math.exp(rng.uniform(math.log(low), math.log(high)))
    return magnitude if rng.random() < 0.5 else -magnitude


def _value(expr: sympy.Expr, point: dict):
    """The value at `point` in 30-digit precision (a sympy number), or None if undefined."""
    try:
        value = expr.evalf(PRECISION, subs=point)
        if value.free_symbols or value.has(sympy.zoo, sympy.nan, sympy.oo, -sympy.oo):
            return None
        real, imag = value.as_real_imag()
        if not (real.is_finite and imag.is_finite):
            return None
        return sympy.Float(real, PRECISION) + sympy.I * sympy.Float(imag, PRECISION)
    except (ArithmeticError, TypeError, ValueError):
        return None


# -- numbers with units ----------------------------------------------------------------------
def check_quantity(
    given: str, expected: float, tolerance: float | None, unit: str | None
) -> MathCheck:
    """A final number, optionally with units, against the reference value in `unit`."""
    number_text, unit_text = split_quantity(given)
    try:
        number = expression(number_text) if number_text.strip() else None
    except MathInputError as error:
        return MathCheck("invalid", str(error))
    if number is None or number[0] != "expr" or number[1].free_symbols:
        return MathCheck("invalid", "the final answer is not a number")
    value = _value(number[1], {})
    if value is None or sympy.im(value) != 0:
        return MathCheck("invalid", "the final answer is not a real number")
    magnitude = float(sympy.re(value))
    if unit:
        try:
            parse_unit(unit)
        except MathInputError:  # an unreadable reference unit: the rubric grader decides
            return MathCheck("inconclusive", "reference unit not checkable")
        if not unit_text:
            return MathCheck("different", "missing unit")
        try:
            magnitude = _convert(magnitude, unit_text, unit)
        except _UnitMismatch:
            return MathCheck("different", "wrong unit or dimension")
        except MathInputError as error:
            return MathCheck("invalid", str(error))
    elif unit_text:
        return MathCheck("inconclusive", "a unit was given but the reference has none")
    return _compare(magnitude, expected, tolerance)


def _compare(value: float, expected: float, tolerance: float | None) -> MathCheck:
    """Scale-aware: relative to the reference's own magnitude (no absolute floor that would
    swallow 1.6e-19 C). A zero reference without a tolerance accepts only zero; a value too
    small to tell from rounding is inconclusive."""
    if tolerance is None and expected == 0:
        if value == 0:
            return MathCheck("equal")
        if abs(value) < ZERO_SCALE:
            return MathCheck("inconclusive", "cannot tell this value from zero")
        return MathCheck("different", "wrong value")
    limit = tolerance if tolerance is not None else abs(expected) * DEFAULT_RELATIVE_TOLERANCE
    if abs(value - expected) <= max(limit, abs(expected) * 1e-12):
        return MathCheck("equal")
    return MathCheck("different", "wrong value")


def split_quantity(text: str) -> tuple[str, str]:
    """(number part, unit part): the unit starts at the first word that is not a function,
    constant or exponent marker."""
    text = text.strip().strip("$").strip()
    for match in _UNIT_WORD.finditer(text):
        word, after = match.group(), text[match.end() :].lstrip()
        if word in FUNCTIONS and after.startswith("("):
            continue
        if word in CONSTANTS and word != "e":
            continue
        if word in ("e", "E") and match.start() and text[match.start() - 1].isdigit():
            if re.match(r"[-+]?\d", text[match.end() :]):
                continue  # scientific notation: 1e5
        return text[: match.start()].strip(), text[match.start() :].strip()
    return text, ""


class _UnitMismatch(Exception):
    pass


@lru_cache(maxsize=1)
def _registry():
    import pint

    return pint.UnitRegistry(autoconvert_offset_to_baseunit=True)


def parse_unit(text: str):
    """A pint unit from the restricted unit grammar: words, `^`/`**` integer powers up to
    `MAX_UNIT_POWER`, `*`, `/`, spaces and one level of parentheses."""
    ureg = _registry()
    norm = text.strip()
    for old, new in (("°C", "degC"), ("°F", "degF"), ("°", "deg"), ("Ω", "ohm"), ("%", "percent")):
        norm = norm.replace(old, new)
    for old, new in (("µ", "u"), ("μ", "u"), ("·", "*"), ("⋅", "*")):
        norm = norm.replace(old, new)
    norm = _SUPERSCRIPT.sub(lambda m: "^" + m.group().translate(_SUPER_DIGITS), norm)
    norm = norm.replace("**", "^")
    if len(norm) > 60 or not re.fullmatch(r"[A-Za-z0-9^*/() \-]+", norm):
        raise MathInputError("unreadable unit")
    toks = re.findall(r"[A-Za-z]+|-?\d+|[\^*/()]", norm)
    unit, pos, divide, depth = ureg.dimensionless, 0, False, 0
    stack: list[tuple] = []
    while pos < len(toks):
        tok = toks[pos]
        pos += 1
        if tok in ("*",):
            continue
        if tok == "/":
            divide = True
            continue
        if tok == "(":
            depth += 1
            if depth > 1:
                raise MathInputError("unreadable unit")
            stack.append((unit, divide))
            unit, divide = ureg.dimensionless, False
            continue
        if tok == ")":
            if not stack:
                raise MathInputError("unreadable unit")
            inner = unit
            unit, divide = stack.pop()
            unit, divide, depth = (unit / inner if divide else unit * inner), False, depth - 1
            continue
        if not tok.isalpha() or len(tok) > 12:
            raise MathInputError("unreadable unit")
        power = 1
        if pos < len(toks) and toks[pos] == "^":
            power, pos = _unit_power(toks, pos + 1), pos + 2
        elif pos < len(toks) and re.fullmatch(r"-?\d", toks[pos]):
            power, pos = _unit_power(toks, pos), pos + 1  # m2, s-1
        try:
            factor = ureg.Unit(tok) ** power
        except Exception as error:  # pint: undefined unit name
            raise MathInputError(f"unknown unit {tok}") from error
        unit, divide = (unit / factor if divide else unit * factor), False
    if stack:
        raise MathInputError("unreadable unit")
    return unit


def _unit_power(toks: list[str], pos: int) -> int:
    if pos >= len(toks) or not re.fullmatch(r"-?\d+", toks[pos]):
        raise MathInputError("unreadable unit power")
    power = int(toks[pos])
    if power == 0 or abs(power) > MAX_UNIT_POWER:
        raise MathInputError("unit power out of range")
    return power


def _convert(magnitude: float, given_unit: str, reference_unit: str) -> float:
    import pint

    want, got = parse_unit(reference_unit), parse_unit(given_unit)
    try:
        return float(_registry().Quantity(magnitude, got).to(want).magnitude)
    except (pint.DimensionalityError, pint.OffsetUnitCalculusError) as error:
        raise _UnitMismatch from error
