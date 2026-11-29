"""CPU-only tests for the Extender's enabled-mode prompt-enhancement orchestration.

Covers the appended optional inputs and the pre-existing socket-order prefix pin, the
render-input mapping from ``extend()``'s named parameters into the complete
``ref2va_independent.run()`` keyword set, the unsupported-combination gate (zero-call
oracle), enabled-mode scene resolution and the read-only audio plan, the media preflight,
the proposal resolution/approval/stale/coverage lifecycle over the bounded record (with
digest-derived stale categories and a full/supplement-only write predicate), the
empty-eligible zero-call rule, the single module-level orchestrator and its pinned call
site, bound-name-only call-site expressions, silent blocked outputs, Automatic apply and
the renderer handoff.

The module-level helpers are AST-extracted from ``extender.py`` exactly like
``tests/test_project_autosave.py:21-25``, so they load without torch or a ComfyUI install
(the file's own host imports never execute).  The shared conditioning seam is the real
stdlib-only helper from ``ref2va_independent.py``; the provider boundary is a recording
transport and the render boundary is a spy that validates its keyword set against
``inspect.signature(ref2va_independent.run)``.  Every fixture is synthetic: no network, no
ComfyUI, no torch, no GPU, no live server and no real provider call.
"""

from __future__ import annotations

import ast
import builtins
import hashlib
import hmac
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
TESTS_DIR = Path(__file__).resolve().parent
for entry in (str(ROOT), str(TESTS_DIR)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import fl2va_fixtures as fx  # noqa: E402
import prompt_enhancement as pe  # noqa: E402
import ref2va_independent as r2  # noqa: E402


OWNER = "owner_synthetic"
SYNTHETIC_KEY = "synthetic-test-credential-never-real"
BRIEF = "BRIEF-MARKER-SYNTHETIC a calm synthetic sunrise"
SYSTEM_PROMPT = "SYSTEM-MARKER-SYNTHETIC write one compact prompt per clip"
MODEL = "model-marker/synthetic-text-model"

# Host constants the extracted helpers receive from their caller
# (extender.py:116-119, :155).  They are duplicated here on purpose: the standalone suite
# must not import the host module.
FPS = 24
MAX_IMAGE_REFS = 9
MAX_VIDEO_REFS = 3
MAX_STANDALONE_AUDIO_REFS = 3
MAX_MIXED_REF_ITEMS = 12
REF_PACK_TYPE = "H3_REF_PACK"
PROMPT_PACK_TYPE = "H3_PROMPT_PACK"
REFS_JSON_VERSION = 2
LOCAL_REFS_VERSION = 1
BUILD = "ca01-flow-test-build"
RETURN_TYPES_LENGTH = 6

# The eight keywords the orchestrator passes explicitly; the other ``run()`` keywords come
# from the ``render_inputs`` mapping (F02).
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
    "bulk_randomize_seeds",
}

# The pinned pre-change key order (recorded from the file at the plan pin).  ``required``
# must stay identical and ``optional`` must keep this exact prefix.
PINNED_REQUIRED_ORDER = [
    "model",
    "clip",
    "vae",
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
]
PINNED_OPTIONAL_ORDER = [
    "fl2va_model",
    "audio_vae",
    "ref_audio",
    "ref_audio_1",
    "ref_audio_2",
    "ref_audio_3",
    "ref_video_1",
    "ref_video_fps_1",
    "ref_video_audio_1",
    "ref_video_2",
    "ref_video_fps_2",
    "ref_video_audio_2",
    "ref_video_3",
    "ref_video_fps_3",
    "ref_video_audio_3",
    "ref_pack",
    "prompt_pack",
    "sigmas",
    "continue_existing_video",
]
NEW_INPUT_ORDER = [
    "enhancement_mode",
    "scene_brief",
    "enhancement_system_prompt",
    "enhancement_model",
    "enhancement_refresh",
    "enhancement_approval",
    "bulk_randomize_seeds",
]


# --------------------------------------------------------------------------------------
# AST extraction: the same pattern tests/test_project_autosave.py:21-25 already uses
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
    "_enhanced_mode",
    "_enhanced_mode_renderer",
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
    "_fl2va_approval_token",
    "_fl2va_admission_values",
    "_digest_matches",
    "_fl2va_resume_inputs",
    "_fl2va_plan_state",
    "_fl2va_reason_class",
    "_fl2va_stale_categories",
    "_fl2va_terminal_ledger",
    "_fl2va_terminal_marker",
    "_fl2va_mark_terminal",
    "_fl2va_resume_mark",
    "_fl2va_resume_release",
    "_fl2va_resume_finish",
    "_fl2va_admission_recheck",
    "_fl2va_snapshot_inputs",
    "_fl2va_sampling_inputs",
    "_fl2va_committed_clips",
    "_fl2va_request_route",
    "_fl2va_merged_publication",
    "_fl2va_terminal_answer",
    "_cross_store_match",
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
    "_FL2VA_TERMINALS",
    "_FL2VA_TERMINALS_MAX_OWNERS",
    "_FL2VA_TERMINALS_MAX_TOKENS",
    "_FL2VA_TERMINAL_INFLIGHT",
    "_FL2VA_TERMINAL_FAILED",
    "_FL2VA_TERMINAL_SUPERSEDED",
    "_FL2VA_ADMITTABLE_STATES",
    "_FL2VA_RESUMING",
)


def module_tree():
    """The parsed ``extender.py`` (never imported: its host imports would need torch)."""
    return ast.parse((ROOT / "extender.py").read_text(encoding="utf-8"))


def function_node(tree, name):
    node = next(
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name
    )
    return node


def method_node(tree, class_name, method_name):
    cls = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name
    )
    return next(
        n
        for n in cls.body
        if isinstance(n, ast.FunctionDef) and n.name == method_name
    )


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
    """Deterministic stand-in for extender._state_json (the step allows a stub)."""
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


def build_namespace():
    """Exec the extracted definitions with the real seam and the injected collaborators."""
    tree = module_tree()
    namespace = {
        "__builtins__": builtins,
        "Mapping": Mapping,
        "hmac": hmac,
        "json": json,
        "math": math,
        "re": re,
        "logging": logging,
        "pe": pe,
        # Host constants (duplicated above; the standalone suite never imports extender).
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
        "_LOG": logging.getLogger("ca01-flow-tests"),
        "_ExecutionBlocker": FakeExecutionBlocker,
        # The real stdlib-only conditioning seam, bound under the names extender.py binds.
        "_ref2va_readonly_audio_plan": r2.readonly_audio_plan,
        "_ref2va_slot_assignment": r2.resolve_clip_slot_assignment,
        "_ref2va_media_accounting": r2.clip_media_accounting,
        "_ref2va_preflight_media": r2.preflight_enabled_media,
        "_ref2va_assert_media_limit": r2.assert_clip_media_limit,
        "_ref2va_shared_video_signature": r2.shared_video_signature,
        # Injected collaborators the enabled path may reach.
        "_state_json": _state_json_stub,
        "_store_external_reference": lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("external ref-pack import is not exercised by these tests")
        ),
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
    missing = set(EXTRACTED_FUNCTIONS) - {n.name for n in nodes}
    assert not missing, f"extender.py is missing module-level functions: {sorted(missing)}"
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if any(
            isinstance(target, ast.Name) and target.id in EXTRACTED_ASSIGNMENTS
            for target in node.targets
        ):
            exec(
                compile(ast.Module(body=[node], type_ignores=[]), "extender.py", "exec"),
                namespace,
            )
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "extender.py", "exec"), namespace)
    return namespace


NS = build_namespace()
_extend_enhanced = NS["_extend_enhanced"]
_resolve_enhancement_execution = NS["_resolve_enhancement_execution"]
_enhancement_scope_error = NS["_enhancement_scope_error"]
_enhancement_accounting_check = NS["_enhancement_accounting_check"]
_blocked_result = NS["_blocked_result"]
_enhancement_preflight = NS["_enhancement_preflight"]
_parse_refs_json = NS["_parse_refs_json"]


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
    validated=False,
    local=None,
):
    """One already-normalized clip dict (the shape ``_parse_clips_json`` produces)."""
    return {
        "id": clip_id,
        "name": clip_id.upper() if name is None else name,
        "prompt": prompt,
        "seed": seed,
        "seed_mode": "randomize",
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


def picture_image_map(body):
    """``clip id -> {logical picture slot: attached-image label}`` from the manifest lines."""
    payload = json.loads(body.decode("utf-8"))
    parts = payload["messages"][1]["content"]
    text = next(part["text"] for part in parts if part.get("type") == "text")
    mapping = {}
    for line in text.splitlines():
        if not line.startswith("- clip_id="):
            continue
        clip_id = line.split("clip_id=", 1)[1].split(" ", 1)[0]
        field = line.split(" picture_images=", 1)[1].split(" video_slots=", 1)[0]
        mapping[clip_id] = (
            {}
            if field == "none"
            else {
                int(slot): label
                for slot, label in re.findall(r"Picture (\d+)=(\S+?)(?:,|$)", field)
            }
        )
    return mapping


def attached_image_labels(body):
    """The ordered ``image_N`` labels travelling immediately before each image part."""
    payload = json.loads(body.decode("utf-8"))
    labels = []
    for part in payload["messages"][1]["content"]:
        if part.get("type") != "text":
            continue
        match = re.fullmatch(r"Attached image (image_\d+):", part["text"])
        if match:
            labels.append(match.group(1))
    return labels


def chat_answer(prompts):
    content = json.dumps(
        {"prompts": [{"clip_id": clip_id, "prompt": prompt} for clip_id, prompt in prompts]}
    )
    return json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")


def auto_carrier(token):
    """The one-shot Automatic Run envelope: one fresh token per deliberate Run."""
    return json.dumps({"kind": "auto", "token": token})


_AUTO_TOKEN_SEQUENCE = [0]


def unique_auto_token(label):
    """A process-unique Automatic token (the admitted-run cache is process-lifetime)."""
    _AUTO_TOKEN_SEQUENCE[0] += 1
    return f"{label}-{_AUTO_TOKEN_SEQUENCE[0]}"


class RecordingTransport:
    """The one fake provider boundary: records every call and answers deterministically."""

    def __init__(self, prompt_for=None):
        self.calls = []
        self.prompt_for = prompt_for or (
            lambda clip_id: f"Enhanced synthetic prompt for {clip_id}."
        )
        self.failure = None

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


class RaisingEnv(dict):
    """An environment mapping that fails the moment the credential is read."""

    def get(self, *args, **kwargs):
        raise AssertionError("the credential must not be read on this path")

    def __getitem__(self, key):
        raise AssertionError("the credential must not be read on this path")

    def __contains__(self, key):
        raise AssertionError("the credential must not be read on this path")


def render_inputs(kwargs_bundle):
    """The exact 28-key mapping ``extend()`` builds (values are inert test doubles)."""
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
        "bulk_randomize_seeds": False,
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

    def __init__(self, root, clips, *, refs=(), extra_inputs=None, brief=None,
                 system_prompt=None, model=None):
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

    # -- assertions helpers ----------------------------------------------------------
    def record_path(self):
        return pe.proposal_root(self.cache) / (pe.record_stem(OWNER) + ".json")

    def record_bytes(self):
        return self.record_path().read_bytes()

    def state(self, result):
        return result["ui"]["h3_extender_state"][0]

    def image_loader(self, asset_id):
        self.image_loads.append(asset_id)
        return b"synthetic-png-bytes-" + asset_id.encode("ascii")[:8]

    # -- the one call site -----------------------------------------------------------
    def call(
        self,
        *,
        mode="automatic",
        approval="",
        prompt=None,
        refine_enabled=False,
        continue_existing_video=None,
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
            system_prompt=self.system_prompt if system_prompt is None else system_prompt,
            model=self.model if model is None else model,
            refresh_revision=0 if refresh_revision is None else refresh_revision,
            approval=approval,
            prompt=prompt,
            refine_enabled=refine_enabled,
            continue_existing_video=continue_existing_video,
            cache_root=self.cache,
            manifest={} if manifest is None else manifest,
            render_inputs=render_inputs(bundle),
            renderer=self.renderer,
            blocker=FakeExecutionBlocker,
            image_loader=self.image_loader,
            transport=self.transport if transport is None else transport,
            env={"OPENAI_API_KEY": SYNTHETIC_KEY} if env is None else env,
        )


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


# --------------------------------------------------------------------------------------
# scenario 1: the unsupported-combination gate (AC1 zero-call oracle)
# --------------------------------------------------------------------------------------
# ``SCOPE_CASES`` is scoped **per consumer**: FL2VA is admitted now, so its refusal row is
# gone from the "this combination is refused" parametrizations.  The Off guard keeps an
# explicit Off+FL2VA case below, and the FL2VA-only refusals are asserted by their own set.
SCOPE_CASES = (
    ("motion", {"generation_mode": "ref2va", "motion_context": True}, "MOTION: ON"),
    ("clip_by_clip", {"run_mode": "clip_by_clip"}, "run_mode=clip_by_clip"),
    ("prompt_pack", {"prompt_pack_connected": True}, "Prompt Pack"),
)


@pytest.mark.parametrize("mode", ["automatic", "review_first"])
@pytest.mark.parametrize("label,kwargs,expected", SCOPE_CASES)
def test_scope_gate_refuses_every_unsupported_combination(tmp_path, mode, label, kwargs, expected):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))
    with pytest.raises(pe.ConfigurationError) as info:
        scene.call(mode=mode, env=RaisingEnv(), **kwargs)
    message = info.value.message
    assert expected in message
    assert "MODE: REF2VA" in message and "MOTION: OFF" in message and "full_batch" in message
    assert SYNTHETIC_KEY not in json.dumps(message)
    # Zero calls, no credential read (the raising env proves it), no record read.
    assert scene.transport.calls == []
    assert scene.renderer.calls == []
    assert not scene.cache.exists()
    assert "BRIEF-MARKER" not in message


