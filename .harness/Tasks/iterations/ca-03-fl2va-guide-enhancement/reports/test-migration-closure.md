# Test-migration closure and acceptance evidence — ca-03-fl2va-guide-enhancement

Closure declaration for step 15 (`CA03-15`), first written at the delivery commit
`51b5161b0204da4ba4e6658f79be0daf5f743506` and **re-reconciled at the repaired delivery `5f8842e6f751d98f162d606314786c8b79b8a6b2`**
(`5f8842e`, the tree Round 2 approved; the repair commits are `a2f5f08` and `fb5b912`), against the iteration base
`91f1415933755e86d352670b17851b5b98dc8cd4` (`91f1415`, the spec's `base_commit`). This file writes no product, test,
plan or spec file; it records what the delivered tree and the delivered receipts actually contain.

**Method, stated so the claims can be re-run.** Item-level reconciliation is not a diff stat: every item of every
modified test module was extracted on both revisions — Python with `ast` over `git show <rev>:<path>` (function and
class-method items, exact source segments), JavaScript by segmenting the module at top-level `test(` markers — and
compared by exact text. A name present on both revisions with an identical segment is *unchanged*; identical name
with a changed segment is *amended*; a name only in the delivered revision is *added*; a name only at the base is
*removed*. Per-item pass lines were then read from an unbrokered local run at the delivered commit
(`python -m pytest -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal -v` →
`798 passed, 79 subtests passed` at `5f8842e`; the pre-repair readback at `51b5161` was `777 passed, 76 subtests`;
`node --test --test-reporter=spec "tests/*.test.mjs"` → `128 pass / 0 fail` at `5f8842e`, the pre-repair count was
`59 pass / 59`); those lines are a **closure readback, not a gate receipt** — the brokered gates are in
`gate-receipts.md`.

## 1. The lifecycle declaration, in the schema's own names

The plan declares seven lifecycle fields; the schema names are used below, never prose labels.

| Schema field | Declaration | Delivered |
|---|---|---|
| `retire` | **none** — nothing was retired without a successor | confirmed: the only removals are the `replace-semantic` items in §2 |
| `amend-mechanical` | **2** (M1, M2) | both in `tests/test_prompt_enhancement.py`, §3 |
| `replace-semantic` | **6** (R1–R6) | all six delivered, §2 |
| `preserve` | the enumerated preserved set | byte-unchanged, §4 |
| `add` | the new oracles for A1–A7 | 37 named successors (§5) + the per-step oracles + the Round-1 repair-wave oracles (§5.1) |
| `harness-change` | step 04 fixtures/stand-in host, step 13 browser lane + host shim, step 16 A3 host + A3 lane | 8 new harness modules (`tests/fl2va_fixtures.py`, `tests/fl2va_host_standin.py`, `tests/fl2va_a3_host.py`, `tests/browser-lane/fl2va_browser_lane.mjs`, `tests/browser-lane/fl2va_host_shim.mjs`, `tests/browser-lane/fl2va-browser-lane.test.mjs`, `tests/browser-lane/fl2va_a3_lane.mjs`, `tests/browser-lane/fl2va-a3-lane.test.mjs`) plus the committed lane receipt, all delivered |
| `quarantine` | **none** — no new marker, no existing quarantine changed | confirmed: no `quarantine` marker was added; `pytest.ini` unchanged |

The plan's `test_migration_dispositions` list has nine rows (one mechanical-amend row, five `replace-semantic` rows,
one `preserve`, one `add`, one `harness-change`); the six `replace-semantic` **items** are R1–R6 below, which is
what "six semantic Replace rows" in the plan's `Replaces` field means.

## 2. `replace-semantic` — what was retired, why it existed, what survives

Every retired expectation asserted something the approved spec supersedes. None was dropped: each names the
delivered successor oracle, its file and line, and the detection power that survives.

### R1 — "FL2VA is always refused" (scope gate)

- **Retired expectation.** `tests/test_prompt_enhancement_flow.py` `SCOPE_CASES` carried a
  `("fl2va", {"generation_mode": "fl2va"}, "MODE: FL2VA")` refusal row consumed by
  `test_scope_gate_refuses_every_unsupported_combination` and by the `test_scope_error_is_none_for_off`
  parametrization; and
  `tests/test_prompt_regeneration_flow.py::test_the_scope_gate_wins_over_every_carrier` drove every carrier over
  the same case table.
- **Why it existed.** Before this iteration FL2VA enhancement was unconditionally refused; the case table was the
  zero-call proof of that refusal.
- **What survives / successor.** `SCOPE_CASES` is scoped **per consumer** instead of dropping FL2VA: the FL2VA
  refusal row is gone (FL2VA is admitted now) and the motion row pins `generation_mode: "ref2va"`, while
  `test_scope_error_is_none_for_off` and `test_scope_error_supported_combination_is_none` keep their motion,
  `clip_by_clip`, prompt-pack, carrier-precedence and zero-work assertions. The positive and negative halves of
  the FL2VA scope are delivered as new oracles:
  `tests/test_prompt_enhancement_flow.py::test_scope_gate_admits_the_supported_fl2va_combination` (a dormant
  Motion flag is inert and may never be refused),
  `tests/test_prompt_enhancement_flow.py::test_scope_error_is_none_for_off_with_fl2va` (the explicit Off+FL2VA
  case — including Motion/`clip_by_clip`/pack/`first_source`/`continue_existing_video`/`latent_refine` set — that
  the retained `test_scope_error_is_none_for_off` asserts `None` for), and
  `tests/test_prompt_enhancement_flow.py::test_unsupported_fl2va_inputs_spend_nothing` (:2583, A7.c).
  `test_the_scope_gate_wins_over_every_carrier` is **unchanged** (its body still drives every carrier and asserts
  the bounded refusal, zero transport and zero renderer) — it now sees the per-consumer table, which is why an
  item-level diff does not flag it. Nothing that protects Off, the other unsupported rows, carrier precedence or
  zero-work safety was removed.

### R2 — prose extraction and first-balanced-object scanning

- **Retired items.** `tests/test_prompt_enhancement.py::test_parse_response_accepts_the_envelope_fences_and_text_blocks`
  and `::test_parse_response_extracts_the_first_balanced_object_with_nested_text` (base `:2403–2420`).
- **Why they existed.** The parser tolerated prose before/after the answer object and scanned for the first
  balanced object; the tests certified that tolerance.
- **What survives / successor.** Exact-one-object parsing:
  `tests/test_prompt_enhancement.py::test_parse_keeps_envelope_one_fence_and_text_blocks` (:2426) keeps the
  envelope, one-fence and text-block positives (plus quoted-brace nesting and the never-echo rule), and
  `::test_strict_parse_rejects_prose_wrapped_and_two_objects` (:2459) asserts the prose-wrapped and two-object
  negatives. The `ANSWER_MARKER` never-echo assertion replaces the old "first object wins" behaviour with a
  strictly stronger rejection.

