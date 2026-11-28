# Step 05 — Frontend prompt-only submission and the in-flight lifecycle

## Step metadata

- Plan step: 5 (id `CA02-05`)
- Wave: 3
- Complexity: `frontier`
- Touches: `web/extender.js`, `tests/prompt-regeneration-lifecycle.test.mjs`
- Depends on: 3
- Dependency reason: behavior — the submission must carry the envelope grammar and the prompt-only action the node now accepts (step 3), and the Automatic token the node now admits.

## Objective

Give the Extender UI its own immediate submission path: one `/prompt` submission of the current graph plus the private sink as the sole target, carrying a one-shot action envelope in `enhancement_approval` and posted with the frontend's own client id — and one in-flight record per node keyed by the returned prompt id, released exactly once on the first of the five terminal conditions, with `/history/{prompt_id}` reconciliation so a dropped frame cannot hang the UI.

## Implementation Details

### File: web/extender.js (modify)

1. **Constants and envelope writers** (module level, next to the enhancement block at `web/extender.js:7189-7248`):
   - `PROMPT_ONLY_SINK_ID` (a reserved synthetic id, e.g. `"h3_prompt_only_sink"`) and `PROMPT_ONLY_SINK_CLASS = "MiniMaxH3PromptSink"`.
   - One pure builder for each accepted carrier shape (step 2's grammar): a `prepare` envelope `{kind:"prepare", scope:"all", nonce}`, a `regenerate` envelope `{kind:"regenerate", scope:"all"|clipId, nonce}`, and an `auto` envelope `{kind:"auto", token}`; plus a nonce/token generator that never repeats a value within the session.
   - `pendingInFlight(runtime)` — the per-node registry, one `Map` from prompt id to `{nodeId, nonce, kind, scope, identityAtStart}` stored on the runtime object next to `runtime.enhancement` (`web/extender.js:8353-8356`).

2. **Client-id gate.** The submission reads the frontend's own client id (`app.api.clientId`, assigned from the websocket `status` frame's `sid`; P-spec-16) and refuses to send while it is empty or unknown, waiting for the next `status` event instead (`api.addEventListener("status", …)` already exists in the host frontend; the client registers its own listener). Never mint a client id and never post an empty one: the host delivers `executed`/terminal frames only to the submitting client (P-spec-15).

3. **Prompt-only submission.** New async `submitPromptOnlyAction(node, runtime, kind, scope)`:
   - build the API copy from the frontend's own graph serialization (`app.graphToPrompt()` → `{workflow, output}`) without mutating the graph, the saved `workflow` JSON or any `widgets_values`;
   - add exactly one extra node to the copy: `output[PROMPT_ONLY_SINK_ID] = {class_type: PROMPT_ONLY_SINK_CLASS, inputs: {state: [<extender node id>, 3]}}` — output index 3 is the Extender's `status` STRING (`web`-side contract: `extender.py:6247-6255`), so the sink depends on the Extender and executes it;
   - write the action envelope into the copy's Extender inputs (`output[extenderId].inputs.enhancement_approval = <envelope string>`) — API copy only, never `widgets_values`, never `clips_json`;
   - submit through the frontend's own submission call, `app.api.queuePrompt(0, {output, workflow}, {partialExecutionTargets: [PROMPT_ONLY_SINK_ID]})`, which posts `client_id: api.clientId` and forwards `partial_execution_targets` (P-spec-16; host acceptance at `D:\Comfyui-new-1\ComfyUI\server.py:1198-1204`); the high-level `app.queuePrompt` used by Approve today (`web/extender.js:7518-7521`) cannot carry a target list and stays unchanged for approvals;
   - on a non-200 or a rejected promise, release the in-flight record, show a bounded message and keep the last valid proposal — never retry automatically;
   - on success, read `prompt_id` from the response body (`{"prompt_id", "number", "node_errors"}`, `D:\Comfyui-new-1\ComfyUI\server.py:1234`), record it as in flight, and set the region state to `preparing`.

