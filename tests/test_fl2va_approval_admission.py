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

**CA-03 code-review repair RED, recorded before the fix.**

* R1-B4 - ``test_an_approval_over_changed_authored_inputs_is_stale_without_a_head_advance``
  (``assert 'done' == 'stale'``): the head is not advanced at all, the submitted value is the
  exact current approval token, and only a guide image was replaced under the same guide id.
  The approval was admitted and rendered against the changed inputs.
* R1-B3 - ``test_a_post_toggle_prepare_reresolves_and_never_renders_the_applied_index``
  (``assert 'ready' == 'stale'`` on the toggle's own advance, then, at the same seam, a
  post-toggle Prepare reporting ``ready`` for **zero** provider calls with ``g2: 130`` still
  carried and a fresh approval token minted for it).  After the fix the same probe spends
  exactly one call, republishes ``g2: 131`` and renders the row at its authored index.
"""

from __future__ import annotations

import ast
import copy
import dataclasses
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
import fl2va_host_standin as host_standin  # noqa: E402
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


def test_an_approval_over_changed_authored_inputs_is_stale_without_a_head_advance(
    tmp_path, monkeypatch
):
    """R1-B4: admission compares the recomputed fingerprint with the head's.

    The previous oracle advances the head first, so it proves only that the token is
    revision-bound.  Here the head does not move at all: the submitted value is the exact
    current approval token, and the only change is in the authored inputs - a guide image
    replaced under the same guide id.  Admission must refuse as stale with its categories,
    spend no provider call, write nothing and reach no renderer, because the stored review's
    prompt and indices were authored for the old image.
    """
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    fingerprint = flow.fl2va_fingerprint(clips)
    prepared = prepare(scene, transport, revision=0, fingerprint=fingerprint)
    token = scene.state(prepared)["approval_token"]
    stored = the_record(scene)
    assert stored is not None and stored.entries
    assert token == pe.fl2va_approval_token(stored), "the oracle needs the current token"
    before = record_bytes(scene)

    replaced = copy.deepcopy(scene.clips)
    replaced[0]["guides"][1]["frame"] = {
        "id": flow.content_id("replaced-guide-image"),
        "name": "synthetic-replaced.png",
        "mime": "image/png",
        "size_bytes": 16,
    }
    assert flow.fl2va_fingerprint(replaced) != stored.fingerprint, (
        "the replaced guide image did not move the authored fingerprint"
    )
    assert pe.read_fl2va_record(scene.cache, OWNER).head_revision == stored.head_revision

    renderer = Fl2vaRenderSpy()
    monkeypatch.setitem(flow.NS, "_render_fl2va_enhanced", renderer)
    result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        clips=replaced,
        transport=transport,
        approval=token,
    )
    state = scene.state(result)
    assert state["enhancement_status"] == "stale", (
        "an approval was admitted against authored inputs that no longer match the head's "
        "fingerprint, so the stored review rendered against changed inputs"
    )
    assert state["plan_state"] == "stale"
    categories = tuple(state["enhancement_change_categories"])
    assert categories and set(categories) <= STALE_CATEGORIES
    assert state["approval_generation"] is None
    assert state["approval_token"] == ""
    assert renderer.calls == [], "a mismatched approval reached the renderer"
    assert len(transport.calls) == 1, "a mismatched approval spent a provider call"
    assert record_bytes(scene) == before, "a mismatched approval wrote the record"
    assert the_record(scene).fingerprint == stored.fingerprint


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


# --------------------------------------------------------------------------------------
# 7. the server-supplied project token and the guide-toggle route
# --------------------------------------------------------------------------------------
# The gap this section closes: the enhancement payload and the state readback never carried
# the FL2VA head's own ``project_token``, while the internal state route requires it (the
# readback refuses a token-less request and the POST refuses an empty one).  The browser
# therefore learned the token from nowhere, kept the guide-ownership intent pending and
# never sent its bounded context.  Both oracles drive the real route helpers directly - no
# browser, no server process - and the token they POST is the one the server supplied.
_ROUTE_FUNCTIONS = (
    "_fl2va_state_payload",
    "_fl2va_state_readback",
    "_fl2va_state_declaration",
    "_fl2va_guide_mode_toggle",
    "_fl2va_guide_toggle_context",
    "_fl2va_applied_mirror_rows",
    "_anchor_frame_set",
    "pin_fixed_frame",
)


def route_namespace(*, applied=None):
    """The real readback/declaration/toggle helpers, host-free.

    Only the two host seams are injected: the committed FL2VA manifest descriptor (the
    applied-frame authority a real cache would hold) and the module's own guide-id bound.
    The per-owner transaction, the record store, the token comparison and the pin all run
    for real.
    """
    tree = flow.module_tree()
    nodes = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in _ROUTE_FUNCTIONS
    ]
    missing = set(_ROUTE_FUNCTIONS) - {node.name for node in nodes}
    assert not missing, f"extender.py lost the state-route helpers: {sorted(missing)}"
    namespace = dict(flow.NS)
    namespace["dataclasses"] = dataclasses

    def descriptor(owner, clip_id):
        if applied is None or str(applied.get("clip_id")) != str(clip_id):
            return None
        return dict(applied)

    namespace["_fl2va_manifest_descriptor"] = descriptor
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "_GUIDE_ID_MAX_CHARS"
            for target in node.targets
        ):
            exec(compile(ast.Module(body=[node], type_ignores=[]), "extender.py", "exec"), namespace)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "extender.py", "exec"), namespace)
    return namespace


def toggle_context(record, *, guide_id="g3", fingerprint="c" * 64):
    """The one bounded toggle context a displayed FL2VA review row builds, verbatim."""
    entry = next(item for item in record.entries if str(item.clip_id) == "clip_1")
    guide = next(row for row in entry.guides if str(row.guide_id) == guide_id)
    return {
        "clip_id": str(entry.clip_id),
        "guide_id": str(guide.guide_id),
        "image_id": str(guide.frame_asset),
        "authored_frame": int(guide.authored_frame_idx),
        "frame_count": int(entry.frame_count),
        "revision": int(record.head_revision),
        "fingerprint": str(fingerprint),
    }


def applied_descriptor(context, *, frame_idx=263):
    """The committed FL2VA manifest descriptor whose applied frame a Fixed toggle pins."""
    return {
        "clip_id": context["clip_id"],
        "first_frame": True,
        "last_frame": True,
        "guide_frames": {
            context["guide_id"]: {
                "frame_idx": int(frame_idx),
                "image_id": context["image_id"],
            }
        },
    }


def test_the_payload_and_the_readback_carry_the_minted_project_token(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    result = prepare(scene, transport, revision=0, fingerprint=flow.fl2va_fingerprint(clips))
    stored = the_record(scene)
    state = scene.state(result)

    # The execution payload the browser already adopts is the client's supply path.
    assert "project_token" in state, (
        "the enhancement payload carries no project token, so the guide-ownership toggle "
        "can never POST: it has nothing to send"
    )
    assert state["project_token"] == stored.project_token
    # It is the head's own minted continuity binding, never a second identity scheme.
    assert len(stored.project_token) == 2 * pe.FL2VA_PROJECT_TOKEN_BYTES
    assert state["project_token"] != state["approval_token"]

    # The state readback returns the same member for the owner that presents the token.
    namespace = route_namespace()
    status, readback = namespace["_fl2va_state_readback"](
        scene.cache, OWNER, state["project_token"]
    )
    assert status == 200 and readback["bound"] is True
    assert "project_token" in readback, (
        "the state readback carries no project token, so a reload can never recover it"
    )
    assert readback["project_token"] == stored.project_token

    # ...while the paths that deliberately keep their pre-change shape stay unchanged.
    assert "project_token" not in flow.NS["_enhancement_payload"](
        mode="review_first", status="ready"
    ), "the Ref2VA payload gained a member"
    assert "project_token" not in namespace["_fl2va_state_payload"](None)


def test_a_guide_toggle_posts_with_the_token_the_server_supplied(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    result = prepare(scene, transport, revision=0, fingerprint=flow.fl2va_fingerprint(clips))
    stored = the_record(scene)
    context = toggle_context(stored)
    namespace = route_namespace(applied=applied_descriptor(context))
    declaration = namespace["_fl2va_state_declaration"]

    # The client sends exactly what the server gave it, on the path it already returns.
    token = str(scene.state(result).get("project_token") or "")
    assert token == stored.project_token, (
        "the server supplied no project token, so the toggle can only be refused (the "
        f"client sent {token!r})"
    )

    status, answer = declaration(
        scene.cache,
        {"owner_id": OWNER, "project_token": token, "guide_toggle": context},
    )
    assert status == 200, answer
    assert answer["ok"] is True
    assert answer["changed"] is True
    assert answer["revision"] == stored.head_revision + 1
    assert answer["guide_updates"] == [
        {"guide_id": context["guide_id"], "authored_frame": 263}
    ], "the toggle did not pin the committed applied frame the descriptor holds"

    after = pe.read_fl2va_record(scene.cache, OWNER)
    assert after.head_revision == stored.head_revision + 1
    assert after.fingerprint == context["fingerprint"]
    assert after.project_token == stored.project_token, "the toggle minted a second identity"
    # R1-B3: the captured 263 is handed to the browser (which makes it the row's authored
    # index on the next publication).  The reviewed pre-toggle entry is invalidated by the
    # same advance and the head is no longer admittable, so nothing can render the review
    # that was authored for the other ownership.
    assert after.action_state == "stale"
    assert [entry.clip_id for entry in after.entries] == ["clip_2"]
    assert after.coverage == ("clip_2",)

    # A wrong token is still refused and writes nothing.
    before = record_bytes(scene)
    status, answer = declaration(
        scene.cache,
        {
            "owner_id": OWNER,
            "project_token": "f" * 32,
            "guide_toggle": toggle_context(stored),
        },
    )
    assert status == 409
    assert answer == {"ok": False, "reason": "foreign_project"}
    assert record_bytes(scene) == before

    # An absent token is refused before the toggle is even resolved.
    status, answer = declaration(
        scene.cache,
        {"owner_id": OWNER, "guide_toggle": toggle_context(stored)},
    )
    assert status == 400 and answer["ok"] is False
    assert "project token" in answer["error"]
    assert record_bytes(scene) == before


def published_entry(clip, *, guide_frames):
    """One published FL2VA entry: the clip's authored rows plus a chosen index map."""
    return pe.Fl2vaEntry(
        clip_id=str(clip["id"]),
        prompt=f"Reviewed synthetic text for {clip['id']}.",
        guides=tuple(
            pe.Fl2vaGuideEntry(
                guide_id=str(row["guide_id"]),
                frame_asset=str((row.get("frame") or {}).get("id") or ""),
                authored_frame_idx=int(row.get("frame_idx") or 0),
                timing_mode=str(row.get("timing_mode") or ""),
            )
            for row in clip.get("guides") or ()
        ),
        frame_count=int(flow.NS["_duration_to_frames"](clip["duration"])),
        guide_frames=tuple((str(key), int(value)) for key, value in guide_frames),
    )


