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

## Round 2 — APPROVED-WITH-MINOR — 88d38a14bea45a91359b533831780cdaa6a929e8463c9014e13bcb543cdd4f2d

Reviewer: stable inline second reviewer `h3-02-spec-reviewer` (delegated session in the `lead` collaboration tree), Round 2 of the CA-02 specification phase. Address: agent name `h3-02-spec-reviewer`.
Independence: independence_basis — a separate reviewer session and context from the spec author, from Round 1's advisor (`advisor-cd700134`), from the amender (`h3-02-spec-amender-r1`) and from the two pre-spec mechanism consultations (`advisor-409049ea`, `advisor-23e80646`); the reviewer took no part in the reviewed decisions and read no advisor advice file. Round 1's findings were carried forward from the review artifact, not adopted from the amender's summary.
Model/route: DeepSeek Harness (DSH) inline second-reviewer route, model `deepseek-v4.1-flash`; separate session and context from the author. No substitution.
Reviewed identity: SHA-256 `88d38a14bea45a91359b533831780cdaa6a929e8463c9014e13bcb543cdd4f2d` of the whole working-tree file (52767 bytes, UTF-8 with BOM, CRLF). `git hash-object` and the committed blob at `8f5ca73` agree with the worktree. Round 1's identity `4a8911d390f09aaf892c91924a6c97b0761ddbf7334675d11d4215dc5c19603c` was recomputed from `git cat-file blob 5b81316:<path>` and reproduced exactly, so the bound-hash method is unchanged.
Pinned sources: fork `6e1c77085bf4879d10abebebcb8a32542f5313a9` (ancestry of the worktree at `8f5ca73` verified); host ComfyUI 0.46.3 at `D:\Comfyui-new-1\ComfyUI` (read-only, `comfyui_version.py`: `__version__ = "0.46.3"`); installed frontend `comfyui_frontend_package-1.59.6`.

### Reviewer verdict

**APPROVED-WITH-MINOR.** All three Round-1 blockers are closed by the amended text, verified against host and fork source and against the probe receipts rather than against the amender's summary. The dependent premises the fixes added — P-spec-14, P-spec-15, P-spec-16, AC8, the closed carrier grammar and the history-reconciliation release rule — are true at the pinned revisions and mutually consistent, and none of the fixes moves the problem. The encoding-only normalization changed no meaning and left no double-encoded text. No new blocker and no new contradiction between the Integration Pattern, Key Decisions, the ACs and the frontend manifest; what remains is five non-blocking clarity/bookkeeping notes (R2-N1…R2-N5) plus one carried R1-M2 remainder.

#### Blocker closure, checked against source

- **R1-F1 closed — the Automatic carrier really reaches the Extender and really defeats the host cache.**
  - The carrier exists at the pinned fork: `extender.py:6232-6238` declares `enhancement_approval` as an optional `STRING` (default `""`), and `extender.py:5666-5678` is the approval path the spec cites, so the named carrier is the existing widget rather than a claimed new one.
  - A per-submission literal does change the cache key: host `comfy_execution/caching.py` `CacheKeySetInputSignature.get_immediate_node_signature` appends every non-link `node["inputs"]` value to the node signature (`signature.append((key, inputs[key]))`) and `get_node_signature` folds the ordered ancestry into the same signature — a changed token therefore re-executes the Extender and, as G′4 shows, everything downstream of it. So the carrier reaches the Extender *through* the host cache path, not around it.
  - The counterfactual is probed, not assumed: `host-probe-report.json` step C ("repeat B verbatim") returns `outputs: []`, step D ("new nonce, dependency tags bumped again") returns `outputs: ["3"]`, and G′2 is a silent cache hit under both cache modes (`host-probe-cache-default.json`, `host-probe-cache-classic.json`: no counters, `outputs: []`).
  - The "only other per-Run change" premise holds: `web/extender.js:8381-8402` advances seeds only for unvalidated clips, and `advanceSeedAfterGenerate` (`web/extender.js:2265-2281`) has no `fixed` branch — its last line states "fixed deliberately does nothing" (`2280`) — so `after: fixed` plus bulk override Off is a genuine no-op and AC3's fixed-seed case tests the carrier itself, not a seed.
  - The pre-serialization write is implementable on an existing seam: the installed frontend 1.59.6 drains each queued item with `for (let t of e.widgets ?? []) t.beforeQueued?.({isPartialExecution:p})` immediately before `await this.graphToPrompt(this.rootGraph)` (`static/assets/app-CfkZixD5.js`), so a widget `beforeQueued` writes the token before serialization. The write-then-clear discipline matches the merged Approve path (`web/extender.js:7512`, cleared in `finally` at `7529`), and the load-time (`7567-7569`) and `afterQueued` (`8405-8408`) clears keep a saved value inert.
  - The admitted-run identity is stated and cannot double-charge: one token per deliberate Run, a session-scoped admitted-token set answering a repeat delivery from the existing proposal, no re-request on reconnect — consistent with AC3's "distinct token per Run, zero extra calls for duplicate delivery".
