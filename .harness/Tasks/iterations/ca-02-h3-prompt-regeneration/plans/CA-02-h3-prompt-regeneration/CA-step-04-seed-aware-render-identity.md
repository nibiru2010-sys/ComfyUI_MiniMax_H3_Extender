# Step 04 — Seed-aware render identity, the bulk seed admission and the two seed halves

## Step metadata

- Plan step: 4 (id `CA02-04`)
- Wave: 3
- Complexity: `expert`
- Touches: `extender.py`, `ref2va_independent.py`, `tests/test_prompt_enhancement_render.py`, `tests/test_prompt_enhancement_flow.py`
- Depends on: 1, 3
- Dependency reason: behavior — the renderer needs the appended `bulk_randomize_seeds` widget (step 1) and the enabled-branch plumbing it rides on (step 3); resource — `extender.py` is shared with steps 1 and 3, and `tests/test_prompt_enhancement_flow.py` with steps 1 and 3.

## Objective

Make the computed-render cache identity depend on the sampler seed that this execution would actually apply, so a deliberately fresh seed can never reuse its old render, and make an explicit bulk-randomize request refuse to be answered by a legacy checkpoint that records no provenance — while leaving the ordinary Off legacy hard-reuse exactly as it is today. Record the seed that was actually used so the checkpoint stays reusable by exactly the executions that would re-apply it.

The second half of the rule (what advances a seed and when) is a client change owned by step 06; this step defines the identity contract it must satisfy and proves it renderer-side.

## Implementation Details

### File: extender.py (modify)

1. `extend`'s signature (`extender.py:6934-6970`) gains `bulk_randomize_seeds=False` immediately after `enhancement_approval=""` (matching the widget's position as the last optional input), and the existing normalisation block (`extender.py:6971-6976`) normalises it with `bool(...)`.
2. Forward the value into exactly two call sites:
   - the enabled branch's `render_inputs` mapping (`extender.py:7022-7050`) as `"bulk_randomize_seeds": bulk_randomize_seeds` — it reaches the renderer through the existing `**render_inputs` expansion (`extender.py:5924-5935`);
   - the Off independent-renderer dispatch (`extender.py:7099-7119`) as `bulk_randomize_seeds=bulk_randomize_seeds`.
3. Declared non-changes: the FL2VA dispatch (`extender.py:7068-7097`) and the Motion-Context-on sequential path (from `extender.py:7121`) are untouched. The Motion-context chain cache keeps its existing rules; the supported enhancement path is Ref2VA + Motion Off + full_batch, and `computed_reuse_decision` is the one computed-reuse gate in the product (`ref2va_independent.py:1044-1076`). Outside that path the toggle is disabled by the UI (step 06) and its behaviour is stated in the docs (step 08), never silently relied on.

### File: ref2va_independent.py (modify)

1. **Signatures.** `run` (`ref2va_independent.py:1121-1160`) gains the keyword `bulk_randomize_seeds=False` alongside the existing `applied_prompts` injection point (`ref2va_independent.py:1156`). No other parameter changes; the call contract stays exactly what `tests/test_prompt_enhancement_flow.py::test_extend_call_site_and_render_input_pin` pins apart from the one new key.
2. **One applied seed, used everywhere.** Inside the render loop, take the clip's sampler seed once (`applied_seed = cfg["seed"]`) and use that single value for the digest, for `e._sample_h3` (`ref2va_independent.py:1704-1714`), for the optional refine pass (`:1715-1728`), and for `store_segment(..., generation_seed=applied_seed)` (`:1730-1743`). The stored descriptor therefore records the seed that was actually sampled, and the provenance digest folds the same value, so the recorded `generation_seed` and the digest cannot disagree for any checkpoint this code wrote.
3. **Digest composition includes the effective sampler seed.** `PROVENANCE_VERSION` (`ref2va_independent.py:619`) becomes `2`. `clip_render_provenance` (`:944-1023`) gains a required `sampler_seed` argument and folds it into the canonical payload next to `"frames"` as its integer value. The function's existing unknown-identity contract is extended to the seed: a value that cannot be coerced to an integer makes it return `None` (deny reuse), exactly like today's unknown-identity cases at `:955-961`.
4. **The reuse predicate compares the seed this execution would apply.** `current_provenance` (`:1431-1440`) is computed with the same `applied_seed` the sampler will receive, so `provenance_matches` (`:1026-1041`) is a seed comparison as much as a prompt/reference comparison: a clip whose effective seed differs from the one its checkpoint recorded reads as `"provenance-mismatch"` and is discarded and rendered, and a clip whose seed is unchanged (a peer, a resumed clip, an approved proposal) reads as `"provenance-match"` and is reused.
5. **Bulk-randomize admission in the reuse gate.** `computed_reuse_decision` (`ref2va_independent.py:1044-1076`) gains the keyword `bulk_randomize=False` and keeps its closed reason vocabulary unchanged:
   - descriptor without `ENHANCED_MARKER` and `bulk_randomize` true → `(False, "legacy-unmarked")` — the legacy hard-reuse branch at `:1059-1060` is no longer taken when the user explicitly asked for fresh seeds;
   - descriptor without the marker and `bulk_randomize` false → unchanged `(True, "legacy-unmarked")` (Off keeps today's behaviour, per the spec's "otherwise retain legacy Off behavior");
   - a version-1 provenance record fails `provenance_matches` (`:1026-1041`) and reads as `"provenance-missing"` — the honest consequence of the version bump.