def seed_head(scene, clips, *, guide_frames):
    """Publish one head over ``clips`` whose resolved indices are ``guide_frames``."""
    record = pe.fl2va_record_published(
        None,
        mode="fl2va",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=flow.fl2va_fingerprint(clips),
        coverage=tuple(str(clip["id"]) for clip in clips),
        action_state="ready",
        entries=tuple(
            published_entry(clip, guide_frames=guide_frames.get(str(clip["id"]), ()))
            for clip in clips
        ),
        approval_generation=1,
        request_id="ca03-seeded-review",
    )
    pe.write_fl2va_record(scene.cache, OWNER, record)
    return record


def test_a_post_toggle_prepare_reresolves_and_never_renders_the_applied_index(
    tmp_path, monkeypatch
):
    """R1-B3 end to end: the toggle invalidates, Prepare re-resolves, Approve renders authored.

    The head is seeded with the review of the PE state, including the provider's index 130
    for g2, while g2's Fixed neighbour sits at 114 (16 frames apart).  Switching g2 to Fixed
    must not leave that review current: the pre-toggle approval is stale with its categories
    and spends nothing, the next Prepare spends exactly one call for the toggled clip, and
    the approval of the republished review hands the now-Fixed row its authored 131.
    """
    clips_before = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips_before)
    pre_fingerprint = flow.fl2va_fingerprint(scene.clips)
    seeded = seed_head(
        scene,
        scene.clips,
        guide_frames={"clip_1": (("g2", 130), ("g3", 264)), "clip_2": (("g2", 96),)},
    )
    assert seeded.fingerprint == pre_fingerprint
    old_token = pe.fl2va_approval_token(seeded)

    # The authored toggle: g2 becomes Fixed and keeps the authored 131.
    clips_after = copy.deepcopy(scene.clips)
    clips_after[0]["guides"][1]["timing_mode"] = "fixed"
    post_fingerprint = flow.fl2va_fingerprint(clips_after)
    assert post_fingerprint != pre_fingerprint

    context = toggle_context(seeded, guide_id="g2", fingerprint=post_fingerprint)
    namespace = route_namespace(applied=applied_descriptor(context, frame_idx=130))
    status, answer = namespace["_fl2va_state_declaration"](
        scene.cache,
        {
            "owner_id": OWNER,
            "project_token": seeded.project_token,
            "guide_toggle": context,
        },
    )
    assert status == 200, answer
    assert answer["changed"] is True
    assert answer["guide_updates"] == [], (
        "the pin captured 130 although it is 16 frames from the Fixed neighbour 114"
    )
    toggled = pe.read_fl2va_record(scene.cache, OWNER)
    toggled_bytes = record_bytes(scene)
    assert toggled.head_revision == seeded.head_revision + 1
    assert toggled.action_state == "stale"
    assert [entry.clip_id for entry in toggled.entries] == ["clip_2"]
    assert toggled.coverage == ("clip_2",)

    # The review written for the other ownership is out of date: stale with its categories,
    # zero provider calls, zero renders and no write.
    transport = ScriptedTransport(
        lambda body: fx.fl2va_answer(
            (
                {
                    "clip_id": "clip_1",
                    "description": flow.FL2VA_PROMPT_CLIP_1,
                    "soundscape": "Synthetic gulls over water.",
                    "music": "",
                    "guide_frames": {"g3": 264},
                },
            ),
            request_id=request_marker(body),
        )
    )
    renderer = Fl2vaRenderSpy()
    monkeypatch.setitem(flow.NS, "_render_fl2va_enhanced", renderer)
    stale_result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        clips=clips_after,
        transport=transport,
        approval=old_token,
    )
    state = scene.state(stale_result)
    assert state["enhancement_status"] == "stale"
    assert state["plan_state"] == "stale"
    # The head's fingerprint is current (the toggle advanced it) but the toggled clip is no
    # longer covered, so the closed vocabulary names it: the review must be prepared again.
    assert tuple(state["enhancement_change_categories"]) == (pe.CHANGE_NEWLY_ELIGIBLE,)
    assert renderer.calls == [], "a pre-toggle approval rendered the toggled review"
    assert transport.calls == [], "a pre-toggle approval spent a provider call"
    assert record_bytes(scene) == toggled_bytes

    # The next Prepare cannot reuse the pre-toggle review: exactly one call re-resolves the
    # toggled clip and the republished entry records the row as Fixed.
    prepared_result = prepare(
        scene,
        transport,
        revision=toggled.head_revision,
        fingerprint=post_fingerprint,
        nonce=NONCE + "-post-toggle",
        clips=clips_after,
    )
    assert len(transport.calls) == 1, (
        "the post-toggle Prepare reused the pre-toggle review for zero calls instead of "
        "re-resolving the clip whose ownership changed"
    )
    state = scene.state(prepared_result)
    assert state["enhancement_status"] == "ready"
    published = the_record(scene)
    clip_one = next(entry for entry in published.entries if entry.clip_id == "clip_1")
    assert [guide.timing_mode for guide in clip_one.guides] == ["fixed", "fixed", "pe"]
    # The republished review resolves the whole merged series in card order: the now-Fixed
    # row records its authored 131, and the pre-toggle provider value 130 is gone.
    assert dict(clip_one.guide_frames) == {"g1": 114, "g2": 131, "g3": 264}

    # Approving the republished review hands the Fixed row its authored 131, never the
    # provider's 130 that the pre-toggle review carried.
    approved = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        clips=clips_after,
        transport=transport,
        approval=state["approval_token"],
    )
    assert scene.state(approved)["enhancement_status"] == "done"
    assert len(renderer.calls) == 1, "the republished review was not admitted once"
    handoff = renderer.calls[0][1]["applied_guide_frames"]["clip_1"]
    assert {key: value["frame_idx"] for key, value in handoff.items()} == {
        "g1": 114,
        "g2": 131,
        "g3": 264,
    }
    assert 130 not in {value["frame_idx"] for value in handoff.values()}, (
        "the approved handoff still carries the provider index chosen for the PE ownership"
    )
    assert len(transport.calls) == 1, "the approval spent a provider call"


