import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const TARGET = "MiniMaxH3Extender";
const FINAL_TARGET = "MiniMaxH3MotionContextDiskFinalDecode";
const PROGRESS_EVENT = "h3_extender_progress";
const PROMPT_PACK_EVENT = "h3_extender_prompt_pack_import";
const REF_PACK_EVENT = "h3_extender_ref_pack_import";
const CARD_WIDTH = 318;
const UI_MIN_HEIGHT = 650;
const NODES2_MIN_HEIGHT = 700;
// Keep a real visual gap between the native Nodes 2.0 widgets and the CLIP
// panel. This is internal padding only: we deliberately do NOT rewrite Vue
// grid tracks or absolutely position the DOM widget.
const NODES2_TOP_GAP = 28;
const NODE_MIN_WIDTH = 520;
const BOTTOM_PAD = 16;
// Leave an empty gutter under each card so an overlay horizontal scrollbar
// never covers the Validated/footer row.
const CARD_SCROLLBAR_SPACE = 24;
// The general settings row hosts the shared scene brief and the workflow-scoped bulk
// seed toggle above the card row. Its flow height is reserved so the reference strip
// and the card row are never clipped when the region grows.
const GENERAL_SETTINGS_HEIGHT = 112;
// The per-card proposal review block (state label, full-text review area and the two
// explicit actions) adds this much fixed flow height to every card.
const CARD_ENHANCEMENT_REVIEW_HEIGHT = 138;
// Cards keep the same compact structure in both modes. FL2VA keyframes live
// in the shared media strip above the cards; FL2VA also exposes one compact
// per-card dynamic image guides with exact frame indices.
const CARD_MIN_HEIGHT_REF2VA = 455;
const CARD_MIN_HEIGHT_FL2VA = 560;
const REF_SLOT_WIDTH = 96;
const FL2VA_FRAME_SLOT_WIDTH = 145;
const REF_THUMB_HEIGHT = 96;
// Reserve the scrollbar inside the existing reference section only.
// Do not grow the DOM widget or alter card sizing/layout for this.
const REF_SCROLLBAR_SPACE = 14;
const REF_SECTION_HEIGHT = 160;
const MAX_IMAGE_REFS = 9;
const MAX_MIXED_REFS = 12;
const MAX_FL2VA_GUIDES = 3;
const MAX_RESOLUTION = 4096;
const DEFAULT_MEGAPIXELS = 0.40;

// Nodes 2.0 lifecycle guard. Workflow loading is bracketed by the official
// beforeConfigureGraph/afterConfigureGraph extension hooks; while this flag is
// set, custom DOM code may render but must not publish graph mutations or
// restore cache state from temporary schema defaults.
let h3GraphConfiguring = false;

function isH3GraphConfiguring() {
    return h3GraphConfiguring;
}

function maxSelectedLoraRows(state) {
    let maxRows = 0;
    for (const clip of state?.clips || []) {
        const rows = Array.isArray(clip?.loras)
            ? clip.loras.filter((cfg) => String(cfg?.name || "").trim()).length
            : (String(clip?.lora?.name || "").trim() ? 1 : 0);
        maxRows = Math.max(maxRows, rows);
    }
    return maxRows;
}

function cardMinHeightForState(state) {
    const fl2va = String(state?.generation_mode || "ref2va") === "fl2va";
    const base = fl2va ? CARD_MIN_HEIGHT_FL2VA : CARD_MIN_HEIGHT_REF2VA;
    // One empty Add-LoRA selector is already included in the base height.
    // Each selected LoRA adds one full row above it. The in-card proposal review
    // block is part of every card now, so it is reserved here too.
    return base + CARD_ENHANCEMENT_REVIEW_HEIGHT + maxSelectedLoraRows(state) * 46;
}

// The measured general row can be slightly taller than its reserved minimum when the
// mode guidance is visible; subtract the real height so the card row is never clipped.
function generalSettingsHeight(runtime) {
    const measured = Number(runtime?.generalSettings?.offsetHeight);
    return Number.isFinite(measured) && measured > 0 ? measured : GENERAL_SETTINGS_HEIGHT;
}

function uiMinHeightForState(state) {
    // Both modes own the same media strip above the cards: Ref2VA shows the
    // nine internal references, FL2VA shows each plan's First/Last frames.
    // Keeping one fixed strip height also prevents mode switches from pulling
    // the DOM widget upward into the native widgets in Nodes 2.0.
    const refineExtra = state?.refine_enabled ? 66 : 0;
    // The general settings row (shared brief + bulk seed toggle) is always mounted, so
    // its flow height is reserved here exactly like the collapsed enhancement strip.
    const generalExtra = GENERAL_SETTINGS_HEIGHT;
    // The prompt-enhancement strip is always mounted (collapsed to its summary), so
    // its flow height is reserved here; render()/syncDomHeight() take it back from the
    // card row. The card row keeps its behaviour, but at an unchanged node height it
    // is this much shorter.
    const enhancementExtra = ENHANCEMENT_PANEL_HEIGHT;
    return Math.max(
        UI_MIN_HEIGHT,
        55 + generalExtra + refineExtra + enhancementExtra + REF_SECTION_HEIGHT + cardMinHeightForState(state) + CARD_SCROLLBAR_SPACE,
    );
}

function nodes2MinHeightForState(state) {
    return Math.max(NODES2_MIN_HEIGHT, uiMinHeightForState(state) + NODES2_TOP_GAP);
}

const PROJECT_WIDGETS = [
    "run_mode",
    "width",
    "height",
    "ref_image_size",
    "steps",
    "sampler_name",
    "scheduler",
    "denoise",
    "context_length",
    "audio_context_length",
    "clips_json",
    "resolution_mode",
    "megapixels",
    "refs_json",
    "generation_mode",
    "motion_context",
    "refine_enabled",
    "refine_scale",
    "refine_steps",
    "refine_denoise",
];

const FINAL_PROJECT_WIDGETS = [
    "filename_prefix",
    "output_directory",
    "codec",
    "crf",
    "preset",
    "audio_bitrate",
    "auto_save_project",
    "save_individual_clips",
    "relayvsr_x2",
    "relayvsr_detail",
];

function boolValue(value, defaultValue = true) {
    if (value === undefined || value === null || value === "") return Boolean(defaultValue);
    if (value === false || value === 0) return false;
    const text = String(value).trim().toLowerCase();
    if (["false", "0", "off", "no"].includes(text)) return false;
    if (["true", "1", "on", "yes"].includes(text)) return true;
    return Boolean(value);
}

function refineSettingsOpenFromNode(node) {
    return boolValue(node?.properties?.h3_refine_settings_open, false);
}

function persistRefineSettingsOpen(node, runtime, open) {
    const next = Boolean(open);
    if (runtime) runtime.refineSettingsOpen = next;
    if (!node.properties || typeof node.properties !== "object") node.properties = {};
    node.properties.h3_refine_settings_open = next;
    notifyWorkflowChanged(node, runtime);
    captureNativeWorkflowState(node, runtime);
}

function ref2vaIndependentMode(state) {
    return String(state?.generation_mode || "ref2va") === "ref2va" && state?.motion_context === false;
}

function randomAccessMode(state) {
    return String(state?.generation_mode || "ref2va") === "fl2va" || ref2vaIndependentMode(state);
}

function clipHasPhysicalCache(runtime, clip, index) {
    if (randomAccessMode(runtime?.state)) {
        return runtime?.cachedClipIds?.has(String(clip?.id || "")) || false;
    }
    return Number(index) >= 0 && Number(index) < Number(runtime?.cachedCount || 0);
}

function validationStateKey(modeOrState = "ref2va", motionContext = null) {
    const stateLike = modeOrState && typeof modeOrState === "object" ? modeOrState : null;
    const mode = String(stateLike?.generation_mode ?? modeOrState ?? "ref2va") === "fl2va" ? "fl2va" : "ref2va";
    if (mode === "fl2va") return "fl2va";
    const motion = stateLike ? stateLike.motion_context !== false : boolValue(motionContext, true);
    return motion ? "ref2va_motion" : "ref2va_independent";
}

// Validation and reference semantics are user-controlled. The Extender never
// associates Ref N with Clip N and never decides which clip a reference edit
// invalidates. Existing validation flags stay exactly as the user left them.
// The one unavoidable global exception is RESOLUTION: cached latents cannot be
// reused at another geometry, so an effective width/height change immediately
// clears validation for the whole chain.


function emptyRefsState() {
    return { version: 2, refs: Array(MAX_IMAGE_REFS).fill(null) };
}

function normalizeRefDescriptor(value) {
    if (!value || typeof value !== "object") return null;
    const id = String(value.id || value.ref_id || "").toLowerCase();
    if (!/^[0-9a-f]{64}$/.test(id)) return null;
    const sourceCandidate = String(value.source_id || value.original_id || id).toLowerCase();
    const source_id = /^[0-9a-f]{64}$/.test(sourceCandidate) ? sourceCandidate : id;
    const adjustment = (name) => {
        const n = Number(value[name] ?? 100);
        return Number.isFinite(n) ? Math.min(200, Math.max(0, n)) : 100;
    };
    const descriptor = {
        id,
        source_id,
        original_name: String(value.original_name || value.name || "reference.png"),
        width: Math.max(0, Number(value.width || 0)),
        height: Math.max(0, Number(value.height || 0)),
        size_bytes: Math.max(0, Number(value.size_bytes || 0)),
        saturation: adjustment("saturation"),
        contrast: adjustment("contrast"),
        brightness: adjustment("brightness"),
    };
    const externalSignature = String(value.external_signature || "").toLowerCase();
    if (/^[0-9a-f]{64}$/.test(externalSignature)) {
        descriptor.external_signature = externalSignature;
    }
    return descriptor;
}

function normalizeMediaDescriptor(value, expectedKind = "") {
    if (!value || typeof value !== "object") return null;
    const id = String(value.id || value.media_id || "").toLowerCase();
    if (!/^[0-9a-f]{64}$/.test(id)) return null;
    const kind = String(expectedKind || value.kind || "").toLowerCase();
    if (!["video", "audio"].includes(kind)) return null;
    return {
        id,
        kind,
        original_name: String(value.original_name || value.name || `local_ref.${kind}`),
        size_bytes: Math.max(0, Number(value.size_bytes || 0)),
        duration: Math.max(0, Number(value.duration || 0)),
        width: Math.max(0, Number(value.width || 0)),
        height: Math.max(0, Number(value.height || 0)),
        fps: Math.max(0, Number(value.fps || 0)),
        frame_count: Math.max(0, Math.trunc(Number(value.frame_count || 0))),
        has_audio: Boolean(value.has_audio),
        video_codec: String(value.video_codec || ""),
        audio_codec: String(value.audio_codec || ""),
    };
}

function continueVideoDescriptor(state) {
    return normalizeMediaDescriptor(state?.continue_existing_video, "video");
}

function activeContinueVideoDescriptor(runtime) {
    return normalizeMediaDescriptor(runtime?.continueVideoPreviewMeta, "video")
        || continueVideoDescriptor(runtime?.state);
}

function applyExecutedContinueVideoDescriptor(runtime, info) {
    if (!runtime?.state || !info || typeof info !== "object") return null;
    const source = normalizeMediaDescriptor(info.continue_existing_video, "video")
        || normalizeMediaDescriptor(info.source_video_normalized, "video");
    if (!source) return null;
    runtime.state.continue_existing_video = source;
    runtime.continueVideoPreviewMeta = source;
    runtime.continueVideoWorkingMeta = normalizeMediaDescriptor(info.source_video_normalized, "video");
    if (info.continue_video_resize && typeof info.continue_video_resize === "object") {
        runtime.state.continue_video_resize = normalizedContinueVideoResize(info.continue_video_resize);
    }
    return source;
}

function localMediaPreviewUrl(value) {
    const media = normalizeMediaDescriptor(value);
    if (!media) return "";
    const base = api.apiURL(`/h3_extender/local_media/${media.id}`);
    const params = new URLSearchParams();
    params.set("kind", media.kind);
    // The original name is never displayed in the UI; it is used only so the
    // backend can return the correct MIME type for the browser player.
    if (media.original_name) params.set("name", media.original_name);
    return `${base}?${params.toString()}`;
}

function emptyLocalRefs() {
    return { version: 1, images: [], videos: [], audios: [] };
}

function normalizeLocalRefs(value) {
    const raw = value && typeof value === "object" ? value : {};
    const out = emptyLocalRefs();
    const normalizeRows = (key, limit, kind = "") => {
        const seen = new Set();
        const rows = Array.isArray(raw[key]) ? raw[key] : [];
        for (const item of rows.slice(0, limit)) {
            const slot = Math.trunc(Number(item?.slot || 0));
            if (!(slot >= 1 && slot <= limit) || seen.has(slot)) continue;
            if (key === "images") {
                const ref = normalizeRefDescriptor(item?.ref || item?.image);
                if (!ref) continue;
                out.images.push({ slot, ref });
            } else {
                const media = normalizeMediaDescriptor(item?.media || item, kind);
                if (!media) continue;
                out[key].push({ slot, media });
            }
            seen.add(slot);
        }
        out[key].sort((a, b) => a.slot - b.slot);
    };
    normalizeRows("images", MAX_IMAGE_REFS);
    normalizeRows("videos", MAX_VIDEO_REFS, "video");
    normalizeRows("audios", MAX_STANDALONE_AUDIO_REFS, "audio");
    return out;
}

function localRefCount(clip) {
    const local = normalizeLocalRefs(clip?.local_refs);
    return local.images.length + local.videos.length + local.audios.length;
}

function normalizeRefsArray(values) {
    // Ref slots are stable logical identities. Never compact holes: moving Ref 3
    // into Ref 2 would silently break prompts that intentionally use <Picture 3>.
    const refs = Array(MAX_IMAGE_REFS).fill(null);
    const source = Array.isArray(values) ? values : [];
    for (let i = 0; i < Math.min(MAX_IMAGE_REFS, source.length); i++) {
        refs[i] = normalizeRefDescriptor(source[i]);
    }
    return refs;
}

function parseRefsState(raw) {
    try {
        const parsed = typeof raw === "string" ? JSON.parse(raw || "{}") : raw;
        const refs = Array.isArray(parsed) ? parsed : parsed?.refs;
        return { version: 2, refs: normalizeRefsArray(Array.isArray(refs) ? refs : []) };
    } catch (_) {
        return emptyRefsState();
    }
}

function serializeRefsState(state) {
    return JSON.stringify({ version: 2, refs: normalizeRefsArray(state?.refs || []) });
}

function refCount(runtime) {
    return (runtime?.refsState?.refs || []).filter(Boolean).length;
}

function refImageUrl(ref) {
    if (!ref?.id) return "";
    return api.apiURL("/h3_extender/ref/image?id=" + encodeURIComponent(String(ref.id)));
}

function sameRefContent(a, b) {
    return String(a?.id || "") === String(b?.id || "");
}

function removeLegacyImageRefInputs(node) {
    if (!node?.inputs) return false;
    let removed = false;
    for (let index = node.inputs.length - 1; index >= 0; index--) {
        const name = String(node.inputs[index]?.name || "");
        if (/^ref_[1-9]$/.test(name)) {
            try {
                node.removeInput(index);
                removed = true;
            } catch (_) {}
        }
    }
    if (removed) node.graph?.setDirtyCanvas(true, true);
    return removed;
}


const MAX_VIDEO_REFS = 3;
const MAX_STANDALONE_AUDIO_REFS = 3;
const REF_VIDEO_RE = /^ref_video_([1-3])$/;
const REF_VIDEO_AUDIO_RE = /^ref_video_audio_([1-3])$/;
const REF_VIDEO_FPS_RE = /^ref_video_fps_([1-3])$/;
const REF_AUDIO_RE = /^ref_audio_([1-3])$/;

function inputConnected(input) {
    return input?.link !== null && input?.link !== undefined;
}

function findInputEntry(node, name) {
    const inputs = node?.inputs || [];
    for (let slot = 0; slot < inputs.length; slot++) {
        if (String(inputs[slot]?.name || "") === String(name)) {
            return { input: inputs[slot], slot };
        }
    }
    return null;
}

function projectContinueVideoDescriptor(projectPayload) {
    const extender = projectPayload?.extender || {};
    const settings = extender?.settings || {};
    const raw = String(extender?.clips_json || settings?.clips_json || "");
    if (!raw.trim()) return null;
    return continueVideoDescriptor(parseState(raw));
}

function disconnectContinueVideoForProjectLoad(node, runtime) {
    const entry = findInputEntry(node, "continue_existing_video");
    if (!entry || !inputConnected(entry.input)) return false;

    // A portable project's embedded Clip 0 is authoritative. Detach any old
    // workflow VIDEO cable before hydrating the imported state so the next
    // Queue cannot silently replace the restored source with the previously
    // connected Load Video. Suppress the ordinary disconnect invalidation: the
    // backend has just installed the imported project's cache and Clip 0.
    runtime.suppressContinueVideoDisconnectClear = true;
    runtime.continueVideoProbeEpoch = Number(runtime.continueVideoProbeEpoch || 0) + 1;
    runtime.continueVideoProbeBusy = false;
    runtime.continueVideoProbeKey = "";

    let disconnected = false;
    try {
        if (typeof node.disconnectInput === "function") {
            node.disconnectInput(entry.slot);
            disconnected = !inputConnected(entry.input);
        }
        if (!disconnected && typeof node.graph?.removeLink === "function") {
            const linkId = entry.input?.link;
            if (linkId !== null && linkId !== undefined) node.graph.removeLink(linkId);
            disconnected = !inputConnected(entry.input);
        }
    } catch (error) {
        console.warn("[MiniMax H3 Extender] Failed to detach continue_existing_video while loading project", error);
    }

    if (!disconnected) {
        runtime.suppressContinueVideoDisconnectClear = false;
        return false;
    }

    runtime.continueVideoSocketConnected = false;
    // onConnectionsChange defers refreshContinueVideoSocketState() with a zero
    // timeout. Keep the guard alive long enough for that callback, but never let
    // a missed callback suppress a later real user disconnect.
    setTimeout(() => {
        runtime.suppressContinueVideoDisconnectClear = false;
    }, 100);
    return true;
}

function addDynamicRefInput(node, name, type, tooltip = "") {
    if (!node || findInputEntry(node, name)) return false;
    try {
        const input = node.addInput(name, type, tooltip ? { tooltip } : undefined);
        // LiteGraph versions differ on whether addInput returns the slot object.
        // If it does, keep the tooltip there too; otherwise the socket still works.
        if (input && tooltip && !input.tooltip) input.tooltip = tooltip;
        return true;
    } catch (_) {
        return false;
    }
}

function removeDynamicRefInput(node, name, linkSnapshot = null) {
    const entry = findInputEntry(node, name);
    if (!entry || inputConnectedDuringSync(linkSnapshot, entry.input)) return false;
    try {
        node.removeInput(entry.slot);
        return true;
    } catch (_) {
        return false;
    }
}

function globalReferenceOccupancy(node, runtime) {
    const pictures = new Set();
    const videos = new Set();
    const audios = new Set();
    (runtime?.refsState?.refs || []).forEach((ref, index) => {
        if (ref) pictures.add(index + 1);
    });
    for (let slot = 1; slot <= MAX_VIDEO_REFS; slot++) {
        if (
            inputConnected(findInputEntry(node, `ref_video_${slot}`)?.input)
            || inputConnected(findInputEntry(node, `ref_video_fps_${slot}`)?.input)
            || inputConnected(findInputEntry(node, `ref_video_audio_${slot}`)?.input)
        ) videos.add(slot);
    }
    let numberedAudioConnected = false;
    for (let slot = 1; slot <= MAX_STANDALONE_AUDIO_REFS; slot++) {
        if (inputConnected(findInputEntry(node, `ref_audio_${slot}`)?.input)) {
            audios.add(slot);
            numberedAudioConnected = true;
        }
    }
    if (!numberedAudioConnected && inputConnected(findInputEntry(node, "ref_audio")?.input)) {
        audios.add(1);
    }
    return { pictures, videos, audios };
}

function usedLocalSlots(clip, kind) {
    const local = normalizeLocalRefs(clip?.local_refs);
    const key = kind === "picture" ? "images" : (kind === "video" ? "videos" : "audios");
    return new Set((local[key] || []).map((item) => Number(item.slot)));
}

function localSlotReservations(runtime, kind) {
    // Local slot numbers are clip-local identities, so different clips may reuse
    // the same logical number. A GLOBAL slot, however, must stay unavailable as
    // long as at least one clip owns that number locally; otherwise adding a new
    // global later would silently collide with an existing clip-local tag.
    const reserved = new Set();
    for (const clip of runtime?.state?.clips || []) {
        for (const slot of usedLocalSlots(clip, kind)) reserved.add(Number(slot));
    }
    return reserved;
}

function firstFreeLocalSlot(node, runtime, clip, kind) {
    const occupied = globalReferenceOccupancy(node, runtime);
    const globalSet = kind === "picture" ? occupied.pictures : (kind === "video" ? occupied.videos : occupied.audios);
    const localSet = usedLocalSlots(clip, kind);
    const limit = kind === "picture" ? MAX_IMAGE_REFS : (kind === "video" ? MAX_VIDEO_REFS : MAX_STANDALONE_AUDIO_REFS);
    for (let slot = 1; slot <= limit; slot++) {
        if (!globalSet.has(slot) && !localSet.has(slot)) return slot;
    }
    return null;
}

function localRefsConflictSummary(node, runtime, clip) {
    const occupied = globalReferenceOccupancy(node, runtime);
    const local = normalizeLocalRefs(clip?.local_refs);
    const conflicts = [];
    for (const item of local.images) if (occupied.pictures.has(item.slot)) conflicts.push(`Picture ${item.slot}`);
    for (const item of local.videos) if (occupied.videos.has(item.slot)) conflicts.push(`Video ${item.slot}`);
    for (const item of local.audios) if (occupied.audios.has(item.slot)) conflicts.push(`Audio ${item.slot}`);
    return conflicts;
}

async function persistLocalRefInvalidation(node, runtime, clipIndex, validatedState = false) {
    const index = Number(clipIndex);
    if (!Number.isInteger(index) || index < 0) return false;
    const generationMode = String(runtime?.state?.generation_mode || "ref2va") === "fl2va" ? "fl2va" : "ref2va";
    const fl2vaDependentClipIds = (generationMode === "fl2va" && !Boolean(validatedState))
        ? fl2vaPreviousDependentIndices(runtime?.state, index)
            .map((depIndex) => String(runtime?.state?.clips?.[depIndex]?.id || ""))
            .filter(Boolean)
        : [];
    try {
        const response = await fetch(api.apiURL("/h3_extender/local_ref_invalidate"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                owner_id: String(node?.id ?? ""),
                generation_mode: generationMode,
                motion_context: runtime?.state?.motion_context !== false,
                clip_index: index,
                clip_id: String(runtime?.state?.clips?.[index]?.id || ""),
                validated: Boolean(validatedState),
                dependent_clip_ids: fl2vaDependentClipIds,
            }),
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok) {
            throw new Error(payload?.error || `Local reference invalidation failed (${response.status}).`);
        }
        return true;
    } catch (error) {
        runtime.statusText = `Local reference invalidation failed: ${String(error?.message || error)}`;
        alert(runtime.statusText);
        return false;
    }
}

async function prepareLocalRefMutation(node, runtime, clipIndex) {
    const index = Number(clipIndex);
    if (!Number.isInteger(index) || index < 0) return false;
    const clip = runtime?.state?.clips?.[index];
    const isComputed = randomAccessMode(runtime?.state)
        ? runtime?.computedClipIds?.has(String(clip?.id || ""))
        : runtime?.computedIndices?.has(index);
    if (isComputed) {
        const ok = await discardComputedClip(node, runtime, index);
        if (!ok) return false;
    }
    if (randomAccessMode(runtime?.state)) {
        const wasValidated = Boolean(clip?.validated);
        if (clip) clip.validated = false;
        runtime?.validatedClipIds?.delete(String(clip?.id || ""));
        if (wasValidated) runtime.validatedCount = Math.max(0, Number(runtime?.validatedCount || 0) - 1);
    } else {
        invalidateFrom(runtime.state, index);
    }
    // A local reference edit is a base-fingerprint change for prompt enhancement.
    markEnhancementChanged(runtime, "clips/references");

    // A future Ref2VA Motion-Context card may legitimately have local refs
    // before it has ever been generated. In that case there is no disk segment
    // to invalidate, so do not send an out-of-range clip_index to the manifest
    // route. The new local ref will simply be part of that clip's first render.
    if (!clipHasPhysicalCache(runtime, clip, index)) return true;

    if (!(await persistLocalRefInvalidation(node, runtime, index))) return false;
    return true;
}

function graphLinkById(graph, linkId) {
    if (!graph || linkId === null || linkId === undefined) return null;
    try {
        if (graph.links instanceof Map) return graph.links.get(linkId) || null;
        if (graph.links && graph.links[linkId] !== undefined) return graph.links[linkId];
        if (graph._links instanceof Map) return graph._links.get(linkId) || null;
        if (graph._links && graph._links[linkId] !== undefined) return graph._links[linkId];
    } catch (_) {}
    return null;
}

function graphIncomingLinksBySlot(node) {
    const result = new Map();
    const graph = node?.graph;
    if (!graph || node?.id === null || node?.id === undefined) return result;
    const seen = new Set();
    const collect = (store) => {
        if (!store) return;
        let values = [];
        try {
            if (store instanceof Map) values = Array.from(store.values());
            else if (Array.isArray(store)) values = store;
            else if (typeof store === "object") values = Object.values(store);
        } catch (_) {
            return;
        }
        for (const link of values) {
            if (!link || seen.has(link)) continue;
            seen.add(link);
            if (String(link.target_id) !== String(node.id)) continue;
            const slot = Number(link.target_slot);
            if (Number.isInteger(slot)) result.set(slot, link);
        }
    };
    collect(graph.links);
    collect(graph._links);
    return result;
}

function inputLinkAtSlot(node, slot, graphLinksBySlot = null) {
    if (!node || !Number.isInteger(Number(slot))) return null;
    const index = Number(slot);

    // Prefer ComfyUI/LiteGraph's slot API while the original socket order is
    // still intact. Some frontends expose input.link only as a view derived from
    // the input's current numeric position, so reading it after a reorder is too
    // late to identify the cable that belonged to the socket.
    if (typeof node.getInputLink === "function") {
        try {
            const resolved = node.getInputLink(index);
            const link = (resolved && typeof resolved === "object")
                ? resolved
                : graphLinkById(node.graph, resolved);
            if (link && String(link.target_id) === String(node.id)) return link;
        } catch (_) {}
    }

    const bySlot = graphLinksBySlot || graphIncomingLinksBySlot(node);
    const stored = bySlot.get(index) || null;
    if (stored && String(stored.target_id) === String(node.id)) return stored;

    // Very old LiteGraph fallback where each input owns a concrete link id.
    const input = node.inputs?.[index];
    const legacy = graphLinkById(node.graph, input?.link);
    if (legacy && String(legacy.target_id) === String(node.id)) return legacy;
    return null;
}

function snapshotIncomingInputLinks(node) {
    const records = [];
    const connectedInputs = new Set();
    if (!node?.inputs?.length) return { records, connectedInputs };

    const graphLinksBySlot = graphIncomingLinksBySlot(node);
    const seenLinks = new Set();
    for (let slot = 0; slot < node.inputs.length; slot++) {
        const input = node.inputs[slot];
        const link = inputLinkAtSlot(node, slot, graphLinksBySlot);
        if (!link || seenLinks.has(link)) continue;
        seenLinks.add(link);
        connectedInputs.add(input);
        records.push({
            input,
            name: String(input?.name || ""),
            link,
            originalSlot: slot,
        });
    }
    return { records, connectedInputs };
}

function inputConnectedDuringSync(snapshot, input) {
    return Boolean(snapshot?.connectedInputs?.has(input) || inputConnected(input));
}

function restoreIncomingInputLinks(node, snapshot) {
    if (!node?.inputs?.length || !snapshot?.records?.length) return;

    const slotByInput = new Map();
    const slotByName = new Map();
    node.inputs.forEach((input, slot) => {
        slotByInput.set(input, slot);
        const name = String(input?.name || "");
        if (name && !slotByName.has(name)) slotByName.set(name, slot);
    });

    const moves = [];
    for (const record of snapshot.records) {
        const slot = slotByInput.has(record.input)
            ? slotByInput.get(record.input)
            : slotByName.get(record.name);
        if (!Number.isInteger(slot)) continue;
        const link = record.link;
        if (!link || String(link.target_id) !== String(node.id)) continue;
        if (Number(link.target_slot) !== slot) moves.push({ link, slot, name: record.name });
    }
    if (!moves.length) return;

    // Temporarily vacate every moving destination before placing the links on
    // their final sockets. This avoids slot collisions when two connected inputs
    // exchange positions in frontends that validate target-slot ownership.
    const incoming = graphIncomingLinksBySlot(node);
    let highestSlot = node.inputs.length;
    for (const slot of incoming.keys()) highestSlot = Math.max(highestSlot, Number(slot) || 0);
    for (const { link } of moves) highestSlot = Math.max(highestSlot, Number(link.target_slot) || 0);
    const parkBase = highestSlot + node.inputs.length + 1024;

    try {
        moves.forEach(({ link }, index) => {
            link.target_slot = parkBase + index;
        });
        for (const { link, slot } of moves) link.target_slot = slot;
    } catch (error) {
        // Legacy LiteGraph uses plain numeric target_slot values; newer stores may
        // expose validating setters. Always make one best-effort final placement
        // before reporting the failure so a temporary parking slot cannot persist.
        for (const { link, slot } of moves) {
            try { link.target_slot = slot; } catch (_) {}
        }
        console.warn("[MiniMax H3 Extender] Failed to fully restore input links after socket reorder", error);
    }

    for (const { link, slot, name } of moves) {
        if (Number(link.target_slot) !== slot) {
            console.warn(
                `[MiniMax H3 Extender] Input link restore mismatch for ${name || `slot ${slot}`}: expected ${slot}, got ${String(link.target_slot)}`
            );
        }
    }
}

function normalizeDynamicReferenceInputOrder(node, linkSnapshot = null) {
    // addInput() always appends sockets, so an autogrown ref_audio_3 could end up
    // below the already-visible video sockets. Rebuild only the visual socket
    // order after each sync while preserving the exact input objects and cables.
    // Desired order:
    //   static model inputs (except trailing sigmas)
    //   ref_audio_1..3
    //   ref_video_1 / fps_1 / video_audio_1
    //   ref_video_2 / fps_2 / video_audio_2
    //   ref_video_3 / fps_3 / video_audio_3
    //   ref_pack / prompt_pack
    //   sigmas
    //   continue_existing_video (v2.9.0 append-only socket; always last)
    if (!node?.inputs?.length) return false;

    const packOrder = ["ref_pack", "prompt_pack"];
    const trailingOrder = ["sigmas", "continue_existing_video"];
    const dynamicNames = new Set([...packOrder, ...trailingOrder]);
    for (let i = 1; i <= MAX_STANDALONE_AUDIO_REFS; i++) {
        dynamicNames.add(`ref_audio_${i}`);
    }
    for (let i = 1; i <= MAX_VIDEO_REFS; i++) {
        dynamicNames.add(`ref_video_${i}`);
        dynamicNames.add(`ref_video_fps_${i}`);
        dynamicNames.add(`ref_video_audio_${i}`);
    }

    const byName = new Map();
    const staticInputs = [];
    for (const input of node.inputs) {
        const name = String(input?.name || "");
        if (dynamicNames.has(name)) byName.set(name, input);
        else staticInputs.push(input);
    }

    const desired = [...staticInputs];
    for (let i = 1; i <= MAX_STANDALONE_AUDIO_REFS; i++) {
        const input = byName.get(`ref_audio_${i}`);
        if (input) desired.push(input);
    }
    for (let i = 1; i <= MAX_VIDEO_REFS; i++) {
        for (const name of [
            `ref_video_${i}`,
            `ref_video_fps_${i}`,
            `ref_video_audio_${i}`,
        ]) {
            const input = byName.get(name);
            if (input) desired.push(input);
        }
    }
    for (const name of packOrder) {
        const input = byName.get(name);
        if (input) desired.push(input);
    }
    for (const name of trailingOrder) {
        const input = byName.get(name);
        if (input) desired.push(input);
    }

    const alreadyOrdered = desired.length === node.inputs.length
        && desired.every((input, slot) => node.inputs[slot] === input);
    if (alreadyOrdered) return false;

    const snapshot = linkSnapshot || snapshotIncomingInputLinks(node);
    node.inputs.splice(0, node.inputs.length, ...desired);
    restoreIncomingInputLinks(node, snapshot);
    return true;
}

function renameInputPreservingLink(input, name) {
    if (!input || !name || String(input.name || "") === name) return false;
    input.name = name;
    if (typeof input.label === "string" && /^ref_audio(?:_[1-3])?$/.test(input.label)) {
        input.label = name;
    }
    return true;
}

function migrateLegacyStandaloneAudio(node, linkSnapshot = null) {
    // v14.64/14.65 kept the old single `ref_audio` socket as a backend alias.
    // New nodes should not show it. When loading an older workflow with a cable
    // on that socket, rename the socket in place to ref_audio_1 so the cable is
    // preserved and the workflow joins the new dynamic group cleanly.
    const legacy = findInputEntry(node, "ref_audio");
    if (!legacy) return false;

    const canonical = findInputEntry(node, "ref_audio_1");
    if (!inputConnectedDuringSync(linkSnapshot, legacy.input)) {
        try {
            node.removeInput(legacy.slot);
            return true;
        } catch (_) {
            return false;
        }
    }

    if (canonical && !inputConnectedDuringSync(linkSnapshot, canonical.input)) {
        try {
            node.removeInput(canonical.slot);
        } catch (_) {
            return false;
        }
    } else if (canonical && inputConnectedDuringSync(linkSnapshot, canonical.input)) {
        // Extremely unusual transitional workflow with both sockets connected:
        // keep both rather than destroying either cable. Backend compatibility
        // remains authoritative for this one legacy edge case.
        return false;
    }

    return renameInputPreservingLink(legacy.input, "ref_audio_1");
}

function highestConnectedIndex(node, regex, maxIndex) {
    let highest = 0;
    for (const input of node?.inputs || []) {
        const match = String(input?.name || "").match(regex);
        if (!match || !inputConnected(input)) continue;
        const index = Number(match[1]);
        if (Number.isInteger(index) && index >= 1 && index <= maxIndex) {
            highest = Math.max(highest, index);
        }
    }
    return highest;
}

function desiredGlobalDynamicSlots(node, runtime, regex, limit, kind, linkSnapshot = null) {
    const reserved = localSlotReservations(runtime, kind);
    const connected = new Set();
    let highestConnected = 0;
    for (const input of node?.inputs || []) {
        const match = String(input?.name || "").match(regex);
        if (!match || !inputConnectedDuringSync(linkSnapshot, input)) continue;
        const slot = Number(match[1]);
        if (!(slot >= 1 && slot <= limit)) continue;
        connected.add(slot);
        highestConnected = Math.max(highestConnected, slot);
    }

    const desired = new Set(connected);
    // Preserve the historical numbered progression up to the highest connected
    // global slot, but skip numbers that are owned locally.
    for (let slot = 1; slot <= highestConnected; slot++) {
        if (!reserved.has(slot)) desired.add(slot);
    }
    // Always expose exactly the next available free global slot. If Local Video 1
    // owns slot 1, for example, the first offered global socket becomes Video 2.
    for (let slot = highestConnected + 1; slot <= limit; slot++) {
        if (!reserved.has(slot) && !connected.has(slot)) {
            desired.add(slot);
            break;
        }
    }
    return desired;
}

function syncDynamicAVReferenceInputs(node, runtime = null) {
    if (!node || node.__h3AVRefSyncing) return;
    runtime = runtime || node.__h3Extender || null;
    node.__h3AVRefSyncing = true;
    let changed = false;
    const linkSnapshot = snapshotIncomingInputLinks(node);
    try {
        changed = migrateLegacyStandaloneAudio(node, linkSnapshot) || changed;

        // ---- Standalone audio refs -------------------------------------------------
        // Classic autogrow: always show ref_audio_1, then one free socket after
        // the highest connected audio, up to H3's three-audio limit. Connected
        // higher slots are never removed, so loading sparse/older workflows does
        // not destroy cables.
        const desiredAudioSlots = desiredGlobalDynamicSlots(
            node, runtime, REF_AUDIO_RE, MAX_STANDALONE_AUDIO_REFS, "audio", linkSnapshot
        );
        for (let i = 1; i <= MAX_STANDALONE_AUDIO_REFS; i++) {
            const name = `ref_audio_${i}`;
            if (desiredAudioSlots.has(i)) {
                changed = addDynamicRefInput(
                    node,
                    name,
                    "AUDIO",
                    `Optional MiniMax H3 standalone reference audio ${i}.`,
                ) || changed;
            } else {
                changed = removeDynamicRefInput(node, name, linkSnapshot) || changed;
            }
        }

        // ---- Paired video + soundtrack refs ---------------------------------------
        // Stable logical Video slots: never compact or rename a connected Video N.
        // Connecting Video N reveals its same-numbered optional soundtrack and the
        // next video socket. A soundtrack with an existing cable is also preserved
        // even if its video is temporarily disconnected, allowing the user to fix
        // the pair instead of silently losing the cable.
        const desiredVideoSlots = desiredGlobalDynamicSlots(
            node, runtime, REF_VIDEO_RE, MAX_VIDEO_REFS, "video", linkSnapshot
        );

        for (let i = 1; i <= MAX_VIDEO_REFS; i++) {
            const videoName = `ref_video_${i}`;
            const fpsName = `ref_video_fps_${i}`;
            const audioName = `ref_video_audio_${i}`;
            const videoEntry = findInputEntry(node, videoName);
            const fpsEntry = findInputEntry(node, fpsName);
            const audioEntry = findInputEntry(node, audioName);
            const videoIsConnected = inputConnectedDuringSync(linkSnapshot, videoEntry?.input);
            const fpsIsConnected = inputConnectedDuringSync(linkSnapshot, fpsEntry?.input);
            const audioIsConnected = inputConnectedDuringSync(linkSnapshot, audioEntry?.input);
            const companionConnected = fpsIsConnected || audioIsConnected;

            // Preserve the numbered video socket if one of its companion cables
            // is still connected, so dynamic cleanup never strands an FPS/audio
            // cable without a matching Video N socket.
            if (desiredVideoSlots.has(i) || videoIsConnected || companionConnected) {
                changed = addDynamicRefInput(
                    node,
                    videoName,
                    "IMAGE",
                    `Optional MiniMax H3 reference video ${i} as an IMAGE frame batch. Connect the matching fps output from Get Video Components when the source is not already 24 fps. Use <Video ${i}> in prompts.`,
                ) || changed;
            } else {
                changed = removeDynamicRefInput(node, videoName, linkSnapshot) || changed;
            }

            // Re-read after potential video insertion/removal.
            const liveVideo = findInputEntry(node, videoName);
            const liveFps = findInputEntry(node, fpsName);
            const liveAudio = findInputEntry(node, audioName);
            const liveVideoConnected = inputConnectedDuringSync(linkSnapshot, liveVideo?.input);
            const liveFpsConnected = inputConnectedDuringSync(linkSnapshot, liveFps?.input);
            const liveAudioConnected = inputConnectedDuringSync(linkSnapshot, liveAudio?.input);

            // Once Video N is connected, expose both companion inputs directly:
            // FLOAT fps from Get Video Components + optional matching soundtrack.
            // Connected companion sockets are preserved during temporary rewiring.
            if (liveVideoConnected || liveFpsConnected) {
                changed = addDynamicRefInput(
                    node,
                    fpsName,
                    "FLOAT",
                    `Source FPS of ref_video_${i}. Connect Get Video Components → fps. Leave disconnected only when the IMAGE batch is already 24 fps.`,
                ) || changed;
            } else {
                changed = removeDynamicRefInput(node, fpsName, linkSnapshot) || changed;
            }

            if (liveVideoConnected || liveAudioConnected) {
                changed = addDynamicRefInput(
                    node,
                    audioName,
                    "AUDIO",
                    `Optional soundtrack of ref_video_${i}.`,
                ) || changed;
            } else {
                changed = removeDynamicRefInput(node, audioName, linkSnapshot) || changed;
            }
        }

        changed = normalizeDynamicReferenceInputOrder(node, linkSnapshot) || changed;
        if (changed) node.graph?.setDirtyCanvas(true, true);
    } finally {
        node.__h3AVRefSyncing = false;
    }
}

function deferDynamicAVReferenceSync(node) {
    if (!node || node.__h3AVRefSyncQueued) return;
    node.__h3AVRefSyncQueued = true;
    requestAnimationFrame(() => {
        node.__h3AVRefSyncQueued = false;
        syncDynamicAVReferenceInputs(node);
    });
}

function randomSeed() {
    try {
        const a = new Uint32Array(2);
        crypto.getRandomValues(a);
        // stay inside JS exact-integer range
        return Number((BigInt(a[0]) << 21n) ^ BigInt(a[1] & 0x1fffff));
    } catch (_) {
        return Math.floor(Math.random() * Number.MAX_SAFE_INTEGER);
    }
}

function normalizeColorAdjustment(value) {
    const c = value && typeof value === "object" ? value : {};
    const clamp = (v, lo, hi, fallback) => {
        const n = Number(v);
        return Math.max(lo, Math.min(hi, Number.isFinite(n) ? n : fallback));
    };
    return {
        saturation: clamp(c.saturation, 0, 200, 100),
        contrast: clamp(c.contrast, 50, 150, 100),
        brightness: clamp(c.brightness, 50, 150, 100),
    };
}

function colorAdjustmentIsNeutral(value) {
    const c = normalizeColorAdjustment(value);
    return [c.saturation, c.contrast, c.brightness].every((v) => Math.abs(v - 100) < 1e-6);
}

function cssColorFilter(value) {
    const c = normalizeColorAdjustment(value);
    return `saturate(${c.saturation}%) contrast(${c.contrast}%) brightness(${c.brightness}%)`;
}

function normalizeClipLora(value) {
    const raw = value && typeof value === "object" ? value : {};
    const candidate = raw.strength ?? raw.strength_model ?? 1.0;
    const n = Number(candidate);
    const strength = Number.isFinite(n) ? Math.max(-100, Math.min(100, n)) : 1.0;
    return {
        name: String(raw.name || "").trim(),
        strength,
    };
}

function normalizeClipLoras(value, legacy = null) {
    let source = Array.isArray(value) ? value : [];
    if (!source.length && legacy && typeof legacy === "object") source = [legacy];
    return source
        .map((entry) => normalizeClipLora(entry))
        .filter((entry) => Boolean(entry.name));
}

// ---------------------------------------------------------------------------------------
// FL2VA guide rows: timing authority, stable identity, ownership and the aligned count.
//
// The client mirror is deliberately tiny and dependency-free. `h3FrameCountForDuration`
// reproduces `extender._duration_to_frames` exactly, including Python's round-half-to-even
// (`round(0.9375 * 24)` is 22, not the 23 a naive `Math.round` returns), and the one-time
// legacy `guide_id` backfill reproduces `uuid.uuid5(_GUIDE_ID_NAMESPACE, ...)` byte for
// byte, so a row normalized here and a row normalized by the backend agree.
// ---------------------------------------------------------------------------------------
const GUIDE_TIMING_MODES = ["fixed", "pe"];
const GUIDE_ID_MAX_CHARS = 128;
// `uuid.uuid5(uuid.NAMESPACE_URL, "minimax-h3-extender/fl2va-guide-row")`.
const GUIDE_ID_NAMESPACE = "5e7483ae-e52c-5d0b-8b86-9cac1ff4bae2";
const FL2VA_FPS = 24;

function pythonRoundHalfEven(value) {
    const n = Number(value);
    if (!Number.isFinite(n)) return 0;
    const floor = Math.floor(n);
    const diff = n - floor;
    if (diff < 0.5) return floor;
    if (diff > 0.5) return floor + 1;
    return floor % 2 === 0 ? floor : floor + 1;
}

function h3FrameCountForDuration(duration) {
    const seconds = Number(duration);
    const rawFrames = Math.max(5, Math.trunc(pythonRoundHalfEven(
        (Number.isFinite(seconds) ? seconds : 10) * FL2VA_FPS,
    )));
    let aligned = rawFrames;
    while (aligned % 17 !== 5) aligned++;
    return aligned;
}

function normalizeGuideFrameIdx(value) {
    const n = Number(value);
    if (!Number.isFinite(n)) return 0;
    return Math.max(-9999, Math.min(9999, Math.trunc(n)));
}

function resolveGuideIndex(index, frameCount) {
    const value = Number(index);
    const idx = Number.isFinite(value) ? Math.trunc(value) : 0;
    const count = Number.isFinite(Number(frameCount)) ? Math.trunc(Number(frameCount)) : 0;
    return idx >= 0 ? idx : count + idx;
}

// Presentation only: the guide timestamp is `index / 24`, never a duration->frame conversion.
function guideTimestampSeconds(index, frameCount) {
    return resolveGuideIndex(index, frameCount) / FL2VA_FPS;
}

function guideTimestampText(index, frameCount) {
    return `${guideTimestampSeconds(index, frameCount).toFixed(2)} s`;
}

// A pure-JS SHA-1, used only for the one-time legacy guide identity (crypto.subtle is
// asynchronous and the normalizer is synchronous). No other hash in the module uses it.
function sha1Bytes(input) {
    const length = input.length;
    const bitLength = length * 8;
    const total = (Math.floor((length + 8) / 64) + 1) * 64;
    const bytes = new Uint8Array(total);
    bytes.set(input);
    bytes[length] = 0x80;
    const view = new DataView(bytes.buffer);
    view.setUint32(total - 8, Math.floor(bitLength / 0x100000000), false);
    view.setUint32(total - 4, bitLength >>> 0, false);
    let h0 = 0x67452301;
    let h1 = 0xEFCDAB89;
    let h2 = 0x98BADCFE;
    let h3 = 0x10325476;
    let h4 = 0xC3D2E1F0;
    const w = new Uint32Array(80);
    for (let block = 0; block < total; block += 64) {
        for (let i = 0; i < 16; i++) w[i] = view.getUint32(block + i * 4, false);
        for (let i = 16; i < 80; i++) {
            const value = w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16];
            w[i] = ((value << 1) | (value >>> 31)) >>> 0;
        }
        let a = h0;
        let b = h1;
        let c = h2;
        let d = h3;
        let e = h4;
        for (let i = 0; i < 80; i++) {
            let f;
            let k;
            if (i < 20) {
                f = (b & c) | ((~b) & d);
                k = 0x5A827999;
            } else if (i < 40) {
                f = b ^ c ^ d;
                k = 0x6ED9EBA1;
            } else if (i < 60) {
                f = (b & c) | (b & d) | (c & d);
                k = 0x8F1BBCDC;
            } else {
                f = b ^ c ^ d;
                k = 0xCA62C1D6;
            }
            const temp = ((((a << 5) | (a >>> 27)) >>> 0) + (f >>> 0) + e + k + w[i]) >>> 0;
            e = d;
            d = c;
            c = ((b << 30) | (b >>> 2)) >>> 0;
            b = a;
            a = temp;
        }
        h0 = (h0 + a) >>> 0;
        h1 = (h1 + b) >>> 0;
        h2 = (h2 + c) >>> 0;
        h3 = (h3 + d) >>> 0;
        h4 = (h4 + e) >>> 0;
    }
    const out = new Uint8Array(20);
    const outView = new DataView(out.buffer);
    outView.setUint32(0, h0, false);
    outView.setUint32(4, h1, false);
    outView.setUint32(8, h2, false);
    outView.setUint32(12, h3, false);
    outView.setUint32(16, h4, false);
    return out;
}

function utf8Bytes(text) {
    const value = String(text ?? "");
    if (typeof TextEncoder === "function") return new TextEncoder().encode(value);
    const bytes = [];
    for (let i = 0; i < value.length; i++) {
        let code = value.charCodeAt(i);
        if (code >= 0xD800 && code <= 0xDBFF && i + 1 < value.length) {
            const low = value.charCodeAt(i + 1);
            if (low >= 0xDC00 && low <= 0xDFFF) {
                code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00);
                i += 1;
            }
        }
        if (code < 0x80) {
            bytes.push(code);
        } else if (code < 0x800) {
            bytes.push(0xC0 | (code >> 6), 0x80 | (code & 0x3F));
        } else if (code < 0x10000) {
            bytes.push(0xE0 | (code >> 12), 0x80 | ((code >> 6) & 0x3F), 0x80 | (code & 0x3F));
        } else {
            bytes.push(
                0xF0 | (code >> 18),
                0x80 | ((code >> 12) & 0x3F),
                0x80 | ((code >> 6) & 0x3F),
                0x80 | (code & 0x3F),
            );
        }
    }
    return new Uint8Array(bytes);
}

function uuidToBytes(uuid) {
    const text = String(uuid || "").replace(/-/g, "");
    const out = new Uint8Array(16);
    for (let i = 0; i < 16; i++) out[i] = parseInt(text.slice(i * 2, i * 2 + 2), 16) || 0;
    return out;
}

function bytesToUuid(bytes) {
    const hex = [];
    for (const value of bytes) hex.push(value.toString(16).padStart(2, "0"));
    const text = hex.join("");
    return `${text.slice(0, 8)}-${text.slice(8, 12)}-${text.slice(12, 16)}-`
        + `${text.slice(16, 20)}-${text.slice(20, 32)}`;
}

function uuidV5(namespace, name) {
    const namespaceBytes = uuidToBytes(namespace);
    const nameBytes = utf8Bytes(String(name ?? ""));
    const input = new Uint8Array(namespaceBytes.length + nameBytes.length);
    input.set(namespaceBytes);
    input.set(nameBytes, namespaceBytes.length);
    const hash = sha1Bytes(input);
    hash[6] = (hash[6] & 0x0F) | 0x50;
    hash[8] = (hash[8] & 0x3F) | 0x80;
    return bytesToUuid(hash);
}

function randomGuideId() {
    try {
        if (globalThis.crypto?.randomUUID) return String(globalThis.crypto.randomUUID());
    } catch (_) {}
    const bytes = new Uint8Array(16);
    try {
        globalThis.crypto.getRandomValues(bytes);
    } catch (_) {
        for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256);
    }
    bytes[6] = (bytes[6] & 0x0F) | 0x40;
    bytes[8] = (bytes[8] & 0x3F) | 0x80;
    return bytesToUuid(bytes);
}

function guideIdIsUsable(value) {
    return typeof value === "string" && value.trim().length > 0 && value.length <= GUIDE_ID_MAX_CHARS;
}

// The backend's one-time deterministic legacy identity, in row order.
function legacyGuideId(clipId, position, frameIdx, frameIdentity) {
    return uuidV5(
        GUIDE_ID_NAMESPACE,
        `${String(clipId ?? "")}|${Math.trunc(Number(position) || 0)}|`
        + `${Math.trunc(Number(frameIdx) || 0)}|${String(frameIdentity ?? "")}`,
    );
}

// A clip is modern exactly when its payload carries `guide_schema: 2` or any row carries a
// `timing_mode` member. Otherwise it is a legacy clip and keeps today's coercion.
function clipHasModernGuides(clip) {
    if (clip?.guide_schema === 2) return true;
    return Array.isArray(clip?.guides)
        && clip.guides.some((row) => row && typeof row === "object"
            && Object.prototype.hasOwnProperty.call(row, "timing_mode"));
}

function normalizeGuideList(clip) {
    const raw = Array.isArray(clip?.guides)
        ? clip.guides
        : (normalizeRefDescriptor(clip?.guide_frame)
            ? [{ frame: clip.guide_frame, frame_idx: clip?.guide_frame_idx ?? 0 }]
            : []);
    if (clipHasModernGuides(clip)) {
        // A modern row is never clamped or coerced on the client: every persisted value
        // round-trips exactly, including an invalid one the backend's strict validator is
        // the only repair-free gate for.
        return raw.slice(0, MAX_FL2VA_GUIDES).map((item) => {
            const source = item && typeof item === "object" ? item : {};
            const row = { ...source };
            row.frame = normalizeRefDescriptor(source.frame ?? source.guide_frame) || null;
            row.frame_idx = Object.prototype.hasOwnProperty.call(source, "frame_idx")
                ? source.frame_idx
                : (Object.prototype.hasOwnProperty.call(source, "guide_frame_idx")
                    ? source.guide_frame_idx
                    : undefined);
            row.guide_id = source.guide_id;
            row.timing_mode = source.timing_mode;
            return row;
        });
    }
    const kept = [];
    for (const item of raw.slice(0, MAX_FL2VA_GUIDES)) {
        const frame = normalizeRefDescriptor(item?.frame ?? item?.guide_frame);
        if (!frame) continue;
        const numeric = Number(item?.frame_idx ?? item?.guide_frame_idx ?? 0);
        const frameIdx = Number.isFinite(numeric)
            ? Math.max(-9999, Math.min(9999, Math.trunc(numeric)))
            : 0;
        kept.push({ raw: item, frame, frameIdx });
    }
    // A clip that already persists some ids is past the one-time backfill: an id-less row
    // added after it is new material and gets a fresh opaque id, never a recycled one.
    const hasIdentity = kept.some(({ raw }) => guideIdIsUsable(raw?.guide_id));
    return kept.map(({ raw, frame, frameIdx }, position) => {
        const persisted = raw?.guide_id;
        const guideId = guideIdIsUsable(persisted)
            ? persisted
            : (hasIdentity
                ? randomGuideId()
                : legacyGuideId(clip?.id, position, frameIdx, String(frame?.id || "")));
        return {
            guide_id: guideId,
            frame,
            frame_idx: frameIdx,
            timing_mode: "fixed",
        };
    });
}

function newClip(index) {
    return {
        id: `clip_${index + 1}_${Date.now().toString(36)}`,
        name: "",
        prompt: "",
        seed: randomSeed(),
        seed_mode: "randomize",
        duration: 10.0,
        validated: false,
        color_adjustment: normalizeColorAdjustment(),
        loras: [],
        local_refs: emptyLocalRefs(),
        first_frame: null,
        last_frame: null,
        guides: [],
        first_source: "manual",
    };
}

function normalizeClipList(rawClips) {
    const clips = Array.isArray(rawClips) && rawClips.length ? rawClips : [newClip(0)];
    return clips.map((c, i) => ({
        id: String(c?.id || `clip_${i + 1}`),
        name: String(c?.name || ""),
        prompt: String(c?.prompt || ""),
        seed: Math.max(0, Math.min(Number.MAX_SAFE_INTEGER, Number(c?.seed || 0))),
        seed_mode: ["randomize", "fixed", "increment", "decrement"].includes(String(c?.seed_mode))
            ? String(c.seed_mode)
            : "randomize",
        duration: Math.max(0.25, Math.min(150, Number(c?.duration || 10))),
        validated: Boolean(c?.validated),
        color_adjustment: normalizeColorAdjustment(c?.color_adjustment),
        loras: normalizeClipLoras(c?.loras, c?.lora),
        local_refs: normalizeLocalRefs(c?.local_refs),
        first_frame: normalizeRefDescriptor(c?.first_frame),
        last_frame: normalizeRefDescriptor(c?.last_frame),
        guides: normalizeGuideList(c),
        ...(c?.guide_schema === 2 ? { guide_schema: 2 } : {}),
        first_source: (i > 0 && String(c?.first_source || "manual") === "previous_clip")
            ? "previous_clip"
            : "manual",
    }));
}

function blankModeClips() {
    return [newClip(0)];
}

function ensureModeClipState(state) {
    if (!state || typeof state !== "object") return state;
    const activeMode = String(state.generation_mode || "ref2va") === "fl2va" ? "fl2va" : "ref2va";
    if (!state.mode_clips || typeof state.mode_clips !== "object") state.mode_clips = {};
    if (!Array.isArray(state.mode_clips.ref2va) || !state.mode_clips.ref2va.length) {
        state.mode_clips.ref2va = activeMode === "ref2va" && Array.isArray(state.clips) && state.clips.length
            ? state.clips
            : blankModeClips();
    }
    if (!Array.isArray(state.mode_clips.fl2va) || !state.mode_clips.fl2va.length) {
        state.mode_clips.fl2va = activeMode === "fl2va" && Array.isArray(state.clips) && state.clips.length
            ? state.clips
            : blankModeClips();
    }
    state.mode_clips[activeMode] = Array.isArray(state.clips) && state.clips.length
        ? state.clips
        : state.mode_clips[activeMode];
    state.clips = state.mode_clips[activeMode];
    return state;
}

function activateModeState(state, mode) {
    ensureModeClipState(state);
    const current = String(state.generation_mode || "ref2va") === "fl2va" ? "fl2va" : "ref2va";
    const next = String(mode || "ref2va") === "fl2va" ? "fl2va" : "ref2va";
    state.mode_clips[current] = state.clips;
    state.generation_mode = next;
    if (!Array.isArray(state.mode_clips[next]) || !state.mode_clips[next].length) {
        state.mode_clips[next] = blankModeClips();
    }
    state.clips = state.mode_clips[next];
    return state;
}

function normalizedManualResolution(value) {
    const width = Number(value?.width || 0);
    const height = Number(value?.height || 0);
    if (!(width > 0) || !(height > 0)) return null;
    return { width, height };
}

function normalizedContinueVideoResize(value) {
    const rawMode = String(value?.mode || "original").toLowerCase();
    const mode = ["original", "auto", "manual"].includes(rawMode) ? rawMode : "original";
    const megapixels = Math.max(0.01, Math.min(16.0, Number(value?.megapixels ?? DEFAULT_MEGAPIXELS) || DEFAULT_MEGAPIXELS));
    const width = Math.max(32, Math.min(MAX_RESOLUTION, Math.trunc(Number(value?.width || 896)) || 896));
    const height = Math.max(32, Math.min(MAX_RESOLUTION, Math.trunc(Number(value?.height || 576)) || 576));
    return { mode, megapixels, width, height };
}

function continueVideoWorkingResolution(runtime, source = activeContinueVideoDescriptor(runtime)) {
    if (!source || !(Number(source.width) > 0) || !(Number(source.height) > 0)) return null;
    const resize = normalizedContinueVideoResize(runtime?.state?.continue_video_resize);
    if (resize.mode === "auto") {
        const resolved = autoResolutionFromDimensions(source.width, source.height, resize.megapixels);
        return resolved ? { ...resolved, mode: "auto", compatible: true } : null;
    }
    if (resize.mode === "manual") {
        const resolved = effectiveManualResolution(resize.width, resize.height);
        return { ...resolved, mode: "manual", compatible: true };
    }
    const width = Math.trunc(Number(source.width || 0));
    const height = Math.trunc(Number(source.height || 0));
    const compatible = width >= 32 && height >= 32 && width <= MAX_RESOLUTION && height <= MAX_RESOLUTION
        && (width % 16) === 0 && (height % 16) === 0;
    return { width, height, mode: "original", compatible };
}

function parseState(raw) {
    try {
        const p = JSON.parse(raw || "{}");
        const legacyArray = Array.isArray(p);
        const payload = legacyArray ? { clips: p } : (p && typeof p === "object" ? p : {});
        const generationMode = String(payload?.generation_mode || "ref2va") === "fl2va" ? "fl2va" : "ref2va";
        const motionContext = boolValue(payload?.motion_context, true);
        const rawActive = Array.isArray(payload?.clips) && payload.clips.length ? payload.clips : null;
        const savedModes = payload?.mode_clips && typeof payload.mode_clips === "object"
            ? payload.mode_clips
            : {};

        // `clips` is always the authoritative active-mode payload sent to the
        // backend. `mode_clips` is frontend/workflow state only and keeps the
        // inactive mode completely independent while switching REF2VA <-> FL2VA.
        const ref2vaClips = generationMode === "ref2va" && rawActive
            ? normalizeClipList(rawActive)
            : (Array.isArray(savedModes?.ref2va) && savedModes.ref2va.length
                ? normalizeClipList(savedModes.ref2va)
                : blankModeClips());
        const fl2vaClips = generationMode === "fl2va" && rawActive
            ? normalizeClipList(rawActive)
            : (Array.isArray(savedModes?.fl2va) && savedModes.fl2va.length
                ? normalizeClipList(savedModes.fl2va)
                : blankModeClips());
        const activeClips = generationMode === "fl2va" ? fl2vaClips : ref2vaClips;
        const causalLineage = Array.isArray(payload?.causal_lineage)
            ? payload.causal_lineage.map((value) => String(value)).filter(Boolean)
            : ref2vaClips.map((clip) => String(clip.id));

        return {
            version: 2,
            generation_mode: generationMode,
            motion_context: motionContext,
            causal_lineage: causalLineage,
            load_token: String(payload?.project_load_token || ""),
            prompt_pack_signature: String(payload?.prompt_pack_signature || ""),
            // Execution-only cache-buster persisted in the native clips_json widget.
            // It changes only after a resumable Full Batch stop so a fixed seed
            // cannot make ComfyUI reuse the just-finished Extender output instead
            // of entering the backend again to resume the checkpoint.
            resume_nonce: String(payload?.resume_nonce || ""),
            manual_resolution: normalizedManualResolution(payload?.manual_resolution),
            continue_existing_video: normalizeMediaDescriptor(payload?.continue_existing_video, "video"),
            continue_video_resize: payload?.continue_video_resize && typeof payload.continue_video_resize === "object"
                ? normalizedContinueVideoResize(payload.continue_video_resize)
                : null,
            clips: activeClips,
            mode_clips: {
                ref2va: ref2vaClips,
                fl2va: fl2vaClips,
            },
        };
    } catch (_) {}
    const ref2vaClips = blankModeClips();
    return {
        version: 2,
        generation_mode: "ref2va",
        motion_context: true,
        causal_lineage: ref2vaClips.map((clip) => String(clip.id)),
        load_token: "",
        prompt_pack_signature: "",
        resume_nonce: "",
        manual_resolution: null,
        continue_existing_video: null,
        continue_video_resize: null,
        clips: ref2vaClips,
        mode_clips: { ref2va: ref2vaClips, fl2va: blankModeClips() },
    };
}

// FL2VA clips persist the modern guide container beside their rows. The member is written
// at serialization time (never invented on a Ref2VA clip) so a save -> reload round trip is
// lossless: the backend then reads a modern clip and its strict validator, not the legacy
// coercion, is the gate.
function persistableClipRows(clips) {
    return (clips || []).map((clip) => {
        if (!clip || typeof clip !== "object") return clip;
        const rows = normalizeGuideList(clip);
        return {
            ...clip,
            guide_schema: 2,
            guides: rows.map((row) => ({
                ...row,
                guide_id: row.guide_id,
                frame: row.frame ?? null,
                frame_idx: row.frame_idx,
                timing_mode: row.timing_mode,
            })),
        };
    });
}

function serializeState(state) {
    ensureModeClipState(state);
    const mode = state?.generation_mode === "fl2va" ? "fl2va" : "ref2va";
    state.mode_clips[mode] = state.clips;
    const payload = {
        version: 2,
        generation_mode: mode,
        motion_context: state?.motion_context !== false,
        causal_lineage: Array.isArray(state?.causal_lineage) ? state.causal_lineage.map(String) : [],
        clips: mode === "fl2va" ? persistableClipRows(state.clips) : state.clips,
        mode_clips: {
            ref2va: state.mode_clips.ref2va,
            fl2va: Array.isArray(state.mode_clips.fl2va)
                ? persistableClipRows(state.mode_clips.fl2va)
                : state.mode_clips.fl2va,
        },
    };
    const sourceVideo = continueVideoDescriptor(state);
    if (sourceVideo) payload.continue_existing_video = sourceVideo;
    if (state?.continue_video_resize) payload.continue_video_resize = normalizedContinueVideoResize(state.continue_video_resize);
    const manualResolution = normalizedManualResolution(state?.manual_resolution);
    if (manualResolution) payload.manual_resolution = manualResolution;
    if (state?.load_token) payload.project_load_token = String(state.load_token);
    if (state?.prompt_pack_signature) payload.prompt_pack_signature = String(state.prompt_pack_signature);
    if (state?.resume_nonce) payload.resume_nonce = String(state.resume_nonce);
    return JSON.stringify(payload);
}

function serializeProjectState(state) {
    // Portable .ext projects intentionally remain single-mode. This preserves
    // the existing archive/cache contract and avoids embedding inactive FL2VA
    // frames in a Ref2VA project (or vice versa). Old projects without a mode
    // marker are still interpreted as Ref2VA by the backend.
    ensureModeClipState(state);
    const mode = state?.generation_mode === "fl2va" ? "fl2va" : "ref2va";
    const payload = {
        version: 2,
        generation_mode: mode,
        motion_context: state?.motion_context !== false,
        causal_lineage: Array.isArray(state?.causal_lineage) ? state.causal_lineage.map(String) : [],
        clips: mode === "fl2va" ? persistableClipRows(state.clips) : state.clips,
    };
    const sourceVideo = continueVideoDescriptor(state);
    if (sourceVideo) payload.continue_existing_video = sourceVideo;
    if (state?.continue_video_resize) payload.continue_video_resize = normalizedContinueVideoResize(state.continue_video_resize);
    if (state?.load_token) payload.project_load_token = String(state.load_token);
    if (state?.prompt_pack_signature) payload.prompt_pack_signature = String(state.prompt_pack_signature);
    if (state?.resume_nonce) payload.resume_nonce = String(state.resume_nonce);
    return JSON.stringify(payload);
}

function mergeActiveStateJson(runtime, raw, explicitMode = null) {
    const incoming = parseState(raw);
    const incomingMotion = explicitMotionContextFromStateJson(raw);
    if (!runtime?.state) return incoming;
    ensureModeClipState(runtime.state);
    const mode = String(explicitMode || incoming.generation_mode || runtime.state.generation_mode || "ref2va") === "fl2va"
        ? "fl2va"
        : "ref2va";
    const incomingClips = incoming.generation_mode === mode
        ? incoming.clips
        : incoming.mode_clips?.[mode];
    runtime.state.mode_clips[mode] = Array.isArray(incomingClips) && incomingClips.length
        ? incomingClips
        : blankModeClips();
    runtime.state.generation_mode = mode;
    if (incomingMotion !== null) runtime.state.motion_context = incomingMotion;
    runtime.state.clips = runtime.state.mode_clips[mode];
    runtime.state.load_token = incoming.load_token || runtime.state.load_token || "";
    runtime.state.prompt_pack_signature = incoming.prompt_pack_signature || "";
    runtime.state.resume_nonce = incoming.resume_nonce || runtime.state.resume_nonce || "";
    runtime.state.manual_resolution = normalizedManualResolution(incoming.manual_resolution)
        || normalizedManualResolution(runtime.state.manual_resolution);
    runtime.state.continue_existing_video = continueVideoDescriptor(incoming)
        || continueVideoDescriptor(runtime.state);
    if (incoming.continue_video_resize) {
        runtime.state.continue_video_resize = normalizedContinueVideoResize(incoming.continue_video_resize);
    }
    return runtime.state;
}

async function refreshLoraNames(node, runtime) {
    if (!node || !runtime || runtime.loraListLoading) return;
    runtime.loraListLoading = true;
    try {
        const response = await fetch(api.apiURL("/h3_extender/loras"), { cache: "no-store" });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok) {
            throw new Error(payload?.error || `LoRA list failed (${response.status})`);
        }
        runtime.loraNames = Array.isArray(payload?.loras)
            ? payload.loras.map((name) => String(name)).filter(Boolean)
            : [];
        runtime.loraListError = "";
    } catch (error) {
        runtime.loraNames = [];
        runtime.loraListError = String(error?.message || error);
    } finally {
        runtime.loraListLoading = false;
        runtime.loraListLoaded = true;
        render(node, runtime);
    }
}

function validatedPrefixFromState(state) {
    if (randomAccessMode(state)) {
        return (state?.clips || []).filter((clip) => Boolean(clip?.validated)).length;
    }
    let count = 0;
    for (const clip of state?.clips || []) {
        if (!clip?.validated) break;
        count += 1;
    }
    return count;
}

async function restoreCacheState(node, runtime) {
    if (!node || !runtime || runtime.hydrating || runtime.cacheStateRequestRunning) return;

    const requestEpoch = Number(runtime.cacheStateEpoch || 0);
    runtime.cacheStateRequestRunning = true;
    try {
        const params = new URLSearchParams();
        params.set("owner_id", String(node.id));
        params.set("mode", String(runtime.state?.generation_mode || getWidget(node, "generation_mode")?.value || "ref2va"));
        params.set("motion_context", runtime.state?.motion_context === false ? "false" : "true");
        const response = await fetch(
            api.apiURL("/h3_extender/cache_state?" + params.toString())
        );
        if (!response.ok) return;

        const payload = await response.json();
        if (!payload?.found) return;
        // New Project can invalidate a startup cache-state request while its
        // fetch is in flight. Never let that stale response repopulate the
        // freshly cleared project UI.
        if (requestEpoch !== Number(runtime.cacheStateEpoch || 0)) return;

        // Do not overwrite live execution information if generation started
        // while the startup request was in flight.
        if (["preparing", "sampling", "refining", "complete"].includes(String(runtime.activePhase || ""))) {
            return;
        }

        runtime.cachedCount = Number(payload.cached_count || 0);
        runtime.validatedCount = Number(payload.validated_count || 0);
        runtime.cachedClipIds = new Set(Array.isArray(payload.cached_clip_ids) ? payload.cached_clip_ids.map(String) : []);
        runtime.validatedClipIds = new Set(Array.isArray(payload.validated_clip_ids) ? payload.validated_clip_ids.map(String) : []);
        runtime.computedIndices = new Set(
            Array.isArray(payload.computed_indices)
                ? payload.computed_indices.map((value) => Number(value)).filter((value) => Number.isInteger(value) && value >= 0)
                : []
        );
        runtime.computedClipIds = new Set(
            Array.isArray(payload.computed_clip_ids) ? payload.computed_clip_ids.map(String) : []
        );
        runtime.checkpointActive = Boolean(payload.checkpoint_active);
        runtime.checkpointInterrupted = Boolean(payload.checkpoint_interrupted);
        runtime.checkpointSnapshotCount = Number(payload.checkpoint_snapshot_count || 0);
        runtime.continuitySignatures = new Map(
            Object.entries(payload?.continuity_signatures || {}).map(([key, value]) => [String(key), String(value || "")]).filter(([, value]) => Boolean(value))
        );
        const activeMode = String(runtime.state?.generation_mode || "ref2va") === "fl2va" ? "fl2va" : "ref2va";
        if (randomAccessMode(runtime.state)) {
            for (const clip of runtime.state?.clips || []) {
                clip.validated = runtime.validatedClipIds.has(String(clip.id));
            }
        } else {
            const payloadOrder = Array.isArray(payload.cached_clip_ids) ? payload.cached_clip_ids.map(String) : [];
            const cachedOrder = payloadOrder.length
                ? payloadOrder
                : (Array.isArray(runtime.state?.causal_lineage) ? runtime.state.causal_lineage.map(String) : []);
            if (payloadOrder.length) runtime.state.causal_lineage = payloadOrder.slice();
            const currentOrder = (runtime.state?.clips || []).map((clip) => String(clip.id));
            let safePrefix = Number(runtime.validatedCount || 0);
            if (cachedOrder.length) {
                let commonPrefix = 0;
                while (
                    commonPrefix < cachedOrder.length
                    && commonPrefix < currentOrder.length
                    && cachedOrder[commonPrefix] === currentOrder[commonPrefix]
                ) commonPrefix += 1;
                safePrefix = Math.min(safePrefix, commonPrefix);
                runtime.cachedCount = Math.min(Number(runtime.cachedCount || 0), commonPrefix);
            }
            runtime.validatedCount = safePrefix;
            for (let i = 0; i < (runtime.state?.clips || []).length; i++) {
                runtime.state.clips[i].validated = i < safePrefix;
            }
        }
        snapshotModeValidation(runtime);
        runtime.jsonWidget.value = serializeState(runtime.state);
        const restoredW = Number(payload.resolved_width || 0);
        const restoredH = Number(payload.resolved_height || 0);
        if (restoredW > 0 && restoredH > 0) {
            // Cache restore is informational only. Do not overwrite live
            // resolution controls: outside an explicit .ext Load the user is
            // free to change Auto/MP or Manual width/height at any time.
            runtime.expectedResolution = { width: restoredW, height: restoredH };
        }
        runtime.cacheStateRestored = true;
        const resolutionText = restoredW > 0 && restoredH > 0
            ? ` | project ${restoredW}x${restoredH}`
            : "";
        runtime.statusText =
            `Restored cache${resolutionText} | cached ${runtime.cachedCount}/${runtime.state.clips.length} | ` +
            `validated ${runtime.validatedCount}` +
            (runtime.checkpointActive ? ` | resumable checkpoint ${runtime.checkpointSnapshotCount || ""}` : "");
        syncResolutionAndInvalidate(node, runtime);
        render(node, runtime);
        node.graph?.setDirtyCanvas(true, true);
    } catch (_) {
        // Cache-state restoration is visual convenience only. Never block UI load.
    } finally {
        runtime.cacheStateRequestRunning = false;
    }
}

async function discardComputedClip(node, runtime, clipIndex) {
    if (!node || !runtime || runtime.discardComputedBusy) return;
    const index = Number(clipIndex);
    const clip = runtime.state?.clips?.[index];
    if (!clip || !Number.isInteger(index) || index < 0) return;

    runtime.discardComputedBusy = true;
    render(node, runtime);
    try {
        const generationMode = String(runtime.state?.generation_mode || "ref2va") === "fl2va" ? "fl2va" : "ref2va";
        const body = {
            owner_id: String(node.id),
            generation_mode: generationMode,
            motion_context: runtime.state?.motion_context !== false,
            clip_index: index,
            clip_id: String(clip.id || ""),
            clip_ids: (runtime.state?.clips || []).map((item) => String(item?.id || "")),
        };
        const response = await fetch(api.apiURL("/h3_extender/discard_computed"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok) {
            throw new Error(payload?.error || `Discard checkpoint failed (${response.status})`);
        }

        runtime.cachedCount = Number(payload.cached_count || 0);
        runtime.validatedCount = Number(payload.validated_count || 0);
        runtime.cachedClipIds = new Set(Array.isArray(payload.cached_clip_ids) ? payload.cached_clip_ids.map(String) : []);
        runtime.validatedClipIds = new Set(Array.isArray(payload.validated_clip_ids) ? payload.validated_clip_ids.map(String) : []);
        runtime.computedIndices = new Set(
            Array.isArray(payload.computed_indices)
                ? payload.computed_indices.map((value) => Number(value)).filter((value) => Number.isInteger(value) && value >= 0)
                : []
        );
        runtime.computedClipIds = new Set(
            Array.isArray(payload.computed_clip_ids) ? payload.computed_clip_ids.map(String) : []
        );
        runtime.checkpointActive = Boolean(payload.checkpoint_active);
        runtime.checkpointInterrupted = Boolean(payload.checkpoint_interrupted);
        runtime.checkpointSnapshotCount = Number(payload.checkpoint_snapshot_count || 0);

        if (generationMode === "ref2va" && runtime.state?.motion_context !== false) {
            // Ref2VA Motion Context is causal: rerolling this checkpoint makes
            // every following cached result unusable.
            invalidateFrom(runtime.state, index);
        } else {
            // Random-access modes use the exact clip IDs returned by the backend.
            // FL2VA may include Previous-linked dependants; independent Ref2VA
            // always returns only the requested clip.
            const discardedIds = new Set(
                Array.isArray(payload.discarded_clip_ids)
                    ? payload.discarded_clip_ids.map(String)
                    : [String(clip.id || "")]
            );
            for (const item of runtime.state?.clips || []) {
                if (discardedIds.has(String(item?.id || ""))) {
                    item.validated = false;
                    runtime.validatedClipIds.delete(String(item.id));
                }
            }
        }
        // The discard happened through an HTTP route, outside ComfyUI's executor.
        // The visible clip state can remain byte-identical (computed clips are
        // already unvalidated), so bump the same harmless nonce used by resume
        // to guarantee the next Queue sees the mutated disk checkpoint.
        runtime.state.resume_nonce = `${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
        updateHidden(node, runtime);
        const discardedCount = Array.isArray(payload.discarded_clip_ids)
            ? payload.discarded_clip_ids.length
            : 1;
        runtime.statusText = generationMode === "ref2va"
            ? (runtime.state?.motion_context !== false
                ? `Clip ${index + 1} checkpoint discarded — Ref2VA will rerender from this clip`
                : `Clip ${index + 1} checkpoint discarded — only this independent Ref2VA clip will rerender`)
            : (discardedCount > 1
                ? `FL2VA clip ${index + 1} checkpoint discarded — ${discardedCount - 1} Previous-linked dependent clip(s) also decomputed`
                : `FL2VA clip ${index + 1} checkpoint discarded — this plan will rerender`);
        return true;
    } catch (error) {
        runtime.statusText = `Checkpoint discard failed: ${String(error?.message || error)}`;
        return false;
    } finally {
        runtime.discardComputedBusy = false;
        render(node, runtime);
        node.graph?.setDirtyCanvas(true, true);
    }
}

async function requestFullBatchInterrupt(node, runtime) {
    if (!node || !runtime || runtime.interruptRequested || runtime.interruptRequestBusy) return;
    const runMode = String(getWidget(node, "run_mode")?.value || "clip_by_clip");
    const active = ["preparing", "sampling", "refining", "complete"].includes(String(runtime.activePhase || ""));
    if (runMode !== "full_batch" || !active) return;

    runtime.interruptRequestBusy = true;
    runtime.interruptRequested = true;
    runtime.statusText = "Interrupt requested — finishing current clip safely…";
    render(node, runtime);
    try {
        const response = await fetch(api.apiURL("/h3_extender/full_batch_interrupt"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                owner_id: String(node.id),
                generation_mode: String(runtime.state?.generation_mode || "ref2va"),
            }),
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok) {
            throw new Error(payload?.error || `Interrupt request failed (${response.status})`);
        }
    } catch (error) {
        runtime.interruptRequested = false;
        runtime.statusText = `Interrupt request failed: ${String(error?.message || error)}`;
    } finally {
        runtime.interruptRequestBusy = false;
        render(node, runtime);
    }
}

function getWidget(node, name) {
    return node?.widgets?.find((w) => w?.name === name);
}

function effectiveManualResolution(width, height) {
    const step = 32;
    const w = Math.max(step, Math.min(MAX_RESOLUTION, Math.floor(Number(width || 0) / step) * step));
    const h = Math.max(step, Math.min(MAX_RESOLUTION, Math.floor(Number(height || 0) / step) * step));
    return { width: w, height: h };
}

function pythonRound(value) {
    // Python round() uses bankers rounding for exact .5 ties; match the
    // backend so the visible mirror can never disagree by a latent-grid step.
    const x = Number(value);
    if (!Number.isFinite(x)) return 0;
    const floor = Math.floor(x);
    const frac = x - floor;
    if (Math.abs(frac - 0.5) < 1e-12) return (floor % 2 === 0) ? floor : floor + 1;
    return Math.round(x);
}

function refinedResolutionFromBase(width, height, scale) {
    const base = effectiveManualResolution(width, height);
    const s = Math.max(1.0, Number(scale || 1.0));
    return {
        width: Math.max(32, pythonRound((base.width * s) / 32.0) * 32),
        height: Math.max(32, pythonRound((base.height * s) / 32.0) * 32),
    };
}

function currentRefineTargetResolution(node, runtime) {
    const width = Number(getWidget(node, "width")?.value || runtime?.resolvedWidth || runtime?.expectedResolution?.width || 0);
    const height = Number(getWidget(node, "height")?.value || runtime?.resolvedHeight || runtime?.expectedResolution?.height || 0);
    if (!(width > 0) || !(height > 0)) return null;
    return refinedResolutionFromBase(width, height, Number(runtime?.refineScaleWidget?.value ?? 1.5));
}

function autoResolutionFromDimensions(srcWidth, srcHeight, megapixels) {
    const srcW = Number(srcWidth || 0);
    const srcH = Number(srcHeight || 0);
    if (!(srcW > 0) || !(srcH > 0)) return null;

    const mp = Math.max(0.01, Math.min(16.0, Number(megapixels ?? DEFAULT_MEGAPIXELS)));
    const total = mp * 1024.0 * 1024.0;
    const scale = Math.sqrt(total / (srcW * srcH));
    let scaledW = srcW * scale;
    let scaledH = srcH * scale;

    if (scaledW > MAX_RESOLUTION || scaledH > MAX_RESOLUTION) {
        const shrink = Math.min(MAX_RESOLUTION / scaledW, MAX_RESOLUTION / scaledH);
        scaledW *= shrink;
        scaledH *= shrink;
    }

    // H3 32-pixel canvas. Auto snaps downward so the resolved canvas never
    // exceeds the requested megapixel budget; Manual uses the same 32px grid.
    const step = 32;
    return {
        width: Math.max(step, Math.min(MAX_RESOLUTION, Math.floor(scaledW / step) * step)),
        height: Math.max(step, Math.min(MAX_RESOLUTION, Math.floor(scaledH / step) * step)),
    };
}

function currentGuideRefNumber(runtime) {
    const refs = runtime?.refsState?.refs || [];
    if (refs[0]) return 1;
    for (let i = 0; i < Math.min(MAX_IMAGE_REFS, refs.length); i++) {
        if (refs[i]) return i + 1;
    }
    return null;
}

function dimensionsFromFl2vaKeyframe(runtime) {
    for (const clip of runtime?.state?.clips || []) {
        for (const key of ["first_frame", "last_frame"]) {
            const ref = normalizeRefDescriptor(clip?.[key]);
            const width = Number(ref?.width || 0);
            const height = Number(ref?.height || 0);
            if (width > 0 && height > 0) return { width, height };
        }
        for (const guide of normalizeGuideList(clip)) {
            const ref = normalizeRefDescriptor(guide?.frame);
            const width = Number(ref?.width || 0);
            const height = Number(ref?.height || 0);
            if (width > 0 && height > 0) return { width, height };
        }
    }
    return null;
}

function hasAutoResolutionGuide(runtime) {
    return runtime?.state?.generation_mode === "fl2va"
        ? Boolean(dimensionsFromFl2vaKeyframe(runtime))
        : currentGuideRefNumber(runtime) != null;
}

function dimensionsFromInternalRef(runtime, refNumber) {
    const index = Number(refNumber) - 1;
    if (!runtime || !Number.isInteger(index) || index < 0 || index >= MAX_IMAGE_REFS) return null;
    const ref = runtime.refsState?.refs?.[index];
    const width = Number(ref?.width || 0);
    const height = Number(ref?.height || 0);
    return width > 0 && height > 0 ? { width, height } : null;
}

function setResolutionMirrorValues(node, runtime, width, height) {
    if (!runtime || !(width > 0) || !(height > 0)) return;
    runtime.applyingResolutionMirror = true;
    try {
        setWidgetValue(node, "width", Number(width));
        setWidgetValue(node, "height", Number(height));
    } finally {
        runtime.applyingResolutionMirror = false;
    }
}

function rememberManualResolution(node, runtime, width, height) {
    if (!runtime) return;
    if (Number(width) > 0) runtime.manualWidth = Number(width);
    if (Number(height) > 0) runtime.manualHeight = Number(height);
    if (runtime.state && runtime.manualWidth > 0 && runtime.manualHeight > 0) {
        runtime.state.manual_resolution = {
            width: Number(runtime.manualWidth),
            height: Number(runtime.manualHeight),
        };
    }
    if (node) {
        node.properties = node.properties || {};
        if (runtime.manualWidth > 0) node.properties.h3_manual_width = runtime.manualWidth;
        if (runtime.manualHeight > 0) node.properties.h3_manual_height = runtime.manualHeight;
    }
}

function persistManualResolutionFallback(node, runtime) {
    if (!node || !runtime?.state || !runtime?.jsonWidget) return;
    runtime.jsonWidget.value = serializeState(runtime.state);
    notifyWorkflowChanged(node, runtime);
    captureNativeWorkflowState(node, runtime);
}

function syncResolutionMirror(node, runtime) {
    if (!node || !runtime) return;

    const sourceVideo = activeContinueVideoDescriptor(runtime);
    const sourceWorking = continueVideoWorkingResolution(runtime, sourceVideo);
    if (sourceVideo) {
        runtime.resolutionGuide = "clip_0";
        runtime.guideSourceWidth = Number(sourceVideo.width);
        runtime.guideSourceHeight = Number(sourceVideo.height);
        runtime.resolutionFallback = false;
        runtime.resolutionMirrorActive = Boolean(sourceWorking?.compatible);
        if (sourceWorking?.compatible) {
            setResolutionMirrorValues(node, runtime, sourceWorking.width, sourceWorking.height);
            runtime.resolvedWidth = Number(sourceWorking.width);
            runtime.resolvedHeight = Number(sourceWorking.height);
            runtime.expectedResolution = { width: Number(sourceWorking.width), height: Number(sourceWorking.height) };
        } else {
            runtime.resolvedWidth = 0;
            runtime.resolvedHeight = 0;
            runtime.expectedResolution = null;
        }
        node.graph?.setDirtyCanvas(true, true);
        return;
    }

    const mode = String(getWidget(node, "resolution_mode")?.value || "auto_from_ref");
    const widthWidget = getWidget(node, "width");
    const heightWidget = getWidget(node, "height");
    if (!widthWidget || !heightWidget) return;

    if (mode === "manual") {
        if (runtime.manualWidth > 0 && runtime.manualHeight > 0) {
            setResolutionMirrorValues(node, runtime, runtime.manualWidth, runtime.manualHeight);
        }
        runtime.resolutionMirrorActive = false;
        return;
    }

    const flGuide = runtime.state?.generation_mode === "fl2va" ? dimensionsFromFl2vaKeyframe(runtime) : null;
    const guideRef = runtime.state?.generation_mode === "fl2va" ? null : currentGuideRefNumber(runtime);
    if (!flGuide && guideRef == null) {
        // Auto without an applicable keyframe/reference is the editable Manual fallback.
        if (runtime.manualWidth > 0 && runtime.manualHeight > 0) {
            setResolutionMirrorValues(node, runtime, runtime.manualWidth, runtime.manualHeight);
        }
        runtime.resolutionMirrorActive = false;
        return;
    }

    let source = flGuide || dimensionsFromInternalRef(runtime, guideRef);
    const executedGuide = /^ref_(\d+)$/.exec(String(runtime.resolutionGuide || ""));
    if (!source && executedGuide && Number(executedGuide[1]) === Number(guideRef)) {
        if (runtime.guideSourceWidth > 0 && runtime.guideSourceHeight > 0) {
            source = { width: runtime.guideSourceWidth, height: runtime.guideSourceHeight };
        }
    }

    if (!source) {
        // Internal metadata normally carries the exact source dimensions. Keep
        // the last backend result as a defensive fallback for older saved state.
        if (
            executedGuide &&
            Number(executedGuide[1]) === Number(guideRef) &&
            runtime.resolvedWidth > 0 && runtime.resolvedHeight > 0
        ) {
            setResolutionMirrorValues(node, runtime, runtime.resolvedWidth, runtime.resolvedHeight);
            runtime.resolutionMirrorActive = true;
        }
        return;
    }

    const resolved = autoResolutionFromDimensions(
        source.width,
        source.height,
        Number(getWidget(node, "megapixels")?.value ?? DEFAULT_MEGAPIXELS),
    );
    if (!resolved) return;
    runtime.guideSourceWidth = Number(source.width);
    runtime.guideSourceHeight = Number(source.height);
    setResolutionMirrorValues(node, runtime, resolved.width, resolved.height);
    runtime.resolutionMirrorActive = true;
    node.graph?.setDirtyCanvas(true, true);
}

function wrapResolutionWidgetCallbacks(node, runtime) {
    if (!node || !runtime || runtime.resolutionCallbacksInstalled) return;
    runtime.resolutionCallbacksInstalled = true;

    const widthWidget = getWidget(node, "width");
    const heightWidget = getWidget(node, "height");
    const modeWidget = getWidget(node, "resolution_mode");
    const mpWidget = getWidget(node, "megapixels");

    const wrap = (widget, handler) => {
        if (!widget) return;
        const old = widget.callback;
        widget.callback = function (value) {
            const result = old ? old.apply(this, arguments) : undefined;
            handler(value);
            return result;
        };
    };

    wrap(widthWidget, (value) => {
        if (runtime.applyingResolutionMirror) return;
        if (continueVideoDescriptor(runtime?.state)) {
            requestAnimationFrame(() => syncResolutionMirror(node, runtime));
            return;
        }
        const mode = String(modeWidget?.value || "auto_from_ref");
        if (mode === "manual" || !hasAutoResolutionGuide(runtime)) {
            // Manual edits update the independent fallback geometry.
            runtime.projectResolutionLoaded = false;
            rememberManualResolution(
                node,
                runtime,
                Number(value || widthWidget?.value || runtime.manualWidth || 896),
                runtime.manualHeight,
            );
            invalidateForResolutionChange(node, runtime);
            persistManualResolutionFallback(node, runtime);
        } else {
            requestAnimationFrame(() => syncResolutionAndInvalidate(node, runtime));
        }
    });
    wrap(heightWidget, (value) => {
        if (runtime.applyingResolutionMirror) return;
        if (continueVideoDescriptor(runtime?.state)) {
            requestAnimationFrame(() => syncResolutionMirror(node, runtime));
            return;
        }
        const mode = String(modeWidget?.value || "auto_from_ref");
        if (mode === "manual" || !hasAutoResolutionGuide(runtime)) {
            runtime.projectResolutionLoaded = false;
            rememberManualResolution(
                node,
                runtime,
                runtime.manualWidth,
                Number(value || heightWidget?.value || runtime.manualHeight || 576),
            );
            invalidateForResolutionChange(node, runtime);
            persistManualResolutionFallback(node, runtime);
        } else {
            requestAnimationFrame(() => syncResolutionAndInvalidate(node, runtime));
        }
    });
    wrap(modeWidget, (value) => {
        if (continueVideoDescriptor(runtime?.state)) {
            requestAnimationFrame(() => syncResolutionMirror(node, runtime));
            return;
        }
        runtime.projectResolutionLoaded = false;
        const mode = String(value || modeWidget?.value || "auto_from_ref");
        if (mode === "auto_from_ref" && !runtime.resolutionMirrorActive) {
            rememberManualResolution(
                node,
                runtime,
                Number(widthWidget?.value || runtime.manualWidth || 896),
                Number(heightWidget?.value || runtime.manualHeight || 576),
            );
            // Auto without a usable reference keeps the current Manual geometry
            // as its fallback. Persist it in the native clips_json state before
            // any frontend rebuild/tab restoration can fall back to stale node
            // properties or schema defaults (896x576).
            persistManualResolutionFallback(node, runtime);
        }
        requestAnimationFrame(() => syncResolutionAndInvalidate(node, runtime));
    });
    wrap(mpWidget, () => {
        if (continueVideoDescriptor(runtime?.state)) {
            requestAnimationFrame(() => syncResolutionMirror(node, runtime));
            return;
        }
        // Compatibility guard for older runtimes that may still carry the
        // one-shot projectResolutionLoaded flag. Megapixels is an Auto-only
        // control, so an explicit edit releases that legacy lock.
        if (runtime.projectResolutionLoaded) {
            runtime.projectResolutionLoaded = false;
            setWidgetValue(node, "resolution_mode", "auto_from_ref");
        }
        requestAnimationFrame(() => syncResolutionAndInvalidate(node, runtime));
    });
}

// Nodes 2.0 (Vue) can render the native multiline STRING row before our
// onNodeCreated code gets a chance to touch the widget object. Hide that row
// pre-emptively with CSS, using the same proven strategy as ComfyUI_Stem_Mixer.
// MiniMaxH3Extender keeps clips_json + refs_json as native serialized textareas.
(function injectStateJsonHideRule() {
    if (document.getElementById("h3-extender-hide-state-json")) return;
    const style = document.createElement("style");
    style.id = "h3-extender-hide-state-json";
    style.textContent = `
        .lg-node-widget:has(> [node-type="${TARGET}"] > textarea),
        .lg-node-widget:has(button[data-testid="widget-select-default-trigger"][aria-label="generation_mode"]),
        .lg-node-widget:has([aria-label="motion_context"]),
        .lg-node-widget:has([name="motion_context"]),
        .lg-node-widget:has([aria-label="refine_enabled"]),
        .lg-node-widget:has([name="refine_enabled"]),
        .lg-node-widget:has([aria-label="refine_scale"]),
        .lg-node-widget:has([name="refine_scale"]),
        .lg-node-widget:has([aria-label="refine_steps"]),
        .lg-node-widget:has([name="refine_steps"]),
        .lg-node-widget:has([aria-label="refine_denoise"]),
        .lg-node-widget:has([name="refine_denoise"]) {
            display: none !important;
        }

        /* Prompt enhancement is driven by the timeline region: its mode, brief, system
           prompt, model indicator, constant refresh revision, one-shot approval carrier
           and the bulk seed toggle are hidden native rows in Nodes 2.0 too. The linked
           system-prompt/model widgets keep their graph links working. */
        .lg-node-widget:has(button[data-testid="widget-select-default-trigger"][aria-label="enhancement_mode"]),
        .lg-node-widget:has([aria-label="enhancement_mode"]),
        .lg-node-widget:has([name="enhancement_mode"]),
        .lg-node-widget:has([aria-label="scene_brief"]),
        .lg-node-widget:has([name="scene_brief"]),
        .lg-node-widget:has([aria-label="enhancement_system_prompt"]),
        .lg-node-widget:has([name="enhancement_system_prompt"]),
        .lg-node-widget:has([aria-label="enhancement_model"]),
        .lg-node-widget:has([name="enhancement_model"]),
        .lg-node-widget:has([aria-label="enhancement_refresh"]),
        .lg-node-widget:has([name="enhancement_refresh"]),
        .lg-node-widget:has([aria-label="enhancement_approval"]),
        .lg-node-widget:has([name="enhancement_approval"]),
        .lg-node-widget:has([aria-label="bulk_randomize_seeds"]),
        .lg-node-widget:has([name="bulk_randomize_seeds"]) {
            display: none !important;
        }

        /* Nodes 2.0 keeps native widget visibility in its Vue-side store, so
           changing only LiteGraph's live widget.hidden flag is not reactive.
           The Extender DOM root publishes the current mode as a per-node marker;
           these scoped rules hide only this node's context rows when Motion
           Context is inactive (Ref2VA Motion OFF) or irrelevant (FL2VA). */
        [data-node-id]:has([data-h3-hide-context-widgets="1"])
            .lg-node-widget:has([aria-label="context_length"]),
        [data-node-id]:has([data-h3-hide-context-widgets="1"])
            .lg-node-widget:has([name="context_length"]),
        [data-node-id]:has([data-h3-hide-context-widgets="1"])
            .lg-node-widget:has([aria-label="audio_context_length"]),
        [data-node-id]:has([data-h3-hide-context-widgets="1"])
            .lg-node-widget:has([name="audio_context_length"]) {
            display: none !important;
        }

        /* Clip 0 owns project geometry. While an existing-video continuation is
           active, hide the editable resolution controls in Nodes 2.0. Legacy
           receives the same visibility state through setNativeWidgetVisibility(). */
        [data-node-id]:has([data-h3-hide-resolution-widgets="1"])
            .lg-node-widget:has(button[data-testid="widget-select-default-trigger"][aria-label="resolution_mode"]),
        [data-node-id]:has([data-h3-hide-resolution-widgets="1"])
            .lg-node-widget:has([aria-label="resolution_mode"]),
        [data-node-id]:has([data-h3-hide-resolution-widgets="1"])
            .lg-node-widget:has([name="resolution_mode"]),
        [data-node-id]:has([data-h3-hide-resolution-widgets="1"])
            .lg-node-widget:has([aria-label="megapixels"]),
        [data-node-id]:has([data-h3-hide-resolution-widgets="1"])
            .lg-node-widget:has([name="megapixels"]),
        [data-node-id]:has([data-h3-hide-resolution-widgets="1"])
            .lg-node-widget:has([aria-label="width"]),
        [data-node-id]:has([data-h3-hide-resolution-widgets="1"])
            .lg-node-widget:has([name="width"]),
        [data-node-id]:has([data-h3-hide-resolution-widgets="1"])
            .lg-node-widget:has([aria-label="height"]),
        [data-node-id]:has([data-h3-hide-resolution-widgets="1"])
            .lg-node-widget:has([name="height"]) {
            display: none !important;
        }
    `;
    document.head.appendChild(style);
})();

function hideNativeWidget(node, widget) {
    if (!widget) return;

    // Modern Nodes 2.0 renders native widgets from its own Vue-side store. The
    // injected CSS above removes these rows from the DOM, and widget.hidden keeps
    // the serialized widget logically hidden. Do NOT replace computeSize or
    // computeLayoutSize here: Vue recalculates its WidgetGrid after a manual node
    // resize and those fake zero sizes make LiteGraph's following label positions
    // diverge from the actual Vue rows (notably resolution_mode).
    widget.hidden = true;
    if (globalThis.LiteGraph?.vueNodesMode === true) {
        node?.graph?.setDirtyCanvas(true, true);
        return;
    }

    // LiteGraph / Nodes 1.0: also remove the logical footprint but keep the
    // widget itself intact so workflow serialization continues to work.
    widget.computeSize = () => [0, -4];
    widget.computeLayoutSize = () => ({
        minWidth: 0,
        minHeight: 0,
        maxWidth: 0,
        maxHeight: 0,
    });

    // LiteGraph may recreate the textarea when the node leaves/re-enters the
    // viewport, so re-hide the actual legacy DOM element on every foreground
    // draw, exactly as Stem Mixer does for its state widget.
    const oldDrawForeground = node?.onDrawForeground;
    if (node) {
        node.onDrawForeground = function (ctx) {
            if (oldDrawForeground) oldDrawForeground.apply(this, arguments);
            const inputEl = widget.inputEl;
            if (inputEl) {
                if (inputEl.style.display !== "none") inputEl.style.display = "none";
                const parent = inputEl.parentElement;
                if (parent && parent.style.display !== "none") {
                    parent.style.display = "none";
                }
            }
        };
    }
}


function setNativeWidgetVisibility(node, widget, visible) {
    if (!widget) return;
    if (!Object.prototype.hasOwnProperty.call(widget, "__h3OriginalComputeSize")) {
        widget.__h3OriginalComputeSize = widget.computeSize;
        widget.__h3OriginalComputeLayoutSize = widget.computeLayoutSize;
    }

    const nodes2 = globalThis.LiteGraph?.vueNodesMode === true;
    widget.hidden = !visible;

    if (nodes2) {
        // Nodes 2.0 owns the visible native rows in Vue. The scoped CSS rule
        // handles the actual DOM-row removal when context widgets are inactive,
        // while widget.hidden keeps LiteGraph's canvas/widget layout in agreement.
        // Never replace computeSize/computeLayoutSize here: doing so makes the
        // LiteGraph label positions diverge from the Vue controls after a mode
        // change (resolution_mode text one row too low + a phantom gap).
        if (widget.__h3OriginalComputeSize !== undefined) widget.computeSize = widget.__h3OriginalComputeSize;
        else delete widget.computeSize;
        if (widget.__h3OriginalComputeLayoutSize !== undefined) widget.computeLayoutSize = widget.__h3OriginalComputeLayoutSize;
        else delete widget.computeLayoutSize;
        node?.graph?.setDirtyCanvas(true, true);
        return;
    }

    // Legacy LiteGraph still needs the historical zero-footprint sizing plus
    // direct DOM hiding because there is no Vue row for the CSS rule to remove.
    if (visible) {
        if (widget.__h3OriginalComputeSize !== undefined) widget.computeSize = widget.__h3OriginalComputeSize;
        else delete widget.computeSize;
        if (widget.__h3OriginalComputeLayoutSize !== undefined) widget.computeLayoutSize = widget.__h3OriginalComputeLayoutSize;
        else delete widget.computeLayoutSize;
        const inputEl = widget.inputEl;
        if (inputEl) {
            inputEl.style.display = "";
            if (inputEl.parentElement) inputEl.parentElement.style.display = "";
        }
    } else {
        widget.computeSize = () => [0, -4];
        widget.computeLayoutSize = () => ({
            minWidth: 0,
            minHeight: 0,
            maxWidth: 0,
            maxHeight: 0,
        });
        const inputEl = widget.inputEl;
        if (inputEl) {
            inputEl.style.display = "none";
            if (inputEl.parentElement) inputEl.parentElement.style.display = "none";
        }
    }
    node?.graph?.setDirtyCanvas(true, true);
}

function syncModeSpecificNativeWidgets(node, runtime) {
    // Context lengths only affect causal Ref2VA Motion Context. They stay hidden
    // in FL2VA and in independent Ref2VA, while their saved values are preserved.
    const causalRef2va = String(runtime?.state?.generation_mode || "ref2va") === "ref2va"
        && runtime?.state?.motion_context !== false;

    // Nodes 2.0 does not react to a late mutation of the LiteGraph widget's
    // hidden flag because its native rows are rendered from a separate Vue-side
    // widget store. Publish the same state on our per-node DOM root; the scoped
    // CSS above then removes exactly the two native context rows for this node.
    // Legacy keeps using setNativeWidgetVisibility() below unchanged.
    const sourceLocked = Boolean(activeContinueVideoDescriptor(runtime));
    if (runtime?.root) {
        runtime.root.dataset.h3HideContextWidgets = causalRef2va ? "0" : "1";
        runtime.root.dataset.h3HideResolutionWidgets = sourceLocked ? "1" : "0";
    }

    setNativeWidgetVisibility(node, runtime?.contextLengthWidget, causalRef2va);
    setNativeWidgetVisibility(node, runtime?.audioContextLengthWidget, causalRef2va);
    for (const name of ["resolution_mode", "megapixels", "width", "height"]) {
        setNativeWidgetVisibility(node, getWidget(node, name), !sourceLocked);
    }
}

function domWidgetRenderMode(element) {
    // ComfyUI exposes the renderer state on LiteGraph.vueNodesMode. Use that
    // as the authority, but wait while the DOM widget is being re-parented so
    // we never apply Legacy sizing with a stale Vue last_y (or vice versa).
    const LG = globalThis.LiteGraph;
    const hasModeFlag = typeof LG?.vueNodesMode === "boolean";
    if (!element?.isConnected) return "pending";

    const insideVueRow = Boolean(element.closest?.(".lg-node-widget"));
    if (hasModeFlag) {
        if (LG.vueNodesMode && !insideVueRow) return "pending";
        if (!LG.vueNodesMode && insideVueRow) return "pending";
        return LG.vueNodesMode ? "nodes2" : "legacy";
    }

    // Older frontends may not expose vueNodesMode; fall back to the wrapper.
    return insideVueRow ? "nodes2" : "legacy";
}


function setLegacyExtenderWidgetFullWidth(runtime, enabled) {
    const widget = runtime?.domWidget;
    if (!widget) return;

    if (enabled) {
        if (runtime.legacyWidthPinInstalled) return;
        try {
            runtime.legacyWidthOwnDescriptor = Object.getOwnPropertyDescriptor(widget, "width") || null;
            Object.defineProperty(widget, "width", {
                configurable: true,
                enumerable: runtime.legacyWidthOwnDescriptor?.enumerable ?? true,
                get: () => undefined,
                set: () => {},
            });
            runtime.legacyWidthPinInstalled = true;
        } catch (_) {
            // Best-effort workaround for the upstream Legacy DOM-widget width bug.
        }
        return;
    }

    if (!runtime.legacyWidthPinInstalled) return;
    try {
        const previous = runtime.legacyWidthOwnDescriptor;
        if (previous) Object.defineProperty(widget, "width", previous);
        else delete widget.width;
    } catch (_) {}
    runtime.legacyWidthPinInstalled = false;
    runtime.legacyWidthOwnDescriptor = null;
}

function obviouslyPoisonedHeight(height, minimumHeight) {
    const h = Number(height);
    if (!Number.isFinite(h) || h <= 0) return false;
    return h > Math.max(1800, Number(minimumHeight || 0) * 3);
}

function invalidateFrom(state, index) {
    for (let i = Math.max(0, index); i < state.clips.length; i++) {
        state.clips[i].validated = false;
    }
}

function currentResolutionFromWidgets(node) {
    const widthInput = node?.inputs?.find((input) => input?.name === "width");
    const heightInput = node?.inputs?.find((input) => input?.name === "height");
    if (widthInput?.link != null || heightInput?.link != null) return null;

    const width = Number(getWidget(node, "width")?.value || 0);
    const height = Number(getWidget(node, "height")?.value || 0);
    if (!(width > 0) || !(height > 0)) return null;
    return effectiveManualResolution(width, height);
}

function invalidateForResolutionChange(node, runtime) {
    if (!node || !runtime?.state) return false;
    const expected = runtime.expectedResolution;
    const current = currentResolutionFromWidgets(node);
    if (!expected || !current) return false;

    const expectedW = Number(expected.width || 0);
    const expectedH = Number(expected.height || 0);
    if (!(expectedW > 0) || !(expectedH > 0)) return false;
    if (current.width === expectedW && current.height === expectedH) return false;

    const hadValidated = runtime.state.clips.some((clip) => Boolean(clip?.validated));
    const hadCached = Number(runtime.cachedCount || 0) > 0;

    // Once the requested geometry differs from the cache/project geometry,
    // every latent in that chain is incompatible. Reflect that immediately in
    // the cards instead of waiting for the backend to discover it at Queue.
    for (const clip of runtime.state.clips) clip.validated = false;
    runtime.validatedCount = 0;
    runtime.cachedCount = 0;
    runtime.computedIndices = new Set();
    runtime.computedClipIds = new Set();
    runtime.checkpointActive = false;
    runtime.checkpointInterrupted = false;
    runtime.checkpointSnapshotCount = 0;
    runtime.resolutionInvalidated = true;
    runtime.statusText =
        `Resolution changed: ${expectedW}x${expectedH} → ${current.width}x${current.height} | ` +
        `clips invalidated; cache resets on next run`;

    if (hadValidated || hadCached) updateHidden(node, runtime);
    render(node, runtime);
    node.graph?.setDirtyCanvas(true, true);
    return hadValidated || hadCached;
}

function syncResolutionAndInvalidate(node, runtime) {
    syncResolutionMirror(node, runtime);
    invalidateForResolutionChange(node, runtime);
}


function advanceSeedAfterGenerate(clip) {
    const mode = String(clip?.seed_mode || "randomize");
    const max = Number.MAX_SAFE_INTEGER;
    const current = Math.max(0, Math.min(max, Math.trunc(Number(clip?.seed || 0))));

    if (mode === "randomize") {
        let next = randomSeed();
        // Extremely unlikely, but never leave the node cache-identical.
        if (next === current) next = (current + 1) % (max + 1);
        clip.seed = next;
    } else if (mode === "increment") {
        clip.seed = current >= max ? 0 : current + 1;
    } else if (mode === "decrement") {
        clip.seed = current <= 0 ? max : current - 1;
    }
    // fixed deliberately does nothing.
}

// The bulk override rolls a fresh seed for one non-validated clip regardless of its own
// policy; the stored `seed_mode` is never modified, so Off restores the per-clip policy.
function rollBulkSeed(clip) {
    const max = Number.MAX_SAFE_INTEGER;
    const current = Math.max(0, Math.min(max, Math.trunc(Number(clip?.seed || 0))));
    let next = randomSeed();
    if (next === current) next = (current + 1) % (max + 1);
    clip.seed = next;
}

// A clip with an existing checkpoint is answered by that checkpoint as long as its own
// provenance (prompt, references, seed) still matches. An approval therefore leaves such a
// clip's seed alone, which is what keeps an unchanged peer cache-identical across a one-clip
// re-approval.
function enhancementClipHasCheckpoint(runtime, clip) {
    const id = String(clip?.id ?? "");
    if (!id) return false;
    if (clip?.validated) return true;
    if (runtime?.cachedClipIds instanceof Set && runtime.cachedClipIds.has(id)) return true;
    if (runtime?.computedClipIds instanceof Set && runtime.computedClipIds.has(id)) return true;
    return false;
}

// One admission snapshot per admitted submission, kept beside the in-flight registry. Each
// non-validated clip records its pre-submission seed, the seed the submission then rolled
// (`rolled`), and its policy. Completion and terminal failure restore `seed` only for a clip
// whose current value is still this submission's own `rolled` value: a rollback therefore
// applies to its own submission and can never rewind a newer admission.
const ENHANCEMENT_MAX_SEED_ADMISSIONS = 8;

function seedAdmissionList(runtime) {
    if (!runtime) return [];
    if (!Array.isArray(runtime.seedAdmissions)) runtime.seedAdmissions = [];
    return runtime.seedAdmissions;
}

function currentSeedTimeline(runtime) {
    return String(runtime?.state?.generation_mode || "ref2va") === "fl2va" ? "fl2va" : "ref2va";
}

// Snapshot the active timeline's non-validated seeds *before* this submission changes any
// of them. A roll inherits the genuinely pre-submission value from an older outstanding
// admission whose rolled value is exactly this submission's starting value, so a chain of
// outstanding renders still rolls back to the seed the first of them replaced.
//
// `preSerialization` records whether the seeds were changed *before* the host serialized
// (the bulk override's fresh-epoch roll) or after it (the per-clip policy advance). It
// tells a stopped run which value the clip actually rendered with, so a resume can reuse it.
function recordSeedAdmission(runtime, options = {}) {
    if (!runtime?.state) return null;
    const mode = currentSeedTimeline(runtime);
    const clips = new Map();
    for (const clip of runtime.state.clips || []) {
        if (clip?.validated) continue;
        const seed = Math.max(0, Math.min(Number.MAX_SAFE_INTEGER, Math.trunc(Number(clip.seed || 0))));
        clips.set(String(clip.id ?? ""), {
            seed,
            seed_mode: String(clip.seed_mode || "randomize"),
            rolled: seed,
        });
    }
    const list = seedAdmissionList(runtime);
    for (const previous of list) {
        if (String(previous?.mode) !== mode || !(previous.clips instanceof Map)) continue;
        for (const [clipId, saved] of clips) {
            const older = previous.clips.get(clipId);
            if (!older) continue;
            if (String(older.seed_mode) !== String(saved.seed_mode)) continue;
            if (Number(older.rolled) !== Number(saved.seed)) continue;
            saved.seed = Number(older.seed);
        }
    }
    const admission = { mode, clips, preSerialization: Boolean(options.preSerialization) };
    list.push(admission);
    while (list.length > ENHANCEMENT_MAX_SEED_ADMISSIONS) list.shift();
    return admission;
}

// Seal the snapshot with the values this submission actually prepared for serialization.
function sealSeedAdmission(runtime, admission) {
    if (!runtime?.state || !admission || !(admission.clips instanceof Map)) return false;
    for (const clip of runtime.state.clips || []) {
        if (clip?.validated) continue;
        const saved = admission.clips.get(String(clip.id ?? ""));
        if (!saved) continue;
        if (String(saved.seed_mode) !== String(clip.seed_mode || "randomize")) continue;
        saved.rolled = Math.max(0, Math.min(Number.MAX_SAFE_INTEGER, Math.trunc(Number(clip.seed || 0))));
    }
    return true;
}

// The oldest outstanding admission of one timeline belongs to the oldest outstanding
// submission of that timeline: consume it when that submission settles.
function takeSeedAdmission(runtime, mode = currentSeedTimeline(runtime)) {
    const list = seedAdmissionList(runtime);
    for (let index = 0; index < list.length; index += 1) {
        const admission = list[index];
        if (!admission || !(admission.clips instanceof Map)) {
            list.splice(index, 1);
            index -= 1;
            continue;
        }
        if (String(admission.mode) !== String(mode)) continue;
        list.splice(index, 1);
        return admission;
    }
    return null;
}

// Restore one admission (a failed execution, an interrupted stretch or a blocked payload
// earned no advance at all). Only a clip this submission rolled is restored.
function restoreSeedAdmissionSnapshot(runtime, admission) {
    if (!runtime?.state || !admission || !(admission.clips instanceof Map)) return false;
    let changed = false;
    for (const clip of runtime.state.clips || []) {
        if (clip?.validated) continue;
        const saved = admission.clips.get(String(clip.id ?? ""));
        if (!saved || String(saved.seed_mode) !== String(clip.seed_mode || "randomize")) continue;
        if (Number(clip.seed) !== Number(saved.rolled)) continue;
        if (Number(clip.seed) !== Number(saved.seed)) {
            clip.seed = Number(saved.seed);
            changed = true;
        }
    }
    return changed;
}

// Terminal settle of one timeline's oldest outstanding admission.
function restoreSeedAdmission(runtime) {
    const admission = takeSeedAdmission(runtime, currentSeedTimeline(runtime));
    if (!admission) return false;
    return restoreSeedAdmissionSnapshot(runtime, admission);
}

// The admission the submission currently being serialized prepared in beforeQueued. When
// that submission never reaches the host's afterQueued (a rejected or failed POST), this is
// the snapshot its own rollback applies to — never another submission's.
function restorePendingSeedAdmission(runtime) {
    const admission = runtime?.seedAdmissionPending || null;
    if (runtime) runtime.seedAdmissionPending = null;
    if (!admission) return false;
    const list = seedAdmissionList(runtime);
    const index = list.indexOf(admission);
    if (index >= 0) list.splice(index, 1);
    return restoreSeedAdmissionSnapshot(runtime, admission);
}

function cardStatus(node, runtime, clip, index) {
    const activeIndex = Number(runtime.activeClipIndex);
    const activePhase = String(runtime.activePhase || "");
    const runActive = ["preparing", "sampling", "refining", "complete"].includes(activePhase);

    if (activeIndex === index && runActive) {
        return "rendering";
    }

    const randomAccess = randomAccessMode(runtime.state);
    const cached = randomAccess
        ? runtime.cachedClipIds?.has(String(clip.id))
        : index < Number(runtime.cachedCount || 0);
    if (clip.validated && cached) return "validated";
    const computed = randomAccess
        ? runtime.computedClipIds?.has(String(clip.id))
        : runtime.computedIndices?.has(index);
    if (computed && cached) return "computed";

    // Ref2VA Motion OFF Full Batch follows the same live progression semantics
    // expected from the random-access batch UI: only the clip immediately before
    // the active one is the transient NEXT card. Do not derive NEXT from the
    // first unvalidated clip while the batch is running, otherwise it remains
    // stuck on Clip 1 for the entire run because Full Batch does not validate
    // cards as it progresses. Persisted COMPUTED/VALIDATED states above always
    // win, so a resumed interrupted checkpoint remains truthful.
    const ref2vaIndependentFullBatch =
        ref2vaIndependentMode(runtime.state)
        && String(getWidget(node, "run_mode")?.value || "clip_by_clip") === "full_batch";
    if (ref2vaIndependentFullBatch && runActive && activeIndex >= 0) {
        if (index === activeIndex - 1) return "current";
        if (cached) return "cached";
        return "future";
    }

    const firstOpen = runtime.state.clips.findIndex((c) => !c.validated);
    if (index === firstOpen) return cached ? "candidate" : "current";
    if (cached) return "cached";
    return "future";
}

function snapshotModeValidation(runtime, mode = null, motionContext = null) {
    if (!runtime?.state) return;
    if (!runtime.modeValidationState) runtime.modeValidationState = {};
    const key = mode == null
        ? validationStateKey(runtime.state)
        : validationStateKey(mode, motionContext ?? runtime.state?.motion_context);
    runtime.modeValidationState[key] = new Map(
        (runtime.state.clips || []).map((clip) => [String(clip.id), Boolean(clip.validated)])
    );
    if (!runtime.modeValidationOrder) runtime.modeValidationOrder = {};
    runtime.modeValidationOrder[key] = (runtime.state.clips || []).map((clip) => String(clip.id));
}

function restoreModeValidation(runtime, mode = null, motionContext = null) {
    const key = mode == null
        ? validationStateKey(runtime.state)
        : validationStateKey(mode, motionContext ?? runtime.state?.motion_context);
    const saved = runtime?.modeValidationState?.[key];
    if (!(saved instanceof Map)) return false;
    const causalRef2va = key === "ref2va_motion";
    if (causalRef2va) {
        const savedOrder = Array.isArray(runtime?.state?.causal_lineage) && runtime.state.causal_lineage.length
            ? runtime.state.causal_lineage.map(String)
            : (Array.isArray(runtime?.modeValidationOrder?.[key]) ? runtime.modeValidationOrder[key] : []);
        const currentOrder = (runtime.state?.clips || []).map((clip) => String(clip.id));
        let commonPrefix = 0;
        while (
            commonPrefix < savedOrder.length
            && commonPrefix < currentOrder.length
            && String(savedOrder[commonPrefix]) === String(currentOrder[commonPrefix])
        ) commonPrefix += 1;
        for (let i = 0; i < (runtime.state?.clips || []).length; i++) {
            const clip = runtime.state.clips[i];
            clip.validated = i < commonPrefix && Boolean(saved.get(String(clip.id)));
        }
    } else {
        for (const clip of runtime.state?.clips || []) {
            clip.validated = Boolean(saved.get(String(clip.id)));
        }
    }
    return true;
}

function seedModeValidationFromCurrent(runtime, mode, motionContext, clips = null) {
    if (!runtime?.state) return;
    if (!runtime.modeValidationState) runtime.modeValidationState = {};
    const key = validationStateKey(mode, motionContext);
    const sourceClips = Array.isArray(clips) ? clips : (runtime.state?.clips || []);
    runtime.modeValidationState[key] = new Map(
        sourceClips.map((clip) => [String(clip?.id || ""), Boolean(clip?.validated)])
    );
    if (!runtime.modeValidationOrder) runtime.modeValidationOrder = {};
    runtime.modeValidationOrder[key] = sourceClips.map((clip) => String(clip?.id || ""));
}

async function bootstrapRef2vaMotionToggleCache(node, runtime, nextMotionContext) {
    if (!node || !runtime?.state) return { ok: false, bootstrapped: false, found: false };
    if (String(runtime.state?.generation_mode || "ref2va") !== "ref2va") {
        return { ok: false, bootstrapped: false, found: false };
    }
    const body = {
        owner_id: String(node.id),
        generation_mode: "ref2va",
        source_motion_context: runtime.state?.motion_context !== false,
        target_motion_context: nextMotionContext !== false,
        clips: (runtime.state?.clips || []).map((clip) => ({
            id: String(clip?.id || ""),
            validated: Boolean(clip?.validated),
        })),
    };
    try {
        const response = await fetch(api.apiURL("/h3_extender/bootstrap_ref2va_motion_cache"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok) {
            return { ok: false, bootstrapped: false, found: false, error: payload?.error || `Bootstrap failed (${response.status})` };
        }
        return payload;
    } catch (error) {
        return { ok: false, bootstrapped: false, found: false, error: String(error?.message || error) };
    }
}

function explicitGenerationModeFromStateJson(raw) {
    if (typeof raw !== "string" || !raw.trim()) return "";
    try {
        const parsed = JSON.parse(raw);
        if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") return "";
        if (!Object.prototype.hasOwnProperty.call(parsed, "generation_mode")) return "";
        const mode = String(parsed.generation_mode || "").toLowerCase();
        return mode === "fl2va" || mode === "ref2va" ? mode : "";
    } catch (_) {
        return "";
    }
}

function explicitMotionContextFromStateJson(raw) {
    if (typeof raw !== "string" || !raw.trim()) return null;
    try {
        const parsed = JSON.parse(raw);
        if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") return null;
        if (!Object.prototype.hasOwnProperty.call(parsed, "motion_context")) return null;
        return boolValue(parsed.motion_context, true);
    } catch (_) {
        return null;
    }
}

function persistentMotionContext(node, raw = "") {
    const explicit = explicitMotionContextFromStateJson(raw);
    if (explicit !== null) return explicit;
    return boolValue(getWidget(node, "motion_context")?.value, true);
}

function persistentGenerationMode(node, raw = "") {
    // Both sources below are native ComfyUI widgets and are therefore restored
    // by LGraphNode.configure(). clips_json is preferred for compatibility with
    // workflows saved before the trailing generation_mode combo existed.
    const explicit = explicitGenerationModeFromStateJson(raw);
    if (explicit) return explicit;
    const widgetMode = String(getWidget(node, "generation_mode")?.value || "").toLowerCase();
    return widgetMode === "fl2va" ? "fl2va" : "ref2va";
}

function captureNativeWorkflowState(node, runtime = null) {
    // Custom DOM buttons mutate hidden native widgets on `click`, but Nodes 2.0
    // captures normal UI edits on the preceding `mouseup`. Without an explicit
    // post-mutation capture, ChangeTracker.activeState can therefore lag one
    // interaction behind the canvas and a quick refresh can restore the old mode.
    if (runtime?.hydrating || isH3GraphConfiguring()) return false;
    try {
        const workflow = app?.extensionManager?.workflow?.activeWorkflow;
        const tracker = workflow?.changeTracker;
        if (!tracker) return false;
        if (typeof tracker.captureCanvasState === "function") {
            tracker.captureCanvasState();
            return true;
        }
        // Compatibility fallback for older frontends.
        if (typeof tracker.checkState === "function") {
            tracker.checkState();
            return true;
        }
    } catch (_) {}
    return false;
}

function notifyWorkflowChanged(node, runtime = null) {
    const graph = node?.graph || app.graph;
    // Never mark the graph changed while ComfyUI is hydrating/configuring this
    // node from an existing workflow. Doing so can make the frontend serialize
    // the temporary schema defaults before the saved widgets have finished
    // restoring; a second browser refresh would then load that poisoned snapshot.
    if (runtime?.hydrating || isH3GraphConfiguring()) {
        graph?.setDirtyCanvas?.(true, true);
        return;
    }
    // setDirtyCanvas() only repaints. graph.change() is the actual LiteGraph /
    // Nodes 2.0 mutation notification used for genuine custom-DOM edits.
    try { graph?.change?.(); } catch (_) {}
    graph?.setDirtyCanvas?.(true, true);
}

function updateHidden(node, runtime) {
    snapshotModeValidation(runtime);
    const raw = serializeState(runtime.state);
    runtime.jsonWidget.value = raw;
    if (runtime.generationModeWidget) {
        runtime.generationModeWidget.value = runtime.state?.generation_mode === "fl2va" ? "fl2va" : "ref2va";
    }
    if (runtime.motionContextWidget) {
        runtime.motionContextWidget.value = runtime.state?.motion_context !== false;
    }
    notifyWorkflowChanged(node, runtime);
}

function updateRefsHidden(node, runtime) {
    if (!runtime?.refsWidget) return;
    runtime.refsState.refs = normalizeRefsArray(runtime.refsState?.refs || []);
    runtime.refsWidget.value = serializeRefsState(runtime.refsState);
    notifyWorkflowChanged(node, runtime);
}

function handleReferenceChange(node, runtime, message = "Image references changed") {
    if (!node || !runtime?.state) return;

    // Reference edits are deliberately user-controlled. Do not infer any
    // Ref-to-Clip relationship and do not change validation automatically.
    updateRefsHidden(node, runtime);
    markEnhancementChanged(runtime, "clips/references");

    // Auto resolution still follows the active guide ref. If the ref edit changes
    // the effective geometry, the existing resolution safety rule necessarily
    // invalidates the whole latent chain; that is independent of ref semantics.
    syncResolutionAndInvalidate(node, runtime);

    if (!runtime.resolutionInvalidated) {
        runtime.statusText = `${message} | validations unchanged`;
        render(node, runtime);
    }
}

function openReferenceEditor(node, runtime, slotIndex, ref, target = null) {
    if (!ref?.id || !node || !runtime) return;
    const targetKind = String(target?.kind || "");
    const isFrame = Boolean(target && ["first", "last", "guide"].includes(targetKind));
    const isLocalPicture = Boolean(target && targetKind === "local_picture");
    const frameClipIndex = isFrame ? Number(target.clipIndex) : -1;
    const frameKind = isFrame ? targetKind : "";
    const frameGuideIndex = frameKind === "guide" ? Number(target?.guideIndex) : -1;
    const localClipIndex = isLocalPicture ? Number(target.clipIndex) : -1;
    const localSlot = isLocalPicture ? Number(target.slot) : -1;
    const frameKindLabel = frameKind === "first"
        ? "First frame"
        : frameKind === "last"
            ? "Last frame"
            : `Guide ${Number.isInteger(frameGuideIndex) && frameGuideIndex >= 0 ? frameGuideIndex + 1 : 1}`;
    const frameLabel = isFrame
        ? `Clip ${frameClipIndex + 1} ${frameKindLabel}`
        : isLocalPicture
            ? `Clip ${localClipIndex + 1} Picture ${localSlot}`
            : `Ref ${slotIndex + 1}`;
    const defaultName = isFrame
        ? (frameKind === "guide"
            ? `clip_${frameClipIndex + 1}_guide_${Math.max(0, frameGuideIndex) + 1}.png`
            : `clip_${frameClipIndex + 1}_${frameKind}.png`)
        : isLocalPicture
            ? `clip_${localClipIndex + 1}_picture_${localSlot}.png`
            : `ref_${slotIndex + 1}.png`;
    if (projectBusy(runtime) || runtime.refBusy || runtime.projectOperationBusy) {
        alert("Wait for the current clip generation to finish before editing a reference image.");
        return;
    }

    const overlay = document.createElement("div");
    overlay.style.position = "fixed";
    overlay.style.inset = "0";
    overlay.style.zIndex = "100000";
    overlay.style.background = "rgba(0,0,0,.86)";
    overlay.style.display = "flex";
    overlay.style.alignItems = "center";
    overlay.style.justifyContent = "center";
    overlay.style.padding = "24px";
    overlay.style.boxSizing = "border-box";

    const panel = document.createElement("div");
    panel.style.width = "min(1180px, 94vw)";
    panel.style.height = "min(820px, 92vh)";
    panel.style.minWidth = "0";
    panel.style.minHeight = "0";
    panel.style.display = "flex";
    panel.style.flexDirection = "column";
    panel.style.background = "#191919";
    panel.style.border = "1px solid rgba(255,255,255,.18)";
    panel.style.borderRadius = "10px";
    panel.style.boxShadow = "0 18px 60px rgba(0,0,0,.65)";
    panel.style.overflow = "hidden";
    overlay.appendChild(panel);

    const header = document.createElement("div");
    header.style.display = "flex";
    header.style.alignItems = "center";
    header.style.justifyContent = "space-between";
    header.style.gap = "12px";
    header.style.padding = "10px 12px";
    header.style.borderBottom = "1px solid rgba(255,255,255,.12)";

    const title = document.createElement("div");
    title.textContent = `Reference Editor — ${frameLabel}`;
    title.style.fontWeight = "650";
    title.style.fontSize = "13px";
    title.style.overflow = "hidden";
    title.style.textOverflow = "ellipsis";
    title.style.whiteSpace = "nowrap";
    title.title = ref.original_name || frameLabel;

    const closeButton = document.createElement("button");
    closeButton.textContent = "×";
    closeButton.title = "Close";
    closeButton.style.width = "28px";
    closeButton.style.minWidth = "28px";
    closeButton.style.height = "26px";
    closeButton.style.padding = "0";
    closeButton.style.fontSize = "18px";
    header.append(title, closeButton);
    panel.appendChild(header);

    const body = document.createElement("div");
    body.style.flex = "1 1 auto";
    body.style.minHeight = "0";
    body.style.minWidth = "0";
    body.style.display = "flex";
    body.style.gap = "0";
    panel.appendChild(body);

    const previewWrap = document.createElement("div");
    previewWrap.style.flex = "1 1 auto";
    previewWrap.style.minWidth = "0";
    previewWrap.style.minHeight = "0";
    previewWrap.style.display = "flex";
    previewWrap.style.alignItems = "center";
    previewWrap.style.justifyContent = "center";
    previewWrap.style.padding = "14px";
    previewWrap.style.boxSizing = "border-box";
    previewWrap.style.background = "#0f0f0f";

    const image = document.createElement("img");
    const sourceRef = { ...ref, id: ref.source_id || ref.id };
    image.src = refImageUrl(sourceRef);
    image.alt = ref.original_name || "Reference image";
    image.style.maxWidth = "100%";
    image.style.maxHeight = "100%";
    image.style.objectFit = "contain";
    image.style.borderRadius = "6px";
    image.style.boxShadow = "0 8px 30px rgba(0,0,0,.45)";
    image.draggable = false;
    previewWrap.appendChild(image);
    body.appendChild(previewWrap);

    const controls = document.createElement("div");
    controls.style.flex = "0 0 235px";
    controls.style.width = "235px";
    controls.style.boxSizing = "border-box";
    controls.style.padding = "14px";
    controls.style.borderLeft = "1px solid rgba(255,255,255,.12)";
    controls.style.display = "flex";
    controls.style.flexDirection = "column";
    controls.style.gap = "12px";
    controls.style.overflowY = "auto";
    body.appendChild(controls);

    const makeControl = (labelText) => {
        const wrap = document.createElement("div");
        wrap.style.display = "block";
        wrap.style.fontSize = "11px";
        wrap.style.fontWeight = "600";

        const headerRow = document.createElement("div");
        headerRow.style.display = "flex";
        headerRow.style.alignItems = "center";
        headerRow.style.justifyContent = "space-between";
        headerRow.style.gap = "8px";
        headerRow.style.marginBottom = "4px";

        const label = document.createElement("div");
        label.textContent = labelText;

        const number = document.createElement("input");
        number.type = "number";
        number.min = "0";
        number.max = "200";
        number.step = "1";
        number.value = "100";
        number.style.width = "58px";
        number.style.boxSizing = "border-box";
        number.style.padding = "3px 5px";
        number.style.borderRadius = "5px";
        number.style.border = "1px solid rgba(255,255,255,.18)";
        number.style.background = "rgba(0,0,0,.28)";
        number.style.color = "inherit";
        number.style.textAlign = "right";

        const slider = document.createElement("input");
        slider.type = "range";
        slider.min = "0";
        slider.max = "200";
        slider.step = "1";
        slider.value = "100";
        slider.style.width = "100%";
        slider.style.margin = "0";
        slider.style.padding = "0";
        slider.style.boxSizing = "border-box";
        slider.title = `${labelText}: 100`;

        headerRow.append(label, number);
        wrap.append(headerRow, slider);
        controls.appendChild(wrap);
        return { slider, number, labelText };
    };

    const saturation = makeControl("Saturation (%)");
    const contrast = makeControl("Contrast (%)");
    const brightness = makeControl("Brightness (%)");

    const help = document.createElement("div");
    help.textContent = "100 = original image. Edits are always calculated from the initially loaded reference, so Reset truly restores the original pixels.";
    help.style.fontSize = "10px";
    help.style.lineHeight = "1.35";
    help.style.opacity = ".66";
    controls.appendChild(help);

    const spacer = document.createElement("div");
    spacer.style.flex = "1 1 auto";
    controls.appendChild(spacer);

    const buttons = document.createElement("div");
    buttons.style.display = "grid";
    buttons.style.gridTemplateColumns = "1fr 1fr";
    buttons.style.gap = "7px";

    const reset = document.createElement("button");
    reset.textContent = "Reset";
    const cancel = document.createElement("button");
    cancel.textContent = "Cancel";
    const apply = document.createElement("button");
    apply.textContent = "Apply";
    apply.style.gridColumn = "1 / -1";
    apply.style.fontWeight = "650";
    buttons.append(reset, cancel, apply);
    controls.appendChild(buttons);

    const numericValue = (control) => {
        const value = Number(control.slider.value);
        if (!Number.isFinite(value)) return 100;
        return Math.min(200, Math.max(0, value));
    };

    const setControlValue = (control, value) => {
        const parsed = Number(value);
        const clamped = Number.isFinite(parsed) ? Math.min(200, Math.max(0, parsed)) : 100;
        const text = String(Math.round(clamped));
        control.slider.value = text;
        control.number.value = text;
        control.slider.title = `${control.labelText}: ${text}`;
    };

    setControlValue(saturation, ref.saturation ?? 100);
    setControlValue(contrast, ref.contrast ?? 100);
    setControlValue(brightness, ref.brightness ?? 100);

    const updatePreview = () => {
        const b = numericValue(brightness);
        const c = numericValue(contrast);
        const sat = numericValue(saturation);
        image.style.filter = `brightness(${b}%) contrast(${c}%) saturate(${sat}%)`;
    };
    for (const control of [saturation, contrast, brightness]) {
        control.slider.addEventListener("input", () => {
            control.number.value = control.slider.value;
            control.slider.title = `${control.labelText}: ${control.slider.value}`;
            updatePreview();
        });
        control.number.addEventListener("input", () => {
            const value = Number(control.number.value);
            if (Number.isFinite(value)) {
                setControlValue(control, value);
                updatePreview();
            }
        });
        control.number.addEventListener("change", () => {
            setControlValue(control, control.number.value);
            updatePreview();
        });
    }
    updatePreview();

    let closed = false;
    const close = () => {
        if (closed) return;
        closed = true;
        window.removeEventListener("keydown", onKey);
        overlay.remove();
    };
    const onKey = (event) => {
        if (event.key === "Escape") close();
    };
    closeButton.addEventListener("click", close);
    cancel.addEventListener("click", close);
    // Treat this as an explicit dialog: clicking the dimmed background must
    // not close it while the user is managing several references. Finish with
    // the Validate button (or use the small × as a quick close).
    overlay.addEventListener("click", (event) => {
        if (event.target === overlay) {
            event.preventDefault();
            event.stopPropagation();
        }
    });
    panel.addEventListener("click", (event) => event.stopPropagation());
    window.addEventListener("keydown", onKey);

    reset.addEventListener("click", () => {
        setControlValue(saturation, 100);
        setControlValue(contrast, 100);
        setControlValue(brightness, 100);
        updatePreview();
    });

    apply.addEventListener("click", async () => {
        if (projectBusy(runtime) || runtime.refBusy || runtime.projectOperationBusy) {
            alert("Wait for the current clip generation to finish before editing a reference image.");
            return;
        }
        apply.disabled = true;
        reset.disabled = true;
        cancel.disabled = true;
        runtime.refBusy = true;
        runtime.statusText = `Applying ${frameLabel} adjustments…`;
        render(node, runtime);
        try {
            const response = await fetch(api.apiURL("/h3_extender/ref/edit"), {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    ref_id: ref.id,
                    source_id: ref.source_id || ref.id,
                    original_name: ref.original_name || defaultName,
                    saturation: numericValue(saturation),
                    contrast: numericValue(contrast),
                    brightness: numericValue(brightness),
                    external_signature: ref.external_signature || "",
                }),
            });
            const payload = await response.json().catch(() => ({}));
            if (!response.ok || !payload?.ok || !payload?.ref) {
                throw new Error(payload?.error || `Reference edit failed (${response.status}).`);
            }
            const newRef = normalizeRefDescriptor(payload.ref);
            if (!newRef) throw new Error("The backend returned invalid reference metadata.");

            let localItem = null;
            const current = isFrame
                ? (frameKind === "guide"
                    ? runtime.state?.clips?.[frameClipIndex]?.guides?.[frameGuideIndex]?.frame
                    : runtime.state?.clips?.[frameClipIndex]?.[`${frameKind}_frame`])
                : isLocalPicture
                    ? (() => {
                        const localClip = runtime.state?.clips?.[localClipIndex];
                        if (!localClip) return null;
                        localClip.local_refs = normalizeLocalRefs(localClip.local_refs);
                        localItem = localClip.local_refs.images.find((item) => Number(item.slot) === Number(localSlot)) || null;
                        return localItem?.ref || null;
                    })()
                    : runtime.refsState.refs[slotIndex];
            if (!current || String(current.id) !== String(ref.id)) {
                throw new Error(`${frameLabel} changed while the editor was open.`);
            }

            if (isFrame) {
                if (frameKind === "guide") {
                    const guide = runtime.state?.clips?.[frameClipIndex]?.guides?.[frameGuideIndex];
                    if (!guide) throw new Error(`${frameLabel} changed while the editor was open.`);
                    guide.frame = newRef;
                } else {
                    runtime.state.clips[frameClipIndex][`${frameKind}_frame`] = newRef;
                }
                updateHidden(node, runtime);
                captureNativeWorkflowState(node, runtime);
                runtime.statusText = sameRefContent(ref, newRef)
                    ? `${frameLabel} unchanged`
                    : `${frameLabel} adjusted | validations unchanged`;
                render(node, runtime);
            } else if (isLocalPicture) {
                if (!localItem) throw new Error(`${frameLabel} changed while the editor was open.`);
                const changed = !sameRefContent(ref, newRef);
                if (changed && !(await prepareLocalRefMutation(node, runtime, localClipIndex))) {
                    throw new Error(`${frameLabel} could not invalidate its clip cache.`);
                }
                // prepareLocalRefMutation may update runtime state while discarding a
                // COMPUTED checkpoint, so resolve the row once more before commit.
                const localClip = runtime.state?.clips?.[localClipIndex];
                if (!localClip) throw new Error(`${frameLabel} changed while the editor was open.`);
                localClip.local_refs = normalizeLocalRefs(localClip.local_refs);
                const commitItem = localClip.local_refs.images.find((item) => Number(item.slot) === Number(localSlot));
                if (!commitItem || String(commitItem.ref?.id || "") !== String(ref.id)) {
                    throw new Error(`${frameLabel} changed while the editor was open.`);
                }
                commitItem.ref = newRef;
                localClip.local_refs = normalizeLocalRefs(localClip.local_refs);
                updateHidden(node, runtime);
                captureNativeWorkflowState(node, runtime);
                runtime.statusText = changed
                    ? `${frameLabel} adjusted`
                    : `${frameLabel} unchanged`;
                render(node, runtime);
            } else {
                runtime.refsState.refs[slotIndex] = newRef;
                if (sameRefContent(ref, newRef)) {
                    updateRefsHidden(node, runtime);
                    runtime.statusText = `Ref ${slotIndex + 1} unchanged`;
                    render(node, runtime);
                } else {
                    handleReferenceChange(node, runtime, `Ref ${slotIndex + 1} adjusted`);
                }
            }
            close();
        } catch (error) {
            runtime.statusText = "Reference edit failed";
            render(node, runtime);
            alert(String(error?.message || error));
            apply.disabled = false;
            reset.disabled = false;
            cancel.disabled = false;
        } finally {
            runtime.refBusy = false;
            render(node, runtime);
        }
    });

    document.body.appendChild(overlay);
}

function hasSystemFileDragPayload(event) {
    const transfer = event?.dataTransfer;
    if (!transfer) return false;

    // During dragover Firefox/Windows may intentionally keep dataTransfer.files
    // empty until the actual drop. The Files type is the reliable signal that
    // an operating-system file drag is crossing this slot.
    const types = Array.from(transfer.types || []);
    return types.includes("Files");
}

function singleSystemImageFileFromDropEvent(event) {
    const transfer = event?.dataTransfer;
    if (!transfer) return null;

    const files = Array.from(transfer.files || []);
    if (files.length !== 1) return null;

    // External file drags expose the native Files payload. Internal ComfyUI
    // drags are deliberately unsupported here; they use their own payloads.
    const types = Array.from(transfer.types || []);
    if (types.length && !types.includes("Files")) return null;

    const items = Array.from(transfer.items || []);
    if (items.length && (items.length !== 1 || String(items[0]?.kind || "") !== "file")) return null;

    const file = files[0];
    const mime = String(file?.type || "").toLowerCase();
    const name = String(file?.name || "");
    if (!mime.startsWith("image/") && !/\.(png|jpe?g|webp|bmp|tiff?)$/i.test(name)) return null;

    return file;
}

async function uploadReference(node, runtime, slotIndex, file) {
    if (!node || !runtime || !file) return false;
    if (projectBusy(runtime)) {
        alert("Wait for the current clip generation to finish before changing a reference image.");
        return false;
    }
    const logicalSlot = Number(slotIndex) + 1;
    if (localSlotReservations(runtime, "picture").has(logicalSlot)) {
        alert(`Picture ${logicalSlot} is reserved by a clip-local reference. Remove the local reference first.`);
        render(node, runtime);
        return false;
    }

    runtime.refBusy = true;
    runtime.statusText = `Loading Ref ${slotIndex + 1}: ${file.name}…`;
    render(node, runtime);
    try {
        const form = new FormData();
        form.append("ref_file", file, file.name);
        const response = await fetch(api.apiURL("/h3_extender/ref/upload"), {
            method: "POST",
            body: form,
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok || !payload?.ref) {
            throw new Error(payload?.error || `Reference upload failed (${response.status}).`);
        }

        const newRef = normalizeRefDescriptor(payload.ref);
        if (!newRef) throw new Error("The backend returned invalid reference metadata.");
        const previous = runtime.refsState.refs[slotIndex];
        if (sameRefContent(previous, newRef)) {
            runtime.refsState.refs[slotIndex] = newRef;
            updateRefsHidden(node, runtime);
            runtime.statusText = `Ref ${slotIndex + 1} unchanged`;
            render(node, runtime);
            return true;
        }

        runtime.refsState.refs[slotIndex] = newRef;
        handleReferenceChange(node, runtime, `Ref ${slotIndex + 1} loaded`);
        return true;
    } catch (error) {
        runtime.statusText = "Reference load failed";
        render(node, runtime);
        alert(String(error?.message || error));
        return false;
    } finally {
        runtime.refBusy = false;
        render(node, runtime);
    }
}

async function uploadLocalPicture(node, runtime, clipIndex, file) {
    const clip = runtime?.state?.clips?.[clipIndex];
    if (!clip || !file) return false;
    const slot = firstFreeLocalSlot(node, runtime, clip, "picture");
    if (slot === null) {
        alert("No free Picture slot remains for this clip (global + local maximum is 9).");
        return false;
    }
    runtime.refBusy = true;
    runtime.statusText = `Loading local Picture ${slot} for Clip ${clipIndex + 1}…`;
    render(node, runtime);
    try {
        const form = new FormData();
        form.append("ref_file", file, file.name);
        const response = await fetch(api.apiURL("/h3_extender/ref/upload"), { method: "POST", body: form });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok || !payload?.ref) {
            throw new Error(payload?.error || `Local picture upload failed (${response.status}).`);
        }
        const ref = normalizeRefDescriptor(payload.ref);
        if (!ref) throw new Error("Backend returned invalid local picture metadata.");
        if (!(await prepareLocalRefMutation(node, runtime, clipIndex))) return false;
        clip.local_refs = normalizeLocalRefs(clip.local_refs);
        clip.local_refs.images.push({ slot, ref });
        clip.local_refs = normalizeLocalRefs(clip.local_refs);
        updateHidden(node, runtime);
        captureNativeWorkflowState(node, runtime);
        syncDynamicAVReferenceInputs(node, runtime);
        runtime.statusText = `Clip ${clipIndex + 1}: local Picture ${slot} loaded`;
        return true;
    } catch (error) {
        runtime.statusText = "Local picture load failed";
        alert(String(error?.message || error));
        return false;
    } finally {
        runtime.refBusy = false;
        render(node, runtime);
    }
}

function formatClip0Duration(seconds) {
    const value = Math.max(0, Number(seconds || 0));
    const total = Math.floor(value);
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    const ms = Math.round((value - total) * 10);
    if (hours > 0) return `${hours}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}.${ms}`;
    return `${minutes}:${String(secs).padStart(2, "0")}.${ms}`;
}

function resetClip0RuntimeState(node, runtime, sourceVideo, message) {
    for (const clip of runtime?.state?.clips || []) clip.validated = false;
    runtime.cachedClipIds = new Set();
    runtime.validatedClipIds = new Set();
    runtime.computedIndices = new Set();
    runtime.computedClipIds = new Set();
    runtime.cachedCount = 0;
    runtime.validatedCount = 0;
    runtime.checkpointActive = false;
    runtime.checkpointInterrupted = false;
    runtime.checkpointSnapshotCount = 0;
    runtime.cacheStateRestored = true;
    runtime.resolutionInvalidated = false;
    const sourceWorking = sourceVideo ? continueVideoWorkingResolution(runtime, sourceVideo) : null;
    runtime.expectedResolution = sourceWorking?.compatible
        ? { width: Number(sourceWorking.width), height: Number(sourceWorking.height) }
        : null;
    runtime.resolvedWidth = sourceWorking?.compatible ? Number(sourceWorking.width) : 0;
    runtime.resolvedHeight = sourceWorking?.compatible ? Number(sourceWorking.height) : 0;
    runtime.resolutionGuide = sourceVideo ? "clip_0" : "";
    runtime.guideSourceWidth = sourceVideo ? Number(sourceVideo.width) : 0;
    runtime.guideSourceHeight = sourceVideo ? Number(sourceVideo.height) : 0;
    runtime.resolutionFallback = false;
    runtime.resolutionMirrorActive = Boolean(sourceVideo);
    runtime.state.load_token = `${Date.now().toString(36)}_${randomSeed().toString(36)}`;
    runtime.statusText = String(message || "Clip 0 changed | generated chain invalidated");
    updateHidden(node, runtime);
    captureNativeWorkflowState(node, runtime);
    syncModeSpecificNativeWidgets(node, runtime);
    syncResolutionMirror(node, runtime);
    render(node, runtime);
    syncDomHeight(node, runtime, false);
    node.graph?.setDirtyCanvas(true, true);
    window.dispatchEvent(new CustomEvent("h3-extender-source-changed", {
        detail: { owner_id: String(node?.id ?? "") },
    }));
}

async function resetContinueVideoCache(node, runtime) {
    const response = await fetch(api.apiURL("/h3_extender/continue_video/reset_cache"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ owner_id: String(node?.id ?? "") }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok || !payload?.ok) {
        throw new Error(payload?.error || `Clip 0 cache reset failed (${response.status}).`);
    }
    return payload;
}

async function clearContinueVideoAfterDisconnect(node, runtime) {
    if (!node || !runtime || !activeContinueVideoDescriptor(runtime)) return;
    if (projectBusy(runtime) || runtime.projectOperationBusy) {
        runtime.statusText = "continue_existing_video disconnected; queue again after the current operation finishes";
        render(node, runtime);
        return;
    }
    try {
        await resetContinueVideoCache(node, runtime);
    } catch (error) {
        console.warn("[MiniMax H3 Extender] Failed to reset Clip 0 cache after VIDEO disconnect", error);
    }
    runtime.state.continue_existing_video = null;
    runtime.continueVideoPreviewMeta = null;
    runtime.continueVideoProbeKey = "";
    runtime.continueVideoProbeEpoch = Number(runtime.continueVideoProbeEpoch || 0) + 1;
    resetClip0RuntimeState(node, runtime, null, "Clip 0 disconnected | generated chain invalidated");
}

function graphNodeById(graph, nodeId) {
    if (!graph || nodeId === null || nodeId === undefined) return null;
    try {
        if (typeof graph.getNodeById === "function") {
            const found = graph.getNodeById(nodeId);
            if (found) return found;
        }
    } catch (_) {}
    for (const candidate of graph._nodes || []) {
        if (String(candidate?.id) === String(nodeId)) return candidate;
    }
    return null;
}

function continueVideoUpstreamSelection(node) {
    const entry = findInputEntry(node, "continue_existing_video");
    if (!entry || !inputConnected(entry.input)) return null;

    const link = inputLinkAtSlot(node, entry.slot, graphIncomingLinksBySlot(node));
    if (!link) return { supported: false, key: "connected:no-link", file: "" };
    const originId = link.origin_id ?? link.originId;
    const sourceNode = graphNodeById(node.graph, originId);
    if (!sourceNode) return { supported: false, key: `connected:${String(originId ?? "unknown")}`, file: "" };

    const sourceType = String(sourceNode.comfyClass || sourceNode.type || "");
    const fileWidget = (sourceNode.widgets || []).find((widget) =>
        String(widget?.name || "") === "file" || String(widget?.name || "") === "video"
    );
    const file = String(fileWidget?.value || "").trim();
    const supported = sourceType === "LoadVideo" && Boolean(file);
    return {
        supported,
        sourceType,
        file,
        key: `${String(originId ?? "unknown")}:${sourceType}:${file}`,
    };
}

function clip0ReferenceTargetSlots(runtime) {
    const reserved = localSlotReservations(runtime, "picture");
    const refs = normalizeRefsArray(runtime?.refsState?.refs || []);
    const slots = [];
    for (let index = 0; index < MAX_IMAGE_REFS; index++) {
        const logicalSlot = index + 1;
        if (reserved.has(logicalSlot)) continue;
        slots.push({ index, ref: refs[index] || null });
    }
    return slots;
}

function continueVideoFramePickerUrl(node, runtime) {
    const selection = continueVideoUpstreamSelection(node);
    if (selection?.supported && selection.file) {
        const params = new URLSearchParams();
        params.set("file", selection.file);
        return api.apiURL("/h3_extender/continue_video/source?" + params.toString());
    }
    const persisted = continueVideoDescriptor(runtime?.state);
    return persisted ? localMediaPreviewUrl(persisted) : "";
}

function canvasPngBlob(canvas) {
    return new Promise((resolve, reject) => {
        canvas.toBlob((blob) => {
            if (blob) resolve(blob);
            else reject(new Error("Could not capture the selected Clip 0 frame."));
        }, "image/png");
    });
}

function openClip0ReferencePicker(node, runtime) {
    const source = activeContinueVideoDescriptor(runtime);
    if (!node || !runtime || !source) return;
    if (projectBusy(runtime) || runtime.refBusy || runtime.projectOperationBusy) {
        alert("Wait for the current operation to finish before choosing a Clip 0 reference frame.");
        return;
    }

    const targets = clip0ReferenceTargetSlots(runtime);
    if (!targets.length) {
        alert("All Picture slots are reserved by clip-local references. Free a Picture slot before choosing a Clip 0 reference frame.");
        return;
    }
    const playerUrl = continueVideoFramePickerUrl(node, runtime);
    if (!playerUrl) {
        alert("Clip 0 source video is not available to the frame picker yet.");
        return;
    }

    const overlay = document.createElement("div");
    overlay.style.position = "fixed";
    overlay.style.inset = "0";
    overlay.style.zIndex = "100000";
    overlay.style.background = "rgba(0,0,0,.88)";
    overlay.style.display = "flex";
    overlay.style.alignItems = "center";
    overlay.style.justifyContent = "center";
    overlay.style.padding = "24px";
    overlay.style.boxSizing = "border-box";

    const panel = document.createElement("div");
    panel.style.width = "min(1180px, 95vw)";
    panel.style.height = "min(820px, 92vh)";
    panel.style.display = "flex";
    panel.style.flexDirection = "column";
    panel.style.background = "#171717";
    panel.style.border = "1px solid rgba(255,255,255,.18)";
    panel.style.borderRadius = "10px";
    panel.style.boxShadow = "0 18px 60px rgba(0,0,0,.68)";
    panel.style.overflow = "hidden";
    overlay.appendChild(panel);

    const header = document.createElement("div");
    header.style.display = "flex";
    header.style.alignItems = "center";
    header.style.gap = "10px";
    header.style.padding = "10px 12px";
    header.style.borderBottom = "1px solid rgba(255,255,255,.12)";
    const title = document.createElement("strong");
    title.textContent = "Clip 0 — Choose Reference Frame";
    title.style.flex = "1 1 auto";
    const closeButton = document.createElement("button");
    closeButton.textContent = "×";
    closeButton.title = "Close";
    closeButton.style.width = "28px";
    closeButton.style.minWidth = "28px";
    closeButton.style.height = "26px";
    closeButton.style.padding = "0";
    closeButton.style.fontSize = "18px";
    header.append(title, closeButton);
    panel.appendChild(header);

    const body = document.createElement("div");
    body.style.flex = "1 1 auto";
    body.style.minHeight = "0";
    body.style.display = "flex";
    body.style.flexDirection = "column";
    body.style.padding = "12px";
    body.style.gap = "10px";
    panel.appendChild(body);

    const videoWrap = document.createElement("div");
    videoWrap.style.flex = "1 1 auto";
    videoWrap.style.minHeight = "0";
    videoWrap.style.display = "flex";
    videoWrap.style.alignItems = "center";
    videoWrap.style.justifyContent = "center";
    videoWrap.style.background = "#090909";
    videoWrap.style.borderRadius = "7px";
    videoWrap.style.overflow = "hidden";
    const video = document.createElement("video");
    video.src = playerUrl;
    video.controls = true;
    video.preload = "metadata";
    video.playsInline = true;
    video.style.width = "100%";
    video.style.height = "100%";
    video.style.objectFit = "contain";
    videoWrap.appendChild(video);
    body.appendChild(videoWrap);

    const infoRow = document.createElement("div");
    infoRow.style.display = "flex";
    infoRow.style.alignItems = "center";
    infoRow.style.gap = "8px";
    infoRow.style.fontSize = "11px";
    const timeLabel = document.createElement("span");
    timeLabel.style.opacity = ".75";
    timeLabel.style.minWidth = "155px";
    const backFrame = document.createElement("button");
    backFrame.textContent = "−1 frame";
    const nextFrame = document.createElement("button");
    nextFrame.textContent = "+1 frame";
    infoRow.append(timeLabel, backFrame, nextFrame);
    body.appendChild(infoRow);

    const controls = document.createElement("div");
    controls.style.display = "flex";
    controls.style.alignItems = "center";
    controls.style.gap = "8px";
    controls.style.paddingTop = "8px";
    controls.style.borderTop = "1px solid rgba(255,255,255,.12)";
    const targetLabel = document.createElement("span");
    targetLabel.textContent = "Target";
    targetLabel.style.fontSize = "11px";
    targetLabel.style.opacity = ".72";
    const select = document.createElement("select");
    select.style.minWidth = "220px";
    const defaultTarget = targets.find((item) => !item.ref) || targets[0];
    for (const item of targets) {
        const option = document.createElement("option");
        option.value = String(item.index);
        option.selected = item.index === defaultTarget.index;
        option.textContent = item.ref
            ? `Ref ${item.index + 1} (<Picture ${item.index + 1}>) — replace ${item.ref.original_name || "current image"}`
            : `Ref ${item.index + 1} (<Picture ${item.index + 1}>) — empty`;
        select.appendChild(option);
    }
    const spacer = document.createElement("div");
    spacer.style.flex = "1 1 auto";
    const useButton = document.createElement("button");
    useButton.style.fontWeight = "650";
    controls.append(targetLabel, select, spacer, useButton);
    body.appendChild(controls);

    const refreshUseLabel = () => {
        const index = Math.max(0, Math.trunc(Number(select.value) || 0));
        useButton.textContent = `Use frame as Ref ${index + 1}`;
        useButton.title = `The captured frame becomes the normal canonical <Picture ${index + 1}> reference.`;
    };
    refreshUseLabel();
    select.addEventListener("change", refreshUseLabel);

    const refreshTime = () => {
        const current = Math.max(0, Number(video.currentTime || 0));
        const duration = Number.isFinite(video.duration) ? Math.max(0, Number(video.duration)) : Number(source.duration || 0);
        const fps = Number(source.fps || 0) > 0 ? Number(source.fps) : 24;
        const frame = Math.max(0, Math.round(current * fps));
        timeLabel.textContent = `${formatClip0Duration(current)} / ${formatClip0Duration(duration)} • frame ~${frame}`;
    };
    const stepFrame = (direction) => {
        const fps = Number(source.fps || 0) > 0 ? Number(source.fps) : 24;
        const duration = Number.isFinite(video.duration) ? Math.max(0, Number(video.duration)) : Number(source.duration || 0);
        const next = Math.max(0, Math.min(duration || Number.MAX_SAFE_INTEGER, Number(video.currentTime || 0) + (Number(direction) / fps)));
        video.pause();
        video.currentTime = next;
    };
    backFrame.addEventListener("click", () => stepFrame(-1));
    nextFrame.addEventListener("click", () => stepFrame(1));
    video.addEventListener("loadedmetadata", refreshTime);
    video.addEventListener("timeupdate", refreshTime);
    video.addEventListener("seeked", refreshTime);

    let closed = false;
    const close = () => {
        if (closed) return;
        closed = true;
        try {
            video.pause();
            video.removeAttribute("src");
            video.load();
        } catch (_) {}
        overlay.remove();
    };
    closeButton.addEventListener("click", close);
    overlay.addEventListener("click", (event) => {
        if (event.target === overlay) close();
    });

    useButton.addEventListener("click", async () => {
        const slotIndex = Math.max(0, Math.min(MAX_IMAGE_REFS - 1, Math.trunc(Number(select.value) || 0)));
        if (!Number(video.videoWidth || 0) || !Number(video.videoHeight || 0) || Number(video.readyState || 0) < 2) {
            alert("Seek to a decoded video frame before using it as a reference.");
            return;
        }
        useButton.disabled = true;
        select.disabled = true;
        backFrame.disabled = true;
        nextFrame.disabled = true;
        try {
            const canvas = document.createElement("canvas");
            canvas.width = Math.max(1, Math.trunc(Number(video.videoWidth)));
            canvas.height = Math.max(1, Math.trunc(Number(video.videoHeight)));
            const ctx = canvas.getContext("2d", { alpha: false });
            if (!ctx) throw new Error("Canvas capture is unavailable in this browser.");
            ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
            const blob = await canvasPngBlob(canvas);
            const timestampMs = Math.max(0, Math.round(Number(video.currentTime || 0) * 1000));
            const file = new File([blob], `clip0_ref_${String(timestampMs).padStart(8, "0")}ms.png`, { type: "image/png" });
            const ok = await uploadReference(node, runtime, slotIndex, file);
            if (!ok) return;
            runtime.statusText = `Clip 0 frame ${formatClip0Duration(video.currentTime)} loaded as Ref ${slotIndex + 1} (<Picture ${slotIndex + 1}>)`;
            render(node, runtime);
            close();
        } catch (error) {
            runtime.statusText = "Clip 0 reference capture failed";
            render(node, runtime);
            alert(String(error?.message || error));
        } finally {
            if (!closed) {
                useButton.disabled = false;
                select.disabled = false;
                backFrame.disabled = false;
                nextFrame.disabled = false;
            }
        }
    });

    document.body.appendChild(overlay);
    video.load();
}

function sameContinueVideoPreviewMetadata(a, b) {
    const left = normalizeMediaDescriptor(a, "video");
    const right = normalizeMediaDescriptor(b, "video");
    if (!left || !right) return false;
    const close = (x, y, tolerance = 1e-3) => Math.abs(Number(x || 0) - Number(y || 0)) <= tolerance;
    return (
        String(left.original_name || "") === String(right.original_name || "")
        && Number(left.size_bytes || 0) === Number(right.size_bytes || 0)
        && Number(left.width || 0) === Number(right.width || 0)
        && Number(left.height || 0) === Number(right.height || 0)
        && close(left.fps, right.fps)
        && close(left.duration, right.duration, 0.02)
        && Boolean(left.has_audio) === Boolean(right.has_audio)
    );
}

async function probeConnectedContinueVideo(node, runtime) {
    if (!node || !runtime) return;
    const selection = continueVideoUpstreamSelection(node);
    if (!selection) return;

    if (!selection.supported) {
        runtime.continueVideoProbeKey = selection.key || "";
        runtime.continueVideoPreviewMeta = null;
        if (!continueVideoDescriptor(runtime.state)) {
            runtime.statusText = selection.sourceType && selection.sourceType !== "LoadVideo"
                ? "Clip 0 metadata appears after Queue for non-native VIDEO sources"
                : "Select a file in native Load Video to inspect Clip 0";
            render(node, runtime);
        }
        return;
    }

    if (
        runtime.continueVideoProbeKey === selection.key
        && runtime.continueVideoPreviewMeta
        && !runtime.continueVideoProbeBusy
    ) return;

    const epoch = Number(runtime.continueVideoProbeEpoch || 0) + 1;
    runtime.continueVideoProbeEpoch = epoch;
    runtime.continueVideoProbeBusy = true;
    runtime.statusText = "Reading Clip 0 metadata…";
    render(node, runtime);

    try {
        const response = await fetch(api.apiURL("/h3_extender/continue_video/probe"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ file: selection.file }),
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok) {
            throw new Error(payload?.error || `Clip 0 metadata probe failed (${response.status}).`);
        }

        if (epoch !== Number(runtime.continueVideoProbeEpoch || 0)) return;
        const latest = continueVideoUpstreamSelection(node);
        if (!latest || latest.key !== selection.key) return;

        const preview = normalizeMediaDescriptor(payload.video, "video");
        if (!preview) throw new Error("Clip 0 metadata probe returned an invalid video descriptor.");

        const persisted = continueVideoDescriptor(runtime.state);
        const sameSource = persisted && sameContinueVideoPreviewMetadata(persisted, preview);
        runtime.continueVideoPreviewMeta = preview;
        runtime.continueVideoProbeKey = selection.key;

        if (!sameSource) {
            // The probe is display-only. Never serialize its synthetic id into
            // clips_json; the real descriptor is written only after Queue when
            // ComfyUI provides the actual VIDEO object to the backend.
            runtime.state.continue_existing_video = null;
            try {
                await resetContinueVideoCache(node, runtime);
            } catch (error) {
                console.warn("[MiniMax H3 Extender] Failed to reset Clip 0 cache after VIDEO connect/change", error);
            }
            resetClip0RuntimeState(
                node,
                runtime,
                preview,
                `Clip 0 connected • ${Math.trunc(preview.width)}x${Math.trunc(preview.height)} @ ${Number(preview.fps || 0).toFixed(3)} fps`,
            );
        } else {
            syncResolutionMirror(node, runtime);
            runtime.statusText = `Clip 0 connected • ${Math.trunc(preview.width)}x${Math.trunc(preview.height)} @ ${Number(preview.fps || 0).toFixed(3)} fps`;
            render(node, runtime);
            syncDomHeight(node, runtime, false);
            node.graph?.setDirtyCanvas(true, true);
        }
    } catch (error) {
        if (epoch === Number(runtime.continueVideoProbeEpoch || 0)) {
            runtime.continueVideoPreviewMeta = null;
            runtime.statusText = `Clip 0 metadata failed: ${String(error?.message || error)}`;
            render(node, runtime);
        }
    } finally {
        if (epoch === Number(runtime.continueVideoProbeEpoch || 0)) {
            runtime.continueVideoProbeBusy = false;
        }
    }
}

function invalidateAllGeneratedStateForContinueModeSwitch(runtime) {
    if (!runtime?.state) return;
    ensureModeClipState(runtime.state);
    for (const mode of ["ref2va", "fl2va"]) {
        for (const clip of runtime.state.mode_clips?.[mode] || []) {
            clip.validated = false;
        }
    }
    for (const clip of runtime.state.clips || []) clip.validated = false;
    runtime.modeValidationState = {};
    runtime.modeValidationOrder = {};
    runtime.cachedClipIds = new Set();
    runtime.validatedClipIds = new Set();
    runtime.computedIndices = new Set();
    runtime.computedClipIds = new Set();
    runtime.cachedCount = 0;
    runtime.validatedCount = 0;
    runtime.checkpointActive = false;
    runtime.checkpointInterrupted = false;
    runtime.checkpointSnapshotCount = 0;
    runtime.cacheStateRestored = false;
    runtime.state.load_token = `${Date.now().toString(36)}_${randomSeed().toString(36)}`;
}

async function invalidateContinueVideoModeCaches(node, runtime, generationMode, motionContext) {
    const response = await fetch(api.apiURL("/h3_extender/continue_video/invalidate_modes"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            owner_id: String(node?.id ?? ""),
            generation_mode: String(generationMode || "ref2va"),
            motion_context: motionContext !== false,
        }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok || !payload?.ok) {
        throw new Error(payload?.error || `Clip 0 mode invalidation failed (${response.status}).`);
    }
    return payload;
}

function refreshContinueVideoSocketState(node, runtime) {
    if (!node || !runtime) return;
    const entry = findInputEntry(node, "continue_existing_video");
    const connected = Boolean(entry && inputConnected(entry.input));
    const wasConnected = Boolean(runtime.continueVideoSocketConnected);
    runtime.continueVideoSocketConnected = connected;
    if (!connected) {
        runtime.continueVideoProbeEpoch = Number(runtime.continueVideoProbeEpoch || 0) + 1;
        if (runtime.suppressContinueVideoDisconnectClear) {
            runtime.suppressContinueVideoDisconnectClear = false;
            runtime.continueVideoSocketConnected = false;
            runtime.continueVideoProbeKey = "";
            return;
        }
        if (wasConnected || activeContinueVideoDescriptor(runtime)) {
            void clearContinueVideoAfterDisconnect(node, runtime);
        }
        return;
    }

    // Clip 0 bootstraps only the first generated clip. The user's active mode
    // remains authoritative for Clip 1 -> Clip 2+ (Motion ON, Motion OFF or
    // FL2VA), so connecting a VIDEO never changes generation mode by itself.
    void probeConnectedContinueVideo(node, runtime);
}

async function applyContinueVideoResizeSettings(node, runtime, nextResize) {
    if (!node || !runtime?.state) return;
    const source = activeContinueVideoDescriptor(runtime);
    if (!source) return;

    const before = continueVideoWorkingResolution(runtime, source);
    runtime.state.continue_video_resize = normalizedContinueVideoResize(nextResize);
    const resize = runtime.state.continue_video_resize;
    const after = continueVideoWorkingResolution(runtime, source);
    if (resize.mode === "auto") {
        const mpWidget = getWidget(node, "megapixels");
        if (mpWidget) mpWidget.value = resize.megapixels;
    } else if (resize.mode === "manual") {
        const widthWidget = getWidget(node, "width");
        const heightWidget = getWidget(node, "height");
        if (widthWidget) widthWidget.value = resize.width;
        if (heightWidget) heightWidget.value = resize.height;
    }

    updateHidden(node, runtime);
    captureNativeWorkflowState(node, runtime);
    syncResolutionMirror(node, runtime);

    const sameWorkingGeometry = Boolean(
        before?.compatible && after?.compatible
        && Number(before.width) === Number(after.width)
        && Number(before.height) === Number(after.height)
    );
    if (sameWorkingGeometry) {
        runtime.statusText = `Clip 0 working resolution • ${Math.trunc(after.width)}x${Math.trunc(after.height)}`;
        render(node, runtime);
        syncDomHeight(node, runtime, false);
        node.graph?.setDirtyCanvas(true, true);
        return;
    }

    runtime.statusText = "Clip 0 resize changed • invalidating generated chain…";
    render(node, runtime);

    try {
        await resetContinueVideoCache(node, runtime);
        resetClip0RuntimeState(node, runtime, source, "Clip 0 resize changed | generated chain invalidated");
    } catch (error) {
        console.warn("[MiniMax H3 Extender] Failed to reset Clip 0 cache after resize change", error);
        resetClip0RuntimeState(node, runtime, source, "Clip 0 resize changed | cache will be checked on Queue");
    }
}

function renderContinueVideoCard(node, runtime) {
    const source = activeContinueVideoDescriptor(runtime);
    if (!source || !runtime?.cards) return;

    const card = document.createElement("div");
    card.className = "h3-extender-card h3-extender-source-card";
    card.dataset.clipIndex = "source";
    card.style.flex = `0 0 ${CARD_WIDTH}px`;
    card.style.width = `${CARD_WIDTH}px`;
    card.style.boxSizing = "border-box";
    card.style.padding = "9px";
    card.style.borderRadius = "8px";
    card.style.background = "rgba(24,34,42,.82)";
    card.style.border = "2px solid rgba(90,175,235,.78)";
    card.style.display = "flex";
    card.style.flexDirection = "column";
    card.style.minHeight = `${cardMinHeightForState(runtime.state)}px`;

    const head = document.createElement("div");
    head.style.display = "flex";
    head.style.alignItems = "center";
    head.style.gap = "7px";
    head.style.marginBottom = "8px";
    const title = document.createElement("strong");
    title.textContent = "CLIP 0 — EXISTING VIDEO";
    title.style.flex = "1 1 auto";
    title.style.whiteSpace = "nowrap";
    const locked = document.createElement("span");
    locked.textContent = "LOCKED";
    locked.style.fontSize = "9px";
    locked.style.opacity = ".72";
    locked.style.border = "1px solid rgba(255,255,255,.22)";
    locked.style.borderRadius = "4px";
    locked.style.padding = "2px 4px";
    head.append(title, locked);
    card.appendChild(head);

    const name = document.createElement("div");
    name.textContent = source.original_name || "Existing video";
    name.title = source.original_name || "";
    name.style.fontSize = "12px";
    name.style.fontWeight = "600";
    name.style.whiteSpace = "nowrap";
    name.style.overflow = "hidden";
    name.style.textOverflow = "ellipsis";
    name.style.marginBottom = "8px";
    card.appendChild(name);

    const chooseRef = document.createElement("button");
    chooseRef.textContent = "Choose Ref";
    chooseRef.title = "Open Clip 0, choose a frame, and load it into a normal canonical Picture reference slot.";
    chooseRef.style.width = "100%";
    chooseRef.style.marginBottom = "8px";
    chooseRef.style.fontSize = "11px";
    chooseRef.disabled = Boolean(runtime.refBusy || runtime.projectOperationBusy || projectBusy(runtime));
    chooseRef.addEventListener("click", (event) => {
        event.preventDefault();
        if (!chooseRef.disabled) openClip0ReferencePicker(node, runtime);
    });
    card.appendChild(chooseRef);

    const frameCount = source.frame_count > 0
        ? source.frame_count
        : (source.duration > 0 && source.fps > 0 ? Math.round(source.duration * source.fps) : 0);
    const resize = normalizedContinueVideoResize(runtime.state?.continue_video_resize);
    const working = continueVideoWorkingResolution(runtime, source);
    const workingText = working?.compatible
        ? `${Math.trunc(working.width)} × ${Math.trunc(working.height)}`
        : "Incompatible — choose Auto / MP or Manual";
    const rows = [
        ["Source", `${Math.trunc(source.width)} × ${Math.trunc(source.height)}`],
        ["Working", workingText],
        ["FPS", source.fps > 0 ? `${source.fps.toFixed(3)} source → 24 working` : "24 working"],
        ["Duration", formatClip0Duration(source.duration)],
        ["Source frames", frameCount > 0 ? String(frameCount) : "—"],
        ["Audio", source.has_audio ? "Yes" : "No"],
    ];
    if (source.video_codec) rows.push(["Video codec", source.video_codec]);
    if (source.audio_codec) rows.push(["Audio codec", source.audio_codec]);
    for (const [label, value] of rows) {
        const row = document.createElement("div");
        row.style.display = "flex";
        row.style.justifyContent = "space-between";
        row.style.gap = "8px";
        row.style.fontSize = "11px";
        row.style.marginBottom = "5px";
        const l = document.createElement("span");
        l.textContent = label;
        l.style.opacity = ".65";
        const v = document.createElement("span");
        v.textContent = value;
        v.style.textAlign = "right";
        v.style.overflow = "hidden";
        v.style.textOverflow = "ellipsis";
        row.append(l, v);
        card.appendChild(row);
    }

    const resizeBox = document.createElement("div");
    resizeBox.style.marginTop = "7px";
    resizeBox.style.paddingTop = "7px";
    resizeBox.style.borderTop = "1px solid rgba(255,255,255,.12)";

    const resizeHead = document.createElement("div");
    resizeHead.textContent = "Working resize";
    resizeHead.style.fontSize = "10px";
    resizeHead.style.fontWeight = "700";
    resizeHead.style.opacity = ".78";
    resizeHead.style.marginBottom = "5px";
    resizeBox.appendChild(resizeHead);

    const modeSelect = document.createElement("select");
    modeSelect.style.width = "100%";
    modeSelect.style.fontSize = "11px";
    modeSelect.style.marginBottom = "5px";
    modeSelect.title = "Resize only the disk working copy. The original source file remains unchanged.";
    for (const [value, label] of [["original", "Original"], ["auto", "Auto / MP"], ["manual", "Manual"]]) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = label;
        option.selected = resize.mode === value;
        modeSelect.appendChild(option);
    }
    modeSelect.addEventListener("change", () => {
        void applyContinueVideoResizeSettings(node, runtime, { ...resize, mode: modeSelect.value });
    });
    resizeBox.appendChild(modeSelect);

    if (resize.mode === "auto") {
        const row = document.createElement("div");
        row.style.display = "flex";
        row.style.alignItems = "center";
        row.style.gap = "6px";
        const label = document.createElement("span");
        label.textContent = "MP";
        label.style.fontSize = "10px";
        label.style.opacity = ".65";
        const input = document.createElement("input");
        input.type = "number";
        input.min = "0.01";
        input.max = "16";
        input.step = "0.01";
        input.value = Number(resize.megapixels).toFixed(2);
        input.style.width = "78px";
        input.style.marginLeft = "auto";
        input.addEventListener("change", () => {
            const value = Math.max(0.01, Math.min(16, Number(input.value) || DEFAULT_MEGAPIXELS));
            void applyContinueVideoResizeSettings(node, runtime, { ...resize, megapixels: value });
        });
        row.append(label, input);
        resizeBox.appendChild(row);
    } else if (resize.mode === "manual") {
        const row = document.createElement("div");
        row.style.display = "flex";
        row.style.alignItems = "center";
        row.style.gap = "5px";
        const widthInput = document.createElement("input");
        const heightInput = document.createElement("input");
        for (const input of [widthInput, heightInput]) {
            input.type = "number";
            input.min = "32";
            input.max = String(MAX_RESOLUTION);
            input.step = "32";
            input.style.width = "72px";
            input.style.minWidth = "0";
        }
        widthInput.value = String(Math.trunc(resize.width));
        heightInput.value = String(Math.trunc(resize.height));
        const x = document.createElement("span");
        x.textContent = "×";
        x.style.opacity = ".55";
        const commitManual = () => {
            void applyContinueVideoResizeSettings(node, runtime, {
                ...resize,
                width: Math.max(32, Math.min(MAX_RESOLUTION, Number(widthInput.value) || resize.width)),
                height: Math.max(32, Math.min(MAX_RESOLUTION, Number(heightInput.value) || resize.height)),
            });
        };
        widthInput.addEventListener("change", commitManual);
        heightInput.addEventListener("change", commitManual);
        row.append(widthInput, x, heightInput);
        resizeBox.appendChild(row);
    } else if (working && !working.compatible) {
        const warning = document.createElement("div");
        warning.textContent = "Original size is not H3-compatible. Select Auto / MP or Manual.";
        warning.style.fontSize = "10px";
        warning.style.lineHeight = "1.3";
        warning.style.opacity = ".78";
        warning.style.marginTop = "3px";
        resizeBox.appendChild(warning);
    }

    const resizeNote = document.createElement("div");
    resizeNote.textContent = "Resize + 24 fps are applied together once to the disk working copy.";
    resizeNote.style.fontSize = "9px";
    resizeNote.style.opacity = ".55";
    resizeNote.style.marginTop = "5px";
    resizeNote.style.lineHeight = "1.25";
    resizeBox.appendChild(resizeNote);
    card.appendChild(resizeBox);

    const explanation = document.createElement("div");
    explanation.textContent = "Full Clip 0 is prepended to Preview/Final. Only its tail is VAE-encoded to bootstrap Clip 1 Motion Context.";
    explanation.style.fontSize = "10px";
    explanation.style.opacity = ".62";
    explanation.style.marginTop = "7px";
    explanation.style.lineHeight = "1.35";
    card.appendChild(explanation);

    runtime.cards.appendChild(card);
}

async function uploadLocalMedia(node, runtime, clipIndex, kind, file) {
    const clip = runtime?.state?.clips?.[clipIndex];
    if (!clip || !file || !["video", "audio"].includes(kind)) return false;
    const slot = firstFreeLocalSlot(node, runtime, clip, kind);
    const label = kind === "video" ? "Video" : "Audio";
    const limit = kind === "video" ? MAX_VIDEO_REFS : MAX_STANDALONE_AUDIO_REFS;
    if (slot === null) {
        alert(`No free ${label} slot remains for this clip (global + local maximum is ${limit}).`);
        return false;
    }
    runtime.refBusy = true;
    runtime.statusText = `Loading local ${label} ${slot} for Clip ${clipIndex + 1}…`;
    render(node, runtime);
    try {
        const form = new FormData();
        form.append("kind", kind);
        form.append("media_file", file, file.name);
        const response = await fetch(api.apiURL("/h3_extender/local_media/upload"), { method: "POST", body: form });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok || !payload?.media) {
            throw new Error(payload?.error || `Local ${kind} upload failed (${response.status}).`);
        }
        const media = normalizeMediaDescriptor(payload.media, kind);
        if (!media) throw new Error(`Backend returned invalid local ${kind} metadata.`);
        if (!(await prepareLocalRefMutation(node, runtime, clipIndex))) return false;
        clip.local_refs = normalizeLocalRefs(clip.local_refs);
        const key = kind === "video" ? "videos" : "audios";
        clip.local_refs[key].push({ slot, media });
        clip.local_refs = normalizeLocalRefs(clip.local_refs);
        updateHidden(node, runtime);
        captureNativeWorkflowState(node, runtime);
        syncDynamicAVReferenceInputs(node, runtime);
        runtime.statusText = `Clip ${clipIndex + 1}: local ${label} ${slot} loaded`;
        return true;
    } catch (error) {
        runtime.statusText = `Local ${kind} load failed`;
        alert(String(error?.message || error));
        return false;
    } finally {
        runtime.refBusy = false;
        render(node, runtime);
    }
}

async function removeLocalRef(node, runtime, clipIndex, kind, slot) {
    const clip = runtime?.state?.clips?.[clipIndex];
    if (!clip) return false;
    if (!(await prepareLocalRefMutation(node, runtime, clipIndex))) return false;
    const local = normalizeLocalRefs(clip.local_refs);
    const key = kind === "picture" ? "images" : (kind === "video" ? "videos" : "audios");
    local[key] = local[key].filter((item) => Number(item.slot) !== Number(slot));
    clip.local_refs = normalizeLocalRefs(local);
    updateHidden(node, runtime);
    captureNativeWorkflowState(node, runtime);
    syncDynamicAVReferenceInputs(node, runtime);
    runtime.statusText = `Clip ${clipIndex + 1}: local ${kind} ${slot} removed`;
    render(node, runtime);
    return true;
}

function openLocalRefsPanel(node, runtime, clipIndex) {
    const clip = runtime?.state?.clips?.[clipIndex];
    if (!clip || String(runtime.state?.generation_mode || "ref2va") !== "ref2va") return;
    if (projectBusy(runtime) || runtime.refBusy || runtime.projectOperationBusy) return;
    clip.local_refs = normalizeLocalRefs(clip.local_refs);

    // Only one local-refs manager should be open at a time.
    try {
        runtime.localRefsPanel?.overlay?.remove();
    } catch (_) {}

    const overlay = document.createElement("div");
    overlay.style.position = "fixed";
    overlay.style.inset = "0";
    overlay.style.zIndex = "100000";
    overlay.style.background = "rgba(0,0,0,.70)";
    overlay.style.display = "flex";
    overlay.style.alignItems = "center";
    overlay.style.justifyContent = "center";
    overlay.style.padding = "20px";
    overlay.style.boxSizing = "border-box";

    const panel = document.createElement("div");
    panel.style.width = "min(620px, 94vw)";
    panel.style.maxHeight = "86vh";
    panel.style.overflow = "auto";
    panel.style.background = "#1a1a1a";
    panel.style.border = "1px solid rgba(255,255,255,.18)";
    panel.style.borderRadius = "10px";
    panel.style.boxShadow = "0 18px 60px rgba(0,0,0,.65)";
    panel.style.padding = "14px";
    panel.style.boxSizing = "border-box";
    overlay.appendChild(panel);

    const close = () => {
        if (runtime.localRefsPanel?.overlay === overlay) runtime.localRefsPanel = null;
        overlay.remove();
    };
    // Treat this as an explicit dialog: clicking the dimmed background must
    // not close it while the user is managing several references. Finish with
    // the Validate button (or use the small × as a quick close).
    overlay.addEventListener("click", (event) => {
        if (event.target === overlay) {
            event.preventDefault();
            event.stopPropagation();
        }
    });
    panel.addEventListener("click", (event) => event.stopPropagation());

    const renderContents = () => {
        const liveClip = runtime?.state?.clips?.[clipIndex];
        if (!liveClip) {
            close();
            return;
        }
        liveClip.local_refs = normalizeLocalRefs(liveClip.local_refs);
        panel.replaceChildren();

        const header = document.createElement("div");
        header.style.display = "flex";
        header.style.alignItems = "center";
        header.style.justifyContent = "space-between";
        header.style.gap = "10px";
        const title = document.createElement("strong");
        title.textContent = `Local References — Clip ${clipIndex + 1}`;
        const closeBtn = document.createElement("button");
        closeBtn.textContent = "×";
        closeBtn.style.width = "28px";
        closeBtn.style.height = "26px";
        closeBtn.style.padding = "0";
        closeBtn.addEventListener("click", close);
        header.append(title, closeBtn);
        panel.appendChild(header);

        const occupied = globalReferenceOccupancy(node, runtime);
        const conflicts = localRefsConflictSummary(node, runtime, liveClip);
        const summary = document.createElement("div");
        summary.style.fontSize = "11px";
        summary.style.lineHeight = "1.45";
        summary.style.opacity = ".78";
        summary.style.margin = "8px 0 12px";
        summary.textContent =
            `${occupied.pictures.size} global Picture(s) • ${occupied.videos.size} global Video(s) • ${occupied.audios.size} global Audio slot(s). ` +
            `Local refs take the first free logical slot; that same global slot is locked while any clip uses it locally. Global refs remain active on every clip. Mixed H3 limit: ${MAX_MIXED_REFS}.`;
        panel.appendChild(summary);

        if (conflicts.length) {
            const warning = document.createElement("div");
            warning.textContent = `⚠ Global/local slot conflict: ${conflicts.join(", ")}. Local references have priority; the conflicting global slot is ignored for this clip.`;
            warning.style.padding = "7px 9px";
            warning.style.marginBottom = "10px";
            warning.style.borderRadius = "6px";
            warning.style.background = "rgba(180,70,40,.28)";
            warning.style.fontSize = "11px";
            panel.appendChild(warning);
        }

        const makePicker = (accept, handler) => {
            const input = document.createElement("input");
            input.type = "file";
            input.accept = accept;
            input.style.display = "none";
            input.addEventListener("change", async () => {
                const file = input.files?.[0];
                if (!file) return;
                // Keep the manager open while the upload/mutation happens.
                // Reset the picker so selecting the same file again still fires.
                input.value = "";
                const changed = await handler(file);
                if (changed && overlay.isConnected) renderContents();
            });
            panel.appendChild(input);
            return input;
        };
        const picInput = makePicker("image/*", (file) => uploadLocalPicture(node, runtime, clipIndex, file));
        const vidInput = makePicker("video/*,.mp4,.mov,.mkv,.webm,.avi", (file) => uploadLocalMedia(node, runtime, clipIndex, "video", file));
        const audInput = makePicker("audio/*,.wav,.mp3,.flac,.m4a,.aac,.ogg", (file) => uploadLocalMedia(node, runtime, clipIndex, "audio", file));

        const buttonRow = document.createElement("div");
        buttonRow.style.display = "grid";
        buttonRow.style.gridTemplateColumns = "1fr 1fr 1fr";
        buttonRow.style.gap = "7px";
        buttonRow.style.marginBottom = "12px";
        const addButton = (label, kind, input) => {
            const b = document.createElement("button");
            b.textContent = label;
            b.disabled = firstFreeLocalSlot(node, runtime, liveClip, kind) === null;
            b.title = b.disabled ? `No free ${kind} slot remains` : `Add one clip-local ${kind} reference`;
            b.addEventListener("click", () => input.click());
            return b;
        };
        buttonRow.append(
            addButton("+ Picture", "picture", picInput),
            addButton("+ Video", "video", vidInput),
            addButton("+ Audio", "audio", audInput),
        );
        panel.appendChild(buttonRow);

        const local = normalizeLocalRefs(liveClip.local_refs);
        const rows = [
            ...local.images.map((item) => ({ kind: "picture", slot: item.slot, payload: item.ref })),
            ...local.videos.map((item) => ({ kind: "video", slot: item.slot, payload: item.media })),
            ...local.audios.map((item) => ({ kind: "audio", slot: item.slot, payload: item.media })),
        ].sort((a, b) => a.kind.localeCompare(b.kind) || a.slot - b.slot);

        if (!rows.length) {
            const empty = document.createElement("div");
            empty.textContent = "No local references on this clip.";
            empty.style.padding = "16px 4px";
            empty.style.opacity = ".55";
            empty.style.fontSize = "11px";
            panel.appendChild(empty);
        }

        for (const row of rows) {
            const line = document.createElement("div");
            line.style.display = "grid";
            line.style.gridTemplateColumns = row.kind === "picture"
                ? "52px minmax(0,1fr) 28px"
                : "minmax(0,1fr) 28px";
            line.style.gap = "7px";
            line.style.alignItems = "center";
            line.style.padding = "7px 0";
            line.style.borderTop = "1px solid rgba(255,255,255,.08)";

            if (row.kind === "picture") {
                const thumb = document.createElement("img");
                thumb.src = refImageUrl(row.payload);
                thumb.alt = `Clip ${clipIndex + 1} Picture ${row.slot}`;
                thumb.title = `Picture ${row.slot} — double-click to edit`;
                thumb.style.width = "48px";
                thumb.style.height = "38px";
                thumb.style.objectFit = "contain";
                thumb.style.background = "rgba(0,0,0,.25)";
                thumb.style.borderRadius = "4px";
                thumb.style.cursor = "pointer";
                thumb.draggable = false;
                thumb.addEventListener("dblclick", (event) => {
                    event.preventDefault();
                    event.stopPropagation();
                    close();
                    openReferenceEditor(node, runtime, -1, row.payload, {
                        kind: "local_picture",
                        clipIndex,
                        slot: row.slot,
                    });
                });
                line.appendChild(thumb);

                const label = document.createElement("strong");
                label.style.fontSize = "11px";
                label.textContent = `Picture ${row.slot}`;
                line.appendChild(label);
            } else {
                const mediaCell = document.createElement("div");
                mediaCell.style.minWidth = "0";
                mediaCell.style.display = "flex";
                mediaCell.style.flexDirection = "column";
                mediaCell.style.gap = "5px";

                const mediaHeader = document.createElement("div");
                mediaHeader.style.display = "flex";
                mediaHeader.style.alignItems = "baseline";
                mediaHeader.style.justifyContent = "space-between";
                mediaHeader.style.gap = "8px";

                const label = document.createElement("strong");
                label.style.fontSize = "11px";
                label.textContent = `${row.kind === "video" ? "Video" : "Audio"} ${row.slot}`;
                mediaHeader.appendChild(label);

                const dur = Number(row.payload?.duration || 0);
                if (dur > 0) {
                    const meta = document.createElement("span");
                    meta.textContent = `${dur.toFixed(1)} s`;
                    meta.style.fontSize = "10px";
                    meta.style.opacity = ".65";
                    mediaHeader.appendChild(meta);
                }
                mediaCell.appendChild(mediaHeader);

                const src = localMediaPreviewUrl(row.payload);
                if (row.kind === "video") {
                    const player = document.createElement("video");
                    player.src = src;
                    player.controls = true;
                    player.preload = "metadata";
                    player.playsInline = true;
                    player.style.display = "block";
                    player.style.width = "100%";
                    player.style.maxHeight = "150px";
                    player.style.objectFit = "contain";
                    player.style.background = "#080808";
                    player.style.borderRadius = "6px";
                    player.title = `Video ${row.slot}`;
                    mediaCell.appendChild(player);
                } else {
                    const player = document.createElement("audio");
                    player.src = src;
                    player.controls = true;
                    player.preload = "metadata";
                    player.style.display = "block";
                    player.style.width = "100%";
                    player.style.height = "32px";
                    player.title = `Audio ${row.slot}`;
                    mediaCell.appendChild(player);
                }
                line.appendChild(mediaCell);
            }

            const remove = document.createElement("button");
            remove.textContent = "×";
            remove.title = "Remove local reference";
            remove.style.width = "28px";
            remove.style.height = "24px";
            remove.style.padding = "0";
            remove.addEventListener("click", async () => {
                remove.disabled = true;
                const changed = await removeLocalRef(node, runtime, clipIndex, row.kind, row.slot);
                if (changed && overlay.isConnected) renderContents();
                else remove.disabled = false;
            });
            line.appendChild(remove);
            panel.appendChild(line);
        }

        const footer = document.createElement("div");
        footer.style.display = "flex";
        footer.style.justifyContent = "flex-end";
        footer.style.gap = "8px";
        footer.style.marginTop = "14px";
        footer.style.paddingTop = "12px";
        footer.style.borderTop = "1px solid rgba(255,255,255,.10)";

        const validateBtn = document.createElement("button");
        validateBtn.type = "button";
        validateBtn.textContent = "Validate";
        validateBtn.style.minWidth = "96px";
        validateBtn.style.height = "30px";
        validateBtn.style.fontWeight = "600";
        validateBtn.addEventListener("click", close);
        footer.appendChild(validateBtn);
        panel.appendChild(footer);
    };

    document.body.appendChild(overlay);
    runtime.localRefsPanel = { overlay, clipIndex, refresh: renderContents, close };
    renderContents();
}

async function uploadClipFrame(node, runtime, clipIndex, kind, file, guideIndex = -1) {
    if (!node || !runtime || !file) return;
    const clip = runtime.state?.clips?.[clipIndex];
    if (!clip || !["first", "last", "guide"].includes(kind)) return;
    if (projectBusy(runtime)) {
        alert("Wait for the current clip generation to finish before changing an FL2VA keyframe.");
        return;
    }
    if (kind === "guide" && (!Number.isInteger(guideIndex) || guideIndex < 0 || guideIndex > MAX_FL2VA_GUIDES)) return;
    runtime.refBusy = true;
    const label = kind === "guide" ? `guide ${guideIndex + 1}` : `${kind} frame`;
    runtime.statusText = `Loading Clip ${clipIndex + 1} ${label}: ${file.name}…`;
    render(node, runtime);
    try {
        const form = new FormData();
        form.append("ref_file", file, file.name);
        const response = await fetch(api.apiURL("/h3_extender/ref/upload"), { method: "POST", body: form });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok || !payload?.ref) {
            throw new Error(payload?.error || `FL2VA frame upload failed (${response.status}).`);
        }
        const ref = normalizeRefDescriptor(payload.ref);
        if (!ref) throw new Error("The backend returned invalid FL2VA frame metadata.");

        if (kind === "guide") {
            clip.guides = normalizeGuideList(clip);
            if (guideIndex < clip.guides.length) {
                clip.guides[guideIndex].frame = ref;
            } else if (guideIndex === clip.guides.length && clip.guides.length < MAX_FL2VA_GUIDES) {
                // A row added after the one-time backfill gets a fresh opaque identity: never
                // a derivation from the clip id and the row ordinal, which would recycle a
                // removed row's identity.
                clip.guides.push({
                    guide_id: randomGuideId(),
                    frame: ref,
                    frame_idx: 0,
                    timing_mode: "fixed",
                });
            } else {
                throw new Error(`A maximum of ${MAX_FL2VA_GUIDES} image guides is supported per FL2VA clip.`);
            }
        } else {
            clip[`${kind}_frame`] = ref;
            if (kind === "first" && String(clip.first_source || "manual") === "previous_clip") {
                clip.first_source = "manual";
                invalidateFl2vaPlanAndFollowers(runtime, clipIndex, true);
            }
        }
        updateHidden(node, runtime);
        captureNativeWorkflowState(node, runtime);
        runtime.statusText = kind === "guide"
            ? `Clip ${clipIndex + 1} Guide ${guideIndex + 1} loaded`
            : `Clip ${clipIndex + 1} ${kind} frame loaded`;
        // A guide or keyframe add/replace changes the fingerprint (the row identity, the
        // authored index or the role-bound anchor), so it reaches the head on arrival.
        requestEnhancementDeclaration(node, runtime, `${kind} frame changed`);
    } catch (error) {
        runtime.statusText = "FL2VA frame load failed";
        alert(String(error?.message || error));
    } finally {
        runtime.refBusy = false;
        render(node, runtime);
    }
}

function removeClipFrame(node, runtime, clipIndex, kind, guideIndex = -1) {
    const clip = runtime?.state?.clips?.[clipIndex];
    if (!clip || !["first", "last", "guide"].includes(kind)) return;
    if (kind === "guide") {
        clip.guides = normalizeGuideList(clip);
        if (!Number.isInteger(guideIndex) || guideIndex < 0 || guideIndex >= clip.guides.length) return;
        clip.guides.splice(guideIndex, 1);
    } else {
        clip[`${kind}_frame`] = null;
    }
    updateHidden(node, runtime);
    captureNativeWorkflowState(node, runtime);
    // A guide removal (or a First/Last removal) drops a row from the fingerprint, so it
    // reaches the head on arrival even though it is not a `markEnhancementChanged` edit.
    requestEnhancementDeclaration(node, runtime, `${kind} frame removed`);
    render(node, runtime);
}

function removeReference(node, runtime, slotIndex) {
    if (!runtime?.refsState?.refs?.[slotIndex]) return;
    if (projectBusy(runtime)) {
        alert("Wait for the current clip generation to finish before changing a reference image.");
        return;
    }
    const oldName = runtime.refsState.refs[slotIndex]?.original_name || `Ref ${slotIndex + 1}`;
    runtime.refsState.refs[slotIndex] = null;

    // Nodes 2.0 can postpone the custom DOM-widget repaint triggered through
    // graph.change()/setDirtyCanvas until the next node interaction. Redraw the
    // reference strip from the already-updated runtime state immediately so the
    // slot becomes visibly free on the first click. A second redraw on the next
    // animation frame wins over any deferred Vue/LiteGraph paint from this same
    // pointer event without changing reference/invalidation semantics.
    renderReferences(node, runtime);
    node.graph?.setDirtyCanvas?.(true, true);

    handleReferenceChange(node, runtime, `${oldName} removed`);

    requestAnimationFrame(() => {
        if (!runtime?.refsRow) return;
        if (runtime.state?.generation_mode === "fl2va") return;
        renderReferences(node, runtime);
        node.graph?.setDirtyCanvas?.(true, true);
    });
}

function nodeIs(node, className) {
    return node?.comfyClass === className || node?.type === className;
}

function connectedFinalDecode(node) {
    const graph = node?.graph || app.graph;
    if (!graph) return null;
    const output = (node.outputs || []).find((o) => o?.name === "cache") || node.outputs?.[0];
    for (const linkId of output?.links || []) {
        const link = graph.links?.[linkId];
        if (!link) continue;
        const target = graph.getNodeById?.(link.target_id)
            || (graph._nodes || []).find((n) => String(n?.id) === String(link.target_id));
        if (target && nodeIs(target, FINAL_TARGET)) return target;
    }
    return null;
}

function colorMediaUrl(info) {
    const params = new URLSearchParams();
    params.set("filename", info?.filename || "");
    params.set("type", info?.type || "temp");
    params.set("subfolder", info?.subfolder || "");
    return api.apiURL("/view?" + params.toString());
}

function colorAtTimelineTime(timeline, time, targetIndex, liveAdjustment) {
    const t = Number(time || 0);
    for (const item of timeline || []) {
        const start = Number(item?.start || 0);
        const end = Number(item?.end || start);
        if (t >= start && t < end) {
            if (Number(item?.index) === Number(targetIndex)) return liveAdjustment;
            return normalizeColorAdjustment(item?.adjustment);
        }
    }
    return normalizeColorAdjustment();
}

function closeColorEditor(overlay) {
    try {
        const video = overlay?.querySelector?.("video");
        if (video) {
            video.pause();
            video.removeAttribute("src");
            video.load();
        }
    } catch (_) {}
    overlay?.remove?.();
}

async function openClipColorEditor(node, runtime, clipIndex) {
    const finalNode = connectedFinalDecode(node);
    if (!finalNode) {
        alert("Connect the Extender cache output to Final Decode / Preview first.");
        return;
    }

    const params = new URLSearchParams();
    params.set("owner_id", String(node.id));
    params.set("final_id", String(finalNode.id));
    params.set("clip_index", String(clipIndex));
    params.set("clip_id", String(runtime.state?.clips?.[clipIndex]?.id || ""));
    params.set("mode", String(runtime.state?.generation_mode || "ref2va"));
    params.set("motion_context", runtime.state?.motion_context === false ? "false" : "true");

    let payload;
    try {
        const response = await fetch(
            api.apiURL("/h3_extender/color_editor_info?" + params.toString())
        );
        payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok) {
            throw new Error(payload?.error || `Color editor failed (${response.status}).`);
        }
    } catch (error) {
        alert(`Color editor unavailable:\n${error?.message || error}`);
        return;
    }

    const timeline = Array.isArray(payload.timeline) ? payload.timeline : [];
    const target = timeline.find((item) => Number(item?.index) === Number(clipIndex));
    if (!target || !payload?.video?.filename) {
        alert("The decoded clip preview is not available yet.");
        return;
    }

    const clip = runtime.state.clips[clipIndex];
    let adjustment = normalizeColorAdjustment(
        clip?.color_adjustment || target?.adjustment
    );

    const overlay = document.createElement("div");
    overlay.style.position = "fixed";
    overlay.style.inset = "0";
    overlay.style.zIndex = "100000";
    overlay.style.background = "rgba(0,0,0,.78)";
    overlay.style.display = "flex";
    overlay.style.alignItems = "center";
    overlay.style.justifyContent = "center";
    overlay.style.padding = "24px";
    overlay.style.boxSizing = "border-box";

    const dialog = document.createElement("div");
    dialog.style.width = "min(1040px, 94vw)";
    dialog.style.maxHeight = "92vh";
    dialog.style.overflow = "auto";
    dialog.style.background = "#171717";
    dialog.style.color = "#f0f0f0";
    dialog.style.border = "1px solid rgba(255,255,255,.18)";
    dialog.style.borderRadius = "10px";
    dialog.style.boxShadow = "0 18px 60px rgba(0,0,0,.65)";
    dialog.style.padding = "14px";
    dialog.style.boxSizing = "border-box";

    const header = document.createElement("div");
    header.style.display = "flex";
    header.style.alignItems = "center";
    header.style.justifyContent = "space-between";
    header.style.gap = "12px";
    header.style.marginBottom = "10px";

    const title = document.createElement("strong");
    const clipName = String(clip?.name || "").trim();
    title.textContent = `Color Edit — Clip ${clipIndex + 1}${clipName ? ` — ${clipName}` : ""}`;
    title.style.fontSize = "15px";

    const close = document.createElement("button");
    close.textContent = "✕";
    close.title = "Close";
    close.style.width = "30px";
    close.style.height = "26px";
    close.style.cursor = "pointer";
    close.addEventListener("click", () => closeColorEditor(overlay));
    header.append(title, close);

    const video = document.createElement("video");
    video.controls = true;
    video.playsInline = true;
    video.preload = "auto";
    video.style.display = "block";
    video.style.width = "100%";
    video.style.maxHeight = "58vh";
    video.style.objectFit = "contain";
    video.style.background = "#000";
    video.style.borderRadius = "6px";

    const totalEnd = timeline.length ? Number(timeline[timeline.length - 1]?.end || 0) : Number(target.end || 0);
    const loopStart = Math.max(0, Number(target.start || 0) - 2.0);
    const loopEnd = Math.min(totalEnd, Number(target.end || 0) + 2.0);

    const loopInfo = document.createElement("div");
    loopInfo.textContent = `Loop: ${loopStart.toFixed(2)}s → ${loopEnd.toFixed(2)}s  •  target ${Number(target.start).toFixed(2)}s → ${Number(target.end).toFixed(2)}s`;
    loopInfo.style.fontSize = "11px";
    loopInfo.style.opacity = ".72";
    loopInfo.style.margin = "7px 0 10px";

    const controls = document.createElement("div");
    controls.style.display = "grid";
    controls.style.gridTemplateColumns = "1fr";
    controls.style.gap = "8px";

    const valueInputs = {};
    const sliderRows = [];
    const makeSlider = (key, label, min, max) => {
        const row = document.createElement("div");
        row.style.display = "grid";
        row.style.gridTemplateColumns = "100px 1fr 64px";
        row.style.gap = "10px";
        row.style.alignItems = "center";

        const text = document.createElement("span");
        text.textContent = label;
        text.style.fontSize = "12px";

        const slider = document.createElement("input");
        slider.type = "range";
        slider.min = String(min);
        slider.max = String(max);
        slider.step = "1";
        slider.value = String(Math.round(adjustment[key]));
        slider.style.width = "100%";

        const number = document.createElement("input");
        number.type = "number";
        number.min = String(min);
        number.max = String(max);
        number.step = "1";
        number.value = String(Math.round(adjustment[key]));
        number.style.width = "64px";
        number.style.boxSizing = "border-box";
        number.style.background = "rgba(0,0,0,.35)";
        number.style.color = "inherit";
        number.style.border = "1px solid rgba(255,255,255,.18)";
        number.style.borderRadius = "4px";
        number.style.padding = "3px 5px";

        const update = (raw) => {
            const n = Math.max(min, Math.min(max, Number(raw)));
            adjustment = { ...adjustment, [key]: Number.isFinite(n) ? n : 100 };
            slider.value = String(Math.round(adjustment[key]));
            number.value = String(Math.round(adjustment[key]));
            updateLiveFilter();
        };
        slider.addEventListener("input", () => update(slider.value));
        number.addEventListener("input", () => update(number.value));
        valueInputs[key] = { slider, number, update };
        row.append(text, slider, number);
        sliderRows.push(row);
        controls.appendChild(row);
    };

    const updateLiveFilter = () => {
        const c = colorAtTimelineTime(timeline, video.currentTime, clipIndex, adjustment);
        video.style.filter = cssColorFilter(c);
    };

    makeSlider("saturation", "Saturation", 0, 200);
    makeSlider("contrast", "Contrast", 50, 150);
    makeSlider("brightness", "Brightness", 50, 150);

    const buttons = document.createElement("div");
    buttons.style.display = "flex";
    buttons.style.justifyContent = "flex-end";
    buttons.style.gap = "8px";
    buttons.style.marginTop = "12px";

    const reset = document.createElement("button");
    reset.textContent = "Reset";
    reset.title = "Return this clip to neutral 100 / 100 / 100";
    reset.addEventListener("click", () => {
        adjustment = normalizeColorAdjustment();
        for (const [key, pair] of Object.entries(valueInputs)) {
            pair.slider.value = String(Math.round(adjustment[key]));
            pair.number.value = String(Math.round(adjustment[key]));
        }
        updateLiveFilter();
    });

    const cancel = document.createElement("button");
    cancel.textContent = "Cancel";
    cancel.addEventListener("click", () => closeColorEditor(overlay));

    const apply = document.createElement("button");
    apply.textContent = "Apply";
    apply.style.fontWeight = "700";
    apply.style.minWidth = "84px";
    apply.addEventListener("click", async () => {
        apply.disabled = true;
        apply.textContent = "Applying...";
        try {
            const response = await fetch(api.apiURL("/h3_extender/color_adjust"), {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    owner_id: String(node.id),
                    clip_index: Number(clipIndex),
                    clip_id: String(clip?.id || ""),
                    generation_mode: String(runtime.state?.generation_mode || "ref2va"),
                    motion_context: runtime.state?.motion_context !== false,
                    adjustment: normalizeColorAdjustment(adjustment),
                }),
            });
            const result = await response.json().catch(() => ({}));
            if (!response.ok || !result?.ok) {
                throw new Error(result?.error || `Color adjustment failed (${response.status}).`);
            }
            clip.color_adjustment = normalizeColorAdjustment(result.adjustment);
            updateHidden(node, runtime);
            runtime.statusText = result.modified
                ? `Clip ${clipIndex + 1} color correction saved`
                : `Clip ${clipIndex + 1} color correction reset`;
            render(node, runtime);
            window.dispatchEvent(new CustomEvent("h3-extender-color-updated", {
                detail: {
                    owner_id: String(node.id),
                    color_timeline: Array.isArray(result.timeline) ? result.timeline : [],
                },
            }));
            node.graph?.setDirtyCanvas(true, true);
            closeColorEditor(overlay);
        } catch (error) {
            alert(`Color adjustment failed:\n${error?.message || error}`);
            apply.disabled = false;
            apply.textContent = "Apply";
        }
    });

    buttons.append(reset, cancel, apply);
    dialog.append(header, video, loopInfo, controls, buttons);
    overlay.appendChild(dialog);
    document.body.appendChild(overlay);

    overlay.addEventListener("mousedown", (event) => {
        if (event.target === overlay) closeColorEditor(overlay);
    });
    const keyHandler = (event) => {
        if (event.key === "Escape" && overlay.isConnected) {
            closeColorEditor(overlay);
            document.removeEventListener("keydown", keyHandler);
        }
    };
    document.addEventListener("keydown", keyHandler);

    video.addEventListener("loadedmetadata", () => {
        video.currentTime = loopStart;
        updateLiveFilter();
        video.play().catch(() => {});
    });
    video.addEventListener("timeupdate", () => {
        if (video.currentTime >= loopEnd - 0.015 || video.currentTime < loopStart - 0.05) {
            video.currentTime = loopStart;
        }
        updateLiveFilter();
    });
    video.addEventListener("seeked", updateLiveFilter);
    if (typeof video.requestVideoFrameCallback === "function") {
        const colorFrameTick = () => {
            if (!overlay.isConnected) return;
            if (video.currentTime >= loopEnd - 0.015 || video.currentTime < loopStart - 0.05) {
                video.currentTime = loopStart;
            }
            updateLiveFilter();
            video.requestVideoFrameCallback(colorFrameTick);
        };
        video.requestVideoFrameCallback(colorFrameTick);
    }
    video.src = colorMediaUrl(payload.video) + "&t=" + Date.now();
    video.load();
}

function collectWidgetValues(node, names) {
    const out = {};
    for (const name of names) {
        const widget = getWidget(node, name);
        if (widget) out[name] = widget.value;
    }
    return out;
}

function collectConnectionSummary(node) {
    const out = {};
    for (const input of node?.inputs || []) {
        out[String(input?.name || "")] = input?.link != null;
    }
    return out;
}

function collectProjectPayload(node, runtime) {
    updateHidden(node, runtime);
    updateRefsHidden(node, runtime);
    const finalNode = connectedFinalDecode(node);
    const settings = collectWidgetValues(node, PROJECT_WIDGETS);
    // A portable .ext archive represents the currently selected generation
    // mode only. Workflow serialization keeps both independent card timelines,
    // but the project archive must not retain dangling inactive FL2VA frame ids.
    settings.clips_json = serializeProjectState(runtime.state);
    // In Auto mode the visible width/height widgets are mirrors of the active
    // derived resolution. Preserve the user's Manual fallback separately so a
    // later Auto -> Manual switch restores what they actually entered.
    settings.width = Number(runtime.manualWidth || settings.width || 896);
    settings.height = Number(runtime.manualHeight || settings.height || 576);
    return {
        schema_version: 2,
        extender: {
            class_name: TARGET,
            generation_mode: String(runtime.state?.generation_mode || getWidget(node, "generation_mode")?.value || "ref2va"),
            motion_context: runtime.state?.motion_context !== false,
            node_title: String(node?.title || "MiniMax H3 Extender"),
            settings,
            resolution: {
                mode: String(getWidget(node, "resolution_mode")?.value || "manual"),
                megapixels: Number(getWidget(node, "megapixels")?.value ?? 0.40),
                manual_width: Number(runtime.manualWidth || settings.width || 0),
                manual_height: Number(runtime.manualHeight || settings.height || 0),
                resolved_width: Number(runtime.resolvedWidth || runtime.expectedResolution?.width || 0),
                resolved_height: Number(runtime.resolvedHeight || runtime.expectedResolution?.height || 0),
                guide_ref: String(runtime.resolutionGuide || ""),
                fallback: Boolean(runtime.resolutionFallback),
            },
            clips_json: serializeProjectState(runtime.state),
            clips: runtime.state.clips.map((clip) => ({ ...clip })),
            refs_json: serializeRefsState(runtime.refsState),
            references: runtime.refsState.refs.map((ref) => ref ? { ...ref } : null),
            connections: collectConnectionSummary(node),
        },
        final_decode: finalNode ? {
            class_name: FINAL_TARGET,
            node_id: String(finalNode.id),
            settings: collectWidgetValues(finalNode, FINAL_PROJECT_WIDGETS),
            preview: (() => {
                const previewState = finalNode.__h3LivePreview;
                const previewMeta = previewState?.currentPreviewMeta || {};
                const info = previewState?.currentVideoInfo;
                return {
                    available: Boolean(info?.filename),
                    clip_count: Number(previewMeta.clip_count || 0),
                    frame_count: Number(previewMeta.frame_count || 0),
                };
            })(),
        } : null,
    };
}

function setWidgetValue(node, name, value) {
    const widget = getWidget(node, name);
    if (!widget || value === undefined) return false;
    widget.value = value;
    return true;
}

function applyProjectPayload(node, runtime, projectPayload) {
    // A loaded project starts at its first clip, not at the previous offset.
    runtime.resetStripScroll = true;
    const extender = projectPayload?.extender || {};
    const settings = extender?.settings || {};
    if (typeof extender?.node_title === "string" && extender.node_title.trim()) {
        node.title = extender.node_title;
    }
    for (const name of PROJECT_WIDGETS) {
        if (name === "clips_json" || name === "refs_json") continue;
        if (Object.prototype.hasOwnProperty.call(settings, name)) {
            setWidgetValue(node, name, settings[name]);
        }
    }

    const projectMode = String(extender?.generation_mode || settings?.generation_mode || "ref2va") === "fl2va" ? "fl2va" : "ref2va";
    const projectMotion = boolValue(
        Object.prototype.hasOwnProperty.call(extender, "motion_context")
            ? extender.motion_context
            : settings?.motion_context,
        true,
    );
    setWidgetValue(node, "generation_mode", projectMode);
    setWidgetValue(node, "motion_context", projectMotion);

    const savedResolution = extender?.resolution;
    const hasSavedMode =
        Object.prototype.hasOwnProperty.call(settings, "resolution_mode")
        || (savedResolution && Object.prototype.hasOwnProperty.call(savedResolution, "mode"));
    // v14.24 and older .ext projects did not know about automatic resolution.
    // Preserve their exact historical Manual behavior. Newer projects restore
    // the mode that was actually saved instead of forcing every imported cache
    // into Manual.
    const savedMode = hasSavedMode && String(savedResolution?.mode || settings?.resolution_mode || "") === "auto_from_ref"
        ? "auto_from_ref"
        : "manual";
    setWidgetValue(node, "resolution_mode", savedMode);

    const savedManualW = Number(savedResolution?.manual_width || settings?.width || 0);
    const savedManualH = Number(savedResolution?.manual_height || settings?.height || 0);
    rememberManualResolution(node, runtime, savedManualW, savedManualH);
    runtime.resolutionGuide = String(savedResolution?.guide_ref || "");
    runtime.resolutionFallback = Boolean(savedResolution?.fallback);

    const savedW = Number(savedResolution?.resolved_width || 0);
    const savedH = Number(savedResolution?.resolved_height || 0);
    if (savedW > 0 && savedH > 0) {
        runtime.expectedResolution = { width: savedW, height: savedH };
        runtime.resolvedWidth = savedW;
        runtime.resolvedHeight = savedH;
        // The imported cache geometry is authoritative, but its UI mode is not
        // changed. Auto projects therefore reopen as Auto while keeping the
        // exact archived resolved size until the next genuine resolution
        // change. The separate Manual fallback above is left untouched.
        setResolutionMirrorValues(node, runtime, savedW, savedH);
        runtime.resolutionMirrorActive = savedMode === "auto_from_ref" && !runtime.resolutionFallback;
        runtime.projectResolutionLoaded = false;
    }

    const rawRefs =
        extender?.refs_json
        || settings?.refs_json
        || JSON.stringify({ version: 2, refs: extender?.references || [] });
    runtime.refsState = parseRefsState(rawRefs);
    updateRefsHidden(node, runtime);

    const rawClips = String(
        extender?.clips_json
        || settings?.clips_json
        || JSON.stringify({ version: 1, clips: extender?.clips || [] })
    );
    runtime.state = parseState(rawClips);
    runtime.state.motion_context = explicitMotionContextFromStateJson(rawClips) ?? projectMotion;
    activateModeState(runtime.state, projectMode);
    rememberManualResolution(node, runtime, savedManualW, savedManualH);
    // Loading a project mutates the disk cache outside ComfyUI's executor. A
    // one-shot token forces the Extender input hash to change even if every
    // visible setting happens to match the workflow that was previously run.
    runtime.state.load_token = `${Date.now().toString(36)}_${randomSeed().toString(36)}`;
    updateHidden(node, runtime);
    syncModeSpecificNativeWidgets(node, runtime);
    syncResolutionMirror(node, runtime);
    captureNativeWorkflowState(node, runtime);

    const finalSettings = projectPayload?.final_decode?.settings;
    const finalNode = connectedFinalDecode(node);
    if (finalNode && finalSettings && typeof finalSettings === "object") {
        // Older projects predate autosave: loading them keeps it opt-in.
        if (!Object.prototype.hasOwnProperty.call(finalSettings, "auto_save_project")) {
            setWidgetValue(finalNode, "auto_save_project", false);
        }
        if (!Object.prototype.hasOwnProperty.call(finalSettings, "save_individual_clips")) {
            setWidgetValue(finalNode, "save_individual_clips", false);
        }
        if (!Object.prototype.hasOwnProperty.call(finalSettings, "relayvsr_x2")) {
            setWidgetValue(finalNode, "relayvsr_x2", false);
        }
        if (!Object.prototype.hasOwnProperty.call(finalSettings, "relayvsr_detail")) {
            setWidgetValue(finalNode, "relayvsr_detail", 50);
        }
        for (const name of FINAL_PROJECT_WIDGETS) {
            if (Object.prototype.hasOwnProperty.call(finalSettings, name)) {
                setWidgetValue(finalNode, name, finalSettings[name]);
            }
        }
        finalNode.graph?.setDirtyCanvas(true, true);
    }

    node.graph?.setDirtyCanvas(true, true);
}

function freshProjectState(runtime) {
    const generationMode = String(runtime?.state?.generation_mode || "ref2va") === "fl2va" ? "fl2va" : "ref2va";
    const motionContext = runtime?.state?.motion_context !== false;
    const ref2vaClips = blankModeClips();
    const fl2vaClips = blankModeClips();
    const activeClips = generationMode === "fl2va" ? fl2vaClips : ref2vaClips;
    return {
        version: 2,
        generation_mode: generationMode,
        motion_context: motionContext,
        causal_lineage: activeClips.map((clip) => String(clip.id)),
        // Force a fresh ComfyUI input hash even when every global widget keeps
        // exactly the same value as the previous project.
        load_token: `${Date.now().toString(36)}_${randomSeed().toString(36)}`,
        prompt_pack_signature: "",
        resume_nonce: "",
        manual_resolution: normalizedManualResolution({
            width: runtime?.manualWidth,
            height: runtime?.manualHeight,
        }),
        continue_existing_video: null,
        clips: activeClips,
        mode_clips: { ref2va: ref2vaClips, fl2va: fl2vaClips },
    };
}

function resetRuntimeForNewProject(node, runtime) {
    if (!node || !runtime) return;
    runtime.resetStripScroll = true;

    runtime.state = freshProjectState(runtime);
    runtime.refsState = emptyRefsState();

    runtime.cachedCount = 0;
    runtime.validatedCount = 0;
    runtime.cachedClipIds = new Set();
    runtime.validatedClipIds = new Set();
    runtime.computedIndices = new Set();
    runtime.computedClipIds = new Set();
    runtime.checkpointActive = false;
    runtime.checkpointInterrupted = false;
    runtime.checkpointSnapshotCount = 0;
    runtime.cacheStateEpoch = Number(runtime.cacheStateEpoch || 0) + 1;
    runtime.cacheStateRestored = true;
    runtime.cacheStateRequestRunning = false;
    runtime.interruptRequested = false;
    runtime.interruptRequestBusy = false;
    runtime.continuitySignatures = new Map();
    runtime.continuitySignatureRequests = new Set();
    runtime.modeValidationState = {};
    runtime.modeValidationOrder = {};

    runtime.pendingRefSlot = -1;
    runtime.pendingFrameClip = -1;
    runtime.pendingFrameKind = "";
    runtime.pendingFrameGuideIndex = -1;

    // Cached/derived resolution belongs to the old project.  Keep the user's
    // global resolution mode, megapixel value and Manual fallback untouched.
    runtime.expectedResolution = null;
    runtime.resolvedWidth = 0;
    runtime.resolvedHeight = 0;
    runtime.resolutionGuide = "";
    runtime.guideSourceWidth = 0;
    runtime.guideSourceHeight = 0;
    runtime.resolutionFallback = false;
    runtime.resolutionMismatch = false;
    runtime.resolutionMirrorActive = false;
    runtime.projectResolutionLoaded = false;
    runtime.resolutionInvalidated = false;

    runtime.projectName = "";
    if (node.properties) delete node.properties.h3_project_name;

    updateRefsHidden(node, runtime);
    updateHidden(node, runtime);
    // Do not touch any native/global widget value here. In Auto mode width and
    // height may still display the last derived mirror until a new reference is
    // loaded; that is preferable to New Project silently changing a setting.
    captureNativeWorkflowState(node, runtime);
}

function projectBusy(runtime) {
    return ["preparing", "sampling", "refining", "complete"].includes(String(runtime?.activePhase || ""));
}

function setProjectButtonsBusy(runtime, busy) {
    if (!runtime) return;
    runtime.projectOperationBusy = Boolean(busy);
    if (runtime.newProjectButton) runtime.newProjectButton.disabled = Boolean(busy);
    if (runtime.saveProjectButton) runtime.saveProjectButton.disabled = Boolean(busy);
    if (runtime.loadProjectButton) runtime.loadProjectButton.disabled = Boolean(busy);
}

async function newProject(node, runtime) {
    if (!node || !runtime) return;
    if (projectBusy(runtime) || runtime.refBusy || runtime.projectOperationBusy) {
        alert("Wait for the current Extender operation to finish before starting a new project.");
        return;
    }
    if (!confirm(
        "Start a new project?\n\n" +
        "This permanently clears the Extender cache and all cached references, removes all prompts, " +
        "and resets the timeline to one empty clip.\n\n" +
        "Global node settings will be kept unchanged."
    )) return;

    // A different project owns different clips and prompts: every pending submission of the
    // old project is retired instead of publishing into the new one.
    invalidatePendingEnhancement(node, runtime, "project switched");

    setProjectButtonsBusy(runtime, true);
    runtime.statusText = "Starting new project…";
    render(node, runtime);
    try {
        const response = await fetch(api.apiURL("/h3_extender/project/new"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ owner_id: String(node.id) }),
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok) {
            throw new Error(payload?.error || `New Project failed (${response.status}).`);
        }

        resetRuntimeForNewProject(node, runtime);
        runtime.statusText = payload?.cleanup_pending
            ? "New project ready | active cache cleared (old locked files pending OS cleanup)"
            : "New project ready | cache cleared";
        render(node, runtime);
        syncDomHeight(node, runtime, false);
        node.graph?.setDirtyCanvas(true, true);

        window.dispatchEvent(new CustomEvent("h3-extender-new-project", {
            detail: { owner_id: String(node.id) },
        }));
    } catch (error) {
        runtime.statusText = "New Project failed";
        render(node, runtime);
        alert(String(error?.message || error));
    } finally {
        setProjectButtonsBusy(runtime, false);
        render(node, runtime);
    }
}

async function saveProject(node, runtime) {
    if (!node || !runtime) return;
    if (projectBusy(runtime)) {
        alert("Wait for the current clip generation to finish before saving the project.");
        return;
    }
    if (runtime.resolutionInvalidated) {
        alert(
            "The resolution has changed and the previous cache is no longer compatible. " +
            "Queue the Extender once to start the new-resolution cache before saving the project."
        );
        return;
    }

    const suggested = runtime.projectName || "MiniMax_H3_Project";
    // ComfyUI Desktop/Electron does not support window.prompt(). Use the
    // frontend dialog API; retain the browser fallback for older frontends.
    const nativePrompt = app.extensionManager?.dialog?.prompt;
    let requested;
    if (typeof nativePrompt === "function") {
        requested = await nativePrompt.call(app.extensionManager.dialog, {
            title: "Save Project",
            message: "Project name (.ext)",
            defaultValue: suggested,
        });
    } else {
        requested = window.prompt("Project name (.ext)", suggested);
    }
    if (requested == null) return;
    const projectName = String(requested || suggested).trim() || suggested;

    setProjectButtonsBusy(runtime, true);
    runtime.statusText = "Saving project…";
    render(node, runtime);
    try {
        const response = await fetch(api.apiURL("/h3_extender/project/prepare_save"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                owner_id: String(node.id),
                project_name: projectName,
                project: collectProjectPayload(node, runtime),
            }),
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok || !payload?.token) {
            throw new Error(payload?.error || `Save Project failed (${response.status}).`);
        }

        runtime.projectName = String(payload.filename || projectName).replace(/\.ext$/i, "");
        node.properties = node.properties || {};
        node.properties.h3_project_name = runtime.projectName;
        runtime.statusText = `Project ready: ${payload.filename || projectName} | refs ${Number(payload?.references?.count ?? refCount(runtime))} embedded`;
        render(node, runtime);

        // Do not fetch the archive into a JS Blob: .ext files may be many GB.
        // A normal browser download streams it directly from the backend.
        const a = document.createElement("a");
        a.href = api.apiURL(
            "/h3_extender/project/download?token=" + encodeURIComponent(String(payload.token))
        );
        a.download = String(payload.filename || `${runtime.projectName}.ext`);
        a.style.display = "none";
        document.body.appendChild(a);
        a.click();
        setTimeout(() => a.remove(), 0);
    } catch (error) {
        runtime.statusText = "Save Project failed";
        render(node, runtime);
        alert(String(error?.message || error));
    } finally {
        setProjectButtonsBusy(runtime, false);
        render(node, runtime);
    }
}

async function loadProjectFile(node, runtime, file) {
    if (!node || !runtime || !file) return;
    if (projectBusy(runtime)) {
        alert("Wait for the current clip generation to finish before loading a project.");
        return;
    }
    if (!confirm(
        "Load this .ext project?\n\nThe current Extender cache, image references and project settings will be replaced."
    )) return;

    // The loaded project's clips/prompts replace the current ones: a pending submission of
    // the old project can no longer describe them, so it is retired.
    invalidatePendingEnhancement(node, runtime, "project switched");

    setProjectButtonsBusy(runtime, true);
    runtime.statusText = `Loading ${file.name}…`;
    render(node, runtime);
    try {
        const form = new FormData();
        form.append("owner_id", String(node.id));
        form.append("project_file", file, file.name);
        const response = await fetch(api.apiURL("/h3_extender/project/load"), {
            method: "POST",
            body: form,
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok) {
            throw new Error(payload?.error || `Load Project failed (${response.status}).`);
        }

        const loadedProjectClip0 = projectContinueVideoDescriptor(payload.project || {});
        const detachedExternalClip0 = Boolean(loadedProjectClip0)
            && disconnectContinueVideoForProjectLoad(node, runtime);

        applyProjectPayload(node, runtime, payload.project || {});
        runtime.continueVideoPreviewMeta = loadedProjectClip0;
        runtime.continueVideoWorkingMeta = null;
        runtime.cachedCount = Number(payload?.cache?.cached_count || 0);
        runtime.validatedCount = Number(payload?.cache?.validated_count || 0);
        runtime.cachedClipIds = new Set(Array.isArray(payload?.cache?.cached_clip_ids) ? payload.cache.cached_clip_ids.map(String) : []);
        runtime.validatedClipIds = new Set(Array.isArray(payload?.cache?.validated_clip_ids) ? payload.cache.validated_clip_ids.map(String) : []);
        runtime.computedIndices = new Set(
            Array.isArray(payload?.cache?.computed_indices)
                ? payload.cache.computed_indices.map((value) => Number(value)).filter((value) => Number.isInteger(value) && value >= 0)
                : []
        );
        runtime.computedClipIds = new Set(
            Array.isArray(payload?.cache?.computed_clip_ids) ? payload.cache.computed_clip_ids.map(String) : []
        );
        runtime.checkpointActive = Boolean(payload?.cache?.checkpoint_active);
        runtime.checkpointInterrupted = Boolean(payload?.cache?.checkpoint_interrupted);
        runtime.checkpointSnapshotCount = Number(payload?.cache?.checkpoint_snapshot_count || 0);
        runtime.continuitySignatures = new Map(
            Object.entries(payload?.cache?.continuity_signatures || {}).map(([key, value]) => [String(key), String(value || "")]).filter(([, value]) => Boolean(value))
        );
        const loadedW = Number(payload?.cache?.resolved_width || runtime.expectedResolution?.width || 0);
        const loadedH = Number(payload?.cache?.resolved_height || runtime.expectedResolution?.height || 0);
        if (loadedW > 0 && loadedH > 0) {
            runtime.expectedResolution = { width: loadedW, height: loadedH };
            runtime.resolvedWidth = loadedW;
            runtime.resolvedHeight = loadedH;
            // applyProjectPayload already restored the saved Auto/Manual mode
            // and the independent Manual fallback. Only mirror the exact cache
            // geometry returned by the backend here; never force Auto projects
            // back to Manual.
            setResolutionMirrorValues(node, runtime, loadedW, loadedH);
            const loadedMode = String(getWidget(node, "resolution_mode")?.value || "manual");
            runtime.resolutionMirrorActive = loadedMode === "auto_from_ref" && !runtime.resolutionFallback;
            runtime.projectResolutionLoaded = false;
            runtime.resolutionInvalidated = false;
        }
        runtime.cacheStateRestored = true;
        runtime.projectName = String(payload.project_name || file.name).replace(/\.ext$/i, "");
        node.properties = node.properties || {};
        node.properties.h3_project_name = runtime.projectName;
        const resolutionText = loadedW > 0 && loadedH > 0 ? ` | ${loadedW}x${loadedH}` : "";
        runtime.statusText =
            `Loaded ${runtime.projectName}${resolutionText} | refs ${refCount(runtime)} | cached ${runtime.cachedCount}/${runtime.state.clips.length} | ` +
            `validated ${runtime.validatedCount}` +
            (detachedExternalClip0 ? " | project Clip 0 restored; external VIDEO disconnected" : "");
        render(node, runtime);
        syncDomHeight(node, runtime, false);

        // Final Decode / Preview can rebuild the full preview from decoded blobs
        // already inside the imported cache, with no sampler or VAE execution.
        // Pass the imported mode explicitly. During Nodes 2.0 restore the hidden
        // native combo can transiently expose its Ref2VA schema default; Final
        // Decode must restore the cache that belongs to the project just loaded.
        window.dispatchEvent(new CustomEvent("h3-extender-project-loaded", {
            detail: {
                owner_id: String(node.id),
                generation_mode: runtime.state?.generation_mode === "fl2va" ? "fl2va" : "ref2va",
                motion_context: runtime.state?.motion_context !== false,
            },
        }));
    } catch (error) {
        runtime.statusText = "Load Project failed";
        render(node, runtime);
        alert(String(error?.message || error));
    } finally {
        setProjectButtonsBusy(runtime, false);
        render(node, runtime);
    }
}

function makeFieldLabel(text) {
    const label = document.createElement("div");
    label.textContent = text;
    label.style.fontSize = "11px";
    label.style.opacity = "0.72";
    label.style.margin = "5px 0 3px";
    return label;
}

function makeNumberInput(value, min, max, step) {
    const input = document.createElement("input");
    input.type = "number";
    input.value = String(value);
    input.min = String(min);
    input.max = String(max);
    input.step = String(step);
    input.style.width = "100%";
    input.style.boxSizing = "border-box";
    input.style.background = "rgba(0,0,0,.25)";
    input.style.border = "1px solid rgba(255,255,255,.15)";
    input.style.color = "inherit";
    input.style.borderRadius = "5px";
    input.style.padding = "5px 7px";
    return input;
}

function renderReferences(node, runtime) {
    const row = runtime?.refsRow;
    if (!row) return;
    // removeReference() redraws this strip directly, outside render().
    const rowScroll = captureStripScroll(row);
    row.replaceChildren();

    const refs = runtime.refsState?.refs || [];
    const locallyReservedPictures = localSlotReservations(runtime, "picture");

    for (let index = 0; index < MAX_IMAGE_REFS; index++) {
        const ref = refs[index] || null;
        const logicalSlot = index + 1;
        const reservedByLocal = locallyReservedPictures.has(logicalSlot);
        const slot = document.createElement("div");
        // Fill the whole available node width with nine equal reference slots.
        // REF_SLOT_WIDTH is a hard minimum for each slot, not for the node.
        // The node itself may shrink well below the combined strip width; once
        // that happens this row owns the horizontal overflow and exposes its scrollbar.
        slot.style.flex = "1 1 0px";
        slot.style.minWidth = `${REF_SLOT_WIDTH}px`;
        slot.style.boxSizing = "border-box";
        slot.style.position = "relative";

        const load = document.createElement("button");
        load.textContent = reservedByLocal && !ref
            ? `Ref ${logicalSlot} — Local`
            : (ref ? `Replace Ref ${logicalSlot}` : `Load Ref ${logicalSlot}`);
        load.title = reservedByLocal
            ? `Picture ${logicalSlot} is reserved by one or more clip-local references`
            : (ref
                ? `Replace Ref ${logicalSlot}: ${ref.original_name || "reference"}`
                : `Load image reference ${logicalSlot}`);
        load.style.width = "100%";
        load.style.height = "23px";
        load.style.padding = "2px 4px";
        load.style.fontSize = "10px";
        load.disabled = Boolean(
            reservedByLocal || runtime.refBusy || runtime.projectOperationBusy || projectBusy(runtime)
        );
        if (reservedByLocal) {
            load.style.opacity = ".38";
            load.style.cursor = "not-allowed";
        }
        load.addEventListener("click", (event) => {
            event.preventDefault();
            if (load.disabled) return;
            runtime.pendingRefSlot = index;
            runtime.refFileInput?.click();
        });
        slot.appendChild(load);

        const thumb = document.createElement("div");
        thumb.style.marginTop = "2px";
        thumb.style.width = "100%";
        thumb.style.height = `${REF_THUMB_HEIGHT}px`;
        thumb.style.boxSizing = "border-box";
        thumb.style.border = "1px solid rgba(255,255,255,.15)";
        thumb.style.borderRadius = "6px";
        thumb.style.background = "rgba(0,0,0,.24)";
        thumb.style.display = "flex";
        thumb.style.alignItems = "center";
        thumb.style.justifyContent = "center";
        thumb.style.position = "relative";
        thumb.style.overflow = "hidden";

        if (ref) {
            const img = document.createElement("img");
            img.src = refImageUrl(ref);
            img.alt = ref.original_name || `Ref ${index + 1}`;
            img.title = `${ref.original_name || `Ref ${index + 1}`} — double-click to edit`;
            img.style.width = "100%";
            img.style.height = "100%";
            img.style.objectFit = "contain";
            img.style.cursor = "pointer";
            img.draggable = false;
            img.addEventListener("dblclick", (event) => {
                event.preventDefault();
                event.stopPropagation();
                openReferenceEditor(node, runtime, index, ref);
            });
            thumb.appendChild(img);

            const remove = document.createElement("button");
            remove.textContent = "×";
            remove.title = `Remove Ref ${index + 1}`;
            remove.style.position = "absolute";
            remove.style.top = "3px";
            remove.style.right = "3px";
            remove.style.width = "20px";
            remove.style.height = "20px";
            remove.style.minWidth = "20px";
            remove.style.padding = "0";
            remove.style.lineHeight = "16px";
            remove.style.borderRadius = "10px";
            remove.style.background = "rgba(0,0,0,.68)";
            remove.disabled = Boolean(runtime.refBusy || runtime.projectOperationBusy || projectBusy(runtime));
            remove.addEventListener("click", (event) => {
                event.preventDefault();
                event.stopPropagation();
                removeReference(node, runtime, index);
            });
            thumb.appendChild(remove);
        } else {
            const empty = document.createElement("span");
            empty.textContent = reservedByLocal ? "LOCAL" : "+";
            empty.style.fontSize = reservedByLocal ? "10px" : "24px";
            empty.style.fontWeight = reservedByLocal ? "700" : "400";
            empty.style.letterSpacing = reservedByLocal ? ".06em" : "normal";
            empty.style.opacity = reservedByLocal ? ".38" : ".55";
            thumb.style.opacity = reservedByLocal ? ".5" : "1";
            thumb.style.borderStyle = reservedByLocal ? "dashed" : "solid";
            thumb.appendChild(empty);
        }
        slot.appendChild(thumb);

        // Global-reference drag & drop is intentionally only another entry point
        // into uploadReference(): one native image file from the operating system
        // onto one explicit slot. No slot remapping or alternate ref logic exists.
        const resetDropHighlight = () => {
            thumb.style.borderColor = "rgba(255,255,255,.15)";
            thumb.style.background = "rgba(0,0,0,.24)";
        };
        slot.addEventListener("dragover", (event) => {
            // Firefox does not necessarily expose dataTransfer.files until drop.
            // Accept the native Files payload here so the browser cannot navigate
            // away from ComfyUI when the user releases the image over the slot.
            if (!hasSystemFileDragPayload(event)) return;
            event.preventDefault();
            event.stopPropagation();
            if (load.disabled) return;
            if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
            thumb.style.borderColor = "rgba(150,205,255,.95)";
            thumb.style.background = "rgba(70,120,175,.22)";
        });
        slot.addEventListener("dragleave", (event) => {
            if (event.relatedTarget && slot.contains?.(event.relatedTarget)) return;
            resetDropHighlight();
        });
        slot.addEventListener("drop", async (event) => {
            if (!hasSystemFileDragPayload(event)) return;
            // Always consume an operating-system file drop over a Global Ref slot.
            // Validation still happens below, so multi-file/non-image drops do
            // nothing instead of triggering the browser's native file navigation.
            event.preventDefault();
            event.stopPropagation();
            resetDropHighlight();
            if (load.disabled) return;
            const file = singleSystemImageFileFromDropEvent(event);
            if (!file) return;
            await uploadReference(node, runtime, index, file);
        });

        const meta = document.createElement("div");
        meta.style.marginTop = "1px";
        meta.style.fontSize = "9px";
        meta.style.lineHeight = "9px";
        meta.style.opacity = ".6";
        meta.style.textAlign = "center";
        meta.style.whiteSpace = "nowrap";
        meta.style.overflow = "hidden";
        meta.style.textOverflow = "ellipsis";
        meta.textContent = reservedByLocal && !ref
            ? "local slot"
            : (ref && ref.width > 0 && ref.height > 0
                ? `${Math.trunc(ref.width)}×${Math.trunc(ref.height)}`
                : "empty");
        meta.title = ref?.original_name || "";
        slot.appendChild(meta);

        row.appendChild(slot);
    }
    restoreStripScroll(row, rowScroll);
}



function fl2vaPreviousFrameUrl(node, runtime, previousClipId) {
    const clipId = String(previousClipId || "");
    const params = new URLSearchParams();
    params.set("owner_id", String(node?.id ?? ""));
    params.set("clip_id", clipId);
    // A known content signature gives the PNG a stable immutable URL. While the
    // Final Decode has not produced metadata yet, use one stable revalidated URL
    // instead of Date.now() cache-busting every UI render.
    const signature = String(runtime?.continuitySignatures?.get(clipId) || "current");
    params.set("v", signature);
    return api.apiURL("/h3_extender/fl2va/last_frame?" + params.toString());
}

async function refreshFl2vaContinuitySignature(node, runtime, clipId) {
    clipId = String(clipId || "");
    if (!clipId || !runtime || runtime.continuitySignatures?.has(clipId)) return;
    if (runtime.continuitySignatureRequests?.has(clipId)) return;
    runtime.continuitySignatureRequests?.add(clipId);
    try {
        const params = new URLSearchParams();
        params.set("owner_id", String(node?.id ?? ""));
        params.set("clip_id", clipId);
        const response = await fetch(
            api.apiURL("/h3_extender/fl2va/continuity_meta?" + params.toString()),
            { cache: "no-store" },
        );
        if (!response.ok) return;
        const payload = await response.json().catch(() => ({}));
        const signature = String(payload?.signature || "");
        if (payload?.found && signature) {
            runtime.continuitySignatures.set(clipId, signature);
            render(node, runtime);
        }
    } catch (_) {
        // The sidecar may legitimately not exist until Final Decode has run.
    } finally {
        runtime.continuitySignatureRequests?.delete(clipId);
    }
}

function fl2vaPreviousDependentIndices(state, startIndex) {
    const clips = state?.clips || [];
    const start = Math.max(0, Number(startIndex) || 0);
    const out = [];
    for (let i = start + 1; i < clips.length; i++) {
        if (String(clips[i]?.first_source || "manual") !== "previous_clip") break;
        out.push(i);
    }
    return out;
}

function invalidateFl2vaPlanAndFollowers(runtime, startIndex, includeStart = true) {
    const clips = runtime?.state?.clips || [];
    let i = Math.max(0, Number(startIndex) || 0);
    if (!includeStart) i += 1;
    let touched = 0;
    for (; i < clips.length; i++) {
        if (i > startIndex && String(clips[i]?.first_source || "manual") !== "previous_clip") break;
        const clip = clips[i];
        clip.validated = false;
        runtime.validatedClipIds?.delete(String(clip.id));
        runtime.cachedClipIds?.delete(String(clip.id));
        runtime.continuitySignatures?.delete(String(clip.id));
        touched++;
    }
    if (touched) {
        runtime.validatedCount = runtime.validatedClipIds?.size || 0;
        runtime.cachedCount = runtime.cachedClipIds?.size || 0;
    }
    return touched;
}

function healFirstPlanPreviousSource(runtime) {
    const first = runtime?.state?.clips?.[0];
    if (!first || String(first.first_source || "manual") !== "previous_clip") return false;
    first.first_source = "manual";
    first.validated = false;
    runtime.validatedClipIds?.delete(String(first.id));
    runtime.cachedClipIds?.delete(String(first.id));
    return true;
}

function renderFl2vaFrames(node, runtime) {
    const row = runtime?.refsRow;
    if (!row) return;
    row.replaceChildren();

    // Keep the FL2VA keyframes horizontally aligned with the clip cards below.
    // One fixed-width group represents one card, and the First/Last thumbnails
    // are centered inside that group. The cards use the same CARD_WIDTH and 9px
    // inter-card gap, so scrolling the media strip reads naturally as a plan row.
    for (let clipIndex = 0; clipIndex < (runtime.state?.clips || []).length; clipIndex++) {
        const clip = runtime.state.clips[clipIndex];
        const frameClipKey = String(clip?.id || `clip_${clipIndex + 1}`);
        const group = document.createElement("div");
        group.style.flex = `0 0 ${CARD_WIDTH}px`;
        group.style.width = `${CARD_WIDTH}px`;
        group.style.minWidth = `${CARD_WIDTH}px`;
        group.style.boxSizing = "border-box";
        group.style.display = "flex";
        group.style.justifyContent = "center";
        group.style.alignItems = "flex-start";
        group.style.gap = "7px";

        for (const kind of ["first", "last"]) {
            const key = `${kind}_frame`;
            const label = kind === "first" ? "First" : "Last";
            const ref = normalizeRefDescriptor(clip?.[key]);
            clip[key] = ref;

            const slot = document.createElement("div");
            slot.style.flex = `0 0 ${FL2VA_FRAME_SLOT_WIDTH}px`;
            slot.style.width = `${FL2VA_FRAME_SLOT_WIDTH}px`;
            slot.style.minWidth = `${FL2VA_FRAME_SLOT_WIDTH}px`;
            slot.style.boxSizing = "border-box";
            slot.style.position = "relative";

            const usingPrevious = kind === "first" && clipIndex > 0 && String(clip.first_source || "manual") === "previous_clip";
            const controls = document.createElement("div");
            controls.style.display = "flex";
            controls.style.gap = "3px";
            controls.style.width = "100%";

            const load = document.createElement("button");
            load.dataset.aiNav = `extender.clip.${frameClipKey}.${kind}.load`;
            load.textContent = usingPrevious
                ? "Manual"
                : (ref ? `Replace ${label}` : `Load ${label}`);
            load.title = usingPrevious
                ? `Load a manual Clip ${clipIndex + 1} First frame and leave Previous mode`
                : (ref
                    ? `Replace Clip ${clipIndex + 1} ${label} frame: ${ref.original_name || "keyframe"}`
                    : `Load Clip ${clipIndex + 1} ${label} frame`);
            load.style.flex = "1 1 0";
            load.style.minWidth = "0";
            load.style.height = "23px";
            load.style.padding = "2px 4px";
            load.style.fontSize = "10px";
            load.disabled = Boolean(runtime.refBusy || runtime.projectOperationBusy || projectBusy(runtime));
            load.addEventListener("click", (event) => {
                event.preventDefault();
                if (load.disabled) return;
                runtime.pendingFrameClip = clipIndex;
                runtime.pendingFrameKind = kind;
                runtime.frameFileInput?.click();
            });
            controls.appendChild(load);

            if (kind === "first") {
                const previous = document.createElement("button");
                previous.type = "button";
                previous.dataset.aiNav = `extender.clip.${frameClipKey}.first.source-toggle`;
                previous.textContent = "⛓ Prev";
                previous.title = clipIndex === 0
                    ? "The first FL2VA plan has no previous generated frame"
                    : (usingPrevious
                        ? `Use the manual First frame instead of Clip ${clipIndex} selected pre-end continuity frame`
                        : `Use Clip ${clipIndex} selected pre-end continuity frame as this plan's First frame`);
                previous.style.flex = "0 0 49px";
                previous.style.width = "49px";
                previous.style.height = "23px";
                previous.style.padding = "2px";
                previous.style.fontSize = "9px";
                previous.style.fontWeight = usingPrevious ? "700" : "400";
                previous.style.background = usingPrevious ? "rgba(70,150,230,.42)" : "";
                previous.disabled = clipIndex === 0 || Boolean(runtime.refBusy || runtime.projectOperationBusy || projectBusy(runtime));
                previous.addEventListener("click", (event) => {
                    event.preventDefault();
                    event.stopPropagation();
                    if (previous.disabled) return;
                    clip.first_source = usingPrevious ? "manual" : "previous_clip";
                    invalidateFl2vaPlanAndFollowers(runtime, clipIndex, true);
                    runtime.statusText = clip.first_source === "previous_clip"
                        ? `Clip ${clipIndex + 1} First → continuity frame of Clip ${clipIndex}`
                        : `Clip ${clipIndex + 1} First → manual`;
                    updateHidden(node, runtime);
                    render(node, runtime);
                });
                controls.appendChild(previous);
            }
            slot.appendChild(controls);

            const thumb = document.createElement("div");
            thumb.style.marginTop = "2px";
            thumb.style.width = "100%";
            thumb.style.height = `${REF_THUMB_HEIGHT}px`;
            thumb.style.boxSizing = "border-box";
            thumb.style.border = "1px solid rgba(255,255,255,.15)";
            thumb.style.borderRadius = "6px";
            thumb.style.background = "rgba(0,0,0,.24)";
            thumb.style.display = "flex";
            thumb.style.alignItems = "center";
            thumb.style.justifyContent = "center";
            thumb.style.position = "relative";
            thumb.style.overflow = "hidden";

            if (usingPrevious) {
                const fallback = document.createElement("div");
                fallback.textContent = `⛓ C${clipIndex} end`;
                fallback.style.fontSize = "11px";
                fallback.style.fontWeight = "700";
                fallback.style.opacity = ".72";
                fallback.style.textAlign = "center";
                fallback.style.padding = "4px";
                thumb.appendChild(fallback);

                const img = document.createElement("img");
                const previousClipId = String(runtime.state.clips[clipIndex - 1]?.id || "");
                void refreshFl2vaContinuitySignature(node, runtime, previousClipId);
                img.src = fl2vaPreviousFrameUrl(node, runtime, previousClipId);
                img.alt = `Selected pre-end continuity frame of Clip ${clipIndex}`;
                img.title = `Selected pre-end continuity frame of Clip ${clipIndex} — used automatically as this First frame`;
                img.style.position = "absolute";
                img.style.inset = "0";
                img.style.width = "100%";
                img.style.height = "100%";
                img.style.objectFit = "contain";
                img.draggable = false;
                img.addEventListener("load", () => { fallback.style.display = "none"; });
                img.addEventListener("error", () => { img.remove(); fallback.style.display = "block"; });
                thumb.appendChild(img);
            } else if (ref) {
                const img = document.createElement("img");
                img.src = refImageUrl(ref);
                img.alt = ref.original_name || `Clip ${clipIndex + 1} ${label} frame`;
                img.title = `${ref.original_name || `Clip ${clipIndex + 1} ${label} frame`} — double-click to edit`;
                img.style.width = "100%";
                img.style.height = "100%";
                img.style.objectFit = "contain";
                img.style.cursor = "pointer";
                img.draggable = false;
                img.addEventListener("dblclick", (event) => {
                    event.preventDefault();
                    event.stopPropagation();
                    openReferenceEditor(node, runtime, -1, ref, { clipIndex, kind });
                });
                thumb.appendChild(img);

                const remove = document.createElement("button");
                remove.textContent = "×";
                remove.dataset.aiNav = `extender.clip.${frameClipKey}.${kind}.remove`;
                remove.title = `Remove Clip ${clipIndex + 1} ${label} frame`;
                remove.style.position = "absolute";
                remove.style.top = "3px";
                remove.style.right = "3px";
                remove.style.width = "20px";
                remove.style.height = "20px";
                remove.style.minWidth = "20px";
                remove.style.padding = "0";
                remove.style.lineHeight = "16px";
                remove.style.borderRadius = "10px";
                remove.style.background = "rgba(0,0,0,.68)";
                remove.disabled = Boolean(runtime.refBusy || runtime.projectOperationBusy || projectBusy(runtime));
                remove.addEventListener("click", (event) => {
                    event.preventDefault();
                    event.stopPropagation();
                    if (remove.disabled) return;
                    removeClipFrame(node, runtime, clipIndex, kind);
                });
                thumb.appendChild(remove);
            } else {
                const empty = document.createElement("div");
                empty.textContent = "+";
                empty.style.fontSize = "24px";
                empty.style.opacity = ".55";
                thumb.appendChild(empty);
            }
            slot.appendChild(thumb);

            // FL2VA First/Last drag & drop is only another entry point into
            // uploadClipFrame(): one native image file from the operating system
            // onto one explicit First/Last slot. Guides and internal ComfyUI drags
            // remain unchanged and unsupported here.
            const resetDropHighlight = () => {
                thumb.style.borderColor = "rgba(255,255,255,.15)";
                thumb.style.background = "rgba(0,0,0,.24)";
            };
            slot.addEventListener("dragover", (event) => {
                // Firefox may keep dataTransfer.files empty until drop; the Files
                // type is enough to consume the native drag and prevent navigation.
                if (!hasSystemFileDragPayload(event)) return;
                event.preventDefault();
                event.stopPropagation();
                if (load.disabled) return;
                if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
                thumb.style.borderColor = "rgba(150,205,255,.95)";
                thumb.style.background = "rgba(70,120,175,.22)";
            });
            slot.addEventListener("dragleave", (event) => {
                if (event.relatedTarget && slot.contains?.(event.relatedTarget)) return;
                resetDropHighlight();
            });
            slot.addEventListener("drop", async (event) => {
                if (!hasSystemFileDragPayload(event)) return;
                event.preventDefault();
                event.stopPropagation();
                resetDropHighlight();
                if (load.disabled) return;
                const file = singleSystemImageFileFromDropEvent(event);
                if (!file) return;
                await uploadClipFrame(node, runtime, clipIndex, kind, file);
            });

            const meta = document.createElement("div");
            meta.style.marginTop = "1px";
            meta.style.fontSize = "9px";
            meta.style.lineHeight = "9px";
            meta.style.opacity = ".6";
            meta.style.textAlign = "center";
            meta.style.whiteSpace = "nowrap";
            meta.style.overflow = "hidden";
            meta.style.textOverflow = "ellipsis";
            meta.textContent = usingPrevious
                ? `← C${clipIndex} continuity`
                : (ref && ref.width > 0 && ref.height > 0
                    ? `${Math.trunc(ref.width)}×${Math.trunc(ref.height)}`
                    : "empty");
            meta.title = usingPrevious
                ? `Selected pre-end continuity frame of Clip ${clipIndex}`
                : (ref?.original_name || "");
            slot.appendChild(meta);

            group.appendChild(slot);
        }
        row.appendChild(group);
    }
}


function syncFl2vaHorizontalScroll(runtime) {
    if (!runtime?.refsRow || !runtime?.cards) return;
    if (runtime.state?.generation_mode !== "fl2va") return;

    // The clip cards are the single horizontal-scroll owner in FL2VA.
    // First/Last is a passive aligned strip: programmatic scroll only.
    const left = Number(runtime.cards.scrollLeft) || 0;
    if (Math.abs((Number(runtime.refsRow.scrollLeft) || 0) - left) < 0.5) return;
    runtime.refsRow.scrollLeft = left;
}

// The clip strip and the media strip are rebuilt with replaceChildren().
// Emptying a scroller lets the browser clamp its offset back to zero, so keep
// each strip's viewport across the rebuild. Restore instantly: the clip strip
// uses CSS smooth scrolling, which would otherwise animate from the start.
function captureStripScroll(row) {
    if (!row) return null;
    return { left: Number(row.scrollLeft) || 0, top: Number(row.scrollTop) || 0 };
}

function restoreStripScroll(row, saved) {
    if (!row || !saved) return;
    if (typeof row.scrollTo === "function") {
        row.scrollTo({ left: saved.left, top: saved.top, behavior: "instant" });
    } else {
        row.scrollLeft = saved.left;
        row.scrollTop = saved.top;
    }
}

// Add Clip and the active-card follow are smooth programmatic scrolls. An
// instant restore during render() aborts such an animation, so the pending
// destination is resumed after the rebuild. Direct user input on the strip
// cancels it, and it expires on its own.
const CARD_NAVIGATION_MS = 1500;

function navigateCards(runtime, left) {
    const cards = runtime?.cards;
    if (!cards) return;
    runtime.cardsNavigation = {
        left: Math.max(0, Number(left) || 0),
        expires: Date.now() + CARD_NAVIGATION_MS,
    };
    cards.scrollTo({ left: runtime.cardsNavigation.left, behavior: "smooth" });
}

function resumeCardNavigation(runtime) {
    const cards = runtime?.cards;
    const navigation = runtime?.cardsNavigation;
    if (!cards || !navigation) return;
    const maxLeft = Math.max(0, (Number(cards.scrollWidth) || 0) - (Number(cards.clientWidth) || 0));
    const target = Math.min(navigation.left, maxLeft);
    if (Date.now() > navigation.expires || Math.abs((Number(cards.scrollLeft) || 0) - target) < 1) {
        runtime.cardsNavigation = null;
        return;
    }
    cards.scrollTo({ left: target, behavior: "smooth" });
}

function renderMediaStrip(node, runtime, fl2vaMode) {
    if (runtime?.refsHeader) {
        runtime.refsHeader.textContent = fl2vaMode
            ? "FL2VA FIRST / LAST FRAMES — per-clip IMAGE GUIDES are inside each card"
            : "REFERENCE IMAGES — double-click a thumbnail to edit";
    }
    if (runtime?.refsRow) {
        runtime.refsRow.style.gap = fl2vaMode ? "9px" : "7px";
        // FL2VA uses a single scrollbar: the clip-card row. Hiding overflow
        // here still allows scrollLeft to be driven programmatically, while
        // preventing a second scrollbar and reciprocal scroll-event flicker.
        runtime.refsRow.style.overflowX = fl2vaMode ? "hidden" : "auto";
        runtime.refsRow.style.scrollbarGutter = fl2vaMode ? "auto" : "stable";
    }
    if (fl2vaMode) {
        renderFl2vaFrames(node, runtime);
        // First/Last groups and clip cards represent the same FL2VA plans. Keep
        // their horizontal position locked even after rerenders/mode switches.
        if (runtime?.refsRow && runtime?.cards) {
            runtime.refsRow.scrollLeft = runtime.cards.scrollLeft;
        }
    } else {
        renderReferences(node, runtime);
    }
}

function capturePromptUiState(runtime) {
    const cards = runtime?.cards;
    if (!cards?.querySelectorAll) return;

    const prompts = Array.from(cards.querySelectorAll("textarea[data-h3-prompt-clip-id]"));
    if (!prompts.length) return;

    if (!runtime.promptUiState?.set || !runtime.promptUiState?.get) runtime.promptUiState = new Map();
    const active = document.activeElement;

    for (const prompt of prompts) {
        const clipId = String(prompt?.dataset?.h3PromptClipId || "");
        if (!clipId) continue;

        let selectionStart = null;
        let selectionEnd = null;
        let selectionDirection = "none";
        try {
            selectionStart = Number.isInteger(prompt.selectionStart) ? prompt.selectionStart : null;
            selectionEnd = Number.isInteger(prompt.selectionEnd) ? prompt.selectionEnd : null;
            selectionDirection = String(prompt.selectionDirection || "none");
        } catch (_) {}

        runtime.promptUiState.set(clipId, {
            scrollTop: Number(prompt.scrollTop) || 0,
            scrollLeft: Number(prompt.scrollLeft) || 0,
            selectionStart,
            selectionEnd,
            selectionDirection,
            focused: active === prompt,
        });
    }

}

function restorePromptUiState(prompt, runtime, clipId) {
    const saved = runtime?.promptUiState?.get?.(String(clipId || ""));
    if (!saved || !prompt) return;

    // Restoring DOM focus during a Legacy LiteGraph layout pass can interfere
    // with ComfyUI's DOM-widget width calculation (notably when the sidebar
    // opens/closes). Preserve focus only in Nodes 2.0; Legacy still restores
    // the caret/selection and textarea-local scroll without forcing focus.
    if (saved.focused && domWidgetRenderMode(runtime?.root) === "nodes2") {
        try {
            prompt.focus({ preventScroll: true });
        } catch (_) {
            try { prompt.focus(); } catch (_) {}
        }
    }

    if (Number.isInteger(saved.selectionStart) && Number.isInteger(saved.selectionEnd)) {
        try {
            prompt.setSelectionRange(
                saved.selectionStart,
                saved.selectionEnd,
                saved.selectionDirection || "none",
            );
        } catch (_) {}
    }

    // focus()/setSelectionRange() may scroll a textarea to the caret in some
    // browsers, so restore the user's viewport last.
    prompt.scrollTop = Math.max(0, Number(saved.scrollTop) || 0);
    prompt.scrollLeft = Math.max(0, Number(saved.scrollLeft) || 0);
}

// ---------------------------------------------------------------------------------------
// FL2VA review surface helpers: the payload rows, the per-guide result line and the
// memory-only head. The backend's payload is the only source of proposed/applied values;
// nothing here invents a value from the display.
// ---------------------------------------------------------------------------------------
function enhancementPayloadClip(runtime, clipId) {
    const rows = runtime?.enhancement?.clips;
    if (!Array.isArray(rows)) return null;
    const key = String(clipId ?? "");
    return rows.find((row) => String(row?.clip_id ?? row?.clipId ?? "") === key) || null;
}

function enhancementPayloadGuide(runtime, clipId, guideId, position) {
    const clipRow = enhancementPayloadClip(runtime, clipId);
    const rows = Array.isArray(clipRow?.guides) ? clipRow.guides : [];
    const key = String(guideId ?? "");
    if (key) {
        const matched = rows.find((row) => String(row?.guide_id ?? row?.guideId ?? "") === key);
        if (matched) return matched;
    }
    return rows[position] || null;
}

// The resolved aligned count is the payload's per-clip `frame_count` whenever the backend
// supplied one; the local `_duration_to_frames` mirror is only the pre-payload fallback.
function enhancementClipFrameCount(runtime, clip) {
    const payload = enhancementPayloadClip(runtime, clip?.id);
    const value = payload?.frame_count ?? payload?.frameCount;
    if (Number.isInteger(value) && value > 0) return value;
    return h3FrameCountForDuration(clip?.duration);
}

// The count the fingerprint hashes. The backend derives it from the *authored duration*
// (`_duration_to_frames`), never from the last payload, so a duration edit that no submission
// has re-aligned yet still advances the head by exactly what the server would compute.
function authoredEnhancementFrameCount(clip) {
    return h3FrameCountForDuration(clip?.duration);
}

function enhancementClipFps(runtime, clip) {
    const payload = enhancementPayloadClip(runtime, clip?.id);
    const fps = Number(payload?.fps);
    return Number.isFinite(fps) && fps > 0 ? fps : FL2VA_FPS;
}

// The guide image's content identity, under the backend's own convention (never a path).
function enhancementGuideFrameIdentity(guide) {
    const frame = normalizeRefDescriptor(guide?.frame);
    const identity = String(frame?.id || frame?.ref_id || frame?.media_id || "").trim();
    return identity.toLowerCase();
}

function enhancementGuideOwnership(guide, payloadGuide) {
    const fromPayload = String(payloadGuide?.guide_ownership ?? payloadGuide?.guideOwnership ?? "");
    if (fromPayload === "pe" || fromPayload === "fixed") return fromPayload;
    return String(guide?.timing_mode ?? "").trim() === "pe" ? "pe" : "fixed";
}

function enhancementGuideLifecycle(payloadGuide) {
    const lifecycle = String(payloadGuide?.lifecycle ?? "");
    return ["authored", "proposed", "applied", "previous"].includes(lifecycle)
        ? lifecycle
        : "authored";
}

// A proposed frame is never rendered with the word Applied, and an applied frame is never
// invented from the display: both values come from the payload, and a null is "no
// proposal"/"not applied", never 0.
function enhancementGuideTimingResult(runtime, clip, guide, position, payloadGuide) {
    const frameCount = enhancementClipFrameCount(runtime, clip);
    const ownership = enhancementGuideOwnership(guide, payloadGuide);
    const payloadAuthored = payloadGuide?.authored_frame ?? payloadGuide?.authoredFrame;
    const authored = Number.isInteger(payloadAuthored)
        ? payloadAuthored
        : (Number.isInteger(guide?.frame_idx) ? guide.frame_idx : null);
    const proposedValue = payloadGuide?.proposed_frame ?? payloadGuide?.proposedFrame;
    const appliedValue = payloadGuide?.applied_frame ?? payloadGuide?.appliedFrame;
    const proposed = Number.isInteger(proposedValue) ? proposedValue : null;
    const applied = Number.isInteger(appliedValue) ? appliedValue : null;
    const lifecycle = enhancementGuideLifecycle(payloadGuide);
    if (ownership === "fixed") {
        if (authored === null) return "Fixed frame — (no index)";
        return `Fixed frame ${authored} (${guideTimestampText(authored, frameCount)})`;
    }
    if (lifecycle === "previous") {
        const shown = applied ?? proposed ?? authored;
        if (shown === null) return "PE chooses · Previous frame — (not applied)";
        return `PE chooses · Previous frame ${shown} (${guideTimestampText(shown, frameCount)})`;
    }
    if (applied !== null) {
        return `PE chooses · Applied frame ${applied} (${guideTimestampText(applied, frameCount)})`;
    }
    if (proposed !== null) {
        return `PE chooses · Proposed frame ${proposed} (${guideTimestampText(proposed, frameCount)})`;
    }
    return "PE chooses · no proposal";
}

function enhancementPayloadReviewState(runtime, clipId) {
    const payload = enhancementPayloadClip(runtime, clipId);
    const state = String(payload?.review_state ?? payload?.reviewState ?? "").trim();
    return ["authored", "proposed", "applied", "previous", "out_of_date"].includes(state)
        ? state
        : "";
}

function enhancementReviewStateText(state) {
    if (state === "proposed") return "Proposed";
    if (state === "applied") return "Applied";
    if (state === "previous") return "Previous";
    if (state === "out_of_date") return "Out of date";
    return "";
}

// ---- the memory-only head and the JS fingerprint mirror ---------------------------------
function enhancementHeadRecord(runtime) {
    if (!runtime) {
        return {
            revision: 0, generation: null, token: "", fingerprint: "", projectToken: "",
            verified: false, bound: false,
        };
    }
    if (!runtime.enhancementHead || typeof runtime.enhancementHead !== "object") {
        runtime.enhancementHead = {
            revision: 0,
            generation: null,
            token: "",
            fingerprint: "",
            projectToken: "",
            // Whether this browser has actually read the persisted head. A restored graph or a
            // cold page load starts unverified; only a readback, a declaration reply or a
            // status payload makes the head authoritative for this page.
            verified: false,
            bound: false,
        };
    }
    return runtime.enhancementHead;
}

function enhancementHeadRevision(runtime) {
    const head = enhancementHeadRecord(runtime);
    if (Number.isInteger(head.revision)) return head.revision;
    const fallback = runtime?.enhancement?.revision;
    return Number.isInteger(fallback) ? fallback : 0;
}

function adoptEnhancementHead(runtime, payload) {
    if (!runtime || !payload || typeof payload !== "object") return;
    const head = enhancementHeadRecord(runtime);
    const revision = payload.revision ?? payload.head_revision;
    if (Number.isInteger(revision)) head.revision = revision;
    const generation = payload.approval_generation ?? payload.approvalGeneration;
    if (generation !== undefined) head.generation = Number.isInteger(generation) ? generation : null;
    if (typeof payload.approval_token === "string") head.token = payload.approval_token;
    else if (typeof payload.approvalToken === "string") head.token = payload.approvalToken;
    if (typeof payload.fingerprint === "string") head.fingerprint = payload.fingerprint;
    const token = payload.project_token ?? payload.projectToken;
    if (typeof token === "string" && token) head.projectToken = token;
    if (Number.isInteger(revision) || (typeof token === "string" && token)) {
        // A payload that names a revision (or the head's own project token) is the server's
        // word about this owner's head: it is authoritative for this page from now on, and a
        // later payload supersedes a failed declaration's named state.
        head.verified = true;
        head.bound = true;
        if (Number.isInteger(revision)) {
            rememberEnhancementProjectToken(runtime);
            enhancementRuntimeState(runtime).headState = "bound";
        }
    }
    const enhancement = enhancementRuntimeState(runtime);
    const planState = payload.plan_state ?? payload.planState;
    if (typeof planState === "string") {
        // The one adoption point normalizes: a status payload and the state-route readback
        // travel through here, and neither may put a raw token (or an unqualified Automatic
        // member) into the state the region holds.
        enhancement.planState = normalizeFl2vaPlanState(
            planState,
            normalizeEnhancementMode(enhancement.mode) === "automatic",
        );
        enhancement.hasPayload = true;
    }
}

// ---- the arrival readback and the working-state declaration sender ----------------------
//
// The head is memory-only by contract, so a page reload starts without the head's project
// token. Two arrival outcomes follow from that and both are named states, never a silent
// "ready": a browser that holds the token re-reads the persisted head and adopts it (a head
// that moved makes the held review out of date), and a cold page whose readback is refused
// shows that the stored head could not be verified instead of presenting the stored review as
// current.
const ENHANCEMENT_STATE_ROUTE = "/h3_extender/enhancement/state";
// The settle window of one authored edit: a burst of keystrokes inside it collapses into one
// declaration, so a settled edit arrives exactly once.
const ENHANCEMENT_DECLARE_DEBOUNCE_MS = 200;
const ENHANCEMENT_HEAD_UNVERIFIED_TEXT =
    "The stored review could not be re-read for this project, so it is not shown as current. "
    + "Queue once to re-read the head.";
const ENHANCEMENT_DECLARATION_REJECTED_TEXT =
    "The working-state declaration was not accepted, so the stored review is not current. "
    + "Queue once to re-read the head.";
// The persisted subset of the closed plan-state set (1:1 with `FL2VA_ACTION_STATES` in
// `prompt_enhancement.py`): a declaration may only name one of these.
const FL2VA_ACTION_STATES = [
    "idle", "preparing", "ready", "generating", "applied", "interrupted", "stale",
];
// owner id -> the head's project token, for the lifetime of this page only. A workflow load or
// rebuild inside the same page constructs a fresh runtime and must still be able to present
// the token the execution path published; nothing here is persisted anywhere.
const enhancementHeadTokens = new Map();

function enhancementProjectToken(runtime, ownerId = "") {
    const head = enhancementHeadRecord(runtime);
    const own = String(head.projectToken || "");
    if (own) return own;
    const key = String(ownerId ?? "");
    return key ? String(enhancementHeadTokens.get(key) || "") : "";
}

function rememberEnhancementProjectToken(runtime) {
    const head = enhancementHeadRecord(runtime);
    const token = String(head.projectToken || "");
    const owner = String(runtime?.enhancementNode?.id ?? runtime?.nodeId ?? "");
    if (!token) return;
    if (!owner) return;
    enhancementHeadTokens.set(owner, token);
}

// The region's own plan state as one persisted action state. The closed vocabulary is the
// backend's; the region's status tokens map onto it, and an unqualified Automatic member keeps
// its base.
function enhancementActionState(runtime) {
    const enhancement = runtime?.enhancement || {};
    const plan = fl2vaPlanStateBase(String(enhancement.planState || ""));
    if (FL2VA_ACTION_STATES.includes(plan)) return plan;
    const status = String(enhancement.status || "");
    if (status === "ready") return "ready";
    if (status === "done") return "applied";
    if (status === "preparing" || status === "queued") return "preparing";
    if (status === "generating" || status === "rendering") return "generating";
    if (status === "interrupted") return "interrupted";
    if (status === "changed" || status === "stale" || status === "out_of_date") return "stale";
    if (status === "error" || status === "refused" || status === "invalid") return "stale";
    return "idle";
}

// A head that moved retires the review the page holds: ready/done become out of date, so
// Approve is disabled and the next action re-prepares against the new head.
function staleEnhancementAgainstHead(runtime, reason) {
    if (!runtime) return false;
    const enhancement = enhancementRuntimeState(runtime);
    if (normalizeEnhancementMode(enhancement.mode) === "off") return false;
    const status = String(enhancement.status || "");
    if (status !== "ready" && status !== "done") return false;
    enhancement.status = "changed";
    if (runtime?.state?.generation_mode === "fl2va" && enhancement.planState) {
        enhancement.planState = normalizeFl2vaPlanState(
            "stale",
            normalizeEnhancementMode(enhancement.mode) === "automatic",
        );
    }
    enhancement.applied = false;
    enhancement.superseded = false;
    if (!Array.isArray(enhancement.changeCategories)) enhancement.changeCategories = [];
    const label = capEnhancementText(reason, 40).trim() || "the stored head moved";
    if (!enhancement.changeCategories.includes(label)) enhancement.changeCategories.push(label);
    return true;
}

function enhancementHeadReadAllowed(node, runtime) {
    if (!node || !runtime) return false;
    if (!enhancementFl2vaMode(runtime)) return false;
    return normalizeEnhancementMode(currentEnhancementMode(node, runtime)) !== "off";
}

// One GET on the existing internal state route: the server's head readback for this owner.
// It creates, binds and advances nothing, and it is the only reason a reload can show a
// server-side stale or foreign head instead of presenting the stored review as current.
async function refreshEnhancementHead(node, runtime) {
    if (!enhancementHeadReadAllowed(node, runtime)) return null;
    if (runtime.enhancementHeadRead) return runtime.enhancementHeadRead;
    const owner = String(node?.id ?? "");
    if (!owner) return null;
    if (typeof fetch !== "function" || !api || typeof api.apiURL !== "function") return null;
    const enhancement = enhancementRuntimeState(runtime);
    const readFor = enhancement;
    const query = `owner_id=${encodeURIComponent(owner)}`
        + `&project_token=${encodeURIComponent(enhancementProjectToken(runtime, owner))}`;
    enhancement.headState = "reading";
    const task = (async () => {
        try {
            const response = await fetch(
                api.apiURL(`${ENHANCEMENT_STATE_ROUTE}?${query}`),
                { cache: "no-store" },
            );
            const payload = await response.json().catch(() => ({}));
            return {
                status: Number(response?.status) || 0,
                ok: response?.ok !== false,
                payload: payload && typeof payload === "object" ? payload : {},
            };
        } catch (_) {
            return { status: 0, ok: false, payload: {} };
        }
    })();
    runtime.enhancementHeadRead = task
        .then((answer) => {
            runtime.enhancementHeadRead = null;
            // A mode switch to Off replaces the region's state wholesale; a late readback
            // must not paint into a region that no longer exists.
            if (runtime.enhancement === readFor) adoptEnhancementHeadReadback(node, runtime, answer);
            return answer;
        })
        .catch(() => {
            runtime.enhancementHeadRead = null;
            return null;
        });
    return runtime.enhancementHeadRead;
}

function adoptEnhancementHeadReadback(node, runtime, answer) {
    if (!runtime) return false;
    const enhancement = enhancementRuntimeState(runtime);
    const head = enhancementHeadRecord(runtime);
    const payload = answer?.payload || {};
    if (!answer || answer.ok === false || payload.ok === false) {
        // A refused readback is a named state, never a silent success: a foreign token, a busy
        // record and an unavailable route all mean this page cannot vouch for the stored head.
        head.verified = false;
        head.bound = false;
        enhancement.headState = String(payload.reason || "") === "foreign_project"
            ? "foreign"
            : "unavailable";
        staleEnhancementAgainstHead(runtime, "the stored review could not be re-read");
        enhancement.message = capEnhancementText(
            ENHANCEMENT_HEAD_UNVERIFIED_TEXT,
            ENHANCEMENT_MESSAGE_LIMIT,
        );
        paintEnhancementRegion(node || runtime.enhancementNode || null, runtime);
        return false;
    }
    const reported = payload.revision ?? payload.head_revision;
    const revision = Number.isInteger(reported) ? reported : 0;
    const bound = Boolean(payload.bound);
    const previousRevision = enhancementHeadRevision(runtime);
    const previousFingerprint = String(head.fingerprint || "");
    head.verified = true;
    head.bound = bound;
    enhancement.headState = bound ? "bound" : "unbound";
    if (!bound) {
        // Nothing is bound for this owner: no stored record may be promoted to current, and a
        // local proposal cannot outlive the record it was prepared against.
        head.revision = 0;
        head.fingerprint = "";
        head.generation = null;
        head.token = "";
        head.projectToken = "";
        staleEnhancementAgainstHead(runtime, "no stored head is bound");
        paintEnhancementRegion(node || runtime.enhancementNode || null, runtime);
        return true;
    }
    // The head is monotonic: a slower readback that resolves after a newer payload or
    // declaration can never rewind what this page already adopted.
    const fresh = revision >= previousRevision;
    if (fresh && Number.isInteger(reported)) head.revision = revision;
    const fingerprint = typeof payload.fingerprint === "string" ? payload.fingerprint : "";
    if (fresh && fingerprint) head.fingerprint = fingerprint;
    const generation = payload.approval_generation ?? payload.approvalGeneration;
    if (fresh && generation !== undefined) {
        head.generation = Number.isInteger(generation) ? generation : null;
    }
    if (fresh && typeof payload.approval_token === "string") head.token = payload.approval_token;
    const projectToken = payload.project_token ?? payload.projectToken;
    if (fresh && typeof projectToken === "string" && projectToken) head.projectToken = projectToken;
    const snapshot = payload.snapshot_id ?? payload.snapshotId;
    if (snapshot !== undefined) {
        enhancement.snapshotId = typeof snapshot === "string" && snapshot ? snapshot : null;
    }
    if (fresh && (revision > previousRevision || (fingerprint && fingerprint !== previousFingerprint))) {
        staleEnhancementAgainstHead(runtime, "the stored head moved");
    }
    paintEnhancementRegion(node || runtime.enhancementNode || null, runtime);
    return true;
}

function enhancementDeclarationRecord(runtime) {
    if (!runtime) return { timer: null, inFlight: false, pending: false, seq: 0, issued: 0 };
    if (!runtime.enhancementDeclaration || typeof runtime.enhancementDeclaration !== "object") {
        runtime.enhancementDeclaration = {
            timer: null, inFlight: false, pending: false, seq: 0, issued: 0,
        };
    }
    return runtime.enhancementDeclaration;
}

// A fresh, monotonic, memory-only sequence. The backend's fence is the persisted
// `last_declaration_seq`, which the readback deliberately does not disclose, so a per-page
// counter restarting at 1 after a reload would be a replayed arrival forever. A time-ordered
// value keeps this client's own declarations monotonic across reloads and persists nothing.
function nextEnhancementDeclarationSeq(runtime) {
    const record = enhancementDeclarationRecord(runtime);
    const previous = Number(record.seq || 0);
    const now = Number(Date.now()) || 0;
    const next = Math.max(previous + 1, now);
    record.seq = next;
    return next;
}

function freshEnhancementDeclarationId(runtime) {
    const record = enhancementDeclarationRecord(runtime);
    record.issued = Number(record.issued || 0) + 1;
    const time = Date.now().toString(36);
    const issued = record.issued.toString(36);
    const random = Math.random().toString(36).slice(2, 8);
    return `declare-${time}-${issued}-${random}`;
}

function enhancementDeclarationAllowed(node, runtime) {
    if (!node || !runtime) return false;
    if (normalizeEnhancementMode(currentEnhancementMode(node, runtime)) === "off") return false;
    return enhancementFl2vaMode(runtime);
}

// One declaration per settled authored edit. A burst inside the settle window collapses into
// the single pending declaration (which reads the newest authored state when it runs), and a
// change arriving while a declaration is in flight collapses into one follow-up.
function requestEnhancementDeclaration(node, runtime, category = "") {
    if (!enhancementDeclarationAllowed(node, runtime)) return false;
    if (runtime.hydrating) return false;
    const record = enhancementDeclarationRecord(runtime);
    record.category = capEnhancementText(category, 40).trim() || record.category || "";
    if (record.inFlight) {
        record.pending = true;
        return true;
    }
    if (record.timer) return true;
    if (typeof setTimeout !== "function") {
        void sendEnhancementWorkingState(node, runtime);
        return true;
    }
    record.timer = setTimeout(() => {
        record.timer = null;
        void sendEnhancementWorkingState(node, runtime);
    }, ENHANCEMENT_DECLARE_DEBOUNCE_MS);
    return true;
}

function cancelEnhancementDeclaration(runtime) {
    const record = runtime?.enhancementDeclaration;
    if (!record || typeof record !== "object") return false;
    if (record.timer && typeof clearTimeout === "function") clearTimeout(record.timer);
    record.timer = null;
    record.pending = false;
    return true;
}

// A declaration deferred by an in-flight prompt-only pass is released here: the pass's own
// terminal path calls this, so the arrival lands exactly once and only after the region is
// free. It is a no-op when nothing was deferred.
function flushDeferredEnhancementDeclaration(runtime) {
    const record = runtime?.enhancementDeclaration;
    if (!record || typeof record !== "object" || !record.pending) return false;
    const node = runtime.enhancementNode || null;
    if (!node || !enhancementDeclarationAllowed(node, runtime)) {
        record.pending = false;
        return false;
    }
    if (record.inFlight || enhancementPromptOnlyBusy(runtime)) return false;
    record.pending = false;
    if (typeof setTimeout !== "function") {
        void sendEnhancementWorkingState(node, runtime);
        return true;
    }
    if (record.timer && typeof clearTimeout === "function") clearTimeout(record.timer);
    record.timer = setTimeout(() => {
        record.timer = null;
        void sendEnhancementWorkingState(node, runtime);
    }, 0);
    return true;
}

// The coalescing declaration sender of the arrival channel. It never uses the queue
// submission carrier (zero provider calls), never constructs an approval envelope, keeps its
// body to exactly the seven declared members, and never fires for an unchanged fingerprint -
// the same "writes nothing" rule the backend applies.
async function sendEnhancementWorkingState(node, runtime) {
    if (!enhancementDeclarationAllowed(node, runtime)) return false;
    const record = enhancementDeclarationRecord(runtime);
    if (record.inFlight) {
        record.pending = true;
        return false;
    }
    if (enhancementPromptOnlyBusy(runtime)) {
        // A prompt-only pass in flight owns the region: an arrival must never interleave with
        // the submission whose result the user is waiting for. The declaration waits for the
        // pass's own terminal path (`flushDeferredEnhancementDeclaration`), so no timer chain
        // re-arms against a pass that never settles, and none is lost while one is running.
        record.pending = true;
        return false;
    }
    const owner = String(node?.id ?? "");
    if (!owner) return false;
    const token = enhancementProjectToken(runtime, owner);
    if (!token) {
        // The server mints the project token on the first execution and the browser learns it
        // from a readback; without it the route refuses by design, so no token is invented.
        record.pending = false;
        return false;
    }
    const fingerprint = await enhancementFingerprint(runtime);
    if (!enhancementFingerprintIsCanonical(fingerprint)) {
        record.pending = false;
        return false;
    }
    const head = enhancementHeadRecord(runtime);
    if (fingerprint === String(head.fingerprint || "")) {
        record.pending = false;
        return false;
    }
    if (typeof fetch !== "function" || !api || typeof api.apiURL !== "function") return false;
    const enhancement = enhancementRuntimeState(runtime);
    const body = {
        owner_id: owner,
        project_token: token,
        declaration_id: freshEnhancementDeclarationId(runtime),
        seq: nextEnhancementDeclarationSeq(runtime),
        revision: enhancementHeadRevision(runtime),
        fingerprint,
        action_state: enhancementActionState(runtime),
    };
    record.inFlight = true;
    const category = String(record.category || "");
    record.category = "";
    let accepted = false;
    try {
        const response = await fetch(api.apiURL(ENHANCEMENT_STATE_ROUTE), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok) {
            // A refused declaration is its own bounded state: the review is not presented as
            // current, the authored state and any approval are untouched, and nothing retries
            // on its own - the next authored change sends again.
            head.verified = false;
            enhancement.headState = "declaration-rejected";
            enhancement.message = capEnhancementText(
                ENHANCEMENT_DECLARATION_REJECTED_TEXT,
                ENHANCEMENT_MESSAGE_LIMIT,
            );
            record.pending = false;
            paintEnhancementRegion(node, runtime);
            return false;
        }
        accepted = true;
        head.verified = true;
        if (payload.bound === false) {
            // The backend acknowledges an owner with no record as unbound without creating or
            // binding anything: the page adopts that answer instead of inventing a head.
            head.bound = false;
            head.revision = 0;
            head.fingerprint = "";
            head.generation = null;
            head.token = "";
            head.projectToken = "";
            enhancement.headState = "unbound";
            record.pending = false;
            paintEnhancementRegion(node, runtime);
            return true;
        }
        head.bound = true;
        const revision = payload.revision ?? payload.head_revision;
        if (Number.isInteger(revision)) head.revision = revision;
        // The server advanced to exactly the fingerprint this declaration carried, so this
        // page now knows the head's content even when the reply omits it.
        head.fingerprint = typeof payload.fingerprint === "string" && payload.fingerprint
            ? payload.fingerprint
            : fingerprint;
        const generation = payload.approval_generation ?? payload.approvalGeneration;
        if (Number.isInteger(generation)) head.generation = generation;
        if (typeof payload.approval_token === "string") head.token = payload.approval_token;
        const projectToken = payload.project_token ?? payload.projectToken;
        if (typeof projectToken === "string" && projectToken) {
            head.projectToken = projectToken;
            rememberEnhancementProjectToken(runtime);
        }
        enhancement.headState = "declared";
        if (payload.changed === true) {
            staleEnhancementAgainstHead(runtime, category || "the stored head advanced");
        }
        paintEnhancementRegion(node, runtime);
        return true;
    } catch (_) {
        head.verified = false;
        enhancement.headState = "declaration-rejected";
        enhancement.message = capEnhancementText(
            ENHANCEMENT_DECLARATION_REJECTED_TEXT,
            ENHANCEMENT_MESSAGE_LIMIT,
        );
        record.pending = false;
        paintEnhancementRegion(node, runtime);
        return false;
    } finally {
        record.inFlight = false;
        // One follow-up at most, and never after a rejection (that would be a retry loop).
        if (accepted && record.pending && !record.timer && typeof setTimeout === "function") {
            record.pending = false;
            record.timer = setTimeout(() => {
                record.timer = null;
                void sendEnhancementWorkingState(node, runtime);
            }, ENHANCEMENT_DECLARE_DEBOUNCE_MS);
        }
    }
}

// The linked LLMModelPicker is another node's widget, so a model change is the one authored
// fingerprint field this module is never told about. It is observed at the region's own read
// point, change-driven: the first look records the value, and only a value that actually
// differs from the last observed one requests a declaration. A repaint that observes nothing
// new declares nothing.
function noteEnhancementModelObservation(node, runtime) {
    if (!node || !runtime || runtime.hydrating) return;
    const resolved = resolvedEnhancementModelValue(node);
    if (runtime.enhancementModelObserved === undefined) {
        runtime.enhancementModelObserved = resolved;
        return;
    }
    if (runtime.enhancementModelObserved === resolved) return;
    runtime.enhancementModelObserved = resolved;
    requestEnhancementDeclaration(node, runtime, "model");
}

// Python's `normalize_brief`: strip trailing whitespace per line and surrounding whitespace.
function pythonNormalizeBrief(value) {
    const raw = String(value ?? "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    return raw.split("\n").map((line) => line.replace(/\s+$/, "")).join("\n").trim();
}

// `json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=True)`.
function pythonJsonString(value) {
    return JSON.stringify(String(value)).replace(/[\u007f-\uffff]/g, (character) => (
        `\\u${character.charCodeAt(0).toString(16).padStart(4, "0")}`
    ));
}

function pythonJsonValue(value) {
    if (value === null || value === undefined) return "null";
    if (typeof value === "boolean") return value ? "true" : "false";
    if (typeof value === "number") return Number.isFinite(value) ? String(value) : "null";
    if (typeof value === "string") return pythonJsonString(value);
    if (Array.isArray(value)) return `[${value.map(pythonJsonValue).join(",")}]`;
    const keys = Object.keys(value).sort();
    return `{${keys.map((key) => `${pythonJsonString(key)}:${pythonJsonValue(value[key])}`).join(",")}}`;
}

function fl2vaRecipeText(value) {
    if (value === null || value === undefined) return "";
    if (typeof value === "boolean") return value ? "True" : "False";
    return String(value);
}

function fl2vaRecipeIndex(value) {
    if (typeof value === "number" && Number.isInteger(value)) return value;
    return ["not-an-integer", fl2vaRecipeText(value)];
}

function resolvedEnhancementModelValue(node) {
    const nativeValue = String(getWidget(node, "enhancement_model")?.value ?? "").trim();
    const entry = findInputEntry(node, "enhancement_model");
    if (entry && inputConnected(entry.input)) {
        const resolved = linkedModelValue(linkedInputOriginNode(node, "enhancement_model"));
        return resolved || nativeValue;
    }
    return nativeValue;
}

// The JS mirror of `prompt_enhancement.fl2va_input_fingerprint`. The recipe is fixed: the
// mode, brief, system prompt/model, ordered clip ids, aligned timing, First/Last presence
// and the ordered guide rows with their ownership and authored indices.
async function enhancementFingerprint(runtime) {
    const node = runtime?.enhancementNode || null;
    const state = runtime?.state || {};
    const clips = Array.isArray(state.clips) ? state.clips : [];
    const clipIds = clips.map((clip) => String(clip?.id ?? ""));
    const timing = {};
    const anchors = {};
    const guides = {};
    for (const clip of clips) {
        const clipId = String(clip?.id ?? "");
        timing[clipId] = {
            frame_count: fl2vaRecipeIndex(authoredEnhancementFrameCount(clip)),
            fps: FL2VA_FPS,
        };
        anchors[clipId] = {
            first: Boolean(clip?.first_frame),
            last: Boolean(clip?.last_frame),
        };
        guides[clipId] = normalizeGuideList(clip).map((row) => [
            String(row?.guide_id ?? ""),
            enhancementGuideFrameIdentity(row),
            fl2vaRecipeIndex(row?.frame_idx),
            String(row?.timing_mode ?? ""),
        ]);
    }
    const brief = pythonNormalizeBrief(
        getWidget(node, "scene_brief")?.value ?? runtime?.enhancementBriefInput?.value ?? "",
    );
    const systemPrompt = String(
        getWidget(node, "enhancement_system_prompt")?.value
        ?? runtime?.enhancementSystemPromptInput?.value
        ?? "",
    );
    const model = resolvedEnhancementModelValue(node);
    const payload = {
        v: 1,
        mode: normalizeEnhancementMode(runtime?.enhancement?.mode),
        brief,
        system_prompt: systemPrompt,
        model,
        clip_ids: clipIds,
        timing,
        anchors,
        guides,
    };
    const subtle = globalThis.crypto?.subtle;
    if (!subtle || typeof subtle.digest !== "function") return "";
    const digest = await subtle.digest("SHA-256", utf8Bytes(pythonJsonValue(payload)));
    return Array.from(new Uint8Array(digest))
        .map((byte) => byte.toString(16).padStart(2, "0"))
        .join("");
}

// The bounded toggle context the working-state route receives. It is built before the
// request and stores exactly the seven declared members.
function buildEnhancementGuideToggleContext(runtime, clip, guide) {
    const authored = Number.isInteger(guide?.frame_idx)
        ? guide.frame_idx
        : (Number.isFinite(Number(guide?.frame_idx)) ? Math.trunc(Number(guide.frame_idx)) : 0);
    return {
        clip_id: String(clip?.id ?? ""),
        guide_id: String(guide?.guide_id ?? ""),
        image_id: enhancementGuideFrameIdentity(guide),
        authored_frame: authored,
        frame_count: enhancementClipFrameCount(runtime, clip),
        revision: enhancementHeadRevision(runtime),
        fingerprint: "",
    };
}

// One serialized guide-mode toggle on the existing internal `/h3_extender/enhancement/state`
// route (never the queue submission carrier, never a provider call). The reply's pinned
// value is adopted only when its context still matches the current authored state.
async function sendEnhancementGuideToggle(node, runtime, context) {
    if (!node || !runtime || !context) return false;
    const token = String(enhancementHeadRecord(runtime).projectToken || "");
    if (!token) {
        // The server mints the project token on the first execution and the browser learns
        // it from a readback; without it the route refuses by design, so the local intent
        // stays pending rather than being sent with an invented token.
        runtime.enhancementPendingGuideToggle = context;
        return false;
    }
    let fingerprint = String(context.fingerprint || "");
    if (!fingerprint) fingerprint = await enhancementFingerprint(runtime);
    if (!fingerprint) {
        runtime.enhancementPendingGuideToggle = context;
        return false;
    }
    context.fingerprint = fingerprint;
    runtime.enhancementPendingGuideToggle = context;
    try {
        const response = await fetch(api.apiURL("/h3_extender/enhancement/state"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                owner_id: String(node.id ?? ""),
                project_token: token,
                guide_toggle: { ...context },
            }),
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || !payload?.ok) {
            enhancementRuntimeState(runtime).message = capEnhancementText(
                `The guide timing change could not be sent (${response.status || "error"}).`,
                ENHANCEMENT_MESSAGE_LIMIT,
            );
            paintEnhancementRegion(node, runtime);
            return false;
        }
        adoptEnhancementHead(runtime, payload);
        const updates = Array.isArray(payload.guide_updates) ? payload.guide_updates : [];
        const clip = (runtime.state?.clips || []).find(
            (item) => String(item?.id ?? "") === String(context.clip_id),
        );
        const guide = clip && Array.isArray(clip.guides)
            ? clip.guides.find(
                (row) => String(row?.guide_id ?? "") === String(context.guide_id),
            )
            : null;
        const stillCurrent = Boolean(
            clip && guide
            && String(context.image_id) === enhancementGuideFrameIdentity(guide)
            && Number(context.authored_frame) === Number(guide.frame_idx),
        );
        if (stillCurrent && updates.length) {
            const update = updates.find(
                (row) => String(row?.guide_id ?? "") === String(context.guide_id),
            );
            if (update && Number.isInteger(update.authored_frame)
                && update.authored_frame !== guide.frame_idx) {
                guide.frame_idx = update.authored_frame;
                updateHidden(node, runtime);
                captureNativeWorkflowState(node, runtime);
                render(node, runtime);
            }
        }
        runtime.enhancementPendingGuideToggle = null;
        return true;
    } catch (error) {
        enhancementRuntimeState(runtime).message = capEnhancementText(
            "The guide timing change could not be sent. Check the connection and try again.",
            ENHANCEMENT_MESSAGE_LIMIT,
        );
        paintEnhancementRegion(node, runtime);
        return false;
    }
}

// Capture and restore the presentation state a repaint must never steal: keyboard focus,
// an uncommitted field value, the element scroll positions and the review-text selection.
function walkDom(root, visit) {
    if (!root || typeof root !== "object") return;
    visit(root);
    const children = Array.isArray(root.children) ? root.children : [];
    for (const child of children) walkDom(child, visit);
}

function findDomByNav(root, nav) {
    let found = null;
    walkDom(root, (element) => {
        if (!found && element?.dataset?.aiNav === nav) found = element;
    });
    return found;
}

function captureReviewSelection(element) {
    if (!element) return null;
    const selection = globalThis.window?.getSelection?.();
    if (selection && selection.rangeCount) {
        const range = selection.getRangeAt(0);
        const startNode = range?.startContainer;
        const endNode = range?.endContainer;
        const within = (node) => Boolean(node) && (node === element || node.parentNode === element);
        if (within(startNode) && within(endNode)) {
            return { start: Number(range.startOffset) || 0, end: Number(range.endOffset) || 0 };
        }
    }
    if (Number.isInteger(element.selectionStart) && Number.isInteger(element.selectionEnd)) {
        return { start: element.selectionStart, end: element.selectionEnd };
    }
    return null;
}

function restoreReviewSelection(element, range) {
    if (!element || !range) return;
    element.selectionStart = range.start;
    element.selectionEnd = range.end;
    try {
        const selection = globalThis.window?.getSelection?.();
        if (selection && typeof globalThis.document?.createRange === "function") {
            const next = globalThis.document.createRange();
            next.setStart(element, range.start);
            next.setEnd(element, range.end);
            selection.removeAllRanges();
            selection.addRange(next);
        }
    } catch (_) {}
}

function captureEnhancementSurfaceState(runtime) {
    const saved = {
        focusNav: "",
        focusValue: undefined,
        focusSelection: null,
        focusScroll: null,
        promptClip: "",
        promptScroll: null,
        navScroll: new Map(),
        guideScroll: new Map(),
    };
    const active = globalThis.document?.activeElement || null;
    if (active) {
        if (active.dataset?.aiNav) saved.focusNav = String(active.dataset.aiNav);
        if (active.dataset?.h3PromptClipId) saved.promptClip = String(active.dataset.h3PromptClipId);
        if (saved.focusNav && Object.prototype.hasOwnProperty.call(active, "value")) {
            saved.focusValue = active.value;
        }
        saved.focusSelection = captureReviewSelection(active);
        saved.focusScroll = { top: Number(active.scrollTop) || 0, left: Number(active.scrollLeft) || 0 };
    }
    walkDom(runtime?.cards, (element) => {
        const nav = element?.dataset?.aiNav;
        if (nav && (Number(element.scrollTop) || Number(element.scrollLeft))) {
            saved.navScroll.set(String(nav), {
                top: Number(element.scrollTop) || 0,
                left: Number(element.scrollLeft) || 0,
            });
        }
        const guideClip = element?.dataset?.h3GuideStripClipId;
        if (guideClip && (Number(element.scrollTop) || Number(element.scrollLeft))) {
            saved.guideScroll.set(String(guideClip), {
                top: Number(element.scrollTop) || 0,
                left: Number(element.scrollLeft) || 0,
            });
        }
    });
    return saved;
}

function restoreEnhancementSurfaceState(runtime, saved) {
    if (!runtime || !saved) return;
    walkDom(runtime?.cards, (element) => {
        const nav = element?.dataset?.aiNav;
        if (nav && saved.navScroll.has(String(nav))) {
            const savedScroll = saved.navScroll.get(String(nav));
            element.scrollTop = savedScroll.top;
            element.scrollLeft = savedScroll.left;
        }
        const guideClip = element?.dataset?.h3GuideStripClipId;
        if (guideClip && saved.guideScroll.has(String(guideClip))) {
            const savedScroll = saved.guideScroll.get(String(guideClip));
            element.scrollTop = savedScroll.top;
            element.scrollLeft = savedScroll.left;
        }
    });
    if (saved.promptClip && runtime.promptInputs instanceof Map) {
        const prompt = runtime.promptInputs.get(String(saved.promptClip));
        if (prompt) {
            try { prompt.focus({ preventScroll: true }); } catch (_) {
                try { prompt.focus(); } catch (_) {}
            }
            if (saved.focusValue !== undefined) prompt.value = saved.focusValue;
            restoreReviewSelection(prompt, saved.focusSelection);
            if (saved.focusScroll) {
                prompt.scrollTop = saved.focusScroll.top;
                prompt.scrollLeft = saved.focusScroll.left;
            }
        }
    }
    if (!saved.focusNav) return;
    const target = findDomByNav(runtime?.cards, saved.focusNav);
    if (!target) return;
    if (saved.focusValue !== undefined && Object.prototype.hasOwnProperty.call(target, "value")) {
        // A repaint never overwrites a value the user typed but has not committed.
        target.value = saved.focusValue;
    }
    try { target.focus({ preventScroll: true }); } catch (_) {
        try { target.focus(); } catch (_) {}
    }
    restoreReviewSelection(target, saved.focusSelection);
    if (saved.focusScroll) {
        target.scrollTop = saved.focusScroll.top;
        target.scrollLeft = saved.focusScroll.left;
    }
}

function render(node, runtime) {
    const { state, cards, counter, status } = runtime;
    // Keep the strip viewports across the rebuild, except after a project
    // load, New Project or a REF2VA/FL2VA switch, which start at clip 1.
    const resetStripScroll = Boolean(runtime.resetStripScroll);
    runtime.resetStripScroll = false;
    if (resetStripScroll) runtime.cardsNavigation = null;
    const cardsScroll = resetStripScroll ? { left: 0, top: 0 } : captureStripScroll(cards);
    // render() rebuilds every card. Capture textarea-local UI state first so
    // long prompts do not jump back to the top after progress/status updates.
    capturePromptUiState(runtime);
    const surfaceState = captureEnhancementSurfaceState(runtime);
    cards.replaceChildren();
    // The cards are rebuilt below: drop the stale review-node and prompt-input registries
    // so a paint between the clear and the rebuild cannot touch detached elements.
    if (runtime.enhancementCardNodes instanceof Map) runtime.enhancementCardNodes.clear();
    if (runtime.promptInputs instanceof Map) runtime.promptInputs.clear();

    const fl2vaMode = state.generation_mode === "fl2va";
    const independentRef2va = ref2vaIndependentMode(state);
    const randomAccess = fl2vaMode || independentRef2va;
    syncModeSpecificNativeWidgets(node, runtime);
    renderMediaStrip(node, runtime, fl2vaMode);
    if (runtime.modeButton) {
        runtime.modeButton.textContent = fl2vaMode ? "MODE: FL2VA" : "MODE: REF2VA";
    }
    if (runtime.motionButton) {
        runtime.motionButton.style.display = fl2vaMode ? "none" : "inline-block";
        runtime.motionButton.textContent = state.motion_context === false ? "MOTION: OFF" : "MOTION: ON";
        runtime.motionButton.title = state.motion_context === false
            ? "Independent Ref2VA clips: no Motion Context; reruns and edits stay targeted"
            : "Causal Ref2VA chain: each clip receives Motion Context from the previous clip";
    }
    const refineOn = boolValue(runtime.refineEnabledWidget?.value, false);
    const refineUiBusy = projectBusy(runtime);
    state.refine_enabled = refineOn;
    if (runtime.refineButton) {
        runtime.refineButton.disabled = refineUiBusy;
        runtime.refineButton.textContent = refineOn ? "REFINE: ON" : "REFINE: OFF";
        runtime.refineButton.title = refineOn
            ? "Direct latent upscale + refine is active; changing it invalidates generated clips"
            : "Enable direct latent upscale + H3 refine";
        runtime.refineButton.style.fontWeight = "700";
        runtime.refineButton.style.border = refineOn
            ? "1px solid rgba(191,166,255,.78)"
            : "1px solid rgba(255,255,255,.18)";
        runtime.refineButton.style.background = refineOn
            ? "rgba(112,78,190,.34)"
            : "rgba(255,255,255,.055)";
        runtime.refineButton.style.boxShadow = refineOn
            ? "0 0 0 1px rgba(145,110,230,.18) inset"
            : "none";
    }
    if (runtime.refinePanel) {
        runtime.refinePanel.style.display = refineOn ? "block" : "none";
        const shouldOpen = Boolean(runtime.refineSettingsOpen);
        if (runtime.refinePanel.open !== shouldOpen) runtime.refinePanel.open = shouldOpen;
    }
    if (runtime.refineScaleInput) {
        runtime.refineScaleInput.value = String(runtime.refineScaleWidget?.value ?? 1.5);
        runtime.refineScaleInput.disabled = refineUiBusy;
    }
    if (runtime.refineStepsInput) {
        runtime.refineStepsInput.value = String(runtime.refineStepsWidget?.value ?? 4);
        runtime.refineStepsInput.disabled = refineUiBusy;
    }
    if (runtime.refineDenoiseInput) {
        runtime.refineDenoiseInput.value = String(runtime.refineDenoiseWidget?.value ?? 0.30);
        runtime.refineDenoiseInput.disabled = refineUiBusy;
    }
    if (runtime.refineTargetLabel) {
        const target = currentRefineTargetResolution(node, runtime);
        runtime.refineTargetLabel.textContent = target
            ? `Final video: ${target.width} × ${target.height}`
            : "Final video: —";
    }
    const sourceVideo = activeContinueVideoDescriptor(runtime);
    if (runtime.generationModeWidget) runtime.generationModeWidget.value = fl2vaMode ? "fl2va" : "ref2va";
    if (runtime.motionContextWidget) runtime.motionContextWidget.value = state.motion_context !== false;
    if (runtime.refsSection) runtime.refsSection.style.display = "block";
    if (runtime.interruptButton) {
        const active = ["preparing", "sampling", "refining", "complete"].includes(String(runtime.activePhase || ""));
        const fullBatch = String(getWidget(node, "run_mode")?.value || "clip_by_clip") === "full_batch";
        runtime.interruptButton.style.display = active && fullBatch ? "inline-block" : "none";
        runtime.interruptButton.disabled = !active || !fullBatch || Boolean(runtime.interruptRequested || runtime.interruptRequestBusy);
        runtime.interruptButton.textContent = runtime.interruptRequested ? "Stopping…" : "Interrupt";
    }
    counter.textContent = fl2vaMode
        ? `${state.clips.length} plan${state.clips.length > 1 ? "s" : ""} • FL2VA`
        : sourceVideo
            ? `Clip 0 + ${state.clips.length} generated • ${refCount(runtime)} ref${refCount(runtime) === 1 ? "" : "s"}`
            : `${state.clips.length} clip${state.clips.length > 1 ? "s" : ""} • ${refCount(runtime)} ref${refCount(runtime) === 1 ? "" : "s"}${independentRef2va ? " • independent" : ""}`;
    status.textContent = runtime.statusText || "Ready";

    // Prompt enhancement (AC5): the region repaints from runtime.enhancement only.
    paintEnhancementRegion(node, runtime);

    if (sourceVideo) renderContinueVideoCard(node, runtime);

    state.clips.forEach((clip, index) => {
        const card = document.createElement("div");
        card.className = "h3-extender-card";
        card.dataset.clipIndex = String(index);
        card.style.flex = `0 0 ${CARD_WIDTH}px`;
        card.style.width = `${CARD_WIDTH}px`;
        card.style.boxSizing = "border-box";
        card.style.padding = "9px";
        card.style.borderRadius = "8px";
        card.style.background = "rgba(20,20,20,.72)";
        card.style.border = "1px solid rgba(255,255,255,.13)";
        card.style.display = "flex";
        card.style.flexDirection = "column";
        card.style.minHeight = `${cardMinHeightForState(state)}px`;

        const st = cardStatus(node, runtime, clip, index);
        if (st === "rendering") {
            card.style.border = "3px solid rgba(70,210,255,1)";
            card.style.boxShadow = "0 0 0 1px rgba(70,210,255,.25), 0 0 16px rgba(70,210,255,.38)";
            card.style.background = "rgba(24,40,46,.88)";
        } else if (st === "validated") {
            card.style.borderColor = "rgba(80,210,120,.8)";
        } else if (st === "computed" || st === "candidate" || st === "current") {
            card.style.borderColor = "rgba(255,180,60,.9)";
        } else if (st === "cached") {
            card.style.borderColor = "rgba(90,155,230,.65)";
        }

        const head = document.createElement("div");
        head.style.display = "flex";
        head.style.alignItems = "center";
        head.style.gap = "7px";
        head.style.marginBottom = "5px";

        const title = document.createElement("strong");
        title.textContent = `CLIP ${index + 1}`;
        title.style.flex = "0 0 auto";
        title.style.whiteSpace = "nowrap";

        const name = document.createElement("input");
        name.type = "text";
        name.value = clip.name || "";
        name.placeholder = "name";
        name.title = "Optional clip/card name";
        name.style.flex = "1 1 0";
        name.style.minWidth = "0";
        name.style.height = "22px";
        name.style.boxSizing = "border-box";
        name.style.background = "rgba(0,0,0,.22)";
        name.style.border = "1px solid rgba(255,255,255,.12)";
        name.style.color = "inherit";
        name.style.borderRadius = "4px";
        name.style.padding = "2px 5px";
        name.style.fontSize = "11px";
        name.addEventListener("input", () => {
            if (name.value === clip.name) return;
            clip.name = name.value;
            updateHidden(node, runtime);
            markEnhancementChanged(runtime, "clips/references");
            // Keep focus while typing; no DOM rebuild here.
        });

        const colorWrap = document.createElement("div");
        colorWrap.style.display = "flex";
        colorWrap.style.alignItems = "center";
        colorWrap.style.gap = "2px";
        colorWrap.style.flex = "0 0 auto";

        const colorButton = document.createElement("button");
        colorButton.type = "button";
        colorButton.textContent = "🎨";
        const colorBusy = ["preparing", "sampling", "refining", "complete"].includes(String(runtime.activePhase || ""));
        const colorCached = randomAccess
            ? runtime.cachedClipIds?.has(String(clip.id))
            : index < Number(runtime.cachedCount || 0);
        colorButton.title = colorBusy
            ? "Color editing is disabled while the Extender is rendering"
            : colorCached
                ? "Edit color for this decoded clip"
                : "Color editor becomes available after this clip has been decoded";
        colorButton.disabled = colorBusy || !colorCached;
        colorButton.style.width = "27px";
        colorButton.style.height = "22px";
        colorButton.style.padding = "0";
        colorButton.style.borderRadius = "4px";
        colorButton.style.cursor = colorButton.disabled ? "default" : "pointer";
        colorButton.style.opacity = colorButton.disabled ? ".35" : ".9";
        colorButton.addEventListener("click", (event) => {
            event.preventDefault();
            event.stopPropagation();
            if (!colorButton.disabled) openClipColorEditor(node, runtime, index);
        });

        const colorCheck = document.createElement("span");
        colorCheck.textContent = colorAdjustmentIsNeutral(clip.color_adjustment) ? "" : "✓";
        colorCheck.title = colorCheck.textContent ? "Color correction applied" : "";
        colorCheck.style.width = "10px";
        colorCheck.style.fontSize = "11px";
        colorCheck.style.fontWeight = "700";
        colorCheck.style.color = "rgba(115,225,145,.95)";
        colorCheck.style.textAlign = "center";

        colorWrap.append(colorButton, colorCheck);

        const badge = document.createElement("span");
        badge.style.fontSize = "10px";
        badge.style.opacity = ".8";
        badge.textContent =
            st === "rendering"
                ? (
                    runtime.activePhase === "preparing"
                        ? "◆ PREPARING"
                        : runtime.activePhase === "complete"
                            ? "✓ COMPLETE"
                            : "▶ RENDERING"
                ) :
            st === "validated" ? "VALIDATED" :
            st === "computed" ? "● COMPUTED" :
            st === "candidate" ? "● CANDIDATE" :
            st === "current" ? "● NEXT" :
            st === "cached" ? "CACHE" : "○";

        head.append(title, name, colorWrap, badge);
        if (!fl2vaMode) {
            clip.local_refs = normalizeLocalRefs(clip.local_refs);
            const localCount = localRefCount(clip);
            const localConflicts = localRefsConflictSummary(node, runtime, clip);
            const refsButton = document.createElement("button");
            refsButton.type = "button";
            refsButton.textContent = `Refs ${localCount}`;
            refsButton.title = localConflicts.length
                ? `Local/global slot conflict: ${localConflicts.join(", ")}`
                : "Manage clip-local Picture / Video / Audio references";
            refsButton.style.height = "22px";
            refsButton.style.padding = "0 6px";
            refsButton.style.fontSize = "10px";
            refsButton.style.whiteSpace = "nowrap";
            if (localConflicts.length) {
                refsButton.style.borderColor = "rgba(255,115,70,.95)";
                refsButton.style.color = "#ffb39c";
            }
            refsButton.disabled = Boolean(runtime.refBusy || runtime.projectOperationBusy || projectBusy(runtime));
            refsButton.addEventListener("click", (event) => {
                event.preventDefault();
                event.stopPropagation();
                if (!refsButton.disabled) openLocalRefsPanel(node, runtime, index);
            });
            head.appendChild(refsButton);
        }
        if (randomAccess) {
            const insertButton = document.createElement("button");
            insertButton.type = "button";
            insertButton.textContent = "+";
            insertButton.title = fl2vaMode
                ? "Insert a new independent FL2VA plan after this one"
                : "Insert a new independent Ref2VA clip after this one";
            insertButton.style.width = "24px";
            insertButton.style.height = "22px";
            insertButton.style.padding = "0";
            insertButton.addEventListener("click", (e) => {
                e.preventDefault();
                state.clips.splice(index + 1, 0, newClip(index + 1));
                // Only FL2VA has an explicit Previous dependency. Independent
                // Ref2VA clips are stable-ID random-access and stay untouched.
                if (fl2vaMode && String(state.clips[index + 2]?.first_source || "manual") === "previous_clip") {
                    invalidateFl2vaPlanAndFollowers(runtime, index + 2, true);
                }
                updateHidden(node, runtime);
                // The ordered clip ids are part of the fingerprint: a clip insert arrives.
                requestEnhancementDeclaration(node, runtime, "clip added");
                render(node, runtime);
            });
            const deleteButton = document.createElement("button");
            deleteButton.type = "button";
            deleteButton.textContent = "×";
            deleteButton.title = fl2vaMode ? "Remove this FL2VA plan" : "Remove this independent Ref2VA clip";
            deleteButton.style.width = "24px";
            deleteButton.style.height = "22px";
            deleteButton.style.padding = "0";
            deleteButton.disabled = state.clips.length <= 1;
            deleteButton.addEventListener("click", (e) => {
                e.preventDefault();
                if (state.clips.length <= 1) return;
                state.clips.splice(index, 1);
                if (fl2vaMode) {
                    healFirstPlanPreviousSource(runtime);
                    if (String(state.clips[index]?.first_source || "manual") === "previous_clip") {
                        invalidateFl2vaPlanAndFollowers(runtime, index, true);
                    }
                }
                updateHidden(node, runtime);
                // The ordered clip ids are part of the fingerprint: a plan removal arrives.
                requestEnhancementDeclaration(node, runtime, "clip removed");
                render(node, runtime);
            });
            head.append(insertButton, deleteButton);
        }
        card.appendChild(head);

        // FL2VA First/Last frames live in the shared media strip above the
        // cards. AddGuide anchors are dynamic and stay compact in a horizontal
        // per-card strip because every guide owns its own exact frame index.
        if (fl2vaMode) {
            clip.guides = normalizeGuideList(clip);
            // The payload's per-clip aligned frame count is the timing authority whenever it
            // exists; the local mirror is only the pre-payload fallback.
            const guideFrameCount = enhancementClipFrameCount(runtime, clip);
            const guideFps = enhancementClipFps(runtime, clip);
            const clipKey = String(clip.id || `clip_${index + 1}`);

            const guideWrap = document.createElement("div");
            guideWrap.dataset.h3GuideStripClipId = clipKey;
            guideWrap.style.display = "flex";
            guideWrap.style.flexDirection = "column";
            guideWrap.style.gap = "4px";
            guideWrap.style.marginBottom = "7px";
            guideWrap.style.padding = "5px";
            guideWrap.style.border = "1px solid rgba(255,255,255,.11)";
            guideWrap.style.borderRadius = "6px";
            guideWrap.style.background = "rgba(0,0,0,.16)";

            const guideHeader = document.createElement("div");
            guideHeader.style.display = "flex";
            guideHeader.style.alignItems = "center";
            guideHeader.style.justifyContent = "space-between";
            guideHeader.style.gap = "6px";

            const guideTitle = document.createElement("div");
            guideTitle.textContent = `IMAGE GUIDES${clip.guides.length ? ` • ${clip.guides.length}` : ""}`;
            guideTitle.style.fontSize = "10px";
            guideTitle.style.fontWeight = "700";
            guideTitle.style.opacity = ".78";

            const guideTimingLabel = document.createElement("span");
            guideTimingLabel.textContent = `${guideFrameCount} frames · ${guideFps} fps`;
            guideTimingLabel.style.fontSize = "9px";
            guideTimingLabel.style.opacity = ".68";
            guideTimingLabel.style.whiteSpace = "nowrap";

            const guideAdd = document.createElement("button");
            guideAdd.type = "button";
            guideAdd.textContent = "+ Add Guide";
            guideAdd.dataset.aiNav = `extender.clip.${clipKey}.guide.add`;
            guideAdd.title = "Add another MiniMax H3 image guide";
            guideAdd.style.height = "21px";
            guideAdd.style.fontSize = "9px";
            guideAdd.style.padding = "1px 7px";
            guideAdd.disabled = Boolean(
                runtime.refBusy
                || runtime.projectOperationBusy
                || projectBusy(runtime)
                || clip.guides.length >= MAX_FL2VA_GUIDES
            );
            guideAdd.addEventListener("click", (event) => {
                event.preventDefault();
                if (guideAdd.disabled) return;
                runtime.pendingFrameClip = index;
                runtime.pendingFrameKind = "guide";
                runtime.pendingFrameGuideIndex = clip.guides.length;
                runtime.frameFileInput?.click();
            });
            guideHeader.append(guideTitle, guideTimingLabel, guideAdd);
            guideWrap.appendChild(guideHeader);

            const guideRow = document.createElement("div");
            guideRow.style.display = "flex";
            guideRow.style.flexDirection = "column";
            guideRow.style.gap = "6px";
            guideRow.style.overflowY = "auto";
            guideRow.style.overflowX = "hidden";
            guideRow.style.maxHeight = "196px";
            guideRow.style.minHeight = clip.guides.length ? "0" : "76px";

            if (!clip.guides.length) {
                const emptyGuide = document.createElement("button");
                emptyGuide.type = "button";
                emptyGuide.textContent = "+";
                emptyGuide.title = "Load the first image guide";
                emptyGuide.style.flex = "0 0 72px";
                emptyGuide.style.width = "72px";
                emptyGuide.style.height = "76px";
                emptyGuide.style.fontSize = "24px";
                emptyGuide.style.opacity = ".55";
                emptyGuide.disabled = Boolean(runtime.refBusy || runtime.projectOperationBusy || projectBusy(runtime));
                emptyGuide.addEventListener("click", (event) => {
                    event.preventDefault();
                    if (emptyGuide.disabled) return;
                    runtime.pendingFrameClip = index;
                    runtime.pendingFrameKind = "guide";
                    runtime.pendingFrameGuideIndex = 0;
                    runtime.frameFileInput?.click();
                });
                guideRow.appendChild(emptyGuide);
            }

            clip.guides.forEach((guide, guideIndex) => {
                const rawGuideId = String(guide?.guide_id ?? "");
                const guideKey = rawGuideId || `row-${guideIndex + 1}`;
                const guideRef = normalizeRefDescriptor(guide.frame);
                const payloadGuide = enhancementPayloadGuide(runtime, clip.id, rawGuideId, guideIndex);
                const ownership = enhancementGuideOwnership(guide, payloadGuide);
                const lifecycle = enhancementGuideLifecycle(payloadGuide);
                const authoredValue = Number.isInteger(guide.frame_idx)
                    ? guide.frame_idx
                    : (guide.frame_idx === undefined || guide.frame_idx === null
                        ? ""
                        : String(guide.frame_idx));

                const guideEntry = document.createElement("div");
                guideEntry.dataset.h3GuideId = rawGuideId;
                guideEntry.style.display = "flex";
                guideEntry.style.flexDirection = "column";
                guideEntry.style.gap = "3px";
                guideEntry.style.padding = "4px";
                guideEntry.style.border = "1px solid rgba(255,255,255,.08)";
                guideEntry.style.borderRadius = "5px";
                guideEntry.style.background = "rgba(255,255,255,.03)";

                const identityRow = document.createElement("div");
                identityRow.style.display = "flex";
                identityRow.style.alignItems = "center";
                identityRow.style.gap = "5px";
                const identity = document.createElement("span");
                identity.textContent = `G${guideIndex + 1} · ${rawGuideId || "missing guide_id"}`;
                identity.title = `${rawGuideId
                    ? "Stable guide identity (never a row index)"
                    : "This modern row carries no guide_id; the backend rejects it"}`
                    + `. Timing owner: ${ownership === "pe" ? "PE chooses" : "Fixed"}.`;
                identity.style.fontSize = "9px";
                identity.style.opacity = ".74";
                identity.style.overflow = "hidden";
                identity.style.textOverflow = "ellipsis";
                identity.style.whiteSpace = "nowrap";
                identity.style.flex = "1 1 auto";

                const timingMode = document.createElement("select");
                timingMode.dataset.aiNav = `extender.clip.${clipKey}.guide.${guideKey}.timing-mode`;
                timingMode.title = "Timing ownership: Fixed keeps the authored index; PE chooses lets the provider propose one";
                timingMode.style.fontSize = "9px";
                timingMode.style.maxWidth = "82px";
                for (const [value, label] of [["fixed", "Fixed"], ["pe", "PE chooses"]]) {
                    const option = document.createElement("option");
                    option.value = value;
                    option.textContent = label;
                    timingMode.append(option);
                }
                const rawMode = typeof guide.timing_mode === "string" ? guide.timing_mode : "";
                if (!GUIDE_TIMING_MODES.includes(rawMode)) {
                    const unknown = document.createElement("option");
                    unknown.value = rawMode;
                    unknown.textContent = rawMode ? `Unknown (${rawMode})` : "Unknown (missing)";
                    timingMode.append(unknown);
                    timingMode.value = rawMode;
                } else {
                    timingMode.value = rawMode;
                }
                timingMode.addEventListener("change", (event) => {
                    event.preventDefault();
                    const nextMode = String(timingMode.value || "");
                    if (!GUIDE_TIMING_MODES.includes(nextMode)) return;
                    if (nextMode === String(guide.timing_mode || "")) return;
                    guide.timing_mode = nextMode;
                    updateHidden(node, runtime);
                    captureNativeWorkflowState(node, runtime);
                    markEnhancementChanged(runtime, "guide timing");
                    runtime.statusText = `Clip ${index + 1} Guide ${guideIndex + 1} → ${nextMode === "pe" ? "PE chooses" : "Fixed"}`;
                    const context = buildEnhancementGuideToggleContext(runtime, clip, guide);
                    runtime.enhancementPendingGuideToggle = context;
                    render(node, runtime);
                    void sendEnhancementGuideToggle(node, runtime, context);
                });

                const clear = document.createElement("button");
                clear.type = "button";
                clear.textContent = "×";
                clear.title = `Remove Guide ${guideIndex + 1}`;
                clear.dataset.aiNav = `extender.clip.${clipKey}.guide.${guideKey}.remove`;
                clear.style.width = "19px";
                clear.style.height = "19px";
                clear.style.minWidth = "19px";
                clear.style.padding = "0";
                clear.style.borderRadius = "10px";
                clear.style.fontSize = "11px";
                clear.disabled = Boolean(runtime.refBusy || runtime.projectOperationBusy || projectBusy(runtime));
                clear.addEventListener("click", (event) => {
                    event.preventDefault();
                    event.stopPropagation();
                    if (clear.disabled) return;
                    removeClipFrame(node, runtime, index, "guide", guideIndex);
                });
                identityRow.append(identity, timingMode, clear);
                guideEntry.appendChild(identityRow);

                const bodyRow = document.createElement("div");
                bodyRow.style.display = "flex";
                bodyRow.style.alignItems = "flex-start";
                bodyRow.style.gap = "5px";

                const guideThumb = document.createElement("button");
                guideThumb.type = "button";
                guideThumb.dataset.aiNav = `extender.clip.${clipKey}.guide.${guideKey}.image`;
                guideThumb.title = `Guide ${guideIndex + 1}: click to replace the image in place, double-click to edit it`;
                guideThumb.style.position = "relative";
                guideThumb.style.flex = "0 0 56px";
                guideThumb.style.width = "56px";
                guideThumb.style.height = "40px";
                guideThumb.style.display = "flex";
                guideThumb.style.alignItems = "center";
                guideThumb.style.justifyContent = "center";
                guideThumb.style.overflow = "hidden";
                guideThumb.style.padding = "0";
                guideThumb.style.border = "1px solid rgba(255,255,255,.15)";
                guideThumb.style.borderRadius = "5px";
                guideThumb.style.background = "rgba(0,0,0,.25)";
                if (guideRef) {
                    const img = document.createElement("img");
                    img.src = refImageUrl(guideRef);
                    img.alt = `Clip ${index + 1} Guide ${guideIndex + 1}`;
                    img.style.width = "100%";
                    img.style.height = "100%";
                    img.style.objectFit = "contain";
                    img.draggable = false;
                    guideThumb.appendChild(img);
                } else {
                    const missing = document.createElement("span");
                    missing.textContent = "no image";
                    missing.style.fontSize = "8px";
                    missing.style.opacity = ".65";
                    guideThumb.appendChild(missing);
                }
                guideThumb.addEventListener("click", (event) => {
                    event.preventDefault();
                    if (runtime.refBusy || runtime.projectOperationBusy || projectBusy(runtime)) return;
                    runtime.pendingFrameClip = index;
                    runtime.pendingFrameKind = "guide";
                    runtime.pendingFrameGuideIndex = guideIndex;
                    runtime.frameFileInput?.click();
                });
                guideThumb.addEventListener("dblclick", (event) => {
                    event.preventDefault();
                    event.stopPropagation();
                    if (!guideRef) return;
                    openReferenceEditor(node, runtime, -1, guideRef, {
                        clipIndex: index,
                        kind: "guide",
                        guideIndex,
                    });
                });

                const controls = document.createElement("div");
                controls.style.display = "flex";
                controls.style.flexDirection = "column";
                controls.style.gap = "1px";
                controls.style.flex = "1 1 auto";
                controls.style.minWidth = "0";

                const authoredRow = document.createElement("div");
                authoredRow.style.display = "flex";
                authoredRow.style.alignItems = "center";
                authoredRow.style.gap = "4px";
                const authoredLabel = document.createElement("span");
                authoredLabel.textContent = "Authored frame";
                authoredLabel.style.fontSize = "8px";
                authoredLabel.style.opacity = ".7";
                authoredLabel.style.whiteSpace = "nowrap";
                const guideIdx = document.createElement("input");
                guideIdx.type = "number";
                guideIdx.dataset.aiNav = `extender.clip.${clipKey}.guide.${guideKey}.frame`;
                setEnhancementAttribute(guideIdx, "role", "text_field");
                guideIdx.min = String(-guideFrameCount);
                guideIdx.max = String(guideFrameCount - 1);
                guideIdx.step = "1";
                guideIdx.value = String(authoredValue);
                guideIdx.title = `Authored frame index (rendering never rewrites it). `
                    + `The aligned bound ${-guideFrameCount}..${guideFrameCount - 1} is a hint; `
                    + "negative values count from the end.";
                guideIdx.style.width = "58px";
                guideIdx.style.height = "21px";
                guideIdx.style.boxSizing = "border-box";
                guideIdx.style.fontSize = "9px";
                guideIdx.style.padding = "1px 3px";
                guideIdx.addEventListener("change", () => {
                    // The authored value is the user's: it is persisted as typed, never
                    // clamped against the displayed bound and never replaced by a render.
                    const parsed = Number(String(guideIdx.value).trim());
                    if (!Number.isInteger(parsed)) {
                        guideIdx.value = String(guide.frame_idx ?? "");
                        return;
                    }
                    if (parsed === guide.frame_idx) return;
                    guide.frame_idx = parsed;
                    updateHidden(node, runtime);
                    captureNativeWorkflowState(node, runtime);
                    markEnhancementChanged(runtime, "guide frame");
                    runtime.statusText = `Clip ${index + 1} Guide ${guideIndex + 1} → frame ${parsed}`;
                    render(node, runtime);
                });
                const timestamp = document.createElement("span");
                timestamp.textContent = `= ${guideTimestampText(authoredValue, guideFrameCount)}`;
                timestamp.title = "Derived locally as index / 24 fps";
                timestamp.style.fontSize = "8px";
                timestamp.style.opacity = ".67";
                authoredRow.append(authoredLabel, guideIdx, timestamp);

                const result = document.createElement("div");
                result.dataset.aiNav = `extender.clip.${clipKey}.guide.${guideKey}.timing-result`;
                setEnhancementAttribute(result, "role", "status");
                result.textContent = enhancementGuideTimingResult(
                    runtime, clip, guide, guideIndex, payloadGuide,
                );
                result.style.fontSize = "8.5px";
                result.style.lineHeight = "1.25";
                result.style.color = lifecycle === "applied"
                    ? "rgba(115,225,145,.95)"
                    : lifecycle === "previous"
                        ? "rgba(255,196,140,.95)"
                        : (lifecycle === "proposed" ? "rgba(126,196,255,.95)" : "rgba(255,255,255,.62)");

                if (!GUIDE_TIMING_MODES.includes(rawMode)) {
                    const invalid = document.createElement("div");
                    invalid.textContent = "Invalid timing mode — the backend will reject this row";
                    invalid.style.fontSize = "8px";
                    invalid.style.color = "rgba(255,140,140,.95)";
                    controls.append(authoredRow, result, invalid);
                } else {
                    controls.append(authoredRow, result);
                }
                bodyRow.append(guideThumb, controls);
                guideEntry.appendChild(bodyRow);
                guideRow.appendChild(guideEntry);
            });

            guideWrap.appendChild(guideRow);
            card.appendChild(guideWrap);
        }

        card.appendChild(makeFieldLabel("Prompt"));
        const prompt = document.createElement("textarea");
        prompt.value = clip.prompt;
        prompt.spellcheck = false;
        prompt.dataset.h3PromptClipId = String(clip.id || `clip_${index + 1}`);
        // Nodes 2.0 uses the wheel over the canvas for graph zoom. Mark only
        // the prompt textarea as a wheel-capturing DOM control so scrolling
        // inside a long prompt stays inside the prompt instead of zooming the graph.
        prompt.dataset.captureWheel = "true";
        prompt.addEventListener("mouseenter", () => {
            const LG = globalThis.LiteGraph;
            const nodes2 = typeof LG?.vueNodesMode === "boolean"
                ? LG.vueNodesMode
                : Boolean(prompt.closest?.(".lg-node-widget"));
            if (!nodes2 || document.activeElement === prompt) return;
            try {
                prompt.focus({ preventScroll: true });
            } catch (_) {
                prompt.focus();
            }
        });
        prompt.style.width = "100%";
        // The prompt is the flexible section of the card. Keep a real minimum
        // but allow it to absorb extra height without pushing controls on top
        // of one another.
        const promptMinHeight = 170;
        prompt.style.height = `${promptMinHeight}px`;
        prompt.style.minHeight = `${promptMinHeight}px`;
        prompt.style.flex = `1 1 ${promptMinHeight}px`;
        prompt.style.resize = "vertical";
        prompt.style.boxSizing = "border-box";
        prompt.style.background = "rgba(0,0,0,.27)";
        prompt.style.border = "1px solid rgba(255,255,255,.15)";
        prompt.style.color = "inherit";
        prompt.style.borderRadius = "5px";
        prompt.style.padding = "6px";
        prompt.addEventListener("input", () => {
            if (prompt.value === clip.prompt) return;
            clip.prompt = prompt.value;
            updateHidden(node, runtime);
            markEnhancementChanged(runtime, "clips/references");
            // Do not rebuild the DOM while typing: that would steal focus.
        });
        // The input handler already synchronizes clip.prompt. Re-rendering the
        // whole node on blur destroyed/recreated this textarea and reset its
        // native scroll position every time the user clicked elsewhere.
        card.appendChild(prompt);
        const promptClipId = String(clip.id || `clip_${index + 1}`);
        if (runtime.promptInputs instanceof Map) runtime.promptInputs.set(promptClipId, prompt);
        // The full proposal text lives where the clip is edited: read-only, selectable and
        // scrollable, with an explicit Copy to clip prompt and a per-clip Regenerate.
        card.appendChild(buildClipEnhancementReview(node, runtime, promptClipId));

        clip.loras = normalizeClipLoras(clip.loras, clip.lora);
        // Remove the old single-LoRA property after migration so serialized
        // state has one authoritative representation from v14.79 onward.
        if (Object.prototype.hasOwnProperty.call(clip, "lora")) delete clip.lora;

        const loraGroup = document.createElement("div");
        loraGroup.style.display = "flex";
        loraGroup.style.flexDirection = "column";
        loraGroup.style.gap = "5px";
        loraGroup.style.marginTop = "6px";

        // Autogrow pattern: every selected LoRA gets its own row, followed by
        // exactly one empty selector. Choosing that empty selector appends a new
        // LoRA row; choosing (no LoRA) on an existing row removes it and compacts
        // the stack automatically.
        const loraRows = [...clip.loras, normalizeClipLora()];
        for (let loraIndex = 0; loraIndex < loraRows.length; loraIndex++) {
            const cfg = loraRows[loraIndex];
            const isAddRow = loraIndex >= clip.loras.length;
            const selectedLora = String(cfg.name || "");

            const loraRow = document.createElement("div");
            loraRow.style.display = "grid";
            loraRow.style.gridTemplateColumns = "minmax(0, 1fr) 70px";
            loraRow.style.gap = "6px";
            loraRow.style.alignItems = "end";

            const loraBox = document.createElement("div");
            loraBox.appendChild(makeFieldLabel(isAddRow ? "Add LoRA" : `LoRA ${loraIndex + 1}`));
            const loraSelect = document.createElement("select");
            loraSelect.style.width = "100%";
            loraSelect.style.minWidth = "0";
            loraSelect.style.boxSizing = "border-box";
            loraSelect.style.background = "rgba(0,0,0,.25)";
            loraSelect.style.border = "1px solid rgba(255,255,255,.15)";
            loraSelect.style.color = "inherit";
            loraSelect.style.borderRadius = "5px";
            loraSelect.style.padding = "4px 5px";
            loraSelect.title = runtime.loraListError
                ? `Could not refresh ComfyUI LoRAs: ${runtime.loraListError}`
                : "Optional model-only LoRA stack applied only to this clip. Selecting a LoRA automatically creates another empty selector.";

            const noneOption = document.createElement("option");
            noneOption.value = "";
            noneOption.textContent = runtime.loraListLoading
                ? "Loading LoRAs…"
                : (isAddRow ? "(no additional LoRA)" : "(remove LoRA)");
            loraSelect.appendChild(noneOption);

            const usedByOtherRows = new Set(
                clip.loras
                    .filter((_, index) => index !== loraIndex)
                    .map((entry) => String(entry?.name || ""))
                    .filter(Boolean)
            );
            const loraNames = Array.isArray(runtime.loraNames) ? [...runtime.loraNames] : [];
            if (selectedLora && !loraNames.includes(selectedLora)) {
                loraNames.unshift(selectedLora);
            }
            for (const loraName of loraNames) {
                if (usedByOtherRows.has(loraName) && loraName !== selectedLora) continue;
                const option = document.createElement("option");
                option.value = loraName;
                option.textContent = loraName === selectedLora && !runtime.loraNames?.includes?.(loraName)
                    ? `${loraName} (missing)`
                    : loraName;
                loraSelect.appendChild(option);
            }
            loraSelect.value = selectedLora;
            loraSelect.addEventListener("change", () => {
                const name = String(loraSelect.value || "").trim();
                if (isAddRow) {
                    if (name) clip.loras.push(normalizeClipLora({ name, strength: 1.0 }));
                } else if (!name) {
                    clip.loras.splice(loraIndex, 1);
                } else {
                    clip.loras[loraIndex] = normalizeClipLora({
                        ...clip.loras[loraIndex],
                        name,
                    });
                }
                updateHidden(node, runtime);
                captureNativeWorkflowState(node, runtime);
                render(node, runtime);
            });
            loraBox.appendChild(loraSelect);

            const loraStrengthBox = document.createElement("div");
            loraStrengthBox.appendChild(makeFieldLabel("Strength"));
            const loraStrength = makeNumberInput(cfg.strength, -100, 100, 0.01);
            loraStrength.title = "Per-clip LoRA strength applied to the H3 diffusion model.";
            loraStrength.disabled = isAddRow || !selectedLora;
            loraStrength.style.opacity = selectedLora && !isAddRow ? "1" : ".45";
            loraStrength.addEventListener("change", () => {
                if (isAddRow || !clip.loras[loraIndex]) return;
                clip.loras[loraIndex].strength = Math.max(-100, Math.min(100, Number(loraStrength.value || 0)));
                updateHidden(node, runtime);
                captureNativeWorkflowState(node, runtime);
            });
            loraStrengthBox.appendChild(loraStrength);

            loraRow.append(loraBox, loraStrengthBox);
            loraGroup.appendChild(loraRow);
        }
        card.appendChild(loraGroup);

        const row = document.createElement("div");
        row.style.display = "grid";
        row.style.gridTemplateColumns = "1fr 92px";
        row.style.gap = "7px";
        row.style.alignItems = "end";

        const seedBox = document.createElement("div");
        seedBox.appendChild(makeFieldLabel("Seed"));
        const seedRow = document.createElement("div");
        seedRow.style.display = "flex";
        seedRow.style.gap = "5px";
        const seed = makeNumberInput(clip.seed, 0, Number.MAX_SAFE_INTEGER, 1);
        seed.style.minWidth = "0";
        seed.addEventListener("change", () => {
            const v = Math.max(0, Math.min(Number.MAX_SAFE_INTEGER, Math.trunc(Number(seed.value || 0))));
            if (v !== clip.seed) {
                clip.seed = v;
                updateHidden(node, runtime);
                render(node, runtime);
            }
        });
        const dice = document.createElement("button");
        dice.textContent = "🎲";
        dice.title = "Randomize seed";
        dice.style.width = "32px";
        dice.addEventListener("click", (e) => {
            e.preventDefault();
            clip.seed = randomSeed();
            updateHidden(node, runtime);
            render(node, runtime);
        });
        seedRow.append(seed, dice);
        seedBox.appendChild(seedRow);

        const seedMode = document.createElement("select");
        seedMode.title = "Seed behavior after a generated candidate";
        seedMode.style.width = "100%";
        seedMode.style.marginTop = "4px";
        seedMode.style.boxSizing = "border-box";
        seedMode.style.background = "rgba(0,0,0,.25)";
        seedMode.style.border = "1px solid rgba(255,255,255,.15)";
        seedMode.style.color = "inherit";
        seedMode.style.borderRadius = "5px";
        seedMode.style.padding = "4px 5px";
        for (const [value, label] of [
            ["randomize", "after: randomize"],
            ["fixed", "after: fixed"],
            ["increment", "after: increment"],
            ["decrement", "after: decrement"],
        ]) {
            const option = document.createElement("option");
            option.value = value;
            option.textContent = label;
            seedMode.appendChild(option);
        }
        seedMode.value = clip.seed_mode || "randomize";
        seedMode.addEventListener("change", () => {
            clip.seed_mode = seedMode.value;
            updateHidden(node, runtime);
        });
        seedBox.appendChild(seedMode);

        const durBox = document.createElement("div");
        durBox.appendChild(makeFieldLabel("Duration s"));
        const duration = makeNumberInput(clip.duration, 0.25, 150, 0.1);
        duration.addEventListener("change", () => {
            const v = Math.max(0.25, Math.min(150, Number(duration.value || 10)));
            if (Math.abs(v - clip.duration) > 1e-9) {
                clip.duration = v;
                const frameCount = h3FrameCountForDuration(v);
                const modernRows = clipHasModernGuides(clip);
                clip.guides = normalizeGuideList(clip);
                if (!modernRows) {
                    // Legacy rows keep today's coercion; a modern row's authored value is
                    // never rewritten by a duration edit.
                    for (const guide of clip.guides) {
                        const guideIdx = normalizeGuideFrameIdx(guide.frame_idx ?? 0);
                        guide.frame_idx = Math.max(-frameCount, Math.min(frameCount - 1, guideIdx));
                    }
                }
                updateHidden(node, runtime);
                markEnhancementChanged(runtime, "clips/references");
                render(node, runtime);
            }
        });
        durBox.appendChild(duration);
        row.append(seedBox, durBox);
        card.appendChild(row);

        const foot = document.createElement("div");
        foot.style.display = "flex";
        foot.style.alignItems = "center";
        foot.style.justifyContent = "space-between";
        foot.style.marginTop = "9px";

        const validateLabel = document.createElement("label");
        validateLabel.style.display = "flex";
        validateLabel.style.alignItems = "center";
        validateLabel.style.gap = "6px";
        validateLabel.style.cursor = "pointer";
        const validated = document.createElement("input");
        validated.type = "checkbox";
        validated.checked = clip.validated;
        validated.addEventListener("change", async () => {
            const wasValidated = Boolean(clip.validated);
            let persistValidation = false;
            const fl2vaValidationSnapshot = fl2vaMode ? {
                validated: (state.clips || []).map((item) => Boolean(item?.validated)),
                validatedClipIds: new Set(runtime.validatedClipIds || []),
                computedClipIds: new Set(runtime.computedClipIds || []),
                computedIndices: new Set(runtime.computedIndices || []),
            } : null;

            if (randomAccess) {
                // Random-access plans/clips validate independently, but a clip
                // can only be marked Validated when its physical cache exists.
                if (validated.checked) {
                    const cached = runtime.cachedClipIds?.has(String(clip.id));
                    if (!cached) {
                        clip.validated = false;
                        validated.checked = false;
                        runtime.statusText = `Clip ${index + 1} cannot be marked Validated because its cache does not exist yet.`;
                    } else {
                        clip.validated = true;
                    }
                } else {
                    clip.validated = false;
                }
                if (Boolean(clip.validated) !== wasValidated) {
                    if (independentRef2va) {
                        persistValidation = true;
                    } else if (fl2vaMode) {
                        persistValidation = true;
                        if (!Boolean(clip.validated)) {
                            const affected = [index, ...fl2vaPreviousDependentIndices(state, index)];
                            for (const affectedIndex of affected) {
                                const affectedClip = state.clips?.[affectedIndex];
                                if (!affectedClip) continue;
                                affectedClip.validated = false;
                                const affectedId = String(affectedClip.id || "");
                                if (affectedId) {
                                    runtime.validatedClipIds?.delete(affectedId);
                                    runtime.computedClipIds?.delete(affectedId);
                                }
                                runtime.computedIndices?.delete(affectedIndex);
                            }
                            runtime.validatedCount = runtime.validatedClipIds?.size || 0;
                        }
                    }
                }
            } else {
                if (validated.checked) {
                    // Ref2VA Motion ON is sequential, but the UI may already
                    // contain cards that have never been rendered. Match the
                    // random-access modes here: a card without a physical cache
                    // cannot be committed as Validated. This also prevents an
                    // unnecessary out-of-range manifest request.
                    if (!clipHasPhysicalCache(runtime, clip, index)) {
                        clip.validated = false;
                        validated.checked = false;
                        runtime.statusText = `Clip ${index + 1} cannot be marked Validated because its cache does not exist yet.`;
                    } else {
                        clip.validated = true;
                    }
                } else {
                    invalidateFrom(state, index);
                }
                let open = false;
                for (const c of state.clips) {
                    if (open) c.validated = false;
                    else if (!c.validated) open = true;
                }
                // Ref2VA Motion ON is causal, but its disk manifest is still
                // authoritative after a browser refresh. Persist the exact
                // manual prefix change just like the random-access modes persist
                // their explicit per-clip validation state.
                if (String(state?.generation_mode || "ref2va") === "ref2va"
                    && state?.motion_context !== false
                    && Boolean(clip.validated) !== wasValidated) {
                    persistValidation = true;
                }
            }
            updateHidden(node, runtime);
            // Nodes 2.0 captures native control edits around pointer events.
            // Validation is a custom DOM checkbox that mutates clips_json after
            // that capture point, so commit the new hidden-widget value now.
            // Otherwise immediately changing run_mode can resurrect the previous
            // validation snapshot and send a validated clip back to the sampler.
            captureNativeWorkflowState(node, runtime);

            // Validation is restored from the disk manifest after F5 in all
            // three generation modes. Persist both manual directions so the
            // authoritative manifest and the card checkbox always agree. In
            // FL2VA, explicit Previous followers are invalidated together with
            // their changed predecessor, while the first manual follower stops
            // propagation.
            if (persistValidation) {
                const requestedValidated = Boolean(clip.validated);
                validated.disabled = true;
                const persisted = await persistLocalRefInvalidation(
                    node, runtime, index, requestedValidated
                );
                validated.disabled = false;
                if (!persisted) {
                    if (fl2vaMode && fl2vaValidationSnapshot) {
                        for (let i = 0; i < (state.clips || []).length; i++) {
                            if (i < fl2vaValidationSnapshot.validated.length) {
                                state.clips[i].validated = Boolean(fl2vaValidationSnapshot.validated[i]);
                            }
                        }
                        runtime.validatedClipIds = new Set(fl2vaValidationSnapshot.validatedClipIds);
                        runtime.computedClipIds = new Set(fl2vaValidationSnapshot.computedClipIds);
                        runtime.computedIndices = new Set(fl2vaValidationSnapshot.computedIndices);
                        runtime.validatedCount = runtime.validatedClipIds.size;
                        validated.checked = Boolean(state.clips?.[index]?.validated);
                    } else {
                        clip.validated = wasValidated;
                        validated.checked = wasValidated;
                        if (independentRef2va) {
                            if (wasValidated) runtime.validatedClipIds?.add(String(clip.id));
                            else runtime.validatedClipIds?.delete(String(clip.id));
                            runtime.validatedCount = runtime.validatedClipIds?.size || 0;
                        } else {
                            runtime.validatedCount = validatedPrefixFromState(state);
                            runtime.validatedClipIds = new Set(
                                (state.clips || [])
                                    .slice(0, runtime.validatedCount)
                                    .map((item) => String(item?.id || ""))
                                    .filter(Boolean)
                            );
                        }
                    }
                    updateHidden(node, runtime);
                    captureNativeWorkflowState(node, runtime);
                    render(node, runtime);
                    return;
                }
                if (independentRef2va) {
                    if (requestedValidated) runtime.validatedClipIds?.add(String(clip.id));
                    else runtime.validatedClipIds?.delete(String(clip.id));
                    runtime.validatedCount = runtime.validatedClipIds?.size || 0;
                } else if (fl2vaMode) {
                    if (requestedValidated) {
                        runtime.validatedClipIds?.add(String(clip.id));
                        runtime.computedClipIds?.delete(String(clip.id));
                        runtime.computedIndices?.delete(index);
                    } else {
                        const affected = [index, ...fl2vaPreviousDependentIndices(state, index)];
                        for (const affectedIndex of affected) {
                            const affectedClip = state.clips?.[affectedIndex];
                            const affectedId = String(affectedClip?.id || "");
                            if (affectedId) {
                                runtime.validatedClipIds?.delete(affectedId);
                                runtime.computedClipIds?.delete(affectedId);
                            }
                            runtime.computedIndices?.delete(affectedIndex);
                        }
                    }
                    runtime.validatedCount = runtime.validatedClipIds?.size || 0;
                } else {
                    runtime.validatedCount = validatedPrefixFromState(state);
                    runtime.validatedClipIds = new Set(
                        (state.clips || [])
                            .slice(0, runtime.validatedCount)
                            .map((item) => String(item?.id || ""))
                            .filter(Boolean)
                    );
                    // Keep the interrupted Full-Batch checkpoint labels causal:
                    // validating a candidate consumes its own COMPUTED marker;
                    // invalidating clip N revokes COMPUTED for N and every later
                    // clip because they depend on that Motion Context chain.
                    if (requestedValidated) {
                        runtime.computedIndices?.delete(index);
                    } else {
                        runtime.computedIndices = new Set(
                            [...(runtime.computedIndices || [])]
                                .filter((value) => Number(value) < index)
                        );
                    }
                }
                snapshotModeValidation(runtime);
            }

            // A Validated toggle is not a base-fingerprint edit: marking a covered clip
            // Validated keeps the current proposal and identity, and only un-validating a
            // clip the payload does not cover makes it newly eligible.
            if (wasValidated && !Boolean(clip.validated)) {
                enhancementNoteValidatedToggle(runtime, clip);
            }
            render(node, runtime);
        });
        validateLabel.append(validated, document.createTextNode("Validated"));

        const infoWrap = document.createElement("div");
        infoWrap.style.display = "flex";
        infoWrap.style.alignItems = "center";
        infoWrap.style.gap = "6px";

        if (st === "computed") {
            const reroll = document.createElement("button");
            reroll.type = "button";
            reroll.textContent = "↻";
            reroll.title = fl2vaMode
                ? "Discard this computed checkpoint so this FL2VA plan is rendered again"
                : (independentRef2va
                    ? "Discard this computed checkpoint so only this independent Ref2VA clip is rendered again"
                    : "Discard this computed checkpoint; Ref2VA will rerender this clip and the following chain");
            reroll.style.width = "27px";
            reroll.style.height = "22px";
            reroll.style.padding = "0";
            reroll.disabled = Boolean(runtime.discardComputedBusy || ["preparing", "sampling", "refining", "complete"].includes(String(runtime.activePhase || "")));
            reroll.addEventListener("click", (event) => {
                event.preventDefault();
                event.stopPropagation();
                if (!reroll.disabled) discardComputedClip(node, runtime, index);
            });
            infoWrap.appendChild(reroll);
        }

        const info = document.createElement("span");
        const aligned = enhancementClipFrameCount(runtime, clip);
        info.textContent = `${aligned}f / ${(aligned / 24).toFixed(3)}s`;
        info.style.fontSize = "10px";
        info.style.opacity = ".65";
        infoWrap.appendChild(info);

        foot.append(validateLabel, infoWrap);
        card.appendChild(foot);
        cards.appendChild(card);
        restorePromptUiState(prompt, runtime, clip.id);
    });

    // Apply the current proposal state to the freshly built review blocks.
    paintEnhancementCardNodes(runtime);

    // Every card is attached: put the strips back where they were. FL2VA
    // First/Last frames follow the clip strip; the reference strip restored
    // its own position in renderReferences().
    restoreStripScroll(cards, cardsScroll);
    if (runtime.refsRow) {
        if (fl2vaMode) {
            restoreStripScroll(runtime.refsRow, { left: Number(cards.scrollLeft) || 0, top: 0 });
        } else if (resetStripScroll) {
            restoreStripScroll(runtime.refsRow, { left: 0, top: 0 });
        }
    }
    resumeCardNavigation(runtime);
    // Focus, an uncommitted field value, element scroll positions and the review-text
    // selection all survive a repaint caused by a payload arriving mid-edit.
    restoreEnhancementSurfaceState(runtime, surfaceState);

    // Nodes 2.0 can recompute the DOM-widget grid after the Extender rebuilds
    // its cards (for example when toggling a Validated checkbox). During that
    // Vue layout pass the timeline may temporarily fall back to intrinsic card
    // height, leaving unused space below until a manual node resize occurs.
    // Reapply the same Nodes 2.0 grid/elastic-height normalization after Vue
    // has committed the rebuilt DOM. Legacy never enters this branch.
    if (globalThis.LiteGraph?.vueNodesMode === true) {
        requestAnimationFrame(() => {
            requestAnimationFrame(() => syncDomHeight(node, runtime, false));
        });
    }
}

function nodes2NormalizeWidgetGrid(runtime) {
    const root = runtime?.root;
    if (!root?.isConnected) return null;
    const timelineRow = root.closest?.(".lg-node-widget");
    const grid = timelineRow?.parentElement?.closest?.(".lg-node-widgets")
        || timelineRow?.parentElement;
    if (!timelineRow || !grid?.classList?.contains("lg-node-widgets")) return null;

    // Vue Nodes 2.0 generates an explicit grid-template-rows list from its
    // processed widget model. Our serialized multiline clips_json widget is
    // intentionally hidden with CSS, but Vue can still keep its original
    // expanding `auto` track in that list. On a manual vertical resize that
    // invisible track absorbs free height and pushes resolution_mode away from
    // its control while starving the Extender DOM row. Rebuild the track list
    // from the rows that are ACTUALLY visible in the DOM: native controls stay
    // min-content and only the Extender timeline owns the remaining 1fr.
    const visibleRows = Array.from(grid.children).filter((row) => {
        if (!(row instanceof HTMLElement)) return false;
        if (!row.classList.contains("col-span-full")) return false;
        return getComputedStyle(row).display !== "none";
    });
    if (!visibleRows.includes(timelineRow)) return null;

    const minH = nodes2MinHeightForState(runtime.state);
    const tracks = visibleRows.map((row) =>
        row === timelineRow ? `minmax(${minH}px, 1fr)` : "min-content"
    );
    const template = tracks.join(" ");
    if (grid.style.gridTemplateRows !== template) {
        grid.style.gridTemplateRows = template;
    }
    grid.style.flex = "1 1 auto";
    runtime.nodes2WidgetGrid = grid;
    ensureNodes2WidgetGridObserver(runtime, grid);
    return timelineRow;
}

function ensureNodes2WidgetGridObserver(runtime, grid) {
    if (!runtime || !grid || globalThis.LiteGraph?.vueNodesMode !== true) return;
    if (runtime.nodes2WidgetGridObserver && runtime.nodes2ObservedWidgetGrid === grid) return;

    runtime.nodes2WidgetGridObserver?.disconnect?.();
    runtime.nodes2ObservedWidgetGrid = grid;
    runtime.nodes2WidgetGridObserver = new MutationObserver(() => {
        if (globalThis.LiteGraph?.vueNodesMode !== true) return;
        if (!runtime?.root?.isConnected || !grid?.isConnected) return;
        // Vue rewrites WidgetGrid inline sizing during node resize, execution
        // state changes and widget refreshes. Re-normalize in this mutation
        // microtask, before the browser paints an intermediate collapsed row.
        const row = nodes2NormalizeWidgetGrid(runtime);
        applyNodes2TimelineHeight(runtime, row);
    });
    runtime.nodes2WidgetGridObserver.observe(grid, {
        attributes: true,
        attributeFilter: ["style"],
        childList: true,
    });
}

function applyNodes2TimelineHeight(runtime, timelineRow = null) {
    const root = runtime?.root;
    const cards = runtime?.cards;
    if (!root || !cards) return;
    const minH = nodes2MinHeightForState(runtime.state);

    // Nodes 2.0 owns the grid-track height. Never copy the current pixel height
    // back onto the DOM root: after an upward resize that pixel value becomes
    // intrinsic content and the Vue grid can no longer shrink the node again.
    // Instead the row keeps a stable minimum and the Extender simply fills 100%
    // of whatever height Vue currently allocates, in either direction.
    if (timelineRow) {
        timelineRow.style.minHeight = `${minH}px`;
        timelineRow.style.height = "auto";
        timelineRow.style.overflow = "hidden";
    }
    root.style.height = "100%";
    root.style.minHeight = `${minH}px`;
    root.style.maxHeight = "none";
    root.style.flex = "1 1 0";
    root.style.overflow = "hidden";
    cards.style.height = "auto";
    cards.style.flex = "1 1 0";
    cards.style.minHeight = `${cardMinHeightForState(runtime.state) + CARD_SCROLLBAR_SPACE}px`;
}

function ensureNodes2TimelineObserver(node, runtime, timelineRow) {
    // No observer is needed anymore. The Nodes 2.0 grid track is the source of
    // truth and root/cards fill it with percentage/flex sizing. Keeping a
    // ResizeObserver that writes measured pixels back into the content would
    // recreate the one-way growth latch we are explicitly avoiding.
    runtime.nodes2TimelineObserver?.disconnect?.();
    runtime.nodes2TimelineObserver = null;
    runtime.nodes2ObservedTimelineRow = timelineRow || null;
}

function syncDomHeight(node, runtime, forceMin = false, retry = 0) {
    if (!node || !runtime?.domWidget || runtime.syncingDomHeight) return;

    const mode = domWidgetRenderMode(runtime.root);
    if (mode === "pending") {
        if (retry < 12) {
            requestAnimationFrame(() => syncDomHeight(node, runtime, forceMin, retry + 1));
        }
        return;
    }

    // Nodes 2.0 owns the DOM-widget row height. Never derive a new getHeight
    // value from node.size here: node.size -> DOM getHeight -> node.size is the
    // feedback loop that created the infinite-height nodes.
    if (mode === "nodes2") {
        setLegacyExtenderWidgetFullWidth(runtime, false);
        const currentH = Number(node.size?.[1] || 0);
        const y = Number(runtime.domWidget.last_y);
        const nodes2MinH = nodes2MinHeightForState(runtime.state);
        const fallbackH = Number.isFinite(y) && y > 0
            ? y + nodes2MinH + BOTTOM_PAD
            : nodes2MinH + 180;

        // One-time recovery for workflows that were already saved with a
        // runaway height by an older build. This is not DOM-driven resizing;
        // it only removes a clearly corrupted value.
        if (
            runtime.lastRenderMode !== "nodes2" &&
            obviouslyPoisonedHeight(currentH, fallbackH)
        ) {
            runtime.syncingDomHeight = true;
            try {
                const rememberedLegacyH = Number(runtime.legacyNodeHeight);
                const targetH = (
                    Number.isFinite(rememberedLegacyH) &&
                    !obviouslyPoisonedHeight(rememberedLegacyH, fallbackH)
                )
                    ? Math.max(fallbackH, rememberedLegacyH)
                    : fallbackH;
                const targetW = Math.max(
                    NODE_MIN_WIDTH,
                    Number(node.size?.[0] || NODE_MIN_WIDTH)
                );
                node.setSize([targetW, targetH]);
            } finally {
                runtime.syncingDomHeight = false;
            }
        }

        runtime.lastRenderMode = "nodes2";

        // Vue owns the node height, but the Extender owns which of its widget
        // rows is allowed to expand. Normalize the Nodes 2.0 grid so hidden
        // serialized multiline widgets cannot keep an invisible `auto` track.
        const timelineRow = nodes2NormalizeWidgetGrid(runtime);
        ensureNodes2TimelineObserver(node, runtime, timelineRow);
        applyNodes2TimelineHeight(runtime, timelineRow);
        runtime.root.style.setProperty("--comfy-widget-min-height", `${nodes2MinH}px`);
        runtime.root.style.paddingTop = `${5 + NODES2_TOP_GAP}px`;
        return;
    }

    // Legacy only: prevent ComfyUI from pinning the DOM widget to the stale
    // sidebar-adjusted host width. Keep widget.width undefined so LiteGraph
    // always falls back to the live node width, exactly like Final Decode.
    setLegacyExtenderWidgetFullWidth(runtime, true);

    const y = Number(runtime.domWidget.last_y);
    if (!Number.isFinite(y) || y <= 0) {
        if (retry < 12) {
            requestAnimationFrame(() => syncDomHeight(node, runtime, forceMin, retry + 1));
        }
        return;
    }

    // Remove Nodes 2.0-only intrinsic sizing when returning to Legacy.
    runtime.nodes2TimelineObserver?.disconnect?.();
    runtime.nodes2TimelineObserver = null;
    runtime.nodes2ObservedTimelineRow = null;
    runtime.nodes2WidgetGridObserver?.disconnect?.();
    runtime.nodes2WidgetGridObserver = null;
    runtime.nodes2ObservedWidgetGrid = null;
    runtime.nodes2WidgetGrid = null;
    runtime.root.style.paddingTop = "5px";
    runtime.root.style.minHeight = "0";
    runtime.root.style.setProperty("--comfy-widget-min-height", `${UI_MIN_HEIGHT}px`);
    runtime.root.style.maxHeight = "none";
    runtime.root.style.flex = "0 0 auto";
    runtime.root.style.overflow = "hidden";

    runtime.syncingDomHeight = true;
    try {
        let w = Math.max(NODE_MIN_WIDTH, Number(node.size?.[0] || NODE_MIN_WIDTH));
        let h = Number(node.size?.[1] || 0);
        const uiMinH = uiMinHeightForState(runtime.state);
        const minNodeH = y + uiMinH + BOTTOM_PAD;
        const returningFromNodes2 = runtime.lastRenderMode === "nodes2";

        if (returningFromNodes2) {
            // Restore the last real Legacy height. If this node was first opened
            // in Nodes 2.0 (so there is no stored Legacy size), start from the
            // calculated Legacy minimum instead of inheriting a Vue runaway.
            const rememberedLegacyH = Number(runtime.legacyNodeHeight);
            h = (
                Number.isFinite(rememberedLegacyH) &&
                !obviouslyPoisonedHeight(rememberedLegacyH, minNodeH)
            )
                ? Math.max(minNodeH, rememberedLegacyH)
                : minNodeH;
        } else if (
            runtime.lastRenderMode == null &&
            obviouslyPoisonedHeight(h, minNodeH)
        ) {
            // Also heal workflows that are opened directly in Legacy after an
            // older version serialized an absurd height.
            h = minNodeH;
        } else if (forceMin && h < minNodeH) {
            h = minNodeH;
        }

        if (w !== Number(node.size?.[0]) || h !== Number(node.size?.[1])) {
            node.setSize([w, h]);
        }

        const actualH = Number(node.size?.[1] || h);
        const available = Math.max(uiMinH, actualH - y - BOTTOM_PAD);
        runtime.root.style.height = `${available}px`;
        runtime.cards.style.height = `${Math.max(340, available - 55 - generalSettingsHeight(runtime) - (runtime.state?.refine_enabled ? 66 : 0) - ENHANCEMENT_PANEL_HEIGHT - REF_SECTION_HEIGHT)}px`;
        runtime.cards.style.flex = "0 0 auto";
        runtime.cards.style.minHeight = "";
        runtime.domHeight = available;
        if (!obviouslyPoisonedHeight(actualH, minNodeH)) {
            runtime.legacyNodeHeight = actualH;
        }
        runtime.lastRenderMode = "legacy";
        node.graph?.setDirtyCanvas(true, true);
    } finally {
        runtime.syncingDomHeight = false;
    }
}

function installInvalidationHooks(node, runtime) {
    // Image references are no longer graph sockets. Other input/parameter
    // changes deliberately preserve explicit clip validation as before.
}


function hydrateRuntimeFromNativeWidgets(node, runtime, restoreCache = false) {
    if (!node || !runtime) return;

    // Native workflow widgets are the only persistence source. No onSerialize
    // interception, no node-property mirror, no widgets_values rewriting.
    const rawState = String(runtime.jsonWidget?.value || "");
    const state = parseState(rawState);
    const mode = persistentGenerationMode(node, rawState);
    const motionContext = persistentMotionContext(node, rawState);
    state.motion_context = motionContext;
    activateModeState(state, mode);
    runtime.state = state;
    if (runtime.generationModeWidget) runtime.generationModeWidget.value = mode;
    if (runtime.motionContextWidget) runtime.motionContextWidget.value = motionContext;
    // The saved workflow owns the enhancement mode and the shared brief; the region
    // mirrors both and its proposal UI starts empty until the next Queue returns a
    // payload.
    enhancementRuntimeState(runtime).mode = currentEnhancementMode(node, runtime);
    // A load/rebuild records the model it restored as already observed: reading it back is
    // not an authored edit, so the paint after a load must declare nothing.
    runtime.enhancementModelObserved = resolvedEnhancementModelValue(node);
    if (runtime.enhancementBriefInput) {
        runtime.enhancementBriefInput.value = String(getWidget(node, "scene_brief")?.value ?? "");
    }
    if (runtime.enhancementSystemPromptInput) {
        runtime.enhancementSystemPromptInput.value = String(getWidget(node, "enhancement_system_prompt")?.value ?? "");
    }
    // The native widget is the toggle's storage: it survives a workflow/project reload
    // and there is no separate transient flag or restore store.
    runtime.bulkRandomizeSeeds = boolValue(getWidget(node, "bulk_randomize_seeds")?.value, false);
    if (runtime.bulkSeedToggleInput) runtime.bulkSeedToggleInput.checked = runtime.bulkRandomizeSeeds;
    // A restored workflow never carries an approval into the next Queue.
    if (runtime.enhancementApprovalWidget) runtime.enhancementApprovalWidget.value = "";

    runtime.refsState = parseRefsState(runtime.refsWidget?.value);
    // node.properties is restored by ComfyUI during node.configure(). buildUi()
    // can run before that restore, so always re-read the persisted Refine panel
    // state during hydration instead of keeping the construction-time default.
    runtime.refineSettingsOpen = refineSettingsOpenFromNode(node);
    snapshotModeValidation(runtime, mode, motionContext);
    const restoredValidatedPrefix = validatedPrefixFromState(runtime.state);
    runtime.cachedCount = restoredValidatedPrefix;
    runtime.validatedCount = restoredValidatedPrefix;

    const removedLegacyRefs = removeLegacyImageRefInputs(node);
    syncDynamicAVReferenceInputs(node, runtime);
    if (removedLegacyRefs && refCount(runtime) === 0) {
        runtime.statusText = "Legacy image-ref sockets removed — load references in the Extender";
    }

    const resolutionMode = String(getWidget(node, "resolution_mode")?.value || "manual");
    const savedManualResolution = normalizedManualResolution(runtime.state?.manual_resolution);
    if (resolutionMode === "manual") {
        rememberManualResolution(
            node,
            runtime,
            Number(getWidget(node, "width")?.value || runtime.manualWidth || 896),
            Number(getWidget(node, "height")?.value || runtime.manualHeight || 576),
        );
    } else if (savedManualResolution) {
        // Auto mirrors width/height, so the widgets are not a reliable place to
        // recover the independent Manual fallback after a frontend rebuild.
        rememberManualResolution(
            node,
            runtime,
            savedManualResolution.width,
            savedManualResolution.height,
        );
    } else if (!hasAutoResolutionGuide(runtime)) {
        // Migration for workflows saved before v2.8.2: with Auto and no usable
        // reference, the live width/height values are the actual fallback.
        rememberManualResolution(
            node,
            runtime,
            Number(getWidget(node, "width")?.value || runtime.manualWidth || 896),
            Number(getWidget(node, "height")?.value || runtime.manualHeight || 576),
        );
        runtime.jsonWidget.value = serializeState(runtime.state);
    }

    render(node, runtime);
    syncResolutionMirror(node, runtime);
    syncDomHeight(node, runtime, true);
    if (restoreCache) restoreCacheState(node, runtime);
}

function finalizeRuntimeAfterGraphLoad(node, runtime) {
    if (!node || !runtime) return;
    runtime.hydrating = false;
    runtime.ready = true;
    hydrateRuntimeFromNativeWidgets(node, runtime, true);
    // A VIDEO connection is graph state rather than a native widget value.
    // Probe it only after ComfyUI has finished restoring links so F5/tab loads
    // never race the existing hydration/socket-order protection.
    setTimeout(() => { void refreshContinueVideoSocketState(node, runtime); }, 0);
    // The head is memory-only, so a load/configure/rebuild re-reads what the server holds
    // instead of trusting a restored graph's (or a previous page's) idea of the review. The
    // read adopts the server's answer, and a head that moved makes the held review stale.
    setTimeout(() => { void refreshEnhancementHead(node, runtime); }, 0);
}

// ---------------------------------------------------------------------------
// Prompt enhancement region (AC5).
//
// One additive region inside the existing timeline DOM widget: it owns the mode
// control, the scene brief, the disclosure, the read-only proposal preview, the
// Refresh revision and the one-shot Approve-and-generate submission. It never
// builds a second editor, dialog or timeline, never rewrites a card prompt and
// never carries proposal text as HTML (every payload string reaches the DOM as
// textContent only).
// ---------------------------------------------------------------------------

const ENHANCEMENT_MODES = ["off", "automatic", "review_first"];
const ENHANCEMENT_MODE_LABELS = [
    ["off", "Off"],
    ["automatic", "Automatic"],
    ["review_first", "Review first"],
];
// The specification's status vocabulary. The redesign's visual wording (Proposed /
// Applied / Out of date) is derived from these tokens; the tokens themselves stay
// stable so the step-05 region contract and canonical payload consumers keep working.
const ENHANCEMENT_STATUSES = [
    "idle", "preparing", "queued", "ready", "generating", "done", "changed", "stale", "error",
    "refused", "invalid", "interrupted",
];
// The closed FL2VA plan-state set (the spec's ten members) and Automatic's nine prefixed
// members without `automatic-ready`. No other value is ever held or rendered.
const FL2VA_PLAN_STATES = [
    "idle", "preparing", "ready", "refused", "invalid", "generating", "applied",
    "interrupted", "stale", "resuming",
];
const FL2VA_AUTOMATIC_PLAN_STATES = FL2VA_PLAN_STATES
    .filter((state) => state !== "ready")
    .map((state) => `automatic-${state}`);
// Flow height reserved for the collapsed region (its expanded body is an overlay,
// so opening it never reflows or clips the existing reference strip/card row).
const ENHANCEMENT_PANEL_HEIGHT = 33;
const ENHANCEMENT_MESSAGE_LIMIT = 320;
const ENHANCEMENT_DISCLOSURE = "Enhancement sends the scene brief, your system prompt and the "
    + "referenced images to the configured online model once per new proposal.";
// The one supported enhancement path (the server's own `_enhancement_scope_error` text).
const ENHANCEMENT_SUPPORTED_PATH = "MODE: REF2VA with MOTION: OFF and run_mode=full_batch, "
    + "with no wired Prompt Pack.";
const ENHANCEMENT_UNSUPPORTED_GUIDANCE = "Prompt enhancement requires " + ENHANCEMENT_SUPPORTED_PATH;
const ENHANCEMENT_BULK_GUIDANCE = "Randomize clip seeds requires " + ENHANCEMENT_SUPPORTED_PATH
    + " Its stored value is kept.";

// Prompt-only submission (AC7). The Extender is not an output node, so the host refuses it
// as a `partial_execution_targets` entry; this pack's private sink is admitted instead and
// consumes the Extender's `status` output, which makes the sink depend on the Extender and
// execute it without resolving any render-only input. The sink exists only in the submitted
// API copy: it is never part of a saved workflow and never reaches a widget value.
const PROMPT_ONLY_SINK_ID = "h3_prompt_only_sink";
const PROMPT_ONLY_SINK_CLASS = "MiniMaxH3PromptSink";
// The Extender returns (cache, clip_count, validated_count, status, cache_size_mb, build):
// index 3 is the STRING status output the sink links to.
const PROMPT_ONLY_STATUS_INDEX = 3;
const PROMPT_ONLY_ACTION_KINDS = ["prepare", "regenerate"];
const PROMPT_ONLY_SCOPE_ALL = "all";
const PROMPT_ONLY_MAX_ISSUED_IDENTITIES = 32;
const ENHANCEMENT_QUEUED_TEXT = "Queued — waiting behind other work…";
const ENHANCEMENT_IN_FLIGHT_MESSAGE =
    "A prompt-only pass is already in flight for this node. Wait for it to finish.";
const ENHANCEMENT_CLIENT_ID_MESSAGE =
    "Waiting for ComfyUI's client id before submitting the prompt-only pass.";
// A deferred action is bounded: the host may never send another status frame, and a control
// that waits forever is a dead control. When the wait expires the action is dropped (never
// auto-submitted) and the user is told how to recover.
const ENHANCEMENT_CLIENT_ID_WAIT_MS = 8000;
const ENHANCEMENT_CLIENT_ID_TIMEOUT_MESSAGE =
    "ComfyUI has not supplied this browser's client id, so the prompt-only pass was not "
    + "submitted. Reload the page or reconnect, then click Prepare prompts again.";
// The serializer wait is bounded the same way: a serializer that never settles must not hold
// the node's reservation forever, because that disables every control with no recovery but a
// reload (the dead-control class the client-id wait was already bounded against).
const ENHANCEMENT_SERIALIZER_WAIT_MS = 15000;
const ENHANCEMENT_SERIALIZER_TIMEOUT_MESSAGE =
    "ComfyUI's graph serializer did not finish in time, so the prompt-only pass was not "
    + "submitted. Click Prepare prompts again.";
const ENHANCEMENT_MANUAL_MODE_MESSAGE =
    "Prepare and Regenerate are available in Review first. Switch Mode to Review first to "
    + "prepare prompts.";
const ENHANCEMENT_SUPERSEDED_MESSAGE =
    "The pending prompt pass was superseded by a change to this clip. Prepare or Regenerate "
    + "to refresh the proposal.";
const ENHANCEMENT_SUBMISSION_FAILED_MESSAGE =
    "The prompt-only pass could not be submitted. Queue to try again.";
const ENHANCEMENT_SUBMISSION_REJECTED_MESSAGE =
    "ComfyUI rejected the prompt-only pass. Queue to try again.";
const ENHANCEMENT_PROMPT_ONLY_MISSING_MESSAGE =
    "The prompt-only pass returned no proposal. Queue to try again.";
const ENHANCEMENT_PROMPT_ONLY_INTERRUPTED_MESSAGE =
    "The prompt-only pass was interrupted. Queue to try again.";
// The FL2VA typed pair cannot be invented: without the authored-input digest the action is
// refused locally instead of posting an envelope the backend would refuse before any request.
const ENHANCEMENT_PAIR_UNAVAILABLE_MESSAGE =
    "The FL2VA prompt pass needs the current authored-input fingerprint, which this browser "
    + "could not compute. Reload the page, then try again.";

// A fresh one-shot value per submission. A repeated carrier value would be served from the
// host's node cache without re-running the Extender, which is exactly the silent-cache-hit
// failure AC7 makes observable.
let enhancementNonceSequence = 0;
function freshEnhancementNonce() {
    enhancementNonceSequence += 1;
    const time = Date.now().toString(36);
    const sequence = enhancementNonceSequence.toString(36);
    const random = Math.random().toString(36).slice(2, 10);
    return `${time}-${sequence}-${random}`;
}

// One pure builder per accepted carrier shape (prompt_enhancement.parse_carrier's grammar).
//
// The FL2VA typed pair (the head revision plus the authored-input fingerprint) is the bounded
// additive extension on the Manual and Automatic envelopes. It is both-or-neither, and a
// Ref2VA envelope carries neither member at all - not an empty one - so its text stays
// byte-identical to before this extension.
function enhancementFl2vaMode(runtime) {
    return String(runtime?.state?.generation_mode || "ref2va") === "fl2va";
}

function enhancementFingerprintIsCanonical(value) {
    return typeof value === "string" && /^[0-9a-f]{64}$/.test(value);
}

function attachEnhancementTypedPair(envelope, pair) {
    if (!envelope || typeof envelope !== "object" || !pair) return envelope;
    envelope.revision = pair.revision;
    envelope.fingerprint = pair.fingerprint;
    return envelope;
}

// The async pair one submission carries: the revision is read first, then the authored inputs
// are hashed, so a head that moved while the digest was computed leaves the carrier behind the
// head instead of silently adopting the newer revision. `null` means the browser cannot
// compute the digest (no WebCrypto), and the caller refuses rather than inventing one.
async function enhancementSubmissionPair(runtime) {
    const revision = enhancementHeadRevision(runtime);
    const fingerprint = await enhancementFingerprint(runtime);
    if (!Number.isInteger(revision) || revision < 0) return null;
    if (!enhancementFingerprintIsCanonical(fingerprint)) return null;
    return { revision, fingerprint };
}

function enhancementPrepareEnvelope(nonce, pair = null) {
    return attachEnhancementTypedPair(
        { kind: "prepare", scope: PROMPT_ONLY_SCOPE_ALL, nonce: String(nonce) },
        pair,
    );
}

function enhancementRegenerateEnvelope(scope, nonce, pair = null) {
    return attachEnhancementTypedPair({
        kind: "regenerate",
        scope: String(scope ?? "").trim() || PROMPT_ONLY_SCOPE_ALL,
        nonce: String(nonce),
    }, pair);
}

function enhancementAutomaticEnvelope(token, pair = null) {
    return attachEnhancementTypedPair({ kind: "auto", token: String(token) }, pair);
}

function enhancementCarrierText(envelope) {
    return JSON.stringify(envelope);
}

// The Automatic envelope is assembled by the host's own serializer, not by `beforeQueued`:
// that hook is synchronous, while the FL2VA pair needs the async authored digest. The pending
// intent is one-shot per Queue, becomes a full carrier inside the approval widget's awaited
// `serializeValue`, and is cleared by `afterQueued` (and at the start of the next Queue).
function pendingAutomaticEnhancement(runtime) {
    const record = runtime?.enhancementPendingAutomatic;
    return record && typeof record === "object" ? record : null;
}

function beginAutomaticEnhancementCarrier(runtime, token) {
    if (!runtime) return null;
    runtime.enhancementPendingAutomatic = enhancementFl2vaMode(runtime)
        ? { token: String(token), consumed: false }
        : null;
    return runtime.enhancementPendingAutomatic;
}

function clearAutomaticEnhancementCarrier(runtime) {
    if (runtime) runtime.enhancementPendingAutomatic = null;
}

// The per-node in-flight registry: one Map from the transport prompt id to the record of
// the submission that produced it. It lives next to `runtime.enhancement`, is never
// persisted and is dropped with the runtime object.
function pendingInFlight(runtime) {
    if (!runtime) return new Map();
    if (!(runtime.enhancementInFlight instanceof Map)) runtime.enhancementInFlight = new Map();
    return runtime.enhancementInFlight;
}

// The one-shot reservation taken *before* the frontend serializer is awaited: until the POST
// returns a prompt id there is no registry key yet, and without the reservation a double
// click or an Approve during that window could start a second submission. It is bound to
// `{promptId, nonce}` when the POST returns and released exactly once on every terminal
// path of the submission that took it.
function enhancementReservation(runtime) {
    const record = runtime?.enhancementReservation;
    return record && typeof record === "object" ? record : null;
}

function reserveEnhancementSubmission(runtime, record) {
    if (!runtime || !record) return null;
    if (enhancementReservation(runtime) || pendingInFlight(runtime).size > 0) return null;
    runtime.enhancementReservation = record;
    return record;
}

function releaseEnhancementReservation(runtime, reservation) {
    if (!runtime || !reservation) return false;
    if (runtime.enhancementReservation !== reservation) return false;
    runtime.enhancementReservation = null;
    return true;
}

function enhancementInFlight(runtime) {
    return pendingInFlight(runtime).size > 0 || Boolean(enhancementReservation(runtime));
}

// The one-shot identities this node issued during this session. A payload that carries a
// non-empty identity this node never issued belongs to a submission this client did not
// make, so it can never be published as an ordinary manual-run update.
function issuedEnhancementIdentities(runtime) {
    if (!runtime) return new Set();
    if (!(runtime.enhancementIssuedIdentities instanceof Set)) {
        runtime.enhancementIssuedIdentities = new Set();
    }
    return runtime.enhancementIssuedIdentities;
}

function rememberEnhancementIdentity(runtime, identity) {
    const text = String(identity ?? "");
    if (!runtime || !text) return text;
    const issued = issuedEnhancementIdentities(runtime);
    issued.add(text);
    while (issued.size > PROMPT_ONLY_MAX_ISSUED_IDENTITIES) {
        const oldest = issued.values().next();
        if (oldest.done) break;
        issued.delete(oldest.value);
    }
    return text;
}

function enhancementIdentityIssued(runtime, identity) {
    const text = String(identity ?? "");
    return Boolean(text) && issuedEnhancementIdentities(runtime).has(text);
}

// The one-shot identities this session *retired*: a submission invalidated by an edit, a
// mode switch, a project switch or a workflow reload. Its execution may already be running
// on the host, so a late completion can arrive after the record is gone; echoing a retired
// identity must never publish text into a proposal the user has since changed.
function supersededEnhancementIdentities(runtime) {
    if (!runtime) return new Set();
    if (!(runtime.enhancementSupersededIdentities instanceof Set)) {
        runtime.enhancementSupersededIdentities = new Set();
    }
    return runtime.enhancementSupersededIdentities;
}

function rememberSupersededEnhancementIdentity(runtime, identity) {
    const text = String(identity ?? "");
    if (!runtime || !text) return text;
    const retired = supersededEnhancementIdentities(runtime);
    retired.add(text);
    while (retired.size > PROMPT_ONLY_MAX_ISSUED_IDENTITIES) {
        const oldest = retired.values().next();
        if (oldest.done) break;
        retired.delete(oldest.value);
    }
    return text;
}

function enhancementIdentitySuperseded(runtime, identity) {
    const text = String(identity ?? "");
    return Boolean(text) && supersededEnhancementIdentities(runtime).has(text);
}

// The identities whose completion this session has already consumed: a payload that was
// published, or a terminal outcome the lifecycle settled. A prompt-only pass can finish
// before its own `POST /prompt` response reaches the frontend (the pass is a round trip
// shorter than the response), so the submission that awaits that response must be able to
// tell that its submission is already terminal. Without it the submission's tail records an
// in-flight entry and writes `preparing` over the delivered proposal, leaving the region
// stuck with one in-flight record and no Approve.
function settledEnhancementIdentities(runtime) {
    if (!runtime) return new Set();
    if (!(runtime.enhancementSettledIdentities instanceof Set)) {
        runtime.enhancementSettledIdentities = new Set();
    }
    return runtime.enhancementSettledIdentities;
}

function rememberSettledEnhancementIdentity(runtime, identity) {
    const text = String(identity ?? "");
    if (!runtime || !text) return text;
    const settled = settledEnhancementIdentities(runtime);
    settled.add(text);
    while (settled.size > PROMPT_ONLY_MAX_ISSUED_IDENTITIES) {
        const oldest = settled.values().next();
        if (oldest.done) break;
        settled.delete(oldest.value);
    }
    return text;
}

function enhancementIdentitySettled(runtime, identity) {
    const text = String(identity ?? "");
    return Boolean(text) && settledEnhancementIdentities(runtime).has(text);
}

// The request identities of this node's own prompt-only submissions. Such a pass bypasses the
// Queue hooks and never records a seed admission, so its completion must not consume the
// admission of an ordinary render that is still outstanding.
function promptOnlyEnhancementIdentities(runtime) {
    if (!runtime) return new Set();
    if (!(runtime.enhancementPromptOnlyIdentities instanceof Set)) {
        runtime.enhancementPromptOnlyIdentities = new Set();
    }
    return runtime.enhancementPromptOnlyIdentities;
}

function rememberPromptOnlyEnhancementIdentity(runtime, identity) {
    const text = String(identity ?? "");
    if (!runtime || !text) return text;
    const issued = promptOnlyEnhancementIdentities(runtime);
    issued.add(text);
    while (issued.size > PROMPT_ONLY_MAX_ISSUED_IDENTITIES) {
        const oldest = issued.values().next();
        if (oldest.done) break;
        issued.delete(oldest.value);
    }
    return text;
}

function enhancementPromptOnlyIdentity(runtime, identity) {
    const text = String(identity ?? "");
    return Boolean(text) && promptOnlyEnhancementIdentities(runtime).has(text);
}

// A submission requested before the host published its client id is deferred, never minted.
const ENHANCEMENT_DEFERRED_ACTIONS = new Set();

// The bounded wait is a function so a DOM-less harness can shorten it without sleeping.
function enhancementClientIdWaitMs() {
    return ENHANCEMENT_CLIENT_ID_WAIT_MS;
}

function hasDeferredPromptOnlyAction(runtime) {
    for (const action of ENHANCEMENT_DEFERRED_ACTIONS) {
        if (action.runtime === runtime) return true;
    }
    return false;
}

function deferPromptOnlyAction(node, runtime, kind, scope) {
    clearDeferredPromptOnlyActions(runtime);
    const action = { node, runtime, kind, scope, timer: null };
    ENHANCEMENT_DEFERRED_ACTIONS.add(action);
    const wait = Math.max(0, Math.trunc(Number(enhancementClientIdWaitMs()) || 0));
    if (wait > 0 && typeof setTimeout === "function") {
        action.timer = setTimeout(() => expireDeferredPromptOnlyAction(action), wait);
    }
    return action;
}

// The explicit recovery for a wait that never ends: drop the action (never submit it late),
// say what to do, and repaint so the controls are usable again.
function expireDeferredPromptOnlyAction(action) {
    if (!action || !ENHANCEMENT_DEFERRED_ACTIONS.has(action)) return false;
    ENHANCEMENT_DEFERRED_ACTIONS.delete(action);
    action.timer = null;
    const { node, runtime } = action;
    if (!runtime) return false;
    const enhancement = enhancementRuntimeState(runtime);
    enhancement.message = capEnhancementText(
        ENHANCEMENT_CLIENT_ID_TIMEOUT_MESSAGE,
        ENHANCEMENT_MESSAGE_LIMIT,
    );
    paintEnhancementRegion(node, runtime);
    return true;
}

function clearDeferredPromptOnlyActions(runtime) {
    for (const action of Array.from(ENHANCEMENT_DEFERRED_ACTIONS)) {
        if (!runtime || action.runtime === runtime) {
            if (action.timer && typeof clearTimeout === "function") clearTimeout(action.timer);
            action.timer = null;
            ENHANCEMENT_DEFERRED_ACTIONS.delete(action);
        }
    }
}

// Every reconciliation the module starts (queue sync, history read, deferred wake-up) is
// serialized here, so two frames can never interleave two releases of one record. The UI
// never awaits the chain; a caller that has to wait (or a DOM-less harness) schedules a
// no-op through this same entry point and awaits the returned promise.
let enhancementReconcileChain = Promise.resolve();

function scheduleEnhancementReconcile(task) {
    enhancementReconcileChain = enhancementReconcileChain
        .then(() => task())
        .catch(() => undefined);
    return enhancementReconcileChain;
}

// The frontend's own client id, assigned from the websocket `status` frame's sid. It is
// never minted here: the host delivers executed/terminal frames only to the submitting
// client, so an empty or unknown id must refuse and wait for the next status event.
function enhancementClientId() {
    const client = app?.api || api || null;
    const value = client ? client.clientId : "";
    return String(value ?? "").trim();
}

function enhancementRuntimes() {
    const rows = [];
    for (const node of app?.graph?._nodes || []) {
        if (!(node?.comfyClass === TARGET || node?.type === TARGET)) continue;
        const runtime = node.__h3Extender;
        if (runtime) rows.push({ node, runtime });
    }
    return rows;
}

// `/history/{prompt_id}` and `/queue` are the host's existing routes: one GET each, only
// while a record is in flight, and never a new endpoint.
async function enhancementFetchJson(route) {
    try {
        const client = app?.api || api || null;
        let response = null;
        if (client && typeof client.fetchApi === "function") {
            response = await client.fetchApi(route, { cache: "no-store" });
        } else if (typeof fetch === "function" && api && typeof api.apiURL === "function") {
            response = await fetch(api.apiURL(route), { cache: "no-store" });
        }
        if (!response || response.ok === false) return null;
        return await response.json();
    } catch (_) {
        return null;
    }
}

function enhancementQueuePromptIds(list) {
    const ids = new Set();
    for (const item of Array.isArray(list) ? list : []) {
        const value = Array.isArray(item) ? item[1] : (item?.prompt_id ?? item?.[1]);
        if (value) ids.add(String(value));
    }
    return ids;
}

// The executed node's `ui` output is what the host keeps in its history entry
// (`execution.py` copies `ui_info["output"]` into the stored `outputs`).
function enhancementHistoryPayload(history, promptId, nodeId) {
    const entry = history && typeof history === "object" ? history[String(promptId)] : null;
    const outputs = entry && typeof entry.outputs === "object" && entry.outputs ? entry.outputs : {};
    const output = outputs[String(nodeId)] ?? outputs[String(Number(nodeId))];
    const info = output?.h3_extender_state?.[0];
    return info && typeof info === "object" ? info : null;
}

function normalizeEnhancementMode(value) {
    const text = String(value ?? "").trim();
    return ENHANCEMENT_MODES.includes(text) ? text : "off";
}

// Accessibility attributes are set through the DOM API when the host element
// exposes it (older third-party DOM stubs may not); the region stays readable
// either way.
function setEnhancementAttribute(element, name, value) {
    if (element && typeof element.setAttribute === "function") {
        element.setAttribute(name, String(value));
    }
}

function enhancementStateDefaults() {
    return {
        mode: "off",
        status: "idle",
        identity: "",
        entries: [],
        // The FL2VA typed display half: per-clip frame_count/fps/review_state and the seven
        // declared per-guide members. The Ref2VA path leaves both empty.
        clips: [],
        planState: "",
        reasonClass: "",
        revision: 0,
        approvalGeneration: null,
        approvalToken: "",
        snapshotId: null,
        requestedClipIds: [],
        previousProposal: null,
        resumeAvailable: false,
        hasPayload: false,
        // The arrival state of the persisted head in this page: "" (nothing read yet),
        // "reading", "bound"/"unbound" (the server's answer was adopted), "foreign"/
        // "unavailable" (the readback was refused, so the stored review is not shown as
        // current) and "declaration-rejected" (the sender's own POST was refused).
        headState: "",
        // The clip ids the matching render execution actually sampled (1-based `generated`
        // mapped onto the active timeline). Applied is shown only for these.
        appliedClipIds: new Set(),
        changeCategories: [],
        message: "",
        applied: false,
        superseded: false,
        // One-shot client intent: "approve" only while an approved submission is in
        // flight, "auto" only while a deliberate Automatic Run was just serialized. It is
        // set before the host serializes the submission and consumed by afterQueued, so the
        // prepare-vs-generation classification never reads the cleared approval widget.
        // The prompt-only path never writes it: the direct api.queuePrompt call bypasses
        // both queue hooks, so a value written there would leak into the next Queue.
        submission: "",
    };
}

function enhancementRuntimeState(runtime) {
    if (!runtime) return enhancementStateDefaults();
    if (!runtime.enhancement || typeof runtime.enhancement !== "object") {
        runtime.enhancement = enhancementStateDefaults();
    }
    return runtime.enhancement;
}

function capEnhancementText(value, limit) {
    const text = String(value ?? "");
    const max = Number(limit);
    if (!Number.isFinite(max) || max <= 0 || text.length <= max) return text;
    return `${text.slice(0, Math.max(0, max - 1))}…`;
}

function normalizeEnhancementEntries(value) {
    if (!Array.isArray(value)) return [];
    const rows = [];
    for (const item of value) {
        if (!item || typeof item !== "object") continue;
        const clipId = String(item.clip_id ?? "").trim();
        const prompt = String(item.prompt ?? "");
        if (!clipId || !prompt) continue;
        rows.push({
            clip_id: clipId,
            label: String(item.label ?? ""),
            prompt,
        });
    }
    return rows;
}

function normalizeEnhancementCategories(value) {
    if (!Array.isArray(value)) return [];
    const rows = [];
    for (const item of value) {
        const text = capEnhancementText(item, 40).trim();
        if (text && !rows.includes(text)) rows.push(text);
    }
    return rows;
}

// Normalize a payload/in-flight status onto the specification vocabulary. The redesign's
// extra state names are accepted as aliases only; they are never stored.
function normalizeEnhancementStatus(value) {
    const text = String(value ?? "").trim().toLowerCase();
    if (!text) return "";
    if (text === "rendering") return "generating";
    if (text === "regenerating") return "preparing";
    if (text === "applied") return "done";
    if (text === "out_of_date") return "stale";
    return ENHANCEMENT_STATUSES.includes(text) ? text : "";
}

// One closed plan state. It returns exactly one member of the closed set, never the raw
// token: a missing/unknown token is `stale`, never `ready`, and an unknown `automatic-*`
// token is `automatic-stale`. In Automatic mode an unqualified member gains its qualifying
// prefix, so the UI can never hold or render an unqualified Automatic state; the Automatic
// cycle has no `ready` arm, so an unqualified `ready` there is out of set and becomes
// `automatic-stale`.
function normalizeFl2vaPlanState(value, automatic = false) {
    const token = String(value ?? "").trim();
    if (!token) return "";
    if (FL2VA_AUTOMATIC_PLAN_STATES.includes(token)) return token;
    if (token.startsWith("automatic-")) return "automatic-stale";
    const base = FL2VA_PLAN_STATES.includes(token) ? token : "stale";
    if (!automatic) return base;
    return base === "ready" ? "automatic-stale" : `automatic-${base}`;
}

function fl2vaPlanStateBase(state) {
    const token = String(state ?? "");
    return token.startsWith("automatic-") ? token.slice("automatic-".length) : token;
}

// The payload's typed display half. Only the declared members survive this normalization;
// the values are never coerced into a different owner or lifecycle.
function normalizeEnhancementClipRows(value) {
    if (!Array.isArray(value)) return [];
    const rows = [];
    for (const item of value) {
        if (!item || typeof item !== "object") continue;
        const clipId = String(item.clip_id ?? item.clipId ?? "");
        if (!clipId) continue;
        const guides = (Array.isArray(item.guides) ? item.guides : [])
            .filter((row) => row && typeof row === "object")
            .map((row) => {
                const lifecycle = String(row.lifecycle ?? "");
                return {
                    guide_id: String(row.guide_id ?? row.guideId ?? ""),
                    guide_ownership: String(row.guide_ownership ?? row.guideOwnership ?? "") === "pe"
                        ? "pe"
                        : "fixed",
                    authored_frame: Number.isInteger(row.authored_frame ?? row.authoredFrame)
                        ? (row.authored_frame ?? row.authoredFrame)
                        : null,
                    proposed_frame: Number.isInteger(row.proposed_frame ?? row.proposedFrame)
                        ? (row.proposed_frame ?? row.proposedFrame)
                        : null,
                    applied_frame: Number.isInteger(row.applied_frame ?? row.appliedFrame)
                        ? (row.applied_frame ?? row.appliedFrame)
                        : null,
                    resolved_seconds: Number.isFinite(Number(row.resolved_seconds ?? row.resolvedSeconds))
                        ? Number(row.resolved_seconds ?? row.resolvedSeconds)
                        : null,
                    lifecycle: ["authored", "proposed", "applied", "previous"].includes(lifecycle)
                        ? lifecycle
                        : "authored",
                };
            });
        rows.push({
            clip_id: clipId,
            frame_count: Number.isInteger(item.frame_count ?? item.frameCount)
                ? (item.frame_count ?? item.frameCount)
                : null,
            fps: Number.isFinite(Number(item.fps)) && Number(item.fps) > 0
                ? Number(item.fps)
                : FL2VA_FPS,
            review_state: String(item.review_state ?? item.reviewState ?? ""),
            guides,
        });
    }
    return rows;
}

function normalizePreviousProposal(value) {
    if (!value || typeof value !== "object") return null;
    const entries = (Array.isArray(value.entries) ? value.entries : [])
        .filter((row) => row && typeof row === "object")
        .map((row) => ({
            clip_id: String(row.clip_id ?? ""),
            label: String(row.label ?? ""),
            prompt: String(row.prompt ?? ""),
        }))
        .filter((row) => row.clip_id);
    if (!entries.length && !value.identity) return null;
    return {
        identity: String(value.identity ?? ""),
        entries,
        // A previous proposal is never approvable, whatever the payload says.
        approvable: false,
    };
}

function enhancementEntryForClip(runtime, clipId) {
    const entries = runtime?.enhancement?.entries;
    if (!Array.isArray(entries)) return null;
    const key = String(clipId ?? "");
    for (const entry of entries) {
        if (String(entry?.clip_id ?? "") === key) return entry;
    }
    return null;
}

// Proposed / Applied / Out of date for one card. Applied is shown only for the clips the
// matching render payload actually sampled, never for a failure, a stale payload or
// another run.
function enhancementClipReviewState(runtime, clipId) {
    const enhancement = runtime?.enhancement || enhancementStateDefaults();
    // The backend's per-clip review state is authoritative whenever the payload carries it.
    const payloadState = enhancementPayloadReviewState(runtime, clipId);
    if (payloadState) {
        if (String(enhancement.status || "") === "changed") return "out_of_date";
        return payloadState === "authored" ? "" : payloadState;
    }
    if (!enhancementEntryForClip(runtime, clipId)) return "";
    const status = String(enhancement.status || "idle");
    const appliedClipIds = enhancement.appliedClipIds instanceof Set
        ? enhancement.appliedClipIds
        : new Set(Array.isArray(enhancement.appliedClipIds) ? enhancement.appliedClipIds.map(String) : []);
    if (status === "done") {
        return appliedClipIds.has(String(clipId ?? "")) ? "applied" : "proposed";
    }
    if (status === "changed" || status === "stale") return "out_of_date";
    return "proposed";
}

// The payload's own `generated` indices (1-based) mapped onto the active timeline, and
// intersected with the proposal it published. This is the only source of `Applied`.
function enhancementAppliedClipIds(runtime, info) {
    if (!Array.isArray(info?.generated) || !info.generated.length) return new Set();
    const covered = new Set(
        normalizeEnhancementEntries(info?.enhancement_entries).map((row) => row.clip_id),
    );
    const ids = new Set();
    for (const value of info.generated) {
        const index = Number(value);
        if (!Number.isInteger(index) || index < 1) continue;
        const clipId = String(runtime?.state?.clips?.[index - 1]?.id ?? "");
        if (!clipId) continue;
        if (covered.size && !covered.has(clipId)) continue;
        ids.add(clipId);
    }
    return ids;
}

// One prompt-only pass per node: a second click is refused while a record is in flight or
// a submission still waits for the host's client id.
function enhancementPromptOnlyBusy(runtime) {
    return enhancementInFlight(runtime) || hasDeferredPromptOnlyAction(runtime);
}

// Whole-set Prepare is offered only in Review first, the one mode whose Queue consumes a
// proposal: in Automatic the next Run would ignore the prepared prompts, so the click must
// never spend a prompt-only request.
function enhancementPrepareAllowed(runtime) {
    if (!runtime) return false;
    const enhancement = enhancementRuntimeState(runtime);
    if (normalizeEnhancementMode(enhancement.mode) !== "review_first") return false;
    return !enhancementPromptOnlyBusy(runtime);
}

// Regenerate (all or one clip) needs a complete current proposal: a ready proposal is the
// only state whose identity the server will accept as "current".
function enhancementRegenerateAllowed(runtime) {
    if (!runtime) return false;
    const enhancement = enhancementRuntimeState(runtime);
    if (normalizeEnhancementMode(enhancement.mode) !== "review_first") return false;
    if (enhancementPromptOnlyBusy(runtime)) return false;
    return String(enhancement.status || "") === "ready" && Boolean(String(enhancement.identity || ""));
}

// Approve is offered only in the ready state of Review first.
function enhancementApproveAllowed(runtime) {
    if (!runtime) return false;
    const enhancement = enhancementRuntimeState(runtime);
    if (normalizeEnhancementMode(enhancement.mode) !== "review_first") return false;
    if (enhancementPromptOnlyBusy(runtime)) return false;
    // A refused, incomplete/invalid, stale, interrupted or previous proposal is never
    // approvable, whatever token the payload carries.
    if (runtime?.state?.generation_mode === "fl2va") {
        const plan = fl2vaPlanStateBase(normalizeFl2vaPlanState(enhancement.planState));
        if (!plan) return false;
        if (["refused", "invalid", "stale", "interrupted", "resuming", "preparing", "generating", "applied", "idle"].includes(plan)) {
            return false;
        }
        if (String(enhancement.reasonClass || "") === "incomplete") return false;
    }
    return String(enhancement.status || "") === "ready"
        && Boolean(String(enhancement.identity || ""))
        && (Array.isArray(enhancement.entries) ? enhancement.entries.length : 0) > 0;
}

// The linked Prompt Library input supplies the system prompt at submission time; the
// frontend mirrors it read-only and never writes the native widget.
function enhancementSystemPromptLinked(node) {
    const entry = findInputEntry(node, "enhancement_system_prompt");
    return Boolean(entry && inputConnected(entry.input));
}

const ENHANCEMENT_MODEL_LINK_GUIDANCE = "Link the LLMModelPicker model output to enhancement_model";

// Resolve the live origin node of one connected input, when the frontend already knows
// it. The graph may store links as a Map or a plain object, and LiteGraph's getInputLink
// is preferred while the socket still reports its link id.
function linkedInputOriginNode(node, inputName) {
    const entry = findInputEntry(node, inputName);
    if (!entry || !inputConnected(entry.input)) return null;
    let link = null;
    try {
        if (typeof node.getInputLink === "function") {
            const resolved = node.getInputLink(Number(entry.slot));
            link = (resolved && typeof resolved === "object")
                ? resolved
                : graphLinkById(node.graph, resolved);
        }
    } catch (_) {}
    if (!link) link = graphLinkById(node.graph, entry.input.link);
    if (!link && entry.input.link && typeof entry.input.link === "object") link = entry.input.link;
    const originId = String(link?.origin_id ?? link?.originId ?? "");
    if (!originId) return null;
    const graph = node.graph;
    try {
        if (typeof graph?.getNodeById === "function") {
            const found = graph.getNodeById(originId);
            if (found) return found;
        }
    } catch (_) {}
    const nodes = Array.isArray(graph?._nodes) ? graph._nodes : [];
    return nodes.find((candidate) => String(candidate?.id) === originId) || null;
}

// The model string a linked picker exposes in its own `model` widget, when visible.
function linkedModelValue(origin) {
    const widgets = Array.isArray(origin?.widgets) ? origin.widgets : [];
    const named = widgets.find((widget) => String(widget?.name ?? "") === "model");
    const candidate = named || widgets.find((widget) => /model/i.test(String(widget?.name ?? "")));
    return String(candidate?.value ?? "").trim();
}

// A read-only projection of the real enhancement_model input. A wired input is a linked
// state — naming the picker's current model when the frontend can see it, and otherwise
// reporting that the value is resolved at run time. Only an unlinked, empty input asks
// the user to link the picker; the UI never writes the native widget.
function enhancementModelIndicatorState(node) {
    const nativeValue = String(getWidget(node, "enhancement_model")?.value ?? "").trim();
    const entry = findInputEntry(node, "enhancement_model");
    if (entry && inputConnected(entry.input)) {
        const resolved = linkedModelValue(linkedInputOriginNode(node, "enhancement_model"));
        return {
            state: "linked",
            text: resolved ? `Linked · ${resolved}` : "Linked — resolved at run time",
            title: resolved
                ? `Read-only: the linked LLMModelPicker supplies ${resolved}`
                : "Read-only: the linked enhancement_model input resolves the model at run time",
        };
    }
    if (nativeValue) {
        return {
            state: "unlinked",
            text: nativeValue,
            title: "Read-only: wire the LLMModelPicker model output to enhancement_model to resolve it at run time",
        };
    }
    return {
        state: "unlinked",
        text: ENHANCEMENT_MODEL_LINK_GUIDANCE,
        title: "Wire the LLMModelPicker model output to enhancement_model",
    };
}

// The supported path is Ref2VA + Motion Off + full_batch with no wired Prompt Pack. The
// guidance names the offending combination before Run; it never disables a control
// (except the bulk seed toggle, which is inert off that path).
function enhancementScopeGuidance(node, runtime) {
    if (!runtime) return "";
    const fl2va = String(runtime.state?.generation_mode || "ref2va") === "fl2va";
    const motionOn = runtime.state?.motion_context !== false;
    const runMode = String(getWidget(node, "run_mode")?.value || "clip_by_clip");
    const promptPack = Boolean(findInputEntry(node, "prompt_pack")
        && inputConnected(findInputEntry(node, "prompt_pack").input));
    if (!fl2va && !motionOn && runMode === "full_batch" && !promptPack) return "";
    const parts = [];
    if (fl2va) parts.push("MODE: FL2VA");
    if (motionOn) parts.push("MOTION: ON");
    if (runMode !== "full_batch") parts.push(`run_mode=${runMode || "unset"}`);
    if (promptPack) parts.push("a wired Prompt Pack");
    return `${ENHANCEMENT_UNSUPPORTED_GUIDANCE} Current: ${parts.join(" • ")}.`;
}

// The bulk override is meaningless outside the supported render path, but its stored
// value is preserved rather than cleared.
function enhancementBulkSeedsDisabled(node, runtime) {
    if (!runtime) return false;
    const fl2va = String(runtime.state?.generation_mode || "ref2va") === "fl2va";
    const motionOn = runtime.state?.motion_context !== false;
    return fl2va || motionOn;
}

function currentEnhancementMode(node, runtime) {
    const widget = runtime?.enhancementModeWidget || getWidget(node, "enhancement_mode");
    if (widget) return normalizeEnhancementMode(widget.value);
    return normalizeEnhancementMode(runtime?.enhancement?.mode);
}

function setEnhancementMode(node, runtime, mode) {
    const next = normalizeEnhancementMode(mode);
    const previous = currentEnhancementMode(node, runtime);
    const widget = runtime?.enhancementModeWidget || getWidget(node, "enhancement_mode");
    if (widget) widget.value = next;
    if (!runtime) return next;
    // A switch between modes changes the meaning of every pending submission: retire it.
    if (next !== previous) invalidatePendingEnhancement(node, runtime, "mode switched");
    const enhancement = enhancementRuntimeState(runtime);
    enhancement.mode = next;
    // The held plan state is re-qualified for the new mode: the closed cycle member stays the
    // same, but an Automatic-mode state carries its `automatic-` prefix (and has no `ready`
    // arm), so a mode switch cannot leave an unqualified member in the UI either.
    if (enhancement.planState) {
        enhancement.planState = normalizeFl2vaPlanState(
            fl2vaPlanStateBase(enhancement.planState),
            next === "automatic",
        );
    }
    if (runtime.enhancementModeSelect && runtime.enhancementModeSelect.value !== next) {
        runtime.enhancementModeSelect.value = next;
    }
    if (next === "off" && previous !== "off") {
        clearEnhancementUi(node, runtime);
        // The card review blocks belong to the region: clearing it clears them too.
        if (node) render(node, runtime);
        return next;
    }
    paintEnhancementRegion(node, runtime);
    // Arrival event (3): a mode switch into the region re-reads the persisted head, so the
    // review the page shows is the head's, not a restored graph's guess.
    if (node && next !== previous) setTimeout(() => { void refreshEnhancementHead(node, runtime); }, 0);
    return next;
}

function clearEnhancementUi(node, runtime) {
    if (!runtime) return;
    const mode = currentEnhancementMode(node, runtime);
    // A region turned Off has no pending arrival: nothing may declare into it.
    cancelEnhancementDeclaration(runtime);
    runtime.enhancement = enhancementStateDefaults();
    runtime.enhancement.mode = normalizeEnhancementMode(mode);
    // Leaving the region drops its transient submission bookkeeping: no record may
    // reconcile and no identity may publish into a region the user turned off.
    runtime.enhancementInFlight = new Map();
    runtime.enhancementReservation = null;
    runtime.enhancementIssuedIdentities = new Set();
    runtime.enhancementSupersededIdentities = new Set();
    runtime.enhancementSettledIdentities = new Set();
    runtime.enhancementPromptOnlyIdentities = new Set();
    // A region turned Off has no pending Automatic carrier to serialize.
    clearAutomaticEnhancementCarrier(runtime);
    clearDeferredPromptOnlyActions(runtime);
    const approvalWidget = runtime.enhancementApprovalWidget || getWidget(node, "enhancement_approval");
    if (approvalWidget) approvalWidget.value = "";
    paintEnhancementRegion(node, runtime);
}

// A UI-visible base-fingerprint edit moves ready/done to `changed` and disables Approve;
// the action family is what requests a new proposal (there is no refresh counter). The
// card labels render that token as "Out of date". A Validated toggle is not a base edit
// (see enhancementNoteValidatedToggle).
function markEnhancementChanged(runtime, category) {
    if (!runtime) return;
    const node = runtime.enhancementNode || null;
    // Every authored edit of this shape also reaches the head: the declaration sender is
    // triggered here, before the early returns below, because the head advance is independent
    // of whether the region happens to hold a ready proposal. The guide-ownership toggle is
    // the one exception: its own bounded toggle POST already advances the head.
    const label = capEnhancementText(category, 40).trim() || "inputs changed";
    if (label !== "guide timing") requestEnhancementDeclaration(node, runtime, label);
    // An edit during a pending prompt-only pass retires that submission: its result would
    // describe inputs the user has already changed.
    invalidatePendingEnhancement(node, runtime, label);
    const enhancement = enhancementRuntimeState(runtime);
    if (normalizeEnhancementMode(enhancement.mode) === "off") return;
    const status = String(enhancement.status || "");
    if (status !== "ready" && status !== "done") return;
    enhancement.status = "changed";
    if (runtime?.state?.generation_mode === "fl2va" && enhancement.planState) {
        // The mode decides the family: an Automatic edit is stale in Automatic's own cycle,
        // so the held state can never fall back to an unqualified member.
        enhancement.planState = normalizeFl2vaPlanState(
            "stale",
            normalizeEnhancementMode(enhancement.mode) === "automatic",
        );
    }
    enhancement.applied = false;
    enhancement.superseded = false;
    if (!Array.isArray(enhancement.changeCategories)) enhancement.changeCategories = [];
    if (!enhancement.changeCategories.includes(label)) enhancement.changeCategories.push(label);
    paintEnhancementRegion(null, runtime);
}

// Marking a clip Validated keeps the current proposal. Un-validating a clip that
// the payload does not cover makes it newly eligible (a base edit).
function enhancementNoteValidatedToggle(runtime, clip) {
    if (!runtime || !clip || Boolean(clip.validated)) return;
    const covered = new Set(
        (runtime.enhancement?.entries || []).map((row) => String(row?.clip_id ?? "")),
    );
    if (covered.has(String(clip.id ?? ""))) return;
    markEnhancementChanged(runtime, "newly eligible clip");
}

// The server's own prepare-vs-generation predicate: review_first without an approval
// carried by *this* submission is a read-only prepare. Read from the one-shot intent,
// never from the enhancement_approval widget (which the submission already cleared).
// Both accepted action intents are generations; only a plain review-first Queue prepares.
function enhancementIsReviewOnlyPrepare(runtime) {
    const enhancement = runtime?.enhancement || {};
    const submission = String(enhancement.submission || "");
    if (submission === "approve" || submission === "auto") return false;
    return normalizeEnhancementMode(enhancement.mode) === "review_first";
}

function enhancementOutOfDateText(enhancement) {
    const categories = (Array.isArray(enhancement.changeCategories) ? enhancement.changeCategories : [])
        .map((item) => capEnhancementText(item, 40).trim())
        .filter(Boolean);
    const list = categories.length ? categories.join(", ") : "inputs changed";
    return `Proposal out of date: ${list}. Prepare or Regenerate to refresh it.`;
}

function enhancementStatusLabel(runtime) {
    const enhancement = runtime?.enhancement || enhancementStateDefaults();
    const status = String(enhancement.status || "idle");
    const fl2va = runtime?.state?.generation_mode === "fl2va";
    const planToken = String(enhancement.planState || "");
    const plan = fl2vaPlanStateBase(planToken);
    // A head this page could not verify is its own named state: with nothing else claiming
    // the region, the line says so instead of inviting a Queue that would admit against an
    // unread head. A held proposal has already moved to out of date by this point.
    if (status === "idle" && !enhancement.hasPayload && String(enhancement.headState || "") === "foreign") {
        return ENHANCEMENT_HEAD_UNVERIFIED_TEXT;
    }
    // The FL2VA plan state is the closed vocabulary's authority: refused, incomplete and
    // invalid are distinct bounded renderings, never a generic failure.
    if (fl2va && (planToken || enhancement.hasPayload)) {
        if (plan === "refused") return "Enhancement refused · no video generated";
        if (plan === "invalid" || String(enhancement.reasonClass || "") === "incomplete") {
            return "Enhancement response incomplete or invalid · no video generated";
        }
        if (plan === "preparing") return "Preparing prompts…";
        if (plan === "generating") return "Generating with the approved prompts…";
        if (plan === "applied") return "Generated with the approved prompts";
        if (plan === "ready") return "Prompts ready — review, then Approve and generate";
        if (plan === "interrupted") {
            return enhancement.snapshotId
                ? "Interrupted — resume, or run again."
                : "Interrupted run can no longer be resumed — run again.";
        }
        if (plan === "resuming") return "Resuming the interrupted run…";
        if (plan === "idle") return "Queue to prepare prompts";
        // Stale, a missing member and an unknown member all render as stale - never ready.
        return enhancementOutOfDateText(enhancement);
    }
    if (status === "queued") return ENHANCEMENT_QUEUED_TEXT;
    if (status === "preparing" || status === "regenerating") return "Preparing prompts…";
    if (status === "ready") return "Prompts ready — review, then Approve and generate";
    if (status === "generating" || status === "rendering") return "Generating with the approved prompts…";
    if (status === "done" || status === "applied") return "Generated with the approved prompts";
    if (status === "changed" || status === "stale" || status === "out_of_date") {
        return enhancementOutOfDateText(enhancement);
    }
    if (status === "error") {
        const message = capEnhancementText(enhancement.message, ENHANCEMENT_MESSAGE_LIMIT).trim();
        return message || "Prompt enhancement failed. Queue to try again.";
    }
    return "Queue to prepare prompts";
}

// The review text lives on the cards now, so the region repaints the registered card
// nodes instead of a panel preview. Every payload string reaches the DOM as textContent
// only; the full proposal text is rendered, never capped.
function enhancementReviewLabelText(state) {
    if (state === "applied") return "Applied";
    if (state === "previous") return "Previous";
    if (state === "out_of_date") return "Out of date";
    if (state === "proposed") return "Proposed";
    return "";
}

function enhancementReviewLabelColor(state) {
    if (state === "applied") return "rgba(115,225,145,.95)";
    if (state === "previous") return "rgba(255,196,140,.95)";
    if (state === "out_of_date") return "rgba(255,196,140,.95)";
    if (state === "proposed") return "rgba(126,196,255,.95)";
    return "rgba(255,255,255,.55)";
}

function paintEnhancementCardNodes(runtime) {
    const nodes = runtime?.enhancementCardNodes;
    if (!(nodes instanceof Map)) return;
    for (const [clipId, entry] of nodes) {
        const proposal = enhancementEntryForClip(runtime, clipId);
        const state = enhancementClipReviewState(runtime, clipId);
        if (entry.label) {
            entry.label.dataset.h3EnhancementState = state;
            entry.label.textContent = enhancementReviewLabelText(state);
            entry.label.style.color = enhancementReviewLabelColor(state);
        }
        if (entry.text) {
            entry.text.textContent = proposal ? String(proposal.prompt ?? "") : "";
        }
        if (entry.frameLabel) {
            const clip = (runtime?.state?.clips || []).find(
                (item) => String(item?.id ?? "") === String(clipId),
            );
            entry.frameLabel.textContent = clip && runtime?.state?.generation_mode === "fl2va"
                ? `${enhancementClipFrameCount(runtime, clip)} frames · ${enhancementClipFps(runtime, clip)} fps`
                : "";
        }
        if (entry.copy) entry.copy.disabled = !proposal;
        if (entry.regenerate) entry.regenerate.disabled = !enhancementRegenerateAllowed(runtime);
    }
}

// One card's read-only review surface: the full entry text (selectable, vertically
// resizable, keyboard-expandable, never capped), its Proposed/Applied/Previous/Out of date
// label, the aligned frame count, the per-clip Regenerate action and the clipboard-only
// Copy. Every string reaches the DOM as textContent only; the authored prompt is never
// overwritten.
function buildClipEnhancementReview(node, runtime, clipId) {
    const block = document.createElement("div");
    block.style.display = "flex";
    block.style.flexDirection = "column";
    block.style.gap = "4px";
    block.style.marginTop = "6px";

    const head = document.createElement("div");
    head.style.display = "flex";
    head.style.alignItems = "center";
    head.style.gap = "6px";
    head.style.minHeight = "13px";
    const heading = document.createElement("span");
    heading.textContent = "ENHANCED PROMPT";
    heading.style.fontSize = "9px";
    heading.style.fontWeight = "700";
    heading.style.letterSpacing = ".03em";
    heading.style.opacity = ".7";
    const label = document.createElement("span");
    label.dataset.h3EnhancementClipId = String(clipId);
    label.dataset.h3EnhancementState = "";
    label.dataset.aiNav = `extender.clip.${clipId}.review-state`;
    setEnhancementAttribute(label, "role", "status");
    label.style.fontSize = "10px";
    label.style.fontWeight = "650";
    const frameLabel = document.createElement("span");
    frameLabel.style.fontSize = "9px";
    frameLabel.style.opacity = ".65";
    frameLabel.style.marginLeft = "auto";
    frameLabel.style.whiteSpace = "nowrap";
    head.append(heading, label, frameLabel);

    const text = document.createElement("div");
    text.dataset.aiNav = `extender.clip.${clipId}.enhanced-prompt`;
    setEnhancementAttribute(text, "role", "textbox");
    setEnhancementAttribute(text, "aria-readonly", "true");
    text.tabIndex = 0;
    text.style.boxSizing = "border-box";
    text.style.width = "100%";
    text.style.height = "84px";
    text.style.flex = "0 0 84px";
    text.style.minHeight = "64px";
    text.style.maxHeight = "420px";
    text.style.resize = "vertical";
    text.style.overflowY = "auto";
    text.style.overflowX = "auto";
    text.style.whiteSpace = "pre-wrap";
    text.style.overflowWrap = "anywhere";
    text.style.wordBreak = "break-word";
    text.style.userSelect = "text";
    text.style.fontSize = "11px";
    text.style.lineHeight = "1.35";
    text.style.padding = "5px 6px";
    text.style.border = "1px solid rgba(255,255,255,.12)";
    text.style.borderRadius = "5px";
    text.style.background = "rgba(0,0,0,.32)";

    const buttons = document.createElement("div");
    buttons.style.display = "flex";
    buttons.style.flexWrap = "wrap";
    buttons.style.gap = "6px";
    const regenerate = document.createElement("button");
    regenerate.type = "button";
    regenerate.textContent = "Regenerate this clip";
    regenerate.dataset.aiNav = `extender.clip.${clipId}.regenerate`;
    regenerate.disabled = true;
    regenerate.addEventListener("click", (event) => {
        event.preventDefault();
        if (regenerate.disabled) return;
        void submitPromptOnlyAction(node, runtime, "regenerate", clipId);
    });
    if (!(runtime.enhancementTextExpanded instanceof Set)) runtime.enhancementTextExpanded = new Set();
    const applyExpanded = (expanded) => {
        text.style.height = expanded ? "360px" : "84px";
        text.style.flex = expanded ? "1 1 auto" : "0 0 84px";
        expand.textContent = expanded ? "Collapse" : "Expand";
        setEnhancementAttribute(expand, "aria-expanded", String(expanded));
    };
    const expand = document.createElement("button");
    expand.type = "button";
    expand.dataset.aiNav = `extender.clip.${clipId}.expand-prompt`;
    expand.title = "Expand or collapse the full proposal text (presentation only)";
    expand.addEventListener("click", (event) => {
        event.preventDefault();
        const expanded = !runtime.enhancementTextExpanded.has(String(clipId));
        if (expanded) runtime.enhancementTextExpanded.add(String(clipId));
        else runtime.enhancementTextExpanded.delete(String(clipId));
        applyExpanded(expanded);
    });
    applyExpanded(runtime.enhancementTextExpanded.has(String(clipId)));
    const copy = document.createElement("button");
    copy.type = "button";
    copy.textContent = "Copy text";
    copy.title = "Copy the shown text to the clipboard only; never changes the clip prompt, the approval or the head";
    copy.dataset.aiNav = `extender.clip.${clipId}.copy-text`;
    copy.disabled = true;
    copy.addEventListener("click", (event) => {
        event.preventDefault();
        if (copy.disabled) return;
        void copyEnhancementTextToClipboard(node, runtime, clipId);
    });
    buttons.append(regenerate, expand, copy);
    block.append(head, text, buttons);

    // Register the card nodes so a paint can refresh the label/text without rebuilding.
    if (!(runtime.enhancementCardNodes instanceof Map)) runtime.enhancementCardNodes = new Map();
    runtime.enhancementCardNodes.set(String(clipId), {
        label, text, frameLabel, regenerate, copy, expand,
    });
    return block;
}

// Copy is clipboard-only: it writes the shown text through the clipboard and nothing else.
// No authored prompt, prompt input, proposal status, cache entry, approval or head moves;
// a clipboard failure is reported without disabling Approve or changing any label.
async function copyEnhancementTextToClipboard(node, runtime, clipId) {
    const entry = enhancementEntryForClip(runtime, clipId);
    if (!entry) return false;
    const text = String(entry.prompt ?? "");
    const enhancement = enhancementRuntimeState(runtime);
    try {
        const clipboard = globalThis.navigator?.clipboard;
        if (!clipboard || typeof clipboard.writeText !== "function") {
            throw new Error("clipboard unavailable");
        }
        await clipboard.writeText(text);
        enhancement.message = "Text copied to the clipboard";
        paintEnhancementRegion(node, runtime);
        return true;
    } catch (_) {
        enhancement.message = "Could not copy the text to the clipboard. Approve is unaffected.";
        paintEnhancementRegion(node, runtime);
        return false;
    }
}

// The single writer of the region's visible state. Called from render() and from
// every enhancement transition, so the repaint is observable without the card rebuild.
function paintEnhancementRegion(node, runtime) {
    if (!runtime) return;
    const owner = node || runtime.enhancementNode || null;
    const enhancement = enhancementRuntimeState(runtime);
    // The native `enhancement_mode` widget is the only persisted authority for the mode:
    // the frontend restores it from the saved graph's `widgets_values`. A repaint may adopt
    // that value, but it must never write its own copy back into the widget. A load/rebuild
    // repaint runs while this runtime copy still holds the construction default, so writing
    // it would replace a graph's authored Review first/Automatic with Off (and leave every
    // Manual control disabled) before the saved value is ever read. Only an explicit user
    // selection (setEnhancementMode) writes the widget.
    const modeWidget = runtime.enhancementModeWidget || getWidget(owner, "enhancement_mode");
    const mode = modeWidget
        ? normalizeEnhancementMode(modeWidget.value)
        : normalizeEnhancementMode(enhancement.mode);
    enhancement.mode = mode;
    if (runtime.enhancementModeSelect && runtime.enhancementModeSelect.value !== mode) {
        runtime.enhancementModeSelect.value = mode;
    }
    if (runtime.enhancementStatusSpan) {
        runtime.enhancementStatusSpan.textContent = enhancementStatusLabel(runtime);
    }

    // Immediate action family: one Prepare, one Regenerate all and one Approve control.
    const busy = enhancementPromptOnlyBusy(runtime);
    const prepareAllowed = enhancementPrepareAllowed(runtime);
    const regenerateAllowed = enhancementRegenerateAllowed(runtime);
    const approveAllowed = enhancementApproveAllowed(runtime);
    if (runtime.enhancementPrepareButton) {
        runtime.enhancementPrepareButton.disabled = !prepareAllowed;
        runtime.enhancementPrepareButton.title = busy
            ? "Waiting for the prompt-only pass in flight to finish"
            : (mode === "review_first"
                ? "Request a fresh full proposal for the whole timeline"
                : "Switch Mode to Review first to prepare prompts");
    }
    if (runtime.enhancementRegenerateAllButton) {
        runtime.enhancementRegenerateAllButton.disabled = !regenerateAllowed;
        runtime.enhancementRegenerateAllButton.title = regenerateAllowed
            ? "Request a fresh proposal for every clip from the current one"
            : (mode === "review_first"
                ? "A complete current proposal is required before regenerating"
                : "Switch Mode to Review first to regenerate prompts");
    }
    if (runtime.enhancementApproveButton) {
        runtime.enhancementApproveButton.disabled = !approveAllowed;
        runtime.enhancementApproveButton.title = approveAllowed
            ? "Submit this proposal exactly once and render it"
            : (busy
                ? "Waiting for the prompt-only pass in flight to finish"
                : (mode === "review_first"
                    ? "Prepare and review a current proposal before approving"
                    : "Switch to Review first to review and approve prompts"));
    }

    // The panel is an in-flow disclosure: aria-expanded reflects the real state and an
    // expand/collapse never changes a plan state or any authored value.
    if (runtime.enhancementPanel) {
        setEnhancementAttribute(runtime.enhancementPanel, "aria-expanded", String(Boolean(runtime.enhancementPanel.open)));
    }

    // A previous proposal stays visible and labelled, and is never approvable.
    if (runtime.enhancementPreviousBanner) {
        const previous = enhancement.previousProposal;
        const count = previous && Array.isArray(previous.entries) ? previous.entries.length : 0;
        runtime.enhancementPreviousBanner.textContent = previous
            ? `Previous proposal — visible, not approvable${count ? ` (${count} clip${count === 1 ? "" : "s"})` : ""}`
            : "";
        runtime.enhancementPreviousBanner.style.display = previous ? "block" : "none";
    }

    // Resume exists only for an interrupted plan with a recoverable snapshot; it is
    // disabled with a stated reason while one is in flight and for an unusable snapshot.
    if (runtime.enhancementResumeButton) {
        const plan = fl2vaPlanStateBase(normalizeFl2vaPlanState(enhancement.planState));
        // Rendered only for an interrupted plan with a recoverable snapshot; an interrupted
        // plan without one states the reason in the status line and offers no control.
        const visible = runtime?.state?.generation_mode === "fl2va"
            && plan === "interrupted"
            && Boolean(enhancement.snapshotId);
        runtime.enhancementResumeButton.style.display = visible ? "inline-block" : "none";
        runtime.enhancementResumeButton.disabled = !visible
            || enhancement.resumeAvailable === false
            || busy;
        runtime.enhancementResumeButton.title = !visible
            ? ""
            : (busy
                ? "Waiting for the interrupted run's resume to settle"
                : "Resume the interrupted run from its admitted snapshot");
    }

    // Linked system-prompt / model controls: read-only mirrors, never editors.
    if (runtime.enhancementSystemPromptInput) {
        const linked = enhancementSystemPromptLinked(owner);
        runtime.enhancementSystemPromptLinked = linked;
        runtime.enhancementSystemPromptInput.readOnly = linked;
        runtime.enhancementSystemPromptInput.placeholder = linked
            ? "Value comes from the linked Prompt Library node"
            : "System prompt sent with every enhancement request";
        runtime.enhancementSystemPromptInput.title = linked
            ? "Read-only: this value comes from the linked enhancement_system_prompt input"
            : "System prompt sent with every enhancement request";
        const nativeValue = String(runtime.enhancementSystemPromptWidget?.value ?? "");
        if (linked || document.activeElement !== runtime.enhancementSystemPromptInput) {
            if (runtime.enhancementSystemPromptInput.value !== nativeValue) {
                runtime.enhancementSystemPromptInput.value = nativeValue;
            }
        }
    }
    if (runtime.enhancementModelIndicator) {
        const modelState = enhancementModelIndicatorState(owner);
        runtime.enhancementModelIndicator.textContent = modelState.text;
        runtime.enhancementModelIndicator.dataset.h3EnhancementModel = modelState.state;
        runtime.enhancementModelIndicator.title = modelState.title;
    }

    // Guidance: name the supported path before Run when the local state contradicts it.
    if (runtime.enhancementGuidance) {
        const guidance = mode === "off" ? "" : enhancementScopeGuidance(owner, runtime);
        runtime.enhancementGuidance.textContent = guidance;
        runtime.enhancementGuidance.style.display = guidance ? "block" : "none";
    }

    // Bulk seed override: a workflow-scoped toggle bound to the native widget. It is
    // disabled (with guidance) outside the supported path; its stored value is kept.
    if (runtime.bulkSeedToggleInput) {
        const disabled = enhancementBulkSeedsDisabled(owner, runtime);
        runtime.bulkSeedToggleInput.checked = Boolean(runtime.bulkRandomizeSeeds);
        runtime.bulkSeedToggleInput.disabled = disabled;
        runtime.bulkSeedToggleInput.title = disabled
            ? ENHANCEMENT_BULK_GUIDANCE
            : "On: every non-validated clip gets a fresh seed for the next real render, whatever its per-clip policy. Off: each clip's own after: policy runs.";
        if (runtime.bulkSeedGuidance) {
            runtime.bulkSeedGuidance.textContent = disabled ? ENHANCEMENT_BULK_GUIDANCE : "";
            runtime.bulkSeedGuidance.style.display = disabled ? "block" : "none";
        }
    }

    if (runtime.enhancementNotice) {
        const message = capEnhancementText(enhancement.message, ENHANCEMENT_MESSAGE_LIMIT).trim();
        const status = String(enhancement.status || "idle");
        const headState = String(enhancement.headState || "");
        // An arrival that could not be verified and a declaration the server refused are
        // named states of their own: their bounded line stays visible even while the review
        // itself is stale, so the region never pretends the head was reached.
        const headLine = headState === "declaration-rejected" || headState === "foreign";
        const showNotice = Boolean(message)
            && (headLine || (status !== "error" && status !== "changed" && status !== "stale"));
        runtime.enhancementNotice.textContent = showNotice ? message : "";
        runtime.enhancementNotice.style.display = showNotice ? "block" : "none";
        if (showNotice && runtime.enhancementPanel) runtime.enhancementPanel.open = true;
    }

    // The proposal text and the Approve state are observed on the real surfaces only: each
    // card's own review block carries its entry text and label, and the Approve control
    // carries its own enabled state.
    paintEnhancementCardNodes(runtime);
    // The model is the one authored fingerprint field no widget of this node reports a change
    // for: it is observed at this read point, and only an actual change declares anything.
    noteEnhancementModelObservation(owner, runtime);
}

// Write one executed proposal payload into the region (ready / done / stale / error).
// The backend's tokens are the specification's vocabulary; the card labels derive their
// Proposed / Applied / Out of date wording from them.
function publishEnhancementPayload(runtime, info) {
    const enhancement = enhancementRuntimeState(runtime);
    // The execution for that submission has returned, so a stale one-shot intent can
    // never leak into a later Queue even if the host never invoked afterQueued.
    enhancement.submission = "";
    // This submission is terminal from now on: its own `POST /prompt` response may still be
    // in flight, and that tail must not record an in-flight state over what just arrived.
    rememberSettledEnhancementIdentity(runtime, info.enhancement_request_id);
    const status = normalizeEnhancementStatus(info.enhancement_status);
    if (status) enhancement.status = status;
    if (info.enhancement_mode !== undefined && info.enhancement_mode !== null) {
        enhancement.mode = normalizeEnhancementMode(info.enhancement_mode);
    }
    enhancement.identity = String(info.enhancement_identity || "");
    enhancement.changeCategories = normalizeEnhancementCategories(info.enhancement_change_categories);
    enhancement.message = capEnhancementText(info.enhancement_message, ENHANCEMENT_MESSAGE_LIMIT);
    // The typed FL2VA display half. A payload without it (every Ref2VA payload) clears the
    // rows, so a clip outside the current proposal can never keep a stale label.
    enhancement.clips = normalizeEnhancementClipRows(info.enhancement_clips ?? info.enhancementClips);
    // The plan state is normalized for this payload's own mode (an Automatic payload can
    // never leave an unqualified member in the held state); `adoptEnhancementHead` below
    // applies the same closed normalizer on its own path.
    enhancement.planState = normalizeFl2vaPlanState(
        info.plan_state ?? info.planState,
        normalizeEnhancementMode(enhancement.mode) === "automatic",
    );
    const reasonClass = String(info.reason_class ?? info.reasonClass ?? "");
    enhancement.reasonClass = reasonClass;
    enhancement.previousProposal = normalizePreviousProposal(
        info.previous_proposal ?? info.previousProposal,
    );
    const snapshot = info.snapshot_id ?? info.snapshotId;
    enhancement.snapshotId = typeof snapshot === "string" && snapshot ? snapshot : null;
    enhancement.resumeAvailable = Boolean(info.resume_available ?? info.resumeAvailable);
    enhancement.approvalGeneration = Number.isInteger(info.approval_generation ?? info.approvalGeneration)
        ? (info.approval_generation ?? info.approvalGeneration)
        : null;
    enhancement.approvalToken = String(info.approval_token ?? info.approvalToken ?? "");
    enhancement.requestedClipIds = Array.isArray(info.requested_clip_ids ?? info.requestedClipIds)
        ? (info.requested_clip_ids ?? info.requestedClipIds).map(String)
        : [];
    enhancement.revision = Number.isInteger(info.revision) ? info.revision : enhancement.revision;
    enhancement.hasPayload = Array.isArray(info.enhancement_clips ?? info.enhancementClips)
        || info.plan_state !== undefined
        || info.planState !== undefined;
    adoptEnhancementHead(runtime, info);
    const entries = normalizeEnhancementEntries(info.enhancement_entries);
    // A ready/done pass owns the proposal rows. A stale/error payload deliberately
    // carries none, so the previous prompts stay visible (marked out of date on stale).
    if (entries.length > 0 || status === "ready" || status === "done") {
        enhancement.entries = entries;
    }
    if (!enhancement.entries.length && enhancement.previousProposal?.entries?.length) {
        // A reloaded stale payload carries no current entries; the previous proposal's
        // entries stay readable (and are never approvable).
        enhancement.entries = enhancement.previousProposal.entries;
    }
    enhancement.applied = status === "done";
    enhancement.superseded = status === "stale";
    // Applied is only ever shown for the clips this payload's own execution sampled.
    enhancement.appliedClipIds = status === "done"
        ? enhancementAppliedClipIds(runtime, info)
        : new Set();
    if (status === "ready") {
        enhancement.applied = false;
        enhancement.superseded = false;
        enhancement.appliedClipIds = new Set();
    }
    // A payload arriving mid-edit must not steal focus or lose the reading position.
    const surfaceState = captureEnhancementSurfaceState(runtime);
    paintEnhancementRegion(null, runtime);
    restoreEnhancementSurfaceState(runtime, surfaceState);
}

// Consume one executed proposal payload through a correlated delivery (AC7).
//
// A payload is published only when it belongs to this node's own live submission: the
// prompt id must match the in-flight record and, when that record carries an identity, the
// payload's echoed `enhancement_request_id` must match it too. Everything else - a late
// frame for an earlier pass, another client's prompt, a node-cache replay of an older
// carrier - is ignored and releases nothing. With no record in flight the payload is the
// ordinary manual-run update it always was, except that an identity this session never
// issued belongs to a submission this client did not make.
function applyEnhancementPayload(runtime, info, promptId = "") {
    if (!runtime || !info) return false;
    const registry = pendingInFlight(runtime);
    const promptKey = String(promptId ?? "");
    const requestId = String(info.enhancement_request_id ?? "");
    // A retired submission's execution may still be running on the host. Its late completion
    // must never publish into a proposal the user has since changed, so the retired identity
    // is refused before it can be mistaken for an ordinary manual-run update.
    if (requestId && enhancementIdentitySuperseded(runtime, requestId)) return false;
    if (registry.size > 0) {
        const record = promptKey ? registry.get(promptKey) : null;
        if (!record) return false;
        const expected = String(record.nonce ?? "");
        if (expected && requestId !== expected) return false;
        publishEnhancementPayload(runtime, info);
        releaseInFlight(runtime, promptKey, "applied");
        return true;
    }
    if (requestId && !enhancementIdentityIssued(runtime, requestId)) return false;
    publishEnhancementPayload(runtime, info);
    return true;
}

// Retire every pending prompt-only submission of one node: an edit, a mode switch, a project
// switch or a workflow reload during `preparing` makes the pending result meaningless. The
// reservation (or the bound records) is released once, each identity is retired so its late
// completion can never publish, and the last valid proposal is kept and made reviewable
// again.
function invalidatePendingEnhancement(node, runtime, reason = "change") {
    if (!runtime) return false;
    const reservation = enhancementReservation(runtime);
    const registry = pendingInFlight(runtime);
    const pendingIds = Array.from(registry.keys());
    const deferred = hasDeferredPromptOnlyAction(runtime);
    if (!reservation && !pendingIds.length && !deferred) return false;

    if (reservation) {
        rememberSupersededEnhancementIdentity(runtime, reservation.nonce);
        releaseEnhancementReservation(runtime, reservation);
    }
    for (const promptId of pendingIds) {
        const record = registry.get(promptId);
        if (record?.nonce) rememberSupersededEnhancementIdentity(runtime, record.nonce);
        registry.delete(promptId);
    }
    clearDeferredPromptOnlyActions(runtime);

    const enhancement = enhancementRuntimeState(runtime);
    enhancement.submission = "";
    enhancement.applied = false;
    enhancement.superseded = false;
    // The last valid proposal survives the invalidation; it is simply reviewable again.
    const proposal = normalizeEnhancementMode(enhancement.mode) === "review_first"
        && Boolean(String(enhancement.identity || ""))
        && (Array.isArray(enhancement.entries) ? enhancement.entries.length : 0) > 0;
    enhancement.status = proposal ? "ready" : "idle";
    enhancement.message = capEnhancementText(
        `${ENHANCEMENT_SUPERSEDED_MESSAGE} (${capEnhancementText(reason, 40)})`,
        ENHANCEMENT_MESSAGE_LIMIT,
    );
    paintEnhancementRegion(node, runtime);
    // Nothing is in flight any more, so a declaration the retired pass had deferred runs.
    flushDeferredEnhancementDeclaration(runtime);
    return true;
}

// Release one in-flight record exactly once (a second event for the same prompt is a
// no-op) and leave the region in a reviewable state. The payload-bearing outcome paints
// nothing extra; every terminal outcome keeps the last valid proposal when there is one.
function releaseInFlight(runtime, promptId, outcome, detail) {
    const registry = pendingInFlight(runtime);
    const key = String(promptId ?? "");
    const record = registry.get(key);
    if (!record) return false;
    registry.delete(key);
    // The submission this record describes is terminal: a response that is still in flight
    // (or a duplicate frame) must not put it back into `preparing`.
    rememberSettledEnhancementIdentity(runtime, record.nonce);
    const enhancement = enhancementRuntimeState(runtime);
    enhancement.submission = "";
    if (outcome === "applied" || outcome === "released") {
        paintEnhancementRegion(null, runtime);
        // A declaration the region deferred while this pass was in flight is released now.
        flushDeferredEnhancementDeclaration(runtime);
        return true;
    }
    const proposal = normalizeEnhancementMode(enhancement.mode) === "review_first"
        && Boolean(String(enhancement.identity || ""))
        && (Array.isArray(enhancement.entries) ? enhancement.entries.length : 0) > 0;
    enhancement.applied = false;
    enhancement.superseded = false;
    if (outcome === "interrupted") {
        enhancement.status = proposal ? "ready" : "idle";
        enhancement.message = proposal
            ? ENHANCEMENT_INTERRUPTED_READY_MESSAGE
            : ENHANCEMENT_PROMPT_ONLY_INTERRUPTED_MESSAGE;
    } else if (outcome === "error") {
        enhancement.status = "error";
        enhancement.message = enhancementExecutionErrorMessage(detail);
    } else {
        // No payload arrived for that prompt. A dropped frame must never leave the region
        // claiming progress; the previous proposal (and its identity) survives.
        enhancement.status = proposal ? "ready" : "error";
        enhancement.message = ENHANCEMENT_PROMPT_ONLY_MISSING_MESSAGE;
    }
    paintEnhancementRegion(null, runtime);
    // The pass is terminal: a declaration it deferred is released exactly here.
    flushDeferredEnhancementDeclaration(runtime);
    return true;
}

// Reconciliation from the host's own history. `/history/{prompt_id}` keeps the executed
// node's `ui` output, so a dropped terminal frame can still publish its payload; when the
// entry carries none, the record is released as failed with the proposal kept.
async function reconcileEnhancementPrompt(node, runtime, promptId) {
    const key = String(promptId ?? "");
    if (!key || !pendingInFlight(runtime).has(key)) return false;
    const history = await enhancementFetchJson(`/history/${encodeURIComponent(key)}`);
    const info = enhancementHistoryPayload(history, key, node?.id);
    if (info && applyEnhancementPayload(runtime, info, key)) return true;
    if (!pendingInFlight(runtime).has(key)) return true;
    releaseInFlight(runtime, key, "failed");
    return true;
}

async function reconcileEnhancementPromptById(promptId) {
    const key = String(promptId ?? "");
    if (!key) return false;
    let released = false;
    for (const { node, runtime } of enhancementRuntimes()) {
        if (!pendingInFlight(runtime).has(key)) continue;
        released = (await reconcileEnhancementPrompt(node, runtime, key)) || released;
    }
    return released;
}

// Every in-flight record of every Extender node, reconciled from history. A reconnect
// never re-submits: it only publishes what the host already executed or releases failed.
async function reconcileAllEnhancementInFlight() {
    const targets = [];
    for (const { node, runtime } of enhancementRuntimes()) {
        for (const promptId of Array.from(pendingInFlight(runtime).keys())) {
            targets.push({ node, runtime, promptId });
        }
    }
    for (const target of targets) {
        await reconcileEnhancementPrompt(target.node, target.runtime, target.promptId);
    }
    return targets.length > 0;
}

// The host's queue `status` sync: a recorded prompt that is pending behind other work is
// `queued`, one that is running is `preparing`, and one that is in neither list is gone -
// reconcile it from history and release it.
async function syncEnhancementInFlightFromQueue() {
    const targets = [];
    for (const { node, runtime } of enhancementRuntimes()) {
        for (const promptId of Array.from(pendingInFlight(runtime).keys())) {
            targets.push({ node, runtime, promptId });
        }
    }
    if (!targets.length) return false;
    const queue = await enhancementFetchJson("/queue");
    if (!queue) return false;
    const running = enhancementQueuePromptIds(queue?.queue_running);
    const pending = enhancementQueuePromptIds(queue?.queue_pending);
    for (const target of targets) {
        if (!pendingInFlight(target.runtime).has(target.promptId)) continue;
        const enhancement = enhancementRuntimeState(target.runtime);
        const status = String(enhancement.status || "");
        if (running.has(target.promptId)) {
            if (status === "queued") {
                enhancement.status = "preparing";
                enhancement.message = "";
                paintEnhancementRegion(null, target.runtime);
            }
        } else if (pending.has(target.promptId)) {
            if (status !== "queued") {
                enhancement.status = "queued";
                enhancement.message = "";
                paintEnhancementRegion(null, target.runtime);
            }
        } else {
            await reconcileEnhancementPrompt(target.node, target.runtime, target.promptId);
        }
    }
    return true;
}

// A deferred action may only be woken onto the graph it was requested from, in the mode
// that still consumes a proposal. Anything else is dropped silently: a late client id must
// never submit a stale click onto an unrelated graph.
function deferredPromptOnlyActionStillValid(node, runtime) {
    if (!node || !runtime || node.__h3Extender !== runtime) return false;
    const graph = app?.graph;
    const nodes = graph?._nodes;
    if (Array.isArray(nodes) && !nodes.includes(node)) return false;
    return normalizeEnhancementMode(enhancementRuntimeState(runtime).mode) === "review_first";
}

// A submission deferred by the client-id gate is retried by the host's next status frame,
// as long as it still belongs to this graph and mode. Expired and stale actions are dropped,
// never submitted.
function wakeDeferredPromptOnlyActions() {
    if (!ENHANCEMENT_DEFERRED_ACTIONS.size) return false;
    if (!enhancementClientId()) return false;
    let woke = false;
    for (const action of Array.from(ENHANCEMENT_DEFERRED_ACTIONS)) {
        ENHANCEMENT_DEFERRED_ACTIONS.delete(action);
        if (action.timer && typeof clearTimeout === "function") clearTimeout(action.timer);
        action.timer = null;
        if (!deferredPromptOnlyActionStillValid(action.node, action.runtime)) continue;
        woke = true;
        scheduleEnhancementReconcile(
            () => submitPromptOnlyAction(action.node, action.runtime, action.kind, action.scope),
        );
    }
    return woke;
}

// Approve and generate: exactly one queued submission carrying the opaque identity.
// The identity is written into the native carrier, the one-shot intent is recorded
// before anything else, and the carrier is cleared in `finally` for every outcome.
async function submitEnhancementApproval(node, runtime) {
    if (!runtime) return false;
    const enhancement = enhancementRuntimeState(runtime);
    if (String(enhancement.status || "") !== "ready") return false;
    // Automatic ignores an approval, so the action refuses exactly like the control.
    if (normalizeEnhancementMode(enhancement.mode) !== "review_first") return false;
    // One submission at a time: a prompt-only refresh in flight (or a click still waiting
    // for the host's client id) owns the node's region.
    if (enhancementPromptOnlyBusy(runtime)) {
        enhancement.message = capEnhancementText(ENHANCEMENT_IN_FLIGHT_MESSAGE, ENHANCEMENT_MESSAGE_LIMIT);
        paintEnhancementRegion(node, runtime);
        return false;
    }
    const identity = String(enhancement.identity || "");
    if (!identity) return false;
    const approvalWidget = runtime.enhancementApprovalWidget || getWidget(node, "enhancement_approval");
    if (!approvalWidget) return false;

    // Set the intent first: afterQueued classifies the job from this flag, so the
    // classification cannot depend on the finally-clear below or on host ordering.
    enhancement.submission = "approve";
    enhancement.status = "generating";
    enhancement.message = "";
    approvalWidget.value = identity;
    paintEnhancementRegion(node, runtime);

    let accepted = false;
    let failure = "";
    try {
        if (typeof app?.queuePrompt !== "function") {
            throw new Error("ComfyUI's queue API is unavailable.");
        }
        const result = await app.queuePrompt(0, 1);
        accepted = result !== false;
        if (!accepted) failure = "Approval was not queued; use Queue to prepare again.";
    } catch (error) {
        accepted = false;
        failure = `Approval could not be queued: ${String(error?.message || error)}`;
    } finally {
        // Cleared immediately after the submission completes, accepted or rejected.
        approvalWidget.value = "";
    }

    if (!accepted) {
        enhancement.submission = "";
        enhancement.status = "ready";
        enhancement.message = capEnhancementText(failure, ENHANCEMENT_MESSAGE_LIMIT);
        // A failed submission that never reached afterQueued restored nothing it prepared:
        // the fresh-epoch roll it made before serialization is rolled back exactly here.
        if (restorePendingSeedAdmission(runtime)) updateHidden(node, runtime);
        paintEnhancementRegion(node, runtime);
        return false;
    }
    paintEnhancementRegion(node, runtime);
    return true;
}

// Resume one interrupted run: the one explicit action carrying the bounded
// `{kind: "resume", snapshot, revision, fingerprint}` shape through the one-shot approval
// widget. It opens no new approval and never sets an approval token.
async function submitEnhancementResume(node, runtime) {
    if (!runtime) return false;
    const enhancement = enhancementRuntimeState(runtime);
    if (fl2vaPlanStateBase(normalizeFl2vaPlanState(enhancement.planState)) !== "interrupted") return false;
    if (enhancementPromptOnlyBusy(runtime)) return false;
    const snapshot = String(enhancement.snapshotId || "");
    if (!snapshot || enhancement.resumeAvailable === false) return false;
    const approvalWidget = runtime.enhancementApprovalWidget || getWidget(node, "enhancement_approval");
    if (!approvalWidget) return false;
    const fingerprint = await enhancementFingerprint(runtime);
    if (!fingerprint) {
        enhancement.message = capEnhancementText(
            "Resume needs a current authored-input fingerprint; reload the page and try again.",
            ENHANCEMENT_MESSAGE_LIMIT,
        );
        paintEnhancementRegion(node, runtime);
        return false;
    }
    const carrier = JSON.stringify({
        kind: "resume",
        snapshot,
        revision: enhancementHeadRevision(runtime),
        fingerprint,
    });
    enhancement.submission = "approve";
    enhancement.status = "generating";
    enhancement.planState = normalizeFl2vaPlanState(
        "resuming",
        normalizeEnhancementMode(enhancement.mode) === "automatic",
    );
    enhancement.message = "";
    approvalWidget.value = carrier;
    paintEnhancementRegion(node, runtime);
    let accepted = false;
    let failure = "";
    try {
        if (typeof app?.queuePrompt !== "function") {
            throw new Error("ComfyUI's queue API is unavailable.");
        }
        const result = await app.queuePrompt(0, 1);
        accepted = result !== false;
        if (!accepted) failure = "Resume was not queued; use Queue to prepare again.";
    } catch (error) {
        accepted = false;
        failure = `Resume could not be queued: ${String(error?.message || error)}`;
    } finally {
        approvalWidget.value = "";
    }
    if (!accepted) {
        enhancement.submission = "";
        enhancement.planState = normalizeFl2vaPlanState(
            "interrupted",
            normalizeEnhancementMode(enhancement.mode) === "automatic",
        );
        enhancement.status = "ready";
        enhancement.message = capEnhancementText(failure, ENHANCEMENT_MESSAGE_LIMIT);
        if (restorePendingSeedAdmission(runtime)) updateHidden(node, runtime);
        paintEnhancementRegion(node, runtime);
        return false;
    }
    paintEnhancementRegion(node, runtime);
    return true;
}

// The API copy one prompt-only pass submits: the frontend's own serialization of the live
// graph, with the action envelope in the Extender's copied inputs and exactly one private
// sink node as the sole target. Neither the graph, the saved `workflow` JSON nor any
// `widgets_values` entry is touched; the copy is the only thing this path writes.
//
// The pinned frontend's `graphToPrompt()` is `async` (app-CfkZixD5.js) and its own Queue
// awaits it. Reading `{workflow, output}` off the returned Promise left both undefined, so
// the action returned before `queuePrompt` and the Manual buttons did nothing in a browser.
// `await` handles the synchronous stub and the real asynchronous method in one code path.
async function promptOnlyApiCopy(node, envelopeText) {
    if (typeof app?.graphToPrompt !== "function") {
        return { error: ENHANCEMENT_SUBMISSION_FAILED_MESSAGE };
    }
    let built = null;
    try {
        built = await app.graphToPrompt();
    } catch (_) {
        // A rejected serializer is a submission failure, never an unhandled rejection.
        return { error: ENHANCEMENT_SUBMISSION_FAILED_MESSAGE };
    }
    const workflow = built?.workflow ?? null;
    const source = built?.output;
    if (!workflow || !source || typeof source !== "object") {
        return { error: ENHANCEMENT_SUBMISSION_FAILED_MESSAGE };
    }
    const key = String(node?.id ?? "");
    if (!key || !source[key]) {
        return { error: "The Extender node is not part of the submitted graph." };
    }
    const output = JSON.parse(JSON.stringify(source));
    output[key].inputs = {
        ...(output[key].inputs || {}),
        enhancement_approval: String(envelopeText),
    };
    output[PROMPT_ONLY_SINK_ID] = {
        class_type: PROMPT_ONLY_SINK_CLASS,
        inputs: { state: [key, PROMPT_ONLY_STATUS_INDEX] },
    };
    return { workflow, output };
}

// The bounded serializer wait is a function so a DOM-less harness can shorten it without
// sleeping, exactly like `enhancementClientIdWaitMs`.
function enhancementSerializerWaitMs() {
    return ENHANCEMENT_SERIALIZER_WAIT_MS;
}

// Wait for the serializer copy, but never longer than the bound. A serializer that never
// settles is abandoned with the bounded failure: the caller's `finally` releases the
// reservation and repaints, and a copy that arrives after the bound is discarded instead of
// being posted late. A rejection is the same bounded failure, never an unhandled rejection.
function awaitBoundedSerializerCopy(promise) {
    return new Promise((resolve) => {
        let done = false;
        let timer = null;
        const settle = (value) => {
            if (done) return;
            done = true;
            if (timer && typeof clearTimeout === "function") clearTimeout(timer);
            resolve(value);
        };
        const wait = Math.max(0, Math.trunc(Number(enhancementSerializerWaitMs()) || 0));
        if (wait > 0 && typeof setTimeout === "function") {
            timer = setTimeout(() => settle({ error: ENHANCEMENT_SERIALIZER_TIMEOUT_MESSAGE }), wait);
        }
        Promise.resolve(promise).then(
            (value) => settle(value && typeof value === "object" ? value : { error: ENHANCEMENT_SUBMISSION_FAILED_MESSAGE }),
            () => settle({ error: ENHANCEMENT_SUBMISSION_FAILED_MESSAGE }),
        );
    });
}

// Submit one Manual prompt-only action immediately, as one `/prompt` call.
//
// The direct api.queuePrompt path is the only call that forwards
// `partial_execution_targets` and posts `client_id: api.clientId` from the caller, and it
// deliberately runs neither the beforeQueued nor the afterQueued drain of app.queuePrompt.
// That is why the carrier lives in the API copy only: a value written for this path into the
// native widget would never be consumed by its own submission and would leak into the next
// ordinary Queue.
//
// The per-node reservation is taken *before* the serializer is awaited: without it a double
// click or an Approve-and-generate during that window could start a second submission. It is
// bound to `{promptId, nonce}` once the POST returns and released exactly once on every
// terminal path here; the bound record is then released by the lifecycle's own paths.
async function submitPromptOnlyAction(node, runtime, kind, scope) {
    if (!node || !runtime) return false;
    const actionKind = String(kind ?? "");
    if (!PROMPT_ONLY_ACTION_KINDS.includes(actionKind)) return false;
    const enhancement = enhancementRuntimeState(runtime);
    // The Manual actions exist only for Review first: in Automatic (or Off) the next Run
    // would ignore the prepared prompts, so the request would be pure spend.
    if (normalizeEnhancementMode(enhancement.mode) !== "review_first") {
        enhancement.message = capEnhancementText(ENHANCEMENT_MANUAL_MODE_MESSAGE, ENHANCEMENT_MESSAGE_LIMIT);
        paintEnhancementRegion(node, runtime);
        return false;
    }
    // One prompt-only pass per node: a second click cannot start a second submission.
    if (enhancementInFlight(runtime) || hasDeferredPromptOnlyAction(runtime)) {
        enhancement.message = capEnhancementText(ENHANCEMENT_IN_FLIGHT_MESSAGE, ENHANCEMENT_MESSAGE_LIMIT);
        paintEnhancementRegion(node, runtime);
        return false;
    }
    // The host delivers this submission's frames only to the client that posted it, so an
    // unknown client id must refuse and wait (bounded) for a later status event instead.
    if (!enhancementClientId()) {
        deferPromptOnlyAction(node, runtime, actionKind, scope);
        enhancement.message = capEnhancementText(ENHANCEMENT_CLIENT_ID_MESSAGE, ENHANCEMENT_MESSAGE_LIMIT);
        paintEnhancementRegion(node, runtime);
        return false;
    }
    const client = app?.api || api || null;
    if (!client || typeof client.queuePrompt !== "function") {
        enhancement.message = capEnhancementText(ENHANCEMENT_SUBMISSION_FAILED_MESSAGE, ENHANCEMENT_MESSAGE_LIMIT);
        paintEnhancementRegion(node, runtime);
        return false;
    }
    // Every submission gets its own one-shot identity; a retry never reuses one.
    const nonce = freshEnhancementNonce();
    // The typed pair is only for FL2VA: a Ref2VA envelope keeps exactly its three members.
    const typedPair = enhancementFl2vaMode(runtime);
    const envelope = actionKind === "prepare"
        ? enhancementPrepareEnvelope(nonce)
        : enhancementRegenerateEnvelope(scope, nonce);
    const reservation = reserveEnhancementSubmission(runtime, {
        nodeId: String(node.id ?? ""),
        nonce,
        kind: actionKind,
        scope: String(envelope.scope ?? PROMPT_ONLY_SCOPE_ALL),
        identityAtStart: String(enhancement.identity || ""),
        promptId: "",
    });
    if (!reservation) {
        enhancement.message = capEnhancementText(ENHANCEMENT_IN_FLIGHT_MESSAGE, ENHANCEMENT_MESSAGE_LIMIT);
        paintEnhancementRegion(node, runtime);
        return false;
    }
    rememberEnhancementIdentity(runtime, nonce);
    // Marked as a prompt-only identity from the moment it is minted, not only once the POST
    // returns: the pass can finish (and its `executed` frame arrive, which runs
    // `node.onExecuted`) before this function resumes, and that completion must not consume
    // an outstanding render admission of an ordinary submission.
    rememberPromptOnlyEnhancementIdentity(runtime, nonce);

    // Everything from the authored-digest wait through the POST is one guarded region: the
    // reservation is released on every exit path — including a throw in the copy assembly
    // (for example a non-JSON-serializable serialized output) and a serializer that never
    // settles — so no failure can leave Prepare, Regenerate and Approve disabled forever.
    let copy = null;
    let submitted = null;
    let failure = "";
    try {
        // The FL2VA pair is resolved here, inside the reserved region: the reservation is
        // already held, so a second click or an Approve during the digest await starts
        // nothing, and a retirement during the await has released it (the stale action then
        // returns without serializing or posting). The revision is read as the action begins
        // and the authored inputs are hashed in the same call, so the pair describes this one
        // submission and a head that moves mid-assembly leaves the carrier behind it.
        if (typedPair) {
            const pair = await enhancementSubmissionPair(runtime);
            if (enhancementReservation(runtime) !== reservation) return false;
            if (!pair) {
                failure = ENHANCEMENT_PAIR_UNAVAILABLE_MESSAGE;
            } else {
                attachEnhancementTypedPair(envelope, pair);
            }
        }
        if (!failure) {
            copy = await awaitBoundedSerializerCopy(
                promptOnlyApiCopy(node, enhancementCarrierText(envelope)),
            );
            // Retired while the host serialized: the user has already changed the inputs, so
            // the stale copy is never posted. The invalidation released this reservation.
            if (enhancementReservation(runtime) !== reservation) return false;
            if (copy.error) {
                failure = String(copy.error);
            } else {
                enhancement.message = "";
                try {
                    submitted = await client.queuePrompt(
                        0,
                        { output: copy.output, workflow: copy.workflow },
                        { partialExecutionTargets: [PROMPT_ONLY_SINK_ID] },
                    );
                } catch (_) {
                    submitted = null;
                }
                // Retired while the POST was in flight: the host may already be executing it,
                // so the returned prompt id is dropped here and its nonce stays retired.
                // Nothing is bound.
                if (enhancementReservation(runtime) !== reservation) return false;
            }
        }
    } catch (_) {
        // A throw outside the serializer's own inner guard is still a bounded submission
        // failure, never a stuck reservation.
        failure = ENHANCEMENT_SUBMISSION_FAILED_MESSAGE;
    } finally {
        // Released exactly once on every exit path of this submission, including the early
        // returns above (whose invalidation already released it, making this a no-op) and the
        // bounded serializer timeout.
        if (enhancementReservation(runtime) === reservation) {
            releaseEnhancementReservation(runtime, reservation);
        }
        // A pass that never bound a prompt id is terminal here: a declaration it deferred is
        // released now (a bound one waits for its own terminal path).
        if (!pendingInFlight(runtime).size) flushDeferredEnhancementDeclaration(runtime);
    }
    if (failure) {
        // Painted after the release above, so the controls are usable again in the same
        // repaint that reports the bounded failure.
        enhancement.message = capEnhancementText(failure, ENHANCEMENT_MESSAGE_LIMIT);
        paintEnhancementRegion(node, runtime);
        return false;
    }
    const promptId = String(submitted?.prompt_id ?? "");
    // The pass can finish before this response reaches the frontend: the host delivers the
    // proposal (or a terminal outcome) for this nonce through `executed`/history while the
    // POST is still in flight. Such a submission is already terminal, so its own tail must
    // not record an in-flight entry or write `preparing` over the delivered proposal — that
    // is what left the Automatic graph stuck with one in-flight record and no Approve. The
    // reservation was released exactly once above; the region is left reviewable.
    if (enhancementIdentitySettled(runtime, nonce)) {
        clearDeferredPromptOnlyActions(runtime);
        paintEnhancementRegion(node, runtime);
        return true;
    }
    if (!promptId) {
        // Nothing was recorded (the host returned no prompt id), so the region keeps the
        // last valid proposal and only reports the bounded refusal. Never retried here.
        enhancement.submission = "";
        enhancement.message = capEnhancementText(
            ENHANCEMENT_SUBMISSION_REJECTED_MESSAGE,
            ENHANCEMENT_MESSAGE_LIMIT,
        );
        paintEnhancementRegion(node, runtime);
        return false;
    }
    // Recorded before any terminal frame can be delivered, keyed by the host's prompt id and
    // carrying the same one-shot nonce the reservation was bound to.
    pendingInFlight(runtime).set(promptId, {
        nodeId: String(node.id ?? ""),
        promptId,
        nonce,
        kind: actionKind,
        scope: String(envelope.scope ?? PROMPT_ONLY_SCOPE_ALL),
        identityAtStart: String(enhancement.identity || ""),
    });
    clearDeferredPromptOnlyActions(runtime);
    // Both action kinds are the same in-flight refresh phase; the request kind travels in
    // the one-shot envelope, never in the status token.
    enhancement.status = "preparing";
    enhancement.message = "";
    paintEnhancementRegion(node, runtime);
    return true;
}

function buildUi(node) {
    if (node.__h3Extender) return node.__h3Extender;

    const jsonWidget = getWidget(node, "clips_json");
    const refsWidget = getWidget(node, "refs_json");
    const generationModeWidget = getWidget(node, "generation_mode");
    const motionContextWidget = getWidget(node, "motion_context");
    const refineEnabledWidget = getWidget(node, "refine_enabled") || { name: "refine_enabled", value: false };
    const refineScaleWidget = getWidget(node, "refine_scale") || { name: "refine_scale", value: 1.5 };
    const refineStepsWidget = getWidget(node, "refine_steps") || { name: "refine_steps", value: 4 };
    const refineDenoiseWidget = getWidget(node, "refine_denoise") || { name: "refine_denoise", value: 0.30 };
    const contextLengthWidget = getWidget(node, "context_length");
    const audioContextLengthWidget = getWidget(node, "audio_context_length");
    // Prompt enhancement: the mode, the shared brief, the system prompt, the linked model
    // indicator, the constant refresh revision, the one-shot approval carrier and the bulk
    // seed toggle are all driven by the timeline region and hidden like clips_json.
    // Their native widgets keep workflow serialization and graph links working.
    const enhancementModeWidget = getWidget(node, "enhancement_mode");
    const sceneBriefWidget = getWidget(node, "scene_brief");
    const enhancementSystemPromptWidget = getWidget(node, "enhancement_system_prompt");
    const enhancementModelWidget = getWidget(node, "enhancement_model");
    const enhancementRefreshWidget = getWidget(node, "enhancement_refresh");
    const enhancementApprovalWidget = getWidget(node, "enhancement_approval");
    const bulkRandomizeSeedsWidget = getWidget(node, "bulk_randomize_seeds");
    // The approval is a one-shot carrier: never inherited from a saved graph, not even
    // one serialized while an interrupted submission was in flight.
    if (enhancementApprovalWidget) enhancementApprovalWidget.value = "";
    if (!jsonWidget || !refsWidget || !generationModeWidget || !motionContextWidget) return null;
    hideNativeWidget(node, jsonWidget);
    hideNativeWidget(node, refsWidget);
    hideNativeWidget(node, generationModeWidget);
    hideNativeWidget(node, motionContextWidget);
    if (getWidget(node, "refine_enabled")) hideNativeWidget(node, refineEnabledWidget);
    if (getWidget(node, "refine_scale")) hideNativeWidget(node, refineScaleWidget);
    if (getWidget(node, "refine_steps")) hideNativeWidget(node, refineStepsWidget);
    if (getWidget(node, "refine_denoise")) hideNativeWidget(node, refineDenoiseWidget);
    if (getWidget(node, "enhancement_mode")) hideNativeWidget(node, enhancementModeWidget);
    if (getWidget(node, "scene_brief")) hideNativeWidget(node, sceneBriefWidget);
    if (getWidget(node, "enhancement_approval")) hideNativeWidget(node, enhancementApprovalWidget);
    if (getWidget(node, "enhancement_system_prompt")) hideNativeWidget(node, enhancementSystemPromptWidget);
    if (getWidget(node, "enhancement_model")) hideNativeWidget(node, enhancementModelWidget);
    // The refresh revision stays a native, hidden, constant base-fingerprint input: no
    // control increments it any more, so legacy proposals keep matching after the upgrade.
    if (getWidget(node, "enhancement_refresh")) hideNativeWidget(node, enhancementRefreshWidget);
    if (getWidget(node, "bulk_randomize_seeds")) hideNativeWidget(node, bulkRandomizeSeedsWidget);

    const state = parseState(jsonWidget.value);
    state.refine_enabled = boolValue(refineEnabledWidget.value, false);
    // Initial node construction can happen before a saved workflow has been
    // configured. This state is display-only until loadedGraphNode hydrates it
    // from the native serialized widgets.
    const persistedMode = persistentGenerationMode(node, jsonWidget.value);
    generationModeWidget.value = persistedMode;
    const persistedMotion = persistentMotionContext(node, jsonWidget.value);
    motionContextWidget.value = persistedMotion;
    state.motion_context = persistedMotion;
    activateModeState(state, persistedMode);
    const refsState = parseRefsState(refsWidget.value);

    const root = document.createElement("div");
    root.dataset.h3ExtenderRoot = "1";
    root.style.width = "100%";
    root.style.minWidth = "0";
    const initialUiMinHeight = uiMinHeightForState(state);
    root.style.height = `${initialUiMinHeight}px`;
    root.style.minHeight = `${initialUiMinHeight}px`;
    // Official DOMWidgetImpl.computeLayoutSize() reads this CSS variable as a
    // fallback to getMinHeight. Keeping both makes the intrinsic contract clear
    // to current and slightly older Nodes 2.0 frontends.
    root.style.setProperty("--comfy-widget-min-height", `${nodes2MinHeightForState(state)}px`);
    root.style.boxSizing = "border-box";
    root.style.display = "flex";
    root.style.flexDirection = "column";
    root.style.padding = "5px 0 0";
    root.style.overflow = "hidden";

    const toolbar = document.createElement("div");
    toolbar.style.display = "flex";
    toolbar.style.minWidth = "0";
    toolbar.style.gap = "7px";
    toolbar.style.alignItems = "center";
    toolbar.style.marginBottom = "7px";

    const modeButton = document.createElement("button");
    modeButton.title = "Switch between Ref2VA + Motion Context and independent FL2VA plans";
    modeButton.addEventListener("click", async (e) => {
        e.preventDefault();
        if (projectBusy(runtime)) return;
        const current = runtime.state.generation_mode === "fl2va" ? "fl2va" : "ref2va";
        const next = current === "fl2va" ? "ref2va" : "fl2va";
        const sourceActive = Boolean(runtime.continueVideoSocketConnected || activeContinueVideoDescriptor(runtime));

        if (sourceActive) {
            try {
                await invalidateContinueVideoModeCaches(
                    node,
                    runtime,
                    next,
                    runtime.state?.motion_context !== false,
                );
            } catch (error) {
                runtime.statusText = "Clip 0 mode switch failed";
                render(node, runtime);
                alert(String(error?.message || error));
                return;
            }
            // Clip 0 is kept, but every generated clip/cache in every mode is
            // invalid after changing generation semantics.
            invalidateAllGeneratedStateForContinueModeSwitch(runtime);
            activateModeState(runtime.state, next);
            for (const clip of runtime.state.clips || []) clip.validated = false;
        } else {
            // Historical behavior without Clip 0: REF2VA and FL2VA own separate
            // timelines and can restore their independent validation/cache state.
            snapshotModeValidation(runtime);
            activateModeState(runtime.state, next);
            if (!restoreModeValidation(runtime)) {
                for (const clip of runtime.state.clips) clip.validated = false;
            }
            runtime.cachedClipIds = new Set();
            runtime.validatedClipIds = new Set();
            runtime.computedIndices = new Set();
            runtime.computedClipIds = new Set();
            runtime.checkpointActive = false;
            runtime.checkpointInterrupted = false;
            runtime.checkpointSnapshotCount = 0;
            runtime.cachedCount = 0;
            runtime.validatedCount = 0;
            runtime.cacheStateRestored = false;
        }

        generationModeWidget.value = next;
        runtime.statusText = sourceActive
            ? "Clip 0 kept • mode changed • all generated clips invalidated"
            : runtime.statusText;
        updateHidden(node, runtime);
        captureNativeWorkflowState(node, runtime);
        // REF2VA and FL2VA show separate timelines: open the other one at clip 1.
        runtime.resetStripScroll = true;
        render(node, runtime);
        restoreCacheState(node, runtime);
        requestAnimationFrame(() => syncDomHeight(node, runtime, true));
    });

    const motionButton = document.createElement("button");
    motionButton.title = "Toggle Ref2VA Motion Context";
    motionButton.addEventListener("click", async (e) => {
        e.preventDefault();
        if (projectBusy(runtime) || runtime.state?.generation_mode === "fl2va") return;

        const nextMotionContext = runtime.state?.motion_context === false;
        const sourceActive = Boolean(runtime.continueVideoSocketConnected || activeContinueVideoDescriptor(runtime));
        let bootstrap = null;

        if (sourceActive) {
            try {
                await invalidateContinueVideoModeCaches(
                    node,
                    runtime,
                    "ref2va",
                    nextMotionContext,
                );
            } catch (error) {
                runtime.statusText = "Clip 0 Motion mode switch failed";
                render(node, runtime);
                alert(String(error?.message || error));
                return;
            }
            invalidateAllGeneratedStateForContinueModeSwitch(runtime);
            runtime.state.motion_context = nextMotionContext;
            for (const clip of runtime.state.clips || []) clip.validated = false;
        } else {
            snapshotModeValidation(runtime);
            const targetKey = validationStateKey("ref2va", nextMotionContext);
            const hasTargetSnapshot = runtime?.modeValidationState?.[targetKey] instanceof Map;
            bootstrap = await bootstrapRef2vaMotionToggleCache(node, runtime, nextMotionContext);
            if (bootstrap?.bootstrapped && !hasTargetSnapshot) {
                seedModeValidationFromCurrent(runtime, "ref2va", nextMotionContext);
            }

            runtime.state.motion_context = nextMotionContext;
            // Motion ON and OFF keep separate physical caches, but the first
            // switch without Clip 0 may inherit the existing rendered timeline.
            if (!restoreModeValidation(runtime)) {
                for (const clip of runtime.state.clips) clip.validated = false;
            }
            runtime.cachedClipIds = new Set();
            runtime.validatedClipIds = new Set();
            runtime.computedIndices = new Set();
            runtime.computedClipIds = new Set();
            runtime.checkpointActive = false;
            runtime.checkpointInterrupted = false;
            runtime.checkpointSnapshotCount = 0;
            runtime.cachedCount = 0;
            runtime.validatedCount = validatedPrefixFromState(runtime.state);
            runtime.cacheStateRestored = false;
        }

        motionContextWidget.value = runtime.state.motion_context !== false;
        if (sourceActive) {
            runtime.statusText = "Clip 0 kept • Motion mode changed • all generated clips invalidated";
        } else if (bootstrap?.error) {
            runtime.statusText = `Motion toggle cache bootstrap failed: ${bootstrap.error}`;
        }
        updateHidden(node, runtime);
        captureNativeWorkflowState(node, runtime);
        render(node, runtime);
        restoreCacheState(node, runtime);
        requestAnimationFrame(() => syncDomHeight(node, runtime, true));
    });

    const invalidateRefineUi = (message) => {
        for (const clip of runtime?.state?.clips || []) clip.validated = false;
        for (const list of Object.values(runtime?.state?.mode_clips || {})) {
            if (Array.isArray(list)) for (const clip of list) clip.validated = false;
        }
        if (runtime) {
            runtime.modeValidationState = {};
            runtime.cachedClipIds = new Set();
            runtime.validatedClipIds = new Set();
            runtime.computedIndices = new Set();
            runtime.computedClipIds = new Set();
            runtime.cachedCount = 0;
            runtime.validatedCount = 0;
            runtime.cacheStateRestored = false;
            runtime.statusText = message || "Refine settings changed • generated clips invalidated";
            updateHidden(node, runtime);
            render(node, runtime);
            requestAnimationFrame(() => syncDomHeight(node, runtime, true));
        }
    };

    const refineButton = document.createElement("button");
    refineButton.title = "Toggle direct latent upscale + H3 refine generation";
    refineButton.style.fontWeight = "700";
    refineButton.addEventListener("click", (e) => {
        e.preventDefault();
        if (projectBusy(runtime)) return;
        const next = !boolValue(refineEnabledWidget.value, false);
        if (next && (runtime.continueVideoSocketConnected || activeContinueVideoDescriptor(runtime))) {
            alert("Latent Refine 3.0 is not yet available with Clip 0 / continue_existing_video.");
            return;
        }
        refineEnabledWidget.value = next;
        runtime.state.refine_enabled = next;
        invalidateRefineUi(next ? "Latent Refine ON • generated clips invalidated" : "Latent Refine OFF • generated clips invalidated");
    });

    const initialRefineSettingsOpen = refineSettingsOpenFromNode(node);
    const refinePanel = document.createElement("details");
    refinePanel.open = initialRefineSettingsOpen;
    refinePanel.style.margin = "0 0 7px";
    refinePanel.style.padding = "7px 9px";
    refinePanel.style.border = "1px solid rgba(191,166,255,.58)";
    refinePanel.style.borderRadius = "8px";
    refinePanel.style.background = "rgba(78,57,128,.22)";
    refinePanel.style.boxShadow = "0 0 0 1px rgba(120,88,185,.10) inset";
    const refineSummary = document.createElement("summary");
    refineSummary.textContent = "⚙  REFINE SETTINGS";
    refineSummary.title = "Scale factor, refine steps and refine denoise";
    refineSummary.style.cursor = "pointer";
    refineSummary.style.fontSize = "12px";
    refineSummary.style.fontWeight = "750";
    refineSummary.style.letterSpacing = ".035em";
    refineSummary.style.padding = "2px 1px";
    refineSummary.style.userSelect = "none";
    const refineControls = document.createElement("div");
    refineControls.style.display = "flex";
    refineControls.style.flexWrap = "wrap";
    refineControls.style.alignItems = "center";
    refineControls.style.gap = "10px 14px";
    refineControls.style.padding = "9px 1px 2px";
    const makeRefineNumber = (labelText, widget, min, max, step) => {
        const label = document.createElement("label");
        label.style.fontSize = "11px";
        label.style.fontWeight = "600";
        label.style.display = "flex";
        label.style.alignItems = "center";
        label.style.gap = "6px";
        label.textContent = labelText;
        const input = document.createElement("input");
        input.type = "number";
        input.min = String(min);
        input.max = String(max);
        input.step = String(step);
        input.value = String(widget.value);
        input.style.width = "72px";
        input.style.height = "24px";
        input.style.boxSizing = "border-box";
        input.style.padding = "2px 5px";
        input.style.border = "1px solid rgba(255,255,255,.20)";
        input.style.borderRadius = "5px";
        input.style.background = "rgba(10,10,10,.50)";
        input.addEventListener("change", () => {
            let value = Number(input.value);
            if (!Number.isFinite(value)) value = Number(widget.value);
            value = Math.max(Number(min), Math.min(Number(max), value));
            if (widget === refineStepsWidget) value = Math.round(value);
            widget.value = value;
            input.value = String(value);
            if (boolValue(refineEnabledWidget.value, false)) invalidateRefineUi();
        });
        label.append(input);
        refineControls.append(label);
        return input;
    };
    const refineScaleInput = makeRefineNumber("Scale", refineScaleWidget, 1.0, 2.0, 0.05);
    const refineStepsInput = makeRefineNumber("Steps", refineStepsWidget, 1, 100, 1);
    const refineDenoiseInput = makeRefineNumber("Denoise", refineDenoiseWidget, 0.01, 1.0, 0.01);
    const refineTargetLabel = document.createElement("span");
    refineTargetLabel.style.fontSize = "11px";
    refineTargetLabel.style.fontWeight = "650";
    refineTargetLabel.style.opacity = ".88";
    refineTargetLabel.style.whiteSpace = "nowrap";
    refineTargetLabel.textContent = "Final video: —";
    refineControls.append(refineTargetLabel);
    refinePanel.append(refineSummary, refineControls);
    refinePanel.addEventListener("toggle", () => {
        if (!runtime || runtime.hydrating || isH3GraphConfiguring()) return;
        persistRefineSettingsOpen(node, runtime, refinePanel.open);
        requestAnimationFrame(() => syncDomHeight(node, runtime, true));
    });

    // --- General settings row ----------------------------------------------
    // The shared scene brief and the workflow-scoped bulk seed toggle live in the
    // general area above the card row: they are not Prompt Enhancement inputs, they are
    // the timeline's own general controls (spec AC4 / AC5).
    const generalSettings = document.createElement("div");
    generalSettings.dataset.h3GeneralSettings = "1";
    generalSettings.style.display = "flex";
    generalSettings.style.flexDirection = "column";
    generalSettings.style.gap = "5px";
    generalSettings.style.margin = "0 0 7px";
    generalSettings.style.padding = "6px 9px";
    generalSettings.style.border = "1px solid rgba(255,255,255,.14)";
    generalSettings.style.borderRadius = "8px";
    generalSettings.style.background = "rgba(255,255,255,.035)";

    const generalBriefLabel = document.createElement("div");
    generalBriefLabel.textContent = "SCENE BRIEF — shared by every clip";
    generalBriefLabel.style.fontSize = "9px";
    generalBriefLabel.style.fontWeight = "700";
    generalBriefLabel.style.letterSpacing = ".03em";
    generalBriefLabel.style.opacity = ".7";

    const enhancementBrief = document.createElement("textarea");
    enhancementBrief.dataset.aiNav = "extender.general.user-prompt";
    enhancementBrief.placeholder = "One scene brief shared by every clip";
    enhancementBrief.title = "Scene brief shared by every clip (used when prompt enhancement is enabled)";
    enhancementBrief.rows = 3;
    enhancementBrief.value = String(sceneBriefWidget?.value ?? "");
    enhancementBrief.style.width = "100%";
    enhancementBrief.style.minHeight = "48px";
    enhancementBrief.style.boxSizing = "border-box";
    enhancementBrief.style.resize = "vertical";
    enhancementBrief.style.background = "rgba(0,0,0,.27)";
    enhancementBrief.style.color = "inherit";
    enhancementBrief.style.border = "1px solid rgba(255,255,255,.15)";
    enhancementBrief.style.borderRadius = "5px";
    enhancementBrief.style.padding = "5px 6px";
    enhancementBrief.style.fontSize = "11px";
    enhancementBrief.addEventListener("input", () => {
        if (!sceneBriefWidget) return;
        if (enhancementBrief.value === sceneBriefWidget.value) return;
        sceneBriefWidget.value = enhancementBrief.value;
        updateHidden(node, runtime);
        // Keep focus while typing; no DOM rebuild here. The card review labels are
        // repainted by markEnhancementChanged without rebuilding the cards.
        markEnhancementChanged(runtime, "brief");
    });

    // The bulk seed override. Its value is the native `bulk_randomize_seeds` widget, so
    // the toggle survives a workflow/project reload; the per-clip policies are never
    // modified, so Off needs no restore store.
    const bulkSeedRow = document.createElement("label");
    bulkSeedRow.style.display = "flex";
    bulkSeedRow.style.alignItems = "center";
    bulkSeedRow.style.gap = "6px";
    bulkSeedRow.style.fontSize = "11px";
    bulkSeedRow.style.fontWeight = "600";
    bulkSeedRow.style.cursor = "pointer";
    const bulkSeedToggle = document.createElement("input");
    bulkSeedToggle.type = "checkbox";
    bulkSeedToggle.dataset.aiNav = "extender.general.randomize-clip-seeds";
    bulkSeedToggle.checked = boolValue(bulkRandomizeSeedsWidget?.value, false);
    bulkSeedToggle.title = "On: every non-validated clip gets a fresh seed for the next real render, whatever its per-clip policy. Off: each clip's own after: policy runs.";
    bulkSeedToggle.addEventListener("change", () => {
        const next = Boolean(bulkSeedToggle.checked);
        if (enhancementBulkSeedsDisabled(node, runtime)) {
            // Off the supported path the toggle is inert; its stored value is kept.
            bulkSeedToggle.checked = Boolean(runtime.bulkRandomizeSeeds);
            return;
        }
        runtime.bulkRandomizeSeeds = next;
        if (bulkRandomizeSeedsWidget) bulkRandomizeSeedsWidget.value = next;
        captureNativeWorkflowState(node, runtime);
        paintEnhancementRegion(node, runtime);
    });
    const bulkSeedText = document.createElement("span");
    bulkSeedText.textContent = "Randomize clip seeds";
    const bulkSeedGuidance = document.createElement("div");
    bulkSeedGuidance.style.display = "none";
    bulkSeedGuidance.style.fontSize = "10px";
    bulkSeedGuidance.style.lineHeight = "1.35";
    bulkSeedGuidance.style.color = "rgba(255,196,140,.95)";
    bulkSeedRow.append(bulkSeedToggle, bulkSeedText);
    generalSettings.append(generalBriefLabel, enhancementBrief, bulkSeedRow, bulkSeedGuidance);

    // --- Prompt enhancement region (AC5) -----------------------------------
    // One compact strip between the general row and the refine panel. The body is in flow
    // (`position: static`, capped by its own max-height and scroll), so opening the strip
    // grows the node body height instead of drawing over the reference strip and the card
    // row below.
    const enhancementPanel = document.createElement("details");
    enhancementPanel.dataset.aiNav = "extender.prompt-enhancement.panel";
    setEnhancementAttribute(enhancementPanel, "role", "group");
    enhancementPanel.open = false;
    enhancementPanel.style.position = "relative";
    enhancementPanel.style.zIndex = "6";
    enhancementPanel.style.margin = "0 0 7px";
    enhancementPanel.style.padding = "3px 9px";
    enhancementPanel.style.border = "1px solid rgba(126,196,255,.45)";
    enhancementPanel.style.borderRadius = "8px";
    enhancementPanel.style.background = "rgba(38,74,110,.20)";

    const enhancementSummary = document.createElement("summary");
    enhancementSummary.style.display = "flex";
    enhancementSummary.style.alignItems = "center";
    enhancementSummary.style.gap = "8px";
    enhancementSummary.style.cursor = "pointer";
    enhancementSummary.style.padding = "1px 0";
    enhancementSummary.style.userSelect = "none";
    const enhancementSummaryLabel = document.createElement("span");
    enhancementSummaryLabel.textContent = "✦ PROMPT ENHANCEMENT";
    enhancementSummaryLabel.style.fontSize = "11px";
    enhancementSummaryLabel.style.fontWeight = "750";
    enhancementSummaryLabel.style.letterSpacing = ".035em";
    enhancementSummaryLabel.style.whiteSpace = "nowrap";
    // Polite lifecycle status: announced without stealing focus.
    const enhancementStatusSpan = document.createElement("span");
    enhancementStatusSpan.dataset.aiNav = "extender.prompt-enhancement.status";
    setEnhancementAttribute(enhancementStatusSpan, "role", "status");
    setEnhancementAttribute(enhancementStatusSpan, "aria-live", "polite");
    enhancementStatusSpan.style.fontSize = "10px";
    enhancementStatusSpan.style.opacity = ".78";
    enhancementStatusSpan.style.marginLeft = "auto";
    enhancementStatusSpan.style.overflow = "hidden";
    enhancementStatusSpan.style.textOverflow = "ellipsis";
    enhancementStatusSpan.style.whiteSpace = "nowrap";
    enhancementSummary.append(enhancementSummaryLabel, enhancementStatusSpan);

    // The body is in flow: it participates in the node's own layout instead of drawing over
    // the reference strip and the card row below. Expanding it changes the node body height;
    // it never covers, hides or disables another region's controls.
    const enhancementBody = document.createElement("div");
    enhancementBody.style.position = "static";
    enhancementBody.style.zIndex = "auto";
    enhancementBody.style.marginTop = "4px";
    enhancementBody.style.padding = "9px";
    enhancementBody.style.display = "flex";
    enhancementBody.style.flexDirection = "column";
    enhancementBody.style.gap = "7px";
    enhancementBody.style.maxHeight = "330px";
    enhancementBody.style.overflowY = "auto";
    enhancementBody.style.background = "#1c1c1c";
    enhancementBody.style.border = "1px solid rgba(126,196,255,.45)";
    enhancementBody.style.borderRadius = "8px";

    const enhancementDisclosure = document.createElement("div");
    enhancementDisclosure.textContent = ENHANCEMENT_DISCLOSURE;
    enhancementDisclosure.style.fontSize = "10px";
    enhancementDisclosure.style.lineHeight = "1.35";
    enhancementDisclosure.style.opacity = ".82";

    const enhancementModeRow = document.createElement("label");
    enhancementModeRow.style.display = "flex";
    enhancementModeRow.style.alignItems = "center";
    enhancementModeRow.style.gap = "7px";
    enhancementModeRow.style.fontSize = "11px";
    enhancementModeRow.style.fontWeight = "650";
    const enhancementModeLabel = document.createElement("span");
    enhancementModeLabel.textContent = "Mode";
    const enhancementModeSelect = document.createElement("select");
    enhancementModeSelect.dataset.aiNav = "extender.prompt-enhancement.mode";
    enhancementModeSelect.title = "Off keeps the original path; Automatic prepares and renders in one Queue; Review first prepares prompts for approval";
    enhancementModeSelect.style.minWidth = "128px";
    enhancementModeSelect.style.background = "rgba(0,0,0,.28)";
    enhancementModeSelect.style.color = "inherit";
    enhancementModeSelect.style.border = "1px solid rgba(255,255,255,.18)";
    enhancementModeSelect.style.borderRadius = "5px";
    enhancementModeSelect.style.padding = "2px 4px";
    for (const [value, label] of ENHANCEMENT_MODE_LABELS) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = label;
        enhancementModeSelect.append(option);
    }
    enhancementModeSelect.value = normalizeEnhancementMode(enhancementModeWidget?.value);
    enhancementModeSelect.addEventListener("change", () => {
        setEnhancementMode(node, runtime, enhancementModeSelect.value);
    });
    enhancementModeRow.append(enhancementModeLabel, enhancementModeSelect);

    // System prompt: the value comes from the linked enhancement_system_prompt input in
    // the normal Prompt Library wiring. Linked => read-only mirror; unlinked => editable
    // and synced into the native widget exactly like the brief.
    const enhancementSystemPromptLabel = document.createElement("div");
    enhancementSystemPromptLabel.textContent = "System prompt";
    enhancementSystemPromptLabel.style.fontSize = "10px";
    enhancementSystemPromptLabel.style.fontWeight = "650";
    enhancementSystemPromptLabel.style.opacity = ".82";
    const enhancementSystemPrompt = document.createElement("textarea");
    enhancementSystemPrompt.dataset.aiNav = "extender.prompt-enhancement.system-prompt";
    enhancementSystemPrompt.rows = 3;
    enhancementSystemPrompt.value = String(enhancementSystemPromptWidget?.value ?? "");
    enhancementSystemPrompt.style.width = "100%";
    enhancementSystemPrompt.style.minHeight = "44px";
    enhancementSystemPrompt.style.boxSizing = "border-box";
    enhancementSystemPrompt.style.resize = "vertical";
    enhancementSystemPrompt.style.background = "rgba(0,0,0,.27)";
    enhancementSystemPrompt.style.color = "inherit";
    enhancementSystemPrompt.style.border = "1px solid rgba(255,255,255,.15)";
    enhancementSystemPrompt.style.borderRadius = "5px";
    enhancementSystemPrompt.style.padding = "5px 6px";
    enhancementSystemPrompt.style.fontSize = "11px";
    enhancementSystemPrompt.addEventListener("input", () => {
        // A linked enhancement text input is never written by the UI.
        if (runtime?.enhancementSystemPromptLinked) return;
        if (!enhancementSystemPromptWidget) return;
        if (enhancementSystemPrompt.value === enhancementSystemPromptWidget.value) return;
        enhancementSystemPromptWidget.value = enhancementSystemPrompt.value;
        updateHidden(node, runtime);
        markEnhancementChanged(runtime, "system prompt");
    });

    // The model is a linked-only indicator: the picker node keeps its own selection UI,
    // there is no free-text model editor and `base_url` is never used.
    const enhancementModelRow = document.createElement("label");
    enhancementModelRow.style.display = "flex";
    enhancementModelRow.style.alignItems = "center";
    enhancementModelRow.style.gap = "7px";
    enhancementModelRow.style.fontSize = "11px";
    enhancementModelRow.style.fontWeight = "650";
    const enhancementModelLabel = document.createElement("span");
    enhancementModelLabel.textContent = "Model";
    const enhancementModelIndicator = document.createElement("span");
    enhancementModelIndicator.style.fontSize = "11px";
    enhancementModelIndicator.style.fontWeight = "500";
    enhancementModelIndicator.style.opacity = ".9";
    enhancementModelIndicator.style.overflowWrap = "anywhere";
    const initialModelState = enhancementModelIndicatorState(node);
    enhancementModelIndicator.textContent = initialModelState.text;
    enhancementModelIndicator.dataset.h3EnhancementModel = initialModelState.state;
    enhancementModelIndicator.title = initialModelState.title;
    enhancementModelRow.append(enhancementModelLabel, enhancementModelIndicator);

    // Mode guidance: name the supported path before Run when the local state already
    // contradicts it. It never disables the request actions (the server still decides).
    const enhancementGuidance = document.createElement("div");
    enhancementGuidance.dataset.h3EnhancementGuidance = "1";
    enhancementGuidance.style.display = "none";
    enhancementGuidance.style.fontSize = "10px";
    enhancementGuidance.style.lineHeight = "1.35";
    enhancementGuidance.style.color = "rgba(255,196,140,.95)";

    const enhancementButtons = document.createElement("div");
    enhancementButtons.style.display = "flex";
    enhancementButtons.style.flexWrap = "wrap";
    enhancementButtons.style.alignItems = "center";
    enhancementButtons.style.gap = "7px";
    // The action row is not a manifest control; this wrapper deliberately keeps no id.

    const enhancementPrepareButton = document.createElement("button");
    enhancementPrepareButton.type = "button";
    enhancementPrepareButton.textContent = "Prepare prompts";
    enhancementPrepareButton.dataset.aiNav = "extender.prompt-enhancement.prepare";
    enhancementPrepareButton.disabled = true;
    enhancementPrepareButton.addEventListener("click", (event) => {
        event.preventDefault();
        if (enhancementPrepareButton.disabled) return;
        void submitPromptOnlyAction(node, runtime, "prepare", PROMPT_ONLY_SCOPE_ALL);
    });

    const enhancementRegenerateAllButton = document.createElement("button");
    enhancementRegenerateAllButton.type = "button";
    enhancementRegenerateAllButton.textContent = "Regenerate all";
    enhancementRegenerateAllButton.dataset.aiNav = "extender.prompt-enhancement.regenerate-all";
    enhancementRegenerateAllButton.disabled = true;
    enhancementRegenerateAllButton.addEventListener("click", (event) => {
        event.preventDefault();
        if (enhancementRegenerateAllButton.disabled) return;
        void submitPromptOnlyAction(node, runtime, "regenerate", PROMPT_ONLY_SCOPE_ALL);
    });

    const enhancementApproveButton = document.createElement("button");
    enhancementApproveButton.type = "button";
    enhancementApproveButton.textContent = "Approve and generate";
    enhancementApproveButton.dataset.aiNav = "extender.prompt-enhancement.approve";
    enhancementApproveButton.disabled = true;
    enhancementApproveButton.addEventListener("click", (event) => {
        event.preventDefault();
        if (enhancementApproveButton.disabled) return;
        void submitEnhancementApproval(node, runtime);
    });

    // Resume: visible only for an interrupted plan with a recoverable snapshot. It is one
    // explicit action carrying the bounded `{kind: "resume", snapshot, revision,
    // fingerprint}` carrier; it never sets an approval token.
    const enhancementResumeButton = document.createElement("button");
    enhancementResumeButton.type = "button";
    enhancementResumeButton.textContent = "Resume";
    enhancementResumeButton.dataset.aiNav = "extender.prompt-enhancement.resume";
    enhancementResumeButton.style.display = "none";
    enhancementResumeButton.disabled = true;
    enhancementResumeButton.addEventListener("click", (event) => {
        event.preventDefault();
        if (enhancementResumeButton.disabled) return;
        void submitEnhancementResume(node, runtime);
    });

    enhancementButtons.append(
        enhancementPrepareButton,
        enhancementRegenerateAllButton,
        enhancementApproveButton,
        enhancementResumeButton,
    );

    // A previous proposal stays visible, labelled and never approvable.
    const enhancementPreviousBanner = document.createElement("div");
    enhancementPreviousBanner.dataset.aiNav = "extender.prompt-enhancement.previous-banner";
    setEnhancementAttribute(enhancementPreviousBanner, "role", "status");
    enhancementPreviousBanner.style.display = "none";
    enhancementPreviousBanner.style.fontSize = "10px";
    enhancementPreviousBanner.style.lineHeight = "1.35";
    enhancementPreviousBanner.style.color = "rgba(255,196,140,.95)";
    enhancementPreviousBanner.style.fontWeight = "650";

    const enhancementNotice = document.createElement("div");
    enhancementNotice.style.display = "none";
    enhancementNotice.style.fontSize = "10px";
    enhancementNotice.style.lineHeight = "1.35";
    enhancementNotice.style.color = "rgba(255,196,140,.95)";
    // The lifecycle label lives in the summary; this bounded notice is announced
    // politely too, so a rejected submission is never silent for a screen reader.
    setEnhancementAttribute(enhancementNotice, "aria-live", "polite");

    enhancementBody.append(
        enhancementDisclosure,
        enhancementModeRow,
        enhancementSystemPromptLabel,
        enhancementSystemPrompt,
        enhancementModelRow,
        enhancementGuidance,
        enhancementPreviousBanner,
        enhancementNotice,
        enhancementButtons,
    );
    enhancementPanel.append(enhancementSummary, enhancementBody);
    setEnhancementAttribute(enhancementPanel, "aria-expanded", "false");
    enhancementPanel.addEventListener("toggle", () => {
        setEnhancementAttribute(enhancementPanel, "aria-expanded", String(Boolean(enhancementPanel.open)));
    });

    const add = document.createElement("button");
    add.textContent = "+ Add Clip";
    add.addEventListener("click", (e) => {
        e.preventDefault();
        runtime.state.clips.push(newClip(runtime.state.clips.length));
        updateHidden(node, runtime);
        render(node, runtime);
        requestAnimationFrame(() => {
            navigateCards(runtime, cards.scrollWidth);
        });
    });

    const remove = document.createElement("button");
    remove.textContent = "− Remove Last";
    remove.addEventListener("click", (e) => {
        e.preventDefault();
        if (runtime.state.clips.length <= 1) return;
        runtime.state.clips.pop();
        updateHidden(node, runtime);
        render(node, runtime);
    });

    const newProjectButton = document.createElement("button");
    newProjectButton.textContent = "New Project";
    newProjectButton.title = "Clear all current Extender project data/cache and start with one empty clip; global settings are preserved";
    newProjectButton.addEventListener("click", (e) => {
        e.preventDefault();
        newProject(node, runtime);
    });

    const saveProjectButton = document.createElement("button");
    saveProjectButton.textContent = "Save Project";
    saveProjectButton.title = "Save settings + disk cache as a portable .ext project";
    saveProjectButton.addEventListener("click", (e) => {
        e.preventDefault();
        saveProject(node, runtime);
    });

    const loadProjectButton = document.createElement("button");
    loadProjectButton.textContent = "Load Project";
    loadProjectButton.title = "Load a .ext project into this Extender node";

    const projectFileInput = document.createElement("input");
    projectFileInput.type = "file";
    projectFileInput.accept = ".ext,application/zip,application/octet-stream";
    projectFileInput.style.display = "none";
    projectFileInput.addEventListener("change", async () => {
        const file = projectFileInput.files?.[0];
        projectFileInput.value = "";
        if (file) await loadProjectFile(node, runtime, file);
    });
    loadProjectButton.addEventListener("click", (e) => {
        e.preventDefault();
        if (projectBusy(runtime)) {
            alert("Wait for the current clip generation to finish before loading a project.");
            return;
        }
        projectFileInput.click();
    });

    const interruptButton = document.createElement("button");
    interruptButton.type = "button";
    interruptButton.textContent = "Interrupt";
    interruptButton.title = "Finish the current Full Batch clip, save a resumable checkpoint, then decode the partial preview";
    interruptButton.style.display = "none";
    interruptButton.addEventListener("click", (e) => {
        e.preventDefault();
        requestFullBatchInterrupt(node, runtime);
    });

    const counter = document.createElement("span");
    counter.style.fontSize = "11px";
    counter.style.opacity = ".8";

    const status = document.createElement("span");
    status.style.fontSize = "11px";
    status.style.opacity = ".72";
    status.style.marginLeft = "auto";
    status.style.whiteSpace = "nowrap";
    status.style.overflow = "hidden";
    status.style.textOverflow = "ellipsis";
    status.style.maxWidth = "55%";

    toolbar.append(
        modeButton, motionButton, refineButton, add, remove, newProjectButton,
        saveProjectButton, loadProjectButton, interruptButton, counter, status,
        projectFileInput,
    );

    const refFileInput = document.createElement("input");
    refFileInput.type = "file";
    refFileInput.accept = "image/*,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff";
    refFileInput.style.display = "none";

    const frameFileInput = document.createElement("input");
    frameFileInput.type = "file";
    frameFileInput.accept = "image/*,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff";
    frameFileInput.style.display = "none";

    const refsSection = document.createElement("div");
    refsSection.style.height = `${REF_SECTION_HEIGHT}px`;
    refsSection.style.minWidth = "0";
    refsSection.style.flex = `0 0 ${REF_SECTION_HEIGHT}px`;
    refsSection.style.boxSizing = "border-box";
    refsSection.style.marginBottom = "7px";

    const refsHeader = document.createElement("div");
    refsHeader.textContent = "REFERENCE IMAGES — double-click a thumbnail to edit";
    refsHeader.style.fontSize = "10px";
    refsHeader.style.fontWeight = "600";
    refsHeader.style.opacity = ".75";
    refsHeader.style.height = "13px";
    refsHeader.style.lineHeight = "13px";
    refsHeader.style.marginBottom = "1px";

    const refsRow = document.createElement("div");
    refsRow.style.display = "flex";
    refsRow.style.flexDirection = "row";
    refsRow.style.width = "100%";
    refsRow.style.maxWidth = "100%";
    refsRow.style.minWidth = "0";
    refsRow.style.gap = "7px";
    refsRow.style.overflowX = "auto";
    refsRow.style.overflowY = "hidden";
    refsRow.style.paddingBottom = `${REF_SCROLLBAR_SPACE}px`;
    refsRow.style.boxSizing = "border-box";
    refsRow.style.height = `${REF_SECTION_HEIGHT - 14}px`;
    refsRow.style.scrollbarGutter = "stable";
    refsSection.append(refsHeader, refsRow);

    const cards = document.createElement("div");
    cards.style.display = "flex";
    cards.style.minWidth = "0";
    cards.style.flexDirection = "row";
    cards.style.gap = "9px";
    cards.style.overflowX = "auto";
    cards.style.overflowY = "hidden";
    cards.style.padding = `0 0 ${CARD_SCROLLBAR_SPACE}px 0`;
    cards.style.scrollbarGutter = "stable";
    cards.style.boxSizing = "border-box";
    cards.style.scrollBehavior = "smooth";
    cards.style.height = `${Math.max(340, initialUiMinHeight - 55 - GENERAL_SETTINGS_HEIGHT - (state?.refine_enabled ? 66 : 0) - ENHANCEMENT_PANEL_HEIGHT - REF_SECTION_HEIGHT)}px`;
    cards.style.minHeight = `${cardMinHeightForState(state) + CARD_SCROLLBAR_SPACE}px`;

    root.append(toolbar, generalSettings, enhancementPanel, refinePanel, refsSection, cards, refFileInput, frameFileInput);

    const restoredValidatedPrefix = validatedPrefixFromState(state);
    const runtime = {
        state,
        jsonWidget,
        refsState,
        refsWidget,
        root,
        toolbar,
        refsSection,
        refsHeader,
        refsRow,
        cards,
        counter,
        status,
        newProjectButton,
        saveProjectButton,
        loadProjectButton,
        interruptButton,
        projectFileInput,
        refFileInput,
        frameFileInput,
        generationModeWidget,
        motionContextWidget,
        refineEnabledWidget,
        refineScaleWidget,
        refineStepsWidget,
        refineDenoiseWidget,
        contextLengthWidget,
        audioContextLengthWidget,
        modeButton,
        motionButton,
        refineButton,
        refinePanel,
        generalSettings,
        enhancementPanel,
        enhancementBody,
        enhancementModeSelect,
        enhancementBriefInput: enhancementBrief,
        enhancementStatusSpan,
        enhancementNotice,
        enhancementPreviousBanner,
        enhancementResumeButton,
        enhancementGuidance,
        enhancementSystemPromptInput: enhancementSystemPrompt,
        enhancementSystemPromptLinked: false,
        enhancementModelIndicator,
        enhancementPrepareButton,
        enhancementRegenerateAllButton,
        enhancementApproveButton,
        enhancementModeWidget,
        sceneBriefWidget,
        enhancementSystemPromptWidget,
        enhancementModelWidget,
        enhancementRefreshWidget,
        enhancementApprovalWidget,
        bulkRandomizeSeedsWidget,
        bulkSeedToggleInput: bulkSeedToggle,
        bulkSeedGuidance,
        bulkRandomizeSeeds: boolValue(bulkRandomizeSeedsWidget?.value, false),
        // Review text lives on the cards; one entry per clip id lets a paint refresh a
        // card's label without rebuilding the card list (and stealing focus).
        enhancementCardNodes: new Map(),
        enhancementTextExpanded: new Set(),
        // Memory only: the revision/approval token/fingerprint/project token the backend
        // reported. Never written to a widget, the graph, the project payload or storage.
        enhancementHead: {
            revision: 0,
            generation: null,
            token: "",
            fingerprint: "",
            projectToken: "",
        },
        enhancementPendingGuideToggle: null,
        promptInputs: new Map(),
        // One admission snapshot per outstanding render (see recordSeedAdmission): the
        // pre-submission seeds and the values that submission rolled, so a rollback applies
        // only to its own submission.
        seedAdmissions: [],
        // The one-shot reservation taken before the prompt-only serializer is awaited.
        enhancementReservation: null,
        // The one-shot Automatic intent whose FL2VA typed pair is resolved by the host's
        // awaited `serializeValue`; never persisted, cleared with the submission.
        enhancementPendingAutomatic: null,
        enhancementNode: node,
        refineSettingsOpen: initialRefineSettingsOpen,
        refineScaleInput,
        refineStepsInput,
        refineDenoiseInput,
        refineTargetLabel,
        pendingRefSlot: -1,
        pendingFrameClip: -1,
        pendingFrameKind: "",
        pendingFrameGuideIndex: -1,
        refBusy: false,
        continueVideoSocketConnected: Boolean(findInputEntry(node, "continue_existing_video") && inputConnected(findInputEntry(node, "continue_existing_video").input)),
        continueVideoPreviewMeta: null,
        continueVideoProbeKey: "",
        continueVideoProbeEpoch: 0,
        continueVideoProbeBusy: false,
        suppressContinueVideoDisconnectClear: false,
        projectOperationBusy: false,
        projectName: String(node?.properties?.h3_project_name || ""),
        domWidget: null,
        domHeight: UI_MIN_HEIGHT,
        syncingDomHeight: false,
        lastRenderMode: null,
        legacyNodeHeight: null,
        legacyWidthPinInstalled: false,
        legacyWidthOwnDescriptor: null,
        nodes2TimelineObserver: null,
        nodes2ObservedTimelineRow: null,
        nodes2WidgetGridObserver: null,
        nodes2ObservedWidgetGrid: null,
        nodes2WidgetGrid: null,
        // clips_json already preserves the validated flags. Seed the visual state
        // immediately, then replace it with the authoritative disk manifest below.
        cachedCount: restoredValidatedPrefix,
        validatedCount: restoredValidatedPrefix,
        statusText: restoredValidatedPrefix
            ? `Restoring cache | validated ${restoredValidatedPrefix}`
            : "Ready",
        activeClipIndex: -1,
        activePhase: "idle",
        cacheStateRequestRunning: false,
        cacheStateEpoch: 0,
        cacheStateRestored: false,
        expectedResolution: null,
        resolvedWidth: 0,
        resolvedHeight: 0,
        resolutionGuide: "",
        guideSourceWidth: 0,
        guideSourceHeight: 0,
        resolutionFallback: false,
        resolutionMismatch: false,
        manualWidth: Number(
            normalizedManualResolution(state?.manual_resolution)?.width
            || node?.properties?.h3_manual_width
            || getWidget(node, "width")?.value
            || 896
        ),
        manualHeight: Number(
            normalizedManualResolution(state?.manual_resolution)?.height
            || node?.properties?.h3_manual_height
            || getWidget(node, "height")?.value
            || 576
        ),
        applyingResolutionMirror: false,
        resolutionMirrorActive: false,
        resolutionCallbacksInstalled: false,
        // True only after an explicit .ext Load has imposed its archived
        // geometry. Any user resolution edit clears it; editing megapixels
        // also switches straight back to Auto because MP has no Manual meaning.
        projectResolutionLoaded: false,
        // True after a live resolution change has made the on-disk cache stale.
        // The backend clears/rebuilds that cache on the next Queue.
        resolutionInvalidated: false,
        loraNames: [],
        loraListLoading: false,
        loraListLoaded: false,
        loraListError: "",
        cachedClipIds: new Set(),
        validatedClipIds: new Set(),
        computedIndices: new Set(),
        computedClipIds: new Set(),
        checkpointActive: false,
        checkpointInterrupted: false,
        checkpointSnapshotCount: 0,
        discardComputedBusy: false,
        interruptRequested: false,
        interruptRequestBusy: false,
        syncingFl2vaScroll: false,
        continuitySignatures: new Map(),
        continuitySignatureRequests: new Set(),
        // UI-only textarea state. render() rebuilds cards frequently during a
        // run; keep prompt scroll/caret/focus stable across those rebuilds.
        promptUiState: new Map(),
        modeValidationState: {
            [validationStateKey(state)]: new Map(
                (state.clips || []).map((clip) => [String(clip.id), Boolean(clip.validated)])
            ),
        },
        modeValidationOrder: {
            [validationStateKey(state)]: (state.clips || []).map((clip) => String(clip.id)),
        },
        // True while ComfyUI is reconstructing a serialized graph. The official
        // lifecycle hooks clear this only after native widget restoration has
        // completed; custom controls never serialize a parallel state.
        hydrating: isH3GraphConfiguring(),
        ready: false,
        // Prompt enhancement lifecycle (AC5). `mode` mirrors the native widget, the
        // proposal fields are payload-driven, and `submission` is the one-shot
        // approval intent consumed by afterQueued.
        enhancement: Object.assign(enhancementStateDefaults(), {
            mode: normalizeEnhancementMode(enhancementModeWidget?.value),
        }),
    };

    // Capture UI-only fallback dimensions with the submitted job, before its
    // seeds advance. Do not overwrite the widget or change rendering inputs.
    const oldSerializeValue = jsonWidget.serializeValue;
    jsonWidget.serializeValue = function (...args) {
        const active = node.__h3Extender || runtime;
        const manualResolution = {
            width: Number(active.manualWidth || getWidget(node, "width")?.value || 896),
            height: Number(active.manualHeight || getWidget(node, "height")?.value || 576),
        };
        const attach = (raw) => {
            try {
                const payload = JSON.parse(raw);
                if (!payload || Array.isArray(payload) || typeof payload !== "object") return raw;
                payload.project_manual_resolution = manualResolution;
                return JSON.stringify(payload);
            } catch (_) {
                return raw;
            }
        };
        const raw = oldSerializeValue ? oldSerializeValue.apply(this, args) : this.value;
        return raw && typeof raw.then === "function" ? raw.then(attach) : attach(raw);
    };

    // The Automatic FL2VA carrier's typed pair is resolved by the host's own serializer: the
    // pinned frontend awaits every widget's `serializeValue` before it posts (`app-CfkZixD5.js`:
    // `let n = i.serializeValue ? await i.serializeValue(e, r) : i.value`). `beforeQueued` is
    // synchronous, so it can only mint the one-shot token and record the intent; the pair is
    // awaited here, inside the submission the host is already serializing. A Ref2VA run and
    // every ordinary Queue return the native value unchanged.
    if (enhancementApprovalWidget) {
        const previousApprovalSerializeValue = enhancementApprovalWidget.serializeValue;
        enhancementApprovalWidget.serializeValue = function (...args) {
            const nativeValue = previousApprovalSerializeValue
                ? previousApprovalSerializeValue.apply(this, args)
                : this.value;
            const pending = pendingAutomaticEnhancement(runtime);
            if (!pending || pending.consumed) return nativeValue;
            pending.consumed = true;
            return enhancementSubmissionPair(runtime).then((pair) => {
                if (!pair) {
                    // Never post an empty pair: the backend refuses a pair-less FL2VA action
                    // before any request, so the region states the bounded reason instead.
                    enhancementRuntimeState(runtime).message = capEnhancementText(
                        ENHANCEMENT_PAIR_UNAVAILABLE_MESSAGE,
                        ENHANCEMENT_MESSAGE_LIMIT,
                    );
                    paintEnhancementRegion(node, runtime);
                    return String(nativeValue ?? "");
                }
                return enhancementCarrierText(
                    enhancementAutomaticEnvelope(pending.token, pair),
                );
            });
        };
    }

    // One deliberate Automatic Run carries a fresh token in the native carrier. The host
    // drains beforeQueued immediately before it serializes this submission, so the value
    // can only ever belong to the submission being serialized; the afterQueued clear below
    // and the load-time clear in buildUi keep a saved graph from honouring one.
    //
    // The fresh-epoch seed admission also happens here — before the host serializes — so the
    // first render after the bulk override is switched on submits a fresh seed instead of the
    // fixed seed the card still stores.
    const oldBeforeQueued = jsonWidget.beforeQueued;
    jsonWidget.beforeQueued = function (...args) {
        oldBeforeQueued?.apply(this, args);
        const enhancement = enhancementRuntimeState(runtime);
        const mode = currentEnhancementMode(node, runtime);
        const approvalWidget = runtime.enhancementApprovalWidget || getWidget(node, "enhancement_approval");
        // One Automatic intent per Queue, and never one inherited from an earlier submission.
        clearAutomaticEnhancementCarrier(runtime);
        if (mode === "automatic" && approvalWidget) {
            const token = freshEnhancementNonce();
            approvalWidget.value = enhancementCarrierText(enhancementAutomaticEnvelope(token));
            rememberEnhancementIdentity(runtime, token);
            enhancement.submission = "auto";
            beginAutomaticEnhancementCarrier(runtime, token);
        }
        runtime.seedAdmissionPrepared = false;
        const submission = String(enhancement.submission || "");
        const reviewOnly = mode === "review_first"
            && submission !== "approve" && submission !== "auto";
        const resume = Boolean(runtime.checkpointActive || runtime.checkpointInterrupted);
        const bulk = Boolean(runtime.bulkRandomizeSeeds);
        if (!bulk || reviewOnly || resume) return;
        const admission = recordSeedAdmission(runtime, { preSerialization: true });
        for (const clip of runtime.state.clips || []) {
            if (clip?.validated) continue;
            // An approval re-renders only the clips whose proposal changed: a clip whose
            // checkpoint still answers it keeps its seed so the peer stays cache-identical.
            if (submission === "approve" && enhancementClipHasCheckpoint(runtime, clip)) continue;
            rollBulkSeed(clip);
        }
        sealSeedAdmission(runtime, admission);
        runtime.seedAdmissionPrepared = true;
        runtime.seedAdmissionPending = admission;
        // The host reads this hidden widget's value when it serializes the submission.
        if (runtime.jsonWidget) runtime.jsonWidget.value = serializeState(runtime.state);
    };

    const oldAfterQueued = jsonWidget.afterQueued;
    jsonWidget.afterQueued = function (...args) {
        oldAfterQueued?.apply(this, args);
        // The Automatic intent is one-shot: this submission has been serialized and posted
        // (or its POST has failed), so a later Queue can never reuse its token or its pair.
        clearAutomaticEnhancementCarrier(runtime);
        // Prompt enhancement (F22): classify THIS submission from the one-shot intent,
        // never from the enhancement_approval widget (the approval's finally-clear may
        // run before or after this hook). The predicate is the server's own: mode plus
        // whether this submission carried an approval.
        const enhancement = enhancementRuntimeState(runtime);
        const submission = String(enhancement.submission || "");
        const enhancementMode = normalizeEnhancementMode(enhancement.mode);
        const reviewOnly = enhancementIsReviewOnlyPrepare(runtime);
        enhancement.submission = "";
        // ComfyUI can serialize batch items before the previous ones execute, so the seed
        // bookkeeping is per submission. The classification comes from the one-shot intent
        // plus the last payload's checkpoint state:
        // - a prompt-only action never reaches this hook at all;
        // - a review-only prepare allocates a proposal, it renders nothing;
        // - an approval's carrier identity is its input change, so only the clips whose
        //   own prompt/reference/seed provenance changed re-render;
        // - a resume reuses the seeds its checkpoints recorded;
        // - a deliberate generation advances by policy, or rolls a fresh seed for every
        //   non-validated clip while the bulk override is On (its policy untouched). The
        //   bulk roll already happened in beforeQueued, before serialization, and is not
        //   repeated here.
        // Every branch records one admission snapshot first: completion and terminal
        // failure restore it for the clips the execution never actually sampled.
        const approval = submission === "approve";
        const resume = Boolean(runtime.checkpointActive || runtime.checkpointInterrupted);
        const bulk = Boolean(runtime.bulkRandomizeSeeds);
        const preparedBeforeSerialization = Boolean(runtime.seedAdmissionPrepared);
        runtime.seedAdmissionPrepared = false;
        runtime.seedAdmissionPending = null;
        if (!preparedBeforeSerialization) {
            // A host that never drained beforeQueued (or a Submission that skipped it) still
            // records its admission here, so its completion can restore what it changed.
            const admission = recordSeedAdmission(runtime);
            if (!reviewOnly && !approval && !resume) {
                for (const clip of runtime.state.clips) {
                    if (clip.validated) continue;
                    if (bulk) rollBulkSeed(clip);
                    else advanceSeedAfterGenerate(clip);
                }
            }
            sealSeedAdmission(runtime, admission);
        }
        // Belt-and-braces: the submission's finally already cleared the carrier, so an
        // ordinary Queue (and a saved graph) can never carry an approval.
        if (runtime.enhancementApprovalWidget
            && String(runtime.enhancementApprovalWidget.value || "")) {
            runtime.enhancementApprovalWidget.value = "";
        }
        if (enhancementMode !== "off") {
            enhancement.superseded = false;
            if (reviewOnly) {
                enhancement.status = "preparing";
                enhancement.message = "";
            } else if (submission === "approve" || submission === "auto" || enhancementMode === "automatic") {
                enhancement.status = "generating";
                enhancement.message = "";
            }
        }
        updateHidden(node, runtime);
        render(node, runtime);
        // render() repaints too; this keeps the region correct when a host stub
        // replaces render() and is the state the harness observes.
        paintEnhancementRegion(node, runtime);
    };

    refFileInput.addEventListener("change", async () => {
        const file = refFileInput.files?.[0];
        const slot = Number(runtime.pendingRefSlot);
        refFileInput.value = "";
        runtime.pendingRefSlot = -1;
        if (file && Number.isInteger(slot) && slot >= 0 && slot < MAX_IMAGE_REFS) {
            await uploadReference(node, runtime, slot, file);
        }
    });

    frameFileInput.addEventListener("change", async () => {
        const file = frameFileInput.files?.[0];
        const clipIndex = Number(runtime.pendingFrameClip);
        const kind = String(runtime.pendingFrameKind || "");
        const guideIndex = Number(runtime.pendingFrameGuideIndex);
        frameFileInput.value = "";
        runtime.pendingFrameClip = -1;
        runtime.pendingFrameKind = "";
        runtime.pendingFrameGuideIndex = -1;
        if (file && Number.isInteger(clipIndex) && clipIndex >= 0 && ["first", "last", "guide"].includes(kind)) {
            await uploadClipFrame(node, runtime, clipIndex, kind, file, guideIndex);
        }
    });

    const domWidget = node.addDOMWidget("h3_extender_timeline", "timeline", root, {
        serialize: false,
        hideOnZoom: false,
        // DOMWidgetImpl.computeLayoutSize() is the official size contract.
        // Give Nodes 2.0 a little more intrinsic room, while keeping the old
        // Legacy minimum unchanged.
        getMinHeight: () =>
            globalThis.LiteGraph?.vueNodesMode
                ? nodes2MinHeightForState(runtime.state)
                : uiMinHeightForState(runtime.state),
        getHeight: () => runtime.domHeight,
        afterResize: (resizedNode) => {
            const mode = domWidgetRenderMode(root);
            if (mode === "nodes2") {
                // Nodes 2.0 updates its WidgetGrid row after the resize callback.
                // Wait for Vue's next layout pass, then read the row/wrapper
                // height in syncDomHeight(). No node.size -> getHeight feedback
                // is introduced, so the historical infinite-height bug stays
                // impossible. Legacy does not enter this branch.
                runtime.lastRenderMode = "nodes2";
                requestAnimationFrame(() => {
                    requestAnimationFrame(() => syncDomHeight(resizedNode, runtime, false));
                });
            } else if (mode === "legacy") {
                requestAnimationFrame(() => syncDomHeight(resizedNode, runtime, false));
            } else {
                requestAnimationFrame(() => syncDomHeight(resizedNode, runtime, false));
            }
        },
    });
    runtime.domWidget = domWidget;
    node.__h3Extender = runtime;

    // Install the Legacy width workaround as soon as the widget exists.
    // If the widget is still being re-parented, syncDomHeight() will install it
    // on the first confirmed Legacy layout pass. Nodes 2.0 never enables it.
    if (domWidgetRenderMode(root) === "legacy") {
        setLegacyExtenderWidgetFullWidth(runtime, true);
    }

    // FL2VA uses one horizontal scrollbar only: the card row. First/Last follows
    // it passively, which avoids the feedback/repaint flicker of two synchronized
    // scroll containers while keeping every keyframe aligned with its card.
    cards.addEventListener("scroll", () => syncFl2vaHorizontalScroll(runtime), { passive: true });
    // The user takes over: never resume an older programmatic destination.
    for (const type of ["wheel", "pointerdown", "touchstart", "keydown"]) {
        cards.addEventListener(type, () => { runtime.cardsNavigation = null; }, { passive: true });
    }

    installInvalidationHooks(node, runtime);
    wrapResolutionWidgetCallbacks(node, runtime);
    render(node, runtime);
    refreshLoraNames(node, runtime);

    const oldConfigure = node.onConfigure;
    node.onConfigure = function (info) {
        const result = oldConfigure ? oldConfigure.apply(this, arguments) : undefined;

        // Keep only the legacy resolution migration here. Native ComfyUI
        // configure() already restored clips_json/refs_json/generation_mode by
        // the time loadedGraphNode is emitted; do not shadow that mechanism.
        const savedWidgetValues = Array.isArray(info?.widgets_values) ? info.widgets_values : null;
        const hasSavedResolutionMode = Boolean(
            savedWidgetValues?.some((value) => value === "auto_from_ref" || value === "manual")
        );
        if (savedWidgetValues && !hasSavedResolutionMode) {
            setWidgetValue(this, "resolution_mode", "manual");
        }

        // Direct configure() calls outside a full graph load (copy/paste and a
        // few legacy paths) still hydrate from the native widget values, but no
        // custom serialization is involved.
        if (!isH3GraphConfiguring()) {
            hydrateRuntimeFromNativeWidgets(this, runtime, false);
            runtime.hydrating = false;
            finalizeRuntimeAfterGraphLoad(this, runtime);
        }
        return result;
    };

    requestAnimationFrame(() => {
        requestAnimationFrame(() => {
            if (runtime.hydrating || isH3GraphConfiguring()) return;
            finalizeRuntimeAfterGraphLoad(node, runtime);
        });
    });

    return runtime;
}


function findExtenderNodeByExecutionId(nodeId) {
    const graph = app.graph;
    if (!graph) return null;

    const wanted = String(nodeId);
    for (const node of graph._nodes || []) {
        if (
            String(node?.id) === wanted &&
            (node?.comfyClass === TARGET || node?.type === TARGET)
        ) {
            return node;
        }
    }
    return null;
}

function scrollActiveCard(runtime, index) {
    if (!runtime?.cards || index < 0) return;
    const card = runtime.cards.querySelector(
        `[data-clip-index="${index}"]`
    );
    if (!card) return;

    const left = Math.max(
        0,
        card.offsetLeft -
            Math.max(0, (runtime.cards.clientWidth - card.offsetWidth) / 2)
    );
    navigateCards(runtime, left);
}

// A cancelled/failed ComfyUI execution does not call this node's onExecuted
// callback. Without an explicit terminal-event reset, the last custom progress
// event (usually "sampling") leaves the active card permanently blue until a
// page refresh. ComfyUI exposes official execution_interrupted/error/success
// websocket events, so clear only the transient rendering state when a prompt
// terminates. Cache/validation/card data are deliberately left untouched.
function clearTransientRenderingState(statusText = null) {
    const graph = app.graph;
    if (!graph) return;

    for (const node of graph._nodes || []) {
        if (!(node?.comfyClass === TARGET || node?.type === TARGET)) continue;

        const runtime = node.__h3Extender;
        if (!runtime) continue;

        const wasActive =
            Number(runtime.activeClipIndex) >= 0 ||
            ["preparing", "sampling", "refining", "complete"].includes(
                String(runtime.activePhase || "")
            );
        if (!wasActive) continue;

        runtime.activeClipIndex = -1;
        runtime.activePhase = "idle";
        runtime.interruptRequested = false;
        runtime.interruptRequestBusy = false;
        if (statusText) runtime.statusText = statusText;

        render(node, runtime);
        node.graph?.setDirtyCanvas(true, true);
        if (statusText) {
            // If ComfyUI itself was killed or an execution failed, the backend
            // may still have safely checkpointed every clip completed before
            // the failure. Refresh only card/cache state; never regenerate or
            // replace the preview here.
            setTimeout(() => restoreCacheState(node, runtime), 100);
        }
    }
}

// Prompt enhancement terminal settle (F3).
//
// A configuration or preflight failure is raised as `execution_error` and carries no
// h3_extender_state payload, and Kill raises `execution_interrupted`; neither reaches
// onExecuted. The transient-rendering cleanup above deliberately leaves runtime state
// alone, so without this the enhancement region would keep claiming progress forever.
const ENHANCEMENT_EXECUTION_ERROR_FALLBACK =
    "Prompt enhancement stopped on a server error. Queue to try again.";
const ENHANCEMENT_INTERRUPTED_MESSAGE =
    "Interrupted before the prompts were ready. Queue to try again.";
const ENHANCEMENT_INTERRUPTED_READY_MESSAGE =
    "Interrupted before the render finished. The prepared prompts are still available.";
// Automatic applies the prompts in the same execution, so an interrupt there stopped the
// render, not the preparation: saying "before the prompts were ready" would misstate it.
const ENHANCEMENT_INTERRUPTED_RENDER_MESSAGE =
    "Interrupted before the render finished. Queue to try again.";

// One bounded status line: control characters and whitespace runs collapse, and
// credential-looking tokens are never echoed even inside a host error string.
function sanitizeEnhancementExecutionText(value, limit) {
    const oneLine = String(value ?? "")
        .replace(/[\u0000-\u001f\u007f]+/g, " ")
        .replace(/\s+/g, " ")
        .trim();
    if (!oneLine) return "";
    const redacted = oneLine
        .replace(/\b(?:sk|pk|rk)-[A-Za-z0-9_-]{8,}/gi, "***")
        .replace(/\bBearer\s+\S{8,}/gi, "***");
    return capEnhancementText(redacted, limit);
}

function enhancementExecutionErrorMessage(detail) {
    const text = sanitizeEnhancementExecutionText(
        detail?.exception_message ?? detail?.message,
        ENHANCEMENT_MESSAGE_LIMIT - 30,
    );
    if (!text) return ENHANCEMENT_EXECUTION_ERROR_FALLBACK;
    return capEnhancementText(
        `Prompt enhancement stopped: ${text}`,
        ENHANCEMENT_MESSAGE_LIMIT,
    );
}

// Only an in-flight region is settled. A payload-driven ready/done/stale/error state
// is already authoritative and a later terminal event must not rewrite it.
function settleEnhancementRuntime(runtime, kind, detail) {
    const enhancement = enhancementRuntimeState(runtime);
    const status = String(enhancement.status || "idle");
    if (status !== "preparing" && status !== "generating") return false;
    // `generating` means the prompts were already applied and the render was in flight.
    const rendering = status === "generating";
    // The submission this claim belongs to is over, whatever its outcome.
    enhancement.submission = "";
    enhancement.applied = false;
    enhancement.superseded = false;
    if (kind === "interrupted") {
        // A prepared proposal survives an interrupt, so Review first stays approvable;
        // every other case returns to the idle entry state instead of a false claim.
        const keepProposal = normalizeEnhancementMode(enhancement.mode) === "review_first"
            && Boolean(String(enhancement.identity || ""))
            && (Array.isArray(enhancement.entries) ? enhancement.entries.length : 0) > 0;
        enhancement.status = keepProposal ? "ready" : "idle";
        enhancement.message = keepProposal
            ? ENHANCEMENT_INTERRUPTED_READY_MESSAGE
            : (rendering ? ENHANCEMENT_INTERRUPTED_RENDER_MESSAGE : ENHANCEMENT_INTERRUPTED_MESSAGE);
        return true;
    }
    enhancement.status = "error";
    enhancement.message = enhancementExecutionErrorMessage(detail);
    return true;
}

// When the event names a node, only that Extender is settled; an event without a
// resolvable owner falls back to every Extender with an in-flight enhancement pass.
// A prompt-only record is settled only by an event naming its own prompt id: a terminal
// frame for another prompt must never release this node's pass.
function settleEnhancementAfterExecution(kind, detail, promptId = "") {
    const graph = app?.graph;
    if (!graph) return;
    const target = findExtenderNodeByExecutionId(detail?.node_id ?? detail?.node);
    const candidates = target ? [target] : (graph._nodes || []);
    const key = String(promptId || detail?.prompt_id || "");
    for (const node of candidates) {
        if (!(node?.comfyClass === TARGET || node?.type === TARGET)) continue;
        const runtime = node.__h3Extender;
        if (!runtime) continue;
        // A prompt-only pass recorded no seed admission, so its terminal event must not
        // consume the admission of an ordinary render that is still outstanding. A pass that
        // fails or is interrupted before its POST response has been bound has no registry
        // record yet, but it is exactly the submission that holds the reservation: the only
        // outstanding submission without a registry record is the reserved prompt-only one.
        const promptOnlyRecord = key ? pendingInFlight(runtime).get(key) : null;
        const promptOnlyReserved = Boolean(enhancementReservation(runtime));
        const released = key ? releaseInFlight(runtime, key, kind === "interrupted" ? "interrupted" : "error", detail) : false;
        // A failed or interrupted execution earned no seed: restore the admission snapshot
        // for the node the event names, so the next run reuses the recorded seeds.
        if (target === node && !promptOnlyRecord && !promptOnlyReserved && restoreSeedAdmission(runtime)) {
            updateHidden(node, runtime);
        }
        if (!released && !settleEnhancementRuntime(runtime, kind, detail)) continue;
        render(node, runtime);
        paintEnhancementRegion(node, runtime);
        node.graph?.setDirtyCanvas(true, true);
    }
}

app.registerExtension({
    name: "MiniMaxH3.Extender",

    beforeConfigureGraph() {
        h3GraphConfiguring = true;
        for (const node of app.graph?._nodes || []) {
            if (!(node?.comfyClass === TARGET || node?.type === TARGET)) continue;
            if (node.__h3Extender) {
                node.__h3Extender.hydrating = true;
                // A workflow reload replaces the clips and prompts under the pending pass, so
                // its late completion must never publish into the reloaded proposal.
                invalidatePendingEnhancement(node, node.__h3Extender, "workflow reloaded");
            }
        }
    },

    loadedGraphNode(node) {
        if (!(node?.comfyClass === TARGET || node?.type === TARGET)) return;
        const runtime = buildUi(node);
        if (!runtime) return;
        runtime.hydrating = true;
        // This hook runs after LGraphNode.configure() restored the native widget
        // values. Hydrate runtime/UI from them, but wait for afterConfigureGraph
        // before touching disk cache/preview state.
        hydrateRuntimeFromNativeWidgets(node, runtime, false);
    },

    afterConfigureGraph() {
        h3GraphConfiguring = false;
        for (const node of app.graph?._nodes || []) {
            if (!(node?.comfyClass === TARGET || node?.type === TARGET)) continue;
            const runtime = buildUi(node);
            if (!runtime) continue;
            finalizeRuntimeAfterGraphLoad(node, runtime);
        }
    },

    setup() {
        // Nodes 2.0 persists workflow drafts on graphChanged with a debounce and
        // current frontends flush that debounce on pagehide. Run our capture in
        // the capture phase so ComfyUI's own pagehide flush serializes the latest
        // hidden widget values even when the user hits F5 immediately after a
        // custom-DOM action.
        if (!window.__h3ExtenderPagehideCaptureInstalled) {
            window.__h3ExtenderPagehideCaptureInstalled = true;
            window.addEventListener("pagehide", () => {
                for (const node of app.graph?._nodes || []) {
                    if (!(node?.comfyClass === TARGET || node?.type === TARGET)) continue;
                    const runtime = node.__h3Extender || null;
                    captureNativeWorkflowState(node, runtime);
                }
            }, true);
        }

        // Official ComfyUI terminal execution events. In particular, pressing
        // Kill/Interrupt raises execution_interrupted and bypasses onExecuted.
        // A configuration or preflight failure arrives as execution_error with no
        // enhancement payload, so both events also settle an in-flight region.
        api.addEventListener("execution_interrupted", (event) => {
            clearTransientRenderingState("Rendering interrupted");
            settleEnhancementAfterExecution("interrupted", event?.detail, event?.detail?.prompt_id);
        });
        api.addEventListener("execution_error", (event) => {
            clearTransientRenderingState("Execution stopped by error");
            settleEnhancementAfterExecution("error", event?.detail, event?.detail?.prompt_id);
        });
        // Defensive cleanup: a successful prompt should never leave a stale
        // rendering highlight even if another frontend/backend change prevents
        // the expected node UI callback from arriving. A success that arrives without our
        // payload releases the record as failed once history has been consulted.
        api.addEventListener("execution_success", (event) => {
            clearTransientRenderingState();
            const promptId = String(event?.detail?.prompt_id ?? "");
            if (promptId) scheduleEnhancementReconcile(() => reconcileEnhancementPromptById(promptId));
        });

        // Prompt-only submissions (AC7). The host's `executed` frame carries both the
        // transport identity (`prompt_id`) and the payload, so one correlated delivery can
        // decide whether the payload belongs to this node's own live submission. The node's
        // `onExecuted` keeps synchronizing the non-enhancement state exactly as before.
        api.addEventListener("executed", ({ detail } = {}) => {
            const node = findExtenderNodeByExecutionId(detail?.node ?? detail?.display_node);
            const runtime = node?.__h3Extender || null;
            if (!runtime) return;
            const info = detail?.output?.h3_extender_state?.[0];
            if (info) applyEnhancementPayload(runtime, info, detail?.prompt_id);
        });

        // A reconnect never re-submits: every in-flight record is reconciled from the host's
        // own history, so a dropped terminal frame cannot hang the region.
        api.addEventListener("reconnected", () => {
            scheduleEnhancementReconcile(reconcileAllEnhancementInFlight);
        });

        // The host's status frame both assigns the client id (which wakes a deferred
        // submission) and syncs the queue (which settles a prompt that is gone).
        api.addEventListener("status", () => {
            wakeDeferredPromptOnlyActions();
            scheduleEnhancementReconcile(syncEnhancementInFlightFromQueue);
        });

        api.addEventListener(PROMPT_PACK_EVENT, ({ detail }) => {
            const node = findExtenderNodeByExecutionId(detail?.node);
            if (!node) return;

            const runtime = buildUi(node);
            if (!runtime || !detail?.clips_json) return;

            runtime.state = mergeActiveStateJson(
                runtime,
                detail.clips_json,
                runtime.state?.generation_mode || "ref2va",
            );
            runtime.jsonWidget.value = serializeState(runtime.state);
            const count = Number(detail?.prompt_count || runtime.state.clips.length || 0);
            const source = String(detail?.source || "External prompt pack");
            runtime.statusText = `${source}: imported ${count} prompt${count === 1 ? "" : "s"} → ${count} clip${count === 1 ? "" : "s"}`;
            updateHidden(node, runtime);
            render(node, runtime);
            syncDomHeight(node, runtime, false);
            node.graph?.setDirtyCanvas(true, true);
        });

        api.addEventListener(REF_PACK_EVENT, ({ detail }) => {
            const node = findExtenderNodeByExecutionId(detail?.node);
            if (!node) return;

            const runtime = buildUi(node);
            if (!runtime || !detail?.refs_json) return;

            runtime.refsWidget.value = String(detail.refs_json);
            runtime.refsState = parseRefsState(detail.refs_json);
            updateRefsHidden(node, runtime);
            const slots = Array.isArray(detail?.imported_slots)
                ? detail.imported_slots.map((value) => Number(value)).filter((value) => Number.isInteger(value) && value >= 1 && value <= MAX_IMAGE_REFS)
                : [];
            const skipped = Array.isArray(detail?.skipped_slots)
                ? detail.skipped_slots.map((value) => Number(value)).filter((value) => Number.isInteger(value) && value >= 1 && value <= MAX_IMAGE_REFS)
                : [];
            const source = String(detail?.source || "External reference pack");
            const parts = [];
            if (slots.length) parts.push(`imported Ref ${slots.join(", ")}`);
            if (skipped.length) parts.push(`ignored local-reserved Ref ${skipped.join(", ")}`);
            runtime.statusText = parts.length
                ? `${source}: ${parts.join(" • ")}`
                : `${source}: synchronized`;
            render(node, runtime);
            node.graph?.setDirtyCanvas(true, true);
        });

        api.addEventListener(PROGRESS_EVENT, ({ detail }) => {
            const node = findExtenderNodeByExecutionId(detail?.node);
            if (!node) return;

            const runtime = buildUi(node);
            if (!runtime) return;

            const index = Number(detail?.clip_index ?? -1);
            runtime.activeClipIndex = Number.isFinite(index) ? index : -1;
            runtime.activePhase = String(detail?.phase || "idle");
            runtime.statusText = String(detail?.message || runtime.statusText || "Ready");

            render(node, runtime);

            if (runtime.activeClipIndex >= 0) {
                requestAnimationFrame(() => {
                    scrollActiveCard(runtime, runtime.activeClipIndex);
                });
            }

            node.graph?.setDirtyCanvas(true, true);
        });
    },

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== TARGET) return;

        const oldCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const r = oldCreated ? oldCreated.apply(this, arguments) : undefined;

            // New nodes must start in Auto resolution mode. Older workflows are
            // still migrated to Manual later in onConfigure when they do not
            // contain the v14.25+ resolution widgets.
            setWidgetValue(this, "resolution_mode", "auto_from_ref");

            const runtime = buildUi(this);
            removeLegacyImageRefInputs(this);
            deferDynamicAVReferenceSync(this);
            if (runtime) {
                requestAnimationFrame(() => {
                    requestAnimationFrame(() => syncDomHeight(this, runtime, true));
                });
            }
            return r;
        };

        const oldConnectionsChange = nodeType.prototype.onConnectionsChange;
        nodeType.prototype.onConnectionsChange = function () {
            const result = oldConnectionsChange
                ? oldConnectionsChange.apply(this, arguments)
                : undefined;
            // LiteGraph mutates link target slots during the callback; defer the
            // socket grow/shrink pass until that mutation has completed.
            deferDynamicAVReferenceSync(this);
            const runtime = this.__h3Extender;
            if (runtime) {
                // A cable add/remove is a repaint event: the linked model indicator reads
                // the live input, so it must follow the graph without a new hook.
                paintEnhancementRegion(this, runtime);
                setTimeout(() => refreshContinueVideoSocketState(this, runtime), 0);
            }
            return result;
        };

        const oldExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            if (oldExecuted) oldExecuted.apply(this, arguments);
            const runtime = buildUi(this);
            if (!runtime) return;

            const info = message?.h3_extender_state?.[0];
            if (!info) return;

            const mode = info.generation_mode || runtime.state.generation_mode || "ref2va";
            const payloadMode = String(mode) === "fl2va" ? "fl2va" : "ref2va";
            // The live seeds admission already prepared are authoritative for every clip a
            // completion does not un-earn: a queued payload may carry an older value for a
            // clip that a later admission already advanced.
            const previousSeeds = new Map(
                (runtime.state.mode_clips?.[payloadMode] || [])
                    .filter((clip) => !clip?.validated)
                    .map((clip) => [String(clip.id), {
                        seed: Math.max(0, Math.min(Number.MAX_SAFE_INTEGER, Math.trunc(Number(clip.seed || 0)))),
                        seed_mode: String(clip.seed_mode || "randomize"),
                    }]),
            );
            if (info.clips_json) {
                runtime.state = mergeActiveStateJson(
                    runtime,
                    info.clips_json,
                    info.generation_mode || runtime.state?.generation_mode || "ref2va",
                );
            }
            // The backend already returns Clip 0 explicitly in h3_extender_state.
            // Consume that authoritative descriptor directly instead of relying
            // only on the indirect clips_json round-trip. This also guarantees
            // the card is restored after Queue if the metadata-only frontend
            // probe was unavailable or failed.
            applyExecutedContinueVideoDescriptor(runtime, info);
            if (info.generation_mode) {
                activateModeState(
                    runtime.state,
                    String(info.generation_mode) === "fl2va" ? "fl2va" : "ref2va",
                );
                if (runtime.generationModeWidget) runtime.generationModeWidget.value = runtime.state.generation_mode;
            }
            if (Object.prototype.hasOwnProperty.call(info, "motion_context")) {
                runtime.state.motion_context = boolValue(info.motion_context, true);
                if (runtime.motionContextWidget) runtime.motionContextWidget.value = runtime.state.motion_context;
            }
            if (info.refs_json) {
                runtime.refsWidget.value = info.refs_json;
                runtime.refsState = parseRefsState(info.refs_json);
            }
    
            const generated = Array.isArray(info.generated) ? info.generated : [];
            const generatedIndices = new Set(
                generated
                    .map((value) => Number(value))
                    .filter((value) => Number.isInteger(value) && value >= 1),
            );
            const sampledIds = new Set();
            for (const index of generatedIndices) {
                const clipId = String(runtime.state.clips?.[index - 1]?.id ?? "");
                if (clipId) sampledIds.add(clipId);
            }
            const reusedIds = new Set([
                ...(Array.isArray(info.cached_clip_ids) ? info.cached_clip_ids : []).map(String),
                ...(Array.isArray(info.validated_clip_ids) ? info.validated_clip_ids : []).map(String),
            ]);
            // A prepare/stale/error pass rendered nothing; a Full-Batch interrupt stopped
            // before the whole batch. Every other payload is a renderer pass whose
            // `generated` list is the authority for which clips actually sampled.
            const payloadStatus = normalizeEnhancementStatus(info.enhancement_status);
            const blockedPass = ["ready", "stale", "out_of_date", "error"].includes(payloadStatus);
            const interrupted = Boolean(info.checkpoint_interrupted);
            // A prompt-only pass bypasses the Queue hooks entirely, so it never recorded an
            // admission: consuming the oldest outstanding render admission for it would
            // destroy that render's own rollback. Its own request identity says which it is.
            const requestIdentity = String(info.enhancement_request_id ?? "");
            const promptOnlyPass = enhancementPromptOnlyIdentity(runtime, requestIdentity);
            // One admission per outstanding submission: this completion settles the oldest
            // outstanding admission of its own timeline. A rollback restores only a clip
            // whose current value is still that submission's own roll, so an earlier
            // completion can never rewind a newer admission.
            const admission = promptOnlyPass ? null : takeSeedAdmission(runtime, payloadMode);
            for (const [index, clip] of runtime.state.clips.entries()) {
                if (clip.validated) continue;
                const clipId = String(clip.id ?? "");
                const previous = previousSeeds.get(clipId);
                const saved = admission && admission.clips instanceof Map
                    ? admission.clips.get(clipId)
                    : null;
                const restore = () => {
                    if (!saved) return;
                    if (String(saved.seed_mode) !== String(clip.seed_mode || "randomize")) return;
                    if (Number(clip.seed) !== Number(saved.rolled)) return;
                    clip.seed = Number(saved.seed);
                };
                // Keep the live prepared value for every clip this completion does not
                // un-earn: the payload may describe an older queued run.
                if (previous && String(previous.seed_mode) === String(clip.seed_mode || "randomize")) {
                    clip.seed = previous.seed;
                }
                // An unearned completion restores the pre-submission seeds: preparation and a
                // failure burn nothing. A stopped stretch keeps the seed each clip it did
                // render with, so a resume reuses those checkpoints and rolls back only the
                // clips it never reached.
                if (blockedPass) {
                    restore();
                    continue;
                }
                if (interrupted) {
                    const resumable = Boolean(saved)
                        && String(saved.seed_mode) === String(clip.seed_mode || "randomize")
                        && Number(clip.seed) === Number(saved.rolled);
                    if (!sampledIds.has(clipId) || !resumable) {
                        restore();
                        continue;
                    }
                    // The bulk override rolled before serialization, so the rendered value is
                    // the roll; a policy advance happens after it, so the rendered value is
                    // the pre-admission seed the host already serialized.
                    clip.seed = admission.preSerialization ? Number(saved.rolled) : Number(saved.seed);
                    continue;
                }
                if (sampledIds.has(clipId)) {
                    // A clip the backend imported may not have been in the admission snapshot.
                    if (!previous) advanceSeedAfterGenerate(clip);
                    continue;
                }
                // A clip served from its checkpoint or already validated keeps the seed
                // that checkpoint recorded, so a reusable peer stays cache-identical.
                if (reusedIds.has(clipId)) restore();
            }
            runtime.jsonWidget.value = serializeState(runtime.state);

            // Defer clips_json persistence until checkpoint state is known below.
            // Random/increment/decrement seed modes change the hash after queueing;
            // fixed seed needs the resumable nonce added after an interruption.
            let persistExecutionState = generated.length > 0;

            // A renderer pass reports its authoritative cache/validation state. A
            // prepare/stale/error (enhancement-only) pass reports none of these fields,
            // so a missing one must preserve the current card/cache state instead of
            // emptying it: otherwise every card loses its COMPUTED/VALIDATED badge and
            // a Validated toggle is refused for a cache that still exists.
            const hasField = (key) => Object.prototype.hasOwnProperty.call(info, key);
            if (hasField("cached_count")) runtime.cachedCount = Number(info.cached_count || 0);
            if (hasField("validated_count")) runtime.validatedCount = Number(info.validated_count || 0);
            if (Array.isArray(info.cached_clip_ids)) {
                runtime.cachedClipIds = new Set(info.cached_clip_ids.map(String));
            }
            if (Array.isArray(info.validated_clip_ids)) {
                runtime.validatedClipIds = new Set(info.validated_clip_ids.map(String));
            }
            if (Array.isArray(info.cached_clip_ids)
                && String(runtime.state?.generation_mode || "ref2va") === "ref2va"
                && runtime.state?.motion_context !== false) {
                const returnedOrder = info.cached_clip_ids.map(String);
                runtime.state.causal_lineage = returnedOrder.length
                    ? returnedOrder
                    : (runtime.state.clips || []).slice(0, Number(info.cached_count || 0)).map((clip) => String(clip.id));
            }
            if (Array.isArray(info.computed_indices)) {
                runtime.computedIndices = new Set(
                    info.computed_indices.map((value) => Number(value)).filter((value) => Number.isInteger(value) && value >= 0)
                );
            }
            if (Array.isArray(info.computed_clip_ids)) {
                runtime.computedClipIds = new Set(info.computed_clip_ids.map(String));
            }
            runtime.checkpointActive = Boolean(info.checkpoint_active);
            runtime.checkpointInterrupted = Boolean(info.checkpoint_interrupted);
            runtime.checkpointSnapshotCount = Number(info.checkpoint_snapshot_count || 0);
            if (runtime.checkpointActive || runtime.checkpointInterrupted) {
                // A stopped Full Batch is a completed ComfyUI node execution.
                // With fixed per-clip seeds the visible generation inputs may be
                // byte-identical, so force one harmless native-widget hash change
                // to guarantee the next Queue actually resumes the checkpoint.
                runtime.state.resume_nonce = `${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
                persistExecutionState = true;
            } else if (runtime.state.resume_nonce) {
                // Successful completion no longer needs the transaction nonce.
                runtime.state.resume_nonce = "";
                persistExecutionState = true;
            }
            if (persistExecutionState) {
                updateHidden(this, runtime);
            }
            runtime.continuitySignatures = new Map(
                Object.entries(info?.continuity_signatures || {}).map(([key, value]) => [String(key), String(value || "")]).filter(([, value]) => Boolean(value))
            );
            snapshotModeValidation(runtime);
            runtime.resolvedWidth = Number(info.resolved_width || 0);
            runtime.resolvedHeight = Number(info.resolved_height || 0);
            runtime.resolutionGuide = String(info.resolution_guide || "");
            runtime.guideSourceWidth = Number(info.resolution_guide_width || 0);
            runtime.guideSourceHeight = Number(info.resolution_guide_height || 0);
            runtime.resolutionFallback = Boolean(info.resolution_fallback);
            runtime.resolutionMismatch = Boolean(info.resolution_mismatch);
            if (runtime.resolvedWidth > 0 && runtime.resolvedHeight > 0) {
                // Backend execution is authoritative. After a resolution-change
                // run, this becomes the new baseline for future invalidation.
                runtime.expectedResolution = {
                    width: runtime.resolvedWidth,
                    height: runtime.resolvedHeight,
                };
                runtime.resolutionInvalidated = false;
            }
            runtime.activeClipIndex = -1;
            runtime.activePhase = "idle";
            runtime.interruptRequested = false;
            runtime.interruptRequestBusy = false;
            runtime.statusText = String(info.status || "Ready");
            if (runtime.resolutionMismatch && Number(info.cache_width || 0) > 0) {
                runtime.statusText +=
                    ` | WARNING cache ${Number(info.cache_width)}x${Number(info.cache_height)} differs`;
            }
            // Prompt enhancement (AC5): a prepare/stale/error pass and an approved or
            // Automatic render both carry the read-only proposal payload. A prepare or
            // stale pass has `generated: []` and no resume_nonce, so the seed,
            // checkpoint and persistence branches above stay inert for it.
            // This callback carries no prompt id, so while a prompt-only record is in
            // flight the correlated `executed` listener is the only publisher and a late
            // frame can never be merged under an unrelated record.
            if (Object.keys(info).some((key) => String(key).startsWith("enhancement_"))) {
                applyEnhancementPayload(runtime, info);
            }
            syncResolutionMirror(this, runtime);
            render(this, runtime);
            syncDomHeight(this, runtime, false);
        };
    },
});
