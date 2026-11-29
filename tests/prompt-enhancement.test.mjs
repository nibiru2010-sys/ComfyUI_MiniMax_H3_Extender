import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

// The prompt-enhancement region and the per-card review surface are exercised through the
// real module inside a stubbed DOM and a stubbed host: no browser, no ComfyUI frontend, no
// provider, no GPU and no network. Every HTTP/API interaction is a local stub.
const source = readFileSync(
    process.env.H3_EXTENDER_SOURCE || new URL("../web/extender.js", import.meta.url),
    "utf8",
).replace(/^import .*;\r?\n/gm, "");

const MODE = "extender.prompt-enhancement.mode";
const PANEL = "extender.prompt-enhancement.panel";
const SYSTEM_PROMPT = "extender.prompt-enhancement.system-prompt";
const PREPARE = "extender.prompt-enhancement.prepare";
const REGENERATE_ALL = "extender.prompt-enhancement.regenerate-all";
const APPROVE = "extender.prompt-enhancement.approve";
const STATUS = "extender.prompt-enhancement.status";
const USER_PROMPT = "extender.general.user-prompt";
const BULK_SEEDS = "extender.general.randomize-clip-seeds";

const clipRegenerate = (id) => `extender.clip.${id}.regenerate`;
const clipEnhancedPrompt = (id) => `extender.clip.${id}.enhanced-prompt`;
const clipCopyText = (id) => `extender.clip.${id}.copy-text`;
const clipExpandPrompt = (id) => `extender.clip.${id}.expand-prompt`;
const clipReviewState = (id) => `extender.clip.${id}.review-state`;
const guideAdd = (id) => `extender.clip.${id}.guide.add`;
const guideNav = (clipId, guideId, member) => `extender.clip.${clipId}.guide.${guideId}.${member}`;

const IDENTITY = "sha256:5d41402abc4b2a76b9719d911017c592";
const ENTRIES = [
    { clip_id: "clip_1", label: "Opening", prompt: "Wide establishing shot of a quiet harbour at dawn." },
    { clip_id: "clip_2", label: "Approach", prompt: "Slow push-in towards the moored boat." },
];

const READY_TEXT = "Prompts ready — review, then Approve and generate";
const OUT_OF_DATE_TEXT = "Proposal out of date: brief. Prepare or Regenerate to refresh it.";
const SUPPORTED_PATH = "MODE: REF2VA with MOTION: OFF and run_mode=full_batch";

// ---------------------------------------------------------------- DOM stubs

// One shared "focused element", so the module's repaint restoration is observable exactly
// as it is in a browser (`document.activeElement`).
let activeElement = null;

function makeRange() {
    return {
        startContainer: null,
        startOffset: 0,
        endContainer: null,
        endOffset: 0,
        setStart(node, offset) {
            this.startContainer = node;
            this.startOffset = offset;
        },
        setEnd(node, offset) {
            this.endContainer = node;
            this.endOffset = offset;
        },
        collapse() {},
        selectNodeContents(node) {
            this.startContainer = node;
            this.endContainer = node;
            this.startOffset = 0;
            this.endOffset = 0;
        },
        cloneRange() {
            const copy = makeRange();
            copy.startContainer = this.startContainer;
            copy.startOffset = this.startOffset;
            copy.endContainer = this.endContainer;
            copy.endOffset = this.endOffset;
            return copy;
        },
    };
}

function makeSelection() {
    const selection = {
        range: null,
        get rangeCount() {
            return selection.range ? 1 : 0;
        },
        getRangeAt() {
            return selection.range;
        },
        removeAllRanges() {
            selection.range = null;
        },
        addRange(range) {
            selection.range = range;
        },
    };
    return selection;
}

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
        readOnly: false,
        rows: 0,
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
        focus() {
            activeElement = element;
        },
        blur() {
            if (activeElement === element) activeElement = null;
        },
        click() {},
        remove() {},
        setSelectionRange(start, end, direction = "none") {
            element.selectionStart = start;
            element.selectionEnd = end;
            element.selectionDirection = direction;
        },
        getBoundingClientRect() {
            return { width: 0, height: 0, top: 0, left: 0, right: 0, bottom: 0 };
        },
        classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    };
    return element;
}

function makeDocument() {
    const document = {
        head: makeElement("head"),
        createElement(tag) {
            return makeElement(tag);
        },
        createTextNode(text) {
            const node = makeElement("#text");
            node.textContent = String(text);
            return node;
        },
        createRange() {
            return makeRange();
        },
        // A truthy result keeps the module's CSS-injection IIFE inert.
        getElementById() {
            return {};
        },
        querySelector() {
            return null;
        },
    };
    Object.defineProperty(document, "activeElement", {
        get() {
            return activeElement;
        },
        set(value) {
            activeElement = value || null;
        },
    });
    return document;
}

function walk(element, visit) {
    if (!element || typeof element !== "object") return;
    visit(element);
    const children = Array.isArray(element.children) ? element.children : [];
    for (const child of children) walk(child, visit);
}

function textOf(element) {
    let text = "";
    walk(element, (current) => {
        if (Array.isArray(current.children) && current.children.length === 0 && typeof current.textContent === "string") {
            text += current.textContent;
        }
    });
    return text;
}

// ---------------------------------------------------------------- fixture

function clip(id, seed = 10, seed_mode = "increment", validated = false) {
    return { id, name: `${id} card`, seed_mode, seed, validated, prompt: `${id} card prompt` };
}

