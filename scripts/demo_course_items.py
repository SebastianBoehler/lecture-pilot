"""Invented practice items for the demo course (exercise sheets, generated items, sealed exam).

`sheet` is 1-3 for an exercise sheet, 4 for the (sealed) past exam and 0 for a generated
item anchored to its concept's lecture page. Criteria are (text, facet, check).
"""

from __future__ import annotations

R, W = "result", "reasoning"


def mcq(
    iid, concept, sheet, stem, choices, key, criterion, facet="discriminate", **extra
):
    labels = "ABCD"
    return dict(id=iid, form="mcq", concepts=[concept], sheet=sheet, stem=stem,
                choices=[(labels[n], text) for n, text in enumerate(choices)], key=key,
                criteria=[(criterion, facet, R)], est=2, **extra)  # fmt: skip


def num(iid, concept, sheet, stem, answer, criterion, tolerance=None, **extra):
    return dict(id=iid, form="numeric", concepts=[concept], sheet=sheet, stem=stem,
                numeric=answer, tolerance=tolerance, criteria=[(criterion, "apply", R)],
                est=4, **extra)  # fmt: skip


def text(iid, form, concept, sheet, stem, reference, criteria, est=8, **extra):
    return dict(id=iid, form=form, concepts=[concept], sheet=sheet, stem=stem,
                reference=reference, criteria=[(t, f, W) for t, f in criteria], est=est,
                **extra)  # fmt: skip


