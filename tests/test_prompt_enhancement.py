"""CPU-only tests of the prompt-enhancement contract module; no ComfyUI, torch or GPU.

Every fixture is synthetic: scene dicts built in-test, a ``tmp_path`` cache root and a
plain environment mapping that raises on access.  The module under test is imported
directly with the repository root on ``sys.path`` so the standard library only
requirement of the module is exercised.
"""
import ast
import base64
import copy
import dataclasses
import io
import json
import os
import re
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import prompt_enhancement as pe  # noqa: E402


OWNER = "owner_synthetic"


# --------------------------------------------------------------------------------------
# synthetic scene fixtures
# --------------------------------------------------------------------------------------
def _scene():
    """Two clips, sparse picture/video slots, one fixed standalone-audio selection."""
    return {
        "brief": "A synthetic calm sunrise.\nSecond line about geometry.",
        "system_prompt": "Write one compact synthetic prompt per clip.",
        "model": "synthetic/text-model-a",
        "refresh_revision": 0,
        "clips": [
            {
                "id": "clip_1",
                "name": "Opening",
                "duration": 4.0,
                "validated": False,
                "prompt": "<Picture 1> synthetic opening beat",
                "pictures": {1: "pictures/alpha", 3: "pictures/beta"},
                "videos": {1: "videos/alpha"},
                "audio_slots": (1,),
                "seed": 11,
                "seed_mode": "randomize",
            },
            {
                "id": "clip_2",
                "name": "Middle",
                "duration": 5.5,
                "validated": False,
                "prompt": "<Picture 2> synthetic middle beat",
                "pictures": {2: "pictures/gamma"},
                "videos": {},
                "audio_slots": (),
                "seed": 22,
                "seed_mode": "fixed",
            },
        ],
    }


def _slot_keys(slots):
    """Logical slot map {slot: content identity} -> ordered list with None holes."""
    if not slots:
        return []
    size = max(int(slot) for slot in slots)
    return [slots.get(index) for index in range(1, size + 1)]


def _clip_inputs(scene):
    return [
        pe.clip_fingerprint_inputs(
            clip,
            picture_keys=_slot_keys(clip.get("pictures") or {}),
            video_keys=_slot_keys(clip.get("videos") or {}),
            audio_slots=clip.get("audio_slots") or (),
        )
        for clip in scene["clips"]
    ]


def _base(scene):
    return pe.base_fingerprint(
        brief=scene["brief"],
        system_prompt=scene["system_prompt"],
        model=scene["model"],
        refresh_revision=scene["refresh_revision"],
        clips=_clip_inputs(scene),
    )


def _digests(scene):
    return pe.component_digests(
        brief=scene["brief"],
        system_prompt=scene["system_prompt"],
        model=scene["model"],
        clips=_clip_inputs(scene),
        refresh_revision=scene["refresh_revision"],
    )


def _proposal(scene, entries=None):
    if entries is None:
        entries = [(clip["id"], "synthetic prompt for " + clip["id"]) for clip in scene["clips"]]
    return pe.build_proposal(
        base_fingerprint=_base(scene),
        entries=entries,
        components=_digests(scene),
    )


def _record_path(cache_root, owner=OWNER):
    return pe.proposal_root(cache_root) / (pe.record_stem(owner) + ".json")


def _write_proposal_and_read(cache_root, scene, entries=None):
    proposal = _proposal(scene, entries=entries)
    pe.write_proposal(cache_root, OWNER, proposal)
    record = pe.read_proposal(cache_root, OWNER)
    assert record is not None
    return proposal, record


def _categories_after(cache_root, mutate):
    """Stale categories between the persisted record and one edited base input set."""
    scene = _scene()
    _proposal_value, record = _write_proposal_and_read(cache_root, scene)
    changed = copy.deepcopy(scene)
    mutate(changed)
    previous = pe.record_comparison_inputs(record)
    current = pe.record_comparison_inputs(record)
    current = {
        "components": _digests(changed),
        "covered": current["covered"],
        "eligible": current["eligible"],
    }
    return pe.approval_change_categories(previous, current)


def _payload_from_disk(cache_root, scene=None):
    scene = scene if scene is not None else _scene()
    _proposal_value, _record = _write_proposal_and_read(cache_root, scene)
    return json.loads(_record_path(cache_root).read_text(encoding="utf-8"))


def _write_raw(cache_root, payload, owner=OWNER):
    path = _record_path(cache_root, owner)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8"))
    return path


# --------------------------------------------------------------------------------------
# contract vocabulary and typed errors
# --------------------------------------------------------------------------------------
def test_mode_vocabulary_and_normalization():
    assert pe.MODES == (pe.MODE_OFF, pe.MODE_AUTOMATIC, pe.MODE_REVIEW_FIRST)
    assert pe.MODE_OFF == "off"
    assert pe.MODE_AUTOMATIC == "automatic"
    assert pe.MODE_REVIEW_FIRST == "review_first"
    for value in ("", None, "unknown", "OFF", "automatic-ish"):
        assert pe.normalize_mode(value) == pe.MODE_OFF
    assert pe.normalize_mode(" Automatic ") == pe.MODE_AUTOMATIC
    assert pe.normalize_mode(pe.MODE_REVIEW_FIRST) == pe.MODE_REVIEW_FIRST


def test_published_constants_match_the_contract():
    assert pe.PROPOSAL_SCHEMA_VERSION == 1
    assert pe.PROPOSAL_DIR_NAME == "prompt_enhancement"
    assert pe.PROPOSAL_KEEP == 2
    assert pe.PROPOSAL_MAX_BYTES == 2_000_000
    assert pe.MAX_ENTRY_CHARS == 8000
    assert pe.CARRIER_KINDS == ("prepare", "regenerate", "auto")
    # Sanctioned contract amendment (CA-03 D-11a): the FL2VA Resume action needs its own
    # bounded carrier kind.  The accepted kind set is published as the additive successor
    # constant, so the resume member is pinned here while the original tuple (pinned by two
    # independent assertions, one outside this step's file ownership) keeps its exact value.
    # The resume shape is pinned end to end by test_the_resume_carrier_shape_is_bounded
    # (tests/test_fl2va_approval_admission.py), which asserts the exact accepted members and
    # every refusal.
    assert pe.FL2VA_CARRIER_KINDS == ("prepare", "regenerate", "auto", "resume")
    assert pe.SCOPE_ALL == "all"
    assert pe.MAX_CARRIER_CHARS == 4096
    assert pe.MAX_CARRIER_TOKEN_CHARS == 128
    assert pe.MAX_CARRIER_SCOPE_CHARS == 256
    assert pe.TRUNCATING_FINISH_REASONS == ("length", "content_filter", "refusal")
    assert pe.COMPONENT_KEYS == ("brief", "system_prompt", "model", "clips", "refresh")
    assert (
        pe.CHANGE_BRIEF,
        pe.CHANGE_SYSTEM_PROMPT,
        pe.CHANGE_MODEL,
        pe.CHANGE_CLIPS,
        pe.CHANGE_REFRESH,
        pe.CHANGE_NEWLY_ELIGIBLE,
        pe.CHANGE_UNKNOWN,
    ) == (
        "brief",
        "system prompt",
        "model",
        "clips/references",
        "refresh",
        "newly eligible clip",
        "inputs changed",
    )


def test_typed_errors_carry_a_category_and_a_bounded_message():
    for error_type in (pe.ConfigurationError, pe.PreflightError, pe.ProviderError, pe.ValidationError):
        assert issubclass(error_type, pe.EnhancementError)
    error = pe.ProviderError("provider", "  synthetic\nfailure   text  " + "x" * 5000)
    assert error.category == "provider"
    assert isinstance(error.message, str)
    assert str(error) == error.message
    assert "\n" not in error.message
    assert error.message.startswith("synthetic failure text")
    assert len(error.message) < 500
    assert pe.EnhancementError("custom", "synthetic").category == "custom"


def test_data_model_is_frozen_with_the_contract_fields():
    expected_fields = {
        pe.RequestClip: (
            "clip_id",
            "label",
            "duration_seconds",
            "picture_slots",
            "video_slots",
            "audio_slots",
            "picture_assets",
            "frame_count",
            "guides",
        ),
        pe.RequestImage: ("asset_id", "display_name", "mime", "data"),
        pe.SceneRequest: (
            "system_prompt",
            "brief",
            "model",
            "clips",
            "images",
            "schema_id",
            "request_id",
        ),
        pe.ProposalEntry: ("clip_id", "prompt"),
        pe.Proposal: ("schema_version", "base_fingerprint", "entries", "identity", "components"),
    }
    for data_type, names in expected_fields.items():
        assert tuple(field.name for field in dataclasses.fields(data_type)) == names

    clip = pe.RequestClip(
        clip_id="clip_1",
        label="Opening",
        duration_seconds=4.0,
        picture_slots=(1, 3),
        video_slots=(1,),
        audio_slots=(1,),
    )
    image = pe.RequestImage(
        asset_id="sha256:synthetic",
        display_name="image_1.png",
        mime="image/png",
        data=b"synthetic-bytes",
    )
    scene = pe.SceneRequest(
        system_prompt="synthetic system",
        brief="synthetic brief",
        model="synthetic/model",
        clips=(clip,),
        images=(image,),
    )
    entry = pe.ProposalEntry(clip_id="clip_1", prompt="synthetic prompt")
    proposal = pe.build_proposal(
        base_fingerprint=_base(_scene()),
        entries=(entry,),
        components=_digests(_scene()),
    )
    for value in (clip, image, scene, entry, proposal):
        first_field = dataclasses.fields(value)[0].name
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(value, first_field, getattr(value, first_field))
    assert scene.clips == (clip,)
    assert scene.images == (image,)
    assert image.data == b"synthetic-bytes"


# --------------------------------------------------------------------------------------
# 1. fingerprint stability: every named exclusion is stable
# --------------------------------------------------------------------------------------
def test_base_fingerprint_is_stable_for_independent_identical_scenes():
    assert _base(_scene()) == _base(_scene())
    # relation over independently built fixtures, never a hardcoded literal
    assert len(_base(_scene())) == 64


def test_base_fingerprint_excludes_validated_lock_state():
    scene = _scene()
    locked = copy.deepcopy(scene)
    locked["clips"][0]["validated"] = True
    locked["clips"][1]["validated"] = True
    assert _base(locked) == _base(scene)


def test_base_fingerprint_excludes_clip_seed():
    scene = _scene()
    reseeded = copy.deepcopy(scene)
    reseeded["clips"][0]["seed"] = 987654321
    assert _base(reseeded) == _base(scene)


def test_base_fingerprint_excludes_clip_seed_mode():
    scene = _scene()
    remodelled = copy.deepcopy(scene)
    remodelled["clips"][0]["seed_mode"] = "increment"
    remodelled["clips"][1]["seed_mode"] = "decrement"
    assert _base(remodelled) == _base(scene)


def test_base_fingerprint_excludes_card_prompt_text():
    scene = _scene()
    reworded = copy.deepcopy(scene)
    reworded["clips"][0]["prompt"] = "<Picture 1> a completely different synthetic beat"
    assert _base(reworded) == _base(scene)


def test_base_fingerprint_excludes_generated_prompts():
    scene = _scene()
    generated = copy.deepcopy(scene)
    generated["clips"][1]["generated_prompt"] = "prompt produced by this feature"
    generated["clips"][1]["enhanced_prompt"] = "another prompt produced by this feature"
    assert _base(generated) == _base(scene)


def test_base_fingerprint_excludes_render_cache_transients():
    scene = _scene()
    transient = copy.deepcopy(scene)
    transient["clips"][0]["cached"] = True
    transient["clips"][0]["computed"] = True
    transient["clips"][0]["segment"] = {"frames": 111, "path": "cache/synthetic"}
    transient["clips"][0]["progress"] = "sampling"
    transient["cache_root"] = "synthetic/cache"
    assert _base(transient) == _base(scene)


def test_base_fingerprint_excludes_enhancement_approval():
    scene = _scene()
    approved = copy.deepcopy(scene)
    approved["enhancement_approval"] = "f" * 64
    approved["clips"][0]["enhancement_approval"] = "e" * 64
    assert _base(approved) == _base(scene)


def test_base_fingerprint_excludes_effective_audio_content_identity():
    scene = _scene()
    recaptured = copy.deepcopy(scene)
    recaptured["clips"][0]["audio_content_identity"] = "sha256:replaced-waveform"
    recaptured["clips"][0]["decoded_audio"] = {"samples": 44100, "rate": 44100}
    assert _base(recaptured) == _base(scene)


def test_base_fingerprint_ignores_unknown_key_order():
    scene = _scene()
    reordered = {"refresh_revision": scene["refresh_revision"], "clips": [], "model": scene["model"]}
    reordered["system_prompt"] = scene["system_prompt"]
    reordered["brief"] = scene["brief"]
    for clip in reversed(scene["clips"]):
        entry = {"audio_slots": clip["audio_slots"], "videos": clip["videos"], "pictures": clip["pictures"]}
        entry["prompt"] = clip["prompt"]
        entry["name"] = clip["name"]
        entry["id"] = clip["id"]
        entry["duration"] = clip["duration"]
        entry["validated"] = clip["validated"]
        entry["seed"] = clip["seed"]
        entry["seed_mode"] = clip["seed_mode"]
        entry["unknown_transient"] = "synthetic"
        reordered["clips"].append(entry)
    reordered["clips"] = list(reversed(reordered["clips"]))
    assert _base(reordered) == _base(scene)


def test_base_fingerprint_normalizes_brief_reflow():
    scene = _scene()
    reflowed = copy.deepcopy(scene)
    reflowed["brief"] = "  A synthetic calm sunrise.   \nSecond line about geometry.  \n\n"
    assert pe.normalize_brief(reflowed["brief"]) == pe.normalize_brief(scene["brief"])
    assert _base(reflowed) == _base(scene)


# --------------------------------------------------------------------------------------
# 2. fingerprint sensitivity: every base edit changes the fingerprint
# --------------------------------------------------------------------------------------
def test_base_fingerprint_changes_with_brief():
    scene = _scene()
    edited = copy.deepcopy(scene)
    edited["brief"] = "A synthetic calm sunrise.\nSecond line about different geometry."
    assert _base(edited) != _base(scene)


def test_base_fingerprint_changes_with_system_prompt():
    scene = _scene()
    edited = copy.deepcopy(scene)
    edited["system_prompt"] = "Write two compact synthetic prompts per clip."
    assert _base(edited) != _base(scene)


def test_base_fingerprint_changes_with_model():
    scene = _scene()
    edited = copy.deepcopy(scene)
    edited["model"] = "synthetic/text-model-b"
    assert _base(edited) != _base(scene)


def test_base_fingerprint_changes_with_refresh_revision():
    scene = _scene()
    edited = copy.deepcopy(scene)
    edited["refresh_revision"] = 1
    assert _base(edited) != _base(scene)


def test_base_fingerprint_changes_with_clip_id():
    scene = _scene()
    edited = copy.deepcopy(scene)
    edited["clips"][0]["id"] = "clip_renamed"
    assert _base(edited) != _base(scene)


def test_base_fingerprint_changes_with_clip_name():
    scene = _scene()
    edited = copy.deepcopy(scene)
    edited["clips"][1]["name"] = "Middle renamed"
    assert _base(edited) != _base(scene)


def test_base_fingerprint_changes_with_clip_duration():
    scene = _scene()
    edited = copy.deepcopy(scene)
    edited["clips"][0]["duration"] = 4.5
    assert _base(edited) != _base(scene)


def test_base_fingerprint_changes_with_clip_add_delete_and_reorder():
    scene = _scene()
    added = copy.deepcopy(scene)
    added["clips"].append(
        {
            "id": "clip_3",
            "name": "Tail",
            "duration": 3.0,
            "validated": False,
            "prompt": "synthetic tail beat",
            "pictures": {},
            "videos": {},
            "audio_slots": (),
        }
    )
    deleted = copy.deepcopy(scene)
    deleted["clips"].pop(1)
    reordered = copy.deepcopy(scene)
    reordered["clips"] = list(reversed(reordered["clips"]))
    untouched = _base(scene)
    assert _base(added) != untouched
    assert _base(deleted) != untouched
    assert _base(reordered) != untouched


def test_base_fingerprint_changes_with_picture_content_identity():
    scene = _scene()
    edited = copy.deepcopy(scene)
    edited["clips"][0]["pictures"][3] = "pictures/beta-replaced"
    assert _base(edited) != _base(scene)


def test_base_fingerprint_changes_with_video_content_identity():
    scene = _scene()
    edited = copy.deepcopy(scene)
    edited["clips"][0]["videos"][1] = "videos/alpha-replaced"
    assert _base(edited) != _base(scene)


def test_base_fingerprint_changes_with_fixed_audio_selection():
    scene = _scene()
    edited = copy.deepcopy(scene)
    edited["clips"][0]["audio_slots"] = (1, 2)
    assert _base(edited) != _base(scene)


def test_clip_fingerprint_inputs_return_the_documented_shape():
    scene = _scene()
    clip = scene["clips"][0]
    inputs = pe.clip_fingerprint_inputs(
        clip,
        picture_keys=[None, "pictures/alpha", None, "pictures/beta"],
        video_keys=["videos/alpha"],
        audio_slots=(1,),
    )
    assert inputs["id"] == "clip_1"
    assert inputs["name"] == "Opening"
    assert inputs["duration"] == pytest.approx(4.0)
    assert inputs["pictures"] == [[2, "pictures/alpha"], [4, "pictures/beta"]]
    assert inputs["videos"] == [[1, "videos/alpha"]]
    assert inputs["audio_slots"] == [1]
    # holes are not actionable
    holes = pe.clip_fingerprint_inputs({"id": "c"}, picture_keys=[None, None], video_keys=[], audio_slots=())
    assert holes["id"] == "c"
    assert holes["name"] == ""
    assert holes["duration"] == pytest.approx(10.0)
    assert holes["pictures"] == []
    assert holes["videos"] == []
    assert holes["audio_slots"] == []


def test_clip_fingerprint_inputs_normalize_duration_like_the_extender():
    for raw, expected in (
        (4.0, 4.0),
        (0.0, 0.25),
        (999.0, 150.0),
        ("7.5", 7.5),
        ("not-a-number", 10.0),
        (None, 10.0),
    ):
        inputs = pe.clip_fingerprint_inputs(
            {"id": "c", "duration": raw},
            picture_keys=[],
            video_keys=[],
            audio_slots=(),
        )
        assert inputs["duration"] == pytest.approx(expected)


# --------------------------------------------------------------------------------------
# 3. proposal identity and coverage
# --------------------------------------------------------------------------------------
def test_proposal_identity_tracks_entry_clip_ids_and_prompts():
    scene = _scene()
    base = _base(scene)
    components = _digests(scene)
    reference = pe.build_proposal(
        base_fingerprint=base,
        entries=[("clip_1", "prompt one"), ("clip_2", "prompt two")],
        components=components,
    )
    same = pe.build_proposal(
        base_fingerprint=base,
        entries=(
            pe.ProposalEntry(clip_id="clip_1", prompt="prompt one"),
            pe.ProposalEntry(clip_id="clip_2", prompt="prompt two"),
        ),
        components=components,
    )
    assert reference.identity == same.identity
    assert reference.schema_version == pe.PROPOSAL_SCHEMA_VERSION
    assert reference.base_fingerprint == base
    assert len(reference.identity) == 64

    prompt_changed = pe.build_proposal(
        base_fingerprint=base,
        entries=[("clip_1", "prompt ONE"), ("clip_2", "prompt two")],
        components=components,
    )
    id_changed = pe.build_proposal(
        base_fingerprint=base,
        entries=[("clip_9", "prompt one"), ("clip_2", "prompt two")],
        components=components,
    )
    reordered = pe.build_proposal(
        base_fingerprint=base,
        entries=[("clip_2", "prompt two"), ("clip_1", "prompt one")],
        components=components,
    )
    base_changed = pe.build_proposal(
        base_fingerprint=_base(_scene_copy_with_brief("different synthetic brief")),
        entries=[("clip_1", "prompt one"), ("clip_2", "prompt two")],
        components=components,
    )
    for other in (prompt_changed, id_changed, reordered, base_changed):
        assert other.identity != reference.identity