4. **In-flight lifecycle with exactly-one release.** `releaseInFlight(runtime, promptId, outcome)` is idempotent (a second call for the same id is a no-op) and updates the region only for the node that owns the record. Release conditions, all wired in this step:
   - **(a) our payload** — an `h3_extender_state` payload whose submission nonce/prompt id matches the record (`applyEnhancementPayload`, `web/extender.js:7464-7491`, gains the correlation); a payload for an unknown/foreign prompt is ignored, so a completion from before a project/mode switch cannot publish;
   - **(b) `execution_error`** for that prompt — extend the existing handler (`web/extender.js:8760-8763`) to settle only the matching record (`settleEnhancementAfterExecution`, `:8687-8701`, gains prompt-id correlation);
   - **(c) `execution_interrupted`** for that prompt — same treatment of `:8756-8759`;
   - **(d) `execution_success`** for that prompt **without** our payload — the existing `:8767-8769` handler gains the record lookup; release as failed-but-proposal-kept unless history reconciliation finds the payload;
   - **(e) the prompt is no longer running or pending** — on the host's queue `status` sync frames, when the recorded prompt id appears in neither list, reconcile from `/history/{prompt_id}` and release;
   - **(f) `reconnected`** — a new `api.addEventListener("reconnected", …)` reconciles every in-flight record from `/history/{prompt_id}` (host route `D:\Comfyui-new-1\ComfyUI\server.py:1151-1154`), publishes the payload when the executed node's `ui` output is there (`execution.py:858-866` keeps it), and releases as failed with the last valid proposal kept when it is not. A reconnect never re-submits.

5. **Queued state, Approve disable, one refresh per node.** While a record is in flight the region shows a distinct `queued` state when the host reports the prompt pending behind other work and the existing `preparing` state otherwise; `paintEnhancementRegion` (`web/extender.js:7427-7461`) disables **Approve and generate** for that node while any refresh is in flight; a second click on any action is refused while a record exists. Every submission gets a fresh nonce/token; a retry never reuses one, and a repeated identical carrier value is exactly the silent-cache-hit failure mode AC7 makes observable (`reports/host-probe.md` step C).

6. **Automatic token on an ordinary submission.** A new `beforeQueued` wrapper on the hidden `clips_json` widget (modelled on the existing `afterQueued` wrapper, `web/extender.js:8381-8424`) writes `{"kind": "auto", "token": <fresh>}` into the `enhancement_approval` widget immediately before the host serializes the submission — the installed frontend 1.59.6 drains each queued item's widgets with `beforeQueued` immediately before `graphToPrompt` (`D:\Comfyui-new-1\python_embeded\Lib\site-packages\comfyui_frontend_package\static\assets\app-CfkZixD5.js`, the `beforeQueued` drain quoted in the spec review's R1-F1 closure) — and the existing clear points blank it immediately afterwards: the `afterQueued` belt-and-braces clear (`:8405-8408`) and the load-time clear (`:7566-7569`) stay, so no saved graph and no later submission can carry a token. The status carries `queued`/`preparing` per this step's state machine; the seed-advance behaviour is untouched here (step 6 owns the bulk-seed policy).

7. **Submission intent classification.** The existing one-shot intent (`runtime.enhancement.submission`, `web/extender.js:7228-7232`) is widened from `""|"approve"` to `""|"prepare"|"regenerate"|"approve"|"auto"`, consumed by `afterQueued` exactly as today; a prompt-only submission must not advance seeds while an approve/auto submission still does (existing expectations at `tests/prompt-enhancement.test.mjs:553-585` and `tests/batch-seeds.test.mjs` stay valid).

8. **No side channel.** One submission path, one endpoint (`/prompt`), no second server route, no Electron/main-process call, no new dependency; nothing here changes the graph's saved state.

### File: tests/prompt-regeneration-lifecycle.test.mjs (create)