### R3 — Copy wrote the clip prompt and staled the approval

- **Retired item.** `tests/prompt-enhancement.test.mjs` "Proposed, Applied and Out of date land on exactly the
  clips they describe" (base `:1119–1167`, the copy block at `:1138–1147`), plus the shared `clipCopyToSource`
  selector at `:26` and its four call sites.
- **Why it existed.** Copy was copy-to-source: it wrote the review text into the clip's editable prompt and
  staled the proposal, and the test certified that mutation.
- **What survives / successor.** Clipboard-only Copy with no authored-text, cache, approval or head mutation:
  the delivered item asserts `f.clipboardWrites == [ENTRIES[0].prompt]`, the clip prompt and prompt field
  unchanged, `enhancement().status` still `ready`, the card still `proposed`, Approve still enabled,
  `enhancement_approval` unchanged, and the "Text copied to the clipboard" notice; the Proposed/Applied/
  uncovered labels and the never-Applied-on-failure assertion survive in the same item. The clipboard-failure
  half is the **renamed** oracle `copy text reports a clipboard failure without mutating or disabling Approve`
  (`tests/prompt-enhancement.test.mjs:1830`, see §5).

### R4 — the PE panel was an absolute overlay

- **Retired item.** `tests/prompt-enhancement.test.mjs` "the panel stays an overlay, the cards keep their scroll
  region and prompt state survives" (base `:1617–1651`, including the card/prompt `scrollTop`/`scrollLeft`
  checks at `:1622–1646`).
- **Why it existed.** The panel body was `position: absolute` with `zIndex 40` and the test pinned that layout.
- **What survives / successor.** In-flow layout plus the A6 hit tests:
  `tests/prompt-enhancement.test.mjs:1781` "the PE region is in flow, the cards keep their scroll region and
  prompt state survives" asserts the body is `position: static`, has no `top`/`left`/`right` offset, is not
  `zIndex 40`, scrolls internally, and that the card row stays the scroll region; the carried-over scroll and
  selection assertions are delivered stronger as section 3 of the same file ("focus, scroll and the review-text
  selection survive every repaint") and the browser half is
  `tests/browser-lane/fl2va-browser-lane.test.mjs::test_panel_is_in_flow_and_controls_are_hit_testable` (:57).

### R5 — the closed carrier shape

- **Retired items.** The closed-shape / unexpected-member carrier assertions in `tests/test_prompt_enhancement.py`.
- **Why they existed.** The carrier envelope was closed with no FL2VA members; the assertions pinned the exact
  accepted shape and refused every unknown member.
- **What survives / successor.** The bounded FL2VA pair and the `resume` kind are added **additively**
  (`FL2VA_CARRIER_KINDS = CARRIER_KINDS + (RESUME_CARRIER_KIND,)`, `prompt_enhancement.py:234`), so the original
  closed set is untouched, and the successors are the **renamed** pair
  `tests/test_prompt_enhancement.py::test_parse_carrier_accepts_exactly_the_closed_envelope_set` (:1274) and
  `::test_parse_carrier_refuses_every_other_non_empty_value_without_side_effects` (:1358), plus
  `tests/test_fl2va_record_head.py::test_carrier_accepts_the_bounded_typed_pair_on_manual_and_automatic` and
  `::test_carrier_refuses_partial_unknown_and_wrong_typed_members` (parametrized) and
  `tests/test_fl2va_approval_admission.py::test_the_resume_carrier_shape_is_bounded` (:593). A Ref2VA request
  still refuses the new members with the unchanged message.

### R6 — A5(ii)'s composed-flow assertion was scoped to the wrong step

- **Retired scope.** The plan originally scoped the composed template → approval → computed miss → conditioner
  assertion to step 07, where no approval exists yet.
- **Why it moved.** The assertion needs approval admission, which step 09 delivers.
- **What survives / successor.** `tests/test_prompt_enhancement_render.py::Fl2vaComposedFixedIndexTests::test_reuse_digest_composed_fixed_index_change_misses`
  (:4585) — unchanged provider bytes, one guide's authored index 131 → 132, Prepare composes the new text,
  approval admits it, the computed decision misses, and the conditioner spy sees the emitted timestamp change
  (5.46 s → 5.50 s) **and** the new index while the peer reuses. This is the only `replace-semantic` row whose
  "retirement" is a relocation of ownership rather than a changed expectation, and it is stated as such.

## 3. `amend-mechanical` — the two declared amends

Both are in `tests/test_prompt_enhancement.py`, both were declared in the spec's ledger (sha256
`09654CE3685A033F289F04EABADEE736F3CDF34902F4A31D0159FC8381A3A6CF`) and both are amendment, never relaxation.

**M1 — `test_data_model_is_frozen_with_the_contract_fields` (:229).**

| before | after |
|---|---|
| `pe.RequestClip: ("clip_id", "label", "duration_seconds", "picture_slots", "video_slots", "audio_slots", "picture_assets")` | same, then `"frame_count"`, `"guides"` |
| `pe.SceneRequest: ("system_prompt", "brief", "model", "clips", "images")` | `("system_prompt", "brief", "model", "clips", "images", "schema_id", "request_id")` |

The assertion is still exact-tuple equality over `dataclasses.fields`, and the frozen-dataclass and
`FrozenInstanceError` semantics are untouched. Detection power is unchanged and extended independently by the
successor `test_fl2va_contract_fields_are_frozen_and_complete` (`tests/test_prompt_enhancement.py:3284`), which
pins the same sets and order again and covers the new `GuideRow`/`FL2VAEntry` value types that are not in this
dict.

**M2 — `test_published_constants_match_the_contract` (:176).**

| before | after |
|---|---|
| `assert pe.CARRIER_KINDS == ("prepare", "regenerate", "auto")` | **unchanged**, and a new assertion `assert pe.FL2VA_CARRIER_KINDS == ("prepare", "regenerate", "auto", "resume")` with the D-11a comment |

This is the **amended shape** of the declared amend: the spec's M2 text said "`CARRIER_KINDS` gains `"resume"`",
and the delivered decision kept the original tuple frozen and published the accepted FL2VA set as an additive
successor constant (see `plan-adjustments.md` P-1). Every other pinned constant keeps its exact value; the
assertion count grows, none shrinks.

## 4. `preserve` — byte-unchanged evidence

`git diff --stat 91f1415 HEAD -- <path>` is **empty** for every preserved test module:

`tests/prompt-scroll-preservation.test.mjs`, `tests/prompt-regeneration-lifecycle.test.mjs`,
`tests/batch-seeds.test.mjs`, `tests/global-ref-remove-refresh.test.mjs`, `tests/linked-resolution-cache.test.mjs`,
`tests/local-ref-future-clip.test.mjs`, `tests/new-project.test.mjs`, `tests/test_cross_volume_preview_restore.py`,
`tests/test_project_autosave.py`, `tests/test_project_seeds.py`, `tests/test_h3_prompt_composition.py`,
and for `pytest.ini` and `pyproject.toml`.

