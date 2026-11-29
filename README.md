# ComfyUI MiniMax H3 Extender

A ComfyUI custom node for **MiniMax H3** designed to generate long, continuous video sequences from multiple clips while preserving motion, visual continuity, and audio continuity between generations.

The node combines **Ref2VA conditioning, Motion Context, disk caching, multi-clip generation, image references, audio references, and final video/audio decoding** into a much simpler workflow.

---

### Project status

This is the **final feature release** of MiniMax H3 Extender.

Apart from possible bug fixes or compatibility corrections, I do not currently plan to continue active development of this project.

---

### 🚀 New in v3.1.0 — RelayVSR ×2 Upscaling

MiniMax H3 Extender now includes **RelayVSR ×2**, directly integrated into Final Decode!

- **2× video upscaling** for sharper, more detailed videos.
- **Adjustable Detail strength** (0–100%).
- **Automatic upscaling** after the final video is generated.
- **Automatic model download on first use** if the required RelayVSR models are not already installed.
- **Original / Upscale preview toggle** to compare both versions.
- **Both videos are preserved**, including audio.
- **Save/Load Project and Auto Save support**, including upscaled videos.
- **Smart caching** to avoid unnecessary processing.
- Works with **all three generation modes**.

Simply enable **RelayVSR ×2** in Final Decode. No additional nodes required!

---

### 🆕 Prompt regeneration — immediate per-clip review

Prompt enhancement now has an explicit, immediate action family. In **Review first** you no longer Queue and wait to see what the model proposed: **Prepare prompts**, **Regenerate** and **Approve and generate** are direct buttons, and the generated text is reviewed on the clip cards themselves, next to the prompt that will actually be rendered.

#### The actions in Review first

- **Prepare prompts** — fills in what is missing: nothing at all when the proposal is current, one supplemental request for the clips that became eligible since, or one request for the whole eligible set when there is no current proposal or it is out of date. It renders nothing.
- **Regenerate** — **Regenerate all** asks for a fresh proposal for every eligible clip; **Regenerate this clip** on a card asks for a fresh prompt for that clip only and leaves its peers alone. Neither renders anything.
- **Approve and generate** — one render that uses exactly the prompts you reviewed, with no further enhancement request.

A **Prepare** or **Regenerate** click is a real submission, but a partial one: it requests none of the render-only inputs, so no H3 checkpoint is resolved or loaded, nothing is sampled and nothing is exported. Pressing **Prepare prompts** again while the proposal is still current reuses it — no request and no cost. A regeneration that fails reports the failure and keeps the prompts you already had.

#### What a click spends

| Action | Enhancement request | Render |
|---|---|---|
| **Prepare prompts** (no current proposal, out of date, or new eligible clips) | one request for the clips that need it | none |
| **Prepare prompts** (proposal still current) | none | none |
| **Regenerate all** / **Regenerate this clip** | one request | none |
| **Approve and generate** | none | one render of the approved prompts |

#### Automatic never reuses

In **Automatic** every deliberate Queue — any Queue you start yourself, because it serialises the node's own inputs — requests a fresh proposal for the eligible clips and then renders the sequence in the same run. A stored proposal is never substituted for it, even when nothing else changed. A submission that never passed through that path (a job posted straight to ComfyUI's API, for example) carries no Automatic token, so it is refused with a readable error instead of quietly reusing the stored prompts: *Automatic runs must be started from the Extender's Run button: this submission carried no Automatic token.*

#### Review where you edit

Each clip card carries the review surface:

- the **full** proposed prompt, selectable and scrollable, never shortened for display;
- a label: **Proposed**, **Applied** (this clip was rendered with it) or **Out of date**;
- **Regenerate this clip** and **Copy to clip prompt**.

Your authored prompt is never overwritten. **Copy to clip prompt** is the only way generated text reaches the editable card, and copying it is an ordinary edit: the proposal is then marked out of date, exactly like typing.

#### Where the controls are

- In the general area above the timeline: the **scene brief** and **Randomize clip seeds**.
- Inside the **✦ PROMPT ENHANCEMENT** strip: the mode, the **System prompt**, a read-only **Model** indicator that follows the `LLMModelPicker` link, the online disclosure, the action buttons and the status line.
- `enhancement_model` and `enhancement_system_prompt` stay native node inputs, so a workflow keeps wiring the picker and the Prompt Library. `enhancement_refresh` stays a hidden native input: no control increments it any more.

#### Seeds