async function fixture(options = {}) {
    const clips = options.clips || [clip("clip_1"), clip("clip_2")];
    const generationMode = options.generationMode || "ref2va";
    const enhancementMode = options.enhancementMode || "off";
    const selection = makeSelection();
    const clipboardWrites = [];
    const clipboard = options.clipboard || {
        async writeText(text) {
            clipboardWrites.push(String(text));
        },
    };
    activeElement = null;
    const initialApproval = options.approval || "";
    // Ref2VA Motion OFF is the random-access path whose card badges and Validated guard read
    // the explicit per-clip id sets, and the supported enhancement path.
    const motionContext = options.motionContext ?? true;
    const runMode = options.runMode || "full_batch";
    const bulkSeeds = Boolean(options.bulkSeeds);
    // The shipped example graphs wire the LLMModelPicker `model` output (node 6, slot 0)
    // into enhancement_model; the fixture can reproduce that link or leave it open.
    const pickerModel = options.pickerModel === undefined
        ? "example-enhancement-model"
        : String(options.pickerModel);
    // The cache the server reads. `computed` mirrors the server's derivation: computed and
    // not validated, which is exactly what `computed_clip_ids` carries on the wire.
    const cache = options.cache || {};
    const listeners = {};
    const submissions = [];
    let promptSequence = 0;
    let currentNode = null;
    let extension;

    const app = {
        registerExtension(value) {
            extension = value;
        },
        graph: null,
        // The pinned frontend 1.59.6 serializer is `async graphToPrompt()`, and it reads the
        // live native widget values at the moment the host drains them. The stub keeps that
        // exact shape so a synchronous read of the returned Promise fails here as it does in
        // a real browser.
        async graphToPrompt() {
            const widgetValue = (name) => String(
                (currentNode?.widgets || []).find((entry) => entry.name === name)?.value ?? "",
            );
            return {
                workflow: { nodes: [], links: [] },
                output: {
                    7: {
                        class_type: "MiniMaxH3Extender",
                        inputs: {
                            clips_json: widgetValue("clips_json") || "{}",
                            enhancement_approval: widgetValue("enhancement_approval"),
                        },
                    },
                },
            };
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
        async fetchApi() {
            return { ok: false, json: async () => ({}) };
        },
        async queuePrompt(number, payload, submissionOptions) {
            submissions.push({ number, payload, options: submissionOptions });
            promptSequence += 1;
            return { prompt_id: `prompt-${promptSequence}`, number: promptSequence, node_errors: {} };
        },
    };
    app.api = api;

    const context = vm.createContext({
        app,
        api,
        // ComfyUI delivers its terminal execution events through api.addEventListener,
        // and the page-hide capture installed by setup() touches window.
        window: { addEventListener() {}, getSelection() { return selection; } },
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
        crypto: globalThis.crypto,
        TextEncoder,
        FormData,
        File,
        navigator: { clipboard },
        // Every HTTP interaction is a local stub. The default answers one successful empty
        // JSON body; a case that has to observe the region's own routes installs its own
        // recorder before the load/arrival hook runs (`options.fetch`).
        fetch: options.fetch || (async () => ({ ok: true, json: async () => ({ ok: true }) })),
    });
    vm.runInContext(source, context);
    // Layout, workflow capture and native-widget helpers are unrelated to the
    // enhancement region and are stubbed exactly like the existing fixtures.
    vm.runInContext(`
        installInvalidationHooks = () => {};
        wrapResolutionWidgetCallbacks = () => {};
        refreshLoraNames = () => {};
        syncResolutionMirror = () => {};
        syncDomHeight = () => {};
    `, context);

    class Node {
        constructor() {
            this.id = 7;
            this.type = "MiniMaxH3Extender";
            this.comfyClass = "MiniMaxH3Extender";
            this.properties = {};
            this.size = [1400, 900];
            this.inputs = Array.isArray(options.inputs) ? options.inputs.slice() : [];
            if (options.linkedModel) {
                // The link id matches the graph link installed below, exactly as a saved
                // graph carries it (input.link -> graph.links[42] -> origin 6, slot 0).
                this.inputs.push({
                    name: "enhancement_model",
                    type: "STRING",
                    link: 42,
                    widget: { name: "enhancement_model" },
                });
            }
            this.widgets = [
                {
                    name: "clips_json",
                    value: JSON.stringify({
                        version: 2,
                        generation_mode: generationMode,
                        motion_context: motionContext,
                        clips,
                        mode_clips: generationMode === "fl2va"
                            ? { ref2va: [clip("inactive")], fl2va: clips }
                            : { ref2va: clips, fl2va: [clip("inactive")] },
                    }),
                },
                { name: "refs_json", value: "{}" },
                { name: "generation_mode", value: generationMode },
                { name: "motion_context", value: motionContext },
                { name: "run_mode", value: runMode },
                { name: "enhancement_mode", value: options.loadOrder ? "off" : enhancementMode },
                { name: "scene_brief", value: "" },
                { name: "enhancement_system_prompt", value: options.systemPrompt || "" },
                { name: "enhancement_model", value: options.model || "" },
                { name: "enhancement_refresh", value: 0 },
                { name: "enhancement_approval", value: initialApproval },
                { name: "bulk_randomize_seeds", value: bulkSeeds },
            ];
            this.graph = {
                links: {},
                _nodes: [],
                change() {},
                setDirtyCanvas() {},
                getNodeById(id) {
                    return (this._nodes || []).find((entry) => String(entry?.id) === String(id)) || null;
                },
            };
        }

        addDOMWidget() {
            return {};
        }
    }

    await extension.beforeRegisterNodeDef(Node, { name: "MiniMaxH3Extender" });
    const node = new Node();
    currentNode = node;
    context.node = node;

    // The LLMModelPicker is an ordinary member of the live graph, as in the shipped
    // examples: node 6 exposes the `model` widget that the picker's output carries.
    const picker = {
        id: 6,
        type: "LLMModelPicker",
        title: "LLMModelPicker",
        widgets: [{ name: "model", value: pickerModel }],
    };
    node.graph._nodes = [node, picker];
    if (options.linkedModel) {
        node.graph.links[42] = { origin_id: 6, origin_slot: 0, target_id: 7, target_slot: 0 };
    }

    vm.runInContext("buildUi(node); updateHidden(node, node.__h3Extender)", context, { filename: "fixture" });
    // The node is a member of the live graph, exactly as ComfyUI keeps it.
    app.graph = { _nodes: [node, picker], setDirtyCanvas() {} };
    if (options.loadOrder) {
        // Replay the pinned frontend's configure/rebuild order (app-CfkZixD5.js,
        // treeUtil-D09m-2r2.js): the node is constructed from its node-definition defaults,
        // LGraphNode.configure() restores the saved `widgets_values` into the native widgets,
        // the region repaints from the frontend's own structural notification, and only then
        // do loadedGraphNode / afterConfigureGraph hydrate it.
        const authored = node.widgets.map((entry) => (
            entry.name === "enhancement_mode" ? enhancementMode : entry.value
        ));
        extension.beforeConfigureGraph();
        node.widgets.forEach((entry, index) => { entry.value = authored[index]; });
        node.onConnectionsChange?.(1, 0, true, { id: 1, origin_id: 6, origin_slot: 0 }, node.inputs?.[0] ?? null);
        node.onConfigure?.({ widgets_values: authored, inputs: [] });
        extension.loadedGraphNode(node);
        extension.afterConfigureGraph();
    }
    // The terminal execution listeners live in the extension's setup() hook, exactly
    // as they do in ComfyUI. Registering them does nothing until an event arrives.
    extension.setup();

    const widget = (name) => node.widgets.find((entry) => entry.name === name);
    const jsonWidget = widget("clips_json");

    function enhancement() {
        return node.__h3Extender.enhancement;
    }

    function runtime() {
        return node.__h3Extender;
    }

    function byNav(id) {
        let found = null;
        walk(runtime().root, (element) => {
            if (!found && element.dataset && element.dataset.aiNav === id) found = element;
        });
        return found;
    }

    function findIn(element, visit) {
        let found = null;
        walk(element, (entry) => {
            if (!found && visit(entry)) found = entry;
        });
        return found;
    }

    function allNavIds() {
        const ids = [];
        walk(runtime().root, (element) => {
            const id = element.dataset && element.dataset.aiNav;
            if (id) ids.push(id);
        });
        return ids;
    }

    function allElementsWithin(element) {
        const elements = [];
        walk(element, (current) => elements.push(current));
        return elements;
    }

    function cardReview(clipId) {
        // The read-only review text for one card, by its manifest id.
        return byNav(clipEnhancedPrompt(clipId));
    }

    function cardReviewState(clipId) {
        const label = findIn(runtime().cards, (element) => (
            element.dataset
            && element.dataset.h3EnhancementClipId === String(clipId)
            && Object.prototype.hasOwnProperty.call(element.dataset, "h3EnhancementState")
        ));
        return label ? String(label.dataset.h3EnhancementState || "") : null;
    }

    return {
        node,
        context,
        app,
        api,
        picker,
        runtime,
        enhancement,
        widget,
        jsonWidget,
        byNav,
        findIn,
        allNavIds,
        allElementsWithin,
        cardReview,
        cardReviewState,
        state() {
            return JSON.parse(jsonWidget.value);
        },
        statusText() {
            return runtime().enhancementStatusSpan.textContent;
        },
        noticeText() {
            return runtime().enhancementNotice ? runtime().enhancementNotice.textContent : "";
        },
        modelIndicatorText() {
            return String(runtime().enhancementModelIndicator?.textContent || "");
        },
        modelIndicatorState() {
            return String(runtime().enhancementModelIndicator?.dataset?.h3EnhancementModel || "");
        },
        run(code) {
            return vm.runInContext(code, context, { filename: "driver" });
        },
        stubRender() {
            vm.runInContext("render = () => {}", context);
        },
        paint() {
            vm.runInContext("paintEnhancementRegion(node, node.__h3Extender)", context);
        },
        approve() {
            return vm.runInContext("submitEnhancementApproval(node, node.__h3Extender)", context);
        },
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
        // The production arrival entry point: the head readback the load/configure hook and
        // the explicit reload path call. It is awaited here so a case can observe the
        // adoption, not merely that a request went out.
        arrival() {
            return vm.runInContext(
                "refreshEnhancementHead(node, node.__h3Extender)",
                context,
                { filename: "driver" },
            );
        },
        // The production declaration sender, called directly (never through a DOM event) so a
        // case can prove the unchanged-fingerprint no-op without an edit.
        declare() {
            return vm.runInContext(
                "sendEnhancementWorkingState(node, node.__h3Extender)",
                context,
                { filename: "driver" },
            );
        },
        setEnhancement(patch) {
            Object.assign(enhancement(), patch);
        },
        // Publish the node on the real app graph so the extension's terminal-event
        // handlers can find it the way ComfyUI's do.
        attachGraph(id = 7) {
            node.id = id;
            node.comfyClass = "MiniMaxH3Extender";
            node.type = "MiniMaxH3Extender";
            app.graph = { _nodes: [node], setDirtyCanvas() {} };
            return id;
        },
        // Deliver one ComfyUI websocket event to the registered listeners.
        emit(type, detail) {
            for (const handler of listeners[type] || []) handler({ type, detail });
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
        // The pinned frontend's own serialization order (app-CfkZixD5.js): drain
        // `beforeQueued`, then await every widget's `serializeValue` (`let n = i.serializeValue
        // ? await i.serializeValue(e, r) : i.value`), then drain `afterQueued`. The Automatic
        // FL2VA carrier's typed pair is resolved inside that awaited call, so it is read from
        // the serializer's answer, not from the native widget value.
        async queueSerialized() {
            jsonWidget.beforeQueued?.({ isPartialExecution: false });
            const approvalWidget = widget("enhancement_approval");
            const index = node.widgets.indexOf(approvalWidget);
            const approval = approvalWidget.serializeValue
                ? await approvalWidget.serializeValue(node, index)
                : approvalWidget.value;
            const submitted = JSON.parse(jsonWidget.value);
            jsonWidget.afterQueued({ isPartialExecution: false });
            return { approval, clips: submitted.clips, payload: submitted };
        },
        complete(extra = {}) {
            node.onExecuted({
                h3_extender_state: [{
                    generation_mode: generationMode,
                    clips_json: jsonWidget.value,
                    generated: [],
                    ...extra,
                }],
            });
        },
        // The six cache-derived fields every blocked (prepare/stale/error) payload carries,
        // with the server's own field names and values (`_enhancement_cache_fields`).
        cacheFields() {
            return {
                cached_count: (cache.cached || []).length,
                validated_count: (cache.validated || []).length,
                cached_clip_ids: [...(cache.cached || [])],
                validated_clip_ids: [...(cache.validated || [])],
                computed_clip_ids: [...(cache.computed || [])],
                computed_indices: [],
            };
        },
        readyPayload(extra = {}) {
            this.complete({
                ...this.cacheFields(),
                enhancement_mode: enhancementMode === "off" ? "review_first" : enhancementMode,
                enhancement_status: "ready",
                enhancement_identity: IDENTITY,
                enhancement_entries: ENTRIES,
                enhancement_message: "",
                ...extra,
            });
        },
        appliedPayload(extra = {}) {
            this.complete({
                ...this.cacheFields(),
                enhancement_mode: enhancementMode === "off" ? "automatic" : enhancementMode,
                enhancement_status: "done",
                enhancement_identity: IDENTITY,
                enhancement_entries: ENTRIES,
                enhancement_message: "",
                generated: [1],
                ...extra,
            });
        },
        stalePayload(extra = {}) {
            this.complete({
                enhancement_status: "stale",
                enhancement_identity: "",
                enhancement_entries: [],
                enhancement_change_categories: ["brief"],
                ...extra,
            });
        },
        // Deliver one host `executed` frame for this node, correlated by prompt id.
        executed(promptId, extra = {}) {
            const record = runtime().enhancementInFlight instanceof Map
                ? runtime().enhancementInFlight.get(String(promptId))
                : null;
            this.emit("executed", {
                node: node.id,
                prompt_id: String(promptId),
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
        submissions,
        // The per-clip ↻ discard control that only a COMPUTED card carries.
        findReroll() {
            let found = null;
            walk(runtime().cards, (element) => {
                if (!found && element.tagName === "BUTTON" && element.textContent === "↻") found = element;
            });
            return found;
        },
        findPrompt(label) {
            let found = null;
            walk(runtime().cards, (element) => {
                if (!found && element.dataset && element.dataset.h3PromptClipId === label) found = element;
            });
            return found;
        },
        findCheckboxes() {
            const boxes = [];
            walk(runtime().cards, (element) => {
                if (element.tagName === "INPUT" && element.type === "checkbox") boxes.push(element);
            });
            return boxes;
        },
        findNumberInput(maximum) {
            let found = null;
            walk(runtime().cards, (element) => {
                if (!found && element.tagName === "INPUT" && element.type === "number" && element.max === maximum) {
                    found = element;
                }
            });
            return found;
        },
        // The guide strip's own region, the per-guide manifest controls and the payload rows.
        guideStrip(clipId) {
            let found = null;
            walk(runtime().cards, (element) => {
                if (!found && element.dataset && element.dataset.h3GuideStripClipId === String(clipId)) {
                    found = element;
                }
            });
            return found;
        },
        guideElement(clipId, guideId, member) {
            return byNav(guideNav(clipId, guideId, member));
        },
        guideIds(clipId) {
            const strip = this.guideStrip(clipId);
            const ids = [];
            walk(strip, (element) => {
                if (element.dataset && element.dataset.h3GuideId) ids.push(String(element.dataset.h3GuideId));
            });
            return ids;
        },
        selection,
        clipboardWrites,
        clipboard,
    };
}

async function flush() {
    await new Promise((resolve) => setTimeout(resolve, 0));
}

function isDescendant(parent, child) {
    let found = false;
    walk(parent, (element) => {
        if (element === child) found = true;
    });
    return found;
}

// ---------------------------------------------------------------- inventory

test("the region follows the manifest hierarchy and exposes no refresh counter", async () => {
    const f = await fixture();

    // The panel is a foldout with the manifest id, and it owns the system-prompt field and
    // the three request actions.
    const panel = f.byNav(PANEL);
    assert.ok(panel, "the prompt enhancement panel carries its manifest id");
    assert.equal(panel.tagName, "DETAILS");
    const mode = f.byNav(MODE);
    assert.equal(mode.tagName, "SELECT");
    assert.deepEqual(mode.children.map((option) => option.value), ["off", "automatic", "review_first"]);
    assert.deepEqual(mode.children.map((option) => option.textContent), ["Off", "Automatic", "Review first"]);
    assert.equal(mode.value, "off");

    const systemPrompt = f.byNav(SYSTEM_PROMPT);
    assert.equal(systemPrompt.tagName, "TEXTAREA");
    assert.ok(isDescendant(panel, systemPrompt), "the system prompt lives inside Prompt Enhancement");

    for (const id of [PREPARE, REGENERATE_ALL, APPROVE]) {
        const control = f.byNav(id);
        assert.equal(control.tagName, "BUTTON", `${id} is a button`);
        assert.ok(isDescendant(panel, control), `${id} lives inside Prompt Enhancement`);
    }
    assert.equal(f.byNav(PREPARE).textContent, "Prepare prompts");
    assert.equal(f.byNav(REGENERATE_ALL).textContent, "Regenerate all");
    assert.equal(f.byNav(APPROVE).textContent, "Approve and generate");

    // The user brief moved to the general area, together with the bulk seed toggle.
    const brief = f.byNav(USER_PROMPT);
    const bulk = f.byNav(BULK_SEEDS);
    assert.equal(brief.tagName, "TEXTAREA");
    assert.equal(bulk.tagName, "INPUT");
    assert.equal(bulk.type, "checkbox");
    assert.equal(isDescendant(panel, brief), false, "the user brief is not inside Prompt Enhancement");
    assert.equal(isDescendant(panel, bulk), false, "the bulk seed control is not inside Prompt Enhancement");
    const general = f.runtime().generalSettings;
    assert.ok(general, "the general settings row exists");
    assert.ok(isDescendant(general, brief));
    assert.ok(isDescendant(general, bulk));
    const rootChildren = f.runtime().root.children;
    assert.ok(rootChildren.indexOf(general) >= 0);
    assert.ok(rootChildren.indexOf(general) < rootChildren.indexOf(f.runtime().cards),
        "the general row sits above the card row");

    const status = f.byNav(STATUS);
    assert.equal(status.getAttribute("role"), "status");
    assert.equal(status.getAttribute("aria-live"), "polite");
    assert.equal(status.textContent, "Queue to prepare prompts");

    // Every card exposes its review surface and the per-clip action.
    for (const clipId of ["clip_1", "clip_2"]) {
        assert.equal(f.byNav(clipEnhancedPrompt(clipId)).tagName, "DIV");
        assert.equal(f.byNav(clipRegenerate(clipId)).tagName, "BUTTON");
        assert.equal(f.byNav(clipCopyText(clipId)).tagName, "BUTTON");
        assert.equal(f.byNav(clipExpandPrompt(clipId)).tagName, "BUTTON");
        assert.equal(f.byNav(clipReviewState(clipId)).getAttribute("role"), "status");
    }

    // The pre-existing reference editor and card row are untouched members of the root.
    assert.ok(rootChildren.includes(f.runtime().refsSection));
    assert.ok(rootChildren.includes(f.runtime().cards));
    assert.ok(textOf(panel).includes(
        "Enhancement sends the scene brief, your system prompt and the referenced images"
        + " to the configured online model once per new proposal.",
    ));

    // Stable, unique ai-nav ids anywhere in the region; the superseded interactive ids
    // are gone. The step-05 region contract (proposal text + Approve state) is carried by
    // the real surfaces - each card's review block and the Approve control - so no inert
    // mirror node exists.
    const ids = f.allNavIds();
    assert.equal(new Set(ids).size, ids.length, "every ai-nav id is unique");
    for (const dead of [
        "extender.prompt-enhancement.brief",
        "extender.prompt-enhancement.refresh",
        "extender.prompt-enhancement.view-prompt",
    ]) {
        assert.equal(ids.includes(dead), false, `${dead} is retired`);
    }
    for (const retired of [
        "extender.prompt-enhancement.prompts",
        "extender.prompt-enhancement.approve-generate",
    ]) {
        assert.equal(ids.includes(retired), false, `${retired} is retired, not mirrored`);
    }
    assert.deepEqual(
        ids.filter((id) => id.startsWith("extender.clip.") && id.endsWith(".enhanced-prompt")),
        [clipEnhancedPrompt("clip_1"), clipEnhancedPrompt("clip_2")],
        "each card owns the read-only proposal-text surface",
    );
    assert.equal(f.byNav(APPROVE).tagName, "BUTTON",
        "the Approve state is carried by the real control");

    // No visible refresh counter exists and no control increments the constant widget.
    assert.equal(/\brefresh\b/i.test(textOf(panel)), false, "the panel text has no refresh counter");
    assert.equal(/\brefresh\b/i.test(textOf(general)), false, "the general area has no refresh counter");
    const refreshWidget = f.widget("enhancement_refresh");
    assert.equal(refreshWidget.value, 0);
    for (const element of f.allElementsWithin(f.runtime().root)) {
        if (element.tagName !== "BUTTON") continue;
        // Only the region's and the cards' manifest controls; unrelated card controls
        // (references, color, discard) are not part of this inventory.
        if (!String(element.dataset?.aiNav || "").startsWith("extender.")) continue;
        element.dispatch("click");
    }
    await flush();
    assert.equal(refreshWidget.value, 0, "nothing increments enhancement_refresh");
});

// ---------------------------------------------------------------- linked inputs

test("linked enhancement inputs are read-only and are never written by the UI", async () => {
    const linked = await fixture({
        enhancementMode: "review_first",
        inputs: [
            { name: "enhancement_system_prompt", type: "STRING", link: 11, widget: { name: "enhancement_system_prompt" } },
            { name: "enhancement_model", type: "STRING", link: 12 },
        ],
        systemPrompt: "You are a cinematic prompt writer.",
        model: "MiniMax-Text-01",
    });

    const systemPrompt = linked.byNav(SYSTEM_PROMPT);
    assert.equal(systemPrompt.readOnly, true, "a linked system prompt is read-only");
    assert.ok(String(systemPrompt.title || "").toLowerCase().includes("linked"),
        "the control states that the value comes from the linked node");
    assert.equal(systemPrompt.value, "You are a cinematic prompt writer.", "the linked value is mirrored");

    systemPrompt.value = "a rewrite the UI must not send";
    systemPrompt.dispatch("input");
    assert.equal(linked.widget("enhancement_system_prompt").value, "You are a cinematic prompt writer.",
        "typing in a linked control never writes the native widget");

    // The model is a read-only indicator: no editor exists. A real link is a linked
    // state — the region never asks the user to wire a cable that is already wired.
    const indicator = linked.runtime().enhancementModelIndicator;
    assert.ok(indicator, "the model indicator exists");
    assert.equal(indicator.tagName, "SPAN");
    assert.match(String(indicator.textContent), /linked/i);
    assert.equal(String(indicator.textContent).includes("LLMModelPicker"), false,
        "a linked model never asks the user to link it");
    const modelEditors = linked.allElementsWithin(linked.byNav(PANEL)).filter((element) => (
        ["INPUT", "TEXTAREA", "SELECT"].includes(element.tagName)
        && String(element.value || "").includes("MiniMax-Text-01")
    ));
    assert.deepEqual(modelEditors, [], "there is no free-text model editor");

    // An empty resolved model names the expected LLMModelPicker `model` link.
    const emptyModel = await fixture({ enhancementMode: "review_first" });
    assert.ok(String(emptyModel.runtime().enhancementModelIndicator.textContent).includes("LLMModelPicker"));
    assert.ok(String(emptyModel.runtime().enhancementModelIndicator.textContent).includes("model"));

    // An unlinked system prompt is editable and syncs the native widget.
    const unlinked = await fixture({ enhancementMode: "review_first" });
    const editable = unlinked.byNav(SYSTEM_PROMPT);
    assert.equal(editable.readOnly, false);
    editable.value = "A local system prompt";
    editable.dispatch("input");
    assert.equal(unlinked.widget("enhancement_system_prompt").value, "A local system prompt",
        "an unlinked control writes the native widget");
});

// ---------------------------------------------------------------- paint

test("render repaints the region, so the lifecycle is never dependent on the cards", async () => {
    const f = await fixture();
    assert.equal(f.statusText(), "Queue to prepare prompts");

    f.setEnhancement({ status: "changed", mode: "automatic", changeCategories: ["brief"] });
    f.run("render(node, node.__h3Extender)");
    assert.equal(f.statusText(), OUT_OF_DATE_TEXT);

    f.setEnhancement({ status: "generating" });
    f.run("render(node, node.__h3Extender)");
    assert.equal(f.statusText(), "Generating with the approved prompts…");
});

test("paintEnhancementRegion alone renders every lifecycle state with render stubbed", async () => {
    const f = await fixture({ enhancementMode: "review_first" });
    f.stubRender();

    const cases = [
        ["idle", "Queue to prepare prompts"],
        ["preparing", "Preparing prompts…"],
        ["queued", "Queued — waiting behind other work…"],
        ["ready", READY_TEXT],
        ["generating", "Generating with the approved prompts…"],
        ["done", "Generated with the approved prompts"],
        ["error", "Provider rejected the request (400)."],
    ];
    for (const [status, expected] of cases) {
        f.setEnhancement({
            status,
            identity: status === "ready" ? IDENTITY : "",
            entries: status === "ready" ? ENTRIES : [],
            appliedClipIds: new Set(),
            changeCategories: [],
            message: status === "error" ? "Provider rejected the request (400)." : "",
            applied: status === "done",
            superseded: false,
        });
        f.paint();
        assert.equal(f.statusText(), expected, `status text for ${status}`);
        assert.equal(f.byNav(APPROVE).disabled, status !== "ready", `Approve enablement for ${status}`);
    }

    // The out-of-date sentence is built from the sanitized change categories.
    f.setEnhancement({
        status: "stale",
        identity: "",
        entries: ENTRIES,
        appliedClipIds: new Set(),
        changeCategories: ["brief"],
        applied: false,
        superseded: true,
    });
    f.paint();
    assert.equal(f.statusText(), OUT_OF_DATE_TEXT);
    f.setEnhancement({
        status: "ready",
        identity: IDENTITY,
        entries: ENTRIES,
        appliedClipIds: new Set(),
        changeCategories: [],
        applied: false,
        superseded: false,
        message: "",
    });
    f.paint();
    assert.equal(f.statusText(), READY_TEXT);
    assert.equal(f.byNav(APPROVE).disabled, false);
});

// ---------------------------------------------------------------- AC5 mode transitions

test("mode transitions follow the native widget and any switch to Off clears the proposal UI", async () => {
    const f = await fixture({ enhancementMode: "review_first", motionContext: false });
    f.stubRender();
    const modeWidget = f.widget("enhancement_mode");
    const select = f.byNav(MODE);

    f.readyPayload();
    assert.equal(f.enhancement().identity, IDENTITY);
    assert.deepEqual(f.state().clips.map((entry) => entry.prompt), ["clip_1 card prompt", "clip_2 card prompt"]);

    for (const next of ["automatic", "review_first", "automatic", "off"]) {
        select.value = next;
        select.dispatch("change");
        assert.equal(modeWidget.value, next, "native enhancement_mode follows the control");
        assert.equal(f.enhancement().mode, next);
        assert.equal(select.value, next);
    }

    // Off clears identity, entries, categories and the approval carrier.
    assert.equal(f.enhancement().identity, "");
    assert.deepEqual(Array.from(f.enhancement().entries), []);
    assert.deepEqual(Array.from(f.enhancement().changeCategories), []);
    assert.equal(f.widget("enhancement_approval").value, "");
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.deepEqual(Array.from(f.enhancement().appliedClipIds || []), []);
    assert.equal(f.statusText(), "Queue to prepare prompts");
});

// ---------------------------------------------------------------- authored mode survives a load

// The host acceptance's O4: the shipped graphs are saved with `enhancement_mode` = Review
// first / Automatic, yet a real load resolved the mode to Off and left every Manual control
// disabled until the mode was reselected. The persisted native widget is the authority; a
// configure/rebuild repaint must adopt it and must never write the region's own copy back.
test("the authored enhancement mode survives the frontend's configure/rebuild order", async () => {
    for (const authored of ["review_first", "automatic"]) {
        const f = await fixture({ enhancementMode: authored, motionContext: false, loadOrder: true });
        assert.equal(f.widget("enhancement_mode").value, authored,
            `the native widget keeps the authored ${authored} after the load`);
        assert.equal(f.byNav(MODE).value, authored,
            `the Mode control renders the authored ${authored}`);
        assert.equal(f.enhancement().mode, authored, `the region adopted the authored ${authored}`);
        assert.equal(f.byNav(PREPARE).disabled, authored !== "review_first",
            "the Manual controls follow the authored mode (Prepare only in Review first)");
    }

    // A graph deliberately saved as Off must still load as Off: the repair adopts the
    // persisted value, it never forces a default.
    const off = await fixture({ enhancementMode: "off", motionContext: false, loadOrder: true });
    assert.equal(off.widget("enhancement_mode").value, "off");
    assert.equal(off.byNav(MODE).value, "off");
    assert.equal(off.enhancement().mode, "off");
    assert.equal(off.byNav(PREPARE).disabled, true);
});

test("a region repaint adopts the persisted mode instead of writing its own copy back", async () => {
    // A load/rebuild repaint runs while the runtime copy is still the construction default.
    const loaded = await fixture({ enhancementMode: "review_first", motionContext: false });
    const select = loaded.byNav(MODE);
    loaded.setEnhancement({ mode: "off" });
    loaded.paint();
    assert.equal(loaded.widget("enhancement_mode").value, "review_first",
        "a stale runtime mode never overwrites the persisted widget");
    assert.equal(loaded.enhancement().mode, "review_first", "the repaint adopts the persisted mode");
    assert.equal(select.value, "review_first", "the Mode control renders the persisted mode");
    assert.equal(loaded.byNav(PREPARE).disabled, false, "Review first offers Prepare");

    // The other direction too: a persisted Off is never upgraded to a runtime default.
    const offLoaded = await fixture({ enhancementMode: "off", motionContext: false });
    offLoaded.setEnhancement({ mode: "review_first" });
    offLoaded.paint();
    assert.equal(offLoaded.widget("enhancement_mode").value, "off",
        "the persisted Off is the authority, not the runtime copy");
    assert.equal(offLoaded.enhancement().mode, "off");
    assert.equal(offLoaded.byNav(MODE).value, "off");
    assert.equal(offLoaded.byNav(PREPARE).disabled, true);
});

// ---------------------------------------------------------------- AC4 review-first prepare

test("a review-first prepare Queue does not advance seeds", async () => {
    const f = await fixture({
        clips: [clip("clip_1", 10), clip("clip_2", 20, "fixed"), clip("clip_3", 30)],
        enhancementMode: "review_first",
    });
    f.stubRender();
    const before = f.state().clips.map((entry) => entry.seed);

    const queued = f.queue();

    assert.equal(queued.approval, "");
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), before);
    assert.equal(f.enhancement().status, "preparing");
    assert.equal(f.enhancement().submission, "");
    assert.equal(f.widget("enhancement_approval").value, "");
    assert.equal(f.statusText(), "Preparing prompts…");
});

test("an Off Queue keeps the existing seed advance and never touches the approval carrier", async () => {
    const f = await fixture({ clips: [clip("clip_1", 10), clip("clip_2", 20)], enhancementMode: "off" });
    f.stubRender();

    f.queue();

    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [11, 21]);
    assert.equal(f.enhancement().status, "idle");
    assert.equal(f.enhancement().submission, "");
    assert.equal(f.widget("enhancement_approval").value, "");
    assert.equal(f.byNav(APPROVE).disabled, true);
});

// ---------------------------------------------------------------- action enablement

test("the action family is enable-gated by proposal completeness, mode and in-flight state", async () => {
    const f = await fixture({
        clips: [clip("clip_1", 10, "fixed"), clip("clip_2", 20, "fixed")],
        enhancementMode: "review_first",
        motionContext: false,
    });
    const perClip = () => f.byNav(clipRegenerate("clip_1"));

    // No proposal: Prepare is offered, regeneration and Approve are not.
    assert.equal(f.byNav(PREPARE).disabled, false);
    assert.equal(f.byNav(REGENERATE_ALL).disabled, true);
    assert.equal(perClip().disabled, true);
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.equal(f.byNav(clipCopyText("clip_1")).disabled, true);

    // A complete current proposal enables both regeneration scopes and Approve.
    f.readyPayload();
    assert.equal(f.byNav(PREPARE).disabled, false);
    assert.equal(f.byNav(REGENERATE_ALL).disabled, false);
    assert.equal(perClip().disabled, false);
    assert.equal(f.byNav(APPROVE).disabled, false);

    // Automatic offers no Manual action: the next Run would ignore the prepared prompts and
    // the click would spend a prompt-only request for nothing.
    const select = f.byNav(MODE);
    select.value = "automatic";
    select.dispatch("change");
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.equal(f.byNav(PREPARE).disabled, true, "Prepare is Review-first only");
    assert.equal(f.byNav(REGENERATE_ALL).disabled, true, "Regenerate all is Review-first only");
    assert.equal(perClip().disabled, true, "the per-clip Regenerate is Review-first only");

    // A refresh in flight owns the node: every control of that node is disabled.
    select.value = "review_first";
    select.dispatch("change");
    f.run("pendingInFlight(node.__h3Extender).set('prompt-9', { nonce: 'n', kind: 'prepare', scope: 'all' })");
    f.paint();
    assert.equal(f.byNav(PREPARE).disabled, true, "Prepare is disabled while in flight");
    assert.equal(f.byNav(REGENERATE_ALL).disabled, true, "Regenerate all is disabled while in flight");
    assert.equal(perClip().disabled, true, "the per-clip Regenerate is disabled while in flight");
    assert.equal(f.byNav(APPROVE).disabled, true, "Approve is disabled while in flight");

    // Off makes the region inert.
    f.run("pendingInFlight(node.__h3Extender).clear()");
    select.value = "off";
    select.dispatch("change");
    assert.equal(f.byNav(PREPARE).disabled, true);
    assert.equal(f.byNav(REGENERATE_ALL).disabled, true);
    assert.equal(perClip().disabled, true);
    assert.equal(f.byNav(APPROVE).disabled, true);
});

// ---------------------------------------------------------------- immediate actions

test("Prepare, Regenerate all and per-clip Regenerate submit one prompt-only envelope each", async () => {
    const f = await fixture({ enhancementMode: "review_first", motionContext: false });
    const submissionCarrier = (index) => JSON.parse(
        f.submissions[index].payload.output["7"].inputs.enhancement_approval,
    );

    // Prepare is the first-use action.
    f.byNav(PREPARE).dispatch("click");
    await flush();
    assert.equal(f.submissions.length, 1, "Prepare submits exactly one prompt-only pass");
    assert.deepEqual(JSON.parse(JSON.stringify(f.submissions[0].options)),
        { partialExecutionTargets: ["h3_prompt_only_sink"] });
    assert.equal(submissionCarrier(0).kind, "prepare");
    assert.equal(submissionCarrier(0).scope, "all");
    assert.equal(f.app.queuePrompt, undefined, "the ordinary Queue is never called");
    assert.equal(f.enhancement().status, "preparing");

    // While the record is in flight a second click does not submit.
    f.byNav(REGENERATE_ALL).dispatch("click");
    await flush();
    assert.equal(f.submissions.length, 1);
    assert.equal(f.byNav(REGENERATE_ALL).disabled, true, "the second action is not offered");
    // The action itself refuses as well, not only the disabled control.
    assert.equal(await f.submit("regenerate", "all"), false);
    assert.ok(f.noticeText().length > 0, "the refusal is visible");

    // Release it with the correlated payload, then Regenerate all.
    f.executed("prompt-1");
    assert.equal(f.enhancement().status, "ready");
    f.byNav(REGENERATE_ALL).dispatch("click");
    await flush();
    assert.equal(f.submissions.length, 2);
    assert.equal(submissionCarrier(1).kind, "regenerate");
    assert.equal(submissionCarrier(1).scope, "all");
    assert.equal(f.enhancement().status, "preparing");

    f.executed("prompt-2");
    f.byNav(clipRegenerate("clip_2")).dispatch("click");
    await flush();
    assert.equal(f.submissions.length, 3);
    assert.equal(submissionCarrier(2).kind, "regenerate");
    assert.equal(submissionCarrier(2).scope, "clip_2");

    // No carrier value is ever reused, and none leaks into a native widget.
    assert.notEqual(submissionCarrier(0).nonce, submissionCarrier(1).nonce);
    assert.equal(f.widget("enhancement_approval").value, "");
});

// ---------------------------------------------------------------- full text

test("the full 8,000-character proposal is shown exactly, selectable and scrollable", async () => {
    const f = await fixture({ enhancementMode: "review_first", motionContext: false });
    const markup = "<b>bold</b><img src=x onerror=alert(1)><script>alert(2)</script>";
    const unicode = "中文场景 🎬 émoji — ünïcode — عربى";
    const tags = "<lora:cinematic:0.8> <shift:2> <camera:dolly-in>";
    const tail = "TAIL-MARKER-END";
    const head = `${markup}\n${unicode}\n${tags}\n`;
    const filler = "a long synthetic line with <angle> & ampersand and a newline\n";
    let body = head;
    while (body.length + filler.length + tail.length <= 8000) body += filler;
    const longPrompt = body + "x".repeat(Math.max(0, 8000 - body.length - tail.length)) + tail;
    assert.equal(longPrompt.length, 8000);

    f.complete({
        enhancement_status: "ready",
        enhancement_identity: IDENTITY,
        enhancement_entries: [{ clip_id: "clip_1", label: "Long", prompt: longPrompt }],
    });

    const review = f.cardReview("clip_1");
    assert.ok(review, "the review block exists for the covered clip");
    assert.equal(review.textContent, longPrompt, "the exact bytes are rendered in full");
    assert.equal(review.textContent.length, 8000);
    assert.ok(review.textContent.endsWith(tail), "the tail marker is present");
    assert.equal(review.textContent.includes("…"), false, "no ellipsis truncation is applied by the region");
    assert.equal(review.style.whiteSpace, "pre-wrap", "whitespace is preserved");
    assert.equal(review.style.overflowY, "auto", "the review text has its own scroll area");
    assert.equal(review.style.overflowWrap, "anywhere", "a long token cannot overflow the card");
    assert.equal(review.style.userSelect, "text", "the text is selectable");

    // Markup-like payload text is a text node, never an element.
    assert.equal(
        f.allElementsWithin(review).some((element) => ["B", "IMG", "SCRIPT"].includes(element.tagName)),
        false,
        "no element is created from payload text",
    );
    // Nothing is written into the editable card text without a click.
    assert.equal(f.findPrompt("clip_1").value, "clip_1 card prompt");
    assert.equal(f.state().clips[0].prompt, "clip_1 card prompt");

    // The display cap is gone; only the status/notice messages keep their own bound.
    assert.equal(source.includes("ENHANCEMENT_PROMPT_LIMIT"), false, "the display cap constant is deleted");
    assert.equal(source.includes("capEnhancementText(entry?.prompt"), false, "no prompt is capped for display");

    // No HTML sink exists anywhere in the module.
    assert.equal(source.includes("innerHTML"), false);
    assert.equal(/insertAdjacentHTML/.test(source), false);
    assert.equal(/outerHTML\s*=/.test(source), false);
});

// ---------------------------------------------------------------- state labels + Copy

test("Proposed, Applied and Out of date land on exactly the clips they describe", async () => {
    const f = await fixture({ enhancementMode: "review_first", motionContext: false });

    // A ready payload covers clip_1 only.
    f.complete({
        enhancement_status: "ready",
        enhancement_identity: IDENTITY,
        enhancement_entries: [{ clip_id: "clip_1", label: "Opening", prompt: ENTRIES[0].prompt }],
    });
    assert.equal(f.cardReviewState("clip_1"), "proposed");
    assert.equal(f.cardReviewState("clip_2"), "", "an uncovered clip shows no proposal label");
    assert.equal(f.cardReview("clip_1").textContent, ENTRIES[0].prompt);
    assert.equal(f.cardReview("clip_2").textContent, "", "an uncovered clip shows no proposal text");
    assert.equal(f.byNav(clipCopyText("clip_2")).disabled, true);
    assert.equal(f.byNav(APPROVE).disabled, false);

    // Nothing is written without the click.
    assert.equal(f.findPrompt("clip_1").value, "clip_1 card prompt");

    // Copy is clipboard-only: it writes the shown text to the clipboard and nothing else.
    const approvalBefore = f.widget("enhancement_approval").value;
    f.byNav(clipCopyText("clip_1")).dispatch("click");
    await flush();
    assert.deepEqual(f.clipboardWrites, [ENTRIES[0].prompt], "the clipboard received the shown text");
    assert.equal(f.state().clips[0].prompt, "clip_1 card prompt", "Copy never writes the clip prompt");
    assert.equal(f.findPrompt("clip_1").value, "clip_1 card prompt");
    assert.equal(f.state().clips[1].prompt, "clip_2 card prompt", "the other clip is untouched");
    assert.equal(f.enhancement().status, "ready", "Copy never stales the proposal");
    assert.equal(f.cardReviewState("clip_1"), "proposed");
    assert.equal(f.byNav(APPROVE).disabled, false, "Copy leaves Approve enabled");
    assert.equal(f.widget("enhancement_approval").value, approvalBefore);
    assert.equal(f.noticeText(), "Text copied to the clipboard");

    // A done payload marks Applied only for the clips the render actually sampled.
    f.complete({
        enhancement_status: "done",
        enhancement_identity: IDENTITY,
        enhancement_entries: ENTRIES,
        generated: [2],
    });
    assert.equal(f.enhancement().status, "done");
    assert.equal(f.cardReviewState("clip_2"), "applied");
    assert.equal(f.cardReviewState("clip_1"), "proposed", "an unsampled clip is never marked Applied");
    assert.equal(f.cardReview("clip_1").textContent, ENTRIES[0].prompt);
    assert.equal(f.cardReview("clip_2").textContent, ENTRIES[1].prompt);
    assert.equal(f.byNav(APPROVE).disabled, true);

    // A failure is never Applied.
    f.complete({ enhancement_status: "error", enhancement_message: "Provider rejected the request (400)." });
    assert.equal(f.enhancement().status, "error");
    assert.notEqual(f.cardReviewState("clip_2"), "applied");
});

test("a source edit or a stale payload moves a ready proposal to out of date", async () => {
    const f = await fixture({ enhancementMode: "review_first", motionContext: false });
    f.readyPayload();
    assert.equal(f.enhancement().status, "ready");

    // The user brief is a source edit.
    const brief = f.byNav(USER_PROMPT);
    brief.value = "A different scene brief";
    brief.dispatch("input");
    assert.equal(f.widget("scene_brief").value, "A different scene brief");
    assert.equal(f.enhancement().status, "changed");
    assert.equal(f.statusText(), OUT_OF_DATE_TEXT);
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.equal(f.byNav(PREPARE).disabled, false, "Prepare is what requests a new proposal");

    // A stale payload supersedes the previous prompts and disables Approve.
    f.readyPayload();
    f.stalePayload();
    assert.equal(f.statusText(), OUT_OF_DATE_TEXT);
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.equal(f.enhancement().superseded, true);
    assert.equal(f.enhancement().identity, "");
    assert.equal(f.cardReviewState("clip_1"), "out_of_date");
    assert.equal(f.cardReview("clip_1").textContent, ENTRIES[0].prompt,
        "the superseded prompts stay visible for comparison");
});

test("a Validated toggle only marks out of date when the clip left the covered set", async () => {
    // Un-validating a covered clip keeps the current proposal and identity.
    const coveredFixture = await fixture({
        clips: [clip("clip_1", 10, "increment", true), clip("clip_2", 20, "increment", true)],
        enhancementMode: "review_first",
        motionContext: false,
    });
    coveredFixture.readyPayload(); // covers clip_1 and clip_2
    const covered = coveredFixture.findCheckboxes()[0];
    covered.checked = false;
    await Promise.all(covered.dispatch("change"));
    assert.equal(coveredFixture.state().clips[0].validated, false);
    assert.equal(coveredFixture.enhancement().status, "ready");
    assert.equal(coveredFixture.enhancement().identity, IDENTITY);
    assert.equal(coveredFixture.byNav(APPROVE).disabled, false);

    // Un-validating a clip the payload does not cover makes it newly eligible.
    const uncoveredFixture = await fixture({
        clips: [
            clip("clip_1", 10, "increment", true),
            clip("clip_2", 20, "increment", true),
            clip("clip_3", 30, "increment", true),
        ],
        enhancementMode: "review_first",
        motionContext: false,
    });
    uncoveredFixture.readyPayload(); // does not cover clip_3
    const uncovered = uncoveredFixture.findCheckboxes()[2];
    uncovered.checked = false;
    await Promise.all(uncovered.dispatch("change"));
    assert.equal(uncoveredFixture.state().clips[2].validated, false);
    assert.equal(uncoveredFixture.enhancement().status, "changed");
    assert.deepEqual(Array.from(uncoveredFixture.enhancement().changeCategories), ["newly eligible clip"]);
    assert.equal(uncoveredFixture.byNav(APPROVE).disabled, true);
});

// ---------------------------------------------------------------- mode guidance

test("unsupported local state shows guidance naming the supported enhancement path", async () => {
    // Motion ON contradicts the supported path; the bulk toggle is disabled with guidance.
    const motionOn = await fixture({ enhancementMode: "review_first", motionContext: true, bulkSeeds: true });
    assert.ok(String(motionOn.runtime().enhancementGuidance.textContent).includes(SUPPORTED_PATH));
    assert.ok(String(motionOn.runtime().enhancementGuidance.textContent).includes("MOTION: OFF"));
    assert.equal(motionOn.byNav(BULK_SEEDS).disabled, true);
    assert.ok(String(motionOn.runtime().bulkSeedGuidance.textContent).includes("REF2VA"));
    assert.equal(motionOn.widget("bulk_randomize_seeds").value, true, "the stored value is preserved");

    // A non-full-batch run mode is named as well.
    const clipByClip = await fixture({
        enhancementMode: "review_first", motionContext: false, runMode: "clip_by_clip",
    });
    assert.ok(String(clipByClip.runtime().enhancementGuidance.textContent).includes("full_batch"));

    // A wired Prompt Pack is named as well.
    const pack = await fixture({
        enhancementMode: "review_first",
        motionContext: false,
        inputs: [{ name: "prompt_pack", type: "PROMPT_PACK", link: 21 }],
    });
    assert.ok(String(pack.runtime().enhancementGuidance.textContent).includes("Prompt Pack"));

    // The supported path shows no guidance and keeps the toggle usable.
    const supported = await fixture({ enhancementMode: "review_first", motionContext: false });
    assert.equal(String(supported.runtime().enhancementGuidance.textContent || ""), "");
    assert.equal(supported.byNav(BULK_SEEDS).disabled, false);
    assert.equal(String(supported.runtime().bulkSeedGuidance.textContent || ""), "");

    // FL2VA disables the toggle with its guidance and preserves the stored value.
    const fl2va = await fixture({ enhancementMode: "review_first", motionContext: false, bulkSeeds: true });
    fl2va.run("node.widgets.find(w => w.name === 'generation_mode').value = 'fl2va'");
    fl2va.run("node.__h3Extender.state.generation_mode = 'fl2va'; render(node, node.__h3Extender)");
    assert.equal(fl2va.byNav(BULK_SEEDS).disabled, true);
    assert.ok(String(fl2va.runtime().bulkSeedGuidance.textContent).includes("REF2VA"));
    assert.equal(fl2va.widget("bulk_randomize_seeds").value, true);
});

// ---------------------------------------------------------------- bulk seeds

test("the bulk override rolls a fresh seed per admitted render and Off restores the policy", async () => {
    const f = await fixture({
        clips: [clip("fixed", 30, "fixed"), clip("up", 10, "increment"), clip("valid", 40, "increment", true)],
        motionContext: false,
        bulkSeeds: true,
    });
    const inactiveBefore = f.state().mode_clips.fl2va[0].seed;
    f.run("var h3Roll = 1000; randomSeed = () => h3Roll++");

    // The native widget is the storage: On is reported from it after a reload.
    assert.equal(f.byNav(BULK_SEEDS).checked, true);
    assert.equal(f.runtime().bulkRandomizeSeeds, true);
    assert.equal(f.widget("bulk_randomize_seeds").value, true);

    // Every admitted render — the first one after the override is switched on included —
    // serializes a fresh seed for each non-validated clip, whatever its per-clip policy.
    const first = f.queue();
    assert.equal(first.clips[0].seed, 1000, "the first admitted render samples a fresh roll");
    assert.equal(first.clips[1].seed, 1001);
    assert.notEqual(first.clips[0].seed, 30, "the stored fixed seed is not submitted");
    assert.equal(f.state().clips[0].seed_mode, "fixed", "the per-clip policy is never modified");
    assert.equal(f.state().clips[1].seed_mode, "increment");
    assert.equal(f.state().clips[2].validated, true);
    assert.equal(f.state().clips[2].seed, 40, "a validated clip is never touched");
    assert.equal(f.state().mode_clips.fl2va[0].seed, inactiveBefore, "the inactive timeline is never touched");

    // A blocked (prepare/stale/error) payload restores exactly what the roll changed: a pass
    // that rendered nothing burns no seed.
    f.complete({ enhancement_status: "ready", clips_json: JSON.stringify(first.payload) });
    assert.equal(f.state().clips[0].seed, 30);
    assert.equal(f.state().clips[1].seed, 10);

    // The next admitted render samples its own fresh roll.
    const second = f.queue();
    assert.equal(second.clips[0].seed, 1002);
    assert.equal(second.clips[1].seed, 1003);
    assert.notEqual(first.clips[0].seed, second.clips[0].seed);

    // Off restores the per-clip policy and leaves the most recently displayed seed.
    const toggle = f.byNav(BULK_SEEDS);
    toggle.checked = false;
    toggle.dispatch("change");
    assert.equal(f.widget("bulk_randomize_seeds").value, false);
    assert.equal(f.runtime().bulkRandomizeSeeds, false);
    const displayed = f.state().clips[0].seed;
    const offFirst = f.queue();
    const offSecond = f.queue();
    assert.equal(offFirst.clips[0].seed, displayed, "the most recently displayed seed stays in place");
    assert.equal(offSecond.clips[0].seed, displayed, "a fixed clip is reused under its own policy");
    assert.equal(offSecond.clips[1].seed, offFirst.clips[1].seed + 1, "an increment clip still advances");

    // A newly created clip of the active timeline receives a fresh seed when created.
    let current = f.state().clips.length;
    const expected = 4242;
    f.run(`randomSeed = () => ${expected}`);
    const add = f.findIn(f.runtime().toolbar, (element) => element.tagName === "BUTTON" && element.textContent === "+ Add Clip");
    add.dispatch("click");
    assert.equal(f.state().clips.length, current + 1);
    assert.equal(f.state().clips[current].seed, expected);
    assert.equal(f.state().clips[current].seed_mode, "randomize");
});

test("the bulk override storage survives a rebuild through the native widget", async () => {
    const f = await fixture({ motionContext: false, bulkSeeds: true });
    assert.equal(f.byNav(BULK_SEEDS).checked, true);

    // A rebuilt UI reads the same native widget value: no separate transient flag exists.
    f.run("delete node.__h3Extender; node.__h3Extender = null");
    f.run("buildUi(node); updateHidden(node, node.__h3Extender)");
    assert.equal(f.runtime().bulkRandomizeSeeds, true);
    assert.equal(f.byNav(BULK_SEEDS).checked, true);

    // Toggling Off writes the native widget, which is what serializes into widgets_values.
    const toggle = f.byNav(BULK_SEEDS);
    toggle.checked = false;
    toggle.dispatch("change");
    assert.equal(f.widget("bulk_randomize_seeds").value, false);
    f.run("delete node.__h3Extender; node.__h3Extender = null");
    f.run("buildUi(node); updateHidden(node, node.__h3Extender)");
    assert.equal(f.runtime().bulkRandomizeSeeds, false);
    assert.equal(f.byNav(BULK_SEEDS).checked, false);
});

// ---------------------------------------------------------------- advance only what rendered

test("a completion keeps a seed only for a clip the payload reports as sampled", async () => {
    const f = await fixture({
        clips: [clip("a", 10), clip("b", 10), clip("c", 10)],
        motionContext: false,
    });

    const submitted = f.queue();
    assert.equal(submitted.clips.length, 3);
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [11, 11, 11]);

    // a sampled, b served from a checkpoint, c reported validated.
    f.complete({
        generated: [1],
        cached_clip_ids: ["b"],
        validated_clip_ids: ["c"],
    });
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [11, 10, 10]);
});

