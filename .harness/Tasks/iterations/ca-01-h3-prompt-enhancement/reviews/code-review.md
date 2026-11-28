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

## Round 2 — NEEDS-REVISION — 7cbcd9720712445c4c72a76ec3f6d4daac32ccab

Reviewer: DSH inline second reviewer `h3-code-reviewer` — the stable reviewer address for this phase, delegated by orchestrator session `lead`.
Independence: A fresh reviewer session, separate from the orchestrator and from every worker/amender session that wrote the repair, and separate from Round 1's advisor session (`advisor-277256d2`). I wrote none of the delivered code, tests, spec, plan or reviews and made none of the decisions under review; I inherit no verdict, only Round 1's finding record.
Model/route: DeepSeek Harness (DSH) inline subagent route; model `deepseek-v4.1-flash`; no substitution.

### Reviewer verdict

**Scope.** Feature diff `b1ddb52..7cbcd97` at HEAD `7cbcd9720712445c4c72a76ec3f6d4daac32ccab`, with the repair diff `1e37e3c..7cbcd97` (9 files, +942/−56: `extender.py`, `prompt_enhancement.py`, `web/extender.js`, `README.md`, `CHANGES.md`, three test files and the Round-1 review). Spec `CA-01-specs.md` re-hashed from the worktree: `sha256:90eb0aeef9fd688f4c26a63d38edc21251f6f5dc14bd0b89bafdde2c27b9e864`, match. Plan set re-read at its approved identity `d085cf4e…55c3`; it is byte-unchanged. Gate receipts are accepted as supplied (see `explicit_non_claims`).

**Verdict: NEEDS-REVISION** — two blocking findings. **F2 remains open**, now in a narrower and precisely identifiable form: the blocked payload delivers `computed_clip_ids: []`, so a prepare/stale/error pass still erases the computed-checkpoint badge and the per-clip ↻ discard control (verified with a scratch-copy probe). **R2-P1** is new: the delivered contract now diverges from the approved, unchanged plan text in three steps, and no Class P plan edit or deviations-log row exists in the iteration artifacts. F1, F3, F4, F6, F7 and F8(a)/(c)/(d)/(e) are verified fixed, and no behaviour Round 1 certified as holding regressed.

**What holds, verified in the delivered code at `7cbcd97`:**

- **F1 — closed.**
  - `extender.py:5374` passes `picture_assets` from the same ordered `(slot, identity)` pair list that produces `picture_slots`, so the two cannot drift; the identities already carry clip-local overrides (`extender.py:5231-5254`).
  - `prompt_enhancement.py:1049-1080` emits `picture_images=Picture 1=image_1, Picture 3=image_2` per clip from that alignment; `:1150-1170` assigns opaque ordinals; `:1217-1228` places `Attached image image_N:` text immediately before each image part.
  - The counterexample is genuinely unambiguous: differing local Picture 3 resolves to different labels, a shared slot to the same label; labels are `image_N` only, and the test asserts three asset identities, three filenames and a path fragment never appear in the body (`tests/test_prompt_enhancement.py:1696`).
- **F3 — closed.**
  - `web/extender.js:8654-8700` settles only `preparing`/`generating`, so a payload-driven `ready`/`done`/`stale`/`error` is authoritative and cannot be rewritten; it clears the stale submission intent and, for Review first with a proposal, returns to `ready` (approvable again), otherwise to `idle`.
  - The message is bounded and sanitized (`web/extender.js:8628-8650`: control characters collapsed, `sk-`/`pk-`/`rk-`/`Bearer` redacted, 320 cap), and settlement is scoped by `detail.node_id` when the node resolves (`:8681-8700`, `:8541-8555`).
  - The event shape matches this host: the installed frontend 1.59.6 `ExecutionError` schema carries `node_id`/`exception_message` (`comfyui_frontend_package/static/assets/api-JLcAOZTz.js`), and the file's existing listeners already use `({ detail })` (`web/extender.js:8765`, `:8787`, `:8814`).
- **F4 — closed.** `README.md:108-116` states one pack at a time, names both duplicate registrations, and gives a move-out/move-in switchover with the backup kept outside `custom_nodes`.
- **F6 — closed.** The scene factory (`extender.py:5386-5405`) is called only from `request_entries` (`:5704-5712`), so zero-call reuse, an approved render and a stale pass read no reference bytes; a genuinely rejected scene still fails before `resolve_provider_config` reads the key (`prompt_enhancement.py:1483-1484`).
- **F7 — closed for the stated outcome.** `prompt_enhancement.py:683-685` recomputes the identity and treats a mismatch exactly like a missing record. One hostile-input edge is newly reachable and is recorded as R2-N1 below.
- **F8(a)/(c)/(d)/(e) — closed.** `web/extender.js:7443-7455` and `:7497-7501` gate both the control and the action on Review first; `CHANGES.md:26-32` now describes the refactored Off loop honestly; `README.md:100-102` states the marker-plus-provenance reuse rule; `README.md:43` and the `uiMinHeightForState` comment state the real 33 px layout effect.
- **Round 1 premises re-checked, still holding:**
  - Queue boundary: blocked passes still return six `ExecutionBlocker(None)` outputs through `_blocked_result` and never call the renderer (`extender.py:5947`).
  - One call and coverage: `scene_factory` runs at most once per pass, only inside the full/supplement request branch; `reuse` still writes no record (`extender.py:5725-5749`).
  - Off: `extend()` enters `_extend_enhanced` only when `mode != MODE_OFF` (`extender.py:6999`), so Off never reads the cache manifest, the proposal record or the key; `ref2va_independent.py` is untouched by the repair.
  - Validation strictness (`prompt_enhancement.py:1380-1462`), the key-read ordering, and one-shot approval (`web/extender.js:7496-7541`) are unchanged.
  - Local scratch-copy confirmation: 253 Python fast-default tests pass and 44 JavaScript tests pass (non-brokered; not offered as gate evidence).

