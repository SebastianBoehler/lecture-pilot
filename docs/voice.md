# Live voice tutor

The learner talks with the course tutor through OpenAI's Realtime model while the tutor
leads and drives the canvas: it scrolls to and highlights lesson passages, opens course
pages and shows function plots. Voice and text share one tool registry, one gate and one
history. Voice is **formative only**: nothing in a call writes evidence, grades or mastery.

## Architecture

```txt
browser ──SDP offer──▶ POST /courses/{cid}/study/voice/calls ──▶ POST /v1/realtime/calls
   ▲                    (gate, session config, server key)         (multipart sdp + session)
   │◀──answer SDP──────────────────────────────────────────────────── 201, Location: …/rtc_…
   │══ WebRTC audio ═══════════════ OpenAI ═══ sideband WebSocket ══▶ API (wss …?call_id=rtc_…)
   │                                                                   │ tool calls run here
   └◀── SSE GET …/voice/{id}/events (captions, state, canvas, usage) ◀─┘
```

- `llm/realtime.py`: settings (`OPENAI_API_KEY`, `LECTUREPILOT_VOICE_MODEL`), call creation,
  sideband attach and hang-up (`POST /v1/realtime/calls/{call_id}/hangup`).
  `llm/realtime_usage.py`: per-response usage → `model-usage.jsonl` (stage `study.voice`,
  text/audio/cached tokens, own price table).
- `study_api/voice_gate.py` (who may talk, listen-only, running checks), `voice_prompt.py`
  (instructions, session config), `voice_call.py` + `voice_events.py` (event handling,
  push-to-talk, deadlines), `routes_voice.py` (HTTP).
- `study_api/tutor_tools.py` + `tutor_specs.py`: the shared registry; `canvas_lesson.py`
  resolves lesson targets; `canvas_channel.py` delivers commands (text: in the NDJSON
  stream, no ack; voice: on the SSE stream, waits up to 3 s for the ack).

The browser never holds a key, never configures the session (instructions, tools, model)
and never sees tool outputs (page text, private context). It receives only captions, state,
validated canvas commands, activity names, usage and the deadline clock.

## HTTP

- `GET status` → `{available, model?, reason?}`.
- `POST calls {sdp, attempt_id | concept_id, history_id?, assisted?}` → 201 `{sdp, voice_id,
history_id, mode: tutor|listen, model}`. 503 without a key or with an unsupported model,
  502 when OpenAI refuses, 409 exactly like the text tutor (exam conditions `mock_id`, open
  sets, unanswered attempts on the topic `attempt_id`, unrevealed answers `code`), 422
  unless exactly one of `attempt_id`/`concept_id`. A new call hangs up the active one. On
  the `attempt_id` conflict for a concept the dock asks for assisted consent and retries
  with `assisted: true`, as text chat does.
- `GET {voice_id}/events` (SSE, `Last-Event-ID` resumes): `ready {voice_id, history_id,
mode, model, started_at, …clock}`, `caption {item_id, role, order, text, final,
interrupted?, unavailable?}`, `state {state: thinking|speaking|ready|interrupted}`,
  `canvas {command}`, `activity {tool, ok}`, `usage {cost_usd, input_tokens, output_tokens,
responses}`, `clock {elapsed_seconds, silent_seconds, max_seconds, silence_seconds}`,
  `notice {code}`, `ended {reason, …clock, …usage}`. Reasons: `hangup, replaced,
time_limit, silence, connection_lost, exam_conditions, answer_committed,
attempt_started`.
- `POST {voice_id}/ptt {action}`: `down` (barge-in: `response.cancel` +
  `output_audio_buffer.clear` if a reply runs, then `input_audio_buffer.clear`), `up`
  (`input_audio_buffer.commit`, then `response.create` once committed; a repeated release
  is ignored), `cancel` (discard the turn), `stop` (stop the reply without capture).
- `POST {voice_id}/ack {command_id, status: shown|deferred|failed, detail?}`: first ack
  wins, repeats and unknown ids return `{accepted: false}`. `DELETE {voice_id}` hangs up.

## Canvas commands (text and voice)

`{id, seq, type, payload}`, validated server-side before they are sent:

