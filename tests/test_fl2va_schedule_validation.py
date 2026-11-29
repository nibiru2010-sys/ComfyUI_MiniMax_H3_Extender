"""Pure tests for the FL2VA merged-schedule feasibility and cue grammar (step 03).

Two separately owned passes are exercised here and never conflated:

* the **pre-request** authored/feasibility pass (``validate_fl2va_authored_schedule``)
  reads only the persisted Fixed + movable rows and the aligned frame counts.  Its
  signature has no place for a provider value, so "an infeasible authored schedule sends
  zero online requests" is discharged structurally, before any environment read or POST;
* the **post-response** merged pass (``validate_fl2va_schedule``, ``validate_fl2va_cues``,
  ``compose_fl2va_prompt`` and ``fl2va_post_response_validation``) places the provider's
  chosen integers and re-checks the whole series before anything can be published,
  admitted or conditioned on.

The accepted cue spelling is the plan-level choice step 02 declared:
``[G<n>]`` with ``n`` the row's 1-based card position, substituted by the server as
``[G<n> @ <index/24 to two decimals> s]`` (D-9).  Timing is integer and clip-local at
24 fps: the 114/132/264 values below are frame *indices* inside a 362-frame clip, never
durations, and no duration -> frame arithmetic is asserted anywhere in a prompt.

RED was recorded before implementation in the two classes this step requires:

* creation/collection sanity - every oracle failed with ``AttributeError`` for the new
  names (``resolve_guide_index``, ``validate_fl2va_authored_schedule``,
  ``validate_fl2va_schedule``, ``validate_fl2va_cues``, ``compose_fl2va_prompt``,
  ``fl2va_post_response_validation`` and the gap/cue vocabularies).  That proves only
  that the names did not exist yet, so it is not behavioural evidence;
* assertion-level falsification - after the implementation each boundary family was
  mutated in place and re-run (the 17-frame gap lowered to 16, the interior upper bound
  widened to ``frame_count-1``, the anchor check ordered after the interior check, and
  the timestamp formatter changed to one decimal); every mutation failed the oracle it
  guards and the constant was restored.  A case that cannot fail under its own mutation
  would prove nothing.

Every fixture is plain data: no transport, no provider, no ``comfy``/``torch``, no
``tmp_path`` and no filesystem state.
"""

from __future__ import annotations

import ast
import builtins
import inspect
import io
import os
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import prompt_enhancement as pe  # noqa: E402


FPS = 24
CLIP = "clip_1"
CLIP_362 = 362


# --------------------------------------------------------------------------------------
# synthetic fixtures: clips, rows, anchors
# --------------------------------------------------------------------------------------
def _aligned_frames(seconds):
    """The node's own alignment (round to fps, then up-align to ``% 17 == 5``)."""
    frames = max(5, int(round(float(seconds) * FPS)))
    while frames % 17 != 5:
        frames += 1
    return frames


def _fixed(guide_id, frame_idx):
    return {"guide_id": guide_id, "frame_idx": frame_idx, "timing_mode": "fixed"}


def _pe(guide_id, frame_idx=0):
    return {"guide_id": guide_id, "frame_idx": frame_idx, "timing_mode": "pe"}


def _clip(clip_id=CLIP, frame_count=CLIP_362, rows=()):
    return {"clip_id": clip_id, "frame_count": frame_count, "guides": tuple(rows)}


def _anchors(first=False, last=False, clip_id=CLIP):
    return {clip_id: {"first": bool(first), "last": bool(last)}}


def _counts(count=CLIP_362, clip_id=CLIP):
    return {clip_id: count}


def _refusal(category, call, *needles):
    """Assert one bounded typed refusal naming the clip and the offending row."""
    with pytest.raises(pe.ValidationError) as info:
        call()
    error = info.value
    assert error.category == category
    text = str(error)
    assert "\n" not in text
    assert len(text) <= 400
    for needle in needles:
        assert needle in text, (needle, text)
    return error


def _authored(rows, *, frame_count=CLIP_362, anchors=None, frame_counts=None):
    clip = _clip(frame_count=frame_count, rows=rows)
    return pe.validate_fl2va_authored_schedule(
        (clip,),
        frame_counts=_counts(frame_count) if frame_counts is None else frame_counts,
        anchors={} if anchors is None else anchors,
    )


def _merged(rows, values, *, frame_count=CLIP_362, anchors=None, lower_bounds=None):
    clip = _clip(frame_count=frame_count, rows=rows)
    return pe.validate_fl2va_schedule(
        (clip,),
        provider_frames={CLIP: dict(values)},
        frame_counts=_counts(frame_count),
        anchors={} if anchors is None else anchors,
        **({} if lower_bounds is None else {"lower_bounds": lower_bounds}),
    )


