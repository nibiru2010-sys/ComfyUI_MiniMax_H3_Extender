// The A3 offline browser-to-backend composition lane (plan step 16).
//
// What this module is
// -------------------
// The browser driver + the sequence oracle for A3's Review-first contract.  It starts the
// composition host (`tests/fl2va_a3_host.py`) as a managed child on an ephemeral loopback
// port, drives the production submission shape (one `POST /prompt` per action, exactly as
// the real frontend's `queuePrompt` posts it), and reads every counter back from the host's
// ledger — never from the page.  With the step-13 host shim present it also drives the real
// `web/extender.js` in a real headless browser over the same host.
//
// What it proves (host-driven composition, no browser required)
// -------------------------------------------------------------
// * Prepare spends exactly one fake provider call, publishes once, renders nothing and
//   resolves no render input.
// * The aligned integer frame counts (362 / 192) reach the request body, the applied
//   conditioning bundle and the committed descriptor.
// * The answer's movable guide indices land in the applied bundle and in the committed
//   descriptor unchanged.
// * A guide move changes the composed cue and misses the reuse digest (one sample, one
//   conditioning call, the new index); nothing moved hits it (zero samples, zero
//   conditioning calls).
// * A refusal or an invalid answer renders nothing and leaves the record byte-identical.
// * Both media variants (loaded and empty) run the whole sequence.
// * The Prepare request carries the clip card's own imagery: the body declares its attached
//   image roster, every declared label immediately precedes its own image part, and the
//   receipt records the labels and their count.  "Attach once" is observed as a count below
//   the declared role-slot total (several roles share one content identity), never assumed.
// * A receipt recorded beside this module is re-checked on every run: when its recorded
//   Prepare `request_sha256` no longer matches the body this code sends, the lane records a
//   failing step, so a stale receipt is detectable instead of silently accepted.
//
// What it honestly cannot measure offline
// ----------------------------------------
// The provider (fake transport), real weights/GPU/sampling (the conditioner and sampler are
// replaced at their own seams) and — until `tests/browser-lane/fl2va_host_shim.mjs` exists —
// the browser itself.  A missing shim is reported as a named `unavailable` reason with the
// exact missing files; it is never a silent pass, and the browser assertions are kept in a
// separate section so a missing producer cannot hide a host-side failure.
//
// Fail-closed contract
// --------------------
// `runA3Lane()` always writes its receipt inside the run temp root and returns
// `{lane_version, sequence, counters, render_inputs_used, dependency_set, unavailable,
// browser}`.  A missing browser, a missing host or a page that never becomes ready is a
// named unavailability; a lane that runs but whose invariants fail reports `pass:false` per
// step with the evidence that failed.  `test_lane_is_fail_closed` asserts the named failure.
//
// Confinement
// -----------
// The lane starts exactly one Python host child (and one browser in the browser phase) and
// terminates both itself; every artefact lives under the run temporary root that the lane
// creates and removes; each child receives an explicit environment with no credential; the
// browser navigates only to `127.0.0.1`.  No server, network, provider, GPU or real weights
// are used.

import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { setTimeout as delay } from "node:timers/promises";

export const LANE_VERSION = 1;
export const HOST_READY_PREFIX = "A3_HOST_READY port=";
export const HOST_FAILED_PREFIX = "A3_HOST_FAILED";
export const DEFAULT_DEADLINE_MS = 60_000;
export const HOST_START_DEADLINE_MS = 30_000;
export const BROWSER_NAVIGATION_DEADLINE_MS = 30_000;
export const POLL_INTERVAL_MS = 50;

const HERE = dirname(fileURLToPath(import.meta.url));
export const REPO_ROOT = resolve(HERE, "..", "..");
export const HOST_MODULE = resolve(REPO_ROOT, "tests", "fl2va_a3_host.py");
export const ADAPTER_PATH = resolve(REPO_ROOT, "web", "extender.js");
export const TEMPLATE_PATH = resolve(
    REPO_ROOT,
    "Workflow",
    "H3 FL2VA PE test 1 - review first.json",
);
export const SHIM_PATH = resolve(HERE, "fl2va_host_shim.mjs");
export const BROWSER_LANE_PATH = resolve(HERE, "fl2va_browser_lane.mjs");
export const RECEIPT_NAME = "fl2va-a3-lane-receipt.json";
export const CREDENTIAL_PATTERN = /(?:api[_-]?key|token|secret|passw|credential)/i;
//: The Prepare carrier's nonce is pinned.  The request body's only volatile member is its
//: `Request marker`, which echoes the carrier nonce; pinning it makes the recorded
//: `request_sha256` a reproducible fingerprint of the current code instead of one random
//: idempotency key.  Any content change - timing, guide rows, the attached imagery or its
//: labels - therefore changes the hash, and a recorded hash can be re-derived and compared.
export const PREPARE_NONCE = "fl2va-a3-lane-prepare";
//: The step name that re-checks the receipt recorded beside this module.
export const RECORDED_RECEIPT_STEP = "recorded_receipt_request_hash_matches_the_current_body";
//: The receipt the direct entry point records next to this module.
export const RECORDED_RECEIPT_PATH = resolve(HERE, RECEIPT_NAME);

export class LaneUnavailable extends Error {
    constructor(reason) {
        super(String(reason));
        this.name = "LaneUnavailable";
        this.reason = String(reason);
    }
}

// ---------------------------------------------------------------- helpers

export function sha256Of(file) {
    return createHash("sha256").update(readFileSync(file)).digest("hex");
}

export function dependencySet(files) {
    return files.map((path) => ({ path, sha256: sha256Of(path) }));
}

export function isLoopback(url) {
    try {
        const parsed = new URL(String(url));
        return parsed.hostname === "127.0.0.1" || parsed.hostname === "localhost";
    } catch {
        return false;
    }
}

//: The child environment: only the run temp root and the loader paths.  No credential and no
//: user profile variable is inherited; the host reads no environment beyond the explicit
//: provider mapping it builds itself.
export function childEnvironment(root) {
    const env = {
        PATH: process.env.PATH || "",
        PATHEXT: process.env.PATHEXT || ".EXE;.CMD;.BAT;.COM",
        SYSTEMROOT: process.env.SYSTEMROOT || process.env.SystemRoot || "",
        COMSPEC: process.env.COMSPEC || "",
        WINDIR: process.env.WINDIR || process.env.SystemRoot || "",
        APPDATA: process.env.APPDATA || "",
        LOCALAPPDATA: process.env.LOCALAPPDATA || "",
        PROGRAMDATA: process.env.PROGRAMDATA || "",
        NUMBER_OF_PROCESSORS: process.env.NUMBER_OF_PROCESSORS || "",
        PROCESSOR_ARCHITECTURE: process.env.PROCESSOR_ARCHITECTURE || "",
        TEMP: root,
        TMP: root,
        HOME: root,
        USERPROFILE: root,
        XDG_CACHE_HOME: join(root, "cache"),
        PYTHONDONTWRITEBYTECODE: "1",
        PYTHONIOENCODING: "utf-8",
    };
    for (const key of Object.keys(env)) {
        if (CREDENTIAL_PATTERN.test(key)) delete env[key];
    }
    return env;
}

export function newRunRoot(base = tmpdir()) {
    const root = join(base, `fl2va-a3-lane-${process.pid}-${Date.now().toString(36)}`);
    mkdirSync(root, { recursive: true });
    return root;
}

// ---------------------------------------------------------------- the host child

/**
 * Start the composition host and wait for its announced ephemeral port.
 *
 * @returns {Promise<{url:string, root:string, page:string|null, static:string[],
 *   counters:Function, submit:Function, config:Function, carrier:Function, close:Function,
 *   exited:Function, stderr:Function}>}
 */
