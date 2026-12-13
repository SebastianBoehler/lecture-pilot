# LecturePilot API

Use the [local setup](../../README.md). The web proxy adds `/api` before
the following paths. Direct Uvicorn requests use the paths as shown.

| Method        | Path                                     | Result                                                                      |
| ------------- | ---------------------------------------- | --------------------------------------------------------------------------- |
| GET           | `/health`                                | Liveness                                                                    |
| GET           | `/ready`                                 | Named checks and HTTP 503 when a check fails                                |
| GET, POST     | `/courses`                               | List courses or create one                                                  |
| PATCH, DELETE | `/courses/{course_id}`                   | Edit or remove a course                                                     |
| GET, POST     | `/courses/{course_id}/materials`         | List materials or upload a batch                                            |
| DELETE        | `/courses/{course_id}/materials/{path}`  | Remove one relative path                                                    |
| GET, POST     | `/me/learning-profile`                   | Read or edit learning preferences                                           |
| DELETE        | `/me/learning-profile/preferences/{key}` | Remove one preference                                                       |
| DELETE        | `/me/learning-profile/memory`            | Clear global notes or supply a `course_id` query parameter for course notes |

Use the same scheme, host and port for the request URL and the `Origin` header
on every write. Only loopback clients with Host `localhost` or `127.0.0.1` are
accepted. The local owner comes from `core.local_owner.request_context`.

Course creation requires a nonempty `title` and `language` (`en` or `de`).
Optional fields are `exam_date` (YYYY-MM-DD), `daily_minutes` (1–1440) and
`exam_notes`. PATCH preserves omitted fields and accepts null to clear optional
fields. A course response adds `id` and `material_count`. GET returns an array.

Upload multipart files under repeated `files` fields. Put each relative path
in the part filename, for example `week-01/notes.md`. Both GET and POST return
`files` with `path`, `kind`, `size_bytes`, `status` and `error`, and
`supported_uploads` with `suffix`, `kind` and `max_bytes`. The API rejects
invalid batches and duplicate paths. Delete a file explicitly to replace it.
An indexed file has a content hash. Indexing does not extract or grade content.

## Storage

- `courses/<id>/course.json` holds the editable fields and ID.
- `courses/<id>/source/uploads/` holds files at their relative paths.
- `courses/<id>/source/source-index.json` records size, modification time and SHA-256.
- `courses/<id>/knowledge/` holds the ingestion output; see [course ingestion](../../docs/ingestion.md).
- `users/<hashed-key>/` holds the profile, memories and course-specific learner files.
- `model-usage.jsonl` records each native provider attempt, including validation retries.

Use `app.state.layout` for paths and `app.state.model_usage` for provider requests.
Stage uploads and parse documents outside course locks. Take blocking file locks
in synchronous handlers or worker threads. Keep document conversion and TeX
compilation in their isolated services.
