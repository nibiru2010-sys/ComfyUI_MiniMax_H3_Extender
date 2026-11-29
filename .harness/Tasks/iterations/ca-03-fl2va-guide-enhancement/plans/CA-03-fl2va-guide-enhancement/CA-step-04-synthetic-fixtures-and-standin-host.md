# Step 04 — Shared synthetic fixture harness and the isolated stand-in host

## Step metadata

- Plan step: 4 (id `CA03-04`)
- Wave: 1 (pure contract layer — this step is the plan's single `Harness-change` owner for the Python lane)
- Complexity: `standard`
- Touches: `tests/fl2va_fixtures.py`, `tests/fl2va_host_standin.py`, `tests/test_fl2va_fixtures.py`
- Depends on: none
- Dependency reason: —
- Parallel: runs in the same dispatch as step 01 (disjoint files)

## Objective

Create the test-only infrastructure every later FL2VA oracle consumes — a fake transport, fake loader/conditioner/sampler spies, the synthetic two-clip First/Last/guide fixture with the in-repo expected frame pairs, the two request-limit boundary fixtures, and one isolated stand-in host that materialises a throwaway user/cache/temp root and a generated workflow/config inside the run temp directory. No production file is created or modified by this step.

## Implementation Details

Everything here is test infrastructure owned by the suite: no product import beyond `prompt_enhancement` (and `fl2va_engine`/`extender` helpers only through the same AST-extraction or double-substitution idioms the sibling modules already use), no network, no GPU, no weights, no user content, no real credential. Children are never spawned by this step; the stand-in host runs in-process so its verdict is deterministic.

### File: tests/fl2va_fixtures.py (create)

A plain importable module (the test root is already on `sys.path` under pytest's prepend import mode, so `import fl2va_fixtures` works from `tests/`). It exposes:

1. **Duration→frame fixtures and the frame-index fixtures are separate.** The alignment rule is `_align_frame_count`: `max(5, int(round(seconds*24)))`, then up-align until `n % 17 == 5` (`extender.py:241-254`). The module exposes:
   - `ALIGNMENT_VECTORS = [(15.0, 362), (15.01, 362), (8.0, 192), (5.0, 124), (4.75, 124), (11.0, 277), (0.9375, 22)]` — **durations** and their aligned counts. Note the deliberate traps: `4.75 s` aligns to **124**, not 114, and `11.00 s` aligns to **277**, not 264; `15.00` and `15.01` both align to **362** (the equal-aligned negative control that exposes any raw-seconds/fallback display); `0.9375 s` multiplies to exactly `22.5`, which Python rounds **half-to-even** to 22 and a naive `Math.round` would round to 23 (39 frames after alignment).
   - `EXPECTED_FRAME_COUNTS = {"clip_1": 362, "clip_2": 192}` for the two-clip fixture: clip 1 at `15.0 s` and clip 2 at `8.0 s` (`192 == 17*11 + 5`, so `8.00 s` maps exactly).
   - `EXPECTED_GUIDE_FRAMES = {"clip_1": {"fixed": 114, "movable": (131, 264)}, "clip_2": {"fixed": 60, "movable": (96,)}}` — **frame indices inside each clip**, legal under the interior bounds (`1..360` and `1..190`) and the 17-frame gap (131−114 = 17, 264−131 = 133, 96−60 = 36), never durations.
   - `GUIDE_SECONDS = {114: 4.75, 131: 5.46, 132: 5.50, 264: 11.00, 60: 2.50, 96: 4.00}` — the presentation value is `index / 24`, spelled to two decimals; `4.75` and `11.00` are the timestamps **of indices 114 and 264**, which is the only reading under which the spec's A7.a fixture sentence is arithmetically legal.
   - `PLAYBACK_SECONDS = {"clip_1": 15.08, "clip_2": 8.00}` and `LAST_FRAME_SECONDS = {"clip_1": 15.04, "clip_2": 7.96}` (`frame_count/24` and `(frame_count−1)/24`, two decimals).
   The fixture module asserts nothing about production code (the consumers do), and every literal is recomputed in the contract test from the documented formula over the literals, never by calling the production helper.

2. **`image_descriptor(name, data)`** — a descriptor-shaped mapping carrying an opaque content identity (a sha256 of the synthetic bytes) and no path, plus **`SYNTHETIC_IMAGES`**: image `A` (a flat synthetic PNG-like identity, used simultaneously as clip 1's First anchor, clip 1's Last anchor, a clip 1 guide and clip 2's Last anchor), image `B` and image `C` as the movable guides. The roster is the dedup/ordinal material for A1: one distinct payload attaching once while each clip keeps its native ordinals.

3. **`fl2va_clips(...)`** — the canonical two-clip clip payload list: clip 1 at `15.0 s` (362 frames, interior `1..360`) and clip 2 at `8.0 s` (192 frames, interior `1..190`), `first_frame`/`last_frame` descriptors per a permutation argument (`both`, `first_only`, `last_only`, `none`), `guides` rows in the modern shape (`{guide_id, frame, frame_idx, timing_mode}`) with a Fixed row at 114 and movable rows at 131/264 for clip 1 and a Fixed row at 60 plus a movable row at 96 for clip 2, and a `guides_only` / `zero_guides` / `no_imagery` variant so A1's permutations come from one builder.
   **No new production symbol is referenced by this module.** The payloads are plain dicts and the only production names used are the ones that already exist at this plan's base commit (`_duration_to_frames` is *not* called; the expected values are literals), so step 04 stays runnable in the same dispatch as step 01 and cannot depend on a step-01 field, dataclass or constant. The A5 reuse fixture is a separately named constructor (`fl2va_reuse_fixture()`) that yields the 362-frame clip with Fixed 114 and movable 131/264, so later steps do not re-derive it.

4. **`FakeTransport`** — a callable matching the provider adapter's injected-transport contract: it records every call (request body reference, never a credential), returns a configured body, and can be configured to raise a provider error, to be paused (a `release()` method) for the A3 late-response cases, or to count `calls`. It never performs egress. **`RaisingEnv`** lives here too (a mapping whose `__getitem__`/`get` raise) so a step can prove no environment read happened.

5. **`ConditionerSpy`** — a double for `make_fl2va_conditioning` that records, per call, the exact `prompt` text, `frame_count`, the First/Last presence, and the ordered `guide_frames` (`resolved_index` values, not images) and returns a sentinel conditioning/latent pair. **`SamplerSpy`** counts sampler invocations. **`LoaderSpy`** records reference-image reads by identity and can be configured to fail for a missing identity.

6. **`limit_boundary_fixtures()`** — the two boundary fixtures A1 requires: one whose distinct-attachment count is exactly `max_request_images(clip_count)` and whose encoded body is exactly `MAX_REQUEST_BYTES` (accepted), and one that exceeds each limit by one (refused before any credential read). Both are constructed from synthetic bytes only and from the module's own constants — never from a real image.

7. **`standin_roots(tmp_path)`** — returns the explicit isolated `user`, `cache`, `temp` and `profile` directories created under `tmp_path`, each asserted to resolve inside `tmp_path`, with a teardown helper that refuses to delete anything outside it.

### File: tests/fl2va_host_standin.py (create)

The isolated stand-in host for A7 (and reused by A3's node-path assertions):

- **`class HostStandin`** as a context manager: creates the isolated roots from `standin_roots`, an explicit environment mapping whose only key is the provider variable pointing at a synthetic value that never leaves the process, a generated workflow/config document written inside the temp root, and the injected doubles (`FakeTransport`, `LoaderSpy`, `ConditionerSpy`, `SamplerSpy`). It exposes `run(...)` which drives the node's enhanced path through the existing seam injection (the `transport=`/`env=`/`renderer=`/`image_loader=` arguments `_extend_enhanced` already accepts) and records the outcome.
- **The renderer stays real.** `HostStandin` does **not** replace the FL2VA renderer in any oracle that claims to prove dispatch: the `renderer=` argument it passes is a recording wrapper that **calls through** to the real `MiniMaxH3Extender._extend_fl2va` and records the selected manifest/conditioner/renderer identity, with the conditioner and sampler replaced at their own seams (the `make_fl2va_conditioning` seam and the sampler call). A replace-only fake renderer is permitted only in a test whose claim is that *no* render happened (prepare, refusal, stale approval); using it to "prove" a positive dispatch is forbidden and is called out in the module docstring (review finding R1-B7).
- **A3 composition reuse.** The same host exposes the entry points the A3 offline lane (step 16) drives: a local URL serving the generated Review-first page that imports the **real** `web/extender.js` (the product adapter/resource is the file itself plus the host's module shim), the real `_enhancement_scope_error` → FL2VA facts/scene → `pe.request_proposal` (fake transport) → `pe.validate_entries` → publication → admission decision chain, and the recording renderer wrapper above. The lane launcher and its receipt command are named in step 16; this step only guarantees the host can be imported and driven in-process and over a local URL.
- **Confinement guarantees, asserted in code:** every resolved path used by the host is under the run's temp root; `close()` terminates and removes nothing outside it; no real credential is read; no service, model or weight is started or downloaded; the generated workflow/config is discarded with the root.
- **`A7_DOUBLES`** documentation constant naming the permitted external-boundary fake (the transport) and the real collaborators that stay real inside it (the record store, the digest comparison, the admission decision) so a consumer test cannot accidentally mock the boundary under test.

### File: tests/test_fl2va_fixtures.py (create)

The fixture module's own contract test: the fixture harness is itself a tested unit, because every later oracle's credibility depends on it being what it claims.

## Files to Create/Modify

| File | Action |
|---|---|
| `tests/fl2va_fixtures.py` | create |
| `tests/fl2va_host_standin.py` | create |
| `tests/test_fl2va_fixtures.py` | create |

## Unit Test Requirements

Categorization: TestType `unit` (the stand-in host is exercised as an `integration`-shaped double but with no real external process, so it stays `unit` with a documented boundary fake); Speed `fast`; Determinism `deterministic`; no quarantine. `tmp_path` only.

### RED first (required before any implementation)

1. Author `tests/test_fl2va_fixtures.py` first against the declared API (`fl2va_fixtures.ALIGNMENT_VECTORS`, `EXPECTED_FRAME_COUNTS`, `GUIDE_SECONDS`, `fl2va_clips`, `fl2va_reuse_fixture`, `FakeTransport`, `ConditionerSpy`, `limit_boundary_fixtures`, `fl2va_host_standin.HostStandin`).
2. Run `python -m pytest tests/test_fl2va_fixtures.py -q` and record RED in two classes: **creation/collection sanity** (`ModuleNotFoundError` for the two new modules — for a harness step this is the expected first signal, and it proves only that no later step can pass by accident on a fixture that was never created) and **assertion-level falsification** (once the modules exist, the contract test's frame/roster/confinement claims must be able to fail: the step also records a one-line negative self-check — temporarily set `EXPECTED_FRAME_COUNTS["clip_1"] = 114` and confirm the contract test fails, then revert — so the fixture's truth claims are demonstrably falsifiable rather than tautological).
3. Implement the harness, then confirm the fixture-contract test is GREEN **before** any consumer step runs; a consumer failing later must not be diagnosable as "the fixture was wrong".

### Test Scenarios

1. **Duration→frame truth, separately from guide indices.** `ALIGNMENT_VECTORS` recomputed in the test from the documented formula over the literals: 15.0 → 362, 15.01 → 362 (equal pair), 8.0 → 192, 5.0 → 124, 4.75 → 124 (a duration, not 114), 11.0 → 277 (a duration, not 264), 0.9375 → 22 (half-to-even). `EXPECTED_FRAME_COUNTS` is 362/192; `PLAYBACK_SECONDS` 15.08/8.00; `LAST_FRAME_SECONDS` 15.04/7.96; `GUIDE_SECONDS` maps the **indices** 114/131/132/264/60/96 to 4.75/5.46/5.50/11.00/2.50/4.00. A test that treats 4.75 or 11.00 as a duration must fail, so the fixture's own contract test asserts the two namespaces are distinct members.
2. **Roster material.** `fl2va_clips("both")` yields the four permutations and the guide-only/zero-guide/no-imagery variants; the same content identity appears as clip 1's First, clip 1's Last, a guide, and clip 2's Last, and the distinct-attachment count over that roster is 1; `fl2va_reuse_fixture()` yields clip 1's Fixed 114 + movable 131/264 in one 362-frame clip.
3. **Doubles behave as advertised.** `FakeTransport` records each call and returns the configured body; a paused transport returns nothing until `release()`; `RaisingEnv` raises on any lookup; `ConditionerSpy` records the exact prompt/frame_count/ordered resolved indices; `SamplerSpy` counts exactly one per sampling call; `LoaderSpy` raises for an unknown identity.
3b. **The renderer wrapper calls through (R1-B7).** The recording renderer wrapper invokes the real `_extend_fl2va` and records the call; the host's contract test asserts the spy and the real function are the same call path (a replace-only fake raises in a "positive dispatch" mode), so no later oracle can claim dispatch proof from a stub.
4. **Limit boundaries.** The at-limit fixture is exactly at both the image-count and byte limits (asserted with the same two helpers the request builder uses, which is legitimate here because the fixture's claim *is* "at the boundary"); the over-limit fixture exceeds each by one and the request builder refuses it with zero transport calls.
5. **Confinement.** Every path returned by `standin_roots(tmp_path)` resolves inside `tmp_path`; `HostStandin` writes its generated workflow/config only inside the root; `close()` leaves the run temp root empty and never touches a resolved non-temporary path; the environment mapping the host builds contains only the synthetic provider variable and no real credential.
6. **No egress, no spawned child by this step.** No transport call performs network I/O (the double is a plain callable with no urlopen), no process is spawned by the fixture module or the in-process host, and the host is safe to run twice in one session. The A3/A6 lanes' browser and local URL are spawned by their own steps (13 and 16), not here.

### Dependencies to Mock

The transport is the one permitted external-boundary fake (`A7_DOUBLES`); the record store, digest comparison and admission decision stay real. Filesystem work uses `tmp_path` only.

### State Verification

`HostStandin.close()` removes its root completely and the test asserts the temp directory is empty afterwards; the fixture module creates no file at import time.

### Run Command

```
python -m pytest tests/test_fl2va_fixtures.py -q
python -m pytest tests -m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal -q
python -m pytest tests -m "veryslow and not quarantine" -q
```

Every command above is a development run, not a gate receipt; a receipt-bearing run (any result recorded as evidence) follows D-16: one isolated child environment (`HOME`/`USERPROFILE`, `XDG_CACHE_HOME`, `TORCH_HOME`/`HF_HOME`, `TMP`/`TEMP` and the ComfyUI user root inside one run-temp root), **no** credential variable in the child, `H3_EXTENDER_SOURCE` pointed at the clean worktree, and a clean `git status --porcelain` with the delivered commit named. Step 15 reads such a receipt back and never re-runs the gate to substitute for a missing one.

## Test Ownership

group: fl2va-fixture-harness
action: create
contracts: A1 (roster/dedup/limit fixtures), A5 (reuse fixture identities), A7 (stand-in host doubles)
files: tests/fl2va_fixtures.py, tests/fl2va_host_standin.py, tests/test_fl2va_fixtures.py

unit: py-fl2va-fixture-harness
covers: tests/fl2va_fixtures.py and tests/fl2va_host_standin.py (the alignment vectors, the synthetic clips, the image roster, the fake transport, the spies, the limit fixtures, the isolated roots and the stand-in host)
consumers: tests/test_prompt_enhancement_flow.py (step 05), tests/test_prompt_enhancement_render.py (steps 06, 07, 09), tests/test_fl2va_guide_rows.py (step 08), tests/test_fl2va_resume_snapshot.py (step 09), tests/browser-lane/fl2va_a3_lane.mjs + tests/browser-lane/fl2va-a3-lane.test.mjs (step 16), tests/browser-lane/fl2va-browser-lane.test.mjs (step 13, page + template inputs)
build-units: tests/fl2va_fixtures.py, tests/fl2va_host_standin.py, tests/test_fl2va_fixtures.py

**Affected test paths:** `tests/fl2va_fixtures.py` (mode: add), `tests/fl2va_host_standin.py` (mode: add), `tests/test_fl2va_fixtures.py` (mode: add).

## Acceptance Criteria

1. The in-repo expected pairs exist as fixture data with the arithmetic separated: durations 15.0 s → 362 frames and 8.0 s → 192 frames, guide **indices** 114/131/132/264/60/96 with their `index/24` timestamps, the 15.00/15.01 equal-aligned pair, the 4.75 → 124 and 11.0 → 277 duration traps, and last-frame 15.04/7.96 — so no acceptance test reads a private standalone workflow and no test can pass a duration off as a frame index.
2. The roster exercises one content identity as First, Last, guide and another clip's Last, so the A1 dedup/ordinal assertions need no bespoke fixture.
3. Two limit-boundary fixtures exist, one exactly at each limit and one over each, both synthetic.
4. The stand-in host runs entirely inside the run temp root, reads no real credential, starts no service/model/weight and leaves nothing behind after `close()`; its recording renderer calls through to the real FL2VA renderer, and a replace-only fake is available only for a "nothing rendered" claim.
5. No production file is created or modified by this step; the fixture module performs no network, no subprocess and no import-time file write, and it references no symbol introduced by step 01 (so the 01/04 overlap rests only on existing interfaces).
6. The Python suite is green with zero failures and zero collection errors.

## Premise references

G2/G3 (conditioner and attachment identities: `fl2va_engine.py:1247-1338`), G9 (`max_request_images` and `MAX_REQUEST_BYTES`, `prompt_enhancement.py:992-997,1020-1021,1027-1037,1444-1500`), G13/G12 (the surfaces the later browser/UI lanes replace, for roster parity only). Spec: `## Acceptance and test migration` (A1 roster/limits, A5 fixture identities, A7 no-weight host), `## Environmental Impact` criteria 1, 2, 3 and 5, and `Test artifacts` in `## Test lifecycle and gates`.

## Boundary declaration

Durable/stateful boundary: **the run's temporary root only.** The host creates and deletes directories exclusively under the `tmp_path` it is given; it never resolves or deletes a non-temporary path, never mutates `os.environ`, and never writes the repository's `config.yaml` (it is read-only to tests). This step is the plan's declared environment-confinement owner for the Python lane, and it leaves that state clean at teardown.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | none |
| Preserves | every existing test module: the new harness is additive and nothing in `tests/prompt-enhancement.test.mjs`, `tests/test_prompt_enhancement.py`, `tests/test_prompt_enhancement_flow.py`, `tests/test_prompt_enhancement_render.py`, `tests/test_prompt_regeneration_flow.py` or `tests/prompt-scroll-preservation.test.mjs` is rewritten. The existing module-local doubles in those files stay exactly as they are; the shared harness is consumed only by the new FL2VA modules, so no green test's fixture shape can shift underneath it |
| Adds | `tests/test_fl2va_fixtures.py`: frame-pair truth, roster material, double behaviour, the two limit boundaries, confinement and teardown |
| Harness-change | `tests/fl2va_fixtures.py` — the plan-wide synthetic fixture module (fake transport, loader/conditioner/sampler spies, two-clip First/Last/guide roster, limit fixtures, isolated roots). `tests/fl2va_host_standin.py` — the isolated in-process stand-in host (generated workflow/config, injected doubles, explicit user/cache/temp roots, confined teardown) |
| Quarantine | none |

## Rollback

Deleting the three files removes only unused test infrastructure: no product code and no existing test imports them, so the historical suite is unaffected. A consumer step that already landed would then fail at import, which is the correct signal; the rollback order is therefore step 04's consumers first, then this step.
