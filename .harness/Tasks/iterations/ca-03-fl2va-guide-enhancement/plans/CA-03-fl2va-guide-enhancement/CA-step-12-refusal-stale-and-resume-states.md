# Step 12 — Refusal, incomplete, stale, Previous and Resume states, and the working-state declaration sender

## Step metadata

- Plan step: 12 (id `CA03-12`)
- Wave: 3 (frontend)
- Complexity: `expert`
- Touches: `web/extender.js`, `tests/prompt-enhancement.test.mjs`
- Depends on: steps 11 and 09
- Dependency reason: `resource` — same two files as steps 10-11; `behavior` — the typed payload members (`revision`, `approval_token`, `snapshot_id`, `previous_proposal`, `reason_class`) and the submission/Resume carrier shapes are produced by steps 05 and 09, so this step's transport oracle must not run before them
- Parallel: none (level C of wave 3)

## Objective

Render the closed FL2VA plan and status vocabulary so a user can tell a safety refusal from a truncation, a configuration error from a stale review, and a Previous proposal from an approvable one; offer Resume only when an interrupted plan has a recoverable snapshot and disable it with a stated reason otherwise; and give the browser a working-state declaration sender that reaches the backend head with **zero provider calls**, carrying the revision it last read and never persisting it.

## Implementation Details

### File: web/extender.js (modify)

1. **The status vocabulary (fixed strings, closed classes).** `enhancementStatusLabel`/`paintEnhancementRegion` (`web/extender.js:8311+`, status element at `9425-9435`) map the payload to exactly one of:
   - `Enhancement refused · no video generated` — the payload's plan state is `refused` (the reason class from the closed set `content_policy`/`safety`/`other` may be shown as a bounded qualifier, never provider text);
   - `Enhancement response incomplete or invalid · no video generated` — the payload's plan state is `invalid`, **or** the payload carries the bounded `reason_class: "incomplete"` (truncation). `incomplete` is a **reason class, not a plan state** (the closed set has no `incomplete` member); the same rule applies to configuration/transport failures, which keep their existing error payload path and are **not** rendered as a plan state either (review finding R1-B6: the earlier draft used both as states while forbidding them);
   - the existing bounded configuration/transport error message;
   - `Proposal out of date: <closed categories>. Prepare or Regenerate to refresh it.` — plan state `stale` (the existing string and categories are preserved);
   - `Interrupted — resume, or run again.` — plan state `interrupted` (and, when the snapshot is unusable, `Interrupted run can no longer be resumed — run again.`);
   - `Previous proposal` on its own banner (`extender.prompt-enhancement.previous-banner`, role `status`) — always visible when `previous_proposal` is present, labelled, and never approvable (Approve disabled, no approval token offered);
   - the ready/applied/preparing labels the module already renders.
   No rendered state is invented: the FE renders only `payload.plan_state` plus the bounded `reason_class`, and a missing or unknown plan state is rendered as `stale` — never `ready`. The composed review text (including the `[G<n> @ <sec> s]` spelling) is displayed exactly as received and never reformatted locally: the visible-copy form is D-9's decision for the caller, not an FE choice.

2. **The closed state set and its transitions.** Implement the closed ten-member set (`idle`, `preparing`, `ready`, `refused`, `invalid`, `generating`, `applied`, `interrupted`, `stale`, `resuming`) and, for Automatic, exactly nine `automatic-`-prefixed members **without** `automatic-ready`. Newly asserted transitions:
   - `refused → preparing` on a Prepare or Regenerate-all click;
   - `invalid → preparing` on a Prepare click;
   - `interrupted → resuming` on a Resume click;
   - `resuming → generating` on a valid recoverable snapshot;
   - `resuming → stale` on a missing or invalid snapshot.
   The inherited cycle keeps its shape (`idle|stale → preparing → ready|refused|invalid`; `ready → generating → applied|interrupted`), Automatic uses the same cycle with the `automatic-` prefix and no `automatic-ready` (it exits `automatic-preparing` into `automatic-generating`, or `automatic-refused`/`automatic-invalid`, and `automatic-generating` exits to `automatic-applied`/`automatic-interrupted`), and any relevant edit, guide-mode toggle or mode/workflow switch moves `preparing`/`ready`/`interrupted` to `stale`. Panel and full-text states (`collapsed`/`open-in-flow`, `collapsed-text`/`expanded-text`) stay FE presentation only. A test asserts the FE's state variable only ever holds a member of the closed set (no compound member, no unqualified Automatic state).

