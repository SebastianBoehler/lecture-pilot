"""Course abbreviations come from teaching pages and expand only what a stem uses."""

from lecturepilot.study.ingest.glossary import abbreviations, used_in

SLIDES = [
    "a) Verteilungsfunktion (VF)\n • A(t) = P(A≤t)\nb) Verteilungsdichtefunktion (VDF)",
    "Eine Discrete-Time Markov Chain (DTMC) hat Zustände. Die Verteilungsfunktion (VF) steigt.",
    "Beispiel (A) und Seite (S. 4) sind keine Abkürzungen.",
    "Continuous-Time Markov Chains (CTMCs) und Networks (NGI)",
]


def test_definitions_become_entries_with_the_matching_phrase():
    found = abbreviations(SLIDES)
    assert found == {
        "VF": "Verteilungsfunktion",
        "VDF": "Verteilungsdichtefunktion",
        "DTMC": "Discrete-Time Markov Chain",
        "CTMCs": "Continuous-Time Markov Chains",
    }


def test_only_whole_word_uses_are_expanded():
    glossary = abbreviations(SLIDES)
    assert used_in("Was ist die Vollständigkeitsrelation einer VDF?", glossary) == [
        ("VDF", "Verteilungsdichtefunktion")
    ]
    assert used_in("Wie berechnet sich die VF aus der VDF?", glossary) == [
        ("VDF", "Verteilungsdichtefunktion"),
        ("VF", "Verteilungsfunktion"),
    ]
    assert used_in("Eine VFX-Datei oder CVDF", glossary) == []


def test_conflicting_definitions_are_dropped():
    assert abbreviations(["Varianz (VA) hier", "Verteilungsart (VA) dort"]) == {}
    assert abbreviations(["Varianz (VA)", "Varianz (VA)", "Verteilungsart (VA)"]) == {
        "VA": "Varianz"
    }
