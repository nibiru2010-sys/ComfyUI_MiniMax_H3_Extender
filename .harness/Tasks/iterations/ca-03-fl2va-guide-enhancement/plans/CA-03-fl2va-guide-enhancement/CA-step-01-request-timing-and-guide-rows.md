# Step 01 — FL2VA request timing and guide rows on the wire

## Step metadata

- Plan step: 1 (id `CA03-01`)
- Wave: 1 (pure contract layer)
- Complexity: `expert`
- Touches: `prompt_enhancement.py`, `tests/test_prompt_enhancement.py`
- Depends on: none
- Dependency reason: —
- Parallel: runs in the same dispatch as step 04 (disjoint files)

## Objective

Give the provider request one authoritative integer timing rail and one declared guide-row contract: each clip carries its exact aligned `frame_count` and its ordered guide rows (stable id, declared beat token, timing mode), the request declares the `fl2va-enhancement/1` schema id plus a unique request marker, and the FL2VA base-fingerprint terms cover the aligned frame count and the guide rows — while every Ref2VA fingerprint, request text and manifest line stays byte-identical. No dispatch, renderer, parser or frontend change.

## Implementation Details

Everything in this step is pure: no provider call, no transport, no environment read, no file I/O, no `extender`/`comfy`/`torch` import. The module's single external boundary stays the provider adapter.

### File: prompt_enhancement.py (modify)

1. **Vocabulary (additive constants; nothing existing changes value).** Add:
   - `FL2VA_SCHEMA_ID = "fl2va-enhancement/1"`; the Ref2VA path keeps *no* schema declaration (the existing `prompts` answer shape is unchanged), represented as `SceneRequest.schema_id == ""`.
   - `GUIDE_TIMING_MODES = ("fixed", "pe")`.
   - `GUIDE_SCHEMA_VERSION = 2` — the value of the per-clip `guide_schema` member.
   - `MAX_GUIDES_PER_CLIP = 3` — mirrors `extender.py:159 MAX_FL2VA_GUIDES`; `prompt_enhancement.py` may not import `extender`, so the value is restated here with a comment naming the source constant, and step 05 asserts the two agree.
   - `FPS = 24` restated the same way, with a comment naming `extender.py:126`.

2. **`GuideRow` global frozen dataclass** (`@dataclass(frozen=True)`), declared beside `RequestClip`; access modifier: **public** (it is part of the request model that `extender.py` constructs). Fields, in order: `guide_id: str`, `frame_asset: str`, `frame_idx: int`, `timing_mode: str`. Semantics:
   - `guide_id` is the stable opaque row identity (never a row index, never a path);
   - `frame_asset` is the image **content identity** only — the same identity convention `RequestImage.asset_id` already uses; never a file path, URL or filename;
   - `frame_idx` is the **authored** integer index exactly as persisted (may be negative; resolved later against the aligned length);
   - `timing_mode` is one of `GUIDE_TIMING_MODES`.
   - The dataclass performs no validation (the strict raw-value validation is a persistence concern, step 08); it is a value carrier.

3. **`RequestClip` extension (append only).** Add two fields **after** the existing seven, with defaults so every existing constructor keeps working positionally and by keyword: `frame_count: int = 0` and `guides: tuple[GuideRow, ...] = ()`. Field order becomes `clip_id, label, duration_seconds, picture_slots, video_slots, audio_slots, picture_assets, frame_count, guides`. `frame_count` is the exact aligned integer the run uses (`_duration_to_frames(cfg["duration"])`, `extender.py:7162`); `guides` is in card order.

4. **`SceneRequest` extension (append only).** Add `schema_id: str = ""` and `request_id: str = ""` after `images`. Field order becomes `system_prompt, brief, model, clips, images, schema_id, request_id`. `request_id` is the unique request marker the answer must echo byte-equal; it is a client-side correlation value (the carrier nonce or Automatic token already used by `enhancement_request_id`), never a secret and never persisted.

5. **`clip_fingerprint_inputs` gains one optional keyword.** Signature becomes `clip_fingerprint_inputs(clip, *, picture_keys, video_keys, audio_slots, fl2va=None) -> dict`. Behaviour:
   - `fl2va is None` (every existing caller): the returned mapping is **byte-identical to today** — `id, name, duration, pictures, videos, audio_slots` and nothing else. This is the mechanism that keeps every Ref2VA base fingerprint, proposal identity and live approval unchanged.
   - `fl2va` supplied (a mapping carrying `frame_count` and `guides`): the same six keys plus `frame_count` (int) and `guides` (ordered list of `[guide_id, frame_asset, frame_idx, timing_mode]`, card order, never re-sorted and never index-sorted). The aligned `frame_count` therefore participates in the base fingerprint, so a timing-only change moves the FL2VA fingerprint; the Ref2VA `duration` float remains the Ref2VA term.

