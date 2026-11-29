"""Contract tests for the shared FL2VA fixture harness and the isolated stand-in host.

The fixture harness is itself a tested unit: every later FL2VA oracle (A1, A5, A7)
trusts it to carry the true duration->frame pairs, the guide *index* namespace, the
deduplicated attachment roster, the request-limit boundaries and a host that cannot
leave the run's temporary root.  A fixture that is wrong is worse than a missing one,
so this module recomputes every literal from the documented formula and the documented
roster instead of calling the production helpers.

RED was recorded before implementation in two classes:

* creation/collection sanity - ``ModuleNotFoundError`` for ``fl2va_fixtures`` and
  ``fl2va_host_standin`` (no later step can pass by accident on a fixture that was
  never created); and
* assertion-level falsification - once the modules existed, setting
  ``EXPECTED_FRAME_COUNTS["clip_1"] = 114`` made this module fail, proving the frame
  claims are falsifiable rather than tautological (the constant was reverted).

Timing claim under test: durations and guide frame *indices* are two separate
namespaces.  ``4.75 s`` is a **duration** that aligns to 124 frames and is also the
display timestamp of guide **index** 114; ``11.00 s`` is a duration that aligns to 277
frames and the timestamp of guide index 264.  A test (or fixture) that treats one as
the other must fail here, not in a consumer.

Every fixture is synthetic: no network, no subprocess, no GPU, no weights, no user
media, prompts, workflows or credentials.  Filesystem work uses ``tmp_path`` only.
"""

from __future__ import annotations

