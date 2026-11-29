// A6 — the isolated headless-browser lane.
//
// One browser, one in-process stand-in host, one generated page. The page imports the
// REAL `web/extender.js` (served from this worktree, unmodified) under a test-only host
// shim, so the controls the lane measures are the product's own DOM, not a mock page.
//
// Confinement: the browser profile, the Windows user directories, the cache and the temp
// tree all live under one run temp root that the caller owns; every spawned child is
// started and terminated here; the browser navigates only to `http://127.0.0.1:<ephemeral>`.
//
// Fail-closed: when no usable browser (or no stand-in host) can be started, the result
// carries a named `unavailable.reason` and every check is reported `not-run`. There is no
// code path in this module that turns an unavailable lane into a pass.
//
// No npm package and no Python package is imported: the CDP driver is Node's built-in
// global `WebSocket` (Node >= 24) and the stand-in host is `node:http`.

import { spawn, spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
    existsSync,
    mkdirSync,
    mkdtempSync,
    readFileSync,
    rmSync,
    statSync,
    writeFileSync,
} from "node:fs";
import { createServer } from "node:http";
import http from "node:http";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const REPO_ROOT = path.resolve(HERE, "..", "..");

export const LANE_VERSION = 1;

// The two viewports A6 names.
export const LANE_VIEWPORTS = [
    { name: "wide", width: 1920, height: 1080 },
    { name: "narrow", width: 1120, height: 900 },
];

// Step 14's shipped FL2VA example graphs are the lane's authored inputs. The geometry
// pass additionally derives a variant of the Review-first graph inside the run temp root:
// the shipped pair deliberately ships an EMPTY guide container and no media, so the
// per-guide and First/Last remove controls only exist on the derived variant.
export const SHIPPED_TEMPLATES = {
    review_first: "Workflow/H3 FL2VA PE test 1 - review first.json",
    automatic: "Workflow/H3 FL2VA PE test 2 - automatic.json",
};

export const TARGET_NODE_CLASS = "MiniMaxH3Extender";

// The two module URLs the product's own `import` statements resolve to; a stand-in host
// serves the shim file at both so the page and the product share one host singleton.
export const SHIM_MODULE_ROUTES = ["/scripts/app.js", "/scripts/api.js"];

const PRODUCT_MODULE = "web/extender.js";
const HOST_SHIM = "tests/browser-lane/fl2va_host_shim.mjs";

// A 1x1 transparent PNG: the stand-in host serves synthetic bytes for every media
// thumbnail the region mounts. No user media is read and no file leaves the temp root.
const LANE_PNG = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
    "base64",
);

const NAV_SELECTOR = "[data-ai-nav]";

// ------------------------------------------------------------------ small helpers

function sha256File(file) {
    return createHash("sha256").update(readFileSync(file)).digest("hex");
}

function relToRepo(abs) {
    const rel = path.relative(REPO_ROOT, abs);
    return rel.startsWith("..") ? abs : rel.split(path.sep).join("/");
}

function ensureDir(dir) {
    mkdirSync(dir, { recursive: true });
    return dir;
}

function removeTree(target) {
    try {
        rmSync(target, { recursive: true, force: true, maxRetries: 4, retryDelay: 50 });
    } catch (_) {
        // A locked browser profile is reported by the caller through `cleaned`.
    }
    return !existsSync(target);
}

function isAlive(pid) {
    if (!pid) return false;
    try {
        process.kill(pid, 0);
        return true;
    } catch (_) {
        return false;
    }
}

function killTree(pid) {
    if (!pid) return;
    if (process.platform === "win32") {
        spawnSync("taskkill", ["/PID", String(pid), "/T", "/F"], { stdio: "ignore" });
    }
    try {
        process.kill(pid, "SIGKILL");
    } catch (_) {
        // already gone
    }
}

function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitFor(predicate, { timeout = 20000, interval = 50, label = "condition" } = {}) {
    const deadline = Date.now() + timeout;
    let lastError = null;
    for (;;) {
        try {
            const value = await predicate();
            if (value) return value;
            lastError = null;
        } catch (error) {
            lastError = error;
        }
        if (Date.now() > deadline) {
            const detail = lastError ? `: ${lastError.message}` : "";
            throw new Error(`timed out after ${timeout}ms waiting for ${label}${detail}`);
        }
        await sleep(interval);
    }
}

// --------------------------------------------------------- browser discovery

// The standard Windows Chrome/Edge install locations, in the order A6 names them.
export function standardBrowserCandidates() {
    const programFiles = process.env.ProgramFiles || "C:\\Program Files";
    const programFilesX86 = process.env["ProgramFiles(x86)"] || "C:\\Program Files (x86)";
    const localAppData = process.env.LOCALAPPDATA || path.join(os.homedir(), "AppData", "Local");
    return [
        path.join(programFiles, "Google", "Chrome", "Application", "chrome.exe"),
        path.join(programFilesX86, "Google", "Chrome", "Application", "chrome.exe"),
        path.join(localAppData, "Google", "Chrome", "Application", "chrome.exe"),
        path.join(programFiles, "Microsoft", "Edge", "Application", "msedge.exe"),
        path.join(programFilesX86, "Microsoft", "Edge", "Application", "msedge.exe"),
        path.join(localAppData, "Microsoft", "Edge", "Application", "msedge.exe"),
    ];
}

// Locates a local Chromium-family browser. A driver is never downloaded. An explicit
// `H3_BROWSER_PATH` is authoritative: a missing file there is a named unavailability, not
// a silent fallback to another browser (so the fail-closed path stays observable).
export function discoverBrowser({ env = process.env, candidates = standardBrowserCandidates() } = {}) {
    const explicit = String(env.H3_BROWSER_PATH || "").trim();
    if (explicit) {
        if (existsSync(explicit)) {
            return { path: explicit, source: "H3_BROWSER_PATH", checked: [explicit] };
        }
        return {
            path: null,
            source: "H3_BROWSER_PATH",
            reason: "browser-not-found",
            detail: `H3_BROWSER_PATH points at a missing file: ${explicit}`,
            checked: [explicit],
        };
    }
    for (const candidate of candidates) {
        if (existsSync(candidate)) {
            return { path: candidate, source: "standard-install", checked: candidates };
        }
    }
    return {
        path: null,
        source: "standard-install",
        reason: "browser-not-found",
        detail: "no Chrome or Edge installation was found in the standard locations",
        checked: candidates,
    };
}

// --------------------------------------------------------------- temp roots

// The run temp-root layout, exported so step 16's A3 lane reuses it instead of inventing a
// second confinement scheme: one root owning the browser profile, the user directory, the
// cache, the temp tree, the generated pages and the receipt.
export function createLaneRoots(root) {
    return makeRoots(ensureDir(root));
}

function makeRoots(root) {
    const dirs = {
        root,
        profile: path.join(root, "profile"),
        user: path.join(root, "user"),
        cache: path.join(root, "cache"),
        tmp: path.join(root, "tmp"),
        page: path.join(root, "page"),
        assets: path.join(root, "assets"),
        receipt: path.join(root, "receipt"),
    };
    for (const dir of Object.values(dirs)) ensureDir(dir);
    return dirs;
}

function underRoot(root, candidate) {
    const resolvedRoot = path.resolve(root);
    const resolved = path.resolve(candidate);
    const rel = path.relative(resolvedRoot, resolved);
    return rel === "" || (!rel.startsWith("..") && !path.isAbsolute(rel));
}

// ------------------------------------------------------- the derived variant

function widgetInputsOf(spec) {
    return (spec.inputs || []).filter((input) => input && input.widget && input.widget.name);
}

function templateWidgetValues(spec) {
    const names = widgetInputsOf(spec).map((input) => input.widget.name);
    const values = Array.isArray(spec.widgets_values) ? spec.widgets_values : [];
    // The shipped FL2VA graphs carry one trailing value for the DOM widget the frontend
    // appends; the declared widgets own the first `names.length` positions.
    if (values.length < names.length) {
        throw new Error(
            `template widget/value mismatch: ${values.length} values for ${names.length} declared widgets`,
        );
    }
    return { names, values: values.slice(0, names.length) };
}

function findTemplateNode(template, className) {
    const node = (template.nodes || []).find((entry) => entry && entry.type === className);
    if (!node) throw new Error(`template carries no ${className} node`);
    return node;
}

function clipStateIndex(spec) {
    const names = widgetInputsOf(spec).map((input) => input.widget.name);
    const index = names.indexOf("clips_json");
    if (index < 0) throw new Error("template declares no clips_json widget");
    return index;
}

// The derived variant keeps the shipped graph byte-for-byte except for `clips_json`: two
// loaded First/Last keyframes and two timed guide rows per clip, all with synthetic
// 64-hex identities and no prompt text. It exists so the per-guide and remove controls
// (absent on the intentionally blank shipped graphs) are real product controls here.
function deriveVariant(template, { clipIds, guideDefs }) {
    const spec = findTemplateNode(template, TARGET_NODE_CLASS);
    const { names, values } = templateWidgetValues(spec);
    const clipsIndex = clipStateIndex(spec);
    const clipsState = JSON.parse(values[clipsIndex]);
    const hex = (seed) => createHash("sha256").update(`h3-lane|${seed}`).digest("hex");

    clipsState.clips = clipsState.clips.map((clip, clipIndex) => {
        const clipId = clipIds[clipIndex] || clip.id;
        const first = hex(`first|${clipId}`);
        const last = hex(`last|${clipId}`);
        return {
            ...clip,
            id: clipId,
            prompt: "",
            first_frame: {
                id: first,
                source_id: first,
                original_name: `lane-first-${clipIndex + 1}.png`,
                width: 1,
                height: 1,
                size_bytes: LANE_PNG.length,
            },
            last_frame: {
                id: last,
                source_id: last,
                original_name: `lane-last-${clipIndex + 1}.png`,
                width: 1,
                height: 1,
                size_bytes: LANE_PNG.length,
            },
            guide_schema: 2,
            guides: guideDefs.map((guide) => ({
                guide_id: hex(`guide|${guide.key}|${clipId}`),
                frame: {
                    id: hex(`guide-frame|${guide.key}|${clipId}`),
                    source_id: hex(`guide-frame|${guide.key}|${clipId}`),
                    original_name: `lane-guide-${guide.key}.png`,
                    width: 1,
                    height: 1,
                    size_bytes: LANE_PNG.length,
                },
                frame_idx: guide.frameIdx,
                timing_mode: guide.timingMode,
            })),
            first_source: "manual",
        };
    });
    // The mode_clips mirror keeps the same authored rows for both modes, exactly like the
    // shipped graphs; only the FL2VA row carries the guides.
    if (clipsState.mode_clips && Array.isArray(clipsState.mode_clips.fl2va)) {
        clipsState.mode_clips.fl2va = clipsState.clips.map((clip) => ({ ...clip }));
    }
    const derived = JSON.parse(JSON.stringify(template));
    const derivedSpec = findTemplateNode(derived, TARGET_NODE_CLASS);
    derivedSpec.widgets_values[clipsIndex] = JSON.stringify(clipsState);
    return {
        template: derived,
        clipIds: clipsState.clips.map((clip) => clip.id),
        // Each clip carries its own stable guide identities; the controls are per clip.
        guidesByClip: Object.fromEntries(
            clipsState.clips.map((clip) => [clip.id, clip.guides.map((guide) => guide.guide_id)]),
        ),
        widgetNames: names,
    };
}

// ------------------------------------------------------------ stand-in host

