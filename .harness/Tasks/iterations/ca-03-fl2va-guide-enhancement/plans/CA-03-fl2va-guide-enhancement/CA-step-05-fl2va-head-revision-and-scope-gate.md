# Step 05 — Owner-scoped FL2VA head, the working-state declaration channel, and enablement

## Step metadata

- Plan step: 5 (id `CA03-05`)
- Wave: 2 (backend integration)
- Complexity: `frontier`
- Touches: `prompt_enhancement.py`, `extender.py`, `tests/test_fl2va_record_head.py`, `tests/test_prompt_enhancement_flow.py`, `tests/test_prompt_regeneration_flow.py`
- Depends on: step 03
- Dependency reason: `behavior+resource` — consumes the FL2VA request/row/schedule contract (steps 01-03) and serializes on `prompt_enhancement.py`
- Parallel: none (level A of wave 2)

## Objective

Give FL2VA one owner-scoped authority over publication and admission — a distinct versioned record holding `{head_revision, record identity, approval generation, action state}`, advanced by the backend only, with a zero-provider-call arrival channel for browser-side edits — and admit FL2VA in the enhancement scope gate while still refusing the five unsupported inputs before any credential read.

## Implementation Details

### File: prompt_enhancement.py (modify)

1. **Constants (additive).** `FL2VA_RECORD_SCHEMA = 1`; `FL2VA_RECORD_SUFFIX = ".fl2va.json"`; `FL2VA_RECORD_KEEP = 2` (newest-wins ring, like `PROPOSAL_KEEP`); `FL2VA_RECORD_MAX_BYTES = 2_000_000`; `FL2VA_ACTION_STATES = ("idle", "preparing", "ready", "generating", "applied", "interrupted", "stale")` — the persisted subset of the closed `planState` set (the FE-only/view-derived members are not persisted); `FL2VA_PLAN_STATES = ("idle", "preparing", "ready", "refused", "invalid", "generating", "applied", "interrupted", "stale", "resuming")` (the closed ten-member set the typed contract declares); `FL2VA_AUTOMATIC_PLAN_STATES = tuple(f"automatic-{name}" for name in ("preparing", "refused", "invalid", "generating", "applied", "interrupted", "idle", "stale", "resuming"))` — exactly nine members and **no** `automatic-ready`; `MAX_PROCESSED_REQUEST_IDS = 8`.

2. **Record model (frozen dataclasses).**
   - `Fl2vaGuideEntry(guide_id, frame_asset, authored_frame_idx, timing_mode)` — the immutable per-guide entry member of an accepted proposal.
   - `Fl2vaEntry(clip_id, prompt, guides: tuple[Fl2vaGuideEntry, ...], frame_count: int)`.
   - `Fl2vaRecord(schema, mode, schema_id, head_revision, record_identity, approval_generation, action_state, fingerprint, coverage: tuple[str, ...], entries: tuple[Fl2vaEntry, ...], applied: Mapping[str, Mapping[str, Mapping[str, Any]]], snapshot: Mapping | None, processed_request_ids: tuple[str, ...])`.
     `applied` is `clip_id -> {guide_id -> {"image_id": str, "frame_idx": int}}`; it is written only by step 07's commit path and is empty here. `snapshot` is `None` until step 09. `processed_request_ids` is the bounded replay set (newest last, at most `MAX_PROCESSED_REQUEST_IDS`).

