# Step 13 — Isolated headless-browser lane and the A6 hit tests

## Step metadata

- Plan step: 13 (id `CA03-13`)
- Wave: 4 (frontend acceptance lanes)
- Complexity: `standard`
- Touches: `tests/browser-lane/fl2va_browser_lane.mjs`, `tests/browser-lane/fl2va-browser-lane.test.mjs`, `tests/browser-lane/fl2va_host_shim.mjs`
- Depends on: steps 12 and 14
- Dependency reason: `behavior` — asserts the delivered FE controls and states from steps 10-12 **and** loads the shipped example templates from step 14, so the lane cannot test a generated placeholder instead of the delivered pair
- Parallel: none (level B of wave 4)

## Objective

Give A6 its automated oracle: one isolated headless browser with a test-only profile inside the run temp root, loading the FL2VA region against a local stand-in URL at wide and narrow viewports, discovering every changed media and PE control by role/accessible name and **hit-testing** that the element at each control's visual centre is that control (or its descendant), asserting focus/scroll/approval invariants and the closed Automatic state set — then recording the result with its exact dependency set so the receipt is citable.

## Implementation Details

The lane lives in its own directory so the default `node --test tests/*.test.mjs` glob stays browser-free and the lane is a separately gated run (`node --test tests/browser-lane/`).

### File: tests/browser-lane/fl2va_browser_lane.mjs (create)

A dependency-free lane harness (no new npm package, no new Python package — this is a `Harness-change`, not a product dependency):

1. **`lanes = [{name: "wide", width: 1920, height: 1080}, {name: "narrow", width: 1120, height: 900}]`** — the two viewports A6 names.
2. **`discoverBrowser()`** — locates a local Chromium-family browser through, in order: an explicit `H3_BROWSER_PATH` passed by the lane, then the standard Windows Chrome/Edge install paths. A driver is never downloaded and no browser profile outside the run temp root is used.
3. **`startStandIn()`** — writes a generated stand-in document and loads the **shipped** FL2VA example graphs from step 14 (`Workflow/H3 FL2VA PE test 1 - review first.json`, `Workflow/H3 FL2VA PE test 2 - automatic.json`) **inside the run temp root** (a throwaway user/cache/temp/profile tree), serves it from an in-process `node:http` server bound to `127.0.0.1` on an ephemeral port, and returns the URL plus the served dependency set (the two shipped templates, **the real `web/extender.js`**, the host shim and the stand-in document). The served document imports the **real product module** and builds the region through the real runtime and the host shim, so the controls under test are the product's — a static mock page that merely contains the target markup is not acceptable evidence (review finding R1-B12). The browser navigates **only** to that local URL.
4. **`launchHeadless({profileDir, port})`** — spawns the discovered browser with `--headless=new --remote-debugging-port=<ephemeral> --user-data-dir=<temp profile> --no-first-run --no-default-browser-check --disable-extensions --disable-sync`, then drives it over CDP using Node's built-in global `WebSocket` (v24 provides it): `Target.createTarget`, `Page.navigate`, `Page.enable`, `Runtime.evaluate`, `Emulation.setDeviceMetricsOverride`, `Page.captureScreenshot` only if a geometry assertion needs it (no screenshot leaves the machine). Every child is terminated by the lane that started it, and the profile/temp roots are removed on exit.
5. **`hitTest(selector)`** — for each control the lane evaluates, in one `Runtime.evaluate`: the element's `getBoundingClientRect()`, `document.elementFromPoint(cx, cy)`, and whether that hit element is the control or a descendant (`control.contains(hit) || hit === control`). It returns `{control, rect, hitTag, hitIsControlOrDescendant, reachable: rect.width > 0 && rect.height > 0 && !hidden}`.
6. **`accessibilityProbe()`** — reads each control's accessible name through CDP `Accessibility.getFullAXTree` (or the DOM fallback: `aria-label`, `title`, `textContent`) so discovery is by role/name, not by a private selector list, and reports `{role, name, matched}`.
7. **Result contract and the controlled negative overlay (R1-B12).** `runLane()` returns (and writes to a caller-chosen path inside the temp root) `{lane_version: 1, viewports: [...], checks: [{id, name, pass, evidence}], negative_control: {pass, overlapped_control, evidence}, dependency_set: [{path, sha256}], unavailable: null | {reason}}`. Every lane run executes **two passes**: (i) the real page must pass every check; (ii) a controlled negative overlay — one injected rule that positions a sibling over a known control at the narrow viewport — must make that control's hit test **fail**, and the lane reports `negative_control.pass: true` only when it did. A lane whose negative control cannot fail its check is itself a failure (it proves the hit test can be passed by layout accident). **Fail-closed:** when no browser or no stand-in host can be started, `unavailable` carries a named reason and every check is reported as not-run; the caller must treat that as a blocking evidence gap, never as a pass. The lane's receipt command is `node --test tests/browser-lane/`.