export function standInDocument({ templateUrl }) {
    return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>H3 FL2VA isolated browser lane</title>
<style>
  html, body { margin: 0; padding: 0; background: #1e1e1e; color: #dcdcdc;
               font: 11px/1.4 system-ui, sans-serif; }
  #lane-shell { position: static; width: 100%; box-sizing: border-box; padding: 8px; }
  #lane-widgets { position: static; width: 100%; }
</style>
</head>
<body>
<div id="lane-shell"><div id="lane-widgets"></div></div>
<script>
  window.__h3LaneErrors = [];
  addEventListener("error", (event) => window.__h3LaneErrors.push(String(event.message || event)));
  addEventListener("unhandledrejection", (event) => window.__h3LaneErrors.push(
    "unhandledrejection: " + String((event.reason && event.reason.message) || event.reason)));
</script>
<script type="module">
  import { bootLane } from "/scripts/app.js";
  import "/web/extender.js";
  try {
    window.__h3Lane = await bootLane({
      templateUrl: ${JSON.stringify(templateUrl)},
      mountId: "lane-widgets",
      nodeClass: ${JSON.stringify(TARGET_NODE_CLASS)},
    });
  } catch (error) {
    window.__h3Lane = { ready: false, error: String((error && error.stack) || error) };
  }
</script>
</body>
</html>
`;
}

// The stand-in host: one in-process server bound to 127.0.0.1 on an ephemeral port. It
// serves the real product module, the host shim, the generated page, the authored
// templates and synthetic media bytes. Nothing outside the run temp root is writable and
// no request leaves the loopback interface.
function startStandIn({ roots, documents, templates }) {
    const productPath = path.join(REPO_ROOT, PRODUCT_MODULE);
    const shimPath = path.join(REPO_ROOT, HOST_SHIM);
    const routes = new Map();
    routes.set(`/${PRODUCT_MODULE}`, { file: productPath, type: "text/javascript; charset=utf-8" });
    const shimType = "text/javascript; charset=utf-8";
    routes.set("/scripts/app.js", { file: shimPath, type: shimType });
    routes.set("/scripts/api.js", { file: shimPath, type: shimType });
    for (const [name, file] of Object.entries(templates)) {
        routes.set(`/assets/${name}.json`, { file, type: "application/json; charset=utf-8" });
    }
    for (const [name, html] of Object.entries(documents)) {
        const file = path.join(roots.page, `${name}.html`);
        writeFileSync(file, html, "utf8");
        routes.set(`/page/${name}.html`, { file, type: "text/html; charset=utf-8" });
    }

    const server = createServer((request, response) => {
        const url = new URL(request.url || "/", "http://127.0.0.1");
        const route = routes.get(url.pathname);
        if (route) {
            try {
                const body = readFileSync(route.file);
                response.writeHead(200, {
                    "content-type": route.type,
                    "cache-control": "no-store",
                });
                response.end(body);
            } catch (error) {
                response.writeHead(500, { "content-type": "text/plain" });
                response.end(`stand-in read failure: ${error.message}`);
            }
            return;
        }
        if (url.pathname === "/h3_extender/ref/image"
            || url.pathname.startsWith("/h3_extender/local_media/")) {
            response.writeHead(200, { "content-type": "image/png", "cache-control": "no-store" });
            response.end(LANE_PNG);
            return;
        }
        if (url.pathname === "/h3_extender/loras") {
            const body = JSON.stringify({ ok: true, loras: [] });
            response.writeHead(200, { "content-type": "application/json" });
            response.end(body);
            return;
        }
        if (url.pathname === "/h3_extender/enhancement/state") {
            // The arrival channel's own route, answered with the backend's shape: a GET is the
            // head readback (an owner with no stored record reads back unbound at revision 0,
            // creating nothing) and a POST is one working-state declaration, which the backend
            // acknowledges by advancing the revision to the declared fingerprint.
            if (request.method === "POST") {
                const chunks = [];
                request.on("data", (chunk) => chunks.push(chunk));
                request.on("end", () => {
                    let declared = {};
                    try {
                        declared = JSON.parse(Buffer.concat(chunks).toString("utf8"));
                    } catch (_) {
                        declared = {};
                    }
                    const revision = Number.isInteger(declared.revision)
                        ? declared.revision + 1
                        : 1;
                    response.writeHead(200, { "content-type": "application/json" });
                    response.end(JSON.stringify({
                        ok: true,
                        bound: true,
                        changed: true,
                        revision,
                        fingerprint: String(declared.fingerprint || ""),
                        approval_generation: 3,
                        approval_token: "lane-approval-token",
                        project_token: String(declared.project_token || ""),
                        snapshot_id: null,
                        plan_state: "stale",
                    }));
                });
                return;
            }
            response.writeHead(200, { "content-type": "application/json" });
            response.end(JSON.stringify({ ok: true, bound: false, revision: 0 }));
            return;
        }
        if (url.pathname.startsWith("/h3_extender/")) {
            // Every other product route is a no-op stand-in: the lane measures the region's
            // controls and geometry, not the backend's answers (step 16 owns composition).
            response.writeHead(200, { "content-type": "application/json" });
            response.end(JSON.stringify({ ok: true, found: false }));
            return;
        }
        response.writeHead(404, { "content-type": "text/plain" });
        response.end("not found");
    });

    return new Promise((resolve, reject) => {
        server.on("error", reject);
        server.listen(0, "127.0.0.1", () => {
            const address = server.address();
            resolve({
                port: address.port,
                origin: `http://127.0.0.1:${address.port}`,
                close: () => new Promise((done) => server.close(() => done())),
            });
        });
    });
}

// ------------------------------------------------------------- CDP driver

class CdpClient {
    constructor(socket) {
        this.socket = socket;
        this.nextId = 1;
        this.pending = new Map();
        this.listeners = new Set();
        this.closed = false;
        socket.addEventListener("message", (event) => this.#onMessage(event.data));
        socket.addEventListener("close", () => {
            this.closed = true;
            for (const [, entry] of this.pending) entry.reject(new Error("CDP socket closed"));
            this.pending.clear();
        });
    }

    static connect(url, timeout = 20000) {
        return new Promise((resolve, reject) => {
            const socket = new WebSocket(url);
            const timer = setTimeout(() => reject(new Error(`timed out connecting to ${url}`)), timeout);
            socket.addEventListener("open", () => {
                clearTimeout(timer);
                resolve(new CdpClient(socket));
            });
            socket.addEventListener("error", (event) => {
                clearTimeout(timer);
                reject(new Error(`CDP socket error: ${event?.message || "unknown"}`));
            });
        });
    }

    #onMessage(raw) {
        let message;
        try {
            message = JSON.parse(typeof raw === "string" ? raw : String(raw));
        } catch (_) {
            return;
        }
        if (message.id !== undefined) {
            const entry = this.pending.get(message.id);
            if (!entry) return;
            this.pending.delete(message.id);
            if (message.error) entry.reject(new Error(`${entry.method}: ${message.error.message}`));
            else entry.resolve(message.result);
            return;
        }
        for (const listener of this.listeners) {
            try {
                listener(message);
            } catch (_) {
                // a listener must never break the driver
            }
        }
    }

    send(method, params = {}, sessionId = undefined) {
        if (this.closed) return Promise.reject(new Error(`CDP closed before ${method}`));
        const id = this.nextId++;
        const payload = { id, method, params };
        if (sessionId) payload.sessionId = sessionId;
        return new Promise((resolve, reject) => {
            this.pending.set(id, { resolve, reject, method });
            this.socket.send(JSON.stringify(payload));
        });
    }

    onMessage(listener) {
        this.listeners.add(listener);
        return () => this.listeners.delete(listener);
    }

    waitForEvent(method, { sessionId = undefined, timeout = 20000 } = {}) {
        return new Promise((resolve, reject) => {
            const timer = setTimeout(() => {
                off();
                reject(new Error(`timed out after ${timeout}ms waiting for ${method}`));
            }, timeout);
            const off = this.onMessage((message) => {
                if (message.method !== method) return;
                if (sessionId && message.sessionId !== sessionId) return;
                clearTimeout(timer);
                off();
                resolve(message.params);
            });
        });
    }

    close() {
        try {
            this.socket.close();
        } catch (_) {
            // already closed
        }
    }
}

// The browser child's environment is explicit — nothing is inherited implicitly — but
// `USERPROFILE`/`APPDATA`/`LOCALAPPDATA` are carried over from the OS:
// Chrome 158 refuses `--remote-debugging-port` with "DevTools remote debugging requires a
// non-default data directory" whenever those are redirected, even with an explicit
// `--user-data-dir`. The browser's *writable* surface is still confined: the profile, the
// disk cache, the crash dumps and the temp tree are all explicit paths under the run temp
// root, which the lane verifies by requiring Chrome's own `DevToolsActivePort` file to
// appear inside the profile directory under the root.
const INHERITED_PROFILE_VARS = ["USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH"];

function isolatedChildEnv(roots) {
    const systemRoot = process.env.SystemRoot || "C:\\Windows";
    const env = {
        SystemRoot: systemRoot,
        windir: systemRoot,
        PATH: path.join(systemRoot, "system32"),
        TEMP: roots.tmp,
        TMP: roots.tmp,
        HOME: roots.user,
        XDG_CACHE_HOME: roots.cache,
        XDG_CONFIG_HOME: path.join(roots.user, ".config"),
        XDG_DATA_HOME: path.join(roots.user, ".local", "share"),
        // Explicitly assigned so the child never inherits an unlisted variable.
        H3_LANE_CHILD: "1",
    };
    for (const name of INHERITED_PROFILE_VARS) {
        if (process.env[name]) env[name] = process.env[name];
    }
    return env;
}

// Chrome 158 does not leave `DevToolsActivePort` behind for a fixed port, so the profile's
// own files are the proof that the explicit `--user-data-dir` took effect: the browser
// writes `Local State` and its `Default` profile inside whatever directory it was given.
function profileWasUsed(profileDir) {
    return existsSync(path.join(profileDir, "Local State"))
        && existsSync(path.join(profileDir, "Default"));
}

function freePort() {    return new Promise((resolve, reject) => {
        const server = net.createServer();
        server.on("error", reject);
        server.listen(0, "127.0.0.1", () => {
            const { port } = server.address();
            server.close(() => resolve(port));
        });
    });
}

function fetchDevToolsEndpoint(port, timeout = 1500) {
    return new Promise((resolve, reject) => {
        const request = http.get({ host: "127.0.0.1", port, path: "/json/version", timeout }, (response) => {
            let body = "";
            response.setEncoding("utf8");
            response.on("data", (chunk) => { body += chunk; });
            response.on("end", () => {
                try {
                    const parsed = JSON.parse(body);
                    if (!parsed.webSocketDebuggerUrl) throw new Error("no webSocketDebuggerUrl");
                    resolve(parsed);
                } catch (error) {
                    reject(error);
                }
            });
        });
        request.on("error", reject);
        request.on("timeout", () => {
            request.destroy(new Error("DevTools endpoint request timed out"));
        });
    });
}

const CREDENTIAL_KEY = /(?:api[_-]?key|token|secret|password|credential|passwd)/i;

function credentialKeysIn(env) {
    return Object.keys(env).filter((key) => CREDENTIAL_KEY.test(key));
}

// The browser launcher is exported for step 16's A3 lane, which passes the result of
// `discoverBrowser()` (an object) or a plain path, and its own `roots` shape
// ({root, profile, cache, temp}). Both are accepted here so neither lane grows a second
// driver. Returns {child, client, version, env, port, exited, stderr}.
export async function launchBrowser({ browserPath, roots }) {
    const executable = typeof browserPath === "string" ? browserPath : browserPath?.path;
    if (!executable) {
        throw new Error(
            `browser-not-found: ${(browserPath && browserPath.detail) || "no browser executable was given"}`,
        );
    }
    const laneRoots = {
        root: roots.root,
        profile: ensureDir(roots.profile),
        cache: ensureDir(roots.cache),
        // The A6 lane names it `tmp`; the A3 lane names it `temp`.
        tmp: ensureDir(roots.tmp || roots.temp || path.join(roots.root, "tmp")),
        user: ensureDir(roots.user || path.join(roots.root, "user")),
    };
    roots = laneRoots;
    const env = isolatedChildEnv(roots);
    let lastDetail = "";
    for (let attempt = 1; attempt <= 2; attempt += 1) {
        const port = await freePort();
        const stderr = [];
        const args = [
            "--headless=new",
            `--remote-debugging-port=${port}`,
            "--user-data-dir=" + roots.profile,
            "--disk-cache-dir=" + path.join(roots.cache, "disk"),
            "--crash-dumps-dir=" + path.join(roots.cache, "crash"),
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            "--disable-sync",
            "--disable-gpu",
            "--disable-breakpad",
            "--disable-crash-reporter",
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-domain-reliability",
            "--disable-client-side-phishing-detection",
            "--disable-default-apps",
            "--disable-features=Translate,MediaRouter,OptimizationHints",
            "--metrics-recording-only",
            "--no-pings",
            "--no-service-autorun",
            "--password-store=basic",
            "--use-mock-keychain",
            "--no-proxy-server",
            "--proxy-server=direct://",
            "--proxy-bypass-list=*",
            "about:blank",
        ];
        const child = spawn(executable, args, {
            env,
            stdio: ["ignore", "pipe", "pipe"],
            windowsHide: true,
        });
        child.stderr.setEncoding("utf8");
        child.stdout.setEncoding("utf8");
        child.stderr.on("data", (chunk) => stderr.push(String(chunk)));
        child.stdout.on("data", (chunk) => stderr.push(String(chunk)));
        const exited = new Promise((resolve) => child.once("exit", (code) => resolve(code)));
        let info = null;
        try {
            info = await waitFor(() => fetchDevToolsEndpoint(port).catch(() => null), {
                timeout: 30000,
                label: "the browser's DevTools endpoint",
            });
        } catch (error) {
            lastDetail = `${error.message}; child stderr: ${stderr.join("").trim().slice(0, 600)}`;
            killTree(child.pid);
            await Promise.race([exited, sleep(3000)]);
            continue;
        }
        // Chrome must have taken the profile directory we named; the profile files it
        // writes there prove the flag took effect instead of the default profile.
        if (!profileWasUsed(roots.profile)) {
            lastDetail = `the browser did not write its profile into ${roots.profile}`;
            killTree(child.pid);
            await Promise.race([exited, sleep(3000)]);
            continue;
        }
        const client = await CdpClient.connect(info.webSocketDebuggerUrl);
        const version = await client.send("Browser.getVersion").catch(() => null);
        return { child, client, version, env, port, exited, stderr: () => stderr.join("") };
    }
    throw new Error(`the browser never exposed a usable DevTools endpoint: ${lastDetail}`);
}

