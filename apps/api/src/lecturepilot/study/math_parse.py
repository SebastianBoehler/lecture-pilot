"""Restricted parser for learner math answers: a small allowlisted grammar, never `eval`.

Learner text is tokenised against an allowlist, parsed by recursive descent into a bounded
tuple AST and then built into SymPy objects by explicit constructors (`Integer`, `Symbol`,
`Add`, `Mul`, `Pow`, allowlisted functions). `sympy.parse_expr`, `sympify` and Python `eval`
are never applied to learner text. Caps bound the input length, token count, nesting depth,
node count, literal size and the size of exact numbers built from powers.

Grammar: equation := expr ['=' expr]; expr := term (('+'|'-') term)*;
term := unary (('*'|'/'|implicit) unary)*; unary := ('+'|'-') unary | power;
power := atom ['^' unary]; atom := number | name | name '(' equation-free expr ')' | '(' expr ')'.
Unknown letter runs split into one-letter symbols (`xy` = x*y); `v_0` is one symbol.
"""

from __future__ import annotations

import re
from fractions import Fraction

import sympy

MAX_CHARS = 200
MAX_TOKENS = 120
MAX_DEPTH = 12  # nested parentheses or function calls
MAX_NODES = 160
MAX_LITERAL_DIGITS = 15
MAX_LITERAL_EXPONENT = 300  # 1e300 is fine, 1e999999999 is refused before it is built
MAX_EXPONENT = 64  # an exact numeric exponent above this is refused
MAX_EXACT_BITS = 8_000  # exact rationals built from powers stay below ~2,400 digits

FUNCTIONS = {
    "sin": sympy.sin,
    "cos": sympy.cos,
    "tan": sympy.tan,
    "asin": sympy.asin,
    "acos": sympy.acos,
    "atan": sympy.atan,
    "arcsin": sympy.asin,
    "arccos": sympy.acos,
    "arctan": sympy.atan,
    "sinh": sympy.sinh,
    "cosh": sympy.cosh,
    "tanh": sympy.tanh,
    "exp": sympy.exp,
    "ln": sympy.log,
    "log": sympy.log,
    "sqrt": sympy.sqrt,
    "abs": sympy.Abs,
}
CONSTANTS = {"pi": sympy.pi, "e": sympy.E}
GREEK = frozenset(
    "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron rho "
    "sigma tau upsilon phi chi psi omega Gamma Delta Theta Lambda Xi Sigma Phi Psi Omega".split()
)
_UNICODE_GREEK = dict(zip("παβγδεθλμσφωΔΘΛΣΦΩ", [
    "pi", "alpha", "beta", "gamma", "delta", "epsilon", "theta", "lambda", "mu", "sigma",
    "phi", "omega", "Delta", "Theta", "Lambda", "Sigma", "Phi", "Omega",
]))  # fmt: skip
_TOKEN = re.compile(
    r"\s*(?:(?P<num>\d+(?:\.\d*)?(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?)"
    r"|(?P<name>[A-Za-z]+(?:_[A-Za-z0-9]{1,4})?)|(?P<op>\*\*|[-+*/^()=]))"
)


class MathInputError(ValueError):
    """The text is outside the restricted grammar or exceeds a cap."""


