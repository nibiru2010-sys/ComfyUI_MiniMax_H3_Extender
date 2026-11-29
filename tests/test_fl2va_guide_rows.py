"""Persisted FL2VA guide rows, the legacy/modern discriminator and the Fixed pin (step 08).

The contract under test is the persisted per-clip guide payload and the one pin rule:

* a persisted clip is **modern** exactly when it carries ``guide_schema: 2`` or any row
  carries a ``timing_mode`` member, and a ``guide_schema`` value other than the integer
  ``2`` is refused rather than reclassified;
* a **legacy** clip keeps today's coercion and only that (missing mode -> Fixed, signed
  index and card order preserved, integer cast, +-9999 clamp, frameless row dropped) plus
  a one-time deterministic ``guide_id`` backfill that never numbers a removed row again,
  while a row added after the backfill gets a fresh opaque id;
* a **modern** row is validated on its raw persisted values before any coercion (frame
  present, ``frame_idx`` a JSON integer, ``guide_id`` present and unique, ``timing_mode``
  in the closed pair, no unknown key, at most three rows) and is never repaired, clamped
  or dropped - neither by the backend nor by the browser's save path;
* ``PROJECT_FORMAT_VERSION`` stays ``4`` with ``PROJECT_SUPPORTED_VERSIONS == {1,2,3,4}``
  and there is no project migration entry point to run;
* switching a row to Fixed pins only the last authoritative **applied** frame for that
  same row and image, read from the FL2VA manifest descriptor (never the record's
  non-authoritative mirror), only while the full Fixed constraints hold; otherwise the
  authored value is preserved and never clamped.  A proposed value is not even an input;
* the pre-request authored schedule pass runs after the decode and before any credential
  read or scene build, so an infeasible or malformed authored schedule spends nothing;
* the payload publishes per-clip timing and per-guide ownership/authored/proposed/applied
  values distinctly, and a proposed frame is never reported as applied.

``extender.py`` cannot be imported outside a ComfyUI host (it imports ``comfy``/``torch``
at module import time), so the real definitions are AST-extracted with the same idiom the
sibling modules use; the extracted objects are the product's own functions, never
re-implementations.  ``prompt_enhancement`` is imported normally.  The clip payloads come
from step 04's synthetic fixtures, the node path runs through the isolated stand-in host,
the record store runs real against ``tmp_path``, and the FL2VA manifest descriptor is a
plain synthetic mapping (the pin is a pure read of it).  Every fixture is synthetic: no
network, no provider call, no credential, no ComfyUI host, no GPU and no weights.

RED, recorded before the implementation (``python -m pytest tests/test_fl2va_guide_rows.py
-q``): 10 failed, 2 passed.  The two that passed are the guards this step must not change -
the pre-request schedule call order and the Off parity - so they were green before and after.
The failures were behavioural, not only missing names:

* ``AssertionError: extender.py has no module-level definition '_clip_is_modern'`` (and
  ``'_validate_modern_guides'``, ``'pin_fixed_frame'``, ``'_fl2va_guide_mode_toggle'``) - the
  step's names did not exist;
* ``Failed: DID NOT RAISE prompt_enhancement.ValidationError`` in the strict validation
  matrix and in ``test_modern_rows_are_never_coerced`` - today's parser silently coerced a
  modern row (``frame_idx`` ``"132"``/``true``/``132.5`` became an integer, an unknown key and
  a missing ``frame``/``guide_id``/``timing_mode`` were dropped or defaulted), which is
  exactly the repair this step forbids;
* ``KeyError: 'guide_id'`` - today's ``_normalize_fl2va_guides`` stripped the identity, so
  every real ``extend()`` FL2VA clip refused at the authored schedule pass
  (``... carries no stable guide id``), and a legacy round-trip could not reproduce an id;
* ``TypeError: _enhancement_payload() got an unexpected keyword argument 'fl2va'`` - the
  per-clip/per-guide payload rows did not exist;
* the guide-toggle route answered ``400 Missing or invalid declaration id`` because no toggle
  declaration shape was carried on the internal state route.

**CA-03 code-review repair R1-B3 - RED recorded before the fix** (``python -m pytest
tests/test_fl2va_guide_rows.py -q -k "toggle or bundle or conditions"``): 4 failed, on three
distinct concrete assertions, and every one of them is the render this repair forbids:

* ``assert 'ready' == 'stale'`` (twice - PE -> Fixed and Fixed -> PE): the toggle advanced the
  head but left the pre-toggle review ``ready`` and its entry/coverage in place, so the head
  stayed admittable over entries authored for the other ownership;
* ``assert {'g1': 114, 'g2': 130, 'g3': 264} == {'g1': 114, 'g2': 131, 'g3': 264}``: the
  approved bundle preferred the pre-toggle applied PE index for a row that is now Fixed;
* ``assert (114, 130, 264) == (114, 131, 264)`` at the conditioner spy: the real renderer
  conditioned the now-Fixed row on the provider's 130 instead of the authored 131.
"""

from __future__ import annotations

import ast
import builtins
import copy
import dataclasses
import functools
import inspect
import json
import math
import secrets
import sys
import uuid
from collections.abc import Mapping
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
for _entry in (str(ROOT), str(TESTS_DIR)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import prompt_enhancement as pe  # noqa: E402
import reference_bridge as ref_bridge  # noqa: E402
import fl2va_fixtures as fx  # noqa: E402
import fl2va_host_standin as host_standin  # noqa: E402


FP_A = "a" * 64
FP_B = "b" * 64
FP_C = "c" * 64
OWNER = host_standin.STANDIN_OWNER
PROJECT_TOKEN = "0123456789abcdef0123456789abcdef"
CLIP_1 = "clip_1"
CLIP_2 = "clip_2"
FRAME_COUNT_362 = 362
GUIDE_ID = "g2"
FIXED_NEIGHBOUR = 114
GUIDE_GAP = 17

#: The module-level definitions this module exercises.  The step-08 names do not exist
#: before the implementation, so a missing one is reported by :func:`_require` with a
#: named failure instead of a bare ``KeyError``.
_EXISTING_FUNCTIONS = (
    "_ref_id_is_safe",
    "_normalize_media_descriptor",
    "_normalize_ref_descriptor",
    "_normalize_color_adjustment",
    "_normalize_local_refs",
    "_normalize_clip_lora",
    "_normalize_clip_loras",
    "_default_clip",
    "_normalize_fl2va_guides",
    "_parse_clips_json",
    "_fl2va_applied_mirror_rows",
)
_STEP08_FUNCTIONS = (
    "_clip_is_modern",
    "_validate_modern_guides",
    "_guide_id_is_usable",
    "_backfilled_guide_id",
    "_anchor_frame_set",
    "pin_fixed_frame",
    "_fl2va_manifest_descriptor",
    "_fl2va_guide_toggle_context",
    "_fl2va_guide_mode_toggle",
)

_CONSTANT_NAMES = (
    "GUIDE_SCHEMA_VERSION",
    "MODERN_GUIDE_KEYS",
    "GUIDE_TIMING_MODES",
    "_GUIDE_ID_MAX_CHARS",
    "_GUIDE_ID_NAMESPACE",
    "MAX_FL2VA_GUIDES",
    "PROJECT_FORMAT_VERSION",
    "PROJECT_SUPPORTED_VERSIONS",
    "DEFAULT_DURATION",
    "DEFAULT_SEED_MAX",
    "MAX_CLIPS",
    "LOCAL_REFS_VERSION",
    "MAX_IMAGE_REFS",
    "MAX_STANDALONE_AUDIO_REFS",
    "MAX_VIDEO_REFS",
)

_MODERN_GUIDE_MEMBERS = ("guide_id", "frame", "frame_idx", "timing_mode")


# --------------------------------------------------------------------------------------
# AST extraction: the real definitions, without executing the host imports
# --------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def _extender_tree():
    return ast.parse((ROOT / "extender.py").read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=1)
def _fl2va_engine_tree():
    return ast.parse((ROOT / "fl2va_engine.py").read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=1)
def _engine_normalize_mode():
    """The real ``fl2va_engine.normalize_mode`` (the extender's ``_normalize_generation_mode``)."""
    node = next(
        (
            item
            for item in _fl2va_engine_tree().body
            if isinstance(item, ast.FunctionDef) and item.name == "normalize_mode"
        ),
        None,
    )
    if node is None:
        raise AssertionError("fl2va_engine.py has no module-level normalize_mode")
    namespace = {"__builtins__": builtins}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "fl2va_engine.py", "exec"), namespace)
    return namespace["normalize_mode"]