@pytest.mark.parametrize("declared_state", ("ready", "stale"))
def test_a_declared_authored_edit_never_leaves_the_previous_review_current(
    tmp_path, monkeypatch, declared_state
):
    """R1-B3's carry on the declaration route: a declared edit invalidates the review.

    The browser's declaration is the only arrival for an authored edit, and its body carries
    exactly seven members - no clip attribution at all.  An advance that kept the pre-edit
    entries therefore left a record whose ``fingerprint`` describes the new authored inputs
    while its ``entries`` describe the old ones, and the next Prepare took the
    complete-current-record shortcut: ``ready`` for zero provider calls over a review written
    for different inputs.  The equivalent here is the whole declaration scope: the affected
    clip set is every clip the fingerprint covers, so the advance drops every entry and the
    coverage, stamps a head that presented a current proposal ``stale``, and the next Prepare
    re-resolves the scene in one request.

    Both arriving action states are covered: a region that still shows a ``ready`` review (the
    head must stop being admittable) and one that already knows the edit retired it (``stale``)
    - the latter is the reported probe, where the carried entries alone produced ``ready`` for
    zero calls.
    """
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    seeded = prepare(
        scene, transport, revision=0, fingerprint=flow.fl2va_fingerprint(scene.clips)
    )
    assert scene.state(seeded)["enhancement_status"] == "ready"
    stored = the_record(scene)
    assert [entry.clip_id for entry in stored.entries] == ["clip_1", "clip_2"]
    assert len(transport.calls) == 1
    old_token = pe.fl2va_approval_token(stored)

    # The authored edit (a brief change) reaches the head as the browser sends it: exactly the
    # seven declaration members, the new fingerprint and the action state the region showed.
    edited_brief = "BRIEF-MARKER-SYNTHETIC the declared edit"
    post = flow.fl2va_fingerprint(scene.clips, brief=edited_brief)
    assert post != stored.fingerprint
    namespace = route_namespace()
    status, answer = namespace["_fl2va_state_declaration"](
        scene.cache,
        {
            "owner_id": OWNER,
            "project_token": stored.project_token,
            "declaration_id": "declare-ca03-declared-edit",
            "seq": int(stored.last_declaration_seq) + 1,
            "revision": int(stored.head_revision),
            "fingerprint": post,
            "action_state": declared_state,
        },
    )
    assert status == 200, answer
    assert answer["ok"] is True and answer["changed"] is True
    assert answer["revision"] == stored.head_revision + 1
    assert answer["action_state"] == "stale"
    after = the_record(scene)
    assert after.entries == () and after.coverage == (), (
        "the declaration kept the entries and coverage authored for the previous inputs"
    )

    # The next Prepare must spend its one request: the pre-edit review is not current content.
    calls_before = len(transport.calls)
    prepared = prepare(
        scene,
        transport,
        revision=answer["revision"],
        fingerprint=post,
        nonce=NONCE + "-post-declaration",
        brief=edited_brief,
    )
    assert len(transport.calls) - calls_before == 1, (
        "the post-edit Prepare reused the pre-edit review for zero provider calls"
    )
    assert scene.state(prepared)["enhancement_status"] == "ready"
    assert edited_brief.encode("utf-8") in transport.calls[-1]["body"], (
        "the re-resolution was not requested against the declared authored inputs"
    )
    republished = the_record(scene)
    assert republished.fingerprint == post
    assert [entry.clip_id for entry in republished.entries] == ["clip_1", "clip_2"]

    # ...and the review written for the previous inputs is stale: zero calls, no write, no
    # render (R1-B4's gate, reached through this route).
    transport_before = len(transport.calls)
    head_bytes = record_bytes(scene)
    renderer = Fl2vaRenderSpy()
    monkeypatch.setitem(flow.NS, "_render_fl2va_enhanced", renderer)
    stale_result = scene.call(
        mode="review_first",
        generation_mode="fl2va",
        brief=edited_brief,
        transport=transport,
        approval=old_token,
    )
    state = scene.state(stale_result)
    assert state["enhancement_status"] == "stale"
    assert renderer.calls == [], "an approval of the pre-edit review rendered"
    assert len(transport.calls) == transport_before, "a stale approval spent a provider call"
    assert record_bytes(scene) == head_bytes


