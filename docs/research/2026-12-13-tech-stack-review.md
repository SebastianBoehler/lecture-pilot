# Tech-stack review for the standalone LecturePilot

Date: 2026-12-13. Scope: the stack after the Phase 0 cleanup in `CLEANUP-SPEC.md` and the new
learning core. "now" means the version on npm or PyPI today. "repo" means the pinned or installed
version in this repository.

## 0. Verdict

The core choices fit a local single-user tutor and should stay: FastAPI, Pydantic, pydantic-ai,
React 19, Vite, KaTeX and filesystem Markdown. The main problem is **packaging**. A working setup
today needs:

- a venv with pip extras
- npm
- an `.env` with about 50 variables
- a Docker TeX compiler on port 8081
- an optional Docker converter of roughly 1.5–2 GB (LibreOffice, docling, ONNX OCR)
- a Hugging Face download inside `npm run build`

Two further gaps follow. The **LLM layer** is pinned to pydantic-ai 1.x, has no Anthropic
provider, and always sends `temperature`, which current Claude models reject. The **learning UI**
lacks math input, ink, graph layout and scheduling. Small, focused libraries fill those gaps; no
framework is needed.

## 1. Current stack inventory

| Layer         | Repo version → now                                                                                                          | Used for                                                                                  | Cost / remarks                                                                                                       |
| ------------- | --------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| Python API    | Python ≥3.11 (CI 3.12, local 3.14), FastAPI 0.135 → 0.168, uvicorn 0.38, Pydantic 2.12, PyYAML, jsonschema                  | About 50k LOC, 375 test files                                                             | pip `-e` without a lockfile. The converter already uses a uv lock, so there are two packaging styles.                |
| DB            | SQLAlchemy 2.0, alembic 1.18, psycopg 3.3                                                                                   | Identity, quotas, audit                                                                   | The cleanup deletes it.                                                                                              |
| PDF           | PyMuPDF 1.27 → 2.2                                                                                                          | Text and page images (7 modules)                                                          | AGPL-3.0 or commercial licence (§2.1)                                                                                |
| LLM           | pydantic-ai-slim[openai,google] **1.107.5 → 2.81.0** (v2 shipped 2026-06-23), openai 2.54 → 3.68, genai-prices (transitive) | Typed-tool tutor, `NativeOutput(strict=True)` calls, OpenAI/Gemini/OpenRouter, cache keys | About 2k LOC in `llm/`. About 30% of it is professor quota code.                                                     |
| Images        | Gemini, OpenRouter and HF FLUX adapters                                                                                     | Infographics                                                                              | Three adapters                                                                                                       |
| Observability | optional mlflow ≥3                                                                                                          | Traces                                                                                    | Heavy for what it does                                                                                               |
| TeX           | Tectonic 0.16.9 in Docker with a pre-seeded bundle, plus a FastAPI wrapper                                                  | Uploaded `.tex`, practice-exam PDFs                                                       | **Any TeX use needs Docker**                                                                                         |
| Converter     | docling-slim 2.119, LibreOffice, rapidocr 3.10 + onnxruntime, Python pinned to 3.12                                         | Office → Markdown, PPTX → PDF, OCR                                                        | Image about 1.5–2 GB, 1.5 GB memory limit                                                                            |
| Web           | React 19.2.7 → 19.3.1, Vite 7.3 → **8.4** (Rolldown), TypeScript 5.9 → **7.0** (native compiler)                            | SPA                                                                                       | About 40k LOC TS and 13k LOC CSS, 197 test files. About 17k TS and 5.7k CSS go with `professor/` and `performance/`. |
| Routing       | Hand-rolled `useAppRoute` (pushState)                                                                                       | About 6 routes after cleanup                                                              | Fine at this size                                                                                                    |
| Data/state    | `fetch` wrappers, `polling.ts`, 176 `useEffect` calls, no store                                                             | Everything                                                                                | Each feature reimplements caching, refetch and error handling                                                        |
| Styling       | Plain CSS, CSS variables, `[data-theme="dark"]`                                                                             | Light and dark                                                                            | No primitives. 11 hand-rolled dialogs.                                                                               |
| Markdown/math | react-markdown 10.1, remark-gfm/math, rehype-katex, KaTeX 0.19.0, rehype-highlight                                          | Canvas, chat                                                                              | Solid                                                                                                                |
| Charts        | Hand-written SVG components                                                                                                 | Canvas components                                                                         | Each new chart type is new code                                                                                      |
| Ink           | Raw `<canvas>` polyline drawing exported to JPEG                                                                            | Recall                                                                                    | No pressure, stroke model or undo                                                                                    |
| Speech        | Whistle WASM (about 17 MB) fetched in `predev`/`prebuild`                                                                   | Dictation                                                                                 | **Every build needs Hugging Face**                                                                                   |
| Tooling       | vitest 4.1 → 5.1, ESLint 9 → 10, Prettier, knip, ruff (`ASYNC,E9,F` only), pytest 9                                         | `verify:*`                                                                                | No end-to-end test                                                                                                   |

