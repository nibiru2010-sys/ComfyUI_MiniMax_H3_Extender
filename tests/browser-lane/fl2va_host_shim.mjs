// The minimal ComfyUI host shim the real `web/extender.js` needs to run in a plain page.
//
// It is shared by this lane (A6, step 13) and the A3 composition lane (step 16): the lane
// serves this one file at `/scripts/app.js` AND `/scripts/api.js`, which is exactly where
// the product module's own `import` statements resolve to. It is a **shim of the host**,
// never a substitute for the module under test: nothing here fakes a product behaviour.
//
// The host state is installed on a global symbol, so both module instances (the two URLs
// the product imports) observe the SAME `app` and `api` singletons — that is what makes
// the served page load the product's real extension rather than a copy of it.
//
// It is safe to import from Node (no DOM is touched until `bootLane` is called), which is
// what lets step 16 reuse the exports directly.

export const SHIM_VERSION = 1;

const HOST_KEY = Symbol.for("h3.fl2va.hostShim.v1");
const BASE_NODE_KEY = Symbol.for("h3.fl2va.hostShim.nodeProto.v1");

// -------------------------------------------------------------- host objects

function createGraph(host) {
    return {
        _nodes: [],
        links: new Map(),
        setDirtyCanvas() {},
        change() {},
        getNodeById(id) {
            return host.graph._nodes.find((node) => String(node.id) === String(id)) || null;
        },
        graphToPrompt: async () => ({ output: {}, workflow: { nodes: [], links: [] } }),
    };
}

function createApi(host) {
    const listeners = new Map();
    const api = {
        clientId: "h3-lane-client",
        // The product resolves every host route through `api.apiURL`; the stand-in host
        // serves those paths from the same loopback origin.
        apiURL: (route) => String(route ?? ""),
        addEventListener(name, handler) {
            const key = String(name);
            if (!listeners.has(key)) listeners.set(key, new Set());
            listeners.get(key).add(handler);
        },
        removeEventListener(name, handler) {
            listeners.get(String(name))?.delete(handler);
        },
        // The host event channel the product's `setup()` subscribes to. The lane drives
        // real product transitions by dispatching real host events, never by touching the
        // region's internal state.
        emit(name, detail = {}) {
            const key = String(name);
            host.events.push({ name: key, detail });
            for (const handler of listeners.get(key) || []) {
                try {
                    handler({ detail });
                } catch (error) {
                    host.eventErrors.push(`${key}: ${String((error && error.message) || error)}`);
                }
            }
            return host.events.length;
        },
        fetchApi: (url, options) => fetch(url, options),
        // A submission the lane does not make in this step: recorded and resolved so the
        // region's own plumbing sees a host answer, and nothing is sent anywhere.
        queuePrompt: async (number = 0, batch = 1) => {
            host.queuePrompts.push({ number, batch });
            return { ok: true, prompt_id: `lane-prompt-${host.queuePrompts.length}` };
        },
    };
    return api;
}

function createApp(host) {
    const app = {
        extensionManager: undefined,
        graph: createGraph(host),
        js: undefined,
        registerExtension(extension) {
            // Real ComfyUI registers the module's extension object; the lane then calls the
            // same lifecycle hooks the frontend would call.
            host.extensions.push(extension);
            return extension;
        },
        graphToPrompt: async () => ({ output: {}, workflow: { nodes: [], links: [] } }),
        queuePrompt: async (number = 0, batch = 1) => {
            host.queuePrompts.push({ number, batch });
            return { ok: true, prompt_id: `lane-prompt-${host.queuePrompts.length}` };
        },
    };
    return app;
}

export function installComfyHost(scope = globalThis) {
    const existing = scope[HOST_KEY];
    if (existing) return existing;
    const host = {
        shim_version: SHIM_VERSION,
        extensions: [],
        events: [],
        eventErrors: [],
        queuePrompts: [],
        mounted: null,
    };
    host.api = createApi(host);
    host.app = createApp(host);
    scope[HOST_KEY] = host;
    return host;
}

// The two module URLs the product imports resolve to this file; both must expose the same
// singletons, so `app`/`api` come from the one global host record.
const host = installComfyHost();
export const app = host.app;
export const api = host.api;

// ------------------------------------------------------------- node creation

// The base node prototype: only the members the real module calls. No product logic is
// re-implemented here and nothing fakes a control.
function baseNodePrototype(hostRef) {
    if (!hostRef[BASE_NODE_KEY]) {
        hostRef[BASE_NODE_KEY] = {
            addInput(name, type, options = undefined) {
                const input = { name: String(name), type: String(type ?? ""), link: null };
                if (options && typeof options === "object" && options.widget) input.widget = options.widget;
                this.inputs.push(input);
                return input;
            },
            removeInput(name) {
                const index = (this.inputs || []).findIndex((input) => input?.name === String(name));
                if (index < 0) return false;
                this.inputs.splice(index, 1);
                return true;
            },
            getInputLink() {
                return null;
            },
            disconnectInput() {},
            setSize(size) {
                this.size = size;
            },
            configure(info) {
                this._configured = info || null;
            },
            addDOMWidget(name, type, element, options = {}) {
                // The real frontend appends the product's element to the node's DOM widget
                // row and returns a widget record; the region is measured from that position.
                element.style.width = "100%";
                element.style.boxSizing = "border-box";
                const mount = this.__h3Mount || document.body;
                mount.appendChild(element);
                const widget = {
                    name: String(name),
                    type: String(type ?? ""),
                    value: "",
                    element,
                    options,
                    // LiteGraph's DOM widget carries its own y offset inside the node; the
                    // region's syncDomHeight() derives the node height from it. A real host
                    // gives it the offset of the widget row below the native widgets.
                    last_y: 30,
                    computeSize: () => [0, 0],
                    serializeValue: () => "",
                };
                this.widgets.push(widget);
                return widget;
            },
        };
    }
    return hostRef[BASE_NODE_KEY];
}

