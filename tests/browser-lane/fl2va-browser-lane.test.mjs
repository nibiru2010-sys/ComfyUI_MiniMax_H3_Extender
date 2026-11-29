// A6 — the isolated headless-browser lane's assertions.
//
// Run with its own gated lane: `node --test tests/browser-lane/` (the default
// `node --test tests/*.test.mjs` glob stays browser-free because this directory is not
// matched by it). No ComfyUI server, no network, no provider, no GPU, no weights and no
// user media are involved: the lane drives the real `web/extender.js` in a real browser
// against a local stand-in page inside one run temp root.
//
// Fail-closed contract: a lane that cannot run reports a named reason and this module
// fails with it — it never skips and never passes.

import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import {
    LANE_VERSION,
    LANE_VIEWPORTS,
    runLane,
} from "./fl2va_browser_lane.mjs";

const RUN_ROOT = mkdtempSync(path.join(os.tmpdir(), "h3-fl2va-lane-test-"));
process.on("exit", () => {
    try {
        rmSync(RUN_ROOT, { recursive: true, force: true, maxRetries: 3, retryDelay: 50 });
    } catch (_) {
        // best-effort cleanup of the test-owned root
    }
});

let shared = null;
function lane() {
    if (!shared) {
        shared = runLane({ root: RUN_ROOT, logger: process.env.H3_LANE_DEBUG ? undefined : null });
    }
    return shared;
}

function check(result, id) {
    return result.checks.find((entry) => entry.id === id) || null;
}

function checksFor(result, viewportName) {
    return result.checks.filter((entry) => entry.viewport === viewportName);
}

function describeFailure(result, id) {
    const entry = check(result, id);
    return `${id} did not pass: ${JSON.stringify(entry && entry.evidence)}`;
}

