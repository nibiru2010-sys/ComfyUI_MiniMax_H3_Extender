# Host probe evidence — prompt-only target admission (CA-02, E2)

Recorded 2026-11-28 against pinned ComfyUI **0.46.3** (`D:\Comfyui-new-1\ComfyUI`) on an isolated instance: `--cpu`, port 8192, loopback only, scratch user/db/output/input/temp dirs, `--disable-all-custom-nodes --whitelist-custom-nodes probe_h3_sink`. No models, no GPU, no media, no provider call, no user data. The scratch node pack and scratch server data were deleted after the run; the raw driver output is kept beside this file as `host-probe-report.json`.

Synthetic graph: `PSource` (linked string) → `PConsumer`; `PRenderOnly` (render-only stand-in) → lazy input of `PConsumer`; `PExtra` → extra input of `PExport` (output node downstream of `PConsumer`); `PUnrelated` (unrelated output node); `PSink` (output node present only in the submitted API prompt). Every node takes a `tag` widget so each step bumps its inputs and a cache hit can never be mistaken for "not requested". `PConsumer` returns `ExecutionBlocker(None)` only when the one-shot `action` input is non-empty, and its `check_lazy_status` returns `[]` in that case.

## Results

| Step | Submission | Nodes that executed | UI delivered |
|---|---|---|---|
| A | normal queue | PUnrelated, PExtra, PSource, PRenderOnly, PConsumer, PExport | nodes 3, 5, 6 |
| B | partial targets `[sink]`, action N1, **every dependency tag bumped** | **PSource, PConsumer** | node 3 |
| C | identical repeat of B | none | none |
| D | partial, new nonce N2, tags bumped again | PSource, PConsumer | node 3 |
| E | partial targets `[sink, unrelatedOutput]` | PUnrelated, PSource, PConsumer | nodes 3, 6 |
| F | partial target = a non-output node | rejected, HTTP 400 `prompt_no_outputs` | — |
| G | normal queue after the partials | full render path (all six) | nodes 3, 5, 6 |
| H | partial submitted while an 8 s job ran | waited, then PSource, PConsumer | node 3 |

## Findings

1. **A restricted target works with a pack-owned injected sink.** `/prompt` accepted `partial_execution_targets: ["7"]` naming only the sink; the response was `200` with `node_errors: {}`, and execution completed with `status: success`. Targeting a node that is not `OUTPUT_NODE` is rejected as `prompt_no_outputs`, confirming the Extender cannot be its own target.
2. **Unrelated outputs are excluded.** `PUnrelated` and the downstream `PExport` did not execute in B/D/H even though both are output nodes in the same submitted prompt.
3. **Render-only dependencies are genuinely skipped, not merely cached.** In B and D every dependency's `tag` changed (guaranteed cache miss). `PRenderOnly` still did not execute, while the non-lazy linked string input `PSource` did — so the split is "lazy render-only inputs unresolved, ordinary prompt dependencies resolved by the host".
4. **The Extender-style UI payload arrives from a non-output node.** `PConsumer` declares `OUTPUT_NODE = False`; its `ui.probe` payload still appeared in the run's outputs for B/D/E/H. The blocked pass therefore has a live UI channel without becoming an output node.
5. **A repeated identical submission is a silent cache hit.** Step C re-ran nothing and delivered no UI, so an identical re-click would leave the frontend waiting. The one-shot action value must vary per submission (a nonce in the node inputs), which step D demonstrates re-runs and re-delivers.
6. **A partial pass costs the consumer's own cache entry.** Step G above changed every `tag`, so it could not test eviction; it was re-probed as G′ with one fixed tag set and an identical normal Queue after the partial (`host-probe-cache-default.json`, `host-probe-cache-classic.json`). Under **both** the default cache and `--cache-classic`: baseline normal queue runs everything, the identical repeat is a silent cache hit, the partial runs only the consumer, and the **next identical normal queue re-runs the consumer and its downstream output** while the upstream dependencies stay cached. Product cost: after a Regenerate, the Extender's own entry and everything downstream of it re-execute on the next normal Queue; in the real graph that means sampling runs again. In the normal successful path the user approves a changed proposal and re-renders anyway, so the cost is confined to the failure or ignore path — but it is a real cost and is not claimed away.
7. **The queue stays serial.** In H the partial waited behind a running job (the slow node logged before it), i.e. "immediate" means "the next free queue slot", not "concurrent with a running render". No side-channel endpoint is required, and none is implied.
8. **The submitted workflow mirror is the caller's.** History retained the submitted `extra_data.extra_pnginfo.workflow` as-is, so a sink injected only into the API prompt leaves the user's saved workflow untouched.

## Limits of this evidence

Synthetic nodes only: it proves the host's admission, laziness, cache and UI-delivery behaviour, not the Extender's own integration or any render quality. Delivery of the websocket `executed` frame was inferred from the host code (`execution.py:587-595` sends it only when the client id is set) and observed through history outputs, not by capturing frames. The Extender's real dependency list is classified in `input-classification.md`; that classification is the companion evidence for the skip set.
