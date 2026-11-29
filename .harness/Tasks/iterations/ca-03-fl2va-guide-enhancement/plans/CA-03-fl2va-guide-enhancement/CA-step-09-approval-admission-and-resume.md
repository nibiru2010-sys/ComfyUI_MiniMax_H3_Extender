# Step 09 — Revision-bound approval, admission counters and the resume snapshot

## Step metadata

- Plan step: 9 (id `CA03-09`)
- Wave: 2 (backend integration)
- Complexity: `frontier`
- Touches: `extender.py`, `tests/test_prompt_enhancement_flow.py`, `tests/test_fl2va_resume_snapshot.py`, `tests/test_prompt_enhancement_render.py`
- Depends on: step 08
- Dependency reason: `behavior+resource` — admission compares the head, the digest decision (07) and the applied frames (07/08); serializes on `extender.py` and, for the composed A5(ii) and Automatic oracles, on `tests/test_prompt_enhancement_render.py` after steps 06-07
- Parallel: none (level E of wave 2)

## Objective

Make publication and admission one revision-bound decision: an approval is admitted only for the exact current head triple, a terminal result publishes only when its carried triple still equals the head, a refusal leaves the last good record byte-identical as **Previous**, the inherited action plan keeps its exact call/publication/admission counters (including both lock/unlock branches, a one-clip Regenerate that keeps peer bytes and issues a fresh approval generation, and a paused response that costs exactly one started call), and Resume is one explicit action bound to a persisted snapshot with its revocation, one-shot and retry rules.

## Implementation Details

### File: extender.py (modify)

1. **The approval token binds the triple (D-11), and every submission carries the revision/fingerprint pair (D-11a).**
   - `_fl2va_approval_token(record) -> str` = sha256 over the canonical JSON of `{"v": 1, "revision": record.head_revision, "identity": record.record_identity, "generation": record.approval_generation}`;
   - the payload returns it as `approval_token` (a digest only); the browser submits it through the existing naked-digest `approval` carrier shape, which stays exactly as it is — the token *is* the revision binding, so an approval needs no extra carrier members;
   - admission compares the submitted digest against the freshly computed token for the **current head** with `hmac.compare_digest`, so an approval for an earlier revision is stale even when its text is byte-identical, and a record re-read after an edit mints a different token;
   - the **revision/fingerprint pair** on every *non-approval* submission and on Resume travels in the bounded additive carrier shape that step 05 owns (D-11a); this step consumes it, never redefines the grammar. A submission's `fingerprint` is recomputed from the resolved authored inputs and compared with the submitted value inside the same operation, and `fl2va_submission_verdict` then decides admit/advance/stale from the carried `revision` (step 05); a partial pair, a non-canonical digest or a pair on a Ref2VA request is refused with the unchanged carrier error class.
   - Every **issued** token is tested both ways: a token actually minted by an admitted proposal is accepted by a second admission and refused after any advance (revision, generation or identity), and a token issued for one mode is refused on the other mode's path.

2. **Admission boundary.** `_resolve_enhancement_execution` for FL2VA:
   - on an approval carrier, admits only when the parsed record is the head (read from disk in this pass), the digest matches the recomputed token, the plan state is admittable, and every requested clip is covered; it then returns the render decision whose immutable bundle is the record's accepted entries — the composed prompt **and** the resolved guide indices per clip (step 05's persisted entries) plus the image roster — so the renderer receives exactly what approval covered (R1-B3);
   - a stale approval returns `{"kind": "stale"}` with the closed change categories and **no** renderer, no sampler, no write and no head advance — the render inputs are still resolved (the hook cannot see staleness), which the tests assert explicitly as "resolved inputs, zero samples";
   - a **final** admission re-check runs immediately before `renderer(...)` is invoked in `_extend_enhanced`: the head is re-read and the token recomputed; a mismatch (an authored edit landed between the decision and the call) aborts with the stale outcome, so an edit before render admission invalidates admission and a later edit can never mutate the inputs of an already-admitted render;
   - a replayed request id is refused through step 05's replay rule before this check.