- **R1-F2 closed — client id, missed frames and queue-exit all have a real host basis.**
  - Client id: installed `static/assets/api-JLcAOZTz.js` `queuePrompt` posts `client_id: this.clientId ?? ""` together with the caller's `partial_execution_targets`, and `clientId` is assigned only from the websocket `status` frame's `sid` (`case 'status': if(t.data.sid){ … this.clientId = e … }`); `resetSocket` merely clears it. P-spec-16 holds, including the `partialExecutionTargets` option forwarding.
  - Client-scoped delivery: `execution.py:756-759` takes `client_id` from `extra_data`; `execution.py:587-595` gates `executed` on it; `execution.py:732` and `execution.py:856` send `execution_error`/`execution_success` through `add_message(..., broadcast=False)`, which addresses only `server.client_id` (`execution.py:697-703`); `server.py:1492-1499` sends a sid-addressed frame only when that sid is a live socket, so an unknown id delivers nothing. `server.py:336-356` reuses the `?clientId=` sid on reconnect and re-sends `status` carrying it.
  - History recovery: `execution.py:858-866` keeps every executed node's `ui` in `history_result`, `PromptQueue.task_done` writes it (`execution.py:1383-1388`), and `/history/{prompt_id}` exists (`server.py:1151-1154`) — so "publish if present, else release as failed with the last valid proposal kept" is grounded.
  - Queue-exit is observable: every queue mutation (put, get, delete, wipe) calls `queue_updated()` → `send_sync("status", get_queue_info())` (`execution.py:1345-1366`, `1429-1441`; `server.py:1522-1523`), and `/queue` exposes running and pending (`server.py:1156-1162`). The amended rule names the condition rather than its mechanism, but the trigger exists and AC7 pins the observable for the cancelled, dropped-frame, error and pending-behind-a-job cases, so no hang path remains inside what the client can observe.
  - Boundary of the claim (stated, not claimed away): a host that never finishes and never fails is released by none of the five triggers; no client-side rule can settle host state without a timeout, and the spec promises none.
- **R1-F3 closed — AC8 is a real oracle over real inputs.**
  - All eleven are Extender inputs: `clip` (`extender.py:5969`), `vae` (`5970`), `audio_vae` (`6070`), `sigmas` (`6175`), `ref_video_fps_1..3` (`6106`, `6127`, `6148`), `ref_video_audio_1..3` (`6113`, `6134`, `6155`), `continue_existing_video` (`6183`); `model` (`5962-5968`) and `fl2va_model` (`6062-6069`) are the two already lazy, so "thirteen render-only minus two" is the correct eleven.
  - "absent/None" is exactly the host contract: `execution.py:176-178` `mark_missing()` sets `input_data_all[x] = (None,)`, so a skipped lazy input arrives as `None` — including for the required `clip`/`vae`, which keeps the call signature valid — while `sigmas`, `audio_vae` and `continue_existing_video` are read through `kwargs.get` (`extender.py:6977-6979`, `7026`). The criterion is therefore testable at `extend()`'s boundary rather than at a proxy.
  - The classification the AC keys on survives the one input I re-checked in the prompt path: `ref_video_audio_1..3` is passed to `_enhancement_slot_facts` (`extender.py:5888`) but the function never reads it (docstring `5272-5275`: "conditioning input the request never carries"); it reaches only `assignment.soundtrack_slots` (`ref2va_independent.py:682-686`, `716`), and `clip_media_accounting` counts only `picture_slots`/`video_slots`/`audio_slots`, so neither the prompt facts nor the media preflight changes when it is skipped.

