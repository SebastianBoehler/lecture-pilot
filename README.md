# LecturePilot

LecturePilot is a self-hosted study workspace for one learner. Upload your course
material and it builds a concept map, plans what to study next, teaches each
concept and checks it with retrieval practice, worksheets and mock exams. Mock
exams run in the browser or as printable exam and solution PDFs that you grade
yourself. Courses, materials, answers and usage records stay on your machine.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/today-dark.png">
  <img alt="Today: the next study step for a course, the rest of today's plan and the exam countdown" src="docs/images/today-light.png">
</picture>

| Topics by exam weight                                                                                      | Progress to the exam                                                                                      |
| ---------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------- |
| ![Topics: subject areas sized by exam weight and each topic's mastery state](docs/images/topics-light.png) | ![Progress: the path to the exam, coverage, calibration and the error log](docs/images/progress-dark.png) |
| **A lesson with a step trace**                                                                             | **Answer first, then rate, check and see the result**                                                     |
| ![Lesson: a generated lesson with an interactive convolution trace](docs/images/lesson-light.png)          | ![Practice: a numeric question with the tutor locked until grading](docs/images/practice-dark.png)        |

The screenshots show an invented demo course. Build it with
`python scripts/demo_course.py <empty-dir>` (no model calls) and, after the setup below, serve it with
`LECTUREPILOT_WORKSPACE_ROOT=<dir> ./scripts/start-local.sh`.

## Start locally

Use a private Mac or Linux machine with [uv](https://docs.astral.sh/uv/)
and Node.js 22.12+ with npm. The first run downloads dependencies.

```sh
git clone https://github.com/SebastianBoehler/lecture-pilot.git
cd lecture-pilot
cp .env.local.example .env.local
```

Set `OPENAI_API_KEY` in `.env.local` for the default model. Then run one command.

```sh
./scripts/start-local.sh
```

The script installs dependencies, builds the web app when needed and runs
`lecturepilot serve`. It opens [LecturePilot](http://127.0.0.1:5173).
Use Ctrl+C to stop it. Add `--no-browser` for a terminal-only launch.
[Readiness](http://127.0.0.1:5173/api/ready) checks storage, provider configuration
and any configured services without a paid request. It cannot verify key validity.

**Keep the app on loopback.** There is no login. Local processes can read, change
or delete data and spend provider credits. Read [Security](SECURITY.md) before
opening documents.

## Provider and workspace

To select another provider, edit `LECTUREPILOT_MODEL` and set that provider's key.

| Model prefix           | Key                  |
| ---------------------- | -------------------- |
| `openai/`              | `OPENAI_API_KEY`     |
| `anthropic/`           | `ANTHROPIC_API_KEY`  |
| `gemini/` or `google/` | `GEMINI_API_KEY`     |
| `openrouter/`          | `OPENROUTER_API_KEY` |

Each task runs on the model measured best for it: with the default
`openai/gpt-6-luna`, grading and lessons use `openai/gpt-6.2-sol`. For Claude, set
`LECTUREPILOT_MODEL=anthropic/claude-sonnet-5-5`; it uses Haiku 5.5 for utility calls and
Opus 5.5 for grading, authoring and critic calls. These models have different prices. To
override a tier, set `LECTUREPILOT_<TIER>_MODEL` (`UTILITY`, `AUTHORING`, `CRITIC`,
`GRADING`) to a provider-prefixed ID, and optionally `LECTUREPILOT_<TIER>_EFFORT`. See
[Model routing](docs/models.md) for the benchmarks behind the defaults.

The workspace defaults to `.lecturepilot/`. To change it, set
`LECTUREPILOT_WORKSPACE_ROOT` to an empty directory. The API rejects unrecognized
data and does not migrate it. Back up the workspace with the app stopped.

Uploading indexes files locally. Model requests can send selected course
content, learner answers and images to your provider. [Usage](http://127.0.0.1:5173/api/usage)
reports **estimated USD** from the installed price catalog, including cache tokens.
Unpriced calls are counted separately. Your provider's bill is authoritative.

## Optional downloads and services

- First dictation downloads the pinned Whistle files from Hugging Face.
  [Dictation](docs/browser-dictation.md) runs in the browser.
- First TeX compilation downloads the pinned Tectonic archive and TeX bundle
  resources. Additional packages may require internet later. Local TeX supports
  arm64 and x86-64 on macOS and Linux. A matching PDF avoids compilation.
- MarkItDown reads DOCX, PPTX and XLSX locally. Install LibreOffice with
  `soffice` on PATH for slide rendering, or export slides as PDF.
  Scanned pages are available for later vision processing. No automated vision
  request runs during upload.
- To use existing services, set `LECTUREPILOT_LATEX_COMPILER_URL` or
  `LECTUREPILOT_DOCUMENT_CONVERTER_URL` to their reachable base URLs.
  An unavailable configured service reports an error.

The optional Compose stack keeps the compiler isolated. To include the
document converter and local optical character recognition, run the following
instead of the local script. Omit the converter URL and profile for local
MarkItDown conversion inside the API container.

```sh
mkdir -p .lecturepilot
LOCAL_UID=$(id -u) LOCAL_GID=$(id -g) \
LECTUREPILOT_DOCUMENT_CONVERTER_URL=http://document-converter:8080 \
docker compose --project-directory . --env-file .env.local -f deploy/compose.yml --profile authoring up --build
```

## Development

From the checkout root, use uv for the API. Editable pip installation also works
with `pip install -e "apps/api[test]"` in a virtual environment. The full
converter test suite requires uv and LibreOffice Impress.

```sh
uv sync --project apps/api --locked --extra test
source apps/api/.venv/bin/activate
npm ci
npm run verify:api
npm run verify:web
```

Run `npm run dev:api` and `npm run dev:web` in separate terminals.
Vite forwards `/api` to port 8000 and preserves the browser's Host header.
Use the Vite origin for browser requests.

For the separate Chromium smoke test, run `npx playwright install chromium`
and then `npm run test:e2e`. It builds the app and starts a disposable
workspace on port 15173 and a fake provider on port 15174.

See the [API contract](apps/api/README.md), [documentation](docs/README.md)
and [contribution guide](CONTRIBUTING.md).
