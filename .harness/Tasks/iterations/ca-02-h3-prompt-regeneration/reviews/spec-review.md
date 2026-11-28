# Spec Review history — CA-02-specs.md

Cumulative, append-only, reviewer-owned history for the CA-02 specification phase
(`.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/specs/CA-02-specs.md`).

## Round 1 — NEEDS-REVISION — 4a8911d390f09aaf892c91924a6c97b0761ddbf7334675d11d4215dc5c19603c

Reviewer: CallAgent unified advisor, consultation `advisor-cd700134` (first formal reviewer, spec phase)
Independence: independence_basis — this is a fresh advisor session, separate from the spec author's session and context. The reviewer did not take part in the reviewed decisions or in the two pre-spec mechanism consultations (`advisor-409049ea`, `advisor-23e80646`); their advice files were not read for this round, only the evidence they produced.
Model/route: Claude Opus 5.5 (`claude-opus-5-5`) through the CallAgent advisor spawn route. No substitution.
Date: 2026-11-28
Reviewed identity: SHA-256 of the whole file as committed at `5b81316` (recomputed by the reviewer; the working-tree copy and `git show 5b81316:<path>` both hash to the value above). `tools/artifact_hash.py` is absent from this repository, so a plain SHA-256 is the bound identity.
Pinned sources: fork `6e1c77085bf4879d10abebebcb8a32542f5313a9`; host ComfyUI 0.46.3 at `D:\Comfyui-new-1\ComfyUI` (read-only).

### Reviewer verdict

**NEEDS-REVISION.** Three blockers, each fixable with a short addition and no change to any user decision.

The spec is well grounded overall. The premises I sampled check out against source, including the host admission, cache and `executed` paths. The probe/classification pair supports the prompt-only *action* mechanism. Two runtime paths the spec promises have no mechanism or release rule:

- **Automatic fresh Run** collides with the host cache that P-spec-11 itself records.
- **Client in-flight release** has no rule for websocket events the client never receives.

In addition, the "normal Queue still resolves the eleven newly-lazy inputs" rule is a hard requirement with no acceptance oracle. All user decisions (one immediate action family, Automatic refreshes on Run, per-card text, Motion On separate, LoRA stack, bulk seeds) are respected and not re-litigated.

`scope_disposition`: cohesive. One coupled change set; the composed AC1 already ties host, server and client together.

#### Critical issues (blockers)

- **R1-F1 — Automatic "fresh request per deliberate Run" has no carrier through the host cache.**
  - **Spec text:** Integration Pattern, *Automatic*: "one fresh request for all eligible clips per distinct deliberate Run … Automatic refreshes prompts; it does not imply an unnecessary re-render if effective render inputs, including seed, still match". AC3: "two deliberate Automatic Runs on unchanged inputs each request once".
  - **Evidence:**
    - The spec's own P-spec-11 and probe steps C and G′2 show that an identical normal submission is a silent cache hit: the consumer does not execute and no `ui` is delivered (`reports/host-probe-report.json` step C; `host-probe-cache-*.json` G′2).
    - The Extender has no `IS_CHANGED`/`fingerprint_inputs` (grep of `extender.py` @ `6e1c770`: none).
    - The only per-Run input change on the normal path is the seed advance in `afterQueued` (`web/extender.js:8381-8399` @ `6e1c770`). That is a no-op for clips on `after: fixed` (`web/extender.js:6539-6553`), and the new bulk override defaults Off.
    - The Host-mechanism paragraph defines a nonce only for the prompt-only action. The ordinary Run carries none.
  - **failure_scenario:** Automatic, override Off, every unvalidated clip on `fixed`, inputs unchanged. Run 1 requests and renders. Run 2 is a host-level cache hit: the Extender never executes, so there is no provider request, no fresh proposal and no UI update. AC3 cannot pass. If an implementer patches this with an always-changed `IS_CHANGED`, every Run (including Manual Approve, repeat Manual Run and Off) re-executes the Extender and its downstream. "Same admitted run" in the anti-duplication rule also has no defined identity to bind to.
  - **Fix:** Name the per-Run carrier and its scope. For example:
    - the client sets a fresh run token on the existing socket-only action input, or on a sibling one, only for Automatic Runs;
    - the server treats that token as the admitted-run identity that the duplicate/reconnect rule keys on;
    - Manual and Off Runs stay cacheable.
    
    Add a premise or probe row for it. Make AC3 include the fixed-seed, override-Off case.
  - label: blocking

