# Step 01 — Prompt-only host seam: pack-private sink, lazy split and node surface

## Step metadata

- Plan step: 1 (id `CA02-01`)
- Wave: 1
- Complexity: `frontier`
- Touches: `h3_prompt_sink.py`, `__init__.py`, `extender.py`, `tests/test_h3_prompt_composition.py`, `tests/test_prompt_enhancement_flow.py`
- Depends on: none
- Dependency reason: —

## Objective

Give the pack a prompt-only execution target the host actually admits — a pack-private `OUTPUT_NODE` sink that exists only in a submitted API prompt — make the eleven render-only Extender inputs requestable on demand so a prompt-only pass can leave them unresolved, and append one bulk-seed policy widget without moving any existing socket or widget position. A normal Queue must resolve exactly what it resolves today.

This step proves the **pack-side** half of that seam (node contract, registration, the API-copy shape the client writes, the lazy hook's request set). The host's own admission, exclusion, `ui`-delivery and cache behaviour is **not** modelled here: it is asserted on the installed host by step 09's versioned composition record, which is the owner of AC1's host-composition case (R1-B4).

## Implementation Details

### File: h3_prompt_sink.py (create)

Pack-internal node module, sibling of the existing pack modules (`node.py`, `prompt_bridge.py`, `reference_bridge.py`):

- Class `MiniMaxH3PromptSink` with:
  - `INPUT_TYPES()` → `{"required": {"state": ("STRING", {"forceInput": True, "tooltip": <pack-internal wording>)}}`. Exactly one consumer input, socket-only (`forceInput`), so the input carries no widget, no combo value and no default that could ever be serialized; `state` is never dereferenced.
  - `OUTPUT_NODE = True` — the host admits a `partial_execution_targets` entry only for a node whose class declares `OUTPUT_NODE`; a non-output target is rejected `prompt_no_outputs` (P-spec-02, P-spec-09).
  - `RETURN_TYPES = ()` and `RETURN_NAMES = ()` — no downstream consumers, nothing to cache downstream.
  - `FUNCTION = "consume"`; `CATEGORY = "MiniMax H3"`; `DEV_ONLY = True`, which the host reports as `dev_only` (`D:\Comfyui-new-1\ComfyUI\server.py:879-880`) and the installed frontend uses for its add-node `skip_list`, so the node is hidden from the add-node menu and search unless dev mode is on (spec "Files Affected" row 5).
  - `DESCRIPTION` stating it is pack-internal, has no side effects and is never part of a saved workflow.
  - `consume(self, state)` → `{}`: no outputs, no read of `state`, no cache/store/network/log-state write.
- Module `NODE_CLASS_MAPPINGS = {"MiniMaxH3PromptSink": MiniMaxH3PromptSink}` and `NODE_DISPLAY_NAME_MAPPINGS` with the pack-private display name (the display name is what the spec's "pack-private display name and description" row requires).

### File: __init__.py (modify)

- Add the module import beside the existing imports (`__init__.py:3-26`) and merge its two mappings into `NODE_CLASS_MAPPINGS` (`__init__.py:28-35`) and `NODE_DISPLAY_NAME_MAPPINGS` (`__init__.py:37-44`).
- Unchanged: `__version__` (`__init__.py:1`), `WEB_DIRECTORY` (`__init__.py:46`), `__all__` (`__init__.py:48-53`). No version bump — release versioning is a separate decision (see step 08).

### File: extender.py (modify)

1. **Eleven lazy flags.** Add the `"lazy": True` attribute to exactly these inputs and to no others; every other attribute (type, default, `forceInput`, `tooltip`) stays byte-identical so `/object_info` shape and saved positional arrays do not move:
   - required: `clip` (`extender.py:5969`), `vae` (`extender.py:5970`);
   - optional: `audio_vae` (`extender.py:6070`), `ref_video_fps_1` (`extender.py:6106`), `ref_video_audio_1` (`extender.py:6113`), `ref_video_fps_2` (`extender.py:6127`), `ref_video_audio_2` (`extender.py:6134`), `ref_video_fps_3` (`extender.py:6148`), `ref_video_audio_3` (`extender.py:6155`), `sigmas` (`extender.py:6175`), `continue_existing_video` (`extender.py:6183`).
   - Leave `model` (`extender.py:5962-5968`) and `fl2va_model` (`extender.py:6062-6069`) exactly as they are — they are the two inputs that are already lazy.
   - This is the classification set from `reports/input-classification.md:26-31` and `:41`; it is the same eleven names AC8 enumerates.

2. **Append the bulk-seed policy widget.** New optional entry `bulk_randomize_seeds`: `BOOLEAN`, `default False`, tooltip stating that it is a workflow-scoped override for the next actual render only, is never a proposal input and never enters the proposal identity. It is the **last** entry of `optional`, immediately after `enhancement_approval` (`extender.py:6232-6238`), so `widgets_values` grows by one trailing position and no legacy position moves (append-only precedent: `extender.py:6190-6192`, `CHANGES.md:29`; carrier keeps its own existing position per the approved spec).
   - The value is serialized in `widgets_values`, which is what makes the toggle survive a workflow reload (step 06 binds the control; step 07 carries the value in both example graphs).

3. **`check_lazy_status`** (`extender.py:6260-6284`) — rewrite with an explicit parameter for every lazy input (existing `model`/`fl2va_model` defaults keep the `_LAZY_UNCONNECTED` sentinel from `extender.py:155`). Required behaviour, per input:
   - `model` / `fl2va_model`: unchanged — request the mode-selected one when its value is `None`, request nothing when it is `_LAZY_UNCONNECTED` or a resolved value.
   - each of the eleven: request the name **only** when its value is `None`. That is the host's linked-but-unresolved signal: `get_input_data` calls `mark_missing()`, which sets `input_data_all[x] = (None,)` and records the key as missing (`D:\Comfyui-new-1\ComfyUI\execution.py:176-195`). Never request a name whose value is the `_LAZY_UNCONNECTED` sentinel: such a key is absent from the submitted prompt, and the host raises `NodeInputError` ("there is no input to that node at all") when a requested name is not a link in the submitted node (`D:\Comfyui-new-1\ComfyUI\comfy_execution\graph.py:135-141`).
   - This makes a normal Queue resolve every one of the eleven exactly as today's non-lazy resolution would (`reports/input-classification.md:41`): adding the flags alone skips nothing.
   - **Action-mode skipping is deliberately not in this step.** Requesting none of the eleven for a prompt-only pass needs the carrier grammar (step 02) and lands in step 03; until then no client writes an action envelope, so no run can observe the difference.

4. Keep `extend()`'s signature (`extender.py:6934-6970`) free of the bulk-seed parameter in this step: it is added together with the renderer plumbing in step 04 (the AST render-input pin in `tests/test_prompt_enhancement_flow.py` couples the extender mapping and `ref2va_independent.run`'s signature, so the two must change in one step).

### File: tests/test_h3_prompt_composition.py (create)

Module loading: AST-plus-namespace loading as used by `tests/test_prompt_enhancement_flow.py` (`build_namespace()` at `:293-375`, `module_tree()` at `:219`) and `tests/test_prompt_enhancement_render.py` (`host_namespace()` at `:973`, `load_seam()` at `:114`), so the pack modules are exercised without importing `comfy`.

### File: tests/test_prompt_enhancement_flow.py (modify — mechanical pin amendment only)

This step owns **one** mechanical amendment in this module; everything else in it must remain unmodified:

- `test_input_types_socket_order_pin` (`tests/test_prompt_enhancement_flow.py:1761-1813`): the module constant `NEW_INPUT_ORDER` (compared at `:1795`) gains `bulk_randomize_seeds` as its last member, plus one assertion that the new entry is a `BOOLEAN` with `default False`. `PINNED_REQUIRED_ORDER` and `PINNED_OPTIONAL_ORDER` must stay untouched — they are the compatibility assertion that no legacy position moved.
- The render-input pin (`:1612-1756`) must stay green **unmodified** in this step: `render_inputs` is not changed here.
- Step 03 owns a second amendment (the superseded Automatic-reuse assertion) and step 04 a third (the render-input key); the two later steps are serialized after this one, so the file has one owner per wave.

## Files to Create/Modify

| File | Action |
|---|---|
| `h3_prompt_sink.py` | create |
| `__init__.py` | modify |
| `extender.py` | modify |
| `tests/test_h3_prompt_composition.py` | create |
| `tests/test_prompt_enhancement_flow.py` | modify (one mechanical pin amendment) |

## Unit Test Requirements

Test type: `unit`; speed `fast`; determinism `deterministic`; no markers. Python, `--confcutdir tests` (see `pytest.ini`). No ComfyUI server, no provider, no GPU, no H3 weights, no user media.

### Test Scenarios

1. **Sink contract.** The sink class declares `OUTPUT_NODE is True`, `DEV_ONLY is True`, empty `RETURN_TYPES`/`RETURN_NAMES`, `FUNCTION == "consume"`, and exactly one required input `state` that is a `STRING` with `forceInput` true and with no widget-producing shape (no combo, no default). `consume()` returns an empty result and touches no file, no environment and no module state.
2. **Registration.** `__init__`'s exported `NODE_CLASS_MAPPINGS` contains `MiniMaxH3PromptSink`, `NODE_DISPLAY_NAME_MAPPINGS` contains a display name for it, and `WEB_DIRECTORY == "./web"`; the pre-existing mapping keys are all still present (no key removed or renamed).
3. **Pack-side composition shape (not a host model).** The fixture builds the **client-shaped API copy** the frontend will submit — the real Extender node entry plus exactly one `MiniMaxH3PromptSink` entry whose single `state` input is a link to the Extender's output index 3, and a `partial_execution_targets` list naming only that sink id — and asserts the pack-side facts that copy depends on: the sink class is the real `MiniMaxH3PromptSink`, it declares `OUTPUT_NODE is True`, the Extender declares `OUTPUT_NODE is False` (`extender.py:6258`) and is therefore never a legal target, output index 3 is the `status` STRING (`extender.py:6247-6255`), and the sink exposes no serializable input value. It does **not** assert host admission, `prompt_no_outputs`, output exclusion, `ui` delivery or cache hits: those are asserted against the installed host by step 09's composition record (AC1), because a fixture that models those rules proves only its own model (R1-B4).
4. **Non-action resolution of the eleven (AC8 half).** For Ref2VA and for FL2VA separately, `check_lazy_status` with no action carrier and with every one of the eleven arriving as `None` requests exactly those eleven names (plus the mode-selected model name when it is `None`), and with every one arriving as `_LAZY_UNCONNECTED` requests none of them. A resolved value requests nothing. Assert the requested name set is exactly the classification set of `reports/input-classification.md` minus `model`/`fl2va_model`.
5. **Widget order.** `INPUT_TYPES()` required and optional key order equals the pre-change order plus exactly one trailing `bulk_randomize_seeds`; the eleven inputs gained `lazy` and nothing else changed in their declarations.

### Dependencies to Mock

- `comfy.samplers.SAMPLER_NAMES` / `SCHEDULER_NAMES` stubs, `REF_PACK_TYPE` / `PROMPT_PACK_TYPE` sentinels, `_state_json` / `_default_clip` / `_refs_json` / `_empty_refs` (as in `tests/test_prompt_enhancement_flow.py:1766-1783`).
- No filesystem writes outside `tmp_path`; no network; no host process.

### Run Command

```
python -m pytest tests --confcutdir tests -p no:cacheprovider -q --tb=short -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal
python -m pytest tests -m "veryslow and not quarantine" -q
```

## Test Ownership

group: h3-prompt-host-composition
action: create
contracts: AC1 (pack-side half: sink contract, registration, the API-copy target shape), AC8 (non-action resolution half)
files: tests/test_h3_prompt_composition.py

group: ca01-flow-node-surface-pin
action: modify
contracts: AC8 (widget-order compatibility)
files: tests/test_prompt_enhancement_flow.py

unit: py-h3-prompt-host-composition
covers: h3_prompt_sink.py (sink node contract and registration), extender.py INPUT_TYPES eleven lazy flags plus the appended bulk-seed widget, check_lazy_status non-action request-all and sentinel safety, the client-shaped API-copy target shape
consumers: the Extender node's normal Queue path in Ref2VA and FL2VA, the pack's node registration surface, the prompt-only submission path added in steps 03/05, the installed-host composition record of step 09
build-units: tests/test_h3_prompt_composition.py

unit: py-ca01-flow-node-surface
covers: extender.py INPUT_TYPES required/optional order pin and the appended widget position
consumers: legacy saved workflows and every existing Extender flow test
build-units: tests/test_prompt_enhancement_flow.py

**Affected test paths:** `tests/test_h3_prompt_composition.py` (mode: add), `tests/test_prompt_enhancement_flow.py` (mode: amend-mechanical).

## Acceptance Criteria

1. A pack-private sink class exists and is registered: `OUTPUT_NODE is True`, `DEV_ONLY is True`, one socket-only consumer input, no outputs, no side effect.
2. The pack-side composition fixture proves the client-shaped target: the real sink is the only `partial_execution_targets` entry, it links the Extender's `status` output (index 3), the Extender itself is not an output node, and the sink carries no serializable input value. Host admission, target rejection, output exclusion, `ui` delivery and the cache-hit fact are proven by step 09's installed-host record, not modelled here.
3. With no action carrier, `check_lazy_status` requests each of the eleven newly-lazy inputs when it is `None` and never when it is absent, so a normal Queue resolves all eleven exactly as today (Ref2VA and FL2VA both asserted).
4. Every pre-existing required/optional input keeps its position and declaration; exactly one new trailing widget exists and it loads with `False` in a legacy graph that omits it.
5. The whole Python suite is green with zero failures and zero collection errors, and the JavaScript suite is untouched and green.

## Premise references

P-spec-02, P-spec-09, P-spec-10, P-spec-12.

## Boundary declaration

Durable/stateful boundary: the pack's node-registration surface (`__init__.py` mappings), the node's declared input schema, which legacy saved workflows bind positionally, and the appended `bulk_randomize_seeds` value that a saved workflow now serializes. The sink opens no file, no cache entry and no network path; no runtime state is persisted by this step.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | `tests/test_prompt_enhancement_flow.py::test_input_types_socket_order_pin` — mechanical: the `NEW_INPUT_ORDER` constant gains one trailing member and one type/default assertion; the pinned legacy orders and the semantic intent (no legacy position moved) stay valid |
| Replaces | none |
| Preserves | `tests/test_prompt_enhancement_flow.py::test_extend_call_site_and_render_input_pin` (render-input mapping untouched in this step), every other Python test module, and all seven existing `tests/*.test.mjs` suites; the render behaviour of a normal Queue is preserved byte-for-byte |
| Adds | `tests/test_h3_prompt_composition.py` — sink contract and registration; the client-shaped API-copy target shape and the pack-side facts it depends on (real sink class, Extender non-output, output-3 `status` link, no serializable sink input); non-action request-all and sentinel-safety of `check_lazy_status` for Ref2VA and FL2VA; INPUT_TYPES order-preservation with one appended widget |
| Harness-change | none (the AST/namespace loading pattern is copied from existing fixtures, not extracted into shared helpers) |
| Quarantine | none |

## Rollback

User-visible surface: the node gains one native boolean (`bulk_randomize_seeds`) and the eleven inputs become lazy. The boolean is a **visible native widget row** from this step until step 06 hides and replaces it in wave 4; it is never "hidden" by this step. Reverting is a normal `git revert` of the step commit: no saved workflow stores the new widget, no cache format changes, and no existing graph depends on the sink. If the appended widget had to be withdrawn after release, a legacy graph that already stored its value still loads (the value becomes an ignored positional tail), so the revert is data-safe.
