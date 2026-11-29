"""CPU-only tests for the Extender's prompt-regeneration transaction (CA-02 step 03).

Covers the one-shot carrier envelope as the node sees it (carrier refusal before any
credential or record read, the prompt-side refine + continue refusal), the request identity
published in every payload, the prompt-only Manual transaction (prepare, regenerate one,
regenerate all) with compare-and-swap publication and no renderer reachable, the Automatic
admitted-run identity (one fresh full request per distinct token, duplicate delivery and
reconnect silence, the token-less refusal, provider failure without render, and the terminal
replay that answers a superseded or failed token from its retained marker with zero calls and
no render), the action-mode
lazy skip set and its positive control, the ordinary Review-first Queue resolution, and the
no-write-back property of a prompt-only pass.

The node is loaded from source through the AST/namespace pattern of
``tests/test_prompt_enhancement_flow.py`` - copied, not imported, so each behaviour has a
dedicated file.  The provider is a recording transport, the render boundary is a spy
validated against ``inspect.signature(ref2va_independent.run)``, and every fixture is
synthetic: no network, no ComfyUI host, no torch, no GPU, no weights and no user media.
"""

from __future__ import annotations

import ast
import builtins
import hashlib
import inspect
import json
import logging
import math
import re
import sys
import types
from collections.abc import Mapping
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import prompt_enhancement as pe  # noqa: E402
import ref2va_independent as r2  # noqa: E402


OWNER = "owner_regeneration"
SYNTHETIC_KEY = "synthetic-test-credential-never-real"
BRIEF = "BRIEF-MARKER-SYNTHETIC a calm synthetic sunrise"
SYSTEM_PROMPT = "SYSTEM-MARKER-SYNTHETIC write one compact prompt per clip"
MODEL = "model-marker/synthetic-text-model"

# Host constants the extracted helpers receive from their caller (duplicated on purpose:
# the standalone suite never imports the host module).
FPS = 24
MAX_IMAGE_REFS = 9
MAX_VIDEO_REFS = 3
MAX_STANDALONE_AUDIO_REFS = 3
MAX_MIXED_REF_ITEMS = 12
REF_PACK_TYPE = "H3_REF_PACK"
PROMPT_PACK_TYPE = "H3_PROMPT_PACK"
REFS_JSON_VERSION = 2
LOCAL_REFS_VERSION = 1
BUILD = "ca02-regeneration-flow-build"
RETURN_TYPES_LENGTH = 6
EXTENDER_CLASS_NAME = "MiniMaxH3Extender"

# The eleven render-only inputs that became lazy in step 01 (``model`` and ``fl2va_model``
# are the two pre-existing lazy model inputs; all thirteen names are the skip-set subject).
RENDER_ONLY_INPUTS = (
    "clip",
    "vae",
    "audio_vae",
    "ref_video_fps_1",
    "ref_video_audio_1",
    "ref_video_fps_2",
    "ref_video_audio_2",
    "ref_video_fps_3",
    "ref_video_audio_3",
    "sigmas",
    "continue_existing_video",
)

# The eight keywords the orchestrator passes explicitly to ``renderer``; the other ``run()``
# keywords come from the ``render_inputs`` mapping.
RUN_EXPLICIT_KEYWORDS = {
    "owner",
    "clips",
    "active_prompt_pack_signature",
    "prompt_pack_imported",
    "external_prompt_pack",
    "applied_prompts",
    "enhancement_active",
    "resolved_refs",
}

RENDER_INPUT_KEYS = {
    "model",
    "clip",
    "vae",
    "audio_vae",
    "run_mode",
    "width",
    "height",
    "ref_image_size",
    "steps",
    "sampler_name",
    "scheduler",
    "denoise",
    "resolution_mode",
    "megapixels",
    "refs_json",
    "ref_pack",
    "export_profile",
    "kwargs",
    "context_length",
    "audio_context_length",
    "continue_existing_video",
    "continue_video_resize",
    "sigmas",
    "refine_enabled",
    "refine_scale",
    "refine_steps",
    "refine_denoise",
}

# The render-side refine refusal, byte-identical to ``extend()``'s own guard
# (``extender.py:7045-7049``).  The prompt-side refusal must reuse this exact wording.
REFINE_CONTINUE_REFUSAL = (
    "MiniMax H3 Extender 3.0: Latent Refine is not yet available with Clip 0 / "
    "continue_existing_video, because Clip 0 must share the refined output resolution for "
    "final concatenation."
)


# --------------------------------------------------------------------------------------
# AST extraction (the same pattern tests/test_prompt_enhancement_flow.py uses)
# --------------------------------------------------------------------------------------
EXTRACTED_FUNCTIONS = (
    "_ref_id_is_safe",
    "_normalize_ref_descriptor",
    "_normalize_ref_descriptors",
    "_parse_refs_json",
    "_refs_json",
    "_normalize_external_ref_pack",
    "_normalize_media_descriptor",
    "_normalize_local_refs",
    "_local_picture_slot_reservations",
    "_sync_refs_from_ref_pack",
    "_align_frame_count",
    "_duration_to_frames",
    "_select_standalone_audio_refs_for_prompt",
    "_build_standalone_audio_clip_plan",
    "_require_execution_blocker",
    "_enhancement_mode",
    "_enhancement_generation_is_fl2va",
    "_enhancement_scope_error",
    "_enhancement_submitted_link",
    "_enhancement_ref_identity",
    "_enhancement_media_identity",
    "_enhancement_identity_keys",
    "_enhancement_slot_facts",
    "_enhancement_fl2va_facts",
    "_enhancement_fl2va_frame_identity",
    "_enhancement_fl2va_authored_inputs",
    "_enhancement_request_images",
    "_enhancement_load_ref_bytes",
    "_enhancement_scene_request",
    "_enhancement_scene_factory",
    "_enhancement_preflight",
    "_enhancement_accounting_check",
    "_enhancement_cache_fields",
    "_enhancement_base_state",
    "_enhancement_clip_labels",
    "_enhancement_no_work_reason",
    "_enhancement_no_work_message",
    "_enhancement_payload",
    "_enhancement_ui_state",
    "_blocked_result",
    "_enhancement_render_result",
    "_enhancement_render_decision",
    "_auto_admitted",
    "_resolve_enhancement_execution",
    "_resolve_fl2va_enhancement_execution",
    "_extend_enhanced",
)

EXTRACTED_ASSIGNMENTS = (
    "_AUDIO_TAG_RE",
    "_ENHANCEMENT_SCOPE_SUPPORTED",
    "_ENHANCEMENT_FL2VA_SCOPE_SUPPORTED",
    "_ENHANCEMENT_BLOCKED_COUNT",
    "_AUTO_ADMITTED",
    "_AUTO_ADMITTED_MAX_OWNERS",
    "_AUTO_ADMITTED_MAX_TOKENS",
    "_AUTO_TERMINAL_FAILED",
    "_AUTO_TERMINAL_SUPERSEDED",
    "_AUTO_TERMINAL_MARKERS",
)


def module_tree(filename="extender.py"):
    """The parsed module (never imported: the host imports would need torch)."""
    return ast.parse((ROOT / filename).read_text(encoding="utf-8"))


def function_node(tree, name):
    return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)


def method_node(tree, class_name, method_name):
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name)
    return next(
        n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == method_name
    )


def exec_definition(node, namespace, filename="extender.py"):
    exec(compile(ast.Module(body=[node], type_ignores=[]), filename, "exec"), namespace)


def called_name(call):
    """Dotted callee name for ``foo`` / ``obj.foo`` / ``a.b.foo`` calls."""
    func = call.func
    parts = []
    while isinstance(func, ast.Attribute):
        parts.append(func.attr)
        func = func.value
    if isinstance(func, ast.Name):
        parts.append(func.id)
    return ".".join(reversed(parts))


class FakeExecutionBlocker:
    """The injected blocker seam: records its message, exactly like the host class."""

    def __init__(self, message):
        self.message = message

    def __repr__(self):
        return f"<blocker {self.message!r}>"


class RefPackImportRecorder:
    def __init__(self):
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))


def _state_json_stub(
    clips,
    prompt_pack_signature="",
    generation_mode=None,
    motion_context=None,
    continue_existing_video=None,
    continue_video_resize=None,
):
    """Deterministic stand-in for extender._state_json (the harness seam)."""
    return json.dumps(
        {
            "version": 2,
            "clips": clips,
            "generation_mode": generation_mode,
            "motion_context": motion_context,
            "prompt_pack_signature": prompt_pack_signature,
        },
        sort_keys=True,
    )


def _store_external_reference_stub(image, index, existing):
    """A synthetic ref-store write: (descriptor, changed) without touching disk."""
    label = str((image or {}).get("label") or f"pack-{index}")
    return picture(label), True


