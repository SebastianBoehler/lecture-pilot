from pathlib import Path

from lecturepilot.canvas.canvas_markdown import read_document_source
from lecturepilot.canvas.canvas_models import CanvasDocument
from lecturepilot.canvas.learner_canvas_markdown import (
    place_student_sections,
    read_student_sections,
    read_student_section_placements,
)
from lecturepilot.canvas.student_asset_refs import resolve_student_asset_refs
from lecturepilot.core.storage_layout import StorageLayout


class CanvasWorkspace:
    """Read lesson Markdown and merge the learner's private notes for tutor tools."""

    def __init__(self, workspace_root: Path):
        self.layout = StorageLayout(workspace_root)

    def read_document(self, *, course_id: str, lecture_id: str, user_id: str) -> CanvasDocument:
        base = read_document_source(self.layout.course_canvas_dir(course_id, lecture_id))
        notes = self.layout.user_canvas_dir(user_id, course_id, lecture_id)
        sections = place_student_sections(
            base.sections,
            read_student_sections(notes, course_id=course_id, lecture_id=lecture_id),
            read_student_section_placements(notes),
        )
        return resolve_student_asset_refs(
            base.model_copy(update={"sections": sections}),
            canvas_dir=notes,
            course_id=course_id,
            lecture_id=lecture_id,
            layout=self.layout,
            user_id=user_id,
        )
