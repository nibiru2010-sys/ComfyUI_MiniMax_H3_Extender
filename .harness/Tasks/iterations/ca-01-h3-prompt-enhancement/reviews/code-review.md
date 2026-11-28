# CA-01 code review — cumulative history

## Round 1 — NEEDS-REVISION — 1e37e3c4f2800163aedf98c7fabe6f92c4f087a8

Reviewer: CallAgent unified advisor (first formal code review), task/address `advisor-277256d2`
Independence: This is a fresh advisor session, separate from every implementation worker and from the orchestrator session. It did not write any delivered code, test, spec or plan text, and it made none of the decisions under review. The earlier CallAgent advisor sessions (`advisor-27728925` for the spec, `advisor-22b11ce5` for the plan) are separate sessions; nothing carries over from them except the persisted artifacts.
Model/route: Claude Opus 5.5 (`claude-opus-5-5`) through Claude Code under CallAgent advisor dispatch; no substitution.

### Reviewer verdict

**Scope.** Delivered diff `b1ddb52..1e37e3c`, with the change set listed in the brief. Reviewed against spec `CA-01-specs.md` (`sha256:90eb0aeef9fd688f4c26a63d38edc21251f6f5dc14bd0b89bafdde2c27b9e864`, re-hashed: match) and the approved plan set (`d085cf4e…55c3`). Evidence comes from reading the source at `1e37e3c` and from one stdlib-only local probe of `prompt_enhancement.build_request_body`. The probe used a synthetic scene, made no network call and wrote nothing to the repository. I did not rerun the suites; the supplied gate receipts are taken as given.

**Verdict: NEEDS-REVISION** — four blocking findings (F1–F4). F1 is the substantive one: it is the spec's central reference-correctness obligation (AC2). F2–F4 are small, local fixes.

**What holds (verified in source at `1e37e3c`):**

- **Queue-boundary protocol.**
  - Every non-`render` decision returns `_blocked_result`: six `ExecutionBlocker(None)` outputs plus the UI payload (`extender.py:5493`, called from the tail of `_extend_enhanced`). Prepare, stale and provider/validation-error passes therefore never call `renderer`, never sample, never reach Final Decode and never touch the render manifest or cache. `cache_state` is read-only (`ref2va_independent.py:535-558`).
  - An approval renders only when `resolve_proposal` returns `reuse` and `hmac.compare_digest` matches the stored identity. Every other approval is `stale`, with zero provider calls and no record write.
  - The approval is never written into the record, `clips_json` or the payload.
- **One call and coverage.**
  - `reuse` performs no `write_proposal`.
  - `supplement` requests only `uncovered_clip_ids` and appends byte-identical earlier entries (`merge_coverage`).
  - Lock state is excluded from the base fingerprint, so locking a clip keeps the identity and the approval.
  - Render provenance never includes the proposal identity. Audio-content replacement is a renderer-side provenance miss for that clip only.
- **Off path.**
  - For a legacy unmarked checkpoint, `needs_provenance` is False, so the original COMPUTED hard-reuse block runs unchanged.
  - The rewritten in-loop accounting equals the original `_reference_count(clip_refs) + active videos + selected audios` for normalized local refs. Override warnings keep their order (pictures, videos, audios).
  - The `owner` / `_final_decode_profile_from_prompt` reorder in `extend()` is pure (`extender.py:3240-3274`).
  - Status text gains a suffix only when a *marked* checkpoint re-renders.
- **Validation.** Duplicate, missing, unrequested, unknown and empty prompts are rejected, as are prompts over 8000 characters. Picture/Video tags outside the clip's slots and Audio tags outside its fixed selection are rejected too. The tag regexes are identical to conditioning (`extender.py:2147`, `:2444-2445`). Audio selection and offsets stay card-derived: `readonly_audio_plan` and `pin_audio_plan` are shared with the renderer.
- **Privacy.**
  - The key is read only inside `request_proposal`, after the body is built and bounded. The destination is a module constant with no override.
  - No audio or video bytes, paths or audio digests are serialized.
  - Errors are capped at 300 characters with the key redacted.
  - Payload text reaches the DOM only through `textContent`.
- **License and notices.** `LICENSE` and `THIRD_PARTY_NOTICE.md` are unchanged in the diff. `CHANGES.md` disclaims any re-licensing.

### Findings

**F1 — blocking — the outbound request does not tell the model which attached image is which clip's `<Picture N>` (spec AC2, Integration Points).**