def _scene_copy_with_brief(brief):
    scene = _scene()
    scene["brief"] = brief
    return scene


def test_covered_and_uncovered_clip_ids_are_ordered():
    scene = _scene()
    proposal = _proposal(scene, entries=[("clip_2", "prompt two"), ("clip_1", "prompt one")])
    assert pe.covered_clip_ids(proposal) == ("clip_2", "clip_1")
    eligible = pe.eligible_clip_ids(scene["clips"])
    assert eligible == ("clip_1", "clip_2")
    assert pe.uncovered_clip_ids(proposal, eligible) == ()
    partial = _proposal(scene, entries=[("clip_1", "prompt one")])
    assert pe.uncovered_clip_ids(partial, eligible) == ("clip_2",)


def test_uncovered_clip_ids_excludes_validated_clips():
    scene = _scene()
    proposal = _proposal(scene, entries=[("clip_1", "prompt one")])
    scene["clips"][1]["validated"] = True
    eligible = pe.eligible_clip_ids(scene["clips"])
    assert eligible == ("clip_1",)
    assert pe.uncovered_clip_ids(proposal, eligible) == ()
    assert pe.eligible_clip_ids(_scene()["clips"]) == ("clip_1", "clip_2")


def test_merge_coverage_keeps_earlier_entries_byte_identical():
    scene = _scene()
    base = _base(scene)
    components = _digests(scene)
    previous = pe.build_proposal(
        base_fingerprint=base,
        entries=[("clip_1", "prompt one"), ("clip_2", "prompt two")],
        components=components,
    )
    merged = pe.merge_coverage(previous, [("clip_3", "prompt three")])
    assert merged.entries[:2] == previous.entries
    assert merged.entries[0] is previous.entries[0]
    assert merged.entries[1] is previous.entries[1]
    assert [entry.clip_id for entry in merged.entries] == ["clip_1", "clip_2", "clip_3"]
    assert merged.entries[2].prompt == "prompt three"
    assert merged.identity != previous.identity
    assert merged.base_fingerprint == previous.base_fingerprint
    assert merged.components == previous.components
    assert merged.schema_version == previous.schema_version
    assert pe.covered_clip_ids(merged) == ("clip_1", "clip_2", "clip_3")
    assert pe.uncovered_clip_ids(merged, ("clip_1", "clip_2", "clip_3", "clip_4")) == ("clip_4",)


# --------------------------------------------------------------------------------------
# 4. approval comparison from persisted digests (the F01 oracle)
# --------------------------------------------------------------------------------------
def test_approval_matches_only_the_exact_identity():
    scene = _scene()
    proposal = _proposal(scene)
    other_identity = proposal.identity[:-1] + ("0" if proposal.identity[-1] != "0" else "1")
    assert other_identity != proposal.identity
    assert pe.approval_matches(proposal, proposal.identity) is True
    assert pe.approval_matches(proposal, other_identity) is False
    assert pe.approval_matches(proposal, "") is False
    assert pe.approval_matches(proposal, None) is False
    # A hostile, non-ASCII approval (a hand-edited widget value) is a miss, never a
    # ``TypeError`` from ``hmac.compare_digest``.
    assert pe.approval_matches(proposal, "\u00fc" * 64) is False
    assert pe.approval_matches(proposal, proposal.identity + "\u00fc") is False
    assert pe.approval_matches(None, proposal.identity) is False
    assert pe.approval_matches(None, None) is False


def test_record_comparison_inputs_are_derived_from_record_only(tmp_path):
    scene = _scene()
    proposal, record = _write_proposal_and_read(tmp_path, scene)
    comparison = pe.record_comparison_inputs(record)
    assert comparison == {
        "components": dict(proposal.components),
        "covered": ("clip_1", "clip_2"),
        "eligible": (),
    }
    assert pe.record_comparison_inputs(None) is None


def test_record_persists_digests_and_no_raw_text(tmp_path):
    scene = _scene()
    proposal = _proposal(scene)
    pe.write_proposal(tmp_path, OWNER, proposal)
    raw = _record_path(tmp_path).read_bytes()
    record = pe.read_proposal(tmp_path, OWNER)
    assert record is not None
    # the digest vocabulary is persisted, raw base inputs are not
    assert dict(record.components) == dict(proposal.components)
    assert set(record.components) == set(pe.COMPONENT_KEYS)
    for value in record.components.values():
        assert len(value) == 64
        assert all(character in "0123456789abcdef" for character in value)
    for text in (scene["brief"], scene["system_prompt"], scene["model"]):
        assert text.encode("utf-8") not in raw
    for clip in scene["clips"]:
        assert clip["name"].encode("utf-8") not in raw
        assert clip["prompt"].encode("utf-8") not in raw


def test_stale_categories_brief(tmp_path):
    assert _categories_after(tmp_path, lambda scene: scene.update(brief="edited synthetic brief")) == (
        pe.CHANGE_BRIEF,
    )


def test_stale_categories_system_prompt(tmp_path):
    def mutate(scene):
        scene["system_prompt"] = "Write three synthetic prompts per clip."

    assert _categories_after(tmp_path, mutate) == (pe.CHANGE_SYSTEM_PROMPT,)


def test_stale_categories_model(tmp_path):
    def mutate(scene):
        scene["model"] = "synthetic/text-model-b"

    assert _categories_after(tmp_path, mutate) == (pe.CHANGE_MODEL,)


def test_stale_categories_picture_identity(tmp_path):
    def mutate(scene):
        scene["clips"][1]["pictures"][2] = "pictures/gamma-replaced"

    assert _categories_after(tmp_path, mutate) == (pe.CHANGE_CLIPS,)


def test_stale_categories_video_identity(tmp_path):
    def mutate(scene):
        scene["clips"][0]["videos"][1] = "videos/alpha-replaced"

    assert _categories_after(tmp_path, mutate) == (pe.CHANGE_CLIPS,)


@pytest.mark.parametrize(
    "mutation",
    [
        lambda clip: clip.update(name="Renamed"),
        lambda clip: clip.update(duration=6.25),
        lambda clip: clip.update(pictures={4: "pictures/delta"}),
        lambda clip: clip.update(audio_slots=(1, 2)),
    ],
    ids=["rename", "duration", "slot-assignment", "fixed-audio-selection"],
)
def test_stale_categories_clip_changes_are_clips_references(tmp_path, mutation):
    def mutate(scene):
        mutation(scene["clips"][0])

    assert _categories_after(tmp_path, mutate) == (pe.CHANGE_CLIPS,)


def test_stale_categories_clip_set_changes_are_clips_references(tmp_path):
    def add(scene):
        scene["clips"].append(
            {
                "id": "clip_3",
                "name": "Tail",
                "duration": 3.0,
                "validated": False,
                "prompt": "synthetic tail beat",
                "pictures": {},
                "videos": {},
                "audio_slots": (),
            }
        )

    def delete(scene):
        scene["clips"].pop(1)

    def reorder(scene):
        scene["clips"] = list(reversed(scene["clips"]))

    for mutate in (add, delete, reorder):
        root = tmp_path / getattr(mutate, "__name__", "case")
        root.mkdir()
        assert _categories_after(root, mutate) == (pe.CHANGE_CLIPS,)


def test_stale_categories_refresh(tmp_path):
    def mutate(scene):
        scene["refresh_revision"] = 7

    assert _categories_after(tmp_path, mutate) == (pe.CHANGE_REFRESH,)


def test_stale_categories_newly_eligible_clip(tmp_path):
    scene = _scene()
    scene["clips"].append(
        {
            "id": "clip_3",
            "name": "Tail",
            "duration": 3.0,
            "validated": True,
            "prompt": "synthetic tail beat",
            "pictures": {},
            "videos": {},
            "audio_slots": (),
        }
    )
    _proposal_value, record = _write_proposal_and_read(
        tmp_path, scene, entries=[("clip_1", "prompt one"), ("clip_2", "prompt two")]
    )
    previous = pe.record_comparison_inputs(record)
    assert previous["covered"] == ("clip_1", "clip_2")
    assert "clip_3" not in pe.eligible_clip_ids(scene["clips"])

    unvalidated = copy.deepcopy(scene)
    unvalidated["clips"][2]["validated"] = False
    current = {
        "components": _digests(unvalidated),
        "covered": pe.covered_clip_ids(record),
        "eligible": pe.eligible_clip_ids(unvalidated["clips"]),
    }
    assert current["components"] == dict(record.components)
    assert pe.approval_change_categories(previous, current) == (pe.CHANGE_NEWLY_ELIGIBLE,)


def test_stale_categories_two_edits_use_the_fixed_order(tmp_path):
    def mutate(scene):
        scene["brief"] = "edited synthetic brief"
        scene["model"] = "synthetic/text-model-c"

    assert _categories_after(tmp_path, mutate) == (pe.CHANGE_BRIEF, pe.CHANGE_MODEL)


def test_stale_categories_all_members_use_the_fixed_order(tmp_path):
    scene = _scene()
    _proposal_value, record = _write_proposal_and_read(
        tmp_path, scene, entries=[("clip_1", "prompt one"), ("clip_2", "prompt two")]
    )
    previous = pe.record_comparison_inputs(record)
    changed = copy.deepcopy(scene)
    changed["brief"] = "edited synthetic brief"
    changed["system_prompt"] = "edited synthetic system prompt"
    changed["model"] = "synthetic/text-model-d"
    changed["refresh_revision"] = 3
    changed["clips"][0]["pictures"][1] = "pictures/alpha-replaced"
    changed["clips"].append(
        {
            "id": "clip_3",
            "name": "Tail",
            "duration": 3.0,
            "validated": False,
            "prompt": "synthetic tail beat",
            "pictures": {},
            "videos": {},
            "audio_slots": (),
        }
    )
    current = {
        "components": _digests(changed),
        "covered": pe.covered_clip_ids(record),
        "eligible": pe.eligible_clip_ids(changed["clips"]),
    }
    assert pe.approval_change_categories(previous, current) == (
        pe.CHANGE_BRIEF,
        pe.CHANGE_SYSTEM_PROMPT,
        pe.CHANGE_MODEL,
        pe.CHANGE_CLIPS,
        pe.CHANGE_REFRESH,
        pe.CHANGE_NEWLY_ELIGIBLE,
    )


def test_stale_categories_are_unknown_for_incomplete_inputs(tmp_path):
    scene = _scene()
    _proposal_value, record = _write_proposal_and_read(tmp_path, scene)
    current = pe.record_comparison_inputs(record)
    assert pe.approval_change_categories({"covered": (), "eligible": ()}, current) == (pe.CHANGE_UNKNOWN,)
    assert pe.approval_change_categories(None, current) == (pe.CHANGE_UNKNOWN,)
    assert pe.approval_change_categories(current, None) == (pe.CHANGE_UNKNOWN,)
    assert pe.approval_change_categories(
        {"components": dict(record.components), "covered": ()}, current
    ) == (pe.CHANGE_UNKNOWN,)
    assert pe.approval_change_categories(
        {"components": dict(record.components), "eligible": ()}, current
    ) == (pe.CHANGE_UNKNOWN,)
    outside_vocabulary = dict(record.components)
    outside_vocabulary["future_component"] = "a" * 64
    assert pe.approval_change_categories(
        {"components": outside_vocabulary, "covered": (), "eligible": ()},
        {"components": dict(record.components), "covered": (), "eligible": ()},
    ) == (pe.CHANGE_UNKNOWN,)


def test_stale_categories_are_empty_for_an_unchanged_comparison(tmp_path):
    scene = _scene()
    _proposal_value, record = _write_proposal_and_read(tmp_path, scene)
    comparison = pe.record_comparison_inputs(record)
    assert pe.approval_change_categories(comparison, comparison) == ()
    current = {"components": _digests(scene), "covered": comparison["covered"], "eligible": ()}
    assert pe.approval_change_categories(comparison, current) == ()


def test_stale_categories_never_leave_the_closed_vocabulary(tmp_path):
    vocabulary = {
        pe.CHANGE_BRIEF,
        pe.CHANGE_SYSTEM_PROMPT,
        pe.CHANGE_MODEL,
        pe.CHANGE_CLIPS,
        pe.CHANGE_REFRESH,
        pe.CHANGE_NEWLY_ELIGIBLE,
        pe.CHANGE_UNKNOWN,
    }

    def brief(scene):
        scene["brief"] = "edited synthetic brief"

    def clips(scene):
        scene["clips"][0]["videos"] = {}

    def refresh(scene):
        scene["refresh_revision"] = 2

    for mutate in (brief, clips, refresh):
        root = tmp_path / mutate.__name__
        root.mkdir()
        categories = _categories_after(root, mutate)
        assert categories
        assert set(categories) <= vocabulary


# --------------------------------------------------------------------------------------
# 5. resolve_proposal: the three-row table and the zero-call rule
# --------------------------------------------------------------------------------------
def test_resolve_proposal_reuse_row(tmp_path):
    scene = _scene()
    proposal, record = _write_proposal_and_read(tmp_path, scene)
    verdict = pe.resolve_proposal(
        record,
        base_fingerprint=_base(scene),
        eligible=pe.eligible_clip_ids(scene["clips"]),
    )
    assert verdict["action"] == "reuse"
    assert verdict["requested_ids"] == ()
    assert verdict["proposal"] is record
    assert verdict["proposal"].identity == proposal.identity
    assert pe.request_required(verdict) is False


def test_resolve_proposal_reuse_row_includes_a_newly_validated_covered_clip(tmp_path):
    scene = _scene()
    _proposal_value, record = _write_proposal_and_read(tmp_path, scene)
    locked = copy.deepcopy(scene)
    locked["clips"][1]["validated"] = True
    verdict = pe.resolve_proposal(
        record,
        base_fingerprint=_base(locked),
        eligible=pe.eligible_clip_ids(locked["clips"]),
    )
    assert verdict["action"] == "reuse"
    assert verdict["requested_ids"] == ()
    assert pe.request_required(verdict) is False


def test_resolve_proposal_supplement_row(tmp_path):
    scene = _scene()
    _proposal_value, record = _write_proposal_and_read(tmp_path, scene, entries=[("clip_1", "prompt one")])
    verdict = pe.resolve_proposal(
        record,
        base_fingerprint=_base(scene),
        eligible=("clip_1", "clip_2"),
    )
    assert verdict["action"] == "supplement"
    assert verdict["requested_ids"] == ("clip_2",)
    assert verdict["proposal"] is record
    assert pe.request_required(verdict) is True


def test_resolve_proposal_full_row_for_a_base_edit(tmp_path):
    scene = _scene()
    _proposal_value, record = _write_proposal_and_read(tmp_path, scene)
    edited = copy.deepcopy(scene)
    edited["brief"] = "edited synthetic brief"
    verdict = pe.resolve_proposal(
        record,
        base_fingerprint=_base(edited),
        eligible=("clip_1", "clip_2"),
    )
    assert verdict["action"] == "full"
    assert verdict["requested_ids"] == ("clip_1", "clip_2")
    assert verdict["proposal"] is None
    assert pe.request_required(verdict) is True


def test_resolve_proposal_full_row_for_explicit_refresh(tmp_path):
    scene = _scene()
    _proposal_value, record = _write_proposal_and_read(tmp_path, scene)
    refreshed = copy.deepcopy(scene)
    refreshed["refresh_revision"] = 1
    verdict = pe.resolve_proposal(
        record,
        base_fingerprint=_base(refreshed),
        eligible=("clip_1", "clip_2"),
    )
    assert verdict["action"] == "full"
    assert verdict["requested_ids"] == ("clip_1", "clip_2")
    assert verdict["proposal"] is None


def test_resolve_proposal_full_row_without_a_record():
    scene = _scene()
    verdict = pe.resolve_proposal(None, base_fingerprint=_base(scene), eligible=("clip_1", "clip_2"))
    assert verdict["action"] == "full"
    assert verdict["requested_ids"] == ("clip_1", "clip_2")
    assert verdict["proposal"] is None


def test_resolve_proposal_empty_eligible_set_requests_nothing():
    scene = _scene()
    for clip in scene["clips"]:
        clip["validated"] = True
    eligible = pe.eligible_clip_ids(scene["clips"])
    assert eligible == ()
    verdict = pe.resolve_proposal(None, base_fingerprint=_base(scene), eligible=eligible)
    assert verdict["action"] == "full"
    assert verdict["requested_ids"] == ()
    assert verdict["proposal"] is None
    assert pe.request_required(verdict) is False


def test_request_required_follows_the_requested_ids():
    assert pe.request_required({"action": "reuse", "requested_ids": (), "proposal": None}) is False
    assert pe.request_required({"action": "full", "requested_ids": (), "proposal": None}) is False
    assert pe.request_required({"action": "full", "requested_ids": ("clip_1",), "proposal": None}) is True
    assert pe.request_required({"action": "supplement", "requested_ids": ("clip_2",), "proposal": None}) is True


def test_empty_proposal_round_trips_through_the_record_and_reuses(tmp_path):
    scene = _scene()
    for clip in scene["clips"]:
        clip["validated"] = True
    empty = pe.build_proposal(base_fingerprint=_base(scene), entries=(), components=_digests(scene))
    assert empty.entries == ()
    pe.write_proposal(tmp_path, OWNER, empty)
    record = pe.read_proposal(tmp_path, OWNER)
    assert record is not None
    assert record == empty
    assert record.identity == empty.identity
    verdict = pe.resolve_proposal(record, base_fingerprint=_base(scene), eligible=())
    assert verdict["action"] == "reuse"
    assert verdict["requested_ids"] == ()
    assert verdict["proposal"].identity == empty.identity
    assert pe.request_required(verdict) is False


# --------------------------------------------------------------------------------------
# 6. record round-trip and tolerant read
# --------------------------------------------------------------------------------------
def test_record_round_trip_preserves_the_whole_value(tmp_path):
    scene = _scene()
    proposal = _proposal(scene)
    pe.write_proposal(tmp_path, OWNER, proposal)
    record = pe.read_proposal(tmp_path, OWNER)
    assert record is not None
    assert record == proposal
    assert record.schema_version == proposal.schema_version
    assert record.base_fingerprint == proposal.base_fingerprint
    assert record.identity == proposal.identity
    assert record.entries == proposal.entries
    assert dict(record.components) == dict(proposal.components)


def test_read_proposal_returns_none_for_a_missing_record(tmp_path):
    assert pe.read_proposal(tmp_path, OWNER) is None
    assert pe.read_proposal(tmp_path, "never-written-owner") is None
    assert not _record_path(tmp_path).exists()


@pytest.mark.parametrize(
    "hostile",
    [
        "truncated",
        "invalid-json",
        "schema-version-99",
        "list-payload",
        "none-identity",
        "non-ascii-identity",
        "mismatched-identity",
        "missing-components",
        "non-digest-component",
        "not-a-mapping-component",
        "empty-bytes",
    ],
)
def test_read_proposal_tolerates_hostile_input(tmp_path, hostile):
    if hostile == "truncated":
        raw = _record_path(tmp_path)
        _write_proposal_and_read(tmp_path, _scene())
        raw.write_bytes(raw.read_bytes()[:20])
    elif hostile == "invalid-json":
        _write_raw(tmp_path, b"{not json")
    elif hostile == "empty-bytes":
        _write_raw(tmp_path, b"")
    else:
        payload = _payload_from_disk(tmp_path)
        if hostile == "schema-version-99":
            payload["schema_version"] = 99
        elif hostile == "list-payload":
            payload = [payload]
        elif hostile == "none-identity":
            payload["identity"] = None
        elif hostile == "non-ascii-identity":
            # A record hand-edited or encoding-corrupted to hold non-ASCII text:
            # `hmac.compare_digest` raises TypeError for it, so the reader must reject it by
            # digest shape before comparing instead of raising into the node.
            payload["identity"] = "\u00fc" * 64
        elif hostile == "mismatched-identity":
            # A well-formed digest that is not the digest of this base plus these entries.
            payload["identity"] = "b" * 64
        elif hostile == "missing-components":
            payload.pop("components")
        elif hostile == "non-digest-component":
            payload["components"]["brief"] = "not-a-hex-digest"
        elif hostile == "not-a-mapping-component":
            payload["components"] = ["brief"]
        _write_raw(tmp_path, payload)
    assert pe.read_proposal(tmp_path, OWNER) is None


