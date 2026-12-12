from pathlib import Path

from lecturepilot.sources.latex_compilation_client import compile_latex_document
from lecturepilot.exams.practice_exam_latex import render_practice_exam_tex
from lecturepilot.exams.practice_exam_models import PracticeExam, public_practice_exam
from lecturepilot.exams.practice_exam_solution_latex import render_practice_exam_solution_tex


def render_practice_exam_pdf(exam: PracticeExam, output: Path, *, solutions: bool = False) -> Path:
    source = (
        render_practice_exam_solution_tex(exam)
        if solutions
        else render_practice_exam_tex(public_practice_exam(exam))
    )
    return compile_latex_document(source=source, output=output)