def test_the_project_token_gates_the_route_and_never_authorizes_a_render(tmp_path):
    clips = fx.fl2va_clips()
    scene = flow.fl2va_scene(tmp_path, clips)
    transport = flow.Fl2vaTransport()
    prepare(scene, transport, revision=0, fingerprint=flow.fl2va_fingerprint(clips))
    stored = the_record(scene)
    token = stored.project_token

    # The token is not one of the digests that admit a render.
    assert token not in flow.NS["_fl2va_admission_values"](stored)
    assert token != pe.fl2va_approval_token(stored)
    # ...and submitting it as an approval is refused as a malformed carrier: it can never
    # stand in for a reviewed approval.
    with pytest.raises(pe.ConfigurationError) as info:
        scene.call(
            mode="review_first",
            generation_mode="fl2va",
            transport=transport,
            approval=token,
            env=flow.RaisingEnv(),
        )
    assert info.value.category == "carrier"
    assert scene.renderer.calls == []
    assert len(transport.calls) == 1, "the refusal spent no provider call"


# --------------------------------------------------------------------------------------
# 8. the interrupted Full Batch settlement (the Resume producer)
# --------------------------------------------------------------------------------------
# The gap this section closes: nothing persisted an interrupted action state after an
# interrupted Full Batch, so the readback could only ever report ``ready``/``applied`` and
# the Resume control could never appear from a real interruption (a browser checkpoint flag
# is not the admitted snapshot, and the snapshot is written before the first sample yet no
# closed state said "interrupted").  The oracles drive the real ``_extend_enhanced`` path
# through the stand-in host: the real admission, the real renderer, the real record store and
# the real readback.  The provider boundary is the synthetic transport; every fixture is
# synthetic and no byte leaves the run's temporary root.
def host_roster():
    """The canonical two-clip FL2VA roster (Fixed + movable guide rows on both clips)."""
    return fx.fl2va_clips("both")