Per-clip seeds work exactly as before. A workflow-scoped **Randomize clip seeds** switch (the node's `bulk_randomize_seeds` input) adds a bulk override: while it is on, every unvalidated clip of the active timeline gets a fresh seed at its next real render, whatever its own seed policy says, and the switch is saved with the workflow. Turning it off restores each clip's own policy (`Randomize`, `Fixed`, `Increment`, `Decrement`) and keeps the seed currently on screen.

A seed is spent only by a clip that actually sampled. A prompt-only action, an approval, a resumed run and a rejected, interrupted or failed submission all leave the seeds their checkpoints recorded.

`Randomize clip seeds` is disabled, with a short explanation, on **MODE: FL2VA** and **MOTION: ON**, where the seed-aware reuse gate does not apply. Its stored value is kept.

#### Supported path and refusals

Unchanged and still narrow: **MODE: REF2VA**, **MOTION: OFF**, `run_mode = full_batch`, and **no Prompt Pack wired**. Every other combination is refused *before* any credential is read, any request is built or anything is sampled, with a message naming the offending setting: **MODE: FL2VA**, **MOTION: ON**, `run_mode = clip_by_clip`, or a connected Prompt Pack. A one-shot action value the node does not recognise is refused too, instead of being honoured.

#### What is sent, and the credential

The request is the same one described in the section below: the scene brief, the system prompt, the model name, a per-clip manifest, the label of the attached image each picture slot conditions on, and the reference images that are actually attached. Reference **video** frames, reference **audio**, audio content identifiers, generated media and file paths never leave the machine. Picture slots are named on the wire only by opaque labels (`image_1`, `image_2`, …), so two clips that use different local images in the same logical slot stay unambiguous. The request is built from the same resolved slots and the same stored reference images the renderer conditions on, so what is described and what is rendered cannot drift apart.

The credential is still the server-side `OPENAI_API_KEY`, read only when a request is really sent, and the destination is still fixed to `https://router.requesty.ai/v1` in server code — no workflow can supply an endpoint. Only the `LLMModelPicker`'s `model` string is consumed; its `base_url` output is ignored.

#### Example graphs

Two ready-to-open graphs ship under `Workflow/`:

- `Workflow/H3 PE test 1 - review first.json`
- `Workflow/H3 PE test 2 - automatic.json`

Both carry the linked `LLMModelPicker` (its `model` output already wired to `enhancement_model`), the native per-clip LoRA stack with one placeholder row, one clip with an empty prompt, no references, no audio, and a `Note` node with the steps. To use one:

1. point the loaders at your own model files and set the picker to a model you can call;
2. fill the scene brief and the clip card prompts, and add references if you want them;
3. in the review-first graph use **Prepare prompts**, review, then **Regenerate** and/or **Approve and generate**; in the automatic graph just Queue.

They ship blank on purpose: the model files are placeholders (`example_*.safetensors`), the LoRA row is not one of yours, and there are no prompts, no media, no paths and no credentials in either file.

#### Testing offline

The prompt-only action, the prompt-only pass, the tokenizer tail check and both graph files are exercised by synthetic and offline fixtures. None of them needs a provider, a GPU, H3 weights or user media.

#### Known costs and limits, stated

- **The cache cost of a prompt-only pass.** A prompt-only pass is a submission, so the Extender's stored cache entry for the ordinary Queue can be replaced. Depending on ComfyUI's cache mode the next identical Queue may then re-execute the Extender and what it had computed downstream (with the classic cache), or be served from the retained entry (with the default RAM-pressure cache) — recorded as **D-1** in this iteration's host-composition record. It needs no action from you and spends no enhancement request, because the proposal is still current.
- **One re-render after the upgrade.** A clip's cached render is now keyed by the applied sampler seed as well as its prompt and references. A previously enhanced clip whose checkpoint predates this version is therefore re-rendered once; after that it is reused normally.
- **What a new generation re-renders.** A deliberate new generation re-renders the unvalidated clips whose seed policy advances them — that is the seed policy, not an upgrade cost. An approval or a resumed run re-renders only the clips whose own prompt, references or seed actually changed.
- **Motion Context ON keeps its own rules.** The seed-aware reuse gate governs the independent Ref2VA renderer (MOTION: OFF). The Motion-Context-on chain keeps its existing cache behaviour.
- **The prompt sink is internal.** A prompt-only pass appends a pack-private `MiniMaxH3PromptSink` node to the submitted prompt copy only, so the host has an output node to admit as the sole execution target. It never appears in a saved workflow, has no widget and is hidden from the add-node menu.

---

### 🆕 FL2VA prompt enhancement with timed guides

FL2VA clips can now use prompt enhancement too. One online pass returns **both** the prompt text and the timing of every guide the model is asked to place, so the schedule and the words that describe it cannot drift apart. The feature is **off by default**. This section describes the FL2VA path; the section below still describes the Ref2VA path, and its statement that MODE: FL2VA is refused for prompt enhancement is superseded here (its other Ref2VA refusals, including MOTION: ON, still stand).

The FL2VA path is exercised by synthetic fixtures, a fake transport, a stand-in host and a structural oracle over the two shipped graphs. None of that needs a provider, a GPU, H3 weights or user media.

#### Supported path

Prompt enhancement is available for **MODE: FL2VA** with **run_mode = full_batch**. In FL2VA the Motion switch is dormant: MOTION: ON and MOTION: OFF both work on this path.

Supported imagery, in any combination: **First only**, **Last only**, **First and Last**, **guides only**, and **no imagery at all**. The First source must be **manual** (`first_source=manual`). Up to **three image guides per clip**, at least **17 frames apart**, in card order. Every clip's existing seed policy (`Randomize`, `Fixed`, `Increment`, `Decrement`) is unchanged.

#### Guide rows and the ownership toggle

Each clip card owns its guides. **+ Add Guide** loads one image; the row then carries the image (replace in place, **×** to remove), a timing owner, and the authored frame index.

- **Fixed** — the authored index is the timetable. It may be negative and resolves against the clip's aligned length; the authored value is preserved and only the resolved integer reaches conditioning.
- **PE chooses** — the provider proposes the index. The row shows **Proposed**, **Applied**, **Previous** or **no proposal**, and the authored index is still preserved.

Switching a row to **Fixed** does not invent a value: it pins the last authoritative **applied** frame for that same row and image only when that frame satisfies the full Fixed constraints for the current timeline (interior `1..frame_count−2`, ascending card order, at least 17 frames from both neighbours, and no actual First/Last frame on that index). Otherwise the authored value is preserved. Approval never pins, the review display never pins, and an interrupted batch or a stale terminal callback never pins.

#### What the pass decides, and what it never decides

The pass decides exactly two things:

1. the final prompt text for each eligible clip — the integrated multimodal description, the overall soundscape and the non-diegetic music (the latter two may be empty and render as their fixed none-line);
2. the integer frame index of every guide the user marked **PE chooses**.

It never decides whether a guide exists, which image it uses, its card order, its stable identity or its ownership. It never changes a **Fixed** index. It never chooses, moves or removes First or Last. It never changes the clip order, the timing, the seeds, the sampling settings, the per-clip LoRAs, the audio selection or any reference. A provider value is never adopted as an authored Fixed index.

The `[G1]`, `[G2]`, … beat tokens are positional in card order. The server composes the accepted prompt's timestamps from the validated integers, so the accepted guide and the prompt time agree by construction. There is no free-standing cut: a cut exists only at a guide beat, and a response carrying a cut key, a cut token or its own independent time assertion is invalid.

#### The integer length the pass is fed, and why

The request declares, per clip, the exact aligned frame count the renderer will use — the same `_duration_to_frames` integer, at `fps = 24`, aligned to H3's `17k + 5` structure. At 15 s that is **362 frames**; at 10 s (the shipped graphs' clips) it is **243 frames**. It is sent as `frames=<frame_count>` with `first_index=0`, `last_index=frame_count − 1`, the playback length `frame_count / 24` and the last-frame time `(frame_count − 1) / 24` (for 362: **15.08 s** playback, **15.04 s** at the last frame).

