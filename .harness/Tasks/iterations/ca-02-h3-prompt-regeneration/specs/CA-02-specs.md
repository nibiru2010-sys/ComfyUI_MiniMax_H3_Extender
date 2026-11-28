---
spec_id: CA-02
iteration: ca-02-h3-prompt-regeneration
github_issue: "#6 — Make H3 prompt regeneration immediate and readable per clip"
created_at: 2026-11-28
status: ready_for_review
---

# MiniMax H3 — immediate prompt regeneration and clip-card review

## GitHub Issue

[#6 — Make H3 prompt regeneration immediate and readable per clip](https://github.com/nibiru2010-sys/ComfyUI_MiniMax_H3_Extender/issues/6). Follows [#1](https://github.com/nibiru2010-sys/ComfyUI_MiniMax_H3_Extender/issues/1); overlaps the prepare optimization in [#3](https://github.com/nibiru2010-sys/ComfyUI_MiniMax_H3_Extender/issues/3).

## Original Issue

The operator wants a single immediate way to regenerate one or all enhanced prompts without rendering, reuse current prompts in Manual, and refresh automatically when choosing Run in Automatic. The prior UI also made prompt fields hard to distinguish, exposed an internal refresh integer and free-text model field, truncated the review text, kept enhanced prompts away from the clip cards, and required per-clip seed setup. The two test workflows should use a model LoRA stack. Motion On is a separate continuity evaluation, not part of this change.

## Problem Statement

### Current State

One revision button increments a counter for the next Queue. Manual preparation has no direct per-clip action. The preview cuts long text while generation consumes the applied prompt separately. See the evidence-bound premises below.

### Target State

One immediate prompt-only action family in **Review first**: prepare, regenerate one, or regenerate all. **Approve and generate** spends no additional provider call. A deliberate **Automatic Run** requests a fresh proposal and renders it. All generated text is readable where each clip is edited, without silently replacing the editable input. The test workflows open with the right provider picker and LoRA stack already wired.

### Why This Change Is Needed

The operator should know whether a click spends a prompt request or starts a render, and should be able to review exactly what will be applied. Neither approval nor keeping good clips should trigger an unexpected second request.

### Key Investigation Findings

Host partial execution can restrict target outputs, but the current Extender is not an output node and its current lazy dependency hook still requests the selected model (P-spec-02, P-spec-03). Immediate and isolated is a required outcome; an exact host implementation is not yet proven end to end.

## Alternatives Considered

| Alternative | Why considered | Disposition |
|---|---|---|
| Deferred per-clip marks or a force-refresh checkbox | Minimal changes | Rejected: leaves hidden work for next Run; user explicitly wants one immediate path. |
| Ordinary full graph Queue with blocked video outputs | Reuses native graph resolution | Not sufficient on its own: unrelated outputs or upstream render dependencies may execute. A restricted host submission is different from pressing Run on the graph. |
| Restricted graph-resolved prompt-only execution | Reuses linked-value semantics; no product dependence on manually copying resolved values | **Chosen.** Host-proven on the pinned version: an injected output sink plus `partial_execution_targets` admits only the sink and its dependencies, leaves unrelated and downstream outputs unrun, delivers the Extender's UI from a non-output node, and resolves ordinary prompt inputs normally. The Extender itself cannot be the target (`prompt_no_outputs`). |
| Separate local prompt endpoint | Natural immediate button; no video queue needed | Rejected on the evidence: it would have to re-implement linked-value resolution, session ownership and admission, which the host already provides; only if the restricted target had failed would this have been the fallback. |

## Q&A Log

- **What happens when a user dislikes PE?** User directive: "he should be able to refresh per clip or all”; use one immediate model, not both deferred marks and immediate refresh. Manual reuses a valid current proposal if the user does not regenerate; Automatic refreshes itself.
- **Should Motion On be included?** The user authorized the recommended scope separating Motion On and the transition-quality A/B from this iteration. Only existing support guidance belongs here.
- **How far may this run proceed?** "full-workflow approved , pause after writing spec doc before startingbreview process.” The draft and sketch are the deliverables of this phase; no formal spec reviewer, planning, feature code or deployment at this checkpoint.

## Key Decisions Made

Decisions are final as user-transferred authority at approval; premises are evidence-bound. The user's decisions and draft technical recommendations are classified separately below.

| Decision | Rationale | Impact on Planning |
|---|---|---|
| User: Manual has one immediate action family, one or all; Automatic refreshes on Run | Keep provider and render actions predictable | No visible integer, next-Run mark, persistent regenerate switch, or automatic render from a regeneration click. |
| User: readable per-clip PE and normal workspace test UX | Complete text and easy comparison with authored input | Keep editable source separate. Show full Proposed/Applied text on the cards, with explicit Copy to clip prompt. Keep references in the current editor. |
| User: Motion On remains separate | Do not conflate prompt UX with causal render transitions | Existing supported enhancement scope remains Ref2VA, Motion Off, Full Batch, no wired Prompt Pack. Inline guidance before Run where known; server still refuses unsupported combinations before request/render. |
| Draft: one committed Manual proposal per project/node scope; staged replacement | A failed or racing response must not overwrite usable text | One-clip regeneration replaces only its entry; Regenerate all publishes every eligible entry together. Approval identifies the entire current valid set. |
| Draft: prefer native graph resolution with only a prompt execution target, subject to feasibility | Preserve picker, system prompt, ref links and normal queue semantics | No normal output targets on prompt-only work; no renderer-only dependency resolution in the prepared test graphs. Keep one shared request/validation path. Exact target topology stays open until the host probe. |
| Evidence-backed (amended after Round 1): one one-shot carrier input carries every action as a small envelope; Approve and revalidation stay on the native queue | The host rejects a non-output target, silently caches an identical resubmission, and delivers non-output `ui` | Reuse the existing `enhancement_approval` widget as the single carrier: empty means an ordinary cacheable submission; a current proposal identity means an approved Manual render; `{"kind": "auto", "token": ...}` marks an Automatic Run the host must never serve from cache; the Manual prompt-only action writes `{"kind": "prepare" or "regenerate", "scope": ..., "nonce": ...}` into the API copy only. One carrier, no second mechanism, no new widget position, and the sink stays the only `partial_execution_targets` entry. |
| Evidence-backed (amended after Round 1): the client keys its in-flight state by the `/prompt` prompt id, submits with the frontend's own `api.clientId`, and releases on the first of the payload, `execution_error`/`execution_interrupted`, `execution_success` without our payload, the prompt no longer running or pending, or `reconnected`; a reconnect also reconciles through `/history/{prompt_id}` | A run can succeed with no `ui`, or wait behind a render, and a dropped terminal frame would hang a naive lock forever; host terminal frames reach only the submitting client id | Show a distinct queued state; disable Approve for that node while its refresh is in flight; reconcile from history before releasing; never reuse a nonce. |
| Draft: the cache cost of a prompt-only pass is documented, not denied | A partial pass replaces the Extender's cache entry, so the next normal Queue re-runs it and its downstream under both cache modes | State it as a known cost in the failure/ignore path; do not claim zero side effects. |
| Draft: keep seed policy distinct from prompt freshness | A fresh proposal need not change seed, and a fresh seed must not reuse its old render | Workflow-scoped toggle defaults Off, preserves per-clip settings, and affects only the active timeline's unvalidated clips; rendered-cache identity accounts for the actual seed, not for UI clicks. |

## Premise Register

Fork premise sources are at `6e1c77085bf4879d10abebebcb8a32542f5313a9`. Host pointers refer to the installed ComfyUI 0.46.3 source read during authoring; they are not proof of a new route executing.

| ID | Factual premise | Evidence | Owner / status |
|---|---|---|---|
| P-spec-01 | Refresh only increments a revision; approval already uses one native queue action. | `web/extender.js:7493–7521`, `web/extender.js:7984–7995` | spec / active |
| P-spec-02 | The host accepts partial target IDs and only admits selected nodes marked as outputs. The deployed Extender is not an output. | host `server.py:1198–1204`, host `execution.py:1176–1222`; `extender.py:6256–6258` | spec / active |
| P-spec-03 | The current lazy hook selects the active checkpoint; the silent blocked result stops consumers, not other graph roots. | `extender.py:6261–6284`, `extender.py:5568–5578`; host `execution.py:521–542`, `execution.py:1211–1213` | spec / active |
| P-spec-04 | The UI paints only 1,400 characters. Provider validation rejects values over 8,000; the renderer takes the applied prompt and passes it to tokenizer after logical-tag remap. | `web/extender.js:7195–7201`, `web/extender.js:7387–7413`; `prompt_enhancement.py:1447–1466`; `ref2va_independent.py:1333–1339`, `ref2va_independent.py:1647–1663`; `extender.py:2502–2529` | spec / active |
| P-spec-05 | Current response-content extraction does not test provider finish reason; current render provenance omits seed. | `prompt_enhancement.py:1259–1287`; `ref2va_independent.py:944–1024` and `ref2va_independent.py:1740` | spec / active |
| P-spec-06 | Current seed controls are per clip; the queue hook advances only unvalidated clips and skips Review-first preparation. | `web/extender.js:6502–6556`, `web/extender.js:8381–8402` | spec / active |
| P-spec-07 | Existing picker returns model and base URL as separate strings; native model stack accepts multiple enabled rows and validates installed choices. | installed Nibiru pack `packs/llm_model_picker/__init__.py:67–95`; host `comfy_extras/nodes_lora_stack.py:15–59` | spec / active |
| P-spec-08 | Existing enhancement validates its supported scope before provider work and applies a proposal without overwriting author text. | `extender.py:5192–5212`, `extender.py:5778–5950`; `ref2va_independent.py:1333–1339` | spec / active |
| P-spec-09 | On the pinned host, a submission whose `partial_execution_targets` names one injected output node admits only that node and its dependencies: unrelated outputs and downstream output nodes do not run, a target that is not an output node is rejected `prompt_no_outputs`, and a `ui` payload from a non-output node still reaches the run outputs and the `executed` event. | probe steps A-H in `reports/host-probe.md` and `reports/host-probe-report.json`; the `executed` frame itself is inferred from host `execution.py:587-595` (sent for any executed node with `ui` when the submitting client id is set) - the probe observed history outputs, websocket frames were not captured | spec / active |
| P-spec-10 | A calm partial pass really skips a lazy input instead of merely caching it, and it does not resolve ordinary non-lazy prompt dependencies differently: with every dependency's cached input invalidated, the lazy render-only node did not execute while the non-lazy linked input did. | probe steps B, D in `reports/host-probe.md` | spec / active |
| P-spec-11 | An identical repeated submission is a silent cache hit with no `ui` delivery, so a regenerating action value must live in an input; and after a partial pass the consumer's own entry and its downstream re-execute on the next identical normal queue under both the default and the classic cache mode, while upstream dependencies stay cached. | probe steps C, D; cache re-probe `reports/host-probe-cache-default.json`, `reports/host-probe-cache-classic.json` | spec / active |
| P-spec-12 | Of the 48 Extender inputs, only `model` and `fl2va_model` are lazy today; the proposal path reads the six enhancement widgets, the three mode widgets, `clips_json`, `refs_json`, reference presence and ref-pack/video content, and never dereferences `clip`, `vae`, `audio_vae`, `sigmas`, `model` or `fl2va_model`. No prompt-side fact is reachable only through a render-side node. | `reports/input-classification.md` (per-input file:line) | spec / active |
| P-spec-13 | The client's ordinary path submits the whole graph through `app.queuePrompt`, while `/prompt` accepts an optional `partial_execution_targets` field and caller-supplied `extra_data`, and history keeps the submitted `extra_pnginfo.workflow` verbatim. | `web/extender.js:7496-7521`; host `server.py:1198-1204`; probe steps A-H `history_extra_data` | spec / active |
| P-spec-14 | A per-submission value in an input is what defeats the host's silent cache hit: an identical resubmission runs nothing and delivers no `ui`, while a changed one-shot value re-runs the consumer and re-delivers its `ui`; on an unchanged graph the only other per-Run input change is the seed advance, which is a no-op for `after: fixed` clips with the bulk override Off. | probe step C (silent cache hit) and step D (changed value re-runs) in `reports/host-probe.md` and `reports/host-probe-report.json`; G'2 identical normal queue is a silent cache hit in `reports/host-probe-cache-default.json` and `reports/host-probe-cache-classic.json`; P-spec-11; `web/extender.js:8381-8402` @ `6e1c770` | spec / active |
| P-spec-15 | Host execution and terminal frames are client-scoped: the executing prompt's `client_id` is taken from the submission's `extra_data` and held on the server, `executed` is sent only when it is set, `execution_error` and `execution_success` are sent to that client only, a submission whose `client_id` matches no live socket delivers nothing, and history keeps each executed node's `ui` outputs so `/history/{prompt_id}` can recover a payload whose frame was dropped. | host `execution.py:750-762` (client id from `extra_data`), `execution.py:587-595` (`executed`), `execution.py:732` and `execution.py:856` (`broadcast=False`), `execution.py:858-866` (history `outputs`), `server.py:1209-1210` (POST `client_id`), `server.py:336-356` (`/ws?clientId=`), `server.py:1151-1154` (`/history/{prompt_id}`) | spec / active |
| P-spec-16 | The installed frontend's own submission call posts `client_id: api.clientId` and forwards `partial_execution_targets` from a caller option, and `api.clientId` is assigned from the websocket `status` frame's `sid`. | installed ComfyUI frontend 1.59.6 bundle `comfyui_frontend_package/static/assets/api-JLcAOZTz.js` (`queuePrompt`, `clientId`, `/ws` connect) | spec / active |

Mechanism status: the restricted prompt-only target is **established** on the pinned host (P-spec-09, P-spec-13); the per-Run Automatic identity is established as an input-carried envelope (P-spec-14) and the client release path is host-scoped (P-spec-15, P-spec-16); the remaining design work is the Extender-side skip set (P-spec-12) and the client's submission lifecycle.

## Files Affected

| Action | Surface | Purpose |
|---|---|---|
| Modify | `extender.py`, `prompt_enhancement.py` | Shared snapshot, immediate transaction and approval revalidation, request/response contract and host dependency boundary. |
| Modify | `ref2va_independent.py`, `web/extender.js` | Seed-aware reuse, per-submission seed behavior, in-card full text, revised controls and status. |
| Modify | `README.md`, `CHANGES.md`, relevant tests under `tests/` | Document Manual/Automatic changes, verify behavior and preserve old workflow loading. |
| Create | `Workflow/H3 PE test 1 - review first.json`, `Workflow/H3 PE test 2 - automatic.json` | Sanitized, canvas-openable templates with linked picker, model stack, blank prompts/media and brief usage notes. Preserve the working test graphs' active model, LoRA strength and AV preview path; do not copy private metadata or existing workflow saves verbatim. |
| Create | Pack-internal prompt-only sink node (new module plus its `__init__` registration) | The sink is an `OUTPUT_NODE` with a single consumer input, no side effects and no widget, declares `DEV_ONLY = True` so the add-node menu and search hide it unless dev mode is on (host `server.py:879-880`; the frontend sets `skip_list`), and carries a pack-private display name and description. It exists only in the submitted API prompt; it is never a saved-workflow node, and no value and no link is saved for it. |
| Create | `reports/host-probe.md`, `reports/input-classification.md`, raw probe JSON | Evidence for P-spec-09 to P-spec-12 and P-spec-14 to P-spec-16, kept with the iteration. |
| Delete | None | Old workflow identities and positional fields remain readable. |

## Test-Migration Summary

| Intent | Area | Reason | Step owner |
|---|---|---|---|
| Retire | None without replacement | Deliberate behavior changes get successor oracles | Planner |
| Amend | Existing UI fixtures for new visible region | Mechanical setup only | UI test step |
| Replace | Refresh-marks-only, capped-preview, Automatic reuse assertions where present | Deliberately superseded; replace with immediate, lossless, fresh-Run assertions | Backend/UI respective steps |
| Preserve | Approval/stale/lock, reference identity, legacy Off, seed/card scroll, malformed-response guards | Compatibility and safety anchors | Respective owners |
| Add | Host target isolation and linked inputs; refresh one/all; failure/race; explicit new Automatic Run; the carrier envelope and its refusal; dropped-event and reconnect reconciliation; non-action resolution of the eleven newly-lazy inputs; seed reuse; complete text; two workflow graphs | New observable contracts | Respective owners |
| Harness-change | Synthetic host/transport fixture if existing fixtures cannot prove composition | No global marker/filter changes | Host-composition step |
| Quarantine | None | No known flake in scope | None |

## Dependencies & Integration Points

- **Internal:** use existing same-scene/reference resolution, validation, proposal storage and independent renderer rather than a second PE path. Review uses stable clip IDs rather than labels or row positions.
- **External:** pinned ComfyUI 0.46.3, fixed Requesty provider via existing server credential, existing LLM Model Picker and ComfyUI native Load LoRA (Model). Standalone existing graphs still accept the legacy model string or link; the picker is needed only for the shipped example graphs.
- **Integration:** the client builds the API prompt from the current graph, appends the private sink as the sole target of `partial_execution_targets`, writes the one-shot action envelope into the Extender's `enhancement_approval` carrier in that API copy only, and posts through the frontend's own submission call so the submission carries `api.clientId` (P-spec-16). The server keeps one submission path and one request/validation path. Neither action trusts a workflow URL, arbitrary file path or a client's claim that inputs are current.

## Codebase Audit

- Baseline: `6e1c77085bf4879d10abebebcb8a32542f5313a9`, `framework: python`, `planning_backend: inline`, `implementation_backend: inline`, mixed delivery (pack + workflow assets).
- Current Python syntax parse and frontend syntax check passed. Authoring baseline: 256 Python fast tests and 44 JavaScript tests passed through the broker on this clean revision. This is not the mandatory later Stage 5.5 gate. No live provider or render was run in authoring.
- Reference pattern: existing proposal builder/store and renderer boundary; current UI already carries a one-shot approval; host partial-target admission is source-confirmed only.
- Previous CPU probe tested an 8,000-character synthetic prompt through the real H3 tokenizer, including a tail marker. It did not exercise a paid provider, loaded encoder weights or a real render.

## Architecture Reference

### Pattern to Follow

Extend the existing proposal and validation pipeline. Separate editable source, committed proposal, pending request and last applied render. Complete and validate a candidate before publishing. Preserve current reference/audio safety and credential boundaries.

### Integration Pattern

**Host mechanism (proven, P-spec-09 to P-spec-16; carrier amended after Round 1).** A prompt-only action is an ordinary submission of the current API graph with three additions: a private sink node appended as the only entry of `partial_execution_targets`, one one-shot action envelope in the Extender's existing `enhancement_approval` carrier, and nothing else. The Extender is never an output node and is never the target; the sink has no side effects and is never written into the saved workflow or `widgets_values`. The carrier's accepted grammar is closed: empty means an ordinary cacheable submission (Manual ordinary Queue, and Off); a current proposal identity means an approved Manual render, with unchanged semantics; `{"kind": "auto", "token": <fresh per submission>}` means an Automatic Run, which must never be served by the host cache; `{"kind": "prepare" or "regenerate", "scope": ..., "nonce": ...}` is the Manual prompt-only action, written in the API copy only and never in `widgets_values`. The client writes the carrier immediately before a submission and clears it immediately after, exactly as Approve already does (`web/extender.js:7496-7541` @ `6e1c770`); for an Automatic Run the token rides that submission's own `widgets_values` and is cleared immediately after it, so no saved graph and no later submission can carry it, and the load-time and `afterQueued` clears keep a saved value from ever being honoured (`web/extender.js:7567-7569`, `web/extender.js:8381-8408`). `extender.py:6232-6238` defines the carrier and `extender.py:5666-5678` its approval path. The Automatic token is the admitted-run identity for the duplicate, reconnect and no-double-charge rules: one token per deliberate Run; a session-scoped in-memory admitted-token set per owner recognises a repeat delivery of the same token and answers it from the existing proposal with no second provider request; a re-connect never re-requests. An unrecognised or malformed carrier value is refused server-side as a named configuration error before any credential read; a well-formed value that is not current is the ordinary stale path.

**Skip set, named (R1-N1).** In action mode the Extender's lazy hook requests none of the render-only inputs. The forbidden set is named, because a blanket "no video, text encoder or VAE" wording is ambiguous against a graph that must still resolve reference media: the H3 checkpoint and its LoRA stack (`model` / `fl2va_model`), the text encoder, the VAE, the audio VAE, the `sigmas` source, the `continue_existing_video` source, the sampler, the decode and the export. Positive control: a reference-video source (`ref_video_1..3`) and a ref-pack source MUST execute, because slot facts, the fingerprint component and the ref-store PNGs need them. Coverage is by input group in `reports/input-classification.md`: every input in the `render-only` group is forbidden on an action pass, and no other group may be skipped. In a non-action run the hook must request every one of them exactly as today's non-lazy resolution would.

**Refine and continue (R1-N3).** Because `continue_existing_video` becomes lazy, a prompt-only pass would no longer reach the render-side guard that refuses refine plus a native continue video (`extender.py:6986-6990` @ `6e1c770`). The prepare side evaluates the same refusal prompt-side from link presence in the submitted graph - the hidden `prompt` input already carries it (`extender.py:6995` reads it) - so Prepare cannot spend a provider call on a configuration Approve will refuse. The existing render guard stays unchanged and still covers the state-derived continuation.

**Inert refresh integer (R1-M3).** `enhancement_refresh` stays a `base_fingerprint` component (`extender.py:5648-5661` @ `6e1c770`) as a constant, hidden and inert: it keeps its saved value, no control increments it, and it never gates freshness. Keeping it preserves legacy proposal matching; dropping it would stale every saved proposal once on upgrade. Freshness comes from the envelope only.

**Compatibility trade-off, stated honestly.** Reusing the existing carrier adds no widget position, so `widgets_values` keeps today's length and order - the strongest form of CA-01's append-after-every-existing-socket rule (`extender.py:6190-6192` @ `6e1c770`; `CHANGES.md:29`). If an implementation instead adds a separate carrier, it must append it as the very last optional input, so `widgets_values` grows by one trailing position. Either way, legacy graphs must still load and behave exactly as today: that is a preserved-compatibility requirement under CA-01's precedent, and the carrier adds no user-reachable socket to the Extender.

**Client lifecycle.** One in-flight refresh per node, keyed by the `/prompt` prompt id. Every submission - the Manual prompt-only action and the Automatic Run alike - is posted with the frontend's own `api.clientId` (P-spec-15, P-spec-16), never with a minted or empty client id, because host terminal frames are delivered only to the submitting client and an unknown or empty id delivers nothing; if `api.clientId` is not yet known, the client waits for it rather than submitting. Release the in-flight state on the first of: the UI payload carrying this nonce; `execution_error`/`execution_interrupted` for that prompt; `execution_success` for that prompt without our payload; the prompt no longer running or pending; or `reconnected`. On every `reconnected`, and whenever the prompt is neither running nor pending, the client reads `/history/{prompt_id}`: if our payload is there it is published, because history keeps the `ui` outputs of executed nodes (`execution.py:858-866`); if it is not, the state is released as failed with the last valid proposal kept. While in flight, show a distinct queued state if the prompt is still pending behind other work, and disable **Approve and generate** for that node. Every submission gets a fresh nonce; a retry never reuses one. A configuration rejection from the submission (for example a malformed graph) surfaces as a failure with the last valid proposal kept.

- **Manual first use:** when no valid current proposal exists, **Prepare prompts** requests one complete eligible set and renders nothing. Before coverage exists, whole-set Prepare is visible; per-clip Regenerate is enabled only when a complete current proposal exists. After inputs that affect the whole proposal change (brief, system prompt, model, scene/clip structure, or resolved reference content), show previous text as **Out of date**, disable approval and offer one immediate **Prepare prompts** action before further per-clip replacements. No background dirty-clip refresh occurs. Ordinary Manual Run is a safe equivalent to Prepare when the proposal is missing/stale; with a current proposal it shows it without a provider call or rendering. Only **Approve and generate** starts a Manual render.
- **Manual regenerate:** each explicit click targets a stable clip ID or all current eligible IDs. A one-clip request includes scene context but asks for exactly one entry; preserve all other entries byte-for-byte. Regenerate all requests the whole eligible set in one call. No work for an empty eligible set. Do not send any validated clip as a regeneration target. Successful replacement creates a new proposal identity; previous identities cannot start generation. During pending work, previous text remains readable but approval is disabled to avoid approving the wrong snapshot. A failed request keeps the prior committed proposal and restores approval only if the prior inputs still match; on stale data keep old text visibly superseded and disallow approval. Duplicate delivery, double click, missing/malformed entries, quota failure, stale completion, cancellation, and linked edits must not publish partial text. Admit one in-flight refresh per project/node; use input and proposal identity plus a request identity to guard publication and correlate UI updates. Switching projects/modes drops old UI completions. Recovery must not increase provider spend without a user action.
- **Automatic:** one fresh request for all eligible clips per distinct deliberate Run; no request for all-validated/empty scope. Each deliberate Run carries a fresh `{"kind": "auto", "token"}` envelope, so an unchanged graph is never a silent host cache hit: two Runs on unchanged inputs, with every unvalidated clip on `after: fixed` and the bulk override Off, each request exactly once (P-spec-14). The token is the admitted-run identity, so approval, cache or reconnect notifications and delivery retries must not cause another provider call for the same admitted run, and a duplicate delivery of the same token never produces a second request. Once validated, use that exact new proposal for rendering. On provider failure, stop without sampling and never use stale PE silently. Automatic refreshes prompts; it does not imply an unnecessary re-render if effective render inputs, including seed, still match. The manual regeneration buttons are not duplicated in Automatic; switch to Review first for prompt-only control. Returning from Automatic should not silently make an unreviewed Auto proposal approved; any currently valid proposal reused in Manual must be shown and explicitly approved first.
- **Render:** only the approved current proposal or the fresh Automatic result enters conditioning. Use full text, apart from the established logical tag remap; reject an explicit provider truncation completion rather than presenting it as full. Avoid silent normalization/slicing between validated entry, clipboard and tokenizer. Do not use HTML for provider text. Applied labels appear only for the matching generation/clip; not before conditioning consumes the result. Copy is explicit, writes to the editable card, and stales the current proposal as a source edit.
- **Seeds:** preserve per-clip policy when the bulk override is Off. Turning On assigns a fresh value for the next actual render to each unvalidated clip, including new clips while enabled; each later admitted generation receives fresh seeds, without rolling twice on the first run or burning on prepare, stale approval or provider failure. Treat successive deliberate generations separately, including queues submitted before the previous finishes. Turning Off restores prior per-clip policies and leaves the most recent displayed seed, without touching validated clips or the inactive timeline. Proof must cover actual sampler seed and existing disk reuse. Legacy unmarked checkpoints must not silently bypass an explicit bulk-randomize request; otherwise retain legacy Off behavior. Never include the seed in the PE proposal identity.

## Scope

### In Scope

Immediate Manual clip/all prompt operations, Automatic fresh-Run behavior, faithful per-card review, field hierarchy, in-graph dropdown wiring, bulk seed control, and the two sanitized test workflows.

### Out of Scope

Motion On/FL2VA/clip-by-clip enhancement, approach to smoothing joins, multiple provider backends, saved project content cleanup, multi-user provider billing/auth redesign, new model weights, user server restart or in-place workflow replacement at this checkpoint.

## Constraints

### Hard Constraints (MUST)

- No deferred-refresh UI or second way to mark refresh; no provider call for opening a workflow, reading/copying prompts, approval, or PE Off. A deliberate proposal request sends only normal prompt/reference payload to the existing fixed destination. Model-picker list fetching, if the installed dependency does it, is not an enhancement request and receives no workflow content. Keys stay server-side; no audio/video bytes or media digests leave the machine; no online requests for test evidence.
- No render/export or render-dependent model loads during the requested prompt-only action in the reference graphs. Preserve linked input correctness. Reject unauthorized or stale Manual approval before sampling. Keep validated/fixed references, current checkpoints and prior committed proposal untouched by prompt-only work.
- Do not change original graph socket/widget ordering; keep compatibility with existing workflow JSON, ignore any saved one-shot intent, leave the old integer load-compatible but inactive/hidden. The carrier adds no widget position: `widgets_values` keeps today's length and order, and a legacy graph that omits the carrier still loads and behaves exactly as today. The carrier value is validated against the closed envelope set, an unrecognised value is refused rather than honoured, and no value and no link is saved. No filesystem or install modifications during this spec checkpoint.

### Non-Overridable Test-Health Gate

Stage 5.5: all-unit clean pinned baseline. Stage 7 and applicable intermediate gates: affected-unit Python + JavaScript, with both units affected here. Use the test broker and existing `pytest.ini` test selection. Python fast-default `-m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal` **and** the applicable VerySlow lane `-m "veryslow and not quarantine"` must have zero failures AND zero collection errors; record governed zero-lane evidence if still empty. Retain full Node test unit. Keep baseline comparisons forensic-only; no waiver. Apply any applicable document-contract guards if pinned document surfaces are touched.

### Soft Constraints (SHOULD)

Keep the common path in one node and the existing reference editor; be concise about online usage; preserve scroll/caret on refresh; avoid layout overlays masking clip text.

### Non-Goals (DO NOT)

Do not add deferred refresh, automatic replacement of editable prompts, a test-only provider network call, or a render-quality claim.

## Acceptance Criteria

1. **Manual prompt-only composition:** on a synthetic installed-host graph with linked picker, Prompt Library and Ref Pack plus a hostile-to-execution unrelated output and render loaders, Prepare starts exactly one mocked request and executes none of the forbidden set: the H3 checkpoint and its LoRA stack, the text encoder, the VAE, the audio VAE, the `sigmas` source, the `continue_existing_video` source, the sampler, the decode and the export. Positive control in the same run: the wired reference-video source and ref-pack source DO execute, so their slot facts, fingerprint component and ref-store writes are produced. Forbidden and positive sets are the `render-only` and `both (content)` groups of `reports/input-classification.md`, not a prose list. Regenerate clip B makes one request for B and preserves A/C and their stored and displayed bytes. Regenerate all sends one request for all eligible clips. None of these changes seeds or rendered cache. Approve the current proposal: zero extra requests and exactly the approved prompts reach the intended sampler path. Add a host-composition case in the same shape as the recorded probe: a non-activating sink is the only target, a non-output target is rejected, unrelated and downstream outputs do not run, and the Extender's `ui` payload still arrives.
2. **Failure/race/approval:** mocked bad, explicitly truncated, late, duplicate and cancelled responses do not partially publish. Exercise a concurrent edit, mode/node/project change and a foreign/older approval; stale approvals make neither provider call nor render. After a failed refresh on unchanged inputs, identical previous text remains reviewable and approvable. A linked input change cannot reuse an old approved proposal on the next accepted Run.
3. **Automatic/Off (carrier identity):** two deliberate Automatic Runs on unchanged inputs, with every unvalidated clip on `after: fixed` and the bulk seed override Off, each request once and each carry a distinct `{"kind": "auto", "token"}`; the second Run is not served by the host cache and its prompt reaches the renderer. Duplicate delivery of the same token, or an approval/cache/reconnect lifecycle event, adds no call to either run, and a reconnect never re-requests. Fresh invalid output does not render. Array/order variations use stable clip identity. Off and unsupported combinations send zero enhancement requests; a malformed or unrecognised carrier value is refused as a named configuration error with zero provider calls; mode guidance names the supported path before Run when locally known.
4. **Review fidelity and UI:** a synthetic long 8,000-character prompt containing markup-like characters, Unicode, newlines, sparse logical tags, and a tail marker remains selectable, fully scrollable and exact when copied; the mocked encoder boundary receives the same full prompt apart from documented tag remap. The actual stable H3 tokenizer tail check is repeated offline. Show Proposed/Applied/Out of date on the right clip; do not report Applied for the wrong run or for a failure. General hosts the user brief and bulk seeds, PE hosts system prompt, no refresh counter is visible, and no published state depends on a hidden deferred-refresh mark (the in-flight queued phase below is shown, not hidden).
5. **Seeds:** with the override On, consecutive actual renders sample distinct controlled fake seeds for unvalidated clips and cannot reuse an earlier computed render on a seed mismatch. Toggle Off restores prior per-clip policy. Cover validated, newly added and inactive clips, preparation without advancement, and old graph reload.
6. **Ready-to-open test graphs:** load both clean examples against a pinned isolated host frontend; verify resolved mode, model link, enabled first LoRA row/strength, complete editable/PE regions, reference and Final Decode wiring, no tracked prompt/media/credentials, and no legacy field shifts. Render verification here is an offline fake-output proof; live GPU transition A/B is not part of acceptance.
7. **Submission lifecycle and cost:** a mocked submission that succeeds without delivering our payload, one that errors, one cancelled from the queue, one whose `executed`/`execution_success` frames are dropped across a websocket `reconnected`, and one that sits pending behind a longer job each release the client's in-flight state once and never hang; the dropped-frame case publishes the payload read from `/history/{prompt_id}` on the reconnect, and the same read that finds no payload releases as failed with the last valid proposal kept. The queued state is visible while pending; a second click while in flight is refused. Approval is disabled for that node while its refresh is in flight. A repeated click always carries a new nonce, and an identical nonce would be observable as a silent cache hit. Every submission carries the frontend's own `api.clientId`, and a submission with an unknown or empty client id is never sent. The documented cache cost is asserted as fact, not as zero: after a prompt-only pass, a subsequently identical normal Queue re-runs the Extender and its downstream. Legacy saved graphs without the carrier load and behave exactly as today.
8. **Non-action resolution of the newly-lazy inputs:** in a non-action Run, once for Ref2VA and once for FL2VA, each of the eleven inputs that are newly lazy - `clip`, `vae`, `audio_vae`, `sigmas`, `ref_video_fps_1..3`, `ref_video_audio_1..3` and `continue_existing_video` (`model`/`fl2va_model` are already lazy and outside this set) - when connected reaches `extend()` with its upstream value, and when unconnected keeps today's default (absent/None, never a substituted or blocked value). In action mode none of their upstream nodes executes. Coverage is by the input groups of `reports/input-classification.md` (`render-only`), asserted twice: resolved in a non-action run, and not executed in an action pass.

### Live evidence declaration

Ready-to-open UI is verified on an isolated pinned frontend with synthetic inputs, using a versioned pass/fail record for controls, navigation, reopens and resolved API graph; dependency set: both workflow examples, `web/extender.js`, node input schema, native picker and model stack. Linked-input target isolation needs a versioned synthetic host execution record with dependency set: host scheduler/API, new target registration, `extender.py`, `prompt_enhancement.py` and their UI action glue. No source clip, real credential, provider or GPU is required. Unknown dependencies invalidate carried receipts until declared and reviewed or re-run.

### Benefit-to-Evidence Traceability

| Benefit | Class | Oracle |
|---|---|---|
| Immediate, isolated prompt operations and paid-call predictability | Required | AC1–AC3 observe provider/sampler/loader calls and unchanged existing state. |
| Complete on-card review and exact reuse | Required | AC2 and AC4 compare stable identities, text bytes and tokenizer tail through a composed path. |
| Convenient repeat runs and quick setup | Required | AC5–AC6 sample effective seed values and open/resolve both real workflow shapes. |
| Easier scanning | Qualitative | Inspect sketch and real UI at reference and narrower canvas dimensions; verify no controls or review text become unreachable. |

## Environmental Impact

1. **Processes:** run pytest/Node via machine-wide broker; host probe uses only a managed isolated process, fixed loopback endpoint, synthetic fixtures, no full graph render.
2. **Environment:** scope CLI/test overrides to child processes; mock credential lookup with a fake value. Do not read or write real user/machine credential settings or print keys.
3. **Home/cache:** use temporary input/output/user/cache roots for probes and existing temp-root fixtures; never point at production caches. No test reads personal media or user workflow data.
4. **Provisioning/dispatch:** pin worktree and host versions; any managed headless run uses isolated profile/port, no deployment, no user server restart, no GPU. Canvas sketch uses a dedicated layer containing synthetic labels only.
5. **Config:** iteration tooling uses local ignored worktree config; never edit primary/user settings, access lists or security defaults.
6. **Cleanup:** dispose only test-owned exact scratch roots through the runner and never recursively clean shared paths or custom nodes folders.

## Sizing Guidance

One coherent follow-up: resolve and test the prompt-only host path first, then proposal semantics, visible controls, seeds and example graphs. Motion context is not a fallback requirement. If the host evidence makes the scope materially larger, return the trade-off rather than reducing correctness or introducing deferred marks.

## Closed Iterations

Supersedes only the deferred-refresh, preview-only, and Automatic reuse decisions from [the earlier specification](../../ca-01-h3-prompt-enhancement/specs/CA-01-specs.md). Do not modify prior merged artifacts; add a Timeline supersession when this work is actually delivered if a timeline is maintained.

## Frontend

### Sketch Manifest

```yaml
screens:
  - id: extender
    label: MiniMax H3 Extender
    regions:
      - region_id: general
        parent_screen: extender
        label: General
        granularity_note: Keep main inputs together.
        elements:
          - {element_id: extender.general.user-prompt, role: text_field, verbs: [focus, set_value]}
          - {element_id: extender.general.randomize-clip-seeds, role: checkbox, verbs: [toggle]}
      - region_id: enhancement
        parent_screen: extender
        label: Prompt Enhancement
        granularity_note: Group request actions and system configuration.
        elements:
          - {element_id: extender.prompt-enhancement.panel, role: foldout, verbs: [expand, collapse]}
          - {element_id: extender.prompt-enhancement.mode, role: dropdown, verbs: [select_item]}
          - {element_id: extender.prompt-enhancement.system-prompt, role: text_field, verbs: [focus, set_value]}
          - {element_id: extender.prompt-enhancement.prepare, role: button, verbs: [click]}
          - {element_id: extender.prompt-enhancement.regenerate-all, role: button, verbs: [click]}
          - {element_id: extender.prompt-enhancement.approve, role: button, verbs: [click]}
      - region_id: clip-card
        parent_screen: extender
        label: Clip card
        granularity_note: Same region per stable clip ID, no shared overlay over cards.
        elements:
          - {element_id: 'extender.clip.{clip_id}.regenerate', role: button, verbs: [click]}
          - {element_id: 'extender.clip.{clip_id}.enhanced-prompt', role: text_field, verbs: [focus, scroll]}
          - {element_id: 'extender.clip.{clip_id}.copy-to-source', role: button, verbs: [click]}
  - id: model-picker
    label: Linked Enhancement model picker
    regions:
      - region_id: picker
        parent_screen: model-picker
        label: Model choice
        granularity_note: Native node retains its own selection UI.
        elements:
          - {element_id: enhancement-model-picker.model, role: dropdown, verbs: [select_item]}
transitions:
  - {from: empty-or-out-of-date, to: preparing, trigger: 'extender.prompt-enhancement.prepare:click'}
  - {from: ready, to: regenerating, trigger: 'extender.prompt-enhancement.regenerate-all:click'}
  - {from: ready, to: regenerating, trigger: 'extender.clip.{clip_id}.regenerate:click'}
  - {from: preparing-or-regenerating, to: ready, trigger: matching-proposal-committed}
  - {from: preparing-or-regenerating, to: queued, trigger: prompt-pending-behind-other-work}
  - {from: automatic-idle, to: queued, trigger: ordinary-run-pending-behind-other-work}
  - {from: queued, to: ready, trigger: matching-proposal-committed}
  - {from: queued, to: error-with-prior-state, trigger: request-failed-cancelled-or-dropped-event}
  - {from: queued, to: out-of-date, trigger: edit-or-stale-response}
  - {from: preparing-or-regenerating, to: error-with-prior-state, trigger: request-failed-or-cancelled}
  - {from: preparing-or-regenerating, to: out-of-date, trigger: edit-or-stale-response}
  - {from: ready, to: rendering, trigger: 'extender.prompt-enhancement.approve:click'}
  - {from: ready, to: out-of-date, trigger: 'extender.clip.{clip_id}.copy-to-source:click'}
  - {from: automatic-idle, to: preparing-then-rendering, trigger: ordinary-run}
  - {from: rendering, to: applied, trigger: matching-render-consumed-prompt}
  - {from: any-enhancement-state, to: off, trigger: mode-changed-to-off}
notes:
  - The queued state is a lifecycle phase of the same in-flight refresh (prompt pending behind other work), not a second lock; it is shown while the prompt is neither running nor finished.
  - The sketch shows the ready and regenerating states and the queued wording on clip 2. The Prepare button, Out of date and Applied variants are UI-review items, not sketch content.
```

### Excalidraw Sketches

| Path | Depicts | Covers |
|---|---|---|
| [prompt-regeneration.excalidraw](prompt-regeneration.excalidraw) | Draft Review-first hierarchy and single-versus-all actions; second clip pending | extender/general, enhancement, clip-card; linked picker indicator |

Sketch reference ~1,140 CSS px-wide node; expected narrower use stacks label/action rows without losing reachability. Sketch shows control placement, not exact final branding. Preserve existing reference strip and card base controls. The clip-2 status label carries the queued-behind-a-render wording; the Prepare button, Out of date and Applied variants are UI-review items (see the manifest notes), not sketch content.

### ai-nav Element Inventory

The manifest enumerates the inventory and allowed verbs according to the UI Navigation Contract. Repeated IDs are instantiated from stable clip IDs; disabled states are discoverable. Bind the external picker via supported native widget navigation; do not modify the picker pack just to add an ID.

### BE↔FE Contract

| Member | Kind / shape | Direction / binding |
|---|---|---|
| Prompt-only intent | `Prepare | Regenerate(clip_id) | RegenerateAll`, one-shot command with request and expected proposal identity where applicable | FE→BE, no persisted queued flag; current graph inputs resolved authoritatively |
| Approval | Current proposal identity, one submission | FE→BE, Manual render only |
| Proposal/status | Request identity, mode equivalence, phase, proposal identity, ordered stable clip entries with full text, allowed targets, sanitized reason | BE→FE, updates only matching node request; marks stale explicitly |
| Generation result | Application state and clip IDs for that execution; full accepted text for new Automatic Run | BE→FE, displays per-card Applied only when used |
| Bulk seed policy | Bool with frontend node persistence and submitted effective seeds | FE→BE, bind to actual render admission, not PE inputs |

### Region Decomposition

| Region | Depends on | Build order | Notes |
|---|---|---|---|
| General + enhancement controls | Shared command/status contract | 1 | Field move, actions, mode-aware guidance, no numerical refresh field. |
| Clip cards | Shared status plus enhancement commands | 2 | Full read-only text, per-clip regeneration and explicit copy. |
| Model picker & test graph | Stable node I/O and rendered regions | 3 | Native dropdown via link and verified LoRA stack. |

## Implementation Order (Dependency Chain)

1. Prove the isolated prompt-only host seam, scoped to arguments and roots (no live provider). If it fails, select narrower evidence-backed mechanism or return the trade-off.
2. Establish shared snapshot, validation, publication, the one-shot carrier envelope and its refusal, and one-shot approval; add failure/race tests. Then add the fresh Automatic Run token flow and the client release/reconciliation path.
3. Update the seed admission/cache boundary and test sampler behavior independently of prompt freshness.
4. Build the two UI regions and verify full round-trip text and lifecycle; then update both test workflow artifacts and validate on pinned host/frontend.
5. Verify gates and composed scenarios; prep deploy notes without replacing existing user files.

### Plan-step lifecycle declaration contract

Every step must declare `Retires`, `Amends`, `Replaces`, `Preserves`, `Adds`, `Harness-change` and `Quarantine`, using `none` expressly where not applicable. This draft does not pre-author the test-writer ledger.

## Notes

Pre-spec mechanism consultation, resolved: `advisor-409049ea` returned **evidence-needed**; the requested host probe and input classification were produced (`reports/host-probe.md`, `reports/input-classification.md`, raw JSON receipts); `advisor-23e80646` reviewed that evidence and returned **proceed to spec, conditional on E1**, and both conditions are now closed — the classification is recorded and the cache claim is corrected by an executed G′ re-probe in both cache modes. Advice pointers: `.harness/Advisories/CA-advice-20261128-041855-advisor-409049ea-…md` and `.harness/Advisories/CA-advice-20261128-044304-advisor-23e80646-…md`. This is still not formal spec review and not an approval. No product source, installed workflow or ComfyUI server remains changed: the scratch node pack and scratch server data created for the probe were deleted afterwards. Status is now `ready_for_review` for Stage 2. Amendment after Round 1: R1-F1 (one-shot carrier envelope), R1-F2 (frontend client id, release set and `/history` reconciliation), R1-F3 (non-action oracle for the eleven newly-lazy inputs) and the four non-blocking notes (R1-N1 to R1-N3, R1-M1 to R1-M4) are applied in this revision; the per-finding change/no-change record is the amender section in `reviews/spec-review.md`. No user decision, host mechanism or documented cache cost changed.
