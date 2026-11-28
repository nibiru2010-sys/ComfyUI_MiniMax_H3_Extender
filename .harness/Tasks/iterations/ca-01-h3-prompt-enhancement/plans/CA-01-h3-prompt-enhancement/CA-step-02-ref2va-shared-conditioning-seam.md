# Step 02 — Shared per-clip conditioning seam and render provenance

## Objective

Make `ref2va_independent.py` own exactly one per-clip reference/audio/media-accounting resolver,
one common media-accounting check, one read-only card-derived standalone-audio plan, and one
versioned per-clip render-provenance digest that binds the effective conditioning audio content,
including the reference-video soundtracks that still feed conditioning.
The request builder (step 03/05) and the render loop (step 04) then consume the same functions, so
the provider manifest and the sampler cannot disagree. No behaviour change is allowed in this
step: the existing loop keeps its current semantics until step 04 rewires it.

## Implementation Details

### File: ref2va_independent.py (modify)

Insert one new helper block between `_stable_standalone_audio_clip_plan` (ends `:628`) and
`run` (`:630`). Module-level imports stay as they are (`ref2va_independent.py:11-17` is
stdlib-only today); the new helpers take every constant they need as an argument so they are
AST-extractable by the brokered suite exactly like the existing `tests/test_project_autosave.py`
scaffolding (`tests/test_project_autosave.py:21-25`).

1. `PROVENANCE_VERSION = 1` and `ENHANCED_MARKER = "enhanced"`,
   `PROVENANCE_KEY = "render_provenance"`, `PROVENANCE_VERSION_KEY = "render_provenance_version"`.

2. `class SlotAssignment` — a `@dataclass(frozen=True)` (`dataclasses` is standard library, so the
   import-clean rule still holds) with fields `picture_slots`, `video_slots`, `audio_slots` (sorted
   logical slot numbers with a value after overlay), `local_audio_slots` (slots replaced by a
   clip-local AUDIO), `soundtrack_slots` (sorted slots whose shared reference-video soundtrack
   survives the overlay and therefore feeds conditioning), `local_visual` (bool). **The dataclass form
   is pinned**: step 04 and step 05 consume it by attribute (`assignment.audio_slots`,
   `assignment.soundtrack_slots`, `assignment.local_audio_slots`), and `clip_media_accounting(
   assignment)` reads the same attributes — a dict form would raise `AttributeError` there (F25).

3. `resolve_clip_slot_assignment(*, refs, ref_videos, ref_video_audios, local_refs,
   standalone_audio_slots, clip_index) -> SlotAssignment` — the extracted truth of
   `ref2va_independent.py:882-931`:
   - pictures: a clip-local picture at logical slot *n* replaces the shared value at the same slot
     and marks `local_visual` (`:889-897`);
   - videos: a clip-local video at logical slot *n* replaces the shared value, forces the clip
     FPS hint to `FPS`, and **suppresses the paired shared soundtrack at that slot**
     (`:899-911`); the soundtrack slot does not participate in accounting, and the surviving
     shared soundtrack slots (a connected `ref_video_audio_n` whose video is active and not
     locally overridden) are recorded in `soundtrack_slots` because they still feed
     conditioning through `_prepare_shared_refs(ref_video_audios=...)` (`:953`, `:976`);
   - standalone audio: `audio_slots = sorted(set(standalone_audio_slots) | local_audio_slot_set)`
     — a local AUDIO replaces the value at its slot and pins offset `0.0`, and a slot that the
     prompt plan did not select is still added (`:913-932`); `local_audio_slots` records the
     replaced slots (they feed `full_audio_slots` in `_prepare_standalone_audio_refs`, `:1015`);
   - no decoding, no logging of user paths, no mutation of the inputs.

4. `clip_media_accounting(assignment) -> dict` — `{"pictures": n, "videos": n, "audios": n,
   "mixed": pictures + videos + audios}`. `mixed` is exactly
   `e._reference_count(clip_refs) + active_clip_video_count + selected_ref_audio_count`
   (`ref2va_independent.py:935-936`).

5. `assert_clip_media_limit(clip_index, accounting, max_items) -> None` — raises `ValueError` with
   the **existing** message text and placeholders,
   `"MiniMax H3 Extender: Clip {n} has {m} mixed references; MiniMax H3 supports at most {max}."`,
   only when `accounting["mixed"] > max_items` (`:937-941`). Keep the message byte-identical: it is
   user-facing and already asserted by the spec's AC2.