6. **Provenance is computed and consulted on a bulk-randomize pass.** `needs_provenance` (`:1364`) becomes true when enhancement is active, when the existing checkpoint carries the marker, **or** when `bulk_randomize_seeds` is set, so a bulk-randomize run computes `current_provenance` (`:1431-1440`) and reaches the gate (`:1442-1478`) instead of the unconditional hard-reuse shortcut; the discard path (`:1480-1499`) still discards exactly the one mismatching clip through the existing independent-cache path. Keep the "Off + legacy unmarked = hard reuse" branch (`:1454-1456`) reachable only when `bulk_randomize_seeds` is false.
7. **The seed advance rule this step relies on (owned by step 06).** The identity contract above is only correct if a seed changes exactly when a clip is actually rendered: an execution must advance the seed of a clip only when that clip was sampled in the submission, and must leave every clip the backend reported as reused (`generated` absent, `cached_clip_ids` present) or validated untouched. Step 06 implements that rule in `web/extender.js` and pins it; this step's contract states why: a peer whose would-apply seed is unchanged still matches its checkpoint, so resume and peer reuse survive, and only a clip whose own seed (or prompt/references) changed is re-rendered.
8. **Consequences, stated honestly (R1-B1).** (a) A checkpoint written by CA-01 (version-1 provenance, no seed in the digest) is distrusted once and that clip is re-rendered once — that is the only "once". (b) After that, a **deliberate new generation** re-renders the unvalidated clips whose per-clip policy advances their seed or whose inputs changed: that is the seed policy doing its job, not an upgrade cost. (c) An **approval of a current proposal** and a **resumed run** advance nothing, so they re-render only the clip whose prompt, references or seed actually changed and reuse every peer. (d) A prompt-only action changes no seed and no rendered cache.

### File: tests/test_prompt_enhancement_render.py (modify)

- Amend the module's pinned `PROVENANCE_VERSION` constant (`tests/test_prompt_enhancement_render.py:46`, asserted at `:591-594`) to `2` — mechanical.
- Extend `ProvenanceTests` (`:501-716`) and the `checkpoint` helper (`:1487-1506`) with the seed member; extend `RenderSeamHarness` (`:1065-1487`) and `RunSeamTests` (`:1514`) with the new keyword and with the applied-seed capture the harness already records through `_sample` (`:1364-1368`).
- The conditioning seam `_conditioning` (`:1351-1362`) already captures the prompt the encoder boundary receives; the new long-prompt oracle uses it.

### File: tests/test_prompt_enhancement_flow.py (modify — mechanical pin amendment only)