### File: tests/browser-lane/fl2va_host_shim.mjs (create)

The minimal ComfyUI host shim the real `web/extender.js` needs to run in a plain page: an `app` with `registerExtension`/node registration no-ops, an `api` with `fetchApi` bound to the local host, a `widgets`/`app.graph` stub sufficient for the region to build, and nothing that fakes a product behaviour. It is shared by this lane and step 16's A3 lane, and it is deliberately a **shim of the host**, never a substitute for the module under test.

### File: tests/browser-lane/fl2va-browser-lane.test.mjs (create)

The lane's assertions, including the named successor `test_panel_is_in_flow_and_controls_are_hit_testable`:

1. **Control inventory by role/name.** For both viewports with the PE panel open, each of: per-clip First load/replace, First remove, First ownership toggle, Last load/replace, Last remove, guide add, guide image replace, guide remove, guide timing-mode, guide frame field, panel expand/collapse, PE mode dropdown, Prepare, Regenerate all, the per-clip Regenerate, Copy text, Approve and Resume (when present) — is discovered by role/accessible name and is `reachable` at both widths.
2. **Hit tests.** Each discovered control passes `hitTest`: the element at its visual centre is the control or a descendant. The evidence records the rect and the hit tag for each control, so a covered or mis-laid-out control fails with the geometry that proves it.
3. **In-flow layout.** At both widths, the panel body does not overlap the media strip or the clip column: the media strip's First/Last controls are reachable **while** the panel is open, and expanding the panel changes the region's own flow height rather than covering a sibling region.
4. **Focus and approval invariants.** Expand/Collapse and Copy keep a predictable focus target (the control itself or the element it hands off to) and alter no approval: the recorded approval identity, generation and plan state are identical before and after. A viewport resize and a panel scroll move neither focus nor approval.
5. **Authored modes.** Review first and Automatic open in their authored modes with the expected labels (one generated workflow per mode).
6. **Automatic state closure.** Driving an Automatic run from the lane, the region never holds an unqualified, `automatic-`-outside-the-set or compound state: it exits `automatic-preparing` into `automatic-generating` and then `automatic-applied`/`automatic-interrupted`, with `automatic-refused`/`automatic-invalid` on failure.
7. **Receipt.** The lane writes its result (checks + evidence + dependency set with sha256 per file) to the path the caller names, and the test asserts the file parses and that a not-run lane fails the test with its named reason.

## Files to Create/Modify

| File | Action |
|---|---|
| `tests/browser-lane/fl2va_browser_lane.mjs` | create |
| `tests/browser-lane/fl2va_host_shim.mjs` | create |
| `tests/browser-lane/fl2va-browser-lane.test.mjs` | create |

## Unit Test Requirements

