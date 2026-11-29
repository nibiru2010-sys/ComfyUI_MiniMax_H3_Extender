# Step 10 — Guide strip timing ownership, row identity and the proposed/applied lifecycle

## Step metadata

- Plan step: 10 (id `CA03-10`)
- Wave: 3 (frontend)
- Complexity: `expert`
- Touches: `web/extender.js`, `tests/prompt-enhancement.test.mjs`
- Depends on: step 08
- Dependency reason: `behavior` — renders the per-guide payload rows and the lifecycle produced by step 08
- Parallel: none (level A of wave 3)

## Objective

Turn the existing per-card guide strip into a timed-guide surface: every row has a stable `guide_id`, an explicit **Fixed / PE chooses** ownership control, an authored frame field that a render never rewrites, a per-guide result line that never conflates proposed with applied, and a per-card review state — with card height, scroll, selection and focus surviving every repaint.

## Implementation Details

### File: web/extender.js (modify)

1. **Row identity and normalization (raw modern rows, R1-B11).** `normalizeGuideList` (`web/extender.js:1096-1112`) and `newClip`'s guide container gain the modern row shape `{guide_id, frame, frame_idx, timing_mode}`:
   - a row that already carries a `guide_id` keeps it verbatim (it is the stable identity, not a row index), and a modern row is **never clamped or coerced** on the client: its `frame_idx`, `frame` and `timing_mode` round-trip exactly as persisted, including a raw invalid value, so the backend's strict validator is the only repair-free gate (the current clamp at `6307-6313` and `normalizeGuideFrameIdx` at `1090-1094` apply to **legacy rows only**);
   - a legacy row without an id gets the one-time deterministic backfill id (row order) that the backend also computes, persisted so a reload reproduces it and a removed id is never reassigned; a **new row added after backfill** gets a fresh opaque id (`crypto.randomUUID()`), never a derivation from the clip id and the row ordinal;
   - `timing_mode` defaults to `"fixed"` for a legacy row; a modern row's value is preserved verbatim and an unknown value is surfaced as an error state rather than coerced (the backend will reject it);
   - `guide_schema: 2` is written beside the clip's `guides` array on save, and the existing three-row cap (`MAX_FL2VA_GUIDES`) is kept;
   - **timing authority**: the aligned `frame_count` shown and used for clamp hints is the **payload's** per-clip `frame_count` whenever the backend supplied one; `h3FrameCountForDuration` (`1083-1088`) is only a pre-payload fallback and must match `_duration_to_frames` exactly, including Python's **round-half-to-even** (a naive `Math.round` turns `0.9375 s` into 23 → 39 frames where Python gives 22). The parity vector is shared with step 04 and asserted on both sides: `(15.0, 362)`, `(15.01, 362)`, `(8.0, 192)`, `(4.75, 124)`, `(11.0, 277)`, `(0.9375, 22)`.
2. **Timing-ownership control (per row).** Add a `select` with identifiers `extender.clip.{clip}.guide.{guide}.timing-mode` and exactly two options, `Fixed` and `PE chooses`. Selecting it:
   - flips `timing_mode` on that row and persists it;
   - builds one pending **toggle context** `{clip_id, guide_id, image_id, authored_frame, frame_count, revision, fingerprint}` for the declaration the step-12 sender transmits (this step never sends it) and, on the stubbed response, adopts the backend-pinned authored value from `guide_updates` when present — this is the only path that may change `frame_idx` on a toggle;
   - leaves the authored value untouched in every other case, never adopts a proposed value, and ignores a response whose context no longer matches the current authored state (a late reply cannot overwrite authored input).

3. **Authored frame field.** The existing numeric field (`6474-6499`) is re-identified as `extender.clip.{clip}.guide.{guide}.frame` with role `text_field` (verbs `focus`, `set_value`), keeps the min/max/step, and gains: an explicit label naming it the **authored** index, a `title` stating that rendering never rewrites it, the payload's aligned bound as a **hint** (never a rewrite of a modern row), and a guard so a repaint never overwrites the field while it holds a value the user typed but has not committed (the committed value is what persists).