New Node module (a new file, so this step owns it outright) built on the `vm.runInContext` harness pattern of `tests/batch-seeds.test.mjs:6-85`: read `web/extender.js`, strip `import` lines, provide `app` (with `graphToPrompt`, `registerExtension`, `api`), a `document` stub, `api.addEventListener`, `requestAnimationFrame`, and node/widget stubs including the enhancement widgets and the new sink id contract.

## Files to Create/Modify

| File | Action |
|---|---|
| `web/extender.js` | modify |
| `tests/prompt-regeneration-lifecycle.test.mjs` | create |

## Unit Test Requirements

Test type: `unit` (DOM/logic level, no browser); speed `fast`; determinism `deterministic`; no markers. The host is a stub: `api.queuePrompt` records its arguments and returns a controllable result; `/history/{prompt_id}` is served by a stub `fetchApi`; the queue `status` frames are injected by the test.

### Test Scenarios

1. **Client-id gate.** With `app.api.clientId` empty, no submission call is made; after a `status` frame supplies a sid, exactly one submission is made and it carries that id. A submission is never attempted with an empty or unknown id.
2. **Prompt-only submission shape.** A Prepare action calls `api.queuePrompt` exactly once with `(0, {output, workflow}, {partialExecutionTargets: [sink]})`; the copy contains exactly one `MiniMaxH3PromptSink` node whose single input links the Extender's output index 3; the Extender's copied inputs carry the `prepare` envelope with a nonce; the saved `workflow` JSON and every `widgets_values` array are byte-identical to before the click (no sink, no envelope).
3. **Regenerate scopes.** A clip action and a regenerate-all action each submit once with the matching envelope (`scope` clip id vs `"all"`) and a distinct nonce; no queue submission happens while another record is in flight.
4. **In-flight keying and queued state.** The returned `prompt_id` becomes the registry key; while the host reports the prompt pending the region shows `queued`, and once it is the running prompt it shows `preparing`; Approve is disabled for that node meanwhile and a second click is refused.
5. **Five release conditions, each exactly once.** (a) a matching `ui` payload; (b) `execution_error` for the prompt; (c) `execution_interrupted`; (d) `execution_success` without a payload; (e) the prompt gone from running and pending. Each releases exactly once (a second event for the same prompt is a no-op), restores a reviewable state, and never submits again.
6. **History reconciliation.** A dropped `executed` frame plus `reconnected` publishes the stored payload read from `/history/{prompt_id}`; the same read finding no payload releases as failed with the last valid proposal text still shown and approval still gated by the current identity.
7. **Foreign completion ignored.** A payload for a prompt id that is not in flight, and a payload arriving after a project/mode switch cleared the registry, publish nothing.
8. **Nonce freshness.** Two consecutive clicks produce two different nonces and two different submitted carrier values; the test asserts the difference as the observable that defeats the host's silent cache hit.
9. **Automatic token.** An Automatic Queue from the graph writes a fresh `{"kind":"auto","token"}` before serialization and clears it immediately after; two runs carry two tokens; a value restored from a saved graph is blanked at load; no other mode writes the carrier.
10. **Rejection path.** A non-200 response (e.g. `prompt_no_outputs`) releases the record, shows a bounded message, keeps the last valid proposal, and performs no second submission.
11. **No double hook install.** Building the UI twice still installs one `beforeQueued` and one `afterQueued` wrapper.

### Dependencies to Mock

- `app`/`app.api` stubs (`queuePrompt`, `clientId`, `fetchApi` for `/history`, `addEventListener`), a DOM stub, and injected queue `status` frames. No network, no host process, no browser.

### Run Command

```
node --test tests/batch-seeds.test.mjs tests/global-ref-remove-refresh.test.mjs tests/linked-resolution-cache.test.mjs tests/local-ref-future-clip.test.mjs tests/new-project.test.mjs tests/prompt-enhancement.test.mjs tests/prompt-scroll-preservation.test.mjs tests/prompt-regeneration-lifecycle.test.mjs
```

## Test Ownership