`git diff --name-status 91f1415 HEAD` lists **exactly six** modified test modules —
`tests/prompt-enhancement.test.mjs`, `tests/test_h3_test_workflows.py`, `tests/test_prompt_enhancement.py`,
`tests/test_prompt_enhancement_flow.py`, `tests/test_prompt_enhancement_render.py`,
`tests/test_prompt_regeneration_flow.py` — plus new modules under `tests/` and `tests/browser-lane/`. Every other
tracked test file is byte-unchanged by construction. `README.md` and `CHANGES.md` changed as the declared
documentation surface of step 14, which is `add`, not `preserve`.

## 5. Named successors — 37 rows, with the observed pass line

The spec fixes eighteen successor names; the plan's `named_successors` adds nineteen more. All 37 are delivered.
"File:line delivered" is the repaired tree `5f8842e`; "PASSED line" is the closure readback at `5f8842e`
(`798 passed, 79 subtests`); "lane" states the brokered membership — the pre-repair wave membership where that is
what exists, and the round-2 repair-wave receipts (`acb246d1…`, `ace3d8cc…`, `f2bab876…`) for the delivered tree.

| # | Successor | File:line delivered | Covers | PASSED line (closure readback) | Lane |
|---|---|---|---|---|---|
| 1 | `test_parse_keeps_envelope_one_fence_and_text_blocks` | `tests/test_prompt_enhancement.py:2426` | A4 wrappers | `PASSED tests/test_prompt_enhancement.py::test_parse_keeps_envelope_one_fence_and_text_blocks` | fast-default `a689d112` |
| 2 | `test_strict_parse_rejects_prose_wrapped_and_two_objects` | `tests/test_prompt_enhancement.py:2459` | A4 rejection | `PASSED …::test_strict_parse_rejects_prose_wrapped_and_two_objects` | fast-default `a689d112` |
| 3 | `test_fl2va_dispatch_uses_fl2va_renderer_with_dormant_motion` | `tests/test_prompt_enhancement_render.py:3218` | A7.a | `PASSED …::Fl2vaDispatchTests::test_fl2va_dispatch_uses_fl2va_renderer_with_dormant_motion` | fast-default `a689d112` |
| 4 | `test_cross_mode_approval_replay_is_refused` | `tests/test_prompt_enhancement_render.py:3443` | A7.b | `PASSED …::Fl2vaDispatchTests::test_cross_mode_approval_replay_is_refused` | fast-default `a689d112` |
| 5 | `test_fl2va_renderer_adapter_signature_matches_call_site_and_target` | `tests/test_prompt_enhancement_render.py:3083` | R2-B2 handoff vocabulary | `PASSED …::Fl2vaHandoffStaticTests::test_fl2va_renderer_adapter_signature_matches_call_site_and_target` | fast-default `a689d112` |
| 6 | `test_unsupported_fl2va_inputs_spend_nothing` | `tests/test_prompt_enhancement_flow.py:2583` | A7.c | `PASSED …::test_unsupported_fl2va_inputs_spend_nothing[previous_clip_first_source-kwargs0-None]` (+6 parametrizations) | fast-default `a689d112` |
| 7 | `test_copy_text_does_not_mutate_source_or_approval` → **renamed** | `tests/prompt-enhancement.test.mjs:1830` | A3/A6 copy | `✔ copy text reports a clipboard failure without mutating or disabling Approve` | JS suite `0fdca883` |
| 8 | `test_panel_is_in_flow_and_controls_are_hit_testable` | `tests/browser-lane/fl2va-browser-lane.test.mjs:57` | A6 | lane run `pass 14 / fail 0`; its own 7-test module is green in `0fdca883` | browser lane `1eb7ab9b` |
| 9 | `test_action_plan_counters` | `tests/test_prompt_enhancement_flow.py:2978` | A3 | `PASSED …::test_action_plan_counters` | fast-default `a689d112` |
| 10 | `test_legacy_modern_guide_discriminator` | `tests/test_fl2va_guide_rows.py:461` | A2 | `PASSED …::test_legacy_modern_guide_discriminator` | fast-default `a689d112` |
| 11 | `test_pin_uses_applied_frame_only` | `tests/test_fl2va_guide_rows.py:748` | A2 | `PASSED …::test_pin_uses_applied_frame_only` | fast-default `a689d112` |
| 12 | `test_provenance_classes_at_computed_decision` | `tests/test_prompt_enhancement_render.py:4705` | A5 provenance | `PASSED …::Fl2vaProvenanceClassTests::test_provenance_classes_at_computed_decision` | fast-default `a689d112` |
| 13 | `test_resume_snapshot_binding_and_revocation` → **re-pointed** | `tests/test_fl2va_approval_admission.py:775` | A5 resume | `PASSED …::test_a_resume_is_admitted_once_and_a_revoked_snapshot_is_stale` | fast-default `a689d112` |
| 14 | `test_status_precedence_refusal_vs_truncation` | `tests/test_prompt_enhancement.py:3716` | A4 precedence | `PASSED …::test_status_precedence_refusal_vs_truncation` | fast-default `a689d112` |
| 15 | `test_anchored_refusal_in_plain_reply_is_refused_and_mid_sentence_is_invalid` | `tests/test_prompt_enhancement.py:3792` | A4 row 3 | `PASSED …::test_anchored_refusal_in_plain_reply_is_refused_and_mid_sentence_is_invalid` | fast-default `a689d112` |
| 16 | `test_head_declaration_advances_revision_and_edit_then_prepare_is_admitted` | `tests/test_fl2va_record_head.py:1224` | A3 arrival | `PASSED …::test_head_declaration_advances_revision_and_edit_then_prepare_is_admitted` | fast-default `a689d112` |
| 17 | `test_unlock_keeps_covered_approval_admittable` | `tests/test_prompt_enhancement_flow.py:3163` | A3 lock/unlock | `PASSED …::test_unlock_keeps_covered_approval_admittable` | fast-default `a689d112` |
| 18 | `test_reuse_digest_covers_non_text_inputs` | `tests/test_prompt_enhancement_render.py:3960` | A5(i) | `SUBPASSED(variant='guide image') …::Fl2vaReuseDigestTests::test_reuse_digest_covers_non_text_inputs` (three variants) | fast-default `a689d112` |
| 19 | `test_reuse_digest_covers_index_with_prompt_only_stored_digest` | `tests/test_prompt_enhancement_render.py:4017` | A5(i.b) | `SUBPASSED(term='final text') …` (control terms) | fast-default `a689d112` |
| 20 | `test_fl2va_contract_fields_are_frozen_and_complete` | `tests/test_prompt_enhancement.py:3284` | M1 successor | `PASSED …::test_fl2va_contract_fields_are_frozen_and_complete` | fast-default `a689d112` |
| 21 | `test_status_precedence_collision_rows` | `tests/test_prompt_enhancement.py:3765` | A4 collision rows | `PASSED …::test_status_precedence_collision_rows` | fast-default `a689d112` |
| 22 | `test_fl2va_request_proposal_uses_the_fl2va_decoder_after_one_post` | `tests/test_prompt_enhancement.py:3952` | A1/A2/A4 consumer edge | `PASSED …::test_fl2va_request_proposal_uses_the_fl2va_decoder_after_one_post` | fast-default `a689d112` |
| 23 | `test_fl2va_scene_carries_frame_count_and_guide_rows` | `tests/test_prompt_enhancement_flow.py:2405` | A1 producer edge | `PASSED …::test_fl2va_scene_carries_frame_count_and_guide_rows` | fast-default `a689d112` |
| 24 | `test_fl2va_scene_ref2va_is_byte_identical` | `tests/test_prompt_enhancement_flow.py:2497` | D-2 preserve | `PASSED …::test_fl2va_scene_ref2va_is_byte_identical` | fast-default `a689d112` |
| 25 | `test_fl2va_preflight_rejects_before_any_request` | `tests/test_prompt_enhancement_flow.py:2656` | A2 zero-call preflight | `PASSED …::test_fl2va_preflight_rejects_before_any_request` | fast-default `a689d112` |
| 26 | `test_fl2va_accepted_entries_persist_resolved_indices` | `tests/test_prompt_enhancement_flow.py:2688` | A1/A5 publication edge | `PASSED …::test_fl2va_accepted_entries_persist_resolved_indices` | fast-default `a689d112` |
| 27 | `test_carrier_accepts_only_the_bounded_fl2va_members` → **renamed** | `tests/test_prompt_enhancement.py:1274` | D-11a successor | `PASSED …::test_parse_carrier_accepts_exactly_the_closed_envelope_set` | fast-default `a689d112` |
| 28 | `test_carrier_refuses_partial_unknown_and_schema_foreign_members` → **renamed** | `tests/test_prompt_enhancement.py:1358` | D-11a successor | `PASSED …::test_parse_carrier_refuses_every_other_non_empty_value_without_side_effects` | fast-default `a689d112` |
| 29 | `test_declaration_refuses_foreign_project_and_unknown_owner` | `tests/test_fl2va_record_head.py:1279` | A3 arrival binding | `PASSED …::test_declaration_refuses_foreign_project_and_unknown_owner` | fast-default `a689d112` |
| 30 | `test_declaration_replay_is_idempotent_and_stale_seq_refused` | `tests/test_fl2va_record_head.py:1331` | A3 arrival fence | `PASSED …::test_declaration_replay_is_idempotent_and_stale_seq_refused` | fast-default `a689d112` |
| 31 | `test_simultaneous_declaration_and_terminal_serialize_on_one_transaction` | `tests/test_fl2va_record_head.py:1100` | A3 ordering | `PASSED …::test_simultaneous_declaration_and_terminal_serialize_on_one_transaction` | fast-default `a689d112` |
| 32 | `test_reuse_digest_composed_fixed_index_change_misses` | `tests/test_prompt_enhancement_render.py:4585` | A5(ii) | `PASSED …::Fl2vaComposedFixedIndexTests::test_reuse_digest_composed_fixed_index_change_misses` | fast-default `a689d112` |
| 33 | `test_issued_approval_replay_across_modes_is_refused` → **renamed + re-pointed** | `tests/test_fl2va_approval_admission.py:866` | A7.b issued tokens | `PASSED …::test_a_same_mode_issued_token_is_refused_across_modes` | fast-default `a689d112` |
| 34 | `test_review_first_prepare_review_expand_copy_approve` | `tests/browser-lane/fl2va-a3-lane.test.mjs:78` | A3 whole sequence | ✔ test_review_first_prepare_review_expand_copy_approve — A3 module `9 pass / 0 fail` locally at `5f8842e`; receipt `ok: true`, `browser_ok: true`, `unavailable: null` | lanes `0ae9a9aa`, `1eb7ab9b`; round-2 lane `f2bab876` |
| 35 | `test_prepare_has_no_render_only_dependency` | `tests/browser-lane/fl2va-a3-lane.test.mjs:267` | A3 no-load promise | ✔ test_prepare_has_no_render_only_dependency — A3 module `9 pass / 0 fail`; ledger: Prepare resolved `names: []` | lanes `0ae9a9aa`, `1eb7ab9b`; round-2 lane `f2bab876` |
| 36 | `test_resume_control_is_exercised` | `tests/browser-lane/fl2va-a3-lane.test.mjs:314` | A3/A5 resume | ✔ in the A3 module `9 pass / 0 fail` at `5f8842e` | lanes `0ae9a9aa`, `1eb7ab9b`; round-2 lane `f2bab876` |
| 37 | `test_lane_is_fail_closed` | `tests/browser-lane/fl2va-a3-lane.test.mjs:337` | R1-B12 evidence validity | ✔ in the A3 module `9 pass / 0 fail` at `5f8842e` | lanes `0ae9a9aa`, `1eb7ab9b`; round-2 lane `f2bab876` |

