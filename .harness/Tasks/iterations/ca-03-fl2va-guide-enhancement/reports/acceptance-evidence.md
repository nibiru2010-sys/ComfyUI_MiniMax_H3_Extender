# Acceptance evidence — ca-03-fl2va-guide-enhancement

The A1–A7 evidence record for step 15 (`CA03-15`), written at the delivered commit
`51b5161b0204da4ba4e6658f79be0daf5f743506` and reconciled against the iteration base
`91f1415933755e86d352670b17851b5b98dc8cd4`. Companion records: `gate-receipts.md` (the brokered
lane receipts), `test-migration-closure.md` (the lifecycle ledger, named successors and item-level
reconciliation), `plan-adjustments.md` and `deferred-register.md`.

This file states what each acceptance id rests on, what the lane receipts prove, and what none of them claims.
It runs no gate.

## 1. Receipt forms, and the byte space of every hash

| Tag | Receipt |
|---|---|
| **FD** | member of the brokered fast-default lane `a689d1126ba843b8847acee24973befa` — 777 selected = 777 executed, exit 0, `workspace_dirty: false`, `workspace_untracked_count: 0`, head `51b5161` |
| **VS** | the in-scope hard VerySlow lane — governed-empty: 0 selected, exit 5, 0 collection errors (see `gate-receipts.md`; no receipt names `51b5161`, gap G-1) |
| **JS** | the tracked Node suite (eight `tests/*.test.mjs` modules, stubbed DOM): `0fdca88312b146c79221e9bbbab23f7c` at the delivered tree (combined run, clean); the `117/117` count line comes from `d4bc066d12234f2f9fbd891ea732cbf1` / `25ddc478d3b14f009d5d83de7d2ac610` (gap G-6) |
| **A6** | the isolated browser lane: `1eb7ab9b61bf4441ba806b4c454b1d8f` — 14 pass / 0 fail at the delivered tree (re-run `0ae9a9aa23914218b77c7b35778d86e9`); its per-run receipt is ephemeral by design (see §2 A6 and §5) |
| **A3L** | the offline composition lane: `tests/browser-lane/fl2va-a3-lane-receipt.json` — `ok: true`, `browser_ok: true`, `unavailable: null`, 13 sequenced steps |
| **RB** | closure readback, **not a gate**: an unbrokered local run at `51b5161` (`777 passed, 76 subtests passed`; JS module `59/59`) used only to obtain per-item PASSED lines |

**Hash space.** Every sha256 below is over the **worktree bytes the lanes read** — the space the lane
receipts record. The repository stores the same text with LF line endings (CRLF on checkout), so a hash of a
`git show` blob differs by line-ending normalization only; that equality was verified for every file listed here
except `web/extender.js`, whose worktree text now also carries the comment-only correction described in
`deferred-register.md` D-4 (closed) — its receipt hash is still the one the delivered commit's bytes produced.

## 2. A1–A7, every sub-case on its own line

### A1 — one aligned integer authority

- **Oracles.** `tests/test_fl2va_fixtures.py::test_alignment_vectors_recompute_from_the_documented_formula`
  (15.0 → 362, 15.01 → 362, 8.0 → 192, 4.75 → 124, 11.0 → 277, 0.9375 → 22),
  `::test_equal_aligned_negative_control_pair` (15.00/15.01 are one aligned length, two durations),
  `::test_frame_counts_and_presented_seconds_recompute` (last-frame 15.04 s, playback 15.08 s),
  `::test_guide_seconds_are_index_over_fps_timestamps` (index/24, never a duration conversion),
  `::test_one_content_identity_attaches_once_across_roles_and_clips`,
  `::test_every_imagery_variant_comes_from_one_builder`,
  `::test_at_limit_fixture_is_exactly_at_both_bounds`, `::test_over_image_count_fixture_is_refused_before_any_read`,
  `::test_over_byte_fixture_exceeds_by_exactly_one`;
  `tests/test_prompt_enhancement_flow.py::test_fl2va_scene_carries_frame_count_and_guide_rows` (:2405),
  `::test_fl2va_preflight_rejects_before_any_request` (:2656),
  `::test_fl2va_accepted_entries_persist_resolved_indices` (:2688);
  `tests/test_prompt_enhancement.py::test_fl2va_request_proposal_uses_the_fl2va_decoder_after_one_post` (:3952).