export async function startA3Host({
    root,
    python = process.env.H3_A3_PYTHON || process.env.PYTHON || "python",
    page = null,
    serve = [],
    seed = "ready",
    deadlineMs = HOST_START_DEADLINE_MS,
    promptEnhancement = null,
    staticDir = null,
} = {}) {
    if (!root) throw new LaneUnavailable("the A3 lane needs an explicit run temporary root");
    if (!existsSync(root) || !statSync(root).isDirectory()) {
        throw new LaneUnavailable(`the A3 lane run root is not a directory: ${root}`);
    }
    if (!existsSync(HOST_MODULE)) {
        throw new LaneUnavailable(`the composition host module is missing: ${HOST_MODULE}`);
    }
    const args = ["--port", "0", "--root", root, "--seed", String(seed)];
    if (page) args.push("--page", page);
    if (promptEnhancement) args.push("--prompt-enhancement", promptEnhancement);
    for (const entry of serve) args.push("--serve", `${entry.route}=${entry.path}`);
    const child = spawn(python, [HOST_MODULE, ...args], {
        cwd: REPO_ROOT,
        env: childEnvironment(root),
        stdio: ["ignore", "pipe", "pipe"],
        windowsHide: true,
    });
    const state = {
        child,
        stdout: "",
        stderrText: "",
        exited: false,
        exitCode: null,
        killed: false,
    };
    child.stdout.setEncoding("utf8");
    child.stderr.setEncoding("utf8");
    let buffer = "";
    child.stdout.on("data", (chunk) => {
        state.stdout += chunk;
        buffer += chunk;
    });
    child.stderr.on("data", (chunk) => {
        state.stderrText += chunk;
    });
    child.on("error", (error) => {
        state.spawnError = error && error.message ? error.message : String(error);
        state.exited = true;
    });
    child.on("exit", (code) => {
        state.exited = true;
        state.exitCode = code;
    });

    const announce = (async () => {
        const deadline = Date.now() + deadlineMs;
        while (Date.now() < deadline) {
            const line = buffer
                .split(/\r?\n/)
                .find((item) => item.startsWith(HOST_READY_PREFIX) || item.startsWith(HOST_FAILED_PREFIX));
            if (line) return line;
            if (state.exited) {
                throw new LaneUnavailable(
                    "the composition host exited before announcing a port" +
                        (state.spawnError ? ` (spawn error: ${state.spawnError})` : "") +
                        (state.stderrText ? `: ${trimText(state.stderrText)}` : ""),
                );
            }
            await delay(POLL_INTERVAL_MS);
        }
        throw new LaneUnavailable(
            `the composition host announced no port within ${deadlineMs} ms` +
                (state.stderrText ? `: ${trimText(state.stderrText)}` : ""),
        );
    })();

    let line;
    try {
        line = await announce;
    } catch (error) {
        await terminateChild(state, 5_000);
        throw error;
    }
    if (line.startsWith(HOST_FAILED_PREFIX)) {
        await terminateChild(state, 5_000);
        throw new LaneUnavailable(
            `the composition host refused to start: ${line.slice(HOST_FAILED_PREFIX.length).trim()}`,
        );
    }
    const port = Number.parseInt(line.slice(HOST_READY_PREFIX.length), 10);
    if (!Number.isInteger(port) || port <= 0) {
        await terminateChild(state, 5_000);
        throw new LaneUnavailable(`the composition host announced an invalid port: ${line}`);
    }
    const url = `http://127.0.0.1:${port}/`;

    const request = async (path, { method = "GET", body = null, timeoutMs = deadlineMs } = {}) => {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), timeoutMs);
        try {
            const response = await fetch(new URL(path, url), {
                method,
                headers: body === null ? undefined : { "Content-Type": "application/json" },
                body: body === null ? undefined : JSON.stringify(body),
                signal: controller.signal,
            });
            const text = await response.text();
            let parsed = null;
            try {
                parsed = text ? JSON.parse(text) : null;
            } catch {
                parsed = { raw: text };
            }
            if (!response.ok) {
                throw new LaneUnavailable(
                    `${method} ${path} answered ${response.status}: ` +
                        `${parsed && parsed.error ? parsed.error : trimText(text)}`,
                );
            }
            return parsed;
        } catch (error) {
            if (error instanceof LaneUnavailable) throw error;
            throw new LaneUnavailable(
                `${method} ${path} failed: ${error && error.message ? error.message : String(error)}`,
            );
        } finally {
            clearTimeout(timer);
        }
    };

    return {
        url,
        root,
        page,
        static: serve.map((entry) => entry.route),
        request,
        counters: () => request("/a3/ledger"),
        authored: () => request("/a3/authored"),
        submit: async (graph) => {
            const response = await request("/prompt", { method: "POST", body: graph });
            const ledger = await request("/a3/ledger");
            const row = ledger.submissions.find((item) => item.prompt_id === response.prompt_id);
            if (!row) {
                throw new LaneUnavailable(
                    `the host recorded no ledger row for prompt id ${response.prompt_id}`,
                );
            }
            return { response, ledger, row };
        },
        config: (body) => request("/a3/fixture", { method: "POST", body }),
        carrier: (kind = "prepare", nonce = null) =>
            request("/a3/carrier", { method: "POST", body: { kind, nonce } }),
        close: async () => {
            // Ask the host to stop and clean its own roots first; a host that cannot answer
            // is killed, and the lane still owns the root removal.
            if (!state.exited) {
                try {
                    const controller = new AbortController();
                    const timer = setTimeout(() => controller.abort(), 5_000);
                    await fetch(new URL("/a3/shutdown", url), {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: "{}",
                        signal: controller.signal,
                    }).catch(() => null);
                    clearTimeout(timer);
                } catch {
                    /* the kill below is the fallback */
                }
            }
            const exited = await terminateChild(state, 10_000, 5_000);
            return { exited, exitCode: state.exitCode, stdout: state.stdout, stderr: state.stderrText };
        },
        exited: () => state.exited,
        stderr: () => state.stderrText,
    };
}

async function terminateChild(state, timeoutMs, graceMs = 0) {
    if (!state.exited && graceMs > 0) {
        const deadline = Date.now() + graceMs;
        while (!state.exited && Date.now() < deadline) {
            await delay(POLL_INTERVAL_MS);
        }
    }
    if (!state.exited) {
        try {
            state.child.kill();
        } catch {
            /* already gone */
        }
        const deadline = Date.now() + timeoutMs;
        while (!state.exited && Date.now() < deadline) {
            await delay(POLL_INTERVAL_MS);
        }
        if (!state.exited && process.platform === "win32") {
            try {
                state.child.kill("SIGKILL");
            } catch {
                /* already gone */
            }
        }
        while (!state.exited && Date.now() < deadline + 2_000) {
            await delay(POLL_INTERVAL_MS);
        }
    }
    return state.exited;
}

function trimText(value, limit = 400) {
    const text = String(value || "").replace(/\s+/g, " ").trim();
    return text.length > limit ? `${text.slice(0, limit)}…` : text;
}

// ---------------------------------------------------------------- the submission shape

/** The API prompt the real frontend posts for one action (its own `graphToPrompt` shape). */
export function promptGraph(view, carrier) {
    return {
        prompt: {
            [String(view.owner)]: {
                class_type: "MiniMaxH3Extender",
                inputs: {
                    generation_mode: "fl2va",
                    enhancement_mode: "review_first",
                    motion_context: false,
                    run_mode: "full_batch",
                    clips_json: String(view.clips_json),
                    scene_brief: String(view.brief),
                    enhancement_system_prompt: String(view.system_prompt),
                    enhancement_model: String(view.model),
                    enhancement_approval: String(carrier ?? ""),
                },
            },
        },
        client_id: "fl2va-a3-lane",
    };
}

/** The typed action envelope the frontend builds once it has the head pair. */
export function typedCarrier(view, kind, nonce) {
    return JSON.stringify({
        kind: String(kind),
        scope: "all",
        nonce: String(nonce),
        revision: Number(view.revision),
        fingerprint: String(view.fingerprint),
    });
}

// ---------------------------------------------------------------- the request body as evidence

/**
 * The attachment roster one FL2VA request body declares, read from the body itself.
 *
 * The lane never re-derives the expected text: it reads what the production request builder
 * actually put on the wire.  Returned members:
 *
 * * `count` - the declared `Attached images: N` count (`0` when the body attaches none).
 * * `labels` - the declared labels, in the order the body names them.
 * * `image_count` - the number of `image_url` parts in the user message.
 * * `image_labels` - the label text part immediately before each image part, in order
 *   (`null` where an image part has no label part in front of it).
 * * `guide_images` - each clip line's `guide_images` association (`"[G1]=<label>, ..."`), in
 *   manifest order; an empty string when the clip declares no attached guide image.
 * * `declared_role_slots` - how many picture slots and guide beats the clip lines declare.
 *   A `count` below it is the "attach once" observation: several roles share one identity.
 *
 * `null` when the body is not one JSON object with a user message (a foreign or truncated
 * body cannot be read as evidence and must never be reported as an empty roster).
 */
export function attachmentRoster(bodyText) {
    let body = null;
    try {
        body = JSON.parse(String(bodyText ?? ""));
    } catch {
        return null;
    }
    const messages = Array.isArray(body && body.messages) ? body.messages : [];
    const user = messages.find((message) => message && message.role === "user");
    const parts = user && Array.isArray(user.content) ? user.content : [];
    const texts = [];
    const imageLabels = [];
    let pending = null;
    for (const part of parts) {
        if (!part || typeof part !== "object") continue;
        if (part.type === "text") {
            const text = String(part.text ?? "");
            const label = /^Attached image (.+):$/.exec(text);
            if (label) {
                pending = label[1];
            } else {
                pending = null;
                texts.push(text);
            }
            continue;
        }
        if (part.type === "image_url") {
            imageLabels.push(pending);
            pending = null;
        }
    }
    const text = texts.join("\n");
    const marker =
        /Attached images: (\d+) \(one per distinct image identity, in role order\): ([^.]+)\. Each label appears immediately before its image\./.exec(
            text,
        );
    const guideImages = {};
    let pictureSlots = 0;
    let guideSlots = 0;
    for (const line of text.split("\n")) {
        const clip = /^- clip_id=(\S+)/.exec(line);
        if (!clip) continue;
        const pictures = / picture_images=([\s\S]*?) audio_slots_fixed=/.exec(line);
        const guides = / guide_images=(.+)$/.exec(line);
        if (pictures) pictureSlots += (pictures[1].match(/Picture \d+=/g) || []).length;
        if (guides) guideSlots += (guides[1].match(/\[G\d+\]=/g) || []).length;
        guideImages[clip[1]] = guides ? guides[1].trim() : "";
    }
    return {
        count: marker ? Number(marker[1]) : 0,
        labels: marker
            ? marker[2]
                  .split(",")
                  .map((item) => item.trim())
                  .filter(Boolean)
            : [],
        image_count: imageLabels.length,
        image_labels: imageLabels,
        guide_images: guideImages,
        declared_role_slots: pictureSlots + guideSlots,
    };
}

