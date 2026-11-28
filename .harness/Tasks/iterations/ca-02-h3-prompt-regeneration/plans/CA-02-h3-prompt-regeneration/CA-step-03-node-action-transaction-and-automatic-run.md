# Step 03 — Node action transaction, Automatic admitted run and the prompt-only skip set

## Step metadata

- Plan step: 3 (id `CA02-03`)
- Wave: 2
- Complexity: `frontier`
- Touches: `extender.py`, `tests/test_prompt_regeneration_flow.py`
- Depends on: 1, 2
- Dependency reason: behavior — needs the lazy split and node surface (step 1) and the carrier grammar, scope routing and compare-and-swap publication (step 2); resource — `extender.py` is shared with step 1 and must not be edited in the same wave.

## Objective

Make one submission produce exactly one of three outcomes at the node: a prompt-only Manual action (prepare, regenerate one clip, regenerate all) that requests text and renders nothing; an approved Manual render that requests nothing; or a deliberate Automatic run that requests one fresh full proposal and renders exactly that. An action submission must also leave every render-only dependency unexecuted, and a refine-plus-continue configuration must be refused prompt-side before any credential is read.

## Implementation Details

### File: extender.py (modify)

1. **Carry the submitted graph and the refine flag into the enabled branch.** The `_extend_enhanced` call site (`extender.py:7003-7056`) passes two additional keywords: `prompt=prompt` (the hidden `PROMPT` input declared at `extender.py:6244`, already read for the Final Decode profile at `:6995` and shaped as a node-id → `{class_type, inputs}` mapping, read pattern at `extender.py:3240-3275`) and `refine_enabled=refine_enabled` (already normalised at `extender.py:6973`). `_extend_enhanced` (`extender.py:5778-5804`) gains the matching parameters. The render guard at `extender.py:6986-6990` stays exactly as it is.

2. **Prompt-side refine + continue refusal.** Immediately after the unsupported-combination gate (`extender.py:5811-5819`) and before any scene/ref-pack work, `_extend_enhanced` evaluates the same refusal the render side raises: the submitted node's `inputs["continue_existing_video"]` is a link when `prompt[str(owner)]["inputs"]` carries a `[from_node_id, socket]` pair for that input. With `refine_enabled` true and that link present, raise `pe.ConfigurationError("configuration", <the same wording as extender.py:6986-6990>)`. Rationale: once `continue_existing_video` is lazy (step 1), a prompt-only pass never reaches the render-side guard, so Prepare must refuse the configuration Approve will reject — otherwise a paid call is spent on a run that cannot render. The state-derived continuation (`_continue_video_from_state`) is still covered by the unchanged render guard.

3. **Carrier resolution before any credential read.** `approval` is parsed once with `pe.parse_carrier` (step 2) at the top of the enabled branch, after the scope gate. A `ConfigurationError("carrier", …)` propagates unchanged: no scope error, credential read, record read, scene build, request build or sampling may precede it (this preserves the property the current gate documents, `extender.py:5805-5810`). The parsed shape replaces the current raw-string `approval` handling in `_resolve_enhancement_execution` (`extender.py:5618-5775`, approval branch `:5666-5678`) without changing what an approval means.

4. **Prompt-only Manual actions (`prepare`, `regenerate`).** A new decision branch inside the enabled path, before `_resolve_enhancement_execution`'s render path:
   - compute the existing inputs it needs (`components`, `base`, `eligible`, `record`, `verdict` — `extender.py:5648-5664`) and the scope plan with `pe.action_plan(record, base_fingerprint=base, eligible=eligible, action=carrier)`;
   - when `requested_ids` is non-empty, call the existing `request_entries` (`extender.py:5707-5715`, which builds the scene lazily and validates entries) once, with exactly the planned ids — one clip for a one-clip regenerate, the whole eligible set for regenerate-all or a full prepare;
   - build the published proposal by the plan's `write` kind: `pe.build_proposal` (`full`), `pe.merge_coverage` (`merge`), `pe.replace_entry` (`replace`); publish with `pe.publish_proposal(..., expected_identity=plan["expected_identity"])`; on `False` re-resolve once from the freshly read record, and a second mismatch surfaces the bounded `EnhancementError("write", …)`;
   - return the existing silent blocked result (`_blocked_result`, `extender.py:5568-5578`) carrying the `ready` payload (`_enhancement_payload` at `extender.py:5518-5546`, merged by `_enhancement_ui_state` at `extender.py:5549-5565`) — the Extender stays `OUTPUT_NODE = False`, the blocker occupies every output position and the downstream Final Decode cannot run;
   - **never** call `renderer` on this branch, so no sampler, decode, export or segment write is reachable from an action submission;
   - a plan with no requested ids (a current complete proposal for `prepare`) makes zero provider calls and leaves the stored record byte-identical.

