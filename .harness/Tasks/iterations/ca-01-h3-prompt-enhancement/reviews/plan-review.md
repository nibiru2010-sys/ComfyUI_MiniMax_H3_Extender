# CA-01 plan review — cumulative history

## Round 1 — NEEDS-REVISION — 834fcb95055014311b3dbeed16230a49622747a7b371e197f1402067250139ee

Reviewer: CallAgent advisor (first formal plan review), task/address `advisor-22b11ce5`
Independence: fresh advisor session, separate from the plan-author and spec-author sessions; this reviewer did not take part in authoring the spec, the plan set, or any of their decisions. Prior spec-review rounds were other advisor consultations, and this session does not inherit their verdicts.
Model/route: Claude Opus 5.5 (`claude-opus-5-5`) through Claude Code under CallAgent advisor dispatch; no substitution.
Date: 2026-11-28
Reviewed identity: plan-set `834fcb95055014311b3dbeed16230a49622747a7b371e197f1402067250139ee`. This identity was reproduced by this reviewer with `python -m callagent_server.workflow.artifact_hash --plan-set <abs plan_index.json> --project-root <abs worktree> --json` (exit 0, schema_version 2, 8 rows). Spec `CA-01-specs.md` `sha256:90eb0aeef9fd688f4c26a63d38edc21251f6f5dc14bd0b89bafdde2c27b9e864` was reproduced with `sha256sum`. Source revision: worktree HEAD `b8d23a4701d46ce6a0bbcae3cd4d900aa5d1ad3d`, clean apart from untracked `.harness/`. Product sources are identical to pin `b1ddb52`.

### Plan: CA-01-h3-prompt-enhancement

**Reviewed:** `CA-01-h3-prompt-enhancement` against `.harness/Tasks/iterations/ca-01-h3-prompt-enhancement/specs/CA-01-specs.md`
**Reviewer:** plan-review role-skill (CallAgent advisor)

#### Plan assessment

The plan has seven steps in five waves:
- contract core (01) and the renderer seam (02);
- the provider adapter (03) and the run() rewire (04);
- extender orchestration (05);
- the frontend (06);
- docs (07).

The decomposition, the file-disjoint waves and the test-ownership declarations are sound. The phase-A ownership check is green.

The weak point is where the seams meet. Each module is well specified in isolation, but:
- the extender `extend()` wiring has no executing test;
- the stale-category data contract cannot work with the record as defined;
- the Off path picks up two behaviour changes from the step-04 text;
- the step-04 test harness, as specified, cannot load `run()`.

Several spec acceptance sub-cases also have no owning oracle. All the blockers can be fixed locally and none needs a user decision.

#### Composition oracle check

Producer: `_resolve_enhancement_execution` / `extend()` enabled branch (`extender.py:6081-6199`, step 05).
Consumer: `ref2va_independent.run()` render loop (`ref2va_independent.py:630-1152`, step 04) and the segment-descriptor manifest (`store_segment`, `ref2va_independent.py:258-330`).
Boundary: proposal record (step 01), the provider HTTPS request (step 03), the render-entry handoff (`applied_prompts`, `enhancement_active`, `resolved_refs`), and the per-clip provenance on the descriptors.
Permitted external-boundary fakes:
- step 03 and 05: the recording transport;
- step 04: the host adapter;
- step 06: synthetic `onExecuted` payloads.

Mandatory assertions present: decision-level call counts and identity (step 05 tests 4–12) and descriptor-level reuse/drop (step 04 tests 2–11).

**Gap:** no fixture crosses the producer→consumer handoff. Step 05 stops at a decision dict and step 04 starts from injected kwargs, so the handoff is never exercised (F02).

Test type: unit plus a bounded integration at one fake boundary per suite.

#### Parallel-safety (BLOCKING check) — PASS

File → steps map, built from `touches`:
- `prompt_enhancement.py`→[01,03]
- `tests/test_prompt_enhancement.py`→[01,03]
- `ref2va_independent.py`→[02,04]
- `tests/test_prompt_enhancement_render.py`→[02,04]
- `extender.py`→[05]
- `tests/test_prompt_enhancement_flow.py`→[05]
- `web/extender.js`→[06]
- `tests/prompt-enhancement.test.mjs`→[06]
- `README.md`→[07]
- `CHANGES.md`→[07]

Waves:
- W1 {01, 02}: disjoint files ✅
- W2 {03 dep 01, 04 dep 02}: disjoint ✅
- W3 {05 dep 01–04} ✅
- W4 {06 dep 05} ✅
- W5 {07 dep 05, 06} ✅

Every multi-step file is serialized by an explicit `depends_on`. `touches` and the "Files to Create/Modify" tables agree in both directions for all seven steps. **No collision.**

Phase-A ownership: `python -m callagent_server.workflow.plan_ownership --plan-ownership <plan_index.json> --phase a --json` returned `[]`, exit 0. Five groups each have one touch-backed write owner, and step 07 correctly declares none (artifact branch). This is declaration reconciliation only, not coverage proof.

#### Spec conformance — verified against source (@ b8d23a4; product files = pin b1ddb52)

- **P-spec-01** — Prompt-pack normalization precedes the branch dispatch: `extender.py:6132-6146`, dispatch `:6148`/`:6179-6199` ✅. Step 05 places the scope gate after `:6134` and before `_sync_clips_from_prompt_pack` at `:6135`, which is feasible.
- **P-spec-02/04** — The shared ref sync is at `ref2va_independent.py:675-691`. The per-clip overlay `:882-931` runs after the Validated hard-skip `:834-845` and after computed reuse `:847-873` ✅.
- **P-spec-08** — Audio selection follows these anchors ✅:
  - selector `extender.py:2134-2182`: a single connected ref is always used; otherwise `<Audio N>` tags select, defaulting to the first connected slot;
  - planner `:2185-2204`;
  - pinning `ref2va_independent.py:573-628`;
  - persistence `:785-792`;
  - local audio overlay `:913-932`.
- **P-spec-09** — `MAX_MIXED_REF_ITEMS = 12` at `extender.py:119`; `_reference_count` at `:1288-1289`; the in-loop check at `ref2va_independent.py:935-941`, whose message text step 02 preserves ✅.
- **P-spec-12** — The computed reuse `:847-873` precedes `_prepare_standalone_audio_refs` `:1009-1016`, which consumes the AUDIO values ✅.
- **AST seed pin:** `tests/test_project_seeds.py:48-54` counts `store_segment` calls whose `generation_seed` unparses to `cfg['seed']` (exactly 1). Steps 02 and 04 preserve it ✅.
- **Autosave decorator:** `_capture_full_batch_project` (`extender.py:5053-5117`) returns early when `result["result"][0]` is not a dict (`:5069-5071`), so step 05's six-blocker result passes through safely ✅.
- **Output count:** `RETURN_TYPES` has six outputs (`extender.py:5394`) ✅. The `run_mode` default is `clip_by_clip` (`extender.py:5167`) ✅.
- **Cache root:** `motion_context_disk._CACHE_ROOT` `:490`, `_safe_name` `:517-520`, `_ensure_cache_root` `:523-525` ✅.
- **Frontend anchors:** `web/extender.js` has no `queuePrompt` call site ✅. `afterQueued` is at `:7742-7754`, `serializeValue` at `:7721-7740`, `onExecuted` at `:8118+`, `hideNativeWidget` at `:2003`, and `root.append` at `:7577` ✅.

AC → step map:

| AC | Owning steps | Status |
|---|---|---|
| AC1 | 04, 05 | Incomplete: F02, F03, F04, F06 |
| AC2 | 02, 03, 05 | Incomplete: F06, F07, F08 |
| AC3 | 01, 02, 04, 05 | Incomplete: F06, F07, F10 |
| AC4 | 01, 05, 06 | Incomplete: F01, F02, F09 |
| AC5 | 06 | Incomplete: F09 |
| AC6 | 03, 05, 06 | Covered |

Non-goals are respected: there is no second reference editor, no client-side provider call and no core ComfyUI edit. N6 correctly generates no plan work.

#### `plan_index.json` schema — PASS

`plan_id`, `spec_id`, `iteration` and `steps[]` are present. Every step has `number`, `file`, `description`, `touches`, `depends_on` and `status: pending`. There are no dangling targets and no cycles.

#### `complexity` tier grades

| Step | Grade |
|---|---|
| 01 | expert |
| 02 | expert |
| 03 | expert |
| 04 | expert |
| 05 | frontier |
| 06 | expert |
| 07 | low |

All grades are in the enum and defensible. Step 05 at `frontier` is justified by the cross-module orchestration risk. Complexity is copied 1:1 onto `QueueEntry.tier` and drives model-pool routing.

#### Test economy: NEEDS REVISION

The weak-oracle and missing-scenario categories are F02, F06 and F11. The scenario matrices are otherwise proportionate and deterministic: no clock, sleep or network, and `tmp_path`-scoped I/O.

#### Gate realism

The Python lanes match the baseline runner (`--confcutdir tests -p no:cacheprovider`). Without `[tool.pytest.ini_options]`, the unregistered marker expressions are accepted.

The new `tests/test_*.py` files are auto-collected. The VerySlow lane stays governed-empty, because no new test is `veryslow`; the plan states this. The JS command lists all seven files explicitly. No `doc_contract` test exists, which was confirmed by grep over `tests/`.

#### Issues Found

1. **F01 — Stale change categories are unreachable with the declared record contract.**
   - Evidence: `Proposal` (step 01) holds only `schema_version`, `base_fingerprint`, `entries` and `identity`, and the record "contains no …" component inputs. `approval_change_categories(previous, current)` needs the previous brief, system prompt, model, clips and refresh values, which nothing persists. Step 05 §6.2 therefore always falls back to `("inputs changed",)`.
   - **failure_scenario:** step 05 tests 9/10 assert `("brief",)`, `("system prompt",)` and `("model",)`, but they can only ever observe `("inputs changed",)`. The spec lifecycle step 4 and AC4 ("`stale` payload with change categories") are unmet.
   - **Disposition: fix-needed.** Step 01: persist per-component digests (brief, system_prompt, model, clips, refresh, plus covered ids) in the record — digests only, no raw text. Define `approval_change_categories` over those digests. Step 05 consumes them.
   - **label:** blocking. **operative_surface:** yes.

2. **F02 — The `extend()` orchestration and the render-entry handoff have no executing test.**
   - Evidence: all step-05 tests drive module-level helpers by AST extraction. The scope-gate ordering (before `_sync_clips_from_prompt_pack`), the enabled preamble, the blocked-result return and the `_run_ref2va_independent(..., applied_prompts=…, enhancement_active=True, resolved_refs=refs)` call all live inside the `extend()` method (`extender.py:6081-6199`). No test reaches that method.
   - Test 1's "wired flow" is undefined. Test 11's "final render received" has no caller of the declared render spy.
   - **failure_scenario:** an implementation that does any of the following passes every planned test:
     - omits `enhancement_active=True` — enabled mode then hard-reuses legacy unmarked computed clips rendered from card text, so generated prompts are silently not applied (AC3);
     - places the scope gate after the prompt-pack sync;
     - lets a Prepare fall through to the renderer (AC1/AC4).
   - **Disposition: fix-needed.** Move the enabled branch into one module-level orchestrator, for example `_extend_enhanced(...)`. It takes injected collaborators: renderer, blocker class, image loader, cache root, transport, env. `extend()` makes a single call into it. Make the AC4 composed fixture and the AC1 no-call matrix drive that function down to the render spy, asserting the handoff kwargs and that the spy receives exactly the reviewed prompts.
   - **label:** blocking. **operative_surface:** yes.

3. **F03 — Off would record the `enhanced` marker and provenance.**
   - Evidence: step 04 item 8 passes `render_provenance=current_provenance` unconditionally, and item 1 writes `provenance_fields(digest)` plus `enhanced: True` whenever that value is non-empty. This contradicts the spec ("Record provenance … in enabled modes"), step 04 test 11 and the Off hard constraint.
   - **failure_scenario:** an Off user renders a clip, which is now marked, then edits a shared picture. Today that checkpoint is hard-reused (`ref2va_independent.py:847-873`). Under the plan it is dropped and re-rendered with the false status "enhanced checkpoint re-rendered from card text". That is a change to legacy Off rendering.
   - **Disposition: fix-needed.** Pass `render_provenance` only when `enhancement_active`.
   - **label:** blocking. **operative_surface:** yes.

4. **F04 — Eager resolution and audio decoding before the Validated hard-skip and on legacy Off clips.**
   - Evidence: step 04 item 5 computes the assignment, decodes local audio through `_load_local_audio_media` and hashes waveforms "before the `validated`/`computed` branches" for every clip. `_load_local_audio_media` raises `FileNotFoundError` on a missing file and spawns ffmpeg (`extender.py:1138-1149`).
   - **failure_scenario:** in Off, a Validated clip whose clip-local audio file has since been removed (or a legacy unmarked computed clip) used to hard-skip or hard-reuse (`ref2va_independent.py:834-873`). Now the whole run fails on the decode. Every override warning (`:892-924`) would also fire for skipped clips.
   - **Disposition: fix-needed.** Resolve lazily: after the Validated branch, and in Off only for a descriptor carrying the marker. Keep the warnings on the render path. Optionally, use the clip-local media descriptor content `id` as the "reliable content identifier" the spec allows, so no decode is needed.
   - **label:** blocking. **operative_surface:** yes.

5. **F05 — The step-04 `run()` harness cannot load as specified.**
   - Evidence: `run()` does `from . import motion_context_disk as d` (`ref2va_independent.py:668`) and uses `d` at `:766`, `:771`, `:792`, `:820`, `:827`, `:1146`, `:1196` and `:1262`. `motion_context_disk.py:35-37` imports `torch` and `comfy`. The plan's fake package (`__path__ = []`) exposes only `<pkg>.extender`, and it declares "exactly the two boundaries". "Load ref2va_independent normally" also leaves `from . import` without a parent package unless the module is loaded as `<pkg>.ref2va_independent`.
   - **failure_scenario:** every step-04 run()-level test fails with ImportError, or imports torch, which the step forbids. The worker cannot satisfy the step without breaking its own "Dependencies to Mock" rule.
   - **Disposition: fix-needed.** Declare the host-adapter fake as `<pkg>.extender` plus `<pkg>.motion_context_disk`, listing `_load_manifest_from_paths`, `_write_json_atomic`, `clear_full_batch_interrupt`, `full_batch_interrupt_requested` and `_cache_size_mb`. Specify loading via `importlib.util.spec_from_file_location("<pkg>.ref2va_independent", …)`. Note the conditional `e.target_dimensions` and `e._refs_json`.
   - **label:** blocking. **operative_surface:** yes.

6. **F06 — Enumerated spec acceptance sub-cases have no owning oracle.**
   - **AC1:**
     - (a) the Off variant with enhanced prompt = card prompt and only the selected waveform replaced: the affected clip re-renders, peers reuse and the Validated clip hard-skips (step 04 tests 6/9 cover only the enabled variant and a generic Off mismatch);
     - (b) "preserves existing socket positions": no test pins the Extender `INPUT_TYPES` prefix. The autosave prefix pin at `tests/test_project_autosave.py:170-180` covers Final Decode, not the Extender.
   - **AC2:**
     - (c) "the same effective assigned descriptors reach the sampler boundary": the step-04 spies record only the prompt, not the `_prepare_shared_refs`/conditioning slot descriptors, and nothing compares them with the request manifest;
     - (d) the clip-2 card `<Audio 2>` with tagless generated text still conditions on Audio 2, and `independent_audio_offsets` is byte-identical to Off;
     - (e) a single connected standalone audio is used on every clip.
   - **AC3:**
     - (f) changing an unused or shadowed audio input does not invalidate a checkpoint.
   - **failure_scenario:** each of these sub-cases can regress, or never be implemented, while every planned test stays green, so the spec ACs (a)–(f) are unverifiable.
   - **Disposition: fix-needed.**
     - Add (a), (c), (d), (e) and (f) to step 04 at run() level, with a `_prepare_shared_refs`/`_prepare_standalone_audio_refs` descriptor spy, a manifest offsets readback and an Off-vs-enabled comparison.
     - Add (b) to step 05: AST-extract `MiniMaxH3Extender.INPUT_TYPES` and assert the pre-change required/optional key order is an unchanged prefix.
   - **label:** blocking. **operative_surface:** yes.