group: prompt-regeneration-lifecycle
action: create
contracts: AC7 (submission lifecycle, client id, queued state, five release conditions, history reconciliation, nonce freshness), AC3 (Automatic token carried per submission)
files: tests/prompt-regeneration-lifecycle.test.mjs

unit: js-prompt-regeneration-lifecycle
covers: web/extender.js (graph-copy plus sink-target prompt-only submission, carrier envelope writing, client-id gate, prompt-id-keyed in-flight registry with one release, queued/preparing states, Approve disable, history reconciliation, reconnected handling, Automatic token write/clear, submission intent classification)
consumers: the Extender node UI inside ComfyUI's existing Queue; the node transaction of step 3; the review-first region rebuilt in step 6
build-units: tests/prompt-regeneration-lifecycle.test.mjs

**Affected test paths:** `tests/prompt-regeneration-lifecycle.test.mjs` (mode: add).

## Acceptance Criteria

1. A prompt-only action is submitted once, through `/prompt`, with the frontend's own client id, a single sink node as the only `partial_execution_targets` entry, and a one-shot envelope in the API copy's Extender inputs; the saved workflow and every `widgets_values` array are unchanged.
2. In-flight state is keyed by the returned prompt id and released exactly once by the first of the five conditions; a dropped terminal frame is reconciled from `/history/{prompt_id}` on `reconnected`, publishing the payload when present and releasing as failed with the last valid proposal kept when it is not.
3. The queued state is visible while the prompt is pending behind other work, Approve is disabled for that node while its refresh is in flight, and a second click cannot start a second submission.
4. Every submission carries a fresh nonce/token, and a saved or carried-over value can never be honoured.
5. An Automatic Queue carries a fresh `{"kind": "auto", "token"}` for that submission only and clears it immediately afterwards.
6. The six pre-existing JavaScript suites and the whole Python suite stay green.
7. No new endpoint, module, dependency or provider path is introduced.

## Premise references

P-spec-09, P-spec-11, P-spec-13, P-spec-14, P-spec-15, P-spec-16.

## Boundary declaration

Durable/stateful boundary: the component's in-memory in-flight registry (per-extender runtime object) and the native widget values this frontend owns for exactly one submission (the `enhancement_approval` carrier). Nothing is persisted: the carrier is cleared on every exit path, the registry is dropped with the runtime object, and no workflow JSON, project payload or `widgets_values` is written with an action envelope.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | `web/extender.js` internal contract only — the `runtime.enhancement.submission` intent widens from `""\|"approve"` to include `"prepare"\|"regenerate"\|"auto"`; the existing `afterQueued` classification keeps its behaviour for `""`/`"approve"` |
| Replaces | none |
| Preserves | all six pre-existing `tests/*.test.mjs` suites unmodified, including `tests/prompt-enhancement.test.mjs:553-585` (review-only prepare does not advance seeds; an Off Queue does not touch the carrier), `:616-632` (a saved approval is blanked at load) and `:754-811` (every non-accepted approval submission leaves no approval behind); `tests/batch-seeds.test.mjs` seed semantics, including "fixed and validated clips alone keep the queued input cache-identical" |
| Adds | client-id gate; prompt-only submission shape (sink-only target, API-copy-only envelope, untouched workflow/widgets); regenerate scope envelopes; prompt-id in-flight registry with the five release conditions and exactly-one release; queued state and Approve disable; `/history/{prompt_id}` reconciliation on reconnect and on queue exit; foreign-completion rejection; nonce/token freshness; Automatic token write-before-serialization and clear-after; rejection path with no retry; single hook installation |
| Harness-change | none (new module; the `vm` harness pattern is copied from `tests/batch-seeds.test.mjs:6-85`, not extracted) |
| Quarantine | none |

## Rollback

User-visible surface: the action buttons and the in-flight behaviour are new; the Approve path keeps its existing semantics. Rollback is a `git revert` of the step commit — no server or client state persists, so a reverted client simply stops offering the prompt-only submission while the node (step 3) still accepts the envelopes, which is inert without a client that writes them. A submission in flight at rollback time cannot lock anything: the registry lives only in memory.