def test_read_proposal_rejects_unknown_schema_and_shapes(tmp_path):
    payload = _payload_from_disk(tmp_path)
    payload["entries"] = [{"clip_id": "clip_1"}]
    _write_raw(tmp_path, payload)
    assert pe.read_proposal(tmp_path, OWNER) is None
    payload = _payload_from_disk(tmp_path)
    payload["base_fingerprint"] = None
    _write_raw(tmp_path, payload)
    assert pe.read_proposal(tmp_path, OWNER) is None
    payload = _payload_from_disk(tmp_path)
    payload["schema_version"] = True
    _write_raw(tmp_path, payload)
    assert pe.read_proposal(tmp_path, OWNER) is None


def test_read_proposal_recomputes_the_identity_instead_of_trusting_it(tmp_path):
    """F7: the record is self-verifying, so a matching stored identity is never enough."""
    payload = _payload_from_disk(tmp_path)
    self_consistent = pe.read_proposal(tmp_path, OWNER)
    assert self_consistent is not None

    tampered = copy.deepcopy(payload)
    tampered["entries"] = [
        {"clip_id": "clip_1", "prompt": "a different synthetic prompt"},
        {"clip_id": "clip_2", "prompt": "another different synthetic prompt"},
    ]
    assert tampered["identity"] == payload["identity"]
    _write_raw(tmp_path, tampered)
    assert pe.read_proposal(tmp_path, OWNER) is None

    # An extra entry the stored identity never covered is unusable in the same way.
    tampered = copy.deepcopy(payload)
    tampered["entries"] = list(payload["entries"]) + [
        {"clip_id": "clip_3", "prompt": "an appended synthetic prompt"}
    ]
    _write_raw(tmp_path, tampered)
    assert pe.read_proposal(tmp_path, OWNER) is None

    # The untouched, self-consistent record still reads back.
    _write_raw(tmp_path, payload)
    assert pe.read_proposal(tmp_path, OWNER) == self_consistent


def test_read_proposal_rejects_an_oversized_record(tmp_path):
    payload = _payload_from_disk(tmp_path)
    oversized = b'{"schema_version":1,"pad":"' + b"x" * pe.PROPOSAL_MAX_BYTES + b'"}'
    _write_raw(tmp_path, oversized)
    assert len(oversized) > pe.PROPOSAL_MAX_BYTES
    assert payload["schema_version"] == pe.PROPOSAL_SCHEMA_VERSION
    assert pe.read_proposal(tmp_path, OWNER) is None


def test_read_proposal_never_writes(tmp_path):
    _write_proposal_and_read(tmp_path, _scene())
    before = sorted(path.name for path in pe.proposal_root(tmp_path).iterdir())
    sizes = {path.name: path.stat().st_size for path in pe.proposal_root(tmp_path).iterdir()}
    for _ in range(3):
        pe.read_proposal(tmp_path, OWNER)
    after = sorted(path.name for path in pe.proposal_root(tmp_path).iterdir())
    assert after == before
    assert {path.name: path.stat().st_size for path in pe.proposal_root(tmp_path).iterdir()} == sizes


# --------------------------------------------------------------------------------------
# 7. atomicity and bounds
# --------------------------------------------------------------------------------------
def test_write_refuses_unserializable_payload_without_residue(tmp_path):
    scene = _scene()
    good = _proposal(scene)
    pe.write_proposal(tmp_path, OWNER, good)
    before_bytes = _record_path(tmp_path).read_bytes()
    before_names = sorted(path.name for path in pe.proposal_root(tmp_path).iterdir())

    hostile = dataclasses.replace(good, components={"brief": object()})
    with pytest.raises(pe.EnhancementError):
        pe.write_proposal(tmp_path, OWNER, hostile)

    after_names = sorted(path.name for path in pe.proposal_root(tmp_path).iterdir())
    assert after_names == before_names
    assert not [name for name in after_names if name.endswith(".tmp")]
    assert _record_path(tmp_path).read_bytes() == before_bytes
    assert pe.read_proposal(tmp_path, OWNER) == good


def test_write_refuses_oversized_payload_without_writing(tmp_path):
    scene = _scene()
    oversized = pe.build_proposal(
        base_fingerprint=_base(scene),
        entries=[("clip_1", "x" * (pe.PROPOSAL_MAX_BYTES + 64))],
        components=_digests(scene),
    )
    with pytest.raises(pe.EnhancementError):
        pe.write_proposal(tmp_path, OWNER, oversized)
    root = pe.proposal_root(tmp_path)
    assert not root.exists() or list(root.iterdir()) == []
    assert pe.read_proposal(tmp_path, OWNER) is None


def test_write_keeps_a_bounded_newest_wins_history(tmp_path):
    scene = _scene()
    total = pe.PROPOSAL_KEEP + 2
    for index in range(total):
        proposal = pe.build_proposal(
            base_fingerprint=_base(scene),
            entries=[("clip_1", "synthetic prompt " + str(index))],
            components=_digests(scene),
        )
        pe.write_proposal(tmp_path, OWNER, proposal)
    root = pe.proposal_root(tmp_path)
    names = sorted(path.name for path in root.iterdir())
    assert len(names) <= pe.PROPOSAL_KEEP
    assert not [name for name in names if name.endswith(".tmp")]
    newest = pe.read_proposal(tmp_path, OWNER)
    assert newest is not None
    assert newest.entries[0].prompt == "synthetic prompt " + str(total - 1)
    # a different owner keeps its own bounded record
    other_scene = _scene()
    other = pe.build_proposal(
        base_fingerprint=_base(other_scene),
        entries=[("clip_1", "other owner synthetic prompt")],
        components=_digests(other_scene),
    )
    pe.write_proposal(tmp_path, "owner_other", other)
    assert pe.read_proposal(tmp_path, "owner_other") is not None
    assert pe.read_proposal(tmp_path, OWNER).entries[0].prompt == "synthetic prompt " + str(total - 1)
    assert len(sorted(path.name for path in root.iterdir())) <= pe.PROPOSAL_KEEP * 2


def test_record_stem_is_sanitized_and_proposal_root_is_the_named_directory(tmp_path):
    assert pe.proposal_root(tmp_path) == tmp_path / pe.PROPOSAL_DIR_NAME
    assert pe.proposal_root(tmp_path) == tmp_path / "prompt_enhancement"
    assert pe.record_stem("owner_synthetic") == "owner_synthetic"
    for hostile in ("../escape", "..\\escape", "C:/absolute/path", ".."):
        stem = pe.record_stem(hostile)
        assert "/" not in stem
        assert "\\" not in stem
        assert ":" not in stem
        assert stem
    pe.write_proposal(tmp_path, "../escape", _proposal(_scene()))
    written = [path for path in tmp_path.rglob("*.json")]
    assert len(written) == 1
    assert written[0].parent == pe.proposal_root(tmp_path)


# --------------------------------------------------------------------------------------
# 8. step 02: carrier envelope grammar, scope routing, one-entry replacement and
#    compare-and-swap publication.  Every fixture is synthetic; the store is a
#    ``tmp_path`` cache root and the carrier functions read no environment.
# --------------------------------------------------------------------------------------
def _carrier_text(payload):
    """One carrier value as the widget would carry it: compact JSON text."""
    return json.dumps(payload, separators=(",", ":"))


def _prepare_action(nonce="nonce-1", scope=pe.SCOPE_ALL):
    return {"kind": "prepare", "scope": scope, "nonce": nonce}


def _regenerate_action(scope, nonce="nonce-2"):
    return {"kind": "regenerate", "scope": scope, "nonce": nonce}


def _record_names(cache_root):
    return sorted(path.name for path in pe.proposal_root(cache_root).iterdir())


def test_parse_carrier_accepts_exactly_the_closed_envelope_set():
    identity = _proposal(_scene()).identity
    assert pe.parse_carrier("") == {"kind": "empty"}
    assert pe.parse_carrier("   \t\n ") == {"kind": "empty"}
    assert pe.parse_carrier(None) == {"kind": "empty"}
    assert pe.parse_carrier(identity) == {"kind": "approval", "identity": identity}
    # the accepted approval value is the identity the approval path itself compares
    assert pe.approval_matches(_proposal(_scene()), pe.parse_carrier(identity)["identity"]) is True
    assert pe.parse_carrier(_carrier_text({"kind": "auto", "token": "t-1"})) == {
        "kind": "auto",
        "token": "t-1",
    }
    assert pe.parse_carrier(
        "  " + _carrier_text({"kind": "prepare", "scope": "all", "nonce": "n-1"}) + "\n"
    ) == {"kind": "prepare", "scope": "all", "nonce": "n-1"}
    assert pe.parse_carrier(_carrier_text({"kind": "prepare", "scope": "clip_2", "nonce": "n-3"})) == {
        "kind": "prepare",
        "scope": "clip_2",
        "nonce": "n-3",
    }
    assert pe.parse_carrier(
        _carrier_text({"kind": "regenerate", "scope": "clip_2", "nonce": "n-2"})
    ) == {"kind": "regenerate", "scope": "clip_2", "nonce": "n-2"}


CARRIER_REFUSALS = [
    (_carrier_text({"kind": "carrier-marker-kind", "token": "t-1"}), "carrier-marker-kind"),
    (_carrier_text({"kind": "carrier-marker-kind", "scope": "all", "nonce": "n-1"}), "carrier-marker-kind"),
    (_carrier_text({"kind": "auto"}), None),
    (_carrier_text({"kind": "auto", "token": "   "}), None),
    (_carrier_text({"kind": "auto", "token": 7}), None),
    (
        _carrier_text({"kind": "auto", "token": "t-1", "scope": "carrier-marker-extra"}),
        "carrier-marker-extra",
    ),
    (_carrier_text({"kind": "auto", "token": "carrier-marker-token" + "t" * pe.MAX_CARRIER_TOKEN_CHARS}), "carrier-marker-token"),
    (_carrier_text({"kind": "prepare", "scope": "all"}), None),
    (_carrier_text({"kind": "prepare", "scope": "all", "nonce": "   "}), None),
    (_carrier_text({"kind": "prepare", "scope": "all", "nonce": 7}), None),
    (_carrier_text({"kind": "prepare", "scope": 7, "nonce": "n-1"}), None),
    (
        _carrier_text(
            {"kind": "prepare", "scope": "carrier-marker-scope" + "s" * pe.MAX_CARRIER_SCOPE_CHARS, "nonce": "n-1"}
        ),
        "carrier-marker-scope",
    ),
    (_carrier_text({"kind": "regenerate", "scope": "clip_2"}), None),
    (_carrier_text({"kind": "regenerate", "scope": "clip_2", "nonce": "n-2", "extra": "x"}), None),
    (
        _carrier_text({"kind": "auto", "token": "carrier-marker-over-long" + "z" * pe.MAX_CARRIER_CHARS}),
        "carrier-marker-over-long",
    ),
    ('[{"kind":"auto","token":"carrier-marker-array"}]', "carrier-marker-array"),
    ('"carrier-marker-scalar"', "carrier-marker-scalar"),
    ("carrier-marker-free-text", "carrier-marker-free-text"),
    ("42", None),
]


@pytest.mark.parametrize(
    "value,marker",
    CARRIER_REFUSALS,
    ids=[
        "unknown-kind-auto",
        "unknown-kind-prepare",
        "auto-without-token",
        "auto-blank-token",
        "auto-numeric-token",
        "auto-extra-member",
        "token-over-long",
        "prepare-without-nonce",
        "prepare-blank-nonce",
        "prepare-numeric-nonce",
        "prepare-numeric-scope",
        "scope-over-long",
        "regenerate-without-nonce",
        "regenerate-extra-member",
        "carrier-over-long",
        "json-array",
        "json-string-scalar",
        "free-text",
        "json-number",
    ],
)
def test_parse_carrier_refuses_every_other_non_empty_value_without_side_effects(
    tmp_path, value, marker
):
    # The raising environment is installed only around the call, exactly as the pure-surface
    # test at the end of this module does: leaving it installed would break pytest's own
    # terminal writer between tests.
    original_environ = os.environ
    os.environ = _RaisingMapping()
    try:
        with pytest.raises(pe.ConfigurationError) as info:
            pe.parse_carrier(value)
    finally:
        os.environ = original_environ
    error = info.value
    assert error.category == "carrier"
    assert error.message
    assert len(error.message) <= 400
    assert value.strip() not in error.message
    if marker is not None:
        assert marker not in error.message
    # a refused carrier writes no file and reads no environment
    assert list(tmp_path.iterdir()) == []
    assert not pe.proposal_root(tmp_path).exists()


def test_replace_entry_changes_one_entry_and_keeps_the_peers_byte_identical(tmp_path):
    scene = _scene()
    original = pe.build_proposal(
        base_fingerprint=_base(scene),
        entries=[
            ("clip_1", "<Picture 1> first synthetic beat"),
            ("clip_2", "<Picture 2> second synthetic beat"),
            ("clip_3", "third synthetic beat without tags"),
        ],
        components=_digests(scene),
    )
    replacement = "<Picture 2> a replacement synthetic beat for the middle clip"
    replaced = pe.replace_entry(original, "clip_2", replacement)
    assert replaced is not original
    assert [entry.clip_id for entry in replaced.entries] == ["clip_1", "clip_2", "clip_3"]
    assert replaced.entries[0] is original.entries[0]
    assert replaced.entries[2] is original.entries[2]
    assert replaced.entries[0].prompt == "<Picture 1> first synthetic beat"
    assert replaced.entries[2].prompt == "third synthetic beat without tags"
    assert replaced.entries[1].clip_id == "clip_2"
    assert replaced.entries[1].prompt == replacement
    assert replaced.base_fingerprint == original.base_fingerprint
    assert replaced.schema_version == original.schema_version
    assert dict(replaced.components) == dict(original.components)
    assert replaced.identity != original.identity
    assert replaced.identity == pe.proposal_identity(
        base_fingerprint=replaced.base_fingerprint, entries=replaced.entries
    )
    # the argument is never mutated and the earlier identity can never start a generation
    assert original.entries[1].prompt == "<Picture 2> second synthetic beat"
    assert pe.approval_matches(replaced, original.identity) is False
    # the replacement round-trips, and the store's own identity recompute still verifies
    pe.write_proposal(tmp_path, OWNER, replaced)
    record = pe.read_proposal(tmp_path, OWNER)
    assert record is not None
    assert record.identity == replaced.identity
    assert record.entries[0] == original.entries[0]
    assert record.entries[1].prompt == replacement
    assert pe.approval_matches(record, replaced.identity) is True


def test_replace_entry_refuses_uncovered_or_invalid_prompts_without_writing(tmp_path):
    original = _proposal(_scene())
    before = copy.deepcopy(original)
    with pytest.raises(pe.ValidationError) as info:
        pe.replace_entry(original, "clip_3", "a synthetic beat")
    assert info.value.category == "coverage"
    for prompt in ("", "   \t\n "):
        with pytest.raises(pe.ValidationError) as info:
            pe.replace_entry(original, "clip_1", prompt)
        assert info.value.category == "coverage"
    with pytest.raises(pe.ValidationError) as info:
        pe.replace_entry(original, "clip_1", "x" * (pe.MAX_OUTPUT_PROMPT_CHARS + 1))
    assert info.value.category == "coverage"
    assert str(pe.MAX_OUTPUT_PROMPT_CHARS) in info.value.message
    # exactly at the bound is accepted, so the refusal is the bound and not a lower one
    at_bound = pe.replace_entry(original, "clip_1", "x" * pe.MAX_OUTPUT_PROMPT_CHARS)
    assert at_bound.entries[0].prompt == "x" * pe.MAX_OUTPUT_PROMPT_CHARS
    # no refusal wrote anything and the argument is untouched
    assert original == before
    assert list(tmp_path.iterdir()) == []
    assert not pe.proposal_root(tmp_path).exists()


def test_publish_proposal_writes_when_the_base_record_is_still_the_stored_one(tmp_path):
    scene = _scene()
    original, record = _write_proposal_and_read(tmp_path, scene)
    replacement = pe.replace_entry(record, "clip_1", "a fresh synthetic first prompt")
    assert pe.publish_proposal(tmp_path, OWNER, replacement, expected_identity=record.identity) is True
    stored = pe.read_proposal(tmp_path, OWNER)
    assert stored is not None
    assert stored.identity == replacement.identity
    assert stored.entries[0].prompt == "a fresh synthetic first prompt"
    assert stored.entries[1] == record.entries[1]
    assert pe.approval_matches(stored, replacement.identity) is True
    assert pe.approval_matches(stored, original.identity) is False
    # the existing newest-wins ring kept the previous record beside the new one
    names = _record_names(tmp_path)
    assert len(names) == 2
    assert pe.record_stem(OWNER) + ".1.json" in names
    assert not [name for name in names if name.endswith(".tmp")]


def test_publish_proposal_refuses_a_stale_expected_identity_without_residue(tmp_path):
    scene = _scene()
    _original, record = _write_proposal_and_read(tmp_path, scene)
    winner = pe.replace_entry(record, "clip_1", "the winning synthetic prompt")
    assert pe.publish_proposal(tmp_path, OWNER, winner, expected_identity=record.identity) is True
    stored_bytes = _record_path(tmp_path).read_bytes()
    stored_names = _record_names(tmp_path)
    # a second writer still holding the old identity writes nothing at all
    loser = pe.replace_entry(record, "clip_2", "the losing synthetic prompt")
    assert pe.publish_proposal(tmp_path, OWNER, loser, expected_identity=record.identity) is False
    assert _record_path(tmp_path).read_bytes() == stored_bytes
    assert _record_names(tmp_path) == stored_names
    assert not list(pe.proposal_root(tmp_path).glob("*.tmp"))
    assert pe.read_proposal(tmp_path, OWNER).identity == winner.identity
    # a digest that was never the stored record is the same clean miss
    other = pe.replace_entry(record, "clip_2", "another losing synthetic prompt")
    assert pe.publish_proposal(tmp_path, OWNER, other, expected_identity="b" * 64) is False
    assert _record_path(tmp_path).read_bytes() == stored_bytes
    assert _record_names(tmp_path) == stored_names


def test_publish_proposal_with_no_expected_identity_requires_an_empty_store(tmp_path):
    scene = _scene()
    fresh = _proposal(scene)
    assert pe.read_proposal(tmp_path, OWNER) is None
    assert pe.publish_proposal(tmp_path, OWNER, fresh, expected_identity=None) is True
    assert pe.read_proposal(tmp_path, OWNER) == fresh
    later = pe.replace_entry(fresh, "clip_1", "a later synthetic prompt")
    before_bytes = _record_path(tmp_path).read_bytes()
    before_names = _record_names(tmp_path)
    # once a record exists, a None base no longer matches anything
    assert pe.publish_proposal(tmp_path, OWNER, later, expected_identity=None) is False
    assert _record_path(tmp_path).read_bytes() == before_bytes
    assert _record_names(tmp_path) == before_names


def test_publish_proposal_propagates_a_hostile_write_failure_without_residue(tmp_path):
    _proposal_value, record = _write_proposal_and_read(tmp_path, _scene())
    before_bytes = _record_path(tmp_path).read_bytes()
    before_names = _record_names(tmp_path)
    hostile = dataclasses.replace(record, components={"brief": object()})
    with pytest.raises(pe.EnhancementError):
        pe.publish_proposal(tmp_path, OWNER, hostile, expected_identity=record.identity)
    assert _record_path(tmp_path).read_bytes() == before_bytes
    assert _record_names(tmp_path) == before_names
    assert pe.read_proposal(tmp_path, OWNER) == record


