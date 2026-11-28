# Step 03 — Provider adapter, request protocol and strict validation

## Objective

Extend `prompt_enhancement.py` with the **server-side** provider contract: the fixed destination and
environment key, an injectable standard-library transport seam with bounded bytes/time and no
retry, the in-message JSON request protocol with a deterministic payload builder, strict local
response parsing and validation (envelope, coverage, tag syntax, fixed audio slots, re-run media
accounting), bounded sanitized provider errors, and the execution-copy prompt application helper.
No ComfyUI import, no third-party dependency, no workflow-supplied base URL.

## Implementation Details

### File: prompt_enhancement.py (modify)

Append to the module created by step 01; keep the import-clean rule (standard library only at
module level).

Provider configuration (spec P-spec-10; `N4`):

- `PROVIDER_BASE_URL = "https://router.requesty.ai/v1"` — a module constant, server-only. There is
  **no** function parameter, widget, or environment override for the destination, and the
  LLMModelPicker `base_url` output is never consumed; a workflow cannot pair its own URL with the
  server key.
- `CHAT_COMPLETIONS_PATH = "/chat/completions"`, `API_KEY_ENV = "OPENAI_API_KEY"`.
- `DEFAULT_TIMEOUT_SECONDS = 120.0`, `MAX_RESPONSE_BYTES = 2_000_000`,
  `MAX_REQUEST_BYTES = 24_000_000`, `MAX_IMAGES_PER_GENERATION = 9` (the spec's nine logical
  picture slots **per generation**, mirroring `extender.py:155-156` `MAX_IMAGE_REFS`),
  `MAX_OUTPUT_PROMPT_CHARS = 8000`, and
  `max_request_images(clip_count) -> int` = `MAX_IMAGES_PER_GENERATION * max(1, int(clip_count))`.
  The request image bound is therefore **per clip, not per request**: a three-clip scene may carry
  up to 27 distinct images, because the nine-slot limit is a per-generation (per-clip) conditioning
  limit, not a request total (F08). There is no global `MAX_IMAGES` constant.
- `resolve_provider_config(model: str, *, env: Mapping[str, str]) -> tuple[str, str]` — returns
  `(api_key, url)` where `url = PROVIDER_BASE_URL + CHAT_COMPLETIONS_PATH`. Raises
  `ConfigurationError` with a readable message naming the model input when `model` is empty, and
  naming `OPENAI_API_KEY` when the key is absent/blank. It is called **only** when a request is
  actually needed, so Prepare-only reuse, stale rejection, and Off never read the key. It must not
  echo the key, its length, or a prefix.

Transport seam (the single permitted external boundary):

- `def urllib_transport(url, headers, body: bytes, timeout: float) -> tuple[int, bytes]` — the
  default implementation using `urllib.request.Request` + `urlopen`; reads at most
  `MAX_RESPONSE_BYTES + 1` bytes, converts `HTTPError`/`URLError`/timeout into a bounded
  `ProviderError`, and never retries.
- `request_proposal(scene: SceneRequest, requested_ids: Sequence[str], *, transport=None,
  env=None, timeout=DEFAULT_TIMEOUT_SECONDS) -> tuple[ProposalEntry, ...]` — resolves the config,
  builds the payload, performs exactly one POST, and returns validated entries. `transport` and
  `env` are injection points for the brokered suite; the production call site passes neither.

Request protocol (spec "Request JSON is requested in-message and strictly validated locally"):

- `build_request_body(scene, requested_ids) -> bytes` — canonical JSON (UTF-8) with
  `model = scene.model`, `messages = [{"role": "system", "content": scene.system_prompt},
  {"role": "user", "content": [{"type": "text", "text": <instructions + manifest>},
  ...image parts...]}]`. Rules:
  - the system message is exactly the user-supplied system prompt; **no** hardcoded creative
    prompt is added;
  - the text part carries the brief, the per-clip manifest (clip id, sanitized label, duration,
    assigned picture/video slots, the picture-slot → attached-image mapping, fixed selected audio
    slots marked as fixed), the requested clip ids, and a plain-language instruction to answer with
    one JSON object `{"prompts": [{"clip_id": ..., "prompt": ...}]}` — a JSON *schema/mode* is never
    requested, so provider-side schema support is not assumed;
  - each attached image is labelled with an opaque ordinal (`image_1`, `image_2`, …) assigned in
    deduplicated payload order; the manifest line names the label for every picture slot the clip
    uses, and each image is preceded by a short `text` part carrying the same label, so the model
    can never confuse one clip's slot with another clip's image. Labels are ordinals — never a
    filename, path or asset identity — and their bytes count toward `MAX_REQUEST_BYTES`;
  - image parts are `{"type": "image_url", "image_url": {"url": "data:<mime>;base64,<payload>"}}`
    for `scene.images` only — deduplicated by `asset_id`, capped at
    `max_request_images(len(scene.clips))` (never at a per-request total of nine);
  - **never** transmitted: video bytes, audio bytes, audio content identifiers/digests, local file
    names or paths, project keys, the API key, thumbnails, or the previous proposal;
  - `MAX_REQUEST_BYTES` is enforced before the call (over-cap → `EnhancementError`, no call); it is
    the byte bound, `max_request_images(...)` the count bound. The per-clip nine-slot limit is
    **not** re-imposed here: it stays where the spec puts it, in the renderer's per-clip common
    accounting, which step 05 preflights and re-runs.