**Answers to the round's focus questions.**

1. F1 and F3 close their failure scenarios and break nothing Round 1 verified; F2 does not close fully (below). No regression was found in the queue-boundary protocol, one-call/coverage semantics, Off preservation, validation strictness, privacy or one-shot approval.
2. Yes — the F2 repair introduced one frontend/backend mismatch: the payload now sends a *present but empty* `computed_clip_ids` that the random-access frontend treats as authoritative, which defeats the repair's own presence-gating. No other field-name, presence or status-transition mismatch was found; the interrupt → `ready`/`idle` transitions are coherent and server revalidation prevents a stale approval from rendering.
3. Every repaired behaviour except F1's production wiring and F2's delivered payload is guarded by a test that fails for the intended reason (mutations below). F2's new tests do not test the payload the server actually sends.
4. Two documentation/wording statements remain inaccurate (R2-D1, R2-D2); the F4/F8 corrections themselves are accurate against the code.

**F5 and F9 deferral — neither should block.** F5 conforms to the approved plan (step-04 item 1 and scenario 16: a `None` provenance writes nothing), needs an approved-plan change to fix, and its trigger is a rare non-convertible AUDIO waveform with no wrong output beyond a missing re-render note; it belongs on the deferred register and returns through `execution-changes.md` if ever adopted. F9 is test economy only (one unreachable branch whose test is a weak oracle) with no behavioural effect.

### Findings

**F2 — blocking (continues Round 1 F2) — a blocked pass still wipes the computed-checkpoint state.**

- **Location:** `extender.py:5441-5476` builds the cache fields and sends `"computed_clip_ids": []` at `:5475`; every blocked payload applies them at `:5499`. The frontend applies any present array (`web/extender.js:8968-8970`). Ref2VA Motion OFF — the only supported enhancement path — is random-access (`web/extender.js:147-154`), and that path reads `computedClipIds` for the card badge (`:2292-2300`) and for the ↻ discard control (`:6789-6808`).
- **Failure scenario (probe-verified):** Full Batch with two computed, unvalidated checkpoints, then Queue in Review first. The prepare payload carries `computed_clip_ids: []`, so `runtime.computedClipIds` becomes empty (scratch probe: `actual: [], expected: ['clip_1','clip_2']`); both cards lose `● COMPUTED`, the badge assertion fails after applying the delivered fields, and the checkpoint ↻ discard buttons disappear until the next render. The cached and Validated sets now survive, so the "Validated toggle refused" symptom is fixed — the computed half of the same payload is not.
- **The repair's premise is also wrong in code:** the docstring at `extender.py:5449-5451` says the renderer leaves `computed_clip_ids` empty and that "the frontend consumes `computed_indices` for this path". The opposite is true — `ref2va_independent.py:1896-1906` sends `computed_clip_ids: sorted(computed_now)` with `computed_indices: []`, and `computed_ids` is defined at `ref2va_independent.py:251-259`.
- **Test evidence of the same mismatch:** `tests/test_prompt_enhancement_flow.py:854-895` now pins `computed_clip_ids == []` (the defect), while the JS test at `tests/prompt-enhancement.test.mjs:608` applies `readyPayload()` (`:345`), which carries **no** cache fields at all — not the delivered payload. The two new tests encode contradictory expectations of the same payload; the JS one passes only because it models a payload the server never sends.
- **Required outcome:** the blocked payload carries the cache-derived computed set (`computed` and not `validated`, same semantics and ordering as `ref2va_independent.py:1905`) and either sends `computed_indices: []` like the renderer or fills both consistently; **or** all four cache fields are omitted so the frontend preserves its own sets. Correct the docstring. Add a JS test that applies the exact fields the blocked payload sends and asserts `● COMPUTED` and the ↻ control survive, and update the flow test's `computed_clip_ids` expectation to the delivered value.

**R2-P1 — blocking (plan conformance; artifact remedy) — the delivered contract diverges from the approved, unchanged plan text.**

- **Locations:**
  - `plans/CA-01-h3-prompt-enhancement/CA-step-01-prompt-enhancement-contract.md:42-46` declares `RequestClip`'s "exact field set" (six fields); `prompt_enhancement.py:131-147` adds `picture_assets`.
  - `CA-step-03-provider-adapter-and-validation.md:54-67` declares the user content as `[{type:text, instructions+manifest}, ...image parts...]`; `prompt_enhancement.py:1210-1228` interleaves a `{"type": "text"}` label part before every image part, and the manifest gains `picture_images=` labels.
  - `CA-step-05-extender-enabled-orchestration.md:72-76` declares `_enhancement_base_state(*, clips, cached_count=0, validated_count=0, status="")`; `extender.py:5479` adds `manifest`. `:85-86` declares `_resolve_enhancement_execution(..., scene, ...)`; `extender.py:5625` takes `scene_factory`. `:251-252` declares eager `images = …; scene = …`; `extender.py:5892-5898` builds the scene lazily.
