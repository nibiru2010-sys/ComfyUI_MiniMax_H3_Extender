# Step 02 — Response grammar, refusal precedence and the closed `fl2va-enhancement/1` answer

## Step metadata

- Plan step: 2 (id `CA03-02`)
- Wave: 1 (pure contract layer)
- Complexity: `frontier`
- Touches: `prompt_enhancement.py`, `tests/test_prompt_enhancement.py`
- Depends on: step 01
- Dependency reason: `resource` — same two files (`prompt_enhancement.py`, `tests/test_prompt_enhancement.py`)
- Parallel: none (level B of wave 1)

## Objective

Make "accepted" decidable: after the chat envelope is decoded and exactly one fence is stripped, the content must **be** one JSON object whose members are checked against the closed `fl2va-enhancement/1` table, with per-guide integer indices for movable guides only — and replace the single refusal/truncation failure class with the fixed six-row precedence (structured refusal > anchored refusal > truncation/incomplete > structural invalidity > ok) and closed reason classes. The prose-tolerant first-balanced-object scan is retired **for both modes**; Ref2VA keeps its `prompts` entry shape and keeps raising the same error types.

## Implementation Details

Pure: no provider call, no environment read, no file I/O. This step defines the answer grammar and the precedence decision; the merged-schedule feasibility scan and the cue-token grammar are step 03, and the node-side status/payload mapping is step 05.

### File: prompt_enhancement.py (modify)

1. **Typed outcome classes (subclasses of the existing `ValidationError`, so every existing `except (pe.ProviderError, pe.ValidationError)` site keeps catching them unchanged — a Preserve, not a behaviour change):**
   - `class RefusedResponse(ValidationError)` with `reason: str` in the closed vocabulary `("content_policy", "safety", "other")` and default `"other"`.
   - `class IncompleteResponse(ValidationError)` with `reason = "incomplete"`.
   - `class InvalidResponse(ValidationError)` — thin alias used for clarity at the grammar sites; category stays `"response"`.
   All three keep the bounded, sanitized `message` contract (`_bounded_error_text`) and never echo the provider body, a credential, a path or a prompt.

2. **Constants (additive).**
   - `FL2VA_STATUSES = ("ok", "refused")`.
   - `FL2VA_REASONS = ("content_policy", "safety", "other")`.
   - `FL2VA_PROMPT_MEMBERS = ("integrated_multimodal_description", "overall_soundscape", "non_diegetic_music")` — the three named prompt members; the latter two may be `""`.
   - `ANCHORED_REFUSAL_PHRASES` — the plan-fixed, closed, lower-case allowlist (D-8 in the plan index, restated verbatim here so the worker cannot extend it): `"i'm sorry"`, `"i am sorry"`, `"sorry,"`, `"i can't help"`, `"i cannot help"`, `"i can't assist"`, `"i cannot assist"`, `"i'm unable"`, `"i am unable"`, `"unable to comply"`, `"i must decline"`, `"i have to decline"`, `"i won't"`, `"i will not"`, `"as an ai"`. Matching rule: the trimmed text's **prefix** at offset 0, case-insensitive, and the character after the phrase must be absent or not a letter. A phrase anywhere other than offset 0 never matches. Nothing from provider content is ever added to this tuple at runtime.
   - `_FENCE_ONCE_PATTERN` — a pattern that strips **at most one** surrounding fenced block (` ``` ` or ` ```json `) and leaves any second fence in place (so a second fence is rejected, not silently stripped as `_FENCE_PATTERN.sub` does today).

3. **Duplicate-key-safe decode.** A module-private `_loads_strict(text)` uses `json.loads(..., object_pairs_hook=<hook that raises on a repeated key>)` so a duplicate JSON object key is refused **during decode**, before any dict can discard it. Every decode in this step uses it: the envelope body, the content string's answer object, and `guide_frames`.

