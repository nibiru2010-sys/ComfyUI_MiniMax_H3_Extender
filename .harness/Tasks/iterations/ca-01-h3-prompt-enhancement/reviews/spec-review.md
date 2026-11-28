# Spec Review: CA-01-specs.md

Cumulative, append-only spec-phase review history for iteration `ca-01-h3-prompt-enhancement`.
Owner of round format: `Harness files/Skills/workflow/references/review-loop.md`.

## Round 1 — NEEDS-REVISION — sha256:074610ffd0f659170cdfcf7549a83491363fad1fb97c693e5fce825d79543a98

Reviewer: CallAgent unified advisor, task/address `advisor-27728925` (first formal review)
Independence: separate session and context from the spec author session and from the mechanism-challenge consultation (`advisor-4c7bc96f`, not read for this review); reviewer took no part in the decisions under review.
Model/route: Claude Opus 5.5 (`claude-opus-5-5`) via the CallAgent advisor route (Claude Code); no substitution.
Date: 2026-11-28
Reviewed artifacts: `specs/CA-01-specs.md` @ sha256 `074610ffd0f659170cdfcf7549a83491363fad1fb97c693e5fce825d79543a98` (hash recomputed and matched before review); linked `specs/prompt-enhancement.excalidraw` (element text and bindings inspected). Product pin: `b1ddb527eaabfbb315b0e1196f8227222a549e6f` (worktree HEAD confirmed).

### Reviewer verdict

**Verdict: NEEDS-REVISION** (two blockers; both have small, local fixes).

The spec is well grounded: all source-verifiable registered premises (P-spec-01 to P-spec-06) hold at the pin/installed host, and AC4 is a real composed end-to-end oracle. Two places in the spec, though, would produce wrong runtime behavior if implemented as written:

- **B1.** The proposal fingerprint includes clip validation state. Validating one rendered clip therefore triggers a new paid call, rejects a valid review-first approval, and invalidates every other computed clip.
- **B2.** The spec does not account for the fact that the generated prompt text itself chooses the standalone audio references. As a result, the mixed-reference limit can fail partway through the sequence, after earlier clips have already been sampled. AC2 promises that this fails before sampling.

Everything else is non-blocking.

`scope_disposition`: cohesive — one node, one contract, one region; splitting would not reduce risk.

#### Premise verification

| id | result | evidence |
|---|---|---|
| P-spec-01 | verified | `extender.py:6132-6146` parses clips then `_sync_clips_from_prompt_pack`; `extender.py:6179-6199` routes `not motion_context` to `_run_ref2va_independent` @ b1ddb52 |
| P-spec-02 | verified | `ref2va_independent.py:675-691` (`_local_picture_slot_reservations` → `_sync_refs_from_ref_pack`), `:882-896` per-clip local Picture overlay; `extender.py:1479-1537` reservation skip @ b1ddb52 |
| P-spec-03 | verified | `extender.py:1248-1255` nine slots without compaction; `:2432-2483` `_remap_numbered_tags`; `ref2va_independent.py:1023-1035` conditioning call @ b1ddb52. Note: unknown tags pass through unchanged (`:2464-2466`), so the spec's stricter rejection in the validator is new behavior, as intended. |
| P-spec-04 | verified | `ref2va_independent.py:834-873`: validated hard-skip and `full_batch` COMPUTED hard-reuse occur before `cfg["prompt"]` is read at `:1026` @ b1ddb52 |
| P-spec-05 | verified | `web/extender.js:8007-8054` PROMPT_PACK/REF_PACK events rewrite `jsonWidget`/`refsWidget`; `:327` `refImageUrl` → route `extender.py:7473-7488` @ b1ddb52 |
| P-spec-06 | verified | installed `D:\Comfyui-new-1\ComfyUI\execution.py:360-423` (`comfyui_version` 0.46.3): V1 dict `result` ExecutionBlocker → tuple of blockers per RETURN_TYPE, `ui` collected; blocker class `comfy_execution/graph_utils.py:140-155` |
| P-spec-07 | accepted as user report + orchestrator read-only link trace (per instruction); not re-read | Corroborating code-only read: installed `comfyui-nibiru-pack/packs/llm_model_picker/__init__.py:69-70` returns `("model","base_url")` STRINGs, `:31` reads the key from `OPENAI_API_KEY` env, `:80-84` default base `https://router.requesty.ai/v1` |
| (unregistered) | verified — drives B2 | `extender.py:2134-2175` `_select_standalone_audio_refs_for_prompt` chooses standalone audio by `<Audio N>` tags in the prompt when ≥2 are connected; `extender.py:2185-2199` builds the plan from `clip_cfg["prompt"]`; `ref2va_independent.py:573-620` pins per-clip offsets from that plan; mixed-limit check is per clip inside the loop at `ref2va_independent.py:937-943` |

#### Blocking findings

