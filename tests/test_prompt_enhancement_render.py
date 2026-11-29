"""CPU-only tests for the Ref2VA shared conditioning seam (plan step CA01-02).

Covers: the per-clip reference/audio slot resolver (including the surviving
reference-video soundtrack slots), the common media accounting and the existing
limit assertion, the enabled-mode preflight over non-Validated clips, the
read-only card-derived standalone-audio plan plus the rewritten wrapper's
legacy parity, the effective decoded-audio content identity, the named
shared-video signature, the seed-aware versioned per-clip render provenance
(CA02-04), the computed-reuse gate with its bulk-seed admission, and the
encoder-boundary fidelity of an 8,000-character applied prompt.

The pure seam helpers are AST-extracted from ref2va_independent.py exactly like
tests/test_project_autosave.py:21-25, so they load without torch or a ComfyUI
install.  The rewritten ``_stable_standalone_audio_clip_plan`` wrapper imports
the host adapter (``from . import extender as e``), so its parity test loads the
real module as ``<pkg>.ref2va_independent`` under a minimal fake ``<pkg>`` /
``<pkg>.extender`` package (the same fake seam step 04 extends).  No network, no
GPU, no provider call, no filesystem write.
"""
from __future__ import annotations

import ast
import base64
import copy
import dataclasses
import hashlib
import importlib.util
import inspect
import json
import re
from collections.abc import Mapping
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest
import uuid
import weakref

ROOT = Path(__file__).resolve().parents[1]

# The FL2VA step-06 oracles use step 04's stand-in host, its synthetic fixtures and the
# stdlib-only prompt-enhancement module - imported exactly like every sibling FL2VA test
# module does (no ComfyUI host, no torch, no network).
for _entry in (str(ROOT), str(ROOT / "tests")):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import fl2va_fixtures as fx  # noqa: E402
import fl2va_host_standin as host_standin  # noqa: E402
import prompt_enhancement as pe  # noqa: E402

# Host constants the seam helpers must receive from their caller
# (extender.py:110-119).  They are duplicated here on purpose: the standalone
# suite must not import the host module.
FPS = 24
MAX_MIXED_REF_ITEMS = 12
MAX_STANDALONE_AUDIO_REFS = 3
MAX_PICTURE_REFS = 9
MAX_VIDEO_REFS = 3

PKG = "ca01_render_seam_host"

PROVENANCE_VERSION = 2
ENHANCED_MARKER = "enhanced"
PROVENANCE_KEY = "render_provenance"
PROVENANCE_VERSION_KEY = "render_provenance_version"

SEAM_CONSTANTS = (
    "PROVENANCE_VERSION",
    "ENHANCED_MARKER",
    "PROVENANCE_KEY",
    "PROVENANCE_VERSION_KEY",
)

# Every definition the AST extraction must provide.  ``_canonical_json_bytes``
# is the shared canonical-JSON encoder the digest helpers call.
SEAM_DEFINITIONS = (
    "SlotAssignment",
    "resolve_clip_slot_assignment",
    "clip_media_accounting",
    "assert_clip_media_limit",
    "preflight_enabled_media",
    "pin_audio_plan",
    "readonly_audio_plan",
    "effective_audio_identity",
    "clip_render_provenance",
    "provenance_matches",
    "computed_reuse_decision",
    "provenance_fields",
    "shared_video_signature",
    "_canonical_json_bytes",
)

# Any of these calls inside a helper would mean the "read-only / no writer"
# property of acceptance criterion 1 no longer holds.
FORBIDDEN_WRITE_CALLS = {
    "open",
    "write",
    "write_text",
    "write_bytes",
    "mkdir",
    "makedirs",
    "unlink",
    "rename",
    "replace",
    "touch",
    "_write_json_atomic",
}


def module_tree():
    return ast.parse((ROOT / "ref2va_independent.py").read_text(encoding="utf-8"))


def function_node(tree, name):
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"ref2va_independent.py does not define {name}()")


def called_name(call):
    func = call.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def load_seam():
    """AST-extract the seam helpers into a fresh namespace (no host imports)."""
    tree = module_tree()
    nodes = [
        node
        for node in tree.body
        if (
            isinstance(node, (ast.FunctionDef, ast.ClassDef))
            and node.name in SEAM_DEFINITIONS
        )
        or (
            isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id in SEAM_CONSTANTS
                for target in node.targets
            )
        )
    ]
    namespace = {"json": json, "hashlib": hashlib, "dataclass": dataclasses.dataclass}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "ref2va_independent.py", "exec"), namespace)
    missing = [name for name in SEAM_DEFINITIONS + SEAM_CONSTANTS if name not in namespace]
    if missing:
        raise KeyError(f"ref2va_independent.py does not define the seam helper(s): {missing}")
    return namespace


class FakeArray:
    """Array stand-in: just ``shape``/``dtype``/``astype``/``tobytes``."""

    def __init__(self, data, shape, dtype="float32"):
        self._data = bytes(data)
        self.shape = tuple(shape)
        self.dtype = dtype

    def astype(self, dtype):
        return FakeArray(self._data, self.shape, str(dtype))

    def tobytes(self):
        return self._data