@pytest.mark.parametrize("label,kwargs,expected", SCOPE_CASES)
def test_scope_error_is_none_for_off(label, kwargs, expected):
    fields = {
        "mode": "off",
        "generation_mode": kwargs.get("generation_mode", "ref2va"),
        "motion_context": kwargs.get("motion_context", False),
        "run_mode": kwargs.get("run_mode", "full_batch"),
        "prompt_pack_connected": kwargs.get("prompt_pack_connected", False),
    }
    assert _enhancement_scope_error(**fields) is None


def test_scope_error_is_none_for_off_with_fl2va():
    # The stronger explicit row: Off keeps today's behaviour for FL2VA too, including a
    # dormant Motion flag and every FL2VA-only combination.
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
    assert (
        _enhancement_scope_error(
            mode="off",
            generation_mode="fl2va",
            motion_context=True,
            run_mode="clip_by_clip",
            prompt_pack_connected=True,
            first_source=True,
            continue_existing_video=True,
            latent_refine=True,
        )
        is None
    )


def test_scope_error_supported_combination_is_none():
    assert (
        _enhancement_scope_error(
            mode="automatic",
            generation_mode="ref2va",
            motion_context=False,
            run_mode="full_batch",
            prompt_pack_connected=False,
        )
        is None
    )


def test_scope_gate_admits_the_supported_fl2va_combination():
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


FL2VA_SCOPE_CASES = (
    (
        "previous_clip_first_source",
        {"first_source": True},
        "Previous-clip First frame",
    ),
    (
        "continue_existing_video",
        {"continue_existing_video": True},
        "Continue existing video",
    ),
    (
        "prompt_pack",
        {"prompt_pack_connected": True},
        "Prompt Pack",
    ),
    (
        "latent_refine",
        {"latent_refine": True},
        "Latent Refine",
    ),
    (
        "run_mode",
        {"run_mode": "clip_by_clip"},
        "run_mode=clip_by_clip",
    ),
)


@pytest.mark.parametrize("label,kwargs,expected", FL2VA_SCOPE_CASES)
def test_scope_gate_refuses_each_unsupported_fl2va_input(label, kwargs, expected):
    fields = {
        "mode": "review_first",
        "generation_mode": "fl2va",
        "motion_context": False,
        "run_mode": "full_batch",
        "prompt_pack_connected": False,
        "first_source": False,
        "continue_existing_video": False,
        "latent_refine": False,
    }
    fields.update(kwargs)
    message = _enhancement_scope_error(**fields)
    assert message is not None, label
    assert expected in message, label
    assert "MODE: REF2VA" not in message, label
    assert "BRIEF-MARKER" not in message
    assert SYNTHETIC_KEY not in message


# --------------------------------------------------------------------------------------
# scenario 2: the media preflight runs before any network work
# --------------------------------------------------------------------------------------
def overfull_scene(tmp_path, *, validated=False):
    """9 pictures + 2 shared videos + 2 effective audio slots = 13 mixed items."""
    clip = make_clip(
        "clip1",
        prompt="<Audio 2>",
        validated=validated,
        local=local_refs(audios=((1, "local-audio"),)),
    )
    return Scene(
        tmp_path,
        [clip],
        refs=tuple(f"pic{index}" for index in range(1, 10)),
        extra_inputs={
            "ref_audio_1": "audio-one",
            "ref_audio_2": "audio-two",
            "ref_video_1": "video-one",
            "ref_video_2": "video-two",
        },
    )


def renderer_limit_message(clip_index, mixed, max_items=MAX_MIXED_REF_ITEMS):
    with pytest.raises(ValueError) as info:
        r2.assert_clip_media_limit(clip_index, {"mixed": mixed}, max_items)
    return str(info.value)


def test_preflight_fails_before_network_with_the_renderer_message(tmp_path):
    scene = overfull_scene(tmp_path)
    with pytest.raises(pe.PreflightError) as info:
        scene.call(mode="automatic", approval=auto_carrier("token-preflight"))
    assert info.value.message == renderer_limit_message(0, 13)
    assert scene.transport.calls == []
    assert scene.renderer.calls == []
    assert not scene.cache.exists()


def test_preflight_skips_a_validated_clip_at_the_same_accounting(tmp_path):
    scene = overfull_scene(tmp_path, validated=True)
    result = scene.call(
        mode="automatic", approval=auto_carrier("token-preflight"), env=RaisingEnv()
    )
    # A Validated clip is not eligible: the empty eligible set makes no paid call and the
    # render proceeds exactly as Off would (zero calls, no credential read).
    assert scene.transport.calls == []
    assert len(scene.renderer.calls) == 1
    assert scene.state(result)["enhancement_status"] == "done"


# --------------------------------------------------------------------------------------
# scenario 3: a Review-first prepare blocks rendering and delivers the UI payload
# --------------------------------------------------------------------------------------
def test_prepare_blocks_rendering_and_delivers_the_ui_payload(tmp_path):
    scene = Scene(
        tmp_path,
        [make_clip("clip1", name="Open field"), make_clip("clip2", name="Close up")],
        refs=("alpha",),
    )
    result = scene.call(mode="review_first")

    outputs = result["result"]
    assert len(outputs) == RETURN_TYPES_LENGTH == 6
    assert all(isinstance(item, FakeExecutionBlocker) for item in outputs)
    assert all(item.message is None for item in outputs)
    assert "execution_error" not in result

    state = scene.state(result)
    assert state["enhancement_status"] == "ready"
    assert state["enhancement_identity"]
    assert [row["clip_id"] for row in state["enhancement_entries"]] == ["clip1", "clip2"]
    # The review preview shows real card names, not the sanitized clip ids.
    assert [row["label"] for row in state["enhancement_entries"]] == ["Open field", "Close up"]
    assert state["generated"] == []
    assert "resume_nonce" not in state
    assert state["generation_mode"] == "ref2va"
    assert state["motion_context"] is False
    assert state["status"] == state["enhancement_message"]
    assert "approve" in state["status"].lower()

    assert scene.renderer.calls == []
    assert len(scene.transport.calls) == 1
    assert scene.transport.calls[0]["ids"] == ["clip1", "clip2"]


def test_blocked_payload_carries_the_cache_derived_id_sets(tmp_path):
    """F2: a prepare/stale/error pass must not wipe the frontend's per-clip cache state.

    The blocked payload carries the cache-derived fields the renderer's own payload uses, with
    the renderer's own semantics (``ref2va_independent.py:1896-1906``): the cached and
    validated id sets, the real ``computed_clip_ids`` (computed and not validated), and an
    empty ``computed_indices`` because Ref2VA Motion OFF is random-access.  An empty
    ``computed_clip_ids`` here would erase every COMPUTED badge and its ↻ discard control.
    """
    scene = Scene(tmp_path, four_clips(validated=(2,)), refs=("alpha",))
    manifest = {
        "segments": [
            {"clip_id": "clip1", "computed": True, "validated": False},
            {"clip_id": "clip2", "computed": True, "validated": True},
            {"clip_id": "clip3", "computed": True, "validated": False},
        ]
    }
    prepared = scene.call(mode="review_first", manifest=manifest)
    state = scene.state(prepared)
    assert state["enhancement_status"] == "ready"
    assert state["cached_clip_ids"] == ["clip1", "clip2", "clip3"]
    assert state["validated_clip_ids"] == ["clip2"]
    assert state["computed_clip_ids"] == ["clip1", "clip3"]
    assert state["computed_indices"] == []
    assert state["cached_count"] == 3
    assert state["validated_count"] == 1

    # The stale pass is a blocked pass too: same cache-derived fields, zero calls.
    identity = state["enhancement_identity"]
    stale = scene.call(
        mode="review_first",
        manifest=manifest,
        approval=identity,
        brief="An edited synthetic brief.",
    )
    stale_state = scene.state(stale)
    assert stale_state["enhancement_status"] == "stale"
    assert stale_state["cached_clip_ids"] == ["clip1", "clip2", "clip3"]
    assert stale_state["validated_clip_ids"] == ["clip2"]
    assert stale_state["computed_clip_ids"] == ["clip1", "clip3"]
    assert stale_state["computed_indices"] == []
    assert len(scene.transport.calls) == 1
    assert scene.renderer.calls == []


def test_the_blocked_payload_mirrors_the_renderers_own_cache_fields(tmp_path):
    """F2: the blocked payload's cache fields equal the renderer payload's for one manifest.

    The reference is the renderer's state export (``ref2va_independent.py:1880-1910``), so the
    frontend needs no special case for an enhancement-only payload.  Both sides are derived
    from the same manifest: two computed-and-unvalidated clips, one validated clip.
    """
    manifest = {
        "segments": [
            {"clip_id": "clip1", "computed": True, "validated": False},
            {"clip_id": "clip2", "computed": True, "validated": True},
            {"clip_id": "clip3", "computed": True, "validated": False},
        ]
    }
    # The renderer's own expression of the same state (`ref2va_independent.py:1903-1906`).
    renderer_fields = {
        "cached_clip_ids": sorted(r2.cached_ids(manifest)),
        "validated_clip_ids": sorted(
            str(segment.get("clip_id"))
            for segment in manifest["segments"]
            if bool(segment.get("validated", False))
        ),
        "computed_clip_ids": sorted(r2.computed_ids(manifest)),
        "computed_indices": [],
    }
    blocked_fields = NS["_enhancement_cache_fields"](manifest)
    assert blocked_fields == renderer_fields
    # The exclusion the schema is about: a validated clip is never also computed.
    assert r2.computed_ids(manifest) == {"clip1", "clip3"}
    assert renderer_fields["computed_clip_ids"] == ["clip1", "clip3"]


def test_extend_enhanced_names_each_picture_slot_of_each_clip(tmp_path):
    """F1 at the production composition level: the wiring, not only the payload builder.

    Two clips share logical Picture 1 and hold different local images at logical Picture 3 -
    the AC2 counterexample.  This drives the real ``_extend_enhanced`` path, so dropping
    ``picture_assets`` from ``_enhancement_scene_request`` degrades every slot to
    ``unattached`` and turns this test red.
    """
    scene = Scene(
        tmp_path,
        [
            make_clip("clip1", local=local_refs(images=((3, "local-a"),))),
            make_clip("clip2", local=local_refs(images=((3, "local-b"),))),
        ],
        refs=("shared",),
    )
    prepared = scene.call(mode="review_first")
    assert len(scene.transport.calls) == 1
    assert scene.state(prepared)["enhancement_status"] == "ready"
    # One distinct image per effective slot identity: shared, local-a, local-b.
    assert scene.image_loads == [content_id(label) for label in ("shared", "local-a", "local-b")]

    body = scene.transport.calls[0]["body"]
    mapping = picture_image_map(body)
    assert set(mapping) == {"clip1", "clip2"}
    assert set(mapping["clip1"]) == {1, 3}
    assert set(mapping["clip2"]) == {1, 3}
    # A shared slot resolves to one label, and the different local images at the same
    # logical slot resolve to different labels.
    assert mapping["clip1"][1] == mapping["clip2"][1]
    assert mapping["clip1"][3] != mapping["clip2"][3]
    assert "unattached" not in mapping["clip1"].values()
    assert "unattached" not in mapping["clip2"].values()

    labels = attached_image_labels(body)
    assert labels == ["image_1", "image_2", "image_3"]
    assert set(mapping["clip1"].values()) | set(mapping["clip2"].values()) <= set(labels)

    # Opaque ordinals only: no content identity, filename or path reaches the wire.
    text = body.decode("utf-8")
    for forbidden in ("shared", "local-a", "local-b"):
        assert content_id(forbidden) not in text
    for forbidden in ("shared.png", "local-a.png", "local-b.png"):
        assert forbidden not in text