3. **Terminal results.** A terminal result carries its request identity and the triple it was computed for; it publishes and admits only when that triple equals the head exactly. An A→B→A edit sequence therefore retires the first A result (its revision is behind, and its token was recomputed away), and a delayed result can neither publish nor start an Automatic render. A refusal or invalid terminal result advances nothing and rewrites nothing: it releases the in-flight action and leaves the stored record byte-identical, exposed as **Previous** through `previous_proposal` (visible, labelled, `approvable: false`). Reload re-reads the persisted head and never promotes a stored record or a local flag to current; identical stored content is reactivated only by a backend action against the current revision — a Prepare resolving `reuse`, or a new Run — which issues a fresh `approval_generation`.

4. **Approval generation.** `fl2va_next_approval_generation(record)` (step 05) is called by every accepted publication, so a regeneration that returns byte-identical provider bytes still yields a new generation while the content-only per-clip reuse digest (step 07) is unchanged. The generation is **not** part of the reuse digest.

5. **The inherited action plan, counted.** The FL2VA path reuses `pe.action_plan` unchanged (`prompt_enhancement.py:722-773`) with the FL2VA store, and the counters stay: eligibility is every `validated == false` clip in card order; Prepare resolves `reuse`/`supplement`/`full`; a complete current record costs 0 calls and writes nothing; an empty eligible set costs 0 calls and publishes nothing; the write modes are `full`/`merge`/`replace`; Regenerate all is one deliberate fresh call per click; one-clip Regenerate requires a current complete proposal and replaces that entry atomically with peers byte-identical; Approve is 0 provider calls and 1 admission iff the proposal is the current head and complete; a repeated Prepare while complete is idempotent; an ordinary unapproved Queue never renders; a Validated clip whose checkpoint is missing still raises the existing hard error; **locking** a covered clip costs 0 calls and 0 admissions at the toggle and its entry stays admittable (a later Queue admits once and renders from cache with 0 samples); **unlocking** makes the clip eligible again and, while the proposal still covers it, the pre-unlock approval stays valid and admittable (1 admission, 0 samples) — it refuses as incomplete (0 admissions, 0 provider calls) only once the proposal no longer covers it; Off performs no enhancement admission at all.

6. **The resume snapshot.**
   - `fl2va_snapshot_block(...)` builds `{"schema": 1, "owner", "project_token", "mode", "head_revision", "record_identity", "approval_generation", "clip_ids", "timing": {clip_id: {"frame_count", "fps"}}, "seeds": {clip_id: seed}, "sampling": <effective sampling inputs>}` — the immutable admitted execution snapshot, written **once, before the first sample**, in the same atomic record write as the admission, and never rewritten per clip. It contains no path, no credential, no prompt text and no media. The completed-clip set is **not** a snapshot member: at resume time it is derived from the committed manifest segments (clip id, commit id and provenance read from the descriptor), so a crash cannot leave a "completed" list that disagrees with the cache (amended D-5 / R1-B9). A snapshot whose head/record/generation no longer match is refused, and a clip whose descriptor is `unknown` or whose commit id is absent is treated as unfinished, never as completed.
   - `resume_id(record) -> str` — a digest over the whole snapshot block, which is the value the payload exposes as `snapshotId` and the FE returns on Resume (through the bounded `resume` carrier shape, step 05).
   - `resolve_resume(record, *, submitted_id, current_inputs) -> Mapping` — pure verdict: `{"kind": "refuse", "reason": "missing"|"invalid"|"mismatch"}` when the snapshot is absent, unreadable, its `resume_id` differs, or any bound member differs from the current inputs (owner, project token, mode, head revision, record identity, approval generation, ordered clip ids, aligned timing, effective seeds, effective sampling inputs), or when the derived completed set contains a descriptor that is no longer committed; `{"kind": "resume", "completed": [...], "pending": [...]}` only when every member matches. A refusal happens before any sampler call, spends nothing and returns "interrupted run can no longer be resumed — run again".
   - **Revocation** (the snapshot cleared in the same atomic write as its cause): any authored edit, guide-mode toggle, mode/project/workflow switch, new approval, new Run, or publication for a newer revision — every one of those is already a record write, so the clear is in that same write and cannot tear.
   - **One-shot per admitted execution:** a second Resume while one is in flight is refused and the control is disabled (`resume_available: false` with the reason); a failed Resume leaves the snapshot recoverable and retryable while still valid; a successful Resume clears it. An approval never resumes, an ordinary Queue or Automatic Run never resumes implicitly, and a new Run always starts fresh and revokes the snapshot.
   - After reload an invalid snapshot surfaces the same refusal message with the control disabled.