- **Location:** `prompt_enhancement.py:1028-1037` (`_manifest_line` emits only `picture_slots=1,3`), `prompt_enhancement.py:1066` ("Attached images: N … in scene order"), and `prompt_enhancement.py:1111` (`build_request_body` emits bare `image_url` parts). Also `extender.py:5340`: `display_name` is built but never transmitted (`"image_1" in body` is False).
- **Spec obligation:** "Use a sanitized display name for each image asset and map each tag inside each clip. Associate globally deduped payloads with clip/slot manifest entries." AC2 requires a fixture with different local images at logical Picture 3 across two clips to produce "an unambiguous one-request mapping".
- **Failure scenario:** the probe used clip c1 and clip c2, each with `picture_slots=(1,3)`. Picture 1 is shared (A); Picture 3 differs (B for c1, C for c2). The recorded request contains three images and two identical manifest lines (`picture_slots=1,3`), with no association. The model cannot tell whether c1's Picture 3 is image 2 or image 3. It can therefore write c1's prompt about C's content while the sampler conditions c1 on B. That is exactly the wrong-reference outcome the feature exists to prevent.
- **Test gap:** the step-03 payload test asserts deduplication and the absence of secrets only. No test asserts a slot→image association.
- **Required outcome:**
  - Each manifest line names, for every picture slot, the attached image it uses (for example `Picture 1=image_1, Picture 3=image_2`).
  - The image parts carry the same labels in the same order.
  - Shared slots resolve to the same label; differing local slots resolve to different labels.
  - Add a payload test covering exactly the AC2 two-clip case.
- **Routing note (the orchestrator classifies under `execution-changes.md`):** this fails a named spec obligation, so it is a repair (R). Because the step-01 `RequestClip` field set (`picture_slots: tuple[int, ...]`) has to carry the association, it probably needs an associated P record. The spec does not change.

**F2 — blocking — a Review-first Prepare, stale or error pass wipes the UI's per-clip cache state.**

- **Location:** `extender.py:5411` (`_enhancement_base_state`) returns no `cached_clip_ids`, `validated_clip_ids`, `computed_clip_ids` or `computed_indices`. `web/extender.js:8849-8857` (`onExecuted`) unconditionally sets each of these from `info` to an empty set.
- **Failure scenario:** in Review first with four computed checkpoints, Queue to prepare. `onExecuted` empties `runtime.cachedClipIds` and `runtime.computedClipIds`:
  - every card loses its computed/validated badge (`web/extender.js:2293-2299`);
  - the color editor is disabled (`:5991-6000`);
  - ticking **Validated** on clip 1, a natural action while reviewing prompts, is refused with "cannot be marked Validated because its cache does not exist yet" (`:6604-6612`).

  Off and Automatic are unaffected because the renderer's payload carries these fields.
- **Required outcome:** the blocked payload carries the current cache-derived id sets (from the already-read `cache_state`), or the frontend skips those resets for an enhancement-only payload. Add a JS test: payload `ready` → cached ids preserved → Validated toggle accepted.

**F3 — blocking — a configuration, preflight or interrupt failure leaves the enhancement region stuck in "Preparing prompts…" or "Generating…".**

- **Location:**
  - `afterQueued` sets `preparing` or `generating` (`web/extender.js:8406-8410`).
  - By design, `ConfigurationError` and `PreflightError` are raised as `execution_error`. These include an unsupported combination, a missing key or model, a media overflow, an image-count or byte overflow, an unreadable reference and a record-write failure. They carry no `h3_extender_state` payload.
  - The `execution_error` and `execution_interrupted` listeners (`:8658-8665`) call only `clearTransientRenderingState`, which never touches `runtime.enhancement`.
- **Spec obligation:** sketch-manifest transition `[automatic, review-first] → error` on "configuration, preflight, provider or validation error". Only provider and validation errors reach `error` today.
- **Failure scenario:** with Review first and `OPENAI_API_KEY` unset (or MODE: FL2VA), Queue. ComfyUI shows its error, but the region keeps saying "Preparing prompts…" indefinitely. With Automatic plus an interrupt during the provider call, it keeps saying "Generating with the approved prompts…".
- **Required outcome:** on `execution_error` or `execution_interrupted` for an Extender whose enhancement status is `preparing` or `generating`, move to `error` with a bounded message, or back to the previous state for an interrupt. Add a JS test.

**F4 — blocking (operative user instruction) — the README install advice yields a broken install.**

- **Location:** `README.md:105` ("Install it as a separate custom-node folder (for example alongside the original, under another folder name)").
- **Failure scenario:** with both packs enabled, both register the Python class `MiniMaxH3Extender` (the later-loaded pack silently overrides the mapping) and the frontend extension `MiniMaxH3.Extender` (`web/extender.js:8608`). The ComfyUI frontend refuses a second extension with the same name, so the fork's Python can run behind the original's JavaScript, or the reverse. The enhancement region then goes missing or ends up mismatched with the server contract.
- **Required outcome:** state that only one of the two folders may be enabled at a time (move or disable the original, keeping it as a backup).

**F5 — non-blocking — an enabled render whose effective identity is unknown writes no `enhanced` marker, so a later Off run hard-reuses that enhanced-prompt checkpoint as if it were card-derived.**

