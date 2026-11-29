# Step 16 — A3 offline browser-to-backend composition lane

## Step metadata

- Plan step: 16 (id `CA03-16`)
- Wave: 4 (frontend acceptance lanes)
- Complexity: `expert`
- Touches: `tests/browser-lane/fl2va_a3_lane.mjs`, `tests/browser-lane/fl2va-a3-lane.test.mjs`, `tests/fl2va_a3_host.py`
- Depends on: steps 04, 09, 12, 13, 14
- Dependency reason: `behavior+harness` — the lane needs the stand-in host and fixtures (04), the admission decision and its counters (09), the delivered FE controls and states (12) and the shipped Review-first template (14); it **imports step 13's** browser discovery, isolated profile/temp roots, CDP driver and `web/extender.js` host shim (`tests/browser-lane/fl2va_host_shim.mjs`) instead of duplicating them, so 13 is a real producer edge even though the two lanes assert different contracts (13 geometry, 16 composition)
- Parallel: none (level C of wave 4, after 13 at level B)

## Objective

Give A3 its runnable oracle: one offline lane that loads the **real** `web/extender.js` in a real headless browser against a local stand-in host serving the **shipped** Review-first template, and drives the whole Review-first sequence — Prepare → view the frame and the full prompt → Expand → Copy → Approve — through the **real** backend decision chain (scope gate → FL2VA facts/scene → one provider request over the fake transport → typed decode → post-response schedule/cue validation → atomic publication → admission → renderer entry), asserting the provider-call and renderer counters and the admitted text/indices. This is the A3 composition oracle; the A6 lane (step 13) proves geometry only, and neither lane may pass on a static mock page, a missing browser, a missing stand-in host or an unexercised Resume (review finding R1-B12).

## Implementation Details

The lane lives in its own directory so the default `node --test tests/*.test.mjs` glob stays browser-free and this lane is separately gated (`node --test tests/browser-lane/`). It reuses step 13's browser discovery, isolated profile/temp roots, CDP driver and `web/extender.js` host shim; it does **not** duplicate them.

### File: tests/fl2va_a3_host.py (create)

The Python half of the composition, served over loopback:

1. **`serve_a3(root, *, seed="ready")`** — an in-process `http.server` bound to `127.0.0.1:0` (ephemeral port) with the run temp root as its only writable area. Writes nothing outside it, reads no environment except an explicitly passed mapping, and terminates its thread on `close()`.
2. **The decision chain is the real one.** Each `/queue` request runs, in order: the AST-extracted `_enhancement_scope_error` (step 05) with the submitted facts; `_enhancement_fl2va_facts` + `_enhancement_scene_request` (step 05); the pre-request `pe.validate_fl2va_authored_schedule` (03/08); exactly one `pe.request_proposal(scene, …, transport=FakeTransport, env=<explicit mapping>)`; the post-response `pe.fl2va_post_response_validation` (03); the atomic FL2VA-record publication with the resolved indices (05); the admission decision + approval-token comparison (09); and finally the **recording renderer wrapper** from step 04's `HostStandin` (which calls through to the real `_extend_fl2va` with the conditioner and sampler replaced at their own seams). The host imports `prompt_enhancement` normally and extracts the extender helpers with the same AST idiom every sibling module uses, so no `comfy`/`torch` install is required and no host module import executes.
3. **The counters it publishes** — `provider_calls`, `renderer_entries`, `admissions`, `publications`, `head_revision`, `approval_generations` and the last admitted `{clip_id: {prompt, guide_frames}}` — are the ledger the lane asserts. They are served as JSON and also exposed through a `/counters` endpoint.
4. **Fake transport only.** The provider boundary is step 04's `FakeTransport` with a fixed `ok` answer carrying the three prompt members and per-guide integers; there is no egress, no credential, no key and no real provider.
5. **Confinement.** The host writes only under the temp root it is given (`HOME`/`USERPROFILE`/`XDG_CACHE_HOME`/`TMP`/`TEMP` are not read from the process); a missing temp root or a path outside it is a hard refusal.