def _function_nodes(tree, names):
    wanted = set(names)
    found = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in wanted:
            found[node.name] = node
    return found


def _assignment_nodes(tree, names):
    wanted = set(names)
    nodes = []
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        targets = {target.id for target in node.targets if isinstance(target, ast.Name)}
        if targets & wanted:
            nodes.append(node)
    return nodes


def _exec_nodes(nodes, namespace, filename="extender.py"):
    if nodes:
        exec(
            compile(ast.Module(body=list(nodes), type_ignores=[]), filename, "exec"),
            namespace,
        )


def _namespace(*, manifest=None):
    """The extracted real namespace, with the manifest reader bound to ``manifest``.

    ``fl2va_cache_state`` is the read-only FL2VA manifest reader the pin uses; here it is
    bound to a plain synthetic mapping so no cache file is created or read.  Every other
    name is the product's own definition.
    """
    tree = _extender_tree()
    functions = _function_nodes(tree, _EXISTING_FUNCTIONS + _STEP08_FUNCTIONS)
    namespace = {
        "__builtins__": builtins,
        "Mapping": Mapping,
        "json": json,
        "math": math,
        "secrets": secrets,
        "uuid": uuid,
        "dataclasses": dataclasses,
        "pe": pe,
        "_normalize_generation_mode": _engine_normalize_mode(),
        "MAX_REFERENCE_SLOTS": ref_bridge.MAX_REFERENCE_SLOTS,
        "fl2va_cache_state": (
            lambda owner: None if manifest is None else {"manifest": manifest}
        ),
        "FPS": fx.FPS,
        "hmac": __import__("hmac"),
    }
    _exec_nodes(_assignment_nodes(tree, _CONSTANT_NAMES), namespace)
    _exec_nodes(
        [functions[name] for name in _EXISTING_FUNCTIONS if name in functions], namespace
    )
    _exec_nodes(
        [functions[name] for name in _STEP08_FUNCTIONS if name in functions], namespace
    )
    return namespace


def _require(namespace, name):
    if name in namespace:
        return namespace[name]
    raise AssertionError(
        f"extender.py has no module-level definition {name!r}; step 08 adds it"
    )


def _parse(namespace, payload, *, generation_mode="fl2va", motion_context=False):
    parse = _require(namespace, "_parse_clips_json")
    value = payload if isinstance(payload, str) else json.dumps(payload)
    return parse(value, generation_mode, motion_context)


# --------------------------------------------------------------------------------------
# synthetic clip payloads (step 04's fixtures, kept in the two separate namespaces)
# --------------------------------------------------------------------------------------
def _descriptor(name):
    return fx.SYNTHETIC_IMAGES[name].as_mapping()


def _fixture_clips(imagery="both"):
    return fx.jsonable_clips(fx.fl2va_clips(imagery))


def _modern_clip(clip_id=CLIP_1):
    for clip in _fixture_clips():
        if clip["id"] == clip_id:
            return clip
    raise AssertionError(f"the fixture roster has no clip {clip_id}")


def _legacy_clip(clip_id=CLIP_1, *, rows, duration=None):
    """A pre-iteration payload: ``PROJECT_FORMAT_VERSION`` <= 4, no container, no ids/modes."""
    clip = copy.deepcopy(_modern_clip(clip_id))
    clip.pop("guide_schema", None)
    if duration is not None:
        clip["duration"] = duration
    clip["guides"] = [
        {key: copy.deepcopy(value) for key, value in row.items() if key in ("frame", "frame_idx")}
        for row in rows
    ]
    return clip


def _row(frame="A", frame_idx=114):
    """One legacy row: a plain descriptor and an authored index, nothing else."""
    return {"frame": _descriptor(frame), "frame_idx": frame_idx}


def _modern_row(guide_id, frame="B", frame_idx=131, timing_mode="pe"):
    return {
        "guide_id": guide_id,
        "frame": _descriptor(frame),
        "frame_idx": frame_idx,
        "timing_mode": timing_mode,
    }


def _image_id(name):
    return fx.SYNTHETIC_IMAGES[name].asset_id


def _record(*, entries=(), fingerprint=FP_A):
    """One published FL2VA record built through the production transition."""
    return pe.fl2va_record_published(
        None,
        mode="fl2va",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=fingerprint,
        coverage=tuple(entry.clip_id for entry in entries),
        action_state="ready",
        entries=tuple(entries),
        request_id="req-guide-rows",
    )


def _guide(clip_id, guide_id, frame, frame_idx, timing_mode):
    return pe.Fl2vaGuideEntry(
        guide_id=guide_id,
        frame_asset=_image_id(frame),
        authored_frame_idx=frame_idx,
        timing_mode=timing_mode,
    )


def _guide_entry(clip_id=CLIP_1, *, fixed=114, movable=(("g2", 131, "B"), ("g3", 264, "C"))):
    guides = [_guide(clip_id, "g1", "A", fixed, "fixed")]
    guides.extend(_guide(clip_id, guide_id, image, index, "pe") for guide_id, index, image in movable)
    return pe.Fl2vaEntry(
        clip_id=clip_id,
        prompt=f"Synthetic reviewed prompt for {clip_id}.",
        guides=tuple(guides),
        frame_count=FRAME_COUNT_362,
        guide_frames=tuple((guide_id, index) for guide_id, index, _image in movable),
    )


def _manifest(clip_id=CLIP_1, rows=None, *, first=False, last=False):
    """One committed FL2VA descriptor: ``guide_frames`` is the authoritative applied map."""
    segment = {"clip_id": clip_id}
    if rows is not None:
        segment["guide_frames"] = {key: dict(value) for key, value in rows.items()}
    if first:
        segment["first_frame"] = {"id": _image_id("A")}
    if last:
        segment["last_frame"] = {"id": _image_id("A")}
    return {"segments": [segment]}


def _applied(guide_id=GUIDE_ID, *, image="B", frame_idx=130):
    return {guide_id: {"image_id": _image_id(image), "frame_idx": int(frame_idx)}}


def _context(
    *,
    guide_id=GUIDE_ID,
    image="B",
    authored=131,
    frame_count=FRAME_COUNT_362,
    revision=0,
    fingerprint=FP_B,
    clip_id=CLIP_1,
):
    return {
        "clip_id": clip_id,
        "guide_id": guide_id,
        "image_id": _image_id(image),
        "authored_frame": authored,
        "frame_count": frame_count,
        "revision": revision,
        "fingerprint": fingerprint,
    }