- **R1-F2 — Client lifecycle has a hang path when terminal events are missed, and the submission's client id is under-specified.**
  - **Spec text:** Client lifecycle: release "on the first of: the UI payload carrying this nonce; `execution_error`/`execution_interrupted` for that prompt; `execution_success` for that prompt without our payload; or the prompt leaving the queue unexecuted". AC7: "… each release the client's in-flight state once and never hang".
  - **Evidence:**
    - The host sends `executed`/`execution_error`/`execution_success` only to the submission's `client_id` (`execution.py:594-595`, `559`, `732`, `856`; `server.py:1209-1210` @ host 0.46.3). Events sent while that websocket is disconnected are not replayed.
    - The probe did not capture websocket frames (`reports/host-probe.md:33`).
    - The Integration paragraph says "posts `/prompt` with its own client id", which does not say it must equal the frontend websocket `api.clientId`.
  - **failure_scenario:** A refresh queued behind a long render (the AC7 "pending behind a longer job" case) runs while the frontend websocket is reconnecting, which is common under heavy GPU load. `executed` and `execution_success` are dropped. The prompt *did* execute, so "leaving the queue unexecuted" never fires. The node stays in flight, Approve stays disabled and further clicks are refused until a page reload. The same happens on every submission if an implementer mints a separate client id: the events go to a socket that does not exist.
  - **Fix:**
    - Require the frontend websocket client id.
    - Replace "unexecuted" with: when the prompt is no longer running or pending without a terminal event, or on `reconnected`, read `/history/{prompt_id}`. Publish our payload if it is present there; probe B shows a non-output node's `ui` is kept in history outputs (`"outputs": ["3"]`). Otherwise release as failed with the prior proposal kept.
    - Add a dropped-event case to AC7.
  - label: blocking

- **R1-F3 — The normal-Queue regression surface of the eleven newly-lazy inputs has no acceptance oracle.**
  - **Spec text:** Integration Pattern: "it must still request every one of them in a non-action run, exactly as today's non-lazy resolution would". `reports/input-classification.md:41` calls this "a normal-Queue regression surface".
  - **Evidence:** Today only `model`/`fl2va_model` are lazy (`extender.py:5962-5968`, `6062-6069` @ `6e1c770`). The hook returns `[]` for unconnected sockets through the `_LAZY_UNCONNECTED` sentinel (`extender.py:6261-6284`), so the new inputs inherit a connected/unconnected/None distinction. Each AC covers part of the surface but none covers this:
    - AC1 checks the prompt-only skip and that approved prompts reach "the intended sampler path". That covers at most `model`/`clip`/`vae`.
    - AC7's "behave exactly as today" has no observable defined.
    - No AC observes connected `sigmas`, `audio_vae`, `ref_video_fps_1..3`, `ref_video_audio_1..3` or `continue_existing_video` on a non-action run, or FL2VA.
  - **failure_scenario:** An implementation whose hook omits `sigmas` (or `continue_existing_video`) when connected in a non-action run passes every AC. `extend()` then gets `None`. `_resolve_sample_sigmas(None, …)` silently falls back to steps/scheduler (`extender.py:2585-2590`), and the Clip-0 continuation falls back to `clips_json` state (`extender.py:6979-6984`, `633-649`). The render uses the wrong schedule or loses the wired continuation video, with no error.
  - **Fix:** Add an AC, or extend AC1/AC7, so that on a non-action Run in Ref2VA and FL2VA:
    - each of the eleven newly-lazy inputs, when connected, reaches `extend()` with its upstream value;
    - each unconnected one keeps today's default;
    - in action mode, none of their upstream nodes executes.
  - label: blocking

#### Major issues (should fix, non-blocking)

- **R1-N1 — AC1 "does not run video/text-encoder/VAEs" is ambiguous against the mandatory resolution of reference media.**
  - The Integration Pattern says `ref_video_1..3`, `ref_audio*`, `ref_pack` and `prompt_pack` must *not* be skipped. `input-classification.md:23-25` says the frame hashing and ref-pack PNG writes stay.
  - Read literally, a hostile reference-video loader in the AC1 graph makes a correct implementation fail. An implementer could also "pass" AC1 by skipping `ref_video_*`, which silently drops slot facts.
  - **Fix:** Name the forbidden set (H3 model and LoRA stack, text encoder, VAE, audio VAE, sigmas and continue-video sources, sampler, decode, export). Add a positive control in which a reference-video/ref-pack source *must* execute.
  - label: non-blocking