Categorization: TestType `integration` (a real browser against a real local page, with the provider transport doubled); Speed `slow` (the lane is a few seconds; it stays out of the default fast lane by living outside the `tests/*.test.mjs` glob and being run as its own gated lane, which is a scope separation, not a `not slow` escape); Determinism `deterministic` (fixed viewports, an ephemeral port, no blind sleeps — the lane waits on a CDP event or a deadline-bounded condition poll); no quarantine.

### RED first (required before any implementation)

1. Author the lane harness and the named successor first.
2. Run `node --test tests/browser-lane/` and record RED in two classes: **creation/collection sanity** (the lane, shim and test modules do not exist) and **assertion-level falsification** — the permanent controlled negative overlay must fail its hit test while the real page passes, and the geometry assertions on the two shipped templates must fail until the in-flow layout lands. This step runs in wave 4 after steps 10-12 and 14, so it may not claim a RED that depends on their absence: the earlier draft's "pre-step-11 overlay panel is still in place and the Resume/timing controls are absent" is unreachable here and is withdrawn (review finding R2-N5). The permanent negative control, not the pre-landing panel, is this lane's falsifiable oracle.
3. Implement, then confirm GREEN at both viewports and record the receipt.

### Test Scenarios

1. **Lane availability.** With a browser path available the lane reports `unavailable: null`; with `H3_BROWSER_PATH` pointing at a non-existent file the lane reports a named reason and the test fails with that reason (never a silent skip, never a pass).
2. **Hit-test matrix** (scenario 2 above) at both viewports, with the evidence array asserted to contain one entry per required control id.
3. **The negative control is permanent (R1-B12).** Every lane run executes the controlled negative overlay and reports that the overlapped control **failed** its hit test while the real page passed; the test asserts `negative_control.pass === true`. This is not a one-off development RED: it is the lane's discriminating self-check, so a future change that makes the hit test pass for unrelated reasons fails here. The A3 browser→backend composition oracle is **step 16's** lane, not this one (review finding R1-B12): this step proves geometry and layout only, and does not claim the Review-first call sequence.
4. **Invariants.** Focus target and approval immutability across Expand/Collapse, Copy, resize and scroll.
5. **Authored modes and the Automatic closure** (scenarios 5-6 above).
6. **Confinement.** The lane's profile, user, cache and temp roots all resolve inside the run temp root; the browser navigates only to `127.0.0.1`; every spawned child is gone after `runLane()` returns; no screenshot or profile artefact is written outside the temp root; no credential exists in the lane's environment.

### Dependencies to Mock

The provider transport and the model/sampler/conditioner doubles (the stand-in host provides them); the browser and the local server are real. The one permitted external-boundary fake remains the provider transport.

### State Verification

No product record is written by the lane; the generated workflow/config/profile are discarded with the temp root; the receipt is the only persisted output and it carries the dependency set hashes.

### Run Command

```
node --test tests/browser-lane/
node --test tests/*.test.mjs
```

## Test Ownership

group: fl2va-browser-lane
action: create
contracts: A6 (hit tests at both viewports, focus/scroll/approval invariants, authored modes, Automatic state closure)
files: tests/browser-lane/fl2va_browser_lane.mjs, tests/browser-lane/fl2va_host_shim.mjs, tests/browser-lane/fl2va-browser-lane.test.mjs

unit: js-browser-lane
covers: the isolated browser lane (browser discovery, isolated profile/temp roots, stand-in host over the shipped templates, the host shim, CDP driving, role/name discovery, hit tests, geometry evidence, the controlled negative overlay, dependency-set receipt) and the A6 controls delivered by steps 10-12
consumers: the evidence step (15) records the lane receipt; step 16 reuses the host shim for the A3 lane; the docs (14) cite the lane
build-units: tests/browser-lane/fl2va_browser_lane.mjs, tests/browser-lane/fl2va_host_shim.mjs, tests/browser-lane/fl2va-browser-lane.test.mjs