- `RENDER_INPUT_KEYS` (`tests/test_prompt_enhancement_flow.py:81-111`) gains `bulk_randomize_seeds`; the pin at `:1688-1701` then derives the same set from `ref2va_independent.run`'s signature automatically. Nothing else in this module changes; step 1 owns `NEW_INPUT_ORDER` at `:159-168` and step 3 owns the Automatic-reuse item at `:1350-1368`.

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
4. **Two consecutive submissions with the client's real advance between them (R1-B1c).** (a) *Peer reuse after a one-clip regeneration:* run 1 renders clips A and B with seeds S; a prompt-only regenerate replaces B's text with the client advancing no seed; the approval run applies the new proposal with unchanged seeds → A is reused (`provenance-match`, sampler not reached for A) and only B is re-rendered with its applied prompt. (b) *Resume after an interrupt:* an interrupted run leaves A's checkpoint at seed S and the client keeps S for A; the resumed run reuses A and renders only the remaining clip. Both are asserted at the run seam, not only at the pure gate.
5. **Explicit bulk randomize defeats a legacy checkpoint.** With `bulk_randomize_seeds=True`, a legacy checkpoint that carries no `ENHANCED_MARKER` is refused (`(False, "legacy-unmarked")`) and the clip is re-rendered; with `bulk_randomize_seeds=False` the same checkpoint is still hard-reused (`(True, "legacy-unmarked")`) — the Off parity that must survive.
6. **Version-1 records are not silently trusted.** A stored version-1 provenance reads as `"provenance-missing"`, so one re-render per previously enhanced clip is the declared upgrade cost.
7. **Recording.** A filled checkpoint records `generation_seed` equal to the seed passed to `_sample_h3` (the harness captures the sampled seed) and a version-2 provenance whose digest recomputes from the current inputs including that seed; the two values cannot disagree.
8. **Other clips are untouched.** A seed-driven re-render discards only the mismatching clip; peers keep their descriptors and bytes.
9. **Encoder-boundary full-prompt oracle (AC4, R1-B7).** An 8,000-character applied prompt containing markup-like characters, Unicode, newlines, sparse logical tags and a distinctive tail marker reaches the conditioning seam (`_conditioning`, `tests/test_prompt_enhancement_render.py:1351-1362`) **byte-identically** to the validated entry text, and `_remap_numbered_tags` (`extender.py:2502-2529`) transforms only the documented numbered-tag spans — a prompt whose only markup is non-numbered is returned unchanged apart from nothing at all, and the tail marker survives both the seam capture and the remap. The provenance digest computed from that same prompt also verifies, so no slice or normalisation sits between validated entry and conditioning.
10. **Plumbing.** `extend()` forwards `bulk_randomize_seeds` verbatim into the enabled branch's render inputs and into the Off independent-renderer call (pin assertion), and the FL2VA / Motion-on dispatch signatures are unchanged.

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
contracts: AC5 (seed-aware reuse, bulk override, distinct consecutive renders), AC4 (encoder-boundary full-prompt fidelity), AC1 (a prompt-only pass changes no seed and no rendered cache)
files: tests/test_prompt_enhancement_render.py

group: ca02-flow-render-input-pin
action: modify
contracts: AC5 (plumbing)
files: tests/test_prompt_enhancement_flow.py