### File: tests/browser-lane/fl2va_a3_lane.mjs (create)

The browser driver + the sequence oracle:

1. **`startA3Host({template, viewport})`** — no pytest and no test-runner involvement: it spawns `python tests/fl2va_a3_host.py --port 0 --root <temp>` as a **managed child process** (the lane that starts it terminates it), waits for the announced ephemeral port on stdout, and returns `{url, counters(), close()}`. A child that fails to announce a port within the deadline is a named unavailability.
2. **`startPage({url, shim})`** — serves the generated document from the same host: the document loads the **real** `web/extender.js` and step 13's host shim, embeds the **shipped** `Workflow/H3 FL2VA PE test 1 - review first.json` template with its blank authored state, and exposes the DOM the product builds. The page is generated once per lane run inside the temp root.
3. **`driveReviewFirst()`** — one sequence, executed at one viewport (A6 owns both):
   a. discover and click **Prepare** by role/accessible name;
   b. wait for the ready plan state, then assert the displayed proposed frame/time for the guide and the full prompt text equal the backend's admitted values, and that the backend's `provider_calls` is exactly **1** and `renderer_entries` is exactly **0** (Prepare spent its one request and rendered nothing);
   c. click **Expand** and assert the prompt text is the same and that no approval, head revision or authored value changed;
   d. click **Copy text** (the clipboard is stubbed through CDP `Runtime.evaluate` on `navigator.clipboard.writeText`) and assert the clipboard received the exact shown text, the authored prompt is unchanged, the plan state is still ready and the approval token is unchanged;
   e. click **Approve** and assert `provider_calls` is still **1**, `admissions` is exactly **1**, `renderer_entries` is exactly **1**, and the renderer received the approved text and the resolved guide indices unchanged;
   f. the **interrupted** variant: replay the sequence against a host configured to interrupt after the first committed clip, assert the plan state is `interrupted` and the **Resume** control is discovered and clickable, click it, and assert the resume admission costs **0** provider calls and resumes the committed clip from the snapshot.
4. **Explicit media variants** — one run with First/Last/guide media loaded (synthetic bytes only) and one with the media empty, so the "media loaded / empty as appropriate" requirement is exercised rather than assumed; both use the shipped template plus the lane's in-temp-root variant.
5. **Result contract** — `runA3Lane()` returns (and writes inside the temp root) `{lane_version: 1, sequence: [{step, pass, evidence}], counters: {provider_calls, admissions, renderer_entries, publications}, render_inputs_used: {per_step: [{step, names}]}, dependency_set: [{path, sha256}] (the real `web/extender.js`, the shipped Review-first template, `tests/fl2va_a3_host.py`, the stand-in document), unavailable: null | {reason}}`. **Fail-closed:** a missing browser, a missing host, a static page or an unexercised Resume is reported as a named unavailability or a failed step — never a skip and never a pass.
6. **Receipt command:** `node --test tests/browser-lane/fl2va-a3-lane.test.mjs` (and `node --test tests/browser-lane/` runs both lanes).

### File: tests/browser-lane/fl2va-a3-lane.test.mjs (create)

1. **`test_review_first_prepare_review_expand_copy_approve`** — the named A3 successor for the whole sequence, asserting the counters and the immutable admitted inputs at every step.
2. **`test_prepare_has_no_render_only_dependency`** — the Prepare pass records zero renderer entries, and the host publishes a separate **render-input ledger** `render_inputs_used` (the names the FL2VA render boundary actually resolved: `model`, `clip`, `vae`, `sigmas`, the continuation inputs, `export_profile`) which must be empty after Prepare while the lane's `dependency_set` file list (the real `web/extender.js`, the shipped template, the host module, the generated page) stays non-empty. The two artifacts are asserted separately: the receipt's `dependency_set` is a file-and-hash list, not a render-input list (review finding R2-N7). The render inputs the hook resolves for a non-Prepare carrier are exercised separately (the admission boundary's "resolved inputs, zero samples" case is step 09's).
3. **`test_resume_control_is_exercised`** — the interrupted variant must find and click Resume; a lane run that never exercises it fails.
4. **`test_lane_is_fail_closed`** — with `H3_BROWSER_PATH` pointing at a missing file and with the host refusing to start, the lane reports its named reason and the test fails with it.
5. **`test_confinement`** — every child (browser, Python host) is terminated by the lane, every temp/profile artefact resolves inside the run temp root, the browser navigated only to `127.0.0.1`, and no credential exists in either child's environment.