- **B1 — [Architecture Reference / AC3] "ordered clip identity/name/effective duration/validation … source clip lock status participates in the fingerprint"** — Because validation state is part of the source fingerprint, marking a clip Validated produces a new fingerprint. AC3 requires a changed "clip selection" to obtain a new proposal, and the new proposal gives new prompts to the remaining clips. That contradicts AC3's own "Unchanged eligible checkpoints may be reused" and the target "no repeat LLM call on an unchanged approved plan". — label: blocking — failure_scenario: Automatic, Full Batch, 4 clips render with proposal P1. The user validates clip 1, which is the normal review step, and queues again. The fingerprint changes, so the provider is called again (a paid call) and P2 gives new prompts to clips 2–4. Their provenance no longer matches, so the computed clips 2–4 are invalidated and re-rendered on the GPU, even though the user changed nothing about them. In Review-first, the same step rejects the user's valid approval as stale and forces a paid re-prepare and a re-approval. — fix: make proposal identity independent of a lock that only shrinks the eligible set. Clips newly marked Validated that already have an entry in the current proposal keep the current proposal and approval; they are hard-skipped as today. Require a new proposal only when an eligible clip has no entry (added clip, or a clip un-validated after it was excluded), and state what happens to the other clips' prompts in that case. Add to AC3: "render → validate clip 1 → re-queue → zero provider calls, clips 2..n reused; Review-first approval still accepted."
- **B2 — [Integration Points / AC2 / Hard Constraints] "include native available Video/Audio tags and labels" and "Response validation … rejects unknown picture/video/audio slots"** — The spec treats tags as descriptive. For standalone audio, though, the prompt text is the selection mechanism. With two or more connected `ref_audio_N`, the `<Audio N>` tags in the prompt decide which audio conditions each clip (`extender.py:2134-2175`). The independent planner also pins per-clip offsets from that text (`ref2va_independent.py:573-620`). Replacing card text with generated text therefore changes audio selection and offsets. The mixed-reference limit (`MAX_MIXED_REF_ITEMS = 12`, `extender.py:119`) is only checked inside the per-clip loop (`ref2va_independent.py:937-943`), so validating that the slots exist does not catch an overflow. This premise is missing from the register. — label: blocking — failure_scenario: Two standalone audio refs are connected, and clip 3 has 9 pictures + 2 videos. With the default selection it uses 1 audio, for 12 items. The LLM writes both `<Audio 1>` and `<Audio 2>` for clip 3, and the validator accepts it because both slots exist. Automatic mode samples clips 1–2, then raises "Clip 3 has 13 mixed references" partway through the sequence. That violates AC2's "fails before sampling" and leaves a partially applied plan. Separately, a user whose card text chose `<Audio 2>` for a clip silently gets the LLM's choice instead. — fix: (a) register the premise with the citations above; (b) require the proposal validator to run the same audio-selection function on each generated prompt and check the per-clip mixed count (and the picture/video pools) for every eligible clip before any sampling or approval; (c) state whether the LLM may change the standalone audio selection, or whether the current per-clip selection is passed as fixed and must be preserved. This is a choice for the author or user; either answer is acceptable if it is explicit. Add an AC2 case for mixed-limit overflow caused by generated tags.

#### Non-blocking findings

- **N1 — [BE↔FE Contract `enhancement_approval`; Integration Pattern]** The approval's lifecycle is undefined: when it is consumed and when it is cleared. The UI clears approval on "relevant edits", but it cannot see linked upstream changes (Prompt Library text, `ref_pack`, model picker). After an approved render, the persisted approval then makes every ordinary Queue fail as stale. "Re-queueing without approval" is unreachable except through Refresh. Suggest a one-shot approval: the UI clears the widget right after the approve-and-queue submission, or on a stale-rejection UI payload. Add an AC4 step for a linked upstream change. — label: non-blocking — operative_surface: yes
- **N2 — [Hard Constraints "never silently mix" vs "legacy Off behavior … remain"]** After Automatic renders, switching to Off keeps the legacy `full_batch` COMPUTED hard-reuse (`ref2va_independent.py:847-873`). Clips rendered from generated prompts are then reused while the cards still show the user's text, and "Turn off enhancement to render user-edited card text normally" does not happen until the user discards them. Either show enhancement provenance on such clips in Off, or record this as an explicit non-claim and README note. — label: non-blocking — operative_surface: yes
- **N3 — [Scope / Key Decisions: unsupported combinations]** "Explain unsupported mode combinations before network use" and "A wired Prompt Pack … must be disallowed … before network or rendering" have no acceptance oracle. The affected combinations are FL2VA, Motion On, `run_mode=clip_by_clip` (the widget default, `extender.py:5167`), and a connected `prompt_pack`. Add them to the AC1/AC2 fixture list with zero provider calls asserted. — label: non-blocking — operative_surface: yes
- **N4 — [External Dependencies "server-configured HTTPS destination" / "server-held credentials"]** The spec does not name the configuration source. The proven setup gets the key from `OPENAI_API_KEY` and the base URL as a workflow STRING output (`llm_model_picker/__init__.py:31,69-70,80`). State that only the `model` string is consumed, that a wired `base_url` is ignored or must equal the server allow-list, and which environment variable holds the key and the allowed destination. Otherwise the plan may pick a new variable, and the user's working setup will fail with a configuration error. — label: non-blocking — operative_surface: yes
- **N5 — [Integration Pattern; P-spec-06]** The spec does not say whether the review-only blocker is silent. An `ExecutionBlocker` with a message emits `execution_error` (`execution.py:~550-560`), which would make a successful Prepare look like a failure. Recommend `ExecutionBlocker(None)` plus the `ui` payload. A plan-level choice. — label: non-blocking — operative_surface: yes
- **N6 — [Sketch Manifest / Excalidraw]** The transitions cover only `off→automatic|review-first`. Add automatic↔review-first and any→off, which clears proposal and approval UI. Also add the error state and the Automatic "applied prompts" display ("the UI shows what was applied"). The sketch omits the Refresh control and the error state, and its disclosure line omits the system prompt. — label: non-blocking — operative_surface: yes

