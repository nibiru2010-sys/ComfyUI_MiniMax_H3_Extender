# Step 03 — Merged-schedule feasibility, cue grammar and the local pre-request gate

## Step metadata

- Plan step: 3 (id `CA03-03`)
- Wave: 1 (pure contract layer)
- Complexity: `expert`
- Touches: `prompt_enhancement.py`, `tests/test_fl2va_schedule_validation.py`
- Depends on: step 02
- Dependency reason: `resource` — same `prompt_enhancement.py` file
- Parallel: none (level C of wave 1)

## Objective

Make an enhanced FL2VA request un-sendable unless its schedule and its cue grammar are locally legal, in **two separately owned passes** (review finding R1-B3): (a) a **pre-request** authored/feasibility pass over the persisted Fixed + movable rows in card order — interior bounds for Fixed rows, duplicate row identity, contradictory order, an actual First/Last anchor collision, and the existence of a legal placement for the movable count — decided after the clips payload is decoded and before any environment read or POST, so an infeasible authored schedule sends **zero online requests**; and (b) a **post-response** merged-series pass that places the provider-chosen movable indices, re-checks bounds/order/17-frame gaps across the whole Fixed + movable series, applies the closed `[G<n>]` cue grammar with exactly-once tokens in card order and no raw time/frame assertion, and substitutes the timestamp materialized from each validated integer index — decided after exactly one POST and before anything is published or reaches conditioning. The two passes have distinct oracles; a provisional placement never reaches conditioning and is never persisted.

## Implementation Details

Pure functions over the decoded answer and the resolved clip facts. No provider call, no environment read, no file I/O, no `extender` import. The **call-site wiring** is owned elsewhere and is named here so the two passes cannot be conflated: the pre-request authored pass is wired by step 08 (after the clips payload decode, before any credential read, request build or POST), and the post-response pass by step 05 (after the single POST and its typed decode, before publication or admission). This step owns only the decision functions and their closed vocabulary.

**Spec note (recorded, not edited).** Spec §Timing line 54 says the merged-schedule validation runs "after decode and before any credential read". That is only possible for the **authored** series: a provider-chosen movable index does not exist until the reply arrives, so the merged series can only be validated after the one POST. The plan therefore splits the sentence into the two passes above; A2's "local infeasibility sends zero online requests" is discharged by the pre-request pass, and the post-response pass guarantees that nothing is published, admitted or conditioned on when it refuses. This is a plan-level decision for the orchestrator (see `plan_index.json` D-13a); no spec edit is made here.

### File: prompt_enhancement.py (modify)

1. **Constants (additive).**
   - `FL2VA_MIN_GUIDE_GAP_FRAMES = 17` — the approved guide-to-guide and guide-to-Fixed minimum spacing.
   - `CUE_TOKEN_PATTERN = re.compile(r"\[G(\d+)\]")` — the only accepted beat-token family.
   - `FOREIGN_BRACKET_PATTERN` — matches any other `[`-delimited token family the answer may not invent (`[Subject n]`, `[Video n]`, `[Audio n]`, `[Picture n]`, `[G#]`, `[g1]`), used for the undeclared-token refusal.
   - `RAW_TIME_ASSERTION_PATTERNS` — the closed set of explicit assertions a generated prompt may not make: `\d+(?:\.\d+)?\s*s\b` (an `N.NN s`/`N s` timestamp), `\bframe\s*\d+`, `#\d+`.
   - `CUT_KEYS = ("cuts",)` and `CUT_TOKEN_PATTERN` (`[Cut…]`/`[cut…]`) — no free-standing cut exists, so any cut key, cut token or independent cut time is invalid.
   - `PLACEHOLDER_PATTERN` — unresolved template placeholders (`{{`, `}}`, `${`, `<%`, `%s`, `%d`, `{0}`, `{guide…}`, `TODO`, `FIXME`).
   - `FPS = 24` (already restated in step 01; reused here for the substitution formatter).

2. **`resolve_guide_index(frame_idx, frame_count) -> int`** — the one resolution rule: a non-negative authored index resolves to itself; a negative one resolves to `frame_count + frame_idx`. Out of `0..frame_count-1` is refused by the caller, never clamped here. This mirrors the conditioner's own resolution (`fl2va_engine.py:1318`) so the plan and the renderer cannot disagree.

