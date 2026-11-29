# Step 14 — FL2VA example graphs, the structural oracle and the documentation

## Step metadata

- Plan step: 14 (id `CA03-14`)
- Wave: 4 (example workflows and documentation)
- Complexity: `standard`
- Touches: `Workflow/H3 FL2VA PE test 1 - review first.json`, `Workflow/H3 FL2VA PE test 2 - automatic.json`, `tests/test_h3_test_workflows.py`, `README.md`, `CHANGES.md`
- Depends on: steps 09 and 12
- Dependency reason: `behavior` — the graphs and the docs describe delivered backend admission and frontend states
- Parallel: none (level A of wave 4)

## Objective

Ship the two FL2VA example graphs a user can actually open — FL2VA generation mode, the FL2VA model input wired, Motion off, Full Batch, one enhancement mode per file, the modern guide container present and everything authored left blank — prove them structurally with an additive oracle, and document the delivered behaviour (including its costs, limits and the explicit non-goals) without touching the existing Ref2VA pair or any of its pinned assertions.

## Implementation Details

### Files: Workflow/H3 FL2VA PE test 1 - review first.json, Workflow/H3 FL2VA PE test 2 - automatic.json (create)

1. **Provenance of the shape.** Both graphs are new, sanitized files modelled on the existing pair's structure (same Extender node class, same AV preview / Final Decode wiring, the native `LoadLoraModel` stack with one enabled row, a usage note node, blank prompts and media) with exactly the differences FL2VA requires:
   - `generation_mode` widget value `fl2va`;
   - the optional `fl2va_model` input linked to an FL2VA-capable model source node included in the graph, and the Ref2VA `model` input left unwired where the FL2VA path does not need it;
   - `motion_context` `false`; `run_mode` `full_batch`; `refine_enabled` `false`; `first_source` manual;
   - `enhancement_mode` `review_first` (file 1) and `automatic` (file 2), and nothing else different between the two files;
   - `clips_json` carrying two clips with the modern container `{"guide_schema": 2, "guides": []}` and blank `prompt`, `first_frame: null`, `last_frame: null` — the graphs ship **no media and no guide rows** (review finding R1-N1: the shipped sanitized templates carry an empty container, and the timed-guide payload is proven by the lane's generated variant, not by shipped private-looking rows), so the guide rows are created by the user or by the isolated lane's derived variant;
   - one short usage-note node whose only authored text says: set the LLM Model Picker to one of your provider's models; fill the scene brief and one prompt per clip; optionally load First/Last and add up to three image guides per clip with **+ Add Guide**, choosing **Fixed** or **PE chooses** and setting the authored frame index; use Prepare, review the frames and prompt, then Approve and generate; the file ships with no prompts, no media and no credentials.
2. **No private content.** No prompt, no media reference, no local path, no credential, no model identifier of a private provider, no internal sink node, no Notebook/asset metadata. Every widget array matches its class's declared widget list in the declared order (no legacy positional shift).
3. The existing pair (`Workflow/H3 PE test 1 - review first.json`, `Workflow/H3 PE test 2 - automatic.json`) is **not modified**.

### File: tests/test_h3_test_workflows.py (modify — additive only)

4. Add, without changing any existing constant, parametrization or test: `FL2VA_GRAPH_SPECS` (path, mode, usage-note text for the two new files), `FL2VA_MODE_IDS`, `load_fl2va_graph(mode)`, and these new tests, each parametrized over the new pair:
   - `test_fl2va_graph_parses_with_the_standard_top_level_shape`
   - `test_fl2va_required_node_inventory` (the Extender, the model source, the LoRA stack, Final Decode, the note)
   - `test_fl2va_mode_and_scope_per_file` (`generation_mode == "fl2va"`, `motion_context is False`, `run_mode == "full_batch"`, `refine_enabled is False`, `first_source == "manual"`, `enhancement_mode` per file)
   - `test_fl2va_model_input_is_linked_and_picker_is_shared` (the `fl2va_model` link resolves, and the enhancement model picker keeps its own single link)
   - `test_fl2va_extender_widgets_match_the_declared_order` (the same declared-widget parity the existing test performs, asserted against the **same** `extender_input_types()` source so a widget-list change cannot desynchronize the two pairs)
   - `test_fl2va_guide_container_and_blank_authored_state` (`guide_schema: 2` present, `guides` empty, blank prompts, null First/Last, clip count)
   - `test_fl2va_sanitization_scan_and_note_text` (no credential/path/media markers, exactly one note, the note's text)
   - `test_fl2va_link_integrity` and `test_fl2va_final_decode_and_av_preview_wiring`
   - `test_fl2va_pair_differs_only_in_mode_and_note`.
5. The existing tests — including `test_enhancement_mode_and_scope_per_file`, which pins `generation_mode == "ref2va"` for the old pair — are left byte-identical (see plan-index decision D-7).

### Files: README.md, CHANGES.md (modify)

6. **README.md** — one new section, placed before the existing prompt-enhancement section, covering: what FL2VA prompt enhancement is (one provider pass for the schedule and the text), the supported surface (FL2VA, Full Batch, manual First, First-only/Last-only/both/guides-only/no imagery, up to three guides per clip at least 17 frames apart, fixed + PE-chosen ownership), the review-first flow (Prepare → read the exact frames and prompt → Regenerate one or all → Approve with no second online call) and the Automatic flow (a deliberate Run prepares and renders only on validated success), **what each click spends stated per state so a reader can tell a fresh request from a reuse**: Prepare on a changed fingerprint or a newly eligible clip = 1 request (supplement), Prepare on a complete current record = **0 requests** (reuse), Regenerate one/all = 1 request per click, Automatic Run = 1 request, Approve = 0, Resume = 0 provider requests (it resumes a committed snapshot); the two no-video lines and their causes, the guide timing rules (authored vs proposed vs applied, Fixed pinning), Copy being clipboard-only, Resume's one-shot/snapshot binding, the two new example graphs, and the explicit refusals (Previous Clip First source, Continue Existing Video, a connected Prompt Pack, an active Latent Refine, a non-Full-Batch run mode) plus the stated limits (downgrading a modern project is unsupported; the Ref2VA Motion On exclusion; no multi-clip scheduling, hybrid Ref2VA guides, First-from-Previous or provider batching). One Features bullet is added at the top-level list. The shipped graphs' blank guide container is stated plainly, with the two ways to add guides (the UI, or the lane's generated variant).
7. **CHANGES.md** — a new section recording: the modified files (`extender.py`, `prompt_enhancement.py`, `fl2va_engine.py`, `web/extender.js`), the new files (the two example graphs, the new test modules, the two offline lanes and their hosts), the two superseded test expectations and their successors, the six replaced dispositions and the two declared mechanical amends (each blocked on the D-1a spec correction and re-binding), the FL2VA enablement superseding "FL2VA is always refused", the bounded carrier extension, the provenance migration (one-time, idempotent) and its `unknown` failure direction, the applied-frame commit in the manifest, and the explicit non-changes (no `PROJECT_FORMAT_VERSION` bump, no new dependency, no new public endpoint, no Ref2VA behaviour change beyond prose tolerance in the shared parser, no Motion-On change for Ref2VA). Known limitations are stated honestly.
8. Neither file rewrites a merged attribution row or an earlier section's history.

## Files to Create/Modify

| File | Action |
|---|---|
| `Workflow/H3 FL2VA PE test 1 - review first.json` | create |
| `Workflow/H3 FL2VA PE test 2 - automatic.json` | create |
| `tests/test_h3_test_workflows.py` | modify |
| `README.md` | modify |
| `CHANGES.md` | modify |

## Unit Test Requirements

Categorization: TestType `unit` for the structural graph oracle (it parses JSON from disk); Speed `fast`; Determinism `deterministic`; no quarantine. The README/CHANGES changes are non-code artifacts: their verification is a review against the delivered behaviour (below), not an automated test.

### RED first (required before any implementation)

1. Author the additive oracle first with the two new spec entries pointing at files that do not exist yet; run `python -m pytest tests/test_h3_test_workflows.py -q -k fl2va` and record RED: `FileNotFoundError` for both graph paths (the oracle exists and fails only because the artifacts are missing).
2. Create the graphs, then confirm GREEN and that the pre-existing tests in the module (including the Ref2VA pair's pins) still pass untouched.
3. Write the docs last, after the delivered behaviour is stable, so the text describes what exists.

### Test Scenarios

1. **Parse and inventory.** Both new graphs parse with the standard top-level shape and carry the required node inventory with types matching their authored classes.
2. **Scope per file.** `generation_mode == "fl2va"`, `motion_context is False`, `run_mode == "full_batch"`, `refine_enabled is False`, `first_source == "manual"`, and `enhancement_mode` equals `review_first` / `automatic` per file; both values are members of `pe.MODES`.
3. **Model wiring.** The `fl2va_model` input link resolves to a real node in the graph with a compatible type; the enhancement model picker keeps exactly one link and no free-text model value.
4. **Widget parity.** Every node's widget array matches its class's declared widget list in the declared order, asserted against the live `extender_input_types()` so the two example pairs cannot drift from the code independently.
5. **Blank/authored state.** `guide_schema: 2` is present with an empty `guides` array, every clip's `prompt` is empty, `first_frame`/`last_frame` are null, the scene brief and the system prompt are empty, and the clip count is as specified.
6. **Sanitization.** No credential-shaped string, no absolute or relative path, no data URL, no embedded media, no private-provider model identifier and no internal sink node; exactly one note with the specified text.
7. **Link integrity and AV wiring.** Every link's origin/target exist with matching types, and the Final Decode / AV preview chain is intact.
8. **Pair minimality.** The two FL2VA graphs differ only in `enhancement_mode` and the usage-note text.

### Dependencies to Mock

None. The oracle reads the shipped JSON from disk and the node's `INPUT_TYPES` declaration (through the module's existing host-free extraction), with no browser, server, provider or GPU.

### State Verification

No state: the oracle is read-only over the repository artifacts.

### Run Command

```
python -m pytest tests/test_h3_test_workflows.py -q
python -m pytest tests -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal -q
python -m pytest tests -m "veryslow and not quarantine" -q
```

Every gate run above follows the isolated-environment and clean-commit-identity rules that step 15 states for all lanes (R1-B13): an isolated child home/cache/temp root, no credential in the child, `H3_EXTENDER_SOURCE` pointed at the clean worktree, and a receipt that names the commit it ran against. A run from a dirty workspace is not a gate receipt.

## Test Ownership

group: fl2va-example-workflows
action: modify
contracts: A6 (the graphs the lane opens), A7 (the synthetic templates named by the receipts), the spec's `Test artifacts` statement
files: tests/test_h3_test_workflows.py

unit: py-h3-test-workflows
covers: the two new FL2VA example graphs (node inventory, scope per file, model wiring, widget parity, blank authored state, sanitization, link integrity, pair minimality)
consumers: the browser lane (13) opens the shipped templates and derives its timed-guide variant in the temp root; the A3 offline lane (16) opens the shipped Review-first template; the docs cite the pair (this step); the evidence step (15) cites the artifact hashes
build-units: tests/test_h3_test_workflows.py

**Affected test paths:** `tests/test_h3_test_workflows.py` (mode: add).

## Acceptance Criteria

1. Two new sanitized FL2VA example graphs exist, one Review first and one Automatic, opening in their authored modes with FL2VA selected, Motion off, Full Batch and refinement off.
2. The `fl2va_model` input is wired, the enhancement model picker keeps its single link, and the Extender's widget arrays match the live declared order in both graphs.
3. The modern guide container is present (`guide_schema: 2`, empty `guides`) and every authored prompt, brief, system prompt, First and Last is blank; no credential, path, media or private model identifier appears.
4. The structural oracle is additive: every pre-existing test in `tests/test_h3_test_workflows.py`, including the Ref2VA pair's `generation_mode == "ref2va"` pin, is unmodified and green.
5. README.md documents the delivered FL2VA behaviour, its click costs, its refusals, its limits and the two example graphs; CHANGES.md records the file list, the two superseded parser expectations, both declared mechanical amends, the six replaced dispositions, the migration and the explicit non-changes.
6. The Python suite is green with zero failures and zero collection errors.

## Premise references

G12/G14 (the payload the graphs carry), G6/G7 (the FL2VA enablement and dispatch the graphs exercise), the existing pair's structure (`tests/test_h3_test_workflows.py:168-175` specs and its pinned assertions at `:591-606`, `:612-…`). Spec: `## Outcome and scope` (a user opens either FL2VA test workflow), `## Test lifecycle and gates` ("Test artifacts: two synthetic workflow templates (Review first and Automatic) with no private content"), A6, A7; plan-index decision D-7 (the additive-graph reading).

## Boundary declaration

Durable/stateful boundary: **the shipped example artifacts themselves** (two JSON graph files under `Workflow/`) and the two documentation files. The graphs write nothing at parse time; they are read-only fixtures for the user and the oracle. The documentation is prose. No cache root, environment variable, service or provider is touched by this step.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | every pre-existing test in `tests/test_h3_test_workflows.py` (including `test_enhancement_mode_and_scope_per_file`'s `generation_mode == "ref2va"` pin for the old pair, `test_the_two_graphs_differ_only_in_mode_and_note`, the widget-order pin and every sanitization/link test), the two existing Ref2VA graph files byte-for-byte, and every earlier README/CHANGES section |
| Adds | the FL2VA graph specs and the nine additive structural tests listed above; the README section and Features bullet; the CHANGES section |
| Harness-change | none |
| Quarantine | none |

## Rollback

Deleting the two new graphs and reverting the additive oracle and the two documentation sections leaves the existing Ref2VA pair and every pinned assertion untouched; nothing in the product reads these files at runtime, so no behaviour changes. The docs revert with their sections and no earlier history is rewritten.