// ------------------------------------------------------------ page driving

export function evaluate(client, sessionId, expression) {
    return client
        .send(
            "Runtime.evaluate",
            { expression, returnByValue: true, awaitPromise: true, userGesture: false },
            sessionId,
        )
        .then((result) => {
            if (result.exceptionDetails) {
                const detail = result.exceptionDetails.exception?.description
                    || result.exceptionDetails.text
                    || "evaluation failed";
                throw new Error(`page evaluation failed: ${detail}`);
            }
            return result.result ? result.result.value : undefined;
        });
}

export async function openPage(client, { url, viewport, logger }) {
    const { targetId } = await client.send("Target.createTarget", { url: "about:blank" });
    const { sessionId } = await client.send("Target.attachToTarget", { targetId, flatten: true });
    const pageConsole = [];
    const requests = [];
    // The same traffic as `requests`, with the method and (for a POST) the serialized body:
    // the arrival channel's readback is a GET and its declaration is a POST on one route, so
    // the two are told apart by what the browser actually sent.
    const requestLog = [];
    const errors = [];
    client.onMessage((message) => {
        if (message.sessionId !== sessionId) return;
        if (message.method === "Runtime.consoleAPICalled") {
            const text = (message.params.args || [])
                .map((arg) => (arg.value !== undefined ? String(arg.value) : arg.description || ""))
                .join(" ");
            pageConsole.push(`${message.params.type}: ${text}`);
            if (logger) logger(`[page] ${text}`);
        } else if (message.method === "Runtime.exceptionThrown") {
            const description = message.params.exceptionDetails?.exception?.description
                || message.params.exceptionDetails?.text
                || "exception";
            errors.push(String(description));
            if (logger) logger(`[page error] ${description}`);
        } else if (message.method === "Network.requestWillBeSent") {
            const sent = message.params.request || {};
            requests.push(sent.url || "");
            requestLog.push({
                url: String(sent.url || ""),
                method: String(sent.method || "GET").toUpperCase(),
                postData: typeof sent.postData === "string" ? sent.postData : null,
            });
        }
    });
    await client.send("Page.enable", {}, sessionId);
    await client.send("Runtime.enable", {}, sessionId);
    // Every request the page makes is recorded, so "loopback only" is measured, not assumed.
    await client.send("Network.enable", {}, sessionId).catch(() => {});
    await client.send(
        "Emulation.setDeviceMetricsOverride",
        { width: viewport.width, height: viewport.height, deviceScaleFactor: 1, mobile: false },
        sessionId,
    );
    const loaded = client.waitForEvent("Page.loadEventFired", { sessionId, timeout: 30000 });
    await client.send("Page.navigate", { url }, sessionId);
    await loaded.catch(() => {});
    const lane = await waitFor(
        async () => {
            const state = await evaluate(
                client,
                sessionId,
                "window.__h3Lane ? ({ ready: !!window.__h3Lane.ready, error: window.__h3Lane.error || null }) : null",
            );
            if (!state) return null;
            return state;
        },
        { timeout: 30000, label: "the stand-in page to boot the region" },
    );
    const pageErrors = await evaluate(client, sessionId, "window.__h3LaneErrors || []");
    return {
        targetId,
        sessionId,
        evaluate: (expression) => evaluate(client, sessionId, expression),
        pageConsole,
        pageErrors: [...errors, ...(pageErrors || [])],
        requests,
        requestLog,
        boot: lane,
        async close() {
            await client.send("Target.closeTarget", { targetId }).catch(() => {});
        },
    };
}

// The lane's hit test: one evaluation that scrolls the control into view, reads its
// geometry, and asks the browser which element a pointer at the control's visual centre
// would actually reach.
const HIT_TEST_EXPRESSION = (navId) => `(() => {
  const id = ${JSON.stringify(navId)};
  const el = document.querySelector('[data-ai-nav="' + CSS.escape(id) + '"]');
  if (!el) return { control: id, found: false, reachable: false, reason: "control-not-in-dom" };
  const style = getComputedStyle(el);
  const hidden = style.display === "none" || style.visibility === "hidden"
    || Number(style.opacity || "1") === 0;
  if (!hidden) el.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
  const rect = el.getBoundingClientRect();
  const cx = rect.left + rect.width / 2;
  const cy = rect.top + rect.height / 2;
  const inViewport = rect.width > 0 && rect.height > 0
    && cx >= 0 && cy >= 0 && cx <= window.innerWidth && cy <= window.innerHeight;
  const hit = inViewport ? document.elementFromPoint(cx, cy) : null;
  const hitNav = hit && hit.closest ? (hit.closest('[data-ai-nav]') || {}).dataset?.aiNav || null : null;
  const stack = inViewport
    ? document.elementsFromPoint(cx, cy).slice(0, 5).map((el) => ({
        tag: el.tagName.toLowerCase(),
        nav: (el.dataset && el.dataset.aiNav) || null,
        role: el.getAttribute ? el.getAttribute("role") : null,
        text: (el.textContent || "").trim().slice(0, 24),
      }))
    : [];
  return {
    control: id,
    found: true,
    rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
    centre: { x: cx, y: cy },
    hidden,
    inViewport,
    pointerEvents: style.pointerEvents,
    hitTag: hit ? hit.tagName.toLowerCase() : null,
    hitNav,
    hitIsControlOrDescendant: !!(hit && (hit === el || el.contains(hit))),
    reachable: !hidden && inViewport && !!(hit && (hit === el || el.contains(hit))),
    paint_stack: stack,
  };
})()`;

export async function hitTest(page, navId) {
    return page.evaluate(HIT_TEST_EXPRESSION(navId));
}

// Discovery/role probe: the declared `data-ai-nav` inventory is located, then the browser's
// own accessibility tree supplies the role and the accessible name. No private class
// selector is used anywhere in this lane.
export async function accessibilityInventory(client, page) {
    const navIds = await page.evaluate(
        `Array.from(document.querySelectorAll(${JSON.stringify(NAV_SELECTOR)})).map((el) => el.dataset.aiNav || "")`,
    );
    await client.send("Accessibility.enable", {}, page.sessionId).catch(() => {});
    const tree = await client.send("Accessibility.getFullAXTree", {}, page.sessionId);
    const axByBackendId = new Map();
    for (const node of tree.nodes || []) {
        if (node.ignored) continue;
        if (node.backendDOMNodeId === undefined) continue;
        axByBackendId.set(node.backendDOMNodeId, {
            role: node.role?.value || "",
            name: node.name?.value || "",
        });
    }
    const { root } = await client.send("DOM.getDocument", { depth: -1 }, page.sessionId);
    const { nodeIds } = await client.send(
        "DOM.querySelectorAll",
        { nodeId: root.nodeId, selector: NAV_SELECTOR },
        page.sessionId,
    );
    const entries = [];
    for (let index = 0; index < navIds.length; index += 1) {
        const navId = navIds[index];
        const nodeId = nodeIds[index];
        let role = "";
        let name = "";
        let source = "dom";
        if (nodeId) {
            const described = await client
                .send("DOM.describeNode", { nodeId }, page.sessionId)
                .catch(() => null);
            const backendId = described?.node?.backendNodeId;
            const ax = backendId !== undefined ? axByBackendId.get(backendId) : null;
            if (ax) {
                role = ax.role;
                name = ax.name;
                source = "ax";
            }
            if (!role && described?.node?.attributes) {
                const attributes = described.node.attributes;
                for (let i = 0; i + 1 < attributes.length; i += 2) {
                    if (attributes[i] === "role") role = attributes[i + 1];
                }
            }
        }
        entries.push({ navId, role, name, source });
    }
    return { navIds, entries };
}

// Single-element accessibility probe: the browser's own AX node for one control. Used for a
// control that only becomes visible after a state change (Resume), where the full-tree
// snapshot taken at boot has no usable node.
export async function probeAccessibility(client, page, navId) {
    const { result } = await client.send(
        "Runtime.evaluate",
        { expression: `document.querySelector('[data-ai-nav="' + ${JSON.stringify(navId)} + '"]')`, returnByValue: false },
        page.sessionId,
    );
    if (!result?.objectId) return { role: "", name: "", source: "absent" };
    const described = await client
        .send("DOM.describeNode", { objectId: result.objectId }, page.sessionId)
        .catch(() => null);
    const tree = await client
        .send("Accessibility.getPartialAXTree", { objectId: result.objectId, fetchRelatives: false }, page.sessionId)
        .catch(() => null);
    const nodes = tree?.nodes || [];
    const backendId = described?.node?.backendNodeId;
    const ax = nodes.find((node) => node.backendDOMNodeId === backendId) || nodes[0] || null;
    return {
        role: ax?.role?.value || "",
        name: ax?.name?.value || "",
        source: ax ? "ax" : "none",
    };
}

