# Isolated headless frontend record — CA-02 (AC6, spec Live evidence)

- Recorded: 2026-11-28T17:17:02Z
- Worktree commit: `254f15492214b445d7e2b68d099d2ae261c7e73f`
- Host: ComfyUI `0.46.3` (required frontend `1.59.6`, installed `1.59.6`)
- Environment: isolated scratch host, --cpu, loopback only, no weights, no provider, no user media; Playwright drives the pinned frontend headlessly
- Isolated host: `http://127.0.0.1:8192`
- Launch: `"<comfy-install>\python_embeded\python.exe" <comfy-host>\main.py --cpu --listen 127.0.0.1 --port 8192 --base-directory <agent-scratch>\frontend-base --user-directory <agent-scratch>\frontend-base\user --output-directory <agent-scratch>\frontend-base\output --input-directory <agent-scratch>\frontend-base\input --temp-directory <agent-scratch>\frontend-base\temp --previews-directory <agent-scratch>\frontend-base\previews --database-url sqlite:///<agent-scratch>/frontend-base/config/probe.db --disable-all-custom-nodes --whitelist-custom-nodes ComfyUI_MiniMax_H3_Extender ComfyUI-VideoHelperSuite comfyui-nibiru-pack`
- Driver: `python host-composition-probe.py --mode frontend --scratch <agent-scratch> --frontend-url http://127.0.0.1:8192`
- Headless engine: headless system Chrome through Playwright (node v24.11.0)

## Dependency set (sha256)

| File | sha256 |
|---|---|
| `__init__.py` | `861be3fa4267b556d80054af9ca416ee2dcae4630ef59bcfa075cb6e40ee552f` |
| `h3_prompt_sink.py` | `38521a11a1994daeb855b7d1f0761c40b69063e6b5ad339f1da10543b0703683` |
| `extender.py` | `d2100fa735fd4be947b7186beb5a6d8672a9dc2529de6f1b1a9057418805f51e` |
| `prompt_enhancement.py` | `f247fad73bf3413b432deab83c1e98b1dd76c523c2692ed6bca17132c7e4c40f` |
| `ref2va_independent.py` | `ca4d0576241757b3807939adad750f8ac3b5c21fc690a74d7d4996277796853a` |
| `web/extender.js` | `19cc4c72c55dbbcbb9a204ddbd0fd35b28f1040ec4635b3cdf10bc968d1a5455` |
| `Workflow/H3 PE test 1 - review first.json` | `daf5abf4a43710cc5a8859ff4feade6fa8e96f16947aa88a052406cb6678cfa3` |
| `Workflow/H3 PE test 2 - automatic.json` | `586942498ac5f14c956f4737c10c952f4f5af59927ce01f293a8ef673c7ab21f` |
| `installed comfyui-nibiru-pack/packs/llm_model_picker/__init__.py` | `35e2c59cc217426b4796227e50820e8a3e28b539e6630fb4cb6e9740c2ca005c` |
| `installed comfy_extras/nodes_lora_stack.py` | `47e5b20bc1b6be11be02469feaa4269509b19358963f2f3aae28f29e3f22f98a` |