- **Location:** `ref2va_independent.py:326`; `extender`-side `render_provenance=(current_provenance if enhancement_active else None)`.
- **Scenario:** an AUDIO waveform that `effective_audio_identity` cannot convert (for example a bf16 tensor, where `.numpy()` raises) leads Automatic to render clip k from its enhanced prompt and store it unmarked. Switching to Off then takes the legacy hard-reuse: the enhanced output stays, with no "re-rendered from card text" note.
- **Why non-blocking:** this conforms to the approved plan text (step 04 item 1 and scenario 16: "A `None` value writes **nothing** — no provenance fields and no `enhanced` marker"). The spec does not say whether the marker is written when identity is unknown, and the trigger is rare.
- **Optional fix:** write the marker with no reusable provenance, which Off would then treat as `provenance-missing`. That changes an approved plan decision, so it routes through `execution-changes.md` if adopted.

**F6 — non-blocking — reference images are read from disk on every enabled pass, including zero-call reuse, approval and stale passes.**

- **Location:** `extender.py:5815` runs before `_resolve_enhancement_execution`.
- **Effect:** this adds I/O, and a missing reference file turns a pass that needs no request into a "media" `execution_error`. The renderer would need the file anyway, so no wrong output results.
- **Suggestion:** load lazily inside `request_entries`.

**F7 — non-blocking — the record's stored `identity` is trusted on read instead of being recomputed from `base_fingerprint` and `entries`.**

- **Location:** `prompt_enhancement.py:635-676`.
- **Effect:** a corrupted or older-format record whose identity still equals a displayed approval would render entries that identity never covered.
- **Suggestion:** recomputing on read costs little and makes the record self-verifying. This is local-trust hardening only.

**F8 — non-blocking — UI and documentation precision.**

- **(a)** Approve stays enabled after switching from Review first (`ready`) to Automatic (`web/extender.js:7440` checks only `mode !== "off"`). Automatic ignores the approval, so this is only misleading.
- **(b)** Any card-prompt edit marks `changed — clips/references`, even when the fixed audio selection is unchanged. This is conservative, and the re-Queue costs nothing.
- **(c)** `CHANGES.md:29` says "The Off path is untouched: it returns before any of this". In fact `run()`'s Off loop was refactored (accounting authority, overlay, marked-checkpoint gate); the behaviour is equivalent, but the sentence overclaims.
- **(d)** `README.md:99` says an enhanced clip "is re-rendered once from its card text". That is not true when its provenance matches (it is reused) or in the F5 case.
- **(e)** Deviation 8's claim that the Off layout is "pixel-identical" is inaccurate: the card row is 33 px shorter and a collapsed strip is visible. This is acceptable because AC5 requires a discoverable mode control in Off.

**F9 — non-blocking (test economy) — the `validated` branch in `validate_entries` is unreachable in production.**

- **Location:** `prompt_enhancement.py:1347-1352`.
- **Reason:** `RequestClip` carries no `validated` field, and a Validated clip is never in `requested_ids`, so the "not requested" guard fires first. The test for that branch exercises only the mapping-input form.
- **Effect:** behaviour is still correct, but the test is a weak, unrelated-reason oracle for the Validated case.

### Implementation deviations 1–9 (correctness judgement)

1. **`video_fps_hints` and `fps=None`:** correct. It is additive and unused by callers, so `run()` falls back to `e.FPS`, the original value.
2. **Inner keys `pictures`/`videos`/`audio_slots`:** correct and consistently consumed.
3. **Duration constants mirrored:** acceptable, given the parity test.
4. **Plain `dict` for `components`:** correct. It is never mutated. `merge_coverage` shares the same object, which is harmless.
5. **Record contents:** verified as entries, digests, base and identity, with no image bytes, credential, brief or system prompt. F7 is hardening only.
6. **Seventh alias and module-level closure:** correct. The closure ignores the prompt text, which is fine because accounting is text-independent once audio is fixed.
7. **Re-render notes in the status string:** correct. In Off it appears only for marked checkpoints, which is spec-required.
8. **Overlay plus height constant:** acceptable; the claim is corrected in F8(e).
9. **Prepare resolves the lazy model:** accepted as a declared SHOULD deviation. There is no sampling or export on Prepare.

### Test adequacy

- The flow, render and JS suites assert behaviour, not shape: call counts at the recording transport, `ExecutionBlocker` message `None`, recorded `applied_prompts`, record bytes, drop/sample spies, `finally`-cleared approval.
- The composition is split at the `run()` signature: the flow tests use a render spy validated against `inspect.signature(run)`, and the render tests drive the real `run()` with a harness. Both halves meet at the same keyword set.
- I spot-checked the lock, coverage-expansion, base-edit, stale and audio-replacement oracles. Each would go red under its intended mutation (for example, dropping `uncovered` filtering changes `transport.calls[1]["ids"]`).
- **Missing scenarios:** F1 (slot→image mapping), F2 (blocked payload preserves card cache state), F3 (`execution_error` → `error`).

