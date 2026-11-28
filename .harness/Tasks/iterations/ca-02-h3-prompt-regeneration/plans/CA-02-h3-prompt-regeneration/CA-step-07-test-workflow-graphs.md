# Step 07 — Sanitized ready-to-open test workflow graphs

## Step metadata

- Plan step: 7 (id `CA02-07`)
- Wave: 5
- Complexity: `standard`
- Touches: `Workflow/H3 PE test 1 - review first.json`, `Workflow/H3 PE test 2 - automatic.json`, `tests/test_h3_test_workflows.py`
- Depends on: 1, 6
- Dependency reason: behavior — the graphs must serialize the final widget set (step 1) and the final visible hierarchy the frontend presents (step 6).

## Objective

Ship the two sanitized, canvas-openable example graphs the operator can open and use: a linked enhancement-model picker, a native LoRA stack with the working strength, blank prompts and media, the reference and Final Decode wiring of the current working graph, and the correct enhancement mode in each file — with no tracked prompt text, media, credentials or private metadata, and no new node type in the saved graph.

## Implementation Details

### Files: `Workflow/H3 PE test 1 - review first.json`, `Workflow/H3 PE test 2 - automatic.json` (create)

Both are ordinary ComfyUI workflow JSON documents in the shape of the existing graphs (`Workflow/MiniMax_Extender.json` carries the same top-level keys `id`, `revision`, `last_node_id`, `last_link_id`, `nodes`, `links`, `groups`, `config`, `extra`, `version`).

- **Preserved from the working graph** (`Workflow/MiniMax_Extender.json`, node classes as currently saved): the active model loaders, the active LoRA file with its current strength, the `MiniMaxH3Extender` node, the `MiniMaxH3MotionContextDiskFinalDecode` node and its `cache` link, and the AV preview path (the combine node and its inputs). This is the spec's "Preserve the working test graphs' active model, LoRA strength and AV preview path".
- **Model stack replaced by the native stack.** Replace the legacy `LoraLoaderModelOnly` chain with one native `LoadLoraModel` node (`D:\Comfyui-new-1\ComfyUI\comfy_extras\nodes_lora_stack.py:15-59`) whose first row is enabled with the same LoRA file and strength; additional rows may be present and disabled. Rationale: P-spec-07's "native model stack accepts multiple enabled rows and validates installed choices".
- **Linked enhancement model.** One `LLMModelPicker` node (`D:\Comfyui-new-1\ComfyUI\custom_nodes\comfyui-nibiru-pack\packs\llm_model_picker\__init__.py:67-96`) with output 0 (`model`, STRING) linked into the Extender's `enhancement_model` input. Output 1 (`base_url`) is left unconnected — the destination is fixed server-side and no base URL is accepted.
- **Extender widget values.** The full current widget list of `MiniMaxH3Extender` (the order declared by `INPUT_TYPES`, `extender.py:5961-6239`, plus the appended `bulk_randomize_seeds` from step 1) with documented defaults; `enhancement_mode` is `review_first` in file 1 and `automatic` in file 2; `enhancement_refresh` is `0` (the inert integer, never displayed); `enhancement_approval` is `""`; `bulk_randomize_seeds` is `false`; `scene_brief`, `enhancement_system_prompt` and every card prompt are empty; `clips_json`/`refs_json` carry the default empty structure with no local media references.
- **Sanitization.** No embedded media (no base64/`data:` values, no file paths to user media), no prompt text from any private workflow, no credentials, no `extra` metadata beyond the standard keys (no `extra.ds`, no private `groups` titles, no `extra_pnginfo` from a real run). File names of installed model/LoRA weights are configuration, not user content, and are kept so the templates resolve on the pinned host.
- **No internal node in the saved graph.** `MiniMaxH3PromptSink` must not appear: the sink exists only in a submitted API prompt (step 1/5).
- Git tracks the two files as text; keep them deterministic (stable key order, no timestamps) so a re-save with no change is a no-op diff.

### File: tests/test_h3_test_workflows.py (create)

A structural oracle that parses both documents as JSON and checks the invariants below. It uses the same AST/namespace loading as `tests/test_prompt_enhancement_flow.py::test_input_types_socket_order_pin` (`:1761-1789`) to derive the Extender's declared widget order without importing `comfy`.

## Files to Create/Modify

| File | Action |
|---|---|
| `Workflow/H3 PE test 1 - review first.json` | create |
| `Workflow/H3 PE test 2 - automatic.json` | create |
| `tests/test_h3_test_workflows.py` | create |

## Unit Test Requirements

Test type: `unit`; speed `fast`; determinism `deterministic`; no markers. Reads two JSON files from the repository and one source module through the AST loader. No host, no frontend, no network, no GPU, no media.

### Test Scenarios