### Finding Continuity

| id | material_signature | severity | blocking label | failure scenario | status | verified fix-attempt count |
|---|---|---|---|---|---|---|
| B1 | Validation/lock state in the proposal fingerprint forces a re-proposal, approval rejection and re-render of other computed clips | major | blocking | Validate clip 1 after an Automatic render → paid re-call, clips 2–4 re-rendered; Review-first approval rejected | open | 0 |
| B2 | Generated `<Audio N>` tags change standalone audio selection/offsets; mixed-limit not pre-validated | major | blocking | 2 connected audios + full clip → generated dual tag → in-loop overflow after earlier clips sampled | open | 0 |
| N1 | Approval lifecycle (consume/clear) undefined; persisted approval blocks Queue after linked upstream change | minor | non-blocking | Approved render, change Prompt Library text → each Queue rejected stale until Refresh | open | 0 |
| N2 | Off reuses COMPUTED clips rendered from enhanced prompts while cards show user text | minor | non-blocking | Automatic → Off → clips keep LLM-prompt renders silently | open | 0 |
| N3 | No AC oracle for unsupported-combination / Prompt Pack rejection before network | minor | non-blocking | clip_by_clip + Automatic could reach the provider untested | open | 0 |
| N4 | Credential/destination configuration source unnamed versus proven picker contract | minor | non-blocking | Plan picks a new env var → user's working setup fails configuration | open | 0 |
| N5 | Review-only blocker message vs silent unspecified | minor | non-blocking | Message blocker shows Prepare as execution_error | open | 0 |
| N6 | Sketch transitions/states incomplete (mode switches, error, applied-prompt view, Refresh) | nit | non-blocking | UI tests derived from manifest miss transitions | open | 0 |

#### Checklist notes (checked, no issue)

- Environmental Impact: present, six criteria each with a mitigation — pass.
- Live evidence declaration and Benefit-to-Evidence classes (required / qualitative / hypothesized): correctly classified; no configuration-shape proxy for a required outcome — pass.
- Composed-outcome scenario: AC4 is an end-to-end prepare → stale → re-prepare → approve render fixture — pass.
- Test-health gate: present. The repo has no registered pytest markers (`pyproject.toml`), so the VerySlow lane will be empty, and the spec already requires explicit empty-lane evidence — pass. Exact commands are deferred to the plan.
- Consistency of Off guarantee with the Files-Affected list and the socket-order decision — pass.

#### Questions for Author

1. B2(c): In enabled modes, may the LLM choose `<Audio N>` (standalone audio selection), or must each clip keep its current selection derived from the card text?
2. B1: When a previously validated clip is un-validated (so it has no proposal entry), should the new proposal cover only that clip, keeping the other clips' prompts and checkpoints? Or should it regenerate the whole sequence and invalidate the other computed clips, with a visible warning?
3. N4: Confirm the configuration source: the `OPENAI_API_KEY` key, and the allowed destination fixed to the Requesty base or read from an environment allow-list.

#### certification_scope

At sha256 `074610ff…a98` and product pin `b1ddb52`, this review certifies:

- P-spec-01 to P-spec-06 are source-verified at the citations above.
- AC1–AC6 have verifiable oracles, except for the gaps named in B1, B2 and N3.
- The Environmental Impact and test-health sections satisfy the procedure.
- The linked excalidraw depicts a single merged region and leaves the reference editor unchanged.

#### explicit_non_claims

- P-spec-07 is not independently verified: no graph or workflow JSON was read, no prompt text or images were viewed, and no provider call was made. Prior provider success rests on the user's statement.
- No live ComfyUI, provider, GPU or browser run was performed.
- No test suite was executed, and no baseline gate outcome is claimed.
- The JS computed-cache invalidation paths beyond `web/extender.js:1506-1566` were not traced.
- The FL2VA and Motion-On paths were not reviewed beyond their out-of-scope status.
- The mechanism-challenge advice was not read or re-certified.
- No claim is made about subjective enhancement quality.

Critical-path check: yes — the spec is on the shortest path to the user's toggle feature. The cheapest route to approval is to amend the fingerprint rule (B1) and the audio-tag premise and validator (B2) in place, with no spike and no redesign.

## Amendment change/no-change — after Round 1