3. **Resume control and its carrier shape.** `extender.prompt-enhancement.resume` (role `button`, verb `click`) is rendered **only** when the plan state is `interrupted` **and** the payload carries a non-null `snapshot_id`; otherwise it is absent, and a stated reason is shown for why it is unavailable (`snapshot_id` null, an invalid snapshot, an in-flight resume). It is disabled while a Resume is in flight (one-shot per execution), re-enabled if the resume fails while the snapshot stays valid, and removed after success. A Resume click builds the bounded **`resume` carrier shape** that step 05 owns — `{"kind": "resume", "snapshot": <snapshot_id>, "revision": <last read>, "fingerprint": <current>}` — and submits it through the existing one-shot approval widget; it opens no new approval on its own and never sets `approval_token`.
4. **Revision is memory only.** Adopt `revision`, `approval_generation`, `approval_token` and `fingerprint` from every status payload into a runtime record (`runtime.enhancementHead = {revision, generation, token, fingerprint, project_token}`); re-read them on the node's load/configure/rebuild, on an explicit reload path and on every status response; **never** write them into a widget, the graph, the project payload or local storage. A restored graph's stale approval value is blanked before any Queue (the existing rule is preserved) and a restored token is simply stale against the freshly read head.
5. **The working-state declaration sender (`zero provider calls`).** Add `sendEnhancementWorkingState(node, runtime)`:
   - triggers: an authored edit to any fingerprint field (brief, system prompt/model, clip identities or order, timing, anchors and roles, guide rows and ownership), a guide-mode toggle, a guide add/replace/remove, and a Resume-candidate state readback;
   - payload: exactly `{owner_id, project_token, declaration_id, seq, revision, fingerprint, action_state}` — matching step 05's route, never a prompt, path, media byte or credential. `declaration_id` is a fresh opaque id per send; `seq` is a client-monotonic counter persisted only in memory (the backend's fence is the persisted `last_declaration_seq`);
   - **destination:** one POST to the internal `/h3_extender/enhancement/state` route (step 05), never the queue submission carrier and never a provider call — the sender must not touch `api.queuePrompt` and must not construct an approval envelope;
   - **coalescing:** at most one declaration in flight per node; changes arriving during a flight collapse into one follow-up carrying the newest fingerprint and the next `seq` (so a burst of edits produces at most two sends, and no edit is lost);
   - **no-op on an unchanged fingerprint:** the FE compares the recomputed fingerprint with the last read value and sends nothing when they are equal (mirroring the backend's "unchanged fingerprint writes nothing");
   - the fingerprint is computed by a JS mirror of `pe.fl2va_input_fingerprint` using the same canonical recipe (sorted keys, compact separators, ASCII, the same member order and names); parity is asserted against the fixed vector pair from step 05 — including a non-ASCII prompt, a numeric-string boundary value that must be rejected as an integer and a role-bound image identity — so the two implementations cannot drift;
   - on the response the FE adopts `head_revision`, `approval_generation`, `plan_state` and `changed`, repaints, and moves any `preparing`/`ready`/`interrupted` state to `stale` when `changed` is true. A `foreign_project`/`unbound` response is surfaced as the bounded error path and never retried in a loop.

6. **Failure handling.** A declaration failure (transport error, a 4xx refusal, a malformed response) shows the existing bounded error path, leaves the local authored state and any approval untouched, and does not retry in a loop; the next authored change sends again. A stale-revision response (`reread: true`) forces a re-read of the head before the next send and marks the review out of date.

7. **Submissions now carry the pair; everything else is unchanged.** The Prepare/Regenerate/Automatic envelopes gain the bounded `revision` + `fingerprint` pair that step 05's carrier extension defines (both-or-neither, canonical digest), and Approve stays the naked revision-bound token; no other submission plumbing, one-shot request id, seed rule, card review block, guide strip, panel layout or Ref2VA/Off surface changes. The queue submission path is still the only place a provider request can originate, and the declaration sender never uses it.

### File: tests/prompt-enhancement.test.mjs (modify)

The module's stubbed host already records `api.fetch`-shaped calls; the declaration sender is asserted through that recording, never through a real HTTP call.

## Files to Create/Modify

| File | Action |
|---|---|
| `web/extender.js` | modify |
| `tests/prompt-enhancement.test.mjs` | modify |

## Unit Test Requirements

Categorization: TestType `unit` (widget logic in the stubbed DOM and a stubbed host); Speed `fast`; Determinism `deterministic`; no quarantine, no `manual` marker, no browser.

### RED first (required before any implementation)

1. Author the state-vocabulary, resume, revision-memory and declaration-sender cases first.
2. Run `node --test tests/prompt-enhancement.test.mjs` and record RED: no `Refused`/`Incomplete` line exists, no `previous-banner` element exists, there is no Resume control, and no `/h3_extender/enhancement/state` call is ever made (the stubbed host records zero such calls today). A declaration test that passes before the change is measuring the wrong thing.
3. Implement, then confirm GREEN with the full Node suite.

### Test Scenarios

1. **Status vocabulary.** For each payload: plan state `refused` → exactly `Enhancement refused · no video generated` (a bounded reason-class qualifier only); plan state `invalid`, **or** any plan state carrying `reason_class: "incomplete"`, → exactly `Enhancement response incomplete or invalid · no video generated`; a configuration/transport failure → the existing bounded message with no raw body and **no** invented plan state; `stale` → the existing out-of-date string with the closed categories; `interrupted` with no snapshot → `Interrupted run can no longer be resumed — run again.`; `interrupted` with a snapshot → `Interrupted — resume, or run again.`; a missing/unknown plan state → treated as `stale`. A refusal is never rendered as invalid and vice versa, `incomplete` never appears as a plan state, and no provider text appears. The composed review text is displayed byte-identically as received (no local timestamp reformatting).
2. **Previous banner.** With a `previous_proposal`: the banner is present and labelled `Previous proposal`, Approve is disabled, no approval token is offered and the entries are displayed; without one the banner is absent.
3. **Closed state set.** Every state the FE holds after driving the whole cycle (prepare, ready, approve, done, interrupt, resume, refuse, invalid, stale, mode switch) is a member of the closed set; an Automatic run only ever holds one of the nine `automatic-*` members and never `automatic-ready`; the five new/changed transitions are each exercised; a panel collapse/expand changes no plan state.
4. **Resume control.** Visible only for `interrupted` + a non-null `snapshot_id`; absent otherwise with a stated reason; disabled while a resume is in flight; disabled after reload for an invalid snapshot with the "run again" reason and enabled for a valid one; a Resume click builds the `{kind: "resume", snapshot, revision, fingerprint}` carrier shape (step 05) and submits it through the one-shot approval widget, setting no `approval_token` and adding no other member; a malformed/partial snapshot value never becomes a submission.
5. **Revision is memory only.** After a payload, `runtime.enhancementHead` carries the revision/generation/token/fingerprint/project-token; a rebuild re-reads them from the next payload; no widget, project payload or persisted graph value contains the revision or the token; a restored graph's approval value is blanked before any Queue.
6. **Declaration sender.** An authored brief edit, a system-prompt edit, a guide-mode toggle and a guide removal each produce exactly one POST to `/h3_extender/enhancement/state` whose body has exactly `owner_id`, `project_token`, `declaration_id`, `seq`, `revision`, `fingerprint`, `action_state`; the body contains no prompt text, no path and no credential; `api.queuePrompt` is called zero times and the approval envelope is not constructed; a second identical edit produces **no** POST (unchanged fingerprint); three edits during one in-flight declaration produce exactly one follow-up carrying the newest fingerprint and the next `seq`; a `changed: true` response moves a ready proposal to out of date; a `reread: true` response forces the next send to carry the re-read revision; a `foreign_project`/`unbound` response surfaces the bounded error and is not retried in a loop.
6b. **Submission pair.** A Prepare, a Regenerate and an Automatic submission each carry the bounded `revision` + `fingerprint` pair in the carrier; a partial pair is refused by the backend with the unchanged carrier error class (asserted through the stubbed host); an Approve still submits only the naked revision-bound token; a Ref2VA submission carries neither member.
7. **Fingerprint parity.** The JS mirror reproduces the backend's fingerprint for the fixed vector (mode/brief/system-prompt/model/clip ids/timing/anchors/guide rows, including a non-ASCII prompt and a role-bound image identity) to the same 64-hex digest recorded by the Python side, and a single authored-value change changes it. The test fails loudly if the two recipes drift.
8. **Declaration failure.** A rejected POST shows the bounded error, leaves the authored state and any approval untouched, and does not retry automatically; the next edit sends again.
9. **No regression.** Every existing test in the module stays green, including the one-shot envelope, seed, completion, blocked-payload and panel/region suites.

### Dependencies to Mock

The stubbed DOM, the stubbed host `api`/`fetch` surface and the stubbed clipboard. No browser, server, provider or GPU.

### State Verification

The head/revision/generation/token values are asserted to live only in the runtime record (absent from every persisted surface); a Copy, an Expand/Collapse and an unchanged edit each produce zero declarations; a declaration produces zero provider calls (asserted on the queue/transport doubles).

### Run Command

```
node --test tests/prompt-enhancement.test.mjs
node --test tests/*.test.mjs
```

Every command above is a development run, not a gate receipt; a receipt-bearing run (any result recorded as evidence) follows D-16: one isolated child environment (`HOME`/`USERPROFILE`, `XDG_CACHE_HOME`, `TORCH_HOME`/`HF_HOME`, `TMP`/`TEMP` and the ComfyUI user root inside one run-temp root), **no** credential variable in the child, `H3_EXTENDER_SOURCE` pointed at the clean worktree, and a clean `git status --porcelain` with the delivered commit named. Step 15 reads such a receipt back and never re-runs the gate to substitute for a missing one.

## Test Ownership

group: fl2va-plan-states-and-declaration
action: modify
contracts: A3 (arrival channel from the browser, stale/previous states), A6 (Automatic state closure), A7.b (a stale approval never renders), the typed FE↔BE contract's presence/stale rules
files: tests/prompt-enhancement.test.mjs

unit: js-prompt-enhancement-region
covers: web/extender.js (the status vocabulary and its closed classes, the closed plan-state set and the five new/changed transitions, the Previous banner, the Resume control's visibility/enablement/one-shot rules, the memory-only revision record, the coalescing working-state declaration sender and its JS fingerprint mirror)
consumers: the browser hit-test lane (13), the example graphs and docs (14)
build-units: tests/prompt-enhancement.test.mjs

**Affected test paths:** `tests/prompt-enhancement.test.mjs` (mode: add).

## Acceptance Criteria

1. Refusal, incomplete/invalid, configuration/transport error, stale review, out-of-date interruption and Previous are distinct, fixed, bounded renderings, and no raw provider response is ever exposed; `incomplete` and transport failures are reason/response classes, never invented plan states, and the composed text is displayed as received.
2. The FE holds only members of the closed plan-state set, never a compound or unqualified Automatic state, and a missing state renders as stale.
3. Previous stays visible, labelled and never approvable.
4. Resume is offered only for an interrupted plan with a recoverable snapshot, is disabled with a stated reason otherwise, is one-shot per execution and submits the bounded `{kind: "resume", snapshot, revision, fingerprint}` shape without setting an approval token.
5. The revision, approval generation, approval token, fingerprint and project token live only in browser memory, are re-read on load/reload/every status response, and are never persisted.
6. An authored edit, a guide-mode toggle and a guide add/replace/remove each send exactly one working-state declaration on the internal `/h3_extender/enhancement/state` route with exactly the seven declared members, zero provider calls and zero queue submissions; an unchanged fingerprint sends nothing; concurrent edits coalesce with the newest value and the next `seq`; a foreign-project response is bounded and not retried.
7. The JS fingerprint mirror matches the backend recipe on the fixed vector, and Prepare/Regenerate/Automatic submissions carry the bounded revision + fingerprint pair while Approve and Ref2VA submissions do not.
8. The full Node suite is green with zero failures.

## Premise references

G13 (the retirement path and status element the post-CA-02 frontend carries), G12 (card/region structure), G7 (the gate whose refusal classes the states render), G10 (the precedence classes the two no-video lines correspond to). Spec: `## Frontend` (PE panel bullet 2, Clip cards bullet 3, the typed FE↔BE contract and `plan_transitions`), `## Approval, revision, and arrival` (Arrival, Failure and reload), `## Cache, provenance, and resume` (Resume), `## Resolved invariants` 8, A3, A5, A6; plan-index D-3 (the route) and step 05's `fl2va_input_fingerprint` (the recipe the mirror reproduces).

## Boundary declaration

Durable/stateful boundary: **the backend head** (through the declaration route) and **browser memory** (the revision record). The FE is a writer only through the declaration route, which the backend may accept as a no-op; it persists no revision, generation or token anywhere, and it touches no cache file, credential or provider. The state machine is presentation state except where it mirrors a backend-issued plan state; the tests assert both the write path (one POST with exactly seven members) and the negative (nothing persisted, no queue, no provider).

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | every existing test in the module: the one-shot envelope submission suite (`:1017`), the seed suites (`:930-1607`), the completion/blocked-payload suites (`:1679-1988`), the approval-restored-from-graph blanking (`:1790`), the panel/region lifecycle suite (as amended by step 11) and `tests/prompt-scroll-preservation.test.mjs` |
| Adds | the status-vocabulary matrix, the Previous banner, the closed-state-set and transition cases, the Resume control matrix, the revision-memory cases, the declaration-sender cases (one POST, exact seven members, no queue, no provider, unchanged no-op, coalescing, `changed`/`reread` handling), the fingerprint parity vector and the declaration-failure case |
| Harness-change | none |
| Quarantine | none |

## Rollback

Reverting removes the two fixed no-video lines, the Previous banner, the Resume control and the declaration sender; browser-side edits then no longer reach the head, so the backend's head stays where the last submission left it and a review can only go out of date on a new submission. Nothing durable is written by this step except through the declaration route (which a reverted build simply stops calling), so no migration is needed. Revert order: step 13 (which asserts these states), then this step.