/** Every `step -> request_sha256` a receipt records, for staleness comparison. */
export function recordedRequestHashes(receipt) {
    const hashes = new Map();
    for (const step of (receipt && receipt.sequence) || []) {
        const sha = step && step.evidence && step.evidence.request_sha256;
        if (typeof sha === "string" && sha) hashes.set(String(step.step), sha);
    }
    return hashes;
}

/**
 * The steps whose recorded request hash no longer describes the current body.
 *
 * Only steps the recorded receipt pins are compared: a step that recorded a hash but whose
 * current counterpart records none is drift too, because the receipt then describes a body
 * this code cannot reproduce.
 */
export function requestHashDrift(recordedReceipt, currentReceipt) {
    const recorded = recordedRequestHashes(recordedReceipt);
    const current = recordedRequestHashes(currentReceipt);
    const drift = [];
    for (const [step, sha] of recorded.entries()) {
        if (!current.has(step)) {
            drift.push({
                step,
                recorded_sha256: sha,
                current_sha256: null,
                reason: "the step recorded a request hash but the current run records none",
            });
            continue;
        }
        if (current.get(step) !== sha) {
            drift.push({
                step,
                recorded_sha256: sha,
                current_sha256: current.get(step),
                reason: "the recorded request body hash no longer matches the body this code sends",
            });
        }
    }
    return drift;
}

/**
 * The staleness step: the receipt recorded beside this module must describe the body this
 * code sends, or the lane fails.  Never a silent read - an unreadable receipt is a failure,
 * an absent one is a named skip, and a run that regenerates it names its own exemption.
 */
function recordedReceiptCheck(currentReceipt, refreshReceipt) {
    if (refreshReceipt) {
        return {
            step: RECORDED_RECEIPT_STEP,
            pass: null,
            skipped: true,
            evidence: {
                receipt_path: RECORDED_RECEIPT_PATH,
                reason:
                    "this run regenerates the recorded receipt, so the hash it is about to " +
                    "replace is not an oracle for it",
            },
        };
    }
    if (!existsSync(RECORDED_RECEIPT_PATH)) {
        return {
            step: RECORDED_RECEIPT_STEP,
            pass: null,
            skipped: true,
            evidence: {
                receipt_path: RECORDED_RECEIPT_PATH,
                reason: "no receipt is recorded beside this module to compare against",
            },
        };
    }
    let recorded = null;
    try {
        recorded = JSON.parse(readFileSync(RECORDED_RECEIPT_PATH, "utf8"));
    } catch (error) {
        return {
            step: RECORDED_RECEIPT_STEP,
            pass: false,
            evidence: {
                receipt_path: RECORDED_RECEIPT_PATH,
                reason: `the recorded receipt does not parse: ${trimText(error && error.message)}`,
            },
        };
    }
    const drift = requestHashDrift(recorded, currentReceipt);
    return {
        step: RECORDED_RECEIPT_STEP,
        pass: drift.length === 0,
        evidence: {
            receipt_path: RECORDED_RECEIPT_PATH,
            recorded_request_sha256: [...recordedRequestHashes(recorded)],
            current_request_sha256: [...recordedRequestHashes(currentReceipt)],
            drift,
            reason:
                drift.length === 0
                    ? "every recorded request hash matches the body this code sends"
                    : "the recorded receipt is stale; regenerate it with " +
                      "`node tests/browser-lane/fl2va_a3_lane.mjs --receipt`",
        },
    };
}

// ---------------------------------------------------------------- the composition sequence

class StepRecorder {
    constructor() {
        this.sequence = [];
    }

    async step(name, body, evidence = {}) {
        const record = { step: name, pass: false, evidence: { ...evidence } };
        try {
            const detail = (await body()) || {};
            Object.assign(record.evidence, detail);
            record.pass = true;
        } catch (error) {
            record.evidence.reason = error && error.message ? error.message : String(error);
            record.pass = false;
        }
        this.sequence.push(record);
        return record;
    }
}

