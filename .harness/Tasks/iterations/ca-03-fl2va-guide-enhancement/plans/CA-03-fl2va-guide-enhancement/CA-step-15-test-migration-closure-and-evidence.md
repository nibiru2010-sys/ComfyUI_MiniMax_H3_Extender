# Step 15 — Test-migration closure and acceptance evidence

## Step metadata

- Plan step: 15 (id `CA03-15`)
- Wave: 5 (test-migration closure and evidence)
- Complexity: `low`
- Touches: `.harness/Tasks/iterations/ca-03-fl2va-guide-enhancement/reports/test-migration-closure.md`, `.harness/Tasks/iterations/ca-03-fl2va-guide-enhancement/reports/acceptance-evidence.md`
- Depends on: steps 13 and 14
- Dependency reason: `evidence` — records the lanes' and the migration closure's receipts after every code and artifact step
- Parallel: none (level A of wave 5)

## Objective

Close the iteration's evidence: reconcile the seven test-lifecycle dispositions and the eighteen named successors against the delivered files, record the A6 isolated-browser-lane and A7 stand-in-host receipts with their dependency sets, record the brokered fast-default and in-scope hard VerySlow gate receipts with the commit and workspace state, and state honestly what is **not** claimed. This step writes only iteration report files — no product file, no test file, no plan file.

## Implementation Details

### File: .harness/Tasks/iterations/ca-03-fl2va-guide-enhancement/reports/test-migration-closure.md (create)

1. **Disposition ledger** — one row per disposition (Retires, Amends, Replaces ×4, Preserves, Adds, Harness-change, Quarantine ⇒ the seven fields of the declaration, with the four Replace rows itemised), each naming: the exact path and test item, the delivered successor's path and name, the detection power/gap it closes, and the step that owns it. Every `Retires`/`Replaces` row states what the retired expectation asserted, why it existed, and what survives.
2. **The eighteen named successors** — one row each with name, file path, owning step, the acceptance ids it covers, and the observed pass line from its owning step's delivery.
3. **`git diff --name-status` reconciliation** — the delivered test/harness file set against the plan's declared `touches`; every undeclared test/harness change is recorded as a finding (never silently accepted), and every declared change is confirmed present.
4. **Preserve check** — the list of files and items declared `Preserves` and the evidence that each is byte-unchanged (a diff stat against the base commit for those paths).
5. **The declared mechanical amend** — `tests/test_prompt_enhancement.py::test_data_model_is_frozen_with_the_contract_fields`, with the before/after assertion shape and the statement that the guard's detection power is unchanged (plan-index D-1).
6. **Gate receipts** — the brokered fast-default receipt and the in-scope hard VerySlow receipt, each with the command, the commit it names, `workspace_head_commit`, `workspace_dirty`/`workspace_dirty_paths`/`workspace_untracked_count`/`workspace_digest`, the pass counts, and zero failures with zero collection errors. Comparisons against any baseline are recorded as **forensic only**, never as the pass condition.

### File: .harness/Tasks/iterations/ca-03-fl2va-guide-enhancement/reports/acceptance-evidence.md (create)

7. **A1–A7 evidence table** — one section per acceptance id naming the oracles (test names and paths), the receipt form, and the result. Explicitly: A5's `(i)`/`(i.b)`/`(ii)` split, A7's `a`/`b`/`c` split, and A4's six precedence rows each have their own line.
8. **The A6 lane receipt** — the isolated headless-browser result: both viewports, every control's role/name discovery and hit-test geometry, the focus/approval invariants, the authored modes, the Automatic closure, and the dependency set (`web/extender.js`, the generated workflow template, the local stand-in URL) with a sha256 per file. A not-run lane is recorded as a blocking gap, never as a pass.
9. **The A7 host receipt** — the pytest result of the no-weight stand-in host lane with its dependency set (`extender.py`, `fl2va_engine.py`, `prompt_enhancement.py`, the synthetic templates, the fake doubles) and a sha256 per file; the fake transport, fake loader/conditioner/sampler and the confirmation that no paid call, GPU, real weights or user media was involved.
10. **Benefit classification** — the four required outcomes mapped to their oracles (no stale publication/admission → A3/A7.b counted; approval needing no second online call → A3/A4 counters; no reuse across changed authored inputs → A5 including provenance classes; no spend or render for unsupported inputs → A7.c), the two qualitative structural checks (review prompt readability; guides usable while PE is open → A6), and the explicit **not claimed** list (improved story pacing, provider success rate, visual parity on real weights — the last remaining optional and non-gating as a user acceptance).
11. **Environmental attestation** — per bound criterion, the observation that the mitigation held during the lanes (isolated roots, no credential in any lane, egress denied by the doubles, browser navigated only to the local stand-in URL, every child terminated, no delete outside the temp/cache roots).
12. **Residual risks and open items** — anything the delivery did not close, with the owner and the follow-up route (never silently dropped).

## Files to Create/Modify

| File | Action |
|---|---|
| `.harness/Tasks/iterations/ca-03-fl2va-guide-enhancement/reports/test-migration-closure.md` | create |
| `.harness/Tasks/iterations/ca-03-fl2va-guide-enhancement/reports/acceptance-evidence.md` | create |

## Artifact Verification Requirements (no code unit tests)

This step authors no code and no test, so it has no code unit-test group and no test-ownership group: a verify-only group has no responsible owner and would fail phase A of the ownership check (plan-writing.md, Test Ownership rules). Its verification is artifact evidence, in this order:

1. **Prerequisites.** Every code and artifact step (01-14) delivered and its own tests green; the lanes available.
2. **Ordered operations.** (a) run the brokered fast-default lane and capture the receipt; (b) run the in-scope hard VerySlow lane and capture the receipt; (c) re-run the A6 browser lane and capture its result and dependency hashes; (d) re-run the A7 stand-in host lane and capture its result and dependency hashes; (e) reconcile the delivered test/harness diff against the plan's declared `touches`; (f) confirm the `Preserves` set is byte-unchanged; (g) write both reports.
3. **Target and identity.** The two report paths above, inside this iteration's `reports/` folder, at the delivered working commit; each receipt names the commit it observed.
4. **Owner/authority.** This step's worker authors and the orchestrator accepts; the reports are indexable iteration evidence, not product.
5. **Validator.** The gate receipts' own providers (the brokered runner's recorded commit/workspace fields) plus a read-back parse of both reports; the closure ledger is checked against `git diff --name-status` rather than against the plan's prose.
6. **Evidence/readback.** The two report files read back in full after writing; the receipts' hashes recomputed and compared.
7. **Stop/rollback point.** If a lane cannot run, stop and record it as a named blocking gap with its reason — never fabricate a pass and never substitute a baseline comparison. Rollback is deleting the two files.
8. **Review/approval gate.** These reports are reviewed by the iteration's report/code review alongside the delivered diff; they gate closeout, not any product code.

## Acceptance Criteria

1. The closure report reconciles every one of the seven dispositions and all eighteen named successors to a delivered path and test name, and reports any undeclared test/harness change as a finding.
2. The `Preserves` set is shown byte-unchanged against the base commit, and the one declared mechanical amend is recorded with its before/after shape.
3. Both gate receipts are recorded with the commit, the workspace state fields and the zero-failure/zero-collection-error conjunction; no baseline, identity-diff or "no new regressions" comparison is used as a pass condition.
4. The A6 and A7 receipts are recorded with their dependency sets and per-file hashes, and a not-run lane is recorded as a blocking gap.
5. Every A1-A7 id, every A5 sub-case and every A7 sub-case has a named oracle and a result.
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