def test_a_pass_that_sends_no_request_reads_no_reference_bytes(tmp_path):
    """F6: reference images are loaded lazily, only when a request is actually sent."""
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha", "beta"))
    assert scene.image_loads == []

    prepared = scene.call(mode="review_first")
    assert len(scene.transport.calls) == 1
    assert len(scene.image_loads) == 2
    identity = scene.state(prepared)["enhancement_identity"]

    def unavailable(asset_id):
        raise FileNotFoundError(asset_id)

    scene.image_loader = unavailable
    scene.image_loads = []

    # Zero-call reuse: the same base returns the cached proposal and reads no bytes.
    reused = scene.call(mode="review_first")
    assert len(scene.transport.calls) == 1
    assert scene.state(reused)["enhancement_identity"] == identity
    assert scene.image_loads == []

    # An approval renders the reviewed entries: still no request, still no image I/O.
    rendered = scene.call(mode="review_first", approval=identity)
    assert len(scene.transport.calls) == 1
    assert len(scene.renderer.calls) == 1
    assert scene.state(rendered)["enhancement_status"] == "done"
    assert scene.image_loads == []

    # A stale approval is a zero-call, zero-render, zero-I/O pass as well.
    stale = scene.call(mode="review_first", approval=identity, brief="An edited synthetic brief.")
    assert scene.state(stale)["enhancement_status"] == "stale"
    assert len(scene.transport.calls) == 1
    assert scene.renderer.calls == scene.renderer.calls[:1]
    assert scene.image_loads == []

    # A pass that does need a request still fails on the unavailable reference, and it fails
    # before the credential is read (the raising environment proves the ordering).
    with pytest.raises(pe.EnhancementError) as info:
        scene.call(
            mode="review_first",
            brief="Another edited synthetic brief.",
            env=RaisingEnv(),
        )
    assert info.value.category == "media"
    assert scene.transport.calls == scene.transport.calls[:1]


# --------------------------------------------------------------------------------------
# scenarios 4 and 22: a reuse pass never rewrites the record (F21)
# --------------------------------------------------------------------------------------
def four_clips(validated=()):
    return [
        make_clip(f"clip{index}", validated=index in validated)
        for index in range(1, 5)
    ]


def test_identical_requeue_makes_zero_calls_and_keeps_the_record_bytes(tmp_path):
    scene = Scene(tmp_path, four_clips(), refs=("alpha",))
    first = scene.call(mode="review_first")
    assert len(scene.transport.calls) == 1
    assert scene.transport.calls[0]["ids"] == ["clip1", "clip2", "clip3", "clip4"]
    identity = scene.state(first)["enhancement_identity"]
    entries = scene.state(first)["enhancement_entries"]
    digits_before = hashlib.sha256(scene.record_bytes()).hexdigest()

    second = scene.call(mode="review_first")
    assert len(scene.transport.calls) == 1
    assert scene.state(second)["enhancement_identity"] == identity
    assert scene.state(second)["enhancement_entries"] == entries
    assert hashlib.sha256(scene.record_bytes()).hexdigest() == digits_before


def test_a_reuse_pass_never_rewrites_the_record_then_expands_coverage(tmp_path):
    scene = Scene(tmp_path, four_clips(validated=(2,)), refs=("alpha",))
    first = scene.call(mode="review_first")
    assert len(scene.transport.calls) == 1
    assert scene.transport.calls[0]["ids"] == ["clip1", "clip3", "clip4"]
    identity = scene.state(first)["enhancement_identity"]
    entries = scene.state(first)["enhancement_entries"]
    stored_before = pe.read_proposal(scene.cache, OWNER)
    digits_before = hashlib.sha256(scene.record_bytes()).hexdigest()

    # Identical re-queue: zero calls, same identity and entries, byte-identical record.
    for _ in range(2):
        again = scene.call(mode="review_first")
        assert len(scene.transport.calls) == 1
        assert scene.state(again)["enhancement_identity"] == identity
        assert scene.state(again)["enhancement_entries"] == entries
        assert hashlib.sha256(scene.record_bytes()).hexdigest() == digits_before
    assert pe.read_proposal(scene.cache, OWNER) == stored_before

    # Un-validate the previously excluded clip: exactly one supplemental call for it.
    expanded = scene.call(mode="review_first", clips=four_clips())
    assert len(scene.transport.calls) == 2
    assert scene.transport.calls[1]["ids"] == ["clip2"]
    merged = pe.read_proposal(scene.cache, OWNER)
    assert [entry.clip_id for entry in merged.entries] == ["clip1", "clip3", "clip4", "clip2"]
    assert [entry for entry in merged.entries if entry.clip_id != "clip2"] == list(
        stored_before.entries
    )
    assert scene.state(expanded)["enhancement_identity"] != identity


# --------------------------------------------------------------------------------------
# scenario 5: a lock-only change keeps identity and approval
# --------------------------------------------------------------------------------------
def test_lock_only_change_keeps_identity_and_approval(tmp_path):
    scene = Scene(tmp_path, four_clips(), refs=("alpha",))
    prepared = scene.call(mode="review_first")
    identity = scene.state(prepared)["enhancement_identity"]
    entries = scene.state(prepared)["enhancement_entries"]
    assert len(scene.transport.calls) == 1

    locked = four_clips(validated=(1,))
    again = scene.call(mode="review_first", clips=locked)
    assert len(scene.transport.calls) == 1
    assert scene.state(again)["enhancement_identity"] == identity
    assert scene.state(again)["enhancement_status"] == "ready"

    approved = scene.call(mode="review_first", clips=locked, approval=identity)
    assert len(scene.transport.calls) == 1
    assert len(scene.renderer.calls) == 1
    assert [row["clip_id"] for row in entries] == ["clip1", "clip2", "clip3", "clip4"]
    applied = scene.renderer.calls[0][1]["applied_prompts"]
    assert set(applied) == {"clip1", "clip2", "clip3", "clip4"}
    assert applied == {row["clip_id"]: row["prompt"] for row in entries}
    state = scene.state(approved)
    assert state["enhancement_status"] == "done"
    # The one-shot approval is neither persisted into the saved clips nor kept in the
    # record: the UI carries the identity it may re-submit, never a stored approval.
    assert identity not in state["clips_json"]
    assert "enhancement_approval" not in state
    record_payload = json.loads(scene.record_path().read_text(encoding="utf-8"))
    assert "approval" not in record_payload


# --------------------------------------------------------------------------------------
# scenario 6: an admitted Automatic run always requests every eligible clip
# --------------------------------------------------------------------------------------
def test_automatic_admitted_run_requests_every_eligible_clip(tmp_path):
    """Supersedes CA-01's Automatic coverage completion (see the Replaces declaration).

    An Automatic Run is one fresh full proposal per admitted run, so a second run with a
    distinct token asks for every eligible clip again instead of only the newly eligible
    one.  Coverage completion itself survives on the Review-first path
    (``test_a_reuse_pass_never_rewrites_the_record_then_expands_coverage``) and in the
    fresh-Run oracle of ``tests/test_prompt_regeneration_flow.py``.
    """
    scene = Scene(tmp_path, four_clips(validated=(2,)), refs=("alpha",))
    first = scene.call(mode="automatic", approval=auto_carrier("token-run-1"))
    assert len(scene.transport.calls) == 1
    assert len(scene.renderer.calls) == 1
    assert scene.transport.calls[0]["ids"] == ["clip1", "clip3", "clip4"]
    identity = scene.state(first)["enhancement_identity"]

    expanded = scene.call(
        mode="automatic", approval=auto_carrier("token-run-2"), clips=four_clips()
    )
    assert len(scene.transport.calls) == 2
    assert scene.transport.calls[1]["ids"] == ["clip1", "clip2", "clip3", "clip4"]
    assert len(scene.renderer.calls) == 2
    assert scene.state(expanded)["enhancement_identity"] != identity
    covered = pe.read_proposal(scene.cache, OWNER)
    assert [entry.clip_id for entry in covered.entries] == [
        "clip1",
        "clip2",
        "clip3",
        "clip4",
    ]


# --------------------------------------------------------------------------------------
# scenario 7: every true base edit, and an explicit refresh, is one full request
# --------------------------------------------------------------------------------------
def base_edit_cases():
    two_audio = {"ref_audio_1": "audio-one", "ref_audio_2": "audio-two"}

    def clips(name="", duration=1.0, prompt="", order=False):
        items = [
            make_clip("clip1", name=name or "Clip one", duration=duration, prompt=prompt),
            make_clip("clip2", name="Clip two"),
        ]
        return list(reversed(items)) if order else items

    return [
        ("brief", dict(brief="An edited synthetic brief."), None, None),
        ("system prompt", dict(system_prompt="An edited synthetic system prompt."), None, None),
        ("model", dict(model="other-marker/synthetic-model"), None, None),
        ("clip name", dict(), clips(name="Renamed clip one"), None),
        ("clip duration", dict(), clips(duration=2.0), None),
        ("clip order", dict(), clips(order=True), None),
        ("reference content", dict(), None, refs_json("gamma", "beta")),
        ("audio selection", dict(), clips(prompt="<Audio 2>"), None),
        ("refresh", dict(refresh_revision=1), None, None),
    ]


@pytest.mark.parametrize("label,call_kwargs,clips,edited_refs", base_edit_cases())
def test_true_base_edits_request_one_full_proposal(tmp_path, label, call_kwargs, clips, edited_refs):
    scene = Scene(
        tmp_path,
        [
            make_clip("clip1", name="Clip one"),
            make_clip("clip2", name="Clip two"),
        ],
        refs=("alpha", "beta"),
        extra_inputs={"ref_audio_1": "audio-one", "ref_audio_2": "audio-two"},
    )
    scene.call(mode="automatic", approval=auto_carrier(unique_auto_token("token-edit-a")))
    assert len(scene.transport.calls) == 1
    assert scene.transport.calls[0]["ids"] == ["clip1", "clip2"]

    scene.call(
        mode="automatic",
        approval=auto_carrier(unique_auto_token("token-edit-b")),
        clips=clips,
        refs_json=edited_refs,
        **call_kwargs,
    )
    assert len(scene.transport.calls) == 2, f"{label} must be one full request"
    assert sorted(scene.transport.calls[1]["ids"]) == ["clip1", "clip2"]


# --------------------------------------------------------------------------------------
# scenario 8: audio-content replacement is a renderer-side fact, never a new request
# --------------------------------------------------------------------------------------
def test_audio_content_replacement_makes_zero_provider_calls(tmp_path):
    scene = Scene(
        tmp_path,
        [make_clip("clip1"), make_clip("clip2")],
        refs=("alpha",),
        extra_inputs={"ref_audio_1": "audio-A"},
    )
    # The same token twice is one admitted run: the second delivery answers from the
    # remembered proposal with no provider call (the replacement AUDIO value is a
    # renderer-side fact, not a proposal input).
    first = scene.call(mode="automatic", approval=auto_carrier("token-audio"))
    assert len(scene.transport.calls) == 1
    assert len(scene.renderer.calls) == 1

    scene.extra_inputs = {"ref_audio_1": "audio-B"}
    second = scene.call(mode="automatic", approval=auto_carrier("token-audio"))
    assert len(scene.transport.calls) == 1
    assert len(scene.renderer.calls) == 2
    assert scene.state(second)["enhancement_identity"] == scene.state(first)["enhancement_identity"]
    # The replacement AUDIO value reaches the renderer, which alone decides the checkpoint;
    # the prompt set is unchanged and no provider call was made.
    replacement = scene.renderer.calls[1][1]
    assert replacement["kwargs"]["ref_audio_1"] == "audio-B"
    assert replacement["applied_prompts"] == scene.renderer.calls[0][1]["applied_prompts"]


# --------------------------------------------------------------------------------------
# scenarios 9 and 10: stale approvals, digest-derived closed-vocabulary categories
# --------------------------------------------------------------------------------------
def test_stale_approval_categories_come_from_the_persisted_record(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))
    prepared = scene.call(mode="review_first")
    identity = scene.state(prepared)["enhancement_identity"]
    assert len(scene.transport.calls) == 1

    stale = scene.call(mode="review_first", approval=identity, brief="An edited synthetic brief.")
    assert len(scene.transport.calls) == 1
    assert scene.renderer.calls == []
    state = scene.state(stale)
    assert state["enhancement_status"] == "stale"
    assert tuple(state["enhancement_change_categories"]) == ("brief",)
    assert state["enhancement_entries"] == []
    assert "out of date" in state["enhancement_message"].lower()
    assert len(stale["result"]) == 6
    assert all(isinstance(item, FakeExecutionBlocker) for item in stale["result"])
    assert all(item.message is None for item in stale["result"])

    # No record present at all: the only safe category is the closed "inputs changed".
    empty = Scene(tmp_path / "empty", [make_clip("clip1")], refs=("alpha",))
    without_record = empty.call(mode="review_first", approval="f" * 64)
    assert tuple(empty.state(without_record)["enhancement_change_categories"]) == (
        pe.CHANGE_UNKNOWN,
    )
    assert empty.transport.calls == []
    assert empty.renderer.calls == []


LINKED_CASES = (
    ("system prompt", dict(system_prompt="An edited synthetic system prompt."), None, "system prompt"),
    ("model", dict(model="other-marker/synthetic-model"), None, "model"),
    ("reference content", dict(), refs_json("gamma"), "clips/references"),
)