def _store(tmp_path, record):
    pe.write_fl2va_record(tmp_path, OWNER, record)
    return tmp_path


def _enhanced(host, clips):
    """Drive the real ``_extend_enhanced`` with a raising environment, exactly as ``extend``.

    The environment double raises on any lookup, so a credential read - or any other
    environment read - fails the test instead of being observed.  The transport, loader,
    renderer, conditioner and sampler seams are the stand-in's own doubles.
    """
    renderer = host.recording_renderer(call_through=False, target="fl2va")
    state = {}
    error = ""
    try:
        result = host.enhancement["_extend_enhanced"](
            extender_instance=host.instance,
            mode=host.mode,
            owner=host.owner,
            clips=[copy.deepcopy(clip) for clip in clips],
            generation_mode=host.generation_mode,
            motion_context=False,
            run_mode="full_batch",
            prompt_pack_connected=False,
            refs_json=host.refs_json,
            ref_pack=None,
            kwargs={},
            brief=host.brief,
            system_prompt=host.system_prompt,
            model=host.model,
            refresh_revision=0,
            approval=host.carrier("prepare"),
            cache_root=host.cache_root,
            manifest={},
            render_inputs=host.render_inputs(),
            renderer=renderer,
            blocker=host_standin._StandinBlocker,
            image_loader=host.loader,
            transport=host.transport,
            env=fx.RaisingEnv(),
        )
    except pe.EnhancementError as exc:
        error = exc.message
    else:
        ui = (result or {}).get("ui") or {}
        rows = ui.get("h3_extender_state") or []
        state = dict(rows[0]) if rows else {}
    return {
        "error": error,
        "message": error or str(state.get("enhancement_message") or ""),
        "state": state,
        "transport_calls": host.transport.call_count,
        "image_loads": tuple(host.loader.calls),
        "renderer_records": tuple(renderer.records),
        "conditioner_calls": len(host.conditioner.calls),
        "sampler_calls": len(host.sampler.calls),
    }


def _authored_value(tmp_path, guide_id=GUIDE_ID):
    stored = pe.read_fl2va_record(tmp_path, OWNER)
    row = next(guide for guide in stored.entries[0].guides if guide.guide_id == guide_id)
    return int(row.authored_frame_idx)


# --------------------------------------------------------------------------------------
# scenario 1: the legacy/modern discriminator, the coercion and the id backfill
# --------------------------------------------------------------------------------------
def test_legacy_modern_guide_discriminator():
    ns = _namespace()

    # The legacy coercion is untouched: row order and the signed index survive, the
    # frameless row is dropped, and a missing mode is Fixed.
    legacy_payload = {
        "clips": [
            _legacy_clip(rows=[_row("A", 114), _row("B", -5), {"frame": None, "frame_idx": 30}])
        ]
    }
    parsed = _parse(ns, legacy_payload)
    rows = parsed[0]["guides"]
    assert [row["frame_idx"] for row in rows] == [114, -5], "signed index or card order moved"
    assert all("timing_mode" not in row for row in rows), (
        "a legacy row gained an explicit mode; legacy keeps today's coercion and only that"
    )
    # A missing mode is Fixed for the schedule pass: an index outside the interior is
    # refused as a Fixed index (a movable row would be placed, never refused).
    with pytest.raises(pe.ValidationError) as fixed_by_default:
        pe.validate_fl2va_authored_schedule(
            [
                {
                    "clip_id": CLIP_1,
                    "frame_count": FRAME_COUNT_362,
                    "guides": [{"guide_id": "g-legacy", "frame_idx": 0}],
                }
            ],
            frame_counts={CLIP_1: FRAME_COUNT_362},
            anchors={},
        )
    assert "Fixed guide" in fixed_by_default.value.message
    # The integer cast and the +-9999 clamp are exactly today's.
    clamped = _parse(
        ns,
        {"clips": [_legacy_clip(CLIP_2, rows=[_row("A", 20000), _row("B", -20000)])]},
    )
    assert [row["frame_idx"] for row in clamped[0]["guides"]] == [9999, -9999]

    # The one-time deterministic guide_id backfill, in row order.
    ids = [row["guide_id"] for row in rows]
    assert len(ids) == 2 and all(isinstance(value, str) and value for value in ids)
    assert ids == [str(uuid.UUID(value)) for value in ids], "a guide id is not opaque"
    assert len(set(ids)) == 2
    # A normalize -> serialize -> normalize round-trip reproduces the same ids.
    again = _parse(ns, {"clips": parsed})
    assert [row["guide_id"] for row in again[0]["guides"]] == ids

    # Removing row 2 and adding a row: the surviving id is never renumbered, the removed id
    # is never reassigned, and the new row's fresh opaque id is not a function of the
    # payload (a second read of the identical payload yields a different id).
    removed = ids[1]
    surviving = ids[0]
    grow_payload = {
        "clips": [
            {
                **copy.deepcopy(parsed[0]),
                "guides": [copy.deepcopy(rows[0]), _row("C", 264)],
            }
        ]
    }
    reloaded = _parse(ns, grow_payload)
    reloaded_ids = [row["guide_id"] for row in reloaded[0]["guides"]]
    assert reloaded_ids[0] == surviving, "a surviving row was renumbered after a removal"
    assert reloaded_ids[1] not in {surviving, removed}
    assert _parse(ns, grow_payload)[0]["guides"][1]["guide_id"] != reloaded_ids[1], (
        "an added row's id is derived from the clip id and the row ordinal instead of fresh"
    )

    # The discriminator: guide_schema == 2 or any timing_mode member makes a clip modern.
    clip_is_modern = _require(ns, "_clip_is_modern")
    _require(ns, "_validate_modern_guides")
    assert ns["GUIDE_SCHEMA_VERSION"] == pe.GUIDE_SCHEMA_VERSION == 2
    assert ns["GUIDE_TIMING_MODES"] == pe.GUIDE_TIMING_MODES == ("fixed", "pe")
    assert ns["MODERN_GUIDE_KEYS"] == _MODERN_GUIDE_MEMBERS
    assert clip_is_modern(CLIP_1, _legacy_clip(rows=[_row("A", 114)])) is False
    assert clip_is_modern(CLIP_1, _modern_clip()) is True
    mode_only = copy.deepcopy(_modern_clip())
    mode_only.pop("guide_schema")
    assert "guide_schema" not in mode_only
    assert clip_is_modern(CLIP_1, mode_only) is True, "a timing_mode row makes a clip modern"

    # A modern clip must carry guide_schema == 2: a modern-by-rows clip without it is
    # refused naming the clip.
    with pytest.raises(pe.ValidationError) as missing_container:
        _parse(ns, {"clips": [mode_only]})
    assert CLIP_1 in missing_container.value.message
    assert missing_container.value.category == "guides"

    # A guide_schema present with a non-2 value is refused - never read as legacy, never
    # coerced - with and without rows.
    for bad in ("2", 2.0, 3, None, True):
        for rows_variant in ([], [_modern_row("g9")]):
            payload = _legacy_clip(rows=[])
            payload["guide_schema"] = bad
            payload["guides"] = copy.deepcopy(rows_variant)
            with pytest.raises(pe.ValidationError) as refused:
                _parse(ns, {"clips": [payload]})
            assert CLIP_1 in refused.value.message, (bad, rows_variant)
            assert refused.value.category == "guides"

    # The project format is not bumped and there is no project migration entry point.
    assert ns["PROJECT_FORMAT_VERSION"] == 4
    assert ns["PROJECT_SUPPORTED_VERSIONS"] == {1, 2, 3, 4}
    project_names = [
        node.name for node in _extender_tree().body if isinstance(node, ast.FunctionDef)
    ]
    assert not [
        name
        for name in project_names
        if "migrat" in name.lower() and ("project" in name.lower() or "format" in name.lower())
    ], "a project migration entry point exists; the format version must stay 4"

    # The persisted guide_schema round-trips beside the rows it describes.
    modern = _parse(ns, {"clips": [_modern_clip()]})
    assert modern[0]["guide_schema"] == 2
    assert [row["timing_mode"] for row in modern[0]["guides"]] == ["fixed", "pe", "pe"]
    assert _parse(ns, {"clips": modern})[0]["guide_schema"] == 2