// The declared inventory (spec `## Frontend` → ai-nav inventory) as executable checks.
// `role` lists the roles the browser may report; `name` is a predicate on the accessible
// name. A declared *control* is required to exist, to carry the declared role/name, and to
// be reachable by a pointer at its visual centre; a declared *status* surface is required
// to exist with its role but is not hit-tested (it is a read-out, not a target).
function requiredControls({ clipIds, guidesByClip }) {
    const list = [];
    const button = (id, name, label) => list.push({ id, roles: ["button"], name, label, hitTest: true });
    const includes = (text, flags = "i") => (value) => new RegExp(text, flags).test(value);
    for (const clipId of clipIds) {
        button(`extender.clip.${clipId}.first.load`, includes("^(load|replace) first$"), "First load/replace");
        button(`extender.clip.${clipId}.first.remove`, includes("^×$"), "First remove");
        button(`extender.clip.${clipId}.first.source-toggle`, includes("prev"), "First ownership toggle");
        button(`extender.clip.${clipId}.last.load`, includes("^(load|replace) last$"), "Last load/replace");
        button(`extender.clip.${clipId}.last.remove`, includes("^×$"), "Last remove");
        button(`extender.clip.${clipId}.guide.add`, includes("add guide"), "guide add");
        for (const guideId of guidesByClip[clipId] || []) {
            button(`extender.clip.${clipId}.guide.${guideId}.image`, includes("guide"), "guide image replace");
            button(`extender.clip.${clipId}.guide.${guideId}.remove`, includes("^×$"), "guide remove");
            list.push({
                id: `extender.clip.${clipId}.guide.${guideId}.timing-mode`,
                roles: ["combobox"],
                name: includes("timing ownership"),
                label: "guide timing-mode",
                hitTest: true,
            });
            list.push({
                id: `extender.clip.${clipId}.guide.${guideId}.frame`,
                roles: ["spinbutton", "textbox"],
                name: includes("authored frame"),
                label: "guide frame field",
                hitTest: true,
            });
            list.push({
                id: `extender.clip.${clipId}.guide.${guideId}.timing-result`,
                roles: ["status", "generic", "none"],
                name: () => true,
                label: "guide timing-result",
                hitTest: false,
            });
        }
        list.push({ id: `extender.clip.${clipId}.review-state`, roles: ["status"], name: () => true, label: "review state", hitTest: false });
        list.push({ id: `extender.clip.${clipId}.enhanced-prompt`, roles: ["textbox"], name: () => true, label: "enhanced prompt", hitTest: true });
        button(`extender.clip.${clipId}.expand-prompt`, includes("^(expand|collapse)$"), "expand/collapse prompt");
        button(`extender.clip.${clipId}.copy-text`, includes("^copy text$"), "copy text");
        button(`extender.clip.${clipId}.regenerate`, includes("regenerate this clip"), "per-clip regenerate");
    }
    list.push({ id: "extender.prompt-enhancement.panel", roles: ["group"], name: () => true, label: "panel expand/collapse", hitTest: true });
    list.push({ id: "extender.prompt-enhancement.mode", roles: ["combobox"], name: includes("^mode$"), label: "PE mode dropdown", hitTest: true });
    button("extender.prompt-enhancement.prepare", includes("prepare prompts"), "Prepare");
    button("extender.prompt-enhancement.regenerate-all", includes("regenerate all"), "Regenerate all");
    button("extender.prompt-enhancement.approve", includes("approve and generate"), "Approve");
    list.push({ id: "extender.prompt-enhancement.status", roles: ["status"], name: () => true, label: "PE status", hitTest: false });
    list.push({ id: "extender.prompt-enhancement.previous-banner", roles: ["status"], name: () => true, label: "previous banner", hitTest: false });
    return list;
}

// --------------------------------------------------------------- the lane run

function emptyResult({ viewports }) {
    return {
        lane_version: LANE_VERSION,
        generated_at: new Date().toISOString(),
        harness: {
            node: process.version,
            platform: process.platform,
            product_module: PRODUCT_MODULE,
            host_shim: HOST_SHIM,
            driver: "builtin-WebSocket",
        },
        viewports,
        browser: null,
        checks: [],
        negative_control: { pass: false, overlapped_control: null, viewport: null, evidence: null },
        automatic: null,
        invariants: null,
        dependency_set: [],
        confinement: null,
        page_errors: [],
        unavailable: null,
    };
}

function laneUnavailable(result, receiptPath, cleanup, reason, detail, extra = {}) {
    result.unavailable = { reason, detail, ...extra };
    result.checks = [
        {
            id: "lane-availability",
            name: "the isolated browser lane can run",
            viewport: null,
            status: "not-run",
            pass: false,
            evidence: { reason, detail },
        },
    ];
    result.pass = false;
    result.receipt_path = receiptPath;
    if (cleanup) result.cleaned = cleanup();
    writeReceipt(result, receiptPath);
    return result;
}

function writeReceipt(result, receiptPath) {
    result.receipt_path = receiptPath;
    ensureDir(path.dirname(receiptPath));
    writeFileSync(receiptPath, JSON.stringify(result, null, 2), "utf8");
    // Read it back so a malformed receipt can never be reported as a satisfied contract.
    const parsed = JSON.parse(readFileSync(receiptPath, "utf8"));
    result.receipt = {
        path: receiptPath,
        bytes: statSync(receiptPath).size,
        sha256: sha256File(receiptPath),
        parsed: parsed.lane_version === LANE_VERSION,
    };
    // The receipt is written twice: once before the byte/sha stamp and once after, so the
    // file on disk is byte-identical to the value the caller reads.
    writeFileSync(receiptPath, JSON.stringify(result, null, 2), "utf8");
    return result;
}

