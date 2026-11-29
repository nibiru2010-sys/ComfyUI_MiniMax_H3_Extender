# Deferred register — ca-03-fl2va-guide-enhancement

Real observations found during this iteration that are **out of scope of the delivered change** and that step 15
did not repair (it owns no product file). Each names what was observed, why it was not fixed here, and where it goes
next. Gate-record gaps live in `gate-receipts.md` §"What this record cannot establish" and
`acceptance-evidence.md` §6; this register is for behavioural and measurement debt.

## D-1 — the FL2VA head lock can strand a live-PID lease on a Windows sharing violation

| Field | Record |
|---|---|
| Origin | found while de-flaking the lock-contention tests (`471a4a6`, "make the lock-contention tests deterministic") |
| Observation | `_fl2va_head_transaction` (`prompt_enhancement.py:2014–2056`) creates `<owner-stem>.fl2va.lock` with `O_CREAT\|O_EXCL`, writes `{"pid", "lease"}` and releases it in a `finally:` through `_unlink_quietly` (`prompt_enhancement.py`, `except OSError: pass`). On Windows a sharing violation (`WinError 32`, e.g. another process holding the file open for the staleness read) makes that unlink fail **silently**, so the lock file stays on disk carrying the *releasing* process's PID. `_fl2va_lock_is_stale` (`prompt_enhancement.py:1999–2011`) treats a live PID as "not stale" and never consults the `lease` timestamp it wrote, so the next entrant polls for `FL2VA_LOCK_WAIT_SECONDS = 2.0` (`:197`, poll `FL2VA_LOCK_POLL_SECONDS = 0.01` at `:198`) and then refuses a perfectly retryable action with `Fl2vaHeadBusy` until that process exits. |
| Why it is real | the failing path is ordinary: a long-lived ComfyUI server process that took the lock once and lost only the *unlink* is indistinguishable from a genuine holder. The de-flake changed the **tests** (they now park the arrival until the holder exits and prove the zero-budget deadline), not the release path; the wall-clock budget was the symptom carrier, not the defect. |
| Why deferred | the fix is a release/staleness design change — e.g. an exclusive-handle lease that cannot be stranded, a write-then-close-then-reopen check, or a lease-age rule with a bounded takeover — and it needs its own oracles (a stranded-live-lease case, a genuine-holder case, an aged-lease case) before it can be trusted with record serialization. Changing it inside this iteration would re-open the arrival ordering that A3 rests on. |
| Safety today | the record is never written unlocked, and a genuine holder is never evicted: the failure mode is a **bounded refusal** of a retryable action, never corruption. A user-facing retry succeeds once the stranded lease's process exits. |
| Owner / route | backend owner, new issue; candidates: use a single exclusive handle held for the transaction, honour the `lease` timestamp with an explicit takeover rule, or retry the unlink with a bounded backoff before reporting busy. |

## D-2 — the committed A3 lane receipt is a snapshot: absolute paths inside, and no content comparison

| Field | Record |
|---|---|
| Origin | step 16 delivery; closure readback |
| Observation | `tests/browser-lane/fl2va-a3-lane-receipt.json` is tracked and embeds absolute paths (`dependency_set[].path` under the worktree). Its sha256 entries were recomputed by step 15 and all ten **matched** the delivered files, so the committed copy is consistent today. But `tests/browser-lane/fl2va-a3-lane.test.mjs:129–135` only structurally validates the committed copy when it exists (`lane_version`, non-empty `sequence`, non-empty `dependency_set`); a fresh run writes its receipt into its own run temp root and the test asserts that copy is removed. Nothing ties the committed copy's *steps and counters* to a fresh run, so a stale committed copy would still pass the check. |
| Why it is real | the file is presented as machine-readable evidence handed to closure, and it silently rots if the lane changes; it also makes the repository content depend on one developer's absolute worktree path. |
| Why deferred | making it content-addressed means changing what the lane writes and how the test reads it (a relative-path + content-hash receipt, compared per step or per counter), which is a harness change with its own oracle; regenerating is not enough because nothing would then pin it. |
| Owner / route | step 16 owner; follow-up issue — write the receipt with repository-relative paths and have the test compare a fresh receipt's counters/step names to the committed one (or stop committing the file and keep it a run artifact only, naming the run id instead). |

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
| Observation | `web/extender.js` carried the stale comment "The strip keeps its flow height whether it is open or closed (the body is an overlay), so the reference strip and the card row never reflow or clip" at `:10729–10731`, contradicted by the delivered in-flow body (`position: static`, `zIndex: auto`) and by the accurate comment above it. Comment-only; no oracle pins it; flagged as deviation P-6e in `plan-adjustments.md`. |
| Resolution | **Corrected in this tree by the frontend owner** (uncommitted at the time of this record): the block at `web/extender.js:10729–10732` now reads "One compact strip between the general row and the refine panel. The body is in flow (`position: static`, capped by its own max-height and scroll), so opening the strip grows the node body height instead of drawing over the reference strip and the card row below." Verified as a comment-only diff — 4 insertions, 3 deletions, no statement or style line touched (`git diff -U1 -- web/extender.js`). |
| Effect on the evidence | only that file's worktree bytes changed: the A3 lane's recorded dependency hash for `web/extender.js` (`c9ff0805…`) remains the hash of the delivered commit's bytes, and the current worktree file hashes to `72fcb614…`. No oracle, receipt or assertion depends on the comment, and the fast-default lane's 777-selection is unaffected (the file is not Python). Recorded so a later hash comparison is not read as drift. |
| Status | **closed** at closeout; no follow-up. The correction must still be committed by the committing session (this step does not commit). |

## Not in this register

- **No in-scope VerySlow receipt names the delivered commit** and the JavaScript 117 count rests on tree
  equivalence — gate-record gaps, recorded with their owners in `gate-receipts.md` and
  `acceptance-evidence.md` §6 (G-1, G-6). They are not behavioural debt, and both lanes are being re-run by the
  orchestrating session.
- **The intermittent browser-lane first-run failure** (`d88b5230…`) — a lane-reliability observation with two
  passing re-runs at the same digest, recorded as `plan-adjustments.md` P-3 and G-2. No quarantine was added.
- **The undeclared additive assertions and helper amends** (P-6a–P-6c) — record gaps in the migration ledger, not
  defects; each now carries a disposition row with its falsifiability argument in
  `test-migration-closure.md` §7.1.