## 2. Recommendations by layer

### 2.1 Runtime, packaging and sidecars

The goal is `git clone`, then `./start` (or `uv run lecturepilot`), one key, and a browser
window. Docker stays optional.

- **Use uv everywhere.** Make the root a uv workspace with one `uv.lock` and
  `.python-version = 3.13`; uv downloads the interpreter itself. Move the `agent` extra into the
  core dependencies, because a tutor without an LLM client is not a product.
- **Run one process.** A `lecturepilot serve` console script:
  - checks that a provider key is set and prints a one-line fix if not
  - serves the built SPA from FastAPI (`StaticFiles` plus an SPA fallback)
  - binds 127.0.0.1 and opens the browser

  In development, Vite proxies `/api` to uvicorn. Same-origin removes `VITE_API_BASE_URL` and
  CORS, and makes the planned cross-site guard stricter. `./start` rebuilds `dist/` only when it
  is stale. A later PyPI wheel with `dist/` bundled lets people run `uvx lecturepilot` without
  Node.

- **Load the Whistle assets lazily.** Download them on first dictation into the workspace cache,
  keeping the sha256 pins.
- **Run Tectonic without Docker.**
  - Reuse the Dockerfile's pinned release tarballs and checksums to download the binary into
    `~/.cache/lecturepilot/` on the first TeX job.
  - Run it as a subprocess with `--untrusted` and a timeout, plus a memory limit on Linux. The
    files are now the learner's own, on their own machine.
  - The first compile downloads the TeX bundle, so the UI should say that network is needed.
  - Tectonic is maintained but slow-moving (0.16.9 in April 2026; a 0.17.0 crate exists). The
    unofficial `tecto` wheel (MIT) packages it, but the official tarballs are safer to pin.
- **Practice exams do not need TeX.** Make the primary output a print-optimised HTML route
  (KaTeX plus `@media print`, then Save as PDF). It has no dependencies and looks identical to the
  app. Keep Tectonic for uploaded `.tex` files and as an optional typeset export. Typst
  (`typst` 0.15) is attractive, but models write LaTeX math more reliably and the UI already uses
  KaTeX, so **don't switch**.
- **Replace the default converter path and keep the heavy one optional.** The ingestion ladder:
  1. **PDF:** PyMuPDF in-process, as today.
  2. **DOCX/PPTX/XLSX:** `markitdown` 0.1.10 (MIT, pure Python) in-process. Alternatively, run
     docling-slim with only the `format-office` extra in-process, to keep `docling_blocks.py`.
  3. **Slide images:** convert PPTX to PDF only when `soffice` is on PATH. Otherwise show the text
     and suggest exporting the slides as PDF.
  4. **Scans, photos and handwriting:** send them to the vision model (Claude and Gemini read PDF
     pages and images natively). This beats PP-OCR on math and diagrams. Drop rapidocr and
     onnxruntime from the default install.

  Upstream `docling-serve` 1.42 in compose is the documented fully-offline option. Delete
  `apps/document-converter` (about 1k LOC and the 2 GB image).

- **No desktop shell now.** Tauri 2 needs a frozen Python sidecar, signing, notarisation and
  updates: weeks of release engineering for a dock icon. Electron is heavier still. A PWA manifest
  gives an installable app window for almost nothing. `pywebview` 6.2 is the light option if a
  native window is ever required.
- **Licence flag.** PyMuPDF is AGPL. That is fine for self-hosting, but it binds a future hosted
  version. Keep PDF access behind one module so `pypdfium2` (Apache/BSD) can replace it.

### 2.2 LLM layer

- **Keep pydantic-ai and upgrade to 2.x now.** It provides typed tools, strict native structured
  output with validator retries, usage objects, streaming and `genai-prices` costs. Using raw
  official SDKs would mean writing the tool loop once per provider. Breaking changes in v2 that
  affect this repo:
  - `openai:` now means the Responses API (`openai-chat:` keeps Chat Completions).
  - Providers other than OpenAI, Anthropic and Google became opt-in.
  - The no-breaking-change window shrank to 3 months, so pin exactly.
