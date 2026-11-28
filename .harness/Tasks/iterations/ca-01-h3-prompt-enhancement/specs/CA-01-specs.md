---
spec_id: CA-01
iteration: ca-01-h3-prompt-enhancement
github_issue: "#1 — Add automatic and review-first prompt enhancement"
created_at: 2026-11-27
status: ready_to_plan
---

# MiniMax H3 Extender prompt enhancement

## GitHub Issue

[#1 — Add automatic and review-first prompt enhancement](https://github.com/nibiru2010-sys/ComfyUI_MiniMax_H3_Extender/issues/1)

## Original Issue

Add optional online prompt enhancement to MiniMax H3 Extender. Keep the existing reference editor and use the same shared and clip-local assignments for enhancement and generation. Automatic mode enhances once for the sequence and then renders. Review-first mode shows the generated prompts and does not render until explicitly requested. Keep existing workflows unchanged when enhancement is off. Verify reference mapping, stale prompt prevention, and provider failure handling.

## Problem Statement

### Current State

The existing downstream video and audio path works. An external enhancement branch derives slot hints from the graph; it cannot guarantee that those hints match effective per-clip visual conditioning. The independent renderer may resume a computed clip before preparing its current prompt/references. See P-spec-01 through P-spec-05.

### Target State

The Extender owns one scene brief and its existing references. The user supplies the system prompt from Prompt Library. **Off** leaves any old workflow unchanged. **Automatic** enhances the configured independent sequence once and generates it in one Queue action. **Review first** uses Queue to prepare and display proposed prompts only; **Approve and generate** is an explicit second action, with no repeat LLM call on an unchanged approved plan.

### Why This Change Is Needed

The same tag may refer to different images in different clips, and the user explicitly rejected authoring references in two places. Existing clip thumbnails, render and export stay the visible source of truth.

### Key Investigation Findings

See the premise register. The bounded mechanism challenge returned `proceed`; it identified stale ComfyUI result reuse, stale computed-video reuse, prompt write-back loops, and validated clips as the key correctness obligations. The actual installed ComfyUI executor confirms native UI output plus an execution blocker; no separate provider spike is needed.

## Alternatives Considered

| Alternative | Why considered | Why not selected |
|---|---|---|
| Adjacent enhancement and Prompt Pack | No fork changes | Does not share the Extender's resolved clip-local reference authority and Prompt Pack may overwrite validated card prompts. |
| Standalone prepare HTTP endpoint | Could avoid queueing model dependencies | Cannot naturally evaluate the linked Prompt Library or runtime Reference Pack through the normal graph; would duplicate the queue snapshot. |
| Queue both modes through Extender | Main render path stays unchanged; one editor | Selected; the approval must be bound to the current plan and snapshotted provider result. |

## Q&A Log

- **Where should work live?** The user directed forks under `G:\My-projects` and explicitly directed a GitHub fork as the issue destination. The local pinned fork and the linked issue satisfy these.
- **Should rendering be automatic?** The user explicitly wants both automatic PE → generation and manual PE → user review with an option toggle. The modes and Off follow from that direction.
- **Does the provider need a spike?** The user reported an already-tested ComfyUI workflow. The linked model selection resolves to the existing Requesty MiniMax route with image input and Prompt Library; live re-testing need not precede implementation. Use a deterministic contract fixture; do not hardcode a stale widget default or require strict schema support.
- **When to pause?** User approved full-workflow and asked to continue through all ordinary stages without pauses; only a decision that needs the user may interrupt it. No unresolved product-choice question identified for the current working Ref2VA independent sequence.

## Key Decisions Made

| Decision | Rationale | Impact on planning |
|---|---|---|
| Keep the Extender's existing editor, node identity and socket/output order | Existing graphs and project archives must keep working | Append optional controls; leave all disabled behavior on the existing path. |
| Scope enabled modes to the working Ref2VA / Motion Off / Full Batch path | Ship the handover's existing generator, not a different pipeline | Explain unsupported mode combinations before network use. Off supports all original paths. |
| Keep the same one-request Chat Completions model choice: the existing LLMModelPicker `model` STRING link, the server's `OPENAI_API_KEY`, and the fixed default Requesty endpoint | Existing image + system prompt workflow is proven (P-spec-07, P-spec-10); no reason to repeat it or introduce a new variable | Consume only the picker's `model` string; the Extender has no `base_url` input and never uses a workflow-supplied URL with the server key. Destination is the fixed default `https://router.requesty.ai/v1` held in server code (server-only configuration; no workflow override, no new environment variable). Prefer JSON protocol requested in message text and strict application validation; provider-side JSON modes are optional, not assumed. No new dependency or hardcoded creative system prompt. |
| Share one logical picture-slot resolution; include native available Video/Audio tags and labels but never transfer their bytes | The prompt and renderer need the same picture identity, while local media stay local | Preserve reserved slots and native remap; no compaction in the LLM protocol. Deduplicate image bytes by final content ID, not by human filename or slot number. |
| Standalone audio selection and offsets stay card-derived and fixed; they are not an LLM creative decision | Prompt text is the standalone-audio selection mechanism (P-spec-08); letting generated text choose audio would silently change the user's selection, offset pins and mixed-reference count | In enabled modes, build the existing stable standalone-audio plan from the source card prompts (unchanged single-ref fallback, first-connected default and pinned offsets) before any request, pass each clip's selected slots to the provider as fixed, and render with that plan regardless of generated text. |
| Preflight every clip with the renderer's common media accounting | The mixed-reference limit is checked only per clip inside the render loop (P-spec-09), after earlier clips may have been sampled | Extract one per-clip accounting function (effective pictures after local overlay + effective videos + fixed selected standalone audio incl. local audio) used by the existing in-loop check and by an enabled-mode preflight over all clips before network, approval or sampling. |
| Cache a fully validated proposal on the server by base fingerprint plus coverage; do not use browser or existing per-clip prompt text as shadow reference state | Retry and resume must work without a repeated paid call, including API/headless; locking a clip must not re-bill or re-render its peers | Proposal identity excludes validation/lock state (see Proposal coverage and per-clip checkpoint invariants). Use atomically written narrow versioned records scoped to the Extender owner/project; no uploaded image bytes, keys or raw errors in results or cache. Keep bounded storage, with explicit user refresh. |
| Use a one-shot explicit approval input carrying the proposal identity; review-only passes block silently | A blocked result can be graph-cached; approval must alter queued inputs; a successful Prepare must not look like a failure (P-spec-11) | Review-only and stale-approval passes return the UI payload plus `ExecutionBlocker(None)` outputs. Only the Approve and generate submission carries an approval; the persisted widget is cleared after that submission. Server always revalidates current queued inputs (see Review-first approval lifecycle). |
| Revalidate computed-cache reuse per clip and preserve validated clips | Old results can otherwise look like successful new generations | Gate each resumable unvalidated computed clip by its own render provenance (applied prompt + resolved references, including effective conditioning audio content + fixed slots/offsets + duration), never by proposal identity; no cache edits until a proposal is accepted. Existing validated prompt text and cache are locked. Off keeps legacy (unmarked) checkpoints unchanged and re-renders only formerly enhanced unvalidated checkpoints whose recorded provenance differs from the current card text and references. |

## Premise Register

Local source pin below means `b1ddb527eaabfbb315b0e1196f8227222a549e6f`; external host line references are the installed tree, not the fork pin.

| id | premise | evidence (path:line @ revision) | owner phase | status |
|---|---|---|---|---|
| P-spec-01 | Extender normalizes Prompt Packs before selecting the independent render branch. | `extender.py:6132-6146`, `extender.py:6179-6199` @ source pin | spec | active |
| P-spec-02 | Independent Ref2VA syncs shared ref-pack images with local reservations, then overlays local pictures per clip. | `ref2va_independent.py:675-691`, `ref2va_independent.py:882-896`, `extender.py:1479-1537` @ source pin | spec | active |
| P-spec-03 | Extender keeps logical slot holes and remaps tags to native ordinals at conditioning. | `extender.py:1248-1255`, `extender.py:2432-2483`, `ref2va_independent.py:1023-1035` @ source pin | spec | active |
| P-spec-04 | Validated cached clips are reused without sampling; computed unvalidated clips can be resumed before evaluating the incoming prompt and references. | `ref2va_independent.py:826-896` @ source pin | spec | active |
| P-spec-05 | Existing JS mutates card/hidden widget state on server import events, and the Extender already manages thumbnail routes. | `web/extender.js:327`, `web/extender.js:8007-8054`, `extender.py:7473-7488` @ source pin | spec | active |
| P-spec-06 | The installed executor expands a V1 ExecutionBlocker into blocked outputs and carries ordinary UI data. | `ComfyUI/execution.py:360-423` @ installed host v0.46.3 source inspection | spec | active |
| P-spec-07 | The referenced working workflow wires LLMModelPicker settings (Requesty, `fireworks/minimax-m3`), LoadImage and Prompt Library into the existing chat-node configuration. Prior successful use is reported by the user, not remeasured in this task. | `video_minimax_h3_fl2v_lorastack.json` @ read-only graph link readback, 2026-11-27; user statement same date | spec | active |
| P-spec-08 | Standalone audio selection is driven by prompt text: with exactly one connected standalone audio ref it is always used; with two or more, `<Audio N>` tags in the clip prompt select the refs, else the first connected slot is the default. The independent planner builds the per-clip plan from `clip_cfg["prompt"]` and pins per-slot offsets by clip id in the manifest; clip-local audio is added per clip in the loop. | `extender.py:2131-2204`; `ref2va_independent.py:573-628`, `ref2va_independent.py:785-791`, `ref2va_independent.py:913-930` @ source pin | spec | active |
| P-spec-09 | The mixed-reference limit (`MAX_MIXED_REF_ITEMS = 12`: pictures after local overlay + active videos + selected standalone audio) is checked only per clip inside the render loop, after validated skip and computed reuse of earlier clips and after earlier clips may have been sampled. | `extender.py:119`, `extender.py:1288-1289`; `ref2va_independent.py:932-941` @ source pin | spec | active |
| P-spec-10 | The installed LLMModelPicker returns `("model", "base_url")` STRINGs, reads the key from the `OPENAI_API_KEY` environment variable, and defaults the base URL to `https://router.requesty.ai/v1`. | installed `custom_nodes/comfyui-nibiru-pack/packs/llm_model_picker/__init__.py:31`, `:69-70`, `:80-84` (code-only read, 2026-11-28) | spec | active |
| P-spec-11 | An `ExecutionBlocker` with a non-None message emits `execution_error` ("Execution Blocked: …"); `ExecutionBlocker(None)` blocks dependants silently. | installed `ComfyUI/execution.py:545-562`; `comfy_execution/graph_utils.py:140-155` @ host v0.46.3 | spec | active |
| P-spec-12 | The Ref2VA Full Batch computed reuse branch can skip the clip before standalone audio preparation; the later conditioning path consumes the selected AUDIO values, not only the slot numbers and offsets. | [`ref2va_independent.py:847–873`](../../../../../ref2va_independent.py#L847-L873), [`ref2va_independent.py:1004–1018`](../../../../../ref2va_independent.py#L1004-L1018) @ source pin | spec | active |

## Files Affected

### Files to Create

| File | Purpose | Key implementation notes |
|---|---|---|
| `prompt_enhancement.py` | Testable scene manifest, planner validation, cache/approval and provider adapter | Standard-library transport or already-present client; no core change. |
| `tests/test_prompt_enhancement.py` | Synthetic response, slot, cache, error and no-network tests | No real provider or GPU. |
| `tests/prompt-enhancement.test.mjs` | Interaction, stale approval and graph queue behavior | Continue native Node test conventions. |
| `CHANGES.md` | Modification attribution and change notes | Preserve upstream notices; mark modified upstream files. |

### Files to Modify

| File | Change | Evidence anchor |
|---|---|---|
| `extender.py` | Optional inputs, prepare/apply route and UI result | P-spec-01 |
| `ref2va_independent.py` | Shared effective reference resolver, common per-clip media accounting (in-loop check and preflight), card-derived audio plan for enabled modes, and per-clip provenance-gated computed reuse using the resolved conditioning audio | P-spec-02–04, P-spec-08–09, P-spec-12 |
| `web/extender.js` | Small control region and proposal/approval interaction | P-spec-05 |
| `README.md` | Document modes, consent/config, limits and safe deployment without replacing the original in place | Issue scope |

### Files to Delete

None.

## Test-Migration Summary

| Lifecycle intent | Affected area | Why | Step owner |
|---|---|---|---|
| Retire | None | Existing behaviors remain | n/a |
| Amend | None planned | Add behavior coverage without altering old assertions | n/a |
| Replace | None | No contract replacement | n/a |
| Preserve | All existing Python and Node tests | Upstream compatibility anchors | all |
| Add | Enhancement and browser integration coverage | New behavior and failure oracles | plan to assign |
| Harness-change | None planned; gate configuration only if required by existing selectors | Keep upstream standalone tests | plan to assign if needed |
| Quarantine | None | No exclusions added | n/a |

## Dependencies & Integration Points

### Internal Dependencies

Extender V1 node inputs, independent Ref2VA reference assignment, content-addressed image cache, render manifest, existing DOM timeline, final decode and AV assembly. Final decode and core ComfyUI stay unchanged.

### External Dependencies

Installed ComfyUI execution protocol; existing Python and Node testing; Requesty OpenAI-compatible Chat Completions through server-held credentials; configured selected model with inline image support. Configuration source (P-spec-10): the model is the `model` STRING from the existing LLMModelPicker link (or the same text typed into the optional input); the key is read server-side from `OPENAI_API_KEY` only when an enabled mode sends a request; the destination is the fixed default `https://router.requesty.ai/v1` Chat Completions endpoint, defined in server code only. No Extender input accepts a base URL; the picker's `base_url` output is not consumed, and no workflow-supplied URL is ever combined with the server key. A missing key or model fails with a readable configuration error before any request. Bound request bytes, output bytes, time and integer/array counts. Abort/redact rather than discard references, fall back silently, or retry automatically.

### Integration Points

After existing clip normalization and before render-manifest mutation, compute the effective scene. Avoid separate browser/server reconstructions. In enabled modes, first build the standalone-audio plan from the source card prompts with the existing stable planner (P-spec-08) and run the common media-accounting preflight on every clip that can reach sampling (all non-Validated clips, including computed clips whose reuse depends on provenance; Validated clips are hard-skipped before the existing check today and stay so). An overflow fails with the existing "Clip N has M mixed references" message before any provider request, approval or sampling. The request manifest lists, per clip, its effective picture/video slots and its fixed selected audio slots (standalone selection plus clip-local audio) marked as fixed. The LLM response has a minimal envelope with unique stable clip IDs and non-empty prompt strings, exactly one entry per requested clip (the uncovered eligible clips; see Proposal coverage). Response validation recognizes the same tag syntax as conditioning and rejects unknown picture/video slots, any `<Audio N>` tag naming a slot outside that clip's fixed selected audio slots, and text generated for locked or unrequested clips; it then re-runs the common accounting on the execution copy for every clip before apply or approval. Generated text never changes audio selection or offset pins: rendering uses the card-derived plan and remaps generated tags with those fixed active audio slots. Use exact effective frame durations, the supplied system text and one brief. Cap overflow with a readable error; no silent trim. Keep project keys and path details out of requests/logs. Use a sanitized display name for each image asset and map each tag inside each clip. Associate globally deduped payloads with clip/slot manifest entries.

## Codebase Audit

Pinned clean Git checkout and original test inventory inspected; no compile or whole-suite outcome claimed yet. Formal baseline and gate receipts are due in the workflow before the first source/test mutation. Two independent execution modes of one pack: Python and JavaScript; both stay in verification scope. No package upgrade, model download, or live ComfyUI server modification.

## Architecture Reference

### Pattern to Follow

Use the existing per-clip ref storage and downstream behavior (P-spec-02–05, P-spec-08), and normal execution data (`ui` + blocked outputs in P-spec-06, silent `ExecutionBlocker(None)` per P-spec-11). Use a versioned immutable **base fingerprint** over: normalized brief, system prompt, model string, the ordered list of all clips (stable id, name, effective duration, actionable slot assignments and content signatures, fixed selected audio slots), and explicit refresh revision. Validation/lock state is **not** part of the base fingerprint. Keep the existing base inputs, including fixed audio selection, transmitted manifest fields and existing picture/video signatures. Do not add renderer-only audio content identities to the base: replacing unheard audio alone, with those existing base inputs unchanged, neither requests a new proposal nor stales its approval of the prompts. Exclude prompts generated by this feature and transient render/cache fields to avoid write-back causing another paid request; card prompt text participates only through the fixed audio selection derived from it. User-owned locked clips are not rewritten. A proposal record holds the base fingerprint, its coverage set (the clip ids that have entries) and one validated prompt entry per covered clip; the **proposal identity** is a digest of the version, base fingerprint and ordered entries. Review approval binds that exact proposal identity, not just the brief. Cached records are taken only from the matching server record, not trusted as replacement text submitted by the client.

### Proposal coverage and per-clip checkpoint invariants

On each enabled-mode Queue, with the eligible set E = all non-Validated clips:

| Situation | Provider calls | Proposal outcome | Checkpoints |
|---|---|---|---|
| A record matches the base fingerprint and every eligible clip is covered (includes a clip newly marked Validated, or one un-validated that was covered earlier) | 0 | Same record, same identity; existing Review-first approval stays valid | Newly Validated clips hard-skip as today; every other clip keeps its entry and, if its provenance still matches, its checkpoint |
| A record matches the base fingerprint but one or more eligible clips are uncovered (only a clip excluded as Validated at proposal time became eligible) — **coverage expansion** | 1 supplemental request for the uncovered clips only (full scene manifest as context, entries requested only for those clips) | New record: previous entries byte-identical plus the new entries; coverage widened; new identity | Unchanged peers keep their prompts and checkpoints; only the newly covered clips render |
| No record matches the base fingerprint — **true base edit** (brief, system prompt, model, any clip's proposal-affecting references/content, fixed audio selection, clip add/delete/reorder/rename/duration) or explicit refresh | 1 full request for all eligible clips | New record covering E; new identity | Each computed clip is reused only if its own provenance still matches; otherwise only that clip is discarded and re-rendered |

Per-clip render provenance is a versioned digest of the applied prompt text, effective duration, resolved picture/video content signatures, and the fixed selected audio slots, their pinned offsets and the content identity of the effective AUDIO values for those slots. Resolve audio before the computed hard-reuse decision (P-spec-12), from the same per-clip snapshot that conditioning will consume: use the selected linked AUDIO value or the decoded clip-local override after selection/overlay. Identify it by decoded waveform samples and sample rate (including channel layout/shape), or by a reliable content identifier that changes whenever that effective audio changes; slot, offset, duration, filename, path or link identity alone are not sufficient. Include effective reference-video soundtrack content only where it feeds conditioning and is not already covered by a reliable content signature. Unused slots, shadowed inputs and non-conditioning soundtracks do not participate. Audio bytes and audio content identities/digests stay local; they are not included in external requests.

Record provenance on the sampled clip's segment descriptor in enabled modes together with the `enhanced` marker. Proposal identity is never part of render provenance, so a newly locked clip or coverage expansion cannot invalidate a peer's checkpoint. Before computed hard-reuse, reuse only when complete current-version recorded and current provenance match. Missing legacy or older incomplete provenance, or unavailable effective audio identity, means no reuse for that clip: discard through the existing independent-cache path and render from the effective inputs if valid, without recording reusable provenance until identity is known. If the selected input itself is unavailable, fail with an actionable error rather than substituting stale output. Never use a constant identity for unknown content. This gate leaves Validated hard-skip and Off's unmarked checkpoints unchanged.

### Review-first approval lifecycle

UI status values: `idle` ("Queue to prepare prompts"), `preparing`, `ready`, `generating`, `done`, `changed`, `stale`, `error`.

1. **Queue without approval** → the server resolves the proposal per the table above (provider call only for coverage expansion or base edit) and returns the proposal UI payload with `status: ready`, the proposal identity and the ordered read-only clip prompts. All outputs are `ExecutionBlocker(None)`: no renderer, no Final Decode, no `execution_error`. The UI shows the prompts and enables **Approve and generate**.
2. **Approve and generate** → the UI writes the displayed identity into `enhancement_approval` for exactly that one queue submission, then clears the persisted widget value immediately after the submission is accepted or rejected. An ordinary Queue never carries an approval, and a saved graph never persists one.
3. **Server, approval present** → it recomputes the base fingerprint and eligible set with no network access. If the matching record's identity equals the approval and every eligible clip is covered, it renders exactly those entries with zero provider calls (`generating` → `done`).
4. **Stale approval** → if the approval does not equal the current identity (base edit, refresh, coverage expansion, or a linked upstream change the UI cannot see, such as Prompt Library text, Ref Pack or model picker), the server makes zero provider calls and does not render. It returns `status: stale` with sanitized change categories (brief, system prompt, model, clips/references, refresh, newly eligible clip; "inputs changed" when the category is unknown) and `ExecutionBlocker(None)` outputs. The UI shows "Approval is out of date: <categories>. Queue to prepare an updated proposal.", marks the old prompts superseded and disables Approve.
5. **Next ordinary Queue** → step 1 for the current inputs.
6. **Local edits** visible to the UI while `ready` or `done` that alter base-fingerprint inputs (mode, brief, refresh, clip or reference edits) → `changed` ("Inputs changed — Queue to prepare"), Approve disabled. Validated toggles are not base edits: marking a clip Validated keeps the current state and identity. Un-validating a clip moves to `changed` only when that clip is absent from the payload's covered clip IDs.
7. **After `done`** → an ordinary Queue returns the same cached proposal as `ready` with zero provider calls and no render until it is approved again; unchanged checkpoints are then reused.

Automatic ignores `enhancement_approval`: it resolves the proposal per the table above and renders in the same execution. Switching any mode to Off clears the proposal and approval UI. The bounded server record is kept, so returning to an enabled mode with the same base makes no call.

### Off with formerly enhanced checkpoints

Off never reads the key, builds a request or consults a proposal. Computed checkpoints without the `enhanced` marker (every legacy checkpoint) take the existing `full_batch` COMPUTED hard-reuse unchanged. An unvalidated computed checkpoint that carries the marker is reused in Off only when its recorded provenance equals the complete current-version provenance of the current card text and references, including the effective conditioning audio resolved by the native Off path. Otherwise only that clip is discarded through the existing independent-cache path and rendered from the card text, and the status reports "Clip N: enhanced checkpoint re-rendered from card text". Validated clips, enhanced or not, keep the existing hard-skip because the user has locked them.

### Integration Pattern

Both enabled modes use the same strict resolver, media-accounting preflight and proposal service. Review without approval never enters independent rendering or Final Decode; present read-only prompts in the same node. A mismatched approval is handled as the stale step of the Review-first approval lifecycle: no provider call and no render. Automatic success applies generated prompts to an execution copy; render/export use that copy with the card-derived audio plan, and the UI shows what was applied. Do not overwrite the user's existing manually authored card fields during prepare. Per-clip provenance is checked before the computed hard-reuse branch, as described above. Unsupported combinations in enabled modes (FL2VA, Motion On, `run_mode=clip_by_clip`, wired `prompt_pack`) raise a readable configuration error naming the combination. This happens before the key is read, before a request is built, and before any provider call or sampling. Off keeps all of these paths unchanged.

## Scope

### In Scope

The working independent multi-clip Ref2VA workflow, same shared and local image UI/reference assignments, one request per new proposal (all eligible clips, or only the uncovered clips on coverage expansion), both enhancement modes, tested prompt/state materialization, safe resume and opaque credential handling. Compatible Ref Pack import uses existing slot rules; no second reference editor. A wired Prompt Pack is a second prompt authority and must be disallowed with a clear configuration error in enabled modes, before network or rendering; with Off it remains supported. Keep connected Video/Audio usable for native rendering and describe their slots without transmitting media.

### Out of Scope

Enhancement for FL2VA/Motion On/clip-by-clip, timeline construction or automatic clip-length editing, distributing changed code or deploying to live ComfyUI, full GPU-quality benchmarking, provider changes, new third-party dependencies, alternate models/weights/downloads. No promise about subjective enhancement superiority.

## Constraints

### Hard Constraints (MUST)

Off does not use credentials or network, alter existing workflows, reorder sockets, or change legacy rendering; only checkpoints carrying the `enhanced` marker get the Off provenance check. One proposal identity per execution; never silently mix old and new prompts. A coverage-expanded proposal is a new identity whose earlier entries are byte-identical. Generated text never changes standalone audio selection or offsets. Respect nine logical image slots per generation, existing separate video/audio pools and total mixed-media limit; every clip is preflighted with the renderer's common accounting before network or sampling in enabled modes. No real content, workflow secrets, or private evidence in fixtures. Do not touch the user's server or download models; don't submit an H3 render to the memory-capped agent server. Preserve the original license and notices.

### Non-Overridable Test-Health Gate

Entry all-units and affected-unit final gates maintain zero failures AND zero collection errors in both the fast-default and required VerySlow receipt, including explicit empty-lane evidence. Python affected unit: fork scripts and existing Extender/exports tests, brokered pytest fast-default (`not quarantine and not veryslow and not doc_contract`, xdist/worksteal) and hard VerySlow (`veryslow and not quarantine`). JavaScript affected unit: all `tests/*.test.mjs`, brokered Node `--test` explicit file discovery. No newly excluded tests; verify package compile/syntax without loading weights. Record clean commit-bound receipts. Plan will bind exact command and unit companion records before execution.

### Soft Constraints (SHOULD)

Use the existing node visual language and thumbnails. Keep cancellation responsive and never silently truncate or re-send a failed billable request. Avoid loading heavy model inputs in a review-only run where normal lazy support permits it; at minimum never enter sampling or video export on prepare.

### Non-Goals (DO NOT)

No new reference bank or workflow graph introspection for prompt data. No second render implementation, separate client-side provider call, or architecture change to core ComfyUI.

## Acceptance Criteria

1. **AC1 — Compatibility and unsupported branches:** an old graph with omitted enhancement inputs reaches the original render path, with no provider request, and preserves existing socket positions and Final Decode input/output use. In Off, a legacy (unmarked) computed checkpoint takes the existing hard-reuse unchanged. An unvalidated computed checkpoint with the `enhanced` marker whose recorded provenance differs from the current card text and references re-renders only that clip from the card text; one whose provenance matches is reused. Repeat with the enhanced and card prompts equal and only the selected audio waveform replaced at the same slot and offset: the affected unvalidated enhanced checkpoint re-renders, unchanged peers reuse theirs, and a Validated enhanced clip stays hard-skipped. No provider call occurs. No-call oracle: with Automatic and with Review first, each of FL2VA, Motion On, `run_mode=clip_by_clip` and a wired `prompt_pack` raises the configuration error naming the combination. The fake transport records zero calls, the key is never read and the sampler spy records zero calls.
2. **AC2 — Correct references:** a fixture with shared sparse slots and different local images in logical Picture 3 across two clips produces an unambiguous one-request mapping; the same effective assigned descriptors reach the sampler boundary and canonical native mapping. An invalid tag, unavailable asset, oversized payload, unavailable provider, malformed response, duplicate clip ID or missing clip fails before sampling, with no partial prompt apply or stale render. Audio cases with two connected standalone audio refs:
   - The card for clip 2 selects `<Audio 2>`, and the generated text omits audio tags. Clip 2 still conditions on Audio 2 with its pinned offset, and the manifest `independent_audio_offsets` are byte-identical to an Off run on the same cards.
   - Clip 3 has 9 pictures and 2 videos, with the default single-audio selection, for 12 items. The generated text adds `<Audio 2>`. The validator rejects it as outside the clip's fixed audio selection before apply or approval, and no clip is sampled.
   - A card-derived selection that exceeds 12 mixed items on any non-Validated clip fails the common-accounting preflight with the existing message, with zero provider calls and zero sampling.
   - With exactly one connected standalone audio ref, it is used on every clip regardless of generated tags.
3. **AC3 — Automatic:** one queue execution with a fake provider yields one validated prompt per unvalidated clip and enters existing generation with those prompts. A retry/resume with an unchanged base makes no further call. A true base edit (brief, system prompt, model, proposal-affecting reference, card-derived audio selection, clip add/delete/reorder/rename/duration) or explicit refresh obtains a new full proposal. No changed applied prompt can produce a silently reused computed clip. Lock case: render 4 clips → mark clip 1 Validated → Queue → zero provider calls, clip 1 hard-skipped, clips 2–4 reused from checkpoint with the same proposal identity. Coverage expansion: start with clip 2 Validated, with its existing cached checkpoint, before the first proposal → render (clip 2 not covered) → un-validate clip 2 → Queue → exactly one supplemental call requesting only clip 2. Entries for clips 1, 3 and 4 are byte-identical and their checkpoints are reused; only clip 2 renders.
   - **Audio-only checkpoint replacement:** Queue Automatic with ready computed, unvalidated checkpoints and a cached proposal. Replace only the effective selected audio content of one clip (A → B), keeping slot, offset, duration, model, card and applied prompts, and proposal inputs unchanged. Run the case for a linked AUDIO value and a clip-local override. Assert zero additional fake-provider calls, no reuse of the changed clip, and only that clip entering the render seam with B; unchanged unvalidated peers reuse their checkpoints and Validated clips hard-skip. Changing an unused or shadowed audio input with the proposal inputs unchanged does not invalidate a checkpoint. If content identity is unavailable, the affected clip cannot resume from its old checkpoint. Use synthetic decoded inputs and a render spy; no GPU or live provider.
4. **AC4 — Review first:** Prepare returns all proposed prompts with `ExecutionBlocker(None)` outputs and no `execution_error`, and blocks renderer/export even with a graph/subsequent queue. Approve and generate puts the identity in exactly one queued submission, and the persisted widget is empty afterwards. An unchanged approval renders exactly the reviewed prompts without another provider call. After that render, mark clip 1 Validated → ordinary Queue returns `ready` with the same identity and zero calls → approve → accepted with zero calls, clip 1 hard-skipped and clips 2..n reused from checkpoint. Edit a proposal-affecting ref between prepare and approval, or change a linked upstream input invisible to the UI (Prompt Library text) → `stale` payload with change categories, zero provider calls, no render, no `execution_error`. Ordinary Queue → re-prepare (`ready`) → approve → correct render. This is the composed end-to-end fixture, not a config-shape check.
5. **AC5 — Visible workflow:** one discoverable mode control, one brief, explicit online disclosure, the lifecycle statuses (`idle`/`preparing`/`ready`/`generating`/`done`/`changed`/`stale`/`error`) and an approval control enabled only in `ready`. Same node retains existing reference thumbnails. Browser/DOM test proves mode transitions (including any → Off clearing the proposal UI), review-only state, read-only prompt preview, Automatic applied-prompt view, the `stale` message, and the exact one-shot approval payload submitted by the UI followed by the cleared widget value.
6. **AC6 — Privacy and local media:** recorded synthetic transport payload contains only inputs promised to be sent (system, brief, clip/reference manifest and selected images); no secrets in serialized graph, no video/audio data uploads or audio content identifiers/digests in the outbound request, no client-side outbound LLM request, no uploads when Off. Provider errors are bounded/actionable without dumping raw content/credentials.

### Live evidence declaration

No fresh paid/provider or GPU render receipt is claimed by this feature; provider compatibility precedent is P-spec-07. Require deterministic mock-provider integration through real resolver/validator and render-entry seam and isolated browser evidence of UI behavior (build identity, screenshot only if using synthetic content, DOM actions/results); dependencies `extender.py`, `prompt_enhancement.py`, `ref2va_independent.py`, `web/extender.js`, relevant test fixtures and installed execution protocol. Unknown receipts cannot carry forward without an evidence binding. The user's existing rendering baseline is not a fork acceptance receipt.

### Benefit-to-Evidence Traceability

Required: matching H3/LLM references (AC2 at conditioning), automatic one call and compute-safe resume (AC3), explicit local review before rendering with stale rejection (AC4), one editing surface (AC5 browser), and no unintended media/network behavior (AC1/AC6). Qualitative: unchanged upstream attribution and unchanged sampler/final decode source; diff/inventory inspection. Hypothesized only: higher prompt/visual consistency on real scenes; not claimed or benchmarked in this change.

## Environmental Impact

- Processes/ports: only scoped broker runs and isolated review/test fixture; original ComfyUI server and other ports unchanged. Do not queue a real H3 render.
- Filesystem: write fork/worktree and temporary test roots; exclude runtime caches, references and secrets from git, keep original installed pack unchanged.
- Network: GitHub issue/fork authorized; no push or release here. Tests use local mock; runtime online request only with enhancement enabled for the selected sequence.
- Dependencies: no dependency or weight downloads or environment-wide package changes.
- Resources/cost: bounded request payload/time, cached proposal reuse, no retries by default and no new paid test call.
- Security/data custody: server-side key, no raw prompts in test logs, avoid exporting user project data, do not bypass moderation or tenant settings.

## Frontend

### Sketch Manifest

```yaml
screens:
  - id: extender
    label: MiniMax H3 Extender
regions:
  - region_id: prompt-enhancement
    label: Prompt enhancement
    parent_screen: extender
    granularity_note: Merge into existing node; no second dialog or timeline.
    elements:
      - element_id: extender.prompt-enhancement.mode
        role: combobox
        verbs: [focus, select_item]
      - element_id: extender.prompt-enhancement.brief
        role: textbox
        verbs: [focus, set_value]
      - element_id: extender.prompt-enhancement.view-prompt
        role: button
        verbs: [focus, click]
      - element_id: extender.prompt-enhancement.approve-generate
        role: button
        verbs: [focus, click]
      - element_id: extender.prompt-enhancement.refresh
        role: button
        verbs: [focus, click]
transitions:
  - {from: off, to: automatic, trigger: extender.prompt-enhancement.mode select_item}
  - {from: off, to: review-first, trigger: extender.prompt-enhancement.mode select_item}
  - {from: automatic, to: review-first, trigger: extender.prompt-enhancement.mode select_item}
  - {from: review-first, to: automatic, trigger: extender.prompt-enhancement.mode select_item}
  - {from: any, to: off, trigger: extender.prompt-enhancement.mode select_item clears proposal and approval UI}
  - {from: review-first, to: ready, trigger: Queue returns validated proposal}
  - {from: ready, to: generating, trigger: extender.prompt-enhancement.approve-generate click (one-shot approval, widget cleared after submission)}
  - {from: generating, to: done, trigger: approved render completes}
  - {from: generating, to: stale, trigger: server returns stale payload (approval does not match current inputs)}
  - {from: [ready, done], to: changed, trigger: UI-visible base-input edit or refresh (not a Validated toggle on a covered clip)}
  - {from: [changed, stale, done], to: ready, trigger: ordinary Queue returns current proposal}
  - {from: [automatic, review-first], to: error, trigger: configuration, preflight, provider or validation error}
```

### Excalidraw Sketches

| Path | Depicts | Covers |
|---|---|---|
| [prompt-enhancement.excalidraw](prompt-enhancement.excalidraw) | Review-ready region, visible workflow and unchanged ref editor | extender / prompt-enhancement |

### ai-nav Element Inventory

Implement the input/button bindings from the manifest with matching HTML semantics plus stable `data-ai-nav` identifiers; repeated clip buttons need stable clip-scoped IDs. Status uses a polite status region; actionable errors expose a readable state. Refresh explicitly requests a new proposal, not a background paid request. Existing ComfyUI Queue stays outside the new region.

### BE↔FE Contract

| Member | Kind/type | Direction | Region |
|---|---|---|---|
| `enhancement_mode`, `scene_brief`, `enhancement_refresh` | Optional queued enum/text/revision | UI → server | Prompt enhancement controls |
| `enhancement_system_prompt`, `enhancement_model` | Optional queued linked/text settings; required when enabled as applicable. `enhancement_model` takes only the LLMModelPicker `model` STRING; there is no base-URL input | graph → server | Prompt Library/model input |
| `enhancement_approval` | Optional opaque proposal identity, carried only by the one Approve and generate submission and cleared afterwards; untrusted until compared to server record | UI → server | Approve and generate |
| proposal UI payload | status (`ready`/`done`/`stale`/`error`), opaque identity, ordered read-only covered clip IDs/labels/prompts, sanitized stale change categories or error | server → UI | Prompt review and status |

### Region Decomposition

| region_id | depends-on | order | Notes |
|---|---|---|---|
| prompt-enhancement | matching server snapshot/approval contract | 1 | A single additive region integrated into the existing Extender timeline. |

## Implementation Order

1. Shared picture assignment, card-derived audio plan and common media-accounting preflight, plus immutable proposal protocol (base fingerprint, coverage, identity), validation, fake-provider tests and snapshot/approval tests.
2. Extender node/provider/cache integration, leave original Off path; composed render-entry and invalidation tests.
3. Timeline region and frontend tests after contract integration; complete attribution and user instructions.
4. Run full brokered gates, UI verification and independent reviews; commit deliverable locally with a verified rollback path. Every step must name its test lifecycle and dependency boundaries in the plan.
