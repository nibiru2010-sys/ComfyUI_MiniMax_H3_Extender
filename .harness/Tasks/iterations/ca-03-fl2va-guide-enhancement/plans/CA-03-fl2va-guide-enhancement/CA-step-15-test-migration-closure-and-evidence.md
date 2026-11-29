# Step 15 — Test-migration closure and acceptance evidence

## Step metadata

- Plan step: 15 (id `CA03-15`)
- Wave: 5 (test-migration closure and evidence)
- Complexity: `low`
- Touches: `.harness/Tasks/iterations/ca-03-fl2va-guide-enhancement/reports/test-migration-closure.md`, `.harness/Tasks/iterations/ca-03-fl2va-guide-enhancement/reports/acceptance-evidence.md`
- Depends on: steps 13, 14 and 16
- Dependency reason: `evidence` — records the lanes' and the migration closure's receipts after every code and artifact step
- Parallel: none (level A of wave 5)

## Objective

Close the iteration's evidence: reconcile the seven test-lifecycle dispositions and the named successors (the eighteen spec-named bindings plus the per-step oracles the plan index adds) **item by item inside every modified module** — not from a file-level diff stat (review finding R1-B1) — record the A6 isolated-browser-lane, the A3 offline composition lane and the A7 stand-in-host receipts with their dependency sets, read back and reconcile the brokered fast-default and in-scope hard VerySlow gate receipts against **one clean delivered identity**, and state honestly what is **not** claimed. This step writes only iteration report files — no product file, no test file, no plan file — and it does not re-run a gate that a named owner already captured.

## Implementation Details

### File: .harness/Tasks/iterations/ca-03-fl2va-guide-enhancement/reports/test-migration-closure.md (create)

