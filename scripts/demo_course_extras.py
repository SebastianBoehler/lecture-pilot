"""Invented learner history, hand-written lessons and topic posters for the demo course."""

from __future__ import annotations

# (days ago, local hour, item id, answer, confidence 1-4, extras). Extras: `help` (a cue
# opened before the commit), `grade` (quotes locating each met criterion of a rubric grade),
# `correct` (the learner's correction of a wrong result and the feedback it got).
HISTORY = [
    (6, 18.0, "s1-impulse-sift", {"choice": "B"}, 3, {}),
    (5, 19.0, "fs-parseval", {"choice": "B"}, 3, {}),
    (4, 18.5, "s1-period", {"numeric": "1"}, 4, {}),
    (3, 17.5, "g-first-difference", {"choice": "B"}, 2,
     {"help": "Feed in a unit impulse and write down the first three output samples."}),
    (3, 18.0, "ft-shift", {"choice": "A"}, 3, {}),
    (3, 18.5, "ft-exp",
     {"markdown": "Split the integral at t = 0. For t < 0 the integrand is "
                  "$e^{(a-j\\omega)t}$, which gives $\\frac{1}{a-j\\omega}$; for t > 0 we get "
                  "$\\frac{1}{a+j\\omega}$. Adding both: $X(j\\omega) = \\frac{2a}{a^2+\\omega^2}$."},
     3, {"grade": ["Split the integral at t = 0", "X(j\\omega) = \\frac{2a}{a^2+\\omega^2}"]}),
    (2, 18.0, "g-discrete-period", {"numeric": "16"}, 4, {}),
    (2, 18.5, "conv-length", {"choice": "C"}, 3,
     {"correct": ("B", "Two lengths overlap in one sample: $5 + 3 - 1 = 7$.",
                  "Right: the full convolution has $L_1 + L_2 - 1 = 7$ samples.")}),
    (1, 18.0, "p-lti-check", {"choice": "B"}, 3, {}),
    (1, 18.5, "fs-dc", {"numeric": "0.25"}, 2,
     {"correct": (None, "I forgot to multiply by the height 4: $c_0 = \\tfrac12 \\cdot 4 \\cdot 0.5 = 1$.",
                  "Right: $c_0$ is the mean over one period, including the height of the pulse.")}),
]  # fmt: skip

def _curve(x_label: str, y_label: str, expression: str, parameter: tuple[str, str]) -> dict:
    """An explainer with one curve and one slider over [-5, 5]."""
    name, label = parameter
    return {
        "x_label": x_label, "y_label": y_label, "x_min": -5.0, "x_max": 5.0,
        "y_min": 0.0, "y_max": 1.1,
        "parameters": [{"name": name, "label": label, "min": 0.2, "max": 3.0, "step": 0.1,
                        "value": 1.0}],
        "layers": [{"kind": "curve", "label": y_label, "expression": expression,
                    "lower": None, "upper": None, "count": None, "batch": None}],
        "readouts": [],
    }  # fmt: skip