## 5.1 Oracles added or re-pointed by the Round-1 repair wave (`a2f5f08`, `fb5b912`)

Round 1 (`453dcb9`, review `NEEDS-REVISION`) found five blocking gaps. The repair adds the oracles below; each
drives the production path (a real Prepare, a real toggle, the admission branch, a restart simulation) and asserts
an outcome — an index, a wire part, a refusal class, a record byte string — not that a name exists. Pass lines are
the `5f8842e` closure readback (§Method): every Python oracle listed below appears as a `PASSED` (or `SUBPASSED`)
line in it, and the lane oracles appear in the local A3-module run (`9 pass / 0 fail`). The fixture-only change and
the re-pointed pin assertion are stated as such at the bottom.

| R1 finding | Delivered oracle(s) | What it observes |
|---|---|---|
| **R1-B1** — the FL2VA card imagery never reached the provider request | `tests/test_prompt_enhancement_render.py::Fl2vaDispatchTests::test_a_prepared_fl2va_scene_attaches_first_last_and_three_guides` (:3303) and `::test_the_a1_roster_keeps_its_ordinals_through_the_fl2va_dispatch` (:3274) | real Prepare: five role images attached once each in role order, `guide_images=[Gn]=<label>` beside the unchanged `guides=`, no picture ordinal for a guide |
| | `tests/test_fl2va_fixtures.py::test_the_request_union_is_bounded_before_a_single_byte_is_read` (:615), `::test_an_image_with_no_identity_is_refused_instead_of_silently_dropped` (:661) | the First/Last/guides/picture-slot union is bounded **before a single byte is read** (over-bound refused with zero loader calls, at-bound accepted in scene order); an identity-less declared image is refused, never dropped |
| | `::test_the_a3_host_prepare_sends_the_clip_card_attachments` (:691), `::test_a_shared_identity_across_roles_and_clips_attaches_exactly_once` (:527), `::test_fl2va_facts_carry_the_card_roles_at_native_picture_ordinals` (:447), `::test_the_composed_prompt_tags_name_only_attached_reference_pictures` (:565) | the real A3 host Prepare attaches A as First/Last/g1/clip-2 Last → three attachments with `Picture 1 = first_1, Picture 2 = first_1`; identity dedupe; prompt tags name only attached pictures |
| | `::test_at_limit_fixture_is_exactly_at_both_bounds` (:868), `::test_over_image_count_fixture_is_refused_before_any_read` (:881), `::test_over_byte_fixture_exceeds_by_exactly_one` (:896) | both HTTP limits: at the bound accepted, one over refused before any read |
| | `tests/browser-lane/fl2va_a3_lane.mjs:710–746` via `tests/browser-lane/fl2va-a3-lane.test.mjs:102–140` | the lane's own request body carries the role attachments |
| **R1-B2** — no working-state declaration sender, no load/reload readback | `tests/prompt-enhancement.test.mjs` "arrival re-reads the head with the held token and a moved head is shown out of date" (:3561), "a reload that cannot present a token names the unverified head instead of showing it ready" (:3596), "an unbound readback adopts revision 0 and never promotes the held proposal to current" (:3639), "a workflow load re-reads the head through the production load hook" (:3657) | one GET on arrival; a refusal becomes `foreign`/`unavailable` with Approve disabled and zero POSTs; a held proposal is never promoted on a failed read |
| | "an authored edit declares exactly one working state with the carrier" (:3681), "a burst of edits collapses into one declaration and a repaint is a no-op" (:3738), "a declaration never fires while a prompt-only pass is in flight" (:3773), "edits during one in-flight declaration collapse into one follow-up" (:3811), "a rejected declaration is its own bounded state and is never retried" (:3867), "each structural authored edit declares one working state" (:3905), "an Off region and a non-FL2VA region declare nothing" (:3964) | exactly the seven members; coalescing (200 ms settle, one follow-up max, none after a rejection); suppressed while a prompt-only pass is in flight; the queue carrier untouched |
| | browser lane `head-readback-on-arrival` (`tests/browser-lane/fl2va_browser_lane.mjs:1742`), `authored-edit-declares-once` (:1832), `repaint-declares-nothing` (:1884), driven by `tests/browser-lane/fl2va-browser-lane.test.mjs::test_the_head_arrival_channel_reads_on_arrival_and_declares_one_edit` (:253) | the real module in a real browser: readback on arrival, one declaration per authored edit, a repaint declares nothing |
| **R1-B3** — a toggle left the pre-toggle proposal `ready` and its rows authoritative | `tests/test_fl2va_guide_rows.py::test_a_guide_toggle_invalidates_the_review_it_changes` (:879), `::test_a_toggle_away_from_fixed_invalidates_instead_of_a_configuration_refusal` (:910), `::test_the_approved_bundle_keys_an_index_to_the_rows_ownership_and_image` (:944), `::test_a_fixed_row_conditions_at_its_authored_index` (:994) | the toggled clip's entry and coverage drop in the same atomic advance and the state is `stale`; a Fixed row resolves to its authored index unconditionally; a movable row's approved index is refused when its guide image changed; the conditioner sees exactly the delivered indices |
| | `tests/test_fl2va_approval_admission.py::test_a_post_toggle_prepare_reresolves_and_never_renders_the_applied_index` (:1310) | end-to-end: the pre-toggle approval is stale with zero provider calls, zero renderer calls and no write; one-call Prepare republishes `{"g1":114,"g2":131,"g3":264}`; the admitted handoff carries no 130 |
| **R1-B4** — admission never compared the recomputed fingerprint with the head's | `tests/test_fl2va_approval_admission.py::test_an_approval_over_changed_authored_inputs_is_stale_without_a_head_advance` (:378) | head not advanced (`head_revision` unchanged), the exact current token submitted, only one guide image replaced → `stale` with closed categories, zero renderer calls, one total transport call, byte-identical record |
| **R1-B5** — participating identities were recycled across restarts | `tests/test_prompt_enhancement_render.py::Fl2vaParticipantRestartTests::test_a_replaced_participant_misses_after_a_process_restart` (:4248), `::test_a_participant_with_a_content_identity_keeps_its_digest_across_a_restart` (:4277), `::test_different_knowable_participants_never_share_a_digest` (:4311), `::test_an_unknowable_identity_is_unknown_rather_than_a_process_token` (:4330), `::test_the_enhanced_render_digest_covers_the_three_participant_identities` (:4360) | two simulated lifetimes over the real helper and marker tuple: a replaced participant misses, equal markers keep their digest, different markers differ, and an unknown identity is `None` and never matches — across a restart and within one process |
| **The declaration route** (R1-B2/B3 consequence) | `tests/test_fl2va_approval_admission.py::test_a_declared_authored_edit_never_leaves_the_previous_review_current` (:1442) | both arriving states: an authored edit revokes the previous review wholesale; a spurious declaration costs one review and one Prepare, never a stale render |
| **A3 receipt staleness** | `tests/browser-lane/fl2va_a3_lane.mjs` `recordedReceiptCheck` (:550–604); `tests/browser-lane/fl2va-a3-lane.test.mjs::test_recorded_receipt_describes_the_current_request_body` (:211), `::test_a_stale_recorded_request_hash_is_detected` (:246) | a plain lane run re-hashes the current request body and compares it to the committed receipt per step, so a stale committed receipt **fails** instead of passing silently; a `--receipt` run names its own exemption; the drift detector is itself tested against a mutated copy |

