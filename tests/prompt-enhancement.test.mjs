import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

// The prompt-enhancement region is exercised through the real module inside a
// stubbed DOM: no browser, no ComfyUI frontend, no provider and no network.
const source = readFileSync(
    process.env.H3_EXTENDER_SOURCE || new URL("../web/extender.js", import.meta.url),
    "utf8",
).replace(/^import .*;\r?\n/gm, "");

const MODE = "extender.prompt-enhancement.mode";
const BRIEF = "extender.prompt-enhancement.brief";
const VIEW_PROMPT = "extender.prompt-enhancement.view-prompt";
const REFRESH = "extender.prompt-enhancement.refresh";
const APPROVE = "extender.prompt-enhancement.approve-generate";
const PROMPTS = "extender.prompt-enhancement.prompts";
const STATUS = "extender.prompt-enhancement.status";

const IDENTITY = "sha256:5d41402abc4b2a76b9719d911017c592";
const ENTRIES = [
    { clip_id: "clip_1", label: "Opening", prompt: "Wide establishing shot of a quiet harbour at dawn." },
    { clip_id: "clip_2", label: "Approach", prompt: "Slow push-in towards the moored boat." },
];

const READY_TEXT = "Prompts ready — review, then Approve and generate";
const STALE_TEXT = "Approval is out of date: brief. Queue to prepare an updated proposal.";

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
                results.push(handler({ preventDefault() {}, stopPropagation() {}, ...event }));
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
    const enhancementMode = options.enhancementMode || "off";
    const initialApproval = options.approval || "";
    // Ref2VA Motion OFF is the random-access path whose card badges and Validated
    // guard read the explicit per-clip id sets.
    const motionContext = options.motionContext ?? true;
    // The cache the server reads. `computed` mirrors the server's derivation: computed and
    // not validated, which is exactly what `computed_clip_ids` carries on the wire.
    const cache = options.cache || {};
    const listeners = {};
    let extension;

    const app = {
        registerExtension(value) {
            extension = value;
        },
        graph: null,
    };
    const context = vm.createContext({
        app,
        // ComfyUI delivers its terminal execution events through api.addEventListener,
        // and the page-hide capture installed by setup() touches window.
        api: {
            apiURL(value) {
                return value;
            },
            addEventListener(type, handler) {
                (listeners[type] ||= []).push(handler);
            },
            async fetchApi() {
                return { ok: false, json: async () => ({}) };
            },
        },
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
        fetch: async () => ({ ok: true, json: async () => ({ ok: true }) }),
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
            this.properties = {};
            this.size = [1400, 900];
            this.widgets = [
                {
                    name: "clips_json",
                    value: JSON.stringify({
                        version: 2,
                        generation_mode: "ref2va",
                        motion_context: motionContext,
                        clips,
                        mode_clips: { ref2va: clips, fl2va: [clip("inactive")] },
                    }),
                },
                { name: "refs_json", value: "{}" },
                { name: "generation_mode", value: "ref2va" },
                { name: "motion_context", value: motionContext },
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
    context.node = node;
    vm.runInContext("buildUi(node); updateHidden(node, node.__h3Extender)", context, { filename: "fixture" });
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

    return {
        node,
        context,
        app,
        runtime,
        enhancement,
        widget,
        jsonWidget,
        byNav,
        allNavIds,
        allElementsWithin,
        state() {
            return JSON.parse(jsonWidget.value);
        },
        statusText() {
            return runtime().enhancementStatusSpan.textContent;
        },
        noticeText() {
            return runtime().enhancementNotice ? runtime().enhancementNotice.textContent : "";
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
        setEnhancement(patch) {
            Object.assign(enhancement(), patch);
        },
        // Publish the node on the real app graph so the extension's terminal-event
        // handlers can find it the way ComfyUI's do.
        attachGraph(id = 7) {
            node.id = id;
            node.comfyClass = "MiniMaxH3Extender";
            app.graph = { _nodes: [node], setDirtyCanvas() {} };
            return id;
        },
        // Deliver one ComfyUI websocket event to the registered listeners.
        emit(type, detail) {
            for (const handler of listeners[type] || []) handler({ type, detail });
        },
        // ComfyUI's own Queue: records the approval carrier value at queue time.
        queue() {
            const approval = widget("enhancement_approval").value;
            jsonWidget.afterQueued({ isPartialExecution: false });
            return { approval };
        },
        complete(extra = {}) {
            node.onExecuted({
                h3_extender_state: [{
                    generation_mode: "ref2va",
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
    };
}

// ---------------------------------------------------------------- inventory

test("the region exposes every sketch-manifest control plus a polite status region", async () => {
    const f = await fixture();

    assert.ok(f.runtime().enhancementPanel, "the prompt enhancement region exists");
    const mode = f.byNav(MODE);
    assert.equal(mode.tagName, "SELECT");
    assert.deepEqual(mode.children.map((option) => option.value), ["off", "automatic", "review_first"]);
    assert.deepEqual(mode.children.map((option) => option.textContent), ["Off", "Automatic", "Review first"]);
    assert.equal(mode.value, "off");

    assert.equal(f.byNav(BRIEF).tagName, "TEXTAREA");
    assert.equal(f.byNav(VIEW_PROMPT).tagName, "BUTTON");
    assert.equal(f.byNav(REFRESH).tagName, "BUTTON");
    assert.equal(f.byNav(APPROVE).tagName, "BUTTON");
    assert.equal(f.byNav(PROMPTS).tagName, "DIV");

    const status = f.byNav(STATUS);
    assert.equal(status.getAttribute("role"), "status");
    assert.equal(status.getAttribute("aria-live"), "polite");
    assert.equal(status.textContent, "Queue to prepare prompts");

    // Approve is the only control that starts disabled: it is enabled only in ready.
    assert.equal(f.byNav(APPROVE).disabled, true);

    // The pre-existing reference editor and card row are untouched members of the root.
    const root = f.runtime().root;
    assert.ok(root.children.includes(f.runtime().refsSection));
    assert.ok(root.children.includes(f.runtime().cards));
    assert.ok(textOf(f.runtime().enhancementPanel).includes(
        "Enhancement sends the scene brief, your system prompt and the referenced images"
        + " to the configured online model once per new proposal.",
    ));

    // Stable, unique ai-nav ids anywhere in the region.
    const ids = f.allNavIds();
    assert.deepEqual(Array.from(new Set(ids)).sort(), [APPROVE, BRIEF, MODE, PROMPTS, REFRESH, STATUS, VIEW_PROMPT].sort());
    assert.equal(new Set(ids).size, ids.length);
});

test("render repaints the region, so the lifecycle is never dependent on the cards", async () => {
    const f = await fixture();
    assert.equal(f.statusText(), "Queue to prepare prompts");

    f.setEnhancement({ status: "changed", mode: "automatic" });
    f.run("render(node, node.__h3Extender)");
    assert.equal(f.statusText(), "Inputs changed — Queue to prepare");

    f.setEnhancement({ status: "generating" });
    f.run("render(node, node.__h3Extender)");
    assert.equal(f.statusText(), "Generating with the approved prompts…");
});

// ---------------------------------------------------------------- lifecycle paint

test("paintEnhancementRegion alone renders every lifecycle state with render stubbed", async () => {
    const f = await fixture({ enhancementMode: "review_first" });
    f.stubRender();

    const cases = [
        ["idle", "Queue to prepare prompts"],
        ["preparing", "Preparing prompts…"],
        ["ready", READY_TEXT],
        ["generating", "Generating with the approved prompts…"],
        ["done", "Generated with the approved prompts"],
        ["changed", "Inputs changed — Queue to prepare"],
        ["error", "Provider rejected the request (400)."],
    ];
    for (const [status, expected] of cases) {
        f.setEnhancement({
            status,
            identity: status === "ready" ? IDENTITY : "",
            entries: [],
            changeCategories: [],
            message: status === "error" ? "Provider rejected the request (400)." : "",
            applied: status === "done",
            superseded: false,
        });
        f.paint();
        assert.equal(f.statusText(), expected, `status text for ${status}`);
        assert.equal(f.byNav(APPROVE).disabled, status !== "ready", `Approve enablement for ${status}`);
        assert.equal(f.byNav(PROMPTS).style.display, "none", `preview hidden without entries (${status})`);
    }

    // The stale sentence is built from the sanitized change categories.
    f.setEnhancement({
        status: "stale",
        identity: "",
        entries: ENTRIES,
        changeCategories: ["brief"],
        applied: false,
        superseded: true,
    });
    f.paint();
    assert.equal(f.statusText(), STALE_TEXT);
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.notEqual(f.byNav(PROMPTS).style.display, "none");

    // Ready shows the read-only preview and enables Approve.
    f.setEnhancement({
        status: "ready",
        identity: IDENTITY,
        entries: ENTRIES,
        changeCategories: [],
        applied: false,
        superseded: false,
        message: "",
    });
    f.paint();
    assert.equal(f.statusText(), READY_TEXT);
    assert.equal(f.byNav(APPROVE).disabled, false);
    assert.notEqual(f.byNav(PROMPTS).style.display, "none");
    assert.ok(textOf(f.byNav(PROMPTS)).includes(ENTRIES[0].prompt));
});

// ---------------------------------------------------------------- AC5 mode transitions

test("mode transitions follow the native widget and any switch to Off clears the proposal UI", async () => {
    const f = await fixture({ enhancementMode: "review_first" });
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

    // Off clears identity, entries, categories, preview and the approval carrier.
    assert.equal(f.enhancement().identity, "");
    assert.deepEqual(Array.from(f.enhancement().entries), []);
    assert.deepEqual(Array.from(f.enhancement().changeCategories), []);
    assert.equal(f.widget("enhancement_approval").value, "");
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.equal(f.byNav(PROMPTS).style.display, "none");
    assert.equal(f.statusText(), "Queue to prepare prompts");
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

// ---------------------------------------------------------------- ready payload

test("a ready payload shows the proposed prompts read-only and enables Approve", async () => {
    const f = await fixture({ enhancementMode: "review_first" });
    f.stubRender();

    f.complete({
        enhancement_status: "ready",
        enhancement_identity: IDENTITY,
        enhancement_entries: ENTRIES,
    });

    assert.equal(f.statusText(), READY_TEXT);
    assert.equal(f.byNav(APPROVE).disabled, false);
    assert.equal(f.enhancement().identity, IDENTITY);
    assert.deepEqual(Array.from(f.enhancement().entries).map((entry) => entry.clip_id), ["clip_1", "clip_2"]);
    assert.equal(f.byNav(PROMPTS).style.display, "flex");
    const preview = textOf(f.byNav(PROMPTS));
    assert.ok(preview.includes(ENTRIES[0].prompt));
    assert.ok(preview.includes(ENTRIES[1].prompt));
    assert.ok(preview.includes("Opening"));
    // Read-only preview: no editable field exists inside it.
    assert.equal(
        f.allElementsWithin(f.byNav(PROMPTS)).some((element) => ["INPUT", "TEXTAREA", "SELECT"].includes(element.tagName)),
        false,
    );
    // The user's own card prompts are never rewritten by a prepare.
    assert.deepEqual(f.state().clips.map((entry) => entry.prompt), ["clip_1 card prompt", "clip_2 card prompt"]);
    assert.equal(f.findPrompt("clip_1").value, "clip_1 card prompt");
    assert.equal(f.widget("enhancement_approval").value, "");
});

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
        const f = await fixture({ clips: [clip("clip_1", 10), clip("clip_2", 20)], enhancementMode: "review_first" });
        f.stubRender();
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
        // The intent was consumed, and the classification stayed a generation.
        assert.equal(f.enhancement().submission, "");
        assert.equal(f.enhancement().status, "generating");
        assert.equal(f.statusText(), "Generating with the approved prompts…");
        // Seeds advance exactly like an ordinary generation.
        assert.deepEqual(f.state().clips.map((entry) => entry.seed), [11, 21]);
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
        f.stubRender();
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

// ---------------------------------------------------------------- AC4 stale

test("a stale payload supersedes the previous prompts and disables Approve", async () => {
    const f = await fixture({ enhancementMode: "review_first" });
    f.stubRender();
    f.readyPayload();
    assert.equal(f.enhancement().superseded, false);

    const calls = [];
    f.app.queuePrompt = () => {
        calls.push(1);
        return Promise.resolve(true);
    };
    f.complete({
        enhancement_status: "stale",
        enhancement_identity: "",
        enhancement_entries: [],
        enhancement_change_categories: ["brief"],
    });

    assert.equal(f.statusText(), STALE_TEXT);
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.equal(f.enhancement().superseded, true);
    assert.equal(f.enhancement().identity, "");
    // The superseded prompts stay visible for comparison, marked as superseded.
    const preview = textOf(f.byNav(PROMPTS));
    assert.ok(preview.includes("Superseded"));
    assert.ok(preview.includes(ENTRIES[0].prompt));
    assert.equal(calls.length, 0, "a stale payload never queues");
    assert.equal(f.widget("enhancement_approval").value, "");
});

// ---------------------------------------------------------------- changed transitions

test("UI-visible base edits move ready to changed and Refresh needs no queue", async () => {
    // The real render() is kept here: card controls are rebuilt per state, so the
    // handlers under test are the ones the user actually clicks.
    const f = await fixture({ enhancementMode: "review_first" });
    f.readyPayload();
    const calls = [];
    f.app.queuePrompt = () => {
        calls.push(1);
        return Promise.resolve(true);
    };

    // The brief belongs to the base fingerprint.
    const brief = f.byNav(BRIEF);
    brief.value = "A different scene brief";
    brief.dispatch("input");
    assert.equal(f.widget("scene_brief").value, "A different scene brief", "the native widget follows the textarea");
    assert.equal(f.enhancement().status, "changed");
    assert.equal(f.statusText(), "Inputs changed — Queue to prepare");
    assert.equal(f.byNav(APPROVE).disabled, true);
    assert.deepEqual(Array.from(f.enhancement().changeCategories), ["brief"]);

    // Refresh only bumps the revision; it never queues and never calls the provider.
    f.readyPayload();
    const refreshWidget = f.widget("enhancement_refresh");
    const beforeRefresh = refreshWidget.value;
    f.byNav(REFRESH).dispatch("click");
    assert.equal(refreshWidget.value, beforeRefresh + 1);
    assert.equal(f.enhancement().status, "changed");
    assert.deepEqual(Array.from(f.enhancement().changeCategories), ["refresh"]);

    // A card prompt edit is a reference/clip base edit.
    f.readyPayload();
    const prompt = f.findPrompt("clip_1");
    assert.ok(prompt, "the card prompt textarea still exists");
    prompt.value = "A rewritten clip prompt";
    prompt.dispatch("input");
    assert.equal(f.state().clips[0].prompt, "A rewritten clip prompt");
    assert.equal(f.enhancement().status, "changed");

    // A duration edit invalidates the proposal as well.
    f.readyPayload();
    const duration = f.findNumberInput("150");
    assert.ok(duration, "the duration input still exists");
    duration.value = "12";
    duration.dispatch("change");
    assert.equal(f.enhancement().status, "changed");
    assert.equal(calls.length, 0, "no changed transition queues anything");
});

test("a Validated toggle only marks changed when the clip left the covered set", async () => {
    // Un-validating a covered clip keeps the current proposal and identity.
    const coveredFixture = await fixture({
        clips: [clip("clip_1", 10, "increment", true), clip("clip_2", 20, "increment", true)],
        enhancementMode: "review_first",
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

// ---------------------------------------------------------------- Automatic + error

test("the Automatic applied view renders the backend prompts read-only", async () => {
    const f = await fixture({ enhancementMode: "automatic" });
    f.stubRender();

    f.complete({
        enhancement_status: "done",
        enhancement_identity: IDENTITY,
        enhancement_entries: ENTRIES,
        generated: [1],
    });

    assert.equal(f.statusText(), "Generated with the approved prompts");
    assert.equal(f.enhancement().applied, true);
    assert.equal(f.byNav(APPROVE).disabled, true);
    const preview = textOf(f.byNav(PROMPTS));
    assert.ok(preview.includes("Applied"));
    assert.ok(preview.includes(ENTRIES[0].prompt));
    assert.ok(preview.includes(ENTRIES[1].prompt));
    // The applied view never rewrites the user's own card text.
    assert.deepEqual(f.state().clips.map((entry) => entry.prompt), ["clip_1 card prompt", "clip_2 card prompt"]);
    assert.equal(f.findPrompt("clip_1").value, "clip_1 card prompt");
    assert.equal(f.findPrompt("clip_2").value, "clip_2 card prompt");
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
    const f = await fixture({ enhancementMode: "review_first" });
    f.stubRender();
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

// ---------------------------------------------------------------- payload text safety

test("payload text is rendered as text, never as HTML, and long prompts are capped", async () => {
    const f = await fixture({ enhancementMode: "review_first" });
    f.stubRender();

    const markup = "<b>bold</b><img src=x onerror=alert(1)>";
    const longPrompt = "y".repeat(4000);
    f.complete({
        enhancement_status: "ready",
        enhancement_identity: IDENTITY,
        enhancement_entries: [
            { clip_id: "clip_1", label: markup, prompt: markup },
            { clip_id: "clip_2", label: "Long", prompt: longPrompt },
        ],
    });

    const preview = f.byNav(PROMPTS);
    const rendered = textOf(preview);
    assert.ok(rendered.includes(markup), "the untrusted text is preserved literally");
    assert.equal(
        f.allElementsWithin(preview).some((element) => ["B", "IMG", "SCRIPT"].includes(element.tagName)),
        false,
        "no element is created from payload text",
    );
    assert.ok(!rendered.includes(longPrompt), "an over-long prompt is capped");
    assert.ok(rendered.length < longPrompt.length);

    // No HTML sink exists anywhere in the module.
    assert.equal(source.includes("innerHTML"), false);
    assert.equal(/insertAdjacentHTML/.test(source), false);
    assert.equal(/outerHTML\s*=/.test(source), false);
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
    assert.deepEqual(f.state().clips.map((entry) => entry.seed), [11], "one classification advances once");
    assert.equal(f.enhancement().status, "generating");
});
