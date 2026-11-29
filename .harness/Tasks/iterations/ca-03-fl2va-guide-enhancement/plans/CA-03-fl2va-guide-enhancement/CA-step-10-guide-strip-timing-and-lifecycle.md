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

1. **Row identity and normalization.** `normalizeGuideList` (`web/extender.js:1096-1112`) and `newClip`'s guide container gain the modern row shape `{guide_id, frame, frame_idx, timing_mode}`:
   - a row that already carries a `guide_id` keeps it verbatim (it is the stable identity, not a row index);
   - a legacy row without one gets a deterministic id derived from the clip id and the row's ordinal at first normalization, then persisted, so a removed id is never reassigned and a reload reproduces the same ids;
   - `timing_mode` defaults to `"fixed"` for a legacy row and is preserved verbatim when present (an unknown value is surfaced as an error state rather than silently coerced);
   - `guide_schema: 2` is written beside the clip's `guides` array on save, and the existing three-row cap (`MAX_FL2VA_GUIDES`) and ±clamp of the authored value are kept;
   - the aligned frame count still comes from `h3FrameCountForDuration` (`1083-1088`), which must stay numerically identical to the backend's `_duration_to_frames` (asserted cross-module by a test that recomputes both from the same durations).

2. **Timing-ownership control (per row).** Add a `select` with identifiers `extender.clip.{clip}.guide.{guide}.timing-mode` and exactly two options, `Fixed` and `PE chooses`. Selecting it:
   - flips `timing_mode` on that row and persists it;
   - opens a pending declaration (step 12 sends it) and, on the response, adopts the backend-pinned authored value from `guide_updates` when present (this is the only path that may change `frame_idx` on a toggle);
   - leaves the authored value untouched in every other case, and never adopts a proposed value.

3. **Authored frame field.** The existing numeric field (`6474-6499`) is re-identified as `extender.clip.{clip}.guide.{guide}.frame` with role `text_field` (verbs `focus`, `set_value`), keeps the min/max/step and clamp, and gains: an explicit label naming it the **authored** index, a `title` stating that rendering never rewrites it, and a guard so a repaint never overwrites the field while it holds a value the user typed but has not committed (the committed value is what persists).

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

1. **Identity and persistence.** A legacy clip with rows but no ids gains deterministic `guide_id`s; saving and reloading reproduces them; removing row 2 and adding a row does not reuse the removed id (`{guide}` identifiers stay attached to their rows); `guide_schema: 2` is written on save; the cap keeps `Add Guide` disabled at three rows.
2. **Ownership toggling.** Selecting `PE chooses` on a Fixed row writes `timing_mode: "pe"`, keeps the authored frame value, and opens exactly one pending declaration; selecting `Fixed` back sends one declaration and, when the response carries a pinned `guide_updates` value, adopts **that** value — and adopts nothing when the response carries none.
3. **Authored value is never rewritten by a render.** A `done` payload with proposed/applied frames does not change the authored `frame_idx` on any row (asserted against the widget value and the persisted state), and a payload arriving while an uncommitted value sits in the field does not overwrite it.
4. **Distinct proposed vs applied.** With `proposed_frame: 264` and `applied_frame: null`, the result line reads `PE chooses · Proposed frame 264 (11.00 s)` and the word Applied appears nowhere for that row; after a `done` payload with `applied_frame: 264` the line reads `PE chooses · Applied frame 264 (11.00 s)`; a `lifecycle: "previous"` row reads Previous and is visibly not current; a `null` renders as "no proposal"/"not applied" and never as `0`.
5. **Per-card review state.** Proposed / Applied / Previous / Out of date render on exactly the clips they describe, an uncovered clip renders no proposal label, and a failed payload never marks a clip Applied (the existing label assertions carry into the new element).
6. **Repaint stability.** Focus on the timing-mode select, the frame field and the card prompt survives a repaint; the guide row's and prompt area's `scrollTop` survive a repaint; the enhanced-prompt text selection survives a payload-arriving repaint. (Asserted on the stub's `scrollTop`/selection/focus fields, no geometry.)
7. **Aligned frame count parity.** `h3FrameCountForDuration(15)` is 362 and `(4.75)` is 114, and the same function's values equal the backend alignment formula recomputed independently in the test (the clamp bounds shown by the frame field follow it).
8. **Mode rules.** In Off the proposal controls are hidden while the guide inputs stay enabled; in Automatic the Manual action controls are hidden while the guide inputs stay enabled; the strip never obscures or disables another region's controls.
9. **No regression.** Every existing test in the module stays green, including the region/lifecycle, seed, approval-carrier, completion and blocked-payload suites.

### Dependencies to Mock

The stubbed DOM and the stubbed host/HTTP surface the module already installs. No browser, no server, no provider, no GPU.

### State Verification

The persisted clip state (the hidden widget value / `clips` state) carries the new row members; a repaint never mutates the authored value; the declaration sender is counted (one call per toggle, none for an unchanged value).

### Run Command

```
node --test tests/prompt-enhancement.test.mjs
node --test tests/*.test.mjs
```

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

1. Every guide row carries a stable `guide_id` (deterministic for a legacy row, never reassigned after removal) and an explicit `timing_mode`; `guide_schema: 2` is persisted with the rows.
2. The timing-ownership control flips ownership, keeps the authored value, sends exactly one declaration, and adopts only a backend-pinned value when the response provides one.
3. The authored frame field is never rewritten by a render or by a payload, and an uncommitted edit is not overwritten by a repaint.
4. The per-guide result line distinguishes Fixed, Proposed, Applied and Previous, and a proposed frame is never displayed as applied.
5. The per-card review state renders Proposed / Applied / Previous / Out of date on exactly the clips they describe, with no label for an uncovered clip.
6. Card height, scroll position, text selection and keyboard focus survive repaints; the existing add/replace/remove identifiers and behaviours are preserved.
7. Off and Automatic keep their declared view rules and never disable the authored guide inputs.
8. The full Node suite is green with zero failures.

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
