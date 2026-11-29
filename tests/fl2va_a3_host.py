"""The A3 offline browser-to-backend composition host (plan step 16).

What this module is
-------------------
The Python half of the A3 lane: an in-process, loopback-only HTTP host that speaks the two
ComfyUI routes a Review-first submission uses (``POST /prompt`` and ``GET /history/<id>``)
and runs each submission through the **real** backend decision chain.  Nothing here
re-implements the chain: one submission is one ``_extend_enhanced`` call handed the
production seams (scope gate -> FL2VA facts -> lazy scene request -> pre-request authored
schedule validation -> exactly one ``pe.request_proposal`` over the step-04 fake transport
-> post-response validation -> atomic FL2VA-record publication with the resolved indices ->
the admission decision and approval-token comparison -> the step-04 recording renderer that
calls through to the real ``MiniMaxH3Extender._extend_fl2va``).  ``extender.py`` is never
imported (it cannot be outside a ComfyUI install); its definitions are AST-extracted by
``tests/fl2va_host_standin.py``, the same idiom every sibling module uses.

What it publishes
-----------------
Every submission appends one ledger row (the counters the lane asserts): the carrier kind,
the plan state and status the execution returned, the provider-call / renderer-entry /
admission / publication deltas, the committed descriptor's entries with their resolved
``guide_frames``, the conditioner's applied bundle (prompt, frame count, ordered resolved
indices), the render-input names the FL2VA render boundary received, and the request body's
sha256 plus text.  The ledger is served as JSON (``GET /a3/ledger``) so the lane reads
backend truth from the host, never from the page.

What it honestly cannot measure offline
--------------------------------------
* The real provider: the transport is the step-04 fake; the request bytes are real, the
  answer is synthetic.
* Real weights, a GPU, sampling quality: the conditioner and sampler are replaced at their
  own seams (``make_fl2va_conditioning`` / ``_sample_h3``), so a "sample" is a recorded spy
  call, not pixels.
* The browser itself: this module serves the page and the routes, but a page only proves
  something when a real browser loads it; the lane's browser half owns that.
* The working-state declaration route (``POST /h3_extender/enhancement/state``): not served
  here.  The A3 sequence performs no authored edit, so it never sends one; that route is
  covered by the step-05/step-12 oracles.  A request to it is answered ``501`` with a named
  reason, never silently.

Confinement
-----------
The host's only writable area is the run temporary root it is given (the stand-in's
user/cache/temp/profile tree and the generated documents all live under it and are removed
with it).  It reads no environment except one explicitly passed mapping holding the
synthetic provider key, writes no file outside the root, binds ``127.0.0.1`` on an ephemeral
port and spawns no child.  A missing root, a root that is not a directory, or a write that
would resolve outside it is a hard refusal.

Installation
------------
The module is also a CLI the lane spawns as a managed child::

    python tests/fl2va_a3_host.py --port 0 --root <run-temp> [--serve /route=<file> ...]

It announces ``A3_HOST_READY port=<n>`` on stdout once bound and serves until terminated.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import threading
import types
import uuid
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
for _entry in (str(ROOT), str(TESTS_DIR)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import fl2va_fixtures as fx  # noqa: E402
import fl2va_host_standin as hs  # noqa: E402
import prompt_enhancement as pe  # noqa: E402

A3_LANE_VERSION = 1
A3_READY_PREFIX = "A3_HOST_READY port="
A3_CLOSED_PREFIX = "A3_HOST_CLOSED"
LOOPBACK = "127.0.0.1"
OWNER = "7"  # the shipped Review-first template's Extender node id
EXTENDER_CLASS = "MiniMaxH3Extender"
SINK_ID = "h3_prompt_only_sink"
SINK_CLASS = "MiniMaxH3PromptSink"
REQUEST_MARKER = re.compile(r'Request marker: request_id=([^"\\\s]+)')
#: The adapter's handoff members (not render inputs): the dispatch call site's own arguments.
HANDOFF_KEYS = frozenset(
    {
        "owner",
        "clips",
        "active_prompt_pack_signature",
        "prompt_pack_imported",
        "external_prompt_pack",
        "applied_prompts",
        "applied_guide_frames",
        "enhancement_active",
        "resolved_refs",
    }
)
BODY_TEXT_LIMIT = 40_000
DEFAULT_CLIP_IDS = ("clip_1", "clip_2")


class A3HostError(RuntimeError):
    """A named composition-host failure (never a silent skip)."""


class A3ConfinementError(A3HostError):
    """The host was asked to use a path outside its run temporary root."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _within(path, root: Path) -> bool:
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except (ValueError, OSError):
        return False