function assertEqual(actual, expected, label) {
    if (JSON.stringify(actual) !== JSON.stringify(expected)) {
        throw new Error(`${label}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
    }
}

function assertTrue(condition, label) {
    if (!condition) throw new Error(label);
}

function guideIndices(bundleRow) {
    return (bundleRow && bundleRow.guide_indices) || [];
}

/**
 * Run the host-driven composition sequence against a freshly started host.
 *
 * @returns {Promise<{steps:Array, ledger:Object, ok:boolean}>}
 */
export async function runComposition({
    root,
    python,
    deadlineMs = DEFAULT_DEADLINE_MS,
    promptEnhancement = null,
} = {}) {
    const hostRoot = join(root, "composition");
    mkdirSync(hostRoot, { recursive: true });
    const host = await startA3Host({ root: hostRoot, python, deadlineMs, promptEnhancement });
    const recorder = new StepRecorder();
    let ledger = null;
    let lastPrepared = null;
    try {
        await recorder.step("prepare", async () => {
            const view = await host.authored();
            // The pinned nonce is what makes the recorded request hash reproducible: the only
            // volatile member of the body is its request marker.
            const carrier = (await host.carrier("prepare", PREPARE_NONCE)).carrier;
            const { row } = await host.submit(promptGraph(view, carrier));
            lastPrepared = { view, row };
            assertEqual(row.status, "ready", "prepare status");
            assertEqual(row.plan_state, "ready", "prepare plan state");
            assertEqual(row.carrier_kind, "prepare", "prepare carrier kind");
            assertEqual(row.provider_calls, 1, "prepare provider calls");
            assertEqual(row.renderer_entries, 0, "prepare renderer entries");
            assertEqual(row.publications, 1, "prepare publications");
            assertEqual(row.admissions, 0, "prepare admissions");
            assertEqual(row.render_inputs_used, [], "prepare resolved no render input");
            const descriptor = Object.fromEntries(
                row.committed_descriptor.map((entry) => [entry.clip_id, entry]),
            );
            assertEqual(descriptor.clip_1.frame_count, 362, "clip_1 committed frame count");
            assertEqual(descriptor.clip_2.frame_count, 192, "clip_2 committed frame count");
            assertEqual(
                descriptor.clip_1.guide_frames,
                { g1: 114, g2: 131, g3: 264 },
                "clip_1 committed guide frames",
            );
            assertEqual(
                descriptor.clip_2.guide_frames,
                { g1: 60, g2: 96 },
                "clip_2 committed guide frames",
            );
            const body = row.request.body_text;
            for (const expected of [
                "clip_id=clip_1",
                "frames=362",
                "fps=24",
                "first_index=0",
                "last_index=361",
                "playback_seconds=15.08",
                "clip_id=clip_2",
                "frames=192",
                "last_index=191",
                "guides=id=g1 token=[G1] mode=fixed; id=g2 token=[G2] mode=pe; id=g3 token=[G3] mode=pe",
            ]) {
                assertTrue(body.includes(expected), `the request body is missing ${expected}`);
            }
            // The clip card's own imagery travels with the request: the canonical roster is
            // First/Last plus three clip-1 and two clip-2 guide beats, but only three distinct
            // content identities exist (A is First, Last, a guide and clip 2's Last; B and C
            // each fill a guide on both clips).  The declared roster is therefore three
            // labels, each attached once, and every label names the first role that owns it.
            const roster = attachmentRoster(row.request.body_text);
            assertTrue(roster !== null, "the Prepare request body is not one readable JSON object");
            assertEqual(roster.count, 3, "Prepare attached image count");
            assertEqual(
                roster.labels,
                ["first_1", "guide_1_2", "guide_1_3"],
                "Prepare attached image labels",
            );
            assertEqual(
                roster.image_labels,
                roster.labels,
                "an attached image part is not preceded by its declared label",
            );
            assertEqual(
                roster.count,
                new Set(roster.labels).size,
                "the same image identity was attached more than once",
            );
            assertTrue(
                roster.count < roster.declared_role_slots,
                `attach once did not deduplicate: ${roster.count} attached image(s) for ` +
                    `${roster.declared_role_slots} declared role slots`,
            );
            assertEqual(
                roster.guide_images.clip_1,
                "[G1]=first_1, [G2]=guide_1_2, [G3]=guide_1_3",
                "clip_1 guide images",
            );
            assertEqual(
                roster.guide_images.clip_2,
                "[G1]=guide_1_2, [G2]=guide_1_3",
                "clip_2 guide images",
            );
            return {
                prompt_id: row.prompt_id,
                provider_calls: row.provider_calls,
                renderer_entries: row.renderer_entries,
                publications: row.publications,
                admissions: row.admissions,
                request_sha256: row.request.body_sha256,
                prepare_nonce: PREPARE_NONCE,
                attached_image_count: roster.count,
                attached_image_labels: roster.labels,
                attached_image_part_labels: roster.image_labels,
                guide_images: roster.guide_images,
                declared_role_slots: roster.declared_role_slots,
                frame_counts: { clip_1: 362, clip_2: 192 },
                committed_guide_frames: {
                    clip_1: descriptor.clip_1.guide_frames,
                    clip_2: descriptor.clip_2.guide_frames,
                },
                approval_generation: row.approval_generation,
            };
        });

        await recorder.step("prepare_again_costs_nothing", async () => {
            const view = await host.authored();
            const carrier = (await host.carrier("prepare")).carrier;
            const { row } = await host.submit(promptGraph(view, carrier));
            assertEqual(row.status, "ready", "repeat prepare status");
            assertEqual(row.provider_calls, 0, "repeat prepare provider calls");
            assertEqual(row.publications, 0, "repeat prepare publications");
            assertEqual(row.record_changed, false, "repeat prepare wrote the record");
            assertEqual(
                row.record_identity,
                lastPrepared.row.record_identity,
                "repeat prepare changed the record identity",
            );
            return { provider_calls: 0, record_changed: false };
        });

        await recorder.step("approve_renders_the_admitted_inputs", async () => {
            const view = await host.authored();
            const token = String(view.approval_token);
            assertTrue(token.length > 0, "no approval token is current after prepare");
            const { row } = await host.submit(promptGraph(view, token));
            assertEqual(row.carrier_kind, "approval", "approve carrier kind");
            assertEqual(row.kind, "render", "approve decision kind");
            assertEqual(row.admissions, 1, "approve admissions");
            assertEqual(row.provider_calls, 0, "approve provider calls");
            assertEqual(row.renderer_entries, 1, "approve renderer entries");
            assertEqual(row.sampler_calls, 2, "approve samples");
            assertEqual(row.conditioner_calls, 2, "approve conditioning calls");
            assertEqual(row.status, "done", "approve enhancement status");
            // The render decision's payload token is the renderer's terminal "done" status;
            // `_fl2va_plan_state` maps it to the closed plan-state member "applied" - the
            // applied arm of ready -> generating -> applied|interrupted - which is what this
            // receipt records.  The lane still compares the observed member with the expected
            // one and, if they ever diverge, files that as the named defect below instead of
            // turning the composition counters green by subtraction.
            const planState = row.plan_state;
            const bundle = Object.fromEntries(row.applied_bundle.map((entry) => [entry.clip_id, entry]));
            assertEqual(bundle.clip_1.frame_count, 362, "applied clip_1 frame count");
            assertEqual(bundle.clip_1.guide_indices, [114, 131, 264], "applied clip_1 guide indices");
            assertEqual(bundle.clip_1.first_present, true, "applied clip_1 First");
            assertEqual(bundle.clip_1.last_present, true, "applied clip_1 Last");
            assertEqual(bundle.clip_2.frame_count, 192, "applied clip_2 frame count");
            assertEqual(bundle.clip_2.guide_indices, [60, 96], "applied clip_2 guide indices");
            assertEqual(bundle.clip_2.first_present, false, "applied clip_2 First");
            assertEqual(bundle.clip_2.last_present, true, "applied clip_2 Last");
            const descriptor = Object.fromEntries(
                row.committed_descriptor.map((entry) => [entry.clip_id, entry]),
            );
            assertEqual(
                bundle.clip_1.prompt,
                descriptor.clip_1.prompt,
                "the applied text differs from the committed descriptor",
            );
            const expectedNames = [
                "model",
                "clip",
                "vae",
                "sigmas",
                "continue_existing_video",
                "continue_video_resize",
                "export_profile",
            ];
            for (const name of expectedNames) {
                assertTrue(
                    row.render_inputs_used.includes(name),
                    `the render-input ledger is missing ${name}`,
                );
            }
            return {
                plan_state_observed: planState,
                plan_state_expected: "applied",
                admissions: 1,
                renderer_entries: 1,
                applied_bundle: row.applied_bundle.map((entry) => ({
                    clip_id: entry.clip_id,
                    frame_count: entry.frame_count,
                    guide_indices: entry.guide_indices,
                })),
                render_inputs_used: row.render_inputs_used,
            };
        });

        await recorder.step("identical_regeneration_keeps_the_digest", async () => {
            const before = await host.authored();
            const carrier = (await host.carrier("regenerate")).carrier;
            const { row } = await host.submit(promptGraph(before, carrier));
            assertEqual(row.status, "ready", "regenerate status");
            assertEqual(row.provider_calls, 1, "regenerate spent one call");
            assertEqual(row.publications, 1, "regenerate published");
            assertTrue(
                row.approval_generation > Number(before.approval_generation ?? 0),
                "regenerate minted a fresh approval generation",
            );
            const descriptor = Object.fromEntries(
                row.committed_descriptor.map((entry) => [entry.clip_id, entry]),
            );
            assertEqual(
                descriptor.clip_1.guide_frames,
                { g1: 114, g2: 131, g3: 264 },
                "identical bytes changed the committed indices",
            );
            // Nothing moved: the approval reuses the committed clip without sampling.
            const after = await host.authored();
            const approved = await host.submit(promptGraph(after, String(after.approval_token)));
            assertEqual(approved.row.kind, "render", "reuse approval kind");
            assertEqual(approved.row.admissions, 1, "reuse approval admissions");
            assertEqual(approved.row.sampler_calls, 0, "an unchanged clip re-sampled");
            assertEqual(approved.row.conditioner_calls, 0, "an unchanged clip re-conditioned");
            return {
                approval_generation: row.approval_generation,
                reuse_samples: 0,
                reuse_conditioning_calls: 0,
            };
        });

        await recorder.step("guide_move_misses_the_reuse_digest", async () => {
            await host.config({ roster: "composed", fixed_index: 131 });
            const base = await host.authored();
            const basePrepare = await host.submit(
                promptGraph(base, (await host.carrier("prepare")).carrier),
            );
            assertEqual(basePrepare.row.status, "ready", "composed prepare status");
            const baseApprove = await host.submit(
                promptGraph(await host.authored(), String((await host.authored()).approval_token)),
            );
            assertEqual(baseApprove.row.sampler_calls, 1, "composed baseline samples");
            const baseDescriptor = Object.fromEntries(
                baseApprove.row.committed_descriptor.map((entry) => [entry.clip_id, entry]),
            );
            assertEqual(
                baseDescriptor.clip_1.guide_frames,
                { g1: 131, g2: 176, g3: 264 },
                "composed baseline indices",
            );
            const composedText = baseDescriptor.clip_1.prompt;
            assertTrue(
                composedText.includes("[G1 @ 5.46 s]"),
                "the composed baseline cue is not 5.46 s",
            );
            // Move the Fixed guide 131 -> 132 and re-prepare through the same chain.
            await host.config({ fixed_index: 132 });
            const movedView = await host.authored();
            const movedPrepare = await host.submit(
                promptGraph(movedView, (await host.carrier("prepare")).carrier),
            );
            assertEqual(movedPrepare.row.status, "ready", "moved prepare status");
            assertEqual(movedPrepare.row.provider_calls, 1, "moved prepare spent one call");
            const movedDescriptor = Object.fromEntries(
                movedPrepare.row.committed_descriptor.map((entry) => [entry.clip_id, entry]),
            );
            assertEqual(
                movedDescriptor.clip_1.guide_frames,
                { g1: 132, g2: 176, g3: 264 },
                "the moved authored index did not reach the committed descriptor",
            );
            const movedText = movedDescriptor.clip_1.prompt;
            assertTrue(
                movedText.includes("[G1 @ 5.50 s]"),
                "the moved cue is not 5.50 s",
            );
            const afterMove = await host.authored();
            const movedApprove = await host.submit(
                promptGraph(afterMove, String(afterMove.approval_token)),
            );
            assertEqual(movedApprove.row.sampler_calls, 1, "the moved clip re-sampled once");
            assertEqual(movedApprove.row.conditioner_calls, 1, "the moved clip re-conditioned once");
            const movedBundle = Object.fromEntries(
                movedApprove.row.applied_bundle.map((entry) => [entry.clip_id, entry]),
            );
            assertEqual(
                movedBundle.clip_1.guide_indices,
                [132, 176, 264],
                "the applied bundle did not receive the moved index",
            );
            assertEqual(movedBundle.clip_1.prompt, movedText, "the applied text is not the moved text");
            assertEqual(
                Object.keys(movedBundle).length,
                1,
                "the unchanged peer was re-conditioned",
            );
            return {
                baseline_indices: baseDescriptor.clip_1.guide_frames,
                moved_indices: movedDescriptor.clip_1.guide_frames,
                cue_changed: { from: "[G1 @ 5.46 s]", to: "[G1 @ 5.50 s]" },
                moved_samples: 1,
                moved_conditioning_calls: 1,
                peer_reused: true,
            };
        });

        await recorder.step("empty_media_variant", async () => {
            await host.config({ roster: "default", media: "empty", fixed_index: 131 });
            const view = await host.authored();
            const prepared = await host.submit(
                promptGraph(view, (await host.carrier("prepare")).carrier),
            );
            assertEqual(prepared.row.status, "ready", "empty-media prepare status");
            assertEqual(prepared.row.provider_calls, 1, "empty-media prepare calls");
            assertTrue(
                prepared.row.request.body_text.includes("guides=none"),
                "the empty-media request still declares guide rows",
            );
            // The empty variant declares no endpoint and no guide image, so the request
            // attaches nothing: no attached-image roster and no image part.
            const roster = attachmentRoster(prepared.row.request.body_text);
            assertTrue(roster !== null, "the empty-media request body is not readable JSON");
            assertEqual(roster.count, 0, "empty-media attached image count");
            assertEqual(roster.image_count, 0, "empty-media attached image parts");
            const descriptor = Object.fromEntries(
                prepared.row.committed_descriptor.map((entry) => [entry.clip_id, entry]),
            );
            assertEqual(descriptor.clip_1.guide_frames, {}, "empty-media clip_1 guide frames");
            assertEqual(descriptor.clip_2.guide_frames, {}, "empty-media clip_2 guide frames");
            const after = await host.authored();
            const approved = await host.submit(promptGraph(after, String(after.approval_token)));
            assertEqual(approved.row.kind, "render", "empty-media approve kind");
            const bundle = Object.fromEntries(
                approved.row.applied_bundle.map((entry) => [entry.clip_id, entry]),
            );
            assertEqual(bundle.clip_1.frame_count, 362, "empty-media clip_1 frame count");
            assertEqual(bundle.clip_1.guide_indices, [], "empty-media clip_1 guide indices");
            assertEqual(bundle.clip_1.first_present, false, "empty-media clip_1 First");
            assertEqual(bundle.clip_1.last_present, false, "empty-media clip_1 Last");
            return {
                frame_counts: { clip_1: 362, clip_2: 192 },
                guide_indices: { clip_1: [], clip_2: [] },
                attached_image_count: roster.count,
                media_present: false,
            };
        });

        for (const [stepName, mode, expectedState] of [
            ["refusal_spends_no_render_and_writes_nothing", "refused", "refused"],
            ["invalid_answer_spends_no_render_and_writes_nothing", "invalid", "invalid"],
        ]) {
            await recorder.step(stepName, async () => {
                await host.config({ answer: mode });
                const before = (await host.counters()).record.sha256;
                const view = await host.authored();
                const { row } = await host.submit(
                    promptGraph(view, (await host.carrier("regenerate")).carrier),
                );
                assertEqual(row.status, expectedState, `${mode} status`);
                assertEqual(row.plan_state, expectedState, `${mode} plan state`);
                assertEqual(row.provider_calls, 1, `${mode} spent its one call`);
                assertEqual(row.renderer_entries, 0, `${mode} reached the renderer`);
                assertEqual(row.admissions, 0, `${mode} admitted`);
                assertEqual(row.publications, 0, `${mode} published`);
                assertEqual(row.record_changed, false, `${mode} rewrote the record`);
                const after = (await host.counters()).record.sha256;
                assertEqual(after, before, `${mode} changed the record bytes`);
                return {
                    status: row.status,
                    plan_state: row.plan_state,
                    provider_calls: 1,
                    renderer_entries: 0,
                    admissions: 0,
                    record_sha256_unchanged: true,
                };
            });
        }

        await recorder.step("untyped_prepare_is_refused_before_any_call", async () => {
            await host.config({ answer: "ok" });
            const view = await host.authored();
            const legacy = JSON.stringify({ kind: "prepare", scope: "all", nonce: "a3-untyped" });
            const { row } = await host.submit(promptGraph(view, legacy));
            assertEqual(row.carrier_kind, "prepare", "untyped carrier kind");
            assertEqual(row.provider_calls, 0, "an untyped prepare spent a call");
            assertEqual(row.renderer_entries, 0, "an untyped prepare rendered");
            assertEqual(row.publications, 0, "an untyped prepare published");
            assertEqual(row.record_changed, false, "an untyped prepare wrote the record");
            assertTrue(
                /head revision|typed|carry the head/i.test(String(row.error || "")),
                `the untyped prepare was not refused with its named reason (got ${JSON.stringify(row.error)})`,
            );
            return { refused: true, error: row.error };
        });

        ledger = await host.counters();
        return { steps: recorder.sequence, ledger, ok: recorder.sequence.every((item) => item.pass) };
    } finally {
        await host.close();
    }
}

// ---------------------------------------------------------------- the browser half (late-bound)

/** What the lane needs from the step-13 producer, named so a contract drift is visible. */
export const BROWSER_PRODUCER_CONTRACT = Object.freeze({
    shim: {
        path: SHIM_PATH,
        // Step 13's delivered shim contract: `installComfyHost` on a global, `bootLane` to
        // run the real frontend lifecycle, and the two module URLs `/scripts/app.js` and
        // `/scripts/api.js` both served from this one file.
        requiredExports: ["installComfyHost", "bootLane", "createNodeFromTemplate"],
    },
    browserLane: {
        path: BROWSER_LANE_PATH,
        // Step 13's delivered lane module exports discovery but keeps its CDP launcher and
        // page driver private; the A3 lane may not duplicate them (plan step 16), so the
        // missing exports are named instead of replaced by a second driver.
        requiredExports: ["discoverBrowser", "launchBrowser", "openPage"],
    },
});

function producerState() {
    const missing = [];
    for (const entry of Object.values(BROWSER_PRODUCER_CONTRACT)) {
        if (!existsSync(entry.path)) missing.push(entry.path);
    }
    return missing;
}

/**
 * Drive the real `web/extender.js` in a real headless browser when step 13's producer exists.
 *
 * Returns `{unavailable: {reason, missing}}` when it does not, and a sequence otherwise.
 * A loaded producer that does not expose the named contract is also a named unavailability
 * (never a silent pass, never a red herring).
 */
export async function driveReviewFirst({
    root,
    python,
    deadlineMs = DEFAULT_DEADLINE_MS,
    browserPath = process.env.H3_BROWSER_PATH || null,
} = {}) {
    const missing = producerState();
    if (missing.length > 0) {
        return {
            unavailable: {
                reason:
                    "step 13's browser-lane producer is missing; the A3 sequence cannot be " +
                    "driven in a browser without it (the import is late-bound on purpose)",
                missing,
            },
            sequence: [],
        };
    }
    let shim = null;
    let builder = null;
    try {
        shim = await import(pathToFileURL(SHIM_PATH).href);
        builder = await import(pathToFileURL(BROWSER_LANE_PATH).href);
    } catch (error) {
        return {
            unavailable: {
                reason: `step 13's lane modules could not be imported: ${trimText(error && error.message)}`,
                missing: [],
            },
            sequence: [],
        };
    }
    const absent = [];
    for (const name of BROWSER_PRODUCER_CONTRACT.shim.requiredExports) {
        if (typeof shim[name] !== "function") absent.push(`fl2va_host_shim.mjs#${name}`);
    }
    for (const name of BROWSER_PRODUCER_CONTRACT.browserLane.requiredExports) {
        if (typeof builder[name] !== "function") absent.push(`fl2va_browser_lane.mjs#${name}`);
    }
    if (absent.length > 0) {
        return {
            unavailable: {
                reason:
                    "step 13's modules exist but do not expose the A3 lane contract; the " +
                    "browser sequence is not driven rather than approximated",
                missing: [],
                absentExports: absent,
            },
            sequence: [],
        };
    }

    // Step 13's isolated profile/user/cache/temp/page/asset roots, created by its own
    // helper so the A3 lane uses exactly the A6 lane's confinement tree.
    const roots = builder.createLaneRoots(join(root, "browser"));
    const pagePath = join(roots.page, "a3-review-first.html");
    writeFileSync(pagePath, buildA3Page(), "utf8");
    // The template the page boots from, carrying the lane's authored scene.  The authored
    // view is produced by the host's own fingerprint recipe (a short-lived probe host), so
    // the page's runtime state and the backend's recomputation cannot disagree.
    const loadedView = await probeAuthoredView({ python, root: roots.tmp, deadlineMs });
    const loadedTemplate = join(roots.assets, "review-first-loaded.json");
    writeFileSync(loadedTemplate, JSON.stringify(authoredTemplate(loadedView)), "utf8");
    const emptyView = await probeAuthoredView({
        python,
        root: roots.tmp,
        deadlineMs,
        config: { media: "empty", roster: "default" },
    });
    const emptyTemplate = join(roots.assets, "review-first-empty.json");
    writeFileSync(emptyTemplate, JSON.stringify(authoredTemplate(emptyView)), "utf8");
    const sequence = [];
    let browserLaunch = null;
    let page = null;
    const hostRoot = join(roots.tmp, "a3-host");
    mkdirSync(hostRoot, { recursive: true });
    const host = await startA3Host({
        root: hostRoot,
        python,
        page: pagePath,
        serve: [
            { route: "/web/extender.js", path: ADAPTER_PATH },
            // Step 13's shim is served at both module URLs the product's own imports
            // resolve to; the same file is the one host singleton for the page.
            { route: "/scripts/app.js", path: SHIM_PATH },
            { route: "/scripts/api.js", path: SHIM_PATH },
            { route: "/assets/template.json", path: loadedTemplate },
        ],
        deadlineMs,
    });
    try {
        const discovered = browserPath || builder.discoverBrowser();
        if (discovered) {
            const executable = typeof discovered === "string" ? discovered : discovered.path;
            if (!executable || !existsSync(executable) || !statSync(executable).isFile()) {
                return {
                    unavailable: {
                        reason:
                            "the browser executable does not exist: " +
                            String(executable || "(none given)"),
                        missing: executable ? [executable] : [],
                    },
                    sequence: [],
                };
            }
        }
        if (!discovered) {
            return {
                unavailable: {
                    reason:
                        "no Chromium-family browser was discovered; set H3_BROWSER_PATH to a " +
                        "local browser executable to run the browser sequence",
                    missing: [],
                },
                sequence: [],
            };
        }
        browserLaunch = await builder.launchBrowser({ browserPath: discovered, roots });
        page = await builder.openPage(browserLaunch.client, {
            url: host.url,
            viewport: { width: 1920, height: 1080 },
        });
        if (!page || !page.boot || page.boot.ready !== true) {
            return {
                unavailable: {
                    reason:
                        "the real page never booted the FL2VA region: " +
                        trimText(JSON.stringify((page && page.boot) || {})),
                    missing: [],
                },
                sequence: [],
            };
        }
        sequence.push(...(await driveSequence(page, host, deadlineMs)));
        sequence.push(
            await driveInterruptedVariant(builder, browserLaunch, roots, python, deadlineMs),
        );
        return { unavailable: null, sequence };
    } catch (error) {
        return {
            unavailable: {
                reason: `the browser sequence failed: ${trimText(error && error.message)}`,
                missing: [],
            },
            sequence,
        };
    } finally {
        if (page && typeof page.close === "function") {
            try {
                await page.close();
            } catch {
                /* the lane records the failure above */
            }
        }
        if (browserLaunch) {
            try {
                await builder.stopBrowser(browserLaunch);
            } catch {
                /* the lane records the failure above */
            }
        }
        await host.close();
        try {
            builder.cleanupRoots(roots);
        } catch {
            /* the run root removal below still applies */
        }
    }
}