# Lessons: sections (heading, markdown) and components. A component with `form` embeds the
# first listed check of that form the app offers for the topic (left out when none is).
LESSONS = {
    "c-signals": {
        "sections": [
            ("Building blocks",
             "Most signals in this course are built from a few elementary ones: the unit step "
             "$u(t)$, the impulse $\\delta(t)$, exponentials $e^{st}$ and sinusoids. The impulse "
             "picks out a single value: $\\int x(t)\\,\\delta(t - t_0)\\,dt = x(t_0)$."),
            ("Even, odd and periodic",
             "Every signal is the sum of an even part $\\tfrac12[x(t) + x(-t)]$ and an odd part "
             "$\\tfrac12[x(t) - x(-t)]$. A sum of periodic signals is periodic only when the "
             "ratio of their periods is rational; its period is then the least common multiple."),
        ],
        "components": [
            {"type": "explainer", "after_section": 1, "title": "A two-sided exponential",
             "prompt": "Change the decay rate a. Does the curve stay even?",
             "reveal": "Yes: it mirrors at t = 0 for every a, and a larger a shortens it.",
             "explainer": _curve("t", "x(t)", "exp(-a*abs(x))", ("a", "a (decay rate)"))},
            {"type": "predict_reveal", "after_section": 1,
             "prompt": "Is $\\cos(t) + \\cos(\\pi t)$ periodic?",
             "reveal": "No. The periods $2\\pi$ and $2$ have an irrational ratio, so no common "
                       "period exists."},
        ],
    },
    "c-convolution": {
        "sections": [
            ("What convolution computes",
             "An LTI system is fully described by its impulse response $h(t)$. Any input is a "
             "sum of shifted, scaled impulses, so the output is the same sum of shifted, scaled "
             "copies of $h$:\n\n$$y(t) = \\int_{-\\infty}^{\\infty} x(\\tau)\\,h(t-\\tau)\\,d\\tau.$$"),
            ("Evaluating it graphically",
             "Flip $h(\\tau)$, shift it by $t$, multiply with $x(\\tau)$ and integrate. Sweep "
             "$t$ from left to right and split the result wherever the overlap changes shape."),
            ("Common mistakes",
             "Forgetting that the limits follow the overlap, and miscounting the length of a "
             "discrete convolution: two sequences of lengths $L_1$ and $L_2$ give $L_1 + L_2 - 1$ "
             "samples, not $L_1 + L_2$."),
        ],
        "components": [
            {"type": "step_trace", "after_section": 1, "title": "Graphical convolution",
             "steps": [("Flip", "Mirror $h(\\tau)$ to get $h(-\\tau)$."),
                       ("Shift", "Move it by $t$ to get $h(t-\\tau)$."),
                       ("Multiply", "Form the product $x(\\tau)\\,h(t-\\tau)$."),
                       ("Integrate", "The area of the product is $y(t)$.")]},
            {"type": "predict_reveal", "after_section": 2,
             "prompt": "Convolve two rectangular pulses of equal width. What shape comes out?",
             "reveal": "A triangle: the overlap grows linearly, peaks when the pulses align and "
                       "shrinks linearly again."},
        ],
    },
    "c-fourier-transform": {
        "sections": [
            ("From series to transform",
             "Let the period of a periodic signal grow without bound: the lines of its "
             "spectrum move closer and merge into a continuous spectrum\n\n"
             "$$X(j\\omega) = \\int_{-\\infty}^{\\infty} x(t)\\,e^{-j\\omega t}\\,dt.$$"),
            ("Properties you use every time",
             "A time shift only adds a linear phase. Convolution in time becomes multiplication "
             "in frequency, which is why filters are designed in the frequency domain. Short "
             "pulses have wide spectra: a pulse of width $T$ has spectral zeros every $1/T$."),
        ],
        "components": [
            {"type": "explainer", "after_section": 1, "title": "Short pulse, wide spectrum",
             "prompt": "The spectrum of a Gaussian pulse is again a Gaussian. Increase a, the "
                       "inverse pulse width: what happens to the spectrum?",
             "reveal": "It widens: a shorter pulse needs more frequencies.",
             "explainer": _curve("ω", "|X(jω)|", "exp(-x^2 / a^2)", ("a", "a (1 / width)"))},
            {"type": "mcq_check", "after_section": 1, "form": "mcq"},
        ],
    },
    "c-sampling": {
        "sections": [
            ("Why sampling repeats the spectrum",
             "Multiplying by an impulse train in time convolves the spectrum with an impulse "
             "train in frequency: copies of $X(f)$ appear every $f_s$."),
            ("Nyquist and aliasing",
             "If $f_s > 2 f_{max}$ the copies do not overlap and an ideal low-pass recovers the "
             "signal. Otherwise a component at $f$ shows up at the alias closest to zero. An "
             "anti-aliasing filter must act before the sampler."),
        ],
        "components": [
            {"type": "predict_reveal", "after_section": 1,
             "prompt": "A wheel turns slightly less than once per film frame. What do you see?",
             "reveal": "It seems to turn slowly backwards: the camera samples too slowly and "
                       "the true rotation aliases to a small negative one."},
        ],
    },
    "c-props": {
        "sections": [
            ("Four properties",
             "Linearity (superposition), time invariance (shifts commute with the system), "
             "causality (no dependence on future inputs) and BIBO stability (bounded in, "
             "bounded out)."),
            ("Proving and disproving",
             "A proof must hold for every input; a single counterexample disproves a property. "
             "Coefficients that depend on $t$ break time invariance, while a running sum keeps "
             "linearity but loses stability."),
        ],
        "components": [
            {"type": "predict_reveal", "after_section": 1,
             "prompt": "Is $y(t) = x(t) + 1$ linear?",
             "reveal": "No. The zero input must give zero output for a linear system, but here "
                       "it gives 1. The system is affine, not linear."},
        ],
    },
}  # fmt: skip

