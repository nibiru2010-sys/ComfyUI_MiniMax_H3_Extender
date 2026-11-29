# Step 07 — Provenance-gated computed reuse, the versioned per-clip digest, and the applied-frame write

## Step metadata

- Plan step: 7 (id `CA03-07`)
- Wave: 2 (backend integration)
- Complexity: `expert`
- Touches: `extender.py`, `fl2va_engine.py`, `prompt_enhancement.py`, `tests/test_prompt_enhancement_render.py`
- Depends on: step 06
- Dependency reason: `resource` — same `extender.py` and `tests/test_prompt_enhancement_render.py`; `behavior` — needs the committed enhanced descriptor path from step 06
- Parallel: none (level C of wave 2)

## Objective

Close the FL2VA computed hard-reuse branch, which today compares no current input: gate it on a versioned per-clip digest over everything that reaches conditioning and sampling, and on a provenance member committed in the same atomic descriptor write as the segment — with a positive one-time migration for genuine legacy, a closed four-class footprint, and the authoritative applied guide frame recorded at the render commit or exact-match reuse commit so Fixed pinning has one legitimate source.

## Implementation Details

### File: fl2va_engine.py (modify)

1. **Constants.** `FL2VA_PROVENANCE_SCHEMA = 1`; `FL2VA_PROVENANCE_ORIGINS = ("legacy", "off", "enhanced", "unknown")`; `FL2VA_REUSE_DIGEST_SCHEMA = 2`; `PROVENANCE_MIGRATION_KEY = "provenance_migration"`.

2. **`fl2va_clip_reuse_digest(*, schema=FL2VA_REUSE_DIGEST_SCHEMA, final_text, first_asset, last_asset, guide_rows, frame_count, fps, width, height, seed, loras, sigmas, steps, sampler_name, scheduler, denoise, model_identity, encoder_identity, vae_identity) -> str`** — a pure sha256 over the canonical JSON of exactly those members. Rules:
   - `guide_rows` is the ordered list `[guide_id, frame_asset_identity, resolved_index]` in card order, so an index-only change (`131 -> 132`) changes the digest even when the text and every image are unchanged;
   - `first_asset`/`last_asset`/`frame_asset` are content identities; a role-bound peer image therefore participates;
   - `seed` is the effective seed this execution would apply;
   - `loras` and `sigmas` are included as ordered canonical values so effective LoRA and sigma changes miss;
   - `model_identity`/`encoder_identity`/`vae_identity` are **stable identities of the participating objects**; when a caller cannot supply one, it passes a per-call unique sentinel rather than a shared constant, so **unknown identity is a miss, never a match** (documented in the docstring and asserted by a test);
   - the digest never includes the proposal identity, the approval generation or any transient UI field.

3. **Provenance member and classes.**
   - `provenance_block(*, origin, digest=None) -> dict` returns `{"schema": 1, "origin": <origin>, "digest": <digest>} ` (digest omitted when `None`).
   - `provenance_origin(desc) -> str` classifies one descriptor: `"legacy"` when `provenance.origin == "legacy"`; `"off"`/`"enhanced"` accordingly; `"unknown"` for a missing member, an unreadable/non-mapping member, an unsupported `schema`, or an origin outside the closed set. A post-migration descriptor with no provenance is therefore `unknown`, never `legacy`.
   - `provenance_matches(desc, digest) -> bool` — true only for an `enhanced` descriptor whose stored `digest` equals the current digest **and** whose `origin` is `enhanced`; every other class returns `False` except that a `legacy` descriptor returns a distinct sentinel (`"legacy"`) so the Off caller can keep its old behaviour.