That one integer is the only timing authority. The provider's guide indices are integers inside `1..frame_count − 2`, and the conditioner consumes the same integer. Presentation rounds to seconds; nothing else does. Seconds are never sent to the provider and never re-derived from display text, so a proposed frame cannot drift from the frame that is conditioned on.

#### Review first: Prepare → review → Approve

1. **Prepare prompts** (or a plain Review-first Queue) asks for the prompts and the proposed guide frames. It renders nothing.
2. The clip cards show the full proposed prompt, the frame and time of every PE-chosen guide, and a label: **Proposed**, **Applied**, **Previous** or **Out of date**.
3. **Regenerate all** asks for a fresh proposal for the eligible set; **Regenerate this clip** asks for one clip only and leaves its peers alone.
4. **Approve and generate** renders exactly the reviewed prompts and frames, with **no second online call**.

#### What a click spends

A click either reuses the current record or spends one request, so a fresh request is always distinguishable from a reuse:

| Action | Provider request | Render |
|---|---|---|
| **Prepare** / plain Review-first Queue, complete current record | **0** (reuse) | none |
| **Prepare**, changed fingerprint or newly eligible clips | **1** (supplement for the new clips; the whole eligible set when out of date) | none |
| **Regenerate all** / **Regenerate this clip** | **1 per click** | none |
| **Approve and generate** | **0** | one render of the approved prompts |
| **Automatic Run** | **1** | only on a valid proposal |
| **Resume** | **0** (resumes the committed snapshot) | one resumed render |

An unchanged scene is never paid for twice: reuse is resolved from the stored record, and an unchanged fingerprint writes nothing.

#### Automatic: a deliberate Run

In Automatic, every Run you start makes **one fresh request** for the eligible clips, validates the answer, and only then renders in the same run. A stored proposal is never substituted for that request. A submission that never passed through the Run path carries no Automatic token and is refused with a readable error — *Automatic runs must be started from the Extender's Run button: this submission carried no Automatic token.* — instead of quietly reusing a stored proposal.

#### The two "no video generated" lines

The pass fails closed, and every failure is a distinct bounded line. Provider text is never shown.

- **Enhancement refused · no video generated** — the provider or the answer reported a refusal: an envelope refusal signal, a structured `status: "refused"`, or an allow-listed refusal phrase at the start of a plain reply. The reason shown is a closed class (`content_policy`, `safety`, `other`), never provider text.
- **Enhancement response incomplete or invalid · no video generated** — the answer was truncated (`finish_reason=length`, a reason class, not a plan state) or it was structurally invalid: missing or unknown members, a bare object, an array, a second object, surrounding prose, duplicate keys, a declared-type violation, a broken cue grammar or an infeasible guide schedule.

A refusal and an invalid answer each publish nothing, admit nothing, retry nothing and block the renderer. A configuration or transport failure keeps its own bounded error and is never rendered as either line.

#### Stale, Previous and interrupted

- **Out of date** — `Proposal out of date: <categories>. Prepare or Regenerate to refresh it.` An authored edit, a guide add/replace/remove, a guide-ownership toggle or a mode/project/workflow switch moves a current proposal out of date. A missing or unknown plan state renders as out of date, never as ready.
- **Previous proposal** — a failed or invalid result leaves the last good proposal byte-identical. It stays visible on a banner, labelled, and is **never approvable**: Approve is disabled and no approval token is offered.
- **Interrupted** — a run that stopped with committed clips and a recoverable snapshot shows **Interrupted — resume, or run again.** Without a usable snapshot it shows **Interrupted run can no longer be resumed — run again.** and Resume is disabled with that stated reason.

#### Resume

Resume is one explicit action, shown only for an interrupted plan with a recoverable snapshot. It resumes the **committed snapshot**: owner, project, mode, head revision, approval identity and generation, ordered clip ids, aligned timing, effective seeds and sampling inputs, and the committed clips' provenance.

Any mismatch, or an unreadable snapshot, refuses before sampling or spending, with zero provider requests. Resume is one-shot per admitted execution: a second Resume while one is in flight is refused, a failed Resume leaves the snapshot retryable, and a successful Resume clears it. Any authored edit, guide toggle, mode/project/workflow switch, new approval, new Run or a publication for a newer revision revokes it. A new Run always starts fresh; an ordinary Queue never resumes implicitly.

#### Copy

**Copy text** copies the shown prompt to the clipboard and does nothing else: it never writes the authored clip prompt, never touches the cache, the approval or the head. A clipboard failure is reported and Approve stays enabled.

#### Refused before spend

An FL2VA enhancement action is refused — before any credential is read, any request is built or anything is sampled — when:

- the First source is `previous_clip` (**Previous Clip**);
- **Continue Existing Video** is connected;
- a **Prompt Pack** is connected (wired or lazily connected);
- **Latent Refine** is active;
- `run_mode` is not `full_batch`.

Each message names the offending combination. A dormant Motion flag is **not** one of them: MOTION: ON is accepted on the FL2VA path. Off keeps today's behaviour for every one of these, and Ref2VA prompt enhancement still refuses MOTION: ON exactly as before.

#### Server-side configuration