4. **Per-guide result line.** Add a status element `extender.clip.{clip}.guide.{guide}.timing-result` (role `status`, no verbs) whose text is exactly one of:
   - `Fixed frame 114 (4.75 s)` (ownership Fixed, no proposal);
   - `PE chooses · Proposed frame 264 (11.00 s)`;
   - `PE chooses · Applied frame 264 (11.00 s)`;
   - `PE chooses · Previous frame 264 (11.00 s)`.
   A proposed frame is never rendered with the word Applied and an applied frame is never invented from the display: the values come from the payload's `proposed_frame` / `applied_frame` / `lifecycle`, and a `null` renders as "no proposal"/"not applied" rather than as `0`.

5. **Per-card review state.** Add `extender.clip.{clip}.review-state` (role `status`) rendering `Proposed` / `Applied` / `Previous` / `Out of date` from the payload's `review_state`, plus the aligned `frame_count` and `fps` label for the card so the timing rail is visible. A clip outside the proposal renders no proposal label (never a stale one from the previous payload).

6. **Repaint stability.** Every repaint (`render`, `paintEnhancementRegion`, `updateHidden`) preserves: the scroll position of the guide row and of the card's prompt area, the text selection range of the enhanced-prompt view, and keyboard focus — by capturing the focused element's `data-ai-nav` identity plus its selection/scroll before the rebuild and restoring it after. A repaint caused by a payload arriving mid-edit must not steal focus or move the scroll position.

7. **Identifiers preserved.** The existing add/replace/remove controls keep their identifiers and behaviour: `extender.clip.{clip}.guide.add` (disabled at the cap or while busy), the image button `extender.clip.{clip}.guide.{guide}.image` (replace in place, double-click opens the editor) and `extender.clip.{clip}.guide.{guide}.remove`. `{clip}` and `{guide}` are stable ids, never row positions, so a removed row's identifiers do not shift onto its neighbour.

8. **Automatic/Off view rules inherited, not re-decided.** Off hides the proposal controls but not the authored inputs; Automatic hides the Manual action controls. The strip's authored inputs (image, frame, timing mode) stay usable in every mode, including while the PE panel is open (A6's premise).

9. **Unchanged:** the media strip's First/Last controls and their identifiers, the `+ Add Guide`/empty-slot flows and their file-picker plumbing, the reference editor, `updateHidden`'s persisted payload members other than the guide rows described above, and every Ref2VA path.

### File: tests/prompt-enhancement.test.mjs (modify)

The module's stubbed-DOM harness (`fixture()`, `byNav`, `complete`, `state`, `flush`) is reused; no harness rewrite.

## Files to Create/Modify

| File | Action |
|---|---|
| `web/extender.js` | modify |
| `tests/prompt-enhancement.test.mjs` | modify |

## Unit Test Requirements

Categorization: TestType `unit` (widget logic in a stubbed DOM, no browser); Speed `fast`; Determinism `deterministic`; no quarantine, no `manual` marker. Pure visual/styling assertions are out of scope; only the state→view mapping, the enable/disable logic and the identity/repaint invariants are specified (A6's geometry checks belong to step 13's browser lane).

### RED first (required before any implementation)

1. Author the new cases first. Run `node --test tests/prompt-enhancement.test.mjs` and record RED: `normalizeGuideList` produces rows without `guide_id`/`timing_mode`, there is no timing-mode control to select, `cardReviewState`-style labels lack the per-guide result line, and the repaint cases fail because focus/scroll are not restored.
2. Confirm the RED reason for each case is the missing behaviour, not a selector typo — in particular the "proposed never shown as applied" case must fail because the label is absent, and the repaint case must fail because `document.activeElement`/`scrollTop` are lost.
3. Implement, then confirm GREEN, and re-run the whole Node suite.

### Test Scenarios

