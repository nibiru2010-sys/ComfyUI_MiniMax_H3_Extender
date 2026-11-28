# Step 01 — Prompt-enhancement contract core

## Objective

Create `prompt_enhancement.py` as the single authoritative, import-clean contract module for
prompt enhancement: the mode vocabulary and typed errors, the scene/request and proposal data
model, the immutable **base fingerprint**, the persisting **per-component digest** record, the
coverage set and **proposal identity**, the coverage-expansion merge, the approval comparison
with sanitized change categories derived from those digests, and the bounded, atomically
written, owner-scoped **proposal record** store. No network, no ComfyUI import, no render.

## Implementation Details

### File: prompt_enhancement.py (create)

Module rules that every later step depends on:

- **Import-clean.** Module-level imports are the Python standard library only. Any
  `extender` / `comfy` / `torch` access is function-local (the fork's `ref2va_independent.py:584`
  and `:667` already use that lazy idiom for `from . import extender as e`). The brokered suite
  imports this module directly with the repository root on `sys.path`; a module-level ComfyUI
  import would make it un-unitable.
- No side effects at import: no directory creation, no environment read, no file I/O.

Constants and vocabulary:

- `MODE_OFF = "off"`, `MODE_AUTOMATIC = "automatic"`, `MODE_REVIEW_FIRST = "review_first"`,
  `MODES = (MODE_OFF, MODE_AUTOMATIC, MODE_REVIEW_FIRST)`; `normalize_mode(value) -> str`
  (unknown/empty → `MODE_OFF`, so an old graph stays Off).
- `PROPOSAL_SCHEMA_VERSION = 1`, `PROPOSAL_DIR_NAME = "prompt_enhancement"`,
  `PROPOSAL_KEEP = 2` (bounded per-owner history), `PROPOSAL_MAX_BYTES = 2_000_000`,
  `MAX_ENTRY_CHARS = 8000`.
- Sanitized stale-change category vocabulary (closed set, no free text):
  `CHANGE_BRIEF = "brief"`, `CHANGE_SYSTEM_PROMPT = "system prompt"`, `CHANGE_MODEL = "model"`,
  `CHANGE_CLIPS = "clips/references"`, `CHANGE_REFRESH = "refresh"`,
  `CHANGE_NEWLY_ELIGIBLE = "newly eligible clip"`, `CHANGE_UNKNOWN = "inputs changed"`.
- Typed errors: `class EnhancementError(Exception)` carrying `category: str` and a readable,
  bounded `message`; subclasses `ConfigurationError`, `PreflightError`, `ProviderError`,
  `ValidationError` (step 03 raises the latter two; step 05 raises the first two). Error text
  never embeds a key, a raw provider body, a user path or prompt content.

Data model (frozen dataclasses; the exact field set is the contract other steps consume):

- `class RequestClip`: `clip_id: str`, `label: str` (sanitized display name, never a path),
  `duration_seconds: float`, `picture_slots: tuple[int, ...]`, `video_slots: tuple[int, ...]`,
  `audio_slots: tuple[int, ...]`, `picture_assets: tuple[str, ...] = ()` (index-aligned with
  `picture_slots`: the resolved content identity of the image each picture slot uses for that clip,
  never a filename or path — the association the request needs so two clips can share one slot yet
  point at different images).
- `class RequestImage`: `asset_id: str` (content identity, never a filename/path),
  `display_name: str` (sanitized `image_1.png`-style), `mime: str`, `data: bytes`.
- `class SceneRequest`: `system_prompt: str`, `brief: str`, `model: str`,
  `clips: tuple[RequestClip, ...]`, `images: tuple[RequestImage, ...]`.
- `class ProposalEntry`: `clip_id: str`, `prompt: str`.
- `class Proposal`: `schema_version: int`, `base_fingerprint: str`,
  `entries: tuple[ProposalEntry, ...]`, `identity: str`, and
  `components: Mapping[str, str]` — the per-component digests of the base inputs the proposal
  was built from, keyed by `COMPONENT_KEYS = ("brief", "system_prompt", "model", "clips",
  "refresh")`, each value a lowercase sha256 hex string. **Digests only**: no brief text, no
  system-prompt text, no model string, no clip name, no reference identity, no image or audio
  byte is stored. `components` is **not** part of `identity` (it is derived from base inputs
  that `identity` already covers through the base fingerprint), so it can never perturb
  approval equality.

Base fingerprint (spec "Architecture Reference → Pattern to Follow"; the `B1`/`B3` boundaries):

- `clip_fingerprint_inputs(clip: Mapping, *, picture_keys: Sequence[str | None],
  video_keys: Sequence[str | None], audio_slots: Sequence[int]) -> dict` — per clip returns
  `id`, `name`, `duration` (effective seconds exactly as
  `extender.py:3052-3056` normalizes it), the ordered actionable picture/video slot →
  content-identity pairs, and the fixed selected standalone-audio slot list.