#### Dependent premises added by the fixes

- P-spec-14: probe steps C/D, G′2 in both cache modes and `web/extender.js:8381-8402` verified as above; true.
- P-spec-15: every cited host range verified — `execution.py:750-762`, `587-595`, `732`, `856`, `858-866`; `server.py:1209-1210`, `336-356`, `1151-1154`; true, and the history claim is the same path `/history/{prompt_id}` actually returns.
- P-spec-16: the named bundle `static/assets/api-JLcAOZTz.js` exists in the installed 1.59.6 package and contains the `queuePrompt`/`clientId`/`status`-`sid` code quoted above; true.
- Carrier grammar: closed and consistent with the code it reuses — `enhancement_approval` is the existing one-shot approval carrier (`extender.py:6232-6238`, `5666-5678`), a stale identity stays the ordinary stale path (nothing relitigated), and Hard Constraint bullet 3 repeats the closed-set refusal. "No new widget position" follows directly from reusing the widget (`extender.py:6190-6192`; `CHANGES.md:29`).
- Lifecycle reconciliation: each of the five release members is observable on the paths verified above, and AC7's dropped-frame case is exactly the history read the host supports. The queued phase, the Approve-disable and the "never submit with an unknown or empty client id" clause contradict neither the manifest nor the BE↔FE contract.

#### Encoding-only normalization

Verified on the reviewed bytes, not on the amender's report:

- No double-encoded text remains. The non-ASCII inventory is exactly en dash 26, rightwards arrow 5, em dash 4, right double quotation mark 2, horizontal ellipsis 2, left-right arrow 1 and prime 1, and the scan finds zero double-encoded lead characters (U+00C3/U+00C2), zero replacement characters and no BOM-in-body sequence. Round 1's text carried the classic double-encoded forms of the em dash and of the left and right double quotation marks; those are gone.
- Meaning is intact. Repairing Round 1's mojibake (cp1252→UTF-8) and diffing against the reviewed bytes yields a 149-line delta in which every hunk is either one of the documented amendment edits (Key Decisions rows, premise register, Files Affected, Test-Migration, Dependencies > Integration, the Integration Pattern paragraphs, the Automatic bullet, Constraints, AC1/AC3/AC4/AC7/AC8, manifest transitions/notes, sketch paragraph, Implementation Order, Notes) or a pure typographic normalization of a dash/quote. No reviewed sentence changed meaning and no wording was dropped.
- Bookkeeping (see R2-N3): the amender recorded `amended identity: ebcdc8f6…`, which is not the reviewed identity; the normalization happened after that record. Approval must bind `88d38a14…`.

#### Regression check

