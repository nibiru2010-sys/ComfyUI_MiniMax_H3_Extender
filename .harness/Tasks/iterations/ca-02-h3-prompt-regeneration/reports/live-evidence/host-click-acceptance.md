# Host click-through acceptance — CA-02 (real Prepare / Approve clicks)

- Recorded: 2026-11-28T22:24:15Z
- Worktree commit: `20224e3d35a841c93656372c30e95fffa9a6bfc6`
- Worktree status before the run: M .harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/host-composition/host-composition-probe.py
?? .harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/live-evidence/host-click-acceptance.json
?? .harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/live-evidence/host-click-acceptance.md
?? .harness/untracked-scratch/
- Host: ComfyUI `0.46.3` (required frontend `1.59.6`, installed `1.59.6`), Python `3.13.14`
- Browser: system Chrome `158.0.8127.88` through Playwright `1.64.1` (node `v24.11.0`), headless over CDP
- Environment: one isolated in-process ComfyUI instance on a free loopback port, --cpu, whitelisted custom nodes, the real pinned frontend driven headlessly by system Chrome over CDP; the provider transport is a fake and the load/render boundary is a recording stand-in
- Isolated host: `http://127.0.0.1:8192`

## Launch

In the commands below `<comfy-install>` stands for `D:\Comfyui-new-1` (the ComfyUI install root this run used), `<worktree>` for this worktree root and `<comfy-host>` for the install's host package directory; every other token is literal.

The host runs **in this process** so the provider transport can be replaced before
any prompt-only pass exists. The pinned host's own bootstrap is called with exactly
this argument vector:

```
main.py --cpu --listen 127.0.0.1 --port 8192 --base-directory <comfy-install>\agent-server\ca02-acceptance\host-base --user-directory <comfy-install>\agent-server\ca02-acceptance\host-base\user --output-directory <comfy-install>\agent-server\ca02-acceptance\host-base\output --input-directory <comfy-install>\agent-server\ca02-acceptance\host-base\input --temp-directory <comfy-install>\agent-server\ca02-acceptance\host-base\temp --previews-directory <comfy-install>\agent-server\ca02-acceptance\host-base\previews --database-url sqlite:///<comfy-install>/agent-server/ca02-acceptance/host-base/config/probe.db --disable-all-custom-nodes --whitelist-custom-nodes ComfyUI_MiniMax_H3_Extender ComfyUI-VideoHelperSuite comfyui-nibiru-pack
```

Equivalent standalone command (for reference; not used by this record):

```
"<comfy-install>/python_embeded/python.exe" main.py --cpu --listen 127.0.0.1 --port 8192 --base-directory <comfy-install>\agent-server\ca02-acceptance\host-base --user-directory <comfy-install>\agent-server\ca02-acceptance\host-base\user --output-directory <comfy-install>\agent-server\ca02-acceptance\host-base\output --input-directory <comfy-install>\agent-server\ca02-acceptance\host-base\input --temp-directory <comfy-install>\agent-server\ca02-acceptance\host-base\temp --previews-directory <comfy-install>\agent-server\ca02-acceptance\host-base\previews --database-url sqlite:///<comfy-install>/agent-server/ca02-acceptance/host-base/config/probe.db --disable-all-custom-nodes --whitelist-custom-nodes ComfyUI_MiniMax_H3_Extender ComfyUI-VideoHelperSuite comfyui-nibiru-pack
```

Driver:

```
"<comfy-install>/python_embeded/python.exe" "<worktree>/.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/host-composition/host-composition-probe.py" --mode click
```

## Boundary substitutions

| Boundary | Real path | Substitution |
|---|---|---|
| provider HTTP transport | prompt_enhancement.urllib_transport (urllib POST) | in-process fake returning one canned answer per requested clip (1 clip id(s) served); no socket, no credential, no egress |
| checkpoint / encoder / VAE / LoRA loaders | UNETLoader, LoadLoraModel, CLIPLoader, VAELoader | recording stand-ins returning synthetic handles |
| video export | VHS_VideoCombine | recording stand-in writing no file |
| reference media | user reference video / reference pack | PE_SyntheticRefVideo / PE_SyntheticRefPack synthetic sources |

