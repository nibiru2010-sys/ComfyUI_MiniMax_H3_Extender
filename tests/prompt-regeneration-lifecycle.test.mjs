import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

// The prompt-only submission and its in-flight lifecycle are exercised through the real
// module inside a stubbed DOM and a stubbed host: no browser, no ComfyUI server, no
// provider, no GPU and no network. Every HTTP/API interaction is a local stub.
const source = readFileSync(
    process.env.H3_EXTENDER_SOURCE || new URL("../web/extender.js", import.meta.url),
    "utf8",
).replace(/^import .*;\r?\n/gm, "");

const MODE = "extender.prompt-enhancement.mode";
// The real user-facing Approve control, not a hidden mirror: its `disabled` state is what
// the lifecycle oracle observes.
const APPROVE = "extender.prompt-enhancement.approve";
// The proposal text lives on the per-card review blocks; this is the manifest id prefix the
// card builder gives each of them (`extender.clip.<clipId>.enhanced-prompt`).
const CARD_REVIEW_SUFFIX = ".enhanced-prompt";

const IDENTITY = "sha256:5d41402abc4b2a76b9719d911017c592";
const ENTRIES = [
    { clip_id: "clip_1", label: "Opening", prompt: "Wide establishing shot of a quiet harbour at dawn." },
    { clip_id: "clip_2", label: "Approach", prompt: "Slow push-in towards the moored boat." },
];

// The private sink contract the backend advertises (h3_prompt_sink.py) and the Extender's
// own RETURN_NAMES index 3 (`status`, a STRING output).
const SINK_ID = "h3_prompt_only_sink";
const SINK_CLASS = "MiniMaxH3PromptSink";
const EXTENDER_ID = "7";

// ---------------------------------------------------------------- DOM stubs

function makeElement(tag = "div") {
    const element = {
        tagName: String(tag || "div").toUpperCase(),
        dataset: {},
        attributes: {},
        style: { setProperty() {}, removeProperty() {} },
        children: [],
        listeners: {},
        value: "",
        textContent: "",
        checked: false,
        disabled: false,
        open: false,
        files: [],
        scrollTop: 0,
        scrollLeft: 0,
        scrollWidth: 0,
        clientWidth: 0,
        clientHeight: 0,
        isConnected: false,
        append(...nodes) {
            for (const node of nodes) element.children.push(node);
        },
        appendChild(node) {
            element.children.push(node);
            return node;
        },
        insertBefore(node) {
            element.children.push(node);
            return node;
        },
        prepend(node) {
            element.children.unshift(node);
        },
        replaceChildren(...nodes) {
            element.children = [...nodes];
        },
        addEventListener(type, handler) {
            (element.listeners[type] ||= []).push(handler);
        },
        removeEventListener(type, handler) {
            element.listeners[type] = (element.listeners[type] || []).filter((item) => item !== handler);
        },
        dispatch(type, event = {}) {
            const results = [];
            for (const handler of element.listeners[type] || []) {
                results.push(handler({ preventDefault() {}, stopPropagation() {}, target: element, ...event }));
            }
            return results;
        },
        setAttribute(name, value) {
            element.attributes[String(name)] = String(value);
        },
        getAttribute(name) {
            return Object.prototype.hasOwnProperty.call(element.attributes, String(name))
                ? element.attributes[String(name)]
                : null;
        },
        querySelectorAll() {
            return [];
        },
        querySelector() {
            return null;
        },
        closest() {
            return null;
        },
        focus() {},
        blur() {},
        click() {},
        remove() {},
        setSelectionRange() {},
        getBoundingClientRect() {
            return { width: 0, height: 0, top: 0, left: 0, right: 0, bottom: 0 };
        },
        classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    };
    return element;
}

function makeDocument() {
    return {
        head: makeElement("head"),
        activeElement: null,
        createElement(tag) {
            return makeElement(tag);
        },
        createTextNode(text) {
            const node = makeElement("#text");
            node.textContent = String(text);
            return node;
        },
        // A truthy result keeps the module's CSS-injection IIFE inert.
        getElementById() {
            return {};
        },
        querySelector() {
            return null;
        },
    };
}

function walk(element, visit) {
    if (!element || typeof element !== "object") return;
    visit(element);
    const children = Array.isArray(element.children) ? element.children : [];
    for (const child of children) walk(child, visit);
}

// ---------------------------------------------------------------- fixture

function clip(id, seed = 10, seed_mode = "increment", validated = false) {
    return { id, name: `${id} card`, seed_mode, seed, validated, prompt: `${id} card prompt` };
}

