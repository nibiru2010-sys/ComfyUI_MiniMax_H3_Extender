# Step 06 — Review-first region, clip-card review surface and the bulk seed control

## Step metadata

- Plan step: 6 (id `CA02-06`)
- Wave: 4
- Complexity: `expert`
- Touches: `web/extender.js`, `tests/prompt-enhancement.test.mjs`, `tests/batch-seeds.test.mjs`
- Depends on: 1, 5
- Dependency reason: behavior — the region drives the prompt-only submission and in-flight lifecycle of step 5 and the appended bulk-seed widget of step 1; the seed-advance rule reads the payload sets the node now reports (steps 3/4) and the submission classification step 5 installs. resource — `web/extender.js` is shared with step 5 and must be edited in a later wave.

## Objective

Rebuild the Extender's prompt region around the approved hierarchy — the user brief and the bulk seed control in the general area, the system prompt inside Prompt Enhancement, one immediate action family (Prepare / Regenerate one / Regenerate all), no visible refresh counter — and put the full generated text on the clip card where the clip is edited, labelled Proposed / Applied / Out of date, with an explicit Copy to clip prompt. Bind the bulk seed control to the native widget with an advance rule that changes a clip's seed only when that clip actually renders.

## Implementation Details

### File: web/extender.js (modify)