@pytest.mark.parametrize("label,call_kwargs,edited_refs,expected", LINKED_CASES)
def test_linked_upstream_changes_invisible_to_the_ui_are_stale(
    tmp_path, label, call_kwargs, edited_refs, expected
):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))
    prepared = scene.call(mode="review_first")
    identity = scene.state(prepared)["enhancement_identity"]

    stale = scene.call(
        mode="review_first",
        approval=identity,
        refs_json=edited_refs,
        **call_kwargs,
    )
    assert len(scene.transport.calls) == 1
    assert scene.renderer.calls == []
    assert tuple(scene.state(stale)["enhancement_change_categories"]) == (expected,)


# --------------------------------------------------------------------------------------
# scenario 11: composed end-to-end down to the render spy (AC4)
# --------------------------------------------------------------------------------------
def test_composed_end_to_end_down_to_the_render_spy(tmp_path):
    scene = Scene(
        tmp_path,
        [make_clip("clip1", name="Opening"), make_clip("clip2", name="Finale")],
        refs=("alpha",),
    )
    prepared = scene.call(mode="review_first")
    assert len(scene.transport.calls) == 1
    identity = scene.state(prepared)["enhancement_identity"]

    edited_refs = refs_json("gamma")
    stale = scene.call(mode="review_first", approval=identity, refs_json=edited_refs)
    assert len(scene.transport.calls) == 1
    assert scene.renderer.calls == []
    assert scene.state(stale)["enhancement_status"] == "stale"

    reprepared = scene.call(mode="review_first", refs_json=edited_refs)
    assert len(scene.transport.calls) == 2
    assert scene.state(reprepared)["enhancement_status"] == "ready"
    new_identity = scene.state(reprepared)["enhancement_identity"]
    assert new_identity != identity

    rendered = scene.call(mode="review_first", refs_json=edited_refs, approval=new_identity)
    assert len(scene.transport.calls) == 2
    assert len(scene.renderer.calls) == 1
    assert scene.state(rendered)["enhancement_status"] == "done"

    spy_call = scene.renderer.calls[0][1]
    assert spy_call["enhancement_active"] is True
    assert spy_call["resolved_refs"] == _parse_refs_json(edited_refs)
    reviewed = {
        row["clip_id"]: row["prompt"]
        for row in scene.state(reprepared)["enhancement_entries"]
    }
    assert spy_call["applied_prompts"] == reviewed
    assert set(spy_call) == set(inspect.signature(r2.run).parameters) - {"extender_instance"}
    # The renderer's own status line survives the payload merge.
    assert scene.state(rendered)["status"] == "Ref2VA independent full_batch | synthetic render"


# --------------------------------------------------------------------------------------
# scenario 12: the fresh-Run oracle (replaces the superseded Automatic-reuse assertion)
# --------------------------------------------------------------------------------------
def test_automatic_requires_a_token_and_a_duplicate_token_never_re_requests(tmp_path):
    """CA-02: an Automatic Run is one fresh proposal per admitted-run token.

    A token-less Automatic submission is a named refusal with zero work; one token requests
    exactly once and renders only the proposal its own run published; a duplicate delivery
    of that token makes no further request and answers from the remembered proposal.
    """
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))

    # A submission the client never produced (no token) is refused before any work.
    with pytest.raises(pe.ConfigurationError) as info:
        scene.call(mode="automatic", approval="", env=RaisingEnv())
    assert info.value.category == "carrier"
    assert "Run button" in info.value.message
    assert scene.transport.calls == []
    assert scene.renderer.calls == []
    assert not scene.record_path().exists()

    # One token: exactly one request, and the renderer receives exactly what it published.
    scene.transport.prompt_for = lambda clip_id: f"Admitted run prompt for {clip_id}."
    state = scene.state(scene.call(mode="automatic", approval=auto_carrier("token-a")))
    assert len(scene.transport.calls) == 1
    assert len(scene.renderer.calls) == 1
    assert state["enhancement_status"] == "done"
    assert state["enhancement_request_id"] == "token-a"
    assert [row["clip_id"] for row in state["enhancement_entries"]] == ["clip1", "clip2"]
    assert scene.renderer.calls[0][1]["applied_prompts"] == {
        row["clip_id"]: row["prompt"] for row in state["enhancement_entries"]
    }

    # A duplicate delivery of the same token never re-requests and keeps the same text.
    retry = scene.state(scene.call(mode="automatic", approval=auto_carrier("token-a")))
    assert len(scene.transport.calls) == 1
    assert len(scene.renderer.calls) == 2
    assert retry["enhancement_identity"] == state["enhancement_identity"]
    assert retry["enhancement_entries"] == state["enhancement_entries"]
    assert scene.renderer.calls[1][1]["applied_prompts"] == scene.renderer.calls[0][1][
        "applied_prompts"
    ]


# --------------------------------------------------------------------------------------
# scenario 13: fail-closed - the one failure-shape table (F16/F27)
# --------------------------------------------------------------------------------------
def test_validation_failure_is_a_silent_error_payload(tmp_path):
    scene = Scene(
        tmp_path,
        [make_clip("clip1")],
        refs=("alpha",),
        extra_inputs={"ref_audio_1": "audio-one"},
    )
    scene.transport.prompt_for = lambda clip_id: "Names <Audio 2>, outside the fixed selection."
    result = scene.call(mode="automatic", approval=auto_carrier("token-invalid"))

    state = scene.state(result)
    assert state["enhancement_status"] == "error"
    assert "fixed audio selection" in state["enhancement_message"]
    assert len(result["result"]) == 6
    assert all(isinstance(item, FakeExecutionBlocker) for item in result["result"])
    assert scene.renderer.calls == []
    assert not scene.record_path().exists()
    for text in payload_strings(result["ui"]):
        assert SYNTHETIC_KEY not in text


def test_provider_failure_is_a_bounded_silent_error_payload(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))
    scene.transport.failure = (500, b'{"error": "synthetic upstream failure"}')
    result = scene.call(mode="automatic", approval=auto_carrier("token-failure"))

    state = scene.state(result)
    assert state["enhancement_status"] == "error"
    message = state["enhancement_message"]
    assert message and len(message) <= 400
    assert SYNTHETIC_KEY not in message
    assert str(tmp_path) not in message
    assert scene.renderer.calls == []
    assert not scene.record_path().exists()


def test_accounting_closure_converts_the_renderer_value_error():
    assignment = types.SimpleNamespace(
        picture_slots=(), video_slots=(), audio_slots=tuple(range(1, 14))
    )
    check = _enhancement_accounting_check([assignment], MAX_MIXED_REF_ITEMS)
    with pytest.raises(pe.PreflightError) as info:
        check("clip1", "a synthetic prompt")
    assert info.value.message == renderer_limit_message(0, 13)


def test_post_validation_preflight_error_raises_instead_of_a_silent_error(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))
    assignment = types.SimpleNamespace(
        picture_slots=(), video_slots=(), audio_slots=tuple(range(1, 14))
    )
    clips = [make_clip("clip1")]
    facts = [
        {
            "id": "clip1",
            "name": "CLIP1",
            "duration": 1.0,
            "pictures": [],
            "videos": [],
            "audio_slots": [1],
        }
    ]
    scene_request = pe.SceneRequest(
        system_prompt=SYSTEM_PROMPT,
        brief=BRIEF,
        model=MODEL,
        clips=(
            pe.RequestClip(
                clip_id="clip1",
                label="CLIP1",
                duration_seconds=1.0,
                picture_slots=(),
                video_slots=(),
                audio_slots=(1,),
            ),
        ),
        images=(),
    )
    with pytest.raises(pe.PreflightError) as info:
        _resolve_enhancement_execution(
            mode="automatic",
            approval="",
            brief=BRIEF,
            system_prompt=SYSTEM_PROMPT,
            model=MODEL,
            refresh_revision=0,
            clips=clips,
            facts=facts,
            scene_factory=lambda: scene_request,
            cache_root=scene.cache,
            owner=OWNER,
            accounting_check=_enhancement_accounting_check([assignment], MAX_MIXED_REF_ITEMS),
            transport=scene.transport,
            env={"OPENAI_API_KEY": SYNTHETIC_KEY},
        )
    assert info.value.message == renderer_limit_message(0, 13)
    assert scene.renderer.calls == []
    assert not scene.record_path().exists()
    assert len(scene.transport.calls) == 1


def test_record_write_failure_raises_without_rendering(tmp_path, monkeypatch):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))

    def _boom(*args, **kwargs):
        raise pe.EnhancementError("write", "Proposal record could not be written.")

    monkeypatch.setattr(pe, "write_proposal", _boom)
    with pytest.raises(pe.EnhancementError) as info:
        scene.call(mode="review_first")
    assert info.value.message == "Proposal record could not be written."
    assert scene.renderer.calls == []
    assert not scene.record_path().exists()


# --------------------------------------------------------------------------------------
# scenario 14: the disabled state is a no-op
# --------------------------------------------------------------------------------------
def test_disabled_state_is_a_no_op(tmp_path):
    cache = tmp_path / "never_created"
    decision = _resolve_enhancement_execution(
        mode="off",
        approval="f" * 64,
        brief=BRIEF,
        system_prompt=SYSTEM_PROMPT,
        model=MODEL,
        refresh_revision=3,
        clips=[make_clip("clip1")],
        facts=[],
        scene_factory=None,
        cache_root=cache,
        owner=OWNER,
        accounting_check=None,
        transport=ExplodingTransport(),
        env=RaisingEnv(),
    )
    assert decision == {"kind": "off"}
    assert not cache.exists()
    assert NS["_enhancement_mode"]("nonsense") == pe.MODE_OFF
    assert NS["_enhancement_mode"](None) == pe.MODE_OFF


# --------------------------------------------------------------------------------------
# scenario 15: tag-syntax parity with the conditioning constants
# --------------------------------------------------------------------------------------
def test_tag_syntax_matches_the_conditioning_constants():
    tree = module_tree()
    extracted = {"re": re}
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name)
            and target.id in {"_PICTURE_TAG_RE", "_VIDEO_TAG_RE", "_AUDIO_TAG_RE"}
            for target in node.targets
        ):
            exec(
                compile(ast.Module(body=[node], type_ignores=[]), "extender.py", "exec"),
                extracted,
            )
    assert extracted["_PICTURE_TAG_RE"].pattern == pe.PICTURE_TAG_RE.pattern
    assert extracted["_VIDEO_TAG_RE"].pattern == pe.VIDEO_TAG_RE.pattern
    assert extracted["_AUDIO_TAG_RE"].pattern == pe.AUDIO_TAG_RE.pattern
    assert extracted["_PICTURE_TAG_RE"].flags == pe.PICTURE_TAG_RE.flags
    assert extracted["_VIDEO_TAG_RE"].flags == pe.VIDEO_TAG_RE.flags
    assert extracted["_AUDIO_TAG_RE"].flags == pe.AUDIO_TAG_RE.flags

    prompt = "<Picture 1> <picture 2> <Video 3> <Audio 2> <audio 1> <Picture x>"
    pairs = (
        (extracted["_PICTURE_TAG_RE"], pe.PICTURE_TAG_RE),
        (extracted["_VIDEO_TAG_RE"], pe.VIDEO_TAG_RE),
        (extracted["_AUDIO_TAG_RE"], pe.AUDIO_TAG_RE),
    )
    for host, shared in pairs:
        assert [match.group(1) for match in host.finditer(prompt)] == [
            match.group(1) for match in shared.finditer(prompt)
        ]


# --------------------------------------------------------------------------------------
# scenario 16: the blocked-result shape is stable
# --------------------------------------------------------------------------------------
def test_blocked_result_shape_is_stable():
    result = _blocked_result({"status": "ready"}, blocker=FakeExecutionBlocker)
    assert len(result["result"]) == RETURN_TYPES_LENGTH == 6
    assert all(isinstance(item, FakeExecutionBlocker) for item in result["result"])
    assert all(item.message is None for item in result["result"])
    assert "execution_error" not in result
    assert result["ui"]["h3_extender_state"] == [{"status": "ready"}]
    assert len(_blocked_result({}, blocker=FakeExecutionBlocker, count=2)["result"]) == 2


# --------------------------------------------------------------------------------------
# scenario 17: the empty eligible set makes no paid call (F10)
# --------------------------------------------------------------------------------------
def test_empty_eligible_set_makes_no_paid_call(tmp_path):
    all_validated = [make_clip(f"clip{index}", validated=True) for index in range(1, 3)]

    # (c) with no record: zero calls, an empty-entry proposal written and reused.
    automatic = Scene(tmp_path / "auto", all_validated, refs=("alpha",))
    first = automatic.call(
        mode="automatic", approval=auto_carrier("token-empty-1"), env=RaisingEnv()
    )
    assert automatic.transport.calls == []
    assert len(automatic.renderer.calls) == 1
    assert automatic.state(first)["enhancement_status"] == "done"
    assert automatic.renderer.calls[0][1]["applied_prompts"] == {}
    stored = pe.read_proposal(automatic.cache, OWNER)
    assert stored is not None and stored.entries == ()
    first_identity = automatic.state(first)["enhancement_identity"]
    assert first_identity == stored.identity

    second = automatic.call(
        mode="automatic", approval=auto_carrier("token-empty-2"), env=RaisingEnv()
    )
    assert automatic.transport.calls == []
    assert len(automatic.renderer.calls) == 2
    assert automatic.state(second)["enhancement_identity"] == first_identity
    assert automatic.renderer.calls[1][1]["applied_prompts"] == {}

    # (b) Review first: zero calls, ready with zero entries, never an error.
    review = Scene(tmp_path / "review", all_validated, refs=("alpha",))
    prepared = review.call(mode="review_first", env=RaisingEnv())
    state = review.state(prepared)
    assert review.transport.calls == []
    assert state["enhancement_status"] == "ready"
    assert state["enhancement_entries"] == []
    assert review.renderer.calls == []
    assert len(prepared["result"]) == 6