The provider configuration is shared with the Ref2VA section below: the server-side `OPENAI_API_KEY`, read only when a request is actually sent; `enhancement_model` (normally the `LLMModelPicker` model output); the optional `enhancement_system_prompt`; and one fixed destination in server code. There is no FL2VA-specific endpoint, no base-URL input, and no request without a real proposal. The request never carries a file path, a credential, a generated medium or a raw provider response.

#### The two example graphs

Two ready-to-open FL2VA graphs ship under `Workflow/`:

- `Workflow/H3 FL2VA PE test 1 - review first.json` — **Review first**;
- `Workflow/H3 FL2VA PE test 2 - automatic.json` — **Automatic**.

Both open with FL2VA selected, Full Batch, Motion off and refinement off, with the `fl2va_model` socket wired through the native LoRA stack (one placeholder row), the `LLMModelPicker` model output wired to `enhancement_model`, the Final Decode / AV preview chain, and one `Note`. The two files differ only in the enhancement mode and the note text.

They ship **blank** on purpose: two clips with empty prompts, no First, no Last, no guide rows, no references, no audio, no model files of yours, no paths and no credentials. The modern guide container is present but empty (`guide_schema: 2`, `guides: []`); there are two ways to add guides:

1. in the UI with **+ Add Guide**, then set **Fixed** or **PE chooses** and the authored index — this is the user path;
2. derive a timed variant from the shipped template — the offline lanes do this in a temporary root, and the shipped graph file is never mutated.

To use one: point the loaders at your own model files, set the picker to a model you can call, fill the scene brief and one prompt per clip, optionally add First/Last and guides, then in the review-first graph use **Prepare** → review → **Approve and generate**, or in the automatic graph press **Run**.

#### Limits

- **Full Batch only.** Any other `run_mode` is refused on this path.
- **No First-from-Previous.** `first_source=previous_clip` is refused, not deferred.
- **No Continue Existing Video, no Prompt Pack, no Latent Refine** on an enabled FL2VA action.
- **No multi-clip scheduling.** Scheduling is per clip: there is no scene-level cut, transition or cross-clip beat grammar, and no free-standing cut.
- **No hybrid Ref2VA guides.** Guides exist on the FL2VA path only; there is no Ref2VA slot redesign.
- **No provider batching.** One request per action, with no batching across clips or scenes.
- **One provider path.** One fixed destination, one credential variable, no custom base URL and no new public endpoint.
- **Downgrading a modern project is unsupported.** The modern guide container does not bump the project format (`PROJECT_FORMAT_VERSION` stays 4). This build reads every legacy project, but a pre-iteration build ignores `guide_schema` and may rewrite the rows as legacy, so keep the project open in this build.
- **MOTION: ON for Ref2VA** stays refused for Ref2VA prompt enhancement, exactly as before.

---

### 🆕 Prompt enhancement — Automatic and Review first

An optional prompt-enhancement pass. When it is enabled, the Extender asks an online model for one prompt per clip instead of rendering the card text verbatim. The generated prompts are used for that render only — they are never written back into the clip cards.

Prompt enhancement is **off by default** and changes nothing until you switch it on.

The new **✦ PROMPT ENHANCEMENT** strip inside the node timeline owns the mode control, the system prompt, the read-only model indicator and the action buttons; the review text itself lives on the clip cards. The `enhancement_system_prompt` and `enhancement_model` inputs stay on the node itself so their links and workflow serialization keep working.

The strip is always mounted, collapsed to its title and the current status, and the general area above it (the scene brief and **Randomize clip seeds**) is always visible as well. In **Off** the card row keeps its existing behaviour, controls and badges; what is added is the collapsed strip, that general area, and one read-only review block per card, which stays empty and inert while nothing is proposed. The layout reserves the strip's collapsed height (33 px) and the general area, so a node kept at its old height shows a shorter card row.

#### Modes — what one Queue does

- **Off** (default) — the original rendering path with its existing behaviour: no network access, no key read, no proposal lookup, and legacy checkpoints keep their existing hard reuse.
- **Automatic** — prepares one prompt per unvalidated clip and renders the sequence in the same run with those prompts.
- **Review first** — the first Queue only prepares and shows the proposed prompts. Nothing is sampled and no video is exported. **Approve and generate** is an explicit second action that renders exactly the reviewed prompts.

Re-queuing an unchanged scene reuses the cached proposal, so no second request is paid for. A fresh proposal is requested by an explicit action — **Prepare prompts**, **Regenerate all** or **Regenerate this clip** — never by an ordinary Queue; see the prompt-regeneration section above for what each action spends.

#### Supported path

Prompt enhancement is available for **MODE: REF2VA** with **MOTION: OFF** and **run_mode = full_batch**, and with **no Prompt Pack connected**.

Everything else is refused *before* any credential is read, any request is built or anything is sampled, with a readable configuration error naming the offending combination: **MODE: FL2VA**, **MOTION: ON**, `run_mode = clip_by_clip`, or a wired Prompt Pack.

#### What is sent online

Enabling Automatic or Review first is an explicit online consent. When a new proposal is actually needed, the Extender sends to the configured online model:

- your scene brief,
- your configured enhancement system prompt,
- the model name,
- a per-clip manifest (clip ids, clip card names, clip durations and which reference slots each clip uses),
- for every picture slot a clip uses, the label of the attached image that slot conditions on (for example `Picture 1=image_1, Picture 3=image_2`),
- the reference images selected for the scene, each preceded by its own label (`image_1`, `image_2`, …).

**Reference video frames, reference audio (including audio content identifiers) and generated media are never transmitted.** The request carries no file paths and no project data. Images are sent only while an enabled mode needs a new proposal. Images are identified on the wire only by those opaque ordinal labels: no filename, path or asset identity is sent, and each clip's manifest line maps its picture slots to the labels of the images actually attached for it, so two clips that share a logical slot but use different local images are unambiguous.

#### Configuration (server-side)