- **Add an Anthropic provider.** Install the `anthropic` extra (SDK 2.20) and use `AnthropicModel`.
  Concrete pitfalls in the current code:
  - `native_model_settings.py` always sets `temperature` (0.4, and 0.0 for structured calls).
    Current Claude models and API versions reject sampling parameters, so make sampling settings
    per provider.
  - Opus 5.5 and Sonnet 5.5 reject forced `tool_choice`. Keep `NativeOutput` (it maps to
    `output_config.format`), avoid `ToolOutput`, and verify the v2 Anthropic mapping.
  - Opus 5.5 thinking cannot be disabled. Map tiers to `effort` (`low` for chat and utility,
    `high` for authoring and critics).
  - Candidate models for the existing tiers: `claude-sonnet-5-5` for the tutor,
    `claude-haiku-5-5` for utility, `claude-opus-5-5` for authoring. Decide with
    `scripts/benchmark_gate_models.py`.
- **Caching.** `tutor_prompt.py` already orders prompts for caching. OpenAI caches automatically
  (keep `prompt_cache_key`). Anthropic needs breakpoints: `anthropic_cache_instructions`,
  `anthropic_cache_tool_definitions` or a `CachePoint` at the boundary. Use the 1-hour TTL for the
  lecture prefix, since study sessions pause longer than 5 minutes. Minimum cacheable prefixes are
  512–4096 tokens depending on the model. Check `cache_read_input_tokens` in a benchmark, not in
  CI.