## Fixture allowances

- Stand-in hooks installed in the isolated host (a real class patched in place, never a replacement class):

```
[
  {
    "class_type": "UNETLoader",
    "hook": "V1 load_unet() replaced in place",
    "real_module": "nodes",
    "replaced_real_class": true
  },
  {
    "class_type": "LoadLoraModel",
    "hook": "V3 execute() replaced in place",
    "real_module": "<comfy-host>\\comfy_extras\\nodes_lora_stack",
    "replaced_real_class": true
  },
  {
    "class_type": "CLIPLoader",
    "hook": "V1 load_clip() replaced in place",
    "real_module": "nodes",
    "replaced_real_class": true
  },
  {
    "class_type": "VAELoader",
    "hook": "V1 load_vae() replaced in place",
    "real_module": "nodes",
    "replaced_real_class": true
  },
  {
    "class_type": "VHS_VideoCombine",
    "hook": "V1 combine_video() replaced in place",
    "real_module": "<comfy-install>\\agent-server\\ca02-acceptance\\host-base\\custom_nodes\\ComfyUI-VideoHelperSuite.videohelpersuite.nodes",
    "replaced_real_class": true
  },
  {
    "class_type": "PE_SyntheticRefVideo",
    "hook": "new synthetic node class",
    "real_module": null,
    "replaced_real_class": false
  },
  {
    "class_type": "PE_SyntheticRefPack",
    "hook": "new synthetic node class",
    "real_module": null,
    "replaced_real_class": false
  }
]
```

- Shipped placeholder asset names accepted by the isolated host's model lists (they are what the example graphs name; nothing is loaded because every node that would consume them is a stand-in):

```
{
  "added_at_read": {
    "diffusion_models": [
      "example_ref2va_model.safetensors"
    ],
    "loras": [
      "no additional LoRA"
    ],
    "text_encoders": [
      "example_clip_model.safetensors"
    ],
    "vae": [
      "example_audio_vae.safetensors",
      "example_video_vae.safetensors"
    ]
  },
  "folders": {
    "diffusion_models": [
      "example_ref2va_model.safetensors"
    ],
    "loras": [
      "no additional LoRA"
    ],
    "text_encoders": [
      "example_clip_model.safetensors"
    ],
    "vae": [
      "example_video_vae.safetensors",
      "example_audio_vae.safetensors"
    ]
  },
  "patched": true
}
```

## Dependency set (sha256)

| File | sha256 |
|---|---|
| `__init__.py` | `861be3fa4267b556d80054af9ca416ee2dcae4630ef59bcfa075cb6e40ee552f` |
| `h3_prompt_sink.py` | `38521a11a1994daeb855b7d1f0761c40b69063e6b5ad339f1da10543b0703683` |
| `extender.py` | `ba18240fa129fe0723aaece29daa817eb266f0c15f0f462b888570ce3051202e` |
| `prompt_enhancement.py` | `63b9b4d1695996175c673f59d55f288df7d60d5b957bb2db0725ae86ef94dc29` |
| `ref2va_independent.py` | `d510acf75788ec8d2ceb1f6d93e3d0da33300eeaf782ae15d20fdd9181a8badc` |
| `web/extender.js` | `02cacb6a5a60235b1c693381f42aedc9cce33089d5cbe6dbb10ddae2d37be284` |
| `Workflow/H3 PE test 1 - review first.json` | `daf5abf4a43710cc5a8859ff4feade6fa8e96f16947aa88a052406cb6678cfa3` |
| `Workflow/H3 PE test 2 - automatic.json` | `586942498ac5f14c956f4737c10c952f4f5af59927ce01f293a8ef673c7ab21f` |
| `installed comfyui-nibiru-pack/packs/llm_model_picker/__init__.py` | `35e2c59cc217426b4796227e50820e8a3e28b539e6630fb4cb6e9740c2ca005c` |
| `installed comfy_extras/nodes_lora_stack.py` | `47e5b20bc1b6be11be02469feaa4269509b19358963f2f3aae28f29e3f22f98a` |

