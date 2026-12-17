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
  Provider failures become fixed messages (`RealtimeError`); only the status is logged.
  `llm/realtime_usage.py`: per-response and per-transcription usage → `model-usage.jsonl`
  (stage `study.voice`, text/audio/cached tokens, own price table).
- `study_api/voice_gate.py` (who may talk, running checks), `voice_prompt.py`
  (instructions, session config), `voice_call.py` + `voice_events.py` (event handling,
  push-to-talk, deadlines), `routes_voice.py` (HTTP).
- `study_api/tutor_tools.py` + `tutor_specs.py`: the shared registry (`remember_learner`
  saves one sentence the learner said about themselves as a course note; both tutors see the
  notes, the topic's evidence and how the attempt went after the cache boundary, via
  `learner_brief.py`, and pick their opening move from it); `canvas_lesson.py`
  resolves lesson targets; `canvas_channel.py` delivers commands (text: in the NDJSON
  stream, no ack; voice: on the SSE stream, waits up to 3 s for the ack).

The browser never holds a key, never configures the session (instructions, tools, model)
and never sees tool outputs (page text, private context). It receives only captions, state,
validated canvas commands, activity names, usage and the deadline clock.

## HTTP

- `GET status` → `{available, model?, reason?}`.
- `POST calls {sdp, attempt_id | concept_id, history_id?, assisted?, assisted_attempts?}` →
  201 `{sdp, voice_id, history_id, model}`. 400 unless the offer has exactly one `m=audio`
  section (no data channel, no other media). 503 without a key or with an unsupported model,
  502 (fixed text) when OpenAI refuses, 409 like the text tutor plus **any open mock**
  (`mock_id`, timed or not), **any** answer in the course awaiting its reveal (`code`), and
  **any** unanswered attempt in the course not opted into (`attempt_id`, `attempt_ids`: all
  of them), 422 unless exactly one of `attempt_id`/`concept_id`. Creation is serialized and
  ends the active call first; while the provider has not confirmed an earlier hang-up
  (retried here; a provider call is tracked from the moment it is created, so one left by a
  failed attach counts too) the request is 502 and no call is created, so at most one call is ever
  live. On `attempt_ids` the dock asks for assisted consent with their count and retries
  with `assisted: true, assisted_attempts`; the history file exists from the start, so the
  retry can reuse its `history_id`.
- `GET {voice_id}/events` (SSE, `Last-Event-ID` resumes): `ready {voice_id, history_id,
model, started_at, …clock}`, `caption {item_id, role, order, text, final, played,
interrupted, unavailable?}` (a tutor caption is kept as text only once `played`), `state {state: thinking|speaking|ready|interrupted}`,
  `canvas {command}`, `activity {tool, ok}`, `usage {cost_usd (null: unknown),
input_tokens, output_tokens, responses}`, `clock {elapsed_seconds, silent_seconds, max_seconds, silence_seconds}`,
  `notice {code}` (a provider error or a failed response, e.g. `insufficient_quota`; the dock
  names it until the next turn), `ended {reason, …clock, …usage}`. Reasons: `hangup, replaced,
time_limit, silence, connection_lost, exam_conditions, answer_committed,
attempt_started, shutdown`.
- `POST {voice_id}/ptt {action}`: `down` and `up` re-check the gate first (409 `{reason}`
  ends the call); `down` (barge-in: `response.cancel` +
  `output_audio_buffer.clear` if a reply runs, then `input_audio_buffer.clear`), `up`
  (`input_audio_buffer.commit`, then `response.create` once committed; a repeated release
  is ignored), `cancel` (discard the turn), `stop` (stop the reply without capture).
- `POST {voice_id}/ack {command_id, status: shown|deferred|failed, detail?}`: one ack per
  command (repeats and unknown ids return `{accepted: false}`). The web sends `deferred`
  while following is paused and never acks the same command again on resume.
- `DELETE {voice_id}` hangs up: 200 `{ended}` once the provider confirmed, 502 while not;
  repeating retries. History, `ended`, the sideband close and the hang-up always run.
  Server shutdown ends active calls. The browser hangs up a call that connects after cancellation.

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

- Audio reaches the browser directly, so no "listen-only" mode can be enforced, and the
  learner can switch screens mid-call, so the voice gate is course-wide and stricter than
  text chat: no voice while any issued, uncommitted attempt in the course is unaided. Every
  one needs the explicit assisted opt-in, checked under the gate lock against the open set
  at creation time: `assisted` covers only the call's own `attempt_id`, `assisted_attempts`
  must list every other one (an attempt issued after the consent was shown needs a fresh
  one, 409 with the new list); a refused request records nothing, and every
  `help_opened(tutor)` is on the event log before the call is created.
- The gate, the help records and the snapshot of unfinished attempts (`known`) happen under
  one course lock. During the call any issued, uncommitted attempt not in `known` (any
  topic, any tab) ends it (`attempt_started`); any committed answer awaiting its reveal,
  its own or another, assisted or not, ends it (`answer_committed`, shown as blocked, and
  reported first if both happen); so
  does any open mock (`exam_conditions`).
- The gate runs on every push-to-talk `down`/`up`, before every `response.create` (the
  opener, each reply, each continuation after tools), before every tool call and every 5 s.
  A stop or barge-in drops a continuation still waiting for tool results: a response's
  turn is fixed when it is created or its first tool call arrives. 30 minutes per
  call, 3 minutes without learner speech → end.
- Voice turns join the tutor history as `{role, text, modality: "voice"}`: a learner turn
  once its transcript is final; a tutor turn once its audio played in full
  (`output_audio_buffer.stopped` for its own `response_id`; the drain confirms earlier
  bound replies too, never one whose response is still unknown). A buffer clear or the
  end of the call cuts every reply not yet confirmed as played; a cancelled response cuts
  its own and any unbound reply. A cut, cancelled or unconfirmed tutor turn is saved as
  `[interrupted]` without text, and an unfinished transcript is dropped, so unheard or
  provisional text never reaches a later session's instructions.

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
$0.60/$0.06/$2.40. Transcription (`gpt-live-transcribe`, $0.017/min) is billed separately:
each completed transcription's own `usage` is priced and logged. Tokens a response's
breakdown does not account for are priced at the audio rates (never as free); a response or
transcription without usage makes the estimate unknown (`cost_usd: null`), never
zero; the dock shows "Est." or "Cost unknown". A live 50-second check with one spoken question, five tool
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
