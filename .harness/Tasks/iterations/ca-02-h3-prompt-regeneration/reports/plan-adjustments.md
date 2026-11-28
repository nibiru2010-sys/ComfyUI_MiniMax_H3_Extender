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
