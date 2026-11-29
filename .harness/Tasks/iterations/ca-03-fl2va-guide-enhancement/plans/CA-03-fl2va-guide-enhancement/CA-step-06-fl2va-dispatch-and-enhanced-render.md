# Step 06 — FL2VA enablement dispatch and the enhanced render

## Step metadata

- Plan step: 6 (id `CA03-06`)
- Wave: 2 (backend integration)
- Complexity: `frontier`
- Touches: `extender.py`, `tests/test_prompt_enhancement_render.py`
- Depends on: step 05
- Dependency reason: `behavior+resource` — needs the FL2VA record/head decision fields and serializes on `extender.py`
- Parallel: none (level B of wave 2)

## Objective

Route an admitted enhanced FL2VA action to the FL2VA cache manifest, the FL2VA conditioner (`make_fl2va_conditioning`) and the FL2VA renderer, by `generation_mode` alone — so the Ref2VA manifest, `_run_ref2va_independent` and the Ref2VA Motion path are never used for an enhanced FL2VA render, a dormant `motion_context` is admitted, and a current approval replayed across modes is refused with zero provider calls, zero samples, no write, no admission and no head advance.

## Implementation Details

### File: extender.py (modify)

1. **Mode-aware store and manifest selection in `_extend_enhanced`.** Today the enabled branch hard-codes `manifest=(_ref2va_cache_state(owner) or {}).get("manifest") or {}` (`extender.py:7584`) and `renderer=_run_ref2va_independent` (`7615`) for every enabled mode. Change:
   - compute `enhanced_mode = "fl2va" if str(generation_mode).strip().lower() == "fl2va" else "ref2va"` once, from the same value the Off dispatch already uses at `7632`;
   - **manifest**: for `fl2va`, the read-only `fl2va_engine.fl2va_cache_state(owner)` (`fl2va_engine.py:1557-1578`) manifest (an absent/None state means `{}`, exactly as the Ref2VA case does today); for `ref2va`, the existing `_ref2va_cache_state` call, unchanged;
   - **renderer**: for `fl2va`, a new module-level `_render_fl2va_enhanced(...)` adapter that calls `extender_instance._extend_fl2va(...)` (its exact 37-keyword signature and 32-parameter forwarding list are specified in item 4); for `ref2va`, `_run_ref2va_independent`, unchanged.
   - The Ref2VA branch's arguments, order and behaviour are byte-identical to today.

