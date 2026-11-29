# Deferred register — ca-03-fl2va-guide-enhancement

Real observations found during this iteration that are **out of scope of the delivered change** and that step 15
did not repair (it owns no product file). Each names what was observed, why it was not fixed here, and where it goes
next. Gate-record gaps live in `gate-receipts.md` §"What this record cannot establish" and
`acceptance-evidence.md` §6; this register is for behavioural and measurement debt. The register was first written
at `51b5161` and is re-reconciled at the repaired delivery `5f8842e`; entries closed by the Round-1 repair are
marked **CLOSED**, and the Round-2 non-blocking findings are D-5…D-8.

## D-1 — the FL2VA head lock can strand a live-PID lease on a Windows sharing violation

| Field | Record |
|---|---|
| Origin | found while de-flaking the lock-contention tests (`471a4a6`, "make the lock-contention tests deterministic") |
| Observation | `_fl2va_head_transaction` (`prompt_enhancement.py:2035–2076`) creates `<owner-stem>.fl2va.lock` with `O_CREAT\|O_EXCL`, writes `{"pid", "lease"}` and releases it in a `finally:` through `_unlink_quietly` (`prompt_enhancement.py`, `except OSError: pass`). On Windows a sharing violation (`WinError 32`, e.g. another process holding the file open for the staleness read) makes that unlink fail **silently**, so the lock file stays on disk carrying the *releasing* process's PID. `_fl2va_lock_is_stale` (`prompt_enhancement.py:2019–2031`) treats a live PID as "not stale" and never consults the `lease` timestamp it wrote, so the next entrant polls for `FL2VA_LOCK_WAIT_SECONDS = 2.0` (`:201`, poll `FL2VA_LOCK_POLL_SECONDS = 0.01` at `:202`) and then refuses a perfectly retryable action with `Fl2vaHeadBusy` until that process exits. |
| Why it is real | the failing path is ordinary: a long-lived ComfyUI server process that took the lock once and lost only the *unlink* is indistinguishable from a genuine holder. The de-flake changed the **tests** (they now park the arrival until the holder exits and prove the zero-budget deadline), not the release path; the wall-clock budget was the symptom carrier, not the defect. |
| Why deferred | the fix is a release/staleness design change — e.g. an exclusive-handle lease that cannot be stranded, a write-then-close-then-reopen check, or a lease-age rule with a bounded takeover — and it needs its own oracles (a stranded-live-lease case, a genuine-holder case, an aged-lease case) before it can be trusted with record serialization. Changing it inside this iteration would re-open the arrival ordering that A3 rests on. |
| Safety today | the record is never written unlocked, and a genuine holder is never evicted: the failure mode is a **bounded refusal** of a retryable action, never corruption. A user-facing retry succeeds once the stranded lease's process exits. |
| Owner / route | backend owner, new issue; candidates: use a single exclusive handle held for the transaction, honour the `lease` timestamp with an explicit takeover rule, or retry the unlink with a bounded backoff before reporting busy. |

## D-2 — the committed A3 lane receipt is a snapshot: absolute paths inside — **CLOSED at the body level**

| Field | Record |
|---|---|
| Origin | step 16 delivery; closure readback; answered by the Round-1 repair (`fb5b912`) |
| Original observation | `tests/browser-lane/fl2va-a3-lane-receipt.json` is tracked and embeds absolute paths (`dependency_set[].path` under the worktree); the old test only structurally validated the committed copy, so a stale copy would still pass. |
| What closed it | the lane now **re-checks the committed receipt** on a plain run: `recordedReceiptCheck` (`tests/browser-lane/fl2va_a3_lane.mjs:550–604`) re-hashes the current request body per step and reports `pass: false` with the drift list when the committed receipt is stale (the named exemption is a `--receipt` regeneration run, whose receipt records the step as `skipped`). Two oracles pin it: `tests/browser-lane/fl2va-a3-lane.test.mjs::test_recorded_receipt_describes_the_current_request_body` (:211) compares the committed receipt with a fresh body per step **and** its imagery roster, and `::test_a_stale_recorded_request_hash_is_detected` (:246) proves the drift detector fires on a mutated copy. |
| Residual (not closed) | the absolute `dependency_set[].path` values remain, and the receipt's dependency **hashes** were found stale for three files at closeout — recorded as D-9. |

