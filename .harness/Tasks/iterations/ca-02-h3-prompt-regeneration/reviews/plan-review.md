# CA-02 — Plan review history

Cumulative, append-only, reviewer-owned plan-phase history for `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/plans/CA-02-h3-prompt-regeneration/` (owner of mechanics: `Harness files/Skills/workflow/references/review-loop.md`; review criteria: `Harness files/Skills/review/references/plan-review.md`).

## Round 1 — NEEDS-REVISION — 9212f8c2c05f129978197bce6603c40ad41f67e89502a6dc93e3eb56c1d2343c

Reviewer: CallAgent advisor `advisor-548aea05` (first formal plan-phase reviewer; consultation address = CallAgent task id `advisor-548aea05`).
Independence: independence_basis — a separate session and context from the planner, the spec author, the spec amender (`h3-02-spec-amender-r1`), both spec reviewers (`advisor-cd700134`, `h3-02-spec-reviewer`) and both pre-spec consultations (`advisor-409049ea`, `advisor-23e80646`); this reviewer took no part in any decision under review and read no advisor advice file. Findings come from the plan, the approved spec, the evidence reports and source, not from any author summary.
Model/route: Claude Opus 5.5 (`claude-opus-5-5`) via the CallAgent advisor route; no substitution.
Date: 2026-11-28.

**Reviewed identity.** Construction: for each file of the ordered list `plan_index.json`, `CA-step-01-prompt-only-host-seam.md`, `CA-step-02-carrier-and-proposal-transaction.md`, `CA-step-03-node-action-transaction-and-automatic-run.md`, `CA-step-04-seed-aware-render-identity.md`, `CA-step-05-frontend-prompt-only-submission-lifecycle.md`, `CA-step-06-frontend-review-first-region-and-cards.md`, `CA-step-07-test-workflow-graphs.md`, `CA-step-08-docs.md`, append `<file name>\n<lowercase SHA-256 hex of the file's raw bytes>\n` to one UTF-8 string; the identity is the SHA-256 of that string: **`9212f8c2c05f129978197bce6603c40ad41f67e89502a6dc93e3eb56c1d2343c`**. Per-file hashes: `plan_index.json` fe2464a9…2773, step 01 940f8e52…6eda, 02 4edafd68…3896, 03 8d4794d5…7f40, 04 57061636…445b4f, 05 c1a2bf15…a4e4, 06 604e422e…628f, 07 45779bd1…bae, 08 561ab79e…5e95. Cross-check: the review-loop producer `python -m callagent_server.workflow.artifact_hash --plan-set <abs plan_index.json> --project-root <abs worktree> --json` returns identity `5ba56b66c2ea403dff4b30eb3bbe3d1e7aa25852192bfee1148d32cf06338865` over the same step bytes; either value names the same bytes, and a future approval should bind the producer's value as `approved_hash`. Spec bound: `specs/CA-02-specs.md` SHA-256 `88d38a14bea45a91359b533831780cdaa6a929e8463c9014e13bcb543cdd4f2d` (recomputed, matches). Code at worktree `216158c` (product files equal `6e1c770`); host ComfyUI 0.46.3 at `D:\Comfyui-new-1\ComfyUI`, frontend 1.59.6.

### Plan: CA-02-h3-prompt-regeneration

#### Plan assessment

Eight steps in six derived waves cover the approved mechanism: sink and lazy split (01), carrier grammar and compare-and-swap publication (02), the node transaction and Automatic token (03), seed-aware render identity (04), client submission lifecycle (05), region and cards (06), example graphs (07) and docs (08). The structure is sound. Dependencies, waves, file contention, `touches` against prose, and phase-A ownership all pass. The plan is still not executable as a contract. Seven blockers remain:
- Four spec requirements have no implementing or verifying owner: explicit-truncation rejection, the installed-host composition, the AC4 encoder/tokenizer checks, and the request identity on the payload.
- One spec Test-Migration row (Automatic reuse) is contradicted.
- The seed design has two defects. Step 04's seed-in-digest rule meets the client's queue-time seed advance and breaks Full-Batch resume and peer reuse, while the plan states the cost as "re-render once". Step 06's "advance exactly as today" rule cannot give `after: fixed` clips fresh seeds.

#### Composition oracle check

- **Prompt-only route.**
  - Producer: `submitPromptOnlyAction` (step 05, new). It builds the API copy, adds the sink at output index 3 (`extender.py:6247` `RETURN_TYPES` index 3 = `status` STRING) and calls `api.queuePrompt(0,{output,workflow},{partialExecutionTargets})`.
  - Consumers: host `/prompt` admission, then the scheduler and the Extender `check_lazy_status` / `extend`.
  - Boundary: host scheduler plus lazy resolution (`execution.py:164-195`, `:525-541`; `comfy_execution/graph.py:135-141`).
  - Permitted fake: the provider transport.
  - Mandatory assertions: the forbidden set does not execute and the positive control does execute.
  - **Not owned by any step** (see R1-B4). The step 01 fixture re-models the host instead of driving it, and step 03 asserts only the hook's return list.
- **Proposal record.**
  - Producer: `publish_proposal` (step 02).
  - Consumers: `read_proposal`, plus the approval readback through `approval_matches` (step 03 scenario 5).
  - Ownership and cardinality are declared (one write per action, none on mismatch). ✅
- **Render cache descriptor.**
  - Producer: `store_segment(... generation_seed, render_provenance)` (`ref2va_independent.py:1730-1743`).
  - Consumer: `computed_reuse_decision` (`:1044-1076`) on the next run.
  - The oracle seeds an identical seed on both sides, so it never exercises the real client seed advance between runs (see R1-B1).

#### Parallel-safety (BLOCKING check) — PASS

File → steps: `extender.py`→[01,03,04]; `web/extender.js`→[05,06]; `tests/test_prompt_enhancement_flow.py`→[01,04]; every other file → one step.

Waves recomputed from `depends_on` as topological levels:
- L1 = {01, 02}: disjoint files ✅
- L2 = {03} ✅
- L3 = {04 (deps 1,3), 05 (dep 3)}: disjoint files (`extender.py`/`ref2va_independent.py`/two Python tests vs `web/extender.js`/new `.mjs`) ✅
- L4 = {06} ✅
- L5 = {07} ✅
- L6 = {08} ✅

Every multi-step file is serialized by an explicit acyclic edge: 01→03→04 for `extender.py`, 05→06 for `web/extender.js`, 01→04 for the flow test. No dangling targets and no cycles. The index prose agrees with the graph. **No collision.**

`touches` ↔ "Files to Create/Modify": exact in both directions for all eight steps. Phase A ownership: `python -m callagent_server.workflow.plan_ownership --plan-ownership <plan_index.json> --phase a --json` → `[]`, so every declared group has exactly one touch-backed owner.

#### Spec conformance — verified against source

- Sink and admission facts (step 01) hold:
  - The host rejects a non-output target and admits an `OUTPUT_NODE` sink (probe F/B, P-spec-09).
  - The Extender is `OUTPUT_NODE = False` (`extender.py:6258`), and the sink-to-output-3 link targets the `status` STRING (`extender.py:6247-6255`). ✅
- Lazy-hook semantics (step 01) hold:
  - A linked-but-unresolved input arrives as `None` via `mark_missing()` (`execution.py:174-187`).
  - Requested names are filtered to `x not in input_data_all or x in missing_keys` (`execution.py:535-537`).
  - Requesting an absent name raises `NodeInputError` (`comfy_execution/graph.py:135-141`).
  - So "request only when `None`, never when `_LAZY_UNCONNECTED`" (`extender.py:154`) is the correct non-action rule. ✅
- `extend()` tolerates the skipped inputs before the enabled branch:
  - `sigmas` and `continue_existing_video` are read via `kwargs.get` (`extender.py:6977-6984`).
  - `model`/`clip`/`vae` are only packed into `render_inputs` (`:7022-7050`).
  - Step 03's prompt-side refine refusal is needed because the render guard (`:6986-6990`) cannot see a skipped native continue input.
  - `owner == str(unique_id)` (`:6996`) makes `prompt[owner]` the right lookup. ✅
- Client submission seam (step 05):
  - The installed `api.queuePrompt(e,t,n)` posts `client_id: this.clientId??""` and forwards `n.partialExecutionTargets` (`api-JLcAOZTz.js`).
  - `app.queuePrompt` drains `widget.beforeQueued?.({isPartialExecution})` immediately before `graphToPrompt` (`app-CfkZixD5.js`), so the Automatic `beforeQueued` token writer is feasible.
  - Caveat: the direct `api.queuePrompt` path bypasses both the `beforeQueued` and `afterQueued` drains (see R1-N1). ✅
- Carrier on `enhancement_approval`:
  - The carrier is the existing widget at `extender.py:6232-6238`, and the closed four-shape grammar (step 02) matches the spec Integration Pattern.
  - No widget position is added for the carrier. ✅
- Widget order and legacy loading:
  - Exactly one trailing `bulk_randomize_seeds` widget follows `enhancement_approval`, and `PINNED_REQUIRED_ORDER`/`PINNED_OPTIONAL_ORDER` stay untouched (`tests/test_prompt_enhancement_flow.py:113-168`).
  - This is the spec's sanctioned append form. ✅
- The inert refresh integer stays a fingerprint component, with no increment and no display (step 06 item 2, spec R1-M3). ✅
- Provenance version bump (step 04) is real:
  - `provenance_matches` rejects any version ≠ `PROVENANCE_VERSION` (`ref2va_independent.py:1026-1041`).
  - The stated "once" cost is not the whole cost (R1-B1).
- Motion-On boundary:
  - Step 04 leaves the FL2VA and Motion-on dispatches (`extender.py:7068-7097`, `:7121+`) untouched.
  - Step 08 states the supported path and the Motion-on cache limitation.
  - The bulk toggle's behaviour outside Ref2VA + Motion Off is unspecified (R1-N3).

Acceptance-criterion map:

| AC | Owner(s) | Status |
|---|---|---|
| AC1 Manual prompt-only composition | 01 (sink), 03 (transaction, skip set), 05 (submission), 06 (actions) | **gap** — installed-host composition and the Live-evidence host execution record have no owner (R1-B4) |
| AC2 Failure/race/approval | 02, 03 | **gap** — explicit-truncation rejection not implemented by any step (R1-B3) |
| AC3 Automatic/Off carrier identity | 02, 03, 05, 06 | partly contradicted — empty-carrier Automatic keeps the superseded reuse (R1-B6) |
| AC4 Review fidelity and UI | 06 | **gap** — encoder-boundary full-prompt oracle and the offline tokenizer tail check unowned (R1-B7) |
| AC5 Seeds | 04, 06 | **wrong oracle and false cost** (R1-B1, R1-B2) |
| AC6 Test graphs | 07 (+ artifact verification) | owned; minors R1-N4, R1-N5 |
| AC7 Submission lifecycle and cost | 05, 08, 01 | owned except payload correlation (R1-B5) |
| AC8 Non-action resolution | 01 (non-action), 03 (action) | owned ✅ |

Non-Goals respected: no deferred refresh, no automatic overwrite of card text, no test-only provider network call, no render-quality claim.

#### `plan_index.json` schema — PASS

- `plan_id` matches the folder name, `spec_id` is `CA-02`, `iteration` matches, and `steps[]` holds eight entries.
- Every step has `number`, `file`, `description`, `touches`, `depends_on`, `complexity` and `status: pending`.
- There are no progress counters; `status: draft` is static.