**Authorised fixture-only change — `tests/test_prompt_enhancement_render.py::seed_fl2va_record` (:2965–3042).**
The only functional change is that the seeded head's fingerprint is now the production recipe over the host's own
authored inputs (`_enhancement_fl2va_authored_inputs` + `pe.fl2va_input_fingerprint`) instead of the literal
`sha256(b"ca03-step06-authoring")`; `coverage`, `entries`, `action_state` and every record member are unchanged.
It is a fixture helper, not an oracle: it contains **no assertion**, so no assertion was changed or weakened; it
reads the host's authored state (not the submitted carrier), so a broken carrier fingerprint still mismatches.
It exists exactly to make the R1-B4 oracle constructible without pre-advancing the head.

**Re-pointed assertion — `tests/test_fl2va_guide_rows.py::test_pin_uses_applied_frame_only` (:748).** The pin
capture is still asserted (`response["guide_updates"] == [{"guide_id": GUIDE_ID, "authored_frame": 130}]`, :815–817)
against a deliberately stale applied mirror (999) to prove it reads the committed descriptor. The old
`_authored_value == 130` assertion — that the toggle writes the pin back into the reviewed pre-toggle entry — is
replaced by `stored.entries == () and stored.action_state == "stale"` (:824), because the old assertion described
exactly the behaviour R1-B3 removed. The assertion set still forbids the failure the old one described: a toggle
that keeps the covered approval fails, and a toggle that stops capturing the pin fails.

