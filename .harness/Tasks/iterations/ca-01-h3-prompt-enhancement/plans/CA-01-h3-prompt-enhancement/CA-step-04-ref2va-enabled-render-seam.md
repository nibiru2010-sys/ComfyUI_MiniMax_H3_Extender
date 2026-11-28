# Step 04 — Enabled-mode render seam in the independent renderer

## Objective

Rewire `ref2va_independent.run()` onto the step-02 seam so the renderer (a) conditions on the
applied prompt while the card text stays authoritative for state export, (b) resolves the effective
references, their media accounting and their effective audio/soundtrack content **lazily** — after
the Validated hard-skip, and in Off only for a checkpoint that carries the `enhanced` marker — (c)
reuses a computed checkpoint only when its own complete current-version render provenance matches,
discarding exactly the mismatching clip through the existing independent-cache path, and (d) records
provenance plus the `enhanced` marker on each sampled segment in enabled modes only. Off's legacy
unmarked checkpoints, the existing override warnings and the Validated hard-skip keep today's
behaviour.

## Implementation Details

### File: ref2va_independent.py (modify)

1. `store_segment(...)` (`:258-359`) — add one keyword `render_provenance: str | None = None`.
   When it is a non-empty string, set on the new/updated descriptor (via
   `provenance_fields(digest)` from step 02) after the `computed` block at `:309-312` and before the
   segment is inserted (`:314-321`). `provenance_fields` carries `"enhanced": True`. A `None` value
   writes **nothing** — no provenance fields and no `enhanced` marker (a clip whose effective audio
   identity is unknown renders but records no reusable provenance; an Off pass never writes either).
   Keep `generation_seed`, `first_visible_offset`, `validated`, `run_mode`, `computed` semantics
   untouched — in particular keep **exactly one** `store_segment(...)` call site in `run()` and keep
   its `generation_seed` keyword value as the expression `cfg["seed"]`
   (`tests/test_project_seeds.py::ProjectSeeds::test_recording_in_all_generation_paths` AST-pins
   both).

2. `run(...)` (`:630-665`) — append three keyword parameters with defaults, so every existing call
   in `extender.py` (only `extender.py:6180-6199`) keeps working unchanged:
   - `applied_prompts: Mapping[str, str] | None = None` — clip id → prompt the sampler must use.
   - `enhancement_active: bool = False` — enabled-mode policy switch (recording + reuse rule).
   - `resolved_refs: Sequence | None = None` — refs already resolved/imported by the caller.

3. Reference source (`:675-691`): when `resolved_refs is not None`, use it instead of parsing, and
   skip `e._parse_refs_json` and `e._sync_refs_from_ref_pack` (no duplicate Ref Pack import signal).
   `external_ref_pack = e._normalize_external_ref_pack(ref_pack)` (`:676`) stays **unconditional**, and
   the resolved-refs path must initialise the two names the sync would have bound —
   `ref_pack_imported_slots, ref_pack_skipped_slots = [], []` — because they are read at `:681` and
   again in the status text at `:1244-1247`; omitting them is an `UnboundLocalError` on the first
   enabled render (F24). `refs_signature = e._refs_signature(refs)` and the `manifest` bookkeeping at
   `:759-766` stay identical. When `resolved_refs is None`, the current code runs unchanged (Off path,
   and any direct caller).

4. Per-clip prompt resolution: inside the loop, after `clip_id` (`:826`), compute
   `card_prompt = cfg["prompt"]` and
   `applied_prompt = applied_prompts.get(clip_id, card_prompt) if applied_prompts else card_prompt`.
   `cfg["prompt"]` is **never** overwritten — `e._state_json(clips, ...)` at `:1207-1214` must export
   the user's card text so no write-back loop and no paid re-request can be caused. `applied_prompt`
   replaces `cfg["prompt"]` at the conditioning call (`:1023-1036`) and at the refine call
   (`:1088-1100`, parameter `prompt=cfg["prompt"]` → `prompt=applied_prompt`). The standalone-audio
   plan keeps being built from the source card prompts at `:785-787` (card-derived and fixed). This
   block reads no media and decodes nothing.

