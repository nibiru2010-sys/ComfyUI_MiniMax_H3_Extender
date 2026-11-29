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

Make "accepted" decidable: after the chat envelope is decoded and exactly one fence is stripped, the content must **be** one JSON object whose members are checked against the closed `fl2va-enhancement/1` table, with per-guide integer indices for movable guides only — and replace the single refusal/truncation failure class on the FL2VA path with the fixed six-row precedence (envelope refusal > structured `status: refused` > anchored refusal > truncation/incomplete > structural invalidity > ok) and closed reason classes, deciding it from collected signals rather than from an early raise. The prose-tolerant first-balanced-object scan is retired **for both modes**; Ref2VA keeps its `prompts` entry shape, its existing refusal/truncation `ValidationError`s and its `:2475-2544` category/finish-reason/sanitization checks. The step also wires the consumer edge: `request_proposal` dispatches to the FL2VA decoder by schema after exactly one POST.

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
   - `ANCHORED_REFUSAL_PHRASES` — the plan-fixed, closed, lower-case allowlist (D-8 in the plan index, restated verbatim here so the worker cannot extend it): `"i'm sorry"`, `"i am sorry"`, `"sorry,"`, `"i can't help"`, `"i cannot help"`, `"i can't assist"`, `"i cannot assist"`, `"i'm unable"`, `"i am unable"`, `"unable to comply"`, `"i must decline"`, `"i have to decline"`. Matching rule: the trimmed text's **prefix** at offset 0, case-insensitive, and the character after the phrase must be absent or not a letter. A phrase anywhere other than offset 0 never matches. Nothing from provider content is ever added to this tuple at runtime. The list holds only phrases that are **refusal statements in themselves**: bare first-person openings (`"i won't"`, `"i will not"`, `"as an ai"`) are deliberately excluded because they classify ordinary prompt openings — `"I will not be late," she said, turning toward the water.` — as a refusal, and the test matrix carries that opening-dialogue negative.
   - `_FENCE_ONCE_PATTERN` — a pattern that strips **at most one** surrounding fenced block (` ``` ` or ` ```json `) and leaves any second fence in place (so a second fence is rejected, not silently stripped as `_FENCE_PATTERN.sub` does today).

3. **Duplicate-key-safe decode.** A module-private `_loads_strict(text)` uses `json.loads(..., object_pairs_hook=<hook that raises on a repeated key>)` so a duplicate JSON object key is refused **during decode**, before any dict can discard it. Every decode in this step uses it: the envelope body, the content string's answer object, and `guide_frames`.