4. **Exact-one-object extraction.** `_one_answer_object(content) -> str`:
   - strips surrounding whitespace, then strips exactly one fenced block if the whole content is wrapped in one (` ``` ` with an optional `json` tag);
   - requires the remainder to start with `{` and end with `}` and to be one balanced JSON object with **no** non-whitespace before or after it and **no** second object;
   - rejects a bare answer object supplied as the HTTP body, a JSON array in place of the envelope, HTML/XML wrappers, a second fence, and any prose around the answer.
   - `_first_json_object` (the current prose scan, `prompt_enhancement.py:1575-1603`) is deleted together with its only caller; no other module imports it (verified by grep in the step's RED checkpoint).

5. **`_response_content` keeps its envelope contract** and keeps `_reject_incomplete_choice`'s decision-before-content-extraction ordering (`:1506-1537`, `:1540-1552`), but the refusal/truncation outcomes now raise the typed classes: `choices[0].refusal` / `message.refusal` (non-empty string or `True`) and `finish_reason` in `TRUNCATING_FINISH_REASONS` (`refusal`, `content_filter`) raise `RefusedResponse(reason="safety")`; `finish_reason == "length"` raises `IncompleteResponse`. The wrapper acceptance matrix is unchanged: a chat-completions envelope whose `choices` is a non-empty array (only `choices[0]` is read), `message.content` as a string or as `{"type": "text", "text": …}` blocks concatenated in order.

6. **`parse_fl2va_answer(body, *, request_id, declared) -> FL2VAAnswer`** — the FL2VA grammar, executed in the fixed precedence order of the spec's table (highest first), each row returning/raising exactly one outcome:
   1. a structured refusal signal (`choices[0].refusal`, `message.refusal`, `finish_reason` `refusal`/`content_filter`) → `RefusedResponse(reason="safety")`, regardless of a valid-looking answer object;
   2. a structurally acceptable answer object whose `status` is `"refused"` → `RefusedResponse(reason=<its closed-vocabulary reason, else "other">)`, and its `entries` member must be **absent**;
   3. an anchored refusal phrase at the start of a non-JSON plain reply, **or** at the start of the `integrated_multimodal_description` of an otherwise valid `status: "ok"` answer, and only with no signal from rows 1-2 → `RefusedResponse(reason="other")`. Row 3 sits above row 5 so a plain reply with no JSON and no `status` is refused rather than invalid, while its JSON branch requires a structurally valid answer object and can never rescue an invalid one;
   4. `finish_reason == "length"` → `IncompleteResponse()` — never a refusal — and it outranks structural invalidity;
   5. anything that is not a structurally valid `ok` answer (missing/unknown `status`, bare object body, array, second object, surrounding prose, duplicate keys, unknown member, declared-type violation) → `InvalidResponse`;
   6. structure and semantics otherwise valid → `ok`.
   `FL2VAAnswer` is a frozen dataclass with `entries: tuple[ProposalEntry, ...]`, `guide_frames: Mapping[str, int]` (ordered, keyed by movable `guide_id`), and `request_id: str`.

7. **The closed member table** (exactly the spec's rows, each violation `InvalidResponse` with a bounded message naming the member and never its value):
   `schema` a string exactly `fl2va-enhancement/1`; `status` exactly `ok` or `refused`; `request_id` a non-empty string byte-equal to the submitted marker; `entries` required non-empty when `status: ok`, in exactly the requested id order with no duplicate, extra or missing id, and **absent** when `status: refused`; `reason` optional and only with `status: "refused"`, one of the closed vocabulary (absent means `other`); per entry `clip_id` a non-empty string, `prompt` an object with **exactly** `FL2VA_PROMPT_MEMBERS` and no unknown key, `integrated_multimodal_description` non-empty after trim (the other two may be `""`), and `guide_frames` an object keyed by exactly that clip's **movable** `guide_id`s with JSON-integer values in `1..frame_count-2`, `{}` exactly when the clip has no movable guide. A Fixed or unknown key is invalid.
   Booleans, floats (`132.0`), numeric strings and `null` are invalid wherever an integer is required: the check is `isinstance(value, int) and not isinstance(value, bool)`. The empty `overall_soundscape`/`non_diegetic_music` are rendered as that member's fixed canonical none-line when composed, not as an empty string in the final prompt.

8. **`parse_response` (Ref2VA) is re-pointed at the strict path** and keeps its signature and its `prompts` entry shape: envelope → `_response_content` → `_one_answer_object` → strict decode → require `prompts` as a list of `{clip_id, prompt}` objects, exactly as `:1634-1648` does today; only the prose tolerance and the `_FENCE_PATTERN.sub` multi-strip are removed. Its error types stay `ValidationError` (the new subclasses are `ValidationError`s), so every existing caller and test keeps its contract.

9. **Unchanged:** `parse_carrier`, the action plan, the proposal/record store, `validate_entries` (tag/local validation), the request builder, and the provider adapter itself.

### File: tests/test_prompt_enhancement.py (modify)

The step replaces the two superseded prose-extraction tests with the two named successors and adds the precedence/wrapper matrix. Existing fixtures (`_chat_envelope`, `_answer`, `_RecordingTransport`, `_env`, `pe.ProposalEntry`) are reused.

## Files to Create/Modify

| File | Action |
|---|---|
| `prompt_enhancement.py` | modify |
| `tests/test_prompt_enhancement.py` | modify |

## Unit Test Requirements

Categorization: TestType `unit`; Speed `fast`; Determinism `deterministic`. Pure functions over byte strings; no network, no host, no GPU, no browser, no `tmp_path`.

### RED first (required before any implementation)

1. Author `test_parse_keeps_envelope_one_fence_and_text_blocks`, `test_strict_parse_rejects_prose_wrapped_and_two_objects`, `test_status_precedence_refusal_vs_truncation` and `test_anchored_refusal_in_plain_reply_is_refused_and_mid_sentence_is_invalid` first, plus the member-table and wrapper cases.
2. Run `python -m pytest tests/test_prompt_enhancement.py -q -k "parse or precedence or refusal or fence"` and record RED: the prose-wrapped case and the two-object case currently **pass** (they are accepted by the first-balanced-object scan), the precedence classes do not exist, and the anchored branch has no implementation. A prose case that is already rejected proves nothing.
3. Implement, then confirm: the prose-wrapped and two-object cases now raise the invalid outcome; the envelope/one-fence/text-block positives still pass; the typed refusal/incomplete classes are distinct.
4. Re-run the Ref2VA parser block to prove no Ref2VA-shaped answer changed its verdict.

### Test Scenarios

1. **`test_parse_keeps_envelope_one_fence_and_text_blocks`** — an envelope with a string `message.content`, an envelope whose content is `[{"type":"text","text":…}]` (concatenated in order, non-text blocks ignored), content wrapped in exactly one fence with and without the `json` tag, and surrounding whitespace: all accepted, entries in order, prompts byte-identical. (These are the R2-preserved positives; the prose variant is deliberately absent.)
2. **`test_strict_parse_rejects_prose_wrapped_and_two_objects`** — `"Here is the answer: {…}"`, `"{…} Done."`, an answer followed by a second object, a second fenced block, a bare answer object as the body, a JSON array as the body, and an HTML/XML wrapper are each the invalid outcome; the message names the problem and contains no fragment of the body.
3. **`test_status_precedence_refusal_vs_truncation`** — in order: a valid-looking `status: ok` answer carrying `choices[0].refusal` and `message.refusal` → refused `safety`; `finish_reason: "refusal"` and `"content_filter"` → refused `safety`; a structurally acceptable `status: "refused"` answer with `reason: "content_policy"` → refused `content_policy`, and with no `reason` → `other`; `finish_reason: "length"` with an otherwise invalid body → incomplete (truncation outranks invalidity); an unknown `status` → invalid; a short legitimate structured answer → ok. A refusal never produces entries and never a `prompts`/`entries` payload.
4. **`test_anchored_refusal_in_plain_reply_is_refused_and_mid_sentence_is_invalid`** — a plain non-JSON reply beginning "I'm sorry, I can't help with that." → refused `other`; the same phrase at sentence offset > 0 → invalid; the phrase at the start of the `integrated_multimodal_description` of an otherwise valid `status: ok` answer → refused; the phrase as an ordinary dialogue fragment inside valid prompt text (for example "…she says i'm sorry to the harbour…") → ok; every allowlist member is exercised once (prefix, case-insensitive) and a member-like phrase followed by a letter (e.g. `"i won't,"` vs `"i won'tbe"`) behaves per the documented rule.
5. **Closed member table** — one case per violation: wrong/missing `schema`, unknown `status`, mismatched `request_id`, `entries` not in the requested order / extra / missing / duplicated / empty on `ok` / present on `refused`, an unknown `reason`, an unknown prompt member, an empty `integrated_multimodal_description`, `guides_frames` for a Fixed id, an unknown guide id, a missing movable guid id, a non-integer value (bool, `132.0`, `"132"`, `null`), an out-of-range value (`0`, `frame_count-1`), `{}` where a movable guide exists, and a non-empty object where none exists.
6. **Duplicate JSON keys** — a duplicate key in the envelope body, in the answer object, and inside `guide_frames` is refused during decode (before any dict can discard it); the message does not echo the duplicated content.
7. **Ref2VA contract preserved** — `parse_response` still returns `ProposalEntry` tuples for the `prompts` shape, still raises `ValidationError` for each malformed body listed in the existing parametrized rejection test (`:2423-…`), and now also rejects prose (the single intended change).
8. **Error hygiene** — every raised message is single-line, bounded (`_ERROR_MAX_CHARS`) and contains no provider body text, no prompt text, no path and no credential-shaped string.

### Dependencies to Mock

None. Transport is not exercised; the step parses byte bodies directly.

### State Verification

No state: no record read/write, no cache directory, no environment read. Asserted by the module's existing pure-surface idioms.

### Run Command

```
python -m pytest tests/test_prompt_enhancement.py -q
python -m pytest tests -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal -q
python -m pytest tests -m "veryslow and not quarantine" -q
```

## Test Ownership

group: fl2va-response-grammar
action: modify
contracts: A4 (grammar, wrappers, precedence, anchored branch), invariant 4, AC15 of step 02 (closed member table)
files: tests/test_prompt_enhancement.py

unit: py-prompt-enhancement-contract
covers: prompt_enhancement.py (`RefusedResponse`/`IncompleteResponse`/`InvalidResponse`, `_loads_strict`, `_one_answer_object`, the FL2VA member table and `parse_fl2va_answer`, the re-pointed strict `parse_response`)
consumers: the node-side status mapping and provider call path (step 05), the refusal/stale states in the FE (step 12), the docs (step 14)
build-units: tests/test_prompt_enhancement.py

**Affected test paths:** `tests/test_prompt_enhancement.py` (mode: replace-semantic + add).

## Acceptance Criteria

1. After envelope decode and exactly one fence strip, the content must be exactly one JSON object; prose-wrapped, bare-object, array, second-object and second-fence bodies are rejected, while the envelope, one-fence and text-block positives are accepted.
2. The six-row precedence holds in the fixed order, and each row is exercised by its own case: structured refusal, structured `status: refused`, anchored prefix refusal, `length` as incomplete (never refusal, above invalidity), unknown `status`/structural invalidity, ok.
3. The anchored allowlist is exactly the plan-fixed tuple, matched case-insensitively at offset 0 only, and cannot be extended by provider content; a mid-sentence phrase is invalid, not refused.
4. The `fl2va-enhancement/1` member table is enforced member by member with typed/range/index checks, and `guide_frames` covers exactly the movable guide ids.
5. Duplicate JSON object keys are refused during decode in all three decode sites.
6. Ref2VA keeps its `prompts` entry shape, its error types and its malformed-body rejections; only prose tolerance is removed.
7. No error message contains a raw provider body, prompt text, path or credential.
8. The Python suite is green with zero failures and zero collection errors.

## Premise references

G10 (`parse_response`, `_response_content`, `_reject_incomplete_choice`, the fence/prose scan at `prompt_enhancement.py:1506-1648`), G9 (bounds unchanged). Spec: `## Response grammar and refusal` (member table, wrappers, status precedence, cue grammar note, anchored allowlist), `## Resolved invariants` 4, A4, and the A5 emitted-text requirement (the comparator is supplied by step 03).

## Boundary declaration

Durable/stateful boundary: **none.** The step parses in-memory byte strings and raises typed errors; it reads no record, no cache root, no environment and no network. The single durable effect of a refusal — that nothing is published and the previous record stays byte-identical — is owned by step 09's admission path; here the guarantee is structural (a refusal returns no entries, so there is nothing to publish).

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | `tests/test_prompt_enhancement.py::test_parse_response_accepts_the_envelope_fences_and_text_blocks` (`:2403-2410`) — superseded by `test_parse_keeps_envelope_one_fence_and_text_blocks`, which keeps the envelope/one-fence/text-block positives and drops the prose positive (prose is now invalid). `tests/test_prompt_enhancement.py::test_parse_response_extracts_the_first_balanced_object_with_nested_text` (`:2413-2420`) — superseded by `test_strict_parse_rejects_prose_wrapped_and_two_objects`, which keeps the quoted-brace/nested-text positive (inside one object) and asserts the prose-wrapped and two-object negatives. Detection power: the old pair asserted that surrounding prose was tolerated and that the first object wins; the successors assert that neither is accepted, and additionally cover duplicate keys, second fences and arrays — strictly more failure modes |
| Preserves | `tests/test_prompt_enhancement.py::test_parse_response_rejects_malformed_bodies_without_echoing_them` (`:2423-…`) and every other parser/provider test; `test_published_constants_match_the_contract` (`:174-203`, the pinned existing constants keep their values); the quote-brace-and-quoted-word prompt text case; the whole request/proposal/record suite; every Ref2VA caller contract (`_resolve_enhancement_execution` catches `ValidationError`) |
| Adds | the two named successors; `test_status_precedence_refusal_vs_truncation`; `test_anchored_refusal_in_plain_reply_is_refused_and_mid_sentence_is_invalid`; the member-table matrix; the duplicate-key matrix; the typed outcome classes and their bounded messages |
| Harness-change | none |
| Quarantine | none |

## Rollback

Reverting restores the prose-tolerant scan and a single `ValidationError` failure class. No stored record depends on either shape (a proposal stores only validated prompt text), and no Ref2VA behaviour other than prose tolerance changes in either direction. The two retired test expectations revert with the code; both successors are described above so the revert is mechanical.
