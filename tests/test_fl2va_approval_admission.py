"""CPU-only oracles for the FL2VA approval admission, the resume carrier and the states.

Step 09 owns the backend half of the FL2VA review contract: one revision-bound approval
token, a terminal admission ledger compared against the owner-scoped head inside the same
operation, the four bounded refusal/stale payloads (refused, incomplete, invalid and
stale-with-change-categories) that never render and are never an ordinary failure, the
explicit ``resume`` carrier with its persisted snapshot, and the typed payload members the
frontend consumes.

The provider boundary is a recording transport; the render boundary is a spy (the real
renderer handoff is another module's oracle).  The FL2VA record store, the token recipe,
the admission decision and the snapshot verdict all run for real.  Every fixture is
synthetic: no network, no ComfyUI, no torch, no GPU and no real provider call.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
for entry in (str(ROOT), str(TESTS_DIR)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import fl2va_fixtures as fx  # noqa: E402
import prompt_enhancement as pe  # noqa: E402

# The shared standalone harness (the AST-extracted enabled path, the synthetic Scene, the
# FL2VA transport and the fingerprint helpers) is owned by the flow module: importing it
# reuses one extraction instead of a second copy that could drift.
import test_prompt_enhancement_flow as flow  # noqa: E402

OWNER = flow.OWNER
BRIEF = flow.BRIEF
SYSTEM_PROMPT = flow.SYSTEM_PROMPT
MODEL = flow.MODEL
NONCE = flow.FL2VA_NONCE

#: The authored sampling inputs of the synthetic execution (the standalone Scene's values).
#: The production helper is used, never a re-implementation, so the snapshot written by the
#: renderer and the resume verdict read the same recipe.
SAMPLING = {
    "steps": 4,
    "sampler_name": "euler",
    "scheduler": "simple",
    "denoise": 1.0,
    "sigmas": None,
    "width": 64,
    "height": 64,
    "megapixels": 0.40,
    "resolution_mode": "manual",
    "context_length": "22",
    "audio_context_length": 0,
    "refine_enabled": False,
    "refine_scale": 1.5,
    "refine_steps": 4,
    "refine_denoise": 0.30,
}

#: The closed vocabulary the stale payload may carry (Ref2VA's own categories).
STALE_CATEGORIES = {
    pe.CHANGE_BRIEF,
    pe.CHANGE_SYSTEM_PROMPT,
    pe.CHANGE_MODEL,
    pe.CHANGE_CLIPS,
    pe.CHANGE_REFRESH,
    pe.CHANGE_NEWLY_ELIGIBLE,
    pe.CHANGE_UNKNOWN,
}


class Fl2vaRenderSpy:
    """The render boundary: records the handoff and returns a plausible render result."""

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
            "result": ("cache-handle", len(kwargs.get("clips") or ()), 0, "", 0.0, "build"),
        }


def raw_transport(payload):
    """A one-shot transport answering with one pre-built body (never a provider call)."""

    class _Transport:
        def __init__(self):
            self.calls = []

        def __call__(self, url, headers, body, timeout):
            self.calls.append({"url": str(url), "body": bytes(body)})
            return 200, payload

    return _Transport()


def request_marker(body):
    import re

    match = re.search(r'Request marker: request_id=([^\\"\s]+)', bytes(body).decode("utf-8"))
    assert match is not None, "the FL2VA request body carried no marker"
    return match.group(1)


def refusal_body(body, *, reason="content_policy"):
    marker = request_marker(body)
    answer = {
        "schema": pe.FL2VA_SCHEMA_ID,
        "status": "refused",
        "request_id": marker,
        "reason": reason,
    }
    return fx.chat_envelope(json.dumps(answer, separators=(",", ":"), sort_keys=True))


def incomplete_body(body):
    marker = request_marker(body)
    content = fx.fl2va_answer(flow.fl2va_answer_entries(), request_id=marker).decode("utf-8")
    envelope = {
        "choices": [
            {
                "message": {"content": json.loads(content)["choices"][0]["message"]["content"]},
                "finish_reason": "length",
            }
        ]
    }
    return json.dumps(envelope, separators=(",", ":"), sort_keys=True).encode("utf-8")


def invalid_body():
    return fx.chat_envelope(b"this is not one JSON object")


class ScriptedTransport:
    """A transport that builds its answer from the request, per call."""

    def __init__(self, builder):
        self.builder = builder
        self.calls = []

    def __call__(self, url, headers, body, timeout):
        self.calls.append({"url": str(url), "body": bytes(body)})
        return 200, self.builder(bytes(body))


def prepare(scene, transport, *, revision, fingerprint, nonce=NONCE, mode="review_first",
            brief=None, clips=None):
    return scene.call(
        mode=mode,
        generation_mode="fl2va",
        transport=transport,
        approval=flow.fl2va_carrier(revision, fingerprint, nonce=nonce),
        brief=brief,
        clips=clips,
    )


def the_record(scene):
    return pe.read_fl2va_record(scene.cache, OWNER)


def record_bytes(scene):
    return pe.fl2va_record_path(scene.cache, OWNER).read_bytes()


def snapshot_inputs(record, *, clips, mode="fl2va"):
    """The production snapshot block the renderer writes and the resume verdict re-reads."""
    return flow.NS["_fl2va_snapshot_inputs"](
        record=record,
        owner=OWNER,
        mode=mode,
        clips=clips,
        sampling=SAMPLING,
    )


def resolve_call(scene, *, carrier, mode="review_first", transport=None, clips=None,
                 cross_store_probe=None, manifest=None, brief=None):
    """Call the FL2VA resolution directly (the decision is the unit under test)."""
    roster = clips if clips is not None else scene.clips
    facts = flow.fl2va_facts(roster)
    authored_brief = BRIEF if brief is None else brief
    parsed = pe.parse_carrier(carrier)
    scene_request = flow.NS["_enhancement_scene_factory"](
        brief=authored_brief,
        system_prompt=SYSTEM_PROMPT,
        model=MODEL,
        facts=facts,
        loader=scene.image_loader,
        schema_id=pe.FL2VA_SCHEMA_ID,
        request_id=str(parsed.get("nonce") or parsed.get("token") or ""),
    )
    return flow.NS["_resolve_fl2va_enhancement_execution"](
        mode=mode,
        brief=authored_brief,
        system_prompt=SYSTEM_PROMPT,
        model=MODEL,
        carrier=parsed,
        request_id=str(parsed.get("nonce") or parsed.get("token") or ""),
        owner=OWNER,
        cache_root=scene.cache,
        clips=roster,
        facts=facts,
        scene_factory=scene_request,
        transport=transport if transport is not None else scene.transport,
        env={"OPENAI_API_KEY": flow.SYNTHETIC_KEY},
        cross_store_probe=cross_store_probe,
        sampling=SAMPLING,
        manifest={} if manifest is None else manifest,
    )


# --------------------------------------------------------------------------------------
# 1. the revision-bound approval token
# --------------------------------------------------------------------------------------
def test_the_approval_token_is_the_canonical_triple_digest():
    record = pe.new_fl2va_record(
        mode="fl2va",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint="a" * 64,
        coverage=("clip_1",),
        action_state="ready",
    )
    expected = hashlib.sha256(
        json.dumps(
            {
                "v": 1,
                "revision": record.head_revision,
                "identity": record.record_identity,
                "generation": record.approval_generation,
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
    ).hexdigest()
    assert pe.fl2va_approval_token(record) == expected
    assert pe.fl2va_approval_token(None) == ""
    # Any advance of the triple mints a different token.
    assert pe.fl2va_approval_token(
        pe.advance_fl2va_head(
            record,
            mode="fl2va",
            schema_id=pe.FL2VA_SCHEMA_ID,
            fingerprint="b" * 64,
            coverage=record.coverage,
            action_state="ready",
        )
    ) != expected


def test_the_payload_exposes_the_token_and_an_admitted_approval_renders(tmp_path, monkeypatch):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    fingerprint = flow.fl2va_fingerprint(clips)
    result = prepare(
        scene, transport, revision=0, fingerprint=fingerprint
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "ready"
    stored = the_record(scene)
    assert stored is not None
    assert stored.approval_generation == 1, "an accepted publication mints a fresh approval"
    token = state["approval_token"]
    assert pe.fl2va_fingerprint_is_canonical(token)
    assert token == pe.fl2va_approval_token(stored)
    assert state["revision"] == stored.head_revision
    assert state["approval_generation"] == stored.approval_generation

    renderer = Fl2vaRenderSpy()
    monkeypatch.setitem(flow.NS, "_render_fl2va_enhanced", renderer)
    before = record_bytes(scene)
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=token,
    )
    assert renderer.calls, "an admitted approval reaches the renderer"
    assert len(transport.calls) == 1, "approval spends no provider call"
    assert record_bytes(scene) == before, "an admitted approval writes no record"
    landed = scene.state(result)
    assert landed["enhancement_status"] == "done"

    # A second deliberate Approve of the still-current token is one more admission and
    # still no provider call: an approval is re-admittable while it is the current head
    # (the unlock row depends on it) and it is never a second provider spend.
    scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=token,
    )
    assert len(renderer.calls) == 2
    assert len(transport.calls) == 1
    assert record_bytes(scene) == before


def test_an_approval_for_an_earlier_revision_is_stale_with_categories(tmp_path, monkeypatch):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    fingerprint = flow.fl2va_fingerprint(clips)
    first = prepare(scene, transport, revision=0, fingerprint=fingerprint)
    old_token = scene.state(first)["approval_token"]
    assert old_token

    # An authored edit advances the head through the declaration channel (zero calls).
    stored = the_record(scene)
    edited = "BRIEF-MARKER-SYNTHETIC an edited harbour"
    advanced = pe.advance_fl2va_head(
        stored,
        mode="fl2va",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=flow.fl2va_fingerprint(clips, brief=edited),
        coverage=stored.coverage,
        action_state="ready",
    )
    pe.write_fl2va_record(scene.cache, OWNER, advanced)
    before = record_bytes(scene)

    renderer = Fl2vaRenderSpy()
    monkeypatch.setitem(flow.NS, "_render_fl2va_enhanced", renderer)
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        brief=edited,
        transport=transport,
        approval=old_token,
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "stale"
    assert state["plan_state"] == "stale"
    categories = tuple(state["enhancement_change_categories"])
    assert categories and set(categories) <= STALE_CATEGORIES
    assert state["approval_generation"] is None
    assert state["approval_token"] == ""
    assert state["enhancement_message"].startswith("Approval is out of date:")
    assert renderer.calls == [], "a stale approval never renders"
    assert len(transport.calls) == 1, "a stale approval spends no provider call"
    assert record_bytes(scene) == before, "a stale approval touches nothing"


# --------------------------------------------------------------------------------------
# 2. the four bounded states (refused, incomplete, invalid, stale)
# --------------------------------------------------------------------------------------
def test_a_refused_answer_is_its_own_bounded_payload(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = ScriptedTransport(lambda body: refusal_body(body, reason="content_policy"))
    fingerprint = flow.fl2va_fingerprint(clips)
    result = prepare(scene, transport, revision=0, fingerprint=fingerprint)
    state = scene.state(result)
    assert state["enhancement_status"] == "refused"
    assert state["plan_state"] == "refused"
    assert state["reason_class"] == "content_policy"
    assert state["enhancement_message"] == "Enhancement refused · no video generated"
    assert scene.renderer.calls == []
    assert the_record(scene) is None, "a refusal publishes nothing"


def test_an_incomplete_answer_is_its_own_bounded_payload(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = ScriptedTransport(incomplete_body)
    result = prepare(
        scene, transport, revision=0, fingerprint=flow.fl2va_fingerprint(clips)
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "invalid"
    assert state["plan_state"] == "invalid"
    assert state["reason_class"] == "incomplete"
    assert state["enhancement_message"].startswith(
        "Enhancement response incomplete or invalid"
    )
    assert scene.renderer.calls == []
    assert the_record(scene) is None


def test_an_invalid_answer_is_its_own_bounded_payload(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = ScriptedTransport(lambda body: invalid_body())
    result = prepare(
        scene, transport, revision=0, fingerprint=flow.fl2va_fingerprint(clips)
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "invalid"
    assert state["plan_state"] == "invalid"
    assert state["reason_class"] == "invalid"
    assert state["enhancement_message"].startswith(
        "Enhancement response incomplete or invalid"
    )
    assert scene.renderer.calls == []
    assert the_record(scene) is None


def test_a_provider_failure_stays_an_ordinary_bounded_error(tmp_path):
    clips = fx.fl2va_clips()

    class Failing:
        def __init__(self):
            self.calls = []

        def __call__(self, url, headers, body, timeout):
            self.calls.append(1)
            raise OSError("synthetic transport failure")

    scene = flow.fl2va_scene(tmp_path, clips)
    result = prepare(
        scene, Failing(), revision=0, fingerprint=flow.fl2va_fingerprint(clips)
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "error", "a transport failure is not a plan state"
    assert state["plan_state"] == "stale"
    assert state["reason_class"] == ""
    assert scene.renderer.calls == []
    assert the_record(scene) is None


def test_a_refusal_after_a_current_review_exposes_it_as_previous(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    fingerprint = flow.fl2va_fingerprint(clips)
    prepare(scene, transport, revision=0, fingerprint=fingerprint)
    stored = the_record(scene)
    assert stored is not None and stored.entries
    before = record_bytes(scene)

    # The same authored inputs, a deliberate regeneration the provider refuses.
    refusing = ScriptedTransport(lambda body: refusal_body(body, reason="safety"))
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=refusing,
        approval=flow.fl2va_carrier(
            stored.head_revision, fingerprint, kind="regenerate", nonce=NONCE + "-regen"
        ),
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "refused"
    assert len(refusing.calls) == 1, "the one deliberate call was spent"
    assert record_bytes(scene) == before, "a refusal leaves the last good record untouched"
    previous = state["previous_proposal"]
    assert previous is not None
    assert previous["approvable"] is False
    assert previous["identity"] == stored.record_identity
    assert [row["clip_id"] for row in previous["entries"]] == ["clip_1", "clip_2"]
    assert state["approval_token"] == "", "Previous is never approvable"


# --------------------------------------------------------------------------------------
# 3. the automatic run, its terminal markers and the redelivery
# --------------------------------------------------------------------------------------
def test_an_automatic_run_admits_once_and_a_terminal_token_costs_nothing(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = ScriptedTransport(lambda body: flow.fx.fl2va_answer(
        flow.fl2va_answer_entries(), request_id=request_marker(body)
    ))
    fingerprint = flow.fl2va_fingerprint(clips, mode="automatic")
    token = "ca03-auto-token-1"
    carrier = flow.fl2va_carrier(0, fingerprint, kind="auto", nonce=token)

    decision = resolve_call(scene, carrier=carrier, mode="automatic", transport=transport)
    assert decision["kind"] == "render", decision
    assert len(transport.calls) == 1, "one admitted Automatic run spends one request"
    stored = the_record(scene)
    assert stored is not None and stored.entries

    # The same terminal token delivered again: answered from the marker, zero calls.
    again = resolve_call(scene, carrier=carrier, mode="automatic", transport=transport)
    assert again["kind"] == "render"
    assert len(transport.calls) == 1, "a redelivered admitted token spends nothing"
    assert again["proposal"].record_identity == stored.record_identity


def test_a_failed_automatic_run_keeps_a_terminal_marker(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = ScriptedTransport(lambda body: refusal_body(body, reason="safety"))
    fingerprint = flow.fl2va_fingerprint(clips, mode="automatic")
    carrier = flow.fl2va_carrier(0, fingerprint, kind="auto", nonce="ca03-auto-token-2")
    decision = resolve_call(scene, carrier=carrier, mode="automatic", transport=transport)
    assert decision["kind"] == "refused"
    assert decision["payload"]["enhancement_status"] == "refused"
    assert len(transport.calls) == 1
    assert the_record(scene) is None, "a refusal publishes nothing"

    again = resolve_call(scene, carrier=carrier, mode="automatic", transport=transport)
    assert again["kind"] == "refused"
    assert len(transport.calls) == 1, "the terminal marker answers the redelivery free"


# --------------------------------------------------------------------------------------
# 4. the resume carrier and the persisted snapshot
# --------------------------------------------------------------------------------------
def test_the_resume_carrier_shape_is_bounded():
    snapshot = "a" * 64
    parsed = pe.parse_carrier(
        json.dumps(
            {
                "kind": "resume",
                "snapshot": snapshot,
                "revision": 2,
                "fingerprint": "b" * 64,
            }
        )
    )
    assert parsed == {
        "kind": "resume",
        "snapshot": snapshot,
        "revision": 2,
        "fingerprint": "b" * 64,
    }
    refused = (
        {"kind": "resume", "snapshot": snapshot, "revision": 2},
        {"kind": "resume", "snapshot": "not-a-digest", "revision": 2, "fingerprint": "b" * 64},
        {
            "kind": "resume",
            "snapshot": snapshot,
            "revision": 2,
            "fingerprint": "b" * 64,
            "nonce": "n",
        },
        {"kind": "resume", "snapshot": snapshot, "revision": True, "fingerprint": "b" * 64},
        {"kind": "resume", "revision": 2, "fingerprint": "b" * 64},
    )
    for payload in refused:
        with pytest.raises(pe.ConfigurationError) as info:
            pe.parse_carrier(json.dumps(payload))
        assert info.value.category == "carrier"
        assert json.dumps(payload) not in info.value.message
    assert pe.FL2VA_CARRIER_KINDS == ("prepare", "regenerate", "auto", "resume")


def test_the_snapshot_block_and_its_resume_id_are_derived_from_the_record(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    prepare(scene, transport, revision=0, fingerprint=flow.fl2va_fingerprint(clips))
    stored = the_record(scene)
    block = pe.fl2va_snapshot_block(
        stored,
        owner=OWNER,
        mode="fl2va",
        clip_ids=("clip_1", "clip_2"),
        timing={"clip_1": {"frame_count": 362, "fps": 24}, "clip_2": {"frame_count": 192, "fps": 24}},
        seeds={"clip_1": 11, "clip_2": 22},
        sampling=SAMPLING,
    )
    assert block["schema"] == 1
    assert block["owner"] == OWNER
    assert block["project_token"] == stored.project_token
    assert block["head_revision"] == stored.head_revision
    assert block["record_identity"] == stored.record_identity
    assert block["approval_generation"] == stored.approval_generation
    assert block["clip_ids"] == ["clip_1", "clip_2"]
    # No path, credential, prompt text or media in the immutable execution snapshot.
    text = json.dumps(block, sort_keys=True)
    assert BRIEF not in text and SYSTEM_PROMPT not in text and MODEL not in text
    assert "\\" not in text and "/" not in text.replace("fl2va", "")

    with_snapshot = pe.with_fl2va_snapshot(stored, block)
    assert with_snapshot.head_revision == stored.head_revision
    assert with_snapshot.record_identity == stored.record_identity
    assert pe.resume_id(with_snapshot) == pe.resume_id(with_snapshot)
    assert pe.resume_id(with_snapshot) != ""
    assert pe.resume_id(stored) == ""
    cleared = pe.fl2va_clear_snapshot(with_snapshot)
    assert cleared.snapshot is None
    assert cleared.record_identity == stored.record_identity


def test_resolve_resume_refuses_every_binding_mismatch(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    prepare(scene, transport, revision=0, fingerprint=flow.fl2va_fingerprint(clips))
    stored = the_record(scene)
    block = pe.fl2va_snapshot_block(
        stored,
        owner=OWNER,
        mode="fl2va",
        clip_ids=("clip_1", "clip_2"),
        timing={"clip_1": {"frame_count": 362, "fps": 24}, "clip_2": {"frame_count": 192, "fps": 24}},
        seeds={"clip_1": 11, "clip_2": 22},
        sampling=SAMPLING,
    )
    record = pe.with_fl2va_snapshot(stored, block)
    submitted = pe.resume_id(record)
    committed = {
        "clip_1": {"commit_id": "commit-clip-1", "provenance": "enhanced"},
        "clip_2": {"commit_id": "commit-clip-2", "provenance": "enhanced"},
    }
    current = {
        "owner": OWNER,
        "project_token": stored.project_token,
        "mode": "fl2va",
        "head_revision": stored.head_revision,
        "record_identity": stored.record_identity,
        "approval_generation": stored.approval_generation,
        "clip_ids": ["clip_1", "clip_2"],
        "timing": {
            "clip_1": {"frame_count": 362, "fps": 24},
            "clip_2": {"frame_count": 192, "fps": 24},
        },
        "seeds": {"clip_1": 11, "clip_2": 22},
        "sampling": SAMPLING,
        "committed": committed,
    }
    verdict = pe.resolve_resume(record, submitted_id=submitted, current_inputs=current)
    assert verdict == {"kind": "resume", "completed": ["clip_1", "clip_2"], "pending": []}

    # A dropped or unprovenanced descriptor is unfinished, never completed.
    dropped = dict(current, committed={"clip_1": committed["clip_1"]})
    partial = pe.resolve_resume(record, submitted_id=submitted, current_inputs=dropped)
    assert partial == {"kind": "resume", "completed": ["clip_1"], "pending": ["clip_2"]}
    unknown = dict(
        current,
        committed={
            "clip_1": {"commit_id": "", "provenance": "enhanced"},
            "clip_2": {"commit_id": "commit-clip-2", "provenance": "unknown"},
        },
    )
    assert pe.resolve_resume(record, submitted_id=submitted, current_inputs=unknown) == {
        "kind": "resume",
        "completed": [],
        "pending": ["clip_1", "clip_2"],
    }

    # An absent or unreadable snapshot, and every bound member mismatch, refuse.
    assert pe.resolve_resume(stored, submitted_id=submitted, current_inputs=current) == {
        "kind": "refuse",
        "reason": "missing",
    }
    assert pe.resolve_resume(record, submitted_id="c" * 64, current_inputs=current) == {
        "kind": "refuse",
        "reason": "mismatch",
    }
    assert pe.resolve_resume(
        pe.with_fl2va_snapshot(stored, {"schema": 99}), submitted_id=submitted,
        current_inputs=current,
    ) == {"kind": "refuse", "reason": "invalid"}
    for key, value in (
        ("owner", "another_owner"),
        ("project_token", "f" * 32),
        ("mode", "ref2va"),
        ("head_revision", stored.head_revision + 1),
        ("record_identity", "d" * 64),
        ("approval_generation", stored.approval_generation + 1),
        ("clip_ids", ["clip_2", "clip_1"]),
        ("seeds", {"clip_1": 11, "clip_2": 23}),
        ("sampling", dict(SAMPLING, steps=8)),
        ("timing", {"clip_1": {"frame_count": 362, "fps": 24}, "clip_2": {"frame_count": 191, "fps": 24}}),
    ):
        mismatched = dict(current)
        mismatched[key] = value
        assert pe.resolve_resume(record, submitted_id=submitted, current_inputs=mismatched) == {
            "kind": "refuse",
            "reason": "mismatch",
        }, key
    grown_timing = dict(
        current,
        timing={"clip_1": {"frame_count": 362, "fps": 24}},
    )
    assert pe.resolve_resume(record, submitted_id=submitted, current_inputs=grown_timing) == {
        "kind": "refuse",
        "reason": "mismatch",
    }
    stale_cache = dict(
        current, committed={**committed, "clip_9": {"commit_id": "x", "provenance": "off"}}
    )
    assert pe.resolve_resume(record, submitted_id=submitted, current_inputs=stale_cache) == {
        "kind": "refuse",
        "reason": "mismatch",
    }


def test_a_resume_is_admitted_once_and_a_revoked_snapshot_is_stale(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    fingerprint = flow.fl2va_fingerprint(clips)
    prepare(scene, transport, revision=0, fingerprint=fingerprint)
    stored = the_record(scene)
    block = flow.NS["_fl2va_snapshot_inputs"](
        record=stored, owner=OWNER, mode="fl2va", clips=clips, sampling=SAMPLING
    )
    pe.write_fl2va_record(scene.cache, OWNER, pe.with_fl2va_snapshot(stored, block))
    record = the_record(scene)
    submitted = pe.resume_id(record)
    assert submitted

    carrier = json.dumps(
        {
            "kind": "resume",
            "snapshot": submitted,
            "revision": record.head_revision,
            "fingerprint": fingerprint,
        }
    )
    decision = resolve_call(scene, carrier=carrier)
    assert decision["kind"] == "render", decision
    assert len(transport.calls) == 1, "a resume spends zero provider calls"
    assert decision["resume"]["snapshot"] == submitted

    # The same snapshot cannot resume twice while the first execution is in flight.
    second = resolve_call(scene, carrier=carrier)
    assert second["kind"] == "stale"
    assert second["payload"]["snapshot_id"] is None
    assert second["payload"]["resume_available"] is False
    assert len(transport.calls) == 1
    flow.NS["_fl2va_resume_release"](
        cache_root=scene.cache, owner=OWNER, decision=decision
    )

    # A revoked snapshot (an authored edit cleared it in the head's own write) refuses.
    revoked = pe.fl2va_clear_snapshot(the_record(scene))
    pe.write_fl2va_record(scene.cache, OWNER, revoked)
    before = record_bytes(scene)
    refused = resolve_call(scene, carrier=carrier)
    assert refused["kind"] == "stale"
    assert refused["payload"]["enhancement_message"] == (
        "Interrupted run can no longer be resumed — run again."
    )
    assert refused["payload"]["snapshot_id"] is None
    assert refused["payload"]["resume_available"] is False
    assert record_bytes(scene) == before, "a refused resume touches nothing"
    assert len(transport.calls) == 1


# --------------------------------------------------------------------------------------
# 5. the final admission re-check, the issued-token replay and the typed members
# --------------------------------------------------------------------------------------
def test_the_final_recheck_aborts_a_render_when_the_head_moved(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    fingerprint = flow.fl2va_fingerprint(clips)
    prepare(scene, transport, revision=0, fingerprint=fingerprint)
    stored = the_record(scene)
    carrier = pe.fl2va_approval_token(stored)
    decision = resolve_call(scene, carrier=carrier)
    assert decision["kind"] == "render"

    edited = pe.advance_fl2va_head(
        stored,
        mode="fl2va",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=flow.fl2va_fingerprint(clips, brief="BRIEF-MARKER-SYNTHETIC moved"),
        coverage=stored.coverage,
        action_state="ready",
    )
    pe.write_fl2va_record(scene.cache, OWNER, edited)
    blocked = flow.NS["_fl2va_admission_recheck"](
        cache_root=scene.cache,
        owner=OWNER,
        decision=decision,
        clips=clips,
        mode="review_first",
    )
    assert blocked is not None
    assert blocked["kind"] == "stale"
    assert blocked["payload"]["enhancement_status"] == "stale"
    assert blocked["payload"]["plan_state"] == "stale"
    assert tuple(blocked["payload"]["enhancement_change_categories"])
    assert len(transport.calls) == 1, "the re-check spends nothing"


def test_a_same_mode_issued_token_is_refused_across_modes(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    fingerprint = flow.fl2va_fingerprint(clips)
    prepare(scene, transport, revision=0, fingerprint=fingerprint)
    issued = pe.fl2va_approval_token(the_record(scene))

    # The same cache root holds a Ref2VA proposal: its identity is the other mode's token.
    ref2va_clips = [flow.make_clip("clip1", duration=15.0, prompt="Card text.")]
    ref2va_facts = flow.NS["_enhancement_slot_facts"](
        clips=ref2va_clips,
        refs=(),
        ref_videos=(),
        ref_video_audios=(),
        local_picture_slots=(),
        standalone_audio_plan=None,
        assignments=[],
    )
    base = pe.base_fingerprint(
        brief=BRIEF,
        system_prompt=SYSTEM_PROMPT,
        model=MODEL,
        refresh_revision=0,
        clips=ref2va_facts,
    )
    components = pe.component_digests(
        brief=BRIEF,
        system_prompt=SYSTEM_PROMPT,
        model=MODEL,
        clips=ref2va_facts,
        refresh_revision=0,
    )
    proposal = pe.build_proposal(
        base_fingerprint=base,
        entries=(pe.ProposalEntry(clip_id="clip1", prompt="Reviewed text."),),
        components=components,
    )
    pe.write_proposal(scene.cache, OWNER, proposal)

    with pytest.raises(pe.ConfigurationError) as info:
        scene.call(
            mode="review_first",
            generation_mode="ref2va",
            approval=issued,
            env=flow.RaisingEnv(),
            clips=ref2va_clips,
        )
    assert info.value.category == "replay"
    assert "other generation mode" in info.value.message
    assert len(transport.calls) == 1

    with pytest.raises(pe.ConfigurationError) as info:
        scene.call(
            mode="review_first",
            generation_mode="fl2va",
            approval=proposal.identity,
            env=flow.RaisingEnv(),
        )
    assert info.value.category == "replay"
    assert "other generation mode" in info.value.message


def test_the_typed_payload_members_are_bounded(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    result = prepare(
        scene, transport, revision=0, fingerprint=flow.fl2va_fingerprint(clips)
    )
    state = scene.state(result)
    for member in (
        "revision",
        "approval_generation",
        "approval_token",
        "plan_state",
        "snapshot_id",
        "requested_clip_ids",
        "previous_proposal",
        "reason_class",
        "resume_available",
    ):
        assert member in state, member
    assert isinstance(state["revision"], int) and not isinstance(state["revision"], bool)
    assert isinstance(state["approval_generation"], int)
    assert pe.fl2va_fingerprint_is_canonical(state["approval_token"])
    assert state["plan_state"] in pe.FL2VA_PLAN_STATES
    assert state["plan_state"] == "ready"
    assert state["snapshot_id"] is None
    assert state["requested_clip_ids"] == ["clip_1", "clip_2"]
    assert state["previous_proposal"] is None
    assert state["reason_class"] == ""
    # A missing or unknown plan state is reported as stale, never ready.
    assert flow.NS["_fl2va_plan_state"](None) == "stale"
    assert flow.NS["_fl2va_plan_state"]("automatic-ready") == "stale"
    assert flow.NS["_fl2va_plan_state"]("bogus") == "stale"
    assert flow.NS["_fl2va_plan_state"]("ready", automatic=True) == "automatic-idle"
    assert (
        flow.NS["_fl2va_plan_state"]("ready", automatic=True)
        not in ("automatic-ready", "ready")
    )
    assert set(pe.FL2VA_AUTOMATIC_PLAN_STATES) == {
        flow.NS["_fl2va_plan_state"](name, automatic=True)
        for name in pe.FL2VA_AUTOMATIC_PLAN_STATES
    }


def test_an_automatic_payload_uses_only_automatic_members(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = ScriptedTransport(lambda body: refusal_body(body, reason="safety"))
    result = scene.call(
        mode="automatic",
        generation_mode="fl2va",
        transport=transport,
        approval=flow.fl2va_carrier(
            0, flow.fl2va_fingerprint(clips, mode="automatic"), kind="auto",
            nonce="ca03-auto-token-3",
        ),
    )
    state = scene.state(result)
    assert state["plan_state"] in pe.FL2VA_AUTOMATIC_PLAN_STATES
    assert state["plan_state"] == "automatic-refused"
    assert state["plan_state"] != "automatic-ready"


# --------------------------------------------------------------------------------------
# 6. a paused response released after an editorial advance
# --------------------------------------------------------------------------------------
def test_a_paused_response_released_after_an_edit_publishes_nothing(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    fingerprint = flow.fl2va_fingerprint(clips)
    prepare(scene, transport, revision=0, fingerprint=fingerprint)
    stored = the_record(scene)
    before = record_bytes(scene)

    class ReleasingTransport(flow.Fl2vaTransport):
        """Holds the answer, commits a competing head arrival, then releases it."""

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
            self.head_bytes = record_bytes(scene)
            return super().__call__(url, headers, body, timeout)

    paused = ReleasingTransport()
    edited = "BRIEF-MARKER-SYNTHETIC a racing harbour"
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        brief=edited,
        transport=paused,
        approval=flow.fl2va_carrier(
            0, flow.fl2va_fingerprint(clips, brief=edited), nonce=NONCE + "-race"
        ),
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "stale"
    assert len(paused.calls) == 1, "the paused call was spent exactly once"
    assert record_bytes(scene) == paused.head_bytes, "the late result wrote nothing"
    assert the_record(scene).fingerprint == "e" * 64
    assert before != paused.head_bytes
    assert scene.renderer.calls == []


def test_an_identical_bytes_regeneration_mints_a_new_generation(tmp_path, monkeypatch):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    fingerprint = flow.fl2va_fingerprint(clips)
    first = prepare(scene, transport, revision=0, fingerprint=fingerprint)
    old_token = scene.state(first)["approval_token"]
    stored = the_record(scene)
    generation = stored.approval_generation

    regenerated = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=flow.fl2va_carrier(
            stored.head_revision, fingerprint, kind="regenerate", nonce=NONCE + "-regen"
        ),
    )
    assert scene.state(regenerated)["enhancement_status"] == "ready"
    assert len(transport.calls) == 2, "one deliberate regeneration is one fresh call"
    updated = the_record(scene)
    assert updated.approval_generation == generation + 1
    assert updated.record_identity != stored.record_identity
    assert updated.entries[0].prompt == stored.entries[0].prompt, "identical provider bytes"

    renderer = Fl2vaRenderSpy()
    monkeypatch.setitem(flow.NS, "_render_fl2va_enhanced", renderer)
    before = record_bytes(scene)
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        transport=transport,
        approval=old_token,
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "stale"
    assert tuple(state["enhancement_change_categories"])
    assert renderer.calls == []
    assert len(transport.calls) == 2
    assert record_bytes(scene) == before