# --------------------------------------------------------------------------------------
# scenario 2b: the raw values are never coerced on the save path or by the backend
# --------------------------------------------------------------------------------------
def test_modern_rows_are_never_coerced():
    ns = _namespace()
    modern = _modern_clip()
    parsed = _parse(ns, {"clips": [modern]})
    assert list(parsed[0]["guides"]) == modern["guides"], (
        "the parsed modern rows differ from the persisted raw values (a row was clamped, "
        "dropped or normalized)"
    )
    reloaded = _parse(ns, json.loads(json.dumps({"clips": parsed}, sort_keys=True)))
    assert list(reloaded[0]["guides"]) == modern["guides"], "a serialize/reload changed a raw value"

    # The malformed raw values a browser may persist are refused, never repaired into a
    # Fixed zero and never silently dropped; the clip and the offending row are named.
    mutations = {
        "float frame_idx": lambda row: row.update(frame_idx=132.5),
        "numeric string frame_idx": lambda row: row.update(frame_idx="132"),
        "boolean frame_idx": lambda row: row.update(frame_idx=True),
        "null frame_idx": lambda row: row.update(frame_idx=None),
        "missing frame": lambda row: row.pop("frame"),
        "unknown key": lambda row: row.update(label="beat two"),
    }
    for label, mutate in mutations.items():
        payload = copy.deepcopy(modern)
        mutate(payload["guides"][1])
        with pytest.raises(pe.ValidationError) as refused:
            _parse(ns, {"clips": [payload]})
        assert "g2" in refused.value.message, label
        assert CLIP_1 in refused.value.message, label


# --------------------------------------------------------------------------------------
# scenario 2: the strict raw-value validation matrix
# --------------------------------------------------------------------------------------
def test_strict_modern_validation_matrix():
    ns = _namespace()

    def refuse(mutate, named):
        payload = copy.deepcopy(_modern_clip())
        mutate(payload)
        with pytest.raises(pe.ValidationError) as refused:
            _parse(ns, {"clips": [payload]})
        assert CLIP_1 in refused.value.message
        assert named in refused.value.message
        assert refused.value.category == "guides"

    def set_field(name, value):
        return lambda payload: payload["guides"][1].__setitem__(name, value)

    refuse(set_field("frame_idx", True), "g2")
    refuse(set_field("frame_idx", 132.0), "g2")
    refuse(set_field("frame_idx", "132"), "g2")
    refuse(set_field("frame_idx", None), "g2")
    refuse(lambda payload: payload["guides"][1].pop("frame"), "g2")
    refuse(lambda payload: payload["guides"][1].pop("guide_id"), "row 2")
    refuse(lambda payload: payload["guides"][2].__setitem__("guide_id", "g2"), "g2")
    refuse(set_field("label", "beat two"), "g2")
    refuse(set_field("frame_proposed", 132), "g2")
    refuse(set_field("timing_mode", "Fixed"), "g2")
    refuse(set_field("timing_mode", "auto"), "g2")
    refuse(lambda payload: payload["guides"][1].pop("timing_mode"), "g2")

    # A fourth row (the cap is three) is refused with the clip named and no row dropped.
    fourth = copy.deepcopy(_modern_clip())
    fourth["guides"].append(_modern_row("g4", frame="C", frame_idx=340, timing_mode="fixed"))
    with pytest.raises(pe.ValidationError) as capped:
        _parse(ns, {"clips": [fourth]})
    assert CLIP_1 in capped.value.message
    assert len(fourth["guides"]) == 4

    # The valid modern shape (three rows, Fixed + two movable) is accepted intact and the
    # container is echoed so the payload can round-trip it.
    accepted = _parse(ns, {"clips": [_modern_clip()]})
    assert accepted[0]["guide_schema"] == 2
    assert [row["frame_idx"] for row in accepted[0]["guides"]] == [114, 131, 264]
    assert [row["timing_mode"] for row in accepted[0]["guides"]] == ["fixed", "pe", "pe"]
    assert list(accepted[0]["guides"]) == _modern_clip()["guides"]


# --------------------------------------------------------------------------------------
# scenario 3: a malformed modern row spends nothing at the node path
# --------------------------------------------------------------------------------------
def test_malformed_modern_rows_spend_nothing(tmp_path):
    ns = _namespace()
    malformed = copy.deepcopy(_modern_clip())
    malformed["guides"][1]["frame_idx"] = "132"

    # The decode refuses first: the node parses the payload before it builds any scene.
    with pytest.raises(pe.ValidationError) as refused:
        _parse(ns, {"clips": [malformed]})
    assert "g2" in refused.value.message

    with host_standin.HostStandin(tmp_path) as host:
        before = sorted(path.name for path in host.cache_root.rglob("*"))
        # The same malformed rows driven through the real enhanced path still refuse with
        # zero transport calls, zero renderer calls, no record file and no cache directory.
        outcome = _enhanced(host, [malformed])
        assert outcome["renderer_records"] == ()
        assert outcome["transport_calls"] == 0
        assert outcome["image_loads"] == ()
        assert outcome["conditioner_calls"] == 0 and outcome["sampler_calls"] == 0
        assert "g2" in outcome["message"] or "integer" in outcome["message"], outcome["message"]
        assert not pe.fl2va_record_path(host.cache_root, host.owner).exists()
        assert sorted(path.name for path in host.cache_root.rglob("*")) == before


# --------------------------------------------------------------------------------------
# the legacy rows survive the real entry point (the guide_id/coercion fix)
# --------------------------------------------------------------------------------------
def test_a_legacy_clip_reaches_the_node_path_after_the_id_backfill(tmp_path):
    ns = _namespace()
    payload = {"clips": [_legacy_clip(rows=[_row("A", 114), _row("B", 264)])]}
    parsed = _parse(ns, payload)
    ids = [row["guide_id"] for row in parsed[0]["guides"]]
    assert len(ids) == 2 and all(ids)

    # The authored schedule pass accepts the parsed legacy rows as Fixed rows.
    scan = pe.validate_fl2va_authored_schedule(
        parsed, frame_counts={CLIP_1: FRAME_COUNT_362}, anchors={}
    )
    assert scan["feasible"] is True

    # Before this step's fix the parser stripped guide_id/timing_mode, so every real
    # enhanced FL2VA clip refused at the authored pass.  Reproduce that row shape, show
    # the refusal, then show it is gone at the same entry point.
    stripped = copy.deepcopy(parsed)
    for row in stripped[0]["guides"]:
        row.pop("guide_id", None)
        row.pop("timing_mode", None)

    with host_standin.HostStandin(tmp_path) as host:
        before = _enhanced(host, stripped)
        assert before["transport_calls"] == 0
        assert "stable guide id" in before["message"], (
            "the stripped legacy row did not refuse at the authored pass; the oracle could "
            "not distinguish the pre-fix state"
        )

        after = _enhanced(host, parsed)
        assert "stable guide id" not in after["message"], after["message"]
        assert after["transport_calls"] == 0, "an untyped prepare carrier spent a provider call"
        assert "Prompt Enhancement panel" in after["message"], (
            "the enhanced path did not reach the typed-carrier refusal, so the guide-row "
            f"refusal is still in front of it: {after['message']!r}"
        )