1. **Identity and persistence.** A legacy clip with rows but no ids gains the deterministic `guide_id` backfill; saving and reloading reproduces them; removing row 2 and adding a row gives the new row a **fresh** id that never equals the removed one (`{guide}` identifiers stay attached to their rows); a **modern** row's raw `frame_idx`/`frame`/`timing_mode` round-trips unchanged even when invalid (no client clamp); `guide_schema: 2` is written on save; the cap keeps `Add Guide` disabled at three rows.
2. **Ownership toggling (local intent + pin-response adoption).** Selecting `PE chooses` on a Fixed row writes `timing_mode: "pe"`, keeps the authored frame value, and **builds exactly one pending toggle context** `{clip_id, guide_id, image_id, authored_frame, frame_count, revision, fingerprint}` (the step-12 sender transmits it; this step asserts the context, never the transport); selecting `Fixed` back builds one context and, when the **stubbed** response carries a pinned `guide_updates` value, adopts **that** value — and adopts nothing when the response carries none. A stubbed response whose context no longer matches the current authored state is ignored.
3. **Authored value is never rewritten by a render.** A `done` payload with proposed/applied frames does not change the authored `frame_idx` on any row (asserted against the widget value and the persisted state), and a payload arriving while an uncommitted value sits in the field does not overwrite it.
4. **Distinct proposed vs applied.** With `proposed_frame: 264` and `applied_frame: null`, the result line reads `PE chooses · Proposed frame 264 (11.00 s)` and the word Applied appears nowhere for that row; after a `done` payload with `applied_frame: 264` the line reads `PE chooses · Applied frame 264 (11.00 s)`; a `lifecycle: "previous"` row reads Previous and is visibly not current; a `null` renders as "no proposal"/"not applied" and never as `0`.
5. **Per-card review state.** Proposed / Applied / Previous / Out of date render on exactly the clips they describe, an uncovered clip renders no proposal label, and a failed payload never marks a clip Applied (the existing label assertions carry into the new element).
6. **Repaint stability.** Focus on the timing-mode select, the frame field and the card prompt survives a repaint; the guide row's and prompt area's `scrollTop` survive a repaint; the enhanced-prompt text selection survives a payload-arriving repaint. (Asserted on the stub's `scrollTop`/selection/focus fields, no geometry.)
7. **Aligned frame count parity (B2).** The parity vector is asserted against the backend formula recomputed independently in the test — `(15.0, 362)`, `(15.01, 362)`, `(8.0, 192)`, `(4.75, 124)`, `(11.0, 277)`, `(0.9375, 22)` — including the half-to-even case that a naive `Math.round` gets wrong, and the guide **timestamps** are asserted separately as `index / 24` (114 → 4.75 s, 132 → 5.50 s, 264 → 11.00 s), never as a duration→frame conversion. The clamp hints shown by the frame field follow the payload's `frame_count` when present and the parity-checked fallback otherwise.
8. **Local intent vs transport (R1-B8).** This step's assertions stop at the local intent and the stubbed pin response; the actual POST, its ordering, replay fence and foreign-owner rejection belong to step 12's transport oracle. A step-10 test that asserts a transport call would be out of ownership.
9. **Mode rules.** In Off the proposal controls are hidden while the guide inputs stay enabled; in Automatic the Manual action controls are hidden while the guide inputs stay enabled; the strip never obscures or disables another region's controls.
10. **No regression.** Every existing test in the module stays green, including the region/lifecycle, seed, approval-carrier, completion and blocked-payload suites.

### Dependencies to Mock

The stubbed DOM and the stubbed host/HTTP surface the module already installs. No browser, no server, no provider, no GPU.

### State Verification

The persisted clip state (the hidden widget value / `clips` state) carries the new row members; a repaint never mutates the authored value; the declaration sender is counted (one call per toggle, none for an unchanged value).

### Run Command

```
node --test tests/prompt-enhancement.test.mjs
node --test tests/*.test.mjs
```

Every command above is a development run, not a gate receipt; a receipt-bearing run (any result recorded as evidence) follows D-16: one isolated child environment (`HOME`/`USERPROFILE`, `XDG_CACHE_HOME`, `TORCH_HOME`/`HF_HOME`, `TMP`/`TEMP` and the ComfyUI user root inside one run-temp root), **no** credential variable in the child, `H3_EXTENDER_SOURCE` pointed at the clean worktree, and a clean `git status --porcelain` with the delivered commit named. Step 15 reads such a receipt back and never re-runs the gate to substitute for a missing one.

## Test Ownership

group: fl2va-guide-strip-lifecycle
action: modify
contracts: A2 (row identity and authored/resolved display), A3 (per-card review state), A6 (identifiers and focus/scroll/selection persistence)
files: tests/prompt-enhancement.test.mjs

unit: js-prompt-enhancement-region
covers: web/extender.js (modern guide rows and deterministic legacy ids, the timing-mode control and its declaration, the authored frame field, the per-guide timing-result line, the per-card review state, repaint focus/scroll/selection restoration, the preserved add/replace/remove identifiers)
consumers: the PE in-flow layout step (11), the states/declaration-sender step (12), the browser hit-test lane (13), the example graphs and docs (14)
build-units: tests/prompt-enhancement.test.mjs

**Affected test paths:** `tests/prompt-enhancement.test.mjs` (mode: add).

## Acceptance Criteria

1. Every guide row carries a stable `guide_id` (one-time deterministic for a legacy row, fresh and never recycled for an added row, never reassigned after removal) and an explicit `timing_mode`; `guide_schema: 2` is persisted with the rows; a modern row's raw values are never clamped or coerced on the client.
2. The timing-ownership control flips ownership, keeps the authored value, builds exactly one bounded toggle context, and adopts only a backend-pinned value whose context still matches the current authored state.
3. The authored frame field is never rewritten by a render or by a payload, an uncommitted edit is not overwritten by a repaint, and the aligned bound is a hint rather than a rewrite.
4. The per-guide result line distinguishes Fixed, Proposed, Applied and Previous, and a proposed frame is never displayed as applied.
5. The per-card review state renders Proposed / Applied / Previous / Out of date on exactly the clips they describe, with no label for an uncovered clip.
6. Card height, scroll position, text selection and keyboard focus survive repaints; the existing add/replace/remove identifiers and behaviours are preserved.
7. The displayed timing comes from the payload's per-clip `frame_count` when present, and the fallback helper matches the backend alignment exactly on the shared parity vector (including half-to-even); guide timestamps are `index/24`.
8. Off and Automatic keep their declared view rules and never disable the authored guide inputs.
9. The full Node suite is green with zero failures.

## Premise references

G12 (the guide strip at `web/extender.js:6305-6519`: normalization `6306`, cap `6344-6349`, empty slot `6370-6390`, editor `6422-6430`, remove `6446-6465`, numeric field `6474-6499`, replace `6501-6517`, repaint `6497`), G4/G14 (cap, clamp, row shape and the browser mirror at `web/extender.js:42,1096-1109`), G1 (the aligned count mirror at `1083-1088`). Spec: `## Frontend` (element inventory for `clip`, the typed contract's guide members, Clip cards), `## Timing, guide rows, and schedule` (Row schema, Fixed pinning), A2, A3, A6.

## Boundary declaration

Durable/stateful boundary: **the browser-side clip payload** (the `clips` state and its persisted widget value) — this step is its writer for the guide rows, and it must never rewrite the authored frame from a render, never persist a proposed value, and never advance an approval or the head (declarations are only opened here; step 12 sends them). Presentation-only state (scroll, focus, selection, panel open) is deliberately not persisted. No file, cache root, environment variable or provider is touched from this step's tests.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | every existing test in `tests/prompt-enhancement.test.mjs` (the region/lifecycle, mode, seed, approval-carrier, completion, blocked-payload and label suites) and in `tests/prompt-scroll-preservation.test.mjs`; the media strip's First/Last controls and identifiers; the `+ Add Guide`/empty-slot/file-picker plumbing; the reference editor |
| Adds | identity/persistence, ownership toggling with the pinned-value adoption, the authored-value immutability cases, the proposed-vs-applied result matrix, the per-card review state, the repaint stability cases, the aligned-count parity and the mode-rule cases |
| Harness-change | none (reuses the module's existing stubbed-DOM harness; no rewrite of a passing test module) |
| Quarantine | none |

## Rollback

Reverting restores rows without `guide_id`/`timing_mode` and removes the timing controls and the per-guide result line. A clip saved with the new members then normalizes them away (the backend's legacy path treats them as unknown/legacy rows), so a reverted build keeps working with authored-only rows; the authored indices are preserved because they were never rewritten. Revert order: step 12, then step 11, then this step.
