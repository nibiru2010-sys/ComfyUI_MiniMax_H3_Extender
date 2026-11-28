# Step 06 — Frontend prompt-enhancement region and approval interaction

## Objective

Add the prompt-enhancement region to the existing Extender timeline DOM widget in
`web/extender.js`: one mode control, one scene brief, an explicit online disclosure, the eight
lifecycle statuses in a polite status region, a read-only prompt preview, Refresh, and an
Approve-and-generate control that submits the opaque identity exactly once and clears it whatever
the submission outcome — all without touching the node's existing reference editor, thumbnails, card
layout, seed lifecycle or serialized state shape.

## Implementation Details

### File: web/extender.js (modify)

Module-level helpers (so the Node test can drive them through `vm.runInContext`, matching
`tests/batch-seeds.test.mjs:16-85`):

- `enhancementStateDefaults()` — `{ mode: "off", status: "idle", identity: "", entries: [],
  changeCategories: [], message: "", applied: false, superseded: false, submission: "" }`.
  `submission` is the one-shot client intent (`""` or `"approve"`) set by
  `submitEnhancementApproval` and consumed by `afterQueued` (F22).
- `currentEnhancementMode(node, runtime)` / `setEnhancementMode(node, runtime, mode)` — read/write the
  native `enhancement_mode` widget (`runtime.enhancementModeWidget`), reject unknown values via the
  `["off","automatic","review_first"]` list, and keep `runtime.enhancement.mode` in sync.
- `markEnhancementChanged(runtime, category)` — sets `status = "changed"`, records the category, and
  disables Approve; a no-op when the mode is `off` or the status is not `ready`/`done`.
- `enhancementIsReviewOnlyPrepare(runtime)` — `runtime.enhancement.submission !== "approve" &&
  runtime.enhancement.mode === "review_first"`: mode **plus whether this submission carried an
  approval**, exactly the server's predicate, and never the `enhancement_approval` widget value (which
  a `finally` may already have cleared) (F22).
- `paintEnhancementRegion(node, runtime)` — the **only** writer of the region's visible state: status
  label text per state, Approve enabled/disabled, preview visibility, and the superseded/applied
  presentation. It is called from `render()` and from `applyEnhancementPayload`, and it is a
  module-level function so the test harness can call it directly with `render()` stubbed (F11).
- `applyEnhancementPayload(runtime, info)` — consume `enhancement_mode`, `enhancement_status`,
  `enhancement_identity`, `enhancement_entries`, `enhancement_change_categories`,
  `enhancement_message` from the executed payload; `ready` enables Approve and shows the proposed
  prompts read-only; `stale` disables Approve, sets `superseded = true` and renders
  `"Approval is out of date: <categories>. Queue to prepare an updated proposal."`; `done` shows the
  applied prompts with `applied = true`; `error` shows the bounded message and disables Approve. It
  first resets `runtime.enhancement.submission = ""` (the execution for that submission has returned,
  so a stale intent can never leak into a later Queue even if the host never invoked `afterQueued`),
  then ends by calling `paintEnhancementRegion(node, runtime)`.
- `clearEnhancementUi(node, runtime)` — resets to `enhancementStateDefaults()`, empties the preview,
  and blanks `runtime.enhancementApprovalWidget.value`; used when any mode becomes `off`.
- `async submitEnhancementApproval(node, runtime)` — sets the one-shot intent
  `runtime.enhancement.submission = "approve"` **before** touching anything else (so `afterQueued`
  can classify the job without reading the widget), writes `runtime.enhancement.identity` into the
  native `enhancement_approval` widget, then submits exactly one queue job through ComfyUI's own
  frontend API inside a `try`/`finally`: `await app.queuePrompt(0, 1)` guarded by a
  `typeof app.queuePrompt === "function"` check. The `finally` **always** blanks
  `runtime.enhancementApprovalWidget.value`, so a resolved `false`, a rejected promise, a
  synchronous throw and an absent API all leave no approval behind (the spec requires clearing
  "immediately after the submission is accepted **or rejected**"; the success path additionally
  clears in `afterQueued`, which is then a no-op) (F09). On any non-accepted outcome it resets
  `runtime.enhancement.submission = ""`, restores the `ready` state, paints it and shows a readable
  error status; it never attempts a second submission and performs no network call of its own. The
  accepted path leaves the intent for `afterQueued` to consume, so the classification is a
  generation regardless of whether `afterQueued` ran before or after the clear (F22). (The repo has
  no existing `app.queuePrompt` call site — `web/extender.js` never queues programmatically today — so
  this is the only new call into the host frontend, and it is reached only from this one control.)

