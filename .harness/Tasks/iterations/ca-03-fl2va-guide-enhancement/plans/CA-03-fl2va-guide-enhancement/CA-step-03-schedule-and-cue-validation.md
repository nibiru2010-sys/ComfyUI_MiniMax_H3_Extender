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

Make an enhanced FL2VA request un-sendable unless its merged schedule and its cue grammar are locally legal: one forward scan over the whole Fixed + movable series in card order (interior bounds, strictly increasing, the 17-frame gap, no First/Last collision, no duplicate row identity, no provider-subset-only schedule), the closed `[G<n>]` cue grammar with exactly-once tokens in card order and no raw time/frame assertion, and the server-side substitution of the timestamp materialized from each validated integer index — all decided before any credential read and with no provisional placement ever reaching conditioning.

## Implementation Details

Pure functions over the decoded answer and the resolved clip facts. No provider call, no environment read, no file I/O, no `extender` import. The call-site wiring (ordering it after decode and before the credential read) belongs to step 08; this step owns the decision functions and their closed vocabulary.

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

3. **`validate_fl2va_schedule(clips, *, frame_counts, anchors) -> Mapping[str, Any]`** — the merged-schedule decision, pure:
   - Inputs: the ordered clips with their rows (each `{guide_id, frame_idx, timing_mode}` in card order) and the aligned `frame_count` per clip; `anchors` states, per clip, whether a First and/or a Last image is present (the row may not sit on `0` or `frame_count-1` **only when that anchor actually exists**).
   - Refusals, each raising `ValidationError("schedule", <bounded message naming the clip and the offending row ids>)`:
     - a duplicate `guide_id` inside one clip (and across clips when the ids are global);
     - an authored Fixed index outside `1..frame_count-2` after resolution (a negative authored value is legal only when it resolves inside the interior);
     - contradictory order (a later card row resolving at or before an earlier one);
     - any movable row outside `1..frame_count-2`;
     - a gap below `FL2VA_MIN_GUIDE_GAP_FRAMES` between any two neighbouring rows in the merged series (Fixed and movable alike);
     - a row landing on a frame an actual First/Last anchor occupies (the gap rule is guide-to-guide, not guide-to-endpoint, so the endpoint check is an anchor collision, not a 17-frame requirement);
     - infeasibility of the forward scan (below).
   - **One forward scan, no backtracking.** Place each movable row in card order at its earliest legal index that is `> previous + FL2VA_MIN_GUIDE_GAP_FRAMES - 1`… i.e. at least `FL2VA_MIN_GUIDE_GAP_FRAMES` frames after the previous row, at least `1`, respecting an actual First anchor and the interior upper bound; a Fixed row must be **at or after** the bound the scan has reached; a movable row may never exceed `frame_count-2`. If the scan cannot place a row, the schedule is **infeasible** and the provisional placement is discarded — it is never returned, never sent to conditioning and never used for the answer validation.
   - On success returns `{"resolved": {clip_id: [{"guide_id", "frame_idx", "timing_mode", "resolved_index"}...]}, "merged": [...]}` in card order, where `resolved_index` is the integer the conditioner will use.
   - A schedule that is legal only as the **provider-returned subset** (i.e. the movable rows fit but the Fixed rows in between make the merged series illegal) is refused — the scan always covers the whole series in card order.
   - Zero-guide clips and clips with only Fixed rows are legal; an empty series is legal.

4. **`validate_fl2va_cues(prompt_text, *, clip_id, guide_rows) -> str`** — the closed cue grammar over `integrated_multimodal_description`:
   - every declared `guide_id`'s beat token `[G<n>]` appears **exactly once**, in card order; `<n>` is the row's 1-based card position;
   - refusals (`ValidationError("cues", …)` naming the clip and the row): a missing token, an unknown token, a repeated token, a misplaced token (out of card order), any undeclared bracket token, any raw time/frame assertion from `RAW_TIME_ASSERTION_PATTERNS`, a second schedule block (a second contiguous run of declared tokens, or a second `[G1]`), an unresolved placeholder, an undeclared `<Picture n>`/`<Subject n>`/`<Video n>`/`<Audio n>` tag, and any `cuts` key or cut token;
   - an isolated `[G…]`-like fragment inside ordinary prose is still an undeclared/unknown token, so it is refused rather than ignored; ordinary dialogue or an isolated *word* (no bracket) never matches.
   - Returns the prompt text unchanged when legal (the substitution is a separate step so the two decisions stay independently testable).