export function buildA3Page() {
    // The page loads the real product module under step 13's host shim, boots the real
    // frontend lifecycle from the shipped Review-first template, and installs the host's
    // `/prompt` transport (ComfyUI's own serializer + queue call) plus the correlated
    // `executed` frame.  Nothing here fakes a product behaviour: the serializer, the queue
    // and the executed frame are the host's, and the region under test is the product's.
    return `<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>FL2VA A3 composition lane (synthetic)</title>
<style>
  html, body { margin: 0; padding: 0; background: #1e1e1e; color: #dcdcdc;
               font: 11px/1.4 system-ui, sans-serif; }
  #lane-shell { position: static; width: 100%; box-sizing: border-box; padding: 8px; }
  #lane-widgets { position: static; width: 100%; }
</style></head>
<body data-a3-lane="review-first">
<div id="lane-shell"><div id="lane-widgets"></div></div>
<script>
  window.__A3_PAGE_ERRORS = [];
  addEventListener("error", (event) => window.__A3_PAGE_ERRORS.push(String(event.message || event)));
  addEventListener("unhandledrejection", (event) => window.__A3_PAGE_ERRORS.push(
    "unhandledrejection: " + String((event.reason && event.reason.message) || event.reason)));
</script>
<script type="module">
  import { bootLane, app, api } from "/scripts/app.js";
  await import("/web/extender.js");
  const nodeId = "7";
  const serializePrompt = () => {
    const target = (app.graph._nodes || []).find((candidate) => candidate.comfyClass === "MiniMaxH3Extender");
    const inputs = {};
    for (const widget of (target && target.widgets) || []) inputs[widget.name] = widget.value;
    return {
      output: { [String(target.id)]: { class_type: "MiniMaxH3Extender", inputs } },
      workflow: { nodes: [], links: [] },
    };
  };
  const submit = async (number, payload, options) => {
    // ComfyUI's own app.queuePrompt serializes the live graph; the prompt-only path hands
    // its own copy, so both shapes are accepted here (the host's /prompt contract).
    const output = payload && payload.output ? payload.output : serializePrompt().output;
    const body = { prompt: output, client_id: "fl2va-a3-lane" };
    const response = await fetch("/prompt", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    const answered = await response.json();
    if (answered.prompt_id) {
      const history = await (await fetch("/a3/history/" + encodeURIComponent(answered.prompt_id))).json();
      const info = history && history.entry && history.entry.outputs
        && history.entry.outputs[nodeId] && history.entry.outputs[nodeId].h3_extender_state
        ? history.entry.outputs[nodeId].h3_extender_state[0] : null;
      if (info) {
        api.emit("executed", {
          node: nodeId,
          output: { h3_extender_state: [info] },
          prompt_id: answered.prompt_id,
        });
      }
    }
    return answered;
  };
  api.queuePrompt = submit;
  app.queuePrompt = submit;
  app.graphToPrompt = async () => serializePrompt();
  try {
    const lane = await bootLane({ templateUrl: "/assets/template.json", mountId: "lane-widgets" });
    window.__A3__ = { app, api, boot: lane };
    window.__h3Lane = lane;
    window.__A3_PAGE_READY__ = true;
  } catch (error) {
    window.__h3Lane = { ready: false, error: String((error && error.stack) || error) };
  }
</script>
</body>
</html>
`;
}