// One viewport's worth of measurement against one booted page.
async function measureViewport({ client, page, viewport, controls, expectMode }) {
    const checks = [];
    const add = (id, name, pass, evidence, extra = {}) => {
        checks.push({ id, name, viewport: viewport.name, status: pass ? "pass" : "fail", pass: Boolean(pass), evidence, ...extra });
    };

    if (!page.boot.ready) {
        add("region-booted", "the real product module builds the region in the page", false, {
            boot_error: page.boot.error || "no boot result",
            page_errors: page.pageErrors,
        });
        return { checks, inventory: null, geometry: null };
    }

    // A6 measures the region with the PE panel OPEN, so open it through its own disclosure
    // control first and assert the disclosure contract before anything is measured.
    await page.evaluate(`(() => {
      const panel = document.querySelector('[data-ai-nav="extender.prompt-enhancement.panel"]');
      if (panel && !panel.open) panel.querySelector("summary").click();
      return true;
    })()`);
    // The product reflects the disclosure state from its own `toggle` event, which the
    // browser dispatches asynchronously; wait for the painted frame, never a blind sleep.
    const afterLayoutFrame = `new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))`;
    await page.evaluate(afterLayoutFrame);
    const disclosure = await page.evaluate(`(() => {
      const panel = document.querySelector('[data-ai-nav="extender.prompt-enhancement.panel"]');
      if (!panel) return null;
      const body = panel.querySelector("div");
      return { open: !!panel.open, aria_expanded: panel.getAttribute("aria-expanded"),
               body_display: body ? getComputedStyle(body).display : null };
    })()`);
    add(
        "panel-disclosure",
        "the declared disclosure control opens the in-flow body and reflects aria-expanded",
        Boolean(disclosure) && disclosure.open === true && disclosure.aria_expanded === "true"
            && disclosure.body_display !== "none",
        { disclosure },
    );
    const inventory = await accessibilityInventory(client, page);
    add(
        "region-booted",
        "the real product module builds the region in the page",
        inventory.navIds.length > 0,
        { nav_elements: inventory.navIds.length, boot: await page.evaluate("window.__h3Lane.summary || null") },
    );


    // ---- control inventory: declared id -> role/name from the accessibility tree, then
    // the pointer-reachability hit test at the control's visual centre. A declared status
    // surface is probed for existence/role only (it is a read-out, not a pointer target).
    const roleById = new Map(inventory.entries.map((entry) => [entry.navId, entry]));
    const hits = {};
    for (const control of controls) {
        const probe = roleById.get(control.id);
        if (!probe) {
            add(`hit:${control.id}`, `${control.label} is discovered by role/name and hit-testable`, false, {
                control: control.id,
                expected_roles: control.roles,
                reason: "the declared control is not present in the region",
            });
            continue;
        }
        const roleOk = control.roles.includes(probe.role);
        const nameOk = control.name(probe.name || "");
        if (!control.hitTest) {
            add(`probe:${control.id}`, `${control.label} is present with its declared role`, roleOk, {
                control: control.id,
                expected_roles: control.roles,
                role: probe.role,
                name: probe.name,
                name_matched: nameOk,
                hit_tested: false,
                reason: "status surface: a read-out, never a pointer target",
            });
            continue;
        }
        const hit = await hitTest(page, control.id);
        hits[control.id] = { ...hit, role: probe.role || "", name: probe.name || "", name_source: probe.source || "none" };
        add(
            `hit:${control.id}`,
            `${control.label} is discovered by role/name and hit-testable`,
            roleOk && nameOk && hit.reachable,
            {
                control: control.id,
                expected_roles: control.roles,
                role: probe.role ?? null,
                name: probe.name ?? null,
                name_source: probe.source ?? "none",
                role_matched: roleOk,
                name_matched: nameOk,
                rect: hit.rect || null,
                centre: hit.centre || null,
                hit_tag: hit.hitTag ?? null,
                hit_nav: hit.hitNav ?? null,
                hit_is_control_or_descendant: Boolean(hit.hitIsControlOrDescendant),
                reachable: Boolean(hit.reachable),
                hidden: Boolean(hit.hidden),
                in_viewport: Boolean(hit.inViewport),
                paint_stack: hit.paint_stack || [],
                reason: hit.reason || null,
            },
        );
    }

    // ---- every present ai-nav element is either pointer-reachable or excluded by design
    // (a status read-out with a zero box, or a control hidden until its state exists).
    const navReachability = [];
    for (const entry of inventory.entries) {
        const hit = hits[entry.navId] || (await hitTest(page, entry.navId));
        const zeroBox = Boolean(hit.rect) && hit.rect.width === 0 && hit.rect.height === 0;
        const reason = hit.reachable ? "reachable" : (hit.hidden ? "hidden-by-design" : (zeroBox ? "zero-box-status" : "unreachable"));
        navReachability.push({
            nav_id: entry.navId,
            role: entry.role,
            name: entry.name,
            reachable: Boolean(hit.reachable),
            hidden: Boolean(hit.hidden),
            zero_box: zeroBox,
            reason,
            rect: hit.rect || null,
            hit_tag: hit.hitTag ?? null,
            acceptable: hit.reachable || Boolean(hit.hidden) || zeroBox,
        });
    }
    const unreachable = navReachability.filter((row) => !row.acceptable);
    add(
        "ai-nav-reachable",
        "every present ai-nav element is pointer-reachable or hidden by design",
        unreachable.length === 0,
        {
            declared_controls: controls.length,
            nav_elements: navReachability.length,
            unreachable: unreachable.map((row) => ({ nav_id: row.nav_id, rect: row.rect, hit_tag: row.hit_tag })),
            hidden_by_design: navReachability.filter((row) => row.hidden).map((row) => row.nav_id),
            nav: navReachability,
        },
    );

    // ---- geometry of the three regions the panel must not obstruct.
    const geometry = await page.evaluate(`(() => {
      window.scrollTo({ top: 0, left: 0, behavior: "instant" });
      const root = document.querySelector('[data-h3-extender-root]');
      const panel = document.querySelector('[data-ai-nav="extender.prompt-enhancement.panel"]');
      const body = panel ? panel.querySelector("div") : null;
      // The media strip and the clip column are identified structurally from the product's
      // own declared controls, never from a private class name: the media strip is the
      // narrowest common ancestor of the per-clip First/Last controls whose parent already
      // reaches the clip column; the clip column is the common ancestor of the cards.
      const commonAncestor = (nodes) => {
        if (!nodes.length) return null;
        let candidate = nodes[0];
        while (candidate && !nodes.every((node) => candidate.contains(node))) {
          candidate = candidate.parentElement;
        }
        return candidate;
      };
      const loads = Array.from(document.querySelectorAll(
        '[data-ai-nav$=".first.load"], [data-ai-nav$=".last.load"]'));
      let media = commonAncestor(loads);
      while (media && media.parentElement
             && !media.parentElement.querySelector('[data-ai-nav$=".enhanced-prompt"]')) {
        media = media.parentElement;
      }
      const cards = commonAncestor(Array.from(document.querySelectorAll("[data-clip-index]")));
      const rectOf = (el) => {
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return { x: r.x, y: r.y, width: r.width, height: r.height,
                 top: r.top, left: r.left, right: r.right, bottom: r.bottom };
      };
      const styleOf = (el) => {
        if (!el) return null;
        const s = getComputedStyle(el);
        return { position: s.position, zIndex: s.zIndex, overflowY: s.overflowY, resize: s.resize, display: s.display };
      };
      return {
        viewport: { width: window.innerWidth, height: window.innerHeight },
        document_height: document.documentElement.scrollHeight,
        root: { rect: rectOf(root), style: styleOf(root), scroll_height: root ? root.scrollHeight : null,
                client_height: root ? root.clientHeight : null,
                css_height: root ? root.style.height : null,
                overflow: root ? getComputedStyle(root).overflow : null },
        node: (() => {
          const lane = window.__h3Lane;
          const node = lane && lane.node;
          const runtime = node && node.__h3Extender;
          if (!node) return null;
          return {
            size: Array.isArray(node.size) ? [...node.size] : null,
            dom_widget_last_y: runtime && runtime.domWidget ? (runtime.domWidget.last_y ?? null) : null,
            dom_height: runtime ? (runtime.domHeight ?? null) : null,
            last_render_mode: runtime ? (runtime.lastRenderMode ?? null) : null,
            cards_css_height: runtime && runtime.cards ? runtime.cards.style.height : null,
          };
        })(),
        panel: { rect: rectOf(panel), style: styleOf(panel), open: panel ? !!panel.open : null,
                 aria_expanded: panel ? panel.getAttribute("aria-expanded") : null },
        body: { rect: rectOf(body), style: styleOf(body) },
        media: { rect: rectOf(media), style: styleOf(media) },
        cards: { rect: rectOf(cards), style: styleOf(cards) },
        mode: (() => {
          const select = document.querySelector('[data-ai-nav="extender.prompt-enhancement.mode"]');
          return select ? { value: select.value, label: (select.selectedOptions[0] || {}).textContent || "" } : null;
        })(),
        clip_count: document.querySelectorAll("[data-clip-index]").length,
        generation_mode: (() => {
          const holder = document.querySelector("[data-h3-extender-root]");
          return holder ? holder.dataset.h3ExtenderRoot : null;
        })(),
      };
    })()`);

    const intersects = (a, b) => Boolean(a && b
        && a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom);

    // The panel body must be in flow (no overlay positioning) and must not intersect the
    // media strip or the clip column while it is open.
    const bodyStyle = geometry.body.style || {};
    const inFlow = bodyStyle.position === "static";
    add(
        "in-flow-panel",
        "the open panel body is in flow and covers neither the media strip nor the clip column",
        inFlow
            && !intersects(geometry.body.rect, geometry.media.rect)
            && !intersects(geometry.body.rect, geometry.cards.rect),
        {
            body_position: bodyStyle.position,
            body_z_index: bodyStyle.zIndex,
            body_rect: geometry.body.rect,
            media_rect: geometry.media.rect,
            cards_rect: geometry.cards.rect,
            panel_open: geometry.panel.open,
            panel_rect: geometry.panel.rect,
            root: geometry.root,
            node: geometry.node,
            overlap_media: intersects(geometry.body.rect, geometry.media.rect),
            overlap_cards: intersects(geometry.body.rect, geometry.cards.rect),
        },
    );

    // The media strip's own controls stay reachable while the panel is open.
    const mediaControls = controls.filter((control) => /\.(first|last)\.(load|remove)$/.test(control.id)
        || /first\.source-toggle$/.test(control.id));
    const mediaReach = mediaControls.map((control) => ({
        control: control.id,
        reachable: Boolean(hits[control.id] && hits[control.id].reachable),
    }));
    add(
        "media-strip-reachable",
        "the media strip's First/Last controls stay reachable while the panel is open",
        mediaReach.length > 0 && mediaReach.every((row) => row.reachable),
        { panel_open: geometry.panel.open, controls: mediaReach },
    );

    // Expanding the panel changes the region's own flow height instead of covering a
    // sibling region: collapse, measure, expand, measure.
    const geometryProbe = `(() => {
      window.scrollTo({ top: 0, left: 0, behavior: "instant" });
      const root = document.querySelector('[data-h3-extender-root]');
      const panel = document.querySelector('[data-ai-nav="extender.prompt-enhancement.panel"]');
      const body = panel.querySelector("div");
      const commonAncestor = (nodes) => {
        if (!nodes.length) return null;
        let candidate = nodes[0];
        while (candidate && !nodes.every((node) => candidate.contains(node))) {
          candidate = candidate.parentElement;
        }
        return candidate;
      };
      const loads = Array.from(document.querySelectorAll(
        '[data-ai-nav$=".first.load"], [data-ai-nav$=".last.load"]'));
      let media = commonAncestor(loads);
      while (media && media.parentElement
             && !media.parentElement.querySelector('[data-ai-nav$=".enhanced-prompt"]')) {
        media = media.parentElement;
      }
      const cards = commonAncestor(Array.from(document.querySelectorAll("[data-clip-index]")));
      const r = (el) => { if (!el) return null; const b = el.getBoundingClientRect();
        return { top: b.top, left: b.left, right: b.right, bottom: b.bottom,
                 width: b.width, height: b.height }; };
      return { open: !!panel.open, aria_expanded: panel.getAttribute("aria-expanded"),
               root_scroll: root.scrollHeight, root_height: root.getBoundingClientRect().height,
               body_height: body.getBoundingClientRect().height, body_rect: r(body),
               media_rect: r(media), cards_rect: r(cards),
               body_position: getComputedStyle(body).position };
    })()`;
    await page.evaluate(`(() => {
      const panel = document.querySelector('[data-ai-nav="extender.prompt-enhancement.panel"]');
      if (panel.open) panel.querySelector("summary").click();
      return true;
    })()`);
    await page.evaluate(afterLayoutFrame);
    const collapsed = await page.evaluate(geometryProbe);
    await page.evaluate(`(() => {
      const panel = document.querySelector('[data-ai-nav="extender.prompt-enhancement.panel"]');
      if (!panel.open) panel.querySelector("summary").click();
      return true;
    })()`);
    await page.evaluate(afterLayoutFrame);
    const expandedAgain = await page.evaluate(geometryProbe);
    const grew = Number(expandedAgain.root_scroll) - Number(collapsed.root_scroll);
    add(
        "expand-grows-flow",
        "expanding the panel grows the region's own flow height and covers no sibling region",
        expandedAgain.open === true
            && expandedAgain.aria_expanded === "true"
            && grew > 0
            && Math.abs(grew - Number(expandedAgain.body_height)) <= 8
            && !intersects(expandedAgain.body_rect, expandedAgain.media_rect)
            && !intersects(expandedAgain.body_rect, expandedAgain.cards_rect),
        {
            collapsed: {
                open: collapsed.open,
                aria_expanded: collapsed.aria_expanded,
                root_scroll: collapsed.root_scroll,
                body_height: collapsed.body_height,
            },
            expanded: {
                open: expandedAgain.open,
                aria_expanded: expandedAgain.aria_expanded,
                root_scroll: expandedAgain.root_scroll,
                root_height: expandedAgain.root_height,
                body_height: expandedAgain.body_height,
                body_position: expandedAgain.body_position,
            },
            flow_growth: grew,
            expected_growth: expandedAgain.body_height,
            overlap_media: intersects(expandedAgain.body_rect, expandedAgain.media_rect),
            overlap_cards: intersects(expandedAgain.body_rect, expandedAgain.cards_rect),
            collapsed_body_rect: collapsed.body_rect,
            expanded_body_rect: expandedAgain.body_rect,
        },
    );

    // The proposal block is hit-testable and vertically resizable.
    const firstPromptId = `extender.clip.${(controls[0].id.match(/extender\.clip\.([^.]+)\./) || [])[1] || ""}.enhanced-prompt`;
    const promptProbe = await page.evaluate(`(() => {
      const el = document.querySelector('[data-ai-nav="' + CSS.escape(${JSON.stringify(firstPromptId)}) + '"]');
      if (!el) return null;
      const s = getComputedStyle(el);
      el.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
      return { resize: s.resize, overflow_y: s.overflowY, min_height: s.minHeight, max_height: s.maxHeight,
               height: el.getBoundingClientRect().height, scrollable: el.scrollHeight > el.clientHeight };
    })()`);
    add(
        "proposal-block-resizable",
        "the proposal block is hit-testable and vertically resizable",
        Boolean(promptProbe)
            && promptProbe.resize === "vertical"
            && promptProbe.overflow_y === "auto"
            && Number.parseFloat(promptProbe.height) > 0
            && Boolean(hits[firstPromptId]?.reachable),
        { control: firstPromptId, style: promptProbe, hit: hits[firstPromptId] || null },
    );

    // Copy must not overlap Approve.
    const copyIds = controls.filter((control) => control.id.endsWith(".copy-text")).map((control) => control.id);
    const approveId = "extender.prompt-enhancement.approve";
    const overlaps = [];
    for (const copyId of copyIds) {
        const copyRect = hits[copyId]?.rect;
        const approveRect = hits[approveId]?.rect;
        if (copyRect && approveRect) {
            overlaps.push({
                copy: copyId,
                approve: approveId,
                overlap: intersects(copyRect, approveRect),
                copy_rect: copyRect,
                approve_rect: approveRect,
            });
        }
    }
    add(
        "copy-approve-separation",
        "the Copy control never overlaps the Approve control",
        overlaps.length > 0 && overlaps.every((row) => !row.overlap),
        { comparisons: overlaps },
    );

    // Resume exists for an interrupted plan with a recoverable snapshot (the declared
    // "when present" member of the inventory).
    const resumeReady = await page.evaluate(`(() => {
      const node = window.__h3Lane.node;
      window.__h3Lane.dispatch("executed", {
        node: node.id,
        prompt_id: "lane-interrupted",
        output: { h3_extender_state: [{
          plan_state: "interrupted",
          enhancement_mode: "review_first",
          snapshot_id: "lane-snapshot-1",
          resume_available: true,
          enhancement_status: "interrupted",
          enhancement_identity: "lane-proposal",
          enhancement_entries: [],
        }] },
      });
      const button = document.querySelector('[data-ai-nav="extender.prompt-enhancement.resume"]');
      return button ? { display: getComputedStyle(button).display } : null;
    })()`);
    const resumeHit = await hitTest(page, "extender.prompt-enhancement.resume");
    // Resume is hidden at boot, so its role/name comes from a fresh AX probe of the now
    // visible control rather than from the boot-time snapshot.
    const resumeEntry = await probeAccessibility(client, page, "extender.prompt-enhancement.resume");
    add(
        "resume-when-interrupted",
        "Resume is present, named and pointer-reachable for an interrupted plan",
        Boolean(resumeReady) && resumeReady.display !== "none"
            && resumeHit.reachable && resumeEntry?.role === "button" && /resume/i.test(resumeEntry.name || ""),
        { display: resumeReady?.display ?? null, hit: resumeHit, role: resumeEntry?.role ?? null, name: resumeEntry?.name ?? null },
    );

    add(
        "authored-mode",
        `the authored ${expectMode} mode is open with its expected label`,
        Boolean(geometry.mode) && geometry.mode.value === expectMode
            && geometry.mode.label.toLowerCase() === expectMode.replace("_", " "),
        { expected_mode: expectMode, mode: geometry.mode, clip_count: geometry.clip_count },
    );

    return { checks, inventory, geometry, hits };
}

