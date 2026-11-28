# Step 07 — Documentation and change attribution

## Objective

Document the delivered prompt-enhancement behavior and the modification attribution: a README
section that states the modes, the online disclosure, the server-side configuration contract, the
limits, the Off behavior and safe deployment, plus a new `CHANGES.md` that records every modified
upstream file and every new file while preserving the upstream notices.

## Implementation Details

This is a documentation-only step: it changes no source file and no test file.

### File: README.md (modify)

- Insert one new section `### 🆕 Prompt enhancement — Automatic and Review first` immediately before
  the existing `### 🚀 New: v3.0.5 — Latent Refine / Upscale` heading (`README.md:35`), keeping the
  file's newest-first news convention, and add one bullet line to the `## Features` list
  (`README.md:428`).
- The section must state, in this order and without over-promising:
  1. **Modes.** `Off` (default, unchanged behavior), `Automatic` (one Queue prepares and renders the
     independent Ref2VA sequence), `Review first` (the first Queue only prepares and shows the
     proposed prompts; **Approve and generate** is an explicit second action; an unchanged approved
     plan makes no further LLM call).
  2. **Supported path.** Only `MODE: REF2VA` + `MOTION: OFF` + `run_mode = full_batch`, with no
     connected Prompt Pack. FL2VA, Motion Context ON, `clip_by_clip` and a wired Prompt Pack are
     refused with a readable configuration error before anything is sent or sampled.
  3. **Explicit online consent.** Enabling either mode sends the scene brief, the enhancement system
     prompt, the clip/reference manifest and the referenced images to an online model. No video or
     audio data (and no audio content identifiers) is uploaded; images are sent only while an
     enabled mode needs a new proposal.
  4. **Configuration (server-side).** The model comes from the existing LLMModelPicker `model`
     STRING (or the same text typed into `enhancement_model`); the key is read server-side from the
     `OPENAI_API_KEY` environment variable; the destination is fixed to
     `https://router.requesty.ai/v1` in server code. There is no base-URL input, the picker's
     `base_url` output is not used, and a missing key or model produces a readable configuration
     error before any request.
  5. **Cost and caching.** One request per new proposal (a base edit or an explicit Refresh), and one
     supplemental request for newly eligible clips only. Proposals are cached in a bounded local
     record under `cache/prompt_enhancement/`; reuse, replay and stale-approval rejection never call
     the provider; there is no automatic retry of a failed billable request.
  6. **Limits.** Nine logical picture slots per generation, up to three reference videos and three
     standalone reference audio slots, and the existing 12 mixed-media items per clip. Every
     non-Validated clip is preflighted before anything is sent or sampled; overflows report the
     existing `Clip N has M mixed references` message.
  7. **Fixed audio selection.** Standalone audio selection and its pinned offsets stay derived from
     the source card prompts; generated text can never change which audio a clip uses.
  8. **Switching back to Off.** Off never uses the network. Legacy checkpoints are reused exactly as
     before; a checkpoint that was rendered from generated prompts is re-rendered from the card text
     for that clip only, and the status reports it. Validated clips stay locked.
  9. **Safe deployment.** Do not overwrite the original installed pack in place: install the fork as
     a separate custom-node folder (or copy it aside as a backup first) so the original source and
     notices stay intact. No new third-party dependency is added by this feature.
- Keep every existing README section, table and screenshot reference intact; do not rewrite unrelated
  prose and do not claim measured quality improvements (the spec classifies enhancement quality as
  hypothesized only).

### File: CHANGES.md (create)

- A short header that preserves upstream attribution and points to `THIRD_PARTY_NOTICE.md` /
  `LICENSE` as unchanged.
- **Modified upstream files** table: `extender.py` (appended enhancement inputs, unsupported-mode
  gate, proposal lifecycle, blocked prepare/stale results, renderer handoff), `ref2va_independent.py`
  (shared reference/audio/accounting resolver, read-only audio plan, render provenance, provenance
  gated computed reuse, provenance recording), `web/extender.js` (prompt-enhancement region, status
  lifecycle, one-shot approval), `README.md` (this feature section) — each with a one-line reason.
- **New files** table: `prompt_enhancement.py`, `tests/test_prompt_enhancement.py`,
  `tests/test_prompt_enhancement_render.py`, `tests/test_prompt_enhancement_flow.py`,
  `tests/prompt-enhancement.test.mjs`, `CHANGES.md`.
