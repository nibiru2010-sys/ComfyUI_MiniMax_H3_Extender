# Step 09 — Installed-host composition record and the versioned live-evidence runs

## Step metadata

- Plan step: 9 (id `CA02-09`)
- Wave: 6
- Complexity: `standard`
- Touches: `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/host-composition/host-composition-probe.py`, `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/host-composition/host-composition-record.md`, `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/host-composition/host-composition-record.json`, `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/live-evidence/frontend-live-evidence.md`, `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/live-evidence/frontend-live-evidence.json`, `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/live-evidence/tokenizer-tail-check.md`, `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/live-evidence/tokenizer-tail-check.json`
- Depends on: 1, 2, 3, 5, 7
- Dependency reason: behavior — the record exercises the real pack: the sink and lazy surface (step 1), the carrier grammar and the pre-seeded proposal record (step 2), the action transaction, the automatic admission and the request identity (step 3), the client's action glue (step 5) and the two example graphs (step 7).

## Objective

Produce the versioned evidence the approved spec's Live evidence declaration requires and that the plan currently has no owner for: a **synthetic host execution record** of the real pack on the installed host (AC1's host-composition case and the linked-input isolation claim), the **isolated headless frontend record** for both example graphs, and the **offline H3 tokenizer tail check** for AC4. This step changes no product file: its deliverables are the records and the reproducible probe driver beside them.

## Implementation Details

This step is artifact verification, not code authorship. It creates no product or test file, declares no `## Test Ownership` group, and never modifies `extender.py`, `prompt_enhancement.py`, `ref2va_independent.py`, `web/extender.js`, `h3_prompt_sink.py` or the workflow assets — if any of them needs a change to pass a case, the step stops and reports the defect to the owning step.

### A. Installed-host composition record (AC1 host-composition case; R1-B4)

**Owner.** The step worker, on the pinned host. **Authority.** The approved spec's AC1 and its Live evidence declaration; the recorded probe's discipline (`reports/host-probe.md`, steps A–H and Findings 1–8).

**Dependency set (declared, as the Live evidence declaration requires):** pinned host ComfyUI 0.46.3 (`execution.py`, `server.py`, `comfy_execution/`); the pack's target registration (`h3_prompt_sink.py`, `__init__.py`); `extender.py`; `prompt_enhancement.py`; `ref2va_independent.py` (the renderer seam the cache-cost leg observes); `web/extender.js` (the prepare/regenerate submission and in-flight lifecycle glue, used here only to derive the API-copy shape); the synthetic API-copy fixture built by the probe; and the two recorded cache-mode receipts (`reports/host-probe-cache-default.json`, `reports/host-probe-cache-classic.json`) that this run re-confirms rather than re-invents. A change to any member invalidates the record until it is re-run.

**Ordered operations.**