#### `complexity` tier grades

01 frontier, 02 expert, 03 frontier, 04 expert, 05 frontier, 06 expert, 07 standard, 08 low. All are inside the enum and defensible: 01, 03 and 05 carry the novel host/lifecycle seams. Complexity is copied 1:1 onto `QueueEntry.tier` and drives model-pool routing.

#### Test Lifecycle Declarations

- All seven fields are present in every step, with `none` stated where it applies.
- No step declares `Retires`, and nothing is skipped, quarantined or excluded.
- Step 06's four `Replaces` entries name real tests (`tests/prompt-enhancement.test.mjs:407`, `:586`, `:844`, `:1065`) with detection power, reason and surviving proof. ✅
- Two lifecycle defects are folded into R1-B1 and R1-B6:
  - Step 04 reverses the CA-01 seed-independence assertion (`tests/test_prompt_enhancement_render.py:573-589`) without a `Replaces` entry.
  - Step 03 preserves the superseded Automatic-reuse assertion (`tests/test_prompt_enhancement_flow.py:1350-1368`).

### Issues Found

1. **R1-B1 — Seed-in-digest meets the client's queue-time seed advance: resume and peer reuse are lost, and the stated "re-render once" cost is false.**
   - **Mechanism, verified in source:**
     - Step 04 folds the effective sampler seed into every version-2 digest (step 04 items 2 and 4).
     - The client advances the seed of every non-validated clip at each render admission. `jsonWidget.afterQueued` calls `advanceSeedAfterGenerate` for every `!clip.validated` clip whenever the submission is not review-only (`web/extender.js:8396-8402`).
     - The default policy is `randomize` (`web/extender.js:2266`). The advance exists to keep each queued job cache-distinct (`:2272`), while per-clip checkpoint reuse was deliberately seed-blind.
     - CA-01 pinned that design: "Neither the seed nor the proposal identity is an input: the digest cannot be invalidated by a re-seed" (`tests/test_prompt_enhancement_render.py:573-589`).
   - **failure_scenario:**
     - An enhanced full-batch render of N clips (seeds S1) completes, or is interrupted after clip k. `afterQueued` has already moved every non-validated clip to S2.
     - The next Approve or Queue (for example after regenerating one clip's prompt) submits S2. Every marked, computed, non-validated clip then fails `provenance_matches` and is re-rendered, not just the changed one.
     - That costs N renders instead of one, and the interrupted run cannot resume completed clips. This contradicts the shipped "Full Batch: Interrupt, Save & Resume … without losing completed work" promise (`README.md:227-231`).
     - After one bulk-On render, even Off-mode runs lose resume for those clips, because they now carry the marker (`ref2va_independent.py:1364`).
     - Step 04 claims the cost is "re-renders every clip whose checkpoint was written by the previous provenance version" once (step 04 Rollback). Step 08 would publish "re-rendered once" (item 7b). Neither is true.
     - Step 04's tests seed identical values on both sides (scenarios 2-3), so they pass this regression.
   - **Disposition: fix-needed.** **label:** blocking. **operative_surface:** yes.
   - **Required change:**
     - (a) The planner specifies an admission/identity rule that satisfies AC5 ("with the override On … cannot reuse an earlier computed render on a seed mismatch") and keeps CA-01 resume and peer reuse. Examples: fold the seed only for a render admitted under the bulk override; or have the client not advance a computed, non-validated clip's seed. State which, with its consequence for the spec's Seeds bullet.
     - (b) Declare the CA-01 assertion at `:573-589` under `Replaces` with its detection power, why it existed (the re-seed-on-every-queue design) and the surviving proof.
     - (c) Add scenarios that drive two consecutive submissions with the client's real seed advance between them: resume after interrupt, and peer reuse after a one-clip regeneration plus Approve.
     - (d) State the true cost in step 08.
   - **Routing note:** if the only consistent option narrows the spec's Seeds decision, or accepts the resume regression, that is a user decision. The orchestrator must surface it rather than the planner or this reviewer settling it.

2. **R1-B2 — Step 06's bulk-seed rule cannot give fixed-policy clips fresh seeds, and the oracle would pass that.**
   - **What step 06 says:**
     - Item 5: on switch On, assign once; at admission, "the existing `advanceSeedAfterGenerate` loop … runs exactly as today …, so … each later run gets a new one".
     - `advanceSeedAfterGenerate` does nothing for `seed_mode: "fixed"` ("fixed deliberately does nothing", `web/extender.js:2280`). `increment`/`decrement` step by one rather than rolling.
     - Item 5 also promises Off "restore[s] the per-clip seed policies", which implies On changed the policies. No storage is specified, so restore after a save/reload with On is undefined (spec AC5: "old graph reload").
   - **failure_scenario:**
     - Bulk On, one non-validated clip on `after: fixed`. Render 1 samples the assigned seed X; `afterQueued` leaves X; render 2 samples X again.
     - Spec AC5 ("consecutive actual renders sample distinct controlled fake seeds for unvalidated clips") fails.
     - Scenario 8 never drives two renders of a fixed-policy clip, so the test passes.
   - **Disposition: fix-needed.** **label:** blocking. **operative_surface:** yes.
   - **Required change:**
     - State the admission rule under On. For example: at each render admission, roll a fresh random seed for every non-validated active-timeline clip regardless of `seed_mode`; never roll on prepare/regenerate/failed/stale. Policies then stay untouched and Off needs no restore store. Otherwise, name where the prior policies persist across save/reload.
     - Add a fixed-policy two-render scenario and a reload-with-On scenario.

3. **R1-B3 — Explicit provider truncation is never rejected: no step implements it, and step 03's scenario 7 relies on it.**
   - **Evidence:**
     - Spec Render bullet: "reject an explicit provider truncation completion rather than presenting it as full". P-spec-05 records that response extraction "does not test provider finish reason". AC2 lists "explicitly truncated" responses.
     - `_response_content` reads `choices[0].message.content` and never inspects `finish_reason` (`prompt_enhancement.py:1258-1287`).
     - Step 02, the sole owner of `prompt_enhancement.py`, declares `prompt_enhancement.py:751-1505` untouched. Step 03 does not touch the file, yet its scenario 7 expects "an explicitly truncated/invalid provider answer" to leave the record unchanged.
   - **failure_scenario:**
     - A mocked response with `finish_reason: "length"` whose content still parses as a valid entries object is validated and published as full text.
     - Step 03's scenario either fails, or is written with a malformed body that already fails parsing. That weak oracle passes the missing behaviour.
   - **Disposition: fix-needed.** **label:** blocking. **operative_surface:** yes.
   - **Required change:**
     - Step 02 owns a `finish_reason` check: an explicit truncation such as `"length"` becomes a typed `ValidationError` before content extraction.
     - Add its acceptance, negative and absent-field scenarios, and correct the "untouched" declaration.
     - Step 03 keeps the composed no-publish oracle using a valid-JSON truncated response.

4. **R1-B4 — AC1's installed-host composition and the spec's Live-evidence host execution record have no owner, and step 01's fixture is self-modelled.**
   - **What the spec requires:**
     - AC1: "on a synthetic installed-host graph … Prepare … executes none of the forbidden set … Positive control in the same run" and "Add a host-composition case in the same shape as the recorded probe … the Extender's `ui` payload still arrives".
     - Live evidence declaration: "Linked-input target isolation needs a versioned synthetic host execution record with dependency set: host scheduler/API, new target registration, `extender.py`, `prompt_enhancement.py` and their UI action glue."
   - **What step 01 provides instead:**
     - "An in-process fixture **models the host rules**" with stand-in nodes. Admission, `prompt_no_outputs` rejection, exclusion and `ui` delivery are therefore asserted against the fixture's own model, a tautology except for the two `OUTPUT_NODE` flags.
     - The fixture has no host cache, so it cannot distinguish requested-from-cached. The probe needed tag bumps for that (`reports/host-probe.md` Findings 3).
     - The real Extender appears only as `OUTPUT_NODE is False`. Step 03 tests the hook's return list in isolation. No step owns a run of the real pack on the pinned host. Step 07's artifact verification covers the UI record only.
   - **failure_scenario:**
     - A non-lazy Extender input in the reference topology (for example a `ref_pack` or prompt-library source wired through a node that consumes the VAE/CLIP loader) pulls a forbidden loader into the sink's ancestry during Prepare.
     - Alternatively, a host-side difference between the probe's V1 stand-ins and the real node's thirteen-name hook leaves a forbidden node executing.
     - Every planned test still passes, and the spec's required evidence record does not exist at closeout.
   - **Disposition: fix-needed.** **label:** blocking. **operative_surface:** yes.
   - **Required change:**
     - Add an owned Artifact Verification Requirement, in step 03 or a new step after 05, for the versioned synthetic host execution record. It runs the real pack (real Extender, real sink, a client-shaped API copy) on an isolated pinned host in the probe's discipline: CPU, loopback, scratch roots, whitelisted pack, hostile/recording render-loader stand-ins, tag bumps against cache, no provider network.
     - Name the provider seam. For example: a pre-seeded current record so Prepare is a zero-call pass for the isolation run, plus an in-process transport for the one-request case.
     - Assert the forbidden set, the positive control, `ui` delivery, and the G′ cache cost.
     - Re-scope step 01's fixture claims to the product facts it can actually prove.

5. **R1-B5 — The BE↔FE "request identity" has no producer, and step 05's release condition (a) cannot correlate a payload.**
   - **Evidence:**
     - Spec BE↔FE: Proposal/status carries "Request identity … updates only matching node request". The Manual-regenerate bullet: "use input and proposal identity plus a request identity to guard publication and correlate UI updates".
     - `_enhancement_payload` carries mode, status, identity, entries, categories and message, with no request identity (`extender.py:5518-5546`). Step 03 does not add one.
     - The client receives the payload through `nodeType.prototype.onExecuted(message)` (`web/extender.js:8882-8888`), which carries no prompt id.
     - Step 05 item 4(a) nonetheless releases on "a payload whose submission nonce/prompt id matches the record (`applyEnhancementPayload` gains the correlation)".
   - **failure_scenario:**
     - A late payload from an earlier action, or one from before a project/mode switch, arrives through `onExecuted` while a new action is in flight.
     - Nothing in it identifies its request, so the client either publishes the wrong snapshot into the new record or cannot match its own payload. In the second case it falls through to condition (d) and a history read.
     - The spec's stale-completion guard is unimplementable as written.
   - **Disposition: fix-needed.** **label:** blocking. **operative_surface:** yes.
   - **Required change:**
     - Step 03 echoes the parsed carrier's nonce, or the token for Automatic, as a request identity in the payload, and asserts it.
     - Step 05 correlates on it, or explicitly listens to the API `executed` event's `prompt_id` instead of `onExecuted`, and tests the late-foreign-payload case.

6. **R1-B6 — Step 03 preserves the superseded Automatic-reuse assertion instead of replacing it.**
   - **Evidence:**
     - Spec Test-Migration: "Replace | … Automatic reuse assertions where present | Deliberately superseded; replace with … fresh-Run assertions". Spec Closed Iterations supersedes CA-01's "Automatic reuse" decision.
     - `test_automatic_renders_in_the_same_execution_and_retries_free` asserts that a second Automatic call makes zero provider calls (`tests/test_prompt_enhancement_flow.py:1350-1368`).
     - Step 03 keeps it green by making an empty carrier in Automatic "an ordinary cacheable submission (today's behaviour)" (item 5) and lists it under Preserves.
   - **failure_scenario:**
     - An Automatic Run reaches the node without a token, for example from a submission path that does not drain `beforeQueued`, or the writer fails to install on a rebuilt node.
     - The run silently reuses the previous proposal with no request and no error. That is exactly the superseded behaviour, and the preserved test certifies it as correct.
   - **Disposition: fix-needed.** **label:** blocking. **operative_surface:** yes.
   - **Required change:**
     - Define empty-carrier Automatic consistently with "one fresh request per deliberate Run": either a fresh request, or a named configuration refusal that names the UI requirement.
     - Declare the old test under `Replaces` with detection power, reason and surviving proof.

7. **R1-B7 — AC4's encoder-boundary oracle and the offline tokenizer tail check have no owner.**
   - **Evidence:**
     - AC4: "the mocked encoder boundary receives the same full prompt apart from documented tag remap. The actual stable H3 tokenizer tail check is repeated offline."
     - Step 06 covers only the UI half.
     - Step 03 scenario 5 stops at the renderer spy.
     - Step 04 has no long-prompt scenario, even though its harness already captures the conditioning prompt (`tests/test_prompt_enhancement_render.py:1351`, used at `:1565-1567`).
     - No step or artifact verification owns re-running the tokenizer tail check (spec Codebase Audit: previously done only in authoring).
   - **failure_scenario:** a slice or normalisation between the validated entry and conditioning (for example reusing a display cap, or a tag-remap that drops the tail) passes every planned test.
   - **Disposition: fix-needed.** **label:** blocking. **operative_surface:** yes.
   - **Required change:**
     - Step 04 adds an 8,000-character prompt (markup-like characters, Unicode, newlines, sparse tags, tail marker) that reaches the conditioning seam byte-exact apart from the documented remap.
     - One step carries an artifact-verification item for the offline H3 tokenizer tail check, with no weights and no network, plus its receipt.

8. **R1-N1 — The direct `api.queuePrompt` path never runs the `afterQueued` consumer that step 05 item 7 assigns to it.**
   - In the installed frontend, the `beforeQueued`/`afterQueued` drains run only inside `app.queuePrompt` (`app-CfkZixD5.js`).
   - A `"prepare"`/`"regenerate"` intent written before a direct submission is therefore never consumed for that submission and leaks to the next ordinary Queue.
   - Today `enhancementIsReviewOnlyPrepare` (`web/extender.js:7349-7353`) makes the leak mostly benign.
   - Item 3's statement that `app.queuePrompt` "cannot carry a target list" is inaccurate: it accepts `queueNodeIds`. The direct path is still required to inject the sink.
   - Specify that the prompt-only path writes no `afterQueued`-consumed intent, and add a no-leak scenario.
   - **label:** non-blocking. **operative_surface:** yes.

9. **R1-N2 — An ordinary Review-first Queue still loads every render-only input.**
   - With an empty carrier, step 03 item 6 falls through to request all thirteen. A Review-first Queue without an approval never renders, yet it still loads the ~23 GB checkpoint.
   - Step 08 nonetheless records CA-01's "Prepare still resolves the model loader" soft constraint (`CHANGES.md:81`) as superseded outright.
   - Either have the hook also skip for `review_first` without an approval identity, or narrow the CHANGES wording to the button action.
   - **label:** non-blocking. **operative_surface:** yes.

10. **R1-N3 — Bulk-seed toggle outside Ref2VA + Motion Off is unspecified.**
    - `bulk_randomize_seeds` is not forwarded to the FL2VA or Motion-on dispatches (step 04 item 3), so their computed checkpoints keep their own rules.
    - The spec's "legacy unmarked checkpoints must not silently bypass an explicit bulk-randomize request" is unaddressed there. This reviewer did not verify those paths' reuse keys.
    - Step 06 should disable or annotate the toggle in those modes, or step 08 should state the bypass explicitly.
    - **label:** non-blocking. **operative_surface:** yes.

11. **R1-N4 — Spec Files Affected promises "brief usage notes" in the two templates, but step 07 adds none.**
    - Usage text lives only in the README (step 08).
    - Add a note node, and allow it in the sanitization oracle, or record the deviation.
    - **label:** non-blocking. **operative_surface:** yes.

12. **R1-N5 — Step 07 does not pin the saved shape of `LoadLoraModel` rows.**
    - `LoadLoraModel` is a V3 dynamic-row node (`comfy_extras/nodes_lora_stack.py:15-59`; the row has `enabled`, and `row["enabled"]` is read at `:55`).
    - The structural oracle's "row enabled at strength" check depends on the 1.59.6 saved shape, which the step does not pin.
    - Derive it from a pinned-frontend save during the artifact check.
    - **label:** non-blocking. **operative_surface:** no.

13. **R1-N6 — Step 01 Rollback calls the new boolean "hidden", but it is visible until step 06 hides it (waves 1-3).**
    - **label:** non-blocking. **operative_surface:** no.

14. **R1-N7 — Step 03 has no explicit Automatic failure scenario.**
    - "Fresh invalid output does not render" (AC3) and "on provider failure, stop without sampling" need one scenario with the renderer spy at zero for Automatic, separate from the generic scenario 7.
    - **label:** non-blocking. **operative_surface:** no.

### Risks

- **High:** the seed identity design (R1-B1). It touches a shipped feature (resume) and may need a user decision.
- **Medium:** the real-host composition (R1-B4). The skip set is proven only for synthetic probe nodes.
- **Medium:** payload correlation (R1-B5) in the client lifecycle.
- **Low:** the rest; mechanical fixes.

### Recommendation

Revise. The fixes are mostly additive: one check in step 02, one payload field in step 03, one admission rule in step 06, the scenario and lifecycle declarations, and one owned host-execution record.

R1-B1 needs a planner proposal first. If that proposal changes the reach of the spec's Seeds decision, or accepts the resume regression, the orchestrator must put the choice to the user before re-review.

### Set-level verdict

**NEEDS-REVISION.** There are seven blockers (R1-B1…R1-B7), each with the failure scenario stated above:
- false stated cost and lost resume (B1)
- wrong seed oracle (B2)
- unowned truncation rejection (B3)
- unowned installed-host composition record (B4)
- missing request identity (B5)
- spec Test-Migration contradiction (B6)
- unowned AC4 encoder/tokenizer checks (B7)

Parallel-safety, schema, ownership and lifecycle-field completeness pass.

### Finding Continuity

| id | material_signature | severity | blocking label | failure scenario | status | verified fix-attempt count |
|---|---|---|---|---|---|---|
| R1-B1 | Seed in render digest × client queue-time seed advance: Full-Batch resume and peer reuse lost; "re-render once" cost false; CA-01 seed-independence pin reversed without Replaces | major | blocking | Interrupted/re-approved enhanced batch re-renders every non-validated marked clip (N renders, resume broken); docs publish a false cost | open | 0 |
| R1-B2 | Bulk-seed On relies on today's per-policy advance; fixed clips get no fresh seed; restore storage undefined | major | blocking | Fixed-policy clip samples the same seed on consecutive bulk-On renders; AC5 fails while scenario 8 passes | open | 0 |
| R1-B3 | Explicit provider truncation (`finish_reason`) rejection has no implementing step | major | blocking | Truncated-but-parseable response is published as full; step 03 scenario 7 fails or uses a weak oracle | open | 0 |
| R1-B4 | Installed-host composition / Live-evidence host execution record unowned; step 01 fixture self-models the host | major | blocking | A forbidden loader executes during Prepare in the real topology while all tests pass; required evidence absent | open | 0 |
| R1-B5 | No request identity in the backend payload; `onExecuted` has no prompt id; release (a) cannot correlate | major | blocking | Late/foreign payload published into the new in-flight record | open | 0 |
| R1-B6 | Superseded Automatic-reuse assertion preserved via empty-carrier reuse instead of replaced | major | blocking | Token-less Automatic Run silently reuses the old proposal, certified by the preserved test | open | 0 |
| R1-B7 | AC4 encoder-boundary full-prompt oracle and offline tokenizer tail check unowned | major | blocking | Slicing between validated entry and conditioning passes every planned test | open | 0 |
| R1-N1 | Prompt-only intent assigned to `afterQueued`, which the direct `api.queuePrompt` path never runs | minor | non-blocking | — | open | 0 |
| R1-N2 | Ordinary Review-first Queue still resolves render-only inputs; CHANGES supersession overstated | minor | non-blocking | — | open | 0 |
| R1-N3 | Bulk toggle behaviour in FL2VA / Motion-on unspecified | minor | non-blocking | — | open | 0 |
| R1-N4 | Template "brief usage notes" (Files Affected) have no owner | minor | non-blocking | — | open | 0 |
| R1-N5 | `LoadLoraModel` V3 row serialization not pinned for the structural oracle | minor | non-blocking | — | open | 0 |
| R1-N6 | Step 01 Rollback calls the new widget hidden before step 06 hides it | minor | non-blocking | — | open | 0 |
| R1-N7 | No explicit Automatic provider-failure/no-render scenario in step 03 | minor | non-blocking | — | open | 0 |

### Certification scope

- `certification_scope`:
  - Plan-structure validity: index fields, enums, `touches`↔prose, acyclic `depends_on`, derived waves, no same-wave file collision, phase-A ownership `[]`.
  - Lifecycle-field presence and the four step 06 `Replaces` entries.
  - The source-verified premises cited above, at `216158c` (product = `6e1c770`) and host 0.46.3 / frontend 1.59.6:
    - lazy-input semantics `execution.py:164-195, 525-541`, `comfy_execution/graph.py:135-141`
    - Extender outputs and hook `extender.py:154, 6247-6284, 6934-7056`
    - provenance gate `ref2va_independent.py:619, 1026-1085, 1364, 1442-1478, 1730-1743`
    - seed advance `web/extender.js:2265-2281, 8381-8424`
    - approval path `web/extender.js:7349-7353, 7496-7541, 7566-7569`
    - payload delivery `web/extender.js:8750-8769, 8882-8888`; `extender.py:5518-5546`
    - response parsing `prompt_enhancement.py:1258-1287`
    - frontend `api.queuePrompt` / `beforeQueued` drain in the installed bundles
  - The AC map above.
- `explicit_non_claims`:
  - No code, test or host execution was run; no provider, GPU, ComfyUI server or user media was used.
  - Not verified: the FL2VA and Motion-on reuse keys (R1-N3); the 1.59.6 saved shape of `LoadLoraModel` rows (R1-N5); line-level citations in steps 05/06 beyond the ranges named above; P-spec-01…P-spec-16 beyond the ranges this round depended on.
  - This verdict certifies no implemented artifact and no effective state.
- `scope_disposition`:
  - Plan scope matches the approved spec's In-Scope list and respects Out-of-Scope: Motion On, FL2VA enhancement, multiple providers, saved-project cleanup and user-server changes.
  - R1-B1's resolution may need a scoped user decision on the Seeds bullet; no other finding reopens a spec decision.
- `independence_basis`: as stated in the header; this is the CallAgent advisor's first formal review of the plan phase.
- model/route/substitution: Claude Opus 5.5 via the CallAgent advisor route; no substitution.
- Independence scenarios:
  - Missing evidence resumes this same consultation address.
  - User-delegated decisions (the spec's Key Decisions) are not re-decided here. R1-B1 is raised as an evidence-backed premise finding, and its decision component routes to the user.

Critical-path check: yes — the plan is the shortest path to the product outcome, but seven blockers keep it from being executable. The cheapest alternative is a single targeted amendment: one `finish_reason` check, one payload field, one bulk-admission rule, the Replaces declarations, the scenarios, and one owned host-execution record. A planner proposal plus a scoped user decision is needed only for R1-B1. There is no need to re-plan the set.

## Round 2 — NEEDS-REVISION — 5ba56b66c2ea403dff4b30eb3bbe3d1e7aa25852192bfee1148d32cf06338865

Reviewer: `h3-02-plan-reviewer` — a fresh inline reviewer session spawned by the `lead` orchestrator in this worktree; consultation address = agent name `h3-02-plan-reviewer` in the `lead` collaboration tree. Plan-review criteria: `Harness files/Skills/review/references/plan-review.md`; history/continuity mechanics: `Harness files/Skills/workflow/references/review-loop.md`; plan schema: `Harness files/Skills/write-doc/references/plan-writing.md`.
Independence: independence_basis — a separate session and context from the planner, the spec author, the spec amender (`h3-02-spec-amender-r1`), both spec reviewers (`advisor-cd700134`, `h3-02-spec-reviewer`) and both pre-spec mechanism consultations (`advisor-409049ea`, `advisor-23e80646`); this reviewer authored no part of the plan or the spec and took no part in any decision under review, and read no advisor advice file. Findings come from the plan set, the approved spec, the evidence reports and the source at the pinned revisions, not from any author summary.
Model/route: DeepSeek Harness (DSH) inline reviewer route, model `deepseek-v4.1-flash`; separate reviewer session and context. **Substitution (recorded verbatim as directed):** "advisor route unavailable — Claude weekly limit reached (resets 2026-11-30 04:00 Asia/Baghdad); Codex CLI 0.170.0 is unsupported by the installed adapter; OpenCode balance exhausted. First-review duty performed by a fresh inline reviewer session instead, with separate context and no participation in authoring the plan or the spec."
Date: 2026-11-28.
Round/route note: this history already carries a Round 1 (NEEDS-REVISION) whose advisor attribution records the same plan-set bytes under the manual construction `9212f8c2…`. No plan file has changed since (`git status`: the only untracked path is this review artifact), so no amendment was submitted between the two rounds and no verified fix-attempt count increments. This round is therefore the next sequential round; it re-executes the **first-review duty** under the substitution recorded above and does not inherit Round 1's verdict — every finding below was re-derived from source. Round numbering is a routing fact the orchestrator owns; if it records Round 1 as invalid, this round stands as the first review of these bytes.

**Reviewed identity.** Producer construction — `python -m callagent_server.workflow.artifact_hash --plan-set <abs plan_index.json> --project-root <abs worktree> --json` — run by this reviewer from the worktree; it returned `identity` **`5ba56b66c2ea403dff4b30eb3bbe3d1e7aa25852192bfee1148d32cf06338865`** with the nine per-file rows below. This is the value an approval should bind as `approved_hash`. Independent cross-check construction — for each file of the ordered list `plan_index.json`, `CA-step-01-prompt-only-host-seam.md`, `CA-step-02-carrier-and-proposal-transaction.md`, `CA-step-03-node-action-transaction-and-automatic-run.md`, `CA-step-04-seed-aware-render-identity.md`, `CA-step-05-frontend-prompt-only-submission-lifecycle.md`, `CA-step-06-frontend-review-first-region-and-cards.md`, `CA-step-07-test-workflow-graphs.md`, `CA-step-08-docs.md`, append `<file name>\n<lowercase SHA-256 hex of the raw bytes>\n` to one UTF-8 string and SHA-256 the result — recomputed here as **`9212f8c2c05f129978197bce6603c40ad41f67e89502a6dc93e3eb56c1d2343c`**; both values name the same bytes. Per-file hashes (full): `plan_index.json` fe2464a9ce4d96aa816a06c03c9b003a426ca5962df51253063b173f98382773; step 01 940f8e52c00536029f7ebef503c6cbcc6231e36a019d4982e43fab055c598eda; 02 4edafd68714d70885e4ca9e9354a49cf9c9e6d306ca51372913a3609120a3896; 03 8d4794d5d66e83fb467f7d9072fc12f7852554d0dd9e858279eb8e3e87379f40; 04 5706163668d7b943e018cb2eee1f7781119ee19187f494b0c0248637a0445b4f; 05 c1a2bf15aa0e6c7014c4ae4543a732497bf27df2afba56aa46bfeb5e4567a4e4; 06 604e422ee028bd90d68e8b2ff246c3ad0c762a55b095515d0cad64e3cea6628f; 07 45779bd14dff3372f63a6c66c91472b683cb31062b0fc8be69e0f229c2a66bae; 08 561ab79e7ef2c3fa46943028bf78be5b30079c3d637194496713f33a7a1b5e95. Spec bound: `specs/CA-02-specs.md` SHA-256 `88d38a14bea45a91359b533831780cdaa6a929e8463c9014e13bcb543cdd4f2d` (recomputed here, matches the approved value). Code: worktree `216158cc5fe855a64ee53ccbe6956268e5ded6f0`, clean apart from this untracked review artifact; product baseline `6e1c77085bf4879d10abebebcb8a32542f5313a9`; host ComfyUI 0.46.3 at `D:\Comfyui-new-1\ComfyUI`, installed frontend 1.59.6.

### Plan: CA-02-h3-prompt-regeneration

#### Plan assessment

Eight steps in six derived waves cover the approved mechanism: sink and lazy split (01), carrier grammar and compare-and-swap publication (02), the node transaction and Automatic token (03), seed-aware render identity (04), client submission lifecycle (05), region and cards (06), example graphs (07) and docs (08). The structure is sound: waves, dependencies, file contention, `touches` against prose, phase-A ownership and the lifecycle-field set all pass. The plan is still not executable as a contract. Seven blockers remain, each re-verified against source in this round: four spec requirements have no implementing or verifying owner (explicit-truncation rejection, the installed-host composition record, the AC4 encoder/tokenizer checks, the request identity), one spec Test-Migration row is contradicted (Automatic reuse), and the seed design has two defects (a false "re-rendered once" cost that also breaks resume, and a bulk-On rule that cannot give `fixed` clips fresh seeds).

#### Composition oracle check

- **Prompt-only route.**
  - Producer: `submitPromptOnlyAction` (step 05, new). It builds the API copy, adds the sink at the Extender's output index 3 (`extender.py:6247-6255` `RETURN_TYPES` index 3 = `status` STRING) and posts `app.api.queuePrompt(0, {output, workflow}, {partialExecutionTargets})` (`web/extender.js:7496-7521` is the existing approval submission it mirrors).
  - Consumers: host `/prompt` admission, then the scheduler and the Extender's `check_lazy_status`/`extend`.
  - Boundary: host scheduler plus lazy resolution (`execution.py:174-195`, `:528-541`; `comfy_execution/graph.py:135-141` — the last is taken from the plan/probe, not re-opened this round).
  - Permitted fake: the provider transport; the host itself is modelled only in step 01's fixture.
  - Mandatory assertions: the forbidden set does not execute and the positive control does execute.
  - **Not owned as required** (R1-B4): AC1 asks for a *synthetic installed-host graph* and the spec's Live-evidence declaration asks for a versioned synthetic host execution record; step 01 substitutes an in-process fixture that models the host rules and keeps no host cache, and step 03 asserts only the hook's return list.
- **Proposal record.**
  - Producer: `publish_proposal` (step 02, compare-and-swap over the existing atomic ring).
  - Consumers: `read_proposal`, plus the approval readback through `approval_matches` (step 03 scenario 5).
  - Ownership and cardinality are declared (one write per action, none on mismatch). ✅
- **Render cache descriptor.**
  - Producer: `store_segment(...)` (`ref2va_independent.py:1737-1742` records `generation_seed` and the provenance fields).
  - Consumer: `computed_reuse_decision` (`ref2va_independent.py:1044-1076`) on the next run, reached only for non-validated descriptors (`:1446-1449`); validated clips hard-skip earlier (`:1347-1352`).
  - The plan's oracle seeds an identical value on both sides, so it never exercises the real client seed advance between runs (R1-B1).

#### Parallel-safety (BLOCKING check) — PASS

File → steps: `extender.py`→[01,03,04]; `tests/test_prompt_enhancement_flow.py`→[01,04]; `web/extender.js`→[05,06]; `h3_prompt_sink.py`, `__init__.py`, `tests/test_h3_prompt_composition.py`, `prompt_enhancement.py`, `tests/test_prompt_enhancement.py`, `ref2va_independent.py`, `tests/test_prompt_enhancement_render.py`, `tests/test_prompt_regeneration_flow.py`, `tests/prompt-regeneration-lifecycle.test.mjs`, `tests/prompt-enhancement.test.mjs`, both `Workflow/H3 PE test *.json`, `tests/test_h3_test_workflows.py`, `README.md`, `CHANGES.md` → one step each.

Waves recomputed from `depends_on` as topological levels:
- L1 = {01, 02}: disjoint (pack registration + Extender surface vs `prompt_enhancement.py` core) ✅
- L2 = {03} (deps 1, 2) ✅
- L3 = {04 (deps 1, 3), 05 (dep 3)}: disjoint (`extender.py`/`ref2va_independent.py`/two Python test pins vs `web/extender.js` + its new `.mjs`) ✅
- L4 = {06 (deps 1, 5)} ✅
- L5 = {07 (deps 1, 6)} ✅
- L6 = {08 (deps 3, 4, 6, 7)} ✅

Every multi-step file is serialized by an explicit acyclic edge: 01→03 (extender.py, behavior+resource), 03→04 (extender.py, resource), 01→04 (`tests/test_prompt_enhancement_flow.py`, resource), 05→06 (`web/extender.js`, resource). No dangling targets and no cycles. The index prose agrees with the graph. **No collision.**

`touches` ↔ "Files to Create/Modify": exact in both directions for all eight steps. Phase A ownership: `python -m callagent_server.workflow.plan_ownership --plan-ownership <plan_index.json> --phase a --json` → `[]` (run by this reviewer), so every declared group has exactly one touch-backed write owner and the two `tests/test_prompt_enhancement_flow.py` groups resolve to steps 01 and 04 in different waves, as the index states.

#### Spec conformance — verified against source

- Sink and admission facts (step 01) hold: the Extender is `OUTPUT_NODE = False` (`extender.py:6258`); its outputs are `(CACHE_TYPE, INT, INT, STRING, FLOAT, STRING)` with index 3 = `status` (`:6247-6255`); the one-shot carrier is the existing optional `enhancement_approval` STRING (`:6232-6238`); `INPUT_TYPES` ends at that entry (`:6239`), so an appended `bulk_randomize_seeds` is a true trailing position and the carrier keeps its own. ✅
- Lazy-hook semantics (step 01) hold: `mark_missing()` sets `input_data_all[x] = (None,)` (`D:\Comfyui-new-1\ComfyUI\execution.py:176-178`), requested names are filtered to `x not in input_data_all or x in missing_keys` (`:535-537`), so "request only when `None`, never when `_LAZY_UNCONNECTED`" (`extender.py:6260-6284`) is the correct non-action rule and a skipped linked input still arrives as `None` — which keeps `extend()`'s required positional parameters valid (`extender.py:6934-6969`; `sigmas`/`continue_existing_video` are read through `kwargs.get` at `:6977-6984`, `model`/`clip`/`vae` only reach `render_inputs`). ✅
- Step 03's prompt-side refine refusal is needed and placed correctly: the render guard is `extender.py:6986-6990`, it runs before the enhanced dispatch (`:7001-7013`), and the hidden `PROMPT` input is `:6244` read at `:6995`; `_extend_enhanced`'s first statement is the scope gate (`:5811-5819`). ✅
- Client submission seam (step 05): the installed `api.queuePrompt` posts `client_id` and forwards `partialExecutionTargets`, and `app.queuePrompt` drains each widget's `beforeQueued` immediately before `graphToPrompt` (P-spec-16, verified by spec-review Round 2 against `api-JLcAOZTz.js`/`app-CfkZixD5.js`; not re-opened by me). The existing approval submission is `web/extender.js:7496-7541` (carrier written at `:7512`, cleared in `finally` at `:7529`), and the load-time clear is `:7569`. ✅
- Carrier on `enhancement_approval`: the closed four-shape grammar (step 02) matches the spec's Integration Pattern, adds no widget position, and its refusals are typed. ✅
- Widget order and legacy loading: exactly one trailing `bulk_randomize_seeds` BOOLEAN follows `enhancement_approval`; `PINNED_REQUIRED_ORDER`/`PINNED_OPTIONAL_ORDER` stay untouched (`tests/test_prompt_enhancement_flow.py:113`, `:159`; the pin compares at `:1793-1795`). This is the spec's sanctioned append form. ✅
- The inert refresh integer stays a fingerprint component with no increment and no display (step 06 item 2, spec R1-M3). ✅
- Provenance version bump and seed-in-digest (step 04) are real changes with the stated "once" cost **false** (R1-B1).
- Motion-On boundary: step 04 leaves the FL2VA dispatch and the Motion-context path untouched (declared non-change), and step 08 states the supported path and the Motion-on cache limitation. ✅ The bulk toggle's behaviour outside Ref2VA + Motion Off is unowned (R1-N3).

Acceptance-criterion map:

| AC | Owner(s) | Status |
|---|---|---|
| AC1 Manual prompt-only composition | 01 (sink), 03 (transaction, skip set), 05 (submission), 06 (actions) | **gap** — the synthetic installed-host composition and the Live-evidence host execution record have no owner (R1-B4) |
| AC2 Failure/race/approval | 02, 03 | **gap** — explicit provider-truncation rejection is implemented by no step (R1-B3) |
| AC3 Automatic/Off carrier identity | 02, 03, 05, 06 | partly contradicted — empty-carrier Automatic keeps the superseded reuse and the old assertion is preserved, not replaced (R1-B6) |
| AC4 Review fidelity and UI | 06 | **gap** — the encoder-boundary full-prompt oracle and the offline tokenizer tail check have no owner (R1-B7) |
| AC5 Seeds | 04, 06 | **wrong oracle and false cost** (R1-B1, R1-B2) |
| AC6 Test graphs | 07 (+ its artifact verification) | owned ✅ (one minor: the offline fake-output render clause is not among the ordered operations, R2-N2) |
| AC7 Submission lifecycle and cost | 05, 08, 01 | owned except payload correlation (R1-B5) |
| AC8 Non-action resolution | 01 (non-action), 03 (action) | owned ✅ |

Non-Goals respected: no deferred refresh, no automatic overwrite of card text, no test-only provider network call, no render-quality claim.

#### `plan_index.json` schema — PASS

- `plan_id` matches the folder name, `spec_id` is `CA-02`, `iteration` matches, `project_name`/`project_initials`/`github_issue` (`#6`)/`created_at`/`status: draft` are present, and `steps[]` holds eight entries.
- Every step has `number`, `id`, `file`, `description`, `touches`, `depends_on`, `complexity` and `status: pending`.
- No progress counters; `status` values are the static schema states; the `notes` field carries scope, baseline and test-scope evidence rather than progress. `parallel_safety` states the contention map and the derived waves, and matches the graph.

#### `complexity` tier grades

01 frontier, 02 expert, 03 frontier, 04 expert, 05 frontier, 06 expert, 07 standard, 08 low. All inside the enum and defensible: 01, 03 and 05 carry the novel host/lifecycle seams and 07/08 are structural/documentation work. Complexity is copied 1:1 onto `QueueEntry.tier` and drives model-pool routing — no translation layer.

#### Test Lifecycle Declarations

- All seven fields are present in every step, with `none` stated where it applies (step 08 declares all seven with `none`).
- No step declares `Retires`; nothing is skipped, quarantined or excluded, and the index note states the same.
- Step 06's four `Replaces` entries name real tests at accurate lines (`tests/prompt-enhancement.test.mjs:407`, `:586`, `:844`, `:1065` — all verified at those lines), each with detection power, why it existed and a surviving proof. ✅
- Two lifecycle defects remain, folded into R1-B1 and R1-B6: step 04 books the CA-01 seed-independence assertion (`tests/test_prompt_enhancement_render.py:573-589` — it asserts the provenance *parameter list*, under the comment "Neither the seed nor the proposal identity is an input") as a mechanical `Amends`, although the change reverses a semantic contract and therefore needs `Replaces` with retirement evidence; step 03 `Preserves` the superseded Automatic-reuse assertion instead of declaring `Replaces`.

### Issues Found

1. **R1-B1 — The seed-in-digest rule meets the client's queue-time seed advance: resume and peer reuse are lost and the stated "re-render once" cost is false.**
   - **Mechanism, verified in source this round:**
     - Step 04 folds the effective sampler seed into every version-2 provenance digest (step 04 items 2 and 4), and the reuse gate then compares it (`ref2va_independent.py:1044-1076`).
     - The client advances the seed of every non-validated clip at each non-review-only render admission: `jsonWidget.afterQueued` loops `for (const clip of runtime.state.clips) if (!clip.validated) advanceSeedAfterGenerate(clip)` (`web/extender.js:8398-8402`), and the helper rolls on `randomize` (the default, `:2266`), steps on `increment`/`decrement`, and does nothing for `fixed` ("fixed deliberately does nothing", `:2280`).
     - After a completion the client deliberately keeps those already-advanced seeds for the non-validated clips ("Keep the seeds already prepared by afterQueued", `web/extender.js:8925-8934`), so the next submitted seed differs from the seed the checkpoint was rendered with.
     - Rendered descriptors are written `validated=False` (`ref2va_independent.py:1737`), so a previously rendered clip is served by the reuse gate (`:1446-1449`), not by the validated hard-skip (`:1347-1352`); the resume path even forces a widget hash change so the next Queue is not a silent cache hit (`web/extender.js:8980-8984`).
   - **failure_scenario:** an enhanced full-batch render of N clips (seeds S1) completes, or is interrupted after clip k. `afterQueued` has already moved every non-validated clip to S2. The next Approve, Queue or Resume submits S2; every marked, computed, non-validated clip now fails `provenance_matches` and is discarded and re-rendered, so the run costs N renders instead of one, and an interrupted batch cannot resume completed clips — contradicting the shipped "Full Batch: Interrupt, Save & Resume … without losing completed work" promise (`README.md:227-231`). Step 04's Rollback ("re-renders every clip whose checkpoint was written by the previous provenance version", once) and step 08 item 7(b) ("re-rendered once") would publish a false cost, and after one bulk-On render even Off-mode runs lose that reuse because those descriptors now carry the marker. Step 04's scenarios 2-3 seed both sides explicitly, so they pass this regression.
   - **Disposition: fix-needed.** **label:** blocking. **operative_surface:** yes.
   - **Required change:**
     - (a) Name the admission/identity rule that satisfies AC5 ("with the override On … cannot reuse an earlier computed render on a seed mismatch") while keeping CA-01 resume and peer reuse — for example fold the seed only for a render admitted under the bulk override, or have the client not advance a computed, non-validated clip's seed — and state its consequence for the spec's Seeds bullet.
     - (b) Declare `tests/test_prompt_enhancement_render.py:573-589` under `Replaces` with its detection power, why it existed (CA-01's re-seed-on-every-queue design) and the surviving proof; a mechanical `Amends` cannot carry a semantic reversal.
     - (c) Add scenarios that drive two consecutive submissions with the client's real advance between them: resume after interrupt, and peer reuse after a one-clip regeneration plus Approve.
     - (d) State the true cost in step 04's Rollback, step 08 item 7(b) and the CHANGES known limitation.
   - **Routing note:** if the only consistent option narrows the spec's Seeds decision or accepts the resume regression, that is a user decision; the orchestrator must surface it rather than the planner or this reviewer settling it.

2. **R1-B2 — Step 06's bulk-On rule cannot give `fixed`-policy clips fresh seeds, and its oracle would pass that.**
   - **What step 06 says:** item 5 switches On to assign once and then relies on the admission loop — "the existing `advanceSeedAfterGenerate` loop … runs exactly as today for a render submission, so the first run samples the assigned value and each later run gets a new one". `advanceSeedAfterGenerate` does nothing for `seed_mode: "fixed"` (`web/extender.js:2280`) and only steps ±1 for increment/decrement.
   - **Also:** On "assigns a fresh seed" while Off "restores the per-clip seed policies and values the user had"; no storage is named, so restore after a save/reload with the toggle On is undefined (AC5 requires "old graph reload" coverage).
   - **failure_scenario:** bulk On, one non-validated clip on `after: fixed`. Render 1 samples the assigned seed X; `afterQueued` leaves X; render 2 samples X again. AC5 ("consecutive actual renders sample distinct controlled fake seeds for unvalidated clips") fails, while step 06 scenario 8 — which never drives two renders of a fixed-policy clip — stays green.
   - **Disposition: fix-needed.** **label:** blocking. **operative_surface:** yes.
   - **Required change:** state the admission rule under On — for example roll a fresh random value for every non-validated active-timeline clip at each render admission regardless of `seed_mode`, and never on prepare/regenerate/failed/stale, so per-clip policies stay untouched and Off needs no restore store — or name where the prior policies and values persist across save/reload. Add a fixed-policy two-render scenario and a reload-with-On scenario.

3. **R1-B3 — Explicit provider truncation is never rejected: no step implements it, and step 03's scenario 7 depends on it.**
   - **Evidence:** the spec's Render bullet ("reject an explicit provider truncation completion rather than presenting it as full") and AC2 ("explicitly truncated") require it; `_response_content` reads `choices[0].message.content` and never inspects `finish_reason` (`prompt_enhancement.py:1259-1287`, P-spec-05 verified). Step 02 — the sole owner of `prompt_enhancement.py` — declares `prompt_enhancement.py:751-1505` untouched (step 02, closing line of its Implementation Details); step 03 does not touch the file, yet its scenario 7 expects "an explicitly truncated/invalid provider answer" to leave the record byte-identical.
   - **failure_scenario:** a mocked response with `finish_reason: "length"` whose content still parses as a valid entries object is validated and published as full text; step 03's scenario either fails against the plan or is written with a malformed body that already fails parsing — a weak oracle that passes the missing behaviour.
   - **Disposition: fix-needed.** **label:** blocking. **operative_surface:** yes.
   - **Required change:** step 02 owns a `finish_reason` check (an explicit truncation such as `"length"` becomes a typed `ValidationError` before content extraction), with acceptance, negative and absent-field scenarios, plus correction of the "untouched" declaration; step 03 keeps the composed no-publish oracle using a valid-JSON truncated response.

4. **R1-B4 — AC1's installed-host composition and the spec's Live-evidence host execution record have no owner, and step 01's fixture is self-modelled.**
   - **What the spec requires:** AC1 — "on a synthetic installed-host graph … Prepare … executes none of the forbidden set … Positive control in the same run" and "Add a host-composition case in the same shape as the recorded probe … the Extender's `ui` payload still arrives"; Live evidence declaration — "Linked-input target isolation needs a versioned synthetic host execution record with dependency set: host scheduler/API, new target registration, `extender.py`, `prompt_enhancement.py` and their UI action glue."
   - **What step 01 provides instead:** scenario 3 says "An in-process fixture **models the host rules** recorded in `reports/host-probe.md`" with stand-in nodes, so admission, `prompt_no_outputs` rejection, exclusion and `ui` delivery are asserted against the fixture's own model — a tautology except for the two `OUTPUT_NODE` flags. The fixture keeps no host cache, so it cannot distinguish requested-from-cached; the probe needed tag bumps for that (`reports/host-probe.md:5` and Finding 3). The real Extender appears only as `OUTPUT_NODE is False`. Step 03 asserts only the hook's return list. Step 07's artifact verification covers the UI/workflow record, not host execution.
   - **failure_scenario:** a non-lazy Extender input in the reference topology (for example a ref-pack or prompt-library source wired through a node that consumes the VAE/CLIP loader) pulls a forbidden loader into the sink's ancestry during Prepare; alternatively a host-side difference between the probe's stand-ins and the real node's thirteen-name hook leaves a forbidden node executing. Every planned test still passes and the required evidence record does not exist at closeout.
   - **Disposition: fix-needed.** **label:** blocking. **operative_surface:** yes.
   - **Required change:** add an owned Artifact Verification Requirement (step 03, or a new step after 05) for the versioned synthetic host execution record: run the real pack (real Extender, real sink, a client-shaped API copy) on an isolated pinned host in the probe's discipline (CPU, loopback, scratch roots, whitelisted pack, hostile/recording render-loader stand-ins, tag bumps against cache, no provider network); name the provider seam (for example a pre-seeded current record so Prepare is a zero-call pass, plus an in-process transport for the one-request case); assert the forbidden set, the positive control, `ui` delivery and the G′ cache cost; re-scope step 01's fixture claims to the product facts it can actually prove.

5. **R1-B5 — The BE↔FE "request identity" has no producer, so step 05's release condition (a) cannot correlate a payload.**
   - **Evidence:** the spec's BE↔FE row carries "Request identity … updates only matching node request", and the Manual-regenerate bullet says to "use input and proposal identity plus a request identity to guard publication and correlate UI updates". `_enhancement_payload` carries mode, status, identity, entries, categories, message and one status line — no request identity (`extender.py:5518-5546`, merged by `:5549-5565`); step 03 does not add one. The client receives the payload through `nodeType.prototype.onExecuted(message)` (`web/extender.js:8882-8889`), which carries no prompt id. Step 05 item 4(a) nonetheless releases on "a payload whose submission nonce/prompt id matches the record (`applyEnhancementPayload` gains the correlation)".
   - **failure_scenario:** a late payload from an earlier action, or one from before a project/mode switch, arrives through `onExecuted` while a new action is in flight. Nothing in it identifies its request, so the client either publishes the wrong snapshot into the new in-flight record or cannot match its own payload and falls through to condition (d)/(e) and a history read — the spec's stale-completion guard is unimplementable as written.
   - **Disposition: fix-needed.** **label:** blocking. **operative_surface:** yes.
   - **Required change:** step 03 echoes the parsed carrier's nonce (or the Automatic token) as a request identity in the payload and asserts it; step 05 correlates on it — or explicitly subscribes to the api `executed` event, whose frame carries `prompt_id` (`D:\Comfyui-new-1\ComfyUI\execution.py:595`), instead of `onExecuted` — and tests the late/foreign-payload case.

6. **R1-B6 — Step 03 preserves the superseded Automatic-reuse assertion instead of replacing it.**
   - **Evidence:** the spec's Test-Migration row says "Replace | … Automatic reuse assertions where present | Deliberately superseded; replace with … fresh-Run assertions", and Closed Iterations supersedes CA-01's Automatic reuse decision. `test_automatic_renders_in_the_same_execution_and_retries_free` asserts that a second Automatic call makes zero transport calls (`tests/test_prompt_enhancement_flow.py:1350-1368`, assertion at `:1366`). Step 03 item 5 keeps an empty carrier in Automatic as "an ordinary cacheable submission (today's behaviour)" and lists it under `Preserves` (step 03 `Replaces`: none).
   - **failure_scenario:** an Automatic Run reaches the node without a token — a submission that does not drain `beforeQueued`, for example a rebuilt node whose widget wrapper did not install (step 05 test 11 exists precisely because hook installation is not guaranteed) or an API/extension submission. The run silently reuses the previous proposal with no request and no error — exactly the superseded behaviour — and the preserved test certifies it as correct. The plan also never states which spec statement wins on that path: Hard Constraint bullet 3 ("a legacy graph that omits the carrier still loads and behaves exactly as today") or the Test-Migration Replace.
   - **Disposition: fix-needed.** **label:** blocking. **operative_surface:** yes.
   - **Required change:** resolve and declare it — either make an empty-carrier Automatic a named configuration refusal that names the UI requirement (and show legacy graphs still load), or retain today's reuse as a deliberate legacy-compat decision under `Replaces` with detection power, reason (Hard Constraint bullet 3) and surviving proof (the fresh-Run assertions added in `tests/test_prompt_regeneration_flow.py`).

7. **R1-B7 — AC4's encoder-boundary oracle and the offline tokenizer tail check have no owner.**
   - **Evidence:** AC4 — "the mocked encoder boundary receives the same full prompt apart from documented tag remap. The actual stable H3 tokenizer tail check is repeated offline." Step 06 covers only the UI half (scenario 5). Step 03 scenario 5 stops at the renderer spy (`applied_prompts`), not at the conditioning seam; step 04 has no long-prompt scenario even though its harness already records the conditioning prompt (`tests/test_prompt_enhancement_render.py:1351-1354`, read back at `:1566`, `:1649`, `:1694`) and the conditioning call that receives `applied_prompt` is `ref2va_independent.py:1650-1663`. No step or artifact verification owns re-running the offline tokenizer tail check (spec Codebase Audit records that it was done only in authoring).
   - **failure_scenario:** a slice or normalisation between the validated entry and conditioning (a reused display cap, or a tag remap that drops the tail) passes every planned test, and the tail check that would catch it is never re-run.
   - **Disposition: fix-needed.** **label:** blocking. **operative_surface:** yes.
   - **Required change:** step 04 adds an 8,000-character prompt (markup-like characters, Unicode, newlines, sparse tags, tail marker) that reaches the recorded conditioning seam byte-exact apart from the documented remap; one step carries an artifact-verification item for the offline H3 tokenizer tail check with no weights and no network, plus its receipt.

8. **R1-N1 — The direct `api.queuePrompt` path never runs the `afterQueued` consumer that step 05 item 7 assigns to it.**
   - In the installed frontend the `beforeQueued`/`afterQueued` drains run only inside `app.queuePrompt`; step 05's own path calls `app.api.queuePrompt` directly, so the `prepare`/`regenerate` intent written before a direct submission is never consumed for that submission and leaks to the next ordinary Queue (`enhancementIsReviewOnlyPrepare` reads it at `web/extender.js:7349-7353`, and `afterQueued` acts on it at `:8391-8402`). Today's prepare path goes through `app.queuePrompt`, so the leak is new.
   - Specify that the prompt-only path writes no `afterQueued`-consumed intent (and clears it on every exit), and add a no-leak scenario. **label:** non-blocking. **operative_surface:** yes.

9. **R1-N1b / R2-N1 — Step 05 item 3's rationale is inaccurate: `app.queuePrompt` *can* carry a node list.**
   - The statement "the high-level `app.queuePrompt` … cannot carry a target list" is wrong for 1.59.6, which accepts `queueNodeIds`; the direct path is still required (it is what forwards `partial_execution_targets` and `api.clientId`), so the conclusion stands and only the rationale needs correcting. **label:** non-blocking. **operative_surface:** yes.

10. **R1-N2 — An ordinary Review-first Queue without an approval still loads every render-only input, while step 08 records CA-01's soft constraint as superseded outright.**
    - Step 03 item 6 falls through to the full request set for an empty carrier, so a Review-first Queue with no approval never renders yet still resolves the ~23 GB checkpoint; step 08 says the CA-01 statement "Review-first Prepare still resolves the model loader" (`CHANGES.md:81`) "is superseded — a prompt-only pass now requests none of the render-only inputs". Either have the hook also skip for `review_first` without an approval identity, or scope the CHANGES wording to the button action. **label:** non-blocking. **operative_surface:** yes.

11. **R1-N3 — Bulk-seed toggle behaviour outside Ref2VA + Motion Off is unspecified.**
    - `bulk_randomize_seeds` is forwarded to neither the FL2VA dispatch nor the Motion-context path (step 04 items 2-3), so those computed checkpoints keep their own rules, while the spec's "legacy unmarked checkpoints must not silently bypass an explicit bulk-randomize request" is unqualified. This reviewer did not verify those paths' reuse keys. Step 06 should disable or annotate the toggle in those modes, or step 08 should state the bypass explicitly. **label:** non-blocking. **operative_surface:** yes.

12. **R2-N1 — Three plan statements say there are "six" pre-existing `tests/*.test.mjs` suites; the tree has seven.**
    - Step 01 `Preserves` ("all six existing `tests/*.test.mjs` suites"), step 05 AC6 ("The six pre-existing JavaScript suites") and step 05 `Preserves` ("all six pre-existing … suites"). The tracked set is `batch-seeds`, `global-ref-remove-refresh`, `linked-resolution-cache`, `local-ref-future-clip`, `new-project`, `prompt-enhancement`, `prompt-scroll-preservation` (seven). Both Run Commands enumerate all seven plus the new module, so nothing is actually excluded — correct the count to seven in all three places. **label:** non-blocking. **operative_surface:** yes.

13. **R1-N4 — Spec Files Affected promises "brief usage notes" in the two templates, but step 07 adds none.**
    - Usage text lives only in the README (step 08). Add a note node (and allow it in the sanitization/blank-content oracles), or record the deviation. **label:** non-blocking. **operative_surface:** yes.

14. **R1-N5 — Step 07 does not pin the saved shape of `LoadLoraModel` rows.**
    - `LoadLoraModel` is a V3 dynamic-row node; the structural oracle's "row enabled at strength" check (`strength`, `enabled`) depends on the 1.59.6 saved shape, which the step does not pin. Derive it from a pinned-frontend save during the artifact check. **label:** non-blocking. **operative_surface:** no.

15. **R1-N6 — Step 01's Rollback calls the new boolean "hidden", but it is a visible native widget until step 06 hides it (waves 1-3).** **label:** non-blocking. **operative_surface:** no.

16. **R1-N7 — Step 03 has no explicit Automatic failure/no-render scenario.**
    - AC3's "fresh invalid output does not render" and the spec's "on provider failure, stop without sampling" need one scenario with the renderer spy at zero for the Automatic token path, separate from the generic failure scenario 7. **label:** non-blocking. **operative_surface:** no.

17. **R2-N2 — AC6's "render verification here is an offline fake-output proof" clause is not among step 07's ordered operations.**
    - The six ordered operations open and inspect the graphs; no operation performs even the offline fake-output check the AC names, and the validator line reads as a limitation rather than a task. Add the operation or state explicitly that no render check is performed. **label:** non-blocking. **operative_surface:** yes.

### Risks

- **High:** the seed identity design (R1-B1). It touches a shipped feature (resume) and may need a user decision before re-review.
- **Medium:** the real-host composition (R1-B4). The skip set is proven only for synthetic probe nodes, so the strongest isolation evidence is a model of the host rather than the host.
- **Medium:** payload correlation (R1-B5) inside the client lifecycle; the fix is small but the release set is the AC7 backbone.
- **Low:** the remaining items are mechanical (counts, rationale wording, one scenario each, one lifecycle declaration).

### Recommendation

Revise. The fixes are mostly additive: one `finish_reason` check in step 02, one payload field in step 03, one admission rule and one storage statement across steps 04/06, the `Replaces` declaration plus the two-submission scenarios, one owned host-execution record, and one owned AC4 conditioning/tail item. No re-plan of the set and no re-litigation of a user decision is needed for six of the seven blockers.

R1-B1 needs a planner proposal first. If that proposal changes the reach of the spec's Seeds decision, or accepts the resume regression, the orchestrator must put the choice to the user before re-review.

### Set-level verdict

**NEEDS-REVISION.** Seven blockers, each with the failure scenario stated above:
- false stated cost and lost resume/reuse (B1)
- a bulk-On rule that cannot give `fixed` clips fresh seeds (B2)
- unowned explicit-truncation rejection (B3)
- unowned installed-host composition / host execution record (B4)
- missing request identity for payload correlation (B5)
- Test-Migration contradiction: superseded Automatic reuse preserved (B6)
- unowned AC4 encoder-boundary and offline tokenizer checks (B7)

Parallel-safety, schema, ownership, dependency/wave integrity, `complexity` grades and lifecycle-field completeness pass.

### Finding Continuity

| id | material_signature | severity | blocking label | failure scenario | status | verified fix-attempt count |
|---|---|---|---|---|---|---|
| R1-B1 | Seed in render digest × client queue-time seed advance: resume and peer reuse lost; "re-render once" cost false; CA-01 seed-independence pin reversed under a mechanical `Amends` | major | blocking | Interrupted or re-approved enhanced batch re-renders every non-validated marked clip (N renders, resume broken); docs publish a false cost | open — re-verified against `web/extender.js:8398-8402`, `:8925-8934`, `ref2va_independent.py:1446-1449`, `:1737` | 0 |
| R1-B2 | Bulk-On relies on today's per-policy advance; `fixed` clips get no fresh seed; restore storage undefined across reload | major | blocking | A `fixed`-policy clip samples the same seed on consecutive bulk-On renders; AC5 fails while step 06 scenario 8 passes | open | 0 |
| R1-B3 | Explicit provider truncation (`finish_reason`) rejection has no implementing step | major | blocking | A truncated-but-parseable response is published as full; step 03 scenario 7 fails or uses a weak oracle | open | 0 |
| R1-B4 | Installed-host composition / Live-evidence host execution record unowned; step 01 fixture self-models the host and has no cache | major | blocking | A forbidden loader executes during Prepare in the real topology while all tests pass; the required evidence record is absent at closeout | open | 0 |
| R1-B5 | No request identity in the backend payload; `onExecuted` carries no prompt id; release (a) cannot correlate | major | blocking | A late/foreign payload is published into the new in-flight record, or a legitimate one cannot be matched | open | 0 |
| R1-B6 | Superseded Automatic-reuse assertion preserved via empty-carrier reuse instead of replaced | major | blocking | A token-less Automatic Run silently reuses the old proposal, certified by the preserved test | open | 0 |
| R1-B7 | AC4 encoder-boundary full-prompt oracle and offline tokenizer tail check unowned | major | blocking | Slicing or a tail-dropping remap between the validated entry and conditioning passes every planned test | open | 0 |
| R1-N1 | Prompt-only intent assigned to `afterQueued`, which the direct `api.queuePrompt` path never runs | minor | non-blocking | A stale `prepare` intent leaks to the next ordinary Queue and misclassifies it | open | 0 |
| R1-N1b / R2-N1 | `app.queuePrompt` "cannot carry a target list" rationale is inaccurate | minor | non-blocking | — (conclusion unaffected; the direct path is still required) | open | 0 |
| R1-N2 | Ordinary Review-first Queue still resolves render-only inputs; CHANGES supersession overstated | minor | non-blocking | — | open | 0 |
| R1-N3 | Bulk toggle behaviour in FL2VA / Motion-on unspecified | minor | non-blocking | — | open | 0 |
| R1-N4 | Template "brief usage notes" (Files Affected) have no owner | minor | non-blocking | — | open | 0 |
| R1-N5 | `LoadLoraModel` V3 row serialization not pinned for the structural oracle | minor | non-blocking | — | open | 0 |
| R1-N6 | Step 01 Rollback calls the new widget hidden before step 06 hides it | minor | non-blocking | — | open | 0 |
| R1-N7 | No explicit Automatic provider-failure/no-render scenario in step 03 | minor | non-blocking | — | open | 0 |
| R2-N1 | "Six" pre-existing `tests/*.test.mjs` suites in three statements; the tracked set is seven | minor | non-blocking | — (both Run Commands still enumerate every file) | open | 0 |
| R2-N2 | AC6's offline fake-output render clause is not among step 07's ordered operations | minor | non-blocking | — | open | 0 |

No verified fix-attempt increment: no amendment was submitted between the rounds (identical plan-set identity), so every row stays at 0.

### Certification scope

- `certification_scope`:
  - Plan-structure validity: index fields and enums, `touches`↔prose in both directions, acyclic `depends_on`, derived waves, no same-wave file collision, phase-A ownership `[]` (run by this reviewer).
  - Lifecycle-field presence for all eight steps, the absence of `Retires`/`Quarantine`, and the four step 06 `Replaces` entries verified against the real test items at `tests/prompt-enhancement.test.mjs:407`, `:586`, `:844`, `:1065`.
  - Source-verified premises and citations, at worktree `216158c` (product baseline `6e1c770`) and host 0.46.3 / frontend 1.59.6:
    - lazy input delivery and request filtering — host `execution.py:176-178`, `:535-537`; `extended` sentinel rule at `extender.py:6260-6284`
    - Extender surface — `extender.py:6232-6238`, `6244`, `6247-6255`, `6258`, `6934-6995`, `5778-5819`
    - payload and approval path — `extender.py:5518-5546`, `:5549-5565`, `:5618-5705`
    - response parsing — `prompt_enhancement.py:1259-1287`
    - seed advance and completion restore — `web/extender.js:2265-2281`, `:8381-8424`, `:8925-8934`, `:8980-8984`
    - approval submission and payload delivery — `web/extender.js:7496-7541`, `:7569`, `:8882-8889`; prepare predicate `:7349-7353`
    - render reuse and recording — `ref2va_independent.py:1044`, `:1347-1352`, `:1364`, `:1446-1505`, `:1737-1742`, `:1650-1663`
    - host `executed` frame and prompt id — `execution.py:587-595`
    - test-surface pins — `tests/test_prompt_enhancement_flow.py:113`, `:159`, `:1612`, `:1691`, `:1761`, `:1793-1795`, `:1350-1368`; `tests/test_prompt_enhancement_render.py:573-589`, `:591-594`, `:1351-1354`
    - plan-file pointers spot-checked to real lines; repository facts `pyproject.toml:4` (`version = "3.1.2"`), `extender.py:124` (`BUILD`), `pytest.ini` (no `markers`, no `doc_contract` marker in the tree).
  - The AC map above and the coverage judgment that AC1/AC2/AC4/AC5/AC7 have the gaps named in the findings.
- `explicit_non_claims`:
  - No code, test, host, provider, GPU or ComfyUI server was run; no user media, workflow, key or credential was read. Probe evidence is taken from the recorded receipts, not reproduced.
  - Not verified this round: the FL2VA and Motion-Context reuse keys (R1-N3); the 1.59.6 saved shape of `LoadLoraModel` rows (R1-N5); the installed frontend bundles were not re-opened (P-spec-16 is taken from spec-review Round 2, which verified them); `comfy_execution/graph.py`'s `NodeInputError` range was not re-opened (plan/probe citation); line-level citations inside steps 05/06 beyond the ranges named above.
  - This verdict certifies no implemented artifact, no effective state and no runtime behaviour of the planned design.
- `scope_disposition`:
  - Plan scope matches the approved spec's In-Scope list and respects Out-of-Scope (Motion On/FL2VA/clip-by-clip enhancement, join smoothing, multiple providers, saved-project cleanup, new weights, user-server restart/in-place workflow replacement).
  - R1-B1's resolution may need a scoped user decision on the Seeds bullet (the seed-in-identity decision versus the shipped resume promise); no other finding reopens a spec decision.
- `independence_basis`: as stated in the header; this is a fresh inline reviewer's review of the plan phase, spawned by `lead` with separate context and no authoring participation.
- model/route/substitution: DeepSeek Harness inline reviewer route, model `deepseek-v4.1-flash`; substitution recorded verbatim in the header (advisor route unavailable; Codex adapter unsupported; OpenCode balance exhausted).
- Independence scenarios:
  - Missing evidence resumes this same reviewer session (`h3-02-plan-reviewer`).
  - User-delegated decisions (the spec's Key Decisions) are not re-decided here. R1-B1 is raised as an evidence-backed premise/cost finding, and its decision component routes to the user.

Critical-path check: yes — the plan remains the shortest path to the product outcome, but seven blockers keep it from being executable as a contract. The cheapest alternative is a single targeted amendment: one `finish_reason` check, one payload field, one bulk-admission rule plus a storage statement, the `Replaces` declarations and the two-submission scenarios, the corrected cost claims, one owned host-execution record, and one owned AC4 conditioning/tail-check item. A planner proposal plus a scoped user decision is needed only for R1-B1. There is no need to re-plan the set.

### Amendment change/no-change — after Round 2

Author: plan amender `h3-02-plan-amender` (persistent document-amender session for the CA-02 plan phase). Edited artifact: the complete plan set `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/plans/CA-02-h3-prompt-regeneration/` (this section is the only amender-authored record; reviewer history above is untouched). The approved spec `specs/CA-02-specs.md` (sha256 `88d38a14…4f2d`) was read as authority and not edited; no user decision was reopened.

**Amended identity.** `python -m callagent_server.workflow.artifact_hash --plan-set <abs plan_index.json> --project-root <abs worktree> --json` (run after the last edit) returns identity **`e16dedd74f9582ae69419f7a5a3fc06e46a4ef56c68cd92e4ca2e90a0000220a`** (schema_version 2, ten members: `plan_index.json` + nine step files). Per-file hashes: plan_index.json `0befc6aabdd4da0d9c9a884f4b2c17c3369445f01be2001bdf12735dbfc994cb`; step 01 `149682e6decb3bee70da936a0b9821981a1c1d6580806df32c0565eaa4aa8497`; 02 `7d2d484e5e80ca25427dc327f73288c64b4fa8582ff238f2b3e18abfd164de78`; 03 `84977bc39fed7e77e318fd12edb10fe36a08be415be488e2bd750d79b2304fce`; 04 `b36ebbb2c5f10985d36a37cd7e3dbb0772b7a17f90e89d6b2db8121acef6aab0`; 05 `0e5b707ed4df4891cdcc4de04f229830acdeae059356555ed77a6166b98b5a7a`; 06 `75582726d2e6e4b759022489506b2372b453e3cfdd4816f2067af0c06263fec6`; 07 `d972635e7d2e5c1e21596a05fa132dd073a291d3b29b0b034dd884c9ccfed3c0`; 08 `61564665295b89c53d3ec6ac3c64e522bac4e6ad7ce305e335435c225f5dc968`; 09 `262d885dab445cba8e407a6d51b60fc2a04f18c87bcd04366cc414e8c4ceca3b`. The new step 09 file is `CA-step-09-installed-host-composition-and-live-evidence.md`; `plan_index.json` gained it as step 9 (wave 6), moved step 08 to wave 7 (it now also depends on 9), and sets `status: ready_for_review`.

**Structural re-checks after the edit.** `python -m callagent_server.workflow.plan_ownership --plan-ownership <plan_index.json> --phase a --json` → `[]` (every declared group still has exactly one touch-backed write owner; the flow module now carries three groups in three waves). Waves re-derived from `depends_on`: W1 {01,02}, W2 {03}, W3 {04,05}, W4 {06}, W5 {07}, W6 {09}, W7 {08} — identical to the index `parallel_safety` prose, no same-wave file collision, nine steps (≤15). `touches` ↔ each step's "Files to Create/Modify" table agree exactly in both directions for all nine steps.

| id | decision | change and affected path(s) / reason |
|---|---|---|
| R1-B1 | changed | Both halves specified. (1) **Advance only what rendered**: step 06 item 5 replaces the blanket queue-time loop (`web/extender.js:8398-8402`) with a submission-kind admission (generation advances per policy / bulk-On rolls; approval, resume and prompt-only advance nothing, remembering each pre-submission seed) plus a completion confirmation from the payload's own `generated`/`cached_clip_ids`/`validated_clip_ids` sets that keeps the advance only for sampled clips and restores every reused, validated, unsampled or no-render clip — so peer reuse and resume survive, a full batch's distinct-seed behaviour is kept, and nothing is burned on prepare/stale/failure/interrupt. (2) **Record the seed actually used**: step 04 item 2 uses one `applied_seed` for `_sample_h3`, the refine pass, `store_segment(..., generation_seed=…)` and the digest; item 3 folds it into version-2 provenance and item 4 makes the reuse predicate compare the seed this execution would apply. (3) Step 04's `Replaces` row declares the CA-01 seed-independence assertion (`tests/test_prompt_enhancement_render.py:573-588`) with detection power, why it existed and the surviving proof, plus new two-consecutive-submission oracles (peer reuse after a one-clip regeneration; resume after interrupt). (4) The false "re-render once" cost is corrected in step 04 item 8, step 04 Rollback, step 08 item 7(b) and AC1 of step 04: the only "once" is the version-1 checkpoint distrust; a deliberate new generation's re-render is the seed policy, not an upgrade cost. |
| R1-B2 | changed | Step 06 item 5 states the admission rule: while the toggle is On **every** non-validated clip of the active timeline receives a fresh rolled seed for each admitted render regardless of its per-clip policy (temporary override; policies untouched), new clips get one on creation, validated clips and the inactive timeline are never touched, and Off leaves the most recent displayed seed with the per-clip policies intact. Storage is defined and survives reload: the toggle *is* the native `bulk_randomize_seeds` widget value serialized by `widgets_values` (step 01 item 2), not a JS transient; no restore store is needed because policies are never modified. Scenarios added: a `fixed`, non-validated clip samples different seeds on two consecutive bulk-On renders, a bulk-Off run keeps its `fixed` seed, and a reload with On re-reads On from the widget. |
| R1-B3 | changed | Step 02 gains item 5: `_response_content` inspects `finish_reason` against `TRUNCATING_FINISH_REASONS = ("length", "content_filter", "refusal")` and any explicit refusal field **before** content extraction, raising a bounded `ValidationError("response", …)`; absent/`stop` completions are unaffected. The old "`prompt_enhancement.py:751-1505` untouched" declaration is corrected (only `_response_content` inside that range changes). Step 02 scenario 6 uses a truncated **but fully parseable** entries body (plus the refusal field and the normal/absent cases) and AC5 states it; step 03 scenario 7 keeps the composed no-publish oracle with a valid-JSON truncated response. |
| R1-B4 | changed | New **step 09** (`CA-step-09-installed-host-composition-and-live-evidence.md`, wave 6) owns the versioned installed-host composition record: real Extender + real pack sink as the sole partial target on the pinned host (in-process drive preferred, otherwise the probe's isolated scratch-port form: CPU, loopback, scratch roots, pack-only whitelist), hostile recording render stand-ins, bumped tags, a pre-seeded current proposal for the zero-call Prepare and an in-process transport for the one-request leg, asserting sink-only admission, `prompt_no_outputs` rejection, unrelated/downstream exclusion, unexecuted render-only stand-ins, ref-video/ref-pack positive controls, non-output `ui` delivery, the identical-resubmission cache hit and the G′ cost in both cache modes — with the spec's dependency set named, plus the isolated headless frontend record for both graphs. Step 01's fixture claim is re-scoped to pack-side facts only (scenario 3 and AC2 now name step 09 as the owner of the host composition). |
| R1-B5 | changed | Step 03 publishes the submission's request identity: `_enhancement_payload(..., request_id=…)` adds `enhancement_request_id` (carrier nonce for prepare/regenerate, token for auto, empty for approval/ordinary), mirrored through `_enhancement_ui_state`/`_enhancement_render_result`, asserted per carrier kind. Step 05 item 4 turns payload delivery into a correlated delivery: an `api.addEventListener("executed", …)` listener supplies `detail.prompt_id` (host `execution.py:587-595`) plus the payload, acceptance requires the record's prompt id and the payload's request identity, a non-matching payload is ignored and releases nothing, and `onExecuted` keeps non-enhancement state sync only. Step 05 scenario 7 and AC2 assert the late/foreign cases. |
| R1-B6 | changed | Step 03 item 6 replaces "empty carrier = ordinary cacheable submission" with a **named configuration refusal** for a token-less Automatic submission (bounded message naming the UI requirement, before any record/credential/provider/render), stated as a plan-level clarification reconciling the Test-Migration `Replace` row, the Automatic bullet's admitted-run identity and Hard Constraint bullet 3 (a legacy graph still loads; only a submission the client never produced is refused). The superseded `tests/test_prompt_enhancement_flow.py::test_automatic_renders_in_the_same_execution_and_retries_free` (`:1350-1368`) is now declared under `Replaces` with detection power, why it existed and surviving proof, and rewritten as the fresh-Run oracle; step 03 scenarios 8/9/10 and AC3 carry the contracts, with a new `ca01-flow-automatic-run-pin` ownership group and the flow file added to step 03 `touches`. |
| R1-B7 | changed | Step 04 scenario 10 adds the encoder-boundary full-prompt oracle: an 8,000-character markup/Unicode/newline/sparse-tag prompt with a tail marker reaches the recorded conditioning seam (`tests/test_prompt_enhancement_render.py:1351-1362`) byte-identically and `_remap_numbered_tags` (`extender.py:2502-2529`) differs only at the documented spans (AC6). The offline H3 tokenizer tail check is owned by step 09 §C: same 8,000-character prompt through the host tokenizer with no weights and no network, stability plus tail presence, recorded in `reports/live-evidence/tokenizer-tail-check.md`/`.json`, with a declared-limitation stop if the tokenizer cannot run without weights. |
| R1-N1 | changed | Step 05 item 7 moves the prompt-only intent off the queue hooks: `submitPromptOnlyAction` takes `kind`/`scope` as arguments, writes only the API copy, sets no `runtime.enhancement.submission`, and the intent stays a classification input for the `app.queuePrompt` paths only (`""\|"approve"\|"auto"`), cleared on every exit. Scenario 12 asserts no leak into the next ordinary Queue after an action, a rejection and a release. |
| R1-N1b / R2-N1 | changed | Step 05 item 3 carries a "corrected rationale" paragraph: `app.queuePrompt` *can* carry a node selection (`queueNodeIds`); the direct `api.queuePrompt` path is still required because it is what forwards `partial_execution_targets` and `client_id: api.clientId` and because it bypasses the `beforeQueued`/`afterQueued` drains, which is why its carrier is written into the API copy. The conclusion (direct path) is unchanged. |
| R1-N2 | changed | Step 03 item 7 now states that an ordinary Review-first Queue without an approval still resolves every render-only input (empty carrier = today's ordinary cacheable submission), with scenario 15 pinning it. Step 08's CHANGES instruction narrows the CA-01 supersession to the prompt-only **action** path and says the old statement is not "superseded outright"; README item 7(d) keeps the Motion-On limitation explicit. |
| R1-N3 | changed | Step 06 item 5's last bullet specifies the out-of-path behaviour: the toggle is disabled with a guidance line when the resolved generation mode is FL2VA or Motion On, its stored value is preserved, and the docs state that outside the supported path it has no effect on computed-reuse keys (step 08 README item 5 / item 7(d), CHANGES known limitations). Scenario 7/11 and step 06 AC7 assert the disabled state. |
| R1-N4 | changed | Step 07 adds exactly one authored `Note` node per graph with fixed, bounded, content-free usage text (the spec's "brief usage notes"); the structural oracle asserts exactly one `Note`, its bounded body and that it is the only non-empty text, and the sanitization scan still rejects private content. Step 08 README item 8 describes it; step 07 AC3 and the node inventory are updated. |
| R1-N5 | changed | Step 07 pins the `LoadLoraModel` V3 row serialization: the artifact check's first operation produces one pinned-frontend (1.59.6) save and records the exact `inputs.loras` shape, the authored files use it, and `tests/test_h3_test_workflows.py` asserts the keys (`lora_name`, `strength`, `enabled`), the first row enabled at the working strength and the recorded shape — with a stop condition if the recorded shape disagrees with the files. Scenario 3 and AC2 carry it. |
| R1-N6 | changed | Step 01 Rollback no longer calls the new boolean "hidden": it is a **visible native widget row** from step 01 until step 06 hides and replaces it in wave 4. |
| R1-N7 | changed | Step 03 scenario 11 adds the explicit Automatic token-path failure scenario: a fresh token whose provider call fails, and one whose fresh output fails validation, each produce the error payload with zero sampler/renderer calls, no applied-prompt handoff and the previous record intact, separate from the generic failure scenario 7; AC3/AC8 statements and the lifecycle `Adds` list carry it. |
| R2-N1 | changed | The "six" undercount is corrected to seven (plus the new module) in step 01 `Preserves`, step 05 scenario 13, step 05 AC8 and step 05 `Preserves`, and the plan-index `notes`; both Run Commands already enumerated all eight files and are unchanged in substance. |
| R2-N2 | changed | Step 07's Artifact Verification Requirements gain ordered operation (8), the **offline fake-output render proof** through the graphs' resolved wiring with fake sampled output (no GPU, no weights, no provider), plus the matching AC5 and a receipt line; the validator line no longer reads as a bare limitation, and a live GPU A/B remains explicitly out of scope. |

**Scope confirmation.** Only the plan set above (the nine plan files) and this appended section were written. No product code, test module, workflow asset, spec, report, evidence file or workflow asset was edited; no reviewer-owned byte above this heading was modified, and no product/provider/ComfyUI-server/GPU run was performed. The one temporary check script written during the amendment lives outside the repository tree under the harness scratch area and is not part of the delivered artifact (`git status` shows only the plan-set files and this review file).