// The named A6 successor: it replaces the browser-geometry half of the retired
// `test the panel stays an overlay, the cards keep their scroll region and prompt state
// survives` case (its DOM half was replaced in step 11).
test("test_panel_is_in_flow_and_controls_are_hit_testable", async () => {
    const result = await lane();
    assert.equal(result.unavailable, null,
        `the lane must be available for the A6 receipt: ${JSON.stringify(result.unavailable)}`);
    assert.equal(result.lane_version, LANE_VERSION);
    assert.ok(Array.isArray(result.checks) && result.checks.length > 0, "the lane produced no checks");

    for (const viewport of result.viewports) {
        const booted = check(result, "region-booted");
        assert.ok(booted, "the lane did not report whether the region booted");
        const bootedForViewport = result.checks.find(
            (entry) => entry.id === "region-booted" && entry.viewport === viewport.name,
        );
        assert.ok(bootedForViewport && bootedForViewport.pass,
            `the real product region did not build at ${viewport.name}: ${JSON.stringify(bootedForViewport && bootedForViewport.evidence)}`);

        const hitChecks = checksFor(result, viewport.name).filter((entry) => entry.id.startsWith("hit:"));
        assert.ok(hitChecks.length >= 18,
            `the ${viewport.name} inventory hit-tested only ${hitChecks.length} controls`);
        for (const entry of hitChecks) {
            assert.ok(entry.pass,
                `${viewport.name} ${entry.id} failed: ${JSON.stringify(entry.evidence)}`);
            assert.ok(entry.evidence.rect && entry.evidence.rect.width > 0 && entry.evidence.rect.height > 0,
                `${entry.id} recorded no positive geometry`);
            assert.equal(entry.evidence.hit_is_control_or_descendant, true,
                `${entry.id} was covered by ${entry.evidence.hit_tag}`);
        }

        // The declared A6 control list must be covered one-for-one, at both viewports.
        const expected = [
            /\.first\.load$/, /\.first\.remove$/, /\.first\.source-toggle$/,
            /\.last\.load$/, /\.last\.remove$/,
            /\.guide\.add$/, /\.guide\.[0-9a-f]{64}\.image$/, /\.guide\.[0-9a-f]{64}\.remove$/,
            /\.guide\.[0-9a-f]{64}\.timing-mode$/, /\.guide\.[0-9a-f]{64}\.frame$/,
            /\.expand-prompt$/, /\.copy-text$/, /\.regenerate$/,
        ];
        for (const pattern of expected) {
            assert.ok(hitChecks.some((entry) => pattern.test(entry.evidence.control)),
                `the ${viewport.name} inventory never hit-tested a control matching ${pattern}`);
        }

        const inFlow = checksFor(result, viewport.name).find((entry) => entry.id === "in-flow-panel");
        assert.ok(inFlow && inFlow.pass, describeFailure(result, "in-flow-panel"));
        assert.equal(inFlow.evidence.body_position, "static",
            "the open panel body must be in flow, not absolutely positioned");
        assert.equal(inFlow.evidence.overlap_media, false, "the open panel overlaps the media strip");
        assert.equal(inFlow.evidence.overlap_cards, false, "the open panel overlaps the clip column");

        const media = checksFor(result, viewport.name).find((entry) => entry.id === "media-strip-reachable");
        assert.ok(media && media.pass, describeFailure(result, "media-strip-reachable"));
        assert.ok(media.evidence.controls.length >= 2,
            "the media strip reachability check saw fewer than two controls");

        const grow = checksFor(result, viewport.name).find((entry) => entry.id === "expand-grows-flow");
        assert.ok(grow && grow.pass, describeFailure(result, "expand-grows-flow"));
        assert.ok(grow.evidence.flow_growth > 0, "expanding the panel did not grow the region's flow height");

        const resizable = checksFor(result, viewport.name).find((entry) => entry.id === "proposal-block-resizable");
        assert.ok(resizable && resizable.pass, describeFailure(result, "proposal-block-resizable"));
        assert.equal(resizable.evidence.style.resize, "vertical",
            "the proposal block does not expose a vertical resize handle");

        const separation = checksFor(result, viewport.name).find((entry) => entry.id === "copy-approve-separation");
        assert.ok(separation && separation.pass, describeFailure(result, "copy-approve-separation"));
        assert.ok(separation.evidence.comparisons.length > 0,
            "the Copy/Approve separation check compared no rects");

        const resume = checksFor(result, viewport.name).find((entry) => entry.id === "resume-when-interrupted");
        assert.ok(resume && resume.pass, describeFailure(result, "resume-when-interrupted"));

        const nav = checksFor(result, viewport.name).find((entry) => entry.id === "ai-nav-reachable");
        assert.ok(nav && nav.pass, describeFailure(result, "ai-nav-reachable"));
        assert.ok(nav.evidence.nav_elements >= nav.evidence.declared_controls,
            "the region published fewer ai-nav elements than the declared control list");
        assert.equal(nav.evidence.unreachable.length, 0,
            `unreachable navigation surfaces: ${JSON.stringify(nav.evidence.unreachable)}`);
    }
});

// The permanent controlled negative overlay (R1-B12): it is the lane's own
// discriminating self-check, not a one-off development RED.
test("test_the_negative_control_is_permanent", async () => {
    const result = await lane();
    assert.equal(result.unavailable, null, "the negative control needs an available lane");
    const negative = result.negative_control;
    assert.equal(negative.pass, true,
        `the controlled negative overlay did not falsify the hit test: ${JSON.stringify(negative)}`);
    assert.equal(negative.overlapped_control, "extender.prompt-enhancement.prepare");
    assert.equal(negative.viewport, "narrow");
    assert.equal(negative.evidence.discriminating, true,
        "the overlapped control passed both with and without the overlay: the hit test cannot detect occlusion");
    assert.equal(negative.evidence.baseline.reachable, true,
        "the real page never passed the control's hit test");
    assert.equal(negative.evidence.with_overlay.reachable, false,
        "the overlay did not break the overlapped control's hit test");
    assert.equal(negative.evidence.overlay_removed, true);
    assert.equal(negative.evidence.restored.reachable, true,
        "removing the overlay did not restore the control's reachability");
});