test("a blocked payload and a Full-Batch interrupt restore every clip", async () => {
    const blocked = await fixture({
        clips: [clip("a", 10), clip("b", 10)],
        enhancementMode: "off",
        motionContext: false,
    });
    blocked.queue();
    assert.deepEqual(blocked.state().clips.map((entry) => entry.seed), [11, 11]);
    blocked.readyPayload();
    assert.deepEqual(blocked.state().clips.map((entry) => entry.seed), [10, 10],
        "a ready payload advances nothing");

    // A stale payload is a blocked pass too: a superseded proposal renders nothing.
    blocked.queue();
    blocked.stalePayload();
    assert.deepEqual(blocked.state().clips.map((entry) => entry.seed), [10, 10],
        "a stale payload advances nothing");

    const interrupted = await fixture({ clips: [clip("a", 10), clip("b", 10)], motionContext: false });
    interrupted.queue();
    const renderedWith = interrupted.state().clips.map((entry) => entry.seed);
    interrupted.complete({ generated: [1], checkpoint_interrupted: true });
    assert.deepEqual(interrupted.state().clips.map((entry) => entry.seed), [10, 10],
        "an interrupted completion keeps the values the completed clips rendered with");
    assert.ok(interrupted.state().resume_nonce, "the resume transaction is armed");
    assert.notDeepEqual(renderedWith, [10, 10], "the interrupted completion had advanced before the restore");

    // The resume submission carries the recorded seeds again.
    const resumed = interrupted.queue();
    assert.deepEqual(resumed.clips.map((entry) => entry.seed), [10, 10]);
});

test("an execution terminal event restores the seeds no execution earned", async () => {
    const f = await fixture({ clips: [clip("a", 10)], motionContext: false });
    f.attachGraph();
    f.queue();
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [11]);

    f.emit("execution_error", { node_id: 7, prompt_id: "prompt-errored", exception_message: "synthetic" });
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [10],
        "a failed execution burns no seed");

    // A second terminal event cannot rewind further.
    f.queue();
    f.emit("execution_interrupted", { node_id: 7, prompt_id: "prompt-killed" });
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [10]);
});