- **R1-N2 — The socket-only action input and the registered sink are user-reachable.**
  - A user (or a paste) could link an ordinary STRING into the action socket. Every Queue would then be prompt-only and renders would be silently blocked.
  - The registered sink appears in the add-node menu.
  - "Omitted from the saved workflow" is true of the value but not of the socket slot entry, which the frontend serialises with `link: null`.
  - **Fix:** State a private socket type that no node outputs, and hide or deprecate the sink in the menu. Reword the saved-workflow claim as "no value and no link is saved". The host accepts a raw literal for any non-primitive input type (`execution.py:1024-1046` @ host), so a private type does not hinder the injected value.
  - label: non-blocking

- **R1-N3 — Lazy `continue_existing_video` moves the refine/continue guard out of prompt-only passes.**
  - The guard at `extender.py:6986-6990` raises before the enhancement dispatch when a native continue video is wired with refine enabled.
  - Once the socket is skipped in action mode, Prepare can spend a provider call on a configuration that the later Approve will refuse.
  - **Fix:** Evaluate that guard prompt-side from link presence, or accept and document it.
  - label: non-blocking

#### Minor issues

- **R1-M1 — P-spec-09 overclaims slightly on the `executed` event.** The probe observed `ui` only through history outputs; the `executed` frame was inferred (`host-probe.md:33`). The premise is still true at source (`execution.py:594-595` sends `executed` for any executed node with `ui`, output or not). Add that host citation to the row. label: non-blocking — operative_surface: no
- **R1-M2 — The "queued" lifecycle state is unprobed and undepicted.**
  - Probe step H's queue snapshot shows `pending: []`, so the partial was never observed as *pending* in `/queue`; only the serial ordering was observed.
  - The manifest transitions and the sketch have no queued state, although the Client lifecycle requires a distinct one.
  - The sketch also shows only the "ready" state: there is no Prepare button, no Out of date and no Applied.
  - Add the queued state to the manifest and sketch variants, or leave it to UI review. label: non-blocking — operative_surface: no
- **R1-M3 — The fate of the inert refresh integer in the fingerprint is unstated.** `enhancement_refresh` is a `base_fingerprint` component (`extender.py:5648-5660`). Keeping it, constant and hidden, preserves legacy proposal matching; dropping it stales every saved proposal once on upgrade. State which applies. label: non-blocking — operative_surface: yes
- **R1-M4 — Premise-register formatting.** A blank line (spec line 86) detaches the P-spec-15 row from the table. IDs P-spec-13/14 are skipped. label: non-blocking — operative_surface: no

#### Checked with no issues

- **Premises:** P-spec-01/02/03/04/05/07/08/12/15 are source-verified (see `certification_scope`). The probe JSON matches every table row and finding in `host-probe.md`, including the G′ cache re-probe in both modes. The input count is 48: 23 required and 25 optional, plus 2 hidden. The "eleven inputs" arithmetic is correct.
- **Host mechanism:** `partial_execution_targets` admission (`execution.py:1212-1222`), `prompt_no_outputs`, the lazy-status strong-link path (`execution.py:530-542`) and `extra_data` pass-through (`server.py:1198-1211`) match the Integration Pattern. The spec documents the cache cost rather than denying it.
- **Lifecycle (apart from F2):**
  - Serial execution plus execution-time proposal resolution prevents a Prepare followed by an ordinary Manual Run from double-charging.
  - Nonce-per-submission plus request-identity guarding prevents stale publication.
  - Because the prompt-only post bypasses `app.queuePrompt`, `afterQueued` seed advancement is not triggered, which is consistent with AC1 "none of these changes seeds".
- **Required document sections:** Environmental Impact is present with six mitigations. The Test-Migration Summary covers all seven intents. The test-health gate, sizing, plan-step lifecycle declaration contract and Benefit-to-Evidence classes are present. AC1 is a composed scenario.
- **User directives:**
  - Covered: refresh one or all, immediately; Manual reuse; Automatic refresh on Run; field hierarchy; hidden integer; dropdown picker; full on-card text with explicit Copy; bulk seed toggle; LoRA-stack test graphs; Motion On excluded.
  - Nothing dropped. No out-of-scope mechanism added beyond the evidence-selected sink.