async function fixture(options = {}) {
    const clips = options.clips || [clip("clip_1"), clip("clip_2")];
    const enhancementMode = options.enhancementMode || "review_first";
    const initialApproval = options.approval || "";
    const listeners = {};
    let extension;
    let promptSequence = 0;

    // Everything the host would own: the queue/history it reports, the serialized graph it
    // hands back, the submissions it receives and the requests the client makes.
    const host = {
        queue: { queue_running: [], queue_pending: [] },
        history: {},
        workflow: {
            nodes: [{ id: 7, type: "MiniMaxH3Extender", widgets_values: ["{}", "", "review_first", ""] }],
            links: [],
        },
        apiPrompt: {
            [EXTENDER_ID]: {
                class_type: "MiniMaxH3Extender",
                inputs: {
                    clips_json: "{}",
                    enhancement_mode: enhancementMode,
                    enhancement_approval: "",
                },
            },
        },
        submissions: [],
        requests: [],
        queuePromptImpl: null,
    };

    // The host's serialized API copy: a fresh object every call, by reference for the saved
    // workflow so a mutation of it would be observable.
    const apiCopy = () => ({
        workflow: host.workflow,
        output: JSON.parse(JSON.stringify(host.apiPrompt)),
    });

    const app = {
        registerExtension(value) {
            extension = value;
        },
        graph: null,
        // The pinned frontend's serializer is `async graphToPrompt()`. The stub keeps that
        // exact shape, so reading `{workflow, output}` off the returned Promise fails here
        // exactly as it does in a real browser.
        async graphToPrompt() {
            return apiCopy();
        },
    };

    const api = {
        clientId: options.clientId === undefined ? "client-abc" : options.clientId,
        apiURL(value) {
            return value;
        },
        addEventListener(type, handler) {
            (listeners[type] ||= []).push(handler);
        },
        async queuePrompt(number, payload, submissionOptions) {
            host.submissions.push({
                number,
                payload,
                options: submissionOptions,
                clientId: api.clientId,
            });
            if (host.queuePromptImpl) return host.queuePromptImpl(number, payload, submissionOptions);
            promptSequence += 1;
            return { prompt_id: `prompt-${promptSequence}`, number: promptSequence, node_errors: {} };
        },
        async fetchApi(route) {
            host.requests.push(String(route));
            if (String(route) === "/queue") {
                return { ok: true, json: async () => JSON.parse(JSON.stringify(host.queue)) };
            }
            const match = /^\/history\/(.+)$/.exec(String(route));
            const promptId = match ? decodeURIComponent(match[1]) : "";
            return {
                ok: true,
                json: async () => (host.history[promptId]
                    ? { [promptId]: JSON.parse(JSON.stringify(host.history[promptId])) }
                    : {}),
            };
        },
    };
    app.api = api;

    const context = vm.createContext({
        app,
        api,
        window: { addEventListener() {} },
        document: makeDocument(),
        requestAnimationFrame() {},
        setTimeout,
        clearTimeout,
        alert() {},
        URL,
        console,
        Set,
        Map,
        JSON,
        fetch: async () => ({ ok: true, json: async () => ({ ok: true }) }),
    });
    vm.runInContext(source, context);
    // Layout, workflow capture and native-widget helpers are unrelated to the submission
    // lifecycle and are stubbed exactly like the existing fixtures.
    vm.runInContext(`
        installInvalidationHooks = () => {};
        wrapResolutionWidgetCallbacks = () => {};
        refreshLoraNames = () => {};
        syncResolutionMirror = () => {};
        syncDomHeight = () => {};
    `, context);

    class Node {
        constructor() {
            this.properties = {};
            this.size = [1400, 900];
            this.widgets = [
                {
                    name: "clips_json",
                    value: JSON.stringify({
                        version: 2,
                        generation_mode: "ref2va",
                        motion_context: true,
                        clips,
                        mode_clips: { ref2va: clips, fl2va: [clip("inactive")] },
                    }),
                },
                { name: "refs_json", value: "{}" },
                { name: "generation_mode", value: "ref2va" },
                { name: "motion_context", value: true },
                { name: "enhancement_mode", value: enhancementMode },
                { name: "scene_brief", value: "" },
                { name: "enhancement_system_prompt", value: "" },
                { name: "enhancement_model", value: "" },
                { name: "enhancement_refresh", value: 0 },
                { name: "enhancement_approval", value: initialApproval },
            ];
            this.graph = { change() {}, setDirtyCanvas() {} };
        }

        addDOMWidget() {
            return {};
        }
    }

    await extension.beforeRegisterNodeDef(Node, { name: "MiniMaxH3Extender" });
    const node = new Node();
    node.id = Number(EXTENDER_ID);
    node.comfyClass = "MiniMaxH3Extender";
    context.node = node;
    // The node is a member of the live graph, exactly as ComfyUI keeps it.
    app.graph = { _nodes: [node], setDirtyCanvas() {} };
    vm.runInContext("buildUi(node); updateHidden(node, node.__h3Extender)", context, { filename: "fixture" });
    // The terminal execution listeners and the transport listeners live in the extension's
    // setup() hook, exactly as they do in ComfyUI. Registering them does nothing until a
    // frame arrives.
    extension.setup();
    vm.runInContext("render = () => {}", context);

    const widget = (name) => node.widgets.find((entry) => entry.name === name);
    const jsonWidget = widget("clips_json");
    const runtime = () => node.__h3Extender;
    const enhancement = () => node.__h3Extender.enhancement;
    const registry = () => node.__h3Extender.enhancementInFlight;

    function byNav(id) {
        let found = null;
        walk(runtime().root, (element) => {
            if (!found && element.dataset && element.dataset.aiNav === id) found = element;
        });
        return found;
    }

    function emit(type, detail) {
        for (const handler of listeners[type] || []) handler({ type, detail });
    }

    return {
        node,
        app,
        api,
        host,
        context,
        extension,
        apiCopy,
        runtime,
        enhancement,
        widget,
        jsonWidget,
        byNav,
        emit,
        statusText() {
            return runtime().enhancementStatusSpan.textContent;
        },
        noticeText() {
            return runtime().enhancementNotice ? runtime().enhancementNotice.textContent : "";
        },
        // One card's own review block, by its manifest id: the surface the user reads.
        reviewText(clipId) {
            const block = byNav(`extender.clip.${clipId}${CARD_REVIEW_SUFFIX}`);
            return block ? String(block.textContent ?? "") : null;
        },
        // Every card review block's text, in card order: the region's published proposal
        // text on the real surface (no hidden mirror is consulted).
        previewText() {
            const texts = [];
            walk(runtime().root, (element) => {
                const id = String(element?.dataset?.aiNav || "");
                if (id.startsWith("extender.clip.") && id.endsWith(CARD_REVIEW_SUFFIX)) {
                    texts.push(String(element.textContent ?? ""));
                }
            });
            return texts.join("\n");
        },
        run(code) {
            return vm.runInContext(code, context, { filename: "driver" });
        },
        // The module's own entry point, driven from inside the vm context.
        submit(kind = "prepare", scope = "all") {
            return vm.runInContext(
                `submitPromptOnlyAction(node, node.__h3Extender, ${JSON.stringify(kind)}, ${JSON.stringify(scope)})`,
                context,
                { filename: "driver" },
            );
        },
        idle() {
            // Flush the module's own serialized reconciliation: a no-op scheduled through
            // the production entry point resolves once every queued task has settled.
            return vm.runInContext("scheduleEnhancementReconcile(() => undefined)", context, { filename: "driver" });
        },
        inFlightKeys() {
            const map = registry();
            return map ? Array.from(map.keys()) : [];
        },
        record(promptId) {
            const map = registry();
            return map ? map.get(promptId) : undefined;
        },
        // The ordinary manual-run payload path: no submission, no transport identity.
        publish(info) {
            node.onExecuted({
                h3_extender_state: [{
                    generation_mode: "ref2va",
                    clips_json: jsonWidget.value,
                    generated: [],
                    ...info,
                }],
            });
        },
        readyProposal() {
            this.publish({
                enhancement_mode: "review_first",
                enhancement_status: "ready",
                enhancement_identity: IDENTITY,
                enhancement_entries: ENTRIES,
            });
        },
        // One host `executed` frame for this node, correlated to the record by prompt id.
        executed(promptId, extra = {}) {
            const record = this.record(promptId);
            emit("executed", {
                node: node.id,
                prompt_id: promptId,
                output: {
                    h3_extender_state: [{
                        enhancement_status: "ready",
                        enhancement_identity: IDENTITY,
                        enhancement_entries: ENTRIES,
                        enhancement_request_id: record ? record.nonce : "",
                        ...extra,
                    }],
                },
            });
        },
        executeCarrier(promptId) {
            const call = host.submissions[host.submissions.length - 1];
            return JSON.parse(call.payload.output[EXTENDER_ID].inputs.enhancement_approval);
        },
        // ComfyUI's own Queue: drains beforeQueued, records the serialized approval carrier
        // and clips payload, then drains afterQueued — the host's exact order.
        queue() {
            jsonWidget.beforeQueued?.({ isPartialExecution: false });
            const approval = widget("enhancement_approval").value;
            const submitted = JSON.parse(jsonWidget.value);
            jsonWidget.afterQueued({ isPartialExecution: false });
            return { approval, clips: submitted.clips, payload: submitted };
        },
        state() {
            return JSON.parse(jsonWidget.value);
        },
    };
}

// ---------------------------------------------------------------- 1. client-id gate

test("no prompt-only pass is submitted before the host supplies a client id", async () => {
    const f = await fixture({ clientId: "" });

    assert.equal(await f.submit("prepare", "all"), false);
    assert.equal(f.host.submissions.length, 0, "an empty client id never submits");
    assert.ok(String(f.noticeText()).length > 0, "the refusal is visible");

    // The host assigns its sid from the websocket `status` frame; that wakes the
    // deferred action instead of minting or posting an empty id.
    f.api.clientId = "client-xyz";
    f.emit("status", { exec_info: { queue_remaining: 0 } });
    await f.idle();

    assert.equal(f.host.submissions.length, 1, "exactly one submission once the id exists");
    assert.equal(f.host.submissions[0].clientId, "client-xyz");
    assert.equal(f.host.submissions[0].clientId, f.api.clientId);
});

// ---------------------------------------------------------------- 2. submission shape

test("a Prepare action submits one prompt-only pass with the sink as the only target", async () => {
    const f = await fixture();
    const workflowBefore = JSON.stringify(f.host.workflow);
    const widgetsBefore = JSON.stringify(f.node.widgets.map((entry) => entry.value));
    const clipsBefore = f.jsonWidget.value;

    assert.equal(await f.submit("prepare", "all"), true);

    const call = f.host.submissions[0];
    assert.equal(f.host.submissions.length, 1);
    assert.equal(call.number, 0);
    assert.deepEqual(JSON.parse(JSON.stringify(call.options)), { partialExecutionTargets: [SINK_ID] });
    assert.deepEqual(Object.keys(call.payload.output).sort(), [EXTENDER_ID, SINK_ID].sort());

    const sinks = Object.values(call.payload.output).filter((entry) => entry.class_type === SINK_CLASS);
    assert.equal(sinks.length, 1, "exactly one private sink node");
    assert.deepEqual(JSON.parse(JSON.stringify(sinks[0].inputs)), { state: [EXTENDER_ID, 3] },
        "the sink consumes the Extender's status output (index 3)");

    const envelope = JSON.parse(call.payload.output[EXTENDER_ID].inputs.enhancement_approval);
    assert.equal(envelope.kind, "prepare");
    assert.equal(envelope.scope, "all");
    assert.ok(String(envelope.nonce || "").length > 0);
    assert.deepEqual(Object.keys(envelope).sort(), ["kind", "nonce", "scope"]);

    // The API copy is the only place the action exists: the saved workflow, every widget
    // value and the clips payload are byte-identical to before the click.
    assert.equal(JSON.stringify(f.host.workflow), workflowBefore, "the saved workflow is untouched");
    assert.equal(JSON.stringify(f.node.widgets.map((entry) => entry.value)), widgetsBefore,
        "every widgets_values entry is untouched");
    assert.equal(f.jsonWidget.value, clipsBefore);
    assert.equal(JSON.stringify(f.host.workflow).includes(SINK_ID), false, "no sink in the workflow");
    assert.equal(f.widget("enhancement_approval").value, "", "the native carrier stays empty");
});

// ---------------------------------------------------------------- 3. regenerate scopes