test("an approval and a prompt-only action never advance a peer's seed", async () => {
    const f = await fixture({
        clips: [clip("a", 10), clip("b", 20), clip("c", 30)],
        enhancementMode: "automatic",
        motionContext: false,
    });
    f.attachGraph();

    // A deliberate generation advances every unvalidated clip at admission.
    const generation = f.queue();
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [11, 21, 31]);
    f.complete(generation);

    // One clip is prepared again and approved: the peers keep the seeds their checkpoints
    // recorded, so the review flow re-renders only the changed clip.
    const select = f.byNav(MODE);
    select.value = "review_first";
    select.dispatch("change");
    f.readyPayload({ enhancement_mode: "review_first" });
    f.app.queuePrompt = () => Promise.resolve(true);
    await f.approve();
    f.queue();
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [11, 21, 31],
        "an approval submission advances nothing");

    // A prompt-only action never reaches the queue hooks at all.
    await f.submit("regenerate", "a");
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [11, 21, 31]);
});

// ---------------------------------------------------------------- fresh-epoch admission

// The first render after the bulk override is switched on must submit a fresh seed. Selecting
// a seed only at queue completion left the very first deliberate render on the fixed card
// seed, so the override looked stored but changed nothing until the second render.
test("a newly enabled bulk override submits a fresh seed on the first deliberate Automatic render", async () => {
    const f = await fixture({
        clips: [clip("fixed", 30, "fixed"), clip("peer", 20, "increment", true)],
        enhancementMode: "automatic",
        motionContext: false,
        bulkSeeds: true,
    });
    f.stubRender();
    f.run("var h3FreshRoll = 5000; randomSeed = () => h3FreshRoll++");

    const first = f.queue();
    // The serialized input — the value the real sampler consumes — carries the fresh seed,
    // not the fixed 30 the card stored before the override was enabled.
    assert.equal(first.clips[0].seed, 5000, "the serialized seed is the fresh epoch seed");
    assert.notEqual(first.clips[0].seed, 30);
    assert.equal(first.clips[0].seed_mode, "fixed", "the per-clip policy is untouched");
    assert.equal(first.clips[1].seed, 20, "a validated clip keeps its seed");

    // The completion confirms the sampled seed, and the persisted descriptor agrees with
    // both the serialized input and the value the sampler consumed.
    f.complete({
        clips_json: JSON.stringify(first.payload),
        generated: [1],
        validated_clip_ids: ["peer"],
    });
    const descriptor = f.state().clips.find((entry) => entry.id === "fixed");
    assert.equal(descriptor.seed, 5000, "the persisted descriptor records the sampled seed");
    assert.equal(descriptor.seed, first.clips[0].seed,
        "serialized seed == sampler seed == persisted descriptor seed");
    assert.equal(f.jsonWidget.value.includes("\"seed\":30"), false,
        "the stale fixed seed is nowhere in the persisted clips payload");

    // The next deliberate render picks its own fresh seed before its own serialization.
    const second = f.queue();
    assert.equal(second.clips[0].seed, 5001);
    assert.notEqual(second.clips[0].seed, first.clips[0].seed,
        "two deliberate renders use two distinct effective seeds");
});

test("the first uncached Manual approval submits a fresh seed and a cached peer keeps its checkpoint", async () => {
    const f = await fixture({
        clips: [clip("peer", 10), clip("fresh", 20, "fixed")],
        enhancementMode: "review_first",
        motionContext: false,
        bulkSeeds: true,
    });
    f.stubRender();
    f.run("var h3ApprovalRoll = 6000; randomSeed = () => h3ApprovalRoll++");
    f.readyPayload();
    // The peer already has a checkpoint; `fresh` has none, so its first approval is uncached.
    f.run("node.__h3Extender.cachedClipIds = new Set(['peer'])");
    assert.equal(f.byNav(APPROVE).disabled, false);

    const submitted = [];
    f.app.queuePrompt = () => {
        // The host drains beforeQueued immediately before graphToPrompt.
        f.jsonWidget.beforeQueued({ isPartialExecution: false });
        submitted.push({
            approval: f.widget("enhancement_approval").value,
            state: JSON.parse(f.jsonWidget.value),
        });
        return Promise.resolve(true);
    };
    await f.approve();
    // The host drains afterQueued after the POST resolved.
    f.jsonWidget.afterQueued({ isPartialExecution: false });

    assert.equal(submitted.length, 1);
    assert.equal(submitted[0].approval, IDENTITY, "the approval carrier travels in this submission");
    const byId = Object.fromEntries(submitted[0].state.clips.map((entry) => [entry.id, entry.seed]));
    assert.equal(byId.fresh, 6000, "the uncached approved clip submits a fresh seed");
    assert.notEqual(byId.fresh, 20);
    assert.equal(byId.peer, 10, "the cached peer keeps the seed its checkpoint recorded");

    // The sampled clip keeps its fresh seed; the reused peer keeps its checkpoint seed.
    f.complete({
        clips_json: JSON.stringify(submitted[0].state),
        generated: [2],
        cached_clip_ids: ["peer"],
    });
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [10, 6000]);
});

test("two outstanding renders keep distinct seeds and an earlier terminal result cannot rewind the newer admission", async () => {
    const f = await fixture({
        clips: [clip("fixed", 30, "fixed")],
        enhancementMode: "automatic",
        motionContext: false,
        bulkSeeds: true,
    });
    f.stubRender();
    f.attachGraph();
    f.run("var h3QueuedRoll = 7000; randomSeed = () => h3QueuedRoll++");

    const first = f.queue();
    const second = f.queue();
    assert.deepEqual([first.clips[0].seed, second.clips[0].seed], [7000, 7001],
        "two outstanding deliberate queues use distinct effective seeds");
    assert.equal(f.state().clips[0].seed, 7001, "the newer admission owns the displayed seed");

    // The earlier submission settles as failed while the newer one is still outstanding:
    // its rollback applies only to its own roll and must not rewind the newer admission.
    f.emit("execution_error", {
        node_id: 7,
        prompt_id: "prompt-earlier",
        exception_message: "synthetic earlier failure",
    });
    assert.equal(f.state().clips[0].seed, 7001, "the later admission survives the earlier failure");

    // The later completion confirms the seed it actually sampled.
    f.complete({ clips_json: JSON.stringify(second.payload), generated: [1] });
    assert.equal(f.state().clips[0].seed, 7001);
});

test("a genuine resume keeps its seed under the bulk override", async () => {
    const f = await fixture({
        clips: [clip("fixed", 30, "fixed")],
        enhancementMode: "automatic",
        motionContext: false,
        bulkSeeds: true,
    });
    f.stubRender();
    f.run("var h3ResumeRoll = 8000; randomSeed = () => h3ResumeRoll++");
    f.run("node.__h3Extender.checkpointActive = true");

    const resumed = f.queue();
    assert.equal(resumed.clips[0].seed, 30, "a resumed run reuses the checkpoint's seed");
    assert.equal(f.state().clips[0].seed, 30);

    // A fresh epoch that a Full-Batch interrupt stops keeps the seed the completed clip
    // actually rendered with, so the resume reuses that checkpoint instead of re-rendering.
    const stopped = await fixture({
        clips: [clip("fixed", 30, "fixed")],
        enhancementMode: "automatic",
        motionContext: false,
        bulkSeeds: true,
    });
    stopped.stubRender();
    stopped.run("var h3InterruptRoll = 9000; randomSeed = () => h3InterruptRoll++");
    const first = stopped.queue();
    assert.equal(first.clips[0].seed, 9000, "the fresh epoch roll is what gets rendered");
    stopped.complete({
        clips_json: JSON.stringify(first.payload),
        generated: [1],
        checkpoint_interrupted: true,
    });
    assert.equal(stopped.state().clips[0].seed, 9000,
        "the completed clip keeps the seed it rendered with");
    const afterInterrupt = stopped.queue();
    assert.equal(afterInterrupt.clips[0].seed, 9000,
        "the resume submission reuses the rendered seed");
    assert.equal(stopped.state().clips[0].seed_mode, "fixed", "the policy is still untouched");
});

// ---------------------------------------------------------------- layout

test("the PE region is in flow, the cards keep their scroll region and prompt state survives", async () => {
    const f = await fixture({ enhancementMode: "review_first", motionContext: false });
    const runtime = f.runtime();
    // The panel body participates in the node's own layout instead of covering the
    // reference strip and the card row below it.
    assert.notEqual(runtime.enhancementBody.style.position, "absolute",
        "the open panel body is not an overlay");
    assert.notEqual(String(runtime.enhancementBody.style.zIndex), "40");
    for (const offset of ["top", "left", "right"]) {
        assert.ok(!runtime.enhancementBody.style[offset], `the body has no ${offset} offset`);
    }
    assert.equal(runtime.enhancementBody.style.position, "static");
    assert.equal(runtime.enhancementBody.style.overflowY, "auto",
        "the expanded body scrolls internally instead of pushing controls past the viewport");
    assert.equal(runtime.root.style.display, "flex");
    assert.notEqual(runtime.generalSettings.style.position, "absolute",
        "the general row is in flow, not an overlay over the cards");
    assert.equal(runtime.cards.style.overflowX, "auto", "the card row is the scroll region");
    assert.ok(Number.parseFloat(runtime.cards.style.height) > 0);

    // The disclosure reflects its own state and never touches a plan state.
    const panel = f.byNav(PANEL);
    assert.equal(panel.getAttribute("aria-expanded"), "false");
    panel.open = true;
    panel.dispatch("toggle");
    assert.equal(panel.getAttribute("aria-expanded"), "true");
    assert.equal(f.enhancement().status, "idle", "expanding changes no plan state");

    // No card element overlays the card text.
    let overlays = 0;
    walk(runtime.cards, (element) => {
        if (element.style && element.style.position === "absolute") overlays += 1;
    });
    assert.equal(overlays, 0);

    // A prompt scroll position survives a card rebuild.
    runtime.promptUiState.set("clip_1", {
        scrollTop: 120,
        scrollLeft: 7,
        selectionStart: 3,
        selectionEnd: 3,
        selectionDirection: "none",
        focused: false,
    });
    f.run("render(node, node.__h3Extender)");
    assert.equal(f.findPrompt("clip_1").scrollTop, 120);
    assert.equal(f.findPrompt("clip_1").scrollLeft, 7, "the authored prompt's horizontal scroll survives");
});

test("copy text reports a clipboard failure without mutating or disabling Approve", async () => {
    let reject = true;
    const writes = [];
    const failing = {
        async writeText(text) {
            if (reject) throw new Error("clipboard denied");
            writes.push(String(text));
        },
    };
    const f = await fixture({
        enhancementMode: "review_first",
        motionContext: false,
        clipboard: failing,
    });
    f.complete({
        enhancement_status: "ready",
        enhancement_identity: IDENTITY,
        enhancement_entries: [ENTRIES[0]],
    });
    const before = JSON.stringify(f.state().clips);
    f.byNav(clipCopyText("clip_1")).dispatch("click");
    await flush();
    assert.equal(f.enhancement().status, "ready", "a clipboard failure does not stale the proposal");
    assert.equal(f.byNav(APPROVE).disabled, false, "Approve stays enabled");
    assert.equal(JSON.stringify(f.state().clips), before, "no authored state changed");
    assert.match(f.noticeText(), /could not copy/i);

    // A later successful copy works and still mutates nothing.
    reject = false;
    f.byNav(clipCopyText("clip_1")).dispatch("click");
    await flush();
    assert.deepEqual(writes, [ENTRIES[0].prompt]);
    assert.equal(JSON.stringify(f.state().clips), before);
    assert.equal(f.byNav(APPROVE).disabled, false);
});

// ---------------------------------------------------------------- Automatic + error

test("the Automatic applied view reads the card review blocks", async () => {
    const f = await fixture({ enhancementMode: "automatic", motionContext: false });

    f.complete({
        enhancement_status: "done",
        enhancement_identity: IDENTITY,
        enhancement_entries: ENTRIES,
        generated: [1],
    });

    assert.equal(f.statusText(), "Generated with the approved prompts");
    assert.equal(f.enhancement().applied, true);
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.equal(f.cardReviewState("clip_1"), "applied");
    assert.equal(f.cardReviewState("clip_2"), "proposed");
    assert.equal(f.cardReview("clip_1").textContent, ENTRIES[0].prompt);
    assert.equal(f.cardReview("clip_2").textContent, ENTRIES[1].prompt);
    // The applied view never rewrites the user's own card text.
    assert.deepEqual(f.state().clips.map((entry) => entry.prompt), ["clip_1 card prompt", "clip_2 card prompt"]);
    assert.equal(f.findPrompt("clip_1").value, "clip_1 card prompt");
    assert.equal(f.findPrompt("clip_2").value, "clip_2 card prompt");
    // No editable field exists inside the review block.
    assert.equal(
        f.allElementsWithin(f.cardReview("clip_1")).some((element) => ["INPUT", "TEXTAREA", "SELECT"].includes(element.tagName)),
        false,
    );
});

test("an error payload shows a bounded message and disables Approve", async () => {
    const f = await fixture({ enhancementMode: "automatic" });
    f.stubRender();

    assert.doesNotThrow(() => {
        f.complete({
            enhancement_status: "error",
            enhancement_message: "Provider rejected the request (400).",
        });
    });
    assert.equal(f.enhancement().status, "error");
    assert.equal(f.statusText(), "Provider rejected the request (400).");
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.equal(f.widget("enhancement_approval").value, "");
});

// ---------------------------------------------------------------- F3 terminal events

test("an execution error settles an in-flight enhancement region instead of leaving it preparing", async () => {
    const f = await fixture({ enhancementMode: "review_first" });
    f.attachGraph();

    f.queue();
    assert.equal(f.enhancement().status, "preparing");
    assert.equal(f.statusText(), "Preparing prompts…");

    // A configuration/preflight failure arrives as execution_error, with no
    // h3_extender_state payload at all.
    const credential = "sk-live-1234567890abcdef";
    f.emit("execution_error", {
        node_id: 7,
        exception_message: `Prompt enhancement needs OPENAI_API_KEY. ${"detail ".repeat(120)}${credential}`,
    });

    assert.equal(f.enhancement().status, "error", "the region leaves the in-progress claim");
    assert.equal(f.byNav(APPROVE).disabled, true);
    const text = f.statusText();
    assert.ok(text.length > 0);
    assert.ok(text.length <= 320, "the message is bounded");
    assert.ok(text.includes("OPENAI_API_KEY"), "the server's readable reason is kept");
    assert.equal(text.includes(credential), false, "credential-like text is redacted");
    assert.equal(/\s{2,}/.test(text), false, "one line, no whitespace dump");

    // The region is not stuck: Queue prepares again.
    f.queue();
    assert.equal(f.enhancement().status, "preparing");
});

test("an interrupt never leaves a false in-progress claim", async () => {
    // Review first: a prepared proposal survives, so the region is approvable again.
    const f = await fixture({ enhancementMode: "review_first" });
    f.attachGraph();
    f.readyPayload();
    f.app.queuePrompt = () => Promise.resolve(true);
    await f.approve();
    assert.equal(f.enhancement().status, "generating");

    f.emit("execution_interrupted");
    assert.equal(f.enhancement().status, "ready");
    assert.equal(f.byNav(APPROVE).disabled, false);
    assert.ok(f.statusText().length <= 320);
    assert.ok(f.noticeText().length > 0, "the interrupt is reported");
    // The prompts were applied before the interrupt, so the notice names the render.
    assert.ok(f.noticeText().includes("Interrupted before the render finished"));
    assert.ok(f.noticeText().includes("still available"));

    // Interrupted before a first proposal: back to the idle entry state.
    const preparing = await fixture({ enhancementMode: "review_first" });
    preparing.attachGraph();
    preparing.queue();
    assert.equal(preparing.enhancement().status, "preparing");
    preparing.emit("execution_interrupted");
    assert.equal(preparing.enhancement().status, "idle");
    assert.equal(preparing.statusText(), "Queue to prepare prompts");
    // A genuinely pre-proposal interrupt stopped before the prompts existed.
    assert.ok(preparing.noticeText().includes("before the prompts were ready"));
    assert.equal(preparing.noticeText().includes("before the render finished"), false);

    // Automatic ignores the approval, so it returns to the idle entry state too.
    const automatic = await fixture({ enhancementMode: "automatic" });
    automatic.attachGraph();
    automatic.queue();
    assert.equal(automatic.enhancement().status, "generating");
    automatic.emit("execution_interrupted");
    assert.equal(automatic.enhancement().status, "idle");
    assert.equal(automatic.byNav(APPROVE).disabled, true);
    // Automatic applies the prompts inside the same execution, so the interrupt stopped the
    // render: the notice must not claim the prompts were not ready.
    assert.ok(automatic.noticeText().includes("Interrupted before the render finished"));
    assert.equal(automatic.noticeText().includes("before the prompts were ready"), false);
    assert.ok(automatic.noticeText().includes("Queue to try again"));
});

test("Approve is disabled outside Review first, where an approval is ignored", async () => {
    const f = await fixture({ enhancementMode: "review_first", motionContext: false });
    f.readyPayload();
    assert.equal(f.byNav(APPROVE).disabled, false);

    const select = f.byNav(MODE);
    select.value = "automatic";
    select.dispatch("change");

    assert.equal(f.enhancement().mode, "automatic");
    assert.equal(f.byNav(APPROVE).disabled, true, "Automatic never reads an approval");
    // The action refuses as well, not only the button.
    assert.equal(await f.approve(), false);
    assert.equal(f.widget("enhancement_approval").value, "");
});

// ---------------------------------------------------------------- saved approval + rejection

test("an approval restored from a saved graph is blanked before any Queue", async () => {
    const f = await fixture({
        clips: [clip("clip_1", 10)],
        enhancementMode: "review_first",
        approval: IDENTITY,
    });
    f.stubRender();

    // A carrier serialized by an interrupted submission never survives construction.
    assert.equal(f.widget("enhancement_approval").value, "");
    const queued = f.queue();
    assert.equal(queued.approval, "");
    assert.equal(f.enhancement().submission, "");
});

// ---------------------------------------------------------------- F2 cache state

test("a blocked prepare payload carries the cache sets, so a computed checkpoint survives it", async () => {
    // The F2 scenario: Full Batch leaves two computed, unvalidated checkpoints, then the
    // user Queues in Review first. Random access (Ref2VA Motion OFF) is the supported path,
    // so the card badge, the per-clip ↻ discard control and the Validated guard all read the
    // explicit cached/computed id sets.
    const f = await fixture({
        enhancementMode: "review_first",
        motionContext: false,
        cache: { cached: ["clip_1", "clip_2"], computed: ["clip_1", "clip_2"] },
    });

    // A renderer pass reports the authoritative sets for the two computed clips.
    f.complete({ ...f.cacheFields(), generated: [] });
    assert.deepEqual(Array.from(f.runtime().cachedClipIds).sort(), ["clip_1", "clip_2"]);
    assert.deepEqual(Array.from(f.runtime().computedClipIds).sort(), ["clip_1", "clip_2"]);
    assert.ok(textOf(f.runtime().cards).includes("● COMPUTED"), "the computed badge is rendered");
    assert.ok(f.findReroll(), "a computed card carries its ↻ discard control");

    // The Review-first Prepare payload the server actually sends for that cache: the same
    // six cache-derived fields, `computed_indices` empty, plus the ready proposal.
    f.readyPayload();
    assert.equal(f.enhancement().status, "ready");
    assert.deepEqual(
        Array.from(f.runtime().cachedClipIds).sort(),
        ["clip_1", "clip_2"],
        "a prepare payload keeps the cached ids",
    );
    assert.deepEqual(
        Array.from(f.runtime().computedClipIds).sort(),
        ["clip_1", "clip_2"],
        "a prepare payload keeps the computed ids",
    );
    assert.deepEqual(Array.from(f.runtime().validatedClipIds), []);
    assert.ok(textOf(f.runtime().cards).includes("● COMPUTED"), "the badge survives the prepare");
    assert.ok(f.findReroll(), "the per-clip ↻ discard control survives the prepare");

    // Marking a clip Validated is a natural action while reviewing prompts, and the
    // cache it relies on still exists.
    const validated = f.findCheckboxes()[0];
    validated.checked = true;
    await Promise.all(validated.dispatch("change"));

    assert.equal(f.state().clips[0].validated, true, "the Validated toggle is accepted");
    assert.equal(
        String(f.runtime().statusText).includes("cache does not exist yet"),
        false,
        "no false cache refusal",
    );
    assert.ok(textOf(f.runtime().cards).includes("VALIDATED"), "the card is marked Validated");
    assert.equal(f.enhancement().status, "ready", "a covered clip's Validated toggle keeps the proposal");

    // A genuine renderer pass still applies its sets as before: absence is skipped,
    // an explicit array stays authoritative (here a fresh run with no cached clips).
    f.complete({
        cached_count: 0,
        validated_count: 0,
        cached_clip_ids: [],
        validated_clip_ids: [],
        computed_clip_ids: [],
        computed_indices: [],
        generated: [],
    });
    assert.deepEqual(Array.from(f.runtime().cachedClipIds), []);
    assert.deepEqual(Array.from(f.runtime().computedClipIds), []);
    assert.deepEqual(Array.from(f.runtime().validatedClipIds), []);

    // The delivered fields are the payload's authority, not something the frontend only
    // happens to remember: a node that has never seen a renderer payload shows exactly the
    // cache state the blocked payload reports. A payload that omitted the fields, or sent an
    // empty `computed_clip_ids`, fails here.
    const fresh = await fixture({
        enhancementMode: "review_first",
        motionContext: false,
        cache: { cached: ["clip_1", "clip_2"], computed: ["clip_1", "clip_2"] },
    });
    assert.equal(fresh.runtime().cachedClipIds.size, 0);
    assert.equal(fresh.runtime().computedClipIds.size, 0);
    fresh.readyPayload();
    assert.deepEqual(Array.from(fresh.runtime().cachedClipIds).sort(), ["clip_1", "clip_2"]);
    assert.deepEqual(Array.from(fresh.runtime().computedClipIds).sort(), ["clip_1", "clip_2"]);
    assert.deepEqual(Array.from(fresh.runtime().computedIndices), []);
    assert.ok(textOf(fresh.runtime().cards).includes("● COMPUTED"), "the payload alone renders the badge");
    assert.ok(fresh.findReroll(), "the payload alone renders the ↻ discard control");
});

