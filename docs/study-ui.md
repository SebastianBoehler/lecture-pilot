# Study UI integration

The React client in `apps/web/src/study/` uses the standalone study HTTP contract.
`types.ts` and `attemptTypes.ts` describe the payloads the client consumes. The following
choices specify details left open in the contract. Check them against the server when integrating.

## Attempts and exams

- The attempt URL contains the attempt ID. Inline lesson routes include both block and attempt IDs.
  GET restores the last server stage. Drafts that were never submitted and the text of earlier
  hints are local. The server reports which help levels were used.
- Public items have arrays for choices and subparts. Ordering uses subpart labels as stable IDs
  and subpart stems as labels to display. The client sends a JSON array of IDs in the ordering field.
- Answer requests use the attempt ID as the idempotency key and repeat the multipart field
  `images[]` for each PNG or JPEG. The answer view contains API-relative image URLs.
  Return `choice`, `ordering` or `numeric` for structured answers. The UI can restore
  `criteria_met` and `correction.feedback_markdown` when included.
- Return the reference, criteria and per-option explanations only on reveal. Explanations
  are keyed by choice ID. Confidence 4 is the high-confidence group. Exam weights are fractions.
- Mock answers are keyed by item ID. Each PUT replaces one answer. Submission returns
  `results` as an array of attempts with embedded grades, or `submitted_at` while results
  are being created. GET on the mock supplies grade updates until all grades finish.
- The tutor sends one JSON object per line, optionally prefixed by SSE `data:`.
  Delta events carry `{type: "delta", text}`. The final event carries
  `{type: "result", result: {message, citations?, history_id?}}`.
  Each citation has `material_digest`, `page` and optional `page_end`, `path`, `excerpt`.
  Errors carry `{type: "error", message}`.

## Lessons

Use version 1 canvas component fences with unique block IDs. For example,

```markdown
:::component
{"version":1,"id":"slope","type":"mcq_check","prompt":"Choose the slope.","data":{"item_id":"i1"}}
:::
```

- `mcq_check`, `numeric_answer`, `formula_answer`, `ordering` and `faded_worked_example`
  issue an ordinary attempt for `data.item_id`. Keep solutions out of the lesson payload.
  For a faded example, provide the completed steps in `data.steps` (title and text per step)
  or in the prompt. The item asks for the missing step.
- `predict_reveal` uses a prompt and `data.reveal` for an ungraded prediction.
  `step_trace` uses the canvas process explorer with `data.steps`.
- `function_plot` accepts a function name (linear, quadratic, sine or exponential)
  and numeric parameters a, b and c. Observable Plot draws sampled points from the
  selected function so lesson content never executes as code.

## Checks

Run `npm test -w apps/web -- src/study` for the fake HTTP scenarios and
`npm run verify:web` for the repository checks and production build. These checks do
not exercise a live model, an actual pen or camera, or an integrated study server.