1. **Disposition ledger** — one row per disposition (Retires, Amends ×2 mechanical, Replaces ×6 semantic, Preserves, Adds, Harness-change, Quarantine ⇒ the seven fields of the declaration, with every Replace row itemised), each naming: the exact path and test item, the delivered successor's path and name, the detection power/gap it closes, and the step that owns it. Every `Retires`/`Replaces` row states what the retired expectation asserted, why it existed, and what survives. The per-path inventory uses the **schema lifecycle names** (`amend-mechanical`, `replace-semantic`, `add`, `preserve`, `harness-change`, `retire`, `quarantine`) rather than prose labels (review finding R1-N3).
2. **The named successors** — one row each with name, file path, owning step, the acceptance ids it covers, and the observed pass line from its owning step's delivery: the eighteen spec-named bindings plus the plan's additional oracles (the precedence collision rows, the schema-dispatched single POST, the producer/preflight/persisted-indices wire tests, the declaration binding/ordering/replay cases, the carrier grammar successors, the index-only digest control, the composed A5(ii), the issued-token replay, and the A3/A6 lane successors).
3. **Item-level reconciliation inside each modified module** — for every modified test module (`tests/test_prompt_enhancement.py`, `tests/test_prompt_enhancement_flow.py`, `tests/test_prompt_enhancement_render.py`, `tests/test_prompt_regeneration_flow.py`, `tests/prompt-enhancement.test.mjs`, `tests/test_h3_test_workflows.py`), enumerate **every test item** (`pytest --collect-only -q` per module; `node --test --test-reporter=…` list for the mjs module) and classify each as unchanged / added / amended / replaced, with the old and new name for a rename. A file-level `git diff --stat` is **not** evidence that an item survived: an unchanged item must be shown to exist with its original assertions (a content hash of the item body, or an equality diff of the item's text against the base), and any item whose text changed without a declared disposition is a finding (review finding R1-B1).
4. **Preserve check** — the list of files and items declared `Preserves` and the evidence that each is byte-unchanged (a diff stat against the base commit for those paths).
5. **The declared mechanical amends** — `tests/test_prompt_enhancement.py::test_data_model_is_frozen_with_the_contract_fields` and `tests/test_prompt_enhancement.py::test_published_constants_match_the_contract` (`CARRIER_KINDS` gains `"resume"`), each with the before/after assertion shape and the statement that the guard's detection power is unchanged (plan-index D-1).
6. **Gate receipts — isolated environment, one owner, one clean identity (R1-B13).** Each gate receipt is captured by its **single named owner** against the same clean delivered commit, with:
   - an isolated child environment: `HOME`/`USERPROFILE`, `XDG_CACHE_HOME`, `TORCH_HOME`/`HF_HOME`, `TMP`/`TEMP` and the ComfyUI user root all redirected inside one run-temp root; the child's environment carries **no** credential variable (`GIT_TOKEN_CLASSIC`, the provider API-key variables) and `H3_EXTENDER_SOURCE` is set to the clean worktree path (the Node suite reads it at `tests/prompt-enhancement.test.mjs:9-12`);
   - a clean workspace: `git status --porcelain` empty and `HEAD` equal to the delivered commit **before** the lane starts; the broker's `workspace_head_commit` / `workspace_dirty` / `workspace_dirty_paths` / `workspace_untracked_count` / `workspace_digest` fields recorded verbatim (`workspace_dirty: null` means UNKNOWN and is never read as clean);
   - the command, the commit it names, the pass counts, and zero failures with **zero collection errors**. Comparisons against any baseline are recorded as **forensic only**, never as the pass condition;
   - the lanes: the brokered fast-default suite, the in-scope hard VerySlow receipt, the full tracked Node suite, the compile/syntax checks, the A6 browser lane and the A3 offline lane — one receipt each, no duplicate run by this step;
   - this step **reads back and reconciles** those receipts; if a receipt is missing, invalid (dirty workspace, wrong commit, inherited credential) or the confinement cannot be established, the step stops and records a named blocking gap — it never re-runs a gate to manufacture a pass and never accepts an unavailable lane as green.

### File: .harness/Tasks/iterations/ca-03-fl2va-guide-enhancement/reports/acceptance-evidence.md (create)

7. **A1–A7 evidence table** — one section per acceptance id naming the oracles (test names and paths), the receipt form, and the result. Explicitly: A5's `(i)`/`(i.b)`/`(ii)` split, A7's `a`/`b`/`c` split, and A4's six precedence rows each have their own line.
8. **The A6 lane receipt and the controlled negative control** — the isolated headless-browser result: both viewports, every control's role/name discovery and hit-test geometry, the focus/approval invariants, the authored modes, the Automatic closure, the recorded `negative_control` evidence, and the dependency set (`web/extender.js`, the two shipped workflow templates, the local stand-in URL) with a sha256 per file. A not-run lane is recorded as a blocking gap, never as a pass.
9. **The A3 offline composition receipt** — the browser→backend lane of step 16: the real Review-first sequence (Prepare → view frame and prompt → Expand/Copy → Approve) with its provider-call counters (1 for Prepare, 0 for Approve), the recorded renderer entry and the admitted text/indices, the real FE dependency set and the stand-in host dependency set with a sha256 per file, and the explicit statement that a static mock page or a missing browser is not evidence.
10. **The A7 host receipt** — the pytest result of the no-weight stand-in host lane with its dependency set (`extender.py`, `fl2va_engine.py`, `prompt_enhancement.py`, the synthetic templates, the fake doubles) and a sha256 per file; the fake transport, fake loader/conditioner/sampler and the confirmation that no paid call, GPU, real weights or user media was involved.
11. **Benefit classification** — the four required outcomes mapped to their oracles (no stale publication/admission → A3/A7.b counted; approval needing no second online call → A3/A4 counters; no reuse across changed authored inputs → A5 including provenance classes; no spend or render for unsupported inputs → A7.c), the two qualitative structural checks (review prompt readability; guides usable while PE is open → A6), and the explicit **not claimed** list (improved story pacing, provider success rate, visual parity on real weights — the last remaining optional and non-gating as a user acceptance).
12. **Environmental attestation** — per bound criterion, the observation that the mitigation held during the lanes (isolated roots, no credential in any lane, egress denied by the doubles, browser navigated only to the local stand-in URL, every child terminated, no delete outside the temp/cache roots).
13. **Residual risks and open items** — anything the delivery did not close, with the owner and the follow-up route (never silently dropped).

## Files to Create/Modify

| File | Action |
|---|---|
| `.harness/Tasks/iterations/ca-03-fl2va-guide-enhancement/reports/test-migration-closure.md` | create |
| `.harness/Tasks/iterations/ca-03-fl2va-guide-enhancement/reports/acceptance-evidence.md` | create |

## Artifact Verification Requirements (no code unit tests)

This step authors no code and no test, so it has no code unit-test group and no test-ownership group: a verify-only group has no responsible owner and would fail phase A of the ownership check (plan-writing.md, Test Ownership rules). Its verification is artifact evidence, in this order:

1. **Prerequisites.** Every code and artifact step (01-14) delivered and its own tests green; the lanes available.
2. **Ordered operations.** (a) verify the clean delivered commit (`git status --porcelain` empty, HEAD named) and the isolated child environment each owner used; (b) **read back** the brokered fast-default receipt and the in-scope hard VerySlow receipt already captured by their named owners, and reconcile them against that commit (no re-run); (c) read back the full tracked Node-suite receipt and the compile/syntax receipt; (d) read back the A6 browser-lane receipt (result, negative control, dependency hashes); (e) read back the A3 offline-lane receipt; (f) read back the A7 stand-in-host receipt; (g) reconcile every modified test module **item by item** against the base commit and classify each item; (h) confirm the `Preserves` set is byte-unchanged; (i) write both reports.
   If a required receipt is missing, names a different commit, reports a dirty workspace or shows an inherited credential, the step stops and records the blocking gap rather than re-running the gate itself.
3. **Target and identity.** The two report paths above, inside this iteration's `reports/` folder, at the delivered working commit; each receipt names the commit it observed.
4. **Owner/authority.** This step's worker authors and the orchestrator accepts; the reports are indexable iteration evidence, not product.
5. **Validator.** The gate receipts' own providers (the brokered runner's recorded commit/workspace fields) plus a read-back parse of both reports; the closure ledger is checked against `git diff --name-status` rather than against the plan's prose.
6. **Evidence/readback.** The two report files read back in full after writing; the receipts' hashes recomputed and compared.
7. **Stop/rollback point.** If a lane cannot run, stop and record it as a named blocking gap with its reason — never fabricate a pass and never substitute a baseline comparison. Rollback is deleting the two files.
8. **Review/approval gate.** These reports are reviewed by the iteration's report/code review alongside the delivered diff; they gate closeout, not any product code.

