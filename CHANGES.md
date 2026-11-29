# Changes in this fork

This repository is a fork of **ComfyUI MiniMax H3 Extender**
(upstream: <https://github.com/tritant/ComfyUI_MiniMax_H3_Extender>), based on
upstream version 3.1.2. This file records what the fork changes relative to that
upstream source, as a modification notice for readers and for anyone
redistributing the pack.

Upstream attribution and notices are kept as they are:

- `LICENSE` is unchanged.
- `THIRD_PARTY_NOTICE.md` is unchanged and still names the third-party projects
  whose logic or models this pack uses, together with their own terms.
- Copyright of the original code remains with its upstream authors.

This file only describes the change. It does not re-license anything, and it
makes no claim about the license of the pack as a whole: several parts of the
pack are adapted from third-party projects under their own terms, and those
terms are stated in `THIRD_PARTY_NOTICE.md`, not here.

The only feature-level change is optional **prompt enhancement**. Everything
below is either that feature, the tests for it, or a small test-harness
prerequisite.

## Modified upstream files

| File | What changed |
|---|---|
| `extender.py` | Appends the optional enhancement inputs (`enhancement_mode`, `scene_brief`, `enhancement_system_prompt`, `enhancement_model`, `enhancement_refresh`, `enhancement_approval`) after every pre-existing optional socket and before `**kwargs`, so no saved socket or widget index moves. Adds the supported-combination gate, the shared scene resolution and enabled-mode media preflight, the proposal lifecycle over the bounded record, the silent blocked prepare/stale results and the handoff into the independent renderer. Off never touches the key, the network or the proposal record. The renderer's Off loop was refactored for equivalent behaviour: its per-clip mixed-reference accounting now uses the same shared helper as the enabled-mode preflight, and only checkpoints that carry the `enhanced` marker are re-gated by provenance — a legacy unmarked checkpoint keeps the original hard reuse. |
| `ref2va_independent.py` | Adds the shared per-clip effective-slot resolver, the common media accounting with the enabled-mode preflight, the read-only card-derived standalone-audio plan, the versioned per-clip render provenance (including the effective audio content identity), the computed-reuse gate and the provenance recording. `run()` gains applied-prompt overrides that are used for conditioning only and never overwrite card text, plus an option to accept already-resolved shared references. |
| `web/extender.js` | Adds the collapsed prompt-enhancement region inside the existing timeline DOM widget: mode control, shared brief, online disclosure, read-only prompt preview, Refresh, Approve and generate, and the status lifecycle — including settling an in-flight pass when ComfyUI reports an execution error or an interrupt. It builds no second editor or dialog and never rewrites a card prompt. |
| `README.md` | Adds the prompt-enhancement section and one `## Features` bullet. Documentation only. |
| `tests/test_project_autosave.py` | Test-only prerequisite, unrelated to prompt enhancement: updates existing autosave tests for stable widget names and the shared finisher. |

## New files

| File | Purpose |
|---|---|
| `prompt_enhancement.py` | The prompt-enhancement contract and provider adapter. Python standard library only, import-clean, no ComfyUI/torch access: mode vocabulary, typed errors, scene/request and proposal data model, base fingerprint, per-component digests, coverage/identity, approval comparison, the bounded atomic proposal record store, one fixed-destination HTTPS request with a bounded size and timeout and no retry, strict response and tag validation, and the execution-copy prompt helper. |
| `tests/test_prompt_enhancement.py` | Contract, provider-adapter, response-validation and record-store suite. |
| `tests/test_prompt_enhancement_render.py` | Renderer suite: slot resolution, media accounting, audio plan, provenance digest, computed-reuse gate and the `run()` render seam. |
| `tests/test_prompt_enhancement_flow.py` | Node-orchestration suite: mode gate, proposal lifecycle, blocked prepare/stale results and the renderer handoff. |
| `tests/prompt-enhancement.test.mjs` | Frontend suite for the timeline region. |
| `pytest.ini` | Test-harness prerequisite, not part of the feature: declares `testpaths = tests` and `addopts = --confcutdir=tests` so the standalone suite collects outside a ComfyUI host instead of importing the pack's root `__init__.py`. |
| `CHANGES.md` | This file. |

Fork-internal working records under `.harness/` are repository-only. They are
not part of the installed pack and add no runtime behavior.

## Explicit non-changes

- **No version bump.** `pyproject.toml` still declares `version = "3.1.2"` and
  `extender.py` still declares `BUILD = "minimax-h3-extender-v3.1.2-RelayVSR"`.
  Versioning is a release decision, not part of this change.
- **No new dependency.** `prompt_enhancement.py` imports the Python standard
  library only, and `requirements.txt` is unchanged.
- **No core ComfyUI edit.**
- **No socket or widget-order change.** The node's existing inputs keep their
  positions (the new inputs are appended after every pre-existing optional
  socket) and `RETURN_TYPES` / `RETURN_NAMES` are unchanged.
- **No Final Decode change.**
- **`LICENSE` and `THIRD_PARTY_NOTICE.md` are unchanged.**

## Known limitation: reference-video identity is sampled, not complete

A shared reference **video** participates in render provenance through a
structural plus sampled-frame signature — shape, dtype, frame count and the
bytes of the first, middle and last frame (`ref2va_independent.py`
`shared_video_signature`) — rather than a full-content digest, because a full
digest over up to 362 reference frames (`extender.py` `MAX_REF_VIDEO_FRAMES =
362`) is prohibitive.

Fully content-addressed instead: a clip-local video override, and every audio
input via `effective_audio_identity` (versioned header of dtype, shape and
sample rate, followed by the raw samples).

Consequence: a checkpoint whose video signature cannot be produced is refused
for reuse rather than assumed equal, so an unreadable reference video costs a
re-render instead of silently reusing an unrelated checkpoint.

## Deferred soft constraint: Review-first Prepare still resolves the model loader

`MiniMaxH3Extender.check_lazy_status` is unchanged, so it resolves the lazy
Ref2VA `model` input for every mode. A Review-first **Prepare** therefore still
makes ComfyUI resolve — and potentially load — the ~23 GB H3 checkpoint before
the node runs and blocks.

This is a cost/latency note, not a correctness claim. Prepare still samples
nothing, exports nothing and returns silent blocked outputs, so the binding
requirement (no sampling and no video export on prepare) holds.

**Superseded for the prompt-only action path only — see "Changes for CA-02"
below.** A `prepare` or `regenerate` carrier now returns no lazy inputs at all,
so that pass resolves neither the model nor the eleven render-only inputs. An
ordinary Review-first Queue that carries no approval is unchanged and still
resolves them exactly as written above.

## Changes for CA-02 — immediate prompt regeneration

CA-02 turns prompt enhancement from a Queue-driven lifecycle into an immediate
prompt-only action family with per-clip review, and makes the seed part of a
clip's render identity explicit. The CA-01 rows above are not rewritten; the
"only feature-level change is prompt enhancement" framing above describes CA-01
only, and where a CA-01 statement is narrowed, this section says so.

### Modified upstream files

| File | What changed |
|---|---|
| `extender.py` | `check_lazy_status` now reads the one-shot carrier and returns no lazy inputs for a `prepare`/`regenerate` action, so a prompt-only pass resolves nothing; the eleven render-only inputs (`clip`, `vae`, `audio_vae`, `sigmas`, `ref_video_fps_1..3`, `ref_video_audio_1..3`, `continue_existing_video`) became lazy for that reason, and an ordinary run still requests each one exactly when it is linked-but-unresolved. `_extend_enhanced` gates on the supported combination before any record or credential read, refuses Latent Refine with a linked `continue_existing_video` on the prompt side (a prompt-only pass never reaches the render-side guard), parses the closed carrier once, and refuses a token-less Automatic submission instead of answering it from the stored proposal. `_resolve_enhancement_execution` carries the Manual prompt-only transaction (prepare, regenerate one, regenerate all) with compare-and-swap publication, the Automatic admitted-run identity with one fresh full request per distinct token, the approval render path with no provider call, and explicit provider truncation/refusal handling. `enhancement_request_id` travels in the read-only UI payload so the client can reject a late or foreign delivery. Appends the `bulk_randomize_seeds` widget after every pre-existing optional entry (one trailing widgets value; no legacy position moves) and passes it to the render entries. |
| `prompt_enhancement.py` | Adds the closed carrier grammar (`parse_carrier`: empty, proposal identity, `auto` token, `prepare`/`regenerate` with scope and nonce) whose malformed or unrecognised shapes raise a bounded `ConfigurationError("carrier", ...)` without echoing the value; the prompt-only action plan (`action_plan`: prepare completes coverage by reuse/supplement/full, regenerate all requests the eligible set, regenerate one replaces a single covered entry and refuses an uncovered or validated clip); `replace_entry`; the compare-and-swap `publish_proposal` (`expected_identity`, writes nothing on a mismatch); and explicit `finish_reason`/`refusal` rejection (`TRUNCATING_FINISH_REASONS`) so an explicitly truncated or refused completion is never presented as full text. |
| `ref2va_independent.py` | Render provenance moves to version 2: the digest now includes the applied sampler seed, so a computed checkpoint can only be reused for the seed it was rendered with. `computed_reuse_decision` gains the bulk-randomize rule — a legacy checkpoint that records no provenance is refused when a fresh seed was asked for, and still hard-reused when it was not — and `bulk_randomize_seeds` reaches the independent renderer, which is the MOTION: OFF chain. |
| `web/extender.js` | Submits a prompt-only action as the frontend's own serialized API copy with the pack-private sink as the sole `partial_execution_targets` entry and the carrier written into that copy only (never into a saved graph or a later submission), gated on the host's `api.clientId`. Tracks each pass by prompt id with `executed`-frame and request-identity correlation plus `/history/{prompt_id}` reconciliation, so a dropped frame or a reconnect still settles once. Rebuilds the region and adds the per-card review surface (full text, Proposed / Applied / Out of date, `Regenerate this clip`, `Copy to clip prompt`), removes the refresh counter and the display cap, adds the workflow-scoped `Randomize clip seeds` control and the rule that only a clip that actually sampled keeps a new seed (a prompt-only action never reaches the advance, an approval or a resumed run skips it, and a failure or an interrupt restores the admission snapshot for the clips the execution never sampled), mints the Automatic token in `beforeQueued` and clears the carrier in `afterQueued`, and projects the linked `LLMModelPicker` model into the read-only indicator. |
| `__init__.py` | Registers the pack-private sink node's class and display-name mappings. |
| `README.md` | Adds the prompt-regeneration section and one `## Features` bullet, and corrects the statements that the immediate action family and the card review superseded. |
| `CHANGES.md` | This section. |

### New files

| File | Purpose |
|---|---|
| `h3_prompt_sink.py` | The pack-private `MiniMaxH3PromptSink` output node: one socket-only `state` input linked to the Extender's `status` output, no outputs, no widget, no side effect, `DEV_ONLY` so it stays out of the add-node menu. It exists only in a submitted API prompt, which is what lets the host admit a prompt-only pass without resolving a render-only input. |
| `Workflow/H3 PE test 1 - review first.json` | Sanitized example graph in Review first: linked picker, native LoRA stack with one placeholder row, one clip with an empty prompt, no references, no audio, one usage `Note`. |
| `Workflow/H3 PE test 2 - automatic.json` | The same graph in Automatic; the two files differ only in the enhancement mode and their note text. |
| `tests/test_h3_prompt_composition.py` | Offline suite for the prompt-only host seam: the sink contract and registration, the client-shaped API copy, the non-action resolution of the eleven lazy inputs, and the `INPUT_TYPES` order with the one appended widget. |
| `tests/test_prompt_regeneration_flow.py` | Offline suite for the node transaction: carrier refusals before any credential or record read, the Manual prompt-only transaction with compare-and-swap publication, the Automatic admitted-run identity and the token-less refusal, the lazy skip set with its positive control, and the no-write-back property. |
| `tests/prompt-regeneration-lifecycle.test.mjs` | Frontend suite for the prompt-only submission and its in-flight lifecycle (client-id gate, correlation, release exactly once, `/history` reconciliation, card review surface, seed control) in a stubbed DOM and host. |
| `tests/test_h3_test_workflows.py` | Structural oracle for the two example graphs: node inventory, picker wiring, LoRA row shape, extender widget order, blank prompts/media, sanitization, link integrity. |
| `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/plans/` | The implementation plan set for this iteration (fork-internal, not part of the installed pack). |
| `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/host-composition/` | Versioned installed-host composition record (`.md` + `.json`) and the probe driver that produces it. |
| `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/live-evidence/` | Versioned live records: `frontend-live-evidence.md` + `.json` (both example graphs on an isolated pinned host) and `tokenizer-tail-check.md` + `.json` (the 8,000-character prompt tail tokenizes intact). |

The existing test files were extended in the same change
(`tests/test_prompt_enhancement.py`, `tests/test_prompt_enhancement_flow.py`,
`tests/test_prompt_enhancement_render.py`, `tests/prompt-enhancement.test.mjs`,
`tests/batch-seeds.test.mjs`); no test asserts prompt quality.

### Superseded statements, narrowed (R1-N2)

- The CA-01 deferred soft constraint above ("Review-first Prepare still resolves
  the model loader") is superseded **for the prompt-only action path only**. A
  `prepare` or `regenerate` submission requests none of the render-only inputs
  and neither model input, so it loads nothing. An ordinary Review-first Queue
  that carries no approval is the ordinary cacheable submission and still
  resolves them exactly as before, so the old statement is not superseded
  outright.
- The spec's Test-Migration `Replace` for Automatic reuse is applied: a
  token-less Automatic submission no longer reuses the stored proposal. Every
  deliberate Automatic Run requests a fresh proposal, and a submission that
  carries no token is refused as a configuration error.
- The visible Refresh control is gone. `enhancement_refresh` stays a native,
  hidden, constant input so every existing proposal record and saved workflow
  keeps its fingerprint; a fresh proposal is now requested by an explicit
  action.

### Explicit non-changes

- **No version bump.** `pyproject.toml` still declares `version = "3.1.2"` and
  `extender.py` still declares `BUILD = "minimax-h3-extender-v3.1.2-RelayVSR"`.
- **No new dependency.** `requirements.txt` is unchanged and the new code imports
  the Python standard library and `node:` builtins only.
- **No core ComfyUI edit.**
- **No second provider path or endpoint.** One fixed destination, one credential
  variable, no base-URL input, and the picker's `base_url` output stays unused.
- **No change to Motion On support.** Its chain and its cache rules are
  untouched, and the new bulk seed override is disabled there.
- **No widget-position change** beyond the one appended trailing
  `bulk_randomize_seeds` widget; `RETURN_TYPES` / `RETURN_NAMES` are unchanged
  and the sink is not part of any saved workflow.
- **`LICENSE` and `THIRD_PARTY_NOTICE.md` are unchanged.**

### Known limitations (CA-02)

- **Version-2 provenance re-renders previously enhanced clips once.** A clip
  whose stored checkpoint was written under provenance version 1 cannot match
  the current digest, so it is re-rendered once and then reused normally. After
  that, a deliberate new generation re-renders the unvalidated clips whose seed
  policy advances them — that is the policy, not an upgrade cost — while an
  approval or a resumed run re-renders only the clip whose own prompt,
  references or seed changed.
- **The prompt-only pass has a documented cache cost.** A prompt-only
  submission can replace the Extender's cache entry for the ordinary Queue, so
  the next identical Queue may re-execute the Extender and what it had computed
  downstream. The recorded host composition shows this for the classic cache and
  a smaller default-cache cost (D-1 in
  `reports/host-composition/host-composition-record.md`): with the default
  RAM-pressure cache the retained entry was reused instead. The cost is stated
  as cache-mode dependent, and it spends no enhancement request because the
  proposal is still current.
- **The seed-aware reuse gate governs the independent Ref2VA renderer only.**
  The Motion-Context-on chain keeps its existing cache rules, and the bulk seed
  control is disabled, with guidance, on MODE: FL2VA and MOTION: ON.
- **The client cannot settle a host that never finishes and never fails.** The
  in-flight record is released by a matching `executed` frame, an execution
  error, an interrupt, a terminal success without a payload, the prompt leaving
  the queue, and the `/history/{prompt_id}` reconciliation read (on queue exit
  and on reconnect), each exactly once. No client-side timeout was added, and
  none is claimed.
- **The live-evidence records are pinned.** They were captured at worktree
  commit `254f154` against ComfyUI `0.46.3` with frontend `1.59.6`, and are
  invalidated by a change to any of the dependency hashes they list. The one
  observation they raised (O1: the linked-model indicator mirrored the empty
  native widget) was fixed afterwards in `303dc2c` (`web/extender.js` and
  `tests/prompt-enhancement.test.mjs`), so the frontend hash in that record
  predates the fix.

## Changes for CA-03 — FL2VA prompt enhancement with timed guides

CA-03 extends the same optional prompt-enhancement feature to **FL2VA** with
**timed image guides**. One provider pass now returns both the per-clip prompt
text and the integer index of every guide marked **PE chooses**, and the
renderer consumes exactly the integers the review displayed. The CA-01/CA-02
sections above are not rewritten; the "only feature-level change is prompt
enhancement" framing describes CA-01, and where an earlier statement is
narrowed or superseded, this section says so.

**FL2VA is admitted.** The earlier "FL2VA is always refused" rule is superseded
for prompt enhancement: FL2VA is now a supported surface, on its own narrower
conditions (below). Ref2VA keeps its behaviour except the approved common UX and
the fail-closed response changes.

### Modified upstream files

| File | What changed |
|---|---|
| `extender.py` | `_enhancement_scope_error` now **admits FL2VA** and refuses its five unsupported inputs in a fixed order — Previous-clip First source, Continue Existing Video, a connected Prompt Pack, active Latent Refine, a non-`full_batch` run mode — with a dormant `motion_context` inert; Off and the Ref2VA gate keep their existing sets and order. An admitted FL2VA action dispatches through the FL2VA renderer with the approved prompts and applied guide indices, selects the FL2VA manifest and `make_fl2va_conditioning`, derives `fl2va_model` from `kwargs`, and never invokes the Ref2VA renderer or the Ref2VA Motion path. Adds the FL2VA record head (revision-bound approval token, terminal-admission ledger, resumable snapshot), the provenance-gated computed-reuse decision, the legacy/modern guide-row parsing (strict modern validation on the raw persisted values, deterministic legacy `guide_id` backfill, Fixed pinning from the authoritative applied frame only) and the applied-frame commit on store and on exact-match reuse. The added FL2VA inputs keep every pre-existing socket and widget at its position; `RETURN_TYPES` / `RETURN_NAMES` are unchanged. |
| `prompt_enhancement.py` | Adds `RequestClip.frame_count` and `.guides`, the frozen `GuideRow`/`FL2VAEntry` value types, `FL2VA_SCHEMA_ID = "fl2va-enhancement/1"` and its closed answer grammar, the exact-one-object parser (the prose-scanning parse is retired for both modes), the fixed refusal → truncation → structural-invalidity precedence, the cue grammar and the merged Fixed+movable schedule validation (17-frame minimum gap, interior `1..frame_count−2` bounds, ascending card order, feasibility scan), the request manifest with the aligned integer timing rails and guide terms, the FL2VA input fingerprint, the FL2VA record head and snapshot, and the bounded carrier extension (the typed `revision`/`fingerprint` pair and the `resume` kind). The Ref2VA proposal store, request shape and carrier keep their previous shape. |
| `fl2va_engine.py` | Adds the versioned descriptor ``provenance`` member (`off`/`enhanced`/`legacy`/`unknown`), the one-time idempotent legacy migration (one atomic manifest write, a manifest-level marker, and a later provenance-less descriptor classified `unknown` — a miss, never legacy) and the ``guide_frames`` applied-frame member, committed in the same atomic write as the segment: no path writes a segment without its provenance, and no path writes applied frames without the descriptor that conditions on them. |
| `web/extender.js` | Puts the prompt-enhancement region **in flow** (no absolute overlay) and gives the guide strip its timing surface: `+ Add Guide`, replace-in-place, remove, the **Fixed / PE chooses** ownership toggle and the authored frame field. Renders the closed FL2VA plan vocabulary — refusal, incomplete/invalid, stale, Previous (visible, labelled, never approvable), interrupted and Resume — the review labels (Proposed / Applied / Previous / Out of date), the full read-only prompt, the clipboard-only Copy, the memory-only revision/approval-token record, and the working-state declaration on the existing internal `/h3_extender/enhancement/state` route (zero provider calls; the queue carrier is never used for it). |
| `README.md` | Adds the FL2VA prompt-enhancement-with-timed-guides section before the existing prompt-enhancement section, and one `## Features` bullet. Documentation only. |
| `CHANGES.md` | This section. |

The existing test files were extended too (they are test-only, not production):
`tests/test_prompt_enhancement.py`, `tests/test_prompt_enhancement_flow.py`,
`tests/test_prompt_enhancement_render.py`,
`tests/test_prompt_regeneration_flow.py`,
`tests/prompt-enhancement.test.mjs` and `tests/test_h3_test_workflows.py`. No
test asserts prompt quality.

### New files

| File | Purpose |
|---|---|
| `Workflow/H3 FL2VA PE test 1 - review first.json` | Sanitized FL2VA example graph in Review first: `generation_mode=fl2va`, `enhancement_mode=review_first`, `motion_context=false`, `run_mode=full_batch`, refinement off, the `enhancement_model` picker link, the `fl2va_model` input wired through the native LoRA stack (one placeholder row), the Final Decode / AV preview chain, two clips with empty prompts and the empty modern guide container (`guide_schema: 2`, `guides: []`), and one usage `Note`. No private path, prompt, media or credential. |
| `Workflow/H3 FL2VA PE test 2 - automatic.json` | The same graph in Automatic; the two files differ only in `enhancement_mode` and the note text. |
| `tests/fl2va_fixtures.py` | Synthetic FL2VA fixture library (durations 15/8/4.75/11 s with their aligned frame counts, First/Last/guide roles, duplicate-content cases, the rejected 15.00/15.01 boundary pair). No weights, GPU, provider or user media. |
| `tests/fl2va_host_standin.py` | The no-weight stand-in host for the offline composition lane: fake loader/conditioner/sampler and fake transport, with recorded calls and no real process. |
| `tests/test_fl2va_fixtures.py` | Fixture oracles (expected pairs 15 s → 362 frames, 8 s → 192, guide indices 114/131/132/264). |
| `tests/test_fl2va_schedule_validation.py` | Cue grammar and merged-schedule oracles: ordering, 17-frame gap, interior bounds, First/Last collisions, duplicate ids, local infeasibility sending zero requests. |
| `tests/test_fl2va_record_head.py` | Carrier grammar (the bounded typed pair and `resume`), FL2VA answer grammar, record head and the action plan's reuse/supplement/full/replace counters. |
| `tests/test_fl2va_guide_rows.py` | Legacy-vs-modern guide-row discrimination and the strict modern validation; authored/proposed/applied kept distinct and the Fixed pin taken only from the applied frame. |
| `tests/test_fl2va_approval_admission.py` | Revision-bound approval admission, the terminal ledger, the resume snapshot binding/revocation/one-shot matrix and the bounded refusal/stale payloads. |
| `tests/browser-lane/fl2va_browser_lane.mjs`, `tests/browser-lane/fl2va_host_shim.mjs`, `tests/browser-lane/fl2va-browser-lane.test.mjs` | The isolated browser lane (13): a throwaway profile, a local stand-in host, the geometry hit tests and the Automatic state closure. |
| `tests/fl2va_a3_host.py`, `tests/browser-lane/fl2va_a3_lane.mjs`, `tests/browser-lane/fl2va-a3-lane.test.mjs` | The A3 offline composition lane (16): one real Review-first sequence end to end against the fake transport and sampler, with provider-call, publication, admission and status counters. |

Fork-internal working records under `.harness/` are repository-only. They are
not part of the installed pack and add no runtime behaviour.

### The FL2VA enablement supersedes "FL2VA is always refused"

`_enhancement_scope_error` previously refused every enabled mode on FL2VA. It
now returns `None` for FL2VA on the supported surface and raises a named
configuration error for the five unsupported inputs, before any credential read,
record read, request build or sample. The other Ref2VA rows (MOTION: ON,
`clip_by_clip`, Prompt Pack) and the Off no-op are unchanged. The test migration
scopes `SCOPE_CASES` per consumer instead of dropping the FL2VA tuple: the two
refusal-expectation tests stop receiving the FL2VA refusal row, while an explicit
Off+FL2VA case continues to assert `_enhancement_scope_error(...) is None`.

### The bounded carrier extension

The one-shot `enhancement_approval` carrier gains exactly two bounded things:
the typed `revision`/`fingerprint` pair (both or neither; a partial pair or a
wrong-typed member is the unchanged `ConfigurationError("carrier", …)` with a
message that never echoes the value) and the `resume` kind
(`{kind, snapshot, revision, fingerprint}`, canonical 64-hex snapshot). The
`approval` shape stays a naked digest, because its binding lives inside the
opaque token. **Delivered additively:** `CARRIER_KINDS` keeps its exact value
(`("prepare", "regenerate", "auto")`) and the Resume kind is published as
`FL2VA_CARRIER_KINDS = CARRIER_KINDS + ("resume",)`, so the original constant's
pin needed no change. This is narrower than the spec's M2 wording ("`CARRIER_KINDS`
gains `resume`"): it is the same bounded acceptance, with the older pin intact.

### Provenance migration and the applied-frame commit

The FL2VA computed-reuse branch is gated by a versioned per-clip digest over the
inputs that actually reach conditioning and sampling (final text, role-bound
asset content, ordered guide ids/images/resolved indices, aligned
`frame_count`/fps/size, effective seed, effective LoRAs and sigmas). Descriptor
provenance is a closed four-class set:

- `legacy` — stamped positively by the one-time migration, never inferred from a
  missing field; Off keeps its previous computed reuse for it.
- `off` — an ordinary new Off render; Off reuses only on an exact authored-input
  match.
- `enhanced` — reuses only on an exact digest match; a mismatch, including a
  timing-only change, is a miss.
- `unknown` — no provenance after the migration marker, or unreadable/unsupported
  provenance. **A miss in both paths**, kept as a generation record and replaced
  by the next render. A damaged enhanced write can therefore never look legacy.

`ensure_provenance_migration` reads the owner's manifest, is a read-only no-op
once the marker is recorded, and otherwise stamps every provenance-less
descriptor and records the manifest marker in **one** atomic write. The resolved
integer actually conditioned on, plus the guide image identity, is committed as
``desc["guide_frames"]`` in the same atomic write as the segment (new store) or
by the exact-match reuse commit — never by approval and never from the review
display.

### The six test dispositions (one amend disposition with two expectations, five replacements)

Six dispositions change an earlier expectation; each carries a named successor.
Both mechanical amends were blocked on the D-1a spec correction and the plan's
re-binding to the corrected spec hash, and both are now landed.

| Disposition | Earlier expectation | Successor / delivered shape |
|---|---|---|
| Amend (mechanical, two expectations: M1 + M2) | M1: `tests/test_prompt_enhancement.py::test_data_model_is_frozen_with_the_contract_fields` (`:229`) expected the frozen `dataclasses.fields` tuples without the FL2VA members. M2: `tests/test_prompt_enhancement.py::test_published_constants_match_the_contract` (`:176`) pinned the carrier kind set. | M1 landed in place: `RequestClip` gains `frame_count`/`guides` and `SceneRequest` gains `schema_id`/`request_id`; the successor `test_fl2va_contract_fields_are_frozen_and_complete` (`tests/test_prompt_enhancement.py:3284`) pins the new field set and order independently and asserts the new value types are frozen. M2 landed additively: the original `CARRIER_KINDS` pin is unchanged and `FL2VA_CARRIER_KINDS` carries the Resume kind; successors `test_carrier_accepts_the_bounded_typed_pair_on_manual_and_automatic` and `test_carrier_refuses_partial_unknown_and_wrong_typed_members` (`tests/test_fl2va_record_head.py:872`, `:952`) plus `test_the_resume_carrier_shape_is_bounded` (`tests/test_fl2va_approval_admission.py:519`). |
| Replace | `SCOPE_CASES` and its consumers (`tests/test_prompt_enhancement_flow.py:841/857`, `tests/test_prompt_regeneration_flow.py:2058`) expected FL2VA to be refused | the tuple is scoped per consumer; `test_scope_error_is_none_for_off_with_fl2va` (`tests/test_prompt_enhancement_flow.py:868`) keeps the explicit Off+FL2VA case; the positive dispatch is proven by `test_fl2va_dispatch_uses_fl2va_renderer_with_dormant_motion` and the unsupported cases by `test_unsupported_fl2va_inputs_spend_nothing` |
| Replace | the prose-extraction and first-balanced-object parsing cases | exact-one-object parsing; successors `test_parse_keeps_envelope_one_fence_and_text_blocks` (`:2426`) and `test_strict_parse_rejects_prose_wrapped_and_two_objects` (`:2459`) |
| Replace | Copy-to-source in `tests/prompt-enhancement.test.mjs:1119–1167` | clipboard-only Copy with no authored-text, cache, approval or head mutation; the delivered successor is the clipboard block inside `Proposed, Applied and Out of date land on exactly the clips they describe` (`tests/prompt-enhancement.test.mjs:1240`, clipboard assertions at `:1259–1271`), which keeps the unchanged prompts, reports the clipboard result, leaves Approve enabled and changes no label |
| Replace | the absolute-overlay panel in `tests/prompt-enhancement.test.mjs:1617–1651` | in-flow layout; the delivered successor is `the PE region is in flow, the cards keep their scroll region and prompt state survives` (`tests/prompt-enhancement.test.mjs:1741`), with the scroll/selection persistence assertions carried in the same test and the geometry hit tests added by the isolated browser lane (step 13) |

The closed-shape / unexpected-member carrier assertions are the fifth semantic
replacement: the bounded FL2VA pair and the `resume` kind are accepted, while the
unknown-member and never-echo refusals are kept.

### Explicit non-changes

- **No `PROJECT_FORMAT_VERSION` bump.** It stays `4` with
  `PROJECT_SUPPORTED_VERSIONS = {1, 2, 3, 4}`; `guide_schema: 2` is the only new
  per-clip member and there is no project migration to write or undo.
  Compatibility is one-directional: this build reads every legacy project, but a
  pre-iteration build ignores the member and may rewrite the rows as legacy.
- **No new dependency.** `requirements.txt` is unchanged; the new code imports
  the Python standard library and `node:` builtins only.
- **No new public endpoint.** The working-state declaration uses the existing
  internal `/h3_extender` state route; the queue submission carrier is still the
  only place a provider request originates.
- **No Ref2VA behaviour change beyond prose tolerance in the shared parser.**
  Ref2VA keeps its request shape, its proposal record, its carrier values, its
  action plan and its renderer; the shared parser's only Ref2VA-visible change is
  that prose around the answer object is no longer tolerated (exact one object).
- **No Motion-On change for Ref2VA.** MOTION: ON stays refused for Ref2VA prompt
  enhancement exactly as before; the dormant Motion flag is inert only on the
  FL2VA path.
- **`LICENSE` and `THIRD_PARTY_NOTICE.md` are unchanged.**

### Known limitations (CA-03)

- **Downgrading a modern project is unsupported.** A pre-iteration build does not
  know `guide_schema` and may rewrite the guide rows as legacy; keep the project
  open in this build.
- **First-from-Previous, Continue Existing Video, a Prompt Pack and Latent Refine
  are refused on an enabled FL2VA action**, not deferred support.
- **No multi-clip scheduling and no free-standing cut.** Scheduling is per clip:
  no scene-level cut, transition or cross-clip beat grammar.
- **No hybrid Ref2VA guides.** There is no guide concept on the Ref2VA path and
  no Ref2VA slot redesign.
- **No provider batching.** One request per action; clips are never batched into
  one paid call.
- **One fixed provider destination** and one credential variable; no custom base
  URL and no second provider path.
- **A provenance-less descriptor written after the migration is `unknown`** and
  therefore a reuse miss: it is re-rendered once instead of being assumed equal.
  The migration itself is one-time and idempotent, but it writes once on the
  first load after the upgrade.
- **No real-weights visual parity is claimed.** The acceptance lanes use a fake
  transport, a fake sampler and a no-weight stand-in host; a real-weights run is
  a separate, optional, non-gating user acceptance.