def host_fingerprint(host, clips, *, mode="review_first"):
    """The authored-input fingerprint the execution path recomputes, from the host's values."""
    facts = host.enhancement["_enhancement_fl2va_facts"](
        clips=clips,
        assignments=[],
        refs=(),
        ref_videos=(),
        ref_video_audios=(),
        local_picture_slots=(),
        standalone_audio_plan=None,
    )
    authored = host.enhancement["_enhancement_fl2va_authored_inputs"](
        mode=mode,
        brief=host.brief,
        system_prompt=host.system_prompt,
        model=host.model,
        clips=clips,
        facts=facts,
    )
    return pe.fl2va_input_fingerprint(**authored)


def host_carrier(host, clips, *, kind="prepare", nonce, revision=0):
    """One typed FL2VA submission carrier (the head revision and the authored fingerprint)."""
    return json.dumps(
        {
            "kind": str(kind),
            "scope": "all",
            "nonce": str(nonce),
            "revision": int(revision),
            "fingerprint": host_fingerprint(host, clips),
        },
        separators=(",", ":"),
        sort_keys=True,
    )


def resume_carrier(host, record):
    """One explicit Resume carrier: the persisted snapshot identity, revision and fingerprint."""
    return json.dumps(
        {
            "kind": "resume",
            "snapshot": pe.resume_id(record),
            "revision": int(record.head_revision),
            "fingerprint": host_fingerprint(host, host.clips),
        },
        separators=(",", ":"),
        sort_keys=True,
    )