# --------------------------------------------------------------------------------------
# scenario 17b: an Automatic Run over an empty eligible set keeps the reviewed record (R2-B1)
# --------------------------------------------------------------------------------------
def test_automatic_run_over_an_all_validated_set_keeps_the_reviewed_record(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1"), make_clip("clip2")], refs=("alpha",))
    prepared = scene.call(mode="review_first")
    stored = pe.read_proposal(scene.cache, OWNER)
    assert stored is not None
    assert [entry.clip_id for entry in stored.entries] == ["clip1", "clip2"]
    reviewed = list(scene.state(prepared)["enhancement_entries"])
    assert [row["clip_id"] for row in reviewed] == ["clip1", "clip2"]
    before = scene.record_bytes()
    assert len(scene.transport.calls) == 1
    scene.renderer.calls.clear()

    all_validated = [make_clip("clip1", validated=True), make_clip("clip2", validated=True)]
    token = unique_auto_token("empty-kept")
    result = scene.call(
        mode="automatic",
        clips=all_validated,
        approval=auto_carrier(token),
        env=RaisingEnv(),
    )

    # An empty eligible set has no work: no request, no publication, no render, and the
    # reviewed record is byte-identical instead of being replaced by an empty proposal.
    assert len(scene.transport.calls) == 1
    assert scene.record_bytes() == before
    kept = pe.read_proposal(scene.cache, OWNER)
    assert kept is not None
    assert kept.identity == stored.identity
    assert [entry.clip_id for entry in kept.entries] == ["clip1", "clip2"]
    assert [entry.prompt for entry in kept.entries] == [entry.prompt for entry in stored.entries]
    assert scene.renderer.calls == [], "an empty eligible set renders nothing"

    # The bounded payload reflects the unchanged proposal, not a fresh empty one.
    state = scene.state(result)
    assert state["enhancement_status"] == "ready"
    assert state["enhancement_identity"] == stored.identity
    assert state["enhancement_entries"] == reviewed
    assert state["enhancement_request_id"] == token
    assert "Validated" in state["enhancement_message"]
    assert 0 < len(state["enhancement_message"]) <= 400

    # The kept proposal still renders its exact reviewed text when it is approved.
    approved = scene.call(
        mode="review_first", clips=all_validated, approval=stored.identity
    )
    assert len(scene.transport.calls) == 1
    assert len(scene.renderer.calls) == 1
    assert scene.renderer.calls[0][1]["applied_prompts"] == {
        row["clip_id"]: row["prompt"] for row in reviewed
    }


# --------------------------------------------------------------------------------------
# scenario 18: the extend() call site and the complete render-input pin (F02, static)
# --------------------------------------------------------------------------------------
def declared_key_down(node):
    """The ``{key: value}`` pairs of a dict literal, with keys as plain strings."""
    assert isinstance(node, ast.Dict)
    pairs = {}
    for key, value in zip(node.keys, node.values):
        assert isinstance(key, ast.Constant) and isinstance(key.value, str)
        pairs[key.value] = value
    return pairs


def test_extend_call_site_and_render_input_pin():
    tree = module_tree()
    extend = method_node(tree, "MiniMaxH3Extender", "extend")

    calls = [
        node
        for node in ast.walk(extend)
        if isinstance(node, ast.Call) and called_name(node) == "_extend_enhanced"
    ]
    assert len(calls) == 1, "extend() must call the orchestrator exactly once"
    call = calls[0]

    # It is guarded by a comparison of the normalized mode against Off.
    guards = [
        node
        for node in ast.walk(extend)
        if isinstance(node, ast.If)
        and any(
            isinstance(item, ast.Call) and called_name(item) == "_extend_enhanced"
            for statement in node.body
            for item in ast.walk(statement)
        )
    ]
    assert len(guards) == 1
    test = guards[0].test
    assert isinstance(test, ast.Compare)
    assert isinstance(test.left, ast.Name) and test.left.id == "mode"
    assert len(test.ops) == 1 and isinstance(test.ops[0], ast.NotEq)
    comparator = test.comparators[0]
    assert isinstance(comparator, ast.Attribute) and comparator.attr == "MODE_OFF"
    assert isinstance(comparator.value, ast.Name) and comparator.value.id == "pe"

    # Ordering: after the prompt-pack normalization, before the sync and both dispatches.
    def first_call_line(name):
        nodes = [
            node
            for node in ast.walk(extend)
            if isinstance(node, ast.Call) and called_name(node).split(".")[-1] == name
        ]
        assert nodes, f"extend() does not call {name}"
        return min(node.lineno for node in nodes)

    assert first_call_line("_normalize_external_prompt_pack") < call.lineno
    assert call.lineno < first_call_line("_sync_clips_from_prompt_pack")
    assert call.lineno < first_call_line("_extend_fl2va")
    assert call.lineno < first_call_line("_run_ref2va_independent")

    # The two moved pure assignments are reachable before the branch.
    assignments = {}
    for node in ast.walk(extend):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(
            node.targets[0], ast.Name
        ):
            assignments.setdefault(node.targets[0].id, node)
    assert assignments["owner"].lineno < call.lineno
    assert assignments["requested_export_profile"].lineno < call.lineno
    assert called_name(assignments["requested_export_profile"].value) == (
        "_final_decode_profile_from_prompt"
    )
    owner_value = assignments["owner"].value
    assert isinstance(owner_value, ast.Call) and called_name(owner_value) == "str"

    keywords = {keyword.arg: keyword.value for keyword in call.keywords if keyword.arg}
    for required in ("renderer", "blocker", "image_loader", "cache_root", "manifest",
                     "transport", "env", "render_inputs"):
        assert required in keywords, f"the call site must pass {required}="
    assert keywords["renderer"] is not None
    assert isinstance(keywords["renderer"], ast.Name) and keywords["renderer"].id == (
        "_run_ref2va_independent"
    )
    assert isinstance(keywords["blocker"], ast.Call) and called_name(
        keywords["blocker"]
    ) == "_require_execution_blocker"

    # render_inputs is a dict literal with every run() keyword the orchestrator does not
    # pass explicitly, and each value expression is the documented source.
    pairs = declared_key_down(keywords["render_inputs"])
    run_parameters = list(inspect.signature(r2.run).parameters)[1:]
    expected = set(run_parameters) - RUN_EXPLICIT_KEYWORDS
    assert set(pairs) == expected == RENDER_INPUT_KEYS

    same_named = expected - {
        "audio_vae",
        "export_profile",
        "kwargs",
        "continue_existing_video",
        "continue_video_resize",
        "sigmas",
    }
    assert len(same_named) == 22
    for name in same_named:
        assert isinstance(pairs[name], ast.Name) and pairs[name].id == name

    audio_vae = pairs["audio_vae"]
    assert isinstance(audio_vae, ast.Call) and called_name(audio_vae) == "kwargs.get"
    assert isinstance(audio_vae.args[0], ast.Constant) and audio_vae.args[0].value == "audio_vae"
    assert isinstance(pairs["export_profile"], ast.Name)
    assert pairs["export_profile"].id == "requested_export_profile"
    assert isinstance(pairs["kwargs"], ast.Name) and pairs["kwargs"].id == "kwargs"
    assert isinstance(pairs["continue_existing_video"], ast.Name)
    assert pairs["continue_existing_video"].id == "continue_existing_video"
    assert isinstance(pairs["continue_video_resize"], ast.Name)
    assert pairs["continue_video_resize"].id == "continue_video_resize"
    assert isinstance(pairs["sigmas"], ast.Name) and pairs["sigmas"].id == "external_sigmas"

    # The orchestrator's own renderer call: the eight explicit keywords plus one **
    # expansion, with enhancement_active passed as the literal True.
    enhanced = function_node(tree, "_extend_enhanced")

    # The unsupported-combination gate is the very first executable statement of the
    # enabled path.
    statements = list(enhanced.body)
    if (
        statements
        and isinstance(statements[0], ast.Expr)
        and isinstance(statements[0].value, ast.Constant)
        and isinstance(statements[0].value.value, str)
    ):
        statements = statements[1:]
    first = statements[0]
    assert isinstance(first, ast.Assign)
    assert called_name(first.value) == "_enhancement_scope_error"
    gate = statements[1]
    assert isinstance(gate, ast.If)
    raised = next(node for node in ast.walk(gate) if isinstance(node, ast.Raise))
    assert called_name(raised.exc) == "pe.ConfigurationError"
    render_calls = [
        node
        for node in ast.walk(enhanced)
        if isinstance(node, ast.Call) and called_name(node) == "renderer"
    ]
    assert len(render_calls) == 1
    render_call = render_calls[0]
    names = [keyword.arg for keyword in render_call.keywords]
    assert names.count(None) == 1
    expanded = next(
        keyword for keyword in render_call.keywords if keyword.arg is None
    )
    assert isinstance(expanded.value, ast.Name) and expanded.value.id == "render_inputs"
    assert {name for name in names if name} == RUN_EXPLICIT_KEYWORDS
    active = next(
        keyword for keyword in render_call.keywords if keyword.arg == "enhancement_active"
    )
    assert isinstance(active.value, ast.Constant) and active.value.value is True


# --------------------------------------------------------------------------------------
# scenario 19: the INPUT_TYPES socket-order pin (F06b / AC1)
# --------------------------------------------------------------------------------------
def test_input_types_socket_order_pin():
    tree = module_tree()
    node = method_node(tree, "MiniMaxH3Extender", "INPUT_TYPES")
    # Bind the method body without its ``@classmethod`` decorator so it execs standalone.
    node.decorator_list = []
    namespace = {
        "__builtins__": builtins,
        "comfy": types.SimpleNamespace(
            samplers=types.SimpleNamespace(
                SAMPLER_NAMES=["euler", "dpmpp_2m"],
                SCHEDULER_NAMES=["simple", "karras"],
            )
        ),
        "pe": pe,
        "DEFAULT_MEGAPIXELS": 0.40,
        "REF_PACK_TYPE": REF_PACK_TYPE,
        "PROMPT_PACK_TYPE": PROMPT_PACK_TYPE,
        "_state_json": lambda *a, **k: "{}",
        "_default_clip": lambda index=0: {"id": f"clip_{index + 1}"},
        "_refs_json": lambda refs: "{}",
        "_empty_refs": lambda: [None] * MAX_IMAGE_REFS,
        "list": list,
    }
    exec(
        compile(ast.Module(body=[node], type_ignores=[]), "extender.py", "exec"), namespace
    )
    declared = namespace["INPUT_TYPES"](
        types.SimpleNamespace(__name__="MiniMaxH3Extender")
    )

    required = list(declared["required"])
    optional = list(declared["optional"])
    assert required == PINNED_REQUIRED_ORDER
    assert optional[: len(PINNED_OPTIONAL_ORDER)] == PINNED_OPTIONAL_ORDER
    assert optional[len(PINNED_OPTIONAL_ORDER):] == NEW_INPUT_ORDER
    assert list(declared["hidden"]) == ["unique_id", "prompt"]

    mode = declared["optional"]["enhancement_mode"]
    assert list(mode[0]) == ["off", "automatic", "review_first"]
    assert mode[1]["default"] == "off"

    assert declared["optional"]["scene_brief"][0] == "STRING"
    assert declared["optional"]["scene_brief"][1]["default"] == ""
    assert declared["optional"]["scene_brief"][1]["multiline"] is True
    assert declared["optional"]["enhancement_system_prompt"][0] == "STRING"
    assert declared["optional"]["enhancement_system_prompt"][1]["multiline"] is True
    assert declared["optional"]["enhancement_model"][0] == "STRING"
    assert declared["optional"]["enhancement_model"][1]["default"] == ""
    refresh = declared["optional"]["enhancement_refresh"]
    assert refresh[0] == "INT"
    assert refresh[1]["default"] == 0 and refresh[1]["min"] == 0
    approval = declared["optional"]["enhancement_approval"]
    assert approval[0] == "STRING" and approval[1]["default"] == ""
    seeds = declared["optional"]["bulk_randomize_seeds"]
    assert seeds[0] == "BOOLEAN" and seeds[1]["default"] is False


# --------------------------------------------------------------------------------------
# scenario 20: stale categories stay closed-vocabulary, no payload leaks inputs
# --------------------------------------------------------------------------------------
def test_stale_categories_stay_closed_vocabulary():
    digests = {key: content_id(key) for key in pe.COMPONENT_KEYS}
    good = {"components": dict(digests), "covered": ("clip1",), "eligible": ("clip1",)}
    extra = {
        "components": {**digests, "unexpected": content_id("unexpected")},
        "covered": ("clip1",),
        "eligible": ("clip1",),
    }
    assert pe.approval_change_categories(extra, good) == (pe.CHANGE_UNKNOWN,)
    broken = {"components": digests, "covered": None, "eligible": ("clip1",)}
    assert pe.approval_change_categories(broken, good) == (pe.CHANGE_UNKNOWN,)


def test_a_record_with_a_missing_digest_is_rejected_and_stays_unknown(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))
    root = pe.proposal_root(scene.cache)
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": pe.PROPOSAL_SCHEMA_VERSION,
        "base_fingerprint": content_id("base"),
        "identity": content_id("identity"),
        "entries": [],
        "components": {"brief": content_id("brief")},
    }
    scene.record_path().write_text(json.dumps(payload), encoding="utf-8")
    assert pe.read_proposal(scene.cache, OWNER) is None

    stale = scene.call(mode="review_first", approval=content_id("identity"))
    state = scene.state(stale)
    assert state["enhancement_status"] == "stale"
    assert tuple(state["enhancement_change_categories"]) == (pe.CHANGE_UNKNOWN,)
    assert scene.transport.calls == []
    assert scene.renderer.calls == []

    text = json.dumps(state)
    assert BRIEF not in text
    assert SYSTEM_PROMPT not in text
    assert MODEL not in text


