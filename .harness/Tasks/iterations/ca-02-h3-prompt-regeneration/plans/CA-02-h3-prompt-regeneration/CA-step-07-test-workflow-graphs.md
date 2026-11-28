# Step 07 — Sanitized ready-to-open test workflow graphs

## Step metadata

- Plan step: 7 (id `CA02-07`)
- Wave: 5
- Complexity: `standard`
- Touches: `Workflow/H3 PE test 1 - review first.json`, `Workflow/H3 PE test 2 - automatic.json`, `tests/test_h3_test_workflows.py`
- Depends on: 1, 6
- Dependency reason: behavior — the graphs must serialize the final widget set (step 1) and the final visible hierarchy the frontend presents (step 6).

## Objective

Ship the two sanitized, canvas-openable example graphs the operator can open and use: a linked enhancement-model picker, a native LoRA stack with the working strength, blank prompts and media, the reference and Final Decode wiring of the current working graph, one short usage note, and the correct enhancement mode in each file — with no tracked prompt text, media, credentials or private metadata, and no new node type in the saved graph.

## Implementation Details

### Files: `Workflow/H3 PE test 1 - review first.json`, `Workflow/H3 PE test 2 - automatic.json` (create)

Both are ordinary ComfyUI workflow JSON documents in the shape of the existing graphs (`Workflow/MiniMax_Extender.json` carries the same top-level keys `id`, `revision`, `last_node_id`, `last_link_id`, `nodes`, `links`, `groups`, `config`, `extra`, `version`).

- **Preserved from the working graph** (`Workflow/MiniMax_Extender.json`, node classes as currently saved): the active model loaders, the active LoRA file with its current strength, the `MiniMaxH3Extender` node, the `MiniMaxH3MotionContextDiskFinalDecode` node and its `cache` link, and the AV preview path (the combine node and its inputs). This is the spec's "Preserve the working test graphs' active model, LoRA strength and AV preview path".
- **Model stack replaced by the native stack.** Replace the legacy `LoraLoaderModelOnly` chain with one native `LoadLoraModel` node (`D:\Comfyui-new-1\ComfyUI\comfy_extras\nodes_lora_stack.py:15-59`) whose first row is enabled with the same LoRA file and strength; additional rows may be present and disabled. Rationale: P-spec-07's "native model stack accepts multiple enabled rows and validates installed choices".
  - **Saved row shape is pinned, not assumed (R1-N5).** `LoadLoraModel` is a V3 dynamic-row node: its declarative row template is `lora_name` (combo), `strength` (float) and `enabled` (boolean) (`D:\Comfyui-new-1\ComfyUI\comfy_extras\nodes_lora_stack.py:15-23`), and `execute` reads `row["strength"]`/`row["enabled"]` (`:53-55`). The artifact check below first produces one save from the pinned frontend 1.59.6 and records the exact serialized form of `inputs.loras` in the step's completion note; the two authored files use exactly that form, and `tests/test_h3_test_workflows.py` asserts it (row keys, the first row's `enabled is true`, its `strength` equal to the working graph's strength, and the outer `loras` list length). If the recorded shape disagrees with the authored files, the files are corrected before the step closes — the oracle never guesses the shape.
- **Linked enhancement model.** One `LLMModelPicker` node (`D:\Comfyui-new-1\ComfyUI\custom_nodes\comfyui-nibiru-pack\packs\llm_model_picker\__init__.py:67-96`) with output 0 (`model`, STRING) linked into the Extender's `enhancement_model` input. Output 1 (`base_url`) is left unconnected — the destination is fixed server-side and no base URL is accepted.
- **Extender widget values.** The full current widget list of `MiniMaxH3Extender` (the order declared by `INPUT_TYPES`, `extender.py:5961-6239`, plus the appended `bulk_randomize_seeds` from step 1) with documented defaults; `enhancement_mode` is `review_first` in file 1 and `automatic` in file 2; `enhancement_refresh` is `0` (the inert integer, never displayed); `enhancement_approval` is `""`; `bulk_randomize_seeds` is `false`; `scene_brief`, `enhancement_system_prompt` and every card prompt are empty; `clips_json`/`refs_json` carry the default empty structure with no local media references.
- **One usage note node (R1-N4).** Each graph carries exactly one ComfyUI `Note` node with fixed, short usage text (what the file is for: set the picker, fill the brief and the card prompts, then use Prepare / Regenerate / Approve for file 1 or Run for file 2). The text is authored here, contains no prompt or media content, no credential and no private metadata, and is the "brief usage notes" the spec's Files Affected row promises. The structural oracle asserts exactly one `Note` node per file with a non-empty bounded body and treats it as the only allowed text-carrying node.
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
2. **Required nodes.** Each graph contains exactly one `MiniMaxH3Extender`, one `LLMModelPicker`, one `LoadLoraModel`, one `MiniMaxH3MotionContextDiskFinalDecode`, the AV preview node and exactly one `Note`; no `LoraLoaderModelOnly` remains.
3. **Native LoRA row shape.** The `LoadLoraModel` node's `inputs.loras` is a non-empty list whose rows carry exactly the pinned keys (`lora_name`, `strength`, `enabled`); at least one row has `enabled is true` and its `strength` equals the working graph's strength; the recorded 1.59.6 serialization shape from the artifact check matches.
4. **Picker link.** The picker's output 0 is linked into the Extender's `enhancement_model` input, and the picker's `base_url` output is unconnected.
5. **Mode per file.** `enhancement_mode` is exactly `review_first` in file 1 and `automatic` in file 2.
6. **Widget parity.** The Extender's `widgets_values` length equals the widget count declared by `INPUT_TYPES` (derived from source), and the value at each legacy position still maps to the same widget name — the "no legacy field shifts" oracle. `enhancement_approval` is empty, `enhancement_refresh` is `0`, `bulk_randomize_seeds` is `false`.
7. **Blank content.** Every card prompt in `clips_json` is empty and no clip carries local media; `refs_json` carries no populated slot; `scene_brief` and `enhancement_system_prompt` are empty; the only non-empty text in either file is the single `Note` body, and it is bounded and matches the authored usage text (no prompt, media path or credential in it).
8. **Sanitization scan.** The raw text of each file contains no `data:` URI, no base64 blob, no credential-looking token, no absolute user path, no `OPENAI`/`api_key` string, and the parsed `extra` object carries only standard metadata.
9. **No internal node.** Neither file mentions `MiniMaxH3PromptSink`.
10. **Link integrity.** Every entry in `links` names existing node ids and existing slots; every node input that carries a link references an existing link id (the graphs open without a dangling link).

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
covers: Workflow/H3 PE test 1 - review first.json and Workflow/H3 PE test 2 - automatic.json (node inventory including the single usage `Note`, picker link, native LoRA stack and its pinned row shape, per-file enhancement mode, widget parity against INPUT_TYPES, blank content, sanitization, no internal sink node, link integrity)
consumers: the operator's Review-first and Automatic test paths; the docs step that describes them; the workflow's pinned-frontend artifact verification
build-units: tests/test_h3_test_workflows.py