test("clip and all regenerate actions carry their own scope and a distinct nonce", async () => {
    const f = await fixture();

    assert.equal(await f.submit("regenerate", "clip_1"), true);
    assert.deepEqual(f.inFlightKeys(), ["prompt-1"]);
    const one = f.executeCarrier("prompt-1");
    assert.equal(one.kind, "regenerate");
    assert.equal(one.scope, "clip_1");
    f.executed("prompt-1");
    assert.deepEqual(f.inFlightKeys(), [], "the first pass is released before the next click");

    assert.equal(await f.submit("regenerate", "all"), true);
    assert.deepEqual(f.inFlightKeys(), ["prompt-2"], "the returned prompt id keys the new record");
    const all = f.executeCarrier("prompt-1");
    assert.equal(all.kind, "regenerate");
    assert.equal(all.scope, "all");
    assert.notEqual(one.nonce, all.nonce);

    // While that record is in flight no further queue submission happens.
    assert.equal(await f.submit("prepare", "all"), false);
    assert.equal(f.host.submissions.length, 2);
    assert.deepEqual(f.inFlightKeys(), ["prompt-2"]);
});

// ---------------------------------------------------------------- 4. queued state

test("the prompt id keys the record, and the region shows queued then preparing", async () => {
    const f = await fixture();
    f.readyProposal();
    assert.equal(f.byNav(APPROVE).disabled, false, "Approve is enabled by a ready proposal");

    assert.equal(await f.submit("prepare", "all"), true);
    assert.deepEqual(f.inFlightKeys(), ["prompt-1"]);
    const record = f.record("prompt-1");
    assert.equal(record.kind, "prepare");
    assert.equal(record.scope, "all");
    assert.equal(record.nodeId, EXTENDER_ID);
    assert.equal(f.byNav(APPROVE).disabled, true, "Approve is disabled while the refresh is in flight");

    // A second click cannot start a second submission, and Approve is refused at the action
    // level too rather than only through its disabled button.
    assert.equal(await f.submit("prepare", "all"), false);
    assert.equal(await f.run("submitEnhancementApproval(node, node.__h3Extender)"), false);
    assert.equal(f.host.submissions.length, 1);

    // The host reports it pending behind other work.
    f.host.queue = { queue_running: [], queue_pending: [[1, "prompt-1", {}, {}, []]] };
    f.emit("status", { exec_info: { queue_remaining: 1 } });
    await f.idle();
    assert.equal(f.enhancement().status, "queued");
    assert.ok(f.statusText().includes("Queued"), f.statusText());

    // Now it is the running prompt.
    f.host.queue = { queue_running: [[1, "prompt-1", {}, {}, []]], queue_pending: [] };
    f.emit("status", { exec_info: { queue_remaining: 1 } });
    await f.idle();
    assert.equal(f.enhancement().status, "preparing");
    assert.equal(f.statusText(), "Preparing prompts…");
    assert.deepEqual(f.inFlightKeys(), ["prompt-1"], "the queue sync releases nothing on its own");
});

// ---------------------------------------------------------------- 5. release conditions

test("(a) a correlated executed frame publishes the proposal and releases exactly once", async () => {
    const f = await fixture();
    await f.submit("prepare", "all");

    f.executed("prompt-1");
    assert.equal(f.enhancement().status, "ready");
    assert.equal(f.enhancement().identity, IDENTITY);
    assert.deepEqual(f.inFlightKeys(), []);
    assert.ok(f.previewText().includes(ENTRIES[0].prompt));
    // The published text reaches the user-facing surface: each card's own review block
    // carries its exact proposal entry, so a regression in the card review text is caught.
    assert.equal(f.reviewText("clip_1"), ENTRIES[0].prompt);
    assert.equal(f.reviewText("clip_2"), ENTRIES[1].prompt);
    // Approve is gated by the real control, and no hidden mirror stands in for either the
    // proposal text or the Approve state.
    assert.equal(f.byNav(APPROVE).tagName, "BUTTON");
    assert.equal(f.byNav(APPROVE).disabled, false);
    assert.equal(f.byNav("extender.prompt-enhancement.prompts"), null,
        "the proposal text has no hidden mirror");
    assert.equal(f.byNav("extender.prompt-enhancement.approve-generate"), null,
        "the Approve state has no hidden mirror");

    // The same frame again releases nothing and submits nothing.
    f.executed("prompt-1");
    assert.equal(f.host.submissions.length, 1);
    assert.deepEqual(f.inFlightKeys(), []);
});

// ---------------------------------------------------------------- 5a. out-of-date kept proposal

// A no-write prompt-only pass over a moved base keeps the reviewed proposal (R2-B1) but it is
// out of date (R2-N4): the node publishes the kept identity, the kept entries and the `stale`
// status with its categories. The region must keep the reviewed text readable while closing
// Approve at both layers - the control and the action - because the server refuses a stale
// identity. The reviewed-but-current payload of the same shape stays approvable, which is what
// makes the status token, not the identity, the load-bearing gate.
test("(a2) an out-of-date kept proposal stays readable and never enables Approve", async () => {
    const f = await fixture();
    f.readyProposal();
    assert.equal(f.enhancement().status, "ready");
    assert.equal(f.byNav(APPROVE).disabled, false, "a current proposal is approvable");
    assert.equal(f.reviewText("clip_1"), ENTRIES[0].prompt);

    // The payload of a no-write pass whose kept record no longer matches the recomputed base.
    const outOfDate = {
        enhancement_mode: "review_first",
        enhancement_status: "stale",
        enhancement_identity: IDENTITY,
        enhancement_entries: ENTRIES,
        enhancement_change_categories: ["brief"],
        enhancement_message: "The current proposal is out of date: brief.",
    };
    f.publish(outOfDate);

    assert.equal(f.enhancement().status, "stale", "the region reports out of date, not ready");
    assert.equal(f.enhancement().identity, IDENTITY, "the kept identity is still shown");
    assert.deepEqual(Array.from(f.enhancement().changeCategories), ["brief"]);
    // Approve is closed at both layers: the control and the action itself.
    assert.equal(f.byNav(APPROVE).disabled, true,
        "Approve is disabled for an out-of-date proposal");
    assert.equal(f.run("enhancementApproveAllowed(node.__h3Extender)"), false);
    assert.equal(await f.run("submitEnhancementApproval(node, node.__h3Extender)"), false);
    assert.equal(f.host.submissions.length, 0, "an out-of-date approval never queues");
    // The reviewed text stays on the user-facing card surface and reads as out of date.
    assert.equal(f.reviewText("clip_1"), ENTRIES[0].prompt);
    assert.equal(f.reviewText("clip_2"), ENTRIES[1].prompt);
    assert.ok(f.statusText().toLowerCase().includes("out of date"), f.statusText());
    assert.ok(f.statusText().includes("brief"), f.statusText());

    // The neighbouring empty-eligible case that keeps a *current* proposal stays approvable:
    // the gate is the payload's status token, not the presence of entries and an identity.
    f.publish({
        enhancement_mode: "review_first",
        enhancement_status: "ready",
        enhancement_identity: IDENTITY,
        enhancement_entries: ENTRIES,
        enhancement_message: "No clip is eligible (every clip is Validated), so there is nothing to prepare. The current proposal is unchanged.",
    });
    assert.equal(f.byNav(APPROVE).disabled, false,
        "a current kept proposal is still approvable");
    await f.submit("prepare", "all");
    assert.equal(f.host.submissions.length, 1, "a current proposal can be prepared from again");
    f.executed("prompt-1");
    assert.equal(f.byNav(APPROVE).disabled, false);
});

test("(b) an execution error settles only the matching record", async () => {
    const f = await fixture();
    await f.submit("prepare", "all");

    f.emit("execution_error", {
        node_id: Number(EXTENDER_ID),
        prompt_id: "prompt-1",
        exception_message: "Prompt enhancement needs OPENAI_API_KEY.",
    });
    assert.equal(f.enhancement().status, "error");
    assert.ok(f.statusText().includes("OPENAI_API_KEY"), f.statusText());
    assert.deepEqual(f.inFlightKeys(), []);
    assert.equal(f.host.submissions.length, 1);

    // A repeat for the same prompt is a no-op.
    f.emit("execution_error", { node_id: Number(EXTENDER_ID), prompt_id: "prompt-1", exception_message: "again" });
    assert.equal(f.enhancement().status, "error");
    assert.equal(f.host.submissions.length, 1);
});

