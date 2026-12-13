"""Invented course content for the demo workspace: course, lecture notes, concepts, areas.

Everything here is synthetic. Exercise sheets, their solutions and the past exam are built
from the items in `demo_course_items.py`, so tasks and pages always agree.
"""

from __future__ import annotations

TITLE = "Signals and Systems"
LANGUAGE = "en"
EXAM_IN_DAYS = 9
DAILY_MINUTES = 60
EXAM_NOTES = "Written exam, 120 minutes, one handwritten formula sheet allowed."

# Lecture notes and the formula sheet: (path, role, pages). Pages are plain extracted text.
NOTES: list[tuple[str, str, list[str]]] = [
    (
        "lecture-notes/01-signals-and-systems.md",
        "script",
        [
            r"""Chapter 1: Signals. A continuous-time signal \(x(t)\) is defined for every real t;
a discrete-time signal \(x[n]\) only for integers n. Elementary signals: the unit step
\(u(t)\), the unit impulse \(\delta(t)\) with the sifting property
\(\int x(t)\delta(t-t_0)\,dt = x(t_0)\), complex exponentials \(e^{st}\) and sinusoids.
Every signal splits into an even part \(x_e(t) = \tfrac12[x(t) + x(-t)]\) and an odd part
\(x_o(t) = \tfrac12[x(t) - x(-t)]\). A signal is periodic with period T if
\(x(t+T) = x(t)\) for all t; the smallest such T is the fundamental period. A sum of
periodic signals is periodic when the ratio of their periods is rational.""",
            r"""Energy and power. The energy of a signal is \(E = \int |x(t)|^2 dt\); the average
power is the limit of the energy over a window divided by its length. Energy signals have
finite energy and zero power (decaying pulses); power signals have finite, non-zero power
(sinusoids, the unit step). Discrete-time sinusoids \(\cos(\Omega_0 n)\) are periodic only
if \(\Omega_0 / 2\pi\) is rational, and the period is the smallest integer N with
\(\Omega_0 N = 2\pi m\).""",
        ],
    ),
    (
        "lecture-notes/02-system-properties.md",
        "script",
        [
            r"""Chapter 2: System properties. A system maps an input signal to an output signal,
\(y = T\{x\}\). Linearity: superposition holds, i.e. additivity
\(T\{x_1 + x_2\} = T\{x_1\} + T\{x_2\}\) and homogeneity \(T\{a x\} = a T\{x\}\).
Time invariance: a shifted input gives the equally shifted output. Causality: the output at
time t depends only on inputs up to time t. Memoryless: the output depends only on the input
at the same instant. BIBO stability: every bounded input produces a bounded output.""",
            r"""Testing properties. To show that a property fails, one counterexample suffices:
for \(y(t) = t\,x(t)\), shifting the input does not shift the output, so the system is
time-varying, although it is linear. An accumulator \(y[n] = \sum_{k \le n} x[k]\) is linear,
time-invariant and causal but not BIBO stable: the bounded input \(u[n]\) gives a growing
ramp. An LTI system is BIBO stable exactly when its impulse response is absolutely
integrable (summable).""",
        ],
    ),
    (
        "lecture-notes/03-lti-and-convolution.md",
        "script",
        [
            r"""Chapter 3: LTI systems. An LTI system is fully described by its impulse response
\(h(t) = T\{\delta(t)\}\). The output for any input is the convolution
\(y(t) = (x * h)(t) = \int x(\tau)\,h(t-\tau)\,d\tau\), and in discrete time
\(y[n] = \sum_k x[k]\,h[n-k]\). The step response is the running integral of h. Causal
systems have \(h(t) = 0\) for t < 0. Convolution is commutative, associative and
distributive, so cascades of LTI systems can be reordered.""",
            r"""Graphical convolution. Flip \(h(\tau)\) to \(h(-\tau)\), shift it by t to
\(h(t-\tau)\), multiply with \(x(\tau)\) and integrate over \(\tau\). Sweep t from left to
right and split the result into intervals where the overlap changes shape. For finite
sequences of lengths \(L_1\) and \(L_2\) the linear convolution has length
\(L_1 + L_2 - 1\). Linear constant-coefficient differential and difference equations
describe causal LTI systems; their impulse response follows from the homogeneous solution
and the initial conditions set by the impulse.""",
        ],
    ),
    (
        "lecture-notes/04-fourier-analysis.md",
        "script",
        [
            r"""Chapter 4: Fourier series. A periodic signal with fundamental frequency
\(\omega_0 = 2\pi/T\) is the sum \(x(t) = \sum_k c_k e^{jk\omega_0 t}\) with coefficients
\(c_k = \tfrac1T \int_T x(t) e^{-jk\omega_0 t} dt\). The DC coefficient \(c_0\) is the mean
value. Real signals have \(c_{-k} = c_k^*\); real and even signals have real, even
coefficients. Parseval: the average power equals \(\sum_k |c_k|^2\).""",
            r"""Fourier transform. For aperiodic signals,
\(X(j\omega) = \int x(t) e^{-j\omega t} dt\). Key properties: linearity, time shift
\(x(t-t_0) \leftrightarrow e^{-j\omega t_0} X(j\omega)\), scaling, duality, and the
convolution theorem \(x * h \leftrightarrow X(j\omega)H(j\omega)\). A rectangular pulse has
a sinc-shaped spectrum whose zeros are spaced by the inverse pulse width.""",
            r"""Frequency response and filtering. For an LTI system,
\(H(j\omega)\) is the Fourier transform of h(t): a sinusoid at \(\omega\) is scaled by
\(|H(j\omega)|\) and shifted by \(\arg H(j\omega)\). A first-order RC low-pass has
\(H(j\omega) = 1/(1 + j\omega RC)\) and its -3 dB cutoff at \(\omega_c = 1/RC\). Ideal
filters have rectangular magnitude responses and non-causal impulse responses.""",
        ],
    ),
    (
        "lecture-notes/05-sampling-laplace-z.md",
        "script",
        [
            r"""Chapter 5: Sampling. Sampling at rate \(f_s\) repeats the spectrum every
\(f_s\). A band-limited signal with highest frequency \(f_{max}\) is recovered exactly when
\(f_s > 2 f_{max}\) (Nyquist). Otherwise spectral copies overlap: a sinusoid at f appears
at the alias \(|f - k f_s|\) closest to zero. An analog anti-aliasing low-pass before the
sampler removes content above \(f_s/2\); afterwards the damage cannot be undone.""",
            r"""Laplace and z-transform. \(X(s) = \int x(t)e^{-st}dt\) converges in a region of
convergence (ROC), a vertical strip in the s-plane. Right-sided signals have ROCs to the
right of the rightmost pole; a causal LTI system is stable when all poles lie in the left
half-plane. The z-transform \(X(z) = \sum_n x[n] z^{-n}\) plays the same role in discrete
time: causal sequences converge outside the outermost pole, and stability needs the unit
circle inside the ROC. Example: \(a^n u[n] \leftrightarrow 1/(1 - a z^{-1})\), \(|z| > |a|\).""",
        ],
    ),
    (
        "formula-sheet.md",
        "formula_sheet",
        [
            r"""Formula sheet. Convolution \(y = x * h\). Fourier series
\(c_k = \tfrac1T\int_T x e^{-jk\omega_0 t}dt\). Fourier transform
\(X(j\omega) = \int x e^{-j\omega t}dt\); shift \(e^{-j\omega t_0}\); convolution theorem.
Laplace \(X(s) = \int x e^{-st} dt\). z-transform \(X(z) = \sum x[n] z^{-n}\).
Nyquist \(f_s > 2 f_{max}\). RC low-pass \(\omega_c = 1/RC\)."""
        ],
    ),
]

