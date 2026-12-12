from lecturepilot.canvas.canvas_workspace import CanvasWorkspace
from lecturepilot.canvas.canvas_markdown import write_document_source
from lecturepilot.canvas.canvas_models import CanvasBlock, CanvasDocument, CanvasSection


def canvas_workspace(root):
    workspace = CanvasWorkspace(root)
    document = CanvasDocument(
        id="probability",
        title="Probability",
        course_id="statistics",
        lecture_id="lecture-03",
        source_kind="markdown",
        source_ref="notes.md",
        workspace_path="index.md",
        sections=[
            CanvasSection(
                id="bayes",
                title="Bayes theorem",
                blocks=[
                    CanvasBlock(
                        id="prior",
                        type="paragraph",
                        text="Bayes theorem relates prior and posterior.",
                    )
                ],
            )
        ],
    )
    write_document_source(document, workspace.layout.course_canvas_dir("statistics", "lecture-03"))
    return workspace
