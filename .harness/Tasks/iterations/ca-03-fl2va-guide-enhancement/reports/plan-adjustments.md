# Plan adjustments and deviations — ca-03-fl2va-guide-enhancement

Class P plan adjustments (`Harness files/Skills/workflow/references/execution-changes.md`) and deviation records taken
during the iteration, first recorded by step 15 at the delivery commit
`51b5161b0204da4ba4e6658f79be0daf5f743506` and re-recorded at the repaired delivery
`5f8842e6f751d98f162d606314786c8b79b8a6b2` (`5f8842e`; the Round-1 code-review repair is `a2f5f08` + `fb5b912`).
The approved plan-set identity stays bound; a Class P edit is a plan adjustment, not a re-approval, and no spec or
plan file was edited by this record.

Each row names what changed, why, who owns it, and the delivered evidence. "Delivered consequence" is what step 15
verified in the tree or in a receipt; it is not a re-approval of the adjustment.

## P-1 — the FL2VA carrier kind is an additive successor constant, not a member of `CARRIER_KINDS`

| Field | Record |
|---|---|
| Classification | Class P — plan step 05 / spec M2 execution shape |
| Change | The spec's M2 amend says "`CARRIER_KINDS` gains `\"resume\"`". Delivered instead: `CARRIER_KINDS = ("prepare", "regenerate", "auto")` **unchanged**, and the accepted FL2VA set published as a new additive constant. `prompt_enhancement.py:228–234`: `FL2VA_CARRIER_KINDS = CARRIER_KINDS + (RESUME_CARRIER_KIND,)`; the parser consumes the wider set at `prompt_enhancement.py:1223` (`if not isinstance(kind, str) or kind not in FL2VA_CARRIER_KINDS`). The mechanical amend M2 is therefore delivered as an **added assertion** in `tests/test_prompt_enhancement.py::test_published_constants_match_the_contract` (`assert pe.CARRIER_KINDS == ("prepare", "regenerate", "auto")` kept, `assert pe.FL2VA_CARRIER_KINDS == ("prepare", "regenerate", "auto", "resume")` added) rather than as a changed tuple. |
| Reason (as recorded in the delivered comment) | `CARRIER_KINDS` is pinned by two independent assertions, one of them outside step 05's file ownership, and the bounded FL2VA Extension (D-11a) is an additive acceptance — folding `"resume"` into the original tuple would have rewritten a pinned published constant that other steps' oracles hold, for no behavioural gain. The additive constant makes the wider set explicit and leaves the original contract literally intact. |
| Authorized by | plan decision D-11a (cited in the delivered comment at `web`-free backend: "Sanctioned contract amendment (CA-03 D-11a)"); the spec ledger's M2 row remains the record of the mechanical amend. |
| Delivered consequence | `tests/test_prompt_enhancement.py::test_published_constants_match_the_contract` PASSED; `tests/test_fl2va_approval_admission.py::test_the_resume_carrier_shape_is_bounded` (:593) pins the exact resume members; `tests/test_fl2va_record_head.py::test_carrier_accepts_the_bounded_typed_pair_on_manual_and_automatic` and `::test_carrier_refuses_partial_unknown_and_wrong_typed_members` pin accept/refuse at the typed layer. Detection power is unchanged (both tuples are asserted exactly), and the old closed-envelope oracles are the renamed pair at `tests/test_prompt_enhancement.py:1274`/`:1358`. |

## P-2 — the render module's ownership freeze moved the FL2VA resume oracles

