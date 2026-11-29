// A3's host-driven acceptance lane and its fail-closed / confinement / mutation oracles
// (plan step 16's successor tests).
//
// The lane itself lives in `fl2va_a3_lane.mjs`; this module names its assertions.  The
// browser half is late-bound to step 13's producer (`fl2va_host_shim.mjs` and its CDP
// driver): when that producer is missing, the browser subtest is skipped with the exact
// missing paths and the receipt records the same named reason.  A producer that exists and
// does not exercise the sequence fails the subtest — never a silent pass, and the host-side
// composition assertions never depend on it.

import assert from "node:assert/strict";
import {
    existsSync,
    mkdirSync,
    readFileSync,
    readdirSync,
    rmSync,
    statSync,
    writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import test from "node:test";

import {
    ADAPTER_PATH,
    CREDENTIAL_PATTERN,
    HOST_MODULE,
    LANE_VERSION,
    LaneUnavailable,
    RECEIPT_NAME,
    RECORDED_RECEIPT_STEP,
    REPO_ROOT,
    SHIM_PATH,
    TEMPLATE_PATH,
    childEnvironment,
    driveReviewFirst,
    newRunRoot,
    recordedRequestHashes,
    requestHashDrift,
    runA3Lane,
    sha256Of,
    startA3Host,
} from "./fl2va_a3_lane.mjs";

const COMPOSITION_STEPS = [
    "prepare",
    "prepare_again_costs_nothing",
    "approve_renders_the_admitted_inputs",
    "identical_regeneration_keeps_the_digest",
    "guide_move_misses_the_reuse_digest",
    "empty_media_variant",
    "refusal_spends_no_render_and_writes_nothing",
    "invalid_answer_spends_no_render_and_writes_nothing",
    "untyped_prepare_is_refused_before_any_call",
];

function byStep(receipt, name) {
    return receipt.sequence.find((item) => item.step === name);
}

// One lane run per option set, shared by the tests that assert different facets of the same
// receipt: a browser phase is expensive and re-running it would only re-measure, not
// strengthen, the evidence.
const laneCache = new Map();

function laneReceipt(options = {}) {
    const key = JSON.stringify(options);
    if (!laneCache.has(key)) {
        const root = newRunRoot();
        laneCache.set(key, runA3Lane({ root, ...options }).then((result) => ({ ...result, root })));
    }
    return laneCache.get(key);
}

// ---------------------------------------------------------------- 1. the sequence

test("test_review_first_prepare_review_expand_copy_approve", async (t) => {
    const { receipt, receiptPath, removed } = await laneReceipt();
    assert.equal(receipt.lane_version, LANE_VERSION);
    const failures = receipt.sequence.filter((item) => item.pass === false);
    assert.equal(
        failures.length,
        0,
        `the composition sequence failed: ${JSON.stringify(failures, null, 2)}`,
    );
    for (const name of COMPOSITION_STEPS) {
        const step = byStep(receipt, name);
        assert.ok(step, `the receipt is missing the ${name} step`);
        assert.equal(step.pass, true, `the ${name} step did not pass`);
    }

    // Step 1: Prepare spends its one request, renders nothing, publishes once.
    const prepare = byStep(receipt, "prepare").evidence;
    assert.equal(prepare.provider_calls, 1, "Prepare spent more or fewer than one provider call");
    assert.equal(prepare.renderer_entries, 0, "Prepare reached the renderer");
    assert.equal(prepare.publications, 1, "Prepare published no proposal");
    assert.deepEqual(prepare.frame_counts, { clip_1: 362, clip_2: 192 });
    assert.deepEqual(prepare.committed_guide_frames.clip_1, { g1: 114, g2: 131, g3: 264 });
    assert.deepEqual(prepare.committed_guide_frames.clip_2, { g1: 60, g2: 96 });

    // Step 1 (imagery): the Prepare body carries the clip card's own First/Last/guide
    // images.  The canonical roster declares eight role slots and three distinct content
    // identities, so the request attaches three labelled images - once each - and every
    // label names the first role that owns it.
    assert.equal(prepare.attached_image_count, 3, "Prepare attached no clip-card imagery");
    assert.deepEqual(
        prepare.attached_image_labels,
        ["first_1", "guide_1_2", "guide_1_3"],
        "the Prepare request's attached image labels moved",
    );
    assert.deepEqual(
        prepare.attached_image_part_labels,
        prepare.attached_image_labels,
        "an attached image part is not preceded by its declared label",
    );
    assert.equal(
        new Set(prepare.attached_image_labels).size,
        prepare.attached_image_count,
        "an image identity was attached more than once",
    );
    assert.ok(
        prepare.attached_image_count < prepare.declared_role_slots,
        "attach once did not deduplicate the roles: " +
            `${prepare.attached_image_count} attached for ${prepare.declared_role_slots} slots`,
    );
    assert.equal(
        prepare.guide_images.clip_1,
        "[G1]=first_1, [G2]=guide_1_2, [G3]=guide_1_3",
        "clip_1's guide beats are not paired with their attached images",
    );
    assert.equal(
        prepare.guide_images.clip_2,
        "[G1]=guide_1_2, [G2]=guide_1_3",
        "clip_2's guide beats are not paired with their attached images",
    );

    // Step 6: Approve costs zero further provider calls, one admission, one render.
    const approve = byStep(receipt, "approve_renders_the_admitted_inputs").evidence;
    assert.equal(approve.admissions, 1, "Approve did not admit exactly once");
    assert.equal(approve.renderer_entries, 1, "Approve did not render exactly once");
    assert.deepEqual(approve.applied_bundle[0].guide_indices, [114, 131, 264]);
    assert.deepEqual(approve.applied_bundle[1].guide_indices, [60, 96]);
    assert.ok(
        approve.render_inputs_used.includes("model") &&
            approve.render_inputs_used.includes("sigmas") &&
            approve.render_inputs_used.includes("export_profile"),
        "the render boundary did not receive its resolved inputs",
    );

    // Step 7: the guide move misses the reuse digest and reaches the conditioner with 132.
    const moved = byStep(receipt, "guide_move_misses_the_reuse_digest").evidence;
    assert.deepEqual(moved.baseline_indices, { g1: 131, g2: 176, g3: 264 });
    assert.deepEqual(moved.moved_indices, { g1: 132, g2: 176, g3: 264 });
    assert.equal(moved.moved_samples, 1, "the moved clip did not sample exactly once");
    assert.equal(moved.peer_reused, true, "the unchanged peer did not reuse");

    // Counters: one renderer entry per admission, and the two are never conflated.
    assert.equal(receipt.counters.renderer_entries, receipt.counters.admissions);
    assert.equal(receipt.counters.renderer_entries, 5);
    assert.equal(receipt.counters.provider_calls, 7);
    assert.equal(receipt.unavailable, null);
    assert.equal(removed, true, "the lane did not remove its run temporary root");
    assert.equal(existsSync(receiptPath), false, "the receipt survived inside the temp root");

    // The A3 receipt is the machine-readable evidence handed to step 15; the direct entry
    // point writes it next to the lane.  It is committed, so it must parse and agree.
    const beside = resolve(REPO_ROOT, "tests", "browser-lane", RECEIPT_NAME);
    assert.ok(existsSync(beside), "the recorded A3 receipt is missing");
    const parsed = JSON.parse(readFileSync(beside, "utf8"));
    assert.equal(parsed.lane_version, LANE_VERSION);
    assert.ok(Array.isArray(parsed.sequence) && parsed.sequence.length > 0);
    assert.ok(Array.isArray(parsed.dependency_set) && parsed.dependency_set.length > 0);

    // The lane re-checks the receipt it recorded beside itself on every run: a recorded
    // request hash that no longer describes the body this code sends is a failing step.
    const staleness = byStep(receipt, RECORDED_RECEIPT_STEP);
    assert.ok(staleness, `the lane recorded no ${RECORDED_RECEIPT_STEP} step`);
    assert.equal(
        staleness.pass,
        true,
        `the recorded receipt is stale: ${JSON.stringify(staleness.evidence)}`,
    );
    assert.deepEqual(staleness.evidence.drift, [], "the recorded receipt drifted from the code");

    await t.test("browser: the real Review-first sequence (late-bound producer)", async (tt) => {
        const unavailable = receipt.browser.unavailable;
        if (unavailable) {
            tt.diagnostic(`browser sequence not run: ${unavailable.reason}`);
            tt.skip(unavailable.reason);
            return;
        }
        const browserSteps = receipt.sequence.filter((item) => item.step.startsWith("browser_"));
        assert.ok(browserSteps.length >= 3, "the browser sequence recorded too few steps");
        assert.equal(receipt.browser_ok, true, JSON.stringify(browserSteps, null, 2));
        for (const step of browserSteps) {
            assert.equal(step.pass, true, `${step.step} failed: ${JSON.stringify(step.evidence)}`);
        }
        const prepareStep = byStep(receipt, "browser_prepare");
        assert.equal(prepareStep.evidence.provider_calls, 1);
        assert.equal(prepareStep.evidence.renderer_entries, 0);
        const approveStep = byStep(receipt, "browser_approve");
        assert.equal(approveStep.evidence.admissions, 1);
        assert.equal(approveStep.evidence.renderer_entries, 1);
        assert.equal(approveStep.evidence.provider_calls, 1);
    });
});

// ---------------------------------------------------------------- 2. the recorded receipt

test("test_recorded_receipt_describes_the_current_request_body", async () => {
    const beside = resolve(REPO_ROOT, "tests", "browser-lane", RECEIPT_NAME);
    assert.ok(existsSync(beside), "the recorded A3 receipt is missing");
    const recorded = JSON.parse(readFileSync(beside, "utf8"));
    const { receipt } = await laneReceipt({ browser: false });

    // Every request hash the receipt pins still describes the body this code sends.
    assert.deepEqual(
        [...recordedRequestHashes(recorded)],
        [...recordedRequestHashes(receipt)],
        "a recorded request hash is stale; regenerate with " +
            "`node tests/browser-lane/fl2va_a3_lane.mjs --receipt`",
    );
    const recordedPrepare = byStep(recorded, "prepare");
    const currentPrepare = byStep(receipt, "prepare");
    assert.ok(recordedPrepare && currentPrepare, "the receipt is missing the Prepare step");
    assert.match(recordedPrepare.evidence.request_sha256, /^[0-9a-f]{64}$/);
    assert.equal(
        recordedPrepare.evidence.request_sha256,
        currentPrepare.evidence.request_sha256,
        "the recorded Prepare request hash describes an older body",
    );

    // The recorded imagery roster is the one the current body carries.
    assert.equal(
        recordedPrepare.evidence.attached_image_count,
        currentPrepare.evidence.attached_image_count,
    );
    assert.deepEqual(
        recordedPrepare.evidence.attached_image_labels,
        currentPrepare.evidence.attached_image_labels,
    );
    assert.deepEqual(recordedPrepare.evidence.guide_images, currentPrepare.evidence.guide_images);
});

test("test_a_stale_recorded_request_hash_is_detected", () => {
    const sha = (digit) => digit.repeat(64);
    const stale = { sequence: [{ step: "prepare", evidence: { request_sha256: sha("0") } }] };
    const current = { sequence: [{ step: "prepare", evidence: { request_sha256: sha("1") } }] };

    const drift = requestHashDrift(stale, current);
    assert.equal(drift.length, 1, "a mismatched request hash was accepted");
    assert.equal(drift[0].step, "prepare");
    assert.equal(drift[0].recorded_sha256, sha("0"));
    assert.equal(drift[0].current_sha256, sha("1"));
    assert.match(drift[0].reason, /no longer matches/i);

    // A matching receipt drifts nowhere; a pinned step whose current run lost the hash is
    // drift too (the receipt would describe a body this code cannot reproduce).
    assert.deepEqual(requestHashDrift(current, current), []);
    const dropped = { sequence: [{ step: "prepare", evidence: {} }] };
    assert.equal(requestHashDrift(current, dropped).length, 1);
});

// ---------------------------------------------------------------- 3. no render-only dependency

test("test_prepare_has_no_render_only_dependency", async () => {
    const { receipt } = await laneReceipt({ browser: false });
    assert.equal(
        receipt.unavailable,
        null,
        `the composition host was unavailable: ${JSON.stringify(receipt.unavailable)}`,
    );
    const perStep = receipt.render_inputs_used.per_step;
    assert.ok(Array.isArray(perStep) && perStep.length > 0);
    const prepareRow = perStep[0];
    assert.ok(prepareRow, "the receipt carries no render-input ledger");
    assert.deepEqual(prepareRow.names, [], "Prepare resolved a render-only input");

    const approveIndex = receipt.sequence.findIndex(
        (item) => item.step === "approve_renders_the_admitted_inputs",
    );
    const approveRow = perStep[approveIndex];
    assert.ok(approveRow, "the approve step carries no render-input ledger");
    assert.ok(approveRow.names.length > 10, "the render boundary resolved suspiciously few inputs");
    for (const name of ["model", "clip", "vae", "sigmas", "export_profile"]) {
        assert.ok(approveRow.names.includes(name), `the render-input ledger is missing ${name}`);
    }
    assert.ok(
        !approveRow.names.includes("applied_prompts"),
        "the render-input ledger mixes the handoff members into the render inputs",
    );

    // The receipt's dependency set is a file-and-hash list, never a render-input list.
    assert.ok(receipt.dependency_set.length >= 4);
    for (const entry of receipt.dependency_set) {
        assert.ok(existsSync(entry.path), `the dependency path is missing: ${entry.path}`);
        assert.match(entry.sha256, /^[0-9a-f]{64}$/);
    }
    const paths = receipt.dependency_set.map((entry) => entry.path);
    for (const expected of [ADAPTER_PATH, TEMPLATE_PATH, HOST_MODULE]) {
        assert.ok(paths.includes(expected), `the dependency set is missing ${expected}`);
    }
    assert.ok(
        !receipt.render_inputs_used.per_step.some((row) =>
            row.names.some((name) => paths.some((path) => path.endsWith(name))),
        ),
        "the two artifacts were conflated",
    );
});

// ---------------------------------------------------------------- 4. the Resume control

test("test_resume_control_is_exercised", async (t) => {
    const { receipt } = await laneReceipt();
    const unavailable = receipt.browser.unavailable;
    if (unavailable) {
        t.diagnostic(`browser sequence not run: ${unavailable.reason}`);
        t.skip(unavailable.reason);
        return;
    }
    const resume = byStep(receipt, "browser_resume");
    assert.ok(resume, "the browser sequence never exercised the Resume control");
    assert.equal(resume.pass, true, `Resume failed: ${JSON.stringify(resume.evidence)}`);
    assert.equal(resume.evidence.resume_visible, true, "the Resume control was never offered");
    assert.equal(resume.evidence.plan_state, "interrupted", "the plan never reached interrupted");
    assert.ok(resume.evidence.provider_calls >= 1, "the interrupted run spent no prepare call");
    assert.equal(
        resume.evidence.provider_calls_after_resume,
        resume.evidence.provider_calls,
        "Resume spent a provider call",
    );
});

// ---------------------------------------------------------------- 5. fail-closed

test("test_lane_is_fail_closed", async (t) => {
    // A host that cannot start is a named unavailability, never a hang and never a pass.
    const dir = newRunRoot();
    const notADirectory = join(dir, "not-a-directory");
    writeFileSync(notADirectory, "x");
    await assert.rejects(
        () => startA3Host({ root: notADirectory }),
        (error) => error instanceof LaneUnavailable && /directory/i.test(error.reason),
    );

    // A python binary that does not exist is the same named failure.
    const pythonRoot = join(dir, "python-root");
    mkdirSync(pythonRoot, { recursive: true });
    await assert.rejects(
        () => startA3Host({ root: pythonRoot, python: "definitely-not-a-python-binary" }),
        (error) => error instanceof LaneUnavailable && /exited before announcing/i.test(error.reason),
    );

    // A missing browser is named, never a pass and never a hang.
    const noBrowser = await driveReviewFirst({
        root: join(dir, "browser-root"),
        browserPath: join(dir, "missing-browser-binary"),
    });
    if (noBrowser.unavailable) {
        assert.ok(/browser/i.test(noBrowser.unavailable.reason));
        assert.deepEqual(noBrowser.sequence, []);
    } else {
        // The producer contract was not importable, so the same run must name what is
        // missing rather than skip silently.
        assert.fail("a missing browser was reported as a completed sequence");
    }


    // The whole lane reports the browser gap in its receipt instead of claiming the step.
    const root = newRunRoot();
    const { receipt } = await runA3Lane({ root, browser: false });
    assert.ok(receipt.browser, "the receipt carries no browser section");
    if (receipt.browser.unavailable) {
        const browserStep = byStep(receipt, "browser_review_first_sequence");
        assert.ok(browserStep, "the browser gap left no receipt step");
        assert.equal(browserStep.pass, null, "a not-run browser step was recorded as a pass");
        assert.equal(browserStep.skipped, true);
        assert.ok(browserStep.evidence.unavailable.length > 0);
        assert.equal(receipt.ok, true, "the host-side composition must stay authoritative");
    }
    rmSync(dir, { recursive: true, force: true });
});

// ---------------------------------------------------------------- 6. confinement

test("test_confinement", async () => {
    const root = newRunRoot();
    const hostRoot = join(root, "host-run");
    mkdirSync(hostRoot, { recursive: true });
    const host = await startA3Host({ root: hostRoot });
    try {
        assert.match(host.url, /^http:\/\/127\.0\.0\.1:\d+\/$/);
        const ledger = await host.counters();
        assert.equal(host.exited(), false, "the host child died before it was asked to");
        assert.deepEqual(ledger.provider_env_keys, ["OPENAI_API_KEY"]);
        assert.equal(statSync(hostRoot).isDirectory(), true);
    } finally {
        const closed = await host.close();
        assert.equal(closed.exited, true, "the lane did not terminate the host child");
    }

    // The child environment carries no credential and points every user/temp root inside
    // the run temporary root.
    const env = childEnvironment(root);
    for (const key of Object.keys(env)) {
        assert.ok(!CREDENTIAL_PATTERN.test(key), `the child environment carries ${key}`);
    }
    for (const key of ["TEMP", "TMP", "HOME", "USERPROFILE", "XDG_CACHE_HOME"]) {
        assert.ok(String(env[key]).startsWith(root), `${key} escapes the run root`);
    }
    assert.equal(env.OPENAI_API_KEY, undefined);
    assert.equal(env.SHIM_MODULE_ROUTES, undefined);

    // A full lane run leaves its receipt inside the run root and nothing else, and removes
    // the root when the caller does not ask to keep it.
    const kept = await runA3Lane({ root: join(root, "kept"), keepRoot: true, browser: false });
    assert.equal(kept.removed, false);
    assert.ok(existsSync(kept.receiptPath), "the receipt was not written inside the run root");
    assert.ok(kept.receiptPath.startsWith(join(root, "kept")));
    const leftovers = [];
    const walk = (dir) => {
        for (const entry of readdirSyncSafe(dir)) {
            const path = join(dir, entry);
            if (statSync(path).isDirectory()) walk(path);
            else leftovers.push(path);
        }
    };
    walk(join(root, "kept"));
    // Every artefact resolves inside the run root (the walk can only see those), the host
    // child cleaned its own stand-in tree, and the receipt is present.
    assert.ok(
        leftovers.every((path) => path.startsWith(join(root, "kept"))),
        "the run wrote outside its temporary root",
    );
    assert.ok(
        !leftovers.some((path) => /[\\/]composition[\\/]host[\\/]standin_run_/.test(path)),
        "the host child abandoned its stand-in tree",
    );
    assert.ok(existsSync(kept.receiptPath), "the receipt is missing from the kept root");
    rmSync(join(root, "kept"), { recursive: true, force: true });

    const removed = await runA3Lane({ root: join(root, "removed"), browser: false });
    assert.equal(removed.removed, true);
    assert.equal(existsSync(join(root, "removed")), false, "the run temporary root survived");
    rmSync(root, { recursive: true, force: true });
});

function readdirSyncSafe(dir) {
    try {
        return readdirSync(dir);
    } catch {
        return [];
    }
}

// ---------------------------------------------------------------- 7. the mutation self-check

test("test_lane_fails_when_the_guide_index_invariant_regresses", async () => {
    const tracked = resolve(REPO_ROOT, "prompt_enhancement.py");
    const trackedDigest = sha256Of(tracked);
    const dir = join(tmpdir(), `fl2va-a3-mutant-${process.pid}-${Date.now().toString(36)}`);
    mkdirSync(dir, { recursive: true });
    const mutant = join(dir, "prompt_enhancement.py");
    // The tracked file is CRLF; normalise the throwaway copy so the seam matches once.
    const source = readFileSync(tracked, "utf8").replace(/\r\n/g, "\n");
    const needle = [
        "    return {",
        '        "prompts": prompts,',
        '        "resolved": schedule["resolved"],',
        '        "merged": schedule["merged"],',
        "    }",
    ].join("\n");
    assert.ok(
        source.includes(needle),
        "the mutation seam in prompt_enhancement.py moved; update this self-check",
    );
    const replacement = [
        "    return {",
        '        "prompts": prompts,',
        '        "resolved": {',
        "            clip_id: [",
        '                dict(row, resolved_index=int(row["resolved_index"]) + 1)',
        "                for row in rows",
        "            ]",
        '            for clip_id, rows in schedule["resolved"].items()',
        "        },",
        '        "merged": schedule["merged"],',
        "    }",
    ].join("\n");
    writeFileSync(mutant, source.replace(needle, replacement), "utf8");
    assert.notEqual(readFileSync(mutant, "utf8"), source, "the mutation did not apply");

    try {
        const root = newRunRoot();
        const { receipt } = await runA3Lane({ root, promptEnhancement: mutant, browser: false });
        const failures = receipt.sequence.filter((item) => item.pass === false);
        assert.ok(
            failures.length > 0,
            "the lane passed against a production copy whose guide indices are shifted by one",
        );
        assert.equal(receipt.ok, false, "the mutated run was reported as green");
        assert.ok(
            failures.some((item) => /guide|index|descriptor|frame/i.test(JSON.stringify(item.evidence))),
            `the failure does not name the regressed invariant: ${JSON.stringify(failures)}`,
        );
    } finally {
        // The tracked production file is untouched: the mutation lived only on the copy.
        assert.equal(sha256Of(tracked), trackedDigest);
        rmSync(dir, { recursive: true, force: true });
    }
});