# --------------------------------------------------------------------------------------
# scenario 4: the pin uses the applied frame only
# --------------------------------------------------------------------------------------
def _pin_arguments(**overrides):
    arguments = {
        "applied": 130,
        "authored": 131,
        "image_id": _image_id("B"),
        "row_image_id": _image_id("B"),
        "resolved_index": 130,
        "frame_count": FRAME_COUNT_362,
        "order_index": 1,
        "neighbour_indices": ((0, 100), (2, 264)),
        "anchors_present": (),
    }
    arguments.update(overrides)
    return arguments


def test_pin_uses_applied_frame_only(tmp_path):
    ns = _namespace()
    pin = _require(ns, "pin_fixed_frame")

    # A proposed (uncommitted) value is not even an input to the pin.
    parameters = set(inspect.signature(pin).parameters)
    assert parameters == set(_pin_arguments())
    assert "proposed" not in parameters

    def pin_at(**overrides):
        return pin(**_pin_arguments(**overrides))

    # Authored 131, proposed 132, applied 130: the pin captures 130 and never 132.
    assert pin_at() == 130
    # No applied value: the authored value is preserved.
    assert pin_at(applied=None, resolved_index=None) == 131
    # A different image on the applied record is not this row's image.
    assert pin_at(row_image_id=_image_id("A")) == 131
    # The full Fixed constraints still hold: a 16-frame gap refuses, and is not clamped.
    assert pin_at(neighbour_indices=((0, FIXED_NEIGHBOUR),)) == 131
    # ...while exactly 17 frames is legal on either side.
    assert pin_at(neighbour_indices=((0, 130 - GUIDE_GAP),)) == 130
    assert pin_at(neighbour_indices=((2, 130 + GUIDE_GAP),)) == 130
    # A collision with an actual First/Last anchor preserves the authored value.
    assert pin_at(anchors_present={130}) == 131
    # Interior bounds: 1 and frame_count-2 pin, 0 and frame_count-1 do not (and are not
    # "fixed" to 1).
    assert pin_at(applied=1, resolved_index=1, neighbour_indices=((2, 1 + GUIDE_GAP),)) == 1
    assert (
        pin_at(
            applied=FRAME_COUNT_362 - 2,
            resolved_index=FRAME_COUNT_362 - 2,
            neighbour_indices=((0, FRAME_COUNT_362 - 2 - GUIDE_GAP),),
        )
        == FRAME_COUNT_362 - 2
    )
    assert pin_at(applied=0, resolved_index=0, neighbour_indices=()) == 131
    assert (
        pin_at(
            applied=FRAME_COUNT_362 - 1,
            resolved_index=FRAME_COUNT_362 - 1,
            neighbour_indices=(),
        )
        == 131
    )
    # Ascending card order against a neighbour blocks the pin.
    assert pin_at(neighbour_indices=((0, 200),)) == 131
    assert pin_at(neighbour_indices=((2, 100),)) == 131
    # Non-integer applied values are never a pin source.
    assert pin_at(applied=True, resolved_index=True) == 131
    assert pin_at(applied=130.0, resolved_index=130) == 131
    assert pin_at(resolved_index=129) == 131
    # A bare integer neighbour applies the gap rule at the declared minimum.
    assert pin_at(neighbour_indices=(130 - GUIDE_GAP,)) == 130
    assert pin_at(neighbour_indices=(130 - GUIDE_GAP + 1,)) == 131

    # The toggle operation.  The record's applied *mirror* is deliberately stale (999) to
    # prove the pin reads the committed manifest descriptor (130), not the mirror.
    entry = _guide_entry(fixed=100)
    record = pe.with_applied_guides(
        _record(entries=(entry,)), CLIP_1, _applied(frame_idx=999)
    )
    _store(tmp_path, record)
    toggle = _require(_namespace(manifest=_manifest(rows=_applied())), "_fl2va_guide_mode_toggle")
    status, response = toggle(tmp_path, OWNER, _context())
    assert status == 200, response
    assert response["changed"] is True
    assert response["guide_updates"] == [{"guide_id": GUIDE_ID, "authored_frame": 130}], (
        "the pin did not read the manifest descriptor (the stale mirror said 999)"
    )
    stored = pe.read_fl2va_record(tmp_path, OWNER)
    assert stored.head_revision == 1
    assert stored.fingerprint == FP_B
    # R1-B3: the captured 130 is handed to the browser (which makes it the row's authored
    # index) - it is never written back into the reviewed pre-toggle entry, because that
    # entry belongs to the other ownership and is invalidated by the same advance.
    assert stored.entries == () and stored.action_state == "stale"

    # With no applied value the authored 131 is preserved and nothing is adopted.
    _store(tmp_path, _record(entries=(entry,)))
    toggle = _require(_namespace(manifest=_manifest(rows={})), "_fl2va_guide_mode_toggle")
    status, response = toggle(tmp_path, OWNER, _context())
    assert status == 200
    assert response["guide_updates"] == []
    assert pe.read_fl2va_record(tmp_path, OWNER).entries == ()

    # An interrupted batch (no committed descriptor for that clip) writes no pin.
    _store(tmp_path, _record(entries=(entry,)))
    toggle = _require(
        _namespace(manifest=_manifest(clip_id=CLIP_2, rows=_applied())),
        "_fl2va_guide_mode_toggle",
    )
    status, response = toggle(tmp_path, OWNER, _context())
    assert status == 200 and response["guide_updates"] == []
    assert pe.read_fl2va_record(tmp_path, OWNER).entries == ()

    # A different image on a reused row writes no pin.
    _store(tmp_path, _record(entries=(entry,)))
    toggle = _require(
        _namespace(manifest=_manifest(rows=_applied(image="A"))), "_fl2va_guide_mode_toggle"
    )
    status, response = toggle(tmp_path, OWNER, _context(image="B"))
    assert status == 200 and response["guide_updates"] == []

    # A stale terminal callback (a context behind the head) writes no pin and no value.
    _store(tmp_path, _record(entries=(entry,)))
    current = pe.read_fl2va_record(tmp_path, OWNER)
    pe.write_fl2va_record(
        tmp_path,
        OWNER,
        pe.advance_fl2va_head(
            current,
            mode="fl2va",
            schema_id=pe.FL2VA_SCHEMA_ID,
            fingerprint=FP_C,
            coverage=current.coverage,
            action_state="stale",
        ),
    )
    before = pe.fl2va_record_path(tmp_path, OWNER).read_bytes()
    toggle = _require(_namespace(manifest=_manifest(rows=_applied())), "_fl2va_guide_mode_toggle")
    status, response = toggle(tmp_path, OWNER, _context())
    assert status == 200
    assert response["changed"] is False
    assert response["guide_updates"] == [], "a late reply handed the browser a value to adopt"
    assert pe.fl2va_record_path(tmp_path, OWNER).read_bytes() == before