// ---------------------------------------------------------------- AC4/F22 one-shot approval

for (const hostOrder of ["afterQueued inside the submission", "afterQueued after the submission"]) {
    test(`an approved submission is a generation and carries one approval (${hostOrder})`, async () => {
        const f = await fixture({
            clips: [clip("clip_1", 10), clip("clip_2", 20)],
            enhancementMode: "review_first",
            motionContext: false,
        });
        f.readyPayload();

        const calls = [];
        const approvalWidget = f.widget("enhancement_approval");
        f.app.queuePrompt = (number, batch) => {
            calls.push({ number, batch, approval: approvalWidget.value });
            if (hostOrder === "afterQueued inside the submission") f.queue();
            return Promise.resolve(true);
        };

        await f.approve();
        if (hostOrder === "afterQueued after the submission") f.queue();

        assert.equal(calls.length, 1, "exactly one queue submission");
        assert.deepEqual([calls[0].number, calls[0].batch], [0, 1]);
        // The compiled graph input carried exactly this one approval.
        assert.equal(calls[0].approval, IDENTITY);
        // The carrier is blank once the submission completed.
        assert.equal(approvalWidget.value, "");
        // The intent was consumed, and the classification stayed a render.
        assert.equal(f.enhancement().submission, "");
        assert.equal(f.enhancement().status, "generating");
        assert.equal(f.statusText(), "Generating with the approved prompts…");
        // The approval's own identity is its input change: no peer seed is advanced.
        assert.deepEqual(f.state().clips.map((entry) => entry.seed), [10, 20]);
        // The identity never leaks into the serialized clip payload.
        assert.equal(f.jsonWidget.value.includes(IDENTITY), false);
    });
}

test("every non-accepted submission leaves no approval behind and attempts no second queue", async () => {
    const installers = [
        ["resolved false", (f) => {
            const calls = [];
            f.app.queuePrompt = () => {
                calls.push(1);
                return Promise.resolve(false);
            };
            return calls;
        }],
        ["rejected promise", (f) => {
            const calls = [];
            f.app.queuePrompt = () => {
                calls.push(1);
                return Promise.reject(new Error("synthetic submission rejection"));
            };
            return calls;
        }],
        ["synchronous throw", (f) => {
            const calls = [];
            f.app.queuePrompt = () => {
                calls.push(1);
                throw new Error("synthetic submission failure");
            };
            return calls;
        }],
        ["absent queue API", (f) => {
            const calls = [];
            delete f.app.queuePrompt;
            return calls;
        }],
    ];

    for (const [label, install] of installers) {
        const f = await fixture({ enhancementMode: "review_first" });
        f.readyPayload();
        const calls = install(f);

        await f.approve();

        assert.equal(f.widget("enhancement_approval").value, "", `carrier cleared (${label})`);
        assert.equal(f.enhancement().submission, "", `intent reset (${label})`);
        assert.equal(f.enhancement().status, "ready", `ready restored (${label})`);
        assert.equal(f.byNav(APPROVE).disabled, false, `Approve usable again (${label})`);
        assert.ok(f.noticeText().length > 0, `readable failure notice (${label})`);
        assert.ok(!String(f.noticeText()).includes("synthetic submission failure at"), "no raw stack dump");
        assert.ok(calls.length <= 1, `no second submission (${label})`);

        // A following ordinary Queue never carries an approval.
        const queued = f.queue();
        assert.equal(queued.approval, "", `ordinary Queue carries no approval (${label})`);
        assert.equal(f.widget("enhancement_approval").value, "");
    }
});

// ---------------------------------------------------------------- hook installation

test("rebuilding the UI keeps exactly one enhancement classification per submission", async () => {
    const f = await fixture({ clips: [clip("clip_1", 10)], enhancementMode: "review_first" });
    f.stubRender();
    f.run("buildUi(node); buildUi(node)");

    f.queue();
    assert.equal(f.state().clips[0].seed, 10, "the prepare is classified once and does not advance");
    assert.equal(f.enhancement().status, "preparing");

    f.readyPayload();
    const calls = [];
    f.app.queuePrompt = (number, batch) => {
        calls.push({ number, batch, approval: f.widget("enhancement_approval").value });
        return Promise.resolve(true);
    };
    await f.approve();
    f.queue();
    assert.equal(calls.length, 1);
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [10],
        "an approval submission is classified once and advances nothing");
    assert.equal(f.enhancement().status, "generating");
});

// ---------------------------------------------------------------- linked model indicator

const MODEL_LINK_GUIDANCE = "Link the LLMModelPicker model output to enhancement_model";

test("the model indicator follows the real link, not the empty native widget", async () => {
    // Linked and the frontend knows the picker's selection: name the resolved model.
    const linkedKnown = await fixture({ linkedModel: true, pickerModel: "example-enhancement-model" });
    assert.equal(linkedKnown.modelIndicatorState(), "linked");
    assert.equal(linkedKnown.modelIndicatorText(), "Linked · example-enhancement-model");
    assert.equal(linkedKnown.modelIndicatorText().includes(MODEL_LINK_GUIDANCE), false);
    assert.equal(linkedKnown.widget("enhancement_model").value, "",
        "the link is shown without writing the native widget");

    // Linked but the picker exposes no name yet: a neutral linked wording — never the
    // instruction to wire a cable that already exists.
    const linkedUnknown = await fixture({ linkedModel: true, pickerModel: "" });
    assert.equal(linkedUnknown.modelIndicatorState(), "linked");
    assert.match(linkedUnknown.modelIndicatorText(), /^Linked\b/);
    assert.match(linkedUnknown.modelIndicatorText(), /resolved at run time/);
    assert.equal(linkedUnknown.modelIndicatorText().includes(MODEL_LINK_GUIDANCE), false);

    // Unlinked and empty: this is the only state that asks for the link.
    const unlinkedEmpty = await fixture();
    assert.equal(unlinkedEmpty.modelIndicatorState(), "unlinked");
    assert.equal(unlinkedEmpty.modelIndicatorText(), MODEL_LINK_GUIDANCE);

    // Unlinked with a typed model name: the typed behaviour is preserved.
    const unlinkedTyped = await fixture({ model: "typed-model" });
    assert.equal(unlinkedTyped.modelIndicatorState(), "unlinked");
    assert.equal(unlinkedTyped.modelIndicatorText(), "typed-model");
    assert.equal(unlinkedTyped.modelIndicatorText().includes(MODEL_LINK_GUIDANCE), false);

    for (const scenario of [linkedKnown, linkedUnknown, unlinkedEmpty, unlinkedTyped]) {
        const panelText = textOf(scenario.byNav(PANEL));
        assert.equal(panelText.includes(MODEL_LINK_GUIDANCE), scenario === unlinkedEmpty,
            "the guidance sentence appears only for the unlinked, empty case");
        // Read-only: the indicator is a leaf span with no editor, and no scenario writes
        // the native enhancement_model widget.
        const indicator = scenario.runtime().enhancementModelIndicator;
        assert.deepEqual(scenario.allElementsWithin(indicator), [indicator],
            "the model indicator has no editor");
        assert.equal(scenario.widget("enhancement_model").value,
            scenario === unlinkedTyped ? "typed-model" : "",
            "the UI never writes enhancement_model");
    }

    // Link add and remove repaint through the existing onConnectionsChange wrapper; the
    // indicator is not a new hook and needs no new event registration.
    const live = await fixture();
    assert.equal(live.modelIndicatorText(), MODEL_LINK_GUIDANCE);
    live.run(`
        node.inputs.push({ name: "enhancement_model", type: "STRING", link: 42 });
        node.graph.links[42] = { origin_id: 6, origin_slot: 0, target_id: 7, target_slot: 0 };
        node.onConnectionsChange(1, -1, true, null);
    `);
    assert.equal(live.modelIndicatorState(), "linked");
    assert.equal(live.modelIndicatorText(), "Linked · example-enhancement-model");

    live.run(`
        node.inputs[0].link = null;
        delete node.graph.links[42];
        node.onConnectionsChange(1, -1, false, null);
    `);
    assert.equal(live.modelIndicatorState(), "unlinked");
    assert.equal(live.modelIndicatorText(), MODEL_LINK_GUIDANCE);
});

// ---------------------------------------------------------------- FL2VA guide strip + review
//
// The FL2VA card surface is exercised through the real module in the same stubbed DOM: the
// per-guide identity/ownership/result rows, the authored field that a render never rewrites,
// the per-card review state, the aligned frame count and the repaint invariants.

const HASH_A = "a".repeat(64);
const HASH_B = "b".repeat(64);
const HASH_C = "c".repeat(64);
const GUIDE_NAMESPACE = "5e7483ae-e52c-5d0b-8b86-9cac1ff4bae2";

function descriptor(imageId, name = "guide.png") {
    return {
        id: imageId,
        source_id: imageId,
        original_name: name,
        width: 64,
        height: 36,
        size_bytes: 128,
    };
}

function modernGuide(guideId, imageId, frameIdx, timingMode, extra = {}) {
    return {
        guide_id: guideId,
        frame: descriptor(imageId, `${guideId}.png`),
        frame_idx: frameIdx,
        timing_mode: timingMode,
        ...extra,
    };
}

function legacyGuide(imageId, frameIdx) {
    return { frame: descriptor(imageId), frame_idx: frameIdx };
}

function fl2vaClip(id, guides, duration = 15.0) {
    return { ...clip(id), duration, guide_schema: 2, guides };
}