// Fail-closed: a missing browser is a named gap, never a pass. The skip path itself is
// exercised here so it cannot silently rot into a silent pass.
test("test_lane_is_fail_closed_without_a_browser", async () => {
    const nested = mkdtempSync(path.join(RUN_ROOT, "unavailable-"));
    const missing = path.join(nested, "no-such-browser.exe");
    const result = await runLane({
        root: nested,
        env: { ...process.env, H3_BROWSER_PATH: missing },
        logger: null,
    });
    assert.equal(result.pass, false, "an unavailable lane must never report a pass");
    assert.ok(result.unavailable && result.unavailable.reason, "the lane reported no named reason");
    assert.equal(result.unavailable.reason, "browser-not-found");
    assert.match(String(result.unavailable.detail), /missing file/i);
    assert.ok(result.unavailable.checked_paths.includes(missing),
        "the lane did not record the path it refused");
    assert.ok(result.checks.length > 0, "an unavailable lane must still report its checks");
    assert.ok(result.checks.every((entry) => entry.status === "not-run" && entry.pass === false),
        "an unavailable lane reported a check as run");
    // The receipt exists, parses, and says not-run.
    assert.ok(result.receipt && result.receipt.parsed === true, "the unavailable lane wrote no parsable receipt");
    const onDisk = JSON.parse(readFileSync(result.receipt_path, "utf8"));
    assert.equal(onDisk.unavailable.reason, "browser-not-found");
    assert.equal(onDisk.pass, false);
    assert.ok(onDisk.checks.every((entry) => entry.status === "not-run"));
});

test("test_focus_and_approval_survive_expand_copy_resize_and_scroll", async () => {
    const result = await lane();
    assert.equal(result.unavailable, null, `the invariants need an available lane: ${JSON.stringify(result.unavailable)}`);
    for (const viewport of result.viewports) {
        const entry = result.checks.find(
            (row) => row.id === "focus-approval-invariants" && row.viewport === viewport.name,
        );
        assert.ok(entry && entry.pass, `${viewport.name}: ${describeFailure(result, "focus-approval-invariants")}`);
        assert.equal(entry.evidence.approval_stable, true, "an action altered the approval identity/generation/plan state");
        assert.equal(entry.evidence.authored_stable, true, "an action rewrote an authored prompt or guide row");
        assert.equal(entry.evidence.focus_stable, true, "focus moved away from the control during Expand/Copy/resize/scroll");
        assert.equal(entry.evidence.clipboard.exact, true,
            "Copy did not place exactly the shown proposal text on the clipboard");
        assert.equal(entry.evidence.clipboard.written.length, 1, "Copy wrote the clipboard more than once");
    }
});

test("test_authored_modes_and_the_automatic_state_closure", async () => {
    const result = await lane();
    assert.equal(result.unavailable, null, `the authored-mode pass needs an available lane: ${JSON.stringify(result.unavailable)}`);

    const review = result.checks.find((entry) => entry.id === "authored-mode" && entry.viewport === "wide");
    assert.ok(review && review.pass, `Review first did not open in its authored mode: ${JSON.stringify(review && review.evidence)}`);
    assert.equal(review.evidence.mode.value, "review_first");
    assert.equal(review.evidence.mode.label, "Review first");
    assert.ok(review.evidence.clip_count >= 2, "the shipped graph lost its authored clip count");

    const automatic = result.checks.find((entry) => entry.id === "automatic-authored-mode");
    assert.ok(automatic && automatic.pass, `Automatic did not open in its authored mode: ${JSON.stringify(automatic && automatic.evidence)}`);
    assert.equal(automatic.evidence.mode.value, "automatic");
    assert.equal(automatic.evidence.mode.label, "Automatic");

    const closure = result.checks.find((entry) => entry.id === "automatic-closure");
    assert.ok(closure && closure.pass, `the Automatic closure failed: ${JSON.stringify(closure && closure.evidence)}`);
    assert.equal(closure.evidence.ordered, true,
        "Automatic did not exit automatic-preparing into automatic-generating and then its terminal member");
    assert.equal(closure.evidence.never_automatic_ready, true, "Automatic held automatic-ready");
    for (const row of closure.evidence.observed) {
        assert.ok(closure.evidence.closed_members.includes(row.held),
            `Automatic held an out-of-set state ${JSON.stringify(row.held)} for ${row.requested}`);
    }

    const labels = result.checks.find((entry) => entry.id === "automatic-status-labels");
    assert.ok(labels && labels.pass, `the refusal/invalid labels are not distinct: ${JSON.stringify(labels && labels.evidence)}`);
    assert.match(labels.evidence.refused, /refused/i);
    assert.match(labels.evidence.invalid, /incomplete or invalid/i);

    const normalization = result.checks.find((entry) => entry.id === "automatic-out-of-set-normalized");
    assert.ok(normalization && normalization.pass,
        `an out-of-set automatic token was held: ${JSON.stringify(normalization && normalization.evidence)}`);

    // An Automatic state must carry its qualifier: an unqualified member delivered with
    // Automatic mode may only land on a closed `automatic-` member (and never
    // `automatic-ready`, which the nine-member set excludes).
    const unqualified = result.checks.find((entry) => entry.id === "automatic-unqualified-member-qualified");
    assert.ok(unqualified && unqualified.pass,
        `an unqualified Automatic state was held: ${JSON.stringify(unqualified && unqualified.evidence)}`);
    assert.equal(unqualified.evidence.probe.requested, "ready");
    assert.match(unqualified.evidence.probe.held, /^automatic-/,
        `the region held the unqualified state ${JSON.stringify(unqualified.evidence.probe.held)}`);
    assert.notEqual(unqualified.evidence.probe.held, "automatic-ready");
    assert.ok(unqualified.evidence.closed_members.includes(unqualified.evidence.probe.held));
    assert.equal(result.automatic.unqualified_member_qualified, true);
});