test("(c) an interrupt releases the record and keeps a prepared proposal reviewable", async () => {
    const f = await fixture();
    f.readyProposal();
    await f.submit("prepare", "all");

    f.emit("execution_interrupted", { node_id: Number(EXTENDER_ID), prompt_id: "prompt-1" });
    assert.equal(f.enhancement().status, "ready", "the prepared proposal survives the interrupt");
    assert.equal(f.byNav(APPROVE).disabled, false);
    assert.deepEqual(f.inFlightKeys(), []);
    assert.equal(f.host.submissions.length, 1);

    // Without a prepared proposal the region returns to its idle entry state.
    const bare = await fixture();
    await bare.submit("prepare", "all");
    bare.emit("execution_interrupted", { node_id: Number(EXTENDER_ID), prompt_id: "prompt-1" });
    assert.equal(bare.enhancement().status, "idle");
    assert.equal(bare.statusText(), "Queue to prepare prompts");
    assert.ok(bare.noticeText().length > 0);
    assert.equal(bare.host.submissions.length, 1);
});

test("(d) an execution success without a payload reconciles and releases as failed", async () => {
    const f = await fixture();
    f.readyProposal();
    await f.submit("prepare", "all");

    f.emit("execution_success", { prompt_id: "prompt-1" });
    await f.idle();

    assert.deepEqual(f.inFlightKeys(), []);
    assert.ok(f.host.requests.includes("/history/prompt-1"), "the frame is reconciled from history");
    // Failed, but the last valid proposal is still shown and still gated by its identity.
    assert.equal(f.enhancement().status, "ready");
    assert.equal(f.enhancement().identity, IDENTITY);
    assert.ok(f.previewText().includes(ENTRIES[0].prompt));
    assert.equal(f.byNav(APPROVE).disabled, false);
    assert.ok(f.noticeText().length > 0 && f.noticeText().length <= 320);
    assert.equal(f.host.submissions.length, 1, "no automatic retry");
});

test("(e) a prompt in neither queue list is reconciled and released", async () => {
    const f = await fixture();
    await f.submit("prepare", "all");

    f.host.queue = { queue_running: [], queue_pending: [] };
    f.emit("status", { exec_info: { queue_remaining: 0 } });
    await f.idle();

    assert.ok(f.host.requests.includes("/history/prompt-1"));
    assert.deepEqual(f.inFlightKeys(), []);
    assert.notEqual(f.enhancement().status, "preparing");
    assert.notEqual(f.enhancement().status, "queued");
    assert.equal(f.host.submissions.length, 1);
});

// ---------------------------------------------------------------- 6. history reconciliation

test("(f) a reconnect publishes a dropped frame's payload read from /history", async () => {
    const f = await fixture();
    await f.submit("prepare", "all");
    const { nonce } = f.record("prompt-1");
    f.host.history["prompt-1"] = {
        outputs: {
            [EXTENDER_ID]: {
                h3_extender_state: [{
                    enhancement_status: "ready",
                    enhancement_identity: IDENTITY,
                    enhancement_entries: ENTRIES,
                    enhancement_request_id: nonce,
                }],
            },
        },
    };

    f.emit("reconnected");
    await f.idle();

    assert.equal(f.enhancement().status, "ready");
    assert.equal(f.enhancement().identity, IDENTITY);
    assert.deepEqual(f.inFlightKeys(), []);
    assert.equal(f.host.submissions.length, 1, "a reconnect never re-submits");
});

test("(f) a reconnect with no stored payload releases as failed and keeps the proposal", async () => {
    const f = await fixture();
    f.readyProposal();
    await f.submit("prepare", "all");
    f.host.history["prompt-1"] = { outputs: {} };

    f.emit("reconnected");
    await f.idle();

    assert.deepEqual(f.inFlightKeys(), []);
    assert.equal(f.enhancement().status, "ready", "reviewable rather than stuck preparing");
    assert.equal(f.enhancement().identity, IDENTITY, "approval is still gated by the current identity");
    assert.ok(f.previewText().includes(ENTRIES[0].prompt), "the last valid proposal is kept");
    assert.ok(f.noticeText().length > 0);
    assert.equal(f.host.submissions.length, 1);
});

// ---------------------------------------------------------------- 7. correlation

test("late and foreign payloads change nothing and release nothing", async () => {
    const f = await fixture();
    f.readyProposal();
    await f.submit("prepare", "all");
    const { nonce } = f.record("prompt-1");

    // A frame for a different transport prompt id.
    f.emit("executed", {
        node: Number(EXTENDER_ID),
        prompt_id: "someone-elses-prompt",
        output: {
            h3_extender_state: [{
                enhancement_status: "ready",
                enhancement_identity: "sha256:ffffffffffffffffffffffffffffffff",
                enhancement_entries: [{ clip_id: "clip_9", label: "", prompt: "foreign prompt" }],
                enhancement_request_id: nonce,
            }],
        },
    });
    assert.equal(f.enhancement().identity, IDENTITY, "a foreign frame publishes nothing");
    assert.deepEqual(f.inFlightKeys(), ["prompt-1"], "a foreign frame releases nothing");

    // The right prompt id with another run's request identity (the silent cache hit).
    f.emit("executed", {
        node: Number(EXTENDER_ID),
        prompt_id: "prompt-1",
        output: {
            h3_extender_state: [{
                enhancement_status: "ready",
                enhancement_identity: "sha256:ffffffffffffffffffffffffffffffff",
                enhancement_entries: [{ clip_id: "clip_9", label: "", prompt: "another run" }],
                enhancement_request_id: "another-run-nonce",
            }],
        },
    });
    assert.equal(f.enhancement().identity, IDENTITY);
    assert.deepEqual(f.inFlightKeys(), ["prompt-1"]);

    // The node's own callback cannot publish under an unrelated in-flight record either.
    f.publish({ enhancement_status: "ready", enhancement_identity: "sha256:eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee", enhancement_entries: [] });
    assert.equal(f.enhancement().identity, IDENTITY);

    // A mode switch drops the registry, so the old frame publishes nothing.
    const select = f.byNav(MODE);
    select.value = "off";
    select.dispatch("change");
    assert.equal(f.enhancement().identity, "");
    f.emit("executed", {
        node: Number(EXTENDER_ID),
        prompt_id: "prompt-1",
        output: {
            h3_extender_state: [{
                enhancement_status: "ready",
                enhancement_identity: "sha256:ffffffffffffffffffffffffffffffff",
                enhancement_entries: [{ clip_id: "clip_9", label: "", prompt: "stale" }],
                enhancement_request_id: nonce,
            }],
        },
    });
    assert.equal(f.enhancement().identity, "", "nothing is published after the registry is dropped");
    assert.equal(f.enhancement().entries.length, 0);

    // With no record in flight an ordinary manual-run payload still updates the region.
    f.publish({ enhancement_status: "ready", enhancement_identity: IDENTITY, enhancement_entries: ENTRIES });
    assert.equal(f.enhancement().identity, IDENTITY);
    assert.ok(f.previewText().includes(ENTRIES[0].prompt));

    // A non-empty request identity this session never issued belongs to another client.
    f.publish({
        enhancement_status: "done",
        enhancement_identity: "sha256:dddddddddddddddddddddddddddddddd",
        enhancement_entries: ENTRIES,
        enhancement_request_id: "not-ours",
    });
    assert.equal(f.enhancement().identity, IDENTITY, "an unknown request identity is ignored");
    assert.equal(f.enhancement().status, "ready");
});

// ---------------------------------------------------------------- 8. nonce freshness

test("every submission carries a fresh carrier value", async () => {
    const f = await fixture();

    await f.submit("prepare", "all");
    const first = f.host.submissions[0].payload.output[EXTENDER_ID].inputs.enhancement_approval;
    f.executed("prompt-1");
    await f.submit("prepare", "all");
    const second = f.host.submissions[1].payload.output[EXTENDER_ID].inputs.enhancement_approval;

    assert.notEqual(first, second, "a repeated carrier value would be a silent cache hit");
    assert.notEqual(JSON.parse(first).nonce, JSON.parse(second).nonce);
});

// ---------------------------------------------------------------- 9. Automatic token