7. **F07 — The reference-video soundtrack is missing from render provenance.**
   - Evidence: the spec says "Include effective reference-video soundtrack content only where it feeds conditioning and is not already covered by a reliable content signature." Soundtracks feed conditioning through `_prepare_shared_refs(ref_video_audios=…)` (`ref2va_independent.py:953`, `:976`). Step 02 item 10's provenance covers pictures, video frames (a sampled signature) and standalone audio, but no soundtrack.
   - **failure_scenario:** the user swaps the audio feeding `ref_video_audio_1` while the video frames stay identical. An enabled-mode computed clip is reused with stale soundtrack conditioning.
   - **Disposition: fix-needed.** Add `[slot, effective_audio_identity(soundtrack)]` for each active, non-suppressed shared video soundtrack, with a test.
   - **label:** blocking. **operative_surface:** yes.

8. **F08 — The `MAX_IMAGES = 9` cap per request narrows the supported scenes.**
   - Evidence: steps 03 and 05 cap the globally deduplicated request images at 9, mirroring `MAX_IMAGE_REFS` (`extender.py:155`). The spec limit is "nine logical image slots **per generation**". Per-clip local pictures are the feature's core use case.
   - **failure_scenario:** shared Pictures 1–7 plus a different local Picture 8 on each of 3 clips gives 8 slots per clip (valid), but 10 distinct images per request. Enabled modes refuse it with an error, while Off renders it. That silently narrows AC2 and the in-scope "same shared and local image … assignments".
   - **Disposition: fix-needed.** Bound the request by `MAX_REQUEST_BYTES` plus a count bound derived from per-clip slots (for example 9 × clips, or an explicit documented ceiling well above 9). Keep the per-clip check at 9.
   - **label:** blocking. **operative_surface:** yes.

9. **F09 — The one-shot approval is not cleared when a submission is rejected.**
   - Evidence: step 06 `submitEnhancementApproval` clears the widget only if `app.queuePrompt` is absent or throws. The success path relies on `afterQueued`. `queuePrompt` is asynchronous, and the spec requires clearing "immediately after the submission is accepted **or rejected**".
   - **failure_scenario:** the host rejects the job, for example with a validation error reported through a resolved `false` or a rejected promise, so `afterQueued` never runs. The identity stays in `enhancement_approval`. The next ordinary Queue carries it, and a saved graph persists it. That breaks AC4/AC5 ("an ordinary Queue never carries an approval").
   - **Disposition: fix-needed.** `await` the call and blank the widget in `finally`, whatever the outcome. Test the resolved-false and rejected-promise paths too.
   - **label:** blocking. **operative_surface:** yes.

10. **F10 — An empty eligible set triggers a paid request and an error.**
    - Evidence: `resolve_proposal(None or base-mismatch, eligible=())` returns `full` with `requested_ids=()`, and step 05 then performs "exactly one `request_proposal`".
    - **failure_scenario:** all clips are Validated, Automatic is still on, and the user re-queues to export. The plan makes one billable call with zero requested clips. Any returned entry fails validation as "unrequested", so the result is `kind: error` and no export, whereas Off would export.
    - **Disposition: fix-needed.** An empty eligible set means zero provider calls. Automatic proceeds to render/export. Review-first returns `ready` with an empty-entry proposal bound to the base, or proceeds as approved; pick one and test it. This is a planner-level correctness choice, not a user decision.
    - **label:** blocking. **operative_surface:** yes.

11. **F11 — The JS harness stub hides the region repaint.**
    - Evidence: step 06 copies the fixture stubs "exactly as in" `tests/batch-seeds.test.mjs:31-39`, which replace `render` (`:36`). Yet the region repaint (status text, Approve enabling) is placed inside `render()`. Tests 4, 7, 9 and 10 cannot observe it.
    - **Disposition: fix-needed (non-blocking).** Use a dedicated `paintEnhancementRegion(node, runtime)` called from `render()` and from `applyEnhancementPayload`, and leave it unstubbed.
    - **label:** non-blocking. **operative_surface:** yes.

12. **F12 — The `cache_state` return shape is mis-cited.**
    - Evidence: step 05 says the read-only manifest "comes from `cache_state(owner)`", but `cache_state` returns a wrapper whose `manifest` key holds it (`ref2va_independent.py:531-532`).
    - **Disposition: fix-needed (non-blocking).** Say `(cache_state(owner) or {}).get("manifest")`.
    - **label:** non-blocking. **operative_surface:** yes.

13. **F13 — The `readonly_audio_plan` signature conflicts with its test.**
    - Evidence: step 02 item 8 returns `tuple[list, dict]`, but test 6 asserts that it "reports `changed=True`".
    - **Disposition: fix-needed (non-blocking).** Return a three-tuple, or assert against `pin_audio_plan`.
    - **label:** non-blocking. **operative_surface:** yes.

14. **F14 — `clear_proposal` has no production caller and its stated use conflicts with the spec.**
    - Evidence: the "refresh/Off bookkeeping" use conflicts with the spec ("Off never … consults a proposal"; "The bounded server record is kept"). Refresh already changes the base. Step 05 never calls `clear_proposal`, so it is dead production code.
    - **Disposition: fix-needed (non-blocking).** Drop it, or name a real caller.
    - **label:** non-blocking. **operative_surface:** no.

15. **F15 — The soft-constraint deviation is undeclared.**
    - Evidence: `check_lazy_status` stays unchanged (step 05 item 8), so every Review-first Prepare still loads the ~23 GB Ref2VA model (`extender.py:5408-5431`). The spec's SHOULD ("avoid loading heavy model inputs in a review-only run where normal lazy support permits it") is not addressed.
    - **Disposition: no-change acceptable.** State the deviation and its rationale explicitly, or gate the lazy `model` on review-first without approval.
    - **label:** non-blocking. **operative_surface:** no.

16. **F16 — The raise-versus-silent-error policy is inconsistent.**
    - Evidence: step 05 item 5 and test 2 raise `PreflightError`, but item 6 lists preflight failures under the silent `kind: error`. Scope errors raise. Provider and validation errors return silent blockers.
    - **Disposition: fix-needed (non-blocking).** State one table: which failures raise (`execution_error`) and which return the `error` UI payload.
    - **label:** non-blocking. **operative_surface:** yes.

17. **F17 — Wrong license file name.**
    - Evidence: step 07 cites `LICENSE.txt`, but the repository has `LICENSE`.
    - **Disposition: fix-needed (non-blocking).**
    - **label:** non-blocking. **operative_surface:** no.

18. **F18 — Repeated full-waveform hashing.**
    - Evidence: step 04 hashes the same shared standalone AUDIO value once per clip.
    - **Disposition: no-change acceptable.** Memoize by slot and value identity within a run.
    - **label:** non-blocking. **operative_surface:** no.

19. **F19 — No explicit compile/syntax gate is named.**
    - Evidence: the spec test-health gate says "verify package compile/syntax without loading weights". The plan relies implicitly on `ast.parse` in the existing tests and on `vm.runInContext`.
    - **Disposition: no-change acceptable for plan approval.** Bind `python -m py_compile prompt_enhancement.py ref2va_independent.py extender.py` and `node --check web/extender.js` in the Stage 5.5/7 receipts.
    - **label:** non-blocking. **operative_surface:** no.

#### Risks

- **Medium — Image payload size.** References are stored as PNG (`extender.py:338-342`). Base64 inflation against `MAX_REQUEST_BYTES = 24 MB` can refuse ordinary scenes with a few high-resolution references. The refusal is spec-consistent (readable error, no silent trim), but it may make the feature fail in practice. Consider stating the image encoding policy explicitly.
- **Low — Graph caching of Prepare.** Prepare no longer advances seeds (step 06), so two identical Prepare queues are graph-cache-identical. The host is expected to re-send the cached `ui` payload. This was not verified against the installed frontend (non-claim).
- **Low — Sampled shared-video signature.** The first/middle/last frame signature is disclosed in step 07. A mid-sequence frame edit to a shared reference video can be missed. This is accepted as a documented limitation.

#### Recommendation

**Revise.** Fix F01–F10 in the plan text and test contracts; no user decision is needed. Fold F11–F17 into the same edit. Re-review should verify:
- the new record/component-digest contract (F01);
- the module-level orchestrator and its composed fixture down to the render spy (F02);
- the Off-path ordering and recording rules (F03/F04);
- the corrected step-04 harness (F05);
- the added AC oracles (F06);
- the soundtrack provenance (F07);
- the request image bound (F08);
- the awaited one-shot clear (F09);
- the empty-eligible rule (F10).

#### Certification scope

- `certification_scope`: this review covers plan-set identity `834fcb95…139ee` against spec `90eb0aee…864` at worktree `b8d23a4` (product files identical to `b1ddb52`). It certifies:
  - plan-index schema validity;
  - acyclic, file-disjoint waves;
  - two-way `touches`↔table agreement;
  - phase-A ownership `[]`;
  - every `path:line` premise cited in this round, source-verified at `b8d23a4`: P-spec-01, P-spec-02, P-spec-04, P-spec-08, P-spec-09, P-spec-12, plus the seed/autosave/RETURN_TYPES/cache-root/frontend anchors listed above.
- `explicit_non_claims`:
  - P-spec-05, P-spec-06, P-spec-07, P-spec-10 and P-spec-11 were not re-verified: they are external installed-host or graph evidence, or were only partly inspected;
  - the installed ComfyUI frontend's `queuePrompt` resolution semantics and graph-cache UI resend were not inspected (they bear on F09 and the risks);
  - no test, gate, provider, ComfyUI or browser was run;
  - no claim about implemented code, runtime behaviour or test health;
  - a green phase A is not coverage proof.
- `independence_basis`: separate advisor session and context from the plan and spec authors; this reviewer did not participate in the decisions under review.
- model/route/substitution: Claude Opus 5.5 via Claude Code (CallAgent advisor), no substitution.

### Set-level verdict

NEEDS-REVISION. Ten blocking findings each carry a concrete failure scenario:
- F01: stale categories are unreachable;
- F02: the `extend()` wiring and handoff are untested;
- F03/F04: Off regressions;
- F05: the step-04 harness cannot load;
- F06: AC sub-cases have no oracle;
- F07: soundtrack provenance is missing;
- F08: the 9-image request cap narrows AC2;
- F09: the approval is not cleared on a rejected submission;
- F10: an empty eligible set makes a paid call and errors.

There is no same-wave collision and no spec decision is disputed.

### Finding Continuity

| id | material_signature | severity | blocking label | failure scenario | status | verified fix-attempt count |
|---|---|---|---|---|---|---|
| F01 | Stale change categories cannot be derived: the record stores no per-component inputs | important | blocking | Stale payload is always "inputs changed"; tests 9/10 and AC4 categories fail | open | 0 |
| F02 | `extend()` gate order, Prepare blocking and render handoff kwargs are untested; the composed fixture stops at the decision dict | important | blocking | Omitting `enhancement_active=True`, or a misplaced gate, passes all tests; generated prompts are silently unapplied | open | 0 |
| F03 | Off path records the `enhanced` marker and provenance | important | blocking | Off-rendered clip is later dropped and re-rendered on an unrelated edit; legacy Off behaviour changes | open | 0 |
| F04 | Provenance resolution and decoding run before the Validated skip and on Off legacy clips | important | blocking | Validated clip with a missing local audio file now fails the Off run | open | 0 |
| F05 | Step-04 harness omits `motion_context_disk` and package-relative loading | important | blocking | run()-level tests raise ImportError or import torch | open | 0 |
| F06 | AC sub-cases unowned: AC1 Off audio-only and Extender socket prefix; AC2 sampler descriptors, card Audio 2 with byte-identical offsets, single audio; AC3 unused/shadowed audio | important | blocking | These behaviours can regress while every planned test stays green | open | 0 |
| F07 | Reference-video soundtrack is excluded from render provenance | important | blocking | Soundtrack swap with identical frames reuses a stale checkpoint | open | 0 |
| F08 | Request image cap of 9 total instead of 9 per generation | important | blocking | Valid 3-clip scene with 10 distinct images is refused in enabled modes | open | 0 |
| F09 | Approval widget is not cleared on a rejected or false async submission | important | blocking | Next ordinary Queue carries the approval; a saved graph persists it | open | 0 |
| F10 | Empty eligible set leads to a full request with zero ids | important | blocking | All-Validated Automatic re-export makes a paid call, errors and does not export | open | 0 |
| F11 | Region repaint sits inside the stubbed `render()` | nit | non-blocking | — | open | 0 |
| F12 | `cache_state` wrapper mis-cited as the manifest | nit | non-blocking | — | open | 0 |
| F13 | `readonly_audio_plan` return shape conflicts with its test | nit | non-blocking | — | open | 0 |
| F14 | `clear_proposal` has no caller; Off bookkeeping conflicts with the spec | nit | non-blocking | — | open | 0 |
| F15 | Undeclared soft-constraint deviation: model loads on Prepare | nit | non-blocking | — | open | 0 |
| F16 | Raise vs silent-error policy is inconsistent | nit | non-blocking | — | open | 0 |
| F17 | `LICENSE.txt` should be `LICENSE` | nit | non-blocking | — | open | 0 |
| F18 | Repeated per-clip waveform hashing | nit | non-blocking | — | open | 0 |
| F19 | Compile/syntax gate not named explicitly | nit | non-blocking | — | open | 0 |

Critical-path check: yes. This plan review is on the shortest path, because every blocker is a defect that would otherwise surface during execution as a red test or a silent regression. The cheapest way through is one plan amendment that fixes F01–F10 in the step texts, with no re-planning or re-spec needed.

## Amendment change/no-change — after Round 1

Author: `h3-plan-amender-inline` — persistent inline document amender (role `document_amender`), dispatched by the orchestrating lead. This section is separate from the reviewer's history. It changes no reviewer verdict, finding id, material signature, severity, blocking label, failure scenario, status, or verified fix-attempt count, and it neither approves nor certifies the amendment. Whether each finding is resolved is the independent reviewer's decision.

Model/route: `deepseek-v4.1-flash` via the DSH inline subagent; no substitution.
Date: 2026-11-28.

Artifact amended: plan set `.harness/Tasks/iterations/ca-01-h3-prompt-enhancement/plans/CA-01-h3-prompt-enhancement/` (`plan_index.json` plus `CA-step-01` … `CA-step-07`), identity `834fcb95055014311b3dbeed16230a49622747a7b371e197f1402067250139ee` → **`0a7aee75484859632e416acc295b0f67791babfc9acf5e6f8c7c55f44ee1cb33`**. The new identity was reproduced with `python -m callagent_server.workflow.artifact_hash --plan-set <abs plan_index.json> --project-root <abs worktree> --json` (exit 0, `schema_version` 2, 8 rows) after the final edit. The approved spec `CA-01-specs.md` `sha256:90eb0aeef9fd688f4c26a63d38edc21251f6f5dc14bd0b89bafdde2c27b9e864` was not edited, so its hash is unchanged. Source revision `b8d23a4701d46ce6a0bbcae3cd4d900aa5d1ad3d`, working tree clean apart from the untracked `.harness/` tree.

Authority applied (not re-litigated): the user's standing direction for inline amenders and "proceed with full-workflow, no gaps of any kind, no pause but to blockers requiring user input"; the approved spec's acceptance criteria, composed prepare→stale→re-prepare→approve→render fixture, and decided alternatives. No product scope was added and no acceptance criterion was weakened.