class FakeWaveform:
    """A contiguous CPU float32 tensor stand-in (``to``/``contiguous``/``numpy``)."""

    def __init__(self, samples, shape=None, dtype="float32", fail_numpy=False):
        self._data = bytes(samples)
        self.shape = tuple(shape if shape is not None else (1, max(1, len(self._data) // 4)))
        self.dtype = dtype
        self.fail_numpy = fail_numpy

    def to(self, *args, **kwargs):
        return self

    def contiguous(self):
        return self

    def numpy(self):
        if self.fail_numpy:
            raise RuntimeError("numpy() unavailable")
        return FakeArray(self._data, self.shape, self.dtype)


class FakeFrame:
    """One video frame; bytes are the frame's raw samples."""

    def __init__(self, data, fail_numpy=False):
        self._data = bytes(data)
        self.fail_numpy = fail_numpy

    def numpy(self):
        if self.fail_numpy:
            raise RuntimeError("frame numpy() unavailable")
        return FakeArray(self._data, (len(self._data),), "float16")

    def tobytes(self):
        if self.fail_numpy:
            raise RuntimeError("frame tobytes() unavailable")
        return self._data


class FakeVideo:
    """Video tensor stand-in: ``shape``/``dtype``/indexing per frame."""

    def __init__(self, frames, shape=None, dtype="float16", fail_numpy=False):
        self._frames = [bytes(frame) for frame in frames]
        self.shape = tuple(
            int(dim) for dim in (shape if shape is not None else (len(self._frames), 2, 2, 1))
        )
        self.dtype = dtype
        self.fail_numpy = fail_numpy

    def __getitem__(self, index):
        return FakeFrame(self._frames[int(index)], self.fail_numpy)


def audio_value(samples, *, sample_rate=48000, shape=(1, 8)):
    """A decoded AUDIO mapping stand-in: ``{"waveform": tensor, "sample_rate": int}``."""
    return {"waveform": FakeWaveform(samples, shape=shape), "sample_rate": sample_rate}


def reference_audio_plan(base_plan, clips, raw_pins):
    """Pre-rewrite rule transcribed from ref2va_independent.py:586-628.

    This is the oracle for the extraction: normalize the manifest pins (drop
    non-digit slot keys, drop clips that no longer exist), let existing pins
    win, let missing slots take the base-plan offset and set ``changed``, trim
    slots no longer in the clip's plan, and return ``(out, pins, changed)``.
    """
    pins = raw_pins if isinstance(raw_pins, dict) else {}
    pins = {
        str(clip_id): {
            str(slot): float(offset)
            for slot, offset in (slot_map.items() if isinstance(slot_map, dict) else [])
            if str(slot).isdigit()
        }
        for clip_id, slot_map in pins.items()
        if str(clip_id)
    }

    wanted_ids = {str(cfg.get("id") or f"clip_{i + 1}") for i, cfg in enumerate(clips)}
    pins = {clip_id: slot_map for clip_id, slot_map in pins.items() if clip_id in wanted_ids}

    out = []
    changed = pins != (raw_pins if isinstance(raw_pins, dict) else {})
    for i, (selected, slots, base_offsets) in enumerate(base_plan):
        clip_id = str(clips[i].get("id") or f"clip_{i + 1}")
        slot_map = dict(pins.get(clip_id) or {})
        resolved = {}
        for slot in slots:
            key = str(int(slot))
            if key in slot_map:
                resolved[int(slot)] = float(slot_map[key])
            else:
                value = float(base_offsets.get(int(slot), 0.0))
                slot_map[key] = value
                resolved[int(slot)] = value
                changed = True
        keep = {str(int(slot)) for slot in slots}
        trimmed = {key: value for key, value in slot_map.items() if key in keep}
        if trimmed != slot_map:
            changed = True
        if trimmed:
            pins[clip_id] = trimmed
        elif clip_id in pins:
            pins.pop(clip_id, None)
            changed = True
        out.append((selected, list(slots), resolved))
    return out, pins, changed


class ResolverTests(unittest.TestCase):
    """Scenarios 1-3: the single per-clip slot authority."""

    def setUp(self):
        self.seam = load_seam()
        self.refs = [{"id": "shared-picture-1"}, None, None, None, {"id": "shared-picture-5"}, None, None, None, None]
        self.ref_videos = [None] * MAX_VIDEO_REFS
        self.ref_video_audios = [None] * MAX_VIDEO_REFS

    def resolve(
        self,
        *,
        local_refs=None,
        standalone_audio_slots=(),
        refs=None,
        ref_videos=None,
        ref_video_audios=None,
        clip_index=0,
        fps=None,
    ):
        kwargs = dict(
            refs=self.refs if refs is None else refs,
            ref_videos=self.ref_videos if ref_videos is None else ref_videos,
            ref_video_audios=self.ref_video_audios if ref_video_audios is None else ref_video_audios,
            local_refs={} if local_refs is None else local_refs,
            standalone_audio_slots=standalone_audio_slots,
            clip_index=clip_index,
        )
        if fps is not None:
            kwargs["fps"] = fps
        return self.seam["resolve_clip_slot_assignment"](**kwargs)

    def test_resolver_shared_sparse_slots_and_local_picture_overrides(self):
        clip_1 = self.resolve(clip_index=0)
        self.assertEqual(clip_1.picture_slots, (1, 5))
        self.assertFalse(clip_1.local_visual)
        self.assertEqual(clip_1.video_slots, ())
        self.assertEqual(clip_1.audio_slots, ())
        self.assertEqual(clip_1.soundtrack_slots, ())

        shared_before = copy.deepcopy(self.refs)
        local_refs = {
            "images": [
                {"slot": 3, "ref": {"id": "local-picture-3"}},
                {"slot": 5, "ref": {"id": "local-picture-5"}},
            ]
        }
        clip_2 = self.resolve(local_refs=local_refs, clip_index=1)
        # Slot 3 is added by the clip-local picture; slot 5 keeps a single entry
        # because the clip-local value replaces the shared one in place.
        self.assertEqual(clip_2.picture_slots, (1, 3, 5))
        self.assertEqual(clip_2.picture_slots.count(5), 1)
        self.assertTrue(clip_2.local_visual)
        self.assertEqual(self.refs, shared_before, "the resolver must not mutate its inputs")

    def test_local_video_suppresses_paired_soundtrack_and_records_survivor(self):
        soundtrack_1 = audio_value(b"\x01\x00\x00\x00" * 4)
        soundtrack_2 = audio_value(b"\x02\x00\x00\x00" * 4)

        assignment = self.resolve(
            local_refs={"videos": [{"slot": 1, "media": {"id": "local-video-1"}}]},
            ref_videos=[object(), None, None],
            ref_video_audios=[soundtrack_1, None, None],
            fps=FPS,
        )
        self.assertEqual(assignment.video_slots, (1,))
        self.assertEqual(assignment.soundtrack_slots, ())
        self.assertEqual(assignment.audio_slots, ())
        self.assertTrue(assignment.local_visual)
        # The clip-local video forces the clip FPS hint to the canonical FPS.
        fps_hints = {1: 30.0, 2: 25.0}
        for slot, hint in assignment.video_fps_hints:
            fps_hints[slot] = hint
        self.assertEqual(fps_hints[1], FPS)
        self.assertEqual(fps_hints[2], 25.0)

        # In the same scene, an untouched shared video at slot 2 keeps its
        # connected soundtrack as a conditioning input.
        assignment = self.resolve(
            local_refs={"videos": [{"slot": 1, "media": {"id": "local-video-1"}}]},
            ref_videos=[object(), object(), None],
            ref_video_audios=[soundtrack_1, soundtrack_2, None],
            fps=FPS,
        )
        self.assertEqual(assignment.video_slots, (1, 2))
        self.assertEqual(assignment.soundtrack_slots, (2,))

    def test_standalone_audio_selection_stays_card_derived(self):
        # The card for clip 2 is "<Audio 2>", so the card-derived plan selects
        # logical slot 2; the resolver only reflects that plan.
        plan_slots = (2,)
        assignment = self.resolve(clip_index=1, standalone_audio_slots=plan_slots)
        self.assertEqual(assignment.audio_slots, (2,))
        self.assertEqual(assignment.local_audio_slots, ())

        assignment = self.resolve(
            clip_index=1,
            standalone_audio_slots=plan_slots,
            local_refs={"audios": [{"slot": 3, "media": {"id": "local-audio-3"}}]},
        )
        self.assertEqual(assignment.audio_slots, (2, 3))
        self.assertEqual(assignment.local_audio_slots, (3,))

        assignment = self.resolve(
            clip_index=1,
            standalone_audio_slots=plan_slots,
            local_refs={"audios": [{"slot": 2, "media": {"id": "local-audio-2"}}]},
        )
        self.assertEqual(assignment.audio_slots, (2,))
        self.assertEqual(assignment.local_audio_slots, (2,))

        # A card without audio tags selects no standalone audio at all.
        self.assertEqual(self.resolve(standalone_audio_slots=()).audio_slots, ())


class AccountingTests(unittest.TestCase):
    """Scenarios 4-5: common accounting, the limit assertion, the preflight."""

    def setUp(self):
        self.seam = load_seam()
        self.SlotAssignment = self.seam["SlotAssignment"]
        self.accounting = self.seam["clip_media_accounting"]
        self.assert_limit = self.seam["assert_clip_media_limit"]
        self.preflight = self.seam["preflight_enabled_media"]
        self.full = self.SlotAssignment(
            picture_slots=tuple(range(1, MAX_PICTURE_REFS + 1)),
            video_slots=(1, 2),
            audio_slots=(1,),
        )
        self.overflow = self.SlotAssignment(
            picture_slots=tuple(range(1, MAX_PICTURE_REFS + 1)),
            video_slots=(1, 2),
            audio_slots=(1, 2),
        )

    def test_common_media_accounting_and_existing_limit_message(self):
        self.assertEqual(
            self.accounting(self.full),
            {"pictures": 9, "videos": 2, "audios": 1, "mixed": 12},
        )
        self.assertEqual(
            self.accounting(self.overflow),
            {"pictures": 9, "videos": 2, "audios": 2, "mixed": 13},
        )

        self.assertIsNone(self.assert_limit(2, self.accounting(self.full), MAX_MIXED_REF_ITEMS))
        with self.assertRaises(ValueError) as caught:
            self.assert_limit(2, self.accounting(self.overflow), MAX_MIXED_REF_ITEMS)
        self.assertEqual(
            str(caught.exception),
            "MiniMax H3 Extender: Clip 3 has 13 mixed references; "
            f"MiniMax H3 supports at most {MAX_MIXED_REF_ITEMS}.",
        )

    def test_preflight_covers_exactly_non_validated_clips(self):
        clips = [
            {"id": "a", "validated": True},
            {"id": "b", "validated": False},
            {"id": "c", "validated": False},
        ]
        # A Validated clip hard-skips before the in-loop check, so its own
        # overflow must not raise here.
        self.assertIsNone(self.preflight(clips, [self.overflow, self.full, self.full], MAX_MIXED_REF_ITEMS))

        clips = [
            {"id": "a", "validated": False},
            {"id": "b", "validated": False},
            {"id": "c", "validated": False},
        ]
        with self.assertRaises(ValueError) as caught:
            self.preflight(clips, [self.overflow, self.full, self.full], MAX_MIXED_REF_ITEMS)
        self.assertEqual(
            str(caught.exception),
            "MiniMax H3 Extender: Clip 1 has 13 mixed references; "
            f"MiniMax H3 supports at most {MAX_MIXED_REF_ITEMS}.",
        )

        # An overflow on clip 4 raises even though clips 1-3 are fine.
        clips = [{"id": name, "validated": False} for name in ("a", "b", "c", "d")]
        with self.assertRaises(ValueError) as caught:
            self.preflight(clips, [self.full, self.full, self.full, self.overflow], MAX_MIXED_REF_ITEMS)
        self.assertEqual(
            str(caught.exception),
            "MiniMax H3 Extender: Clip 4 has 13 mixed references; "
            f"MiniMax H3 supports at most {MAX_MIXED_REF_ITEMS}.",
        )


class AudioPlanTests(unittest.TestCase):
    """Scenario 6: the read-only card-derived plan writes nothing."""

    def setUp(self):
        self.seam = load_seam()

    def test_readonly_audio_plan_matches_pinned_plan_without_writing(self):
        pin_audio_plan = self.seam["pin_audio_plan"]
        readonly_audio_plan = self.seam["readonly_audio_plan"]
        base_plan = [
            ("selected-audio-clip-a", [1], {1: 2.5}),
            ("selected-audio-clip-b", [1], {1: 7.5}),
        ]
        clips = [{"id": "a"}, {"id": "b"}]

        # A manifest that already carries the pins: identical to the pinning core.
        pinned_manifest = {"independent_audio_offsets": {"a": {"1": 2.5}, "b": {"1": 7.5}}}
        pinned_before = copy.deepcopy(pinned_manifest)
        self.assertEqual(
            readonly_audio_plan(base_plan, clips, pinned_manifest),
            pin_audio_plan(base_plan, clips, pinned_before["independent_audio_offsets"]),
        )
        self.assertEqual(pinned_manifest, pinned_before)

        # A manifest without pins: current-timeline offsets are resolved and the
        # third value reports that the renderer's persistence would change.
        unpinned_manifest = {}
        read_out, read_pins, read_changed = readonly_audio_plan(base_plan, clips, unpinned_manifest)
        pin_out, pin_pins, pin_changed = pin_audio_plan(base_plan, clips, None)
        self.assertEqual((read_out, read_pins, read_changed), (pin_out, pin_pins, pin_changed))
        self.assertTrue(read_changed)
        self.assertEqual(read_pins, {"a": {"1": 2.5}, "b": {"1": 7.5}})
        self.assertEqual([entry[2] for entry in read_out], [{1: 2.5}, {1: 7.5}])
        self.assertEqual(unpinned_manifest, {}, "the read-only plan must not mutate the manifest")

        # Nothing reachable from the plan helpers can write a path.
        tree = module_tree()
        for name in ("pin_audio_plan", "readonly_audio_plan"):
            writes = sorted(
                {
                    called_name(call)
                    for call in ast.walk(function_node(tree, name))
                    if isinstance(call, ast.Call)
                }
                & FORBIDDEN_WRITE_CALLS
            )
            self.assertEqual(writes, [], f"{name} must stay read-only: {writes}")


class ProvenanceTests(unittest.TestCase):
    """Scenarios 7-9: the versioned digest, unknown identities, the reuse gate."""

    def setUp(self):
        self.seam = load_seam()
        self.SlotAssignment = self.seam["SlotAssignment"]
        self.provenance = self.seam["clip_render_provenance"]
        self.identity = self.seam["effective_audio_identity"]

    def test_provenance_digest_tracks_conditioning_inputs_and_the_applied_seed(self):
        """Successor of the replaced seed-independence assertion (plan CA02-04).

        The digest **does** cover the sampler seed this execution would apply, so
        a deliberately fresh seed can never be answered by its old render.  The
        input-variant matrix and the version-field assertions of the replaced
        test are preserved unchanged; the seed-independence half it used to pin
        ("Neither the seed nor the proposal identity is an input") is retired by
        the Test Lifecycle Declaration of CA02-04.
        """
        audio_a = audio_value(b"\x00\x00\x00\x00" * 8)
        audio_b = audio_value(b"\x10\x00\x00\x00" * 8)
        soundtrack_a = audio_value(b"\x02\x00\x00\x00" * 8)
        soundtrack_b = audio_value(b"\x20\x00\x00\x00" * 8)
        assignment = self.SlotAssignment(
            picture_slots=(1, 3),
            video_slots=(1,),
            audio_slots=(1, 2),
            local_audio_slots=(2,),
            soundtrack_slots=(1,),
        )

        def digest(**overrides):
            kwargs = dict(
                applied_prompt="A calm sunrise over the harbour.",
                frame_count=120,
                sampler_seed=7,
                assignment=assignment,
                picture_identities={1: "picture-content-1", 3: "picture-content-3"},
                video_identities={1: "shared-video-signature-1"},
                audio_offsets={1: 0.0, 2: 4.0},
                audio_identities={1: self.identity(audio_a), 2: self.identity(audio_a)},
                soundtrack_identities={1: self.identity(soundtrack_a)},
            )
            kwargs.update(overrides)
            return self.provenance(**kwargs)

        base = digest()
        self.assertRegex(base, r"^[0-9a-f]{64}$")
        self.assertEqual(digest(), base, "identical inputs must produce an identical digest")
        # The same sampler seed reproduces the same digest on every call.
        self.assertEqual(digest(sampler_seed=7), base)

        variants = {
            "applied prompt": digest(applied_prompt="A stormy sunrise over the harbour."),
            "frame count": digest(frame_count=121),
            "sampler seed": digest(sampler_seed=8),
            "picture identity": digest(picture_identities={1: "picture-content-2", 3: "picture-content-3"}),
            "video identity": digest(video_identities={1: "shared-video-signature-2"}),
            "audio slot list": digest(
                assignment=self.SlotAssignment(
                    picture_slots=(1, 3),
                    video_slots=(1,),
                    audio_slots=(1,),
                    soundtrack_slots=(1,),
                )
            ),
            "audio pinned offset": digest(audio_offsets={1: 0.0, 2: 4.5}),
            "effective audio content at the same slot and offset": digest(
                audio_identities={1: self.identity(audio_b), 2: self.identity(audio_a)}
            ),
            "effective reference-video soundtrack content": digest(
                soundtrack_identities={1: self.identity(soundtrack_b)}
            ),
        }
        for label, value in variants.items():
            with self.subTest(input=label):
                self.assertNotEqual(value, base)
                self.assertRegex(value, r"^[0-9a-f]{64}$")

        # A seed is an integer identity: anything that cannot be coerced denies
        # reuse exactly like an unknown media identity.
        for unknown in (None, "", "not-a-seed", object()):
            with self.subTest(uncoercible_seed=repr(unknown)):
                self.assertIsNone(digest(sampler_seed=unknown))

        # A suppressed soundtrack (its video slot locally overridden, so it is
        # not in soundtrack_slots) does not participate.
        self.assertEqual(
            digest(soundtrack_identities={1: self.identity(soundtrack_a), 3: self.identity(soundtrack_b)}),
            base,
        )
        # The proposal identity still does not participate: a coverage expansion
        # or a lock cannot invalidate a peer's checkpoint, and the parameter list
        # names the applied sampler seed it now does cover.
        parameters = list(inspect.signature(self.provenance).parameters)
        self.assertEqual(
            parameters,
            [
                "applied_prompt",
                "frame_count",
                "sampler_seed",
                "assignment",
                "picture_identities",
                "video_identities",
                "audio_offsets",
                "audio_identities",
                "soundtrack_identities",
            ],
        )

        # Versioned field names live in one place.
        self.assertEqual(self.seam["PROVENANCE_VERSION"], PROVENANCE_VERSION)
        self.assertEqual(self.seam["ENHANCED_MARKER"], ENHANCED_MARKER)
        self.assertEqual(self.seam["PROVENANCE_KEY"], PROVENANCE_KEY)
        self.assertEqual(self.seam["PROVENANCE_VERSION_KEY"], PROVENANCE_VERSION_KEY)
        self.assertEqual(
            self.seam["provenance_fields"](base),
            {ENHANCED_MARKER: True, PROVENANCE_VERSION_KEY: PROVENANCE_VERSION, PROVENANCE_KEY: base},
        )

    def test_unknown_identity_denies_reuse(self):
        self.assertIsNone(self.identity({"sample_rate": 48000}))
        self.assertIsNone(self.identity("not-an-audio-mapping"))
        self.assertIsNone(self.identity(None))
        self.assertIsNone(
            self.identity(
                {
                    "waveform": FakeWaveform(b"\x00\x00\x00\x00", fail_numpy=True),
                    "sample_rate": 48000,
                }
            )
        )
        self.assertIsNotNone(self.identity(audio_value(b"\x00\x00\x00\x00")))

        assignment = self.SlotAssignment(
            picture_slots=(1,),
            video_slots=(),
            audio_slots=(1,),
            soundtrack_slots=(1,),
        )
        common = dict(
            applied_prompt="A calm sunrise over the harbour.",
            frame_count=FPS,
            sampler_seed=7,
            assignment=assignment,
            picture_identities={1: "picture-content-1"},
            video_identities={},
            audio_offsets={1: 0.0},
        )
        # An uncoercible sampler seed is an unknown identity too.
        self.assertIsNone(
            self.provenance(
                audio_identities={1: "audio-content"},
                soundtrack_identities={1: "soundtrack-content"},
                **{**common, "sampler_seed": "not-a-seed"},
            )
        )
        self.assertIsNone(
            self.provenance(
                audio_identities={1: "audio-content"},
                soundtrack_identities={1: "soundtrack-content"},
                **{**common, "sampler_seed": None},
            )
        )
        self.assertIsNone(
            self.provenance(audio_identities={1: None}, soundtrack_identities={1: "soundtrack-content"}, **common)
        )
        self.assertIsNone(
            self.provenance(audio_identities={1: "audio-content"}, soundtrack_identities={1: None}, **common)
        )
        self.assertIsNone(
            self.provenance(
                picture_identities={1: None},
                audio_identities={1: "audio-content"},
                soundtrack_identities={1: "soundtrack-content"},
                **{key: value for key, value in common.items() if key != "picture_identities"},
            )
        )
        self.assertIsNotNone(
            self.provenance(audio_identities={1: "audio-content"}, soundtrack_identities={1: "soundtrack-content"}, **common)
        )

    def test_reuse_gate_matrix(self):
        decide = self.seam["computed_reuse_decision"]
        matches = self.seam["provenance_matches"]
        current = "current-provenance-digest"
        marked = {
            ENHANCED_MARKER: True,
            PROVENANCE_VERSION_KEY: PROVENANCE_VERSION,
            PROVENANCE_KEY: current,
        }

        # Unmarked (legacy) descriptors.
        self.assertEqual(
            decide({}, current_provenance=current, enhancement_active=False),
            (True, "legacy-unmarked"),
        )
        self.assertEqual(
            decide({"clip_id": "a", "computed": True}, current_provenance=current, enhancement_active=False),
            (True, "legacy-unmarked"),
        )
        self.assertEqual(
            decide({}, current_provenance=current, enhancement_active=True),
            (False, "provenance-missing"),
        )

        # Marked descriptors.
        self.assertEqual(
            decide(marked, current_provenance=current, enhancement_active=True),
            (True, "provenance-match"),
        )
        self.assertEqual(
            decide(marked, current_provenance=current, enhancement_active=False),
            (True, "provenance-match"),
        )
        self.assertEqual(
            decide(marked, current_provenance="a-different-digest", enhancement_active=True),
            (False, "provenance-mismatch"),
        )
        self.assertEqual(
            decide(
                {ENHANCED_MARKER: True, PROVENANCE_VERSION_KEY: 0, PROVENANCE_KEY: current},
                current_provenance=current,
                enhancement_active=True,
            ),
            (False, "provenance-missing"),
        )
        self.assertEqual(
            decide({ENHANCED_MARKER: True, PROVENANCE_VERSION_KEY: PROVENANCE_VERSION}, current_provenance=current, enhancement_active=True),
            (False, "provenance-missing"),
        )
        self.assertEqual(
            decide({**marked, PROVENANCE_KEY: ""}, current_provenance=current, enhancement_active=True),
            (False, "provenance-missing"),
        )
        self.assertEqual(
            decide(marked, current_provenance=None, enhancement_active=True),
            (False, "provenance-unknown"),
        )
        self.assertEqual(
            decide(marked, current_provenance="", enhancement_active=True),
            (False, "provenance-unknown"),
        )

        # An explicit bulk-seed request refuses a legacy checkpoint that records
        # no provenance; Off keeps the same checkpoint's hard-reuse untouched.
        self.assertEqual(
            decide(
                {},
                current_provenance=current,
                enhancement_active=False,
                bulk_randomize=True,
            ),
            (False, "legacy-unmarked"),
        )
        self.assertEqual(
            decide(
                {"clip_id": "a", "computed": True},
                current_provenance=current,
                enhancement_active=False,
                bulk_randomize=True,
            ),
            (False, "legacy-unmarked"),
        )
        self.assertEqual(
            decide(
                {},
                current_provenance=current,
                enhancement_active=False,
                bulk_randomize=False,
            ),
            (True, "legacy-unmarked"),
        )
        # The bulk request does not defeat a checkpoint that does vouch for the
        # seed this execution would apply; only the seed mismatch does.
        self.assertEqual(
            decide(
                marked,
                current_provenance=current,
                enhancement_active=True,
                bulk_randomize=True,
            ),
            (True, "provenance-match"),
        )
        # A version-1 record is never trusted: it reads as missing provenance.
        self.assertEqual(
            decide(
                {
                    ENHANCED_MARKER: True,
                    PROVENANCE_VERSION_KEY: PROVENANCE_VERSION - 1,
                    PROVENANCE_KEY: current,
                },
                current_provenance=current,
                enhancement_active=True,
            ),
            (False, "provenance-missing"),
        )

        # The primitive the gate builds on.
        self.assertTrue(matches(marked, current))
        self.assertFalse(matches(marked, "a-different-digest"))
        self.assertFalse(matches(marked, None))
        self.assertFalse(matches({"render_provenance": current}, current))
        self.assertFalse(matches({ENHANCED_MARKER: True, PROVENANCE_VERSION_KEY: 0, PROVENANCE_KEY: current}, current))


class SharedVideoSignatureTests(unittest.TestCase):
    """Scenario 11: the named structural + sampled-frame video signature."""

    def setUp(self):
        self.seam = load_seam()
        self.signature = self.seam["shared_video_signature"]
        self.frames = [bytes([index * 4 + offset for offset in range(4)]) for index in range(5)]

    def test_shared_video_signature(self):
        base = self.signature(FakeVideo(self.frames, shape=(5, 2, 2, 1)))
        self.assertRegex(base, r"^[0-9a-f]{64}$")
        self.assertEqual(self.signature(FakeVideo(self.frames, shape=(5, 2, 2, 1))), base)

        # With five frames the sampled middle index is unambiguous (0, 2, 4).
        for index in (0, 2, 4):
            with self.subTest(sampled_frame=index):
                changed = list(self.frames)
                changed[index] = bytes([200 + index] * 4)
                self.assertNotEqual(self.signature(FakeVideo(changed, shape=(5, 2, 2, 1))), base)

        self.assertNotEqual(
            self.signature(FakeVideo(self.frames + [b"\x99\x99\x99\x99"], shape=(6, 2, 2, 1))), base
        )
        self.assertNotEqual(self.signature(FakeVideo(self.frames, shape=(5, 2, 3, 1))), base)
        self.assertNotEqual(self.signature(FakeVideo(self.frames, shape=(5, 2, 2, 2))), base)
        self.assertNotEqual(
            self.signature(FakeVideo(self.frames, shape=(5, 2, 2, 1), dtype="bfloat16")), base
        )

        # Unreadable frames are refused, never assumed equal.
        self.assertIsNone(self.signature(object()))
        self.assertIsNone(self.signature(FakeVideo([], shape=(0, 2, 2, 1))))
        self.assertIsNone(self.signature(FakeVideo(self.frames, shape=(5, 2, 2, 1), fail_numpy=True)))

        # An unavailable video signature makes the per-clip provenance unknown too.
        assignment = self.seam["SlotAssignment"](picture_slots=(), video_slots=(1,), audio_slots=())
        common = dict(
            applied_prompt="A calm sunrise over the harbour.",
            frame_count=5,
            sampler_seed=7,
            assignment=assignment,
            picture_identities={},
            audio_offsets={},
            audio_identities={},
            soundtrack_identities={},
        )
        self.assertIsNone(
            self.seam["clip_render_provenance"](
                video_identities={1: self.signature(FakeVideo(self.frames, fail_numpy=True))}, **common
            )
        )
        self.assertIsNotNone(
            self.seam["clip_render_provenance"](video_identities={1: base}, **common)
        )


class LegacyAudioPlanParityTests(unittest.TestCase):
    """Scenario 10: the F23 oracle for the rewritten audio-plan wrapper."""

    def setUp(self):
        self.extender = self._install_fake_host()
        self.module = self._load_real_module()

    def _install_fake_host(self):
        package = types.ModuleType(PKG)
        package.__path__ = []
        extender = types.ModuleType(PKG + ".extender")
        extender.FPS = FPS
        extender.MAX_MIXED_REF_ITEMS = MAX_MIXED_REF_ITEMS
        extender.MAX_STANDALONE_AUDIO_REFS = MAX_STANDALONE_AUDIO_REFS
        extender.MAX_VIDEO_REFS = MAX_VIDEO_REFS
        extender.audio_plan = []
        extender.build_calls = []

        def _build_standalone_audio_clip_plan(clips, ref_audios):
            extender.build_calls.append((list(clips), list(ref_audios or [])))
            return extender.audio_plan

        extender._build_standalone_audio_clip_plan = _build_standalone_audio_clip_plan
        package.extender = extender
        sys.modules[PKG] = package
        sys.modules[PKG + ".extender"] = extender
        self.addCleanup(sys.modules.pop, PKG, None)
        self.addCleanup(sys.modules.pop, PKG + ".extender", None)
        return extender

    def _load_real_module(self):
        spec = importlib.util.spec_from_file_location(
            PKG + ".ref2va_independent", ROOT / "ref2va_independent.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        self.addCleanup(sys.modules.pop, spec.name, None)
        spec.loader.exec_module(module)
        return module

    def test_legacy_parity_of_rewritten_audio_plan(self):
        wrapper = getattr(self.module, "_stable_standalone_audio_clip_plan", None)
        self.assertTrue(callable(wrapper), "the audio-plan wrapper is missing")
        self.assertTrue(
            callable(getattr(self.module, "pin_audio_plan", None)),
            "the wrapper must be rewritten on top of pin_audio_plan()",
        )

        cases = [
            {
                "label": "A: no pins",
                "manifest": {},
                "clips": [{"id": "a"}],
                "base_plan": [("selected-audio-a", [1], {1: 2.5})],
                "pins": {"a": {"1": 2.5}},
                "offsets": {1: 2.5},
                "changed": True,
            },
            {
                "label": "B: already pinned",
                "manifest": {"independent_audio_offsets": {"a": {"1": 2.5}}},
                "clips": [{"id": "a"}],
                "base_plan": [("selected-audio-a", [1], {1: 2.5})],
                "pins": {"a": {"1": 2.5}},
                "offsets": {1: 2.5},
                "changed": False,
            },
            {
                "label": "C: existing pin wins over a changed base offset",
                "manifest": {"independent_audio_offsets": {"a": {"1": 9.0}}},
                "clips": [{"id": "a"}],
                "base_plan": [("selected-audio-a", [1], {1: 2.5})],
                "pins": {"a": {"1": 9.0}},
                "offsets": {1: 9.0},
                "changed": False,
            },
            {
                "label": "D: stale slot pin is trimmed",
                "manifest": {"independent_audio_offsets": {"a": {"1": 1.0, "2": 5.0}}},
                "clips": [{"id": "a"}],
                "base_plan": [("selected-audio-a", [1], {1: 2.5})],
                "pins": {"a": {"1": 1.0}},
                "offsets": {1: 1.0},
                "changed": True,
            },
            {
                "label": "E: pin for a removed clip is dropped",
                "manifest": {"independent_audio_offsets": {"gone": {"1": 3.0}, "a": {"1": 2.5}}},
                "clips": [{"id": "a"}],
                "base_plan": [("selected-audio-a", [1], {1: 2.5})],
                "pins": {"a": {"1": 2.5}},
                "offsets": {1: 2.5},
                "changed": True,
            },
            {
                "label": "F: non-digit slot key is discarded",
                "manifest": {"independent_audio_offsets": {"a": {"x": 1.0, "1": 2.5}}},
                "clips": [{"id": "a"}],
                "base_plan": [("selected-audio-a", [1], {1: 2.5})],
                "pins": {"a": {"1": 2.5}},
                "offsets": {1: 2.5},
                "changed": True,
            },
        ]

        for case in cases:
            with self.subTest(case=case["label"]):
                manifest = copy.deepcopy(case["manifest"])
                manifest_before = copy.deepcopy(manifest)
                self.extender.audio_plan = case["base_plan"]

                out, pins, changed = wrapper(case["clips"], [None], manifest)

                # Literal expectation table (values are not derived from the
                # implementation).
                self.assertEqual(pins, case["pins"])
                self.assertEqual([entry[2] for entry in out], [case["offsets"]])
                self.assertEqual([list(entry[1]) for entry in out], [[1]])
                self.assertIs(changed, case["changed"])
                self.assertEqual(len(out), len(case["base_plan"]))
                for entry in out:
                    self.assertEqual(len(entry), 3)
                self.assertEqual(manifest, manifest_before, "the plan must not write the manifest")

                # Two-way comparison against the pre-rewrite rule.
                expected = reference_audio_plan(
                    case["base_plan"],
                    case["clips"],
                    case["manifest"].get("independent_audio_offsets"),
                )
                self.assertEqual(expected, (out, pins, changed))
                self.assertEqual((out, pins, changed), expected)
                self.assertEqual(
                    [(clip_id, list(slot_map)) for clip_id, slot_map in expected[1].items()],
                    [(clip_id, list(slot_map)) for clip_id, slot_map in pins.items()],
                    "pin insertion order must match the pre-rewrite rule",
                )

        # run()'s persistence condition at ref2va_independent.py:788-792 is a
        # no-op for the rows whose pins already equal the manifest.
        for label in ("B: already pinned", "C: existing pin wins over a changed base offset"):
            case = next(item for item in cases if item["label"] == label)
            with self.subTest(persistence=label):
                manifest = copy.deepcopy(case["manifest"])
                self.extender.audio_plan = case["base_plan"]
                _out, pins, changed = wrapper(case["clips"], [None], manifest)
                self.assertFalse(changed)
                self.assertEqual(manifest["independent_audio_offsets"], pins)
                self.assertFalse(
                    changed or manifest.get("independent_audio_offsets") != pins,
                    "the renderer's persistence condition must be False for this row",
                )

        # The wrapper itself must not write: persistence stays in run().
        tree = module_tree()
        writes = sorted(
            {
                called_name(call)
                for call in ast.walk(function_node(tree, "_stable_standalone_audio_clip_plan"))
                if isinstance(call, ast.Call)
            }
            & FORBIDDEN_WRITE_CALLS
        )
        self.assertEqual(writes, [], f"the wrapper must not write: {writes}")


# ---------------------------------------------------------------------------
# run()-level render seam (plan step CA01-04)
# ---------------------------------------------------------------------------
#
# The real ``run()`` is loaded as ``<pkg>.ref2va_independent`` under the fake
# host package above plus a fake ``<pkg>.motion_context_disk``; the cache/store
# surface (``sync_manifest``, ``cache_full_batch_plan``, ``drop_cached_ids``,
# ``set_validation``, ``store_segment``) is replaced on the loaded module by an
# in-memory store, so no file is created and no torch/ComfyUI import happens.
# The pure host helpers ``run()`` calls are AST-extracted from ``extender.py``
# exactly like the seam helpers above, so the card-derived standalone-audio
# plan, the local-ref normalizer and the frame math are the real ones.

RESOLVED_WIDTH = 640
RESOLVED_HEIGHT = 368

HOST_HELPERS = (
    "_normalize_local_refs",
    "_normalize_ref_descriptors",
    "_normalize_ref_descriptor",
    "_normalize_media_descriptor",
    "_ref_id_is_safe",
    "_build_standalone_audio_clip_plan",
    "_select_standalone_audio_refs_for_prompt",
    "_duration_to_frames",
    "_align_frame_count",
    "_refs_signature",
    "_reference_count",
    "_remap_numbered_tags",
)

# The tag patterns ``_remap_numbered_tags`` compiles at module level; the
# encoder-boundary oracle drives the real remap, so they must be extracted too.
HOST_PATTERN_CONSTANTS = ("_PICTURE_TAG_RE", "_VIDEO_TAG_RE", "_AUDIO_TAG_RE")


def content_id(label):
    """A 64-hex content id, the only form ``_ref_id_is_safe`` accepts."""
    return hashlib.sha256(str(label).encode("utf-8")).hexdigest()


def method_node(tree, class_name, name):
    """The ``ast.FunctionDef`` of one method declared on one host class."""
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == name:
                    return item
    raise AssertionError(f"extender.py does not define {class_name}.{name}()")


def host_namespace():
    """AST-extract the pure host helpers ``run()`` calls (no torch import)."""
    import math
    import re

    tree = ast.parse((ROOT / "extender.py").read_text(encoding="utf-8"))
    wanted = set(HOST_HELPERS)
    nodes = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in wanted
    ]
    nodes += [
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id in HOST_PATTERN_CONSTANTS
            for target in node.targets
        )
    ]
    namespace = {
        "math": math,
        "re": re,
        "hashlib": hashlib,
        "json": json,
        "FPS": FPS,
        "MAX_IMAGE_REFS": MAX_PICTURE_REFS,
        "MAX_VIDEO_REFS": MAX_VIDEO_REFS,
        "MAX_STANDALONE_AUDIO_REFS": MAX_STANDALONE_AUDIO_REFS,
        "LOCAL_REFS_VERSION": 1,
        "REFS_JSON_VERSION": 2,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "extender.py", "exec"), namespace)
    missing = sorted(name for name in wanted if name not in namespace)
    if missing:
        raise KeyError(f"extender.py does not define the pure host helper(s): {missing}")
    return namespace


class _Recorder:
    """``_LOG`` stand-in recording the renderer's info/warning calls."""

    def __init__(self):
        self.infos = []
        self.warnings = []

    def info(self, message, *args):
        self.infos.append((message, args))

    def warning(self, message, *args):
        self.warnings.append((message, args))

    def warning_texts(self):
        return [message % args if args else message for message, args in self.warnings]


def picture(label):
    return {"id": content_id(label)}


def shared_refs(*labels):
    values = [picture(label) if label else None for label in labels]
    values += [None] * (MAX_PICTURE_REFS - len(values))
    return values


def make_clip(clip_id, prompt="", *, duration=1.0, seed=7, validated=False, local_refs=None):
    cfg = {
        "id": clip_id,
        "prompt": prompt,
        "duration": float(duration),
        "seed": int(seed),
        "validated": bool(validated),
    }
    if local_refs is not None:
        cfg["local_refs"] = copy.deepcopy(local_refs)
    return cfg


def local_media(label, kind):
    return {"id": content_id(label), "kind": kind, "original_name": f"{label}.{kind}"}


def clip_local_audio(label):
    return {"audios": [{"slot": 1, "media": local_media(label, "audio")}]}


def clip_local_picture(label, slot=3):
    return {"images": [{"slot": slot, "ref": picture(label)}]}


class RenderSeamHarness:
    """Fake host package, fake disk module and an in-memory Ref2VA cache.

    ``_write_json_atomic`` updates the in-memory manifest that
    ``_load_manifest_from_paths`` hands back, so a single-clip drop followed by
    a reload behaves exactly like the on-disk flow while nothing is written.
    """

    def __init__(self, manifest=None):
        self.owner = "ca01-render-owner"
        self.data_path = Path("ca01-mem-cache")
        self.manifest_path = Path("ca01-mem-cache") / "manifest.json"
        self.manifest = copy.deepcopy(manifest if manifest is not None else {"segments": []})
        self.log = _Recorder()
        self.progress = []
        self.sampled = []
        self.conditioning = []
        self.shared_refs_calls = []
        self.standalone_audio_calls = []
        self.state_clips = []
        self.dropped = []
        self.cache_plan_calls = []
        self.stored = []
        self.ref_pack_imports = []
        self.prompt_pack_imports = []
        self.cleanups = []
        self.local_video_loads = []
        self.local_audio_loads = []
        self.missing_media_ids = set()
        self.local_audio_values = {}
        self.resolver_calls = []
        self.identity_calls = []
        self.provenance_calls = []
        self.provenance_kwargs = []
        self.decision_calls = []
        self.decision_results = []
        # Scripted ``full_batch_interrupt_requested`` answers (one per poll);
        # an empty script keeps the pre-existing "never interrupted" behaviour.
        self.interrupt_script = []
        self.real_provenance = None
        self.host = host_namespace()

        self.package = types.ModuleType(PKG)
        self.package.__path__ = []
        self.extender = types.ModuleType(PKG + ".extender")
        self.disk = types.ModuleType(PKG + ".motion_context_disk")
        self._install_extender()
        self._install_disk()
        sys.modules[PKG] = self.package
        sys.modules[PKG + ".extender"] = self.extender
        sys.modules[PKG + ".motion_context_disk"] = self.disk
        self.module = None

    # -- lifecycle ---------------------------------------------------------
    def load(self):
        spec = importlib.util.spec_from_file_location(
            PKG + ".ref2va_independent", ROOT / "ref2va_independent.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        module.sync_manifest = self.sync_manifest
        module.cache_full_batch_plan = self.cache_full_batch_plan
        module.drop_cached_ids = self.drop_cached_ids
        module.set_validation = self.set_validation
        module.store_segment = self.store_segment
        self.module = module
        self.trace()
        return module

    def cleanup(self):
        for name in (
            PKG + ".ref2va_independent",
            PKG + ".motion_context_disk",
            PKG + ".extender",
            PKG,
        ):
            sys.modules.pop(name, None)

    def reset(self):
        for name in (
            "progress", "sampled", "conditioning", "shared_refs_calls",
            "standalone_audio_calls", "state_clips", "dropped", "cache_plan_calls",
            "stored", "ref_pack_imports", "prompt_pack_imports", "cleanups",
            "local_video_loads", "local_audio_loads", "resolver_calls",
            "identity_calls", "provenance_calls", "provenance_kwargs",
            "decision_calls", "decision_results", "interrupt_script",
        ):
            getattr(self, name).clear()
        self.log.infos.clear()
        self.log.warnings.clear()

    def trace(self):
        """Record the seam-resolution calls ``run()`` makes (no behaviour change)."""
        module = self.module
        original_resolve = module.resolve_clip_slot_assignment
        original_identity = module.effective_audio_identity
        original_provenance = module.clip_render_provenance
        original_decision = module.computed_reuse_decision

        def resolve(**kwargs):
            self.resolver_calls.append(int(kwargs.get("clip_index", -1)))
            return original_resolve(**kwargs)

        def identity(value):
            self.identity_calls.append(value)
            return original_identity(value)

        def provenance(**kwargs):
            self.provenance_calls.append(kwargs.get("applied_prompt"))
            self.provenance_kwargs.append(dict(kwargs))
            return original_provenance(**kwargs)

        def decision(descriptor, **kwargs):
            self.decision_calls.append(kwargs.get("current_provenance"))
            result = original_decision(descriptor, **kwargs)
            self.decision_results.append(result)
            return result

        self.real_provenance = original_provenance
        module.resolve_clip_slot_assignment = resolve
        module.effective_audio_identity = identity
        module.clip_render_provenance = provenance
        module.computed_reuse_decision = decision

    # -- fake host adapter -------------------------------------------------
    def _install_extender(self):
        e = self.extender
        e.FPS = FPS
        e.MAX_MIXED_REF_ITEMS = MAX_MIXED_REF_ITEMS
        e.MAX_STANDALONE_AUDIO_REFS = MAX_STANDALONE_AUDIO_REFS
        e.MAX_VIDEO_REFS = MAX_VIDEO_REFS
        e.BUILD = "test"
        e._LOG = self.log
        for name in HOST_HELPERS:
            setattr(e, name, self.host[name])

        e._parse_refs_json = lambda raw: self.host["_normalize_ref_descriptors"](
            (raw if isinstance(raw, dict) else {}).get("refs") or []
        )
        e._normalize_external_ref_pack = (
            lambda value: value if isinstance(value, dict) else None
        )
        e._local_picture_slot_reservations = lambda clips: []
        e._sync_refs_from_ref_pack = (
            lambda refs, pack, reserved=None: (list(refs), [], [])
        )
        e._refs_json = lambda refs: json.dumps({"refs": refs})
        e._resolve_sample_sigmas = lambda sigmas, denoise: [1.0, 0.0]
        e._prepare_continue_source_random_access = (
            lambda data_path, manifest_path, manifest, clips,
            continue_existing_video=None, continue_video_resize=None,
            sequence_mode=None, owner=None: (manifest, None, None, None, False)
        )
        e._resolve_generation_resolution = (
            lambda resolution_mode, megapixels, width, height, refs: {
                "width": RESOLVED_WIDTH, "height": RESOLVED_HEIGHT, "mode": "manual",
            }
        )
        e._resolution_from_manifest = (
            lambda manifest: {"width": RESOLVED_WIDTH, "height": RESOLVED_HEIGHT}
        )
        e.target_dimensions = lambda width, height, scale: (width, height)
        e._refine_settings_payload = (
            lambda enabled, scale, steps, denoise, sigmas=None: {"enabled": bool(enabled)}
        )
        e._refine_settings_changed = lambda manifest, payload: False
        e._state_json = self._state_json
        e._pin_full_batch_export_profile = (
            lambda manifest_path, manifest, run_mode, requested: (manifest, requested)
        )
        e._begin_batch_checkpoint = (
            lambda manifest_path, manifest, run_mode: (manifest, None)
        )
        e._finish_batch_checkpoint = lambda manifest_path, manifest: manifest
        e._interrupt_batch_checkpoint = (
            lambda manifest_path, manifest, after, total: manifest
        )
        e._send_extender_progress = self._progress
        e._send_extender_ref_pack_import = self._ref_pack_import
        e._send_extender_prompt_pack_import = (
            lambda owner, payload, count, source: self.prompt_pack_imports.append(count)
        )
        e._cleanup_full_batch_aimdo_between_clips = (
            lambda label, index: self.cleanups.append(index)
        )
        e._normalize_color_adjustment = lambda value: {}
        e._load_local_video_media = self._load_local_video_media
        e._load_local_audio_media = self._load_local_audio_media
        e._prepare_shared_refs = self._prepare_shared_refs
        e._prepare_standalone_audio_refs = self._prepare_standalone_audio_refs
        e._apply_per_clip_loras = (
            lambda owner, model, clip, loras, index: (f"model-{index}", f"clip-{index}")
        )
        e._make_ref2va_conditioning = self._conditioning
        e._sample_h3 = self._sample
        e._refine_ref2va_sample = self._refine
        e.MiniMaxH3MotionContextRAM = object

    def _install_disk(self):
        d = self.disk
        d._load_manifest_from_paths = (
            lambda data_path, manifest_path: copy.deepcopy(self.manifest)
        )
        d._write_json_atomic = self._write_json_atomic
        d.clear_full_batch_interrupt = lambda owner, mode="ref2va": None
        d.full_batch_interrupt_requested = self._interrupt_requested
        d._cache_size_mb = lambda data_path, manifest_path: 0.0

    def _interrupt_requested(self, owner, mode="ref2va", consume=False):
        """Answer from ``interrupt_script`` so a resume can be exercised."""
        if not self.interrupt_script:
            return False
        return bool(self.interrupt_script.pop(0))

    # -- recordings --------------------------------------------------------
    def _state_json(self, clips, prompt_pack_signature="", generation_mode=None,
                    motion_context=None, continue_existing_video=None,
                    continue_video_resize=None):
        self.state_clips.append(copy.deepcopy(clips))
        return json.dumps({"clips": copy.deepcopy(clips)})

    def _progress(self, owner, index, total, phase, text):
        self.progress.append({"index": index, "phase": phase, "text": text})

    def _ref_pack_import(self, owner, refs_json, imported, count, source, skipped_slots=None):
        self.ref_pack_imports.append(
            {"imported": list(imported), "skipped": list(skipped_slots or [])}
        )

    def _load_local_video_media(self, desc, frame_count, cache=None):
        media_id = str((desc or {}).get("id") or "")
        self.local_video_loads.append(media_id)
        if media_id in self.missing_media_ids:
            raise FileNotFoundError(
                f"MiniMax H3 Extender: local video '{media_id}' is missing."
            )
        value = FakeVideo([f"{media_id}:{index}".encode() for index in range(2)])
        if isinstance(cache, dict):
            cache[("video", media_id, frame_count)] = value
        return value

    def _load_local_audio_media(self, desc, cache=None):
        media_id = str((desc or {}).get("id") or "")
        self.local_audio_loads.append(media_id)
        if media_id in self.missing_media_ids:
            raise FileNotFoundError(
                f"MiniMax H3 Extender: local audio '{media_id}' is missing."
            )
        value = self.local_audio_values.get(media_id)
        if value is None:
            value = audio_value(hashlib.sha256(media_id.encode()).digest() * 4)
            self.local_audio_values[media_id] = value
        if isinstance(cache, dict):
            cache[("audio", media_id)] = value
        return value

    def _prepare_shared_refs(self, vae, audio_vae, width, height, ref_image_size, refs,
                             ref_videos=None, ref_video_fps=None, ref_video_audios=None,
                             standalone_audio_count=0, frame_count=None,
                             cached_image_blocks=None, cached_video_blocks=None):
        picture_slots = [
            index for index, value in enumerate(refs or [], start=1) if value is not None
        ]
        video_slots = [
            index
            for index, value in enumerate(ref_videos or [], start=1)
            if value is not None
        ]
        self.shared_refs_calls.append({
            "refs": list(refs or []),
            "ref_videos": list(ref_videos or []),
            "ref_video_fps": list(ref_video_fps or []),
            "ref_video_audios": list(ref_video_audios or []),
            "picture_slots": picture_slots,
            "video_slots": video_slots,
            "frame_count": frame_count,
            "standalone_audio_count": standalone_audio_count,
        })
        items = [{"type": "image", "slot": slot} for slot in picture_slots]
        items += [{"type": "video", "slot": slot} for slot in video_slots]
        return items, list(range(len(items))), picture_slots, video_slots

    def _prepare_standalone_audio_refs(self, audio_vae, ref_audios, clip_start_seconds,
                                       clip_duration_seconds, cache=None,
                                       full_audio_slots=None):
        slots = [
            index
            for index, value in enumerate(ref_audios or [], start=1)
            if value is not None
        ]
        self.standalone_audio_calls.append({
            "audios": list(ref_audios or []),
            "slots": slots,
            "offsets": copy.deepcopy(clip_start_seconds),
            "duration": clip_duration_seconds,
            "full_audio_slots": sorted(int(slot) for slot in (full_audio_slots or ())),
        })
        items = [{"type": "audio", "slot": slot} for slot in slots]
        return items, list(range(len(items))), slots

    def _conditioning(self, clip_text_encoder, vae, prompt, width, height, frame_count,
                      ref_items, ref_blocks, picture_slots, video_slots,
                      active_audio_slots=None, audio_native_offset=0):
        self.conditioning.append({
            "prompt": prompt,
            "picture_slots": list(picture_slots or []),
            "video_slots": list(video_slots or []),
            "active_audio_slots": list(active_audio_slots or []),
            "audio_native_offset": int(audio_native_offset),
            "frame_count": frame_count,
        })
        return (["positive"], ["latent"])

    def _sample(self, clip_model, positive, latent, seed, sampler_name, scheduler,
                steps, denoise, sigmas=None):
        index = len(self.sampled)
        self.sampled.append({"index": index, "seed": seed, "sampler": sampler_name})
        return {"sample": index}

    def _refine(self, **kwargs):
        raise AssertionError("refine must not run in these tests")

    # -- in-memory cache/store surface ------------------------------------
    def _write_json_atomic(self, path, payload):
        self.manifest = copy.deepcopy(payload)

    def sync_manifest(self, owner_id, fps, clip_ids):
        return self.data_path, self.manifest_path, copy.deepcopy(self.manifest)

    def cache_full_batch_plan(self, owner_id, fps, clip_ids, clip_id, vae, *,
                              audio_vae=None, export_profile=None,
                              color_adjustment=None):
        self.cache_plan_calls.append(str(clip_id))
        return copy.deepcopy(self.manifest), {"video_cached": True}

    def drop_cached_ids(self, owner_id, fps, clip_ids, drop_ids, preserve_preview=False):
        drops = [str(value) for value in (drop_ids or []) if str(value)]
        self.dropped.append(drops)
        drop_set = set(drops)
        segments = [
            dict(item)
            for item in self.manifest.get("segments", [])
            if str(item.get("clip_id") or "") not in drop_set
        ]
        self.manifest = dict(self.manifest)
        self.manifest["segments"] = segments
        return self.data_path, self.manifest_path, copy.deepcopy(self.manifest)

    def set_validation(self, owner_id, fps, clip_ids, validation_by_id,
                       run_mode="full_batch"):
        segments = [dict(item) for item in self.manifest.get("segments", [])]
        for item in segments:
            wanted = bool(validation_by_id.get(str(item.get("clip_id") or ""), False))
            item["validated"] = wanted
            if wanted:
                item.pop("computed", None)
        self.manifest = dict(self.manifest)
        self.manifest["segments"] = segments
        return (
            {"status": "Ref2VA independent cache synchronized"},
            copy.deepcopy(self.manifest),
        )

    def store_segment(self, owner_id, fps, clip_ids, clip_index, clip_id, samples,
                      **kwargs):
        self.stored.append({
            "clip_id": str(clip_id),
            "index": int(clip_index),
            "samples": samples,
            "kwargs": dict(kwargs),
        })
        segments = [
            dict(item)
            for item in self.manifest.get("segments", [])
            if str(item.get("clip_id") or "") != str(clip_id)
        ]
        descriptor = {"clip_id": str(clip_id), "index": int(clip_index), "frames": 5}
        if kwargs.get("generation_seed") is not None:
            descriptor["generation_seed"] = int(kwargs["generation_seed"])
        if kwargs.get("validated"):
            descriptor["validated"] = True
        if kwargs.get("computed"):
            descriptor["computed"] = True
        provenance = kwargs.get("render_provenance")
        if isinstance(provenance, str) and provenance:
            descriptor.update(self.module.provenance_fields(provenance))
        segments.append(descriptor)
        segments.sort(key=lambda item: int(item.get("index", 0)))
        self.manifest = dict(self.manifest)
        self.manifest["segments"] = segments
        status = f"Ref2VA independent clip {int(clip_index) + 1} candidate cached"
        return (
            {"status": status},
            {"pos": int(clip_index)},
            copy.deepcopy(self.manifest),
            status,
            0.0,
        )

    # -- driver ------------------------------------------------------------
    def run(self, *, clips, applied_prompts=None, enhancement_active=False,
            resolved_refs=None, kwargs=None, refs_json=None, run_mode="full_batch",
            ref_pack=None, bulk_randomize_seeds=False):
        return self.module.run(
            None,
            owner=self.owner,
            clips=clips,
            active_prompt_pack_signature="",
            prompt_pack_imported=False,
            external_prompt_pack=None,
            model="model",
            clip="clip",
            vae="vae",
            audio_vae="audio-vae",
            run_mode=run_mode,
            width=RESOLVED_WIDTH,
            height=RESOLVED_HEIGHT,
            ref_image_size="match",
            steps=4,
            sampler_name="euler",
            scheduler="simple",
            denoise=1.0,
            resolution_mode="manual",
            megapixels=1.0,
            refs_json=refs_json,
            ref_pack=ref_pack,
            export_profile=None,
            kwargs=dict(kwargs or {}),
            context_length=0,
            audio_context_length=0,
            applied_prompts=applied_prompts,
            enhancement_active=enhancement_active,
            resolved_refs=resolved_refs,
            bulk_randomize_seeds=bulk_randomize_seeds,
        )


def checkpoint(clip_id, *, index=0, provenance=None, version=None, extra=None, seed=7):
    descriptor = {
        "clip_id": str(clip_id),
        "index": int(index),
        "computed": True,
        "validated": False,
        "generation_seed": int(seed),
        "frames": 24,
    }
    if provenance is not None:
        descriptor[ENHANCED_MARKER] = True
        descriptor[PROVENANCE_VERSION_KEY] = (
            PROVENANCE_VERSION if version is None else version
        )
        descriptor[PROVENANCE_KEY] = provenance
    if extra:
        descriptor.update(extra)
    return descriptor


def validated_checkpoint(clip_id, *, index=0, provenance=None):
    descriptor = checkpoint(clip_id, index=index, provenance=provenance)
    descriptor["validated"] = True
    descriptor.pop("computed", None)
    return descriptor


class RunSeamTests(unittest.TestCase):
    """Scenarios 1-19: the enabled/Off render seam inside run()."""

    def setUp(self):
        self.harness = RenderSeamHarness()
        self.addCleanup(self.harness.cleanup)
        self.module = self.harness.load()

    # -- helpers -----------------------------------------------------------
    def _status(self, result):
        return result["ui"]["h3_extender_state"][0]["status"]

    def _segments(self):
        return {
            str(item.get("clip_id")): item
            for item in self.harness.manifest.get("segments", [])
        }

    def _run(self, **kwargs):
        self.harness.reset()
        return self.harness.run(**kwargs)

    def _warnings(self):
        return self.harness.log.warning_texts()

    def _bootstrap(self, **kwargs):
        """Render from an empty cache and return the in-memory checkpoint state."""
        self.harness.manifest = {"segments": []}
        self._run(**kwargs)
        state = copy.deepcopy(self.harness.manifest)
        self.assertTrue(state.get("segments"), "the bootstrap run stored no checkpoint")
        return state

    def with_validated(self, clips, *clip_ids):
        """Mark the named clips Validated after their checkpoints exist."""
        updated = copy.deepcopy(clips)
        for clip in updated:
            clip["validated"] = clip["id"] in clip_ids
        return updated

    # -- scenario 1 --------------------------------------------------------
    def test_applied_prompt_conditions_while_card_text_is_exported(self):
        clips = [make_clip("a", "CARD A"), make_clip("b", "CARD B")]
        result = self._run(
            clips=clips,
            applied_prompts={"b": "GEN B"},
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            ref_pack={"count": 2, "source": "test-pack"},
        )

        self.assertEqual(
            [call["prompt"] for call in self.harness.conditioning], ["CARD A", "GEN B"]
        )
        # The exported card text is still the user's, never the applied prompt.
        self.assertEqual(
            [item["prompt"] for item in self.harness.state_clips[-1]],
            ["CARD A", "CARD B"],
        )
        self.assertEqual([item["clip_id"] for item in self.harness.stored], ["a", "b"])
        # resolved_refs skips the Ref Pack import path but must still bind the
        # bookkeeping names the status text reads (F24).
        self.assertEqual(self.harness.ref_pack_imports, [])
        self.assertIn("ref pack 2 linked", self._status(result))

    # -- scenario 2 --------------------------------------------------------
    def test_enabled_mode_rerenders_a_legacy_unmarked_checkpoint(self):
        self.harness.manifest = {
            "segments": [checkpoint("a")],
        }
        result = self._run(
            clips=[make_clip("a", "CARD A"), make_clip("b", "CARD B")],
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )

        self.assertEqual(self.harness.dropped, [["a"]])
        self.assertEqual(
            [item["clip_id"] for item in self.harness.stored], ["a", "b"]
        )
        stored = {item["clip_id"]: item["kwargs"] for item in self.harness.stored}
        self.assertRegex(str(stored["a"]["render_provenance"]), r"^[0-9a-f]{64}$")
        self.assertIn(
            "Clip 1: checkpoint re-rendered from the current prompt and references",
            self._status(result),
        )

    # -- scenario 3 --------------------------------------------------------
    def test_enabled_mode_reuses_a_matching_marked_checkpoint(self):
        state = self._bootstrap(
            clips=[make_clip("a", "CARD A"), make_clip("b", "CARD B")],
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )
        for descriptor in state["segments"]:
            self.assertTrue(descriptor[ENHANCED_MARKER])
        self.harness.manifest = state

        result = self._run(
            clips=[make_clip("a", "CARD A"), make_clip("b", "CARD B")],
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )

        self.assertEqual(self.harness.sampled, [])
        self.assertEqual(self.harness.dropped, [])
        self.assertEqual(self.harness.cache_plan_calls, ["a", "b"])
        self.assertEqual(self.harness.stored, [])
        self.assertNotIn("re-rendered", self._status(result))

    # -- scenario 4 --------------------------------------------------------
    def test_enabled_mode_rerenders_only_the_mismatching_clip(self):
        clips = [
            make_clip("a", "CARD A"),
            make_clip("b", "CARD B"),
            make_clip("c", "CARD C"),
        ]
        applied = {"a": "GEN A", "b": "GEN B", "c": "GEN C"}
        state = self._bootstrap(
            clips=copy.deepcopy(clips),
            applied_prompts=dict(applied),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )
        self.harness.manifest = state

        result = self._run(
            clips=copy.deepcopy(clips),
            applied_prompts={**applied, "b": "GEN B REVISED"},
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )

        self.assertEqual(self.harness.dropped, [["b"]])
        self.assertEqual(len(self.harness.conditioning), 1)
        self.assertEqual(self.harness.conditioning[0]["prompt"], "GEN B REVISED")
        self.assertEqual([item["clip_id"] for item in self.harness.stored], ["b"])
        self.assertIn(
            "Clip 2: checkpoint re-rendered from the current prompt and references",
            self._status(result),
        )

    # -- scenario 5 --------------------------------------------------------
    def test_off_reuses_a_legacy_checkpoint_without_touching_media(self):
        self.harness.missing_media_ids.add(content_id("missing-local-audio"))
        self.harness.manifest = {"segments": [checkpoint("a")]}
        clips = [
            make_clip("a", "CARD A", local_refs=clip_local_audio("missing-local-audio")),
        ]
        result = self._run(
            clips=clips,
            refs_json={"refs": [picture("picture-1")]},
        )

        self.assertEqual(self.harness.sampled, [])
        self.assertEqual(self.harness.dropped, [])
        self.assertEqual(self.harness.stored, [])
        self.assertEqual(self.harness.cache_plan_calls, ["a"])
        # F04: no resolution, no media decode and no audio identity in Off.
        self.assertEqual(self.harness.resolver_calls, [])
        self.assertEqual(self.harness.identity_calls, [])
        self.assertEqual(self.harness.provenance_calls, [])
        self.assertEqual(self.harness.local_audio_loads, [])
        self.assertEqual(self.harness.local_video_loads, [])
        self.assertNotIn("re-rendered", self._status(result))

    # -- scenario 6 --------------------------------------------------------
    def test_off_rerenders_a_mismatching_enhanced_checkpoint_from_card_text(self):
        clips = [make_clip("a", "CARD A"), make_clip("b", "CARD B")]
        state = self._bootstrap(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )
        self.harness.manifest = state

        changed = [make_clip("a", "CARD A"), make_clip("b", "CARD B EDITED")]
        result = self._run(clips=changed, refs_json={"refs": [picture("picture-1")]})

        self.assertEqual(self.harness.dropped, [["b"]])
        self.assertEqual([call["prompt"] for call in self.harness.conditioning], ["CARD B EDITED"])
        self.assertEqual([item["clip_id"] for item in self.harness.stored], ["b"])
        self.assertIn("Clip 2: enhanced checkpoint re-rendered from card text", self._status(result))
        stored = {item["clip_id"]: item["kwargs"] for item in self.harness.stored}
        self.assertIsNone(stored["b"]["render_provenance"])

    # -- scenario 7 --------------------------------------------------------
    def test_off_reuses_a_matching_enhanced_checkpoint(self):
        clips = [make_clip("a", "CARD A"), make_clip("b", "CARD B")]
        state = self._bootstrap(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )
        self.harness.manifest = state

        result = self._run(clips=copy.deepcopy(clips), refs_json={"refs": [picture("picture-1")]})

        self.assertEqual(self.harness.sampled, [])
        self.assertEqual(self.harness.dropped, [])
        self.assertEqual(self.harness.cache_plan_calls, ["a", "b"])
        self.assertNotIn("re-rendered", self._status(result))

    # -- scenario 8 --------------------------------------------------------
    def test_validated_clip_hard_skips_before_any_resolution(self):
        # (mode, drops, stored clip ids, resolved clip indices)
        matrix = (
            (False, [], [], []),
            (True, [["b"]], ["b"], [1]),
        )
        for enhancement_active, expected_drop, stored_ids, expected_resolved in matrix:
            with self.subTest(enhancement_active=enhancement_active):
                self.harness.local_audio_values.clear()
                self.harness.missing_media_ids = {content_id("missing-local-audio")}
                self.harness.manifest = {
                    "segments": [
                        validated_checkpoint("a"),
                        checkpoint("b", index=1),
                    ],
                }
                clips = [
                    make_clip(
                        "a", "CARD A", validated=True,
                        local_refs=clip_local_audio("missing-local-audio"),
                    ),
                    make_clip("b", "CARD B"),
                ]
                result = self._run(
                    clips=clips,
                    enhancement_active=enhancement_active,
                    refs_json={"refs": [picture("picture-1")]},
                )

                # The Validated clip is never dropped, never sampled and never
                # decoded, even though its clip-local audio file is gone.
                self.assertNotIn("a", [item["clip_id"] for item in self.harness.stored])
                self.assertEqual(self.harness.local_audio_loads, [])
                self.assertEqual(self.harness.dropped, expected_drop)
                self.assertEqual(
                    [item["clip_id"] for item in self.harness.stored], stored_ids
                )
                self.assertEqual(len(self.harness.sampled), len(stored_ids))
                # The Validated clip never reaches the resolver; the enabled
                # pass resolves only the clip that can actually render.
                self.assertNotIn(0, self.harness.resolver_calls)
                self.assertEqual(self.harness.resolver_calls, expected_resolved)
                self.assertNotIn("Clip 1:", self._status(result))

    # -- scenario 9 --------------------------------------------------------
    def test_audio_replacement_rerenders_only_the_changed_clip(self):
        audio_link_1 = audio_value(b"\x01\x00\x00\x00" * 8)
        audio_link_1_changed = audio_value(b"\x0b\x00\x00\x00" * 8)
        audio_link_2 = audio_value(b"\x02\x00\x00\x00" * 8)
        clips = [
            make_clip("a", "CARD A"),
            make_clip("b", "<Audio 2> CARD B"),
            make_clip("c", "CARD C"),
        ]
        kwargs = {"ref_audio_1": audio_link_1, "ref_audio_2": audio_link_2}
        state = self._bootstrap(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            kwargs=dict(kwargs),
        )
        for descriptor in state["segments"]:
            self.assertTrue(descriptor[ENHANCED_MARKER])
        self.harness.manifest = state

        result = self._run(
            clips=self.with_validated(clips, "c"),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            kwargs={"ref_audio_1": audio_link_1_changed, "ref_audio_2": audio_link_2},
        )

        # Clip c is Validated: it hard-skips and keeps its checkpoint.
        self.assertEqual(self.harness.dropped, [["a"]])
        self.assertEqual([item["clip_id"] for item in self.harness.stored], ["a"])
        self.assertEqual(len(self.harness.conditioning), 1)
        self.assertEqual(len(self.harness.standalone_audio_calls), 1)
        recorded = self.harness.standalone_audio_calls[0]["audios"]
        self.assertIs(recorded[0], audio_link_1_changed)
        self.assertIn(
            "Clip 1: checkpoint re-rendered from the current prompt and references",
            self._status(result),
        )

    def test_clip_local_audio_replacement_rerenders_only_that_clip(self):
        linked = audio_value(b"\x01\x00\x00\x00" * 8)
        clips = [
            make_clip("a", "CARD A"),
            make_clip("b", "CARD B", local_refs=clip_local_audio("local-audio-1")),
            make_clip("c", "CARD C"),
        ]
        state = self._bootstrap(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            kwargs={"ref_audio_1": linked},
        )
        self.harness.manifest = state

        changed = self.with_validated(clips, "c")
        changed[1]["local_refs"] = copy.deepcopy(clip_local_audio("local-audio-2"))
        self._run(
            clips=changed,
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            kwargs={"ref_audio_1": linked},
        )

        self.assertEqual(self.harness.dropped, [["b"]])
        self.assertEqual([item["clip_id"] for item in self.harness.stored], ["b"])
        self.assertEqual(len(self.harness.conditioning), 1)
        self.assertEqual(self.harness.conditioning[0]["active_audio_slots"], [1])
        self.assertEqual(
            self.harness.standalone_audio_calls[0]["full_audio_slots"], [1]
        )
        self.assertIs(
            self.harness.standalone_audio_calls[0]["audios"][0],
            self.harness.local_audio_values[content_id("local-audio-2")],
        )

    # -- scenario 10 -------------------------------------------------------
    def test_off_audio_replacement_with_equal_prompts(self):
        audio_a = audio_value(b"\x03\x00\x00\x00" * 8)
        audio_b = audio_value(b"\x04\x00\x00\x00" * 8)
        clips = [
            make_clip("a", "CARD A"),
            make_clip("b", "<Audio 2> CARD B"),
            make_clip("c", "CARD C"),
        ]
        kwargs = {"ref_audio_1": audio_a, "ref_audio_2": audio_a}
        state = self._bootstrap(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            kwargs=dict(kwargs),
        )
        self.harness.manifest = state

        result = self._run(
            clips=self.with_validated(clips, "c"),
            enhancement_active=False,
            refs_json={"refs": [picture("picture-1")]},
            kwargs={"ref_audio_1": audio_a, "ref_audio_2": audio_b},
        )

        # Only clip b conditions on the replaced slot; clip c stays locked.
        self.assertEqual(self.harness.dropped, [["b"]])
        self.assertEqual([item["clip_id"] for item in self.harness.stored], ["b"])
        self.assertEqual(len(self.harness.conditioning), 1)
        self.assertEqual(self.harness.conditioning[0]["prompt"], "<Audio 2> CARD B")
        self.assertIs(self.harness.standalone_audio_calls[0]["audios"][1], audio_b)
        self.assertIn("Clip 2: enhanced checkpoint re-rendered from card text", self._status(result))
        stored = {item["clip_id"]: item["kwargs"] for item in self.harness.stored}
        self.assertIsNone(stored["b"]["render_provenance"])

    # -- scenario 11 -------------------------------------------------------
    def test_reference_video_soundtrack_swap_rerenders_only_its_clip(self):
        frames = [bytes([index, 7, 7, 7]) for index in range(3)]
        video = FakeVideo(frames)
        soundtrack_a = audio_value(b"\x05\x00\x00\x00" * 8)
        soundtrack_b = audio_value(b"\x06\x00\x00\x00" * 8)
        clips = [
            make_clip("a", "CARD A"),
            make_clip(
                "b", "CARD B",
                local_refs={"videos": [{"slot": 1, "media": local_media("local-video-1", "video")}]},
            ),
        ]
        kwargs = {"ref_video_1": video, "ref_video_audio_1": soundtrack_a}
        state = self._bootstrap(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            kwargs=dict(kwargs),
        )
        self.harness.manifest = state

        self._run(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            kwargs={"ref_video_1": video, "ref_video_audio_1": soundtrack_b},
        )

        # Clip b's clip-local video suppresses the shared soundtrack, so only
        # clip a re-renders even though the video frames are byte-identical.
        self.assertEqual(self.harness.dropped, [["a"]])
        self.assertEqual([item["clip_id"] for item in self.harness.stored], ["a"])
        self.assertEqual(len(self.harness.conditioning), 1)

    # -- scenario 12 -------------------------------------------------------
    def test_changed_unused_or_shadowed_audio_keeps_the_checkpoint(self):
        audio_one = audio_value(b"\x07\x00\x00\x00" * 8)
        audio_two = audio_value(b"\x08\x00\x00\x00" * 8)
        unused_replacement = audio_value(b"\x09\x00\x00\x00" * 8)
        shadow_replacement = audio_value(b"\x0a\x00\x00\x00" * 8)

        shadowed = [make_clip("a", "CARD A", local_refs=clip_local_audio("local-shadow"))]
        state = self._bootstrap(
            clips=copy.deepcopy(shadowed),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            kwargs={"ref_audio_1": audio_one, "ref_audio_2": audio_two},
        )
        # (a) Replace a connected slot no clip selects.
        self.harness.manifest = state
        self._run(
            clips=copy.deepcopy(shadowed),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            kwargs={"ref_audio_1": audio_one, "ref_audio_2": unused_replacement},
        )
        self.assertEqual(self.harness.dropped, [])
        self.assertEqual(self.harness.cache_plan_calls, ["a"])

        # (b) Replace the shared value the clip's clip-local AUDIO shadows.
        self.harness.manifest = state
        self._run(
            clips=copy.deepcopy(shadowed),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            kwargs={"ref_audio_1": shadow_replacement, "ref_audio_2": audio_two},
        )
        self.assertEqual(self.harness.dropped, [])
        self.assertEqual(self.harness.cache_plan_calls, ["a"])

    # -- scenario 13 -------------------------------------------------------
    def test_card_derived_audio_selection_and_offsets_match_off(self):
        audio_one = audio_value(b"\x11\x00\x00\x00" * 8)
        audio_two = audio_value(b"\x12\x00\x00\x00" * 8)
        clips = [
            make_clip("a", "<Audio 2> CARD A"),
            make_clip("b", "<Audio 2> CARD B"),
            make_clip("c", "CARD C"),
        ]
        kwargs = {"ref_audio_1": audio_one, "ref_audio_2": audio_two}
        self._run(
            clips=copy.deepcopy(clips),
            applied_prompts={"a": "GEN A", "b": "GEN B"},
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            kwargs=dict(kwargs),
        )
        enabled_offsets = copy.deepcopy(
            self.harness.manifest.get("independent_audio_offsets")
        )
        clip_seconds = self.harness.host["_duration_to_frames"](1.0) / float(FPS)
        self.assertEqual(
            [call["active_audio_slots"] for call in self.harness.conditioning],
            [[2], [2], [1]],
        )
        self.assertIs(self.harness.standalone_audio_calls[1]["audios"][1], audio_two)
        self.assertEqual(
            self.harness.standalone_audio_calls[1]["offsets"], {2: clip_seconds}
        )

        self.harness.manifest = {"segments": []}
        self._run(
            clips=copy.deepcopy(clips),
            enhancement_active=False,
            refs_json={"refs": [picture("picture-1")]},
            kwargs=dict(kwargs),
        )
        off_offsets = copy.deepcopy(self.harness.manifest.get("independent_audio_offsets"))

        self.assertEqual(enabled_offsets, off_offsets)
        self.assertEqual(
            enabled_offsets,
            {"a": {"2": 0.0}, "b": {"2": clip_seconds}, "c": {"1": 0.0}},
        )

    # -- scenario 14 -------------------------------------------------------
    def test_single_connected_audio_is_used_on_every_clip(self):
        only_audio = audio_value(b"\x13\x00\x00\x00" * 8)
        clips = [
            make_clip("a", "<Audio 3> CARD A"),
            make_clip("b", "CARD B"),
        ]
        self._run(
            clips=clips,
            applied_prompts={"a": "GEN A", "b": "GEN B"},
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            kwargs={"ref_audio_1": only_audio},
        )

        self.assertEqual(
            [call["active_audio_slots"] for call in self.harness.conditioning],
            [[1], [1]],
        )
        for call in self.harness.standalone_audio_calls:
            self.assertIs(call["audios"][0], only_audio)
            self.assertEqual(call["slots"], [1])

    # -- scenario 15 -------------------------------------------------------
    def test_sampler_boundary_descriptors_match_the_shared_resolver(self):
        clips = [
            make_clip("a", "<Audio 1> CARD A"),
            make_clip("b", "CARD B", local_refs=clip_local_picture("local-picture-3", slot=3)),
        ]
        shared = shared_refs("picture-1", None, None, None, "picture-5")
        audio = audio_value(b"\x14\x00\x00\x00" * 8)
        self._run(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=list(shared),
            kwargs={"ref_audio_1": audio},
        )

        plan = self.host_plan(clips, [audio])
        for index, clip in enumerate(clips):
            with self.subTest(clip=index):
                expected = self.module.resolve_clip_slot_assignment(
                    refs=list(shared),
                    ref_videos=[None] * MAX_VIDEO_REFS,
                    ref_video_audios=[None] * MAX_VIDEO_REFS,
                    local_refs=self.harness.host["_normalize_local_refs"](
                        clip.get("local_refs")
                    ),
                    standalone_audio_slots=plan[index][1],
                    clip_index=index,
                )
                shared_call = self.harness.shared_refs_calls[index]
                conditioning = self.harness.conditioning[index]
                audio_call = self.harness.standalone_audio_calls[index]

                self.assertEqual(shared_call["picture_slots"], list(expected.picture_slots))
                self.assertEqual(shared_call["video_slots"], list(expected.video_slots))
                self.assertEqual(conditioning["picture_slots"], shared_call["picture_slots"])
                self.assertEqual(conditioning["video_slots"], shared_call["video_slots"])
                self.assertEqual(audio_call["slots"], list(expected.audio_slots))
                self.assertEqual(
                    audio_call["full_audio_slots"], list(expected.local_audio_slots)
                )
                self.assertEqual(
                    conditioning["active_audio_slots"], list(expected.audio_slots)
                )
                # Two-way: nothing at the sampler boundary is outside the
                # resolver's assignment either.
                self.assertEqual(
                    sorted(set(conditioning["picture_slots"])),
                    sorted(expected.picture_slots),
                )
                self.assertEqual(
                    sorted(set(conditioning["active_audio_slots"])),
                    sorted(expected.audio_slots),
                )

    def host_plan(self, clips, ref_audios):
        return self.harness.host["_build_standalone_audio_clip_plan"](
            clips, list(ref_audios)
        )

    # -- scenario 16 -------------------------------------------------------
    def test_unknown_audio_identity_records_no_reusable_provenance(self):
        unusable = {"sample_rate": 48000}
        clips = [make_clip("a", "CARD A")]
        self._run(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            kwargs={"ref_audio_1": unusable},
        )

        self.assertEqual(len(self.harness.sampled), 1)
        self.assertIsNone(self.harness.stored[0]["kwargs"]["render_provenance"])
        descriptor = self._segments()["a"]
        self.assertNotIn(ENHANCED_MARKER, descriptor)
        self.assertNotIn(PROVENANCE_KEY, descriptor)

        # A later run with the same text still refuses reuse for that clip.
        self.harness.manifest = copy.deepcopy(self.harness.manifest)
        self._run(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
            kwargs={"ref_audio_1": unusable},
        )
        self.assertEqual(self.harness.dropped, [["a"]])
        self.assertEqual(len(self.harness.sampled), 1)

    # -- scenario 17 -------------------------------------------------------
    def test_provenance_is_recorded_only_in_enabled_modes(self):
        clips = [make_clip("a", "CARD A")]
        self._run(clips=copy.deepcopy(clips), refs_json={"refs": [picture("picture-1")]})
        off_kwargs = self.harness.stored[0]["kwargs"]
        self.assertIsNone(off_kwargs["render_provenance"])
        off_descriptor = self._segments()["a"]
        self.assertNotIn(ENHANCED_MARKER, off_descriptor)
        self.assertNotIn(PROVENANCE_VERSION_KEY, off_descriptor)
        self.assertNotIn(PROVENANCE_KEY, off_descriptor)

        self.harness.manifest = {"segments": []}
        self._run(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )
        enabled_kwargs = self.harness.stored[0]["kwargs"]
        self.assertRegex(
            str(enabled_kwargs["render_provenance"]), r"^[0-9a-f]{64}$"
        )
        enabled_descriptor = self._segments()["a"]
        self.assertIs(enabled_descriptor[ENHANCED_MARKER], True)
        self.assertEqual(
            enabled_descriptor[PROVENANCE_VERSION_KEY], PROVENANCE_VERSION
        )
        self.assertEqual(
            enabled_descriptor[PROVENANCE_KEY],
            enabled_kwargs["render_provenance"],
        )

    # -- scenario 18 -------------------------------------------------------
    def test_seed_pin_is_preserved(self):
        clips = [make_clip("a", "CARD A", seed=4242)]
        self._run(
            clips=clips,
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )
        self.assertEqual(self.harness.stored[0]["kwargs"]["generation_seed"], 4242)
        self.assertEqual(
            self.harness.stored[0]["kwargs"]["generation_seed"], clips[0]["seed"]
        )

    # -- scenario 19 -------------------------------------------------------
    def test_override_warnings_are_emitted_only_for_clips_that_render(self):
        clips = [
            make_clip("a", "CARD A", local_refs=clip_local_picture("local-picture-3")),
            make_clip("b", "CARD B", local_refs=clip_local_picture("local-picture-3")),
            make_clip("c", "CARD C"),
        ]
        shared = shared_refs("picture-1", None, "picture-3")
        state = self._bootstrap(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=list(shared),
        )
        expected = (
            "H3 Extender: Clip 1 local Picture 3 overrides a conflicting "
            "global Picture 3 for this clip."
        )
        self.assertEqual(self._warnings(), [expected, expected.replace("Clip 1", "Clip 2")])

        # Both overrides are reused now, so neither may warn again.
        self.harness.manifest = state
        self._run(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=list(shared),
        )
        self.assertEqual(self.harness.sampled, [])
        self.assertEqual(self._warnings(), [])

        # A hard-skipped Validated clip warns neither.
        self.harness.reset()
        self.harness.manifest = copy.deepcopy(state)
        segments = self.harness.manifest["segments"]
        for descriptor in segments:
            if descriptor["clip_id"] == "a":
                descriptor["validated"] = True
                descriptor.pop("computed", None)
        validated_clips = copy.deepcopy(clips)
        validated_clips[0]["validated"] = True
        self._run(
            clips=validated_clips,
            enhancement_active=True,
            resolved_refs=list(shared),
        )
        self.assertEqual(self._warnings(), [])

        # One clip renders and one is reused: only the rendering clip warns.
        self.harness.manifest = copy.deepcopy(state)
        self._run(
            clips=copy.deepcopy(clips),
            applied_prompts={"a": "GEN A REVISED"},
            enhancement_active=True,
            resolved_refs=list(shared),
        )
        self.assertEqual(len(self.harness.conditioning), 1)
        self.assertEqual(self._warnings(), [expected])

    # -- acceptance criterion 4 -------------------------------------------
    def test_in_loop_mixed_reference_error_keeps_its_message(self):
        clips = [
            make_clip(
                "a", "<Audio 2> CARD A",
                local_refs={"audios": [{"slot": 3, "media": local_media("local-audio-3", "audio")}]},
            )
        ]
        with self.assertRaises(ValueError) as caught:
            self._run(
                clips=clips,
                enhancement_active=True,
                resolved_refs=shared_refs(
                    "picture-1", "picture-2", "picture-3", "picture-4", "picture-5",
                    "picture-6", "picture-7", "picture-8", "picture-9",
                ),
                kwargs={
                    "ref_video_1": FakeVideo([b"\x01\x02\x03\x04"]),
                    "ref_video_2": FakeVideo([b"\x05\x06\x07\x08"]),
                    "ref_audio_1": audio_value(b"\x01\x00\x00\x00" * 8),
                    "ref_audio_2": audio_value(b"\x02\x00\x00\x00" * 8),
                },
            )
        self.assertEqual(
            str(caught.exception),
            "MiniMax H3 Extender: Clip 1 has 13 mixed references; "
            f"MiniMax H3 supports at most {MAX_MIXED_REF_ITEMS}.",
        )
        self.assertEqual(self.harness.sampled, [])

    # -- reuse-gate matrix -------------------------------------------------
    def test_reuse_gate_matrix(self):
        audio = audio_value(b"\x21\x00\x00\x00" * 8)
        unusable_audio = {"sample_rate": 48000}
        clips = [make_clip("a", "CARD A")]
        base = copy.deepcopy(
            self._bootstrap(
                clips=copy.deepcopy(clips),
                enhancement_active=True,
                resolved_refs=shared_refs("picture-1"),
                kwargs={"ref_audio_1": audio},
            )
        )
        digest = base["segments"][0][PROVENANCE_KEY]
        incomplete = checkpoint("a", provenance=digest)
        incomplete.pop(PROVENANCE_KEY)

        cases = [
            ("enabled/legacy-unmarked", True, [checkpoint("a")], audio, False),
            ("enabled/marked-match", True, [checkpoint("a", provenance=digest)], audio, True),
            (
                "enabled/marked-mismatch",
                True,
                [checkpoint("a", provenance="a-different-digest")],
                audio,
                False,
            ),
            (
                "enabled/marked-older-version",
                True,
                [checkpoint("a", provenance=digest, version=PROVENANCE_VERSION - 1)],
                audio,
                False,
            ),
            ("enabled/marked-incomplete", True, [incomplete], audio, False),
            (
                "enabled/marked-unknown-identity",
                True,
                [checkpoint("a", provenance=digest)],
                unusable_audio,
                False,
            ),
            ("off/legacy-unmarked", False, [checkpoint("a")], audio, True),
            ("off/marked-match", False, [checkpoint("a", provenance=digest)], audio, True),
            (
                "off/marked-mismatch",
                False,
                [checkpoint("a", provenance="a-different-digest")],
                audio,
                False,
            ),
        ]

        for label, active, segments, audio_value_used, expect_reuse in cases:
            with self.subTest(case=label):
                self.harness.manifest = {"segments": copy.deepcopy(segments)}
                run_kwargs = {"ref_audio_1": audio_value_used}
                self._run(
                    clips=copy.deepcopy(clips),
                    enhancement_active=active,
                    resolved_refs=shared_refs("picture-1"),
                    kwargs=run_kwargs,
                )
                if expect_reuse:
                    self.assertEqual(self.harness.sampled, [], label)
                    self.assertEqual(self.harness.dropped, [], label)
                    self.assertEqual(self.harness.cache_plan_calls, ["a"], label)
                    self.assertEqual(self.harness.stored, [], label)
                else:
                    self.assertEqual(len(self.harness.sampled), 1, label)
                    self.assertEqual(self.harness.dropped, [["a"]], label)
                    self.assertEqual(
                        [item["clip_id"] for item in self.harness.stored], ["a"], label
                    )

    # -- CA02-04: seed-aware render identity -------------------------------
    def test_a_fresh_seed_is_never_answered_by_the_old_render(self):
        """Scenarios 2 and 8: the digest covers the seed; only that clip drops."""
        clips = [make_clip("a", "CARD A"), make_clip("b", "CARD B")]
        state = self._bootstrap(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )
        peer_before = copy.deepcopy(
            next(item for item in state["segments"] if item["clip_id"] == "a")
        )
        self.harness.manifest = state

        advanced = [make_clip("a", "CARD A"), make_clip("b", "CARD B", seed=8)]
        result = self._run(
            clips=advanced,
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )

        self.assertEqual(self.harness.dropped, [["b"]])
        self.assertEqual([item["clip_id"] for item in self.harness.stored], ["b"])
        self.assertEqual([call["seed"] for call in self.harness.sampled], [8])
        # The refused comparison is a provenance mismatch, not an unknown.
        self.assertEqual(
            [
                decision
                for decision in self.harness.decision_results
                if decision[1] == "provenance-mismatch"
            ],
            [(False, "provenance-mismatch")],
        )
        # The peer keeps its descriptor and its bytes.
        peer_after = next(
            item for item in self.harness.manifest["segments"] if item["clip_id"] == "a"
        )
        self.assertEqual(peer_after, peer_before)
        self.assertEqual(self.harness.cache_plan_calls, ["a", "b"])
        stored = self.harness.stored[0]["kwargs"]
        self.assertEqual(stored["generation_seed"], 8)
        self.assertEqual(self._segments()["b"]["generation_seed"], 8)
        self.assertIn(
            "Clip 2: checkpoint re-rendered from the current prompt and references",
            self._status(result),
        )

    def test_an_unchanged_seed_reuses_the_checkpoint_without_reaching_the_sampler(self):
        """Scenario 3: same seed, same references, same prompt -> reuse."""
        clips = [make_clip("a", "CARD A", seed=7)]
        state = self._bootstrap(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )
        self.harness.manifest = state

        result = self._run(
            clips=[make_clip("a", "CARD A", seed=7)],
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )

        self.assertEqual(self.harness.sampled, [])
        self.assertEqual(self.harness.dropped, [])
        self.assertEqual(self.harness.stored, [])
        self.assertEqual(self.harness.cache_plan_calls, ["a"])
        self.assertEqual(self.harness.decision_results, [(True, "provenance-match")])
        self.assertNotIn("re-rendered", self._status(result))

    def test_a_one_clip_regeneration_reuses_every_peer(self):
        """Scenario 4a: a prompt-only regenerate advances no seed."""
        clips = [make_clip("a", "CARD A"), make_clip("b", "CARD B")]
        applied = {"a": "GEN A", "b": "GEN B"}
        state = self._bootstrap(
            clips=copy.deepcopy(clips),
            applied_prompts=dict(applied),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )
        peer_before = copy.deepcopy(
            next(item for item in state["segments"] if item["clip_id"] == "a")
        )
        self.harness.manifest = state
        self.assertEqual(
            next(
                item for item in state["segments"] if item["clip_id"] == "a"
            )["generation_seed"],
            7,
        )

        # The client rewrote B's entry and advanced no seed; the approval run
        # applies the new entry with both seeds unchanged.
        self._run(
            clips=copy.deepcopy(clips),
            applied_prompts={"a": "GEN A", "b": "GEN B REVISED"},
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )

        self.assertEqual(self.harness.dropped, [["b"]])
        self.assertEqual(
            [call["prompt"] for call in self.harness.conditioning], ["GEN B REVISED"]
        )
        self.assertEqual([item["clip_id"] for item in self.harness.stored], ["b"])
        self.assertEqual([call["seed"] for call in self.harness.sampled], [7])
        peer_after = next(
            item for item in self.harness.manifest["segments"] if item["clip_id"] == "a"
        )
        self.assertEqual(peer_after, peer_before)

    def test_a_resumed_run_reuses_the_clip_an_interrupt_left_behind(self):
        """Scenario 4b: an interrupt, then a resume that keeps the seed."""
        clips = [make_clip("a", "CARD A"), make_clip("b", "CARD B")]
        self.harness.reset()
        self.harness.interrupt_script = [True]
        self.harness.run(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )

        self.assertEqual([item["clip_id"] for item in self.harness.stored], ["a"])
        interrupted = copy.deepcopy(self.harness.manifest)
        self.assertEqual(
            [item["clip_id"] for item in interrupted["segments"]], ["a"]
        )
        self.assertEqual(interrupted["segments"][0]["generation_seed"], 7)

        # The client keeps S for A, so the resumed run reuses it.
        self.harness.reset()
        self.harness.run(
            clips=copy.deepcopy(clips),
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )

        self.assertEqual(self.harness.dropped, [])
        self.assertEqual([call["seed"] for call in self.harness.sampled], [7])
        self.assertEqual([item["clip_id"] for item in self.harness.stored], ["b"])
        self.assertIn("a", self.harness.cache_plan_calls)
        self.assertEqual(
            [item["clip_id"] for item in self.harness.manifest["segments"]], ["a", "b"]
        )

    def test_an_explicit_bulk_seed_request_refuses_a_legacy_checkpoint(self):
        """Scenario 5 / AC3: bulk On refuses, bulk Off keeps today's hard reuse."""
        self.harness.manifest = {"segments": [checkpoint("a")]}
        result = self._run(
            clips=[make_clip("a", "CARD A")],
            refs_json={"refs": [picture("picture-1")]},
            bulk_randomize_seeds=True,
        )

        self.assertEqual(self.harness.dropped, [["a"]])
        self.assertEqual(len(self.harness.sampled), 1)
        self.assertEqual([item["clip_id"] for item in self.harness.stored], ["a"])
        self.assertEqual(self.harness.decision_results, [(False, "legacy-unmarked")])
        self.assertIn(
            "Clip 1: checkpoint re-rendered from the current prompt and references",
            self._status(result),
        )

        # The Off parity: the same checkpoint is still hard-reused.
        self.harness.manifest = {"segments": [checkpoint("a")]}
        result = self._run(
            clips=[make_clip("a", "CARD A")],
            refs_json={"refs": [picture("picture-1")]},
        )
        self.assertEqual(self.harness.sampled, [])
        self.assertEqual(self.harness.dropped, [])
        self.assertEqual(self.harness.cache_plan_calls, ["a"])
        self.assertEqual(self.harness.provenance_calls, [])
        self.assertNotIn("re-rendered", self._status(result))

    def test_a_version_1_record_is_distrusted_once_and_rewritten(self):
        """Scenario 6 / AC4: the previous provenance version is not trusted."""
        state = self._bootstrap(
            clips=[make_clip("a", "CARD A")],
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )
        self.assertEqual(state["segments"][0][PROVENANCE_VERSION_KEY], PROVENANCE_VERSION)
        state["segments"][0][PROVENANCE_VERSION_KEY] = PROVENANCE_VERSION - 1
        self.harness.manifest = state

        self._run(
            clips=[make_clip("a", "CARD A")],
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )

        self.assertEqual(self.harness.dropped, [["a"]])
        self.assertEqual(len(self.harness.sampled), 1)
        self.assertEqual(self.harness.decision_results, [(False, "provenance-missing")])
        self.assertEqual(self._segments()["a"][PROVENANCE_VERSION_KEY], PROVENANCE_VERSION)

        # Rewritten once: the same submission then reuses it.
        self.harness.reset()
        self._run(
            clips=[make_clip("a", "CARD A")],
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )
        self.assertEqual(self.harness.sampled, [])
        self.assertEqual(self.harness.dropped, [])

    def test_a_filled_checkpoint_records_the_sampled_seed_and_its_digest(self):
        """Scenario 7 / AC5: recorded seed and recomputable version-2 digest."""
        clips = [make_clip("a", "CARD A", seed=4242)]
        self._run(
            clips=clips,
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )

        descriptor = self._segments()["a"]
        stored = self.harness.stored[0]["kwargs"]
        self.assertEqual(stored["generation_seed"], 4242)
        self.assertEqual(self.harness.sampled[0]["seed"], 4242)
        self.assertEqual(stored["generation_seed"], self.harness.sampled[0]["seed"])
        self.assertEqual(descriptor["generation_seed"], 4242)
        self.assertEqual(descriptor[PROVENANCE_VERSION_KEY], PROVENANCE_VERSION)
        self.assertEqual(descriptor[PROVENANCE_KEY], stored["render_provenance"])
        # The two values cannot disagree: the digest folds the same seed.
        self.assertEqual(self.harness.provenance_kwargs[-1]["sampler_seed"], 4242)
        self.assertEqual(
            self.harness.real_provenance(**self.harness.provenance_kwargs[-1]),
            descriptor[PROVENANCE_KEY],
        )

    def test_the_full_applied_prompt_reaches_the_conditioning_seam_unchanged(self):
        """Scenario 9 / AC6: 8,000 characters, byte-identical, documented remap."""
        marker = "⟪TAIL-MARKER-9f3c⟫"
        unit = (
            "<Picture 0> <Picture 9> <Video 9> <Audio 3> <b>markup</b> --> "
            "{curly} 100% & more café — 日本語 — 🎬 line break follows\n"
        )
        prompt = (unit * (8000 // len(unit) + 1))[: 8000 - len(marker)] + marker
        self.assertEqual(len(prompt), 8000)
        self.assertTrue(prompt.endswith(marker))

        self._run(
            clips=[make_clip("a", "CARD A")],
            applied_prompts={"a": prompt},
            enhancement_active=True,
            resolved_refs=shared_refs("picture-1"),
        )

        captured = self.harness.conditioning[-1]["prompt"]
        self.assertEqual(len(captured), 8000)
        self.assertEqual(captured, prompt)
        self.assertEqual(captured.encode("utf-8"), prompt.encode("utf-8"))
        self.assertTrue(captured.endswith(marker))
        # Nothing was sliced out of the digest either: the recorded provenance
        # recomputes from this exact prompt.
        self.assertEqual(
            self.harness.real_provenance(**self.harness.provenance_kwargs[-1]),
            self._segments()["a"][PROVENANCE_KEY],
        )

        # The documented remap is the only transformation: a prompt whose
        # numbered tags are absent or unmapped is returned unchanged apart from
        # nothing at all, so the tail marker survives it byte for byte.
        remap = self.harness.host["_remap_numbered_tags"]
        self.assertEqual(remap(prompt, [1], [], [1], 0), prompt)
        numbered = "A <Picture 3> B <Video 2> C <Audio 2> D " + marker
        self.assertEqual(
            remap(numbered, [3], [2], [2], 0),
            "A <Picture 1> B <Video 1> C <Audio 1> D " + marker,
        )
        # Only the documented spans move: every other character is preserved.
        self.assertEqual(
            remap(numbered, [], [], [], 0),
            numbered,
        )
        self.assertEqual(len(remap(numbered, [3], [2], [2], 0)), len(numbered))

    def test_extend_forwards_the_bulk_seed_request_to_both_ref2va_call_sites(self):
        """Scenario 10 / AC5: the plumbing pin for the appended widget."""
        tree = ast.parse((ROOT / "extender.py").read_text(encoding="utf-8"))
        extend = method_node(tree, "MiniMaxH3Extender", "extend")
        arguments = [argument.arg for argument in extend.args.args]
        self.assertEqual(arguments[-1], "bulk_randomize_seeds")
        self.assertEqual(arguments[-2], "enhancement_approval")
        default = extend.args.defaults[-1]
        self.assertIsInstance(default, ast.Constant)
        self.assertIs(default.value, False)

        # It is normalised with bool(...) in the existing normalisation block.
        normalised = [
            node
            for node in ast.walk(extend)
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "bulk_randomize_seeds"
            and isinstance(node.value, ast.Call)
            and called_name(node.value) == "bool"
        ]
        self.assertEqual(len(normalised), 1)
        self.assertIsInstance(normalised[0].value.args[0], ast.Name)
        self.assertEqual(normalised[0].value.args[0].id, "bulk_randomize_seeds")

        # The enabled branch's render_inputs carries it verbatim.
        enhanced_calls = [
            node
            for node in ast.walk(extend)
            if isinstance(node, ast.Call) and called_name(node) == "_extend_enhanced"
        ]
        self.assertEqual(len(enhanced_calls), 1)
        render_inputs = next(
            keyword.value
            for keyword in enhanced_calls[0].keywords
            if keyword.arg == "render_inputs"
        )
        pairs = {
            key.value: value
            for key, value in zip(render_inputs.keys, render_inputs.values)
        }
        self.assertIn("bulk_randomize_seeds", pairs)
        self.assertIsInstance(pairs["bulk_randomize_seeds"], ast.Name)
        self.assertEqual(pairs["bulk_randomize_seeds"].id, "bulk_randomize_seeds")

        # The Off independent-renderer dispatch forwards it verbatim too.
        dispatch = [
            node
            for node in ast.walk(extend)
            if isinstance(node, ast.Call)
            and called_name(node) == "_run_ref2va_independent"
        ]
        self.assertEqual(len(dispatch), 1)
        forwarded = [
            keyword
            for keyword in dispatch[0].keywords
            if keyword.arg == "bulk_randomize_seeds"
        ]
        self.assertEqual(len(forwarded), 1)
        self.assertIsInstance(forwarded[0].value, ast.Name)
        self.assertEqual(forwarded[0].value.id, "bulk_randomize_seeds")

        # The FL2VA and Motion-Context-on dispatches are deliberately unchanged.
        fl2va = method_node(tree, "MiniMaxH3Extender", "_extend_fl2va")
        self.assertNotIn("bulk_randomize_seeds", ast.unparse(fl2va))
        self.assertEqual(
            len(
                [
                    node
                    for node in ast.walk(extend)
                    if isinstance(node, ast.Call) and called_name(node) == "_extend_fl2va"
                ]
            ),
            1,
        )


# ======================================================================================
# CA-03 step 06 - the FL2VA enablement dispatch and the enhanced render
# ======================================================================================
FL2VA_ADAPTER_NAME = "_render_fl2va_enhanced"
FL2VA_TARGET = ("MiniMaxH3Extender", "_extend_fl2va")

#: The six handoff members the adapter accepts but deliberately never forwards (R2-B2).
#: Each has a named reason in the adapter's docstring; ``bulk_randomize_seeds`` is the one
#: the target's own AST pin forbids inside ``_extend_fl2va``.
NOT_FORWARDED = (
    "resolved_refs",       # the Ref2VA ref-image list; FL2VA resolves First/Last per clip
    "ref_image_size",      # Ref2VA request-image plumbing
    "refs_json",           # Ref2VA request-image plumbing
    "ref_pack",            # Ref2VA request-image plumbing
    "kwargs",              # read only, for ``fl2va_model``
    "bulk_randomize_seeds",  # a Ref2VA sampling behaviour: FL2VA seeds are authored per clip
)

#: A tail marker so the "approved text arrives byte-identically" claim is measurable.
APPROVED_TAIL = "\u27eaCA03-STEP06-APPROVED-TAIL\u27eb"


def host_tree():
    """The parsed ``extender.py``; its host imports never execute."""
    return ast.parse((ROOT / "extender.py").read_text(encoding="utf-8"))


def host_function_node(tree, name):
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"extender.py does not define the module-level {name}()")


def keyword_names(call):
    """The explicit keyword names of one call (a ``**mapping`` entry yields ``None``)."""
    return [keyword.arg for keyword in call.keywords]


def call_nodes(node, name):
    return [
        child
        for child in ast.walk(node)
        if isinstance(child, ast.Call) and called_name(child) == name
    ]


def enhanced_render_branch(tree):
    """The ``_extend_enhanced`` AST node that holds the FL2VA render dispatch."""
    enhanced = host_function_node(tree, "_extend_enhanced")
    branches = [
        node
        for node in ast.walk(enhanced)
        if isinstance(node, ast.If)
        and any(
            isinstance(test, ast.Name) and test.id == "fl2va_request"
            for test in ast.walk(node.test)
        )
        and any(
            isinstance(statement, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "renderer"
                for target in statement.targets
            )
            for statement in node.body
        )
    ]
    if len(branches) != 1:
        raise AssertionError(
            "extender.py must declare exactly one FL2VA render dispatch inside "
            f"_extend_enhanced(); found {len(branches)}"
        )
    return branches[0]


def fl2va_handoff_keys(tree):
    """The members the FL2VA dispatch adds to the one ``**render_inputs`` expansion."""
    return sorted(
        keyword.arg
        for call in call_nodes(enhanced_render_branch(tree), "dict")
        for keyword in call.keywords
        if keyword.arg
    )


def fl2va_render_calls(tree):
    """Every ``renderer(...)`` call the enabled orchestrator makes."""
    return call_nodes(host_function_node(tree, "_extend_enhanced"), "renderer")


def render_inputs_keys(tree):
    """The keys ``extend()`` builds in the ``render_inputs`` mapping."""
    extend = method_node(tree, "MiniMaxH3Extender", "extend")
    calls = call_nodes(extend, "_extend_enhanced")
    if len(calls) != 1:
        raise AssertionError("extend() must call _extend_enhanced() exactly once")
    literal = next(
        keyword.value for keyword in calls[0].keywords if keyword.arg == "render_inputs"
    )
    if not isinstance(literal, ast.Dict):
        raise AssertionError("extend() must pass render_inputs as a dict literal")
    return [key.value for key in literal.keys]


def adapter_parameters(tree):
    return [argument.arg for argument in host_function_node(tree, FL2VA_ADAPTER_NAME).args.kwonlyargs]


def target_parameters(tree):
    return [argument.arg for argument in method_node(tree, *FL2VA_TARGET).args.kwonlyargs]


def forwarded_call(tree):
    """The adapter's one call to ``extender_instance._extend_fl2va(...)``."""
    calls = call_nodes(host_function_node(tree, FL2VA_ADAPTER_NAME), "_extend_fl2va")
    if len(calls) != 1:
        raise AssertionError(
            f"the adapter must forward with exactly one _extend_fl2va(...) call; found {len(calls)}"
        )
    return calls[0]


class RecordingAdapter:
    """Records the render call's keyword names, then calls the real adapter through.

    R1-B7: the renderer stays real.  This wrapper adds no adaptation - it is the check that
    the dispatch call site hands the adapter every member it declares, so the FL2VA renderer
    receives them unchanged.
    """

    def __init__(self, adapter):
        self.adapter = adapter
        self.records = []

    def __call__(self, extender_instance, **kwargs):
        self.records.append({"keywords": tuple(sorted(kwargs)), "call_through": True})
        return self.adapter(extender_instance, **kwargs)


class TamperingRenderer:
    """Calls the real adapter through with one handoff member removed at the boundary."""

    def __init__(self, adapter, *, drop_prompt_for=None, drop_guide_for=None):
        self.adapter = adapter
        self.drop_prompt_for = drop_prompt_for
        self.drop_guide_for = drop_guide_for
        self.records = []

    def __call__(self, extender_instance, **kwargs):
        self.records.append({"call_through": True})
        if self.drop_prompt_for is not None:
            kwargs["applied_prompts"].pop(self.drop_prompt_for, None)
        if self.drop_guide_for is not None:
            clip_id, guide_id = self.drop_guide_for
            kwargs["applied_guide_frames"].get(clip_id, {}).pop(guide_id, None)
        return self.adapter(extender_instance, **kwargs)


def approved_text(clip_id):
    return f"Approved synthetic enhancement for {clip_id}. {APPROVED_TAIL}"


def seed_fl2va_record(
    host,
    *,
    omit_prompts=(),
    omit_guide_rows=(),
    prompts=None,
    coverage=None,
):
    """Publish the stand-in's FL2VA head through step 05's record writer.

    The record carries exactly what an admitted review covers: the approved text per clip
    and the resolved guide indices for each movable (``timing_mode == "pe"``) row.

    R1-B4 binds approval admission to the head's **authored fingerprint**, so the seeded
    head is bound to the host's own authored inputs: the fingerprint is the production
    recipe (the same facts and the same authored-input function the execution uses) over
    that host state, never a literal.  A review published here is therefore exactly one a
    real authored state can produce, and the admission path recomputes the same value
    instead of being told to trust this one.
    """
    overrides = dict(prompts or {})
    omitted_rows = {tuple(item) for item in omit_guide_rows}
    facts = host.enhancement["_enhancement_fl2va_facts"](
        clips=host.clips,
        assignments=[],
        refs=(),
        ref_videos=(),
        ref_video_audios=(),
        local_picture_slots=(),
        standalone_audio_plan=None,
    )
    authored = host.enhancement["_enhancement_fl2va_authored_inputs"](
        mode=host.mode,
        brief=host.brief,
        system_prompt=host.system_prompt,
        model=host.model,
        clips=host.clips,
        facts=facts,
    )
    fingerprint = pe.fl2va_input_fingerprint(**authored)
    entries = []
    for clip in host.clips:
        clip_id = str(clip["id"])
        guides = []
        resolved = []
        for row in clip.get("guides") or ():
            guide_id = str(row.get("guide_id") or "")
            timing_mode = str(row.get("timing_mode") or "")
            guides.append(
                pe.Fl2vaGuideEntry(
                    guide_id=guide_id,
                    frame_asset=str((row.get("frame") or {}).get("id") or ""),
                    authored_frame_idx=int(row.get("frame_idx") or 0),
                    timing_mode=timing_mode,
                )
            )
            if timing_mode == "pe" and (clip_id, guide_id) not in omitted_rows:
                resolved.append((guide_id, int(row.get("frame_idx") or 0)))
        entries.append(
            pe.Fl2vaEntry(
                clip_id=clip_id,
                prompt=overrides.get(clip_id, "" if clip_id in omit_prompts else approved_text(clip_id)),
                guides=tuple(guides),
                frame_count=int(fx.EXPECTED_FRAME_COUNTS[clip_id]),
                guide_frames=tuple(resolved),
            )
        )
    published = pe.fl2va_record_published(
        None,
        mode="fl2va",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=fingerprint,
        coverage=tuple(coverage if coverage is not None else (clip["id"] for clip in host.clips)),
        action_state="ready",
        entries=tuple(entries),
        request_id="ca03-step06-publication",
    )
    return pe.write_fl2va_record(host.cache_root, host.owner, published)


def write_ref2va_proposal(host, text="A reviewed Ref2VA synthetic text."):
    """Publish a Ref2VA proposal through the Ref2VA store (the cross-mode control)."""
    clips = [
        {"id": str(clip["id"]), "name": str(clip.get("name") or ""), "duration": float(clip.get("duration") or 0.0)}
        for clip in host.clips
    ]
    facts = [
        pe.clip_fingerprint_inputs(
            clip, picture_keys=(), video_keys=(), audio_slots=()
        )
        for clip in clips
    ]
    base = pe.base_fingerprint(
        brief=host.brief,
        system_prompt=host.system_prompt,
        model=host.model,
        refresh_revision=0,
        clips=facts,
    )
    components = pe.component_digests(
        brief=host.brief,
        system_prompt=host.system_prompt,
        model=host.model,
        clips=facts,
        refresh_revision=0,
    )
    proposal = pe.build_proposal(
        base_fingerprint=base,
        entries=[pe.ProposalEntry(clip_id=str(clip["id"]), prompt=text) for clip in clips],
        components=components,
    )
    pe.write_proposal(host.cache_root, host.owner, proposal)
    return proposal


class Fl2vaHandoffStaticTests(unittest.TestCase):
    """R2-B2: the handoff's accepted set equals the call site and its forwarded set the target."""

    def test_fl2va_renderer_adapter_signature_matches_call_site_and_target(self):
        tree = host_tree()
        adapter = host_function_node(tree, FL2VA_ADAPTER_NAME)
        # No ``**kwargs`` passthrough: an unexpected member is a TypeError at the adapter.
        self.assertIsNone(adapter.args.kwarg, "the adapter must not accept **kwargs")
        accepted = adapter_parameters(tree)
        self.assertEqual(len(accepted), 37, accepted)
        self.assertEqual(len(set(accepted)), 37, "the adapter declares a duplicate parameter")

        # The call site is the single pinned ``renderer(...)`` call: its explicit keywords,
        # plus ``extend()``'s 28 ``render_inputs`` keys, plus the one member the FL2VA dispatch
        # adds to that expansion.
        calls = fl2va_render_calls(tree)
        self.assertEqual(len(calls), 1, "the enabled path keeps its one pinned renderer call")
        call = calls[0]
        self.assertIn(None, keyword_names(call), "the render handoff must splat render_inputs")
        explicit = [name for name in keyword_names(call) if name]
        handoff = fl2va_handoff_keys(tree)
        self.assertEqual(handoff, ["applied_guide_frames"])
        call_site = set(explicit) | set(render_inputs_keys(tree)) | set(handoff)
        self.assertEqual(len(call_site), 37, sorted(call_site))
        self.assertEqual(call_site, set(accepted))

        target = target_parameters(tree)
        self.assertEqual(len(target), 32, target)
        forwarded = [name for name in keyword_names(forwarded_call(tree)) if name]
        self.assertEqual(len(forwarded), 32, forwarded)
        self.assertEqual(set(forwarded), set(target))
        self.assertEqual(len(set(forwarded)), len(forwarded), "the adapter forwards a duplicate")

        # ``fl2va_model`` is derived from the kwargs bundle, never accepted as a keyword.
        self.assertNotIn("fl2va_model", accepted)
        fl2va_model = next(
            keyword for keyword in forwarded_call(tree).keywords if keyword.arg == "fl2va_model"
        )
        self.assertIsInstance(fl2va_model.value, ast.Call)
        self.assertEqual(called_name(fl2va_model.value), "get")
        self.assertIsInstance(fl2va_model.value.func, ast.Attribute)
        self.assertIsInstance(fl2va_model.value.func.value, ast.Name)
        self.assertEqual(
            fl2va_model.value.func.value.id,
            "kwargs",
            "fl2va_model must be read from the kwargs bundle, exactly as the Off dispatch does",
        )
        self.assertEqual(len(fl2va_model.value.args), 1)
        self.assertIsInstance(fl2va_model.value.args[0], ast.Constant)
        self.assertEqual(fl2va_model.value.args[0].value, "fl2va_model")

        # The subtraction is exact: 37 accepted - 6 deliberately not forwarded = 31 + the
        # derived fl2va_model = the target's 32 parameters.
        self.assertEqual(set(accepted) - set(forwarded), set(NOT_FORWARDED))
        self.assertIn("bulk_randomize_seeds", accepted)
        self.assertNotIn("bulk_randomize_seeds", forwarded)

    def test_the_ref2va_render_handoff_is_unchanged(self):
        """The pinned Ref2VA call shape must not gain the FL2VA-only member."""
        tree = host_tree()
        call = fl2va_render_calls(tree)[0]
        # The FL2VA-only member never appears as an explicit keyword of the shared call.
        self.assertNotIn("applied_guide_frames", keyword_names(call))
        # It is injected in exactly one place: the FL2VA dispatch's ``dict(render_inputs, ...)``.
        self.assertEqual(fl2va_handoff_keys(tree), ["applied_guide_frames"])


class Fl2vaDispatchTests(unittest.TestCase):
    """A7.a / A7.b / A1 and the fail-closed handoff, through the real renderer."""

    def _standin(self, generation_mode="fl2va", **kwargs):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        host = host_standin.standin_host(directory.name, generation_mode=generation_mode, **kwargs)
        self.addCleanup(host.close)
        # The adapter reaches the renderer through the instance, exactly as the node class does;
        # the extracted ``_extend_fl2va`` is a plain function, so the instance supplies ``self``.
        host.instance._extend_fl2va = lambda **kwargs: host.fl2va_renderer(host.instance, **kwargs)
        return host

    def _observe_adapter(self, host, boundary=None):
        """Replace the dispatched FL2VA adapter symbol with a recorder that calls it through.

        The orchestrator dispatches the FL2VA boundary selected from the mode value, so the
        recorded call is the real dispatch; ``boundary`` may substitute a tampering wrapper,
        which is still the only wrapper - the real ``_extend_fl2va`` receives the call.
        """
        adapter = host.enhancement[FL2VA_ADAPTER_NAME]
        recorder = RecordingAdapter(adapter) if boundary is None else boundary
        host.enhancement[FL2VA_ADAPTER_NAME] = recorder
        return recorder

    # -- scenario 7 ----------------------------------------------------------------
    def test_the_dispatch_is_a_pure_function_of_the_generation_mode(self):
        # The manifest half: one lazy two-outcome conditional at the enabled call site, so an
        # FL2VA pass reads only the FL2VA cache state and every other value keeps the
        # existing Ref2VA read.
        tree = host_tree()
        extend = method_node(tree, "MiniMaxH3Extender", "extend")
        call = call_nodes(extend, "_extend_enhanced")[0]
        manifest = next(
            keyword.value for keyword in call.keywords if keyword.arg == "manifest"
        )
        self.assertIsInstance(manifest, ast.IfExp, "the manifest choice must be one conditional")
        self.assertIsInstance(manifest.test, ast.Compare)
        self.assertIsInstance(manifest.test.left, ast.Name)
        self.assertEqual(manifest.test.left.id, "generation_mode")
        self.assertIsInstance(manifest.test.comparators[0], ast.Constant)
        self.assertEqual(manifest.test.comparators[0].value, "fl2va")

        def state_reads(node):
            return {
                called_name(child)
                for child in ast.walk(node)
                if isinstance(child, ast.Call)
            }

        self.assertIn("fl2va_cache_state", state_reads(manifest.body))
        self.assertNotIn("_ref2va_cache_state", state_reads(manifest.body))
        self.assertIn("_ref2va_cache_state", state_reads(manifest.orelse))
        self.assertNotIn("fl2va_cache_state", state_reads(manifest.orelse))

        # The renderer half: one pure selector with exactly two outcomes, and an unknown or
        # blank value can only behave as Ref2VA (today's behaviour), never as FL2VA.
        host = self._standin()
        namespace = host.enhancement
        namespace["_run_ref2va_independent"] = host.ref2va_renderer
        mode = namespace["_enhanced_mode"]
        renderer = namespace["_enhanced_mode_renderer"]
        for value in ("fl2va", "FL2VA", " fl2va "):
            self.assertEqual(mode(value), "fl2va")
        for value in ("ref2va", "", "   ", None, "unknown", "FL2VA2"):
            self.assertEqual(mode(value), "ref2va", f"{value!r} must behave as Ref2VA")
        self.assertIs(renderer("fl2va"), namespace[FL2VA_ADAPTER_NAME])
        self.assertIs(renderer("ref2va"), host.ref2va_renderer)
        self.assertIs(renderer(mode("unexpected")), host.ref2va_renderer)

    # -- scenario 1 / A7.a ---------------------------------------------------------
    def test_fl2va_dispatch_uses_fl2va_renderer_with_dormant_motion(self):
        host = self._standin()
        renderer = self._observe_adapter(host)
        host.seed_cached_clip("clip_2")
        record = seed_fl2va_record(host)

        # A dormant Motion Context flag is admitted by the FL2VA scope gate, never refused.
        self.assertIsNone(
            host.scope_error(
                mode="review_first",
                generation_mode="fl2va",
                motion_context=True,
                run_mode="full_batch",
                prompt_pack_connected=False,
                first_source=False,
                continue_existing_video=False,
                latent_refine=False,
            )
        )

        outcome = host.run(
            approval=fx.approval_carrier(record.record_identity),
            generation_mode="fl2va",
            motion_context=True,
            renderer=renderer,
        )

        self.assertTrue(outcome.rendered, outcome.error)
        self.assertEqual(outcome.error, "")
        self.assertEqual(outcome.conditioner_calls, 1, "clip 2's cached peer was resampled")
        self.assertEqual(outcome.sampler_calls, 1)
        self.assertEqual(host.ref2va_renderer.calls, [], "the Ref2VA renderer was invoked")

        # The dispatch call site handed the adapter every declared member, unadapted.
        self.assertEqual(len(renderer.records), 1)
        self.assertEqual(
            set(renderer.records[0]["keywords"]),
            set(adapter_parameters(host_tree())),
        )

        # The real FL2VA conditioning seam received the approved text and the merged indices.
        conditioned = host.conditioner.calls[0]
        self.assertEqual(conditioned.prompt, approved_text("clip_1"))
        self.assertEqual(conditioned.frame_count, fx.EXPECTED_FRAME_COUNTS["clip_1"])
        self.assertEqual(conditioned.frame_count, 362)
        self.assertEqual(conditioned.guide_indices, (114, 131, 264))
        self.assertTrue(conditioned.first_present and conditioned.last_present)

        # Clip 2 stays cached: it is not conditioned and not sampled in this control.
        self.assertEqual([call.prompt for call in host.conditioner.calls], [approved_text("clip_1")])

        # The FL2VA manifest was the store under the render; its shape was observed.
        self.assertEqual(host.fl2va_store.manifest["build"], host_standin.FL2VA_MANIFEST_BUILD)
        self.assertEqual(set(host.fl2va_store.segment_ids()), {"clip_1", "clip_2"})

    # -- scenario 3 / A1 -----------------------------------------------------------
    def test_the_a1_roster_keeps_its_ordinals_through_the_fl2va_dispatch(self):
        host = self._standin()
        renderer = self._observe_adapter(host)
        record = seed_fl2va_record(host)
        outcome = host.run(
            approval=fx.approval_carrier(record.record_identity),
            generation_mode="fl2va",
            motion_context=False,
            renderer=renderer,
        )

        self.assertTrue(outcome.rendered, outcome.error)
        self.assertEqual(outcome.sampler_calls, 2)
        self.assertEqual(
            [call.prompt for call in host.conditioner.calls],
            [approved_text("clip_1"), approved_text("clip_2")],
        )
        first, second = host.conditioner.calls
        # Card order is the conditioning order; each clip keeps its own First/Last ordinal.
        self.assertTrue(first.first_present)
        self.assertTrue(first.last_present)
        self.assertFalse(second.first_present)
        self.assertTrue(second.last_present)
        self.assertEqual(first.guide_indices, (114, 131, 264))
        self.assertEqual(second.guide_indices, (60, 96))
        # The shared image is never re-read by the render itself: no reference byte load.
        self.assertEqual(outcome.image_loads, ())

    # -- R1-B1: the prepared request carries the clip card imagery -------------------
    def test_a_prepared_fl2va_scene_attaches_first_last_and_three_guides(self):
        """A real Prepare sends the five role images once each, each labelled by role.

        The clip card's First/Last/guide images live on the clip payload and never in the
        shared reference strip, so the reproduction this oracle closes is a Prepare whose
        request carried zero ``image_url`` parts while the review text asked the provider to
        place images it had never been shown.
        """
        images = {
            name: fx.image_descriptor(
                name, b"\x89PNG\r\n\x1a\nFL2VA-ATTACH-" + name.encode("ascii")
            )
            for name in ("first", "last", "g1", "g2", "g3")
        }
        clips = fx.fl2va_clips("both")[:1]
        clips[0]["first_frame"] = images["first"]
        clips[0]["last_frame"] = images["last"]
        for row, name in zip(clips[0]["guides"], ("g1", "g2", "g3")):
            row["frame"] = images[name]

        def responder(url, headers, body, timeout):
            match = re.search(
                r'Request marker: request_id=([^\\"\s]+)', bytes(body).decode("utf-8")
            )
            if match is None:
                raise AssertionError("the FL2VA request carried no request marker")
            return 200, fx.fl2va_answer(
                (
                    {
                        "clip_id": "clip_1",
                        "description": A5II_CLIP_1_TEXT,
                        "soundscape": "",
                        "music": "",
                        "guide_frames": {"g2": 131, "g3": 264},
                    },
                ),
                request_id=match.group(1),
            )

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        transport = fx.FakeTransport(responder=responder)
        host = host_standin.standin_host(
            directory.name, clips=clips, transport=transport
        )
        self.addCleanup(host.close)
        host.instance._extend_fl2va = lambda **kwargs: host.fl2va_renderer(
            host.instance, **kwargs
        )
        carrier = fl2va_action_carrier(
            host, host.clips, kind="prepare", nonce="attach-prepare-1", revision=0
        )
        outcome = host.run(
            action="prepare",
            approval=carrier,
            generation_mode="fl2va",
            clips=host.clips,
            transport=transport,
            image_loader=fx.LoaderSpy.from_images(images),
        )
        self.assertEqual(outcome.kind, "blocked", outcome.error)
        self.assertIn("Prompt enhancement ready", outcome.status)
        self.assertEqual(len(transport.calls), 1, "the Prepare did not spend its one call")

        payload = json.loads(transport.calls[0].body.decode("utf-8"))
        parts = payload["messages"][1]["content"]
        image_parts = [part for part in parts if part["type"] == "image_url"]
        self.assertEqual(len(image_parts), 5, "the clip card imagery never reached the wire")
        self.assertEqual(
            [
                part["text"]
                for part in parts
                if part["type"] == "text" and part["text"].startswith("Attached image ")
            ],
            [
                "Attached image first_1:",
                "Attached image last_1:",
                "Attached image guide_1_1:",
                "Attached image guide_1_2:",
                "Attached image guide_1_3:",
            ],
        )
        urls = [part["image_url"]["url"] for part in image_parts]
        self.assertEqual(
            urls,
            [
                "data:image/png;base64,"
                + base64.b64encode(images[name].data).decode("ascii")
                for name in ("first", "last", "g1", "g2", "g3")
            ],
        )
        self.assertEqual(len(set(urls)), 5, "an image was attached more than once")

        text = parts[0]["text"]
        # First/Last keep the clip's native picture ordinals; each guide names its own image.
        self.assertIn("picture_slots=1,2", text)
        self.assertIn("picture_images=Picture 1=first_1, Picture 2=last_1", text)
        self.assertIn(
            "guides=id=g1 token=[G1] mode=fixed; id=g2 token=[G2] mode=pe; "
            "id=g3 token=[G3] mode=pe",
            text,
        )
        self.assertIn(
            "guide_images=[G1]=guide_1_1, [G2]=guide_1_2, [G3]=guide_1_3", text
        )
        # A guide never invents a picture ordinal the provider could write as a tag.
        self.assertNotIn("Picture 3", text)

    # -- scenario 2: the withdrawn fallback ----------------------------------------
    def test_the_enhanced_handoff_is_fail_closed(self):
        cases = (
            ("missing approved prompt", {"drop_prompt_for": "clip_1"}, "clip_1"),
            ("missing applied guide index", {"drop_guide_for": ("clip_1", "g3")}, "g3"),
        )
        for label, tamper, named in cases:
            with self.subTest(label):
                host = self._standin()
                host.seed_cached_clip("clip_2")
                record = seed_fl2va_record(host)
                renderer = TamperingRenderer(
                    host.enhancement[FL2VA_ADAPTER_NAME], **tamper
                )
                self._observe_adapter(host, renderer)
                record_path = pe.fl2va_record_path(host.cache_root, host.owner)
                before = record_path.read_bytes()

                outcome = host.run(
                    approval=fx.approval_carrier(record.record_identity),
                    generation_mode="fl2va",
                )

                self.assertEqual(outcome.kind, "error", outcome.kind)
                self.assertIn(named, outcome.error)
                self.assertEqual(outcome.conditioner_calls, 0, "conditioning ran before the refusal")
                self.assertEqual(outcome.sampler_calls, 0, "sampling ran before the refusal")
                self.assertEqual(host.fl2va_store.writes, [], "the refusal wrote a cache manifest")
                self.assertEqual(host.fl2va_store.syncs, 0, "the refusal touched the cache")
                self.assertEqual(record_path.read_bytes(), before)

    # -- scenario 4 / A7.b ---------------------------------------------------------
    def test_cross_mode_approval_replay_is_refused(self):
        # (a) An FL2VA approval presented on the Ref2VA path.
        host = self._standin()
        record = seed_fl2va_record(host)
        record_path = pe.fl2va_record_path(host.cache_root, host.owner)
        before = record_path.read_bytes()
        revision = pe.read_fl2va_record(host.cache_root, host.owner).head_revision

        outcome = host.run(
            approval=fx.approval_carrier(record.record_identity), generation_mode="ref2va"
        )

        self.assertEqual(outcome.kind, "error", outcome.kind)
        self.assertIn("other generation mode", outcome.error)
        self.assertEqual(outcome.transport_calls, 0)
        self.assertEqual(outcome.renderer_records, ())
        self.assertEqual(outcome.conditioner_calls, 0)
        self.assertEqual(outcome.sampler_calls, 0)
        self.assertIsNone(outcome.record_identity, "the refusal wrote a Ref2VA proposal")
        self.assertEqual(record_path.read_bytes(), before, "the FL2VA record was rewritten")
        self.assertEqual(
            pe.read_fl2va_record(host.cache_root, host.owner).head_revision, revision
        )

        # (b) A Ref2VA approval presented on the FL2VA path (the mirror).
        mirror = self._standin()
        proposal = write_ref2va_proposal(mirror)
        ref2va_path = pe.proposal_root(mirror.cache_root) / (
            pe.record_stem(mirror.owner) + ".json"
        )
        ref2va_bytes = ref2va_path.read_bytes()
        outcome = mirror.run(
            approval=fx.approval_carrier(proposal.identity), generation_mode="fl2va"
        )

        self.assertEqual(outcome.kind, "error", outcome.kind)
        self.assertIn("other generation mode", outcome.error)
        self.assertEqual(outcome.transport_calls, 0)
        self.assertEqual(outcome.conditioner_calls, 0)
        self.assertEqual(outcome.sampler_calls, 0)
        self.assertEqual(ref2va_path.read_bytes(), ref2va_bytes, "the refusal wrote a proposal")
        self.assertFalse(
            pe.fl2va_record_path(mirror.cache_root, mirror.owner).exists(),
            "the refused replay created an FL2VA record",
        )

        # (c) The positive control: a matching same-mode identity is admitted and renders.
        admitted = seed_fl2va_record(mirror)
        renderer = self._observe_adapter(mirror)
        outcome = mirror.run(
            approval=fx.approval_carrier(admitted.record_identity),
            generation_mode="fl2va",
            renderer=renderer,
        )
        self.assertTrue(outcome.rendered, outcome.error)
        self.assertEqual(outcome.sampler_calls, len(mirror.clips))

    # -- scenario 6: the blocked pass carries the FL2VA cache sets -----------------
    def test_a_blocked_fl2va_pass_reports_the_fl2va_cache_sets(self):
        host = self._standin()
        manifest = {
            "build": host_standin.FL2VA_MANIFEST_BUILD,
            "segments": [
                {"clip_id": "clip_1", "computed": True, "validated": False},
                {"clip_id": "clip_2", "computed": False, "validated": True},
                {"clip_id": "clip_3", "computed": False, "validated": False},
            ],
        }
        before = json.dumps(manifest, sort_keys=True)

        fields = host.enhancement["_enhancement_cache_fields"](manifest)
        self.assertEqual(fields["cached_clip_ids"], ["clip_1", "clip_2", "clip_3"])
        self.assertEqual(fields["validated_clip_ids"], ["clip_2"])
        self.assertEqual(fields["computed_clip_ids"], ["clip_1"])
        self.assertEqual(fields["computed_indices"], [])

        state = host.enhancement["_enhancement_base_state"](
            clips=host.clips, manifest=manifest, cached_count=3, validated_count=1
        )
        self.assertEqual(state["computed_clip_ids"], ["clip_1"])
        self.assertEqual(state["validated_clip_ids"], ["clip_2"])
        self.assertEqual(json.dumps(manifest, sort_keys=True), before)


# ---------------------------------------------------------------------------
# CA-03 step 07: provenance-gated computed reuse, the versioned per-clip digest
# and the authoritative applied-frame commit
# ---------------------------------------------------------------------------
#
# ``fl2va_engine`` imports torch/comfy, so every definition these oracles exercise is
# AST-extracted from the real file into a namespace whose relative
# ``motion_context_disk`` imports resolve to a stdlib-only module (the same seam the
# suite already uses for ``ref2va_independent`` and ``extender``).  Nothing is
# re-implemented: the digest membership, the class table, the migration and the atomic
# descriptor write are the product's own functions.

ENGINE_PKG = "ca03_fl2va_engine_host"

#: The real ``fl2va_engine`` definitions these oracles execute.
FL2VA_ENGINE_SYMBOLS = (
    "cache_owner_id",
    "_fl2va_canonical_json",
    "_fl2va_canonical_values",
    "_fl2va_unknown_identity",
    "_fl2va_identity",
    "_fl2va_asset_identity",
    "_fl2va_provenance_member",
    "_fl2va_migration_marker",
    "_fl2va_applied_frames",
    "fl2va_clip_reuse_digest",
    "provenance_block",
    "provenance_origin",
    "provenance_matches",
    "fl2va_plan_reusable",
    "ensure_provenance_migration",
    "sync_fl2va_manifest",
    "set_fl2va_clip_guide_frames",
    "store_fl2va_segment",
)

#: The versioned constants those definitions read.
FL2VA_ENGINE_CONSTANTS = (
    "FL2VA_PROVENANCE_SCHEMA",
    "FL2VA_PROVENANCE_ORIGINS",
    "FL2VA_REUSE_DIGEST_SCHEMA",
    "PROVENANCE_MIGRATION_KEY",
    "FPS",
)

#: The mutation-bearing writers that must route their descriptor write through
#: ``sync_fl2va_manifest`` (so the one-time migration always completes first).
PROVENANCE_WRITERS = (
    "store_fl2va_segment",
    "set_fl2va_clip_guide_frames",
    "cache_full_batch_fl2va_plan",
    "set_fl2va_validation",
    "drop_fl2va_cached_ids",
)


def engine_module_tree():
    return ast.parse((ROOT / "fl2va_engine.py").read_text(encoding="utf-8"))


def engine_function_node(tree, name):
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"fl2va_engine.py does not define {name}()")


def _engine_namespace():
    """Exec the extracted fl2va_engine definitions against the fake disk module."""
    tree = engine_module_tree()
    nodes = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in FL2VA_ENGINE_SYMBOLS
    ]
    missing = set(FL2VA_ENGINE_SYMBOLS) - {node.name for node in nodes}
    if missing:
        raise AssertionError(f"fl2va_engine.py is missing the helper(s): {sorted(missing)}")
    assignments = [
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id in FL2VA_ENGINE_CONSTANTS
            for target in node.targets
        )
    ]
    namespace = {
        "__name__": ENGINE_PKG + ".fl2va_engine",
        "__package__": ENGINE_PKG,
        "Mapping": Mapping,
        "Path": Path,
        "hashlib": hashlib,
        "json": json,
        "time": time,
        "uuid": uuid,
        # The persistence collaborators ``fl2va_engine`` would import; the oracles below
        # bind them to the temporary-root writer so the real code path runs end to end.
        "_cleanup_plan_video_cache": lambda data_path, wanted_clip_ids: None,
        "_invalidate_plan_video_cache": lambda data_path, clip_id: None,
        "_invalidate_derived_preview": lambda data_path, manifest: dict(manifest),
        "compact_fl2va_cache": lambda owner_id, force=False: (None, {}),
    }
    exec(
        compile(
            ast.Module(body=list(assignments) + list(nodes), type_ignores=[]),
            "fl2va_engine.py",
            "exec",
        ),
        namespace,
    )
    return namespace