7. **The typed payload members.** `_enhancement_payload` gains `revision` (int), `approval_generation` (int|null), `approval_token` (string digest, empty when no current approval), `plan_state` (one of `pe.FL2VA_PLAN_STATES`; Automatic uses the nine `automatic-*` members with no `automatic-ready`; missing state is reported as `stale`, never `ready`), `snapshot_id` (string|null; `null` ⇒ Resume disabled), `requested_clip_ids` (ordered), and `previous_proposal` (`{identity, entries}` or null with `approvable: false`). Every member is a closed-vocabulary token, an integer or an opaque digest — never prompt text beyond the already-sanctioned entries, never a raw provider body, path or credential.

8. **Unchanged:** the Ref2VA path's approval comparison (`pe.approval_matches` on the proposal identity), the Ref2VA action plan counters, the render/blocked result shapes, the Off paths, and every route from step 05 except the single-hit extension of the declaration response.

### Files: the tests

- `tests/test_fl2va_resume_snapshot.py` (create): the snapshot binding/revocation/one-shot matrix.
- `tests/test_prompt_enhancement_flow.py` (modify): `test_action_plan_counters` and `test_unlock_keeps_covered_approval_admittable` (named successors) plus the paused/late-response case.
- `tests/test_prompt_enhancement_render.py` (modify, additively): the composed A5(ii) oracle `test_reuse_digest_composed_fixed_index_change_misses`, the Automatic-fresh-run counters and the issued-token cross-mode replay, because those need the conditioner/sampler seam and the real renderer. The file is serialized after steps 06-07 by the depends chain (06 → 07 → 08 → 09).

## Files to Create/Modify

| File | Action |
|---|---|
| `extender.py` | modify |
| `tests/test_fl2va_resume_snapshot.py` | create |
| `tests/test_prompt_enhancement_flow.py` | modify |
| `tests/test_prompt_enhancement_render.py` | modify (additive: three new tests, no existing assertion edited) |

## Unit Test Requirements

Categorization: TestType `unit` for the pure token/verdict functions and `integration` for the admission counters and the snapshot lifecycle (real record store + doubled transport/sampler); Speed `fast`; Determinism `deterministic`; `tmp_path` cache roots; no quarantine.

### RED first (required before any implementation)

1. Author `test_action_plan_counters`, `test_unlock_keeps_covered_approval_admittable` and `test_resume_snapshot_binding_and_revocation` first.
2. Run `python -m pytest tests/test_prompt_enhancement_flow.py tests/test_fl2va_resume_snapshot.py -q -k "counters or unlock or resume"` and record RED: the resume module does not exist, the FL2VA counters cannot admit anything because the FL2VA admission token and the FL2VA store routing are absent, and the unlock branch has no FL2VA record to keep valid.
3. Implement, then confirm GREEN, and re-run the whole Ref2VA flow module to prove its counters did not move.

### Test Scenarios