**Declared dependency delta (R1-N1, code review Round 1; extended for the R2 review):** the `web/extender.js` hash above was recorded at commit `254f15492214b445d7e2b68d099d2ae261c7e73f` and therefore predates commit `303dc2c1db60d0e52d052266b328f5c542534d4b` ("make the model indicator follow the resolved link"). At the reviewed commit `594ab368ffc07d499b4507dbcd9724d7d0c2b262` the same file is `e25d42daec32c6b9b91379237fa563d4a2df779f61f7f28b57d3ca890abaad71`, and the entire delta is confined to the linked-model indicator (`linkedInputOriginNode`, `linkedModelValue`, `enhancementModelIndicatorState`, and one repaint when a connection changes): no prompt-only, carrier, queue, approval or evidence-check path changed, so the B1-B8 observations below remain attributable to this record. Observation O1 (linked model indicator text) still reads **FAIL** because it was recorded before that commit; `CHANGES.md` "Known limitations" declares the same delta. No host re-run was performed for this declaration. **Extension for code-review Round 2:** the repair commit `6bf62a324bfe7583b987fe25e16121a741ef5aa4` moves `web/extender.js` once more, to `cadb90c9f03ed3df2221e19c34e19d5bd300940a67da93cbe5bded0000acdd4f`, and moves `extender.py` to `96999612d6d164cac0b0450bbf7d5ff4567760101e211348d0206179ac9d7cc8`, `prompt_enhancement.py` to `63b9b4d1695996175c673f59d55f288df7d60d5b957bb2db0725ae86ef94dc29` and `ref2va_independent.py` to `d510acf75788ec8d2ceb1f6d93e3d0da33300eeaf782ae15d20fdd9181a8badc`; the frontend delta there deletes the two inert step-05 contract mirrors (`extender.prompt-enhancement.prompts`, `extender.prompt-enhancement.approve-generate`) and the test-only `enhancementInFlightIdle()` helper and drops the never-read `runtime.lastExecutedFrame` write, none of which is a queue, carrier, correlation or evidence-check path, so the B1-B8 observations and O1's FAIL remain attributable. The R2 repair tree changes only `extender.py` (`00d5f72828e340e52b93ba2933f15fb973f795aa9faee60615884f6decd80f64`, uncommitted), whose delta is the no-write/empty-eligible proposal transaction and its payload status, not the frontend. No re-run was performed for these declarations. **Extension for code-review Round 3 (R3-N5).** The delivered members the passing click-acceptance run exercised are `web/extender.js` `628b43ebe3efef0431196db1daf5a22cb6c457ba5b39db2e2d7fe7beb145d47a` and `extender.py` `ba18240fa129fe0723aaece29daa817eb266f0c15f0f462b888570ce3051202e`, with `prompt_enhancement.py` `63b9b4d1695996175c673f59d55f288df7d60d5b957bb2db0725ae86ef94dc29`, `ref2va_independent.py` `d510acf75788ec8d2ceb1f6d93e3d0da33300eeaf782ae15d20fdd9181a8badc` and the two example-graph hashes of this table unchanged; `reports/live-evidence/host-click-acceptance-94472ac.md` binds that set on the same pinned frontend and records 12/12 on both graphs. The Round-3 closure revises `web/extender.js` once more, to `b88491ae38d3076b30fe05c96cea6a651621499207398d7c646851c86a0b52a9` (uncommitted in the closure tree), confined to the bounded serializer wait and guaranteed reservation release (R3-N1) and to the early prompt-only terminal seed-admission guard (R3-N2); that revision is not one of the observed members and was not re-observed, so this record's own invalidation rule asks for the frontend observation to be repeated against the closure tree before it is cited for it.

## Graphs

| Example graph | sha256 | graph checks | observations |
|---|---|---|---|
| `Workflow/H3 PE test 1 - review first.json` | `daf5abf4a43710cc5a8859ff4feade6fa8e96f16947aa88a052406cb6678cfa3` | 8/8 pass, 0 fail | 1 recorded |
| `Workflow/H3 PE test 2 - automatic.json` | `586942498ac5f14c956f4737c10c952f4f5af59927ce01f293a8ef673c7ab21f` | 8/8 pass, 0 fail | 1 recorded |

### `Workflow/H3 PE test 1 - review first.json`