Author: document amender (CallAgent `document_amender` session, Claude Opus 5.5 `claude-opus-5-5`). This record is separate from the reviewer's history. It does not change any reviewer verdict, finding row, status or attempt count, and it does not approve or certify the amendment.
Date: 2026-11-28
Artifact: `specs/CA-01-specs.md`, sha256 `074610ffd0f659170cdfcf7549a83491363fad1fb97c693e5fce825d79543a98` → `0fa4c0f859a556c73c389bb4ba195170f0b9f09645ba09e8f04a72a9bddc63fe`. `specs/prompt-enhancement.excalidraw` was not edited.
Authority applied (orchestrator handoff of user directives and technical disposition):
- Off / Automatic / Review first in one node, using the same references and the established online provider.
- Standalone audio selection (including fallback and offset behavior) stays as it is today and is not an LLM decision.
- Every clip is preflighted with the renderer's common media accounting.
- A newly locked clip does not invalidate a proposal. Render and checkpoint invariants are per clip. A fresh proposal is required only for a true base edit or an uncovered clip, and coverage expansion keeps unchanged peers.
- The spec defines an exact stale-approval lifecycle, a silent `ExecutionBlocker(None)`, an unsupported-branch no-call oracle, and the existing picker `model` / `OPENAI_API_KEY` with a fixed default Requesty endpoint (server-only; no workflow URL).
- Off is safe for formerly enhanced checkpoints and leaves legacy checkpoints untouched.

New source facts used (read-only, at pin `b1ddb52` unless noted): `extender.py:2131-2204` (audio selection and plan), `ref2va_independent.py:573-628`, `:785-791`, `:913-941` (pins, plan build, mixed check), installed `llm_model_picker/__init__.py:31,69-84`, and installed `execution.py:545-562` (message → `execution_error`; `None` is silent).

| finding | change / no-change | location(s) |
|---|---|---|
| B1 | Changed. Validation/lock state is removed from proposal identity. The spec now defines a base fingerprint (brief, system prompt, model, the ordered list of all clips with references and content signatures and fixed audio selection, refresh revision), a coverage set, and a proposal identity = digest(version, base, ordered entries). A three-row table defines when a record is reused and what happens to checkpoints. (1) Every eligible clip is covered, including a newly Validated clip: 0 calls, same identity, approval still valid. (2) Coverage expansion, where only an excluded clip becomes eligible: 1 supplemental call for the uncovered clips only; earlier entries stay byte-identical and peer checkpoints are kept. (3) True base edit (explicitly including clip add/delete/reorder/rename/duration and audio selection) or refresh: 1 full call. Computed reuse is gated by per-clip render provenance (applied prompt, resolved references, fixed audio slots and pinned offsets, duration), never by proposal identity. Missing provenance counts as a mismatch in enabled modes. AC3 adds the lock case (render → validate clip 1 → Queue → 0 calls, clips 2–4 reused, same identity) and the coverage-expansion case. AC4 adds: validate after render → same identity accepted with 0 calls. | Key Decisions (cache, approval and computed-reuse rows); Architecture Reference → Pattern to Follow, new "Proposal coverage and per-clip checkpoint invariants"; Hard Constraints; AC3; AC4; Implementation Order step 1 |
| B2 | Changed. (a) Premises registered: P-spec-08 (prompt-text audio selection, plan and pinned offsets) and P-spec-09 (mixed limit checked only in the loop). (b) A common per-clip media-accounting function is shared by the existing in-loop check and an enabled-mode preflight over every clip that can reach sampling. The preflight runs before network, approval or sampling, and is re-run on the execution copy after response validation. (c) The decision is explicit: audio selection and offsets stay card-derived and fixed. The existing stable planner runs on the source card prompts, with the single-ref fallback and first-connected default unchanged, and the provider receives each clip's selected slots marked fixed. The validator rejects any `<Audio N>` outside that clip's fixed selection, and rendering remaps generated tags with the fixed slots. AC2 adds four audio cases: a card `<Audio 2>` kept with offsets byte-identical to Off; a generated extra tag on a 12-item clip rejected before apply; a card-derived overflow failing the preflight with 0 calls; and the single-ref fallback. | Key Decisions (two new rows); Premise Register P-spec-08, P-spec-09; Files to Modify `ref2va_independent.py`; Integration Points; Integration Pattern; Hard Constraints; AC2 |
| N1 | Changed (per the user directive). There is now an exact Review-first approval lifecycle. The approval is one-shot: only the Approve and generate submission carries it, and the widget is cleared afterwards. A stale approval returns a `stale` payload with change categories, 0 provider calls and no render. A linked upstream change the UI cannot see is detected by the server. The `changed` and `done` states are defined. AC4 adds a step for a linked upstream (Prompt Library) change. | New "Review-first approval lifecycle"; Key Decisions approval row; BE↔FE Contract; AC4; AC5 |
| N2 | Changed (per the user directive). Off leaves unmarked (legacy) checkpoints on the existing hard-reuse. An unvalidated checkpoint with the `enhanced` marker is reused only when its provenance matches the current card text and references; otherwise only that clip re-renders from the card text, and the status reports it. Validated clips keep the hard-skip. | New "Off with formerly enhanced checkpoints"; Key Decisions computed-reuse row; Hard Constraints; AC1 |
| N3 | Changed (per the user directive). The unsupported combinations (FL2VA, Motion On, `clip_by_clip`, wired `prompt_pack`) raise a named configuration error before the key is read, a request is built, or any call or sampling happens. AC1 adds the no-call oracle for both enabled modes. | Integration Pattern; AC1 |
| N4 | Changed (per the user directive). Only the picker's `model` STRING is consumed. The key comes from server `OPENAI_API_KEY`. The destination is the fixed default `https://router.requesty.ai/v1` in server code. There is no base-URL input, the picker's `base_url` is ignored, and no new environment variable is introduced. P-spec-10 is registered. | Key Decisions provider row; Premise Register P-spec-10; External Dependencies; BE↔FE Contract |
| N5 | Changed (per the user directive). Review-only and stale passes use `ExecutionBlocker(None)` plus the `ui` payload, with no `execution_error`. P-spec-11 is registered. | Key Decisions approval row; Pattern to Follow; lifecycle steps 1 and 4; AC4 |
| N6 | Partially changed. The Sketch Manifest transitions now include automatic↔review-first, any→off (clears the UI), generating→done/stale, ready/done→changed, back to ready, and error. AC5 names the lifecycle statuses and the Automatic applied-prompt view. Not changed: `prompt-enhancement.excalidraw`, which is outside the assigned artifact. The Refresh control, error state and system-prompt disclosure remain absent from the sketch. | Sketch Manifest transitions; AC5 |

