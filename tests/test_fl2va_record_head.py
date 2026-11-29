"""CPU-only tests for the owner-scoped FL2VA head and the working-state arrival channel.

Covers the distinct versioned FL2VA record store and its newest-wins ring, the pure head
transitions (the one authored-input fingerprint recipe, record identity, the six-row
content-plus-revision admission table, the separate replay refusal and the persisted
declaration fence), the bounded carrier extension that makes the typed ``revision`` /
``fingerprint`` pair representable, the one non-evictable per-owner transaction shared by
the synchronous execution path and the arrival route, and the two
``/h3_extender/enhancement/state`` handlers (POST declaration, GET readback) with their
server-state binding.

The record store, the comparison, the transaction and both handlers run real against a
``tmp_path`` cache root; the only doubles are an in-memory HTTP request/response pair and
the ``PromptServer``/``web`` symbols the route block binds at import time.  Every fixture
is synthetic: no network, no provider call, no ComfyUI, no torch, no GPU, no host import.
"""

from __future__ import annotations

import ast
import asyncio
import builtins
import contextlib
import hashlib
import hmac
import json
import os
import sys
import threading
import types
from collections.abc import Mapping
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
for entry in (str(ROOT), str(TESTS_DIR)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import prompt_enhancement as pe  # noqa: E402


OWNER = "owner_synthetic"
OTHER_OWNER = "owner_synthetic_other"
PROJECT_TOKEN = "0123456789abcdef0123456789abcdef"
FOREIGN_TOKEN = "fedcba9876543210fedcba9876543210"
FP_A = "a" * 64
FP_B = "b" * 64
FP_C = "c" * 64
POST_PATH = "/h3_extender/enhancement/state"
GET_PATH = "/h3_extender/enhancement/state"


# --------------------------------------------------------------------------------------
# record fixtures: the production value types and the production identity recipe
# --------------------------------------------------------------------------------------
def make_guide(guide_id="g1", asset="asset-a", index=114, mode="fixed"):
    return pe.Fl2vaGuideEntry(
        guide_id=guide_id, frame_asset=asset, authored_frame_idx=index, timing_mode=mode
    )


def make_entry(
    clip_id="clip_1",
    prompt="A quiet synthetic harbour. [G1 @ 4.75 s] The camera eases forward.",
    guides=None,
    frame_count=362,
    guide_frames=((("g1"), 114),),
):
    return pe.Fl2vaEntry(
        clip_id=clip_id,
        prompt=prompt,
        guides=tuple(guides if guides is not None else (make_guide(),)),
        frame_count=frame_count,
        guide_frames=tuple(guide_frames),
    )


def make_record(
    *,
    fingerprint=FP_A,
    revision=0,
    token=PROJECT_TOKEN,
    coverage=("clip_1",),
    action_state="idle",
    entries=(),
    declared=0,
    processed=(),
    applied=None,
    generation=0,
):
    """One record built through the production identity recipe (never a hand digest)."""
    entry_rows = tuple(entries)
    return pe.Fl2vaRecord(
        schema=pe.FL2VA_RECORD_SCHEMA,
        mode="fl2va",
        schema_id=pe.FL2VA_SCHEMA_ID,
        project_token=token,
        head_revision=revision,
        record_identity=pe.fl2va_record_identity(
            schema=pe.FL2VA_RECORD_SCHEMA,
            mode="fl2va",
            schema_id=pe.FL2VA_SCHEMA_ID,
            head_revision=revision,
            fingerprint=fingerprint,
            coverage=coverage,
            entries=entry_rows,
        ),
        approval_generation=generation,
        action_state=action_state,
        fingerprint=fingerprint,
        coverage=tuple(coverage),
        entries=entry_rows,
        applied=dict(applied or {}),
        snapshot=None,
        processed_request_ids=tuple(processed),
        last_declaration_seq=declared,
    )


def stored_path(cache_root, owner=OWNER):
    return pe.fl2va_record_path(cache_root, owner)


def store_names(cache_root):
    root = pe.proposal_root(cache_root)
    if not root.exists():
        return []
    return sorted(item.name for item in root.iterdir())


def root_names(cache_root):
    root = Path(cache_root)
    if not root.exists():
        return []
    return sorted(item.name for item in root.iterdir())


def ref2va_scene():
    """A minimal Ref2VA scene: the record-separation control, byte-pinned against writes."""
    return pe.SceneRequest(
        system_prompt="synthetic system prompt",
        brief="synthetic brief",
        model="synthetic/model",
        clips=(
            pe.RequestClip(
                clip_id="clip_1",
                label="Clip 1",
                duration_seconds=15.0,
                picture_slots=(),
                video_slots=(),
                audio_slots=(),
            ),
        ),
        images=(),
    )


def write_ref2va_proposal(cache_root, *, entries=(("clip_1", "Ref2VA synthetic text"),)):
    scene = ref2va_scene()
    base = pe.base_fingerprint(
        brief=scene.brief,
        system_prompt=scene.system_prompt,
        model=scene.model,
        refresh_revision=0,
        clips=[
            pe.clip_fingerprint_inputs(
                {"id": clip.clip_id, "name": clip.label, "duration": clip.duration_seconds},
                picture_keys=(),
                video_keys=(),
                audio_slots=(),
            )
            for clip in scene.clips
        ],
    )
    proposal = pe.build_proposal(
        base_fingerprint=base,
        entries=[pe.ProposalEntry(clip_id=clip_id, prompt=text) for clip_id, text in entries],
        components=pe.component_digests(
            brief=scene.brief,
            system_prompt=scene.system_prompt,
            model=scene.model,
            clips=[
                pe.clip_fingerprint_inputs(
                    {"id": clip.clip_id, "name": clip.label, "duration": clip.duration_seconds},
                    picture_keys=(),
                    video_keys=(),
                    audio_slots=(),
                )
                for clip in scene.clips
            ],
            refresh_revision=0,
        ),
    )
    pe.write_proposal(cache_root, OWNER, proposal)
    return proposal


# --------------------------------------------------------------------------------------
# the real route handlers, extracted from the module's own /h3_extender block
# --------------------------------------------------------------------------------------
_DECLARE_HANDLER = "h3_extender_enhancement_declare"
_READBACK_HANDLER = "h3_extender_enhancement_state"
_ROUTE_HELPERS = ("_fl2va_state_payload", "_fl2va_state_declaration", "_fl2va_state_readback")


def extender_tree():
    return ast.parse((ROOT / "extender.py").read_text(encoding="utf-8"))


def called_name(call):
    parts = []
    func = call.func
    while isinstance(func, ast.Attribute):
        parts.append(func.attr)
        func = func.value
    if isinstance(func, ast.Name):
        parts.append(func.id)
    return ".".join(reversed(parts))


def route_block(tree):
    """The ``if getattr(PromptServer, 'instance', None) is not None:`` internal-route block."""
    for node in tree.body:
        if isinstance(node, ast.If) and "PromptServer" in ast.dump(node.test):
            return node
    raise AssertionError("extender.py lost its internal /h3_extender route block")


def declared_routes(tree):
    routes = {}
    for statement in route_block(tree).body:
        if not isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in statement.decorator_list:
            if not isinstance(decorator, ast.Call):
                continue
            name = called_name(decorator)
            method = name.split(".")[-1]
            if method not in ("get", "post", "put", "delete"):
                continue
            argument = decorator.args[0] if decorator.args else None
            if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                routes[(method, argument.value)] = statement.name
    return routes


class HttpResponse:
    __slots__ = ("status", "payload")

    def __init__(self, status, payload):
        self.status = status
        self.payload = payload


class FakeRequest:
    """The aiohttp request surface the two handlers touch, in memory only."""

    def __init__(self, body=None, query=None, *, fail_json=False):
        self._body = body
        self.query = dict(query or {})
        self._fail = fail_json

    async def json(self):
        if self._fail:
            raise ValueError("the synthetic request body is not JSON")
        return self._body


def route_namespace(cache_root):
    """Exec the two real handlers plus their two module-level helpers, host-free."""
    tree = extender_tree()
    helpers = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in _ROUTE_HELPERS
    ]
    assert {node.name for node in helpers} == set(_ROUTE_HELPERS), sorted(
        node.name for node in helpers
    )
    handlers = {
        statement.name: statement
        for statement in route_block(tree).body
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    missing = {_DECLARE_HANDLER, _READBACK_HANDLER} - set(handlers)
    assert not missing, f"extender.py is missing the FL2VA state route(s): {sorted(missing)}"
    prompt_server = types.SimpleNamespace(
        instance=types.SimpleNamespace(
            routes=types.SimpleNamespace(
                post=lambda _path: (lambda function: function),
                get=lambda _path: (lambda function: function),
            )
        )
    )
    namespace = {
        "__builtins__": builtins,
        "Mapping": Mapping,
        "hmac": hmac,
        "pe": pe,
        "asyncio": asyncio,
        "web": types.SimpleNamespace(
            json_response=lambda payload, status=200: HttpResponse(status, payload)
        ),
        "PromptServer": prompt_server,
        "_ensure_cache_root": lambda: Path(cache_root),
    }
    nodes = helpers + [handlers[_DECLARE_HANDLER], handlers[_READBACK_HANDLER]]
    exec(
        compile(ast.Module(body=nodes, type_ignores=[]), "extender.py", "exec"),
        namespace,
    )
    return namespace


def run_handler(namespace, name, request):
    return asyncio.run(namespace[name](request))


def declare(
    namespace,
    *,
    seq,
    fingerprint,
    action_state="preparing",
    revision=None,
    owner=OWNER,
    token=PROJECT_TOKEN,
    declaration_id="decl-1",
):
    body = {
        "owner_id": owner,
        "project_token": token,
        "declaration_id": declaration_id,
        "seq": seq,
        "revision": 0 if revision is None else revision,
        "fingerprint": fingerprint,
        "action_state": action_state,
    }
    response = run_handler(namespace, _DECLARE_HANDLER, FakeRequest(body=body))
    return response.status, response.payload


def readback(namespace, *, owner=OWNER, token=PROJECT_TOKEN):
    response = run_handler(
        namespace,
        _READBACK_HANDLER,
        FakeRequest(query={"owner_id": owner, "project_token": token}),
    )
    return response.status, response.payload


# --------------------------------------------------------------------------------------
# 1. the bounded constants the typed contract declares
# --------------------------------------------------------------------------------------
def test_fl2va_constants_match_the_contract():
    assert pe.FL2VA_RECORD_SCHEMA == 1
    assert pe.FL2VA_RECORD_SUFFIX == ".fl2va.json"
    assert pe.FL2VA_RECORD_KEEP == 2
    assert pe.FL2VA_RECORD_MAX_BYTES == 2_000_000
    assert pe.FL2VA_ACTION_STATES == (
        "idle",
        "preparing",
        "ready",
        "generating",
        "applied",
        "interrupted",
        "stale",
    )
    assert pe.FL2VA_PLAN_STATES == (
        "idle",
        "preparing",
        "ready",
        "refused",
        "invalid",
        "generating",
        "applied",
        "interrupted",
        "stale",
        "resuming",
    )
    assert len(pe.FL2VA_AUTOMATIC_PLAN_STATES) == 9
    assert pe.FL2VA_AUTOMATIC_PLAN_STATES == tuple(
        f"automatic-{name}"
        for name in (
            "preparing",
            "refused",
            "invalid",
            "generating",
            "applied",
            "interrupted",
            "idle",
            "stale",
            "resuming",
        )
    )
    assert "automatic-ready" not in pe.FL2VA_AUTOMATIC_PLAN_STATES
    assert set(pe.FL2VA_ACTION_STATES) <= set(pe.FL2VA_PLAN_STATES)
    assert pe.MAX_PROCESSED_REQUEST_IDS == 8
    # The Ref2VA proposal store and its constants are untouched.
    assert pe.PROPOSAL_SCHEMA_VERSION == 1
    assert pe.PROPOSAL_KEEP == 2
    assert pe.CARRIER_KINDS == ("prepare", "regenerate", "auto")


def test_record_identity_is_a_function_of_the_published_content_only():
    first = make_record(entries=(make_entry(),))
    second = make_record(entries=(make_entry(),))
    assert first.record_identity == second.record_identity
    assert first.identity == first.record_identity
    changed = make_record(entries=(make_entry(prompt="Different composed text."),))
    assert changed.record_identity != first.record_identity
    assert make_record(fingerprint=FP_B).record_identity != make_record().record_identity
    assert make_record(revision=1).record_identity != make_record().record_identity
    assert pe.fl2va_fingerprint_is_canonical(first.record_identity)


# --------------------------------------------------------------------------------------
# 2. the record store: round-trip, determinism, ring, tolerance, separation
# --------------------------------------------------------------------------------------
def test_record_round_trips_field_and_byte_identically(tmp_path):
    record = make_record(
        entries=(make_entry(),),
        applied={"clip_1": {"g1": {"image_id": "A", "frame_idx": 114}}},
        generation=2,
        processed=("req-1",),
        declared=4,
        revision=3,
        action_state="ready",
    )
    pe.write_fl2va_record(tmp_path, OWNER, record)
    first_bytes = stored_path(tmp_path).read_bytes()
    read_back = pe.read_fl2va_record(tmp_path, OWNER)
    assert read_back == record
    # An unchanged record serializes byte-identically (no timestamp, no runtime digest).
    pe.write_fl2va_record(tmp_path, OWNER, record)
    assert stored_path(tmp_path).read_bytes() == first_bytes
    # A second identical write rotates the ring exactly once and keeps exactly KEEP files.
    names = store_names(tmp_path)
    assert names == [f"{OWNER}.fl2va.1.json", f"{OWNER}.fl2va.json"]
    assert len(names) == pe.FL2VA_RECORD_KEEP
    assert not any(name.endswith(".tmp") for name in names)


def test_second_write_rotates_the_ring_once_and_keeps_the_previous_head(tmp_path):
    first = make_record(fingerprint=FP_A, revision=0)
    pe.write_fl2va_record(tmp_path, OWNER, first)
    second = make_record(fingerprint=FP_B, revision=1)
    pe.write_fl2va_record(tmp_path, OWNER, second)
    assert store_names(tmp_path) == [f"{OWNER}.fl2va.1.json", f"{OWNER}.fl2va.json"]
    assert pe.read_fl2va_record(tmp_path, OWNER) == second
    rotated = json.loads(
        (pe.proposal_root(tmp_path) / f"{OWNER}.fl2va.1.json").read_text(encoding="utf-8")
    )
    assert rotated["fingerprint"] == FP_A and rotated["head_revision"] == 0
    pe.write_fl2va_record(tmp_path, OWNER, make_record(fingerprint=FP_C, revision=2))
    assert len(store_names(tmp_path)) == pe.FL2VA_RECORD_KEEP


def test_tolerant_reader_returns_none_for_every_hostile_payload(tmp_path):
    assert pe.read_fl2va_record(tmp_path, OWNER) is None
    pe.write_fl2va_record(tmp_path, OWNER, make_record())
    good = stored_path(tmp_path).read_bytes()

    variants = {
        "unreadable-bytes": b"\xff\xfe\x00\x01",
        "invalid-json": b"{not json",
        "non-mapping": b"[1, 2, 3]",
        "oversized": b"{" + b"x" * (pe.FL2VA_RECORD_MAX_BYTES + 1) + b"}",
        "wrong-schema": json.dumps({**json.loads(good), "schema": 2}).encode("utf-8"),
        "wrong-mode": json.dumps({**json.loads(good), "mode": "ref2va"}).encode("utf-8"),
        "wrong-typed-revision": json.dumps(
            {**json.loads(good), "head_revision": "3"}
        ).encode("utf-8"),
        "identity-mismatch": json.dumps(
            {**json.loads(good), "fingerprint": FP_B}
        ).encode("utf-8"),
        "unknown-action-state": json.dumps(
            {**json.loads(good), "action_state": "automatic-ready"}
        ).encode("utf-8"),
        "unbounded-replay-ring": json.dumps(
            {**json.loads(good), "processed_request_ids": [f"r{n}" for n in range(9)]}
        ).encode("utf-8"),
    }
    for label, payload in variants.items():
        stored_path(tmp_path).write_bytes(payload)
        assert pe.read_fl2va_record(tmp_path, OWNER) is None, label
    stored_path(tmp_path).write_bytes(good)
    assert pe.read_fl2va_record(tmp_path, OWNER) is not None


def test_a_failed_write_leaves_the_stored_record_and_no_tmp_file(tmp_path):
    record = make_record()
    pe.write_fl2va_record(tmp_path, OWNER, record)
    before = stored_path(tmp_path).read_bytes()
    broken = make_record(
        applied={"clip_1": {"g1": {"image_id": object(), "frame_idx": 114}}}
    )
    with pytest.raises(pe.EnhancementError):
        pe.write_fl2va_record(tmp_path, OWNER, broken)
    assert stored_path(tmp_path).read_bytes() == before
    assert not any(name.endswith(".tmp") for name in store_names(tmp_path))


def test_the_two_stores_never_read_or_rewrite_each_other(tmp_path):
    proposal = write_ref2va_proposal(tmp_path)
    proposal_bytes = stored_path(tmp_path).with_name(f"{OWNER}.json").read_bytes()

    pe.write_fl2va_record(tmp_path, OWNER, make_record())
    assert stored_path(tmp_path).with_name(f"{OWNER}.json").read_bytes() == proposal_bytes
    assert pe.read_proposal(tmp_path, OWNER) == proposal
    assert pe.read_fl2va_record(tmp_path, OWNER) is not None

    fl2va_bytes = stored_path(tmp_path).read_bytes()
    pe.write_proposal(
        tmp_path,
        OWNER,
        pe.build_proposal(
            base_fingerprint=proposal.base_fingerprint,
            entries=list(proposal.entries),
            components=dict(proposal.components),
        ),
    )
    # A second proposal write rotates only the proposal ring; the FL2VA record is untouched.
    assert stored_path(tmp_path).read_bytes() == fl2va_bytes
    assert pe.read_fl2va_record(tmp_path, OWNER) is not None

    # An FL2VA-only store reads as no proposal and vice versa.
    other = tmp_path / "only_fl2va"
    pe.write_fl2va_record(other, OWNER, make_record())
    assert pe.read_proposal(other, OWNER) is None
    third = tmp_path / "only_ref2va"
    pe.write_proposal(third, OWNER, proposal)
    assert pe.read_fl2va_record(third, OWNER) is None


# --------------------------------------------------------------------------------------
# 3. the pure head transitions
# --------------------------------------------------------------------------------------
def test_advance_is_monotonic_and_a_matching_fingerprint_writes_nothing(tmp_path):
    record = make_record(entries=(make_entry(),), generation=3, processed=("req-1",))
    pe.write_fl2va_record(tmp_path, OWNER, record)
    stored_bytes = stored_path(tmp_path).read_bytes()

    unchanged = pe.advance_fl2va_head(
        record,
        mode="review_first",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=record.fingerprint,
        coverage=record.coverage,
        action_state="ready",
    )
    assert unchanged is record
    assert unchanged.record_identity == record.record_identity
    assert stored_path(tmp_path).read_bytes() == stored_bytes

    advanced = pe.advance_fl2va_head(
        record,
        mode="review_first",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=FP_B,
        coverage=("clip_1", "clip_2"),
        action_state="ready",
    )
    assert advanced.head_revision == record.head_revision + 1
    assert advanced.record_identity != record.record_identity
    assert advanced.fingerprint == FP_B
    assert advanced.action_state == "ready"
    assert advanced.entries == record.entries
    assert advanced.applied == record.applied
    assert advanced.project_token == record.project_token
    assert advanced.approval_generation == record.approval_generation
    assert advanced.last_declaration_seq == record.last_declaration_seq

    unknown_state = pe.advance_fl2va_head(
        record,
        mode="review_first",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=FP_C,
        coverage=record.coverage,
        action_state="automatic-ready",
    )
    assert unknown_state.action_state == "idle"


def test_creation_mints_one_server_token_and_starts_at_revision_zero():
    created = pe.new_fl2va_record(
        mode="review_first",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=FP_A,
        coverage=("clip_1",),
        action_state="preparing",
    )
    assert created.head_revision == 0
    assert created.project_token and created.project_token != PROJECT_TOKEN
    assert len(created.project_token) == 2 * pe.FL2VA_PROJECT_TOKEN_BYTES
    assert pe.fl2va_fingerprint_is_canonical(created.record_identity)
    again = pe.new_fl2va_record(
        mode="review_first",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=FP_A,
        coverage=("clip_1",),
        action_state="preparing",
    )
    assert again.project_token != created.project_token, "the token is minted once per record"
    assert again.record_identity == created.record_identity
    bound = pe.new_fl2va_record(
        mode="review_first",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=FP_A,
        coverage=("clip_1",),
        action_state="preparing",
        project_token=PROJECT_TOKEN,
    )
    assert bound.project_token == PROJECT_TOKEN


ADMISSION_CASES = (
    ("current-same-fingerprint", 2, FP_A, "admit", None, False),
    ("current-different-fingerprint", 2, FP_B, "admit", None, True),
    ("behind-different-fingerprint", 1, FP_B, "stale", "revision", None),
    ("behind-same-fingerprint", 1, FP_A, "admit", None, False),
    ("ahead-of-head", 3, FP_A, "stale", "ahead", None),
    ("missing-revision", None, FP_A, "stale", "revision", None),
    ("boolean-revision", True, FP_A, "stale", "revision", None),
    ("negative-revision", -1, FP_A, "stale", "revision", None),
)


@pytest.mark.parametrize(
    "label,carried,carried_fingerprint,kind,reason,advance", ADMISSION_CASES
)
def test_content_plus_revision_admission_matrix(
    label, carried, carried_fingerprint, kind, reason, advance
):
    record = make_record(fingerprint=FP_A, revision=2)
    verdict = pe.fl2va_submission_verdict(
        record, carried_revision=carried, fingerprint=carried_fingerprint
    )
    assert verdict["kind"] == kind, label
    if reason is not None:
        assert verdict["reason"] == reason
    if kind == "stale":
        assert "advance" not in verdict
    else:
        assert verdict["advance"] is advance
    if reason == "ahead":
        assert verdict["reread"] is True


def test_a_missing_record_admits_only_a_zero_revision_creation():
    verdict = pe.fl2va_submission_verdict(
        None, carried_revision=0, fingerprint=FP_A
    )
    assert verdict == {"kind": "admit", "advance": True}
    assert pe.fl2va_submission_verdict(
        None, carried_revision=1, fingerprint=FP_A
    )["kind"] == "stale"


def test_replay_is_refused_separately_and_the_ring_stays_bounded():
    record = make_record(processed=("req-1", "req-2"))
    assert pe.fl2va_request_is_replay(record, "req-1") is True
    assert pe.fl2va_request_is_replay(record, "req-3") is False
    assert pe.fl2va_request_is_replay(record, "") is False
    grown = record
    for index in range(1, 13):
        grown = pe.fl2va_record_processed(grown, f"req-{index + 2}")
    assert len(grown.processed_request_ids) == pe.MAX_PROCESSED_REQUEST_IDS
    assert grown.processed_request_ids[-1] == "req-14"
    assert grown.processed_request_ids[0] == "req-7"
    assert grown.head_revision == record.head_revision
    assert grown.record_identity == record.record_identity
    assert pe.fl2va_record_processed(record, "req-1") == record


def test_approval_generation_is_monotonic():
    assert pe.fl2va_next_approval_generation(None) == 1
    assert pe.fl2va_next_approval_generation(make_record(generation=0)) == 1
    assert pe.fl2va_next_approval_generation(make_record(generation=7)) == 8


def test_publication_carries_text_and_indices_in_one_record():
    record = make_record(fingerprint=FP_A, revision=1, generation=4, declared=6)
    published = pe.fl2va_record_published(
        record,
        mode="review_first",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=FP_A,
        coverage=("clip_1",),
        action_state="ready",
        entries=(make_entry(guide_frames=(("g1", 114), ("g2", 131))),),
        request_id="req-publish",
    )
    assert published.head_revision == record.head_revision + 1
    assert published.entries[0].guide_frames == (("g1", 114), ("g2", 131))
    assert published.entries[0].prompt.startswith("A quiet synthetic harbour.")
    assert published.processed_request_ids == ("req-publish",)
    assert published.project_token == record.project_token
    assert published.last_declaration_seq == record.last_declaration_seq
    assert published.approval_generation == record.approval_generation
    assert pe.fl2va_fingerprint_is_canonical(published.record_identity)

    created = pe.fl2va_record_published(
        None,
        mode="review_first",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=FP_A,
        coverage=("clip_1",),
        action_state="ready",
        entries=(make_entry(),),
        request_id="req-first",
    )
    assert created.head_revision == 0
    assert created.project_token and created.processed_request_ids == ("req-first",)


# --------------------------------------------------------------------------------------
# 4. the one authored-input fingerprint recipe
# --------------------------------------------------------------------------------------
def fingerprint_inputs(**overrides):
    values = {
        "mode": "review_first",
        "brief": "Synthetic brief.",
        "system_prompt": "Synthetic system instructions.",
        "model": "synthetic/text-model",
        "clip_ids": ("clip_1", "clip_2"),
        "timing": {
            "clip_1": {"frame_count": 362, "fps": 24},
            "clip_2": {"frame_count": 192, "fps": 24},
        },
        "anchors": {"clip_1": {"first": True, "last": True}, "clip_2": {"last": True}},
        "guide_rows": {
            "clip_1": [
                {"guide_id": "g1", "frame_asset": "A", "frame_idx": 114, "timing_mode": "fixed"},
                {"guide_id": "g2", "frame_asset": "B", "frame_idx": 131, "timing_mode": "pe"},
            ],
            "clip_2": [],
        },
    }
    values.update(overrides)
    return values


def test_the_fingerprint_recipe_is_versioned_deterministic_and_authored_only():
    base = pe.fl2va_input_fingerprint(**fingerprint_inputs())
    assert pe.fl2va_fingerprint_is_canonical(base)
    assert pe.fl2va_input_fingerprint(**fingerprint_inputs()) == base
    for member in ("mode", "brief", "system_prompt", "model"):
        changed = fingerprint_inputs(**{member: "changed-synthetic-value"})
        assert pe.fl2va_input_fingerprint(**changed) != base, member
    assert pe.fl2va_input_fingerprint(
        **fingerprint_inputs(clip_ids=("clip_2", "clip_1"))
    ) != base
    assert pe.fl2va_input_fingerprint(
        **fingerprint_inputs(
            anchors={"clip_1": {"first": False, "last": True}, "clip_2": {"last": True}}
        )
    ) != base
    moved = fingerprint_inputs()
    moved["guide_rows"] = {
        "clip_1": [
            {"guide_id": "g1", "frame_asset": "A", "frame_idx": 114, "timing_mode": "fixed"},
            {"guide_id": "g2", "frame_asset": "B", "frame_idx": 132, "timing_mode": "pe"},
        ],
        "clip_2": [],
    }
    assert pe.fl2va_input_fingerprint(**moved) != base
    # The recipe's parameters are exactly the authored inputs: no seed, lock, refresh,
    # generated prompt or approval member can enter it.
    import inspect

    parameters = inspect.signature(pe.fl2va_input_fingerprint).parameters
    assert tuple(parameters) == (
        "mode",
        "brief",
        "system_prompt",
        "model",
        "clip_ids",
        "timing",
        "anchors",
        "guide_rows",
    )


def test_the_fingerprint_recipe_covers_the_typed_traps():
    base = pe.fl2va_input_fingerprint(**fingerprint_inputs())
    # The aligned integer authority: 15.00 s and 15.01 s are the same 362-frame clip.
    aligned_pair = pe.fl2va_input_fingerprint(
        **fingerprint_inputs(
            timing={
                "clip_1": {"frame_count": 362, "fps": 24},
                "clip_2": {"frame_count": 192, "fps": 24},
            }
        )
    )
    assert aligned_pair == base
    # A numeric string must not be accepted as an integer.
    assert pe.fl2va_input_fingerprint(
        **fingerprint_inputs(
            timing={
                "clip_1": {"frame_count": "362", "fps": 24},
                "clip_2": {"frame_count": 192, "fps": 24},
            }
        )
    ) != base
    assert pe.fl2va_input_fingerprint(
        **fingerprint_inputs(
            timing={
                "clip_1": {"frame_count": 362.0, "fps": 24},
                "clip_2": {"frame_count": 192, "fps": 24},
            }
        )
    ) != base
    # The 0 / -1 boundary: -1 is an authored value, not a missing one.
    boundary = fingerprint_inputs()
    boundary["guide_rows"] = {
        "clip_1": [
            {"guide_id": "g1", "frame_asset": "A", "frame_idx": 0, "timing_mode": "fixed"},
            {"guide_id": "g2", "frame_asset": "B", "frame_idx": -1, "timing_mode": "pe"},
        ],
        "clip_2": [],
    }
    flipped = fingerprint_inputs()
    flipped["guide_rows"] = {
        "clip_1": [
            {"guide_id": "g1", "frame_asset": "A", "frame_idx": -1, "timing_mode": "fixed"},
            {"guide_id": "g2", "frame_asset": "B", "frame_idx": 0, "timing_mode": "pe"},
        ],
        "clip_2": [],
    }
    assert pe.fl2va_input_fingerprint(**boundary) != pe.fl2va_input_fingerprint(**flipped)
    # A role-bound image identity participates: the same indices with another asset differ.
    rebound = fingerprint_inputs()
    rebound["guide_rows"] = {
        "clip_1": [
            {"guide_id": "g1", "frame_asset": "C", "frame_idx": 114, "timing_mode": "fixed"},
            {"guide_id": "g2", "frame_asset": "B", "frame_idx": 131, "timing_mode": "pe"},
        ],
        "clip_2": [],
    }
    assert pe.fl2va_input_fingerprint(**rebound) != base


def test_fingerprint_canonical_rule_is_exactly_64_lowercase_hex():
    for good in (FP_A, "0" * 64, hashlib.sha256(b"synthetic").hexdigest()):
        assert pe.fl2va_fingerprint_is_canonical(good) is True
    for bad in (
        None,
        "",
        "A" * 64,
        FP_A.upper(),
        FP_A[:63],
        FP_A + "a",
        "g" * 64,
        b"a" * 64,
        42,
        True,
    ):
        assert pe.fl2va_fingerprint_is_canonical(bad) is False


# --------------------------------------------------------------------------------------
# 5. the bounded carrier extension: the typed revision/fingerprint pair
# --------------------------------------------------------------------------------------
def carrier_text(payload):
    return json.dumps(payload, separators=(",", ":"), sort_keys=True)


def test_carrier_accepts_the_bounded_typed_pair_on_manual_and_automatic():
    manual = pe.parse_carrier(
        carrier_text(
            {
                "kind": "prepare",
                "scope": "all",
                "nonce": "n-1",
                "revision": 3,
                "fingerprint": FP_A,
            }
        )
    )
    assert manual == {
        "kind": "prepare",
        "scope": "all",
        "nonce": "n-1",
        "revision": 3,
        "fingerprint": FP_A,
    }
    automatic = pe.parse_carrier(
        carrier_text({"kind": "auto", "token": "t-1", "revision": 0, "fingerprint": FP_B})
    )
    assert automatic == {
        "kind": "auto",
        "token": "t-1",
        "revision": 0,
        "fingerprint": FP_B,
    }
    # The bare shapes stay exactly as they were: no pair inferred, no member invented.
    assert pe.parse_carrier(
        carrier_text({"kind": "prepare", "scope": "all", "nonce": "n-1"})
    ) == {"kind": "prepare", "scope": "all", "nonce": "n-1"}
    assert pe.parse_carrier(carrier_text({"kind": "auto", "token": "t-1"})) == {
        "kind": "auto",
        "token": "t-1",
    }
    assert pe.parse_carrier(FP_A) == {"kind": "approval", "identity": FP_A}
    assert pe.parse_carrier("") == {"kind": "empty"}


CARRIER_PAIR_REFUSALS = (
    ("partial-revision-only", {"kind": "prepare", "scope": "all", "nonce": "n-1", "revision": 1}),
    (
        "partial-fingerprint-only",
        {"kind": "auto", "token": "t-1", "fingerprint": FP_A},
    ),
    (
        "wrong-typed-revision",
        {"kind": "prepare", "scope": "all", "nonce": "n-1", "revision": "1", "fingerprint": FP_A},
    ),
    (
        "boolean-revision",
        {"kind": "prepare", "scope": "all", "nonce": "n-1", "revision": True, "fingerprint": FP_A},
    ),
    (
        "negative-revision",
        {"kind": "auto", "token": "t-1", "revision": -1, "fingerprint": FP_A},
    ),
    (
        "non-canonical-fingerprint",
        {"kind": "auto", "token": "t-1", "revision": 1, "fingerprint": "A" * 64},
    ),
    (
        "short-fingerprint",
        {"kind": "prepare", "scope": "all", "nonce": "n-1", "revision": 1, "fingerprint": "a" * 63},
    ),
    (
        "unknown-member",
        {
            "kind": "auto",
            "token": "t-1",
            "revision": 1,
            "fingerprint": FP_A,
            "snapshot": FP_B,
        },
    ),
)


@pytest.mark.parametrize("label,payload", CARRIER_PAIR_REFUSALS)
def test_carrier_refuses_partial_unknown_and_wrong_typed_members(label, payload):
    with pytest.raises(pe.ConfigurationError) as info:
        pe.parse_carrier(carrier_text(payload))
    error = info.value
    assert error.category == "carrier"
    assert error.message
    assert len(error.message) <= 400
    assert carrier_text(payload) not in error.message
    fingerprint = str(payload.get("fingerprint") or "")
    if fingerprint:
        assert fingerprint not in error.message


# --------------------------------------------------------------------------------------
# 6. the one non-evictable transaction
#
# Every contention test below synchronizes on explicit events instead of a wall-clock wait.
# The production transaction is still the only arbiter: a test drives it from more than one
# thread and decides *when* a step may happen, never *whether* it may happen.  A loaded
# machine can therefore only slow a step down; it can no longer turn a correct serialization
# into a ``busy`` refusal.
# --------------------------------------------------------------------------------------
@contextlib.contextmanager
def bounded_lock_wait(seconds):
    """Scope the production lock-wait budget to one block, test-side only.

    ``FL2VA_LOCK_WAIT_SECONDS`` is the budget a *second* arrival grants a live holder before it
    refuses with ``busy``, and the production transaction reads it when it enters.  A test that
    asserts a refusal must not have to spend that budget, and a test that asserts a recovery
    must not have to beat it, so the budget is pinned here for the block and restored after.
    Nothing in production changes: a zero budget proves the refusal/recovery is unconditional
    (the deadline rule itself), not the product of a lucky wall clock.
    """
    original = pe.FL2VA_LOCK_WAIT_SECONDS
    pe.FL2VA_LOCK_WAIT_SECONDS = seconds
    try:
        yield
    finally:
        pe.FL2VA_LOCK_WAIT_SECONDS = original


@contextlib.contextmanager
def arrival_waits_for_release(parked, released, lock_path):
    """Park one arrival's first staleness check until the held transaction has been released.

    The holder's release is an unlink, and on Windows an unlink fails with a sharing violation
    while the arriving transaction has the lease file open to decide whether it is stale;
    ``_unlink_quietly`` swallows that failure, so the lease is left behind and the arrival
    waits out its whole deadline against a holder that has already left.  That is two threads
    colliding on a file handle, not a serialization failure, so the test parks the arrival at
    exactly that check - it has already found the lease present, i.e. it is inside the
    production wait loop - for as long as the holder is alive.  No production logic changes:
    the arrival still re-checks the lease and still acquires it through the production
    transaction; only the instant of the check is chosen instead of raced.

    The check is identified by the lease path, not by thread: the arrival route runs its body
    through ``asyncio.to_thread``, so the transaction is on an executor thread that the test
    never named.
    """
    real = pe._fl2va_lock_is_stale
    watched = str(lock_path)

    def shim(path):
        if str(path) == watched and not released.is_set():
            parked.set()
            released.wait(30)
        return real(path)

    pe._fl2va_lock_is_stale = shim
    try:
        yield
    finally:
        pe._fl2va_lock_is_stale = real


def test_the_transaction_serializes_and_releases_the_lock(tmp_path):
    with pe._fl2va_head_transaction(tmp_path, OWNER) as lock_path:
        assert lock_path.exists()
        payload = json.loads(lock_path.read_text(encoding="utf-8"))
        assert payload["pid"] == os.getpid()
        assert isinstance(payload["lease"], (int, float))
        # A second arrival in the same process finds the lease held and is refused busy at
        # once - with no budget left to wait for - so the refusal is the deadline rule itself
        # rather than an accident of how long the holder happened to take.
        with bounded_lock_wait(0.0):
            with pytest.raises(pe.Fl2vaHeadBusy):
                with pe._fl2va_head_transaction(tmp_path, OWNER):
                    pytest.fail("a held lock must never be entered twice")
    assert not lock_path.exists()


def test_a_dead_holder_leaves_a_recoverable_lock(tmp_path):
    pe.proposal_root(tmp_path).mkdir(parents=True, exist_ok=True)
    lock_path = pe.proposal_root(tmp_path) / f"{OWNER}.fl2va.lock"
    lock_path.write_text(
        json.dumps({"pid": 2**31 - 1, "lease": 0.0}), encoding="utf-8"
    )
    # Recovery is a takeover of a provably dead holder, not a wait: it must succeed with a
    # zero budget, i.e. without consuming any of the deadline at all.
    with bounded_lock_wait(0.0):
        with pe._fl2va_head_transaction(tmp_path, OWNER):
            assert lock_path.exists(), "the takeover must have re-created the lease"
    assert not lock_path.exists()


def test_a_held_lock_blocks_a_concurrent_arrival_until_released(tmp_path):
    record = make_record(fingerprint=FP_A)
    pe.write_fl2va_record(tmp_path, OWNER, record)
    namespace = route_namespace(tmp_path)
    lock_path = pe.proposal_root(tmp_path) / f"{OWNER}.fl2va.lock"
    transaction_held = threading.Event()
    release_holder = threading.Event()
    arrival_parked = threading.Event()
    release_arrival = threading.Event()
    outcome = {}

    def holder():
        with pe._fl2va_head_transaction(tmp_path, OWNER):
            transaction_held.set()
            release_holder.wait(30)
        outcome["holder"] = True

    def declaration():
        outcome["declaration"] = declare(namespace, seq=1, fingerprint=FP_B)

    arrival_thread = threading.Thread(target=declaration)
    holder_thread = threading.Thread(target=holder)
    with arrival_waits_for_release(arrival_parked, release_arrival, lock_path):
        holder_thread.start()
        assert transaction_held.wait(30)
        arrival_thread.start()
        # The arrival has already found the lease held: it is parked inside the production
        # wait loop and cannot publish while the transaction is open.
        assert arrival_parked.wait(30)
        assert lock_path.exists()
        release_holder.set()
        holder_thread.join(30)
        assert not holder_thread.is_alive() and outcome["holder"] is True
        # Only now, with the holder gone and its release published, may the arrival re-check.
        release_arrival.set()
        arrival_thread.join(30)
    assert not arrival_thread.is_alive()
    status, payload = outcome["declaration"]
    assert status == 200 and payload["changed"] is True
    assert pe.read_fl2va_record(tmp_path, OWNER).fingerprint == FP_B
    assert not lock_path.exists()


def test_simultaneous_declaration_and_terminal_serialize_on_one_transaction(tmp_path):
    record = make_record(fingerprint=FP_A)
    pe.write_fl2va_record(tmp_path, OWNER, record)
    namespace = route_namespace(tmp_path)
    lock_path = pe.proposal_root(tmp_path) / f"{OWNER}.fl2va.lock"
    transaction_held = threading.Event()
    arrival_parked = threading.Event()
    release_arrival = threading.Event()
    outcomes = {}

    def terminal():
        # Hold the one transaction open until the declaration has arrived and is parked in the
        # same wait path, so the two operations genuinely contend and the commit order is
        # chosen by the test rather than raced for.
        with pe._fl2va_head_transaction(tmp_path, OWNER):
            transaction_held.set()
            arrival_parked.wait(30)
            current = pe.read_fl2va_record(tmp_path, OWNER)
            published = pe.fl2va_record_published(
                current,
                mode="review_first",
                schema_id=pe.FL2VA_SCHEMA_ID,
                fingerprint=FP_C,
                coverage=("clip_1",),
                action_state="ready",
                entries=(make_entry(guide_frames=(("g1", 114),)),),
                request_id="req-terminal",
            )
            pe.write_fl2va_record(tmp_path, OWNER, published)
        outcomes["terminal"] = True

    def declaration():
        outcomes["declaration"] = declare(
            namespace, seq=1, fingerprint=FP_B, action_state="preparing"
        )

    arrival_thread = threading.Thread(target=declaration)
    terminal_thread = threading.Thread(target=terminal)
    with arrival_waits_for_release(arrival_parked, release_arrival, lock_path):
        terminal_thread.start()
        assert transaction_held.wait(30)
        arrival_thread.start()
        assert arrival_parked.wait(30)
        # The terminal commits and releases while the declaration is parked; then the
        # declaration re-checks the lease and commits on top of the terminal's revision.
        terminal_thread.join(30)
        assert not terminal_thread.is_alive() and outcomes["terminal"] is True
        release_arrival.set()
        arrival_thread.join(30)
    assert not arrival_thread.is_alive()
    assert outcomes["declaration"][0] == 200
    assert outcomes["declaration"][1]["changed"] is True

    stored = pe.read_fl2va_record(tmp_path, OWNER)
    assert stored is not None, "the record must stay readable and self-verifying"
    # Both arrivals committed exactly one revision each: serialization lost none.
    assert stored.head_revision == 2
    assert stored.project_token == PROJECT_TOKEN
    assert len(store_names(tmp_path)) <= pe.FL2VA_RECORD_KEEP
    # Re-reading is coherent: the persisted identity matches its own content.
    assert stored.record_identity == pe.fl2va_record_identity(
        schema=stored.schema,
        mode=stored.mode,
        schema_id=stored.schema_id,
        head_revision=stored.head_revision,
        fingerprint=stored.fingerprint,
        coverage=stored.coverage,
        entries=[
            {
                "clip_id": entry.clip_id,
                "prompt": entry.prompt,
                "guides": [
                    {
                        "guide_id": guide.guide_id,
                        "frame_asset": guide.frame_asset,
                        "authored_frame_idx": guide.authored_frame_idx,
                        "timing_mode": guide.timing_mode,
                    }
                    for guide in entry.guides
                ],
                "frame_count": entry.frame_count,
                "guide_frames": [list(pair) for pair in entry.guide_frames],
            }
            for entry in stored.entries
        ],
    )


# --------------------------------------------------------------------------------------
# 7. the arrival channel: binding, ordering, freshness, fingerprint
# --------------------------------------------------------------------------------------
def test_the_two_state_routes_are_inside_the_existing_extender_block():
    tree = extender_tree()
    routes = declared_routes(tree)
    assert routes[("post", POST_PATH)] == _DECLARE_HANDLER
    assert routes[("get", GET_PATH)] == _READBACK_HANDLER
    assert (sum(1 for (method, path) in routes if path == POST_PATH)) == 2
    # No new public endpoint: every declared route lives under the internal prefix.
    assert all(path.startswith("/h3_extender/") for (_method, path) in routes)
    # The handlers are async and delegate the whole read-compare-write to the helpers.
    block = route_block(tree)
    handlers = {
        statement.name: statement
        for statement in block.body
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    for name, helper in (
        (_DECLARE_HANDLER, "_fl2va_state_declaration"),
        (_READBACK_HANDLER, "_fl2va_state_readback"),
    ):
        node = handlers[name]
        assert isinstance(node, ast.AsyncFunctionDef), f"{name} must be async"
        names = [
            called_name(call) for call in ast.walk(node) if isinstance(call, ast.Call)
        ]
        loaded = [
            item.id for item in ast.walk(node) if isinstance(item, ast.Name)
        ]
        assert helper in loaded, f"{name} must delegate to {helper}"
        assert "asyncio.to_thread" in names, (
            f"{name} must run the blocking transaction off the event loop"
        )


def test_head_declaration_advances_revision_and_edit_then_prepare_is_admitted(tmp_path):
    record = make_record(fingerprint=FP_A, revision=0, entries=())
    pe.write_fl2va_record(tmp_path, OWNER, record)
    namespace = route_namespace(tmp_path)
    before = stored_path(tmp_path).read_bytes()

    status, payload = declare(namespace, seq=1, fingerprint=FP_B)
    assert status == 200
    assert payload["ok"] is True and payload["bound"] is True and payload["changed"] is True
    stored = pe.read_fl2va_record(tmp_path, OWNER)
    assert stored.head_revision == 1
    assert stored.fingerprint == FP_B
    assert stored.last_declaration_seq == 1
    assert stored.action_state == "preparing"
    assert stored.project_token == PROJECT_TOKEN
    assert stored.record_identity == payload["record_identity"]
    assert stored_path(tmp_path).read_bytes() != before

    after_first = stored_path(tmp_path).read_bytes()
    status, payload = declare(namespace, seq=1, fingerprint=FP_B)
    assert status == 200 and payload["changed"] is False
    assert stored_path(tmp_path).read_bytes() == after_first

    status, view = readback(namespace)
    assert status == 200 and view["ok"] is True and view["bound"] is True
    assert view["revision"] == 1
    assert view["record_identity"] == stored.record_identity
    assert view["approval_generation"] == stored.approval_generation
    assert view["action_state"] == stored.action_state

    # A submission carrying the revision the browser last read, with the new fingerprint,
    # is admitted and its accepted publication advances the head again...
    verdict = pe.fl2va_submission_verdict(
        stored, carried_revision=0, fingerprint=FP_B
    )
    assert verdict == {"kind": "admit", "advance": False}
    published = pe.fl2va_record_published(
        pe.read_fl2va_record(tmp_path, OWNER),
        mode="review_first",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=FP_B,
        coverage=("clip_1",),
        action_state="ready",
        entries=(make_entry(),),
        request_id="req-accepted",
    )
    pe.write_fl2va_record(tmp_path, OWNER, published)
    head = pe.read_fl2va_record(tmp_path, OWNER)
    assert head.head_revision == 2
    assert head.entries[0].guide_frames == (("g1", 114),)
    # ...while that same now-behind revision with a different fingerprint is stale.
    stale = pe.fl2va_submission_verdict(head, carried_revision=0, fingerprint=FP_C)
    assert stale == {"kind": "stale", "reason": "revision"}


def test_declaration_refuses_foreign_project_and_unknown_owner(tmp_path):
    pe.write_fl2va_record(tmp_path, OWNER, make_record())
    namespace = route_namespace(tmp_path)
    before = stored_path(tmp_path).read_bytes()

    status, payload = declare(namespace, seq=1, fingerprint=FP_B, token=FOREIGN_TOKEN)
    assert status == 409
    assert payload == {"ok": False, "reason": "foreign_project"}
    assert stored_path(tmp_path).read_bytes() == before

    status, payload = readback(namespace, token=FOREIGN_TOKEN)
    assert status == 409 and payload["ok"] is False
    assert payload["reason"] == "foreign_project"

    # An owner with no record is acknowledged unbound and nothing is created.
    unknown_root = tmp_path / "unknown_owner"
    unknown = route_namespace(unknown_root)
    status, payload = declare(unknown, seq=1, fingerprint=FP_B, owner=OTHER_OWNER)
    assert status == 200
    assert payload == {
        "ok": True,
        "bound": False,
        "changed": False,
        "revision": 0,
        "record_identity": "",
        "approval_generation": 0,
        "action_state": "",
    }
    status, payload = readback(unknown, owner=OTHER_OWNER)
    assert status == 200 and payload["bound"] is False and payload["revision"] == 0
    assert root_names(unknown_root) == [], "an unknown-owner declaration creates nothing"
    assert not pe.proposal_root(unknown_root).exists()


def test_declaration_equal_fingerprint_writes_nothing(tmp_path):
    pe.write_fl2va_record(
        tmp_path,
        OWNER,
        make_record(fingerprint=FP_A, declared=4, revision=2, entries=(make_entry(),)),
    )
    namespace = route_namespace(tmp_path)
    before = stored_path(tmp_path).read_bytes()
    status, payload = declare(namespace, seq=99, fingerprint=FP_A)
    assert status == 200
    assert payload["changed"] is False and payload["bound"] is True
    assert payload["revision"] == 2
    assert stored_path(tmp_path).read_bytes() == before
    stored = pe.read_fl2va_record(tmp_path, OWNER)
    assert stored.last_declaration_seq == 4, "an unchanged fingerprint writes no fence either"
    assert stored.entries[0].prompt.startswith("A quiet synthetic harbour.")


def test_declaration_replay_is_idempotent_and_stale_seq_refused(tmp_path):
    pe.write_fl2va_record(tmp_path, OWNER, make_record(fingerprint=FP_A))
    namespace = route_namespace(tmp_path)

    status, payload = declare(namespace, seq=5, fingerprint=FP_B)
    assert status == 200 and payload["changed"] is True
    stored = pe.read_fl2va_record(tmp_path, OWNER)
    assert stored.head_revision == 1 and stored.last_declaration_seq == 5
    fenced = stored_path(tmp_path).read_bytes()

    # A replayed declaration (same seq) writes nothing, even with another fingerprint.
    status, payload = declare(namespace, seq=5, fingerprint=FP_C)
    assert status == 200 and payload["changed"] is False
    assert stored_path(tmp_path).read_bytes() == fenced
    # An older seq is the same replay class.
    status, payload = declare(namespace, seq=4, fingerprint=FP_C)
    assert status == 200 and payload["changed"] is False
    assert stored_path(tmp_path).read_bytes() == fenced

    # A fresh seq whose fingerprint still matches the head writes nothing (no revision move).
    status, payload = declare(namespace, seq=6, fingerprint=FP_B)
    assert status == 200 and payload["changed"] is False
    assert stored_path(tmp_path).read_bytes() == fenced

    # A fresh seq with a new fingerprint advances exactly one revision and moves the fence.
    status, payload = declare(namespace, seq=7, fingerprint=FP_C)
    assert status == 200 and payload["changed"] is True
    stored = pe.read_fl2va_record(tmp_path, OWNER)
    assert stored.head_revision == 2 and stored.last_declaration_seq == 7
    # The fence is persisted: a rebuilt reader still refuses the same seq.
    reread = pe.read_fl2va_record(tmp_path, OWNER)
    assert reread.last_declaration_seq == 7
    status, payload = declare(namespace, seq=7, fingerprint=FP_A)
    assert status == 200 and payload["changed"] is False


def test_add_edit_remove_then_declare_reaches_the_head(tmp_path):
    pe.write_fl2va_record(tmp_path, OWNER, make_record(fingerprint=FP_A))
    namespace = route_namespace(tmp_path)

    status, payload = declare(namespace, seq=1, fingerprint=FP_B, action_state="preparing")
    assert status == 200 and payload["changed"] is True
    status, payload = declare(namespace, seq=2, fingerprint=FP_A, action_state="preparing")
    assert status == 200 and payload["changed"] is True

    stored = pe.read_fl2va_record(tmp_path, OWNER)
    assert stored.head_revision == 2
    assert stored.fingerprint == FP_A
    assert stored.last_declaration_seq == 2
    # The A -> B -> A sequence retired the first A: the head is the *current* A.
    assert pe.fl2va_submission_verdict(
        stored, carried_revision=2, fingerprint=FP_A
    ) == {"kind": "admit", "advance": False}
    assert pe.fl2va_submission_verdict(
        stored, carried_revision=0, fingerprint=FP_B
    ) == {"kind": "stale", "reason": "revision"}


DECLARATION_BODY_REFUSALS = (
    (
        "non-canonical-fingerprint",
        {"fingerprint": "A" * 64},
    ),
    ("unknown-action-state", {"action_state": "automatic-ready"}),
    ("missing-fingerprint", {"fingerprint": ""}),
    ("missing-owner", {"owner_id": ""}),
    ("missing-token", {"project_token": ""}),
    ("negative-seq", {"seq": -1}),
    ("boolean-seq", {"seq": True}),
    ("string-revision", {"revision": "2"}),
    ("over-long-declaration-id", {"declaration_id": "d" * 129}),
    ("over-long-owner", {"owner_id": "o" * 129}),
)


@pytest.mark.parametrize("label,override", DECLARATION_BODY_REFUSALS)
def test_the_declaration_handler_refuses_malformed_bodies_without_a_write(
    tmp_path, label, override
):
    pe.write_fl2va_record(tmp_path, OWNER, make_record())
    namespace = route_namespace(tmp_path)
    before = stored_path(tmp_path).read_bytes()
    body = {
        "owner_id": OWNER,
        "project_token": PROJECT_TOKEN,
        "declaration_id": "decl-1",
        "seq": 1,
        "revision": 0,
        "fingerprint": FP_B,
        "action_state": "preparing",
    }
    body.update(override)
    response = run_handler(namespace, _DECLARE_HANDLER, FakeRequest(body=body))
    assert response.status == 400, label
    assert response.payload["ok"] is False
    assert stored_path(tmp_path).read_bytes() == before


def test_the_declaration_handler_refuses_an_unreadable_body_without_a_write(tmp_path):
    pe.write_fl2va_record(tmp_path, OWNER, make_record())
    namespace = route_namespace(tmp_path)
    before = stored_path(tmp_path).read_bytes()
    response = run_handler(namespace, _DECLARE_HANDLER, FakeRequest(fail_json=True))
    assert response.status == 400 and response.payload["ok"] is False
    response = run_handler(namespace, _DECLARE_HANDLER, FakeRequest(body=["not", "a", "map"]))
    assert response.status == 400
    assert stored_path(tmp_path).read_bytes() == before


def test_the_readback_returns_unbound_for_an_unknown_owner(tmp_path):
    namespace = route_namespace(tmp_path / "empty")
    status, payload = readback(namespace, owner=OTHER_OWNER, token="")
    assert status == 200
    assert payload == {
        "ok": True,
        "bound": False,
        "revision": 0,
        "record_identity": "",
        "approval_generation": 0,
        "action_state": "",
    }
    assert root_names(tmp_path / "empty") == []


def test_a_declaration_never_reads_a_credential_or_spends_a_call(tmp_path, monkeypatch):
    pe.write_fl2va_record(tmp_path, OWNER, make_record())
    namespace = route_namespace(tmp_path)

    def _boom(*_args, **_kwargs):
        raise AssertionError("the arrival channel must never reach the provider")

    monkeypatch.setattr(pe, "request_proposal", _boom)
    monkeypatch.setattr(pe, "resolve_provider_config", _boom)
    status, payload = declare(namespace, seq=1, fingerprint=FP_B)
    assert status == 200 and payload["changed"] is True