5. **`compose_fl2va_prompt(prompt_text, *, guide_rows) -> str`** — the server substitution: each validated `[G<n>]` token becomes `[G<n> @ <seconds> s]` with `<seconds> = f"{resolved_index / FPS:.2f}"` (114 → `4.75`, 132 → `5.50`, 264 → `11.00`). This is **D-9** in the plan index: the substitution form is the only product-visible string this plan chooses and is raised for confirmation there. The authoritative value remains the integer index; `compose_fl2va_prompt` is applied only after `validate_fl2va_cues` and `validate_fl2va_schedule` both accept, so the accepted guide and the substituted time agree by construction. No regex is used to claim narrative consistency and no second model pass exists.

6. **`fl2va_local_validation(...)`** — one entry point the node calls between decode and the credential read: resolves indices, validates the merged schedule, validates the cues, substitutes the timestamps, and returns the final per-clip prompt text plus the resolved indices. Any refusal raises before it returns, so a locally rejected answer performs **zero online requests** and **zero samples**. Its inputs are pure values; it reads no environment at all (so it cannot reach the credential even by accident).

7. **Unchanged:** `validate_entries` (tag/local prompt validation) stays for the Ref2VA path and keeps running for FL2VA's declared picture/Subject tags; the request builders and the parser are untouched by this step.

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

1. Author the module first with the scenario list below; run `python -m pytest tests/test_fl2va_schedule_validation.py -q` and record RED — the functions and constants do not exist (`AttributeError`/`ImportError`), and the specific boundary cases (361/362, `Math.` no; the 16 vs 17 frame pair, the mobile-only-subset case) have no implementation to run.
2. For each refusal family, confirm the RED failure is the missing implementation and not a typo'd fixture: the case must fail on the missing callable, not on a mis-typed input.
3. Implement, then confirm GREEN, and re-run `python -m pytest tests/test_prompt_enhancement.py -q` to prove nothing in the existing contract moved.

### Test Scenarios