class Fl2vaEngineHarness:
    """The real FL2VA provenance helpers over a temporary manifest root.

    A stdlib-only ``motion_context_disk`` stand-in writes the manifest with the real atomic
    discipline (temp file plus ``os.replace``) inside ``tmp_path`` and records every atomic
    write, so the same-atomic-write, ordering and torn-write oracles inspect the bytes an
    operator would read back.
    """

    owner = "ca03-step07-owner"

    def __init__(self, tmp_path):
        self.root = Path(tmp_path).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.data_path = self.root / "chain.h3cache"
        self.manifest_path = self.root / "chain.json"
        self.writes = []
        self.fail_on_write = None
        self.manifest = self.empty_manifest()
        self.package = types.ModuleType(ENGINE_PKG)
        self.package.__path__ = []
        self.disk = types.ModuleType(ENGINE_PKG + ".motion_context_disk")
        for name in (
            "_manifest_for_first",
            "_load_manifest_from_paths",
            "_write_json_atomic",
            "_safe_name",
            "_final_frame_count",
            "_append_segment",
            "_make_handle",
            "_proxy_at",
            "_cache_size_mb",
        ):
            setattr(self.disk, name, getattr(self, name))
        sys.modules[ENGINE_PKG] = self.package
        sys.modules[ENGINE_PKG + ".motion_context_disk"] = self.disk
        self.namespace = _engine_namespace()

    def cleanup(self):
        for name in (
            ENGINE_PKG + ".fl2va_engine",
            ENGINE_PKG + ".motion_context_disk",
            ENGINE_PKG,
        ):
            sys.modules.pop(name, None)

    # -- state ---------------------------------------------------------------------
    @staticmethod
    def empty_manifest():
        return {
            "version": 1,
            "build": "fl2va-independent-cache-v1",
            "segments": [],
            "geometry": None,
            "final_frame_count": 0,
            "updated_at": 0.0,
        }

    def reset(self, segments=(), *, marker=False):
        self.manifest = self.empty_manifest()
        self.manifest["segments"] = [copy.deepcopy(segment) for segment in segments]
        if marker:
            self.manifest["provenance_migration"] = 1
        self.writes = []
        self.fail_on_write = None
        self._persist(self.manifest)
        return self

    def _persist(self, payload):
        self.manifest = copy.deepcopy(payload)
        self.manifest_path.write_text(
            json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8"
        )
        return payload

    def persisted(self):
        return json.loads(self.manifest_path.read_text(encoding="utf-8"))

    def payloads(self):
        return [payload for _path, payload in self.writes]

    def clip_ids(self):
        return [
            str(segment.get("clip_id") or "")
            for segment in self.manifest.get("segments", [])
            if str(segment.get("clip_id") or "")
        ]

    def segment(self, clip_id):
        return next(
            (
                dict(segment)
                for segment in self.manifest.get("segments", [])
                if str(segment.get("clip_id") or "") == str(clip_id)
            ),
            None,
        )

    # -- the fake motion_context_disk surface --------------------------------------
    def _manifest_for_first(self, owner_id, fps):
        return self.data_path, self.manifest_path, copy.deepcopy(self.manifest)

    def _load_manifest_from_paths(self, data_path, manifest_path):
        return copy.deepcopy(self.manifest)

    def _write_json_atomic(self, path, payload):
        if self.fail_on_write is not None and len(self.writes) + 1 >= self.fail_on_write:
            raise OSError("simulated failed atomic manifest write")
        self.writes.append((str(path), copy.deepcopy(payload)))
        self._persist(payload)
        return None

    @staticmethod
    def _safe_name(value):
        return str(value or "").strip() or "h3_chain"

    @staticmethod
    def _final_frame_count(segments):
        return sum(int(segment.get("frames", 0) or 0) for segment in segments or ())

    @staticmethod
    def _append_segment(
        data_path, samples, *, index, trim_frames=0, validated=False, manifest=None
    ):
        return (
            {"frames": 24, "validated": bool(validated)},
            {"width": 896, "height": 576},
        )

    @staticmethod
    def _make_handle(
        data_path, manifest_path, manifest, run_mode, *, stop=False, status="", next_index=0
    ):
        return {"status": status, "next_index": int(next_index)}

    @staticmethod
    def _proxy_at(data_path, manifest, pos):
        return {"pos": int(pos)}

    @staticmethod
    def _cache_size_mb(*args, **kwargs):
        return 0.0

    # -- the extracted definitions -------------------------------------------------
    def digest(self, **overrides):
        return self.namespace["fl2va_clip_reuse_digest"](**digest_terms(**overrides))

    def origin(self, desc, *, manifest=None):
        return self.namespace["provenance_origin"](
            desc, manifest=self.manifest if manifest is None else manifest
        )

    def reusable(self, desc, expected_digest, *, manifest=None):
        return self.namespace["fl2va_plan_reusable"](
            desc,
            manifest=self.manifest if manifest is None else manifest,
            expected_digest=expected_digest,
        )

    def block(self, origin, digest=None):
        return self.namespace["provenance_block"](origin=origin, digest=digest)

    def migrate(self):
        return self.namespace["ensure_provenance_migration"](self.owner)

    def sync(self, clip_ids=None):
        return self.namespace["sync_fl2va_manifest"](
            self.owner, FPS, list(self.clip_ids() if clip_ids is None else clip_ids)
        )

    def store(self, clip_id, *, index=0, provenance=None, applied_guides=None, seed=7):
        return self.namespace["store_fl2va_segment"](
            self.owner,
            FPS,
            self.clip_ids(),
            int(index),
            str(clip_id),
            {"sample": clip_id},
            dependency_meta={"first_source": "manual"},
            computed=True,
            generation_seed=int(seed),
            provenance=provenance,
            applied_guides=applied_guides,
        )

    def set_applied(self, clip_id, rows):
        return self.namespace["set_fl2va_clip_guide_frames"](
            self.owner, str(clip_id), rows
        )