4. **Exact-one-object extraction.** `_one_answer_object(content) -> str`:
   - strips surrounding whitespace, then strips exactly one fenced block if the whole content is wrapped in one (` ``` ` with an optional `json` tag);
   - requires the remainder to start with `{` and end with `}` and to be one balanced JSON object with **no** non-whitespace before or after it and **no** second object;
   - rejects a bare answer object supplied as the HTTP body, a JSON array in place of the envelope, HTML/XML wrappers, a second fence, and any prose around the answer.
   - `_first_json_object` (the current prose scan, `prompt_enhancement.py:1575-1603`) is deleted together with its only caller; no other module imports it (verified by grep in the step's RED checkpoint).

5. **Signal collection is separated from the decision.** `_response_signals(choice) -> ResponseSignals` is a pure collector: `envelope_refused` (`choices[0].refusal` / `message.refusal` a non-empty string or `True`), `finish_reason` (stripped and lower-cased, or `""`), `content` (the decoded message content — `message.content` as a string or as `{"type":"text","text":…}` blocks concatenated in order — or `None` when the envelope shape is wrong) and `envelope_error` (a bounded description of a structural envelope failure). It raises nothing; the caller decides. `_response_content` keeps its signature and its Ref2VA contract by consuming the signals and raising today's `ValidationError` for an explicit refusal or a truncating `finish_reason` (`_reject_incomplete_choice` is re-expressed as `_reject_incomplete_signals(signals)`, same messages, same categories); that keeps every Ref2VA caller and test byte-identical. The FL2VA path never takes that early rejection: a `finish_reason` of `length` is **recorded**, not raised, so rows 2 and 3 stay reachable and the decision can place `length` at row 4.

6. **`parse_fl2va_answer(body, *, request_id, declared) -> FL2VAAnswer`** — collect the signals once, then decide in the fixed precedence order, each row producing exactly one outcome:
   1. a structured refusal signal (envelope refusal, or `finish_reason` `refusal`/`content_filter`) → `RefusedResponse(reason="safety")`, regardless of a valid-looking answer object;
   2. a structurally acceptable answer object whose `status` is `"refused"` → `RefusedResponse(reason=<its closed-vocabulary reason, else "other">)`; its `entries` member must be **absent**;
   3. an anchored refusal phrase at the start of a non-JSON plain reply, **or** at the start of the `integrated_multimodal_description` of an otherwise valid `status: "ok"` answer, and only with no signal from rows 1–2 → `RefusedResponse(reason="other")`;
   4. `finish_reason == "length"` → `IncompleteResponse()` — never a refusal, above invalidity;
   5. anything that is not a structurally valid `ok` answer (missing/unknown `status`, bare object body, array, second object, surrounding prose, duplicate keys, unknown member, declared-type violation) → `InvalidResponse`;
   6. structure and semantics otherwise valid → `ok`.
   The decision is **staged, not a single early-exit chain**: (i) collect signals; (ii) attempt exactly-one-object extraction only when the content is not a plain non-JSON reply; (iii) evaluate rows 1–3 against the signals and the decoded object; (iv) only then consult `finish_reason == "length"`; (v) only then reject invalidity. A `finish_reason == "length"` test placed anywhere before (iv) is a defect, because it makes rows 2 and 3 unreachable on a truncated-but-structured answer; the collision rows in the test matrix exist to falsify exactly that.
   `FL2VAAnswer` is a frozen dataclass with `entries: tuple[FL2VAEntry, ...]`, `status: str` and `request_id: str`. The per-clip facts live on `FL2VAEntry`, not on one flat map, because a `guide_id` is unique only **within its clip** and the same opaque label may legitimately appear in another clip (review finding R1-B3). `FL2VAEntry` is a frozen dataclass: `clip_id: str`, `integrated_multimodal_description: str`, `overall_soundscape: str`, `non_diegetic_music: str`, `guide_frames: tuple[tuple[str, int], ...]` (ordered as declared, movable ids of that clip only).

7. **The closed member table** (exactly the spec's rows, each violation `InvalidResponse` with a bounded message naming the member and never its value). Four closed levels are checked independently:
   - **Answer level:** `schema` a string exactly `fl2va-enhancement/1`; `status` exactly `ok` or `refused`; `request_id` a non-empty string byte-equal to the submitted marker; `entries` required non-empty when `status: ok`, in exactly the requested id order with no duplicate, extra or missing id, and **absent** when `status: refused`; `reason` optional and only with `status: "refused"`, one of the closed vocabulary (absent means `other`); **no unknown top-level member**.
   - **Entry level:** `clip_id` a non-empty string; `prompt` an object with exactly `FL2VA_PROMPT_MEMBERS`; `guide_frames` an object keyed by exactly **that entry's** movable `guide_id`s with JSON-integer values in `1..frame_count−2`, `{}` exactly when that clip has no movable guide; **no unknown entry member**; a Fixed or unknown guide key is invalid.
   - **Prompt level:** exactly `FL2VA_PROMPT_MEMBERS`, no unknown key; `integrated_multimodal_description` non-empty after trim; the other two may be `""`.
   - **`guide_frames` level:** no unknown key, no duplicate key (the strict decoder already refuses a duplicate key), and integer values only.
   Booleans, floats (`132.0`), numeric strings and `null` are invalid wherever an integer is required: `isinstance(value, int) and not isinstance(value, bool)`. The empty `overall_soundscape`/`non_diegetic_music` are rendered as that member's fixed canonical none-line when composed, not as an empty string in the final prompt.

8. **`parse_response` (Ref2VA) is re-pointed at the strict path** and keeps its signature and its `prompts` entry shape: envelope → `_response_content` → `_one_answer_object` → strict decode → require `prompts` as a list of `{clip_id, prompt}` objects, exactly as `:1634-1648` does today; only the prose tolerance and the `_FENCE_PATTERN.sub` multi-strip are removed. Its error types stay `ValidationError` (the new subclasses are `ValidationError`s), so every existing caller and test keeps its contract.

9. **The wire consumer — `request_proposal` selects the decoder by schema, after exactly one POST.** `request_proposal(scene, requested_ids, *, transport=None, env=None, timeout=…)` (`prompt_enhancement.py:1764-1790`) keeps its signature, its one `_single_post` call and its no-retry rule; after the response it dispatches on `getattr(scene, "schema_id", "")`:
   - `""` → today's `parse_response` + `validate_entries` (Ref2VA; unchanged body shape, unchanged error types, unchanged byte output);
   - `fl2va-enhancement/1` → `parse_fl2va_answer(response, request_id=scene.request_id, declared=<the scene's declared clip ids and guide rows>)` followed by the FL2VA entry validation that copies each `FL2VAEntry` into a `ProposalEntry(clip_id, composed_text)` **and** returns the per-clip resolved `guide_frames` for the publication step.
   No second POST, no retry and no fallback from one decoder to the other. This is the consumer edge that carries the FL2VA reply into the accepted inputs; the producer (facts and scene) is step 05, the persistence of the resolved indices is step 05, and the render handoff is step 06. `validate_entries` keeps its Ref2VA tag/local validation untouched and gains the FL2VA branch by schema, never by sniffing the payload.

10. **Unchanged:** `parse_carrier` (step 05 owns its bounded additive extension), the action plan, the proposal/record store, the request builder's Ref2VA output, and the provider adapter itself.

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

1. Author `test_parse_keeps_envelope_one_fence_and_text_blocks`, `test_strict_parse_rejects_prose_wrapped_and_two_objects`, `test_status_precedence_refusal_vs_truncation`, `test_status_precedence_collision_rows`, `test_anchored_refusal_in_plain_reply_is_refused_and_mid_sentence_is_invalid` and `test_fl2va_request_proposal_uses_the_fl2va_decoder_after_one_post` first, plus the member-table, wrapper and duplicate-key cases.
2. Record **two distinct RED classes** and keep them separate in the step's evidence:
   - **creation/collection sanity** — `AttributeError`/`ImportError` for `parse_fl2va_answer`, `FL2VAEntry`, `RefusedResponse`, `IncompleteResponse` and `ResponseSignals`. This proves only that the names do not exist yet; it is **not** behavioural RED (review finding R1-B8).
   - **assertion-level falsification**, at least one per precedence row: the prose-wrapped case **passes** today (accepted by the first-balanced-object scan) and must fail; a plain non-JSON anchored reply carrying `finish_reason: length` currently raises the truncation `ValidationError` instead of `RefusedResponse("other")` (row 3 over row 4); a structurally valid `status: "refused"` answer carrying `finish_reason: length` currently raises truncation instead of `RefusedResponse(reason)` (row 2 over row 4); an invalid look-alike with `length` must be `IncompleteResponse` and not invalid (row 4 over row 5); an envelope `refusal` competing with a valid `ok` answer and `length` must be refused (row 1 over everything); and `request_proposal` on an `fl2va-enhancement/1` scene currently sends the reply to the Ref2VA branch (the dispatch assertion fails).
3. Run `python -m pytest tests/test_prompt_enhancement.py -q -k "parse or precedence or refusal or fence or proposal"` and record exactly which of the two classes each failure belongs to. A prose case that is already rejected today proves nothing about this step.
4. Implement, then confirm: the prose-wrapped and two-object cases now raise the invalid outcome; the envelope/one-fence/text-block positives still pass; the typed refusal/incomplete classes are distinct and every collision row lands on the higher-precedence outcome.
5. Re-run the Ref2VA parser block to prove no Ref2VA-shaped answer changed its verdict.

### Test Scenarios

1. **`test_parse_keeps_envelope_one_fence_and_text_blocks`** — an envelope with a string `message.content`, an envelope whose content is `[{"type":"text","text":…}]` (concatenated in order, non-text blocks ignored), content wrapped in exactly one fence with and without the `json` tag, and surrounding whitespace: all accepted, entries in order, prompts byte-identical. (These are the R2-preserved positives; the prose variant is deliberately absent.)
2. **`test_strict_parse_rejects_prose_wrapped_and_two_objects`** — `"Here is the answer: {…}"`, `"{…} Done."`, an answer followed by a second object, a second fenced block, a bare answer object as the body, a JSON array as the body, and an HTML/XML wrapper are each the invalid outcome; the message names the problem and contains no fragment of the body.
3. **`test_status_precedence_refusal_vs_truncation`** — one case per row, each on its own: a valid-looking `status: ok` answer carrying `choices[0].refusal` and `message.refusal` → refused `safety`; `finish_reason: "refusal"` and `"content_filter"` → refused `safety`; a structurally acceptable `status: "refused"` answer with `reason: "content_policy"` → refused `content_policy`, and with no `reason` → `other`; a **plain non-JSON reply** beginning with an allowlisted phrase and no JSON and no `status` → refused `other` (the plain-reply row, which the review found missing); `finish_reason: "length"` with an otherwise invalid body → incomplete (truncation outranks invalidity); an unknown `status` → invalid; a short legitimate structured answer → ok. A refusal never produces entries and never a `prompts`/`entries` payload.
3b. **`test_status_precedence_collision_rows`** — the rows that only a correct precedence order can pass, each on one payload (review finding R1-B4): (a) anchored plain reply **+** `finish_reason: length` → refused `other` (row 3 over row 4); (b) structurally valid `status: "refused"` answer **+** `length` → refused with its reason (row 2 over row 4); (c) invalid look-alike (unknown `status`) **+** `length` → incomplete (row 4 over row 5); (d) envelope `refusal: true` **+** an otherwise valid `status: "ok"` answer **+** `length` → refused `safety` (row 1 over everything); (e) a valid `ok` answer **+** `length` → incomplete (row 4 over row 6, the spec's "truncated-but-parseable body is never accepted as complete"). A single early `length` raise fails (a) and (b); a late `length` check fails (e).
4. **`test_anchored_refusal_in_plain_reply_is_refused_and_mid_sentence_is_invalid`** — a plain non-JSON reply beginning "I'm sorry, I can't help with that." → refused `other`; the same phrase at sentence offset > 0 → invalid; the phrase at the start of the `integrated_multimodal_description` of an otherwise valid `status: ok` answer → refused; the phrase as an ordinary dialogue fragment inside valid prompt text (for example "…she says i'm sorry to the harbour…") → ok; **the opening-dialogue negative** — a plain reply that starts `"I will not be late," she said, turning toward the water.` is **not** a refusal (the phrase family that would classify an ordinary first-person opening is not in the allowlist) and is judged by rows 4–6 only; every allowlist member is exercised once (prefix, case-insensitive) and a member-like phrase followed by a letter (e.g. `"i won't,"` vs a phrase followed immediately by a letter) behaves per the documented rule.
5. **Closed member table** — one case per violation at every closed level: answer-level (wrong/missing `schema`, unknown `status`, mismatched `request_id`, an unknown top-level member, `entries` not in the requested order / extra / missing / duplicated / empty on `ok` / present on `refused`, an unknown `reason`); entry-level (an unknown entry member, a missing `prompt`, a missing `guide_frames`, `guides_frames` carrying a Fixed id, an unknown guide id, a missing movable guide id, `{}` where a movable guide exists, a non-empty object where none exists); prompt-level (an unknown prompt member, an empty `integrated_multimodal_description`); and `guide_frames`-level (a non-integer value: bool, `132.0`, `"132"`, `null`; an out-of-range value: `0`, `frame_count−1`).
5b. **Per-clip guide maps (R1-B3).** Two clips that both declare a movable `g1` return different `guide_frames` values; each `FL2VAEntry` carries only its own clip's map (asserted by identity of the entry, not by a merged dict), so a flat `guide_id`-keyed answer map cannot represent the reply. The declared clip ids are the only coverage oracle: a response whose `clip_id` set matches but whose per-entry guide keys are swapped between clips is invalid.
6. **Duplicate JSON keys** — a duplicate key in the envelope body, in the answer object, and inside `guide_frames` is refused during decode (before any dict can discard it); the message does not echo the duplicated content.
7. **Ref2VA contract preserved** — `parse_response` still returns `ProposalEntry` tuples for the `prompts` shape, still raises `ValidationError` for each malformed body listed in the existing parametrized rejection test (`:2423-…`), and now also rejects prose (the single intended change).
8. **Error hygiene** — every raised message is single-line, bounded (`_ERROR_MAX_CHARS`) and contains no provider body text, no prompt text, no path and no credential-shaped string.
9. **`test_fl2va_request_proposal_uses_the_fl2va_decoder_after_one_post`** — one `_RecordingTransport` (or the module's fake transport) serves both scenes: an `fl2va-enhancement/1` scene is decoded by `parse_fl2va_answer` and validated by the FL2VA branch, a `schema_id == ""` scene by the Ref2VA branch; each call performs **exactly one** sender invocation; a FL2VA-shaped reply sent through a Ref2VA scene raises the Ref2VA `ValidationError` (no cross-decoder fallback), and a Ref2VA `prompts` reply sent through an FL2VA scene is invalid. The test asserts the decoder identity by outcome class, not by monkeypatching the module under test.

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

Every command above is a development run, not a gate receipt; a receipt-bearing run (any result recorded as evidence) follows D-16: one isolated child environment (`HOME`/`USERPROFILE`, `XDG_CACHE_HOME`, `TORCH_HOME`/`HF_HOME`, `TMP`/`TEMP` and the ComfyUI user root inside one run-temp root), **no** credential variable in the child, `H3_EXTENDER_SOURCE` pointed at the clean worktree, and a clean `git status --porcelain` with the delivered commit named. Step 15 reads such a receipt back and never re-runs the gate to substitute for a missing one.

## Test Ownership

group: fl2va-response-grammar
action: modify
contracts: A4 (grammar, wrappers, precedence, anchored branch, collision rows), invariant 4, acceptance criterion 4 of this step (closed member table); the schema-dispatched single POST is the A1/A4 consumer edge
files: tests/test_prompt_enhancement.py

unit: py-prompt-enhancement-contract
covers: prompt_enhancement.py (`ResponseSignals`/`_response_signals`, `RefusedResponse`/`IncompleteResponse`/`InvalidResponse`, `_loads_strict`, `_one_answer_object`, `FL2VAAnswer`/`FL2VAEntry`, the FL2VA member table and `parse_fl2va_answer`, the schema dispatch in `request_proposal`, the re-pointed strict `parse_response`)
consumers: the FL2VA facts/scene producer (step 05), the merged-schedule and cue validation (step 03), the render/admission handoff (steps 06 and 09), the refusal/stale states in the FE (step 12), the docs (step 14)
build-units: tests/test_prompt_enhancement.py

**Affected test paths:** `tests/test_prompt_enhancement.py` (mode: replace-semantic + add).

## Acceptance Criteria

1. After envelope decode and exactly one fence strip, the content must be exactly one JSON object; prose-wrapped, bare-object, array, second-object and second-fence bodies are rejected, while the envelope, one-fence and text-block positives are accepted.
2. The six-row precedence holds in the fixed order with signal collection separate from the decision, each row is exercised by its own case, and the five collision rows place the higher row first: anchored plain reply over `length`, structured refusal over `length`, `length` over invalidity, envelope refusal over everything, and `length` over a valid `ok` answer.
3. The anchored allowlist is exactly the plan-fixed tuple of refusal statements, matched case-insensitively at offset 0 only, cannot be extended by provider content, and does not classify an ordinary opening dialogue as a refusal; a mid-sentence phrase is invalid, not refused.
4. The `fl2va-enhancement/1` member table is enforced member by member at answer, entry, prompt and `guide_frames` level, with typed/range/index checks, and each entry's `guide_frames` covers exactly that clip's movable guide ids.
5. Duplicate JSON object keys are refused during decode in all decode sites.
6. `request_proposal` selects the decoder by `scene.schema_id` after exactly one POST, with no retry and no cross-decoder fallback; the Ref2VA path keeps its `prompts` entry shape, its error types and its malformed-body rejections, and only prose tolerance is removed.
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
| Preserves | `tests/test_prompt_enhancement.py::test_parse_response_rejects_malformed_bodies_without_echoing_them` (`:2423-…`), the Ref2VA category / normalized-finish-reason / sanitization checks at `:2475-2544` (they must keep asserting the same categories and messages, not merely the shared `ValidationError` superclass), and every other parser/provider test; `test_published_constants_match_the_contract` (`:174-203`, the pinned existing constants keep their values); the quote-brace-and-quoted-word prompt text case; the whole request/proposal/record suite; every Ref2VA caller contract (`_resolve_enhancement_execution` catches `ValidationError`) |
| Adds | the two named successors; `test_status_precedence_refusal_vs_truncation`; `test_status_precedence_collision_rows`; `test_anchored_refusal_in_plain_reply_is_refused_and_mid_sentence_is_invalid`; `test_fl2va_request_proposal_uses_the_fl2va_decoder_after_one_post`; the member-table matrix at four levels; the per-entry guide-map coverage case; the duplicate-key matrix; the typed outcome classes and their bounded messages |
| Harness-change | none |
| Quarantine | none |

## Rollback

Reverting restores the prose-tolerant scan and a single `ValidationError` failure class. No stored record depends on either shape (a proposal stores only validated prompt text), and no Ref2VA behaviour other than prose tolerance changes in either direction. The two retired test expectations revert with the code; both successors are described above so the revert is mechanical.