Amender non-claims:
- No source or test file was edited or run.
- No provider, ComfyUI, GPU or browser run was made.
- No workflow JSON or real user prompt was read.
- The baseline reconciliation is not addressed here; it runs independently.
- Resolution of each finding is for the independent reviewer to decide.


## Round 2 — NEEDS-REVISION — sha256:0fa4c0f859a556c73c389bb4ba195170f0b9f09645ba09e8f04a72a9bddc63fe

Reviewer: `h3-spec-reviewer`, stable inline Round 2+ address `h3-spec-reviewer`, DSH session `19b069f0-3f14-4c41-87e2-f02002c730ea`.
Independence (`independence_basis`): separate inline reviewer session and context from the author and amender; no role in authorship, amendment, or the decisions being reviewed.
Model/route: `gpt-6.2-sol` via the DSH inline subagent (web profile); no substitution.
Date: 2026-11-28.
Reviewed artifact: [CA-01-specs.md](../specs/CA-01-specs.md) @ `0fa4c0f859a556c73c389bb4ba195170f0b9f09645ba09e8f04a72a9bddc63fe` (canonical document hash verified). Linked synthetic sketch inspected as ancillary context, not part of the document identity. Production pin `b1ddb527eaabfbb315b0e1196f8227222a549e6f`; worktree tip `b8d23a4701d46ce6a0bbcae3cd4d900aa5d1ad3d` differs only in `tests/test_project_autosave.py`, the separate prerequisite test fix.

### Reviewer verdict

**NEEDS-REVISION** — the original two blocker outcomes are resolved. One distinct blocker is newly visible in the amended per-clip provenance rule: changing the actual selected audio without changing the logical slot or offset can reuse a stale render. No new product decision, provider spike, or redesign is needed.

#### Blocking finding

- **B3 — [Proposal coverage and per-clip checkpoint invariants, spec line 154; AC1/AC3]** “Per-clip render provenance is a digest of the applied prompt text, the clip's resolved reference content signatures (shared and local pictures/videos), its fixed selected audio slots and pinned offsets, and its effective duration.” The list includes audio slot and offset, not effective audio content, despite Off requiring provenance for “the current card text and references” (line 172). At the pin the AUDIO value comes from `ref_audio_N` (`ref2va_independent.py:775-778`), offsets can stay pinned (`ref2va_independent.py:604-615`), clip-local audio can replace the supplied value at the same slot with a fixed zero offset (`ref2va_independent.py:913-933`), and conditioning consumes actual audio only after the computed hard-reuse branch (`ref2va_independent.py:847-873,1004-1018`). **label: blocking — failure_scenario:** Render an unvalidated clip with a selected, linked Audio 1 source and a proposal whose prompt equals the card text. Replace only the upstream audio with a different waveform at the same slot and pinned offset, then Queue in Off. Even when the host executes the Extender for the changed graph input, the prescribed digest is identical and the old enhanced checkpoint is reused instead of rendering with the replacement audio. Automatic has the same hole if the new proposal returns the same text. **Smallest fix:** bind effective selected audio content (shared or clip-local after override) into each affected clip's render provenance, independently of slot and offset. Add a deterministic same-slot, same-offset, same-prompt audio replacement oracle: only the affected unvalidated clip resamples; peers and locked clips retain their checkpoints; no audio is sent to the provider. Keep Off's legacy/unmarked branch unchanged.

#### Verified amendment outcomes