def build_namespace():
    """Exec the extracted definitions with the real seam and injected collaborators."""
    tree = module_tree()
    namespace = {
        "__builtins__": builtins,
        "Mapping": Mapping,
        "json": json,
        "math": math,
        "re": re,
        "logging": logging,
        "pe": pe,
        "FPS": FPS,
        "MAX_IMAGE_REFS": MAX_IMAGE_REFS,
        "MAX_VIDEO_REFS": MAX_VIDEO_REFS,
        "MAX_STANDALONE_AUDIO_REFS": MAX_STANDALONE_AUDIO_REFS,
        "MAX_MIXED_REF_ITEMS": MAX_MIXED_REF_ITEMS,
        "MAX_REFERENCE_SLOTS": MAX_IMAGE_REFS,
        "REF_PACK_TYPE": REF_PACK_TYPE,
        "PROMPT_PACK_TYPE": PROMPT_PACK_TYPE,
        "REFS_JSON_VERSION": REFS_JSON_VERSION,
        "LOCAL_REFS_VERSION": LOCAL_REFS_VERSION,
        "CONTINUE_VIDEO_VERSION": 1,
        "DEFAULT_DURATION": 10.0,
        "DEFAULT_SEED_MAX": (1 << 53) - 1,
        "DEFAULT_MEGAPIXELS": 0.40,
        "CANVAS_MULTIPLE": 32,
        "MAX_RESOLUTION": 4096,
        "BUILD": BUILD,
        "_LOG": logging.getLogger("ca02-regeneration-flow-tests"),
        "_ExecutionBlocker": FakeExecutionBlocker,
        # The real stdlib-only conditioning seam, bound under the names extender.py uses.
        "_ref2va_readonly_audio_plan": r2.readonly_audio_plan,
        "_ref2va_slot_assignment": r2.resolve_clip_slot_assignment,
        "_ref2va_media_accounting": r2.clip_media_accounting,
        "_ref2va_preflight_media": r2.preflight_enabled_media,
        "_ref2va_assert_media_limit": r2.assert_clip_media_limit,
        "_ref2va_shared_video_signature": r2.shared_video_signature,
        # Injected collaborators the enabled path may reach.
        "_state_json": _state_json_stub,
        "_store_external_reference": _store_external_reference_stub,
        "_send_extender_ref_pack_import": RefPackImportRecorder(),
        "_ref_path": lambda asset_id: (_ for _ in ()).throw(
            AssertionError("the real ref store is not read by these tests")
        ),
    }
    nodes = [
        n
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name in EXTRACTED_FUNCTIONS
    ]
    present = {n.name for n in nodes}
    for name in sorted(set(EXTRACTED_FUNCTIONS) - present):
        # A missing module-level definition is a hard, readable failure instead of a
        # NameError buried inside a scenario.
        namespace[name] = _absent_function(name)
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if any(
            isinstance(target, ast.Name) and target.id in EXTRACTED_ASSIGNMENTS
            for target in node.targets
        ):
            exec_definition(node, namespace)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "extender.py", "exec"), namespace)
    return namespace


def _absent_function(name):
    def _absent(*args, **kwargs):
        raise AssertionError(f"extender.py is missing the module-level function {name}")

    return _absent


NS = build_namespace()
_extend_enhanced = NS["_extend_enhanced"]
_resolve_enhancement_execution = NS["_resolve_enhancement_execution"]
_enhancement_scope_error = NS["_enhancement_scope_error"]


# --------------------------------------------------------------------------------------
# the lazy hook, compiled without the host (step 01's seam, extended by step 03)
# --------------------------------------------------------------------------------------
class LazyUnconnected:
    """Stand-in for ``extender._LAZY_UNCONNECTED``."""

    def __repr__(self):
        return "<unconnected>"


def normalize_generation_mode(value):
    """The real pure helper, AST-extracted from ``fl2va_engine.py``."""
    node = function_node(module_tree("fl2va_engine.py"), "normalize_mode")
    namespace = {"__builtins__": builtins}
    exec_definition(node, namespace, "fl2va_engine.py")
    return namespace["normalize_mode"](value)


_COMPILED_LAZY_HOOK = None


def lazy_hook():
    """``(check_lazy_status, sentinel)``: the real hook compiled without the host."""
    global _COMPILED_LAZY_HOOK
    if _COMPILED_LAZY_HOOK is None:
        sentinel = LazyUnconnected()
        node = method_node(module_tree(), EXTENDER_CLASS_NAME, "check_lazy_status")
        assert isinstance(node, ast.FunctionDef)
        node.decorator_list = []
        namespace = {
            "__builtins__": builtins,
            "_LAZY_UNCONNECTED": sentinel,
            "_normalize_generation_mode": normalize_generation_mode,
            "pe": pe,
        }
        exec_definition(node, namespace)
        _COMPILED_LAZY_HOOK = (namespace["check_lazy_status"], sentinel)
    return _COMPILED_LAZY_HOOK


def absent():
    """The hook's own ``_LAZY_UNCONNECTED`` sentinel (an unconnected input)."""
    return lazy_hook()[1]


def lazy_call(carrier, *, render_only=None, model=None):
    """Call the hook with the eleven render-only inputs and the model set as given.

    ``None`` means linked-but-unresolved; ``absent()`` means the name is not a link in the
    submitted prompt (the host would raise for a requested name it never sent).
    """
    check, sentinel = lazy_hook()
    values = {name: render_only for name in RENDER_ONLY_INPUTS}
    return check(
        types.SimpleNamespace(),
        generation_mode="ref2va",
        model=model,
        fl2va_model=sentinel,
        enhancement_approval=carrier,
        **values,
    )


# --------------------------------------------------------------------------------------
# synthetic fixtures
# --------------------------------------------------------------------------------------
def content_id(label):
    """A stable 64-hex content identity, like a stored reference id."""
    return hashlib.sha256(str(label).encode("utf-8")).hexdigest()


def picture(label):
    return {
        "id": content_id(label),
        "source_id": content_id(label),
        "original_name": f"{label}.png",
        "width": 64,
        "height": 64,
        "size_bytes": 32,
        "saturation": 100.0,
        "contrast": 100.0,
        "brightness": 100.0,
    }


def media(label, kind="video"):
    return {
        "id": content_id(label),
        "kind": kind,
        "original_name": f"{label}.{kind}",
        "size_bytes": 32,
        "duration": 1.0,
        "width": 64,
        "height": 64,
        "fps": 24.0,
        "frame_count": 24,
        "has_audio": False,
        "video_codec": "",
        "audio_codec": "",
    }


def shared_refs(*labels):
    slots = [None] * MAX_IMAGE_REFS
    for index, label in enumerate(labels, start=1):
        if label is not None:
            slots[index - 1] = picture(label)
    return slots


def refs_json(*labels):
    return json.dumps(
        {"version": REFS_JSON_VERSION, "refs": shared_refs(*labels)},
        separators=(",", ":"),
        sort_keys=True,
    )


def local_refs(images=(), videos=(), audios=()):
    return {
        "version": LOCAL_REFS_VERSION,
        "images": [{"slot": slot, "ref": picture(label)} for slot, label in images],
        "videos": [{"slot": slot, "media": media(label, "video")} for slot, label in videos],
        "audios": [{"slot": slot, "media": media(label, "audio")} for slot, label in audios],
    }


def make_clip(
    clip_id,
    *,
    name=None,
    prompt="",
    duration=1.0,
    seed=7,
    seed_mode="fixed",
    validated=False,
    local=None,
):
    """One already-normalized clip dict (the shape ``_parse_clips_json`` produces)."""
    return {
        "id": clip_id,
        "name": clip_id.upper() if name is None else name,
        "prompt": prompt,
        "seed": seed,
        "seed_mode": seed_mode,
        "duration": duration,
        "validated": bool(validated),
        "color_adjustment": {},
        "loras": [],
        "local_refs": local or local_refs(),
        "first_frame": None,
        "last_frame": None,
        "guides": [],
        "first_source": "manual",
    }


def action_carrier(kind, scope=pe.SCOPE_ALL, nonce="nonce-1"):
    """The Manual prompt-only action envelope the client writes before a submission."""
    return json.dumps({"kind": kind, "scope": scope, "nonce": nonce})


def auto_carrier(token):
    """The Automatic Run envelope: one fresh token per deliberate Run."""
    return json.dumps({"kind": "auto", "token": token})


def submitted_graph(inputs=None, owner=OWNER):
    """The hidden PROMPT graph the host hands the node, reduced to the Extender node."""
    return {str(owner): {"class_type": EXTENDER_CLASS_NAME, "inputs": dict(inputs or {})}}


def requested_ids_from_body(body):
    """The requested clip ids the provider request names (the plan's own manifest line)."""
    payload = json.loads(body.decode("utf-8"))
    parts = payload["messages"][1]["content"]
    text = next(part["text"] for part in parts if part.get("type") == "text")
    for line in text.splitlines():
        if line.startswith("Requested clip ids"):
            value = line.split(":", 1)[1].strip()
            if not value or value == "(none)":
                return []
            return [item.strip() for item in value.split(",") if item.strip()]
    raise AssertionError("the request body carried no requested-clip-ids line")


def chat_answer(prompts):
    content = json.dumps(
        {"prompts": [{"clip_id": clip_id, "prompt": prompt} for clip_id, prompt in prompts]}
    )
    return json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")


def truncated_answer(prompts, finish_reason="length"):
    """A 200 body whose entries JSON is complete but whose completion is explicitly cut."""
    content = json.dumps(
        {"prompts": [{"clip_id": clip_id, "prompt": prompt} for clip_id, prompt in prompts]}
    )
    return json.dumps(
        {
            "choices": [
                {
                    "finish_reason": finish_reason,
                    "message": {"content": content},
                }
            ]
        }
    ).encode("utf-8")


class RecordingTransport:
    """The one fake provider boundary: records every call and answers deterministically."""

    def __init__(self, prompt_for=None, on_call=None):
        self.calls = []
        self.prompt_for = prompt_for or (
            lambda clip_id: f"Enhanced synthetic prompt for {clip_id}."
        )
        self.failure = None
        self.on_call = on_call

    def __call__(self, url, headers, body, timeout):
        ids = requested_ids_from_body(body)
        self.calls.append(
            {
                "url": url,
                "headers": dict(headers),
                "body": bytes(body),
                "timeout": float(timeout),
                "ids": ids,
            }
        )
        if self.on_call is not None:
            self.on_call()
        if self.failure is not None:
            failure = self.failure
            self.failure = None
            if isinstance(failure, Exception):
                raise failure
            return failure
        return 200, chat_answer([(clip_id, self.prompt_for(clip_id)) for clip_id in ids])


class ExplodingTransport:
    """A transport that must never be called (the zero-call oracle)."""

    def __init__(self):
        self.calls = []

    def __call__(self, url, headers, body, timeout):
        self.calls.append(url)
        raise AssertionError("no provider call may happen on this path")


class _FakeFrame:
    """One synthetic frame exposing the ``tobytes()`` the shared-video identity hashes."""

    def __init__(self, label):
        self._label = label

    def tobytes(self):
        return self._label.encode("utf-8")