def digest_terms(**overrides):
    """The A5 reuse fixture expressed as the digest's exact member set."""
    images = fx.SYNTHETIC_IMAGES
    terms = dict(
        final_text=fx.REUSE_TEXT,
        first_asset=images["A"].asset_id,
        last_asset=images["A"].asset_id,
        guide_rows=[
            ["g1", images["A"].asset_id, 114],
            ["g2", images["B"].asset_id, 131],
            ["g3", images["C"].asset_id, 264],
        ],
        frame_count=362,
        fps=FPS,
        width=896,
        height=576,
        seed=fx.REUSE_SEED,
        loras=[],
        sigmas=[1.0, 0.0],
        steps=4,
        sampler_name="euler",
        scheduler="simple",
        denoise=1.0,
        model_identity="standin-h3-fl2va-model",
        encoder_identity="standin-h3-clip",
        vae_identity="standin-h3-vae",
    )
    terms.update(overrides)
    return terms


def applied_guide_rows(indices):
    """``{guide_id: {image_id, frame_idx}}`` for the fixture's movable rows."""
    return {
        guide_id: {"image_id": content_id(f"applied-{guide_id}"), "frame_idx": int(index)}
        for guide_id, index in indices.items()
    }


class Fl2vaReuseDecisionCase(unittest.TestCase):
    """Shared fixture: the real FL2VA renderer over the stand-in's in-memory manifest."""

    def setUp(self):
        host_dir = tempfile.TemporaryDirectory()
        self.addCleanup(host_dir.cleanup)
        self.host = host_standin.standin_host(host_dir.name)
        self.addCleanup(self.host.close)

    @property
    def engine(self):
        """The engine seam, built only by the oracles that assert on it directly."""
        if getattr(self, "_engine", None) is None:
            engine_dir = tempfile.TemporaryDirectory()
            self.addCleanup(engine_dir.cleanup)
            self._engine = Fl2vaEngineHarness(engine_dir.name)
            self.addCleanup(self._engine.cleanup)
        return self._engine

    # -- the A5 roster -------------------------------------------------------------
    def clips(self):
        """The A5 reuse clip (362 frames, Fixed 114, movable 131/264) plus its peer."""
        reuse = fx.fl2va_reuse_fixture()["clip"]
        peer = fx.fl2va_clips("both")[1]
        return fx.jsonable_clips([reuse, peer])

    def texts(self):
        return {"clip_1": fx.REUSE_TEXT, "clip_2": "Peer clip text."}

    def applied(self, clips, *, texts=None, indices=None):
        """The approved text and resolved movable indices the enhanced handoff supplies."""
        prompts = {}
        frames = {}
        for clip in clips:
            clip_id = str(clip["id"])
            prompts[clip_id] = str(
                (texts or {}).get(clip_id, f"Approved synthetic text for {clip_id}.")
            )
            rows = {}
            for row in clip.get("guides") or ():
                if str(row.get("timing_mode") or "") != "pe":
                    continue
                guide_id = str(row.get("guide_id") or "")
                rows[guide_id] = int(
                    (indices or {}).get((clip_id, guide_id), row.get("frame_idx") or 0)
                )
            frames[clip_id] = rows
        return prompts, frames

    def render(self, clips, *, texts=None, indices=None, enhancement_active=True):
        """Drive the real ``MiniMaxH3Extender._extend_fl2va`` for one execution."""
        prompts, frames = self.applied(clips, texts=texts, indices=indices)
        kwargs = self.host.render_inputs()
        kwargs.update(
            {
                "owner": self.host.owner,
                "clips": copy.deepcopy(clips),
                "active_prompt_pack_signature": "",
                "prompt_pack_imported": False,
                "external_prompt_pack": None,
                "applied_prompts": prompts,
                "applied_guide_frames": frames,
                "enhancement_active": bool(enhancement_active),
                "resolved_refs": (),
            }
        )
        return self.host.fl2va_renderer(
            self.host.instance, **self.host.adapt_fl2va_render_kwargs(kwargs)
        )

    def clear(self):
        self.host.conditioner.calls.clear()
        self.host.sampler.calls.clear()
        self.host.progress.calls.clear()

    def stored(self, clip_id):
        return next(
            (
                dict(segment)
                for segment in self.host.fl2va_store.manifest.get("segments", [])
                if str(segment.get("clip_id") or "") == str(clip_id)
            ),
            None,
        )