test("an Automatic Queue carries a fresh token for that submission only", async () => {
    const f = await fixture({ enhancementMode: "automatic" });
    const approval = f.widget("enhancement_approval");
    assert.equal(approval.value, "");
    assert.equal(f.enhancement().submission, "");

    f.jsonWidget.beforeQueued({ isPartialExecution: false });
    const first = JSON.parse(approval.value);
    assert.deepEqual(Object.keys(first).sort(), ["kind", "token"]);
    assert.equal(first.kind, "auto");
    assert.ok(String(first.token || "").length > 0);
    f.jsonWidget.afterQueued({ isPartialExecution: false });
    assert.equal(approval.value, "", "the token is cleared immediately afterwards");
    assert.equal(f.enhancement().submission, "", "the one-shot intent is consumed");

    f.jsonWidget.beforeQueued({ isPartialExecution: false });
    const second = JSON.parse(approval.value);
    f.jsonWidget.afterQueued({ isPartialExecution: false });
    assert.notEqual(first.token, second.token, "two runs carry two tokens");

    // No other mode writes the carrier.
    const review = await fixture({ enhancementMode: "review_first" });
    review.jsonWidget.beforeQueued({ isPartialExecution: false });
    assert.equal(review.widget("enhancement_approval").value, "");

    const off = await fixture({ enhancementMode: "off" });
    off.jsonWidget.beforeQueued({ isPartialExecution: false });
    assert.equal(off.widget("enhancement_approval").value, "");

    // A value restored from a saved graph is blanked at load.
    const saved = await fixture({ enhancementMode: "automatic", approval: IDENTITY });
    assert.equal(saved.widget("enhancement_approval").value, "");
    saved.jsonWidget.beforeQueued({ isPartialExecution: false });
    assert.equal(JSON.parse(saved.widget("enhancement_approval").value).kind, "auto",
        "a carried-over value is replaced by this submission's own token");
});

// ---------------------------------------------------------------- 10. rejection

test("a rejected submission releases the pass, keeps the proposal and never retries", async () => {
    const f = await fixture();
    f.readyProposal();
    f.host.queuePromptImpl = () => Promise.reject(new Error("Prompt outputs failed validation: prompt_no_outputs"));

    assert.equal(await f.submit("prepare", "all"), false);

    assert.deepEqual(f.inFlightKeys(), [], "the failed pass is released");
    assert.equal(f.host.submissions.length, 1, "no automatic retry");
    assert.equal(f.enhancement().status, "ready");
    assert.equal(f.enhancement().identity, IDENTITY);
    assert.ok(f.previewText().includes(ENTRIES[0].prompt), "the last valid proposal is kept");
    assert.ok(f.noticeText().length > 0);
    assert.ok(f.noticeText().length <= 320, "the message is bounded");
    assert.equal(f.noticeText().includes("prompt_no_outputs"), false, "a raw host error is not echoed");
});

// ---------------------------------------------------------------- 11. one hook install

test("rebuilding the UI installs exactly one beforeQueued and one afterQueued wrapper", async () => {
    const f = await fixture({ enhancementMode: "automatic" });
    const jsonWidget = f.jsonWidget;
    const before = jsonWidget.beforeQueued;
    const after = jsonWidget.afterQueued;
    assert.equal(typeof before, "function");
    assert.equal(typeof after, "function");

    f.run("buildUi(node); buildUi(node)");

    assert.equal(f.jsonWidget, jsonWidget);
    assert.equal(jsonWidget.beforeQueued, before, "no second beforeQueued wrapper");
    assert.equal(jsonWidget.afterQueued, after, "no second afterQueued wrapper");

    jsonWidget.beforeQueued({ isPartialExecution: false });
    assert.equal(JSON.parse(f.widget("enhancement_approval").value).kind, "auto");
});

// ---------------------------------------------------------------- 12. no leaked intent

test("a prompt-only action never leaks a queue-hook intent into the next Queue", async () => {
    const f = await fixture({ enhancementMode: "review_first" });
    assert.equal(await f.submit("prepare", "all"), true);
    assert.equal(f.enhancement().submission, "", "the submission set no queue-hook intent");
    assert.equal(f.enhancement().status, "preparing");

    // The next Queue is classified by its own intent. The user switches to Automatic first,
    // which retires the prompt-only pass; the Queue then carries its own fresh token — never
    // the action envelope that produced the pass.
    const mode = f.byNav(MODE);
    mode.value = "automatic";
    mode.dispatch("change");
    assert.equal(f.enhancement().status, "idle", "the superseded pass no longer claims progress");
    f.jsonWidget.beforeQueued({ isPartialExecution: false });
    const carried = f.widget("enhancement_approval").value;
    assert.equal(JSON.parse(carried).kind, "auto");
    assert.equal(carried.includes("\"prepare\""), false);
    f.jsonWidget.afterQueued({ isPartialExecution: false });
    assert.equal(f.enhancement().submission, "");
    assert.equal(f.enhancement().status, "generating", "an Automatic Queue, not a review-only prepare");

    // A rejected submission leaves no intent.
    const rejected = await fixture();
    rejected.host.queuePromptImpl = () => Promise.reject(new Error("nope"));
    await rejected.submit("prepare", "all");
    assert.equal(rejected.enhancement().submission, "");

    // A terminal release leaves no intent.
    const released = await fixture();
    await released.submit("prepare", "all");
    released.emit("execution_error", {
        node_id: Number(EXTENDER_ID),
        prompt_id: "prompt-1",
        exception_message: "synthetic failure",
    });
    assert.equal(released.enhancement().submission, "");

    // A payload release leaves no intent.
    const published = await fixture();
    await published.submit("prepare", "all");
    published.executed("prompt-1");
    assert.equal(published.enhancement().submission, "");
});

// ---------------------------------------------------------------- 13. async serializer

// The pinned frontend 1.59.6 bundle exposes `async graphToPrompt()` and its native Queue
// awaits it. Every Manual action must await that same method: a synchronous read of the
// returned Promise left `workflow`/`output` undefined, so the click returned before
// `queuePrompt` and the buttons did nothing in a real browser while this suite stayed green.
test("a Manual action awaits the frontend's async serializer and posts exactly one prompt", async () => {
    const f = await fixture();
    const workflowBefore = JSON.stringify(f.host.workflow);
    const posts = [];
    const queuePrompt = f.api.queuePrompt.bind(f.api);
    f.api.queuePrompt = (...args) => {
        posts.push(args);
        return queuePrompt(...args);
    };
    let serializations = 0;
    f.app.graphToPrompt = async () => {
        serializations += 1;
        // One microtask, like the real serializer's await chain.
        await Promise.resolve();
        return f.apiCopy();
    };

    assert.equal(await f.submit("prepare", "all"), true,
        "the click reaches the POST through the real async serializer");

    assert.equal(serializations, 1, "the frontend's own serializer is awaited exactly once");
    assert.equal(posts.length, 1, "one click is one queuePrompt POST");
    assert.equal(f.host.submissions.length, 1);
    assert.deepEqual(JSON.parse(JSON.stringify(f.host.submissions[0].options)),
        { partialExecutionTargets: [SINK_ID] }, "the sink is the sole target");
    assert.deepEqual(
        Object.keys(f.host.submissions[0].payload.output).sort(),
        [EXTENDER_ID, SINK_ID].sort(),
        "the sink is the only added node",
    );
    const envelope = f.executeCarrier("prompt-1");
    assert.equal(envelope.kind, "prepare");
    assert.equal(JSON.stringify(f.host.workflow), workflowBefore, "the saved workflow is untouched");
    // The record is bound to the returned prompt id and to the submitted nonce.
    assert.deepEqual(f.inFlightKeys(), ["prompt-1"]);
    assert.equal(f.record("prompt-1").nonce, envelope.nonce,
        "the in-flight record carries the submitted nonce");
});

test("a double click and an Approve during the serializer wait submit nothing extra", async () => {
    const f = await fixture();
    f.readyProposal();
    let release = null;
    f.app.graphToPrompt = () => new Promise((resolve) => {
        release = () => resolve(f.apiCopy());
    });

    const first = f.submit("prepare", "all");
    assert.equal(await f.submit("prepare", "all"), false,
        "a second click is refused by the pre-serialization reservation");
    assert.equal(await f.run("submitEnhancementApproval(node, node.__h3Extender)"), false,
        "an Approve during the serializer wait is refused at the action layer");
    assert.equal(f.host.submissions.length, 0, "neither refusal submits");

    // The real control is closed too, once the region is repainted.
    f.run("paintEnhancementRegion(node, node.__h3Extender)");
    assert.equal(f.byNav(APPROVE).disabled, true,
        "Approve is disabled while the reservation is held");

    release();
    assert.equal(await first, true, "the accepted click completes");
    assert.equal(f.host.submissions.length, 1, "exactly one POST for the accepted click");
    assert.deepEqual(f.inFlightKeys(), ["prompt-1"]);

    // Exactly one release on the terminal path: a repeated frame changes nothing.
    f.executed("prompt-1");
    f.executed("prompt-1");
    assert.deepEqual(f.inFlightKeys(), []);
    assert.equal(f.host.submissions.length, 1, "no retry was armed");
});