- `count_request_bytes(body) -> int` is not required; the builder enforces the cap.

Response handling:

- `parse_response(body: bytes) -> tuple[ProposalEntry, ...]` — decode UTF-8 (invalid bytes →
  `ValidationError`), load JSON, read `choices[0].message.content` (string; a list content block
  carrying `type == "text"` is accepted), strip Markdown code fences, then locate the first
  balanced JSON object. Any failure → `ValidationError` with a bounded message that never includes
  the raw body.
- `validate_entries(entries, *, scene, requested_ids, accounting_check=None) ->
  tuple[ProposalEntry, ...]` — all of:
  1. exactly one entry per id in `requested_ids`, in that set (no duplicates → `ValidationError`;
     missing → `ValidationError`; an entry for a clip that is not requested, is Validated, or does
     not exist → `ValidationError`, so an unknown clip id can never be applied);
  2. each prompt is a non-empty string after strip and `len(prompt) <= MAX_OUTPUT_PROMPT_CHARS`
     (over-cap is a readable error, never a silent trim);
  3. tag syntax matches conditioning: module constants `PICTURE_TAG_RE`, `VIDEO_TAG_RE`,
     `AUDIO_TAG_RE` mirror `extender.py:2428-2430` and `extender.py:2131`; every `<Picture N>` must
     name a slot in that clip's `picture_slots`, every `<Video N>` a slot in `video_slots`, and
     every `<Audio N>` a slot in that clip's **fixed** `audio_slots` — a generated tag outside the
     fixed selection is rejected (the `B2`/AC2 case), and the generated text can never change audio
     selection or offsets;
  4. `accounting_check(clip_id, prompt)` is called once per entry when provided; it raises
     `ValueError`/`PreflightError` on an over-limit execution copy, which aborts validation before
     apply or approval. `validate_entries` does **not** convert that exception — it propagates, so
     step 05 surfaces it as `execution_error` with the renderer's message (step 05's raise/silent
     table). Step 05 supplies the callback that runs the shared accounting from step 02.
- `sanitize_provider_error(status: int | None, detail: str, *, secrets: Sequence[str]) ->
  ProviderError` — bounded (≤ 300 chars), every secret occurrence replaced with `[redacted]`,
  non-printable characters stripped, no raw body echo.

Application:

- `applied_prompts(proposal, *, covered_ids) -> dict[str, str]` — the execution-copy prompt map
  (only covered clip ids). It never mutates `clips`; the caller's card text stays authoritative for
  state export, so no write-back loop can occur.
- `applied_entries_for_ui(proposal) -> list[dict]` — ordered
  `{"clip_id", "label", "prompt"}` for the read-only preview (labels sanitized).

Do not add: any retry/backoff, any streaming, any second endpoint, any dependency, any
`base_url` parameter, any audio/video serialization.

## Files to Create/Modify