## Graphs

| Example graph | sha256 | checks | observations |
|---|---|---|---|
| `Workflow/H3 PE test 1 - review first.json` | `daf5abf4a43710cc5a8859ff4feade6fa8e96f16947aa88a052406cb6678cfa3` | 6/6 pass | 4 recorded |
| `Workflow/H3 PE test 2 - automatic.json` | `586942498ac5f14c956f4737c10c952f4f5af59927ce01f293a8ef673c7ab21f` | 5/6 pass | 4 recorded |

### `Workflow/H3 PE test 1 - review first.json`

| Check | Result | Observed |
|---|---|---|
| C1 — one real Prepare click produced exactly one POST /prompt whose partial_execution_targets is the sole sink; the saved graph and the posted workflow carry no carrier and no sink | **PASS** | `{"added_node_ids": ["h3_prompt_only_sink"], "browser_and_host_counts_agree": true, "client_id_present": true, "host_receipt_carrier_length": 62, "host_receipt_sink_present": true, "host_receipt_targets": ["h3_prompt_only_sink"], "host_receipt_workflow_carrier_present": false, "host_receipt_workflow_has_sink": false, "http_status": 200, "live_carrier_widget_value_length_after": 0, "only_added_node_is_the_sink": true, "partial_execution_targets": ["h3_prompt_only_sink"], "payload_keys": ["client_id", "extra_data", "partial_execution_targets", "prompt"], "post_count_total": 2, "post_count_up_to_prepare": 1, "prompt_id_present": true, "prompt_node_count": 13, "removed_node_ids": [], "saved_graph…` |
| C2 — exactly one fake provider call; the returned text appears in the clip's review block uncut and the authored prompt box is unchanged | **PASS** | `{"authored_input_length": 76, "authored_prompt_box_length": 76, "authored_prompt_box_matches_input": true, "authoring_matches_input": true, "authoring_ok": true, "proposal_entry_prompt_lengths": [760], "proposal_identity_present": true, "provider_call_authorization_header_present": true, "provider_call_clip_ids": [["clip_1"]], "provider_call_url": "https://router.requesty.ai/v1/chat/completions", "provider_calls_in_prompt_only_leg": 1, "provider_calls_total": 1, "returned_text_length": 760, "returned_text_sha256": "e5fb4709f12e0135f9397ca2b24e10d7aa94a8a2b361d55e2d089bb00da8dba0", "review_block_present": true, "review_label_state": "proposed", "review_text_equals_returned_text": true, "revie…` |
| C3 — the prompt-only pass executes none of the hostile render-only stand-ins and writes no rendered cache; the linked video/pack sources do execute | **PASS** | `{"cache_files_at_prompt_only_boundary": ["_refs/656e6d5713e7008230b9d2047232da3abb6306b4941b6020e68328fdfb691b37.png", "prompt_enhancement/7.json"], "cache_files_before_leg": [], "cache_root": "<comfy-install>\\agent-server\\ca02-acceptance\\host-base\\custom_nodes\\ComfyUI_MiniMax_H3_Extender\\cache", "hostile_render_only_executed": [], "hostile_render_only_set": ["UNETLoader", "LoadLoraModel", "CLIPLoader", "VAELoader", "VHS_VideoCombine"], "linked_prompt_source_set": ["PE_SyntheticRefVideo", "PE_SyntheticRefPack"], "linked_prompt_sources_executed": ["PE_SyntheticRefPack", "PE_SyntheticRefVideo"], "new_files_after_prompt_only_boundary": ["chain_extender_7_ref2va_independent.audio.h3cache",…` |
| C4 — a second click while the first pass is in flight produces zero additional POSTs; in Automatic mode the click is not offered | **PASS** | `{"automatic": {"approve_disabled": true, "enhancement_message_after": "", "enhancement_mode": "automatic", "mode_select_value": "automatic", "posts_observed_during_automatic": 0, "prepare": {"clicked_programmatically": true, "disabled": true, "dispatch_accepted": false, "present": true}, "prepare_text": "Prepare prompts", "prepare_title": "Switch Mode to Review first to prepare prompts", "regenerate_all_disabled": true, "status_text_after": "Queue to prepare prompts", "status_text_before": "Queue to prepare prompts"}, "automatic_click_not_offered": true, "automatic_message_after": "", "automatic_posts_observed": 0, "automatic_prepare_disabled": true, "automatic_prepare_title": "Switch Mode t…` |
| C5 — Approve after Prepare produces exactly one render submission that carries the approval and makes zero further provider calls | **PASS** | `{"approve_offered": true, "carried_approval_equals_live_proposal_identity": true, "carried_approval_kind": null, "carried_approval_length": 64, "carried_approval_sha256": "728785d8fc41087d79bd544b7b7d0208d4e87390d6c0120d714a04fa6854a595", "carrier_widget_cleared_after_submission": true, "host_history": [{"completed": true, "fetched": true, "message_count": 3, "message_kinds": ["execution_cached", "execution_start", "execution_success"], "prompt_id_sha256": "cd69040205efc224e3c8dcbac511fc3236dd71cf2b892fc6a740c3a05545a11e", "seq": 1, "status_str": "success"}, {"completed": false, "fetched": true, "message_count": 3, "message_kinds": ["execution_cached", "execution_error", "execution_start"], …` |
| C6 — O1: with the picker linked, the model indicator shows a linked state and never the guidance sentence | **PASS** | `{"enhancement_model_input_linked": true, "guidance_sentence": "Link the LLMModelPicker model output to enhancement_model", "indicator_state": "linked", "indicator_state_after_actions": "linked", "indicator_text": "Linked · example-enhancement-model", "indicator_text_after_actions": "Linked · example-enhancement-model", "indicator_title": "Read-only: the linked LLMModelPicker supplies example-enhancement-model", "picker_model_widget": "", "shows_guidance_sentence": false}` |