test("an edit while the serializer is running drops the pending submission", async () => {
    const f = await fixture();
    let release = null;
    f.app.graphToPrompt = () => new Promise((resolve) => {
        release = () => resolve(f.apiCopy());
    });

    let settled = false;
    const first = f.submit("prepare", "all");
    first.then(() => { settled = true; });
    await Promise.resolve();
    assert.equal(settled, false, "the click is suspended at the host's serializer");

    // The user edits the brief inside that window.
    const brief = f.byNav("extender.general.user-prompt");
    brief.value = "Edited while the serializer was running";
    brief.dispatch("input");
    release();

    assert.equal(await first, false, "the superseded click never posts its stale copy");
    assert.equal(f.host.submissions.length, 0, "nothing is submitted from the stale copy");
    assert.equal(f.run("enhancementInFlight(node.__h3Extender)"), false,
        "the reservation is released, not leaked");
    // The control is not dead: a fresh click after the edit submits normally.
    f.app.graphToPrompt = async () => f.apiCopy();
    assert.equal(await f.submit("prepare", "all"), true);
    assert.equal(f.host.submissions.length, 1);
});

test("a rejected serializer produces the bounded failure and keeps the proposal", async () => {
    const f = await fixture();
    f.readyProposal();
    const unhandled = [];
    const onUnhandled = (reason) => unhandled.push(reason);
    process.on("unhandledRejection", onUnhandled);
    try {
        f.app.graphToPrompt = () => Promise.reject(new Error("serializer exploded: private detail"));
        assert.equal(await f.submit("prepare", "all"), false);
        // Let Node report an unhandled rejection if the module never caught the serializer.
        await new Promise((resolve) => setTimeout(resolve, 0));
    } finally {
        process.off("unhandledRejection", onUnhandled);
    }

    assert.deepEqual(unhandled, [], "the rejected serializer is caught, not leaked");
    assert.equal(f.host.submissions.length, 0, "nothing is posted when serialization fails");
    assert.deepEqual(f.inFlightKeys(), [], "the reservation is released");
    assert.equal(f.run("enhancementInFlight(node.__h3Extender)"), false,
        "the node is not left busy after the failure");
    assert.equal(f.enhancement().status, "ready", "the previous proposal stays reviewable");
    assert.equal(f.enhancement().identity, IDENTITY);
    assert.ok(f.previewText().includes(ENTRIES[0].prompt), "the last valid proposal is kept");
    assert.ok(f.noticeText().length > 0 && f.noticeText().length <= 320, "the message is bounded");
    assert.equal(f.noticeText().includes("private detail"), false,
        "a raw serializer error is never echoed");

    // The failure is not retried; the next click is a fresh, independent submission.
    f.app.graphToPrompt = async () => f.apiCopy();
    assert.equal(await f.submit("prepare", "all"), true);
    assert.equal(f.host.submissions.length, 1);
});

// R3-N1: the serializer wait is bounded. A serializer that never settles must release the
// reservation with a bounded failure and recover the controls, instead of leaving every
// Manual action disabled forever with no recovery but a reload.
test("a serializer that never settles releases the reservation with a bounded failure", async () => {
    const f = await fixture({ enhancementMode: "review_first" });
    f.readyProposal();
    // The production wait is bounded; this test reads the same bound through the module's own
    // knob so it does not sleep for the real interval.
    f.run("enhancementSerializerWaitMs = () => 20");
    let releaseSerializer = null;
    f.app.graphToPrompt = () => new Promise((resolve) => { releaseSerializer = resolve; });

    // A bound on the assertion itself: before the fix the click hangs forever, and a hung
    // test process would hide the failure instead of reporting it.
    let hungTimer = null;
    const hung = new Promise((resolve) => {
        hungTimer = setTimeout(() => resolve("hung"), 2000);
    });
    const settled = await Promise.race([f.submit("prepare", "all"), hung]);
    clearTimeout(hungTimer);

    assert.equal(settled, false, "the bounded wait fails the click instead of hanging forever");
    assert.equal(f.host.submissions.length, 0,
        "nothing is posted for a serializer that never settles");
    assert.equal(f.run("enhancementInFlight(node.__h3Extender)"), false,
        "the reservation is released, not leaked");
    assert.equal(f.byNav("extender.prompt-enhancement.prepare").disabled, false,
        "Prepare returns to enabled");
    assert.equal(f.byNav(APPROVE).disabled, false, "Approve returns to enabled");
    assert.equal(f.enhancement().status, "ready", "the previous proposal stays reviewable");
    assert.equal(f.enhancement().identity, IDENTITY);
    assert.ok(f.previewText().includes(ENTRIES[0].prompt), "the proposal is unchanged");
    assert.ok(f.noticeText().length > 0 && f.noticeText().length <= 320, "the message is bounded");

    // A copy that arrives after the bound is discarded, never posted late.
    releaseSerializer(f.apiCopy());
    await new Promise((resolve) => setTimeout(resolve, 0));
    assert.equal(f.host.submissions.length, 0, "a late serializer result is never posted");
    assert.equal(f.run("enhancementInFlight(node.__h3Extender)"), false,
        "the late resolve takes no second reservation");
});

// ---------------------------------------------------------------- 13a. early completion ordering

// The host acceptance's C5: the prompt-only pass finished before its own `POST /prompt`
// response reached the frontend. The proposal was delivered (one entry, full text on the
// card), and then the submission's tail wrote `preparing` over it — leaving the region stuck
// with one in-flight record and no Approve. A submission that has already settled must not be
// downgraded by its own tail, in either arrival order.

// Hold the `POST /prompt` response so a completion can be delivered while it is in flight.
function heldPromptPost(f) {
    let release = null;
    let posted = false;
    f.host.queuePromptImpl = () => {
        posted = true;
        return new Promise((resolve) => { release = resolve; });
    };
    return {
        posted: () => posted,
        release(promptId) {
            assert.equal(typeof release, "function", "the POST response is still held");
            release({ prompt_id: promptId, number: 1, node_errors: {} });
        },
    };
}

// The reservation's one-shot nonce, read from the region the way the module holds it.
const reservationNonce = (f) => f.run(
    "node.__h3Extender.enhancementReservation ? node.__h3Extender.enhancementReservation.nonce : ''",
);

// One host `executed` frame, delivered the way the pinned frontend delivers it: the node's own
// callback runs and the correlation event is emitted for the same frame.
function deliverExecuted(f, info, promptId = "prompt-early") {
    const output = {
        generation_mode: "ref2va",
        clips_json: f.jsonWidget.value,
        generated: [],
        ...info,
    };
    f.emit("executed", {
        node: Number(EXTENDER_ID),
        prompt_id: promptId,
        output: { h3_extender_state: [output] },
    });
    f.node.onExecuted?.({ h3_extender_state: [output] });
}

const readyFrame = (extra = {}) => ({
    enhancement_mode: "review_first",
    enhancement_status: "ready",
    enhancement_identity: IDENTITY,
    enhancement_entries: ENTRIES,
    ...extra,
});

test("a completion that arrives before the POST response is not downgraded by the tail", async () => {
    const f = await fixture({ enhancementMode: "review_first", motionContext: false });
    const post = heldPromptPost(f);
    const pending = f.submit("prepare", "all");
    await new Promise((resolve) => setTimeout(resolve, 0));

    assert.equal(post.posted(), true, "the POST is in flight");
    const nonce = reservationNonce(f);
    assert.ok(nonce, "the reservation carries the submission's one-shot nonce");

    // The pass finishes and the host delivers its proposal before the POST response returns.
    deliverExecuted(f, readyFrame({ enhancement_request_id: nonce }));
    assert.equal(f.enhancement().status, "ready", "the proposal is delivered");
    assert.ok(f.previewText().includes(ENTRIES[0].prompt), "the card carries the full proposal");

    // The response now arrives. It must not record an in-flight state over the delivered
    // proposal nor write a non-terminal status.
    post.release("prompt-early");
    assert.equal(await pending, true, "the accepted submission still completes");

    assert.equal(f.enhancement().status, "ready",
        "the submission tail must not write `preparing` over a delivered proposal");
    assert.deepEqual(f.inFlightKeys(), [], "an already-completed submission records nothing in flight");
    assert.equal(f.run("Boolean(node.__h3Extender.enhancementReservation)"), false,
        "the reservation is released exactly once");
    assert.equal(f.run("enhancementInFlight(node.__h3Extender)"), false, "the node is not left busy");
    assert.equal(f.byNav(APPROVE).disabled, false, "Approve is offered for the delivered proposal");
    assert.ok(f.previewText().includes(ENTRIES[0].prompt), "the proposal is still reviewable");
    assert.equal(f.host.submissions.length, 1, "one click is one POST");
});