- **API key** — the `OPENAI_API_KEY` environment variable on the machine running ComfyUI. It is read only at the moment a request is actually sent, so a pass that sends nothing never touches it: Off, an approval match, a stale rejection, and a Review-first Queue that reuses a cached proposal all read no key. A Review-first Queue that has to prepare a **new** proposal does send that one request and reads the key for it.
- **Model name** — the node's `enhancement_model` input, normally wired from the `LLMModelPicker` node's `model` output (or typed there directly).
- **System prompt** — the node's `enhancement_system_prompt` input, optionally wired from the Prompt Library.
- **Destination** — fixed to `https://router.requesty.ai/v1` in server code.

There is **no base-URL input**, and the picker's `base_url` output is deliberately unused: a workflow can never pair its own URL with your server credential. A missing key or a missing model string produces a readable configuration error before anything is sent.

#### Cost, caching and limits

- **One request per new proposal.** If clips become eligible later (for example a clip you un-validate), a single supplemental request covers only the newly eligible clips and keeps the existing entries.
- **No automatic retry.** A failed request is reported and nothing is re-sent; fix the cause and use the action again.
- **Cached locally** in a bounded record under `cache/prompt_enhancement/`. Reuse, approval matching and stale rejection all resolve from that record and never contact the model.
- **What the record holds:** the proposal fingerprint, the covered clips and one validated prompt per covered clip. It stores no image bytes, no credential and no raw provider response, and it does not store your brief or system prompt — only digests of them.
- **Limits:** nine picture slots per generation, up to three reference videos and up to three standalone reference audio slots, plus the existing limit of **12** mixed-media items per clip. Every non-Validated clip is checked before anything is sent or sampled; an overflow reports the existing `Clip N has M mixed references` message.
- **Returned prompts are validated locally** before they can be used: exactly one per requested clip, non-empty, at most 8000 characters, and every `<Picture N>` / `<Video N>` / `<Audio N>` tag must name a slot that clip actually uses.

#### Audio selection stays yours

Standalone audio selection and its pinned offsets are always derived from the clip cards. Generated text can never add, remove, renumber or re-time audio — a prompt naming an audio slot outside the clip's fixed selection is rejected instead of applied. Which reference-video soundtracks feed conditioning is fixed by the same slot resolution, so generated text cannot change it either.

#### Approval lifecycle (Review first)

1. **Queue** (or **Prepare prompts**) → the proposal is prepared (or reused from the local record when nothing relevant changed) and shown on the clip cards. The node stops silently: nothing is sampled, nothing is exported, and the run is not reported as an error.
2. **Approve and generate** → the proposal identity is attached to exactly one queued submission and cleared immediately afterwards. An approval is **one-shot**: an ordinary Queue never carries one and a saved graph never stores one.
3. If something the proposal depends on changes between prepare and approval — the brief, the system prompt, the model, a proposal-affecting reference or the clip set — the next Queue reports *stale* together with the changed categories and renders nothing. Prepare an updated proposal, then approve again.
4. If a queued pass stops before it returns a status — a configuration or preflight error (for example a missing key or an unsupported combination) or a Kill/Interrupt — the strip never stays on *Preparing…* or *Generating…*. An error is reported as one bounded status line, with credential-like text removed. An interrupt returns Review first to its prepared prompts when a proposal exists; otherwise the strip returns to *Queue to prepare prompts* and the notice names where the pass actually stopped: before the prompts were ready (Review first, before a proposal existed) or before the render finished (Automatic, or an approved render, where the prompts had already been applied).

#### Switching back to Off

Off never uses the network and never reads the key. Existing cached clips are reused exactly as before. A computed checkpoint that carries the enhancement marker is reused only while its recorded provenance still matches the current card text, references and applied seed; otherwise that clip alone is re-rendered from its card text and the status line says so. Clips you marked **Validated** stay locked.

Prompt quality is not measured here: treat the proposed prompts as a starting draft to review, not as a guaranteed improvement.

#### Safe deployment

**Only one of the two packs may be enabled at a time.** This fork and the original pack register the same Python node class (`MiniMaxH3Extender`) and the same frontend extension name (`MiniMaxH3.Extender`). With both folders enabled, ComfyUI keeps only one node mapping and refuses the duplicate frontend extension, so one pack's JavaScript can run against the other pack's Python — the prompt-enhancement strip then goes missing or does not match the server contract.

Safe switchover:

1. Move the original pack **out of** ComfyUI's `custom_nodes` directory (for example into a backup folder next to, not inside, `custom_nodes`) before enabling this fork — or do the reverse when rolling back.
2. Keep the moved folder as a backup. It is unmodified upstream source; the original license and third-party notices stay intact there.
3. Enable only the fork's folder. To roll back, move this fork out of the tree first and move the original back in.

Do not run both folders at once, and do not install this fork over a working pack in place. No new third-party dependency is added and no ComfyUI core file is modified.

---

### 🚀 New: v3.0.5 — Latent Refine / Upscale

A new optional **Latent Refine / Upscale** mode is now available, inspired by the latent refine work introduced in **PR #83**.

When enabled, each clip is generated normally, then its latent is upscaled and passed through a second H3 refine pass before continuing through the Extender’s existing cache, Motion Context, preview and export pipeline.

There is no separate draft/refine workflow: the refined result becomes the clip’s final result directly.

Refine settings include:
- **Scale Factor**
- **Refine Steps**
- **Refine Denoise**
- automatic display of the resulting final video resolution

The same H3 model is reused for both passes, and the required latent upscaler model is downloaded automatically on first use.

---

## 🆕 v2.9.0 — Continue an Existing Video

MiniMax H3 Extender can now continue from an existing video.

