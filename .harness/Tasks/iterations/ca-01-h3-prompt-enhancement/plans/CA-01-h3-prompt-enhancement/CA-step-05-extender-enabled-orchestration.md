# Step 05 — Extender node surface and enabled-mode orchestration

## Objective

Integrate prompt enhancement into the `MiniMaxH3Extender` node: appended optional inputs and widgets
(node identity, sockets and output order unchanged), the unsupported-combination configuration gate
that runs before any credential read, request build or sampling, the shared scene resolution and
enabled-mode media preflight over every clip, the proposal resolution / approval / stale / coverage
lifecycle over the bounded record (with stale categories derived from the record's persisted
per-component digests), silent `ExecutionBlocker(None)` prepare and stale outputs that still deliver
the UI payload, Automatic apply to an execution copy, and the handoff of applied prompts plus the
enabled-mode policy into the independent renderer — carrying the **complete** render-input mapping
(every one of `run()`'s 35 keyword parameters) so the seam can construct the real renderer call
instead of merely describing it. The whole enabled branch is **one module-level orchestrator called
exactly once from `extend()`**, so the gate order, the no-call matrix and the render handoff are
executable by the brokered suite instead of living untested inside the method.

## Implementation Details

### File: extender.py (modify)

Keep every new decision in **module-level functions with explicit arguments** (no `self`, no
ComfyUI object except an injected blocker class), so the brokered suite can exercise them by AST
extraction exactly as `tests/test_project_autosave.py:21-25` already does. Import the new module once
at the top: `from . import prompt_enhancement as pe` (the fork already uses this lazy-relative style
for `ref2va_independent`; `pe` is stdlib-only so the import is safe).

1. **Blocker seam.** Next to the existing imports (`extender.py:34-106`) add a guarded import:
   ```python
   try:
       from comfy_execution.graph_utils import ExecutionBlocker as _ExecutionBlocker
   except Exception:  # pragma: no cover - the installed host always provides it
       _ExecutionBlocker = None
   ```
   and `_require_execution_blocker()` returning the class or raising
   `pe.ConfigurationError("configuration", <readable message>)`. Nothing else changes for Off: the
   symbol is never touched on an Off pass.

2. **Actionable slot constants.** `MAX_IMAGE_REFS`, `MAX_VIDEO_REFS` and
   `MAX_STANDALONE_AUDIO_REFS` already exist (`extender.py:155`, `:116-117`); reuse them, do not
   duplicate.

3. **Mode and scope (pure).**
   - `_enhancement_mode(value) -> str` — `pe.normalize_mode(value)`.
   - `_enhancement_scope_error(*, mode, generation_mode, motion_context, run_mode,
     prompt_pack_connected) -> str | None` — `None` for Off; otherwise the first applicable readable
     message, in this order: FL2VA (`generation_mode == "fl2va"`), Motion Context ON
     (`motion_context` truthy; the independent path requires OFF), `run_mode == "clip_by_clip"`
     (the widget default, `extender.py:5167`), and `prompt_pack_connected` (a second prompt
     authority). Each message names the offending combination and the supported one, e.g.
     `"MiniMax H3 Extender: prompt enhancement requires MODE: REF2VA with MOTION: OFF and
     run_mode=full_batch. Current: MODE: FL2VA."`. No key, no prompt, no path appears in it.

4. **Scene facts (pure).** Build the fingerprinted and requested scene from the already-normalized
   clip dicts (`_parse_clips_json`, `:3023-3100`) and refs (`_parse_refs_json`, `:1258-1271`):
   - `_enhancement_slot_facts(*, clips, refs, ref_videos, ref_video_audios, local_picture_slots,
     standalone_audio_plan, assignments) -> list[dict]` — one entry per clip: `id`, sanitized `name`,
     exact `duration`, ordered effective picture/video slot → content identity maps (content
     identity is the ref descriptor `id`, which is already a file-content hash,
     `extender.py:1306-1314`), and the fixed selected audio slot list from
     `assignments[i].audio_slots` — the resolver's audio set (card-derived selection **plus**
     clip-local audio slots), so the request marks exactly the slots the renderer conditions on.
     Slot resolution goes through `ref2va_independent.resolve_clip_slot_assignment` so the request
     and the renderer cannot disagree; video content identity uses the step-02 signature rule.
   - `_enhancement_request_images(facts, *, loader) -> list[pe.RequestImage]` — only picture slots
     that at least one clip actually uses, deduplicated by content identity, sanitized display names
     (`image_1.png`…), capped at `pe.max_request_images(len(facts))` (nine per generation, not nine
     per request — F08); `loader(asset_id) -> bytes` is injected (the production caller passes a
     `_ref_path`-based reading). No video or audio payload is loaded.
   - `_enhancement_scene_request(*, brief, system_prompt, model, facts, images)` →
     `pe.SceneRequest`; it passes each clip's resolved picture identities as `picture_assets`,
     index-aligned with its `picture_slots`.
   - `_enhancement_cache_fields(manifest) -> dict` — derives the read-only, cache-performing id sets
     the renderer's payload uses (`cached_clip_ids`, `validated_clip_ids`, `computed_clip_ids` for
     computed-and-not-validated clips, `computed_indices`) so a blocked pass reports the same cache
     picture the renderer would.
   - `_enhancement_base_state(*, clips, cached_count=0, validated_count=0, status="", manifest=None) -> dict` — the
     read-only payload base: `generation_mode: "ref2va"`, `motion_context: False`, `clips_json` from
     `_state_json(clips, "", "ref2va", motion_context=False)` (no continuation fields: a
     prepare/stale pass never renders or exports), the counts, the cache-derived id sets from
     `_enhancement_cache_fields(manifest)`, `generated: []`, and no
     `resume_nonce`, so the frontend never advances seeds for a blocked pass.

5. **Preflight.** `_enhancement_preflight(*, clips, assignments, max_items)` — calls
   `ref2va_independent.preflight_enabled_media` and converts a `ValueError` into
   `pe.PreflightError("preflight", str(exc))` (which **propagates** — see the failure table in item
   7) so the node fails before the key is read, before a request is built and before any sampling,
   with the renderer's **existing** message text intact.

