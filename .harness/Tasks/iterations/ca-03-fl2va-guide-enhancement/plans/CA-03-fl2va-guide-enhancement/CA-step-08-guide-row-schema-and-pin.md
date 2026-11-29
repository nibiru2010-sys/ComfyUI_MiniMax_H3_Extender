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

2. **Discriminator (pure).** `_clip_is_modern(payload) -> bool` — true exactly when the clip payload carries `guide_schema == 2` **or** any row carries a `timing_mode` member; false otherwise (legacy). A payload with `guide_schema` present but not integer `2` is **modern** (it declared the container) and therefore validated strictly rather than falling back to legacy — this is the "distinguish a missing legacy field from a malformed modern field" rule.

3. **Legacy normalization is untouched.** `_normalize_fl2va_guides` (`extender.py:3014-3037`) keeps exactly today's behaviour for legacy clips: cap at `MAX_FL2VA_GUIDES`, drop frameless rows, cast `frame_idx`, clamp to `[-9999, 9999]`, missing mode → Fixed. **Two additive behaviours behind the same function, gated by the discriminator:**
   - for a **legacy** clip it also assigns a deterministic `guide_id` in row order when a row has none (a stable derivation from the clip id and the row's ordinal, so a removed id is never reassigned to a later row and a reload reproduces the same ids for the same rows);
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

6. **Merged-schedule validation wired at the same boundary.** After the scene facts are resolved and again after a decoded answer is accepted (so both a local authoring schedule and a provider-merged schedule are validated by the same functions), call `pe.fl2va_local_validation(...)` (step 03) — the local pre-request call happens after `_parse_clips_json` and **before** `_enhancement_scene_factory()` is invoked, so an infeasible local schedule performs zero reference-image reads, zero credential reads and zero online requests; the post-decode call happens before any publication or render. A failure raises the step-03 typed error and no provisional schedule reaches conditioning.

7. **Fixed pinning (pure).** `pin_fixed_frame(*, applied, authored, image_id, row_image_id, resolved_index, frame_count, order_index, neighbour_indices, anchors_present) -> int`:
   - returns the **applied** value only when all of the following hold: an applied value exists for this exact `guide_id` **and** its recorded `image_id` equals the row's current image identity; the applied index resolves inside `1..frame_count-2`; it keeps ascending card order against its neighbours; it is at least 17 frames (`pe.FL2VA_MIN_GUIDE_GAP_FRAMES`) from both neighbours; and no **actual** First/Last anchor occupies that frame;
   - otherwise returns the **authored** value unchanged — never a clamp, never zero, never the proposed value, never the review display's value;
   - a proposed (uncommitted) value is never an input to this function.
   Wiring: on a guide-mode toggle declaration (the step 05 route), the handler computes the pin for that row and returns it as `guide_updates: [{"guide_id": …, "authored_frame": …}]` in the declaration response; the browser adopts that value as the authored one. The authoritative event remains the commit/reuse write from step 07 — an interrupted batch, an unrendered clip and a stale terminal callback produce no applied value, hence no pin.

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

1. **`test_legacy_modern_guide_discriminator`** (named successor). A legacy payload (`PROJECT_FORMAT_VERSION` 4, no `guide_schema`, no `timing_mode`, no `guide_id`) normalizes with a missing mode → Fixed, signed authored indices and row order preserved, `frame_idx` cast and clamped to `[-9999, 9999]`, frameless rows dropped, and deterministic ids assigned in row order; a round-trip (normalize → serialize → normalize) reproduces the same ids; a removed id is **never** reassigned after reload (remove row 2, reload, add a row → the new row's id differs from the removed one). A payload carrying `guide_schema: 2` **or** any `timing_mode` is modern; a modern payload with a malformed `guide_schema` value is also modern and therefore strictly validated. `PROJECT_FORMAT_VERSION == 4`, `PROJECT_SUPPORTED_VERSIONS == {1,2,3,4}`, and no migration entry point exists.
2. **Strict raw-value validation matrix.** For a modern clip, each of: `frame_idx` boolean `true`, float `132.0`, string `"132"`, `null`; a missing `frame`; a missing `guide_id`; a duplicate `guide_id`; an unknown key (`label`, `frame_proposed`); a `timing_mode` of `"Fixed"`/`"auto"`/absent; a fourth row — is refused with a message naming the clip and the row, and the returned clip list is **not** produced (no repaired row, no Fixed-zero, no silent drop). The valid modern shape (three rows, Fixed + two movable) is accepted with the authored values intact.
3. **Refusal before any spend.** A malformed modern row driven through the node's enhanced path yields zero transport calls, zero renderer calls, no record file and no cache directory — asserted with the raising-environment double, so a credential read would fail the test.
4. **`test_pin_uses_applied_frame_only`** (named successor). Fixtures with authored 131, proposed 132 and applied 130 for the same row and image: the toggle captures **130**, never 132. With no applied value the authored 131 is preserved. When 130 now violates the 17-frame gap, or collides with an actual First/Last anchor, the authored 131 is preserved — **not clamped** to a legal value. An interrupted batch (applied absent for that clip) writes no pin; a stale terminal callback writes no pin; a different image on a reused row writes no pin; the review display's proposed value is never a pin source.
5. **Pin boundary cases.** Applied exactly at `1` and at `frame_count-2` is pinnable; at `0` or `frame_count-1` it is not (and is not "fixed" to 1); an ascending-order violation against a neighbour blocks the pin; a gap of exactly 17 frames is legal and 16 is not.
6. **Schedule wiring order.** An infeasible local schedule is refused after decode and **before** the scene factory is called: the loader spy records zero reads, the transport zero calls, and no credential is touched; a legal schedule proceeds to the request build.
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

1. A persisted clip is modern exactly when it carries `guide_schema: 2` or any row carries `timing_mode`; a legacy clip keeps today's normalization and only that, plus deterministic ids that are never reassigned.
2. A modern row is validated on its raw persisted values before any coercion (frame present, `frame_idx` a JSON integer, `guide_id` present and unique, `timing_mode` in the closed pair, no unknown key, at most three rows) and is never repaired, clamped or dropped.
3. `PROJECT_FORMAT_VERSION` stays 4 with `PROJECT_SUPPORTED_VERSIONS = {1,2,3,4}`; no project migration exists and a modern project's downgrade is documented as unsupported.
4. The merged-schedule validation runs after decode and before any credential read, so an infeasible local schedule sends zero online requests.
5. Switching a row to Fixed pins only the last authoritative applied frame for that same row and image, and only while the full Fixed constraints hold; otherwise the authored value is preserved (never clamped). Approval, the review display, an interrupted batch, a different image and a stale terminal callback never pin.
6. The per-guide payload reports ownership, authored, proposed and applied values distinctly, and a proposed value is never reported as applied.
7. The Off FL2VA path's guide conditioning and the Ref2VA path are unchanged.
8. The Python suite is green with zero failures and zero collection errors.

## Premise references

G4 (cap and legacy coercion at `extender.py:159,3014-3037`), G14 (persisted row shape and project format at `extender.py:3033-3036,166-167`; browser mirror at `web/extender.js:1096-1109`), G1 (aligned frame count), G12 (the guide strip this payload feeds). Spec: `## Timing, guide rows, and schedule` (Row schema, Discriminator, Legacy rows, Modern rows, Resolved indices, Merged-schedule validation, Fixed pinning), `## Resolved invariants` 1, 3 and 7, A2; plan-index D-5.

## Boundary declaration

Durable/stateful boundary: **the persisted per-clip guide payload** (the project/workflow state the node reads and echoes) and the **FL2VA record's `applied` member** (read-only here). This step adds no new writer of its own for either: the payload is written by the browser (step 10) and read/validated here, and the applied frames are written by step 07's commit path. The only write this step performs is the single head advance the toggle declaration already owns (step 05) plus its pinned value in the response. Validation is pure and side-effect free, and all deletes remain confined to the run temp root or the caller's cache root.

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