# --------------------------------------------------------------------------------------
# scenario 4a: a toggle that changes the render invalidates the review it precedes (R1-B3)
# --------------------------------------------------------------------------------------
def test_a_guide_toggle_invalidates_the_review_it_changes(tmp_path):
    """R1-B3 failure A: PE -> Fixed may not leave a `ready` head over pre-toggle entries.

    The row is PE with the committed applied 130 and a Fixed neighbour at 114: 16 frames
    apart at the 17-frame minimum, so the pin correctly refuses and preserves the authored
    131.  The same atomic advance that moves the head must drop the toggled clip's entry
    and coverage and stamp the head ``stale`` - otherwise the next Prepare reports the
    pre-toggle proposal ``ready`` for zero calls and a later approval conditions the row
    that is now Fixed on the provider's 130 instead of the authored 131.
    """
    entry = _guide_entry(fixed=114)
    _store(tmp_path, _record(entries=(entry,)))
    before = pe.read_fl2va_record(tmp_path, OWNER)
    toggle = _require(_namespace(manifest=_manifest(rows=_applied(frame_idx=130))), "_fl2va_guide_mode_toggle")
    status, response = toggle(tmp_path, OWNER, _context(authored=131))
    assert status == 200, response
    assert response["changed"] is True
    assert response["guide_updates"] == [], "the pin captured a frame 16 from its neighbour"

    after = pe.read_fl2va_record(tmp_path, OWNER)
    assert after.action_state == "stale", (
        "a guide-ownership toggle left the head admittable, so an approval written for the "
        "other ownership stays renderable"
    )
    assert after.entries == (), "the pre-toggle entry survived the ownership change"
    assert after.coverage == (), "the pre-toggle coverage still claims the toggled clip"
    assert after.head_revision == before.head_revision + 1
    assert after.fingerprint == FP_B
    assert after.project_token == before.project_token


def test_a_toggle_away_from_fixed_invalidates_instead_of_a_configuration_refusal(tmp_path):
    """R1-B3 failure B: Fixed -> PE invalidates rather than carrying a Fixed-shaped entry.

    A Fixed row's index is never transmitted or requested, so the published entry carries
    no applied index for it.  Carrying that entry across the ownership change makes a later
    approval raise the "no applied frame index" configuration refusal; invalidating it makes
    the next Prepare re-resolve the row as movable.
    """
    fixed_entry = pe.Fl2vaEntry(
        clip_id=CLIP_1,
        prompt="Synthetic reviewed prompt for clip_1.",
        guides=(
            _guide(CLIP_1, "g1", "A", 114, "fixed"),
            _guide(CLIP_1, "g2", "B", 131, "fixed"),
            _guide(CLIP_1, "g3", "C", 264, "fixed"),
        ),
        frame_count=FRAME_COUNT_362,
        guide_frames=(),
    )
    _store(tmp_path, _record(entries=(fixed_entry,)))
    before = pe.read_fl2va_record(tmp_path, OWNER)
    toggle = _require(_namespace(manifest=_manifest(rows=_applied(frame_idx=130))), "_fl2va_guide_mode_toggle")
    status, response = toggle(tmp_path, OWNER, _context(authored=131))
    assert status == 200, response
    assert response["changed"] is True
    # The pin is the Fixed-pin rule: a row that is already Fixed keeps its authored value.
    assert response["guide_updates"] == []

    after = pe.read_fl2va_record(tmp_path, OWNER)
    assert after.action_state == "stale"
    assert after.entries == () and after.coverage == ()
    assert after.head_revision == before.head_revision + 1


def test_the_approved_bundle_keys_an_index_to_the_rows_ownership_and_image(tmp_path):
    """R1-B3: a Fixed row renders its authored index, not a previously applied one.

    ``_fl2va_enhanced_bundle`` is the render's fail-closed handoff: the approved index map
    is keyed by guide id only, so a row whose ownership changed after the review was
    published would otherwise condition on the index approved for the *other* ownership.
    A Fixed row is its authored index by construction, and a movable row's approved index
    belongs to the image the review approved.
    """
    clips = _fixture_clips()[:1]
    clips[0]["guides"][1]["timing_mode"] = "fixed"
    clips[0]["guides"][1]["frame_idx"] = 131
    prompts = {CLIP_1: "Synthetic reviewed text for clip_1."}
    with host_standin.HostStandin(tmp_path) as host:
        bundle_for = _require(host.fl2va_namespace, "_fl2va_enhanced_bundle")
        # g1 is Fixed at 114, g2 is now Fixed at 131, g3 is movable.  The approved map still
        # carries the pre-toggle PE index 130 for g2; it must not become the Fixed frame.
        bundle = bundle_for(
            clips=clips,
            applied_prompts=prompts,
            applied_guide_frames={CLIP_1: {"g1": 114, "g2": 130, "g3": 264}},
        )
        assert bundle[CLIP_1]["guides"] == {"g1": 114, "g2": 131, "g3": 264}
        assert 130 not in bundle[CLIP_1]["guides"].values()

        # A movable row's approved index carries the identity of the image it was approved
        # with, and a replaced guide image can never inherit it.
        approved_with_image = {
            CLIP_1: {
                "g1": 114,
                "g2": 131,
                "g3": {"frame_idx": 264, "image_id": _image_id("C")},
            }
        }
        bundle = bundle_for(
            clips=clips, applied_prompts=prompts, applied_guide_frames=approved_with_image
        )
        assert bundle[CLIP_1]["guides"]["g3"] == 264

        replaced = copy.deepcopy(clips)
        replaced[0]["guides"][2]["frame"] = {"id": _image_id("B")}
        with pytest.raises(pe.ConfigurationError) as refused:
            bundle_for(
                clips=replaced,
                applied_prompts=prompts,
                applied_guide_frames=approved_with_image,
            )
        assert "g3" in refused.value.message


def test_a_fixed_row_conditions_at_its_authored_index(tmp_path):
    """R1-B3 at the conditioner: the pre-toggle applied 130 never becomes the Fixed frame.

    The real ``_extend_fl2va`` runs the real bundle over the map an approval carries; the
    conditioner spy records the indices it was actually handed.  g2's row is Fixed at 131
    while the approved map still carries the PE index 130, so the render must condition on
    114/131/264 and never on 130.
    """
    clips = _fixture_clips()[:1]
    clips[0]["guides"][1]["timing_mode"] = "fixed"
    clips[0]["guides"][1]["frame_idx"] = 131
    with host_standin.HostStandin(tmp_path) as host:
        kwargs = host.render_inputs()
        kwargs.update(
            {
                "owner": host.owner,
                "clips": copy.deepcopy(clips),
                "active_prompt_pack_signature": "",
                "prompt_pack_imported": False,
                "external_prompt_pack": None,
                "applied_prompts": {CLIP_1: "Approved synthetic text for clip_1."},
                "applied_guide_frames": {CLIP_1: {"g1": 114, "g2": 130, "g3": 264}},
                "enhancement_active": True,
                "resolved_refs": (),
            }
        )
        host.fl2va_renderer(host.instance, **host.adapt_fl2va_render_kwargs(kwargs))
        assert host.conditioner.calls, "the enhanced render never conditioned"
        assert host.conditioner.calls[0].guide_indices == (114, 131, 264), (
            "a Fixed row conditioned on a previously applied index"
        )
        assert 130 not in host.conditioner.calls[0].guide_indices