class FakeVideoBatch:
    """A tensor-like IMAGE batch (shape/dtype + indexable frames), no torch involved."""

    def __init__(self, label, frames=3):
        self.shape = (frames, 2, 2, 3)
        self.dtype = "float32"
        self.label = str(label)

    def __getitem__(self, index):
        return _FakeFrame(f"{self.label}-frame-{int(index)}")


class RaisingEnv(dict):
    """An environment mapping that fails the moment the credential is read."""

    def get(self, *args, **kwargs):
        raise AssertionError("the credential must not be read on this path")

    def __getitem__(self, key):
        raise AssertionError("the credential must not be read on this path")

    def __contains__(self, key):
        raise AssertionError("the credential must not be read on this path")


class ExplodingCacheRoot:
    """A cache root whose mere path resolution fails: no record read may precede it."""

    def __fspath__(self):
        raise AssertionError("the proposal record must not be read on this path")


def render_inputs(kwargs_bundle):
    """The exact 27-key mapping ``extend()`` builds (values are inert test doubles)."""
    return {
        "model": "H3-MODEL",
        "clip": "H3-CLIP",
        "vae": "H3-VAE",
        "audio_vae": "H3-AUDIO-VAE",
        "run_mode": "full_batch",
        "width": 64,
        "height": 64,
        "ref_image_size": "match",
        "steps": 4,
        "sampler_name": "euler",
        "scheduler": "simple",
        "denoise": 1.0,
        "resolution_mode": "manual",
        "megapixels": 0.40,
        "refs_json": "{}",
        "ref_pack": None,
        "export_profile": {"codec": "h264", "crf": 18, "preset": "medium"},
        "kwargs": kwargs_bundle,
        "context_length": "22",
        "audio_context_length": 0,
        "continue_existing_video": None,
        "continue_video_resize": None,
        "sigmas": None,
        "refine_enabled": False,
        "refine_scale": 1.5,
        "refine_steps": 4,
        "refine_denoise": 0.30,
    }


def _assert_spy_kwargs(kwargs):
    """The render spy's own contract: a keyword set ``run()`` can actually accept."""
    parameters = list(inspect.signature(r2.run).parameters.values())[1:]
    accepted = {parameter.name for parameter in parameters}
    required = {
        parameter.name
        for parameter in parameters
        if parameter.default is inspect.Parameter.empty
    }
    provided = set(kwargs)
    missing = required - provided
    unknown = provided - accepted
    assert not missing, f"the renderer call omits required keyword(s): {sorted(missing)}"
    assert not unknown, f"the renderer call passes unknown keyword(s): {sorted(unknown)}"


class RenderSpy:
    """The render boundary: validates the handoff and returns a plausible render result."""

    def __init__(self):
        self.calls = []

    def __call__(self, extender_instance, **kwargs):
        _assert_spy_kwargs(kwargs)
        self.calls.append((extender_instance, dict(kwargs)))
        clips = kwargs.get("clips") or []
        state = {
            "generation_mode": "ref2va",
            "motion_context": False,
            "clips_json": json.dumps({"version": 2, "clips": clips}, sort_keys=True),
            "clip_count": len(clips),
            "cached_count": 0,
            "validated_count": 0,
            "generated": [],
            "status": "Ref2VA independent full_batch | synthetic render",
            "resolved_width": 64,
            "resolved_height": 64,
            "resolution_mode": "manual",
            "megapixels": 0.40,
            "refs_json": kwargs.get("refs_json") or "{}",
        }
        return {
            "ui": {"h3_extender_state": [state]},
            "result": ("cache-handle", len(clips), 0, "synthetic render", 0.0, BUILD),
        }


class Scene:
    """One enabled-mode queue scenario with its own cache root and fake boundaries."""

    def __init__(
        self,
        root,
        clips,
        *,
        refs=(),
        extra_inputs=None,
        brief=None,
        system_prompt=None,
        model=None,
    ):
        self.cache = Path(root) / "cache"
        self.clips = list(clips)
        self.refs_json = refs_json(*refs)
        self.extra_inputs = dict(extra_inputs or {})
        self.brief = BRIEF if brief is None else brief
        self.system_prompt = SYSTEM_PROMPT if system_prompt is None else system_prompt
        self.model = MODEL if model is None else model
        self.transport = RecordingTransport()
        self.renderer = RenderSpy()
        self.ref_pack_imports = NS["_send_extender_ref_pack_import"]
        self.image_loads = []

    # -- assertion helpers -----------------------------------------------------------
    def record_path(self):
        return pe.proposal_root(self.cache) / (pe.record_stem(OWNER) + ".json")

    def record_bytes(self):
        return self.record_path().read_bytes()

    def record_files(self):
        root = pe.proposal_root(self.cache)
        if not root.exists():
            return []
        return sorted(item.name for item in root.glob("*.json"))

    def stored(self):
        return pe.read_proposal(self.cache, OWNER)

    def state(self, result):
        return result["ui"]["h3_extender_state"][0]

    def image_loader(self, asset_id):
        self.image_loads.append(asset_id)
        return b"synthetic-png-bytes-" + asset_id.encode("ascii")[:8]

    # -- the one call site -----------------------------------------------------------
    def call(
        self,
        *,
        mode="review_first",
        approval="",
        prompt=None,
        refine_enabled=False,
        brief=None,
        system_prompt=None,
        model=None,
        refresh_revision=None,
        refs_json=None,
        clips=None,
        manifest=None,
        env=None,
        transport=None,
        generation_mode="ref2va",
        motion_context=False,
        run_mode="full_batch",
        prompt_pack_connected=False,
    ):
        bundle = dict(self.extra_inputs)
        return _extend_enhanced(
            extender_instance=object(),
            mode=mode,
            owner=OWNER,
            clips=self.clips if clips is None else clips,
            generation_mode=generation_mode,
            motion_context=motion_context,
            run_mode=run_mode,
            prompt_pack_connected=prompt_pack_connected,
            refs_json=self.refs_json if refs_json is None else refs_json,
            ref_pack=None,
            kwargs=bundle,
            brief=self.brief if brief is None else brief,
            system_prompt=(
                self.system_prompt if system_prompt is None else system_prompt
            ),
            model=self.model if model is None else model,
            refresh_revision=0 if refresh_revision is None else refresh_revision,
            approval=approval,
            prompt=prompt,
            refine_enabled=refine_enabled,
            cache_root=self.cache,
            manifest={} if manifest is None else manifest,
            render_inputs=render_inputs(bundle),
            renderer=self.renderer,
            blocker=FakeExecutionBlocker,
            image_loader=self.image_loader,
            transport=self.transport if transport is None else transport,
            env={"OPENAI_API_KEY": SYNTHETIC_KEY} if env is None else env,
        )


class ExtendHarness:
    """``extend()`` itself, compiled with inert host collaborators (the submission entry)."""

    def __init__(self, root, clips):
        self.cache = Path(root) / "cache"
        self.clips = [dict(clip) for clip in clips]
        self.provider_calls = []
        self.scenes = []
        self.renderer_calls = []
        self.ref_pack_imports = NS["_send_extender_ref_pack_import"]
        self.ref_pack_imports.calls.clear()
        self.image_loads = []
        self.namespace = self._build()

    def request_proposal(self, scene, requested_ids, *, transport=None, env=None, timeout=None):
        """The one provider seam replacement: records the request, answers synthetic text."""
        self.provider_calls.append([str(clip_id) for clip_id in requested_ids])
        self.scenes.append(scene)
        return tuple(
            pe.ProposalEntry(clip_id=str(clip_id), prompt=f"Enhanced for {clip_id}.")
            for clip_id in requested_ids
        )

    def _build(self):
        namespace = dict(NS)

        def renderer(extender_instance, **kwargs):
            _assert_spy_kwargs(kwargs)
            self.renderer_calls.append((extender_instance, dict(kwargs)))
            return {"ui": {"h3_extender_state": [{"status": "synthetic render"}]}, "result": ()}

        def load_ref_bytes(asset_id):
            self.image_loads.append(asset_id)
            return b"synthetic-png-bytes-" + to_bytes(asset_id)

        namespace.update(
            {
                "_normalize_generation_mode": normalize_generation_mode,
                "_resolve_sample_sigmas": lambda external, denoise: None,
                "_continue_video_from_native_input": lambda video: None,
                "_continue_video_from_state": lambda value: None,
                "_continue_resize_from_state": lambda value: {"mode": "original"},
                "_prompt_pack_signature_from_state": lambda value: "",
                "_parse_clips_json": (
                    lambda value, generation_mode="ref2va", motion_context=True: [
                        dict(clip) for clip in self.clips
                    ]
                ),
                "_normalize_external_prompt_pack": lambda value: None,
                "_final_decode_profile_from_prompt": (
                    lambda prompt, owner: {
                        "codec": "h264",
                        "crf": 18,
                        "preset": "medium",
                    }
                ),
                "_ensure_cache_root": lambda: self.cache,
                "_ref2va_cache_state": lambda owner: {},
                "_run_ref2va_independent": renderer,
                "_require_execution_blocker": lambda: FakeExecutionBlocker,
                "_enhancement_load_ref_bytes": load_ref_bytes,
                "_ref_path": lambda asset_id: Path("synthetic") / str(asset_id),
            }
        )
        node = method_node(module_tree(), EXTENDER_CLASS_NAME, "extend")
        node.decorator_list = []
        exec_definition(node, namespace)
        return namespace

    def call(
        self,
        *,
        mode="review_first",
        approval="",
        ref_pack=None,
        prompt=None,
        refine_enabled=False,
        extra_inputs=None,
    ):
        return self.namespace["extend"](
            types.SimpleNamespace(),
            model="H3-MODEL",
            clip="H3-CLIP",
            vae="H3-VAE",
            run_mode="full_batch",
            width=64,
            height=64,
            ref_image_size="match",
            steps=4,
            sampler_name="euler",
            scheduler="simple",
            denoise=1.0,
            context_length="22",
            audio_context_length=0,
            clips_json="[]",
            resolution_mode="manual",
            megapixels=0.40,
            refs_json=refs_json("alpha"),
            generation_mode="ref2va",
            motion_context=False,
            refine_enabled=refine_enabled,
            unique_id=OWNER,
            prompt=prompt,
            enhancement_mode=mode,
            scene_brief=BRIEF,
            enhancement_system_prompt=SYSTEM_PROMPT,
            enhancement_model=MODEL,
            enhancement_refresh=0,
            enhancement_approval=approval,
            ref_pack=ref_pack,
            **dict(extra_inputs or {}),
        )


