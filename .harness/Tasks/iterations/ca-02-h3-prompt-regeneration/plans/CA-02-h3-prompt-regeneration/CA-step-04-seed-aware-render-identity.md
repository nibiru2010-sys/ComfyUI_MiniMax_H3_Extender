# Step 04 — Seed-aware render identity and the bulk seed policy admission

## Step metadata

- Plan step: 4 (id `CA02-04`)
- Wave: 3
- Complexity: `expert`
- Touches: `extender.py`, `ref2va_independent.py`, `tests/test_prompt_enhancement_render.py`, `tests/test_prompt_enhancement_flow.py`
- Depends on: 1, 3
- Dependency reason: behavior — the renderer needs the appended `bulk_randomize_seeds` widget (step 1) and the enabled-branch plumbing it rides on (step 3); resource — `extender.py` is shared with steps 1 and 3.

## Objective

Make the computed-render cache identity depend on the sampler seed that will actually be used, so a fresh seed can never reuse its old render, and make an explicit bulk-randomize request refuse to be answered by a legacy checkpoint that records no provenance — while leaving the ordinary Off legacy hard-reuse exactly as it is today.

## Implementation Details

### File: extender.py (modify)

1. `extend`'s signature (`extender.py:6934-6970`) gains `bulk_randomize_seeds=False` immediately after `enhancement_approval=""` (matching the widget's position as the last optional input), and the existing normalisation block (`extender.py:6971-6976`) normalises it with `bool(...)`.
2. Forward the value into exactly two call sites:
   - the enabled branch's `render_inputs` mapping (`extender.py:7022-7050`) as `"bulk_randomize_seeds": bulk_randomize_seeds` — it reaches the renderer through the existing `**render_inputs` expansion (`extender.py:5924-5935`);
   - the Off independent-renderer dispatch (`extender.py:7099-7119`) as `bulk_randomize_seeds=bulk_randomize_seeds`.
3. Declared non-changes: the FL2VA dispatch (`extender.py:7068-7097`) and the Motion-Context-on sequential path (from `extender.py:7121`) are untouched. The Motion-context chain cache keeps its existing rules; the supported enhancement path is Ref2VA + Motion Off + full_batch, and `computed_reuse_decision` is the one computed-reuse gate in the product (`ref2va_independent.py:1044-1076`). This limitation is stated in the docs step rather than changed here.

### File: ref2va_independent.py (modify)