def _description(guide_count: int, clip_id: str = "") -> str:
    """One legal cue text with exactly ``guide_count`` beat tokens in card order."""
    sentences = [
        "A synthetic beat opens the shot.",
        "The camera eases toward the harbour.",
        "She turns toward the water.",
        "The light breaks over the pier.",
    ]
    subject = f" over {clip_id}" if clip_id else ""
    parts = [f"A synthetic dawn{subject}."]
    for index in range(guide_count):
        parts.append(" ".join([f"[G{index + 1}]", sentences[index % len(sentences)]]))
    return " ".join(parts)


def _answer_entries(roster, guide_frames_by_clip):
    """The canonical ``fl2va-enhancement/1`` entries for one roster (movable indices only)."""
    entries = []
    for clip in roster:
        clip_id = str(clip.get("id") or "")
        # Only a movable (``pe``) row is the model's to place; a Fixed row's authored index
        # is local-only, and an answer that names one is invalid by contract.
        movable = {
            str(row.get("guide_id") or "")
            for row in (clip.get("guides") or ())
            if str(row.get("timing_mode") or "") == "pe"
        }
        frames = {
            guide_id: int(index)
            for guide_id, index in (guide_frames_by_clip.get(clip_id) or {}).items()
            if guide_id in movable
        }
        entries.append(
            {
                "clip_id": clip_id,
                "description": _description(len(clip.get("guides") or ()), clip_id),
                "soundscape": "Synthetic room tone.",
                "music": "",
                "guide_frames": frames,
            }
        )
    return tuple(entries)