3. **Record store (same owner-scoped directory as the Ref2VA proposal, a distinct file).**
   - `fl2va_record_path(cache_root, owner)` → `<cache_root>/prompt_enhancement/<owner-stem>.fl2va.json` using the existing `record_stem` sanitizer and `proposal_root`.
   - `read_fl2va_record(cache_root, owner) -> Fl2vaRecord | None` — tolerant reader: an unreadable, oversized, wrong-schema, non-mapping or non-round-tripping payload returns `None` (never raises, never repairs into a plausible record).
   - `write_fl2va_record(cache_root, owner, record) -> Fl2vaRecord` — one atomic write (temp file in the same directory + `os.replace`) under `FL2VA_RECORD_MAX_BYTES`, rotating the newest-wins ring exactly once per write; no partial file, no residue on failure.
   - The Ref2VA proposal file, its reader/writer and its ring are **not** touched, and the two stores never read each other (an FL2VA approval can never admit a Ref2VA render or vice versa).
   - Determinism: the payload carries no timestamp and no digest of a runtime value, so an unchanged record serializes byte-identically (the tests depend on this).

4. **Pure head transitions.**
   - `fl2va_input_fingerprint(*, mode, brief, system_prompt, model, clip_ids, timing, anchors, guide_rows) -> str` — the **one** authored-input fingerprint recipe: sha256 over the canonical JSON (`sort_keys`, compact separators, ASCII) of a versioned mapping `{"v": 1, "mode", "brief", "system_prompt", "model", "clip_ids", "timing": {clip_id: {"frame_count", "fps"}}, "anchors": {clip_id: {"first", "last"}}, "guides": {clip_id: [[guide_id, frame_asset, authored_frame_idx, timing_mode], …]}}`. It excludes seeds, validation/lock state, generated prompts, the proposal identity, the approval generation and every render/cache transient, so a reformat that changes no authored value cannot advance the head. The function is the single owner of the recipe: step 05's payload exposes the current value, the FE mirrors the same canonical recipe in step 12, and one cross-module parity vector is asserted so the two can never drift silently (a client/server fingerprint mismatch would otherwise advance the head on every arrival).
   - `fl2va_record_identity(*, schema, mode, schema_id, head_revision, fingerprint, coverage, entries) -> str` — sha256 over the canonical JSON of exactly those members.
   - `advance_fl2va_head(record, *, mode, schema_id, fingerprint, coverage, action_state) -> Fl2vaRecord` — returns a **new** record with `head_revision + 1`, a recomputed `record_identity`, the given `action_state`, and every entry/applied/snapshot member carried over; when `fingerprint` equals the record's, it returns the record byte-identically (callers compare identity to decide "no write").
   - `fl2va_submission_verdict(record, *, carried_revision, fingerprint) -> Mapping` — the content-plus-revision admission table, pure and total:
     - carried revision equals the head and the fingerprint equals the head's → `{"kind": "admit", "advance": False}` (current in content, no new revision);
     - carried revision equals the head and the fingerprint differs → `{"kind": "admit", "advance": True}` (that arrival advances the head first, then the submission is evaluated against the advanced head);
     - carried revision behind the head and the fingerprint differs → `{"kind": "stale", "reason": "revision"}`;
     - carried revision behind the head and the fingerprint equals the head's → `{"kind": "admit", "advance": False}` (identical fingerprint is current in content — Prepare → authored edit → Prepare stays valid);
     - carried revision ahead of the head → `{"kind": "stale", "reason": "ahead", "reread": True}`;
     - a missing/invalid carried revision → `{"kind": "stale", "reason": "revision"}`.
   - `fl2va_request_is_replay(record, request_id) -> bool` and `fl2va_record_processed(record, request_id) -> Fl2vaRecord` — the replay refusal is separate from the revision refusal and appends to the bounded set.
   - `fl2va_next_approval_generation(record) -> int` — `approval_generation + 1`; monotonic, never reused, advanced only by an accepted publication (step 09 calls it).

5. **Unchanged:** `parse_carrier`, the action plan, the Ref2VA proposal store, `read_proposal`/`write_proposal`, `proposal_identity`, the request builders.

### File: extender.py (modify)

