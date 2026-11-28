# Step 02 — Carrier grammar, the storable proposal transaction and provider-truncation rejection

## Step metadata

- Plan step: 2 (id `CA02-02`)
- Wave: 1
- Complexity: `expert`
- Touches: `prompt_enhancement.py`, `tests/test_prompt_enhancement.py`
- Depends on: none
- Dependency reason: —

## Objective

Give the existing proposal module the pure pieces the new transaction needs — a closed-set parser/validator for the one-shot `enhancement_approval` carrier envelope, a publication path that only replaces the stored record when the record it was derived from is still the stored one, one-clip replacement that leaves every other entry byte-identical — and the provider-response rule the spec requires: reject an explicit truncation or refusal instead of presenting it as full text.

## Implementation Details

### File: prompt_enhancement.py (modify)

Items 1–4 are pure or store-local: no provider call, no transport, no environment read, no new dependency. Item 5 touches the response parser only.

1. **Carrier envelope grammar (closed set).** New module constants and one public function:
   - `CARRIER_KINDS = ("prepare", "regenerate", "auto")`; `MAX_CARRIER_CHARS` (a small bound, e.g. 4096); `MAX_CARRIER_TOKEN_CHARS` (e.g. 128); `MAX_CARRIER_SCOPE_CHARS` (e.g. 256); `SCOPE_ALL = "all"`.
   - `parse_carrier(value) -> Mapping[str, str]` returning one of exactly four shapes, matching the approved grammar in the spec's Integration Pattern:
     - `{"kind": "empty"}` when the value is empty/whitespace — an ordinary cacheable submission (Manual ordinary Queue, and Off);
     - `{"kind": "approval", "identity": <digest>}` when the value is a proposal identity — the value shape `_is_digest` already accepts (`prompt_enhancement.py:227-232`) and the approval path already compares (`prompt_enhancement.py:448-464`);
     - `{"kind": "auto", "token": <token>}` for a JSON object `{"kind": "auto", "token": ...}` — one token per deliberate Automatic Run;
     - `{"kind": "prepare"|"regenerate", "scope": <"all"|clip id>, "nonce": <nonce>}` for a JSON object with exactly those three members — the Manual prompt-only action.
   - Refusals: any other non-empty value raises `ConfigurationError("carrier", <bounded message>)` — an unrecognised `kind`, a missing/blank `token`/`nonce`, a non-string member, a member outside that kind's closed member set, an over-long value, or text that is neither a digest nor a JSON object. Messages are bounded and never echo the value (`_bounded_error_text`, `prompt_enhancement.py:89-96`); a credential is never read because the function reads no environment at all.
   - `parse_carrier` must be usable from the Extender's lazy hook, so it must not raise on JSON-decodable but semantically unknown input other than through the typed `ConfigurationError` above.

2. **Scope routing (pure).** `action_plan(record, *, base_fingerprint, eligible, action) -> Mapping[str, Any]`:
   - Input `action` is the parsed carrier (`{"kind": "prepare"|"regenerate", "scope": ..., "nonce": ...}`).
   - `prepare`: coverage completion over the current record — reuse (no request, no write), supplement (request the uncovered ids only), or full (request every eligible id). This is exactly the existing `resolve_proposal` verdict (`prompt_enhancement.py:525-539`) plus the existing zero-call rule `request_required` (`:542-551`).
   - `regenerate` + `scope == "all"`: request **every** eligible id in one call; the whole eligible set is published together.
   - `regenerate` + `scope == <clip id>`: only legal when the current record is current and covers that id (`resolve_proposal` verdict `"reuse"`); the request is exactly `(clip_id,)` and the write is a one-entry replacement. Otherwise raise `ValidationError("coverage", <bounded message>)` with zero provider calls (nothing is requested for a proposal the user is not looking at).
   - A validated clip is never a regeneration target: `eligible_clip_ids` (`:370-380`) already excludes validated clips, and an out-of-set target is refused rather than silently dropped.
   - Return shape: `{"requested_ids": tuple, "write": "none"|"full"|"merge"|"replace", "replace_clip_id": <id|None>, "expected_identity": <identity|None>}`.
   - Unchanged: `resolve_proposal`, `merge_coverage` (`:428-447`), `request_required`, `approval_matches`.

3. **One-entry replacement (pure).** `replace_entry(proposal, clip_id, prompt) -> Proposal`:
   - returns a new frozen `Proposal` (`prompt_enhancement.py:179-193`) with the same `schema_version`, `base_fingerprint` and `components`, the same entry order, the one target entry replaced, and every other entry **byte-identical**;
   - recomputes `identity` with the existing `proposal_identity` (`:381-391`) so the previous identity can never start a generation;
   - refuses with `ValidationError` when the clip is not covered by the proposal, when the prompt is empty after strip, or when it exceeds the existing output bound `MAX_OUTPUT_PROMPT_CHARS` (`prompt_enhancement.py:756`, the same bound `validate_entries` enforces at `:1452-1457`);
   - never mutates its argument and never touches disk.