- **Form / result.** FD — pass. One aligned integer reaches the roster, the last-frame timestamp, the review
  display and the conditioner; identical bytes across roles attach once with native per-clip ordinals; both HTTP
  limits are refused before any credential read.
- **Under its own line.** The 15 s → 362-frame pair is asserted in the vector table and again in the fixture's
  `EXPECTED_FRAME_COUNTS`; the equal-aligned negative control is a separate oracle.

### A2 — guide rows, schedule legality, pins

- **Oracles.** `tests/test_fl2va_guide_rows.py::test_legacy_modern_guide_discriminator` (:449),
  `::test_modern_rows_are_never_coerced`, `::test_strict_modern_validation_matrix`,
  `::test_malformed_modern_rows_spend_nothing`, `::test_pin_uses_applied_frame_only` (:736),
  `::test_a_late_toggle_reply_never_overwrites_a_later_edit`,
  `::test_toggle_remove_reload_add_keeps_ids_and_authored_values`,
  `::test_the_authored_schedule_runs_before_any_credential_read`,
  `::test_payload_rows_report_ownership_and_never_a_proposed_applied`, `::test_off_parity_keeps_the_authored_guide_indices`;
  `tests/test_fl2va_schedule_validation.py` — interior/gap/anchor/duplicate/order matrix,
  `::test_three_movable_rows_in_a_22_frame_clip_are_infeasible`,
  `::test_the_authored_bounds_are_honoured_without_substituting_the_scan_placement`,
  `::test_a_schedule_legal_only_as_the_provider_subset_is_refused`,
  `::test_both_passes_read_no_environment_and_touch_no_file`.
- **Form / result.** FD — pass. A legacy row normalises to Fixed with deterministic ids that survive
  save/reload and are never reassigned; strict modern validation rejects raw-value violations with clip and row;
  local infeasibility spends zero online requests; 131/132/130 keep authored, proposed and applied distinct.
- **Under its own line.** The cue grammar is a separate oracle set in the same module (`[G<n>]` exactly-once,
  missing/unknown/repeated/misplaced, raw time or frame assertion, `cuts` key, competing schedule).

### A3 — review-first action plan, arrival, late responses

- **Oracles.** `tests/test_prompt_enhancement_flow.py::test_action_plan_counters` (:2978),
  `::test_unlock_keeps_covered_approval_admittable` (:3163);
  `tests/test_fl2va_approval_admission.py::test_the_payload_exposes_the_token_and_an_admitted_approval_renders`,
  `::test_an_approval_for_an_earlier_revision_is_stale_with_categories`,
  `::test_a_paused_response_released_after_an_edit_publishes_nothing` (:922),
  `::test_an_identical_bytes_regeneration_mints_a_new_generation` (:969),
  `::test_an_automatic_run_admits_once_and_a_terminal_token_costs_nothing` (:477);
  `tests/test_fl2va_record_head.py::test_head_declaration_advances_revision_and_edit_then_prepare_is_admitted`
  (:1224); JS `copy text reports a clipboard failure without mutating or disabling Approve`
  (`tests/prompt-enhancement.test.mjs:1808`); A3 lane `test_review_first_prepare_review_expand_copy_approve`
  (`tests/browser-lane/fl2va-a3-lane.test.mjs:75`).
