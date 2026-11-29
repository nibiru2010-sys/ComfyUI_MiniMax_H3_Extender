# Step 11 — In-flow Prompt Enhancement region, prompt readability and clipboard-only Copy

## Step metadata

- Plan step: 11 (id `CA03-11`)
- Wave: 3 (frontend)
- Complexity: `standard`
- Touches: `web/extender.js`, `tests/prompt-enhancement.test.mjs`
- Depends on: step 10
- Dependency reason: `resource` — same two files
- Parallel: none (level B of wave 3)

## Objective

Take the Prompt Enhancement panel out of the overlay: it becomes an in-flow, keyboard-reachable, expandable region that never obscures another control and keeps the media strip reachable above it, the review text becomes comfortably readable (selectable, resizable, expandable, position-preserving), and **Copy** uses the clipboard only — writing no authored text, no cache entry, no approval and no head revision.

## Implementation Details

### File: web/extender.js (modify)

1. **The body leaves the overlay.** `enhancementBody` (`web/extender.js:9437-9453`) currently sets `position: absolute; top: 100%; left/right: 0; zIndex: 40; maxHeight: 330px; overflowY: auto; boxShadow`. Change to an in-flow block that participates in the node's own layout: `position: static` (or `relative` for its own children), no `top/left/right/zIndex/boxShadow`, a `maxHeight` with internal scroll instead of a floating panel, and an explicit `marginTop` that does not overlap the summary row. The collapsed region's reserved height (`7404`) becomes the summary row's own flow height, so collapsing and expanding changes the node body's height instead of covering the cards below. The media strip stays physically above the panel and each clip's First/Last group stays aligned with its card (no region reorder).

2. **Expand / collapse as an in-flow group.** `extender.prompt-enhancement.panel` keeps its identifier and becomes the disclosure control (role `group`, verbs `expand`/`collapse`) with `aria-expanded` reflecting the state and a keyboard-reachable activation; `collapsed`/`open-in-flow` are FE presentation states only and never plan states. Expanding never disables, hides or covers another region's controls, and the expanded body scrolls internally rather than pushing controls past the viewport.

3. **Readable review text.** The per-clip view `extender.clip.{clip}.enhanced-prompt` becomes a read-only, selectable text field (role `text_field`, verbs `focus`, `scroll`) with:
   - `resize: vertical` and a sensible min/max height, plus internal vertical scroll so an 8,000-character proposal is readable without truncation (no display cap is reintroduced);
   - `extender.clip.{clip}.expand-prompt` as a keyboard-reachable Expand/Collapse button that toggles `collapsed-text`/`expanded-text` (FE presentation only), moves no approval and no authored value;
   - preserved scroll position, selection range and focus across repaints (already captured in step 10; this step extends it to the expanded/collapsed transition so toggling does not lose the reading position).

4. **Copy becomes clipboard-only.** Replace `copyEnhancementEntryToClip` (`web/extender.js:8292-8306`, which writes `clip.prompt` at `8298` and marks the proposal changed at `8303`) with `copyEnhancementTextToClipboard(node, runtime, clipId)`:
   - the button is re-identified as `extender.clip.{clip}.copy-text` with the label **Copy text** and a title stating it copies to the clipboard only;
   - it writes the shown text through `navigator.clipboard.writeText(...)` (the only effect) and nothing else: no `clip.prompt` assignment, no prompt-input value write, no `markEnhancementChanged`, no `updateHidden` of authored state, no cache call, no approval change, no head/declaration;
   - on success it shows a bounded status line ("Text copied to the clipboard") that does not alter the approval state; on failure (an unavailable clipboard, a rejected promise, no clipboard API) it reports a bounded failure message and leaves Approve enabled and every label unchanged;
   - the previous `copy-to-source` identifier and its write path are removed, not aliased, so no hidden code path can still mutate the authored text.
4b. **The shared Copy selector is part of this replacement (R1-B1).** `tests/prompt-enhancement.test.mjs:26` defines one helper (`clipCopyToSource(id)`) that four assertions share — `:670` (the per-card button exists), `:976` (disabled while no proposal), `:1132` (disabled for an uncovered clip) and `:1139` (the click that used to mutate) — and the module's stubbed host resolves the identifier from it. This step updates that one helper to the new identifier (`clipCopyText(id)` → `extender.clip.${id}.copy-text`) **inside the authorised Copy replacement**, and carries the four call sites' semantics into the successor: the button exists for every card, is disabled with no proposal and for an uncovered clip, and a click copies without mutating anything. No other shared selector, harness function or test helper is renamed, and no assertion outside the authorised Copy block is edited.
4c. **The panel/card checks around the replaced overlay test stay (R1-B1).** `tests/prompt-enhancement.test.mjs:1622-1646` also asserts that the general settings row is in flow (not absolute), that the card row is the horizontal scroll region (`overflowX: "auto"` with a positive height), that **no** card element is absolutely positioned, and that the authored prompt's `scrollTop: 120` **and** `scrollLeft: 7` survive a repaint. Those assertions move into the in-flow successor unchanged — the horizontal scroll of the authored prompt is explicitly retained, not dropped with the overlay assertion.

