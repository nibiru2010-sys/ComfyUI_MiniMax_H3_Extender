"""CPU-only tests of the prompt-enhancement contract module; no ComfyUI, torch or GPU.

Every fixture is synthetic: scene dicts built in-test, a ``tmp_path`` cache root and a
plain environment mapping that raises on access.  The module under test is imported
directly with the repository root on ``sys.path`` so the standard library only
requirement of the module is exercised.
"""
import copy
import dataclasses
import json
import os
import sys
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
        ),
        pe.RequestImage: ("asset_id", "display_name", "mime", "data"),
        pe.SceneRequest: ("system_prompt", "brief", "model", "clips", "images"),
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
