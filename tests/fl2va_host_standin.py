"""The isolated in-process stand-in host for A7 (and the A3 node-path assertions).

Everything this module starts lives inside the run's temporary root that the caller
passes to :class:`HostStandin`: one throwaway ``user``/``cache``/``temp``/``profile``
tree, a generated (synthetic) workflow and config document, and an optional loopback
HTTP page server.  ``close()`` removes that root completely and refuses to touch
anything that resolves outside it.  No service, model or weight is started or
downloaded, no real credential is read, no child process is spawned and no egress
happens: the provider boundary is :class:`fl2va_fixtures.FakeTransport`.

**No host import executes.**  ``extender.py`` cannot be imported outside a ComfyUI
install (torch/comfy/aiohttp/PIL), so this module extracts the real definitions it
needs from the file with the same AST idiom every sibling test module already uses
(``tests/test_project_autosave.py``, ``tests/test_prompt_enhancement_flow.py``).  The
extracted function objects are the real ones: the renderer's identity is checked
against the source line of ``MiniMaxH3Extender._extend_fl2va`` rather than trusted.

**R1-B7 - the renderer stays real, and a stub may never stand in for it.**  In any
oracle whose claim is that an enhanced action *did* dispatch a render, the recording
renderer must call through to the real ``MiniMaxH3Extender._extend_fl2va``; the
conditioner and the sampler are replaced at their own seams
(``make_fl2va_conditioning`` and ``_sample_h3``), and everything else that is not the
boundary under test is provided by the stand-in.  A replace-only fake renderer
(``call_through=False``) is available **only** for a claim that *nothing* rendered
(prepare, refusal, stale approval, replay): passing it in "positive dispatch" mode
(``expect_dispatch=True``) raises :class:`RenderStubProhibited`.  Using it to "prove"
a dispatch is forbidden.

``A7_DOUBLES`` names the one permitted external-boundary fake and the collaborators
that stay real inside the host, so a consumer test cannot accidentally mock the
boundary under test.

Synthetic only: identities, images, clips, prompts and records are generated in
process; nothing here reads user media, a user workflow, a credential or the network
(the page server binds ``127.0.0.1`` and serves only files this host generated plus the
repository's own ``web/extender.js``).
"""

from __future__ import annotations