1. **Field hierarchy (the field move).**
   - The scene brief control (`enhancementBrief`, built at `web/extender.js:7953-7976` and appended to the panel body at `:8040-8047`) moves into the general area above the card row: it joins the new general settings row in `root.append(toolbar, enhancementPanel, refinePanel, refsSection, cards, …)` (`web/extender.js:8194`) and takes the manifest id `extender.general.user-prompt` (replacing `extender.prompt-enhancement.brief`). Its sync contract with the native `scene_brief` widget is unchanged (`web/extender.js:7969-7976`, hydration at `:7110`).
   - The bulk seed control is a checkbox `extender.general.randomize-clip-seeds` in that same general row, bound to the native `bulk_randomize_seeds` widget from step 1, hidden natively with `hideNativeWidget` exactly like the mode/brief controls (`web/extender.js:7571-7581`). Its tooltip states that On randomizes the seed of every non-validated clip for the next real render and Off restores the per-clip behaviour.
   - The system prompt moves into the Prompt Enhancement body: hide the native `enhancement_system_prompt` widget (`web/extender.js:7563`, currently left native and visible) with the existing `hideNativeWidget` helper (`web/extender.js:2026-2068`, which also honours the Nodes 2.0 path at `:2036-2039`) and render a textarea `extender.prompt-enhancement.system-prompt` in the panel body. When that input is linked (the normal Prompt Library wiring) the control is read-only, states that the value comes from the linked node, and mirrors the linked value; when it is unlinked the control writes the native widget like the brief control does. A linked enhancement text input must never be written by the UI. Hiding the native row never changes resolution: the graph link, not the widget row, supplies the value at submission time, and the region mirrors the resolved value so nothing becomes unreachable.
   - The enhancement model becomes a linked-only indicator: hide the native `enhancement_model` widget (`web/extender.js:7564`) with the same helper and render a read-only line in the panel body showing the resolved model value and, when empty, a hint naming the `LLMModelPicker` `model` output as the expected link. There is no free-text model editor (P-spec-07; the picker's `base_url` output is never used) — the picker node keeps its own native selection UI.
   - The disclosure sentence (`ENHANCEMENT_DISCLOSURE`, `web/extender.js:7201-7202`) stays in the panel body.

2. **Action family; the refresh control is removed.**
   - Remove the `↻ Refresh` button and the `enhancement_refresh` increment (`web/extender.js:7984-7995`) and remove the read-only `View prompts` preview (`:7997-8006`, `:8034-8047`) — the review text now lives on the cards (item 4).
   - Three controls in the panel: `extender.prompt-enhancement.prepare` ("Prepare prompts"), `extender.prompt-enhancement.regenerate-all` ("Regenerate all"), `extender.prompt-enhancement.approve` ("Approve and generate"). The existing Approve control (`:8008-8017`) is re-identified to the manifest id and calls the unchanged approval submission (`submitEnhancementApproval`, `:7496-7541`); the two new controls call step 5's `submitPromptOnlyAction` with a `prepare` and a `regenerate`/`all` envelope. The per-clip `extender.clip.{clip_id}.regenerate` control from the same family is added with item 4.
   - Enablement: Prepare is offered whenever the current proposal is missing or out of date (whole-set prepare); Regenerate all and per-clip Regenerate are offered only when a complete current proposal exists; Approve is offered only in the `ready` state of Review first. Every control for a node is disabled while that node has an in-flight refresh (step 5) and while a submission is pending. Mode guidance names the supported path (Ref2VA + Motion Off + full_batch, no wired Prompt Pack) before Run when the local state already contradicts it.
   - `enhancement_refresh` stays a native, hidden, constant input: no control increments it, it remains a `base_fingerprint` component (`extender.py:5648-5661`, widget at `extender.py:6223-6231`) so legacy proposals keep matching after the upgrade (spec R1-M3). The panel must not display any refresh counter.

3. **Status machine.** `ENHANCEMENT_STATUSES` (`web/extender.js:7195`) becomes the approved lifecycle vocabulary: `idle`, `preparing`, `queued`, `ready`, `regenerating`, `rendering`, `applied`, `out_of_date`, `error`, plus the existing any-to-`off` clear (`clearEnhancementUi`, `:7302-7319`). `enhancementStatusLabel` (`:7365-7385`) and `paintEnhancementRegion` (`:7427-7461`) map every state to its label, and the transitions follow the spec's manifest table (including `preparing → queued` when the prompt waits behind other work and `ready → out_of_date` on a source edit or after Copy). The status span keeps `role="status"`/`aria-live="polite"` (`web/extender.js:7888-7898`).

4. **In-card review surface.** For each clip card, after the editable prompt textarea (`web/extender.js:6342-6388`, inside the card build called from `render()`):
   - a read-only review block `extender.clip.{clip_id}.enhanced-prompt` that renders the full entry text for that clip (whitespace preserved, selectable, its own scroll area, `overflow-wrap` so a long token cannot overflow the card), with the state label `Proposed`, `Applied` or `Out of date`;
   - a `extender.clip.{clip_id}.regenerate` button ("Regenerate this clip") calling step 5's `submitPromptOnlyAction` with a `regenerate`/clip envelope, enabled by the matrix above;
   - a `extender.clip.{clip_id}.copy-to-source` button "Copy to clip prompt" that writes the shown text into the editable textarea **only on click**, then marks the proposal `out_of_date` as a source edit (the same transition a manual card edit triggers, `markEnhancementChanged(runtime, "clips/references")`, `web/extender.js:7320-7336`);
   - `Applied` is shown only for the clips named by the matching render payload (the payload's applied clip ids) and never for a failure, a stale payload or another run;
   - no automatic write-back into card text on any path; nothing is rendered as HTML (`textContent` only, as at `:7407-7412`).
   - **Remove the display cap:** delete `ENHANCEMENT_PROMPT_LIMIT` (`web/extender.js:7199`) and its use in the preview (`:7412`). The status/notice messages keep their own bound (`ENHANCEMENT_MESSAGE_LIMIT`, `:7200`). Provider-side bounds are unchanged (the 8,000-character validation at `prompt_enhancement.py:1452-1457` stays the only text bound, and it is an input bound, not a display cap).

5. **Bulk seed policy and the advance rule (the control's whole contract).**
   - **Binding and storage.** The checkbox reads and writes the native `bulk_randomize_seeds` widget (step 1) plus `runtime.bulkRandomizeSeeds`. The widget value is what serializes into `widgets_values`, so the toggle state **survives a workflow/project reload** — that is the storage, and there is no separate transient flag and no restore store, because the per-clip policies are never modified. While the toggle is On, a newly created clip of the active timeline receives a fresh seed when it is created.
   - **What On means.** While On, every non-validated clip of the **active** timeline receives a fresh seed for each admitted render **regardless of its per-clip policy** — a `fixed` clip is temporarily overridden, its stored policy untouched. With Off, the per-clip policy is what runs: `randomize`/`increment`/`decrement` advance, `fixed` does not. Off leaves the most recent displayed seed in place. Validated clips and the inactive timeline (`runtime.state.mode_clips`) are never touched in either direction.
   - **Admission (`jsonWidget.afterQueued`, `web/extender.js:8381-8424`).** The blanket loop `for (const clip of runtime.state.clips) if (!clip.validated) advanceSeedAfterGenerate(clip)` (`:8398-8402`) is replaced by a classification:
     - a prompt-only action submission (`prepare`/`regenerate`, step 5's direct path never reaches this hook at all) — nothing;
     - an **approval** submission (`enhancement.submission === "approve"`) — nothing: the carrier identity is that submission's input change (P-spec-14), and the approved proposal must re-render only the clips whose own prompt/reference/seed provenance changed;
     - a **resume** of an interrupted batch (`runtime.checkpointActive || runtime.checkpointInterrupted` from the last payload) — nothing: the `resume_nonce` (`:8980-8991`) is the submission's input change, and the completed clips must keep the seeds their checkpoints recorded;
     - a **deliberate generation** (an Off ordinary Queue, or an Automatic Queue whose `beforeQueued` token step 5 writes) — advance every non-validated clip of the active timeline by its policy (`advanceSeedAfterGenerate`, `:2265-2281`), remembering each clip's pre-submission seed;
     - **bulk On** — instead of the policy step, roll a fresh random seed for every non-validated clip of the active timeline, remembering the pre-submission seed, for any render submission;
     - every branch records `{clipId -> {seed, seed_mode}}` in one admission snapshot beside the in-flight registry.
   - **Completion (`nodeType.prototype.onExecuted`, `:8882-9029`, seed block `:8926-8940`).** The backend's own report is the authority: `generated` (1-based indices of the clips this execution sampled, mapped to the active timeline's stable clip ids), `cached_clip_ids` (clips served from a computed checkpoint) and `validated_clip_ids`. For every clip the payload reports as **sampled**, keep the admission value (the seed that was used). For every clip reported as **cached** or **validated** — and for every clip when the completion carries no render sets at all (a `ready`/`stale`/`error` payload), when a Full-Batch interrupt stopped before that clip, or when the execution settles as error/interrupted with no payload — restore the admission snapshot's pre-submission seed. That is what makes the rule "advance only what actually rendered": a reused peer, a validated clip, a failed request and an interrupted stretch never burn a seed, while every clip that did sample keeps its fresh value for the next generation.
   - **Consequences, stated.** (a) Two successive deliberate generations of the same clip sample distinct seeds — the admission advance guarantees the next generation's input differs, and the version-2 provenance (step 4) guarantees the old checkpoint cannot answer it. (b) A reused peer's seed is unchanged across the submission that reused it, so its checkpoint still matches — resume and peer reuse survive. (c) A `fixed` clip under Off keeps its seed across every submission, so it is reused until its prompt/references change. (d) Preparation, a stale approval, a provider failure and an interrupted stretch burn nothing. (e) The advance happens at admission (not only at completion) because ComfyUI can serialize a queued batch before the previous items execute (`:8393-8395`) — the completion confirmation is what then removes any advance the execution did not earn. (f) The seed is never part of the proposal identity (`prompt_enhancement.py` has no seed member).
   - **Outside the supported path (R1-N3).** The toggle is disabled with a guidance line when the resolved generation mode is FL2VA or Motion On (the supported enhancement path is Ref2VA + Motion Off + full_batch); its stored value is preserved, not cleared. Step 08 states that outside that path the toggle has no effect on the computed-reuse keys, because `bulk_randomize_seeds` is forwarded to the Ref2VA independent renderer only (step 4).

6. **Layout and scroll invariants.** The new general row and the in-card block change the widget's flow height: update `cardMinHeightForState`/`uiMinHeightForState`/`nodes2MinHeightForState` (`web/extender.js:60-124`) and `ENHANCEMENT_PANEL_HEIGHT` (`:7198`) so the card row and the reference strip are never clipped, keep the panel body as an overlay (`:7900-7916`), and keep the prompt scroll/caret preservation (`capturePromptUiState`/`restorePromptUiState`, `:5760-5826`) working across card rebuilds. No element may overlay card text.

7. **Manifest ids.** The manifest elements `extender.prompt-enhancement.panel` (the `<details>`, `:7864-7872`), `.mode` (`:7924-7951`), `.system-prompt`, `.prepare`, `.regenerate-all`, `.approve`, `extender.general.user-prompt`, `extender.general.randomize-clip-seeds`, `extender.clip.{clip_id}.regenerate`, `extender.clip.{clip_id}.enhanced-prompt`, `extender.clip.{clip_id}.copy-to-source` and `enhancement-model-picker.model` (the native picker keeps its own UI) all exist with the declared roles and verbs; the internal status span keeps its ai-nav id. Disabled states stay discoverable (the `disabled` attribute, as today).

### Files: tests/prompt-enhancement.test.mjs, tests/batch-seeds.test.mjs (modify)

`tests/prompt-enhancement.test.mjs`'s region/preview/refresh expectations encode the superseded shape and are replaced by the assertions of the new region; its lifecycle and execution-settle tests stay valid and are preserved. Its `vm.runInContext` harness at `tests/prompt-enhancement.test.mjs:1-406` is reused as-is.

`tests/batch-seeds.test.mjs` carries the CA-01 seed pins whose observable the new rule genuinely changes (see `Replaces` below): the queue-time advance stays observable for a deliberate generation, but the completion no longer keeps an advance for a clip the backend reported reused or validated. The module keeps every other pin — batch submission distinctness, the eight-submission advance, `randomize` changing every payload, increment/decrement wrap, validated-authority and imported-clip catch-up, the single hook install, the `fixed`+validated cache-identical case, state rehydration, the per-timeline next seed and the manual-fallback non-advance.

## Files to Create/Modify

| File | Action |
|---|---|
| `web/extender.js` | modify |
| `tests/prompt-enhancement.test.mjs` | modify |
| `tests/batch-seeds.test.mjs` | modify (one replaced completion pin) |

## Unit Test Requirements

Test type: `unit` (DOM/logic level, no browser); speed `fast`; determinism `deterministic`; no markers. Same harness pattern as `tests/batch-seeds.test.mjs:6-85`; `render` stubbed so the region and card builders can be driven directly; the submission path is step 5's and is stubbed at the `app.api` boundary.

### Test Scenarios

1. **Region inventory and hierarchy.** The panel contains the manifest controls with their exact ai-nav ids; the brief textarea and the bulk-seed checkbox live in the general area (not inside the panel body); the system-prompt control lives inside the panel; there is no element whose text matches a refresh counter and no control increments the `enhancement_refresh` widget.
2. **Linked inputs are read-only.** A linked `enhancement_system_prompt` renders a read-only control and a linked `enhancement_model` renders a read-only indicator; typing in neither writes the native widget; an unlinked system prompt is editable and syncs.
3. **Action enablement matrix.** With no proposal: Prepare enabled, Regenerate all and per-clip Regenerate disabled, Approve disabled. With a complete current proposal: Regenerate all and per-clip Regenerate enabled, Prepare still offered, Approve enabled only in `ready` of Review first. While a refresh is in flight for that node: every control disabled.
4. **Immediate actions.** Clicking Prepare submits one `prepare` envelope; Regenerate all one `regenerate`/`all` envelope; a card Regenerate one `regenerate` with that clip id — through step 5's submission function, with no queue call when a record is already in flight.
5. **Full text, no cap.** An 8,000-character synthetic prompt containing markup-like characters, Unicode, newlines, sparse logical tags and a tail marker is rendered in full in that clip's review block (length and exact bytes asserted, `textContent` only), the tail marker is present, and no ellipsis truncation is applied by the region.
6. **State labels and Copy.** A `ready` payload renders `Proposed` on exactly the covered clips; a `done` payload renders `Applied` only on the applied clip ids; a stale payload renders `Out of date` and disables Approve; clicking Copy writes the text into that clip's editable textarea, leaves the other clips untouched, and transitions the proposal to `out_of_date`; nothing is written without the click.
7. **Mode and guidance.** Switching to Off clears the region and the card review blocks; a locally unsupported combination (FL2VA, Motion On, `clip_by_clip`, wired Prompt Pack) shows the guidance naming the supported path before Run.
8. **Bulk seed: On, off, policies and storage.** With the toggle On, a non-validated `after: fixed` clip samples a **different** seed on two consecutive deliberate renders (a fresh roll per admitted render, policy untouched); with the toggle Off the same clip keeps its `fixed` seed across two renders and is reused; switching to Off leaves the most recently displayed seed; a reload with On still reports On from the native widget value; validated clips and the inactive timeline never change.
9. **Advance only what rendered (R1-B1).** Following a `done` payload: a clip reported in `generated` keeps its admission seed; a clip reported in `cached_clip_ids` only, and a clip in `validated_clip_ids`, each have their pre-submission seed restored; a `ready`/`stale`/`error` payload restores every clip; an `execution_error`/`execution_interrupted` settle restores every clip. A generation, then a one-clip prompt regeneration plus Approve (peers not advanced) leaves the peers' seeds equal to the ones their checkpoints recorded, so the review flow re-renders only the changed clip. A Full-Batch interrupt then a resume leaves the completed clips' seeds at the values they were rendered with.
10. **Layout invariants.** The panel body remains an overlay (opening it reflows nothing), the card row exposes a scroll region, and a prompt scroll/caret position survives a card rebuild.
11. **Off path parity.** With the mode Off the region is inert, the toggle is disabled-with-guidance only when the generation mode is unsupported, and the existing `afterQueued` advance behaviour of a deliberate Off generation is byte-identical to today (the preserved pins of `tests/batch-seeds.test.mjs`).

### Dependencies to Mock

- DOM stubs, a stubbed `render`, step 5's submission function observed at the `app.api` boundary, and synthetic backend payloads (including `generated`/`cached_clip_ids`/`validated_clip_ids`, `checkpoint_interrupted` and `resume_nonce`). No network, no host process.

### Run Command

```
node --test tests/batch-seeds.test.mjs tests/global-ref-remove-refresh.test.mjs tests/linked-resolution-cache.test.mjs tests/local-ref-future-clip.test.mjs tests/new-project.test.mjs tests/prompt-enhancement.test.mjs tests/prompt-scroll-preservation.test.mjs tests/prompt-regeneration-lifecycle.test.mjs
```

## Test Ownership

group: prompt-enhancement-region
action: modify
contracts: AC4 (review fidelity, field hierarchy, no visible counter), AC5 (bulk seed control and the advance rule), AC1 (immediate action family), AC3 (mode guidance)
files: tests/prompt-enhancement.test.mjs

group: ca01-batch-seeds-pin
action: modify
contracts: AC5 (advance confirmed only for the clips an execution actually sampled)
files: tests/batch-seeds.test.mjs

unit: js-prompt-enhancement-region
covers: web/extender.js (general-area brief and bulk-seed control, panel-owned system prompt and linked model indicator, Prepare/Regenerate one/Regenerate all action family with the refresh counter removed, the approved status machine, per-card full-text review with Proposed/Applied/Out of date and explicit Copy, removal of the 1,400-character display cap, layout and scroll invariants)
consumers: the Extender node UI inside ComfyUI's existing Queue; the submission lifecycle of step 5; the example graphs of step 7
build-units: tests/prompt-enhancement.test.mjs

unit: js-ca01-batch-seeds
covers: web/extender.js seed admission by submission kind (generation / approval / resume / prompt-only, plus the bulk override), the completion confirmation and restore against the payload's `generated`/`cached_clip_ids`/`validated_clip_ids` sets, and the per-timeline seed bookkeeping
consumers: every existing seed pin and the render-cache provenance contract of step 4
build-units: tests/batch-seeds.test.mjs

**Affected test paths:** `tests/prompt-enhancement.test.mjs` (mode: amend + add + replace-semantic), `tests/batch-seeds.test.mjs` (mode: replace-semantic).

## Acceptance Criteria

1. The user brief and the bulk seed control are in the general area, the system prompt and the linked model indicator are inside Prompt Enhancement, and no refresh counter is visible or writable from the UI.
2. Exactly one immediate action family exists in Review first (Prepare, Regenerate one, Regenerate all) and Approve is offered only for a current proposal; each control is disabled while that node's refresh is in flight.
3. A synthetic 8,000-character prompt with markup-like characters, Unicode, newlines and a tail marker is shown in full, selectable and exact on the right clip; nothing is truncated by a display cap and nothing is written into the editable text without a click.
4. Proposed / Applied / Out of date appear only on the clips they describe, and Copy stales the proposal as a source edit.
5. With the bulk override On, two consecutive renders of a `fixed`, non-validated clip sample different seeds without the policy being modified; with the override Off the same clip keeps its `fixed` seed and is reused; the toggle survives a reload through the native widget; a prepare, a failed/stale submission and an interrupted stretch advance nothing; a reusable peer and a validated clip never lose the seed their checkpoint recorded.
6. The panel remains an overlay, no card text is overlaid, and prompt scroll/caret survives a rebuild.
7. Outside the supported Ref2VA + Motion Off path the toggle is disabled with guidance rather than silently changing nothing.
8. The whole JavaScript suite and the Python suite stay green.

## Premise references

P-spec-04, P-spec-05, P-spec-06, P-spec-07, P-spec-12, P-spec-14.

## Boundary declaration

Durable/stateful boundary: the node's DOM, the native widget values this frontend owns (`scene_brief`, `enhancement_system_prompt`, `enhancement_model`, the constant `enhancement_refresh`, `enhancement_approval` and the new `bulk_randomize_seeds`, whose value is the persisted toggle state), and the clip seed values stored inside `clips_json`. The admission snapshot is transient in-memory state for one in-flight window. No network call is made by the region itself, nothing is written into the saved workflow beyond the widgets that already serialize, and no server-side state is created here.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none — every superseded assertion is replaced by a stronger one in the same file (see Replaces) |
| Amends | `tests/prompt-enhancement.test.mjs` — mechanical: the fixture's widget set gains `bulk_randomize_seeds` and the listener table, the region ids are re-pointed to the manifest, and the Automatic applied-view test (`:929-952`) reads the card review blocks instead of the removed panel preview. `tests/batch-seeds.test.mjs` — the shared fixture gains the completion payload sets (`generated`/`cached_clip_ids`/`validated_clip_ids`) it already partly provides, and the unchanged pins keep their expected values |
| Replaces | (1) `tests/prompt-enhancement.test.mjs:407` "the region exposes every sketch-manifest control plus a polite status region" → replaced by the manifest-id **and hierarchy** inventory of scenario 1 (which also asserts where each control lives, the thing the old test could not see). Detection power of the old test: a missing or renamed control in the panel; why it existed: CA-01 introduced the region and needed an inventory pin; surviving proof: the replacement asserts the same inventory against the approved manifest and additionally the field hierarchy — no weaker. (2) `:586` "a ready payload shows the proposed prompts read-only and enables Approve" → replaced by scenario 6: a `ready` payload renders `Proposed` on exactly the covered clips inside their cards and enables Approve. Detection power: proposed text withheld or shown on the wrong clip; reason: the old panel preview was the only review surface; surviving proof: the per-clip `Proposed` oracle plus the Apply/Copy separation in the same scenario. (3) `:844` "UI-visible base edits move ready to changed and Refresh needs no queue" → replaced by scenario 3/6: a source edit or a Copy moves the state to `out_of_date` and the action family is what requests a new proposal, since the Refresh counter no longer exists. Detection power: a stale proposal staying approvable after an edit; reason: CA-01's only re-request control was Refresh; surviving proof: the `out_of_date` + disabled-Approve + Prepare-required assertions. (4) `:1065` "payload text is rendered as text, never as HTML, and long prompts are capped" → replaced by scenario 5: full 8,000-character text rendered as `textContent` with the tail marker present and NO truncation — the old capped expectation directly contradicts the approved behaviour (`spec AC4`). Detection power: markup injection and hidden truncation; reason: CA-01 deliberately capped the preview at 1,400 characters; surviving proof: the same text-content-only assertion plus exact byte/length/tail assertions. (5) `tests/batch-seeds.test.mjs::completion between submissions cannot rewind or double-advance seeds` (`:112-124`) → replaced by scenario 9's completion confirmation: an advance is kept only for a clip the payload reports in `generated` and is restored for a clip reported reused/validated, an interrupted completion restores the un-sampled clips while the sampled ones keep the seed their checkpoints recorded (so the resume reuses them), and a `ready`/`stale`/`error`/settle-only completion restores every clip. Detection power of the old test: a completion that rewound or double-advanced the already-prepared batch seeds; why it existed: CA-01 advanced every non-validated clip at queue time and the completion had to keep those values (`web/extender.js:8925-8939`), which is exactly the blanket-advance design R1-B1 removed; surviving proof: the successor above plus the preserved batch pins ("eight submissions advance candidates once", "randomize changes every payload", the `fixed`+validated cache-identical case) and step 4's seed-mismatch/peer-reuse suite; focused validation `node --test tests/batch-seeds.test.mjs` shows the keeper green. |
| Preserves | `tests/prompt-enhancement.test.mjs:446-522` (render-time repaint), `:523-585` (mode transitions and any-to-Off clearing, review-only seed preservation, Off queue carrier safety), `:616-843` (saved-approval blanking, blocked-payload cache sets, every non-accepted submission, stale supersede), `:893-928` (validated-toggle category), `:953-1064` (error presentation, execution-error settle, interrupted settle, Approve disabled outside Review first), `:1099` (single classification per submission); `tests/batch-seeds.test.mjs` — the eight-submission advance, `randomize` payload distinctness, increment/decrement wrap, validated-authority plus imported-clip catch-up, the single hook install, the `fixed`+validated cache-identical case, state rehydration, the per-timeline next seed and the manual-fallback non-advance; `tests/prompt-scroll-preservation.test.mjs`, `tests/new-project.test.mjs`, `tests/local-ref-future-clip.test.mjs`, `tests/linked-resolution-cache.test.mjs`, `tests/global-ref-remove-refresh.test.mjs` and `tests/prompt-regeneration-lifecycle.test.mjs` all unmodified |
| Adds | field hierarchy and read-only linked inputs; action enablement matrix and immediate action submission (including the per-clip Regenerate control); full 8,000-character text with markup/Unicode/tail marker; Proposed/Applied/Out of date and explicit Copy; no-cap assertion; mode guidance; bulk-seed On/Off/policy/storage, two-render `fixed`-clip distinction, no-double-roll, prepare/failure/interrupt safety; the advance-only-what-rendered completion rule and its restore cases; overlay and scroll invariants; the unsupported-path toggle disabling |
| Harness-change | none (the existing `vm` fixtures are extended in place) |
| Quarantine | none |

## Rollback

User-visible surface: this is the visible redesign (field positions, actions, card review text, bulk seed toggle). Rollback is a `git revert` of the step commit; saved workflows still load because no widget position changes in this step (the appended bulk-seed widget belongs to step 1 and simply becomes inert), and card prompts were never overwritten automatically, so no user text is lost in either direction. The bulk toggle's rolled seeds are ordinary per-clip seed values and remain valid after a revert; reverting the advance rule restores today's queue-time blanket advance, which would again make every non-validated clip's recorded seed differ on the next run — the pre-amendment behaviour, with no data loss.