- **UI:** The sketch matches manifest regions and vocabulary (Review first, Regenerate all, Approve and generate, Regenerate, Copy to clip prompt, Proposed). P-spec-07 is verified: `LoadLoraModel` has a dynamic row stack (host `comfy_extras/nodes_lora_stack.py:15-59`), and the picker returns separate `model`/`base_url` strings (`packs/llm_model_picker/__init__.py:67-95`).

#### Questions for Author

1. What input carries the Automatic per-Run identity through the host cache, and does it keep Manual/Off Runs cacheable? (R1-F1)
2. Is the prompt-only submission posted with `api.clientId`, and how does the client reconcile a prompt whose terminal events it missed? (R1-F2)
3. Does `enhancement_refresh` stay in `base_fingerprint`? (R1-M3)

### Finding Continuity

| id | material_signature | severity | blocking label | failure scenario | status | verified fix-attempt count |
|---|---|---|---|---|---|---|
| R1-F1 | Automatic fresh-per-Run has no input carrier; identical Run is a silent host cache hit | major | blocking | Fixed-seed, unchanged Automatic Run 2 executes nothing; AC3 cannot pass | open | 0 |
| R1-F2 | In-flight release lacks a missed-event/reconnect path; client id unspecified | major | blocking | Dropped `executed`/`execution_success` leaves the node in flight; Approve disabled until reload | open | 0 |
| R1-F3 | No oracle for non-action resolution of the eleven newly-lazy inputs | major | blocking | Connected `sigmas`/continue video silently dropped on a normal render; all ACs pass | open | 0 |
| R1-N1 | AC1 "video" exclusion ambiguous vs. required ref-media resolution | moderate | non-blocking | Correct impl fails a literal AC1, or `ref_video` skipping passes it | open | 0 |
| R1-N2 | Action socket and sink are user-reachable; saved-slot wording | moderate | non-blocking | A user-linked STRING makes every Queue prompt-only | open | 0 |
| R1-N3 | Lazy continue video bypasses the refine/continue guard in prompt-only passes | minor | non-blocking | Prepare spends a call that Approve then refuses | open | 0 |
| R1-M1 | P-spec-09 `executed` claim cites the probe, not the host source | minor | non-blocking | — | open | 0 |
| R1-M2 | Queued state unprobed and absent from manifest/sketch; sketch shows only ready | minor | non-blocking | — | open | 0 |
| R1-M3 | Refresh integer's fingerprint role unstated | minor | non-blocking | — | open | 0 |
| R1-M4 | Premise table split and ID gap | minor | non-blocking | — | open | 0 |

### certification_scope

At fork `6e1c770` and host 0.46.3, this review source-verified the following.

**Host:**
- `server.py:1198-1211`: the `partial_execution_targets`, `extra_data` and `client_id` path.
- `execution.py:1176-1222`: output admission and `prompt_no_outputs`.
- `execution.py:521-542`: the lazy-status strong link.
- `execution.py:587-595`: `executed` is sent for any node with `ui` to `client_id`.
- `execution.py:1024-1046`: raw literal inputs.
- `comfy_extras/nodes_lora_stack.py:15-59`.
- Nibiru `llm_model_picker/__init__.py:67-95`.

**Fork:**
- `extender.py:5192-5213`, `5568-5578`, `5640-5680`, `5920-5950`, `6250-6284` and `6975-7030`.
- The INPUT_TYPES inventory (48 inputs).
- `prompt_enhancement.py:1259-1287` and `1447-1466`.
- `ref2va_independent.py:1333-1339` and `1647-1663`; provenance at `944-1024` has no seed term.
- `web/extender.js:7195-7201`, `7387-7413`, `7493-7521`, `7984-7995`, `6502-6556` and `8381-8402`.

**Probe evidence:** all four probe reports were read in full and checked for agreement with `host-probe.md`, `input-classification.md` and P-spec-09…12/15.

**Requirements:** the requirements other than R1-F1–F3 are confirmed as consistent and testable at spec level.

### explicit_non_claims