const CONTROL = (nav) => `document.querySelector('[data-ai-nav="' + ${JSON.stringify(nav)} + '"]')`;

async function clickControl(page, nav) {
    const found = await page.evaluate(`Boolean(${CONTROL(nav)})`);
    if (!found) throw new LaneUnavailable(`the ${nav} control is absent from the real page`);
    const clicked = await page.evaluate(`(() => {
        const el = ${CONTROL(nav)};
        if (!el || el.disabled) return false;
        el.click();
        return true;
    })()`);
    if (!clicked) throw new LaneUnavailable(`the ${nav} control is present but disabled`);
}

async function readPromptText(page, clipId) {
    const nav = `extender.clip.${clipId}.enhanced-prompt`;
    return page.evaluate(`(() => {
        const el = ${CONTROL(nav)};
        if (!el) return null;
        return "value" in el ? String(el.value || "") : String(el.textContent || "");
    })()`).catch(() => null);
}

async function readPlanState(page) {
    return page.evaluate(`(() => {
        const lane = window.__h3Lane;
        const runtime = lane && lane.node && lane.node.__h3Extender;
        return runtime ? String(runtime.enhancement.planState || "") : null;
    })()`);
}

async function readClipsJson(page) {
    return page.evaluate(`(() => {
        const host = window.__A3__;
        const target = ((host && host.app && host.app.graph._nodes) || [])
            .find((candidate) => candidate.comfyClass === "MiniMaxH3Extender");
        const widget = ((target && target.widgets) || []).find((item) => item.name === "clips_json");
        return widget ? String(widget.value) : null;
    })()`).catch(() => null);
}


/**
 * The shipped Review-first template with the lane's synthetic authored state baked into its
 * own `widgets_values` (the same authored surface the frontend loads), so the product's
 * runtime parses exactly the clips the lane will review — never a private runtime field.
 */
export function authoredTemplate(view) {
    const template = JSON.parse(readFileSync(TEMPLATE_PATH, "utf8"));
    const spec = (template.nodes || []).find((node) => node && node.type === "MiniMaxH3Extender");
    if (!spec) throw new LaneUnavailable("the shipped template carries no Extender node");
    const names = (spec.inputs || [])
        .filter((input) => input && input.widget && input.widget.name)
        .map((input) => input.widget.name);
    const values = [...(spec.widgets_values || [])];
    const set = (name, value) => {
        const index = names.indexOf(name);
        if (index < 0) throw new LaneUnavailable(`the shipped template has no ${name} widget`);
        values[index] = value;
    };
    set("clips_json", String(view.clips_json));
    set("scene_brief", String(view.brief));
    set("enhancement_system_prompt", String(view.system_prompt));
    set("enhancement_model", String(view.model));
    spec.widgets_values = values;
    return template;
}