// R1-B2 on the real module: the arrival readback and the working-state declaration are
// genuinely browser-only behaviours (the product's own `fetch` and WebCrypto on its own load
// hook), so this is the one place they are observed instead of stubbed. The token comes from
// a published execution payload, which is the path that mints it server-side.
test("test_the_head_arrival_channel_reads_on_arrival_and_declares_one_edit", async () => {
    const result = await lane();
    assert.equal(result.unavailable, null,
        `the head arrival channel needs an available lane: ${JSON.stringify(result.unavailable)}`);
    assert.ok(Array.isArray(result.head_arrival) && result.head_arrival.length === result.viewports.length,
        "the lane recorded no head-arrival evidence per viewport");

    for (const viewport of result.viewports) {
        const readback = result.checks.find(
            (entry) => entry.id === "head-readback-on-arrival" && entry.viewport === viewport.name,
        );
        assert.ok(readback && readback.pass,
            `${viewport.name}: ${describeFailure(result, "head-readback-on-arrival")}`);
        assert.ok(readback.evidence.readback_requests.length >= 1,
            "the page issued no head readback request");
        assert.ok(readback.evidence.readback_requests.every((url) => url.includes("/h3_extender/enhancement/state")),
            "the arrival read did not use the internal state route");
        assert.equal(readback.evidence.presented_owner, readback.evidence.owner_id,
            "the readback did not present this node's owner id");
        assert.equal(readback.evidence.adopted.head_state, "unbound",
            "the region did not adopt the stand-in's unbound answer");
        assert.equal(readback.evidence.adopted.verified, true,
            "the region did not treat the server's answer as authoritative");

        const declared = result.checks.find(
            (entry) => entry.id === "authored-edit-declares-once" && entry.viewport === viewport.name,
        );
        assert.ok(declared && declared.pass,
            `${viewport.name}: ${describeFailure(result, "authored-edit-declares-once")}`);
        const body = declared.evidence.declared_body;
        assert.deepEqual(
            Object.keys(body).sort(),
            ["action_state", "declaration_id", "fingerprint", "owner_id", "project_token", "revision", "seq"],
            "the declaration body is not the seven declared members",
        );
        assert.equal(body.owner_id, declared.evidence.owner_id,
            "the declaration did not present this node's owner id");
        assert.equal(body.project_token, declared.evidence.seated_head.token,
            "the declaration did not present the head's project token");
        assert.equal(body.revision, 5, "the declaration did not carry the revision the page last read");
        assert.match(String(body.fingerprint), /^[0-9a-f]{64}$/,
            "the declaration did not carry a canonical recomputed fingerprint");
        assert.equal(body.action_state, "stale",
            "an authored edit did not declare the review out of date");
        assert.equal(JSON.stringify(body).includes(declared.evidence.authored_value), false,
            "prompt text travelled in a declaration");
        assert.equal(declared.evidence.provider_calls_before, declared.evidence.provider_calls_after,
            "the declaration spent a host queue submission");
        assert.equal(declared.evidence.adopted_after.revision, 6,
            "the region did not adopt the server's advanced revision");
        assert.equal(declared.evidence.adopted_after.fingerprint, body.fingerprint,
            "the region did not adopt the declared fingerprint");
        assert.notEqual(declared.evidence.adopted_after.status, "ready",
            "the region still presents the review as ready after declaring it stale");
        assert.equal(declared.evidence.adopted_after.approval_value, "",
            "a declaration built an approval carrier");

        const noop = result.checks.find(
            (entry) => entry.id === "repaint-declares-nothing" && entry.viewport === viewport.name,
        );
        assert.ok(noop && noop.pass,
            `${viewport.name}: ${describeFailure(result, "repaint-declares-nothing")}`);
        assert.equal(noop.evidence.declarations_after, noop.evidence.declarations_before,
            "a repaint, a resize or an unchanged value sent a declaration");
    }
});