# --------------------------------------------------------------------------------------
# scenario 4b: two edits during an in-flight pin resolve to the later context
# --------------------------------------------------------------------------------------
def test_a_late_toggle_reply_never_overwrites_a_later_edit(tmp_path):
    toggle = _require(
        _namespace(manifest=_manifest(rows=_applied())), "_fl2va_guide_mode_toggle"
    )
    entry = _guide_entry()
    _store(tmp_path, _record(entries=(entry,)))

    # The later authored edit wins the head: a new revision, fingerprint and authored value
    # (133) for the same row are persisted by its own declaration.
    current = pe.read_fl2va_record(tmp_path, OWNER)
    edited_guides = tuple(
        pe.Fl2vaGuideEntry(
            guide_id=guide.guide_id,
            frame_asset=guide.frame_asset,
            authored_frame_idx=133 if guide.guide_id == GUIDE_ID else guide.authored_frame_idx,
            timing_mode=guide.timing_mode,
        )
        for guide in current.entries[0].guides
    )
    edited_entry = dataclasses.replace(current.entries[0], guides=edited_guides)
    edited = pe.advance_fl2va_head(
        dataclasses.replace(current, entries=(edited_entry,)),
        mode="fl2va",
        schema_id=pe.FL2VA_SCHEMA_ID,
        fingerprint=FP_C,
        coverage=current.coverage,
        action_state="preparing",
    )
    _store(tmp_path, edited)
    before = pe.fl2va_record_path(tmp_path, OWNER).read_bytes()

    # The first toggle's reply now arrives with the context it read (revision 0).
    status, response = toggle(tmp_path, OWNER, _context(revision=0, fingerprint=FP_B))
    assert status == 200
    assert response["changed"] is False
    assert response["guide_updates"] == []
    assert response["revision"] == edited.head_revision

    stored = pe.read_fl2va_record(tmp_path, OWNER)
    assert stored.head_revision == edited.head_revision
    assert stored.fingerprint == FP_C
    assert _authored_value(tmp_path) == 133, "the late reply overwrote the later edit"
    assert pe.fl2va_record_path(tmp_path, OWNER).read_bytes() == before


# --------------------------------------------------------------------------------------
# scenario 4c: toggle -> remove -> reload -> add
# --------------------------------------------------------------------------------------
def test_toggle_remove_reload_add_keeps_ids_and_authored_values(tmp_path):
    ns = _namespace(manifest=_manifest(rows=_applied()))
    parsed = _parse(
        ns, {"clips": [_legacy_clip(rows=[_row("A", 114), _row("B", 131), _row("C", 264)])]}
    )
    ids = [row["guide_id"] for row in parsed[0]["guides"]]
    assert len(set(ids)) == 3
    removed, surviving = ids[1], [ids[0], ids[2]]

    entry = _guide_entry(fixed=100, movable=((ids[1], 131, "B"), (ids[2], 264, "C")))
    _store(tmp_path, _record(entries=(entry,)))
    toggle = _require(
        _namespace(
            manifest=_manifest(
                rows={ids[1]: {"image_id": _image_id("B"), "frame_idx": 130}}
            )
        ),
        "_fl2va_guide_mode_toggle",
    )
    status, response = toggle(tmp_path, OWNER, _context(guide_id=ids[1], authored=131))
    assert status == 200
    assert response["guide_updates"] == [{"guide_id": ids[1], "authored_frame": 130}]

    # The browser adopts 130, removes the row, saves, and reloads.
    adopted = copy.deepcopy(parsed)
    adopted[0]["guides"][1]["frame_idx"] = 130
    adopted[0]["guides"] = [adopted[0]["guides"][0], adopted[0]["guides"][2]]
    for row in adopted[0]["guides"]:
        row["timing_mode"] = "fixed"
    adopted[0]["guide_schema"] = 2
    reloaded = _parse(ns, {"clips": adopted})
    assert [row["guide_id"] for row in reloaded[0]["guides"]] == surviving
    assert [row["frame_idx"] for row in reloaded[0]["guides"]] == [114, 264]

    # A row a legacy project grows after the backfill gets a fresh id that never inherits
    # the removed one (a modern payload must carry an id, so the growth path is legacy).
    grow_payload = copy.deepcopy(reloaded)
    grow_payload[0].pop("guide_schema")
    grow_payload[0]["guides"] = [
        {key: value for key, value in row.items() if key in ("frame", "frame_idx", "guide_id")}
        for row in grow_payload[0]["guides"]
    ] + [_row("C", 300)]
    added = _parse(ns, {"clips": grow_payload})
    assert [row["guide_id"] for row in added[0]["guides"][:2]] == surviving
    new_id = added[0]["guides"][-1]["guide_id"]
    assert new_id not in {surviving[0], surviving[1], removed}
    assert _parse(ns, {"clips": grow_payload})[0]["guides"][-1]["guide_id"] != new_id


# --------------------------------------------------------------------------------------
# scenario 5: the pre-request schedule wiring order
# --------------------------------------------------------------------------------------
def test_the_authored_schedule_runs_before_any_credential_read(tmp_path):
    # An infeasible authored schedule (a Fixed row on the clip's First anchor) refuses at
    # the pre-request pass: zero transport calls, zero image reads, no record, no cache file.
    infeasible = copy.deepcopy(_modern_clip())
    infeasible["first_frame"] = copy.deepcopy(infeasible["last_frame"])
    infeasible["guides"][0]["frame_idx"] = 0
    with host_standin.HostStandin(tmp_path) as host:
        outcome = _enhanced(host, [infeasible])
        assert "Fixed guide" in outcome["message"] and "First" in outcome["message"], outcome["message"]
        assert outcome["transport_calls"] == 0
        assert outcome["image_loads"] == ()
        assert not pe.fl2va_record_path(host.cache_root, host.owner).exists()

    # The movable-row upper bound is enforced by that same pre-request pass: three movable
    # rows cannot fit a 22-frame clip's interior (bounds 1, 18, 35 against 1..20), so the
    # refusal happens before any request.
    short = copy.deepcopy(_modern_clip())
    short["duration"] = 0.25
    short["guide_schema"] = 2
    for row in short["guides"]:
        row["timing_mode"] = "pe"
        row["frame_idx"] = 0
    with host_standin.HostStandin(tmp_path) as host:
        outcome = _enhanced(host, [short])
        assert "no legal frame" in outcome["message"], outcome["message"]
        assert outcome["transport_calls"] == 0
        assert outcome["image_loads"] == ()
        assert not pe.fl2va_record_path(host.cache_root, host.owner).exists()

    # A legal schedule proceeds past the authored pass, so the refusal that remains is the
    # typed-carrier one - still with zero image reads and no credential access.
    with host_standin.HostStandin(tmp_path) as host:
        outcome = _enhanced(host, _fixture_clips())
        assert "Fixed guide" not in outcome["message"] and "gap" not in outcome["message"], outcome["message"]
        assert "Prompt Enhancement panel" in outcome["message"], outcome["message"]
        assert outcome["transport_calls"] == 0
        assert outcome["image_loads"] == ()