| Field | Record |
|---|---|
| Classification | Class P — plan step 09 `Touches` / step 07 file ownership |
| Change | `CA-step-09` declares `tests/test_fl2va_resume_snapshot.py` (create) among its files and lists `tests/test_prompt_enhancement_render.py` among its touched modules. Wave 2 ran step 07 and step 09 in one wave, and `tests/test_prompt_enhancement_render.py` is step 07's file (frozen to its owner for the wave). The delivered resume oracle set therefore lives in the module step 09 already owned: `tests/test_fl2va_approval_admission.py` — `test_the_resume_carrier_shape_is_bounded` (:593), `test_the_snapshot_block_and_its_resume_id_are_derived_from_the_record` (:632), `test_resolve_resume_refuses_every_binding_mismatch` (:670), `test_a_resume_is_admitted_once_and_a_revoked_snapshot_is_stale` (:775) — and no `tests/test_fl2va_resume_snapshot.py` exists. |
| Reason | Two workers cannot edit one test module concurrently; creating a second new module for the same matrix would have split one oracle family across two files. The delivered module keeps the snapshot/admission/resume matrix together with the admission and payload oracles it depends on. |
| Delivered consequence | The declared name `test_resume_snapshot_binding_and_revocation` does not exist verbatim; its role is carried by `test_a_resume_is_admitted_once_and_a_revoked_snapshot_is_stale` (:775) plus the three oracles above (recorded as a mechanical re-point in `test-migration-closure.md` §6). Coverage is a strict superset: binding-mismatch matrix, one-shot admission, revocation, snapshot/resume-id derivation and the bounded carrier shape. The render module contains **no** FL2VA resume-snapshot oracle (its only `resume`-named item, `test_a_resumed_run_reuses_the_clip_an_interrupt_left_behind` at :2558, is the pre-existing seed-resume test, one of the 117 unchanged items). No expectation was dropped or loosened by the move. |

## P-3 — the browser lane runs by glob, not by directory, and had one intermittent first run

| Field | Record |
|---|---|
| Classification | Class P — plan step 13/16 receipt command; deviation (intermittent failure) |
| Change | The plan's receipt command form was `node --test tests/browser-lane/`. On Node v24.11.0 a **directory** argument is loaded as a module and fails with `Cannot find module …\tests\browser-lane`; the working form, used for every lane receipt, is `node --test "tests/browser-lane/**/*.test.mjs"`. Because the glob covers both lane modules, a single invocation now runs the A6 browser lane **and** the A3 composition lane. |
| Reason | Node's `--test` treats a non-`*.test.*` path as an entry module; the directory form has never run on this Node version. The glob form is the smallest command that runs both lane modules, and it is what the receipts name. |
| Deviation — intermittent first-run failure | The first broker run of the combined glob at the delivered commit, `d88b5230567d48758963006e5bc96148` (seq 3385), failed with `child_exit_code: 1` (`state: "failed"`, clean workspace). A direct unbrokered run of the same command passed immediately (`ℹ pass 14 / ℹ fail 0`); the broker re-run `0ae9a9aa23914218b77c7b35778d86e9` passed (exit 0); the confirmation run `1eb7ab9b61bf4441ba806b4c454b1d8f` passed with `pass 14 / fail 0`. The cause was **not established** — a first-run cold start / same-command contention is the candidate, not a finding. |
| Delivered consequence | The lane is not quarantined and no marker, skip or in-test retry was added. The red row stays in `gate-receipts.md` with its passing re-runs; the A6/A3 lane evidence rests on `1eb7ab9b…` (14 pass) and the committed A3 receipt (`ok: true`, `browser_ok: true`). If it recurs, the failing run's `checks[]` receipt must be captured before re-running. |

## P-4 — the spec's "the strip stays above the panel" versus the delivered in-flow DOM order

| Field | Record |
|---|---|
| Classification | Class P — spec wording vs delivered layout; recorded, spec **not** edited |
| Change | Spec §Frontend line 168 says "The strip stays above the panel and each clip's First/Last group stays aligned with its card." Delivered DOM order (`web/extender.js:11659`): `root.append(toolbar, generalSettings, enhancementPanel, refinePanel, refsSection, cards, refFileInput, frameFileInput)` — the PE panel sits **between the general row and the refine panel**, i.e. **above** `refsSection` (the media/reference strip) and the card row. The panel body is in flow (`position: static`, `zIndex: auto`, `:11306–11308`), so expanding it pushes the strip and cards down rather than overlaying them. |
| Reason | The wording describes the pre-change overlay layout (the panel body was `position: absolute` over the card row, so the strip was visible above it). Once the body became in-flow, the delivered order keeps the panel next to the controls it belongs to and above the strip it would otherwise cover. A6's acceptance requires non-occlusion and reachability, not a particular vertical order, and the browser lane measures that directly. |
| Delivered consequence | `tests/prompt-enhancement.test.mjs:1759` "the PE region is in flow, the cards keep their scroll region and prompt state survives" asserts no overlay, no offsets, internal scrolling and the card row as the scroll region; the A6 lane's hit tests at both viewports prove the media and PE controls are all reachable with the panel open. Measured geometry at `1918a6c` (browser lane): PE body −10.5…202.9, media strip 213.9…373.9, cards 380.9…1461.9. The spec sentence was **not** edited; this record is the deviation notice. |