2. **`_resolve_enhancement_execution` becomes store-aware without changing its Ref2VA behaviour.** Add two keyword parameters with defaults that preserve every existing caller and test: `store=None` (a small mapping of `{"read": callable, "write": callable, "identity": callable}`; `None` means the existing Ref2VA proposal store functions `pe.read_proposal` / `pe.write_proposal` / `proposal.identity`) and `cross_store_probe=None` (a callable returning the other mode's stored record identity, or `None`). The function structure, the zero-call rules, the Automatic token handling, the action plan and the payload shapes are unchanged; only the read/write calls and the approval comparison route through `store`.
   - **Cross-mode replay (A7.b):** on an approval carrier, if the selected store's record does not match the carried identity **and** `cross_store_probe()` returns a record whose identity equals the carried identity, the decision is a `ConfigurationError("replay", …)` naming the mode boundary — raised before any renderer or sampler call, with zero provider calls, no write, no admission and no head advance. The probe is `None` for the Ref2VA caller today, so Ref2VA behaviour does not change; the FL2VA caller passes a probe over the Ref2VA proposal store, and the Ref2VA caller (once the FL2VA record exists) passes a probe over the FL2VA record.

3. **The enhanced FL2VA render (`_extend_fl2va` extension) — fail-closed, no authored fallback.** Add keyword-only parameters with defaults, so the Off path keeps working unchanged: `applied_prompts=None`, `applied_guide_frames=None`, `enhancement_active=False`. Behaviour when `enhancement_active` is true:
   - **prompt**: the conditioning text and the refine prompt use `applied_prompts[clip_id]`; the approved text reaches `make_fl2va_conditioning(clip_encoder, vae, <approved text>, resolved_width, resolved_height, frame_count, first_frame=…, last_frame=…, guide_frames=…)` unchanged (no re-writing, no stripping, no second substitution — the substitution happened in step 03). **There is no authored fallback**: when `enhancement_active` is true and `applied_prompts` has no entry for a clip that the decision claims to render, the render refuses before any conditioning or sampling (the earlier plan's `else today's cfg.get("prompt","")` is withdrawn, review finding R1-B7).
   - **guide frames**: `applied_guide_frames` is `clip_id -> {guide_id -> resolved_index}`. A clip whose entry declares guide rows must supply an applied index for **every** declared movable row; a missing one refuses the render (never "keeps today's authored `frame_idx`", which could silently render a different schedule). While building the per-clip `guide_frames` list (`extender.py:7174-7184`), the applied integer becomes that row's `frame_idx` and the `frame` tensor descriptor stays the authored one; the row order stays card order, so First/Last-then-guides ordering and the absence of a guide picture ordinal are unchanged (`fl2va_engine.py:1275-1336`).
   - **immutable handoff**: the render decision carries a complete, immutable bundle — approved text per clip, role/ordinal image roster per clip, and resolved guide indices per clip — produced by the decision step from the record; the renderer receives it as values and mutates no authored prompt, guide row or saved workflow (spec §Atomic review). A bundle missing any of those members for an admitted clip is a refusal, so a partially-authored fallback can never render.
   - **no extra checks on `motion_context`**: the FL2VA path never inspects the dormant flag; A7.a asserts the positive path with `motion_context=True`.
   - **one sample per clip**: unchanged sampling call; the renderer returns the ordinary result, which `_enhancement_render_result` merges with the `done` payload.
   - The Ref2VA renderer is never invoked on this path, the Ref2VA manifest is never read by it, and no `MiniMaxH3MotionContext*` node path is touched.

4. **`_extend_enhanced`'s render handoff: the adapter's exact signature and forwarding list (R2-B2).** The render branch (`extender.py:6400-6413`) calls `renderer(extender_instance, owner=…, clips=…, active_prompt_pack_signature="", prompt_pack_imported=False, external_prompt_pack=None, applied_prompts=decision["applied_prompts"], applied_guide_frames=…, enhancement_active=True, resolved_refs=refs, **render_inputs)`, where `render_inputs` is the 28-key dict built at `extender.py:7585-7614`. The module-level adapter must therefore accept exactly those **37 keyword parameters** and nothing else:
   - **Signature (exact, no `**kwargs`):** `def _render_fl2va_enhanced(extender_instance, *, owner, clips, active_prompt_pack_signature, prompt_pack_imported, external_prompt_pack, applied_prompts, applied_guide_frames, enhancement_active, resolved_refs, model, clip, vae, audio_vae, run_mode, width, height, ref_image_size, steps, sampler_name, scheduler, denoise, resolution_mode, megapixels, refs_json, ref_pack, export_profile, kwargs, context_length, audio_context_length, continue_existing_video, continue_video_resize, sigmas, refine_enabled, refine_scale, refine_steps, refine_denoise, bulk_randomize_seeds)`. With no `**kwargs` passthrough, an unexpected member is a `TypeError` at the adapter instead of a silently dropped render input.
   - **Forwards exactly the 32 parameters `_extend_fl2va` declares** after item 3's extension (its existing 29 at `extender.py:6842-6874` plus `applied_prompts`, `applied_guide_frames`, `enhancement_active`), explicitly and by name: `owner`, `clips`, `active_prompt_pack_signature`, `prompt_pack_imported`, `external_prompt_pack`, `model`, `fl2va_model`, `clip`, `vae`, `audio_vae`, `run_mode`, `width`, `height`, `steps`, `sampler_name`, `scheduler`, `denoise`, `resolution_mode`, `megapixels`, `export_profile`, `context_length`, `audio_context_length`, `continue_existing_video`, `continue_video_resize`, `sigmas`, `refine_enabled`, `refine_scale`, `refine_steps`, `refine_denoise`, `applied_prompts`, `applied_guide_frames`, `enhancement_active`.
   - **`fl2va_model` is derived, not accepted:** `fl2va_model=kwargs.get("fl2va_model")`, exactly as the Off FL2VA dispatch reads it (`extender.py:7640`). The adapter does not default it or take it as its own keyword; a `None` reaches `_extend_fl2va`, whose own `ValueError` (`extender.py:6875-6878`) names the missing input.
   - **Six accepted-but-deliberately-not-forwarded members, each with its reason:** `resolved_refs` (the Ref2VA ref-image list; FL2VA resolves First/Last from the clip cfg members `first_frame`/`last_frame`, `extender.py:6903-6912`), `ref_image_size`, `refs_json`, `ref_pack` (Ref2VA request-image plumbing with no FL2VA consumer), `kwargs` (read only for `fl2va_model`), and `bulk_randomize_seeds` (a Ref2VA sampling behaviour — FL2VA seeds are authored per clip and read as `cfg["seed"]` at `extender.py:7242` — whose name must not appear inside `_extend_fl2va`, AST pin at `tests/test_prompt_enhancement_render.py:2770-2772`).
   - **The subtraction is exact:** 37 accepted keywords − 6 deliberately not forwarded = 31 forwarded from the call site, plus the derived `fl2va_model` = the target's 32 parameters. Nothing the target needs is dropped; nothing it rejects is passed.
   - **Pins preserved:** the adapter is module-level, so `extend` still contains exactly one direct `_run_ref2va_independent` call and exactly one `_extend_fl2va` call (the Off dispatch at `extender.py:7633`), and `_extend_fl2va`'s source still contains no `bulk_randomize_seeds` (`tests/test_prompt_enhancement_render.py:2749-2782`).
   - **An oracle that fails today, at both levels:** (a) `test_fl2va_dispatch_uses_fl2va_renderer_with_dormant_motion` cannot reach its assertions because the five-parameter adapter raises `TypeError: _render_fl2va_enhanced() got an unexpected keyword argument 'model'` on the first admitted FL2VA dispatch (and today the Ref2VA renderer is selected anyway); (b) the new static test `test_fl2va_renderer_adapter_signature_matches_call_site_and_target` extracts, by AST, the `renderer(...)` keywords at `:6401-6412` and the `render_inputs` keys at `:7585-7614`, the adapter's parameter list and `_extend_fl2va`'s parameter list, and asserts accepted-set equality (37), forwarded-set coverage of all 32 target parameters, `fl2va_model` forwarded as `kwargs.get("fl2va_model")`, `bulk_randomize_seeds` accepted but absent from the forwarded call, and no `VAR_KEYWORD` in the adapter. It fails today on the very first assertion (5 declared vs 37 passed).

5. **Base state and cache fields.** `_enhancement_base_state` and `_enhancement_cache_fields` already accept the manifest they are given; for FL2VA they now receive the FL2VA manifest, and `_enhancement_cache_fields` reads the same `segments` members (`clip_id`, `validated`, `computed`) the FL2VA manifest carries (`fl2va_engine.py:1417-1476`), so a blocked FL2VA pass reports `cached_clip_ids`/`validated_clip_ids`/`computed_clip_ids` correctly and never erases a computed checkpoint.

6. **Unchanged:** the Off FL2VA branch (`7632-7661`), the Ref2VA Motion-ON branch, the Off Ref2VA branch, the lazy hook, `check_lazy_status`, `_run_ref2va_independent`, the payload helper shapes (extended in step 09) and every existing route.

### File: tests/test_prompt_enhancement_render.py (modify)

Extend the existing render-seam module (its `RenderSeamHarness`, `_Recorder` and AST helpers are reused). Three named oracles land here: `test_fl2va_dispatch_uses_fl2va_renderer_with_dormant_motion`, `test_cross_mode_approval_replay_is_refused`, and the static handoff-parity test `test_fl2va_renderer_adapter_signature_matches_call_site_and_target` (review finding R2-B2). The Automatic-fresh-run counter assertions (A4) do **not** land here: they need the admission path and are owned by step 09 (review finding R1-B8: a step's RED must not depend on code a later step produces).

## Files to Create/Modify

| File | Action |
|---|---|
| `extender.py` | modify |
| `tests/test_prompt_enhancement_render.py` | modify |

## Unit Test Requirements

Categorization: TestType `integration` (real dispatch and real `_extend_fl2va` control flow with doubled model/conditioner/sampler/transport) and `unit` for the pure selection helpers; Speed `fast`; Determinism `deterministic`; `tmp_path` cache roots; no quarantine.

### RED first (required before any implementation)

1. Author the two named successors plus the Automatic-fresh-run cases first.
2. Run `python -m pytest tests/test_prompt_enhancement_render.py -q -k "fl2va or cross_mode or automatic"` and record RED: today `_extend_enhanced` passes `renderer=_run_ref2va_independent` and the Ref2VA manifest for **every** enabled mode, so `test_fl2va_dispatch_uses_fl2va_renderer_with_dormant_motion` fails because the Ref2VA renderer was called (and, before step 05, because the gate refused FL2VA at all), `test_cross_mode_approval_replay_is_refused` fails because no cross-store comparison exists; and `test_fl2va_renderer_adapter_signature_matches_call_site_and_target` fails on the signature mismatch itself (5 declared parameters vs the 37 keywords the call site passes, with `bulk_randomize_seeds` in the forwarding list of a target that does not accept it).
3. Implement, then confirm GREEN together with the existing Ref2VA render seam tests (which must not move).

### Test Scenarios

1. **`test_fl2va_dispatch_uses_fl2va_renderer_with_dormant_motion`** (A7.a). With a synthetic no-weight host (step 04's `HostStandin`, whose recording renderer **calls through** to the real `_extend_fl2va`), `generation_mode="fl2va"`, `motion_context=True` (dormant) and one **uncached admitted clip** in the fixture — clip 1, 362 frames — with clip 2's descriptor deliberately marked already-cached and its peer disposition asserted explicitly (clip 2 is **not** resampled in this control; the assertion says so rather than leaving it unstated): assert exactly **one** sample in total; the `ConditionerSpy` receives the approved prompt text byte-identically, `frame_count` 362 for clip 1, and the ordered resolved guide indices 114/131/264; the FL2VA manifest was read (its `build`/`segments` shape observed) and the Ref2VA cache state was never read; `_run_ref2va_independent` was never called (recorded by the call-through wrapper, not by substituting a fake); no Motion-context callback fired; and the dormant flag was **admitted**, never refused. The test does not claim to prove dispatch through a replacement stub: the conditioner/sampler are the only doubles at the real code path.
2. **Fail-closed handoff.** With `enhancement_active=True` and an admitted clip whose `applied_prompts` entry is missing, or whose declared movable guide has no applied index, the render refuses before conditioning and before sampling (zero conditioner calls, zero samples, no cache write) instead of rendering the authored prompt — the negative that isolates the withdrawn fallback.
3. **A1 attachment roster through the dispatch.** The `LoaderSpy` reads the deduplicated set exactly once per distinct identity (the shared image attaching once) while each clip's conditioning keeps its native ordinal order — asserted from the spy's recorded call order plus the conditioner spy's First/Last presence flags, so the ordering claim is measured, not assumed.
4. **`test_cross_mode_approval_replay_is_refused`** (A7.b), at the seam step 05 can seed: a record of the other mode whose identity is presented to the selected store → refused before any renderer/sampler/transport call, no write to the FL2VA record, no admission, head revision unchanged (read back from disk). Mirrored both ways. A matching same-mode identity seeded by step 05's record writer is admitted (the positive control). The **issued-approval** replay (a token actually issued by an admission) is step 09's oracle, because it needs the admission path; this step's version must not depend on step-09 code (review finding R1-B8).
5. **No Ref2VA regression.** Every existing test in the module stays green unchanged: the Off branches, the Motion-ON refusal, the render-seam recorder assertions, and the AST dispatch pins (`:2770-2782`) — the adapter is a new module-level function, so the one direct `_run_ref2va_independent` call in `extend` and the `_extend_fl2va` no-`bulk_randomize_seeds` assertion both stay satisfied without any pin edit. A changed pin is a defect of this step, not an authorised amend.
6. **Blocked FL2VA pass reports the FL2VA cache sets.** A refused/stale FL2VA pass returns the blocked result whose state carries `cached_clip_ids`/`validated_clip_ids`/`computed_clip_ids` from the FL2VA manifest, and no `computed` checkpoint is erased by the payload.
7. **Pure selection helper.** The manifest-provider and renderer selection is a pure function of `generation_mode` with exactly two outcomes; an unknown/blank mode behaves as `ref2va` (today's behaviour) and never as FL2VA.

### Dependencies to Mock

The provider transport, the model/clip/vae/audio_vae objects, the conditioner (spy), the sampler (spy) and the image loader (spy). The record store, the manifest reader and the dispatch decision stay real.

### State Verification

The FL2VA record file is byte-identical after a cross-mode refusal; the head revision is read back from disk; the sample counter is exactly 1 on the admitting path and 0 on every refusal path; no Ref2VA cache directory is created by an FL2VA run.

### Run Command

```
python -m pytest tests/test_prompt_enhancement_render.py -q
python -m pytest tests -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal -q
python -m pytest tests -m "veryslow and not quarantine" -q
```

Every command above is a development run, not a gate receipt; a receipt-bearing run (any result recorded as evidence) follows D-16: one isolated child environment (`HOME`/`USERPROFILE`, `XDG_CACHE_HOME`, `TORCH_HOME`/`HF_HOME`, `TMP`/`TEMP` and the ComfyUI user root inside one run-temp root), **no** credential variable in the child, `H3_EXTENDER_SOURCE` pointed at the clean worktree, and a clean `git status --porcelain` with the delivered commit named. Step 15 reads such a receipt back and never re-runs the gate to substitute for a missing one.

## Test Ownership

group: fl2va-dispatch-render
action: modify
contracts: A7.a, A7.b (seam-level), A1 (roster through the dispatch), invariant 7
files: tests/test_prompt_enhancement_render.py

unit: py-fl2va-dispatch-render
covers: extender.py (mode-aware manifest/renderer selection in `_extend_enhanced`, `_render_fl2va_enhanced`, the store-aware `_resolve_enhancement_execution` with its cross-store probe, `_extend_fl2va`'s enhanced parameters and guide-index merge, the FL2VA manifest in the base/cache state)
consumers: the reuse/provenance step (07), the admission step (09), the guide-strip display (10)
build-units: tests/test_prompt_enhancement_render.py

**Affected test paths:** `tests/test_prompt_enhancement_render.py` (mode: add + amend where an existing dispatch pin genuinely moves, declared in the deviation log).

## Acceptance Criteria

1. An admitted enhanced FL2VA action selects the FL2VA manifest, `make_fl2va_conditioning` and the FL2VA renderer; the Ref2VA manifest, `_run_ref2va_independent` and the Ref2VA Motion path are never used for it.
2. The approved prompt and the merged guide indices reach the FL2VA conditioning boundary unchanged, and exactly one sample occurs.
3. A dormant `motion_context` (either value) is admitted and no FL2VA check rejects it.
4. A current cross-mode approval is refused with zero provider calls, zero samples, no write, no admission and no head advance, while a matching same-mode approval is still admitted.
5. The render handoff is fail-closed: an admitted clip with a missing approved-text entry or a missing applied index for a declared movable guide refuses before conditioning and sampling, with zero samples and no cache write; no authored-prompt fallback can render.
6. The Off FL2VA, Off Ref2VA and Ref2VA Motion-ON branches are unchanged, the AST dispatch pins at `tests/test_prompt_enhancement_render.py:2770-2782` still pass unedited, the Ref2VA render seam suite stays green, and the adapter's accepted set equals the call site's 37 keywords while its forwarded set covers all 32 `_extend_fl2va` parameters and excludes `bulk_randomize_seeds`.
7. The Python suite is green with zero failures and zero collection errors.

## Premise references

G6 (the single guarded call site and the hard-coded `renderer=_run_ref2va_independent`/Ref2VA manifest at `extender.py:7559-7620`, `7615`, `7584`; the Off FL2VA branch at `7632-7661`), G2/G3 (conditioning signature and guide ordering, `fl2va_engine.py:1247-1338`), G1 (`_duration_to_frames` at `7162`; the per-clip guide build at `7174-7184`), G5 (the computed branch this dispatch feeds), G11 (lazy hook unchanged). Spec: `## Outcome and scope` (Routing), `## Load, sample, and admission` (Admission boundary), `## Resolved invariants` 7 and 8, A7.a, A7.b, A4, A1.

## Boundary declaration

Durable/stateful boundary: **the FL2VA cache manifest and its segment descriptors** (read through `fl2va_cache_state`, written only by the renderer's own `store_fl2va_segment`/`cache_full_batch_fl2va_plan`) plus the **FL2VA record** read/written through the step-05 store. This step adds no writer of its own: the renderer keeps committing segments exactly as today, and the record writes remain the step-05 transitions. Atomicity/ownership of the record is inherited, and the cross-mode refusal is asserted by reading the persisted record back, not by trusting the return value.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none. The AST pins at `tests/test_prompt_enhancement_render.py:2770-2782` are **preserved exactly**: `extend` keeps its one direct `_run_ref2va_independent` call, and `_extend_fl2va` still contains no `bulk_randomize_seeds`. The module-level adapter is a new function, so it changes neither pinned call shape; the earlier plan's open-ended "amend the AST pin if it moves" is withdrawn (review finding R1-B1) |
| Replaces | none |
| Preserves | every existing test in `tests/test_prompt_enhancement_render.py` other than a declared dispatch pin: the resolver/accounting/audio-plan/provenance/shared-video/legacy-parity suites, the render-seam recorder assertions, the Off dispatch behaviour, the bulk-seed pins and the Motion-ON refusal; and every existing behaviour of `_resolve_enhancement_execution` on the Ref2VA path (all its tests stay green untouched) |
| Adds | `test_fl2va_dispatch_uses_fl2va_renderer_with_dormant_motion`, `test_cross_mode_approval_replay_is_refused` (both named successors, seeded through step 05's record writer), `test_fl2va_renderer_adapter_signature_matches_call_site_and_target` (the static handoff-parity oracle for R2-B2), the fail-closed-handoff negative, the A1 roster-through-dispatch assertions, the blocked-FL2VA cache-set payload, and the pure selection-helper cases |
| Harness-change | none (consumes step 04's fixture/stand-in host) |
| Quarantine | none |

## Rollback

Reverting restores `renderer=_run_ref2va_independent` and the Ref2VA manifest for every enabled mode and removes `_extend_fl2va`'s enhanced parameters and the cross-store probe. Every FL2VA cache segment written by this step is an ordinary FL2VA segment that the Off path already understands (nothing new is persisted before step 07 adds provenance), so no cache migration is needed. An FL2VA approval submitted after the revert is refused by step 05's gate-independent admission path rather than rendered — the safe failure direction.
