---
title: FL2VA prompt enhancement with timed guides
iteration: ca-03-fl2va-guide-enhancement
github_issue: "#8 — Add FL2VA prompt enhancement with timed guides"
base_commit: 91f1415933755e86d352670b17851b5b98dc8cd4
framework: python
delivery: mixed
planning_backend: inline
implementation_backend: inline
status: draft
---

# FL2VA prompt enhancement with timed guides

## GitHub Issue

[#8 — Add FL2VA prompt enhancement with timed guides](https://github.com/nibiru2010-sys/ComfyUI_MiniMax_H3_Extender/issues/8). This spec is written before formal review; user stop: no subagent, advisor, review dispatch, plan authoring, or implementation in this turn.

## Outcome and scope

A user opens either FL2VA test workflow, adds a brief and optional manual First/Last images and up to **three timed image guides per clip**. They can keep any guide Fixed, or let Prompt Enhancement (PE) choose it. In Review first they can Prepare, Regenerate one clip or all, see exact proposed guide frames and prompt, then approve both without a second online call. In Automatic, each new deliberate Run makes a fresh proposal and renders only on validated success. Off keeps current manual FL2VA. The reference controls must remain usable while PE is open; the review prompt must be comfortable to read without changing approval.

Support enhanced FL2VA in Full Batch only; manual First source only, no Continue Existing Video, no wired Prompt Pack, no active Latent Refine in FL2VA for this first delivery. A dormant Motion flag does not become a feature or a requirement in FL2VA: the FL2VA mode is routed independently; the flag must not accidentally select the Ref2VA Motion path. No first/last required: support First-only, Last-only, both, guides-only, and no imagery. Keep Ref2VA PE behavior except the approved common UX and typed/fail-closed response changes. No Ref2VA local slot redesign, hybrid guides, Motion On, automatic provider batching, Previous Clip handoff, model changes, or global seed-toggle expansion in this iteration. Existing per-clip seed policies remain. No inferred external image URL, user file path, credential, or raw provider response in UI, workflow, or reports.

## Evidence and premises

| ID | Evidence at baseline | Consequence / limit |
|---|---|---|
| P1 | [Timeline conversion](<../../../../../extender.py#L241-L254>): 24 fps, round seconds to frames, then align up to `17k+5`. Read-only inspection of the named example confirmed one integer length wired to the renderer, roster and schedule parser. | One authority for clip-local time; no new duration widget or independent rounding. |
| P2 | [FL2VA conditioning](<../../../../../fl2va_engine.py#L1247-L1338>) tokenizes the First/Last image list first, then adds timed guide latents without retokenization. [Guide normalization](<../../../../../extender.py#L3014-L3037>) and current frontend cap the list at three. | Guides are not `<Picture N>` references. Model execution seam exists; integrated PE+FL2VA not yet tested. |
| P3 | Local synthetic evaluation of the example's pure parser: 15 s → 362 frames; 4.75 and 11.00 s → indices 114 and 264. With 15.00 and 15.01 s it returned 360 and 360 with no warning despite the 17-frame gap. | Preserve the tested writing technique, not the example's silent fallback or clamping. |
| P4 | [FL2VA reuse branch](<../../../../../extender.py#L7033-L7120>) checks Previous dependencies but can reuse a computed plan before applying edited prompt/guide inputs. [Conditioning call](<../../../../../extender.py#L7162-L7199>) accepts both. | Add exact-input reuse provenance before that branch; keep legacy Off semantics for non-enhanced checkpoints. |
| P5 | [PE scope guard](<../../../../../extender.py#L5192-L5212>) rejects FL2VA; prior isolated ComfyUI 0.46.3/frontend 1.59.6 verified actual Ref2VA PE button→host behavior, not this feature. | Extend the existing prompt-only submission seam; prove FL2VA mode-specific laziness and click behavior before delivery. |
| P6 | [Response parser](<../../../../../prompt_enhancement.py#L1506-L1645>) rejects explicit refusals and some finish reasons but extracts JSON from prose. [Current panel and copy path](<../../../../../web/extender.js#L8292-L8306>) mark the proposal changed on copy-to-source; the panel body is absolutely positioned. | Strict result boundary, non-mutating clipboard copy, in-flow layout. No empirical minimum prompt length established. |

User reported the standalone FL2V method works visually. This spec does not assert that an Extender render was run or that a provider limit was measured. Project history is the merged `91f1415` baseline. Current installed service, user workflows, paid route and GPU are not to be changed/run by spec or automated verification.

## Timing and authoring contract

- Resolve `frame_count` **once** using the existing aligned FL2VA duration function, before building the PE request. `fps = 24`, zero-based clip-local `first_index = 0`, `last_index = frame_count − 1`; video playback length is `frame_count / fps`, last-frame time is `last_index / fps`. At 362 frames report 15.08 s playback and 15.04 s last-frame time. Use exact integer counts/indices internally, round only presentation. Do not expose sequence-global frames or assume post-export cuts/trim redefine the conditioning timeline.
- Ordered guide rows contain stable clip-local `guide_id`, image identity, `timing_mode=fixed|pe`, and the authored integer index. New guides on the supported enhanced path default to **PE chooses**; new guides in Off are Fixed. Missing timing mode on legacy rows means Fixed. Keep row order, legacy numeric indices and all old images. Assign missing guide IDs deterministically in legacy row order on load; never reuse a removed ID in the same clip. An accepted movable index is not written back to the authored index field by rendering. Switching a guide to Fixed pins its currently displayed **applied** frame if one exists for that guide and is valid; otherwise retain the authored index. Never silently pin a merely proposed frame. Off uses the authored indices only and says so; switching Off does not rewrite guide modes or indices.
- Fixed indices may use existing signed indexing (resolve negative against the aligned length); preserve the authored value and send the resolved integer. Enhanced movable indices must be in `1..frame_count−2`, strictly increasing in card order, at least 17 frames apart from adjacent guides, including fixed neighbors. For enhanced runs, fixed endpoints are valid only where no actual First/Last anchor occupies that frame, and fixed rows must also satisfy guide ordering and gap. The gap is guide-to-guide, not guide-to-endpoint. Feasibility check: scan the ordered rows, placing each movable row at its earliest legal index at least 17 after the previous row; a fixed row must be at or after that bound, and a movable row may never exceed the interior upper bound. A failed scan is infeasible; these provisional placements are never sent to conditioning as a substitute for a model result. Reject duplicate guide IDs, invalid fixed indices, contradictory order or an impossible schedule before credential access, provider request or rendering. Show clip and offending rows. Off retains existing legacy behavior.
- On the supported path, Prepare/Regenerate use the same resolved clip timing, attachment roster, guide rules and source fingerprint as Run. Attach only relevant still images for requested clips, deduplicate by content without losing distinct roles; one-clip Regenerate may get scene-wide **text** context without peers' pixels. Full prepare/Automatic preflight the union once against count and encoded-byte ceilings for the configured route, without silently dropping images, retrying, or splitting. Retain fixed server-side destination and existing credentials behavior.
- Roster declares actual First and Last picture ordinals in native attachment order, not hardcoded roles. Last-only uses the single available picture ordinal. Guides are identified separately by their stable IDs and fixed/choose status. No image roles invented for empty clips. The system guide remains editable, but server output grammar, reference map, fixed timings, and clip duration are authoritative. Do not import standalone workflow nodes or persist user-provided example text as a repository fixture.

## Response, approval, and render contract

1. **One response per enhancement action.** FL2VA success contains a version, `status: ok`, current request marker, and ordered entries with `clip_id`, `prompt`, and `guide_frames` mapping exactly the movable guide IDs to integer indices (`{}` if none). Fixed values are resolved locally, never accepted from the response. Reject booleans, floats, unknown/duplicate keys, extra/missing clips or guides, missing marker, surrounding prose, and bad tag or timestamp references. Render-facing text uses the established English FL2V fields: `integrated_multimodal_description`, `overall_soundscape`, `non_diegetic_music`; no standalone schedule block. Supply deterministic endpoint alignment text matching the actual anchors (none if neither); the model body marks each guide beat exactly once with a guide-ID placeholder, replaced by a timestamp derived from the validated index. A cut at a guide beat uses that same placeholder. Validate explicit cuts as increasing and interior; reject unresolved placeholders and undeclared picture tags or Subject/Video/Audio tags. Do not run a second LLM to compose or check it.
2. **Refusal outranks apparent success.** Prefer recognized structured provider refusal/filter signals or an explicit result `status: refused`. A short allowlist of anchored refusal phrases in a plain reply or at the start of an individual prompt entry also fails closed; ordinary dialogue or isolated words inside otherwise valid prompt text do not. Calibrate per-clip length on synthetic/known-good fixtures; length alone is never proof of refusal. Empty/malformed/truncated or out-of-contract results are invalid, and connectivity/configuration failures remain distinct. Preserve Ref2VA's existing success entry shape, but require complete structured success rather than extracting it from surrounding prose; do not impose FL2VA-specific fields on Ref2VA. Neither heuristics nor an echoed marker can guarantee recognition of disguised refusal inside a valid entry.
3. **Atomic review.** An accepted proposal binds clip IDs, final prompts, fully resolved guide schedules, coverage, and a fingerprint of mode, brief, system instructions/model, ordered clip identities, aligned timing, anchor images/roles, and fixed values/ownership. Hash and store locally, use a distinct/versioned FL2VA record so modes never share approval. Neither seeds nor validation alone rewrite a proposal. One-clip Regenerate replaces that entry atomically, retains still-current peers, and creates a new approval identity; if the proposal is globally stale, require Prepare rather than merging incompatible entries. Turning Validated on does not invalidate an otherwise current proposal; turning it off requires coverage or a new prepare. Old or cross-mode approvals are refused with zero provider/sampler calls. Render receives a copy of approved inputs without mutating authored prompts, guide rows or the saved workflow. Late results are discarded after edits, mode/project changes, or newer request IDs.
4. **No partial failure.** Review first Prepare, Regenerate, and failed/stale actions do not request render-only model/encoder/VAEs, sample, export, or alter render caches. A normal Review-first Queue without approval never renders; it can prepare/reuse the proposal and must not require the user to click Copy. Approve is enabled only for the active, complete, current proposal and submits once with no provider call. Automatic has no Prepare/Regenerate controls; one fresh guarded request per deliberate Run with nonempty eligible set, and no request for an empty set. A replayed admitted token cannot spend or render again after failure or supersession. A refusal or invalid result publishes nothing, leaves the prior record byte-identical and visible as **Previous proposal**, and blocks the renderer; no automatic retry or fallback. A complete currently accepted result is required before rendering. Keep existing front-end reservation and early-terminal protections.
5. **Cache correctness.** For enhanced unvalidated clips, resolve an exact render identity before computed hard reuse: applied prompt, First/Last identity/role, ordered guide IDs/images/resolved indices, aligned duration/FPS/size, effective seed and render settings that determine this comparison. Use the same effective values that reach conditioning; a timing-only change cannot reuse the old clip. Missing or incompatible enhanced provenance is a miss. Unchanged peer checkpoints may reuse individually; Validated hard skips remain and never silently unlock. On interruption, completed clips keep their matching cache/provenance; a deliberate resume uses the previously accepted effective inputs, not a hidden new enhancement request. If a valid already-approved resume snapshot cannot be recovered, require an explicit new Run/approval; never silently substitute another proposal. Off checks enhanced-marked clips against authored inputs before reuse, leaving ordinary legacy Off caching unchanged.

## Frontend

### Sketch Manifest and ai-nav inventory

The element list below is the ai-nav inventory. Use the UI Navigation Contract roles/verbs. `{clip}` and `{guide}` are stable IDs, not row indices. Existing unchanged controls keep their identifiers. The sketch is a draft annotation surface, not a runtime export.

```yaml
screens:
  - {id: extender, label: H3 Extender}
regions:
  - {region_id: canvas, parent_screen: extender, label: Generation size, granularity_note: Controls share one sizing mode}
  - {region_id: media, parent_screen: extender, label: Reference strip, granularity_note: Persistently reachable above PE}
  - {region_id: pe, parent_screen: extender, label: Prompt Enhancement, granularity_note: Common actions and live status}
  - {region_id: clip, parent_screen: extender, label: Clip review and guides, granularity_note: Per-clip review next to its own inputs}
elements:
  canvas:
    - {element_id: extender.resolution.mode, role: dropdown, verbs: [select_item]}
    - {element_id: extender.resolution.target-mp, role: text_field, verbs: [set_value]}
    - {element_id: extender.resolution.width, role: text_field, verbs: [set_value]}
    - {element_id: extender.resolution.height, role: text_field, verbs: [set_value]}
  media:
    - {element_id: 'extender.reference.{slot}.load', role: button, verbs: [click]}
    - {element_id: 'extender.reference.{slot}.remove', role: button, verbs: [click]}
  pe:
    - {element_id: extender.prompt-enhancement.panel, role: group, verbs: [expand, collapse]}
    - {element_id: extender.prompt-enhancement.mode, role: dropdown, verbs: [select_item]}
    - {element_id: extender.prompt-enhancement.prepare, role: button, verbs: [click]}
    - {element_id: extender.prompt-enhancement.regenerate-all, role: button, verbs: [click]}
    - {element_id: extender.prompt-enhancement.approve, role: button, verbs: [click]}
    - {element_id: extender.prompt-enhancement.status, role: status, verbs: []}
  clip:
    - {element_id: 'extender.clip.{clip}.guide.add', role: button, verbs: [click]}
    - {element_id: 'extender.clip.{clip}.guide.{guide}.image', role: button, verbs: [click]}
    - {element_id: 'extender.clip.{clip}.guide.{guide}.remove', role: button, verbs: [click]}
    - {element_id: 'extender.clip.{clip}.guide.{guide}.timing-mode', role: dropdown, verbs: [select_item]}
    - {element_id: 'extender.clip.{clip}.guide.{guide}.frame', role: text_field, verbs: [focus, set_value]}
    - {element_id: 'extender.clip.{clip}.guide.{guide}.timing-result', role: status, verbs: []}
    - {element_id: 'extender.clip.{clip}.enhanced-prompt', role: text_field, verbs: [focus, scroll]}
    - {element_id: 'extender.clip.{clip}.expand-prompt', role: button, verbs: [click]}
    - {element_id: 'extender.clip.{clip}.copy-text', role: button, verbs: [click]}
    - {element_id: 'extender.clip.{clip}.regenerate', role: button, verbs: [click]}
transitions:
  - {from: collapsed, to: open-in-flow, trigger: extender.prompt-enhancement.panel expand}
  - {from: idle-or-stale, to: preparing, trigger: extender.prompt-enhancement.prepare click}
  - {from: ready, to: preparing, trigger: extender.prompt-enhancement.regenerate-all click}
  - {from: ready, to: preparing, trigger: 'extender.clip.{clip}.regenerate click'}
  - {from: preparing, to: ready, trigger: current validated proposal}
  - {from: preparing, to: refused, trigger: recognized refusal}
  - {from: preparing, to: invalid-or-error, trigger: failed response or preflight}
  - {from: ready, to: generating, trigger: extender.prompt-enhancement.approve click}
  - {from: automatic-idle, to: preparing, trigger: normal Run}
  - {from: automatic-preparing, to: generating, trigger: current validated proposal}
  - {from: generating, to: applied-or-interrupted, trigger: backend terminal result}
  - {from: preparing-or-ready, to: stale, trigger: relevant edit or workflow/mode change}
  - {from: ready, to: ready, trigger: 'extender.clip.{clip}.copy-text click'}
```

### Excalidraw sketch

| Path | Depicts | Covers |
|---|---|---|
| [FL2VA review and timing](<fl2va-review.excalidraw>) | desktop review example, compact state, refusal and Automatic variants | canvas, media, pe, clip |

### BE↔FE contract and region order

1. **Canvas/media**: FE sends existing resolution mode, dimensions, MP and image configuration; BE returns resolved size/source. Auto shows **Target frame size (MP)** plus resolved dimensions and guide/fallback source; Manual shows Width × Height. No layout overlays or redefinition of sizing. Global strip stays above the enhancement panel wherever it is visible. In FL2VA the card's existing endpoint and guide controls are the corresponding editable image surfaces.
2. **PE panel**: FE→BE retains action scope, one-shot request ID, mode and approval identity. BE→FE returns correlated request ID, proposal identity, status, settings/validation reasons and coverage. Status text distinguishes **Enhancement refused · no video generated**, **Enhancement response incomplete or invalid · no video generated**, configuration or transport errors, and stale review. Retain previous good text on failure, explicitly labelled **Previous proposal** and not approvable. No expansion that obscures another control. Disable actions while in flight and explain why, without stealing focus. Automatic hides Manual actions; Off hides proposal controls, not authored inputs.
3. **Clip cards**, depend on PE status and media: FE→BE sends stable guide ID, image descriptor, mode and authored frame index. BE→FE sends clip ID, aligned frame count, FPS, status, final prompt and each guide's resolved frame/time and whether Fixed, Proposed or Applied. Display e.g. **Guide 2 · PE chooses · Proposed frame 264 (11.00 s)**. Read-only full text is selectable and vertically resizable; Expand/Collapse offers keyboard access. Preserve per-card height, scroll and focus across repaints; responsive cards may scroll without covering adjacent controls. **Copy text** uses the clipboard only and does not touch authored text, cache, or approval. Report clipboard failure without disabling Approve.

## Acceptance and test migration

| ID | Acceptance and evidence |
|---|---|
| A1 | Two differently sized clips, including 15 s → 362 frames at 24 fps, prove request roster, last-frame timestamp, review display and conditioner use one aligned integer authority. First/Last permutations, guides-only, zero guides, and no-image text requests preserve exact supported tags. |
| A2 | Fixed and movable guides mixed: legacy fixed project load and save round-trip; exact frame integers reach conditioning; duplicate/invalid/missing IDs, bool/float frames, late collisions (360/360), impossible ranges at short durations, and forged Fixed fields reject before sampling. Local infeasibility sends zero online requests. |
| A3 | Review first real browser click: Prepare → view frame and full prompt → Expand/Copy → Approve. One fake provider call for Prepare, zero for Approve; no render-only dependency in Prepare. Regenerate one keeps peer bytes and invalidates old approval; per-clip/all actions no sample. Asset replacement and an early completion/late response cannot publish stale results. |
| A4 | Automatic fresh Run gives one fake request and only starts fake sampling after accepted full result. Recognized refusal even with valid-looking marker, anchored refusal, invalid output, incomplete entry, timeout and replay are zero renders, no replacement record; UI distinguishes refusal and invalid, and no raw response is exposed. A short legitimate structured fixture is not misclassified as refusal. |
| A5 | Same prompt + changed frame, changed guide pixels only and changed effective seed each invalidate the intended computed clip. Unchanged peers, Validated locks, completed interrupted clips, resume and Off-after-enhanced cases exercise new and legacy cache paths without a stale reuse. |
| A6 | At wide and narrow viewports with PE open the reference Load/Replace/Remove affordances remain hit-testable; read resize/expand/copy do not move focus unpredictably or alter approval. Verify Automatic/Review first workflows open in authored modes and use the expected visible size and timing labels. |
| A7 | With synthetic no-weight host and fake transport, approved prompt/indices reach a fake conditioning boundary unchanged; supported graph imports and runs at that boundary, unsupported modes fail harmlessly. Compare against the known-good example's timing outputs. Visual output parity on real weights is not claimed by these checks and is a separate user acceptance run. |

Test lifecycle: retain host/renderer, seed, reference and lifecycle suites. Replace only superseded expectations for always-refuse-FL2VA, accepting prose-wrapped success, overlay, or Copy-to-source invalidation; name actual items and equal-or-stronger successors in the plan. Add parser, timing feasibility, legacy load, provenance, browser geometry and end-to-end host tests. No quarantine, exclusions or test disabling. First establish clean baseline via broker; final use fast-default and governed VerySlow Python, full tracked Node suites, compile/syntax, and isolated GUI checks. Fake transport and fake sampler only; no paid calls, GPU, weights, or user content in fixtures. Test artifacts: two synthetic workflow templates (Review first and Automatic) with no private content and one stand-in based host run; no deployment in this stage.

## Alternatives and implementation order

Retaining the standalone seconds footer minimizes migration but permits rounding/fallback divergence. A second LLM pass simplifies frozen schedules but incurs another call and failure boundary. The chosen one-pass integer schedule keeps authoring coherent and makes renderer inputs independently verifiable. Use the existing prompt-only host seam, not a new public endpoint. Do not generalize the FL2VA plan to arbitrary guided models.

After spec approval, do the mechanism challenge and formal review before planning. Design the common response/timing contract first. Then implement frontend in-flow/readability fixes in parallel with pure schedule/refusal validation behind that contract; sequence FL2VA renderer and provenance integration after the pure contract, then ROI-specific isolated browser acceptance and gate. Ref2VA picture changes may be planned in a separate iteration but do not start or merge there from this task. A roadmap is proposed, not recorded by this stage.