1. **Signatures.** `run` (`ref2va_independent.py:1121-1160`) gains the keyword `bulk_randomize_seeds=False` alongside the existing `applied_prompts` injection point (`ref2va_independent.py:1156`). No other parameter changes; the call contract stays exactly what `tests/test_prompt_enhancement_flow.py::test_extend_call_site_and_render_input_pin` pins apart from the one new key.
2. **Digest composition includes the effective sampler seed.** `PROVENANCE_VERSION` (`ref2va_independent.py:619`) becomes `2`. `clip_render_provenance` (`:944-1023`) gains a `sampler_seed` argument and folds it into the canonical payload next to `"frames"`; the value is the seed the sampler will actually receive for that clip (the same `cfg["seed"]` used at `:1708`, `:1724` and recorded at `:1740`). A seed that cannot be coerced to an integer makes the function return `None` (deny reuse, exactly like today's unknown-identity contract at `:955-961`).
3. **Bulk-randomize admission in the reuse gate.** `computed_reuse_decision` (`ref2va_independent.py:1044-1076`) gains the keyword `bulk_randomize=False` and keeps its closed reason vocabulary unchanged:
   - descriptor without `ENHANCED_MARKER` and `bulk_randomize` true → `(False, "legacy-unmarked")` — the legacy hard-reuse branch at `:1059-1060` is no longer taken when the user explicitly asked for fresh seeds;
   - descriptor without the marker and `bulk_randomize` false → unchanged `(True, "legacy-unmarked")` (Off keeps today's behaviour, per the spec's "otherwise retain legacy Off behavior");
   - a version-1 provenance record fails `provenance_matches` (`:1026-1041`) and reads as `"provenance-missing"` — the honest consequence of the version bump.
4. **Provenance is computed and consulted on a bulk-randomize pass.** `needs_provenance` (`:1364`) becomes true when enhancement is active, when the existing checkpoint carries the marker, **or** when `bulk_randomize_seeds` is set, so a bulk-randomize run computes `current_provenance` (`:1431-1440`) and reaches the gate (`:1442-1478`) instead of the unconditional hard-reuse shortcut; the discard path (`:1480-1499`) still discards exactly the one mismatching clip through the existing independent-cache path. Keep the "Off + legacy unmarked = hard reuse" branch (`:1454-1456`) reachable only when `bulk_randomize_seeds` is false.
5. **Recording.** `store_segment` keeps writing `generation_seed` (`ref2va_independent.py:304-305`, call at `:1740`) and now writes the version-2 provenance (`provenance_fields`, `:1079-1085`, call at `:1742`). Because the digest already contains the seed, the stored `generation_seed` and the digest cannot disagree for a checkpoint this code wrote.

### File: tests/test_prompt_enhancement_render.py (modify)

- Amend the module's pinned `PROVENANCE_VERSION` constant (`tests/test_prompt_enhancement_render.py:46`, asserted at `:591-594`) to `2` — mechanical.
- Extend `ProvenanceTests` (`:501-716`) and the `checkpoint` helper (`:1487-1506`) with the seed member; extend `RenderSeamHarness` (`:1065-1487`) and `RunSeamTests` (`:1514`) with the new keyword.

### File: tests/test_prompt_enhancement_flow.py (modify — mechanical pin amendment only)

- `RENDER_INPUT_KEYS` (`tests/test_prompt_enhancement_flow.py:81-111`) gains `bulk_randomize_seeds`; the pin at `:1688-1701` then derives the same set from `ref2va_independent.run`'s signature automatically. Nothing else in this module changes; step 1 owns its other amendment (`NEW_INPUT_ORDER` at `:159-168`).

## Files to Create/Modify

| File | Action |
|---|---|
| `extender.py` | modify |
| `ref2va_independent.py` | modify |
| `tests/test_prompt_enhancement_render.py` | modify |
| `tests/test_prompt_enhancement_flow.py` | modify (mechanical render-input key amendment) |

## Unit Test Requirements

Test type: `unit`; speed `fast`; determinism `deterministic`; no markers. The renderer seam is loaded through `load_seam()` (`tests/test_prompt_enhancement_render.py:114`), the run seam through `RenderSeamHarness` (`:1065`); all media is synthetic (`FakeVideo`/`FakeWaveform`/`FakeArray`, `:140-230`). No host, no GPU, no weights, no user media.

### Test Scenarios

1. **The digest covers the seed.** Two otherwise identical clips with different sampler seeds produce different provenance digests; the same seed reproduces the same digest; an uncoercible seed yields `None`.
2. **Seed mismatch denies reuse.** A checkpoint written with seed 7 is not reused when the clip's effective seed is 8 (`computed_reuse_decision` → `(False, "provenance-mismatch")`), and the run seam re-renders exactly that clip after discarding only its descriptor.
3. **Seed match allows reuse.** Same seed, same references, same prompt → `(True, "provenance-match")` and the sampler is not reached for that clip.
4. **Explicit bulk randomize defeats a legacy checkpoint.** With `bulk_randomize_seeds=True`, a legacy checkpoint that carries no `ENHANCED_MARKER` is refused (`(False, "legacy-unmarked")`) and the clip is re-rendered; with `bulk_randomize_seeds=False` the same checkpoint is still hard-reused (`(True, "legacy-unmarked")`) — the Off parity that must survive.
5. **Version-1 records are not silently trusted.** A stored version-1 provenance reads as `"provenance-missing"`, so one re-render per previously enhanced clip is the declared upgrade cost.
6. **Recording.** A filled checkpoint records `generation_seed` equal to the sampler seed and a version-2 provenance whose digest recomputes from the current inputs.
7. **Other clips are untouched.** A seed-driven re-render discards only the mismatching clip; peers keep their descriptors and bytes.
8. **Plumbing.** `extend()` forwards `bulk_randomize_seeds` verbatim into the enabled branch's render inputs and into the Off independent-renderer call (pin assertion), and the FL2VA / Motion-on dispatch signatures are unchanged.

### Dependencies to Mock

- Synthetic VIDEO/AUDIO arrays, a recording segment store, and `tmp_path` cache/manifest roots; no provider, no ComfyUI server, no model.

### Run Command

```
python -m pytest tests --confcutdir tests -p no:cacheprovider -q --tb=short -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal
python -m pytest tests -m "veryslow and not quarantine" -q
```

## Test Ownership

group: prompt-enhancement-render-provenance
action: modify
contracts: AC5 (seed-aware reuse and bulk override), AC1 (a prompt-only pass changes no seed and no rendered cache)
files: tests/test_prompt_enhancement_render.py

group: ca02-flow-render-input-pin
action: modify
contracts: AC5 (plumbing)
files: tests/test_prompt_enhancement_flow.py

unit: py-prompt-enhancement-render-provenance
covers: ref2va_independent.py (version-2 render provenance including the effective sampler seed, seed-aware computed reuse, bulk-randomize refusal of legacy unmarked checkpoints, one-clip discard and recording), extender.py (bulk-randomize plumbing into the two Ref2VA call sites)
consumers: the Ref2VA independent renderer on Off and on the enabled path; the clip-card review flow whose "Applied" state depends on a truthful re-render
build-units: tests/test_prompt_enhancement_render.py

unit: py-ca02-flow-render-input-pin
covers: extender.py enabled-branch render-input mapping and its agreement with ref2va_independent.run's signature
consumers: every existing flow test that pins the render-input contract
build-units: tests/test_prompt_enhancement_flow.py

**Affected test paths:** `tests/test_prompt_enhancement_render.py` (mode: amend + add), `tests/test_prompt_enhancement_flow.py` (mode: amend-mechanical).

## Acceptance Criteria

1. The computed-render digest contains the effective sampler seed: two renders of one clip with different seeds cannot be treated as the same checkpoint, and a seed mismatch re-renders that clip only.
2. With the bulk override On, a legacy checkpoint that records no provenance is re-rendered instead of silently reused; with the override Off the same checkpoint is still reused exactly as today.
3. A stored version-1 provenance is never trusted, and the resulting one-time re-render is recorded by the docs step as a known upgrade cost.
4. A filled checkpoint records the sampler seed it was sampled with and a version-2 provenance recomputable from the current inputs.
5. The seed remains absent from the proposal identity (`tests/test_prompt_enhancement.py:285-299` stays green).
6. The Python suite is green with zero failures and zero collection errors.

## Premise references

P-spec-05, P-spec-11, P-spec-12, P-spec-14.

## Boundary declaration

Durable/stateful boundary: the persisted per-clip render cache descriptor (the segment manifest record written by `store_segment`, `ref2va_independent.py:272-330`) — its provenance version and digest composition change, so previously written descriptors become non-reusable once and are then rewritten. Nothing in this step persists user media, credentials or network state; the seed comes from the card values the caller already passes.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | `tests/test_prompt_enhancement_render.py` — mechanical: the pinned `PROVENANCE_VERSION` constant (`:46`, asserted `:591-594`) becomes 2, and the provenance/checkpoint helpers gain the seed member. `tests/test_prompt_enhancement_flow.py::test_extend_call_site_and_render_input_pin` — mechanical: `RENDER_INPUT_KEYS` gains one key so the pinned set still equals the renderer signature |
| Replaces | none |
| Preserves | `tests/test_prompt_enhancement_render.py::CLegacyAudioPlanParityTests` (legacy audio-plan parity, `:771-967`), the resolver/accounting/shared-signature suites (`:264-450`, `:716-770`), the Off legacy hard-reuse assertions, and every other test in `tests/test_prompt_enhancement_flow.py` |
| Adds | seed-in-digest and seed-mismatch denial; explicit bulk-randomize refusal of legacy unmarked checkpoints with the Off parity case; version-1 record distrust; recording of seed + version-2 provenance; one-clip-only discard; bulk-randomize plumbing pin |
| Harness-change | none (the existing synthetic seam harnesses are extended, no shared fixture is extracted) |
| Quarantine | none |

## Rollback

User-visible surface: clip cards keep their seeds, but the first render after this step re-renders every clip whose checkpoint was written by the previous provenance version, and a bulk-randomize request deliberately re-renders legacy checkpoints. Rollback is a `git revert`: old descriptors are still readable (they simply stop matching), and the reverse direction is also safe — version-2 descriptors are ignored by the previous code and re-rendered once. No user media or cache directory is deleted by either direction.