class Fl2vaReuseDigestTests(Fl2vaReuseDecisionCase):
    """A5(i) and A5(i.b): the digest covers every conditioning and sampling input."""

    def test_reuse_digest_covers_non_text_inputs(self):
        """A5(i): three non-text variants each miss; the peer reuses.

        A prompt-only digest would pass all three variants: the approved text ``T`` and the
        resolved indices 131/264 are byte-identical in every variant, so only a digest that
        also covers the role-bound asset content, the effective seed and the guide image
        identities can tell them apart.  Each variant therefore samples exactly once and the
        unchanged 192-frame peer reuses.
        """
        clips = self.clips()
        variants = {
            # The g2 guide image bytes change; text and indices are untouched.
            "guide image": lambda rows: rows[0]["guides"][1].__setitem__(
                "frame", {"id": content_id("reuse-guide-D")}
            ),
            # The effective seed changes.
            "effective seed": lambda rows: rows[0].__setitem__(
                "seed", fx.REUSE_SEED + 1
            ),
            # A role-bound peer image (the Last anchor, shared with the peer clip) changes.
            "role-bound peer image": lambda rows: rows[0].__setitem__(
                "last_frame", {"id": content_id("reuse-peer-D")}
            ),
        }

        self.render(clips, texts=self.texts())
        self.assertEqual(len(self.host.sampler.calls), 2, "the bootstrap sampled both clips")

        for label, mutate in variants.items():
            with self.subTest(variant=label):
                self.clear()
                current = copy.deepcopy(clips)
                mutate(current)
                self.render(current, texts=self.texts())

                # The variant clip misses: exactly one sample, one conditioning.
                self.assertEqual(
                    len(self.host.sampler.calls), 1, f"{label} reused the old clip"
                )
                self.assertEqual(len(self.host.conditioner.calls), 1)
                conditioned = self.host.conditioner.calls[0]
                self.assertEqual(conditioned.prompt, fx.REUSE_TEXT)
                self.assertEqual(conditioned.frame_count, 362)
                self.assertEqual(conditioned.guide_indices, (114, 131, 264))
                # The unchanged peer clip (192 frames) reuses: it is not conditioned and
                # not sampled, and the one sample belongs to clip 1.
                self.assertEqual(self.host.sampler.calls[0].seed, expect_seed(label))
                self.assertEqual(self.stored("clip_2")["guide_frames"]["g2"]["frame_idx"], 96)
                self.assertEqual(
                    len(self.host.fl2va_store.manifest.get("segments", [])), 2
                )

        # Every committed descriptor carries its provenance and its applied rows.
        for clip_id in ("clip_1", "clip_2"):
            self.assertIn("provenance", self.stored(clip_id))
            self.assertIn("guide_frames", self.stored(clip_id))

    def test_reuse_digest_covers_index_with_prompt_only_stored_digest(self):
        """A5(i.b) plus the per-term isolation matrix (R1-B10).

        The exact-hit control comes first (same version, text, assets, seed and sampling
        terms: reuse with zero samples); then a stored descriptor driven against inputs
        differing **only** in the resolved guide index (131 -> 132) must miss, sample once
        and condition on 132.  The remaining included terms each get one isolating variant,
        so a term dropped from the digest makes exactly its own variant pass.  The
        prompt-only stored digest is a synthetic direct-seam state, not a reachable flow
        state: it proves that a prompt-only comparison would wrongly accept the changed
        inputs.
        """
        # -- direct seam: exact hit first, then one isolating variant per term ----------
        current = digest_terms()
        stored = self.engine.digest(**current)
        self.engine.reset(
            [
                {
                    "clip_id": "clip_1",
                    "index": 0,
                    "computed": True,
                    "validated": False,
                    "generation_seed": fx.REUSE_SEED,
                }
            ],
            marker=True,
        )
        self.engine.store(
            "clip_1",
            provenance=self.engine.block("enhanced", stored),
            applied_guides=applied_guide_rows({"g2": 131, "g3": 264}),
            seed=fx.REUSE_SEED,
        )
        descriptor = self.engine.segment("clip_1")
        # Exact hit: no term differs, so the stored digest equals the current one.
        self.assertTrue(self.engine.reusable(descriptor, self.engine.digest(**current)))

        # Index-only control: the stored digest differs from the current one **only** in
        # the ordered guide index term (131 -> 132).
        moved = copy.deepcopy(current)
        moved["guide_rows"][1][2] = 132
        self.assertFalse(
            self.engine.reusable(descriptor, self.engine.digest(**moved)),
            "an index-only change reused the stored descriptor",
        )

        # A prompt-only stored digest compares equal for the same text while the versioned
        # digest differs, so the decision misses.
        prompt_only = hashlib.sha256(fx.REUSE_TEXT.encode("utf-8")).hexdigest()
        self.engine.store(
            "clip_1",
            provenance=self.engine.block("enhanced", prompt_only),
            applied_guides=applied_guide_rows({"g2": 131, "g3": 264}),
        )
        prompt_descriptor = self.engine.segment("clip_1")
        self.assertFalse(
            self.engine.reusable(prompt_descriptor, self.engine.digest(**current)),
            "a prompt-only stored digest matched the versioned digest",
        )

        # One variant per other included term, each differing in exactly one member.
        variants = {
            "final text": digest_terms(final_text="T2"),
            "guide image bytes": digest_terms(
                guide_rows=[
                    ["g1", fx.SYNTHETIC_IMAGES["A"].asset_id, 114],
                    ["g2", content_id("isolation-guide-D"), 131],
                    ["g3", fx.SYNTHETIC_IMAGES["C"].asset_id, 264],
                ]
            ),
            "role-bound peer image": digest_terms(last_asset=content_id("isolation-peer-D")),
            "effective seed": digest_terms(seed=fx.REUSE_SEED + 1),
            "aligned frame count": digest_terms(frame_count=192),
            "fps": digest_terms(fps=30.0),
            "resolved width": digest_terms(width=1280),
            "resolved height": digest_terms(height=720),
            "effective LoRAs": digest_terms(
                loras=[{"name": "synthetic-lora.safetensors", "strength": 0.5}]
            ),
            "sigmas": digest_terms(sigmas=[0.9, 0.1]),
            "sampling steps": digest_terms(steps=8),
            "sampler": digest_terms(sampler_name="dpmpp_2m"),
            "scheduler": digest_terms(scheduler="normal"),
            "denoise": digest_terms(denoise=0.9),
            "model identity": digest_terms(model_identity="another-model"),
            "encoder identity": digest_terms(encoder_identity="another-clip"),
            "vae identity": digest_terms(vae_identity="another-vae"),
        }
        for label, terms in variants.items():
            with self.subTest(term=label):
                self.assertNotEqual(self.engine.digest(**terms), stored)
                self.assertFalse(
                    self.engine.reusable(descriptor, self.engine.digest(**terms)),
                    f"the {label} term is not in the digest",
                )

        # -- computed decision: exact hit reuses, the index-only change samples ----------
        clips = self.clips()
        self.render(clips, texts=self.texts())
        self.assertEqual(len(self.host.sampler.calls), 2)

        self.clear()
        self.render(clips, texts=self.texts())
        self.assertEqual(len(self.host.sampler.calls), 0, "an exact hit sampled again")
        self.assertEqual(len(self.host.conditioner.calls), 0)

        self.clear()
        self.render(clips, texts=self.texts(), indices={("clip_1", "g2"): 132})
        self.assertEqual(len(self.host.sampler.calls), 1, "the index-only change reused")
        self.assertEqual(len(self.host.conditioner.calls), 1)
        self.assertEqual(self.host.conditioner.calls[0].guide_indices, (114, 132, 264))
        self.assertEqual(self.host.conditioner.calls[0].prompt, fx.REUSE_TEXT)
        self.assertEqual(self.host.sampler.calls[0].seed, fx.REUSE_SEED)

    def test_unknown_participant_identity_is_a_miss(self):
        """Scenario 8: an unavailable identity never matches, and neither does another."""
        unknown = dict(model_identity=None, encoder_identity=None, vae_identity=None)
        first = self.engine.digest(**digest_terms(**unknown))
        second = self.engine.digest(**digest_terms(**unknown))
        self.assertNotEqual(
            first, second, "two unknown identities produced the same digest sentinel"
        )
        known = self.engine.digest(**digest_terms())
        self.engine.reset(
            [
                {
                    "clip_id": "clip_1",
                    "index": 0,
                    "computed": True,
                    "validated": False,
                    "generation_seed": fx.REUSE_SEED,
                }
            ],
            marker=True,
        )
        self.engine.store(
            "clip_1",
            provenance=self.engine.block("enhanced", known),
            applied_guides=applied_guide_rows({"g2": 131, "g3": 264}),
        )
        self.assertFalse(self.engine.reusable(self.engine.segment("clip_1"), first))
        self.assertTrue(self.engine.reusable(self.engine.segment("clip_1"), known))