- `base_fingerprint(*, brief, system_prompt, model, refresh_revision, clips) -> str` — a versioned
  sha256 over canonical JSON (`sort_keys=True`, separators `(",", ":")`, `ensure_ascii=True`) of
  `{"v": PROPOSAL_SCHEMA_VERSION, "brief": normalize_brief(brief), "system_prompt": ...,
  "model": ..., "refresh": int(refresh_revision), "clips": [...]}`.
- **Excluded by construction** (each exclusion is a named invariant with its own test): clip
  `validated`/lock state; clip `seed`/`seed_mode`; the clip prompt text *except* through the
  derived fixed audio selection; prompts generated by this feature; render/cache transient fields;
  `enhancement_approval`; and effective audio *content* identity (renderer-only, step 02).
- `normalize_brief(text) -> str` — strip trailing whitespace per line and surrounding whitespace, so
  a reformat that changes no text does not stale an approval.
- `component_digests(*, brief, system_prompt, model, clips, refresh_revision) -> dict[str, str]` —
  one sha256 per `COMPONENT_KEYS` entry (`clips` is the canonical `clip_fingerprint_inputs` list,
  `refresh` the integer revision), using the same canonical-JSON rule as `base_fingerprint`. This is
  the **only** thing the record needs in order to explain a stale approval later; the raw inputs are
  never persisted, and `"clips"` covers the clip identity/name/duration/slot-assignment/fixed-audio
  set as one component (the spec's "clips/references" category).
- `record_comparison_inputs(proposal) -> dict | None` — the previous side of
  `approval_change_categories`: `{"components": dict(proposal.components), "covered":
  covered_clip_ids(proposal), "eligible": ()}`. Returns `None` for a `None` proposal.

Coverage and identity:

- `eligible_clip_ids(clips) -> tuple[str, ...]` — all clips with `validated` false, in order.
- `build_proposal(*, base_fingerprint, entries, components) -> Proposal` —
  `identity = proposal_identity(base_fingerprint=..., entries=...)` where
  `proposal_identity(*, base_fingerprint, entries) -> str` is a sha256 over
  `{"v": PROPOSAL_SCHEMA_VERSION, "base": base_fingerprint, "entries": [[clip_id, prompt], ...]}`
  in request order. `components` is stored on the returned value (and therefore in the record).
  A `full` request with an **empty eligible set** legitimately builds a proposal with
  `entries == ()` bound to the current base (see `request_required`).
- `covered_clip_ids(proposal) -> tuple[str, ...]`, `uncovered_clip_ids(proposal, eligible)`.
- `merge_coverage(proposal, new_entries) -> Proposal` — previous entries stay **byte-identical and
  in their original order**, new entries appended; a new identity results; `components` and
  `schema_version` are carried over unchanged (a coverage expansion does not change the base). This
  is the coverage-expansion row of the spec table.
- `approval_matches(proposal, approval) -> bool` — constant-form comparison of the opaque identity;
  `False` for empty/None.
- `approval_change_categories(previous, current) -> tuple[str, ...]` — both sides are
  `record_comparison_inputs`-shaped mappings: `components` (the five `COMPONENT_KEYS` digests),
  `covered` and `eligible` clip-id sequences. It compares **digests, never raw text**, and returns
  only closed-vocabulary members in the fixed order `(CHANGE_BRIEF, CHANGE_SYSTEM_PROMPT,
  CHANGE_MODEL, CHANGE_CLIPS, CHANGE_REFRESH, CHANGE_NEWLY_ELIGIBLE)` — the last one when a current
  eligible id is absent from `previous["covered"]`. An identical difference-free comparison returns
  `()`; a digest difference in a key outside `COMPONENT_KEYS`, or either side missing
  `components`/`covered`/`eligible`, yields `(CHANGE_UNKNOWN,)` so the caller never has to invent
  text. It never returns free text.
- `resolve_proposal(record, *, base_fingerprint, eligible) -> dict` — **the three-row table of the
  spec, as pure logic**; returns
  `{"action": "reuse" | "supplement" | "full", "requested_ids": tuple[str, ...], "proposal":
  Proposal | None}`. It performs no I/O and no provider call; step 05 executes its verdict and
  computes the stale categories separately.
- `request_required(verdict) -> bool` — `bool(verdict["requested_ids"])`. This is the single
  zero-call rule step 05 obeys: a `full` verdict over an **empty eligible set** requests no ids, so
  an empty requested set never calls the provider and never becomes an error (F10). It is
  **not** a write predicate: step 05 writes a record only when the verdict actually produced a
  proposal (`full` or `supplement`), never on the `reuse` row (F21).

Proposal record store (bounded, atomic, owner-scoped; the durable boundary of this step):

- `proposal_root(cache_root: Path) -> Path` — `<cache_root>/prompt_enhancement`; the caller passes
  the Extender cache root (`motion_context_disk.py:490` `_CACHE_ROOT`, created by
  `_ensure_cache_root()` at `:523`), so this module never invents a second storage location.
- `record_stem(owner: str) -> str` — sanitized owner (`[A-Za-z0-9._-]`, mirroring
  `motion_context_disk._safe_name` at `:517-520`); never a path fragment from user input.
- `read_proposal(cache_root, owner) -> Proposal | None` — tolerant: missing file, unreadable
  bytes, invalid JSON, unknown `schema_version`, wrong shape (including a missing/malformed
  `components` mapping or a value that is not a 64-hex digest for one of `COMPONENT_KEYS`), or an
  oversized record all return `None` (an unknown or incomplete-vocabulary record is never trusted);
  it never raises into the node.
- `write_proposal(cache_root, owner, proposal) -> None` — canonical JSON (including `components`),
  `PROPOSAL_MAX_BYTES` cap (over-cap → `EnhancementError`, nothing written), temp file + `flush` +
  `os.fsync` + `os.replace` so a reader never sees a partial record; keeps at most `PROPOSAL_KEEP`
  records (`<stem>.<n>.json` newest-wins ring, `<stem>.json` for the newest) and prunes the rest.
  The record contains no image bytes, no audio bytes/identities, no key, no raw error text, and no
  raw brief/system-prompt/model text.

Do not add a `clear_proposal` helper: the spec keeps the bounded server record when any mode
switches to Off ("The bounded server record is kept, so returning to an enabled mode with the same
base makes no call"), an explicit Refresh changes the base and therefore writes a new record, and no
other path may invalidate a cached proposal (F14).

## Files to Create/Modify

| File | Action |
|------|--------|
| `prompt_enhancement.py` | create |
| `tests/test_prompt_enhancement.py` | create |

## Unit Test Requirements

Test type: `unit`; speed `fast`; determinism `deterministic`; areas default (auto-derived from
path `tests/`); no markers added. Import the module directly:
`sys.path.insert(0, str(Path(__file__).resolve().parents[1]))` then `import prompt_enhancement`.
Build scenes from plain dicts only — no ComfyUI, no torch, no network.

### Test Scenarios

1. **Fingerprint stability (the `B1` oracle).** Two identical scene dicts → identical
   `base_fingerprint`. Then, one at a time, each of these must leave the fingerprint
   **unchanged**: a clip's `seed` change; a clip's `seed_mode` change; marking a clip `validated`;
   editing a clip's card prompt while the derived fixed audio selection is unchanged; reordering
   transient/unknown keys in the input mapping; a trailing-whitespace-only reflow normalized by
   `normalize_brief`.
2. **Fingerprint sensitivity (the `B3`/base-edit oracle).** Each of these must change it:
   `brief`; `system_prompt`; `model`; `refresh_revision`; a clip `id`; a clip `name`; a clip
   `duration`; clip add/delete/reorder; a picture slot's content identity; a video slot's content
   identity; the fixed selected audio slot list.
3. **Identity and coverage.** `identity` changes iff an entry's clip id or prompt text changes;
   `covered_clip_ids` is ordered; `uncovered_clip_ids` excludes `validated` clips;
   `merge_coverage` leaves the previous two entries byte-identical and yields a new identity plus
   widened coverage.
4. **Approval comparison from persisted digests (the F01 oracle).** Equal identity → `True`;
   `None`/empty → `False`. Build a proposal for scene A, write it to `tmp_path`, read it back, change
   exactly one base input, recompute `component_digests`, and assert the category tuple from
   `approval_change_categories(record_comparison_inputs(record), current)`: `brief` →
   `("brief",)`; `system_prompt` → `("system prompt",)`; `model` → `("model",)`; a picture or video
   content identity, a clip add/delete/reorder/rename/duration change or a changed fixed audio
   selection → `("clips/references",)`; `refresh_revision` → `("refresh",)`; un-validating a clip
   that was excluded as Validated at proposal time (absent from `covered`) →
   `("newly eligible clip",)`; two simultaneous edits → both members in the fixed order. A
   `previous` side without `components` yields `("inputs changed",)`; an unchanged comparison yields
   `()`. No category outside the closed vocabulary can be returned. The categories must be reachable
   **from the record alone** (this case fails if the record does not persist the digests), and the
   serialized record bytes must contain none of the fixture's brief, system-prompt or model strings.
5. **`resolve_proposal` three-row table.** (a) record matches the base and covers every eligible
   clip → `reuse`, zero requested ids, same identity; includes the case of a newly Validated clip
   that is still *covered*; (b) record matches the base but one eligible clip is uncovered →
   `supplement` requesting exactly that clip id; (c) base differs (and the refresh case) →
   `full` requesting all eligible ids. A `None` record → `full`. Empty eligible set (every clip
   Validated) → `full` with `requested_ids == ()` and `request_required(verdict) is False` (the
   zero-call case); a non-empty requested set → `request_required(...) is True`. A
   `build_proposal(entries=())` over the current base round-trips through the record and compares
   equal on a second run.
6. **Record round-trip and tolerance.** `write_proposal` then `read_proposal` → equal value
   including `components`; truncated bytes, invalid JSON, `schema_version: 99`, a list payload, a
   `None` identity, a missing `components` key and a `components` value that is not a hex digest all
   read back as `None` and never raise.
7. **Atomicity and bounds.** A payload that fails serialization is refused with no `.tmp`
   residue and the previous record still readable byte-identically; an over-cap payload is refused
   without writing; writing `PROPOSAL_KEEP + 2` records leaves at most `PROPOSAL_KEEP` files for
   that owner (use `tmp_path`).

### Inputs/Outputs and State Verification

- Inputs: in-test dict scenes and proposals; `tmp_path` as `cache_root`.
- Outputs: deterministic hex digests (assert equality/inequality relations, never a hardcoded
  digest computed from the implementation), proposal objects, record files.
- State: `tmp_path` file listing/size before and after each store call; no write on a refused or
  unknown record; no file created by a pure fingerprint/identity call.

### Dependencies to Mock

- Filesystem only, via `tmp_path`.
- Environment: a mapping that raises `AssertionError` on item access is passed into every function
  that could conceivably read configuration, proving this step's surface reads none.

### Run Command

```
python -m pytest tests --confcutdir tests -p no:cacheprovider -q --tb=short -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal
```

(`PYTHONUTF8=1` in the environment; targeted during the step:
`python -m pytest tests/test_prompt_enhancement.py -q`.)

## Test Ownership

group: prompt-enhancement-contract
action: create
contracts: AC3, AC4
files: tests/test_prompt_enhancement.py

unit: python-prompt-enhancement
covers: prompt_enhancement.py (modes, typed errors, base fingerprint, per-component digests, coverage, proposal identity, coverage merge, digest-derived approval comparison, empty-request zero-call rule, bounded atomic proposal store — and, from step 03 on, the provider adapter, request protocol, response validation and execution-copy application)
consumers: extender.py enabled-mode orchestration (step 05); the node's blocked prepare/stale payloads
build-units: tests/test_prompt_enhancement.py

**Affected test paths:** `tests/test_prompt_enhancement.py` (mode: add).

## Acceptance Criteria

1. `prompt_enhancement.py` imports with the standard library only; `python -c "import sys; sys.path.insert(0,'.'); import prompt_enhancement"` succeeds in an environment without ComfyUI or torch.
2. Every exclusion in the "Excluded by construction" list has a named test; every sensitivity has a named test.
3. `resolve_proposal` reproduces the spec's three-row table without I/O, and an empty requested set
   reports `request_required(...) is False` (no provider call).
4. `read_proposal` never raises on hostile input; `write_proposal` is atomic and bounded.
5. The stale change categories are derivable from the persisted per-component digests alone (the F01
   oracle), and the record contains no raw brief, system-prompt, model or reference text.
6. The existing Python and JavaScript suites stay green and unmodified.

## Premise references

P-spec-08, P-spec-09, P-spec-12.

## Boundary declaration

Durable/stateful boundary: the proposal record directory `<Extender cache root>/prompt_enhancement/`
(atomic replace, bounded history, tolerant read, per-component digests only — no raw brief,
system-prompt, model or reference text in the record). Explicit N/A: no network, no credential read,
no ComfyUI object, no render, no cache-manifest mutation.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | `tests/test_project_autosave.py`, `tests/test_project_seeds.py`, `tests/test_cross_volume_preview_restore.py`, and all six tracked `tests/*.test.mjs` files — unmodified; this step only adds a new module and a new test module |
| Adds | prompt-enhancement contract: base fingerprint composition and every named exclusion/sensitivity, the persisted per-component digest set and the digest-derived closed-vocabulary change categories, coverage set, proposal identity, coverage-expansion merge with byte-identical earlier entries, approval comparison, `resolve_proposal` three-row verdict, the `request_required` zero-call rule for an empty requested set, tolerant record read, atomic bounded record write |
| Harness-change | none (no marker registration, no `conftest.py`, no pytest configuration change; `pyproject.toml` remains without a `[tool.pytest.ini_options]` section) |
| Quarantine | none |