6. **The scope gate (`_enhancement_scope_error`).** Signature gains three keyword arguments with safe defaults so every existing caller and test keeps working: `first_source=None`, `latent_refine=False`, `continue_existing_video=False`. Behaviour:
   - Off (`mode == "off"`) still returns `None` first — Off keeps today's behaviour for every combination, including Off + FL2VA.
   - The unconditional FL2VA refusal at `extender.py:5203-5204` is **removed**.
   - The refusal order (each message names the offending combination and the supported one, and never a key, prompt, path or digest): (1) any clip with `first_source == "previous_clip"` → `Current: a Previous-clip First frame.`; (2) `continue_existing_video` → `Current: Continue existing video.`; (3) `prompt_pack_connected` → `Current: a Prompt Pack is connected.`; (4) `latent_refine` → `Current: Latent Refine is active.`; (5) `str(run_mode) != "full_batch"` → `Current: run_mode=<value>.`; (6) **only for a non-FL2VA generation mode**, `bool(motion_context)` → `Current: MOTION: ON.` — a dormant `motion_context` (either value) is inert for FL2VA and no check may reject it.
   - The function stays pure and side-effect free (it reads only widget/derived values), so it is still callable before any credential read.

7. **The call site.** `_extend_enhanced` passes the three new facts: `first_source` computed from the clip list (any clip whose `first_source` is `previous_clip`), `latent_refine=bool(refine_enabled)`, `continue_existing_video=continue_existing_video is not None`. The gate stays the first statement of the enabled branch, before the carrier parse, the record read and the credential read.