5. **Lazy resolution (never before the hard-skip).** After the Validated branch returns at `:845`,
   compute once per clip
   `needs_provenance = bool(enhancement_active) or ENHANCED_MARKER in (current_desc or {})`.
   - `needs_provenance` is **False only** in Off with an unmarked (legacy) checkpoint. That case
     takes the existing `full_batch` COMPUTED hard-reuse (`:847-873`) byte-identically, with no
     assignment, no local-media decode, no audio identity and no digest — so a Validated clip whose
     clip-local audio file has since been removed still hard-skips, and a legacy Off checkpoint is
     still reused without touching any media file (F04).
   - When it is True, resolve immediately before the tentative reuse decision, once:
     - `assignment = resolve_clip_slot_assignment(refs=refs, ref_videos=ref_videos,
       ref_video_audios=ref_video_audios, local_refs=local_refs,
       standalone_audio_slots=standalone_audio_clip_plan[i][1], clip_index=i)` where `local_refs`
       comes from `e._normalize_local_refs(cfg.get("local_refs"))` (`:882`, pure, no decode);
     - `audio_identity_by_slot`: for every slot in `assignment.audio_slots`, the effective AUDIO
       value's identity — for a clip-local override slot, prefer the clip-local media descriptor's
       own content `id` (already a content hash, `extender.py:1306-1314`) as the reliable content
       identifier the spec permits, and call `e._load_local_audio_media(..., cache=
       local_media_decode_cache)` **only** when that descriptor carries no `id`; for a linked slot,
       `selected_ref_audios[slot - 1]` (no decode, `:913-914`) — each passed through
       `effective_audio_identity`;
     - `soundtrack_identities`: for every slot in `assignment.soundtrack_slots`,
       `effective_audio_identity(ref_video_audios[slot - 1])` (the value `_prepare_shared_refs`
       consumes at `:953`/`:976`);
     - `picture_identities` / `video_identities`: the descriptor content `id` for pictures and local
       video overrides, the step-02 structural + sampled-frame signature for shared videos;
     - `current_provenance = clip_render_provenance(applied_prompt=applied_prompt,
       frame_count=e._duration_to_frames(cfg["duration"]), assignment=assignment,
       picture_identities=..., video_identities=..., soundtrack_identities=...,
       audio_offsets=standalone_audio_clip_plan[i][2], audio_identities=audio_identity_by_slot)`.
       Resolving the audio here (not later) is the P-spec-12 requirement: the value conditioning
       will consume is known before the hard-reuse decision.
     - Identities are memoized per run (`(slot, id(value))` → identity, plus the clip-local
       descriptor id), so a shared AUDIO value or soundtrack is hashed **once**, not once per clip
       (F18).