Observations:

| Observation | Result | Observed |
|---|---|---|
| O1 — linked model indicator text, before and after the actions | PASS | `{"state": "linked", "text": "Linked · example-enhancement-model", "text_after_actions": "Linked · example-enhancement-model"}` |
| O2 — frontend page/console errors and the resolved UI state | PASS | `{"console_error_count": 6, "console_error_samples": ["Failed to load resource: the server responded with a status of 404 (Not Found)", "Failed to load resource: the server responded with a status of 404 (Not Found)", "Failed to load resource: the server responded with a status of 404 (Not Found)"], "enhancement_runtime_after_prepare": {"entry_count": 1, "entry_prompt_lengths": [760], "identity_present": true, "identity_sha256": "728785d8fc41087d79bd544b7b7d0208d4e87390d6c0120d714a04fa6854a595", …` |
| O3 — synthetic-reference augmentation of the shipped graph | PASS | `{"added": ["PE_SyntheticRefVideo", "PE_SyntheticRefPack"], "errors": [], "input_indices": {"ref_pack": 34, "ref_video_1": 33}, "tag": 1}` |
| O4 — the shipped graph's authored enhancement mode survives the load (a precondition every Manual leg below has to restore through the graph's own Mode control) | **FAIL** | `{"authored_mode": "review_first", "mode_loss_on_load": true, "mode_selections": [{"approve_disabled_after": true, "posts_observed": 0, "prepare_disabled_after": true, "prepare_disabled_before": true, "requested": "automatic", "select_after": "automatic", "select_before": "off", "widget_after": "automatic"}, {"approve_disabled_after": true, "posts_observed": 0, "prepare_disabled_after": false, "prepare_disabled_before": true, "requested": "review_first", "select_after": "review_first", "select_be…` |

### `Workflow/H3 PE test 2 - automatic.json`