# R1-B5 - a participant identity must never alias a different participant across a restart
# ---------------------------------------------------------------------------------------
#
# The reuse digest hashes the three participant identity strings, and a digest is persisted
# and compared by a *later* process.  An identity minted from process-local state therefore
# aliases: the second process numbers its first model ``object:1`` exactly like the first
# process did, so a stored digest matches a checkpoint that has since been replaced and the
# computed-reuse branch serves pixels sampled with weights the review never described.
#
# One "process lifetime" here is a fresh globals dict holding the real helper plus every
# module-level assignment it reads, extracted from ``extender.py``: a second lifetime shares
# no object, no counter and no registry entry with the first, exactly like a restart.  The
# digest itself is the product's own ``fl2va_clip_reuse_digest``.
PARTICIPANT_IDENTITY_NAME = "_fl2va_participant_identity"
PARTICIPANT_FUNCTION_NAMES = (
    "_fl2va_participant_marker_identity",
    PARTICIPANT_IDENTITY_NAME,
)
PARTICIPANT_STATE_PREFIX = "_FL2VA_PARTICIPANT_"


class ParticipantLifetime:
    """One simulated process lifetime of the participant-identity helper."""

    def __init__(self):
        tree = host_tree()
        nodes = [
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name in PARTICIPANT_FUNCTION_NAMES
        ]
        if not any(node.name == PARTICIPANT_IDENTITY_NAME for node in nodes):
            raise AssertionError(
                f"extender.py does not define {PARTICIPANT_IDENTITY_NAME}()"
            )
        state = [
            item
            for item in tree.body
            if isinstance(item, ast.Assign)
            and any(
                isinstance(target, ast.Name)
                and target.id.startswith(PARTICIPANT_STATE_PREFIX)
                for target in item.targets
            )
        ]
        self.namespace = {"json": json, "weakref": weakref}
        exec(
            compile(
                ast.Module(body=list(state) + nodes, type_ignores=[]),
                "extender.py",
                "exec",
            ),
            self.namespace,
        )

    def identity(self, value):
        return self.namespace[PARTICIPANT_IDENTITY_NAME](value)