_PLOT = {"points": [], "bars": [], "nodes": [], "edges": [], "events": []}


def _poster(kind: str, caption: str, **fields) -> dict:
    blank = dict(expression=None, x_min=None, x_max=None, x_label=None, y_label=None,
                 cumulative=None, layout=None, tex=None, **_PLOT)  # fmt: skip
    return {**blank, "type": kind, "caption": caption, **fields}


def _flow(labels: list[str], layout: str = "line") -> dict:
    nodes = [{"id": f"n{n}", "label": label} for n, label in enumerate(labels)]
    if layout == "tree":
        edges = [
            {"from_node": "n0", "to_node": f"n{n}", "label": None}
            for n in range(1, len(labels))
        ]
    else:
        edges = [{"from_node": f"n{n}", "to_node": f"n{n + 1}", "label": None}
                 for n in range(len(labels) - 1)]  # fmt: skip
    return {"nodes": nodes, "edges": edges, "layout": layout}


POSTERS = {
    "c-signals": _poster("function_plot", "A two-sided decaying exponential: an even energy signal.",
                         expression="exp(-abs(x))", x_min=-4.0, x_max=4.0, x_label="t", y_label="x(t)"),
    "c-props": _poster("flow", "The four properties every system is tested for.",
                       **_flow(["System", "Linear", "Time-invariant", "Causal", "Stable"], "tree")),
    "c-impulse": _poster("formula", "One response to one impulse describes the whole LTI system.",
                         tex=r"h(t) = T\{\delta(t)\}"),
    "c-convolution": _poster("flow", "Graphical convolution in four moves.",
                             **_flow(["Flip h", "Shift by t", "Multiply", "Integrate"])),
    "c-diffeq": _poster("formula", "Linear constant-coefficient equations describe causal LTI systems.",
                        tex=r"\sum_k a_k\,y^{(k)}(t) = \sum_m b_m\,x^{(m)}(t)"),
    "c-fourier-series": _poster("bars", "The odd harmonics of a square wave shrink as their order grows.",
                                bars=[{"label": "first", "value": 0.64}, {"label": "third", "value": 0.21},
                                      {"label": "fifth", "value": 0.13}, {"label": "seventh", "value": 0.09}]),
    "c-fourier-transform": _poster("formula", "The spectrum weighs every frequency in a signal.",
                                   tex=r"X(j\omega) = \int_{-\infty}^{\infty} x(t)\,e^{-j\omega t}\,dt"),
    "c-freq-response": _poster("function_plot", "A first-order low-pass passes slow signals and damps fast ones.",
                               expression="1 / sqrt(1 + x^2)", x_min=0.0, x_max=6.0,
                               x_label="ω·RC", y_label="|H|"),
    "c-sampling": _poster("flow", "Filter first, then sample: aliasing cannot be undone later.",
                          **_flow(["x(t)", "Anti-alias filter", "Sampler", "x[n]"])),
    "c-laplace": _poster("formula", "The Laplace transform adds a decay factor to the Fourier integral.",
                         tex=r"X(s) = \int_{-\infty}^{\infty} x(t)\,e^{-st}\,dt"),
    "c-z": _poster("formula", "The z-transform is the discrete-time counterpart of the Laplace transform.",
                   tex=r"X(z) = \sum_{n=-\infty}^{\infty} x[n]\,z^{-n}"),
}  # fmt: skip