1. **Parse and shape.** Each file parses as JSON and carries the standard top-level keys with a `nodes` list, a `links` list and an `extra` object.
2. **Required nodes.** Each graph contains exactly one `MiniMaxH3Extender`, one `LLMModelPicker`, one `LoadLoraModel` with at least one row whose `enabled` is true and whose strength equals the working graph's strength, one `MiniMaxH3MotionContextDiskFinalDecode`, and the AV preview node; no `LoraLoaderModelOnly` remains.
3. **Picker link.** The picker's output 0 is linked into the Extender's `enhancement_model` input, and the picker's `base_url` output is unconnected.
4. **Mode per file.** `enhancement_mode` is exactly `review_first` in file 1 and `automatic` in file 2.
5. **Widget parity.** The Extender's `widgets_values` length equals the widget count declared by `INPUT_TYPES` (derived from source), and the value at each legacy position still maps to the same widget name — the "no legacy field shifts" oracle. `enhancement_approval` is empty, `enhancement_refresh` is `0`, `bulk_randomize_seeds` is `false`.
6. **Blank content.** Every card prompt in `clips_json` is empty and no clip carries local media; `refs_json` carries no populated slot; `scene_brief` and `enhancement_system_prompt` are empty.
7. **Sanitization scan.** The raw text of each file contains no `data:` URI, no base64 blob, no credential-looking token, no absolute user path, no `OPENAI`/`api_key` string, and the parsed `extra` object carries only standard metadata.
8. **No internal node.** Neither file mentions `MiniMaxH3PromptSink`.
9. **Link integrity.** Every entry in `links` names existing node ids and existing slots; every node input that carries a link references an existing link id (the graphs open without a dangling link).

### Dependencies to Mock

- None: the oracle reads repository files only.

### Run Command

```
python -m pytest tests --confcutdir tests -p no:cacheprovider -q --tb=short -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal
python -m pytest tests -m "veryslow and not quarantine" -q
```

## Test Ownership

group: h3-test-workflows
action: create
contracts: AC6 (ready-to-open test graphs)
files: tests/test_h3_test_workflows.py

unit: py-h3-test-workflows
covers: Workflow/H3 PE test 1 - review first.json and Workflow/H3 PE test 2 - automatic.json (node inventory, picker link, native LoRA stack, per-file enhancement mode, widget parity against INPUT_TYPES, blank content, sanitization, no internal sink node, link integrity)
consumers: the operator's Review-first and Automatic test paths; the docs step that describes them; the workflow's pinned-frontend artifact verification
build-units: tests/test_h3_test_workflows.py

**Affected test paths:** `tests/test_h3_test_workflows.py` (mode: add).

## Artifact Verification Requirements

The graphs are also a delivered artifact whose live check is workflow evidence, not a code test:

- **Prerequisites.** Steps 1 and 6 complete; pinned host ComfyUI 0.46.3 and the installed frontend 1.59.6.
- **Ordered operations.** (1) open each graph on an isolated pinned frontend with synthetic inputs; (2) confirm the resolved generation mode and enhancement mode shown by the node; (3) confirm the picker link resolves a model string and the first LoRA row is enabled with the expected strength; (4) confirm both editable regions — the general area with the user brief and the bulk seed control, and Prompt Enhancement with the system prompt — render and are reachable, including at a narrower canvas width; (5) confirm the reference strip and the Final Decode wiring are intact; (6) confirm no prompt text, media, credential or private metadata is present.
- **Validator.** The structural test above plus the visual/reopen check; a render check here is an offline fake-output proof only (live GPU transition A/B is explicitly out of scope for this iteration).
- **Evidence/readback receipt.** The step's completion note carries the two file hashes, the structural test result and the pinned-frontend check result with the frontend version.
- **Stop/rollback point.** Any private content, dangling link, missing picker link or legacy field shift stops the step; rollback is deleting the two files (nothing else references them).
- **Review/approval gate.** Independent review of AC6 against the delivered files before closeout.

## Acceptance Criteria

1. Both graphs open on the pinned frontend with the intended mode resolved and the intended enhancement mode shown, no dangling link and no new node type in the saved graph.
2. The enhancement model arrives through the picker link, the native LoRA stack has the working row enabled at the working strength, and the reference strip plus Final Decode wiring are intact.
3. Both graphs carry completely blank prompt and media content, no credentials and no private metadata; the structural test proves it without opening a host.
4. No legacy widget position shifted: the Extender's widget list maps by position to the current declaration.
5. The Python suite is green with zero failures and zero collection errors.

## Premise references

P-spec-06, P-spec-07, P-spec-16.

## Boundary declaration

Durable/stateful boundary: two new tracked repository files (the workflow documents). They carry no runtime state, no cache path and no credential; opening them in a host creates nothing in the repository. The structural test reads files only.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | the three existing workflow documents under `Workflow/` unmodified; every runtime input schema (`extender.py` untouched by this step) |
| Adds | `tests/test_h3_test_workflows.py` — node inventory, picker link, native LoRA stack and strength, per-file mode, widget parity against the declared order, blank content, sanitization scan, absence of the internal sink node, link integrity |
| Harness-change | none |
| Quarantine | none |

## Rollback

User-visible surface: two new example graphs. Rollback deletes them; the previously shipped graphs are untouched, so no user who already opened a template loses anything, and the node's serialized schema is unaffected in both directions.
