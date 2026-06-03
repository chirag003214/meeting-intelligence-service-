# AI Analysis Approach

This document explains how the `/api/meetings/{id}/analyze` endpoint uses Google Gemini, how the prompt is designed, how structured output is enforced, and how citation hallucination is detected and eliminated.

---

## Overview

When a caller hits `/analyze`, the service:

1. Loads all transcript rows for the meeting from the database.
2. Builds a formatted prompt from those rows.
3. Calls Gemini with a system instruction and JSON-mode enabled.
4. Parses and validates the raw JSON response with Pydantic.
5. Cross-checks every citation timestamp against the set of known transcript timestamps.
6. Drops any insight whose citations reference an unknown timestamp (logged as a warning).
7. Persists validated insights to `MeetingInsights` and auto-creates `ActionItems`.
8. Returns the created records in the standard envelope.

---

## Prompt Design

### System Instruction

The system instruction is passed via the `system_instruction` parameter of `GenerativeModel` rather than prepended to the user turn. This keeps it in a privileged position that the model treats as authoritative, and it does not inflate the visible user-turn token count.

```
You are a meeting analysis assistant. Given a meeting transcript, extract key summary
points and action items.

ANTI-HALLUCINATION RULES (strictly enforced):
- Every citation timestamp MUST be copied CHARACTER-FOR-CHARACTER from the transcript provided.
- Do NOT invent, approximate, or paraphrase timestamps.
- If no exact matching timestamp exists for a statement, use an empty citations array.

Output ONLY valid JSON — no markdown fences, no commentary — in this exact structure:
{
  "summary": [
    {"text": "...", "citations": [{"timestamp": "..."}]}
  ],
  "actionItems": [
    {"task": "...", "assignee": "...", "dueDate": "YYYY-MM-DD or empty string", "citations": [{"timestamp": "..."}]}
  ]
}
```

**Design choices:**
- The rules are marked **(strictly enforced)** and placed before the schema so the model processes the constraints before seeing the output format.
- The instruction "copy CHARACTER-FOR-CHARACTER" is more precise than "use exact timestamps" — it eliminates approximations like `"00:01"` when the actual value is `"00:01:00"`.
- Empty `citations` arrays are explicitly allowed as an escape hatch. Permitting empty citations means the model is never forced to invent a timestamp just to satisfy the schema — it can extract a genuine insight without a citation.
- `dueDate` is documented as `"YYYY-MM-DD or empty string"` rather than nullable, because JSON mode and many models handle string fields more reliably than explicit nulls.

### User Turn

```
Analyze this meeting transcript:

[00:00:30] Alice: Let us begin the sprint review.
[00:01:15] Bob: We completed 8 of 10 story points.
...
```

Each transcript row is formatted as `[{timestamp}] {speaker}: {text}`. The square brackets around timestamps make them visually distinct, which helps the model identify them as citations candidates. The format is deterministic — every row in the DB maps to exactly one line — so the model's citation candidates are a well-defined set.

---

## Gemini JSON Mode

```python
genai.GenerativeModel(
    model_name="gemini-2.0-flash",
    generation_config={"response_mime_type": "application/json"},
    system_instruction=_SYSTEM_PROMPT,
)
```

Setting `response_mime_type="application/json"` does two things:

1. **Guarantees parseable output.** The model is constrained to produce valid JSON. Markdown code fences, prose preambles, and trailing comments are suppressed at the API level.
2. **Eliminates the most common extraction failure.** Without JSON mode, even well-prompted models occasionally wrap the JSON in ` ```json ... ``` ` blocks or add a "Here is the analysis:" prefix. Both would cause `json.loads()` to raise, losing the entire response.

The response is read from `raw.text` and passed directly to `json.loads()`. If `json.loads()` raises (e.g., the model returned an empty string), the exception is caught, a warning is logged, and the function returns empty lists — the endpoint still succeeds with a `200` and no insights rather than a `500`.

---

## Anti-Hallucination: Citation Validation

### The Problem

Language models can generate plausible-looking but non-existent timestamps. A model that has seen many meeting transcripts may "recall" a common format like `"00:05"` without it actually appearing in the provided transcript. If stored as a citation, this would mislead users into believing a summary point or action item was said at a specific moment — when it was not.

### The Solution

After the Gemini response is parsed and validated by Pydantic, the service builds an exact set of known timestamps:

```python
valid_timestamps: set[str] = {t.timestamp for t in transcripts}
```