def interrupted_host(tmp_path, *, script):
    """A stand-in host whose real ``_extend_fl2va`` runs the enhanced handoff.

    ``script`` answers each poll of the Full Batch interrupt control in order (an empty
    script is the never-interrupted run).
    """
    transport = flow.Fl2vaTransport()
    host = host_standin.standin_host(tmp_path, clips=host_roster(), transport=transport)
    # The adapter reaches the renderer through the instance, exactly as the node class does.
    host.instance._extend_fl2va = (
        lambda **kwargs: host.fl2va_renderer(host.instance, **kwargs)
    )
    pending = list(script)

    def interrupt_requested(*args, **kwargs):
        return bool(pending.pop(0)) if pending else False

    host.fl2va_namespace["full_batch_interrupt_requested"] = interrupt_requested
    return host, transport


def count_interrupted_writes(monkeypatch):
    """Count the record writes that *transition* the head into ``interrupted``.

    A write that merely carries an already-interrupted state (a mirror refresh, say) is not
    a new interrupted settlement, so the count answers "how many times did this state get
    written", not "how many record writes happened at all".
    """
    writes = []
    original = pe.write_fl2va_record

    def counting(cache_root, owner_id, record):
        previous = pe.read_fl2va_record(cache_root, owner_id)
        if str(record.action_state) == "interrupted" and (
            previous is None or str(previous.action_state) != "interrupted"
        ):
            writes.append(record)
        return original(cache_root, owner_id, record)

    monkeypatch.setattr(pe, "write_fl2va_record", counting)
    return writes