- **Streaming.** Keep the custom NDJSON stream. Tutor turns carry structured payloads (message,
  canvas commands, gates), which the Vercel AI SDK message model (`ai` 7.1, `@ai-sdk/react`,
  pydantic-ai's `VercelAIAdapter`) would distort. Improve it in two ways:
  - Make the stream a typed discriminated union generated from Pydantic: `text-delta`,
    `tool-start`, `tool-end`, `canvas-command`, `final`, `error`.
  - Render chat deltas with `streamdown` 2.8, a streaming-safe Markdown renderer with KaTeX,
    Shiki and Mermaid support.
- **Cost.** Write one append-only usage JSONL line per call:
  `{ts, course, stage, model, input, output, cache_read, cache_write}`. Price it at read time
  with `genai-prices` and show spend per week and per course.
- **Delete** professor usage and quotas, rate limits, the model allowlist and two image
  providers. Resolve credentials in one function. The Anthropic SDK already reads
  `ANTHROPIC_AUTH_TOKEN` and `ant auth login` profiles, which is the natural seam for a future
  "sign in with Anthropic".

### 2.3 Frontend platform

- **Keep React and Vite.** Upgrade during the cleanup:
  - Vite 8 with plugin-react 6 (Rolldown, stable since March 2026)
  - vitest 5 and ESLint 10
  - TypeScript 7 (about 8–12× faster `tsc`), once typescript-eslint supports it. Until then stay
    on 5.9.
- **Routing.** Keep the hand-rolled router for about 6 routes. Adopt `@tanstack/react-router` 1.171
  only if routes pass about 10 or typed search params get painful.
- **Server state.** Adopt `@tanstack/react-query` 5.108 for every new surface: build status, item
  bank, plan, reviews and mastery. It brings:
  - deduplicated requests
  - invalidation when an attempt changes mastery
  - optimistic attempt submission
  - `refetchInterval`, which replaces most of `polling.ts` (keep a small Retry-After wrapper)

  No global store. Add `zustand` 5.1 only for real cross-page client state, such as answer
  drafts.

- **Styling.** Keep the CSS variables and the roughly 6.5k CSS lines left after the cleanup; no
  rewrite. Build the new surfaces (item cards, concept map, planner, setup) with Tailwind 4.3,
  mapping `@theme` onto the existing `--color-*` tokens, plus shadcn components. That is the
  fastest path to consistent UI for humans and coding agents, and it coexists with plain CSS.
- **Primitives (do this even without Tailwind).** Use `@base-ui/react` 1.9, shadcn's default base
  since July 2026, for dialog, popover, tooltip, tabs, menu, slider, radio, checkbox and progress.
  Learning components need exactly these. Add `sonner` for toasts.
- **Motion.** Use `motion` 15 only where it teaches: card reveal, mastery changes, planner
  reordering. Honour `prefers-reduced-motion`.
- **Accessibility.** Add `eslint-plugin-jsx-a11y` and an axe check in the end-to-end smoke test.

### 2.4 Learning-specific UI

| Need                 | Pick                                                                                                     | Notes                                                                                                                                                                                                                                                                                        |
| -------------------- | -------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Math rendering       | **Keep KaTeX** (0.19.1)                                                                                  | Fast, synchronous, already has course macros. MathJax 4 (`@mathjax/src`) is async and heavier.                                                                                                                                                                                               |
| Math input           | **`mathlive` 0.111**                                                                                     | `<math-field>` with a virtual keyboard, LaTeX in and out. Check equivalence on the backend with `sympy` before any LLM grading.                                                                                                                                                              |
| Ink                  | **`perfect-freehand` 1.2.3** in `HandwritingPad`                                                         | Pressure strokes stored as JSON (replay, undo), PNG for the model. **Avoid tldraw**: since SDK 4 it needs a production licence key, and hobby keys are watermarked and discretionary. `@excalidraw/excalidraw` (MIT) only for a later scratch-paper mode.                                    |
| Handwriting/math OCR | **Vision model**                                                                                         | The model transcribes to LaTeX, the learner confirms ("Did you write this?"), then the answer is graded. Local OCR can't read handwritten math.                                                                                                                                              |
| Charts               | **`@observablehq/plot` 0.6.19**                                                                          | Compact JSON spec → marks. Replaces most hand-written SVG. Recharts 3 is verbose; visx is low-level.                                                                                                                                                                                         |
| Interactive math     | **`jsxgraph` 1.14.4** (geometry, sliders, draggable points), **`function-plot` 1.26** (y=f(x) explorers) | Both released in December 2026. **Avoid `mafs`**: no publish since March 2025.                                                                                                                                                                                                               |
| Diagrams             | **`mermaid` 12.4**, lazy-loaded, `securityLevel: "strict"`                                               | Model-authored flow and state diagrams                                                                                                                                                                                                                                                       |
| Code                 | Keep highlight.js. Lazy-load `shiki` 4.6 only for code-heavy courses.                                    |                                                                                                                                                                                                                                                                                              |
| Drag-and-drop        | **`@atlaskit/pragmatic-drag-and-drop` 4.0**                                                              | `@dnd-kit/core` has had no publish since December 2024, and `@dnd-kit/react` is pre-1.0. Always add button alternatives.                                                                                                                                                                     |
| Scheduling           | **`fsrs` 6.3.4** (Python) next to the event log. Add `ts-fsrs` 6.0.1 only for UI previews.               | FSRS only for retrieval items, as in the synthesis draft.                                                                                                                                                                                                                                    |
| Concept map          | **`@xyflow/react` 13.1** + **`elkjs` 0.12** layered layout                                               | A prerequisite graph is a DAG, so use a layered layout, not force. React nodes make mastery rings and "practise" buttons trivial. Cytoscape is for heavier analytics.                                                                                                                        |
| PDF viewing          | Keep server-rendered page images. Add **`react-pdf` 11.1** only for an in-app viewer with search.        | Source references stay in-app.                                                                                                                                                                                                                                                               |
| Generated widgets    | **Typed catalog first.** Sandboxed free-form widgets later.                                              | Free-form widgets run in `<iframe sandbox="allow-scripts" srcdoc>` without `allow-same-origin`, with a CSP meta tag (`default-src 'none'`, inline scripts plus vetted self-hosted libraries only), no network, and only `postMessage` for answer events. Grading stays in the item contract. |

### 2.5 Storage

Use a **hybrid**.

- **Keep as files** the content that people and the agent read: uploads, normalised sources,
  lesson Markdown, component YAML, assets and memory Markdown. The typed filesystem tools are a
  design asset.
- **Move learner data into one SQLite file** (`.lecturepilot/lecturepilot.db`, WAL mode,
  stdlib `sqlite3`, no ORM): attempts and events, the item bank, concept edges, learner-model
  snapshots, the review schedule, the plan, usage and build-job state. Reasons:
  - The new core is query-shaped, for example "unseen items for concept X by difficulty" or
    "reviews due before the exam".
  - Appends are transactional: no torn JSONL lines and no flock.
  - Backup is a single file.
  - The event table stays the append-only source of truth, so replay determinism holds.
- Version the schema with `PRAGMA user_version` from day one. "No migrations" means no migration
  of legacy data, not no schema versioning.
- Use `BEGIN IMMEDIATE` and run DB calls in the threadpool.

### 2.6 Testing and tooling

- **Keep** pytest, vitest with Testing Library, ruff, ESLint (react-hooks v7), Prettier, knip
  (valuable during the deletion), the docs and changelog checks, and the 300-line guard.
- **Add one `@playwright/test` 1.66 smoke test** against `lecturepilot serve` with a fake model:
  create course → upload a PDF → build → open a lesson → answer an item. jsdom cannot catch
  upload, KaTeX or same-origin failures.
- **Widen ruff** with `I`, `B`, `UP` and `SIM`. Type-check only the new `study/` package with
  pyright.
- **Don't** switch to Biome 2.6 or oxlint now. The codebase is about to shrink by around 40%.
- **Delete** the Postgres CI job, mlflow (use the JSONL log, optionally OpenTelemetry), the
  `tuebingen` extra and react-joyride.

## 3. Top 10 changes, ordered by experience gain ÷ effort

| #   | Change                                                                                                                                      | Gain                                                                               | Effort | When                                         |
| --- | ------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- | ------ | -------------------------------------------- |
| 1   | **uv workspace + `lecturepilot serve`**: SPA served by FastAPI, Vite proxy in dev, minimal `.env`                                           | One-command clone-to-study, no CORS or base URL                                    | S      | **Now (cleanup)**                            |
| 2   | **Lazy Whistle assets + lazy, checksum-pinned Tectonic binary**                                                                             | Offline-friendly builds, TeX without Docker                                        | S      | **Now**                                      |
| 3   | **In-process ingestion ladder**: PyMuPDF + markitdown, `soffice` only if present, vision model for scans. `docling-serve` becomes optional. | Office files and scans work out of the box. Removes a 2 GB image and about 1k LOC. | M      | **Now**                                      |
| 4   | **pydantic-ai 2.x + provider-aware settings** (no `temperature` for Claude, effort mapping), then **Anthropic + cache breakpoints**         | Claude works, and tutor cost drops                                                 | M      | Upgrade now. Anthropic right after Phase 0.  |
| 5   | **Usage JSONL + `genai-prices` spend view**                                                                                                 | Bring-your-own-key users see their spend                                           | S      | **Now**                                      |
| 6   | **SQLite for events, items, schedule and plan**                                                                                             | Fast, transactional learner model with simpler code                                | M      | Phase 1, first (schema before `study/` code) |
| 7   | **TanStack Query** on new surfaces                                                                                                          | Snappier UI, roughly half the hook code                                            | S–M    | Phase 1                                      |
| 8   | **MathLive + sympy; perfect-freehand; vision transcribe → confirm → grade**                                                                 | Item cards that accept real STEM answers                                           | M      | Phase 1                                      |
| 9   | **Base UI primitives (+ Tailwind v4/shadcn for new screens), motion for reveals**                                                           | Accessible, consistent, faster to build                                            | M      | Phase 1, new surfaces                        |
| 10  | **Playwright smoke test with a fake model**                                                                                                 | Protects the core flow during refactors                                            | S      | Right after the cleanup                      |

**Later:**

- `fsrs` scheduling, with the learner model
- `@xyflow/react` + `elkjs` concept map
- Plot, JSXGraph and function-plot as catalog components
- `streamdown` for chat
- print-view practice exams
- Vite 8, TypeScript 7 and ESLint 10 bumps (cheap; do them alongside the cleanup if CI stays green)
- lazy Mermaid
- the sandboxed widget iframe
- a PyPI wheel for `uvx lecturepilot`
- a PWA manifest

**Rejected:** Tauri or Electron now, tldraw, mafs, `@dnd-kit/core`, Typst, MathJax, Postgres or an
ORM, the Vercel AI SDK chat protocol, and Biome or oxlint for now.

## Sources

Versions come from `npm view` and the PyPI JSON API on 2026-12-13. Other sources:

- [Pydantic AI v2 announcement](https://pydantic.dev/articles/pydantic-ai-v2)
- [Pydantic AI Anthropic model docs (caching)](https://ai.pydantic.dev/models/anthropic)
- [Pydantic AI Vercel AI adapter](https://pydantic.dev/docs/ai/integrations/ui/vercel-ai/)
- [Vite 8 announcement](https://vite.dev/blog/announcing-vite8)
- [TypeScript 7.0 announcement](https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/)
- [shadcn changelog: Base UI default](https://ui.shadcn.com/docs/changelog/2026-07-base-ui-default)
- [tldraw licence key](https://tldraw.dev/sdk-features/license-key)
- [PyMuPDF licensing](https://pymupdf.readthedocs.io/en/latest/about.html)
- [Tectonic releases](https://github.com/tectonic-typesetting/tectonic/releases)
- [`tecto` on PyPI](https://pypi.org/project/tecto/)
- Claude API reference as of November 2026 (models, sampling parameters, `tool_choice`, caching,
  effort)
