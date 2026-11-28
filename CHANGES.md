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