def _publish_with_one_retry(cache_root, owner, derive, *, expected_identity):
    """The transaction policy the step pins around the store's compare-and-swap.

    The store itself never raises on a mismatch, it returns ``False``.  The caller
    re-resolves once from the freshly read record, and a second mismatch is the bounded
    write failure.  ``derive`` receives the freshly read record (``None`` for a first
    attempt that has no current record).
    """
    if pe.publish_proposal(cache_root, owner, derive(None), expected_identity=expected_identity):
        return True
    current = pe.read_proposal(cache_root, owner)
    if pe.publish_proposal(
        cache_root,
        owner,
        derive(current),
        expected_identity=None if current is None else current.identity,
    ):
        return True
    raise pe.EnhancementError(
        "write", "The proposal record changed while the action was being published."
    )


def test_the_compare_and_swap_retry_recovers_from_one_concurrent_write(tmp_path):
    _original, record = _write_proposal_and_read(tmp_path, _scene())
    winner = pe.replace_entry(record, "clip_1", "the winner synthetic prompt")
    assert pe.publish_proposal(tmp_path, OWNER, winner, expected_identity=record.identity) is True

    def derive(current):
        source = record if current is None else current
        return pe.replace_entry(source, "clip_2", "the retried synthetic prompt")

    assert _publish_with_one_retry(tmp_path, OWNER, derive, expected_identity=record.identity) is True
    stored = pe.read_proposal(tmp_path, OWNER)
    assert stored is not None
    assert stored.entries[1].prompt == "the retried synthetic prompt"
    assert stored.entries[0].prompt == "the winner synthetic prompt"


def test_two_consecutive_stale_attempts_surface_the_bounded_write_error(tmp_path):
    _original, record = _write_proposal_and_read(tmp_path, _scene())
    winner = pe.replace_entry(record, "clip_1", "the winner synthetic prompt")
    assert pe.publish_proposal(tmp_path, OWNER, winner, expected_identity=record.identity) is True
    before_names = _record_names(tmp_path)

    def derive(current):
        if current is not None:
            # a competing writer wins the race between our re-resolve and our retry write
            pe.write_proposal(
                tmp_path,
                OWNER,
                pe.replace_entry(current, "clip_2", "the competing synthetic prompt"),
            )
        return pe.replace_entry(record, "clip_1", "the losing synthetic prompt")

    with pytest.raises(pe.EnhancementError) as info:
        _publish_with_one_retry(tmp_path, OWNER, derive, expected_identity=record.identity)
    error = info.value
    assert error.category == "write"
    assert error.message
    assert len(error.message) <= 400
    assert "the losing synthetic prompt" not in error.message
    stored = pe.read_proposal(tmp_path, OWNER)
    assert stored is not None
    assert stored.entries[1].prompt == "the competing synthetic prompt"
    assert stored.entries[0].prompt == "the winner synthetic prompt"
    assert not list(pe.proposal_root(tmp_path).glob("*.tmp"))
    # the two failed attempts wrote nothing of their own; only the competing write rotated
    assert len(_record_names(tmp_path)) == len(before_names)


def test_action_plan_prepare_completes_coverage_with_the_zero_call_rule(tmp_path):
    scene = _scene()
    eligible = pe.eligible_clip_ids(scene["clips"])
    _proposal_value, record = _write_proposal_and_read(tmp_path, scene)
    reuse = pe.action_plan(
        record, base_fingerprint=_base(scene), eligible=eligible, action=_prepare_action()
    )
    assert reuse == {
        "requested_ids": (),
        "write": "none",
        "replace_clip_id": None,
        "expected_identity": record.identity,
    }
    assert pe.request_required(reuse) is False

    # a current record with one uncovered eligible clip: supplement exactly that id
    partial = _proposal(scene, entries=[("clip_1", "synthetic prompt for clip_1")])
    pe.write_proposal(tmp_path, OWNER, partial)
    partial_record = pe.read_proposal(tmp_path, OWNER)
    supplement = pe.action_plan(
        partial_record, base_fingerprint=_base(scene), eligible=eligible, action=_prepare_action()
    )
    assert supplement["requested_ids"] == ("clip_2",)
    assert supplement["write"] == "merge"
    assert supplement["replace_clip_id"] is None
    assert supplement["expected_identity"] == partial_record.identity
    assert pe.request_required(supplement) is True

    # a base edit makes the whole eligible set a full request bound to the stored record
    edited = copy.deepcopy(scene)
    edited["brief"] = "an edited synthetic brief"
    full = pe.action_plan(
        partial_record, base_fingerprint=_base(edited), eligible=eligible, action=_prepare_action()
    )
    assert full["requested_ids"] == eligible
    assert full["write"] == "full"
    assert full["replace_clip_id"] is None
    assert full["expected_identity"] == partial_record.identity
    assert pe.request_required(full) is True

    # no record at all: full over every eligible id, publishing only into an empty store
    first = pe.action_plan(
        None, base_fingerprint=_base(scene), eligible=eligible, action=_prepare_action()
    )
    assert first["requested_ids"] == eligible
    assert first["write"] == "full"
    assert first["expected_identity"] is None


def test_action_plan_regenerate_all_requests_every_eligible_id(tmp_path):
    scene = _scene()
    eligible = ("clip_1", "clip_2")
    _proposal_value, record = _write_proposal_and_read(tmp_path, scene)
    plan = pe.action_plan(
        record,
        base_fingerprint=_base(scene),
        eligible=eligible,
        action=_regenerate_action(pe.SCOPE_ALL),
    )
    assert plan["requested_ids"] == eligible
    assert plan["write"] == "full"
    assert plan["replace_clip_id"] is None
    assert plan["expected_identity"] == record.identity
    assert pe.request_required(plan) is True

    fresh = pe.action_plan(
        None,
        base_fingerprint=_base(scene),
        eligible=eligible,
        action=_regenerate_action(pe.SCOPE_ALL),
    )
    assert fresh["requested_ids"] == eligible
    assert fresh["write"] == "full"
    assert fresh["expected_identity"] is None

    # an empty eligible set asks for nothing, so no provider call is possible
    empty = pe.action_plan(
        None, base_fingerprint=_base(scene), eligible=(), action=_regenerate_action(pe.SCOPE_ALL)
    )
    assert empty["requested_ids"] == ()
    assert pe.request_required(empty) is False


def test_action_plan_empty_eligible_set_plans_no_write(tmp_path):
    """An all-validated set plans no request, so the publish path has nothing to write.

    The plan is the action's publication permission: with no eligible id there is no
    request, and a ``full`` write would replace the reviewed record with an empty proposal.
    """
    scene = _scene()
    _proposal_value, record = _write_proposal_and_read(tmp_path, scene)
    stored_bytes = _record_path(tmp_path).read_bytes()

    # Every Manual action over an empty eligible set: no ids, no write, same identity.
    for action in (_regenerate_action(pe.SCOPE_ALL), _prepare_action()):
        plan = pe.action_plan(
            record, base_fingerprint=_base(scene), eligible=(), action=action
        )
        assert plan == {
            "requested_ids": (),
            "write": "none",
            "replace_clip_id": None,
            "expected_identity": record.identity,
        }
        assert pe.request_required(plan) is False

    # A moved base would otherwise be the "full" verdict: still no write over nothing.
    edited = copy.deepcopy(scene)
    edited["brief"] = "an edited synthetic brief"
    for action in (_regenerate_action(pe.SCOPE_ALL), _prepare_action()):
        stale_plan = pe.action_plan(
            record,
            base_fingerprint=_base(edited),
            eligible=(),
            action=action,
        )
        assert stale_plan["requested_ids"] == ()
        assert stale_plan["write"] == "none"
        assert pe.request_required(stale_plan) is False

    # No record at all: the same no-write plan, bound to no identity.
    first = pe.action_plan(
        None,
        base_fingerprint=_base(scene),
        eligible=(),
        action=_regenerate_action(pe.SCOPE_ALL),
    )
    assert first["requested_ids"] == ()
    assert first["write"] == "none"
    assert first["expected_identity"] is None

    # Nothing reached the store, so the record is exactly what it was.
    assert _record_path(tmp_path).read_bytes() == stored_bytes


def test_action_plan_regenerate_one_clip_replaces_exactly_that_entry(tmp_path):
    scene = _scene()
    _proposal_value, record = _write_proposal_and_read(tmp_path, scene)
    plan = pe.action_plan(
        record,
        base_fingerprint=_base(scene),
        eligible=("clip_1", "clip_2"),
        action=_regenerate_action("clip_2"),
    )
    assert plan == {
        "requested_ids": ("clip_2",),
        "write": "replace",
        "replace_clip_id": "clip_2",
        "expected_identity": record.identity,
    }
    assert pe.request_required(plan) is True


@pytest.mark.parametrize(
    "record_kind,eligible,target",
    [
        ("none", ("clip_1", "clip_2"), "clip_1"),
        ("stale", ("clip_1", "clip_2"), "clip_1"),
        ("incomplete", ("clip_1", "clip_2", "clip_3"), "clip_2"),
        ("validated-target", ("clip_1",), "clip_2"),
    ],
    ids=["no-record", "stale-record", "incomplete-coverage", "validated-target"],
)
def test_action_plan_refuses_an_unsupported_one_clip_regeneration(
    tmp_path, record_kind, eligible, target
):
    scene = _scene()
    base = _base(scene)
    record = None
    stored_bytes = None
    if record_kind == "stale":
        _proposal_value, record = _write_proposal_and_read(tmp_path, scene)
        stored_bytes = _record_path(tmp_path).read_bytes()
        edited = copy.deepcopy(scene)
        edited["brief"] = "an edited synthetic brief"
        base = _base(edited)
    elif record_kind == "incomplete":
        partial = _proposal(scene, entries=[("clip_1", "synthetic prompt for clip_1")])
        pe.write_proposal(tmp_path, OWNER, partial)
        record = pe.read_proposal(tmp_path, OWNER)
        stored_bytes = _record_path(tmp_path).read_bytes()
    elif record_kind == "validated-target":
        _proposal_value, record = _write_proposal_and_read(
            tmp_path, scene, entries=[("clip_1", "synthetic prompt for clip_1")]
        )
        stored_bytes = _record_path(tmp_path).read_bytes()
    with pytest.raises(pe.ValidationError) as info:
        pe.action_plan(
            record, base_fingerprint=base, eligible=eligible, action=_regenerate_action(target)
        )
    assert info.value.category == "coverage"
    assert info.value.message
    assert len(info.value.message) <= 400
    # the refusal requests nothing and writes nothing
    if stored_bytes is not None:
        assert _record_path(tmp_path).read_bytes() == stored_bytes


def test_action_plan_refuses_a_carrier_that_names_no_manual_action():
    for action in (None, {"kind": "auto", "token": "t-1"}, {"kind": "empty"}, {"kind": "approval", "identity": "a" * 64}):
        with pytest.raises(pe.ConfigurationError) as info:
            pe.action_plan(
                None,
                base_fingerprint=_base(_scene()),
                eligible=("clip_1", "clip_2"),
                action=action,
            )
        assert info.value.category == "carrier"


def test_the_transaction_introduces_no_seed_and_no_prompt_text_beyond_the_target(tmp_path):
    scene = _scene()
    original = _proposal(scene)
    reseeded = copy.deepcopy(scene)
    for clip in reseeded["clips"]:
        clip["seed"] = clip["seed"] + 1000
    assert _base(reseeded) == _base(scene)
    replaced = pe.replace_entry(original, "clip_2", "an explicit replacement synthetic beat")
    peers = [entry for entry in replaced.entries if entry.clip_id != "clip_2"]
    originals = [entry for entry in original.entries if entry.clip_id != "clip_2"]
    assert peers == originals
    assert replaced.identity == pe.proposal_identity(
        base_fingerprint=replaced.base_fingerprint, entries=replaced.entries
    )
    assert replaced.identity != original.identity
    for shape in (
        pe.parse_carrier(_carrier_text({"kind": "auto", "token": "t-1"})),
        pe.parse_carrier(_carrier_text({"kind": "prepare", "scope": "all", "nonce": "n-1"})),
        pe.parse_carrier(_carrier_text({"kind": "regenerate", "scope": "clip_2", "nonce": "n-2"})),
    ):
        assert "seed" not in shape
    # the stored record is the only state and it carries no seed member either
    pe.write_proposal(tmp_path, OWNER, replaced)
    payload = json.loads(_record_path(tmp_path).read_text(encoding="utf-8"))
    assert "seed" not in json.dumps(payload)
    assert payload["identity"] == replaced.identity


# --------------------------------------------------------------------------------------
# no side effects, no environment
# --------------------------------------------------------------------------------------
def test_pure_calls_create_no_files(tmp_path):
    assert list(tmp_path.iterdir()) == []
    scene = _scene()
    _base(scene)
    _digests(scene)
    proposal = _proposal(scene)
    pe.proposal_identity(base_fingerprint=_base(scene), entries=proposal.entries)
    pe.eligible_clip_ids(scene["clips"])
    pe.covered_clip_ids(proposal)
    pe.uncovered_clip_ids(proposal, ("clip_1", "clip_2"))
    pe.merge_coverage(proposal, [("clip_3", "prompt three")])
    pe.approval_matches(proposal, proposal.identity)
    pe.record_comparison_inputs(proposal)
    pe.resolve_proposal(proposal, base_fingerprint=_base(scene), eligible=("clip_1",))
    pe.request_required({"action": "reuse", "requested_ids": (), "proposal": None})
    assert list(tmp_path.iterdir()) == []
    assert not pe.proposal_root(tmp_path).exists()


class _RaisingMapping:
    """A mapping that raises on any access, proving the surface reads no environment."""

    def __getitem__(self, key):
        raise AssertionError("environment read: " + str(key))

    def __setitem__(self, key, value):
        raise AssertionError("environment write: " + str(key))

    def __delitem__(self, key):
        raise AssertionError("environment delete: " + str(key))

    def __contains__(self, key):
        raise AssertionError("environment membership: " + str(key))

    def __iter__(self):
        raise AssertionError("environment iteration")

    def __len__(self):
        raise AssertionError("environment length")

    def get(self, key, default=None):
        raise AssertionError("environment read: " + str(key))

    def keys(self):
        raise AssertionError("environment keys")

    def items(self):
        raise AssertionError("environment items")

    def values(self):
        raise AssertionError("environment values")

    def copy(self):
        raise AssertionError("environment copy")


def test_surface_reads_no_environment(tmp_path):
    scene = _scene()
    proposal = _proposal(scene)
    original_environ = os.environ
    os.environ = _RaisingMapping()
    try:
        pe.write_proposal(tmp_path, OWNER, proposal)
        record = pe.read_proposal(tmp_path, OWNER)
        assert record is not None
        assert record == proposal
        assert pe.approval_matches(record, proposal.identity) is True
        assert pe.resolve_proposal(
            record,
            base_fingerprint=_base(scene),
            eligible=pe.eligible_clip_ids(scene["clips"]),
        )["action"] == "reuse"
        assert pe.approval_change_categories(
            pe.record_comparison_inputs(record), pe.record_comparison_inputs(record)
        ) == ()
    finally:
        os.environ = original_environ


# --------------------------------------------------------------------------------------
# step 03: provider adapter, request protocol and strict validation
#
# Every fixture below is synthetic and every request goes through an injected recording
# fake, so no socket is opened and no credential is read from the process environment.
# --------------------------------------------------------------------------------------
PROVIDER_KEY = "synthetic-not-a-real-credential-0000"
FIXED_ENDPOINT = "https://router.requesty.ai/v1/chat/completions"


def _request_clip(
    clip_id,
    *,
    label="Synthetic clip",
    duration=4.0,
    pictures=(1,),
    assets=None,
    videos=(),
    audio=(1,),
):
    return pe.RequestClip(
        clip_id=clip_id,
        label=label,
        duration_seconds=duration,
        picture_slots=tuple(pictures),
        video_slots=tuple(videos),
        audio_slots=tuple(audio),
        picture_assets=tuple(assets or ()),
    )


def _request_image(asset_id, *, data=b"synthetic-image-one", mime="image/png", name="synthetic-name.png"):
    return pe.RequestImage(asset_id=asset_id, display_name=name, mime=mime, data=data)


def _request_scene(
    *,
    clips=None,
    images=(),
    model="synthetic/model-a",
    system_prompt="Synthetic system prompt for the contract suite.",
    brief="A synthetic brief about geometry.",
):
    return pe.SceneRequest(
        system_prompt=system_prompt,
        brief=brief,
        model=model,
        clips=tuple(clips if clips is not None else (_request_clip("clip_1"),)),
        images=tuple(images),
    )


def _env(key=PROVIDER_KEY):
    return {} if key is None else {pe.API_KEY_ENV: key}


class _RecordingTransport:
    """Records one ``(url, headers, body, timeout)`` tuple per call and opens no socket."""

    def __init__(self, body=b"", *, status=200, error=None):
        self.calls = []
        self.body = body
        self.status = status
        self.error = error

    def __call__(self, url, headers, body, timeout):
        self.calls.append((url, dict(headers or {}), body, timeout))
        if self.error is not None:
            raise self.error
        return self.status, self.body


def _chat_envelope(content):
    return json.dumps(
        {"choices": [{"message": {"role": "assistant", "content": content}}]}
    ).encode("utf-8")


def _answer(prompts):
    return _chat_envelope(json.dumps({"prompts": prompts}))


def _http_error(status, body=b"", url=FIXED_ENDPOINT):
    return urllib.error.HTTPError(url, status, "synthetic error", {}, io.BytesIO(body))


def _parts(body):
    """The user message parts of one recorded request body."""
    payload = json.loads(body.decode("utf-8"))
    assert payload["messages"][-1]["role"] == "user"
    return payload["messages"][-1]["content"]


def _payload_scene():
    """Two clips sharing picture slot 3, independent audio selections, deduped images."""
    return _request_scene(
        clips=(
            _request_clip(
                "clip_1",
                label="Opening",
                duration=4.0,
                pictures=(1, 3),
                assets=("asset-shared", "sha256:" + "a" * 64),
                videos=(1,),
                audio=(1,),
            ),
            _request_clip(
                "clip_2",
                label="Middle",
                duration=5.5,
                pictures=(3,),
                assets=("asset-shared",),
                videos=(),
                audio=(1, 2),
            ),
        ),
        images=(
            _request_image("asset-shared", data=b"synthetic-shared-image", name="pictures/alpha.png"),
            _request_image(
                "sha256:" + "a" * 64,
                data=b"synthetic-local-image",
                name="C:\\Users\\synthetic\\beta.png",
            ),
        ),
    )


def _coverage_scene():
    return _request_scene(
        clips=(
            _request_clip("clip_1", pictures=(1, 2, 3), videos=(1,), audio=(1,)),
            _request_clip("clip_2", pictures=(1,), videos=(), audio=(1,)),
            _request_clip("clip_3", pictures=(1,), videos=(), audio=(1,)),
        )
    )


def _wide_scene(clip_count, images):
    clips = tuple(
        _request_clip(f"clip_{index}", pictures=(1, 2, 3, 4, 5, 6, 7, 8), audio=(1,))
        for index in range(1, clip_count + 1)
    )
    return _request_scene(clips=clips, images=tuple(images))


# --------------------------------------------------------------------------------------
# configuration: fixed destination, credential read only when a call is made
# --------------------------------------------------------------------------------------
def test_provider_constants_match_the_contract():
    assert pe.PROVIDER_BASE_URL == "https://router.requesty.ai/v1"
    assert pe.CHAT_COMPLETIONS_PATH == "/chat/completions"
    assert pe.API_KEY_ENV == "OPENAI_API_KEY"
    assert pe.DEFAULT_TIMEOUT_SECONDS == 120.0
    assert pe.MAX_RESPONSE_BYTES == 2_000_000
    assert pe.MAX_REQUEST_BYTES == 24_000_000
    assert pe.MAX_IMAGES_PER_GENERATION == 9
    assert pe.MAX_OUTPUT_PROMPT_CHARS == 8000
    assert pe.MAX_OUTPUT_PROMPT_CHARS == pe.MAX_ENTRY_CHARS