## D-3 — what the offline lanes honestly cannot measure

Recorded so no report reads a green lane as a claim it does not make.

| id | not measurable offline | what was measured instead |
|---|---|---|
| D-3a | **Real provider behaviour** — refusal phrasing, real `finish_reason` shapes, latency, rate limits, actual token limits, provider-side schema drift beyond the recorded fixtures. | the fake transport's recorded replies and the parser's closed grammar (A2/A4); every refusal path is a fixture, not a live reply. |
| D-3b | **Visual parity on real weights** — motion quality, guide adherence at 24 fps, render fidelity. | nothing; the spec declares this an optional, non-gating user acceptance. No weights, GPU or paid call ran in any lane. |
| D-3c | **The installed ComfyUI host and real GUI** — the browser lane drives the real `web/extender.js` in a headless browser against the host shim and stand-in routes, not the installed application, its real graph and its real event loop. | A6 hit tests, focus/approval invariants, authored modes and the Automatic closure against the shipped templates through the real module (spec §Receipts accepts exactly this form). |
| D-3d | **Real filesystem, antivirus and profile contention** — the lock-release defect (D-1) is the concrete example; the lanes run in fresh temp roots with no AV or network share in play. | the confined run roots and the concurrency oracles; the sharing-violation window is stated as a risk, not measured. |
| D-3e | **Browser-engine coverage** — one Chromium-class browser was discovered and driven at two viewports; Firefox/Safari behaviour is unmeasured. | the two A6 viewports on the discovered browser, with a fail-closed skip when no browser is found (`test_lane_is_fail_closed_without_a_browser`). |
| D-3f | **Performance and cost** — no latency, throughput, prompt-token or spend budget is asserted. | wall-clock durations in the receipts are telemetry, not gates; A3/A4/A7 assert call *counts* (1 Prepare / 0 Approve / 0 for unsupported inputs), never time or money. |
| D-3g | **Cross-machine reproducibility of the receipts** — the browser lane's per-run receipt is ephemeral; the A3 committed receipt carries one machine's paths (D-2); the broker's stored record keeps terminal state, not counts. | the pinned workspace digests and run ids in `gate-receipts.md`, which identify the exact tree each receipt measured. |

## D-4 — stale in-code comment in the delivered frontend — **CLOSED**

| Field | Record |
|---|---|
| Observation | `web/extender.js` carried the stale comment "The strip keeps its flow height whether it is open or closed (the body is an overlay), so the reference strip and the card row never reflow or clip" at `:10729–10731` before the repair, contradicted by the delivered in-flow body (`position: static`, `zIndex: auto` at `:11306–11308`) and by the accurate comment above it. Comment-only; no oracle pins it; flagged as deviation P-6e in `plan-adjustments.md`. |
| Resolution | **Corrected and committed** (`0bd3317`, "CA-03: correct the panel comment to match the in-flow body"): the block at `web/extender.js:11261–11264` now reads "One compact strip between the general row and the refine panel. The body is in flow (`position: static`, capped by its own max-height and scroll), so opening the strip grows the node body height instead of drawing over the reference strip and the card row below." Verified as a comment-only diff — 4 insertions, 3 deletions, no statement or style line touched (`git diff -U1 -- web/extender.js`). |
| Effect on the evidence | only that file's worktree bytes changed; the A3 receipt regenerated by the repair records `web/extender.js` at `ffcbfc7c…` (the delivered bytes), and no oracle, receipt or assertion depends on the comment. The fast-default selection is unaffected (the file is not Python). |
| Status | **closed**; committed in `0bd3317`. No follow-up. |

## Round 2 (code review at `5f8842e`) — non-blocking findings

