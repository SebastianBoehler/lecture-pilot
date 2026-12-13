from __future__ import annotations

import re

from fastapi import Depends, FastAPI, HTTPException, Query, Response

from lecturepilot.courses.course_store import locked_course_state
from lecturepilot.core.local_owner import LocalContext, request_context
from lecturepilot.learner.learner_profile import (
    LearnerProfileResponse,
    LearnerProfileUpdate,
    read_learner_profile,
)


_PREFERENCE_KEY = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")


def register_learner_profile_routes(app: FastAPI) -> None:
    @app.get("/me/learning-profile", response_model=LearnerProfileResponse)
    def get_learning_profile(
        context: LocalContext = Depends(request_context),
    ) -> LearnerProfileResponse:
        return read_learner_profile(
            app.state.user_memory_store,
            context.user_id,
        )

    @app.post("/me/learning-profile", response_model=LearnerProfileResponse)
    def update_learning_profile(
        update: LearnerProfileUpdate,
        context: LocalContext = Depends(request_context),
    ) -> LearnerProfileResponse:
        app.state.user_memory_store.update_preferences(
            context.user_id,
            update.model_dump(mode="json", exclude_none=True),
        )
        return read_learner_profile(
            app.state.user_memory_store,
            context.user_id,
        )

    @app.delete("/me/learning-profile/preferences/{key}", status_code=204)
    def delete_learning_preference(
        key: str,
        context: LocalContext = Depends(request_context),
    ) -> Response:
        if key in {
            "onboarding_completed",
            "personalization_setup_completed",
        } or not _PREFERENCE_KEY.fullmatch(key):
            raise HTTPException(status_code=400, detail="Preference key is not removable.")
        app.state.user_memory_store.delete_preference(context.user_id, key)
        return Response(status_code=204)

    @app.delete("/me/learning-profile/memory", status_code=204)
    def clear_learning_memory(
        course_id: str | None = Query(
            default=None, min_length=1, max_length=120, pattern=r"^[a-zA-Z0-9_-]+$"
        ),
        context: LocalContext = Depends(request_context),
    ) -> Response:
        if course_id is None:
            app.state.user_memory_store.clear_notes(context.user_id)
        else:
            with locked_course_state(app.state.layout, course_id):
                app.state.user_memory_store.clear_notes(context.user_id, course_id)
        return Response(status_code=204)