1. **`test_action_plan_counters`** (named successor). Every action-plan row asserted with provider-call, publication, admission and status counters through the FL2VA store: Prepare over a complete current record (0 calls, no write, `ready`); Prepare with one newly eligible clip (1 call, supplement write); repeated Prepare while complete (0 calls, no write, idempotent); an empty eligible set (0 calls, nothing published); Regenerate all (1 fresh call per click); one-clip Regenerate (1 call, peers byte-identical, new approval generation, old approval stale); Approve (0 calls, exactly 1 admission, render); a repeated Approve of the same token (0 calls, refused as replay, 0 admissions); a Validated clip with a missing checkpoint (0 provider calls, then the existing hard error on the render path); Off (0 admissions).
2. **`test_unlock_keeps_covered_approval_admittable`** (named successor). Lock a covered clip: 0 calls and 0 admissions at the toggle, the entry stays admittable, a later Queue admits once and renders from cache with 0 samples. Unlock: the clip is eligible again and, while the proposal covers it, the pre-unlock approval is still valid and admittable with 1 admission and 0 samples; only once the proposal no longer covers the clip does it refuse as incomplete with 0 admissions and 0 provider calls, and the refusal requires Prepare.
3. **Paused / late response.** A paused fake response released **after** an authored edit or a newer action: the execution has already cost exactly one started provider call, the late result is rejected with **zero additional** provider calls and zero sampler calls, no write and no export; an asset replacement and an early completion behave the same; the retried key is retired so a late payload cannot be consumed by a later action.
4. **Identical-bytes regeneration.** Regeneration returning identical provider bytes yields a new approval generation while the content-only reuse digest is unchanged, and the pre-regeneration approval (and its token) is refused with zero calls and zero admissions, resolving render inputs but never sampling.
5. **`test_resume_snapshot_binding_and_revocation`** (named successor). After an interrupt that committed one clip: Resume against the admitted snapshot keeps the completed clip and the unfinished clip's effective inputs, spending **zero provider calls**; the completed set is derived from the committed manifest descriptors, so a snapshot whose completed clip's descriptor was dropped or marked `unknown` treats it as **unfinished** (it is not resumed from a torn or uncommitted write). A snapshot whose `snapshotId` differs, whose owner/project token/mode/head/record/approval/ordering/timing/seed/sampling input differs, or which is unreadable, refuses before sampling with zero calls, zero samples, no render and the "run again" message. An absent snapshot refuses identically.
6. **`test_reuse_digest_composed_fixed_index_change_misses`** (A5(ii), moved here from step 07 because it needs admission). The fake provider returns identical bytes both runs; only one **Fixed** guide's authored index differs (131 in the first run, 132 in the second), so the composed text changes (`[G1 @ 5.46 s]` → `[G1 @ 5.50 s]`). Prepare composes the new final text, the approval admits it, the computed decision **misses**, the conditioner spy receives both the changed emitted text and the new index 132, and the unchanged peer clip reuses. Only this case asserts that the emitted text changed; step 07's seam tests assert only the digest mechanics.
7. **Automatic fresh run (A4 counter half, moved here from step 06 because it needs admission).** With `mode="automatic"` and a fresh admitted run token: exactly one fake provider request; the sampler is invoked only after an accepted full `ok` answer; a refused, an incomplete and an invalid answer each produce zero renderer and zero sampler calls and no replacement record; a redelivered terminal token produces zero additional calls through the FL2VA store's terminal markers.
8. **Issued-token replay across modes (`test_issued_approval_replay_across_modes_is_refused`).** A token actually minted by an FL2VA admission is refused on the Ref2VA path and vice versa, with zero calls, zero samples, no write, no admission and no head advance; the matching same-mode issued token is admitted. This complements step 06's seeded seam-level replay case (R1-B6/R1-B8).
9. **Revocation matrix.** Each of: an authored edit, a guide-mode toggle, a guide add/replace/remove, a mode switch, a project switch, a workflow switch, a new approval, a new Run, and a publication for a newer revision — clears the snapshot, and a Resume afterwards refuses with the disabled control and a stated reason.
10. **One-shot and failure.** A second Resume while one is in flight is refused and the control disabled; a failed Resume leaves the snapshot recoverable and retryable while still valid; a successful Resume clears it; an ordinary Queue and an Automatic Run never resume implicitly; a new Run starts fresh and revokes; an approval never resumes.
11. **Reload.** After a reload with an invalid snapshot the payload reports the refusal message and `snapshot_id: null` with the control disabled; a valid one still offers Resume.
12. **Admission after an edit (the final re-check).** An edit that lands between the decision and the renderer call aborts with the stale outcome: zero sampler calls, byte-identical record, no admission — and an edit that lands **after** an admitted render's first sample does not mutate that render's inputs (the recorded conditioner arguments stay those of the admitted proposal).
13. **Typed members.** `revision`, `approval_generation`, `approval_token`, `plan_state`, `snapshot_id`, `requested_clip_ids` and `previous_proposal` are present with closed-vocabulary/integer/digest types only; a missing plan state reports `stale`; an Automatic payload uses exactly nine `automatic-*` members and never `automatic-ready`; `previous_proposal` is labelled and never approvable.

