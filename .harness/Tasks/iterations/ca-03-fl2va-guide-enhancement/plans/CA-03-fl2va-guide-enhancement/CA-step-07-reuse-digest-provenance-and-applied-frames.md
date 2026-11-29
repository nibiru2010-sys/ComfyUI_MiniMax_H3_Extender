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
   - `provenance_origin(desc, *, manifest) -> str` classifies one descriptor against **server state**, not against the descriptor's own claim: `"legacy"` only when `manifest.get(PROVENANCE_MIGRATION_KEY) == 1` and `provenance.origin == "legacy"`; `"off"`/`"enhanced"` accordingly; `"unknown"` for a missing member, an unreadable/non-mapping member, an unsupported `schema`, an origin outside the closed set, **a `legacy` claim without the manifest marker**, or any of these when the manifest itself is unreadable. A post-migration descriptor with no provenance is therefore `unknown`, never `legacy`; the migration transaction is the only writer that can produce `legacy`, so an asserted origin alone never proves it (review finding R1-B9).
   - `provenance_matches(desc, digest, *, manifest) -> bool` — true only for an `enhanced` descriptor whose stored `digest` equals the current digest; every other class returns `False`.
   - `fl2va_plan_reusable(desc, *, manifest, expected_digest) -> bool` — **the single reuse-gate helper (R2-B3)**: classifies with `provenance_origin` and returns exactly one row of the table in item 8 (enhanced → `provenance_matches(...)`; off → `True` without consulting `expected_digest`; legacy → `True` without consulting it, the migration marker having already gated the class; unknown → `False`). Pure, never writes, and never raises on a digest mismatch — a `False` is a miss the caller turns into sampling. Its only caller is the branch at `extender.py:7105-7133` (item 8); `cache_full_batch_fl2va_plan` does not call it.