4. **`ensure_provenance_migration(owner_id) -> dict`** — the one-time, positive legacy stamping (D-6): reads the manifest (`_manifest_for_first`), returns unchanged when `manifest.get(PROVENANCE_MIGRATION_KEY) == 1`; otherwise stamps `provenance_block(origin="legacy")` on **every** descriptor that has no `provenance` member and is owned by the pre-iteration manifest (i.e. present in this manifest's `segments`), sets `manifest[PROVENANCE_MIGRATION_KEY] = 1`, and performs **one** atomic `_write_json_atomic`. Idempotent; a second call is a read-only no-op. Called at the top of `sync_fl2va_manifest` (`fl2va_engine.py:1366-1406`) so it completes before any enhanced write can occur.

5. **`store_fl2va_segment(...)` gains `provenance=None`** and commits it into the descriptor **before** the existing atomic manifest write (`fl2va_engine.py:1475-1499`), i.e. the segment and its provenance are always written together — there is no path that writes a segment and its provenance separately. A pre-existing descriptor's provenance is replaced in the same write, so a re-render re-labels the descriptor atomically.

6. **`cache_full_batch_fl2va_plan(...)` gains `expected_digest=None` and `require_provenance=False`** (defaults preserve today's Off behaviour): when `require_provenance` is true it returns the plan only for a descriptor whose `provenance_origin` is `enhanced`/`off` **and** whose stored digest equals `expected_digest`; otherwise it raises the existing "not cached" shape so the caller samples. A `legacy` descriptor under `require_provenance=False` keeps today's unconditional reuse.

7. **Unchanged:** `_invalidate_derived_preview`, `compact_fl2va_cache`, `drop_fl2va_cached_ids`, `set_fl2va_validation`, the continuity/meta helpers, `make_fl2va_conditioning`, `sync_fl2va_manifest`'s ordering/trimming semantics (only the migration call is prepended).

### File: extender.py (modify)

8. **The computed hard-reuse branch becomes provenance-gated.** At `extender.py:7105-7133` the condition `str(run_mode) == "full_batch" and cached and current_desc is not None and current_desc.get("computed") and not current_desc.get("validated")` gains the input comparison:
   - compute `expected_digest = fl2va_clip_reuse_digest(...)` from the exact inputs this clip would condition and sample with (the approved final text after substitution, the First/Last/guide asset identities, the ordered guide ids with their resolved indices, the aligned `frame_count`, `FPS`, the resolved width/height, the effective seed, the effective LoRAs and sigmas, the sampling inputs, and the stable identities of the participating model/encoder/VAE);
   - `origin = fl2va_engine.provenance_origin(current_desc)`;
   - reuse **only** when: `origin == "enhanced"` and the stored digest equals `expected_digest`; **or** `origin == "legacy"` and the run is Off (today's behaviour, unchanged); **or** `origin == "off"` and the stored digest equals `expected_digest`;
   - `origin == "unknown"` is a **miss in both paths**, and the descriptor is kept as a generation record that the next render replaces;
   - a `validated` clip keeps its hard skip before this branch (`7088-7103`): provenance never silently unlocks a Validated checkpoint.
   - A miss falls through to the sampler exactly as a non-computed clip does today (no retry, no clamp, no second provider call).
9. **The applied guide frame is recorded at the authoritative event.** After a clip's segment commit (`store_fl2va_segment` return) **or** an exact-match reuse commit, call one helper that writes, through the FL2VA record store, `applied[clip_id] = {guide_id: {"image_id": <asset identity>, "frame_idx": <resolved index>}}` for the rows that clip actually conditioned on. Never called from the approval path, the review display, a terminal UI status, an interrupted/unrendered clip, or a stale terminal callback.
10. **Off-path parity.** The Off FL2VA branch (`7632-7661`) is not re-routed: it keeps `require_provenance=False`, so genuine legacy Off caching is unchanged and a new Off render simply carries `origin: "off"`.
11. **Unchanged:** the Ref2VA computed/provenance behaviour and store, `_dependent_indices`, `_drop_stale_indices`, the Validated hard-skip, the inter-clip seed advance, and the enhanced dispatch from step 06.

### File: prompt_enhancement.py (modify)

12. **`with_applied_guides(record, clip_id, rows) -> Fl2vaRecord`** — a pure transition returning a new record whose `applied[clip_id]` is replaced by `rows` (a mapping `guide_id -> {"image_id", "frame_idx"}`) and whose every other member is byte-identical except `head_revision`/`record_identity` staying **unchanged** (an applied-frame write is not a head advance). `fl2va_clear_applied(record, clip_id)` is the paired invalidation used when a row's image changes. Both are pure; the caller owns the single atomic write through step 05's store.

### File: tests/test_prompt_enhancement_render.py (modify)

Three named successors land here: `test_reuse_digest_covers_non_text_inputs`, `test_reuse_digest_covers_index_with_prompt_only_stored_digest` and `test_provenance_classes_at_computed_decision`. The module's existing `ProvenanceTests` class and AST seam are reused.

## Files to Create/Modify

| File | Action |
|---|---|
| `extender.py` | modify |
| `fl2va_engine.py` | modify |
| `prompt_enhancement.py` | modify |
| `tests/test_prompt_enhancement_render.py` | modify |

## Unit Test Requirements

Categorization: TestType `unit` for the digest/provenance/transition functions and `integration` for the computed-decision seam; Speed `fast`; Determinism `deterministic`; `tmp_path` manifest roots only; no quarantine.

### RED first (required before any implementation)

1. Author the three named successors plus the migration and applied-frame cases first.
2. Run `python -m pytest tests/test_prompt_enhancement_render.py -q -k "reuse or provenance or applied"` and record RED: today the FL2VA computed branch reuses on `computed` alone (`extender.py:7105-7113` compares no input), so `test_reuse_digest_covers_non_text_inputs` fails on all three variants (the clip reuses when its guide image, its seed or a role-bound peer image changed), and `test_provenance_classes_at_computed_decision` fails because `provenance_origin` does not exist. A digest test that already passes is a vacuous test.
3. Implement, then confirm GREEN and that the existing `ProvenanceTests`/Off-cache tests are untouched and still pass.

### Test Scenarios

1. **`test_reuse_digest_covers_non_text_inputs`** (A5(i)). A committed fixture descriptor for a 362-frame clip with the Fixed guide at 114, movable guides at 131/264, text `T`, guide images A/B/C and seed S, driven against three current-input variants with `T` and indices 131/264 byte-identical: (a) guide image bytes change, (b) the effective seed changes, (c) a role-bound peer image changes. Each variant **misses for its own clip and samples once**, the conditioner spy receives `T` and the same indices 131/264, and the unchanged peer clip reuses. The test also states in its docstring why a prompt-only digest would pass all three variants (that is the oracle's justification, not an assertion).
2. **`test_reuse_digest_covers_index_with_prompt_only_stored_digest`** (A5(i.b)). A stored descriptor whose digest was computed prompt-only (the index term omitted by construction) against the same `T` with the current index moved 131 -> 132: the stored digest compares equal, the versioned digest differs, so the decision **misses**, samples once, the spy receives 132, and the peer reuses. The pair is documented as a synthetic direct-seam state, not a reachable flow state.
3. **Composed flow (A5(ii)).** The fake provider returns identical bytes both runs and only one guide's authored index differs (131 then 132): Prepare composes the new final text, the approval admits it, the computed decision misses, and the conditioner spy receives the text whose emitted timestamp changed **and** the new index, while the unchanged peer reuses. Only this case asserts that the emitted text changed.
4. **`test_provenance_classes_at_computed_decision`** (A5 provenance). At the computed decision, not at readback: an `enhanced` exact match reuses; an `enhanced` mismatch — including a timing-only change (frame_count 362 -> 114, or an index-only change) — misses; an after-migration descriptor with no provenance (`unknown`) misses in Off; a migration-stamped `legacy` descriptor keeps the old Off caching branch; an `off` descriptor reuses only on an exact match; an unsupported/`schema: 99` provenance is `unknown`; a Validated clip still hard-skips and is never unlocked by a provenance class.
5. **Migration.** On a manifest with three provenance-less descriptors: one atomic write stamps all three `origin: "legacy"` and sets the marker; a second call writes nothing (byte-identical manifest); a descriptor that already had `enhanced` provenance is not re-stamped; the migration runs before any enhanced write in `sync_fl2va_manifest` (asserted by ordering the spy on the atomic writer).
6. **Same-atomic-write provenance.** A committed segment and its provenance appear in one manifest write: a manifest read immediately after `store_fl2va_segment(provenance=…)` carries both, and no intermediate manifest without the provenance can be observed (the writer spy records exactly one call for the commit).
7. **Applied frames.** A clip commit writes `applied[clip_id]` with the resolved indices actually conditioned on; an exact-match reuse writes the same values; an approval-only pass, an interrupted clip and a stale terminal callback write **no** applied frame; a row whose image changed clears that row's applied value; an applied write does not change `head_revision` or `record_identity`.
8. **Unknown identity is a miss.** A digest computed with an unavailable model/encoder/VAE identity never matches a stored digest, and two independently computed "unknown" digests are not equal (the sentinel is per call, never a shared constant).

### Dependencies to Mock

The model/clip/VAE doubles, the sampler spy, the conditioner spy and the manifest writer spy. `fl2va_engine` helpers are exercised through the module's existing AST-extraction seam (it imports `torch`/`comfy`); the record store runs real against `tmp_path`.

### State Verification

The persisted manifest/descriptor bytes are read back after each decision (reuse vs miss) and after the migration; the applied-frame values are read back from the record file; the record's `head_revision` is asserted unchanged by applied writes.

### Run Command

```
python -m pytest tests/test_prompt_enhancement_render.py -q
python -m pytest tests -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal -q
python -m pytest tests -m "veryslow and not quarantine" -q
```

## Test Ownership

group: fl2va-reuse-provenance-applied
action: modify
contracts: A5(i), A5(i.b), A5(ii), A5 provenance classes and resume prerequisites
files: tests/test_prompt_enhancement_render.py

unit: py-fl2va-reuse-provenance
covers: fl2va_engine.py (`fl2va_clip_reuse_digest`, the provenance block/classification, `ensure_provenance_migration`, `store_fl2va_segment`'s provenance commit, `cache_full_batch_fl2va_plan`'s digest gate), extender.py (the provenance-gated computed branch and the applied-frame write at commit/exact-match reuse), prompt_enhancement.py (`with_applied_guides`, `fl2va_clear_applied`)
consumers: the guide-row/pin step (08, which reads the applied frames), the admission/resume step (09), the docs (14)
build-units: tests/test_prompt_enhancement_render.py

**Affected test paths:** `tests/test_prompt_enhancement_render.py` (mode: add).

## Acceptance Criteria

1. The FL2VA computed hard-reuse branch compares a versioned per-clip digest over the inputs that reach conditioning and sampling before reusing; a prompt-only digest would not pass the three A5(i) variants.
2. The digest covers the resolved guide index term (A5(i.b) proves it against a prompt-only stored digest) and treats unknown model/encoder/VAE identity as a miss.
3. `provenance = {schema: 1, origin, digest}` is committed in the same atomic descriptor write as its segment, and no path writes one without the other.
4. The one-time legacy migration stamps only provenance-less descriptors, is idempotent, and completes before any enhanced write; afterwards the four classes are closed and a post-marker missing provenance is `unknown`, never `legacy`.
5. An `enhanced` descriptor reuses only on an exact match against the actual authored inputs; a mismatch, including a timing-only change, misses. A migration-stamped `legacy` Off control keeps today's caching, and Validated still locks.
6. The applied guide frame is written only at the clip's render commit or exact-match reuse commit, with the resolved index and image identity actually used, and never by approval, display, interrupt or stale callback.
7. Off's own caching, the Ref2VA provenance store and the Validated hard skip are unchanged.
8. The Python suite is green with zero failures and zero collection errors.

## Premise references

G5 (`extender.py:7105-7133` comparison-free hard reuse, Validated at `7088-7103`, descriptors at `fl2va_engine.py:1438-1499`), G1 (timing terms), G2/G3 (guide list and First/Last ordering), G6 (the enhanced dispatch that feeds this branch). Spec: `## Cache, provenance, and resume` (Reuse comparison, Provenance classes), `## Timing, guide rows, and schedule` (Fixed pinning's authoritative event), `## Resolved invariants` 3 and 6, A5(i), A5(i.b), A5(ii); plan-index D-5 (the applied-frame store) and D-6 (the migration trigger).

## Boundary declaration

Durable/stateful boundary: **the FL2VA cache manifest with its segment descriptors** and **the FL2VA record's `applied` member**. Both are written atomically (one manifest write per commit; one record write per applied update) and both are read back in the tests rather than trusted from the return value. This is a persistence-triggered route, so the composition oracle is consumer-side: after a reuse decision the conditioner/sampler spies show exactly the inputs the digest compared, and after a commit the persisted descriptor carries the provenance block in the same read. The one permitted boundary fake is the provider transport (unused here — this step spends nothing); the manifest writer, the record store and the comparison stay real. Deletes remain restricted to the run's temp root or the caller-supplied cache root.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | the module's existing `ProvenanceTests` (`tests/test_prompt_enhancement_render.py:502-…`), `ResolverTests`, `AccountingTests`, `AudioPlanTests`, `SharedVideoSignatureTests` and `LegacyAudioPlanParityTests`; the Off FL2VA computed-reuse behaviour; the Ref2VA provenance/store behaviour; the Validated hard-skip tests; the render-seam suite from step 06 (all stay green untouched) |
| Adds | the three named successors + the composed A5(ii) flow, the migration idempotency/ordering cases, the same-atomic-write case, the applied-frame write/clear/no-write matrix and the unknown-identity miss case |
| Harness-change | none (consumes step 04's fixtures) |
| Quarantine | none |

## Rollback

Reverting removes the digest gate, the provenance member (new descriptors simply stop carrying it — an older build ignores an unknown descriptor member, and this build's `provenance_origin` returns `unknown` for its own missing member only if the code is partially reverted, which the ordered revert below avoids) and the applied-frame writer. The one irreversible artefact is the migration marker: a reverted build ignores `provenance_migration` and re-stamps on the next upgrade, which is idempotent by construction, so no destructive action is required. Revert order: step 09's consumers of applied frames, then step 08's pin, then this step.
