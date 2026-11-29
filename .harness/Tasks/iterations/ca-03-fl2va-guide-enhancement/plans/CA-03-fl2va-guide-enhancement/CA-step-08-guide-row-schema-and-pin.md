# Step 08 — Modern guide rows, the legacy/modern discriminator, strict raw validation and Fixed pinning

## Step metadata

- Plan step: 8 (id `CA03-08`)
- Wave: 2 (backend integration)
- Complexity: `expert`
- Touches: `extender.py`, `tests/test_fl2va_guide_rows.py`
- Depends on: step 07
- Dependency reason: `behavior+resource` — the pin reads the applied-frame records written by step 07; serializes on `extender.py`
- Parallel: none (level D of wave 2)

## Objective

Give the persisted guide rows a versioned identity and a closed two-shape contract — `guide_schema: 2` modern rows validated on their raw persisted values with no repair, legacy rows keeping today's coercion exactly, `PROJECT_FORMAT_VERSION` unbumped — wire the merged-schedule validation after decode and before any credential read, and implement the Fixed pin that captures only the last authoritative applied frame for that same row and image while the full Fixed constraints still hold.

## Implementation Details

### File: extender.py (modify)

1. **Constants and the format policy.** Add `GUIDE_SCHEMA_VERSION = 2` (a comment names `prompt_enhancement.GUIDE_SCHEMA_VERSION` as the single source of the value, and a test asserts the two agree), `MODERN_GUIDE_KEYS = ("guide_id", "frame", "frame_idx", "timing_mode")`, `GUIDE_TIMING_MODES = ("fixed", "pe")`. **`PROJECT_FORMAT_VERSION` stays `4`** and `PROJECT_SUPPORTED_VERSIONS` stays `{1, 2, 3, 4}` (`extender.py:166-167`); no project migration is written and no version check changes. Add one comment at that block recording the one-directional compatibility policy (this build reads every legacy project; a pre-iteration build ignores the unknown member and may rewrite rows as legacy, so downgrading a modern project is unsupported).