**Affected test paths:** `tests/test_h3_test_workflows.py` (mode: add).

## Artifact Verification Requirements

The graphs are also a delivered artifact whose live check is workflow evidence, not a code test:

- **Prerequisites.** Steps 1 and 6 complete; pinned host ComfyUI 0.46.3 and the installed frontend 1.59.6.
- **Ordered operations.** (1) record the pinned-frontend serialization of one `LoadLoraModel` save (the row shape the files must use); (2) open each graph on an isolated pinned frontend with synthetic inputs; (3) confirm the resolved generation mode and enhancement mode shown by the node; (4) confirm the picker link resolves a model string and the first LoRA row is enabled with the expected strength; (5) confirm both editable regions — the general area with the user brief and the bulk seed control, and Prompt Enhancement with the system prompt — render and are reachable, including at a narrower canvas width; (6) confirm the reference strip and the Final Decode wiring are intact; (7) confirm the single usage `Note` renders its text and that no prompt text, media, credential or private metadata is present; (8) run the **offline fake-output render proof** the AC6 clause names: with the graphs' resolved wiring driven through the independent renderer seam on synthetic inputs and fake sampled output (no GPU, no weights, no provider), confirm the conditioning/decode/export path resolves and produces the expected fake artifact — this is the only render verification this iteration performs.
- **Validator.** The structural test above plus the visual/reopen check and the offline fake-output proof; live GPU transition A/B is explicitly out of scope for this iteration.
- **Evidence/readback receipt.** The step's completion note carries the two file hashes, the recorded `LoadLoraModel` row shape from operation 1, the structural test result, the pinned-frontend check result with the frontend version, and the offline fake-output proof result.
- **Stop/rollback point.** Any private content, dangling link, missing picker link, legacy field shift or a recorded LoRA row shape that disagrees with the authored files stops the step; rollback is deleting the two files (nothing else references them).
- **Review/approval gate.** Independent review of AC6 against the delivered files before closeout.

## Acceptance Criteria

1. Both graphs open on the pinned frontend with the intended mode resolved and the intended enhancement mode shown, no dangling link and no new node type in the saved graph.
2. The enhancement model arrives through the picker link, the native LoRA stack has the working row enabled at the working strength with the pinned serialized row shape, and the reference strip plus Final Decode wiring are intact.
3. Both graphs carry completely blank prompt and media content, one short authored usage note, no credentials and no private metadata; the structural test proves it without opening a host.
4. No legacy widget position shifted: the Extender's widget list maps by position to the current declaration.
5. The offline fake-output render proof completes through the graphs' resolved wiring with fake sampled output and no GPU, no weights and no provider.
6. The Python suite is green with zero failures and zero collection errors.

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
| Adds | `tests/test_h3_test_workflows.py` — node inventory including the single usage `Note`, picker link, native LoRA stack and its pinned row shape, per-file mode, widget parity against the declared order, blank content, sanitization scan, absence of the internal sink node, link integrity |
| Harness-change | none |
| Quarantine | none |

## Rollback

User-visible surface: two new example graphs. Rollback deletes them; the previously shipped graphs are untouched, so no user who already opened a template loses anything, and the node's serialized schema is unaffected in both directions.