| finding | change / no-change | location(s) |
|---|---|---|
| F01 | **Changed.** The record now persists per-component digests, so stale categories are reachable. `Proposal` gains `components` (five sha256 digests keyed by `COMPONENT_KEYS = ("brief","system_prompt","model","clips","refresh")`, digests only — never raw brief/system-prompt/model/clip text); new `component_digests(...)` and `record_comparison_inputs(proposal)`; `build_proposal` takes `components`; `merge_coverage` carries them; `approval_change_categories(previous, current)` is defined **over those digests** with the fixed vocabulary order and a `("inputs changed",)` fallback only when a side lacks the keys; `read_proposal` returns `None` for a record whose `components` is missing/malformed (an untrusted record is never used). Step 05 builds the previous side from the **record** (`pe.record_comparison_inputs(record)`) and the current side from the recomputed digests, so a stale payload can report `("brief",)`, `("system prompt",)`, `("model",)`, `("clips/references",)`, `("refresh",)` or `("newly eligible clip",)`. New oracle: step 01 test 4 derives the categories from the round-tripped record alone and asserts the record bytes contain none of the fixture's raw strings; step 05 tests 9/10 now assert those tuples against a prepared record. | `CA-step-01-prompt-enhancement-contract.md` (Objective; Data model; Base fingerprint; Coverage and identity; `read_proposal`/`write_proposal`; tests 4–6; AC3/AC5; boundary; `Adds`; unit `covers`); `CA-step-05-extender-enabled-orchestration.md` §6 steps 1/3, tests 9/10/20; `plan_index.json` step 01/05 descriptions |
| F02 | **Changed.** The whole enabled branch is one module-level orchestrator `_extend_enhanced(*, extender_instance, mode, owner, clips, generation_mode, motion_context, run_mode, prompt_pack_connected, refs_json, ref_pack, kwargs, brief, system_prompt, model, refresh_revision, approval, cache_root, manifest, renderer, blocker, image_loader, transport=None, env=None)` whose **first statement** is the scope gate and whose injected collaborators are the renderer, blocker class, image loader, cache root, manifest, transport and env. `extend()` makes exactly one guarded call into it, placed after `_normalize_external_prompt_pack` and before `_sync_clips_from_prompt_pack`, `_final_decode_profile_from_prompt` and both branch dispatches; the orchestrator never calls `_sync_clips_from_prompt_pack` (a wired Prompt Pack is already refused). On `render` it calls `renderer(extender_instance, owner=…, clips=…, applied_prompts=…, enhancement_active=True, resolved_refs=refs, …)`, so the handoff kwargs are structural. Oracles: AC1 no-call matrix and the AC4 composed fixture now drive `_extend_enhanced` down to the render spy (test 11 asserts it was called once with `enhancement_active is True`, the resolved refs, and exactly the reviewed entries); test 18 is a static `extend()` call-site pin (one call, Off-guarded, correct position, required keywords); test 3/16 assert the six silent blockers. Test 1's undefined "wired flow" and test 11's callerless render spy are gone. | `CA-step-05-extender-enabled-orchestration.md` (Objective; items 7–9, 11, 13; tests 1, 3, 11, 12, 16, 18; AC7; `Adds`; unit `covers`); `plan_index.json` step 05 description |
| F03 | **Changed.** `store_segment` receives `render_provenance=(current_provenance if enhancement_active else None)`; `None` writes neither the provenance fields nor the `enhanced` marker, so Off can never mark a clip or lose the existing hard-reuse. Step 04 item 1 and AC1 say this explicitly, and test 17 asserts `render_provenance=None` on every Off path including a rendered clip. | `CA-step-04-ref2va-enabled-render-seam.md` (Objective; items 1, 8; AC1; test 17; `Adds`) |
| F04 | **Changed.** Resolution is lazy and conditional. The Validated hard-skip returns at `:845` before any assignment, identity or `_load_local_audio_media`/`_load_local_video_media` call; `needs_provenance = bool(enhancement_active) or ENHANCED_MARKER in (current_desc or {})` decides whether a legacy Off checkpoint is even inspected — when False the existing COMPUTED body runs byte-identically with no decode and no digest. Clip-local override identities prefer the clip-local media descriptor's own content `id` (already a hash, `extender.py:1306-1314`) and decode only when no id exists, so the reuse decision never spawns ffmpeg or raises on a removed file. The three override warnings now sit on the render path, only for clips that actually render, with today's wording. Oracles: test 5 (Off legacy reused with no media decode and a missing clip-local file), test 8 (Validated + missing clip-local audio still hard-skips), test 19 (warnings only on the render path). | `CA-step-04-ref2va-enabled-render-seam.md` (items 5–7; AC1/AC4; tests 5, 8, 19; `Adds`) |
| F05 | **Changed.** The step-04 harness is now declared accurately: the fake host package registers `<pkg>`, `<pkg>.extender` **and** `<pkg>.motion_context_disk` before loading, then loads the real renderer with `importlib.util.spec_from_file_location("<pkg>.ref2va_independent", …)` so its `from . import …` statements resolve and the torch-importing `motion_context_disk.py:35-37` is never imported. `<pkg>.motion_context_disk` lists exactly the five names `run()` uses from `d` (`_load_manifest_from_paths` `:827`, `_write_json_atomic` `:766`/`:792`/`:1196`, `clear_full_batch_interrupt` `:771`, `full_batch_interrupt_requested` `:820`/`:1146`, `_cache_size_mb` `:1262`); `<pkg>.extender` adds the previously missing `_refs_json` (`:684`), the conditional `target_dimensions` (`:721`) and the Clip-0 guide trio, and the cache/store monkeypatch list is explicit. | `CA-step-04-ref2va-enabled-render-seam.md` (Unit Test Requirements → "Two fakes, one real module") |
| F06 | **Changed.** (a) Off audio-only replacement with the enhanced prompt equal to the card prompt — new step 04 test 10 (affected marked clip re-renders from card text, peers reuse, Validated hard-skips). (b) Extender socket-position pin — new step 05 test 19: `INPUT_TYPES` is AST-extracted and exec'd with a `comfy.samplers` stub; the pinned pre-change `required` order must match exactly and the pinned pre-change `optional` order must be an unchanged prefix, with the six new keys appended after `continue_existing_video`. (c) sampler-boundary descriptor parity — new step 04 test 15 asserts the `_prepare_shared_refs` / `_prepare_standalone_audio_refs` / `_make_ref2va_conditioning` slot and offset records equal, two-way, the `resolve_clip_slot_assignment` output that step 05's request manifest is built from. (d) card-derived `<Audio 2>` with tagless generated text and `independent_audio_offsets` byte-identical to Off — new step 04 test 13. (e) single connected standalone audio used on every clip — new step 04 test 14. (f) unused/shadowed audio change does not invalidate a checkpoint — new step 04 test 12. Step 04's `contracts` now include AC2 and its `Adds` ledger lists all of them. | `CA-step-04-ref2va-enabled-render-seam.md` (Unit Test Requirements → descriptor/conditioning spies; tests 10, 12–15; `Test Ownership` contracts; `Adds`); `CA-step-05-extender-enabled-orchestration.md` (test 19; scaffolding `comfy.samplers` stub; AC1) |
| F07 | **Changed.** `SlotAssignment` gains `soundtrack_slots` (shared `ref_video_audio_n` whose video is active and not locally overridden); `clip_render_provenance` takes `soundtrack_identities` and digests a `"soundtracks": [[slot, identity], …]` component; a suppressed soundtrack does not participate; an unavailable participating soundtrack identity returns `None` and denies reuse. Step 04 resolves those identities from `ref_video_audios` (the values `_prepare_shared_refs` consumes at `:953`/`:976`). Oracles: step 02 tests 2/7/8 and step 04 test 11 (soundtrack swap with identical frames, and a suppressed soundtrack changing nothing). | `CA-step-02-ref2va-shared-conditioning-seam.md` (items 2, 3, 10; tests 2, 7, 8; `Adds`; unit `covers`); `CA-step-04-ref2va-enabled-render-seam.md` (item 5; test 11; AC2) |
| F08 | **Changed.** `MAX_IMAGES = 9` is replaced by `MAX_IMAGES_PER_GENERATION = 9` plus `max_request_images(clip_count) = 9 × max(1, clip_count)`; the payload is bounded by `MAX_REQUEST_BYTES` and that per-generation count, and the per-clip nine-slot limit stays in the renderer's common accounting (preflighted and re-checked by step 05). Oracle: step 03 test 4 accepts the 10-distinct-image three-clip scene, refuses `max_request_images(3) + 1`, and asserts `max_request_images(0) == max_request_images(1) == 9`. Step 05 caps request images at `pe.max_request_images(len(facts))`. | `CA-step-03-provider-adapter-and-validation.md` (constants; `build_request_body`; test 4; `Adds`); `CA-step-05-extender-enabled-orchestration.md` §4; `plan_index.json` step 03 description |
| F09 | **Changed.** `submitEnhancementApproval` is `async` and awaits `app.queuePrompt(0, 1)` inside `try`/`finally`; the `finally` always blanks `enhancement_approval`, so accepted, rejected, resolved-`false`, synchronous-throw and absent-API outcomes all leave no approval. The `afterQueued` clear is now an explicit belt-and-braces no-op. The harness controls the promise (resolve true/false, reject, throw, absent) and awaits every call. Oracles: test 5 (identity observed at call time, blank immediately after the awaited resolution, seeds still advance) and test 6 (all four non-accepted outcomes). | `CA-step-06-frontend-enhancement-region.md` (Objective; `submitEnhancementApproval`; `afterQueued`; test harness; tests 5–6; AC2; `Adds`; unit `covers`); `plan_index.json` step 06 description |
| F10 | **Changed.** New pure contract `request_required(verdict) = bool(verdict["requested_ids"])`. Step 05 never calls the provider when it is False: a `full` verdict over an empty eligible set records an empty-entry proposal bound to the current base and continues on the reuse row — Automatic renders/exports with `applied_prompts == {}` exactly as Off would, Review first returns `ready` with zero entries, and a later Queue reuses it with zero calls. Never `kind: "error"`. Oracles: step 01 test 5 (empty eligible → `full`, `requested_ids == ()`, `request_required is False`) and step 05 test 17 (record present and absent, both modes). | `CA-step-01-prompt-enhancement-contract.md` (§Coverage and identity; test 5; AC3; `Adds`); `CA-step-05-extender-enabled-orchestration.md` §6 step 2, test 17, AC5 |
| F11 | **Changed (nit).** The repaint is a dedicated module-level `paintEnhancementRegion(node, runtime)` called from `render()` **and** from `applyEnhancementPayload`; it is left unstubbed, so tests 1/2/4/7/9/10 observe status text, Approve enablement and preview visibility without the stubbed `render`. | `CA-step-06-frontend-enhancement-region.md` (helpers; `render()` bullet; harness; test 1; AC5; `Adds`) |
| F12 | **Changed (nit).** The manifest is read as `(ref2va_independent.cache_state(owner) or {}).get("manifest") or {}`, matching the `cache_state` wrapper (`ref2va_independent.py:531-532`). | `CA-step-05-extender-enabled-orchestration.md` §8 collaborators and the `extend()` call site |
| F13 | **Changed (nit).** `readonly_audio_plan` returns `pin_audio_plan`'s exact three-tuple `(plan, pins, changed)` without persisting, so test 6's `changed=True` assertion matches the declared signature. | `CA-step-02-ref2va-shared-conditioning-seam.md` item 8 and test 6 |
| F14 | **Changed (nit).** `clear_proposal` is removed; step 01 states why no clearing helper exists (the spec keeps the bounded record, Refresh changes the base, and no other path may invalidate a cached proposal). | `CA-step-01-prompt-enhancement-contract.md` (§Proposal record store) |
| F15 | **Changed (declaration only).** The soft-constraint deviation is now stated explicitly as step 05 item 12 with its rationale and the met minimum (no sampling/export on prepare), and step 07 records the same disclosure in `CHANGES.md` as a cost/latency note. No lazy-support behaviour was added. | `CA-step-05-extender-enabled-orchestration.md` item 12, AC8; `CA-step-07-docs-and-attribution.md` (§CHANGES.md) |
| F16 | **Changed (nit).** One failure-shape table declares every outcome: scope/configuration, pre-network preflight, post-validation re-check and record-write failures **raise** (`execution_error`); provider and response-validation failures return the silent `{"kind": "error"}` payload with six blockers; stale is neither. Step 03's `accounting_check` wording now matches (the callback's `preflight` error propagates instead of being "not raised"), and step 05 test 13 exercises both classes. | `CA-step-05-extender-enabled-orchestration.md` item 7, tests 13/2; `CA-step-03-provider-adapter-and-validation.md` §Response handling item 4 |
| F17 | **Changed (nit).** `LICENSE.txt` → `LICENSE` (the repository has no `LICENSE.txt`). | `CA-step-07-docs-and-attribution.md` (§CHANGES.md header; non-changes; `Preserves`) |
| F18 | **Changed (nit).** Identities are memoized per run by slot and value identity (plus the clip-local descriptor id), so a shared AUDIO value or soundtrack is hashed once rather than once per clip. | `CA-step-04-ref2va-enabled-render-seam.md` item 5 |
| F19 | **No change.** The compile/syntax gate is a workflow-owned Stage-5.5/Stage-7 receipt (`python -m py_compile …`, `node --check web/extender.js`), not a plan step: the plan binds the brokered lane commands and unit companion records, and adding a second gate surface here would duplicate the workflow gate the spec's Test-Health Gate already delegates. Recorded for the orchestrator to bind in the receipts. | n/a |

Incidental consistency corrections made while propagating the fixes (no new findings, no scope added): step 05's request manifest now takes each clip's fixed audio slots from the resolver assignment (`assignments[i].audio_slots`, i.e. card-derived selection **plus** clip-local audio slots) rather than only the card-derived plan slots, so the request marks exactly the slots the renderer conditions on (required by AC2's audio cases); Automatic with a matching record now renders the cached entries with zero calls instead of falling to the review-first `prepare` row (it previously contradicted AC3's "retry/resume with an unchanged base makes no further call"); `_extend_enhanced` gained `prompt_pack_connected` so its first-statement scope gate can evaluate its fourth combination; `resolve_proposal`'s return no longer carries an unreachable `categories` field (step 05 computes categories from the record); and the step-05 `:775-778` citation was re-pointed to `ref2va_independent.py:775-778` (the legacy `ref_audio` alias lives there, not in `extender.py`).

Structural reconciliation after the edits: `touches`, `depends_on`, the wave map and the file-disjointness claims are unchanged (no file was added to or removed from any step), so `plan_index.json` `parallel_safety` and the reviewer's collision map still hold. Every step's `## Test Ownership` group and companion unit record keeps its single touch-backed write owner, with the same bare comma-split `files:` entries and no backticked paths added; step 07 still declares none. The new tests were placed in the owning step's already-declared test file (`tests/test_prompt_enhancement.py`, `tests/test_prompt_enhancement_render.py`, `tests/test_prompt_enhancement_flow.py`, `tests/prompt-enhancement.test.mjs`) and are reflected in that step's `## Test Lifecycle Declaration` `Adds` row and its `Test Ownership` contracts. The phase-A validator `python -m callagent_server.workflow.plan_ownership --plan-ownership <abs plan_index.json> --phase a --json` returns `[]`, exit 0, after the amendment.

