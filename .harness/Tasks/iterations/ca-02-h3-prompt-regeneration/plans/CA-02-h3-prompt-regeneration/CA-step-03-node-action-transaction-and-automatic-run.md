# Step 03 — Node action transaction, Automatic admitted run and the prompt-only skip set

## Step metadata

- Plan step: 3 (id `CA02-03`)
- Wave: 2
- Complexity: `frontier`
- Touches: `extender.py`, `tests/test_prompt_regeneration_flow.py`, `tests/test_prompt_enhancement_flow.py`
- Depends on: 1, 2
- Dependency reason: behavior — needs the lazy split and node surface (step 1) and the carrier grammar, scope routing, compare-and-swap publication and the response rule (step 2); resource — `extender.py` is shared with step 1, and `tests/test_prompt_enhancement_flow.py` with steps 1 and 4, so neither file may be edited in the same wave.

## Objective

Make one submission produce exactly one of three outcomes at the node: a prompt-only Manual action (prepare, regenerate one clip, regenerate all) that requests text and renders nothing; an approved Manual render that requests nothing; or a deliberate Automatic run that requests one fresh full proposal and renders exactly that. An action submission must also leave every render-only dependency unexecuted, a refine-plus-continue configuration must be refused prompt-side before any credential is read, and the returned payload must identify the request it belongs to so the client can correlate it.

## Implementation Details

### File: extender.py (modify)

1. **Carry the submitted graph and the refine flag into the enabled branch.** The `_extend_enhanced` call site (`extender.py:7003-7056`) passes two additional keywords: `prompt=prompt` (the hidden `PROMPT` input declared at `extender.py:6244`, already read for the Final Decode profile at `:6995` and shaped as a node-id → `{class_type, inputs}` mapping, read pattern at `extender.py:3240-3275`) and `refine_enabled=refine_enabled` (already normalised at `extender.py:6973`). `_extend_enhanced` (`extender.py:5778-5804`) gains the matching parameters. The render guard at `extender.py:6986-6990` stays exactly as it is.

2. **Prompt-side refine + continue refusal.** Immediately after the unsupported-combination gate (`extender.py:5811-5819`) and before any scene/ref-pack work, `_extend_enhanced` evaluates the same refusal the render side raises: the submitted node's `inputs["continue_existing_video"]` is a link when `prompt[str(owner)]["inputs"]` carries a `[from_node_id, socket]` pair for that input. With `refine_enabled` true and that link present, raise `pe.ConfigurationError("configuration", <the same wording as extender.py:6986-6990>)`. Rationale: once `continue_existing_video` is lazy (step 1), a prompt-only pass never reaches the render-side guard, so Prepare must refuse the configuration Approve will reject — otherwise a paid call is spent on a run that cannot render. The state-derived continuation (`_continue_video_from_state`) is still covered by the unchanged render guard.

3. **Carrier resolution before any credential read, and the request identity it carries.** `approval` is parsed once with `pe.parse_carrier` (step 2) at the top of the enabled branch, after the scope gate. A `ConfigurationError("carrier", …)` propagates unchanged: no scope error, credential read, record read, scene build, request build or sampling may precede it (this preserves the property the current gate documents, `extender.py:5805-5810`). The parsed shape replaces the current raw-string `approval` handling in `_resolve_enhancement_execution` (`extender.py:5618-5775`, approval branch `:5666-5678`) without changing what an approval means.
   - The resolved carrier's request identity is **`nonce` for `prepare`/`regenerate`, `token` for `auto`, empty for `approval`/`empty`**. It is passed down to every payload this execution returns (§4 below).
   - `_resolve_enhancement_execution` gains a `request_id=""` keyword and forwards it to every `_enhancement_payload(...)` call it makes; `_extend_enhanced` passes the value resolved here.