import ast
import builtins
import functools
import hashlib
import hmac
import http.server
import inspect
import json
import logging
import re
import sys
import threading
import time
import types
import urllib.parse
import urllib.request
import uuid
import weakref
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
for _entry in (str(ROOT), str(TESTS_DIR)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import fl2va_fixtures as fx  # noqa: E402
import prompt_enhancement as pe  # noqa: E402
import ref2va_independent as r2  # noqa: E402


# --------------------------------------------------------------------------------------
# declared doubles (A7) and the stand-in's own constants
# --------------------------------------------------------------------------------------
SYNTHETIC_CREDENTIAL = fx.SYNTHETIC_CREDENTIAL

A7_DOUBLES = {
    "permitted_boundary_fakes": ("transport",),
    "real_collaborators": (
        "record store (prompt_enhancement proposal record under the stand-in cache root)",
        "digest comparison (prompt_enhancement component and base fingerprints)",
        "admission decision (_resolve_enhancement_execution)",
        "renderer (MiniMaxH3Extender._extend_fl2va, called through by the recording wrapper)",
    ),
    "replaced_at_own_seams": (
        "make_fl2va_conditioning (ConditionerSpy)",
        "_sample_h3 (SamplerSpy)",
    ),
    "standin_state_doubles": (
        "FL2VA manifest store and JSON writer (in-memory, never a real cache file)",
        "reference-image loader (LoaderSpy over synthetic identities)",
    ),
}

FL2VA_RENDERER_NAME = "_extend_fl2va"
FL2VA_RENDERER_CLASS = "MiniMaxH3Extender"
FL2VA_RENDERER_IDENTITY = "MiniMaxH3Extender._extend_fl2va"
FL2VA_MANIFEST_BUILD = "fl2va-independent-cache-v1"
STANDIN_BUILD = "ca03-fl2va-standin-build"
STANDIN_OWNER = "standin_owner"
STANDIN_ROOT_PREFIX = "standin_run"
STANDIN_RESOLUTION = {"width": 896, "height": 576}
STANDIN_ADAPTER_PATH = "web/extender.js"
LOOPBACK = "127.0.0.1"

#: The module-level definitions ``_extend_enhanced`` reaches (the "enabled path").
ENHANCEMENT_FUNCTIONS = (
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
    "_enhancement_mode",
    "_enhancement_generation_is_fl2va",
    "_enhanced_mode",
    "_enhanced_mode_renderer",
    "_render_fl2va_enhanced",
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

#: The assignments those definitions read.
ENHANCEMENT_ASSIGNMENTS = (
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

#: The real module-level definitions the FL2VA renderer itself uses for timing.
FL2VA_TIMING_FUNCTIONS = ("_align_frame_count", "_duration_to_frames")

#: The real module-level definitions the FL2VA renderer itself uses for the enhanced handoff.
FL2VA_RENDER_FUNCTIONS = (
    "_fl2va_applied_guide_key",
    "_fl2va_enhanced_bundle",
    "_fl2va_participant_marker_identity",
    "_fl2va_participant_identity",
    "_fl2va_frame_asset_identity",
    "_fl2va_conditioned_guides",
    "_fl2va_expected_digest",
    "_fl2va_applied_mirror_rows",
    "_fl2va_mirror_applied_guides",
    # CA-03 step 09: the immutable execution snapshot is written once, by the renderer,
    # before the first sample; the same two pure helpers build the block and the view.
    "_fl2va_write_execution_snapshot",
    "_fl2va_snapshot_inputs",
    "_fl2va_sampling_inputs",
)

#: The module-level assignments the FL2VA renderer helpers read (R1-B5): the closed marker
#: vocabulary the participant identity is derived from.  Carried into the render namespace so
#: the stand-in runs the product's own list instead of a re-implementation.
FL2VA_RENDER_ASSIGNMENTS = ("_FL2VA_PARTICIPANT_IDENTITY_MARKERS",)

#: The pure ``fl2va_engine`` names the renderer's reuse decision reads (step 07).  They are
#: AST-extracted from ``fl2va_engine.py`` (which cannot be imported outside a ComfyUI host)
#: and registered in the render namespace, exactly like the Ref2VA seam helpers above.
FL2VA_ENGINE_FUNCTIONS = (
    "_fl2va_canonical_json",
    "_fl2va_canonical_values",
    "_fl2va_unknown_identity",
    "_fl2va_identity",
    "_fl2va_asset_identity",
    "_fl2va_provenance_member",
    "_fl2va_migration_marker",
    "fl2va_clip_reuse_digest",
    "provenance_block",
    "provenance_origin",
    "provenance_matches",
    "fl2va_plan_reusable",
)

#: The versioned constants those definitions read.
FL2VA_ENGINE_ASSIGNMENTS = (
    "FL2VA_PROVENANCE_SCHEMA",
    "FL2VA_PROVENANCE_ORIGINS",
    "FL2VA_REUSE_DIGEST_SCHEMA",
    "PROVENANCE_MIGRATION_KEY",
)

#: Host constants the extracted definitions receive from their caller (mirrored here
#: because the standalone suite must never import the host module).
_HOST_CONSTANTS = {
    "FPS": fx.FPS,
    "MAX_IMAGE_REFS": 9,
    "MAX_VIDEO_REFS": 3,
    "MAX_STANDALONE_AUDIO_REFS": 3,
    "MAX_MIXED_REF_ITEMS": 12,
    "MAX_REFERENCE_SLOTS": 9,
    "REF_PACK_TYPE": "H3_REF_PACK",
    "PROMPT_PACK_TYPE": "H3_PROMPT_PACK",
    "REFS_JSON_VERSION": 2,
    "LOCAL_REFS_VERSION": 1,
    "CONTINUE_VIDEO_VERSION": 1,
    "DEFAULT_DURATION": 10.0,
    "DEFAULT_SEED_MAX": (1 << 53) - 1,
    "DEFAULT_MEGAPIXELS": 0.40,
    "CANVAS_MULTIPLE": 32,
    "MAX_RESOLUTION": 4096,
    "BUILD": STANDIN_BUILD,
}


class HostStandinError(RuntimeError):
    """A stand-in precondition failed (no current proposal, no local URL, ...)."""


class HostConfinementError(RuntimeError):
    """A path left the run's temporary root; the stand-in refused to continue."""


class RenderStubProhibited(AssertionError):
    """A replace-only renderer was used where a real dispatch was claimed (R1-B7)."""


# --------------------------------------------------------------------------------------
# AST extraction: the real definitions, without executing the host imports
# --------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def _extender_tree():
    """The parsed ``extender.py``; its host imports never execute."""
    return ast.parse((ROOT / "extender.py").read_text(encoding="utf-8"))


def _module_function_nodes(tree, names):
    wanted = set(names)
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in wanted]
    missing = wanted - {node.name for node in nodes}
    if missing:
        raise HostStandinError(f"extender.py is missing module-level functions: {sorted(missing)}")
    return nodes


def _assignment_nodes(tree, names):
    wanted = set(names)
    nodes = []
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        targets = {
            target.id for target in node.targets if isinstance(target, ast.Name)
        }
        if targets & wanted:
            nodes.append(node)
    missing = wanted - {name for node in nodes for name in (
        target.id for target in node.targets if isinstance(target, ast.Name)
    )}
    if missing:
        raise HostStandinError(f"the module is missing assignments: {sorted(missing)}")
    return nodes


def _class_method_node(tree, class_name, method_name):
    cls = next(
        (node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name),
        None,
    )
    if cls is None:
        raise HostStandinError(f"extender.py has no class {class_name}")
    method = next(
        (
            node
            for node in cls.body
            if isinstance(node, ast.FunctionDef) and node.name == method_name
        ),
        None,
    )
    if method is None:
        raise HostStandinError(f"extender.py:{class_name} has no method {method_name}")
    return method


def fl2va_renderer_line():
    """The source line of the real ``MiniMaxH3Extender._extend_fl2va`` definition."""
    node = _class_method_node(_extender_tree(), FL2VA_RENDERER_CLASS, FL2VA_RENDERER_NAME)
    return int(node.lineno)


def _free_names(nodes):
    """Module-level (global) names the given definitions read but never bind."""
    used = set()
    bound = set()
    for node in nodes:
        for child in ast.walk(node):
            if isinstance(child, ast.Name):
                (used if isinstance(child.ctx, ast.Load) else bound).add(child.id)
        for child in ast.walk(node):
            if isinstance(child, ast.arg):
                bound.add(child.arg)
            elif isinstance(child, ast.Name) and not isinstance(child.ctx, ast.Load):
                bound.add(child.id)
            elif isinstance(child, (ast.FunctionDef, ast.ClassDef)):
                bound.add(child.name)
            elif isinstance(child, ast.ExceptHandler) and child.name:
                bound.add(child.name)
            elif isinstance(child, (ast.For, ast.comprehension)):
                for item in ast.walk(child.target):
                    if isinstance(item, ast.Name):
                        bound.add(item.id)
            elif isinstance(child, ast.withitem) and child.optional_vars is not None:
                for item in ast.walk(child.optional_vars):
                    if isinstance(item, ast.Name):
                        bound.add(item.id)
    free = used - bound
    return {name for name in free if not hasattr(builtins, name)}


def _unavailable(name):
    def _raise(*args, **kwargs):
        raise HostStandinError(
            f"the stand-in has no binding for the product symbol {name!r}; "
            "the extracted definition changed and this host must be extended"
        )

    _raise.__name__ = f"_unavailable_{name}"
    return _raise


def _bind_unavailable(namespace, nodes):
    for name in sorted(_free_names(nodes)):
        if name not in namespace:
            namespace[name] = _unavailable(name)


def _exec_nodes(nodes, namespace, filename="extender.py"):
    exec(
        compile(ast.Module(body=list(nodes), type_ignores=[]), filename, "exec"),
        namespace,
    )
    return namespace


@functools.lru_cache(maxsize=1)
def _fl2va_engine_tree():
    """The parsed ``fl2va_engine.py``; its torch/comfy imports never execute."""
    return ast.parse((ROOT / "fl2va_engine.py").read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=1)
def fl2va_engine_symbols():
    """The pure ``fl2va_engine`` provenance/reuse names, as the real function objects.

    The module cannot be imported outside a ComfyUI host, so its pure definitions are
    AST-extracted with the same idiom the rest of the suite uses.  They are registered in
    the render namespace, never re-implemented: the stand-in must exercise the product's
    own digest and class table.
    """
    tree = _fl2va_engine_tree()
    wanted = set(FL2VA_ENGINE_FUNCTIONS)
    nodes = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in wanted
    ]
    missing = wanted - {node.name for node in nodes}
    if missing:
        raise HostStandinError(
            f"fl2va_engine.py is missing the provenance function(s): {sorted(missing)}"
        )
    assignments = _assignment_nodes(tree, FL2VA_ENGINE_ASSIGNMENTS)
    namespace = {
        "json": json,
        "hashlib": hashlib,
        "uuid": uuid,
        "Mapping": Mapping,
    }
    _exec_nodes(assignments, namespace, "fl2va_engine.py")
    _exec_nodes(nodes, namespace, "fl2va_engine.py")
    return namespace


# --------------------------------------------------------------------------------------
# the stand-in's FL2VA manifest store and recorder seams
# --------------------------------------------------------------------------------------
class StandinFl2vaStore:
    """The stand-in's FL2VA cache state: in-memory only, never a real cache file.

    The renderer's own persistence seams are bound to these methods, so the real
    ``_extend_fl2va`` loop runs its genuine control flow (cached/computed hard reuse,
    validation, resampling) without writing a byte outside the run's temporary root.
    """

    def __init__(self, cache_root):
        self.cache_root = Path(cache_root)
        self.data_path = self.cache_root / "fl2va_standin" / "chain.h3cache"
        self.manifest_path = self.cache_root / "fl2va_standin" / "manifest.json"
        self.writes = []
        self.syncs = 0
        self.manifest = self._empty_manifest()

    # -- state ------------------------------------------------------------------------
    def _empty_manifest(self):
        return {
            "build": FL2VA_MANIFEST_BUILD,
            "version": 1,
            "segments": [],
            "geometry": None,
            "resolution": dict(STANDIN_RESOLUTION),
            "final_frame_count": 0,
            "updated_at": 0.0,
        }

    def reset(self, *, segments=()):
        """Reset the state, optionally seeding already-cached segments (A7.a control)."""
        self.manifest = self._empty_manifest()
        self.manifest["segments"] = [dict(segment) for segment in segments]
        self.writes = []
        self.syncs = 0
        return self

    def seed_cached(self, clip_id, *, computed=True, validated=False):
        """Mark one clip as already cached before a render (the A7.a negative control).

        The seeded descriptor is a *pre-iteration* cache entry: after the one-time migration
        the only way such an entry can reach a render is stamped ``legacy`` with the manifest
        marker recorded, which is exactly what this seeds.
        """
        clip_id = str(clip_id)
        segments = [
            segment
            for segment in self.manifest.get("segments", [])
            if str(segment.get("clip_id")) != clip_id
        ]
        segments.append(
            {
                "clip_id": clip_id,
                "index": len(segments),
                "computed": bool(computed),
                "validated": bool(validated),
                "generation_seed": None,
                "provenance": {"schema": 1, "origin": "legacy"},
            }
        )
        self.manifest = dict(self.manifest)
        self.manifest["segments"] = segments
        self.manifest["provenance_migration"] = 1
        return self

    def _copy(self):
        return json.loads(json.dumps(self.manifest))

    def _write(self, payload):
        self.manifest = dict(payload)
        self.manifest["updated_at"] = time.time()

    def segment_ids(self):
        return tuple(str(segment.get("clip_id")) for segment in self.manifest.get("segments", []))

    # -- the renderer's seams ---------------------------------------------------------
    def sync(self, owner, fps, clip_ids):
        wanted = [str(clip_id) for clip_id in clip_ids or ()]
        segments = [
            dict(segment)
            for segment in self.manifest.get("segments", [])
            if str(segment.get("clip_id")) in wanted
        ]
        segments.sort(key=lambda segment: wanted.index(str(segment.get("clip_id"))))
        for index, segment in enumerate(segments):
            segment["index"] = index
        self.manifest = dict(self.manifest)
        self.manifest["segments"] = segments
        self.manifest["editor_clip_order"] = list(wanted)
        self.syncs += 1
        return self.data_path, self.manifest_path, self._copy()

    def cached_ids(self, manifest=None):
        source = self.manifest if manifest is None else manifest
        return {str(segment.get("clip_id")) for segment in source.get("segments", [])}

    def drop(self, owner, fps, clip_ids, drop_ids):
        dropped = {str(clip_id) for clip_id in drop_ids or ()}
        segments = [
            dict(segment)
            for segment in self.manifest.get("segments", [])
            if str(segment.get("clip_id")) not in dropped
        ]
        self.manifest = dict(self.manifest)
        self.manifest["segments"] = segments
        return self.data_path, self.manifest_path, self._copy()

    def store_segment(
        self,
        owner,
        fps,
        clip_ids,
        index,
        clip_id,
        sampled,
        *,
        validated=False,
        run_mode="",
        dependency_meta=None,
        computed=False,
        generation_seed=None,
        first_visible_offset=0,
        provenance=None,
        applied_guides=None,
    ):
        clip_id = str(clip_id)
        segments = [
            dict(segment)
            for segment in self.manifest.get("segments", [])
            if str(segment.get("clip_id")) != clip_id
        ]
        descriptor = {
            "clip_id": clip_id,
            "index": int(index),
            "computed": bool(computed),
            "validated": bool(validated),
            "generation_seed": generation_seed,
            "first_source": (dependency_meta or {}).get("first_source", "manual"),
        }
        # The real writer commits the segment, its provenance and its applied rows in one
        # atomic write; the in-memory manifest holds them on one descriptor for the same
        # reason (a reader can never observe a segment without either member).
        if isinstance(provenance, Mapping):
            descriptor["provenance"] = json.loads(json.dumps(dict(provenance)))
        if applied_guides is not None:
            descriptor["guide_frames"] = json.loads(json.dumps(dict(applied_guides)))
        segments.append(descriptor)
        wanted = [str(item) for item in clip_ids or ()]
        segments.sort(key=lambda segment: wanted.index(str(segment.get("clip_id"))) if str(segment.get("clip_id")) in wanted else len(wanted))
        self.manifest = dict(self.manifest)
        self.manifest["segments"] = segments
        previous_handle = {"manifest_build": self.manifest.get("build"), "count": len(segments)}
        return (
            previous_handle,
            None,
            self._copy(),
            f"FL2VA clip {int(index) + 1} stored",
            0.0,
        )

    def set_guide_frames(self, owner, clip_id, rows):
        """The exact-match reuse commit: write applied rows only when the clip has none."""
        segments = [dict(segment) for segment in self.manifest.get("segments", [])]
        target = next(
            (
                segment
                for segment in segments
                if str(segment.get("clip_id") or "") == str(clip_id)
            ),
            None,
        )
        existing = target.get("guide_frames") if target is not None else None
        if target is None or (isinstance(existing, Mapping) and existing):
            return self._copy()
        visible = {
            str(guide_id): dict(row)
            for guide_id, row in (rows or {}).items()
            if isinstance(row, Mapping)
        }
        if not visible:
            return self._copy()
        target["guide_frames"] = json.loads(json.dumps(visible))
        self.manifest = dict(self.manifest)
        self.manifest["segments"] = segments
        return self._copy()

    def set_validation(self, owner, fps, clip_ids, validation_by_id, run_mode=None):
        by_id = dict(validation_by_id or {})
        segments = []
        for segment in self.manifest.get("segments", []):
            copy = dict(segment)
            clip_id = str(copy.get("clip_id"))
            if clip_id in by_id:
                copy["validated"] = bool(by_id[clip_id])
            segments.append(copy)
        self.manifest = dict(self.manifest)
        self.manifest["segments"] = segments
        return {"manifest_build": self.manifest.get("build")}, self._copy()

    def cache_plan(self, *args, **kwargs):
        return self._copy(), {}

    def continuity(self, data_path, segments):
        return {}

    def write_json(self, path, payload):
        target = Path(path)
        self.writes.append((str(target), json.loads(json.dumps(payload))))
        return None

    def size_mb(self, *args, **kwargs):
        return 0.0


class ProgressRecorder:
    """Records the renderer's progress callbacks (no UI, no server, no side effect)."""

    def __init__(self):
        self.calls = []

    def __call__(self, owner, index, total, phase, message):
        self.calls.append(
            {"owner": owner, "index": index, "total": total, "phase": phase, "message": message}
        )
        return None


class _StandinBlocker:
    """The injected execution blocker: records its message exactly like the host class."""

    def __init__(self, message):
        self.message = message

    def __repr__(self):
        return f"<standin-blocker {self.message!r}>"


# --------------------------------------------------------------------------------------
# the recording renderer (R1-B7)
# --------------------------------------------------------------------------------------
class RecordingRenderer:
    """The render boundary: records the call and (optionally) calls the real renderer.

    ``call_through=True`` with ``target="fl2va"`` invokes the extracted real
    ``MiniMaxH3Extender._extend_fl2va``; the conditioner and sampler are replaced at
    their own seams inside :class:`HostStandin`.  ``call_through=False`` is the
    replace-only fake, permitted only for a "nothing rendered" claim.
    """

    def __init__(self, host, *, call_through=True, target="fl2va", expect_dispatch=False):
        if target not in ("fl2va", "ref2va"):
            raise HostStandinError(f"unknown renderer target {target!r}")
        self.host = host
        self.call_through = bool(call_through)
        self.target = target
        self.expect_dispatch = bool(expect_dispatch)
        self.records = []

    @property
    def calls(self):
        return self.records

    def _real_renderer(self):
        if self.target == "fl2va":
            return self.host.fl2va_renderer
        return self.host.ref2va_renderer

    def __call__(self, extender_instance, **kwargs):
        applied_prompts = kwargs.pop("applied_prompts", None) or {}
        kwargs.pop("enhancement_active", None)
        kwargs.pop("resolved_refs", None)
        # Render receives a copy of the approved inputs and mutates no authored prompt.
        clips = [dict(clip) for clip in kwargs.get("clips") or ()]
        applied = {str(key): str(value) for key, value in dict(applied_prompts).items()}
        for clip in clips:
            clip_id = str(clip.get("id") or "")
            if clip_id in applied:
                clip["prompt"] = applied[clip_id]
        kwargs["clips"] = clips

        record = {
            "renderer": FL2VA_RENDERER_IDENTITY if self.target == "fl2va" else "ref2va_independent.run",
            "target": self.target,
            "call_through": self.call_through,
            "applied_prompts": tuple(sorted(applied)),
            "keyword_names": tuple(sorted(kwargs)),
            "dropped_keywords": (),
            "result": None,
            "error": None,
        }
        self.records.append(record)

        if not self.call_through:
            if self.expect_dispatch:
                raise RenderStubProhibited(
                    "a replace-only renderer fake cannot be used to claim a positive "
                    "dispatch (R1-B7); use call_through=True with a 'nothing rendered' claim"
                )
            record["conditioner_calls"] = len(self.host.conditioner.calls)
            record["sampler_calls"] = len(self.host.sampler.calls)
            record["ref2va_calls"] = len(self.host.ref2va_renderer.calls)
            record["manifest_build"] = self.host.fl2va_store.manifest.get("build")
            return self.host.stub_render_result()

        payload = dict(kwargs)
        if self.target == "fl2va":
            payload = self.host.adapt_fl2va_render_kwargs(payload)
            record["dropped_keywords"] = tuple(
                sorted(set(kwargs) - set(payload) - {"kwargs"})
            )
        try:
            result = self._real_renderer()(extender_instance, **payload)
        except BaseException as exc:  # recorded, then propagated unchanged
            record["error"] = f"{type(exc).__name__}: {exc}"
            raise
        record["result"] = sorted(result) if isinstance(result, Mapping) else type(result).__name__
        record["conditioner_calls"] = len(self.host.conditioner.calls)
        record["sampler_calls"] = len(self.host.sampler.calls)
        record["ref2va_calls"] = len(self.host.ref2va_renderer.calls)
        record["manifest_build"] = self.host.fl2va_store.manifest.get("build")
        record["segments"] = self.host.fl2va_store.segment_ids()
        return result


class Ref2vaRenderSpy:
    """A recording double for the Ref2VA renderer (A7 asserts it is never invoked)."""

    def __init__(self, builder=None):
        self.calls = []
        self.builder = builder

    def __call__(self, extender_instance, **kwargs):
        self.calls.append({"extender_instance": extender_instance, "keyword_names": tuple(sorted(kwargs))})
        clips = kwargs.get("clips") or []
        state = {
            "generation_mode": "ref2va",
            "motion_context": False,
            "clips_json": json.dumps({"version": 2, "clips": [clip.get("id") for clip in clips]}),
            "clip_count": len(clips),
            "cached_count": 0,
            "validated_count": 0,
            "generated": [],
            "status": "Ref2VA stand-in render (recording double)",
            "resolved_width": STANDIN_RESOLUTION["width"],
            "resolved_height": STANDIN_RESOLUTION["height"],
            "resolution_mode": "manual",
            "megapixels": 0.40,
        }
        return {
            "ui": {"h3_extender_state": [state]},
            "result": (
                {"manifest_build": FL2VA_MANIFEST_BUILD},
                len(clips),
                0,
                "Ref2VA stand-in render (recording double)",
                0.0,
                STANDIN_BUILD,
            ),
        }


# --------------------------------------------------------------------------------------
# the loopback page server (the A3 lane's local URL)
# --------------------------------------------------------------------------------------
class _StandinRequestHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):  # noqa: N802 - the stdlib handler name
        route = urllib.parse.urlsplit(self.path).path
        entry = self.server.routes.get(route)
        if entry is None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body, content_type = entry
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # keep the run output clean; no request logging
        return None