class A3Host:
    """One composition host bound to one temporary root.

    The constructor creates the stand-in under ``<root>/host`` and writes only inside it.
    :meth:`start` binds an ephemeral loopback port; :meth:`close` stops the server and
    removes the whole root.
    """

    def __init__(self, root, *, seed="ready", prompt_enhancement=None, extender_source=None):
        self.root = Path(root).resolve()
        if not self.root.exists() or not self.root.is_dir():
            raise A3ConfinementError(
                "the composition host needs an existing run temporary root directory"
            )
        self.seed = str(seed)
        self._closed = False
        self._lock = threading.Lock()
        self._server = None
        self._thread = None
        self._page_bytes = None
        self._static = {}
        self._submissions = []
        self._history = {}
        #: The roster of the submission currently being resolved.  The synthetic answer is
        #: shaped from the submitted clips (its guide_frames name exactly that clip's movable
        #: rows), never from the host fixture, so the page's authored state drives the answer.
        self._submitted = None
        self._prompt_sequence = 0

        # Test-only seams for the lane's mutation self-check: a throwaway copy of the
        # production module or of extender.py, never the delivered file.
        if prompt_enhancement is not None:
            self._install_prompt_enhancement(Path(prompt_enhancement))
        if extender_source is not None:
            source = Path(extender_source).resolve()
            if not source.is_file():
                raise A3HostError("the requested extender source does not exist")
            hs.ROOT = source.parent
            hs._extender_tree.cache_clear()
            hs._fl2va_engine_tree.cache_clear()
            hs.fl2va_engine_symbols.cache_clear()

        self._fixture = {
            "roster": "default",
            "media": "loaded",
            "answer": str(seed) if str(seed) in ("ok", "refused", "invalid", "incomplete") else "ok",
            "fixed_index": 131,
            "interrupt_after_first": False,
        }
        self._interrupt_consumed = False
        self._transport = self._build_transport()
        self._standin = hs.HostStandin(
            self.root / "host",
            owner=OWNER,
            clips=self._roster(),
            transport=self._transport,
        )
        self._bind_render_chain()
        self._assert_confined()

    # -- test-only seams ---------------------------------------------------------------
    @staticmethod
    def _install_prompt_enhancement(path: Path):
        import importlib.util

        if not path.is_file():
            raise A3HostError("the requested prompt_enhancement copy does not exist")
        spec = importlib.util.spec_from_file_location("prompt_enhancement", str(path))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules["prompt_enhancement"] = module
        hs.pe = module

    # -- the synthetic provider answer --------------------------------------------------
    def _build_transport(self):
        return fx.FakeTransport(responder=self._respond)

    def _respond(self, url, headers, body, timeout):
        match = REQUEST_MARKER.search(bytes(body).decode("utf-8", "replace"))
        request_id = match.group(1) if match else ""
        mode = str(self._fixture.get("answer") or "ok")
        if mode == "refused":
            answer = {
                "schema": pe.FL2VA_SCHEMA_ID,
                "status": "refused",
                "request_id": request_id,
                "reason": "content_policy",
            }
            return 200, fx.chat_envelope(
                json.dumps(answer, separators=(",", ":"), sort_keys=True)
            )
        if mode == "invalid":
            return 200, fx.chat_envelope(b"this is not one JSON object")
        if mode == "incomplete":
            content = fx.fl2va_answer(
                self._answer_entries(), request_id=request_id
            ).decode("utf-8")
            envelope = {
                "choices": [
                    {
                        "message": {"content": json.loads(content)["choices"][0]["message"]["content"]},
                        "finish_reason": "length",
                    }
                ]
            }
            return 200, json.dumps(
                envelope, separators=(",", ":"), sort_keys=True
            ).encode("utf-8")
        return 200, fx.fl2va_answer(self._answer_entries(), request_id=request_id)

    # -- the authored roster ------------------------------------------------------------
    def _roster(self):
        media = str(self._fixture.get("media") or "loaded")
        if str(self._fixture.get("roster") or "default") == "composed":
            clip = fx.fl2va_reuse_fixture()["clip"]
            clip["guides"][0]["frame_idx"] = int(self._fixture.get("fixed_index") or 131)
            clip["guides"][1]["frame_idx"] = 176
            clip["guides"][2]["frame_idx"] = 264
            roster = [clip, fx.fl2va_clips("both")[1]]
        else:
            variant = "both" if media == "loaded" else "no_imagery"
            roster = fx.fl2va_clips(variant)
        return json.loads(json.dumps(fx.jsonable_clips(roster)))

    def _guide_frames_by_clip(self):
        """The provider's proposed indices for each clip's movable rows, from the authored
        rows of the submission under resolution (the fixture values when none is in flight)."""
        roster = self._submitted if self._submitted is not None else self._roster()
        frames = {}
        for clip in roster:
            clip_id = str(clip.get("id") or "")
            proposed = {}
            for row in clip.get("guides") or ():
                if str(row.get("timing_mode") or "") != "pe":
                    continue
                guide_id = str(row.get("guide_id") or "")
                try:
                    index = int(row.get("frame_idx"))
                except (TypeError, ValueError):
                    index = 0
                proposed[guide_id] = index if index >= 0 else index + 362
            frames[clip_id] = proposed
        return frames

    def _answer_entries(self):
        roster = self._submitted if self._submitted is not None else self._roster()
        return _answer_entries(roster, self._guide_frames_by_clip())

    # -- the render chain, recorded at its own adapter seam -----------------------------
    def _bind_render_chain(self):
        # The real adapter reaches ``_extend_fl2va`` through the instance, exactly as the
        # node class does; the extracted renderer is a plain function, so the instance is
        # ``self``.  No ``self`` attribute is read by the real body (AST-checked by the
        # step-04 host), so binding it here adds no behaviour.
        instance = self._standin.instance
        instance._extend_fl2va = lambda **kwargs: self._standin.fl2va_renderer(
            instance, **kwargs
        )
        # R1-B7: the renderer stays real.  The wrapper only records the keyword names the
        # dispatch hands the adapter, then calls the real adapter through unchanged.
        self._adapter = _RecordingAdapter(
            self._standin.enhancement["_render_fl2va_enhanced"]
        )
        self._standin.enhancement["_render_fl2va_enhanced"] = self._adapter
        # The interrupted-batch variant: the renderer asks the host between clips.  The
        # stand-in answers False; the A3 lane asks for one genuine interrupt after the first
        # committed clip so a Resume candidate is produced by the real renderer path.
        self._standin.fl2va_namespace["full_batch_interrupt_requested"] = (
            self._interrupt_requested
        )

    def _interrupt_requested(self, owner, mode, *, consume=False):
        if not self._fixture.get("interrupt_after_first"):
            return False
        if self._interrupt_consumed:
            return False
        self._interrupt_consumed = True
        return True

    # -- submission ---------------------------------------------------------------------
    def submit(self, payload, *, prompt_id=None):
        """Run one ``POST /prompt`` body through the real chain; return the history entry."""
        if self._closed:
            raise A3HostError("this composition host is closed")
        node_id, inputs = self._extract_node(payload)
        with self._lock:
            return self._submit_locked(node_id, inputs, prompt_id)

    def _extract_node(self, payload):
        prompt = payload.get("prompt") if isinstance(payload, Mapping) else None
        if not isinstance(prompt, Mapping):
            raise A3HostError("the submission carries no prompt graph")
        for key, node in prompt.items():
            if isinstance(node, Mapping) and node.get("class_type") == EXTENDER_CLASS:
                inputs = node.get("inputs")
                return str(key or OWNER), dict(inputs) if isinstance(inputs, Mapping) else {}
        raise A3HostError("the submitted graph carries no MiniMaxH3Extender node")

    def _clips_from_inputs(self, inputs):
        raw = inputs.get("clips_json")
        try:
            parsed = json.loads(raw) if isinstance(raw, str) and raw.strip() else None
        except ValueError:
            parsed = None
        clips = parsed.get("clips") if isinstance(parsed, Mapping) else None
        if isinstance(clips, list) and clips:
            return json.loads(json.dumps(clips))
        return self._roster()

    def _submit_locked(self, node_id, inputs, prompt_id):
        clips = self._clips_from_inputs(inputs)
        carrier = str(inputs.get("enhancement_approval") or "")
        try:
            parsed_carrier = pe.parse_carrier(carrier)
            carrier_kind = str(parsed_carrier.get("kind") or "")
        except pe.ConfigurationError as exc:
            parsed_carrier = {"kind": "invalid"}
            carrier_kind = "invalid"
            carrier_error = exc.message
        else:
            carrier_error = ""

        # The submitted authored values are authoritative: the browser's fingerprint is
        # computed from exactly what it submits, so the host must never substitute a default
        # for a submitted value (an empty authored value stays empty, and the two recipes
        # then agree).  The stand-in's defaults are used only for an absent member.
        def authored(name, fallback):
            return str(inputs[name]) if name in inputs else str(fallback)

        mode = authored("enhancement_mode", self._standin.mode)
        generation_mode = authored("generation_mode", self._standin.generation_mode)
        run_mode = authored("run_mode", "full_batch")
        motion_context = bool(inputs.get("motion_context") or False)
        brief = authored("scene_brief", self._standin.brief)
        system_prompt = authored("enhancement_system_prompt", self._standin.system_prompt)
        model = authored("enhancement_model", self._standin.model)
        prompt_id = str(prompt_id or uuid.uuid4().hex)

        self._submitted = clips
        cache_root = self._standin.cache_root
        record_path = pe.fl2va_record_path(cache_root, self._standin.owner)
        before_bytes = record_path.read_bytes() if record_path.exists() else b""
        before_record = pe.read_fl2va_record(cache_root, self._standin.owner)
        before = self._counters()

        if carrier_error:
            # A malformed carrier is a bounded configuration refusal: nothing runs.
            ledger_row = self._row(
                prompt_id,
                carrier_kind="invalid",
                outcome_error=carrier_error,
                status="error",
                plan_state="",
                before=before,
                after=before,
                before_bytes=before_bytes,
                after_bytes=before_bytes,
                before_record=before_record,
                after_record=before_record,
                clips=clips,
                render_inputs=(),
            )
        else:
            outcome = self._standin.run(
                approval=carrier,
                mode=mode,
                generation_mode=generation_mode,
                motion_context=motion_context,
                run_mode=run_mode,
                brief=brief,
                system_prompt=system_prompt,
                model=model,
                clips=clips,
                transport=self._transport,
                expect_dispatch=False,
            )
            after_bytes = record_path.read_bytes() if record_path.exists() else b""
            after_record = pe.read_fl2va_record(cache_root, self._standin.owner)
            after = self._counters()
            ledger_row = self._row(
                prompt_id,
                carrier_kind=carrier_kind,
                outcome_kind=(
                    "render"
                    if after["renderer_entries"] > before["renderer_entries"]
                    else outcome.kind
                ),
                outcome_error=outcome.error,
                status=str(
                    outcome.state.get("enhancement_status") or outcome.status or ""
                ),
                plan_state=str(outcome.state.get("plan_state") or ""),
                before=before,
                after=after,
                before_bytes=before_bytes,
                after_bytes=after_bytes,
                before_record=before_record,
                after_record=after_record,
                clips=clips,
                render_inputs=self._last_render_inputs(before),
                state=outcome.state,
            )

        self._submissions.append(ledger_row)
        state = ledger_row.get("state") or {}
        self._history[prompt_id] = {
            "prompt": [[node_id, EXTENDER_CLASS, inputs, {}, []]],
            "outputs": {
                node_id: {"h3_extender_state": [json.loads(json.dumps(state, default=str))]}
            },
            "status": {"status_str": "success", "completed": True, "messages": []},
        }
        return ledger_row

    def _row(
        self,
        prompt_id,
        *,
        carrier_kind,
        outcome_kind="",
        outcome_error="",
        status="",
        plan_state="",
        before,
        after,
        before_bytes,
        after_bytes,
        before_record,
        after_record,
        clips,
        render_inputs,
        state=None,
    ):
        head_before = 0 if before_record is None else int(before_record.head_revision)
        head_after = 0 if after_record is None else int(after_record.head_revision)
        identity_before = "" if before_record is None else str(before_record.record_identity)
        identity_after = "" if after_record is None else str(after_record.record_identity)
        generation = 0 if after_record is None else int(after_record.approval_generation)
        identity = "" if after_record is None else str(after_record.record_identity)
        calls = self._transport.calls
        last_request = calls[-1] if calls else None
        descriptor = []
        if after_record is not None:
            for entry in after_record.entries:
                descriptor.append(
                    {
                        "clip_id": str(entry.clip_id),
                        "prompt": str(entry.prompt),
                        "frame_count": int(entry.frame_count),
                        "guide_frames": {
                            str(guide_id): int(index)
                            for guide_id, index in (entry.guide_frames or ())
                        },
                    }
                )
        row = {
            "index": len(self._submissions),
            "prompt_id": prompt_id,
            "carrier_kind": carrier_kind,
            "kind": outcome_kind,
            "status": status,
            "plan_state": plan_state,
            "error": outcome_error,
            "provider_calls": after["provider_calls"] - before["provider_calls"],
            "renderer_entries": after["renderer_entries"] - before["renderer_entries"],
            "admissions": 1 if outcome_kind == "render" else 0,
            "publications": (
                1
                if identity_after and identity_after != identity_before
                else 0
            ),
            "record_changed": after_bytes != before_bytes,
            "head_revision": head_after,
            "approval_generation": generation,
            "record_identity": identity,
            "clip_ids": [str(clip.get("id") or "") for clip in clips],
            "render_inputs_used": sorted(render_inputs),
            "applied_bundle": self._bundle_since(before, descriptor, clips),
            "committed_descriptor": descriptor,
            "sampler_calls": after["sampler_calls"] - before["sampler_calls"],
            "conditioner_calls": after["conditioner_calls"] - before["conditioner_calls"],
            "request": (
                None
                if last_request is None
                else {
                    "url": str(last_request.url),
                    "body_sha256": _sha256(bytes(last_request.body)),
                    "body_text": bytes(last_request.body).decode("utf-8", "replace")[
                        :BODY_TEXT_LIMIT
                    ],
                }
            ),
            "state": dict(state or {}),
        }
        return row

    def _last_render_inputs(self, before):
        records = self._adapter.records
        if len(records) <= before["renderer_entries"]:
            return ()
        return tuple(
            name for name in records[-1]["keywords"] if name not in HANDOFF_KEYS
        )

    def _bundle_since(self, before, descriptor, roster):
        """The conditioning calls this submission made, with the clip each one belongs to.

        The renderer iterates clips in authored order but only conditions the clips the
        computed decision did not reuse, so a positional mapping would be wrong.  The
        committed descriptor carries each clip's composed text; a call is attributed to the
        clip whose committed text it conditioned on, with a positional fallback for an
        identical-text roster.
        """
        calls = self._standin.conditioner.calls[before["conditioner_calls"] :]
        by_prompt = {}
        for row in descriptor:
            text = str(row.get("prompt") or "")
            if text:
                by_prompt.setdefault(text, []).append(str(row["clip_id"]))
        bundle = []
        for index, call in enumerate(calls):
            candidates = by_prompt.get(str(call.prompt)) or []
            clip_id = candidates.pop(0) if candidates else ""
            if not clip_id:
                clip_id = str(roster[index].get("id") or "") if index < len(roster) else ""
            bundle.append(
                {
                    "clip_id": clip_id,
                    "prompt": str(call.prompt),
                    "frame_count": int(call.frame_count),
                    "guide_indices": [int(value) for value in call.guide_indices],
                    "first_present": bool(call.first_present),
                    "last_present": bool(call.last_present),
                }
            )
        return bundle

    # -- counters / authored view -------------------------------------------------------
    def _counters(self):
        record = pe.read_fl2va_record(self._standin.cache_root, self._standin.owner)
        return {
            "provider_calls": len(self._transport.calls),
            "renderer_entries": len(self._adapter.records),
            "admissions": sum(1 for row in self._submissions if row["admissions"]),
            "publications": sum(1 for row in self._submissions if row["publications"]),
            "head_revision": 0 if record is None else int(record.head_revision),
            "approval_generation": 0 if record is None else int(record.approval_generation),
            "sampler_calls": len(self._standin.sampler.calls),
            "conditioner_calls": len(self._standin.conditioner.calls),
            "transport_calls": len(self._transport.calls),
        }

    def ledger(self):
        counters = self._counters()
        counters["approval_generations"] = [
            int(row["approval_generation"]) for row in self._submissions if row["publications"]
        ]
        record = pe.read_fl2va_record(self._standin.cache_root, self._standin.owner)
        descriptor = []
        if record is not None:
            for entry in record.entries:
                descriptor.append(
                    {
                        "clip_id": str(entry.clip_id),
                        "prompt": str(entry.prompt),
                        "frame_count": int(entry.frame_count),
                        "guide_frames": {
                            str(guide_id): int(index)
                            for guide_id, index in (entry.guide_frames or ())
                        },
                    }
                )
        return {
            "lane_version": A3_LANE_VERSION,
            "owner": str(self._standin.owner),
            "modes": {
                "generation_mode": self._standin.generation_mode,
                "enhancement_mode": self._standin.mode,
            },
            "fixture": dict(self._fixture),
            "submissions": [json.loads(json.dumps(row, default=str)) for row in self._submissions],
            "counters": counters,
            "committed_descriptor": descriptor,
            "render_inputs_used": {
                "per_step": [
                    {"step": row["index"], "names": list(row["render_inputs_used"])}
                    for row in self._submissions
                ]
            },
            # The host's provider boundary is an explicitly passed mapping carrying only the
            # synthetic key; the child process's own environment is not read at all (the lane
            # asserts the child was spawned without a credential).
            "provider_env_keys": sorted(self._standin.environment),
            "record": {
                "exists": pe.fl2va_record_path(
                    self._standin.cache_root, self._standin.owner
                ).exists(),
                "sha256": self._record_sha(),
                "identity": "" if record is None else str(record.record_identity),
            },
        }

    def _record_sha(self):
        path = pe.fl2va_record_path(self._standin.cache_root, self._standin.owner)
        if not path.exists():
            return ""
        return _sha256(path.read_bytes())

    def authored(self):
        clips = self._roster()
        facts = self._standin.enhancement["_enhancement_fl2va_facts"](
            clips=clips,
            refs=(),
            ref_videos=(),
            ref_video_audios=(),
            local_picture_slots=(),
            standalone_audio_plan=None,
            assignments=[],
        )
        authored = self._standin.enhancement["_enhancement_fl2va_authored_inputs"](
            mode=self._standin.mode,
            brief=self._standin.brief,
            system_prompt=self._standin.system_prompt,
            model=self._standin.model,
            clips=clips,
            facts=facts,
        )
        record = pe.read_fl2va_record(self._standin.cache_root, self._standin.owner)
        return {
            "owner": str(self._standin.owner),
            "roster": clips,
            # The full state envelope the frontend serializes (a bare ``{"clips": ...}`` is
            # not the product's state shape and the frontend would mint a default clip).
            "clips_json": json.dumps(
                {
                    "version": 2,
                    "generation_mode": self._standin.generation_mode,
                    "motion_context": False,
                    "causal_lineage": [str(clip.get("id") or "") for clip in clips],
                    "clips": clips,
                },
                sort_keys=True,
            ),
            "brief": self._standin.brief,
            "system_prompt": self._standin.system_prompt,
            "model": self._standin.model,
            "mode": self._standin.mode,
            "generation_mode": self._standin.generation_mode,
            "fingerprint": pe.fl2va_input_fingerprint(**authored),
            "revision": 0 if record is None else int(record.head_revision),
            "approval_token": "" if record is None else pe.fl2va_approval_token(record),
            "frame_counts": {
                str(clip_id): int(timing["frame_count"])
                for clip_id, timing in (authored.get("timing") or {}).items()
            },
        }

    def carrier(self, kind="prepare", nonce=None):
        view = self.authored()
        payload = {
            "kind": str(kind),
            "scope": "all",
            "nonce": str(nonce or uuid.uuid4().hex),
            "revision": int(view["revision"]),
            "fingerprint": str(view["fingerprint"]),
        }
        if str(kind) == "auto":
            payload = {
                "kind": "auto",
                "token": payload["nonce"],
                "revision": payload["revision"],
                "fingerprint": payload["fingerprint"],
            }
        return payload

    def approval_carrier(self):
        view = self.authored()
        if not view["approval_token"]:
            raise A3HostError("no current proposal to approve; run a prepare first")
        return view["approval_token"]

    # -- fixture control (lane orchestration, never the page) ---------------------------
    def configure(self, body):
        allowed = {"roster", "media", "answer", "fixed_index", "interrupt_after_first"}
        unknown = set(body or ()) - allowed
        if unknown:
            raise A3HostError(f"unknown fixture key(s): {sorted(unknown)}")
        if "roster" in body and str(body["roster"]) not in ("default", "composed"):
            raise A3HostError("the fixture roster must be 'default' or 'composed'")
        if "media" in body and str(body["media"]) not in ("loaded", "empty"):
            raise A3HostError("the fixture media must be 'loaded' or 'empty'")
        if "answer" in body and str(body["answer"]) not in (
            "ok",
            "refused",
            "invalid",
            "incomplete",
        ):
            raise A3HostError("the fixture answer must be ok, refused, invalid or incomplete")
        for key, value in (body or {}).items():
            if key == "fixed_index":
                self._fixture[key] = int(value)
            elif key == "interrupt_after_first":
                self._fixture[key] = bool(value)
                self._interrupt_consumed = False
            else:
                self._fixture[key] = str(value)
        # The stand-in's clip roster follows the fixture so a render's fallback state and
        # the page's authored view agree with what the submissions carry.
        self._standin.clips = self._roster()
        return {"fixture": dict(self._fixture), "roster": self._roster()}

    # -- HTTP ---------------------------------------------------------------------------
    def describe(self):
        return {
            "profile": "fl2va-a3-composition-host",
            "lane_version": A3_LANE_VERSION,
            "root": str(self.root),
            "owner": str(self._standin.owner),
            "routes": sorted(self._static),
            "page": self._page_bytes is not None,
        }

    def set_page(self, data: bytes):
        self._page_bytes = bytes(data)

    def add_static(self, route, path):
        target = Path(path).resolve()
        if not target.is_file():
            raise A3HostError(f"the requested static file does not exist: {target.name}")
        self._static[str(route)] = target.read_bytes()

    def start(self):
        handler = type("_BoundA3Handler", (_A3RequestHandler,), {"host": self})
        self._server = ThreadingHTTPServer((LOOPBACK, 0), handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever, name="fl2va-a3-host", daemon=True
        )
        self._thread.start()
        return self.url

    @property
    def url(self):
        if self._server is None:
            raise A3HostError("call start() before reading the URL")
        host, port = self._server.server_address[:2]
        return f"http://{host}:{int(port)}/"

    def close(self):
        if self._closed:
            return None
        self._closed = True
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None
        self._assert_confined()
        self._standin.close()
        host_root = self.root / "host"
        try:
            host_root.rmdir()
        except OSError:
            pass
        return None

    def _assert_confined(self):
        for path in (self._standin.root, self._standin.roots.user):
            if not _within(path, self.root):
                raise A3ConfinementError(
                    "the composition host created a path outside its run temporary root"
                )
        if set(self._standin.environment) != {pe.API_KEY_ENV}:
            raise A3ConfinementError(
                "the composition host's environment mapping must carry only the synthetic key"
            )

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()
        return False