function uuid5(namespace, name) {
    const ns = Buffer.from(namespace.replace(/-/g, ""), "hex");
    const hash = createHash("sha1")
        .update(Buffer.concat([ns, Buffer.from(String(name), "utf8")]))
        .digest();
    hash[6] = (hash[6] & 0x0F) | 0x50;
    hash[8] = (hash[8] & 0x3F) | 0x80;
    const hex = hash.toString("hex");
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-`
        + `${hex.slice(16, 20)}-${hex.slice(20, 32)}`;
}

function fl2vaPayload(extra = {}) {
    return {
        enhancement_status: "ready",
        enhancement_mode: "review_first",
        enhancement_identity: IDENTITY,
        enhancement_entries: [{ clip_id: "clip_1", label: "Opening", prompt: "The harbour at dawn." }],
        plan_state: "ready",
        revision: 3,
        approval_generation: 1,
        approval_token: "t".repeat(64),
        snapshot_id: null,
        requested_clip_ids: ["clip_1"],
        previous_proposal: null,
        resume_available: false,
        enhancement_change_categories: [],
        enhancement_clips: [{
            clip_id: "clip_1",
            frame_count: 362,
            fps: 24,
            review_state: "proposed",
            guides: [{
                guide_id: "g1",
                guide_ownership: "pe",
                authored_frame: 131,
                proposed_frame: 264,
                applied_frame: null,
                resolved_seconds: 11.0,
                lifecycle: "proposed",
            }],
        }],
        ...extra,
    };
}

test("the FL2VA guide strip and review surface expose the manifest inventory", async () => {
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: [fl2vaClip("clip_1", [
            modernGuide("g1", HASH_A, 114, "fixed"),
            modernGuide("g2", HASH_B, 131, "pe"),
        ])],
    });

    const add = f.byNav(guideAdd("clip_1"));
    assert.equal(add.tagName, "BUTTON");
    assert.equal(add.disabled, false, "two rows leave room for a third");

    const select = f.byNav(guideNav("clip_1", "g1", "timing-mode"));
    assert.equal(select.tagName, "SELECT");
    assert.deepEqual(select.children.map((option) => option.value), ["fixed", "pe"]);
    assert.deepEqual(select.children.map((option) => option.textContent), ["Fixed", "PE chooses"]);
    assert.equal(select.value, "fixed");

    const frame = f.byNav(guideNav("clip_1", "g1", "frame"));
    assert.equal(frame.tagName, "INPUT");
    assert.equal(frame.getAttribute("role"), "text_field");
    assert.equal(frame.max, "361", "the payload's aligned bound is the hint");
    assert.match(String(frame.title), /authored/i);
    assert.match(String(frame.title), /never rewrites/i);

    const result = f.byNav(guideNav("clip_1", "g1", "timing-result"));
    assert.equal(result.getAttribute("role"), "status");
    assert.equal(result.textContent, "Fixed frame 114 (4.75 s)");

    const image = f.byNav(guideNav("clip_1", "g1", "image"));
    const remove = f.byNav(guideNav("clip_1", "g1", "remove"));
    assert.equal(image.tagName, "BUTTON");
    assert.equal(remove.tagName, "BUTTON");
    assert.equal(String(image.title).includes("double-click"), true);

    const reviewState = f.byNav(clipReviewState("clip_1"));
    assert.equal(reviewState.getAttribute("role"), "status");
    assert.ok(textOf(f.guideStrip("clip_1")).includes("362 frames"));
    assert.ok(textOf(f.guideStrip("clip_1")).includes("24 fps"));

    const ids = f.allNavIds();
    assert.equal(new Set(ids).size, ids.length, "every ai-nav id is unique");
    assert.deepEqual(
        f.guideIds("clip_1"),
        ["g1", "g2"],
        "the guide identities are stable ids, never row positions",
    );
});

test("a legacy clip gains the deterministic guide ids and saves guide_schema 2", async () => {
    const legacy = {
        ...clip("clip_1"),
        duration: 15.0,
        guides: [legacyGuide(HASH_A, 114), legacyGuide(HASH_B, 131)],
    };
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: [legacy],
    });
    f.run("updateHidden(node, node.__h3Extender)");
    const saved = f.state().clips[0];
    assert.equal(saved.guide_schema, 2, "a save writes the modern container");
    assert.deepEqual(saved.guides.map((row) => row.guide_id), [
        uuid5(GUIDE_NAMESPACE, `clip_1|0|114|${HASH_A}`),
        uuid5(GUIDE_NAMESPACE, `clip_1|1|131|${HASH_B}`),
    ], "the one-time backfill is the backend's own uuid5 derivation, in row order");
    assert.deepEqual(saved.guides.map((row) => row.timing_mode), ["fixed", "fixed"]);
    assert.deepEqual(saved.guides.map((row) => row.frame_idx), [114, 131]);

    // A reload reproduces the ids because they are persisted, not re-derived.
    const reloaded = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: JSON.parse(JSON.stringify(f.state().clips)),
    });
    f.run("updateHidden(node, node.__h3Extender)");
    assert.deepEqual(
        Array.from(reloaded.runtime().state.clips[0].guides, (row) => row.guide_id),
        saved.guides.map((row) => row.guide_id),
    );

    // A Ref2VA clip never gains the FL2VA container.
    const ref2va = await fixture({ clips: [clip("clip_1")] });
    ref2va.run("updateHidden(node, node.__h3Extender)");
    assert.equal(ref2va.state().clips[0].guide_schema, undefined);
});

test("a removed guide id is never reassigned and a new row gets a fresh opaque id", async () => {
    const legacy = {
        ...clip("clip_1"),
        duration: 15.0,
        guides: [legacyGuide(HASH_A, 114), legacyGuide(HASH_B, 131)],
    };
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: [legacy],
    });
    const [surviving, removed] = Array.from(
        f.runtime().state.clips[0].guides,
        (row) => row.guide_id,
    );
    assert.ok(surviving && removed && surviving !== removed);

    // Remove row 2 through its manifest control.
    f.byNav(guideNav("clip_1", removed, "remove")).dispatch("click");
    assert.deepEqual(
        Array.from(f.runtime().state.clips[0].guides, (row) => row.guide_id),
        [surviving],
    );
    assert.deepEqual(f.guideIds("clip_1"), [surviving], "identifiers stay attached to their row");

    // Add a row through the real upload flow; the new row's id is fresh, never a derivation
    // from the clip id and the ordinal, and never the removed row's identity.
    f.context.fetch = async () => ({
        ok: true,
        json: async () => ({ ok: true, ref: descriptor(HASH_C, "added.png") }),
    });
    f.context.__alerts = [];
    f.context.alert = (message) => f.context.__alerts.push(String(message));
    await f.run(
        "uploadClipFrame(node, node.__h3Extender, 0, 'guide', new File(['x'], 'added.png'), 1)",
    );
    const rows = f.runtime().state.clips[0].guides;
    assert.equal(rows.length, 2, JSON.stringify(f.context.__alerts));
    assert.equal(rows[0].guide_id, surviving);
    assert.notEqual(rows[1].guide_id, surviving);
    assert.notEqual(rows[1].guide_id, removed);
    assert.deepEqual(f.guideIds("clip_1"), Array.from(rows, (row) => row.guide_id));
});

test("a modern row's raw values round-trip without a client clamp", async () => {
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: [{
            ...clip("clip_1"),
            duration: 15.0,
            guide_schema: 2,
            guides: [
                modernGuide("g1", HASH_A, 131.5, "pe"),
                modernGuide("g2", HASH_B, "oops", "bogus"),
                modernGuide("g3", HASH_C, null, "fixed"),
                modernGuide("g4", HASH_A, 200, "fixed"),
            ],
        }],
    });
    f.run("updateHidden(node, node.__h3Extender)");
    const saved = f.state().clips[0].guides;
    assert.equal(saved.length, 3, "the existing three-row cap is kept");
    assert.deepEqual(saved.map((row) => row.guide_id), ["g1", "g2", "g3"]);
    assert.deepEqual(saved.map((row) => row.frame_idx), [131.5, "oops", null],
        "an invalid raw frame index is preserved for the backend's strict validator");
    assert.deepEqual(saved.map((row) => row.timing_mode), ["pe", "bogus", "fixed"]);
    assert.equal(f.byNav(guideAdd("clip_1")).disabled, true, "Add Guide is disabled at the cap");
});

test("the ownership control flips the mode, keeps the authored value and sends one bounded toggle", async () => {
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: [fl2vaClip("clip_1", [
            modernGuide("g1", HASH_A, 131, "fixed"),
            modernGuide("g2", HASH_B, 264, "pe"),
        ])],
    });
    f.runtime().enhancementHead.projectToken = "p".repeat(32);
    f.runtime().enhancementHead.revision = 3;
    f.context.__posts = [];
    f.context.fetch = async (url, options) => {
        f.context.__posts.push({ url, body: JSON.parse(options.body) });
        return {
            ok: true,
            json: async () => ({
                ok: true,
                bound: true,
                changed: true,
                revision: 4,
                record_identity: "identity",
                guide_updates: [{ guide_id: "g1", authored_frame: 130 }],
            }),
        };
    };

    const select = f.byNav(guideNav("clip_1", "g1", "timing-mode"));
    select.value = "pe";
    select.dispatch("change");
    await flush();
    await flush();

    const row = f.runtime().state.clips[0].guides[0];
    assert.equal(row.timing_mode, "pe", "the ownership flip is persisted");
    assert.equal(row.frame_idx, 130, "only a backend-pinned value changes the authored index");
    const posts = f.context.__posts;
    assert.equal(posts.length, 1, "exactly one declaration is sent per toggle");
    assert.equal(posts[0].url, "/h3_extender/enhancement/state");
    assert.deepEqual(
        Object.keys(posts[0].body).sort(),
        ["guide_toggle", "owner_id", "project_token"].sort(),
        "the bounded toggle body is the declared shape",
    );
    assert.equal(posts[0].body.owner_id, "7");
    assert.equal(posts[0].body.project_token, "p".repeat(32));
    assert.deepEqual(
        Object.keys(posts[0].body.guide_toggle).sort(),
        ["authored_frame", "clip_id", "fingerprint", "frame_count", "guide_id", "image_id", "revision"].sort(),
        "exactly the seven declared context members",
    );
    assert.equal(posts[0].body.guide_toggle.clip_id, "clip_1");
    assert.equal(posts[0].body.guide_toggle.guide_id, "g1");
    assert.equal(posts[0].body.guide_toggle.image_id, HASH_A);
    assert.equal(posts[0].body.guide_toggle.authored_frame, 131);
    assert.equal(posts[0].body.guide_toggle.frame_count, 362);
    assert.equal(posts[0].body.guide_toggle.revision, 3);
    assert.match(posts[0].body.guide_toggle.fingerprint, /^[0-9a-f]{64}$/);
    assert.equal(f.submissions.length, 0, "a toggle never spends a provider call");
    assert.equal(f.widget("enhancement_approval").value, "");

    // An empty update list adopts nothing, and a late reply whose context no longer matches
    // the current authored state never overwrites the author's value.
    f.context.fetch = async () => ({
        ok: true,
        json: async () => ({ ok: true, bound: true, changed: false, revision: 4, guide_updates: [] }),
    });
    const before = f.runtime().state.clips[0].guides[0].frame_idx;
    await f.run(`sendEnhancementGuideToggle(node, node.__h3Extender, ${JSON.stringify({
        clip_id: "clip_1",
        guide_id: "g1",
        image_id: HASH_A,
        authored_frame: before - 1,
        frame_count: 362,
        revision: 3,
        fingerprint: "f".repeat(64),
    })})`);
    assert.equal(f.runtime().state.clips[0].guides[0].frame_idx, before);
});

test("the per-guide result line distinguishes Fixed, Proposed, Applied and Previous", async () => {
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: [fl2vaClip("clip_1", [
            modernGuide("g1", HASH_A, 114, "fixed"),
            modernGuide("g2", HASH_B, 131, "pe"),
        ])],
    });
    const guides = (extra = {}) => ([
        { guide_id: "g1", guide_ownership: "fixed", authored_frame: 114, proposed_frame: null, applied_frame: null, resolved_seconds: 4.75, lifecycle: "authored", ...extra.g1 },
        { guide_id: "g2", guide_ownership: "pe", authored_frame: 131, proposed_frame: 264, applied_frame: null, resolved_seconds: 11.0, lifecycle: "proposed", ...extra.g2 },
    ]);
    f.complete(fl2vaPayload({
        enhancement_clips: [{
            clip_id: "clip_1", frame_count: 362, fps: 24, review_state: "proposed", guides: guides(),
        }],
    }));

    assert.equal(
        f.byNav(guideNav("clip_1", "g1", "timing-result")).textContent,
        "Fixed frame 114 (4.75 s)",
    );
    assert.equal(
        f.byNav(guideNav("clip_1", "g2", "timing-result")).textContent,
        "PE chooses · Proposed frame 264 (11.00 s)",
    );
    assert.equal(
        textOf(f.guideStrip("clip_1")).includes("Applied"),
        false,
        "a proposed frame is never rendered with the word Applied",
    );
    assert.equal(f.runtime().state.clips[0].guides[1].frame_idx, 131,
        "the payload never rewrites the authored value");
    assert.equal(f.byNav(guideNav("clip_1", "g2", "frame")).value, "131");

    // The raw review values survive a full repaint: they live in the runtime payload rows,
    // not in the DOM the rebuild replaces.
    f.run("render(node, node.__h3Extender)");
    assert.equal(
        f.byNav(guideNav("clip_1", "g2", "timing-result")).textContent,
        "PE chooses · Proposed frame 264 (11.00 s)",
    );
    assert.equal(f.byNav(clipReviewState("clip_1")).textContent, "Proposed");

    f.complete(fl2vaPayload({
        enhancement_status: "done",
        plan_state: "applied",
        enhancement_clips: [{
            clip_id: "clip_1", frame_count: 362, fps: 24, review_state: "applied",
            guides: guides({ g2: { lifecycle: "applied", applied_frame: 264 } }),
        }],
    }));
    assert.equal(
        f.byNav(guideNav("clip_1", "g2", "timing-result")).textContent,
        "PE chooses · Applied frame 264 (11.00 s)",
    );

    f.complete(fl2vaPayload({
        enhancement_status: "stale",
        plan_state: "stale",
        enhancement_change_categories: ["brief"],
        enhancement_clips: [{
            clip_id: "clip_1", frame_count: 362, fps: 24, review_state: "previous",
            guides: guides({ g2: { lifecycle: "previous" } }),
        }],
    }));
    assert.equal(
        f.byNav(guideNav("clip_1", "g2", "timing-result")).textContent,
        "PE chooses · Previous frame 264 (11.00 s)",
    );

    // A null proposal is never rendered as frame 0.
    f.complete(fl2vaPayload({
        enhancement_status: "ready",
        plan_state: "ready",
        enhancement_clips: [{
            clip_id: "clip_1", frame_count: 362, fps: 24, review_state: "authored",
            guides: guides({ g2: { proposed_frame: null, applied_frame: null, lifecycle: "authored" } }),
        }],
    }));
    assert.equal(
        f.byNav(guideNav("clip_1", "g2", "timing-result")).textContent,
        "PE chooses · no proposal",
    );
    assert.equal(textOf(f.guideStrip("clip_1")).includes("frame 0 "), false);
});

test("a payload never rewrites the authored frame and an uncommitted edit survives a repaint", async () => {
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: [fl2vaClip("clip_1", [
            modernGuide("g1", HASH_A, 114, "fixed"),
            modernGuide("g2", HASH_B, 131, "pe"),
        ])],
    });
    f.complete(fl2vaPayload());

    const field = f.byNav(guideNav("clip_1", "g2", "frame"));
    assert.equal(field.value, "131");

    // The user starts typing; the value is not committed.
    field.value = "200";
    field.focus();
    f.complete(fl2vaPayload({ enhancement_status: "done", plan_state: "applied" }));
    assert.equal(f.runtime().state.clips[0].guides[1].frame_idx, 131,
        "an arriving payload never overwrites the authored value");
    assert.equal(f.byNav(guideNav("clip_1", "g2", "frame")).value, "200",
        "the uncommitted edit survives the payload repaint");

    // A full rebuild preserves the focused field's uncommitted value and focus.
    f.run("render(node, node.__h3Extender)");
    const rebuilt = f.byNav(guideNav("clip_1", "g2", "frame"));
    assert.equal(rebuilt.value, "200", "a repaint does not overwrite an uncommitted edit");
    assert.equal(f.context.document.activeElement, rebuilt, "the focused field keeps focus");
    assert.equal(f.runtime().state.clips[0].guides[1].frame_idx, 131,
        "the persisted value is still the committed one");
});

test("focus, scroll and the review-text selection survive every repaint", async () => {
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: [fl2vaClip("clip_1", [
            modernGuide("g1", HASH_A, 114, "fixed"),
            modernGuide("g2", HASH_B, 131, "pe"),
        ])],
    });

    // Keyboard focus on the timing-mode select survives a rebuild.
    const select = f.byNav(guideNav("clip_1", "g1", "timing-mode"));
    select.focus();
    f.run("render(node, node.__h3Extender)");
    assert.equal(f.context.document.activeElement, f.byNav(guideNav("clip_1", "g1", "timing-mode")));

    // ... and on the authored frame field, with its uncommitted value.
    const frame = f.byNav(guideNav("clip_1", "g2", "frame"));
    frame.value = "130";
    frame.focus();
    f.run("render(node, node.__h3Extender)");
    const rebuiltFrame = f.byNav(guideNav("clip_1", "g2", "frame"));
    assert.equal(f.context.document.activeElement, rebuiltFrame);
    assert.equal(rebuiltFrame.value, "130");

    // ... and on the authored card prompt.
    f.findPrompt("clip_1").focus();
    f.run("render(node, node.__h3Extender)");
    assert.equal(f.context.document.activeElement, f.findPrompt("clip_1"));

    // The guide row and the prompt input keep their scroll positions.
    f.runtime().state.clips[0].guides[0].frame_idx = 114;
    const strip = f.guideStrip("clip_1");
    strip.scrollTop = 40;
    strip.scrollLeft = 3;
    f.findPrompt("clip_1").scrollTop = 120;
    f.findPrompt("clip_1").scrollLeft = 7;
    f.run("render(node, node.__h3Extender)");
    assert.equal(f.guideStrip("clip_1").scrollTop, 40);
    assert.equal(f.guideStrip("clip_1").scrollLeft, 3);
    assert.equal(f.findPrompt("clip_1").scrollTop, 120);
    assert.equal(f.findPrompt("clip_1").scrollLeft, 7);

    // The review text's selection survives a payload-arriving repaint.
    f.readyPayload();
    f.complete(fl2vaPayload());
    const review = f.cardReview("clip_1");
    review.focus();
    const range = f.context.document.createRange();
    range.setStart(review, 2);
    range.setEnd(review, 6);
    f.selection.addRange(range);
    f.complete(fl2vaPayload({ enhancement_status: "done", plan_state: "applied" }));
    assert.equal(f.context.document.activeElement, f.cardReview("clip_1"));
    assert.ok(f.selection.range, "the review selection was restored");
    assert.equal(f.selection.range.startOffset, 2);
    assert.equal(f.selection.range.endOffset, 6);
});

test("the per-card review state lands on exactly the clips it describes", async () => {
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: [
            fl2vaClip("clip_1", [modernGuide("g1", HASH_A, 114, "fixed")]),
            fl2vaClip("clip_2", [modernGuide("g2", HASH_B, 60, "pe")], 8.0),
        ],
    });
    f.complete(fl2vaPayload({
        enhancement_entries: [
            { clip_id: "clip_1", label: "Opening", prompt: "The harbour." },
            { clip_id: "clip_2", label: "Approach", prompt: "The boat." },
        ],
        enhancement_clips: [
            { clip_id: "clip_1", frame_count: 362, fps: 24, review_state: "proposed", guides: [] },
            { clip_id: "clip_2", frame_count: 192, fps: 24, review_state: "applied", guides: [] },
        ],
    }));
    assert.equal(f.byNav(clipReviewState("clip_1")).textContent, "Proposed");
    assert.equal(f.byNav(clipReviewState("clip_2")).textContent, "Applied");

    // A payload that covers only clip_1 renders no label for clip_2 (never a stale one).
    f.complete(fl2vaPayload({
        enhancement_entries: [{ clip_id: "clip_1", label: "Opening", prompt: "The harbour." }],
        enhancement_clips: [
            { clip_id: "clip_1", frame_count: 362, fps: 24, review_state: "proposed", guides: [] },
        ],
    }));
    assert.equal(f.byNav(clipReviewState("clip_2")).textContent, "");

    // A failed payload's clip is Previous, never Applied.
    f.complete(fl2vaPayload({
        enhancement_status: "error",
        enhancement_message: "Provider rejected the request (400).",
        enhancement_clips: [
            { clip_id: "clip_2", frame_count: 192, fps: 24, review_state: "previous", guides: [] },
        ],
    }));
    assert.equal(f.byNav(clipReviewState("clip_2")).textContent, "Previous");
    assert.notEqual(f.byNav(clipReviewState("clip_2")).textContent, "Applied");
});

test("the aligned frame count mirror matches the backend parity vector", async () => {
    const f = await fixture({ generationMode: "fl2va", enhancementMode: "review_first", motionContext: false });
    const vector = [
        [15.0, 362], [15.01, 362], [8.0, 192], [4.75, 124], [11.0, 277], [0.9375, 22],
    ];
    for (const [duration, expected] of vector) {
        assert.equal(
            f.run(`h3FrameCountForDuration(${duration})`),
            expected,
            `${duration}s must align to ${expected} frames`,
        );
    }
    // The half-to-even case a naive Math.round gets wrong.
    assert.equal(f.run("h3FrameCountForDuration(0.9375)"), 22);

    // Timestamps are index / 24, never a duration->frame conversion.
    assert.equal(f.run("guideTimestampText(114, 362)"), "4.75 s");
    assert.equal(f.run("guideTimestampText(132, 362)"), "5.50 s");
    assert.equal(f.run("guideTimestampText(264, 362)"), "11.00 s");

    // The payload's per-clip frame_count is the display authority when present.
    f.complete(fl2vaPayload({
        enhancement_clips: [{
            clip_id: "clip_1", frame_count: 192, fps: 24, review_state: "proposed", guides: [],
        }],
    }));
    assert.ok(textOf(f.guideStrip("clip_1")).includes("192 frames"));
    const field = f.byNav(guideNav("clip_1", "g1", "frame"));
    assert.equal(field, null, "this fixture has no guide rows");
    assert.equal(f.runtime().state.clips[0].duration, 10.0);
});

test("the four server states render as themselves and Approve is unavailable", async () => {
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: [fl2vaClip("clip_1", [modernGuide("g1", HASH_A, 114, "fixed")])],
    });

    f.complete(fl2vaPayload({
        enhancement_status: "refused",
        plan_state: "refused",
        reason_class: "safety",
        enhancement_entries: [],
        enhancement_clips: [],
    }));
    assert.equal(f.statusText(), "Enhancement refused · no video generated");
    assert.equal(f.byNav(APPROVE).disabled, true);

    f.complete(fl2vaPayload({
        enhancement_status: "invalid",
        plan_state: "invalid",
        reason_class: "incomplete",
        enhancement_entries: [],
        enhancement_clips: [],
    }));
    assert.equal(f.statusText(), "Enhancement response incomplete or invalid · no video generated");
    assert.equal(f.byNav(APPROVE).disabled, true);

    f.complete(fl2vaPayload({
        enhancement_status: "invalid",
        plan_state: "invalid",
        reason_class: "invalid",
        enhancement_entries: [],
        enhancement_clips: [],
    }));
    assert.equal(f.statusText(), "Enhancement response incomplete or invalid · no video generated");
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.equal(f.statusText().includes("refused"), false, "invalid is never rendered as refused");

    f.complete(fl2vaPayload({
        enhancement_status: "stale",
        plan_state: "stale",
        enhancement_entries: [],
        enhancement_change_categories: ["brief"],
        previous_proposal: {
            identity: "previous-identity",
            entries: [{ clip_id: "clip_1", label: "Opening", prompt: "The previous prompt." }],
            approvable: true,
        },
        enhancement_clips: [{
            clip_id: "clip_1", frame_count: 362, fps: 24, review_state: "previous",
            guides: [{
                guide_id: "g1", guide_ownership: "fixed", authored_frame: 114,
                proposed_frame: null, applied_frame: null, resolved_seconds: 4.75,
                lifecycle: "previous",
            }],
        }],
    }));
    assert.equal(f.statusText(), "Proposal out of date: brief. Prepare or Regenerate to refresh it.");
    assert.equal(f.byNav(APPROVE).disabled, true);
    const banner = f.byNav("extender.prompt-enhancement.previous-banner");
    assert.equal(banner.style.display, "block");
    assert.match(banner.textContent, /Previous proposal/);
    assert.equal(f.cardReview("clip_1").textContent, "The previous prompt.",
        "the previous proposal stays readable");
    assert.equal(f.enhancement().previousProposal.approvable, false,
        "the previous proposal is never approvable");

    // A missing plan state renders as stale, never ready.
    f.complete(fl2vaPayload({ plan_state: undefined, enhancement_status: "ready" }));
    assert.match(f.statusText(), /Proposal out of date/);
    assert.equal(f.byNav(APPROVE).disabled, true);
});

test("the adopted plan state is the closed member, never the raw payload token", async () => {
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: [fl2vaClip("clip_1", [modernGuide("g1", HASH_A, 114, "fixed")])],
    });

    // A bogus token is reduced to the closed stale member on adoption, not held raw.
    f.complete(fl2vaPayload({ plan_state: "totally-bogus" }));
    assert.equal(f.enhancement().planState, "stale");

    // An unknown Automatic member keeps the Automatic family's stale member.
    f.complete(fl2vaPayload({ plan_state: "automatic-bogus" }));
    assert.equal(f.enhancement().planState, "automatic-stale");

    // A closed member is adopted as itself.
    f.complete(fl2vaPayload({ plan_state: "interrupted" }));
    assert.equal(f.enhancement().planState, "interrupted");
});

test("an Automatic-mode plan state carries its qualifying prefix and never automatic-ready", async () => {
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "automatic",
        motionContext: false,
        clips: [fl2vaClip("clip_1", [modernGuide("g1", HASH_A, 114, "fixed")])],
    });

    // A payload stating the unqualified cycle member still lands qualified in the UI.
    f.complete(fl2vaPayload({ enhancement_mode: "automatic", plan_state: "preparing" }));
    assert.equal(f.enhancement().planState, "automatic-preparing");

    // There is no `automatic-ready`: the Automatic cycle has no ready arm.
    f.complete(fl2vaPayload({ enhancement_mode: "automatic", plan_state: "ready" }));
    assert.equal(f.enhancement().planState, "automatic-stale");

    // An unknown token is a qualified stale member, never a raw token.
    f.complete(fl2vaPayload({ enhancement_mode: "automatic", plan_state: "mystery" }));
    assert.equal(f.enhancement().planState, "automatic-stale");

    // A member already carrying its prefix stays itself.
    f.complete(fl2vaPayload({ enhancement_mode: "automatic", plan_state: "automatic-generating" }));
    assert.equal(f.enhancement().planState, "automatic-generating");

    // A mode switch re-qualifies the held member instead of exposing it unqualified.
    const select = f.byNav(MODE);
    select.value = "review_first";
    select.dispatch("change");
    assert.equal(f.enhancement().planState, "generating");
    select.value = "automatic";
    select.dispatch("change");
    assert.equal(f.enhancement().planState, "automatic-generating");

    // The state-route readback adopts through the same normalizer, so a bare member in an
    // Automatic readback is held qualified as well.
    f.complete(fl2vaPayload({ enhancement_mode: "automatic", plan_state: "applied" }));
    assert.equal(f.enhancement().planState, "automatic-applied");
    f.run(`adoptEnhancementHead(node.__h3Extender, ${JSON.stringify({ plan_state: "preparing", revision: 6 })})`);
    assert.equal(f.enhancement().planState, "automatic-preparing");

    // The Resume transition also holds Automatic's own member, never the bare one.
    f.complete(fl2vaPayload({
        enhancement_mode: "automatic",
        enhancement_status: "ready",
        plan_state: "interrupted",
        snapshot_id: "s".repeat(64),
        resume_available: true,
        revision: 5,
    }));
    assert.equal(f.enhancement().planState, "automatic-interrupted");
    f.app.queuePrompt = () => Promise.resolve(true);
    assert.equal(await f.run("submitEnhancementResume(node, node.__h3Extender)"), true);
    assert.equal(f.enhancement().planState, "automatic-resuming");
});

test("Resume is offered only for a recoverable interrupted snapshot and submits the bounded carrier", async () => {
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: [fl2vaClip("clip_1", [modernGuide("g1", HASH_A, 114, "fixed")])],
    });
    const resume = f.byNav("extender.prompt-enhancement.resume");
    assert.equal(resume.style.display, "none");

    f.complete(fl2vaPayload({
        enhancement_status: "ready",
        plan_state: "interrupted",
        snapshot_id: null,
        resume_available: false,
    }));
    assert.equal(f.statusText(), "Interrupted run can no longer be resumed — run again.");
    assert.equal(f.byNav("extender.prompt-enhancement.resume").style.display, "none");

    const snapshot = "s".repeat(64);
    f.complete(fl2vaPayload({
        enhancement_status: "ready",
        plan_state: "interrupted",
        snapshot_id: snapshot,
        resume_available: true,
        revision: 5,
    }));
    assert.equal(f.statusText(), "Interrupted — resume, or run again.");
    const visible = f.byNav("extender.prompt-enhancement.resume");
    assert.equal(visible.style.display, "inline-block");
    assert.equal(visible.disabled, false);

    let carrier = "";
    f.app.queuePrompt = () => {
        carrier = f.widget("enhancement_approval").value;
        return Promise.resolve(true);
    };
    const sent = await f.run("submitEnhancementResume(node, node.__h3Extender)");
    assert.equal(sent, true);
    const parsed = JSON.parse(carrier);
    assert.deepEqual(Object.keys(parsed).sort(), ["fingerprint", "kind", "revision", "snapshot"]);
    assert.equal(parsed.kind, "resume");
    assert.equal(parsed.snapshot, snapshot);
    assert.equal(parsed.revision, 5);
    assert.match(parsed.fingerprint, /^[0-9a-f]{64}$/);
    assert.equal(f.widget("enhancement_approval").value, "");
});

test("Off and Automatic keep the authored guide inputs usable", async () => {
    const off = await fixture({
        generationMode: "fl2va",
        enhancementMode: "off",
        motionContext: false,
        clips: [fl2vaClip("clip_1", [modernGuide("g1", HASH_A, 114, "fixed")])],
    });
    assert.equal(off.byNav(APPROVE).disabled, true, "Off offers no approval");
    assert.equal(off.byNav(guideNav("clip_1", "g1", "frame")).disabled, false,
        "Off keeps the authored inputs usable");
    assert.equal(off.byNav(guideNav("clip_1", "g1", "timing-mode")).disabled, false);
    assert.equal(off.byNav(guideNav("clip_1", "g1", "image")).disabled, false);

    const automatic = await fixture({
        generationMode: "fl2va",
        enhancementMode: "automatic",
        motionContext: false,
        clips: [
            fl2vaClip("clip_1", [modernGuide("g1", HASH_A, 114, "fixed")]),
            fl2vaClip("clip_2", [modernGuide("g2", HASH_B, 60, "pe")], 8.0),
        ],
    });
    assert.equal(automatic.byNav(PREPARE).disabled, true, "Automatic hides the Manual actions");
    assert.equal(automatic.byNav(guideNav("clip_1", "g1", "frame")).disabled, false,
        "Automatic keeps the authored inputs usable");

    // The media strip's First/Last controls stay present and enabled while PE is open.
    for (const id of [
        "extender.clip.clip_1.first.load",
        "extender.clip.clip_1.last.load",
        "extender.clip.clip_2.first.source-toggle",
    ]) {
        const control = automatic.byNav(id);
        assert.ok(control, `${id} exists`);
        assert.equal(control.disabled, false, `${id} is enabled while the panel is open`);
    }
    // The first plan has no previous clip, so its ownership toggle is present but disabled.
    assert.equal(automatic.byNav("extender.clip.clip_1.first.source-toggle").disabled, true);

    // Expanding the panel changes no plan state and disables no other region's control.
    const panel = automatic.byNav(PANEL);
    panel.open = true;
    panel.dispatch("toggle");
    assert.equal(automatic.byNav("extender.clip.clip_1.first.load").disabled, false);
    assert.equal(automatic.byNav(guideNav("clip_1", "g1", "frame")).disabled, false);
});

test("the JS fingerprint mirror reproduces the backend recipe", async () => {
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: [clip("clip_1")],
    });
    const digest = await f.run("enhancementFingerprint(node.__h3Extender)");
    assert.equal(digest, "50d6c3bf9d125dad07f3f003d22f453263312fcd9c59404374c88aab46a7ff33");

    // A single authored change changes it.
    f.widget("scene_brief").value = "A different scene";
    const changed = await f.run("enhancementFingerprint(node.__h3Extender)");
    assert.match(changed, /^[0-9a-f]{64}$/);
    assert.notEqual(changed, digest);

    // A non-ASCII brief is escaped exactly like Python's ensure_ascii.
    assert.equal(
        f.run("pythonJsonValue({ brief: '中文' })"),
        "{\"brief\":\"\\u4e2d\\u6587\"}",
    );
});

// ---------------------------------------------------------------- FL2VA submission pair
//
// The backend requires the typed revision + fingerprint pair on every FL2VA enhancement
// submission (`extender.py:7687-7697`) and re-derives the fingerprint from the resolved
// authored inputs in the same operation (`extender.py:7698`). These tests read the carrier
// the real node path emits (the prompt-only API copy and the host's awaited
// `serializeValue`), then hand that exact carrier text to the backend's own grammar and
// admission rule (`prompt_enhancement.parse_carrier` / `fl2va_submission_verdict`) run from
// the Python module. The oracle never restates either rule, so a drift between the JS mirror
// and the backend is a failure here instead of a literal-string mismatch.

const PYTHON = process.env.H3_EXTENDER_PYTHON || process.env.PYTHON || "python";
const REPO_ROOT = fileURLToPath(new URL("..", import.meta.url));

function backendOracle(request) {
    const script = String.raw`
import json
import sys
from types import SimpleNamespace

import prompt_enhancement as pe

request = json.load(sys.stdin)
op = request.get("op")
if op == "fingerprint":
    digest = pe.fl2va_input_fingerprint(**request["authored"])
    answer = {"fingerprint": digest, "canonical": pe.fl2va_fingerprint_is_canonical(digest)}
elif op == "admit":
    carrier = pe.parse_carrier(request["carrier_text"])
    revision = carrier.get("revision")
    fingerprint = carrier.get("fingerprint")
    record = request.get("record")
    head = (
        SimpleNamespace(
            head_revision=int(record["head_revision"]),
            fingerprint=str(record["fingerprint"]),
        )
        if record
        else None
    )
    answer = {
        "carrier": dict(carrier),
        "canonical": pe.fl2va_fingerprint_is_canonical(fingerprint),
        "matches_recomputed": fingerprint == request.get("recomputed_fingerprint"),
        "verdict": dict(
            pe.fl2va_submission_verdict(
                head, carried_revision=revision, fingerprint=fingerprint
            )
        ),
    }
else:
    raise SystemExit("unknown oracle op: " + str(op))
print(json.dumps(answer))
`;
    // A spawn that never started (a transient Windows process-creation failure) is retried
    // once; a process that ran and failed is a real oracle failure and is reported as one.
    let result = null;
    for (let attempt = 0; attempt < 2; attempt += 1) {
        result = spawnSync(PYTHON, ["-c", script], {
            cwd: REPO_ROOT,
            input: JSON.stringify(request),
            encoding: "utf8",
            env: { ...process.env, PYTHONIOENCODING: "utf-8" },
        });
        if (result.status !== null) break;
    }
    assert.equal(
        result.status,
        0,
        `the backend oracle failed: ${String(result.stderr || result.error || "")}`,
    );
    return JSON.parse(result.stdout);
}

const FL2VA_BRIEF = "Harbour at dawn — 中文 scene";
const FL2VA_SYSTEM_PROMPT = "You are a cinematic prompt writer.";
const FL2VA_MODEL = "example-enhancement-model";

// The authored inputs of the fixture below, in the backend recipe's own member names. The
// digest these produce is the backend's answer for the same authored inputs, not a constant.
function fl2vaAuthored(mode) {
    return {
        mode,
        brief: FL2VA_BRIEF,
        system_prompt: FL2VA_SYSTEM_PROMPT,
        model: FL2VA_MODEL,
        clip_ids: ["clip_1"],
        timing: { clip_1: { frame_count: 362, fps: 24 } },
        anchors: { clip_1: { first: false, last: false } },
        guide_rows: {
            clip_1: [{ guide_id: "g1", frame_asset: HASH_A, frame_idx: 114, timing_mode: "fixed" }],
        },
    };
}

async function fl2vaEnhancementFixture(enhancementMode) {
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode,
        motionContext: false,
        systemPrompt: FL2VA_SYSTEM_PROMPT,
        model: FL2VA_MODEL,
        clips: [fl2vaClip("clip_1", [modernGuide("g1", HASH_A, 114, "fixed")])],
    });
    f.widget("scene_brief").value = FL2VA_BRIEF;
    return f;
}

function promptOnlyCarrier(f, index) {
    return JSON.parse(f.submissions[index].payload.output["7"].inputs.enhancement_approval);
}

test("an FL2VA Prepare, Regenerate and Automatic carrier carries the pair the backend admits", async () => {
    const expected = backendOracle({ op: "fingerprint", authored: fl2vaAuthored("review_first") });
    assert.equal(expected.canonical, true, "the backend's digest is a canonical carrier value");

    const f = await fl2vaEnhancementFixture("review_first");
    f.runtime().enhancementHead.revision = 3;
    // The head fingerprint the browser last read, from the backend's own recipe.
    f.runtime().enhancementHead.fingerprint = expected.fingerprint;

    const admitted = (carrier) => backendOracle({
        op: "admit",
        carrier_text: JSON.stringify(carrier),
        recomputed_fingerprint: expected.fingerprint,
        record: { head_revision: 3, fingerprint: expected.fingerprint },
    });

    // Prepare.
    assert.equal(await f.submit("prepare", "all"), true);
    assert.equal(f.submissions.length, 1);
    const prepare = promptOnlyCarrier(f, 0);
    assert.deepEqual(Object.keys(prepare).sort(), ["fingerprint", "kind", "nonce", "revision", "scope"]);
    assert.equal(prepare.kind, "prepare");
    assert.equal(prepare.scope, "all");
    assert.equal(prepare.revision, 3, "the carrier carries the head revision the browser read");
    assert.equal(prepare.fingerprint, expected.fingerprint,
        "the carrier carries the backend's own digest for the authored inputs");
    let verdict = admitted(prepare);
    assert.equal(verdict.canonical, true);
    assert.equal(verdict.matches_recomputed, true);
    assert.equal(verdict.verdict.kind, "admit");
    assert.equal(verdict.verdict.advance, false);
    f.executed("prompt-1");

    // Regenerate all.
    assert.equal(await f.submit("regenerate", "all"), true);
    assert.equal(f.submissions.length, 2);
    const regenerateAll = promptOnlyCarrier(f, 1);
    assert.deepEqual(Object.keys(regenerateAll).sort(), ["fingerprint", "kind", "nonce", "revision", "scope"]);
    assert.equal(regenerateAll.kind, "regenerate");
    assert.equal(regenerateAll.scope, "all");
    assert.equal(regenerateAll.revision, 3);
    assert.equal(regenerateAll.fingerprint, expected.fingerprint);
    verdict = admitted(regenerateAll);
    assert.equal(verdict.verdict.kind, "admit");
    f.executed("prompt-2");

    // Per-clip Regenerate.
    assert.equal(await f.submit("regenerate", "clip_1"), true);
    assert.equal(f.submissions.length, 3);
    const regenerateOne = promptOnlyCarrier(f, 2);
    assert.equal(regenerateOne.kind, "regenerate");
    assert.equal(regenerateOne.scope, "clip_1");
    assert.equal(regenerateOne.revision, 3);
    assert.equal(regenerateOne.fingerprint, expected.fingerprint);
    verdict = admitted(regenerateOne);
    assert.equal(verdict.verdict.kind, "admit");

    // Automatic: the host's Queue, whose awaited `serializeValue` is the submission step.
    const automaticExpected = backendOracle({ op: "fingerprint", authored: fl2vaAuthored("automatic") });
    const automatic = await fl2vaEnhancementFixture("automatic");
    automatic.runtime().enhancementHead.revision = 3;
    const queued = await automatic.queueSerialized();
    const automaticCarrier = JSON.parse(queued.approval);
    assert.deepEqual(Object.keys(automaticCarrier).sort(), ["fingerprint", "kind", "revision", "token"]);
    assert.equal(automaticCarrier.kind, "auto");
    assert.equal(automaticCarrier.revision, 3);
    assert.equal(automaticCarrier.fingerprint, automaticExpected.fingerprint);
    const automaticVerdict = backendOracle({
        op: "admit",
        carrier_text: queued.approval,
        recomputed_fingerprint: automaticExpected.fingerprint,
        record: { head_revision: 3, fingerprint: automaticExpected.fingerprint },
    });
    assert.equal(automaticVerdict.canonical, true);
    assert.equal(automaticVerdict.matches_recomputed, true);
    assert.equal(automaticVerdict.verdict.kind, "admit");
    assert.equal(automaticVerdict.verdict.advance, false);
    assert.equal(automatic.submissions.length, 0,
        "an Automatic Run is the host's Queue, never a prompt-only pass");

    // The pair is resolved inside the serializer, not when the Queue starts: an authored edit
    // between `beforeQueued` and the host's awaited `serializeValue` is what this submission
    // carries, and it matches the backend's digest for the post-edit inputs.
    const editedExpected = backendOracle({
        op: "fingerprint",
        authored: { ...fl2vaAuthored("automatic"), brief: "The harbour at dusk" },
    });
    automatic.jsonWidget.beforeQueued({ isPartialExecution: false });
    automatic.widget("scene_brief").value = "The harbour at dusk";
    const approvalWidget = automatic.widget("enhancement_approval");
    const editedCarrier = JSON.parse(await approvalWidget.serializeValue(
        automatic.node,
        automatic.node.widgets.indexOf(approvalWidget),
    ));
    automatic.jsonWidget.afterQueued({ isPartialExecution: false });
    assert.equal(editedCarrier.fingerprint, editedExpected.fingerprint);
    assert.equal(editedCarrier.revision, 3);
    const editedVerdict = backendOracle({
        op: "admit",
        carrier_text: JSON.stringify(editedCarrier),
        recomputed_fingerprint: editedExpected.fingerprint,
        record: { head_revision: 3, fingerprint: editedExpected.fingerprint },
    });
    assert.equal(editedVerdict.verdict.kind, "admit");
});

test("a head moved before admission makes the submitted carrier stale, never silently accepted", async () => {
    const authored = fl2vaAuthored("review_first");
    const fingerprintBefore = backendOracle({ op: "fingerprint", authored }).fingerprint;
    const fingerprintAfter = backendOracle({
        op: "fingerprint",
        authored: { ...authored, brief: "The harbour at dusk" },
    }).fingerprint;
    assert.match(fingerprintBefore, /^[0-9a-f]{64}$/);
    assert.match(fingerprintAfter, /^[0-9a-f]{64}$/);
    assert.notEqual(fingerprintAfter, fingerprintBefore);

    const f = await fl2vaEnhancementFixture("review_first");
    f.runtime().enhancementHead.revision = 3;
    f.runtime().enhancementHead.fingerprint = fingerprintBefore;

    // The carrier this submission assembles is current against the head it read.
    assert.equal(await f.submit("prepare", "all"), true);
    const current = backendOracle({
        op: "admit",
        carrier_text: JSON.stringify(promptOnlyCarrier(f, 0)),
        recomputed_fingerprint: fingerprintBefore,
        record: { head_revision: 3, fingerprint: fingerprintBefore },
    });
    assert.equal(current.verdict.kind, "admit");
    f.executed("prompt-1");

    // A concurrent publication advances the head while this submission's POST is in flight:
    // its carrier was already assembled from revision 3 and the old authored digest.
    const realQueuePrompt = f.api.queuePrompt;
    let releasePost;
    const postGate = new Promise((resolve) => { releasePost = resolve; });
    let posted = false;
    f.api.queuePrompt = async (...args) => {
        posted = true;
        await postGate;
        return realQueuePrompt.apply(f.api, args);
    };
    const pending = f.submit("prepare", "all");
    for (let attempt = 0; attempt < 100 && !posted; attempt += 1) await flush();
    assert.equal(posted, true, "the assembled carrier reached the POST");
    assert.notEqual(f.runtime().enhancementReservation, null,
        "the reservation is held across the POST");
    f.runtime().enhancementHead.revision = 4;
    f.runtime().enhancementHead.fingerprint = fingerprintAfter;
    releasePost();
    assert.equal(await pending, true);
    f.api.queuePrompt = realQueuePrompt;

    const stale = promptOnlyCarrier(f, 1);
    assert.equal(stale.revision, 3,
        "the emitted carrier is not silently re-stamped with the newer revision");
    assert.equal(stale.fingerprint, fingerprintBefore);
    const verdict = backendOracle({
        op: "admit",
        carrier_text: JSON.stringify(stale),
        recomputed_fingerprint: fingerprintBefore,
        record: { head_revision: 4, fingerprint: fingerprintAfter },
    });
    assert.equal(verdict.matches_recomputed, true,
        "the submission's own authored inputs still hash to its carrier");
    assert.equal(verdict.verdict.kind, "stale",
        "a moved head refuses the carrier instead of silently accepting it");
    assert.equal(verdict.verdict.reason, "revision");
    assert.equal(f.submissions.length, 2, "the stale carrier is submitted once, never retried");
    assert.equal(f.runtime().enhancementReservation, null,
        "the reservation is released exactly once");
});

test("a Ref2VA carrier stays pair-free and an unavailable fingerprint refuses instead of sending an empty pair", async () => {
    const ref2va = await fixture({ enhancementMode: "review_first", motionContext: false });
    assert.equal(await ref2va.submit("prepare", "all"), true);
    const carrierText = ref2va.submissions[0].payload.output["7"].inputs.enhancement_approval;
    const carrier = JSON.parse(carrierText);
    assert.deepEqual(Object.keys(carrier), ["kind", "scope", "nonce"],
        "the Ref2VA envelope keeps its exact shape");
    assert.equal("revision" in carrier, false, "no empty revision member is added");
    assert.equal("fingerprint" in carrier, false, "no empty fingerprint member is added");
    assert.equal(
        backendOracle({ op: "admit", carrier_text: carrierText }).verdict.kind,
        "stale",
        "a pair-free carrier is exactly what the FL2VA admission refuses; Ref2VA never reaches it",
    );

    // An FL2VA action that cannot compute the authored digest refuses locally: it never
    // posts a pair-less (or empty-pair) envelope the backend would reject from the queue.
    const fl2va = await fl2vaEnhancementFixture("review_first");
    fl2va.context.crypto = {};
    assert.equal(await fl2va.submit("prepare", "all"), false);
    assert.equal(fl2va.submissions.length, 0, "no pair-less FL2VA envelope is ever posted");
    assert.equal(fl2va.runtime().enhancementReservation, null,
        "the refused action releases its reservation");
    assert.match(fl2va.noticeText(), /fingerprint/i);
});

// ------------------------------------------------- the arrival readback and the declaration
//
// R1-B2: the client never read the persisted head back on load and never declared a working
// state, so an authored edit could not make the stored review stale server-side and a reload
// could not show what the server holds. These cases drive the real module's own two entry
// points (`refreshEnhancementHead`, `sendEnhancementWorkingState`) and the production load
// hook, and read the fingerprint from the backend's own recipe rather than a literal.
//
// The head is memory-only by contract, so a reload oracle has to say what the browser holds:
// a session that has already received a payload holds the head's project token (the execution
// path publishes it); a cold page load holds nothing and the server's refusal is the foreign
// case below. Both are asserted; neither is faked with a token the browser invented.

const HEAD_ROUTE = "/h3_extender/enhancement/state";
const PROJECT_TOKEN = "p".repeat(32);
// Longer than the module's own debounce window, so a settled edit has been sent.
const DECLARE_WAIT = 350;

function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

// One recorder for the region's own HTTP surface on the state route: a GET is the head
// readback, a POST is the working-state declaration. Nothing else is expected here.
function headCalls({ readback = null, declaration = null } = {}) {
    const calls = [];
    const fetchStub = async (url, options = {}) => {
        const method = String(options.method || "GET").toUpperCase();
        const body = options.body ? JSON.parse(String(options.body)) : null;
        calls.push({ url, method, body });
        const answer = method === "GET" ? readback : declaration;
        if (typeof answer === "function") return answer({ url, method, body, calls });
        return answer || { ok: true, json: async () => ({ ok: true, bound: false, revision: 0 }) };
    };
    return {
        calls,
        fetch: fetchStub,
        gets: () => calls.filter((call) => call.method === "GET"),
        posts: () => calls.filter((call) => call.method === "POST"),
    };
}

function boundReadback(extra = {}) {
    return {
        ok: true,
        status: 200,
        json: async () => ({
            ok: true,
            bound: true,
            revision: 5,
            fingerprint: HASH_B,
            approval_generation: 4,
            approval_token: "k".repeat(64),
            project_token: PROJECT_TOKEN,
            snapshot_id: null,
            plan_state: "stale",
            ...extra,
        }),
    };
}

// The declaration reply echoes the fingerprint the client declared, exactly as the backend's
// own record readback does after the atomic advance.
function declarationReply(extra = {}) {
    return ({ body }) => ({
        ok: true,
        status: 200,
        json: async () => ({
            ok: true,
            bound: true,
            changed: true,
            revision: Number(body.revision) + 1,
            fingerprint: body.fingerprint,
            approval_generation: 5,
            approval_token: "k".repeat(64),
            project_token: body.project_token,
            snapshot_id: null,
            plan_state: "stale",
            ...extra,
        }),
    });
}

// A ready Review-first FL2VA region whose head the browser has already read: revision 3 at
// HASH_A, holding the head's project token.
async function seatedFl2vaFixture({ fetch: fetchStub } = {}) {
    const f = await fl2vaEnhancementFixture("review_first");
    f.context.fetch = fetchStub;
    f.runtime().enhancementHead.projectToken = PROJECT_TOKEN;
    f.runtime().enhancementHead.revision = 3;
    f.runtime().enhancementHead.fingerprint = HASH_A;
    f.complete(fl2vaPayload({ revision: 3 }));
    assert.equal(f.statusText(), READY_TEXT, "the fixture starts from a current proposal");
    return f;
}

test("arrival re-reads the head with the held token and a moved head is shown out of date", async () => {
    const head = headCalls({ readback: boundReadback() });
    const f = await seatedFl2vaFixture({ fetch: head.fetch });

    const answer = await f.arrival();
    assert.ok(answer && answer.status === 200, "the arrival resolved the server's answer");

    assert.equal(head.gets().length, 1, "arrival performs exactly one head readback");
    assert.equal(head.posts().length, 0, "a readback is never a declaration");
    const url = head.gets()[0].url;
    assert.ok(url.startsWith(`${HEAD_ROUTE}?`), `the readback is the existing state route: ${url}`);
    const query = new URLSearchParams(url.slice(HEAD_ROUTE.length + 1));
    assert.equal(query.get("owner_id"), "7");
    assert.equal(query.get("project_token"), PROJECT_TOKEN,
        "the browser presents the project token it holds");

    // The server's head is adopted: revision, fingerprint, project token and the rest.
    assert.equal(f.runtime().enhancementHead.revision, 5);
    assert.equal(f.runtime().enhancementHead.fingerprint, HASH_B);
    assert.equal(f.runtime().enhancementHead.projectToken, PROJECT_TOKEN);
    assert.equal(f.runtime().enhancementHead.generation, 4);
    assert.equal(f.runtime().enhancementHead.token, "k".repeat(64));
    assert.equal(f.enhancement().headState, "bound");

    // The stored review the page shows was built at revision 3 from HASH_A, so it is not the
    // head's content any more: it renders as out of date and Approve is unavailable, rather
    // than a reload silently leaving it ready.
    assert.equal(f.enhancement().status, "changed");
    assert.equal(f.enhancement().planState, "stale");
    assert.notEqual(f.statusText(), READY_TEXT, "a moved head is never rendered as ready");
    assert.match(f.statusText(), /^Proposal out of date/);
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.equal(f.submissions.length, 0, "the readback spends no provider call and queues nothing");
});

test("a reload that cannot present a token names the unverified head instead of showing it ready", async () => {
    const head = headCalls({
        readback: {
            ok: false,
            status: 409,
            json: async () => ({ ok: false, reason: "foreign_project" }),
        },
    });
    // A cold page reload: this page has received no payload, so it holds neither the project
    // token nor a proposal. The stored head exists server-side, and the readback it can make
    // is refused by design - the region must say so rather than invite a Queue against a head
    // it could not read.
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        clips: [fl2vaClip("clip_1", [modernGuide("g1", HASH_A, 114, "fixed")])],
    });
    f.context.fetch = head.fetch;
    assert.equal(f.runtime().enhancementHead.projectToken, "");
    assert.equal(f.enhancement().hasPayload, false);

    await f.arrival();

    assert.equal(head.gets().length, 1);
    assert.equal(head.posts().length, 0, "a refused readback is not retried and declares nothing");
    const query = new URLSearchParams(head.gets()[0].url.slice(HEAD_ROUTE.length + 1));
    assert.equal(query.get("project_token"), "", "nothing is invented in place of the token");
    assert.equal(query.get("owner_id"), "7");

    assert.equal(f.runtime().enhancementHead.verified, false);
    assert.equal(f.enhancement().headState, "foreign",
        "an unverifiable stored head is its own named state");
    assert.match(f.statusText(), /could not be re-read/i,
        "the region states the unverified head instead of Queue-to-prepare");
    assert.match(f.statusText(), /Queue once/i, "the bounded line says how to recover");
    assert.match(f.statusText(), /not shown as current/i);
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.match(f.noticeText(), /could not be re-read/i, "the bounded line is visible");
    // The authored state the user holds is untouched by a failed readback.
    assert.equal(f.widget("scene_brief").value, "");
});

test("an unbound readback adopts revision 0 and never promotes the held proposal to current", async () => {
    const head = headCalls({
        readback: { ok: true, status: 200, json: async () => ({ ok: true, bound: false, revision: 0 }) },
    });
    const f = await seatedFl2vaFixture({ fetch: head.fetch });

    await f.arrival();

    assert.equal(f.runtime().enhancementHead.verified, true);
    assert.equal(f.runtime().enhancementHead.revision, 0);
    assert.equal(f.runtime().enhancementHead.fingerprint, "");
    assert.equal(f.enhancement().headState, "unbound");
    // No record means the held proposal is not the server's current head: it is not ready.
    assert.notEqual(f.statusText(), READY_TEXT);
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.equal(head.posts().length, 0);
});

test("a workflow load re-reads the head through the production load hook", async () => {
    const head = headCalls({ readback: boundReadback({ revision: 2, fingerprint: HASH_C }) });
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        loadOrder: true,
        fetch: head.fetch,
        clips: [fl2vaClip("clip_1", [modernGuide("g1", HASH_A, 114, "fixed")])],
    });
    // The hook is async; give its one round trip a turn to settle.
    await sleep(0);

    assert.equal(head.gets().length, 1, "the load hook fetches the head readback exactly once");
    const query = new URLSearchParams(head.gets()[0].url.slice(HEAD_ROUTE.length + 1));
    assert.equal(query.get("owner_id"), "7");
    assert.equal(query.get("project_token"), "",
        "a cold page load holds no token, and none is invented");
    assert.equal(f.runtime().enhancementHead.revision, 2);
    assert.equal(f.runtime().enhancementHead.fingerprint, HASH_C);
    assert.equal(f.enhancement().headState, "bound");
    assert.equal(head.posts().length, 0, "a load reads, it never declares");
});

test("an authored edit declares exactly one working state with the carrier's own fingerprint", async () => {
    const head = headCalls({ readback: boundReadback({ revision: 3, fingerprint: HASH_A }), declaration: declarationReply() });
    const f = await seatedFl2vaFixture({ fetch: head.fetch });

    const brief = f.byNav(USER_PROMPT);
    brief.value = "The harbour at dusk";
    brief.dispatch("input");
    await sleep(DECLARE_WAIT);

    const posts = head.posts();
    assert.equal(posts.length, 1, "one settled authored edit is exactly one declaration");
    assert.equal(posts[0].url, HEAD_ROUTE, "the internal state route is the destination");
    const body = posts[0].body;
    assert.deepEqual(
        Object.keys(body).sort(),
        ["action_state", "declaration_id", "fingerprint", "owner_id", "project_token", "revision", "seq"],
        "exactly the seven declared members",
    );
    assert.equal(body.owner_id, "7");
    assert.equal(body.project_token, PROJECT_TOKEN);
    assert.equal(body.revision, 3, "the declaration carries the revision this browser last read");
    assert.equal(Number.isInteger(body.seq), true);
    assert.equal(Number.isInteger(body.seq) && body.seq >= 0, true);
    assert.ok(String(body.declaration_id).length > 0, "the declaration id is a fresh opaque id");
    assert.equal(String(body.declaration_id).includes("The harbour"), false);
    assert.equal(JSON.stringify(body).includes("dusk"), false,
        "no prompt text travels in a declaration");

    // The declared digest is the backend's own for the new authored inputs, and it is the very
    // value the submission carrier's builder computes: one implementation, not two.
    const expected = backendOracle({
        op: "fingerprint",
        authored: { ...fl2vaAuthored("review_first"), brief: "The harbour at dusk" },
    });
    assert.equal(body.fingerprint, expected.fingerprint,
        "the declaration carries the backend recipe's digest for the authored inputs");
    const pair = await f.run("enhancementSubmissionPair(node.__h3Extender)");
    assert.equal(pair.fingerprint, body.fingerprint,
        "the carrier and the declaration compute the fingerprint with the same function");
    assert.equal(body.action_state, "stale",
        "the edit moved the ready proposal out of date, so the head is declared stale");

    // The declaration is a zero-provider-call arrival: no queue submission, no approval.
    assert.equal(f.submissions.length, 0);
    assert.equal(f.widget("enhancement_approval").value, "");

    // The adopted reply is the server's word: the revision advanced and the region is stale.
    assert.equal(f.runtime().enhancementHead.revision, 4);
    assert.equal(f.runtime().enhancementHead.fingerprint, body.fingerprint);
    assert.notEqual(f.statusText(), READY_TEXT);

    // The same edit again is current in content: the DOM guard and the sender both no-op.
    brief.dispatch("input");
    await sleep(DECLARE_WAIT);
    assert.equal(head.posts().length, 1, "an unchanged authored value sends nothing");
});

test("a burst of edits collapses into one declaration and a repaint is a no-op", async () => {
    const head = headCalls({ readback: boundReadback({ revision: 3, fingerprint: HASH_A }), declaration: declarationReply() });
    const f = await seatedFl2vaFixture({ fetch: head.fetch });

    const brief = f.byNav(USER_PROMPT);
    for (const value of ["The", "The harbour", "The harbour at dusk"]) {
        brief.value = value;
        brief.dispatch("input");
    }
    await sleep(DECLARE_WAIT);
    assert.equal(head.posts().length, 1, "a burst inside one settle window is one declaration");

    // A second settled edit is one more declaration, with the next sequence and the newest
    // fingerprint (no edit is lost, and the client counter only moves forward).
    brief.value = "The harbour at dusk, wide";
    brief.dispatch("input");
    await sleep(DECLARE_WAIT);
    assert.equal(head.posts().length, 2);
    assert.ok(head.posts()[1].body.seq > head.posts()[0].body.seq,
        "the follow-up declaration carries the next sequence");
    assert.notEqual(head.posts()[1].body.fingerprint, head.posts()[0].body.fingerprint,
        "the follow-up carries the newest fingerprint");

    // A mere repaint declares nothing, and the sender itself is a no-op on an unchanged
    // fingerprint (mirroring the backend's "unchanged fingerprint writes nothing").
    const before = head.posts().length;
    f.run("render(node, node.__h3Extender)");
    f.run("render(node, node.__h3Extender)");
    f.run("paintEnhancementRegion(node, node.__h3Extender)");
    await sleep(DECLARE_WAIT);
    assert.equal(head.posts().length, before, "a repaint never declares a working state");
    assert.equal(await f.declare(), false, "an unchanged fingerprint sends nothing");
    assert.equal(head.posts().length, before);
});

test("a declaration never fires while a prompt-only pass is in flight", async () => {
    const head = headCalls({ readback: boundReadback({ revision: 3, fingerprint: HASH_A }), declaration: declarationReply() });
    const f = await seatedFl2vaFixture({ fetch: head.fetch });

    // Hold the prompt-only host call open so the pass is genuinely in flight.
    const realQueuePrompt = f.api.queuePrompt;
    let release = null;
    const gate = new Promise((resolve) => { release = resolve; });
    let posted = false;
    f.api.queuePrompt = async (...args) => {
        posted = true;
        await gate;
        return realQueuePrompt.apply(f.api, args);
    };
    const pending = f.submit("prepare", "all");
    for (let attempt = 0; attempt < 200 && !posted; attempt += 1) await flush();
    assert.equal(posted, true, "the prompt-only pass reached the host");
    assert.notEqual(f.runtime().enhancementReservation, null, "the pass is in flight");

    // A guide removal during the flight is an authored edit that does not retire the pass
    // (`removeClipFrame` is not one of the `markEnhancementChanged` callers), so the sender
    // must defer rather than interleave a declaration with the submission.
    f.byNav(guideNav("clip_1", "g1", "remove")).dispatch("click");
    await sleep(DECLARE_WAIT);
    assert.equal(head.posts().length, 0,
        "no declaration while the prompt-only pass is in flight");

    release();
    assert.equal(await pending, true);
    f.api.queuePrompt = realQueuePrompt;
    // The pass is only over once its terminal payload arrives; only then is the region free
    // of a prompt-only action (the deferred declaration must wait for exactly that).
    f.executed("prompt-1");
    await sleep(DECLARE_WAIT);
    assert.equal(head.posts().length, 1,
        "the deferred declaration fires exactly once, after the pass settled");
});

test("edits during one in-flight declaration collapse into one follow-up", async () => {
    let release = null;
    const gate = new Promise((resolve) => { release = resolve; });
    let held = false;
    const head = headCalls({
        readback: boundReadback({ revision: 3, fingerprint: HASH_A }),
        declaration: async ({ body }) => {
            // Hold the first declaration's round trip open so later edits arrive in flight.
            if (!held) {
                held = true;
                await gate;
            }
            return {
                ok: true,
                status: 200,
                json: async () => ({
                    ok: true,
                    bound: true,
                    changed: true,
                    revision: Number(body.revision) + 1,
                    fingerprint: body.fingerprint,
                    project_token: body.project_token,
                }),
            };
        },
    });
    const f = await seatedFl2vaFixture({ fetch: head.fetch });
    const brief = f.byNav(USER_PROMPT);

    brief.value = "First edit";
    brief.dispatch("input");
    await sleep(DECLARE_WAIT);
    assert.equal(head.posts().length, 1, "the first declaration is in flight");
    const firstSeq = head.posts()[0].body.seq;

    for (const value of ["Second", "Third", "The final state"]) {
        brief.value = value;
        brief.dispatch("input");
        await sleep(20);
    }
    await sleep(DECLARE_WAIT);
    assert.equal(head.posts().length, 1, "no second declaration is started while one is in flight");

    release();
    await sleep(DECLARE_WAIT);
    assert.equal(head.posts().length, 2, "exactly one follow-up carries the collapsed edits");
    assert.ok(head.posts()[1].body.seq > firstSeq,
        "the follow-up carries the next sequence");
    const expected = backendOracle({
        op: "fingerprint",
        authored: { ...fl2vaAuthored("review_first"), brief: "The final state" },
    });
    assert.equal(head.posts()[1].body.fingerprint, expected.fingerprint,
        "the follow-up carries the newest authored state, so no edit is lost");
});

test("a rejected declaration is its own bounded state and is never retried", async () => {
    const head = headCalls({
        readback: boundReadback({ revision: 3, fingerprint: HASH_A }),
        declaration: {
            ok: false,
            status: 409,
            json: async () => ({ ok: false, reason: "foreign_project" }),
        },
    });
    const f = await seatedFl2vaFixture({ fetch: head.fetch });

    const brief = f.byNav(USER_PROMPT);
    brief.value = "The harbour at dusk";
    brief.dispatch("input");
    await sleep(DECLARE_WAIT);

    assert.equal(head.posts().length, 1, "one attempt, never a retry loop");
    assert.equal(f.enhancement().headState, "declaration-rejected",
        "a refused declaration is a named state, not a silent success");
    assert.notEqual(f.statusText(), READY_TEXT, "the review is not shown as current");
    assert.match(f.noticeText(), /declaration/i);
    assert.match(f.noticeText(), /not accepted|could not be declared/i,
        "the bounded line says the declaration failed");
    // The authored value and the approval carrier are untouched by the failure.
    assert.equal(f.widget("scene_brief").value, "The harbour at dusk");
    assert.equal(f.widget("enhancement_approval").value, "");
    assert.equal(f.submissions.length, 0);

    await sleep(DECLARE_WAIT * 2);
    assert.equal(head.posts().length, 1, "a rejection is never retried automatically");

    // The next authored change sends again: exactly one fresh attempt.
    brief.value = "Another scene";
    brief.dispatch("input");
    await sleep(DECLARE_WAIT);
    assert.equal(head.posts().length, 2);
});

test("each structural authored edit declares one working state", async () => {
    const head = headCalls({ readback: boundReadback({ revision: 3, fingerprint: HASH_A }), declaration: declarationReply() });
    // Two plans, so a plan removal is an available edit, and one guide to re-index/remove.
    const f = await fixture({
        generationMode: "fl2va",
        enhancementMode: "review_first",
        motionContext: false,
        systemPrompt: FL2VA_SYSTEM_PROMPT,
        model: FL2VA_MODEL,
        clips: [
            fl2vaClip("clip_1", [modernGuide("g1", HASH_A, 114, "fixed")]),
            fl2vaClip("clip_2", []),
        ],
    });
    f.context.fetch = head.fetch;
    f.widget("scene_brief").value = FL2VA_BRIEF;
    f.runtime().enhancementHead.projectToken = PROJECT_TOKEN;
    f.runtime().enhancementHead.revision = 3;
    f.runtime().enhancementHead.fingerprint = HASH_A;
    f.complete(fl2vaPayload({ revision: 3 }));

    // An authored guide index.
    const authored = f.byNav(guideNav("clip_1", "g1", "frame"));
    authored.value = "120";
    authored.dispatch("change");
    await sleep(DECLARE_WAIT);
    assert.equal(head.posts().length, 1, "an authored index declares once");

    // A duration edit changes the aligned frame count.
    const duration = f.findNumberInput("150");
    assert.ok(duration, "the card carries its duration input");
    duration.value = "9.5";
    duration.dispatch("change");
    await sleep(DECLARE_WAIT);
    assert.equal(head.posts().length, 2, "a duration edit declares once");

    // A guide removal drops a row from the fingerprint.
    f.byNav(guideNav("clip_1", "g1", "remove")).dispatch("click");
    await sleep(DECLARE_WAIT);
    assert.equal(head.posts().length, 3, "a guide removal declares once");

    // A plan removal changes the ordered clip ids.
    const remove = f.findIn(f.runtime().cards, (element) => (
        element.tagName === "BUTTON" && /Remove this FL2VA plan/.test(String(element.title))
    ));
    assert.ok(remove, "the card carries its plan remove control");
    assert.equal(remove.disabled, false, "a two-plan timeline can lose one");
    remove.dispatch("click");
    await sleep(DECLARE_WAIT);
    assert.equal(head.posts().length, 4, "a plan removal declares once");

    const fingerprints = head.posts().map((call) => call.body.fingerprint);
    assert.equal(new Set(fingerprints).size, fingerprints.length,
        "each structural edit declares a distinct fingerprint");
    const seqs = head.posts().map((call) => call.body.seq);
    assert.deepEqual([...seqs].sort((a, b) => a - b), seqs, "the client sequence only advances");
    assert.equal(f.submissions.length, 0, "no structural edit spends a provider call");
});

test("an Off region and a non-FL2VA region declare nothing", async () => {
    const off = await fixture({ generationMode: "fl2va", enhancementMode: "off", motionContext: false, clips: [fl2vaClip("clip_1", [])] });
    const offHead = headCalls({ declaration: declarationReply() });
    off.context.fetch = offHead.fetch;
    off.runtime().enhancementHead.projectToken = PROJECT_TOKEN;
    off.byNav(USER_PROMPT).value = "Off scene";
    off.byNav(USER_PROMPT).dispatch("input");
    await sleep(DECLARE_WAIT);
    assert.equal(offHead.calls.length, 0, "an Off region neither reads nor declares");
    assert.equal(await off.declare(), false);

    const ref2va = await fixture({ generationMode: "ref2va", enhancementMode: "review_first", motionContext: false });
    const refHead = headCalls({ declaration: declarationReply() });
    ref2va.context.fetch = refHead.fetch;
    ref2va.runtime().enhancementHead.projectToken = PROJECT_TOKEN;
    ref2va.byNav(USER_PROMPT).value = "Ref2VA scene";
    ref2va.byNav(USER_PROMPT).dispatch("input");
    await sleep(DECLARE_WAIT);
    assert.equal(refHead.calls.length, 0,
        "the head is FL2VA's, so a Ref2VA edit declares nothing");
    assert.equal(await ref2va.declare(), false);
});
