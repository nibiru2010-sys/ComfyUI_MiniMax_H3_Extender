# Extender input classification — prompt-only pass (CA-02, E1)

Read-only classification of all 48 named `MiniMaxH3Extender` inputs at `6e1c77085bf4879d10abebebcb8a32542f5313a9`, answering which inputs a proposal-only pass must resolve, which are render-only, and whether any prompt dependency is reachable only through a render-side node.

Classes: **prompt-dep** = the proposal (scope gate, slot facts, fingerprint, request body) reads it; **render-only** = only sampling/decoding/export/segment writing reads it; **both** = read by both.

## Classification

| Input | Type | Class | Evidence | Note |
|---|---|---|---|---|
| `enhancement_mode` | widget | prompt-dep | `extender.py:6193-6199`, `7001`, `5644` | selects the whole enabled branch |
| `scene_brief` | widget | prompt-dep | `extender.py:6200-6207`, `5656` | in fingerprint and request text |
| `enhancement_system_prompt` | widget | prompt-dep | `extender.py:6208-6215`, `5657` | request system prompt |
| `enhancement_model` | widget | prompt-dep | `extender.py:6216-6222`, `5658`, `5380` | fingerprint input and provider-config check |
| `enhancement_refresh` | widget | prompt-dep | `extender.py:6223-6231`, `5659` | fingerprint component (kept load-compatible, made inert) |
| `enhancement_approval` | widget | prompt-dep | `extender.py:6232-6238`, `5666-5678` | a matching approval switches the pass to render |
| `run_mode` | widget | both | `extender.py:5971`, gate `5207-5209` | gate requires exactly `full_batch` |
| `generation_mode` | widget | both | `extender.py:6029`, gate `5203-5204` | must be `ref2va` |
| `motion_context` | widget | both | `extender.py:6035`, gate `5205-5206` | must be off |
| `clips_json` | widget | both | `extender.py:5993-5999` → `3039-3116`, `6985-6992` | clip ids, names, durations, card prompts, local refs, validated flags |
| `refs_json` | widget | both | `extender.py:6019-6025`, `5824-5826` | picture descriptors only |
| `ref_audio`, `ref_audio_1..3` | AUDIO | both (presence only) | `extender.py:5841-5847`, `2150-2198` | no waveform, shape or sample-rate read prompt-side |
| `ref_video_1..3` | IMAGE | both (content) | `extender.py:5849`, `5278` → `ref2va_independent.py:892-941` | slot numbers from presence; identity from a hash of frames 0, mid, last |
| `ref_pack` | REF_PACK | both (content) | `extender.py:5823-5830` → `1510` → `1541` → `1429-1452` | decodes images and writes PNGs into the ref store (pre-existing prepare behaviour) |
| `prompt_pack` | PROMPT_PACK | both (presence) | `extender.py:6993`, `7011`, gate `5210-5211` | a connected pack must stay visible so the gate can refuse |
| `model`, `fl2va_model` | MODEL | render-only | `extender.py:5962-5968`, `6062-6069`, lazy `6276-6284` | already lazy; never dereferenced prompt-side |
| `clip`, `vae`, `audio_vae` | CLIP/VAE | render-only | `extender.py:7024-7026`, `7077-7079` | dereferenced only in `render_inputs` at `5923-5935` |
| `sigmas` | SIGMAS | render-only | `extender.py:6977-6978`, `7045` | sigmas construction only |
| `ref_video_fps_1..3` | FLOAT | render-only | `extender.py:6106-6161`, `7348` | never read in the prompt path |
| `ref_video_audio_1..3` | AUDIO | render-only | `extender.py:5851-5853`, `5866`, `5888` | only feeds `assignment.soundtrack_slots`, unused by slot facts |
| `continue_existing_video` | VIDEO | render-only | `extender.py:6979-6984` → `535-577` | ffprobe + media-store copy happen before the dispatch, so it must be made lazy to be skipped |

All remaining inputs are plain render widgets (`width`, `height`, `ref_image_size`, `steps`, `sampler_name`, `scheduler`, `denoise`, `context_length`, `audio_context_length`, `resolution_mode`, `megapixels`, `refine_*`); they need no upstream node and are harmless to resolve.

## Stop condition (asked by the mechanism challenge)

**No.** No prompt-side fact is reachable only through a render-side node. Video identities come from the user-wired IMAGE socket and picture identities from `refs_json` descriptors; the ref pack comes from its own socket. The cost that does exist is content decoding that the prepare path already performs today: three frames per reference video are hashed, and a connected ref pack writes its PNGs.

## Consequences for `check_lazy_status`

Today only `model` and `fl2va_model` are lazy (`extender.py:5965`, `6066`). A prompt-only pass should request **none** of: `model`, `fl2va_model`, `clip`, `vae`, `audio_vae`, `sigmas`, `ref_video_fps_1..3`, `ref_video_audio_1..3`, `continue_existing_video` — which requires adding `"lazy": True` to the eleven inputs that do not have it. That is a **normal-Queue regression surface**: in every non-action run the hook must request all of them exactly as today's non-lazy resolution would, or a render would arrive with absent inputs. Conversely `ref_pack`, `ref_video_1..3`, `ref_audio*` and `prompt_pack` must **not** be skipped, because skipping a lazy socket delivers "absent", which would silently drop presence, slot facts, the fingerprint component or the prompt-pack refusal.

## Existing side effects of a prepare pass (unchanged by this work)

The proposal record write (`prompt_enhancement.py:706-738`), the cache-root `mkdir` (`motion_context_disk.py:523-525`), ref-store PNGs for a connected `ref_pack`, and the media-store copy for a connected `continue_existing_video`. No sampling, decode, export or segment write occurs on the prepare path; the renderer is reached only for a render decision (`extender.py:5923-5935`) and every output is blocked otherwise (`5950`).