| Tool                                                                           | Payload                                                               | Checks                                                                                                                        |
| ------------------------------------------------------------------------------ | --------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| `focus(target)`                                                                | `concept_id, revision, target, title`                                 | `section-<n>` or a component id of the stored, current lesson on screen                                                       |
| `highlight(block_id, quote, occurrence?)`                                      | `…, block_id, title, quote, occurrence`                               | quote (3–200 chars) occurs that often in the block's visible text; hidden reveals are never addressable                       |
| `open_page(material_digest, page)`                                             | `material_digest, page, path, page_count, has_image`                  | `page_access.page_view`: never sealed or solution files; the web loads the page through the normal page route                 |
| `show_plot(expression, x_min, x_max, parameters?, title?, x_label?, y_label?)` | `expression, tree, parameters, x_min, x_max, title, x_label, y_label` | `plot_expression.py` grammar, finite range ≤ 1000 wide, values for used parameters                                            |
| `open_lesson(concept_id)`                                                      | `concept_id, revision, title`                                         | existing current lesson only (never generates), not during an unanswered attempt, not onto a topic with an unanswered attempt |

The tool result tells the model `visible: true` only after the web acknowledged the
command as painted and in view; text chat results say "sent", never "visible".

## Integrity

- Opening uses `tutor_gate.open_scope` (records `help_opened(tutor)` for assisted pre-commit
  help). An issued, unanswered attempt **without** `assisted` opens a **listen-only** call:
  no problem text, no tools, no canvas, no greeting; after each learner turn the tutor may
  only ask one of five generic, content-free questions (`voice_prompt.LISTEN_POLICY`,
  enforced per response with `tools: []`). No help is recorded.
- Every 5 s and before every tool call the call re-checks: exam conditions start → end;
  its unanswered attempt is committed → end (confidence and reveal come first); a new
  unanswered attempt on a watched concept → end. 30 minutes per call, 3 minutes without
  learner speech (push-to-talk presses and transcripts count) → end.
- Voice turns join the tutor history as `{role, text, modality: "voice"}` once played in
  full, at the next learner turn or when the call ends; an interrupted reply is saved as
  `[interrupted]` because the heard prefix is unknown.

## Session config

`gpt-realtime-2.1` (default) or `gpt-realtime-2.1-mini`; push-to-talk (`turn_detection:
null`); input transcription `gpt-live-transcribe` with the course language; voice `marin`;
reasoning effort `low`; `max_output_tokens: 1200`; `truncation: auto`. Instructions: the
voice policy, then shared course/topic context and the lesson outline with visible text
(cached prefix), then the learner's answer/grade and the conversation so far. Do not use
`gpt-realtime`, `gpt-realtime-mini` (shut down 2027-01-20), `whisper-1` or
`gpt-4o-*-transcribe` (shut down 2027-02-26).

## Cost

Prices per 1M tokens (2026-12-13): `gpt-realtime-2.1` audio in $32 (cached $0.40), audio
out $64, text in $4 (cached $0.40), text out $24; `-mini` audio $10/$0.30/$20, text
$0.60/$0.06/$2.40. Transcription (`gpt-live-transcribe`, $0.017/min) is billed separately
and is not in `response.done`. A live 50-second check with one spoken question, five tool
calls and four spoken replies cost about $0.07–0.08; each tool round re-reads the context
(mostly cached).

## Privacy

Audio goes to OpenAI. Per OpenAI's data controls, API data is not used for training unless
the owner opts in, and abuse-monitoring logs are kept for up to 30 days; `/v1/realtime` keeps
no application state. LecturePilot stores no audio, only the caption text in the history.

## Docs checked (2026-12-13)

- <https://developers.openai.com/api/docs/guides/voice-webrtc?api=realtime>
- <https://developers.openai.com/api/docs/guides/voice-server-controls?api=realtime>
- <https://developers.openai.com/api/reference/resources/realtime/subresources/calls/methods/create>
- <https://developers.openai.com/api/docs/guides/realtime-conversations>
- <https://developers.openai.com/api/docs/guides/realtime-vad>
- <https://developers.openai.com/api/docs/guides/realtime-transcription>
- <https://developers.openai.com/api/docs/models/gpt-realtime-2.1> and `gpt-realtime-2.1-mini`
- <https://developers.openai.com/api/docs/pricing>, <https://developers.openai.com/api/docs/deprecations>
- <https://developers.openai.com/api/docs/guides/your-data>

Verified live against the API (not stated on those pages): the sideband accepts
`conversation.item.create`, `response.create`, `response.cancel`,
`output_audio_buffer.clear` and `input_audio_buffer.clear/commit`; `response.done.usage`
has `input_token_details {text,audio,image,cached}_tokens` and `output_token_details`;
`POST /v1/realtime/calls/{id}/hangup` returns 200 and closes the sideband.