# --------------------------------------------------------------------------------------
# the vocabulary and the single resolution rule
# --------------------------------------------------------------------------------------
def test_resolve_guide_index_is_the_conditioners_own_rule():
    assert pe.resolve_guide_index(0, CLIP_362) == 0
    assert pe.resolve_guide_index(114, CLIP_362) == 114
    assert pe.resolve_guide_index(-1, CLIP_362) == 361
    assert pe.resolve_guide_index(-2, CLIP_362) == 360
    assert pe.resolve_guide_index(-362, CLIP_362) == 0
    # never clamped here: an out-of-range resolution is the caller's to refuse
    assert pe.resolve_guide_index(400, CLIP_362) == 400
    assert pe.resolve_guide_index(-400, CLIP_362) == -38


def test_step_three_vocabulary_is_closed_and_pinned():
    assert pe.FPS == 24
    assert pe.FL2VA_MIN_GUIDE_GAP_FRAMES == 17
    assert pe.CUE_TOKEN_PATTERN.findall("[G1] and [G2] and [G3]") == ["1", "2", "3"]
    assert pe.CUE_TOKEN_PATTERN.search("[G1 @ 4.75 s]") is None
    assert pe.FOREIGN_BRACKET_PATTERN.findall("[Subject 2] [Picture 1]") == [
        "[Subject 2]",
        "[Picture 1]",
    ]
    assert pe.FOREIGN_BRACKET_PATTERN.search("[G3]") is None
    assert pe.FOREIGN_BRACKET_PATTERN.search("[G#]") is not None
    assert pe.CUT_KEYS == ("cuts",)
    assert pe.CUT_TOKEN_PATTERN.search("[Cut 1]") is not None
    assert pe.CUT_TOKEN_PATTERN.search("[cut 2]") is not None
    assert pe.PLACEHOLDER_PATTERN.search("{{guide2}}") is not None
    assert all(
        pattern.search(text)
        for pattern, text in zip(pe.RAW_TIME_ASSERTION_PATTERNS, ("11.00 s", "frame 264", "#264"))
    )


# --------------------------------------------------------------------------------------
# the pre-request authored pass: bounds only, no provider value, no placement
# --------------------------------------------------------------------------------------
def test_authored_pass_returns_bounds_only_and_never_a_placement():
    result = _authored((_pe("g2", 131), _pe("g3", 264)))
    assert result == {"feasible": True, "lower_bounds": {CLIP: [1, 18]}}
    assert "resolved" not in result
    assert "merged" not in result


def test_authored_pass_accepts_zero_guide_fixed_only_and_empty_series():
    assert pe.validate_fl2va_authored_schedule((), frame_counts={}, anchors={}) == {
        "feasible": True,
        "lower_bounds": {},
    }
    zero = _authored(())
    assert zero == {"feasible": True, "lower_bounds": {CLIP: []}}
    fixed_only = _authored((_fixed("g1", 114),))
    assert fixed_only == {"feasible": True, "lower_bounds": {CLIP: []}}