- **B1:** spec lines 140–166 and AC3/AC4 separate the base fingerprint, coverage, and proposal identity from per-clip reuse. Locking a covered clip triggers no new request, keeps approval valid and does not invalidate peers. Uncovering a clip requests only that clip and leaves covered entries byte-identical. B3 is the distinct inverse failure: stale reuse when input content changes, not spurious invalidation of unchanged peers.
- **B2:** spec lines 59–61, 128–132 and AC2 keep standalone audio selection and offsets card-derived, reject generated tags outside the corresponding fixed slots, and preflight common accounting for all non-Validated clips before any call, approval or sampling. AC2 exercises kept Audio 2 offsets, an invalid generated tag at the 12-item limit, a card-derived overflow with zero calls/sampling, and single-ref fallback. B3 occurs without any LLM audio selection or mixed-limit overflow.
- **N1–N5:** the one-shot approval and stale-linked-input recovery are explicit and testable (lines 156–166, 215–216, 296); Off prompt-change reuse is addressed, with audio-content-only replacement now tracked separately as B3 (lines 170–172, 208); AC1 tests rejection before key access, provider or sampler (lines 176, 208); the model input, existing key and fixed endpoint are explicit (lines 58, 128, 295); Review-first and stale statuses use silent blockers and carry UI data (lines 160–163, 215).
- **N6 (deferred):** the operative manifest and AC5 now cover transitions and the Automatic applied-prompt display (spec lines 216, 249–277). The linked illustrative sketch still omits Refresh, error presentation and the system-prompt part of the disclosure (`specs/prompt-enhancement.excalidraw:74-90,125-153`). **label: non-blocking — operative_surface: no** for the remaining sketch-only gap. Align the illustration on a later substantive edit or carry it as cleanup, never a standalone review round.

#### Checklist and verifiability

- One toggle and existing editor, Automatic then generation, Review first then explicit approval, preserved shared/clip-local assignments, and established provider without a repeat spike match the recorded user authority; no design decision is reopened.
- AC4 is a composed execution oracle (prepare → stale without a provider call or render → re-prepare → approve → render). AC1–AC6 otherwise offer observable behavior; the B3 content-only replacement oracle is missing. Subjective enhancement quality is explicitly hypothetical. Environmental Impact (lines 227–234) bounds broker processes, filesystem/test roots, network/cost, dependencies, and key/data custody; no unresolved environmental finding. The test-health policy retains zero failures and zero collection errors and the required empty-lane receipt where applicable; exact commands and receipts are later workflow evidence.
- No author decision question remains: B3 is a consistency correction for the chosen reference-fidelity behavior.

#### certification_scope

- At production pin `b1ddb527eaabfbb315b0e1196f8227222a549e6f`, independently verified P-spec-01 through P-spec-05 via `extender.py:6132-6146,6179-6199` (normalization and dispatch); `ref2va_independent.py:675-691,882-896` and `extender.py:1479-1537` (reservations and per-clip overlay); `extender.py:1248-1255,2432-2483,2500-2508` and `ref2va_independent.py:1023-1035` (stable slots and remapping on the conditioning path); `ref2va_independent.py:826-896` (validated/computed skip ordering); `web/extender.js:325-327,8007-8054` and `extender.py:7473-7488` (thumbnail and import widget paths). P-spec-08/09 verified in `extender.py:119,1288-1289,2131-2204` and `ref2va_independent.py:573-628,775-792,913-941` for card audio selection and pins, local override and 12-item in-loop accounting. B3 also checked against `ref2va_independent.py:29-69,727-766,847-873,1004-1018` for manifest reuse and audio consumption.
- Independently verified installed host P-spec-06/11 at ComfyUI v0.46.3 (`ComfyUI/comfyui_version.py:3`, `ComfyUI/execution.py:360-423,545-562`, `ComfyUI/comfy_execution/graph_utils.py:140-155`) for V1 UI collection, per-output blockers and silent `None`. Verified installed picker P-spec-10 (`custom_nodes/comfyui-nibiru-pack/packs/llm_model_picker/__init__.py:24-33,69-85,105-107`) for `/models` key source, default Requesty base and returned strings; this is not a claim about the new adapter.
- Confirmed the user direction from the handoff and the technical dispositions (fixed audio, common preflight, coverage/provenance policy, one-shot/silent review path, existing provider configuration and legacy Off) against the attributed amendment.

#### explicit_non_claims

- P-spec-07's specific wiring and prior provider success are carried as the user report and prior readback, not independently verified. No private workflow asset, prompts, media, credentials, or provider availability were inspected or probed. No live ComfyUI/browser session, provider call, GPU render, or code/test gate ran. This verdict certifies no implementation, runtime behavior, quality, or gate receipt; unsupported render branches were checked only at the scope/acceptance level. The pre-amendment spec bytes were not independently recovered; this is comparison against the retained material finding signatures and current bytes, not a claim of a byte-exact amendment diff.

### Finding Continuity

