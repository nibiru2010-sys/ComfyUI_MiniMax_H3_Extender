"""Synthetic, host-free fixtures for the FL2VA oracles (A1/A5/A7) and the A3 lane.

This module is test infrastructure only.  It imports ``prompt_enhancement`` (the
stdlib-only contract module) and nothing else from the product: no ``extender``, no
``fl2va_engine``, no ``torch``/``comfy``, no network, no subprocess, no GPU, no weights
and no user content.  Identities, images and records are generated in-process from
synthetic bytes, and importing this module creates no file.

Two namespaces that must never be confused live here, side by side and separately
tested (see ``tests/test_fl2va_fixtures.py``):

* **durations** - ``ALIGNMENT_VECTORS``/``CLIP_DURATIONS``/``EXPECTED_FRAME_COUNTS``.
  The alignment rule is ``max(5, int(round(seconds * 24)))`` then up-align until
  ``frames % 17 == 5`` (``extender.py:241-254``).  ``4.75 s`` is a *duration* that
  aligns to 124, not to 114; ``11.00 s`` aligns to 277, not to 264.  ``0.9375 s``
  multiplies to exactly 22.5, which Python rounds half-to-even to 22 while a naive
  ``Math.round`` would take to 23 and then 39.
* **guide frame indices** - ``EXPECTED_GUIDE_FRAMES``/``GUIDE_SECONDS``.  A guide
  index is an integer inside one clip's aligned length; its presentation timestamp is
  ``index / 24``.  ``4.75`` and ``11.00`` are the timestamps **of** indices 114 and
  264.  A row's ``frame_idx`` is never a duration and a duration is never an index.

Canonical two-clip roster: clip 1 at 15.0 s (362 frames, interior 1..360) and clip 2 at
8.0 s (192 frames, interior 1..190).  Image ``A`` is simultaneously clip 1's First
anchor, clip 1's Last anchor, clip 1's Fixed guide and clip 2's Last anchor, so the A1
dedup/ordinal oracles get four authored occurrences of one content identity from one
builder; ``B`` and ``C`` are the movable guides.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import prompt_enhancement as pe  # noqa: E402


# --------------------------------------------------------------------------------------
# durations: the aligned integer authority, kept apart from the guide-index namespace
# --------------------------------------------------------------------------------------
FPS = 24
ALIGNED_FRAME_MODULUS = 17
ALIGNED_FRAME_REMAINDER = 5
GUIDE_GAP_FRAMES = 17

CLIP_DURATIONS = {"clip_1": 15.0, "clip_2": 8.0}

#: ``(duration_seconds, aligned_frame_count)``.  The matrix is deliberately trapped:
#: 4.75 -> 124 (not 114) and 11.00 -> 277 (not 264) are *durations*; 15.00 and 15.01
#: are the equal-aligned pair that exposes a raw-seconds display; 0.9375 is the
#: half-to-even rounding boundary.
ALIGNMENT_VECTORS = (
    (15.0, 362),
    (15.01, 362),
    (8.0, 192),
    (5.0, 124),
    (4.75, 124),
    (11.0, 277),
    (0.9375, 22),
)

#: The two-clip fixture's aligned lengths (``clip_1`` = 15.0 s, ``clip_2`` = 8.0 s).
EXPECTED_FRAME_COUNTS = {"clip_1": 362, "clip_2": 192}

PLAYBACK_SECONDS = {"clip_1": 15.08, "clip_2": 8.00}
LAST_FRAME_SECONDS = {"clip_1": 15.04, "clip_2": 7.96}

# --------------------------------------------------------------------------------------
# guide frame INDICES (inside one clip), with their index/24 presentation timestamps
# --------------------------------------------------------------------------------------
EXPECTED_GUIDE_FRAMES = {
    "clip_1": {"fixed": 114, "movable": (131, 264)},
    "clip_2": {"fixed": 60, "movable": (96,)},
}

#: index -> ``round(index / 24, 2)``.  ``132`` is the A2/A5 proposed/pinned neighbour.
GUIDE_SECONDS = {114: 4.75, 131: 5.46, 132: 5.50, 264: 11.00, 60: 2.50, 96: 4.00}

#: The A1 First/Last/guide permutations, all produced by :func:`fl2va_clips`.
IMAGERY_VARIANTS = (
    "both",
    "first_only",
    "last_only",
    "none",
    "guides_only",
    "zero_guides",
    "no_imagery",
)

#: A5 reuse-fixture text and seed (constant so a stored descriptor can carry them).
REUSE_TEXT = "T"
REUSE_SEED = 2025

#: The FL2VA response/request schema id, mirrored for synthetic provider answers.
FL2VA_SCHEMA_ID = "fl2va-enhancement/1"

#: Header value recorded in place of any credential-bearing header.
REDACTED = "[redacted]"

_CREDENTIAL_HEADERS = frozenset({"authorization", "x-api-key", "api-key", "proxy-authorization"})

_UNSET = object()


# --------------------------------------------------------------------------------------
# synthetic images: an opaque content identity, never a path
# --------------------------------------------------------------------------------------
class ImageDescriptor(Mapping):
    """A descriptor-shaped mapping carrying only an opaque content identity.

    The mapping form is JSON-serializable (``id``/``name``/``mime``/``size_bytes``) so
    it round-trips through a generated workflow; the synthetic bytes live on the
    ``data`` attribute for building request payloads and are never serialized, and no
    filesystem path appears anywhere.
    """

    __slots__ = ("_name", "_asset_id", "_mime", "_data")

    def __init__(self, name, data, *, mime="image/png"):
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError("a synthetic image descriptor needs bytes, not a path or text")
        raw = bytes(data)
        self._name = str(name)
        self._mime = str(mime) or "image/png"
        self._data = raw
        self._asset_id = hashlib.sha256(raw).hexdigest()

    # -- identity ---------------------------------------------------------------------
    @property
    def asset_id(self):
        return self._asset_id

    @property
    def sha256(self):
        return self._asset_id

    @property
    def name(self):
        return self._name

    @property
    def mime(self):
        return self._mime

    @property
    def data(self):
        return self._data

    @property
    def size_bytes(self):
        return len(self._data)

    def as_mapping(self):
        """The path-free, JSON-serializable descriptor form."""
        return {
            "id": self._asset_id,
            "name": self._name,
            "mime": self._mime,
            "size_bytes": len(self._data),
        }

    # -- mapping behaviour ------------------------------------------------------------
    def __getitem__(self, key):
        return self.as_mapping()[key]

    def __iter__(self):
        return iter(("id", "name", "mime", "size_bytes"))

    def __len__(self):
        return 4

    def __eq__(self, other):
        if isinstance(other, ImageDescriptor):
            return self._asset_id == other._asset_id
        if isinstance(other, Mapping):
            return other.get("id") == self._asset_id
        return NotImplemented

    def __hash__(self):
        return hash(self._asset_id)

    def __repr__(self):
        return f"<ImageDescriptor {self._name} sha256:{self._asset_id[:12]}>"


def image_descriptor(name, data, *, mime="image/png"):
    """One synthetic image descriptor: an opaque sha256 identity over the given bytes."""
    return ImageDescriptor(name, data, mime=mime)


def _synthetic_payload(name):
    """Deterministic PNG-like synthetic bytes; no real image and no user content."""
    return b"\x89PNG\r\n\x1a\n" + b"FL2VA-SYNTHETIC-" + name.encode("ascii") + b"\x00" * 16


#: The roster: ``A`` is the shared identity, ``B``/``C`` are the movable guides.
SYNTHETIC_IMAGES = {
    "A": image_descriptor("A", _synthetic_payload("A")),
    "B": image_descriptor("B", _synthetic_payload("B")),
    "C": image_descriptor("C", _synthetic_payload("C")),
}

#: The synthetic provider credential used by the in-process stand-in host.  It is not a
#: secret, it is generated in-process, and it must never reach a test record or report.
SYNTHETIC_CREDENTIAL = "synthetic-standin-credential-never-real"


# --------------------------------------------------------------------------------------
# the two-clip First/Last/guide roster
# --------------------------------------------------------------------------------------
_GUIDE_IDS = ("g1", "g2", "g3")

_CLIP_PROMPTS = {
    "clip_1": "A synthetic opening beat for clip one.",
    "clip_2": "A synthetic middle beat for clip two.",
}

_CLIP_NAMES = {"clip_1": "Opening", "clip_2": "Middle"}

_CLIP_SEEDS = {"clip_1": 11, "clip_2": 22}

#: Per-clip guide images: the Fixed row's image and the movable rows' images in order.
_GUIDE_IMAGES = {
    "clip_1": {"fixed": "A", "movable": ("B", "C")},
    "clip_2": {"fixed": "B", "movable": ("C",)},
}


def _empty_local_refs():
    return {"version": 1, "images": [], "videos": [], "audios": []}


def _guide_row(guide_id, image, frame_idx, timing_mode):
    return {
        "guide_id": guide_id,
        "frame": image,
        "frame_idx": int(frame_idx),
        "timing_mode": timing_mode,
    }


def _clip_guides(clip_id):
    """The modern-shape guide rows of one clip, in card order."""
    rows = EXPECTED_GUIDE_FRAMES[clip_id]
    images = _GUIDE_IMAGES[clip_id]
    guides = [
        _guide_row(_GUIDE_IDS[0], SYNTHETIC_IMAGES[images["fixed"]], rows["fixed"], "fixed")
    ]
    for guide_id, frame_idx, image_name in zip(
        _GUIDE_IDS[1:], rows["movable"], images["movable"]
    ):
        guides.append(
            _guide_row(guide_id, SYNTHETIC_IMAGES[image_name], frame_idx, "pe")
        )
    return guides


def _clip_payload(clip_id, *, first_frame, last_frame, guides, prompt=None, seed=None):
    return {
        "id": clip_id,
        "name": _CLIP_NAMES[clip_id],
        "prompt": _CLIP_PROMPTS[clip_id] if prompt is None else prompt,
        "seed": _CLIP_SEEDS[clip_id] if seed is None else seed,
        "seed_mode": "randomize",
        "duration": CLIP_DURATIONS[clip_id],
        "validated": False,
        "color_adjustment": {},
        "loras": [],
        "local_refs": _empty_local_refs(),
        "first_frame": first_frame,
        "last_frame": last_frame,
        "guides": guides,
        "guide_schema": 2,
        "first_source": "manual",
    }


_ENDPOINTS = {
    "both": (True, True),
    "first_only": (True, False),
    "last_only": (False, True),
    "none": (False, False),
    "guides_only": (False, False),
    "zero_guides": (True, True),
    "no_imagery": (False, False),
}

_GUIDES_PRESENT = {
    "both": True,
    "first_only": True,
    "last_only": True,
    "none": True,
    "guides_only": True,
    "zero_guides": False,
    "no_imagery": False,
}


def fl2va_clips(imagery="both", *, second_clip="last_only"):
    """The canonical two-clip clip payload list.

    ``imagery`` selects clip 1's endpoint/guide variant from :data:`IMAGERY_VARIANTS`
    (``none``/``guides_only`` are the A1 "neither" spelling: no endpoints, guides
    present).  ``second_clip`` keeps clip 2 Last-anchored by default so the canonical
    roster presents image ``A`` as clip 1's First, clip 1's Last, a clip 1 guide and
    clip 2's Last.  Every payload is a fresh deep-enough copy: mutating one call's rows
    never changes a later call's.
    """
    if imagery not in _ENDPOINTS:
        raise ValueError(
            f"unknown imagery variant {imagery!r}; expected one of {IMAGERY_VARIANTS}"
        )
    if second_clip not in ("last_only", "both", "none"):
        raise ValueError("second_clip must be 'last_only', 'both' or 'none'")
    first_present, last_present = _ENDPOINTS[imagery]
    guides_present = _GUIDES_PRESENT[imagery]
    no_endpoints = imagery in ("none", "guides_only", "no_imagery")
    shared = SYNTHETIC_IMAGES["A"]

    clip_1 = _clip_payload(
        "clip_1",
        first_frame=shared if first_present else None,
        last_frame=shared if last_present else None,
        guides=[dict(row) for row in _clip_guides("clip_1")] if guides_present else [],
    )

    second_first = second_clip == "both" and not no_endpoints
    second_last = second_clip in ("last_only", "both") and not no_endpoints
    clip_2 = _clip_payload(
        "clip_2",
        first_frame=shared if second_first else None,
        last_frame=shared if second_last else None,
        guides=[dict(row) for row in _clip_guides("clip_2")] if guides_present else [],
    )
    return [clip_1, clip_2]


def fl2va_reuse_fixture():
    """The A5 reuse fixture: the 362-frame clip, Fixed 114 and movable 131/264.

    Returns ``{"clip": <payload>, "frame_count": 362, "text": "T", "seed": 2025,
    "guide_images": {...}}`` so later steps never re-derive the A5 identities.
    """
    clip = _clip_payload(
        "clip_1",
        first_frame=SYNTHETIC_IMAGES["A"],
        last_frame=SYNTHETIC_IMAGES["A"],
        guides=[dict(row) for row in _clip_guides("clip_1")],
        prompt=REUSE_TEXT,
        seed=REUSE_SEED,
    )
    return {
        "clip": clip,
        "frame_count": EXPECTED_FRAME_COUNTS["clip_1"],
        "text": REUSE_TEXT,
        "seed": REUSE_SEED,
        "guide_images": {
            "fixed": SYNTHETIC_IMAGES["A"],
            "movable": (SYNTHETIC_IMAGES["B"], SYNTHETIC_IMAGES["C"]),
        },
    }


def _descriptor_identity(descriptor):
    if descriptor is None:
        return None
    if isinstance(descriptor, Mapping):
        return str(descriptor.get("id") or "") or None
    identity = getattr(descriptor, "asset_id", None)
    return str(identity) if identity else None


def descriptor_roles(clips):
    """``content identity -> (role, ...)`` in payload order (the A1 ordinal material)."""
    roles = {}
    for clip in clips or ():
        clip_id = str(clip.get("id") or "")
        entries = [("first", clip.get("first_frame")), ("last", clip.get("last_frame"))]
        entries.extend(
            (f"guide.{row.get('guide_id')}", row.get("frame"))
            for row in (clip.get("guides") or ())
            if isinstance(row, Mapping)
        )
        for role, descriptor in entries:
            identity = _descriptor_identity(descriptor)
            if identity:
                roles.setdefault(identity, []).append(f"{clip_id}.{role}")
    return {identity: tuple(values) for identity, values in roles.items()}


def distinct_identities(clips):
    """The ordered, deduplicated attachment identities of a clip roster.

    Order is role order (per clip: First, Last, guides in card order), so the result is
    exactly what A1's "attach once while each clip keeps its native ordinals" asserts.
    """
    seen = []
    for clip in clips or ():
        entries = [clip.get("first_frame"), clip.get("last_frame")]
        entries.extend(row.get("frame") for row in (clip.get("guides") or ()))
        for descriptor in entries:
            identity = _descriptor_identity(descriptor)
            if identity and identity not in seen:
                seen.append(identity)
    return tuple(seen)


def jsonable_clips(clips):
    """A JSON-safe copy of a roster (descriptors become their path-free mapping form)."""
    payload = []
    for clip in clips or ():
        copy = dict(clip)
        for key in ("first_frame", "last_frame"):
            descriptor = copy.get(key)
            if isinstance(descriptor, ImageDescriptor):
                copy[key] = descriptor.as_mapping()
        rows = []
        for row in copy.get("guides") or ():
            row_copy = dict(row)
            descriptor = row_copy.get("frame")
            if isinstance(descriptor, ImageDescriptor):
                row_copy["frame"] = descriptor.as_mapping()
            rows.append(row_copy)
        copy["guides"] = rows
        payload.append(copy)
    return payload


# --------------------------------------------------------------------------------------
# the provider boundary: one plain recording callable, never egress
# --------------------------------------------------------------------------------------
@dataclass
class TransportCall:
    """One recorded transport call; the credential-bearing headers are redacted."""

    url: str
    headers: Mapping
    body: bytes
    timeout: float
    paused: bool = False
    delivered: bool = False


def _redact_headers(headers):
    redacted = {}
    for key, value in dict(headers or {}).items():
        redacted[str(key)] = REDACTED if str(key).lower() in _CREDENTIAL_HEADERS else value
    return redacted


class FakeTransport:
    """The single permitted external-boundary fake: records, answers, pauses or raises.

    The callable matches the injected-transport contract ``sender(url, headers, body,
    timeout) -> (status, bytes)`` used by :func:`prompt_enhancement.request_proposal`.
    It performs no I/O at all.  While paused it records the call and returns ``None``
    (nothing usable), which is what the A3 late-response cases need to show that a call
    was spent without a payload arriving; :meth:`release` re-arms it and returns the
    parked calls.
    """

    def __init__(self, body=None, *, status=200, error=None, responder=None, paused=False):
        self.body = ref2va_answer(("clip_1", "clip_2")) if body is None else bytes(body)
        self.status = int(status)
        self.error = error
        self.responder = responder
        self.paused = bool(paused)
        self.calls = []

    # -- configuration ----------------------------------------------------------------
    def configure(self, body=None, *, status=None, error=None, responder=_UNSET):
        if body is not None:
            self.body = bytes(body)
        if status is not None:
            self.status = int(status)
        if error is not None:
            self.error = error
        if responder is not _UNSET:
            self.responder = responder
        return self

    def pause(self):
        self.paused = True
        return self

    def release(self):
        """Unpause and return the calls parked while paused."""
        self.paused = False
        return tuple(call for call in self.calls if call.paused)

    @property
    def call_count(self):
        return len(self.calls)

    # -- the transport contract -------------------------------------------------------
    def __call__(self, url, headers, body, timeout):
        call = TransportCall(
            url=str(url),
            headers=_redact_headers(headers),
            body=bytes(body),
            timeout=float(timeout),
            paused=self.paused,
        )
        self.calls.append(call)
        if call.paused:
            return None
        if self.error is not None:
            if isinstance(self.error, BaseException):
                raise self.error
            raise pe.ProviderError("provider", str(self.error))
        call.delivered = True
        if self.responder is not None:
            status, payload = self.responder(url, headers, body, timeout)
            return int(status), bytes(payload)
        return self.status, self.body


class RaisingEnv(Mapping):
    """A mapping whose every lookup raises: proof that no environment read happened."""

    def __getitem__(self, key):
        raise AssertionError(f"the code read environment variable {key!r}")

    def get(self, key, default=None):
        raise AssertionError(f"the code read environment variable {key!r}")

    def __iter__(self):
        return iter(())

    def __len__(self):
        return 0


# --------------------------------------------------------------------------------------
# the conditioner / sampler / loader seams
# --------------------------------------------------------------------------------------
CONDITIONING_SENTINEL = object()
LATENT_SENTINEL = object()
SAMPLE_SENTINEL = object()


@dataclass
class ConditionerCall:
    """One ``make_fl2va_conditioning`` call: text, timing and ordered resolved indices."""

    prompt: str
    frame_count: int
    width: int
    height: int
    first_present: bool
    last_present: bool
    guide_indices: tuple
    guide_raw_indices: tuple


class ConditionerSpy:
    """A double for ``fl2va_engine.make_fl2va_conditioning`` (the conditioning seam).

    It records the exact prompt text, the ``frame_count`` the renderer asserted, the
    First/Last presence flags and the ordered **resolved** guide indices (a negative
    authored index resolved against the length, never an image), then returns a sentinel
    conditioning/latent pair.  It decodes or encodes nothing.
    """

    def __init__(self, conditioning=None, latent=None):
        self.calls = []
        self.conditioning = CONDITIONING_SENTINEL if conditioning is None else conditioning
        self.latent = LATENT_SENTINEL if latent is None else latent

    def __call__(
        self,
        clip,
        vae,
        prompt,
        width,
        height,
        frame_count,
        first_frame=None,
        last_frame=None,
        guide_frames=None,
        guide_frame=None,
        guide_frame_idx=0,
    ):
        length = int(frame_count)
        normalized = []
        if isinstance(guide_frames, (list, tuple)):
            normalized.extend(guide_frames)
        elif guide_frames is not None:
            normalized.append(guide_frames)
        if not normalized and guide_frame is not None:
            normalized.append({"frame": guide_frame, "frame_idx": guide_frame_idx})
        raw_indices = []
        resolved = []
        for item in normalized:
            if isinstance(item, Mapping):
                frame = item.get("frame")
                raw_value = item.get("frame_idx", 0)
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                frame, raw_value = item[0], item[1]
            else:
                continue
            if frame is None:
                continue
            try:
                raw_idx = int(raw_value)
            except (TypeError, ValueError):
                raw_idx = 0
            raw_indices.append(raw_idx)
            resolved.append(raw_idx if raw_idx >= 0 else length + raw_idx)
        self.calls.append(
            ConditionerCall(
                prompt=str(prompt),
                frame_count=length,
                width=int(width),
                height=int(height),
                first_present=first_frame is not None,
                last_present=last_frame is not None,
                guide_indices=tuple(resolved),
                guide_raw_indices=tuple(raw_indices),
            )
        )
        return self.conditioning, self.latent


@dataclass
class SamplerCall:
    seed: object
    args: tuple
    kwargs: Mapping


class SamplerSpy:
    """Counts sampler invocations (one per sampling call) and records the seed."""

    def __init__(self):
        self.calls = []

    def __call__(self, *args, **kwargs):
        seed = args[3] if len(args) > 3 else kwargs.get("seed")
        self.calls.append(SamplerCall(seed=seed, args=args, kwargs=dict(kwargs)))
        return SAMPLE_SENTINEL

    @property
    def count(self):
        return len(self.calls)


class LoaderSpy:
    """Records reference-image reads by identity; fails for a missing identity."""

    def __init__(self, payloads=None, *, missing=()):
        self.payloads = dict(payloads or {})
        self.missing = set(missing)
        self.calls = []

    @classmethod
    def from_images(cls, images=None):
        images = SYNTHETIC_IMAGES if images is None else images
        return cls({descriptor.asset_id: descriptor.data for descriptor in images.values()})

    def add(self, identity, data):
        self.payloads[str(identity)] = bytes(data)
        return self

    def fail_for(self, identity):
        """Configure the spy to fail for exactly this identity (a missing reference)."""
        self.missing.add(str(identity))
        return self

    def __call__(self, identity):
        key = str(identity)
        self.calls.append(key)
        if key in self.missing or key not in self.payloads:
            raise FileNotFoundError(
                "the synthetic stand-in holds no reference image for that identity"
            )
        return self.payloads[key]


# --------------------------------------------------------------------------------------
# synthetic provider answers and one-shot carriers
# --------------------------------------------------------------------------------------
def chat_envelope(content):
    """One chat-completions envelope whose ``choices[0].message.content`` is ``content``."""
    text = content.decode("utf-8") if isinstance(content, (bytes, bytearray)) else str(content)
    payload = {"choices": [{"message": {"content": text}}]}
    return json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")


def ref2va_answer(clip_ids, *, prompt_for=None):
    """A synthetic Ref2VA-shaped answer (``prompts`` entries) inside a chat envelope."""
    if prompt_for is None:
        prompt_for = lambda clip_id: f"Synthetic enhanced prompt for {clip_id}."  # noqa: E731
    payload = {
        "prompts": [
            {"clip_id": str(clip_id), "prompt": prompt_for(str(clip_id))}
            for clip_id in clip_ids
        ]
    }
    return chat_envelope(json.dumps(payload, separators=(",", ":"), sort_keys=True))


def fl2va_answer(entries, *, request_id="pe-fl2va-standin-0001"):
    """A synthetic ``fl2va-enhancement/1`` answer inside a chat envelope.

    ``entries`` is an iterable of mappings with ``clip_id``, ``description``,
    ``soundscape``, ``music`` and optional ``guide_frames``.  Consumers that need a
    different body simply configure :class:`FakeTransport` themselves.
    """
    rendered = []
    for entry in entries:
        item = dict(entry)
        prompt = {
            "integrated_multimodal_description": str(item.get("description") or ""),
            "overall_soundscape": str(item.get("soundscape") or ""),
            "non_diegetic_music": str(item.get("music") or ""),
        }
        row = {"clip_id": str(item["clip_id"]), "prompt": prompt}
        if item.get("guide_frames") is not None:
            row["guide_frames"] = dict(item["guide_frames"])
        rendered.append(row)
    payload = {
        "schema": FL2VA_SCHEMA_ID,
        "status": "ok",
        "request_id": str(request_id),
        "entries": rendered,
    }
    return chat_envelope(json.dumps(payload, separators=(",", ":"), sort_keys=True))


def prepare_carrier(nonce="standin-nonce-1", *, kind="prepare", scope="all"):
    """The Manual prompt-only one-shot carrier (``prepare`` or ``regenerate``)."""
    return json.dumps({"kind": str(kind), "scope": str(scope), "nonce": str(nonce)})


def auto_carrier(token="standin-auto-token-1"):
    """The one-shot Automatic Run carrier."""
    return json.dumps({"kind": "auto", "token": str(token)})


def approval_carrier(identity):
    """The approval carrier: the current proposal identity digest."""
    return str(identity)


# --------------------------------------------------------------------------------------
# the two request-limit boundary fixtures
# --------------------------------------------------------------------------------------
_BOUNDARY_BASE_BRIEF = "x"

_BOUNDARY_SYSTEM_PROMPT = "Synthetic stand-in system prompt for the request-bound fixtures. " * 90

_BOUNDARY_IMAGES_PER_CLIP = pe.MAX_IMAGES_PER_GENERATION

_LIMIT_FIXTURES = None


class _BoundaryScene:
    """The duck-typed scene ``build_request_body`` accepts (no step-01 field needed)."""

    def __init__(self, *, brief, images, system_prompt=None, model=None):
        self.system_prompt = (
            _BOUNDARY_SYSTEM_PROMPT if system_prompt is None else system_prompt
        )
        self.brief = brief
        self.model = "synthetic/boundary-text-model" if model is None else model
        self.images = tuple(images)
        per_clip = _BOUNDARY_IMAGES_PER_CLIP
        self.clips = []
        for index, clip_id in enumerate(("clip_1", "clip_2")):
            assets = tuple(
                image.asset_id for image in self.images[index * per_clip : (index + 1) * per_clip]
            )
            slots = tuple(range(1, len(assets) + 1))
            self.clips.append(
                {
                    "clip_id": clip_id,
                    "label": clip_id,
                    "duration_seconds": CLIP_DURATIONS[clip_id],
                    "picture_slots": slots,
                    "picture_assets": assets,
                    "video_slots": (),
                    "audio_slots": (),
                    "validated": False,
                }
            )
        self.clips = tuple(self.clips)


def _boundary_image(index):
    """One distinct synthetic payload for the boundary roster (small and deterministic)."""
    return ImageDescriptor(
        f"boundary_{index}",
        b"\x89PNG\r\n\x1a\n" + b"FL2VA-BOUNDARY-" + str(index).encode("ascii") + b"\x00" * 24,
    )


def _boundary_images(count):
    return tuple(_boundary_image(index) for index in range(int(count)))


def _build_limit_fixtures():
    requested = ("clip_1", "clip_2")
    clip_count = len(requested)
    image_limit = pe.max_request_images(clip_count)
    byte_limit = pe.MAX_REQUEST_BYTES
    images = _boundary_images(image_limit)
    if len({image.asset_id for image in images}) != image_limit:
        raise AssertionError("the boundary roster must be exactly the image limit distinct")

    base_scene = _BoundaryScene(brief=_BOUNDARY_BASE_BRIEF, images=images)
    base_bytes = len(pe.build_request_body(base_scene, requested))
    brief_length = len(_BOUNDARY_BASE_BRIEF) + (byte_limit - base_bytes)

    at_limit_scene = _BoundaryScene(brief="x" * brief_length, images=images)
    at_limit_body = pe.build_request_body(at_limit_scene, requested)
    if len(at_limit_body) != byte_limit:
        raise AssertionError(
            f"the at-limit fixture encodes to {len(at_limit_body)}, not {byte_limit}"
        )

    over_bytes_scene = _BoundaryScene(brief="x" * (brief_length + 1), images=images)

    over_images = _boundary_images(image_limit + 1)
    over_image_scene = _BoundaryScene(brief=_BOUNDARY_BASE_BRIEF, images=over_images)

    return {
        "clip_count": clip_count,
        "image_limit": image_limit,
        "byte_limit": byte_limit,
        "requested_ids": requested,
        "at_limit": {
            "scene": at_limit_scene,
            "images": images,
            "image_count": image_limit,
            "body": at_limit_body,
            "body_bytes": len(at_limit_body),
        },
        "over_image_count": {
            "scene": over_image_scene,
            "images": over_images,
            "image_count": image_limit + 1,
        },
        "over_bytes": {
            "scene": over_bytes_scene,
            "images": images,
            "body_bytes": byte_limit + 1,
            "one_byte_under": at_limit_scene,
        },
    }


def limit_boundary_fixtures():
    """The two A1 request boundaries, built once from synthetic bytes.

    ``at_limit`` is exactly at **both** limits (the image limit distinct payloads and an
    encoded body of exactly ``MAX_REQUEST_BYTES``, accepted by the builder);
    ``over_image_count`` exceeds the image limit by one and ``over_bytes`` exceeds the
    byte limit by exactly one (``over_bytes["one_byte_under"]`` is the accepted scene, so
    the "by one" claim is measured, not asserted from a comment).

    The returned structure is cached and shared: treat it as read-only.
    """
    global _LIMIT_FIXTURES
    if _LIMIT_FIXTURES is None:
        _LIMIT_FIXTURES = _build_limit_fixtures()
    return _LIMIT_FIXTURES


# --------------------------------------------------------------------------------------
# isolated roots and a confined teardown
# --------------------------------------------------------------------------------------
STANDIN_ROOT_KEYS = ("user", "cache", "temp", "profile")


class StandinConfinementError(RuntimeError):
    """A path left the run's temporary root; the operation refused to continue."""