1. **Environment.** Preferred: drive the installed host **in-process** (import the pinned host's `execution`/`server` modules from `D:\Comfyui-new-1\ComfyUI` with a scratch `folder_paths` root and the pack on `sys.path`), which needs no port. Where the installed host cannot be driven in-process without a server context, fall back to the probe's form: one isolated instance with `--cpu`, a fixed loopback port, scratch `user`/`output`/`input`/`temp`/db roots, `--disable-all-custom-nodes --whitelist-custom-nodes` set to the pack only, and no `--highvram`. In both forms: no weights, no GPU, no user media, no provider network, and every scratch root disposed afterwards.
2. **Synthetic installed-host graph.** Build the client-shaped API copy of a small graph: the real `MiniMaxH3Extender` node; the real pack-private `MiniMaxH3PromptSink` as the **only** `partial_execution_targets` entry, linked to the Extender's output index 3; a non-lazy reference-video source and a ref-pack source acting as the positive controls; unrelated output nodes and output nodes downstream of the Extender acting as hostile-to-execution decoys; and **hostile recording stand-ins** for the render loaders (H3 checkpoint, LoRA stack, text encoder, VAE, audio VAE, `sigmas` source, `continue_existing_video` source, sampler, decode, export) that log any execution and would otherwise fail the run. Every node gets a `tag` input so each leg bumps its own inputs and a cache hit can never be mistaken for "not requested".
3. **Zero-call leg (provider seam).** Pre-seed a **current complete proposal record** for the synthetic owner in the scratch cache root, then submit `{"kind": "prepare", "scope": "all", "nonce": …}` in the carrier. Prepare must be a zero-provider-call pass, so the isolation run needs no transport at all.
4. **Assertions on that submission.** (a) the sink is admitted as the sole target and the Extender's `h3_extender_state` `ui` payload arrives in the run outputs; (b) targeting the Extender (a non-output node) is rejected `prompt_no_outputs`; (c) the unrelated output node and the downstream output node do not execute; (d) every recording render stand-in logs zero executions **even though every dependency's `tag` was bumped in the same leg**, so the lazy render-only inputs were genuinely unrequested (not merely cached); (e) the reference-video source and ref-pack source **do** execute in the same run, so slot facts, the fingerprint component and the ref-store writes are produced; (f) the Extender's own output is the blocked result, so no sampler/decode/export stand-in runs; (g) a repeated identical submission (same nonce) is observable as a silent cache hit — nothing re-runs and no `ui` is delivered.
5. **One-request leg (in-process transport).** With the same graph and an in-process transport injected at `prompt_enhancement.urllib_transport` (a recorder returning one canned, complete entries response) and a fake `OPENAI_API_KEY` supplied only to the child process environment, submit `{"kind": "regenerate", "scope": "all", "nonce": …}` and assert exactly one transport call, no real network socket opened, one published record whose identity changed, and the same forbidden/positive sets as leg 4. Confirm the credential value never appears in any payload, log line or record.
6. **G′ cache cost.** Reproduce the probe's G′ result on this graph: after the partial pass, an identical **normal** queue re-executes the Extender and everything downstream of it while upstream dependencies stay cached, under both the default and `--cache-classic` mode; record both outcomes.
7. **Record.** Write `host-composition-record.md` (host version, pack commit, dependency set with the exact revisions, environment form used, one pass/fail line and its raw evidence pointer per assertion, and the explicit non-claims) and `host-composition-record.json` (the driver's raw output and the observation tables). Run `host-composition-probe.py` reproduces the record; it lives beside the record and is never imported by the pack.

### B. Isolated headless frontend record (spec Live evidence declaration, first paragraph; R2-N2's graph check)

**Dependency set:** both workflow examples (`Workflow/H3 PE test 1 - review first.json`, `Workflow/H3 PE test 2 - automatic.json`), `web/extender.js`, the node input schema (`extender.py` `INPUT_TYPES` / `RETURN_TYPES`), the native `LLMModelPicker` (`comfyui-nibiru-pack` `packs/llm_model_picker/__init__.py`) and the native model stack (`comfy_extras/nodes_lora_stack.py`).

**Ordered operations.** (1) open each graph on the isolated pinned frontend (1.59.6) with synthetic inputs; (2) confirm the resolved mode and the enhancement mode shown by the node; (3) confirm the picker link resolves a model string, the first `LoadLoraModel` row is enabled at the working strength, and the recorded row shape matches the authored files (step 7 operation 1); (4) confirm every manifest control of the two regions is present, reachable and correctly enabled/disabled on the reference and a narrower canvas width, and that the bulk seed control is disabled with guidance outside the supported path; (5) confirm the reference strip and the Final Decode wiring are intact; (6) confirm no tracked prompt/media/credential/private metadata and exactly one usage note; (7) reopen each file and confirm the resolved API graph is unchanged by opening. Write `frontend-live-evidence.md`/`.json` with one pass/fail row per check, the frontend version and the two file hashes.

### C. Offline H3 tokenizer tail check (AC4, R1-B7)

**Dependency set:** the host's H3 tokenizer assets (tokenizer files only — no encoder weights, no model load) and the pack's text path: `prompt_enhancement.py` (validated entry text, 8,000-character bound), `ref2va_independent.py` (passes the applied prompt to conditioning), `extender.py:2502-2529` (`_remap_numbered_tags`).

**Ordered operations.** (1) take the same 8,000-character synthetic prompt the step-4 encoder-boundary oracle uses (markup-like characters, Unicode, newlines, sparse logical tags, a distinctive tail marker); (2) tokenize it offline through the host's H3 tokenizer with no weights and no network, on CPU; (3) assert the token sequence is stable across a repeat and that the tail marker's tokens are present at the end of the sequence — no truncation, no tail loss; (4) record the tokenizer asset identities, the token count, the tail presence and the repeat result in `tokenizer-tail-check.md`/`.json`. If the tokenizer cannot run without weights, the step records that as a declared limitation with the exact error and stops short of claiming the check (never a fabricated pass).

**Validator.** The three records plus their raw JSON, each naming its dependency set and its exact environment. The records are the spec's "versioned synthetic host execution record" and "versioned pass/fail record"; an unknown dependency change invalidates them (Live evidence declaration).

**Evidence/readback receipt.** The step's completion note carries the three record paths, the host/frontend revisions, the pass/fail table and the disposable-scratch statement.

**Stop/rollback point.** Any product-file change needed to pass a case, any private data on screen or in the record, any real provider/GPU call, or a tokenizer check that would need weights stops the step; rollback is deleting the three record pairs and the probe driver (nothing in the pack references them).

## Files to Create/Modify

| File | Action |
|---|---|
| `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/host-composition/host-composition-probe.py` | create |
| `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/host-composition/host-composition-record.md` | create |
| `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/host-composition/host-composition-record.json` | create |
| `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/live-evidence/frontend-live-evidence.md` | create |
| `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/live-evidence/frontend-live-evidence.json` | create |
| `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/live-evidence/tokenizer-tail-check.md` | create |
| `.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/live-evidence/tokenizer-tail-check.json` | create |

## Artifact Verification Requirements

No code test group and no `## Test Ownership` group belongs to this step: it is an evidence step. Its verification is the readback of the three records against the ordered operations above.

- **Prerequisites.** Steps 1, 2, 3, 5 and 7 complete; pinned host ComfyUI 0.46.3 and frontend 1.59.6; the pack installed in the scratch host.
- **Target and identity.** The worktree commit (recorded in each record), the host and frontend versions, and the dependency set of each record.
- **Owner/authority.** The step worker; the spec's AC1/AC4/AC6 and Live evidence declaration bound every claim. The provider is never called and no credential of the user is read: the fake key exists only in the child process environment of the one-request leg.
- **Validator.** The records' own pass/fail tables plus the raw JSON, read back in full; the host record's forbidden/positive sets must be the `reports/input-classification.md` groups, not a prose list.
- **Evidence/readback receipt.** As stated above.
- **Stop/rollback point.** As stated above.
- **Review/approval gate.** Independent review of the three records against AC1, AC4 and the Live evidence declaration before closeout.

## Acceptance Criteria

1. A versioned installed-host composition record exists for the real pack: sink-only admission, `prompt_no_outputs` rejection of a non-output target, unrelated/downstream outputs unrun, every render-only stand-in unexecuted with bumped inputs, the reference-video and ref-pack positive controls executed, the non-output Extender's `ui` payload delivered, a repeated identical submission observable as a cache hit, the G′ cache cost re-confirmed in both cache modes, and exactly one provider request in the in-process leg.
2. A versioned isolated-headless-frontend record exists for both example graphs, listing every control/region check, the resolved mode, the picker and LoRA resolution, the reopen result and the sanitization result, with the frontend version and file hashes.
3. A versioned offline tokenizer tail record exists (or a declared, evidenced limitation): the 8,000-character prompt with the tail marker tokenizes without truncation, stably, with no weights and no network.
4. No product or test file is modified by this step, no real credential is read, and every scratch root is disposed.
5. The plan set and the pack remain green: the records are additive evidence only.

## Premise references

P-spec-09, P-spec-10, P-spec-11, P-spec-15, P-spec-16.

## Boundary declaration

Explicit N/A runtime boundary: the step writes iteration evidence files only. Its durable consequence is repository content (the records and their probe driver). It performs no product-file change, no network call to the provider, no GPU work and no user-media read; every host, cache and output path it uses is a disposable scratch root.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | every product file, every test module and its verdicts, and the three existing workflow documents unmodified; the recorded probe evidence (`reports/host-probe.md`, `reports/host-probe-report.json`, `reports/host-probe-cache-*.json`, `reports/input-classification.md`) unchanged |
| Adds | none (artifact verification; no test code and no `## Test Ownership` group) |
| Harness-change | none |
| Quarantine | none |

## Rollback

User-visible surface: none — the step ships evidence, not behaviour. Rollback deletes the three record pairs and the probe driver; nothing in the pack references them, and the iteration simply loses the closeout evidence it needed. No host, cache or user file is touched in either direction because every run used disposable scratch roots.