- **Explicit non-changes:** no version bump (`pyproject.toml` and
  `extender.py:108` `BUILD` stay `3.1.2`; versioning is a release decision outside this iteration),
  no new dependency, no core ComfyUI edit, no socket/widget-order change, no Final Decode change,
  and no change to `THIRD_PARTY_NOTICE.md` or `LICENSE`.
- **Known limitation to disclose:** a shared reference *video* participates in render provenance
  through a structural + sampled-frame signature (first/middle/last frame bytes) rather than a
  full-content digest, because a full digest over up to 362 frames
  (`extender.py:118` `MAX_REF_VIDEO_FRAMES = 362`) is prohibitive; a local video override and all
  audio use a full content identity. A checkpoint whose video signature cannot be produced is
  refused for reuse rather than assumed equal.
- **Declared soft-constraint deviation to disclose:** `check_lazy_status` is unchanged, so a
  Review-first Prepare still resolves the lazy Ref2VA `model` input and the host may load the ~23 GB
  checkpoint before the node runs. The spec's SHOULD on review-only lazy loading is therefore not
  met; the binding minimum (no sampling and no video export on prepare) is met by the silent blocked
  outputs. State this as a cost/latency note, not a correctness claim.

## Files to Create/Modify

| File | Action |
|------|--------|
| `README.md` | modify |
| `CHANGES.md` | create |

## Artifact Verification Requirements

No code test group and no `## Test Ownership` group belongs to this step; it is verified as an
artifact.

- **Prerequisites.** Steps 05 and 06 are complete, so the documented behavior is the delivered
  behavior; the feature's exact option names, environment variable and endpoint exist in the code
  (`extender.py` `INPUT_TYPES`, `prompt_enhancement.py` `API_KEY_ENV`/`PROVIDER_BASE_URL`).
- **Ordered operations.** (1) read the current `README.md` and the new `CHANGES.md`; (2) insert the
  README section before `README.md:35` and the `## Features` bullet; (3) create `CHANGES.md`;
  (4) read both files back in full.
- **Target and identity.** `README.md` and `CHANGES.md` at the working commit; the repo version
  remains `3.1.2` (`pyproject.toml`, `extender.py:108` `BUILD`).
- **Owner/authority.** The step worker; the documented claims are constrained to the approved spec
  (no quality claim, no provider-side schema claim, no change to the supported-path statement).
- **Validator.** (a) a readback diff of the two files; (b) a literal term check that the README
  section contains the strings `OPENAI_API_KEY`, `https://router.requesty.ai/v1`, `full_batch`,
  `MOTION: OFF`, `Approve and generate`, `12`, and `Off`; (c) `git diff --name-status` for this step
  names only `README.md` and `CHANGES.md` (a touched source or test file fails the step);
  (d) the repository defines no `doc_contract`-marked tests (`pyproject.toml` registers no markers
  and no test carries one), so this step records the governed empty doc-contract-lane statement
  instead of a fabricated pass and runs no code gate.
- **Evidence/readback receipt.** The step's completion note carries the section heading list, the
  term-check result and the `git diff --name-status` output.
- **Stop/rollback point.** Any claim that exceeds the spec, or any source/test edit in this step,
  stops the step; rollback is `git checkout -- README.md` plus deleting `CHANGES.md` (no other file
  depends on either).
- **Review/approval gate.** Independent review of the delivered documentation against the spec's
  consent/configuration/limits list ("Document modes, consent/config, limits and safe deployment
  without replacing the original in place") before closeout.

## Acceptance Criteria

1. The README section states modes, supported path and refusals, online consent, server-side
   configuration, cost/caching, limits, fixed audio selection, Off behavior and safe deployment.
2. `CHANGES.md` lists every modified upstream file and every new file and records the
   no-version-bump / no-dependency / no-core-change non-claims and the sampled-video-signature
   limitation.
3. No source or test file is modified by this step; no promise of enhancement quality is made.
4. The upstream license and third-party notices are untouched.

## Premise references

none.

## Boundary declaration

Explicit N/A runtime boundary: the step writes only two repository documentation files. Its one
durable consequence is repository content (and, after commit, git history); it performs no I/O
beyond reading and writing those files, no network access, and no state change to the node, the
cache, or the proposal record.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | every existing README section, table and image reference; `THIRD_PARTY_NOTICE.md` and `LICENSE` unchanged; all test files unmodified |
| Adds | none (documentation only; verification is the artifact readback above, not a code test group) |
| Harness-change | none |
| Quarantine | none |