test("an early completion does not consume a queued render's seed admission", async () => {
    // An ordinary render is queued first, so an outstanding admission exists when the
    // prompt-only pass completes early. That completion must not take the render's rollback.
    const f = await fixture({
        clips: [clip("clip_1", 10), clip("clip_2", 20)],
        enhancementMode: "automatic",
        motionContext: false,
    });
    f.queue();
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [11, 21],
        "the queued render rolled its seeds");
    assert.equal(f.run("node.__h3Extender.seedAdmissions.length"), 1,
        "the render has one outstanding admission");

    const select = f.byNav(MODE);
    select.value = "review_first";
    select.dispatch("change");
    const post = heldPromptPost(f);
    const pending = f.submit("prepare", "all");
    await new Promise((resolve) => setTimeout(resolve, 0));
    const nonce = reservationNonce(f);
    assert.ok(nonce);

    deliverExecuted(f, readyFrame({ enhancement_request_id: nonce }));
    assert.equal(f.enhancement().status, "ready");
    assert.equal(f.run("node.__h3Extender.seedAdmissions.length"), 1,
        "the prompt-only completion took no render admission");
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [11, 21],
        "the queued render's rolled seeds are untouched");

    post.release("prompt-early");
    assert.equal(await pending, true);
    assert.equal(f.enhancement().status, "ready");
    assert.equal(f.byNav(APPROVE).disabled, false);
});

// R3-N2: the recorded-prompt-only guard does not cover a pass that fails before its POST
// response has been bound (there is no registry record yet). That pass still holds the
// reservation, so its terminal event must not consume an outstanding render's admission.
test("an early prompt-only terminal event does not consume a queued render's seed admission", async () => {
    const f = await fixture({
        clips: [clip("clip_1", 10), clip("clip_2", 20)],
        enhancementMode: "automatic",
        motionContext: false,
    });
    f.queue();
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [11, 21],
        "the queued render advanced its seeds");
    assert.equal(f.run("node.__h3Extender.seedAdmissions.length"), 1,
        "the render has one outstanding admission");

    const select = f.byNav(MODE);
    select.value = "review_first";
    select.dispatch("change");
    const post = heldPromptPost(f);
    const pending = f.submit("prepare", "all");
    await new Promise((resolve) => setTimeout(resolve, 0));
    assert.equal(post.posted(), true, "the POST is in flight");
    assert.equal(f.run("Boolean(node.__h3Extender.enhancementReservation)"), true,
        "the prompt-only submission still holds its reservation");
    assert.deepEqual(f.inFlightKeys(), [],
        "no registry record exists before the POST response");

    // The host reports the prompt-only pass's terminal failure before the response arrives.
    // The event names the Extender and a prompt id the registry has never seen.
    f.emit("execution_error", {
        node_id: Number(EXTENDER_ID),
        prompt_id: "prompt-early-terminal",
        exception_message: "stand-in render boundary",
    });

    assert.equal(f.run("node.__h3Extender.seedAdmissions.length"), 1,
        "the render's admission is still outstanding");
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [11, 21],
        "the queued render's rolled seeds are untouched");

    // The response binds that same prompt id; the pass settles, and the render's admission
    // must survive that settle too (it is not the prompt-only pass's to consume).
    post.release("prompt-early-terminal");
    assert.equal(await pending, true, "the accepted submission still completes");
    assert.deepEqual(f.inFlightKeys(), ["prompt-early-terminal"]);
    f.emit("execution_error", {
        node_id: Number(EXTENDER_ID),
        prompt_id: "prompt-early-terminal",
        exception_message: "stand-in render boundary",
    });
    assert.deepEqual(f.inFlightKeys(), [], "the recorded terminal event releases the pass");
    assert.equal(f.run("node.__h3Extender.seedAdmissions.length"), 1,
        "the render's admission survives the prompt-only settle");
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [11, 21],
        "the render's rolled seeds are still the ones it submitted");
});

test("a response that arrives before the payload settles in the same reviewable state", async () => {
    const f = await fixture({ enhancementMode: "review_first", motionContext: false });
    assert.equal(await f.submit("prepare", "all"), true);
    assert.equal(f.enhancement().status, "preparing");
    assert.deepEqual(f.inFlightKeys(), ["prompt-1"]);

    f.executed("prompt-1");
    assert.equal(f.enhancement().status, "ready");
    assert.deepEqual(f.inFlightKeys(), []);
    assert.equal(f.run("Boolean(node.__h3Extender.enhancementReservation)"), false);
    assert.equal(f.byNav(APPROVE).disabled, false);
    assert.ok(f.reviewText("clip_1").includes(ENTRIES[0].prompt));

    // A repeated frame for the same prompt is a no-op, not a new proposition.
    f.executed("prompt-1");
    assert.equal(f.enhancement().status, "ready");
    assert.deepEqual(f.inFlightKeys(), []);
    assert.equal(f.enhancement().entries.length, ENTRIES.length);
});

test("a payload before the response and a repeat after it settle to one reviewable proposal", async () => {
    const f = await fixture({ enhancementMode: "review_first", motionContext: false });
    const post = heldPromptPost(f);
    const pending = f.submit("prepare", "all");
    await new Promise((resolve) => setTimeout(resolve, 0));
    const nonce = reservationNonce(f);
    const frame = readyFrame({ enhancement_request_id: nonce });

    deliverExecuted(f, frame);
    post.release("prompt-early");
    assert.equal(await pending, true);

    // The host may deliver the same frame again (a replay, or the terminal reconcile).
    deliverExecuted(f, frame);
    assert.equal(f.enhancement().status, "ready", "the repeated frame keeps the terminal state");
    assert.deepEqual(f.inFlightKeys(), [], "no in-flight record is re-opened");
    assert.equal(f.run("Boolean(node.__h3Extender.enhancementReservation)"), false);
    assert.equal(f.enhancement().entries.length, ENTRIES.length, "the proposal is not duplicated");
    assert.equal(f.reviewText("clip_1"), ENTRIES[0].prompt);
    assert.equal(f.byNav(APPROVE).disabled, false);
    assert.equal(f.host.submissions.length, 1);
});

test("an early completion followed by a response without a prompt id stays reviewable", async () => {
    const f = await fixture({ enhancementMode: "review_first", motionContext: false });
    let release = null;
    f.host.queuePromptImpl = () => new Promise((resolve) => { release = resolve; });
    const pending = f.submit("prepare", "all");
    await new Promise((resolve) => setTimeout(resolve, 0));

    const nonce = reservationNonce(f);
    deliverExecuted(f, readyFrame({ enhancement_request_id: nonce }));
    assert.equal(f.enhancement().status, "ready");

    // The host's response reaches the frontend without a prompt id (a lost/empty answer), but
    // the pass demonstrably executed: the region keeps the proposal instead of reporting a
    // submission that never reached the host.
    release(undefined);
    await pending;

    assert.equal(f.enhancement().status, "ready", "the delivered proposal is terminal");
    assert.deepEqual(f.inFlightKeys(), []);
    assert.equal(f.byNav(APPROVE).disabled, false);
    assert.ok(f.previewText().includes(ENTRIES[0].prompt));
    assert.equal(f.noticeText().includes("could not be submitted"), false,
        "an executed pass is not reported as a submission failure");
    assert.equal(f.noticeText().includes("rejected"), false,
        "an executed pass is not reported as a rejected submission");
});

// ---------------------------------------------------------------- 14. superseded results

// A late completion must never publish into a proposal the user has since changed. The edit,
// mode switch, project switch and workflow reload all invalidate the pending submission and
// keep the last valid proposal, and the superseded request identity is refused afterwards.
function lateManualFrame(f, promptId, nonce, text) {
    f.emit("executed", {
        node: Number(EXTENDER_ID),
        prompt_id: String(promptId),
        output: {
            h3_extender_state: [{
                enhancement_status: "ready",
                enhancement_identity: "sha256:ffffffffffffffffffffffffffffffff",
                enhancement_entries: [{ clip_id: "clip_1", label: "", prompt: text }],
                enhancement_request_id: String(nonce),
            }],
        },
    });
}