- Connect a video to the new optional `continue_existing_video` input.
- The source becomes a locked **Clip 0** and is automatically included at the beginning of the preview and final export.
- Clip 0 can be resized directly from its card using **Original**, **Auto / MP**, or **Manual** working resolution.
- The source video is normalized to the Extender working format without modifying the original file.
- The final frames of Clip 0 are used as the visual context for the first generated clip.
- **Choose Ref** lets you pick any frame from the source video and use it as a normal `<Picture N>` reference, useful for preserving character identity when the end of the source video does not show the subject clearly.
- Existing Motion Context behavior between generated clips remains unchanged.

This makes it possible to take an existing video and continue building it directly inside the Extender.

---

## 🆕 v2.8.0 — Optional individual Full Batch clip export

Full Batch can now optionally save each final clip as a separate video file using the new **Save Individual Clips** option in **Final Decode / Preview**.

The option is disabled by default, so the existing Full Batch workflow remains unchanged unless explicitly enabled.

When enabled, individual clips are exported only after all normal processing is complete. They use the same final video segments as the assembled output, including seam correction, per-clip color adjustments and FL2VA visible-frame trimming/handoffs.

Audio is captured during the same final PCM assembly pass used for the complete video, so no additional audio reconstruction pass is required.

No additional sampling or VideoVAE decode is introduced. Individual video streams are reused with stream-copy and saved in a dedicated folder beside the final assembled video.

Supported in:
- Ref2VA Motion ON
- Ref2VA Motion OFF
- FL2VA

---

## 🆕 v2.7.7 — Full Batch Autosave

- Optional automatic `.ext` project save after a successful **Full Batch**
- Supports **Ref2VA Motion ON/OFF** and **FL2VA**
- Preserves the **actual generation seed** and project settings
- Clip-by-Clip behavior remains unchanged

---

### 🆕 v2.7.5 — New Project button

Added a new **New Project** button to quickly start from a completely clean state.

It clears all current project data and cached references, removes prompts, resets the timeline to a single empty clip, and wipes previous computed/validated state — while keeping all global node settings unchanged.

Useful when switching to a completely different project and helps prevent old references or cached project data from carrying over into the next generation.

---

### 🆕 Motion Context OFF

Ref2VA now includes a **Motion Context ON/OFF** option.

With **Motion Context OFF**, clips are fully independent from each other. This means you can **insert, rerender, or invalidate any clip without invalidating the clips before or after it**, making random-access editing much more flexible.

The trade-off is that there is **no continuity between clips**: each clip is generated as a separate shot, so characters, framing, camera position, motion, and scene composition are not automatically carried over from one clip to the next.

Use **Motion Context ON** when you want continuous multi-clip motion and seamless progression, and **Motion Context OFF** when you prefer independent shots and easier editing.

---

### 🆕 Per-Clip Local References

Ref2VA clips can now use their own **local Picture, Video and Audio references** in addition to the existing global references.

Each clip gets a compact **Refs** panel where local references can be added, removed and previewed without cluttering the main card UI.

Local references use the normal H3 slot numbering and share the same limits as global references:

- up to **9 Pictures**
- up to **3 Videos**
- up to **3 Audio references**

Global references remain global exactly as before. Local references simply use the next available slots for that clip.

If a slot is already used locally, the matching global slot is automatically reserved to avoid conflicts. References coming from a Ref Pack are also handled safely without remapping or blocking generation.

Local Pictures can be edited with the same image editor as global references, and local Video/Audio references include compact preview players directly inside the Refs panel.

All local references are fully included in **Project Save/Load**, so they are restored automatically with the project.

---

### 🆕 Full Batch: Interrupt, Save & Resume

Full Batch workflows are now much safer and easier to manage.

You can interrupt a long Full Batch, keep the clips that are already computed, save the project, close ComfyUI, reload it later, and resume from where you stopped without losing completed work.

This also works with project Save/Load, so long generations can now be split across multiple sessions instead of needing to finish in one run.

Available for both **Ref2VA** and **FL2VA**.

---

## 🆕 News — Dynamic FL2VA Guides & Native VIDEO Output

### 🎯 Dynamic Image Guides for FL2VA
FL2VA clips can now use up to **3 independent image guides**, each placed at an exact `frame_idx`.

This is based on ComfyUI's native **MiniMaxH3AddGuide** support introduced in PR [#15439](https://github.com/Comfy-Org/ComfyUI/pull/15439).

You can now build a real visual timeline inside a single generation:

`First → Guide 1 → Guide 2 → Guide 3 → Last`

MiniMax H3 automatically generates the transitions between these visual anchors, opening the door to controlled transformations, pose changes, camera evolution, action staging and much more.

### 🎬 Native VIDEO Output
The **Final Decode / Preview** node now exposes a native ComfyUI `VIDEO` output.

This makes it possible to connect the final result directly to compatible video nodes such as upscalers, post-processing pipelines and video encoders, without having to reload the generated MP4 manually.

---

## 🚀 MiniMax H3 Extender 2.0.0

Version **2.0.0** is now available!

This release introduces **FL2VA support**

It also includes major **speed and memory optimizations**, with reduced RAM/VRAM usage, faster continuity handling, smoother preview behavior, and improved performance on longer projects.

Project save/load, preview restoration, clip continuity, and overall stability have also been improved.

**MiniMax H3 Extender 2.0.0** is now the new base for the project.

Thanks to everyone testing, reporting issues, and helping improve the extension ❤️

---

## 🎛️ New — Per-Clip LoRAs

Each clip card can now use its own LoRA.

- choose a LoRA directly inside the clip card
- set its strength per clip
- add multiple LoRAs to the same clip
- LoRA rows grow automatically as needed
- remove a LoRA and the list compacts automatically
- clips without LoRAs continue to use the incoming model unchanged
- global LoRAs applied before the Extender still work as before
- per-clip LoRA choices are saved with the project

This makes it possible to change style, motion or behavior from one clip to another while keeping the Extender’s normal continuity workflow.

---
## 🎬 New — Video & Audio References for MiniMax H3

The Extender now supports **MiniMax H3 video references** directly inside the workflow.

You can now use external video frames as `<Video N>` references, combine them with image references, and optionally attach the matching video audio for motion, timing, camera behavior and lip-sync guidance.