## Files to Create/Modify

| File | Action |
|---|---|
| `tests/fl2va_a3_host.py` | create |
| `tests/browser-lane/fl2va_a3_lane.mjs` | create |
| `tests/browser-lane/fl2va-a3-lane.test.mjs` | create |

## Unit Test Requirements

Categorization: TestType `integration` (a real browser and a real loopback host driving the real FE and the real backend decision functions, with only the provider transport doubled); Speed `slow` (its own gated lane, outside the default `tests/*.test.mjs` glob — a scope separation, not a `not slow` escape); Determinism `deterministic` (fixed viewport, ephemeral ports, event-based waits with bounded deadlines, no blind sleeps); no quarantine.

### RED first (required before any implementation)

1. Author `tests/fl2va_a3_host.py`, the lane module and the test module first.
2. Record RED in two classes: **creation/collection sanity** (`ModuleNotFoundError`/missing files — not behavioural evidence) and **assertion-level falsification** — before step 05/09/12 land, the Prepare click cannot produce a ready payload (FL2VA is still refused or the FL2VA publish path is absent), no `approval_token` exists to submit, and the Resume control is absent, so the sequence fails at its first backend assertion rather than passing on a page that merely renders.
3. Implement, then confirm GREEN end-to-end and record the receipt (counters + dependency hashes).

### Test Scenarios

1. **Full sequence** — the six-step order above, with the exact counters (Prepare: 1 provider call, 0 renderer entries; Approve: still 1 provider call, 1 admission, 1 renderer entry) and the admitted text/indices asserted against the backend's own record.
2. **Expand and Copy are side-effect free** — plan state, approval token, head revision, authored prompt and the authored guide rows are identical before and after; Copy reaches only the clipboard.
3. **Interrupted + Resume** — the interrupted variant is exercised and Resume costs zero provider calls; a lane that cannot reach the interrupted state is a failed step, not a skip.
4. **Media variants** — loaded and empty media both run through the sequence with the shipped template.
5. **Fail-closed** — missing browser and missing host each produce a named reason and a failing test.
6. **Confinement** — children terminated, artefacts inside the temp root, loopback only, no credential.

### Dependencies to Mock