- No product, ComfyUI server, provider, GPU or frontend was run. The probe results are taken from the recorded JSON, not reproduced.
- Not verified line by line: P-spec-06 seed-hook details beyond the cited ranges, and every per-input citation row of `input-classification.md`. Spot-checked: `continue_existing_video`, `sigmas`, `clip`/`vae` dispatch and the 48-input count.
- Not claimed:
  - that the ComfyUI frontend 1.59.6 routes `executed` for a non-`app.queuePrompt` submission to `node.onExecuted`; the client must listen on `api` events itself;
  - that the queued/pending state is observable as the spec describes (probe H did not capture it);
  - that the shipped workflow graphs, sketch visuals or text fidelity hold at runtime.
- The pre-spec advisor advice files were not read. No user workflows, keys or media were read.
- This verdict certifies only the reviewed hash above.

### Amendment change/no-change

_(reserved for the amender)_

Critical-path check: yes — the spec is on the shortest path to the user's immediate, readable regeneration; the cheapest route to approval is three short additions (an Automatic run token, a `/history` reconciliation release rule plus the ws client id, and one non-action lazy-resolution AC). No redesign is needed.

### Amendment change/no-change - after Round 1 (amender)

Amender: the specification phase's document amender, delegated session `h3-02-spec-amender-r1`. Independence: this section records the amendment only. It does not review, resolve or approve any finding; the reviewer alone decides resolution and the next verdict.

- Amended artifact: `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/specs/CA-02-specs.md`
- Reviewed identity: `4a8911d390f09aaf892c91924a6c97b0761ddbf7334675d11d4215dc5c19603c`
- Amended identity: `ebcdc8f6d585eb25c6c1ed84eafc87b865e590d0434ada3fa18c27989c8d181f`
- Front matter `status`: `ready_for_review` (the reviewed file already carried that value; unchanged)
- Second file touched this round: `specs/prompt-regeneration.excalidraw` (one clip-2 status label, R1-M2)
- Out of scope and untouched: product code, tests, workflow assets, reviewer-owned content, and every earlier review history line above this section