- **Material signature:** these are exactly the changes F1 and F6 required, so the code is not defective — the plan text is now stale. No Class P plan edit and no deviations-log row exists: the iteration folder holds only specs, plans and reviews, and `.harness/untracked/` has no deviations log. The delivered `tests/test_prompt_enhancement.py:213` also had to add `picture_assets` to its "frozen contract" field list, which is the plan contract being changed by implementation.
- **Failure scenario:** a reader or later worker implementing or verifying step 01/03/05 against the approved plan text builds the six-field `RequestClip`, the non-interleaved content shape and the eager scene — the slot→image association F1 exists to guarantee is then absent, and this review cannot certify plan conformance at the reviewed commit while the plan-bound approval describes a different contract.
- **Required outcome:** the orchestrator applies a Class P plan edit plus the deviations-log rows recording the delivered step-01 data model, the step-03 content-part shape/manifest fields and the step-05 signatures/lazy scene, per `execution-changes.md` "Class P". No code change and no plan re-review are required. If the plan text is instead held authoritative, the code must revert — which reopens F1.

**R2-N1 — non-blocking (hostile-input hardening) — `read_proposal` can now raise on a non-ASCII stored identity.**

- **Location:** `prompt_enhancement.py:683-685` (new `hmac.compare_digest(expected_identity, identity)`); the same unguarded comparison exists at `:457` (`approval_matches`, pre-existing).
- **Failure scenario (probe-verified):** a record file that is hand-edited or encoding-corrupted to hold a non-ASCII `identity` makes `read_proposal` raise `TypeError: comparing strings with non-ASCII characters is not supported` instead of returning `None`. That contradicts its own contract (`prompt_enhancement.py:620-626`: "every hostile input reads back as None … This never raises into the node") and surfaces as an `execution_error` on every enabled Queue until the record is deleted.
- **Required outcome:** validate the identity (and the approval text) as a 64-hex digest before comparing — `_is_digest` already exists at `:227` — or catch the comparison failure and treat it as a miss; add the hostile-input row.
- **Why non-blocking:** record-trust hardening only; the trigger needs a corrupted or hand-edited local artifact, recovery is deleting one file, and no wrong prompt or render results. It is the same class Round 1 classified as non-blocking F7.

**R2-T1 — non-blocking (test economy, missing scenario) — no test covers the production slot→image wiring.**

- **Location:** the only F1 assertion is unit-level (`tests/test_prompt_enhancement.py:1696`, with a hand-built scene); no flow/render test asserts the mapping through `_extend_enhanced`, although every flow test records the outbound body.
- **Evidence:** deleting `picture_assets=…` from `extender.py:5374` in a scratch copy leaves **all 240** prompt-enhancement tests green, while the request would silently fall back to `Picture N=unattached` for every slot — a full regression of AC2 that the suite cannot see.
- **Required outcome:** one flow test that drives `_extend_enhanced` with two clips holding different local images at Picture 3 and asserts the recorded transport body's per-clip `picture_images` mapping — the AC2 counterexample at the composition level.

**R2-D1 — non-blocking (documentation; `operative_surface: no`) — the README contradicts the code about key reads and omits the new labels.**

- `README.md:73` says the key is read only when a request is sent, "so Prepare, reuse, approval and Off never touch it". A Review-first **Prepare that needs a new proposal sends the request and reads the key** (`prompt_enhancement.py:1483-1484`), which `README.md:69` itself implies. `README.md:66`'s "what is sent" list also omits the per-slot image labels and the per-image text parts added by F1.
- **Required outcome:** reword to "a Prepare that reuses a cached proposal, an approval match, a stale pass and Off never touch it; a Prepare that needs a new proposal reads it for that one request", and add the slot→image labels to the sent list.

**R2-D2 — non-blocking (UI wording; `operative_surface: no`) — the Automatic interrupt notice is inaccurate.**

- `web/extender.js:8619-8624` and `:8664-8675`: an interrupt while the status is `generating` in Automatic always reports "Interrupted before the prompts were ready", although in Automatic the prompts were already applied and the render was interrupted. The F3 interrupt test does not assert this message for the Automatic case.
- **Required outcome:** use the "before the render finished" (or a Queue-to-retry) wording when a proposal was applied, and keep the preparing wording for a genuinely pre-proposal interrupt.

### Test adequacy

- **Discriminating mutations (scratch copy only, each restored byte-identically; the worktree stayed clean at `7cbcd97`):**
  - F1: empty `_label_map` → `test_two_clips_with_different_local_picture_images_map_unambiguously` red at `mapping_a[3] != mapping_b[3]` (`'unattached' != 'unattached'`).
  - F7: disable the identity comparison → `test_read_proposal_recomputes_the_identity_instead_of_trusting_it` red (a Proposal returned where `None` is required).
  - F3: remove the `execution_error` settle call → `test("an execution error settles an in-flight enhancement region …")` red with `actual: 'preparing'`.
  - F6: build the scene images eagerly → `test_a_pass_that_sends_no_request_reads_no_reference_bytes` red.