### What’s new

- up to **3 video references**
- up to **3 matching video-audio references**
- up to **3 standalone audio references**
- `<Video 1>`, `<Video 2>`, `<Video 3>` support in prompts
- stable logical video slots with no automatic remapping
- dynamic AV inputs in the node UI
- optional paired `ref_video_audio_N` inputs
- long standalone audio references are automatically sliced along the clip timeline
- video soundtracks are cropped to the effective reference-video duration
- reference-video inputs are automatically aligned to H3’s required `17k+5` frame structure
- external Prompt Pack and Reference Pack sockets remain at the bottom of the node

### Automatic FPS correction

MiniMax H3 expects reference-video frames at **24 fps**, but real source videos can be 23.976, 25, 30, 45, 50, 60 fps, etc.

The Extender now accepts the original source FPS through:

- `ref_video_fps_1`
- `ref_video_fps_2`
- `ref_video_fps_3`

The reference-video frame batch is then automatically **resampled to 24 fps while preserving the original duration** before it is sent to H3.

This fixes cases where the end of a reference video appeared to be missing because a non-24-fps image batch was previously interpreted as if it were already 24 fps.

Typical workflow:

~~~text
Load Video
   ↓
Get Video Components
   ├── images → ref_video_1
   ├── fps    → ref_video_fps_1
   └── audio  → ref_video_audio_1
~~~

### Character replacement

Video references can be combined with image references for workflows such as:

- character replacement
- motion transfer
- pose and body-performance transfer
- camera-motion transfer
- timing preservation
- lip-sync guidance from the original video audio

For example:

- `<Picture 1>` defines the new character identity
- `<Video 1>` provides the original performance, timing and camera behavior
- `ref_video_audio_1` provides the matching audio reference

This keeps the Extender’s existing internal image-reference system fully intact while adding proper H3 Ref2VA video/audio support.


**Added support for an external prompt pack through the new MiniMax H3 Prompt Pack Bridge node.**

## Reference Pack Bridge

A new node **MiniMax H3 Reference Pack Bridge** has been added.

This allows external ComfyUI `IMAGE` outputs to be injected directly into the Extender’s existing internal reference slots, while keeping the current internal reference system fully intact.

You can now mix both approaches in the same workflow:

- internal references loaded with the Extender
- external references coming from `Load Image`, crop/resize nodes, video frames, Kontext-style preprocessing, or any other `IMAGE` source
- each external input maps directly to its matching `<Picture N>` slot
- empty external slots leave the existing internal reference untouched
- reference indices are never compacted or remapped
- once imported, the external image becomes a normal internal reference with thumbnail, project persistence and Save/Load compatibility
- disconnecting the external input does not remove the imported internal reference
- unchanged external images are not rewritten on every run

The Bridge is optional and does not replace the current reference workflow. It simply adds a flexible external entry point for advanced ComfyUI pipelines.

### 🎬 Save Preview

The **Final Decode / Preview** node now includes a dedicated **Save Preview** button.

It saves the currently assembled Extender preview exactly as shown, including:

- seam handling
- assembled audio
- per-clip color corrections
- ComfyUI workflow metadata
- ComfyUI prompt metadata

The saved MP4 can be dragged back into ComfyUI to restore the workflow.

### 🎨 Real-Time Per-Clip Color Editor

Each generated clip now has its own **color editor**, accessible directly from the clip card with the `🎨` button.

You can adjust:

- Saturation
- Contrast
- Brightness

The editor provides a **live looping preview around the selected clip**, including a short part of the previous and next clips, making it much easier to visually match colors between continuations.

Corrections are:

- stored independently for every clip
- editable again at any time
- non-destructive
- preserved in `.ext` Save/Load projects
- automatically included in Preview, Full Batch and Save Preview

Color correction is applied only to the decoded video and **does not modify Motion Context, latent data or clip validation**.

A small `✓` next to the palette indicates that a clip has an active color correction.

### ⚡ Full Batch Integration

Full Batch correctly preserves and applies all previously configured clip corrections during final assembly.

You can therefore:

1. Generate several clips
2. Color-correct individual clips
3. Continue generating additional clips
4. Run Full Batch
5. Obtain the complete sequence with all previous adjustments preserved

### 💾 Save / Load Project

Per-clip color adjustments are stored inside `.ext` projects.

Loading a project restores the clip settings and color correction state, allowing you to continue exactly where you stopped.

- **Internal reference manager**

  - Add thumb editor.
  - Up to 9 image references can now be loaded directly inside the Extender.
  - No external `Load Image` nodes are required anymore.
  - References are shown as thumbnails directly in the node.
  - Reference slots stay fixed, so prompt numbering remains stable.
  - Double-click a thumbnail to view it larger.

- **Portable `.ext` projects**
  - `Save Project` now embeds the actual reference images inside the project archive.
  - `Load Project` restores prompts, refs, validation state, cache, preview and resolution settings.
  - A saved project can therefore be reopened on another machine without needing the original image files.

- **Named clip cards**
  - Each clip card can now have its own optional name, making long sequences much easier to organize.

- **Improved audio joins** (work in progress)
  - Audio is now rebuilt from PCM and encoded only once at the end instead of concatenating separate AAC streams.
  - Additional gain matching, declicking and smooth entry ramps reduce audible bumps between clips.

---

https://github.com/user-attachments/assets/a18cc6a5-2340-474e-9d3b-b784cd41584a

<img width="987" height="922" alt="Capture d&#39;écran 2026-08-31 010245" src="https://github.com/user-attachments/assets/62cf39ce-5ec4-4a69-b472-3fbafa18cb81" />


<img width="1836" height="945" alt="Capture d&#39;écran 2026-08-29 141350" src="https://github.com/user-attachments/assets/490497ef-93a0-4442-89be-fc5589491c2f" />