class OpaqueParticipant:
    """A host object that carries no stable content identity of any kind."""

    def __init__(self, label):
        self.label = str(label)


class MarkedParticipant:
    """A host object whose loader attached the identity of the checkpoint it read."""

    def __init__(self, identity):
        self.content_identity = str(identity)


class Fl2vaParticipantRestartTests(Fl2vaReuseDecisionCase):
    """R1-B5: a participant identity must not alias a different participant after a restart."""

    def digest_for(self, lifetime, model, clip, vae):
        """The digest a process computes for these three participants and one fixed clip."""
        return self.engine.digest(
            **digest_terms(
                model_identity=lifetime.identity(model),
                encoder_identity=lifetime.identity(clip),
                vae_identity=lifetime.identity(vae),
            )
        )

    def test_a_replaced_participant_misses_after_a_process_restart(self):
        """R1-B5: two processes, two different participants, one digest.

        All other digest terms are byte-identical, so only the participant identities can tell
        the two executions apart.  A second process that numbers its first model ``object:1``
        again makes the two digests equal, and the stored checkpoint is reused through weights
        it never described.
        """
        before, after = ParticipantLifetime(), ParticipantLifetime()
        stored = self.digest_for(
            before,
            OpaqueParticipant("h3-model-A"),
            OpaqueParticipant("h3-clip-A"),
            OpaqueParticipant("h3-vae-A"),
        )
        restarted = self.digest_for(
            after,
            OpaqueParticipant("h3-model-B"),
            OpaqueParticipant("h3-clip-B"),
            OpaqueParticipant("h3-vae-B"),
        )
        self.assertNotEqual(
            restarted,
            stored,
            "a different model/encoder/VAE in a restarted process produced the stored "
            "digest, so the computed-reuse branch serves a checkpoint that no longer "
            "describes the weights",
        )

    def test_a_participant_with_a_content_identity_keeps_its_digest_across_a_restart(self):
        """The genuinely knowable case: the same content identity digests the same.

        The two lifetimes hold two distinct objects (a restart reloads the checkpoint), and
        each object carries the identity its loader computed for the file it read.  The
        identity must be *derived from that value*, not from a per-process counter, and the
        digest must therefore match so the checkpoint stays reusable.
        """
        before, after = ParticipantLifetime(), ParticipantLifetime()
        model = MarkedParticipant("sha256:h3-model-a")
        model_reloaded = MarkedParticipant("sha256:h3-model-a")
        first_identity = before.identity(model)
        self.assertEqual(first_identity, after.identity(model_reloaded))
        self.assertIn(
            "sha256:h3-model-a",
            str(first_identity),
            "the participant identity is not derived from the identity its loader supplied",
        )
        self.assertEqual(
            self.digest_for(
                before,
                model,
                MarkedParticipant("sha256:h3-clip-a"),
                MarkedParticipant("sha256:h3-vae-a"),
            ),
            self.digest_for(
                after,
                model_reloaded,
                MarkedParticipant("sha256:h3-clip-a"),
                MarkedParticipant("sha256:h3-vae-a"),
            ),
            "the same checkpoint lost its checkpoint reuse across a restart",
        )

    def test_different_knowable_participants_never_share_a_digest(self):
        """Two different checkpoints, each with a content identity, stay distinguishable."""
        before, after = ParticipantLifetime(), ParticipantLifetime()
        self.assertNotEqual(
            self.digest_for(
                before,
                MarkedParticipant("sha256:h3-model-a"),
                MarkedParticipant("sha256:h3-clip-a"),
                MarkedParticipant("sha256:h3-vae-a"),
            ),
            self.digest_for(
                after,
                MarkedParticipant("sha256:h3-model-b"),
                MarkedParticipant("sha256:h3-clip-b"),
                MarkedParticipant("sha256:h3-vae-b"),
            ),
            "two different content identities produced one digest across a restart",
        )

    def test_an_unknowable_identity_is_unknown_rather_than_a_process_token(self):
        """An object with no stable identity is unknown: it can only ever be a miss.

        This is the classification the finding requires: minting a per-process token would
        make two runs of the same unidentifiable participant compare equal, which is exactly
        the false reuse; returning unknown makes the clip a miss in every process.
        """
        before, after = ParticipantLifetime(), ParticipantLifetime()
        opaque = OpaqueParticipant("h3-model-A")
        self.assertIsNone(
            before.identity(opaque),
            "an object with no stable content identity was given an identity instead of "
            "being classified unknown",
        )
        self.assertNotEqual(
            self.digest_for(
                before,
                opaque,
                OpaqueParticipant("h3-clip-A"),
                OpaqueParticipant("h3-vae-A"),
            ),
            self.digest_for(
                after,
                OpaqueParticipant("h3-model-A"),
                OpaqueParticipant("h3-clip-A"),
                OpaqueParticipant("h3-vae-A"),
            ),
            "an unknown participant produced a matching digest across a restart",
        )

    def test_the_enhanced_render_digest_covers_the_three_participant_identities(self):
        """The renderer's own digest is what carries the identities (end-to-end seam).

        The stand-in's participants are plain values, so this is the stable-identity path:
        an unchanged participant reuses its checkpoint and each changed one misses.
        """
        clips = self.clips()
        self.render(clips, texts=self.texts())
        self.assertEqual(len(self.host.sampler.calls), 2, "the bootstrap sampled both clips")

        self.clear()
        self.render(clips, texts=self.texts())
        self.assertEqual(
            len(self.host.sampler.calls), 0, "an unchanged participant missed its checkpoint"
        )

        original_render_inputs = self.host.render_inputs

        def with_participant(key, value):
            """The render inputs with one participating value replaced."""

            def build():
                inputs = dict(original_render_inputs())
                if key == "fl2va_model":
                    inputs["kwargs"] = {
                        **dict(inputs.get("kwargs") or {}),
                        "fl2va_model": value,
                    }
                else:
                    inputs[key] = value
                return inputs

            return build

        for key, changed in (
            ("fl2va_model", "standin-h3-fl2va-model-B"),
            ("clip", "standin-h3-clip-B"),
            ("vae", "standin-h3-vae-B"),
        ):
            with self.subTest(participant=key):
                self.clear()
                try:
                    self.host.render_inputs = with_participant(key, changed)
                    self.render(clips, texts=self.texts())
                finally:
                    self.host.render_inputs = original_render_inputs
                self.assertEqual(
                    len(self.host.sampler.calls),
                    2,
                    f"a changed {key} reused the stored checkpoint",
                )


def expect_seed(label):
    """The effective seed the named variant samples with."""
    return fx.REUSE_SEED + 1 if label == "effective seed" else fx.REUSE_SEED


# ---------------------------------------------------------------------------------------
# A5(ii) - the composed cue text as the changed conditioning input (plan step 09, scenario 6)
# ---------------------------------------------------------------------------------------
#
# The provider returns the *same* content entries on both runs.  Only clip 1's Fixed guide
# moves (authored 131 -> 132), so the review's composed text changes its emitted cue
# ``[G1 @ 5.46 s]`` -> ``[G1 @ 5.50 s]`` while every other byte of the prompt is identical.
# The movable rows keep their indices (176/264), so the pair of composed prompts differs in
# exactly that one token, and the versioned digest sees the finished text as the model does.

A5II_FIXED_INDEX = 131
A5II_MOVED_FIXED_INDEX = 132
#: The movable rows, strictly after the Fixed row (a strictly increasing series is required).
A5II_MOVABLE_INDICES = (176, 264)

A5II_CLIP_1_TEXT = (
    "A synthetic dawn over the harbour. [G1] The camera eases forward. "
    "[G2] She turns toward the water. [G3] The light breaks over the pier."
)
A5II_CLIP_2_TEXT = (
    "A synthetic middle beat begins. [G1] A gull crosses the frame. "
    "[G2] The water settles."
)


def composed_fixed_clips(fixed_index=A5II_FIXED_INDEX):
    """The A5 clip pair with clip 1's Fixed row authored at ``fixed_index``.

    The reusable fixture's Fixed row sits at 114; A5(ii) needs it at 131 (then 132), so the
    movable rows move to 176/264 in both rosters and the series stays strictly increasing.
    Images, seeds and the peer clip are byte-identical between the two rosters.
    """
    clip = fx.fl2va_reuse_fixture()["clip"]
    clip["guides"][0]["frame_idx"] = int(fixed_index)
    clip["guides"][1]["frame_idx"] = A5II_MOVABLE_INDICES[0]
    clip["guides"][2]["frame_idx"] = A5II_MOVABLE_INDICES[1]
    return fx.jsonable_clips([clip, fx.fl2va_clips("both")[1]])


def composed_answer_entries():
    """The provider's identical content entries for both runs (movable indices only)."""
    return (
        {
            "clip_id": "clip_1",
            "description": A5II_CLIP_1_TEXT,
            "soundscape": "Synthetic gulls over water.",
            "music": "",
            "guide_frames": {
                "g2": A5II_MOVABLE_INDICES[0],
                "g3": A5II_MOVABLE_INDICES[1],
            },
        },
        {
            "clip_id": "clip_2",
            "description": A5II_CLIP_2_TEXT,
            "soundscape": "",
            "music": "Synthetic low strings.",
            "guide_frames": {"g2": 96},
        },
    )


def identical_answer_transport():
    """The fake provider answering every request with the same FL2VA content entries.

    Only the echoed ``request_id`` differs between the two runs (a fresh nonce is needed to
    start a new action), so the composed text remains the only changed conditioning input.
    """
    def responder(url, headers, body, timeout):
        match = re.search(
            r'Request marker: request_id=([^\\"\s]+)', bytes(body).decode("utf-8")
        )
        if match is None:
            raise AssertionError("the FL2VA request carried no request marker")
        return 200, fx.fl2va_answer(composed_answer_entries(), request_id=match.group(1))

    return fx.FakeTransport(responder=responder)


def fl2va_action_carrier(host, clips, *, kind, nonce, revision):
    """The typed FL2VA action envelope (D-11a) over the current authored inputs."""
    facts = host.enhancement["_enhancement_fl2va_facts"](
        clips=clips,
        refs=(),
        ref_videos=(),
        ref_video_audios=(),
        local_picture_slots=(),
        standalone_audio_plan=None,
        assignments=[],
    )
    authored = host.enhancement["_enhancement_fl2va_authored_inputs"](
        mode="review_first",
        brief=host.brief,
        system_prompt=host.system_prompt,
        model=host.model,
        clips=clips,
        facts=facts,
    )
    return json.dumps(
        {
            "kind": kind,
            "scope": "all",
            "nonce": nonce,
            "revision": int(revision),
            "fingerprint": pe.fl2va_input_fingerprint(**authored),
        },
        sort_keys=True,
        separators=(",", ":"),
    )


class Fl2vaComposedFixedIndexTests(Fl2vaReuseDecisionCase):
    """A5(ii) (plan step 09, scenario 6): the composed Fixed-index flow must miss.

    Prepare composes and publishes the review; the approval admits it; the real renderer
    conditions on the composed text through the conditioner spy and commits a descriptor.
    Moving the Fixed guide's authored index composes the ``5.50 s`` cue and the computed
    decision misses for that clip only, while the unchanged peer reuses.
    """

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.transport = identical_answer_transport()
        self.roster = composed_fixed_clips()
        self.host = host_standin.standin_host(
            directory.name, clips=self.roster, transport=self.transport
        )
        self.addCleanup(self.host.close)
        # The adapter reaches the renderer through the instance, exactly as the node class
        # does; the extracted ``_extend_fl2va`` is a plain function, so the instance is ``self``.
        self.host.instance._extend_fl2va = (
            lambda **kwargs: self.host.fl2va_renderer(self.host.instance, **kwargs)
        )
        # R1-B7: the renderer stays real - the wrapper only records that it was dispatched.
        self.renderer = RecordingAdapter(self.host.enhancement[FL2VA_ADAPTER_NAME])
        self.host.enhancement[FL2VA_ADAPTER_NAME] = self.renderer

    def _revision(self):
        record = pe.read_fl2va_record(self.host.cache_root, self.host.owner)
        return 0 if record is None else int(record.head_revision)

    def _prepare(self, clips, nonce):
        return self.host.run(
            action="prepare",
            approval=fl2va_action_carrier(
                self.host, clips, kind="prepare", nonce=nonce, revision=self._revision()
            ),
            generation_mode="fl2va",
            clips=clips,
            transport=self.transport,
        )

    def _approve(self, clips):
        record = pe.read_fl2va_record(self.host.cache_root, self.host.owner)
        self.assertIsNotNone(record)
        self.assertTrue(record.entries, "the approval has no admitted entries")
        self.host.conditioner.calls.clear()
        self.host.sampler.calls.clear()
        return self.host.run(
            approval=fx.approval_carrier(pe.fl2va_approval_token(record)),
            generation_mode="fl2va",
            clips=clips,
            transport=self.transport,
            renderer=self.renderer,
        )

    def test_reuse_digest_composed_fixed_index_change_misses(self):
        roster_a = composed_fixed_clips()
        expected_a = (
            A5II_CLIP_1_TEXT.replace("[G1]", "[G1 @ 5.46 s]")
            .replace("[G2]", "[G2 @ 7.33 s]")
            .replace("[G3]", "[G3 @ 11.00 s]")
        )
        expected_peer = (
            A5II_CLIP_2_TEXT.replace("[G1]", "[G1 @ 2.50 s]").replace(
                "[G2]", "[G2 @ 4.00 s]"
            )
        )

        # -- run A: Prepare composes the review and the approval renders it ---------------
        prepared = self._prepare(roster_a, "a5ii-prepare-a")
        self.assertEqual(prepared.kind, "blocked", prepared.error)
        self.assertEqual(len(self.transport.calls), 1, "the Prepare did not spend its one call")
        record_a = pe.read_fl2va_record(self.host.cache_root, self.host.owner)
        self.assertIsNotNone(record_a)
        prompt_a = next(entry.prompt for entry in record_a.entries if entry.clip_id == "clip_1")
        peer_a = next(entry.prompt for entry in record_a.entries if entry.clip_id == "clip_2")
        self.assertEqual(prompt_a, expected_a)
        self.assertIn("[G1 @ 5.46 s]", prompt_a)
        self.assertEqual(peer_a, expected_peer)

        approved_a = self._approve(roster_a)
        self.assertTrue(approved_a.rendered, approved_a.error)
        self.assertEqual(len(self.transport.calls), 1, "the approval spent a provider call")
        # The bootstrap conditioned on both clips and sampled both.
        self.assertEqual(len(self.host.conditioner.calls), 2)
        self.assertEqual(len(self.host.sampler.calls), 2)
        conditioned_a = {
            call.prompt: call for call in self.host.conditioner.calls
        }
        self.assertIn(prompt_a, conditioned_a)
        self.assertEqual(conditioned_a[prompt_a].guide_indices, (131, 176, 264))
        self.assertEqual(conditioned_a[prompt_a].frame_count, 362)
        self.assertEqual(conditioned_a[peer_a].guide_indices, (60, 96))

        # The clip committed a descriptor for exactly the inputs it conditioned on.
        stored_a = self.stored("clip_1")
        digest_a = stored_a["provenance"]["digest"]
        self.assertEqual(stored_a["provenance"]["origin"], "enhanced")
        self.assertRegex(digest_a, r"^[0-9a-f]{64}$")
        self.assertEqual(stored_a["guide_frames"]["g1"]["frame_idx"], 131)
        peer_before = copy.deepcopy(self.stored("clip_2"))
        self.assertEqual(peer_before["provenance"]["origin"], "enhanced")

        # -- control: with the Fixed index unchanged the checkpoint still reuses ---------
        unchanged = self._approve(roster_a)
        self.assertTrue(unchanged.rendered, unchanged.error)
        self.assertEqual(
            self.host.sampler.calls, [], "an unchanged Fixed index re-sampled"
        )
        self.assertEqual(
            self.host.conditioner.calls, [], "an unchanged Fixed index re-conditioned"
        )

        # -- run B: the Fixed guide moves 131 -> 132; the provider content is unchanged ----
        roster_b = composed_fixed_clips(A5II_MOVED_FIXED_INDEX)
        prepared_b = self._prepare(roster_b, "a5ii-prepare-b")
        self.assertEqual(prepared_b.kind, "blocked", prepared_b.error)
        self.assertEqual(
            len(self.transport.calls), 2, "the moved Fixed index reused the old request"
        )
        record_b = pe.read_fl2va_record(self.host.cache_root, self.host.owner)
        prompt_b = next(entry.prompt for entry in record_b.entries if entry.clip_id == "clip_1")
        peer_b = next(entry.prompt for entry in record_b.entries if entry.clip_id == "clip_2")
        expected_b = expected_a.replace("[G1 @ 5.46 s]", "[G1 @ 5.50 s]")
        self.assertEqual(prompt_b, expected_b)
        self.assertEqual(peer_b, peer_a, "the unchanged peer's composed text moved")
        # The composed prompt differs in exactly that one cue token.
        self.assertNotEqual(prompt_a, prompt_b)
        self.assertEqual(
            prompt_a.replace("[G1 @ 5.46 s]", ""), prompt_b.replace("[G1 @ 5.50 s]", "")
        )
        self.assertEqual(prompt_b, prompt_a.replace("[G1 @ 5.46 s]", "[G1 @ 5.50 s]"))

        approved_b = self._approve(roster_b)
        self.assertTrue(approved_b.rendered, approved_b.error)
        self.assertEqual(
            len(self.transport.calls), 2, "the moved-Fixed approval spent a provider call"
        )
        # The changed clip misses: it is conditioned again (on the new text and index) and
        # samples; the unchanged peer reuses without a conditioning call.
        self.assertEqual(
            len(self.host.conditioner.calls),
            1,
            "the composed cue change reused the old checkpoint",
        )
        self.assertEqual(self.host.conditioner.calls[0].prompt, prompt_b)
        self.assertEqual(self.host.conditioner.calls[0].guide_indices, (132, 176, 264))
        self.assertEqual(self.host.conditioner.calls[0].frame_count, 362)
        self.assertEqual(len(self.host.sampler.calls), 1)
        self.assertEqual(self.host.sampler.calls[0].seed, fx.REUSE_SEED)
        self.assertEqual(self.stored("clip_2"), peer_before, "the untouched peer re-sampled")

        # The changed clip committed a fresh descriptor for the new composed inputs.
        stored_b = self.stored("clip_1")
        self.assertNotEqual(stored_b["provenance"]["digest"], digest_a)
        self.assertEqual(stored_b["guide_frames"]["g1"]["frame_idx"], 132)

        # The cue text itself is a versioned-digest member: with every other member held
        # fixed, the two composed texts produce different digests, so the miss above cannot
        # be explained by a digest that ignores the emitted cue text.
        self.assertNotEqual(
            self.engine.digest(final_text=prompt_a),
            self.engine.digest(final_text=prompt_b),
            "the versioned digest does not cover the composed cue text",
        )