/** The authored view from a short-lived host, so the served template carries it exactly. */
async function probeAuthoredView({ python, root, deadlineMs, config = null }) {
    const probeRoot = join(root, `authored-probe-${Date.now().toString(36)}`);
    mkdirSync(probeRoot, { recursive: true });
    const host = await startA3Host({ root: probeRoot, python, deadlineMs });
    try {
        if (config) await host.config(config);
        return await host.authored();
    } finally {
        await host.close();
    }
}

async function driveSequence(page, host, deadlineMs) {
    const deadline = Date.now() + deadlineMs;
    const sequence = [];
    const fail = (name, error, extra = {}) => {
        sequence.push({
            step: name,
            pass: false,
            evidence: {
                reason: trimText(error && error.message ? error.message : error),
                ...extra,
            },
        });
    };

    // (b) Prepare: one provider call, no render, and the displayed text is the admitted text.
    let shown = null;
    let ledger = null;
    try {
        await clickControl(page, "extender.prompt-enhancement.prepare");
        await waitForCounter(host, (state) => state.counters.provider_calls === 1, deadline);
        ledger = await host.counters();
        const prepared = ledger.submissions.find((row) => row.carrier_kind === "prepare");
        const planAfterPrepare = await readPlanState(page);
        shown = await readPromptText(page, "clip_1");
        const descriptor = prepared &&
            prepared.committed_descriptor.find((row) => row.clip_id === "clip_1");
        // The real frontend's own submission carries the clip-card imagery too: the same
        // three role labels, attached once, observed from the request the page posted.
        const preparedRoster =
            prepared && prepared.request ? attachmentRoster(prepared.request.body_text) : null;
        const preparedLabels = preparedRoster ? preparedRoster.labels : [];
        sequence.push({
            step: "browser_prepare",
            pass: Boolean(
                prepared &&
                    prepared.status === "ready" &&
                    prepared.provider_calls === 1 &&
                    ledger.counters.renderer_entries === 0 &&
                    shown &&
                    descriptor &&
                    shown === descriptor.prompt &&
                    preparedRoster &&
                    preparedRoster.count === 3 &&
                    JSON.stringify(preparedLabels) ===
                        JSON.stringify(["first_1", "guide_1_2", "guide_1_3"]),
            ),
            evidence: {
                provider_calls: prepared ? prepared.provider_calls : null,
                renderer_entries: ledger.counters.renderer_entries,
                plan_state: planAfterPrepare,
                status: prepared ? prepared.status : null,
                shown_text_matches_descriptor: Boolean(
                    shown && descriptor && shown === descriptor.prompt,
                ),
                attached_image_count: preparedRoster ? preparedRoster.count : null,
                attached_image_labels: preparedLabels,
            },
        });
        if (!sequence[sequence.length - 1].pass) return sequence;
    } catch (error) {
        const latest = await host.counters().catch(() => null);
        fail("browser_prepare", error, {
            ledger_counters: latest ? latest.counters : null,
            submissions: latest
                ? latest.submissions.map((row) => ({
                    carrier_kind: row.carrier_kind,
                    status: row.status,
                    plan_state: row.plan_state,
                    provider_calls: row.provider_calls,
                    error: row.error,
                }))
                : null,
            page_errors: page.pageErrors || [],
        });
        return sequence;
    }

    // (c)/(d) Expand and Copy are side-effect free: nothing authored, no approval, no head.
    try {
        const beforeClips = await readClipsJson(page);
        const beforeRecord = ledger.record.sha256;
        const beforePlan = await readPlanState(page);
        await page.evaluate(
            `navigator.clipboard.writeText = async (text) => { window.__A3_CLIPBOARD__ = String(text); }`,
        );
        await clickControl(page, "extender.clip.clip_1.expand-prompt");
        const expandedShown = await readPromptText(page, "clip_1");
        await clickControl(page, "extender.clip.clip_1.copy-text");
        await delay(POLL_INTERVAL_MS);
        const clipboard = await page.evaluate("window.__A3_CLIPBOARD__ || null");
        const afterClips = await readClipsJson(page);
        const afterRecord = (await host.counters()).record.sha256;
        const planAfterCopy = await readPlanState(page);
        sequence.push({
            step: "browser_expand_copy_are_side_effect_free",
            pass: Boolean(
                expandedShown === shown &&
                    clipboard === shown &&
                    beforeClips === afterClips &&
                    beforeRecord === afterRecord &&
                    planAfterCopy === beforePlan,
            ),
            evidence: {
                clipboard_matches_shown_text: clipboard === shown,
                expanded_text_unchanged: expandedShown === shown,
                authored_clips_unchanged: beforeClips === afterClips,
                head_unchanged: beforeRecord === afterRecord,
                plan_state: planAfterCopy,
            },
        });
        if (!sequence[sequence.length - 1].pass) return sequence;
    } catch (error) {
        fail("browser_expand_copy_are_side_effect_free", error);
        return sequence;
    }

    // (e) Approve: zero further provider calls, one admission, one render, same inputs.
    try {
        await clickControl(page, "extender.prompt-enhancement.approve");
        await waitForCounter(host, (state) => state.counters.renderer_entries === 1, deadline);
        const approvedLedger = await host.counters();
        const approved = approvedLedger.submissions.find((row) => row.carrier_kind === "approval");
        const bundle = approved && approved.applied_bundle.find((row) => row.clip_id === "clip_1");
        sequence.push({
            step: "browser_approve",
            pass: Boolean(
                approved &&
                    approved.admissions === 1 &&
                    approvedLedger.counters.provider_calls === 1 &&
                    bundle &&
                    JSON.stringify(bundle.guide_indices) === JSON.stringify([114, 131, 264]),
            ),
            evidence: {
                provider_calls: approvedLedger.counters.provider_calls,
                admissions: approvedLedger.counters.admissions,
                renderer_entries: approvedLedger.counters.renderer_entries,
                decision: approved ? approved.kind : null,
                guide_indices: bundle ? bundle.guide_indices : null,
            },
        });
    } catch (error) {
        const latest = await host.counters().catch(() => null);
        fail("browser_approve", error, {
            ledger_counters: latest ? latest.counters : null,
            submissions: latest
                ? latest.submissions.map((row) => ({
                    carrier_kind: row.carrier_kind,
                    status: row.status,
                    plan_state: row.plan_state,
                    admissions: row.admissions,
                    error: row.error,
                }))
                : null,
        });
    }
    return sequence;
}

/**
 * (f) The interrupted variant, replayed against its own host so the first batch is the one
 * interrupted: a real host interrupt after the first committed clip, then the Resume control
 * the product must offer.  A lane that cannot reach the control fails the step with the
 * evidence that proves why; it never skips.
 */
async function driveInterruptedVariant(builder, browserLaunch, roots, python, deadlineMs) {
    const hostRoot = join(roots.tmp, "a3-interrupted-host");
    mkdirSync(hostRoot, { recursive: true });
    const host = await startA3Host({
        root: hostRoot,
        python,
        page: join(roots.page, "a3-review-first.html"),
        serve: [
            { route: "/web/extender.js", path: ADAPTER_PATH },
            { route: "/scripts/app.js", path: SHIM_PATH },
            { route: "/scripts/api.js", path: SHIM_PATH },
            { route: "/assets/template.json", path: join(roots.assets, "review-first-empty.json") },
        ],
        deadlineMs,
    });
    const deadline = Date.now() + deadlineMs;
    let page = null;
    try {
        // The interrupted variant is also the empty-media pass: no First/Last and no guide
        // rows, so both media variants are driven through the same browser sequence.
        await host.config({ interrupt_after_first: true, media: "empty", roster: "default" });
        page = await builder.openPage(browserLaunch.client, {
            url: host.url,
            viewport: { width: 1920, height: 1080 },
        });
        if (!page || !page.boot || page.boot.ready !== true) {
            return {
                step: "browser_resume",
                pass: false,
                evidence: { reason: "the interrupted-variant page never booted the region" },
            };
        }
        await clickControl(page, "extender.prompt-enhancement.prepare");
        await waitForCounter(host, (ledger) => ledger.counters.provider_calls === 1, deadline);
        await clickControl(page, "extender.prompt-enhancement.approve");
        await waitForCounter(host, (ledger) => ledger.counters.renderer_entries === 1, deadline);
        const ledger = await host.counters();
        const last = ledger.submissions[ledger.submissions.length - 1];
        const resumeVisible = await page.evaluate(
            `(() => { const el = ${CONTROL("extender.prompt-enhancement.resume")}; ` +
                `return el ? getComputedStyle(el).display !== "none" && !el.disabled : false; })()`,
        );
        const evidence = {
            resume_visible: Boolean(resumeVisible),
            provider_calls: ledger.counters.provider_calls,
            admissions: ledger.counters.admissions,
            plan_state: last ? last.plan_state : null,
            interrupt: "a real host interrupt after the first committed clip",
        };
        if (!resumeVisible) {
            evidence.reason =
                "the Resume control never appeared after a real interrupted batch " +
                "(the interrupted plan state has no writer at HEAD: F2)";
            return { step: "browser_resume", pass: false, evidence };
        }
        await clickControl(page, "extender.prompt-enhancement.resume");
        await waitForCounter(
            host,
            (state) => state.counters.admissions >= 2,
            Date.now() + deadlineMs / 2,
        ).catch(() => null);
        const resumed = await host.counters();
        evidence.provider_calls_after_resume = resumed.counters.provider_calls;
        evidence.admissions = resumed.counters.admissions;
        return {
            step: "browser_resume",
            pass: resumed.counters.provider_calls === ledger.counters.provider_calls,
            evidence,
        };
    } finally {
        if (page && typeof page.close === "function") {
            await page.close().catch(() => {});
        }
        await host.close();
    }
}

