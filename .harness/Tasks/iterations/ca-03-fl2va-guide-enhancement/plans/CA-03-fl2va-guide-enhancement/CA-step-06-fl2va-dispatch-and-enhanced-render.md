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
   - **renderer**: for `fl2va`, a new module-level `_render_fl2va_enhanced(extender_instance, *, owner, clips, applied_prompts, applied_guide_frames, render_inputs)` that calls `extender_instance._extend_fl2va(...)` with the enhanced arguments plus the existing render inputs; for `ref2va`, `_run_ref2va_independent`, unchanged.
   - The Ref2VA branch's arguments, order and behaviour are byte-identical to today.

2. **`_resolve_enhancement_execution` becomes store-aware without changing its Ref2VA behaviour.** Add two keyword parameters with defaults that preserve every existing caller and test: `store=None` (a small mapping of `{"read": callable, "write": callable, "identity": callable}`; `None` means the existing Ref2VA proposal store functions `pe.read_proposal` / `pe.write_proposal` / `proposal.identity`) and `cross_store_probe=None` (a callable returning the other mode's stored record identity, or `None`). The function structure, the zero-call rules, the Automatic token handling, the action plan and the payload shapes are unchanged; only the read/write calls and the approval comparison route through `store`.
   - **Cross-mode replay (A7.b):** on an approval carrier, if the selected store's record does not match the carried identity **and** `cross_store_probe()` returns a record whose identity equals the carried identity, the decision is a `ConfigurationError("replay", …)` naming the mode boundary — raised before any renderer or sampler call, with zero provider calls, no write, no admission and no head advance. The probe is `None` for the Ref2VA caller today, so Ref2VA behaviour does not change; the FL2VA caller passes a probe over the Ref2VA proposal store, and the Ref2VA caller (once the FL2VA record exists) passes a probe over the FL2VA record.

3. **The enhanced FL2VA render (`_extend_fl2va` extension).** Add keyword-only parameters with defaults, so the Off path keeps working unchanged: `applied_prompts=None`, `applied_guide_frames=None`, `enhancement_active=False`. Behaviour when `enhancement_active` is true:
   - **prompt**: the conditioning text and the refine prompt use `applied_prompts.get(clip_id)` when present, else today's `cfg.get("prompt", "")`; the approved text reaches `make_fl2va_conditioning(clip_text_encoder, vae, <approved text>, resolved_width, resolved_height, frame_count, first_frame=…, last_frame=…, guide_frames=…)` unchanged (no re-writing, no stripping, no second substitution — the substitution happened in step 03);
   - **guide frames**: `applied_guide_frames` is `clip_id -> {guide_id -> resolved_index}`; while building the per-clip `guide_frames` list (`extender.py:7174-7184`), a row whose `guide_id` is present takes that integer as its `frame_idx` and the `frame` tensor descriptor is the authored one; a row with no applied index keeps today's authored `frame_idx`; the row order stays card order, so First/Last-then-guides ordering and the absence of a guide picture ordinal are unchanged (`fl2va_engine.py:1275-1336`);
   - **no extra checks on `motion_context`**: the FL2VA path never inspects the dormant flag (it already does not); A7.a asserts the positive path with `motion_context=True`;
   - **one sample per clip**: unchanged sampling call; the renderer returns the ordinary result, which `_enhancement_render_result` merges with the `done` payload.
   - The Ref2VA renderer is never invoked on this path, the Ref2VA manifest is never read by it, and no `MiniMaxH3MotionContext*` node path is touched.

4. **`_extend_enhanced`'s render handoff.** The `decision[...]` render branch (`6400-6413`) keeps calling the selected renderer with the same keyword vocabulary (`owner`, `clips`, `active_prompt_pack_signature=""`, `prompt_pack_imported=False`, `external_prompt_pack=None`, `applied_prompts=…`, `enhancement_active=True`, `resolved_refs=refs`, `**render_inputs`); `_render_fl2va_enhanced` adapts those to `_extend_fl2va`'s own keyword set (it does not accept `resolved_refs`), and `_extend_fl2va` gains an accepted-and-ignored `resolved_refs` parameter defaulting to `None` so the handoff stays uniform without changing Ref2VA semantics.

5. **Base state and cache fields.** `_enhancement_base_state` and `_enhancement_cache_fields` already accept the manifest they are given; for FL2VA they now receive the FL2VA manifest, and `_enhancement_cache_fields` reads the same `segments` members (`clip_id`, `validated`, `computed`) the FL2VA manifest carries (`fl2va_engine.py:1417-1476`), so a blocked FL2VA pass reports `cached_clip_ids`/`validated_clip_ids`/`computed_clip_ids` correctly and never erases a computed checkpoint.

6. **Unchanged:** the Off FL2VA branch (`7632-7661`), the Ref2VA Motion-ON branch, the Off Ref2VA branch, the lazy hook, `check_lazy_status`, `_run_ref2va_independent`, the payload helper shapes (extended in step 09) and every existing route.

### File: tests/test_prompt_enhancement_render.py (modify)

Extend the existing render-seam module (its `RenderSeamHarness`, `_Recorder` and AST helpers are reused). Two named successors land here: `test_fl2va_dispatch_uses_fl2va_renderer_with_dormant_motion` and `test_cross_mode_approval_replay_is_refused`. The Automatic-fresh-run assertions for A4 also land here (the same module already owns the Automatic/render seam), using step 04's doubles.

## Files to Create/Modify

| File | Action |
|---|---|
| `extender.py` | modify |
| `tests/test_prompt_enhancement_render.py` | modify |

## Unit Test Requirements

Categorization: TestType `integration` (real dispatch and real `_extend_fl2va` control flow with doubled model/conditioner/sampler/transport) and `unit` for the pure selection helpers; Speed `fast`; Determinism `deterministic`; `tmp_path` cache roots; no quarantine.

### RED first (required before any implementation)

1. Author the two named successors plus the Automatic-fresh-run cases first.
2. Run `python -m pytest tests/test_prompt_enhancement_render.py -q -k "fl2va or cross_mode or automatic"` and record RED: today `_extend_enhanced` passes `renderer=_run_ref2va_independent` and the Ref2VA manifest for **every** enabled mode, so `test_fl2va_dispatch_uses_fl2va_renderer_with_dormant_motion` fails because the Ref2VA renderer was called (and, before step 05, because the gate refused FL2VA at all), and `test_cross_mode_approval_replay_is_refused` fails because no cross-store comparison exists.
3. Implement, then confirm GREEN together with the existing Ref2VA render seam tests (which must not move).

### Test Scenarios

1. **`test_fl2va_dispatch_uses_fl2va_renderer_with_dormant_motion`** (A7.a). With a synthetic no-weight host (step 04's `HostStandin`), `generation_mode="fl2va"`, `motion_context=True` (dormant) and a current approved FL2VA proposal: assert exactly one sample; the `ConditionerSpy` receives the approved prompt text byte-identically, `frame_count` 362 for clip 1 and 114 for clip 2, and the ordered resolved guide indices (114, 131, 264); the FL2VA manifest was read (its `build`/`segments` shape observed) and the Ref2VA cache state was never read; `_run_ref2va_independent` was never called; no Motion-context callback fired; and the dormant flag was **admitted**, never refused.
2. **A1 attachment roster through the dispatch.** The `LoaderSpy` reads the deduplicated set exactly once per distinct identity (the shared image attaching once) while each clip's conditioning keeps its native ordinal order — asserted from the spy's recorded call order plus the conditioner spy's First/Last presence flags, so the ordering claim is measured, not assumed.
3. **`test_cross_mode_approval_replay_is_refused`** (A7.b). A current Ref2VA proposal identity submitted with `generation_mode="fl2va"` → refused before any renderer/sampler/transport call, no write to the FL2VA record, no admission, head revision unchanged (read back from disk). Mirrored: a current FL2VA identity submitted on the Ref2VA path → the same refusal. A **current, matching** approval of the same mode is still admitted (the positive control that the refusal is not "any approval is refused").
4. **Automatic fresh run (A4 counter half).** With `mode="automatic"` and a fresh admitted run token: exactly one fake provider request; the sampler is invoked only after an accepted full `ok` answer; a refused, incomplete and invalid answer each produce zero renderer and zero sampler calls and no replacement record; a redelivered terminal token produces zero additional calls (reusing the existing terminal-marker behaviour through the FL2VA store).
5. **No Ref2VA regression.** Every existing test in the module stays green: the Off branches, the Motion-ON refusal, the render-seam recorder assertions, the AST-based dispatch pins (adapted only where the dispatch call site genuinely changed — a `Preserves` item and, if it must move, the change is declared as an amend in the deviation log rather than silently rewritten).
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

## Test Ownership

group: fl2va-dispatch-render
action: modify
contracts: A7.a, A7.b, A4 (one request, sampling only after an accepted full result), A1 (roster through the dispatch)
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
5. An Automatic FL2VA run makes exactly one provider request and starts sampling only after an accepted full result; every non-ok outcome renders nothing and publishes nothing.
6. The Off FL2VA, Off Ref2VA and Ref2VA Motion-ON branches are unchanged, and the Ref2VA render seam suite stays green.
7. The Python suite is green with zero failures and zero collection errors.

## Premise references

G6 (the single guarded call site and the hard-coded `renderer=_run_ref2va_independent`/Ref2VA manifest at `extender.py:7559-7620`, `7615`, `7584`; the Off FL2VA branch at `7632-7661`), G2/G3 (conditioning signature and guide ordering, `fl2va_engine.py:1247-1338`), G1 (`_duration_to_frames` at `7162`; the per-clip guide build at `7174-7184`), G5 (the computed branch this dispatch feeds), G11 (lazy hook unchanged). Spec: `## Outcome and scope` (Routing), `## Load, sample, and admission` (Admission boundary), `## Resolved invariants` 7 and 8, A7.a, A7.b, A4, A1.

## Boundary declaration

Durable/stateful boundary: **the FL2VA cache manifest and its segment descriptors** (read through `fl2va_cache_state`, written only by the renderer's own `store_fl2va_segment`/`cache_full_batch_fl2va_plan`) plus the **FL2VA record** read/written through the step-05 store. This step adds no writer of its own: the renderer keeps committing segments exactly as today, and the record writes remain the step-05 transitions. Atomicity/ownership of the record is inherited, and the cross-mode refusal is asserted by reading the persisted record back, not by trusting the return value.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | only if a pinned dispatch assertion in `tests/test_prompt_enhancement_render.py` (the AST checks on `_extend_fl2va` at `:2770-2778`) genuinely moves because the dispatch call site changed; the worker must report it under the progressive-discovery protocol and the orchestrator records it here before implementation continues. No other amend is planned |
| Replaces | none |
| Preserves | every existing test in `tests/test_prompt_enhancement_render.py` other than a declared dispatch pin: the resolver/accounting/audio-plan/provenance/shared-video/legacy-parity suites, the render-seam recorder assertions, the Off dispatch behaviour, the bulk-seed pins and the Motion-ON refusal; and every existing behaviour of `_resolve_enhancement_execution` on the Ref2VA path (all its tests stay green untouched) |
| Adds | `test_fl2va_dispatch_uses_fl2va_renderer_with_dormant_motion`, `test_cross_mode_approval_replay_is_refused` (both named successors), the A1 roster-through-dispatch assertions, the Automatic-fresh-run counters, the blocked-FL2VA cache-set payload, and the pure selection-helper cases |
| Harness-change | none (consumes step 04's fixture/stand-in host) |
| Quarantine | none |

## Rollback

Reverting restores `renderer=_run_ref2va_independent` and the Ref2VA manifest for every enabled mode and removes `_extend_fl2va`'s enhanced parameters and the cross-store probe. Every FL2VA cache segment written by this step is an ordinary FL2VA segment that the Off path already understands (nothing new is persisted before step 07 adds provenance), so no cache migration is needed. An FL2VA approval submitted after the revert is refused by step 05's gate-independent admission path rather than rendered — the safe failure direction.