- **Gaps:** R2-T1 (production F1 wiring), and F2's delivered payload has no test at all — the flow test pins `computed_clip_ids == []` and the JS test models a payload without any cache fields.
- The F3 node-scoping branch is exercised only for one node with a matching `node_id`; the no-`node_id`/every-in-flight-extender fallback is untested. The one-shot approval matrix, the VALIDATED guard and the renderer-payload-keeps-its-own-sets case are otherwise sound.
- **Test economy: NEEDS REVISION** — categories: missing scenario (R2-T1; F2's delivered payload), and a false-premise oracle at `tests/prompt-enhancement.test.mjs:608`, whose comment states "A Review-first Prepare payload carries no cache-derived fields at all" while the delivered server sends them.

### Risk summary

The remaining risk is F2: every Review-first prepare or stale pass erases the visible computed-checkpoint state and the per-clip discard control while the checkpoints still exist, so the user's next action is taken on a wrong picture of the cache. R2-P1 is process risk with no runtime effect once the Class P edit lands, but it currently prevents certifying plan conformance. R2-N1 is a rare hostile-artifact crash with a one-line guard. No privacy, credential, Off-path, validation or approval-one-shot regression was found.

### certification_scope

At `7cbcd97`, this review certifies only these items. Source/reachability-verified at the reviewed head:

- `extender.py:5374` — `picture_assets` and `picture_slots` derive from the same pair list; `:5231-5254` — clip-local overrides are applied before the pairs are built.
- `extender.py:5441-5476`, `:5499` — the blocked payload's four cache fields and their exact delivered values (the basis of F2).
- `extender.py:5704-5712`, `:5725-5749`, `:5892-5898` — at most one `scene_factory()` call per pass, only in the request branches.
- `extender.py:6999`, `:7018` — Off never enters the enabled branch; the manifest comes from read-only `cache_state`.
- `extender.py:5386-5405` — lazy reference-image loading.
- `prompt_enhancement.py:683-685` — identity recompute on read; `:1049-1080`, `:1150-1170`, `:1217-1228` — manifest labels and per-image label parts; `:1483-1484` — the body is built and bounded before the key is read.
- `ref2va_independent.py:243-259` — `cached_ids`/`computed_ids`; `:535-558` — `cache_state` is read-only; `:1896-1906` — the renderer payload's field semantics (the reference for F2).
- `web/extender.js:147-154`, `:2292-2300`, `:6789-6808` — random-access consumption of `computedClipIds`.
- `web/extender.js:8941-8970` — presence-gated cache application; `:8654-8700`, `:8745-8757` — the F3 settle and its listeners; `:7443-7455`, `:7497-7501` — Review-first-only approval.
- Installed host v1.59.6 `comfyui_frontend_package/static/assets/api-JLcAOZTz.js` — the `ExecutionError` detail carries `node_id` and `exception_message`.

Route-checked: prepare/stale/error → blocked; renderer payload keeps its own sets; zero-call passes read no image bytes; F7 mismatch → unusable record; F3 settles only in-flight regions.

### explicit_non_claims

- No provider, ComfyUI host, browser or GPU run. Brokered gate evidence was not rerun: the three receipts (`9294daa8e28a438c837b3328524455e5`, `2d12bca0cda243f9977677293f10251f`, `c133a9f89ab3425dba24d689604f6458`) are accepted as supplied, including the governed empty VerySlow lane, and I make no claim about their selection digests beyond the counts stated with them.
- My only executions were read-only static analysis, local scratch-copy probes and suites (253 Python fast-default tests and 44 JavaScript tests pass locally) and four production mutations inside a temporary scratch copy. I did not run the broker, did not modify the worktree, and `git status` was empty at `7cbcd97` throughout verification; this review artifact is the only change I made.
- Stage-7 lifecycle reconciliation, quarantine reporting and quarantine-expiry validation inputs were not supplied, so nothing is claimed about them.
- No claim about real ComfyUI websocket behaviour beyond the installed frontend schema and the file's existing listener convention; no claim about duplicate-extension registration in a specific build beyond the identity facts stated in F4.
- The worker deviation ledger (deviations 1-9) was not supplied, so deviation-8's wording correction (F8(e)) is unverifiable; I checked only the delivered README and source comment.
- No claim on plan-edit authority (the reviewer does not edit plans) and no adjudication of the Class P route; R2-P1 records the divergence and its remedy for the orchestrator.
- No claim about the deferred F5 and F9 beyond "acceptable to defer", and no claim about prompt quality, GPU output or performance.

### Finding Continuity

| id | material_signature | severity | blocking label | failure scenario | status | verified fix-attempt count |
|---|---|---|---|---|---|---|
| F1 | Request lacked a clip/slot→attached-image association (AC2) | Blocking | blocking | Two clips with different local Picture 3 images previously got identical manifest lines and unlabelled images | closed (fixed; unit test discriminates) | 0 |
| F2 | Blocked prepare/stale/error payload clears the frontend's per-clip computed set because it sends `computed_clip_ids: []` | Major | blocking | After a Review-first Prepare in Full Batch, computed checkpoints lose `● COMPUTED` and their ↻ discard control even though the checkpoints exist (probe-verified) | open (partially fixed: cached/validated survive) | 1 |
| F3 | Configuration/preflight `execution_error` or an interrupt never moved the enhancement status out of in-flight | Major | blocking | With the key unset or FL2VA in Review first, the region stayed on "Preparing prompts…" | closed (fixed; mutation discriminates) | 0 |
| F4 | README install advice enabled two packs with the same node class and frontend extension name | Major | blocking (`operative_surface: yes`) | Following the README, one pack's JavaScript could run against the other pack's Python | closed (fixed) | 0 |
| F5 | An unknown provenance identity writes no `enhanced` marker, so Off hard-reuses the enhanced output | Major | non-blocking | A non-numpy-convertible AUDIO waveform leaves the clip unmarked and Off reuses it without a re-render note | open (accepted; deferred by orchestrator; plan-conformant) | 0 |
| F6 | Reference images were loaded on every enabled pass before any request decision | Minor | non-blocking | A missing reference file failed a zero-call approval pass with a media error | closed (fixed; mutation discriminates) | 0 |
| F7 | Stored record identity was trusted without recomputation | Minor | non-blocking | A corrupted record with a matching identity rendered entries it never covered | closed (fixed for the stated outcome; hostile-input edge moved to R2-N1) | 0 |
| F8 | UI and documentation precision (Approve in Automatic, prompt-edit `changed`, CHANGES/README/deviation-8 wording) | Minor | non-blocking (`operative_surface: no`) | — | closed for (a),(c),(d),(e); (b) accepted unchanged | 0 |
| F9 | The `validate_entries` Validated branch is unreachable in production; its test is a weak oracle | Minor | non-blocking | — | open (accepted; deferred) | 0 |
| R2-P1 | Delivered `RequestClip`/request-content/`_enhancement_base_state`/`_resolve_enhancement_execution`/lazy-scene contracts diverge from the approved, byte-unchanged plan text with no Class P edit applied | Major | blocking (artifact remedy) | A worker or reader applying step 01/03/05 as written builds the six-field `RequestClip` and the eager scene, re-opening the AC2 association gap; conformance cannot be certified against the plan-bound approval | open | 0 |
| R2-N1 | `read_proposal` raises `TypeError` on a non-ASCII stored identity (new `hmac.compare_digest` guard); `approval_matches` carries the same pre-existing risk | Minor | non-blocking | A hand-edited or encoding-corrupted `proposal.json` with a non-ASCII identity makes every enabled Queue fail with `TypeError` instead of reading back as "no record" | open | 0 |
| R2-T1 | No test covers the production slot→image wiring through `_extend_enhanced` | Minor | non-blocking | Dropping `picture_assets` from `extender.py:5374` leaves all 240 prompt-enhancement tests green while the wire degrades to `Picture N=unattached` | open | 0 |
| R2-D1 | README says Prepare never reads the key and omits the new per-slot image labels from the sent list | Minor | non-blocking (`operative_surface: no`) | A reader of the consent/configuration section is told the opposite of what a preparing Queue does when it needs a new proposal | open | 0 |
| R2-D2 | Automatic interrupt during generation reports "Interrupted before the prompts were ready" | Minor | non-blocking (`operative_surface: no`) | In Automatic the prompts were applied and the render interrupted, so the notice misstates where the pass stopped | open | 0 |

Critical-path check: yes — the shortest route to a truthful Review-first phase is one local payload correction (send the cache-derived computed set, or omit the four cache fields so the frontend preserves them), one flow test, one plan-text Class P edit and two small wording fixes; deferring F2 would ship a prepare pass that hides computed checkpoints and their discard control. A third round on this phase artifact is about to be reached, so `review-loop.md` requires the Trajectory-Check to run and its verdict to reach the user before Round 3 is dispatched.

## Round 3 — APPROVED-WITH-MINOR — a34f84ea00434355b35d987eb22f78021572c209

Reviewer: DSH inline second reviewer `h3-code-reviewer` — the same stable reviewer address as Round 2, resumed by orchestrator session `lead`.
Independence: The same fresh reviewer session as Round 2, unchanged: separate from the orchestrator and from every worker/amender, separate from Round 1's advisor (`advisor-277256d2`), and separate from the sessions that wrote these repairs. I wrote none of the delivered code, tests, spec, plan or review text and made none of the decisions under review; I inherit no verdict, only the finding record.
Model/route: DeepSeek Harness (DSH) inline subagent route; model `deepseek-v4.1-flash`; no substitution.

### Reviewer verdict

**Scope.** Feature diff `b1ddb52..a34f84e` at HEAD `a34f84ea00434355b35d987eb22f78021572c209`; repair diff `7cbcd97..a34f84e` (12 files, +446/−62: `extender.py`, `prompt_enhancement.py`, `web/extender.js`, `README.md`, three test files, the three plan steps, the new `reports/deviations-log.md`, and the committed Round-2 review). Spec `CA-01-specs.md` re-hashed from the worktree: `sha256:90eb0aeef9fd688f4c26a63d38edc21251f6f5dc14bd0b89bafdde2c27b9e864`, match. Plan conformance is judged against the plan set **as now written** at this commit, as instructed for the Class-P edit; the historical plan-set approval remains the record of the approved bytes and is not treated as evidence about the edited ones. Gate receipts accepted as supplied (see `explicit_non_claims`).

**Verdict: APPROVED-WITH-MINOR**, bound to `a34f84e`. Every prior blocking finding is closed and verified in the delivered code, not from the claim: F2 (the round's crux) now mirrors the renderer's cache fields and is proven end-to-end against the real frontend, and R2-P1's Class-P plan edit is a faithful record of the delivered contracts. Three non-blocking findings remain (R3-N1 precision/test-oracle, R3-N2 deviations-log completeness, R3-N3 one narrow interrupt-wording edge). None of them changes user-visible behaviour, so they go to the deferred cleanup register and are not fixed standalone.

**Acceptance rationale (APPROVED-WITH-MINOR transition):** the implementation meets every blocking obligation at this commit — AC2's per-slot reference mapping is now guarded at the composition level, the blocked payload reports the same cache picture the renderer would, hostile records cannot raise into the node, and the plan text describes what was delivered. The remaining findings are bookkeeping and two precision nits.

**F2 closure — verified, not accepted on the claim.**

- **Derivation now mirrors the renderer.** `extender.py:5441-5479`: `cached_clip_ids` = every segment's clip id (`:5469`), `validated_clip_ids` = validated segments (`:5470-5471`), `computed_clip_ids` = sorted ids of computed-and-not-validated segments (`:5472-5473`, `:5478`), `computed_indices` = `[]` (`:5477`). This matches the renderer payload (`ref2va_independent.py:1896-1906`) and its `cached_ids`/`computed_ids` derivations (`ref2va_independent.py:243-259`). The inverted docstring is gone; `:5444-5455` now states the real split and why an empty `computed_clip_ids` would erase the badge.
- **Mutation proof.** Reverting `computed_clip_ids` to `[]` in a scratch copy turns both `tests/test_prompt_enhancement_flow.py:889` and the new mirror test `:934` red for the intended reason (`assert [] == ['clip1','clip3']`).
- **End-to-end closure (the gap Round 2 identified).** In a scratch copy I generated the *actual* blocked `h3_extender_state[0]` from the real `_extend_enhanced` seam for two computed clips (`cached_clip_ids: ["clip_1","clip_2"]`, `computed_clip_ids: ["clip_1","clip_2"]`, `computed_indices: []`, counts 2/0) and applied exactly those server values to the real frontend on a node that has never rendered: the cached and computed sets populate, `● COMPUTED` renders, the per-clip ↻ discard control is present, the Validated toggle is accepted, and no "cache does not exist yet" appears. Round 2 proved the old payload cleared the badge; this proves the repaired payload preserves it.
- **Test realism fixed.** The JS fixture now models cache state (`tests/prompt-enhancement.test.mjs:350-357`), `readyPayload()` carries the six cache fields the server sends (`:362`), and the rewritten test (`:633`) asserts badge, ↻ control and accepted Validated toggle after a renderer pass and from a fresh node. Disabling the frontend's `computed_clip_ids` application turns that test red — it now discriminates the delivered contract rather than a payload the server never sends.

**R2-N1 closure.** `approval_matches` gates both sides on `_is_digest` (`prompt_enhancement.py:448-461`) and `_proposal_from_payload` rejects a non-digest identity before any comparison (`:667-669`); `_is_digest` is exactly 64 lowercase hex characters (`:227-232`), which every legitimately written identity satisfies. Hostile rows were added (non-ASCII identity in the hostile-input parametrization, non-ASCII approval in the approval test). Removing the read guard makes the hostile case fail with the original `TypeError`, so the new test fails for the intended reason and the reader's "never raises into the node" contract holds again.

**R2-T1 closure.** `tests/test_prompt_enhancement_flow.py:966` drives the real `_extend_enhanced` with the two-clip counterexample (shared Picture 1, different local Picture 3), asserts the recorded transport body's per-clip `picture_images` mapping and the image labels, and asserts no asset identity, filename or path is on the wire. Deleting `picture_assets` from `extender.py:5374` turns it red at `mapping["clip1"][3] != mapping["clip2"][3]` (`'unattached' != 'unattached'`) — the production wiring is now guarded at the composition level.

**R2-P1 closure — the Class-P plan edit is a faithful record, not a mechanism or obligation change.**

- Step 01:46 records `RequestClip.picture_assets` index-aligned with `picture_slots`; step 03:58-70 records the picture-slot → attached-image mapping in the manifest and the opaque ordinal label parts, with their bytes counted toward `MAX_REQUEST_BYTES`; step 05:71-77 records `_enhancement_cache_fields` and the `manifest=` argument, `:92`/`:113` record `scene_factory` (including the supplement call form), and `:257-260` record the lazy zero-argument builder. Each statement matches the delivered code (`extender.py:5353-5480`, `5386-5405`, `5628`, `5707-5715`; `prompt_enhancement.py:1220-1231`).
- The edit adds no mechanism beyond what the spec's AC2 and Integration Points already required and what `7cbcd97` implemented; it changes no approved obligation and relaxes no verification (test scope, lifecycle declarations and gates are untouched in the diff). The deviations log records the plan edit as `P-1` alongside the related repair rows (`R-1` for `picture_assets`, `R-3` for the cache-field correction).
- Precision nit (not a finding): step-05:77 lists `manifest=None` last while the delivered signature places it second; the parameters are keyword-only, so this is semantically identical.

**R2-D1/D2 closure.** `README.md:64-79` now lists the per-picture-slot label mapping and each image's preceding label, states that images travel only under opaque ordinals with no filename/path/asset identity, and states exactly when the key is read — including that a Review-first Queue which must prepare a new proposal does send that request and read the key. `README.md:96-98` matches the delivered notice vocabulary. The Automatic interrupt now reports "Interrupted before the render finished … Queue to try again" (`web/extender.js:8627`, `:8663`, `:8677`), asserted for Automatic and for a genuinely pre-proposal interrupt; reverting the branch turns the test red.

**Regression checks (none found).** Only the blocked payload's computed set and the interrupt wording changed; `onExecuted`, the approval one-shot path, the queue boundary, one-call/coverage semantics, Off preservation, validation strictness and privacy ordering are untouched and still green. Local scratch-copy confirmation: 256 Python fast-default tests pass and 44 JavaScript tests pass, matching the supplied receipts (non-brokered; not offered as gate evidence).

**F5/F9.** Both remain acceptable to defer: F5 is plan-conformant and needs plan authority; F9 is test economy with no behavioural effect. No new evidence changes either judgement.

### Findings (all non-blocking)

**R3-N1 — non-blocking (precision / test-oracle) — the cached and validated id lists do not match the renderer's sorted lists in order.**

- **Location:** `extender.py:5475-5476` emits `cached_clip_ids`/`validated_clip_ids` in manifest order, while `ref2va_independent.py:1903-1904` emits them sorted. Probe with manifest order `["zclip","aclip","mclip"]`: blocked `cached_clip_ids` = `["zclip","aclip","mclip"]`, renderer = `["aclip","mclip","zclip"]`; `computed_clip_ids` matches exactly.
- **Scenario:** no consumer depends on these two lists' order on this path (the frontend builds `Set`s, and the order-sensitive `causal_lineage` branch is skipped because a blocked payload sets `motion_context` false), so there is no user-visible effect. But `extender.py:5447` says the semantics mirror the renderer "exactly", and the equality assertion at `tests/test_prompt_enhancement_flow.py:957` passes only because its fixture manifest happens to be sorted — an unsorted manifest could diverge in order while the test stays green.
- **Required outcome (deferred-cleanup acceptable):** sort both lists in `_enhancement_cache_fields` to match the renderer literally, or compare as sets in the mirror test and say "same membership" in the docstring. This does not reopen F2's material outcome.

**R3-N2 — non-blocking (bookkeeping) — the deviations log omits the R2-N1 and R2-T1 repairs.**

- **Location:** `reports/deviations-log.md` carries R-1…R-7, P-1, N-1…N-4, but no row for the digest-shape hardening (R2-N1) or the composition-level F1 test (R2-T1), although the log's own header requires one row per class-R/P/S/N item and it does record non-blocking repairs (R-4/R-5/R-6).
- **Scenario:** the completion report will under-report two repairs, and the append-only record of why the digest guard exists is missing.
- **Required outcome:** append the two rows before the completion report.

**R3-N3 — non-blocking (UI wording) — a Review-first *preparing* interrupt with an older proposal claims the render was interrupted.**

- **Location:** `web/extender.js:8671-8678`: `keepProposal` takes precedence over `rendering`, so a `preparing` interrupt that still holds an older proposal in runtime returns to `ready` with "Interrupted before the render finished. The prepared prompts are still available.".
- **Scenario (probe-verified):** ready proposal → edit the brief (status `changed`) → Queue (status `preparing`) → interrupt: the notice reads "Interrupted before the render finished…" although no render had started and the restored prompts are the older ones. The server revalidates an approval as stale, so no wrong render results. R2-D2's stated Automatic case is closed; this is the remaining narrow edge.
- **Required outcome (deferred-cleanup acceptable):** require `rendering` for that wording, or use a neutral "Interrupted before the new prompts were ready; the previously prepared prompts are still available", and assert it.

### Test adequacy

- **Discriminating mutations (scratch copy only, restored; the worktree stayed clean at `a34f84e`):** F2 revert → two flow tests red; `picture_assets` removal → the new flow test red at the slot-3 label; digest-guard removal → the hostile non-ASCII case red with `TypeError`; frontend `computed_clip_ids` application disabled → the JS F2 test red; interrupt-message revert → the interrupt test red.
- **Cross-language closure:** the real blocked state from `_extend_enhanced` applied to the real frontend reproduces the badge, the ↻ control and an accepted Validated toggle — the exact gap Round 2 found in the fixture.
- **Test economy: PASS.** The new tests assert behaviour and the delivered contract, the mirror test uses `ref2va_independent`'s own derivations as the oracle, and the duplicated label-parsing helper across the unit and flow modules is seam-local and acceptable. R3-N1 is an oracle-precision nit, not a missing scenario.

### Risk summary

Low. The two Round-2 risks — wrong-image prompts and erased computed-checkpoint state — are closed and now guarded at both sides plus a composition-level test. Remaining items are bookkeeping (R3-N2) and two wording/precision nits (R3-N1, R3-N3) with no user-visible behaviour change. No privacy, credential, Off-path, validation or approval-one-shot regression was found.

### certification_scope

At `a34f84e`, this review certifies only these items. Source/reachability-verified at the reviewed head:

- `extender.py:5441-5479` — the blocked payload's cache-field derivation (the F2 repair), including the computed-and-not-validated exclusion and `computed_indices: []`.
- `extender.py:5353-5480`, `5386-5405`, `5628`, `5707-5715`, `5912` — the F1 picture-identity wiring, the blocked payload's cache fields, the lazy scene factory, the `scene_factory` parameter and its one-call request path.
- `prompt_enhancement.py:227-232`, `448-461`, `667-669` — the digest-shape guards and their placement (`_is_digest`, `approval_matches`, `_proposal_from_payload`).
- `ref2va_independent.py:243-259`, `1896-1906` — the renderer's `cached_ids`/`computed_ids` and the payload field semantics the blocked payload mirrors.
- `web/extender.js:147-154`, `2292-2300`, `6789-6808`, `8941-8970` — the random-access consumers of the cache sets; `:8627`, `:8663`, `:8677` — the interrupt-notice branch.
- `tests/test_prompt_enhancement_flow.py:889`, `:934`, `:966`; `tests/test_prompt_enhancement.py:622-626`, `:1039`, `:1064-1068`; `tests/prompt-enhancement.test.mjs:350-357`, `:633` — the repaired and new oracles.
- Plan set at this commit: `CA-step-01:46`; `CA-step-03:58-70`; `CA-step-05:71-77`, `:92`, `:113`, `:257-260`; `reports/deviations-log.md` — judged as a record of the delivered contracts (the Class-P route needs no plan re-review and re-binds no approval).
- `README.md:64-79`, `:96-98` — the corrected consent/configuration and interrupt statements.

Route-checked: prepare → blocked payload with the renderer's cache fields; stale → the same fields; renderer payload keeps its own sets; zero-call passes read no image bytes; digest-shaped identity/approval comparisons only; Off returns before the enabled branch.

### explicit_non_claims

- No provider, ComfyUI host, browser or GPU run. Brokered gate evidence was not rerun: the three receipts (`5c915a02978042dbb46b03db1d62cda9`, `51c9a3e9b43c48a6bb111b5e0cbb5c6b`, `73cb842ffdf94153b06755d096508750`) are accepted as supplied, including the governed empty VerySlow lane; I locally confirmed 256 Python and 44 JavaScript tests in a scratch copy but offer that only as consistency, not as gate evidence.
- My executions were read-only static analysis, local scratch-copy probes/suites and five production mutations confined to that scratch copy (removed afterwards). The worktree was clean at `a34f84e` throughout, and this review artifact is the only change I made.
- Stage-7 lifecycle reconciliation, quarantine reporting and quarantine-expiry validation inputs were not supplied, so nothing is claimed about them.
- The Round-3 Trajectory Check required by `review-loop.md` before dispatching this round is an orchestrator record outside the supplied review evidence; I neither verified nor judged it.
- No claim about real ComfyUI websocket behaviour beyond the installed frontend 1.59.6 schema; no claim about duplicate-extension registration in a specific build; the worker deviation ledger (deviations 1-9) was not supplied.
- No claim on plan-edit authority or approval re-binding: I judge only whether the edited plan text faithfully records the delivered contracts.
- The deferred F5/F9 remain accepted; no claim about prompt quality, GPU output or performance.

### Finding Continuity

| id | material_signature | severity | blocking label | failure scenario | status | verified fix-attempt count |
|---|---|---|---|---|---|---|
| F1 | Request lacked a clip/slot→attached-image association (AC2) | Blocking | blocking | Two clips with different local Picture 3 images previously got identical manifest lines and unlabelled images | closed (fixed at `7cbcd97`; now guarded at the composition level) | 0 |
| F2 | Blocked prepare/stale/error payload cleared the frontend's per-clip computed set | Major | blocking | After a Review-first Prepare in Full Batch, computed checkpoints lost `● COMPUTED` and their ↻ discard control (probe-verified in Round 2) | closed (fixed at `a34f84e`; mutation and cross-language probe) | 1 |
| F3 | Configuration/preflight `execution_error` or an interrupt never moved the enhancement status out of in-flight | Major | blocking | With the key unset or FL2VA in Review first, the region stayed on "Preparing prompts…" | closed (fixed at `7cbcd97`; mutation discriminates) | 0 |
| F4 | README install advice enabled two packs with the same node class and frontend extension name | Major | blocking (`operative_surface: yes`) | Following the README, one pack's JavaScript could run against the other pack's Python | closed (fixed at `7cbcd97`) | 0 |
| F5 | An unknown provenance identity writes no `enhanced` marker, so Off hard-reuses the enhanced output | Major | non-blocking | A non-numpy-convertible AUDIO waveform leaves the clip unmarked and Off reuses it without a re-render note | open (accepted; deferred; plan-conformant) | 0 |
| F6 | Reference images were loaded on every enabled pass before any request decision | Minor | non-blocking | A missing reference file failed a zero-call approval pass with a media error | closed (fixed at `7cbcd97`; mutation discriminates) | 0 |
| F7 | Stored record identity was trusted without recomputation | Minor | non-blocking | A corrupted record with a matching identity rendered entries it never covered | closed (fixed at `7cbcd97`; hostile edge closed with R2-N1) | 0 |
| F8 | UI and documentation precision (Approve in Automatic, prompt-edit `changed`, CHANGES/README/deviation-8 wording) | Minor | non-blocking (`operative_surface: no`) | — | closed for (a),(c),(d),(e); (b) accepted unchanged | 0 |
| F9 | The `validate_entries` Validated branch is unreachable in production; its test is a weak oracle | Minor | non-blocking | — | open (accepted; deferred) | 0 |
| R2-P1 | Delivered contracts diverged from the approved plan text with no Class P edit applied | Major | blocking (artifact remedy) | A worker applying step 01/03/05 as written would rebuild the pre-F1 contract; conformance could not be certified | closed (Class-P edit to steps 01/03/05 plus `reports/deviations-log.md` committed and verified faithful at `a34f84e`) | 0 |
| R2-N1 | `read_proposal` raised `TypeError` on a non-ASCII stored identity; `approval_matches` shared the risk | Minor | non-blocking | A hand-edited or encoding-corrupted record made every enabled Queue fail with `TypeError` instead of reading as "no record" | closed (digest-shape guards; hostile cases; mutation discriminates) | 0 |
| R2-T1 | No test covered the production slot→image wiring through `_extend_enhanced` | Minor | non-blocking | Dropping `picture_assets` left all prompt-enhancement tests green while the wire degraded to `Picture N=unattached` | closed (`tests/test_prompt_enhancement_flow.py:966`; mutation discriminates) | 0 |
| R2-D1 | README said Prepare never reads the key and omitted the new per-slot image labels | Minor | non-blocking (`operative_surface: no`) | A reader was told the opposite of what a preparing Queue does when it needs a new proposal | closed (README:64-79 verified against the code) | 0 |
| R2-D2 | Automatic interrupt during generation reported "Interrupted before the prompts were ready" | Minor | non-blocking (`operative_surface: no`) | The notice misstated where the Automatic pass stopped | closed for the stated Automatic case (`web/extender.js:8663-8677`, asserted); narrow Review-first edge carried as R3-N3 | 0 |
| R3-N1 | Blocked `cached_clip_ids`/`validated_clip_ids` are manifest-ordered, not sorted like the renderer's; the mirror test's equality is fixture-order-specific | Minor | non-blocking | No user-visible effect (Set consumers; `causal_lineage` skipped), but the docstring's "mirror exactly" and the equality assertion hold only for sorted manifests | open (accepted; deferred-cleanup candidate) | 0 |
| R3-N2 | The deviations log omits the R2-N1 and R2-T1 repair rows | Minor | non-blocking | The completion report would under-report two repairs and lose the digest-guard rationale | open (required before the completion report) | 0 |
| R3-N3 | A Review-first `preparing` interrupt with an older proposal reports "before the render finished" | Minor | non-blocking (`operative_surface: no`) | The notice claims a render was interrupted when only preparation was, and the restored prompts are the older ones | open (accepted; deferred-cleanup candidate) | 0 |

Critical-path check: yes — this commit is on the shortest path to the product outcome: correct per-clip references and truthful computed-checkpoint state are now verified end-to-end at the composition seam, and the plan text records what was built. The three minors are cleanup with no behaviour change; the cheapest way to close them is two lines in `_enhancement_cache_fields`, two rows in the deviations log and one wording branch, if the deferred register is ever swept.