def to_bytes(value):
    """A deterministic short byte string for one synthetic asset identity."""
    return hashlib.sha256(str(value).encode("ascii")).hexdigest()[:8].encode("ascii")


def payload_strings(value):
    """Every string nested anywhere in a payload (for the privacy assertions)."""
    found = []
    if isinstance(value, str):
        found.append(value)
    elif isinstance(value, Mapping):
        for key, item in value.items():
            found.extend(payload_strings(key))
            found.extend(payload_strings(item))
    elif isinstance(value, (list, tuple)):
        for item in value:
            found.extend(payload_strings(item))
    return found


def class_attribute(node, name):
    """The value node of one class-level ``NAME = value`` assignment."""
    for statement in node.body:
        if not isinstance(statement, ast.Assign):
            continue
        for target in statement.targets:
            if isinstance(target, ast.Name) and target.id == name:
                return statement.value
    raise AssertionError(f"{node.name} declares no class attribute {name}")


def prepare_record(scene, nonce="nonce-prepare"):
    """A current, complete stored proposal produced through the prepare action."""
    result = scene.call(mode="review_first", approval=action_carrier("prepare", pe.SCOPE_ALL, nonce))
    assert result["ui"], "the prepare action must deliver its UI payload"
    return result


# --------------------------------------------------------------------------------------
# scenario 1: the carrier refusal is free (no credential, no record, no request)
# --------------------------------------------------------------------------------------
MALFORMED_CARRIERS = (
    json.dumps({"kind": "unknown", "nonce": "nonce-1"}),
    json.dumps({"kind": "prepare", "scope": pe.SCOPE_ALL}),
    "neither-a-digest-nor-json",
    "a" * (pe.MAX_CARRIER_CHARS + 1),
)


@pytest.mark.parametrize(
    "carrier",
    MALFORMED_CARRIERS,
    ids=("unknown-kind", "missing-nonce", "not-a-carrier", "over-long"),
)
def test_a_malformed_carrier_is_refused_before_any_work(tmp_path, carrier):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))
    with pytest.raises(pe.ConfigurationError) as info:
        scene.call(mode="review_first", approval=carrier, env=RaisingEnv())
    assert info.value.category == "carrier"
    assert carrier not in info.value.message
    assert scene.transport.calls == []
    assert scene.renderer.calls == []
    assert scene.record_files() == []


def test_the_carrier_refusal_precedes_the_record_read():
    """A cache root whose path resolution fails proves the refusal happens first."""
    scene = Scene(Path(ROOT) / "unused-cache", [make_clip("clip1")], refs=("alpha",))
    with pytest.raises(pe.ConfigurationError) as info:
        _extend_enhanced(
            extender_instance=object(),
            mode="review_first",
            owner=OWNER,
            clips=[make_clip("clip1")],
            generation_mode="ref2va",
            motion_context=False,
            run_mode="full_batch",
            prompt_pack_connected=False,
            refs_json=refs_json("alpha"),
            ref_pack=None,
            kwargs={},
            brief=BRIEF,
            system_prompt=SYSTEM_PROMPT,
            model=MODEL,
            refresh_revision=0,
            approval="{}",
            prompt=None,
            refine_enabled=False,
            cache_root=ExplodingCacheRoot(),
            manifest={},
            render_inputs=render_inputs({}),
            renderer=scene.renderer,
            blocker=FakeExecutionBlocker,
            image_loader=scene.image_loader,
            transport=scene.transport,
            env=RaisingEnv(),
        )
    assert info.value.category == "carrier"
    assert scene.transport.calls == []