4. **The payload carries the request identity (R1-B5).** `_enhancement_payload` (`extender.py:5518-5546`) gains a keyword `request_id=""` and publishes one new member `enhancement_request_id` (the bounded nonce/token string, `""` for an approval or an ordinary submission). `_enhancement_ui_state` (`:5549-5565`) mirrors it into the merged `h3_extender_state`, and `_enhancement_render_result` (`:5581-5599`) keeps it across the render merge; `_enhancement_render_decision` (`:5602-5615`) passes it into its payload. It is not a secret (it is the client's own one-shot value, already bounded by the carrier grammar) and it never carries the raw carrier text.
   - Served spec clause: BE↔FE "Proposal/status … Request identity … updates only matching node request" and the Manual-regenerate bullet "use input and proposal identity plus a request identity to guard publication and correlate UI updates". The transport half (the `executed` frame's `prompt_id`) is consumed by step 05.

5. **Prompt-only Manual actions (`prepare`, `regenerate`).** A new decision branch inside the enabled path, before `_resolve_enhancement_execution`'s render path:
   - compute the existing inputs it needs (`components`, `base`, `eligible`, `record`, `verdict` — `extender.py:5648-5664`) and the scope plan with `pe.action_plan(record, base_fingerprint=base, eligible=eligible, action=carrier)`;
   - when `requested_ids` is non-empty, call the existing `request_entries` (`extender.py:5707-5715`, which builds the scene lazily and validates entries) once, with exactly the planned ids — one clip for a one-clip regenerate, the whole eligible set for regenerate-all or a full prepare;
   - build the published proposal by the plan's `write` kind: `pe.build_proposal` (`full`), `pe.merge_coverage` (`merge`), `pe.replace_entry` (`replace`); publish with `pe.publish_proposal(..., expected_identity=plan["expected_identity"])`; on `False` re-resolve once from the freshly read record, and a second mismatch surfaces the bounded `EnhancementError("write", …)`;
   - return the existing silent blocked result (`_blocked_result`, `extender.py:5568-5578`) carrying the `ready` payload (`_enhancement_payload`, with the request identity), merged by `_enhancement_ui_state` at `:5549-5565` — the Extender stays `OUTPUT_NODE = False`, the blocker occupies every output position and the downstream Final Decode cannot run;
   - **never** call `renderer` on this branch, so no sampler, decode, export or segment write is reachable from an action submission;
   - a plan with no requested ids (a current complete proposal for `prepare`) makes zero provider calls and leaves the stored record byte-identical.

6. **Automatic admitted run (`auto`).** Module-level, process-lifetime admission bookkeeping: `_auto_admitted(owner)` returns a bounded ordered mapping (`token -> remembered proposal identity`) per owner (bounded to a small fixed number of tokens per owner and a small fixed number of owners; oldest entries are evicted). Behaviour for `{"kind": "auto", "token": t}`:
   - **First delivery of `t`:** admit it, then request one fresh full proposal over every eligible id, publish with compare-and-swap (expected identity = the record identity read at admission), and return the render decision built from the **freshly published** proposal (`_enhancement_render_decision`, `extender.py:5602-5615`, with `applied_prompts(proposal, …)`), so the sampler consumes exactly what was just published. The request identity in the payload is `t`.
   - **Repeat delivery of `t`:** zero provider calls. Answer from the proposal remembered at admission if it is still current and complete; otherwise release the token and return the stale/error payload with the previous proposal kept — never a second request.
   - A distinct token on otherwise identical inputs is a distinct admitted run and requests again. That per-submission difference is the fact that defeats the host's silent cache hit (P-spec-14); the carrier value itself is what changes, not the seed. The corresponding **cache cost is not claimed away**: the probe's G′ re-probe (`reports/host-probe-cache-default.json`, `reports/host-probe-cache-classic.json`, `reports/host-probe.md:27`) shows that after a partial pass the Extender's own entry and its downstream re-execute on the next identical normal Queue under both cache modes. That is a host fact, not a product assertion — this step's tests assert the mechanism (distinct carrier per run, no duplicate request) and step 08 documents the cost as fact.
   - **A token-less Automatic submission never reuses (R1-B6).** With `enhancement_mode == automatic` and an empty carrier, raise `pe.ConfigurationError("carrier", "Automatic runs must be started from the Extender's Run button: this submission carried no Automatic token.")` — bounded wording, naming the UI requirement — **before** any record read, credential read, provider call or renderer call, so zero requests and zero renders happen and the stored proposal is left untouched. An ordinary legacy Manual graph still loads at load time (nothing is validated at load) and every Off / Review-first path behaves exactly as today; only a submission the client never produced is refused instead of silently answered from the stored proposal.
     - Plan-level clarification served: spec Test-Migration `Replace | … Automatic reuse assertions … | Deliberately superseded; replace with … fresh-Run assertions`, the Automatic bullet ("one fresh request for all eligible clips per distinct deliberate Run … The token is the admitted-run identity"), and Hard Constraint bullet 3 ("a legacy graph that omits the carrier still loads and behaves exactly as today"). The two are reconciled here: the graph still *loads*, and a carrier-less Automatic submission is a readable refusal rather than the superseded silent reuse — a token-less submission has no admitted-run identity, so honouring it with a request would make a duplicate delivery double-charge, which the same Automatic bullet forbids.
   - A reconnect produces no server-side request at all: the client never re-submits a token run, and a repeat delivery is answered as above.

7. **Action-mode skip set in `check_lazy_status`.** Extend the hook delivered by step 1: parse the carrier with the same `pe.parse_carrier`, and when it is `prepare` or `regenerate` return an empty request list — none of the eleven render-only inputs and neither model input may be resolved. For `auto`, `approval`, `empty` or an **unparseable** value, fall through to the step-1 non-action behaviour (request what today's resolution needs); the hook must never raise, because a hook exception surfaces as an execution error instead of the readable refusal `extend()` will produce.
   - **The skip set is exactly those thirteen names.** Every non-lazy input still resolves on an action pass — the mode/brief/system-prompt/model/approval widgets, `clips_json`, `refs_json`, `ref_audio`/`ref_audio_1..3` and, as positive controls, `ref_pack` and `ref_video_1..3`, because they are never lazy. That is what keeps slot facts, the fingerprint component and the ref-store PNGs produced on a prompt-only pass (`reports/input-classification.md:22-25`, `:41`), and what AC1's positive control asserts.
   - A malformed non-empty carrier therefore falls through to the non-action request set and is then refused by the named configuration error in `extend()`, so no run is silently treated as an action.
   - **An ordinary Review-first Queue without an approval still resolves every render-only input (R1-N2).** An empty carrier is today's ordinary cacheable submission: it falls through to the non-action set, so a Queue in Review first with no approval and no action button still loads the checkpoint/encoder side even though it will not render (the pass returns the blocked `ready`/`stale` result). This is stated, not changed; step 08 narrows the CA-01 supersession wording to the action-button path instead of claiming a prompt-only pass in general.

8. **No second provider path.** The only provider call site remains `prompt_enhancement.request_proposal` reached through `request_entries`; `transport`/`env` injection points are unchanged, and no new endpoint, module or transport is added.

### File: tests/test_prompt_regeneration_flow.py (create)

New module for the regeneration transaction, deliberately separate from `tests/test_prompt_enhancement_flow.py` (which steps 1, 3 and 4 each own one group in) so each behaviour gets a dedicated file. Copy — not extract — the module-loading pattern: `tests/test_prompt_enhancement_flow.py` `build_namespace()` (`:293-375`), `RecordingTransport` (`:522-551`), `RenderSpy` (`:625-655`), `make_clip`/`refs_json`/`local_refs` helpers and the `tmp_path` cache-root pattern.

### File: tests/test_prompt_enhancement_flow.py (modify — one replaced item)

The superseded Automatic-reuse assertion is rewritten in place as the fresh-Run oracle (see `Replaces`): `test_automatic_renders_in_the_same_execution_and_retries_free` (`tests/test_prompt_enhancement_flow.py:1350-1368`) currently certifies that a second Automatic call makes zero transport calls. It becomes the successor the spec's Test-Migration row requires: a token-less Automatic submission is refused with zero transport calls and zero renderer calls, a run carrying token `t` requests exactly once and renders only the proposal that run published, and a duplicate delivery of the same token makes zero further requests while returning the remembered text. Nothing else in this module changes in this step.

## Files to Create/Modify

| File | Action |
|---|---|
| `extender.py` | modify |
| `tests/test_prompt_regeneration_flow.py` | create |
| `tests/test_prompt_enhancement_flow.py` | modify (one replaced item) |

## Unit Test Requirements

Test type: `unit`; speed `fast`; determinism `deterministic`; no markers. The node is loaded from source through the AST/namespace pattern, the provider is a recording transport, the renderer is a spy, the host is never started, and no GPU, weights or media are involved.

### Test Scenarios

1. **Carrier refusal is free.** A malformed carrier (unknown `kind`, blank nonce) with an otherwise valid enabled configuration raises the named configuration error, the transport spy records zero calls, and an environment mapping that raises on access is never touched.
2. **First-use Prepare.** Review first, no stored record, two non-validated clips → exactly one request covering both eligible ids, one published record, a blocked `ready` payload with both entries **and `enhancement_request_id` equal to the submitted nonce**, and renderer spy zero calls.
3. **Prepare over a current record.** A current complete record → zero provider calls, `ready` payload with the stored text, the record bytes unchanged, and the scene factory not called, so no reference bytes are read.
4. **Regenerate all.** One request for every eligible id; all entries are published together; the new identity differs; the payload's request identity is the regenerate nonce; the renderer does not run.
5. **Regenerate one clip (AC1).** One request containing exactly that clip id; the other entries and their displayed bytes are unchanged; the new identity differs and the old identity no longer matches `approval_matches`; approving the new identity renders exactly the replaced text (renderer spy receives it) with zero extra provider calls.
6. **One-clip regeneration refuses an unusable base.** No current record, a stale record, and a validated target each produce a refused action with zero requested ids, zero provider calls and the previous record bytes intact.
7. **Failure and race never publish partially (AC2).** A provider error, an explicitly truncated answer **whose body would parse as a valid entries object**, a validation failure and a mid-flight base edit each leave the previous record byte-identical and approval resolved against the previous identity only. The truncated case is the composed oracle for step 2's rule: the transport returns a 200 body with `finish_reason: "length"` and a complete entries JSON, and no record is written.
8. **Automatic fresh run (AC3).** Two deliberate Automatic runs on unchanged inputs, every unvalidated clip on `after: fixed` and the bulk override Off, carry two distinct tokens; each requests exactly once; each render decision applies the proposal published by that run (not the previous one); the second run's request is a second real request; each payload's `enhancement_request_id` is that run's token.
9. **Duplicate delivery adds no call.** A repeat delivery of the same token, and an approval/lifecycle event after it, produce zero provider calls and return the remembered proposal's text.
10. **A token-less Automatic submission never reuses (R1-B6).** With `enhancement_mode == automatic` and an empty carrier, the call raises the named configuration error carrying the UI requirement, the transport spy records zero calls, the renderer spy records zero calls, and the stored proposal record is byte-identical afterwards; an empty-carrier Manual (Off) submission still behaves exactly as today.
11. **Automatic provider failure does not render (R1-N7).** An Automatic run carrying a fresh token whose provider call fails, and one whose fresh output fails validation, each produce the error payload, zero sampler/renderer calls, no applied-prompt handoff, and the previous record intact — asserted for the Automatic token path specifically, not only through scenario 7.
12. **Reconnect never re-requests.** A scenario that re-delivers the run after a dropped terminal frame (the same token, no new submission) makes no second request.
13. **Prompt-side refine + continue refusal.** With `refine_enabled` true and `continue_existing_video` linked in the submitted graph, a prepare raises the configuration error with zero provider calls, and the render-side guard at `extender.py:6986-6990` is still present and still fires for the state-derived continuation.
14. **Action-mode skip set and its positive control.** `check_lazy_status` returns an empty list for `prepare` and for `regenerate` even when every render-only input arrives as `None`, returns the step-1 request set for `auto`/`approval`/`empty`, and returns an empty list (does not raise) for an unparseable value; `extend()` with all eleven absent still completes a prepare, while a wired `ref_pack` and a wired `ref_video_1` still reach `extend()` with their content and produce the ref-store writes.
15. **Empty-carrier Review-first Queue still resolves the render-only inputs (R1-N2).** With no approval and no action carrier, the hook requests the full non-action set (the thirteen names, subject to their `None`/sentinel rule), so the documented ordinary-Queue behaviour is pinned rather than implied.
16. **Unsupported combinations still win.** The scope gate refuses every unsupported combination with zero provider calls and before the carrier is honoured (the existing `SCOPE_CASES` table at `tests/test_prompt_enhancement_flow.py:754-791` is preserved unmodified).
17. **No seed advance and no record change on a prompt-only pass.** A prepare/regenerate leaves `clips_json`/card prompts and every stored seed untouched; the applied-prompt map never writes back into card text.

### Dependencies to Mock

- Recording provider transport and a raising environment mapping; renderer spy; execution-blocker stand-in; `tmp_path` cache root.
- No host process, no network, no GPU, no user media, no real credential.

### Run Command

```
python -m pytest tests --confcutdir tests -p no:cacheprovider -q --tb=short -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal
python -m pytest tests -m "veryslow and not quarantine" -q
```

## Test Ownership

group: prompt-regeneration-flow
action: create
contracts: AC1 (Manual action composition, one-clip/all scope, approval with zero extra calls), AC2 (failure/race/approval; truncation does not publish), AC3 (Automatic identity, token-less refusal, Off/unsupported refusal), AC8 (action-mode skip set)
files: tests/test_prompt_regeneration_flow.py

group: ca01-flow-automatic-run-pin
action: modify
contracts: AC3 (fresh-Run identity; a token-less Automatic run never reuses)
files: tests/test_prompt_enhancement_flow.py

unit: py-prompt-regeneration-flow
covers: extender.py (carrier resolution and named refusal before any credential read, the request identity published in the payload, prompt-side refine+continue refusal, prompt-only prepare/regenerate-one/regenerate-all transaction with compare-and-swap publication and no renderer call, Automatic admitted-run identity with the no-double-request rule and the token-less refusal, action-mode lazy skip set, the ordinary Review-first Queue resolution statement)
consumers: the Extender node's enabled branch under a restricted prompt-only submission and under an ordinary Automatic Queue; the client lifecycle added in step 5
build-units: tests/test_prompt_regeneration_flow.py

unit: py-ca01-flow-automatic-run-pin
covers: the superseded Automatic-reuse assertion rewritten as the fresh-Run oracle (token-less refusal, one request per token, duplicate-token silence) and the payload request identity it correlates on
consumers: every existing flow test that pins the Automatic path
build-units: tests/test_prompt_enhancement_flow.py

**Affected test paths:** `tests/test_prompt_regeneration_flow.py` (mode: add), `tests/test_prompt_enhancement_flow.py` (mode: replace-semantic).

## Acceptance Criteria

1. A prepare submission makes exactly one mocked request and executes nothing render-side: no sampler, no decode, no export, no segment write, and the Extender stays a non-output node; in the same run the wired reference-video source and ref-pack source still resolve, so the slot facts, fingerprint component and ref-store writes are produced (positive control).
2. Regenerating one clip makes exactly one request for that clip and preserves every other entry's stored and displayed bytes; regenerate-all publishes every eligible entry in one call; approving the current proposal adds zero provider calls and the approved text is what the renderer receives.
3. Two deliberate Automatic Runs on unchanged inputs each request once, carry distinct tokens, and render the proposal published by their own run; a duplicate token delivery, an approval/lifecycle event and a reconnect add no call, and a token-less Automatic submission is refused with zero provider calls, zero renders and the stored proposal untouched.
4. A malformed or unrecognised carrier is refused as a named configuration error with zero provider calls and no credential read; Off and every unsupported combination still refuse first.
5. Every payload this step returns carries `enhancement_request_id` equal to the submission's nonce or Automatic token (empty for an approval or an ordinary submission), so a client can reject a late or foreign payload.
6. With `refine_enabled` and a linked `continue_existing_video`, Prepare refuses before any provider call while the render-side guard remains in force.
7. For a prepare/regenerate submission `check_lazy_status` requests none of the eleven render-only inputs; for every other submission it requests exactly what step 1 specifies, including the ordinary Review-first Queue without an approval.
8. The Python suite is green with zero failures and zero collection errors.

## Premise references

P-spec-01, P-spec-02, P-spec-03, P-spec-05, P-spec-08, P-spec-09, P-spec-10, P-spec-11, P-spec-13, P-spec-14.

## Boundary declaration

Durable/stateful boundary: the Extender node's execution boundary (its `ui` payload and blocked result), the bounded on-disk proposal record, and a new **process-lifetime in-memory** admitted-token cache. The token cache is deliberately not durable: it exists to answer a repeat delivery inside one session and carries no persisted state; a restarted server forgets it and a re-delivered run then simply takes the ordinary path rather than re-requesting, because the client never re-submits the same nonce. `enhancement_request_id` is transient payload data and is never stored.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | `tests/test_prompt_enhancement_flow.py::test_automatic_renders_in_the_same_execution_and_retries_free` (`:1350-1368`) — replaced by the fresh-Run oracle of scenario 8/9/10 (a token-less Automatic submission is a named refusal with zero calls, one token requests exactly once, a duplicate token never requests twice, and the rendered prompts are the ones that run published). Retirement evidence — detection power: the old assertion could detect only "a second Automatic call spends"; it certified the superseded reuse as correct. Why it existed: CA-01's Automatic reused the stored proposal when inputs were unchanged, and this test pinned that (now-superseded) decision (`specs/CA-02-specs.md` Closed Iterations + Test-Migration `Replace` row; CA-01 Automatic-reuse decision). Surviving proof: the successor above plus the duplicate-token and token-less cases, and the stored-record-unchanged assertion; focused validation `python -m pytest tests/test_prompt_enhancement_flow.py -q` shows the rewritten item green, and `tests/test_prompt_regeneration_flow.py` carries the composed transaction oracles. |
| Preserves | every other test in `tests/test_prompt_enhancement_flow.py` unmodified (scope gate, preflight, blocked-payload shape, cache-field mirroring, render-input pin, socket-order pin, request-addressability, no-unbound-module-attribute) and the whole `tests/test_prompt_enhancement.py` contract suite; the existing render-side refine guard and every Off-path dispatch |
| Adds | carrier refusal before credential read; the payload request identity for every carrier kind; prepare first-use/current-record/empty-eligible; regenerate one and all with byte-preservation and identity rotation; refusal when the base cannot support a one-clip regeneration; failure/truncation(valid body)/validation/race leaving the record byte-identical; Automatic distinct-token fresh runs, duplicate-token silence, reconnect silence, token-less refusal, provider-failure and invalid-output no-render cases; prompt-side refine+continue refusal; action-mode lazy skip set and tolerance of unparseable carriers; ordinary Review-first Queue resolution; no seed/card mutation on a prompt-only pass |
| Harness-change | none (new module; the AST/namespace, transport, renderer-spy and `tmp_path` fixtures are copied from the neighbouring suite, not extracted) |
| Quarantine | none |

## Rollback

User-visible surface: the meaning of the `enhancement_approval` widget value widens (envelope grammar), Automatic now always requests per admitted run and refuses a carrier-less Automatic submission, and the payload gains one transient request-identity member. Rollback is a `git revert` of the step commit: stored proposal records keep their format and identity derivation, so a proposal prepared under this step still resolves under the previous code; the only loss is the new action family, which the client of step 5 is not yet using if this step is reverted alone. The client ignores an unknown payload member, so a reverted server leaves the client's correlation unfilled rather than broken. No cache directory is migrated.