3. **`validate_fl2va_authored_schedule(clips, *, frame_counts, anchors) -> Mapping[str, Any]`** — the **pre-request** pass, pure and free of any provider value:
   - Inputs: the ordered clips with their persisted rows (each `{guide_id, frame_idx, timing_mode}` in card order) and the aligned `frame_count` per clip; `anchors` states, per clip, whether a First and/or a Last image is present (a row may not sit on `0` or `frame_count−1` **only when that anchor actually exists**).
   - Refusals, each raising `ValidationError("schedule", <bounded message naming the clip and the offending row ids>)`: a duplicate `guide_id` inside one clip (ids are per-clip in this delivery; no cross-clip uniqueness is asserted); an authored Fixed index resolving outside `1..frame_count−2` (a negative authored value is legal only when it resolves inside the interior); contradictory order between two Fixed rows; an authored Fixed row on a frame an actual First/Last anchor occupies; and **infeasibility of the declared movable count** — the forward scan places each movable row at its earliest legal index (≥1, at least 17 frames after the previous placed row, ≤ `frame_count−2`, skipping actual anchor frames) **without using any provider value**, so a schedule whose declared number of movable rows cannot be placed at all is refused here.
   - On success returns `{"feasible": True, "lower_bounds": {clip_id: [int, ...]}}`: the earliest legal bound per movable row in card order, which the post-response pass uses as its lower bound. It never returns a placement, so nothing provisional exists to leak downstream. This is the only pass that can discharge A2's "local infeasibility sends zero online requests".
   - Zero-guide clips, Fixed-only clips and an empty series are legal.