6. Computed reuse branch (`:847-873`) — when `needs_provenance` is False, keep the existing body
   verbatim (the Off legacy path). Otherwise replace the unconditional `continue` with the step-02
   gate: `allowed, reason = computed_reuse_decision(current_desc,
   current_provenance=current_provenance, enhancement_active=enhancement_active)`.
   - `allowed` → the existing body verbatim: log, progress, `cache_full_batch_plan`, appended
     status, `_cleanup_full_batch_aimdo_between_clips`, `continue`.
   - denied → discard **only this clip** through the existing path
     `data_path, manifest_path, manifest = drop_cached_ids(owner, e.FPS, clip_ids, [clip_id])`
     (`:394-419`), reload `current_manifest`/`current_desc` from disk, treat the clip as not cached,
     append the user-visible status, and fall through to render from the effective inputs. Status
     text: `f"Clip {i + 1}: enhanced checkpoint re-rendered from card text"` when the marker is
     present and `enhancement_active` is false (the spec's AC1 wording), otherwise
     `f"Clip {i + 1}: checkpoint re-rendered from the current prompt and references"` for an
     enabled-mode miss (legacy unmarked, older provenance, mismatched provenance, unknown identity).
   - The Validated hard-skip above (`:834-845`) is unchanged and takes precedence.

7. Render path (`:875-941`) — the three override warnings (`:892-895`, `:902-905`, `:921-924`) move
   here, i.e. **after** both hard branches and only for clips that actually render, keeping today's
   wording and conditions exactly; a reused or hard-skipped clip emits none. Reuse the assignment
   resolved in step 5 when it exists, otherwise resolve it now (cheap and pure). Then build
   `clip_refs` / `clip_ref_videos` / `clip_ref_video_fps` / `clip_ref_video_audios` from the
   assignment, decoding only the slots it names through the existing `e._load_local_video_media` /
   `e._load_local_audio_media` calls with the same `local_media_decode_cache`, and call
   `assert_clip_media_limit(i, clip_media_accounting(assignment), e.MAX_MIXED_REF_ITEMS)`. The
   check keeps its current position (per clip, inside the loop, before any encode/sample) and its
   current message text; step 05 adds the pre-network preflight that covers every clip up front.
   `local_audio_slots` from the assignment feeds `full_audio_slots=` at `:1015`. In Off with
   `needs_provenance` False the render path still produces no audio identity and no digest — Off
   records nothing and therefore needs neither.

8. Recording (`:1103-1115`): pass `render_provenance=(current_provenance if enhancement_active else
   None)`, keeping `generation_seed=cfg["seed"]` unchanged. Off therefore writes **no** marker and
   **no** provenance: it can neither be mistaken for an enhanced checkpoint later nor lose the
   existing hard-reuse (F03). Do not add a second store call.

9. `cache_full_batch_plan` (`:861-870`, `:1127-1136`), `set_validation` (`:1155-1163`), color
   metadata (`:1178-1196`), the `ui_state`/return block (`:1266-1324`) are untouched by this step;
   step 05 extends the returned UI payload from the extender side.

## Files to Create/Modify

| File | Action |
|---|---|
| `ref2va_independent.py` | modify |
| `tests/test_prompt_enhancement_render.py` | modify (append the `run()`-level group; step 02's cases stay unmodified) |

## Unit Test Requirements

Test type: `integration`-shaped at one boundary, `unit` elsewhere; speed `fast`; determinism
`deterministic`; no markers. The suite must not import ComfyUI or torch, and must not write into the
repository's `cache/` directory.

**Two fakes, one real module.** Register the fake host package **before** loading the real renderer,
then load it as that package's submodule so its relative imports resolve without touching
`motion_context_disk` (whose module body imports `torch` and `comfy` at
`motion_context_disk.py:35-37`):

```python
sys.modules["<pkg>"] = types.ModuleType("<pkg>"); sys.modules["<pkg>"].__path__ = []
sys.modules["<pkg>.extender"] = fake_extender          # host adapter
sys.modules["<pkg>.motion_context_disk"] = fake_disk   # cache/store primitives
spec = importlib.util.spec_from_file_location(
    "<pkg>.ref2va_independent", ROOT / "ref2va_independent.py")
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)                         # module-level imports are stdlib only
```

- `<pkg>.extender` (host adapter) exposes `FPS=24`, `MAX_STANDALONE_AUDIO_REFS=3`,
  `MAX_VIDEO_REFS=3`, `MAX_MIXED_REF_ITEMS=12`, `BUILD="test"`, a recording `_LOG`, and the
  functions `run()` touches: `_parse_refs_json`, `_normalize_external_ref_pack`,
  `_local_picture_slot_reservations`, `_sync_refs_from_ref_pack`, `_refs_json` (`:684`),
  `_refs_signature`, `_reference_count`, `_normalize_local_refs`, `_load_local_video_media`,
  `_load_local_audio_media`, `_prepare_continue_source_random_access`, `_resolve_generation_resolution`,
  `_resolution_from_manifest`, `_duration_to_frames`, `target_dimensions` (called only when
  `refine_enabled`, `:721`), `_prepare_shared_refs`, `_prepare_standalone_audio_refs`,
  `_apply_per_clip_loras`, `_make_ref2va_conditioning`, `_sample_h3`, `_refine_ref2va_sample`
  (`extender.py:2778`), `_refine_settings_payload`, `_refine_settings_changed`, `_state_json`,
  `_pin_full_batch_export_profile`, `_begin_batch_checkpoint`, `_finish_batch_checkpoint`,
  `_interrupt_batch_checkpoint`, `_send_extender_progress`, `_send_extender_ref_pack_import`,
  `_send_extender_prompt_pack_import`, `_cleanup_full_batch_aimdo_between_clips`,
  `_normalize_color_adjustment`, `_cache_size_mb`, `_resolve_sample_sigmas`,
  `_build_standalone_audio_clip_plan`, plus the Clip-0 guide trio
  `_build_continue_context_latent`, `_continue_head_guide_conditioning`, `MiniMaxH3MotionContextRAM`
  (reachable only when `source_meta is not None`; the fake
  `_prepare_continue_source_random_access` returns `source_meta=None`, so they stay recorded stubs).
  Only these need real behaviour; the rest are recorded no-ops returning documented shapes:
  `_duration_to_frames`, `_reference_count`, `_refs_signature`, `_state_json`,
  `_resolve_generation_resolution` (a resolution dict), `_prepare_standalone_audio_refs` (records
  the argument AUDIO values, offsets and `full_audio_slots`), `_prepare_shared_refs` (records its
  `refs`/`ref_videos`/`ref_video_fps`/`ref_video_audios` and the slot descriptors it returns — the
  **descriptor spy**), `_make_ref2va_conditioning` (records the prompt, `active_audio_slots` and
  `audio_native_offset` — the **conditioning spy**), `_sample_h3` (records the clip — the **render
  spy**), `_apply_per_clip_loras`, `_normalize_local_refs` (the real pure normalizer, loaded by AST
  from `extender.py`). `_LOG` records `warning` calls so warning emission is observable.
- `<pkg>.motion_context_disk` exposes exactly the names `run()` uses from `d`: `_load_manifest_from_paths`
  (`:827`), `_write_json_atomic` (`:766`, `:792`, `:1196`), `clear_full_batch_interrupt` (`:771`),
  `full_batch_interrupt_requested` (`:820`, `:1146`) and `_cache_size_mb` (`:1262`). The loader is
  inert (returns the injected in-memory manifest or `None`); the writer is a recording no-op, so no
  cache file is created.
- the **cache/store surface** monkeypatched on the loaded module object: `sync_manifest`,
  `cache_full_batch_plan`, `drop_cached_ids`, `set_validation`, `store_segment`, `cached_ids`,
  `computed_ids`. `drop_cached_ids` records the dropped ids and returns an updated in-memory
  manifest; `store_segment` accepts `**kwargs` (so `render_provenance=` is recorded) and returns the
  existing five-tuple shape; `set_validation` returns `(handle, manifest)`. No file is created.

### Test Scenarios (`run()`-level)

1. **Applied prompt vs card text.** Enabled mode with `applied_prompts={clip_b: "GEN B"}`, card text
   `"CARD B"`: the conditioning spy sees `"GEN B"`; `_state_json` receives clips whose prompt is
   still `"CARD B"`; `store_segment` is called once per rendered clip. Every enabled case injects
   `resolved_refs`, so `run()`'s reads of `ref_pack_imported_slots`/`ref_pack_skipped_slots`
   (`:681`, `:1244-1247`) are exercised and an omitted initialisation fails here with
   `UnboundLocalError` (F24).
2. **Enabled mode, legacy unmarked computed checkpoint.** Disk has a computed, unvalidated,
   unmarked clip → the sampler runs for it and exactly that clip is dropped once.
3. **Enabled mode, marked + matching.** Sampler not called, no drop, `cache_full_batch_plan` path
   taken (reuse).
4. **Enabled mode, marked + mismatching.** Only the mismatching clip renders and is dropped; peers
   with matching provenance are reused; the status string names the clip.
5. **Off, unmarked computed checkpoint (the F04 lazy-path oracle).** Reused exactly as today: no
   sampler call, no drop, **no** `_load_local_audio_media`/`_load_local_video_media` call even when
   the clip carries a clip-local media descriptor, and no audio identity is requested — the run
   succeeds with the clip-local file reported as missing.
6. **Off, marked + mismatching.** The clip is dropped and rendered from the **card** prompt; the
   status appends `"Clip 2: enhanced checkpoint re-rendered from card text"`; peers reuse.
7. **Off, marked + matching.** Reused; no sampler call.
8. **Validated hard-skip before any resolution.** A Validated clip (marked or not) is skipped before
   any of the above and its checkpoint is never dropped — including the case where its clip-local
   audio file no longer exists (`_load_local_audio_media` would raise `FileNotFoundError` if it were
   called before the skip).
9. **Audio-only replacement A→B (the `B3`/AC3 oracle).** Enabled mode, cached proposal, ready
   computed unvalidated checkpoints; replace only the effective selected audio content of one clip
   (same slot, same pinned offset, same duration, model, card and applied prompt), once via a linked
   AUDIO value and once via a clip-local override. Assert: the unaffected peers reuse, the Validated
   clip hard-skips, and only the changed clip enters the sampler with the recorded AUDIO value being
   **B**.
10. **Off audio-only replacement with the enhanced prompt equal to the card prompt (F06a).** Off,
    marked checkpoints stamped with `applied_prompt == card_prompt`; replace the waveform at the
    same selected slot and offset. The affected unvalidated enhanced checkpoint re-renders from the
    card text, unchanged peers reuse theirs, and a Validated enhanced clip stays hard-skipped, with
    zero provider involvement (no transport exists in this step).
11. **Reference-video soundtrack swap with identical video frames (F07).** Enabled mode; change only
    the content of a connected `ref_video_audio_1` whose video is active and not locally overridden,
    so the frames and their sampled signature are byte-identical. Only that clip re-renders; a peer
    reuses. A soundtrack suppressed by a clip-local video override changes the outcome for no clip
    (the digest ignores it).
12. **Changed unused or shadowed audio does not invalidate a checkpoint (F06f).** Enabled mode,
    marked + matching: (a) replace the value of a connected standalone audio slot that is **not** in
    `assignment.audio_slots` for that clip; (b) replace the shared value at a slot that the clip's
    clip-local AUDIO shadows. In both cases the clip still reuses its checkpoint with zero drops.
13. **Card-derived Audio 2 with tagless generated text, offsets byte-identical to Off (F06d).** Two
    connected standalone audios, clip 2's card text selects `<Audio 2>`, generated text has no audio
    tag: the conditioning spy sees `active_audio_slots == (2,)`, `_prepare_standalone_audio_refs`
    receives Audio 2's value with its pinned offset, and the `independent_audio_offsets` written to
    the manifest are **dict-equal** to an Off run on the same cards.
14. **Single connected standalone audio on every clip (F06e).** One connected `ref_audio_1`, generic
    generated text: every clip's conditioning spy and `_prepare_standalone_audio_refs` record that
    audio, whatever the tags say.
15. **Sampler-boundary descriptor parity with the request side (F06c).** For a two-clip scene with a
    sparse shared picture, one clip-local Picture 3 and a selected standalone audio, the slot sets
    recorded at the `_prepare_shared_refs` boundary (`clip_picture_slots`, `clip_video_slots`), at
    the `_prepare_standalone_audio_refs` boundary (`selected audio slots`, `full_audio_slots`,
    offsets) and at `_make_ref2va_conditioning` (`active_audio_slots`) equal, two-way, the
    `resolve_clip_slot_assignment` output for the same inputs — the single slot authority that step
    05's request manifest is built from, so the request and the sampler cannot disagree.
16. **Unknown identity.** The effective selected audio value carries no usable waveform, or a
    participating soundtrack has no usable identity → no reusable provenance is recorded
    (`store_segment` received `render_provenance=None`), and a subsequent run with matching text
    still refuses reuse for that clip.
17. **Provenance recorded only in enabled modes (F03).** Off never writes provenance fields or the
    `enhanced` marker (`store_segment` receives `render_provenance=None` on every path, including a
    rendered clip); enabled mode writes the three marker fields plus `enhanced: True`.
18. **Seed pin preserved.** The recorded `store_segment` call still carries `generation_seed` equal to
    the clip's configured seed (and the AST pin in `tests/test_project_seeds.py` still holds
    unmodified).
19. **Override warnings only on the render path (F04).** A conflicting global Picture/Audio or Video
    override emits today's exact `_LOG.warning` text for a clip that renders; the same override on a
    reused or hard-skipped clip emits none.

### Inputs/Outputs and State Verification

- Inputs: synthetic clips (ids, durations, seeds, validated flags, optional `local_refs`), a
  synthetic in-memory manifest (including `render_provenance`/`render_provenance_version`/`enhanced`
  stamps and `independent_audio_offsets`), synthetic AUDIO stand-ins, an injected `applied_prompts`
  map, and a connected-audio/video/soundtrack matrix.
- Outputs/spies: conditioning prompt + `active_audio_slots` per clip, `_prepare_shared_refs` /
  `_prepare_standalone_audio_refs` descriptors, sampled clip indices, `store_segment` kwargs,
  `drop_cached_ids` calls, `cache_full_batch_plan` calls, `clips_json` handed to `_state_json`,
  appended status text, `_LOG.warning` records, and the manifest's audio offsets.
- State: no file written; `tmp_path` used only for the proposal record when a case needs one; the
  in-memory manifest is the consumer-side readback.

### Dependencies to Mock

- Exactly the two boundaries above. No GPU, no weights, no provider, no live ComfyUI, no `torch`
  import, no ffmpeg spawn (a clip-local override identity comes from its descriptor `id`).

### Run Command

```
python -m pytest tests --confcutdir tests -p no:cacheprovider -q --tb=short -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal
```

(targeted during the step: `python -m pytest tests/test_prompt_enhancement_render.py -q`.)

## Test Ownership

group: ref2va-enabled-render-seam
action: modify
contracts: AC1, AC2, AC3
files: tests/test_prompt_enhancement_render.py

The companion unit record `python-ref2va-conditioning-seam` (build-unit
`tests/test_prompt_enhancement_render.py`) is declared once by step 02; this step extends that same
unit and does not declare a second one.

**Affected test paths:** `tests/test_prompt_enhancement_render.py` (mode: amend-mechanical — append the `run()`-level group; step 02's cases stay unmodified).

## Acceptance Criteria

1. Off reproduces today's behaviour exactly for unmarked checkpoints past the Validated hard-skip:
   no resolution, no media decode, no audio identity, and no provenance/marker write. Only a
   checkpoint carrying the `enhanced` marker is provenance-checked in Off.
2. In enabled modes, no computed clip can be reused without complete current-version provenance
   (including participating soundtrack content), and only the mismatching clip is discarded and
   re-rendered.
3. Card text is never overwritten by generated text, and no clip prompt is written back through
   `clips_json`.
4. The Validated hard-skip, the existing single-clip mixed-reference error, and the override-warning
   wording are unchanged; warnings are emitted only for clips that render.
5. The effective descriptors reaching the sampler boundary equal the shared resolver's assignment
   for the same inputs (request/renderer agreement), and the standalone-audio offsets are identical
   to an Off run on the same cards.
6. `tests/test_project_seeds.py` and `tests/test_project_autosave.py` pass **unmodified**, and the
   JavaScript suite stays green.

## Premise references

P-spec-02, P-spec-04, P-spec-08, P-spec-12.

## Boundary declaration

Durable/stateful boundary: the existing independent Ref2VA cache manifest and segment descriptors
(provenance/marker field writes and, on a mismatch, a single-clip drop through the existing
independent-cache path). Explicit N/A: no network, no credential read, no proposal record write, no
core ComfyUI change.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | `tests/test_project_seeds.py::ProjectSeeds::test_recording_in_all_generation_paths` — one `store_segment(...)` call site in `ref2va_independent.py` with `generation_seed` keyword whose value unparses to `cfg['seed']` (adding `render_provenance=` is fine; adding a second call site is a failure). Also preserves step 02's cases in `tests/test_prompt_enhancement_render.py`, `tests/test_project_autosave.py`, `tests/test_cross_volume_preview_restore.py`, and all six tracked `tests/*.test.mjs` files |
| Adds | applied-prompt conditioning with card text preserved for export; lazy resolution placed after the Validated hard-skip and only where provenance is needed (Off legacy checkpoints stay undecoded); resolution before the reuse decision; participating reference-video soundtrack content in the reuse comparison; provenance-gated computed reuse with the reason matrix in the render loop; single-clip discard and re-render; Off marked-checkpoint handling and its status wording; `enhanced` marker + provenance recorded in enabled modes only; effective-audio-content replacement re-rendering only the affected clip (enabled and Off); audit of unused/shadowed audio inputs; card-derived audio selection and offsets byte-identical to Off; sampler-boundary descriptor parity with the shared resolver; seed pin |
| Harness-change | none (the `run()`-level group extends the existing `tests/test_prompt_enhancement_render.py`; the fake host package and the monkeypatched cache surface are per-file fixtures, not shared infrastructure) |
| Quarantine | none |