## Acceptance Criteria

1. The closure report reconciles every one of the seven dispositions and every named successor to a delivered path and test name, classifies every test **item** inside each modified module against the base commit, and reports any undeclared item change as a finding.
2. The `Preserves` set is shown byte-unchanged against the base commit, and both declared mechanical amends (`test_data_model_is_frozen_with_the_contract_fields`, `test_published_constants_match_the_contract`) are recorded with their before/after shape and their unchanged detection power.
3. Both gate receipts name one clean delivered commit, record the workspace state fields verbatim and the isolated-environment inputs, and assert the zero-failure/zero-collection-error conjunction; no baseline, identity-diff or "no new regressions" comparison is used as a pass condition, and no gate is re-run by this step to substitute for a missing receipt.
4. The A6 (with its negative control), A3 and A7 receipts are recorded with their dependency sets and per-file hashes, and a not-run or invalid lane is recorded as a blocking gap.
5. Every A1-A7 id, every A5 sub-case, every A7 sub-case and every A4 collision row has a named oracle and a result.
6. The not-claimed list and the environmental attestation are stated; residual risks carry an owner and a route.
7. No product, test, plan or spec file is modified by this step.

## Premise references

The spec's `## Acceptance and test migration` (A1-A7, the Test-Migration Summary, the named bindings, Test lifecycle and gates, Receipts), `## Environmental Impact` (the six bound criteria and the note that a fake transport is not isolation), `## Decision trace, touched surfaces, and receipts`. Register rows G1-G14 supply the code anchors each oracle exercises.

## Boundary declaration

Durable/stateful boundary: **the iteration's `reports/` files only.** The step reads the repository and the receipts and writes two markdown files; it starts no service, downloads nothing, deletes nothing outside the run temp root, mutates no environment and touches no product or test file. The lane runs it triggers are the lanes' own confined executions (steps 13 and 04), not new infrastructure.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | every test, harness, product and plan file — this step modifies none of them (asserted by its own `git diff --name-status` reconciliation over everything except the two report paths) |
| Adds | no test: the step adds report evidence only |
| Harness-change | none |
| Quarantine | none |

## Rollback

Delete the two report files. No product, test or artifact behaviour depends on them; the only loss is the recorded evidence, which is why the gate receipts and the lane receipts are also captured inline by the workflow's own Stage-7 evidence.