## 6. Renamed and re-pointed oracles — stated as amendments, never relaxations

Five declared names do not appear verbatim in the delivered tree. Each is a mechanical rename or re-point with a
stated reason; in every case the delivered oracle asserts **more** than the name alone promised. The repair wave did
**not** restore the two spec-pinned names below (`test_copy_text_does_not_mutate_source_or_approval`,
`test_resume_snapshot_binding_and_revocation` — both still absent from `tests/` at `5f8842e`), so the rename record
stands; Round-2 finding R2-N5's concern that the copy oracle is recorded "only here" is answered by §5 row 7 and by
§7.1 D-7e, which now carry the disposition and its falsifiability.

| Declared name | Delivered oracle | Class | Reason |
|---|---|---|---|
| `test_copy_text_does_not_mutate_source_or_approval` (`tests/prompt-enhancement.test.mjs`) | `copy text reports a clipboard failure without mutating or disabling Approve` (:1830) | renamed | The item's subject is the clipboard-failure branch, which the delivered name states exactly; the no-mutation half is asserted in the same item (clip prompt, approval widget, Approve state, notice text). The plan's R3 successor text describes this behaviour, and the delivered name is the plain-language form the JS suite uses for its items. |
| `test_resume_snapshot_binding_and_revocation` (`tests/test_fl2va_resume_snapshot.py`, a file the plan expected to create) | `test_a_resume_is_admitted_once_and_a_revoked_snapshot_is_stale` (:775) plus `test_resolve_resume_refuses_every_binding_mismatch` (:670), `test_the_snapshot_block_and_its_resume_id_are_derived_from_the_record` (:632), `test_the_resume_carrier_shape_is_bounded` (:593) — all in `tests/test_fl2va_approval_admission.py` | renamed + re-pointed (owning module) | The plan's step 09 touched `tests/test_prompt_enhancement_render.py`, which step 07 owns and froze in the same wave, and declared a new `tests/test_fl2va_resume_snapshot.py`; step 09's worker delivered the resume oracle set in the module it already owned instead of creating an unowned file. Coverage is a strict superset of the declared name: binding-mismatch matrix, one-shot admission, revocation, snapshot/id derivation, and the bounded carrier shape. Recorded as `plan-adjustments.md` P-2. |
| `test_carrier_accepts_only_the_bounded_fl2va_members` (`tests/test_prompt_enhancement.py`) | `test_parse_carrier_accepts_exactly_the_closed_envelope_set` (:1274) | renamed | The delivered name says what the oracle does: it pins the exact accepted members of the closed envelope (the pre-existing set), while the additive `FL2VA_CARRIER_KINDS` acceptances are pinned by `test_carrier_accepts_the_bounded_typed_pair_on_manual_and_automatic` (`tests/test_fl2va_record_head.py`) and `test_the_resume_carrier_shape_is_bounded` (`tests/test_fl2va_approval_admission.py:593`). |
| `test_carrier_refuses_partial_unknown_and_schema_foreign_members` | `test_parse_carrier_refuses_every_other_non_empty_value_without_side_effects` (:1358) | renamed | The delivered oracle refuses **every** other non-empty value with no side effect — strictly wider than "partial/unknown/foreign members" — and the typed, member-level refusals are the parametrized `test_carrier_refuses_partial_unknown_and_wrong_typed_members` (`tests/test_fl2va_record_head.py`). |
| `test_issued_approval_replay_across_modes_is_refused` (`tests/test_prompt_enhancement_render.py`) | `test_a_same_mode_issued_token_is_refused_across_modes` (:866) | renamed + re-pointed | Same owning-module move as row 2: the oracle lives with the approval-admission suite it exercises. It asserts the issued-token replay refusal across modes with the same zero-call/zero-sample/no-write outcome. |

## 7. Item-level reconciliation inside each modified module (review finding R1-B1)

Counts are items (functions/harness helpers for Python; top-level `test(` items for JavaScript). "Amended" means
the item text changed.

| Module | Base items | Delivered items | Unchanged | Amended | Added | Removed |
|---|---|---|---|---|---|---|
| `tests/test_prompt_enhancement.py` | 176 | 216 | 172 | **2** | 42 | **2** |
| `tests/test_prompt_enhancement_flow.py` | 86 | 118 | 84 | **2** | 32 | 0 |
| `tests/test_prompt_enhancement_render.py` | 117 | 228 | 117 | 0 | 111 | 0 |
| `tests/test_prompt_regeneration_flow.py` | 98 | 99 | 98 | 0 | 1 | 0 |
| `tests/test_h3_test_workflows.py` | 39 | 52 | 39 | 0 | 13 | 0 |
| `tests/prompt-enhancement.test.mjs` | 37 | 68 | 32 | **3** (4 segments) | 32 | **1** |
| `tests/test_fl2va_record_head.py` | — (new) | 56 | — | — | 56 | — |
| `tests/test_fl2va_guide_rows.py` | — (new) | 44 | — | — | 44 | — |
| `tests/test_fl2va_approval_admission.py` | — (new) | 58 | — | — | 58 | — |
| `tests/test_fl2va_fixtures.py` | — (new) | 66 | — | — | 66 | — |

The five new-module rows are included so the delivered item count is complete; the repair wave added items to four
of them (guide rows +4, admission +5, fixtures +19) and to the render module (+11).

- **Removed (3, all declared).** `tests/test_prompt_enhancement.py::test_parse_response_accepts_the_envelope_fences_and_text_blocks`,
  `::test_parse_response_extracts_the_first_balanced_object_with_nested_text` (R2);
  `tests/prompt-enhancement.test.mjs` "the panel stays an overlay …" (R4). No other item disappeared, and no
  removed item lacks a successor.
- **Amended `tests/test_prompt_enhancement.py` (2, both declared).** M1 and M2 exactly (§3). No other item text
  changed — in particular the 172 surviving items are byte-identical to the base, and the only other changes in
  that module are module-level constants/helpers (e.g. `ANSWER_MARKER`) and the new items.
- **Amended `tests/test_prompt_enhancement_flow.py` (2, harness helpers).** `build_namespace` gains `hmac` and
  the new module constants; `Scene::call` gains `prompt`, `refine_enabled` and `continue_existing_video` keyword
  arguments so the FL2VA cases can be driven through the real call path. Both are the declared `harness-change`
  collateral (the extracted-function fixture); neither is an oracle assertion, and no expectation was loosened.