This set is derived from the `Transcript` rows stored in the database for this meeting — the same rows that were formatted into the prompt. It is a ground-truth set with no inference.

Every citation in every summary point and action item is then checked:

```python
def _citations_valid(citations, valid_timestamps):
    bad = [c.timestamp for c in citations if c.timestamp not in valid_timestamps]
    return (len(bad) == 0, bad)
```

### What Happens When a Citation Fails

The entire insight is **dropped**, not just the bad citation. The logic is:

- If the model cited `"00:02"` but the transcript has `"00:02:00"`, the model was not paying precise attention to the data.
- Keeping the insight but removing the citation would silently change the semantics — an insight with citations claimed "this happened at this moment"; without citations it makes no such claim.
- The safest action is to discard the insight entirely and log a warning so the operator knows hallucination occurred.

```
WARNING [trace-id] [-] [/meetings/1/analyze] [-] - analyze_meeting: dropping summary
point — invalid timestamps ['00:02']: 'Team agreed on the new architecture.'
```

An insight with an **empty** citations list (`"citations": []`) is always kept — the model correctly flagged that it could not pinpoint a timestamp, which is honest and useful.

### Why Not Strip and Keep?

Two reasons:

1. **Partial trust is no trust.** If a model got one timestamp wrong, the rest of the response is suspect. Dropping the whole insight forces an operator to investigate rather than silently accepting flawed data.
2. **Simplicity.** The rule "all citations must be valid or the insight is dropped" is a single, auditable invariant. A "strip bad citations" rule introduces edge cases (what if all citations are bad? what if only the key citation is bad?) and requires more branching.

---

## Structured Output Schema Design

```python
class _Citation(BaseModel):
    timestamp: str

class _SummaryPoint(BaseModel):
    text: str
    citations: list[_Citation] = []

class _ActionItemExtract(BaseModel):
    task: str
    assignee: str
    dueDate: str = ""
    citations: list[_Citation] = []

class _GeminiOutput(BaseModel):
    summary: list[_SummaryPoint] = []
    actionItems: list[_ActionItemExtract] = []
```

**Design decisions:**

- All list fields default to `[]`. If Gemini returns a response with no summary points (e.g., a transcript too short to summarise), the model returns `"summary": []` rather than omitting the key. Defaulting to empty lists means Pydantic doesn't raise on the missing key.
- `dueDate` is `str = ""` rather than `Optional[datetime]`. Asking the model to produce a null JSON value is less reliable than asking it to produce an empty string. The service-layer `_parse_due_date()` converts the string to a `datetime` or `None`.
- The internal Pydantic models (`_Citation`, `_SummaryPoint`, etc.) are private to `ai_service.py` (prefixed with `_`). They are not exposed in the API schemas. The validated data is mapped to `MeetingInsight` and `ActionItem` ORM objects before being returned.

---

## Storage Mapping

| Gemini field | Stored in | Notes |
|---|---|---|
| `summary[].text` | `MeetingInsight.content` (type=`SUMMARY`) | |
| `summary[].citations` | `MeetingInsight.citations` (JSON) | Only after validation |
| `actionItems[].task` | `MeetingInsight.content` (type=`ACTION_ITEM`) + `ActionItem.task` | Dual-write |
| `actionItems[].assignee` | `ActionItem.assignee` | |
| `actionItems[].dueDate` | `ActionItem.due_date` | Parsed by `_parse_due_date` |
| `actionItems[].citations` | `MeetingInsight.citations` (JSON) | Only after validation |

The dual-write for action items (one `MeetingInsight` row + one `ActionItem` row) means:
- `GET /api/meetings/{id}` shows insights (with citations) in the meeting detail view.
- `GET /api/action-items` shows actionable task/assignee/status records for tracking.

---

## Failure Modes and Handling

| Failure | Behaviour |
|---|---|
| `GEMINI_API_KEY` not set | Endpoint returns 503 before making any API call |
| Gemini returns non-JSON | `json.loads` raises → caught → warning logged → empty lists returned (200) |
| Pydantic validation fails on response | `ValidationError` caught → warning logged → empty lists returned (200) |
| Citation timestamp not in transcript | Insight dropped, warning logged, remaining valid insights stored |
| All insights dropped by validation | 200 with empty `insights` and `actionItems` arrays |
| Network error calling Gemini | Propagates to the generic 500 handler → logged with traceback → standard 500 envelope |