Region construction in `buildUi` (near the existing panels):

- New widget references next to `:7136-7145`: `enhancementModeWidget = getWidget(node,
  "enhancement_mode")`, `sceneBriefWidget`, `enhancementSystemPromptWidget`,
  `enhancementModelWidget`, `enhancementRefreshWidget`, `enhancementApprovalWidget`; the mode, brief
  and approval widgets are hidden with `hideNativeWidget` (`:2003`) like `jsonWidget` at `:7147-7154`
  (`enhancement_system_prompt`, `enhancement_model` stay native/visible so their links work;
  `enhancement_refresh` stays native but is driven by the Refresh button).
- A `<details>` panel modeled on `refinePanel` (`:7359-7427`), appended to `root` between the
  toolbar and the refine panel at `root.append(toolbar, refinePanel, refsSection, cards, ...)`
  (`:7577`). Contents:
  - header `PROMPT ENHANCEMENT` plus the disclosure sentence
    `"Enhancement sends the scene brief, your system prompt and the referenced images to the
    configured online model once per new proposal."`;
  - `<select data-ai-nav="extender.prompt-enhancement.mode">` with `off` / `automatic` /
    `review_first` labels (`Off`, `Automatic`, `Review first`);
  - `<textarea data-ai-nav="extender.prompt-enhancement.brief">` synced to the native
    `scene_brief` widget on `input` (same pattern as the card prompt textarea at `:6350-6355`:
    update the widget, `updateHidden`, and `markEnhancementChanged(runtime, "brief")` without
    rebuilding the DOM);
  - `<button data-ai-nav="extender.prompt-enhancement.view-prompt">` toggling the read-only preview
    container `data-ai-nav="extender.prompt-enhancement.prompts"` (plain text nodes;
    **no** editable prompt fields, and it must never write into a card prompt);
  - `<button data-ai-nav="extender.prompt-enhancement.refresh">` — increments the native
    `enhancement_refresh` widget by one and calls `markEnhancementChanged(runtime, "refresh")`; it
    never queues and never calls the provider;
  - `<button data-ai-nav="extender.prompt-enhancement.approve-generate">` — enabled only in `ready`;
    calls `submitEnhancementApproval`;
  - `<span role="status" aria-live="polite" data-ai-nav="extender.prompt-enhancement.status">` for
    the lifecycle text. The existing status span at `:7507-7514` keeps its current role for the
    render status; the new region has its own.
- `runtime.enhancement = enhancementStateDefaults()` and the new widget references join the runtime
  object at `:7580-7620`.
- `render()` (`:5803-5890`) gains one call to `paintEnhancementRegion(node, runtime)`. The repaint
  logic itself lives in that separate module-level function, **not** inline in `render()`, so the
  harness can stub `render` (as `tests/batch-seeds.test.mjs:31-39` does) and still observe the
  status text, Approve enablement and preview visibility (F11). Status label text per state —
  `idle`: `"Queue to prepare prompts"`; `preparing`: `"Preparing
  prompts…"`; `ready`: `"Prompts ready — review, then Approve and generate"`; `generating`:
  `"Generating with the approved prompts…"`; `done`: `"Generated with the approved prompts"`;
  `changed`: `"Inputs changed — Queue to prepare"`; `stale`: the stale sentence; `error`: the bounded
  message. Approve disabled in every state except `ready`; the preview hidden when there are no
  entries.

Lifecycle wiring:

