from fastapi import Depends, FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse

from lecturepilot.core.local_owner import LocalContext, request_context
from lecturepilot.core.workspace import WorkspacePolicyError
from lecturepilot.core.workspace_fs import WorkspaceFSError
from lecturepilot.courses.course_store import (
    CourseError,
    CourseInput,
    CoursePatch,
    CourseSummary,
    create_course,
    delete_course,
    list_courses,
    locked_course_state,
    update_course,
)
from lecturepilot.courses.materials import (
    Materials,
    delete_material,
    material_list,
)
from lecturepilot.courses.material_upload import UploadResponse, upload_materials
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.status_store import mark_stale
from lecturepilot.study_api.store import evict_snapshot


def register_course_routes(app: FastAPI) -> None:
    layout = app.state.layout

    @app.exception_handler(WorkspacePolicyError)
    @app.exception_handler(WorkspaceFSError)
    async def invalid_material(request: Request, exc: ValueError):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.get("/courses")
    def courses() -> list[CourseSummary | CourseError]:
        return list_courses(layout)

    @app.post("/courses", status_code=201)
    def create(data: CourseInput) -> CourseSummary:
        return create_course(layout, data)

    @app.patch("/courses/{course_id}")
    def edit(course_id: str, patch: CoursePatch) -> CourseSummary:
        return update_course(layout, course_id, patch)

    @app.delete("/courses/{course_id}", status_code=204)
    def remove(course_id: str, context: LocalContext = Depends(request_context)) -> None:
        delete_course(layout, course_id, context.user_id)
        evict_snapshot(KnowledgePaths(layout, course_id))

    @app.get("/courses/{course_id}/materials")
    def materials(course_id: str) -> Materials:
        with locked_course_state(layout, course_id):
            return material_list(layout, course_id)

    @app.post("/courses/{course_id}/materials")
    def upload(course_id: str, files: list[UploadFile]) -> UploadResponse:
        try:
            response = upload_materials(layout, course_id, files)
        except WorkspaceFSError as exc:
            raise HTTPException(400, f"{files[0].filename}: {exc}") from exc
        except OSError as exc:
            raise HTTPException(500, f"{files[0].filename}: Cannot stage upload batch.") from exc
        if any(row.status == "uploaded" and not row.unchanged for row in response.results):
            mark_stale(KnowledgePaths(layout, course_id))
        return response

    @app.delete("/courses/{course_id}/materials/{path:path}", status_code=204)
    def discard(course_id: str, path: str) -> None:
        delete_material(layout, course_id, path)
        mark_stale(KnowledgePaths(layout, course_id))