<img width="2307" height="1028" alt="image" src="https://github.com/user-attachments/assets/c1126ae8-2d4b-416c-a8c2-b839cd4c6b15" />


<img width="2376" height="1163" alt="Capture d&#39;écran 2026-08-20 062155" src="https://github.com/user-attachments/assets/072885ca-8faa-4d58-b525-4b12d57fe75c" />


<img width="1860" height="691" alt="image" src="https://github.com/user-attachments/assets/9f2354a4-d8b7-485d-904f-76481e8fba15" />


<img width="2048" height="1103" alt="image" src="https://github.com/user-attachments/assets/f67ba34a-5b8a-4d3b-9c18-d6314db2c873" />


<img width="2091" height="948" alt="image" src="https://github.com/user-attachments/assets/905dcd01-09f8-4dfe-9d20-2f949637f938" />


<img width="2557" height="1212" alt="Capture d&#39;écran 2026-08-15 083401" src="https://github.com/user-attachments/assets/99ca1fc4-d8b9-4662-a869-1fa06e5e58e1" />

## Keeping References Consistent Across Clips

When using image references, it is strongly recommended to place a `subject_definitions` block at the **beginning of every clip prompt**.

This helps MiniMax H3 keep the same subjects, identities, clothing, visual roles and even the environment associated with a reference image from one clip to the next.

### Example

> **subject_definitions:**  
> `<Picture 1>` is the reference image defining the exact visual appearance, identity, face, hairstyle, body proportions, clothing, accessories, and overall look of `<Subject 1>`, as well as the established environment and visual context of the scene.  
> `<Picture 2>` is the reference image defining the exact visual appearance, identity, face, hairstyle, body proportions, clothing, accessories, and overall look of `<Subject 2>`.  
> `<Subject 1>` is the exact same woman shown in `<Picture 1>`.  
> `<Subject 2>` is her friend, the exact same woman shown in `<Picture 2>`.  
> `<Subject 3>` is the same street environment and scene context established in `<Picture 1>`.

Place this `subject_definitions` block at the **very beginning of every clip prompt**.

The important point is that a reference image does not have to represent only a character.

A reference can also define the **environment, location or visual context** of the sequence.

In the example above:

- `<Picture 1>` defines the appearance of `<Subject 1>`
- `<Picture 2>` defines the appearance of `<Subject 2>`
- `<Picture 1>` also defines the street environment used as `<Subject 3>`

So the same reference image can be used both to preserve a character **and** to preserve the environment established by that image.

Repeating these definitions at the beginning of each clip prompt helps MiniMax H3 maintain the intended reference roles throughout the entire sequence.

---

## Features

- Multi-clip MiniMax H3 generation
- Continuous Motion Context between clips
- Video and audio latent continuity
- Disk-based latent cache
- Clip-by-clip generation workflow
- Full batch generation mode
- Per-clip prompt
- Optional online prompt enhancement (Automatic or Review first)
- FL2VA prompt enhancement with timed image guides (Automatic or Review first)
- Immediate prompt regeneration (Prepare, Regenerate, Approve) with per-clip review
- Per-clip seed
- Seed modes:
  - Randomize
  - Fixed
  - Increment
  - Decrement
- Per-clip duration
- Clip validation system
- Dynamic image reference inputs
- Up to **9 image references**
- Optional **audio reference**
- Shared references automatically applied to all clips
- Native MiniMax H3 Ref2VA conditioning
- Native ComfyUI sampling progress
- Final video preview
- Final video + audio export
- Seam correction between generated clips
- Audio seam correction / declick
- H.264, H.265 / HEVC and FFV1 export
- Persistent disk cache allowing generation to be resumed

---
# Clip Validation

Each clip has a **Validated** checkbox.

The validation system allows you to progressively build a long sequence without regenerating clips that have already been accepted.

When a clip is validated:

- its generated latent remains stored in the disk cache;
- the clip is locked and reused directly;
- it becomes the Motion Context source for the next clip;
- it will not be sampled again while it remains valid.

A typical workflow is:

    Clip 1 → Generate
    Clip 1 → Validate

    Clip 2 → Generate
    Clip 2 → Retry if needed
    Clip 2 → Validate

    Clip 3 → Generate
    Clip 3 → Retry if needed
    Clip 3 → Validate

This makes it possible to build a sequence one clip at a time while preserving all previously accepted generations.

Validation always forms a continuous chain from the beginning of the sequence.

For example:

    Clip 1 ✅
    Clip 2 ✅
    Clip 3 ⬜
    Clip 4 ⬜

If an earlier clip is unvalidated, every clip after it is automatically unvalidated as well, because each continuation depends on the previous generated clip.

Changing a generation parameter also invalidates the sequence when necessary. This includes changes to:

- prompt
- seed
- duration
- model
- sampling settings
- image references
- audio reference
- Motion Context settings

The affected clip and all dependent clips after it must then be regenerated.

In **clip_by_clip** mode, the Extender works on the first unvalidated clip in the sequence.

The intended workflow is therefore:

    Generate → Preview → Retry if needed → Validate → Continue

This allows long MiniMax H3 sequences to be created progressively without repeatedly regenerating clips that are already approved.

---

# Installation

## ComfyUI Manager

Search for:

    MiniMax H3 Extender

and install it directly from ComfyUI Manager.

## Manual Installation

Open a terminal in:

    ComfyUI/custom_nodes/

Then run:

    git clone https://github.com/tritant/ComfyUI_MiniMax_H3_Extender.git

Restart ComfyUI after installation.

### ℹ️ About the old Disk Join nodes

The old low-level **Motion Context Disk Join** workflow is now considered **deprecated** and is no longer actively maintained.

New workflows should use the main **MiniMax H3 Extender** node, which now handles cache management, references, trimming, validation, preview, seam correction, project Save/Load, color correction and final assembly internally.

---

Thanks again to everyone testing the node and reporting edge cases.

The Extender is becoming much more comfortable to use for long H3 sequences.