- `jsonWidget.afterQueued` (`:7742-7754`) — preserve the existing seed advance and repaint for the
  Off path byte-identically, then classify the submission **from the submission intent, never from
  the approval widget** (F22):
  1. `const submission = runtime.enhancement.submission;` (`"approve"` when the queued job came from
     `submitEnhancementApproval`, `""` for an ordinary ComfyUI Queue), then immediately
     `runtime.enhancement.submission = "";`
  2. `const reviewOnly = submission !== "approve" && runtime.enhancement.mode === "review_first";` —
     the same predicate the server applies (mode plus whether *that* submission carried an approval),
     computed before the submission on the client and re-computed on the server from
     `enhancement_mode` + `enhancement_approval`. An approved submission is a **generation**, so the
     widget's `finally` clear cannot change the classification and the `afterQueued`-versus-`finally`
     order does not matter.
  3. skip the `advanceSeedAfterGenerate` loop **only** when `reviewOnly` (a plain review-first Queue
     prepares and must not burn seeds; the seed is not a fingerprint input anyway);
  4. blank `runtime.enhancementApprovalWidget.value` if it is non-empty — a **belt-and-braces** no-op
     because `submitEnhancementApproval`'s `finally` already cleared it (F09); an ordinary Queue never
     carries an approval and a saved graph never persists one;
  5. set `runtime.enhancement.status = reviewOnly ? "preparing" : (submission === "approve" ||
     runtime.enhancement.mode === "automatic" ? "generating" : runtime.enhancement.status)` and
     repaint.
  With the mode `off` this block is a documented no-op, so the six existing `*.test.mjs` suites keep
  their exact seed semantics.
- `jsonWidget.serializeValue` (`:7721-7740`) — unchanged. The approval is a separate native widget,
  never injected into `clips_json`, so it cannot alter the base fingerprint and cannot leak into a
  saved workflow.
- `onExecuted` (`:8118-8251`) — after the existing `info` handling, call
  `applyEnhancementPayload(runtime, info)` when any `enhancement_*` key is present. A prepare/stale
  payload has `generated: []` and no `resume_nonce`, so the existing seed/checkpoint branches stay
  inert; `persistExecutionState` must not be forced for a prepare/stale pass.
- `changed` detection — `markEnhancementChanged` is called from the base-input mutation sites with
  the matching sanitized category: the card prompt textarea `input` (`:6350-6355`), the card name
  input (`:5948-5953`), the duration `change` (`:6532-6545`), `handleReferenceChange` (`:2487`),
  `prepareLocalRefMutation`/`removeLocalRef`/local-media upload paths
  (`:514-578`, `:3835-3894`), the brief input, and the Refresh button. The **Validated** checkbox
  (`:6561-6746`) must **not** mark changed when the toggled clip is already covered by the current
  payload; un-validating a clip that is absent from the covered ids marks `changed` with
  `"newly eligible clip"`. Mode switches to `automatic`/`review_first` and any switch to `off` call
  `clearEnhancementUi` when leaving an enabled mode for `off`.
- The Automatic path shows what was applied: on a `done` payload with `applied = true` the preview
  renders the entries returned by the backend (never the card text) with a read-only "Applied" label.

No change to: `renderReferences` (`:5149`), the card layout, `createElement`-based thumbnails,
`app.queuePrompt` usage elsewhere, the mode/motion/refine buttons, or the reference editor.

## Files to Create/Modify

| File | Action |
|---|---|
| `web/extender.js` | modify |
| `tests/prompt-enhancement.test.mjs` | create |

## Unit Test Requirements

Test type: `unit` (DOM/logic level, no browser); speed `fast`; determinism `deterministic`; no
markers. Harness: copy the `tests/batch-seeds.test.mjs:6-85` pattern — read `web/extender.js`
(strip `import` lines), `vm.createContext` with `app.registerExtension`, a `document` stub whose
`createElement` returns objects that record `dataset`, `value`, `textContent`, `disabled`, styling
and listeners, `api.addEventListener`, `requestAnimationFrame`, and node/widget stubs including the
six new `enhancement_*` widgets. Layout/network helpers are stubbed exactly as in the existing
fixture (`tests/batch-seeds.test.mjs:31-39`). The stubbed `app.queuePrompt` is a spy returning a
promise the test controls (resolve `true`, resolve `false`, reject, synchronous throw, absent), and
every `submitEnhancementApproval` call is `await`ed. Each approval scenario is exercised in **both**
host orders — `afterQueued` invoked from inside the stub before the promise resolves, and
`afterQueued` invoked once after the `await` completes — and both must produce the same seed and
status outcome, because the classification never reads the cleared widget (F22); the plan does not
depend on the installed host's ordering, which the reviewer records as a non-claim. Because `render`
is stubbed, all region assertions read the unstubbed `paintEnhancementRegion(node, runtime)` (F11).