class _RecordingAdapter:
    """Records the adapter call's keyword names, then calls the real adapter through."""

    def __init__(self, adapter):
        self.adapter = adapter
        self.records = []

    def __call__(self, extender_instance, **kwargs):
        self.records.append({"keywords": tuple(sorted(kwargs)), "call_through": True})
        return self.adapter(extender_instance, **kwargs)


def _shutdown_and_exit(host):
    """Finish the in-flight response, clean the run root, then end the process."""
    try:
        host.close()
    finally:
        os._exit(0)


class _A3RequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    host = None  # type: A3Host

    # -- plumbing -----------------------------------------------------------------------
    def log_message(self, *args):
        return None

    def _json(self, status, payload):
        body = json.dumps(payload, default=str, sort_keys=True).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _bytes(self, status, data, content_type):
        self.send_response(int(status))
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            payload = json.loads(raw.decode("utf-8"))
        except ValueError:
            return {}
        return payload

    def _route(self):
        path = self.path.split("?", 1)[0]
        if path.startswith("/api/"):
            path = path[len("/api") :]
        return path

    # -- routes -------------------------------------------------------------------------
    def do_GET(self):  # noqa: N802 - the stdlib handler name
        route = self._route()
        host = self.host
        if route in ("/", "/index.html"):
            if host._page_bytes is None:
                self._json(404, {"error": "no page configured"})
                return
            self._bytes(200, host._page_bytes, "text/html; charset=utf-8")
            return
        if route in host._static:
            name = route.rsplit(".", 1)[-1]
            content_type = {
                "js": "text/javascript; charset=utf-8",
                "mjs": "text/javascript; charset=utf-8",
                "json": "application/json",
                "css": "text/css; charset=utf-8",
                "html": "text/html; charset=utf-8",
            }.get(name, "application/octet-stream")
            self._bytes(200, host._static[route], content_type)
            return
        if route == "/healthz":
            self._json(200, {"ok": True, "host": "fl2va-a3"})
            return
        if route == "/a3/ledger":
            self._json(200, host.ledger())
            return
        if route == "/a3/authored":
            self._json(200, host.authored())
            return
        if route == "/a3/describe":
            self._json(200, host.describe())
            return
        if route == "/queue":
            self._json(200, {"queue_running": [], "queue_pending": []})
            return
        if route.startswith("/history/"):
            key = route[len("/history/") :]
            entry = host._history.get(key)
            self._json(200, {key: entry} if entry is not None else {})
            return
        if route.startswith("/a3/history/"):
            key = route[len("/a3/history/") :]
            self._json(200, {"prompt_id": key, "entry": host._history.get(key)})
            return
        self._json(404, {"error": "unknown route", "route": route})

    def do_POST(self):  # noqa: N802 - the stdlib handler name
        route = self._route()
        host = self.host
        if route in ("/prompt", "/a3/prompt"):
            body = self._read_body()
            try:
                row = host.submit(body, prompt_id=body.get("prompt_id") if isinstance(body, Mapping) else None)
            except A3HostError as exc:
                self._json(400, {"error": str(exc), "node_errors": {}})
                return
            self._json(
                200,
                {
                    "prompt_id": row["prompt_id"],
                    "number": len(host._submissions),
                    "node_errors": {},
                    "a3": {
                        "status": row["status"],
                        "plan_state": row["plan_state"],
                        "carrier_kind": row["carrier_kind"],
                    },
                },
            )
            return
        if route == "/a3/fixture":
            try:
                self._json(200, host.configure(self._read_body()))
            except A3HostError as exc:
                self._json(400, {"error": str(exc)})
            return
        if route == "/a3/carrier":
            body = self._read_body()
            try:
                payload = host.carrier(
                    str(body.get("kind") or "prepare"), body.get("nonce")
                )
            except A3HostError as exc:
                self._json(400, {"error": str(exc)})
                return
            self._json(200, {"carrier": json.dumps(payload, sort_keys=True), "members": payload})
            return
        if route == "/a3/shutdown":
            # A graceful stop: the host removes its own roots, then the process exits.  The
            # lane asks for this first so the child's stand-in tree is cleaned instead of
            # abandoned by a hard kill.
            self._json(200, {"ok": True, "shutdown": True})
            threading.Thread(
                target=_shutdown_and_exit, args=(self.host,), daemon=True
            ).start()
            return
        if route == "/h3_extender/enhancement/state":
            # The A3 sequence performs no authored edit, so it never sends a declaration.
            # This route is deliberately not served by the composition host; the named
            # reason is returned instead of an emulated acceptance.
            self._json(
                501,
                {
                    "ok": False,
                    "reason": "a3_host_does_not_serve_the_declaration_route",
                    "detail": "the working-state declaration channel is covered by steps 05/12",
                },
            )
            return
        self._json(404, {"error": "unknown route", "route": route})