def normalise(text: str) -> str:
    """Typographic and light LaTeX spellings onto the ASCII grammar (bounded, no recursion)."""
    if len(text) > MAX_CHARS * 2:
        raise MathInputError("answer too long")
    out = text.strip().strip("$").strip()
    for old, new in (("−", "-"), ("·", "*"), ("×", "*"), ("÷", "/"), ("²", "^2"), ("³", "^3")):
        out = out.replace(old, new)
    for letter, name in _UNICODE_GREEK.items():
        out = out.replace(letter, f" {name} ")
    out = re.sub(r"\\(?:left|right|,|;|!|\s)", "", out)
    out = re.sub(r"\\(?:cdot|times)", "*", out)
    for _ in range(8):  # \frac{a}{b} and \sqrt{a} with brace-free arguments, innermost first
        changed = re.sub(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", r"((\1)/(\2))", out)
        changed = re.sub(r"\\sqrt\{([^{}]*)\}", r"sqrt(\1)", changed)
        if changed == out:
            break
        out = changed
    out = re.sub(r"\\([A-Za-z]+)", r"\1", out).replace("{", "(").replace("}", ")")
    out = re.sub(r"(?<=\d),(?=\d)", ".", out)  # decimal comma
    if len(out) > MAX_CHARS:
        raise MathInputError("answer too long")
    return out


def tokens(text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    pos = 0
    text = text.rstrip()
    while pos < len(text):
        match = _TOKEN.match(text, pos)
        if match is None or match.end() == pos:
            raise MathInputError(f"unexpected character {text[pos]!r}")
        pos = match.end()
        kind = match.lastgroup or ""
        value = match.group(kind)
        if kind == "name":
            found.extend(_split_name(value))
        else:
            found.append((kind, "^" if value == "**" else value))
        if len(found) > MAX_TOKENS:
            raise MathInputError("answer has too many symbols")
    return found


def _split_name(run: str) -> list[tuple[str, str]]:
    base, _, sub = run.partition("_")
    if not sub and (base in FUNCTIONS or base in CONSTANTS or base in GREEK):
        return [("name", base)]
    if base in GREEK:
        return [("name", run)]
    letters = list(base)
    if sub:
        letters[-1] = f"{letters[-1]}_{sub}"
    return [("name", letter) for letter in letters]


class _Parser:
    def __init__(self, toks: list[tuple[str, str]]) -> None:
        self.toks, self.i, self.nodes = toks, 0, 0

    def peek(self) -> tuple[str, str] | None:
        return self.toks[self.i] if self.i < len(self.toks) else None

    def take(self, value: str | None = None) -> tuple[str, str]:
        tok = self.peek()
        if tok is None or (value is not None and tok[1] != value):
            raise MathInputError(f"expected {value or 'more input'}")
        self.i += 1
        return tok

    def _count(self) -> None:
        self.nodes += 1
        if self.nodes > MAX_NODES:
            raise MathInputError("answer is too large")

    def node(self, *parts) -> tuple:
        self._count()
        return parts

    def equation(self) -> tuple:
        left = self.expr(0)
        if self.peek() == ("op", "="):
            self.take("=")
            right = self.expr(0)
            left = self.node("eq", left, right)
        if self.peek() is not None:
            raise MathInputError(f"unexpected {self.peek()[1]!r}")
        return left

    def expr(self, depth: int) -> tuple:
        self._deep(depth)
        left = self.term(depth)
        while self.peek() in (("op", "+"), ("op", "-")):
            op = self.take()[1]
            right = self.term(depth)
            left = self.node("add", left, right if op == "+" else self.node("neg", right))
        return left

    def term(self, depth: int) -> tuple:
        left = self.unary(depth)
        while True:
            tok = self.peek()
            if tok in (("op", "*"), ("op", "/")):
                op = self.take()[1]
                right = self.unary(depth)
                left = self.node("mul" if op == "*" else "div", left, right)
            elif tok is not None and (tok[0] in ("num", "name") or tok == ("op", "(")):
                left = self.node("mul", left, self.power(depth))  # implicit product
            else:
                return left

    def unary(self, depth: int) -> tuple:
        signs = 0
        while self.peek() in (("op", "-"), ("op", "+")):
            signs += self.take()[1] == "-"
            self._count()
        inner = self.power(depth)
        return self.node("neg", inner) if signs % 2 else inner

    def power(self, depth: int) -> tuple:
        self._deep(depth)
        base = self.atom(depth)
        if self.peek() == ("op", "^"):
            self.take("^")
            return self.node("pow", base, self.unary(depth + 1))  # right-associative chain
        return base

    def atom(self, depth: int) -> tuple:
        kind, value = self.take()
        if kind == "num":
            return self.node("num", value)
        if kind == "name":
            if value in FUNCTIONS:
                self.take("(")
                inner = self.expr(depth + 1)
                self.take(")")
                return self.node("fn", value, inner)
            return self.node("name", value)
        if value == "(":
            inner = self.expr(depth + 1)
            self.take(")")
            return inner
        raise MathInputError(f"unexpected {value!r}")

    def _deep(self, depth: int) -> None:
        if depth > MAX_DEPTH:
            raise MathInputError("answer is nested too deeply")


def parse(text: str) -> tuple:
    """The bounded AST of one expression or equation."""
    toks = tokens(normalise(text))
    if not toks:
        raise MathInputError("empty answer")
    return _Parser(toks).equation()


def build(node: tuple) -> sympy.Expr:
    """Explicit SymPy construction of a parsed AST (no string ever reaches SymPy)."""
    kind = node[0]
    if kind == "num":
        return _number(node[1])
    if kind == "name":
        name = node[1]
        return CONSTANTS[name] if name in CONSTANTS else sympy.Symbol(name, real=True)
    if kind == "fn":
        return FUNCTIONS[node[1]](build(node[2]))
    if kind == "neg":
        return sympy.Mul(sympy.Integer(-1), build(node[1]))
    left, right = build(node[1]), build(node[2])
    if kind == "add":
        return sympy.Add(left, right)
    if kind == "mul":
        return _bounded(sympy.Mul(left, right))
    if kind == "div":
        if right == 0:
            raise MathInputError("division by zero")
        return _bounded(sympy.Mul(left, sympy.Pow(right, -1)))
    if kind == "pow":
        return _power(left, right)
    raise MathInputError("equations are compared side by side")


def _number(text: str) -> sympy.Expr:
    mantissa, _, power = text.lower().partition("e")
    if len(mantissa.replace(".", "").lstrip("0")) > MAX_LITERAL_DIGITS:
        raise MathInputError("number has too many digits")
    if power and abs(int(power)) > MAX_LITERAL_EXPONENT:
        raise MathInputError("number is too large")  # checked before building 10**power
    exact = Fraction(text)
    if max(exact.numerator.bit_length(), exact.denominator.bit_length()) > MAX_EXACT_BITS:
        raise MathInputError("number is too large")
    return sympy.Rational(exact.numerator, exact.denominator)


def _power(base: sympy.Expr, exponent: sympy.Expr) -> sympy.Expr:
    if exponent.is_number:
        if exponent.is_Rational and abs(exponent) > MAX_EXPONENT:
            raise MathInputError("exponent is too large")
        if base.is_Rational and exponent.is_Rational:
            bits = max(abs(base.p).bit_length(), abs(base.q).bit_length(), 1)
            if bits * abs(exponent) > MAX_EXACT_BITS:
                raise MathInputError("number is too large")
    if base == 0 and exponent.is_number and exponent.is_negative:
        raise MathInputError("division by zero")
    return _bounded(sympy.Pow(base, exponent))


def _bounded(value: sympy.Expr) -> sympy.Expr:
    if value.is_Rational and max(abs(value.p).bit_length(), value.q.bit_length()) > MAX_EXACT_BITS:
        raise MathInputError("number is too large")
    return value
