# Gate receipts — ca-03-fl2va-guide-enhancement

Read back and reconciled by step 15 against **two delivered identities**: the first delivery
`51b5161b0204da4ba4e6658f79be0daf5f743506` (`51b5161`, "CA-03: add the isolated browser lane and the offline
composition lane"), and — after the Round-1 code-review repair (`a2f5f08`, `fb5b912`) — the round-2 delivery
`5f8842e6f751d98f162d606314786c8b79b8a6b2` (`5f8842e`). The wave table below records the **first delivery**; the
section "The Round-1 repair wave and the round-2 delivery identity" records the receipts that name `5f8842e`, and it
is the identity the gate rests on.

This record **does not re-run any gate**. Every run id below is a broker run; no gate lane was executed by step 15.
(The local, unbrokered readback runs used only to obtain per-item PASSED lines are described in
`test-migration-closure.md` "Method" and are explicitly not gate receipts; they are not used as a pass condition
anywhere in this record.)

## What is a valid receipt here, and where these numbers come from

A broker receipt is valid for **the commit it names** and **only when the workspace was clean**
(`Gate-receipt validity`, `Harness files/Skills/workflow/references/gate-workspace-validity.md`).
`callagent test run --json` reports `workspace_head_commit`, `workspace_dirty`, `workspace_dirty_paths`,
`workspace_untracked_count` and `workspace_digest`; `workspace_dirty: null` means **UNKNOWN** and is never
read as clean.

Provenance of each field, stated because the two sources are not the same store:

- The broker's durable store (`callagent test history --project <worktree> --limit 400`,
  `callagent test status RUN_ID`) retains `run_id`, `submission_seq`, argv, terminal state,
  `terminal_reason`, `workspace_digest_submitted` and the selection evidence — but **not**
  `workspace_head_commit`, `workspace_dirty`, `workspace_untracked_count` or the pass counts.
- The `workspace_*` fields and the selection counts below were taken from the `--json` **submission
  receipts** captured by the sessions that ran the lanes (the orchestrator session and the step workers'
  sessions), deduplicated by `run_id` with non-null fields merged. No field was inferred from a commit
  timestamp except where a row is explicitly labelled *attributed*.
- Where a field was never captured, the row says `UNKNOWN` rather than clean/zero.

