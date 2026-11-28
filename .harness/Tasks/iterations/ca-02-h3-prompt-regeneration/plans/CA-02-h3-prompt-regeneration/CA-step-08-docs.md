# Step 08 — Documentation and change attribution

## Step metadata

- Plan step: 8 (id `CA02-08`)
- Wave: 6
- Complexity: `low`
- Touches: `README.md`, `CHANGES.md`
- Depends on: 3, 4, 6, 7
- Dependency reason: behavior — this step documents only behaviour that is already delivered (the node transaction, the seed identity, the rebuilt UI and the two example graphs).

## Objective

Document the delivered behaviour: the immediate action family and when a click spends a provider request versus starting a render, the Automatic fresh-run rule, the review-first field hierarchy and per-card review, the seed control, the two example graphs, and the honest costs — in the README's existing news-first structure and in a new `CHANGES.md` section that preserves the merged attribution record.

This is a documentation step: it changes no source file and no test file.

## Implementation Details

### File: README.md (modify)

- Insert one new section `### 🆕 Prompt regeneration — immediate per-clip review` immediately **before** the existing `### 🆕 Prompt enhancement — Automatic and Review first` heading (`README.md:35`), following the file's newest-first news convention; add one bullet to the `## Features` list (`README.md:514`).
- The section must state, in this order and without over-promising:
  1. **One action family in Review first.** Prepare prompts (whole eligible set, renders nothing), Regenerate (one clip or all, renders nothing), Approve and generate (one render, no provider request). Automatic renders in one Queue and always requests a fresh proposal per deliberate Run.
  2. **What a click spends.** A prompt-only action spends one provider request and no render; Approve spends no provider request; an unchanged repeated Automatic Run is a deliberate new request, never a silent cache hit.
  3. **Review where you edit.** The full generated text is shown on each clip card with `Proposed` / `Applied` / `Out of date` and an explicit **Copy to clip prompt**; nothing is written into the editable prompt unless you copy it, and copying marks the proposal out of date.
  4. **Field hierarchy.** The user brief and the bulk seed control sit in the general area; the system prompt and the enhancement model (linked from `LLMModelPicker`) sit inside Prompt Enhancement; there is no visible refresh counter.
  5. **Bulk seeds.** Turning the toggle on assigns each non-validated clip of the active timeline a fresh seed for its next real render; preparing, a failed request or a stale approval burns nothing; turning it off restores the per-clip settings; validated clips and the inactive timeline are never touched.
  6. **Supported path and refusals.** Still Ref2VA + Motion Off + `full_batch` with no wired Prompt Pack; an unsupported combination and a refine-plus-continue configuration are refused with a readable error before any request or render; an unrecognised one-shot action value is refused rather than honoured.
  7. **Known costs, stated.** (a) The prompt-only pass replaces the Extender's cache entry, so the next identical normal Queue re-executes the Extender and everything downstream of it — documented, not claimed away. (b) The clip cache identity now includes the effective sampler seed, so clips whose stored checkpoint predates this version are re-rendered once. (c) The internal prompt sink is a pack-private node that exists only inside a submitted prompt; it never appears in a saved workflow and is hidden from the add-node menu.
  8. **The two example graphs.** `Workflow/H3 PE test 1 - review first.json` and `Workflow/H3 PE test 2 - automatic.json`: what each opens (linked picker, native LoRA stack, blank prompts/media) and how to use it (set the picker, fill the brief and the card prompts, then use the action family). State plainly that they ship blank on purpose and contain no private prompts or media.
  9. **Testing offline.** A prompt-only action and a prompt-only pass are exercised by synthetic tests; no provider, GPU, H3 weights or user media are required for the pack's suite.
- Keep every existing README section, table and image reference intact; do not rewrite unrelated prose and do not claim any prompt-quality improvement.

### File: CHANGES.md (modify)

- Append one clearly headed section `## Changes for CA-02 — immediate prompt regeneration` **after** the existing records; do not rewrite the merged CA-01 rows (`CHANGES.md:25-48`). The new section carries:
  - **Modified upstream files** table: `extender.py` (closed carrier envelope handling, prompt-only action transaction with compare-and-swap publication, Automatic admitted-run identity, prompt-side refine+continue refusal, eleven render-only inputs made lazy plus the appended `bulk_randomize_seeds` widget and its two Ref2VA plumbing points), `ref2va_independent.py` (version-2 provenance including the effective sampler seed, seed-aware reuse, bulk-randomize refusal of legacy unmarked checkpoints), `web/extender.js` (graph-copy prompt-only submission through `/prompt`, client-id gate, prompt-id in-flight lifecycle with history reconciliation, rebuilt region and card review surface, removed refresh counter and display cap, bulk seed control), `README.md` (this section) — each with a one-line reason.
  - **New files** table: `h3_prompt_sink.py`, `Workflow/H3 PE test 1 - review first.json`, `Workflow/H3 PE test 2 - automatic.json`, `tests/test_h3_prompt_composition.py`, `tests/test_prompt_regeneration_flow.py`, `tests/prompt-regeneration-lifecycle.test.mjs`, `tests/test_h3_test_workflows.py`, and the new `plans/` folder for this iteration.
  - **Superseded statements:** the CA-01 record's deferred soft constraint "Review-first Prepare still resolves the model loader" (`CHANGES.md:81`) is superseded — a prompt-only pass now requests none of the render-only inputs.
  - **Explicit non-changes:** no version bump (`pyproject.toml` `version = "3.1.2"`; `extender.py:124` `BUILD` stays `v3.1.2-RelayVSR`), no new dependency, no core ComfyUI edit, no second provider path or endpoint, no change to Motion On support, no widget-position change beyond the one appended trailing widget, and `LICENSE` / `THIRD_PARTY_NOTICE.md` untouched.
  - **Known limitations:** version-2 provenance re-renders previously enhanced clips once; the documented prompt-only cache cost; the seed-aware computed-reuse gate governs the independent Ref2VA renderer only, so the Motion-Context-on chain keeps its existing cache rules; the five client release conditions cannot settle a host that never finishes and never fails (no client timeout is claimed).