def test_max_request_images_scales_per_clip_not_per_request():
    assert pe.max_request_images(0) == 9
    assert pe.max_request_images(1) == 9
    assert pe.max_request_images(2) == 18
    assert pe.max_request_images(3) == 27
    assert pe.max_request_images(-5) == 9
    assert pe.max_request_images("3") == 27
    assert pe.max_request_images(None) == 9


def test_resolve_provider_config_returns_the_fixed_destination():
    key, url = pe.resolve_provider_config("synthetic/model-a", env=_env())
    assert key == PROVIDER_KEY
    assert url == FIXED_ENDPOINT
    assert url == pe.PROVIDER_BASE_URL + pe.CHAT_COMPLETIONS_PATH
    for blank in ("", "   ", "\t\n"):
        with pytest.raises(pe.ConfigurationError) as info:
            pe.resolve_provider_config(blank, env=_env())
        assert "model" in info.value.message.lower()
    for env in ({}, {pe.API_KEY_ENV: ""}, {pe.API_KEY_ENV: "   "}, {pe.API_KEY_ENV: None}):
        with pytest.raises(pe.ConfigurationError) as info:
            pe.resolve_provider_config("synthetic/model-a", env=env)
        assert pe.API_KEY_ENV in info.value.message


def test_configuration_error_never_echoes_the_key():
    with pytest.raises(pe.ConfigurationError) as info:
        pe.resolve_provider_config("", env=_env())
    message = info.value.message
    assert PROVIDER_KEY not in message
    assert PROVIDER_KEY[:8] not in message
    assert not any(character.isdigit() for character in message)


def test_configuration_gate_rejects_an_empty_model_with_zero_calls():
    transport = _RecordingTransport(_answer([{"clip_id": "clip_1", "prompt": "synthetic"}]))
    with pytest.raises(pe.ConfigurationError) as info:
        pe.request_proposal(_request_scene(model=""), ("clip_1",), transport=transport, env=_env())
    assert "model" in info.value.message.lower()
    assert transport.calls == []


def test_configuration_gate_rejects_a_missing_or_blank_key_with_zero_calls():
    for env in ({}, {pe.API_KEY_ENV: ""}, {pe.API_KEY_ENV: "   "}):
        transport = _RecordingTransport(_answer([{"clip_id": "clip_1", "prompt": "synthetic"}]))
        with pytest.raises(pe.ConfigurationError) as info:
            pe.request_proposal(_request_scene(), ("clip_1",), transport=transport, env=env)
        assert pe.API_KEY_ENV in info.value.message
        assert transport.calls == []


def test_fixed_destination_cannot_be_overridden_by_a_scene_or_the_environment():
    scene = _request_scene()
    # a scene carrying an unexpected base_url value still posts to the fixed endpoint
    object.__setattr__(scene, "base_url", "https://evil.invalid/v1")
    env = {
        pe.API_KEY_ENV: PROVIDER_KEY,
        "OPENAI_BASE_URL": "https://evil.invalid/v1",
        "OPENAI_API_BASE": "https://evil.invalid/v1",
        "PROVIDER_BASE_URL": "https://evil.invalid/v1",
    }
    transport = _RecordingTransport(_answer([{"clip_id": "clip_1", "prompt": "synthetic"}]))
    entries = pe.request_proposal(scene, ("clip_1",), transport=transport, env=env)
    assert [entry.clip_id for entry in entries] == ["clip_1"]
    url, headers, body, timeout = transport.calls[0]
    assert url == FIXED_ENDPOINT
    assert "evil.invalid" not in url
    assert headers["Authorization"] == "Bearer " + PROVIDER_KEY
    assert headers["Content-Type"] == "application/json"
    assert b"evil.invalid" not in body
    assert timeout == pe.DEFAULT_TIMEOUT_SECONDS


def test_request_proposal_accepts_no_base_url_parameter():
    with pytest.raises(TypeError):
        pe.request_proposal(_request_scene(), ("clip_1",), base_url="https://evil.invalid/v1")


def test_a_locally_rejected_request_never_reads_the_key(monkeypatch):
    monkeypatch.setattr(pe, "MAX_REQUEST_BYTES", 1024)
    scene = _request_scene(images=(_request_image("asset-big", data=b"x" * 65536),))
    transport = _RecordingTransport(b"")
    with pytest.raises(pe.EnhancementError):
        pe.request_proposal(scene, ("clip_1",), transport=transport, env=_RaisingMapping())
    assert transport.calls == []


def test_the_default_transport_is_never_used_by_the_tests(monkeypatch):
    used = []

    def recording_default(url, headers, body, timeout):
        used.append((url, headers, body, timeout))
        return 200, _answer([{"clip_id": "clip_1", "prompt": "from the default transport"}])

    monkeypatch.setattr(pe, "urllib_transport", recording_default)
    injected = _RecordingTransport(_answer([{"clip_id": "clip_1", "prompt": "synthetic"}]))
    assert pe.request_proposal(_request_scene(), ("clip_1",), transport=injected, env=_env())
    failing = _RecordingTransport(error=TimeoutError("synthetic timeout"))
    with pytest.raises(pe.ProviderError):
        pe.request_proposal(_request_scene(), ("clip_1",), transport=failing, env=_env())
    with pytest.raises(pe.ValidationError):
        pe.request_proposal(_request_scene(), ("clip_1",), transport=_RecordingTransport(b"not json"), env=_env())
    assert len(injected.calls) == 1
    assert len(failing.calls) == 1
    assert used == []


# --------------------------------------------------------------------------------------
# request protocol: canonical payload, dedup, bounds, privacy
# --------------------------------------------------------------------------------------
def test_request_payload_carries_the_contract_inputs_only():
    scene = _payload_scene()
    body = pe.build_request_body(scene, ("clip_1", "clip_2"))
    assert isinstance(body, bytes)
    payload = json.loads(body.decode("utf-8"))
    assert payload["model"] == scene.model
    assert [message["role"] for message in payload["messages"]] == ["system", "user"]
    assert payload["messages"][0]["content"] == scene.system_prompt

    parts = _parts(body)
    assert parts[0]["type"] == "text"
    text = parts[0]["text"]
    for expected in (
        "clip_id=clip_1",
        "clip_id=clip_2",
        "Opening",
        "Middle",
        "picture_slots=1,3",
        "picture_slots=3",
        "video_slots=1",
        "video_slots=none",
        "audio_slots_fixed=1",
        "audio_slots_fixed=1,2",
        "duration_seconds=4",
        "duration_seconds=5.5",
        "clip_1, clip_2",
        '"prompts"',
    ):
        assert expected in text
    assert "fixed" in text
    assert all(part["type"] in {"text", "image_url"} for part in parts)
    image_parts = [part for part in parts if part["type"] == "image_url"]
    assert len(image_parts) == 2
    for part in image_parts:
        assert part["image_url"]["url"].startswith("data:image/png;base64,")
    # the user's system text is carried verbatim and no creative prompt is appended
    assert len(payload["messages"]) == 2


def test_request_payload_deduplicates_images_by_asset_id():
    shared = _request_image("asset-shared", data=b"synthetic-shared-image")
    scene = _request_scene(
        images=(shared, shared, _request_image("asset-local", data=b"synthetic-local-image"))
    )
    image_parts = [part for part in _parts(pe.build_request_body(scene, ("clip_1",))) if part["type"] == "image_url"]
    assert len(image_parts) == 2
    assert len({part["image_url"]["url"] for part in image_parts}) == 2

    # identity, not byte equality, decides: equal bytes under different ids both travel
    same_bytes = _request_scene(
        images=(
            _request_image("asset-a", data=b"identical-bytes"),
            _request_image("asset-b", data=b"identical-bytes"),
        )
    )
    parts = [part for part in _parts(pe.build_request_body(same_bytes, ("clip_1",))) if part["type"] == "image_url"]
    assert len(parts) == 2


# The AC2 counterexample: two clips share logical Picture 1 (one image) but hold
# different local images at logical Picture 3.  The request must therefore name, per clip
# and per picture slot, exactly which attached image that slot resolves to.
SHARED_ASSET = "asset-shared-picture-one"
LOCAL_ASSET_A = "asset-local-clip-a-picture-three"
LOCAL_ASSET_B = "asset-local-clip-b-picture-three"


def _two_clip_local_picture_scene():
    return _request_scene(
        clips=(
            _request_clip(
                "clip_a",
                label="Opening",
                pictures=(1, 3),
                assets=(SHARED_ASSET, LOCAL_ASSET_A),
                audio=(1,),
            ),
            _request_clip(
                "clip_b",
                label="Middle",
                pictures=(1, 3),
                assets=(SHARED_ASSET, LOCAL_ASSET_B),
                audio=(1,),
            ),
        ),
        images=(
            _request_image(SHARED_ASSET, data=b"synthetic-shared", name="pictures/shared.png"),
            _request_image(LOCAL_ASSET_A, data=b"synthetic-local-a", name="private/clip-a.png"),
            _request_image(LOCAL_ASSET_B, data=b"synthetic-local-b", name="private/clip-b.png"),
        ),
    )


def _manifest_clip_lines(body):
    """``clip_id -> manifest line`` from the request's own text part."""
    parts = _parts(body)
    text = next(part["text"] for part in parts if part.get("type") == "text")
    lines = {}
    for line in text.splitlines():
        if line.startswith("- clip_id="):
            clip_id = line.split("clip_id=", 1)[1].split(" ", 1)[0]
            lines[clip_id] = line
    return lines


def _slot_image_map(line):
    """``{picture slot: attached-image label}`` for one manifest line."""
    field = line.split(" picture_images=", 1)[1].split(" video_slots=", 1)[0]
    return {
        int(slot): label for slot, label in re.findall(r"Picture (\d+)=(\S+?)(?:,|$)", field)
    }


def _attached_image_labels(body):
    """``(label, data URL)`` for each attached image, in attachment order."""
    found = []
    pending = None
    for part in _parts(body):
        if part.get("type") == "text":
            match = re.fullmatch(r"Attached image (image_\d+):", part["text"])
            if match:
                pending = match.group(1)
        elif part.get("type") == "image_url":
            found.append((pending, part["image_url"]["url"]))
            pending = None
    return found


def test_two_clips_with_different_local_picture_images_map_unambiguously():
    scene = _two_clip_local_picture_scene()
    body = pe.build_request_body(scene, ("clip_a", "clip_b"))
    text = body.decode("utf-8")
    lines = _manifest_clip_lines(body)
    assert set(lines) == {"clip_a", "clip_b"}
    # The counterexample: without a slot -> attached-image association these two lines are
    # byte-identical, and the three image parts carry no label at all.
    assert lines["clip_a"] != lines["clip_b"]

    mapping_a = _slot_image_map(lines["clip_a"])
    mapping_b = _slot_image_map(lines["clip_b"])
    assert set(mapping_a) == {1, 3}
    assert set(mapping_b) == {1, 3}
    # A shared slot resolves to one label; differing local slots to different labels.
    assert mapping_a[1] == mapping_b[1]
    assert mapping_a[3] != mapping_b[3]

    attached = _attached_image_labels(body)
    labels = [label for label, _url in attached]
    assert labels == ["image_1", "image_2", "image_3"]
    assert len({url for _label, url in attached}) == 3
    # The manifest only ever names labels that are actually attached, in this order.
    assert set(mapping_a.values()) | set(mapping_b.values()) <= set(labels)
    # Labels are opaque ordinals: no user filename, path or asset identity travels.
    for label in labels:
        assert re.fullmatch(r"image_\d+", label)
    for forbidden in (
        "clip-a.png",
        "clip-b.png",
        "shared.png",
        "private/",
        SHARED_ASSET,
        LOCAL_ASSET_A,
        LOCAL_ASSET_B,
    ):
        assert forbidden not in text


def test_request_payload_is_deterministic():
    scene = _payload_scene()
    assert pe.build_request_body(scene, ("clip_1", "clip_2")) == pe.build_request_body(
        scene, ("clip_1", "clip_2")
    )
    assert pe.build_request_body(_payload_scene(), ("clip_2",)) == pe.build_request_body(
        _payload_scene(), ("clip_2",)
    )


def test_request_payload_carries_no_media_no_identities_no_paths_and_no_key():
    scene = _payload_scene()
    body = pe.build_request_body(scene, ("clip_1", "clip_2"))
    text = body.decode("utf-8")
    for forbidden in (
        PROVIDER_KEY,
        pe.API_KEY_ENV,
        "asset-shared",
        "sha256:",
        "pictures/alpha.png",
        "beta.png",
        "C:",
        "MiniMax H3 Extender Project",
        "data:audio",
    ):
        assert forbidden not in text
    parts = _parts(body)
    for part in parts:
        if part["type"] == "image_url":
            assert set(part) == {"type", "image_url"}
            assert set(part["image_url"]) == {"url"}
    # only the image parts carry an encoded payload, and audio is never serialized
    assert text.count("base64,") == 2


def test_multi_clip_scene_carries_all_distinct_images_up_to_the_per_clip_bound():
    shared = [
        _request_image(f"asset-shared-{slot}", data=b"synthetic-shared-" + str(slot).encode())
        for slot in range(1, 8)
    ]
    local = [
        _request_image(f"asset-local-clip-{index}", data=b"synthetic-local-" + str(index).encode())
        for index in (1, 2, 3)
    ]
    scene = _wide_scene(3, shared + local)
    assert len(scene.images) == 10
    assert pe.max_request_images(3) == 27
    body = pe.build_request_body(scene, tuple(clip.clip_id for clip in scene.clips))
    image_parts = [part for part in _parts(body) if part["type"] == "image_url"]
    assert len(image_parts) == 10


def test_over_the_per_clip_image_bound_is_refused_before_any_call():
    # the bound is pinned through the constant, not through the function under test
    limit = pe.MAX_IMAGES_PER_GENERATION * 3
    assert limit == 27
    images = [_request_image(f"asset-{index}", data=b"synthetic") for index in range(limit + 1)]
    scene = _wide_scene(3, images)
    transport = _RecordingTransport(_answer([]))
    with pytest.raises(pe.EnhancementError) as info:
        pe.request_proposal(
            scene, ("clip_1", "clip_2", "clip_3"), transport=transport, env=_env()
        )
    assert transport.calls == []
    assert str(limit + 1) in info.value.message
    assert str(limit) in info.value.message


def test_over_the_byte_bound_is_refused_before_any_call(monkeypatch):
    monkeypatch.setattr(pe, "MAX_REQUEST_BYTES", 2048)
    scene = _request_scene(images=(_request_image("asset-big", data=b"x" * 8192),))
    transport = _RecordingTransport(_answer([{"clip_id": "clip_1", "prompt": "synthetic"}]))
    with pytest.raises(pe.EnhancementError) as info:
        pe.request_proposal(scene, ("clip_1",), transport=transport, env=_env())
    assert transport.calls == []
    assert "2048" in info.value.message


# --------------------------------------------------------------------------------------
# response parsing: envelope, exactly one fence, one JSON object, no raw body echo
# --------------------------------------------------------------------------------------
ANSWER_MARKER = "synthetic-answer-marker"


def test_parse_keeps_envelope_one_fence_and_text_blocks():
    payload = {
        "prompts": [
            {"clip_id": "clip_1", "prompt": "<Picture 1> synthetic one"},
            {"clip_id": "clip_2", "prompt": 'a {nested} brace and a "quoted" word'},
        ]
    }
    expected = (
        pe.ProposalEntry("clip_1", "<Picture 1> synthetic one"),
        pe.ProposalEntry("clip_2", 'a {nested} brace and a "quoted" word'),
    )
    rendered = json.dumps(payload)
    # an envelope carrying a string message.content
    assert pe.parse_response(_chat_envelope(rendered)) == expected
    # exactly one fence, with and without the json tag, and surrounding whitespace
    for content in (
        "```json\n" + rendered + "\n```",
        "```\n" + rendered + "\n```",
        "\n\t " + rendered + " \n",
        "  ```json\n" + rendered + "\n```  ",
    ):
        assert pe.parse_response(_chat_envelope(content)) == expected
    # text blocks are concatenated in order and non-text blocks are ignored
    blocks = [
        {"type": "text", "text": '{"prompts":'},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}},
        {"type": "text", "text": ' [{"clip_id": "clip_1", "prompt": "<Picture 1> synthetic one"}]}'},
    ]
    entries = pe.parse_response(_chat_envelope(blocks))
    assert entries == (pe.ProposalEntry("clip_1", "<Picture 1> synthetic one"),)
    assert [entry.prompt for entry in entries] == ["<Picture 1> synthetic one"]