# --------------------------------------------------------------------------------------
# scenario 2: the first-use prepare publishes and renders nothing
# --------------------------------------------------------------------------------------
def test_first_use_prepare_requests_once_and_renders_nothing(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    result = scene.call(
        mode="review_first", approval=action_carrier("prepare", pe.SCOPE_ALL, "nonce-prepare")
    )

    assert len(scene.transport.calls) == 1
    assert scene.transport.calls[0]["ids"] == ["clip1", "clip2"]
    stored = scene.stored()
    assert stored is not None
    assert [entry.clip_id for entry in stored.entries] == ["clip1", "clip2"]

    state = scene.state(result)
    assert state["enhancement_status"] == "ready"
    assert [row["clip_id"] for row in state["enhancement_entries"]] == ["clip1", "clip2"]
    assert state["enhancement_request_id"] == "nonce-prepare"
    assert state["enhancement_identity"] == stored.identity

    # The blocker occupies every output position: the downstream Final Decode cannot run and
    # the node never surfaces as ``execution_error``.
    assert scene.renderer.calls == []
    assert "execution_error" not in result
    assert len(result["result"]) == RETURN_TYPES_LENGTH == 6
    assert all(isinstance(item, FakeExecutionBlocker) for item in result["result"])
    assert all(item.message is None for item in result["result"])
    # The Extender stays a non-output node.
    cls = next(
        node
        for node in module_tree().body
        if isinstance(node, ast.ClassDef) and node.name == EXTENDER_CLASS_NAME
    )
    output_node = class_attribute(cls, "OUTPUT_NODE")
    assert isinstance(output_node, ast.Constant) and output_node.value is False


# --------------------------------------------------------------------------------------
# scenario 3: a prepare over a current record is a zero-call ready pass
# --------------------------------------------------------------------------------------
def test_prepare_over_a_current_record_makes_no_call_and_reads_no_bytes(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    first = prepare_record(scene, "nonce-first")
    assert len(scene.transport.calls) == 1
    stored_before = scene.record_bytes()
    revealed = [
        row for row in scene.state(first)["enhancement_entries"]
    ]
    loads_before = list(scene.image_loads)

    second = scene.call(
        mode="review_first", approval=action_carrier("prepare", pe.SCOPE_ALL, "nonce-second")
    )

    assert len(scene.transport.calls) == 1
    assert scene.image_loads == loads_before, "the scene factory must not be called"
    assert scene.record_bytes() == stored_before
    state = scene.state(second)
    assert state["enhancement_status"] == "ready"
    assert state["enhancement_entries"] == revealed
    assert state["enhancement_request_id"] == "nonce-second"
    assert scene.renderer.calls == []


# --------------------------------------------------------------------------------------
# scenario 3b: an ordinary submission carries an empty request identity
# --------------------------------------------------------------------------------------
def test_an_ordinary_submission_carries_an_empty_request_identity(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))
    result = scene.call(mode="review_first")  # no carrier: the ordinary cacheable Queue
    state = scene.state(result)
    assert state["enhancement_status"] == "ready"
    assert state["enhancement_request_id"] == ""
    assert len(scene.transport.calls) == 1


# --------------------------------------------------------------------------------------
# scenario 4: regenerate all requests every eligible clip and rotates the identity
# --------------------------------------------------------------------------------------
def test_regenerate_all_requests_every_eligible_clip(tmp_path):
    scene = Scene(
        tmp_path,
        [make_clip("clip1"), make_clip("clip2"), make_clip("clip3", validated=True)],
        refs=("alpha",),
    )
    scene.transport.prompt_for = lambda clip_id: f"First pass for {clip_id}."
    first = prepare_record(scene, "nonce-first")
    old_identity = scene.state(first)["enhancement_identity"]
    assert scene.transport.calls[0]["ids"] == ["clip1", "clip2"]

    scene.transport.prompt_for = lambda clip_id: f"Second pass for {clip_id}."
    result = scene.call(
        mode="review_first", approval=action_carrier("regenerate", pe.SCOPE_ALL, "nonce-all")
    )

    assert len(scene.transport.calls) == 2
    assert scene.transport.calls[1]["ids"] == ["clip1", "clip2"]
    stored = scene.stored()
    assert [entry.prompt for entry in stored.entries] == [
        "Second pass for clip1.",
        "Second pass for clip2.",
    ]
    state = scene.state(result)
    assert state["enhancement_identity"] != old_identity
    assert state["enhancement_request_id"] == "nonce-all"
    assert scene.renderer.calls == []


# --------------------------------------------------------------------------------------
# scenario 4b: regenerate all over an all-validated set keeps the reviewed proposal
# --------------------------------------------------------------------------------------
def test_regenerate_all_over_an_all_validated_set_keeps_the_record(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    first = prepare_record(scene, "nonce-first")
    identity = scene.state(first)["enhancement_identity"]
    before = scene.record_bytes()
    revealed = list(scene.state(first)["enhancement_entries"])
    assert [row["clip_id"] for row in revealed] == ["clip1", "clip2"]
    assert len(scene.transport.calls) == 1

    # Every clip is Validated, so the eligible set is empty: nothing to regenerate.
    all_validated = [make_clip("clip1", validated=True), make_clip("clip2", validated=True)]
    result = scene.call(
        mode="review_first",
        clips=all_validated,
        approval=action_carrier("regenerate", pe.SCOPE_ALL, "nonce-all"),
    )

    # No request was made and nothing was published: the record is byte-identical.
    assert len(scene.transport.calls) == 1
    assert scene.record_bytes() == before
    stored = scene.stored()
    assert stored.identity == identity
    assert [entry.clip_id for entry in stored.entries] == ["clip1", "clip2"]

    # The payload is the bounded explanation, not an error and not an empty proposal.
    state = scene.state(result)
    assert state["enhancement_status"] == "ready"
    assert state["enhancement_identity"] == identity
    assert state["enhancement_entries"] == revealed
    assert state["enhancement_request_id"] == "nonce-all"
    assert "Validated" in state["enhancement_message"]
    assert 0 < len(state["enhancement_message"]) <= 400
    assert scene.renderer.calls == []

    # The kept proposal still approves and renders its exact reviewed text.
    approved = scene.call(mode="review_first", clips=all_validated, approval=identity)
    assert len(scene.transport.calls) == 1
    assert len(scene.renderer.calls) == 1
    assert scene.renderer.calls[0][1]["applied_prompts"] == {
        "clip1": revealed[0]["prompt"],
        "clip2": revealed[1]["prompt"],
    }
    assert scene.state(approved)["enhancement_status"] == "done"


# --------------------------------------------------------------------------------------
# scenario 4c: a no-write pass over a moved base reports the kept proposal as out of date
# --------------------------------------------------------------------------------------
def test_a_no_write_pass_over_a_moved_base_reports_the_kept_record_as_out_of_date(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    first = prepare_record(scene, "nonce-first")
    identity = scene.state(first)["enhancement_identity"]
    before = scene.record_bytes()
    reviewed = list(scene.state(first)["enhancement_entries"])
    assert [row["clip_id"] for row in reviewed] == ["clip1", "clip2"]
    assert len(scene.transport.calls) == 1

    # Nothing is eligible (every clip is Validated), so nothing may be requested or
    # published - and the brief changed, so the kept record no longer matches this base.
    all_validated = [make_clip("clip1", validated=True), make_clip("clip2", validated=True)]
    moved_brief = BRIEF + " with a changed camera direction"
    result = scene.call(
        mode="review_first",
        clips=all_validated,
        brief=moved_brief,
        approval=action_carrier("prepare", pe.SCOPE_ALL, "nonce-moved"),
    )

    assert len(scene.transport.calls) == 1
    assert scene.record_bytes() == before
    assert scene.renderer.calls == []
    state = scene.state(result)
    assert state["enhancement_status"] != "ready", "an out-of-date kept proposal is never ready"
    assert state["enhancement_status"] == "stale"
    assert state["enhancement_change_categories"] == [pe.CHANGE_BRIEF]
    assert state["enhancement_identity"] == identity
    assert state["enhancement_entries"] == reviewed, "the reviewed text stays available"
    assert state["enhancement_request_id"] == "nonce-moved"
    assert "out of date" in state["enhancement_message"].lower()
    assert "brief" in state["enhancement_message"]
    assert 0 < len(state["enhancement_message"]) <= 400

    # Approving that kept identity is refused as stale with the same category and no render,
    # which is exactly the refusal the payload now warns about.
    refused = scene.call(
        mode="review_first", clips=all_validated, brief=moved_brief, approval=identity
    )
    assert len(scene.transport.calls) == 1
    assert scene.renderer.calls == []
    refused_state = scene.state(refused)
    assert refused_state["enhancement_status"] == "stale"
    assert refused_state["enhancement_change_categories"] == [pe.CHANGE_BRIEF]


# --------------------------------------------------------------------------------------
# scenario 4d: an empty-eligible pass over a timeline with no clips names the empty timeline
# --------------------------------------------------------------------------------------
def test_a_no_work_pass_over_a_timeline_with_no_clips_names_the_empty_timeline(tmp_path):
    scene = Scene(tmp_path, [], refs=())
    result = scene.call(
        mode="review_first", approval=action_carrier("prepare", pe.SCOPE_ALL, "nonce-empty")
    )

    assert scene.transport.calls == []
    assert scene.renderer.calls == []
    state = scene.state(result)
    assert state["enhancement_status"] == "ready"
    assert state["enhancement_entries"] == []
    assert "no clips" in state["enhancement_message"]
    assert "Validated" not in state["enhancement_message"]
    assert "Un-validate" not in state["enhancement_message"]
    assert 0 < len(state["enhancement_message"]) <= 400


# --------------------------------------------------------------------------------------
# scenario 4e: an ordinary Queue over a moved base keeps the reviewed record (R2-B1 class)
# --------------------------------------------------------------------------------------
def test_an_ordinary_queue_over_a_moved_base_keeps_the_reviewed_record(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    first = prepare_record(scene, "nonce-first")
    identity = scene.state(first)["enhancement_identity"]
    before = scene.record_bytes()
    reviewed = list(scene.state(first)["enhancement_entries"])

    # The ordinary Review-first Queue (no carrier, no approval) over an all-validated timeline
    # whose brief moved: nothing is eligible, so nothing may be requested or published.
    all_validated = [make_clip("clip1", validated=True), make_clip("clip2", validated=True)]
    result = scene.call(
        mode="review_first", clips=all_validated, brief=BRIEF + " changed direction"
    )

    assert len(scene.transport.calls) == 1
    assert scene.record_bytes() == before, "the reviewed record is kept byte-identically"
    stored = scene.stored()
    assert stored.identity == identity
    assert [entry.clip_id for entry in stored.entries] == ["clip1", "clip2"]
    assert scene.renderer.calls == []

    # The payload is the bounded out-of-date explanation with the kept text, never `ready`.
    state = scene.state(result)
    assert state["enhancement_status"] == "stale"
    assert state["enhancement_change_categories"] == [pe.CHANGE_BRIEF]
    assert state["enhancement_identity"] == identity
    assert state["enhancement_entries"] == reviewed
    assert state["enhancement_request_id"] == ""
    assert "out of date" in state["enhancement_message"].lower()
    assert 0 < len(state["enhancement_message"]) <= 400


# --------------------------------------------------------------------------------------
# scenario 5: regenerate one clip preserves its peer and the new identity renders it
# --------------------------------------------------------------------------------------
def test_regenerate_one_clip_preserves_peers_and_rotates_the_identity(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    scene.transport.prompt_for = lambda clip_id: f"First pass for {clip_id}."
    first = prepare_record(scene, "nonce-first")
    old_identity = scene.state(first)["enhancement_identity"]
    before = scene.stored()

    scene.transport.prompt_for = lambda clip_id: f"Second pass for {clip_id}."
    result = scene.call(
        mode="review_first", approval=action_carrier("regenerate", "clip2", "nonce-one")
    )

    assert len(scene.transport.calls) == 2
    assert scene.transport.calls[1]["ids"] == ["clip2"]
    after = scene.stored()
    assert after.identity != old_identity
    assert after.entries[0] == before.entries[0], "the peer entry must stay byte-identical"
    assert after.entries[1].prompt == "Second pass for clip2."
    assert [row["prompt"] for row in scene.state(result)["enhancement_entries"]] == [
        before.entries[0].prompt,
        "Second pass for clip2.",
    ]
    assert scene.state(result)["enhancement_request_id"] == "nonce-one"
    assert scene.renderer.calls == []

    # The replaced identity no longer starts a generation; the new one does so for free.
    assert not pe.approval_matches(after, old_identity)
    assert pe.approval_matches(after, after.identity)
    rendered = scene.call(mode="review_first", approval=after.identity)
    assert len(scene.transport.calls) == 2
    assert len(scene.renderer.calls) == 1
    assert scene.renderer.calls[0][1]["applied_prompts"] == {
        "clip1": before.entries[0].prompt,
        "clip2": "Second pass for clip2.",
    }
    assert scene.state(rendered)["enhancement_request_id"] == ""


# --------------------------------------------------------------------------------------
# scenario 6: a one-clip regeneration refuses an unusable base
# --------------------------------------------------------------------------------------
def test_one_clip_regeneration_refuses_an_unusable_base(tmp_path):
    # (a) No current record.
    empty = Scene(tmp_path / "none", [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    with pytest.raises(pe.ValidationError) as info:
        empty.call(
            mode="review_first", approval=action_carrier("regenerate", "clip2", "nonce-one")
        )
    assert "current, complete proposal" in info.value.message
    assert empty.transport.calls == []
    assert empty.stored() is None

    # (b) A stale record (the base moved after the proposal was stored).
    stale = Scene(tmp_path / "stale", [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    prepare_record(stale, "nonce-first")
    stale_bytes = stale.record_bytes()
    with pytest.raises(pe.ValidationError) as info:
        stale.call(
            mode="review_first",
            refs_json=refs_json("beta"),
            approval=action_carrier("regenerate", "clip2", "nonce-two"),
        )
    assert "current, complete proposal" in info.value.message
    assert len(stale.transport.calls) == 1
    assert stale.record_bytes() == stale_bytes

    # (c) A validated target is outside the eligible set.
    validated = Scene(
        tmp_path / "validated",
        [make_clip("clip1"), make_clip("clip2", validated=True)],
        refs=("alpha",),
    )
    prepare_record(validated, "nonce-first")
    validated_bytes = validated.record_bytes()
    with pytest.raises(pe.ValidationError) as info:
        validated.call(
            mode="review_first", approval=action_carrier("regenerate", "clip2", "nonce-two")
        )
    assert "validated" in info.value.message
    assert len(validated.transport.calls) == 1
    assert validated.record_bytes() == validated_bytes


# --------------------------------------------------------------------------------------
# scenario 7: failure and race never publish partially (AC2)
# --------------------------------------------------------------------------------------
def test_a_provider_error_keeps_the_record_and_the_previous_approval(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    first = prepare_record(scene, "nonce-first")
    identity = scene.state(first)["enhancement_identity"]
    before = scene.record_bytes()

    scene.transport.failure = (500, b'{"error": "synthetic upstream failure"}')
    result = scene.call(
        mode="review_first", approval=action_carrier("regenerate", pe.SCOPE_ALL, "nonce-two")
    )

    state = scene.state(result)
    assert state["enhancement_status"] == "error"
    assert state["enhancement_request_id"] == "nonce-two"
    assert scene.record_bytes() == before
    assert scene.renderer.calls == []
    assert len(result["result"]) == RETURN_TYPES_LENGTH

    # The previous proposal still resolves and still approves, with zero extra calls.
    assert pe.approval_matches(scene.stored(), identity)
    approved = scene.call(mode="review_first", approval=identity)
    assert len(scene.transport.calls) == 2
    assert len(scene.renderer.calls) == 1
    assert scene.state(approved)["enhancement_status"] == "done"


def test_a_truncated_answer_with_a_valid_body_publishes_nothing(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    prepare_record(scene, "nonce-first")
    before = scene.record_bytes()

    # A 200 body whose entries object is complete, but whose completion is explicitly cut.
    scene.transport.failure = (
        200,
        truncated_answer(
            [("clip1", "A truncated but complete-looking prompt."), ("clip2", "Another one.")]
        ),
    )
    result = scene.call(
        mode="review_first", approval=action_carrier("regenerate", pe.SCOPE_ALL, "nonce-two")
    )

    state = scene.state(result)
    assert state["enhancement_status"] == "error"
    assert "finish reason length" in state["enhancement_message"]
    assert scene.record_bytes() == before
    assert scene.renderer.calls == []
    for text in payload_strings(result["ui"]):
        assert "A truncated but complete-looking prompt." not in text


def test_a_validation_failure_publishes_nothing(tmp_path):
    scene = Scene(
        tmp_path,
        [make_clip("clip1")],
        refs=("alpha",),
        extra_inputs={"ref_audio_1": "audio-one"},
    )
    prepare_record(scene, "nonce-first")
    before = scene.record_bytes()

    scene.transport.prompt_for = lambda clip_id: "Names <Audio 2>, outside the fixed selection."
    result = scene.call(
        mode="review_first", approval=action_carrier("regenerate", pe.SCOPE_ALL, "nonce-two")
    )

    assert scene.state(result)["enhancement_status"] == "error"
    assert "fixed audio selection" in scene.state(result)["enhancement_message"]
    assert scene.record_bytes() == before
    assert scene.renderer.calls == []


def test_a_mid_flight_base_edit_publishes_nothing(tmp_path):
    """A concurrent proposal bound to another base wins; this action writes nothing."""
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    prepare_record(scene, "nonce-first")
    captured = {}

    def competing_write():
        components = {key: content_id(key) for key in pe.COMPONENT_KEYS}
        competitor = pe.build_proposal(
            base_fingerprint=content_id("edited-base"),
            entries=(pe.ProposalEntry(clip_id="clip1", prompt="The edited-brief prompt."),),
            components=components,
        )
        pe.write_proposal(scene.cache, OWNER, competitor)
        captured["bytes"] = scene.record_bytes()
        captured["files"] = scene.record_files()
        captured["identity"] = competitor.identity

    scene.transport.on_call = competing_write
    with pytest.raises(pe.EnhancementError) as info:
        scene.call(
            mode="review_first", approval=action_carrier("regenerate", pe.SCOPE_ALL, "nonce-two")
        )

    assert info.value.category == "write"
    assert "nothing was written" in info.value.message
    assert scene.record_bytes() == captured["bytes"]
    assert scene.record_files() == captured["files"]
    assert scene.stored().identity == captured["identity"]
    assert scene.renderer.calls == []


def test_a_same_base_concurrent_publish_is_re_resolved_without_a_second_request(tmp_path):
    """A peer proposal written on the same base wins the race; the action re-resolves once."""
    scene = Scene(
        tmp_path,
        [make_clip("clip1"), make_clip("clip2"), make_clip("clip3", validated=True)],
        refs=("alpha",),
    )
    prepare_record(scene, "nonce-first")
    assert len(scene.transport.calls) == 1

    # The competitor completes the coverage while this action's request is in flight.
    competitor = {}

    def competing_write():
        stored = scene.stored()
        peer = pe.build_proposal(
            base_fingerprint=stored.base_fingerprint,
            entries=(
                stored.entries[0],
                stored.entries[1],
                pe.ProposalEntry(clip_id="clip3", prompt="The peer prompt for clip3."),
            ),
            components=dict(stored.components),
        )
        pe.write_proposal(scene.cache, OWNER, peer)
        competitor["identity"] = peer.identity

    scene.transport.on_call = competing_write
    # Un-validate clip3 so the plan becomes a supplement for exactly that clip.
    result = scene.call(
        mode="review_first",
        clips=[make_clip("clip1"), make_clip("clip2"), make_clip("clip3")],
        approval=action_carrier("prepare", pe.SCOPE_ALL, "nonce-second"),
    )

    assert len(scene.transport.calls) == 2
    assert scene.transport.calls[1]["ids"] == ["clip3"]
    stored = scene.stored()
    assert [entry.clip_id for entry in stored.entries] == ["clip1", "clip2", "clip3"]
    # The peer's proposal was the stored one, so the re-resolve published it unchanged.
    assert stored.identity == competitor["identity"]
    assert [row["clip_id"] for row in scene.state(result)["enhancement_entries"]] == [
        "clip1",
        "clip2",
        "clip3",
    ]
    assert scene.state(result)["enhancement_status"] == "ready"
    assert scene.renderer.calls == []


# --------------------------------------------------------------------------------------
# scenario 8: two deliberate Automatic runs each request once (AC3)
# --------------------------------------------------------------------------------------
def test_two_deliberate_automatic_runs_each_request_once(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    counter = {"run": 1}
    scene.transport.prompt_for = lambda clip_id: f"Run {counter['run']} prompt for {clip_id}."

    first = scene.call(mode="automatic", approval=auto_carrier("token-run-a"))
    assert len(scene.transport.calls) == 1
    assert len(scene.renderer.calls) == 1
    assert scene.transport.calls[0]["ids"] == ["clip1", "clip2"]
    assert scene.renderer.calls[0][1]["applied_prompts"] == {
        "clip1": "Run 1 prompt for clip1.",
        "clip2": "Run 1 prompt for clip2.",
    }
    first_state = scene.state(first)
    assert first_state["enhancement_status"] == "done"
    assert first_state["enhancement_request_id"] == "token-run-a"

    counter["run"] = 2
    second = scene.call(mode="automatic", approval=auto_carrier("token-run-b"))
    assert len(scene.transport.calls) == 2, "a distinct token is a distinct admitted run"
    assert scene.transport.calls[1]["ids"] == ["clip1", "clip2"]
    assert scene.renderer.calls[1][1]["applied_prompts"] == {
        "clip1": "Run 2 prompt for clip1.",
        "clip2": "Run 2 prompt for clip2.",
    }
    second_state = scene.state(second)
    assert second_state["enhancement_request_id"] == "token-run-b"
    assert second_state["enhancement_identity"] != first_state["enhancement_identity"]


# --------------------------------------------------------------------------------------
# scenario 9: a duplicate delivery adds no call and answers from the remembered proposal
# --------------------------------------------------------------------------------------
def test_a_duplicate_delivery_adds_no_provider_call(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    first = scene.call(mode="automatic", approval=auto_carrier("token-dup"))
    assert len(scene.transport.calls) == 1
    remembered = scene.state(first)["enhancement_entries"]

    replay = scene.call(mode="automatic", approval=auto_carrier("token-dup"))
    assert len(scene.transport.calls) == 1, "a repeat delivery must never re-request"
    assert scene.renderer.calls[1][1]["applied_prompts"] == {
        row["clip_id"]: row["prompt"] for row in remembered
    }
    state = scene.state(replay)
    assert state["enhancement_status"] == "done"
    assert state["enhancement_request_id"] == "token-dup"
    assert state["enhancement_entries"] == remembered

    # An approval/lifecycle event delivered afterwards adds no call either.
    approved = scene.call(mode="automatic", approval=auto_carrier("token-dup"))
    assert len(scene.transport.calls) == 1
    assert scene.state(approved)["enhancement_identity"] == state["enhancement_identity"]


# --------------------------------------------------------------------------------------
# scenario 10: a token-less Automatic submission never reuses (R1-B6)
# --------------------------------------------------------------------------------------
def test_a_token_less_automatic_submission_is_refused(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))
    prepare_record(scene, "nonce-first")
    before = scene.record_bytes()
    calls_before = len(scene.transport.calls)

    with pytest.raises(pe.ConfigurationError) as info:
        scene.call(mode="automatic", approval="", env=RaisingEnv())

    assert info.value.category == "carrier"
    assert "Run button" in info.value.message
    assert len(scene.transport.calls) == calls_before
    assert scene.renderer.calls == []
    assert scene.record_bytes() == before, "the stored proposal must be untouched"

    # An empty-carrier Manual (Off) submission still behaves exactly as today.
    assert pe.parse_carrier("") == {"kind": "empty"}
    off = _resolve_enhancement_execution(
        mode="off",
        approval="",
        brief=BRIEF,
        system_prompt=SYSTEM_PROMPT,
        model=MODEL,
        refresh_revision=0,
        clips=scene.clips,
        facts=[],
        scene_factory=lambda: (_ for _ in ()).throw(
            AssertionError("the Off path must not build a scene")
        ),
        cache_root=scene.cache,
        owner=OWNER,
        accounting_check=None,
    )
    assert off == {"kind": "off"}
    assert scene.record_bytes() == before


# --------------------------------------------------------------------------------------
# scenario 11: an Automatic failure never renders (R1-N7)
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "failure,prompt_for",
    (
        ((500, b'{"error": "synthetic upstream failure"}'), None),
        (None, "Names <Audio 2>, outside the fixed selection."),
    ),
)
def test_automatic_failure_never_renders(tmp_path, failure, prompt_for):
    scene = Scene(
        tmp_path,
        [make_clip("clip1")],
        refs=("alpha",),
        extra_inputs={"ref_audio_1": "audio-one"},
    )
    prepare_record(scene, "nonce-first")
    before = scene.record_bytes()
    calls_before = len(scene.transport.calls)
    token = "token-failure-" + ("provider" if failure is not None else "invalid")
    if failure is not None:
        scene.transport.failure = failure
    if prompt_for is not None:
        scene.transport.prompt_for = lambda clip_id: prompt_for

    result = scene.call(mode="automatic", approval=auto_carrier(token))

    state = scene.state(result)
    assert state["enhancement_status"] == "error"
    assert state["enhancement_request_id"] == token
    assert scene.renderer.calls == [], "no applied-prompt handoff reaches the sampler"
    assert scene.record_bytes() == before
    assert len(result["result"]) == RETURN_TYPES_LENGTH
    assert all(isinstance(item, FakeExecutionBlocker) for item in result["result"])

    # Advisory finding 2: the failed token keeps a terminal marker, so a later delivery of it
    # is answered from the marker.  The superseded assertion here ("the failed token is not
    # remembered, so a re-delivery requests again") encoded the double-spend itself and is
    # replaced by the stronger zero-call oracle, not weakened.
    scene.transport.on_call = None
    scene.transport.prompt_for = lambda clip_id: f"Recovered prompt for {clip_id}."
    replay = scene.call(mode="automatic", approval=auto_carrier(token))
    assert len(scene.transport.calls) == calls_before + 1, (
        "a failed admitted token must never become a second provider request"
    )
    assert scene.renderer.calls == [], "the failed run still renders nothing"
    replay_state = scene.state(replay)
    assert replay_state["enhancement_status"] == "error"
    assert replay_state["enhancement_request_id"] == token
    assert scene.record_bytes() == before, "the previous proposal is kept"


# --------------------------------------------------------------------------------------
# scenario 12: a reconnect never re-requests
# --------------------------------------------------------------------------------------
def test_a_reconnect_re_delivery_never_re_requests(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    first = scene.call(mode="automatic", approval=auto_carrier("token-reconnect"))
    assert len(scene.transport.calls) == 1
    state = scene.state(first)

    # The terminal frame was dropped; the same submission's execution is delivered again
    # (the client never re-submits a token run).
    for _ in range(3):
        replay = scene.call(mode="automatic", approval=auto_carrier("token-reconnect"))
        assert len(scene.transport.calls) == 1
        assert scene.state(replay)["enhancement_identity"] == state["enhancement_identity"]
        assert scene.state(replay)["enhancement_entries"] == state["enhancement_entries"]


# --------------------------------------------------------------------------------------
# scenario 12b: a token admitted and then superseded or failed keeps a terminal marker
#
# Advisory finding 2: a later delivery of a terminal token, when the host cache does not
# serve it, must never become a second paid provider request.  Answering from the marker is
# worth zero transport calls and zero renders; only a genuinely new token is admitted.
# --------------------------------------------------------------------------------------
def test_a_superseded_automatic_token_is_answered_from_its_marker(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))

    scene.transport.prompt_for = lambda clip_id: f"Token A prompt for {clip_id}."
    first = scene.call(mode="automatic", approval=auto_carrier("token-a"))
    assert len(scene.transport.calls) == 1
    assert len(scene.renderer.calls) == 1
    identity_a = scene.state(first)["enhancement_identity"]

    # Token B supersedes A: a fresh admitted run publishes a new proposal and renders.
    scene.transport.prompt_for = lambda clip_id: f"Token B prompt for {clip_id}."
    second = scene.call(mode="automatic", approval=auto_carrier("token-b"))
    assert len(scene.transport.calls) == 2
    assert len(scene.renderer.calls) == 2
    identity_b = scene.state(second)["enhancement_identity"]
    assert identity_b != identity_a
    superseded_record = scene.record_bytes()

    # A is now a terminal (superseded) token.  Two deliveries of it are answered from the
    # marker: no transport call, no render, and the newer proposal (B's) stays stored.
    for _ in range(2):
        replay = scene.call(mode="automatic", approval=auto_carrier("token-a"))
        assert len(scene.transport.calls) == 2, (
            "a superseded admitted token must never become a second provider request"
        )
        assert len(scene.renderer.calls) == 2, (
            "a superseded token must never render stale text"
        )
        state = scene.state(replay)
        assert state["enhancement_status"] == "stale"
        assert state["enhancement_request_id"] == "token-a"
        assert state["enhancement_entries"] == []
        assert state["enhancement_identity"] == ""
        assert scene.record_bytes() == superseded_record, "the previous proposal is kept"

    # A genuinely new token after those is admitted normally: exactly one call, one render.
    scene.transport.prompt_for = lambda clip_id: f"Token C prompt for {clip_id}."
    third = scene.call(mode="automatic", approval=auto_carrier("token-c"))
    assert len(scene.transport.calls) == 3, "a genuinely new token is admitted normally"
    assert scene.transport.calls[2]["ids"] == ["clip1", "clip2"]
    assert len(scene.renderer.calls) == 3
    state = scene.state(third)
    assert state["enhancement_status"] == "done"
    assert state["enhancement_request_id"] == "token-c"
    assert state["enhancement_identity"] != identity_b
    assert scene.renderer.calls[2][1]["applied_prompts"] == {
        "clip1": "Token C prompt for clip1.",
        "clip2": "Token C prompt for clip2.",
    }


def test_a_failed_automatic_token_is_answered_from_its_marker(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))
    prepare_record(scene, "nonce-first")
    before = scene.record_bytes()
    calls_before = len(scene.transport.calls)

    scene.transport.failure = (500, b'{"error": "synthetic upstream failure"}')
    failed = scene.call(mode="automatic", approval=auto_carrier("token-failed"))
    assert len(scene.transport.calls) == calls_before + 1
    failed_state = scene.state(failed)
    assert failed_state["enhancement_status"] == "error"
    assert failed_state["enhancement_request_id"] == "token-failed"
    assert scene.renderer.calls == []
    assert scene.record_bytes() == before

    # The failed token keeps a terminal marker: every re-delivery is free and renders nothing.
    scene.transport.prompt_for = lambda clip_id: f"Recovered prompt for {clip_id}."
    for _ in range(2):
        replay = scene.call(mode="automatic", approval=auto_carrier("token-failed"))
        assert len(scene.transport.calls) == calls_before + 1, (
            "a failed admitted token must never become a second provider request"
        )
        assert scene.renderer.calls == [], "a failed token must never render"
        state = scene.state(replay)
        assert state["enhancement_status"] == "error"
        assert state["enhancement_request_id"] == "token-failed"
        assert state["enhancement_entries"] == []
        assert scene.record_bytes() == before, "the previous proposal is kept"

    # A genuinely new token after the terminal one is admitted normally.
    fresh = scene.call(mode="automatic", approval=auto_carrier("token-after-failure"))
    assert len(scene.transport.calls) == calls_before + 2
    assert len(scene.renderer.calls) == 1
    assert scene.state(fresh)["enhancement_status"] == "done"


def test_terminal_markers_share_the_bounded_admission_ledger(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))
    owner_ledger = NS["_AUTO_ADMITTED"].setdefault(str(OWNER), {})
    owner_ledger.clear()  # this test owns the process-lifetime bookkeeping for OWNER
    max_tokens = NS["_AUTO_ADMITTED_MAX_TOKENS"]
    assert max_tokens >= 2

    tokens = [f"terminal-token-{index}" for index in range(max_tokens + 1)]
    for token in tokens:
        scene.transport.failure = (500, b'{"error": "synthetic upstream failure"}')
        scene.call(mode="automatic", approval=auto_carrier(token))

    # Terminal markers are evicted by the same 8-per-owner accounting: no unbounded ledger.
    assert len(owner_ledger) <= max_tokens
    assert tokens[-1] in owner_ledger
    assert tokens[0] not in owner_ledger, "the oldest terminal marker is evicted"

    # The retained terminal token answers a re-delivery with zero calls and no render.
    calls = len(scene.transport.calls)
    scene.transport.prompt_for = lambda clip_id: f"After the bound: {clip_id}."
    replay = scene.call(mode="automatic", approval=auto_carrier(tokens[-1]))
    assert len(scene.transport.calls) == calls
    assert scene.renderer.calls == []
    assert scene.state(replay)["enhancement_status"] == "error"

    # The evicted token is outside the supported window: it is admitted again, normally.
    scene.call(mode="automatic", approval=auto_carrier(tokens[0]))
    assert len(scene.transport.calls) == calls + 1


def test_the_owner_bound_still_caps_the_admission_ledger():
    admitted = NS["_auto_admitted"]
    ledger = NS["_AUTO_ADMITTED"]
    max_owners = NS["_AUTO_ADMITTED_MAX_OWNERS"]

    for index in range(max_owners + 2):
        admitted(f"owner-bound-{index}")

    assert len(ledger) <= max_owners, "the owner bound must still cap the ledger"
    assert "owner-bound-0" not in ledger, "the oldest owner is still evicted"
    assert f"owner-bound-{max_owners + 1}" in ledger


# --------------------------------------------------------------------------------------
# scenario 13: the prompt-side refine + continue refusal, render guard unchanged
# --------------------------------------------------------------------------------------
def render_side_guard():
    """``(message, guard_line, selection_line, dispatch_line)`` from ``extend()``."""
    extend = method_node(module_tree(), EXTENDER_CLASS_NAME, "extend")
    guard = None
    for node in ast.walk(extend):
        if not isinstance(node, ast.If):
            continue
        raised = [item for item in node.body if isinstance(item, ast.Raise)]
        if not raised:
            continue
        exc = raised[0].exc
        if not isinstance(exc, ast.Call):
            continue
        if called_name(exc) != "ValueError" or not exc.args:
            continue
        argument = exc.args[0]
        if isinstance(argument, ast.Constant) and "Latent Refine is not yet available" in str(
            argument.value
        ):
            guard = (str(argument.value), node.lineno)
            break
    assert guard is not None, "extend() lost its render-side refine guard"
    selection = [
        node.lineno
        for node in ast.walk(extend)
        if isinstance(node, ast.Call) and called_name(node) == "_continue_video_from_state"
    ]
    dispatch = [
        node.lineno
        for node in ast.walk(extend)
        if isinstance(node, ast.Call) and called_name(node) == "_extend_enhanced"
    ]
    assert selection and dispatch
    return guard[0], guard[1], max(selection), max(dispatch)


def test_refine_with_a_linked_continue_video_is_refused_before_any_work(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))
    message, guard_line, selection_line, dispatch_line = render_side_guard()
    assert message == REFINE_CONTINUE_REFUSAL
    assert selection_line < guard_line < dispatch_line, (
        "the render-side guard must still cover the state-derived continuation"
    )

    graph = submitted_graph(
        {"continue_existing_video": ["7", 0], "enhancement_approval": ""}
    )
    with pytest.raises(pe.ConfigurationError) as info:
        scene.call(
            mode="review_first",
            approval=action_carrier("prepare", pe.SCOPE_ALL, "nonce-1"),
            prompt=graph,
            refine_enabled=True,
            env=RaisingEnv(),
        )
    assert info.value.category == "configuration"
    assert info.value.message == message
    assert scene.transport.calls == []
    assert scene.renderer.calls == []
    assert scene.record_files() == []

    # Without the link the same configuration prepares normally.
    unlinked = submitted_graph({"continue_existing_video": "state-only"})
    result = scene.call(
        mode="review_first",
        approval=action_carrier("prepare", pe.SCOPE_ALL, "nonce-2"),
        prompt=unlinked,
        refine_enabled=True,
    )
    assert scene.state(result)["enhancement_status"] == "ready"
    assert len(scene.transport.calls) == 1


# --------------------------------------------------------------------------------------
# scenario 14: the action-mode skip set and its positive control (AC8)
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "carrier",
    (
        action_carrier("prepare", pe.SCOPE_ALL, "nonce-1"),
        action_carrier("regenerate", "clip2", "nonce-2"),
    ),
)
def test_an_action_carrier_resolves_no_render_only_input(carrier):
    # Even linked-but-unresolved, none of the thirteen names may be requested.
    assert lazy_call(carrier) == []
    assert lazy_call(carrier, render_only=absent(), model=absent()) == []


@pytest.mark.parametrize(
    "carrier",
    (
        auto_carrier("token-1"),
        "f" * 64,
        "",
        "{not a carrier",
    ),
)
def test_a_non_action_carrier_keeps_the_step_one_request_set(carrier):
    # The eleven linked-but-unresolved render-only inputs and the active model.
    assert lazy_call(carrier) == ["model", *RENDER_ONLY_INPUTS]
    # A resolved model is never requested; the eleven still are, in declaration order.
    assert lazy_call(carrier, model="H3-MODEL") == list(RENDER_ONLY_INPUTS)
    # Names absent from the submitted prompt are never requested.
    assert lazy_call(carrier, render_only=absent(), model=absent()) == []


def test_an_action_pass_completes_extend_with_every_render_only_input_absent(
    tmp_path, monkeypatch
):
    harness = ExtendHarness(tmp_path, [make_clip("clip1"), make_clip("clip2")])
    monkeypatch.setattr(pe, "request_proposal", harness.request_proposal)
    result = harness.call(
        mode="review_first", approval=action_carrier("prepare", pe.SCOPE_ALL, "nonce-1")
    )

    assert harness.provider_calls == [["clip1", "clip2"]]
    assert harness.renderer_calls == [], "no renderer may be reachable from an action pass"
    state = result["ui"]["h3_extender_state"][0]
    assert state["enhancement_status"] == "ready"
    assert state["enhancement_request_id"] == "nonce-1"
    assert len(result["result"]) == RETURN_TYPES_LENGTH
    assert all(isinstance(item, FakeExecutionBlocker) for item in result["result"])


def test_a_wired_ref_pack_and_reference_video_still_reach_an_action_pass(
    tmp_path, monkeypatch
):
    harness = ExtendHarness(tmp_path, [make_clip("clip1")])
    monkeypatch.setattr(pe, "request_proposal", harness.request_proposal)
    pack = {
        "version": 1,
        "source": "Synthetic reference pack",
        "slots": [{"label": "pack-one"}] + [None] * (MAX_IMAGE_REFS - 1),
    }
    result = harness.call(
        mode="review_first",
        approval=action_carrier("prepare", pe.SCOPE_ALL, "nonce-1"),
        ref_pack=pack,
        extra_inputs={"ref_video_1": FakeVideoBatch("video-one")},
    )

    assert harness.provider_calls == [["clip1"]]
    # The positive control: a wired reference video and the imported ref-pack slot both reach
    # the resolved scene the provider request was built from.
    request_clip = harness.scenes[0].clips[0]
    assert request_clip.clip_id == "clip1"
    assert request_clip.video_slots == (1,)
    assert request_clip.picture_slots == (1,)
    assert harness.scenes[0].images, "the imported reference image is attached to the request"
    # The Ref Pack import produced its ref-store write and its bytes were read.
    assert len(harness.ref_pack_imports.calls) == 1
    slots = harness.ref_pack_imports.calls[0][0][2]
    assert list(slots) == [1]
    assert harness.image_loads, "the imported reference image was read for the request"
    assert result["ui"]["h3_extender_state"][0]["enhancement_status"] == "ready"


# --------------------------------------------------------------------------------------
# scenario 15: an empty-carrier Review-first Queue still resolves every render-only input
# --------------------------------------------------------------------------------------
def test_an_empty_carrier_queue_still_resolves_the_render_only_inputs():
    assert lazy_call("") == ["model", *RENDER_ONLY_INPUTS]
    assert lazy_call("", model="H3-MODEL") == list(RENDER_ONLY_INPUTS)

    # A name whose key is absent from the submitted prompt is still never requested.
    assert lazy_call("", render_only=absent(), model=absent()) == []


# --------------------------------------------------------------------------------------
# scenario 16: unsupported combinations still win over a valid carrier
# --------------------------------------------------------------------------------------
SCOPE_CASES = (
    ("motion", {"generation_mode": "ref2va", "motion_context": True}, "MOTION: ON"),
    ("clip_by_clip", {"run_mode": "clip_by_clip"}, "run_mode=clip_by_clip"),
    ("prompt_pack", {"prompt_pack_connected": True}, "Prompt Pack"),
)

MALFORMED_SCOPE_CARRIER = json.dumps({"kind": "unknown"})


@pytest.mark.parametrize("label,kwargs,expected", SCOPE_CASES)
@pytest.mark.parametrize(
    "carrier",
    (
        action_carrier("regenerate", pe.SCOPE_ALL, "nonce-1"),
        "f" * 64,
        "",
        MALFORMED_SCOPE_CARRIER,
    ),
    ids=("action", "approval", "empty", "malformed"),
)
def test_the_scope_gate_wins_over_every_carrier(tmp_path, label, kwargs, expected, carrier):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))
    with pytest.raises(pe.ConfigurationError) as info:
        scene.call(mode="review_first", approval=carrier, env=RaisingEnv(), **kwargs)
    assert info.value.category == "configuration"
    assert expected in info.value.message
    assert "MODE: REF2VA" in info.value.message
    assert scene.transport.calls == []
    assert scene.renderer.calls == []
    assert scene.record_files() == []


# --------------------------------------------------------------------------------------
# scenario 17: a prompt-only pass changes no card text and no stored seed
# --------------------------------------------------------------------------------------
def test_a_prompt_only_pass_writes_nothing_back_into_the_cards(tmp_path):
    clips = [
        make_clip("clip1", prompt="Card text one.", seed=11),
        make_clip("clip2", prompt="Card text two.", seed=22),
    ]
    scene = Scene(tmp_path, clips, refs=("alpha",))
    result = scene.call(
        mode="review_first", approval=action_carrier("prepare", pe.SCOPE_ALL, "nonce-1")
    )
    state = scene.state(result)
    exported = json.loads(state["clips_json"])["clips"]
    assert [clip["prompt"] for clip in exported] == ["Card text one.", "Card text two."]
    assert [clip["seed"] for clip in exported] == [11, 22]
    assert [clip["prompt"] for clip in clips] == ["Card text one.", "Card text two."]

    stored = scene.stored()
    applied = pe.applied_prompts(
        stored, covered_ids=pe.covered_clip_ids(stored)
    )
    assert applied["clip1"] != "Card text one.", "the enhanced text never replaces card text"
    assert scene.renderer.calls == []
    assert not any(
        "Card text one." in str(prompt) for prompt in applied.values()
    )

    # The regenerate action advances no seed either.
    regenerated = scene.call(
        mode="review_first", approval=action_carrier("regenerate", pe.SCOPE_ALL, "nonce-2")
    )
    exported = json.loads(scene.state(regenerated)["clips_json"])["clips"]
    assert [clip["seed"] for clip in exported] == [11, 22]

# --------------------------------------------------------------------------------------
# scenario 18: FL2VA is admitted by the gate; Ref2VA keeps every refusal it had
# --------------------------------------------------------------------------------------
def test_the_scope_gate_admits_fl2va_and_keeps_ref2va_motion_refused():
    assert (
        _enhancement_scope_error(
            mode="review_first",
            generation_mode="fl2va",
            motion_context=True,
            run_mode="full_batch",
            prompt_pack_connected=False,
            first_source=False,
            continue_existing_video=False,
            latent_refine=False,
        )
        is None
    ), "a dormant Motion flag is inert for FL2VA and may never be refused"
    assert (
        _enhancement_scope_error(
            mode="off",
            generation_mode="fl2va",
            motion_context=False,
            run_mode="full_batch",
            prompt_pack_connected=False,
        )
        is None
    )
    message = _enhancement_scope_error(
        mode="review_first",
        generation_mode="ref2va",
        motion_context=True,
        run_mode="full_batch",
        prompt_pack_connected=False,
    )
    assert message is not None and "MOTION: ON" in message