### Test Scenarios

1. **Region and inventory.** Building the UI creates a control with
   `data-ai-nav="extender.prompt-enhancement.mode"`, the brief textarea, the view-prompt button, the
   refresh button, the approve-generate button, and a `role="status"` region with
   `aria-live="polite"`; the existing reference row and card containers still exist. Then, with
   `render` stubbed, `paintEnhancementRegion(node, runtime)` alone produces the status text and
   Approve enablement for each of the eight states (`idle`, `preparing`, `ready`, `generating`,
   `done`, `changed`, `stale`, `error`) — the repaint is observable without `render` (F11).
2. **Mode transitions (AC5).** `off → automatic → review_first → automatic → off` through the
   select's change handler: the native `enhancement_mode` widget follows, the region repaints, and
   any switch to `off` clears identity/entries/categories, empties the preview, blanks the approval
   widget and disables Approve.
3. **Review-only Queue.** In `review_first`, an ordinary Queue (no `submitEnhancementApproval`, so
   `runtime.enhancement.submission === ""`) → `afterQueued` leaves every non-validated clip's seed
   unchanged (compare `clips_json` before/after), sets the status to `preparing`, leaves
   `enhancement_approval` empty, and leaves `submission` at `""`.
4. **Ready payload.** `onExecuted` with `enhancement_status: "ready"`, an identity and two entries →
   status text `"Prompts ready — review, then Approve and generate"`, the preview shows both prompts
   as text, Approve enabled, and no card prompt was modified.
5. **One-shot approval is a generation (AC4, F22).** Clicking Approve sets
   `runtime.enhancement.submission = "approve"` **before** the submission, writes the displayed
   identity into `enhancement_approval`, and calls the stubbed `app.queuePrompt` spy exactly once with
   `(0, 1)`; the spy observes the identity in the widget at call time. Run the scenario in both host
   orders (test harness note): in **each**, `afterQueued` classifies the job as a generation — the
   non-validated clips' seeds **advance** exactly as an ordinary generation does, the status ends at
   `generating`, `submission` is consumed back to `""`, and the widget is blank after the awaited
   resolution (the `afterQueued` clear is a no-op). The serialized `clips_json` never contained the
   identity.
6. **Every non-accepted submission leaves no approval (F09).** Four cases against the same stub —
   resolves `false`, rejects, throws synchronously, and `app.queuePrompt` absent: each blanks the
   widget, resets `runtime.enhancement.submission`, restores `ready` with a readable error status,
   paints it, and attempts no second submission; in every case a following ordinary Queue would carry
   an empty `enhancement_approval`, so an AC4/AC5 "an ordinary Queue never carries an approval"
   regression fails here.
7. **Stale payload (AC4).** `enhancement_status: "stale"` with `["brief"]` → text
   `"Approval is out of date: brief. Queue to prepare an updated proposal."`, Approve disabled, the
   previous prompts shown as superseded, and no queue submission happened.
8. **`changed` transitions.** Editing the brief while `ready` → `changed` and Approve disabled;
   editing a card prompt or a duration → `changed`; clicking Refresh increments the refresh widget
   and sets `changed` **without** any queue or network call; toggling Validated on a covered clip
   keeps `ready` and the identity; un-validating an uncovered clip sets `changed` with the newly
   eligible category.
9. **Automatic applied view.** A `done` payload with applied entries renders the backend prompts
   read-only with the "Applied" label, and the card textareas still show the user's own text.
10. **Error state.** `enhancement_status: "error"` with a bounded message → the message is shown,
   Approve disabled, and no exception escapes the handler.
11. **No double hook install.** Calling `buildUi(node)` twice still installs one `afterQueued`
    wrapper (the existing guard) and the enhancement block runs once per submission.