import ast
import json
import math
import os
import sys
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
for entry in (str(ROOT), str(TESTS_DIR)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import fl2va_fixtures as fx  # noqa: E402
import fl2va_host_standin as host_module  # noqa: E402
import prompt_enhancement as pe  # noqa: E402


# --------------------------------------------------------------------------------------
# the documented alignment formula, recomputed here and never imported
# --------------------------------------------------------------------------------------
FPS = 24
MODULUS = 17
REMAINDER = 5


def aligned_frames(duration):
    """``max(5, round(seconds*24))`` then up-align until ``frames % 17 == 5``.

    Python's ``round`` is half-to-even, which is exactly the documented trap:
    ``0.9375 s * 24 == 22.5`` becomes **22** here and 23 under a naive
    half-away-from-zero rounding.
    """
    frames = max(5, int(round(float(duration) * FPS)))
    while frames % MODULUS != REMAINDER:
        frames += 1
    return frames


def naively_rounded_frames(duration):
    """The same alignment under a JavaScript ``Math.round`` (half away from zero)."""
    frames = max(5, int(math.floor(float(duration) * FPS + 0.5)))
    while frames % MODULUS != REMAINDER:
        frames += 1
    return frames


def two_decimals(value):
    return round(float(value), 2)


# --------------------------------------------------------------------------------------
# 1. duration -> frame truth, kept separate from the guide-index namespace
# --------------------------------------------------------------------------------------
def test_alignment_vectors_recompute_from_the_documented_formula():
    assert dict(fx.ALIGNMENT_VECTORS) == {
        15.0: 362,
        15.01: 362,
        8.0: 192,
        5.0: 124,
        4.75: 124,
        11.0: 277,
        0.9375: 22,
    }
    for duration, frames in fx.ALIGNMENT_VECTORS:
        assert aligned_frames(duration) == frames, duration


def test_equal_aligned_negative_control_pair():
    assert aligned_frames(15.0) == aligned_frames(15.01) == 362
    # The pair is the "rejected silent seconds fallback" fixture: equal aligned
    # counts, different authored seconds.
    assert 15.0 != 15.01


def test_duration_traps_are_not_frame_indices():
    # 4.75 s aligns to 124 - the guide index 114 must never be derived from it.
    assert aligned_frames(4.75) == 124
    assert aligned_frames(4.75) != 114
    # 11.00 s aligns to 277 - the guide index 264 must never be derived from it.
    assert aligned_frames(11.0) == 277
    assert aligned_frames(11.0) != 264


def test_half_to_even_rounding_is_the_documented_js_divergence():
    assert math.isclose(0.9375 * FPS, 22.5, rel_tol=0, abs_tol=0)
    assert round(22.5) == 22  # Python: half-to-even
    assert aligned_frames(0.9375) == 22
    assert naively_rounded_frames(0.9375) == 39  # Math.round half-up -> 23 -> aligned 39


def test_frame_counts_and_presented_seconds_recompute():
    assert fx.EXPECTED_FRAME_COUNTS == {"clip_1": 362, "clip_2": 192}
    assert fx.CLIP_DURATIONS == {"clip_1": 15.0, "clip_2": 8.0}
    for clip_id, duration in fx.CLIP_DURATIONS.items():
        assert fx.EXPECTED_FRAME_COUNTS[clip_id] == aligned_frames(duration)
    for clip_id, frames in fx.EXPECTED_FRAME_COUNTS.items():
        assert fx.PLAYBACK_SECONDS[clip_id] == two_decimals(frames / FPS)
        assert fx.LAST_FRAME_SECONDS[clip_id] == two_decimals((frames - 1) / FPS)
    assert fx.PLAYBACK_SECONDS == {"clip_1": 15.08, "clip_2": 8.0}
    assert fx.LAST_FRAME_SECONDS == {"clip_1": 15.04, "clip_2": 7.96}


def test_guide_seconds_are_index_over_fps_timestamps():
    assert fx.GUIDE_SECONDS == {
        114: 4.75,
        131: 5.46,
        132: 5.5,
        264: 11.0,
        60: 2.5,
        96: 4.0,
    }
    for index, seconds in fx.GUIDE_SECONDS.items():
        assert isinstance(index, int)
        assert seconds == two_decimals(index / FPS), index


def test_duration_and_index_namespaces_are_distinct_members():
    durations = {duration for duration, _frames in fx.ALIGNMENT_VECTORS}
    frame_counts = {frames for _duration, frames in fx.ALIGNMENT_VECTORS}
    indices = set(fx.GUIDE_SECONDS)
    # A duration value is never a guide index, and an aligned count is never an index.
    assert not durations & indices
    assert 4.75 in durations and 4.75 not in indices
    assert 11.0 in durations and 11.0 not in indices
    assert 114 in indices and 114 not in frame_counts
    assert 264 in indices and 264 not in frame_counts
    assert set(fx.EXPECTED_FRAME_COUNTS) == {"clip_1", "clip_2"}


def test_guide_indices_are_legal_under_the_interior_bounds_and_gap():
    assert fx.GUIDE_GAP_FRAMES == MODULUS
    for clip_id, row in fx.EXPECTED_GUIDE_FRAMES.items():
        frames = fx.EXPECTED_FRAME_COUNTS[clip_id]
        series = [row["fixed"], *row["movable"]]
        for index in series:
            assert 1 <= index <= frames - 2, (clip_id, index)
        for left, right in zip(series, series[1:]):
            assert right - left >= fx.GUIDE_GAP_FRAMES, (clip_id, left, right)
    assert fx.EXPECTED_GUIDE_FRAMES == {
        "clip_1": {"fixed": 114, "movable": (131, 264)},
        "clip_2": {"fixed": 60, "movable": (96,)},
    }


# --------------------------------------------------------------------------------------
# 2. roster material: one content identity across roles and clips
# --------------------------------------------------------------------------------------
def _asset_id(descriptor):
    return getattr(descriptor, "asset_id", None) or descriptor["id"]


def test_clip_payloads_carry_the_modern_row_shape():
    clips = fx.fl2va_clips("both")
    assert [clip["id"] for clip in clips] == ["clip_1", "clip_2"]
    assert [clip["duration"] for clip in clips] == [15.0, 8.0]
    for clip in clips:
        assert clip["guide_schema"] == 2
        assert clip["validated"] is False
        assert clip["first_source"] == "manual"
        for row in clip["guides"]:
            assert set(row) == {"guide_id", "frame", "frame_idx", "timing_mode"}
            assert row["timing_mode"] in ("fixed", "pe")
            assert isinstance(row["frame_idx"], int) and not isinstance(row["frame_idx"], bool)
            assert not isinstance(row["frame"], (str, Path))  # a descriptor, never a path
    assert [row["frame_idx"] for row in clips[0]["guides"]] == [114, 131, 264]
    assert [row["timing_mode"] for row in clips[0]["guides"]] == ["fixed", "pe", "pe"]
    assert [row["frame_idx"] for row in clips[1]["guides"]] == [60, 96]
    assert [row["timing_mode"] for row in clips[1]["guides"]] == ["fixed", "pe"]


def test_one_content_identity_attaches_once_across_roles_and_clips():
    clips = fx.fl2va_clips("both")
    image_a = fx.SYNTHETIC_IMAGES["A"].asset_id
    roles = fx.descriptor_roles(clips)
    assert roles[image_a] == (
        "clip_1.first",
        "clip_1.last",
        "clip_1.guide.g1",
        "clip_2.last",
    )
    # Four authored occurrences, one distinct attachment.
    assert fx.distinct_identities(clips) == (
        fx.SYNTHETIC_IMAGES["A"].asset_id,
        fx.SYNTHETIC_IMAGES["B"].asset_id,
        fx.SYNTHETIC_IMAGES["C"].asset_id,
    )
    assert fx.distinct_identities(clips).count(image_a) == 1
    assert fx.distinct_identities([clips[0]]) == (
        fx.SYNTHETIC_IMAGES["A"].asset_id,
        fx.SYNTHETIC_IMAGES["B"].asset_id,
        fx.SYNTHETIC_IMAGES["C"].asset_id,
    )


def test_image_descriptor_is_opaque_identity_only():
    descriptor = fx.image_descriptor("probe", b"synthetic-payload")
    assert descriptor.asset_id == fx.image_descriptor("probe", b"synthetic-payload").asset_id
    assert descriptor.asset_id != fx.image_descriptor("probe", b"other-payload").asset_id
    assert len(descriptor.asset_id) == 64
    assert all(character in "0123456789abcdef" for character in descriptor.asset_id)
    mapping = descriptor.as_mapping()
    assert mapping["id"] == descriptor.asset_id
    assert "data" not in mapping and "path" not in mapping
    assert b"synthetic-payload" == descriptor.data
    with pytest.raises(TypeError):
        fx.image_descriptor("probe", "not-bytes")


def test_every_imagery_variant_comes_from_one_builder():
    assert fx.IMAGERY_VARIANTS == (
        "both",
        "first_only",
        "last_only",
        "none",
        "guides_only",
        "zero_guides",
        "no_imagery",
    )
    endpoints = {
        "both": (True, True),
        "first_only": (True, False),
        "last_only": (False, True),
        "none": (False, False),
        "guides_only": (False, False),
        "zero_guides": (True, True),
        "no_imagery": (False, False),
    }
    guides_present = {
        "both": True,
        "first_only": True,
        "last_only": True,
        "none": True,
        "guides_only": True,
        "zero_guides": False,
        "no_imagery": False,
    }
    for variant in fx.IMAGERY_VARIANTS:
        clips = fx.fl2va_clips(variant)
        first_present, last_present = endpoints[variant]
        assert (clips[0]["first_frame"] is not None) is first_present, variant
        assert (clips[0]["last_frame"] is not None) is last_present, variant
        assert bool(clips[0]["guides"]) is guides_present[variant], variant
        assert len(clips) == 2
    with pytest.raises(ValueError):
        fx.fl2va_clips("everything")
    # A no-imagery clip is a pure text request: no identity can attach.
    assert fx.distinct_identities(fx.fl2va_clips("no_imagery")) == ()


def test_reuse_fixture_is_the_362_frame_clip_with_the_a5_rows():
    fixture = fx.fl2va_reuse_fixture()
    assert fixture["frame_count"] == 362
    clip = fixture["clip"]
    assert clip["duration"] == 15.0
    assert clip["prompt"] == fx.REUSE_TEXT
    assert clip["seed"] == fx.REUSE_SEED
    assert [row["frame_idx"] for row in clip["guides"]] == [114, 131, 264]
    assert [row["timing_mode"] for row in clip["guides"]] == ["fixed", "pe", "pe"]
    assert [row["frame"] for row in clip["guides"]] == [
        fx.SYNTHETIC_IMAGES["A"],
        fx.SYNTHETIC_IMAGES["B"],
        fx.SYNTHETIC_IMAGES["C"],
    ]
    # The clone is detached from the shared roster.
    clip["guides"][0]["frame_idx"] = 1
    assert fx.fl2va_clips("both")[0]["guides"][0]["frame_idx"] == 114


# --------------------------------------------------------------------------------------
# 3. doubles behave as advertised
# --------------------------------------------------------------------------------------
def test_fake_transport_records_returns_and_counts():
    transport = fx.FakeTransport(body=b"synthetic-answer")
    result = transport(
        "https://standin.invalid/v1/chat/completions",
        {"Authorization": "Bearer synthetic-standin-credential"},
        b"request-body",
        12.5,
    )
    assert result == (200, b"synthetic-answer")
    assert transport.call_count == 1
    call = transport.calls[0]
    assert call.body == b"request-body"
    assert call.url.startswith("https://standin.invalid/")
    assert call.timeout == 12.5
    assert call.delivered is True
    assert "synthetic-standin-credential" not in json.dumps(dict(call.headers))
    assert call.headers["Authorization"] == fx.REDACTED


def test_fake_transport_raises_a_provider_error_on_demand():
    transport = fx.FakeTransport()
    transport.configure(error="synthetic provider failure")
    with pytest.raises(pe.ProviderError) as info:
        transport("url", {}, b"body", 1.0)
    assert "synthetic provider failure" in info.value.message
    assert transport.calls[0].delivered is False


def test_fake_transport_returns_nothing_until_released():
    transport = fx.FakeTransport(body=b"late-answer", paused=True)
    assert transport("url", {}, b"body", 1.0) is None
    assert transport.call_count == 1
    assert transport.calls[0].paused is True
    assert transport.calls[0].delivered is False
    parked = transport.release()
    assert parked and parked[0].body == b"body"
    assert transport.paused is False
    assert transport("url", {}, b"body", 1.0) == (200, b"late-answer")
    assert transport.call_count == 2


def test_fake_transport_configured_responder_sees_the_request():
    seen = []

    def responder(url, headers, body, timeout):
        seen.append((url, body, timeout))
        return 200, b"responder-answer"

    transport = fx.FakeTransport(responder=responder)
    assert transport("url", {}, b"body", 2.0) == (200, b"responder-answer")
    assert seen == [("url", b"body", 2.0)]


def test_raising_env_raises_on_every_lookup():
    env = fx.RaisingEnv()
    with pytest.raises(AssertionError):
        env["OPENAI_API_KEY"]
    with pytest.raises(AssertionError):
        env.get("OPENAI_API_KEY")
    # A read through the production helper is impossible, so the proof is structural.
    with pytest.raises(AssertionError):
        pe.resolve_provider_config("synthetic/model", env=env)


def test_conditioner_spy_records_prompt_frame_count_and_ordered_indices():
    spy = fx.ConditionerSpy()
    result = spy(
        "H3-CLIP",
        "H3-VAE",
        "A synthetic approved prompt.",
        896,
        576,
        362,
        first_frame="first-tensor",
        last_frame=None,
        guide_frames=[
            {"frame": "guide-image", "frame_idx": 131},
            {"frame": "guide-image", "frame_idx": -17},
        ],
    )
    assert result == (fx.CONDITIONING_SENTINEL, fx.LATENT_SENTINEL)
    call = spy.calls[0]
    assert call.prompt == "A synthetic approved prompt."
    assert call.frame_count == 362
    assert call.width == 896 and call.height == 576
    assert call.first_present is True
    assert call.last_present is False
    assert call.guide_indices == (131, 345)  # negative resolved against the length
    assert call.guide_raw_indices == (131, -17)
    assert len(spy.calls) == 1


def test_sampler_spy_counts_exactly_one_per_sampling_call():
    spy = fx.SamplerSpy()
    assert spy.count == 0
    assert spy("model", "positive", "latent", 7, "euler") is fx.SAMPLE_SENTINEL
    assert spy("model", "positive", "latent", 9, "euler") is fx.SAMPLE_SENTINEL
    assert spy.count == 2
    assert [call.seed for call in spy.calls] == [7, 9]


def test_loader_spy_reads_by_identity_and_fails_for_missing_ones():
    loader = fx.LoaderSpy.from_images(fx.SYNTHETIC_IMAGES)
    identity = fx.SYNTHETIC_IMAGES["A"].asset_id
    assert loader(identity) == fx.SYNTHETIC_IMAGES["A"].data
    assert loader.calls == [identity]
    with pytest.raises(FileNotFoundError):
        loader("0" * 64)
    loader.fail_for(identity)
    with pytest.raises(FileNotFoundError):
        loader(identity)
    assert loader.calls == [identity, "0" * 64, identity]


def test_fake_transport_default_answer_is_a_parseable_chat_envelope():
    answer = fx.ref2va_answer(("clip_1", "clip_2"))
    entries = pe.parse_response(answer)
    assert [entry.clip_id for entry in entries] == ["clip_1", "clip_2"]
    assert entries[0].prompt.startswith("Synthetic enhanced prompt for clip_1")


# --------------------------------------------------------------------------------------
# 4. the two request-limit boundaries
# --------------------------------------------------------------------------------------
def test_at_limit_fixture_is_exactly_at_both_bounds():
    fixtures = fx.limit_boundary_fixtures()
    assert fixtures["clip_count"] == 2
    assert fixtures["image_limit"] == pe.max_request_images(fixtures["clip_count"]) == 18
    assert fixtures["byte_limit"] == pe.MAX_REQUEST_BYTES == 24_000_000
    at_limit = fixtures["at_limit"]
    assert at_limit["image_count"] == fixtures["image_limit"]
    assert len(at_limit["body"]) == pe.MAX_REQUEST_BYTES
    # The same builder the request path uses accepts it at exactly the bound.
    rebuilt = pe.build_request_body(at_limit["scene"], fixtures["requested_ids"])
    assert len(rebuilt) == pe.MAX_REQUEST_BYTES


def test_over_image_count_fixture_is_refused_before_any_read():
    fixtures = fx.limit_boundary_fixtures()
    over = fixtures["over_image_count"]
    assert over["image_count"] == fixtures["image_limit"] + 1
    transport = fx.FakeTransport()
    with pytest.raises(pe.PreflightError):
        pe.request_proposal(
            over["scene"],
            fixtures["requested_ids"],
            transport=transport,
            env=fx.RaisingEnv(),
        )
    assert transport.call_count == 0


def test_over_byte_fixture_exceeds_by_exactly_one():
    fixtures = fx.limit_boundary_fixtures()
    over = fixtures["over_bytes"]
    assert over["body_bytes"] == pe.MAX_REQUEST_BYTES + 1
    transport = fx.FakeTransport()
    with pytest.raises(pe.EnhancementError):
        pe.request_proposal(
            over["scene"],
            fixtures["requested_ids"],
            transport=transport,
            env=fx.RaisingEnv(),
        )
    assert transport.call_count == 0
    # One byte under the over-limit scene is the accepted at-limit scene.
    assert len(pe.build_request_body(over["one_byte_under"], fixtures["requested_ids"])) == (
        pe.MAX_REQUEST_BYTES
    )


# --------------------------------------------------------------------------------------
# 5. confinement, teardown and the stand-in host
# --------------------------------------------------------------------------------------
def test_standin_roots_resolve_inside_and_teardown_refuses_outside(tmp_path):
    roots = fx.standin_roots(tmp_path)
    for key in fx.STANDIN_ROOT_KEYS:
        path = roots[key]
        assert path.is_dir()
        assert fx.is_within(path, tmp_path)
        assert path.resolve().relative_to(Path(tmp_path).resolve())
    outside = dict(roots)
    outside["cache"] = Path(tmp_path).resolve().parent
    with pytest.raises(fx.StandinConfinementError):
        fx.remove_standin_roots(outside)
    # The refusal is a full pre-check: nothing was deleted.
    assert all(roots[key].is_dir() for key in fx.STANDIN_ROOT_KEYS)
    fx.remove_standin_roots(roots)
    assert not any(roots[key].exists() for key in fx.STANDIN_ROOT_KEYS)


def test_host_confines_its_files_and_leaves_nothing_after_close(tmp_path):
    with host_module.HostStandin(tmp_path) as host:
        assert fx.is_within(host.root, tmp_path)
        for path in (host.workflow_path, host.config_path):
            assert path.is_file()
            assert fx.is_within(path, host.root)
        workflow = json.loads(host.workflow_path.read_text(encoding="utf-8"))
        config = json.loads(host.config_path.read_text(encoding="utf-8"))
        assert workflow["generated"] is True and config["generated"] is True
        assert workflow["clips"][0]["id"] == "clip_1"
        assert host_module.SYNTHETIC_CREDENTIAL not in host.workflow_path.read_text(
            encoding="utf-8"
        )
        assert set(host.environment) == {pe.API_KEY_ENV}
        assert host.environment[pe.API_KEY_ENV] == host_module.SYNTHETIC_CREDENTIAL
        assert all(fx.is_within(path, host.root) for path in host.touched_paths)
        host.close()
        host.close()  # idempotent
    assert list(Path(tmp_path).iterdir()) == []


def test_host_prepare_run_drives_the_real_enhancement_path(tmp_path):
    with host_module.HostStandin(tmp_path, generation_mode="ref2va") as host:
        outcome = host.run(action="prepare")
        assert outcome.kind == "blocked"  # a Prepare carrier never renders
        assert outcome.status.startswith("Prompt enhancement ready")
        assert outcome.transport_calls == 1
        assert outcome.sampler_calls == 0
        assert outcome.record_identity is not None
        record_path = pe.proposal_root(host.cache_root) / (
            pe.record_stem(host.owner) + ".json"
        )
        assert record_path.is_file()
        assert fx.is_within(record_path, host.root)
        # The synthetic credential was sent once, and only as a redacted header.
        assert host_module.SYNTHETIC_CREDENTIAL not in json.dumps(
            [dict(call.headers) for call in host.transport.calls]
        )
        # A repeated Prepare is the zero-call idempotent branch.
        again = host.run(action="prepare")
        assert again.transport_calls == 1
        assert again.record_identity == outcome.record_identity


def test_host_is_safe_to_run_twice_in_one_session(tmp_path):
    first = host_module.HostStandin(tmp_path, generation_mode="ref2va")
    try:
        second = host_module.HostStandin(tmp_path, generation_mode="ref2va")
        try:
            assert first.root != second.root
            assert not fx.is_within(first.root, second.root)
            assert first.run(action="prepare").kind == "blocked"
            assert second.run(action="prepare").kind == "blocked"
        finally:
            second.close()
    finally:
        first.close()
    assert list(Path(tmp_path).iterdir()) == []


class _CredentialGuardEnv(dict):
    """The process environment, but any read of the provider key is a failure."""

    def __getitem__(self, key):
        if key == pe.API_KEY_ENV:
            raise AssertionError("the stand-in read the process credential variable")
        return super().__getitem__(key)

    def get(self, key, default=None):
        if key == pe.API_KEY_ENV:
            raise AssertionError("the stand-in read the process credential variable")
        return super().get(key, default)


def test_host_reads_no_real_credential_and_no_process_environment(tmp_path):
    with host_module.HostStandin(tmp_path, generation_mode="ref2va") as host:
        guard = _CredentialGuardEnv({key: value for key, value in os.environ.items()})
        previous = os.environ
        os.environ = guard  # type: ignore[assignment]
        try:
            outcome = host.run(action="prepare")
        finally:
            os.environ = previous  # type: ignore[assignment]
        assert outcome.kind == "blocked"
        assert outcome.transport_calls == 1
        payloads = [outcome.status, json.dumps(outcome.state, sort_keys=True)]
        assert all(host_module.SYNTHETIC_CREDENTIAL not in text for text in payloads)


def test_host_second_instance_starts_from_an_empty_record(tmp_path):
    with host_module.HostStandin(tmp_path, generation_mode="ref2va") as host:
        assert host.current_identity() is None
        assert host.current_record() is None
        with pytest.raises(host_module.HostStandinError):
            host.run(action="approve")


# --------------------------------------------------------------------------------------
# 3b. the recording renderer calls through to the real FL2VA renderer (R1-B7)
# --------------------------------------------------------------------------------------
def test_recording_renderer_calls_through_to_the_real_extend_fl2va(tmp_path):
    with host_module.HostStandin(tmp_path) as host:
        renderer = host.recording_renderer(expect_dispatch=True)
        result = host.drive_fl2va_render(renderer=renderer)
        assert set(result) == {"ui", "result"}
        record = renderer.records[0]
        assert record["renderer"] == host_module.FL2VA_RENDERER_IDENTITY
        assert record["call_through"] is True
        assert record["sampler_calls"] == 2
        assert record["conditioner_calls"] == 2
        assert record["ref2va_calls"] == 0
        assert record["manifest_build"] == host_module.FL2VA_MANIFEST_BUILD
        # The real body's own arithmetic reached conditioning: durations only.
        assert [call.frame_count for call in host.conditioner.calls] == [362, 192]
        assert [call.guide_indices for call in host.conditioner.calls] == [
            (114, 131, 264),
            (60, 96),
        ]
        assert [call.first_present for call in host.conditioner.calls] == [True, False]
        assert [call.last_present for call in host.conditioner.calls] == [True, True]
        assert [call.prompt for call in host.conditioner.calls] == [
            "A synthetic opening beat for clip one.",
            "A synthetic middle beat for clip two.",
        ]
        assert host.sampler.count == 2
        # The extracted function is the real definition, identified by its source line.
        real = host.fl2va_renderer
        assert real is host.fl2va_namespace[host_module.FL2VA_RENDERER_NAME]
        assert real.__code__.co_filename == "extender.py"
        assert real.__code__.co_firstlineno == host_module.fl2va_renderer_line()


def test_recording_renderer_applies_the_approved_prompt_without_mutating_authored_text(
    tmp_path,
):
    with host_module.HostStandin(tmp_path) as host:
        authored = [dict(clip) for clip in host.clips]
        renderer = host.recording_renderer(expect_dispatch=True)
        host.drive_fl2va_render(
            renderer=renderer,
            applied_prompts={"clip_1": "APPROVED SYNTHETIC TEXT", "clip_2": "APPROVED TWO"},
        )
        assert [call.prompt for call in host.conditioner.calls] == [
            "APPROVED SYNTHETIC TEXT",
            "APPROVED TWO",
        ]
        assert [clip["prompt"] for clip in host.clips] == [clip["prompt"] for clip in authored]


def test_replace_only_renderer_is_prohibited_in_positive_dispatch_mode(tmp_path):
    with host_module.HostStandin(tmp_path) as host:
        stub = host.recording_renderer(call_through=False, expect_dispatch=True)
        with pytest.raises(host_module.RenderStubProhibited):
            host.drive_fl2va_render(renderer=stub)
        assert host.conditioner.calls == []
        assert host.sampler.calls == []
        # The same stub is permitted for a "nothing rendered" claim.
        allowed = host.recording_renderer(call_through=False, expect_dispatch=False)
        result = host.drive_fl2va_render(renderer=allowed)
        assert allowed.records[0]["call_through"] is False
        assert result["result"][0] == "standin-no-render"
        assert host.conditioner.calls == []


def test_host_local_url_serves_the_generated_page_and_the_real_adapter(tmp_path):
    extender_js = ROOT / "web" / "extender.js"
    assert extender_js.is_file()
    with host_module.HostStandin(tmp_path) as host:
        base_url = host.start_local_url()
        assert base_url.startswith("http://127.0.0.1:")
        status, body, content_type = host.fetch("/")
        assert status == 200
        assert b"/web/extender.js" in body
        assert "text/html" in content_type
        status, script, content_type = host.fetch("/web/extender.js")
        assert status == 200
        assert script == extender_js.read_bytes()
        assert "javascript" in content_type
        assert fx.is_within(host.page_path, host.root)
        assert host.start_local_url() == base_url  # idempotent
    assert list(Path(tmp_path).iterdir()) == []


def test_a7_doubles_names_the_boundary_fake_and_the_real_collaborators():
    doubles = host_module.A7_DOUBLES
    assert "transport" in doubles["permitted_boundary_fakes"]
    assert len(doubles["permitted_boundary_fakes"]) == 1
    joined = " ".join(doubles["real_collaborators"])
    for expected in ("record store", "digest", "admission decision", "renderer"):
        assert expected in joined
    assert "make_fl2va_conditioning" in " ".join(doubles["replaced_at_own_seams"])
    assert "_sample_h3" in " ".join(doubles["replaced_at_own_seams"])


# --------------------------------------------------------------------------------------
# 6. no network, no child process and no import-time write in the fixture module
# --------------------------------------------------------------------------------------
FORBIDDEN_MODULES = {
    "socket",
    "ssl",
    "http",
    "urllib",
    "urllib3",
    "requests",
    "aiohttp",
    "subprocess",
    "multiprocessing",
    "asyncio",
}
FORBIDDEN_TOP_LEVEL_CALLS = {
    "open",
    "write_text",
    "write_bytes",
    "mkdir",
    "makedirs",
    "urlopen",
    "run",
    "Popen",
    "system",
    "spawn",
}


def _module_tree(name):
    return ast.parse((TESTS_DIR / name).read_text(encoding="utf-8"))


def _called_name(node):
    func = node.func
    parts = []
    while isinstance(func, ast.Attribute):
        parts.append(func.attr)
        func = func.value
    if isinstance(func, ast.Name):
        parts.append(func.id)
    return ".".join(reversed(parts))


def test_fixture_module_imports_no_network_or_subprocess_module():
    tree = _module_tree("fl2va_fixtures.py")
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not imported & FORBIDDEN_MODULES, sorted(imported & FORBIDDEN_MODULES)
    called = {_called_name(node) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    for forbidden in ("urlopen", "Popen", "system", "spawn", "run"):
        assert forbidden not in called, forbidden


def test_fixture_module_performs_no_import_time_file_write():
    tree = _module_tree("fl2va_fixtures.py")
    allowed = {"sys.path.insert", "sys.path.append"}
    offenders = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            continue
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            continue
        name = _called_name(node.value)
        if name not in allowed:
            offenders.append(name)
    assert offenders == []
    # The module's own import created no file in the repository tests directory.
    assert not any(
        path.name.startswith("fl2va_") and path.suffix not in {".py"}
        for path in TESTS_DIR.iterdir()
    )


def test_standin_host_never_spawns_a_child_process():
    tree = _module_tree("fl2va_host_standin.py")
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not imported & {"subprocess", "multiprocessing"}
    called = {_called_name(node) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    for forbidden in ("Popen", "system", "spawn", "fork"):
        assert forbidden not in called, forbidden
    # The only local server binds the loopback interface.
    source = (TESTS_DIR / "fl2va_host_standin.py").read_text(encoding="utf-8")
    assert "127.0.0.1" in source
    assert "0.0.0.0" not in source