| Check | Result | Observed |
|---|---|---|
| C1 — one real Prepare click produced exactly one POST /prompt whose partial_execution_targets is the sole sink; the saved graph and the posted workflow carry no carrier and no sink | **PASS** | `{"added_node_ids": ["h3_prompt_only_sink"], "browser_and_host_counts_agree": true, "client_id_present": true, "host_receipt_carrier_length": 62, "host_receipt_sink_present": true, "host_receipt_targets": ["h3_prompt_only_sink"], "host_receipt_workflow_carrier_present": false, "host_receipt_workflow_has_sink": false, "http_status": 200, "live_carrier_widget_value_length_after": 0, "only_added_node_is_the_sink": true, "partial_execution_targets": ["h3_prompt_only_sink"], "payload_keys": ["client_id", "extra_data", "partial_execution_targets", "prompt"], "post_count_total": 1, "post_count_up_to_prepare": 1, "prompt_id_present": true, "prompt_node_count": 13, "removed_node_ids": [], "saved_graph…` |
| C2 — exactly one fake provider call; the returned text appears in the clip's review block uncut and the authored prompt box is unchanged | **PASS** | `{"authored_input_length": 76, "authored_prompt_box_length": 76, "authored_prompt_box_matches_input": true, "authoring_matches_input": true, "authoring_ok": true, "proposal_entry_prompt_lengths": [760], "proposal_identity_present": true, "provider_call_authorization_header_present": true, "provider_call_clip_ids": [["clip_1"]], "provider_call_url": "https://router.requesty.ai/v1/chat/completions", "provider_calls_in_prompt_only_leg": 1, "provider_calls_total": 1, "returned_text_length": 760, "returned_text_sha256": "e5fb4709f12e0135f9397ca2b24e10d7aa94a8a2b361d55e2d089bb00da8dba0", "review_block_present": true, "review_label_state": "proposed", "review_text_equals_returned_text": true, "revie…` |
| C3 — the prompt-only pass executes none of the hostile render-only stand-ins and writes no rendered cache; the linked video/pack sources do execute | **PASS** | `{"cache_files_at_prompt_only_boundary": ["_refs/656e6d5713e7008230b9d2047232da3abb6306b4941b6020e68328fdfb691b37.png", "chain_extender_7_ref2va_independent.audio.h3cache", "chain_extender_7_ref2va_independent.h3cache", "chain_extender_7_ref2va_independent.json", "prompt_enhancement/7.json"], "cache_files_before_leg": ["_refs/656e6d5713e7008230b9d2047232da3abb6306b4941b6020e68328fdfb691b37.png", "chain_extender_7_ref2va_independent.audio.h3cache", "chain_extender_7_ref2va_independent.h3cache", "chain_extender_7_ref2va_independent.json"], "cache_root": "<comfy-install>\\agent-server\\ca02-acceptance\\host-base\\custom_nodes\\ComfyUI_MiniMax_H3_Extender\\cache", "hostile_render_only_executed": …` |
| C4 — a second click while the first pass is in flight produces zero additional POSTs; in Automatic mode the click is not offered | **PASS** | `{"automatic": {"approve_disabled": true, "enhancement_message_after": "", "enhancement_mode": "automatic", "mode_select_value": "automatic", "posts_observed_during_automatic": 0, "prepare": {"clicked_programmatically": true, "disabled": true, "dispatch_accepted": false, "present": true}, "prepare_text": "Prepare prompts", "prepare_title": "Switch Mode to Review first to prepare prompts", "regenerate_all_disabled": true, "status_text_after": "Queue to prepare prompts", "status_text_before": "Queue to prepare prompts"}, "automatic_click_not_offered": true, "automatic_message_after": "", "automatic_posts_observed": 0, "automatic_prepare_disabled": true, "automatic_prepare_title": "Switch Mode t…` |
| C5 — Approve after Prepare produces exactly one render submission that carries the approval and makes zero further provider calls | **FAIL** | `{"approve_offered": false, "carried_approval_equals_live_proposal_identity": null, "carried_approval_kind": null, "carried_approval_length": null, "carried_approval_sha256": null, "carrier_widget_cleared_after_submission": true, "host_history": [{"completed": true, "fetched": true, "message_count": 3, "message_kinds": ["execution_cached", "execution_start", "execution_success"], "prompt_id_sha256": "d41913de15b905ebf5f4e936d75e500965b8284e3c5c309c17a4c54ccfd14a0e", "seq": 1, "status_str": "success"}], "host_receipt_render_carrier_kind": null, "host_receipt_render_carrier_sha256": null, "host_receipt_render_sink_present": null, "posts_delta": 0, "proposal_identity_sha256": "728785d8fc41087d79bd544b7b7d0208d4e87390d6c0120d714a04fa6854a595", "provider_calls_in_render_leg": 0, "provider_calls_total": 1, "region_entry_count_after_prompt_only": 1, "region_in_flight_after_prompt_only": 1, "region_status_after_prompt_only": "preparing", "render_leg_executed_classes": null, "review_unchanged_after_submission": true, "status_after": "Preparing prompts…", "status_before": "Preparing prompts…", "submission_is_a_render_submission": false, "terminal_frame_overwritten_by_submission_tail": true}` |
| C6 — O1: with the picker linked, the model indicator shows a linked state and never the guidance sentence | **PASS** | `{"enhancement_model_input_linked": true, "guidance_sentence": "Link the LLMModelPicker model output to enhancement_model", "indicator_state": "linked", "indicator_state_after_actions": "linked", "indicator_text": "Linked · example-enhancement-model", "indicator_text_after_actions": "Linked · example-enhancement-model", "indicator_title": "Read-only: the linked LLMModelPicker supplies example-enhancement-model", "picker_model_widget": "", "shows_guidance_sentence": false}` |