**Affected test paths:** `tests/browser-lane/fl2va_browser_lane.mjs` (mode: add), `tests/browser-lane/fl2va_host_shim.mjs` (mode: add), `tests/browser-lane/fl2va-browser-lane.test.mjs` (mode: add).

## Acceptance Criteria

1. A6's lane runs one isolated headless browser with a test-only profile inside the run temp root and navigates only to a local stand-in URL.
2. Every changed media and PE control is discovered by role/accessible name and passes a hit test at its visual centre at both the wide and the narrow viewport.
3. The in-flow panel never covers the media strip or the clip column, and the media controls stay reachable while the panel is open.
4. Expand/Collapse and Copy keep a predictable focus and alter no approval; resize and scroll move neither focus nor approval.
5. Review first and Automatic open in their authored modes, and Automatic only ever holds one of the nine closed `automatic-*` states.
6. The lane reports a named unavailability instead of passing when it cannot run, and its receipt carries the result, the evidence and the dependency set hashes.
7. Every spawned child is terminated and every temp/profile artefact is removed by the lane.
8. The default Node suite stays browser-free and green.

## Premise references

G12 (the controls the lane hit-tests), G13 (the panel and Copy the lane re-checks after steps 11-12), and step 14's two shipped example graphs (the lane's template inputs). The CA-02 frontend evidence record (`reports/live-evidence/frontend-live-evidence.md`) is cited as **recorded precedent only** — it is evidence of a prior lane's shape, not a runtime prerequisite of this lane and not re-verified here (review finding R1-N3). Spec: `## Frontend` (the element inventory the lane enumerates and `plan_transitions`), `## Acceptance and test migration` (A6, the lane wording, and the Receipts paragraph: the browser result with its geometry assertions and dependency set = `web/extender.js`, the generated workflow template, the local stand-in URL), `## Environmental Impact` criteria 1, 2, 3, 4 and 6.

## Boundary declaration

Durable/stateful boundary: **the run's temporary root only** — a throwaway browser profile, user, cache and temp tree plus the generated workflow/config, all created and removed under the run temp root. The lane is the plan's declared real-process-spawning owner for A6: it spawns exactly one browser and one local server, terminates both itself, never starts the installed service, never downloads a browser or a model, never reads a user profile or media, and never mutates `os.environ` (it passes an explicit environment to the child). No product record, project or cache outside the temp root is written.

## Test Lifecycle Declaration

| Field | Declaration |
|---|---|
| Retires | none |
| Amends | none |
| Replaces | the browser-geometry half of `tests/prompt-enhancement.test.mjs::test the panel stays an overlay, the cards keep their scroll region and prompt state survives` (`:1617-1651`) — the DOM half was replaced in step 11; this lane's `test_panel_is_in_flow_and_controls_are_hit_testable` is the A6 successor that proves the layout in a real browser |
| Preserves | every existing test module (this step adds files only), the default Node suite's browser-free property, and the existing `tests/prompt-scroll-preservation.test.mjs` |
| Adds | `test_panel_is_in_flow_and_controls_are_hit_testable` (named successor) plus the lane-availability, occlusion, invariant, authored-mode, Automatic-closure and confinement cases, and the dependency-set receipt |
| Harness-change | `tests/browser-lane/fl2va_browser_lane.mjs` — the isolated headless-browser lane (browser discovery without a new dependency, isolated profile/temp roots, in-process stand-in host over the shipped templates, CDP driving, hit-test/geometry evidence, the permanent controlled negative overlay, fail-closed unavailability, dependency-set receipt); `tests/browser-lane/fl2va_host_shim.mjs` — the minimal ComfyUI host shim the real module runs under (shared with step 16) |
| Quarantine | none |

## Rollback

Deleting the two files removes only the lane; the default Node suite and every product behaviour are unaffected, and the A6 evidence simply becomes unavailable (reported as a named gap, not a pass). The lane adds no dependency and no product file, so no other artefact needs a revert.