class LocalPageServer:
    """A loopback-only HTTP server for the generated page and the real adapter file."""

    def __init__(self, routes):
        handler = type("_BoundHandler", (_StandinRequestHandler,), {})
        self.httpd = http.server.ThreadingHTTPServer((LOOPBACK, 0), handler)
        self.httpd.daemon_threads = True
        self.httpd.routes = dict(routes)
        self._thread = None

    @property
    def url(self):
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{int(port)}/"

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(
                target=self.httpd.serve_forever,
                name="fl2va-standin-page-server",
                daemon=True,
            )
            self._thread.start()
        return self.url

    def close(self):
        if self._thread is not None:
            self.httpd.shutdown()
        self.httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None


# --------------------------------------------------------------------------------------
# one host run's outcome
# --------------------------------------------------------------------------------------
@dataclass
class HostOutcome:
    """What one stand-in run did: the node result plus every recorded count."""

    kind: str
    state: Mapping
    result: object = None
    error: str = ""
    transport_calls: int = 0
    image_loads: tuple = ()
    conditioner_calls: int = 0
    sampler_calls: int = 0
    renderer_records: tuple = ()
    record_identity: object = None
    progress: tuple = ()

    @property
    def status(self):
        return str(self.state.get("status") or "")

    @property
    def rendered(self):
        return self.kind == "render"

    def require_dispatch(self):
        """Raise unless this outcome came from a call-through renderer (R1-B7)."""
        records = [record for record in self.renderer_records if record.get("call_through")]
        if not records:
            raise RenderStubProhibited(
                "this outcome carries no call-through renderer record, so it cannot prove dispatch"
            )
        return self


