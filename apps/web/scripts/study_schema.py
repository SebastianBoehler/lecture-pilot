"""Generate the projection field inventory used by the Node-only UI verification job."""
import json
import sys
from pathlib import Path

from lecturepilot.study_api.attempt_models import AttemptView
from lecturepilot.study_api.today_models import TodayView

target = Path(__file__).parents[1] / "src/study/studySchema.json"
fields = {}
for root, nested in (
    (TodayView, ["CourseToday", "EntryView", "UncoveredTopic"]),
    (AttemptView, ["ItemView", "AnswerView"]),
):
    schema = root.model_json_schema()
    for name in [root.__name__, *nested]:
        model = schema if name == root.__name__ else schema["$defs"][name]
        fields[name] = {
            key: value.get("type", value.get("$ref", "union"))
            for key, value in model["properties"].items()
        }

output = json.dumps(fields, indent=2, sort_keys=True) + "\n"
if "--write" in sys.argv:
    target.write_text(output)
elif target.read_text() != output:
    sys.exit("Study API changed. Regenerate with --write and check the web projections.")
