# Plan adjustments and deviations — CA-02

Class P plan adjustments (execution-changes.md) and deviation records for this iteration. Each row names what changed, why, who authorized it, and which approved artifact it touches. The approved plan-set identity stays bound; a Class P edit is a plan adjustment, not a re-approval.

| id | date | class | change | reason | evidence |
|---|---|---|---|---|---|
| P-1 | 2026-11-28 | Class P — plan step 03 lifecycle | Widen `CA-step-03` Test Lifecycle: declare the collateral siblings of the Automatic-rule change — an `Amends` row for the automatic-mode tests that only need the admitted-run token added, and additional `Replaces` rows (with successor oracles) for the assertions that pin CA-01's superseded Automatic reuse/coverage behaviour; authorize the harness change that lets the extracted-function fixture enter the token branch (`_auto_admitted` and any new module constant added to the exec lists in `tests/test_prompt_enhancement_flow.py`). | Worker `h3-02-w03` proved empirically that the approved step's token-less Automatic refusal plus the fresh-full-request rule fails 18 tests in `tests/test_prompt_enhancement_flow.py`, not the single one the step declared. The plan review closed R1-B6 on the assumption of one replacement; the collateral set is real and was under-declared. No spec decision changes: the spec's Automatic rule and its `Replace` row already require fresh full requests. | probe run `822bbcaefdfd4bf48d2d151d5713bb09` (18 failed / 38 passed under the refusal), baseline `112a78eb4db4407c982aea8c5cc12365` (56 passed), reverted baseline `d8de0afd48f646f7ada6e20060b30914` |

## P-2 — step 06 may adjust the step-05 lifecycle module's shape assertions

| id | date | class | change | reason | evidence |
|---|---|---|---|---|---|
| P-2 | 2026-11-28 | Class P — plan step 06 lifecycle | Step 06 may edit `tests/prompt-regeneration-lifecycle.test.mjs` only where an assertion pins the pre-06 region shape (label text, element identity, where the proposal text is read from). Contracts that encode spec behaviour stay in production and are fixed there instead: the status vocabulary (`idle`, `preparing`, `ready`, `generating`, `done`, `changed`, `stale`, `error`, plus `queued`), prompt-id correlation, release-exactly-once, no-intent-leak, and keeping the last valid proposal on failure. Every edited item must be reported and classified. | The step-06 region/card rebuild moved proposal text into the cards and renamed a status, which broke 8 assertions in the step-05 module — an undeclared collateral of the same kind as P-1. The spec fixes the status vocabulary and the release/keep rules, so those are production defects to fix, not test shapes to relax. | `callagent test run` `e50b21e34e5d47d3b5ad9d5c3d825dc1` — 72 tests, 64 pass, 8 fail, all in `tests/prompt-regeneration-lifecycle.test.mjs` |

## P-1 itemization (as executed)

`Amends` — a token carrier was added; every expectation is unchanged:

| Item | Why mechanical |
|---|---|
| `test_preflight_fails_before_network_with_the_renderer_message` | token added; `PreflightError` ordering unchanged |
| `test_preflight_skips_a_validated_clip_at_the_same_accounting` | token added; zero-call and empty-eligible behaviour unchanged |
| `test_true_base_edits_request_one_full_proposal` (9 parametrizations) | distinct token per execution; the fresh-full rule yields the same "one full request each" expectation |
| `test_audio_content_replacement_makes_zero_provider_calls` | same token on both calls, so the second is duplicate delivery; assertions unchanged |
| `test_validation_failure_is_a_silent_error_payload` | token added; error payload shape unchanged |
| `test_provider_failure_is_a_bounded_silent_error_payload` | token added; bounded error unchanged |
| `test_empty_eligible_set_makes_no_paid_call` | two distinct tokens over the same empty eligible set; zero calls, same identity |
| `test_no_payload_string_contains_the_brief_system_prompt_or_model` | token added to the automatic leg |
| harness exec lists and helpers (`_auto_admitted`, its bounds, `auto_carrier()`, `unique_auto_token()`) | make the extracted-function fixture able to enter the token branch |