- **Amended `tests/prompt-enhancement.test.mjs` (3 real + 1 segmentation artifact).**
  (a) "Proposed, Applied and Out of date land on exactly the clips they describe" — R3's declared body change;
  (b) "the action family is enable-gated by proposal completeness, mode and in-flight state" — one selector
  re-point `clipCopyToSource` → `clipCopyText`, the R3-authorized shared-selector update, assertion otherwise
  identical; (c) "the region follows the manifest hierarchy and exposes no refresh counter" — **two additive
  assertions** (`clipExpandPrompt(clipId)` is a `BUTTON`, `clipReviewState(clipId)` has `role="status"`) with no
  removed assertion; the fourth segment difference ("the model indicator follows the real link …") is a
  **segmentation artifact**: the item body is unchanged and the new FL2VA material was inserted after it, which
  the segment method reports as a change.
- **Added (Python: 42 + 32 + 111 + 1 + 13 in the five modified modules, plus 224 in the four new modules;
  JavaScript: 32).** New FL2VA oracles in the five new modules
  (`tests/test_fl2va_schedule_validation.py`, `tests/test_fl2va_guide_rows.py`, `tests/test_fl2va_record_head.py`,
  `tests/test_fl2va_approval_admission.py`, `tests/test_fl2va_fixtures.py`), the new harness modules
  (`tests/fl2va_fixtures.py`, `tests/fl2va_host_standin.py`, `tests/fl2va_a3_host.py`,
  `tests/browser-lane/*`), and the added items inside the six modified modules.
- **Added by the Round-1 repair wave (39 delivered items).** `tests/test_fl2va_fixtures.py` +19 (the A1 roster,
  union-preflight and identityless-image oracles), `tests/test_prompt_enhancement_render.py` +11 (the
  `Fl2vaParticipantRestartTests` class and the A1 roster dispatch oracle), `tests/test_fl2va_approval_admission.py`
  +5 (the B3 post-toggle and declaration oracles, and the B4 fingerprint-gate oracle), `tests/test_fl2va_guide_rows.py`
  +4 (toggle invalidation, the ownership/ image bundle and the authored-index conditioner oracles), and
  `tests/prompt-enhancement.test.mjs` +11 (arrival readback and working-state declaration). Each is dispositioned in
  §5.1; none replaces or weakens an existing item, and the four unchanged/amended counts above did not move.

**Findings — item changes that had no disposition row of their own.** Reported, not repaired (this step owns no
test file); F-1–F-4 now carry appended disposition rows in §7.1, and F-5 is closed in the deferred register.

1. **F-1 (undeclared, additive).** `tests/prompt-enhancement.test.mjs` "the region follows the manifest hierarchy
   and exposes no refresh counter" gained two assertions for the delivered `Expand` and review-state controls.
   Not a relaxation (nothing removed, nothing weakened) and consistent with A3/A6, but the plan's ledger has no
   row for it. Class: `add` collateral inside a preserved item; should be recorded as a Class P note or folded
   into step 11's `Adds` field.
2. **F-2 (declared at step level only).** The two `tests/test_prompt_enhancement_flow.py` helper amends
   (`build_namespace`, `Scene::call`). Consistent with the declared `harness-change`, but the item-level amend is
   not itemized in the plan's `Amends` field (which is spec-bound to two rows).
3. **F-3 (declared, not itemized).** The `clipCopyToSource` → `clipCopyText` re-point in the action-family item
   is covered by R3's "shared selector is updated inside this authorised replacement" wording but is not listed
   as a separate amended item.
4. **F-4 (declared, shape differs).** `test_published_constants_match_the_contract` was amended by **adding** an
   assertion for the new constant while retaining the old `CARRIER_KINDS` assertion — the declared M2 said the
   tuple itself would gain the member. See `plan-adjustments.md` P-1.
5. **F-5 (unrecorded, product-side documentation) — CLOSED.** `web/extender.js` carried the stale comment
   "the body is an overlay" at `:11261–11264` (corrected block; the old text sat at `:10729–10731` before the
   repair), contradicted by the delivered in-flow body (`position: static`, `zIndex: auto` at `:11306–11308`). The
   frontend owner corrected it and the correction is **committed** in `0bd3317` (comment-only, 4 insertions /
   3 deletions, `:11261–11264`); see `deferred-register.md` D-4, closed.

**Dispositions.** F-1–F-4 are dispositioned row by row in §7.1 — each with what changed, why, the oracle that now
proves the behaviour, and the falsifiability argument that keeps it from being a relaxation. F-5 is closed in
`deferred-register.md` D-4.

### 7.1 Disposition rows for the item changes that previously had no row

Appended after the closure was accepted. Each row states what changed, why, which oracle now proves the behaviour,
and — because none of these is a relaxation — **how the resulting assertion can fail**. None was edited to make a
red assertion pass; in every case the assertion set grew or moved to the delivered surface.