5. **Automatic admitted run (`auto`).** Module-level, process-lifetime admission bookkeeping: `_auto_admitted(owner)` returns a bounded ordered mapping (`token -> remembered proposal identity`) per owner (bounded to a small fixed number of tokens per owner and a small fixed number of owners; oldest entries are evicted). Behaviour for `{"kind": "auto", "token": t}`:
   - **First delivery of `t`:** admit it, then request one fresh full proposal over every eligible id, publish with compare-and-swap (expected identity = the record identity read at admission), and return the render decision built from the **freshly published** proposal (`_enhancement_render_decision`, `extender.py:5602-5615`, with `applied_prompts(proposal, …)`), so the sampler consumes exactly what was just published.
   - **Repeat delivery of `t`:** zero provider calls. Answer from the proposal remembered at admission if it is still current and complete; otherwise release the token and return the stale/error payload with the previous proposal kept — never a second request.
   - A distinct token on otherwise identical inputs is a distinct admitted run and requests again. That per-submission difference is the fact that defeats the host's silent cache hit (P-spec-14); the carrier value itself is what changes, not the seed. The corresponding **cache cost is not claimed away**: the probe's G′ re-probe (`reports/host-probe-cache-default.json`, `reports/host-probe-cache-classic.json`, `reports/host-probe.md:27`) shows that after a partial pass the Extender's own entry and its downstream re-execute on the next identical normal Queue under both cache modes. That is a host fact, not a product assertion — this step's tests assert the mechanism (distinct carrier per run, no duplicate request) and step 08 documents the cost as fact.
   - **Empty carrier in Automatic mode:** treated as an ordinary cacheable submission (today's behaviour) rather than refused, so a legacy graph queued without our client is not broken; the client (step 5) always writes a token.
   - A reconnect produces no server-side request at all: the client never re-submits a token run, and a repeat delivery is answered as above.

6. **Action-mode skip set in `check_lazy_status`.** Extend the hook delivered by step 1: parse the carrier with the same `pe.parse_carrier`, and when it is `prepare` or `regenerate` return an empty request list — none of the eleven render-only inputs and neither model input may be resolved. For `auto`, `approval`, `empty` or an **unparseable** value, fall through to the step-1 non-action behaviour (request what today's resolution needs); the hook must never raise, because a hook exception surfaces as an execution error instead of the readable refusal `extend()` will produce.
   - **The skip set is exactly those thirteen names.** Every non-lazy input still resolves on an action pass — the mode/brief/system-prompt/model/approval widgets, `clips_json`, `refs_json`, `ref_audio`/`ref_audio_1..3` and, as positive controls, `ref_pack` and `ref_video_1..3`, because they are never lazy. That is what keeps slot facts, the fingerprint component and the ref-store PNGs produced on a prompt-only pass (`reports/input-classification.md:22-25`, `:41`), and what AC1's positive control asserts.
   - A malformed non-empty carrier therefore falls through to the non-action request set and is then refused by the named configuration error in `extend()`, so no run is silently treated as an action.

7. **No second provider path.** The only provider call site remains `prompt_enhancement.request_proposal` reached through `request_entries`; `transport`/`env` injection points are unchanged, and no new endpoint, module or transport is added.

### File: tests/test_prompt_regeneration_flow.py (create)

New module for the regeneration transaction, deliberately separate from `tests/test_prompt_enhancement_flow.py` (which step 1 owns for the node-surface pins) so each test file has one write owner. Copy — not extract — the module-loading pattern: `tests/test_prompt_enhancement_flow.py` `build_namespace()` (`:293-375`), `RecordingTransport` (`:522-551`), `RenderSpy` (`:625-655`), `make_clip`/`refs_json`/`local_refs` helpers and the `tmp_path` cache-root pattern.

## Files to Create/Modify

| File | Action |
|---|---|
| `extender.py` | modify |
| `tests/test_prompt_regeneration_flow.py` | create |

## Unit Test Requirements

Test type: `unit`; speed `fast`; determinism `deterministic`; no markers. The node is loaded from source through the AST/namespace pattern, the provider is a recording transport, the renderer is a spy, the host is never started, and no GPU, weights or media are involved.

### Test Scenarios

1. **Carrier refusal is free.** A malformed carrier (unknown `kind`, blank nonce) with an otherwise valid enabled configuration raises the named configuration error, the transport spy records zero calls, and an environment mapping that raises on access is never touched.
2. **First-use Prepare.** Review first, no stored record, two non-validated clips → exactly one request covering both eligible ids, one published record, a blocked `ready` payload with both entries, and renderer spy zero calls.
3. **Prepare over a current record.** A current complete record → zero provider calls, `ready` payload with the stored text, the record bytes unchanged, and the scene factory not called, so no reference bytes are read.
4. **Regenerate all.** One request for every eligible id; all entries are published together; the new identity differs; the renderer does not run.
5. **Regenerate one clip (AC1).** One request containing exactly that clip id; the other entries and their displayed bytes are unchanged; the new identity differs and the old identity no longer matches `approval_matches`; approving the new identity renders exactly the replaced text (renderer spy receives it) with zero extra provider calls.
6. **One-clip regeneration refuses an unusable base.** No current record, a stale record, and a validated target each produce a refused action with zero requested ids, zero provider calls and the previous record bytes intact.
7. **Failure and race never publish partially (AC2).** A provider error, an explicitly truncated/invalid provider answer, a validation failure and a mid-flight base edit each leave the previous record byte-identical and approval resolved against the previous identity only.
8. **Automatic fresh run (AC3).** Two deliberate Automatic runs on unchanged inputs, every unvalidated clip on `after: fixed` and the bulk override Off, carry two distinct tokens; each requests exactly once; each render decision applies the proposal published by that run (not the previous one); the second run's request is a second real request.
9. **Duplicate delivery adds no call.** A repeat delivery of the same token, and an approval/lifecycle event after it, produce zero provider calls and return the remembered proposal's text.
10. **Reconnect never re-requests.** A scenario that re-delivers the run after a dropped terminal frame (the same token, no new submission) makes no second request.
11. **Prompt-side refine + continue refusal.** With `refine_enabled` true and `continue_existing_video` linked in the submitted graph, a prepare raises the configuration error with zero provider calls, and the render-side guard at `extender.py:6986-6990` is still present and still fires for the state-derived continuation.
12. **Action-mode skip set and its positive control.** `check_lazy_status` returns an empty list for `prepare` and for `regenerate` even when every render-only input arrives as `None`, returns the step-1 request set for `auto`/`approval`/`empty`, and returns an empty list (does not raise) for an unparseable value; `extend()` with all eleven absent still completes a prepare, while a wired `ref_pack` and a wired `ref_video_1` still reach `extend()` with their content and produce the ref-store writes.
13. **Unsupported combinations still win.** The scope gate refuses every unsupported combination with zero provider calls and before the carrier is honoured (the existing `SCOPE_CASES` table at `tests/test_prompt_enhancement_flow.py:754-791` is preserved unmodified).
14. **No seed advance and no record change on a prompt-only pass.** A prepare/regenerate leaves `clips_json`/card prompts and every stored seed untouched; the applied-prompt map never writes back into card text.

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
contracts: AC1 (Manual action composition, one-clip/all scope, approval with zero extra calls), AC2 (failure/race/approval), AC3 (Automatic identity, Off/unsupported refusal), AC8 (action-mode skip set)
files: tests/test_prompt_regeneration_flow.py

unit: py-prompt-regeneration-flow
covers: extender.py (carrier resolution and named refusal before any credential read, prompt-side refine+continue refusal, prompt-only prepare/regenerate-one/regenerate-all transaction with compare-and-swap publication and no renderer call, Automatic admitted-run identity with the no-double-request rule, action-mode lazy skip set)
consumers: the Extender node's enabled branch under a restricted prompt-only submission and under an ordinary Automatic Queue; the client lifecycle added in step 5
build-units: tests/test_prompt_regeneration_flow.py

**Affected test paths:** `tests/test_prompt_regeneration_flow.py` (mode: add).

## Acceptance Criteria

1. A prepare submission makes exactly one mocked request and executes nothing render-side: no sampler, no decode, no export, no segment write, and the Extender stays a non-output node; in the same run the wired reference-video source and ref-pack source still resolve, so the slot facts, fingerprint component and ref-store writes are produced (positive control).
2. Regenerating one clip makes exactly one request for that clip and preserves every other entry's stored and displayed bytes; regenerate-all publishes every eligible entry in one call; approving the current proposal adds zero provider calls and the approved text is what the renderer receives.
3. Two deliberate Automatic runs on unchanged inputs each request once, carry distinct tokens, and render the proposal published by their own run; a duplicate token delivery, an approval/lifecycle event and a reconnect add no call.
4. A malformed or unrecognised carrier is refused as a named configuration error with zero provider calls and no credential read; Off and every unsupported combination still refuse first.
5. With `refine_enabled` and a linked `continue_existing_video`, Prepare refuses before any provider call while the render-side guard remains in force.
6. For a prepare/regenerate submission `check_lazy_status` requests none of the eleven render-only inputs; for every other submission it requests exactly what step 1 specifies.
7. The Python suite is green with zero failures and zero collection errors.

## Premise references

P-spec-01, P-spec-02, P-spec-03, P-spec-08, P-spec-09, P-spec-10, P-spec-11, P-spec-13, P-spec-14.

## Boundary declaration

Durable/stateful boundary: the Extender node's execution boundary (its `ui` payload and blocked result), the bounded on-disk proposal record, and a new **process-lifetime in-memory** admitted-token cache. The token cache is deliberately not durable: it exists to answer a repeat delivery inside one session and carries no persisted state; a restarted server forgets it and a re-delivered run then simply takes the ordinary path rather than re-requesting, because the client never re-submits the same nonce.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | every test in `tests/test_prompt_enhancement_flow.py` unmodified (scope gate, preflight, blocked-payload shape, cache-field mirroring, render-input pin, socket-order pin, request-addressability, no-unbound-module-attribute) and the whole `tests/test_prompt_enhancement.py` contract suite; the existing render-side refine guard and every Off-path dispatch |
| Adds | carrier refusal before credential read; prepare first-use/current-record/empty-eligible; regenerate one and all with byte-preservation and identity rotation; refusal when the base cannot support a one-clip regeneration; failure/truncation/validation/race leaving the record byte-identical; Automatic distinct-token fresh runs, duplicate-token silence, reconnect silence; prompt-side refine+continue refusal; action-mode lazy skip set and tolerance of unparseable carriers; no seed/card mutation on a prompt-only pass |
| Harness-change | none (new module; the AST/namespace, transport, renderer-spy and `tmp_path` fixtures are copied from the neighbouring suite, not extracted) |
| Quarantine | none |

## Rollback

User-visible surface: the meaning of the `enhancement_approval` widget value widens (envelope grammar) and Automatic now always re-requests per run. Rollback is a `git revert` of the step commit: stored proposal records keep their format and identity derivation, so a proposal prepared under this step still resolves under the previous code; the only loss is the new action family, which the client of step 5 is not yet using if this step is reverted alone. No cache directory is migrated.