## P-5 — the pre-request authored-schedule call site landed earlier than the plan assigned it

| Field | Record |
|---|---|
| Classification | Class P — plan step 03 call-site ownership vs delivery order |
| Change | `CA-step-03` assigns the pre-request authored/feasibility pass to the pure functions it owns and names the **call-site wiring** as step 08's (after the clips decode, before any credential read, request build or POST). Delivered: both schedule call sites landed together in `d25bd6c` ("give FL2VA its own record head and admit the supported path"), i.e. with **step 05's** commit — `extender.py:7783` `pe.validate_fl2va_authored_schedule(` (pre-request) and `extender.py:7930` `pe.fl2va_post_response_validation(` (post-response). `git log -S validate_fl2va_authored_schedule -- extender.py` and `git log -S fl2va_post_response_validation -- extender.py` each return `d25bd6c` and nothing later. |
| Reason | Step 05 owned the request path (`extender.py`'s FL2VA admission) and wired both passes while making the path un-sendable; step 08 later added the guide-row persistence this pass validates and did not need to move the call sites. The plan's two-pass split (its own D-13a, which resolves the spec's single "after decode and before any credential read" sentence) is intact — the *ownership label* moved, not the ordering. |
| Delivered consequence | The ordering property is asserted, not assumed: `tests/test_fl2va_guide_rows.py::test_the_authored_schedule_runs_before_any_credential_read` and `tests/test_fl2va_schedule_validation.py::test_three_movable_rows_in_a_22_frame_clip_are_infeasible` (zero provider calls) show the pre-request pass refuses before any environment read or POST, and `tests/test_fl2va_schedule_validation.py::test_the_authored_bounds_are_honoured_without_substituting_the_scan_placement` and `::test_a_fixed_row_after_a_movable_row_participates_in_the_gap` show the post-response pass honours the authored bounds on the merged series. |

## P-7 — the Round-1 code-review repair wave, and the three authorised changes inside it

| Field | Record |
|---|---|
| Classification | Class P — repair of review findings, plus the reviewer's three authorised changes (no spec/plan edit) |
| Change | Round 1 returned `NEEDS-REVISION` at `453dcb9` with five blocking findings; the repair is `a2f5f08` ("repair the review findings in the FL2VA enhancement backend") plus `fb5b912` ("declare authored edits and read the head back on arrival"), and Round 2 returned `APPROVED-WITH-MINOR` at `5f8842e`. Alongside the five blocker repairs the wave makes three changes the reviewer classified as authorised: (a) the working-state **declaration route drops the head's entries and coverage wholesale** (`extender.py:11805–11831`), because the declaration body carries no clip attribution, so the whole fingerprint is the only unit the advance can describe; (b) **`tests/test_prompt_enhancement_render.py::seed_fl2va_record`** (`:2965–3042`) is changed to seed the head's fingerprint with the production recipe over the host's own authored inputs instead of the literal `sha256(b"ca03-step06-authoring")` — a **fixture-only** change with no assertion inside the helper (it is a helper, not an oracle) and no other member changed; (c) **`test_pin_uses_applied_frame_only`**'s `_authored_value == 130` assertion is re-pointed to `entries == ()` and `action_state == "stale"` (the old assertion described exactly the behaviour R1-B3 removed; the pin capture itself is still asserted, `:815–817`). |
| Reason | Five behavioural gaps had to close before the delivery could be accepted: the FL2VA imagery never reached the request (R1-B1), no working-state declaration sender and no arrival readback (R1-B2), a toggle left a pre-toggle proposal `ready` (R1-B3), admission never compared the recomputed fingerprint with the head's (R1-B4), and participating identities were recycled across restarts (R1-B5). The three authorised changes are consequences, not scope additions: (a) is the only honest unit an unattributed declaration can revoke; (b) is what makes the fingerprint-gate oracle constructible without pre-advancing the head; (c) removes an assertion that asserted the very behaviour B3 removed. |
| Delivered consequence | Every repair is dispositioned with its oracle and falsifiability argument in `test-migration-closure.md` §5.1 (and the four unrecorded item changes in §7.1); the A3 receipt's staleness step and the fixture-only/re-point statements are there too. Round 2's non-blocking residue (`R2-N1` real-weights reuse benefit, `R2-N2` docstring, `R2-N3` toggle fingerprint ordering, `R2-N4` stale resume control) is `deferred-register.md` D-5…D-8; the receipt-hash binding defect found at closeout is D-9. **No spec, plan or review file was edited by this record**, and the fix did not add, remove or re-scope an acceptance id. |

## P-6 — deviations found during this closure that the iteration had not recorded

These were found by the step-15 item-level reconciliation, not taken as plan adjustments. None is a relaxation;
each is a record gap, and no product or test file was edited to close it.

| id | deviation | evidence | disposition |
|---|---|---|---|
| P-6a | `tests/prompt-enhancement.test.mjs` "the region follows the manifest hierarchy and exposes no refresh counter" gained **two assertions** (`clipExpandPrompt(clipId)` is a `BUTTON`; `clipReviewState(clipId)` has `role="status"`) with no disposition row of its own. Additive; nothing removed. | item diff at the delivered tree; the item passes in the JS suite and in the closure readback | record as an `add` collateral (Class P note or fold into step 11's `Adds`); no action required for correctness |
| P-6b | The two `tests/test_prompt_enhancement_flow.py` harness helpers `build_namespace` and `Scene::call` are amended (hmac + FL2VA module constants; `prompt`/`refine_enabled`/`continue_existing_video` kwargs). Declared only at the `harness-change` level. | item diff; both helpers are fixture plumbing, not oracles | record in the closure ledger (`test-migration-closure.md` §7); no action |
| P-6c | The `clipCopyToSource` → `clipCopyText` selector re-point inside "the action family is enable-gated …" is covered by R3's "shared selector is updated inside this authorised replacement" but is not itemized as an amended item. | item diff (one-line selector change, assertion otherwise identical) | record in the closure ledger §6/§7; no action |
| P-6d | `test_published_constants_match_the_contract` was amended by an added assertion while the original tuple assertion was kept — the declared M2 said the tuple gains the member. | §P-1 above | recorded; P-1 is the adjustment |
| P-6e | `web/extender.js:11261–11264` still said "the body is an overlay" (the old block sat at `:10729–10731`), contradicted by the delivered in-flow body and by the accurate comment above it. Comment-only; no oracle pins it. | read of the file at the delivered tree | **closed**: the frontend owner corrected it and it is committed in `0bd3317` (comment-only, 4 insertions / 3 deletions, block now at `:11261–11264`); `deferred-register.md` D-4 records the correction |

## What was *not* adjusted

- No spec or plan file was edited by any record in this file; the spec's sha256 binding is untouched.
- No gate, lane, marker, quarantine, exclusion or run-scope was changed: the fast-default and VerySlow commands, the
  Node suite and the lane commands are the ones `gate-receipts.md` names.
- No acceptance id was added, removed or re-scoped; A5 keeps its `(i)`/`(i.b)`/`(ii)` split, A7 its `a`/`b`/`c`
  split, and A4 its six precedence and five collision rows.
- The plan's wave/level structure and file-ownership map were followed; the adjustments above are executions of
  decisions the plan already delegates (D-11a, D-13a) plus the three delivery-order deviations (P-2, P-3, P-5).