6. **FL2VA request text (new functions; the Ref2VA ones are untouched).** Add:
   - `_fl2va_manifest_line(clip, labels) -> str` built from the existing `_clip_fields` helper, emitting one line per clip: `- clip_id=`, `label=`, `frames=<frame_count>`, `fps=24`, `first_index=0`, `last_index=<frame_count - 1>`, `playback_seconds=<frame_count/24 rounded to 2 decimals>`, `last_frame_seconds=<(frame_count-1)/24 rounded to 2 decimals>`, `picture_slots=`/`picture_images=`/`audio_slots_fixed=` exactly as today, and `guides=` as an ordered `id=<guide_id> token=[G<n>] mode=<timing_mode>` list (`guides=none` for a guide-free clip).
     **No guide frame value is transmitted for either timing mode** — a Fixed row's `frame_idx` is local-only, and a movable row's authored value is not a declaration the provider may echo. Only ids, declared beat tokens, timing modes and the clip's own timing rails travel.
   - `_fl2va_request_text(scene, clips, requested, labelled_images) -> str`: the FL2VA counterpart of `_request_text`, stating the schema id `fl2va-enhancement/1`, the request marker `request_id=<scene.request_id>`, the ordered eligible clip ids, the fixed tag rules the model must respect (`<Picture N>` only from that clip's picture slots, `<Video N>`/`<Audio N>` from the declared sets), the guide beat-token rule (each declared `[G<n>]` exactly once, in card order, no other bracket token, no raw timestamp/frame assertion, no `cuts` key, no second schedule), and the answer shape: exactly one JSON object with `schema`, `status`, `request_id`, `entries` (one per requested clip id, in order, each with the three named prompt members) and `guide_frames` (one integer per movable guide id; `{}` when the clip has no movable guide).
   - `build_request_body` selects the FL2VA text when `getattr(scene, "schema_id", "") == FL2VA_SCHEMA_ID` and the existing `_request_text` otherwise. The Ref2VA body, byte budget, dedup, image-count limit and every existing error message are unchanged; the FL2VA body reuses the same `max_request_images` / `MAX_REQUEST_BYTES` preflight with no new budget.

7. **Unchanged by this step:** `parse_response`, `validate_entries`, `request_proposal`, the proposal/record store, the carrier grammar, the action plan, `_manifest_line`, `_request_text`, `_distinct_images`, `_labelled_images`, `_label_map` and `build_request_body`'s Ref2VA output.

### File: tests/test_prompt_enhancement.py (modify)

Reuse the module's existing fixtures (`_scene`, `_request_scene`, `_request_image`, `_base`, `_digests`, `_chat_envelope`, `_RecordingTransport`, `_env`) and its no-environment/no-file assertions for the pure surface.

## Files to Create/Modify

| File | Action |
|---|---|
| `prompt_enhancement.py` | modify |
| `tests/test_prompt_enhancement.py` | modify |

## Unit Test Requirements

Categorization: TestType `unit`; Speed `fast`; Determinism `deterministic`; no `area_*` override needed (auto-derived by path); no quarantine, no manual marker. No network, no host, no GPU, no browser; `tmp_path` is not needed by anything in this step.

### RED first (required before any implementation)

1. Author the new tests first (they reference `pe.GuideRow`, `RequestClip.frame_count`, `SceneRequest.schema_id`/`request_id`, `clip_fingerprint_inputs(..., fl2va=...)` and the FL2VA request text).
2. Run `python -m pytest tests/test_prompt_enhancement.py -q -k "fl2va"` and record the RED state: `AttributeError`/`TypeError` for the missing attribute, parameter or mapping key. A test that passes before the change proves nothing about this step.
3. Confirm the amend of `test_data_model_is_frozen_with_the_contract_fields` is RED for the intended reason (the expected field tuple no longer matches the dataclass), not for an unrelated import error. Its name does **not** match `-k fl2va`, so run it with its own exact selector and record that line: `python -m pytest tests/test_prompt_enhancement.py::test_data_model_is_frozen_with_the_contract_fields -q` (expected: failure on the `RequestClip`/`SceneRequest` tuple, not a collection error). The declared successor `test_fl2va_contract_fields_are_frozen_and_complete` is RED separately (`AttributeError`/`ImportError` for `pe.GuideRow`).
4. Only then implement. The step is not complete until every new test is GREEN and the Ref2VA-only RUN below is still GREEN.

### Test Scenarios

1. **Aligned integer authority per clip (durations and guide indices are different namespaces).** Two clips, durations **15.0 s** and **8.0 s**, built the way the node builds them (`max(5, int(round(seconds*24)))` then up-align to `17k+5`): `frame_count` is **362** and **192**. Assert the aligned count, `first_index == 0`, `last_index == frame_count − 1` (361 and 191), playback seconds **15.08 / 8.00** and last-frame seconds **15.04 / 7.96**. Assert the shared alignment vector — `(15.0, 362)`, `(15.01, 362)`, `(8.0, 192)`, `(5.0, 124)`, `(4.75, 124)`, `(11.0, 277)`, `(0.9375, 22)` — so **4.75 s is a duration aligning to 124, and 114 is a guide frame index** inside the 362-frame clip whose timestamp `114/24 = 4.75 s`; the test asserts the two namespaces separately and a duration→frame test for 4.75 that expects 114 fails. The 15.00/15.01 boundary pair is asserted as an **equal-aligned negative control**: both align to 362 and both display 15.08 s playback / 15.04 s last frame, so a raw-seconds or fallback display (15.00/15.01) is exposed; it is not asserted to produce different times.
2. **Request declarations.** An FL2VA scene with two clips, one Fixed guide and two movable guides, declares `schema` `fl2va-enhancement/1`, a non-empty `request_id` equal to `scene.request_id`, the ordered requested clip ids, and per clip the guide ids with their beat tokens in card order and their timing modes.
3. **No guide frame value on the wire (invariant 2).** The FL2VA request text contains the Fixed guide's id, token and `mode=fixed`, and contains **no** occurrence of its authored index; it also contains no movable guide's authored index. Assert by extracting every integer that follows `frame_idx=`/`frames=`-style declarations and proving the authored guide values are absent while `frames=362` is present.
4. **Guide-free and no-image requests.** A clip with `guides=()` and a scene with `images=()` still build a body; `guides=none` appears, the image parts are zero, and the tag rules text still names the declared slot sets.
5. **Ref2VA wire is byte-identical (Preserve).** `build_request_body` on a `schema_id == ""` scene returns exactly the same bytes as the pre-change builder for an identical scene — asserted against a fixture-local expected body assembled from the documented Ref2VA line format, not by re-calling the FL2VA path.
6. **Fingerprint: FL2VA terms only.** `clip_fingerprint_inputs(clip, ..., fl2va=None)` keys are exactly `{id, name, duration, pictures, videos, audio_slots}` for a clip that carries guide rows and a frame count (so the Ref2VA fingerprint cannot move). The same clip with `fl2va={"frame_count": 362, "guides": [...]}` returns those six keys plus `frame_count` and `guides`, with `guides` in card order as `[guide_id, frame_asset, frame_idx, timing_mode]`. A timing-only change (frame_count 362 -> 362 with a different fps source is out of scope; use 362 -> 114) changes the fingerprint, and a reordering of the guide rows changes it too.
7. **Data-model contract (M1: the declared mechanical amend, plus an explicit successor).** `test_data_model_is_frozen_with_the_contract_fields` declares the new field tuples (`frame_count`/`guides` on `RequestClip`, `schema_id`/`request_id` on `SceneRequest`) and still proves frozen assignment raises `FrozenInstanceError`. The successor `test_fl2va_contract_fields_are_frozen_and_complete` pins the new field set independently, asserts `GuideRow` is frozen and that `frame_asset` never carries a path separator (`/`, `\`, `:`), and asserts the field **order** the positional constructors rely on. **This amend is not executable until D-1a's narrow spec correction and the spec re-binding land** (see the plan index); the step's own RED records the amendment but the worker must not apply it before the precondition is recorded as satisfied.
8. **Pure surface stays clean.** The module still imports with the repository root on `sys.path` and no host, reads no environment on any new path, and creates no file.

### Dependencies to Mock

None. Everything here is a pure function over values; no transport, no filesystem, no environment.

### State Verification

No state is created: no record, no cache directory, no temp file. The tests assert the absence of environment reads and file writes on the new paths using the module's existing `RaisingEnv`/tmp-root idiom.

### Run Command

```
python -m pytest tests/test_prompt_enhancement.py -q
python -m pytest tests -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal -q
python -m pytest tests -m "veryslow and not quarantine" -q
```

Every command above is a development run, not a gate receipt; a receipt-bearing run (any result recorded as evidence) follows D-16: one isolated child environment (`HOME`/`USERPROFILE`, `XDG_CACHE_HOME`, `TORCH_HOME`/`HF_HOME`, `TMP`/`TEMP` and the ComfyUI user root inside one run-temp root), **no** credential variable in the child, `H3_EXTENDER_SOURCE` pointed at the clean worktree, and a clean `git status --porcelain` with the delivered commit named. Step 15 reads such a receipt back and never re-runs the gate to substitute for a missing one.

## Test Ownership

group: fl2va-request-wire
action: modify
contracts: A1 (request roster, aligned integer, last-frame timestamp), A2 (row container contract), invariants 1-2
files: tests/test_prompt_enhancement.py

unit: py-prompt-enhancement-contract
covers: prompt_enhancement.py (GuideRow, RequestClip.frame_count/guides, SceneRequest.schema_id/request_id, the optional fl2va fingerprint terms, the FL2VA request text and manifest line)
consumers: the FL2VA scene builders in extender.py (step 05), the record entries (step 05), the schedule validation (step 03), the example graphs and docs (step 14)
build-units: tests/test_prompt_enhancement.py

**Affected test paths:** `tests/test_prompt_enhancement.py` (mode: amend + add).

## Acceptance Criteria

1. `RequestClip` carries an integer `frame_count` beside `duration_seconds` and an ordered tuple of `GuideRow`; both are additive with defaults and every existing construction site still works.
2. `SceneRequest` carries `schema_id` and `request_id`; the Ref2VA path leaves both empty and its request body is byte-identical to the pre-change output.
3. The FL2VA request declares the schema id, the request marker, the ordered requested clip ids and per clip its guide ids with declared beat tokens and timing modes — and transmits no guide frame value for either timing mode.
4. `clip_fingerprint_inputs` returns exactly today's six keys when `fl2va` is omitted, and adds `frame_count` plus the ordered guide rows when it is supplied, so a timing-only or guide-order change moves the FL2VA fingerprint.
5. `GuideRow.frame_asset` is a content identity; no path, URL, filename, credential or provider body can appear in any new request text.
6. The Python suite is green with zero failures and zero collection errors.

## Premise references

G1 (aligned integer authority; `extender.py:126,241-254,7162`; `prompt_enhancement.py:143-158,297-320,1321-1335`), G4 (`MAX_FL2VA_GUIDES` at `extender.py:159`; legacy row shape at `extender.py:3014-3037`), G8 (`RequestClip`/`SceneRequest` at `prompt_enhancement.py:143-179`; scene builders at `extender.py:5257-5383`), G9 (request ceilings unchanged, `prompt_enhancement.py:1444-1500`), G14 (`PROJECT_FORMAT_VERSION = 4` at `extender.py:166-167` — no bump, no migration). Spec: `## Timing, guide rows, and schedule` (Request timing, Row schema), `## Resolved invariants` 1-2, A1, A2.

## Boundary declaration

Durable/stateful boundary: **none in this step.** Every change is a pure value or a pure text builder; nothing here reads or writes the proposal record, the FL2VA record, the cache root, the environment or the network. The persisted row shape and its validation are owned by step 08, the record by step 05, and the request's only external boundary (the provider adapter) is not touched.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | **M1, mechanical** — `tests/test_prompt_enhancement.py::test_data_model_is_frozen_with_the_contract_fields` (`:219-271`): the expected `dataclasses.fields` tuples gain `frame_count` and `guides` on `RequestClip` and `schema_id`/`request_id` on `SceneRequest`; the semantic assertions (exact contract fields, frozen assignment raises `FrozenInstanceError`) stay valid and are extended, not weakened. Its **explicit successor** is `test_fl2va_contract_fields_are_frozen_and_complete`, added in this step, which pins the new field set and order independently so the guard survives a later split. This is D-1 in the plan index, and it is **blocked until D-1a's narrow spec correction and re-binding land**: the spec's `Amends: none` (line 192) does not foresee it, and the plan does not override the spec's own ledger |
| Replaces | none (the two superseded parser tests are replaced in step 02, not here) |
| Preserves | every other item in `tests/test_prompt_enhancement.py`: mode vocabulary (`:163-171`), published constants (`:174-203` — additions do not break it and the pinned existing values must not change), typed errors (`:206-217`), base-fingerprint exclusions (`:277-471`), `clip_fingerprint_inputs` shape and duration normalization (`:474-514`), proposal identity/coverage/merge/replace (`:520-…`), approval and change categories, the record round-trip and hostile-input suite, the request-payload tests (`:2155-2200`, which assert Ref2VA substrings and must keep passing unchanged), and the whole parser/provider block (unchanged until step 02) |
| Adds | aligned-integer authority per clip with the duration/guide-index namespace split and the alignment vector (incl. the 15.00/15.01 equal-aligned negative control); FL2VA request declarations; no-guide-frame-value on the wire; guide-free and no-image requests; byte-identical Ref2VA body; FL2VA-only fingerprint terms and their sensitivity to timing and guide order; `GuideRow` frozen/value contract; `test_fl2va_contract_fields_are_frozen_and_complete` |
| Harness-change | none (the shared FL2VA fixtures arrive in step 04) |
| Quarantine | none |

## Rollback

Pure additive contract. Reverting removes `GuideRow`, the two `RequestClip` fields, the two `SceneRequest` fields and the FL2VA text builders; nothing calls them yet, no Ref2VA output moved, no stored record changes, and the one amended test reverts to its seven-field tuple. No migration is needed in either direction.