### Dependencies to Mock

The provider transport (paused and unpaused), the renderer, the sampler spy and the conditioner spy. The record store, the token computation and the admission decision run real.

### State Verification

After every stale/refusal outcome the FL2VA record file is byte-identical, `head_revision` unchanged and no `.tmp` residue exists; the snapshot member is read back from disk after each revocation; the sampler counter is 0 on every refusal and exactly 1 per admitted clip.

### Run Command

```
python -m pytest tests/test_fl2va_resume_snapshot.py tests/test_prompt_enhancement_flow.py -q
python -m pytest tests -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal -q
python -m pytest tests -m "veryslow and not quarantine" -q
```

Every command above is a development run, not a gate receipt; a receipt-bearing run (any result recorded as evidence) follows D-16: one isolated child environment (`HOME`/`USERPROFILE`, `XDG_CACHE_HOME`, `TORCH_HOME`/`HF_HOME`, `TMP`/`TEMP` and the ComfyUI user root inside one run-temp root), **no** credential variable in the child, `H3_EXTENDER_SOURCE` pointed at the clean worktree, and a clean `git status --porcelain` with the delivered commit named. Step 15 reads such a receipt back and never re-runs the gate to substitute for a missing one.

## Test Ownership

group: fl2va-admission-resume
action: create
contracts: A3 (every action-plan row with counters, arrival/idempotency/staleness, paused response), A5 (resume binding, revocation, one-shot)
files: tests/test_fl2va_resume_snapshot.py

group: fl2va-admission-counters
action: modify
contracts: A3 (action plan counters, both lock/unlock branches)
files: tests/test_prompt_enhancement_flow.py

unit: py-fl2va-admission-resume
covers: extender.py (the FL2VA approval token and its admission re-check, the submission revision/fingerprint comparison, the terminal-result triple comparison, Previous/reactivation, the action-plan counters over the FL2VA store, the resume snapshot block/verdict/revocation/one-shot rules, the typed payload members, the immutable render bundle)
consumers: the frontend states and declaration sender (step 12), the guide-strip display (step 10), the A3 offline lane (16), the docs (14)
build-units: tests/test_fl2va_resume_snapshot.py, tests/test_prompt_enhancement_flow.py, tests/test_prompt_enhancement_render.py

**Affected test paths:** `tests/test_fl2va_resume_snapshot.py` (mode: add), `tests/test_prompt_enhancement_flow.py` (mode: add), `tests/test_prompt_enhancement_render.py` (mode: add).

## Acceptance Criteria