test("an edit during preparing supersedes the pending result, so its late completion is a no-op", async () => {
    const f = await fixture();
    f.readyProposal();
    assert.equal(await f.submit("prepare", "all"), true, "the click is accepted");
    const { nonce } = f.record("prompt-1");

    // The user edits the shared brief while the pass is preparing.
    const brief = f.byNav("extender.general.user-prompt");
    assert.ok(brief, "the brief control is on the real surface");
    brief.value = "A different scene brief for the same clips";
    brief.dispatch("input");

    assert.deepEqual(f.inFlightKeys(), [], "the superseded submission no longer owns the node");
    assert.equal(f.enhancement().status, "changed", "the proposal reads out of date");
    assert.equal(f.reviewText("clip_1"), ENTRIES[0].prompt, "the last valid proposal is kept");

    lateManualFrame(f, "prompt-1", nonce, "LATE SUPERSEDED TEXT");

    assert.equal(f.enhancement().identity, IDENTITY, "the late result publishes nothing");
    assert.equal(f.reviewText("clip_1"), ENTRIES[0].prompt, "the reviewed text is unchanged");
    assert.equal(f.previewText().includes("LATE SUPERSEDED TEXT"), false);
    assert.equal(f.host.submissions.length, 1, "no automatic re-submission");
});

test("a mode switch during preparing supersedes the pending result, so its late completion is a no-op", async () => {
    const f = await fixture();
    f.readyProposal();
    assert.equal(await f.submit("prepare", "all"), true, "the click is accepted");
    const { nonce } = f.record("prompt-1");

    const select = f.byNav(MODE);
    select.value = "automatic";
    select.dispatch("change");

    assert.deepEqual(f.inFlightKeys(), [], "the superseded submission is released");
    assert.equal(f.reviewText("clip_1"), ENTRIES[0].prompt, "the last valid proposal survives");
    assert.equal(f.run("enhancementInFlight(node.__h3Extender)"), false, "the node is not left busy");

    lateManualFrame(f, "prompt-1", nonce, "LATE AFTER MODE SWITCH");

    assert.equal(f.enhancement().identity, IDENTITY, "the late result publishes nothing");
    assert.equal(f.reviewText("clip_1"), ENTRIES[0].prompt);
    assert.equal(f.previewText().includes("LATE AFTER MODE SWITCH"), false);
    assert.equal(f.host.submissions.length, 1);
});

test("a workflow reload during preparing supersedes the pending result", async () => {
    const f = await fixture();
    f.readyProposal();
    assert.equal(await f.submit("prepare", "all"), true, "the click is accepted");
    const { nonce } = f.record("prompt-1");

    // ComfyUI's own graph-configure hook, driven exactly as the frontend drives it when the
    // user opens another workflow while the pass is still preparing.
    f.extension.beforeConfigureGraph();

    assert.deepEqual(f.inFlightKeys(), [], "the reload released the pending submission");
    lateManualFrame(f, "prompt-1", nonce, "LATE AFTER RELOAD");
    assert.equal(f.enhancement().identity, IDENTITY, "the late result publishes nothing");
    assert.equal(f.previewText().includes("LATE AFTER RELOAD"), false);
    assert.equal(f.host.submissions.length, 1);
});

// ---------------------------------------------------------------- 15. Review-first gate

test("a Manual action is refused in Automatic, at the control and at the dispatcher", async () => {
    const f = await fixture({ enhancementMode: "automatic" });
    f.publish({
        enhancement_mode: "automatic",
        enhancement_status: "ready",
        enhancement_identity: IDENTITY,
        enhancement_entries: ENTRIES,
    });
    assert.equal(f.enhancement().mode, "automatic");

    assert.equal(f.byNav("extender.prompt-enhancement.prepare").disabled, true,
        "Prepare is not offered in Automatic");
    assert.equal(f.byNav("extender.prompt-enhancement.regenerate-all").disabled, true,
        "Regenerate all is not offered in Automatic");
    assert.equal(f.byNav("extender.clip.clip_1.regenerate").disabled, true,
        "the per-clip Regenerate is not offered in Automatic");

    // The dispatcher refuses too, not only the disabled controls.
    assert.equal(await f.submit("prepare", "all"), false);
    assert.equal(await f.submit("regenerate", "all"), false);
    assert.equal(f.host.submissions.length, 0,
        "Automatic never incurs a prompt-only request the next Run would ignore");
    assert.equal(f.run("enhancementPromptOnlyBusy(node.__h3Extender)"), false,
        "no reservation was taken by the refused actions");

    // Off refuses identically: only Review first offers the Manual actions.
    const off = await fixture({ enhancementMode: "off" });
    assert.equal(off.byNav("extender.prompt-enhancement.prepare").disabled, true);
    assert.equal(await off.submit("prepare", "all"), false);
    assert.equal(off.host.submissions.length, 0);
});

// ---------------------------------------------------------------- 16. bounded client-id wait

test("a deferred action recovers with guidance instead of waiting for a status frame forever", async () => {
    const f = await fixture({ clientId: "" });
    // The production wait is bounded; this test reads the same bound through the module's
    // own knob so it does not sleep for the real interval.
    f.run("enhancementClientIdWaitMs = () => 5");
    assert.equal(await f.submit("prepare", "all"), false);
    assert.equal(f.host.submissions.length, 0);
    assert.equal(f.run("hasDeferredPromptOnlyAction(node.__h3Extender)"), true,
        "the submission waits for the host's client id");
    assert.equal(f.byNav("extender.prompt-enhancement.prepare").disabled, true,
        "the control is held while the wait is live");

    await new Promise((resolve) => setTimeout(resolve, 40));
    await f.idle();

    assert.equal(f.run("hasDeferredPromptOnlyAction(node.__h3Extender)"), false,
        "the bounded wait does not hold the node forever");
    assert.equal(f.byNav("extender.prompt-enhancement.prepare").disabled, false,
        "the control recovers instead of staying dead");
    assert.ok(f.noticeText().length > 0 && f.noticeText().length <= 320, "the message is bounded");
    assert.ok(/reload|reconnect/i.test(f.noticeText()),
        `the recovery tells the user what to do: ${f.noticeText()}`);
    assert.equal(f.host.submissions.length, 0, "an expired wait never auto-submits");
});

test("a deferred action never submits onto a graph the node no longer belongs to", async () => {
    const f = await fixture({ clientId: "" });
    assert.equal(await f.submit("prepare", "all"), false);
    let serializations = 0;
    f.app.graphToPrompt = async () => {
        serializations += 1;
        return f.apiCopy();
    };

    // The user opened another workflow before the host supplied a client id.
    f.app.graph = { _nodes: [], setDirtyCanvas() {} };
    f.api.clientId = "client-xyz";
    f.emit("status", { exec_info: { queue_remaining: 0 } });
    await f.idle();

    assert.equal(serializations, 0,
        "no submission work is even started for an unrelated graph");
    assert.equal(f.host.submissions.length, 0,
        "a late client id never submits a stale click onto an unrelated graph");
    assert.equal(f.run("hasDeferredPromptOnlyAction(node.__h3Extender)"), false,
        "the stale deferred action is dropped");
});

// ---------------------------------------------------------------- 17. inventory

test("the tracked JavaScript suite inventory is intact and this module joins it", () => {
    const testsUrl = new URL("../tests/", import.meta.url);
    const expected = [
        "batch-seeds.test.mjs",
        "global-ref-remove-refresh.test.mjs",
        "linked-resolution-cache.test.mjs",
        "local-ref-future-clip.test.mjs",
        "new-project.test.mjs",
        "prompt-enhancement.test.mjs",
        "prompt-regeneration-lifecycle.test.mjs",
        "prompt-scroll-preservation.test.mjs",
    ];
    assert.deepEqual([...readdirSync(testsUrl)].filter((name) => name.endsWith(".test.mjs")).sort(), expected);

    for (const name of expected) {
        const body = readFileSync(new URL(name, testsUrl), "utf8");
        assert.ok(/test\s*\(/.test(body), `${name} still declares tests`);
        assert.equal(/test\.skip|describe\.skip|\.todo\s*\(/.test(body), false, `${name} skips nothing`);
    }

    // The step's own run command enumerates the seven pre-existing suites plus this one.
    const plan = readFileSync(new URL(
        "../.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/plans/CA-02-h3-prompt-regeneration/"
        + "CA-step-05-frontend-prompt-only-submission-lifecycle.md",
        import.meta.url,
    ), "utf8");
    const command = plan.split(/\r?\n/).find((line) => line.includes("node --test tests/")) || "";
    for (const name of expected) assert.ok(command.includes(name), `the run command lists ${name}`);
});