5. **Approve/Prepare/Regenerate semantics unchanged.** The action controls' enablement matrix, the in-flight disabling with a stated reason, the one-shot request ids and the payload correlation are untouched by this step (they are extended in step 12).

6. **Automatic / Off view rules.** Automatic hides the Manual action controls; Off hides the proposal controls and keeps the authored inputs — the in-flow layout must not change which controls exist in each mode, only where they are laid out.

7. **Unchanged:** the state route, the carrier, the submission plumbing, the card structure outside the review block, the media strip, the guide strip from step 10, and every Ref2VA/Off surface.

### File: tests/prompt-enhancement.test.mjs (modify)

Two superseded expectations are replaced here (R3 and R4 in the plan's dispositions) and the step's own additions land in the same module.

## Files to Create/Modify

| File | Action |
|---|---|
| `web/extender.js` | modify |
| `tests/prompt-enhancement.test.mjs` | modify |

## Unit Test Requirements

Categorization: TestType `unit` (widget logic and DOM structure in the stubbed DOM; no geometry, no browser); Speed `fast`; Determinism `deterministic`; no quarantine. Pure visual/styling judgements are excluded; the hit-test/geometry half of A6 belongs to step 13.

### RED first (required before any implementation)

1. Author `test_copy_text_does_not_mutate_source_or_approval` and the in-flow successor first.
2. Run `node --test tests/prompt-enhancement.test.mjs` and record RED: today Copy writes `clip.prompt` and marks the proposal changed (so the new "authored text unchanged" assertion fails), the panel body still sets `position: absolute` (so the in-flow assertion fails), and the `copy-text` identifier does not exist.
3. Confirm each RED reason is the superseded behaviour, not a missing selector; then implement and re-run the full Node suite.

### Test Scenarios

1. **`test_copy_text_does_not_mutate_source_or_approval`** (named successor). With a ready proposal: click `extender.clip.{clip}.copy-text`; assert the clipboard double received the exact shown text; assert `state().clips[i].prompt` and the clip's prompt input are **unchanged**; assert the proposal status is still `ready` (not `changed`), the approval identity and any approval generation are unchanged, `cardReviewState` is unchanged, and Approve is still enabled with unchanged labels; assert no head/declaration call was made. Then with a rejecting clipboard: a bounded failure message is shown, no state changed, Approve still enabled, labels unchanged.
2. **In-flow successor (R4).** `test_pe_region_is_in_flow_and_keeps_scroll_and_selection`: the panel body carries no `position: absolute`, no `zIndex` overlay and no `top/left/right` offsets; expanding the panel adds height to the region's own flow instead of covering the card column; the media strip's First/Last controls remain present and enabled while the panel is open; the review text is selectable/resizable (`resize: vertical`) and its scroll position and selection survive a collapse/expand cycle; the expand/collapse control is keyboard activatable and reflects `aria-expanded`; expanding changes no approval and no authored value. **The retained panel/card checks are asserted in the same successor**: the general settings row is not absolutely positioned, the card row keeps `overflowX: "auto"` with a positive height, no card element is absolutely positioned, and the authored prompt's `scrollTop` **and** `scrollLeft` survive a repaint (the `:1622-1646` assertions, carried unchanged).
2b. **The shared selector's four call sites.** The successor also carries the four `clipCopyToSource` call sites' semantics under the new identifier: the per-card Copy button exists, is disabled with no proposal, is disabled for an uncovered clip, and a click copies without mutating — asserted through the updated helper, so the shared selector cannot go stale while other assertions silently test a removed element.
3. **Readability.** An 8,000-character proposal is rendered completely (length asserted on the element's text), the element scrolls internally, and Expand/Collapse toggles only the presentation state.
4. **Identifiers.** `extender.prompt-enhancement.panel`, `...mode`, `...prepare`, `...regenerate-all`, `...approve`, `...status` and `extender.clip.{clip}.enhanced-prompt` all still resolve; `extender.clip.{clip}.expand-prompt` and `extender.clip.{clip}.copy-text` are the new members; the removed `copy-to-source` identifier resolves to nothing.
5. **Mode rules unchanged.** In Off the proposal controls are hidden and the authored inputs stay enabled; in Automatic the Manual actions are hidden; neither mode changes because of the layout move.
6. **No regression.** Every existing test in the module stays green apart from the two superseded expectations replaced here.

### Dependencies to Mock

The stubbed DOM and host, plus a clipboard double (`navigator.clipboard.writeText` that resolves or rejects). No browser, server, provider or GPU.

### State Verification

Authored clip text, the proposal status, the approval identity/generation and the card labels are asserted unchanged after Copy; the declaration/head counters are asserted at zero for a Copy; the panel's presentation state is asserted not to touch any plan state.

### Run Command

```
node --test tests/prompt-enhancement.test.mjs
node --test tests/*.test.mjs
```

Every command above is a development run, not a gate receipt; a receipt-bearing run (any result recorded as evidence) follows D-16: one isolated child environment (`HOME`/`USERPROFILE`, `XDG_CACHE_HOME`, `TORCH_HOME`/`HF_HOME`, `TMP`/`TEMP` and the ComfyUI user root inside one run-temp root), **no** credential variable in the child, `H3_EXTENDER_SOURCE` pointed at the clean worktree, and a clean `git status --porcelain` with the delivered commit named. Step 15 reads such a receipt back and never re-runs the gate to substitute for a missing one.

## Test Ownership

group: fl2va-pe-layout-copy
action: modify
contracts: A3 (review display, Expand/Copy/Approve), A6 (in-flow layout and focus/scroll preservation, DOM half)
files: tests/prompt-enhancement.test.mjs

unit: js-prompt-enhancement-region
covers: web/extender.js (the in-flow panel and its disclosure control, the resizable/selectable/expandable review text, the clipboard-only Copy and its bounded failure, the removed copy-to-source write path)
consumers: the states/declaration-sender step (12), the browser hit-test lane (13), the docs (14)
build-units: tests/prompt-enhancement.test.mjs

**Affected test paths:** `tests/prompt-enhancement.test.mjs` (mode: replace-semantic + add).

## Acceptance Criteria

1. The Prompt Enhancement body is in-flow: no absolute positioning, no overlay z-index, no occlusion of another region's controls, and the media strip stays reachable above it in both viewport shapes.
2. The review text is read-only, selectable, vertically resizable, internally scrollable, keyboard-expandable, and its scroll position and selection survive collapse/expand and repaints.
3. Copy writes the clipboard only: no authored text, prompt input, proposal status, approval, cache entry, declaration or head revision changes; a clipboard failure is reported without disabling Approve and without changing any label.
4. The `copy-to-source` write path is removed rather than aliased.
5. The action-control enablement matrix, the in-flight disabling and the Automatic/Off view rules are unchanged.
6. The full Node suite is green with zero failures.

## Premise references

G13 (Copy writes `clip.prompt` at `web/extender.js:8292-8306` (`8298`, `8303`); the absolutely positioned panel at `9438`; the collapsed reservation at `7404`), G12 (card structure and repaint path). Spec: `## Frontend` (region inventory: `pe` and `clip` elements; Clip cards 3; the PE panel element note), `## Resolved invariants` 8 (approval is not a load promise, and Copy is not an approval action), A3, A6.

## Boundary declaration

Durable/stateful boundary: **the browser-side clip payload and the proposal/approval display state.** This step narrows the set of writers: Copy stops being a writer of authored state entirely, and the panel becomes presentation-only. It persists no new member, opens no declaration, and touches no cache file, credential or provider. The only durable claims are negative (nothing is written by Copy, nothing by Expand/Collapse), which the tests assert as absent side effects.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | `tests/prompt-enhancement.test.mjs::test Proposed, Applied and Out of date land on exactly the clips they describe` (`:1119-1167`) — **only** its copy-to-source block at `:1138-1147` is superseded (Copy now writes the clipboard and stales nothing); its Proposed/Applied/uncovered/never-Applied label assertions are preserved unchanged in the same test, and the shared helper at `:26` plus its four call sites (`:670`, `:976`, `:1132`, `:1139`) are updated to the new identifier inside this same authorised replacement. `tests/prompt-enhancement.test.mjs::test the panel stays an overlay, the cards keep their scroll region and prompt state survives` (`:1617-1651`) — superseded by the in-flow successor here **plus** the named A6 hit-test successor in step 13; its scroll/selection-persistence assertions (including the authored prompt's `scrollLeft`) and its `:1622-1646` panel/card checks carry into both. Detection power: the retired expectations asserted the overlay and the copy-to-source mutation, both of which the spec withdraws; the successors assert the withdrawal (nothing mutated, nothing covered) and keep the persistence guarantees. No other selector-only amendment is introduced, and no assertion outside these two authorised blocks is edited |
| Preserves | the label assertions inside `:1119-1167` (Proposed/Applied/uncovered/never-Applied-on-failure); `tests/prompt-scroll-preservation.test.mjs` unchanged; the full-text/no-cap assertion (`:1067`); the action-family enablement (`:963`), envelope submission (`:1017`), seed and completion suites; every panel/region lifecycle test other than the superseded one |
| Adds | `test_copy_text_does_not_mutate_source_or_approval` (named successor) with its clipboard-failure branch, the in-flow successor with its collapse/expand focus/scroll/selection cases, the 8,000-character readability case, the identifier matrix and the mode-rule re-assertion |
| Harness-change | none |
| Quarantine | none |

## Rollback

Reverting restores the overlay panel and the copy-to-source mutation. Nothing persisted by this step becomes unreadable — the in-flow layout and the clipboard Copy add no stored member; the removed `copy-to-source` identifier simply returns. Revert order: step 13 (the hit tests that assert in-flow geometry), then step 12, then this step.
