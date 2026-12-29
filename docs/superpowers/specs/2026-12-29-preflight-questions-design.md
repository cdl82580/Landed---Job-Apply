# Pre-flight clarifying questions

## Intent
Before an agent runs, ask the user a few targeted questions whose answers are fed into the agent's prompt, so the output needs less rework. A wrong guess on framing angle, lead stories, or interviewer context currently costs a full run.

## Goals
- Questions are specific to the JD, resume, profile and the agent's own inputs.
- Zero friction when inputs are already sufficient (empty question list = run immediately).
- Always skippable, per question and as a whole ("Run without questions").
- Covers resume (`/api/run`), prep (`/api/prep`), thank-you (`/api/thankyou`), optimize (`/api/optimize`), and AQ.

## Non-goals
- Slack and Teams flows (they keep running as today).
- Mandatory answers.
- Multi-round Q&A (one round only).
- The resume-builder agent (form-driven, no JD).

## Constraints
- Web stays at 1 machine with in-memory SSE state; pre-flight must not hold server state.
- Existing request payloads stay backward compatible (`clarifications` optional).

## Approaches considered
- **A. Separate stateless `POST /api/preflight` (chosen).** One Claude call, 0-4 questions, answers sent as `clarifications` on the normal run request. No half-started runs.
- B. Mid-run blocking (current AQ pattern). Needs an event/timeout per agent; skipped = stuck run; unsuited to Slack/Teams.
- C. Static per-agent forms. Cannot adapt to the JD.

## Design
- `POST /api/preflight` body: `{agent: "resume"|"prep"|"thankyou"|"optimize"|"aq", ...same fields as that agent's request}`. Auth/user-checks as other endpoints; rejects admin like runs do.
- Response: `{questions: [{id, text, choices?: [str]}]}`, max 4, may be empty. Uses the active model; on any failure returns empty list (pre-flight must never block a run).
- Per-agent prompt: tells Claude what the agent produces and which decisions it makes (e.g. resume: framing angle, which stories lead), and to ask only what the inputs cannot answer.
- `RunRequest`, `PrepRequest`, `ThankYouRequest`, `OptimizeRequest`, `AQRequest` gain `clarifications: dict[str, str] | None` (question text -> answer). Each agent's prompt appends the same "candidate provided these additional details" block AQ uses today (`apply.py:2842`).
- AQ: remove the mid-run blocking clarification path and `/api/aq/{id}/clarify`; use pre-flight like the rest. (My call: keep the old endpoint for one release so Slack/Teams clients don't 404.)
- Frontend (`frontend/agents.html`): on submit, call pre-flight; if questions come back, render them inline above the submit button with optional answers and a "Run without questions" button; then submit with whatever was answered. Shared component across all agent forms. Show a short "Checking for questions..." state.
- Docs per ship flow: README, `JobApply.postman_collection.json`, kb articles if relevant.

## Calls I made (correct me)
- Max 4 questions, one round.
- Pre-flight failure or timeout (my call: 15s) silently proceeds with no questions.
- Answers are not persisted beyond the run request.

## Left to the builder
Exact prompt wording, choice rendering, test coverage layout.