| Check | Result | Evidence |
|---|---|---|
| B1 — both example graphs open on the isolated pinned frontend | **PASS** | `{"comfyui_version": "0.46.3", "console_error_count": 6, "failed_response_count": 6, "failed_responses_unrelated_to_pack": true, "frontend_installed": "1.59.6", "graph": "H3 PE test 1 - review first.json", "node_count": 11, "node_types_match_authored": true, "panel_region_present": true, "required_frontend_version": "1.59.6"}` |
| B2 — resolved generation mode and enhancement mode match the authored file | **PASS** | `{"authored_enhancement_mode": "review_first", "enhancement_mode": "review_first", "generation_mode": "ref2va", "mode_select_value": "review_first", "motion_context": false, "run_mode": "full_batch", "status_text": "Queue to prepare prompts"}` |
| B3 — picker link resolves a model string and the first LoRA row is enabled | **PASS** | `{"api_prompt_enhancement_model": ["6", 0], "authored_lora_row": [1, "no additional LoRA", 1.0, true], "enhancement_model_origin": {"origin_id": "6", "origin_slot": 0, "type": "STRING"}, "live_lora_row": [1, "no additional LoRA", 1, true], "live_lora_rows": [["no additional LoRA"], [1], [true]], "lora_widget_names": ["loras.0.lora_name", "loras.0.strength", "loras.0.enabled"], "picker_id": "6", "picker_model": "example-enhancement-model"}` |
| B4 — manifest controls present, reachable and correctly enabled at both widths | **PASS** | `{"narrow_anomalies": [], "narrow_node_width": 1120, "narrow_reachable": 11, "reference_anomalies": [], "reference_control_count": 11, "reference_node_width": 1920, "reference_reachable": 11}` |
| B5 — bulk seed override is disabled with guidance outside the supported path | **PASS** | `{"motion_on": {"bulk_disabled": true, "bulk_guidance": {"display": "block", "text": "Randomize clip seeds requires MODE: REF2VA with MOTION: OFF and run_mode=full_batch, with no wired Prompt Pack. Its stored value is kept."}, "mode_guidance": {"display": "block", "text": "Prompt enhancement requires MODE: REF2VA with MOTION: OFF and run_mode=full_batch, with no wired Prompt Pack. Current: MOTION: ON."}, "motion_context": true, "status_text": "Queue to prepare prompts"}, "motion_restored": {"bulk_disabled": false, "bulk_guidance": null, "motion_context": false}, "supported_path_mode_guidance": …` |
| B6 — reference strip and Final Decode wiring are intact | **PASS** | `{"extender_cache_output_links": [7], "final_decode_cache_input": {"origin_id": "7", "origin_slot": 0, "type": "H3_MOTION_DISK_CACHE"}, "reference_strip": {"header": "REFERENCE IMAGES — double-click a thumbnail to edit", "rect": {"height": 13, "width": 1900, "x": 130, "y": 781}, "slotNodes": 9, "visible": true}}` |
| B7 — no private prompt/media/credential metadata and exactly one usage note | **PASS** | `{"all_clip_prompts_empty": true, "clip_count": 1, "graph_forbidden_markers": [], "note_count": 1, "note_text": "Prompt enhancement example - review first.\n\n1. Set the LLM Model Picker to one of your provider's models. Its model output is already wired to enhancement_model.\n2. Fill the scene brief and one prompt per clip card.\n3. Use Prepare, then review the proposal: Regenerate a clip or Approve and generate.\n4. Replace the example LoRA row with your own LoRA, or clear it.\n\nThis file ships with no prompts, no media and no credentials.", "scene_brief_empty": true, "system_prompt_empty": …` |
| B8 — reopening the file leaves the resolved API graph unchanged | **PASS** | `{"api_graph_equal": true, "api_node_count": 10, "node_count_after_reopen": 11, "reopened_api_node_count": 10, "sink_absent": true, "workflow_differing_keys": ["extra"], "workflow_equal_ignoring_viewport": true}` |

Observations (recorded, not mandated checks):

| Observation | Result | Evidence |
|---|---|---|
| O1 — linked model indicator text | **FAIL** | `{"api_prompt_link": ["6", 0], "authored_widget_value": "", "indicator_text": "Link the LLMModelPicker model output to enhancement_model", "note": "The indicator mirrors the empty enhancement_model widget value instead of the linked LLMModelPicker model, so both shipped examples show the 'Link the LLMModelPicker model output to enhancement_model' fallback even though the link is resolved in the API graph. Routed to the owning step; no product file was changed by this evidence step."}` |

### `Workflow/H3 PE test 2 - automatic.json`