Lane commands (as submitted; the `-p [REDACTED]` token is the broker's own argv redaction):

- Python fast-default: `python -m pytest -q -p [REDACTED] -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal`
- Python VerySlow: `python -m pytest -q -p [REDACTED] -m "veryslow and not quarantine"`
- JavaScript (tracked suite): `node --test` over the tracked `tests/*.test.mjs` modules
- A6 browser lane / A3 composition lane: `node --test "tests/browser-lane/**/*.test.mjs"`
  (a **directory** argument, `node --test tests/browser-lane/`, does not run on Node v24.11.0 — see
  `plan-adjustments.md` P-3)

## The very first lane, marked as what it was

| row | what it actually is |
|---|---|
| `22bc61688aa24721815277f16e09072f` (seq 3241) | **Stage 5.5 baseline, not a wave gate.** Taken *before any CA-03 implementation commit* — it names `d50efe716265dc902aad5b5839bfc8cabe3796a4` (`d50efe7`, the round-2 plan amendment), the head that existed before the first code step. 406 selected, exit 0, `workspace_dirty: false`, head `d50efe7`. The baseline was **recorded** by `d54150b` ("record the plan closure and the baseline gate"), which changes only `reviews/plan-review.md`; the receipt itself predates that commit and therefore does not name it. Its 406 is the inherited CA-02 suite, not a CA-03 result. |

The baseline's VerySlow and JavaScript rows (`a315086f4e234d0ea43e1ac14209a72c`, `6f43c7bc5d4d4a19902aceeb8dea344c`)
carry no captured `workspace_*` fields: **UNKNOWN**, not clean.

## Receipts in wave order

`sel` is the broker's `selected_count`; `exe` is `executed_count` (recorded only where the receipt carried it).
Every captured Python receipt carries `selection_detail` "selection consistent" (`selected = executed + not-run`);
the rows where the field was not captured are marked `—` and are not given the claim.

| Wave (plan steps) | Commit named | Lane | run_id | sel / exe | exit | workspace at submission |
|---|---|---|---|---|---|---|
| **Stage 5.5 baseline** (pre-implementation) | `d50efe7` | Python fast | `22bc61688aa24721815277f16e09072f` | 406 / — | 0 | clean (`dirty: false`) — **baseline** |
| | UNKNOWN | VerySlow | `a315086f4e234d0ea43e1ac14209a72c` | 0 / — | 5 | UNKNOWN |
| | UNKNOWN | JavaScript | `6f43c7bc5d4d4a19902aceeb8dea344c` | — | 0 | UNKNOWN |
| **Wave 1** (01+04) | `5807519` | Python fast | `b01ad31d9d304b5780d7e50417d06f56` | 454 / — | 0 | clean |
| | UNKNOWN | VerySlow | `43d4ecec1fea4c6291d0d4dc25cefb36` | 0 / — | 5 | UNKNOWN |
| | UNKNOWN | JavaScript | `f05d1a8b07624beab98e63c04609781d` | — | 0 | UNKNOWN |
| **Wave 1** (02+03) | `6a5865d` | Python fast | `0d13f57368634a1dbf18f77fe4c5a457` | 614 / — | 0 | clean |
| | UNKNOWN | VerySlow | `ad903ba4f1f4425f8ac7403d04bb5ac2` | 0 / — | 5 | UNKNOWN |
| | UNKNOWN | JavaScript | `59a4f35d4f87442a862da43e1f377786` | — | 0 | UNKNOWN |
| **Wave 2** (05) | `d25bd6c` | Python fast | `34f62fe1691647249126c6b261530a52` | 687 / — | 0 | clean |
| | UNKNOWN | JavaScript | `2dc809e8a49b474b91dd8b1878d26de1` | — | 0 | UNKNOWN |
| **Wave 2** (06) | `8985baa` | Python fast | `66c6c3452e4c4ba3910598ed36db7f7b` | 695 / — | 0 | clean |
| | UNKNOWN | JavaScript | `360e5464f2e247ffacbb1c5c0d38804e` | — | 0 | UNKNOWN |
| **Wave 2** (07) | `70bc7e3` | Python fast | `0544c24f381a4db0be2a7ab82816eb14` | 714 / — | 0 | clean |
| | UNKNOWN (attributed by submission time, 13:52 +03:00, after the 13:22 commit) | JavaScript | `b629f014bf6a4d5687d1f0a1721b911a` | — | 0 | UNKNOWN — broker history only, no captured receipt |
| **Wave 2** (08) | `bc2bc18` | Python fast | `9a45ba82db9f4783a614761bc1d9facb` | 726 / — | 0 | clean |
| | UNKNOWN | JavaScript | `f2dfd97014394d488c37df8a6060c2a6` | — | 0 | UNKNOWN |
| **Wave 2** (09) | `fec702f` | Python fast | `013d8de416f64c02955563f9df82b96d` | 748 / — | 0 | clean |
| | UNKNOWN | JavaScript | `d274800c1dcb4612981bc7f859d48018` | — | 0 | UNKNOWN |
| **Wave 3** (10+11) | `a75defe` | Python fast | `0d8f7f632ab04328b40ad47ae20e309f` | 749 / — | 0 | clean |
| | UNKNOWN | JavaScript | `b4306c60f09543d693172db66bc27f4b` | — | 0 | UNKNOWN |
| **Wave 4** (14) | `58655cb` | Python fast | `9d4572c2e8334292bd6a97252dda4c4e` | 773 / — | 0 | **dirty (`true`)** — worker tree, **not a valid commit receipt** |
| | `58655cb` | Python fast (re-run) | `0bb1fc7b14684217a2760813427d9a0e` | 773 / — | 0 | clean, `untracked: 0` — **the valid Wave-4 Python row** |
| | `58655cb` | JavaScript | `16030780ba6e4b658c23d59700400e3d` | — | 0 | clean (`dirty: false`) |
| | `58655cb` | VerySlow | `e5e2164db7774f7fb26f79fab69b4ada` | 0 / — | 5 | clean (`dirty: false`) — governed-empty |
| **Wave 4** pre-delivery (13 fix + 12) | `1918a6c` | Python fast | `8a88098570b2491cb8ef6759fb825210` | 777 / — | 0 | dirty, `dirty_paths: []`, `untracked: 2` (step-16 files) — worker-reported |
| | `1918a6c` | Python fast | `24c8444085df4e6f8de7904b717c12f2` | 777 / 777 | 0 | dirty — worker-reported |
| | `1918a6c` tree (digest `d7127bc2…`) | VerySlow | `5fcb5eaefbf44ca59599f48db4a6a0c3` | 0 / 0 | 5 | **UNKNOWN** (`workspace_dirty` not captured) — governed-empty |
| | `1918a6c` tree | Full `python -m pytest -q` | `67400959452e4172904ea730f09f9da9` | 777 / — | 0 | clean — 777 passed + 76 subtests |
| **Wave 5 / delivery** | **`51b5161`** | **Python fast** | `a689d1126ba843b8847acee24973befa` | **777 / 777** | **0** | **clean, `untracked: 0`, head `51b5161…`** |
| | `51b5161` tree (digest `fbf35698…`, no head field) | JavaScript, 8 tracked modules + both lane modules | `0fdca88312b146c79221e9bbbab23f7c` | — | 0 | clean (`dirty: false`) |
| | `51b5161` tree (digest `fbf35698…`) | Browser lane, combined glob (1st run) | `d88b5230567d48758963006e5bc96148` | — | **1** | clean (`dirty: false`) — **intermittent failure, see below** |
| | `51b5161` tree (digest `fbf35698…`) | Browser lane, combined glob (re-run) | `0ae9a9aa23914218b77c7b35778d86e9` | — | 0 | `dirty: false` (broker history) — **the passing re-run** |
| | `51b5161` tree (digest `fbf35698…`) | Browser lane, combined glob (confirmation) | `1eb7ab9b61bf4441ba806b4c454b1d8f` | — | 0 | clean (`dirty: false`) — **14 pass / 0 fail** |

Pass lines where the lane's own stdout was captured: baseline/fast rows report a clean exit; the two 777 rows
report `777 passed` (and `67400959` reports `777 passed + 76 subtests passed`); the JS 8-module suite reports
`117 / 117` at `1918a6c`/`58655cb`; the lane-only run reports `pass 14 / fail 0`; the full pytest run at
`1918a6c` reports no collection errors. A per-item pass line for every delivered oracle, produced locally at
`51b5161` and **not** as a gate, is in `test-migration-closure.md` §5.

No lane cluster names `7f552ea` (step 12's backend commit): it was created at 16:03:23 +03:00, the same second as
`1918a6c`, and is `1918a6c`'s parent — so the `1918a6c` pre-delivery cluster below covers both commits. The
Wave-4 Python row for `58655cb` (`9d4572c2…`) was taken on an uncommitted worker tree and is invalid; `0bb1fc7b…`
is the valid re-run.

## The Round-1 repair wave and the round-2 delivery identity — `5f8842e`

Round 1 of the code review returned `NEEDS-REVISION` at `453dcb9`; the repair is `a2f5f08` plus `fb5b912`; Round 2
returned `APPROVED-WITH-MINOR` at `5f8842e`. Round 1's verdict is committed in `5f8842e`'s
`reviews/code-review.md`; Round 2's record is present in the working tree at read-back and **not yet committed**
(see "What this record cannot establish").

The four lane receipts that name the repaired tree were submitted after the `5f8842e` commit
(`2026-11-29 18:50:13 +03:00` = `15:50:13Z`) within 41 seconds of it, and **all four share**
`workspace_digest_submitted = 60dfc6d521dd08feeff3f0703bb2a5fc20802b1b6734c39ebb0fa6add04179ce`:

| Commit named | Lane | run_id | sel / exe | exit | workspace at submission |
|---|---|---|---|---|---|
| **`5f8842e`** | Python fast-default | `acb246d142f341909307def7010d6ad3` | **798 / 798** | **0** | clean — **the delivered gate receipt** |
| | VerySlow (governed empty) | `534df751ac694abb82df13e4d0cda6f1` | 0 / 0 | **5** | clean — recorded zero-selection receipt (`child_exit_code_5`) |
| | JavaScript (8 tracked modules + both lane modules) | `ace3d8cce9c24a9d85a57ac6f7854483` | — | 0 | clean |
| | Browser lane (both lane modules, glob form) | `f2bab876613a4e438c839e3abd23e350` | — | 0 | clean |

**Provenance, the same two-source rule as above.** The broker store (`callagent test history`,
`callagent test status RUN_ID`) confirms for each row: `run_id`, adapter, argv, terminal state
(`child_exit_code_0`; `child_exit_code_5` for the VerySlow row), `submission_seq` 3440–3443, the timestamps and the
shared workspace digest. The `workspace_head_commit` / `workspace_dirty` fields were captured by the orchestrating
session that submitted the runs and are **not retained by the broker store** — exactly as for the Wave-5 rows below —
so the `5f8842e` attribution is by submission time after the commit plus the identical pinned digest, stated rather
than assumed, never inferred from a timestamp alone.

**Pass lines.** Fast-default `798 passed, 79 subtests passed`, exit 0 (verified independently by a local unbrokered
readback at `5f8842e`, which also reports the A3 lane module `9 pass / 0 fail` and the tracked JS suite
`128 pass / 0 fail`). The VerySlow row selects nothing by design — governed empty, 0 collection errors. The JS and
lane rows are `child_exit_code_0`; the broker's generic adapter stores no per-suite counts.

**Two earlier repair-wave runs are not valid commit receipts.** `f71a10819adc40309b1854ad93317a1b` (seq 3439,
fast-default, passed) and `86035e0692414c5b8c9f0cce70bc44e7` (seq 3438, one targeted test, passed) ran on the
pre-commit repair working tree at 15:48Z with `workspace_digest 8bd79fe1…` — before `5f8842e` existed. They are
recorded for completeness and carry no clean claim.

**Review rounds recorded.** Round 1 `NEEDS-REVISION` at `453dcb9` (the report is in `5f8842e`'s
`reviews/code-review.md`); Round 2 `APPROVED-WITH-MINOR` at `5f8842e` (the report is the uncommitted modification to
the same file at read-back). Neither verdict is a gate receipt, and neither is treated as one.

## The governed-empty VerySlow rows

Six VerySlow runs exist and **every one selected 0 tests**: `a315086f…` (baseline), `43d4ecec…`, `ad903ba4…`,
`e5e2164d…`, `5fcb5eae…` (all on pre-delivery trees) and `534df751ac694abb82df13e4d0cda6f1` (**the round-2 receipt,
which names the delivered tree `5f8842e`**). Each carries `child_exit_code: 5` and the broker therefore reports
`state: "failed"` with `selection_detail` "selection consistent: 0 selected = 0 executed + 0 not-run". Under the
governed-empty rule this is a **recorded zero-selection receipt**, neither a pass nor a test failure: exit 5 is
pytest's "no tests collected". Nobody may read the `failed` state as a red lane, and nobody may read it as green.

## One clean delivered identity — what reconciles and what does not

- **The delivered identity is `5f8842e`, and it has its own four receipts.** The round-2 section above names
  `acb246d1…` (fast-default, 798 selected = 798 executed), `534df751…` (VerySlow, governed empty), `ace3d8cc…`
  (JavaScript) and `f2bab876…` (browser lane), all on the shared digest `60dfc6d5…`. **These close the two
  first-delivery gaps**: G-1 (no in-scope VerySlow receipt naming the delivered commit) and G-6 (the JavaScript
  count resting on tree equivalence).
- **The first delivery's Python receipt: valid at `51b5161`, superseded.** `a689d1126ba843b8847acee24973befa` names
  `51b5161b0204da4ba4e6658f79be0daf5f743506` with `workspace_dirty: false`, `workspace_untracked_count: 0`,
  777 selected = 777 executed, exit 0. It was the receipt the first gate rested on, and it remains a valid receipt
  **for that tree**; it says nothing about the repaired tree.
- **The Wave-5 JavaScript and browser rows share one pinned tree.** `0fdca883…`, `d88b5230…`, `0ae9a9aa…` and
  `1eb7ab9b…` all carry `workspace_digest_submitted = fbf35698abfb5052846c30c86968e54b2dae1d6a46d2d53bf4d85e08d37759de`,
  the **same** digest as `a689d112…` — the clean `51b5161` tree. Only `a689d112…` carries the head-field; the other
  four are attributed to `51b5161` **by identical pinned digest plus submission time after the commit**, which is
  stated rather than assumed.
- **The 117 JavaScript count does not come from a receipt naming `51b5161` — historical.** The first-delivery JS
  receipt (`0fdca883…`) is a combined run of the eight tracked modules **and** both lane modules, and the broker's
  generic adapter stores no per-suite counts. The `117 / 117` line comes from clean runs at `1918a6c`
  (`d4bc066d12234f2f9fbd891ea732cbf1`) and `58655cb` (`25ddc478d3b14f009d5d83de7d2ac610`). Reconciliation: `51b5161`
  adds only `tests/browser-lane/*` and `tests/fl2va_a3_host.py`, so `git diff 1918a6c..51b5161 -- tests/*.test.mjs`
  is empty and the eight modules are byte-identical to the tree the 117 was measured on. The count is sound, but it
  was an **equivalence**, not a receipt naming the delivered commit; for `5f8842e` the JS receipt `ace3d8cc…` names
  the tree, and the repaired tree's tracked-suite count is 128 (local readback, `128 pass / 0 fail`).
- **No in-scope VerySlow receipt names `51b5161` — historical, closed for `5f8842e`.** The last pre-delivery VerySlow
  row (`5fcb5eae…`) shares the pinned digest
  `d7127bc20a9fc1cc796d3b57049e1c01d6e21f14f8a45048d8f100628e797817` with the pre-delivery `24c84440…` run on the
  `1918a6c` tree, i.e. it names that tree. Its result (0 selected) could not change at `51b5161` — the reasoning was
  recorded as an invariance, not a receipt. For the repaired delivery the record is no longer a reasoning step:
  `534df751ac694abb82df13e4d0cda6f1` names the `5f8842e` tree (digest `60dfc6d5…`), selects 0 and exits 5.
- **The gate conjunction.** For the delivered identity: fast-default (798 selected = 798 executed, 0 failed,
  0 collection errors) **AND** the in-scope hard VerySlow receipt (governed-empty: 0 selected, exit 5,
  0 collection errors) are both recorded with zero failures and zero collection errors. No baseline, identity-diff
  or "no new regressions" comparison is used as a pass condition anywhere in this record; the count progression
  406 → 454 → 614 → 687 → 695 → 714 → 726 → 748 → 749 → 773 → 777 → 798 is **forensic only**.

## The one intermittent lane failure

`d88b5230567d48758963006e5bc96148` (seq 3385, 16:20:39 local) failed with `child_exit_code: 1` on the combined
`node --test "tests/browser-lane/**/*.test.mjs"` invocation. The causes were investigated rather than assumed:

- a direct unbrokered run of the same command passed immediately (`ℹ pass 14 / ℹ fail 0`);
- the broker re-run `0ae9a9aa23914218b77c7b35778d86e9` passed (exit 0);
- the confirmation run `1eb7ab9b61bf4441ba806b4c454b1d8f` passed with `pass 14 / fail 0`.

The first failure's cause was **not established** (candidate: first-run cold start / contention while other lanes
ran in the same command). It is recorded as an intermittent first-run failure with two passing re-runs at the same
pinned digest, not as a flake to be quarantined: no marker, no skip and no retry-inside-the-test was added. Earlier
in the iteration the pre-fix RED `80b9ca3c1ba14e148ecc6c641d91ba18` (exit 1) was a **genuine** red — one strict
product check of the Automatic plan-state closure — and was fixed in `1918a6c`, not retried away.

## What this record cannot establish

- It cannot prove a lane result for any tree it has no **captured** receipt for: the Wave-2 step-07 JavaScript row
  (`b629f014…`) is the broker's terminal state only, with no `workspace_*` field, so its commit is attributed by
  submission time and it carries no clean claim.
- It cannot turn a `dirty: true` row into a commit receipt; `9d4572c2…` stays invalid and is superseded by
  `0bb1fc7b…`.
- It cannot prove a clean claim for the round-2 rows from the broker store alone: the `workspace_head_commit` /
  `workspace_dirty` fields are not retained there, so those four rows rest on the submitting session's captured
  fields plus the pinned digest and post-commit submission time. The same limitation applies to the Wave-5 JS/browser
  rows.
- It cannot close the record: **Round 2's verdict is present in the working tree, not committed** — the
  `reviews/code-review.md` modification at read-back is the Round-2 report. Merging without committing it would
  leave the delivered tree carrying only Round 1's `NEEDS-REVISION` record.
- It cannot show the browser lane is deterministic in general: one failure and two passes at one digest is
  evidence of an intermittent first-run effect, not of a zero-flake rate. The round-2 lane receipt
  (`f2bab876…`, exit 0) is one passing run, not a rate.
- It cannot vouch for the A3 committed receipt's **dependency hashes**: three of the ten no longer describe the
  delivered bytes (see `deferred-register.md` D-9). That is an evidence-binding defect, not a gate row.
- It says nothing about real providers, real weights, GPU, a real ComfyUI install or user media; see
  `deferred-register.md`.
- Pass counts are the lane's own summary lines; the broker's stored record keeps the terminal state, not the
  counts, so every count above is attributed to its source.