function widgetListFromTemplate(spec, nodeClass) {
    const widgetInputs = (spec.inputs || []).filter((input) => input && input.widget && input.widget.name);
    const values = Array.isArray(spec.widgets_values) ? spec.widgets_values : [];
    if (!widgetInputs.length) throw new Error(`${nodeClass}: the template serializes no widget inputs`);
    if (values.length < widgetInputs.length) {
        throw new Error(
            `${nodeClass}: the template carries ${values.length} widget values for ${widgetInputs.length} declared widgets`,
        );
    }
    return widgetInputs.map((input, index) => ({
        name: input.widget.name,
        // JSON already carries the authored type for every declared widget.
        value: values[index],
        type: input.type,
        callback: () => {},
        hidden: false,
        _template_input: input.name,
    }));
}

// Build the fake node from the shipped template exactly the way the frontend would: the
// declared inputs own their order, the widget values map positionally onto the widget
// inputs, and the one trailing value belongs to the DOM widget the region appends.
export function createNodeFromTemplate(template, { nodeClass, mount, id } = {}) {
    const spec = (template.nodes || []).find((node) => node && node.type === nodeClass);
    if (!spec) throw new Error(`the template carries no ${nodeClass} node`);
    const proto = Object.create(baseNodePrototype(host));
    const node = Object.create(proto);
    node.type = nodeClass;
    node.comfyClass = nodeClass;
    node.id = id ?? spec.id ?? 1;
    node.title = (spec.properties && spec.properties.node_title) || nodeClass;
    node.size = Array.isArray(spec.size) ? [...spec.size] : [1320, 1400];
    node.pos = Array.isArray(spec.pos) ? [...spec.pos] : [0, 0];
    node.properties = JSON.parse(JSON.stringify(spec.properties || {}));
    node.widgets = widgetListFromTemplate(spec, nodeClass);
    node.inputs = (spec.inputs || []).map((input) => ({
        name: input.name,
        type: input.type,
        link: input.link ?? null,
        ...(input.widget ? { widget: { ...input.widget } } : {}),
        ...(input.shape !== undefined ? { shape: input.shape } : {}),
    }));
    node.outputs = (spec.outputs || []).map((output) => ({ name: output.name, type: output.type, links: output.links ?? null }));
    node.parentNode = null;
    node.graph = host.app.graph;
    node.__h3Mount = mount || document.body;
    node.widgets_values = Array.isArray(spec.widgets_values) ? [...spec.widgets_values] : [];
    node.has_errors = false;
    return node;
}

// ------------------------------------------------------------- the lifecycle

// Runs the real frontend lifecycle the module's `app.registerExtension({...})` expects:
// setup() once, then the node-definition hook, then node creation, then the graph-load
// hooks — so the region is built by the product's own code paths.
export async function bootLane({ templateUrl, mountId = "lane-widgets", nodeClass = "MiniMaxH3Extender" } = {}) {
    const response = await fetch(templateUrl, { cache: "no-store" });
    if (!response.ok) throw new Error(`template fetch failed: ${response.status} for ${templateUrl}`);
    const template = await response.json();
    const mount = document.getElementById(mountId) || document.body;
    host.mounted = mount;
    mount.replaceChildren();

    const node = createNodeFromTemplate(template, { nodeClass, mount });
    host.app.graph._nodes.push(node);

    for (const extension of host.extensions) {
        if (typeof extension.setup === "function") extension.setup();
    }
    const nodeType = { prototype: Object.getPrototypeOf(node) };
    for (const extension of host.extensions) {
        if (typeof extension.beforeRegisterNodeDef === "function") {
            await extension.beforeRegisterNodeDef(nodeType, { name: nodeClass, input: undefined });
        }
    }
    if (typeof node.onNodeCreated === "function") node.onNodeCreated();
    for (const extension of host.extensions) {
        if (typeof extension.loadedGraphNode === "function") extension.loadedGraphNode(node);
    }
    for (const extension of host.extensions) {
        if (typeof extension.afterConfigureGraph === "function") await extension.afterConfigureGraph();
    }
    // Let the product's own double-rAF finalize pass run before the lane measures.
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));

    const runtime = node.__h3Extender || null;
    const summary = {
        node_id: node.id,
        node_class: node.comfyClass,
        widgets: node.widgets.map((widget) => widget.name),
        clip_ids: (runtime?.state?.clips || []).map((clip) => String(clip.id)),
        generation_mode: runtime?.state?.generation_mode ?? null,
        enhancement_mode: runtime?.enhancement?.mode ?? null,
        plan_state: runtime?.enhancement?.planState ?? null,
        nav_elements: mount.querySelectorAll("[data-ai-nav]").length,
    };
    return {
        ready: Boolean(runtime),
        node,
        runtime: () => node.__h3Extender?.enhancement || null,
        dispatch: (name, detail) => host.api.emit(name, detail),
        summary,
        host,
    };
}

export default { installComfyHost, app, api, bootLane, createNodeFromTemplate, SHIM_VERSION };