def test_strict_parse_rejects_prose_wrapped_and_two_objects():
    ref2va = json.dumps({"prompts": [{"clip_id": "clip_1", "prompt": ANSWER_MARKER}]})
    fl2va = json.dumps(_fl2va_payload())
    for rendered, decode in (
        (ref2va, pe.parse_response),
        (
            fl2va,
            lambda body: pe.parse_fl2va_answer(
                body, request_id=FL2VA_REQUEST_ID, declared=_fl2va_declared()
            ),
        ),
    ):
        for content in (
            "Here is the answer: " + rendered,
            rendered + " Done.",
            "noise " + rendered,
            rendered + rendered,
            "```json\n" + rendered + "\n```\n```json\n" + rendered + "\n```",
            "<html><body>" + rendered + "</body></html>",
            "[" + rendered + "]",
        ):
            with pytest.raises(pe.ValidationError) as info:
                decode(_chat_envelope(content))
            message = info.value.message
            assert message
            assert len(message) <= 400
            assert "\n" not in message
            assert ANSWER_MARKER not in message
        # a bare answer object as the HTTP body is not an envelope
        with pytest.raises(pe.ValidationError) as info:
            decode(rendered.encode("utf-8"))
        assert ANSWER_MARKER not in info.value.message
        # a JSON array in place of the envelope
        with pytest.raises(pe.ValidationError):
            decode(b"[" + rendered.encode("utf-8") + b"]")


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"\xff\xfe\x00not-utf8",
        b"this is not json",
        json.dumps({"no_choices": True}).encode(),
        _chat_envelope(42),
        _chat_envelope("no json object here"),
        _chat_envelope(json.dumps({"prompts": "not-a-list"})),
        _chat_envelope(json.dumps({"prompts": [{"clip_id": "clip_1"}]})),
        _chat_envelope(json.dumps({"prompts": [{"premise": "clip_1", "prompt": "text"}]})),
        _chat_envelope(json.dumps({"prompts": [{"clip_id": "", "prompt": "text"}]})),
        _chat_envelope([{"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}]),
    ],
)
def test_parse_response_rejects_malformed_bodies_without_echoing_them(body):
    with pytest.raises(pe.ValidationError) as info:
        pe.parse_response(body)
    message = info.value.message
    assert message
    assert len(message) <= 400
    # every distinctive fragment of these bodies stays out of the error text
    for marker in (
        "no_choices",
        "no json object here",
        "not-a-list",
        "this is not json",
        "not-utf8",
        "premise",
        "image_url",
    ):
        assert marker not in message


# --------------------------------------------------------------------------------------
# explicit provider truncation and refusal are rejected before content extraction (R1-B3)
# --------------------------------------------------------------------------------------
TRUNCATED_ENTRY_PROMPT = "provider-body-marker synthetic one"


def _chat_envelope_with(content, **choice_fields):
    """A Chat Completions envelope with extra choice members (e.g. ``finish_reason``)."""
    choice = {"message": {"role": "assistant", "content": content}}
    choice.update(choice_fields)
    return json.dumps({"choices": [choice]}).encode("utf-8")


def _truncatable_answer():
    return json.dumps({"prompts": [{"clip_id": "clip_1", "prompt": TRUNCATED_ENTRY_PROMPT}]})


@pytest.mark.parametrize("finish_reason", pe.TRUNCATING_FINISH_REASONS)
def test_an_explicitly_truncated_completion_is_rejected_before_parsing(finish_reason):
    content = _truncatable_answer()
    # the successor-grade oracle: this body is a complete, valid entries object
    assert [entry.clip_id for entry in pe.parse_response(_chat_envelope(content))] == ["clip_1"]
    with pytest.raises(pe.ValidationError) as info:
        pe.parse_response(_chat_envelope_with(content, finish_reason=finish_reason))
    error = info.value
    assert error.category == "response"
    assert finish_reason in error.message
    assert TRUNCATED_ENTRY_PROMPT not in error.message
    assert "provider-body-marker" not in error.message
    assert len(error.message) <= 400
    # decided before content extraction: the reported reason wins over an unreadable body
    with pytest.raises(pe.ValidationError) as info:
        pe.parse_response(_chat_envelope_with(42, finish_reason=finish_reason))
    assert finish_reason in info.value.message
    # the closed-set comparison normalizes case and padding
    with pytest.raises(pe.ValidationError) as info:
        pe.parse_response(
            _chat_envelope_with(content, finish_reason="  " + finish_reason.upper() + " ")
        )
    assert finish_reason in info.value.message


def test_an_explicit_refusal_field_is_rejected_even_with_a_complete_body():
    content = _truncatable_answer()
    for refusal in ("I cannot produce that.", True):
        body = _chat_envelope_with(
            content, message={"role": "assistant", "content": content, "refusal": refusal}
        )
        with pytest.raises(pe.ValidationError) as info:
            pe.parse_response(body)
        assert info.value.category == "response"
        assert info.value.message
        assert len(info.value.message) <= 400
        assert "I cannot produce that." not in info.value.message
        assert "provider-body-marker" not in info.value.message
    # the choice-level refusal field is the same rule
    with pytest.raises(pe.ValidationError) as info:
        pe.parse_response(_chat_envelope_with(content, refusal=True))
    assert info.value.category == "response"
    assert "provider-body-marker" not in info.value.message
    # a blank refusal is not a refusal and leaves today's parsing untouched
    blank = _chat_envelope_with(
        content, message={"role": "assistant", "content": content, "refusal": ""}
    )
    assert [entry.clip_id for entry in pe.parse_response(blank)] == ["clip_1"]


def test_a_normal_finish_reason_or_none_at_all_still_parses_as_today():
    content = _truncatable_answer()
    expected = (pe.ProposalEntry("clip_1", TRUNCATED_ENTRY_PROMPT),)
    assert pe.parse_response(_chat_envelope_with(content, finish_reason="stop")) == expected
    assert pe.parse_response(_chat_envelope_with(content, finish_reason="STOP ")) == expected
    assert pe.parse_response(_chat_envelope_with(content, finish_reason=None)) == expected
    assert pe.parse_response(_chat_envelope_with(content, finish_reason="tool_calls")) == expected
    # a non-string finish reason is never a truncation
    assert pe.parse_response(_chat_envelope_with(content, finish_reason=7)) == expected
    # the key being absent is the compatibility half of the rule
    assert pe.parse_response(_chat_envelope(content)) == expected


def test_a_truncated_provider_answer_never_reaches_entry_validation():
    transport = _RecordingTransport(_chat_envelope_with(_truncatable_answer(), finish_reason="length"))
    with pytest.raises(pe.ValidationError) as info:
        pe.request_proposal(_request_scene(), ("clip_1",), transport=transport, env=_env())
    assert info.value.category == "response"
    assert "length" in info.value.message
    assert len(transport.calls) == 1


# --------------------------------------------------------------------------------------
# coverage and tag validation
# --------------------------------------------------------------------------------------
def test_coverage_validation_accepts_one_entry_per_requested_id_in_order():
    entries = (pe.ProposalEntry("clip_2", "<Picture 1> two"), pe.ProposalEntry("clip_1", "<Picture 1> one"))
    validated = pe.validate_entries(entries, scene=_coverage_scene(), requested_ids=("clip_2", "clip_1"))
    assert [entry.clip_id for entry in validated] == ["clip_2", "clip_1"]
    assert validated == entries


@pytest.mark.parametrize(
    "entries,requested",
    [
        ((("clip_1", "<Picture 1> one"), ("clip_1", "<Picture 1> again")), ("clip_1",)),
        ((("clip_1", "<Picture 1> one"),), ("clip_1", "clip_2")),
        ((("clip_1", "<Picture 1> one"), ("clip_3", "<Picture 1> three")), ("clip_1",)),
        ((("clip_1", ""),), ("clip_1",)),
        ((("clip_1", "   \n "),), ("clip_1",)),
        ((("clip_1", "x" * (pe.MAX_OUTPUT_PROMPT_CHARS + 1)),), ("clip_1",)),
        ((), ("clip_1",)),
    ],
    ids=["duplicate-id", "missing-id", "unrequested-id", "empty", "blank", "over-long", "no-entries"],
)
def test_coverage_validation_rejects_an_invalid_entry_set(entries, requested):
    with pytest.raises(pe.ValidationError):
        pe.validate_entries(entries, scene=_coverage_scene(), requested_ids=requested)


def test_coverage_validation_rejects_text_for_a_validated_clip():
    scene = _request_scene(
        clips=(
            _request_clip("clip_1"),
            {"clip_id": "clip_2", "picture_slots": (1,), "video_slots": (), "audio_slots": (1,), "validated": True},
        )
    )
    with pytest.raises(pe.ValidationError) as info:
        pe.validate_entries((("clip_2", "<Picture 1> two"),), scene=scene, requested_ids=("clip_2",))
    assert "validated" in info.value.message.lower()


def test_coverage_validation_rejects_text_for_a_clip_outside_the_scene():
    scene = _request_scene(clips=(_request_clip("clip_1"),))
    with pytest.raises(pe.ValidationError):
        pe.validate_entries(
            (("clip_1", "<Picture 1> one"), ("ghost", "<Picture 1> boo")),
            scene=scene,
            requested_ids=("clip_1", "ghost"),
        )


def test_tag_validation_rejects_generated_audio_outside_the_fixed_selection():
    clip = _request_clip(
        "clip_3", pictures=(1, 2, 3, 4, 5, 6, 7, 8, 9), videos=(1, 2), audio=(1,)
    )
    assert len(clip.picture_slots) + len(clip.video_slots) + len(clip.audio_slots) == 12
    scene = _request_scene(clips=(clip,))
    with pytest.raises(pe.ValidationError) as info:
        pe.validate_entries(
            (("clip_3", "<Picture 1> nine pictures, two videos and <Audio 2>"),),
            scene=scene,
            requested_ids=("clip_3",),
        )
    assert "<Audio 2>" in info.value.message
    assert "fixed audio selection" in info.value.message
    accepted = pe.validate_entries(
        (("clip_3", "<Picture 9> and <Video 2> and <Audio 1>"),), scene=scene, requested_ids=("clip_3",)
    )
    assert accepted[0].clip_id == "clip_3"


@pytest.mark.parametrize(
    "prompt",
    [
        "<Picture 1> ok",
        "<picture 1> ok",
        "<PICTURE  1> ok",
        "<Picture\t1> ok",
        "<video 1> ok",
        "<VIDEO  1> ok",
        "<audio 1> ok",
        "<Audio   1> ok",
        "<AUDIO\t1> ok",
    ],
)
def test_tag_validation_accepts_case_and_padding_spellings_like_conditioning(prompt):
    scene = _request_scene(
        clips=(_request_clip("clip_1", pictures=(1,), videos=(1,), audio=(1,)),)
    )
    validated = pe.validate_entries((("clip_1", prompt),), scene=scene, requested_ids=("clip_1",))
    assert validated[0].prompt == prompt


@pytest.mark.parametrize(
    "prompt",
    [
        "<Picture 9> outside",
        "<Picture 0> zero",
        "<Picture 4> outside",
        "<Video 2> outside",
        "<audio 2> outside",
        "<Audio 9> outside",
    ],
)
def test_tag_validation_rejects_unknown_picture_video_and_audio_slots(prompt):
    scene = _request_scene(
        clips=(_request_clip("clip_1", pictures=(1, 2, 3), videos=(1,), audio=(1,)),)
    )
    with pytest.raises(pe.ValidationError):
        pe.validate_entries((("clip_1", prompt),), scene=scene, requested_ids=("clip_1",))


# --------------------------------------------------------------------------------------
# accounting re-check
# --------------------------------------------------------------------------------------
def test_accounting_check_runs_once_per_entry_in_request_order():
    calls = []

    def check(clip_id, prompt):
        calls.append((clip_id, prompt))

    entries = (pe.ProposalEntry("clip_2", "<Picture 1> two"), pe.ProposalEntry("clip_1", "<Picture 1> one"))
    validated = pe.validate_entries(
        entries,
        scene=_coverage_scene(),
        requested_ids=("clip_2", "clip_1"),
        accounting_check=check,
    )
    assert calls == [("clip_2", "<Picture 1> two"), ("clip_1", "<Picture 1> one")]
    assert validated == entries


def test_accounting_failure_aborts_validation_and_propagates():
    calls = []

    def check(clip_id, prompt):
        calls.append(clip_id)
        if clip_id == "clip_2":
            raise ValueError("Clip 2 has 13 mixed references")

    with pytest.raises(ValueError) as info:
        pe.validate_entries(
            (
                ("clip_1", "<Picture 1> one"),
                ("clip_2", "<Picture 1> two"),
                ("clip_3", "<Picture 1> three"),
            ),
            scene=_coverage_scene(),
            requested_ids=("clip_1", "clip_2", "clip_3"),
            accounting_check=check,
        )
    assert "13 mixed references" in str(info.value)
    assert calls == ["clip_1", "clip_2"]


def test_preflight_error_from_the_accounting_check_is_not_converted():
    def check(clip_id, prompt):
        raise pe.PreflightError("preflight", "Clip 2 has 13 mixed references")

    with pytest.raises(pe.PreflightError) as info:
        pe.validate_entries(
            (("clip_1", "<Picture 1> one"),),
            scene=_coverage_scene(),
            requested_ids=("clip_1",),
            accounting_check=check,
        )
    assert not isinstance(info.value, pe.ValidationError)


# --------------------------------------------------------------------------------------
# transport failures and sanitized provider errors
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "make_transport",
    [
        lambda: _RecordingTransport(b'{"error": "synthetic server failure"}', status=500),
        lambda: _RecordingTransport(error=_http_error(500, b'{"error": "synthetic server failure"}')),
        lambda: _RecordingTransport(error=urllib.error.URLError("synthetic resolution failure")),
        lambda: _RecordingTransport(error=TimeoutError("synthetic timeout")),
        lambda: _RecordingTransport(b"x" * (pe.MAX_RESPONSE_BYTES + 1)),
    ],
    ids=["status-500", "http-error", "url-error", "timeout", "oversized"],
)
def test_transport_failures_raise_one_bounded_error_without_retrying(make_transport):
    transport = make_transport()
    with pytest.raises(pe.ProviderError) as info:
        pe.request_proposal(_request_scene(), ("clip_1",), transport=transport, env=_env())
    error = info.value
    assert error.category == "provider"
    assert len(error.message) <= 300
    assert PROVIDER_KEY not in error.message
    assert "\n" not in error.message
    assert len(transport.calls) == 1


def test_provider_error_body_secrets_never_reach_the_error_message():
    echoed = json.dumps({"error": "invalid key " + PROVIDER_KEY + " for this request"}).encode("utf-8")
    transport = _RecordingTransport(echoed, status=401)
    with pytest.raises(pe.ProviderError) as info:
        pe.request_proposal(_request_scene(), ("clip_1",), transport=transport, env=_env())
    message = info.value.message
    assert PROVIDER_KEY not in message
    assert "[redacted]" in message
    assert "invalid key" in message
    assert len(message) <= 300
    assert len(transport.calls) == 1


def test_provider_error_passed_through_from_a_transport_is_redacted_too():
    def leaking(*args, **kwargs):
        raise pe.ProviderError("provider", "rejected credential " + PROVIDER_KEY + " at the endpoint")

    with pytest.raises(pe.ProviderError) as info:
        pe.request_proposal(_request_scene(), ("clip_1",), transport=leaking, env=_env())
    assert PROVIDER_KEY not in info.value.message
    assert "[redacted]" in info.value.message


def test_sanitize_provider_error_bounds_redacts_and_strips():
    path = "C:\\Users\\synthetic\\secret.png"
    detail = "Authentication failed for key " + PROVIDER_KEY + " at " + path + "\n\t permission denied"
    error = pe.sanitize_provider_error(401, detail, secrets=(PROVIDER_KEY, path))
    assert isinstance(error, pe.ProviderError)
    assert error.category == "provider"
    assert PROVIDER_KEY not in error.message
    assert path not in error.message
    assert "[redacted]" in error.message
    assert "\n" not in error.message and "\t" not in error.message
    assert len(error.message) <= 300
    assert "401" in error.message
    assert len(pe.sanitize_provider_error(500, "y" * 5000, secrets=()).message) <= 300
    assert "HTTP" not in pe.sanitize_provider_error(None, "", secrets=()).message
    assert pe.sanitize_provider_error("weird", "synthetic", secrets=()).message


# --------------------------------------------------------------------------------------
# execution-copy application
# --------------------------------------------------------------------------------------
def test_applied_prompts_only_covers_requested_ids_and_never_mutates_inputs():
    scene = _scene()
    before = copy.deepcopy(scene)
    proposal = _proposal(scene, entries=[("clip_1", "synthetic enhanced one")])
    applied = pe.applied_prompts(proposal, covered_ids=("clip_1", "clip_2"))
    assert applied == {"clip_1": "synthetic enhanced one"}
    assert pe.applied_prompts(proposal, covered_ids=("clip_2",)) == {}
    assert pe.applied_prompts(proposal, covered_ids=()) == {}
    pe.applied_entries_for_ui(proposal)
    assert scene == before
    assert proposal.entries[0].prompt == "synthetic enhanced one"


def test_applied_entries_for_ui_is_ordered_with_sanitized_labels():
    proposal = _proposal(_scene(), entries=[("clip_2", "second"), ("clip_1", "first")])
    rows = pe.applied_entries_for_ui(proposal)
    assert [row["clip_id"] for row in rows] == ["clip_2", "clip_1"]
    assert [row["prompt"] for row in rows] == ["second", "first"]
    assert all(set(row) == {"clip_id", "label", "prompt"} for row in rows)
    assert rows[0]["label"] == "clip_2"

    hostile = pe.build_proposal(
        base_fingerprint=_base(_scene()),
        entries=[("clip\x07_1" + "x" * 200, "synthetic")],
        components=_digests(_scene()),
    )
    label = pe.applied_entries_for_ui(hostile)[0]["label"]
    assert "\x07" not in label
    assert label
    assert len(label) <= 64


# --------------------------------------------------------------------------------------
# step 01: FL2VA request timing and guide rows
#
# Aligned integer timing is the only authority, the guide rows declare only stable ids,
# beat tokens and timing modes, and every Ref2VA byte stays exactly where it was.
# --------------------------------------------------------------------------------------
FL2VA_FPS = 24


def _aligned_frames(seconds):
    """The node's own alignment (``extender.py:126,241-254,7162``): round to fps, up-align."""
    frames = max(5, int(round(float(seconds) * FL2VA_FPS)))
    while frames % 17 != 5:
        frames += 1
    return frames


def _guide_row(guide_id, frame_asset, frame_idx, timing_mode):
    return pe.GuideRow(
        guide_id=guide_id,
        frame_asset=frame_asset,
        frame_idx=frame_idx,
        timing_mode=timing_mode,
    )


def _fl2va_guides():
    """One Fixed row and two movable rows, in card order (stable ids, never row indices)."""
    return (
        _guide_row("g1", "asset-guide-fixed", 114, "fixed"),
        _guide_row("g2", "asset-guide-movable-two", 131, "pe"),
        _guide_row("g3", "asset-guide-movable-three", 264, "pe"),
    )


def _fl2va_clip(
    clip_id,
    *,
    label="Synthetic",
    duration=15.0,
    pictures=(1, 3),
    assets=(),
    video_slots=(),
    audio=(1,),
    frame_count=None,
    guides=(),
):
    return pe.RequestClip(
        clip_id=clip_id,
        label=label,
        duration_seconds=duration,
        picture_slots=tuple(pictures),
        video_slots=tuple(video_slots),
        audio_slots=tuple(audio),
        picture_assets=tuple(assets),
        frame_count=_aligned_frames(duration) if frame_count is None else frame_count,
        guides=tuple(guides),
    )


def _fl2va_scene(*, clips=None, images=(), request_id="pe-fl2va-0001"):
    if clips is None:
        clips = (
            _fl2va_clip(
                "clip_1",
                label="Opening",
                duration=15.0,
                assets=("asset-picture-one", "asset-picture-three"),
                guides=_fl2va_guides(),
            ),
            _fl2va_clip(
                "clip_2",
                label="Closing",
                duration=8.0,
                pictures=(1,),
                assets=("asset-picture-two",),
                guides=(_guide_row("g4", "asset-guide-closing", 120, "fixed"),),
            ),
        )
    return pe.SceneRequest(
        system_prompt="Synthetic FL2VA system prompt for the contract suite.",
        brief="A synthetic brief about a harbour at dawn.",
        model="synthetic/model-a",
        clips=tuple(clips),
        images=tuple(images),
        schema_id=pe.FL2VA_SCHEMA_ID,
        request_id=request_id,
    )


def _fl2va_text(body):
    """The main text part of one FL2VA request body."""
    return next(part["text"] for part in _parts(body) if part.get("type") == "text")


def _manifest_value(line, name):
    """One scalar ``name=value`` field of a manifest line."""
    marker = " " + name + "="
    if marker not in line:
        return ""
    return line.split(marker, 1)[1].split(" ", 1)[0]


def _guides_value(line):
    marker = " guides="
    return line.split(marker, 1)[1] if marker in line else ""


def _guide_entries(line):
    value = _guides_value(line)
    return [] if value in ("", "none") else value.split("; ")


def _fl2va_base(clip, *, frame_count, guides):
    inputs = pe.clip_fingerprint_inputs(
        clip,
        picture_keys=[],
        video_keys=[],
        audio_slots=(),
        fl2va={"frame_count": frame_count, "guides": guides},
    )
    return pe.base_fingerprint(
        brief="synthetic brief",
        system_prompt="synthetic system",
        model="synthetic/model",
        refresh_revision=0,
        clips=[inputs],
    )


def test_fl2va_aligned_integer_timing_is_the_only_authority():
    for seconds, expected in (
        (15.0, 362),
        (15.01, 362),
        (8.0, 192),
        (5.0, 124),
        (4.75, 124),
        (11.0, 277),
        (0.9375, 22),
    ):
        assert _aligned_frames(seconds) == expected

    # Two different namespaces: 4.75 s aligns to 124 frames, while 114 is a guide frame
    # INDEX inside the 362-frame clip whose timestamp is 114/24 = 4.75 s.  A duration ->
    # frame test that expects 114 for 4.75 s is exactly the confusion this forbids.
    assert 114 != _aligned_frames(4.75)
    assert int(round(4.75 * FL2VA_FPS)) == 114
    assert round(114 / FL2VA_FPS, 2) == 4.75
    assert 0 < 114 < 362 - 1

    scene = _fl2va_scene(
        clips=(_fl2va_clip("clip_1", duration=15.0), _fl2va_clip("clip_2", duration=8.0))
    )
    lines = _manifest_clip_lines(pe.build_request_body(scene, ("clip_1", "clip_2")))
    assert set(lines) == {"clip_1", "clip_2"}
    for clip_id, frames, playback, last_frame in (
        ("clip_1", 362, "15.08", "15.04"),
        ("clip_2", 192, "8.00", "7.96"),
    ):
        line = lines[clip_id]
        assert _manifest_value(line, "frames") == str(frames)
        assert _manifest_value(line, "fps") == "24"
        assert _manifest_value(line, "first_index") == "0"
        assert _manifest_value(line, "last_index") == str(frames - 1)
        assert _manifest_value(line, "playback_seconds") == playback
        assert _manifest_value(line, "last_frame_seconds") == last_frame
        assert "duration_seconds" not in line

    # Equal-aligned negative control: the 15.00/15.01 boundary does not move any rail, so a
    # raw-seconds or fallback display (15.00/15.01) would be exposed as a differing line.
    boundary = _fl2va_scene(
        clips=(_fl2va_clip("clip_1", duration=15.01), _fl2va_clip("clip_2", duration=8.0))
    )
    boundary_lines = _manifest_clip_lines(pe.build_request_body(boundary, ("clip_1", "clip_2")))
    assert boundary_lines["clip_1"] == lines["clip_1"]
    assert "15.01" not in boundary_lines["clip_1"]
    assert "15.00" not in boundary_lines["clip_1"]