| Check | Result | Evidence |
|---|---|---|
| B1 — both example graphs open on the isolated pinned frontend | **PASS** | `{"comfyui_version": "0.46.3", "console_error_count": 6, "failed_response_count": 6, "failed_responses_unrelated_to_pack": true, "frontend_installed": "1.59.6", "graph": "H3 PE test 2 - automatic.json", "node_count": 11, "node_types_match_authored": true, "panel_region_present": true, "required_frontend_version": "1.59.6"}` |
| B2 — resolved generation mode and enhancement mode match the authored file | **PASS** | `{"authored_enhancement_mode": "automatic", "enhancement_mode": "automatic", "generation_mode": "ref2va", "mode_select_value": "automatic", "motion_context": false, "run_mode": "full_batch", "status_text": "Queue to prepare prompts"}` |
| B3 — picker link resolves a model string and the first LoRA row is enabled | **PASS** | `{"api_prompt_enhancement_model": ["6", 0], "authored_lora_row": [1, "no additional LoRA", 1.0, true], "enhancement_model_origin": {"origin_id": "6", "origin_slot": 0, "type": "STRING"}, "live_lora_row": [1, "no additional LoRA", 1, true], "live_lora_rows": [["no additional LoRA"], [1], [true]], "lora_widget_names": ["loras.0.lora_name", "loras.0.strength", "loras.0.enabled"], "picker_id": "6", "picker_model": "example-enhancement-model"}` |
| B4 — manifest controls present, reachable and correctly enabled at both widths | **PASS** | `{"narrow_anomalies": [], "narrow_node_width": 1120, "narrow_reachable": 11, "reference_anomalies": [], "reference_control_count": 11, "reference_node_width": 1920, "reference_reachable": 11}` |
| B5 — bulk seed override is disabled with guidance outside the supported path | **PASS** | `{"motion_on": {"bulk_disabled": true, "bulk_guidance": {"display": "block", "text": "Randomize clip seeds requires MODE: REF2VA with MOTION: OFF and run_mode=full_batch, with no wired Prompt Pack. Its stored value is kept."}, "mode_guidance": {"display": "block", "text": "Prompt enhancement requires MODE: REF2VA with MOTION: OFF and run_mode=full_batch, with no wired Prompt Pack. Current: MOTION: ON."}, "motion_context": true, "status_text": "Queue to prepare prompts"}, "motion_restored": {"bulk_disabled": false, "bulk_guidance": null, "motion_context": false}, "supported_path_mode_guidance": …` |
| B6 — reference strip and Final Decode wiring are intact | **PASS** | `{"extender_cache_output_links": [7], "final_decode_cache_input": {"origin_id": "7", "origin_slot": 0, "type": "H3_MOTION_DISK_CACHE"}, "reference_strip": {"header": "REFERENCE IMAGES — double-click a thumbnail to edit", "rect": {"height": 13, "width": 1900, "x": 130, "y": 781}, "slotNodes": 9, "visible": true}}` |
| B7 — no private prompt/media/credential metadata and exactly one usage note | **PASS** | `{"all_clip_prompts_empty": true, "clip_count": 1, "graph_forbidden_markers": [], "note_count": 1, "note_text": "Prompt enhancement example - automatic.\n\n1. Set the LLM Model Picker to one of your provider's models. Its model output is already wired to enhancement_model.\n2. Fill the scene brief and one prompt per clip card.\n3. Use Run: one Queue prepares the prompts and renders in the same run.\n4. Replace the example LoRA row with your own LoRA, or clear it.\n\nThis file ships with no prompts, no media and no credentials.", "scene_brief_empty": true, "system_prompt_empty": true}` |
| B8 — reopening the file leaves the resolved API graph unchanged | **PASS** | `{"api_graph_equal": true, "api_node_count": 10, "node_count_after_reopen": 11, "reopened_api_node_count": 10, "sink_absent": true, "workflow_differing_keys": ["extra"], "workflow_equal_ignoring_viewport": true}` |

Observations (recorded, not mandated checks):

| Observation | Result | Evidence |
|---|---|---|
| O1 — linked model indicator text | **FAIL** | `{"api_prompt_link": ["6", 0], "authored_widget_value": "", "indicator_text": "Link the LLMModelPicker model output to enhancement_model", "note": "The indicator mirrors the empty enhancement_model widget value instead of the linked LLMModelPicker model, so both shipped examples show the 'Link the LLMModelPicker model output to enhancement_model' fallback even though the link is resolved in the API graph. Routed to the owning step; no product file was changed by this evidence step."}` |

## Result

- Mandated checks: **PASS** (16/16 pass).

## Defects routed to the owning step (no product file changed here)

- `web/extender.js` linked-model indicator: on both shipped example graphs the indicator shows `Link the LLMModelPicker model output to enhancement_model` because it mirrors the empty `enhancement_model` widget value, while the picker link is resolved in the API graph (`["6", 0]`, picker model `example-enhancement-model`). The graphs' usage note states the output is already wired. Candidate fix belongs to the region's owning step (06/07); this evidence step changed no product file.

## Limitations and non-claims

- The example graphs need two third-party packs to load, so the isolated host whitelists `ComfyUI-VideoHelperSuite` (VHS_VideoCombine) and `comfyui-nibiru-pack` (LLMModelPicker) in addition to the pack under test. Both are junctions to the installed copies; no third-party file was copied or modified.
- The reopen comparison ignores the canvas viewport (`extra.ds`): the stored workflow differs only there, while the resolved API graph is byte-identical.
- This record covers the two example graphs only; it makes no claim about third-party node behaviour or about any render.

## Reproduction

```
"<comfy-install>\python_embeded\python.exe" "<worktree>/.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/host-composition/host-composition-probe.py" --mode frontend
```

Raw collector output (every phase, canvas facts, resolved API graphs) is carried inside this file under `graphs[].raw`.