def serve_a3(root, *, seed="ready", page=None, static=None, prompt_enhancement=None,
             extender_source=None):
    """Build (and start) one composition host on an ephemeral loopback port."""
    host = A3Host(
        root,
        seed=seed,
        prompt_enhancement=prompt_enhancement,
        extender_source=extender_source,
    )
    if page is not None:
        host.set_page(Path(page).read_bytes())
    for route, path in (static or {}).items():
        host.add_static(route, path)
    host.start()
    return host


def main(argv=None):
    parser = argparse.ArgumentParser(description="A3 offline composition host")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--root", required=True)
    parser.add_argument("--seed", default="ready")
    parser.add_argument("--page", default=None)
    parser.add_argument("--serve", action="append", default=[])
    parser.add_argument("--prompt-enhancement", default=None)
    parser.add_argument("--extender-source", default=None)
    args = parser.parse_args(argv)

    static = {}
    for item in args.serve:
        if "=" not in item:
            parser.error("each --serve value must be ROUTE=PATH")
        route, _, path = item.partition("=")
        static[route] = path

    try:
        host = serve_a3(
            args.root,
            seed=args.seed,
            page=args.page,
            static=static,
            prompt_enhancement=args.prompt_enhancement,
            extender_source=args.extender_source,
        )
    except A3HostError as exc:
        print(f"A3_HOST_FAILED {exc}", flush=True)
        return 2
    print(f"{A3_READY_PREFIX}{host.url.rstrip('/').rsplit(':', 1)[1]}", flush=True)
    try:
        while True:
            threading.Event().wait(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        host.close()
        print(A3_CLOSED_PREFIX, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