4. **`validate_fl2va_schedule(clips, *, provider_frames, frame_counts, anchors) -> Mapping[str, Any]`** — the **post-response** merged-series decision, pure:
   - places the provider-chosen `provider_frames` (one integer per movable guide id, already type-checked by step 02's member table) into the series in card order, then re-validates the **whole** Fixed + movable series: interior bounds `1..frame_count−2`, strictly increasing, at least `FL2VA_MIN_GUIDE_GAP_FRAMES` frames between neighbours (Fixed and movable alike), no row on an actual First/Last anchor, and no provider value below the pre-request `lower_bounds` entry for its row;
   - a Fixed row that the merged series cannot accommodate (a schedule legal only as the provider-returned subset) is refused: the scan always covers the whole series in card order;
   - a failed scan raises `ValidationError("schedule", …)` naming the clip and rows and returns no placement at all (the provisional one is discarded, never returned, never persisted);
   - on success returns `{"resolved": {clip_id: [{"guide_id", "frame_idx", "timing_mode", "resolved_index"}...]}, "merged": [...]}` in card order, where `resolved_index` is the integer the conditioner will use. This step persists nothing; step 05 stores the accepted result in the same atomic record write as the proposal, and only after this function and the cue validator both accept.

5. **`validate_fl2va_cues(prompt_text, *, clip_id, guide_rows) -> str`** — the closed cue grammar over `integrated_multimodal_description`:
   - every declared `guide_id`'s beat token `[G<n>]` appears **exactly once**, in card order; `<n>` is the row's 1-based card position;
   - refusals (`ValidationError("cues", …)` naming the clip and the row): a missing token, an unknown token, a repeated token, a misplaced token (out of card order), any undeclared bracket token, any raw time/frame assertion from `RAW_TIME_ASSERTION_PATTERNS`, a second schedule block (a second contiguous run of declared tokens, or a second `[G1]`), an unresolved placeholder, an undeclared `<Picture n>`/`<Subject n>`/`<Video n>`/`<Audio n>` tag, and any `cuts` key or cut token;
   - an isolated `[G…]`-like fragment inside ordinary prose is still an undeclared/unknown token, so it is refused rather than ignored; ordinary dialogue or an isolated *word* (no bracket) never matches.
   - Returns the prompt text unchanged when legal (the substitution is a separate function so the two decisions stay independently testable).

6. **`compose_fl2va_prompt(prompt_text, *, guide_rows) -> str`** — the server substitution: each validated `[G<n>]` token becomes `[G<n> @ <seconds> s]` with `<seconds> = f"{resolved_index / FPS:.2f}"` (114 → `4.75`, 132 → `5.50`, 264 → `11.00`). The substitution form is **D-9** in the plan index and is a **visible-copy decision handed to the caller**: the orchestrator confirms the exact visible form when the plan is approved, and a different spelling changes only this formatter plus A5(ii)'s emitted-text assertion. No spec amendment is needed to select a conforming spelling. The authoritative value remains the integer index; `compose_fl2va_prompt` is applied only after `validate_fl2va_cues` and `validate_fl2va_schedule` both accept, so the accepted guide and the substituted time agree by construction. No regex is used to claim narrative consistency and no second model pass exists.

7. **`fl2va_post_response_validation(...)`** — one entry point for the post-response chain: takes the decoded `FL2VAAnswer` entries plus `frame_counts`/`anchors`, runs `validate_fl2va_schedule`, `validate_fl2va_cues` and `compose_fl2va_prompt`, and returns the final per-clip prompt text plus the resolved indices **or raises before returning**, so a refused answer publishes nothing, admits nothing and reaches no conditioner. It reads no environment at all (it cannot reach the credential even by accident). Its pre-request counterpart is `validate_fl2va_authored_schedule`, which takes no answer and no provider value.

8. **Unchanged:** `validate_entries` (tag/local prompt validation) stays for the Ref2VA path and keeps running for FL2VA's declared picture/Subject tags; the request builders and the parser are untouched by this step.

### File: tests/test_fl2va_schedule_validation.py (create)

A new pure test module for this contract. It imports `prompt_enhancement` exactly as the sibling modules do (repository root on `sys.path`, no ComfyUI host, no browser) and builds its cases as plain data: no fixture module dependency, so this step stays runnable independently of step 04.

## Files to Create/Modify

| File | Action |
|---|---|
| `prompt_enhancement.py` | modify |
| `tests/test_fl2va_schedule_validation.py` | create |

## Unit Test Requirements

Categorization: TestType `unit`; Speed `fast`; Determinism `deterministic`; new unit declared below; no quarantine.

### RED first (required before any implementation)

1. Author the module first with the scenario list below; run `python -m pytest tests/test_fl2va_schedule_validation.py -q` and record RED in two classes: creation sanity (`AttributeError`/`ImportError` for the new names — not behavioural evidence) and assertion-level falsification (the boundary cases below have no implementation to run, so each family's expected refusal/acceptance is unproven).
2. For each refusal family, confirm the RED failure is the missing implementation and not a typo'd fixture: the case must fail on the missing callable, not on a mis-typed input.
3. Implement, then confirm GREEN, and re-run `python -m pytest tests/test_prompt_enhancement.py -q` to prove nothing in the existing contract moved.

### Test Scenarios

1. **Frame-count boundary pair.** For a 362-frame clip (`frame_count-2 == 360`), a movable row at 360 is legal, at 361 is refused, at 0/361 as Fixed is refused, and a Fixed authored `-1` resolves to 361 (outside the interior) and is refused while `-2` resolves to 360 and is legal; a Fixed authored `-3` resolves to 359 and is legal.
2. **Gap boundary.** Two movable rows 17 frames apart are legal and 16 apart are refused; a Fixed row between two movable rows participates in both gaps; a guide 17 frames from the interior edge but only 5 from an actual First anchor is legal (the endpoint rule is collision-only) while a guide exactly on the First frame (0) or the Last frame (`frame_count-1`) is refused — and the same on-frame case with **no** anchor present is refused by the interior bound instead (so the test proves which guard fires, not just that something failed).
3. **Order and identity.** Duplicate `guide_id` inside one clip refused; a later card row resolving earlier than its predecessor refused; strictly increasing accepted; a reordered-but-increasing series accepted only in the order the rows appear (the scan uses card order, not sorted order).
4. **Pre-request feasibility (no provider value).** A schedule legal only as the provider subset (movable rows fit among themselves, but an intervening Fixed row makes the merged series illegal) is refused by the post-response pass, and the pre-request pass rejects an authored Fixed row that cannot coexist with any placement of the declared movable count; an infeasible authored schedule — three movable rows in a **22-frame** clip (`_duration_to_frames(0.9375) == 22`; interior `1..20`, so three rows at the 17-frame gap cannot be placed) — is refused by `validate_fl2va_authored_schedule` with zero provider calls; a feasible schedule returns `lower_bounds` that the post-response pass then honours, and the resolved indices it produces are strictly increasing with the required gaps. The pre-request pass must never be given a provider value: its signature has no place for one.
4b. **Two passes, two oracles (R1-B3).** `validate_fl2va_authored_schedule` accepts a series whose Fixed rows are legal and whose movable count fits, and returns bounds only; `validate_fl2va_schedule` rejects the same series when the provider's actual values violate a bound, a gap or an anchor. A provider index below the pre-request bound is refused, and a provider index that merely differs from the earliest legal index is accepted when the merged series stays legal — proving the pre-request scan never substitutes its own placement for the provider's chosen index.
5. **Cue grammar.** Happy path: three declared tokens once each in card order, with ordinary dialogue containing an isolated word that looks like a token-free phrase, accepted unchanged. Refusals, one case each: missing token, unknown `[G7]`, repeated token, misordered token, undeclared `[Subject 2]`/`[Audio 3]`/`[Picture 1]`, a raw `11.00 s` / `frame 264` / `#264` assertion, a second schedule block, an unresolved `{{guide2}}` placeholder, a `cuts` key in the answer and a `[Cut 1]` token.
6. **Substitution.** `compose_fl2va_prompt` turns `[G1]`,`[G2]`,`[G3]` with resolved indices 114/132/264 into `4.75 s`/`5.50 s`/`11.00 s` spellings, leaves the rest of the text byte-identical, and the substitution is applied **only** after both validators pass (a case where cue validation fails must never reach substitution, asserted through the entry point's exception path). The 114/132/264 values are **frame indices inside a 362-frame clip**, not durations: at 24 fps their timestamps are `114/24 = 4.75`, `132/24 = 5.50`, `264/24 = 11.00`, and the step asserts no duration→frame arithmetic anywhere.
7. **Local gate ordering.** `fl2va_post_response_validation` raises before returning on every refusal family, so the caller cannot publish or send; a legal input returns the composed prompts and the resolved indices; `validate_fl2va_authored_schedule` refuses before any provider value exists; neither function reads environment (a raising-env mapping is asserted to be untouched) and neither writes a file.
8. **No provider, no host.** The module is importable and every case runs with no transport, no `comfy`/`torch`, no `tmp_path`.

### Dependencies to Mock

None. The entry point takes values only; no filesystem, no environment, no network.

### State Verification

No state is produced: the validators return values or raise. The one asserted invariant is that an infeasible schedule returns no placement (so nothing downstream can send it).

### Run Command

```
python -m pytest tests/test_fl2va_schedule_validation.py -q
python -m pytest tests/test_prompt_enhancement.py -q
python -m pytest tests -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal -q
python -m pytest tests -m "veryslow and not quarantine" -q
```

Every command above is a development run, not a gate receipt; a receipt-bearing run (any result recorded as evidence) follows D-16: one isolated child environment (`HOME`/`USERPROFILE`, `XDG_CACHE_HOME`, `TORCH_HOME`/`HF_HOME`, `TMP`/`TEMP` and the ComfyUI user root inside one run-temp root), **no** credential variable in the child, `H3_EXTENDER_SOURCE` pointed at the clean worktree, and a clean `git status --porcelain` with the delivered commit named. Step 15 reads such a receipt back and never re-runs the gate to substitute for a missing one.

## Test Ownership

group: fl2va-schedule-cue-validation
action: create
contracts: A2 (local infeasibility sends zero online requests, exact frame integers, forged/duplicate/cue cases), invariant 1, invariant 4 (cue part)
files: tests/test_fl2va_schedule_validation.py

unit: py-fl2va-schedule-cue
covers: prompt_enhancement.py (`resolve_guide_index`, `validate_fl2va_authored_schedule`, `validate_fl2va_schedule`, `validate_fl2va_cues`, `compose_fl2va_prompt`, `fl2va_post_response_validation`, the gap/cue/assertion vocabularies)
consumers: the pre-request wiring in extender.py (step 08: after the clips decode, before any credential read or POST), the post-response wiring (step 05: after the single POST and decode, before publication/admission), the record entries carrying resolved indices (step 05), the conditioner handoff (step 06), the FE display (step 10), A5(ii)'s emitted-text assertion (step 09)
build-units: tests/test_fl2va_schedule_validation.py

**Affected test paths:** `tests/test_fl2va_schedule_validation.py` (mode: add).

## Acceptance Criteria

1. The **pre-request** pass validates the authored/Fixed rows and the feasibility of the declared movable count after the clips decode and before any environment read, so a locally infeasible authored schedule sends zero online requests.
2. The **post-response** pass validates the whole Fixed + movable series in card order, not only the provider-returned subset; a schedule legal only as the provider subset is refused, and the pre-request pass's bounds are honoured without ever substituting the scan's own placement for the provider's chosen index.
3. Interior bounds `1..frame_count-2`, strictly increasing order, the 17-frame gap between neighbours, duplicate-id refusal, invalid Fixed-index refusal and an actual-anchor collision are each enforced and each reported with the clip and row ids.
4. An infeasible pass returns no placement, so a provisional schedule can never reach conditioning or be persisted.
5. The cue grammar accepts exactly-once declared tokens in card order and refuses missing/unknown/repeated/misplaced tokens, any undeclared bracket token, any raw `N.NN s`/`frame N`/`#N` assertion, a second schedule block, an unresolved placeholder, undeclared picture/Subject/Video/Audio tags, and any cut key or cut token.
6. The substituted timestamp is materialized from the validated integer index at 24 fps (`index/24`, never a duration→frame conversion) and is applied only after validation, so the accepted guide and the prompt time agree by construction.
7. The post-response entry point raises before returning on every refusal, so a refused answer publishes nothing, admits nothing and reaches no conditioner; neither entry point reads the environment or writes a file.
8. The Python suite is green with zero failures and zero collection errors.

## Premise references

G1 (alignment/24 fps: `extender.py:126,241-254`), G2 (the conditioner's own resolution and out-of-range `ValueError`: `fl2va_engine.py:1318-1322`), G4 (guide cap and row shape: `extender.py:159,3014-3037`), G10 (parser context where the answer is decoded). Spec: `## Timing, guide rows, and schedule` (Resolved indices, Merged-schedule validation), `## Response grammar and refusal` (Cue grammar, Status precedence note), `## Resolved invariants` 1 and 4, A2, A5(ii), D-8/D-9 in the plan index.

## Boundary declaration

Durable/stateful boundary: **none.** All functions are pure value transforms and raise typed errors. They neither read nor write the FL2VA record, the cache root, the environment or the network; the "zero online requests" and "nothing published" guarantees are properties of the two call sites named above (step 08 pre-request, step 05 post-response), and this step states the ordering contract in each entry point's docstring so a wiring cannot silently invert it. The `lower_bounds` handoff is the boundary object between the passes: it carries numbers only, never text and never a provider value.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | every existing test in `tests/test_prompt_enhancement.py` (in particular `validate_entries` tag validation, which keeps running for FL2VA's declared picture tags) and every existing FL2VA cache/conditioner test; the existing `MAX_FL2VA_GUIDES` cap and legacy coercion behaviour in `extender.py` are not touched by this step |
| Adds | the two-pass schedule/cue/substitution contract in the new module: the 361/362 interior boundary, the 16/17 gap pair, the anchor-vs-interior guard discrimination, the pre-request feasibility pass and its `lower_bounds` handoff, the provider-subset-only refusal, the infeasible 22-frame authored case, the provider-index-vs-bound discrimination, the full cue refusal matrix, the substitution spellings, and the no-environment/no-write property of both entry points |
| Harness-change | none |
| Quarantine | none |

## Rollback

Reverting removes the pure validators and their module. Nothing calls them yet, so the rollback is a clean delete; the request/response contract from steps 01-02 keeps working and no stored record changes. If a later step has already wired the entry point (step 08), the rollback must also remove the call and the step-08 tests that depend on it — recorded here so an out-of-order revert is not attempted silently.