def test_no_payload_string_contains_the_brief_system_prompt_or_model(tmp_path):
    scene = Scene(tmp_path, [make_clip("clip1")], refs=("alpha",))
    for result in (
        scene.call(mode="review_first"),
        scene.call(mode="automatic", approval=auto_carrier("token-privacy")),
        scene.call(mode="review_first", approval=content_id("missing")),
    ):
        for text in payload_strings(result["ui"]):
            assert BRIEF not in text
            assert SYSTEM_PROMPT not in text
            assert MODEL not in text
            assert SYNTHETIC_KEY not in text


# --------------------------------------------------------------------------------------
# scenario 21: no unbound module attribute on the enabled path (F20)
# --------------------------------------------------------------------------------------
def module_level_names(tree):
    names = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                names.add(alias.asname or alias.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                for item in ast.walk(target):
                    if isinstance(item, ast.Name):
                        names.add(item.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def local_names(function):
    names = set()
    for node in ast.walk(function):
        if isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
    return names


def unbound_attribute_bases(function, module_names):
    local = local_names(function)
    builtin_names = set(dir(builtins))
    bad = []
    for node in ast.walk(function):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            base = node.value.id
            if base not in module_names and base not in local and base not in builtin_names:
                bad.append((node.lineno, base, node.attr))
    return bad


def test_no_unbound_module_attribute_on_the_enabled_path():
    tree = module_tree()
    module_names = module_level_names(tree)
    extend = method_node(tree, "MiniMaxH3Extender", "extend")
    enhanced = function_node(tree, "_extend_enhanced")

    for function in (extend, enhanced):
        assert unbound_attribute_bases(function, module_names) == []

    for function in (extend, enhanced):
        bases = {
            node.value.id
            for node in ast.walk(function)
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
        }
        assert "motion_context_disk" not in bases
        assert "ref2va_independent" not in bases

    imported = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "ref2va_independent":
            for alias in node.names:
                imported[alias.name] = alias.asname
    assert imported["cache_state"] == "_ref2va_cache_state"

    assert "_ensure_cache_root" in module_names
    for name in (
        "_ref2va_cache_state",
        "_ref2va_readonly_audio_plan",
        "_ref2va_slot_assignment",
        "_ref2va_media_accounting",
        "_ref2va_preflight_media",
        "_ref2va_assert_media_limit",
    ):
        assert name in module_names


# --------------------------------------------------------------------------------------
# the orchestrator is invoked once and the Off branch is untouched
# --------------------------------------------------------------------------------------
def test_extend_takes_the_off_branch_only_when_the_mode_is_off():
    tree = module_tree()
    extend = method_node(tree, "MiniMaxH3Extender", "extend")
    parameters = [argument.arg for argument in extend.args.args]
    assert parameters[-8:] == [
        "prompt",
        "enhancement_mode",
        "scene_brief",
        "enhancement_system_prompt",
        "enhancement_model",
        "enhancement_refresh",
        "enhancement_approval",
        "bulk_randomize_seeds",
    ]
    assert extend.args.kwarg is not None and extend.args.kwarg.arg == "kwargs"
    # Exactly one call into the enabled orchestrator and no enhancement helper is called
    # outside it.
    called = [
        called_name(node)
        for node in ast.walk(extend)
        if isinstance(node, ast.Call)
    ]
    assert called.count("_extend_enhanced") == 1
    assert [name for name in called if name.startswith("_enhancement_")] == [
        "_enhancement_mode"
    ]

# --------------------------------------------------------------------------------------
# scenario 20: the FL2VA facts/scene producer, the scope enablement and the wire
# --------------------------------------------------------------------------------------
FL2VA_NONCE = "fl2va-nonce-1"
FL2VA_PROMPT_CLIP_1 = (
    "A quiet synthetic harbour at dawn. [G1] The camera eases forward. "
    "[G2] She turns toward the water. [G3] The light breaks over the pier."
)
FL2VA_PROMPT_CLIP_2 = (
    "The synthetic middle beat begins. [G1] A gull crosses the frame. [G2] The water settles."
)


def fl2va_answer_entries():
    """The canonical two-clip answer: card-order beats and the movable indices only."""
    return (
        {
            "clip_id": "clip_1",
            "description": FL2VA_PROMPT_CLIP_1,
            "soundscape": "Synthetic gulls over water.",
            "music": "",
            "guide_frames": {"g2": 131, "g3": 264},
        },
        {
            "clip_id": "clip_2",
            "description": FL2VA_PROMPT_CLIP_2,
            "soundscape": "",
            "music": "Synthetic low strings.",
            "guide_frames": {"g2": 96},
        },
    )


class Fl2vaTransport:
    """The one fake provider boundary on the FL2VA path: records calls, answers once.

    By default it echoes the request marker it reads in the submitted text, so one transport
    instance can answer several distinct actions of one scenario (each with its own nonce).
    """

    def __init__(self, entries=None, *, request_id=None, status=200):
        self.entries = entries if entries is not None else fl2va_answer_entries()
        self.request_id = request_id
        self.status = status
        self.calls = []

    def _answer(self, body):
        marker = self.request_id
        if marker is None:
            match = re.search(
                r'Request marker: request_id=([^\\"\s]+)', bytes(body).decode("utf-8")
            )
            marker = match.group(1) if match else ""
        return fx.fl2va_answer(self.entries, request_id=marker)

    def __call__(self, url, headers, body, timeout):
        payload = self._answer(body)
        self.calls.append(
            {
                "url": str(url),
                "headers": dict(headers),
                "body": bytes(body),
                "timeout": float(timeout),
            }
        )
        return self.status, payload


def fl2va_facts(clips):
    """The production FL2VA facts for one clip roster (the producer under test)."""
    return NS["_enhancement_fl2va_facts"](
        clips=clips,
        assignments=[],
        refs=(),
        ref_videos=(),
        ref_video_audios=(),
        local_picture_slots=(),
        standalone_audio_plan=None,
    )


def fl2va_fingerprint(clips, *, brief=BRIEF, mode="review_first"):
    """The authored-input fingerprint the execution path recomputes, via its own helpers."""
    authored = NS["_enhancement_fl2va_authored_inputs"](
        mode=mode,
        brief=brief,
        system_prompt=SYSTEM_PROMPT,
        model=MODEL,
        clips=clips,
        facts=fl2va_facts(clips),
    )
    return pe.fl2va_input_fingerprint(**authored)


def fl2va_carrier(revision, fingerprint, *, kind="prepare", nonce=FL2VA_NONCE):
    payload = {"kind": kind, "scope": "all", "nonce": nonce}
    if kind == "auto":
        payload = {"kind": "auto", "token": nonce}
    payload["revision"] = revision
    payload["fingerprint"] = fingerprint
    return json.dumps(payload, separators=(",", ":"), sort_keys=True)


def submitted_graph(inputs=None, owner=OWNER):
    """The hidden PROMPT graph the host hands the node, reduced to the Extender node."""
    return {str(owner): {"class_type": "MiniMaxH3Extender", "inputs": dict(inputs or {})}}


def fl2va_scene(tmp_path, clips=None):
    roster = clips if clips is not None else fx.fl2va_clips()
    # Descriptors travel as their path-free mapping form: the block base state JSON-encodes
    # the clips, exactly like a real execution, and no test double needs image bytes here.
    return Scene(tmp_path, fx.jsonable_clips(roster))


def fl2va_clip(
    clip_id="clip_1",
    *,
    duration=15.0,
    guides=(),
    first_frame=None,
    last_frame=None,
    first_source="manual",
    validated=False,
):
    clip = make_clip(clip_id, duration=duration, validated=validated)
    clip["guides"] = [dict(row) for row in guides]
    clip["first_frame"] = first_frame
    clip["last_frame"] = last_frame
    clip["first_source"] = first_source
    return clip


def fl2va_guide(guide_id, index, mode, image="A"):
    return {
        "guide_id": guide_id,
        "frame": fx.SYNTHETIC_IMAGES[image],
        "frame_idx": int(index),
        "timing_mode": mode,
    }


def test_fl2va_scene_carries_frame_count_and_guide_rows():
    clips = fx.fl2va_clips()
    facts = fl2va_facts(clips)
    assert [fact["frame_count"] for fact in facts] == [362, 192]
    assert [fact["frame_count"] for fact in facts] == [
        NS["_duration_to_frames"](fx.CLIP_DURATIONS["clip_1"]),
        NS["_duration_to_frames"](fx.CLIP_DURATIONS["clip_2"]),
    ]
    assert [fact["frame_count"] for fact in facts] == [
        fx.EXPECTED_FRAME_COUNTS["clip_1"],
        fx.EXPECTED_FRAME_COUNTS["clip_2"],
    ]
    assert facts[0]["guides"] == clips[0]["guides"], "the raw rows are carried, never coerced"
    assert [row["guide_id"] for row in facts[0]["guides"]] == ["g1", "g2", "g3"]
    assert [row["frame_idx"] for row in facts[0]["guides"]] == [114, 131, 264]
    assert [row["timing_mode"] for row in facts[0]["guides"]] == ["fixed", "pe", "pe"]
    assert facts[0]["first"] is True and facts[0]["last"] is True
    assert facts[1]["first"] is False and facts[1]["last"] is True

    scene = NS["_enhancement_scene_request"](
        brief=BRIEF,
        system_prompt=SYSTEM_PROMPT,
        model=MODEL,
        facts=facts,
        images=(),
        schema_id=pe.FL2VA_SCHEMA_ID,
        request_id=FL2VA_NONCE,
    )
    assert scene.schema_id == pe.FL2VA_SCHEMA_ID
    assert scene.request_id == FL2VA_NONCE
    assert [clip.frame_count for clip in scene.clips] == [362, 192]
    assert [clip.guides for clip in scene.clips] == [
        (
            pe.GuideRow(
                guide_id="g1",
                frame_asset=fx.SYNTHETIC_IMAGES["A"].asset_id,
                frame_idx=114,
                timing_mode="fixed",
            ),
            pe.GuideRow(
                guide_id="g2",
                frame_asset=fx.SYNTHETIC_IMAGES["B"].asset_id,
                frame_idx=131,
                timing_mode="pe",
            ),
            pe.GuideRow(
                guide_id="g3",
                frame_asset=fx.SYNTHETIC_IMAGES["C"].asset_id,
                frame_idx=264,
                timing_mode="pe",
            ),
        ),
        (
            pe.GuideRow(
                guide_id="g1",
                frame_asset=fx.SYNTHETIC_IMAGES["B"].asset_id,
                frame_idx=60,
                timing_mode="fixed",
            ),
            pe.GuideRow(
                guide_id="g2",
                frame_asset=fx.SYNTHETIC_IMAGES["C"].asset_id,
                frame_idx=96,
                timing_mode="pe",
            ),
        ),
    ]

    # A negative authored index is carried unresolved: it stays -2 and is never clamped.
    negative = [
        fl2va_clip(
            "clip_1",
            duration=15.0,
            guides=[fl2va_guide("g1", -2, "fixed")],
            first_frame=fx.SYNTHETIC_IMAGES["A"],
        )
    ]
    negative_facts = fl2va_facts(negative)
    assert negative_facts[0]["guides"][0]["frame_idx"] == -2
    assert negative_facts[0]["guides"][0]["timing_mode"] == "fixed"
    negative_scene = NS["_enhancement_scene_request"](
        brief=BRIEF,
        system_prompt=SYSTEM_PROMPT,
        model=MODEL,
        facts=negative_facts,
        images=(),
        schema_id=pe.FL2VA_SCHEMA_ID,
        request_id=FL2VA_NONCE,
    )
    assert negative_scene.clips[0].guides[0].frame_idx == -2


def test_fl2va_scene_ref2va_is_byte_identical():
    clips = [
        make_clip("clip1", duration=15.0, prompt="Card text."),
        make_clip("clip2", duration=8.0, prompt="Card text two."),
    ]
    facts = NS["_enhancement_slot_facts"](
        clips=clips,
        refs=(picture("alpha"),),
        ref_videos=(),
        ref_video_audios=(),
        local_picture_slots=(),
        standalone_audio_plan=None,
        assignments=[],
    )
    # The Ref2VA facts stay exactly the six pre-change terms: no FL2VA member leaks in.
    assert [sorted(fact) for fact in facts] == [
        ["audio_slots", "duration", "id", "name", "pictures", "videos"],
        ["audio_slots", "duration", "id", "name", "pictures", "videos"],
    ]
    scene = NS["_enhancement_scene_request"](
        brief=BRIEF,
        system_prompt=SYSTEM_PROMPT,
        model=MODEL,
        facts=facts,
        images=(),
    )
    assert scene.schema_id == "" and scene.request_id == ""
    assert [(clip.frame_count, clip.guides) for clip in scene.clips] == [(0, ()), (0, ())]
    body = pe.build_request_body(scene, ("clip1", "clip2"))
    text = body.decode("utf-8")
    assert "Schema: fl2va-enhancement/1" not in text
    assert "frames=" not in text and "guides=" not in text
    assert "prompts" in text
    # The Ref2VA base fingerprint is unchanged by the added FL2VA-only terms.
    base = pe.base_fingerprint(
        brief=BRIEF,
        system_prompt=SYSTEM_PROMPT,
        model=MODEL,
        refresh_revision=0,
        clips=facts,
    )
    # The Ref2VA base fingerprint is unchanged by the FL2VA-only fact members: the same
    # facts with the added keys stripped produce the identical digest.
    stripped = [
        {
            key: value
            for key, value in fact.items()
            if key not in ("frame_count", "guides", "first", "last")
        }
        for fact in facts
    ]
    assert base == pe.base_fingerprint(
        brief=BRIEF,
        system_prompt=SYSTEM_PROMPT,
        model=MODEL,
        refresh_revision=0,
        clips=stripped,
    )


@pytest.mark.parametrize(
    "label,kwargs,prompt",
    (
        ("previous_clip_first_source", {"clips": "previous_clip"}, None),
        (
            "continue_existing_video",
            {},
            submitted_graph(
                {"continue_existing_video": ["7", 0], "enhancement_approval": ""}
            ),
        ),
        (
            "prompt_pack_lazily_connected",
            {},
            submitted_graph({"prompt_pack": ["9", 0], "enhancement_approval": ""}),
        ),
        ("latent_refine", {"refine_enabled": True}, None),
        ("run_mode", {"run_mode": "clip_by_clip"}, None),
        ("prompt_pack_connected", {"prompt_pack_connected": True}, None),
        (
            "continue_existing_video_loaded",
            {"continue_existing_video": {"id": "abc"}},
            None,
        ),
    ),
)
def test_unsupported_fl2va_inputs_spend_nothing(tmp_path, label, kwargs, prompt):
    clips = [make_clip("clip1")]
    if kwargs.get("clips") == "previous_clip":
        kwargs = dict(kwargs)
        clips = [fl2va_clip("clip1", first_source="previous_clip")]
        kwargs.pop("clips")
    scene = Scene(tmp_path, clips)
    with pytest.raises(pe.ConfigurationError) as info:
        scene.call(
            mode="review_first",
            generation_mode="fl2va",
            motion_context=False,
            env=RaisingEnv(),
            prompt=prompt,
            **kwargs,
        )
    message = info.value.message
    assert info.value.category == "configuration"
    assert len(message) <= 400
    assert "FL2VA" in message
    expected = {
        "previous_clip_first_source": "Previous-clip First frame",
        "continue_existing_video": "Continue existing video",
        "continue_existing_video_loaded": "Continue existing video",
        "prompt_pack_lazily_connected": "Prompt Pack",
        "prompt_pack_connected": "Prompt Pack",
        "latent_refine": "Latent Refine",
        "run_mode": "run_mode=clip_by_clip",
    }[label]
    assert expected in message
    assert "Current:" in message
    # Zero transport calls, zero renders, no credential read, no record, no cache directory.
    assert scene.transport.calls == []
    assert scene.renderer.calls == []
    assert not pe.fl2va_record_path(scene.cache, OWNER).exists()
    assert not pe.proposal_root(scene.cache).exists()
    assert SYNTHETIC_KEY not in message
    assert BRIEF not in message


def test_the_fl2va_gate_is_not_vacuous_and_a_dormant_motion_flag_is_inert(tmp_path):
    clips = fx.fl2va_clips()
    scene = fl2va_scene(tmp_path, clips)
    transport = Fl2vaTransport()
    fingerprint = fl2va_fingerprint(clips)
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        motion_context=True,
        transport=transport,
        approval=fl2va_carrier(0, fingerprint),
    )
    assert scene.state(result)["enhancement_status"] == "ready"
    assert len(transport.calls) == 1, "the positive path reaches exactly one provider call"
    assert pe.read_fl2va_record(scene.cache, OWNER) is not None
    assert scene.renderer.calls == []


def test_fl2va_ordinary_queue_never_renders_and_spends_nothing(tmp_path):
    scene = fl2va_scene(tmp_path)
    with pytest.raises(pe.ConfigurationError) as info:
        scene.call(
            mode="review_first",
            generation_mode="fl2va",
            env=RaisingEnv(),
        )
    assert info.value.category == "configuration"
    assert "revision" in info.value.message and "fingerprint" in info.value.message
    assert scene.transport.calls == []
    assert scene.renderer.calls == []
    assert not pe.fl2va_record_path(scene.cache, OWNER).exists()


def test_fl2va_preflight_rejects_before_any_request(tmp_path):
    # Three movable rows cannot fit a 22-frame clip (interior 1..20, 17-frame gap).
    clips = [
        fl2va_clip(
            "clip_1",
            duration=0.9375,
            guides=[
                fl2va_guide("g1", 1, "pe", "A"),
                fl2va_guide("g2", 1, "pe", "B"),
                fl2va_guide("g3", 1, "pe", "C"),
            ],
            first_frame=fx.SYNTHETIC_IMAGES["A"],
        )
    ]
    scene = fl2va_scene(tmp_path, clips)
    transport = Fl2vaTransport()
    fingerprint = fl2va_fingerprint(clips)
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=fl2va_carrier(0, fingerprint),
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "error"
    assert state["enhancement_message"]
    assert transport.calls == [], "an infeasible authored schedule sends zero requests"
    assert scene.renderer.calls == []
    assert not pe.fl2va_record_path(scene.cache, OWNER).exists()
    assert not pe.proposal_root(scene.cache).exists()


def test_fl2va_accepted_entries_persist_resolved_indices(tmp_path):
    clips = fx.fl2va_clips()
    scene = fl2va_scene(tmp_path, clips)
    transport = Fl2vaTransport()
    fingerprint = fl2va_fingerprint(clips)
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=fl2va_carrier(0, fingerprint),
    )

    assert len(transport.calls) == 1, "one legal scene is exactly one provider call"
    body = transport.calls[0]["body"].decode("utf-8")
    assert "Schema: fl2va-enhancement/1" in body
    assert "frames=362" in body and "frames=192" in body
    assert "id=g1 token=[G1] mode=fixed" in body
    assert "fps=24" in body

    record = pe.read_fl2va_record(scene.cache, OWNER)
    assert record is not None
    assert record.head_revision == 0, "the creation publication starts the head at revision 0"
    assert record.project_token
    assert len(record.project_token) == 32
    assert pe.fl2va_fingerprint_is_canonical(record.record_identity)
    assert record.fingerprint == fingerprint
    assert record.action_state == "ready"
    assert [entry.clip_id for entry in record.entries] == ["clip_1", "clip_2"]
    assert [entry.frame_count for entry in record.entries] == [362, 192]
    assert record.entries[0].prompt == (
        "A quiet synthetic harbour at dawn. [G1 @ 4.75 s] The camera eases forward. "
        "[G2 @ 5.46 s] She turns toward the water. [G3 @ 11.00 s] The light breaks over "
        "the pier."
    )
    assert record.entries[0].guide_frames == (("g1", 114), ("g2", 131), ("g3", 264))
    assert record.entries[0].guides[0] == pe.Fl2vaGuideEntry(
        guide_id="g1",
        frame_asset=fx.SYNTHETIC_IMAGES["A"].asset_id,
        authored_frame_idx=114,
        timing_mode="fixed",
    )
    assert record.entries[1].guide_frames == (("g1", 60), ("g2", 96))
    assert record.entries[1].prompt.endswith("[G2 @ 4.00 s] The water settles.")
    # One atomic publication: the text and its resolved indices landed in one record file.
    root = pe.proposal_root(scene.cache)
    assert sorted(item.name for item in root.iterdir()) == [f"{OWNER}.fl2va.json"]
    assert not any(item.name.endswith(".tmp") for item in root.iterdir())
    assert scene.renderer.calls == []
    state = scene.state(result)
    assert state["enhancement_status"] == "ready"
    assert [row["clip_id"] for row in state["enhancement_entries"]] == ["clip_1", "clip_2"]