4. **Compare-and-swap publication (store).** `publish_proposal(cache_root, owner, proposal, *, expected_identity) -> bool`:
   - reads the current record with the existing `read_proposal` (`:624-703`) and writes **only** when the current record's identity equals `expected_identity` (and `expected_identity is None` means "no record was current"); the write itself reuses the existing atomic writer `write_proposal` (`:706-738`) with its `PROPOSAL_MAX_BYTES` cap (`:50`) and its newest-wins ring `PROPOSAL_KEEP` (`:49`, rotation at `:593-622`);
   - a mismatch returns `False` **without writing anything** — no temp file, no ring rotation, no partial record; the caller re-resolves and may retry once, after which a second mismatch raises `EnhancementError("write", <bounded message>)`;
   - the stored record format is unchanged, so records written by the current code stay readable and recomputable (`:690-703`).

5. **Explicit provider truncation and refusal are rejected (R1-B3).** `_response_content` (`prompt_enhancement.py:1259-1287`) currently reads `choices[0].message.content` and never inspects `finish_reason` (P-spec-05; spec Render bullet "reject an explicit provider truncation completion rather than presenting it as full"; AC2 "explicitly truncated"). Change it to decide **before** any content extraction:
   - a named closed set `TRUNCATING_FINISH_REASONS = ("length", "content_filter", "refusal")`; when `choices[0]["finish_reason"]` is a string whose lowercased/stripped value is in that set → raise `ValidationError("response", <bounded message naming the finish reason>)` derived through `_bounded_error_text`, and never return the body text;
   - an explicit refusal field — `choices[0]["message"]["refusal"]` (or `choices[0]["refusal"]`) that is a non-empty string or `True` — raises `ValidationError("response", <bounded refusal message>)` even when content text is present, so a partial or refused body can never be validated as a complete set;
   - an absent, `null` or unknown `finish_reason` (for example `"stop"`) keeps today's behaviour exactly: extract the content and parse as before. Absence is not truncation — a provider that omits the field must not be refused, which is the compatibility half of AC2;
   - the rejection happens before `_first_json_object`/parsing, so a truncated-but-parseable JSON body is refused as truncated rather than accepted as full text; the raised error's message is bounded and never echoes the provider body;
   - everything else in `prompt_enhancement.py:751-1505` stays unchanged (request building, entry validation, the provider adapter). The previous "this range is untouched" declaration is corrected here: `_response_content` is the only line range inside it that this step edits.

### File: tests/test_prompt_enhancement.py (modify)

Extend the existing contract module. Its fixtures (`_scene`, `_base`, `_digests`, `_proposal`, `_record_path`, `_write_proposal_and_read`) are reused as-is; the module already asserts that the pure surface reads no environment (`tests/test_prompt_enhancement.py:1285-1317`) and creates no files (`:1229-1247`).

## Files to Create/Modify

| File | Action |
|---|---|
| `prompt_enhancement.py` | modify |
| `tests/test_prompt_enhancement.py` | modify |

## Unit Test Requirements

Test type: `unit`; speed `fast`; determinism `deterministic`; no markers. Pure functions and a temporary `tmp_path` cache root; no network, no host, no GPU.

### Test Scenarios

1. **Grammar acceptance.** Empty and whitespace-only → `{"kind": "empty"}`; a 64-hex digest → `{"kind": "approval", "identity": <same>}`; `{"kind":"auto","token":"t-1"}` → `auto` with that token; `{"kind":"prepare","scope":"all","nonce":"n-1"}` and `{"kind":"regenerate","scope":"clip_2","nonce":"n-2"}` → the typed action shapes carrying the same scope and nonce value.
2. **Grammar refusal (closed set).** For each of: unknown `kind`; `auto` without `token`; `auto` with an extra member; blank/whitespace `token`; `prepare` without `nonce`; `regenerate` with a numeric `scope`; an over-long value; free text that is neither digest nor JSON; a JSON array — `ConfigurationError` is raised with category `carrier`, a bounded message that does not contain the offending value, and zero file writes and zero environment reads (monkeypatch the environment lookup to a mapping that raises on access, as `:1285` does for the pure surface).
3. **One-clip replacement.** Replacing clip B leaves A/C entries byte-identical and in order, keeps `base_fingerprint`/`components`, and changes `identity`; the replacement round-trips through `write_proposal`/`read_proposal` and its recomputed identity still verifies; an unknown clip, an empty prompt and an over-bound prompt are refused with no write.
4. **Compare-and-swap.** With a stored record R: publishing a proposal derived from R writes and the new record reads back; publishing with a stale `expected_identity` returns `False`, leaves R byte-identical on disk, leaves no `.tmp` residue and does not rotate the ring; `expected_identity=None` publishes only when no record exists; two consecutive stale attempts on the same base surface the bounded `EnhancementError`; a hostile/oversized proposal still fails without residue (existing behaviour at `:1125-1179` preserved).
5. **Scope routing table.** For a current complete record: `prepare` → no request and `"write": "none"`; with one newly eligible clip → `supplement` requesting exactly it; after a base edit or with no record → `full` requesting every eligible id. `regenerate`/`"all"` → every eligible id in one request. `regenerate`/`<clip>` on a complete current record → exactly that id with `"replace"`. `regenerate`/`<clip>` with no current record, a stale record, or a validated/uncovered target → refused with zero requested ids.
6. **Truncation and refusal are rejected before parsing (R1-B3).** A response whose `finish_reason` is `"length"` **and whose content is a complete, valid entries JSON object** raises `ValidationError` with category `response`, a bounded message naming the finish reason, and no entries produced (this is the "successor-grade" oracle: a weaker malformed-body test would pass even without the check). `"content_filter"` and `"refusal"` behave the same. A `message.refusal` set on an otherwise valid body raises the same way. A normal completion (`finish_reason: "stop"`), an absent `finish_reason`, and a missing `finish_reason` key are all parsed exactly as today. The error message never contains the provider body.
7. **No seed, no prompt text in identity.** The proposal identity never includes a clip seed (already asserted for the base fingerprint at `:285-299`) and the new functions add no seed member; replacing one entry does not alter any other entry's text.