# --------------------------------------------------------------------------------------
# the stand-in host
# --------------------------------------------------------------------------------------
_RUN_SEQUENCE = [0]


@dataclass
class _HostPaths:
    root: Path
    user: Path
    cache: Path
    temp: Path
    profile: Path


class HostStandin:
    """A context-managed, isolated stand-in host for the FL2VA oracles.

    ``HostStandin(tmp_path)`` creates ``<tmp_path>/standin_run_<n>/`` with the four
    isolated roots, writes a generated synthetic workflow/config/page inside it, and
    removes the whole root on :meth:`close`.  Two instances may run in one session;
    their roots never overlap.
    """

    def __init__(
        self,
        tmp_path,
        *,
        clips=None,
        owner=STANDIN_OWNER,
        generation_mode="fl2va",
        mode="review_first",
        brief="A synthetic stand-in brief.",
        system_prompt="Write one compact synthetic prompt per clip.",
        model="synthetic/standin-text-model",
        transport=None,
    ):
        self.workspace = Path(tmp_path).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        adapter_path = (ROOT / STANDIN_ADAPTER_PATH).resolve()
        if not adapter_path.is_file():
            raise HostStandinError(
                "the stand-in needs the repository's real web/extender.js adapter file"
            )
        _RUN_SEQUENCE[0] += 1
        self.root = (self.workspace / f"{STANDIN_ROOT_PREFIX}_{_RUN_SEQUENCE[0]}").resolve()
        roots = fx.standin_roots(self.root)
        self.roots = _HostPaths(
            root=self.root,
            user=roots["user"],
            cache=roots["cache"],
            temp=roots["temp"],
            profile=roots["profile"],
        )
        self.owner = str(owner)
        self.generation_mode = str(generation_mode)
        self.mode = str(mode)
        self.brief = str(brief)
        self.system_prompt = str(system_prompt)
        self.model = str(model)
        self.fl2va_model = "standin-h3-fl2va-model"
        self.instance = types.SimpleNamespace(name=FL2VA_RENDERER_CLASS)
        self._closed = False
        self._server = None
        self._runs = 0
        self._nonce = 0

        # One explicit environment mapping: the provider variable only, synthetic value.
        self.environment = {pe.API_KEY_ENV: SYNTHETIC_CREDENTIAL}

        source_clips = fx.fl2va_clips("both") if clips is None else clips
        self.clips = json.loads(json.dumps(fx.jsonable_clips(source_clips)))
        self.refs_json = json.dumps({"version": 2, "refs": []})

        # The doubles: one permitted boundary fake and the two seam doubles.
        self.transport = transport if transport is not None else fx.FakeTransport(
            body=fx.ref2va_answer(tuple(clip["id"] for clip in self.clips))
        )
        self.loader = fx.LoaderSpy.from_images(fx.SYNTHETIC_IMAGES)
        self.conditioner = fx.ConditionerSpy()
        self.sampler = fx.SamplerSpy()
        self.ref2va_renderer = Ref2vaRenderSpy()
        self.progress = ProgressRecorder()
        self.fl2va_store = StandinFl2vaStore(self.roots.cache)

        # The generated workflow and config, written only inside the run's temp root.
        self.workflow = self._build_workflow()
        self.config = self._build_config()
        self.workflow_path = (self.roots.temp / "workflow.json").resolve()
        self.config_path = (self.roots.temp / "config.json").resolve()
        self.page_path = (self.roots.temp / "review-first.html").resolve()
        self.workflow_path.write_text(
            json.dumps(self.workflow, indent=2, sort_keys=True), encoding="utf-8"
        )
        self.config_path.write_text(
            json.dumps(self.config, indent=2, sort_keys=True), encoding="utf-8"
        )
        self.page_bytes = self._build_page()
        self.page_path.write_bytes(self.page_bytes)
        self.adapter_path = adapter_path
        self.adapter_bytes = self.adapter_path.read_bytes()

        self.touched_paths = [
            self.root,
            self.roots.user,
            self.roots.cache,
            self.roots.temp,
            self.roots.profile,
            self.workflow_path,
            self.config_path,
            self.page_path,
            self.fl2va_store.data_path,
            self.fl2va_store.manifest_path,
        ]
        self._namespaces = {}
        self._assert_confined()

    # -- generated documents ----------------------------------------------------------
    def _build_workflow(self):
        return {
            "generated": True,
            "synthetic": True,
            "version": 2,
            "note": "Generated by the CA-03 stand-in host; discarded with its temp root.",
            "nodes": [
                {
                    "type": "MiniMaxH3Extender",
                    "inputs": {
                        "generation_mode": self.generation_mode,
                        "run_mode": "full_batch",
                        "enhancement_mode": self.mode,
                        "resolution_mode": "manual",
                        "width": STANDIN_RESOLUTION["width"],
                        "height": STANDIN_RESOLUTION["height"],
                        "clips_json": json.dumps({"clips": self.clips}, sort_keys=True),
                    },
                }
            ],
            "clips": self.clips,
        }

    def _build_config(self):
        return {
            "generated": True,
            "synthetic": True,
            "version": 1,
            "provider": {
                "model": self.model,
                "base_url": pe.PROVIDER_BASE_URL,
                "transport": "injected-fake (no egress)",
            },
            "roots": {
                "user": str(self.roots.user),
                "cache": str(self.roots.cache),
                "temp": str(self.roots.temp),
                "profile": str(self.roots.profile),
            },
            "modes": {"generation_mode": self.generation_mode, "enhancement_mode": self.mode},
        }

    def _build_page(self):
        state = {
            "schema": "fl2va-standin/1",
            "mode": self.mode,
            "generation_mode": self.generation_mode,
            "clip_ids": [clip["id"] for clip in self.clips],
            "frame_counts": dict(fx.EXPECTED_FRAME_COUNTS),
            "review_first": True,
        }
        shim = (
            "window.__FL2VA_STANDIN_STATE__ = "
            + json.dumps(state, sort_keys=True)
            + ";\n"
            "window.app = {registerExtension: function (extension) {"
            " window.__FL2VA_STANDIN_EXTENSION__ = extension; }};\n"
            "window.api = {fetchApi: async function () {"
            " return window.__FL2VA_STANDIN_STATE__; }};\n"
            "window.LiteGraph = {createNode: function () { return {}; }};\n"
        )
        # The page imports the REAL product adapter; the inline block is only the
        # ComfyUI module shim those globals need.
        return (
            "<!doctype html>\n"
            '<html lang="en"><head><meta charset="utf-8">'
            "<title>FL2VA stand-in review (synthetic)</title></head>\n"
            '<body data-standin="review-first">\n'
            '<main id="standin-review-root"></main>\n'
            f"<script>\n{shim}</script>\n"
            f'<script type="module" src="/{STANDIN_ADAPTER_PATH}"></script>\n'
            "</body></html>\n"
        ).encode("utf-8")

    # -- confinement ------------------------------------------------------------------
    def _assert_confined(self):
        for path in self.touched_paths:
            if not fx.is_within(path, self.root):
                raise HostConfinementError(
                    f"the stand-in touched a path outside its run temporary root: {path.name}"
                )
        if set(self.environment) != {pe.API_KEY_ENV}:
            raise HostConfinementError(
                "the stand-in environment mapping must carry only the synthetic provider key"
            )
        if self.environment[pe.API_KEY_ENV] != SYNTHETIC_CREDENTIAL:
            raise HostConfinementError(
                "the stand-in environment mapping must carry only the synthetic value"
            )

    # -- the extracted real namespaces ------------------------------------------------
    @property
    def enhancement(self):
        """The real enabled-path namespace, extracted from ``extender.py``."""
        if "enhancement" not in self._namespaces:
            self._namespaces["enhancement"] = self._build_enhancement_namespace()
        return self._namespaces["enhancement"]

    @property
    def fl2va_namespace(self):
        """The real FL2VA renderer namespace, with the seam doubles bound."""
        if "fl2va" not in self._namespaces:
            self._namespaces["fl2va"] = self._build_fl2va_namespace()
        return self._namespaces["fl2va"]

    @property
    def fl2va_renderer(self):
        return self.fl2va_namespace[FL2VA_RENDERER_NAME]

    def _base_namespace(self):
        namespace = {
            "__builtins__": builtins,
            "Mapping": Mapping,
            "hmac": hmac,
            "json": json,
            "re": re,
            "math": __import__("math"),
            "logging": logging,
            "weakref": weakref,
            "pe": pe,
            "_LOG": logging.getLogger("ca03-fl2va-standin"),
            "_ExecutionBlocker": _StandinBlocker,
        }
        namespace.update(_HOST_CONSTANTS)
        return namespace

    def _build_enhancement_namespace(self):
        tree = _extender_tree()
        nodes = _module_function_nodes(tree, ENHANCEMENT_FUNCTIONS)
        assignments = _assignment_nodes(tree, ENHANCEMENT_ASSIGNMENTS)
        namespace = self._base_namespace()
        namespace.update(
            {
                # The real stdlib-only conditioning seam (ref2va_independent).
                "_ref2va_readonly_audio_plan": r2.readonly_audio_plan,
                "_ref2va_slot_assignment": r2.resolve_clip_slot_assignment,
                "_ref2va_media_accounting": r2.clip_media_accounting,
                "_ref2va_preflight_media": r2.preflight_enabled_media,
                "_ref2va_assert_media_limit": r2.assert_clip_media_limit,
                "_ref2va_shared_video_signature": r2.shared_video_signature,
                # The stand-in's inert collaborators for the enabled path.
                "_state_json": self._state_json,
                "_send_extender_ref_pack_import": lambda *args, **kwargs: None,
                "_store_external_reference": lambda *args, **kwargs: (_ for _ in ()).throw(
                    HostStandinError("the stand-in never imports an external reference pack")
                ),
                "_ref_path": lambda asset_id: self._ref_path_unavailable(asset_id),
            }
        )
        _exec_nodes(assignments, namespace)
        _exec_nodes(nodes, namespace)
        _bind_unavailable(namespace, nodes)
        return namespace

    def _build_fl2va_namespace(self):
        tree = _extender_tree()
        method = _class_method_node(tree, FL2VA_RENDERER_CLASS, FL2VA_RENDERER_NAME)
        timing = _module_function_nodes(tree, FL2VA_TIMING_FUNCTIONS)
        handoff = _module_function_nodes(tree, FL2VA_RENDER_FUNCTIONS)
        store = self.fl2va_store
        namespace = self._base_namespace()
        namespace.update(
            {
                "time": time,
                # The real pure fl2va_engine provenance/reuse names (step 07): the digest
                # membership and the closed class table are the product's own, never a
                # stand-in re-implementation.
                **fl2va_engine_symbols(),
                # The extender imports the class table under its local alias.
                "_fl2va_provenance_origin": fl2va_engine_symbols()["provenance_origin"],
                "_ensure_cache_root": lambda: self.cache_root,
                "set_fl2va_clip_guide_frames": store.set_guide_frames,
                # Real timing arithmetic from the same file (no literal duplication).
                # The FL2VA cache/persistence seams are the stand-in's own state doubles.
                "sync_fl2va_manifest": store.sync,
                "cached_fl2va_ids": store.cached_ids,
                "drop_fl2va_cached_ids": store.drop,
                "store_fl2va_segment": store.store_segment,
                "set_fl2va_validation": store.set_validation,
                "cache_full_batch_fl2va_plan": store.cache_plan,
                "continuity_signatures_for_segments": store.continuity,
                "_write_json_atomic": store.write_json,
                "_cache_size_mb": store.size_mb,
                "clear_full_batch_interrupt": lambda *args, **kwargs: None,
                "full_batch_interrupt_requested": lambda *args, **kwargs: False,
                "resolve_fl2va_previous_frame": lambda *args, **kwargs: (_ for _ in ()).throw(
                    HostStandinError("the stand-in never resolves a Previous-clip frame")
                ),
                # The two seams under test.
                "make_fl2va_conditioning": self.conditioner,
                "_sample_h3": self.sampler,
                # Everything below is render plumbing that is not the boundary under test.
                "_apply_per_clip_loras": lambda instance, model, clip, loras, index: (model, clip),
                "_begin_batch_checkpoint": lambda path, manifest, run_mode: (manifest, None),
                "_finish_batch_checkpoint": lambda path, manifest: manifest,
                "_interrupt_batch_checkpoint": lambda path, manifest, *args: manifest,
                "_pin_full_batch_export_profile": lambda path, manifest, run_mode, profile: (
                    manifest,
                    profile,
                ),
                "_prepare_continue_source_random_access": lambda *args, **kwargs: (
                    args[2],
                    None,
                    None,
                    None,
                    False,
                ),
                "_resolve_generation_resolution": lambda *args, **kwargs: {
                    "width": STANDIN_RESOLUTION["width"],
                    "height": STANDIN_RESOLUTION["height"],
                    "megapixels": _HOST_CONSTANTS["DEFAULT_MEGAPIXELS"],
                    "mode": "manual",
                    "fallback": False,
                },
                "_resolution_from_manifest": self._resolution_from_manifest,
                "_normalize_color_adjustment": lambda value=None: dict(value or {}),
                "_fl2va_computed_ids": lambda manifest: tuple(
                    str(segment.get("clip_id"))
                    for segment in (manifest or {}).get("segments", [])
                    if segment.get("computed")
                ),
                "_refine_settings_payload": lambda *args, **kwargs: {},
                "_refine_settings_changed": lambda manifest, payload: False,
                "_refine_fl2va_sample": lambda *args, **kwargs: (_ for _ in ()).throw(
                    HostStandinError("the stand-in never refines a sample")
                ),
                "_resolve_sample_sigmas": lambda sigmas, denoise: list(sigmas or ()),
                "_load_reference_tensor": self._load_reference_tensor,
                "_send_extender_progress": self.progress,
                "_send_extender_prompt_pack_import": lambda *args, **kwargs: None,
                "_state_json": self._state_json,
                "_cleanup_full_batch_aimdo_between_clips": lambda *args, **kwargs: None,
                "target_dimensions": lambda *args, **kwargs: (
                    STANDIN_RESOLUTION["width"],
                    STANDIN_RESOLUTION["height"],
                ),
                # Deliberately loud: the Continue-video head-guide path and the Ref2VA
                # Motion context are never reachable on an FL2VA plan here, so reaching
                # them raises a named HostStandinError instead of silently rendering.
                "MiniMaxH3MotionContextRAM": _unavailable("MiniMaxH3MotionContextRAM"),
                "_build_continue_context_latent": _unavailable("_build_continue_context_latent"),
                "_continue_head_guide_conditioning": _unavailable(
                    "_continue_head_guide_conditioning"
                ),
            }
        )
        _exec_nodes(timing, namespace)
        _exec_nodes(_assignment_nodes(tree, FL2VA_RENDER_ASSIGNMENTS), namespace)
        _exec_nodes(handoff, namespace)
        _exec_nodes([method], namespace)
        _bind_unavailable(namespace, [method] + handoff)
        return namespace

    # -- inert collaborators ----------------------------------------------------------
    def _state_json(self, clips, *args, **kwargs):
        return json.dumps(
            {
                "version": 2,
                "clips": [str(clip.get("id") or "") for clip in clips or ()],
                "standin": True,
            },
            sort_keys=True,
        )

    def _ref_path_unavailable(self, asset_id):
        raise HostStandinError(
            "the stand-in never reads the real reference store; pass LoaderSpy bytes instead"
        )

    def _resolution_from_manifest(self, manifest):
        resolution = (manifest or {}).get("resolution")
        return dict(resolution) if isinstance(resolution, Mapping) and resolution else None

    def _load_reference_tensor(self, descriptor):
        """A synthetic tensor sentinel; never decodes an image and never touches disk."""
        if not isinstance(descriptor, Mapping):
            raise HostStandinError("the stand-in needs a reference descriptor, not a path")
        return f"standin-tensor:{str(descriptor.get('id') or '')[:12]}"

    # -- the render seam --------------------------------------------------------------
    def adapt_fl2va_render_kwargs(self, kwargs):
        """Map the enabled path's renderer payload onto the real ``_extend_fl2va``.

        ``_extend_enhanced`` forwards ``render_inputs`` unchanged, which does not carry
        ``fl2va_model`` (``extend()`` reads it from the optional ``kwargs`` bundle) and
        does carry Ref2VA-only keys.  The stand-in performs exactly that translation, so
        the real FL2VA renderer receives its own parameter set; nothing else is changed.
        """
        signature = inspect.signature(self.fl2va_renderer)
        accepted = {
            name
            for name, parameter in signature.parameters.items()
            if name != "self"
        }
        payload = {key: value for key, value in kwargs.items() if key in accepted}
        bundle = kwargs.get("kwargs") if isinstance(kwargs.get("kwargs"), Mapping) else {}
        if "fl2va_model" in accepted and payload.get("fl2va_model") is None:
            payload["fl2va_model"] = bundle.get("fl2va_model") or self.fl2va_model
        if "audio_vae" in accepted and payload.get("audio_vae") is None:
            payload["audio_vae"] = bundle.get("audio_vae") or "standin-h3-audio-vae"
        if "export_profile" in accepted and payload.get("export_profile") is None:
            payload["export_profile"] = {"codec": "h264", "crf": 18, "preset": "medium"}
        missing = {
            name
            for name, parameter in signature.parameters.items()
            if name != "self"
            and parameter.default is inspect.Parameter.empty
            and parameter.kind
            in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
            and name not in payload
        }
        if missing:
            raise HostStandinError(
                f"the stand-in renderer call omits required keyword(s): {sorted(missing)}"
            )
        return payload

    def render_inputs(self):
        """The exact ``render_inputs`` mapping ``extend()`` hands to ``_extend_enhanced``."""
        return {
            "model": "standin-h3-model",
            "clip": "standin-h3-clip",
            "vae": "standin-h3-vae",
            "audio_vae": "standin-h3-audio-vae",
            "run_mode": "full_batch",
            "width": STANDIN_RESOLUTION["width"],
            "height": STANDIN_RESOLUTION["height"],
            "ref_image_size": "match",
            "steps": 4,
            "sampler_name": "euler",
            "scheduler": "simple",
            "denoise": 1.0,
            "resolution_mode": "manual",
            "megapixels": _HOST_CONSTANTS["DEFAULT_MEGAPIXELS"],
            "refs_json": self.refs_json,
            "ref_pack": None,
            "export_profile": {"codec": "h264", "crf": 18, "preset": "medium"},
            "kwargs": {"fl2va_model": self.fl2va_model, "audio_vae": "standin-h3-audio-vae"},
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

    def recording_renderer(self, *, call_through=True, target=None, expect_dispatch=False):
        """The render boundary double; see :class:`RecordingRenderer` (R1-B7)."""
        target = self.generation_mode if target is None else target
        return RecordingRenderer(
            self, call_through=call_through, target=target, expect_dispatch=expect_dispatch
        )

    def drive_fl2va_render(self, *, renderer=None, clips=None, applied_prompts=None):
        """Call the renderer exactly as ``_extend_enhanced`` does on a render decision."""
        renderer = renderer if renderer is not None else self.recording_renderer()
        kwargs = self.render_inputs()
        kwargs.update(
            {
                "owner": self.owner,
                "clips": [dict(clip) for clip in (self.clips if clips is None else clips)],
                "active_prompt_pack_signature": "",
                "prompt_pack_imported": False,
                "external_prompt_pack": None,
                "applied_prompts": dict(applied_prompts or {}),
                "enhancement_active": True,
                "resolved_refs": (),
            }
        )
        return renderer(self.instance, **kwargs)

    def stub_render_result(self):
        """The replace-only fake's result: a valid shape that rendered nothing."""
        state = {
            "generation_mode": self.generation_mode,
            "clips_json": self._state_json(self.clips),
            "clip_count": len(self.clips),
            "generated": [],
            "status": "stand-in: nothing rendered",
            "resolved_width": STANDIN_RESOLUTION["width"],
            "resolved_height": STANDIN_RESOLUTION["height"],
            "resolution_mode": "manual",
            "megapixels": _HOST_CONSTANTS["DEFAULT_MEGAPIXELS"],
        }
        return {
            "ui": {"h3_extender_state": [state]},
            "result": ("standin-no-render", 0, 0, "stand-in: nothing rendered", 0.0, STANDIN_BUILD),
        }

    def seed_cached_clip(self, clip_id, *, computed=True, validated=False):
        """Seed the stand-in's FL2VA cache so a later render sees the clip as cached."""
        self.fl2va_store.seed_cached(clip_id, computed=computed, validated=validated)
        return self

    # -- the enabled path -------------------------------------------------------------
    def carrier(self, action="prepare"):
        """The one-shot carrier for a named action (all synthetic, never a secret)."""
        action = str(action or "").strip().lower()
        if action in ("prepare", "regenerate"):
            self._nonce += 1
            return fx.prepare_carrier(f"standin-nonce-{self._nonce}", kind=action)
        if action == "auto":
            self._nonce += 1
            return fx.auto_carrier(f"standin-auto-token-{self._nonce}")
        if action == "approve":
            identity = self.current_identity()
            if not identity:
                raise HostStandinError(
                    "the stand-in has no current proposal to approve; run a Prepare first"
                )
            return fx.approval_carrier(identity)
        if action in ("", "empty", "none"):
            return ""
        return str(action)

    def current_record(self):
        """The current stored proposal under the stand-in's cache root, or ``None``."""
        return pe.read_proposal(self.cache_root, self.owner)

    def current_identity(self):
        record = self.current_record()
        return str(record.identity) if record is not None else None

    @property
    def cache_root(self):
        return self.roots.cache

    def scope_error(self, **fields):
        """The real extracted ``_enhancement_scope_error`` (the A7.c gate oracle)."""
        return self.enhancement["_enhancement_scope_error"](**fields)

    def scene_factory(self, facts=None):
        """The real extracted lazy scene builder, bound to the stand-in's loader."""
        return self.enhancement["_enhancement_scene_factory"](
            brief=self.brief,
            system_prompt=self.system_prompt,
            model=self.model,
            facts=tuple(facts or ()),
            loader=self.loader,
        )

    def request_proposal(self, scene, requested_ids):
        """One real ``pe.request_proposal`` over the stand-in's fake transport."""
        return pe.request_proposal(
            scene, requested_ids, transport=self.transport, env=self.environment
        )

    def run(
        self,
        *,
        action="prepare",
        approval=None,
        mode=None,
        generation_mode=None,
        motion_context=False,
        run_mode="full_batch",
        brief=None,
        system_prompt=None,
        model=None,
        clips=None,
        refresh_revision=0,
        image_loader=None,
        transport=None,
        renderer=None,
        expect_dispatch=False,
    ):
        """Drive the node's enhanced path through the existing seam injection.

        The call is the same one ``extend()`` makes: one ``_extend_enhanced`` call that
        receives ``transport=``/``env=``/``renderer=``/``image_loader=`` explicitly and
        a cache root inside the stand-in's temporary root.  The outcome records the
        decision, every seam count and the stored record identity.
        """
        if self._closed:
            raise HostStandinError("this stand-in host is closed")
        carrier = self.carrier(action) if approval is None else approval
        generation_mode = self.generation_mode if generation_mode is None else generation_mode
        mode = self.mode if mode is None else mode
        clips = [dict(clip) for clip in (self.clips if clips is None else clips)]
        renderer = renderer if renderer is not None else self.recording_renderer(
            target="fl2va" if generation_mode == "fl2va" else "ref2va",
            expect_dispatch=expect_dispatch,
        )
        transport = self.transport if transport is None else transport
        image_loader = self.loader if image_loader is None else image_loader
        self._runs += 1
        try:
            result = self.enhancement["_extend_enhanced"](
                extender_instance=self.instance,
                mode=mode,
                owner=self.owner,
                clips=clips,
                generation_mode=generation_mode,
                motion_context=bool(motion_context),
                run_mode=run_mode,
                prompt_pack_connected=False,
                refs_json=self.refs_json,
                ref_pack=None,
                kwargs={},
                brief=self.brief if brief is None else brief,
                system_prompt=self.system_prompt if system_prompt is None else system_prompt,
                model=self.model if model is None else model,
                refresh_revision=int(refresh_revision),
                approval=carrier,
                cache_root=self.cache_root,
                manifest={},
                render_inputs=self.render_inputs(),
                renderer=renderer,
                blocker=_StandinBlocker,
                image_loader=image_loader,
                transport=transport,
                env=self.environment,
            )
        except pe.EnhancementError as exc:
            outcome = self._outcome(
                kind="error",
                state={"status": exc.message, "error": exc.category},
                result=None,
                error=exc.message,
                renderer=renderer,
                transport=transport,
                image_loader=image_loader,
            )
        else:
            state = {}
            if isinstance(result, Mapping):
                ui = result.get("ui")
                if isinstance(ui, Mapping):
                    rows = ui.get("h3_extender_state") or []
                    if rows and isinstance(rows[0], Mapping):
                        state = dict(rows[0])
            kind = "render" if getattr(renderer, "records", None) else "blocked"
            outcome = self._outcome(
                kind=kind,
                state=state,
                result=result,
                error="",
                renderer=renderer,
                transport=transport,
                image_loader=image_loader,
            )
        self._assert_confined()
        return outcome

    def _outcome(self, *, kind, state, result, error, renderer, transport, image_loader):
        record_path = pe.proposal_root(self.cache_root) / (
            pe.record_stem(self.owner) + ".json"
        )
        if record_path.exists() and record_path not in self.touched_paths:
            self.touched_paths.append(record_path.resolve())
        return HostOutcome(
            kind=kind,
            state=dict(state or {}),
            result=result,
            error=error,
            transport_calls=len(getattr(transport, "calls", ()) or ()),
            image_loads=tuple(getattr(image_loader, "calls", ()) or ()),
            conditioner_calls=len(self.conditioner.calls),
            sampler_calls=len(self.sampler.calls),
            renderer_records=tuple(getattr(renderer, "records", ()) or ()),
            record_identity=self.current_identity(),
            progress=tuple(self.progress.calls),
        )

    # -- the local URL (A3 lane) ------------------------------------------------------
    def start_local_url(self):
        """Start (once) the loopback server and return its base URL."""
        if self._closed:
            raise HostStandinError("this stand-in host is closed")
        if self._server is not None:
            return self._server.url
        routes = {
            "/": (self.page_bytes, "text/html; charset=utf-8"),
            f"/{STANDIN_ADAPTER_PATH}": (
                self.adapter_bytes,
                "text/javascript; charset=utf-8",
            ),
            "/standin-state.json": (
                json.dumps(self.describe(), sort_keys=True).encode("utf-8"),
                "application/json",
            ),
            "/standin-config.json": (self.config_path.read_bytes(), "application/json"),
        }
        self._server = LocalPageServer(routes)
        return self._server.start()

    def fetch(self, path="/", *, timeout=10.0):
        """GET one loopback route from this host's own server (``(status, body, type)``)."""
        if self._server is None:
            raise HostStandinError("call start_local_url() before fetching a route")
        url = self._server.url.rstrip("/") + str(path)
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return (
                int(response.status),
                response.read(),
                response.headers.get("Content-Type", ""),
            )

    def describe(self):
        """A synthetic, credential-free description of the stand-in's state."""
        return {
            "schema": "fl2va-standin/1",
            "root": str(self.root),
            "owner": self.owner,
            "modes": {"generation_mode": self.generation_mode, "enhancement_mode": self.mode},
            "clip_ids": [clip["id"] for clip in self.clips],
            "frame_counts": dict(fx.EXPECTED_FRAME_COUNTS),
            "guide_indices": {
                clip["id"]: [row["frame_idx"] for row in clip["guides"]]
                for clip in self.clips
            },
            "severed_boundaries": sorted(A7_DOUBLES["permitted_boundary_fakes"]),
            "runs": self._runs,
        }

    # -- lifecycle --------------------------------------------------------------------
    def close(self):
        """Close the loopback server and remove the run's root completely."""
        if self._closed:
            return None
        self._closed = True
        if self._server is not None:
            self._server.close()
            self._server = None
        self._assert_confined()
        fx.remove_standin_roots(
            {
                "root": self.roots.root,
                "user": self.roots.user,
                "cache": self.roots.cache,
                "temp": self.roots.temp,
                "profile": self.roots.profile,
            },
            remove_root=True,
        )
        return None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()
        return False


def standin_host(tmp_path, **kwargs):
    """Convenience constructor (kept tiny so consumers read as ``with standin_host(...)``)."""
    return HostStandin(tmp_path, **kwargs)