| Finding | Disposition | Change and location |
|---|---|---|
| R1-F1 | changed | Carrier adopted as directed: one envelope on the existing `enhancement_approval` widget - empty / current proposal identity / `{"kind": "auto", "token"}` / API-copy-only `{"kind": "prepare" or "regenerate", "scope", "nonce"}`. Edited: Key Decisions rows 1-2; Architecture Reference > Integration Pattern > "Host mechanism" (rewritten: closed grammar, write-then-clear discipline, Automatic token as the admitted-run identity, named refusal rule) plus a new "Compatibility trade-off" paragraph; the Automatic bullet; AC3 retitled "Automatic/Off (carrier identity)" with the fixed-seed, override-Off case explicit; AC7 legacy-graph wording; Hard Constraints bullet 3; Test-Migration "Add" row; Dependencies > Integration; Implementation Order step 2; new premise P-spec-14 (probe steps C and D, the G'2 cache re-probe in both modes, and `web/extender.js:8381-8402`). Trade-off recorded honestly: because the named carrier is the existing widget, no new widget position is added and `widgets_values` keeps today's length and order; the same paragraph states that a separate carrier, if ever chosen, must append as the very last optional input (one trailing position) and that legacy graphs must still load under CA-01's precedent. |
| R1-F2 | changed | Integration Pattern > "Client lifecycle" rewritten: both submissions posted with the frontend's own `api.clientId` (wait rather than submit if it is not yet known), the five-member release set (payload, `execution_error`/`execution_interrupted`, `execution_success` without our payload, prompt no longer running or pending, `reconnected`), `/history/{prompt_id}` reconciliation on every reconnect and whenever neither running nor pending, publish-if-present else release as failed with the last valid proposal kept; the queued state and Approve-disable are retained. AC7 gained the dropped-frame-across-`reconnected` case, the history publish, and the "never submit with an unknown or empty client id" clause. Key Decisions row 2 and the Automatic bullet updated for the admitted-run identity. New premises: P-spec-15 (host client-scoped delivery and history recovery: `execution.py:750-762`, `587-595`, `732`, `856`, `858-866`; `server.py:1209-1210`, `336-356`, `1151-1154`) and P-spec-16 (installed frontend 1.59.6 `api.queuePrompt` posts `client_id: api.clientId` and forwards `partial_execution_targets`). |
| R1-F3 | changed | New AC8, "Non-action resolution of the newly-lazy inputs": for a non-action Run in both Ref2VA and FL2VA, each connected one of `clip`, `vae`, `audio_vae`, `sigmas`, `ref_video_fps_1..3`, `ref_video_audio_1..3` and `continue_existing_video` reaches `extend()` with its upstream value; each unconnected one keeps today's default (absent/None, never a substituted or blocked value); in action mode none of their upstream nodes executes. Coverage is stated by the `render-only` input group of `reports/input-classification.md`, not by prose, and the criterion records that `model`/`fl2va_model` are already lazy and outside that set. |
| R1-N1 | changed | Integration Pattern > new "Skip set, named (R1-N1)" paragraph and AC1 rewritten: the forbidden set is named (H3 checkpoint and its LoRA stack, text encoder, VAE, audio VAE, `sigmas` source, `continue_existing_video` source, sampler, decode, export), with a positive control that a reference-video source and a ref-pack source MUST execute because slot facts, the fingerprint component and the ref-store PNGs need them. Both are keyed to the classification report's input groups. |
| R1-N2 | changed | Carrier made user-safe in the "Host mechanism" paragraph: the accepted grammar is closed, an unrecognised or malformed value is refused as a named configuration error before any credential read and is never honoured, and the saved-workflow claim is reworded to "no value and no link is saved". The Files Affected sink row now requires `DEV_ONLY = True` so the add-node menu and search hide it unless dev mode is on (host `server.py:879-880`; frontend sets `skip_list`) plus a pack-private display name and description; Hard Constraints bullet 3 repeats the closed-set rule. Note for the reviewer: once the envelope reuses the existing widget, the reviewed "socket-only action input" no longer exists, so the private-socket-type suggestion is realised as the closed-set refusal plus the load-time and `afterQueued` clears that stop a saved value from ever being honoured. |
| R1-N3 | changed | Integration Pattern > new "Refine and continue (R1-N3)" paragraph: the same refusal is evaluated prompt-side from link presence in the submitted graph (the hidden `prompt` input already carries it, `extender.py:6995`), so Prepare cannot spend a provider call on a configuration Approve will refuse. The existing render-side guard (`extender.py:6986-6990`) is kept unchanged and still covers the state-derived continuation. |
| R1-M1 | changed | P-spec-09's evidence cell now cites host `execution.py:587-595` and keeps the honest wording: the `executed` frame is inferred from that source, the probe observed history outputs, and websocket frames were not captured. |
| R1-M2 | changed | Sketch Manifest gained the `queued` state (entry from both preparing/regenerating and the Automatic run, exits to ready, error-with-prior-state and out-of-date) and a `notes:` block; the sketch's clip-2 status label now reads "Regenerating - queued" (element version bumped); the Excalidraw Sketches paragraph records that the Prepare button, Out of date and Applied variants are UI-review items rather than sketch content. |
| R1-M3 | changed | New "Inert refresh integer (R1-M3)" paragraph: `enhancement_refresh` stays a `base_fingerprint` component (`extender.py:5648-5661`) as a constant, hidden and inert, with the reason (keeping it preserves legacy proposal matching; dropping it would stale every saved proposal once). Freshness comes from the envelope only. |
| R1-M4 | changed | Premise-register table repaired: the blank line that detached the reviewed P-spec-15 row is gone. Ids renumbered continuously, so the reviewed `P-spec-15` row is now `P-spec-13`, and the new rows are `P-spec-14`, `P-spec-15`, `P-spec-16`. No other premise text changed except the R1-M1 evidence cell. |

No user decision was reopened: the immediate single Manual action family (one clip or all), Manual reuse without regenerating, Automatic refreshing on Run, full on-card text with explicit copy, field placement, the dropdown picker, the bulk seed toggle, the LoRA-stack test graphs and the Motion On exclusion are unchanged. The chosen host mechanism (injected sink plus `partial_execution_targets`) and the documented cache cost are unchanged.

Post-edit verification: the saved spec was re-read end-to-end; no stale "socket-only action input" or "action socket" wording remains, no inverse claim about the carrier's cacheability survives, and premise references are continuous (P-spec-01 to P-spec-16). `git status` shows only `specs/CA-02-specs.md`, `specs/prompt-regeneration.excalidraw` and the untracked `reviews/` folder; the amended spec keeps its UTF-8 BOM, LF endings and the pre-existing double-encoded sequences in untouched text (new text was written in ASCII rather than normalised, since normalisation is outside these findings). No product, provider, ComfyUI server, GPU or test run was executed.