ITEMS = [
    # Sheet 1: signals and system properties
    text("s1-even-odd", "free_response", "c-signals", 1,
         r"Decompose \(x(t) = e^{-t}u(t)\) into its even part \(x_e(t)\) and odd part \(x_o(t)\).",
         r"\(x_e(t) = \tfrac12 e^{-|t|}\) and \(x_o(t) = \tfrac12\,\mathrm{sgn}(t)\,e^{-|t|}\), "
         r"from \(x_e = \tfrac12[x(t)+x(-t)]\) and \(x_o = \tfrac12[x(t)-x(-t)]\).",
         [(r"Uses \(x_e = \tfrac12[x(t)+x(-t)]\) and gets \(\tfrac12 e^{-|t|}\)", "apply"),
          (r"Gets the odd part \(\tfrac12\,\mathrm{sgn}(t)\,e^{-|t|}\)", "apply")]),
    num("s1-period", "c-signals", 1,
        r"What is the fundamental period, in seconds, of \(x(t) = \cos(4\pi t) + \sin(6\pi t)\)?",
        1.0, r"States \(T_0 = 1\) s as the least common multiple of \(\tfrac12\) s and \(\tfrac13\) s",
        reference=r"The periods are \(\tfrac12\) s and \(\tfrac13\) s; their least common multiple is 1 s."),
    mcq("s1-impulse-sift", "c-signals", 1,
        r"Evaluate \(\int_{-\infty}^{\infty} (t^2 + 1)\,\delta(t - 2)\,dt\).",
        ["1", "5", "4", "0"], "B", r"Applies the sifting property: \(2^2 + 1 = 5\)", "apply",
        explanations={"C": r"Do not forget the constant term: evaluate \(t^2 + 1\) at \(t = 2\)."}),
    mcq("p-lti-check", "c-props", 1, r"The system \(y(t) = t\,x(t)\) is",
        ["linear and time-invariant", "linear and time-varying",
         "nonlinear and time-invariant", "nonlinear and time-varying"], "B",
        "Identifies the system as linear but time-varying"),
    text("p-bibo", "explain", "c-props", 1,
         r"Is the accumulator \(y[n] = \sum_{k=-\infty}^{n} x[k]\) BIBO stable? Justify your answer.",
         r"No. The bounded input \(x[n] = u[n]\) gives \(y[n] = (n+1)u[n]\), which grows without "
         r"bound; equivalently \(h[n] = u[n]\) is not absolutely summable.",
         [("States that the system is not BIBO stable", "explain"),
          ("Gives a bounded input with an unbounded output (or a non-summable h[n])", "apply")],
         est=5),
    # Sheet 2: LTI systems, convolution, difference equations
    text("h-from-de", "derivation", "c-impulse", 2,
         r"Find the impulse response \(h(t)\) of the causal system \(y'(t) + 3y(t) = x(t)\).",
         r"For t > 0 the impulse response solves \(h' + 3h = 0\), so \(h = A e^{-3t}\); the "
         r"impulse sets \(h(0^+) = 1\), hence \(h(t) = e^{-3t}u(t)\).",
         [("Solves the homogeneous equation with the form \\(Ae^{-3t}\\)", "apply"),
          ("Uses the impulse to fix the initial value \\(h(0^+) = 1\\)", "explain"),
          ("States \\(h(t) = e^{-3t}u(t)\\) including the step", "apply")], est=10),
    num("h-step-final", "c-impulse", 2,
        r"An LTI system has \(h(t) = 2e^{-2t}u(t)\). What is the final value "
        r"\(\lim_{t\to\infty} s(t)\) of its step response?",
        1.0, r"Computes \(\int_0^\infty 2e^{-2t}\,dt = 1\)",
        reference=r"The step response is the running integral of h, so its limit is \(\int_0^\infty h\,dt = 1\)."),
    text("conv-rect", "free_response", "c-convolution", 2,
         r"Compute \(y(t) = x(t) * h(t)\) for \(x(t) = u(t) - u(t-1)\) and \(h(t) = e^{-t}u(t)\). "
         r"Give \(y(t)\) piecewise.",
         r"\(y(t) = 0\) for \(t < 0\), \(1 - e^{-t}\) for \(0 \le t < 1\) and \((e - 1)e^{-t}\) "
         r"for \(t \ge 1\).",
         [(r"Sets up \(\int x(\tau)h(t-\tau)\,d\tau\) with limits that follow the overlap", "apply"),
          (r"Gets \(1 - e^{-t}\) on \(0 \le t < 1\)", "apply"),
          (r"Gets \((e-1)e^{-t}\) for \(t \ge 1\)", "apply")], est=12, points=6.0),
    num("conv-discrete", "c-convolution", 2,
        r"Let \(x[n] = \{1, 2, 1\}\) for \(n = 0, 1, 2\) and \(h[n] = \{1, -1\}\) for "
        r"\(n = 0, 1\). Compute \(y[2]\) of \(y = x * h\).",
        -1.0, r"Computes \(y[2] = x[2]h[0] + x[1]h[1] = -1\)",
        reference=r"\(y[2] = 1\cdot 1 + 2\cdot(-1) = -1\)."),
    mcq("conv-length", "c-convolution", 2,
        r"\(x[n]\) has 5 non-zero samples and \(h[n]\) has 3. How long is \(x * h\)?",
        ["5", "7", "8", "15"], "B", r"Uses \(L_1 + L_2 - 1 = 7\)", "apply",
        explanations={"C": r"The length is \(L_1 + L_2 - 1\), not \(L_1 + L_2\)."}),
    dict(id="conv-steps", form="ordering", concepts=["c-convolution"], sheet=2, est=3,
         stem=r"Put the steps of graphical convolution \(y(t) = \int x(\tau)h(t-\tau)\,d\tau\) "
              r"in order.",
         subparts=[("c", r"Multiply \(x(\tau)\,h(t-\tau)\)"), ("a", r"Flip \(h(\tau)\) to \(h(-\tau)\)"),
                   ("d", r"Integrate over \(\tau\)"), ("b", r"Shift by t to get \(h(t-\tau)\)")],
         order=["a", "b", "c", "d"], criteria=[("Orders flip, shift, multiply, integrate", "apply", R)]),
    text("de-difference", "derivation", "c-diffeq", 2,
         r"Find the causal impulse response of \(y[n] - 0.5\,y[n-1] = x[n]\).",
         r"With \(x = \delta\): \(h[0] = 1\) and \(h[n] = 0.5\,h[n-1]\), so \(h[n] = 0.5^n u[n]\).",
         [("Starts the recursion with \\(h[0] = 1\\)", "apply"),
          ("States \\(h[n] = 0.5^n u[n]\\)", "apply")], est=8),
    # Sheet 3: Fourier analysis and sampling
    text("fs-square", "derivation", "c-fourier-series", 3,
         r"A square wave with period T equals 1 for \(|t| < T/4\) and 0 elsewhere in the period. "
         r"Compute its Fourier series coefficients \(c_k\).",
         r"\(c_0 = \tfrac12\) and \(c_k = \frac{\sin(k\pi/2)}{k\pi}\) for \(k \ne 0\).",
         [(r"Integrates \(\tfrac1T\int_{-T/4}^{T/4} e^{-jk\omega_0 t}\,dt\)", "apply"),
          (r"Gets \(c_k = \sin(k\pi/2)/(k\pi)\) and \(c_0 = \tfrac12\)", "apply")], est=12),
    num("fs-dc", "c-fourier-series", 3,
        r"A periodic signal with period \(T = 2\) equals 4 on \(0 \le t < 0.5\) and 0 on "
        r"\(0.5 \le t < 2\). What is its DC coefficient \(c_0\)?",
        1.0, r"Computes the mean \(c_0 = \tfrac12 \cdot 4 \cdot 0.5 = 1\)",
        reference=r"\(c_0 = \tfrac1T\int_T x\,dt = \tfrac12 \cdot 2 = 1\)."),
    mcq("fs-parseval", "c-fourier-series", 3,
        r"What is the average power of \(x(t) = 2\cos(\omega_0 t)\)?",
        ["1", "2", "4", r"\(\sqrt2\)"], "B", r"Uses Parseval: \(|c_1|^2 + |c_{-1}|^2 = 2\)", "apply"),
    text("ft-exp", "free_response", "c-fourier-transform", 3,
         r"Compute the Fourier transform of \(x(t) = e^{-a|t|}\) with \(a > 0\).",
         r"Split at 0: \(\int_{-\infty}^0 e^{(a-j\omega)t}dt + \int_0^\infty e^{-(a+j\omega)t}dt "
         r"= \frac{1}{a-j\omega} + \frac{1}{a+j\omega} = \frac{2a}{a^2+\omega^2}\).",
         [("Splits the integral at t = 0 into two exponential integrals", "apply"),
          (r"Gets \(X(j\omega) = \frac{2a}{a^2 + \omega^2}\)", "apply")], est=10),
    mcq("ft-shift", "c-fourier-transform", 3,
        r"If \(x(t) \leftrightarrow X(j\omega)\), which transform belongs to \(x(t - t_0)\)?",
        [r"\(X(j\omega)\,e^{-j\omega t_0}\)", r"\(X(j\omega)\,e^{j\omega t_0}\)",
         r"\(X(j(\omega - t_0))\)", r"\(X(j\omega)/t_0\)"], "A", "Applies the time-shift property"),
    num("fr-rc", "c-freq-response", 3,
        r"An RC low-pass has \(H(j\omega) = \frac{1}{1 + j\omega RC}\) with \(RC = 1\) ms. "
        r"What is its cutoff frequency \(f_c\) in Hz (nearest integer)?",
        159.0, r"Computes \(f_c = \frac{1}{2\pi RC} \approx 159\) Hz", tolerance=1.0,
        reference=r"\(\omega_c = 1/RC = 1000\) rad/s, so \(f_c = 1000/(2\pi) \approx 159\) Hz."),
    num("samp-nyquist", "c-sampling", 3,
        r"What is the Nyquist rate, in Hz, of \(x(t) = \cos(200\pi t) + \sin(500\pi t)\)?",
        500.0, r"Finds \(f_{max} = 250\) Hz and doubles it",
        reference=r"The components are at 100 Hz and 250 Hz, so the Nyquist rate is 500 Hz."),
    mcq("samp-alias", "c-sampling", 3,
        "A 7 kHz sinusoid is sampled at 10 kHz and reconstructed with an ideal low-pass. "
        "Which frequency comes out?",
        ["7 kHz", "3 kHz", "17 kHz", "10 kHz"], "B", r"Finds the alias \(|7 - 10| = 3\) kHz", "apply"),
    # Generated items (deterministic checks; anchored to the concept's lecture page)
    mcq("g-power-signal", "c-signals", 0,
        "Which signal is a power signal (finite, non-zero average power)?",
        [r"\(e^{-2t}u(t)\)", r"\(\cos(\omega_0 t)\)", r"\(t\,u(t)\)", r"\(u(t) - u(t-1)\)"], "B",
        "Recognises the sinusoid as the power signal"),
    num("g-discrete-period", "c-signals", 0,
        r"What is the fundamental period N of \(x[n] = \cos\!\left(\tfrac{3\pi}{8} n\right)\)?",
        16.0, r"Finds the smallest N with \(\tfrac{3\pi}{8}N = 2\pi m\): N = 16",
        reference=r"\(\tfrac{3\pi}{8} N = 2\pi m\) gives \(N = 16m/3\); the smallest integer is 16."),
    mcq("g-causal", "c-props", 0, "Which system is causal?",
        [r"\(y(t) = x(t + 1)\)", r"\(y[n] = x[-n]\)", r"\(y(t) = \int_{-\infty}^{t} x(\tau)\,d\tau\)",
         r"\(y[n] = x[2n]\)"], "C", "Identifies the running integral as the causal system"),
    text("g-linearity", "recall", "c-props", 0,
         r"State the two conditions that make a system \(T\{\cdot\}\) linear.",
         r"Additivity \(T\{x_1 + x_2\} = T\{x_1\} + T\{x_2\}\) and homogeneity "
         r"\(T\{a x\} = a\,T\{x\}\).",
         [("States additivity", "recall"), ("States homogeneity (scaling)", "recall")], est=3),
    mcq("g-first-difference", "c-impulse", 0,
        r"An LTI system has \(h[n] = \delta[n] - \delta[n-1]\). What does it compute?",
        ["a running sum", "the first difference", "a moving average", "a delay by one sample"],
        "B", "Identifies the first difference", "apply"),
    mcq("g-commutative", "c-convolution", 0,
        "Which property lets you choose which of the two signals to flip in a convolution?",
        ["associativity", "commutativity", "distributivity", "causality"], "B",
        "Names commutativity"),
    mcq("g-char-roots", "c-diffeq", 0,
        r"What are the characteristic roots of \(y'' + 3y' + 2y = x\)?",
        [r"\(-1, -2\)", r"\(1, 2\)", r"\(-1, 2\)", r"\(-3, -2\)"], "A",
        r"Factors \(s^2 + 3s + 2 = (s+1)(s+2)\)", "apply"),
    mcq("g-even-coefficients", "c-fourier-series", 0,
        "A real and even periodic signal has Fourier coefficients that are",
        ["real and even", "imaginary and odd", "real and odd", "complex in general"], "A",
        "Links real, even signals to real, even coefficients"),
    num("g-rect-zero", "c-fourier-transform", 0,
        r"At which lowest positive frequency, in Hz, is the spectrum of the pulse "
        r"\(\mathrm{rect}(t/T)\) with \(T = 0.5\) s zero?",
        2.0, r"Uses the first zero at \(f = 1/T = 2\) Hz",
        reference=r"\(\mathrm{rect}(t/T) \leftrightarrow T\,\mathrm{sinc}(fT)\) has zeros at \(f = k/T\)."),
    text("g-duality", "explain", "c-fourier-transform", 0,
         "Explain with duality why an ideal low-pass filter cannot be causal.",
         "Its rectangular frequency response transforms to a sinc impulse response, which is "
         "non-zero for t < 0, so the filter responds before the impulse arrives.",
         [("Names the sinc impulse response of a rectangular spectrum", "explain"),
          ("Concludes non-causality from the non-zero response for t < 0", "explain")], est=5),
    mcq("g-cutoff-gain", "c-freq-response", 0,
        r"What is \(|H(j\omega)|\) of the RC low-pass at \(\omega = 1/RC\)?",
        ["1", r"\(\tfrac12\)", r"\(1/\sqrt2\)", "0"], "C", r"Evaluates \(1/|1 + j| = 1/\sqrt2\)",
        "apply"),
    mcq("g-roc", "c-laplace", 0,
        r"What is the ROC of the Laplace transform of \(x(t) = e^{-2t}u(t) + e^{3t}u(-t)\)?",
        [r"\(\mathrm{Re}\{s\} > -2\)", r"\(-2 < \mathrm{Re}\{s\} < 3\)", r"\(\mathrm{Re}\{s\} < 3\)",
         r"\(\mathrm{Re}\{s\} > 3\)"], "B", "Intersects the two half-planes", "apply"),
    text("g-pole-stability", "explain", "c-laplace", 0,
         r"A causal LTI system has poles at \(s = -1\) and \(s = 2 \pm j\). Is it stable? Justify.",
         "No: a causal system is stable only if every pole lies in the open left half-plane, "
         r"and \(2 \pm j\) lie in the right half-plane.",
         [("States that the system is unstable", "explain"),
          ("Justifies it with the right-half-plane poles", "explain")], est=4),
    num("g-z-at-one", "c-z", 0,
        r"For \(x[n] = 0.5^n u[n]\), evaluate \(X(z)\) at \(z = 1\).",
        2.0, r"Evaluates \(1/(1 - 0.5) = 2\)",
        reference=r"\(X(z) = 1/(1 - 0.5z^{-1})\) for \(|z| > 0.5\), so \(X(1) = 2\)."),
    mcq("g-causal-roc", "c-z", 0, "Where does the z-transform of a causal sequence converge?",
        ["inside a circle", "outside the outermost pole", "in an annulus", "nowhere"], "B",
        "Places the ROC outside the outermost pole"),
    # Past exam 2025 (sealed until the sealed mock)
    text("ex25-step-conv", "free_response", "c-convolution", 4,
         r"Compute \(y(t) = u(t) * e^{-2t}u(t)\).",
         r"\(y(t) = \int_0^t e^{-2\tau}d\tau = \tfrac12(1 - e^{-2t})\,u(t)\).",
         [("Sets up the integral from 0 to t", "apply"),
          (r"Gets \(\tfrac12(1 - e^{-2t})u(t)\)", "apply")], points=10.0),
    num("ex25-nyquist", "c-sampling", 4,
        r"What is the Nyquist rate, in Hz, of \(3\cos(100\pi t) + \cos(300\pi t)\)?",
        300.0, "Finds 150 Hz as the highest frequency and doubles it", points=6.0),
    mcq("ex25-stable", "c-impulse", 4, "Which impulse response belongs to a BIBO-stable system?",
        [r"\(e^{-t}u(t)\)", r"\(u(t)\)", r"\(e^{t}u(t)\)", r"\(t\,u(t)\)"], "A",
        "Chooses the absolutely integrable impulse response", "apply", points=4.0),
    text("ex25-ft-magnitude", "free_response", "c-fourier-transform", 4,
         r"Find \(X(j\omega)\) for \(x(t) = e^{-3t}u(t)\) and its magnitude at \(\omega = 3\).",
         r"\(X(j\omega) = \frac{1}{3 + j\omega}\), so \(|X(j3)| = \frac{1}{3\sqrt2}\).",
         [(r"Gets \(X(j\omega) = 1/(3 + j\omega)\)", "apply"),
          (r"Evaluates \(|X(j3)| = 1/(3\sqrt2)\)", "apply")], points=10.0),
]  # fmt: skip