- Keep the existing attribution header text and the licence/notice statements unchanged.

## Files to Create/Modify

| File | Action |
|---|---|
| `README.md` | modify |
| `CHANGES.md` | modify |

## Artifact Verification Requirements

No code test group and no `## Test Ownership` group belongs to this step; it is verified as an artifact.

- **Prerequisites.** Steps 3, 4, 6 and 7 complete, so every documented claim describes delivered behaviour; the documented strings must already exist in the delivered code (mode names, `bulk_randomize_seeds`, `MiniMaxH3PromptSink`, the two workflow file names).
- **Ordered operations.** (1) read the current `README.md` (headings and the `## Features` list) and `CHANGES.md`; (2) insert the README section before `README.md:35` and the `## Features` bullet; (3) append the `CHANGES.md` section; (4) read both files back in full.
- **Target and identity.** `README.md` and `CHANGES.md` at the working commit; the repository version stays `3.1.2` (`pyproject.toml`, `extender.py:124`).
- **Owner/authority.** The step worker; every documented claim is bounded by the approved spec — no prompt-quality claim, no provider-side schema claim, no claim that the prompt-only pass is free of cache cost, no claim that Motion On is covered.
- **Validator.** (a) a readback diff of both files; (b) a literal-term check that the README section contains `Prepare prompts`, `Regenerate`, `Approve and generate`, `Copy to clip prompt`, `Proposed`, `Applied`, `Out of date`, `bulk_randomize_seeds`, `LLMModelPicker`, `H3 PE test 1 - review first.json`, `H3 PE test 2 - automatic.json`; (c) a term check that every identifier named in the prose exists in the source (`h3_prompt_sink.py`, `MiniMaxH3PromptSink`, `bulk_randomize_seeds`); (d) `git diff --name-status` for this step names only `README.md` and `CHANGES.md`; (e) the repository defines no `doc_contract`-marked tests (`pytest.ini` registers no markers and no test carries one), so this step records the governed empty doc-contract-lane statement instead of a fabricated pass and runs no code gate.
- **Evidence/readback receipt.** The step's completion note carries the new heading list, the term-check results and the `git diff --name-status` output.
- **Stop/rollback point.** Any claim exceeding the spec, or any source/test edit in this step, stops the step; rollback is `git checkout -- README.md CHANGES.md` (no other file depends on either).
- **Review/approval gate.** Independent review of the delivered documentation against the spec's decisions list (immediate one-or-all family, review fidelity, field hierarchy, seeds, documented cache cost, Motion On exclusion) before closeout.

## Acceptance Criteria

1. The README states the action family, what each click spends, the card review contract (Proposed/Applied/Out of date plus explicit Copy), the field hierarchy, the bulk seed behaviour, the supported path and refusals, the two example graphs, and the three known costs.
2. `CHANGES.md` records every modified upstream file and every new file for this iteration, explicitly supersedes the CA-01 lazy-loading soft constraint, and states the non-changes (no version bump, no dependency, no core change, no second provider path, no Motion On change).
3. No source or test file is modified by this step, and no prompt-quality or zero-cache-cost claim is made.
4. The upstream licence and third-party notices are untouched.

## Premise references

none (this step documents premises already carried by steps 1–7).

## Boundary declaration

Explicit N/A runtime boundary: the step writes only two repository documentation files. Its only durable consequence is repository content (and, after commit, git history); it performs no I/O beyond reading and writing those files, no network access, and no change to the node, the cache or the proposal record.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | every existing README section, table and image reference; the merged CA-01 record rows in `CHANGES.md:25-48`; `LICENSE` and `THIRD_PARTY_NOTICE.md` unchanged; all test files unmodified |
| Adds | none (documentation only; verification is the artifact readback above, not a code test group) |
| Harness-change | none |
| Quarantine | none |

## Rollback

User-visible surface: documentation only. Rollback is `git checkout -- README.md CHANGES.md`; no behaviour, cache entry or saved workflow depends on the wording.