1. An approval is admitted only for the current `(revision, record identity, approval generation)`, and a terminal result publishes/admits only when its carried triple equals the head; an A→B→A sequence retires the first A result.
2. A refusal or invalid terminal result writes nothing, leaves the record byte-identical and exposes it as Previous (visible, never approvable); reload never promotes it; only a backend action against the current revision reactivates identical stored content with a fresh approval generation.
3. Every action-plan row holds its declared provider-call, publication, admission and status counters, including both lock/unlock branches, the two Regenerate scopes, idempotent Prepare, the Validated-missing-checkpoint hard error and the Off zero-admission rule.
4. A regeneration returning identical bytes yields a new approval generation while the content-only reuse digest is unchanged, and the superseded approval is refused with zero calls and zero admissions.
5. A paused response released after an edit or a newer action costs exactly one started call and is rejected with zero additional calls, zero samples, no write and no export.
6. Resume is admitted only for a snapshot whose every bound member matches the current admitted execution, refuses before sampling with zero provider calls otherwise, is revoked by every listed event, is one-shot per execution, retryable after failure, cleared on success, and never implicit; its completed set is derived from the committed manifest descriptors, so a torn or uncommitted descriptor is treated as unfinished.
7. The typed payload exposes only closed-vocabulary tokens, integers and opaque digests, reports a missing plan state as stale, and never marks Previous as approvable.
8. An issued approval token is admitted once for its own head and refused after any revision/identity/generation advance and on the other mode's path; the non-approval submission pair (revision + fingerprint) and the Resume snapshot shape are carried in the bounded D-11a grammar, with a partial pair refused.
9. The composed A5(ii) flow changes the emitted timestamp (131 → 132 on a Fixed row with unchanged provider bytes), the computed decision misses and the conditioner receives the new text and index, while the peer reuses; the Automatic fresh run spends exactly one request and samples only after an accepted full result.
10. The Ref2VA approval, action plan and refusal behaviour are unchanged, and Off performs no enhancement admission.
11. The Python suite is green with zero failures and zero collection errors.

## Premise references

G1 (aligned timing in the snapshot), G4 (the Validated hard error path), G5 (the reuse decision the counters observe), G6 (the render handoff the re-check precedes), G7 (the gate that precedes all of this), the manifest commit path at `fl2va_engine.py:1475-1499` (the derived completed set). Spec: `## Approval, revision, and arrival` (advance order, arrival, content-as-well-as-revision, terminal tokens, failure and reload, atomic review, the action plan), `## Cache, provenance, and resume` (Resume), `## Load, sample, and admission` (No-load, admission boundary, failure accounting), `## Resolved invariants` 5 and 8, A3, A5, A4; plan-index D-11 (the approval token) and D-11a (the bounded carrier extension).

## Boundary declaration

Durable/stateful boundary: **the FL2VA record** (head, approval generation, coverage, entries, `applied`, `snapshot`, processed request ids) — one bounded atomically written file per owner, and the **FL2VA cache manifest** read to decide admission. This is a persistence/ownership/retry-triggered route, so the composition oracle is consumer-side: after each action the test re-reads the record from disk and asserts the persisted head/revision/generation/byte equality, and asserts the sampler/side-effect cardinality; the one permitted boundary fake is the provider transport (with its paused variant), while the record store, the token comparison and the admission decision stay real. Every refusal path is asserted to leave the stored bytes untouched, and all deletes remain confined to the run temp root or the caller's cache root.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | every existing test in `tests/test_prompt_enhancement_flow.py` other than what the additions cover: the Ref2VA prepare/regenerate/approve counters, the carrier tests, the cache-set payload tests, the seed-advance tests, the lazy-hook tests and the new step-05 scope cases; the Ref2VA approval comparison; the Off paths; and the render-seam suite |
| Adds | `test_action_plan_counters`, `test_unlock_keeps_covered_approval_admittable`, `test_resume_snapshot_binding_and_revocation` (named successors), `test_reuse_digest_composed_fixed_index_change_misses` (A5(ii)), the Automatic-fresh-run counters, `test_issued_approval_replay_across_modes_is_refused`, the paused/late-response case, the identical-bytes regeneration case, the revocation matrix, one-shot/failure/reload, the post-decision edit re-check, the submitted revision/fingerprint pair cases and the typed-member matrix |
| Harness-change | none (consumes step 04's fixtures) |
| Quarantine | none |

## Rollback

Reverting removes the FL2VA approval token, the admission re-check, the resume snapshot and the typed members; the FL2VA path then has no admittable approval, so an FL2VA enhanced render simply cannot be started (the safe direction) while the Off paths and Ref2VA are untouched. A snapshot written by this step is an inert record member for a reverted build; nothing else reads it. Revert order: step 12's state rendering, then step 10's display, then this step.