### Dependencies to Mock

- DOM only, through the harness stubs; no browser, no fetch/network, no ComfyUI runtime.
- The backend is represented solely by synthetic `onExecuted` payloads.

### Run Command

```
node --test tests/batch-seeds.test.mjs tests/global-ref-remove-refresh.test.mjs tests/linked-resolution-cache.test.mjs tests/local-ref-future-clip.test.mjs tests/new-project.test.mjs tests/prompt-scroll-preservation.test.mjs tests/prompt-enhancement.test.mjs
```

## Test Ownership

group: extender-enhancement-ui
action: create
contracts: AC5, AC4
files: tests/prompt-enhancement.test.mjs

unit: js-extender-enhancement-ui
covers: web/extender.js (prompt-enhancement region, mode/brief/refresh/approve controls, the `paintEnhancementRegion` lifecycle repaint, read-only preview, awaited one-shot approval submission with an unconditional clear, the submission-intent classification shared with the server's prepare-versus-generation predicate, prepare-only seed preservation, changed/stale/off transitions, Automatic applied-prompt view)
consumers: the Extender node UI inside ComfyUI's existing Queue; the existing seed and reference-editor behavior
build-units: tests/prompt-enhancement.test.mjs

**Affected test paths:** `tests/prompt-enhancement.test.mjs` (mode: add).

## Acceptance Criteria

1. Every `data-ai-nav` element in the approved sketch manifest exists with matching semantics, plus a polite status region.
2. Approve is enabled only in `ready`; the approval identity is submitted exactly once and the
   widget is cleared in a `finally` on the awaited submission outcome, so an accepted, rejected,
   resolved-`false` or throwing submission all leave an empty widget; `clips_json` never carries it.
3. A plain review-first prepare does not advance seeds; an approved submission and an Automatic
   submission advance seeds exactly as today, and the classification is the server's own predicate
   (`mode` plus whether **that** submission carried an approval) read from the submission intent, never
   from the cleared `enhancement_approval` widget, so it is independent of the host's
   `afterQueued`-versus-clear ordering.
4. Any mode switch to Off clears the proposal and approval UI; editing a base-fingerprint input
   visible to the UI produces `changed`; a Validated toggle on a covered clip does not.
5. The region repaint is observable through `paintEnhancementRegion` with `render` stubbed, so every
   lifecycle state's text and Approve enablement is asserted without depending on the host `render`.
6. The six existing `tests/*.test.mjs` suites pass **unmodified**, and the Python suite stays green.

## Premise references

P-spec-05.

## Boundary declaration

Durable/stateful boundary: the node DOM plus the native widget values the frontend owns (the one-shot
`enhancement_approval` carrier and the `enhancement_refresh` revision). No network request, no
server-side write, no change to the serialized workflow state shape.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | `tests/batch-seeds.test.mjs` (seed advance on queue, completion reconciliation, hook installed once, cache-identical fixed/validated payloads), `tests/new-project.test.mjs`, `tests/prompt-scroll-preservation.test.mjs`, `tests/local-ref-future-clip.test.mjs`, `tests/linked-resolution-cache.test.mjs`, `tests/global-ref-remove-refresh.test.mjs` — all six run unmodified; the Off path must keep the exact current `afterQueued`/`serializeValue` behavior. Also preserves the Python suites |
| Adds | prompt-enhancement region inventory and `data-ai-nav` ids; the standalone `paintEnhancementRegion` repaint (observable with `render` stubbed) and the eight-state status text; mode transitions including any-to-Off clearing; review-only status and seed preservation; the one-shot submission-intent flag shared with the server's prepare-versus-generation predicate (asserted in both host orders); ready payload preview and Approve enablement; one-shot approval write, awaited submit, and unconditional `finally` clear across accepted/rejected/false/throw/absent outcomes; stale message and superseded prompts; `changed` on UI-visible base edits with the Validated exemption; Refresh without network; Automatic applied-prompt view; error presentation |
| Harness-change | none (new test file only; the shared `vm` fixture pattern is copied, not extracted) |
| Quarantine | none |