def is_within(path, root):
    """Whether ``path`` resolves at or below ``root`` (never inferred from strings)."""
    try:
        resolved = Path(path).resolve()
        base = Path(root).resolve()
    except OSError:  # pragma: no cover - a path that cannot be resolved is not inside
        return False
    try:
        resolved.relative_to(base)
    except ValueError:
        return False
    return True


def standin_roots(base):
    """Create the explicit ``user``/``cache``/``temp``/``profile`` roots under ``base``.

    Every returned directory is asserted (by resolved path) to be inside ``base`` before
    it is created.  ``base`` itself is materialized, so the caller's temporary directory
    is the only thing the stand-in touches.
    """
    root = Path(base).resolve()
    root.mkdir(parents=True, exist_ok=True)
    roots = {"root": root}
    for key in STANDIN_ROOT_KEYS:
        path = (root / key).resolve()
        if path == root or not is_within(path, root):
            raise StandinConfinementError(
                f"the stand-in {key} root does not resolve inside the run temporary root"
            )
        path.mkdir(parents=True, exist_ok=True)
        roots[key] = path
    return roots


def remove_standin_roots(roots, *, remove_root=False):
    """Delete only the four isolated roots; refuse before deleting anything else.

    Every target is validated first, so an outside path (or the base directory itself)
    aborts the whole teardown with nothing removed.  ``remove_root`` additionally removes
    the base directory, and only when it is empty afterwards.
    """
    root = Path(roots["root"]).resolve()
    targets = []
    for key in STANDIN_ROOT_KEYS:
        path = Path(roots[key]).resolve()
        if path == root or not is_within(path, root):
            raise StandinConfinementError(
                f"refusing to delete {key}: it does not resolve inside the stand-in root"
            )
        targets.append(path)
    for path in targets:
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    if remove_root and root.is_dir():
        root.rmdir()
    return root