test("test_receipt_carries_the_dependency_set_and_parses", async () => {
    const result = await lane();
    assert.equal(result.unavailable, null, `the receipt needs an available lane: ${JSON.stringify(result.unavailable)}`);
    assert.ok(result.receipt && result.receipt.path, "the lane reported no receipt path");
    assert.ok(existsSync(result.receipt_path), "the receipt file does not exist");
    const parsed = JSON.parse(readFileSync(result.receipt_path, "utf8"));
    assert.equal(parsed.lane_version, LANE_VERSION);
    assert.ok(Array.isArray(parsed.checks) && parsed.checks.length > 0);
    assert.ok(Array.isArray(parsed.dependency_set) && parsed.dependency_set.length >= 4,
        "the dependency set is empty");
    const roles = parsed.dependency_set.map((entry) => entry.role);
    for (const role of ["product-module", "host-shim", "shipped-template:review_first", "shipped-template:automatic"]) {
        assert.ok(roles.includes(role), `the dependency set does not name ${role}`);
    }
    for (const entry of parsed.dependency_set) {
        assert.match(entry.sha256, /^[0-9a-f]{64}$/, `${entry.path} carries no sha256`);
        assert.ok(entry.path && entry.path.length > 0);
    }
    assert.ok(parsed.browser && parsed.browser.product, "the receipt does not name the browser that ran");
    assert.equal(parsed.negative_control.pass, true);
    assert.ok(statSync(result.receipt_path).size > 0);
});

test("test_confinement_terminates_children_and_keeps_artefacts_in_the_temp_root", async () => {
    const result = await lane();
    assert.equal(result.unavailable, null, `confinement needs an available lane: ${JSON.stringify(result.unavailable)}`);
    const confinement = result.confinement;
    assert.ok(confinement, "the lane reported no confinement evidence");
    assert.equal(confinement.paths_inside_temp_root, true, "a profile/user/cache/temp root escaped the run temp root");
    assert.equal(confinement.loopback_only, true,
        `the browser requested a non-loopback URL: ${JSON.stringify(confinement.outside_loopback_requests)}`);
    assert.equal(confinement.credential_keys_in_child_env.length, 0,
        "the browser child was given a credential-shaped environment variable");
    assert.equal(confinement.screenshot_taken, false, "the lane captured a screenshot");
    for (const key of ["profile_dir", "user_dir", "cache_dir", "temp_dir"]) {
        assert.ok(confinement[key].startsWith(confinement.temp_root),
            `${key} ${confinement[key]} is not inside ${confinement.temp_root}`);
    }
    // Teardown: the browser-owned subtrees are gone, the caller-owned receipt survives.
    assert.equal(result.cleaned.profile_removed, true, "the browser profile was not removed");
    assert.equal(result.cleaned.user_removed, true, "the isolated user directory was not removed");
    assert.equal(result.cleaned.cache_removed, true, "the cache directory was not removed");
    assert.equal(result.cleaned.tmp_removed, true, "the temp directory was not removed");
    assert.equal(result.cleaned.receipt_kept, true, "the receipt was removed");
    assert.equal(result.cleaned.browser_pid_alive, false,
        `the browser process ${confinement.browser_pid} is still alive after runLane()`);
    assert.equal(existsSync(confinement.profile_dir), false);
    assert.equal(existsSync(result.receipt_path), true);
});