1. **Frame-count boundary pair.** For a 362-frame clip (`frame_count-2 == 360`), a movable row at 360 is legal, at 361 is refused, at 0/361 as Fixed is refused, and a Fixed authored `-1` resolves to 361 (outside the interior) and is refused while `-2` resolves to 360 and is legal; a Fixed authored `-3` resolves to 359 and is legal.
2. **Gap boundary.** Two movable rows 17 frames apart are legal and 16 apart are refused; a Fixed row between two movable rows participates in both gaps; a guide 17 frames from the interior edge but only 5 from an actual First anchor is legal (the endpoint rule is collision-only) while a guide exactly on the First frame (0) or the Last frame (`frame_count-1`) is refused — and the same on-frame case with **no** anchor present is refused by the interior bound instead (so the test proves which guard fires, not just that something failed).
3. **Order and identity.** Duplicate `guide_id` inside one clip refused; a later card row resolving earlier than its predecessor refused; strictly increasing accepted; a reordered-but-increasing series accepted only in the order the rows appear (the scan uses card order, not sorted order).
4. **Feasibility scan.** A schedule that is legal only as the provider subset (movable rows fit among themselves, but an intervening Fixed row makes the merged series illegal) is refused, and the returned provisional placement is empty; an infeasible short-duration schedule (one 17-frame gap impossible in 114 frames with three rows) is refused; a feasible schedule returns `resolved_index` values the '"earliest legal"' rule predicts and they are strictly increasing with the required gaps.
5. **Cue grammar.** Happy path: three declared tokens once each in card order, with ordinary dialogue containing an isolated word that looks like a token-free phrase, accepted unchanged. Refusals, one case each: missing token, unknown `[G7]`, repeated token, misordered token, undeclared `[Subject 2]`/`[Audio 3]`/`[Picture 1]`, a raw `11.00 s` / `frame 264` / `#264` assertion, a second schedule block, an unresolved `{{guide2}}` placeholder, a `cuts` key in the answer and a `[Cut 1]` token.
6. **Substitution.** `compose_fl2va_prompt` turns `[G1]`,`[G2]`,`[G3]` with resolved indices 114/132/264 into `4.75 s`/`5.50 s`/`11.00 s` spellings, leaves the rest of the text byte-identical, and the substitution is applied **only** after both validators pass (a case where cue validation fails must never reach substitution, asserted through the entry point's exception path).
7. **Local gate ordering.** `fl2va_local_validation` raises before returning on every refusal family, so the caller cannot accidentally send; a legal input returns the composed prompts and the resolved indices; the function reads no environment (a raising-env mapping is asserted to be untouched) and writes no file.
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

## Test Ownership

group: fl2va-schedule-cue-validation
action: create
contracts: A2 (local infeasibility sends zero online requests, exact frame integers, forged/duplicate/cue cases), invariant 1, invariant 4 (cue part)
files: tests/test_fl2va_schedule_validation.py

unit: py-fl2va-schedule-cue
covers: prompt_enhancement.py (`resolve_guide_index`, `validate_fl2va_schedule`, `validate_fl2va_cues`, `compose_fl2va_prompt`, `fl2va_local_validation`, the gap/cue/assertion vocabularies)
consumers: the FL2VA answer path in extender.py (step 08 wires it after decode and before any credential read), the record entries (step 05), the FE display (step 10), A5(ii)'s emitted-text assertion (step 07)
build-units: tests/test_fl2va_schedule_validation.py

**Affected test paths:** `tests/test_fl2va_schedule_validation.py` (mode: add).

## Acceptance Criteria

1. The merged Fixed + movable series is validated in card order, not only the provider-returned subset; a schedule legal only as the provider subset is refused.
2. Interior bounds `1..frame_count-2`, strictly increasing order, the 17-frame gap between neighbours, duplicate-id refusal, invalid Fixed-index refusal and an actual-anchor collision are each enforced and each reported with the clip and row ids.
3. The forward earliest-legal scan is the only placement, and an infeasible scan returns no placement, so a provisional schedule can never reach conditioning.
4. The cue grammar accepts exactly-once declared tokens in card order and refuses missing/unknown/repeated/misplaced tokens, any undeclared bracket token, any raw `N.NN s`/`frame N`/`#N` assertion, a second schedule block, an unresolved placeholder, undeclared picture/Subject/Video/Audio tags, and any cut key or cut token.
5. The substituted timestamp is materialized from the validated integer index at 24 fps and is applied only after validation, so the accepted guide and the prompt time agree by construction.
6. The local entry point raises before returning on every refusal, so a refused answer spends zero online requests and zero samples, and it reads no environment and writes no file.
7. The Python suite is green with zero failures and zero collection errors.

## Premise references

G1 (alignment/24 fps: `extender.py:126,241-254`), G2 (the conditioner's own resolution and out-of-range `ValueError`: `fl2va_engine.py:1318-1322`), G4 (guide cap and row shape: `extender.py:159,3014-3037`), G10 (parser context where the answer is decoded). Spec: `## Timing, guide rows, and schedule` (Resolved indices, Merged-schedule validation), `## Response grammar and refusal` (Cue grammar, Status precedence note), `## Resolved invariants` 1 and 4, A2, A5(ii), D-8/D-9 in the plan index.

## Boundary declaration

Durable/stateful boundary: **none.** All functions are pure value transforms and raise typed errors. They neither read nor write the FL2VA record, the cache root, the environment or the network; the "before any credential read" guarantee is a property of the call site that step 08 wires, and this step states the ordering contract in the entry point's docstring so the wiring cannot silently invert it.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | every existing test in `tests/test_prompt_enhancement.py` (in particular `validate_entries` tag validation, which keeps running for FL2VA's declared picture tags) and every existing FL2VA cache/conditioner test; the existing `MAX_FL2VA_GUIDES` cap and legacy coercion behaviour in `extender.py` are not touched by this step |
| Adds | the schedule/cue/substitution contract in the new module, including the 361/362 interior boundary, the 16/17 gap pair, the anchor-vs-interior guard discrimination, the provider-subset-only refusal, the infeasible-short-duration case, the full cue refusal matrix, the substitution spellings, and the no-environment/no-write property of the entry point |
| Harness-change | none |
| Quarantine | none |

## Rollback

Reverting removes the pure validators and their module. Nothing calls them yet, so the rollback is a clean delete; the request/response contract from steps 01-02 keeps working and no stored record changes. If a later step has already wired the entry point (step 08), the rollback must also remove the call and the step-08 tests that depend on it — recorded here so an out-of-order revert is not attempted silently.