- Integration Pattern "Host mechanism" ↔ Key Decisions rows 1-2 ↔ Hard Constraint bullet 3 ↔ AC3/AC7: consistent (same carrier, same closed grammar, same write-then-clear, same admitted-token identity).
- Skip-set paragraph ↔ AC1 ↔ AC8: the forbidden set and the eleven names agree, and AC1's `render-only` and `both (content)` group references exist in `reports/input-classification.md` (`ref_video_1..3` and `ref_pack` are the `both (content)` rows). One mapping imprecision remains (R2-N5).
- Refine/continue paragraph ↔ the existing guard (`extender.py:6986-6990`) and the hidden `prompt` input (`6995`, declared at `6244`): consistent.
- Inert refresh integer ↔ P-spec-12 ↔ AC4: `enhancement_refresh` stays a `base_fingerprint` component (`extender.py:5648-5661`, `6223-6231`) and no control increments it.
- Manifest ↔ Client lifecycle: the five queued transitions and the notes carry the new phase, and the sketch's clip-2 label now reads "Regenerating - queued" (`specs/prompt-regeneration.excalidraw`, verified).
- No stale "socket-only action input" / "action socket" wording remains; all 16 premise ids are continuous (`P-spec-01`…`P-spec-16`) with no blank line detaching a row.
- Deviation introduced by the fix, non-blocking: R2-N1 (the Automatic bullet's re-render clause). AC3 remains the operative oracle, so there is no acceptance conflict.

#### Minor issues (non-blocking)

- **R2-N1 — [Integration Pattern, *Automatic*] "Automatic refreshes prompts; it does not imply an unnecessary re-render if effective render inputs, including seed, still match" is now stale.** With the per-Run token the Extender's input signature changes on every Automatic Run and, per probe G′4, its downstream re-executes with it even when the seed matches, so the sentence invites a cache-reuse reading the carrier defeats; the carrier's own cache cost also sits unstated beside the documented prompt-only cost. Reword as "one render per deliberate Run, and no extra render caused by the refresh", or add one line acknowledging the token's cost. — label: non-blocking — operative_surface: yes — failure_scenario: an implementer optimizing to that sentence could skip the second Run's render, which AC3 fails, so the requirement stays verifiable.
- **R2-N2 — [Q&A Log, both user-directive quotes] mixed quotation marks.** The normalization left `"…all”` and `"…process.”` (straight opening, curly closing); meaning is intact. Cosmetic polish for the next substantive edit, which could also convert the amendment's ASCII hyphens to the document's en dashes. — label: non-blocking — operative_surface: no
- **R2-N3 — [Amendment record] the amender's `amended identity: ebcdc8f6…` does not match the reviewed bytes.** The difference is the subsequent encoding-only normalization (verified above). Bind approval to `88d38a14…` and supersede the stale value rather than reusing it. — label: non-blocking — operative_surface: no
- **R2-N4 — [Notes] "the four non-blocking notes (R1-N1 to R1-N3, R1-M1 to R1-M4)" lists seven.** Correct the count at the next edit. — label: non-blocking — operative_surface: no
- **R2-N5 — [AC1 and AC8] group-vs-prose mapping is imprecise.** AC8's coverage sentence names the `render-only` group while its eleven names exclude the two already-lazy inputs; AC1 says the forbidden set *is* the `render-only` and `both (content)` groups yet also names the sampler, decode and export, which are downstream nodes and not Extender inputs in any group. Both ACs stay testable as written; state "the `render-only` input group minus the two already-lazy inputs, plus the sampler/decode/export nodes downstream of the Extender" to remove the looseness. — label: non-blocking — operative_surface: no
- **R1-M2 remainder (carried, non-blocking)** — the manifest now carries the queued state, its five transitions, the notes and the sketch label, but it still has no exit from `queued` into run progress (`preparing-then-rendering`/`rendering`) for the Automatic case; the notes correctly defer the remaining variants to UI review.

#### Checked with no issues

- Each of the three fixes is substantive rather than cosmetic, and none moves the problem: the carrier is a real input on the real cache path, the release rule has a real trigger for every case the client can observe, and AC8 observes the real `extend()` boundary for real inputs.
- Every amended citation the closure depends on resolves at the pinned revision (list in `certification_scope`).
- Premise-register integrity: ids continuous, no detached row, every amended premise row carries an evidence binding.
- Document level: Environmental Impact still present with all six mitigations; Test-Migration Summary covers all seven intents; Test-Health gate, sizing, plan-step lifecycle contract and Benefit-to-Evidence classes intact; AC1 remains the composed-outcome scenario.
- User directives: nothing reopened — immediate one-or-all Manual action family, Manual reuse, Automatic refresh on Run, per-card full text with explicit Copy, field hierarchy, hidden integer, dropdown picker, bulk seed toggle, LoRA-stack test graphs, Motion On exclusion, the chosen host mechanism and the documented cache cost are unchanged.

#### Questions for Author

None. The five notes need no answer before planning; R2-N1 is the only one worth a sentence of rework, and it can ride the next substantive edit.

### Finding Continuity

| id | material_signature | severity | blocking label | failure scenario | status | verified fix-attempt count |
|---|---|---|---|---|---|---|
| R1-F1 | Automatic fresh-per-Run has no input carrier; identical Run is a silent host cache hit | major | blocking | Fixed-seed, unchanged Automatic Run 2 executes nothing; AC3 cannot pass | closed — carrier on the real cache-key path, AC3 extended to the fixed-seed/override-Off case | 0 |
| R1-F2 | In-flight release lacks a missed-event/reconnect path; client id unspecified | major | blocking | Dropped `executed`/`execution_success` leaves the node in flight; Approve disabled until reload | closed — `api.clientId` required, five-member release set, `/history` reconciliation | 0 |
| R1-F3 | No oracle for non-action resolution of the eleven newly-lazy inputs | major | blocking | Connected `sigmas`/continue video silently dropped on a normal render; all ACs pass | closed — AC8 added over the classification's render-only group, both modes | 0 |
| R1-N1 | AC1 "video" exclusion ambiguous vs. required ref-media resolution | moderate | non-blocking | Correct impl fails a literal AC1, or `ref_video` skipping passes it | addressed — skip set named, AC1 rewritten with the ref-media positive control | 0 |
| R1-N2 | Action socket and sink are user-reachable; saved-slot wording | moderate | non-blocking | A user-linked STRING makes every Queue prompt-only | addressed — closed grammar refusal, `DEV_ONLY` sink (`server.py:879-880`; frontend `dev_only → skip_list`), reworded saved-workflow claim | 0 |
| R1-N3 | Lazy continue video bypasses the refine/continue guard in prompt-only passes | minor | non-blocking | Prepare spends a call that Approve then refuses | addressed — prompt-side refusal from link presence (`extender.py:6995`) | 0 |
| R1-M1 | P-spec-09 `executed` claim cites the probe, not the host source | minor | non-blocking | — | addressed — host `execution.py:587-595` cited, inference still stated | 0 |
| R1-M2 | Queued state unprobed and absent from manifest/sketch; sketch shows only ready | minor | non-blocking | — | addressed in part — state, transitions, notes and sketch label added; no `queued → run progress` exit (remainder carried) | 0 |
| R1-M3 | Refresh integer's fingerprint role unstated | minor | non-blocking | — | addressed — inert-integer paragraph (`extender.py:5648-5661`) | 0 |
| R1-M4 | Premise table split and ID gap | minor | non-blocking | — | addressed — table continuous, ids `P-spec-01`…`P-spec-16` | 0 |
| R2-N1 | Automatic bullet's "no unnecessary re-render if … seed still match" is stale against the per-Run token | minor | non-blocking | An implementer could skip the second Run's render; AC3 fails it, so the requirement stays verifiable | open | 0 |
| R2-N2 | Mixed straight/curly quotation marks in the two Q&A user-directive quotes | minor | non-blocking | — | open | 0 |
| R2-N3 | Amender-recorded amended identity `ebcdc8f6…` ≠ reviewed identity | minor | non-blocking | — | open | 0 |
| R2-N4 | Notes miscounts the applied non-blocking notes as four (seven) | minor | non-blocking | — | open | 0 |
| R2-N5 | AC1/AC8 group-vs-prose mapping (render-only group vs. the eleven names; downstream sampler/decode/export) | minor | non-blocking | — | open | 0 |

### certification_scope

At fork `6e1c770` and host 0.46.3 / frontend 1.59.6, this review source-verified:

**Host (0.46.3, `D:\Comfyui-new-1\ComfyUI`, read-only):** `execution.py:176-178` (a missing/lazy input is delivered as `None`), `528-541` (lazy request and strong-link loop), `587-595` (`executed` gate), `697-703` (`add_message` broadcast routing), `732`, `750-759`, `856` (client-scoped terminal frames), `858-866` (history `outputs`), `1345-1366`, `1383-1389`, `1429-1441` (queue mutations → history and `status`), `server.py:336-356` (`/ws?clientId=`, sid reuse, `status.sid`), `879-880` (`DEV_ONLY`), `1151-1154` (`/history/{prompt_id}`), `1156-1162` (`/queue`), `1198-1212` (`partial_execution_targets`, `extra_data`, `client_id`), `1492-1499` (sid-addressed send), `1522-1523` (`queue_updated`); `comfy_execution/caching.py` `CacheKeySetInputSignature.get_immediate_node_signature`/`get_node_signature` (every literal input, plus ordered ancestry, in the cache key).

**Installed frontend 1.59.6:** `static/assets/api-JLcAOZTz.js` (`queuePrompt` posts `client_id: this.clientId ?? ""` and forwards `partialExecutionTargets`; `clientId` assigned from the `status` frame `sid`); `static/assets/app-CfkZixD5.js` (per-widget `beforeQueued` runs immediately before `graphToPrompt`; `dev_only → skip_list`).

**Fork (`6e1c770`):** `extender.py:5257-5302`, `5648-5661`, `5666-5678`, `5884-5892`, `5962-5970`, `6062-6070`, `6106-6183`, `6190-6192`, `6223-6238`, `6244`, `6261-6284`, `6934-6995`; `web/extender.js:2265`, `6530-6556`, `7496-7541`, `7567-7569`, `8381-8424`; `ref2va_independent.py:640-719` (`resolve_clip_slot_assignment`, `soundtrack_slots`) and `clip_media_accounting`/`preflight_enabled_media`; `CHANGES.md:29`.

**Probe evidence:** `reports/host-probe.md` read in full; `host-probe-report.json` steps A-H and `host-probe-cache-default.json`/`host-probe-cache-classic.json` G′1-G′4 read and checked against P-spec-09…P-spec-14.

**Requirements:** the three Round-1 blockers are resolved, and the amended requirements (AC1, AC3, AC4, AC7, AC8, the carrier grammar, the lifecycle rule) are confirmed consistent and testable at spec level.

### explicit_non_claims

- No product, ComfyUI server, provider, GPU, frontend or test suite was run; probe results are taken from the recorded receipts, not reproduced.
- Not re-verified line by line this round: P-spec-01…P-spec-08 and P-spec-10…P-spec-13 beyond the ranges the fixes depend on (Round 1 verified them; spot-checked here: the approval path, the seed hook, the record/fingerprint call sites, the classification's render-only group).
- Not claimed: that the intended `beforeQueued` carrier write, the skip-set hook or the admitted-token set exist — they are implementation work declared in Implementation Order step 2; that the frontend 1.59.6 routes `executed` to `node.onExecuted` for a non-`app.queuePrompt` submission; that the queued state is observable as described at runtime; that sketch visuals or the shipped workflow graphs hold at runtime; that a host which never finishes and never fails releases the in-flight state.
- Not reviewed this round: the Excalidraw sketch beyond the clip-2 label, and the implementation plan (not yet authored).
- Reviewer independence covers this round only; earlier rounds remain as their authors wrote them. No user workflows, keys or media were read. This verdict certifies only the reviewed hash above.

### Amendment change/no-change

_(reserved for the amender)_

Critical-path check: yes — the three blockers are closed on the mechanism already chosen with no user decision reopened, so the spec is on the shortest path to planning; the only recommended rework is one sentence plus four one-line polish/citation fixes (R2-N1…R2-N5), none of which needs another review round.