Round 2 returned `APPROVED-WITH-MINOR` at `5f8842e` (`reviews/code-review.md`, "Round 2 — APPROVED-WITH-MINOR —
5f8842e"): no blockers remain, and the five findings below are the reviewer's non-blocking items (R2-N1…R2-N4) plus
one evidence defect found by step 15 while re-verifying the A3 receipt (R2-N5 was the review's ledger-gap finding,
now answered in `test-migration-closure.md` §5.1/§6/§7.1 rather than deferred here).

## D-5 (R2-N1) — the enhanced computed-reuse branch effectively never fires on real host models

| Field | Record |
|---|---|
| Origin | Round 2, consequence of the R1-B5 repair (`a2f5f08`) |
| Observation | `extender.py:8248–8306` recognises a participant only when the host object carries one of six content markers (`fl2va_identity`, `content_identity`, `content_hash`, `checkpoint_hash`, `file_hash`, `sha256`); nothing in this build attaches any of them, and a real ComfyUI MODEL/CLIP/VAE carries none. `_fl2va_participant_identity` therefore returns `None` for all three, `fl2va_engine.py:1475–1487` mints a per-call `unknown:<uuid4>`, and the per-clip digest can never equal a stored one — so an unchanged enhanced FL2VA peer re-samples on real weights instead of hitting the computed reuse branch (`extender.py:10043–10052`). |
| Why it is real | the direction is safe (unknown is a **miss**, never a false match, and the spec's identity rule permits it), but it is a real cost: GPU sampling work on every unchanged peer, and A5's "the unchanged peer reuses" is observable only with the stand-in's plain-string participants. The pre-repair in-process reuse is gone. |
| Why deferred | closing it means either attaching a content identity at the loader (a product change outside this iteration's scope) or minting one stable-but-unique identity per process for unmarked objects (`"proc:" + uuid4` at startup) with a defined opt-in — both need their own oracle (reuse across two renders in one process; a restart still missing) before they can be trusted. |
| Safety today | no unknown identity can match a stored digest, so the failure mode is extra sampling, not a wrong render. |
| Owner / route | backend owner, new issue; the loader-attached content identity is the clean route, the per-process salt the cheap one. |

## D-6 (R2-N2) — the `_fl2va_applied_frames` docstring says "resolved" where a Fixed row legitimately commits its authored value

| Field | Record |
|---|---|
| Origin | Round 2 (carry of R1-N1); `fl2va_engine.py:1717–1723` |
| Observation | the docstring describes `frame_idx` as "the resolved integer actually conditioned on", but for a Fixed row the committed value is the **authored** index (`extender.py:8336–8343`), which is legitimately negative (e.g. `-5` = five frames before the end). The consumers resolve it correctly (`pe.resolve_guide_index`), so this is a reader hazard, not a wrong value. |
| Why deferred | comment-only; the review classed it non-blocking and no oracle pins prose. It is recorded so a later reader does not "fix" the negative authored value into a resolved one. |
| Owner / route | backend owner, comment fix in a follow-up edit; no behaviour change. |

## D-7 (R2-N3) — the toggle's declaration fingerprint predates its own pin

| Field | Record |
|---|---|
| Origin | Round 2; `web/extender.js:7029–7041` builds the fingerprint before `:7099–7109` adopts the reply's pinned value |
| Observation | when `pin_fixed_frame` captures a frame different from the authored one (`extender.py:8727–8742`), the stored head fingerprint describes the **pre-pin** authored index until the next Prepare advances once more. The persisted head is briefly not a description of the authored state, and the categories a post-toggle approval reports would be `refresh`/`unknown` rather than the precise one — costing one extra advance. |
| Why it is real, and why it is safe | no render, admission or write can follow from it: the toggled clip's entry and coverage are gone in the same advance, the head is `stale`, and the R1-B4 fingerprint gate recomputes at admission, so a stale approval is refused rather than admitted. |
| Why deferred | fixing it means adopting the pin before computing the declaration fingerprint (a client ordering change) with an oracle on the stored fingerprint bytes; low value against the risk of reordering the arrival path in a repair wave. |
| Owner / route | frontend owner, follow-up issue; no acceptance id depends on it. |

## D-8 (R2-N4) — a completed non-resume render can leave an interrupted snapshot that `resume_available` still advertises

| Field | Record |
|---|---|
| Origin | Round 2 (carry of R1-N2); `extender.py:7184–7203` returns early when the decision carries no `resume` |
| Observation | after an interrupted run followed by a successful ordinary full-batch Run, the readback can still report `resume_available: true` (`extender.py:6280–6286`) and offer Resume for a snapshot the next Resume must refuse. The control is enabled but useless; a resume of the obsolete snapshot is refused only because a binding term (completed clip commits) moved. |
| Why it is real, and why it is safe | choose the control while the record says a snapshot exists, and the action refuses with a bounded explanation — no write, no render, no stale approval. It is a control-state/honesty issue, not a data-integrity one. |
| Why deferred | clearing the execution snapshot on a completed non-resume render is a lifecycle change (it must not clear a genuinely resumable snapshot) and needs its own oracle; it was out of scope for the fix wave that had to stay surgical. |
| Owner / route | backend owner, follow-up issue; candidate fix: clear the snapshot in the same commit that publishes a completed non-resume batch, with an oracle for both directions. |

## D-9 — the committed A3 receipt’s `dependency_set` hashes do not describe three delivered files

| Field | Record |
|---|---|
| Origin | step 15, re-verifying the A3 receipt at `5f8842e` after the repair wave |
| Observation | the receipt’s `dependency_set` lists ten files with a sha256 each. Recomputed against the delivered worktree bytes at `5f8842e`, **seven match and three do not**: `extender.py` recorded `cefd5a7b…` vs delivered `486fdcc4…`; `prompt_enhancement.py` recorded `40e56cb1813d…` vs delivered `af693ef54489…`; `tests/fl2va_host_standin.py` recorded `0f01235f…` vs delivered `e20efbf1…`. The mismatch is not line-ending normalization: neither the LF nor the CRLF form of either the pre-repair (`51b5161`) or the post-repair (`a2f5f08`) blob hashes to the recorded value — so the receipt was generated at an intermediate repair state and carried into `fb5b912` without being regenerated after the last edits to those three files. |
| What it does and does not break | the **request-hash** half of the receipt is re-checked and correct — `test_recorded_receipt_describes_the_current_request_body` (9/9 lane tests pass locally at `5f8842e`) compares the recorded Prepare `request_sha256` and the imagery roster with the current body, so the "what the code sends" claim holds. What is stale is the **binding** claim: the committed receipt no longer pins the exact bytes of three of the ten files it names, so it cannot be used to prove "this record was produced by the delivered code" for them. |
| Why not repaired here | step 15 owns no lane or product file; regenerating the receipt (`node tests/browser-lane/fl2va_a3_lane.mjs --receipt`) is a lane run the owning session must do and commit, and it was not in this round’s gate set. |
| Owner / route | step 16 / lane owner: regenerate the committed A3 receipt at the final commit and commit it, or drop the committed copy and keep the run id (`ace3d8cc…`/`f2bab876…`) plus the request-hash comparison as the evidence (the latter is what D-2’s closure now supports). |

## Not in this register

- **No in-scope VerySlow receipt names the delivered commit** and the JavaScript count rested on tree equivalence —
  gate-record gaps (G-1, G-6). **Both are now closed for `5f8842e`**: the round-2 VerySlow receipt
  (`534df751ac694abb82df13e4d0cda6f1`, 0 selected, exit 5, governed empty) and the JavaScript receipt
  (`ace3d8cce9c24a9d85a57ac6f7854483`) name the delivered tree; see `gate-receipts.md` and
  `acceptance-evidence.md` §1/§6.
- **The intermittent browser-lane first-run failure** (`d88b5230…`) — a lane-reliability observation with two
  passing re-runs at the same digest, recorded as `plan-adjustments.md` P-3 and G-2. No quarantine was added.
- **The undeclared additive assertions and helper amends** (P-6a–P-6c) — record gaps in the migration ledger, not
  defects; each now carries a disposition row with its falsifiability argument in
  `test-migration-closure.md` §7.1.
