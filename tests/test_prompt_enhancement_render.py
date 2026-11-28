"""CPU-only tests for the Ref2VA shared conditioning seam (plan step CA01-02).

Covers: the per-clip reference/audio slot resolver (including the surviving
reference-video soundtrack slots), the common media accounting and the existing
limit assertion, the enabled-mode preflight over non-Validated clips, the
read-only card-derived standalone-audio plan plus the rewritten wrapper's
legacy parity, the effective decoded-audio content identity, the named
shared-video signature, the versioned per-clip render provenance and the
computed-reuse gate.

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
import copy
import dataclasses
import hashlib
import importlib.util
import inspect
import json
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]

# Host constants the seam helpers must receive from their caller
# (extender.py:110-119).  They are duplicated here on purpose: the standalone
# suite must not import the host module.
FPS = 24
MAX_MIXED_REF_ITEMS = 12
MAX_STANDALONE_AUDIO_REFS = 3
MAX_PICTURE_REFS = 9
MAX_VIDEO_REFS = 3

PKG = "ca01_render_seam_host"

PROVENANCE_VERSION = 1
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

    def test_provenance_digest_tracks_conditioning_inputs(self):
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

        variants = {
            "applied prompt": digest(applied_prompt="A stormy sunrise over the harbour."),
            "frame count": digest(frame_count=121),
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

        # A suppressed soundtrack (its video slot locally overridden, so it is
        # not in soundtrack_slots) does not participate.
        self.assertEqual(
            digest(soundtrack_identities={1: self.identity(soundtrack_a), 3: self.identity(soundtrack_b)}),
            base,
        )
        # Neither the seed nor the proposal identity is an input: the digest
        # cannot be invalidated by a re-seed or by a coverage expansion.
        parameters = list(inspect.signature(self.provenance).parameters)
        self.assertEqual(
            parameters,
            [
                "applied_prompt",
                "frame_count",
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
            assignment=assignment,
            picture_identities={1: "picture-content-1"},
            video_identities={},
            audio_offsets={1: 0.0},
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


if __name__ == "__main__":
    unittest.main()