**Test economy: NEEDS REVISION** (category: missing scenario; plus F9 as a weak oracle).

### Risk summary

The main risk is F1: a semantically wrong prompt for clips whose same logical slot holds different images. That is the exact case the spec singles out. The other risks are UI state drift (F2, F3) and a broken install from the README (F4). There are no Off-path behaviour, privacy, credential or license regressions.

### certification_scope

At `1e37e3c`, this review certifies only these items.

**Source-verified premises:**

- `extender.py:6167` — `RETURN_TYPES` has length 6, equal to `_ENHANCEMENT_BLOCKED_COUNT`.
- `extender.py:3240-3274` — the profile reader is pure.
- `extender.py:2147`, `:2444-2445` — tag regexes are identical to `prompt_enhancement.py:735-737`.
- `ref2va_independent.py:535-558` — `cache_state` is read-only.
- `ref2va_independent.py:1342-1358` and the computed block — the Validated hard-skip comes before any provenance work, and Off with an unmarked checkpoint keeps the original reuse.
- `extender.py:3089` — clip `local_refs` are normalized before the enabled resolver.
- `extender.py:354-358` — reference images are PNG by content id.

**Route-checked routes:** prepare/stale → blocked; approval → `reuse` plus `compare_digest`; supplement → uncovered-only plus append; Off unmarked → legacy reuse; Off marked → provenance gate; key read only in `request_proposal`.

The F1 request contract was checked by direct probe.

### explicit_non_claims

- No live provider, ComfyUI host, browser or GPU run; the suites were not rerun. The gate receipts (`e99e447c…`, `39a1eb3c…`, `d0653182…`) are accepted as supplied.
- The Stage-7 lifecycle reconciliation, quarantine reporting run and quarantine-expiry validation inputs were not supplied, so nothing is claimed about them.
- Workers' mutation evidence was spot-checked by reading, not re-executed.
- No claim about the host's cached-UI resend behaviour or ExecutionBlocker semantics beyond the spec's premises P-spec-06 and P-spec-11.
- No claim about the duplicate-registration behaviour of a specific ComfyUI frontend build, beyond the general unique-extension-name rule cited in F4.
- No claim about prompt quality.
- No claim about `tests/test_project_autosave.py`, beyond its being test-only.

### Finding Continuity

| id | material_signature | severity | blocking label | failure scenario | status | verified fix-attempt count |
|---|---|---|---|---|---|---|
| F1 | Request lacks a clip/slot→attached-image association (AC2) | Blocking | blocking | Two clips with different local Picture 3 images get identical manifest lines and three unlabelled images, so the model can describe the wrong image for a clip | open | 0 |
| F2 | Blocked prepare/stale/error payload omits cached/validated/computed clip-id sets, and `onExecuted` empties them | Major | blocking | After a Review-first Prepare, cards lose cache state and the Validated toggle is refused with "cache does not exist yet" | open | 0 |
| F3 | Configuration/preflight `execution_error` or an interrupt never moves the enhancement status to `error` | Major | blocking | With the key unset or FL2VA in Review first, the region shows "Preparing prompts…" indefinitely | open | 0 |
| F4 | README install advice enables two packs with the same node class and frontend extension name | Major | blocking (`operative_surface: yes`) | Following the README, the original's JavaScript can run against the fork's Python, or the reverse | open | 0 |
| F5 | An unknown provenance identity writes no `enhanced` marker, so Off hard-reuses the enhanced output | Major | non-blocking | A non-numpy-convertible AUDIO waveform leaves the clip unmarked, and Off reuses it without a re-render note | open (plan-conformant) | 0 |
| F6 | Reference images are loaded on every enabled pass before any request decision | Minor | non-blocking | A missing reference file fails a zero-call approval pass with a media error | open | 0 |
| F7 | Stored record identity is trusted without recomputation | Minor | non-blocking | A corrupted record with a matching identity renders entries it never covered | open | 0 |
| F8 | UI and documentation precision (Approve in Automatic, prompt-edit `changed`, CHANGES/README/deviation-8 wording) | Minor | non-blocking (`operative_surface: no`) | — | open | 0 |
| F9 | The `validate_entries` Validated branch is unreachable in production; its test is a weak oracle | Minor | non-blocking | — | open | 0 |

Critical-path check: yes — F1 is on the shortest path to the product outcome (correct per-clip references are the feature's stated purpose), and F2–F4 are small local fixes. The cheapest way through is one R fix with an associated P record for the request manifest's slot→image labels plus a payload test, the two JS state fixes and one README sentence, all in a single revision, followed by a scoped re-review.