def test_authored_pass_has_no_place_for_a_provider_value():
    parameters = inspect.signature(pe.validate_fl2va_authored_schedule).parameters
    assert set(parameters) == {"clips", "frame_counts", "anchors"}
    assert parameters["frame_counts"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["anchors"].kind is inspect.Parameter.KEYWORD_ONLY


@pytest.mark.parametrize(
    "frame_idx,accepted,needle",
    [(360, True, None), (-2, True, None), (-3, True, None), (361, False, "interior"),
     (-1, False, "interior"), (0, False, "interior")],
)
def test_fixed_interior_boundary_pair_on_a_362_frame_clip(frame_idx, accepted, needle):
    call = lambda: _authored((_fixed("g1", frame_idx),))  # noqa: E731
    if accepted:
        assert call()["feasible"] is True
    else:
        _refusal("schedule", call, CLIP, "g1", needle)


def test_negative_fixed_index_resolves_against_the_aligned_length():
    assert pe.resolve_guide_index(-2, CLIP_362) == 360
    assert _authored((_fixed("g1", -2),))["feasible"] is True
    _refusal("schedule", lambda: _authored((_fixed("g1", -1),)), CLIP, "g1", "interior")


@pytest.mark.parametrize(
    "index,accepted,needle",
    [
        (1, True, None),
        (360, True, None),
        (361, False, "interior"),
        (0, False, "earliest legal frame"),
    ],
)
def test_movable_interior_boundary_pair(index, accepted, needle):
    call = lambda: _merged((_pe("g2", 131),), {"g2": index})  # noqa: E731
    if accepted:
        assert call()["resolved"][CLIP][0]["resolved_index"] == index
    else:
        _refusal("schedule", call, CLIP, "g2", needle)


def test_gap_boundary_pair_between_two_movable_rows():
    rows = (_pe("g2", 131), _pe("g3", 264))
    accepted = _merged(rows, {"g2": 100, "g3": 117})
    assert [row["resolved_index"] for row in accepted["resolved"][CLIP]] == [100, 117]
    _refusal("schedule", lambda: _merged(rows, {"g2": 100, "g3": 116}), CLIP, "g2", "g3", "17")


def test_a_fixed_row_participates_in_both_neighbouring_gaps():
    rows = (_pe("g2", 131), _fixed("g1", 114), _pe("g3", 264))
    accepted = _merged(rows, {"g2": 97, "g3": 131})
    assert [row["resolved_index"] for row in accepted["resolved"][CLIP]] == [97, 114, 131]
    _refusal("schedule", lambda: _merged(rows, {"g2": 98, "g3": 131}), CLIP, "g2", "g1", "17")
    # the second gap can only fail through the earliest-legal bound: a movable row may
    # never be placed before the Fixed row's frame plus the 17-frame gap
    _refusal("schedule", lambda: _merged(rows, {"g2": 97, "g3": 130}), CLIP, "g3", "131")


def test_a_fixed_row_after_a_movable_row_participates_in_the_gap():
    rows = (_pe("g2", 0), _fixed("g1", 30))
    accepted = _merged(rows, {"g2": 1})
    assert [row["resolved_index"] for row in accepted["resolved"][CLIP]] == [1, 30]
    _refusal("schedule", lambda: _merged(rows, {"g2": 20}), CLIP, "g2", "g1", "17")


def test_anchor_collision_is_a_distinct_guard_from_the_interior_bound():
    on_first = (_fixed("g1", 0),)
    _refusal(
        "schedule",
        lambda: _authored(on_first, anchors=_anchors(first=True)),
        CLIP,
        "g1",
        "First",
    )
    _refusal("schedule", lambda: _authored(on_first, anchors={}), CLIP, "g1", "interior")
    on_last = (_fixed("g1", 361),)
    _refusal(
        "schedule",
        lambda: _authored(on_last, anchors=_anchors(last=True)),
        CLIP,
        "g1",
        "Last",
    )
    _refusal("schedule", lambda: _authored(on_last, anchors={}), CLIP, "g1", "interior")
    # the endpoint rule is collision-only: five frames from a real First image is legal
    assert _authored(
        (_fixed("g1", 5),), anchors=_anchors(first=True, last=True)
    )["feasible"] is True
    assert _authored((_fixed("g1", 1),), anchors=_anchors(first=True))["feasible"] is True


def test_duplicate_guide_id_is_refused_inside_one_clip_only():
    duplicate = (_fixed("g1", 100), _fixed("g1", 300))
    _refusal("schedule", lambda: _authored(duplicate), CLIP, "g1", "repeat")
    two = (
        _clip("clip_1", rows=(_fixed("g1", 100),)),
        _clip("clip_2", rows=(_fixed("g1", 300),)),
    )
    result = pe.validate_fl2va_authored_schedule(
        two, frame_counts={"clip_1": CLIP_362, "clip_2": CLIP_362}, anchors={}
    )
    assert result["lower_bounds"] == {"clip_1": [], "clip_2": []}


def test_contradictory_fixed_order_is_refused():
    decreasing = (_fixed("g1", 200), _fixed("g2", 100))
    _refusal("schedule", lambda: _authored(decreasing), CLIP, "g1", "g2", "increasing")
    assert _authored((_fixed("g1", 100), _fixed("g2", 200)))["feasible"] is True


def test_the_scan_uses_card_order_not_the_authored_value_order():
    rows = (_pe("g2", 300), _pe("g3", 100))  # authored values are not the series
    accepted = _merged(rows, {"g2": 100, "g3": 300})
    assert [row["resolved_index"] for row in accepted["resolved"][CLIP]] == [100, 300]
    _refusal("schedule", lambda: _merged(rows, {"g2": 300, "g3": 100}), CLIP, "card order")


def test_a_schedule_legal_only_as_the_provider_subset_is_refused():
    rows = (_pe("g2", 131), _fixed("g1", 114), _pe("g3", 264))
    assert _authored(rows)["lower_bounds"] == {CLIP: [1, 131]}
    # the two movable rows alone are 32 frames apart; the intervening Fixed row is what
    # makes the merged series illegal, so the whole series must be scanned
    _refusal(
        "schedule",
        lambda: _merged(rows, {"g2": 100, "g3": 132}),
        CLIP,
        "g2",
        "g1",
        "17",
    )


def test_an_authored_fixed_row_that_cannot_coexist_is_refused_before_any_request():
    rows = (_pe("g2", 0), _pe("g3", 1), _fixed("g1", 30))
    _refusal("schedule", lambda: _authored(rows), CLIP, "g1", "17")


def test_three_movable_rows_in_a_22_frame_clip_are_infeasible():
    assert _aligned_frames(0.9375) == 22
    rows = (_pe("g2", 0), _pe("g3", 1), _pe("g4", 2))
    _refusal(
        "schedule",
        lambda: _authored(rows, frame_count=22),
        CLIP,
        "g4",
        "no legal frame",
        "17",
    )


def test_the_authored_bounds_are_honoured_without_substituting_the_scan_placement():
    rows = (_pe("g2", 131), _fixed("g1", 114), _pe("g3", 264))
    bounds = _authored(rows)["lower_bounds"]
    assert bounds == {CLIP: [1, 131]}
    at_bounds = _merged(rows, {"g2": 1, "g3": 131}, lower_bounds=bounds)
    indices = [row["resolved_index"] for row in at_bounds["resolved"][CLIP]]
    assert indices == [1, 114, 131]
    assert all(b - a >= pe.FL2VA_MIN_GUIDE_GAP_FRAMES for a, b in zip(indices, indices[1:]))
    # merely differing from the earliest legal index is accepted while the series is legal
    later = _merged(rows, {"g2": 50, "g3": 200}, lower_bounds=bounds)
    assert [row["resolved_index"] for row in later["resolved"][CLIP]] == [50, 114, 200]
    _refusal(
        "schedule",
        lambda: _merged(rows, {"g2": 1, "g3": 130}, lower_bounds=bounds),
        CLIP,
        "g3",
        "131",
    )


def test_the_merged_pass_repeats_the_authored_checks():
    _refusal(
        "schedule",
        lambda: _merged((_fixed("g1", 100), _fixed("g1", 300)), {}),
        CLIP,
        "g1",
    )
    _refusal(
        "schedule",
        lambda: _merged((_fixed("g1", 361),), {}, anchors=_anchors(last=True)),
        CLIP,
        "Last",
    )
    _refusal("schedule", lambda: _merged((_fixed("g1", 361),), {}), CLIP, "interior")


def test_provider_indices_must_cover_exactly_the_movable_guides():
    rows = (_pe("g2", 0), _fixed("g1", 114))
    _refusal("schedule", lambda: _merged(rows, {}), CLIP, "g2", "no provider index")
    _refusal(
        "schedule",
        lambda: _merged(rows, {"g2": 100, "g1": 120}),
        CLIP,
        "g1",
        "not a movable guide",
    )
    _refusal("schedule", lambda: _merged(rows, {"g2": True}), CLIP, "g2", "integer")


@pytest.mark.parametrize(
    "row,needle",
    [
        ("g1", "not a guide row"),
        ({"guide_id": "", "frame_idx": 1, "timing_mode": "fixed"}, "guide id"),
        ({"guide_id": "g1", "frame_idx": None, "timing_mode": "fixed"}, "frame_idx"),
        ({"guide_id": "g1", "frame_idx": True, "timing_mode": "fixed"}, "frame_idx"),
        ({"guide_id": "g1", "frame_idx": 1.0, "timing_mode": "fixed"}, "frame_idx"),
        ({"guide_id": "g1", "frame_idx": "1", "timing_mode": "fixed"}, "frame_idx"),
        ({"guide_id": "g1", "frame_idx": 100, "timing_mode": "auto"}, "timing_mode"),
    ],
)
def test_malformed_modern_rows_are_refused_with_a_bounded_message(row, needle):
    _refusal("schedule", lambda: _authored((row,)), CLIP, needle)


def test_a_row_without_a_timing_mode_is_fixed_like_the_legacy_normalization():
    assert _authored(({"guide_id": "g1", "frame_idx": 114},))["feasible"] is True


def test_frame_counts_and_clip_identity_are_typed_and_unique():
    _refusal(
        "schedule",
        lambda: _authored((), frame_counts={CLIP: "362"}),
        "frame_count",
    )
    duplicate = (_clip("clip_1"), _clip("clip_1"))
    _refusal(
        "schedule",
        lambda: pe.validate_fl2va_authored_schedule(
            duplicate, frame_counts={CLIP: CLIP_362}, anchors={}
        ),
        "repeats clip id",
    )


def test_the_clip_carries_the_frame_count_when_the_mapping_is_silent():
    assert _authored((_fixed("g1", 360),), frame_counts={})["feasible"] is True


def test_request_clip_and_guide_row_values_are_accepted():
    clip = pe.RequestClip(
        clip_id=CLIP,
        label="Opening",
        duration_seconds=15.0,
        picture_slots=(),
        video_slots=(),
        audio_slots=(),
        frame_count=CLIP_362,
        guides=(
            pe.GuideRow("g1", "asset-guide-one", 114, "fixed"),
            pe.GuideRow("g2", "asset-guide-two", 131, "pe"),
        ),
    )
    authored = pe.validate_fl2va_authored_schedule(
        (clip,), frame_counts={CLIP: CLIP_362}, anchors={}
    )
    assert authored == {"feasible": True, "lower_bounds": {CLIP: [131]}}
    merged = pe.validate_fl2va_schedule(
        (clip,),
        provider_frames={CLIP: {"g2": 132}},
        frame_counts={CLIP: CLIP_362},
        anchors={},
    )
    assert merged["resolved"][CLIP] == [
        {
            "guide_id": "g1",
            "frame_idx": 114,
            "timing_mode": "fixed",
            "resolved_index": 114,
        },
        {
            "guide_id": "g2",
            "frame_idx": 132,
            "timing_mode": "pe",
            "resolved_index": 132,
        },
    ]


# --------------------------------------------------------------------------------------
# the post-response cue grammar
# --------------------------------------------------------------------------------------
DESCRIPTION = (
    "A quiet harbour at dawn. [G1] The camera eases forward. [G2] She turns toward the "
    "water. [G3] The light breaks over the pier."
)
CUE_ROWS = (_fixed("g1", 114), _pe("g2", 131), _pe("g3", 264))
SINGLE_DESCRIPTION = "A quiet harbour at dawn. [G1] The light breaks over the pier."


def _cues(text, rows=CUE_ROWS):
    return pe.validate_fl2va_cues(text, clip_id=CLIP, guide_rows=rows)


def test_cue_grammar_accepts_exactly_once_tokens_in_card_order():
    assert _cues(DESCRIPTION) == DESCRIPTION
    ordinary = "G1 and G2 are ordinary words in this dialogue. " + DESCRIPTION
    assert _cues(ordinary) == ordinary


def test_a_missing_cue_token_is_refused():
    _refusal("cues", lambda: _cues(DESCRIPTION.replace(" [G3]", "")), CLIP, "g3", "missing")


def test_an_unknown_cue_token_is_refused():
    _refusal("cues", lambda: _cues(DESCRIPTION + " [G7]"), CLIP, "unknown", "7")
    _refusal("cues", lambda: _cues(DESCRIPTION.replace("[G1]", "[G01]")), CLIP, "spelling")


def test_a_repeated_cue_token_and_a_second_schedule_block_are_refused():
    _refusal("cues", lambda: _cues(DESCRIPTION + " [G1]"), CLIP, "repeat")
    second = "[G1] [G2] [G3] [G1] [G2] [G3]"
    _refusal("cues", lambda: _cues(second), CLIP, "repeat")


def test_a_misplaced_cue_token_is_refused():
    misordered = (
        "A quiet harbour at dawn. [G2] The camera eases forward. [G1] She turns toward the "
        "water. [G3] The light breaks over the pier."
    )
    _refusal("cues", lambda: _cues(misordered), CLIP, "card order")


@pytest.mark.parametrize(
    "token", ["[Subject 2]", "[Audio 3]", "[Picture 1]", "[G#]", "[g1]", "[G 1]"]
)
def test_an_undeclared_bracket_token_is_refused(token):
    _refusal("cues", lambda: _cues(DESCRIPTION + " " + token), CLIP, "undeclared bracket token")


@pytest.mark.parametrize("assertion", ["11.00 s", "264 s", "frame 264", "Frame 264", "#264"])
def test_an_explicit_time_or_frame_assertion_is_refused(assertion):
    _refusal("cues", lambda: _cues(DESCRIPTION + " " + assertion), CLIP, "raw time or frame")


@pytest.mark.parametrize(
    "placeholder",
    ["{{guide2}}", "{{", "}}", "${guide2}", "<%", "%s", "%d", "{0}", "{guide2}", "TODO", "FIXME"],
)
def test_an_unresolved_placeholder_is_refused(placeholder):
    _refusal("cues", lambda: _cues(DESCRIPTION + " " + placeholder), CLIP, "placeholder")


def test_a_cut_token_is_refused():
    _refusal("cues", lambda: _cues(DESCRIPTION + " [Cut 1]"), CLIP, "cut")


@pytest.mark.parametrize("tag", ["<Subject 2>", "<Picture x>", "<Picture>", "<Video 0>"])
def test_an_undeclared_angle_tag_is_refused(tag):
    _refusal("cues", lambda: _cues(DESCRIPTION + " " + tag), CLIP, "declared")


def test_the_declared_conditioning_tag_families_are_accepted_here():
    text = DESCRIPTION + " <Picture 1> <Video 2> <Audio 1>"
    assert _cues(text) == text


def test_a_clip_with_no_guides_accepts_text_without_beats_and_refuses_one():
    plain = "A quiet harbour at dawn."
    assert _cues(plain, rows=()) == plain
    _refusal("cues", lambda: _cues(DESCRIPTION, rows=()), CLIP, "unknown")


# --------------------------------------------------------------------------------------
# substitution: the timestamp materialized from the validated integer index
# --------------------------------------------------------------------------------------
RESOLVED_ROWS = (
    {"guide_id": "g1", "frame_idx": 114, "timing_mode": "fixed", "resolved_index": 114},
    {"guide_id": "g2", "frame_idx": 132, "timing_mode": "pe", "resolved_index": 132},
    {"guide_id": "g3", "frame_idx": 264, "timing_mode": "pe", "resolved_index": 264},
)


def test_substitution_spellings_come_from_the_integer_index_at_24_fps():
    composed = pe.compose_fl2va_prompt(DESCRIPTION, guide_rows=RESOLVED_ROWS)
    assert "[G1 @ 4.75 s]" in composed
    assert "[G2 @ 5.50 s]" in composed
    assert "[G3 @ 11.00 s]" in composed
    assert "114" not in composed
    assert "132" not in composed
    assert "264" not in composed
    assert composed == (
        DESCRIPTION.replace("[G1]", "[G1 @ 4.75 s]")
        .replace("[G2]", "[G2 @ 5.50 s]")
        .replace("[G3]", "[G3 @ 11.00 s]")
    )


def test_substitution_handles_each_documented_index_independently():
    for index, spelling in ((114, "4.75"), (132, "5.50"), (264, "11.00")):
        rows = ({"guide_id": "g1", "resolved_index": index},)
        assert pe.compose_fl2va_prompt("[G1] text", guide_rows=rows) == (
            f"[G1 @ {spelling} s] text"
        )


def test_substitution_refuses_a_row_without_a_resolved_integer():
    _refusal(
        "schedule",
        lambda: pe.compose_fl2va_prompt("[G1] text", guide_rows=({"guide_id": "g1"},)),
        "resolved index",
    )


# --------------------------------------------------------------------------------------
# the composed answer and the two-pass entry point
# --------------------------------------------------------------------------------------
def _prompt(description):
    return {
        "integrated_multimodal_description": description,
        "overall_soundscape": "",
        "non_diegetic_music": "",
    }


def _entry(description=DESCRIPTION, frames=(("g2", 132), ("g3", 264)), clip_id=CLIP):
    return {
        "clip_id": clip_id,
        "prompt": _prompt(description),
        "guide_frames": dict(frames),
    }


def _answer(description=DESCRIPTION, frames=(("g2", 132), ("g3", 264))):
    return {"entries": [_entry(description, frames)]}


THREE_ROWS = (_fixed("g1", 114), _pe("g2", 131), _pe("g3", 264))


def test_the_post_response_entry_point_composes_and_returns_indices():
    result = pe.fl2va_post_response_validation(
        _answer(), clips=(_clip(rows=THREE_ROWS),), frame_counts=_counts(), anchors={}
    )
    assert result["prompts"] == {
        CLIP: DESCRIPTION.replace("[G1]", "[G1 @ 4.75 s]")
        .replace("[G2]", "[G2 @ 5.50 s]")
        .replace("[G3]", "[G3 @ 11.00 s]")
    }
    assert [row["resolved_index"] for row in result["resolved"][CLIP]] == [114, 132, 264]
    assert [(row["clip_id"], row["guide_id"]) for row in result["merged"]] == [
        (CLIP, "g1"),
        (CLIP, "g2"),
        (CLIP, "g3"),
    ]


def test_the_entry_point_accepts_decoded_entries_and_a_decoded_answer():
    clip = _clip(rows=THREE_ROWS)
    entry = pe.FL2VAEntry(
        clip_id=CLIP,
        integrated_multimodal_description=DESCRIPTION,
        overall_soundscape="",
        non_diegetic_music="",
        guide_frames=(("g2", 132), ("g3", 264)),
    )
    answer = pe.FL2VAAnswer(entries=(entry,), status="ok", request_id="pe-fl2va-0001")
    from_answer = pe.fl2va_post_response_validation(
        answer, clips=(clip,), frame_counts=_counts(), anchors={}
    )
    from_entries = pe.fl2va_post_response_validation(
        (entry,), clips=(clip,), frame_counts=_counts(), anchors={}
    )
    assert from_answer == from_entries
    assert from_entries["prompts"][CLIP].startswith("A quiet harbour at dawn. [G1 @ 4.75 s]")


def test_the_entry_point_accepts_zero_guide_clips():
    clip = _clip(rows=())
    entry = _entry("A quiet harbour at dawn.", frames=())
    result = pe.fl2va_post_response_validation(
        {"entries": [entry]}, clips=(clip,), frame_counts=_counts(), anchors={}
    )
    assert result["prompts"] == {CLIP: "A quiet harbour at dawn."}
    assert result["resolved"] == {CLIP: []}
    assert result["merged"] == []


@pytest.mark.parametrize(
    "description,frames,category,needle",
    [
        (DESCRIPTION, (("g2", 130), ("g3", 264)), "schedule", "131"),
        (DESCRIPTION.replace(" [G3]", ""), (("g2", 132), ("g3", 264)), "cues", "missing"),
        (DESCRIPTION + " 11.00 s", (("g2", 132), ("g3", 264)), "cues", "raw time"),
    ],
)
def test_the_entry_point_raises_before_returning_on_each_refusal_family(
    description, frames, category, needle
):
    clip = _clip(rows=THREE_ROWS)
    _refusal(
        category,
        lambda: pe.fl2va_post_response_validation(
            _answer(description, frames), clips=(clip,), frame_counts=_counts(), anchors={}
        ),
        CLIP,
        needle,
    )


ENTRY_REFUSAL_CASES = (
    (
        "schedule/duplicate-id",
        (_fixed("g1", 100), _fixed("g1", 300)),
        362,
        {},
        SINGLE_DESCRIPTION,
        (),
        "schedule",
        "repeat",
    ),
    (
        "schedule/anchor-collision",
        (_fixed("g1", 0),),
        362,
        {"first": True},
        SINGLE_DESCRIPTION,
        (),
        "schedule",
        "First",
    ),
    (
        "schedule/gap",
        (_pe("g2", 0), _pe("g3", 1)),
        362,
        {},
        "A harbour at dawn. [G2] [G3]",
        (("g2", 100), ("g3", 116)),
        "schedule",
        "17",
    ),
    (
        "schedule/order",
        (_fixed("g1", 200), _fixed("g2", 100)),
        362,
        {},
        "A harbour at dawn. [G1] [G2]",
        (),
        "schedule",
        "increasing",
    ),
    (
        "schedule/infeasible-authored",
        (_pe("g2", 0), _pe("g3", 1), _pe("g4", 2)),
        22,
        {},
        "A harbour at dawn. [G1] [G2] [G3]",
        (),
        "schedule",
        "no legal frame",
    ),
    (
        "cues/missing",
        THREE_ROWS,
        362,
        {},
        DESCRIPTION.replace(" [G3]", ""),
        (("g2", 132), ("g3", 264)),
        "cues",
        "missing",
    ),
    (
        "cues/unknown",
        THREE_ROWS,
        362,
        {},
        DESCRIPTION + " [G7]",
        (("g2", 132), ("g3", 264)),
        "cues",
        "unknown",
    ),
    (
        "cues/repeated",
        THREE_ROWS,
        362,
        {},
        DESCRIPTION + " [G1]",
        (("g2", 132), ("g3", 264)),
        "cues",
        "repeat",
    ),
    (
        "cues/misplaced",
        THREE_ROWS,
        362,
        {},
        "A quiet harbour at dawn. [G2] The camera eases forward. [G1] She turns toward the "
        "water. [G3] The light breaks over the pier.",
        (("g2", 132), ("g3", 264)),
        "cues",
        "card order",
    ),
    (
        "cues/undeclared-bracket",
        THREE_ROWS,
        362,
        {},
        DESCRIPTION + " [Subject 2]",
        (("g2", 132), ("g3", 264)),
        "cues",
        "undeclared bracket token",
    ),
    (
        "cues/placeholder",
        THREE_ROWS,
        362,
        {},
        DESCRIPTION + " {{guide2}}",
        (("g2", 132), ("g3", 264)),
        "cues",
        "placeholder",
    ),
    (
        "cues/cut-token",
        THREE_ROWS,
        362,
        {},
        DESCRIPTION + " [Cut 1]",
        (("g2", 132), ("g3", 264)),
        "cues",
        "cut",
    ),
    (
        "cues/undeclared-angle-tag",
        THREE_ROWS,
        362,
        {},
        DESCRIPTION + " <Subject 2>",
        (("g2", 132), ("g3", 264)),
        "cues",
        "declared",
    ),
)


@pytest.mark.parametrize(
    "label,rows,frame_count,anchor_flags,description,frames,category,needle",
    ENTRY_REFUSAL_CASES,
    ids=[case[0] for case in ENTRY_REFUSAL_CASES],
)
def test_every_entry_point_refusal_family_raises_before_returning(
    label, rows, frame_count, anchor_flags, description, frames, category, needle
):
    clip = _clip(frame_count=frame_count, rows=rows)
    anchors = {CLIP: dict(anchor_flags)} if anchor_flags else {}
    _refusal(
        category,
        lambda: pe.fl2va_post_response_validation(
            {"entries": [_entry(description, frames)]},
            clips=(clip,),
            frame_counts=_counts(frame_count),
            anchors=anchors,
        ),
        CLIP,
        needle,
    )


def test_substitution_is_applied_only_after_the_cue_gate():
    clip = _clip(rows=THREE_ROWS)
    broken = DESCRIPTION.replace(" [G3]", "")
    # the unvalidated text is substitutable on its own, so the refusal below is the gate
    assert "[G1 @ 4.75 s]" in pe.compose_fl2va_prompt(broken, guide_rows=RESOLVED_ROWS)
    _refusal(
        "cues",
        lambda: pe.fl2va_post_response_validation(
            _answer(broken), clips=(clip,), frame_counts=_counts(), anchors={}
        ),
        CLIP,
        "missing",
    )


def test_a_cuts_key_in_a_mapping_answer_is_refused_by_the_entry_point():
    clip = _clip(rows=(_fixed("g1", 114),))
    at_answer = {"cuts": [], "entries": [_entry(SINGLE_DESCRIPTION, frames=())]}
    _refusal(
        "cues",
        lambda: pe.fl2va_post_response_validation(
            at_answer, clips=(clip,), frame_counts=_counts(), anchors={}
        ),
        "cut",
    )
    at_entry = _entry(SINGLE_DESCRIPTION, frames=())
    at_entry["cuts"] = [{"at": 114}]
    _refusal(
        "cues",
        lambda: pe.fl2va_post_response_validation(
            {"entries": [at_entry]}, clips=(clip,), frame_counts=_counts(), anchors={}
        ),
        CLIP,
        "cut",
    )
    in_prompt = _entry(SINGLE_DESCRIPTION, frames=())
    in_prompt["prompt"]["cuts"] = []
    _refusal(
        "cues",
        lambda: pe.fl2va_post_response_validation(
            {"entries": [in_prompt]}, clips=(clip,), frame_counts=_counts(), anchors={}
        ),
        CLIP,
        "cut",
    )


# --------------------------------------------------------------------------------------
# purity: no environment, no file, no transport, no host
# --------------------------------------------------------------------------------------
class _RaisingEnvironment(Mapping):
    def __getitem__(self, key):
        raise AssertionError(f"the schedule and cue passes must not read the environment: {key}")

    def __iter__(self):
        raise AssertionError("the schedule and cue passes must not read the environment")

    def __len__(self):
        raise AssertionError("the schedule and cue passes must not read the environment")


def test_both_passes_read_no_environment_and_touch_no_file():
    original_environ = os.environ
    original_open = builtins.open
    original_io_open = io.open

    def explode(*args, **kwargs):
        raise AssertionError("the schedule and cue passes must not open a file")

    os.environ = _RaisingEnvironment()
    builtins.open = explode
    io.open = explode
    try:
        clip = _clip(rows=THREE_ROWS)
        authored = pe.validate_fl2va_authored_schedule(
            (clip,), frame_counts=_counts(), anchors={}
        )
        merged = pe.validate_fl2va_schedule(
            (clip,),
            provider_frames={CLIP: {"g2": 132, "g3": 264}},
            frame_counts=_counts(),
            anchors={},
            lower_bounds=authored["lower_bounds"],
        )
        cues = pe.validate_fl2va_cues(DESCRIPTION, clip_id=CLIP, guide_rows=THREE_ROWS)
        assert cues == DESCRIPTION
        composed = pe.compose_fl2va_prompt(
            DESCRIPTION, guide_rows=merged["resolved"][CLIP]
        )
        assert pe.fl2va_post_response_validation(
            _answer(), clips=(clip,), frame_counts=_counts(), anchors={}
        )["prompts"][CLIP] == composed
    finally:
        os.environ = original_environ
        builtins.open = original_open
        io.open = original_io_open


def test_the_module_imports_only_the_standard_library_and_has_no_transport():
    tree = ast.parse(Path(pe.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not ({"extender", "comfy", "torch", "fl2va_engine", "node_helpers"} & imported)
    parameters = inspect.signature(pe.fl2va_post_response_validation).parameters
    assert "transport" not in parameters
    assert "env" not in parameters
    for name in (
        "resolve_guide_index",
        "validate_fl2va_authored_schedule",
        "validate_fl2va_schedule",
        "validate_fl2va_cues",
        "compose_fl2va_prompt",
        "fl2va_post_response_validation",
    ):
        assert callable(getattr(pe, name, None)), name