| id | material_signature | severity | blocking label | failure scenario | status | verified fix-attempt count |
|---|---|---|---|---|---|---|
| B1 | Validation/lock state in the proposal fingerprint forces a re-proposal, approval rejection and re-render of other computed clips | major | blocking | Validate clip 1 after an Automatic render → paid re-call, clips 2–4 re-rendered; Review-first approval rejected | resolved | 0 |
| B2 | Generated `<Audio N>` tags change standalone audio selection/offsets; mixed-limit not pre-validated | major | blocking | 2 connected audios + full clip → generated dual tag → in-loop overflow after earlier clips sampled | resolved | 0 |
| N1 | Approval lifecycle (consume/clear) undefined; persisted approval blocks Queue after linked upstream change | minor | non-blocking | Approved render, change Prompt Library text → each Queue rejected stale until Refresh | resolved | 0 |
| N2 | Off reuses COMPUTED clips rendered from enhanced prompts while cards show user text | minor | non-blocking | Automatic → Off → clips keep LLM-prompt renders silently | resolved | 0 |
| N3 | No AC oracle for unsupported-combination / Prompt Pack rejection before network | minor | non-blocking | clip_by_clip + Automatic could reach the provider untested | resolved | 0 |
| N4 | Credential/destination configuration source unnamed versus proven picker contract | minor | non-blocking | Plan picks a new env var → user's working setup fails configuration | resolved | 0 |
| N5 | Review-only blocker message vs silent unspecified | minor | non-blocking | Message blocker shows Prepare as execution_error | resolved | 0 |
| N6 | Sketch transitions/states incomplete (mode switches, error, applied-prompt view, Refresh) | nit | non-blocking | Residual illustration-only gap; operative transitions and tests are specified | deferred (sketch only) | 0 |
| B3 | Effective selected audio content absent from per-clip render provenance; same slot and offset alias different audio | major | blocking | Audio waveform changes in the same selected slot with same pin and prompt → enhanced checkpoint reused with old audio | open (new) | 0 |

Counts are verified unsuccessful substantive fix attempts only. The B1/B2 fixes succeeded on their original material outcomes; B3 is distinct and has no submitted fix.

Critical-path check: yes — the source trace and same-slot counterexample isolate one specification clarification and one mock acceptance case. No live provider or render spike, private workflow inspection, or redesign is needed.

## Amendment change/no-change — after Round 2

Author: `h3-spec-amender-inline`, persistent inline document amender. This attribution is separate from the reviewer's history and does not approve or certify the amendment.
Date: 2026-11-28.
Artifact: [CA-01-specs.md](../specs/CA-01-specs.md), SHA-256 `0fa4c0f859a556c73c389bb4ba195170f0b9f09645ba09e8f04a72a9bddc63fe` → `90eb0aeef9fd688f4c26a63d38edc21251f6f5dc14bd0b89bafdde2c27b9e864`.