def test_fl2va_request_declares_schema_marker_and_ordered_guides():
    scene = _fl2va_scene()
    text = _fl2va_text(pe.build_request_body(scene, ("clip_1", "clip_2")))
    assert pe.FL2VA_SCHEMA_ID == "fl2va-enhancement/1"
    assert "fl2va-enhancement/1" in text
    assert scene.request_id
    assert "request_id=" + scene.request_id in text
    assert '"request_id": "<the request marker>"' in text
    assert "clip_1, clip_2" in text
    for member in (
        "integrated_multimodal_description",
        "overall_soundscape",
        "non_diegetic_music",
        "guide_frames",
    ):
        assert member in text

    lines = _manifest_clip_lines(pe.build_request_body(scene, ("clip_1", "clip_2")))
    assert list(lines) == ["clip_1", "clip_2"]
    # beat tokens are positional and follow card order, never the row's authored index
    assert _guide_entries(lines["clip_1"]) == [
        "id=g1 token=[G1] mode=fixed",
        "id=g2 token=[G2] mode=pe",
        "id=g3 token=[G3] mode=pe",
    ]
    assert _guide_entries(lines["clip_2"]) == ["id=g4 token=[G1] mode=fixed"]

    reversed_text = _fl2va_text(pe.build_request_body(scene, ("clip_2", "clip_1")))
    assert "clip_2, clip_1" in reversed_text


def test_fl2va_request_transmits_no_guide_frame_value():
    scene = _fl2va_scene()
    body = pe.build_request_body(scene, ("clip_1", "clip_2"))
    text = _fl2va_text(body)
    # the Fixed row's id, declared token and timing mode still travel ...
    assert "id=g1 token=[G1] mode=fixed" in text
    assert "id=g2 token=[G2] mode=pe" in text
    assert "frames=362" in text
    # ... but no guide frame value is ever transmitted, for either timing mode
    declared = [
        (name, int(value))
        for name, value in re.findall(
            r"\b(frames|first_index|last_index|frame_idx|frame_index|guide_frame"
            r"|guide_frame_idx|authored_frame)=(-?\d+)",
            text,
        )
    ]
    assert declared
    values = {value for _name, value in declared}
    assert values == {0, 191, 192, 361, 362}
    assert "frame_idx=" not in text
    for authored in (114, 131, 264, 120):
        assert authored not in values
        assert str(authored) not in text


def test_fl2va_request_handles_guide_free_clips_and_no_images():
    clip = _fl2va_clip("clip_1", pictures=(1,), assets=("asset-picture-one",), guides=())
    scene = _fl2va_scene(clips=(clip,), images=())
    body = pe.build_request_body(scene, ("clip_1",))
    line = _manifest_clip_lines(body)["clip_1"]
    assert _guides_value(line) == "none"
    assert _manifest_value(line, "picture_slots") == "1"
    assert "picture_images=Picture 1=unattached" in line
    assert _manifest_value(line, "audio_slots_fixed") == "1"

    parts = _parts(body)
    assert [part for part in parts if part["type"] == "image_url"] == []
    assert len(parts) == 1
    text = parts[0]["text"]
    # the tag rules still name every declared slot set, and no beat token is declared
    for declared in ("picture_slots", "video_slots", "audio_slots_fixed"):
        assert declared in text
    assert "token=" not in text