- **Form / result.** FD + JS + A3L — pass. Prepare costs one provider call and zero renderer entries; Approve
  spends **no additional** provider call (the lane's cumulative `provider_calls` is still 1 at that step), one
  admission and one renderer entry; Expand/Copy are side-effect free; every action-plan row is counter-asserted;
  a paused/late response costs zero additional calls; identical bytes mint a new approval generation.
- **Under its own lines.** The lock and unlock branches, repeated Prepare, the zero-eligible hard error,
  Regenerate all, Regenerate one (peer bytes kept, new generation) and the stale-approval refusal each have their
  own assertion inside `test_action_plan_counters` / `test_unlock_keeps_covered_approval_admittable`.

### A4 — response grammar and the precedence table

- **Six row cases.** `tests/test_prompt_enhancement.py::test_status_precedence_refusal_vs_truncation` (:3716):
  envelope `refusal` with a valid-looking body; message-level refusal; `finish_reason: refusal`;
  `content_filter`; `length` as incomplete; unknown `status` as invalid.
- **Five collision rows.** `::test_status_precedence_collision_rows` (:3765):
  (a) an anchored plain reply outranks `length`; (b) a structured refusal outranks `length`; (c) `length` outranks
  an invalid look-alike; (d) an envelope refusal outranks everything; (e) `length` outranks a valid `ok` answer.
- **Anchored-refusal branch.** `::test_anchored_refusal_in_plain_reply_is_refused_and_mid_sentence_is_invalid`
  (:3792) — sentence-initial allowlisted phrase → refused `other`; mid-sentence → invalid.
- **Wrappers.** `::test_parse_keeps_envelope_one_fence_and_text_blocks` (:2426) accepts envelope, one fence and
  text blocks; `::test_strict_parse_rejects_prose_wrapped_and_two_objects` (:2459) rejects prose-wrapped,
  bare-object, array, second-fence and two-object bodies.
- **Typed reasons and zero renders.** `tests/test_fl2va_approval_admission.py::test_a_refused_answer_is_its_own_bounded_payload`
  (:368), `::test_an_incomplete_answer_is_its_own_bounded_payload` (:383),
  `::test_an_invalid_answer_is_its_own_bounded_payload` (:401),
  `::test_an_automatic_run_admits_once_and_a_terminal_token_costs_nothing` (:477).
- **Form / result.** FD — pass. Every non-ok branch is zero renders with no replacement record and no raw
  response exposed; the UI distinguishes refusal from invalid.

### A5 — reuse digest, provenance, resume

| Sub-case | Oracle | Form / result |
|---|---|---|
| **(i)** non-text inputs | `tests/test_prompt_enhancement_render.py::Fl2vaReuseDigestTests::test_reuse_digest_covers_non_text_inputs` (:3824) — three variants: guide image bytes, effective seed, role-bound peer image | FD — each variant misses for its own clip and samples once, the conditioner spy receives the unchanged text and indices, the peer reuses; a prompt-only digest would pass all three |
| **(i.b)** index term | `…::Fl2vaReuseDigestTests::test_reuse_digest_covers_index_with_prompt_only_stored_digest` (:3881) — stored digest prompt-only, current index 131 → 132 | FD — stored digest compares equal, the versioned digest differs, the decision misses, the spy receives 132, the peer reuses |
| **(ii)** composed flow | `…::Fl2vaComposedFixedIndexTests::test_reuse_digest_composed_fixed_index_change_misses` (:4197) | FD — identical provider bytes both runs, one authored index differs; the emitted timestamp changes 5.46 s → 5.50 s **and** the index; only (ii) asserts the emitted text changed |
| **provenance** | `…::Fl2vaProvenanceClassTests::test_provenance_classes_at_computed_decision` (:4317) | FD — enhanced exact reuses; enhanced mismatch including a timing-only change misses; an unprovenanced descriptor is `unknown` and misses in Off; a migration-stamped legacy Off control keeps the old cache; Validated still locks |
| **resume** | `tests/test_fl2va_approval_admission.py::test_a_resume_is_admitted_once_and_a_revoked_snapshot_is_stale` (:702), `::test_resolve_resume_refuses_every_binding_mismatch` (:597), `::test_the_snapshot_block_and_its_resume_id_are_derived_from_the_record` (:559) | FD — the completed clip is kept and the unfinished clip's effective inputs are kept with zero provider calls; absent/mismatched/revoked snapshots refuse before sampling; a second in-flight Resume is refused; a failed Resume stays retryable |

**Under its own line.** The index-only control is deliberately not a reachable flow state and proves only that
the index term is in the digest; the interrupted-batch and stale-terminal-callback cases write no pin
(`tests/test_fl2va_guide_rows.py::test_pin_uses_applied_frame_only`).

### A6 — the isolated browser lane (both viewports, hit tests, negative control)

- **Oracles.** `tests/browser-lane/fl2va-browser-lane.test.mjs`:
  `test_panel_is_in_flow_and_controls_are_hit_testable` (:57), `test_the_negative_control_is_permanent` (:138),
  `test_focus_and_approval_survive_expand_copy_resize_and_scroll` (:184),
  `test_authored_modes_and_the_automatic_state_closure` (:201),
  `test_receipt_carries_the_dependency_set_and_parses` (:249),
  `test_confinement_terminates_children_and_keeps_artefacts_in_the_temp_root` (:272),
  `test_lane_is_fail_closed_without_a_browser` (:159). In-DOM half: `tests/prompt-enhancement.test.mjs:1759`.
- **What ran.** A real headless Chromium-class browser, discovered from the standard candidates (or
  `H3_BROWSER_PATH`), driving the real `web/extender.js` through the host shim (`fl2va_host_shim.mjs`) at the two
  declared viewports (`LANE_VIEWPORTS`) on both **shipped** templates. 126 checks / 7 tests at `1918a6c`; 14 lane
  tests at the delivered tree (`1eb7ab9b…`), 0 failed.
- **Per-control hit test.** Every changed media and PE control is discovered by role/accessible name and the
  element at its visual centre must be that control or its descendant: per-clip First load/replace/remove, the
  First ownership toggle, Last load/replace/remove, guide add, guide image replace, guide remove, guide
  timing-mode and frame field, the panel expand/collapse, the PE mode dropdown, Prepare, Regenerate all, the
  per-clip Regenerate, Copy text, Approve and Resume when present.
- **Focus / approval invariants.** Expand/Collapse and Copy keep focus predictable and alter no approval; resize
  and scroll move no focus and no approval (`test_focus_and_approval_survive_expand_copy_resize_and_scroll`).
- **Authored modes and the Automatic closure.** Review first and Automatic open in their authored modes with the
  expected labels; Automatic exits `automatic-preparing` into `automatic-generating`, then
  `automatic-applied` / `automatic-interrupted`, with `automatic-refused` / `automatic-invalid` on failure —
  never `automatic-ready`, never an unqualified or compound member
  (`test_authored_modes_and_the_automatic_state_closure`).
- **Controlled negative control — permanent.** A synthetic overlay is placed over a control and the lane must
  report the overlap, i.e. `negative_control.pass === true` requires the overlapped control's hit test to fail;
  the lane is not allowed to pass with a negative control that "succeeds". `test_the_negative_control_is_permanent`
  keeps it in the lane rather than a one-off run.
- **Dependency set with sha256 per file** (worktree bytes at the delivered commit):

| File | sha256 |
|---|---|
| `web/extender.js` | `c9ff08054e0891252c2d983c873bb9493903aca04a39333c47ac9c34fb326cc1` (receipt-space; the current worktree carries the comment-only D-4 correction, `72fcb614…`) |
| `Workflow/H3 FL2VA PE test 1 - review first.json` | `ed8ba448868cef36a98db042ab5fd8d3cb4dd68c8c3e075e69c4d40b0af4678e` |
| `Workflow/H3 FL2VA PE test 2 - automatic.json` | `2636330cfa299e2d79f6a3e9406ed5d38e6561e1ce743ade01ad18799463e4ab` |
| lane modules (for identity, not the product under test) | `fl2va_browser_lane.mjs` `d7e0a5274fbb7cb353376277694e6ede454de19bbdc2fb5501333143b29b361c`; `fl2va_host_shim.mjs` `73ad75c279f055953d99e4a106ee1d4ebd5b72a366f692635df8ead80844276f`; `fl2va-browser-lane.test.mjs` `19f549d295add9122d3991762f610d2d8bd77e1608cc179c3e4d56c0238ea3d4` |
| local stand-in URL | `http://127.0.0.1:<ephemeral port>/…` — a per-run loopback URL served by the lane; no file hash, and the lane navigates to no other origin |

- **The receipt is ephemeral by design.** The lane writes its machine-readable receipt inside its run temp root
  (`{ checks[], negative_control, confinement, viewports, browser }`) and the test asserts that receipt exists,
  parses, carries the dependency set and is removed with the temp root. There is therefore no persisted A6
  artifact to re-inspect offline; the permanent evidence is the oracle set above plus the run ids in
  `gate-receipts.md`. This limitation is stated, not hidden.

### A7 — dispatch, cross-mode replay, unsupported inputs

**a. Positive approved FL2VA dispatch.**
`tests/test_prompt_enhancement_render.py::Fl2vaDispatchTests::test_fl2va_dispatch_uses_fl2va_renderer_with_dormant_motion`
(:3191) and `::Fl2vaHandoffStaticTests::test_fl2va_renderer_adapter_signature_matches_call_site_and_target` (:3056).
With a synthetic no-weight host, fake transport and fake loader/conditioner/sampler,
`generation_mode=fl2va`, a **dormant** `motion_context=true` and a current approved FL2VA proposal: the approved
prompt, guide indices and attachment roster reach the FL2VA conditioning boundary unchanged; the FL2VA renderer
and manifest are selected; the Ref2VA renderer, Ref2VA manifest and Ref2VA Motion path are never invoked; one
sample occurs; the dormant flag is admitted, never refused. FD — pass.

**b. Cross-mode replay.**
`::Fl2vaDispatchTests::test_cross_mode_approval_replay_is_refused` (:3307) and
`tests/test_fl2va_approval_admission.py::test_a_same_mode_issued_token_is_refused_across_modes` (:793). A current
Ref2VA approval replayed into FL2VA and a current FL2VA approval replayed into Ref2VA are each refused with zero
provider calls, zero samples, no write, no admission and no head advance. FD — pass.

**c. Unsupported inputs.**
`tests/test_prompt_enhancement_flow.py::test_unsupported_fl2va_inputs_spend_nothing` (:2583), seven
parametrizations: `previous_clip_first_source`, `continue_existing_video`, `continue_existing_video_loaded`,
`prompt_pack_lazily_connected`, `prompt_pack_connected`, `latent_refine`, `run_mode`. Each fails with exactly zero
provider calls, zero samples, no render, no state change and a bounded message naming the combination. The dormant
Motion flag is **not** in the set: no check may reject it. FD — pass.

**The A7 stand-in host receipt.** The no-weight host lanes are pytest oracles inside the fast-default suite (FD,
`a689d112…`, 777 selected = 777 executed):
`tests/test_fl2va_fixtures.py::test_host_prepare_run_drives_the_real_enhancement_path`,
`::test_host_confines_its_files_and_leaves_nothing_after_close`,
`::test_host_is_safe_to_run_twice_in_one_session`,
`::test_host_reads_no_real_credential_and_no_process_environment`,
`::test_standin_roots_resolve_inside_and_teardown_refuses_outside`. The fixture's expected values live in-repo
(durations 15/8/4.75/11.00 s → 362/192/124/277 frames; guide **indices** 114/131/132/264 inside the 362-frame clip;
the 15.00/15.01 equal-aligned negative control), so no private standalone workflow is read.

| A7 dependency | sha256 (worktree bytes at `51b5161`) |
|---|---|
| `extender.py` | `80e462b10b71ebcf73e10ab46abf0655217e19e27c41eae4d5a70121b1b26e05` |
| `fl2va_engine.py` | `adb31462f3ae1bb21b955801af7cc870b9e41d8b64908170f774c60c88761335` |
| `prompt_enhancement.py` | `046ac8e6f7d55509268333c0658b28038ff9c54de4bc33ba3c3fcba9f3f30af6` |
| `Workflow/H3 FL2VA PE test 1 - review first.json` | `ed8ba448868cef36a98db042ab5fd8d3cb4dd68c8c3e075e69c4d40b0af4678e` |
| `Workflow/H3 FL2VA PE test 2 - automatic.json` | `2636330cfa299e2d79f6a3e9406ed5d38e6561e1ce743ade01ad18799463e4ab` |
| `tests/fl2va_host_standin.py` (host + fake doubles) | `0f01235fb4309f8e8d2d536827304a97dff8bd3f88291da54278f6083d153b8e` |
| `tests/fl2va_fixtures.py` (fixture, fake transport, spies) | `a7bc9f8eab8a8566dba4655a0ea8003a29b7891006680ef823f4a03d003882d7` |

Fake transport, fake loader/conditioner/sampler and the confirmation of no spend: **no paid call, no GPU, no real
weights and no user media were involved in any lane** — the transport is a recording double, the loader/conditioner/
sampler are spies, the images are synthetic descriptors, and every conditioner call the A3 receipt counts (6) went
to the fake conditioner inside the stand-in host.

## 3. Benefit classification

Required outcomes → oracles:

| Required outcome | Oracle |
|---|---|
| No stale publication or admission | A3 (approval/revision/stale oracles), A7.b (cross-mode replay) — counted |
| Approval needs no second online call | A3 / A3L counters: 1 provider call for Prepare, no additional call for Approve |
| No reuse across changed authored inputs | A5(i)(i.b)(ii) plus the provenance class matrix |
| No spend or render for unsupported inputs | A7.c — seven parametrized refusals with zero calls and zero samples |

Qualitative, checked structurally only: the review prompt is comfortable to read without changing approval, and
guides remain usable while PE is open — both as A6 hit tests, geometry and the in-flow DOM test, **not** as a
readability measurement.

**Not claimed:** improved story pacing (no oracle); provider success rate (fake transport only); visual parity on
real weights (no weights were loaded; any real-weights run is a separate, optional, non-gating user acceptance);
the provider's own response-format behaviour beyond the recorded fake replies; any latency, throughput, token or
spend property.

## 4. Environmental attestation (per bound criterion, as observed)

1. **Real-process spawning.** Every gate lane ran as a broker child; the browser lane spawned a headless browser
   under a test-only profile inside one run temp root and terminated it
   (`test_confinement_terminates_children_and_keeps_artefacts_in_the_temp_root`); the A3 lane launched its host
   inside its own run root; every child was terminated by the lane that started it.
2. **Environment-variable reads/writes.** No credential variable (`GIT_TOKEN_CLASSIC`, the provider API-key
   variables) was present in any lane or any child environment; the tests pass `RaisingEnv` and transport doubles
   rather than mutating `os.environ`; the JS suite reads only `H3_EXTENDER_SOURCE`, pointing at the clean worktree's
   `web/extender.js`.
3. **Home/cache resolution.** Cache and temp roots were redirected inside the run temp roots; the stand-in host's
   roots resolve inside and its teardown refuses an outside root.
4. **Live dispatch or provisioning.** No agent dispatch, service start, model download or weight load occurred in
   any lane; the broker published `workspace_head_commit` / `workspace_dirty*` as recorded in `gate-receipts.md`;
   the installed service, models and weights were never started, downloaded or modified.
5. **Config/whitelist plumbing.** The repository `config.yaml` was read only and is unchanged; the stand-in host's
   workflow/config were generated inside the temp root and discarded with it.
6. **Recursive deletes.** Deletes stayed inside the run temp roots; the A3 lane's run-root removal and the browser
   lane's teardown are asserted by their own oracles.

## 5. Evidence index

| Evidence | What it proves | What it cannot |
|---|---|---|
| `reports/gate-receipts.md` | the broker run id, selection counts, exit code, named commit and workspace state of every gate receipt in wave order, reconciled against `51b5161` and one pinned tree digest | it is a record, not a runnable proof; it cannot validate a dirty-tree row, cannot supply a count the broker never stored, and cannot substitute for a VerySlow receipt that names the delivered commit (G-1) |
| `tests/browser-lane/fl2va-a3-lane-receipt.json` — the **composition ledger** (`sequence`, `counters`, `render_inputs_used.per_step`, `dependency_set`, `browser`, `ok`, `browser_ok`, `defects_observed`) | the A3 offline composition lane's machine-readable record: 13 sequenced steps with per-step evidence, the render-input ledger proving Prepare resolved **no** render-only input, the counters (5 admissions / 5 renderer entries / 7 provider calls / 6 sampler calls), and a sha256 per dependency — all ten recomputed and matched at read-back | it is one lane's snapshot, not a gate; it says nothing about real providers or weights; the committed copy is structurally validated by the lane test and is **not** compared step-by-step to a fresh run, so a stale committed copy would still pass that check (D-2) |
| the **A6 browser lane's machine-readable output** (per-run `receipt` inside the run temp root: `checks[]` with hit-test geometry, `negative_control`, `confinement`, `viewports`, `browser.product`) | that a real browser at both viewports discovered and hit-tested every changed control, that the permanent negative overlay failed as designed, that focus/approval invariants held, and that the lane was confined to one temp root | the receipt is ephemeral by design (asserted to live inside the run temp root and be removed with it), so there is no persisted artifact to re-inspect; a green lane cannot be re-derived offline from the repository alone (D-3c, D-3e) |

## 6. Residual risks and open items

| id | item | owner | route |
|---|---|---|---|
| **G-1** | **No in-scope VerySlow receipt names `51b5161`.** The last one (`5fcb5eae…`, 0 selected, exit 5) names the pre-delivery `1918a6c` tree digest `d7127bc2…`; its zero selection is invariant at the delivered commit (no `test_*.py` added, selection 777) but that is reasoning, not a receipt. | orchestrating session | **running it**; the row in `gate-receipts.md` is replaced when the receipt exists |
| **G-6** | The 117 JavaScript count rests on tree equivalence (`1918a6c` → `51b5161` differ only by new lane files); the delivered-tree JS receipt is a combined 8-module + 2-lane run whose per-suite counts the broker did not store. | orchestrating session | **running a JS lane that names the delivered commit**; note it will report the pending comment-only edit as dirty unless that edit is committed first |
| **G-2** | The intermittent browser-lane first-run failure (`d88b5230…`, exit 1) has no established cause; two re-runs passed at the same digest. | step 13 owner / next iteration | keep the lane un-quarantined; if it recurs, capture the failing `checks[]` receipt before re-running |
| **G-3** | `tests/browser-lane/fl2va-a3-lane-receipt.json` embeds absolute worktree paths and is never content-compared to a fresh run. | step 16 owner | `deferred-register.md` D-2 |
| **G-4** | The lock-release robustness defect found while de-flaking (a Windows sharing violation can strand a live-PID lease and refuse a retryable action). | backend | `deferred-register.md` D-1, new issue |
| **G-5** | Undeclared additive assertions and helper amends, and the M2 execution shape — now dispositioned in `test-migration-closure.md` §7.1; the stale overlay comment is corrected in this tree (`deferred-register.md` D-4, closed). | plan owner / frontend | no product or test file was edited by step 15 itself |