Observations:

| Observation | Result | Observed |
|---|---|---|
| O1 — linked model indicator text, before and after the actions | PASS | `{"state": "linked", "text": "Linked · example-enhancement-model", "text_after_actions": "Linked · example-enhancement-model"}` |
| O2 — frontend page/console errors and the resolved UI state | PASS | `{"console_error_count": 6, "console_error_samples": ["Failed to load resource: the server responded with a status of 404 (Not Found)", "Failed to load resource: the server responded with a status of 404 (Not Found)", "Failed to load resource: the server responded with a status of 404 (Not Found)"], "enhancement_runtime_after_prepare": {"entry_count": 1, "entry_prompt_lengths": [760], "identity_present": true, "identity_sha256": "728785d8fc41087d79bd544b7b7d0208d4e87390d6c0120d714a04fa6854a595", …` |
| O3 — synthetic-reference augmentation of the shipped graph | PASS | `{"added": ["PE_SyntheticRefVideo", "PE_SyntheticRefPack"], "errors": [], "input_indices": {"ref_pack": 34, "ref_video_1": 33}, "tag": 2}` |
| O4 — the shipped graph's authored enhancement mode survives the load (a precondition every Manual leg below has to restore through the graph's own Mode control) | **FAIL** | `{"authored_mode": "automatic", "mode_loss_on_load": true, "mode_selections": [{"approve_disabled_after": true, "posts_observed": 0, "prepare_disabled_after": true, "prepare_disabled_before": true, "requested": "automatic", "select_after": "automatic", "select_before": "off", "widget_after": "automatic"}, {"approve_disabled_after": true, "posts_observed": 0, "prepare_disabled_after": false, "prepare_disabled_before": true, "requested": "review_first", "select_after": "review_first", "select_befor…` |

## Provider transport (fake)

- Fake transport calls total: 2
- Calls per leg: {"review_first": [1, 0], "automatic": [1]}
- Non-loopback egress attempts: 1 (every one refused in-process before any connection: True)
- Refused attempt addresses: [{"t": 1795904663.3786352, "address": "('router.requesty.ai', 443)"}]
- Credential scope: a fake credential is set in this driver process only for the duration of the run and is never recorded

## Result

