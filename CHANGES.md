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