# Exercise sheets and the past exam: (path, role, title). Their pages list their items.
SHEETS: list[tuple[str, str, str]] = [
    (
        "exercises/sheet-01.md",
        "exercise_sheet",
        "Exercise sheet 1: signals and system properties",
    ),
    (
        "exercises/sheet-02.md",
        "exercise_sheet",
        "Exercise sheet 2: LTI systems and convolution",
    ),
    (
        "exercises/sheet-03.md",
        "exercise_sheet",
        "Exercise sheet 3: Fourier analysis and sampling",
    ),
    ("past-exams/exam-2025.md", "past_exam", "Final exam, winter term 2025"),
]
SOLUTION_ROLE = {"exercise_sheet": "solution", "past_exam": "past_exam_solution"}

N1 = "lecture-notes/01-signals-and-systems.md"
N2 = "lecture-notes/02-system-properties.md"
N3 = "lecture-notes/03-lti-and-convolution.md"
N4 = "lecture-notes/04-fourier-analysis.md"
N5 = "lecture-notes/05-sampling-laplace-z.md"

# (id, title, summary, kind, anchors [(path, page)], prerequisites, confusable, weight, basis)
CONCEPTS = [
    ("c-signals", "Signals and their classification",
     "Elementary signals, even/odd parts, periodicity, energy and power.",
     "concept", [(N1, 1), (N1, 2)], [], [], 0.08, "exercise_frequency"),
    ("c-props", "System properties",
     "Linearity, time invariance, causality, memory and BIBO stability.",
     "concept", [(N2, 1), (N2, 2)], ["c-signals"], [], 0.10, "exercise_frequency"),
    ("c-impulse", "Impulse response of LTI systems",
     "An LTI system is characterised by h(t); step response and stability follow from it.",
     "concept", [(N3, 1)], ["c-props"], [], 0.09, "exercise_frequency"),
    ("c-convolution", "Convolution",
     "Continuous and discrete convolution, graphical evaluation, length of the result.",
     "procedure", [(N3, 1), (N3, 2)], ["c-impulse"], [], 0.14, "exercise_frequency"),
    ("c-diffeq", "Differential and difference equations",
     "Impulse responses of systems described by linear constant-coefficient equations.",
     "procedure", [(N3, 2)], ["c-impulse"], [], 0.07, "source_emphasis"),
    ("c-fourier-series", "Fourier series",
     "Coefficients of periodic signals, symmetry and Parseval's relation.",
     "procedure", [(N4, 1)], ["c-signals"], [], 0.10, "exercise_frequency"),
    ("c-fourier-transform", "Fourier transform",
     "Spectra of aperiodic signals and the core transform properties.",
     "procedure", [(N4, 2)], ["c-fourier-series"], ["c-laplace"], 0.13, "exercise_frequency"),
    ("c-freq-response", "Frequency response and filters",
     "H(jw) as gain and phase per frequency; first-order and ideal filters.",
     "concept", [(N4, 3)], ["c-fourier-transform", "c-convolution"], [], 0.09,
     "exercise_frequency"),
    ("c-sampling", "Sampling and aliasing",
     "Nyquist rate, spectral replicas, aliases and anti-aliasing filters.",
     "concept", [(N5, 1)], ["c-fourier-transform"], [], 0.08, "exercise_frequency"),
    ("c-laplace", "Laplace transform and ROC",
     "Laplace transform, region of convergence, poles and stability.",
     "procedure", [(N5, 2)], ["c-impulse"], [], 0.07, "source_emphasis"),
    ("c-z", "z-transform",
     "z-transform of sequences, ROC of causal sequences and discrete-time stability.",
     "procedure", [(N5, 2)], ["c-laplace", "c-sampling"], [], 0.05, "source_emphasis"),
]  # fmt: skip

AREAS = [
    ("Signals and system properties", ["c-signals", "c-props"]),
    ("LTI systems and convolution", ["c-impulse", "c-convolution", "c-diffeq"]),
    (
        "Fourier analysis",
        ["c-fourier-series", "c-fourier-transform", "c-freq-response"],
    ),
    ("Sampling and transforms", ["c-sampling", "c-laplace", "c-z"]),
]