2. **The row contract, stated once (R1-B11) — discriminator, validation order, coercion, identity.** The whole contract is these five rules, and every later clause in this step restates one of them:
   1. **Discriminator (exactly the spec's).** A persisted clip is **modern** when `guide_schema == 2` **or** any row carries a `timing_mode` member; otherwise it is **legacy**. Nothing else makes a clip modern (an earlier draft's "any marker" broadening is withdrawn).
   2. **Container value.** `guide_schema` may be **absent** (legacy container) or exactly the integer `2` (modern container). Any other value (`"2"`, `2.0`, `3`, `null`) is **refused** with a `ValidationError` naming the clip — never silently classified legacy and never coerced.
   3. **Raw until validated.** A modern clip's rows are validated on the **raw persisted values before any coercion** (item 4); a modern row is never clamped, dropped, zero-filled or converted, and the browser may not pre-coerce one either (step 10 is bound by this rule: it round-trips raw modern rows and lets the backend reject them).
   4. **Coercion is legacy-only.** Legacy rows keep today's normalization and only that (`_normalize_fl2va_guides`, `extender.py:3014-3037`).
   5. **Identity.** A legacy backfill assigns `guide_id` deterministically **once per row in row order** and persists it; it never renumbers a row that already has an id, so a removed id is never reassigned. A row **added** after backfill — by the browser or by a legacy project that grows a row — receives a **fresh opaque id** (`crypto.randomUUID()`/`uuid4`, never a derivation from the clip id and the row ordinal, because that derivation recycles a deleted row's id). A modern row's id is exactly as persisted and is the only identity the pin, the applied record and the review display use.

3. **Legacy normalization is untouched.** `_normalize_fl2va_guides` (`extender.py:3014-3037`) keeps exactly today's behaviour for legacy clips: cap at `MAX_FL2VA_GUIDES`, drop frameless rows, cast `frame_idx`, clamp to `[-9999, 9999]`, missing mode → Fixed. **Two additive behaviours behind the same function, gated by the discriminator:**
   - for a **legacy** clip it also performs the one-time deterministic `guide_id` backfill in row order (rule 2.5), persisted so a reload reproduces the same ids for the same rows and never reassigns a removed one;
   - for a **modern** clip it does **not** coerce: it calls the strict validator below and lets its refusal propagate.

4. **Strict modern validation on raw persisted values (pure).** `_validate_modern_guides(clip_id, payload) -> tuple[dict, ...]` runs **before** any coercion and refuses, with a bounded message naming the clip and the offending row (its `guide_id` when present, else its position):
   - `frame` missing or not a reference descriptor;
   - `frame_idx` not a JSON integer — a boolean, a float (`132.0`), a numeric string (`"132"`) or `null` is invalid; the check is `isinstance(value, int) and not isinstance(value, bool)`;
   - `guide_id` missing, not a non-empty string, duplicated inside the clip (and across clips when ids are global), or longer than the bounded identity length;
   - `timing_mode` missing or outside `GUIDE_TIMING_MODES`;
   - any unknown key beyond `MODERN_GUIDE_KEYS`;
   - more than `MAX_FL2VA_GUIDES` rows;
   - **never repaired**: no row is dropped, no value is clamped, no malformed row becomes Fixed at index 0.

5. **Where the validation runs.** In `_parse_clips_json` (`extender.py:3039-…`) after the JSON decode and before the clip list leaves the parser: a modern clip that fails raises `pe.ValidationError("guides", …)` (wrapped so `extend()` surfaces a readable refusal), so the refusal happens before the prompt-pack sync, the record read, the request build and any credential read. `guide_schema: 2` is echoed onto the normalized clip dict so a save round-trips it; nothing else about the persisted payload changes.

6. **The pre-request schedule pass is wired here; the post-response pass is step 05's.** After `_parse_clips_json` has validated and echoed the rows, and **before** `_enhancement_scene_factory()` is invoked, call `pe.validate_fl2va_authored_schedule(...)` (step 03) with the parsed rows, the aligned `frame_count`s and the anchor facts, so an infeasible authored schedule performs zero reference-image reads, zero credential reads and zero online requests. The **provider-dependent** merged-series and cue validation (`pe.validate_fl2va_schedule` + `validate_fl2va_cues`, run after the single POST) is invoked by step 05's consumer wiring, not here: this step must not depend on an answer that does not exist yet. Both passes are the same pure functions; only their call sites differ, and a refusal in either places nothing in conditioning (review finding R1-B3).

7. **Fixed pinning (pure).** `pin_fixed_frame(*, applied, authored, image_id, row_image_id, resolved_index, frame_count, order_index, neighbour_indices, anchors_present) -> int`:
   - returns the **applied** value only when all of the following hold: an applied value exists for this exact `guide_id` **and** its recorded `image_id` equals the row's current image identity; the applied index resolves inside `1..frame_count-2`; it keeps ascending card order against its neighbours; it is at least 17 frames (`pe.FL2VA_MIN_GUIDE_GAP_FRAMES`) from both neighbours; and no **actual** First/Last anchor occupies that frame;
   - otherwise returns the **authored** value unchanged — never a clamp, never zero, never the proposed value, never the review display's value;
   - a proposed (uncommitted) value is never an input, and neither is the record's `applied` **mirror**: the authoritative source is the committed descriptor's `guide_frames` in the FL2VA manifest (step 07), so a lagging mirror cannot pin.
   **The toggle contract (one operation).** A guide-mode toggle sends one bounded context with the declaration — `{clip_id, guide_id, image_id, authored_frame, frame_count, revision, fingerprint}` — and the handler performs the whole thing as **one operation inside step 05's per-owner transaction**: re-read the record and the manifest, recompute `pin_fixed_frame` for exactly that row, advance the head once (or not at all when the fingerprint is unchanged), and return `guide_updates: [{"guide_id": …, "authored_frame": …}]`. The browser adopts that value as the authored one. Because the operation is serialized and bound to the context it read, **a late reply from an earlier toggle can never overwrite authored input**: if the context's `revision`/`fingerprint`/`authored_frame` no longer match the current head, the handler writes nothing and answers `changed: false`, so two edits during an in-flight pin resolve to the later context and the earlier reply is discarded. The authoritative event remains the commit/reuse write from step 07 — an interrupted batch, an unrendered clip and a stale terminal callback produce no applied value, hence no pin.

8. **Per-guide and per-clip payload rows (the typed contract's display half).** `_enhancement_payload` gains:
   - per clip: `frame_count` (aligned integer), `fps` (24), `review_state` (`"authored" | "proposed" | "applied" | "previous" | "out_of_date"`), and `guides`: an ordered list of `{"guide_id", "guide_ownership" ("fixed"|"pe"), "authored_frame", "proposed_frame" (int|null), "applied_frame" (int|null), "resolved_seconds" (number|null, presentation only), "lifecycle" ("authored"|"proposed"|"applied"|"previous")}`;
   - `proposed_frame` is `null` when there is no proposal, `applied_frame` is `null` when there is no committed frame and is **never** inferred from the display, and a proposed frame is never reported as applied.
   The payload still carries no path, no digest, no credential, no raw provider body and no brief/system-prompt text.

9. **Unchanged:** the Off FL2VA path's use of `_normalize_fl2va_guides`, the guide strip's server-side contract (the FE surface changes in step 10), `MAX_FL2VA_GUIDES`, the project save/load payload writer's other members, and every Ref2VA path.

### File: tests/test_fl2va_guide_rows.py (create)

A new module for this contract, importing `extender` through the AST-extraction helpers the sibling modules already use (the node module imports `comfy`/`torch` at import time) and `prompt_enhancement` normally. It uses step 04's fixtures for the clip payloads.

## Files to Create/Modify

| File | Action |
|---|---|
| `extender.py` | modify |
| `tests/test_fl2va_guide_rows.py` | create |

## Unit Test Requirements

Categorization: TestType `unit`; Speed `fast`; Determinism `deterministic`; `tmp_path` where a record is read; no quarantine.

### RED first (required before any implementation)

1. Author `test_legacy_modern_guide_discriminator` and `test_pin_uses_applied_frame_only` plus the raw-validation matrix first.
2. Run `python -m pytest tests/test_fl2va_guide_rows.py -q` and record RED: the module names do not exist; and once the file exists, the discriminator case fails because `_clip_is_modern` is absent while the legacy case (which must keep passing) runs against today's coercion.
3. Implement, then confirm GREEN, and re-run the existing FL2VA cache/conditioner suites to prove Off behaviour did not shift.

### Test Scenarios

1. **`test_legacy_modern_guide_discriminator`** (named successor). A legacy payload (`PROJECT_FORMAT_VERSION` 4, no `guide_schema`, no `timing_mode`, no `guide_id`) normalizes with a missing mode → Fixed, signed authored indices and row order preserved, `frame_idx` cast and clamped to `[-9999, 9999]`, frameless rows dropped, and the deterministic id backfill in row order; a round-trip (normalize → serialize → normalize) reproduces the same ids; a removed id is **never** reassigned after reload (remove row 2, reload, add a row → the new row's id is a **fresh opaque id** that differs from the removed one and is not derived from the clip id or the row ordinal). A payload carrying `guide_schema: 2` **or** any `timing_mode` is modern; a modern payload must carry `guide_schema == 2` (missing → refused naming the clip); a `guide_schema` present with a non-`2` value (`"2"`, `2.0`, `3`, `null`) is **refused**, never classified legacy and never coerced; and a legacy clip carrying an unknown `guide_schema` container is refused rather than read as legacy. `PROJECT_FORMAT_VERSION == 4`, `PROJECT_SUPPORTED_VERSIONS == {1,2,3,4}`, and no migration entry point exists.
2b. **Malformed modern round-trip (browser).** A modern row whose persisted `frame_idx` is a raw `132.5`, `"132"`, `true` or `null`, and a row with a missing `frame` or an unknown key, are carried through the browser's own normalization **unchanged** (the save path does not coerce a modern row), and the backend rejects the payload with the clip and row named — the assertion that the coercion lives only on the legacy branch.
2. **Strict raw-value validation matrix.** For a modern clip, each of: `frame_idx` boolean `true`, float `132.0`, string `"132"`, `null`; a missing `frame`; a missing `guide_id`; a duplicate `guide_id`; an unknown key (`label`, `frame_proposed`); a `timing_mode` of `"Fixed"`/`"auto"`/absent; a fourth row — is refused with a message naming the clip and the row, and the returned clip list is **not** produced (no repaired row, no Fixed-zero, no silent drop). The valid modern shape (three rows, Fixed + two movable) is accepted with the authored values intact.
3. **Refusal before any spend.** A malformed modern row driven through the node's enhanced path yields zero transport calls, zero renderer calls, no record file and no cache directory — asserted with the raising-environment double, so a credential read would fail the test.
4. **`test_pin_uses_applied_frame_only`** (named successor). Fixtures with authored 131, proposed 132 and applied 130 for the same row and image (a 362-frame clip, interior `1..360`): the toggle captures **130**, never 132. With no applied value the authored 131 is preserved. When 130 now violates the 17-frame gap against a Fixed neighbour at 114 (130−114 = 16), or collides with an actual First/Last anchor, the authored 131 is preserved — **not clamped** to a legal value. An interrupted batch (applied absent for that clip) writes no pin; a stale terminal callback writes no pin; a different image on a reused row writes no pin; the review display's proposed value is never a pin source; and the record's `applied` mirror is deliberately **stale** in one case to prove the pin reads the manifest descriptor, not the mirror.
4b. **Two edits during an in-flight pin (R1-B11).** With one toggle's response held in flight, a second authored edit changes the fingerprint; when the first reply returns, it carries a context that no longer matches the head, so it writes nothing and the authored input keeps the second edit's value. Asserted by comparing the persisted `head_revision`/authored rows after both replies.
4c. **Toggle → remove → reload → add.** A row's mode toggle pins; the row is removed; the payload is reloaded; a new row is added with a fresh id — the reloaded state keeps the surviving rows' ids and authored values, and the new row never inherits the removed id.
5. **Pin boundary cases.** Applied exactly at `1` and at `frame_count-2` is pinnable; at `0` or `frame_count-1` it is not (and is not "fixed" to 1); an ascending-order violation against a neighbour blocks the pin; a gap of exactly 17 frames is legal and 16 is not.
6. **Pre-request schedule wiring order.** An infeasible authored schedule is refused after `_parse_clips_json` and **before** the scene factory is called: the loader spy records zero reads, the transport zero calls, and no credential is touched (a raising-environment double would fail the test if it were read); a legal schedule proceeds to the request build. The post-response pass is step 05's, so this module imports and exercises only `validate_fl2va_authored_schedule` — no step-05 or step-09 behaviour is needed to make this step's RED fail.
7. **Payload rows.** A ready proposal publishes `frame_count`, `fps`, `review_state` and per-guide rows with `guide_ownership`, `authored_frame`, `proposed_frame`, `applied_frame` (null before any commit), `resolved_seconds` and `lifecycle`; a clip with no proposal has `proposed_frame`/`applied_frame` null and `lifecycle: "authored"`; a committed clip reports `applied_frame` and `lifecycle: "applied"` while its uncommitted peer stays `proposed`; a refused or interrupted clip never reports `applied`. The payload contains no path, digest, credential or raw body.
8. **Off parity.** The Off FL2VA path with legacy rows conditions on exactly the same guide indices as before this step (asserted through the conditioner spy), and a modern row on an Off run is still read without any enhancement admission.

### Dependencies to Mock

The transport, renderer, loader, conditioner and sampler doubles; the record store runs real against `tmp_path`.

### State Verification

A malformed modern row leaves the project payload and the record untouched (no write); a pin writes only the authored value into the declaration response and does not advance `head_revision` beyond the toggle's single advance; the persisted `guide_schema` round-trips.

### Run Command

```
python -m pytest tests/test_fl2va_guide_rows.py -q
python -m pytest tests -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal -q
python -m pytest tests -m "veryslow and not quarantine" -q
```

Every command above is a development run, not a gate receipt; a receipt-bearing run (any result recorded as evidence) follows D-16: one isolated child environment (`HOME`/`USERPROFILE`, `XDG_CACHE_HOME`, `TORCH_HOME`/`HF_HOME`, `TMP`/`TEMP` and the ComfyUI user root inside one run-temp root), **no** credential variable in the child, `H3_EXTENDER_SOURCE` pointed at the clean worktree, and a clean `git status --porcelain` with the delivered commit named. Step 15 reads such a receipt back and never re-runs the gate to substitute for a missing one.

## Test Ownership

group: fl2va-guide-rows-pin
action: create
contracts: A2 (legacy round-trip, strict modern validation, exact integers, pin fixtures), invariant 3, invariant 7
files: tests/test_fl2va_guide_rows.py

unit: py-fl2va-guide-rows
covers: extender.py (the `guide_schema: 2` container and discriminator, strict raw-value validation, deterministic legacy ids, the unchanged legacy coercion, the schedule-validation call order, `pin_fixed_frame` and its declaration-response wiring, the per-guide/per-clip payload rows), with the schedule functions themselves owned by `py-fl2va-schedule-cue` (step 03) and the applied frames owned by `py-fl2va-reuse-provenance` (step 07)
consumers: the guide-strip display (step 10), the admission/typed-contract step (09), the example graphs (14), the docs (14)
build-units: tests/test_fl2va_guide_rows.py

**Affected test paths:** `tests/test_fl2va_guide_rows.py` (mode: add).

## Acceptance Criteria

1. A persisted clip is modern **exactly** when it carries `guide_schema: 2` or any row carries `timing_mode`; a `guide_schema` value other than the integer `2` is refused rather than reclassified; a legacy clip keeps today's normalization and only that, plus a one-time deterministic id backfill that never renumbers a row, while a newly added row gets a fresh opaque id that never recycles a removed one.
2. A modern row is validated on its raw persisted values before any coercion (frame present, `frame_idx` a JSON integer, `guide_id` present and unique, `timing_mode` in the closed pair, no unknown key, at most three rows) and is never repaired, clamped or dropped — neither by the backend nor by the browser's save path.
3. `PROJECT_FORMAT_VERSION` stays 4 with `PROJECT_SUPPORTED_VERSIONS = {1,2,3,4}`; no project migration exists and a modern project's downgrade is documented as unsupported.
4. The pre-request schedule pass runs after decode and before any credential read or scene build, so an infeasible authored schedule sends zero online requests; the provider-dependent merged pass runs after the single POST (step 05), so neither pass can substitute a provisional placement for the provider's chosen index.
5. Switching a row to Fixed pins only the last authoritative applied frame for that same row and image, read from the committed manifest descriptor, and only while the full Fixed constraints hold; otherwise the authored value is preserved (never clamped). The toggle + pin + head advance is one serialized operation bound to its context, so a late reply from an earlier toggle never overwrites authored input. Approval, the review display, an interrupted batch, a different image and a stale terminal callback never pin.
6. The per-guide payload reports ownership, authored, proposed and applied values distinctly, and a proposed value is never reported as applied.
7. The Off FL2VA path's guide conditioning and the Ref2VA path are unchanged.
8. The Python suite is green with zero failures and zero collection errors.

## Premise references

G4 (cap and legacy coercion at `extender.py:159,3014-3037`), G14 (persisted row shape and project format at `extender.py:3033-3036,166-167`; browser mirror at `web/extender.js:1096-1109`), G1 (aligned frame count), G12 (the guide strip this payload feeds). Spec: `## Timing, guide rows, and schedule` (Row schema, Discriminator, Legacy rows, Modern rows, Resolved indices, Merged-schedule validation, Fixed pinning), `## Resolved invariants` 1, 3 and 7, A2; plan-index D-5.

## Boundary declaration

Durable/stateful boundary: **the persisted per-clip guide payload** (the project/workflow state the node reads and echoes) and the **FL2VA manifest's committed `guide_frames`** (read-only here, authoritative for the pin). This step adds no new writer of its own for either: the payload is written by the browser (step 10) and read/validated here, and the applied frames are written by step 07's commit path. The only write this step performs is the single head advance the toggle declaration already owns (step 05, inside its transaction) plus its pinned value in the response. Validation is pure and side-effect free, and all deletes remain confined to the run temp root or the caller's cache root.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | every existing FL2VA cache/conditioner/guide test (the module-local guide tests in `tests/test_prompt_enhancement_render.py` and the cache suites), the Off path's guide conditioning, the Ref2VA payload behaviour, `MAX_FL2VA_GUIDES` and the ±9999 clamp for legacy rows |
| Adds | `test_legacy_modern_guide_discriminator`, `test_pin_uses_applied_frame_only` (both named successors), the strict raw-validation matrix, the refusal-before-spend case, the pin boundary matrix, the schedule-wiring order, the payload-row matrix and the Off parity case |
| Harness-change | none (consumes step 04's fixtures) |
| Quarantine | none |

## Rollback

Reverting restores legacy-only normalization: a modern clip's extra members become ignored unknowns and its rows normalize through today's coercion, so a modern project degrades to legacy rows (which the spec already declares unsupported for downgrade). No project migration exists to undo, `PROJECT_FORMAT_VERSION` never moved, and no stored record is invalidated — the pin simply stops existing, so a toggled row keeps whatever authored value the browser holds. Revert order: step 10's display first, then this step.