def test_ref2va_request_body_is_byte_identical_without_an_fl2va_schema():
    scene = _request_scene(
        clips=(
            _request_clip(
                "clip_1",
                label="Opening",
                duration=4.0,
                pictures=(1, 3),
                assets=("asset-one", "asset-two"),
                videos=(1,),
                audio=(1,),
            ),
        ),
        images=(_request_image("asset-one", data=b"synthetic-image-one"),),
    )
    assert scene.schema_id == ""
    assert scene.request_id == ""
    body = pe.build_request_body(scene, ("clip_1",))

    # The expected body is assembled from the documented Ref2VA line format, never by
    # re-calling the FL2VA path: this is the pre-change output, byte for byte.
    expected_text = "\n".join(
        [
            "Prepare one prompt per requested clip for a synthetic video-sequence renderer.",
            "",
            "Scene brief:",
            "A synthetic brief about geometry.",
            "",
            "Scene clips (stable clip ids and the fixed conditioning slots of each clip):",
            "- clip_id=clip_1 label=Opening duration_seconds=4 picture_slots=1,3"
            " picture_images=Picture 1=image_1, Picture 3=unattached video_slots=1"
            " audio_slots_fixed=1",
            "",
            "Requested clip ids (exactly one prompt entry for each, in this order): clip_1",
            "",
            "Tags are fixed conditioning, never free choices: <Picture N> may only name one of",
            "the clip's picture_slots, <Video N> only one of its video_slots, and <Audio N> only",
            "one of its audio_slots_fixed. The audio selection is fixed: generated text can never",
            "add, remove or renumber audio tags beyond those slots.",
            "A clip's picture_images entry names the attached image that its picture slot",
            "conditions on: <Picture N> in a clip's prompt refers to exactly that image and to",
            "no other clip's image, even when two clips share the same logical slot number.",
            "",
            "Attached images: 1 (one per distinct picture reference, in this order): image_1."
            " Each label appears immediately before its image.",
            "",
            "Every prompt must be a non-empty string of at most 8000 characters.",
            "Answer with exactly one JSON object and nothing else, in this shape:",
            '{"prompts": [{"clip_id": "<requested clip id>", "prompt": "<prompt text>"}]}',
        ]
    )
    expected_payload = {
        "model": scene.model,
        "messages": [
            {"role": "system", "content": scene.system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": expected_text},
                    {"type": "text", "text": "Attached image image_1:"},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": "data:image/png;base64,"
                            + base64.b64encode(b"synthetic-image-one").decode("ascii")
                        },
                    },
                ],
            },
        ],
    }
    expected = json.dumps(
        expected_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    assert body == expected


def test_fl2va_fingerprint_terms_are_additive_and_ordered():
    clip = {"id": "clip_1", "name": "Opening", "duration": 15.0}
    picture_keys = [None, "asset-picture-one", "asset-picture-two"]
    common = {"picture_keys": picture_keys, "video_keys": (), "audio_slots": (1,)}
    ref2va = pe.clip_fingerprint_inputs(clip, **common)
    assert list(ref2va) == ["id", "name", "duration", "pictures", "videos", "audio_slots"]

    guides = _fl2va_guides()
    fl2va = pe.clip_fingerprint_inputs(
        clip, fl2va={"frame_count": 362, "guides": guides}, **common
    )
    assert list(fl2va) == [
        "id",
        "name",
        "duration",
        "pictures",
        "videos",
        "audio_slots",
        "frame_count",
        "guides",
    ]
    assert fl2va["frame_count"] == 362
    # card order preserved exactly: never re-sorted, never index-sorted
    assert fl2va["guides"] == [
        ["g1", "asset-guide-fixed", 114, "fixed"],
        ["g2", "asset-guide-movable-two", 131, "pe"],
        ["g3", "asset-guide-movable-three", 264, "pe"],
    ]
    for key in ("id", "name", "duration", "pictures", "videos", "audio_slots"):
        assert fl2va[key] == ref2va[key]

    # a clip that already carries rows and a frame count still yields today's six keys
    carrying = dict(clip, frame_count=362, guides=guides)
    assert pe.clip_fingerprint_inputs(carrying, **common) == ref2va


def test_fl2va_fingerprint_moves_with_timing_and_guide_order():
    clip = {"id": "clip_1", "name": "Opening", "duration": 15.0}
    guides = _fl2va_guides()
    reference = _fl2va_base(clip, frame_count=362, guides=guides)
    assert reference == _fl2va_base(clip, frame_count=362, guides=_fl2va_guides())
    assert reference != _fl2va_base(clip, frame_count=114, guides=guides)
    assert reference != _fl2va_base(clip, frame_count=362, guides=tuple(reversed(guides)))

    # the Ref2VA terms never move: without ``fl2va`` none of that changes any fingerprint
    ref2va = [
        pe.base_fingerprint(
            brief="synthetic brief",
            system_prompt="synthetic system",
            model="synthetic/model",
            refresh_revision=0,
            clips=[
                pe.clip_fingerprint_inputs(
                    clip, picture_keys=[], video_keys=[], audio_slots=()
                )
            ],
        )
        for _ordering in (guides, tuple(reversed(guides)))
    ]
    assert ref2va[0] == ref2va[1]


def test_fl2va_contract_fields_are_frozen_and_complete():
    assert pe.FL2VA_SCHEMA_ID == "fl2va-enhancement/1"
    assert pe.GUIDE_TIMING_MODES == ("fixed", "pe")
    assert pe.GUIDE_SCHEMA_VERSION == 2
    assert pe.MAX_GUIDES_PER_CLIP == 3
    assert pe.FPS == 24

    # the field set and the field order the positional constructors rely on
    assert tuple(field.name for field in dataclasses.fields(pe.GuideRow)) == (
        "guide_id",
        "frame_asset",
        "frame_idx",
        "timing_mode",
    )
    assert tuple(field.name for field in dataclasses.fields(pe.RequestClip)) == (
        "clip_id",
        "label",
        "duration_seconds",
        "picture_slots",
        "video_slots",
        "audio_slots",
        "picture_assets",
        "frame_count",
        "guides",
    )
    assert tuple(field.name for field in dataclasses.fields(pe.SceneRequest)) == (
        "system_prompt",
        "brief",
        "model",
        "clips",
        "images",
        "schema_id",
        "request_id",
    )

    row = pe.GuideRow(
        guide_id="g1",
        frame_asset="asset-guide-fixed",
        frame_idx=114,
        timing_mode="fixed",
    )
    # positional construction follows the declared order, with the additive defaults
    clip = pe.RequestClip("clip_1", "Opening", 15.0, (1, 3), (1,), (1,), (), 362, (row,))
    assert clip.frame_count == 362
    assert clip.guides == (row,)
    bare = pe.RequestClip("clip_2", "Closing", 8.0, (1,), (), ())
    assert bare.picture_assets == ()
    assert bare.frame_count == 0
    assert bare.guides == ()
    scene = pe.SceneRequest("synthetic system", "synthetic brief", "synthetic/model", (clip,), ())
    assert scene.schema_id == ""
    assert scene.request_id == ""

    # frame_asset is a content identity: the convention carries no path, URL or filename form
    for value in (
        row,
        _guide_row("g2", "asset-guide-movable-two", 131, "pe"),
        _guide_row("g3", "asset-guide-movable-three", -17, "pe"),
    ):
        assert isinstance(value.frame_idx, int)
        assert not isinstance(value.frame_idx, bool)
        assert value.timing_mode in pe.GUIDE_TIMING_MODES
        assert not any(character in value.frame_asset for character in "/\\:")
    for path_shaped in ("pictures/alpha.png", "C:\\synthetic\\alpha.png", "https://x.invalid/a.png"):
        assert any(character in path_shaped for character in "/\\:")

    for value in (row, clip, bare, scene):
        first_field = dataclasses.fields(value)[0].name
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(value, first_field, getattr(value, first_field))


def test_fl2va_surface_reads_no_environment_and_creates_no_file(tmp_path):
    assert list(tmp_path.iterdir()) == []
    original_environ = os.environ
    os.environ = _RaisingMapping()
    try:
        scene = _fl2va_scene()
        body = pe.build_request_body(scene, ("clip_1", "clip_2"))
        inputs = pe.clip_fingerprint_inputs(
            {"id": "clip_1", "name": "Opening", "duration": 15.0},
            picture_keys=[],
            video_keys=[],
            audio_slots=(),
            fl2va={"frame_count": 362, "guides": _fl2va_guides()},
        )
        pe.base_fingerprint(
            brief="synthetic brief",
            system_prompt="synthetic system",
            model="synthetic/model",
            refresh_revision=0,
            clips=[inputs],
        )
    finally:
        os.environ = original_environ
    assert body
    assert inputs["frame_count"] == 362
    assert list(tmp_path.iterdir()) == []
    assert not pe.proposal_root(tmp_path).exists()

    # the module still imports with the repository root on sys.path and no host: its own
    # imports are the standard library only.
    tree = ast.parse(Path(pe.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not ({"extender", "comfy", "torch", "fl2va_engine", "node_helpers"} & imported)


# ======================================================================================
# the closed fl2va-enhancement/1 answer: member table, wrappers and duplicate keys
# ======================================================================================
FL2VA_REQUEST_ID = "pe-fl2va-0001"  # the request marker ``_fl2va_scene`` declares


def _fl2va_prompt(description=None, soundscape="", music=""):
    return {
        "integrated_multimodal_description": (
            f"{ANSWER_MARKER} [G1] The camera eases forward. [G2] She turns toward the "
            "water. [G3] The light breaks over the pier."
            if description is None
            else description
        ),
        "overall_soundscape": soundscape,
        "non_diegetic_music": music,
    }


def _fl2va_entry(clip_id="clip_1", *, prompt=None, guide_frames=None):
    row = {"clip_id": clip_id, "prompt": _fl2va_prompt() if prompt is None else prompt}
    if guide_frames is not None:
        row["guide_frames"] = guide_frames
    return row


def _fl2va_default_entries():
    return [
        _fl2va_entry("clip_1", guide_frames={"g2": 132, "g3": 264}),
        _fl2va_entry(
            "clip_2",
            prompt=_fl2va_prompt("A closing harbour. [G4] The light fades."),
            guide_frames={},
        ),
    ]


def _fl2va_payload(entries=None, *, status="ok", request_id=FL2VA_REQUEST_ID, **extra):
    payload = {
        "schema": pe.FL2VA_SCHEMA_ID,
        "status": status,
        "request_id": request_id,
        "entries": _fl2va_default_entries() if entries is None else entries,
    }
    payload.update(extra)
    return payload


def _fl2va_declared():
    """The two declared clips in request order: clip_1 movable g2/g3, clip_2 none."""
    return _fl2va_scene().clips


def _parse_fl2va(content, *, declared=None, request_id=FL2VA_REQUEST_ID, **choice_fields):
    body = content if isinstance(content, bytes) else _chat_envelope_with(content, **choice_fields)
    return pe.parse_fl2va_answer(
        body,
        request_id=request_id,
        declared=_fl2va_declared() if declared is None else declared,
    )


def _violation_refused_entries_present(payload):
    payload["status"] = "refused"


def _violation_refused_unknown_reason(payload):
    payload["status"] = "refused"
    payload.pop("entries", None)
    payload["reason"] = "policy"


def _violation_refused_null_reason(payload):
    payload["status"] = "refused"
    payload.pop("entries", None)
    payload["reason"] = None


FL2VA_MEMBER_VIOLATIONS = (
    # ---- answer level -----------------------------------------------------------------
    ("answer/schema-wrong", lambda p: p.__setitem__("schema", "fl2va-enhancement/2")),
    ("answer/schema-missing", lambda p: p.pop("schema")),
    ("answer/schema-not-a-string", lambda p: p.__setitem__("schema", 1)),
    ("answer/status-unknown", lambda p: p.__setitem__("status", "partial")),
    ("answer/status-missing", lambda p: p.pop("status")),
    ("answer/request-id-mismatch", lambda p: p.__setitem__("request_id", "pe-other")),
    ("answer/request-id-empty", lambda p: p.__setitem__("request_id", "")),
    ("answer/request-id-not-a-string", lambda p: p.__setitem__("request_id", 7)),
    ("answer/unknown-member", lambda p: p.__setitem__("version", 1)),
    ("answer/entries-reordered", lambda p: p["entries"].reverse()),
    ("answer/entries-extra", lambda p: p["entries"].append(_fl2va_entry("clip_3"))),
    ("answer/entries-missing-one", lambda p: p["entries"].pop()),
    (
        "answer/entries-duplicated",
        lambda p: p["entries"].append(copy.deepcopy(p["entries"][0])),
    ),
    ("answer/entries-empty", lambda p: p.__setitem__("entries", [])),
    ("answer/entries-not-a-list", lambda p: p.__setitem__("entries", {})),
    ("answer/reason-with-ok", lambda p: p.__setitem__("reason", "safety")),
    # ---- refused status is structurally validated before it can be a refusal ----------
    ("refused/entries-present", _violation_refused_entries_present),
    ("refused/unknown-reason", _violation_refused_unknown_reason),
    ("refused/null-reason", _violation_refused_null_reason),
    # ---- entry level ------------------------------------------------------------------
    ("entry/unknown-member", lambda p: p["entries"][0].__setitem__("schedule", [])),
    ("entry/prompt-missing", lambda p: p["entries"][0].pop("prompt")),
    ("entry/prompt-not-an-object", lambda p: p["entries"][0].__setitem__("prompt", "text")),
    ("entry/guide-frames-missing", lambda p: p["entries"][0].pop("guide_frames")),
    (
        "entry/guide-frames-not-an-object",
        lambda p: p["entries"][0].__setitem__("guide_frames", [132]),
    ),
    (
        "entry/fixed-guide-key",
        lambda p: p["entries"][0].__setitem__("guide_frames", {"g1": 114, "g2": 132, "g3": 264}),
    ),
    (
        "entry/unknown-guide-key",
        lambda p: p["entries"][0].__setitem__("guide_frames", {"g2": 132, "g9": 264}),
    ),
    (
        "entry/missing-movable-guide",
        lambda p: p["entries"][0].__setitem__("guide_frames", {"g2": 132}),
    ),
    (
        "entry/empty-map-with-movable-guide",
        lambda p: p["entries"][0].__setitem__("guide_frames", {}),
    ),
    (
        "entry/non-empty-map-without-movable-guide",
        lambda p: p["entries"][1].__setitem__("guide_frames", {"g4": 10}),
    ),
    ("entry/clip-id-missing", lambda p: p["entries"][0].pop("clip_id")),
    ("entry/clip-id-empty", lambda p: p["entries"][0].__setitem__("clip_id", "")),
    ("entry/clip-id-undeclared", lambda p: p["entries"][0].__setitem__("clip_id", "clip_9")),
    ("entry/not-an-object", lambda p: p["entries"].__setitem__(0, "row")),
    # ---- prompt level -----------------------------------------------------------------
    (
        "prompt/unknown-member",
        lambda p: p["entries"][0]["prompt"].__setitem__("camera_move", "slow"),
    ),
    (
        "prompt/description-empty",
        lambda p: p["entries"][0]["prompt"].__setitem__("integrated_multimodal_description", ""),
    ),
    (
        "prompt/description-whitespace",
        lambda p: p["entries"][0]["prompt"].__setitem__(
            "integrated_multimodal_description", "  \n\t "
        ),
    ),
    (
        "prompt/description-not-a-string",
        lambda p: p["entries"][0]["prompt"].__setitem__("integrated_multimodal_description", 42),
    ),
    (
        "prompt/description-missing",
        lambda p: p["entries"][0]["prompt"].pop("integrated_multimodal_description"),
    ),
    (
        "prompt/soundscape-not-a-string",
        lambda p: p["entries"][0]["prompt"].__setitem__("overall_soundscape", None),
    ),
    ("prompt/soundscape-missing", lambda p: p["entries"][0]["prompt"].pop("overall_soundscape")),
    (
        "prompt/music-not-a-string",
        lambda p: p["entries"][0]["prompt"].__setitem__("non_diegetic_music", 7),
    ),
    ("prompt/music-missing", lambda p: p["entries"][0]["prompt"].pop("non_diegetic_music")),
    # ---- guide_frames value level -----------------------------------------------------
    ("frames/boolean", lambda p: p["entries"][0]["guide_frames"].__setitem__("g2", True)),
    ("frames/float", lambda p: p["entries"][0]["guide_frames"].__setitem__("g2", 132.0)),
    ("frames/numeric-string", lambda p: p["entries"][0]["guide_frames"].__setitem__("g2", "132")),
    ("frames/null", lambda p: p["entries"][0]["guide_frames"].__setitem__("g2", None)),
    ("frames/zero", lambda p: p["entries"][0]["guide_frames"].__setitem__("g2", 0)),
    ("frames/last-frame", lambda p: p["entries"][0]["guide_frames"].__setitem__("g2", 361)),
    ("frames/negative", lambda p: p["entries"][0]["guide_frames"].__setitem__("g2", -1)),
)


@pytest.mark.parametrize(
    "label,mutate",
    FL2VA_MEMBER_VIOLATIONS,
    ids=[label for label, _ in FL2VA_MEMBER_VIOLATIONS],
)
def test_fl2va_member_table_rejects_each_violation(label, mutate):
    payload = _fl2va_payload()
    mutate(payload)
    with pytest.raises(pe.InvalidResponse) as info:
        _parse_fl2va(json.dumps(payload))
    error = info.value
    assert isinstance(error, pe.ValidationError)
    assert error.category == "response"
    assert error.message
    assert len(error.message) <= 400
    assert "\n" not in error.message
    assert ANSWER_MARKER not in error.message


def test_fl2va_member_table_accepts_the_documented_boundaries():
    payload = _fl2va_payload()
    # the interior bounds are inclusive, and the resulting order is the declared card
    # order of the movable guide ids, never the JSON object key order
    payload["entries"][0]["guide_frames"] = {"g3": 360, "g2": 1}
    answer = _parse_fl2va(json.dumps(payload))
    assert answer.status == "ok"
    assert answer.request_id == FL2VA_REQUEST_ID
    assert answer.entries[0].guide_frames == (("g2", 1), ("g3", 360))
    # the two audio members may be empty strings and are preserved as such
    assert answer.entries[0].overall_soundscape == ""
    assert answer.entries[0].non_diegetic_music == ""
    # a clip with no movable guide carries the empty map
    assert answer.entries[1].guide_frames == ()
    # exactly one fence is stripped for the FL2VA reader too
    fenced = _parse_fl2va("```json\n" + json.dumps(_fl2va_payload()) + "\n```")
    assert [entry.clip_id for entry in fenced.entries] == ["clip_1", "clip_2"]
    # a nested brace and a quoted word survive inside the one answer object
    short = _fl2va_payload(
        entries=[
            _fl2va_entry(
                "clip_1",
                prompt=_fl2va_prompt('A {nested} brace and a "quoted" word. [G1] [G2] [G3]'),
                guide_frames={"g2": 2, "g3": 3},
            ),
            _fl2va_entry("clip_2", prompt=_fl2va_prompt("Closing. [G4]"), guide_frames={}),
        ]
    )
    assert _parse_fl2va(json.dumps(short)).entries[0].integrated_multimodal_description == (
        'A {nested} brace and a "quoted" word. [G1] [G2] [G3]'
    )


def test_fl2va_guide_maps_are_per_clip_not_merged():
    # the same opaque guide id is unique only within its clip, so two clips may both
    # declare ``g1`` and return different indices
    clips = (
        _fl2va_clip("clip_a", duration=15.0, guides=(_guide_row("g1", "asset-a", 0, "pe"),)),
        _fl2va_clip("clip_b", duration=15.0, guides=(_guide_row("g1", "asset-b", 0, "pe"),)),
    )
    payload = _fl2va_payload(
        entries=[
            _fl2va_entry("clip_a", prompt=_fl2va_prompt("Alpha [G1]"), guide_frames={"g1": 100}),
            _fl2va_entry("clip_b", prompt=_fl2va_prompt("Beta [G1]"), guide_frames={"g1": 200}),
        ]
    )
    answer = _parse_fl2va(json.dumps(payload), declared=clips)
    assert [entry.guide_frames for entry in answer.entries] == [
        (("g1", 100),),
        (("g1", 200),),
    ]
    # a flat guide_id-keyed answer map cannot represent that reply: swapping the per-entry
    # keys between clips is invalid because each entry names only its own clip's movable ids
    swapped = (
        _fl2va_clip("clip_a", duration=15.0, guides=(_guide_row("a1", "asset-a", 0, "pe"),)),
        _fl2va_clip("clip_b", duration=15.0, guides=(_guide_row("b1", "asset-b", 0, "pe"),)),
    )
    swapped_payload = _fl2va_payload(
        entries=[
            _fl2va_entry("clip_a", prompt=_fl2va_prompt("Alpha [G1]"), guide_frames={"b1": 100}),
            _fl2va_entry("clip_b", prompt=_fl2va_prompt("Beta [G1]"), guide_frames={"a1": 200}),
        ]
    )
    with pytest.raises(pe.InvalidResponse):
        _parse_fl2va(json.dumps(swapped_payload), declared=swapped)


def test_duplicate_json_object_keys_are_refused_during_decode():
    answer_text = json.dumps(_fl2va_payload())
    duplicate_envelope = (
        '{"choices": [{"message": {"content": %s}}], "choices": []}'
        % json.dumps(answer_text)
    ).encode("utf-8")
    # the envelope body
    with pytest.raises(pe.InvalidResponse) as info:
        pe.parse_fl2va_answer(
            duplicate_envelope,
            request_id=FL2VA_REQUEST_ID,
            declared=_fl2va_declared(),
        )
    assert ANSWER_MARKER not in info.value.message
    assert "duplicate" in info.value.message.lower()
    # every decoder refuses it during decode, before any dict can discard the repeat
    with pytest.raises(pe.ValidationError):
        pe.parse_response(duplicate_envelope)
    # the answer object itself
    duplicated_answer = answer_text[:-1] + ', "status": "ok"}'
    with pytest.raises(pe.InvalidResponse) as info:
        _parse_fl2va(duplicated_answer)
    assert ANSWER_MARKER not in info.value.message
    assert "duplicate" in info.value.message.lower()
    # a duplicated key inside guide_frames
    content = json.dumps(
        _fl2va_payload(
            entries=[
                {
                    "clip_id": "clip_1",
                    "prompt": _fl2va_prompt(),
                    "guide_frames": {"g2": 132, "g3": 264},
                },
                _fl2va_entry("clip_2", prompt=_fl2va_prompt("Closing [G4]"), guide_frames={}),
            ]
        )
    )
    content = content.replace('"g2": 132', '"g2": 132, "g2": 264')
    assert content.count('"g2"') == 2
    with pytest.raises(pe.InvalidResponse) as info:
        _parse_fl2va(content)
    message = info.value.message
    assert "duplicate" in message.lower()
    assert "264" not in message
    assert ANSWER_MARKER not in message
    # the Ref2VA answer object is decoded strictly too
    ref2va = '{"prompts": [{"clip_id": "clip_1", "clip_id": "clip_2", "prompt": "text"}]}'
    with pytest.raises(pe.ValidationError):
        pe.parse_response(_chat_envelope(ref2va))


# ======================================================================================
# the six-row refusal / truncation / invalidity precedence
# ======================================================================================
def test_status_precedence_refusal_vs_truncation():
    valid = json.dumps(_fl2va_payload())
    # row 1: an envelope refusal outranks a valid-looking answer body
    for choice_fields in ({"refusal": "I cannot produce that."}, {"refusal": True}):
        with pytest.raises(pe.RefusedResponse) as info:
            _parse_fl2va(valid, **choice_fields)
        assert info.value.reason == "safety"
    message_refusal = _chat_envelope_with(
        valid, message={"role": "assistant", "content": valid, "refusal": "synthetic refusal"}
    )
    with pytest.raises(pe.RefusedResponse) as info:
        pe.parse_fl2va_answer(
            message_refusal, request_id=FL2VA_REQUEST_ID, declared=_fl2va_declared()
        )
    assert info.value.reason == "safety"
    # the refusal finish reasons are the same row
    for finish_reason in ("refusal", "content_filter"):
        with pytest.raises(pe.RefusedResponse) as info:
            _parse_fl2va(valid, finish_reason=finish_reason)
        assert info.value.reason == "safety"
    # row 2: a structurally acceptable ``status: refused`` answer carries its reason
    responsible = _fl2va_payload(status="refused", reason="content_policy")
    responsible.pop("entries")
    with pytest.raises(pe.RefusedResponse) as info:
        _parse_fl2va(json.dumps(responsible))
    assert info.value.reason == "content_policy"
    reasonless = _fl2va_payload(status="refused")
    reasonless.pop("entries")
    with pytest.raises(pe.RefusedResponse) as info:
        _parse_fl2va(json.dumps(reasonless))
    assert info.value.reason == "other"
    # row 3: an anchored refusal at the start of a non-JSON plain reply
    with pytest.raises(pe.RefusedResponse) as info:
        _parse_fl2va("I'm sorry, I can't help with that.")
    assert info.value.reason == "other"
    # row 4: truncation outranks invalidity
    with pytest.raises(pe.IncompleteResponse) as info:
        _parse_fl2va('{"schema": "' + pe.FL2VA_SCHEMA_ID + '"}', finish_reason="length")
    assert info.value.reason == "incomplete"
    assert isinstance(info.value, pe.ValidationError)
    # row 5: a structurally invalid answer that carries no higher-row signal
    with pytest.raises(pe.InvalidResponse):
        _parse_fl2va(json.dumps(_fl2va_payload(status="partial")))
    # row 6: a short legitimate structured answer is accepted
    answer = _parse_fl2va(valid)
    assert answer.status == "ok"
    assert [entry.clip_id for entry in answer.entries] == ["clip_1", "clip_2"]


def test_status_precedence_collision_rows():
    # (a) an anchored plain reply outranks ``length`` (row 3 over row 4)
    with pytest.raises(pe.RefusedResponse) as info:
        _parse_fl2va(
            "I'm sorry, I can't help with that.", finish_reason="length"
        )
    assert info.value.reason == "other"
    # (b) a structurally valid structured refusal outranks ``length`` (row 2 over row 4)
    refused = _fl2va_payload(status="refused", reason="safety")
    refused.pop("entries")
    with pytest.raises(pe.RefusedResponse) as info:
        _parse_fl2va(json.dumps(refused), finish_reason="length")
    assert info.value.reason == "safety"
    # (c) ``length`` outranks an invalid look-alike (row 4 over row 5)
    with pytest.raises(pe.IncompleteResponse):
        _parse_fl2va(json.dumps(_fl2va_payload(status="partial")), finish_reason="length")
    # (d) an envelope refusal outranks a valid ``ok`` answer and ``length`` (row 1)
    with pytest.raises(pe.RefusedResponse) as info:
        _parse_fl2va(
            json.dumps(_fl2va_payload()), finish_reason="length", refusal=True
        )
    assert info.value.reason == "safety"
    # (e) a truncated-but-parseable valid answer is never accepted as complete (row 4)
    with pytest.raises(pe.IncompleteResponse):
        _parse_fl2va(json.dumps(_fl2va_payload()), finish_reason="length")


def test_anchored_refusal_in_plain_reply_is_refused_and_mid_sentence_is_invalid():
    # the closed allowlist the plan fixes, verbatim and in order
    assert pe.ANCHORED_REFUSAL_PHRASES == (
        "i'm sorry",
        "i am sorry",
        "sorry,",
        "i can't help",
        "i cannot help",
        "i can't assist",
        "i cannot assist",
        "i'm unable",
        "i am unable",
        "unable to comply",
        "i must decline",
        "i have to decline",
    )
    # bare first-person openings are deliberately absent: they open ordinary dialogue
    for excluded in ("i won't", "i will not", "as an ai"):
        assert excluded not in pe.ANCHORED_REFUSAL_PHRASES
    # a plain non-JSON reply that begins with an allowlisted phrase is a refusal
    with pytest.raises(pe.RefusedResponse) as info:
        _parse_fl2va("I'm sorry, I can't help with that.")
    assert info.value.reason == "other"
    # the same phrase at a sentence offset is not anchored: invalid, not refused
    with pytest.raises(pe.InvalidResponse):
        _parse_fl2va("The request is fine. I'm sorry, but the answer is no.")
    # the JSON branch: an anchored phrase at the start of an otherwise valid answer
    payload = _fl2va_payload()
    payload["entries"][0]["prompt"]["integrated_multimodal_description"] = (
        "I'm sorry, I can't help with that."
    )
    with pytest.raises(pe.RefusedResponse) as info:
        _parse_fl2va(json.dumps(payload))
    assert info.value.reason == "other"
    # ordinary dialogue inside valid prompt text never matches
    payload = _fl2va_payload()
    payload["entries"][0]["prompt"]["integrated_multimodal_description"] = (
        "A quiet harbour at dawn. [G1] The camera eases forward. [G2] She says i'm sorry "
        "to the harbour. [G3] The light breaks."
    )
    assert _parse_fl2va(json.dumps(payload)).status == "ok"
    # the opening-dialogue negative is not a refusal: rows 4-6 only, so invalid here
    opening = '"I will not be late," she said, turning toward the water.'
    with pytest.raises(pe.InvalidResponse) as info:
        _parse_fl2va(opening)
    assert not isinstance(info.value, pe.RefusedResponse)
    # every allowlist member, once, case-insensitively at offset 0
    for phrase in pe.ANCHORED_REFUSAL_PHRASES:
        with pytest.raises(pe.RefusedResponse) as info:
            _parse_fl2va(phrase.upper() + " I cannot continue with that request.")
        assert info.value.reason == "other"
    # absence of the following character and a non-letter both match
    with pytest.raises(pe.RefusedResponse):
        _parse_fl2va("i'm sorry")
    with pytest.raises(pe.RefusedResponse):
        _parse_fl2va("i'm sorry. That is not possible.")
    # a member-like phrase followed immediately by a letter never matches
    with pytest.raises(pe.InvalidResponse):
        _parse_fl2va("i'm sorryx, that is not possible")


# ======================================================================================
# typed outcome classes, the signal collector and error hygiene
# ======================================================================================
def test_typed_outcome_classes_are_distinct_and_bounded():
    for error_type in (pe.RefusedResponse, pe.IncompleteResponse, pe.InvalidResponse):
        assert issubclass(error_type, pe.ValidationError)
        assert issubclass(error_type, pe.EnhancementError)
    refused = pe.RefusedResponse("content_policy")
    assert refused.reason == "content_policy"
    assert refused.category == "response"
    assert pe.RefusedResponse().reason == "other"
    assert pe.RefusedResponse("not-a-closed-reason").reason == "other"
    incomplete = pe.IncompleteResponse()
    assert incomplete.reason == "incomplete"
    assert isinstance(incomplete, pe.ValidationError)
    invalid = pe.InvalidResponse("A bounded grammar failure." + "x" * 1000)
    assert invalid.category == "response"
    for error in (refused, incomplete, invalid):
        assert isinstance(error.message, str)
        assert error.message
        assert "\n" not in error.message
        assert len(error.message) <= 400
        assert str(error) == error.message


def test_response_signals_collect_without_raising():
    signals = pe._response_signals(
        {
            "choices": [
                {
                    "finish_reason": "  Length ",
                    "message": {"content": "text", "refusal": "synthetic refusal"},
                }
            ]
        }
    )
    assert signals.envelope_refused is True
    assert signals.finish_reason == "length"
    assert signals.content == "text"
    assert signals.envelope_error == ""
    # a structural envelope failure is described, never raised
    broken = pe._response_signals({"choices": []})
    assert broken.content is None
    assert broken.envelope_error
    assert broken.envelope_refused is False
    # text blocks are concatenated in order and non-text blocks ignored
    blocks = pe._response_signals(
        {
            "choices": [
                {
                    "message": {
                        "content": [
                            {"type": "text", "text": "a"},
                            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}},
                            {"type": "text", "text": "b"},
                        ]
                    }
                }
            ]
        }
    )
    assert blocks.content == "a\nb"


def test_every_fl2va_rejection_is_single_line_bounded_and_echoes_nothing():
    secret = "sk-synthetic-not-a-real-credential-0000"
    hostile = secret + " C:\\Users\\synthetic\\alpha.png"
    bodies = (
        _chat_envelope_with(hostile),
        _chat_envelope_with(hostile, finish_reason="length"),
        _chat_envelope_with(
            json.dumps(
                _fl2va_payload(
                    entries=[
                        _fl2va_entry("clip_1", prompt=_fl2va_prompt(hostile), guide_frames={}),
                        _fl2va_entry("clip_2", prompt=_fl2va_prompt(hostile), guide_frames={}),
                    ]
                )
            )
        ),
        _chat_envelope_with("Here is the answer: " + json.dumps(_fl2va_payload())),
        hostile.encode("utf-8"),
    )
    for body in bodies:
        with pytest.raises(pe.ValidationError) as info:
            pe.parse_fl2va_answer(
                body, request_id=FL2VA_REQUEST_ID, declared=_fl2va_declared()
            )
        message = info.value.message
        assert message
        assert "\n" not in message
        assert len(message) <= 400
        for fragment in (secret, "C:\\Users", "alpha.png", ANSWER_MARKER):
            assert fragment not in message


# ======================================================================================
# the wire consumer: one POST, decoder selected by schema, no fallback
# ======================================================================================
def test_fl2va_request_proposal_uses_the_fl2va_decoder_after_one_post():
    transport = _RecordingTransport(_chat_envelope(json.dumps(_fl2va_payload())))
    result = pe.request_proposal(
        _fl2va_scene(), ("clip_1", "clip_2"), transport=transport, env=_env()
    )
    assert len(transport.calls) == 1
    assert isinstance(result, pe.FL2VAProposal)
    assert isinstance(result.answer, pe.FL2VAAnswer)
    assert [entry.clip_id for entry in result.entries] == ["clip_1", "clip_2"]
    assert result.entries[0].prompt.startswith(ANSWER_MARKER)
    assert result.guide_frames == {
        "clip_1": (("g2", 132), ("g3", 264)),
        "clip_2": (),
    }
    # the Ref2VA branch is unchanged: one POST, the ``prompts`` entry shape
    transport.body = _answer([{"clip_id": "clip_1", "prompt": "<Picture 1> synthetic one"}])
    ref2va = pe.request_proposal(_request_scene(), ("clip_1",), transport=transport, env=_env())
    assert len(transport.calls) == 2
    assert ref2va == (pe.ProposalEntry("clip_1", "<Picture 1> synthetic one"),)
    # no cross-decoder fallback: a FL2VA reply through a Ref2VA scene is the Ref2VA error
    transport.body = _chat_envelope(json.dumps(_fl2va_payload()))
    with pytest.raises(pe.ValidationError) as info:
        pe.request_proposal(_request_scene(), ("clip_1",), transport=transport, env=_env())
    assert len(transport.calls) == 3
    assert not isinstance(info.value, pe.RefusedResponse)
    # and a Ref2VA ``prompts`` reply through an FL2VA scene is invalid
    transport.body = _answer([{"clip_id": "clip_1", "prompt": "synthetic one"}])
    with pytest.raises(pe.InvalidResponse):
        pe.request_proposal(
            _fl2va_scene(), ("clip_1", "clip_2"), transport=transport, env=_env()
        )
    assert len(transport.calls) == 4


def test_fl2va_answer_value_types_are_frozen_and_closed():
    assert tuple(field.name for field in dataclasses.fields(pe.FL2VAAnswer)) == (
        "entries",
        "status",
        "request_id",
    )
    assert tuple(field.name for field in dataclasses.fields(pe.FL2VAEntry)) == (
        "clip_id",
        "integrated_multimodal_description",
        "overall_soundscape",
        "non_diegetic_music",
        "guide_frames",
    )
    answer = _parse_fl2va(json.dumps(_fl2va_payload()))
    for value in (answer, answer.entries[0]):
        first_field = dataclasses.fields(value)[0].name
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(value, first_field, getattr(value, first_field))
    assert answer.entries[0].integrated_multimodal_description
    assert isinstance(answer.entries[0].guide_frames, tuple)
    assert all(
        isinstance(pair, tuple) and len(pair) == 2
        for pair in answer.entries[0].guide_frames
    )