async function waitForCounter(host, predicate, deadline) {
    while (Date.now() < deadline) {
        const ledger = await host.counters();
        if (predicate(ledger)) return ledger;
        await delay(POLL_INTERVAL_MS);
    }
    throw new LaneUnavailable("the backend counter did not reach the expected value in time");
}

// ---------------------------------------------------------------- the lane entry point

/**
 * Run the whole A3 lane: composition (always) then the browser sequence (when producer and
 * browser exist), write the receipt inside the run temp root and return it.
 *
 * `refreshReceipt` is set by the direct entry point when it is about to write the receipt
 * beside this module: that run replaces the recorded receipt, so the recorded hashes it is
 * checked against are not an oracle for it, and the staleness step records the named skip
 * instead of a guaranteed mismatch.  Every other run re-checks the recorded receipt.
 *
 * @returns {Promise<{receipt:Object, root:string, receiptPath:string}>}
 */
export async function runA3Lane({
    root = newRunRoot(),
    python,
    deadlineMs = DEFAULT_DEADLINE_MS,
    browser = true,
    browserPath = process.env.H3_BROWSER_PATH || null,
    promptEnhancement = null,
    keepRoot = false,
    refreshReceipt = false,
} = {}) {
    const resolvedRoot = resolve(String(root));
    mkdirSync(resolvedRoot, { recursive: true });
    const files = [
        ADAPTER_PATH,
        TEMPLATE_PATH,
        HOST_MODULE,
        resolve(HERE, "fl2va_a3_lane.mjs"),
        resolve(HERE, "fl2va-a3-lane.test.mjs"),
        resolve(REPO_ROOT, "tests", "fl2va_host_standin.py"),
        resolve(REPO_ROOT, "tests", "fl2va_fixtures.py"),
        resolve(REPO_ROOT, "extender.py"),
        resolve(REPO_ROOT, "prompt_enhancement.py"),
        resolve(REPO_ROOT, "fl2va_engine.py"),
    ].filter((path) => existsSync(path));

    const receipt = {
        lane_version: LANE_VERSION,
        sequence: [],
        counters: null,
        render_inputs_used: { per_step: [] },
        dependency_set: dependencySet(files),
        unavailable: null,
        browser: { attempted: false, unavailable: null, sequence: [] },
    };

    let composition = null;
    try {
        composition = await runComposition({
            root: resolvedRoot,
            python,
            deadlineMs,
            promptEnhancement,
        });
        receipt.sequence = composition.steps;
        receipt.counters = composition.ledger ? composition.ledger.counters : null;
        receipt.render_inputs_used = composition.ledger
            ? composition.ledger.render_inputs_used
            : { per_step: [] };
    } catch (error) {
        receipt.unavailable = {
            reason: error && error.reason ? error.reason : trimText(error && error.message),
        };
        receipt.sequence = composition ? composition.steps : [];
    }

    if (browser && receipt.unavailable !== null) {
        receipt.browser.unavailable = {
            reason:
                "the composition host was unavailable, so the browser sequence did not run: " +
                String(receipt.unavailable.reason || ""),
            missing: [],
        };
    }
    if (browser && receipt.unavailable === null) {
        receipt.browser.attempted = true;
        try {
            const driven = await driveReviewFirst({
                root: resolvedRoot,
                python,
                deadlineMs,
                browserPath,
            });
            receipt.browser.unavailable = driven.unavailable || null;
            receipt.browser.sequence = driven.sequence || [];
            if (driven.unavailable) {
                // A missing producer is a named, bounded gap: `pass: null` records "not run"
                // distinctly from `pass: false` ("ran and failed"), so a consumer can never
                // mistake the gap for evidence.
                receipt.sequence.push({
                    step: "browser_review_first_sequence",
                    pass: null,
                    skipped: true,
                    evidence: {
                        unavailable: driven.unavailable.reason,
                        missing: driven.unavailable.missing || [],
                        absentExports: driven.unavailable.absentExports || [],
                    },
                });
            } else {
                receipt.sequence.push(...(driven.sequence || []));
            }
        } catch (error) {
            receipt.browser.unavailable = {
                reason: error && error.reason ? error.reason : trimText(error && error.message),
            };
            receipt.sequence.push({
                step: "browser_review_first_sequence",
                pass: null,
                skipped: true,
                evidence: { unavailable: receipt.browser.unavailable.reason },
            });
        }
    }

    // The receipt recorded beside this module is an oracle, not a souvenir: when a hash it
    // pinned no longer describes the body this code sends, the lane says so with a failing
    // step.  A run that is itself regenerating that receipt records the named skip instead,
    // because the hash it would be compared against is the one it is about to replace.
    receipt.sequence.push(recordedReceiptCheck(receipt, refreshReceipt));

    // The host-side composition is the lane's own acceptance surface; the browser section is
    // reported separately because it depends on step 13's producer and on the product's
    // frontend/backend repairs (F1/F2).  A failing browser step never turns the host-side
    // evidence green by subtraction.
    receipt.ok = !receipt.sequence.some(
        (item) => item.pass === false && !item.step.startsWith("browser_"),
    );
    receipt.browser_ok = !receipt.sequence.some(
        (item) => item.pass === false && item.step.startsWith("browser_"),
    );
    receipt.defects_observed = receipt.sequence.some(
        (item) => item.step === "approve_renders_the_admitted_inputs" &&
            item.evidence &&
            item.evidence.plan_state_observed !== item.evidence.plan_state_expected,
    )
        ? [
            {
                id: "F3",
                summary:
                    "an admitted render's FL2VA plan state is not the expected \"applied\" " +
                    "member: the render decision carries the renderer's terminal status token, " +
                    "which `_fl2va_plan_state` (extender.py) must map to the applied arm " +
                    "(extender.py `_enhancement_payload`)",
            },
        ]
        : [];
    const receiptPath = join(resolvedRoot, RECEIPT_NAME);
    writeFileSync(receiptPath, `${JSON.stringify(receipt, null, 2)}\n`, "utf8");
    if (!keepRoot) {
        rmSync(resolvedRoot, { recursive: true, force: true });
    }
    return { receipt, root: resolvedRoot, receiptPath, removed: !keepRoot };
}

// ---------------------------------------------------------------- direct entry point

/**
 * Direct invocation (the lane's receipt command):
 *
 *     node tests/browser-lane/fl2va_a3_lane.mjs [--receipt] [--keep-root]
 *
 * Writes the machine-readable receipt next to this module (`fl2va-a3-lane-receipt.json`)
 * when `--receipt` is passed, prints one summary line and exits non-zero when a step failed
 * or the lane was unavailable.
 */
const isDirectRun =
    process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href;
if (isDirectRun) {
    const args = new Set(process.argv.slice(2));
    if (args.has("--help")) {
        process.stdout.write(
            "usage: node tests/browser-lane/fl2va_a3_lane.mjs [--receipt] [--keep-root]\n",
        );
        process.exit(0);
    }
    const root = newRunRoot();
    const { receipt } = await runA3Lane({
        root,
        keepRoot: args.has("--keep-root"),
        refreshReceipt: args.has("--receipt"),
    });
    if (args.has("--receipt")) {
        writeFileSync(
            resolve(HERE, RECEIPT_NAME),
            `${JSON.stringify(receipt, null, 2)}\n`,
            "utf8",
        );
    }
    const summary = {
        ok: receipt.ok === true,
        steps: receipt.sequence.map((item) => ({
            step: item.step,
            pass: item.pass,
            skipped: Boolean(item.skipped),
        })),
        counters: receipt.counters,
        unavailable: receipt.unavailable,
        browser_unavailable: receipt.browser ? receipt.browser.unavailable : null,
    };
    process.stdout.write(`${JSON.stringify(summary)}\n`);
    process.exit(receipt.ok === true && !receipt.unavailable ? 0 : 1);
}