The provider transport only (step 04's `FakeTransport`); the browser, the loopback host, the FE module, the schedule/cue validators, the record store, the publication and the admission decision are real. The renderer is step 04's recording wrapper that calls through to the real `_extend_fl2va`, with the conditioner and sampler replaced at their own seams — never a replace-only fake in a positive-dispatch assertion.

### State Verification

The lane's receipt is the only persisted output; the backend counters are read from the host after each step (not from the page); the FE's displayed values are compared against the backend's admitted values; the temp root is empty after `runA3Lane()`.

### Run Command

```
node --test tests/browser-lane/fl2va-a3-lane.test.mjs
node --test tests/browser-lane/
node --test tests/*.test.mjs
```

The lane runs under step 15's isolated-environment and clean-commit-identity rules: isolated child home/cache/temp, no credential in either child, `H3_EXTENDER_SOURCE` pointed at the clean worktree, clean `git status --porcelain` and the delivered commit named on the receipt.

## Test Ownership

group: fl2va-a3-composition-lane
action: create
contracts: A3 (the whole Review-first sequence in a real browser, one provider call for Prepare, zero for Approve, no render-only dependency, Resume exercised), A7.a's composer inputs (the admitted text and indices), A6's reachability premise (the controls are the real product's)
files: tests/browser-lane/fl2va_a3_lane.mjs, tests/browser-lane/fl2va-a3-lane.test.mjs, tests/fl2va_a3_host.py

unit: js-a3-composition-lane
covers: the offline browser-to-backend lane (the managed Python host, the generated page over the real `web/extender.js`, CDP role/name driving, the Prepare/Expand/Copy/Approve/Resume sequence, the counter ledger, the dependency-set receipt and fail-closed unavailability)
consumers: the evidence step (15) records the lane receipt; the docs (14) cite the lane
build-units: tests/browser-lane/fl2va_a3_lane.mjs, tests/browser-lane/fl2va-a3-lane.test.mjs, tests/fl2va_a3_host.py

**Affected test paths:** `tests/browser-lane/fl2va_a3_lane.mjs` (mode: add), `tests/browser-lane/fl2va-a3-lane.test.mjs` (mode: add), `tests/fl2va_a3_host.py` (mode: add).

## Acceptance Criteria

1. The lane loads the real `web/extender.js` and the shipped Review-first template in a real headless browser against a loopback stand-in host, and drives Prepare → view → Expand → Copy → Approve as one sequence.
2. Prepare costs exactly one provider call and zero renderer entries; Approve costs zero additional provider calls, exactly one admission and exactly one renderer entry; the renderer receives the approved text and the resolved guide indices unchanged.
3. Expand and Copy change no approval, head revision, authored prompt or authored guide row; the displayed frame/time and prompt equal the backend's admitted values.
4. The interrupted variant is reached, the Resume control is discovered and clicked, and Resume costs zero provider calls.
5. Both media variants (loaded and empty) run through the sequence.
6. A missing browser, a missing host or a static mock page yields a named failure, never a pass; the receipt carries the result, the counters and the dependency-set hashes.
7. Every child is terminated and every artefact is removed from the temp root; the browser navigates only to `127.0.0.1`; no credential exists in either child.
8. The default Node suite stays browser-free and green.

## Premise references

G8/G10 (the producer/consumer seams the host composes: `_enhancement_slot_facts`, `_enhancement_scene_request`, `request_proposal`, `validate_entries`), G7 (the scope gate the host calls), G5/G6 (the publication and renderer selection the counters observe), the internal route block (`extender.py:8697-9114`) used by the FE's declarations, and step 04's `HostStandin` recording wrapper. Spec: `## Acceptance and test migration` (A3, the Receipts paragraph), `## Frontend` (the element inventory and `plan_transitions`), `## Load, sample, and admission` (No-load, admission boundary, failure accounting), `## Environmental Impact` criteria 1-4 and 6.

## Boundary declaration

Durable/stateful boundary: **the run's temporary root only** — the Python host's cache/record root, the browser profile and the generated page all live under it and are removed with it. The lane is a real-process-spawning owner: it starts exactly one Python host and one browser and terminates both itself; it never starts the installed service, downloads a browser or a model, reads a user profile or media, or mutates the process environment (each child receives an explicit environment). The only durable output is the receipt written inside the temp root and handed to step 15.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | every existing test module; step 13's A6 lane and its files; the default Node suite's browser-free property |
| Adds | `test_review_first_prepare_review_expand_copy_approve`, `test_prepare_has_no_render_only_dependency`, `test_resume_control_is_exercised`, `test_lane_is_fail_closed` and `test_confinement`, plus the lane harness and the Python composition host |
| Harness-change | `tests/fl2va_a3_host.py` (the loopback composition host over the real decision functions), `tests/browser-lane/fl2va_a3_lane.mjs` (the browser driver and sequence oracle) |
| Quarantine | none |

## Rollback

Deleting the three files removes only the A3 lane; the product, the A6 lane, the default Node suite and every receipt consumer are unaffected, and A3's evidence becomes a named gap rather than a pass. The lane adds no product file and no new dependency.