4. **`ensure_provenance_migration(owner_id) -> dict`** — the one-time, positive legacy stamping (D-6): reads the manifest (`_manifest_for_first`), returns unchanged when `manifest.get(PROVENANCE_MIGRATION_KEY) == 1`; otherwise stamps `provenance_block(origin="legacy")` on **every** descriptor that has no `provenance` member and is owned by the pre-iteration manifest (i.e. present in this manifest's `segments`), sets `manifest[PROVENANCE_MIGRATION_KEY] = 1`, and performs **one** atomic `_write_json_atomic` covering all of them. Idempotent; a second call is a read-only no-op. It is called at the top of `sync_fl2va_manifest` (`fl2va_engine.py:1366-1406`), and every **descriptor-mutating** writer routes through `sync_fl2va_manifest` (`store_fl2va_segment`, the new `set_fl2va_clip_guide_frames`, `cache_full_batch_fl2va_plan`, `set_fl2va_validation`, `drop_fl2va_cached_ids`), so the migration completes before any provenance write can observe or create a descriptor. The one exception is `compact_fl2va_cache` (`fl2va_engine.py:448-463`): it reads through `_chain_paths`/`_load_manifest_from_paths` and never calls `sync_fl2va_manifest`, but it writes no provenance, so it can only observe an already-migrated manifest — and if it ever ran first an unclassified descriptor would read as `unknown` (a miss), which is the fail-closed direction (review finding R2-N4).

5. **`store_fl2va_segment(...)` gains `provenance=None` and `applied_guides=None`**, and commits both into the descriptor **inside the existing atomic manifest write** (`fl2va_engine.py:1475-1499`): the segment, its provenance and its `guide_frames` applied rows are always written by the same `_write_json_atomic`, so no crash can leave a segment without its provenance or without its applied frames. `desc["guide_frames"] = {guide_id: {"image_id": <asset identity>, "frame_idx": <resolved integer>}}` is the **authoritative** applied record (amended D-5); the FL2VA record's `applied` member is only a display mirror. A pre-existing descriptor's provenance and applied rows are replaced in the same write, so a re-render re-labels the descriptor atomically. `set_fl2va_clip_guide_frames(owner, clip_id, rows)` is the one other writer: an exact-match reuse commit calls it only when the matching descriptor carries no applied rows, and it too performs exactly one atomic manifest write through `sync_fl2va_manifest` (so the migration runs first).

6. **`cache_full_batch_fl2va_plan(...)` is a plan-cache primitive, not the reuse gate (R2-B3).** It keeps its signature and its meaning: given a clip id it re-materialises/serves the preview + exact-final plan caches for **the descriptor already on disk** and returns `(manifest, cache_info)`. It never compares provenance, never takes `expected_digest`, and its only failure is the existing race guard `ValueError("FL2VA Full Batch cache: plan '<id>' is missing.")` (`fl2va_engine.py:1035-1036`), which fires only if the descriptor vanished between the caller's reload and this call. The reuse decision therefore lives in exactly one place — the branch at `extender.py:7105-7133` (item 8) — where the outcome "do not take the branch" can fall through to the sampler, which a raise inside this helper could never express.

7. **Unchanged:** `_invalidate_derived_preview`, `compact_fl2va_cache`, `drop_fl2va_cached_ids`, `set_fl2va_validation`, the continuity/meta helpers, `make_fl2va_conditioning`, `sync_fl2va_manifest`'s ordering/trimming semantics (only the migration call is prepended).

### File: extender.py (modify)

8. **The computed hard-reuse branch is the single decision point, and a non-reuse falls through to the sampler (R2-B3).** The branch at `extender.py:7105-7133` keeps today's four conditions (`run_mode == "full_batch"`, `cached`, `current_desc is not None`, `current_desc.get("computed") and not current_desc.get("validated")`), and the provenance decision is evaluated **inside** them, before the `_send_extender_progress(..., "Checking FL2VA checkpoint ...")` call (`:7116-7119`) and before `cache_full_batch_fl2va_plan(...)` (`:7120-7128`):
   - compute `expected_digest = fl2va_clip_reuse_digest(...)` from the exact inputs this clip would condition and sample with (the approved final text after substitution, the First/Last/guide asset identities, the ordered guide ids with their resolved indices, the aligned `frame_count`, `FPS`, the resolved width/height, the effective seed, the effective LoRAs and sigmas, the sampling inputs, and the stable identities of the participating model/encoder/VAE);
   - `reusable = fl2va_engine.fl2va_plan_reusable(current_desc, manifest=manifest, expected_digest=expected_digest)` — one **pure** helper that classifies with `provenance_origin` and applies exactly one row of this table:

     | class | `fl2va_plan_reusable` | outcome at the branch |
     |---|---|---|
     | `enhanced` | `True` only when the stored digest equals `expected_digest` (any timing-only, index-only, guide-image, peer, seed or sampling-input change is `False`) | reuse: today's body runs |
     | `off` | `True` unconditionally (**comparison-free**; `expected_digest` not consulted) | reuse: today's body runs |
     | `legacy` | `True` unconditionally (today's computed reuse; the manifest migration marker is the proof of class) | reuse: today's body runs |
     | `unknown` | `False` | miss: the branch is skipped and the clip samples |

   - **`True`** → today's body runs unchanged: the "COMPUTED hard-reuse" log, the progress send, `cache_full_batch_fl2va_plan(...)`, the "resumed from checkpoint" status line, the inter-clip cleanup and the `continue`;
   - **`False`** → the branch is skipped entirely (no log, no progress send, no helper call, no status line) and control **falls through to the sampler path** at `:7135+`, which samples once and commits a fresh descriptor with fresh provenance through `store_fl2va_segment` (`:7263`). The gate is a boolean on the branch, never a raise: a digest miss can never abort a render, and the sampler is reached exactly once;
   - a `validated` clip still hard-skips before this branch (`:7088-7103`): provenance never unlocks a Validated checkpoint;
   - `require_provenance` remains withdrawn: the class, not a caller switch, is the discriminator, because a caller flag let an Off caller bypass the digest for an enhanced descriptor while letting comparisons run on classes that must stay comparison-free.

   **The post-sample call is not a second decision.** At `:7300` the same `cache_full_batch_fl2va_plan(...)` runs after `store_fl2va_segment` has committed the just-sampled descriptor, to materialise that plan's preview/exact-final caches ("Caching FL2VA clip …"). It performs no reuse decision, consults no provenance and takes no `expected_digest`; it stays exactly as today.
9. **The applied guide frame is recorded at the authoritative event, in the manifest.** After a clip's segment commit, the renderer passes `applied_guides` into `store_fl2va_segment`, so the applied rows land in the descriptor inside the **same atomic manifest write** as the segment and its provenance (item 5). For an exact-match reuse commit, `set_fl2va_clip_guide_frames` writes the rows in one atomic manifest write only when the matching descriptor has none. The FL2VA record's `applied` mirror is updated afterwards from the committed descriptor (best-effort, non-authoritative). Never written by the approval path, the review display, a terminal UI status, an interrupted/unrendered clip, a stale terminal callback, or a torn write: a crash between the manifest commit and the mirror update leaves only a stale mirror, and pinning/Resume read the manifest, so no incorrect pin or resume can result. The interrupted-batch snapshot's "completed clips" are likewise **derived** from the committed manifest segments at resume time, never from a separately written list (review finding R1-B9).
10. **Off-path parity.** The Off FL2VA branch (`7632-7661`) is not re-routed: the branch computes `expected_digest` there too, but the class table keeps `off` and `legacy` descriptors comparison-free, so ordinary Off caching is unchanged and a new Off render simply carries `origin: "off"` (and no digest). Only an `enhanced` descriptor encountered from Off compares — which is exactly the spec's "an enhanced clip can never look legacy to Off".
11. **Unchanged:** the Ref2VA computed/provenance behaviour and store, `_dependent_indices`, `_drop_stale_indices`, the Validated hard-skip, the inter-clip seed advance, and the enhanced dispatch from step 06.

### File: prompt_enhancement.py (modify)

12. **`with_applied_guides(record, clip_id, rows) -> Fl2vaRecord`** — a pure transition returning a new record whose `applied[clip_id]` (the **non-authoritative mirror**) is replaced by `rows` and whose every other member is byte-identical except that `head_revision`/`record_identity` stay **unchanged** (an applied-frame mirror update is not a head advance). `fl2va_clear_applied(record, clip_id)` is the paired invalidation used when a row's image changes. Both are pure; the caller owns the single atomic write through step 05's store, and both are best-effort after the authoritative manifest commit — a missing mirror never changes a pin or a resume decision, because those read the manifest.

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

1. Author the two seam successors plus the migration, torn-write and applied-frame cases first.
2. Run `python -m pytest tests/test_prompt_enhancement_render.py -q -k "reuse or provenance or applied"` and record RED: today the FL2VA computed branch reuses on `computed` alone (`extender.py:7105-7113` compares no input), so `test_reuse_digest_covers_non_text_inputs` fails on all three variants (the clip reuses when its guide image, its seed or a role-bound peer image changed), and `test_provenance_classes_at_computed_decision` fails because `provenance_origin` does not exist. A digest test that already passes is a vacuous test. Module absence is **creation sanity**, not behavioural RED: once the names exist, the assertion-level RED is that the old branch ignores every input and that no manifest carries provenance or applied rows.
3. Implement, then confirm GREEN and that the existing `ProvenanceTests`/Off-cache tests are untouched and still pass.

### Test Scenarios

1. **`test_reuse_digest_covers_non_text_inputs`** (A5(i)). A committed fixture descriptor for a 362-frame clip with the Fixed guide at 114 and movable guides at 131/264, text `T`, guide images A/B/C and seed S, driven against three current-input variants with `T` and indices 131/264 byte-identical: (a) guide image bytes change, (b) the effective seed changes, (c) a role-bound peer image changes. Each variant **misses for its own clip and samples once**, the conditioner spy receives `T` and the same indices 131/264, and the unchanged peer clip (the 192-frame clip 2) reuses. The docstring states why a prompt-only digest would pass all three variants (the oracle's justification, not an assertion).
2. **`test_reuse_digest_covers_index_with_prompt_only_stored_digest`** (A5(i.b)), now with a discriminating pair and per-term isolation (review finding R1-B10):
   - **index-only control, exact hit first**: a stored descriptor whose v2 digest was computed over the **same** version, text, assets, seed and sampling terms as the current inputs, differing in **no** term → the decision is an **exact hit** (reuse, zero samples, conditioner spy not called for that clip); then the same stored descriptor against current inputs differing **only** in the resolved guide index (131 → 132) → the decision **misses**, samples once, the spy receives 132, and the peer reuses. The stored digest differs from the current one **only in the index field** by construction, which is what proves the index term is in the digest rather than some other member.
   - **one variant per other included term**, each differing in exactly one term while everything else (including the index) is held: final text, guide image bytes, role-bound peer image, effective seed, aligned `frame_count`/fps/size, effective LoRAs, sigmas, and the sampling inputs. Each variant must miss; a term that is dropped from the digest makes exactly its variant pass, so the matrix localises the omission instead of reporting "some variant failed".
   - the prompt-only stored-digest scenario required by A5(i.b) is retained verbatim (a stored digest computed prompt-only compares equal while the versioned digest differs, so the decision misses); it is documented as a synthetic direct-seam state, not a reachable flow state.
3. **The composed A5(ii) flow is owned by step 09.** It needs approval admission (a Fixed authored index 131 → 132 against unchanged provider bytes, Prepare composing the new text, approval admitting it, the computed decision missing, and the spy receiving the 5.46 s → 5.50 s text change plus index 132 while the peer reuses). Step 07 cannot run it before step 09 exists (review finding R1-B8), so it is listed here only as the cross-reference and is executed by `test_reuse_digest_composed_fixed_index_change_misses` in step 09's ownership.
4. **`test_provenance_classes_at_computed_decision`** (A5 provenance). At the computed decision, not at readback: an `enhanced` exact match reuses; an `enhanced` mismatch — a timing-only change (`frame_count` 362 → 192 on the peer, or an index-only change) — misses and falls through to the sampler for exactly one sample (no raise, no abort, no second reuse attempt); an after-migration descriptor with no provenance (`unknown`) misses in Off; a migration-stamped `legacy` descriptor keeps the old Off caching; an `off` descriptor reuses **without any comparison** (asserted by supplying a deliberately wrong `expected_digest` and still reusing — the comparison-free proof the spec requires); a `legacy` descriptor likewise reuses with a wrong digest; an unsupported/`schema: 99` provenance is `unknown`; a descriptor whose `provenance.origin == "legacy"` but whose manifest carries **no** migration marker is `unknown` (an asserted origin is not proof of migration); a Validated clip still hard-skips and is never unlocked by a provenance class.
5. **Migration.** On a manifest with three provenance-less descriptors: one atomic write stamps all three `origin: "legacy"` and sets the marker; a second call writes nothing (byte-identical manifest); a descriptor that already had `enhanced` provenance is not re-stamped; the migration runs before any manifest mutation in `sync_fl2va_manifest` (asserted by ordering the spy on the atomic writer), and every descriptor-mutating writer path (`store_fl2va_segment`, the new `set_fl2va_clip_guide_frames`, `cache_full_batch_fl2va_plan`, `set_fl2va_validation`, `drop_fl2va_cached_ids`) routes through `sync_fl2va_manifest`, so no provenance write can race ahead of it; `compact_fl2va_cache` is the documented read-only exception (it writes no provenance, and a descriptor it happens to read before the migration classifies as `unknown`, hence a miss).
6. **Same-atomic-write provenance and applied rows.** A committed segment, its provenance **and** its applied `guide_frames` appear in one manifest write: a manifest read immediately after `store_fl2va_segment(provenance=…, applied_guides=…)` carries all three, and the writer spy records exactly one call for the commit. A torn/partial manifest (a truncated or half-written file, or a descriptor with provenance but no applied rows) classifies as `unknown` and misses; a failed commit leaves the previous manifest readable and no descriptor half-labelled.
7. **Applied frames are authoritative in the manifest.** A clip commit writes `desc["guide_frames"]` with the resolved indices actually conditioned on; an exact-match reuse writes them only when the matching descriptor has none; an approval-only pass, an interrupted clip and a stale terminal callback write **no** applied rows; a row whose image changed clears that row's applied value; the record's `applied` mirror may lag or be absent and pinning still reads the manifest; an applied write does not change the record's `head_revision` or `record_identity`.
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

Every command above is a development run, not a gate receipt; a receipt-bearing run (any result recorded as evidence) follows D-16: one isolated child environment (`HOME`/`USERPROFILE`, `XDG_CACHE_HOME`, `TORCH_HOME`/`HF_HOME`, `TMP`/`TEMP` and the ComfyUI user root inside one run-temp root), **no** credential variable in the child, `H3_EXTENDER_SOURCE` pointed at the clean worktree, and a clean `git status --porcelain` with the delivered commit named. Step 15 reads such a receipt back and never re-runs the gate to substitute for a missing one.

## Test Ownership

group: fl2va-reuse-provenance-applied
action: modify
contracts: A5(i), A5(i.b), A5 provenance classes and resume prerequisites (A5(ii) composed flow is step 09's)
files: tests/test_prompt_enhancement_render.py

unit: py-fl2va-reuse-provenance
covers: fl2va_engine.py (`fl2va_clip_reuse_digest`, the provenance block/classification, `ensure_provenance_migration`, `store_fl2va_segment`'s provenance commit, `cache_full_batch_fl2va_plan`'s digest gate), extender.py (the provenance-gated computed branch and the applied-frame write at commit/exact-match reuse), prompt_enhancement.py (`with_applied_guides`, `fl2va_clear_applied`)
consumers: the guide-row/pin step (08, which reads the applied frames), the admission/resume step (09), the docs (14)
build-units: tests/test_prompt_enhancement_render.py

**Affected test paths:** `tests/test_prompt_enhancement_render.py` (mode: add).

## Acceptance Criteria

1. The FL2VA computed hard-reuse branch compares a versioned per-clip digest over the inputs that reach conditioning and sampling before reusing an `enhanced` descriptor; a prompt-only digest would not pass the three A5(i) variants.
2. The digest covers the resolved guide index term with a discriminating index-only control (an exact hit first, then a miss differing only in the index) and one isolating variant per other included term; unknown model/encoder/VAE identity is a miss.
3. `provenance = {schema: 1, origin, digest}` and the clip's applied `guide_frames` are committed in the same atomic descriptor write as the segment; no path writes one without the others, and a torn write classifies as `unknown`.
4. The one-time legacy migration is one atomic write that stamps only provenance-less descriptors and sets the manifest marker before any manifest mutation by any writer; afterwards the four classes are closed, and a `legacy` claim without the marker is `unknown`.
5. An `enhanced` descriptor reuses only on an exact match against the actual authored inputs; a mismatch, including a timing-only change, misses. `off` and `legacy` descriptors remain comparison-free (proved with a deliberately wrong expected digest), and Validated still locks.
6. The authoritative applied guide frame is the descriptor's `guide_frames`, written only at the clip's render commit or by the exact-match reuse writer, with the resolved index and image identity actually used, and never by approval, display, interrupt, stale callback or a torn write; the record's `applied` member is a non-authoritative mirror and Resume's completed set is derived from committed segments.
7. Off's own caching, the Ref2VA provenance store and the Validated hard skip are unchanged.
8. The Python suite is green with zero failures and zero collection errors.

## Premise references

G5 (`extender.py:7105-7133` comparison-free hard reuse, Validated at `7088-7103`, descriptors at `fl2va_engine.py:1438-1499`), G1 (timing terms), G2/G3 (guide list and First/Last ordering), G6 (the enhanced dispatch that feeds this branch). Spec: `## Cache, provenance, and resume` (Reuse comparison, Provenance classes), `## Timing, guide rows, and schedule` (Fixed pinning's authoritative event), `## Resolved invariants` 3 and 6, A5(i), A5(i.b), A5(ii); plan-index D-5 (the applied-frame store) and D-6 (the migration trigger).

## Boundary declaration

Durable/stateful boundary: **the FL2VA cache manifest with its segment descriptors** (authoritative for provenance and applied `guide_frames`) and **the FL2VA record's `applied` mirror** (non-authoritative). The manifest write is atomic and carries segment, provenance and applied rows together; the mirror update is a separate best-effort record write that a crash may lose without changing any pin or resume decision, because both read the manifest. This is a persistence-triggered route, so the composition oracle is consumer-side: after a reuse decision the conditioner/sampler spies show exactly the inputs the digest compared, and after a commit the persisted descriptor carries provenance and applied rows in the same read. The one permitted boundary fake is the provider transport (unused here — this step spends nothing); the manifest writer, the record store and the comparison stay real. Deletes remain restricted to the run's temp root or the caller-supplied cache root.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | the module's existing `ProvenanceTests` (`tests/test_prompt_enhancement_render.py:502-…`), `ResolverTests`, `AccountingTests`, `AudioPlanTests`, `SharedVideoSignatureTests` and `LegacyAudioPlanParityTests`; the Off FL2VA computed-reuse behaviour; the Ref2VA provenance/store behaviour; the Validated hard-skip tests; the render-seam suite from step 06 (all stay green untouched) |
| Adds | the two seam successors (`test_reuse_digest_covers_non_text_inputs`, `test_reuse_digest_covers_index_with_prompt_only_stored_digest`) with the index-only exact-hit/miss control and the per-term isolation matrix, `test_provenance_classes_at_computed_decision` with the comparison-free `off`/`legacy` proof, the migration idempotency/ordering/marker-proof cases, the same-atomic-write and torn-write cases, the applied-frame write/clear/no-write matrix (manifest-authoritative) and the unknown-identity miss case |
| Harness-change | none (consumes step 04's fixtures) |
| Quarantine | none |

## Rollback

Reverting removes the digest gate, the provenance member (new descriptors simply stop carrying it — an older build ignores an unknown descriptor member, and this build's `provenance_origin` returns `unknown` for its own missing member only if the code is partially reverted, which the ordered revert below avoids) and the applied-frame writer. The one irreversible artefact is the migration marker: a reverted build ignores `provenance_migration` and re-stamps on the next upgrade, which is idempotent by construction, so no destructive action is required. Revert order: step 09's consumers of applied frames, then step 08's pin, then this step.