unit: py-prompt-enhancement-render-provenance
covers: ref2va_independent.py (version-2 render provenance including the applied sampler seed, the recorded `generation_seed` used for the digest and the sampler, seed-aware computed reuse, bulk-randomize refusal of legacy unmarked checkpoints, one-clip discard and recording, the conditioning seam's byte-exact applied prompt), extender.py (bulk-randomize plumbing into the two Ref2VA call sites)
consumers: the Ref2VA independent renderer on Off and on the enabled path; the clip-card review flow whose "Applied" state depends on a truthful re-render; the client-side seed-advance rule of step 6
build-units: tests/test_prompt_enhancement_render.py

unit: py-ca02-flow-render-input-pin
covers: extender.py enabled-branch render-input mapping and its agreement with ref2va_independent.run's signature
consumers: every existing flow test that pins the render-input contract
build-units: tests/test_prompt_enhancement_flow.py

**Affected test paths:** `tests/test_prompt_enhancement_render.py` (mode: amend + add + replace-semantic), `tests/test_prompt_enhancement_flow.py` (mode: amend-mechanical).

## Acceptance Criteria

1. The computed-render digest contains the applied sampler seed: two renders of one clip with different seeds cannot be treated as the same checkpoint, and a seed mismatch re-renders that clip only.
2. A policy-respecting pair of consecutive submissions behaves as the rule requires: a one-clip regeneration plus approval reuses every peer and re-renders only the changed clip, and an interrupted run resumes without re-rendering the clips whose seeds and inputs did not change.
3. With the bulk override On, a legacy checkpoint that records no provenance is re-rendered instead of silently reused; with the override Off the same checkpoint is still reused exactly as today.
4. A stored version-1 provenance is never trusted, and the one-time re-render of each previously enhanced clip is recorded by the docs step as the only upgrade cost.
5. A filled checkpoint records the sampler seed it was sampled with and a version-2 provenance recomputable from the current inputs, and the two values agree.
6. An 8,000-character markup/Unicode/newline prompt with a tail marker reaches the conditioning seam byte-identically apart from the documented tag remap.
7. The seed remains absent from the proposal identity (`tests/test_prompt_enhancement.py:285-299` stays green).
8. The Python suite is green with zero failures and zero collection errors.

## Premise references

P-spec-04, P-spec-05, P-spec-11, P-spec-12, P-spec-14.

## Boundary declaration

Durable/stateful boundary: the persisted per-clip render cache descriptor (the segment manifest record written by `store_segment`, `ref2va_independent.py:272-330`) — its provenance version, digest composition and recorded `generation_seed` are what a later run is compared against, so previously written descriptors become non-reusable once and are then rewritten. Nothing in this step persists user media, credentials or network state; the seed comes from the card values the caller already passes.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | `tests/test_prompt_enhancement_render.py` — mechanical: the pinned `PROVENANCE_VERSION` constant (`:46`, asserted `:591-594`) becomes 2, and the provenance/checkpoint helpers gain the seed member. `tests/test_prompt_enhancement_flow.py::test_extend_call_site_and_render_input_pin` — mechanical: `RENDER_INPUT_KEYS` gains one key so the pinned set still equals the renderer signature |
| Replaces | `tests/test_prompt_enhancement_render.py::ProvenanceTests::test_provenance_digest_tracks_conditioning_inputs` (`:510-598`) — the seed-independence half (`:573-588`, "Neither the seed nor the proposal identity is an input") is replaced by the successor of scenario 1/7: the digest **does** cover the applied seed, the same seed reproduces the same digest, a different seed yields a different one, and the parameter list includes `sampler_seed`; the item's input-variant matrix and version-field assertions are preserved inside the successor. Retirement evidence — detection power: the old assertion could detect only a digest that unexpectedly changed on a re-seed; it could not detect the failure that matters now (a deliberately fresh seed silently reusing an old render). Why it existed: CA-01's client advanced every unvalidated clip's seed at each queue while the checkpoint reuse was deliberately seed-blind, so a seed in the digest would have re-rendered peers on every submission; the assertion pinned that design (`tests/test_prompt_enhancement_render.py:573-574`). Surviving proof: the successor plus scenarios 2–4 and 8 (seed-mismatch denial, peer reuse, resume) and `computed_reuse_decision`'s closed reason vocabulary; focused validation `python -m pytest tests/test_prompt_enhancement_render.py -q` shows the keeper green. |
| Preserves | `tests/test_prompt_enhancement_render.py::CLegacyAudioPlanParityTests` (legacy audio-plan parity, `:771-967`), the resolver/accounting/shared-signature suites (`:264-450`, `:716-770`), the Off legacy hard-reuse assertions, and every other test in `tests/test_prompt_enhancement_flow.py` |
| Adds | seed-in-digest and seed-mismatch denial; two consecutive submissions with the real client advance (peer reuse after a one-clip regeneration, resume after interrupt); explicit bulk-randomize refusal of legacy unmarked checkpoints with the Off parity case; version-1 record distrust; recording of the applied seed + version-2 provenance and their agreement; one-clip-only discard; the 8,000-character encoder-boundary full-prompt oracle with the documented-remap assertion; bulk-randomize plumbing pin |
| Harness-change | none (the existing synthetic seam harnesses are extended, no shared fixture is extracted) |
| Quarantine | none |

## Rollback

User-visible surface: clip cards keep their seeds, but the first render after this step re-renders every clip whose checkpoint was written by the previous provenance version, and a bulk-randomize request deliberately re-renders legacy checkpoints. Rollback is a `git revert`: old descriptors are still readable (they simply stop matching), and the reverse direction is also safe — version-2 descriptors are ignored by the previous code and re-rendered once. No user media or cache directory is deleted by either direction.