Anchor verification (read-only): all 143 `path:line` citations in the amended set resolve inside the named file and to the intended symbol at `b8d23a4` (bare `:NNN` citations resolve against their section's `### File:` header); the four source anchors this amendment leans on directly were read in full (`extender.py:6080-6219`, `extender.py:5151-5432`, `ref2va_independent.py:620-739`, `:740-964`, `:965-1324`, `:250-360`, `:380-499`, `:512-566`, `motion_context_disk.py:30-39`).

Amender non-claims:
- No spec, source, test, sketch or prior review text was edited; only the plan set and this appended section. No test, gate, provider, ComfyUI, browser, GPU or H3 weight was used, and no source or test file was modified (`git status` shows only the untracked `.harness/` tree).
- Only read-only validators ran: the phase-A ownership check (`[]`, exit 0) and `artifact_hash`; plus read-only source reads for anchor verification.
- No claim of semantic review quality, implementation correctness, runtime behaviour or test health; no claim that every propagation site was found; no approval, certification or adjudication of any finding — resolution, eligibility and the fix-attempt counts remain the reviewer's.

## Round 2 — NEEDS-REVISION — 0a7aee75484859632e416acc295b0f67791babfc9acf5e6f8c7c55f44ee1cb33

Reviewer: stable inline second reviewer `h3-plan-reviewer` (address: DSH inline subagent `h3-plan-reviewer` under orchestrator `lead`, session `e8c0a6d7-09a2-4ab5-9d7e-4b4de60416b6`, profile `web`); assigned from Round 2 onward per `review-loop.md`'s one-stable-second-reviewer rule. This is the first assignment of that reviewer, not a replacement; no verdict is inherited.
Independence: separate reviewer session and context from both the plan-author session (Round-1 planner) and the amendment session (`h3-plan-amender-inline`); the reviewer took no part in authoring the spec, the plan set, or the amendment, and did not adjudicate any decision under review. Round 1 was an advisor consultation; this session inherits only the artifact and the cumulative history.
Model/route: `deepseek-v4.1-flash` through the DSH inline-subagent route; no substitution.
Date: 2026-11-28.
Reviewed identity: plan-set `0a7aee75484859632e416acc295b0f67791babfc9acf5e6f8c7c55f44ee1cb33`, reproduced by this reviewer with `python -m callagent_server.workflow.artifact_hash --plan-set <abs plan_index.json> --project-root <abs worktree> --json` (exit 0, `schema_version` 2, 8 rows). Spec `CA-01-specs.md` `sha256:90eb0aeef9fd688f4c26a63d38edc21251f6f5dc14bd0b89bafdde2c27b9e864` reproduced with `Get-FileHash -Algorithm SHA256`; it is unchanged, so the approval of the spec still binds. Source revision: worktree HEAD `b8d23a4701d46ce6a0bbcae3cd4d900aa5d1ad3d`, clean apart from the untracked `.harness/` tree; product sources are identical to pin `b1ddb52`.

### Plan: CA-01-h3-prompt-enhancement

**Reviewed:** `CA-01-h3-prompt-enhancement` against `.harness/Tasks/iterations/ca-01-h3-prompt-enhancement/specs/CA-01-specs.md`
**Reviewer:** stable inline second reviewer (`h3-plan-reviewer`), review criteria from `Skills/review/references/plan-review.md`

#### Plan assessment

The amendment is substantive and mostly successful. The record/identity/coverage model now closes F01 coherently: `Proposal.components` persists five sha256 digests (`COMPONENT_KEYS = ("brief","system_prompt","model","clips","refresh")`), `component_digests(...)`, `record_comparison_inputs(proposal)` and `approval_change_categories(previous, current)` compare digests only and return the closed vocabulary in a fixed order, and step 05 builds the previous side from the record (`pe.record_comparison_inputs(record)`) and the current side from recomputed digests. The stale categories are therefore derivable from the record alone, `read_proposal` refuses a record with a missing/malformed `components` map, `write_proposal` persists it, and `merge_coverage` carries it. Steps 01, 03 and 05 agree on that vocabulary (`enhancement_change_categories` payload key, `CHANGE_UNKNOWN` fallback); no step invents a sixth member.

F03/F04/F05/F06/F07/F08/F11-F18 are resolved and the submitted evidence matches source (details below). The remaining blockers are concentrated in one place — the new `_extend_enhanced` seam and its single call site — plus one oracle-ordering contradiction in step 06 and one missing preservation oracle for a rewritten audio-plan function. All are locally fixable; none needs a user decision, and none reopens a closed material outcome without new evidence.

#### Fix verification (material outcome, verified against source @ b8d23a4)

| finding | verified outcome | evidence |
|---|---|---|
| F01 | **Resolved.** Categories are derivable from the persisted record; record carries digests only. Step 01 test 4 asserts the tuple from the round-tripped record and that the record bytes contain none of the fixture's raw strings; step 05 tests 9/10 assert `("brief",)`, `("system prompt",)`, `("model",)`, `("clips/references",)` against a prepared record. `record_comparison_inputs` supplies `eligible`, and the "newly eligible" member is reachable because the previous side carries `covered`. | step 01 lines 52-60, 79-88, 106-122, 178-190; step 05 lines 94-112, 336-344 |
| F02 | **Still open (see F02 below).** The orchestrator, its single guarded call site, the Off guard and the spy-based oracles exist, but the declared seam cannot carry the renderer's required inputs. | step 05 lines 147-201, 229-256; `ref2va_independent.py:630-665` |
| F03 | **Resolved.** `render_provenance=(current_provenance if enhancement_active else None)`; `None` writes neither the marker nor the provenance fields; test 17 asserts `None` on every Off path including a rendered clip. | step 04 lines 19-29, 117-120, 254-256; `ref2va_independent.py:258-321` |
| F04 | **Resolved.** Validated branch returns before any resolution (`ref2va_independent.py:834-845`); `needs_provenance` is False only for Off + unmarked, and that cell keeps `:847-873` verbatim; clip-local identities prefer the descriptor content `id` and decode only when absent; warnings move to the render path; tests 5/8/19 encode the three outcomes. | step 04 lines 52-115, 204-214, 260-262; `extender.py:1130-1149`, `:1306-1314` |
| F05 | **Resolved.** The fake package now registers `<pkg>`, `<pkg>.extender` and `<pkg>.motion_context_disk` before loading the real module as `<pkg>.ref2va_independent`; `motion_context_disk.py:35-37` is never imported because names are injected. I checked the fake's `e.*` inventory against every `e.<name>` reachable from `run()` and `_stable_standalone_audio_clip_plan` (`ref2va_independent.py:573-1324`): all 37 names, the three constants and the Clip-0 trio are listed; the five `d.*` names match exactly (`_load_manifest_from_paths` `:827`, `_write_json_atomic` `:766`/`:792`/`:1196`, `clear_full_batch_interrupt` `:771`, `full_batch_interrupt_requested` `:820`/`:1146`, `_cache_size_mb` `:1262`); `ref2va_independent.py:11-17` is stdlib-only. | step 04 lines 139-191 |
| F06 | **Resolved; the oracles are behaviour-level.** (a) test 10 (sampler/drop/hard-skip in Off audio-only replacement); (b) test 19 evaluates the real `INPUT_TYPES` and pins `required` exactly plus the pre-change `optional` prefix, which is exactly what "socket positions" means, not a shape proxy; (c) test 15 compares the real `_prepare_shared_refs`/`_prepare_standalone_audio_refs`/`_make_ref2va_conditioning` records two-way with the resolver output that step 05 builds the request from; (d) test 13 compares `independent_audio_offsets` dict-equal to an Off run; (e) test 14; (f) test 12. `extender.py:2428-2430`, `:2131` and `:5379-5385` match the cited anchors. | step 04 lines 221-262; step 05 lines 379-391 |
| F07 | **Resolved.** `SlotAssignment.soundtrack_slots` = connected `ref_video_audio_n` whose video is active and not locally overridden; `clip_render_provenance` digests a `"soundtracks"` component; a suppressed soundtrack is excluded; an unavailable participating identity returns `None` and denies reuse. Step 04 resolves from `ref_video_audios[slot-1]` — the same list `_prepare_shared_refs` consumes at `:953`/`:976` (index = slot-1 for a 1-based logical slot). Oracles: step 02 tests 2/7/8, step 04 test 11. | step 02 lines 29-31, 104-115; step 04 lines 72-74; `ref2va_independent.py:779-781` |
| F08 | **Resolved.** `MAX_IMAGES_PER_GENERATION = 9` plus `max_request_images(clip_count) = 9 × max(1, clip_count)`; no `MAX_IMAGES`; the per-clip nine-slot limit stays in the renderer accounting. Test 4 accepts the 10-distinct-image three-clip scene and refuses 28. | step 03 lines 26-33, 66-67, 141-147 |
| F09 | **Resolved as stated** (`async` + `await` + unconditional `finally` clear; test 6 covers resolved-false, reject, sync throw, absent), **but its interaction with `afterQueued` is a new blocker (F22).** | step 06 lines 41-52, 180-185 |
| F10 | **Resolved as stated** (`request_required(verdict) = bool(verdict["requested_ids"])`; empty eligible → no call, never `kind: "error"`; step 01 test 5, step 05 test 17), **but its step-05 trigger is a new blocker (F21).** | step 01 lines 120-122, 191-199; step 05 lines 98-104, 365-370 |
| F11 | **Resolved.** `paintEnhancementRegion(node, runtime)` is module-level, called from `render()` and `applyEnhancementPayload`, and is unstubbed by the harness; test 1 asserts the eight states with `render` stubbed. | step 06 lines 28-38, 86-96, 155-163 |
| F12 | **Resolved.** `(ref2va_independent.cache_state(owner) or {}).get("manifest") or {}` matches `cache_state`'s wrapper (`ref2va_independent.py:520-543`). | step 05 lines 158-163 |
| F13 | **Resolved.** `readonly_audio_plan` returns `pin_audio_plan`'s exact `(out, pins, changed)` (`ref2va_independent.py:602-628`), so test 6's `changed=True` matches the signature. | step 02 lines 66-81 |
| F14 | **Resolved.** No `clear_proposal`; step 01 states the reason, matching the spec's kept bounded record. | step 01 lines 143-146 |
| F15 | **Resolved (declaration only).** Step 05 item 12 states the unmet SHOULD, its rationale and the met binding minimum; step 07 discloses it in `CHANGES.md`. `check_lazy_status` is unchanged (`extender.py:5407-5431`). | step 05 lines 271-280; step 07 lines 80-84 |
| F16 | **Resolved in substance.** One failure-shape table (raise vs silent); step 03's `accounting_check` wording matches. F27 is a residual wording over-claim, not a second policy. | step 05 lines 130-145; step 03 lines 96-100 |
| F17 | **Resolved.** `LICENSE.txt` → `LICENSE`; the repository has `LICENSE` (and `pyproject.toml`'s stale `license = { file = "LICENSE.txt" }` is outside this iteration's write surface). | step 07 lines 60-61; repository listing |
| F18 | **Resolved.** Memoized per run by `(slot, id(value))` plus the clip-local descriptor id; the shared lists are built once (`ref2va_independent.py:776-781`). | step 04 lines 83-85 |
| F19 | **Closed — no-change accepted.** The compile/syntax check is a workflow-owned Stage-5.5/Stage-7 receipt (the spec's Non-Overridable Test-Health Gate delegates it), the plan already binds the brokered lanes and unit companion records, and no plan step needs a second gate surface. Nothing in the plan set actually needs F19; the disposition is acceptable and is recorded here as an orchestrator receipt obligation (`python -m py_compile …`, `node --check web/extender.js`). | step 07 lines 108-114; plan_index Run Commands |

#### Composition oracle check

Producer: `_extend_enhanced` enabled branch (`extender.py:6081-6199` call site, step 05) and `_resolve_enhancement_execution` (step 05) → Consumer: `ref2va_independent.run()` render loop (`ref2va_independent.py:630-1152`) and the segment-descriptor manifest (`store_segment`, `ref2va_independent.py:258-359`). Boundary: the proposal record (step 01), one provider HTTPS request (step 03), the render-entry handoff (`applied_prompts`, `enhancement_active`, `resolved_refs`), and per-clip provenance on the descriptors. Permitted external-boundary fakes: step 03/05 one recording transport; step 04 the `<pkg>.extender` + `<pkg>.motion_context_disk` host adapter (two names for one boundary); step 06 synthetic `onExecuted` payloads. Mandatory assertions now exist at decision level (step 05 tests 1-20) and descriptor level (step 04 tests 1-19), and the request↔sampler agreement is now asserted two-way (step 04 test 15). **The composition is still not closed end-to-end: the producer cannot construct the consumer call (F02), and the call site does not resolve as written (F20).** Test type: unit plus bounded integration at one fake boundary per suite.

#### Parallel-safety (BLOCKING check) — PASS (unchanged)

File → steps map from `touches`: `prompt_enhancement.py`→[01,03]; `tests/test_prompt_enhancement.py`→[01,03]; `ref2va_independent.py`→[02,04]; `tests/test_prompt_enhancement_render.py`→[02,04]; `extender.py`→[05]; `tests/test_prompt_enhancement_flow.py`→[05]; `web/extender.js`→[06]; `tests/prompt-enhancement.test.mjs`→[06]; `README.md`→[07]; `CHANGES.md`→[07]. Waves: W1 {01,02} disjoint; W2 {03 dep 01, 04 dep 02}; W3 {05 dep 01-04}; W4 {06 dep 05}; W5 {07 dep 05,06}. Every multi-step file is serialized by an explicit `depends_on`; `touches` and the "Files to Create/Modify" tables agree in both directions for all seven steps. **No collision.** Phase A after the amendment: `python -m callagent_server.workflow.plan_ownership --plan-ownership <abs plan_index.json> --phase a --json` → `[]`, exit 0 (six declared groups, each with exactly one touch-backed write owner; step 07 declares none).

#### Spec conformance — verification additions (@ b8d23a4)

- **P-spec-01** — `_normalize_external_prompt_pack` `:6134` precedes `_sync_clips_from_prompt_pack` `:6135-6141`, `_final_decode_profile_from_prompt` `:6146` and both dispatches `:6148`/`:6179`; the amended call site sits between `:6134` and `:6135`, so the ordering claim holds. ✅
- **P-spec-08 / F06(d,e)** — single connected ref always used, several refs use tags else the first connected slot (`extender.py:2134-2182`), offsets pinned per clip id (`ref2va_independent.py:573-628`), persisted only at `:788-792`. ✅
- **P-spec-09** — `MAX_MIXED_REF_ITEMS = 12` (`extender.py:119`), `_reference_count` `:1288-1289`, in-loop check `ref2va_independent.py:935-941`; the amended `assert_clip_media_limit` message is byte-identical to `:939-940`. ✅
- **P-spec-12** — computed reuse `:847-873` precedes `_prepare_standalone_audio_refs` `:1009-1018`, which consumes `selected_ref_audios`; `full_audio_slots=local_audio_slots` at `:1015`. ✅
- **AC1 socket positions / F06(b)** — `INPUT_TYPES` `:5151-5392`, `optional` ends with `continue_existing_video` (`:5379-5385`), `RETURN_TYPES` has six entries (`:5394-5402`), `run_mode` default `clip_by_clip` (`:5167`), `hidden` is `{unique_id, prompt}` (`:5391`). Appending six keys at the end of `optional` keeps every pre-existing index. ✅
- **AC1 no-call / blocker** — `_ExecutionBlocker` guarded import mirrors the installed host (`comfy_execution/graph_utils.py`); `_capture_full_batch_project` returns early when `result["result"][0]` is not a dict (`:5069-5071`), so a blocker tuple passes through. ✅
- **AC3 seed pin** — one `store_segment(...)` call site with `generation_seed=cfg["seed"]` (`ref2va_independent.py:1103-1115`); `tests/test_project_seeds.py:48-54` counts exactly that. Adding `render_provenance=` does not disturb it. ✅
- **AC6 privacy** — the request builder transmits only system/brief/manifest/images; audio identities stay renderer-local (`extender.py:1130-1156`, `ref2va_independent.py:913-932`). ✅
- **Off compatibility** — `store_segment` descriptor is rebuilt per sample, so `render_provenance=None` leaves no marker; `sync_manifest` (`:29-73`) and `compact_cache` (`:77-155`) copy descriptors and pop only `first_source`/`previous_clip_id`/`previous_frame_signature`/`decoded_mp4_blob`/`latent_end`, so provenance survives the production cache-maintenance paths. ✅

AC → step map (set level): AC1 → 04, 05 (**F02, F20, F22, F23**); AC2 → 02, 03, 05 (plan-level oracles present; end-to-end still gated by F02/F20); AC3 → 01, 02, 04, 05 (**F21, F22, F23**); AC4 → 01, 05, 06 (**F21, F22**); AC5 → 06 (covered; test 1-11); AC6 → 03, 05, 06 (covered). Non-goals respected: no second reference editor, no client-side provider call, no core ComfyUI edit, no sketch work (N6 deferred).

#### Gate selectors and test ownership — PASS (faithful, collision-free)

Python lane matches the policy template (`-m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal`, `--confcutdir tests -p no:cacheprovider`, `PYTHONUTF8=1`); the VerySlow lane is governed-empty because no new test is `veryslow`, and the plan says so. `pyproject.toml` has no `[tool.pytest.ini_options]` and no test carries `doc_contract` (verified by grep over `pyproject.toml` and `tests/`), so step 07's governed empty doc-contract-lane statement is the correct receipt rather than a fabricated pass. JS lane lists all seven files — the six tracked `tests/*.test.mjs` plus the new one (inventory confirmed). No test is retired, weakened, skipped or quarantined; no `conftest.py` or marker registration is added. New tests land in the owning step's already-declared file, and phase A stays `[]`.

#### Test economy: NEEDS REVISION

The matrices are proportionate and deterministic (no clock, sleep, network, GPU; `tmp_path`-scoped I/O; recording transports and one render spy). Two economy defects: (a) **missing scenario** — the rewritten `_stable_standalone_audio_clip_plan` has no legacy-parity oracle (F23), and nothing observes the persisted record after a reuse pass (F21); (b) **missing readback** — F21's corruption is invisible to tests 4/17 because they assert only the returned payload. No duplicate, over-specified, nondeterministic or tautological tests were found in the amended set.

#### Issues Found

1. **F02 — `_extend_enhanced`'s declared seam cannot construct the renderer call.** (carried, still open)
   - Evidence: the seam is declared at step 05 lines 150-153 and invoked at lines 241-255. `ref2va_independent.run()` is keyword-only and requires 25 arguments (`ref2va_independent.py:630-665`). Of those, 15 are neither received by `_extend_enhanced` nor derivable from `kwargs`: `model`, `clip`, `vae`, `width`, `height`, `ref_image_size`, `steps`, `sampler_name`, `scheduler`, `denoise`, `resolution_mode`, `megapixels`, `export_profile`, `context_length`, `audio_context_length` — they are named parameters of `extend()` (`extender.py:6081-6111`) and therefore never appear in `kwargs` (`**kwargs` receives only the unnamed inputs: `audio_vae`, `ref_audio*`, `ref_video*`, `sigmas`, `continue_existing_video`). `_extend_enhanced`'s `model` parameter is the enhancement model STRING (`enhancement_model`, step 05 item 10), not the H3 `MODEL`. `export_profile` is additionally unreachable because the enabled branch returns before `_final_decode_profile_from_prompt(prompt, owner)` (`extender.py:6146`) and the hidden `prompt` input is not passed.
   - **failure_scenario:** an enabled Queue reaches the `render` decision and the orchestrator cannot call `run()` — `TypeError: run() missing 15 required keyword-only arguments` (or a worker silently mutates the declared seam to add them). Every enabled render fails; no planned oracle fails first, because test 11's `renderer` is a spy that accepts any kwargs and test 18's static pin checks only the seven collaborator keyword *names*.
   - **Disposition: fix-needed.** Add the render inputs to `_extend_enhanced` (a `render_inputs: Mapping` is the cheapest shape), pass them at the call site, name `export_profile` as `_final_decode_profile_from_prompt(prompt, owner)`, and have test 11/18 assert the exact `run()` keyword set against `inspect.signature(run)`. **label:** blocking. **operative_surface:** yes.

2. **F20 — the call site evaluates two module names that `extender.py` never binds.** (new)
   - Evidence: step 05 lines 249-250 and the collaborator description at lines 160-161 use `motion_context_disk._ensure_cache_root()` and `ref2va_independent.cache_state(owner)`. `extender.py:57-83` imports *names from* `.motion_context_disk` (including `_ensure_cache_root` at `:68`) and `:103-106` imports `cache_owner_id`/`run` *from* `.ref2va_independent`; the module names `motion_context_disk` and `ref2va_independent` are not bound in the module namespace (grep over `extender.py` finds no `from . import motion_context_disk|ref2va_independent`), and they occur as attributes only inside function-local aliases (`:273`, `:395`, `:667-668` in `ref2va_independent.py`, not here).
   - **failure_scenario:** the first enabled Queue raises `NameError: name 'motion_context_disk' is not defined` (and would also for `ref2va_independent`) before the orchestrator runs. Tests 1-17 inject `cache_root`/`manifest`, and test 18 matches keyword names only, so the suite stays green while the feature is dead in enabled modes.
   - **Disposition: fix-needed.** Use the already-imported `_ensure_cache_root()` and import `cache_state as _ref2va_cache_state` (or add the two module imports in item 1) and name them in item 8/11. **label:** blocking. **operative_surface:** yes.

3. **F21 — `request_required(verdict) is False` is used as the empty-eligible trigger and clobbers the record on the ordinary reuse row.** (new; dependent premise of the F10 fix)
   - Evidence: step 05 lines 98-104: "When `pe.request_required(verdict) is False` … Build the empty-entry proposal … write it, and continue on the `reuse` row". `request_required` is `bool(verdict["requested_ids"])` (step 01 lines 120-122) and the `reuse` row returns zero requested ids (step 01 line 116-118, test 5(a)), so the clause fires on every ordinary reuse, not only on an empty eligible set.
   - **failure_scenario:** Prepare (full request, record I1 covering clips 1,3,4) → Prepare again: the verdict is `reuse` with `requested_ids == ()`, so the literal rule writes an empty-entry proposal over I1. The next resolution reads a record that covers no eligible clip → `supplement` requesting all of them → one paid request for prompts the user already paid for, and the approval identity changes. This contradicts AC3 ("A retry/resume with an unchanged base makes no further call") and the spec table's "Same record, same identity". Test 5 would eventually fail on its approval step, but tests 4 and 17 inspect only the returned payload, so the persisted corruption is not observed.
   - **Disposition: fix-needed.** Gate the write on the empty-eligible case explicitly (`verdict["action"] == "full" and not verdict["requested_ids"]`, or `not eligible`), and add a readback assertion that a reuse pass leaves the on-disk record byte-identical. **label:** blocking. **operative_surface:** yes.

4. **F22 — the unconditional `finally` clear races `afterQueued`'s review-only classification.** (new; dependent premise of the F09 fix)
   - Evidence: `enhancementIsReviewOnlyPrepare(runtime)` is "mode is `review_first` and no pending approval" (step 06 lines 26-27) and the only declared pending-approval state is the `enhancement_approval` widget value, which `submitEnhancementApproval`'s `finally` blanks (lines 41-52). The plan also states the `afterQueued` clear is "a belt-and-braces no-op because `submitEnhancementApproval`'s `finally` already cleared it" (lines 105-108) — i.e. `afterQueued` runs after the clear. In that order an approved submission is classified `reviewOnly`, so the `advanceSeedAfterGenerate` loop is skipped (lines 102-104) and the status becomes `preparing` instead of `generating` (lines 109-110).
   - **failure_scenario:** an Approve-and-generate submission stops advancing the non-validated clips' seeds — violating AC3 in step 06 ("an approved or Automatic submission keeps today's seed behavior exactly") — and shows `preparing` for a job that is generating. Test 5 asserts both "the widget is blank immediately after the awaited resolution, before any `afterQueued` runs" and "Seeds do advance for this submission", which cannot both hold under the declared helper: if `afterQueued` runs after the clear, seeds are skipped; if it runs before, the test's own timing sentence is wrong.
   - **Disposition: fix-needed.** Carry the submission intent in `runtime` (set `runtime.enhancement.submission = "approve"` before `queuePrompt`, consume and clear it in `afterQueued`) instead of reading the cleared widget, and state the harness order used by test 5. **label:** blocking. **operative_surface:** yes.

5. **F23 — the rewritten `_stable_standalone_audio_clip_plan` has no legacy-parity oracle.** (new; produced by the F13 extraction)
   - Evidence: step 02 item 7 rewrites `_stable_standalone_audio_clip_plan` (`ref2va_independent.py:573-628`) as `pin_audio_plan(...)` + its existing return shape and claims "byte-identical behaviour, including the `changed` flag semantics used at `:788-792`"; its AC3 repeats the claim. Test 6 drives `pin_audio_plan`/`readonly_audio_plan`, not the rewritten wrapper, and step 04's Off-vs-enabled comparisons (tests 13/14) run the rewritten function on both sides, so a systematic divergence is invisible.
   - **failure_scenario:** a pinning/trimming divergence (stale-pin trimming, missing-pin insertion order, or the `changed` flag) silently re-pins or shifts `independent_audio_offsets` on every render — including Off — so legacy projects condition on different audio slices, while every planned test stays green. The spec's "Off … does not change legacy rendering" hard constraint would be violated without an oracle.
   - **Disposition: fix-needed.** Add one parity test that pins a recorded pre-change expectation table (clips + ref_audios + manifest → plan, pins, `changed`) with literal values not derived from the implementation, plus `changed is False` for an already-pinned manifest. **label:** blocking. **operative_surface:** yes.

6. **F24 — the `resolved_refs` path leaves two names unbound in `run()`.** (new, non-blocking)
   - Evidence: step 04 item 3 skips `_parse_refs_json` and `_sync_refs_from_ref_pack` when `resolved_refs` is not None, but `ref_pack_imported_slots`/`ref_pack_skipped_slots` are assigned only by the sync call and are read at `ref2va_independent.py:681` and `:1244-1247` (status text). `external_ref_pack` is assigned by a separate line (`:676`) and stays defined.
   - **failure_scenario:** a literal edit that removes the sync block raises `UnboundLocalError` on the first enabled render. **Disposition: fix-needed.** State `ref_pack_imported_slots, ref_pack_skipped_slots = [], []` (and keep `external_ref_pack = e._normalize_external_ref_pack(ref_pack)`) on the resolved-refs path. **label:** non-blocking.

7. **F25 — `SlotAssignment` has two declared access forms.** (new, non-blocking)
   - Evidence: step 02 item 2 allows "a `dict` is acceptable if the dataclass import is avoided", but step 04 consumes attributes (`assignment.audio_slots` line 63, `assignment.soundtrack_slots` line 72, `local_audio_slots` line 113) and step 02's accounting returns a plain dict keyed `"mixed"`.
   - **failure_scenario:** a step-02 worker that chooses the dict form makes step 04's attribute access raise `AttributeError`, forcing step 04 to rewrite step 02's interface. **Disposition: fix-needed.** Pin the dataclass form (attribute access is the declared consumption) or spell both forms. **label:** non-blocking.

8. **F26 — the shared-video content signature is described but not named.** (new, non-blocking)
   - Evidence: step 02 item 10 describes the "versioned structural + sampled-content signature (shape, dtype, frame count, sha256 of frames 0, middle, last)" inside `clip_render_provenance`, but no function is declared; step 04 item 5 says to use "the step-02 structural + sampled-frame signature" and step 04 test 11 relies on it for "identical frames".
   - **failure_scenario:** step 04 must either add an unnamed helper to step 02's file or duplicate the rule, and step 02's unit `covers` cannot claim it. **Disposition: fix-needed.** Declare the helper (e.g. `shared_video_signature(video) -> str | None`) in step 02 and its `covers` list. **label:** non-blocking.

9. **F27 — "Only `pe.EnhancementError` subclasses ever reach `execution_error`" is over-claimed.** (new, non-blocking)
   - Evidence: step 05 item 7's sentence (lines 143-145) conflicts with the post-validation accounting closure: `ref2va_independent.assert_clip_media_limit` raises `ValueError` (`ref2va_independent.py:937-941`) and step 03 states `validate_entries` does not convert it ("it propagates", lines 96-100), so the raw `ValueError` reaches ComfyUI's `execution_error`.
   - **failure_scenario:** none material (the user-visible outcome is the same `execution_error` with the renderer's message), but the declared invariant is false and step 05 test 13 only injects `PreflightError`. **Disposition: fix-needed.** Wrap the callback's `ValueError` in `pe.PreflightError` inside the `accounting_check` closure (as `_enhancement_preflight` already does) or scope the sentence to "the raise classes in this table". **label:** non-blocking.

10. **F28 — `extend()`'s parameter placement is stated two ways.** (new, non-blocking)
    - Evidence: step 05 item 11 says the six parameters are added "after `refine_denoise=0.30`" (`extender.py:6102-6107`), which inserts them between `refine_denoise` and `prompt_pack`/`ref_pack`/`unique_id`/`prompt`; the Test Lifecycle "Preserves" row says they are "appended" and that "every existing parameter and default at `extender.py:6081-6111` stays identical". No positional caller of `MiniMaxH3Extender.extend` exists (grep over `tests/`, `*.py`, `web/`), so the runtime risk is low.
    - **failure_scenario:** textual ambiguity only; a worker could shift `prompt_pack`/`ref_pack` positional slots while the plan claims the interface is unchanged. **Disposition: fix-needed.** Name one placement — appending after `prompt`, before `**kwargs`, satisfies both statements. **label:** non-blocking.

#### Risks

- **Medium — request size versus image payload.** `MAX_REQUEST_BYTES = 24 MB` bounds the request while references are stored as PNG; base64 inflation plus a few high-resolution references can still refuse an ordinary scene. The refusal is spec-consistent and readable, but the plan does not state the image-encoding policy (unchanged from Round 1; not a blocker).
- **Low — host ordering of `afterQueued`.** Round 1 recorded the host's queue/afterQueued semantics as a non-claim; F22 makes that ordering material, which is why the fix must not depend on it.
- **Low — sampled shared-video signature.** First/middle/last frame sampling can miss a mid-sequence edit; disclosed in `CHANGES.md` by step 07 and accepted as a documented limitation.
- **Low — `pairwise` F21/F22 coupling.** Both fixes touch the same step-05/06 files, so they must land in one amendment to keep the wave map intact.

#### Recommendation

**Revise.** One bounded amendment to steps 05, 06 and 02 resolves F02 (render inputs), F20 (bound names), F21 (empty-eligible gate + record readback), F22 (submission-intent flag) and F23 (audio-plan parity oracle); F24-F28 ride the same edit. No user decision is needed and no spec decision is reopened. Re-review should verify: (a) the `run()` keyword set is constructible from the seam and asserted against `inspect.signature(run)`; (b) the two production expressions resolve in `extender.py`; (c) a reuse pass leaves the record byte-identical; (d) an approved submission still advances seeds and shows `generating`; (e) the audio-plan parity table exists. Note for the orchestrator: F02 now carries verified fix-attempt count **1**; a second unsuccessful substantive fix for the same blocker stops the loop until the user records a resolution, and dispatching Round 3 on this artifact requires the Trajectory Check per `review-loop.md`.

#### Certification scope

- `certification_scope`: this review covers plan-set identity `0a7aee75…1cb33` against spec `90eb0aee…864` at worktree `b8d23a4` (product files identical to `b1ddb52`). It certifies: plan-index schema validity; acyclic, file-disjoint waves; two-way `touches`↔table agreement; phase-A ownership `[]` (exit 0); the F01 record/digest/coverage model's internal consistency across steps 01/03/05; the F03-F18 fix outcomes as verified above; and every `path:line` premise cited in this round, source-verified at `b8d23a4`: P-spec-01, P-spec-02, P-spec-04, P-spec-08, P-spec-09, P-spec-12, plus the `INPUT_TYPES`/`RETURN_TYPES`/`check_lazy_status`/`_capture_full_batch_project`/`store_segment`/`sync_manifest`/`compact_cache`/`cache_state`/`_stable_standalone_audio_clip_plan`/media-decoder/frontend anchors listed above. The four blocking findings are each stated with a concrete failure scenario and a minimal fix.
- `explicit_non_claims`: P-spec-05, P-spec-06, P-spec-07, P-spec-10 and P-spec-11 were not re-verified this round (installed-host / graph evidence, or unchanged external configuration); the installed ComfyUI `app.queuePrompt`/`afterQueued` resolution order was not inspected — F22 is raised precisely because the plan may not depend on it; no test, gate, provider, ComfyUI queue, browser, GPU render or script was run (gate receipts are the orchestrator's); no claim about implemented code, runtime behaviour or test health; a green phase A is declaration reconciliation, not coverage proof; the Klint/`doc_contract` lane is empty by inspection, not by execution.
- `independence_basis`: separate reviewer session and context from the plan author and the amendment author; the reviewer did not participate in the decisions under review and inherits no prior verdict.
- model/route/substitution: `deepseek-v4.1-flash` via DSH inline subagent; no substitution.

### Set-level verdict

NEEDS-REVISION. Four blocking findings, each with a concrete failure scenario:
- **F02 (carried, count 1):** the orchestrator seam cannot construct `run()` — 15 required keyword-only arguments (`model`, `clip`, `vae`, `width`, `height`, `ref_image_size`, `steps`, `sampler_name`, `scheduler`, `denoise`, `resolution_mode`, `megapixels`, `export_profile`, `context_length`, `audio_context_length`) are not in its declared values, so every enabled render fails with `TypeError` and no planned oracle notices.
- **F20:** the call-site expressions `motion_context_disk._ensure_cache_root()` and `ref2va_independent.cache_state(owner)` name unbound modules — `NameError` on the first enabled Queue, green suite.
- **F21:** `request_required(verdict) is False` also matches the ordinary `reuse` row, so the F10 fix writes an empty-entry proposal over the cached record and a later Queue re-bills already-covered clips, contradicting AC3 and the spec's "Same record, same identity".
- **F22:** the unconditional `finally` clear makes `afterQueued` classify an approved submission as review-only, so approved submissions stop advancing seeds (AC3) and show `preparing`; test 5's two assertions cannot both hold as written.
- **F23:** the rewritten `_stable_standalone_audio_clip_plan` has no legacy-parity oracle, so an Off audio-offset regression would ship green.

F01, F03-F18 are resolved and F19's no-change disposition is accepted. There is no same-wave collision, no spec decision is disputed, and no user decision is needed.

### Finding Continuity

| id | material_signature | severity | blocking label | failure scenario | status | verified fix-attempt count |
|---|---|---|---|---|---|---|
| F01 | Stale change categories cannot be derived: the record stores no per-component inputs | important | blocking | Stale payload is always "inputs changed"; tests 9/10 and AC4 categories fail | resolved (verified) | 0 |
| F02 | `extend()` gate order, Prepare blocking and render handoff kwargs are untested; the composed fixture stops at the decision dict | important | blocking | Omitting `enhancement_active=True`, or a misplaced gate, passes all tests; generated prompts are silently unapplied | open — the orchestrator/seam/oracles now exist, but the seam cannot supply 15 required `run()` arguments (`model`, `clip`, `vae`, `width`, `height`, `ref_image_size`, `steps`, `sampler_name`, `scheduler`, `denoise`, `resolution_mode`, `megapixels`, `export_profile`, `context_length`, `audio_context_length`), so the handoff is not executable and no oracle sees it | 1 |
| F03 | Off path records the `enhanced` marker and provenance | important | blocking | Off-rendered clip is later dropped and re-rendered on an unrelated edit; legacy Off behaviour changes | resolved (verified) | 0 |
| F04 | Provenance resolution and decoding run before the Validated skip and on Off legacy clips | important | blocking | Validated clip with a missing local audio file now fails the Off run | resolved (verified) | 0 |
| F05 | Step-04 harness omits `motion_context_disk` and package-relative loading | important | blocking | run()-level tests raise ImportError or import torch | resolved (verified) | 0 |
| F06 | AC sub-cases unowned: AC1 Off audio-only and Extender socket prefix; AC2 sampler descriptors, card Audio 2 with byte-identical offsets, single audio; AC3 unused/shadowed audio | important | blocking | These behaviours can regress while every planned test stays green | resolved (verified) | 0 |
| F07 | Reference-video soundtrack is excluded from render provenance | important | blocking | Soundtrack swap with identical frames reuses a stale checkpoint | resolved (verified) | 0 |
| F08 | Request image cap of 9 total instead of 9 per generation | important | blocking | Valid 3-clip scene with 10 distinct images is refused in enabled modes | resolved (verified) | 0 |
| F09 | Approval widget is not cleared on a rejected or false async submission | important | blocking | Next ordinary Queue carries the approval; a saved graph persists it | resolved as stated (verified); its `finally`/`afterQueued` interaction is F22 | 0 |
| F10 | Empty eligible set leads to a full request with zero ids | important | blocking | All-Validated Automatic re-export makes a paid call, errors and does not export | resolved as stated (verified); its step-05 trigger is F21 | 0 |
| F11 | Region repaint sits inside the stubbed `render()` | nit | non-blocking | — | resolved (verified) | 0 |
| F12 | `cache_state` wrapper mis-cited as the manifest | nit | non-blocking | — | resolved (verified) | 0 |
| F13 | `readonly_audio_plan` return shape conflicts with its test | nit | non-blocking | — | resolved (verified); the wrapper rewrite it introduced is F23 | 0 |
| F14 | `clear_proposal` has no caller; Off bookkeeping conflicts with the spec | nit | non-blocking | — | resolved (verified) | 0 |
| F15 | Undeclared soft-constraint deviation: model loads on Prepare | nit | non-blocking | — | resolved (declaration verified) | 0 |
| F16 | Raise vs silent-error policy is inconsistent | nit | non-blocking | — | resolved (verified); residual wording is F27 | 0 |
| F17 | `LICENSE.txt` should be `LICENSE` | nit | non-blocking | — | resolved (verified) | 0 |
| F18 | Repeated per-clip waveform hashing | nit | non-blocking | — | resolved (verified) | 0 |
| F19 | Compile/syntax gate not named explicitly | nit | non-blocking | — | closed — no-change accepted (workflow receipt) | 0 |
| F20 | The `extend()` call site names `motion_context_disk` and `ref2va_independent`, which `extender.py` never binds as modules | important | blocking | First enabled Queue raises `NameError` before the orchestrator runs; injected-seam tests and the keyword-name pin stay green | open | 0 |
| F21 | `request_required(verdict) is False` also matches the ordinary `reuse` row, so the empty-eligible rule writes an empty-entry record | important | blocking | Second Prepare writes `entries=()` over the cached proposal; a later Queue makes a supplemental paid request for already-covered clips and the identity changes (AC3, spec reuse row) | open | 0 |
| F22 | The unconditional `finally` clear races `afterQueued`'s widget-based review-only classification | important | blocking | An approved submission is classified `reviewOnly`: seeds are not advanced (AC3 seed behaviour) and the status shows `preparing`; test 5's timing and seed assertions cannot both hold | open | 0 |
| F23 | The rewritten `_stable_standalone_audio_clip_plan` has no legacy-parity oracle | important | blocking | A pin/trim divergence shifts or re-pins `independent_audio_offsets` on every Off render, changing legacy audio conditioning; every planned test stays green | open | 0 |
| F24 | On the `resolved_refs` path the import-slot lists are not assigned but are read later in `run()` | nit | non-blocking | A literal edit raises `UnboundLocalError` at `ref2va_independent.py:1244` on the enabled render | open | 0 |
| F25 | `SlotAssignment` is declared as dataclass-or-dict while consumers use attribute access | nit | non-blocking | A dict-form implementation makes step 04's `assignment.audio_slots`/`soundtrack_slots` raise `AttributeError` | open | 0 |
| F26 | The shared-video structural+sampled signature has no named helper although step 04 must call it | nit | non-blocking | Step 04 duplicates or invents an unnamed helper in step 02's file; step 02's unit claims cannot cover it | open | 0 |
| F27 | "Only `EnhancementError` subclasses reach `execution_error`" ignores the raw `ValueError` from the accounting callback | nit | non-blocking | The declared invariant is false (same user-visible outcome), and no test exercises the raw-`ValueError` callback class | open | 0 |
| F28 | `extend()`'s six parameters are placed "after `refine_denoise`" in one place and "appended" in another | nit | non-blocking | A worker may shift `prompt_pack`/`ref_pack` positional slots while the plan claims the interface is unchanged | open | 0 |

Critical-path check: yes — the four blockers are exactly the defects that would otherwise surface as a `TypeError`/`NameError`, a corrupt proposal record, or a silent Off audio-offset change during execution, and the cheapest way through is one bounded amendment of the step-05 seam/call site, the step-06 approval ordering, and one step-02 parity test; no re-planning and no re-spec are needed.

## Amendment change/no-change — after Round 2

Author: `h3-plan-amender-inline` — the same persistent inline document amender (role `document_amender`) continuing the session that produced the Round 1 amendment; no fresh amender, no new history. This section is separate from the reviewer's record. It changes no reviewer verdict, finding id, material signature, severity, blocking label, failure scenario, status, or verified fix-attempt count, and it neither approves nor certifies the amendment. Round 1 and the Round 1 amendment section above are closed history and were not edited.

Model/route: `deepseek-v4.1-flash` via the DSH inline subagent; no substitution.
Date: 2026-11-28.

Artifact amended: plan set `.harness/Tasks/iterations/ca-01-h3-prompt-enhancement/plans/CA-01-h3-prompt-enhancement/` (`plan_index.json` plus `CA-step-01` … `CA-step-07`), identity `0a7aee75484859632e416acc295b0f67791babfc9acf5e6f8c7c55f44ee1cb33` → **`d085cf4ebc8cbe7b7b303f2eaea8253653ba542cf73dba0e469e90c3d19455c3`**, reproduced with `python -m callagent_server.workflow.artifact_hash --plan-set <abs plan_index.json> --project-root <abs worktree> --json` (exit 0, `schema_version` 2, 8 rows) after the final edit. The approved spec `CA-01-specs.md` `sha256:90eb0aeef9fd688f4c26a63d38edc21251f6f5dc14bd0b89bafdde2c27b9e864` is unchanged, so the approval still binds. Source revision `b8d23a4701d46ce6a0bbcae3cd4d900aa5d1ad3d`, working tree clean apart from the untracked `.harness/` tree.

| finding | change / no-change | location(s) |
|---|---|---|
| F02 (attempt 2) | **Changed — the seam is now constructible, and both oracles can fail an incomplete call.** `_extend_enhanced` gained a `render_inputs` mapping built at the single `extend()` call site, holding **27** keys named exactly as `run()`'s parameters: **21** are same-named `extend()` parameters copied verbatim (`model` — the H3 `MODEL`, never `enhancement_model` — `clip`, `vae`, `run_mode`, `width`, `height`, `ref_image_size`, `steps`, `sampler_name`, `scheduler`, `denoise`, `resolution_mode`, `megapixels`, `refs_json`, `ref_pack`, `context_length`, `audio_context_length`, `refine_enabled`, `refine_scale`, `refine_steps`, `refine_denoise`), and **6** carry an explicit source: `audio_vae` ← `kwargs.get("audio_vae")` (`:6185`), `export_profile` ← `requested_export_profile` = `_final_decode_profile_from_prompt(prompt, owner)` (`:6146`/`:3224-3259`), `kwargs` ← the raw `**kwargs` bundle, `continue_existing_video` ← `:6120-6125`, `continue_video_resize` ← `:6126`, `sigmas` ← `external_sigmas` (`:6118`). The other **8** are explicit (`owner`, `clips`, `active_prompt_pack_signature=""`, `prompt_pack_imported=False`, `external_prompt_pack=None`, `applied_prompts`, `enhancement_active=True`, `resolved_refs`), so 27 + 8 = 35 = `run()`'s full keyword set. The renderer call is `renderer(extender_instance, owner=…, clips=…, active_prompt_pack_signature="", prompt_pack_imported=False, external_prompt_pack=None, applied_prompts=…, enhancement_active=True, resolved_refs=refs, **render_inputs)`. `export_profile` is reachable because `extend()` now resolves `owner` and `requested_export_profile` **before** the enabled branch (both are side-effect-free: `str(unique_id …)` and a pure read of the hidden `prompt` graph), and step 05 test 18 pins those two assignments as preceding the branch. Oracles: the render spy validates its keyword set against `inspect.signature(ref2va_independent.run)` (raises on any missing default-less keyword or unknown keyword — tests 11/12), and test 18 checks the `render_inputs` dict literal against the same signature **plus** a per-key value-`Name` table for the six exceptions. | `CA-step-05-extender-enabled-orchestration.md` (Objective; item 8 signature/values/collaborators, new "complete renderer mapping" block and handoff code block; item 11 moved lines + call site; tests 11, 12, 18; AC7; `Adds`; unit `covers`); `plan_index.json` step 05 description |
| F20 | **Changed.** The call site and item 8 now use only names `extender.py` actually binds: `_ensure_cache_root()` (already imported at `:68`) and one extension of the existing `from .ref2va_independent import (...)` block at `:103-106` adding `cache_state as _ref2va_cache_state`, `readonly_audio_plan as _ref2va_readonly_audio_plan`, `resolve_clip_slot_assignment as _ref2va_slot_assignment`, `clip_media_accounting as _ref2va_media_accounting`, `preflight_enabled_media as _ref2va_preflight_media`, `assert_clip_media_limit as _ref2va_assert_media_limit`. The same defect was propagated to item-8 steps 4/5/7 (they previously wrote `ref2va_independent.readonly_audio_plan`, `…resolve_clip_slot_assignment`, `…preflight_enabled_media`, `…assert_clip_media_limit`) and to the manifest expression; all are now bound names, matching the file's imported-name style. New oracle: step 05 test 21 walks the AST of `extend()` and `_extend_enhanced`, collects the module's top-level imported names, and asserts that **no** `Attribute` node has an unbound bare-`Name` base — specifically that neither `motion_context_disk` nor `ref2va_independent` appears as one — and that `_ref2va_cache_state` is imported from `.ref2va_independent`. It fails on the pre-amendment text. | `CA-step-05-extender-enabled-orchestration.md` (item 8 bound-names bullet and steps 4/5/7; item 11 call site; test 21; AC8; `Adds`) |
| F21 | **Changed.** The write predicate is now the verdict's action, never the absence of a request: a record is written only when `verdict["action"] in ("full", "supplement")`; the `reuse` row never writes and the on-disk record must stay byte-identical through a reuse pass. `pe.request_required(verdict)` is explicitly scoped to deciding whether to call the provider inside the two provider branches. The empty-eligible case is now its own explicit quote of the rule: `full` **with** `requested_ids == ()` writes the empty-entry proposal bound to the base (zero calls) and continues on the reuse row. Oracles: step 05 test 4 now asserts the record file bytes are byte-identical after a second identical Prepare, and new test 22 is the dedicated regression (reuse → identical bytes + same identity + a third Queue at zero calls + a later un-validate producing exactly **one** supplemental call, which a corrupted record could not). Step 01's `request_required` bullet records that it is not a write predicate. | `CA-step-05-extender-enabled-orchestration.md` (§6 step 2 rewritten, step 4, tests 4 and 22, AC5, `Adds`); `CA-step-01-prompt-enhancement-contract.md` (`request_required` bullet) |
| F22 | **Changed.** The review-only classification no longer reads the cleared widget. `enhancementStateDefaults()` gains `submission: ""`; `submitEnhancementApproval` sets `runtime.enhancement.submission = "approve"` **before** the submission (and resets it on a non-accepted outcome); `afterQueued` reads the intent first, clears it, and classifies `reviewOnly = submission !== "approve" && mode === "review_first"` — the same predicate the server applies (mode + whether *that* submission carried an approval) — skipping seeds only for a plain review-first prepare and setting `generating` for `submission === "approve"` or Automatic. `applyEnhancementPayload` also resets the intent when any payload returns, so a stale intent cannot leak if the host never invokes `afterQueued`. The contradiction is resolved by making the order irrelevant, and test 5 now states and exercises **both** host orders (stub-invoked `afterQueued` before the promise resolves, and `afterQueued` after the `await`), asserting seeds advance and the status ends `generating` in each — the plan no longer depends on the unverified host ordering the reviewer recorded as a non-claim. | `CA-step-06-frontend-enhancement-region.md` (defaults; `enhancementIsReviewOnlyPrepare`; `submitEnhancementApproval`; `applyEnhancementPayload`; `afterQueued`; harness note; tests 3, 5, 6; AC3; `Adds`; unit `covers`) |
| F23 | **Changed.** Step 02 now carries a legacy-parity oracle for the rewritten wrapper. The test loads the real module as `<pkg>.ref2va_independent` (with a minimal `<pkg>.extender` fake supplying a fixed `_build_standalone_audio_clip_plan`) and compares the wrapper two-way against (a) a **test-local reference implementation** of the pre-rewrite rule transcribed from `ref2va_independent.py:586-628` (normalize pins → drop non-digit keys and non-matching clip ids → existing pins win over base offsets → missing slots take the base offset and set `changed` → trim slots outside the clip's plan and drop emptied entries → `(out, pins, changed)`), and (b) a **literal expectation table** (six cases A–F: no pins; already pinned; existing pin over a changed base offset; stale-slot trimming; removed-clip pin drop; non-digit key discard) with the expected `pins`, offsets and `changed` written as literals, not derived from the implementation. Rows B/C additionally exercise `run()`'s persistence condition (`:788-792`) as `changed is False` with `offsets == pins`. The step and its AC3 state that this test **fails if the rewrite changes any Off offset, pin or `changed` value**, and the step notes step 04's Off-vs-enabled comparisons run the rewritten wrapper on both sides (so they cannot catch a systematic divergence). | `CA-step-02-ref2va-shared-conditioning-seam.md` (scaffolding; test 10; AC3; `Adds`; `Harness-change`; unit `covers`) |
| F24 | **Changed (nit).** On the `resolved_refs` path, `ref_pack_imported_slots, ref_pack_skipped_slots = [], []` is now declared as the initialisation the sync would have performed, `external_ref_pack` stays unconditional, and step 04 test 1 notes that every enabled case injects `resolved_refs` so the `:681`/`:1244-1247` reads are exercised (`UnboundLocalError` fails there). | `CA-step-04-ref2va-enabled-render-seam.md` (item 3; test 1) |
| F25 | **Changed (nit).** `SlotAssignment` is pinned to `@dataclass(frozen=True)` with attribute access as the declared consumption interface (`dataclasses` is stdlib, so the import-clean rule holds); the "a dict is acceptable" escape is removed. | `CA-step-02-ref2va-shared-conditioning-seam.md` item 2 |
| F26 | **Changed (nit).** `shared_video_signature(video) -> str | None` is now a named helper (step 02 item 14) with its versioned canonical-JSON shape, the `None` rule for unreadable frames, and a dedicated test (step 02 test 11); `clip_render_provenance` invokes it and step 04's `video_identities` reuse it. | `CA-step-02-ref2va-shared-conditioning-seam.md` (item 14; test 11; unit `covers`); `CA-step-04-ref2va-enabled-render-seam.md` item 5 |
| F27 | **Changed (nit).** The over-claim is removed and the invariant made true: item 7 now says only "the raise classes in this table" reach `execution_error`, and the post-validation accounting closure converts the renderer's raw `ValueError` into `pe.PreflightError` (item 8 step 7), with step 05 test 13 adding a raw-`ValueError` callback case that must **raise**, never produce `kind: "error"`. | `CA-step-05-extender-enabled-orchestration.md` (item 7 closing paragraph; item 8 step 7; test 13) |
| F28 | **Changed (nit).** One placement is named: the six parameters are appended **after `prompt=None` and before `**kwargs`** (`:6106-6110`), so every existing parameter, default and positional slot is unchanged (no positional caller exists); item 11 and the `Preserves` row now say the same thing. | `CA-step-05-extender-enabled-orchestration.md` (item 11; AC9; `Preserves`) |

Notes for the re-reviewer, stated so nothing is read as a claim:
- The moved lines (`owner`, `requested_export_profile`) are documented as side-effect-free with their source anchors (`extender.py:3224-3259` for the pure prompt-graph read), and the Off path keeps its values, its `:6135-6141` sync, its `:6143-6144` empty-signature reset and both dispatches in the same order.
- `render_inputs` is deliberately duplicated with the seam's `refs_json`/`ref_pack`/`kwargs` values: the seam uses them for its own ref resolution, the mapping feeds the renderer. This is explicit, not accidental.
- Test numbering grew (step 05 to 22, step 02 to 11, step 04 unchanged in count); the added scenarios live in the owning step's already-declared test file, so `touches`, `depends_on`, the wave map and phase-A ownership are unchanged.

Structural reconciliation: `touches`, `depends_on`, waves, `parallel_safety`, the six declared ownership groups and their single touch-backed write owners are unchanged; no backticked path was added to a `## Test Ownership` `files:` line; step 07 still declares no group. Phase-A validator after the amendment: `python -m callagent_server.workflow.plan_ownership --plan-ownership <abs plan_index.json> --phase a --json` → `[]`, exit 0.

Anchor re-landing (read-only): every `path:line` citation in the amended set — **166** occurrences, including the ones this amendment touched (`extender.py:57-83`, `:68`, `:103-106`, `:6082-6110`, `:6106-6110`, `:6118`, `:6120-6125`, `:6126`, `:6185`, `:3224-3259`; `ref2va_independent.py:584`, `:586-628`, `:681`, `:788-792`, `:775-778`, `:630-665`, `:1244-1247`) — resolves inside the named file and to the intended symbol at `b8d23a4`; the source regions I reasoned from were read in full (`extender.py:28-112`, `:3224-3268`, `:6080-6219`, `:5151-5432`; `ref2va_independent.py:569-628`, `:620-739`, `:740-964`, `:250-360`, `:380-499`, `:512-566`).

Amender non-claims:
- No spec, source, test, sketch or reviewer text was edited; only the plan set and this appended section. No test, gate, provider, ComfyUI queue, browser, GPU or H3 weight was used; no source or test file changed (`git status` shows only the untracked `.harness/` tree).
- Only read-only validators ran: phase-A ownership (`[]`, exit 0) and `artifact_hash`, plus read-only source reads and an AST/anchor script over the plan set.
- No claim that the renderer call *executes* correctly at runtime, that any planned test passes, or that the mapping suffices for some future change to `run()`'s signature; the oracles are specifications for the worker, not executed evidence. No claim of semantic review quality, no approval, no adjudication of any finding — resolution and the fix-attempt counts remain the reviewer's.

## Round 3 — APPROVED-WITH-MINOR — d085cf4ebc8cbe7b7b303f2eaea8253653ba542cf73dba0e469e90c3d19455c3

Reviewer: stable inline second reviewer `h3-plan-reviewer` (address: DSH inline subagent `h3-plan-reviewer` under orchestrator `lead`, session `e8c0a6d7-09a2-4ab5-9d7e-4b4de60416b6`, profile `web`), resumed for Round 3 as the same reviewer — same identity and context, no replacement, no inherited verdict.
Independence: the reviewer is separate from the plan-author, the Round-1 planner and the amendment sessions and took no part in any decision under review; the second amendment is separately attributed in the section above and changed no reviewer row.
Model/route: `deepseek-v4.1-flash` through the DSH inline-subagent route; no substitution.
Date: 2026-11-28.
Reviewed identity: plan-set `d085cf4ebc8cbe7b7b303f2eaea8253653ba542cf73dba0e469e90c3d19455c3`, reproduced by this reviewer with `python -m callagent_server.workflow.artifact_hash --plan-set <abs plan_index.json> --project-root <abs worktree> --json` (exit 0, `schema_version` 2, 8 rows). **Approval is bound to this identity: `approved_hash` = `current_artifact_hash` = `d085cf4ebc8cbe7b7b303f2eaea8253653ba542cf73dba0e469e90c3d19455c3`.** Spec `CA-01-specs.md` `sha256:90eb0aeef9fd688f4c26a63d38edc21251f6f5dc14bd0b89bafdde2c27b9e864` reproduced with `Get-FileHash -Algorithm SHA256`; unchanged, so the spec approval still binds. Source revision worktree HEAD `b8d23a4701d46ce6a0bbcae3cd4d900aa5d1ad3d`, clean apart from the untracked `.harness/` tree; product sources identical to pin `b1ddb52`. Members changed since Round 2 (`0a7aee75…`): step 01, step 02, step 04, step 05, step 06, `plan_index.json`; steps 03 and 07 are byte-identical.

### Plan: CA-01-h3-prompt-enhancement

#### Plan assessment

The second amendment resolves all five Round-2 blockers and all five nits, and I verified each against source rather than against the amendment's claims. The seam now carries a complete `render_inputs` mapping (27 keys) plus the 8 explicit keywords, which is exactly `run()`'s 35 keyword parameters; the call site uses only names `extender.py` already imports; the proposal write predicate is the verdict's action rather than the absence of a request; the review-only classification is a submission-intent flag rather than the cleared widget; and the rewritten audio plan has a real legacy-parity oracle (test-local reference rule plus a six-row literal expectation table I checked case-by-case against `ref2va_independent.py:602-628`).

The only residual is one non-blocking oracle-precision nit (F29): test 21's bound-name collection is described as reading only `Import`/`ImportFrom`, which would false-fail on the module-level assignment `_LOG` that `extend()` already uses, and the static oracle covers only `extend()`/`_extend_enhanced` while items 4–5 still name two helpers by module path. The failure is loud (it fires on unmodified Off code), is confined to the step's own test file, and its correct fix preserves the assertion, so it is tracked rather than blocking.

#### Fix verification (material outcome, verified against source @ b8d23a4)

| finding | verified outcome | evidence |
|---|---|---|
| **F02** | **Resolved (attempt 2).** `run()` declares 25 keyword-only parameters without defaults, 7 with defaults and, after step 04, `applied_prompts`/`enhancement_active`/`resolved_refs` — 35 (`ref2va_independent.py:630-665`). The call-site literal holds exactly the 35 minus the 8 explicit = 27 keys, each named as its `run()` parameter: the 21 same-named `extend()` parameters plus the six sourced ones (`audio_vae` ← `kwargs.get("audio_vae")` as `:6185`; `export_profile` ← `requested_export_profile`; `kwargs`; `continue_existing_video`/`continue_video_resize` ← `:6120-6126`; `sigmas` ← `external_sigmas` `:6118`). `owner` and `requested_export_profile` are moved above the branch; `_final_decode_profile_from_prompt` (`extender.py:3224-3259`) only reads the hidden `prompt` graph and returns a normalized profile, so the move is side-effect-free and the Off path keeps identical values. The renderer call is the 8 explicit keywords plus `**render_inputs` (step 05 lines 260-281), which is constructible from `extend()`'s own parameters. Oracles: test 11/12's spy validates its keyword set against `inspect.signature(ref2va_independent.run)` (missing default-less or unknown keyword → assertion failure), and test 18 checks the literal's key set dynamically against that signature minus the leading positional and the 8 explicit names, pins each of the 21 values as a `Name` equal to its key, pins the six exceptions' expressions, and asserts the moved assignments precede the call. | step 05 lines 164-229, 312-370, 470-481, 502-522; `ref2va_independent.py:630-665`; `extender.py:6081-6111`, `:6102-6110`, `:6118`, `:6120-6126`, `:6142-6146`, `:3224-3259` |
| **F20** | **Resolved (attempt 2).** The call site uses `_ensure_cache_root()` (already imported at `extender.py:68`) and `_ref2va_cache_state(...)`, and the `from .ref2va_independent import (...)` block at `:103-106` is extended with `cache_state`, `readonly_audio_plan`, `resolve_clip_slot_assignment`, `clip_media_accounting`, `preflight_enabled_media` and `assert_clip_media_limit` aliases; items 8 steps 4/5/7 use those aliases. Oracle: test 21 walks `extend()` and `_extend_enhanced`, forbids any `Attribute` whose bare-`Name` base is unbound, specifically forbids `motion_context_disk`/`ref2va_independent` as such a base, and asserts the `_ref2va_cache_state` alias is imported; it fails on the pre-amendment text. A grep over the whole plan set finds no remaining operative `module.attr` expression (only `path:line` citations and prose naming). | step 05 lines 167-197, 342-343, 536-546; `extender.py:57-106` |
| **F21** | **Resolved.** The write predicate is now `verdict["action"] in ("full", "supplement")`; the `reuse` row never writes and the record must stay byte-identical; `request_required` is scoped to "whether to call the provider inside the two provider branches"; the empty-eligible case is explicitly `full` with `requested_ids == ()` → zero calls, empty-entry proposal written, continue on the reuse row. Oracles: test 4 hashes the record bytes across a second identical Prepare; new test 22 walks reuse → identical bytes/identity → a third zero-call Queue → un-validate → exactly one supplemental call (a corrupted record would produce a full re-request). The supplemental path itself is preserved (`merge_coverage(record, entries)` + write). | step 05 lines 100-124, 444-448, 547-553; step 01 lines 120-124 |
| **F22** | **Resolved.** `enhancementStateDefaults()` gains `submission: ""`; `enhancementIsReviewOnlyPrepare` is `submission !== "approve" && mode === "review_first"` (the server's predicate: mode plus whether that submission carried an approval), never the cleared widget; `submitEnhancementApproval` sets the intent before anything, resets it on every non-accepted outcome and leaves it on the accepted path; `afterQueued` reads and immediately clears the intent, skips seeds only for a plain review-first prepare, and sets `generating` for `submission === "approve"` or Automatic; `applyEnhancementPayload` resets the intent so a host that never calls `afterQueued` cannot leak it. The two-order harness (afterQueued inside the stub before resolution, and once after the `await`) is pinned by test 5, with test 3 for the plain prepare and test 6 for the four non-accepted outcomes. | step 06 lines 19-31, 41-62, 110-131, 169-176, 191-212, 259-263 |
| **F23** | **Resolved.** Step 02 test 10 compares the rewritten `_stable_standalone_audio_clip_plan` two-way against a test-local transcription of the pre-rewrite rule and a six-row literal expectation table (A–F). I re-derived each row against `ref2va_independent.py:602-628`: A (no pins → base offset 2.5, `changed=True` via the missing-slot branch), B (already pinned → unchanged, `False`), C (existing pin 9.0 wins over base 2.5, `False`), D (stale slot trimmed, `True`), E (removed-clip pin dropped, `True`), F (non-digit key discarded, `True`) — all correct. Rows B/C additionally exercise `run()`'s persistence condition (`:788-792`) as `changed is False` with `offsets == pins`. A change in trimming, precedence, insertion or the `changed` flag fails this test. | step 02 lines 220-244, 292-295; `ref2va_independent.py:573-628`, `:788-792` |
| **F24** | **Resolved (nit).** The `resolved_refs` path initialises `ref_pack_imported_slots, ref_pack_skipped_slots = [], []`, keeps `external_ref_pack` unconditional, and test 1 notes that every enabled case injects `resolved_refs` so the `:681`/`:1244-1247` reads run (an omitted initialisation fails as `UnboundLocalError`). | step 04 lines 37-45, 200-205 |
| **F25** | **Resolved (nit).** `SlotAssignment` is pinned to `@dataclass(frozen=True)` with attribute access as the declared interface; the dict escape is removed and the reason (step 04/05 attribute consumption) is stated. | step 02 lines 26-33 |
| **F26** | **Resolved (nit).** `shared_video_signature(video) -> str | None` is a named, AST-extractable helper (step 02 item 14) with a versioned shape, the `None` rule and test 11; `clip_render_provenance` invokes it and step 04's `video_identities` reuse it. Step 04 item 5 still calls it "the step-02 structural + sampled-frame signature" rather than by name — benign, since step 02 declares exactly one such helper and lists it in `covers`. | step 02 lines 142-149, 245-248; step 04 line 81 |
| **F27** | **Resolved (nit).** Item 7 now says only "the raise classes in this table" reach `execution_error`; item 8 step 7's accounting closure converts the renderer's raw `ValueError` into `pe.PreflightError`; test 13 adds a raw-`ValueError` callback case that must raise and never produce `kind: "error"`. | step 05 lines 159-162, 253-257, 484-487 |
| **F28** | **Resolved (nit).** One placement is named: appended after `prompt=None`, before `**kwargs` (`extender.py:6106-6110`), with AC9 and the `Preserves` row saying the same thing; no positional caller of `extend()` exists (grep over `tests/`, `*.py`, `web/`). | step 05 lines 312-317, 614-615, 639 |

#### F02 oracle sufficiency (the judgment requested)

Sufficient for the failure class that produced the blocker, with one stated residual.

- **What the oracles can fail on.** (i) *Incompleteness or misnaming of the production mapping*: test 18 computes the expected key set dynamically from `inspect.signature(ref2va_independent.run)` — not a hand-written list — minus the leading positional and the 8 explicit names, so a missing key, an extra key, a misspelled key, or a key that duplicates one of the 8 explicit keywords fails. (ii) *Wrong source for a value*: for the 21 same-named keys the pin requires the value expression to be a `Name` whose id equals the key, so `{"model": enhancement_model}` (my Round-2 example), `{"width": height}`, or `{"sigmas": sigmas}` (which is not bound in `extend()`) all fail; for the six exceptions the exact expressions are pinned (`kwargs.get("audio_vae")`, `requested_export_profile`, `kwargs`, `continue_existing_video`, `continue_video_resize`, `external_sigmas`). (iii) *A seam that drops or renames a forwarded key, or that passes one of the 8 explicit names twice*: test 11/12's spy validates the received keyword set against the same signature and would also fail on a duplicate keyword before the spy is entered. (iv) *A renderer call that omits `enhancement_active=True` or the reviewed entries*: test 11 asserts the literal `True` and entry equality.
- **Residual, not a blocker.** The runtime spy validates the `render_inputs` mapping *the test supplies*, so the link to the production literal is test 18 (static). A semantically wrong value whose expression is exactly `Name(key)` would therefore still pass; in this mapping that class is empty, because every one of the 21 keys is the same-named `extend()` parameter with the intended meaning at `extender.py:6081-6111` (I checked each: `model` is the H3 `MODEL`, not `enhancement_model`; the refine values are the normalized locals the Off dispatch itself passes at `:6197-6198`; `run_mode` is the same raw value passed at `:6180-6199`). The suite also never executes the real `run()`, so the call's *runtime* success is a Stage-6/7 receipt, not a plan claim.

#### Direct answers on F20-F23 (as asked)

- **F20:** the binding is expressed through names the module actually imports (`_ensure_cache_root`, `_ref2va_*` aliases), and the AST oracle fails if the unbound module-attribute form returns. It would *not* fail if a future edit both adds `from . import ref2va_independent` and then writes `ref2va_independent.cache_state(...)` — that form resolves at runtime, so the material concern (NameError) is covered even though AC8's absolute "no such expression" wording would be stricter than the test; recorded in F29.
- **F21:** yes — a reuse pass writes nothing and the record bytes are asserted identical (test 4, test 22), and the supplemental path is intact (`merge_coverage` + write only for `full`/`supplement`).
- **F22:** yes — the classification reads a submission-scoped intent that is set before the queue call and consumed independently of the widget, so both host orders yield seeds-advance/`generating`; the predicate is the server's (mode + this submission's approval), and tests 3/5/6 pin the three cases.
- **F23:** it fails if any Off offset, pin or `changed` value changes (six literal rows plus the two-way reference implementation). It cannot observe a change in the *base plan* (single-connected/first-connected fallback selection) because the parity test supplies a fixed fake base plan — that derivation lives in the unchanged `_build_standalone_audio_clip_plan` (`extender.py:2185-2204`), which step 02 item 7 keeps, so this is a scope boundary of the rewrite, not an oracle defect; it is carried in `explicit_non_claims`.

#### Parallel-safety (BLOCKING check) — PASS (unchanged)

`touches`, `depends_on`, the wave map and the file-contention map are unchanged from Round 2 (`prompt_enhancement.py`→[01,03]; `tests/test_prompt_enhancement.py`→[01,03]; `ref2va_independent.py`→[02,04]; `tests/test_prompt_enhancement_render.py`→[02,04]; `extender.py`→[05]; `tests/test_prompt_enhancement_flow.py`→[05]; `web/extender.js`→[06]; `tests/prompt-enhancement.test.mjs`→[06]; `README.md`/`CHANGES.md`→[07]), every multi-step file is serialized by an explicit `depends_on`, and `touches` ↔ tables agree both ways for all seven steps. **No collision.** Phase-A ownership re-run: `python -m callagent_server.workflow.plan_ownership --plan-ownership <abs plan_index.json> --phase a --json` → `[]`, exit 0.

#### Schema, gate selectors and test ownership — PASS

`plan_index.json` keeps `plan_id`/`spec_id`/`iteration`/`steps[]`; every step has `number`, `file`, `description`, `touches`, `depends_on` and `status: pending`; no dangling targets or cycles; complexity grades unchanged (01-04, 06 `expert`; 05 `frontier`; 07 `low`). The Python lane still matches the policy template (`--confcutdir tests -p no:cacheprovider`, `-m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal`, `PYTHONUTF8=1`) with the governed empty VerySlow lane, and the JS lane lists the six tracked `tests/*.test.mjs` plus the new file; `pyproject.toml` still has no `[tool.pytest.ini_options]` and no `doc_contract` test exists, so step 07's empty doc-contract-lane statement remains the correct receipt. New scenarios live in each step's already-declared test file; no group, owner or `files:` line changed, and step 07 declares none.

#### Test economy: PASS

The added scenarios are proportionate and deterministic (no clock, sleep, network, GPU; `tmp_path`-scoped I/O; recording transport; one render spy). No duplicate, tautological, change-detector or over-specified test was added. F29 is an oracle-precision nit (bound-name collection), not an economy defect.

#### Issues Found

1. **F29 — test 21's bound-name collection is narrower than its own assertion needs.** (new, non-blocking)
   - Evidence: step 05 lines 536-546 instruct collecting "the module-level bound names from its top-level `Import`/`ImportFrom` statements", then assert no `Attribute` has an unbound bare-`Name` base, where "module-level name" is in the bound set. `_LOG` is a module-level **assignment** (`extender.py:109`), not an import, and `extend()` already uses `_LOG.info`/`_LOG.warning` at `extender.py:6465`, `:6501`, `:6526`, `:6591`, `:6603`, `:6627`, `:6801`. A literal import-only collector therefore flags `_LOG` as unbound and the test fails on unmodified Off code. Separately, the oracle walks only `extend()`/`_extend_enhanced`, while item 4 (line 63) and item 5 (line 79) still name two helpers by module path, so a module-attribute expression inside `_enhancement_slot_facts`/`_enhancement_preflight` is not statically covered (it is still caught at runtime, because the scaffold namespace supplies only the bound aliases and not a module object).
   - **failure_scenario:** a worker implements the collector as written, sees the false failure on `_LOG`, and either broadens the collection (correct) or drops/weakens the assertion to go green, which erodes the F20 regression oracle. The failure is loud, confined to the step's own test file, and does not affect product behaviour, so it is non-blocking.
   - **Disposition: fix-needed (nit).** Collect every top-level binding (`Import`, `ImportFrom`, `Assign`, `AnnAssign`, `FunctionDef`, `ClassDef`) or whitelist the module-level names, and either walk the new helper functions too or state that their coverage is the runtime namespace. **label:** non-blocking. **operative_surface:** yes.

#### Risks

- **Medium — request size versus image payload.** Unchanged from Round 1: `MAX_REQUEST_BYTES = 24 MB` against PNG references plus base64 inflation can refuse an ordinary high-resolution scene; the refusal is spec-consistent and readable, but the image-encoding policy is not stated.
- **Low — intermediate-cache reads under enabled modes.** The enabled call site now reads the render manifest (`_ref2va_cache_state`) and creates the cache root before the orchestrator runs; that is enabled-path-only and expected, but it is a new read on the queue path (Off never enters it).
- **Low — sampled shared-video signature.** First/middle/last frame bytes can miss a mid-sequence edit; disclosed in `CHANGES.md` by step 07 and accepted as a documented limitation.
- **Low — approved-submission stale path.** A stale approved Queue classifies as a generation client-side (seeds advance) and then paints `stale`; this matches "an approved submission advances seeds exactly as today" and renders nothing.

#### Recommendation

**Proceed to Stage 6 at this identity.** F02 is **resolved**: the seam supplies `run()`'s complete 35-keyword call from `extend()`'s own parameters, and both oracles can fail an incomplete or wrongly-sourced mapping — so the verified fix-attempt count stays at 1 and the no-progress stop does **not** trigger. F20, F21, F22 and F23 are resolved; F24-F28 are resolved nits; F29 is a non-blocking oracle nit that rides the next substantive edit or the worker's own test authoring (no re-review needed). Orchestrator notes: (a) the Round-3 dispatch is a Trajectory-Check trigger under the global `AGENTS.md`; this reviewer proceeded on the orchestrator's dispatch and records that the check's verdict is the orchestrator's/user's obligation, not part of this certification; (b) the Stage-5.5/Stage-7 receipts must bind `python -m py_compile prompt_enhancement.py ref2va_independent.py extender.py` and `node --check web/extender.js` (F19's disposition), and no test, gate, provider or render was run here.

#### Certification scope

- `certification_scope`: this review certifies plan-set **`d085cf4ebc8cbe7b7b303f2eaea8253653ba542cf73dba0e469e90c3d19455c3`** (bound as `approved_hash` and `current_artifact_hash`) against spec `90eb0aee…864` at worktree `b8d23a4` (product sources = `b1ddb52`) for: plan-index schema validity; acyclic, file-disjoint waves; two-way `touches`↔table agreement; phase-A ownership `[]` (exit 0); the F02 seam's completeness and keyword-set correctness against the real `ref2va_independent.run` signature (25+7+3 = 35, of which 27 mapped + 8 explicit) and its per-key value sources; the F20 bound-name resolution (`extender.py:57-106`); the F21 `full`/`supplement`-only write predicate and byte-identical reuse; the F22 submission-intent classification and its consistency with the server predicate; the F23 parity table's six rows re-derived against `ref2va_independent.py:602-628`; F24-F28 as verified; and every `path:line` premise cited in this round, source-verified at `b8d23a4`.
- `explicit_non_claims`: no test, gate, provider, ComfyUI queue, browser, GPU render or script was run; the plan's oracles are specifications, not executed evidence; the installed host's `afterQueued`/`queuePrompt` ordering was not inspected (F22 is resolved precisely so the plan does not depend on it, and a pathological `onExecuted`-before-`afterQueued` order is outside the stated predicate); the suite never executes the real `run()`, so runtime correctness of the renderer call is a Stage-6/7 receipt; the base-plan derivation (`_select_standalone_audio_refs_for_prompt`/`_build_standalone_audio_clip_plan`, single-connected/first-connected fallback) is unchanged code and is **not** re-derived by the F23 parity test, which supplies a fixed fake base plan — F06(e)'s AC2 sub-case therefore rides the renderer-side oracles and the unchanged-code boundary, and I do not certify it as freshly re-proven; AC8's absolute "no module-attribute expression" wording is enforced by test 21 only for unbound bases (F29); P-spec-05/06/07/10/11 were not re-verified this round; a green phase A is declaration reconciliation, not coverage proof.
- `independence_basis`: same stable inline-second-reviewer session as Round 2, separate from every author session and from the amender, with no participation in the decisions under review; the reviewer's own Round-2 verdicts are re-verified here, not assumed.
- model/route/substitution: `deepseek-v4.1-flash` via DSH inline subagent; no substitution.

### Set-level verdict

**APPROVED-WITH-MINOR** — plan-set `d085cf4ebc8cbe7b7b303f2eaea8253653ba542cf73dba0e469e90c3d19455c3` may proceed to execution.

- F02 is **resolved** (attempt 2): complete, correctly sourced renderer mapping with oracles that can fail; the fix-attempt count therefore stays at 1 and no user resolution is required.
- F20, F21, F22, F23 are resolved with verified oracles; F24-F28 are resolved nits.
- One non-blocking finding remains: **F29** (test 21's bound-name collection / helper-function scope). It is tracked as a follow-up and does not mutate the plan or require another review round.
- No same-wave collision, no spec decision is disputed, no user decision is needed.

### Finding Continuity

| id | material_signature | severity | blocking label | failure scenario | status | verified fix-attempt count |
|---|---|---|---|---|---|---|
| F01 | Stale change categories cannot be derived: the record stores no per-component inputs | important | blocking | Stale payload is always "inputs changed"; tests 9/10 and AC4 categories fail | resolved (verified R2) | 0 |
| F02 | `extend()` gate order, Prepare blocking and render handoff kwargs are untested; the composed fixture stops at the decision dict | important | blocking | Omitting `enhancement_active=True`, or a misplaced gate, passes all tests; generated prompts are silently unapplied | **resolved (verified R3, attempt 2)** — the seam maps all 27 non-explicit `run()` parameters and passes the 8 explicit ones; spy validates against `inspect.signature(run)`; static pin checks key set against the signature and pins each value source | 1 |
| F03 | Off path records the `enhanced` marker and provenance | important | blocking | Off-rendered clip is later dropped and re-rendered on an unrelated edit; legacy Off behaviour changes | resolved (verified R2) | 0 |
| F04 | Provenance resolution and decoding run before the Validated skip and on Off legacy clips | important | blocking | Validated clip with a missing local audio file now fails the Off run | resolved (verified R2) | 0 |
| F05 | Step-04 harness omits `motion_context_disk` and package-relative loading | important | blocking | run()-level tests raise ImportError or import torch | resolved (verified R2) | 0 |
| F06 | AC sub-cases unowned: AC1 Off audio-only and Extender socket prefix; AC2 sampler descriptors, card Audio 2 with byte-identical offsets, single audio; AC3 unused/shadowed audio | important | blocking | These behaviours can regress while every planned test stays green | resolved (verified R2; AC2(e) rides the unchanged base-plan boundary — see non-claims) | 0 |
| F07 | Reference-video soundtrack is excluded from render provenance | important | blocking | Soundtrack swap with identical frames reuses a stale checkpoint | resolved (verified R2) | 0 |
| F08 | Request image cap of 9 total instead of 9 per generation | important | blocking | Valid 3-clip scene with 10 distinct images is refused in enabled modes | resolved (verified R2) | 0 |
| F09 | Approval widget is not cleared on a rejected or false async submission | important | blocking | Next ordinary Queue carries the approval; a saved graph persists it | resolved (verified R2) | 0 |
| F10 | Empty eligible set leads to a full request with zero ids | important | blocking | All-Validated Automatic re-export makes a paid call, errors and does not export | resolved (verified R2) | 0 |
| F11 | Region repaint sits inside the stubbed `render()` | nit | non-blocking | — | resolved (verified R2) | 0 |
| F12 | `cache_state` wrapper mis-cited as the manifest | nit | non-blocking | — | resolved (verified R2) | 0 |
| F13 | `readonly_audio_plan` return shape conflicts with its test | nit | non-blocking | — | resolved (verified R2) | 0 |
| F14 | `clear_proposal` has no caller; Off bookkeeping conflicts with the spec | nit | non-blocking | — | resolved (verified R2) | 0 |
| F15 | Undeclared soft-constraint deviation: model loads on Prepare | nit | non-blocking | — | resolved (declaration, verified R2) | 0 |
| F16 | Raise vs silent-error policy is inconsistent | nit | non-blocking | — | resolved (verified R2) | 0 |
| F17 | `LICENSE.txt` should be `LICENSE` | nit | non-blocking | — | resolved (verified R2) | 0 |
| F18 | Repeated per-clip waveform hashing | nit | non-blocking | — | resolved (verified R2) | 0 |
| F19 | Compile/syntax gate not named explicitly | nit | non-blocking | — | closed — no-change accepted (workflow receipt; bound in this round's recommendation) | 0 |
| F20 | The `extend()` call site names `motion_context_disk` and `ref2va_independent`, which `extender.py` never binds as modules | important | blocking | First enabled Queue raises `NameError` before the orchestrator runs; injected-seam tests and the keyword-name pin stay green | **resolved (verified R3)** — bound names `_ensure_cache_root()`/`_ref2va_cache_state(...)`; AST test 21 forbids unbound module-object bases and pins the alias | 0 |
| F21 | `request_required(verdict) is False` also matches the ordinary `reuse` row, so the empty-eligible rule writes an empty-entry record | important | blocking | Second Prepare writes `entries=()` over the cached proposal; a later Queue makes a supplemental paid request for already-covered clips and the identity changes (AC3, spec reuse row) | **resolved (verified R3)** — write predicate is `action in ("full","supplement")`; reuse leaves the bytes identical; empty-eligible is its own `full` + `()` branch; tests 4/22 | 0 |
| F22 | The unconditional `finally` clear races `afterQueued`'s widget-based review-only classification | important | blocking | An approved submission is classified `reviewOnly`: seeds are not advanced (AC3 seed behaviour) and the status shows `preparing`; test 5's timing and seed assertions cannot both hold | **resolved (verified R3)** — submission-intent flag, set before the queue call, consumed by `afterQueued`, reset on non-accepted and on payload; both host orders pinned | 0 |
| F23 | The rewritten `_stable_standalone_audio_clip_plan` has no legacy-parity oracle | important | blocking | A pin/trim divergence shifts or re-pins `independent_audio_offsets` on every Off render, changing legacy audio conditioning; every planned test stays green | **resolved (verified R3)** — two-way test-local reference rule plus a six-row literal expectation table (A–F) re-derived against `ref2va_independent.py:602-628`, plus the `:788-792` persistence rows | 0 |
| F24 | On the `resolved_refs` path the import-slot lists are not assigned but are read later in `run()` | nit | non-blocking | A literal edit raises `UnboundLocalError` at `ref2va_independent.py:1244` on the enabled render | resolved (nit, verified R3) | 0 |
| F25 | `SlotAssignment` is declared as dataclass-or-dict while consumers use attribute access | nit | non-blocking | A dict-form implementation makes step 04's `assignment.audio_slots`/`soundtrack_slots` raise `AttributeError` | resolved (nit, verified R3) | 0 |
| F26 | The shared-video structural+sampled signature has no named helper although step 04 must call it | nit | non-blocking | Step 04 duplicates or invents an unnamed helper in step 02's file; step 02's unit claims cannot cover it | resolved (nit, verified R3) | 0 |
| F27 | "Only `EnhancementError` subclasses reach `execution_error`" ignores the raw `ValueError` from the accounting callback | nit | non-blocking | The declared invariant is false (same user-visible outcome), and no test exercises the raw-`ValueError` callback class | resolved (nit, verified R3) | 0 |
| F28 | `extend()`'s six parameters are placed "after `refine_denoise`" in one place and "appended" in another | nit | non-blocking | A worker may shift `prompt_pack`/`ref_pack` positional slots while the plan claims the interface is unchanged | resolved (nit, verified R3) | 0 |
| F29 | Test 21's bound-name collection reads only `Import`/`ImportFrom`, while its assertion treats any module-level name as bound, and it walks only `extend()`/`_extend_enhanced` | nit | non-blocking | The literal collector flags `_LOG` (a module-level assignment used in `extend()`) as unbound, so the test false-fails on unmodified Off code and the cheapest green is to weaken the F20 oracle | open (nit) | 0 |

Critical-path check: yes — the amendment closes every material blocker that would have surfaced as a `TypeError`/`NameError`, a corrupted proposal record, a misclassified approved submission or a silent Off audio-offset change, and the plan is now executable at identity `d085cf4e…c19455c3`; the only residual (F29) is a one-line oracle-precision fix inside a test the worker is already writing, so approving now is cheaper than another amendment round.