8. **The working-state declaration channel.** Add exactly one POST handler, `h3_extender_enhancement_state`, registered at `/h3_extender/enhancement/state` **inside the existing internal `/h3_extender` route block** (`extender.py:8697-9114`) — see D-3 in the plan index. Contract:
   - request body: `{"owner": str, "project": str, "fingerprint": str, "revision": int, "action_state": str}` (bounded sizes, no prompt text, no path, no credential);
   - accepted only from that owner/project (the route's own request identity), refused as a bounded 4xx otherwise;
   - validates the fingerprint shape and the action-state vocabulary; an unknown value is refused, never coerced;
   - advances the head by exactly one atomic record write when the fingerprint differs; an unchanged fingerprint writes **nothing**;
   - performs zero provider calls and never touches a submission carrier;
   - response: `{"head_revision", "approval_generation", "plan_state", "changed": bool}` — read-only values the browser re-reads.
   - **Total arrival order per owner:** one module-level per-owner `asyncio.Lock` (a bounded dict, evicted oldest-first) serializes declarations, submissions and terminal results for one owner, so nothing is evaluated before the declaration that precedes it.

9. **Unchanged:** `_extend_fl2va` (the Off FL2VA path), `_run_ref2va_independent`, the both-Off dispatch order at `7559-7661`, the lazy hook (`check_lazy_status`, `6806-6810`), `_enhancement_payload` and the render/blocked result shapes (their typed members are extended in step 09), and every route that already exists.

### Files: the tests

- `tests/test_fl2va_record_head.py` (create): the record store, the pure head transitions, the arrival channel and the admission table.
- `tests/test_prompt_enhancement_flow.py` (modify): the `SCOPE_CASES` per-consumer split (R1) and `test_unsupported_fl2va_inputs_spend_nothing`.
- `tests/test_prompt_regeneration_flow.py` (modify): the same `SCOPE_CASES` split for `test_the_scope_gate_wins_over_every_carrier` (`:2040`).

## Files to Create/Modify

| File | Action |
|---|---|
| `prompt_enhancement.py` | modify |
| `extender.py` | modify |
| `tests/test_fl2va_record_head.py` | create |
| `tests/test_prompt_enhancement_flow.py` | modify |
| `tests/test_prompt_regeneration_flow.py` | modify |

## Unit Test Requirements

Categorization: TestType `unit` for the pure record/head transition tests and the scope-gate tests; `integration` for the route-level arrival test (the real record store plus the real handler, with the provider transport doubled); Speed `fast`; Determinism `deterministic`; `tmp_path` cache roots only; no quarantine.

### RED first (required before any implementation)

1. Author `tests/test_fl2va_record_head.py` and the two scope-gate expectations first.
2. Run `python -m pytest tests/test_fl2va_record_head.py -q` and record RED: the module names do not exist.
3. Run `python -m pytest tests/test_prompt_enhancement_flow.py -q -k "scope"` and record RED for the two new FL2VA cases: `test_unsupported_fl2va_inputs_spend_nothing` currently gets a FL2VA **scope refusal** for every case (FL2VA is refused unconditionally) instead of the specific unsupported-input refusal it asserts, and the FL2VA row of `test_scope_gate_refuses_every_unsupported_combination` currently passes for the wrong reason. This is the proof that the successor does real work.
4. Implement, then confirm: the FL2VA-specific unsupported-input refusals fire, the Off+FL2VA case still asserts `is None`, and the remaining `SCOPE_CASES` rows keep their exact messages.

### Test Scenarios

1. **Record round-trip and separation.** A written record reads back field-identical and byte-identically (write twice → identical bytes); a second write rotates the ring once and keeps exactly `FL2VA_RECORD_KEEP` files; an unreadable/oversized/wrong-schema payload reads as `None`; the Ref2VA proposal file for the same owner is untouched by an FL2VA write and vice versa; a stale `.tmp` never survives a failed write.
2. **Monotonic revision and no-write on unchanged input.** `advance_fl2va_head` with a new fingerprint returns `head_revision + 1` with a changed `record_identity`; with the same fingerprint it returns the identical record; the caller's "changed?" decision (identity comparison) is `False` and the stored bytes are unchanged (mtime-equivalent assertion via byte comparison, never a sleep).
3. **Content-plus-revision admission matrix (all six rows).** Equal revision + equal fingerprint → admit, no advance. Equal revision + different fingerprint → admit and advance. Behind + different fingerprint → stale `revision`. Behind + equal fingerprint → admit, no advance (the Prepare → edit → Prepare case). Ahead → stale `ahead` with `reread`. Missing/invalid revision → stale `revision`. Every stale outcome is asserted to write nothing.
4. **Replay refusal is separate.** A request id already in `processed_request_ids` is refused as a replay (not as stale) and does not consume a revision; the set stays bounded at `MAX_PROCESSED_REQUEST_IDS` with newest-last eviction; a fresh id is not a replay.
5. **`test_head_declaration_advances_revision_and_edit_then_prepare_is_admitted`** (named successor). Through the real route handler with a `tmp_path` cache root: an authored-edit declaration for the owning owner/project advances the stored head by exactly one revision and writes once; the identical declaration repeated writes nothing and returns `changed: false`; a declaration from a different owner/project is refused; a malformed fingerprint or an unknown action state is refused without a write; then a submission carrying the previously read revision but the new fingerprint is admitted and advances the head again, while a submission carrying that same now-behind revision with a *different* fingerprint is refused as stale.
6. **`test_unsupported_fl2va_inputs_spend_nothing`** (named successor) in `tests/test_prompt_enhancement_flow.py`: with `generation_mode="fl2va"` and a supported mode, each of the five unsupported inputs (Previous Clip First source, Continue Existing Video, a connected Prompt Pack, an active Latent Refine, a non-`full_batch` run mode) raises a `ConfigurationError` whose message names that combination; assert zero transport calls, zero renderer calls, no record file, no cache directory and no credential read. Add the positive control: the same scene **without** any unsupported input reaches the record read (so the refusal is not vacuous), and a dormant `motion_context=True` scene is not refused by the gate.
7. **`SCOPE_CASES` split (R1).** In both modules the FL2VA tuple is removed from the parametrizations whose assertion is "this combination is refused" while `test_scope_error_is_none_for_off` keeps an explicit Off+FL2VA case asserting `_enhancement_scope_error(mode="off", generation_mode="fl2va", motion_context=False, run_mode="full_batch", prompt_pack_connected=False) is None`; `test_scope_error_supported_combination_is_none` keeps asserting a supported combination; the motion row stays a refusal **only** for a non-FL2VA generation mode (one new case: `generation_mode="ref2va"`, `motion_context=True` → refused; `generation_mode="fl2va"`, `motion_context=True` → not refused), and `clip_by_clip` and `prompt_pack` keep their exact messages; carrier precedence and the zero-cost assertions stay unchanged.
8. **No-load boundary unchanged.** `check_lazy_status` still returns `[]` for exactly the Prepare/Regenerate carriers and the ordinary set for every other value (asserted through the extracted hook, not re-implemented).

### Dependencies to Mock

The provider transport (`FakeTransport` from step 04) and the renderer only. The record store, the fingerprint comparison and the handler run real against `tmp_path`.

### State Verification

After every stale/refusal outcome the record file is byte-identical and no `.tmp` exists; a declaration with an unchanged fingerprint produces no write; the Ref2VA record path is unchanged throughout.

### Run Command

```
python -m pytest tests/test_fl2va_record_head.py tests/test_prompt_enhancement_flow.py tests/test_prompt_regeneration_flow.py -q
python -m pytest tests -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal -q
python -m pytest tests -m "veryslow and not quarantine" -q
```

## Test Ownership

group: fl2va-record-head-arrival
action: create
contracts: A3 (arrival channel, superseded revision, identical fingerprint, replay), invariant 5
files: tests/test_fl2va_record_head.py

group: fl2va-scope-gate-enablement
action: modify
contracts: A7.c (unsupported inputs spend nothing), invariant 7 (Off untouched)
files: tests/test_prompt_enhancement_flow.py, tests/test_prompt_regeneration_flow.py

unit: py-fl2va-record-head
covers: prompt_enhancement.py (Fl2vaRecord and its entry/guide members, the distinct record store, `advance_fl2va_head`, `fl2va_submission_verdict`, replay refusal, approval-generation advance) and extender.py (`_enhancement_scope_error`'s admitted FL2VA set and its new refusals, the call-site facts, the `/h3_extender/enhancement/state` handler and the per-owner arrival lock)
consumers: the dispatch/render step (06), the reuse/provenance step (07), the guide-row/pin step (08), the admission/resume step (09), the FE declaration sender (12)
build-units: tests/test_fl2va_record_head.py, tests/test_prompt_enhancement_flow.py, tests/test_prompt_regeneration_flow.py

**Affected test paths:** `tests/test_fl2va_record_head.py` (mode: add), `tests/test_prompt_enhancement_flow.py` (mode: replace-semantic + add), `tests/test_prompt_regeneration_flow.py` (mode: replace-semantic).

## Acceptance Criteria

1. One owner-scoped FL2VA record per (owner, project) is the only authority over publication and admission, and it is a distinct, versioned store from the Ref2VA proposal (neither mode can admit the other).
2. `head_revision` is monotonic, persisted in the same atomic write as the state it accompanies, never reused, and read from the record (never from a browser).
3. An unchanged fingerprint writes nothing; a changed fingerprint advances the head by exactly one atomic write; a behind-revision submission with an equal fingerprint is admitted with no new revision; a behind-revision submission with a different fingerprint is stale; an ahead revision is stale with a re-read requirement.
4. A replayed request id is refused separately from a revision conflict.
5. The declaration arrives on the internal `/h3_extender/enhancement/state` route only, from the owning owner/project only, with zero provider calls and no submission-carrier spend.
6. `_enhancement_scope_error` admits FL2VA, still refuses the five unsupported inputs with a message naming the combination, treats a dormant `motion_context` as inert for FL2VA, keeps Motion On refused for Ref2VA, and returns `None` for every Off combination.
7. Off keeps its conditioning, reuse and refusal behaviour, and the Ref2VA proposal store, record format and reader/writer are unchanged.
8. The Python suite is green with zero failures and zero collection errors.

## Premise references

G7 (`_enhancement_scope_error` at `extender.py:5192-5212`, FL2VA at `5203-5204`, Motion `5205`, run_mode `5207`, Prompt Pack `5210`, call site `6246-6254`), G1/G8 (the scene facts the call site passes), G11 (the lazy hook, unchanged). Spec: `## Approval, revision, and arrival` (advance order, Arrival, Content as well as revision), `## Load, sample, and admission` (Unsupported inputs), `## Resolved invariants` 5 and 7, A3, A7.c; plan-index D-3 (the declaration's transport) and D-4 (the FL2VA record home).

## Boundary declaration

Durable/stateful boundary: **the owner-scoped FL2VA record** — one bounded, atomically written file per (owner, project) at `<cache_root>/prompt_enhancement/<owner>.fl2va.json` plus its newest-wins ring, whose only writer is this step's transition path. This is a concurrency/ownership-triggered route, so the composition oracle is consumer-side: the record is re-read from disk after every transition and the test asserts the persisted `head_revision`, `record_identity` and byte equality (not the function's return value); the one permitted boundary fake is the provider transport, and the store, the comparison and the handler stay real. Ordering is additionally serialized per owner by the arrival lock. Nothing else in this step is stateful: the gate and the transition functions are pure.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | `tests/test_prompt_enhancement_flow.py::SCOPE_CASES` (`:780-785`) as consumed by `test_scope_gate_refuses_every_unsupported_combination` (`:789`) — the `("fl2va", …)` tuple is removed from that parametrization; its semantic successor is A7.a's positive dispatch plus `test_unsupported_fl2va_inputs_spend_nothing`. `tests/test_prompt_enhancement_flow.py::test_scope_error_is_none_for_off` (`:805`) — its FL2VA row is replaced by an explicit Off+FL2VA case asserting `is None` (the same guard, a stronger case). `tests/test_prompt_regeneration_flow.py::SCOPE_CASES` (`:2030-2031`) as consumed by `test_the_scope_gate_wins_over_every_carrier` (`:2040`) — its FL2VA row is removed; the carrier-precedence and zero-cost assertions stay. Detection power: the retired rows asserted "FL2VA is always refused", which is now false; the successors assert the exact refusals that remain and the positive admission, which is strictly more failure modes. History: the row existed because FL2VA PE was unsupported (the pre-iteration behaviour), so nothing load-bearing is lost |
| Preserves | every other `SCOPE_CASES` row (motion for Ref2VA, `clip_by_clip`, prompt pack) with its exact message; `test_scope_error_supported_combination_is_none`; carrier precedence and the zero-work/zero-cost assertions in both modules; the whole lazy-hook suite; the Off FL2VA path tests; the Ref2VA proposal/record suite |
| Adds | `tests/test_fl2va_record_head.py`: record round-trip/ring/tolerance, monotonic revision, no-write on unchanged input, the six-row admission matrix, replay refusal, `test_head_declaration_advances_revision_and_edit_then_prepare_is_admitted`, cross-store separation. `tests/test_prompt_enhancement_flow.py`: `test_unsupported_fl2va_inputs_spend_nothing` with its positive and dormant-Motion controls, the two improved scope cases, the Off+FL2VA case |
| Harness-change | none (consumes step 04's fixtures) |
| Quarantine | none |

## Rollback

Reverting restores the unconditional FL2VA refusal and removes the FL2VA record store and the state route. No FL2VA record can exist before this step lands, so no stored data becomes unreadable; a record written by this step would simply be ignored by the reverted build (an unread FL2VA file is inert, and the Ref2VA store never reads it). The two reverted `SCOPE_CASES` rows must come back with the code, which restores the pre-iteration refusal exactly.