6. `preflight_enabled_media(clips, assignments, max_items) -> None` — run
   `assert_clip_media_limit` over every clip whose `validated` flag is false, in clip order, and
   skip Validated clips entirely (they hard-skip before the in-loop check today,
   `ref2va_independent.py:834-845`). First failure raises; nothing is sampled and nothing is
   written. Used by step 05 before any provider request, approval, or sampling.

7. `pin_audio_plan(base_plan, clips, pins) -> tuple[list, dict, bool]` — the pure pinning core of
   `:573-628`: existing per-clip pins win, missing slots take the current-timeline offset,
   obsolete slot pins are trimmed, and the third value reports whether persistence would change
   anything. Then rewrite `_stable_standalone_audio_clip_plan(clips, ref_audios, manifest)` as
   `pin_audio_plan(e._build_standalone_audio_clip_plan(clips, ref_audios), clips, manifest.get(
   "independent_audio_offsets"))` plus its existing return shape — **byte-identical behaviour**,
   including the `changed` flag semantics used at `:788-792`.

8. `readonly_audio_plan(base_plan, clips, manifest) -> tuple[list, dict, bool]` — `pin_audio_plan`
   without persisting: the enabled-mode prepare path must not mutate a rendered project
   (`run`'s write at `:788-792` stays the only writer). It returns `pin_audio_plan`'s exact
   three-tuple, so the third value still reports whether the renderer's persistence would change
   anything (`changed=True` for a manifest without pins) while nothing is written. The plan it
   returns equals the plan the renderer computes on the next run, because the values it would pin
   are exactly the current-timeline offsets; step 05 exposes this as the "pinning does not change
   the base fingerprint" invariant.

9. `effective_audio_identity(audio) -> str | None` — content identity of one decoded AUDIO value
   (`{"waveform": tensor, "sample_rate": int}`): coerce the waveform to a contiguous CPU
   `float32` tensor, then sha256 over a versioned header (dtype, shape, sample rate) followed by
   the raw sample bytes. Return `None` when the value is not an AUDIO mapping, when the waveform
   is absent, or when bytes cannot be produced — an unknown identity is *denied*, never
   substituted with a constant. No torch import: duck-type `to`/`contiguous`/`numpy`, and treat
   any failure as `None`.

10. `clip_render_provenance(*, applied_prompt, frame_count, assignment, picture_identities,
    video_identities, audio_offsets, audio_identities, soundtrack_identities) -> str | None` — sha256
    over canonical JSON of `{"v": PROVENANCE_VERSION, "prompt": applied_prompt, "frames":
    int(frame_count), "pictures": [[slot, identity], ...], "videos": [[slot, identity], ...],
    "soundtracks": [[slot, identity], ...], "audios": [[slot, offset, identity], ...]}`.
    - Pictures and local video overrides use their content-addressed descriptor `id`
      (`extender.py:1306-1314` hashes file bytes; `_store_uploaded_reference` /
      `_store_external_reference` at `extender.py:1317-1457` store by that hash).
    - Shared reference videos have no cheap full-content digest (`MAX_REF_VIDEO_FRAMES = 362`,
      `extender.py:118`); use the named helper `shared_video_signature(video) -> str | None` (item 14)
      and digest its value. This limitation is recorded here and documented in `CHANGES.md` by step
      07; it is refused, not silently ignored, when the frames cannot be sampled (F26).
    - `soundtracks` covers every slot in `assignment.soundtrack_slots` — the shared
      reference-video soundtrack content that feeds conditioning through
      `_prepare_shared_refs(ref_video_audios=...)`. A soundtrack suppressed by a clip-local video
      override is not in `soundtrack_slots` and therefore does not participate (F07).
    - Audio identities come from `effective_audio_identity` on the same value conditioning will
      consume: the decoded clip-local override when present, else the selected linked AUDIO
      (`ref2va_independent.py:925-927` then `:1004-1018`). A clip-local descriptor's own content
      `id` is an equally valid reliable identifier and is preferred over decoding when present
      (step 04).
    - `audio_offsets` are the pinned per-slot offsets the plan resolved.
    - Return `None` when any participating audio **or soundtrack** identity is unavailable — the
      caller then denies reuse.

11. `provenance_matches(descriptor, current_provenance) -> bool` — `True` only when
    `int(descriptor.get(PROVENANCE_VERSION_KEY, -1)) == PROVENANCE_VERSION`,
    `descriptor.get(PROVENANCE_KEY)` is a non-empty string, `current_provenance` is a non-empty
    string, and the two are equal. Missing, older-version, or unknown values are `False`.

12. `computed_reuse_decision(descriptor, *, current_provenance, enhancement_active) -> tuple[bool,
    str]` — the single reuse gate step 04 calls, with a closed reason vocabulary:
    `"legacy-unmarked"`, `"provenance-match"`, `"provenance-mismatch"`,
    `"provenance-missing"`, `"provenance-unknown"`.
    - no `ENHANCED_MARKER` on an unvalidated computed descriptor → `enhancement_active` false
      (Off) **allows** it (`"legacy-unmarked"`; the existing hard-reuse of every legacy checkpoint,
      `:847-873`, is unchanged), `enhancement_active` true **denies** it
      (`"provenance-missing"`);
    - marked descriptor → allow iff `provenance_matches` (`"provenance-match"`), otherwise deny with
      `"provenance-mismatch"`, `"provenance-missing"` (older version) or `"provenance-unknown"`
      (current identity unavailable);
    - never consults the proposal identity, so a newly locked clip or a coverage expansion cannot
      invalidate a peer's checkpoint.

13. `provenance_fields(digest) -> dict` — `{ENHANCED_MARKER: True, PROVENANCE_VERSION_KEY: 1,
    PROVENANCE_KEY: digest}` for the segment descriptor writer (step 04), keeping the key names in
    one place.

14. `shared_video_signature(video) -> str | None` — the named, AST-extractable helper behind the
    shared-reference-video component of `clip_render_provenance` (invoked by step 04 for
    `video_identities` too, so the rule exists once): a versioned sha256 over canonical JSON of
    `{"v": PROVENANCE_VERSION, "shape": …, "dtype": …, "frames": n, "samples": [[0, digest], [mid,
    digest], [last, digest]]}` where each `digest` is a sha256 of that frame's raw bytes. Returns
    `None` when the frame count, shape/dtype or the frame bytes cannot be read (the caller then denies
    reuse rather than assuming equality). No torch import: duck-type `shape`/`dtype`/indexing and
    numpy conversion, treating any failure as `None`.

Do not change: `store_segment` (step 04 extends it), `cache_full_batch_plan`, `set_validation`,
`drop_cached_ids`, `export_final`, `_prepare_shared_refs`, `_prepare_standalone_audio_refs`.

## Files to Create/Modify

| File | Action |
|------|--------|
| `ref2va_independent.py` | modify |
| `tests/test_prompt_enhancement_render.py` | create |

## Unit Test Requirements

Test type: `unit`; speed `fast`; determinism `deterministic`; areas auto-derived; no markers.

Scaffolding (reuse the established pattern, `tests/test_project_autosave.py:21-25`):
`ast.parse((ROOT / "ref2va_independent.py").read_text())`, exec only the named `FunctionDef`s plus
the needed module-level `Assign` constants into a fresh namespace. The pure helpers take constants as
parameters, so they need no `extender` fake. The **one** exception is the rewritten
`_stable_standalone_audio_clip_plan`, whose body does `from . import extender as e` (`:584`): its
parity test loads the real module the way step 04 does, as `<pkg>.ref2va_independent`
(`importlib.util.spec_from_file_location`), with a minimal `<pkg>` + `<pkg>.extender` fake exposing
`_build_standalone_audio_clip_plan` (returning a fixed base plan) — `<pkg>.motion_context_disk` is not
needed because `ref2va_independent.py:11-17` is stdlib-only and its `d`/`e` imports are
function-local. Step 04 extends that same fake with the rest of the host adapter. Synthetic audio
stand-in: a small object exposing `to()`/`contiguous()`/`numpy()` returning a bytes-like object, plus
`{"waveform": obj, "sample_rate": 48000}`.

### Test Scenarios

1. **Resolver, shared sparse slots + local Picture 3.** Shared refs with slots 1 and 5 set; clip 1
   has no local refs; clip 2 has a local picture at slot 3; clip 2 has a local picture at slot 5
   that overrides the shared value. Assert per-clip `picture_slots`, and that `local_visual` is
   true only for clip 2, and that overriding does not create a second slot.
2. **Local video suppresses its paired soundtrack; a surviving shared soundtrack is recorded.**
   Shared video slot 1 with a soundtrack and a clip-local video at slot 1 → `video_slots == (1,)`,
   `soundtrack_slots == ()`, no audio contribution from the shared soundtrack, `local_visual` true,
   and the FPS hint forced to `FPS`. In the same scene, an untouched shared video at slot 2 with a
   connected soundtrack keeps `soundtrack_slots == (2,)`.
3. **Standalone-audio selection stays card-derived.** Plan slots `(2,)` for clip 2 with the card
   text `<Audio 2>` → `audio_slots == (2,)`; a clip-local AUDIO at slot 3 adds slot 3 and records
   it in `local_audio_slots`; a local AUDIO at slot 2 replaces the value at the same slot.
4. **Common accounting.** `clip_media_accounting` for 9 pictures + 2 videos + 1 audio → mixed 12;
   with a second selected audio → 13. `assert_clip_media_limit` returns silently at 12 and raises
   at 13 with the exact existing message text for clip 3, including
   `"MiniMax H3 supports at most 12."`.
5. **Preflight covers exactly the non-Validated clips.** A Validated clip whose own accounting
   would overflow does not raise; the same overflow on a non-Validated clip raises; an overflow on
   clip 4 raises even though clips 1–3 are fine (i.e. no earlier clip is rendered first).
6. **Read-only audio plan.** `readonly_audio_plan` returns the same plan as
   `pin_audio_plan`+pins for a manifest that already carries the pins; for a manifest without pins
   it resolves the current-timeline offsets and reports `changed=True` in the third tuple position
   (the same shape as `pin_audio_plan`) **without** any file being created or modified (assert the
   manifest dict is not mutated and no path is written).
7. **Provenance digest.** Identical inputs → identical digest. One at a time, each must change it:
   applied prompt, frame count, a picture identity, a video identity, the audio slot list, an audio
   pinned offset, the **effective audio content** at the same slot and offset (synthetic A→B
   waveform, the `B3` oracle), and the **effective reference-video soundtrack content** of a
   participating `soundtrack_slots` entry (the F07 oracle: identical video frames, different
   soundtrack waveform). Changing only the seed, the proposal identity, or the value of a
   **suppressed** soundtrack (its video slot locally overridden) must leave it identical.
8. **Unknown identity denies reuse.** `effective_audio_identity` returns `None` for a mapping with
   no waveform, for a non-mapping value, and for a `numpy()` that raises; the same inputs make
   `clip_render_provenance` return `None`; an unavailable identity for a participating
   `soundtrack_slots` entry also makes it return `None`.
9. **Reuse gate matrix.** `computed_reuse_decision` over all cells: unmarked+Off → allowed
   `"legacy-unmarked"`; unmarked+enabled → denied `"provenance-missing"`; marked with matching
   current digest → allowed; marked with a different digest → `"provenance-mismatch"`; marked with
   an older version key or no digest → `"provenance-missing"`; marked with `current_provenance
   None` → `"provenance-unknown"`.
10. **Legacy-parity of the rewritten audio plan (F23).** This is the oracle that **fails if the
    rewrite changes Off audio offsets, pins or the `changed` flag**. `_stable_standalone_audio_clip_plan`
    is called on the loaded module with a fake `_build_standalone_audio_clip_plan` returning a fixed
    base plan, and the results are compared, two-way, against (a) a **test-local reference
    implementation** of the pre-rewrite rule transcribed from `ref2va_independent.py:586-628` before
    the extraction (normalize `manifest["independent_audio_offsets"]` → drop non-digit slot keys and
    non-matching clip ids → existing pins win → missing slots take the base-plan offset and set
    `changed` → trim slots no longer in the clip's plan, clearing an emptied clip entry → return
    `(out, pins, changed)`), and (b) a **literal expectation table** whose values are not derived from
    the implementation:

    | case | input manifest | expected `pins` | expected plan offsets | expected `changed` |
    |---|---|---|---|---|
    | A: no pins | `{}` | `{"a": {"1": 2.5}}` (base offset) | slot 1 → `2.5` | `True` |
    | B: already pinned | `{"independent_audio_offsets": {"a": {"1": 2.5}}}` | unchanged | slot 1 → `2.5` | `False` |
    | C: existing pin wins over a changed base offset | `{"…": {"a": {"1": 9.0}}}` (base offset `2.5`) | `{"a": {"1": 9.0}}` | slot 1 → `9.0` | `False` |
    | D: stale slot pin is trimmed | `{"…": {"a": {"1": 1.0, "2": 5.0}}}` with plan slots `(1,)` | `{"a": {"1": 1.0}}` | slot 1 → `1.0` | `True` |
    | E: pin for a removed clip is dropped | `{"…": {"gone": {"1": 3.0}}, "a": {"1": 2.5}}` | `{"a": {"1": 2.5}}` | slot 1 → `2.5` | `True` |
    | F: non-digit slot key is discarded | `{"…": {"a": {"x": 1.0, "1": 2.5}}}` | `{"a": {"1": 2.5}}` | slot 1 → `2.5` | `True` |

    Then `run()`'s persistence condition (`:788-792`) is exercised against table rows B and C:
    `changed is False` **and** `manifest["independent_audio_offsets"] == pins`, so no write occurs.
    A divergence in trimming, insertion order, pin precedence or the `changed` flag fails this test
    even though `Off` and enabled modes would otherwise agree with each other (both run the rewritten
    wrapper).
11. **`shared_video_signature` (F26).** Identical frame bytes → identical signature; changing one
    sampled frame (0, middle or last), the frame count, the shape or the dtype changes it; a value
    whose frames cannot be read (no `shape`, a raising `numpy()`, a zero frame count) returns `None`,
    which makes `clip_render_provenance` return `None` too.

### Inputs/Outputs

- Inputs: plain dicts/lists for refs, videos, soundtracks, local refs, plans and descriptors; a
  synthetic AUDIO stand-in; a plain manifest dict.
- Outputs: `SlotAssignment` fields, accounting dict, digests (asserted by relation, never by a
  hardcoded digest derived from the implementation), gate verdict + reason.

### Dependencies to Mock

- None external: no filesystem, no network, no ComfyUI/torch. The audio stand-in is a test double
  for a tensor, not a mocked collaborator of the unit under test.
- Read-only-ness is asserted on the passed manifest object and on the absence of any path argument
  being written (the functions are given no writer).

### Run Command

```
python -m pytest tests --confcutdir tests -p no:cacheprovider -q --tb=short -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal
```

(targeted during the step: `python -m pytest tests/test_prompt_enhancement_render.py -q`.)

## Test Ownership

group: ref2va-shared-conditioning
action: create
contracts: AC1, AC2, AC3
files: tests/test_prompt_enhancement_render.py

unit: python-ref2va-conditioning-seam
covers: ref2va_independent.py (slot resolver including surviving soundtrack slots, common media accounting, existing-limit assertion, enabled-mode preflight, read-only card-derived audio plan, the rewritten wrapper's legacy parity, effective audio content identity, the named shared-video signature, per-clip render provenance including video soundtracks, computed-reuse gate)
consumers: ref2va_independent.run render loop (step 04); extender.py enabled-mode preflight and request manifest (step 05)
build-units: tests/test_prompt_enhancement_render.py

**Affected test paths:** `tests/test_prompt_enhancement_render.py` (mode: add).

## Acceptance Criteria

1. Every helper is pure with respect to its inputs: no manifest write, no directory creation, no
   global mutation, no logging of user paths or prompt text.
2. The extracted accounting equals the current in-loop count for the shared/local override matrix,
   and `assert_clip_media_limit` reproduces the existing user-facing message byte-for-byte.
3. `_stable_standalone_audio_clip_plan` keeps its exact current return shape and `changed`
   semantics, so `run`'s persistence block at `:788-792` is untouched — proven by test 10's
   reference implementation and literal expectation table, which **fails if the rewrite changes any
   Off offset, pin or `changed` value**.
4. Provenance changes for every input that changes what the sampler consumes, and only for those;
   unknown effective-audio identity denies reuse.
5. Existing Python and JavaScript suites stay green and unmodified.

## Premise references

P-spec-02, P-spec-03, P-spec-08, P-spec-09, P-spec-12.

## Boundary declaration

Durable/stateful boundary: read-only access to the existing independent-cache manifest (the caller
passes it; this step performs no write). The provenance digest is a value, not a record; writing it
belongs to step 04. Explicit N/A: no network, no credential, no render, no proposal record.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | `tests/test_project_seeds.py::ProjectSeeds::test_recording_in_all_generation_paths` — it AST-asserts exactly one `store_segment(...)` call in `ref2va_independent.py` carrying `generation_seed` keyword argument whose value unparses to `cfg['seed']`; this step must not add, move, rename, or duplicate that call site (step 04 keeps the keyword and the `cfg["seed"]` expression intact). Also preserves `tests/test_project_autosave.py`, `tests/test_cross_volume_preview_restore.py`, and all six tracked `tests/*.test.mjs` files |
| Adds | shared per-clip reference/audio slot resolution including the surviving reference-video soundtrack slots; common media accounting and the existing-limit assertion; enabled-mode preflight over non-Validated clips; read-only card-derived standalone-audio plan; the rewritten wrapper's legacy-parity oracle (test-local reference rule plus a literal pin/offset/`changed` expectation table); effective decoded-audio content identity for selected and clip-local audio and for participating video soundtracks; the named `shared_video_signature` helper; versioned per-clip render provenance binding prompt, duration, picture/video signatures, soundtracks and audio slot/offset/content; the computed-reuse gate reason matrix |
| Harness-change | none (the package-relative module load for the parity test is a per-file fixture in `tests/test_prompt_enhancement_render.py`, extended by step 04; no shared conftest or marker registration) |
| Quarantine | none |
