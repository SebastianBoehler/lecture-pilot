import base64

import pytest

from canvas_workspace_fixtures import canvas_workspace
from lecturepilot.tutor.camera_frame import decode_camera_frame
from lecturepilot.tutor.tutor_prompt import tutor_messages
from lecturepilot.core.models import AgentTurnInput, CanvasState, UserMemoryContext
from lecturepilot.tutor.tutor_turn_budget import tutor_turn_budget


def test_private_input_follows_shared_outline(tmp_path):
    doc = canvas_workspace(tmp_path).read_document(
        course_id="statistics", lecture_id="lecture-03", user_id="owner"
    )
    turn = AgentTurnInput(
        user_id="owner",
        course_id=doc.course_id,
        lecture_id=doc.lecture_id,
        canvas_context=doc,
        canvas_state=CanvasState(focused_section_id="bayes"),
        user_memory=UserMemoryContext(global_notes="private"),
        message="My question",
    )
    messages = tutor_messages(turn)
    assert messages[1]["cache_boundary"] and "Bayes" in messages[1]["content"]
    assert "private" not in messages[1]["content"]
    assert "private" in messages[-1]["content"] and "My question" in messages[-1]["content"]
    frame = b"\xff\xd8\xffimage\xff\xd9"
    recall = turn.model_copy(
        update={
            "recall": True,
            "camera_frame": decode_camera_frame(base64.b64encode(frame).decode()),
        }
    )
    assert "camera_frame" not in recall.model_dump()
    assert "Bayes" in tutor_messages(recall)[1]["content"]
    assert tutor_turn_budget(recall, tools=False).request_limit == 1


@pytest.mark.parametrize("data", ["https://example.com/image.jpg", "AAAA" * 200001, "YmFk"])
def test_invalid_camera_input_is_rejected(data):
    with pytest.raises(ValueError):
        decode_camera_frame(data)