6. **Proposal lifecycle (the three-row table, executed).**
   `_resolve_enhancement_execution(*, mode, approval, brief, system_prompt, model, refresh_revision,
   clips, facts, scene_factory, cache_root, owner, accounting_check, transport=None, env=None) -> dict`
   returns one of:
   - `{"kind": "off"}` — mode is Off: returns before any record read, credential read, or request
     (so Off cannot regress the original path).
   - `{"kind": "prepare", "payload": <payload>}` — review-first without approval.
   - `{"kind": "stale", "payload": <payload>}` — the approval does not equal the current identity.
   - `{"kind": "error", "payload": <payload>}` — bounded provider/response failure; no record is
     written and nothing renders (the only silent failure class — item 7).
   - `{"kind": "render", "payload": <payload>, "proposal": ..., "applied_prompts": {...}}`.
   Logic:
   1. `components = pe.component_digests(brief=..., system_prompt=..., model=..., clips=facts,
      refresh_revision=...)`; `base = pe.base_fingerprint(...)`; `eligible =
      pe.eligible_clip_ids(clips)`; `record = pe.read_proposal(cache_root, owner)`;
      `verdict = pe.resolve_proposal(record, base_fingerprint=base, eligible=eligible)`.
   2. **Proposal writes — `full`/`supplement` only (F21).** A record is written **only when this
      execution produced a proposal**, i.e. `verdict["action"] in ("full", "supplement")`. The
      `reuse` row (matching base, zero requested ids, every eligible clip covered) **never** writes:
      the on-disk record must stay byte-identical through a reuse pass, because rewriting it would
      drop coverage and make the next Queue issue a paid supplemental request for prompts the user
      already paid for (spec table "Same record, same identity"; AC3 "a retry/resume with an unchanged
      base makes no further call"). Branches:
      - `supplement` → one `pe.request_proposal(scene_factory(), verdict["requested_ids"], transport=..., env=...)`,
        `pe.validate_entries(..., accounting_check=accounting_check)`,
        `pe.merge_coverage(record, entries)`, `pe.write_proposal(...)`; earlier entries stay
        byte-identical.
      - `full` with a non-empty `verdict["requested_ids"]` → one request for all eligible clips, then
        `pe.build_proposal(base_fingerprint=base, entries=entries, components=components)` +
        `pe.write_proposal(...)`.
      - `full` with `verdict["requested_ids"] == ()` — the **empty eligible set** (F10) → **zero**
        provider calls; `pe.build_proposal(base_fingerprint=base, entries=(), components=components)`,
        write it (so a later approval of that identity is resolvable and a later un-validate produces
        exactly one supplemental call), and continue on the reuse row with `applied_prompts == {}`:
        Automatic → `render` (every clip keeps its card text and its existing checkpoint, so an
        all-Validated re-export renders and exports exactly as Off would); Review first → `prepare`
        with `ready` and zero entries. Never `kind: "error"`.
      `pe.request_required(verdict)` decides only **whether to call the provider inside those two
      provider branches**; it is never the write predicate.
   3. In Review first, with an approval: `verdict["action"] == "reuse"` and
      `pe.approval_matches(verdict["proposal"], approval)` → `render` with **zero** provider calls
      and exactly the reviewed entries. Otherwise → `stale`, zero calls, zero render, with
      `pe.approval_change_categories(pe.record_comparison_inputs(record), {"components": components,
      "covered": pe.covered_clip_ids(record) if record is not None else (), "eligible": eligible})`,
      falling back to `(pe.CHANGE_UNKNOWN,)` only when there is no record to compare against. The
      previous side is the **persisted** digest set, which is what makes the categories reachable
      (F01).
   4. Without an approval: `reuse` → review-first `prepare` `ready`, automatic `render` (both with
      zero calls, the record's entries, and **no** record write); `supplement`/`full` → step 2's
      branches, then `prepare` (review-first) or `render` (automatic).
   5. Automatic ignores `approval` completely, so it always takes step 4's path and is never a stale
      verdict; a matching record renders the cached entries in the same execution with zero calls
      (AC3's "retry/resume with an unchanged base makes no further call").
   6. `payload` keys (all read-only, no raw provider body, no path, no key):
      `enhancement_mode`, `enhancement_status` (`ready`/`stale`/`done`/`error`),
      `enhancement_identity`, `enhancement_entries` (ordered `{"clip_id","label","prompt"}` from
      `pe.applied_entries_for_ui`), `enhancement_change_categories`, `enhancement_message`, and a
      human `status`.
   7. `applied_prompts = pe.applied_prompts(proposal, covered_ids=...)` — an execution copy; no clip
      dict is mutated, so the card text stays authoritative for `clips_json`.

7. **Failure policy — exactly one table (F16).** Every failure has one shape, and the shape is not
   left to the worker:

   | Failure | Shape |
   |---|---|
   | Unsupported mode combination (`_enhancement_scope_error`) | **raise** `pe.ConfigurationError` → `execution_error`; before credential read, request build or sampling |
   | Missing/blank `model` or `OPENAI_API_KEY` when a request is required (step 03 `resolve_provider_config`) | **raise** `pe.ConfigurationError` → `execution_error`; zero calls |
   | Enabled-mode media preflight overflow (pre-network, item 5) | **raise** `pe.PreflightError` carrying the renderer's message → `execution_error`; zero calls, zero sampling |
   | Post-validation accounting re-check overflow on the execution copy | **raise** `pe.PreflightError` (it propagates out of `pe.validate_entries`; that function does not convert it) → `execution_error`; no record written, no render |
   | Proposal record write failure | **raise** `pe.EnhancementError` → `execution_error`; no render (a proposal the user cannot reuse would silently re-bill on the next Queue) |
   | Provider transport/HTTP/timeout/oversized body (`ProviderError`) | **silent** `{"kind": "error"}` payload (`enhancement_status: "error"`, bounded sanitized message) + six silent blockers; no record written, no render, no retry |
   | Response parse/coverage/tag/length validation (`ValidationError`) | **silent** `{"kind": "error"}` payload; no record written, no render |
   | Stale approval | neither: `{"kind": "stale"}` with the UI payload and silent blockers; zero calls, no render |

   Only the **raise classes in this table** ever reach `execution_error`, and their `message` is
   always safe to show. `kind: "error"` is reserved for provider/response failures the user can
   retry. The post-validation accounting closure converts the renderer's raw `ValueError` into
   `pe.PreflightError` (item 8 step 7), so no unconverted `ValueError` can escape this node (F27).

8. **The enabled-mode orchestrator (F02).** All enabled-mode work lives in one module-level function
   that `extend()` calls **exactly once**:

   `_extend_enhanced(*, extender_instance, mode, owner, clips, generation_mode, motion_context,
   run_mode, prompt_pack_connected, refs_json, ref_pack, kwargs, brief, system_prompt, model,
   refresh_revision, approval, cache_root, manifest, render_inputs, renderer, blocker,
   image_loader, transport=None, env=None) -> dict`

   - `values` — already-normalized `clips`, `owner`, the widget settings, `prompt_pack_connected`
     (the scope gate's fourth combination), `refs_json`/`ref_pack`, the raw `kwargs` bundle, and
     `render_inputs` (the exact renderer input mapping defined below).
   - `collaborators` (the injection points the suite replaces) — `renderer` (production
     `_run_ref2va_independent`), `blocker` (production `_require_execution_blocker()`), `image_loader`
     (production ref-bytes closure), `cache_root` (production `_ensure_cache_root()`, the name already
     imported at `extender.py:68`), `manifest` (production
     `(_ref2va_cache_state(owner) or {}).get("manifest") or {}` — `cache_state` imported as
     `_ref2va_cache_state`, and its wrapper holds the manifest under the `manifest` key,
     `ref2va_independent.py:531-532`; F12), `transport`/`env` (production `None`, so the adapter
     defaults apply).
   - **Bound names only (F20).** `extender.py` imports *names* from `.motion_context_disk`
     (`:57-83`), `.ref2va_independent` (`:103-106`), `.latent_refine_engine`, `.latent_upscaler`,
     `.fl2va_engine` and `.motion_context_ram`; it binds **no** module object named
     `motion_context_disk` or `ref2va_independent`, so `motion_context_disk._ensure_cache_root()` and
     `ref2va_independent.<anything>` raise `NameError` on the first enabled Queue. The enabled path
     therefore uses only bound names: `_ensure_cache_root()` (already imported) and one extension of
     the existing `from .ref2va_independent import (...)` block at `:103-106` adding
     `cache_state as _ref2va_cache_state`, `readonly_audio_plan as _ref2va_readonly_audio_plan`,
     `resolve_clip_slot_assignment as _ref2va_slot_assignment`,
     `clip_media_accounting as _ref2va_media_accounting`,
     `preflight_enabled_media as _ref2va_preflight_media` and
     `assert_clip_media_limit as _ref2va_assert_media_limit` — the file's imported-name style, no new
     module dependency (that import already exists). Every other helper the orchestrator reaches
     (`_build_standalone_audio_clip_plan`, `_send_extender_ref_pack_import`, `_state_json`, …) is
     likewise called by its already-imported module-level name, never through a module object.
   - **The complete renderer mapping (F02).** `ref2va_independent.run()` is keyword-only and, with
     step 04's three appended keywords, declares **35** keyword parameters: 25 without defaults plus
     7 with defaults plus `applied_prompts`, `enhancement_active`, `resolved_refs`. `extend()`
     already receives every render input as a **named parameter** (`extender.py:6082-6110`), so
     `**kwargs` cannot supply them (it carries only the unnamed inputs: `audio_vae`, `ref_audio*`,
     `ref_video*`, `sigmas`, `continue_existing_video`). `render_inputs` is a `Mapping` with **27**
     keys, every one named exactly as its `run()` parameter:
     - **21 keys are same-named `extend()` parameters**, copied verbatim: `model` (the H3 `MODEL` —
       never `enhancement_model`), `clip`, `vae`, `run_mode`, `width`, `height`, `ref_image_size`,
       `steps`, `sampler_name`, `scheduler`, `denoise`, `resolution_mode`, `megapixels`, `refs_json`,
       `ref_pack`, `context_length`, `audio_context_length`, `refine_enabled`, `refine_scale`,
       `refine_steps`, `refine_denoise`.
     - **6 keys need an explicit source expression**:

       | `render_inputs` key | value |
       |---|---|
       | `audio_vae` | `kwargs.get("audio_vae")` (as `:6185`) |
       | `export_profile` | `requested_export_profile`, i.e. `_final_decode_profile_from_prompt(prompt, owner)`, resolved in `extend()` **before** the branch (see item 11) |
       | `kwargs` | the `**kwargs` bundle object itself — `run()` reads `ref_audio*`/`ref_video*`/`continue_*` from it |
       | `continue_existing_video` | `continue_existing_video` as computed at `:6120-6125` |
       | `continue_video_resize` | `continue_video_resize` as computed at `:6126` |
       | `sigmas` | `external_sigmas`, i.e. `kwargs.get("sigmas")` (`:6118`) |

     - The remaining **8** keyword parameters are passed explicitly by the orchestrator:
       `owner=owner`, `clips=clips`, `active_prompt_pack_signature=""`, `prompt_pack_imported=False`,
       `external_prompt_pack=None` (a wired Prompt Pack is refused by the scope gate, so nothing may be
       imported or reported), plus the three handoff values
       `applied_prompts=decision["applied_prompts"]`, `enhancement_active=True` and
       `resolved_refs=refs`.
     - 27 + 8 = 35 = `run()`'s full keyword set, so the renderer call below is constructible from
       `extend()`'s own parameters. Test 11's spy and test 18's static pin both check it against
       `inspect.signature(ref2va_independent.run)`, not against a hand-written name list.
   - Ordered body, and nothing may move ahead of step 1:
     1. `_enhancement_scope_error(...)` → raise `pe.ConfigurationError`. **First statement.** No
        credential read, no record read, no request, no sampling, and no prompt-pack synchronization
        may precede it.
     2. A wired Prompt Pack was already refused, so
        `external_prompt_pack = None`, `active_prompt_pack_signature = ""`,
        `prompt_pack_imported = False`, and the orchestrator **never** calls
        `_sync_clips_from_prompt_pack` (that is why `extend()` returns into it before the sync).
     3. Resolve refs exactly as the independent path does: `_parse_refs_json` →
        `_normalize_external_ref_pack` → `_local_picture_slot_reservations` →
        `_sync_refs_from_ref_pack`, including the existing `_send_extender_ref_pack_import` signal
        and the `ref_pack_imported_slots`/`ref_pack_skipped_slots` handling of `:6286-6302`; build
        `ref_audios` from `kwargs` (legacy `ref_audio` alias included, mirroring
        `ref2va_independent.py:775-778`), `ref_videos`, `ref_video_fps` and `ref_video_audios`.
     4. Build the read-only card-derived plan through
        `_ref2va_readonly_audio_plan(_build_standalone_audio_clip_plan(clips, ref_audios), clips,
        manifest)` (three-tuple; its third value is reported, never persisted), then the per-clip
        assignments through `_ref2va_slot_assignment(...)`.
     5. `_enhancement_preflight(clips=clips, assignments=assignments,
        max_items=MAX_MIXED_REF_ITEMS)`, which calls `_ref2va_preflight_media` and re-raises its
        `ValueError` as `pe.PreflightError`.
     6. `facts = _enhancement_slot_facts(...)`, then `scene_factory =
        _enhancement_scene_factory(...)`, a zero-argument builder that loads the reference images and
        builds the scene request. It is invoked only inside `request_entries`, so a pass that sends
        no request reads no reference bytes and a missing reference cannot fail a zero-call pass; the
        credential is still read only after the body is built and bounded.
     7. `decision = _resolve_enhancement_execution(...)` with an `accounting_check` closure that
        re-runs `_ref2va_assert_media_limit(clip_index, _ref2va_media_accounting(assignment),
        MAX_MIXED_REF_ITEMS)` over the execution copy for **every** clip (the spec's post-validation
        re-check), converting the renderer's raw `ValueError` into
        `pe.PreflightError("preflight", str(exc))` so the item-7 invariant holds (F27).
     8. Shape the result: `prepare`/`stale`/`error` → `_blocked_result(ui_state, blocker=blocker)`
        built on `_enhancement_base_state(...)`; `render` → the renderer call below.
   - **The render handoff (the F02 assertion).** On `render` the orchestrator calls exactly:

     ```
     render_result = renderer(
         extender_instance,
         owner=owner,
         clips=clips,
         active_prompt_pack_signature="",
         prompt_pack_imported=False,
         external_prompt_pack=None,
         applied_prompts=decision["applied_prompts"],
         enhancement_active=True,
         resolved_refs=refs,
         **render_inputs,
     )
     ```

     then merges the decision payload into the returned `ui["h3_extender_state"][0]` with
     `enhancement_status: "done"` and the applied entries. `enhancement_active=True` is structural: an
     implementation cannot render enabled output while the renderer still believes it is Off, and the
     `**render_inputs` expansion is what makes the call constructible from `extend()`'s own
     parameters (a missing key is a `TypeError` at the call and an assertion failure in tests 11/18).
   - Errors are bounded: only the item-7 raise classes and the item-7 silent payload exit this
     function; no raw provider body, key, path, audio content or digest is ever put in the payload.

9. **Result shaping.** `_enhancement_ui_state(base_state, payload) -> dict` merges the payload into
   the `h3_extender_state[0]` mapping. `_blocked_result(ui_state, *, blocker, count=6)` returns
   `{"ui": {"h3_extender_state": [ui_state]}, "result": (blocker,) * count}` — the same six output
   positions as `RETURN_TYPES` (`extender.py:5394-5402`). The blocker instance is always
   `ExecutionBlocker(None)`: silent, so a successful Prepare can never surface as `execution_error`
   (P-spec-11). Because the blocker occupies all six output positions, the downstream Final Decode /
   export node receives blocked inputs and cannot run, so a Prepare pass can never write a video or
   start an export. Prepare and stale payloads also carry `"generated": []` and no `resume_nonce`,
   so the frontend never advances seeds for them.

10. **`INPUT_TYPES`** (`:5151-5392`) — **append** to `optional` after `continue_existing_video`
    (`:5379-5385`), preserving every existing socket/widget index (the file's own convention at
    `:5358` and `:5377-5378`):
    | name | type | default | notes |
    |---|---|---|---|
    | `enhancement_mode` | `list(pe.MODES)` | `"off"` | one discoverable mode control |
    | `scene_brief` | `STRING` multiline | `""` | one scene brief |
    | `enhancement_system_prompt` | `STRING` multiline | `""` | normally wired from the Prompt Library |
    | `enhancement_model` | `STRING` | `""` | the LLMModelPicker `model` STRING only; no base URL |
    | `enhancement_refresh` | `INT` min 0 | `0` | explicit user revision |
    | `enhancement_approval` | `STRING` | `""` | opaque one-shot identity; never trusted |
    `RETURN_TYPES`, `RETURN_NAMES`, `FUNCTION`, `OUTPUT_NODE` and `check_lazy_status`
    (`:5394-5431`) are unchanged. `NODE_CLASS_MAPPINGS`/`NODE_DISPLAY_NAME_MAPPINGS`
    (`:7202-7210`) are unchanged and no route is added or changed. Because the six keys are appended
    at the end of `optional`, the pre-change `required` key order is unchanged and the pre-change
    `optional` key order remains an unchanged prefix (the AC1 socket-position pin, test 19).

11. **`extend()`** (`:6081-6111`) — append the six keyword parameters **after `prompt=None` and
    before `**kwargs`** (`:6106-6110`), so every existing parameter, default and positional slot at
    `:6082-6110` is unchanged (no positional caller of `extend()` exists — grep over `tests/`, `*.py`
    and `web/`; F28): `enhancement_mode="off"`, `scene_brief=""`,
    `enhancement_system_prompt=""`, `enhancement_model=""`, `enhancement_refresh=0`,
    `enhancement_approval=""`.
    - Normalize the mode next to the other normalization at `:6112-6117`.
    - **Move two pure lines above the branch** (F02). `owner = str(unique_id if unique_id is not None
      else "h3_extender")` (today `:6142`) and `requested_export_profile =
      _final_decode_profile_from_prompt(prompt, owner)` (today `:6146`) become assignments placed
      immediately **before** the new branch, i.e. after `external_prompt_pack =
      _normalize_external_prompt_pack(prompt_pack)` (`:6134`). Both are side-effect free — `owner` is
      a `str(...)` of `unique_id`, and `_final_decode_profile_from_prompt` (`extender.py:3224-3259`)
      only reads the hidden `prompt` graph and returns a normalized profile — so the Off path keeps
      its values and its remaining order (the `:6135-6141` sync, the `:6143-6144` empty-signature
      reset and both dispatches run unchanged, just without recomputing those two names).
      `export_profile` is therefore reachable by the enabled branch, which returns before `:6146`.
    - **One call site.** Immediately after `_normalize_external_prompt_pack` (`:6134`) and **before**
      `_sync_clips_from_prompt_pack` (`:6135-6141`) and the branch dispatch (`:6148`/`:6179`):
      ```
      mode = _enhancement_mode(enhancement_mode)
      if mode != pe.MODE_OFF:
          return _extend_enhanced(
              extender_instance=self, mode=mode, owner=owner, clips=clips,
              generation_mode=generation_mode, motion_context=motion_context, run_mode=run_mode,
              prompt_pack_connected=external_prompt_pack is not None,
              refs_json=refs_json, ref_pack=ref_pack, kwargs=kwargs,
              brief=scene_brief, system_prompt=enhancement_system_prompt,
              model=enhancement_model, refresh_revision=enhancement_refresh,
              approval=enhancement_approval,
              cache_root=_ensure_cache_root(),
              manifest=(_ref2va_cache_state(owner) or {}).get("manifest") or {},
              render_inputs={
                  "model": model, "clip": clip, "vae": vae,
                  "audio_vae": kwargs.get("audio_vae"),
                  "run_mode": run_mode, "width": width, "height": height,
                  "ref_image_size": ref_image_size, "steps": steps,
                  "sampler_name": sampler_name, "scheduler": scheduler, "denoise": denoise,
                  "resolution_mode": resolution_mode, "megapixels": megapixels,
                  "refs_json": refs_json, "ref_pack": ref_pack,
                  "export_profile": requested_export_profile, "kwargs": kwargs,
                  "context_length": context_length,
                  "audio_context_length": audio_context_length,
                  "continue_existing_video": continue_existing_video,
                  "continue_video_resize": continue_video_resize, "sigmas": external_sigmas,
                  "refine_enabled": refine_enabled, "refine_scale": refine_scale,
                  "refine_steps": refine_steps, "refine_denoise": refine_denoise,
              },
              renderer=_run_ref2va_independent,
              blocker=_require_execution_blocker(),
              image_loader=<ref-bytes closure>,
              transport=None, env=None,
          )
      ```
      The dict literal is the **only** place the render-input mapping is built, so test 18 can pin
      each key's value expression by AST and check the key set against
      `inspect.signature(ref2va_independent.run)`; `cache_root`/`manifest` use the bound names from
      item 8 (`_ensure_cache_root()`, `_ref2va_cache_state(...)`), never a module object (F20). This
      ordering is the AC1 no-call oracle: the key is not read, no request is built, nothing is
      sampled, a wired Prompt Pack is refused before it can synchronize clip text, and the enabled
      path can never reach the Off dispatch. The `@_capture_full_batch_project` decorator
      (`:6080`) is safe for the blocked result: `_capture_full_batch_project`
      (`extender.py:5053-5117`) returns early when `result["result"][0]` is not a dict
      (`:5069-5071`), and a blocker instance is not a dict.
    - Off: the remainder of `extend()` and both branch dispatches are byte-identical to today. No
      enhancement helper, no record read, no cache-root touch.
    - Enabled: the orchestrator (item 8) owns everything after the gate.
    - Do not add a second enabled-mode code path, a route, or an Off-side call into any enhancement
      helper.

12. **Declared soft-constraint deviation (F15).** `check_lazy_status` (`:5408-5431`) is left
    unchanged, so a Review-first Prepare still resolves the lazy Ref2VA `model` input and the host
    may load the ~23 GB checkpoint before `extend()` runs. The spec's SHOULD ("avoid loading heavy
    model inputs in a review-only run where normal lazy support permits it") is therefore **not**
    met. Rationale: `check_lazy_status` receives only `generation_mode` and the two model inputs, so
    gating the Ref2VA `model` on a non-lazy `enhancement_mode` would change lazy evaluation for the
    Off path and for every enabled render as well, which the Off-compatibility constraint forbids;
    the spec's binding minimum ("at minimum never enter sampling or video export on prepare") **is**
    met by the six silent blockers (item 9). This deviation is recorded here and in `CHANGES.md` by
    step 07 so it is visible to the user as a cost/latency, not a correctness, gap.

13. **Do not touch:** Final Decode, socket order, widget order, `store_*`/cache primitives, the
    legacy per-clip prompt write path, `_state_json`, `check_lazy_status`, or any core ComfyUI file.

## Files to Create/Modify

| File | Action |
|---|---|
| `extender.py` | modify |
| `tests/test_prompt_enhancement_flow.py` | create |

## Unit Test Requirements

Test type: `unit` for the pure functions and `integration`-shaped at the one injected provider
boundary; speed `fast`; determinism `deterministic`; no markers; no ComfyUI import, no torch.

Scaffolding: `ast.parse` `extender.py` and exec only the named module-level `FunctionDef`s plus the
needed `Assign` constants (the `tests/test_project_autosave.py:21-25` pattern). Namespace supplies:
the real `prompt_enhancement` module as `pe`, the real `ref2va_independent` module (imported at the
repo root; its module-level imports are stdlib only, so `import ref2va_independent` is safe and gives
the test `inspect.signature(ref2va_independent.run)`), `inspect`, `json`, `hashlib`, `time`, `os`,
`Path`, `Mapping`, a recording logger as `_LOG`, the numeric constants, `_state_json` (the real pure
serializer, AST-extracted or stubbed to a deterministic mapping), the AST-extracted ref helpers the
orchestrator reaches (`_parse_refs_json`, `_normalize_external_ref_pack`,
`_local_picture_slot_reservations`, `_sync_refs_from_ref_pack`, `_build_standalone_audio_clip_plan`,
`_send_extender_ref_pack_import`), and bound-name stubs for the step-02 seam the orchestrator calls by
its imported names (`_ref2va_readonly_audio_plan`, `_ref2va_slot_assignment`,
`_ref2va_media_accounting`, `_ref2va_preflight_media`, `_ref2va_assert_media_limit`) — the same names
`extender.py` binds, so the exec'd function never reaches a module object (F20) — plus
`_ensure_cache_root` (returns `tmp_path`) and `_ref2va_cache_state` (returns `{"manifest": {}}` or
`None`), a fake `_ExecutionBlocker` class that records `message`, a render spy as
`renderer`/`_run_ref2va_independent` recording every keyword **and validating it against
`inspect.signature(ref2va_independent.run)`**, a recording transport, and a `comfy.samplers` stub for
the `INPUT_TYPES` pin (test 19) supplying `SAMPLER_NAMES`/`SCHEDULER_NAMES`. `tmp_path` is the
`cache_root`.

### Test Scenarios

1. **Scope gate, no call (AC1 oracle, through the orchestrator).** For `mode ∈ {automatic,
   review_first}` × each of `{generation_mode="fl2va"}`, `{motion_context=True}`,
   `{run_mode="clip_by_clip"}`, `{prompt_pack_connected=True}`: `_enhancement_scope_error` returns a
   message naming the combination, and `_extend_enhanced` raises `pe.ConfigurationError` with the
   env mapping that raises on access untouched, the transport spy at zero calls, the render spy at
   zero calls, no record read (a non-existent `cache_root` stays absent) and no prompt-pack
   synchronization. For `mode="off"` all four combinations return `None`.
2. **Preflight before network.** A non-Validated clip whose accounting is 13 raises
   `pe.PreflightError` whose message equals the renderer's message; zero transport calls, zero
   render, no file under `cache_root`; a Validated clip at 13 does not raise.
3. **Prepare-only blocks rendering (Review first).** `kind == "prepare"`; `_blocked_result` returns
   exactly six outputs, each a blocker with `message is None`; the UI payload has
   `enhancement_status: "ready"`, the ordered entries, the identity, `generated == []`, and no
   `resume_nonce`; the render spy was never called.
4. **Identical re-queue makes zero calls and leaves the record untouched (F21).** Prepare twice with
   the same scene → the second run performs zero transport calls, returns the same identity and the
   same entries, and the record file bytes are **byte-identical** to the bytes captured after the
   first Prepare (hash both, assert equality; a rewrite would change the identity and the coverage).
   Test 22 repeats this as the dedicated regression.
5. **Lock-only change keeps identity and approval.** Prepare → mark clip 1 Validated (it stays
   covered) → resolve again: zero calls, identical identity; supplying that identity as the approval
   yields `kind == "render"` with the same entries.
6. **Coverage expansion calls once for uncovered clips only.** Record covering clips 1, 3, 4 (clip 2
   excluded as Validated) → un-validate clip 2 → exactly one transport call whose recorded
   `requested_ids == ("clip2",)`; the merged record keeps clips 1/3/4 entries byte-identical and
   produces a new identity.
7. **True base edit / explicit refresh.** A brief, system-prompt, model, clip name/duration/order,
   reference-content or audio-selection change each yields `action == "full"` and one call covering
   every eligible clip; `refresh_revision` increment does the same with otherwise identical inputs.
8. **Audio-only replacement, zero calls (AC3).** Unchanged base inputs but a different effective
   selected audio value (renderer-side fact) → `kind == "render"` with zero transport calls.
9. **Stale approval categories come from the persisted record (F01).** Prepare (so a record exists),
   then change the brief, then submit the old identity: `kind == "stale"`, zero transport calls,
   zero render, six silent blockers, `enhancement_change_categories == ("brief",)` — computed from
   the record's stored digests, so this test fails if the record does not persist them — and the
   payload marks the old entries superseded. The same case with **no** record present (approval
   supplied against an empty `cache_root`) yields `("inputs changed",)`.
10. **Linked upstream change invisible to the UI.** Change `enhancement_system_prompt` between
    prepare and approval → stale with `("system prompt",)`; change `enhancement_model` → stale with
    `("model",)`; change a proposal-affecting reference → stale with `("clips/references",)`.
11. **Composed end-to-end down to the render spy (AC4).** Through `_extend_enhanced`: prepare (1
    call, `ready`) → edit a proposal-affecting reference → approve the old identity (stale, 0 calls,
    0 render) → ordinary Queue (re-prepare, 1 call, `ready`) → approve (0 calls) → render. Assert the
    exact per-stage call counts **and** that the render spy was called exactly once with
    `enhancement_active is True`, `resolved_refs` identical to the resolved refs, and
    `applied_prompts` equal to exactly the reviewed entries — no more, no fewer. The spy validates its
    keyword set against `inspect.signature(ref2va_independent.run)`: **no required (default-less)
    keyword may be missing and no unknown keyword may arrive**, so an incomplete renderer call fails
    here (`TypeError`-equivalent assertion) instead of passing on a permissive `**kwargs` recorder
    (F02).
12. **Automatic.** One call and `kind == "render"` in the same execution with no approval; an
    unchanged retry performs zero calls; the same signature-checked handoff is asserted here too.
13. **Fail-closed (the item-7 table).** A `ValidationError` (e.g. generated `<Audio 2>` outside the
    fixed selection) and a `ProviderError` each produce `kind == "error"` with a bounded message
    containing no key/path, no record written, no render; a post-validation `PreflightError`, an
    accounting callback that raises the renderer's raw `ValueError` (the closure must convert it to
    `pe.PreflightError`, so the test asserts a **raise**, never `kind: "error"`, F27), and a
    record-write failure each **raise** with the renderer's message.
14. **Disabled state is a no-op.** With `mode="off"`, `_resolve_enhancement_execution` returns
    `{"kind": "off"}` against a non-existent `cache_root` and an env mapping that raises on access:
    no directory created, no transport call, and no state mutation.
15. **Tag-syntax parity.** For a fixture prompt, the slot sets matched by `pe.PICTURE_TAG_RE`,
    `pe.VIDEO_TAG_RE`, `pe.AUDIO_TAG_RE` equal those matched by the module constants at
    `extender.py:2131` and `:2428-2430` (extracted by AST).
16. **Blocked-result shape stability.** `_blocked_result` returns `RETURN_TYPES`-length results for
    count 6 and never sets `execution_error`-producing messages (all blocker messages are `None`).
17. **Empty eligible set makes no paid call (F10).** All clips Validated, an existing record, then
    (a) Automatic → zero transport calls, `kind == "render"`, `applied_prompts == {}`, and the
    render spy still invoked (so the export path proceeds exactly as Off); (b) Review first → zero
    calls, `kind == "prepare"`, `ready` with zero entries; (c) with **no** record → still zero calls
    (the `full` verdict requests no ids), an empty-entry proposal is written bound to the current
    base, and a second Queue reuses it with zero calls. Never `kind == "error"`.
18. **`extend()` call-site + render-input pin (F02, static).** AST-extract `MiniMaxH3Extender.extend`
    and assert without executing it: exactly one `_extend_enhanced(...)` call; it is guarded by a
    comparison of the normalized mode against Off; its position is after
    `_normalize_external_prompt_pack(...)` and **before** `_sync_clips_from_prompt_pack(...)` and
    `_extend_fl2va(...)`, and before the `_run_ref2va_independent(...)` dispatch call; its keywords
    include `renderer=`, `blocker=`, `image_loader=`, `cache_root=`, `manifest=`, `transport=` and
    `env=`; the two moved pure assignments — `owner = str(unique_id ...)` and
    `requested_export_profile = _final_decode_profile_from_prompt(prompt, owner)` — appear **before**
    the `_extend_enhanced(...)` call (so `render_inputs["export_profile"]` is reachable); `render_inputs=` is a **dict literal** whose keys are every `run()` parameter that the
    orchestrator does not pass explicitly — checked dynamically against
    `inspect.signature(ref2va_independent.run)` minus the leading positional (`extender_instance`) and
    minus `{owner, clips, active_prompt_pack_signature, prompt_pack_imported, external_prompt_pack,
    applied_prompts, enhancement_active, resolved_refs}` — and pin the value expression of each key
    against the documented source (`Name` nodes named exactly as the `extend()` parameter for the 21
    same-named keys; `kwargs.get("audio_vae")`, `requested_export_profile`, `kwargs`,
    `continue_existing_video`, `continue_video_resize` and `external_sigmas` for the six exceptions).
    Then exec the AST of `_extend_enhanced` and assert the `renderer(...)` call's keywords are exactly
    the eight explicit names plus a `**render_inputs` expansion, with `enhancement_active` the literal
    `True`. Together with scenario 11 this closes "the seam cannot construct `run()`", "the handoff
    omits a required argument" and "`extend()` forgets to call the orchestrator or calls it after the
    prompt-pack sync".
19. **`INPUT_TYPES` socket-order pin (F06b, AC1 "preserves existing socket positions").** Extract
    `MiniMaxH3Extender.INPUT_TYPES` by AST, exec it with the `comfy.samplers` stub, the module-level
    assignments it reads, and `cls` bound to the class object. Assert: (a) the `required` key order
    equals the pinned pre-change required order **exactly** (a literal list recorded in the test from
    `extender.py:5151-5392` at pin `b1ddb52`); (b) the pinned pre-change `optional` key order is an
    unchanged **prefix** of the new `optional` order, so every pre-existing socket keeps its index
    (including `ref_pack`, `prompt_pack`, `sigmas` and `continue_existing_video`); (c) the six new
    keys come after every pre-existing optional key; (d) `hidden` is unchanged; (e)
    `enhancement_mode`'s option list is exactly `["off", "automatic", "review_first"]` with default
    `"off"`, and the other five new inputs match the item-10 table (type, default, bounds).
20. **Stale categories stay closed-vocabulary.** Injecting an unexpected digest key or a component
    map with a missing key yields `("inputs changed",)` in the payload, never free text, and no
    payload string ever contains the brief, the system prompt or the model string.
21. **No unbound module attribute on the enabled path (F20).** Static, over the parsed `extender.py`:
    collect the module-level bound names from its top-level `Import`/`ImportFrom` statements (they
    include `_ensure_cache_root` from `.motion_context_disk` and, after this step,
    `_ref2va_cache_state` from `.ref2va_independent`), then walk the AST of `MiniMaxH3Extender.extend`
    and of `_extend_enhanced` and assert that **no** `Attribute` node has a bare `Name` base that is
    not bound (module-level name, parameter, local, comprehension target, or builtin), and
    specifically that neither `motion_context_disk` nor `ref2va_independent` appears as such a base
    anywhere in either function. Assert also that `_ref2va_cache_state` is imported from
    `.ref2va_independent` with exactly that alias. This test fails on the pre-amendment text
    (`motion_context_disk._ensure_cache_root()`, `ref2va_independent.cache_state(...)` and
    `ref2va_independent.readonly_audio_plan(...)`).
22. **A reuse pass never rewrites the record (F21).** Prepare (one provider call) → capture the record
    file bytes and `pe.read_proposal(...)` → Prepare again with identical inputs → assert zero
    transport calls, the same identity, `kind == "prepare"`, `pe.read_proposal(...)` equal to the
    captured proposal **and the record file bytes identical** (a rewrite would drop coverage) → a
    third Queue still makes zero calls and reports the same identity and entries → then un-validate
    one previously excluded clip and assert exactly **one** supplemental call for that clip only (a
    corrupted record would have produced a full re-request for every clip).

### Dependencies to Mock

- One provider boundary: a recording transport passed as `transport=` (plus a plain-dict `env`, and
  a raising mapping for the no-read assertions).
- One render boundary: the render spy passed as `renderer=`.
- One blocker seam: the fake `_ExecutionBlocker` passed as `blocker=`.
- Filesystem: `tmp_path` for the proposal record directory only.
- No ComfyUI, no torch, no GPU, no live server, no browser.

### Run Command

```
python -m pytest tests --confcutdir tests -p no:cacheprovider -q --tb=short -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal
```

(targeted during the step: `python -m pytest tests/test_prompt_enhancement_flow.py -q`.)

## Test Ownership

group: extender-enhancement-lifecycle
action: create
contracts: AC1, AC2, AC3, AC4, AC6
files: tests/test_prompt_enhancement_flow.py

unit: python-extender-enhancement-flow
covers: extender.py (appended optional inputs and the pre-existing socket-order prefix pin, the render-input mapping from extend()'s named parameters into the full run() keyword set, unsupported-combination gate, enabled-mode scene resolution and preflight, proposal resolution/approval/stale/coverage lifecycle over the bounded record with digest-derived stale categories and a full/supplement-only write predicate, the zero-call empty-eligible rule, the single module-level enabled-mode orchestrator and its pinned call site, bound-name-only call-site expressions, silent blocked outputs, Automatic apply, renderer handoff)
consumers: the node's enabled modes; the Off compatibility path (must stay a no-op); the frontend contract (step 06)
build-units: tests/test_prompt_enhancement_flow.py

**Affected test paths:** `tests/test_prompt_enhancement_flow.py` (mode: add).

## Acceptance Criteria

1. Off performs no record read, no credential read, no request and no cache-root access; an old graph
   with omitted enhancement inputs reaches the original render path with identical behavior, and
   every pre-existing socket keeps its index (the prefix pin).
2. Every unsupported enabled combination fails with a named configuration error before the key is
   read, before a request is built and before sampling; the fake transport and render spy record
   zero calls.
3. Every non-Validated clip is preflighted with the renderer's accounting before network, approval
   or sampling, with the existing message text.
4. Prepare and stale passes return six silent blockers plus the UI payload; they never emit
   `execution_error` and never render.
5. Exactly one provider request per new proposal (or per coverage expansion, for the uncovered clips
   only); zero requests for reuse, stale, Off, unchanged retries, **and an empty eligible set**; a
   `reuse` pass writes **no** record (the bytes stay identical, so a later Queue still makes zero
   calls with the same identity); no silent mixing of old and new prompts.
6. Stale change categories are derived from the record's persisted component digests and are always
   closed-vocabulary.
7. The enabled branch exists once, is called from exactly one guarded site in `extend()` before the
   prompt-pack sync and the dispatch, and hands the renderer `applied_prompts` (exactly the reviewed
   entries), `enhancement_active=True` and `resolved_refs`. The handoff is **constructible**: the
   explicit keywords plus `render_inputs` cover every parameter of
   `ref2va_independent.run()`, asserted against `inspect.signature(run)` at runtime (test 11) and by
   the static pin (test 18), so an incomplete renderer call cannot pass the suite.
8. The enabled path evaluates only names bound in `extender.py`: no `motion_context_disk.<attr>` or
   `ref2va_independent.<attr>` expression exists in `extend()` or `_extend_enhanced`, and the
   `cache_state` / `readonly_audio_plan` / `resolve_clip_slot_assignment` / `clip_media_accounting` /
   `preflight_enabled_media` / `assert_clip_media_limit` names are imported into the module (test 21).
9. `extend()`'s six new parameters are appended after `prompt=None` and before `**kwargs`, so every
   existing parameter, default and positional slot is unchanged.
10. Node identity, `RETURN_TYPES`, output/socket order and `check_lazy_status` are unchanged; no new
    dependency and no core ComfyUI edit. The one declared deviation (lazy `model` load on a
    review-only Prepare) is recorded in item 12 and in `CHANGES.md`.
11. Existing Python and JavaScript suites stay green and unmodified.

## Premise references

P-spec-01, P-spec-06, P-spec-09, P-spec-10, P-spec-11.

## Boundary declaration

Durable/stateful boundary: the proposal record (read/write through step 01's store), one outbound
provider request (step 03's adapter), and the node's `ui` + blocked outputs. The credential is read
only when a request is required; the durable render cache is written by the renderer (step 04), not
here. Explicit N/A: no core ComfyUI change, no new route, no server replacement.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | `tests/test_project_autosave.py` (its `_capture_full_batch_project`/`_maybe_auto_save_project` extraction depends only on unchanged functions), `tests/test_project_seeds.py`, `tests/test_cross_volume_preview_restore.py`, and all six tracked `tests/*.test.mjs` files — in particular the `clips_json`/`refs_json`/seed widget semantics the frontend tests pin must remain valid because Off keeps the serialized state shape. Also preserves the `extend()` interface: every existing parameter, default and positional slot at `extender.py:6082-6110` stays identical (`owner` and `requested_export_profile` are only computed earlier, before the new branch, with the same expressions and no side effects) and the six enhancement parameters are appended after `prompt=None`, before `**kwargs` |
| Adds | appended optional inputs and their defaults plus the pre-existing socket-order prefix pin; the exact render-input mapping from `extend()`'s named parameters into the complete `run()` keyword set (asserted against `inspect.signature(run)` by the spy and the static pin); unsupported-combination gate with zero-call proof; enabled-mode scene resolution, read-only audio plan and media preflight; proposal resolution over the bounded record (reuse / coverage expansion / full, with request counts) and the `full`/`supplement`-only write predicate with a record-bytes readback; the empty-eligible zero-call rule; one-shot approval acceptance and stale rejection with digest-derived sanitized categories; silent blocked prepare/stale results; the single module-level orchestrator, its `extend()` call-site pin and the render handoff (`applied_prompts`, `enhancement_active=True`, `resolved_refs`); the bound-name (no module-object attribute) pin; the declared failure-shape table with the accounting-closure `ValueError` conversion; Automatic apply to an execution copy and UI payload; tag-syntax parity with conditioning |
| Harness-change | none |
| Quarantine | none |