// Focus and approval invariants: Expand, Copy, a viewport resize and a panel scroll must
// move neither the approval nor the reading focus.
async function measureInvariants({ client, page, viewport, clipId }) {
    const snapshot = () => page.evaluate(`(() => {
      const region = window.__h3Lane.runtime();
      const node = window.__h3Lane.node;
      const auth = node.widgets.find((w) => w.name === "clips_json");
      const active = document.activeElement;
      return {
        identity: String(region.identity || ""),
        approval_generation: region.approvalGeneration === null ? null : Number(region.approvalGeneration),
        approval_token: String(region.approvalToken || ""),
        plan_state: String(region.planState || ""),
        status: String(region.status || ""),
        revision: Number(region.revision || 0),
        authored: JSON.parse(auth.value || "{}").clips.map((clip) => ({
          id: clip.id, prompt: clip.prompt, guides: (clip.guides || []).map((g) => ({ id: g.guide_id, frame: g.frame_idx, mode: g.timing_mode })),
        })),
        focus_nav: active ? (active.dataset ? active.dataset.aiNav || active.tagName.toLowerCase() : active.tagName.toLowerCase()) : null,
        panel_open: !!document.querySelector('[data-ai-nav="extender.prompt-enhancement.panel"]').open,
        shown_text: (() => {
          const el = document.querySelector('[data-ai-nav="extender.clip.${clipId}.enhanced-prompt"]');
          return el ? el.textContent : null;
        })(),
      };
    })()`);

    const publishReady = `(() => {
      const node = window.__h3Lane.node;
      window.__h3Lane.dispatch("executed", {
        node: node.id,
        prompt_id: "lane-ready",
        output: { h3_extender_state: [{
          plan_state: "ready",
          enhancement_mode: "review_first",
          enhancement_status: "ready",
          enhancement_identity: "lane-proposal",
          approval_generation: 2,
          approval_token: "lane-token",
          revision: 5,
          enhancement_entries: [
            { clip_id: "${clipId}", label: "Opening", prompt: "Wide establishing shot of a quiet harbour at dawn." },
          ],
        }] },
      });
      return true;
    })()`;
    await page.evaluate(publishReady);
    await page.evaluate(`(() => {
      const panel = document.querySelector('[data-ai-nav="extender.prompt-enhancement.panel"]');
      if (!panel.open) panel.querySelector("summary").click();
      const button = document.querySelector('[data-ai-nav="extender.clip.${clipId}.expand-prompt"]');
      button.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
      button.focus();
      return true;
    })()`);
    const before = await snapshot();

    // Expand / collapse keeps focus on the control and alters no approval.
    await page.evaluate(`(() => {
      const button = document.querySelector('[data-ai-nav="extender.clip.${clipId}.expand-prompt"]');
      button.focus(); button.click(); return true;
    })()`);
    const afterExpand = await snapshot();
    await page.evaluate(`(() => {
      const button = document.querySelector('[data-ai-nav="extender.clip.${clipId}.expand-prompt"]');
      button.focus(); button.click(); return true;
    })()`);
    const afterCollapse = await snapshot();

    // Copy: the clipboard is the ONLY external boundary doubled here (CDP override).
    const copyResult = await page.evaluate(`(async () => {
      const written = [];
      Object.defineProperty(navigator, "clipboard", {
        configurable: true,
        value: { writeText: async (text) => { written.push(String(text)); } },
      });
      const button = document.querySelector('[data-ai-nav="extender.clip.${clipId}.copy-text"]');
      button.focus(); button.click();
      await new Promise((resolve) => setTimeout(resolve, 30));
      return { written };
    })()`);
    const afterCopy = await snapshot();

    // A viewport resize moves neither focus nor approval.
    const other = viewport.name === "wide" ? LANE_VIEWPORTS[1] : LANE_VIEWPORTS[0];
    await client.send(
        "Emulation.setDeviceMetricsOverride",
        { width: other.width, height: other.height, deviceScaleFactor: 1, mobile: false },
        page.sessionId,
    );
    const afterResize = await snapshot();
    await client.send(
        "Emulation.setDeviceMetricsOverride",
        { width: viewport.width, height: viewport.height, deviceScaleFactor: 1, mobile: false },
        page.sessionId,
    );

    // A panel scroll moves neither focus nor approval.
    await page.evaluate(`(() => {
      const button = document.querySelector('[data-ai-nav="extender.clip.${clipId}.copy-text"]');
      button.focus();
      const body = document.querySelector('[data-ai-nav="extender.prompt-enhancement.panel"]').querySelector("div");
      body.scrollTop = Math.min(120, body.scrollHeight);
      window.scrollBy(0, 40);
      return { panel_scroll: body.scrollTop, window_scroll: window.scrollY };
    })()`);
    const afterScroll = await snapshot();

    const approvalKey = (row) => JSON.stringify([row.identity, row.approval_generation, row.approval_token, row.plan_state, row.status, row.revision]);
    const authoredKey = (row) => JSON.stringify(row.authored);
    const approvalStable = [afterExpand, afterCollapse, afterCopy, afterResize, afterScroll]
        .every((row) => approvalKey(row) === approvalKey(before));
    const authoredStable = [afterExpand, afterCollapse, afterCopy, afterResize, afterScroll]
        .every((row) => authoredKey(row) === authoredKey(before));
    // "Predictable focus" = the activated control keeps the focus (a button click focuses
    // the button), and neither the resize nor the scroll moves it afterwards.
    const expandNav = `extender.clip.${clipId}.expand-prompt`;
    const copyNav = `extender.clip.${clipId}.copy-text`;
    const focusTargets = {
        expand: { expected: expandNav, actual: afterExpand.focus_nav },
        collapse: { expected: expandNav, actual: afterCollapse.focus_nav },
        copy: { expected: copyNav, actual: afterCopy.focus_nav },
        resize: { expected: copyNav, actual: afterResize.focus_nav },
        scroll: { expected: copyNav, actual: afterScroll.focus_nav },
    };
    const focusStable = Object.values(focusTargets).every((row) => row.actual === row.expected);
    const copiedShownText = copyResult.written.length === 1 && copyResult.written[0] === before.shown_text;

    return {
        before,
        after: { expand: afterExpand, collapse: afterCollapse, copy: afterCopy, resize: afterResize, scroll: afterScroll },
        approval_stable: approvalStable,
        authored_stable: authoredStable,
        focus_stable: focusStable,
        focus_targets: focusTargets,
        copy: { written: copyResult.written, expected: before.shown_text, exact: copiedShownText },
        checks: [
            {
                id: "focus-approval-invariants",
                name: "Expand/Collapse/Copy/resize/scroll keep a predictable focus and alter no approval",
                viewport: viewport.name,
                status: approvalStable && authoredStable && focusStable && copiedShownText ? "pass" : "fail",
                pass: approvalStable && authoredStable && focusStable && copiedShownText,
                evidence: {
                    focus_targets: focusTargets,
                    approval_before: approvalKey(before),
                    approval_after: {
                        expand: approvalKey(afterExpand),
                        collapse: approvalKey(afterCollapse),
                        copy: approvalKey(afterCopy),
                        resize: approvalKey(afterResize),
                        scroll: approvalKey(afterScroll),
                    },
                    approval_stable: approvalStable,
                    authored_stable: authoredStable,
                    focus_stable: focusStable,
                    clipboard: { boundary: "navigator.clipboard.writeText overridden through CDP Runtime.evaluate", ...({ written: copyResult.written, exact: copiedShownText }) },
                },
            },
        ],
    };
}

// ------------------------------------------------- R1-B2: the head arrival channel
//
// The arrival readback and the working-state declaration are only observable in a browser:
// they are the product's own `fetch`/WebCrypto on its own load hook, and a stubbed host in
// Node cannot show that the page really sent them. A published execution payload is what
// mints the head's project token (the backend publishes it on that same path), so this
// measurement runs after one.
//
// What is NOT asserted here: a real page navigation cannot authenticate the readback (the
// token lives only in the page's memory by contract), so the foreign/unverified state and
// the rejected declaration are covered by `tests/prompt-enhancement.test.mjs`, where the
// readback's refusal is driven against the real module.

const STATE_ROUTE = "/h3_extender/enhancement/state";

function stateRouteCalls(requestLog, method) {
    return requestLog.filter((entry) => (
        entry.url.includes(STATE_ROUTE) && entry.method === method
    ));
}

async function measureHeadArrival({ client, page, viewport, clipId }) {
    const checks = [];
    const add = (id, name, pass, evidence) => {
        checks.push({ id, name, viewport: viewport.name, status: pass ? "pass" : "fail", pass: Boolean(pass), evidence });
    };
    const requestLog = page.requestLog;

    // (1) On arrival the region fetched the head readback: a GET on the internal state route
    // with this node's owner id and the project token it holds (empty on a cold page).
    let bootGets = stateRouteCalls(requestLog, "GET");
    try {
        await waitFor(() => stateRouteCalls(requestLog, "GET").length > 0, {
            timeout: 15000,
            label: "the region's arrival head readback",
        });
    } catch (_) {
        // Recorded as the check's own failure below, never as an exception.
    }
    bootGets = stateRouteCalls(requestLog, "GET");
    const ownerId = await page.evaluate("String(window.__h3Lane.node && window.__h3Lane.node.id || '')");
    const queryOf = (rawUrl) => new URL(rawUrl, "http://127.0.0.1").searchParams;
    const firstQuery = bootGets.length ? queryOf(bootGets[0].url) : null;
    const arrivalState = await (async () => {
        try {
            await waitFor(async () => {
                const state = await page.evaluate(`(() => {
                  const region = window.__h3Lane.runtime();
                  return {
                    head_state: String(region.headState || ""),
                    verified: Boolean(window.__h3Lane.node.__h3Extender.enhancementHead.verified),
                  };
                })()`);
                return state.verified && state.head_state !== "reading";
            }, { timeout: 15000, label: "the arrival readback's adoption" });
        } catch (_) {
            // Recorded as the check's own failure below.
        }
        return page.evaluate(`(() => {
          const region = window.__h3Lane.runtime();
          return {
            head_state: String(region.headState || ""),
            verified: Boolean(window.__h3Lane.node.__h3Extender.enhancementHead.verified),
            bound: Boolean(window.__h3Lane.node.__h3Extender.enhancementHead.bound),
            status: String(region.status || ""),
          };
        })()`);
    })();
    add(
        "head-readback-on-arrival",
        "the region fetches the stored head readback on arrival, with its owner and its token",
        bootGets.length > 0
            && Boolean(firstQuery)
            && firstQuery.get("owner_id") === ownerId
            && firstQuery.has("project_token")
            && arrivalState.verified === true
            && arrivalState.head_state === "unbound",
        {
            readback_requests: bootGets.map((entry) => entry.url),
            owner_id: ownerId,
            presented_owner: firstQuery ? firstQuery.get("owner_id") : null,
            presented_token: firstQuery ? firstQuery.get("project_token") : null,
            adopted: arrivalState,
            stand_in_answer: "an owner with no stored record reads back unbound at revision 0",
        },
    );

    // (2) One authored edit declares exactly one working state, with the seven-member body,
    // the recomputed fingerprint, no prompt text and zero provider calls.
    const publish = await page.evaluate(`(() => {
      const node = window.__h3Lane.node;
      window.__h3Lane.dispatch("executed", {
        node: node.id,
        prompt_id: "lane-head-seated",
        output: { h3_extender_state: [{
          plan_state: "ready",
          enhancement_mode: "review_first",
          enhancement_status: "ready",
          enhancement_identity: "lane-head-proposal",
          approval_generation: 2,
          approval_token: "lane-approval-token",
          revision: 5,
          project_token: "lane-project-token",
          enhancement_entries: [
            { clip_id: ${JSON.stringify(clipId)}, label: "Opening", prompt: "Wide establishing shot of a quiet harbour at dawn." },
          ],
        }] },
      });
      const head = node.__h3Extender.enhancementHead;
      return { revision: Number(head.revision || 0), token: String(head.projectToken || ""), verified: Boolean(head.verified) };
    })()`);
    const promptPostsBefore = await page.evaluate("window.__h3Lane.host.queuePrompts.length");
    const statePostsBefore = stateRouteCalls(requestLog, "POST").length;

    // A real authored edit of a fingerprint field through the product's own control.
    const editValue = "Lane head arrival edit";
    await page.evaluate(`(() => {
      const brief = document.querySelector('[data-ai-nav="extender.general.user-prompt"]');
      brief.value = ${JSON.stringify(editValue)};
      brief.dispatchEvent(new Event("input", { bubbles: true }));
      return true;
    })()`);
    let statePosts = [];
    try {
        await waitFor(() => stateRouteCalls(requestLog, "POST").length > statePostsBefore, {
            timeout: 15000,
            label: "the authored edit's working-state declaration",
        });
    } catch (_) {
        // Recorded as the check's own failure below.
    }
    // Give a duplicate (a second declaration for the same edit) time to appear before the
    // count is read: a repaint or a re-timer must not add one.
    await new Promise((resolve) => setTimeout(resolve, 600));
    statePosts = stateRouteCalls(requestLog, "POST");
    const declared = statePosts.length
        ? (() => {
            try {
                return JSON.parse(statePosts[0].postData || "{}");
            } catch (_) {
                return null;
            }
        })()
        : null;
    const sealed = await page.evaluate(`(() => {
      const region = window.__h3Lane.runtime();
      const head = window.__h3Lane.node.__h3Extender.enhancementHead;
      return {
        revision: Number(head.revision || 0),
        fingerprint: String(head.fingerprint || ""),
        status: String(region.status || ""),
        plan_state: String(region.planState || ""),
        status_line: (document.querySelector('[data-ai-nav="extender.prompt-enhancement.status"]') || {}).textContent || "",
        approval_value: String((window.__h3Lane.node.widgets.find((w) => w.name === "enhancement_approval") || {}).value || ""),
      };
    })()`);
    const promptPostsAfter = await page.evaluate("window.__h3Lane.host.queuePrompts.length");
    const expectedKeys = ["action_state", "declaration_id", "fingerprint", "owner_id", "project_token", "revision", "seq"];
    add(
        "authored-edit-declares-once",
        "one authored edit sends one seven-member working-state declaration, and spends no provider call",
        statePosts.length === statePostsBefore + 1
            && Boolean(declared)
            && JSON.stringify(Object.keys(declared).sort()) === JSON.stringify(expectedKeys)
            && declared.owner_id === ownerId
            && declared.project_token === publish.token
            && declared.revision === 5
            && /^[0-9a-f]{64}$/.test(String(declared.fingerprint || ""))
            && ["idle", "preparing", "ready", "generating", "applied", "interrupted", "stale"].includes(String(declared.action_state || ""))
            && declared.action_state === "stale"
            && !JSON.stringify(declared).includes(editValue)
            && promptPostsAfter === promptPostsBefore
            && sealed.approval_value === ""
            && sealed.revision === 6
            && sealed.fingerprint === String(declared && declared.fingerprint || ""),
        {
            declared_body: declared,
            declaration_requests: statePosts.map((entry) => entry.url),
            owner_id: ownerId,
            seated_head: publish,
            adopted_after: sealed,
            provider_calls_before: promptPostsBefore,
            provider_calls_after: promptPostsAfter,
            provider_call_seam: "the lane host records the product's own api.queuePrompt/app.queuePrompt calls",
            authored_value: editValue,
        },
    );

    // (3) A repaint and an unchanged authored value declare nothing: the arrival channel is
    // edit-driven, never repaint-driven.
    const beforeNoOps = stateRouteCalls(requestLog, "POST").length;
    await client.send(
        "Emulation.setDeviceMetricsOverride",
        { width: viewport.width, height: Math.max(600, viewport.height - 40), deviceScaleFactor: 1, mobile: false },
        page.sessionId,
    ).catch(() => {});
    await new Promise((resolve) => setTimeout(resolve, 400));
    await client.send(
        "Emulation.setDeviceMetricsOverride",
        { width: viewport.width, height: viewport.height, deviceScaleFactor: 1, mobile: false },
        page.sessionId,
    ).catch(() => {});
    await page.evaluate(`(() => {
      const brief = document.querySelector('[data-ai-nav="extender.general.user-prompt"]');
      brief.dispatchEvent(new Event("input", { bubbles: true }));
      window.dispatchEvent(new Event("resize"));
      return true;
    })()`);
    await new Promise((resolve) => setTimeout(resolve, 600));
    const afterNoOps = stateRouteCalls(requestLog, "POST").length;
    add(
        "repaint-declares-nothing",
        "a repaint, a resize and an unchanged authored value send no declaration",
        afterNoOps === beforeNoOps,
        {
            declarations_before: beforeNoOps,
            declarations_after: afterNoOps,
            actions: ["viewport resize down", "viewport resize back", "input event with the unchanged value", "window resize"],
        },
    );

    return { checks, arrival: arrivalState, declared, seated: publish };
}