class Fl2vaProvenanceClassTests(Fl2vaReuseDecisionCase):
    """A5 provenance classes, asserted at the computed decision (not at readback)."""

    def _marked(self, **overrides):
        manifest = {"segments": [], "provenance_migration": 1}
        manifest.update(overrides)
        return manifest

    def test_provenance_classes_at_computed_decision(self):
        digest = self.engine.digest(**digest_terms())
        enhanced = {
            "provenance": {"schema": 1, "origin": "enhanced", "digest": digest},
            "guide_frames": applied_guide_rows({"g2": 131, "g3": 264}),
        }
        off = {"provenance": {"schema": 1, "origin": "off"}, "guide_frames": {}}
        legacy = {"provenance": {"schema": 1, "origin": "legacy"}}
        manifest = self._marked()

        # The closed four-class table.
        self.assertEqual(self.engine.origin(enhanced, manifest=manifest), "enhanced")
        self.assertEqual(self.engine.origin(off, manifest=manifest), "off")
        self.assertEqual(self.engine.origin(legacy, manifest=manifest), "legacy")
        self.assertEqual(self.engine.origin({"clip_id": "a"}, manifest=manifest), "unknown")

        # ``enhanced`` reuses only on the exact digest.
        self.assertTrue(self.engine.reusable(enhanced, digest, manifest=manifest))
        self.assertFalse(
            self.engine.reusable(enhanced, "a-deliberately-wrong-digest", manifest=manifest)
        )
        # ``off`` and ``legacy`` are comparison-free: a deliberately wrong expected digest
        # still reuses (the comparison the caller cannot suppress).
        self.assertTrue(self.engine.reusable(off, "a-deliberately-wrong-digest", manifest=manifest))
        self.assertTrue(
            self.engine.reusable(legacy, "a-deliberately-wrong-digest", manifest=manifest)
        )
        # ``unknown`` is a miss in both paths.
        self.assertFalse(
            self.engine.reusable({"clip_id": "a"}, digest, manifest=manifest),
            "an after-migration descriptor with no provenance reused",
        )
        self.assertFalse(
            self.engine.reusable(
                {"provenance": {"schema": 99, "origin": "enhanced", "digest": digest}},
                digest,
                manifest=manifest,
            )
        )
        self.assertFalse(
            self.engine.reusable(
                {"provenance": {"schema": 1, "origin": "guess", "digest": digest}},
                digest,
                manifest=manifest,
            )
        )
        self.assertFalse(
            self.engine.reusable(
                {"provenance": "enhanced", "guide_frames": {}}, digest, manifest=manifest
            )
        )
        # A legacy claim without the manifest marker is unknown: an asserted origin is not
        # proof that the migration ran.
        self.assertEqual(
            self.engine.origin(legacy, manifest={"segments": []}), "unknown"
        )
        self.assertFalse(
            self.engine.reusable(
                legacy, "a-deliberately-wrong-digest", manifest={"segments": []}
            )
        )
        # An unreadable manifest makes every class unknown.
        self.assertEqual(
            self.engine.namespace["provenance_origin"](enhanced, manifest=None), "unknown"
        )
        self.assertFalse(
            self.engine.namespace["fl2va_plan_reusable"](
                off, manifest=None, expected_digest=digest
            )
        )
        # A modern descriptor without its applied rows is a torn write: unknown.
        torn = {"provenance": {"schema": 1, "origin": "enhanced", "digest": digest}}
        self.assertEqual(self.engine.origin(torn, manifest=manifest), "unknown")
        self.assertFalse(self.engine.reusable(torn, digest, manifest=manifest))

        # -- computed decision ---------------------------------------------------------
        clips = self.clips()
        self.render(clips, texts=self.texts())
        self.assertEqual(len(self.host.sampler.calls), 2)

        # An enhanced exact match reuses.
        self.clear()
        self.render(clips, texts=self.texts())
        self.assertEqual(len(self.host.sampler.calls), 0, "an enhanced exact match sampled")

        # An enhanced mismatch - a timing-only change on the peer - falls through to the
        # sampler for exactly one sample: no raise, no abort, no second reuse attempt.
        changed = copy.deepcopy(clips)
        changed[1]["duration"] = 15.0
        self.clear()
        self.render(changed, texts=self.texts())
        self.assertEqual(len(self.host.sampler.calls), 1)
        self.assertEqual(self.host.sampler.calls[0].seed, 22)
        self.assertEqual(len(self.host.conditioner.calls), 1)
        self.assertEqual(self.host.conditioner.calls[0].frame_count, 362)
        self.assertEqual(self.host.conditioner.calls[0].guide_indices, (60, 96))
        # The timing-only miss committed the fresh provenance in the same write.
        self.assertEqual(self.stored("clip_2")["provenance"]["origin"], "enhanced")

    def test_an_unprovenanced_descriptor_misses_in_off(self):
        """`unknown` (no provenance after the marker) is a miss on the Off path too."""
        clips = self.clips()[:1]
        self.host.fl2va_store.reset(
            segments=[
                {
                    "clip_id": "clip_1",
                    "index": 0,
                    "computed": True,
                    "validated": False,
                    "generation_seed": fx.REUSE_SEED,
                }
            ]
        )
        self.host.fl2va_store.manifest["provenance_migration"] = 1

        self.render(clips, enhancement_active=False)
        self.assertEqual(len(self.host.sampler.calls), 1, "an unknown descriptor reused in Off")
        self.assertEqual(len(self.host.conditioner.calls), 1)
        committed = self.stored("clip_1")
        self.assertEqual(committed["provenance"], {"schema": 1, "origin": "off"})
        self.assertNotIn("digest", committed["provenance"])

    def test_a_migration_stamped_legacy_descriptor_keeps_off_caching(self):
        clips = self.clips()
        self.host.seed_cached_clip("clip_2")
        seeded = self.stored("clip_2")
        self.assertEqual(seeded["provenance"], {"schema": 1, "origin": "legacy"})
        self.assertEqual(self.host.fl2va_store.manifest["provenance_migration"], 1)

        self.render(clips, enhancement_active=False)
        self.assertEqual(len(self.host.sampler.calls), 1, "the legacy Off control resampled")
        self.assertEqual(self.host.sampler.calls[0].seed, fx.REUSE_SEED)
        self.assertEqual(self.stored("clip_2")["generation_seed"], None)
        # A legacy reuse writes no applied rows: it never conditioned on them.
        self.assertNotIn("guide_frames", self.stored("clip_2"))

    def test_validated_still_locks_against_every_provenance_class(self):
        clips = self.clips()
        clips[1]["validated"] = True
        self.host.seed_cached_clip("clip_2", computed=False, validated=True)
        self.render(clips, texts=self.texts())

        self.assertEqual(len(self.host.sampler.calls), 1, "a Validated clip was sampled")
        self.assertEqual(len(self.host.conditioner.calls), 1)
        self.assertEqual(self.stored("clip_2")["validated"], True)


class Fl2vaProvenanceMigrationTests(unittest.TestCase):
    """Scenario 5: the one-time positive legacy stamping and its ordering."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.engine = Fl2vaEngineHarness(directory.name)
        self.addCleanup(self.engine.cleanup)

    def _provenance_less(self):
        return [
            {"clip_id": "clip_1", "index": 0, "computed": True},
            {"clip_id": "clip_2", "index": 1, "computed": True},
            {"clip_id": "clip_3", "index": 2, "computed": True},
        ]

    def test_the_migration_stamps_every_provenance_less_descriptor_in_one_write(self):
        self.engine.reset(self._provenance_less())
        self.engine.migrate()

        self.assertEqual(self.engine.persisted()["provenance_migration"], 1)
        for clip_id in ("clip_1", "clip_2", "clip_3"):
            self.assertEqual(
                self.engine.segment(clip_id)["provenance"],
                {"schema": 1, "origin": "legacy"},
            )
        self.assertEqual(len(self.engine.writes), 1, "the migration wrote more than once")
        before = self.engine.manifest_path.read_bytes()

        # Idempotent: a second call is a read-only no-op (byte-identical manifest).
        self.engine.migrate()
        self.assertEqual(len(self.engine.writes), 1, "a second migration wrote")
        self.assertEqual(self.engine.manifest_path.read_bytes(), before)

        # A descriptor that already carries modern provenance is never re-stamped.
        self.engine.reset(
            [
                {"clip_id": "clip_1", "index": 0, "computed": True},
                {
                    "clip_id": "clip_2",
                    "index": 1,
                    "computed": True,
                    "provenance": {"schema": 1, "origin": "enhanced", "digest": "x"},
                    "guide_frames": {},
                },
            ]
        )
        self.engine.migrate()
        self.assertEqual(
            self.engine.segment("clip_1")["provenance"],
            {"schema": 1, "origin": "legacy"},
        )
        self.assertEqual(
            self.engine.segment("clip_2")["provenance"],
            {"schema": 1, "origin": "enhanced", "digest": "x"},
        )

    def test_the_migration_completes_before_any_manifest_mutation(self):
        self.engine.reset(self._provenance_less())
        self.engine.sync(["clip_1", "clip_2", "clip_3"])

        self.assertGreaterEqual(len(self.engine.writes), 2)
        first = self.engine.payloads()[0]
        self.assertEqual(first["provenance_migration"], 1)
        for segment in first["segments"]:
            self.assertEqual(segment["provenance"]["origin"], "legacy")
        # Every later write observes the already-migrated manifest.
        for payload in self.engine.payloads()[1:]:
            self.assertEqual(payload.get("provenance_migration"), 1)

    def test_every_descriptor_writer_routes_through_the_migrating_sync(self):
        tree = engine_module_tree()
        for name in PROVENANCE_WRITERS:
            with self.subTest(writer=name):
                calls = {
                    called_name(call)
                    for call in ast.walk(engine_function_node(tree, name))
                    if isinstance(call, ast.Call)
                }
                self.assertIn("sync_fl2va_manifest", calls)
        # ``compact_fl2va_cache`` is the documented read-only exception: it writes no
        # provenance, so an unmigrated descriptor it observes is ``unknown`` (a miss).
        compact_calls = {
            called_name(call)
            for call in ast.walk(engine_function_node(tree, "compact_fl2va_cache"))
            if isinstance(call, ast.Call)
        }
        self.assertNotIn("sync_fl2va_manifest", compact_calls)

        # The migration call precedes the sync's own write.
        sync = engine_function_node(tree, "sync_fl2va_manifest")
        migration_line = min(
            call.lineno
            for call in ast.walk(sync)
            if isinstance(call, ast.Call) and called_name(call) == "ensure_provenance_migration"
        )
        write_line = min(
            call.lineno
            for call in ast.walk(sync)
            if isinstance(call, ast.Call) and called_name(call) == "_write_json_atomic"
        )
        self.assertLess(migration_line, write_line)


class Fl2vaAtomicCommitTests(unittest.TestCase):
    """Scenario 6: segment, provenance and applied rows share one atomic write."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.engine = Fl2vaEngineHarness(directory.name)
        self.addCleanup(self.engine.cleanup)

    def test_provenance_and_applied_frames_share_the_commit_write(self):
        block = {"schema": 1, "origin": "enhanced", "digest": "a" * 64}
        rows = applied_guide_rows({"g2": 131, "g3": 264})
        self.engine.reset(marker=True)
        self.engine.store("clip_1", provenance=block, applied_guides=rows, seed=2025)

        committed = self.engine.segment("clip_1")
        self.assertEqual(committed["provenance"], block)
        self.assertEqual(
            committed["guide_frames"],
            {
                "g2": {"image_id": content_id("applied-g2"), "frame_idx": 131},
                "g3": {"image_id": content_id("applied-g3"), "frame_idx": 264},
            },
        )

        # The persisted bytes carry all three members; a reader sees no half-labelled
        # descriptor at any point, and exactly one write carried the descriptor commit.
        persisted = self.engine.persisted()
        on_disk = next(
            segment
            for segment in persisted["segments"]
            if segment["clip_id"] == "clip_1"
        )
        self.assertEqual(on_disk["provenance"], block)
        self.assertEqual(on_disk["guide_frames"]["g2"]["frame_idx"], 131)
        self.assertEqual(on_disk["index"], 0)
        commits = [
            payload
            for payload in self.engine.payloads()
            if any(
                str(segment.get("clip_id")) == "clip_1"
                for segment in payload.get("segments", [])
            )
        ]
        self.assertEqual(len(commits), 1, "the commit was split across writes")
        for payload in self.engine.payloads():
            for segment in payload.get("segments", []):
                if "provenance" in segment:
                    self.assertIn(
                        "guide_frames",
                        segment,
                        "a write left a descriptor with provenance but no applied rows",
                    )

    def test_a_failed_commit_leaves_the_previous_manifest_readable(self):
        self.engine.reset(
            [
                {
                    "clip_id": "clip_1",
                    "index": 0,
                    "computed": True,
                    "provenance": {"schema": 1, "origin": "legacy"},
                }
            ],
            marker=True,
        )
        before = self.engine.persisted()
        # The first write is the sync's reorder; the commit write is the second.
        self.engine.fail_on_write = 2
        with self.assertRaises(OSError):
            self.engine.store(
                "clip_1",
                provenance={"schema": 1, "origin": "enhanced", "digest": "b" * 64},
                applied_guides=applied_guide_rows({"g2": 131}),
            )

        readable = json.loads(self.engine.manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(len(readable["segments"]), 1)
        self.assertEqual(
            readable["segments"][0]["provenance"], before["segments"][0]["provenance"]
        )
        self.assertNotIn("guide_frames", readable["segments"][0])
        self.assertTrue(self.engine.manifest_path.read_bytes(), "the manifest was torn")

        # A descriptor with provenance but no applied rows (a torn write) is unknown and
        # misses, and nothing half-labelled was ever committed.
        torn = {
            "clip_id": "clip_1",
            "provenance": {"schema": 1, "origin": "enhanced", "digest": "c" * 64},
        }
        self.assertEqual(self.engine.origin(torn), "unknown")
        self.assertFalse(self.engine.reusable(torn, "c" * 64))

    def test_the_reuse_writer_writes_only_when_the_descriptor_has_no_rows(self):
        self.engine.reset(
            [
                {
                    "clip_id": "clip_1",
                    "index": 0,
                    "computed": True,
                    "provenance": {"schema": 1, "origin": "enhanced", "digest": "d" * 64},
                    "guide_frames": {},
                }
            ],
            marker=True,
        )
        self.engine.set_applied("clip_1", applied_guide_rows({"g2": 131}))
        self.assertEqual(
            self.engine.segment("clip_1")["guide_frames"],
            {"g2": {"image_id": content_id("applied-g2"), "frame_idx": 131}},
        )

        # A descriptor that already carries rows is never rewritten.
        after_first = len(self.engine.writes)
        self.engine.set_applied("clip_1", applied_guide_rows({"g2": 999}))
        self.assertEqual(
            self.engine.segment("clip_1")["guide_frames"]["g2"]["frame_idx"], 131
        )
        for payload in self.engine.payloads()[after_first:]:
            for segment in payload.get("segments", []):
                if str(segment.get("clip_id")) == "clip_1":
                    self.assertEqual(segment["guide_frames"]["g2"]["frame_idx"], 131)

        # A clip whose descriptor is gone writes nothing.
        after_second = len(self.engine.writes)
        self.engine.set_applied("clip_missing", applied_guide_rows({"g2": 1}))
        self.assertIsNone(self.engine.segment("clip_missing"))
        self.assertEqual(self.engine.segment("clip_1")["guide_frames"]["g2"]["frame_idx"], 131)
        for payload in self.engine.payloads()[after_second:]:
            self.assertNotIn(
                "clip_missing",
                [str(segment.get("clip_id")) for segment in payload.get("segments", [])],
            )


class Fl2vaAppliedFrameTests(Fl2vaReuseDecisionCase):
    """Scenario 7: the descriptor's applied frames are authoritative, the mirror is not."""

    def test_the_commit_records_the_indices_actually_conditioned_on(self):
        clips = self.clips()
        self.render(clips, texts=self.texts(), indices={("clip_1", "g2"): 131})
        conditioned = self.host.conditioner.calls[0]
        rows = self.stored("clip_1")["guide_frames"]
        self.assertEqual(
            [rows["g1"]["frame_idx"], rows["g2"]["frame_idx"], rows["g3"]["frame_idx"]],
            list(conditioned.guide_indices),
        )
        self.assertEqual(rows["g2"]["image_id"], fx.SYNTHETIC_IMAGES["B"].asset_id)

    def test_a_torn_enhanced_descriptor_is_replaced_not_reused(self):
        clips = self.clips()
        self.render(clips, texts=self.texts())
        self.assertEqual(self.stored("clip_1")["guide_frames"]["g2"]["frame_idx"], 131)

        # A torn enhanced descriptor (digest intact, applied rows lost) is ``unknown`` by
        # the same-atomic-write invariant, so a render replaces it rather than reusing it.
        segments = copy.deepcopy(self.host.fl2va_store.manifest.get("segments", []))
        for segment in segments:
            if str(segment.get("clip_id")) == "clip_1":
                segment.pop("guide_frames", None)
        self.host.fl2va_store.reset(segments=segments)
        self.host.fl2va_store.manifest["provenance_migration"] = 1
        self.clear()
        self.render(clips, texts=self.texts())
        self.assertEqual(len(self.host.sampler.calls), 1)
        self.assertIn("guide_frames", self.stored("clip_1"))

    def test_an_off_reuse_writes_no_applied_rows(self):
        clips = self.clips()
        self.host.seed_cached_clip("clip_2")
        self.render(clips, enhancement_active=False)
        self.assertEqual(len(self.host.sampler.calls), 1)
        self.assertNotIn("guide_frames", self.stored("clip_2"))

    def test_an_interrupted_clip_writes_no_applied_rows(self):
        clips = self.clips()
        script = [True]
        self.host.fl2va_namespace["full_batch_interrupt_requested"] = (
            lambda *args, **kwargs: bool(script.pop(0)) if script else False
        )
        self.render(clips, texts=self.texts())

        self.assertEqual(len(self.host.sampler.calls), 1, "the run ignored the interrupt")
        self.assertIn("guide_frames", self.stored("clip_1"))
        self.assertIsNone(self.stored("clip_2"), "the interrupted clip wrote a descriptor")

    def test_the_mirror_is_non_authoritative_and_never_advances_the_head(self):
        clips = self.clips()
        record = seed_fl2va_record(self.host)
        # An approval-only pass writes no cache manifest and no applied rows.
        self.assertEqual(self.host.fl2va_store.writes, [])
        self.assertEqual(self.host.fl2va_store.syncs, 0)
        revision = record.head_revision
        identity = record.record_identity
        self.render(clips, texts=self.texts())

        mirrored = pe.read_fl2va_record(self.host.cache_root, self.host.owner)
        self.assertIsNotNone(mirrored)
        self.assertEqual(mirrored.head_revision, revision)
        self.assertEqual(mirrored.record_identity, identity)
        self.assertEqual(
            mirrored.applied["clip_1"]["g2"]["frame_idx"],
            self.stored("clip_1")["guide_frames"]["g2"]["frame_idx"],
        )

        # The mirror may be absent and the descriptor still carries the frames: a pin and
        # a Resume read the manifest.
        pe.fl2va_record_path(self.host.cache_root, self.host.owner).unlink()
        self.assertIsNone(pe.read_fl2va_record(self.host.cache_root, self.host.owner))
        self.assertEqual(self.stored("clip_1")["guide_frames"]["g2"]["frame_idx"], 131)

    def test_the_applied_mirror_transitions_are_pure(self):
        record = seed_fl2va_record(self.host)
        revision = record.head_revision
        identity = record.record_identity
        updated = pe.with_applied_guides(
            record, "clip_1", {"g2": {"image_id": content_id("mirror-g2"), "frame_idx": 131}}
        )
        self.assertIsNot(updated, record)
        self.assertEqual(updated.head_revision, revision)
        self.assertEqual(updated.record_identity, identity)
        self.assertEqual(
            updated.applied["clip_1"],
            {"g2": {"image_id": content_id("mirror-g2"), "frame_idx": 131}},
        )
        # Every other member is byte-identical, an invalid row is dropped, and clearing the
        # clip's rows (an image changed) leaves the head exactly where it was.
        self.assertEqual(updated.entries, record.entries)
        self.assertEqual(updated.coverage, record.coverage)
        self.assertEqual(
            pe.with_applied_guides(record, "clip_1", {"g2": {"frame_idx": "131"}}).applied[
                "clip_1"
            ],
            {},
        )
        cleared = pe.fl2va_clear_applied(updated, "clip_1")
        self.assertEqual(cleared.applied.get("clip_1"), None)
        self.assertEqual(cleared.head_revision, revision)
        self.assertEqual(cleared.record_identity, identity)
        self.assertIs(pe.fl2va_clear_applied(record, "clip_absent"), record)


if __name__ == "__main__":
    unittest.main()