def test_fl2va_repeat_prepare_of_a_current_record_costs_no_call(tmp_path):
    clips = fx.fl2va_clips()
    scene = fl2va_scene(tmp_path, clips)
    transport = Fl2vaTransport()
    fingerprint = fl2va_fingerprint(clips)
    scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=fl2va_carrier(0, fingerprint),
    )
    assert len(transport.calls) == 1
    record = pe.read_fl2va_record(scene.cache, OWNER)
    before = pe.fl2va_record_path(scene.cache, OWNER).read_bytes()

    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=fl2va_carrier(record.head_revision, record.fingerprint, nonce=FL2VA_NONCE + "-2"),
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "ready"
    assert len(transport.calls) == 1, "a current complete record costs zero calls"
    assert pe.fl2va_record_path(scene.cache, OWNER).read_bytes() == before
    assert scene.renderer.calls == []


def test_fl2va_stale_submission_refuses_without_a_call_or_a_write(tmp_path):
    clips = fx.fl2va_clips()
    scene = fl2va_scene(tmp_path, clips)
    transport = Fl2vaTransport()
    first = fl2va_fingerprint(clips, brief=BRIEF)
    scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=fl2va_carrier(0, first),
    )
    assert len(transport.calls) == 1
    record = pe.read_fl2va_record(scene.cache, OWNER)
    assert record.fingerprint == first
    assert record.head_revision == 0

    # An authored edit advancing the head: the same revision with a new fingerprint.
    edited_brief = "BRIEF-MARKER-SYNTHETIC an edited scene"
    edited = fl2va_fingerprint(clips, brief=edited_brief)
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        brief=edited_brief,
        transport=transport,
        approval=fl2va_carrier(0, edited, nonce=FL2VA_NONCE + "-2"),
    )
    assert scene.state(result)["enhancement_status"] == "ready"
    assert len(transport.calls) == 2
    advanced = pe.read_fl2va_record(scene.cache, OWNER)
    assert advanced.head_revision == 1
    assert advanced.fingerprint == edited
    before = pe.fl2va_record_path(scene.cache, OWNER).read_bytes()

    # Behind the head with a different fingerprint is stale: no call, no write.
    third_brief = "BRIEF-MARKER-SYNTHETIC a third scene"
    behind = fl2va_fingerprint(clips, brief=third_brief)
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        brief=third_brief,
        transport=transport,
        approval=fl2va_carrier(0, behind, nonce=FL2VA_NONCE + "-3"),
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "stale"
    assert len(transport.calls) == 2
    assert pe.fl2va_record_path(scene.cache, OWNER).read_bytes() == before

    # Ahead of the head requires a re-read: also no call and no write.
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        brief=third_brief,
        transport=transport,
        approval=fl2va_carrier(advanced.head_revision + 4, behind, nonce=FL2VA_NONCE + "-4"),
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "stale"
    assert "re-read" in state["enhancement_message"]
    assert len(transport.calls) == 2
    assert pe.fl2va_record_path(scene.cache, OWNER).read_bytes() == before

    # A shape-valid but wrong fingerprint is refused as stale, never trusted.
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=fl2va_carrier(advanced.head_revision, "f" * 64, nonce=FL2VA_NONCE + "-5"),
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "stale"
    assert len(transport.calls) == 2
    assert pe.fl2va_record_path(scene.cache, OWNER).read_bytes() == before
    assert scene.renderer.calls == []