### Dependencies to Mock

- `tmp_path` cache roots only; the existing recording transport is not used by this step's surface.
- No environment, no network, no host.

### Run Command

```
python -m pytest tests --confcutdir tests -p no:cacheprovider -q --tb=short -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal
python -m pytest tests -m "veryslow and not quarantine" -q
```

## Test Ownership

group: prompt-enhancement-contract
action: modify
contracts: AC1 (one-clip and regenerate-all publication semantics), AC2 (no partial publish; explicit truncation/refusal rejected), AC3 (carrier refusal with zero calls)
files: tests/test_prompt_enhancement.py

unit: py-prompt-enhancement-contract
covers: prompt_enhancement.py (closed carrier grammar and its named refusal, scope routing for prepare/regenerate, one-entry replacement that preserves peer bytes, compare-and-swap publication over the bounded record ring, `_response_content` truncation/refusal rejection before content extraction)
consumers: the Extender's enabled branch (step 03), the frontend envelope writers (step 05), the docs (step 08)
build-units: tests/test_prompt_enhancement.py

**Affected test paths:** `tests/test_prompt_enhancement.py` (mode: amend + add).

## Acceptance Criteria

1. `parse_carrier` accepts exactly the four approved forms and refuses every other non-empty value as a named configuration error with a bounded message, without reading the environment or writing a file.
2. `action_plan` routes prepare (coverage completion) and regenerate (one clip or all) with the zero-call rule intact, and refuses a one-clip regeneration that the current record cannot support.
3. `replace_entry` returns a new immutable proposal in which only the target entry changes, with a new identity.
4. `publish_proposal` writes only when the stored record still matches the base it was derived from, and a mismatch leaves the stored bytes untouched with no residue.
5. An explicitly truncated or refused provider completion is rejected as a named response validation error before content extraction, including when its body would parse as a complete entries object; a normal or finish-reason-less completion is unaffected.
6. The stored record format is unchanged and every existing record still reads back with a verified identity.
7. The Python suite is green with zero failures and zero collection errors.

## Premise references

P-spec-01, P-spec-05, P-spec-08, P-spec-11.

## Boundary declaration

Durable/stateful boundary: the bounded on-disk proposal record (`<cache_root>/prompt_enhancement/<owner>.json` plus its newest-wins ring) — this step changes **when** a write is allowed (compare-and-swap) and adds one-entry replacement, but not the record schema. Everything else in the step is a pure function over values: no network, no environment read, no cache-root creation outside the record directory. The response rule adds no state; it only refuses a truncated or refused completion before anything is published.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | `tests/test_prompt_enhancement.py::test_published_constants_match_the_contract` (`:174-199`) — mechanical: the pinned constant list gains the new carrier constants (and `TRUNCATING_FINISH_REASONS`) with their values; the semantic intent (the module publishes exactly the contract's constants) stays valid |
| Replaces | none |
| Preserves | every other item in `tests/test_prompt_enhancement.py` — base-fingerprint behaviour (`:271-372`), approval matching and stale categories (`:613-886`), coverage merge (`:587-612`), record round-trip/hostile-input/ring tests (`:1011-1247`), the pure-surface no-environment test (`:1285-1317`) and the whole provider adapter/validation block (`:1318-2131`), including its existing normal-completion parsing cases |
| Adds | carrier grammar acceptance and closed-set refusal (including the no-environment, no-write properties); one-entry replacement byte-preservation and bound; compare-and-swap publication (match, mismatch, no-residue, retry bound, ring preserved); scope routing table for prepare/regenerate including the refusal cases; explicit-truncation/refusal rejection with a valid-JSON truncated body, the refusal field, and the normal/absent-finish-reason compatibility cases |
| Harness-change | none |
| Quarantine | none |

## Rollback

No user-visible surface changes in this step: nothing calls the new functions yet. Reverting removes only unused API and leaves the on-disk record format and every existing record readable. The truncation rule reverts to today's content-only extraction, which would again accept a truncated-but-parseable body as full text; no stored record depends on either behaviour. If a later step must be rolled back after wiring, the record format needs no migration either way.