# --------------------------------------------------------------------------------------
# scenario 6: the payload rows
# --------------------------------------------------------------------------------------
def test_payload_rows_report_ownership_and_never_a_proposed_applied(tmp_path):
    ns = _namespace()
    clips = _parse(ns, {"clips": _fixture_clips()})
    with host_standin.HostStandin(tmp_path) as host:
        payload_for = host.enhancement["_enhancement_payload"]
        state_for = host.enhancement["_enhancement_ui_state"]

        # A ready proposal: timing, ownership and proposed frames, applied still null.
        record = _record(entries=(_guide_entry(),))
        payload = payload_for(
            mode="review_first",
            status="ready",
            clips=clips,
            proposal=record,
            message="Prompt enhancement ready.",
            fl2va=True,
            fingerprint=FP_A,
        )
        rows = {row["clip_id"]: row for row in payload["enhancement_clips"]}
        first = rows[CLIP_1]
        assert first["frame_count"] == FRAME_COUNT_362
        assert first["fps"] == 24
        assert first["review_state"] == "proposed"
        assert [guide["guide_id"] for guide in first["guides"]] == ["g1", "g2", "g3"]
        guides = {guide["guide_id"]: guide for guide in first["guides"]}
        assert guides["g1"]["guide_ownership"] == "fixed"
        assert guides["g2"]["guide_ownership"] == "pe"
        assert guides["g2"]["authored_frame"] == 131
        assert guides["g2"]["proposed_frame"] == 131
        assert guides["g2"]["applied_frame"] is None
        assert guides["g2"]["lifecycle"] == "proposed"
        assert guides["g2"]["resolved_seconds"] == 5.46
        assert guides["g1"]["proposed_frame"] is None
        assert guides["g1"]["lifecycle"] == "authored"
        assert guides["g1"]["resolved_seconds"] == 4.75
        assert set(guides["g2"]) == {
            "guide_id",
            "guide_ownership",
            "authored_frame",
            "proposed_frame",
            "applied_frame",
            "resolved_seconds",
            "lifecycle",
        }
        # A clip outside the proposal stays authored with nothing proposed or applied.
        assert rows[CLIP_2]["review_state"] == "authored"
        assert all(
            guide["proposed_frame"] is None and guide["applied_frame"] is None
            for guide in rows[CLIP_2]["guides"]
        )

        # A committed clip reports the applied frame and stays distinct from its peer.
        committed = pe.with_applied_guides(record, CLIP_1, _applied(frame_idx=130))
        payload = payload_for(
            mode="review_first",
            status="done",
            clips=clips,
            proposal=committed,
            message="Prompt enhancement applied.",
            fl2va=True,
            fingerprint=FP_A,
        )
        rows = {row["clip_id"]: row for row in payload["enhancement_clips"]}
        applied = next(g for g in rows[CLIP_1]["guides"] if g["guide_id"] == GUIDE_ID)
        assert applied["applied_frame"] == 130
        assert applied["proposed_frame"] == 131
        assert applied["lifecycle"] == "applied"
        assert rows[CLIP_1]["review_state"] == "applied"
        assert rows[CLIP_2]["review_state"] == "authored"

        # The UI state carries the rows, and neither payload leaks a path, digest or secret.
        state = state_for({}, payload)
        assert [row["clip_id"] for row in state["enhancement_clips"]] == [CLIP_1, CLIP_2]
        text = json.dumps(payload, sort_keys=True)
        assert "sha256" not in text
        assert host_standin.SYNTHETIC_CREDENTIAL not in text
        assert pe.API_KEY_ENV not in text
        assert "\\\\" not in text and "C:/" not in text

        # An out-of-date proposal is named as such, and a refused pass as previous.
        stale_payload = payload_for(
            mode="review_first",
            status="stale",
            clips=clips,
            proposal=record,
            message="The FL2VA review is out of date.",
            fl2va=True,
            fingerprint=FP_C,
        )
        stale_rows = {row["clip_id"]: row for row in stale_payload["enhancement_clips"]}
        assert stale_rows[CLIP_1]["review_state"] == "out_of_date"
        refused_payload = payload_for(
            mode="review_first",
            status="error",
            clips=clips,
            proposal=record,
            message="Enhancement response incomplete or invalid.",
            fl2va=True,
            fingerprint=FP_C,
        )
        refused_rows = {row["clip_id"]: row for row in refused_payload["enhancement_clips"]}
        assert refused_rows[CLIP_1]["review_state"] == "previous"
        assert all(guide["applied_frame"] is None for guide in refused_rows[CLIP_1]["guides"])


# --------------------------------------------------------------------------------------
# scenario 7: Off parity
# --------------------------------------------------------------------------------------
def _off_render(host, clips):
    """Call the real FL2VA renderer exactly as the Off dispatch does (no enhancement)."""
    renderer = host.recording_renderer(call_through=True, target="fl2va")
    kwargs = host.render_inputs()
    kwargs.update(
        {
            "owner": host.owner,
            "clips": copy.deepcopy(clips),
            "active_prompt_pack_signature": "",
            "prompt_pack_imported": False,
            "external_prompt_pack": None,
            "applied_prompts": None,
            "applied_guide_frames": None,
            "enhancement_active": False,
            "resolved_refs": (),
        }
    )
    return renderer(host.instance, **kwargs)


def test_off_parity_keeps_the_authored_guide_indices(tmp_path):
    ns = _namespace()
    legacy = _parse(ns, {"clips": [_legacy_clip(rows=[_row("A", 114), _row("B", 264)])]})
    with host_standin.HostStandin(tmp_path) as host:
        host.clips = copy.deepcopy(legacy)
        _off_render(host, legacy)
        assert host.conditioner.calls, "the Off renderer never conditioned"
        assert host.conditioner.calls[0].guide_indices == (114, 264), (
            "the Off FL2VA path no longer conditions on the authored indices"
        )
        assert not pe.fl2va_record_path(host.cache_root, host.owner).exists()

    # A modern row on an Off run is read the same way: ids and modes add no admission.
    modern = _parse(ns, {"clips": [_modern_clip()]})
    with host_standin.HostStandin(tmp_path) as host:
        host.clips = copy.deepcopy(modern)
        _off_render(host, modern)
        assert host.conditioner.calls[0].guide_indices == (114, 131, 264)
        assert not pe.fl2va_record_path(host.cache_root, host.owner).exists()


# --------------------------------------------------------------------------------------
# the arrival route carries the one bounded toggle context
# --------------------------------------------------------------------------------------
def _route_namespace(*, manifest=None):
    """The real declaration helper with the real toggle operation behind it."""
    namespace = dict(_namespace(manifest=manifest))
    tree = _extender_tree()
    helpers = _function_nodes(tree, ("_fl2va_state_payload", "_fl2va_state_declaration"))
    _exec_nodes(
        [helpers[name] for name in ("_fl2va_state_payload", "_fl2va_state_declaration") if name in helpers],
        namespace,
    )
    namespace["hmac"] = __import__("hmac")
    return namespace


def test_the_state_route_carries_the_toggle_context(tmp_path):
    _store(
        tmp_path,
        dataclasses.replace(
            _record(entries=(_guide_entry(fixed=100),)), project_token=PROJECT_TOKEN
        ),
    )
    namespace = _route_namespace(manifest=_manifest(rows=_applied()))
    declaration = _require(namespace, "_fl2va_state_declaration")
    body = {
        "owner_id": OWNER,
        "project_token": PROJECT_TOKEN,
        "guide_toggle": _context(),
    }
    status, payload = declaration(tmp_path, body)
    assert status == 200, payload
    assert payload["changed"] is True
    assert payload["guide_updates"] == [{"guide_id": GUIDE_ID, "authored_frame": 130}]
    assert pe.read_fl2va_record(tmp_path, OWNER).head_revision == 1