def publish_review(host, transport):
    """One real Prepare on the enhanced path: the admitted review an approval renders."""
    outcome = host.run(
        action="prepare",
        approval=host_carrier(host, host.clips, nonce="ca03-interrupt-prepare"),
        generation_mode="fl2va",
        clips=host.clips,
        transport=transport,
    )
    record = pe.read_fl2va_record(host.cache_root, host.owner)
    assert outcome.kind == "blocked", outcome.error
    assert outcome.state.get("plan_state") == "ready", outcome.state
    assert record is not None and record.entries, "the Prepare published no review"
    return record


def approve(host, transport, record):
    """One admitted approval: the renderer runs the approved bundle."""
    return host.run(
        approval=fx.approval_carrier(pe.fl2va_approval_token(record)),
        generation_mode="fl2va",
        clips=host.clips,
        transport=transport,
    )


def resume(host, transport, record):
    """One explicit Resume against the persisted snapshot."""
    return host.run(
        approval=resume_carrier(host, record),
        generation_mode="fl2va",
        clips=host.clips,
        transport=transport,
    )


def test_an_interrupted_full_batch_persists_the_interrupted_readback(tmp_path, monkeypatch):
    host, transport = interrupted_host(tmp_path, script=[True])
    try:
        writes = count_interrupted_writes(monkeypatch)
        published = publish_review(host, transport)
        head = (
            int(published.head_revision),
            str(published.record_identity),
            int(published.approval_generation),
        )
        outcome = approve(host, transport, published)

        assert len(host.sampler.calls) == 1, "the interrupt did not stop the batch"
        assert outcome.state.get("checkpoint_interrupted") is True

        # The persisted action state, under the one owner-scoped head transaction.
        record = pe.read_fl2va_record(host.cache_root, host.owner)
        assert record is not None
        assert record.action_state == "interrupted", (
            "an interrupted Full Batch persisted no interrupted action state, so the "
            "readback can only report ready/applied and Resume can never appear"
        )
        assert (
            int(record.head_revision),
            str(record.record_identity),
            int(record.approval_generation),
        ) == head, "the interrupted settlement advanced the head or minted an identity"
        assert record.project_token == published.project_token
        assert record.entries == published.entries
        snapshot = pe.resume_id(record)
        assert snapshot, "the interrupted readback carries no recoverable snapshot"
        assert len(writes) == 1, "the interrupted state was written more than once"

        # The readback the client loads from reports the closed interrupted plan state and
        # the same snapshot identity, which is what enables the Resume control.
        namespace = route_namespace()
        status, readback = namespace["_fl2va_state_readback"](
            host.cache_root, host.owner, record.project_token
        )
        assert status == 200 and readback["bound"] is True, readback
        assert readback["action_state"] == "interrupted"
        assert readback["plan_state"] == "interrupted"
        assert readback["snapshot_id"] == snapshot

        # ...and the execution payload the run settles on carries the same members, so a
        # client that never re-reads can still offer Resume from this execution.
        assert outcome.state.get("plan_state") == "interrupted"
        assert outcome.state.get("snapshot_id") == snapshot
        assert outcome.state.get("resume_available") is True
    finally:
        host.close()