`Replaces` — the expectation itself changes; each has a successor oracle:

| Item | Successor and retirement evidence |
|---|---|
| `test_automatic_renders_in_the_same_execution_and_retries_free` | `test_automatic_requires_a_token_and_a_duplicate_token_never_re_requests` — token-less refusal with zero transport and zero renderer, one token requests exactly once and the renderer receives exactly the published entries, a duplicate token makes no further request. The old item certified CA-01's Automatic reuse, which the spec's Automatic bullet and Test-Migration `Replace` row supersede. |
| `test_coverage_expansion_calls_once_for_uncovered_clips_only` | `test_automatic_admitted_run_requests_every_eligible_clip` — a second admitted run on the same base requests every eligible id again. The old item certified CA-01's Automatic coverage completion. The Review-first coverage-completion oracle (untouched) and `test_two_deliberate_automatic_runs_each_request_once` keep that behaviour covered where the spec still requires it. |

## P-2 itemization (as executed)

The item-by-item classification P-2 requires. "Mechanical re-point" means the pinned shape (a label, an element identity, or where a value is read from) moved and the assertion now names the delivered surface with its expectation unchanged; `Replaces` means the expected value itself changed, and the successor is stronger. Verdicts are current against the review point `6bf62a324bfe7583b987fe25e16121a741ef5aa4`.

| Item | Location | Classification | Successor / note |
|---|---|---|---|
| `APPROVE` ai-nav target | `tests/prompt-regeneration-lifecycle.test.mjs:17` | Mechanical re-point | `extender.prompt-enhancement.approve-generate` (hidden mirror) → `extender.prompt-enhancement.approve` (the real control). The assertion still reads `.disabled`; the element now is the control the user clicks. |
| proposal-text reader | `tests/prompt-regeneration-lifecycle.test.mjs:18-20, 345-360` | Mechanical re-point | `PROMPTS` mirror → `CARD_REVIEW_SUFFIX`; `previewText()` walks the per-card `extender.clip.<clipId>.enhanced-prompt` blocks, and the new `reviewText(clipId)` reads one card exactly. |
| panel-preview assertion in `(a) a correlated executed frame …` | `tests/prompt-regeneration-lifecycle.test.mjs:556-570` | `Replaces` | Successor: each card's own review block must carry its **exact** entry text (`reviewText("clip_1")`, `reviewText("clip_2")`), the Approve control must be a real `BUTTON` with `disabled === false`, and both retired mirror ids must be absent (`null`). The old item asserted `style.display !== "none"` on a hidden mirror, which a regression in the user-facing card text would not have failed. |
| `textOf` helper | `tests/prompt-regeneration-lifecycle.test.mjs` (removed) | Removed, no successor needed | Its only adapter use was reading the retired `PROMPTS` mirror; `reviewText`/`previewText` replace it. `textOf` remains in `tests/prompt-enhancement.test.mjs`, where it reads real panel text. |
| mirror-existence assertion | `tests/prompt-enhancement.test.mjs:658-683` | `Replaces` | Successor: the two retired ids must be **absent** from `allNavIds()`, every card's `enhanced-prompt` id must exist exactly once and in card order, and the Approve state must be carried by the real `BUTTON`. The old item pinned the retired mirrors' existence and `aria-hidden` — it certified the fixture, not behaviour. |
| harness idle flush | `tests/prompt-regeneration-lifecycle.test.mjs:370-375`, `tests/prompt-enhancement.test.mjs:441-446` | Mechanical re-point | `enhancementInFlightIdle()` (a production surface with no production caller, R1-N2) → `scheduleEnhancementReconcile(() => undefined)`, the serialized entry point the module's own listeners already use. Awaiting a no-op through the production chain observes the same settled state; no assertion changed. |
| R2 addition (not an edit of a pinned shape) | `tests/prompt-regeneration-lifecycle.test.mjs:578-628` (`(a2) an out-of-date kept proposal stays readable and never enables Approve`) | Added | New coverage for the R2-N4 payload state: the kept identity/entries stay readable on the cards while Approve is closed at both layers (control and action), with a ready-payload positive control. Nothing pre-existing was loosened. |
