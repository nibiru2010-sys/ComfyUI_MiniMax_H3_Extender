# Installed-host composition record — CA-02 (AC1 host-composition case)

- Recorded: 2026-11-28T17:17:44Z
- Worktree commit: `254f15492214b445d7e2b68d099d2ae261c7e73f` (clean outside the evidence files this step adds)
- Host: pinned ComfyUI **0.46.3**
- Environment form: in-process (pinned host scheduler/API imported; no port, no server process)
- Scratch root: <agent-scratch> (disposed after the run)
- Raw data: `host-composition-record.json` (this table is generated from it); the driver reproduces both files.

## Dependency set

Any change to a member below invalidates this record until it is re-run (the approved spec's Live evidence declaration).

| Member | Revision (sha256) |
|---|---|
| `__init__.py` | `861be3fa4267b556d80054af9ca416ee2dcae4630ef59bcfa075cb6e40ee552f` |
| `h3_prompt_sink.py` | `38521a11a1994daeb855b7d1f0761c40b69063e6b5ad339f1da10543b0703683` |
| `extender.py` | `d2100fa735fd4be947b7186beb5a6d8672a9dc2529de6f1b1a9057418805f51e` |
| `prompt_enhancement.py` | `f247fad73bf3413b432deab83c1e98b1dd76c523c2692ed6bca17132c7e4c40f` |
| `ref2va_independent.py` | `ca4d0576241757b3807939adad750f8ac3b5c21fc690a74d7d4996277796853a` |
| `web/extender.js` | `19cc4c72c55dbbcbb9a204ddbd0fd35b28f1040ec4635b3cdf10bc968d1a5455` |
| host `execution.py` | `dbf6cd0aa5e86720a230311ebbd07a55ad89f34b655744c490a16c9922e911e7` |
| host `server.py` | `52618f91c663dc6524a028162212e0434fc9239618ddc0efbf7c605027081c8c` |
| host `main.py` | `c5f62e0f6a5a792b25dd5a812e326eed9289ce748a7de970dd47547a820a4fe0` |
| host `folder_paths.py` | `045a2ea987c0c7bcb0e47cbc46826ee34e82179562c85123f35ea3ff1c3e7ac4` |
| host `comfyui_version.py` | `da9a8a197cc82a301d87fc0298d27fba1c0c2dc11c8a2ba5c93eee89bc87d273` |
| host `comfy/cli_args.py` | `367877b3a1be836c0259b1a50a2b75dd2924dcaba398689e7c443194f10e7926` |
| host `comfy_execution/caching.py` | `f71d43f6196330e73674e13795a9d392a95750ad55be2c9d96cf54355794b862` |
| host `comfy_execution/graph.py` | `c69b985defb75cd736f217f9473a8da2427ce4eefe725f83059953abaa599b96` |
| host `comfy_execution/graph_utils.py` | `be44a89007f99e4c90308f1e5f9063fa44497eec08d7cd1bb528fc35d7c727ac` |
| host `comfy_execution/progress.py` | `ca0aaa4464e903212fd8379c080b5ddcfda0740401b384a289d54563e7cf5ded` |
| host `nodes.py` | `8e2963260314f6b4da4cf1ebe94c5cf00d0617d4844fa8f96cc2eeda224c0700` |

- Pack copy loaded by the probe: 139 files, byte-identical to the worktree: True, manifest sha256 `41b307ce620f98c2cabb25f5cec2381d58e4b022f6b01ba40eeafe8cef92643b`.
- Re-confirmed, not re-invented: `reports/host-probe.json (admission/laziness/UI/cache discipline)`, `reports/host-probe-cache-default.json`, `reports/host-probe-cache-classic.json`, `reports/input-classification.md (forbidden/positive groups)`.

## Synthetic installed-host graph

client-shaped API copy: real MiniMaxH3Extender + real MiniMaxH3PromptSink as the sole partial target (status output index 3) + synthetic recording sources and hostile recording render stand-ins.

- `scene_brief` / `enhancement_system_prompt` / `enhancement_model`: synthetic, authored in this record (never user content).
- `ref_video_1..3`: 3x8x8x3 float tensor, fixed values.
- `ref_pack`: one 8x8x3 float tensor in slot 1.
- `ref_audio_1`: 1x1x160 sample synthetic waveform at 16 kHz.
- `continue_existing_video`: one 64x64 1s synthetic clip created with ffmpeg in scratch.
- every stand-in takes a tag widget; every leg bumps every tag, so a cache hit can never be mistaken for 'not requested'.

## Assertions

| Case | Claim | Result | Raw evidence |
|---|---|---|---|
| `a` | the sink is the sole admitted target and the Extender's `ui` payload arrives | **PASS** | `assertions.a_sink_admitted_and_ui_delivered` |
| `b` | targeting the non-output Extender is rejected `prompt_no_outputs` | **PASS** | `assertions.b_non_output_target_rejected` |
| `c` | the unrelated output and the downstream chain do not execute | **PASS** | `assertions.c_unrelated_and_downstream_outputs_did_not_run` |
| `d` | every render-only stand-in stays unexecuted although every tag was bumped | **PASS** | `assertions.d_render_only_standins_unexecuted_with_bumped_tags` |
| `e` | the reference-video and ref-pack positive controls execute in the same run | **PASS** | `assertions.e_positive_controls_executed` |
| `f` | the Extender's own output is the blocked result (no sampler/decode/export) | **PASS** | `assertions.f_extender_output_is_the_blocked_result` |
| `g` | an identical repeat is a silent cache hit (nothing runs, no `ui`) | **PASS** | `assertions.g_identical_repeat_is_a_silent_cache_hit` |
| `h` | exactly one provider request in the in-process transport leg, with the credential absent from payloads/records | **PASS** | `assertions.h_one_provider_request` |
| `i` | the G′ cache cost in both cache modes | **PASS with deviation** | `assertions.i_g_prime_cache_cost` |

`all_pass`: **True**; the one recorded deviation is D-1 below.

## Forbidden and positive sets (from `reports/input-classification.md`)

The groups below are parsed from the classification table, not restated as prose.

| Input | Class | Stand-in node | Normal baseline | Prompt-only pass |
|---|---|---|---|---|
| `ref_audio_1` | both (presence only) | `PE_SyntheticRefAudio` | ran | RAN |
| `ref_audio_2` | both (presence only) | `PE_SyntheticRefAudio2` | not run | not run |
| `ref_audio_3` | both (presence only) | `PE_SyntheticRefAudio3` | not run | not run |
| `ref_video_1` | both (content) | `PE_SyntheticRefVideo` | ran | RAN |
| `ref_video_2` | both (content) | `PE_SyntheticRefVideo2` | ran | RAN |
| `ref_video_3` | both (content) | `PE_SyntheticRefVideo3` | ran | RAN |
| `ref_pack` | both (content) | `PE_SyntheticRefPack` | ran | RAN |
| `model` | render-only | `PE_StandinCheckpoint`, `PE_StandinLoraStack` | ran | not run |
| `clip` | render-only | `PE_StandinTextEncoder` | ran | not run |
| `vae` | render-only | `PE_StandinVae` | ran | not run |
| `audio_vae` | render-only | `PE_StandinAudioVae` | ran | not run |
| `sigmas` | render-only | `PE_StandinSigmas` | ran | not run |
| `ref_video_fps_1` | render-only | `PE_StandinFps1` | ran | not run |
| `ref_video_fps_2` | render-only | `PE_StandinFps2` | ran | not run |
| `ref_video_fps_3` | render-only | `PE_StandinFps3` | ran | not run |
| `ref_video_audio_1` | render-only | `PE_StandinRefAudio1` | ran | not run |
| `ref_video_audio_2` | render-only | `PE_StandinRefAudio2` | ran | not run |
| `ref_video_audio_3` | render-only | `PE_StandinRefAudio3` | ran | not run |
| `continue_existing_video` | render-only | `PE_StandinContinueVideo` | ran | not run |

## Legs

| Leg | Targets | Success | Stand-ins executed | `ui` nodes | Enhancement status |
|---|---|---|---|---|---|
| A: normal queue baseline (no sink, empty carrier) | None | True | PE_StandinAudioVae, PE_StandinCheckpoint, PE_StandinContinueVideo, PE_StandinFps1, PE_StandinFps2, PE_StandinFps3, PE_StandinLoraStack, PE_StandinRefAudio1, PE_StandinRefAudio2, PE_StandinRefAudio3, PE_StandinSigmas, PE_StandinTextEncoder, PE_StandinVae, PE_SyntheticRefAudio, PE_SyntheticRefPack, PE_SyntheticRefVideo, PE_SyntheticRefVideo2, PE_SyntheticRefVideo3, PE_UnrelatedOutput | 12 | ready |
| B: partial targets=[sink], prepare, every dependency tag bumped | ['17'] | True | PE_SyntheticRefAudio, PE_SyntheticRefPack, PE_SyntheticRefVideo, PE_SyntheticRefVideo2, PE_SyntheticRefVideo3 | 12 | ready |
| C: verbatim repeat of B (same nonce, same tags) | ['17'] | True | — | — |  |
| D: partial, new nonce, every tag bumped again | ['17'] | True | PE_SyntheticRefAudio, PE_SyntheticRefPack, PE_SyntheticRefVideo, PE_SyntheticRefVideo2, PE_SyntheticRefVideo3 | 12 | ready |
| E: partial target = the non-output Extender | ['12'] | None | — | — |  |
| F: partial targets=[sink], regenerate all, in-process transport | ['17'] | True | PE_SyntheticRefAudio, PE_SyntheticRefPack, PE_SyntheticRefVideo, PE_SyntheticRefVideo2, PE_SyntheticRefVideo3 | 12 | ready |

## G′ cache cost

| Cache mode | Leg | Cached nodes | Stand-ins executed | Outcome |
|---|---|---|---|---|
| default_ram_pressure | G'1 default_ram_pressure: normal baseline | — | PE_StandinAudioVae, PE_StandinCheckpoint, PE_StandinContinueVideo, PE_StandinFps1, PE_StandinFps2, PE_StandinFps3, PE_StandinLoraStack, PE_StandinRefAudio1, PE_StandinRefAudio2, PE_StandinRefAudio3, PE_StandinSigmas, PE_StandinTextEncoder, PE_StandinVae, PE_SyntheticRefAudio, PE_SyntheticRefPack, PE_SyntheticRefVideo, PE_SyntheticRefVideo2, PE_SyntheticRefVideo3, PE_UnrelatedOutput | ready |
| default_ram_pressure | G'2 default_ram_pressure: identical normal queue | 1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 18, 19, 20, 21, 22, 23, 24, 26, 12, 13, 14, 15, 16 | — | — |
| default_ram_pressure | G'3 default_ram_pressure: partial prepare | 1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 18, 19, 20, 21, 22, 23, 24, 26, 16 | — | ready |
| default_ram_pressure | G'4 default_ram_pressure: identical normal after partial | 1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 18, 19, 20, 21, 22, 23, 24, 26, 12, 13, 14, 15, 16 | — | — |
| default_ram_pressure | outcome | Extender re-ran: False; upstream cached: True; downstream evicted: False; documented cost: False | | |
| cache_classic | G'1 cache_classic: normal baseline | — | PE_StandinAudioVae, PE_StandinCheckpoint, PE_StandinContinueVideo, PE_StandinFps1, PE_StandinFps2, PE_StandinFps3, PE_StandinLoraStack, PE_StandinRefAudio1, PE_StandinRefAudio2, PE_StandinRefAudio3, PE_StandinSigmas, PE_StandinTextEncoder, PE_StandinVae, PE_SyntheticRefAudio, PE_SyntheticRefPack, PE_SyntheticRefVideo, PE_SyntheticRefVideo2, PE_SyntheticRefVideo3, PE_UnrelatedOutput | ready |
| cache_classic | G'2 cache_classic: identical normal queue | 1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 18, 19, 20, 21, 22, 23, 24, 26, 12, 13, 14, 15, 16 | — | — |
| cache_classic | G'3 cache_classic: partial prepare | 1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 18, 19, 20, 21, 22, 23, 24, 26, 16 | — | ready |
| cache_classic | G'4 cache_classic: identical normal after partial | 1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 18, 19, 20, 21, 22, 23, 24, 26, 16 | — | ready |
| cache_classic | outcome | Extender re-ran: True; upstream cached: True; downstream evicted: True; documented cost: True | | |

## One-request leg and credential boundary

- Transport calls: 1; fixed destination `https://router.requesty.ai/v1/chat/completions`; socket guard tripped: False.
- Proposal identity before `7013b4c9937138d858924373274a749a31acc057cd5600de811cc1276eda6821` → after `2db7eff84dd5929a09b21013bc4ee45a41f208c829cd6371dee382c29571ac96` (changed: True).
- Credential scan: {"authorization_header_present": true, "cache_files_containing_credential": [], "execution_error_json_contains_credential": false, "fake_key_value_never_written_to_the_record": true, "request_body_contains_credential": false, "scanned_cache_file_count": 4, "ui_state_contains_credential": false}.
- The fake credential is generated by the driver, exists only in the driver's own process environment for that leg, and its value is never written to this record.

## Deviation

### D-1 — default-cache G-prime does not reproduce the earlier probe receipt

- Observed: with the pinned host's default RAM-pressure cache, the identical normal queue after a prompt-only pass is served from the retained earlier entry: the Extender does not re-execute.
- Reproduced in: --cache-classic (the Extender and its downstream chain re-execute; the upstream dependencies stay cached).
- Mechanism: comfy_execution/caching.py: RAMPressureCache.clean_unused only cleans subcaches, while the classic cache's BasicCache.clean_unused drops every key that the current prompt's key set does not use. A partial pass changes the Extender's carrier input, so the earlier normal-queue key survives under the default cache and is evicted under --cache-classic.
- Impact: the documented cache cost is a classic-cache observation on this host; the default-cache cost is smaller (no Extender/downstream re-execution), which does not weaken the prompt-only isolation claims but contradicts the AC7 wording that states the re-execution as unconditional fact.
- Action: reported to the plan owner; no product file changed.

## Non-claims

- No H3/FL2VA weights were loaded, no sampler or VAE executed, no GPU was used.
- No provider was called; the one-request leg replaces the transport seam in process and the fake credential exists only in this driver's process environment.
- No user media, workflow or credential was read; every media value is synthetic.
- Render quality, sampling and export behaviour are out of scope; the Extender returns blockers on every prompt-only pass by design.
- The default-cache G-prime outcome differs from the earlier recorded probe receipt; the classic-cache outcome reproduces it (see assertions.i).

## Reproduction and cleanup

```
<comfy-install>\python_embeded\python.exe .harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/host-composition/host-composition-probe.py --mode host
```

The run needs only the pinned host interpreter. Every writable path it uses lives under the scratch root above; the driver prints the record and the scratch root is disposed after the run (`Remove-Item -Recurse -Force <scratch>`), with no change to the owner's servers, models, caches or workflows.