def test_a_completed_full_batch_does_not_persist_an_interrupted_state(tmp_path, monkeypatch):
    host, transport = interrupted_host(tmp_path, script=[])
    try:
        writes = count_interrupted_writes(monkeypatch)
        published = publish_review(host, transport)
        outcome = approve(host, transport, published)

        assert len(host.sampler.calls) == 2, "the completed batch skipped a clip"
        assert outcome.state.get("checkpoint_interrupted") is False
        record = pe.read_fl2va_record(host.cache_root, host.owner)
        assert record is not None and record.action_state == "ready", (
            "a completed render changed the persisted action state"
        )
        assert writes == [], "a completed render settled an interrupted state"
        # A completed render is the applied arm of the ready -> generating -> applied cycle.
        assert outcome.state.get("plan_state") == "applied", outcome.state
        namespace = route_namespace()
        status, readback = namespace["_fl2va_state_readback"](
            host.cache_root, host.owner, record.project_token
        )
        assert status == 200, readback
        assert readback["plan_state"] != "interrupted"
    finally:
        host.close()


def test_a_refused_action_still_settles_nothing(tmp_path, monkeypatch):
    host, transport = interrupted_host(tmp_path, script=[])
    try:
        writes = count_interrupted_writes(monkeypatch)
        published = publish_review(host, transport)
        before = pe.fl2va_record_path(host.cache_root, host.owner).read_bytes()

        # A deliberate regeneration the provider refuses: no publication, no render, and
        # therefore no interrupted settlement (the refusal is not an interrupt).
        refusing = ScriptedTransport(lambda body: refusal_body(body, reason="safety"))
        outcome = host.run(
            approval=host_carrier(
                host,
                host.clips,
                kind="regenerate",
                nonce="ca03-interrupt-refused",
                revision=published.head_revision,
            ),
            generation_mode="fl2va",
            clips=host.clips,
            transport=refusing,
        )
        assert outcome.state.get("plan_state") == "refused", outcome.state
        assert outcome.state.get("enhancement_status") == "refused"
        assert len(refusing.calls) == 1, "the one deliberate provider call was not spent"
        assert host.sampler.calls == [], "a refusal reached the renderer"
        assert pe.fl2va_record_path(host.cache_root, host.owner).read_bytes() == before
        assert writes == [], "a refusal settled an interrupted state"
    finally:
        host.close()


def test_a_repeated_interrupt_does_not_multiply_the_write(tmp_path, monkeypatch):
    host, transport = interrupted_host(tmp_path, script=[True, True])
    try:
        writes = count_interrupted_writes(monkeypatch)
        published = publish_review(host, transport)
        first = approve(host, transport, published)
        assert first.state.get("plan_state") == "interrupted"

        interrupted = pe.read_fl2va_record(host.cache_root, host.owner)
        snapshot = pe.resume_id(interrupted)
        assert snapshot
        assert len(writes) == 1, "the first interrupt wrote the state more than once"
        head = (
            int(interrupted.head_revision),
            str(interrupted.record_identity),
            int(interrupted.approval_generation),
        )

        # One explicit Resume: admitted from the persisted snapshot, then interrupted again.
        # An interrupted resume is not a successful one, so it neither writes a second
        # interrupted state nor clears the snapshot that makes the run recoverable.
        second = resume(host, transport, interrupted)
        assert second.state.get("checkpoint_interrupted") is True
        assert second.state.get("plan_state") == "interrupted"
        assert second.state.get("snapshot_id") == snapshot
        assert second.state.get("resume_available") is True

        after = pe.read_fl2va_record(host.cache_root, host.owner)
        assert (
            int(after.head_revision),
            str(after.record_identity),
            int(after.approval_generation),
        ) == head, "the repeated interrupt advanced the head or minted an identity"
        assert after.action_state == "interrupted"
        assert pe.resume_id(after) == snapshot, "an interrupted resume dropped its snapshot"
        assert len(writes) == 1, "a repeated interrupt multiplied the interrupted write"
    finally:
        host.close()
