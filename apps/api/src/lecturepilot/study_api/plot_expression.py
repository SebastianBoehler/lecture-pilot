"""Restricted grammar for lesson function plots, parsed into a JSON tree the browser evaluates.

The model writes `y = f(x)` as text, for example `max(0, x)` or `a / (1 + exp(-b*x))`. Only
this module parses it; the browser walks the resulting tree and never parses or evaluates
text. Grammar (no implicit multiplication, `^` binds tighter than unary minus):

    expr  := term (('+' | '-') term)*
    term  := unary (('*' | '/') unary)*
    unary := '-' unary | power
    power := atom ['^' unary]
    atom  := number | name | function '(' expr (',' expr)* ')' | '(' expr ')'

`-2^x` is rejected as ambiguous (it would mean `-(2^x)`); write `(-2)^x` or `-(2^x)`.

Tree nodes are a number, a name (`x`, `a`, `b`, `c`, `pi`, `e`, or the names a caller
allows, such as an explainer's parameters) or `[op, *children]` where `op` is `+ - * / ^ neg`
or an allowlisted function. `plot_math.py` and the browser's `plotMath.ts` evaluate trees.
"""

from __future__ import annotations

import math
import re

MAX_CHARS = 240
MAX_NODES = 80
MAX_DEPTH = 10
FUNCTIONS = {
    "sin": 1, "cos": 1, "tan": 1, "tanh": 1, "exp": 1, "log": 1, "sqrt": 1, "abs": 1,
    "max": 2, "min": 2, "floor": 1, "ceil": 1, "round": 1, "sign": 1, "step": 1,
    "gamma": 1, "lgamma": 1, "fact": 1, "choose": 2, "erf": 1,
    "norm_cdf": 1, "norm_inv": 1, "t_cdf": 2, "t_inv": 2,
}  # fmt: skip
ALIASES = {"ln": "log"}
NAMES = frozenset({"x", "a", "b", "c", "pi", "e"})
PARAMETERS = ("a", "b", "c")
_TOKEN = re.compile(
    r"\s*(?:(?P<num>\d+(?:\.\d+)?|\.\d+)|(?P<name>[a-z][a-z0-9_]*)|(?P<op>[-+*/^(),]))"
)

Node = float | str | list


class PlotExpressionError(ValueError):
    pass


def parse_plot_expression(
    text: str, names: frozenset[str] = NAMES, require: tuple[str, ...] = ("x",)
) -> Node:
    """`names`: the variables allowed; `require`: one of them must occur (empty: none)."""
    if not text or len(text) > MAX_CHARS:
        raise PlotExpressionError(f"expression must have 1 to {MAX_CHARS} characters")
    node = _Parser(_tokens(text), names).parse()
    if require and not set(require) & names_used(node):
        raise PlotExpressionError(f"expression must use {' or '.join(require)}")
    return node


def parameters_used(node: Node) -> list[str]:
    found: set[str] = set()

    def walk(n: Node) -> None:
        if isinstance(n, str) and n in PARAMETERS:
            found.add(n)
        elif isinstance(n, list):
            for child in n[1:]:
                walk(child)

    walk(node)
    return [p for p in PARAMETERS if p in found]


def _tokens(text: str) -> list[tuple[str, str]]:
    tokens, pos = [], 0
    text = text.strip()
    while pos < len(text):
        match = _TOKEN.match(text, pos)
        if match is None or match.end() == pos:
            raise PlotExpressionError(f"unexpected character {text[pos]!r}")
        kind = match.lastgroup or ""
        tokens.append((kind, match.group(kind)))
        pos = match.end()
    return tokens


class _Parser:
    def __init__(self, tokens: list[tuple[str, str]], names: frozenset[str]) -> None:
        self.tokens, self.pos, self.nodes, self.depth = tokens, 0, 0, 0
        self.names = names

    def parse(self) -> Node:
        node = self.expr()
        if self.pos != len(self.tokens):
            raise PlotExpressionError(f"unexpected {self.tokens[self.pos][1]!r}")
        return node

    def peek(self) -> str | None:
        return self.tokens[self.pos][1] if self.pos < len(self.tokens) else None

    def take(self, expected: str | None = None) -> tuple[str, str]:
        if self.pos >= len(self.tokens):
            raise PlotExpressionError("expression ends too early")
        token = self.tokens[self.pos]
        if expected is not None and token[1] != expected:
            raise PlotExpressionError(f"expected {expected!r}, found {token[1]!r}")
        self.pos += 1
        return token

    def node(self, value: Node) -> Node:
        self.nodes += 1
        if self.nodes > MAX_NODES:
            raise PlotExpressionError("expression is too long")
        return value

    def expr(self) -> Node:
        node = self.term()
        while self.peek() in ("+", "-"):
            node = self.node([self.take()[1], node, self.term()])
        return node

    def term(self) -> Node:
        node = self.unary()
        while self.peek() in ("*", "/"):
            node = self.node([self.take()[1], node, self.unary()])
        return node

    def unary(self) -> Node:
        if self.peek() == "-":
            self.take()
            operand = self.unary()
            if isinstance(operand, list) and operand[0] == "^" and isinstance(operand[1], float):
                # -1^x means -(1^x) here; models usually mean (-1)^x.
                raise PlotExpressionError("ambiguous -n^x: write (-n)^x or -(n^x)")
            return self.node(["neg", operand])
        return self.power()

    def power(self) -> Node:
        base = self.atom()
        if self.peek() == "^":
            self.take()
            return self.node(["^", base, self.unary()])
        return base

    def atom(self) -> Node:
        kind, value = self.take()
        if kind == "num":
            number = float(value)
            if not math.isfinite(number):
                raise PlotExpressionError("number out of range")
            return self.node(number)
        if value == "(":
            return self.nested(lambda: self.expr(), close=True)
        if kind != "name":
            raise PlotExpressionError(f"unexpected {value!r}")
        name = ALIASES.get(value, value)
        if name in FUNCTIONS:
            self.take("(")
            return self.nested(lambda: self.call(name), close=False)
        if name not in self.names:
            raise PlotExpressionError(f"unknown name {value!r}")
        return self.node(name)

    def call(self, name: str) -> Node:
        args = [self.expr()]
        while self.peek() == ",":
            self.take()
            args.append(self.expr())
        self.take(")")
        if len(args) != FUNCTIONS[name]:
            raise PlotExpressionError(f"{name} takes {FUNCTIONS[name]} argument(s)")
        return self.node([name, *args])

    def nested(self, parse, *, close: bool) -> Node:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise PlotExpressionError("expression is nested too deeply")
        node = parse()
        if close:
            self.take(")")
        self.depth -= 1
        return node


def names_used(node: Node) -> set[str]:
    if isinstance(node, str):
        return {node}
    if isinstance(node, list):
        return set().union(*(names_used(child) for child in node[1:]))
    return set()