| id | item | What changed | Why | Oracle that now proves the behaviour | Falsifiability (why this is not a relaxation) |
|---|---|---|---|---|---|
| **D-7a** | `tests/prompt-enhancement.test.mjs:776` "the region follows the manifest hierarchy and exposes no refresh counter" — `add` | Two assertions added inside the existing per-card inventory loop: `assert.equal(f.byNav(clipExpandPrompt(clipId)).tagName, "BUTTON")` (:830) and `assert.equal(f.byNav(clipReviewState(clipId)).getAttribute("role"), "status")` (:831). No assertion removed or weakened. | The delivered region exposes two controls the item's inventory did not know about (the per-card Expand control and the per-card review-state status element). Once they exist, the item that enumerates every control's tag and role must register them, or its "exposes no refresh counter"/inventory claim would silently skip two real controls. | The same item (both new assertions); the browser lane proves the same two controls independently by role/name and hit test — `tests/browser-lane/fl2va-browser-lane.test.mjs::test_panel_is_in_flow_and_controls_are_hit_testable` (:57) — and the Copy half by `tests/prompt-enhancement.test.mjs:1830`. | Both are exact equality assertions on real nodes. `byNav()` returns `null` for an absent or misnamed ai-nav id, so a removed, renamed or untagged Expand/review-state control makes the assertion **throw** (`null.tagName` / `null.getAttribute`), not pass. A wrong tag or a missing `role="status"` fails the equality. They can only pass while both controls exist with exactly those semantics. |
| **D-7b** | `tests/test_prompt_enhancement_flow.py` harness helpers `build_namespace` and `Scene::call` — `harness-change` collateral | `build_namespace()` adds `"hmac": hmac` to the extracted-function namespace; `Scene::call(...)` gains `prompt=None`, `refine_enabled=False`, `continue_existing_video=None`, forwarded into `pe.request_proposal(...)`. No assertion changed. | Two functions in the flow module's extracted set use `hmac.compare_digest`: `_digest_matches` (`extender.py:7037`, call at `:7043`) and `_cross_store_match` (`:7048`, call at `:7071`). The FL2VA admission calls them to compare the carried fingerprint against the recomputed one, so the extracted namespace must expose `hmac` or those functions raise `NameError` instead of returning a verdict. The FL2VA admission also takes the prompt / latent-refine / continue-existing-video facts as call inputs, so the fixture must be able to pass them to reach the refusal branches at all. This is fixture plumbing that lets existing oracles execute, not a change to what any oracle expects. | `tests/test_prompt_enhancement_flow.py::test_action_plan_counters` (:2978), `::test_unlock_keeps_covered_approval_admittable` (:3163), `::test_fl2va_accepted_entries_persist_resolved_indices` (:2688) for the digest path, and `::test_unsupported_fl2va_inputs_spend_nothing` (:2583, the `continue_existing_video`, `continue_existing_video_loaded` and `latent_refine` parametrizations) for the kwargs; independently, `tests/test_fl2va_approval_admission.py::test_the_approval_token_is_the_canonical_triple_digest` (:249) pins the digest contract in its own module. | The helpers are exercised by tests that fail without them: without `hmac`, every flow-module FL2VA admission case that reaches the digest comparison raises `NameError` — a failure, not a pass; without the three kwargs the `continue_existing_video` (both flavours) and `latent_refine` scope-gate cases cannot be driven into their refusal branch and fail, and no prompt-carrying path can be exercised (`previous_clip_first_source` and `run_mode` reach the gate without them, which is why the row names only the four that need them). The `Scene::call` defaults keep every pre-existing caller identical — the 84 unchanged items in that module still pass byte-identically. |
| **D-7c** | `tests/prompt-enhancement.test.mjs` "the action family is enable-gated by proposal completeness, mode and in-flight state" — mechanical re-point, inside R3's authorized replacement | One selector: `f.byNav(clipCopyToSource("clip_1")).disabled` → `f.byNav(clipCopyText("clip_1")).disabled`. The assertion (`.disabled === true`) and its position are identical. | R3 replaced copy-to-source with clipboard-only Copy, so the control's ai-nav id changed to the delivered control. The replacement text already authorized "the shared selector is updated inside this authorised replacement"; this is that update in one consumer item. | The item itself proves the disable rule on the real control; `copy text reports a clipboard failure without mutating or disabling Approve` (`tests/prompt-enhancement.test.mjs:1830`) proves the new control's behaviour (clipboard write, no mutation, Approve stays enabled, the failure notice). | The old id no longer resolves, so keeping it would make `byNav(...)` return `null` and the assertion **throw** — the re-point is required, not cosmetic. The re-pointed assertion can still fail: a Copy control enabled while the proposal is incomplete/Off/in-flight yields `disabled === false` and fails it. Nothing about the expectation changed. |
| **D-7d** | `tests/test_prompt_enhancement.py::test_published_constants_match_the_contract` — M2 wording vs delivered shape (`amend-mechanical`, plan adjustment P-1) | The spec's M2 said "`CARRIER_KINDS` gains `"resume"`". Delivered: `assert pe.CARRIER_KINDS == ("prepare", "regenerate", "auto")` **kept verbatim**, and a new assertion `assert pe.FL2VA_CARRIER_KINDS == ("prepare", "regenerate", "auto", "resume")` added; the parser consumes the wider set (`prompt_enhancement.py:234`, `:1203`). | `CARRIER_KINDS` is pinned by two independent assertions, one outside step 05's file ownership; folding the member in would have rewritten a pinned published constant for no behavioural gain, while the FL2VA-only acceptance is additive (D-11a). The additive constant states the wider set explicitly and leaves the original contract literally intact. Full rationale: `plan-adjustments.md` P-1. | The added assertion itself; `tests/test_prompt_enhancement.py::test_parse_carrier_accepts_exactly_the_closed_envelope_set` (:1274) and `::test_parse_carrier_refuses_every_other_non_empty_value_without_side_effects` (:1358) for the envelope; `tests/test_fl2va_approval_admission.py::test_the_resume_carrier_shape_is_bounded` (:593) for the exact resume members; `tests/test_fl2va_record_head.py::test_carrier_accepts_the_bounded_typed_pair_on_manual_and_automatic` and `::test_carrier_refuses_partial_unknown_and_wrong_typed_members` for the typed layer. | The old tuple is still asserted **exactly** (so an accidental member addition fails), and the new tuple is asserted **exactly** (a missing `resume`, a reordering or a fifth member fails). Both are closed-shape equalities against literals; neither can pass if either constant drifts. The typed carrier oracles can also fail: an accepted-but-outside-set kind, a partial pair or a Ref2VA request carrying the new members each fails a separate assertion. |
| **D-7e** | The spec-pinned JS successor `tests/prompt-enhancement.test.mjs::test_copy_text_does_not_mutate_source_or_approval` — `preserve` (name differs, item delivered; R2-N5) | Delivered as `copy text reports a clipboard failure without mutating or disabling Approve` (:1830). No behaviour removed: the item drives **both** branches — a failing clipboard write and a later successful one — and in each asserts `enhancement.status === "ready"`, `APPROVE.disabled === false`, `JSON.stringify(state().clips)` unchanged, the clipped text equal to the approved prompt on success, and the bounded "could not copy" notice on failure. | The spec pins the *name*; the plan's R3 successor text pins the *behaviour* ("Copy writes the transcript only"). The delivered name states the branch the oracle was written for, and the no-mutation half is asserted in the same item on both branches — so the rename hides nothing. The two spec-pinned names this record still carries as renames (`test_copy_text…`, `test_resume_snapshot_binding_and_revocation`) were **not** restored by the repair (`a2f5f08`/`fb5b912` touch no `test_copy_text`-named item), so this disposition stays a rename, not a settlement. | The same item; the clipboard-failure oracle at `tests/prompt-enhancement.test.mjs:1830` is a complete oracle in itself (build the fixture with a failing `writeText`, click Copy, assert the ready state and the unchanged clips). | The assertion compares the whole authored clip array before/after by exact JSON, so any mutation fails; Approve-enabled is an exact boolean; a missing failure notice fails the regex; the success branch asserts the exact clipboard text. A regression that writes the prompt into the clip or disables Approve on failure turns it red. |

## 8. Acceptance evidence — moved to `acceptance-evidence.md`

The A1–A7 evidence table (every A5 sub-case, every A7 sub-case, every A4 row and collision), the A6 lane receipt
with its permanent negative control and dependency hashes, the A3 offline composition receipt and its render-input
ledger, the A7 stand-in-host receipt with its dependency hashes, the benefit classification and the not-claimed
list, the per-criterion environmental attestation, the evidence index and the residual-risk register now live in
`reports/acceptance-evidence.md` (the plan's own declared path for this material).

This closure record keeps the lifecycle ledger (§1–§4), the named successors and their observed pass lines (§5),
the renamed/re-pointed oracles (§6) and the item-level reconciliation with its dispositions (§7, §7.1). No
evidence was dropped in the move; the two files do not duplicate the A1–A7 table.