- Checks: **FAIL** (11/12 pass).
- Failed checks: ["H3 PE test 2 - automatic.json C5"]

## Findings — defects observed by the real click

No product file was changed by this run. Each finding is carried into the
record with the evidence that produced it and belongs to the owning step.

1. `Workflow/H3 PE test 1 - review first.json`: the pinned frontend resolves the authored enhancement mode 'review_first' to 'off' when the file is opened, so Prepare, Regenerate and Approve stay disabled until the user reselects the mode. The acceptance sets the graph's own Mode control to Review first before the Manual click (recorded as observation O4); no product file was changed by this run.
2. `Workflow/H3 PE test 2 - automatic.json`: the prompt-only pass finished before the `POST /prompt` response reached the frontend, and the submission's own tail then wrote `preparing` over the delivered proposal state. The clip card shows the full proposal but the region stays `Preparing prompts…` with one in-flight record and Approve never becomes available. This is the early-completion ordering, observed by a real click; no product file was changed by this run.
3. `Workflow/H3 PE test 2 - automatic.json`: the pinned frontend resolves the authored enhancement mode 'automatic' to 'off' when the file is opened, so Prepare, Regenerate and Approve stay disabled until the user reselects the mode. The acceptance sets the graph's own Mode control to Review first before the Manual click (recorded as observation O4); no product file was changed by this run.


## Cleanup verification

- Host stopped: True
- Port 8192 closed: True
- Junctions removed: {"ComfyUI-VideoHelperSuite": "removed", "comfyui-nibiru-pack": "removed"}
- Scratch tree deleted: True
- Scratch root exists after cleanup: False

## Limitations and non-claims

- The example graphs load two third-party packs, so the isolated host whitelists `ComfyUI-VideoHelperSuite` (VHS_VideoCombine) and `comfyui-nibiru-pack` (LLMModelPicker) beside the pack under test. Both are read-only junctions to the installed copies; no third-party file was copied or modified.
- The load/render boundary is a recording stand-in: the checkpoint, encoder, VAE, LoRA and video-export classes keep their real declared interface but return synthetic handles, so no weight is loaded, no GPU work happens and no video is written. This records the composition of the pass, not the quality of any render.
- The provider transport is replaced in this process, so the request is built, sent, parsed and stored by the real product code while its answer is canned. No credential, no network egress beyond loopback and no provider response is involved.
- The two linked reference sources (`ref_video_1`, `ref_pack`) are synthetic: the shipped examples carry no media, so this run adds one `PE_SyntheticRefVideo` and one `PE_SyntheticRefPack` source to the loaded graph and wires them to the corresponding Extender inputs. Everything else about the graphs is the shipped file.
- The clip prompt and the scene brief typed through the real cards are synthetic strings; only their lengths and digests are recorded, never their text.
- Both shipped examples resolve their authored enhancement mode to `off` on load in this pinned frontend, so the run first selects Automatic (for the refusal leg) and then Review first through the graph's own Mode control before the Manual click. Every click below is still a real click on the real control; the mode loss itself is recorded as observation O4 and as a defect.
- The Approve leg's render submission is observed at the request layer and in the host's own history entry; the stand-in boundary means a render cannot complete, and no render outcome is claimed.
- The `Workflow/H3 PE test 2 - automatic.json` example is authored in Automatic mode, so the run first records the Automatic refusal of a Prepare click and then uses the graph's own Mode control to switch to Review first before the Manual legs.
- This record covers the two example graphs on this pinned host only. It makes no claim about third-party node behaviour, about any real render, about any paid provider call, or about the pack installed in another instance.
- The loopback-only socket guard refused 1 non-loopback connect attempt(s) raised by the host stack before any socket was opened; their addresses are recorded under `egress.attempts` and no byte left this machine.

## Reproduction

```
"<comfy-install>/python_embeded/python.exe" "<worktree>/.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/host-composition/host-composition-probe.py" --mode click
```

Raw collector output (sanitized request summaries, recorded node executions, phase
snapshots) is carried inside the JSON record under `graphs[].raw`.