// The Automatic closure: drive the real host event channel and observe the plan state the
// region actually holds at each frame. Every observed member must be one of the nine
// closed `automatic-` members; an out-of-set prefixed token or a compound token must be
// normalized to a member, never held or rendered raw.
async function measureAutomaticClosure({ page, viewport }) {
    const frames = [
        { plan_state: "automatic-preparing", expected: "automatic-preparing" },
        { plan_state: "automatic-generating", expected: "automatic-generating" },
        { plan_state: "automatic-applied", expected: "automatic-applied" },
        { plan_state: "automatic-interrupted", expected: "automatic-interrupted", snapshot_id: "lane-automatic-snapshot", resume_available: true },
        { plan_state: "automatic-refused", expected: "automatic-refused", reason_class: "refused" },
        { plan_state: "automatic-invalid", expected: "automatic-invalid", reason_class: "invalid" },
    ];
    const hostile = [
        { plan_state: "automatic-ready", expected: "automatic-stale" },
        { plan_state: "automatic-bogus", expected: "automatic-stale" },
        { plan_state: "automatic-generating+automatic-applied", expected: "automatic-stale" },
    ];
    const observed = [];
    const drive = async (frame) => {
        const step = await page.evaluate(`(() => {
          const node = window.__h3Lane.node;
          window.__h3Lane.dispatch("executed", {
            node: node.id,
            prompt_id: "lane-automatic-${frame.plan_state}",
            output: { h3_extender_state: [{
              plan_state: ${JSON.stringify(frame.plan_state)},
              enhancement_mode: "automatic",
              enhancement_status: "idle",
              reason_class: ${JSON.stringify(frame.reason_class || "")},
              snapshot_id: ${JSON.stringify(frame.snapshot_id || "")},
              resume_available: ${frame.resume_available ? "true" : "false"},
            }] },
          });
          const region = window.__h3Lane.runtime();
          const status = document.querySelector('[data-ai-nav="extender.prompt-enhancement.status"]');
          return {
            requested: ${JSON.stringify(frame.plan_state)},
            held: String(region.planState || ""),
            status_text: status ? status.textContent : null,
          };
        })()`);
        observed.push({ ...step, expected: frame.expected, hostile: Boolean(frame.hostile) });
        return step;
    };
    for (const frame of frames) await drive(frame);
    for (const frame of hostile) await drive({ ...frame, hostile: true });

    const closedMembers = [
        "automatic-idle", "automatic-preparing", "automatic-refused", "automatic-invalid",
        "automatic-generating", "automatic-applied", "automatic-interrupted",
        "automatic-stale", "automatic-resuming",
    ];
    const driven = observed.filter((row) => !row.hostile);
    const closed = driven.every((row) => closedMembers.includes(row.held));
    const sequence = driven.map((row) => row.held);
    const ordered = sequence[0] === "automatic-preparing"
        && sequence[1] === "automatic-generating"
        && sequence[2] === "automatic-applied"
        && sequence[3] === "automatic-interrupted"
        && sequence[4] === "automatic-refused"
        && sequence[5] === "automatic-invalid";
    const normalized = observed.filter((row) => row.hostile).every((row) => row.held === row.expected);
    const neverReady = driven.every((row) => row.held !== "automatic-ready");
    const labels = driven.map((row) => row.status_text);
    const refusedLabel = labels[4] === "Enhancement refused · no video generated";
    const invalidLabel = labels[5] === "Enhancement response incomplete or invalid · no video generated";
    // The honest probe of the plan's stronger wording: an unqualified member delivered
    // with an Automatic mode is NOT re-prefixed by the frontend (recorded, not asserted as
    // a pass) — see the lane report's `automatic.unqualified_member_probe`.
    const unqualified = await page.evaluate(`(() => {
      const node = window.__h3Lane.node;
      window.__h3Lane.dispatch("executed", {
        node: node.id,
        prompt_id: "lane-automatic-unqualified",
        output: { h3_extender_state: [{ plan_state: "ready", enhancement_mode: "automatic", enhancement_status: "ready" }] },
      });
      const held = String(window.__h3Lane.runtime().planState || "");
      const status = document.querySelector('[data-ai-nav="extender.prompt-enhancement.status"]');
      return { requested: "ready", held, status_text: status ? status.textContent : null };
    })()`);
    // An unqualified member delivered with an Automatic mode must acquire its qualifier: the
    // region may hold only one of the nine closed `automatic-` members and never
    // `automatic-ready` (the set excludes it), so `ready` can only land as `automatic-stale`.
    const unqualifiedQualified = typeof unqualified.held === "string"
        && unqualified.held.startsWith("automatic-")
        && closedMembers.includes(unqualified.held)
        && unqualified.held !== "automatic-ready";

    const checks = [
        {
            id: "automatic-closure",
            name: "an Automatic run holds only closed automatic-* members through its real cycle",
            viewport: viewport.name,
            status: closed && ordered && neverReady ? "pass" : "fail",
            pass: closed && ordered && neverReady,
            evidence: { observed, closed_members: closedMembers, sequence, ordered, never_automatic_ready: neverReady },
        },
        {
            id: "automatic-status-labels",
            name: "refusal and invalid render as their two distinct bounded labels",
            viewport: viewport.name,
            status: refusedLabel && invalidLabel ? "pass" : "fail",
            pass: refusedLabel && invalidLabel,
            evidence: { refused: labels[4], invalid: labels[5] },
        },
        {
            id: "automatic-out-of-set-normalized",
            name: "an out-of-set or compound automatic-* token is normalized to a closed member",
            viewport: viewport.name,
            status: normalized ? "pass" : "fail",
            pass: normalized,
            evidence: { observed: observed.filter((row) => row.hostile) },
        },
        {
            id: "automatic-unqualified-member-qualified",
            name: "an unqualified member delivered with Automatic mode acquires a closed qualifier",
            viewport: viewport.name,
            status: unqualifiedQualified ? "pass" : "fail",
            pass: unqualifiedQualified,
            evidence: {
                probe: unqualified,
                closed_members: closedMembers,
                rule: "held must start with automatic-, be one of the nine closed members, and never be automatic-ready",
            },
        },
    ];
    return {
        checks,
        observed,
        unqualified_member_probe: unqualified, unqualified_member_qualified: unqualifiedQualified,
        closed_members: closedMembers,
    };
}

// The controlled negative overlay: one injected rule that positions a sibling over a known
// control. The lane only reports `negative_control.pass` when the overlapped control's hit
// test actually FAILS while the same control passed without the overlay.
async function runNegativeControl({ page, viewport, controlId }) {
    // The overlapped control lives inside the PE panel, so the panel is opened through its
    // own disclosure control before the baseline is taken.
    await page.evaluate(`(() => {
      const panel = document.querySelector('[data-ai-nav="extender.prompt-enhancement.panel"]');
      if (panel && !panel.open) panel.querySelector("summary").click();
      return true;
    })()`);
    await page.evaluate(`new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))`);
    const baseline = await hitTest(page, controlId);
    const injected = await page.evaluate(`(() => {
      const control = document.querySelector('[data-ai-nav="' + CSS.escape(${JSON.stringify(controlId)}) + '"]');
      if (!control) return { injected: false, reason: "control-not-in-dom" };
      control.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
      const rect = control.getBoundingClientRect();
      const overlay = document.createElement("div");
      overlay.id = "h3-lane-negative-overlay";
      overlay.style.position = "absolute";
      overlay.style.left = (rect.left + window.scrollX) + "px";
      overlay.style.top = (rect.top + window.scrollY) + "px";
      overlay.style.width = rect.width + "px";
      overlay.style.height = rect.height + "px";
      overlay.style.zIndex = "2147483000";
      overlay.style.background = "rgba(255,0,0,0.01)";
      overlay.style.pointerEvents = "auto";
      document.body.appendChild(overlay);
      return { injected: true, overlay_rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height } };
    })()`);
    const overlapped = await hitTest(page, controlId);
    const removed = await page.evaluate(`(() => {
      const overlay = document.getElementById("h3-lane-negative-overlay");
      if (overlay) overlay.remove();
      return !document.getElementById("h3-lane-negative-overlay");
    })()`);
    const restored = await hitTest(page, controlId);
    const pass = Boolean(injected.injected)
        && baseline.reachable === true
        && overlapped.reachable === false
        && overlapped.hitNav !== controlId
        && removed === true
        && restored.reachable === true;
    return {
        pass,
        overlapped_control: controlId,
        viewport: viewport.name,
        evidence: {
            injection: "one absolutely positioned sibling div at the control's document rect, z-index 2147483000",
            baseline,
            with_overlay: overlapped,
            restored,
            overlay_removed: removed,
            discriminating: baseline.reachable === true && overlapped.reachable === false,
        },
    };
}

// ------------------------------------------------------------------ the run