| File | Action |
|---|---|
| `prompt_enhancement.py` | modify |
| `tests/test_prompt_enhancement.py` | modify (append a provider/validation group; step 01's cases stay untouched) |

## Unit Test Requirements

Test type: `unit`; speed `fast`; determinism `deterministic`; no markers. Transport is a recording
fake (a list of `(url, headers, body, timeout)` tuples); `env` is a plain dict. No socket is opened:
assert that the default transport is never used by the tests.

### Test Scenarios

1. **Configuration gate, zero calls.** Empty `model` → `ConfigurationError` naming the model;
   missing/blank `OPENAI_API_KEY` → `ConfigurationError` naming the variable; in both cases the fake
   transport recorded zero calls. With a valid config the recorded URL is exactly
   `https://router.requesty.ai/v1/chat/completions` and `Authorization` carries the key.
2. **Fixed destination.** No argument, widget, scene field, or env value can change the recorded
   host; a scene carrying an unexpected `base_url` key still posts to the fixed URL.
3. **Payload content.** Two clips, one shared sparse picture and a clip-local picture at slot 3:
   the text part names each clip with its assigned picture/video slots and its fixed audio slots
   marked fixed; the image parts are deduplicated by `asset_id`; no part contains an audio payload,
   an audio digest, a filesystem path, a project key, or the API key.
4. **Payload bounds (the F08 oracle).** A three-clip scene carrying 10 distinct images (shared
   Pictures 1–7 plus a different local Picture 8 on each clip, 8 slots per clip) is **accepted**,
   and the recorded payload carries all 10 deduplicated image parts — the spec's nine-slot limit is
   per generation, so enabled modes must not refuse a scene the Off path renders. Then
   `max_request_images(3) + 1` (= 28) distinct images is refused before any transport call, an
   over-`MAX_REQUEST_BYTES` payload is refused before any transport call, and an over-cap single
   prompt is refused. Assert `max_request_images(0) == max_request_images(1) == 9`.
5. **Response parsing.** A valid envelope parses to entries; fenced JSON parses; a `content` list
   with one text block parses; invalid UTF-8, a non-JSON body, a missing `choices`, and a
   non-object content all raise `ValidationError` without echoing the body.
6. **Coverage validation.** Duplicate clip id, missing requested clip, an entry for an
   unrequested/Validated/unknown clip, an empty prompt and an over-long prompt each raise
   `ValidationError`.
7. **Tag validation (the `B2`/AC2 oracle).** Per clip with `picture_slots=(1,2,3)`, `video_slots=(1,)`
   and fixed `audio_slots=(1,)`: `<Picture 9>` rejected; `<Video 2>` rejected; `<Audio 2>` rejected
   (the exact AC2 clip-3 case: 9 pictures + 2 videos + default single-audio selection = 12 items,
   generated `<Audio 2>` would make 13); `<Audio 1>` accepted; case-insensitive and padded tag
   spellings (`<audio  1>` style whitespace) are treated exactly as conditioning treats them.
8. **Accounting re-check.** The callback is invoked once per entry in request order; a callback
   raising `ValueError` (over-limit clip) aborts validation and no entry set is returned.
9. **Transport failures.** HTTP 500, `URLError`, a timeout, and an oversized body each produce a
   `ProviderError` whose message is ≤ 300 characters, contains no key material and no raw body, and
   the fake transport recorded exactly one call (no retry).
10. **Secrets never leak.** A provider body that echoes the API key and a local path appears
    redacted/stripped in the raised error's `message` and `category`.
11. **Application.** `applied_prompts` returns overrides only for covered ids and leaves the input
    clip dicts untouched (deep-compare before/after); `applied_entries_for_ui` keeps request order
    and sanitized labels.

### Dependencies to Mock

- Provider transport: one recording fake passed as `transport=`.
- Environment: a plain mapping passed as `env=`; for the "never read" assertions use a mapping that
  raises on item access.
- No filesystem, no network, no ComfyUI.

### Run Command

```
python -m pytest tests --confcutdir tests -p no:cacheprovider -q --tb=short -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal
```

(targeted during the step: `python -m pytest tests/test_prompt_enhancement.py -q`.)

## Test Ownership

group: prompt-enhancement-provider
action: modify
contracts: AC2, AC3, AC6
files: tests/test_prompt_enhancement.py

The companion unit record `python-prompt-enhancement` (build-unit
`tests/test_prompt_enhancement.py`) is declared once by step 01; this step extends that same unit and
does not declare a second one.

**Affected test paths:** `tests/test_prompt_enhancement.py` (mode: amend-mechanical — append the provider group; step 01's contract cases stay unmodified).

## Acceptance Criteria

1. The destination is a module constant with no override path; the key is read only through
   `resolve_provider_config`, and only when a request is required.
2. Exactly one POST per request; no retry, no streaming, no second endpoint, no new dependency
   (`pyproject.toml` untouched).
3. A payload contains only the promised inputs; a recorded synthetic payload carries no audio/video
   bytes, no audio identity/digest, no path, no key, no project key.
4. Every malformed/hostile response fails closed with a readable, bounded, redacted error before any
   prompt is applied.
5. Step 01's existing cases still pass unmodified; existing Python and JavaScript suites stay green.

## Premise references

P-spec-03, P-spec-07, P-spec-08, P-spec-09, P-spec-10.

## Boundary declaration

Durable/stateful boundary: one outbound HTTPS request to the fixed Chat Completions destination,
bounded in bytes and wall time, with the credential read from the process environment at call time.
No persistent write in this step (the proposal record is step 01's boundary). Explicit N/A: no
ComfyUI object, no render, no GPU.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | step 01's contract cases in `tests/test_prompt_enhancement.py` (this step appends a provider group; it must not rewrite an existing assertion), plus `tests/test_project_autosave.py`, `tests/test_project_seeds.py`, `tests/test_cross_volume_preview_restore.py` and all six tracked `tests/*.test.mjs` files |
| Adds | fixed-destination/key-or-model configuration gate with zero-call proof; bounded single-POST transport; in-message JSON request protocol and deterministic payload; payload privacy and size bounds including the per-generation image-count bound (9 × clips) that keeps multi-clip scenes sendable; response parsing; coverage validation; tag-vs-fixed-audio-slot rejection; accounting re-check callback; sanitized bounded provider errors; execution-copy prompt application |
| Harness-change | none |
| Quarantine | none |