def test_fl2va_stale_publication_changes_nothing(tmp_path):
    """A head that moved while the request was in flight makes the publication stale."""

    clips = fx.fl2va_clips()
    scene = fl2va_scene(tmp_path, clips)
    transport = Fl2vaTransport()
    first = fl2va_fingerprint(clips, brief=BRIEF)
    scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=fl2va_carrier(0, first),
    )
    assert len(transport.calls) == 1

    class RacingTransport(Fl2vaTransport):
        """Answers normally, but first commits a competing head arrival."""

        def __call__(self, url, headers, body, timeout):
            current = pe.read_fl2va_record(scene.cache, OWNER)
            advanced = pe.advance_fl2va_head(
                current,
                mode="fl2va",
                schema_id=pe.FL2VA_SCHEMA_ID,
                fingerprint="e" * 64,
                coverage=current.coverage,
                action_state="preparing",
                last_declaration_seq=1,
            )
            pe.write_fl2va_record(scene.cache, OWNER, advanced)
            self.head_bytes = pe.fl2va_record_path(scene.cache, OWNER).read_bytes()
            return super().__call__(url, headers, body, timeout)

    racing = RacingTransport()
    edited_brief = "BRIEF-MARKER-SYNTHETIC a racing scene"
    edited = fl2va_fingerprint(clips, brief=edited_brief)
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        brief=edited_brief,
        transport=racing,
        approval=fl2va_carrier(0, edited, nonce=FL2VA_NONCE + "-race"),
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "stale"
    assert "changed while the request was running" in state["enhancement_message"]
    assert len(racing.calls) == 1, "the in-flight call was spent, and nothing followed it"
    stored = pe.read_fl2va_record(scene.cache, OWNER)
    assert stored is not None
    assert stored.fingerprint == "e" * 64, "the competing arrival is the persisted head"
    assert stored.head_revision == 1
    assert stored.action_state == "preparing", "the stale publication never owned the head"
    assert pe.fl2va_record_path(scene.cache, OWNER).read_bytes() == racing.head_bytes
    assert scene.renderer.calls == []



# --------------------------------------------------------------------------------------
# scenario 24 / A3: the inherited action plan, counted over the FL2VA store
# --------------------------------------------------------------------------------------
class Fl2vaEnhancedRenderSpy:
    """The FL2VA render boundary: records the admission and returns a render result."""

    def __init__(self):
        self.calls = []

    def __call__(self, extender_instance, **kwargs):
        self.calls.append((extender_instance, dict(kwargs)))
        state = {
            "generation_mode": "fl2va",
            "clips_json": json.dumps(
                {"version": 2, "clips": kwargs.get("clips") or []}, sort_keys=True
            ),
            "clip_count": len(kwargs.get("clips") or ()),
            "status": "FL2VA enhanced full_batch | synthetic render",
        }
        return {
            "ui": {"h3_extender_state": [state]},
            "result": ("cache-handle", len(kwargs.get("clips") or ()), 0, "", 0.0, BUILD),
        }


class RequestingFl2vaTransport(Fl2vaTransport):
    """Answers exactly the requested clip ids, in the requested order.

    The canonical answer carries both clips; an action plan that requests only one of them
    must receive a one-entry answer (the decoder refuses extra or missing ids), so this fake
    filters the canonical entries by the ids the request actually names.
    """

    def __call__(self, url, headers, body, timeout):
        ids = requested_ids_from_body(body)
        entries = tuple(
            dict(entry)
            for entry in fl2va_answer_entries()
            if str(entry.get("clip_id")) in set(ids)
        )
        match = re.search(r'Request marker: request_id=([^\\"\s]+)', bytes(body).decode("utf-8"))
        marker = match.group(1) if match else ""
        payload = fx.fl2va_answer(entries, request_id=marker)
        self.calls.append(
            {
                "url": str(url),
                "headers": dict(headers),
                "body": bytes(body),
                "timeout": float(timeout),
            }
        )
        return self.status, payload


def fl2va_record(scene):
    return pe.read_fl2va_record(scene.cache, OWNER)


def fl2va_record_bytes(scene):
    return pe.fl2va_record_path(scene.cache, OWNER).read_bytes()


def fl2va_regenerate_carrier(revision, fingerprint, scope, *, nonce):
    return json.dumps(
        {
            "kind": "regenerate",
            "scope": str(scope),
            "nonce": str(nonce),
            "revision": int(revision),
            "fingerprint": str(fingerprint),
        },
        separators=(",", ":"),
        sort_keys=True,
    )


def test_action_plan_counters(tmp_path, monkeypatch):
    """Every action-plan row: provider-call, publication, admission and status counters."""
    source = fx.fl2va_clips()
    source[1]["validated"] = True  # clip_2 locked: only clip_1 is eligible at first
    scene = fl2va_scene(tmp_path, source)
    roster = scene.clips  # the exact list the production call site receives
    transport = RequestingFl2vaTransport()
    renderer = Fl2vaEnhancedRenderSpy()
    monkeypatch.setitem(NS, "_render_fl2va_enhanced", renderer)
    fingerprint = fl2va_fingerprint(roster)

    # Row: Prepare over a fresh record -> one call, one publication, ready, 0 admissions.
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=fl2va_carrier(0, fingerprint),
    )
    assert scene.state(result)["enhancement_status"] == "ready"
    assert len(transport.calls) == 1
    assert renderer.calls == []
    published = fl2va_record(scene)
    assert published.head_revision == 0
    assert published.coverage == ("clip_1",)
    assert published.approval_generation == 1, "every accepted publication mints a generation"
    clip_1_entry = published.entries[0]
    after_first = fl2va_record_bytes(scene)

    # Row: Prepare with one newly eligible clip -> 1 supplement call, peers byte-identical.
    roster[1]["validated"] = False
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=fl2va_carrier(
            published.head_revision, fingerprint, nonce=FL2VA_NONCE + "-supplement"
        ),
    )
    assert scene.state(result)["enhancement_status"] == "ready"
    assert len(transport.calls) == 2, "a supplement requests only the uncovered clip"
    assert requested_ids_from_body(transport.calls[1]["body"]) == ["clip_2"]
    supplemented = fl2va_record(scene)
    assert supplemented.head_revision == 1
    assert supplemented.coverage == ("clip_1", "clip_2")
    assert [entry.clip_id for entry in supplemented.entries] == ["clip_1", "clip_2"]
    assert supplemented.entries[0] == clip_1_entry, "the covered peer is byte-identical"
    assert supplemented.approval_generation == 2
    after_supplement = fl2va_record_bytes(scene)
    assert after_supplement != after_first

    # Row: repeated Prepare while complete -> 0 calls, no write, idempotent, ready.
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=fl2va_carrier(
            supplemented.head_revision, fingerprint, nonce=FL2VA_NONCE + "-repeat"
        ),
    )
    assert scene.state(result)["enhancement_status"] == "ready"
    assert len(transport.calls) == 2
    assert fl2va_record_bytes(scene) == after_supplement, "a complete prepare writes nothing"

    # Row: an empty eligible set -> 0 calls and nothing published.
    roster[0]["validated"] = True
    roster[1]["validated"] = True
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=fl2va_carrier(
            supplemented.head_revision, fingerprint, nonce=FL2VA_NONCE + "-empty"
        ),
    )
    assert scene.state(result)["enhancement_status"] == "ready"
    assert len(transport.calls) == 2
    assert fl2va_record_bytes(scene) == after_supplement
    roster[0]["validated"] = False
    roster[1]["validated"] = False

    # Row: Regenerate all -> one deliberate fresh call per click.
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=fl2va_regenerate_carrier(
            supplemented.head_revision, fingerprint, "all", nonce=FL2VA_NONCE + "-regen-all"
        ),
    )
    assert scene.state(result)["enhancement_status"] == "ready"
    assert len(transport.calls) == 3
    regenerated = fl2va_record(scene)
    assert regenerated.head_revision == 2
    assert regenerated.approval_generation == 3
    assert [entry.clip_id for entry in regenerated.entries] == ["clip_1", "clip_2"]

    # Row: one-clip Regenerate -> 1 call, peers byte-identical, a fresh generation, and
    # the pre-regeneration token is stale.
    old_token = pe.fl2va_approval_token(regenerated)
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=fl2va_regenerate_carrier(
            regenerated.head_revision, fingerprint, "clip_1", nonce=FL2VA_NONCE + "-regen-one"
        ),
    )
    assert scene.state(result)["enhancement_status"] == "ready"
    assert len(transport.calls) == 4, "one-clip regenerate is exactly one call"
    assert requested_ids_from_body(transport.calls[3]["body"]) == ["clip_1"]
    replaced = fl2va_record(scene)
    assert replaced.head_revision == 3
    assert replaced.approval_generation == 4
    assert replaced.record_identity != regenerated.record_identity
    assert replaced.entries[1] == regenerated.entries[1], "the peer entry is retained"
    assert replaced.coverage == regenerated.coverage
    before_approve = fl2va_record_bytes(scene)
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=old_token,
    )
    assert scene.state(result)["enhancement_status"] == "stale"
    assert len(transport.calls) == 4, "a stale approval spends nothing"
    assert renderer.calls == [], "a stale approval admits nothing"
    assert fl2va_record_bytes(scene) == before_approve

    # Row: Approve -> 0 calls and exactly one admission (the render handoff).
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=pe.fl2va_approval_token(replaced),
    )
    assert len(transport.calls) == 4
    assert len(renderer.calls) == 1, "one Approve is exactly one admission"
    assert scene.state(result)["enhancement_status"] == "done"
    assert fl2va_record_bytes(scene) == before_approve, "an admission writes no record"

    # Row: a Validated clip whose checkpoint is missing -> 0 provider calls, then the
    # renderer's own existing hard error on the render path (its full oracle is the render
    # suite; here the accounting is asserted).
    roster[0]["validated"] = True

    def hard_error(instance, **kwargs):
        raise RuntimeError(
            "MiniMax H3 Extender: FL2VA clip 1 is marked Validated but its plan cache is "
            "missing. Refusing to rerender a validated clip."
        )

    monkeypatch.setitem(NS, "_render_fl2va_enhanced", hard_error)
    with pytest.raises(RuntimeError) as info:
        scene.call(
            mode="review_first",
            generation_mode="fl2va",
            transport=transport,
            approval=pe.fl2va_approval_token(replaced),
        )
    assert "marked Validated" in str(info.value)
    assert len(transport.calls) == 4, "a validated request never spends a provider call"
    roster[0]["validated"] = False

    # Row: Off performs no enhancement admission at all.  The one guarded call site skips
    # the whole enabled path when the mode is Off (its own oracle:
    # ``test_extend_takes_the_off_branch_only_when_the_mode_is_off``), and the Off+FL2VA
    # combination is admitted by the scope gate rather than refused, so no admission, no
    # provider request and no render can originate from an Off queue.
    monkeypatch.setitem(NS, "_render_fl2va_enhanced", renderer)
    admissions = len(renderer.calls)
    calls = len(transport.calls)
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
    assert len(renderer.calls) == admissions
    assert len(transport.calls) == calls


def test_unlock_keeps_covered_approval_admittable(tmp_path, monkeypatch):
    """Both lock/unlock branches: the toggle is free, a covered approval stays admittable."""
    clips = fx.fl2va_clips()
    scene = fl2va_scene(tmp_path, clips)
    transport = Fl2vaTransport()
    renderer = Fl2vaEnhancedRenderSpy()
    monkeypatch.setitem(NS, "_render_fl2va_enhanced", renderer)
    fingerprint = fl2va_fingerprint(clips)
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=fl2va_carrier(0, fingerprint),
    )
    assert scene.state(result)["enhancement_status"] == "ready"
    stored = fl2va_record(scene)
    token = scene.state(result)["approval_token"]
    assert token and stored.coverage == ("clip_1", "clip_2")
    after_prepare = fl2va_record_bytes(scene)

    # Lock a covered clip: the toggle alone costs 0 calls and 0 admissions.
    clips[0]["validated"] = True
    assert len(transport.calls) == 1
    assert renderer.calls == []
    assert fl2va_record_bytes(scene) == after_prepare

    # A later Queue admits once and the entry is still covered.
    result = scene.call(
        mode="review_first", generation_mode="fl2va", transport=transport, approval=token
    )
    assert len(renderer.calls) == 1, "the locked clip's proposal still admits"
    assert len(transport.calls) == 1, "an admission never spends a provider call"
    assert fl2va_record_bytes(scene) == after_prepare

    # Unlock: the clip is eligible again but the proposal still covers it, so the very
    # same approval is still valid and admittable (1 admission, 0 provider calls).
    clips[0]["validated"] = False
    result = scene.call(
        mode="review_first", generation_mode="fl2va", transport=transport, approval=token
    )
    assert len(renderer.calls) == 2
    assert len(transport.calls) == 1
    assert fl2va_record_bytes(scene) == after_prepare

    # Only once the proposal no longer covers the eligible set does the approval refuse as
    # incomplete: 0 admissions, 0 provider calls, and Prepare is required.  A third eligible
    # clip appears on the timeline, which the stored record never covered.
    scene.clips.append(
        fx.jsonable_clips([fl2va_clip("clip_3", duration=4.75)])[0]
    )
    result = scene.call(
        mode="review_first", generation_mode="fl2va", transport=transport, approval=token
    )
    state = scene.state(result)
    assert state["enhancement_status"] in ("stale", "refused")
    assert "incomplete" in state["enhancement_message"].lower()
    assert "prepare" in state["enhancement_message"].lower()
    assert len(renderer.calls) == 2, "an uncovered approval admits nothing"
    assert len(transport.calls) == 1, "an uncovered approval spends nothing"
    assert fl2va_record_bytes(scene) == after_prepare