export async function runLane(options = {}) {
    const env = options.env || process.env;
    const logger = options.logger || (env.H3_LANE_DEBUG ? (line) => process.stderr.write(`[lane] ${line}\n`) : null);
    const viewports = options.viewports || LANE_VIEWPORTS;
    const result = emptyResult({ viewports });

    const ownsRoot = !options.root;
    const root = options.root
        ? ensureDir(options.root)
        : ensureDir(mkdtempSync(path.join(env.H3_LANE_TEMP_BASE || os.tmpdir(), "h3-fl2va-browser-lane-")));
    const receiptPath = options.receiptPath || path.join(root, "receipt", "lane-result.json");
    const roots = makeRoots(root);

    let cleanup = null;
    let browser = null;
    let server = null;
    try {
        // 1. Fail-closed browser discovery before anything is spawned.
        const discovery = discoverBrowser({ env, candidates: options.candidates });
        if (!discovery.path) {
            result.browser = { path: null, source: discovery.source, checked: discovery.checked };
            result.checks = [];
            return laneUnavailable(
                result,
                receiptPath,
                () => cleanupRoots(roots),
                discovery.reason,
                discovery.detail,
                { checked_paths: discovery.checked, browser_source: discovery.source },
            );
        }

        // 2. Authored inputs inside the run temp root.
        const templateFiles = {};
        const dependencySet = [];
        for (const [name, relPath] of Object.entries(options.templates || SHIPPED_TEMPLATES)) {
            const source = path.join(REPO_ROOT, relPath);
            if (!existsSync(source)) {
                return laneUnavailable(
                    result,
                    receiptPath,
                    () => cleanupRoots(roots),
                    "template-missing",
                    `the shipped FL2VA template is missing: ${relPath}`,
                );
            }
            const copy = path.join(roots.assets, `${name}.json`);
            writeFileSync(copy, readFileSync(source));
            templateFiles[name] = copy;
            dependencySet.push({ path: relPath, sha256: sha256File(source), role: `shipped-template:${name}` });
        }

        const shippedReviewFirst = JSON.parse(readFileSync(templateFiles.review_first, "utf8"));
        const shippedAutomatic = JSON.parse(readFileSync(templateFiles.automatic, "utf8"));
        const clipIds = options.clipIds || ["clip_1", "clip_2"];
        const guideDefs = options.guideDefs || [
            { key: "one", frameIdx: 100, timingMode: "fixed" },
            { key: "two", frameIdx: 131, timingMode: "pe" },
        ];
        const derived = deriveVariant(shippedReviewFirst, { clipIds, guideDefs });
        const derivedPath = path.join(roots.assets, "review-first-derived.json");
        writeFileSync(derivedPath, JSON.stringify(derived.template), "utf8");
        dependencySet.push({ path: relToRepo(derivedPath), sha256: sha256File(derivedPath), role: "derived-variant" });

        // 3. The stand-in host serves the real module, the shim, the documents and media.
        const documents = {
            "review-first": standInDocument({ templateUrl: "/assets/review-first-derived.json" }),
            automatic: standInDocument({ templateUrl: "/assets/automatic.json" }),
        };
        server = await startStandIn({ roots, documents, templates: {
            "review-first-derived": derivedPath,
            automatic: templateFiles.automatic,
        } });
        const productPath = path.join(REPO_ROOT, PRODUCT_MODULE);
        const shimPath = path.join(REPO_ROOT, HOST_SHIM);
        if (!existsSync(shimPath)) {
            return laneUnavailable(
                result,
                receiptPath,
                async () => {
                    await server.close();
                    return cleanupRoots(roots);
                },
                "host-shim-missing",
                `the host shim is missing: ${HOST_SHIM} (the real product module cannot be hosted)`,
            );
        }
        for (const [file, role] of [[productPath, "product-module"], [shimPath, "host-shim"]]) {
            if (existsSync(file)) dependencySet.push({ path: relToRepo(file), sha256: sha256File(file), role });
        }
        for (const [name, html] of Object.entries(documents)) {
            const file = path.join(roots.page, `${name}.html`);
            dependencySet.push({ path: relToRepo(file), sha256: sha256File(file), role: `stand-in-document:${name}` });
        }
        result.dependency_set = dependencySet;
        result.standin_url = `${server.origin}/page/review-first.html`;

        // 4. One browser, one profile inside the temp root.
        browser = await launchBrowser({ browserPath: discovery.path, roots });
        const credentials = credentialKeysIn(browser.env);
        const profileMarker = profileWasUsed(roots.profile);
        const navigations = [];
        const allPageErrors = [];
        result.browser = {
            path: discovery.path,
            source: discovery.source,
            product: browser.version?.product || null,
            protocol_version: browser.version?.protocolVersion || null,
            user_agent: browser.version?.userAgent || null,
            pid: browser.child.pid,
            debugging_port: browser.port,
            isolated_env: {
                temp: roots.tmp,
                home: roots.user,
                cache: roots.cache,
                profile: roots.profile,
                // Chrome 158 refuses remote debugging when the OS profile variables are
                // redirected; they are inherited, and every writable path stays in the root.
                inherited_profile_variables: INHERITED_PROFILE_VARS.filter((name) => browser.env[name]),
                credential_keys: credentials,
            },
            profile_used: profileMarker,
        };

        // 5. The measured passes.
        const controls = requiredControls({ clipIds: derived.clipIds, guidesByClip: derived.guidesByClip });
        const viewportRuns = [];
        for (const viewport of viewports) {
            const page = await openPage(browser.client, {
                url: `${server.origin}/page/review-first.html`,
                viewport,
                logger,
            });
            navigations.push(...page.requests);
            const measured = await measureViewport({
                client: browser.client,
                page,
                viewport,
                controls,
                expectMode: "review_first",
            });
            // R1-B2: the head arrival channel, measured on the real module before any payload
            // is published (so the arrival readback's own unbound answer is what is observed),
            // then seated with one execution payload, which is the path that mints the token.
            const headArrival = await measureHeadArrival({
                client: browser.client,
                page,
                viewport,
                clipId: derived.clipIds[0],
            });
            const invariants = await measureInvariants({
                client: browser.client,
                page,
                viewport,
                clipId: derived.clipIds[0],
            });
            viewportRuns.push({ viewport, page, measured, invariants, headArrival });
            result.checks.push(...measured.checks, ...headArrival.checks, ...invariants.checks);
            result.head_arrival = result.head_arrival || [];
            result.head_arrival.push({
                viewport: viewport.name,
                arrival: headArrival.arrival,
                seated_head: headArrival.seated,
                declared: headArrival.declared,
            });
            allPageErrors.push(...page.pageErrors);
        }

        // 6. Automatic: the authored mode plus the closed state cycle.
        const automaticViewport = viewports[0];
        const automaticPage = await openPage(browser.client, {
            url: `${server.origin}/page/automatic.html`,
            viewport: automaticViewport,
            logger,
        });
        navigations.push(...automaticPage.requests);
        if (automaticPage.boot.ready) {
            const autoMode = await automaticPage.evaluate(`(() => {
              const select = document.querySelector('[data-ai-nav="extender.prompt-enhancement.mode"]');
              return select ? { value: select.value, label: (select.selectedOptions[0] || {}).textContent || "" } : null;
            })()`);
            result.checks.push({
                id: "automatic-authored-mode",
                name: "the Automatic graph opens in Automatic with its expected label",
                viewport: automaticViewport.name,
                status: autoMode && autoMode.value === "automatic" && autoMode.label === "Automatic" ? "pass" : "fail",
                pass: Boolean(autoMode && autoMode.value === "automatic" && autoMode.label === "Automatic"),
                evidence: { mode: autoMode },
            });
            const closure = await measureAutomaticClosure({ page: automaticPage, viewport: automaticViewport });
            result.checks.push(...closure.checks);
            result.automatic = {
                observed: closure.observed,
                unqualified_member_probe: closure.unqualified_member_probe,
                unqualified_member_qualified: closure.unqualified_member_qualified,
                closed_members: closure.closed_members,
            };
        } else {
            result.checks.push({
                id: "automatic-authored-mode",
                name: "the Automatic graph opens in Automatic with its expected label",
                viewport: automaticViewport.name,
                status: "fail",
                pass: false,
                evidence: { boot_error: automaticPage.boot.error || null, page_errors: automaticPage.pageErrors },
            });
        }
        allPageErrors.push(...automaticPage.pageErrors);

        // 7. The permanent controlled negative overlay, at the narrow viewport.
        const negativeViewport = viewports[viewports.length - 1];
        const negativePage = await openPage(browser.client, {
            url: `${server.origin}/page/review-first.html`,
            viewport: negativeViewport,
            logger,
        });
        navigations.push(...negativePage.requests);
        if (negativePage.boot.ready) {
            result.negative_control = await runNegativeControl({
                page: negativePage,
                viewport: negativeViewport,
                controlId: "extender.prompt-enhancement.prepare",
            });
        } else {
            result.negative_control = {
                pass: false,
                overlapped_control: "extender.prompt-enhancement.prepare",
                viewport: negativeViewport.name,
                evidence: { boot_error: negativePage.boot.error || null },
            };
        }
        allPageErrors.push(...negativePage.pageErrors);

        // 8. Confinement evidence.
        const loopbackOnly = navigations.every((url) => url.startsWith(server.origin)
            || url === "about:blank"
            || url.startsWith("data:")
            || url.startsWith("blob:"));
        const outsideLoopback = navigations.filter((url) => !(url.startsWith(server.origin)
            || url === "about:blank" || url.startsWith("data:") || url.startsWith("blob:")));
        result.confinement = {
            temp_root: roots.root,
            profile_dir: roots.profile,
            user_dir: roots.user,
            cache_dir: roots.cache,
            temp_dir: roots.tmp,
            paths_inside_temp_root: [roots.profile, roots.user, roots.cache, roots.tmp, roots.page, roots.assets]
                .every((dir) => underRoot(roots.root, dir)),
            loopback_only: loopbackOnly,
            outside_loopback_requests: outsideLoopback,
            request_count: navigations.length,
            screenshot_taken: false,
            credential_keys_in_child_env: credentials,
            browser_pid: browser.child.pid,
            server_port: server.port,
        };
        result.checks.push({
            id: "confinement",
            name: "the lane's roots stay inside the run temp root and the browser talks only to loopback",
            viewport: null,
            status: (result.confinement.paths_inside_temp_root && loopbackOnly && credentials.length === 0) ? "pass" : "fail",
            pass: result.confinement.paths_inside_temp_root && loopbackOnly && credentials.length === 0,
            evidence: result.confinement,
        });
        result.page_errors = allPageErrors;

        // 9. Close every page target, the browser and the server; then remove the
        // browser-owned temp tree (the receipt the caller named survives).
        for (const run of viewportRuns) await run.page.close();
        await automaticPage.close();
        await negativePage.close();
        const exit = await stopBrowser(browser);
        await server.close();
        server = null;
        const cleaned = cleanupRoots(roots);
        result.cleaned = {
            ...cleaned,
            browser_pid_alive: isAlive(browser.child.pid),
            browser_exit_code: exit,
        };
        result.pass = result.checks.length > 0
            && result.checks.every((check) => check.pass)
            && result.negative_control.pass === true
            && result.confinement.paths_inside_temp_root
            && loopbackOnly
            && credentials.length === 0
            && !isAlive(browser.child.pid);
        for (const run of viewportRuns) run.page = null;
        return writeReceipt(result, receiptPath);
    } catch (error) {
        result.unavailable = { reason: "lane-error", detail: String((error && error.stack) || error) };
        result.pass = false;
        result.checks = (result.checks || []).concat([{
            id: "lane-error",
            name: "the lane completed",
            viewport: null,
            status: "fail",
            pass: false,
            evidence: { error: String((error && error.message) || error) },
        }]);
        if (browser) await stopBrowser(browser).catch(() => {});
        if (server) await server.close().catch(() => {});
        result.cleaned = cleanupRoots(roots);
        return writeReceipt(result, receiptPath);
    }
}

export function cleanupRoots(roots) {
    return {
        profile_removed: removeTree(roots.profile),
        user_removed: removeTree(roots.user),
        cache_removed: removeTree(roots.cache),
        tmp_removed: removeTree(roots.tmp),
        page_removed: removeTree(roots.page),
        assets_removed: removeTree(roots.assets),
        receipt_kept: existsSync(roots.receipt),
        temp_root_kept: existsSync(roots.root),
    };
}

export async function stopBrowser(browser) {
    try {
        await browser.client.send("Browser.close").catch(() => {});
    } catch (_) {
        // the browser may already be gone
    }
    browser.client.close();
    const exited = await Promise.race([
        browser.exited,
        sleep(5000).then(() => "timeout"),
    ]);
    if (isAlive(browser.child.pid)) killTree(browser.child.pid);
    await waitFor(() => !isAlive(browser.child.pid), { timeout: 10000, label: "the browser process tree to exit" }).catch(() => {});
    return exited;
}

export default {
    runLane, discoverBrowser, launchBrowser, openPage, LANE_VERSION, LANE_VIEWPORTS,
};
