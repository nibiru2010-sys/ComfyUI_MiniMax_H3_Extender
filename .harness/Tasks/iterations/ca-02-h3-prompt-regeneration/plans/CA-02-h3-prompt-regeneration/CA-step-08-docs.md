# Step 08 — Documentation and change attribution

## Step metadata

- Plan step: 8 (id `CA02-08`)
- Wave: 7
- Complexity: `low`
- Touches: `README.md`, `CHANGES.md`
- Depends on: 3, 4, 6, 7, 9
- Dependency reason: behavior — this step documents only behaviour and evidence that are already delivered (the node transaction, the seed identity and its advance rule, the rebuilt UI, the two example graphs, and the versioned evidence records).

## Objective

Document the delivered behaviour: the immediate action family and when a click spends a provider request versus starting a render, the Automatic fresh-run rule and its one refusal, the review-first field hierarchy and per-card review, the seed control and exactly what a new generation costs, the two example graphs and their usage note, and the honest costs and limits — in the README's existing news-first structure and in a new `CHANGES.md` section that preserves the merged attribution record.

This is a documentation step: it changes no source file and no test file.

## Implementation Details

### File: README.md (modify)

- Insert one new section `### 🆕 Prompt regeneration — immediate per-clip review` immediately **before** the existing `### 🆕 Prompt enhancement — Automatic and Review first` heading (`README.md:35`), following the file's newest-first news convention; add one bullet to the `## Features` list (`README.md:514`).
- The section must state, in this order and without over-promising:
  1. **One action family in Review first.** Prepare prompts (whole eligible set, renders nothing), Regenerate (one clip or all, renders nothing), Approve and generate (one render, no provider request). Automatic renders in one Queue and always requests a fresh proposal per deliberate Run.
  2. **What a click spends.** A prompt-only action spends one provider request and no render; Approve spends no provider request; an unchanged repeated Automatic Run is a deliberate new request, never a silent cache hit; an Automatic Queue that carries no token (a submission not made by the Extender's Run button) is refused with a readable message instead of silently reusing the stored prompts.
  3. **Review where you edit.** The full generated text is shown on each clip card with `Proposed` / `Applied` / `Out of date` and an explicit **Copy to clip prompt**; nothing is written into the editable prompt unless you copy it, and copying marks the proposal out of date.
  4. **Field hierarchy.** The user brief and the bulk seed control sit in the general area; the system prompt and the enhancement model (linked from `LLMModelPicker`) sit inside Prompt Enhancement; there is no visible refresh counter.
  5. **Seeds.** Turning the toggle on gives each non-validated clip of the active timeline a fresh seed for its next real render, whatever that clip's own seed policy is, and the toggle is saved with the workflow; turning it off returns every clip to its own policy and leaves the last seed on screen. A seed is burned only by a clip that actually sampled: a prepare, a failed or interrupted submission, a reused peer and a validated clip keep the seed their checkpoint records. The bulk control applies to the supported path only.
  6. **Supported path and refusals.** Still Ref2VA + Motion Off + `full_batch` with no wired Prompt Pack; an unsupported combination and a refine-plus-continue configuration are refused with a readable error before any request or render; an unrecognised one-shot action value is refused rather than honoured; the bulk seed control is disabled with guidance outside the supported path.
  7. **Known costs and limits, stated.** (a) The prompt-only pass replaces the Extender's cache entry, so the next identical normal Queue re-executes the Extender and everything downstream of it — documented, not claimed away. (b) The clip cache identity now includes the applied sampler seed, so a previously enhanced clip whose stored checkpoint predates this version is re-rendered **once**; after that, a deliberate new generation re-renders the unvalidated clips whose seed policy advances them (that is the policy, not an upgrade cost), while an approval or a resumed run re-renders only the clip whose own prompt, references or seed changed. (c) The internal prompt sink is a pack-private node that exists only inside a submitted prompt; it never appears in a saved workflow and is hidden from the add-node menu. (d) The seed-aware reuse gate governs the independent Ref2VA renderer; the Motion-Context-on chain keeps its existing cache rules, and outside the supported path the bulk seed control has no effect on cache reuse.
  8. **The two example graphs.** `Workflow/H3 PE test 1 - review first.json` and `Workflow/H3 PE test 2 - automatic.json`: what each opens (linked picker, native LoRA stack, blank prompts/media, one short usage note) and how to use it (set the picker, fill the brief and the card prompts, then use the action family — or Queue in Automatic). State plainly that they ship blank on purpose and contain no private prompts or media.
  9. **Testing offline.** A prompt-only action, a prompt-only pass, the tokenizer tail check and the graph checks are exercised by synthetic/offline evidence; no provider, GPU, H3 weights or user media are required for the pack's suite.
- Keep every existing README section, table and image reference intact; do not rewrite unrelated prose and do not claim any prompt-quality improvement.

### File: CHANGES.md (modify)

- Append one clearly headed section `## Changes for CA-02 — immediate prompt regeneration` **after** the existing records; do not rewrite the merged CA-01 rows (`CHANGES.md:25-48`). The new section carries:
  - **Modified upstream files** table: `extender.py` (closed carrier envelope handling with the response-side request identity, prompt-only action transaction with compare-and-swap publication, Automatic admitted-run identity plus the token-less refusal, explicit truncation/refusal rejection, prompt-side refine+continue refusal, eleven render-only inputs made lazy plus the appended `bulk_randomize_seeds` widget and its two Ref2VA plumbing points), `prompt_enhancement.py` (carrier grammar, action plan, one-entry replacement, compare-and-swap publication, `finish_reason`/refusal rejection), `ref2va_independent.py` (version-2 provenance including the applied sampler seed, the recorded `generation_seed`, seed-aware reuse, bulk-randomize refusal of legacy unmarked checkpoints), `web/extender.js` (graph-copy prompt-only submission through `/prompt`, client-id gate, prompt-id in-flight lifecycle with `executed`-frame and request-identity correlation and history reconciliation, rebuilt region and card review surface, removed refresh counter and display cap, the bulk seed control and the advance-only-what-rendered rule), `README.md` (this section) — each with a one-line reason.
  - **New files** table: `h3_prompt_sink.py`, `Workflow/H3 PE test 1 - review first.json`, `Workflow/H3 PE test 2 - automatic.json`, `tests/test_h3_prompt_composition.py`, `tests/test_prompt_regeneration_flow.py`, `tests/prompt-regeneration-lifecycle.test.mjs`, `tests/test_h3_test_workflows.py`, the new `plans/` folder for this iteration, and the versioned evidence records produced by step 9 (`reports/host-composition/host-composition-record.md`+`.json` with its probe driver, and `reports/live-evidence/frontend-live-evidence.md`+`.json` and `tokenizer-tail-check.md`+`.json`).
  - **Superseded statements, narrowed (R1-N2):** the CA-01 record's deferred soft constraint "Review-first Prepare still resolves the model loader" (`CHANGES.md:81`) is superseded **for the prompt-only action path only** — a Prepare/Regenerate submission requests none of the render-only inputs. An ordinary Review-first Queue that carries no approval still resolves them exactly as today (it is the ordinary cacheable submission), so the old statement is not "superseded outright". Also record that the spec's Test-Migration `Replace` for Automatic reuse is applied: a token-less Automatic submission no longer reuses the stored proposal.
  - **Explicit non-changes:** no version bump (`pyproject.toml` `version = "3.1.2"`; `extender.py:124` `BUILD` stays `v3.1.2-RelayVSR`), no new dependency, no core ComfyUI edit, no second provider path or endpoint, no change to Motion On support, no widget-position change beyond the one appended trailing widget, and `LICENSE` / `THIRD_PARTY_NOTICE.md` untouched.
  - **Known limitations:** version-2 provenance re-renders previously enhanced clips once; the documented prompt-only cache cost; the seed-aware computed-reuse gate governs the independent Ref2VA renderer only, so the Motion-Context-on chain keeps its existing cache rules and the bulk control is disabled outside the supported path; the seven client release conditions cannot settle a host that never finishes and never fails (no client timeout is claimed); the live-evidence records are pinned to the recorded host/frontend revisions and are invalidated by an unknown dependency change (spec Live evidence declaration).
- Keep the existing attribution header text and the licence/notice statements unchanged.

## Files to Create/Modify

| File | Action |
|---|---|
| `README.md` | modify |
| `CHANGES.md` | modify |

## Artifact Verification Requirements

No code test group and no `## Test Ownership` group belongs to this step; it is verified as an artifact.

- **Prerequisites.** Steps 3, 4, 6, 7 and 9 complete, so every documented claim describes delivered behaviour and cites an existing evidence record; the documented strings must already exist in the delivered code (mode names, `bulk_randomize_seeds`, `MiniMaxH3PromptSink`, the two workflow file names, the evidence record paths).
- **Ordered operations.** (1) read the current `README.md` (headings and the `## Features` list) and `CHANGES.md`; (2) insert the README section before `README.md:35` and the `## Features` bullet; (3) append the `CHANGES.md` section; (4) read both files back in full.
- **Target and identity.** `README.md` and `CHANGES.md` at the working commit; the repository version stays `3.1.2` (`pyproject.toml`, `extender.py:124`).
- **Owner/authority.** The step worker; every documented claim is bounded by the approved spec — no prompt-quality claim, no provider-side schema claim, no claim that the prompt-only pass is free of cache cost, no claim that Motion On is covered, and no claim weaker than the seed cost stated above.
- **Validator.** (a) a readback diff of both files; (b) a literal-term check that the README section contains `Prepare prompts`, `Regenerate`, `Approve and generate`, `Copy to clip prompt`, `Proposed`, `Applied`, `Out of date`, `bulk_randomize_seeds`, `LLMModelPicker`, `H3 PE test 1 - review first.json`, `H3 PE test 2 - automatic.json`; (c) a term check that every identifier named in the prose exists in the source (`h3_prompt_sink.py`, `MiniMaxH3PromptSink`, `bulk_randomize_seeds`, `enhancement_request_id`) and that every cited evidence path exists in the iteration folder; (d) `git diff --name-status` for this step names only `README.md` and `CHANGES.md`; (e) the repository defines no `doc_contract`-marked tests (`pytest.ini` registers no markers and no test carries one), so this step records the governed empty doc-contract-lane statement instead of a fabricated pass and runs no code gate.
- **Evidence/readback receipt.** The step's completion note carries the new heading list, the term-check results and the `git diff --name-status` output.
- **Stop/rollback point.** Any claim exceeding the spec, or any source/test edit in this step, stops the step; rollback is `git checkout -- README.md CHANGES.md` (no other file depends on either).
- **Review/approval gate.** Independent review of the delivered documentation against the spec's decisions list (immediate one-or-all family, review fidelity, field hierarchy, seeds, documented cache cost, Motion On exclusion) before closeout.

## Acceptance Criteria

1. The README states the action family, what each click spends (including the token-less Automatic refusal), the card review contract (Proposed/Applied/Out of date plus explicit Copy), the field hierarchy, the bulk seed behaviour and its supported-path scope, the supported path and refusals, the two example graphs with their usage note, and the known costs and limits — with the seed cost stated as "once per previously enhanced clip" and not as "every submission re-renders".
2. `CHANGES.md` records every modified upstream file and every new file for this iteration (including the evidence records), narrows the CA-01 lazy-loading supersession to the action path, records the Automatic-reuse replacement, and states the non-changes (no version bump, no dependency, no core change, no second provider path, no Motion On change).
3. No source or test file is modified by this step, and no prompt-quality or zero-cache-cost claim is made.
4. The upstream licence and third-party notices are untouched.

## Premise references

none (this step documents premises already carried by steps 1–7 and the evidence produced by step 9).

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