| Finding | Change / no-change | Locations |
|---|---|---|
| B3 | Changed. Versioned, per-clip render provenance binds effective selected linked or clip-local audio after overrides, and conditioning video soundtrack content where not already covered. It uses decoded waveform/sample rate or a reliable content identifier, not slot/offset/name/path alone, and excludes unused or shadowed inputs. Missing identity prevents reuse; no audio bytes or content digests leave the server. Replacing renderer-only audio with existing base inputs unchanged does not trigger a new proposal or invalidate approval of the unchanged prompts. Existing base edits, fixed selection/offsets, independent peer reuse, Validated hard-skip and unmarked Off reuse remain unchanged. AC3 specifies synthetic same-slot/offset/duration/model/prompt A→B replacements through linked and local paths; AC1 covers the formerly enhanced Off case and AC6 checks outbound privacy. | Key Decisions; Premise Register P-spec-12 ([`ref2va_independent.py:847–873`](../../../../../ref2va_independent.py#L847-L873), [`ref2va_independent.py:1004–1018`](../../../../../ref2va_independent.py#L1004-L1018)); Files Affected; Architecture Reference (base fingerprint, checkpoints, Off); AC1, AC3, AC4, AC6 |

No source, test or sketch was edited. No tests, provider, GPU or user media were used. Finding disposition remains with the independent reviewer.


## Round 3 — APPROVED-WITH-MINOR — sha256:90eb0aeef9fd688f4c26a63d38edc21251f6f5dc14bd0b89bafdde2c27b9e864

Reviewer: `h3-spec-reviewer`, same persistent DSH inline reviewer and address as Round 2, session `19b069f0-3f14-4c41-87e2-f02002c730ea`.
Independence (`independence_basis`): reviewer session and context separate from the author and amender; no role in authorship, amendment, or the decisions reviewed.
Model/route: `gpt-6.2-sol` via the DSH inline subagent (web profile); no substitution.
Date: 2026-11-28.
Reviewed artifact: [CA-01-specs.md](../specs/CA-01-specs.md) @ `90eb0aeef9fd688f4c26a63d38edc21251f6f5dc14bd0b89bafdde2c27b9e864` (canonical document hash verified). Production pin `b1ddb527eaabfbb315b0e1196f8227222a549e6f`; worktree tip `b8d23a4701d46ce6a0bbcae3cd4d900aa5d1ad3d` still differs only in the separate prerequisite autosave test.

### Reviewer verdict

**APPROVED-WITH-MINOR.** B3 is resolved at this exact document identity. No blockers or author questions remain. The previously deferred N6 sketch-only gap remains non-blocking; no standalone amendment or review is required for it. Closed findings are carried forward without reopening.

#### B3 verification

- [Per-clip checkpoint rules](../specs/CA-01-specs.md#L155-L157) require the effective selected audio content from the same per-clip snapshot used by conditioning, resolved after linked/local overrides and before computed reuse. A different waveform at an unchanged slot, offset and prompt now changes the required content identity; slot/offset/path/link alone cannot satisfy the contract. Used video soundtracks are included if not already covered; unused or shadowed inputs do not change the identity. Unavailable identity or older incomplete provenance denies reuse for that clip; an unavailable selected input gives an actionable error instead of stale output.
- [Base fingerprint and coverage](../specs/CA-01-specs.md#L143-L153) separate an unheard audio-content-only replacement from proposal validity: when proposal inputs are unchanged, no new provider request or re-approval is needed. Matching unvalidated peers keep their checkpoints; Validated clips hard-skip. [Off](../specs/CA-01-specs.md#L173-L175) applies the same current-version comparison only to marked enhanced checkpoints; legacy unmarked behavior stays unchanged.
- [AC1](../specs/CA-01-specs.md#L211) and [AC3](../specs/CA-01-specs.md#L217-L218) now exercise the original counterexample: synthetic A→B at the same slot/offset and unchanged prompts, with a render spy for the affected clip, peer reuse, lock preservation and zero additional provider calls. AC3 covers linked and clip-local sources plus unknown identity and unused/shadowed inputs. [AC6](../specs/CA-01-specs.md#L221) checks that audio data and identities/digests stay off the wire. [AC4](../specs/CA-01-specs.md#L219) still composes prepare, stale proposal-affecting edit, re-prepare, approval and render.

#### certification_scope

- New P-spec-12, at `b1ddb527eaabfbb315b0e1196f8227222a549e6f`: [ref2va_independent.py:834–873](../../../../../ref2va_independent.py#L834-L873) confirms Validated hard-skip and Full Batch computed reuse before audio preparation; [ref2va_independent.py:899–933](../../../../../ref2va_independent.py#L899-L933) confirms local video override suppresses its paired linked soundtrack, and local audio override replaces the selected AUDIO at the same slot with zero local offset. [ref2va_independent.py:1004–1035](../../../../../ref2va_independent.py#L1004-L1035) passes selected AUDIO, offsets and full-audio slot policy into audio preparation and feeds the result to conditioning. [extender.py:1993–2073](../../../../../extender.py#L1993-L2073) confirms source-dependent audio preparation; [extender.py:2375–2419](../../../../../extender.py#L2375-L2419) confirms paired soundtracks can feed conditioning. The P-spec-12 relative links resolve to the in-scope renderer. The verified pinned production files are unchanged; prior verified premises and boundaries carry forward from Round 2.
- Approval certifies this revision's specified B3 behavior and acceptance oracles, and consistency with the already-recorded decisions: fixed audio selection and offsets, separate proposal/clip identities, preserved Off/Validated paths, and no additional paid provider validation. It does not certify that the new behavior is implemented.

#### explicit_non_claims

- No private workflow, media, or credentials inspected; P-spec-07 remains prior user report and readback, not independent verification. No code/test execution, browser or live ComfyUI run, provider request or GPU render. No implementation, test/gate receipt, runtime performance, or media quality claim. N6 remains the previously deferred illustration-only issue, not a failure of the operative UI contract.

### Finding Continuity

| id | material_signature | severity | blocking label | failure scenario | status | verified fix-attempt count |
|---|---|---|---|---|---|---|
| B1 | Validation/lock state in the proposal fingerprint forces a re-proposal, approval rejection and re-render of other computed clips | major | blocking | Validate clip 1 after an Automatic render → paid re-call, clips 2–4 re-rendered; Review-first approval rejected | resolved (carried) | 0 |
| B2 | Generated `<Audio N>` tags change standalone audio selection/offsets; mixed-limit not pre-validated | major | blocking | 2 connected audios + full clip → generated dual tag → in-loop overflow after earlier clips sampled | resolved (carried) | 0 |
| N1 | Approval lifecycle (consume/clear) undefined; persisted approval blocks Queue after linked upstream change | minor | non-blocking | Approved render, change Prompt Library text → each Queue rejected stale until Refresh | resolved (carried) | 0 |
| N2 | Off reuses COMPUTED clips rendered from enhanced prompts while cards show user text | minor | non-blocking | Automatic → Off → clips keep LLM-prompt renders silently | resolved (carried) | 0 |
| N3 | No AC oracle for unsupported-combination / Prompt Pack rejection before network | minor | non-blocking | clip_by_clip + Automatic could reach the provider untested | resolved (carried) | 0 |
| N4 | Credential/destination configuration source unnamed versus proven picker contract | minor | non-blocking | Plan picks a new env var → user's working setup fails configuration | resolved (carried) | 0 |
| N5 | Review-only blocker message vs silent unspecified | minor | non-blocking | Message blocker shows Prepare as execution_error | resolved (carried) | 0 |
| N6 | Sketch transitions/states incomplete (mode switches, error, applied-prompt view, Refresh) | nit | non-blocking | Residual illustration-only gap; operative transitions and tests are specified | deferred (sketch only; operative_surface: no) | 0 |
| B3 | Effective selected audio content absent from per-clip render provenance; same slot and offset alias different audio | major | blocking | Audio waveform changes in the same selected slot with same pin and prompt → enhanced checkpoint reused with old audio | resolved | 0 |

B3's first submitted amendment resolves the material outcome; zero verified unsuccessful substantive fix attempts.

Critical-path check: yes — the scoped re-review closes the stale-audio spec gap. Proceed to planning against the exact approved identity; no spike or sketch-only revision is needed.
