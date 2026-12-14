# Aura: what leaves the server, and the switches

For the owner's decision on the model providers' data terms. Nothing here has been signed off; the terms of
Cerebras and Groq still have to be read by the owner.

## Where each kind of call goes

| Call | Provider (normal order) | Notes |
|---|---|---|
Since 2026-12-09 Cerebras is off by default (`EDU_LLM_CEREBRAS_ENABLED=false`, `EDU_LLM_PRIMARY=groq`), so every call
below goes to Groq only. The table shows the order when Cerebras is switched back on.

| Routing (which agent?) | Groq, then Cerebras | tiny prompt: the user's message (first 500 chars) and agent names |
| Tool loop (the answer) | Cerebras, then Groq | the big one: see below |
| Conversation summary, spoken rewrite | Groq, then Cerebras | text of earlier messages / of one reply |
| Speech to text | Groq (Whisper) only | audio held in memory for the request, never stored |
| Older features (finance chat, comments, lesson/TOC AI, session health, digests, exam-paper tools ...) | Groq directly | not part of Aura; counted by `llm_usage` since this change |
| Exam-paper OCR | Google Vision (default `VISION_PROVIDER=google`), then Groq text | Groq vision only if `VISION_PROVIDER=groq` |

## What the main (Cerebras) call contains

1. The system prompt: school name, today's date, the user's role, the role rules.
2. The last 10 messages of the conversation plus the rolling summary (both can hold names and figures the user typed or saw).
3. The tool definitions (names and parameter schemas, no data).
4. **Tool results**, as JSON, for every tool the model calls. This is where personal data goes. By agent
   (167 tools: 126 read, 41 write-preview):
   - students / directory: student names, admission numbers, class and section, guardian names and phone numbers where the tool returns them
   - attendance, academics, exams: per-student attendance status, marks, grades, timetable, lesson plans, assignments
   - finance: fee amounts, arrears, payments and expenses with student names; account balances
   - hr: staff names, leave, payslips and salary figures (only for roles allowed to see them)
   - communication / family / study: messages, child summaries for a parent, a student's own study data
   - operations: library, hostel (gate passes), inventory, transport rosters
5. Write tools send only the proposal (what the user is about to approve), not the database.

Tool results are cut to what the tool returns for THAT user's role and school: the permission checks run before the data
is built, so a teacher's call never carries payroll and a parent's call carries only their own children.

## Never sent

Passwords, tokens, API keys, password hashes, uploaded documents and photos, audio (except the live Whisper request),
face-recognition data, payment-gateway secrets, other schools' data.

## Switches (runbook)

| Want | Do |
|---|---|
| Stop sending school data to Cerebras (Groq only) | set `EDU_LLM_CEREBRAS_ENABLED=false` on Render, redeploy |
| Turn voice off | `EDU_VOICE_ENABLED=false` |
| Turn Aura off for one school | `python manage.py assistant_switch --school-id N off` (no redeploy) |
| Start a rollout with everything off | `EDU_ASSISTANT_DEFAULT_ENABLED=false`, then `assistant_switch ... on` per school (Demo School, then Focus) |
| Change a person's daily allowance | `EDU_USER_DAILY_TOKENS` (staff, default 60000) and `EDU_ADMIN_DAILY_TOKENS` (school leaders, default 250000); 0 = no cap |
| Turn Cerebras back on | top up the Cerebras account, then `EDU_LLM_CEREBRAS_ENABLED=true` and `EDU_LLM_PRIMARY=cerebras`, redeploy |
| See the cost | `python manage.py llm_usage --days 7 [--school-id N] [--users]` and `llm_status` |

## Reading the terms: questions to answer

1. Does the provider train on, or retain, API inputs? For how long?
2. Is a data-processing agreement available (student names and marks are children's data)?
3. Where is the data processed (region)?
4. Does a paid tier change any of the above (the free tier is what is used today)?

## Token limits and the countdown (2026-12-09)

Groq's free tier allows 8,000 tokens a minute for `gpt-oss-120b`, and it counts the reply length the app **asks for**
(`max_tokens`) as well as the prompt. A second tool round asked for 5,322 tokens with 3,668 already used and was refused.

| Safeguard | Where | Value |
|---|---|---|
| Out of credit (HTTP 402) | `providers._classify` -> kind `billing` | not retried; the provider rests for an hour |
| Check before sending | `llm.estimate_tokens` / `llm.wait_for` | prompt chars / 4 + `max_tokens`, against what Groq's last answer said is left (refilled in a straight line until its reset time); a call that will not fit is not sent |
| Busy answer | `llm.LLMBusy` (subclass of `LLMUnavailable`) | raised when every provider is rate-limited or out of room for at most 60 s; carries `retry_after` seconds |
| Reply length per turn | `orchestrator.TURN_MAX_TOKENS` | 1000 (was 1500) |
| History in the prompt | `orchestrator.HISTORY_CHAR_BUDGET` | 6000 chars of the last 10 messages, newest first; the last exchange always stays |
| One tool result | `registry.MAX_RESULT_CHARS` | 6000 chars (was 12000); larger results ask the model to filter |

What the screens get:
- Stream: a `{type: 'wait', seconds}` event, then the `final` event with `retry_after` and the busy text. The plain
  messages endpoint returns `retry_after` too.
- Web and phone show "Aura is at its limit for this minute. Ready in 0:42". **Try again** (re-sends the same question)
  and **Send** stay greyed out until the countdown ends.
- Every `final` (and the capabilities endpoint) carries `tokens: {turn, today, daily_cap}`: the signed-in user's own
  figures only, never the school's or the provider's. Every user sees the meter under the input:
  "This message ~N tokens · last answer N · today N / cap" (the draft estimate is characters / 4).
