"""Prompt-enhancement contract for the MiniMax H3 Extender.

This module is the single authoritative, import-clean contract for prompt
enhancement: the mode vocabulary and typed errors, the scene/request and proposal
data model, the immutable base fingerprint, the persisted per-component digest
record, the coverage set and proposal identity, the coverage-expansion merge, the
approval comparison with sanitized change categories, the bounded, atomically
written, owner-scoped proposal record store, and - for FL2VA - the distinct
versioned head record, its one non-evictable per-owner transaction and the pure
revision/admission transitions behind the working-state arrival channel.

The FL2VA record's ``project_token`` is a server-minted opaque binding: the backend
mints it once when an execution first creates the record and the browser only learns
it from the server's readback.  It is deliberately **not** an authentication claim -
ComfyUI has no per-user authentication, so the token binds *project/session
continuity* from server state only.  A caller-supplied owner or project string is
never treated as proof of ownership.

The online provider adapter is the single external boundary of this module: one
bounded HTTPS POST to a fixed Chat Completions destination, with the credential read
from the process environment at call time through :func:`resolve_provider_config` and
the transport injected as a plain callable.  Every response is parsed and validated
locally, against the same tag syntax conditioning uses, before a prompt can be applied.

Module-level imports are the Python standard library only.  No ``extender``,
``comfy`` or ``torch`` access happens here, at import time or later: the brokered
test suite imports this module with the repository root on ``sys.path`` and no
ComfyUI host available.  There are no import side effects - no directory creation,
no environment read, no file I/O.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence


# --------------------------------------------------------------------------------------
# vocabulary
# --------------------------------------------------------------------------------------
MODE_OFF = "off"
MODE_AUTOMATIC = "automatic"
MODE_REVIEW_FIRST = "review_first"
MODES = (MODE_OFF, MODE_AUTOMATIC, MODE_REVIEW_FIRST)

PROPOSAL_SCHEMA_VERSION = 1
PROPOSAL_DIR_NAME = "prompt_enhancement"
PROPOSAL_KEEP = 2
PROPOSAL_MAX_BYTES = 2_000_000
MAX_ENTRY_CHARS = 8000

# FL2VA request vocabulary.  ``FL2VA_SCHEMA_ID`` selects the FL2VA request text; the Ref2VA
# path declares no schema at all (``SceneRequest.schema_id == ""``).  ``GUIDE_TIMING_MODES``
# is the closed ownership set of one guide row's timing mode, ``GUIDE_SCHEMA_VERSION`` is the
# value of the persisted per-clip ``guide_schema`` member, and the two restated extender
# constants keep this module free of an ``extender`` import (step 05 asserts the two agree).
FL2VA_SCHEMA_ID = "fl2va-enhancement/1"
GUIDE_TIMING_MODES = ("fixed", "pe")
GUIDE_SCHEMA_VERSION = 2
MAX_GUIDES_PER_CLIP = 3  # mirrors ``extender.py:159`` ``MAX_FL2VA_GUIDES``
FPS = 24  # mirrors ``extender.py:126`` ``FPS``

# The closed ``fl2va-enhancement/1`` answer vocabulary.  ``FL2VA_STATUSES`` and
# ``FL2VA_REASONS`` are the only accepted status and refusal-reason classes; the three
# member tuples are the closed member sets of the answer object, one entry object and its
# ``prompt`` object, so an unknown member is a named grammar violation rather than an
# ignored one.  ``ANCHORED_REFUSAL_PHRASES`` is the plan-fixed closed allowlist of refusal
# statements: it is matched case-insensitively as a prefix of the trimmed text (offset 0)
# and may never be extended from provider content.  It deliberately holds no bare
# first-person opening (``i won't``/``i will not``/``as an ai``), because those classify an
# ordinary opening line of dialogue as a refusal.
FL2VA_STATUSES = ("ok", "refused")
FL2VA_REASONS = ("content_policy", "safety", "other")
FL2VA_PROMPT_MEMBERS = (
    "integrated_multimodal_description",
    "overall_soundscape",
    "non_diegetic_music",
)
FL2VA_ENTRY_MEMBERS = ("clip_id", "prompt", "guide_frames")
FL2VA_ANSWER_MEMBERS = ("schema", "status", "request_id", "entries", "reason")
ANCHORED_REFUSAL_PHRASES = (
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

# FL2VA merged schedule and cue grammar (step 03).  ``FL2VA_MIN_GUIDE_GAP_FRAMES`` is the
# approved minimum spacing between guides (a guide-to-guide rule; the First/Last endpoints
# only refuse an actual collision).  ``CUE_TOKEN_PATTERN`` is the only accepted beat-token
# family and the accepted spelling step 02 declared: ``[G<n>]`` with ``n`` the row's 1-based
# card position.  ``FOREIGN_BRACKET_PATTERN`` matches every other ``[``-delimited token an
# answer may not invent (``[Subject 2]``, ``[Audio 1]``, ``[G#]``, ``[g1]``);
# ``RAW_TIME_ASSERTION_PATTERNS`` is the closed set of explicit time and frame assertions a
# generated prompt may never make; ``CUT_KEYS``/``CUT_TOKEN_PATTERN`` exist because no
# free-standing cut exists in this delivery; ``PLACEHOLDER_PATTERN`` refuses an unresolved
# template placeholder.  ``ANGLE_TAG_PATTERN`` and ``DECLARED_ANGLE_TAG_PATTERN`` classify a
# ``<...>`` tag: only the conditioning families ``<Picture n>``/``<Video n>``/``<Audio n>``
# are declared by this build, so an invented ``<Subject n>`` tag is refused here while the
# per-clip slot-membership check stays with :func:`validate_entries`.
FL2VA_MIN_GUIDE_GAP_FRAMES = 17
CUE_TOKEN_PATTERN = re.compile(r"\[G(\d+)\]")
FOREIGN_BRACKET_PATTERN = re.compile(r"\[(?!G\d+\])[^\[\]]*\]")
RAW_TIME_ASSERTION_PATTERNS = (
    re.compile(r"\d+(?:\.\d+)?\s*s\b"),
    re.compile(r"\bframe\s*\d+", re.IGNORECASE),
    re.compile(r"#\d+"),
)
CUT_KEYS = ("cuts",)
CUT_TOKEN_PATTERN = re.compile(r"\[\s*cut\b[^\[\]]*\]", re.IGNORECASE)
PLACEHOLDER_PATTERN = re.compile(
    r"\{\{|\}\}|\$\{|<%|%[sd]|\{\d+\}|\{guide[^}]*\}|\b(?:TODO|FIXME)\b",
    re.IGNORECASE,
)
ANGLE_TAG_PATTERN = re.compile(r"<[^<>]*>")
DECLARED_ANGLE_TAG_PATTERN = re.compile(r"<(?:Picture|Video|Audio)\s+(\d+)>", re.IGNORECASE)

# The FL2VA head record: a distinct, versioned store beside the Ref2VA proposal file.
# ``FL2VA_RECORD_KEEP`` is the same newest-wins ring depth the proposal store uses, and
# ``FL2VA_RECORD_MAX_BYTES`` bounds one payload exactly like ``PROPOSAL_MAX_BYTES``.
# ``FL2VA_ACTION_STATES`` is the persisted subset of the closed plan-state set (the
# view-derived members are never persisted); ``FL2VA_PLAN_STATES`` is the whole closed set
# the typed contract declares, and ``FL2VA_AUTOMATIC_PLAN_STATES`` is the same set with the
# ``automatic-`` prefix and deliberately **no** ``automatic-ready`` member.
FL2VA_RECORD_SCHEMA = 1
FL2VA_RECORD_SUFFIX = ".fl2va.json"
FL2VA_RECORD_KEEP = 2
FL2VA_RECORD_MAX_BYTES = 2_000_000
# The immutable admitted-execution snapshot (D-5 / A5): one versioned, inert block written
# once before the first sample.  It carries no completed-clip member - a resume derives that
# set from the committed manifest descriptors - and no path, credential, prompt or media.
FL2VA_SNAPSHOT_SCHEMA = 1
FL2VA_ACTION_STATES = (
    "idle",
    "preparing",
    "ready",
    "generating",
    "applied",
    "interrupted",
    "stale",
)
#: The persisted action states that claim a **current, approvable** proposal.  The extender's
#: admission branch reads the same pair (``_FL2VA_ADMITTABLE_STATES``); a head whose reviewed
#: entries are being invalidated may not keep either of them.
FL2VA_ADMITTABLE_STATES = ("ready", "applied")
FL2VA_PLAN_STATES = (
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
FL2VA_AUTOMATIC_PLAN_STATES = tuple(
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
MAX_PROCESSED_REQUEST_IDS = 8

# The one non-evictable arrival/commit arbiter.  The lease file is a sibling of the
# record, created ``O_CREAT|O_EXCL`` and carrying the holder PID plus a lease timestamp;
# a second entrant polls to a bounded deadline and then refuses with a named ``busy``
# outcome, so it never waits forever and never proceeds unlocked.  A lock is taken over
# only when its recorded PID is provably not alive.
FL2VA_LOCK_SUFFIX = ".fl2va.lock"
FL2VA_LOCK_WAIT_SECONDS = 2.0
FL2VA_LOCK_POLL_SECONDS = 0.01
FL2VA_FINGERPRINT_VERSION = 1

# The FL2VA approval generation and the head revision are small integers; the token is an
# opaque server-minted binding (32 hex characters) and the runtime identity is a sha256.
FL2VA_PROJECT_TOKEN_BYTES = 16
_FL2VA_APPLIED_KEYS = ("image_id", "frame_idx")
_FL2VA_GUIDE_KEYS = ("guide_id", "frame_asset", "authored_frame_idx", "timing_mode")
_FL2VA_ENTRY_KEYS = (
    "clip_id",
    "prompt",
    "guides",
    "frame_count",
    "guide_frames",
)
_MISSING = object()

# Closed grammar of the one-shot ``enhancement_approval`` carrier envelope.  A carrier is
# either empty (an ordinary cacheable submission), a current proposal identity (an approved
# Manual render), an Automatic Run token, or exactly one Manual prompt-only action.  Every
# other non-empty value is a named configuration refusal; the bounds below keep a hand-edited
# widget value from becoming an unbounded message or a provider request.  The FL2VA typed
# pair (``revision`` + ``fingerprint``) is a bounded additive extension of exactly these
# kinds: it is accepted as a both-or-neither pair on a Manual and an Automatic envelope and
# never becomes a new member any other value may invent.
# The closed carrier-kind set.  The FL2VA Resume kind is a bounded additive member of the
# *accepted* kind set (D-11a), published as ``FL2VA_CARRIER_KINDS``: ``CARRIER_KINDS`` keeps
# its exact pre-change tuple because two independent contract assertions pin it (one of them
# outside this step's file ownership), and the parser still refuses every kind outside the
# accepted set with the same bounded error class.
CARRIER_KINDS = ("prepare", "regenerate", "auto")
RESUME_CARRIER_KIND = "resume"
FL2VA_CARRIER_KINDS = CARRIER_KINDS + (RESUME_CARRIER_KIND,)
SCOPE_ALL = "all"
MAX_CARRIER_CHARS = 4096
MAX_CARRIER_TOKEN_CHARS = 128
MAX_CARRIER_SCOPE_CHARS = 256

# The closed set of sanitized stale-change categories.  No free text is ever produced.
CHANGE_BRIEF = "brief"
CHANGE_SYSTEM_PROMPT = "system prompt"
CHANGE_MODEL = "model"
CHANGE_CLIPS = "clips/references"
CHANGE_REFRESH = "refresh"
CHANGE_NEWLY_ELIGIBLE = "newly eligible clip"
CHANGE_UNKNOWN = "inputs changed"

# The persisted per-component digest keys.
COMPONENT_KEYS = ("brief", "system_prompt", "model", "clips", "refresh")

_CHANGE_ORDER = (
    ("brief", CHANGE_BRIEF),
    ("system_prompt", CHANGE_SYSTEM_PROMPT),
    ("model", CHANGE_MODEL),
    ("clips", CHANGE_CLIPS),
    ("refresh", CHANGE_REFRESH),
)

# Effective clip duration normalization, mirroring ``extender.py:3052-3056``.
_DEFAULT_DURATION = 10.0
_MIN_DURATION = 0.25
_MAX_DURATION = 150.0

_DIGEST_CHARS = 64
_HEX_DIGITS = frozenset("0123456789abcdef")
_ERROR_MAX_CHARS = 400
_RECORD_SUFFIX = ".json"
_OWNER_FALLBACK = "h3_chain"
_OWNER_PATTERN = re.compile(r"[^A-Za-z0-9._-]+")


# --------------------------------------------------------------------------------------
# typed errors
# --------------------------------------------------------------------------------------
def _bounded_error_text(message: Any) -> str:
    """Readable, single-line, bounded error text; never a raw provider body."""
    text = str(message if message is not None else "").strip()
    text = re.sub(r"\s+", " ", text)
    if len(text) > _ERROR_MAX_CHARS:
        text = text[: _ERROR_MAX_CHARS - 3].rstrip() + "..."
    return text


class EnhancementError(Exception):
    """Base class for every prompt-enhancement failure.

    ``category`` is a short machine token; ``message`` is readable and bounded.
    Neither may carry a credential, a raw provider body, a user path or prompt text.
    """

    def __init__(self, category: Any, message: Any) -> None:
        text = _bounded_error_text(message)
        super().__init__(text)
        self.category = str(category if category is not None else "")
        self.message = text


class ConfigurationError(EnhancementError):
    """A readable configuration problem (missing key/model, unsupported combination)."""


class PreflightError(EnhancementError):
    """A scene that cannot reach sampling as configured (media accounting, limits)."""


class ProviderError(EnhancementError):
    """An online provider failure, bounded and sanitized."""


class ValidationError(EnhancementError):
    """A provider response that does not satisfy the response contract."""


class RefusedResponse(ValidationError):
    """The provider refused instead of answering (``safety`` or a structured reason).

    ``reason`` is one of :data:`FL2VA_REASONS`; a value outside that closed vocabulary,
    including an omitted one, becomes ``"other"``.  The message is bounded and sanitized
    like every other typed error and never echoes provider text.
    """

    def __init__(self, reason: Any = "other", message: Any = None) -> None:
        closed = reason if reason in FL2VA_REASONS else "other"
        self.reason = closed
        text = message if message else f"The provider refused to answer this request ({closed})."
        super().__init__("response", text)


class IncompleteResponse(ValidationError):
    """A truncated provider completion: a truncation signal is never a complete answer."""

    def __init__(self, message: Any = None) -> None:
        self.reason = "incomplete"
        text = message if message else (
            "The provider response is incomplete: it reported the finish reason length."
        )
        super().__init__("response", text)


class InvalidResponse(ValidationError):
    """A structurally invalid answer; the category is always ``response``.

    A thin naming alias used at the grammar sites so a caller can distinguish a grammar
    failure from a refusal or a truncation while every existing ``ValidationError`` handler
    keeps catching it unchanged.
    """

    def __init__(self, message: Any, category: Any = "response") -> None:
        super().__init__(category, message)


class Fl2vaHeadBusy(EnhancementError):
    """The per-owner FL2VA head transaction is held by another arrival.

    Raised by :func:`_fl2va_head_transaction` when the bounded wait elapses: the caller
    answers a named ``busy`` outcome and writes nothing, so a second arrival can never
    proceed unlocked.  The category is ``busy`` and the message is fixed text.
    """

    def __init__(self, message: Any = None) -> None:
        super().__init__(
            "busy",
            message
            or "Another FL2VA enhancement action is in progress for this project. Try again.",
        )


# --------------------------------------------------------------------------------------
# data model
# --------------------------------------------------------------------------------------
@dataclass(frozen=True)
class GuideRow:
    """One FL2VA timing guide as the provider request sees it (a pure value carrier).

    ``guide_id`` is the stable opaque row identity (never a row index and never a path),
    ``frame_asset`` is the guide image's content identity under the same convention
    :attr:`RequestImage.asset_id` already uses (never a path, URL or filename), ``frame_idx``
    is the authored integer index exactly as persisted (it may be negative and is resolved
    later against the aligned length) and ``timing_mode`` is one of ``GUIDE_TIMING_MODES``.

    The type performs no validation: the strict raw-value rules are a persistence concern,
    so this stays a value carrier that can round-trip any authored row.
    """

    guide_id: str
    frame_asset: str
    frame_idx: int
    timing_mode: str


@dataclass(frozen=True)
class RequestClip:
    """One clip as the provider request sees it: no paths, no media bytes.

    ``picture_assets`` is aligned index-wise with ``picture_slots`` and carries the content
    identity of the attached image each slot conditions on.  That association is what makes
    the request unambiguous: two clips may use the same logical slot for different local
    images, and the manifest must be able to name which attached image each slot resolves to.

    ``frame_count`` is the exact aligned integer the run uses (``_duration_to_frames`` at
    ``extender.py:7162``) and is the one timing authority of the FL2VA request; ``guides``
    holds the declared guide rows in card order.  Both are additive with defaults, so every
    existing construction site keeps working positionally and by keyword.
    """

    clip_id: str
    label: str
    duration_seconds: float
    picture_slots: tuple[int, ...]
    video_slots: tuple[int, ...]
    audio_slots: tuple[int, ...]
    picture_assets: tuple[str, ...] = ()
    frame_count: int = 0
    guides: tuple[GuideRow, ...] = ()


@dataclass(frozen=True)
class Fl2vaRequestClip(RequestClip):
    """One FL2VA clip: a :class:`RequestClip` plus the card First/Last content identities.

    It **is** a :class:`RequestClip`, so the pinned nine-field contract, every positional
    construction and every Ref2VA behaviour stay exactly as they were; it adds only the two
    anchor identities the FL2VA attachment roster is derived from.  Those identities are what
    put the clip's own First/Last images on the wire - a shipped review-first graph keeps them
    on the clip card and never in the shared reference strip, so before them the provider
    authored the timed prompt blind to the images the clip is conditioned on.
    """

    first_frame_asset: str = ""
    last_frame_asset: str = ""


@dataclass(frozen=True)
class RequestImage:
    """One deduplicated image payload; ``asset_id`` is a content identity."""

    asset_id: str
    display_name: str
    mime: str
    data: bytes


@dataclass(frozen=True)
class SceneRequest:
    """The resolved scene: one brief, one system prompt, one model string.

    ``schema_id``/``request_id`` are the FL2VA request declarations and stay empty on the
    Ref2VA path, whose answer shape declares no schema at all.  ``request_id`` is the unique
    client-side correlation marker the answer must echo byte-equal; it is a nonce or an
    Automatic action token, never a secret, and it is never persisted.
    """

    system_prompt: str
    brief: str
    model: str
    clips: tuple[RequestClip, ...]
    images: tuple[RequestImage, ...]
    schema_id: str = ""
    request_id: str = ""


@dataclass(frozen=True)
class ProposalEntry:
    """One validated prompt for one clip id."""

    clip_id: str
    prompt: str


@dataclass(frozen=True)
class Proposal:
    """An immutable proposal: base binding, ordered entries, identity, digest set.

    ``components`` holds the per-component sha256 digests of the base inputs the
    proposal was built from - digests only, never text.  It is deliberately not part
    of ``identity``: it is derived from base inputs ``identity`` already covers
    through the base fingerprint, so it can never perturb approval equality.
    """

    schema_version: int
    base_fingerprint: str
    entries: tuple[ProposalEntry, ...]
    identity: str
    components: Mapping[str, str]


@dataclass(frozen=True)
class ResponseSignals:
    """The collected, not-yet-decided signals of one chat-completions envelope.

    ``envelope_refused`` is an explicit provider refusal field (a non-empty string or
    ``True``), ``finish_reason`` is stripped and lower-cased (or ``""``), ``content`` is
    the decoded message text (``None`` when the envelope shape is wrong) and the two error
    slots describe a structural envelope failure or a content failure.  Collection never
    raises, so the caller can place the refusal/truncation/invalidity rows deliberately.
    """

    envelope_refused: bool
    finish_reason: str
    content: str | None
    envelope_error: str
    content_error: str


@dataclass(frozen=True)
class FL2VAEntry:
    """One accepted per-clip ``fl2va-enhancement/1`` entry.

    ``guide_frames`` is an ordered tuple of ``(guide_id, index)`` pairs in the clip's
    declared card order and covers exactly that clip's movable guide ids (an empty tuple
    when the clip has no movable guide).  The per-clip container is the point: a guide id is
    unique only *within* its clip, so a flat id-keyed map could not represent the reply.
    """

    clip_id: str
    integrated_multimodal_description: str
    overall_soundscape: str
    non_diegetic_music: str
    guide_frames: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class FL2VAAnswer:
    """A structurally accepted ``fl2va-enhancement/1`` answer."""

    entries: tuple[FL2VAEntry, ...]
    status: str
    request_id: str


@dataclass(frozen=True)
class FL2VAProposal:
    """The accepted FL2VA inputs: proposal entries, guide maps and the decoded answer.

    ``entries`` is the raw :class:`ProposalEntry` view of each accepted entry (its text is
    the provider's ``integrated_multimodal_description``; the schedule/cue validation and
    the timestamp substitution are the later post-response step), ``guide_frames`` exposes
    each clip's accepted ``(guide_id, index)`` map for the publication step and ``answer``
    keeps the decoded value so a caller can validate the answer before publishing.
    """

    entries: tuple[ProposalEntry, ...]
    guide_frames: Mapping[str, tuple[tuple[str, int], ...]]
    answer: FL2VAAnswer


@dataclass(frozen=True)
class Fl2vaGuideEntry:
    """The immutable per-guide member of one accepted FL2VA proposal entry.

    ``guide_id`` is the stable opaque row identity (unique only within its clip),
    ``frame_asset`` is the guide image's content identity under the same convention
    :attr:`RequestImage.asset_id` already uses (never a path, URL or filename),
    ``authored_frame_idx`` is the authored integer exactly as persisted (it may be negative
    and is never rewritten by a render) and ``timing_mode`` is one of
    :data:`GUIDE_TIMING_MODES`.  A proposer value never becomes an authored value here.
    """

    guide_id: str
    frame_asset: str
    authored_frame_idx: Any
    timing_mode: str


@dataclass(frozen=True)
class Fl2vaEntry:
    """One immutable published FL2VA proposal entry for one clip.

    ``prompt`` is the composed final text the conditioner consumes, ``guides`` is the ordered
    authored row list in card order, ``frame_count`` is the aligned integer timing authority
    the proposal was validated against, and ``guide_frames`` is the ordered
    ``(guide_id, resolved_index)`` map the schedule pass resolved - published in the same
    atomic write as the text, so no reader can ever see the text without its indices.
    """

    clip_id: str
    prompt: str
    guides: tuple[Fl2vaGuideEntry, ...]
    frame_count: int
    guide_frames: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class Fl2vaRecord:
    """The owner-scoped FL2VA head: the only authority over publication and admission.

    ``project_token`` is the server-minted opaque binding (minted once, when an execution
    first creates the record) and ``head_revision`` is monotonic, persisted in the same
    atomic write as the state it accompanies.  ``last_declaration_seq`` is the persisted
    freshness fence of the arrival channel (a declaration whose ``seq`` is not greater is a
    replay/stale arrival and writes nothing), ``processed_request_ids`` is the bounded
    submission replay ring (newest last, at most :data:`MAX_PROCESSED_REQUEST_IDS`) and
    ``applied`` is a non-authoritative display mirror of the committed applied frames - the
    authoritative applied frame lives in the FL2VA manifest segment descriptor.
    ``snapshot`` stays ``None`` until the resume snapshot is written.
    """

    schema: int
    mode: str
    schema_id: str
    project_token: str
    head_revision: int
    record_identity: str
    approval_generation: int
    action_state: str
    fingerprint: str
    coverage: tuple[str, ...]
    entries: tuple[Fl2vaEntry, ...]
    applied: Mapping[str, Mapping[str, Mapping[str, Any]]]
    snapshot: Mapping | None
    processed_request_ids: tuple[str, ...]
    last_declaration_seq: int

    @property
    def identity(self) -> str:
        """The record identity under the name the read-only UI payload already reads."""
        return self.record_identity


# --------------------------------------------------------------------------------------
# small canonicalization helpers
# --------------------------------------------------------------------------------------
def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _digest(payload: Any) -> str:
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _jsonable(value: Any) -> Any:
    """Copy a value into plain JSON containers (tuples become lists, mappings dicts)."""
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _refresh_revision(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _int_value(value: Any) -> int:
    """A stable integer read: a malformed value can never become a timing input."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _is_digest(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == _DIGEST_CHARS
        and all(character in _HEX_DIGITS for character in value)
    )


def normalize_mode(value: Any) -> str:
    """Return one of ``MODES``; every unknown or empty value means Off."""
    text = str(value if value is not None else "").strip().lower()
    return text if text in MODES else MODE_OFF


def normalize_brief(text: Any) -> str:
    """Strip trailing whitespace per line and surrounding whitespace.

    A reformat that changes no text must not stale an approval.
    """
    raw = str(text if text is not None else "")
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.rstrip() for line in lines).strip()


def _effective_duration(clip: Mapping) -> float:
    try:
        duration = float(clip.get("duration", _DEFAULT_DURATION))
    except Exception:
        duration = _DEFAULT_DURATION
    return max(_MIN_DURATION, min(_MAX_DURATION, duration))


def _slot_pairs(keys: Sequence[Any] | None) -> list:
    """Ordered actionable ``[logical slot, content identity]`` pairs; holes dropped."""
    pairs = []
    for index, key in enumerate(keys or ()):
        if key is None:
            continue
        identity = str(key)
        if not identity:
            continue
        pairs.append([index + 1, identity])
    return pairs


def _audio_selection(slots: Sequence[Any] | None) -> list:
    """The fixed selected standalone-audio logical slot list (sorted, unique)."""
    selection = []
    for slot in slots or ():
        try:
            selection.append(int(slot))
        except (TypeError, ValueError):
            continue
    return sorted(set(selection))


# --------------------------------------------------------------------------------------
# base fingerprint
# --------------------------------------------------------------------------------------
def _guide_rows(value) -> tuple[GuideRow, ...]:
    """Read guide rows tolerantly: :class:`GuideRow` values or plain mapping rows.

    The written order is preserved exactly - card order - and rows are never re-sorted or
    index-sorted, because guide order is part of the schedule.
    """
    rows = []
    for row in value or ():
        if isinstance(row, GuideRow):
            rows.append(row)
        elif isinstance(row, Mapping):
            rows.append(
                GuideRow(
                    guide_id=_text(row.get("guide_id")),
                    frame_asset=_text(row.get("frame_asset")),
                    frame_idx=_int_value(row.get("frame_idx")),
                    timing_mode=_text(row.get("timing_mode")),
                )
            )
    return tuple(rows)


def clip_fingerprint_inputs(
    clip: Mapping,
    *,
    picture_keys: Sequence[str | None],
    video_keys: Sequence[str | None],
    audio_slots: Sequence[int],
    fl2va: Mapping | None = None,
) -> dict:
    """The per-clip part of the base fingerprint.

    Only proposal-affecting inputs participate: stable id, display name, effective
    duration, the ordered actionable picture/video slot assignments with their
    content identities, and the fixed selected standalone-audio slot list.  The card
    prompt text, lock state, seeds and transient render fields are excluded by
    construction.

    ``fl2va`` is the FL2VA-only opt-in.  Omitted - every existing caller - the returned
    mapping is exactly the six Ref2VA terms, so no Ref2VA base fingerprint, proposal
    identity or live approval can move.  Supplied (a mapping carrying ``frame_count`` and
    the ordered ``guides`` rows), the aligned integer frame count and the guide rows in card
    order are added, so a timing-only change or a guide reordering moves the FL2VA
    fingerprint while the Ref2VA ``duration`` float stays the Ref2VA term.
    """
    data = clip if isinstance(clip, Mapping) else {}
    inputs = {
        "id": str(data.get("id") or ""),
        "name": str(data.get("name", "")),
        "duration": _effective_duration(data),
        "pictures": _slot_pairs(picture_keys),
        "videos": _slot_pairs(video_keys),
        "audio_slots": _audio_selection(audio_slots),
    }
    if fl2va is not None:
        terms = fl2va if isinstance(fl2va, Mapping) else {}
        inputs["frame_count"] = _int_value(terms.get("frame_count"))
        inputs["guides"] = [
            [row.guide_id, row.frame_asset, row.frame_idx, row.timing_mode]
            for row in _guide_rows(terms.get("guides"))
        ]
    return inputs


def base_fingerprint(*, brief, system_prompt, model, refresh_revision, clips) -> str:
    """Versioned sha256 over the immutable base inputs.

    ``clips`` is the canonical ``clip_fingerprint_inputs`` list.  Validation/lock
    state, seeds, card prompts except through the derived fixed audio selection,
    prompts generated by this feature, render/cache transients, the enhancement
    approval and effective audio content identities are excluded by construction.
    """
    payload = {
        "v": PROPOSAL_SCHEMA_VERSION,
        "brief": normalize_brief(brief),
        "system_prompt": _text(system_prompt),
        "model": _text(model),
        "refresh": _refresh_revision(refresh_revision),
        "clips": _jsonable(list(clips or ())),
    }
    return _digest(payload)


def component_digests(*, brief, system_prompt, model, clips, refresh_revision) -> dict[str, str]:
    """One sha256 per ``COMPONENT_KEYS`` entry, from the same canonical-JSON rule.

    This is the only thing the persisted record needs in order to explain a stale
    approval later; the raw inputs are never persisted.
    """
    values = {
        "brief": normalize_brief(brief),
        "system_prompt": _text(system_prompt),
        "model": _text(model),
        "clips": _jsonable(list(clips or ())),
        "refresh": _refresh_revision(refresh_revision),
    }
    return {key: _digest(values[key]) for key in COMPONENT_KEYS}


# --------------------------------------------------------------------------------------
# coverage and proposal identity
# --------------------------------------------------------------------------------------
def _entry_of(value: Any) -> ProposalEntry:
    if isinstance(value, ProposalEntry):
        return value
    if isinstance(value, Mapping):
        return ProposalEntry(
            clip_id=str(value.get("clip_id") or ""),
            prompt=_text(value.get("prompt")),
        )
    clip_id, prompt = value
    return ProposalEntry(clip_id=str(clip_id), prompt=_text(prompt))


def _entry_pairs(entries) -> list:
    pairs = []
    for entry in entries or ():
        item = _entry_of(entry)
        pairs.append([item.clip_id, item.prompt])
    return pairs


def eligible_clip_ids(clips) -> tuple[str, ...]:
    """All non-Validated clip ids, in request order."""
    wanted = []
    for clip in clips or ():
        data = clip if isinstance(clip, Mapping) else {}
        if bool(data.get("validated", False)):
            continue
        wanted.append(str(data.get("id") or ""))
    return tuple(wanted)


def proposal_identity(*, base_fingerprint, entries) -> str:
    """sha256 over the version, the base fingerprint and the ordered entries."""
    return _digest(
        {
            "v": PROPOSAL_SCHEMA_VERSION,
            "base": str(base_fingerprint),
            "entries": _entry_pairs(entries),
        }
    )


def build_proposal(*, base_fingerprint, entries, components) -> Proposal:
    """Build an immutable proposal bound to one base and one ordered entry list.

    A ``full`` request with an empty eligible set legitimately builds a proposal
    with ``entries == ()`` bound to the current base.
    """
    normalized = tuple(_entry_of(entry) for entry in (entries or ()))
    stored_components = dict(components or {})
    return Proposal(
        schema_version=PROPOSAL_SCHEMA_VERSION,
        base_fingerprint=str(base_fingerprint),
        entries=normalized,
        identity=proposal_identity(base_fingerprint=base_fingerprint, entries=normalized),
        components=stored_components,
    )


def covered_clip_ids(proposal) -> tuple[str, ...]:
    """The clip ids that have an entry, in entry order (unique)."""
    covered = []
    seen = set()
    for entry in getattr(proposal, "entries", ()) or ():
        clip_id = str(getattr(entry, "clip_id", ""))
        if clip_id in seen:
            continue
        seen.add(clip_id)
        covered.append(clip_id)
    return tuple(covered)


def uncovered_clip_ids(proposal, eligible) -> tuple[str, ...]:
    """The eligible clip ids the proposal has no entry for, in eligible order."""
    covered = set(covered_clip_ids(proposal))
    return tuple(str(clip_id) for clip_id in (eligible or ()) if str(clip_id) not in covered)


def merge_coverage(proposal, new_entries) -> Proposal:
    """Coverage expansion: earlier entries stay byte-identical and in order.

    New entries are appended, a new identity results, and ``components`` plus
    ``schema_version`` are carried over unchanged because the base did not change.
    """
    previous = tuple(getattr(proposal, "entries", ()) or ())
    entries = previous + tuple(_entry_of(entry) for entry in (new_entries or ()))
    return Proposal(
        schema_version=proposal.schema_version,
        base_fingerprint=proposal.base_fingerprint,
        entries=entries,
        identity=proposal_identity(base_fingerprint=proposal.base_fingerprint, entries=entries),
        components=proposal.components,
    )


def replace_entry(proposal, clip_id, prompt) -> Proposal:
    """One-entry replacement: only the target entry changes, every peer stays byte-identical.

    The entry order is preserved, ``schema_version``/``base_fingerprint``/``components`` are
    carried over because the base did not change, and ``identity`` is recomputed so a
    previous identity can never start a generation.  The argument is never mutated and
    nothing touches disk.  An uncovered clip, an empty prompt and a prompt over the existing
    output bound (``MAX_OUTPUT_PROMPT_CHARS``, the same bound ``validate_entries`` enforces)
    are refused instead of being written or silently dropped.
    """
    target = _text(clip_id)
    entries = tuple(getattr(proposal, "entries", ()) or ())
    index = None
    for position, entry in enumerate(entries):
        if target and _text(getattr(entry, "clip_id", "")) == target:
            index = position
            break
    if index is None:
        raise ValidationError("coverage", "The proposal has no entry for the clip to replace.")
    replacement = _text(prompt)
    if not replacement.strip():
        raise ValidationError(
            "coverage", f"The replacement prompt for clip {target} is empty."
        )
    if len(replacement) > MAX_OUTPUT_PROMPT_CHARS:
        raise ValidationError(
            "coverage",
            f"The replacement prompt for clip {target} is {len(replacement)} characters; the "
            f"limit is {MAX_OUTPUT_PROMPT_CHARS}.",
        )
    replaced_entries = tuple(
        ProposalEntry(clip_id=_text(getattr(entry, "clip_id", "")), prompt=replacement)
        if position == index
        else entry
        for position, entry in enumerate(entries)
    )
    return Proposal(
        schema_version=proposal.schema_version,
        base_fingerprint=proposal.base_fingerprint,
        entries=replaced_entries,
        identity=proposal_identity(
            base_fingerprint=proposal.base_fingerprint, entries=replaced_entries
        ),
        components=proposal.components,
    )


# --------------------------------------------------------------------------------------
# approval comparison
# --------------------------------------------------------------------------------------
def cross_store_matches(probe, carried) -> bool:
    """Whether ``carried`` is one of the other store's admissible publication values.

    ``probe`` is a zero-argument callable returning the other mode's published digests: a
    bare digest, or a small iterable of digests (its record identity and, when it has one,
    its issued approval token).  A probe that raises, or whose values are not digests, can
    only ever be a miss: a corrupted or unavailable other store never authorises a render.
    """
    if probe is None:
        return False
    try:
        issued = probe()
    except Exception:
        return False
    if isinstance(issued, (str, bytes, Mapping)):
        issued = (issued,)
    for value in issued or ():
        if isinstance(value, Mapping):
            value = value.get("identity")
        if not _is_digest(value) or not _is_digest(carried):
            continue
        try:
            if hmac.compare_digest(str(value), str(carried)):
                return True
        except (TypeError, ValueError):
            continue
    return False


def approval_matches(proposal, approval) -> bool:
    """Constant-form comparison of the opaque proposal identity.

    Both sides must be a 64-hex digest.  ``hmac.compare_digest`` raises ``TypeError`` for a
    string carrying non-ASCII characters, so a hand-edited widget value or a corrupted
    record can only ever be a miss here, never a raise.
    """
    if proposal is None:
        return False
    expected = getattr(proposal, "identity", "")
    if not _is_digest(expected):
        return False
    if not _is_digest(approval):
        return False
    return hmac.compare_digest(expected, approval)


def record_comparison_inputs(proposal) -> dict | None:
    """The previous side of :func:`approval_change_categories`, from a record alone."""
    if proposal is None:
        return None
    return {
        "components": dict(getattr(proposal, "components", {}) or {}),
        "covered": covered_clip_ids(proposal),
        "eligible": (),
    }


def _id_sequence(value: Any) -> tuple[str, ...] | None:
    if value is None or isinstance(value, (str, bytes, bytearray)):
        return None
    try:
        return tuple(str(item) for item in value)
    except TypeError:
        return None


def approval_change_categories(previous, current) -> tuple[str, ...]:
    """Sanitized change categories between two record-shaped comparisons.

    Both sides are ``record_comparison_inputs``-shaped mappings: ``components`` (the
    five ``COMPONENT_KEYS`` digests), ``covered`` and ``eligible`` clip-id sequences.
    Digests are compared, never raw text, and only closed-vocabulary members are
    returned, in the fixed order of ``_CHANGE_ORDER`` plus a trailing newly-eligible
    member.  An incomplete or out-of-vocabulary comparison yields
    ``(CHANGE_UNKNOWN,)`` so the caller never has to invent text.
    """
    if not isinstance(previous, Mapping) or not isinstance(current, Mapping):
        return (CHANGE_UNKNOWN,)
    required = ("components", "covered", "eligible")
    if any(key not in previous or key not in current for key in required):
        return (CHANGE_UNKNOWN,)
    previous_components = previous.get("components")
    current_components = current.get("components")
    previous_covered = previous.get("covered")
    current_eligible = current.get("eligible")
    if not isinstance(previous_components, Mapping) or not isinstance(current_components, Mapping):
        return (CHANGE_UNKNOWN,)
    if previous_covered is None or current_eligible is None:
        return (CHANGE_UNKNOWN,)
    if any(str(key) not in COMPONENT_KEYS for key in set(previous_components) | set(current_components)):
        return (CHANGE_UNKNOWN,)
    covered = _id_sequence(previous_covered)
    eligible = _id_sequence(current_eligible)
    if covered is None or eligible is None:
        return (CHANGE_UNKNOWN,)

    categories = [
        category
        for key, category in _CHANGE_ORDER
        if previous_components.get(key) != current_components.get(key)
    ]
    if any(clip_id not in covered for clip_id in eligible):
        categories.append(CHANGE_NEWLY_ELIGIBLE)
    return tuple(categories)


def resolve_proposal(record, *, base_fingerprint, eligible) -> dict:
    """The proposal-coverage table as pure logic: no I/O and no provider call.

    Returns ``{"action": "reuse" | "supplement" | "full", "requested_ids": tuple,
    "proposal": Proposal | None}``.
    """
    current_eligible = tuple(str(clip_id) for clip_id in (eligible or ()))
    if record is None or not isinstance(record, Proposal):
        return {"action": "full", "requested_ids": current_eligible, "proposal": None}
    if str(record.base_fingerprint) != str(base_fingerprint):
        return {"action": "full", "requested_ids": current_eligible, "proposal": None}
    uncovered = uncovered_clip_ids(record, current_eligible)
    if not uncovered:
        return {"action": "reuse", "requested_ids": (), "proposal": record}
    return {"action": "supplement", "requested_ids": uncovered, "proposal": record}


def request_required(verdict) -> bool:
    """Whether a verdict asks the provider for anything (the single zero-call rule).

    A ``full`` verdict over an empty eligible set requests no ids, so an empty
    requested set never calls the provider and never becomes an error.  This is not
    a write predicate: a record is written only when a proposal was produced.
    """
    if not isinstance(verdict, Mapping):
        return False
    return bool(verdict.get("requested_ids") or ())


# --------------------------------------------------------------------------------------
# carrier envelope grammar and prompt-only scope routing
# --------------------------------------------------------------------------------------
def _carrier_member(value, limit: int, label: str) -> str:
    """One required non-blank, bounded carrier member; the refusal never echoes it."""
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(
            "carrier", f"The enhancement approval envelope carries no {label}."
        )
    if len(value) > limit:
        raise ConfigurationError(
            "carrier",
            f"The enhancement approval envelope {label} is longer than the {limit}-character "
            "limit.",
        )
    return value


def _carrier_revision(value):
    """The FL2VA carried head revision: a JSON integer ``>= 0``, never a boolean or string."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigurationError(
            "carrier",
            "The enhancement approval envelope carries a revision that is not a "
            "non-negative integer.",
        )
    return value


def _carrier_fingerprint(value):
    """The FL2VA carried authored-input fingerprint: exactly 64 lowercase hex characters."""
    if not fl2va_fingerprint_is_canonical(value):
        raise ConfigurationError(
            "carrier",
            "The enhancement approval envelope carries a fingerprint that is not a canonical "
            "64-character digest.",
        )
    return value


def _carrier_snapshot(value):
    """The FL2VA Resume snapshot identity: exactly 64 lowercase hex characters."""
    if not fl2va_fingerprint_is_canonical(value):
        raise ConfigurationError(
            "carrier",
            "The enhancement approval envelope carries a snapshot identity that is not a "
            "canonical 64-character digest.",
        )
    return value


def _carrier_typed_pair(payload):
    """The bounded FL2VA ``revision``/``fingerprint`` pair: both or neither.

    Returns ``{}`` when neither member is present and ``{"revision": int, "fingerprint": str}``
    when both are.  A partial pair, and every wrong-typed member, is a bounded
    ``ConfigurationError("carrier", ...)`` whose message never echoes the value.
    """
    revision = payload.get("revision", _MISSING)
    fingerprint = payload.get("fingerprint", _MISSING)
    if revision is _MISSING and fingerprint is _MISSING:
        return {}
    if revision is _MISSING or fingerprint is _MISSING:
        raise ConfigurationError(
            "carrier",
            "The enhancement approval envelope carries only one of revision and fingerprint; "
            "the pair is both or neither.",
        )
    return {
        "revision": _carrier_revision(revision),
        "fingerprint": _carrier_fingerprint(fingerprint),
    }


def parse_carrier(value) -> Mapping[str, str]:
    """Parse the one-shot ``enhancement_approval`` carrier into its closed-set shape.

    Exactly five shapes are accepted: ``{"kind": "empty"}`` for an empty or whitespace
    value (an ordinary cacheable submission), ``{"kind": "approval", "identity": ...}`` for
    a current proposal identity, ``{"kind": "auto", "token": ...}`` for one deliberate
    Automatic Run, ``{"kind": "prepare"|"regenerate", "scope": ..., "nonce": ...}`` for
    the Manual prompt-only action, and ``{"kind": "resume", "snapshot": ...}`` for the one
    explicit Resume action.  Every other non-empty value is refused as a bounded
    ``ConfigurationError("carrier", ...)`` whose message never echoes the value.

    The FL2VA typed pair is the one bounded additive extension: a Manual or an Automatic
    envelope may additionally carry ``revision`` (a JSON integer ``>= 0``) together with
    ``fingerprint`` (a canonical 64-hex digest), and a partial pair is refused.  The
    ``resume`` kind is the second bounded shape: exactly ``kind``, ``snapshot`` (a canonical
    64-hex digest), ``revision`` and ``fingerprint``, with neither a scope nor a nonce.  The
    ``approval`` shape stays exactly the naked digest, because its revision/record-identity/
    approval-generation binding lives inside the opaque token itself; a Ref2VA request sends
    none of these members, so its carrier behaviour is unchanged.

    This is usable from the Extender's lazy hook: it reads no environment, writes no file,
    makes no provider call, and a JSON-decodable but semantically unknown value can only
    fail through the typed configuration error above.
    """
    text = _text(value).strip()
    if not text:
        return {"kind": "empty"}
    if len(text) > MAX_CARRIER_CHARS:
        raise ConfigurationError(
            "carrier",
            f"The enhancement approval value is longer than the {MAX_CARRIER_CHARS}-character "
            "limit.",
        )
    if _is_digest(text):
        return {"kind": "approval", "identity": text}
    try:
        payload = json.loads(text)
    except ValueError:
        raise ConfigurationError(
            "carrier",
            "The enhancement approval value is neither a proposal identity nor a JSON action "
            "envelope.",
        ) from None
    if not isinstance(payload, Mapping):
        raise ConfigurationError(
            "carrier", "The enhancement approval envelope is not a JSON object."
        )
    kind = payload.get("kind")
    if not isinstance(kind, str) or kind not in FL2VA_CARRIER_KINDS:
        raise ConfigurationError(
            "carrier", "The enhancement approval envelope names an unrecognised action."
        )
    pair = _carrier_typed_pair(payload)
    if kind == "resume":
        # The one explicit Resume action (D-11a): its own bounded kind, exactly these four
        # members, and no scope/nonce (a resume originates no provider request, so its
        # correlation identity is the snapshot digest itself).
        if set(payload) - {"kind", "snapshot", "revision", "fingerprint"}:
            raise ConfigurationError(
                "carrier",
                "The Resume envelope carries a member outside its kind, snapshot, revision "
                "and fingerprint.",
            )
        revision = payload.get("revision", _MISSING)
        fingerprint = payload.get("fingerprint", _MISSING)
        if revision is _MISSING or fingerprint is _MISSING:
            raise ConfigurationError(
                "carrier",
                "The Resume envelope requires both the revision and the fingerprint.",
            )
        return {
            "kind": "resume",
            "snapshot": _carrier_snapshot(payload.get("snapshot")),
            "revision": _carrier_revision(revision),
            "fingerprint": _carrier_fingerprint(fingerprint),
        }
    if kind == "auto":
        if set(payload) - {"kind", "token", "revision", "fingerprint"}:
            raise ConfigurationError(
                "carrier", "The Automatic enhancement envelope carries an unexpected member."
            )
        parsed = {
            "kind": "auto",
            "token": _carrier_member(
                payload.get("token"), MAX_CARRIER_TOKEN_CHARS, "Automatic run token"
            ),
        }
        parsed.update(pair)
        return parsed
    if set(payload) - {"kind", "scope", "nonce", "revision", "fingerprint"}:
        raise ConfigurationError(
            "carrier",
            "The Manual enhancement envelope carries a member outside its kind, scope, "
            "nonce, revision and fingerprint.",
        )
    parsed = {
        "kind": kind,
        "scope": _carrier_member(payload.get("scope"), MAX_CARRIER_SCOPE_CHARS, "action scope"),
        "nonce": _carrier_member(payload.get("nonce"), MAX_CARRIER_TOKEN_CHARS, "action nonce"),
    }
    parsed.update(pair)
    return parsed


def _record_identity(record) -> str | None:
    """The stored record's identity, or ``None`` when no record was current."""
    identity = getattr(record, "identity", None)
    return identity if _is_digest(identity) else None


def _plan(requested_ids, write: str, replace_clip_id, expected_identity) -> dict:
    """One action plan; a plan that requests nothing can never publish anything.

    ``write`` is the action's publication permission, derived here once: with no requested
    id there is no provider result to publish, and a ``full`` write over an empty requested
    set could only replace the reviewed record with an empty proposal.  The spec's
    "No work for an empty eligible set" rule is therefore structural, not caller discipline.
    """
    requested = tuple(requested_ids or ())
    if not requested:
        write = "none"
        replace_clip_id = None
    return {
        "requested_ids": requested,
        "write": write,
        "replace_clip_id": replace_clip_id,
        "expected_identity": expected_identity,
    }


def action_plan(record, *, base_fingerprint, eligible, action) -> Mapping[str, Any]:
    """The prompt-only action plan: what to request and how a result may be published.

    ``prepare`` completes the current record's coverage (``reuse``, ``supplement`` or
    ``full``, exactly the :func:`resolve_proposal` verdict), while ``regenerate`` requests
    either the whole eligible set in one call or exactly one clip that the current record
    already covers.  ``request_required`` on the result stays the single zero-call rule, so
    an empty requested set can never call the provider, and :func:`_plan` turns the same
    empty set into ``write="none"``, so it can never publish an empty proposal over the
    reviewed record either (an all-validated timeline has nothing to regenerate).

    A one-clip regeneration the current record cannot support is refused here with no ids
    requested, so nothing is ever requested for a proposal the user is not looking at; a
    validated clip is never a regeneration target because it is already outside
    ``eligible_clip_ids``.  The returned ``expected_identity`` is the identity of the record
    this plan was derived from (``None`` when no record was current), which is what
    :func:`publish_proposal` compares before it replaces it.  Pure: no I/O, no provider
    call, no environment read.
    """
    if not isinstance(action, Mapping) or action.get("kind") not in ("prepare", "regenerate"):
        raise ConfigurationError(
            "carrier", "The enhancement approval envelope names no Manual prompt-only action."
        )
    requested = tuple(str(clip_id) for clip_id in (eligible or ()))
    expected_identity = _record_identity(record)
    kind = action.get("kind")
    if kind == "prepare":
        verdict = resolve_proposal(
            record, base_fingerprint=base_fingerprint, eligible=requested
        )
        if verdict["action"] == "reuse":
            return _plan((), "none", None, expected_identity)
        write = "merge" if verdict["action"] == "supplement" else "full"
        return _plan(verdict["requested_ids"], write, None, expected_identity)
    scope = action.get("scope")
    if scope == SCOPE_ALL:
        return _plan(requested, "full", None, expected_identity)
    clip_id = _text(scope).strip()
    verdict = resolve_proposal(record, base_fingerprint=base_fingerprint, eligible=requested)
    if verdict["action"] != "reuse":
        raise ValidationError(
            "coverage",
            "A single-clip regeneration needs a current, complete proposal; prepare the "
            "prompts first.",
        )
    if clip_id not in requested or clip_id not in set(covered_clip_ids(record)):
        raise ValidationError(
            "coverage",
            "That clip cannot be regenerated: it is validated, outside the eligible set, or "
            "not covered by the current proposal.",
        )
    return _plan((clip_id,), "replace", clip_id, expected_identity)


# --------------------------------------------------------------------------------------
# proposal record store: bounded, atomic, owner-scoped
# --------------------------------------------------------------------------------------
def proposal_root(cache_root) -> Path:
    """``<cache_root>/prompt_enhancement``; the caller passes the Extender cache root."""
    return Path(cache_root) / PROPOSAL_DIR_NAME


def record_stem(owner) -> str:
    """A sanitized owner stem mirroring ``motion_context_disk._safe_name``.

    Never a path fragment from user input: separators, drive colons and every other
    character outside ``[A-Za-z0-9._-]`` are replaced.
    """
    value = str(owner if owner is not None else "").strip()
    value = _OWNER_PATTERN.sub("_", value).strip("._")
    return value or _OWNER_FALLBACK


def _record_payload(proposal) -> dict:
    return {
        "schema_version": int(proposal.schema_version),
        "base_fingerprint": proposal.base_fingerprint,
        "identity": proposal.identity,
        "entries": [
            {"clip_id": entry.clip_id, "prompt": entry.prompt}
            for entry in (proposal.entries or ())
        ],
        "components": dict(proposal.components or {}),
    }


def _unlink_quietly(path) -> None:
    try:
        Path(path).unlink()
    except OSError:
        pass


def _ring_files(root: Path, stem: str) -> list:
    """``(index, path)`` for the ``<stem>.<n>.json`` history ring."""
    prefix = stem + "."
    found = []
    try:
        names = os.listdir(root)
    except OSError:
        return found
    for name in names:
        if not name.startswith(prefix) or not name.endswith(_RECORD_SUFFIX):
            continue
        middle = name[len(prefix) : -len(_RECORD_SUFFIX)]
        if middle.isdigit():
            found.append((int(middle), root / name))
    return found


def _rotate_records(root: Path, stem: str, keep: int) -> None:
    """Shift the newest-wins ring so at most ``keep`` records remain after a write."""
    for index, path in sorted(_ring_files(root, stem), reverse=True):
        if index + 1 >= keep:
            _unlink_quietly(path)
        else:
            os.replace(path, root / f"{stem}.{index + 1}{_RECORD_SUFFIX}")
    newest = root / f"{stem}{_RECORD_SUFFIX}"
    if keep <= 1:
        _unlink_quietly(newest)
    elif newest.exists():
        os.replace(newest, root / f"{stem}.1{_RECORD_SUFFIX}")


def read_proposal(cache_root, owner) -> Proposal | None:
    """Read the newest record for ``owner``; every hostile input reads back as None.

    A missing record, unreadable bytes, invalid JSON, an unknown ``schema_version``,
    a wrong shape (including a missing or malformed ``components`` mapping, a value that is
    not a 64-hex digest for one of ``COMPONENT_KEYS``, or a stored identity that is not a
    digest at all) and an oversized record all return ``None``.  This never raises into the
    node.
    """
    path = proposal_root(cache_root) / (record_stem(owner) + _RECORD_SUFFIX)
    try:
        with open(path, "rb") as handle:
            raw = handle.read(PROPOSAL_MAX_BYTES + 1)
    except (OSError, ValueError):
        return None
    if len(raw) > PROPOSAL_MAX_BYTES:
        return None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return _proposal_from_payload(payload)


def _proposal_from_payload(payload) -> Proposal | None:
    if not isinstance(payload, Mapping):
        return None
    version = payload.get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int):
        return None
    if version != PROPOSAL_SCHEMA_VERSION:
        return None
    base = payload.get("base_fingerprint")
    identity = payload.get("identity")
    raw_entries = payload.get("entries")
    raw_components = payload.get("components")
    if not isinstance(base, str) or not base:
        return None
    if not isinstance(identity, str) or not identity:
        return None
    # A stored identity is only comparable as a digest: ``hmac.compare_digest`` raises
    # ``TypeError`` for a string carrying non-ASCII characters, and this reader promises
    # that every hostile input reads back as ``None`` instead of raising into the node.
    if not _is_digest(identity):
        return None
    if not isinstance(raw_entries, (list, tuple)):
        return None
    if not isinstance(raw_components, Mapping):
        return None
    entries = []
    for item in raw_entries:
        if not isinstance(item, Mapping):
            return None
        clip_id = item.get("clip_id")
        prompt = item.get("prompt")
        if not isinstance(clip_id, str) or not clip_id:
            return None
        if not isinstance(prompt, str):
            return None
        entries.append(ProposalEntry(clip_id=clip_id, prompt=prompt))
    components = {}
    for key in COMPONENT_KEYS:
        value = raw_components.get(key)
        if not _is_digest(value):
            return None
        components[key] = value
    # The stored identity is never trusted: recomputing it from the base fingerprint and the
    # ordered entries makes the record self-verifying.  A record whose identity does not
    # match its own contents (a corrupted or older-format file) is unusable, so it is treated
    # exactly like a missing record instead of covering entries that identity never covered.
    expected_identity = proposal_identity(base_fingerprint=base, entries=entries)
    if not hmac.compare_digest(expected_identity, identity):
        return None
    return Proposal(
        schema_version=PROPOSAL_SCHEMA_VERSION,
        base_fingerprint=base,
        entries=tuple(entries),
        identity=identity,
        components=components,
    )


def write_proposal(cache_root, owner, proposal) -> None:
    """Atomically write the newest record for ``owner`` into a bounded history.

    Canonical JSON; a ``PROPOSAL_MAX_BYTES`` cap (over-cap -> ``EnhancementError``,
    nothing written); temp file + ``flush`` + ``os.fsync`` + ``os.replace`` so a
    reader never sees a partial record; at most ``PROPOSAL_KEEP`` records per owner
    (``<stem>.<n>.json`` newest-wins ring, ``<stem>.json`` for the newest).  The
    record contains no image bytes, no audio bytes or identities, no key, no raw
    error text and no raw brief/system-prompt/model text.
    """
    payload = _record_payload(proposal)
    try:
        data = _canonical_json(payload).encode("utf-8")
    except (TypeError, ValueError):
        raise EnhancementError("write", "Proposal record could not be serialized.") from None
    if len(data) > PROPOSAL_MAX_BYTES:
        raise EnhancementError("write", "Proposal record exceeds the maximum size.")
    root = proposal_root(cache_root)
    stem = record_stem(owner)
    temp_path = root / (stem + _RECORD_SUFFIX + ".tmp")
    try:
        root.mkdir(parents=True, exist_ok=True)
        try:
            with open(temp_path, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            _rotate_records(root, stem, PROPOSAL_KEEP)
            os.replace(temp_path, root / (stem + _RECORD_SUFFIX))
        finally:
            _unlink_quietly(temp_path)
    except OSError:
        raise EnhancementError("write", "Proposal record could not be written.") from None


def publish_proposal(cache_root, owner, proposal, *, expected_identity) -> bool:
    """Compare-and-swap publication of one proposal record.

    The write happens only when the record the proposal was derived from is still the
    stored one: the current record's identity must equal ``expected_identity``, and
    ``None`` means "no record was current".  A mismatch returns ``False`` and writes
    nothing at all - no temp file, no ring rotation, no partial record - so the caller can
    re-resolve once and surface a bounded write error on a second mismatch.  On a match the
    existing atomic, bounded, newest-wins writer is reused unchanged, so the stored record
    format (and every record written by earlier code) stays readable and recomputable.
    """
    current = read_proposal(cache_root, owner)
    current_identity = current.identity if current is not None else None
    if current_identity != expected_identity:
        return False
    write_proposal(cache_root, owner, proposal)
    return True


# --------------------------------------------------------------------------------------
# FL2VA head record: distinct store, one non-evictable transaction, pure transitions
# --------------------------------------------------------------------------------------
def fl2va_record_path(cache_root, owner) -> Path:
    """``<cache_root>/prompt_enhancement/<owner-stem>.fl2va.json``.

    Same owner-scoped directory as the Ref2VA proposal record and a distinct file, so the
    two modes never read each other and an FL2VA approval can never admit a Ref2VA render.
    """
    return proposal_root(cache_root) / (record_stem(owner) + FL2VA_RECORD_SUFFIX)


def fl2va_fingerprint_is_canonical(value) -> bool:
    """Exactly 64 lowercase hex characters, nothing else.

    A hex-shaped string is not enough: the declaration route validates this shape, and the
    execution path *recomputes* the fingerprint from the resolved authored inputs and
    compares it with the submitted value inside the same operation, so a shape-valid but
    wrong fingerprint is refused as stale instead of trusted.
    """
    if not isinstance(value, str) or len(value) != _DIGEST_CHARS:
        return False
    return all(character in _HEX_DIGITS for character in value)


def _fl2va_recipe_index(value):
    """One authored integer in the fingerprint recipe: never coerced from text or a float.

    A numeric string and a float are recorded as a tagged pair, so a caller that passes
    ``"131"`` or ``131.0`` can never produce the digest of the integer ``131``.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return ["not-an-integer", _text(value)]
    return value


def _fl2va_recipe_anchor(value) -> dict:
    """One clip's First/Last presence flags from a mapping, a sequence or an attribute pair."""
    if isinstance(value, Mapping):
        return {"first": bool(value.get("first")), "last": bool(value.get("last"))}
    if isinstance(value, str):
        return {"first": "first" in value, "last": "last" in value}
    if isinstance(value, (list, tuple, set, frozenset)):
        return {"first": "first" in value, "last": "last" in value}
    return {
        "first": bool(getattr(value, "first", False)),
        "last": bool(getattr(value, "last", False)),
    }


def fl2va_input_fingerprint(
    *, mode, brief, system_prompt, model, clip_ids, timing, anchors, guide_rows
) -> str:
    """The **one** authored-input fingerprint recipe (the FL2VA base fingerprint).

    sha256 over the canonical JSON (sorted keys, compact separators, ASCII) of a versioned
    mapping that covers exactly the authored values a proposal depends on: the enhancement
    mode, the brief, the system instructions/model, the ordered clip ids, each clip's aligned
    integer timing, the role-bound First/Last presence and the ordered guide rows with their
    ownership and authored indices.

    It excludes seeds, validation/lock state, generated prompts, the proposal identity, the
    approval generation and every render/cache transient, so a reformat that changes no
    authored value cannot advance the head.  The canonical form covers ``frame_count`` (the
    aligned authority) and never a raw duration, so ``15.00`` and ``15.01`` seconds produce
    the same digest while a numeric string never stands in for an integer.
    """
    timing_view = {}
    for clip_id in (clip_ids or ()):
        key = _text(clip_id)
        value = timing.get(key) if isinstance(timing, Mapping) else None
        fields = value if isinstance(value, Mapping) else {}
        timing_view[key] = {
            "frame_count": _fl2va_recipe_index(fields.get("frame_count", 0)),
            "fps": _fl2va_recipe_index(fields.get("fps", FPS)),
        }
    anchor_view = {}
    for clip_id in (clip_ids or ()):
        key = _text(clip_id)
        value = anchors.get(key) if isinstance(anchors, Mapping) else None
        anchor_view[key] = _fl2va_recipe_anchor(value) if value is not None else {
            "first": False,
            "last": False,
        }
    guide_view = {}
    for clip_id in (clip_ids or ()):
        key = _text(clip_id)
        value = guide_rows.get(key) if isinstance(guide_rows, Mapping) else None
        guide_view[key] = [
            [
                row.guide_id,
                row.frame_asset,
                _fl2va_recipe_index(row.frame_idx),
                row.timing_mode,
            ]
            for row in _guide_rows(value)
        ]
    payload = {
        "v": FL2VA_FINGERPRINT_VERSION,
        "mode": normalize_mode(mode),
        "brief": normalize_brief(brief),
        "system_prompt": _text(system_prompt),
        "model": _text(model),
        "clip_ids": [_text(item) for item in (clip_ids or ())],
        "timing": timing_view,
        "anchors": anchor_view,
        "guides": guide_view,
    }
    return _digest(payload)


def _fl2va_guide_payload(guide) -> dict:
    return {
        "guide_id": _text(getattr(guide, "guide_id", "")),
        "frame_asset": _text(getattr(guide, "frame_asset", "")),
        "authored_frame_idx": getattr(guide, "authored_frame_idx", None),
        "timing_mode": _text(getattr(guide, "timing_mode", "")),
    }


def _fl2va_entry_payload(entry) -> dict:
    return {
        "clip_id": _text(getattr(entry, "clip_id", "")),
        "prompt": _text(getattr(entry, "prompt", "")),
        "guides": [_fl2va_guide_payload(guide) for guide in (getattr(entry, "guides", ()) or ())],
        "frame_count": _int_value(getattr(entry, "frame_count", 0)),
        "guide_frames": [
            [_text(pair[0]), _int_value(pair[1])]
            for pair in (getattr(entry, "guide_frames", ()) or ())
            if isinstance(pair, (list, tuple)) and len(pair) == 2
        ],
    }


def fl2va_record_identity(
    *, schema, mode, schema_id, head_revision, fingerprint, coverage, entries
) -> str:
    """sha256 over the canonical JSON of exactly the published-content members.

    ``entries`` may be :class:`Fl2vaEntry` values or the plain mapping form the record
    payload stores; both normalize to the same canonical entry shape, so the writer and the
    tolerant reader compute one identity from one recipe.
    """
    payload = {
        "v": FL2VA_RECORD_SCHEMA,
        "schema": _int_value(schema),
        "mode": _text(mode),
        "schema_id": _text(schema_id),
        "head_revision": _int_value(head_revision),
        "fingerprint": _text(fingerprint),
        "coverage": [_text(item) for item in (coverage or ())],
        "entries": [
            entry if isinstance(entry, Mapping) else _fl2va_entry_payload(entry)
            for entry in (entries or ())
        ],
    }
    return _digest(payload)


def _fl2va_payload(record) -> dict:
    """The canonical record payload: no timestamp, no runtime digest, deterministic bytes."""
    return {
        "schema": FL2VA_RECORD_SCHEMA,
        "mode": _text(record.mode),
        "schema_id": _text(record.schema_id),
        "project_token": _text(record.project_token),
        "head_revision": _int_value(record.head_revision),
        "record_identity": _text(record.record_identity),
        "approval_generation": _int_value(record.approval_generation),
        "action_state": _text(record.action_state),
        "fingerprint": _text(record.fingerprint),
        "coverage": [_text(item) for item in (record.coverage or ())],
        "entries": [_fl2va_entry_payload(entry) for entry in (record.entries or ())],
        "applied": _jsonable(dict(record.applied or {})),
        "snapshot": _jsonable(dict(record.snapshot)) if isinstance(record.snapshot, Mapping) else None,
        "processed_request_ids": [_text(item) for item in (record.processed_request_ids or ())],
        "last_declaration_seq": _int_value(record.last_declaration_seq),
    }


def _fl2va_ring_files(root: Path, stem: str) -> list:
    """``(index, path)`` for the ``<stem>.fl2va.<n>.json`` history ring."""
    prefix = stem + FL2VA_RECORD_SUFFIX[:-len(".json")] + "."
    found = []
    try:
        names = os.listdir(root)
    except OSError:
        return found
    for name in names:
        if not name.startswith(prefix) or not name.endswith(_RECORD_SUFFIX):
            continue
        middle = name[len(prefix): -len(_RECORD_SUFFIX)]
        if middle.isdigit():
            found.append((int(middle), root / name))
    return found


def _rotate_fl2va_records(root: Path, stem: str, keep: int) -> None:
    """Shift the newest-wins FL2VA ring so at most ``keep`` records remain after a write."""
    base = stem + FL2VA_RECORD_SUFFIX[:-len(".json")]
    for index, path in sorted(_fl2va_ring_files(root, stem), reverse=True):
        if index + 1 >= keep:
            _unlink_quietly(path)
        else:
            os.replace(path, root / f"{base}.{index + 1}{_RECORD_SUFFIX}")
    newest = root / (stem + FL2VA_RECORD_SUFFIX)
    if keep <= 1:
        _unlink_quietly(newest)
    elif newest.exists():
        os.replace(newest, root / f"{base}.1{_RECORD_SUFFIX}")


def read_fl2va_record(cache_root, owner) -> Fl2vaRecord | None:
    """Read the newest FL2VA record for ``owner``; every hostile input reads as ``None``.

    A missing record, unreadable bytes, invalid JSON, an unknown schema, a non-mapping or
    wrong-typed payload, an oversized file and a payload whose recomputed identity does not
    match the stored one all return ``None``.  It never raises into the node and never
    repairs a damaged payload into a plausible record.
    """
    path = fl2va_record_path(cache_root, owner)
    try:
        with open(path, "rb") as handle:
            raw = handle.read(FL2VA_RECORD_MAX_BYTES + 1)
    except (OSError, ValueError):
        return None
    if len(raw) > FL2VA_RECORD_MAX_BYTES:
        return None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return _fl2va_record_from_payload(payload)


def _fl2va_record_from_payload(payload) -> Fl2vaRecord | None:
    if not isinstance(payload, Mapping):
        return None
    if _int_value(payload.get("schema")) != FL2VA_RECORD_SCHEMA:
        return None
    if isinstance(payload.get("schema"), bool) or not isinstance(payload.get("schema"), int):
        return None
    mode = payload.get("mode")
    schema_id = payload.get("schema_id")
    token = payload.get("project_token")
    revision = payload.get("head_revision")
    identity = payload.get("record_identity")
    generation = payload.get("approval_generation")
    action_state = payload.get("action_state")
    fingerprint = payload.get("fingerprint")
    coverage = payload.get("coverage")
    raw_entries = payload.get("entries")
    applied = payload.get("applied")
    snapshot = payload.get("snapshot")
    processed = payload.get("processed_request_ids")
    declaration = payload.get("last_declaration_seq")
    if mode != "fl2va" or not isinstance(schema_id, str) or not schema_id:
        return None
    if not isinstance(token, str) or not token or len(token) > MAX_CARRIER_TOKEN_CHARS:
        return None
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        return None
    if not fl2va_fingerprint_is_canonical(identity):
        return None
    if isinstance(generation, bool) or not isinstance(generation, int) or generation < 0:
        return None
    if action_state not in FL2VA_ACTION_STATES:
        return None
    if not fl2va_fingerprint_is_canonical(fingerprint):
        return None
    if not isinstance(coverage, (list, tuple)) or not all(
        isinstance(item, str) and item for item in coverage
    ):
        return None
    if not isinstance(raw_entries, (list, tuple)):
        return None
    entries = []
    for raw in raw_entries:
        entry = _fl2va_entry_from_payload(raw)
        if entry is None:
            return None
        entries.append(entry)
    if not isinstance(applied, Mapping):
        return None
    applied_view = {}
    for clip_id, guides in applied.items():
        if not isinstance(clip_id, str) or not clip_id or not isinstance(guides, Mapping):
            return None
        guide_view = {}
        for guide_id, frame in guides.items():
            if not isinstance(guide_id, str) or not guide_id or not isinstance(frame, Mapping):
                return None
            image_id = frame.get("image_id")
            frame_idx = frame.get("frame_idx")
            if not isinstance(image_id, str):
                return None
            if isinstance(frame_idx, bool) or not isinstance(frame_idx, int):
                return None
            guide_view[guide_id] = {"image_id": image_id, "frame_idx": frame_idx}
        applied_view[clip_id] = guide_view
    if snapshot is not None and not isinstance(snapshot, Mapping):
        return None
    if not isinstance(processed, (list, tuple)) or len(processed) > MAX_PROCESSED_REQUEST_IDS:
        return None
    if not all(isinstance(item, str) and item for item in processed):
        return None
    if isinstance(declaration, bool) or not isinstance(declaration, int) or declaration < 0:
        return None
    expected_identity = fl2va_record_identity(
        schema=FL2VA_RECORD_SCHEMA,
        mode=mode,
        schema_id=schema_id,
        head_revision=revision,
        fingerprint=fingerprint,
        coverage=coverage,
        entries=payload.get("entries") or (),
    )
    if not hmac.compare_digest(expected_identity, identity):
        return None
    return Fl2vaRecord(
        schema=FL2VA_RECORD_SCHEMA,
        mode="fl2va",
        schema_id=schema_id,
        project_token=token,
        head_revision=revision,
        record_identity=identity,
        approval_generation=generation,
        action_state=action_state,
        fingerprint=fingerprint,
        coverage=tuple(coverage),
        entries=tuple(entries),
        applied=applied_view,
        snapshot=dict(snapshot) if isinstance(snapshot, Mapping) else None,
        processed_request_ids=tuple(processed),
        last_declaration_seq=declaration,
    )


def _fl2va_entry_from_payload(raw) -> Fl2vaEntry | None:
    if not isinstance(raw, Mapping):
        return None
    clip_id = raw.get("clip_id")
    prompt = raw.get("prompt")
    guides = raw.get("guides")
    frame_count = raw.get("frame_count")
    guide_frames = raw.get("guide_frames", ())
    if not isinstance(clip_id, str) or not clip_id or not isinstance(prompt, str):
        return None
    if isinstance(frame_count, bool) or not isinstance(frame_count, int) or frame_count < 0:
        return None
    if not isinstance(guides, (list, tuple)):
        return None
    guide_rows = []
    for guide in guides:
        if not isinstance(guide, Mapping):
            return None
        guide_id = guide.get("guide_id")
        frame_asset = guide.get("frame_asset")
        timing_mode = guide.get("timing_mode")
        if not isinstance(guide_id, str) or not guide_id:
            return None
        if not isinstance(frame_asset, str) or not isinstance(timing_mode, str):
            return None
        guide_rows.append(
            Fl2vaGuideEntry(
                guide_id=guide_id,
                frame_asset=frame_asset,
                authored_frame_idx=guide.get("authored_frame_idx"),
                timing_mode=timing_mode,
            )
        )
    if not isinstance(guide_frames, (list, tuple)):
        return None
    pairs = []
    for pair in guide_frames:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            return None
        guide_id, index = pair
        if not isinstance(guide_id, str) or not guide_id:
            return None
        if isinstance(index, bool) or not isinstance(index, int):
            return None
        pairs.append((guide_id, index))
    return Fl2vaEntry(
        clip_id=clip_id,
        prompt=prompt,
        guides=tuple(guide_rows),
        frame_count=frame_count,
        guide_frames=tuple(pairs),
    )


def write_fl2va_record(cache_root, owner, record) -> Fl2vaRecord:
    """Atomically write one FL2VA record, rotating the newest-wins ring exactly once.

    Canonical JSON, bounded by :data:`FL2VA_RECORD_MAX_BYTES`, temp file in the same
    directory plus ``flush``/``fsync``/``os.replace``, so a reader never sees a partial
    record; a failed write leaves no partial file and no ``.tmp`` residue.  The payload
    carries no timestamp and no digest of a runtime value, so an unchanged record serializes
    byte-identically.
    """
    payload = _fl2va_payload(record)
    try:
        data = _canonical_json(payload).encode("utf-8")
    except (TypeError, ValueError):
        raise EnhancementError("write", "FL2VA record could not be serialized.") from None
    if len(data) > FL2VA_RECORD_MAX_BYTES:
        raise EnhancementError("write", "FL2VA record exceeds the maximum size.")
    root = proposal_root(cache_root)
    stem = record_stem(owner)
    temp_path = root / (stem + FL2VA_RECORD_SUFFIX + ".tmp")
    try:
        root.mkdir(parents=True, exist_ok=True)
        try:
            with open(temp_path, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            _rotate_fl2va_records(root, stem, FL2VA_RECORD_KEEP)
            os.replace(temp_path, root / (stem + FL2VA_RECORD_SUFFIX))
        finally:
            _unlink_quietly(temp_path)
    except OSError:
        raise EnhancementError("write", "FL2VA record could not be written.") from None
    return record


def _fl2va_pid_is_alive(pid) -> bool:
    """Whether ``pid`` provably refers to a running process (never a signal-sending probe)."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x1000, False, int(pid))
            if not handle:
                return False
            kernel32.CloseHandle(handle)
            return True
        except Exception:
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _fl2va_lock_is_stale(path: Path) -> bool:
    """Whether an existing lock file may be taken over: unreadable, or its holder is dead."""
    try:
        raw = path.read_bytes()
    except OSError:
        return True
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return True
    if not isinstance(payload, Mapping):
        return True
    return not _fl2va_pid_is_alive(payload.get("pid"))


@contextlib.contextmanager
def _fl2va_head_transaction(cache_root, owner):
    """The one non-evictable arrival/commit arbiter for one owner.

    An exclusive lock file ``<owner-stem>.fl2va.lock`` is created ``O_CREAT|O_EXCL`` and
    carries the holder PID plus a lease timestamp; it is held for the whole read-compare-write
    of the record, so declarations, submissions and terminal results are one total arrival
    order per owner.  A second entrant polls to :data:`FL2VA_LOCK_WAIT_SECONDS` and then
    refuses with :class:`Fl2vaHeadBusy` - it never waits forever and never proceeds unlocked.
    The lease is refreshed only by its holder and is taken over only when the recorded PID is
    provably not alive (or the lock file is unreadable), so a holder that dies leaves a lock
    file the next entrant recovers deterministically and a live holder is never evicted.
    """
    root = proposal_root(cache_root)
    root.mkdir(parents=True, exist_ok=True)
    path = root / (record_stem(owner) + FL2VA_LOCK_SUFFIX)
    deadline = time.monotonic() + FL2VA_LOCK_WAIT_SECONDS
    while True:
        try:
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            if _fl2va_lock_is_stale(path):
                _unlink_quietly(path)
                continue
            if time.monotonic() >= deadline:
                raise Fl2vaHeadBusy() from None
            time.sleep(FL2VA_LOCK_POLL_SECONDS)
            continue
        except OSError:
            raise EnhancementError(
                "transaction", "The FL2VA enhancement transaction could not be opened."
            ) from None
        try:
            lease = _canonical_json({"pid": os.getpid(), "lease": time.time()}).encode("utf-8")
            os.write(handle, lease)
            os.fsync(handle)
        finally:
            os.close(handle)
        break
    try:
        yield path
    finally:
        _unlink_quietly(path)


def new_fl2va_record(
    *,
    mode,
    schema_id,
    fingerprint,
    coverage,
    action_state,
    project_token=None,
) -> Fl2vaRecord:
    """One freshly created head: revision 0, a server-minted token, no entries yet.

    The token is minted here, once, by the backend; the browser only ever learns it from the
    server's readback.  It is an opaque continuity binding, explicitly not an authentication
    claim (ComfyUI has no per-user authentication).
    """
    token = _text(project_token)
    if not token:
        token = secrets.token_hex(FL2VA_PROJECT_TOKEN_BYTES)
    entries: tuple[Fl2vaEntry, ...] = ()
    covered = tuple(_text(item) for item in (coverage or ()))
    return Fl2vaRecord(
        schema=FL2VA_RECORD_SCHEMA,
        mode="fl2va",
        schema_id=_text(schema_id) or FL2VA_SCHEMA_ID,
        project_token=token,
        head_revision=0,
        record_identity=fl2va_record_identity(
            schema=FL2VA_RECORD_SCHEMA,
            mode="fl2va",
            schema_id=_text(schema_id) or FL2VA_SCHEMA_ID,
            head_revision=0,
            fingerprint=_text(fingerprint),
            coverage=covered,
            entries=entries,
        ),
        approval_generation=0,
        action_state=action_state if action_state in FL2VA_ACTION_STATES else "idle",
        fingerprint=_text(fingerprint),
        coverage=covered,
        entries=entries,
        applied={},
        snapshot=None,
        processed_request_ids=(),
        last_declaration_seq=0,
    )


def fl2va_record_invalidated(record) -> Fl2vaRecord | None:
    """The same head with every reviewed entry and its coverage dropped.

    An arrival that reports an authored change this process cannot attribute costs the whole
    published proposal: the entries were authored for the previous inputs and the coverage
    described them, so neither may outlive the fingerprint they were reviewed with.  The
    revision, the project token, the approval generation, the applied-frame mirror and the
    snapshot are carried over unchanged - it is one pure content transition, and the caller
    that advances the head passes the result to :func:`advance_fl2va_head`, which stamps the
    new revision, fingerprint and action state in the one atomic write.  ``record_identity``
    is recomputed over the emptied content, so a token or identity taken for the dropped
    entries can never admit again.
    """
    if record is None:
        return None
    return Fl2vaRecord(
        schema=record.schema,
        mode=record.mode,
        schema_id=record.schema_id,
        project_token=record.project_token,
        head_revision=int(record.head_revision),
        record_identity=fl2va_record_identity(
            schema=record.schema,
            mode=record.mode,
            schema_id=record.schema_id,
            head_revision=int(record.head_revision),
            fingerprint=record.fingerprint,
            coverage=(),
            entries=(),
        ),
        approval_generation=int(record.approval_generation),
        action_state=record.action_state,
        fingerprint=record.fingerprint,
        coverage=(),
        entries=(),
        applied=dict(record.applied or {}),
        snapshot=record.snapshot,
        processed_request_ids=tuple(record.processed_request_ids or ()),
        last_declaration_seq=int(record.last_declaration_seq),
    )


def advance_fl2va_head(
    record,
    *,
    mode,
    schema_id,
    fingerprint,
    coverage,
    action_state,
    last_declaration_seq=None,
) -> Fl2vaRecord:
    """One head-advancing arrival: a new record, or the same record when nothing moved.

    A changed fingerprint returns a **new** record with ``head_revision + 1``, a recomputed
    identity, the given action state (validated against the persisted subset) and every
    entry/applied/snapshot member carried over; an unchanged fingerprint with no new
    declaration sequence returns the record byte-identically, so the caller's identity
    comparison decides "no write" and the stored bytes are untouched.  ``record=None`` is a
    creation and delegates to :func:`new_fl2va_record`.
    """
    if record is None:
        return new_fl2va_record(
            mode=mode,
            schema_id=schema_id,
            fingerprint=fingerprint,
            coverage=coverage,
            action_state=action_state,
        )
    resolved_state = action_state if action_state in FL2VA_ACTION_STATES else record.action_state
    sequence = record.last_declaration_seq
    if isinstance(last_declaration_seq, int) and not isinstance(last_declaration_seq, bool):
        sequence = max(sequence, last_declaration_seq)
    if str(record.fingerprint) == _text(fingerprint):
        # An unchanged fingerprint writes nothing at all: the caller's identity comparison
        # is the one "changed?" decision, and the stored bytes stay untouched.
        return record
    revision = int(record.head_revision) + 1
    covered = tuple(_text(item) for item in (coverage if coverage is not None else record.coverage))
    schema = _text(schema_id) or record.schema_id
    return Fl2vaRecord(
        schema=FL2VA_RECORD_SCHEMA,
        mode="fl2va",
        schema_id=schema,
        project_token=record.project_token,
        head_revision=revision,
        record_identity=fl2va_record_identity(
            schema=FL2VA_RECORD_SCHEMA,
            mode="fl2va",
            schema_id=schema,
            head_revision=revision,
            fingerprint=_text(fingerprint),
            coverage=covered,
            entries=record.entries,
        ),
        approval_generation=int(record.approval_generation),
        action_state=resolved_state,
        fingerprint=_text(fingerprint),
        coverage=covered,
        entries=record.entries,
        applied=dict(record.applied or {}),
        # A head advance is a revocation cause (an authored edit, a guide-mode toggle or a
        # mode/project/workflow switch): the snapshot is cleared in this same atomic write,
        # so it can never survive the state it was admitted for.
        snapshot=None,
        processed_request_ids=tuple(record.processed_request_ids),
        last_declaration_seq=sequence,
    )


def fl2va_record_published(
    record,
    *,
    mode,
    schema_id,
    fingerprint,
    coverage,
    action_state,
    entries,
    applied=None,
    request_id=None,
    approval_generation=None,
) -> Fl2vaRecord:
    """The one publication transition: entries, resolved indices and the advanced head.

    An accepted publication derived from the current head advances record identity and the
    revision in **one** record, so it is impossible to persist the text without its resolved
    indices and impossible to publish two records for one acceptance.  The bounded
    submission replay ring gains ``request_id`` (newest last) when one is supplied, and the
    project token is preserved (or minted when the record is a creation).  The snapshot is
    cleared in this same write: a publication for a newer revision revokes it.

    ``approval_generation`` is the fresh generation the caller minted with
    :func:`fl2va_next_approval_generation`; omitted, the previous generation is carried (the
    pure transition's own pre-step-09 behaviour), so the store function alone never decides
    when an approval is superseded.
    """
    published_entries = tuple(entries or ())
    covered = tuple(_text(item) for item in (coverage or ()))
    schema = _text(schema_id) or (record.schema_id if record is not None else FL2VA_SCHEMA_ID)
    if record is None:
        base = new_fl2va_record(
            mode=mode,
            schema_id=schema,
            fingerprint=fingerprint,
            coverage=covered,
            action_state=action_state,
        )
    else:
        revision = int(record.head_revision) + 1
        base = Fl2vaRecord(
            schema=FL2VA_RECORD_SCHEMA,
            mode="fl2va",
            schema_id=schema,
            project_token=record.project_token,
            head_revision=revision,
            record_identity=record.record_identity,
            approval_generation=int(record.approval_generation),
            action_state=(
                action_state if action_state in FL2VA_ACTION_STATES else record.action_state
            ),
            fingerprint=_text(fingerprint),
            coverage=covered,
            entries=record.entries,
            applied=dict(record.applied or {}),
            snapshot=record.snapshot,
            processed_request_ids=tuple(record.processed_request_ids),
            last_declaration_seq=int(record.last_declaration_seq),
        )
    processed = base.processed_request_ids
    identifier = _text(request_id)
    if identifier and identifier not in processed:
        processed = (processed + (identifier,))[-MAX_PROCESSED_REQUEST_IDS:]
    revision = int(base.head_revision)
    generation = (
        int(base.approval_generation)
        if approval_generation is None
        else max(0, int(approval_generation))
    )
    return Fl2vaRecord(
        schema=FL2VA_RECORD_SCHEMA,
        mode="fl2va",
        schema_id=schema,
        project_token=base.project_token,
        head_revision=revision,
        record_identity=fl2va_record_identity(
            schema=FL2VA_RECORD_SCHEMA,
            mode="fl2va",
            schema_id=schema,
            head_revision=revision,
            fingerprint=base.fingerprint,
            coverage=covered,
            entries=published_entries,
        ),
        approval_generation=int(generation),
        action_state=base.action_state,
        fingerprint=base.fingerprint,
        coverage=covered,
        entries=published_entries,
        applied=_jsonable(dict(applied)) if isinstance(applied, Mapping) else dict(base.applied or {}),
        # A publication for a newer revision revokes the snapshot in the same atomic write.
        snapshot=None,
        processed_request_ids=processed,
        last_declaration_seq=int(base.last_declaration_seq),
    )


def fl2va_submission_verdict(record, *, carried_revision, fingerprint) -> Mapping[str, Any]:
    """The content-plus-revision admission table, pure and total (six rows).

    Equal revision with the head's fingerprint admits with no advance; equal revision with a
    different fingerprint admits and advances the head first; a behind revision with a
    different fingerprint is stale as ``revision``; a behind revision with the head's
    fingerprint is admitted with no new revision (the Prepare -> edit -> Prepare case);
    a revision ahead of the head is stale as ``ahead`` with a re-read requirement; and a
    missing or invalid carried revision is stale as ``revision``.  A missing record is head
    revision 0 with no fingerprint, so only a carried ``0`` can create it.
    """
    head_revision = 0 if record is None else int(record.head_revision)
    head_fingerprint = "" if record is None else _text(record.fingerprint)
    if (
        isinstance(carried_revision, bool)
        or not isinstance(carried_revision, int)
        or carried_revision < 0
    ):
        return {"kind": "stale", "reason": "revision"}
    if carried_revision > head_revision:
        return {"kind": "stale", "reason": "ahead", "reread": True}
    if carried_revision == head_revision:
        if _text(fingerprint) == head_fingerprint:
            return {"kind": "admit", "advance": False}
        return {"kind": "admit", "advance": True}
    if _text(fingerprint) == head_fingerprint:
        return {"kind": "admit", "advance": False}
    return {"kind": "stale", "reason": "revision"}


def fl2va_request_is_replay(record, request_id) -> bool:
    """Whether this request id was already processed by the record (a separate refusal)."""
    identifier = _text(request_id)
    if record is None or not identifier:
        return False
    return identifier in tuple(record.processed_request_ids or ())


def fl2va_record_processed(record, request_id) -> Fl2vaRecord:
    """The record with one request id appended to the bounded replay ring.

    Newest last, evicting the oldest at :data:`MAX_PROCESSED_REQUEST_IDS`; a duplicate id is
    a no-op, so the ring can never grow past its bound.  The head revision is unchanged:
    replay bookkeeping is not a revision event.
    """
    if record is None:
        return record
    identifier = _text(request_id)
    processed = tuple(record.processed_request_ids or ())
    if not identifier or identifier in processed:
        return record
    processed = (processed + (identifier,))[-MAX_PROCESSED_REQUEST_IDS:]
    return Fl2vaRecord(
        schema=record.schema,
        mode=record.mode,
        schema_id=record.schema_id,
        project_token=record.project_token,
        head_revision=int(record.head_revision),
        record_identity=record.record_identity,
        approval_generation=int(record.approval_generation),
        action_state=record.action_state,
        fingerprint=record.fingerprint,
        coverage=tuple(record.coverage),
        entries=tuple(record.entries),
        applied=dict(record.applied or {}),
        snapshot=record.snapshot,
        processed_request_ids=processed,
        last_declaration_seq=int(record.last_declaration_seq),
    )


def _fl2va_applied_view(rows) -> dict:
    """Normalize ``{guide_id: {image_id, frame_idx}}`` rows for the display mirror.

    The same shape the record reader validates, so a mirrored row always round-trips: a row
    with a non-string image identity or a non-integer index is dropped (the mirror is
    non-authoritative and must never make the record unreadable).
    """
    view = {}
    if not isinstance(rows, Mapping):
        return view
    for guide_id, row in rows.items():
        if not isinstance(guide_id, str) or not guide_id or not isinstance(row, Mapping):
            continue
        image_id = row.get("image_id")
        frame_idx = row.get("frame_idx")
        if image_id is not None and not isinstance(image_id, str):
            continue
        if isinstance(frame_idx, bool) or not isinstance(frame_idx, int):
            continue
        view[guide_id] = {
            "image_id": "" if image_id is None else image_id,
            "frame_idx": int(frame_idx),
        }
    return view


def _fl2va_reapplied(record, applied) -> Fl2vaRecord:
    """The record with a replacement ``applied`` mirror; every other member is identical.

    ``head_revision`` and ``record_identity`` are deliberately carried over unchanged: an
    applied-frame mirror update is not a head advance (the authoritative frames live in the
    FL2VA manifest descriptor, and both a pin and a Resume read the manifest).
    """
    return Fl2vaRecord(
        schema=record.schema,
        mode=record.mode,
        schema_id=record.schema_id,
        project_token=record.project_token,
        head_revision=int(record.head_revision),
        record_identity=record.record_identity,
        approval_generation=int(record.approval_generation),
        action_state=record.action_state,
        fingerprint=record.fingerprint,
        coverage=tuple(record.coverage),
        entries=tuple(record.entries),
        applied=applied,
        snapshot=record.snapshot,
        processed_request_ids=tuple(record.processed_request_ids),
        last_declaration_seq=int(record.last_declaration_seq),
    )


def with_applied_guides(record, clip_id, rows) -> Fl2vaRecord:
    """Return the record whose non-authoritative ``applied[clip_id]`` mirror is ``rows``.

    Pure: nothing is written and every other member is byte-identical, including
    ``head_revision``/``record_identity``, because an applied-frame mirror update is not a
    head advance.  The caller owns the one atomic record write, and it is best-effort after
    the authoritative manifest commit: a missing or stale mirror changes no pin and no
    resume decision.
    """
    if record is None:
        return record
    applied = {str(key): dict(value) for key, value in dict(record.applied or {}).items()}
    applied[_text(clip_id)] = _fl2va_applied_view(rows)
    return _fl2va_reapplied(record, applied)


def fl2va_clear_applied(record, clip_id) -> Fl2vaRecord:
    """Return the record with one clip's applied mirror dropped (its row's image changed).

    The paired invalidation of :func:`with_applied_guides`: pure, and a clip with no
    mirrored rows leaves the record byte-identically unchanged.
    """
    if record is None:
        return record
    applied = {str(key): dict(value) for key, value in dict(record.applied or {}).items()}
    if _text(clip_id) not in applied:
        return record
    applied.pop(_text(clip_id), None)
    return _fl2va_reapplied(record, applied)


def fl2va_next_approval_generation(record) -> int:
    """``approval_generation + 1``: monotonic, never reused, advanced only by publication."""
    current = 0 if record is None else int(record.approval_generation)
    return current + 1


# --------------------------------------------------------------------------------------
# the revision-bound approval token and the resume snapshot (CA-03 D-11 / A5)
# --------------------------------------------------------------------------------------
def fl2va_approval_token(record) -> str:
    """The opaque approval token: sha256 over the canonical JSON of the head triple.

    The token *is* the revision binding (D-11).  It covers the head revision, the record
    identity (which itself covers the published content) and the approval generation, so an
    approval minted for an earlier revision is stale even when the reviewed text is
    byte-identical, and a token cannot be re-minted by editing the record back.  ``""``
    means "no current approval": the caller has no record to bind.
    """
    if record is None:
        return ""
    return _digest(
        {
            "v": 1,
            "revision": _int_value(getattr(record, "head_revision", 0)),
            "identity": _text(getattr(record, "record_identity", "")),
            "generation": _int_value(getattr(record, "approval_generation", 0)),
        }
    )


def fl2va_snapshot_block(
    record, *, owner, mode, clip_ids, timing, seeds, sampling
) -> dict:
    """The immutable admitted-execution snapshot written once, before the first sample.

    It is an inert, bounded mapping: the owner/project binding, the mode, the exact head
    triple, the ordered clip ids, each clip's aligned timing, each clip's effective seed and
    the effective sampling inputs.  It carries no path, credential, prompt text or media,
    and the completed-clip set is deliberately **not** a member: a resume derives it from the
    committed manifest descriptors, so a crash can never leave a "completed" list that
    disagrees with the cache.
    """
    if record is None:
        raise EnhancementError(
            "snapshot", "An FL2VA execution snapshot needs a current head record."
        )
    ordered = tuple(_text(item) for item in (clip_ids or ()))
    timing_view = {}
    for clip_id in ordered:
        rows = timing.get(clip_id) if isinstance(timing, Mapping) else None
        fields = rows if isinstance(rows, Mapping) else {}
        timing_view[clip_id] = {
            "frame_count": _int_value(fields.get("frame_count", 0)),
            "fps": _int_value(fields.get("fps", FPS)),
        }
    seed_view = {}
    for clip_id in ordered:
        value = seeds.get(clip_id) if isinstance(seeds, Mapping) else None
        seed_view[clip_id] = _int_value(value)
    return {
        "schema": FL2VA_SNAPSHOT_SCHEMA,
        "owner": _text(owner),
        "project_token": _text(getattr(record, "project_token", "")),
        "mode": _text(mode),
        "head_revision": _int_value(getattr(record, "head_revision", 0)),
        "record_identity": _text(getattr(record, "record_identity", "")),
        "approval_generation": _int_value(getattr(record, "approval_generation", 0)),
        "clip_ids": list(ordered),
        "timing": timing_view,
        "seeds": seed_view,
        "sampling": _jsonable(dict(sampling)) if isinstance(sampling, Mapping) else {},
    }


def _fl2va_snapshot_record(record, snapshot):
    """The record with its ``snapshot`` member replaced; every other member is identical."""
    return Fl2vaRecord(
        schema=record.schema,
        mode=record.mode,
        schema_id=record.schema_id,
        project_token=record.project_token,
        head_revision=int(record.head_revision),
        record_identity=record.record_identity,
        approval_generation=int(record.approval_generation),
        action_state=record.action_state,
        fingerprint=record.fingerprint,
        coverage=tuple(record.coverage),
        entries=tuple(record.entries),
        applied=dict(record.applied or {}),
        snapshot=snapshot,
        processed_request_ids=tuple(record.processed_request_ids),
        last_declaration_seq=int(record.last_declaration_seq),
    )


def with_fl2va_snapshot(record, block) -> Fl2vaRecord:
    """Return the record carrying ``block`` as its execution snapshot (pure)."""
    if record is None or not isinstance(block, Mapping):
        return record
    return _fl2va_snapshot_record(record, _jsonable(dict(block)))


def fl2va_clear_snapshot(record) -> Fl2vaRecord:
    """Return the record with its snapshot cleared (its cause already wrote the record)."""
    if record is None or record.snapshot is None:
        return record
    return _fl2va_snapshot_record(record, None)


def resume_id(record) -> str:
    """The digest over the whole snapshot block: the value the payload exposes as ``snapshotId``."""
    if record is None or not isinstance(record.snapshot, Mapping):
        return ""
    return _digest(_jsonable(dict(record.snapshot)))


_FL2VA_SNAPSHOT_BOUND = (
    "owner",
    "project_token",
    "mode",
    "head_revision",
    "record_identity",
    "approval_generation",
    "clip_ids",
    "timing",
    "seeds",
    "sampling",
)
_COMMITTED_PROVENANCE = ("legacy", "off", "enhanced")


def _fl2va_snapshot_valid(block) -> bool:
    """Whether a stored snapshot is a complete, well-typed block (never repaired)."""
    if not isinstance(block, Mapping):
        return False
    if _int_value(block.get("schema")) != FL2VA_SNAPSHOT_SCHEMA:
        return False
    if not isinstance(block.get("schema"), int) or isinstance(block.get("schema"), bool):
        return False
    for key in ("owner", "project_token", "mode"):
        value = block.get(key)
        if not isinstance(value, str) or not value:
            return False
    if not fl2va_fingerprint_is_canonical(block.get("record_identity")):
        return False
    for key in ("head_revision", "approval_generation"):
        value = block.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return False
    clip_ids = block.get("clip_ids")
    if not isinstance(clip_ids, (list, tuple)) or not clip_ids:
        return False
    if not all(isinstance(item, str) and item for item in clip_ids):
        return False
    if len(set(clip_ids)) != len(clip_ids):
        return False
    timing = block.get("timing")
    seeds = block.get("seeds")
    if not isinstance(timing, Mapping) or not isinstance(seeds, Mapping):
        return False
    if set(timing) != set(clip_ids) or set(seeds) != set(clip_ids):
        return False
    for clip_id in clip_ids:
        rows = timing.get(clip_id)
        if not isinstance(rows, Mapping):
            return False
        for key in ("frame_count", "fps"):
            value = rows.get(key)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                return False
        seed = seeds.get(clip_id)
        if isinstance(seed, bool) or not isinstance(seed, int):
            return False
    return isinstance(block.get("sampling"), Mapping)


def _fl2va_snapshot_member_matches(key, stored, current) -> bool:
    """One bound member comparison; mappings compare by their canonical JSON form."""
    if key in ("clip_ids", "timing", "seeds", "sampling"):
        try:
            return _canonical_json(_jsonable(stored)) == _canonical_json(_jsonable(current))
        except (TypeError, ValueError):
            return False
    if key in ("head_revision", "approval_generation"):
        return (
            isinstance(stored, int)
            and not isinstance(stored, bool)
            and isinstance(current, int)
            and not isinstance(current, bool)
            and stored == current
        )
    return _text(stored) == _text(current)


def resolve_resume(record, *, submitted_id, current_inputs) -> Mapping:
    """The pure Resume verdict: refuse before sampling, or resume with the derived sets.

    Four refusal reasons exist, and all of them happen before any sampler call and spend
    nothing: ``missing`` (no record or no snapshot), ``invalid`` (an unreadable or incomplete
    snapshot block, never repaired), ``mismatch`` (the submitted identity differs, a bound
    member differs from the current admitted execution, or the cache holds a committed clip
    the snapshot does not describe), and only then an admission.  The completed set is
    derived from the committed manifest descriptors: a clip whose descriptor is absent,
    whose commit id is empty or whose provenance is ``unknown`` is **unfinished**, never
    completed.
    """
    if record is None or not isinstance(getattr(record, "snapshot", None), Mapping):
        return {"kind": "refuse", "reason": "missing"}
    block = record.snapshot
    if not _fl2va_snapshot_valid(block):
        return {"kind": "refuse", "reason": "invalid"}
    canonical = resume_id(record)
    if (
        not canonical
        or not isinstance(submitted_id, str)
        or not _is_digest(submitted_id)
        or not hmac.compare_digest(canonical, submitted_id)
    ):
        return {"kind": "refuse", "reason": "mismatch"}
    current = current_inputs if isinstance(current_inputs, Mapping) else {}
    for key in _FL2VA_SNAPSHOT_BOUND:
        if not _fl2va_snapshot_member_matches(key, block.get(key), current.get(key)):
            return {"kind": "refuse", "reason": "mismatch"}
    ordered = [_text(item) for item in block.get("clip_ids") or ()]
    committed = current.get("committed")
    committed = committed if isinstance(committed, Mapping) else {}
    described = set(ordered)
    if any(_text(clip_id) not in described for clip_id in committed):
        # The cache holds a committed clip this execution snapshot never described: the
        # admitted execution is no longer the one the snapshot bounds.
        return {"kind": "refuse", "reason": "mismatch"}
    completed = []
    pending = []
    for clip_id in ordered:
        descriptor = committed.get(clip_id)
        done = (
            isinstance(descriptor, Mapping)
            and bool(_text(descriptor.get("commit_id")).strip())
            and _text(descriptor.get("provenance")) in _COMMITTED_PROVENANCE
        )
        (completed if done else pending).append(clip_id)
    return {"kind": "resume", "completed": completed, "pending": pending}



# --------------------------------------------------------------------------------------
# provider configuration: fixed destination, credential read at call time
# --------------------------------------------------------------------------------------
# Server-only destination.  There is deliberately no parameter, widget or environment
# override: a workflow can never pair its own URL with the server credential.
PROVIDER_BASE_URL = "https://router.requesty.ai/v1"
CHAT_COMPLETIONS_PATH = "/chat/completions"
API_KEY_ENV = "OPENAI_API_KEY"

DEFAULT_TIMEOUT_SECONDS = 120.0
MAX_RESPONSE_BYTES = 2_000_000
MAX_REQUEST_BYTES = 24_000_000
# The nine logical picture slots are a per-generation (per-clip) conditioning limit,
# mirroring ``extender.py:155-156`` ``MAX_IMAGE_REFS`` - not a per-request total.
MAX_IMAGES_PER_GENERATION = 9
MAX_OUTPUT_PROMPT_CHARS = 8000

# Explicit provider completion states whose text is not a complete answer (R1-B3).  The
# values are compared lowercased and stripped; an absent, ``null`` or unknown reason keeps
# today's content extraction, because a provider that omits the field is not a provider
# that truncated the answer.
TRUNCATING_FINISH_REASONS = ("length", "content_filter", "refusal")
# The two finish reasons that are an explicit provider refusal (precedence row 1); the
# third truncating reason, ``length``, is a separate (incomplete) outcome on the FL2VA path.
_REFUSAL_FINISH_REASONS = ("refusal", "content_filter")

# Tag syntax mirrors conditioning exactly (``extender.py:2428-2430``, ``extender.py:2131``):
# case-insensitive with any run of whitespace before the ordinal.
PICTURE_TAG_RE = re.compile(r"<Picture\s+(\d+)>", re.IGNORECASE)
VIDEO_TAG_RE = re.compile(r"<Video\s+(\d+)>", re.IGNORECASE)
AUDIO_TAG_RE = re.compile(r"<Audio\s+(\d+)>", re.IGNORECASE)

_PROVIDER_ERROR_MAX_CHARS = 300
_PROVIDER_DETAIL_READ_BYTES = 2048
_LABEL_MAX_CHARS = 64
_LABEL_FALLBACK = "Clip"
# Opaque, ordinal attached-image labels: ``image_1``, ``image_2``, ...  A label is derived
# from the position of the image payload in the request, so it can never be a user filename,
# a path or a content identity.
_IMAGE_LABEL_PREFIX = "image_"
_UNATTACHED_IMAGE_LABEL = "unattached"
_REQUEST_TEXT_OVERHEAD = 1024
_REQUEST_PART_OVERHEAD = 96
_DEFAULT_IMAGE_MIME = "image/png"
_MIME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+-]*/[A-Za-z0-9][A-Za-z0-9.+-]*$")
# Exactly one surrounding fenced block (`` ``` `` or `` ```json ``) is stripped; the pattern
# is applied with ``fullmatch`` so a second fence stays in the body and is rejected as
# trailing text instead of being silently stripped like the retired multi-strip did.
_FENCE_ONCE_PATTERN = re.compile(r"```(?:json)?[ \t]*\r?\n?(.*?)\r?\n?```", re.DOTALL)


def max_request_images(clip_count) -> int:
    """The per-request image bound: nine logical picture slots per clip.

    The nine-slot limit is a per-generation conditioning limit, so a multi-clip scene
    may legitimately carry more than nine distinct images in one request.
    """
    try:
        count = int(clip_count)
    except (TypeError, ValueError):
        count = 0
    return MAX_IMAGES_PER_GENERATION * max(1, count)


def image_bound_error(count, clip_count) -> PreflightError:
    """The one named bounded error for a scene whose deduplicated union exceeds the bound.

    Both the scene builder (:func:`build_request_body`) and the producer that reads the image
    bytes (``extender._enhancement_request_images``) raise this exact value, so a scene that
    would need more images than one request can carry is refused rather than silently
    truncated: no image is ever dropped from a request.
    """
    try:
        needed = int(count)
    except (TypeError, ValueError):
        needed = 0
    try:
        clips = int(clip_count)
    except (TypeError, ValueError):
        clips = 0
    limit = max_request_images(clips)
    return PreflightError(
        "payload",
        f"The scene needs {needed} distinct images, but one request can carry at most "
        f"{limit} ({MAX_IMAGES_PER_GENERATION} per clip for {clips} clips).",
    )


def resolve_provider_config(model: str, *, env: Mapping[str, str]) -> tuple[str, str]:
    """``(api_key, url)`` for the fixed destination, or a readable configuration error.

    Call this only when a request is actually needed, so Prepare-only reuse, stale
    rejection and Off never read the credential.  The messages name the model input or
    the environment variable; they never echo the credential, its length or a prefix.
    """
    model_text = _text(model).strip()
    if not model_text:
        raise ConfigurationError(
            "config",
            "Prompt enhancement needs a model string before a request can be sent.",
        )
    key = ""
    if env is not None:
        value = env.get(API_KEY_ENV)
        key = "" if value is None else str(value).strip()
    if not key:
        raise ConfigurationError(
            "config",
            f"Prompt enhancement needs the {API_KEY_ENV} environment variable set on the "
            "server; no request was sent.",
        )
    return key, PROVIDER_BASE_URL + CHAT_COMPLETIONS_PATH


# --------------------------------------------------------------------------------------
# sanitized provider errors
# --------------------------------------------------------------------------------------
def sanitize_provider_error(status: int | None, detail: str, *, secrets: Sequence[str]) -> ProviderError:
    """A bounded, readable, credential-free :class:`ProviderError`.

    Every declared secret occurrence becomes ``[redacted]``; non-printable characters
    are stripped; the whole message is capped at 300 characters, so a provider body is
    never echoed back whole.  ``category`` is a fixed token and can never carry
    provider text.
    """
    status_code = None
    if status is not None:
        try:
            status_code = int(status)
        except (TypeError, ValueError):
            status_code = None
    text = _text(detail)
    for secret in secrets or ():
        secret_text = _text(secret)
        if secret_text:
            text = text.replace(secret_text, "[redacted]")
    text = "".join(character if character.isprintable() else " " for character in text)
    text = re.sub(r"\s+", " ", text).strip()
    prefix = (
        "Provider request failed"
        if status_code is None
        else f"Provider request failed (HTTP {status_code})"
    )
    message = prefix + (": " + text if text else "")
    if len(message) > _PROVIDER_ERROR_MAX_CHARS:
        message = message[: _PROVIDER_ERROR_MAX_CHARS - 3].rstrip() + "..."
    return ProviderError("provider", message)


def _http_error_detail(error) -> str:
    """At most ``_PROVIDER_DETAIL_READ_BYTES`` of an HTTP error body, decoded leniently."""
    try:
        body = error.read(_PROVIDER_DETAIL_READ_BYTES)
    except Exception:
        return ""
    if isinstance(body, (bytearray, memoryview)):
        body = bytes(body)
    if not isinstance(body, bytes):
        return ""
    return body.decode("utf-8", "replace")


def _http_error_status(error) -> int | None:
    try:
        return int(getattr(error, "code", None))
    except (TypeError, ValueError):
        return None


def _timeout_seconds(value) -> float:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT_SECONDS
    if not math.isfinite(seconds) or seconds <= 0:
        return DEFAULT_TIMEOUT_SECONDS
    return seconds


# --------------------------------------------------------------------------------------
# transport seam: the single permitted external boundary
# --------------------------------------------------------------------------------------
def urllib_transport(url, headers, body: bytes, timeout: float) -> tuple[int, bytes]:
    """One bounded POST via ``urllib``; never retries.

    Reads at most ``MAX_RESPONSE_BYTES + 1`` bytes and converts ``HTTPError``,
    ``URLError`` and timeouts into a bounded :class:`ProviderError`.  Tests inject a
    recording fake instead of calling this.
    """
    request = urllib.request.Request(url, data=body, headers=dict(headers or {}), method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = int(getattr(response, "status", None) or response.getcode() or 0)
            data = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise sanitize_provider_error(
            _http_error_status(error), _http_error_detail(error), secrets=()
        ) from None
    except urllib.error.URLError as error:
        raise sanitize_provider_error(
            None, "the network request failed: " + _text(getattr(error, "reason", error)), secrets=()
        ) from None
    except (TimeoutError, OSError) as error:
        raise sanitize_provider_error(
            None, "the network request failed: " + _text(error), secrets=()
        ) from None
    if isinstance(data, (bytearray, memoryview)):
        data = bytes(data)
    if not isinstance(data, bytes):
        raise sanitize_provider_error(status, "the response was not a byte sequence.", secrets=())
    if len(data) > MAX_RESPONSE_BYTES:
        raise sanitize_provider_error(status, "the response exceeded the maximum size.", secrets=())
    return status, data


def _single_post(sender, url, headers, body, timeout, api_key) -> bytes:
    """Perform exactly one transport call and return a bounded, 2xx response body.

    No retry, no streaming, no second endpoint.  Every failure mode becomes one bounded
    :class:`ProviderError` with the credential redacted.
    """
    try:
        result = sender(url, headers, body, timeout)
    except ProviderError as error:
        # A transport may already have sanitized its own message; the credential is
        # still scrubbed here because the transport itself does not know it.
        text = _text(error.message)
        if api_key:
            text = text.replace(api_key, "[redacted]")
        raise ProviderError(error.category, text) from None
    except EnhancementError as error:
        raise ProviderError("provider", error.message) from None
    except urllib.error.HTTPError as error:
        raise sanitize_provider_error(
            _http_error_status(error), _http_error_detail(error), secrets=(api_key,)
        ) from None
    except urllib.error.URLError as error:
        raise sanitize_provider_error(
            None,
            "the network request failed: " + _text(getattr(error, "reason", error)),
            secrets=(api_key,),
        ) from None
    except TimeoutError:
        raise sanitize_provider_error(None, "the request timed out.", secrets=(api_key,)) from None
    except OSError as error:
        raise sanitize_provider_error(
            None, "the network request failed: " + _text(error), secrets=(api_key,)
        ) from None
    except Exception:
        raise sanitize_provider_error(None, "the transport failed.", secrets=(api_key,)) from None

    try:
        status, payload = result
    except (TypeError, ValueError):
        raise sanitize_provider_error(
            None, "the transport returned an unusable result.", secrets=(api_key,)
        ) from None
    try:
        status_code = int(status)
    except (TypeError, ValueError):
        raise sanitize_provider_error(
            None, "the transport returned an unusable status.", secrets=(api_key,)
        ) from None
    if isinstance(payload, (bytearray, memoryview)):
        payload = bytes(payload)
    if not isinstance(payload, bytes):
        raise sanitize_provider_error(
            status_code, "the response was not a byte sequence.", secrets=(api_key,)
        ) from None
    if len(payload) > MAX_RESPONSE_BYTES:
        raise sanitize_provider_error(
            status_code, "the response exceeded the maximum size.", secrets=(api_key,)
        ) from None
    if status_code < 200 or status_code >= 300:
        raise sanitize_provider_error(
            status_code,
            payload[:_PROVIDER_DETAIL_READ_BYTES].decode("utf-8", "replace"),
            secrets=(api_key,),
        ) from None
    return payload


# --------------------------------------------------------------------------------------
# request protocol: canonical payload built from resolved scene values only
# --------------------------------------------------------------------------------------
def _display_label(value) -> str:
    """A short single-line label for manifests and the read-only preview."""
    text = "".join(character if character.isprintable() else " " for character in _text(value))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > _LABEL_MAX_CHARS:
        text = text[: _LABEL_MAX_CHARS - 3].rstrip() + "..."
    return text or _LABEL_FALLBACK


def _format_seconds(value) -> str:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        seconds = _DEFAULT_DURATION
    if not math.isfinite(seconds):
        seconds = _DEFAULT_DURATION
    text = f"{seconds:.3f}".rstrip("0").rstrip(".")
    return text or "0"


def _slot_list(slots) -> str:
    values = []
    for slot in slots or ():
        try:
            values.append(str(int(slot)))
        except (TypeError, ValueError):
            continue
    return ",".join(values) if values else "none"


def _slot_ints(slots) -> tuple[int, ...]:
    values = []
    for slot in slots or ():
        try:
            values.append(int(slot))
        except (TypeError, ValueError):
            continue
    return tuple(values)


def _clip_fields(clip) -> dict:
    """Read one clip tolerantly: a :class:`RequestClip` or a plain mapping.

    The mapping form exists for callers that have not converted yet and is also the only
    way a lock state (``validated``) can reach validation, because ``RequestClip``
    deliberately carries no lock field.  ``frame_count``/``guides`` are the FL2VA terms and
    default to a zero count and no rows, which the Ref2VA line never reads.
    """
    if isinstance(clip, Mapping):
        return {
            "clip_id": str(clip.get("clip_id") or clip.get("id") or ""),
            "label": clip.get("label") if clip.get("label") is not None else clip.get("name"),
            "duration": clip.get("duration_seconds", clip.get("duration", _DEFAULT_DURATION)),
            "pictures": tuple(clip.get("picture_slots") or ()),
            "picture_assets": tuple(clip.get("picture_assets") or ()),
            "videos": tuple(clip.get("video_slots") or ()),
            "audio": tuple(clip.get("audio_slots") or ()),
            "frame_count": clip.get("frame_count", 0),
            "guides": tuple(clip.get("guides") or ()),
            "first_frame_asset": clip.get("first_frame_asset", ""),
            "last_frame_asset": clip.get("last_frame_asset", ""),
            "validated": bool(clip.get("validated", False)),
        }
    return {
        "clip_id": str(getattr(clip, "clip_id", "") or ""),
        "label": getattr(clip, "label", None),
        "duration": getattr(clip, "duration_seconds", _DEFAULT_DURATION),
        "pictures": tuple(getattr(clip, "picture_slots", ()) or ()),
        "picture_assets": tuple(getattr(clip, "picture_assets", ()) or ()),
        "videos": tuple(getattr(clip, "video_slots", ()) or ()),
        "audio": tuple(getattr(clip, "audio_slots", ()) or ()),
        "frame_count": getattr(clip, "frame_count", 0),
        "guides": tuple(getattr(clip, "guides", ()) or ()),
        "first_frame_asset": getattr(clip, "first_frame_asset", ""),
        "last_frame_asset": getattr(clip, "last_frame_asset", ""),
        "validated": bool(getattr(clip, "validated", False)),
    }


def _fl2va_attachment_roster(clips) -> list:
    """The ordered ``(role label, picture asset identity)`` roster of one FL2VA scene.

    Role order per clip - First, Last, guides in card order - because that is the order the
    renderer itself builds its token images and appends its guide beats.  The label names the
    role and never a picture ordinal: ``first_<N>``/``last_<N>`` for clip N's sources (whose
    native ``<Picture N>`` ordinals the clip keeps through ``picture_slots``) and
    ``guide_<N>_<K>`` for the image of clip N's ``[GK]`` beat.  A guide therefore has a
    label but no ordinal, which is exactly the A1 rule.
    """
    roster = []
    for position, clip in enumerate(clips or (), start=1):
        fields = _clip_fields(clip)
        for role, asset in (
            ("first", fields["first_frame_asset"]),
            ("last", fields["last_frame_asset"]),
        ):
            identity = _text(asset)
            if identity:
                roster.append((f"{role}_{position}", identity))
        for index, row in enumerate(_guide_rows(fields["guides"]), start=1):
            identity = _text(row.frame_asset)
            if identity:
                roster.append((f"guide_{position}_{index}", identity))
    return roster


def _fl2va_role_labels(clips) -> dict:
    """``picture asset identity -> the role label that first names it``, in role order."""
    labels = {}
    for label, identity in _fl2va_attachment_roster(clips):
        if identity not in labels:
            labels[identity] = label
    return labels


def _fl2va_attachment_order(images, labels) -> list:
    """The attached payloads in role order, each distinct identity once, then the rest.

    A payload whose identity the roster names is emitted in roster order (First, Last, the
    guides), so two clips sharing one content identity still attach it once while each clip
    keeps its own ordinals.  A payload the roster does not name (a hand-built scene, or a
    picture slot that resolves to no role) keeps payload order after the role-bound ones.
    """
    remaining = list(images or ())
    ordered = []
    for identity in labels or ():
        for index, image in enumerate(remaining):
            if _text(getattr(image, "asset_id", "")) == identity:
                ordered.append(remaining.pop(index))
                break
    ordered.extend(remaining)
    return ordered


def _picture_pairs(fields) -> list:
    """Aligned ``(logical slot, picture asset identity)`` pairs for one clip."""
    raw_assets = tuple(fields.get("picture_assets") or ())
    pairs = []
    for index, slot in enumerate(fields.get("pictures") or ()):
        try:
            number = int(slot)
        except (TypeError, ValueError):
            continue
        asset = _text(raw_assets[index]) if index < len(raw_assets) else ""
        pairs.append((number, asset))
    return pairs


def _manifest_line(clip, labels) -> str:
    fields = _clip_fields(clip)
    pictures = ", ".join(
        f"Picture {slot}={labels.get(asset) or _UNATTACHED_IMAGE_LABEL}"
        for slot, asset in _picture_pairs(fields)
    )
    return (
        f"- clip_id={fields['clip_id']}"
        f" label={_display_label(fields['label'] or fields['clip_id'])}"
        f" duration_seconds={_format_seconds(fields['duration'])}"
        f" picture_slots={_slot_list(fields['pictures'])}"
        f" picture_images={pictures or 'none'}"
        f" video_slots={_slot_list(fields['videos'])}"
        f" audio_slots_fixed={_slot_list(fields['audio'])}"
    )


def _fl2va_guide_terms(value) -> str:
    """``id=<guide_id> token=[G<n>] mode=<timing_mode>`` rows in card order, or ``none``.

    The beat token is positional (``[G1]``, ``[G2]``, ... in card order), so it is derived
    from the row order and never from the row's authored frame index.  No guide frame value
    is transmitted for either timing mode: a Fixed row's authored index is local-only, and a
    movable row's value is the model's to propose, so only the stable id, the declared token
    and the timing mode travel.
    """
    rows = _guide_rows(value)
    if not rows:
        return "none"
    return "; ".join(
        f"id={row.guide_id} token=[G{position}] mode={row.timing_mode}"
        for position, row in enumerate(rows, start=1)
    )


def _fl2va_guide_image_terms(value, labels) -> str:
    """``[G<n>]=<label>`` for every declared guide whose image is attached, or ``""``.

    This is the guide's association with its attachment: the beat token names the row in card
    order and the label names the one image attached for it.  It is a separate member so the
    declared ``guides=`` value stays exactly what it was, and it never expresses a picture
    ordinal - a guide's image is identified by its label, never by ``<Picture N>``.
    """
    mapping = labels if isinstance(labels, Mapping) else {}
    terms = []
    for position, row in enumerate(_guide_rows(value), start=1):
        label = mapping.get(_text(row.frame_asset))
        if label:
            terms.append(f"[G{position}]={label}")
    return ", ".join(terms)


def _fl2va_manifest_line(clip, labels) -> str:
    """One FL2VA clip line: the aligned integer timing rails and the declared guide beats."""
    fields = _clip_fields(clip)
    pictures = ", ".join(
        f"Picture {slot}={labels.get(asset) or _UNATTACHED_IMAGE_LABEL}"
        for slot, asset in _picture_pairs(fields)
    )
    frame_count = _int_value(fields["frame_count"])
    guide_images = _fl2va_guide_image_terms(fields["guides"], labels)
    return (
        f"- clip_id={fields['clip_id']}"
        f" label={_display_label(fields['label'] or fields['clip_id'])}"
        f" frames={frame_count}"
        f" fps={FPS}"
        f" first_index=0"
        f" last_index={frame_count - 1}"
        f" playback_seconds={frame_count / FPS:.2f}"
        f" last_frame_seconds={(frame_count - 1) / FPS:.2f}"
        f" picture_slots={_slot_list(fields['pictures'])}"
        f" picture_images={pictures or 'none'}"
        f" audio_slots_fixed={_slot_list(fields['audio'])}"
        f" guides={_fl2va_guide_terms(fields['guides'])}"
        + (f" guide_images={guide_images}" if guide_images else "")
    )


def _request_text(scene, clips, requested, labelled_images) -> str:
    """The plain-language user message: brief, per-clip manifest, requested ids, rules.

    ``labelled_images`` is the ordered ``(label, image)`` list that is attached to this
    message.  Every clip's manifest line names, for each picture slot it uses, the label of
    the attached image that slot resolves to, and each image part carries that same label.
    """
    labels = _label_map(labelled_images)
    lines = [
        "Prepare one prompt per requested clip for a synthetic video-sequence renderer.",
        "",
        "Scene brief:",
        normalize_brief(getattr(scene, "brief", "")) or "(no brief provided)",
        "",
        "Scene clips (stable clip ids and the fixed conditioning slots of each clip):",
    ]
    lines.extend(_manifest_line(clip, labels) for clip in clips)
    lines.extend(
        [
            "",
            "Requested clip ids (exactly one prompt entry for each, in this order): "
            + (", ".join(requested) if requested else "(none)"),
            "",
            "Tags are fixed conditioning, never free choices: <Picture N> may only name one of",
            "the clip's picture_slots, <Video N> only one of its video_slots, and <Audio N> only",
            "one of its audio_slots_fixed. The audio selection is fixed: generated text can never",
            "add, remove or renumber audio tags beyond those slots.",
            "A clip's picture_images entry names the attached image that its picture slot",
            "conditions on: <Picture N> in a clip's prompt refers to exactly that image and to",
            "no other clip's image, even when two clips share the same logical slot number.",
        ]
    )
    if labelled_images:
        lines.append("")
        lines.append(
            f"Attached images: {len(labelled_images)} (one per distinct picture reference, in"
            " this order): "
            + ", ".join(label for label, _image in labelled_images)
            + ". Each label appears immediately before its image."
        )
    lines.append("")
    lines.extend(
        [
            f"Every prompt must be a non-empty string of at most {MAX_OUTPUT_PROMPT_CHARS} characters.",
            "Answer with exactly one JSON object and nothing else, in this shape:",
            '{"prompts": [{"clip_id": "<requested clip id>", "prompt": "<prompt text>"}]}',
        ]
    )
    return "\n".join(lines)


def _fl2va_request_text(scene, clips, requested, labelled_images) -> str:
    """The FL2VA user message: declared schema, request marker, integer timing, guide beats.

    Every clip line carries the aligned integer frame count and the declared guide beats -
    stable id, declared beat token and timing mode - and never a guide frame value.  The
    declared answer shape is the single closed ``fl2va-enhancement/1`` object this request's
    response path accepts, and it is stated here so the text and the contract cannot drift
    apart.
    """
    labels = _label_map(labelled_images)
    lines = [
        "Prepare one timed prompt entry per requested clip for a synthetic FL2VA video renderer.",
        "",
        f"Schema: {FL2VA_SCHEMA_ID}",
        f"Request marker: request_id={_text(getattr(scene, 'request_id', ''))}",
        "",
        "Scene brief:",
        normalize_brief(getattr(scene, "brief", "")) or "(no brief provided)",
        "",
        "Scene clips (stable clip ids, aligned integer timing and the declared guide beats):",
    ]
    lines.extend(_fl2va_manifest_line(clip, labels) for clip in clips)
    lines.extend(
        [
            "",
            "Requested clip ids (exactly one entry for each, in this order): "
            + (", ".join(requested) if requested else "(none)"),
            "",
            "Timing is integer and fixed: each clip's timing is its frames value at fps=24, with",
            "clip-local first_index=0 and last_index=frames-1. Never restate a duration in",
            "seconds, never assert a time or a frame number inside a prompt, and never author a",
            "second schedule.",
            "",
            "Tags are fixed conditioning, never free choices: <Picture N> may only name one of",
            "the clip's picture_slots, <Video N> only one of its video_slots, and <Audio N> only",
            "one of its audio_slots_fixed. A clip's picture_images entry names the attached image",
            "that its picture slot conditions on.",
            "",
            f"Guide beats are declared, not invented: at most {MAX_GUIDES_PER_CLIP} guide rows are",
            "declared per clip, and every declared beat token ([G1], [G2], ... in card order)",
            "appears exactly once, in card order, inside that clip's",
            "integrated_multimodal_description. Use no other bracket token, no explicit",
            "timestamp or frame assertion, no \"cuts\" key and no second schedule. A row declared",
            "with mode=pe is the model's to place; a row declared with mode=fixed already has its",
            "own local time and must not be restated.",
            "",
            f"Every integrated_multimodal_description must be a non-empty string of at most "
            f"{MAX_OUTPUT_PROMPT_CHARS} characters.",
            "Answer with exactly one JSON object and nothing else, in this shape:",
            '{"schema": "'
            + FL2VA_SCHEMA_ID
            + '", "status": "ok", "request_id": "<the request marker>", "entries": [{"clip_id":'
            ' "<requested clip id>", "prompt": {"integrated_multimodal_description": "<prompt'
            ' text>", "overall_soundscape": "<soundscape, or an empty string>",'
            ' "non_diegetic_music": "<music, or an empty string>"}, "guide_frames": {"<movable'
            ' guide id>": <integer frame index>}}]}',
            "Each entry carries guide_frames with one integer index per movable guide id of that",
            "clip, and {} exactly when the clip declares no movable guide; a fixed or unknown",
            "guide id in guide_frames is invalid.",
        ]
    )
    if labelled_images:
        lines.append("")
        lines.append(
            f"Attached images: {len(labelled_images)} (one per distinct image identity, in role"
            " order): " + ", ".join(label for label, _image in labelled_images)
            + ". Each label appears immediately before its image."
        )
        lines.extend(
            [
                "",
                "An attached image's label names the role it fills in its clip: first_<N> is clip",
                "N's First source, last_<N> is clip N's Last source, and guide_<N>_<K> is the image",
                "of clip N's [GK] guide beat (card order). One label is attached once even when",
                "several roles share its bytes, and each clip line's guide_images member pairs",
                "every declared beat token with the label of its attached image. A guide label",
                "never adds a <Picture N> ordinal: <Picture N> still names only a clip's own",
                "picture_slots, First then Last in role order.",
            ]
        )
    return "\n".join(lines)


def _distinct_images(images) -> list:
    """Deduplicate by ``asset_id``, keeping first-appearance order."""
    distinct = []
    seen = set()
    missing = 0
    for image in images or ():
        asset_id = _text(getattr(image, "asset_id", ""))
        if asset_id:
            key = asset_id
        else:
            missing += 1
            key = "\x00anonymous:%d" % missing
        if key in seen:
            continue
        seen.add(key)
        distinct.append(image)
    return distinct


def _labelled_images(images, labels=None) -> list:
    """``(opaque label, image)`` pairs in payload order.

    A FL2VA scene supplies the role labels its own clips declare (``first_<N>``,
    ``last_<N>``, ``guide_<N>_<K>``); every other payload - and every Ref2VA scene - keeps
    the positional ``image_<n>`` ordinal.  Both vocabularies are opaque: neither ever carries
    a filename, a path or a content identity.
    """
    mapping = labels if isinstance(labels, Mapping) else {}
    attached = []
    for index, image in enumerate(images or (), start=1):
        identity = _text(getattr(image, "asset_id", ""))
        label = mapping.get(identity) or f"{_IMAGE_LABEL_PREFIX}{index}"
        attached.append((label, image))
    return attached


def _label_map(labelled_images) -> dict:
    """``picture asset identity -> opaque label`` for the attached images."""
    labels = {}
    for label, image in labelled_images or ():
        asset_id = _text(getattr(image, "asset_id", ""))
        if asset_id and asset_id not in labels:
            labels[asset_id] = label
    return labels


def _attached_label_text(label) -> str:
    """The label part that travels immediately before one attached image."""
    return "Attached image " + _text(label) + ":"


def _image_data_url(image) -> str:
    """A ``data:`` URL for one image; the identity is never transmitted."""
    mime = _text(getattr(image, "mime", "")).strip()
    if not _MIME_PATTERN.match(mime):
        mime = _DEFAULT_IMAGE_MIME
    raw = getattr(image, "data", b"")
    if isinstance(raw, (bytearray, memoryview)):
        raw = bytes(raw)
    if not isinstance(raw, bytes):
        raise EnhancementError("payload", "One image payload could not be read for the request.")
    return "data:" + mime + ";base64," + base64.b64encode(raw).decode("ascii")


def build_request_body(scene, requested_ids) -> bytes:
    """The canonical UTF-8 request body: one system message and one user message.

    Carries only the promised inputs - the user's system text, the brief, the per-clip
    slot manifest and the deduplicated image payloads.  Each manifest line names, for every
    picture slot, the opaque label of the attached image that slot resolves to, and each
    image part is preceded by that same label, so the association is unambiguous without
    transmitting a filename, path or content identity.  Video bytes, audio bytes, audio
    identities or digests, local names and paths, project keys and the credential are never
    serialized.  Both request bounds (image count, byte size) are enforced here, before any
    call; nothing is ever silently truncated.

    A scene declaring ``schema_id == FL2VA_SCHEMA_ID`` selects the FL2VA text (aligned
    integer timing plus the declared guide beats); every other scene keeps the Ref2VA text
    byte for byte, with the same byte budget, dedup, image-count limit and error messages.

    The FL2VA attachment roster is derived here from the clips' own First/Last/guide
    identities: one image per distinct content identity, in role order, each labelled by the
    role it fills, while every picture slot still names its own label.  A guide gains a label
    and never a picture ordinal.
    """
    clips = tuple(getattr(scene, "clips", ()) or ())
    requested = [_text(item) for item in (requested_ids or ())]
    fl2va = _text(getattr(scene, "schema_id", "")) == FL2VA_SCHEMA_ID
    images = _distinct_images(getattr(scene, "images", ()) or ())
    limit = max_request_images(len(clips))
    if len(images) > limit:
        raise image_bound_error(len(images), len(clips))
    role_labels = _fl2va_role_labels(clips) if fl2va else {}
    if fl2va:
        images = _fl2va_attachment_order(images, role_labels)
    labelled = _labelled_images(images, role_labels)
    if fl2va:
        text = _fl2va_request_text(scene, clips, requested, labelled)
    else:
        text = _request_text(scene, clips, requested, labelled)
    parts = [{"type": "text", "text": text}]
    total = len(text.encode("utf-8")) + _REQUEST_TEXT_OVERHEAD
    if total > MAX_REQUEST_BYTES:
        raise EnhancementError(
            "payload",
            f"The prompt-enhancement request would exceed the {MAX_REQUEST_BYTES}-byte limit.",
        )
    for label, image in labelled:
        data_url = _image_data_url(image)
        label_text = _attached_label_text(label)
        total += len(label_text.encode("utf-8")) + len(data_url) + _REQUEST_PART_OVERHEAD
        if total > MAX_REQUEST_BYTES:
            raise EnhancementError(
                "payload",
                f"The prompt-enhancement request would exceed the {MAX_REQUEST_BYTES}-byte "
                "limit; reduce the number or size of the selected images.",
            )
        parts.append({"type": "text", "text": label_text})
        parts.append({"type": "image_url", "image_url": {"url": data_url}})
    payload = {
        "model": _text(getattr(scene, "model", "")),
        "messages": [
            {"role": "system", "content": _text(getattr(scene, "system_prompt", ""))},
            {"role": "user", "content": parts},
        ],
    }
    body = _canonical_json(payload).encode("utf-8")
    if len(body) > MAX_REQUEST_BYTES:
        raise EnhancementError(
            "payload",
            f"The prompt-enhancement request would exceed the {MAX_REQUEST_BYTES}-byte limit.",
        )
    return body


# --------------------------------------------------------------------------------------
# response parsing: envelope, fences, first balanced JSON object
# --------------------------------------------------------------------------------------
def _is_refusal_field(value) -> bool:
    """An explicit provider refusal: a non-empty string or a boolean ``True``."""
    if value is True:
        return True
    return isinstance(value, str) and bool(value.strip())


class _DuplicateKeyError(ValueError):
    """A repeated key inside one JSON object, refused during decode."""


def _strict_object(pairs):
    """``object_pairs_hook`` that refuses a repeated key before a dict can discard it."""
    seen = set()
    for key, _value in pairs:
        if key in seen:
            raise _DuplicateKeyError("duplicate JSON object key")
        seen.add(key)
    return dict(pairs)


def _loads_strict(text: str):
    """Decode one JSON text, refusing a duplicate object key at any nesting level."""
    return json.loads(text, object_pairs_hook=_strict_object)


def _reject_incomplete_signals(signals: ResponseSignals) -> None:
    """Refuse an explicitly truncated or refused completion (the Ref2VA ordering).

    A ``finish_reason`` in ``TRUNCATING_FINISH_REASONS`` is checked first and a refusal
    field second, preserving today's messages and categories byte-for-byte so every Ref2VA
    caller keeps its contract.  The FL2VA path never calls this early: it places each signal
    on its own precedence row instead.
    """
    if signals.finish_reason in TRUNCATING_FINISH_REASONS:
        raise ValidationError(
            "response",
            f"The provider response is not complete: it reported the finish reason "
            f"{signals.finish_reason}.",
        )
    if signals.envelope_refused:
        raise ValidationError(
            "response", "The provider response was refused instead of answering."
        )


def _response_signals(payload) -> ResponseSignals:
    """Collect the envelope's refusal/finish-reason/content signals without raising.

    The collector is deliberately decision-free: a caller can consult the refusal signal,
    the truncation signal and the content in whatever order its contract requires.  The two
    error slots keep the historical order of the structural checks separable from the
    message/content checks, so the Ref2VA path can raise today's exact messages.
    """
    if not isinstance(payload, Mapping):
        return ResponseSignals(
            False,
            "",
            None,
            "The provider response was not a JSON object.",
            "",
        )
    choices = payload.get("choices")
    if not isinstance(choices, (list, tuple)) or not choices:
        return ResponseSignals(
            False, "", None, "The provider response carried no choices.", ""
        )
    choice = choices[0]
    if not isinstance(choice, Mapping):
        return ResponseSignals(
            False, "", None, "The provider response choice was not an object.", ""
        )
    finish_reason = choice.get("finish_reason")
    normalized = finish_reason.strip().lower() if isinstance(finish_reason, str) else ""
    message = choice.get("message")
    refusals = [choice.get("refusal")]
    if isinstance(message, Mapping):
        refusals.append(message.get("refusal"))
    envelope_refused = any(_is_refusal_field(value) for value in refusals)
    if not isinstance(message, Mapping):
        return ResponseSignals(
            envelope_refused, normalized, None, "", "The provider response carried no message."
        )
    content = message.get("content")
    if isinstance(content, str):
        return ResponseSignals(envelope_refused, normalized, content, "", "")
    if isinstance(content, (list, tuple)):
        blocks = []
        for block in content:
            if not isinstance(block, Mapping):
                continue
            if _text(block.get("type")) != "text":
                continue
            piece = block.get("text")
            if isinstance(piece, str):
                blocks.append(piece)
        if blocks:
            return ResponseSignals(
                envelope_refused, normalized, "\n".join(blocks), "", ""
            )
        return ResponseSignals(
            envelope_refused,
            normalized,
            None,
            "",
            "The provider response carried no text content.",
        )
    return ResponseSignals(
        envelope_refused, normalized, None, "", "The provider response content was not text."
    )


def _response_content(payload) -> str:
    signals = _response_signals(payload)
    if signals.envelope_error:
        raise ValidationError("response", signals.envelope_error)
    # An explicitly truncated or refused completion is never presented as full text: the
    # decision is made before any content extraction, so a truncated-but-parseable body can
    # never be validated as a complete entries set.  Absence of the field is not truncation.
    _reject_incomplete_signals(signals)
    if signals.content is None:
        raise ValidationError(
            "response", signals.content_error or "The provider response carried no message."
        )
    return signals.content


def _matching_object_end(text: str) -> int | None:
    """The index of the ``}`` that closes the object opened by ``text[0] == "{"``."""
    depth = 0
    in_string = False
    escaped = False
    for index, character in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
        elif character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                return index
    return None


def _one_answer_object(content: str) -> str:
    """The one JSON object a content string must *be* after exactly one fence strip.

    Surrounding whitespace is dropped and exactly one surrounding fenced block
    (`` ``` `` or `` ```json ``) is stripped.  The remainder must start with ``{`` and end
    with the ``}`` that closes it, with no non-whitespace before or after and no second
    object - so prose, a bare object body, a JSON array, a second object and a second fence
    are all rejected.  The message is bounded and never includes any part of the body.
    """
    text = content.strip()
    if text.startswith("```"):
        match = _FENCE_ONCE_PATTERN.fullmatch(text)
        if match is None:
            raise InvalidResponse(
                "The provider answer did not carry exactly one fenced block around "
                "its JSON object."
            )
        text = match.group(1).strip()
    if not text.startswith("{") or not text.endswith("}"):
        raise InvalidResponse("The provider answer was not one JSON object.")
    end = _matching_object_end(text)
    if end is None:
        raise InvalidResponse("The provider answer was not one balanced JSON object.")
    if text[end + 1 :].strip():
        raise InvalidResponse(
            "The provider answer carried more than one JSON object or trailing text."
        )
    return text


def _anchored_refusal(text: Any) -> bool:
    """An allowlisted refusal statement at offset 0 of the trimmed text, case-insensitively.

    The character after the phrase must be absent or not a letter, so a member-like phrase
    followed immediately by a letter never matches.  The allowlist is the closed plan-fixed
    tuple and no provider content can extend it.
    """
    if not isinstance(text, str):
        return False
    lowered = text.strip().lower()
    for phrase in ANCHORED_REFUSAL_PHRASES:
        if not lowered.startswith(phrase):
            continue
        following = lowered[len(phrase) : len(phrase) + 1]
        if not following or not following.isalpha():
            return True
    return False


def _is_plain_reply(text: str) -> bool:
    """A non-JSON plain reply: it does not start with an object, an array or a fence."""
    stripped = text.lstrip()
    return not (
        stripped.startswith("{") or stripped.startswith("[") or stripped.startswith("```")
    )


def _normalize_declared(declared) -> tuple[dict, ...]:
    """The declared clips, in request order, as the decode's coverage oracle.

    Each item may be a :class:`RequestClip` or a mapping; only the clip id, the aligned
    ``frame_count`` and the ordered movable (``timing_mode == "pe"``) guide ids are used.
    """
    clips = []
    for item in declared or ():
        fields = _clip_fields(item)
        movable = []
        for row in fields["guides"]:
            if isinstance(row, Mapping):
                guide_id = row.get("guide_id")
                timing_mode = row.get("timing_mode")
            else:
                guide_id = getattr(row, "guide_id", None)
                timing_mode = getattr(row, "timing_mode", None)
            if timing_mode == "pe" and isinstance(guide_id, str) and guide_id:
                movable.append(guide_id)
        clips.append(
            {
                "clip_id": fields["clip_id"],
                "frame_count": _int_value(fields["frame_count"]),
                "movable_guide_ids": tuple(movable),
            }
        )
    return tuple(clips)


def _declared_clips(scene, requested_ids) -> tuple[dict, ...]:
    """The requested clips of one scene, in requested order, as decoder declarations."""
    requested = [_text(item) for item in (requested_ids or ())]
    if len(set(requested)) != len(requested):
        raise ValidationError("coverage", "The requested clip list contains a duplicate clip id.")
    available = {}
    for clip in getattr(scene, "clips", ()) or ():
        fields = _clip_fields(clip)
        clip_id = fields["clip_id"]
        if clip_id and clip_id not in available:
            available[clip_id] = fields
    declared = []
    for clip_id in requested:
        fields = available.get(clip_id)
        if fields is None:
            raise ValidationError(
                "coverage", f"The requested clip {clip_id} is not part of this scene."
            )
        declared.append(
            {
                "clip_id": clip_id,
                "frame_count": fields["frame_count"],
                "guides": tuple(fields["guides"]),
            }
        )
    return tuple(declared)


def _fl2va_guide_frames(value, declared: Mapping, clip_id: str) -> tuple[tuple[str, int], ...]:
    """One clip's ``guide_frames`` map, checked against exactly its movable guide ids.

    A Fixed or unknown key is invalid, a missing movable key is invalid, ``{}`` is required
    exactly when the clip has no movable guide, and every value is a JSON integer (never a
    boolean, float, numeric string or ``null``) inside ``1..frame_count-2``.  The returned
    pairs are in declared card order.  Messages name the member and the clip, never the key
    or the value.
    """
    if not isinstance(value, Mapping):
        raise InvalidResponse(
            f'The provider answer for clip {clip_id} carried no "guide_frames" object.'
        )
    movable = declared["movable_guide_ids"]
    keys = list(value.keys())
    if any(not isinstance(key, str) for key in keys):
        raise InvalidResponse(
            f'The "guide_frames" map for clip {clip_id} carried a non-string key.'
        )
    if any(key not in movable for key in keys):
        raise InvalidResponse(
            f'The "guide_frames" map for clip {clip_id} named a guide that is not one of '
            "that clip's movable guide ids."
        )
    if set(keys) != set(movable):
        raise InvalidResponse(
            f'The "guide_frames" map for clip {clip_id} did not cover exactly that clip\'s '
            "movable guide ids."
        )
    frame_count = declared["frame_count"]
    frames = []
    for guide_id in movable:
        index = value[guide_id]
        if not isinstance(index, int) or isinstance(index, bool):
            raise InvalidResponse(
                f'A "guide_frames" value for clip {clip_id} was not a JSON integer.'
            )
        if not 1 <= index <= frame_count - 2:
            raise InvalidResponse(
                f'A "guide_frames" value for clip {clip_id} was outside the interior '
                f"1..{frame_count - 2}."
            )
        frames.append((guide_id, index))
    return tuple(frames)


def _fl2va_entry(raw_entry, declared: Mapping) -> FL2VAEntry:
    """Validate one entry object against its declared clip and return the value."""
    clip_id = declared["clip_id"]
    if not isinstance(raw_entry, Mapping):
        raise InvalidResponse("A provider answer entry was not an object.")
    if any(key not in FL2VA_ENTRY_MEMBERS for key in raw_entry):
        raise InvalidResponse("A provider answer entry carried an unknown member.")
    value = raw_entry.get("clip_id")
    if not isinstance(value, str) or not value.strip():
        raise InvalidResponse("A provider answer entry carried no clip id.")
    if value != clip_id:
        raise InvalidResponse(
            "A provider answer entry's clip id was not the declared clip id for its position."
        )
    prompt = raw_entry.get("prompt")
    if not isinstance(prompt, Mapping):
        raise InvalidResponse(
            f'The provider answer for clip {clip_id} carried no "prompt" object.'
        )
    if any(key not in FL2VA_PROMPT_MEMBERS for key in prompt):
        raise InvalidResponse(f'The prompt for clip {clip_id} carried an unknown member.')
    if any(member not in prompt for member in FL2VA_PROMPT_MEMBERS):
        raise InvalidResponse(f'The prompt for clip {clip_id} was missing a named member.')
    members = {}
    for member in FL2VA_PROMPT_MEMBERS:
        member_value = prompt[member]
        if not isinstance(member_value, str):
            raise InvalidResponse(
                f'The prompt member "{member}" for clip {clip_id} was not a string.'
            )
        members[member] = member_value
    description = members["integrated_multimodal_description"]
    if not description.strip():
        raise InvalidResponse(
            f'The prompt for clip {clip_id} carried an empty integrated description.'
        )
    guide_frames = _fl2va_guide_frames(
        raw_entry.get("guide_frames"), declared, clip_id
    )
    return FL2VAEntry(
        clip_id=clip_id,
        integrated_multimodal_description=description,
        overall_soundscape=members["overall_soundscape"],
        non_diegetic_music=members["non_diegetic_music"],
        guide_frames=guide_frames,
    )


def _validate_fl2va_answer(object_text: str, *, request_id, declared) -> FL2VAAnswer:
    """Decode one answer object and enforce the closed ``fl2va-enhancement/1`` table.

    A structurally acceptable ``status: "refused"`` answer raises :class:`RefusedResponse`
    with its closed-vocabulary reason; every other violation raises :class:`InvalidResponse`.
    """
    try:
        raw = _loads_strict(object_text)
    except _DuplicateKeyError:
        raise InvalidResponse(
            "The provider answer contained a duplicate JSON object key."
        ) from None
    except ValueError:
        raise InvalidResponse("The provider answer was not readable JSON.") from None
    if not isinstance(raw, Mapping):
        raise InvalidResponse("The provider answer was not a JSON object.")
    if any(key not in FL2VA_ANSWER_MEMBERS for key in raw):
        raise InvalidResponse("The provider answer carried an unknown top-level member.")
    schema = raw.get("schema")
    if not isinstance(schema, str) or schema != FL2VA_SCHEMA_ID:
        raise InvalidResponse(
            f'The provider answer\'s "schema" member was not "{FL2VA_SCHEMA_ID}".'
        )
    status = raw.get("status")
    if not isinstance(status, str) or status not in FL2VA_STATUSES:
        raise InvalidResponse(
            'The provider answer\'s "status" member was not "ok" or "refused".'
        )
    marker = raw.get("request_id")
    if not isinstance(marker, str) or not marker or marker != _text(request_id):
        raise InvalidResponse(
            'The provider answer\'s "request_id" member did not echo the request marker.'
        )
    if status == "refused":
        if "entries" in raw:
            raise InvalidResponse('A refused provider answer carried an "entries" member.')
        reason = raw.get("reason", "other")
        if not isinstance(reason, str) or reason not in FL2VA_REASONS:
            raise InvalidResponse(
                'A refused provider answer carried an unknown "reason" member.'
            )
        raise RefusedResponse(reason)
    if "reason" in raw:
        raise InvalidResponse('An accepted provider answer carried a "reason" member.')
    raw_entries = raw.get("entries")
    if not isinstance(raw_entries, (list, tuple)) or not raw_entries:
        raise InvalidResponse('An accepted provider answer carried no "entries" list.')
    declared_clips = _normalize_declared(declared)
    if len(raw_entries) != len(declared_clips):
        raise InvalidResponse(
            "The provider answer's entry count did not match the requested clips."
        )
    entries = tuple(
        _fl2va_entry(raw_entry, declared_clip)
        for raw_entry, declared_clip in zip(raw_entries, declared_clips)
    )
    ids = [entry.clip_id for entry in entries]
    if len(set(ids)) != len(ids):
        raise InvalidResponse("The provider answer carried more than one entry for one clip.")
    if ids != [declared_clip["clip_id"] for declared_clip in declared_clips]:
        raise InvalidResponse(
            "The provider answer's entries were not in the requested clip id order."
        )
    return FL2VAAnswer(entries=entries, status="ok", request_id=marker)


def parse_fl2va_answer(body: bytes, *, request_id, declared) -> FL2VAAnswer:
    """Decode one FL2VA provider body and decide the fixed six-row precedence.

    Rows, highest first: (1) a structured provider refusal (an envelope refusal field or a
    ``refusal``/``content_filter`` finish reason); (2) a structurally acceptable
    ``status: "refused"`` answer with its closed-vocabulary reason; (3) an anchored refusal
    phrase at offset 0 of a non-JSON plain reply, or at offset 0 of an otherwise valid
    answer's integrated description; (4) a ``length`` finish reason; (5) any other structural
    invalidity; (6) an otherwise valid answer.

    The decision is staged, not an early-exit chain: the signals are collected first, the
    exactly-one-object extraction is attempted only for JSON content, rows 1-3 are evaluated
    against the signals and the decoded object, only then is ``length`` consulted, and only
    then is invalidity raised.  Every rejection is a bounded typed error that names the rule
    and never echoes provider text.
    """
    if isinstance(body, (bytearray, memoryview)):
        body = bytes(body)
    if not isinstance(body, bytes):
        raise InvalidResponse("The provider response was not a byte sequence.")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        raise InvalidResponse("The provider response was not valid UTF-8 text.") from None
    try:
        payload = _loads_strict(text)
    except _DuplicateKeyError:
        raise InvalidResponse(
            "The provider response contained a duplicate JSON object key."
        ) from None
    except ValueError:
        raise InvalidResponse("The provider response was not valid JSON.") from None
    signals = _response_signals(payload)
    # Row 1: a structured provider refusal outranks everything, including a valid answer.
    if signals.envelope_refused or signals.finish_reason in _REFUSAL_FINISH_REASONS:
        raise RefusedResponse("safety")
    if signals.content is None:
        # Row 4 before row 5: a truncation signal outranks the structural envelope failure.
        if signals.finish_reason == "length":
            raise IncompleteResponse()
        raise InvalidResponse(
            signals.envelope_error
            or signals.content_error
            or "The provider response carried no message."
        )
    content = signals.content
    if _is_plain_reply(content):
        # Row 3: only a non-JSON plain reply can be an anchored refusal here.
        if _anchored_refusal(content):
            raise RefusedResponse("other")
        # Row 4 before row 5: an unanchored plain reply with ``length`` is incomplete.
        if signals.finish_reason == "length":
            raise IncompleteResponse()
        raise InvalidResponse("The provider answer was not one JSON object.")
    invalid = None
    answer = None
    try:
        answer = _validate_fl2va_answer(
            _one_answer_object(content), request_id=request_id, declared=declared
        )
    except RefusedResponse:
        raise
    except InvalidResponse as error:
        invalid = error
    if answer is not None:
        # Row 3's JSON branch: an anchored phrase at the start of an otherwise valid answer.
        if any(
            _anchored_refusal(entry.integrated_multimodal_description)
            for entry in answer.entries
        ):
            raise RefusedResponse("other")
        # Row 4 before row 6: a truncated-but-parseable answer is never accepted complete.
        if signals.finish_reason == "length":
            raise IncompleteResponse()
        return answer
    # Row 4 before row 5: ``length`` outranks the collected structural invalidity.
    if signals.finish_reason == "length":
        raise IncompleteResponse()
    raise invalid


def parse_response(body: bytes) -> tuple[ProposalEntry, ...]:
    """Parse one Ref2VA provider body into ordered entries; every failure is bounded.

    The chat envelope is decoded strictly (a duplicate object key is refused), then exactly
    one fenced block is stripped (never more), and the content must *be* one JSON object
    with a ``prompts`` list of ``{clip_id, prompt}`` objects.  Surrounding prose is no longer
    tolerated.  Messages never include any part of the raw body.
    """
    if isinstance(body, (bytearray, memoryview)):
        body = bytes(body)
    if not isinstance(body, bytes):
        raise ValidationError("response", "The provider response was not a byte sequence.")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        raise ValidationError("response", "The provider response was not valid UTF-8 text.") from None
    try:
        payload = _loads_strict(text)
    except _DuplicateKeyError:
        raise ValidationError(
            "response", "The provider response contained a duplicate JSON object key."
        ) from None
    except ValueError:
        raise ValidationError("response", "The provider response was not valid JSON.") from None
    content = _response_content(payload)
    object_text = _one_answer_object(content)
    try:
        answered = _loads_strict(object_text)
    except _DuplicateKeyError:
        raise ValidationError(
            "response", "The provider answer contained a duplicate JSON object key."
        ) from None
    except ValueError:
        raise ValidationError("response", "The provider answer was not readable JSON.") from None
    if not isinstance(answered, Mapping):
        raise ValidationError("response", "The provider answer was not a JSON object.")
    raw_entries = answered.get("prompts")
    if not isinstance(raw_entries, (list, tuple)):
        raise ValidationError("response", 'The provider answer carried no "prompts" list.')
    entries = []
    for item in raw_entries:
        if not isinstance(item, Mapping):
            raise ValidationError("response", "A provider prompt entry was not an object.")
        clip_id = item.get("clip_id")
        prompt = item.get("prompt")
        if not isinstance(clip_id, str) or not clip_id.strip():
            raise ValidationError("response", "A provider prompt entry carried no clip id.")
        if not isinstance(prompt, str):
            raise ValidationError("response", "A provider prompt entry carried no prompt text.")
        entries.append(ProposalEntry(clip_id=clip_id, prompt=prompt))
    return tuple(entries)


# --------------------------------------------------------------------------------------
# FL2VA merged schedule feasibility and the closed cue grammar (two owned passes)
#
# The passes are deliberately separate and are never conflated.  The pre-request pass
# (:func:`validate_fl2va_authored_schedule`) sees only the persisted authored rows, the
# aligned frame counts and the actual anchors, so a locally infeasible authored schedule
# sends zero online requests.  The post-response pass (:func:`validate_fl2va_schedule`,
# :func:`validate_fl2va_cues`, :func:`compose_fl2va_prompt` and
# :func:`fl2va_post_response_validation`) sees the provider's chosen integers and refuses
# the whole merged series before anything is published, admitted or conditioned on.  A
# provisional placement is never returned, persisted or sent.
# --------------------------------------------------------------------------------------
def resolve_guide_index(frame_idx, frame_count) -> int:
    """The one index-resolution rule, mirroring the conditioner (``fl2va_engine.py:1318``).

    A non-negative authored index resolves to itself; a negative one counts back from the
    aligned length.  A result outside ``0..frame_count-1`` is refused by the caller and is
    never clamped here, so this module and the renderer cannot disagree about one row.
    """
    index = _int_value(frame_idx)
    count = _int_value(frame_count)
    return index if index >= 0 else count + index


def _row_field(row, name, default=None):
    """Read one guide-row member: a :class:`GuideRow` carrier or a plain mapping row."""
    if isinstance(row, Mapping):
        return row.get(name, default)
    return getattr(row, name, default)


def _schedule_rows(clip_id: str, value) -> tuple[dict, ...]:
    """One clip's persisted rows in card order, typed before any timing decision.

    A modern row is ``{guide_id, frame_idx, timing_mode}`` validated on the raw persisted
    values: the stable id is non-blank, ``frame_idx`` is a JSON integer (never a boolean,
    float, numeric string or ``None``) and the mode is one of ``GUIDE_TIMING_MODES``.  A row
    without a mode is Fixed, exactly like the legacy normalization
    (``extender.py:3014-3037``), so both passes classify every row identically.  A
    malformed row is refused with a bounded message naming the clip and the row position;
    it is never repaired into a Fixed zero and never dropped.
    """
    rows = []
    for position, row in enumerate(value or (), start=1):
        if not isinstance(row, (Mapping, GuideRow)):
            raise ValidationError(
                "schedule",
                f"Clip {clip_id} guide row {position} is malformed: it is not a guide row.",
            )
        guide_id = _row_field(row, "guide_id")
        frame_idx = _row_field(row, "frame_idx")
        timing_mode = _row_field(row, "timing_mode")
        if not isinstance(guide_id, str) or not guide_id.strip():
            raise ValidationError(
                "schedule",
                f"Clip {clip_id} guide row {position} is malformed: it carries no stable "
                "guide id.",
            )
        if isinstance(frame_idx, bool) or not isinstance(frame_idx, int):
            raise ValidationError(
                "schedule",
                f"Clip {clip_id} guide row {position} is malformed: its frame_idx is not an "
                "integer.",
            )
        if timing_mode is None:
            timing_mode = "fixed"
        if timing_mode not in GUIDE_TIMING_MODES:
            raise ValidationError(
                "schedule",
                f"Clip {clip_id} guide row {position} is malformed: its timing_mode is not "
                "fixed or pe.",
            )
        rows.append(
            {"guide_id": guide_id, "frame_idx": frame_idx, "timing_mode": timing_mode}
        )
    return tuple(rows)


def _schedule_clips(clips, frame_counts) -> tuple[dict, ...]:
    """The ordered clips as ``{clip_id, frame_count, rows}`` schedule plans."""
    planned = []
    seen = set()
    for clip in clips or ():
        fields = _clip_fields(clip)
        clip_id = fields["clip_id"]
        if not clip_id:
            raise ValidationError("schedule", "A clip in the guide schedule carries no clip id.")
        if clip_id in seen:
            raise ValidationError("schedule", f"The clip list repeats clip id {clip_id}.")
        seen.add(clip_id)
        raw_count = fields["frame_count"]
        if isinstance(frame_counts, Mapping) and clip_id in frame_counts:
            raw_count = frame_counts[clip_id]
        if isinstance(raw_count, bool) or not isinstance(raw_count, int):
            raise ValidationError("schedule", f"Clip {clip_id} frame_count is not an integer.")
        planned.append(
            {
                "clip_id": clip_id,
                "frame_count": raw_count,
                "rows": _schedule_rows(clip_id, fields["guides"]),
            }
        )
    return tuple(planned)


def _anchor_frames(anchors, clip_id, frame_count) -> frozenset:
    """The clip-local frames an actual First/Last image occupies (``0``/``frame_count-1``).

    ``anchors`` maps a clip id to its two presence flags, given as a mapping
    (``{"first": bool, "last": bool}``), a sequence naming the present endpoints (for
    example ``("first", "last")``), or an object with ``first``/``last`` attributes.  A
    missing clip has no anchors, so a row on ``0``/``frame_count-1`` is then refused by the
    interior bound instead of the anchor rule - the two guards stay distinguishable.
    """
    value = anchors.get(clip_id) if isinstance(anchors, Mapping) else None
    if value is None:
        return frozenset()
    if isinstance(value, Mapping):
        first = bool(value.get("first"))
        last = bool(value.get("last"))
    elif isinstance(value, str):
        first = "first" in value
        last = "last" in value
    elif isinstance(value, (list, tuple, set, frozenset)):
        first = "first" in value
        last = "last" in value
    else:
        first = bool(getattr(value, "first", False))
        last = bool(getattr(value, "last", False))
    frames = set()
    if frame_count > 0:
        if first:
            frames.add(0)
        if last:
            frames.add(frame_count - 1)
    return frozenset(frames)


def validate_fl2va_authored_schedule(clips, *, frame_counts, anchors) -> Mapping[str, Any]:
    """The **pre-request** authored/feasibility pass; it takes no provider value at all.

    It reads the persisted rows in card order and refuses, with a bounded message naming
    the clip and the offending row ids: a duplicate ``guide_id`` inside one clip (ids are
    per-clip; no cross-clip uniqueness is asserted), an authored Fixed index that resolves
    outside the interior ``1..frame_count-2``, an authored Fixed row on a frame an actual
    First/Last image occupies, contradictory order between two Fixed rows, and
    infeasibility of the declared movable count.  Feasibility is one forward scan that
    places each movable row at its earliest legal index (>= 1, at least
    ``FL2VA_MIN_GUIDE_GAP_FRAMES`` frames after the previous placed row, <=
    ``frame_count-2``) without ever using a provider value.

    On success it returns ``{"feasible": True, "lower_bounds": {clip_id: [int, ...]}}``:
    the earliest legal bound per movable row, in card order.  It never returns a placement,
    so there is no provisional schedule for anything downstream to leak, and an infeasible
    schedule returns nothing at all.  Zero-guide clips, Fixed-only clips and an empty series
    are legal.  No environment read, no file I/O, no network, no provider call.
    """
    planned = _schedule_clips(clips, frame_counts)
    lower_bounds = {}
    for plan in planned:
        clip_id = plan["clip_id"]
        frame_count = plan["frame_count"]
        rows = plan["rows"]
        occupied = _anchor_frames(anchors, clip_id, frame_count)
        seen = set()
        for row in rows:
            if row["guide_id"] in seen:
                raise ValidationError(
                    "schedule",
                    f"Clip {clip_id} repeats guide id {row['guide_id']} in its card rows.",
                )
            seen.add(row["guide_id"])
        if rows and frame_count < 3:
            raise ValidationError(
                "schedule",
                f"Clip {clip_id} has {frame_count} frames, so its {len(rows)} guide rows "
                "have no interior frame to occupy.",
            )
        upper = frame_count - 2
        cursor = None
        cursor_id = ""
        last_fixed = None
        last_fixed_id = ""
        bounds = []
        for row in rows:
            guide_id = row["guide_id"]
            if row["timing_mode"] == "pe":
                earliest = 1 if cursor is None else cursor + FL2VA_MIN_GUIDE_GAP_FRAMES
                if earliest > upper:
                    raise ValidationError(
                        "schedule",
                        f"Clip {clip_id} movable guide {guide_id} has no legal frame at or "
                        f"after {earliest} inside 1..{upper} with the "
                        f"{FL2VA_MIN_GUIDE_GAP_FRAMES}-frame gap.",
                    )
                bounds.append(earliest)
                cursor = earliest
                cursor_id = guide_id
                continue
            resolved = resolve_guide_index(row["frame_idx"], frame_count)
            if resolved in occupied:
                endpoint = "First" if resolved == 0 else "Last"
                raise ValidationError(
                    "schedule",
                    f"Clip {clip_id} Fixed guide {guide_id} resolves to frame {resolved}, "
                    f"which holds the clip's {endpoint} image.",
                )
            if not 1 <= resolved <= upper:
                raise ValidationError(
                    "schedule",
                    f"Clip {clip_id} Fixed guide {guide_id} resolves to frame {resolved}, "
                    f"outside the interior 1..{upper}.",
                )
            if last_fixed is not None and resolved <= last_fixed:
                raise ValidationError(
                    "schedule",
                    f"Clip {clip_id} Fixed guides are not in strictly increasing card "
                    f"order: {last_fixed_id} resolves to {last_fixed} before {guide_id} at "
                    f"{resolved}.",
                )
            if cursor is not None and resolved - cursor < FL2VA_MIN_GUIDE_GAP_FRAMES:
                raise ValidationError(
                    "schedule",
                    f"Clip {clip_id} guide {guide_id} at {resolved} cannot follow guide "
                    f"{cursor_id} at {cursor} with the {FL2VA_MIN_GUIDE_GAP_FRAMES}-frame "
                    "gap.",
                )
            cursor = resolved
            cursor_id = guide_id
            last_fixed = resolved
            last_fixed_id = guide_id
        lower_bounds[clip_id] = bounds
    return {"feasible": True, "lower_bounds": lower_bounds}


def _provider_indices(provider_frames, clip_id) -> dict:
    """One clip's provider-chosen ``guide_id -> integer`` map, typed and bounded.

    ``provider_frames`` is keyed by clip id (a guide id is unique only within its clip) and
    each value is either a mapping of movable guide id to index or a sequence of
    ``(guide_id, index)`` pairs.  The decode already enforced the closed member table; this
    re-types the values so a malformed value can never become a timing input.
    """
    if provider_frames is None:
        return {}
    if not isinstance(provider_frames, Mapping):
        raise ValidationError("schedule", "The provider guide frames are not a mapping.")
    value = provider_frames.get(clip_id)
    if value is None:
        return {}
    if isinstance(value, Mapping):
        pairs = list(value.items())
    elif isinstance(value, (list, tuple)):
        pairs = []
        for item in value:
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                raise ValidationError(
                    "schedule",
                    f"Clip {clip_id} provider guide frames are not guide id and index pairs.",
                )
            pairs.append((item[0], item[1]))
    else:
        raise ValidationError(
            "schedule", f"Clip {clip_id} provider guide frames are not a guide id map."
        )
    indices = {}
    for key, raw in pairs:
        guide_id = _text(key)
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ValidationError(
                "schedule",
                f"Clip {clip_id} guide {guide_id} provider index is not an integer.",
            )
        if guide_id in indices:
            raise ValidationError(
                "schedule",
                f"Clip {clip_id} repeats a provider index for guide {guide_id}.",
            )
        indices[guide_id] = raw
    return indices


def validate_fl2va_schedule(
    clips, *, provider_frames, frame_counts, anchors, lower_bounds=None
) -> Mapping[str, Any]:
    """The **post-response** merged-series decision over Fixed *and* movable rows.

    It runs the authored pass first (so duplicate ids, malformed rows, invalid Fixed
    indices and authored infeasibility are refused before a provider value is placed),
    then places the provider-chosen indices in card order and re-validates the whole
    series: interior ``1..frame_count-2``, strictly increasing, at least
    ``FL2VA_MIN_GUIDE_GAP_FRAMES`` frames between neighbours, no row on an actual
    First/Last frame, and no provider value below the pre-request lower bound for its row.
    A series legal only as the provider-returned subset is therefore refused, because the
    scan always covers the whole series.

    ``lower_bounds`` is the pre-request handoff: it carries numbers only and can only
    tighten the authored scan's own bound (the authored bound always applies), so a caller
    can neither invert the passes nor substitute the scan's placement for the provider's
    chosen index.  On success it returns
    ``{"resolved": {clip_id: [{guide_id, frame_idx, timing_mode, resolved_index}, ...]},
    "merged": [...]}`` in request order then card order; on any refusal it raises
    :class:`ValidationError` with category ``"schedule"`` and returns no placement at all,
    so a provisional schedule can never reach conditioning or be persisted.  Pure.
    """
    planned = _schedule_clips(clips, frame_counts)
    authored = validate_fl2va_authored_schedule(
        clips, frame_counts=frame_counts, anchors=anchors
    )
    declared_bounds = lower_bounds if isinstance(lower_bounds, Mapping) else {}
    resolved = {}
    merged = []
    for plan in planned:
        clip_id = plan["clip_id"]
        frame_count = plan["frame_count"]
        rows = plan["rows"]
        occupied = _anchor_frames(anchors, clip_id, frame_count)
        upper = frame_count - 2
        values = _provider_indices(provider_frames, clip_id)
        movable_ids = [row["guide_id"] for row in rows if row["timing_mode"] == "pe"]
        positions = {guide_id: position for position, guide_id in enumerate(movable_ids)}
        for guide_id in values:
            if guide_id not in positions:
                raise ValidationError(
                    "schedule",
                    f"Clip {clip_id} provider indices name guide {guide_id}, which is not a "
                    "movable guide of that clip.",
                )
        for guide_id in movable_ids:
            if guide_id not in values:
                raise ValidationError(
                    "schedule",
                    f"Clip {clip_id} movable guide {guide_id} has no provider index.",
                )
        bounds = list(authored["lower_bounds"][clip_id])
        handoff = declared_bounds.get(clip_id)
        if handoff is not None:
            if not isinstance(handoff, (list, tuple)) or len(handoff) != len(bounds):
                raise ValidationError(
                    "schedule",
                    f"Clip {clip_id} lower bounds do not match its {len(bounds)} movable "
                    "rows.",
                )
            for position, value in enumerate(handoff):
                if isinstance(value, bool) or not isinstance(value, int):
                    raise ValidationError(
                        "schedule",
                        f"Clip {clip_id} lower bound {position + 1} is not an integer.",
                    )
                bounds[position] = max(bounds[position], value)
        placed = []
        cursor = None
        cursor_id = ""
        for row in rows:
            guide_id = row["guide_id"]
            if row["timing_mode"] == "pe":
                index = values[guide_id]
                bound = bounds[positions[guide_id]]
                if index < bound:
                    raise ValidationError(
                        "schedule",
                        f"Clip {clip_id} movable guide {guide_id} is at frame {index}, "
                        f"before the earliest legal frame {bound}.",
                    )
                frame_idx = index
                resolved_index = index
            else:
                frame_idx = row["frame_idx"]
                resolved_index = resolve_guide_index(frame_idx, frame_count)
            if resolved_index in occupied:
                endpoint = "First" if resolved_index == 0 else "Last"
                raise ValidationError(
                    "schedule",
                    f"Clip {clip_id} guide {guide_id} resolves to frame {resolved_index}, "
                    f"which holds the clip's {endpoint} image.",
                )
            if not 1 <= resolved_index <= upper:
                raise ValidationError(
                    "schedule",
                    f"Clip {clip_id} guide {guide_id} resolves to frame {resolved_index}, "
                    f"outside the interior 1..{upper}.",
                )
            if cursor is not None:
                if resolved_index <= cursor:
                    raise ValidationError(
                        "schedule",
                        f"Clip {clip_id} guides are not in strictly increasing card order: "
                        f"{cursor_id} at {cursor} before {guide_id} at {resolved_index}.",
                    )
                if resolved_index - cursor < FL2VA_MIN_GUIDE_GAP_FRAMES:
                    raise ValidationError(
                        "schedule",
                        f"Clip {clip_id} guides {cursor_id} at {cursor} and {guide_id} at "
                        f"{resolved_index} are {resolved_index - cursor} frames apart; the "
                        f"minimum guide gap is {FL2VA_MIN_GUIDE_GAP_FRAMES} frames.",
                    )
            placed.append(
                {
                    "guide_id": guide_id,
                    "frame_idx": frame_idx,
                    "timing_mode": row["timing_mode"],
                    "resolved_index": resolved_index,
                }
            )
            cursor = resolved_index
            cursor_id = guide_id
        resolved[clip_id] = placed
        merged.extend(dict(item, clip_id=clip_id) for item in placed)
    return {"resolved": resolved, "merged": merged}


def validate_fl2va_cues(prompt_text, *, clip_id, guide_rows) -> str:
    """The closed cue grammar over one clip's ``integrated_multimodal_description``.

    Every declared row's beat token ``[G<n>]`` (``n`` the row's 1-based card position, the
    spelling step 02 declared) appears exactly once, in card order.  Refused with a bounded
    message naming the clip and, where one exists, the offending row: a missing, unknown,
    repeated or misplaced token, a noncanonical spelling (``[G01]``/``[g1]``), any
    undeclared bracket token (``[Subject 2]``, ``[G#]``), an unresolved placeholder, a cut
    token, a raw ``N.NN s``/``frame N``/``#N`` assertion, an angle tag outside the declared
    ``<Picture n>``/``<Video n>``/``<Audio n>`` families, and no second schedule block (a
    second contiguous run of declared tokens is a repeated token).  An isolated
    ``[G...]``-like fragment in ordinary prose is therefore refused, while ordinary
    dialogue or an isolated word never matches.  The per-clip declared-slot membership of
    the accepted tag families stays with :func:`validate_entries`.

    Returns the prompt text unchanged when it is legal; the timestamp substitution is the
    separate :func:`compose_fl2va_prompt`, so the decision and the emitted copy can be
    tested independently.  Pure: no provider call, no environment read, no file I/O.
    """
    text = _text(prompt_text)
    declared = [_text(_row_field(row, "guide_id")) for row in guide_rows or ()]
    if PLACEHOLDER_PATTERN.search(text):
        raise ValidationError("cues", f"Clip {clip_id} carries an unresolved placeholder.")
    if CUT_TOKEN_PATTERN.search(text):
        raise ValidationError(
            "cues",
            f"Clip {clip_id} carries a cut token; there is no free-standing cut grammar.",
        )
    for pattern in RAW_TIME_ASSERTION_PATTERNS:
        if pattern.search(text):
            raise ValidationError(
                "cues",
                f"Clip {clip_id} asserts a raw time or frame value; guide times are "
                "supplied by the server, never asserted.",
            )
    if FOREIGN_BRACKET_PATTERN.search(text):
        raise ValidationError(
            "cues",
            f"Clip {clip_id} carries an undeclared bracket token; only the declared [G<n>] "
            "beats are accepted.",
        )
    for match in ANGLE_TAG_PATTERN.finditer(text):
        declared_tag = DECLARED_ANGLE_TAG_PATTERN.fullmatch(match.group(0))
        if declared_tag is None or int(declared_tag.group(1)) < 1:
            raise ValidationError(
                "cues",
                f"Clip {clip_id} carries a tag that is not one of the clip's declared "
                "Picture, Video or Audio tags.",
            )
    expected = list(range(1, len(declared) + 1))
    observed = []
    for match in CUE_TOKEN_PATTERN.finditer(text):
        ordinal = int(match.group(1))
        if match.group(0) != f"[G{ordinal}]":
            raise ValidationError(
                "cues",
                f"Clip {clip_id} carries a noncanonical beat token; the accepted spelling "
                "is [G<n>] for a declared card position.",
            )
        if ordinal not in expected:
            raise ValidationError(
                "cues",
                f"Clip {clip_id} carries unknown beat token number {ordinal}; only "
                f"{len(expected)} declared beat token(s) are accepted.",
            )
        observed.append(ordinal)
    seen = set()
    for ordinal in observed:
        if ordinal in seen:
            raise ValidationError(
                "cues",
                f"Clip {clip_id} repeats beat token number {ordinal} for guide "
                f"{declared[ordinal - 1]}; every declared beat appears exactly once.",
            )
        seen.add(ordinal)
    missing = [ordinal for ordinal in expected if ordinal not in seen]
    if missing:
        raise ValidationError(
            "cues",
            f"Clip {clip_id} is missing beat token number {missing[0]} for guide "
            f"{declared[missing[0] - 1]}.",
        )
    if observed != expected:
        position = next(
            index for index, value in enumerate(observed) if value != expected[index]
        )
        raise ValidationError(
            "cues",
            f"Clip {clip_id} places beat token number {observed[position]} out of card "
            f"order; beat token number {expected[position]} is expected at that position.",
        )
    return text


def compose_fl2va_prompt(prompt_text, *, guide_rows) -> str:
    """The server substitution: each validated ``[G<n>]`` becomes ``[G<n> @ X.XX s]``.

    ``<seconds> = f"{resolved_index / FPS:.2f}"`` (24 fps clip-local; index 114 -> ``4.75``,
    132 -> ``5.50``, 264 -> ``11.00``), so the accepted guide and the emitted time agree by
    construction.  ``guide_rows`` carries the schedule pass's resolved rows in card order
    (each with an integer ``resolved_index``); every other byte of the prompt is returned
    unchanged, and no regex is claimed to prove narrative consistency.  Applied only after
    :func:`validate_fl2va_schedule` and :func:`validate_fl2va_cues` both accept.  Pure.
    """
    text = _text(prompt_text)
    rows = tuple(guide_rows or ())

    def substitute(match):
        ordinal = int(match.group(1))
        if not 1 <= ordinal <= len(rows):
            raise ValidationError(
                "cues", f"The guide rows carry no beat number {ordinal} to substitute."
            )
        resolved_index = _row_field(rows[ordinal - 1], "resolved_index")
        if isinstance(resolved_index, bool) or not isinstance(resolved_index, int):
            raise ValidationError(
                "schedule", "A guide row has no resolved index to substitute."
            )
        return f"[G{ordinal} @ {resolved_index / FPS:.2f} s]"

    return CUE_TOKEN_PATTERN.sub(substitute, text)


def _post_entries(value) -> tuple:
    """The post-response entry sequence, from a decoded answer or a raw-answer mapping."""
    if isinstance(value, FL2VAProposal):
        value = value.answer
    if isinstance(value, FL2VAAnswer):
        return value.entries
    if isinstance(value, Mapping):
        if any(key in CUT_KEYS for key in value):
            raise ValidationError(
                "cues",
                "The provider answer carries a cuts member; there is no free-standing cut "
                "grammar.",
            )
        entries = value.get("entries")
        if not isinstance(entries, (list, tuple)) or not entries:
            raise InvalidResponse("The FL2VA provider answer carried no entries.")
        return tuple(entries)
    if isinstance(value, (list, tuple)):
        if not value:
            raise InvalidResponse("The FL2VA provider answer carried no entries.")
        return tuple(value)
    raise InvalidResponse("The FL2VA provider answer was not decoded as a FL2VA answer.")


def _post_guide_frames(value, clip_id: str) -> tuple:
    """One entry's ``guide_frames`` as ordered ``(guide_id, index)`` pairs."""
    if value is None:
        return ()
    if isinstance(value, Mapping):
        pairs = list(value.items())
    elif isinstance(value, (list, tuple)):
        pairs = []
        for item in value:
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                raise InvalidResponse(
                    f'The "guide_frames" for clip {clip_id} was not guide id and index '
                    "pairs."
                )
            pairs.append((item[0], item[1]))
    else:
        raise InvalidResponse(
            f'The provider answer for clip {clip_id} carried no "guide_frames" object.'
        )
    frames = []
    seen = set()
    for key, index in pairs:
        guide_id = _text(key)
        if guide_id in seen:
            raise InvalidResponse(
                f'The "guide_frames" map for clip {clip_id} repeated a guide id.'
            )
        seen.add(guide_id)
        frames.append((guide_id, index))
    return tuple(frames)


def _post_entry(raw) -> FL2VAEntry:
    """One decoded or raw-answer-shaped entry, closed against the entry/prompt members."""
    if isinstance(raw, FL2VAEntry):
        return raw
    if not isinstance(raw, Mapping):
        raise InvalidResponse("A provider answer entry was not an object.")
    clip_id = _text(raw.get("clip_id"))
    if any(key in CUT_KEYS for key in raw):
        raise ValidationError(
            "cues",
            f"Clip {clip_id or 'the answer'} carries a cuts member; there is no "
            "free-standing cut grammar.",
        )
    if any(key not in FL2VA_ENTRY_MEMBERS for key in raw):
        raise InvalidResponse("A provider answer entry carried an unknown member.")
    if not clip_id:
        raise InvalidResponse("A provider answer entry carried no clip id.")
    prompt = raw.get("prompt")
    if not isinstance(prompt, Mapping):
        raise InvalidResponse(
            f'The provider answer for clip {clip_id} carried no "prompt" object.'
        )
    if any(key in CUT_KEYS for key in prompt):
        raise ValidationError(
            "cues",
            f"Clip {clip_id} carries a cuts member; there is no free-standing cut grammar.",
        )
    if any(key not in FL2VA_PROMPT_MEMBERS for key in prompt):
        raise InvalidResponse(f'The prompt for clip {clip_id} carried an unknown member.')
    for member in FL2VA_PROMPT_MEMBERS:
        if member not in prompt:
            raise InvalidResponse(f'The prompt for clip {clip_id} was missing a named member.')
        if not isinstance(prompt[member], str):
            raise InvalidResponse(
                f'The prompt member "{member}" for clip {clip_id} was not a string.'
            )
    description = prompt["integrated_multimodal_description"]
    if not description.strip():
        raise InvalidResponse(
            f'The prompt for clip {clip_id} carried an empty integrated description.'
        )
    return FL2VAEntry(
        clip_id=clip_id,
        integrated_multimodal_description=description,
        overall_soundscape=prompt["overall_soundscape"],
        non_diegetic_music=prompt["non_diegetic_music"],
        guide_frames=_post_guide_frames(raw.get("guide_frames"), clip_id),
    )


def fl2va_post_response_validation(
    answer, *, clips, frame_counts, anchors, lower_bounds=None
) -> Mapping[str, Any]:
    """One entry point for the post-response chain, run after exactly one POST.

    It accepts the decoded :class:`FL2VAAnswer` (or its entry sequence, or an
    already-validated :class:`FL2VAProposal`) plus the ordered clip declarations, runs
    :func:`validate_fl2va_schedule` over the whole merged series, then
    :func:`validate_fl2va_cues` for every clip and only then :func:`compose_fl2va_prompt`,
    and returns ``{"prompts": {clip_id: composed_text}, "resolved": ..., "merged": ...}``.
    On every refusal family it raises before returning, so a refused answer publishes
    nothing, admits nothing and reaches no conditioner.

    It reads no environment at all (the credential is unreachable from here by
    construction), opens no file and performs no provider call; its pre-request
    counterpart is :func:`validate_fl2va_authored_schedule`, which takes no answer and no
    provider value.
    """
    entries = tuple(_post_entry(raw) for raw in _post_entries(answer))
    planned = _schedule_clips(clips, frame_counts)
    if [plan["clip_id"] for plan in planned] != [entry.clip_id for entry in entries]:
        raise InvalidResponse(
            "The provider answer's entries were not in the declared clip id order."
        )
    schedule = validate_fl2va_schedule(
        clips,
        provider_frames={entry.clip_id: dict(entry.guide_frames) for entry in entries},
        frame_counts=frame_counts,
        anchors=anchors,
        lower_bounds=lower_bounds,
    )
    for plan, entry in zip(planned, entries):
        validate_fl2va_cues(
            entry.integrated_multimodal_description,
            clip_id=entry.clip_id,
            guide_rows=plan["rows"],
        )
    prompts = {}
    for plan, entry in zip(planned, entries):
        prompts[entry.clip_id] = compose_fl2va_prompt(
            entry.integrated_multimodal_description,
            guide_rows=schedule["resolved"][entry.clip_id],
        )
    return {
        "prompts": prompts,
        "resolved": schedule["resolved"],
        "merged": schedule["merged"],
    }


# --------------------------------------------------------------------------------------
# local validation: coverage, prompt bounds, tag syntax, accounting re-check
# --------------------------------------------------------------------------------------
def _reject_tags(clip_id, pattern, prompt, allowed, label) -> None:
    for match in pattern.finditer(prompt):
        slot = int(match.group(1))
        if slot not in allowed:
            raise ValidationError(
                "tags",
                f"The provider prompt for clip {clip_id} uses <{label} {slot}>, which is not "
                f"one of the clip's {label.lower()} slots.",
            )


def _reject_audio_tags(clip_id, prompt, allowed) -> None:
    for match in AUDIO_TAG_RE.finditer(prompt):
        slot = int(match.group(1))
        if slot not in allowed:
            raise ValidationError(
                "tags",
                f"The provider prompt for clip {clip_id} uses <Audio {slot}>, which is outside "
                "the clip's fixed audio selection.",
            )


def validate_entries(
    entries,
    *,
    scene,
    requested_ids,
    accounting_check=None,
):
    """Validate one decoded response against the scene it was requested for.

    The branch is selected by ``scene.schema_id``, never by sniffing the payload: an FL2VA
    scene converts and validates the decoded :class:`FL2VAAnswer` and returns an
    :class:`FL2VAProposal`; every other scene keeps the Ref2VA ``prompts`` validation
    byte-for-byte.  There is no cross-decoder fallback.
    """
    if getattr(scene, "schema_id", "") == FL2VA_SCHEMA_ID:
        return _validate_fl2va_entries(
            entries,
            scene=scene,
            requested_ids=requested_ids,
            accounting_check=accounting_check,
        )
    return _validate_ref2va_entries(
        entries,
        scene=scene,
        requested_ids=requested_ids,
        accounting_check=accounting_check,
    )


def _validate_fl2va_entries(
    entries,
    *,
    scene,
    requested_ids,
    accounting_check=None,
) -> FL2VAProposal:
    """Convert one decoded FL2VA answer into proposal entries plus per-clip guide maps.

    The decode already enforced the closed member table against the declared clips; this
    step re-checks the requested-id order (the caller's authority), copies each accepted
    description into a :class:`ProposalEntry`, runs the shared local clip/tag validation on
    those entries and returns each clip's accepted ``(guide_id, index)`` map for the
    publication step.  An already validated :class:`FL2VAProposal` is idempotent.
    """
    answer = entries.answer if isinstance(entries, FL2VAProposal) else entries
    if not isinstance(answer, FL2VAAnswer):
        raise InvalidResponse("The FL2VA provider answer was not decoded as a FL2VA answer.")
    requested = [_text(item) for item in (requested_ids or ())]
    if len(set(requested)) != len(requested):
        raise ValidationError("coverage", "The requested clip list contains a duplicate clip id.")
    answer_ids = [entry.clip_id for entry in answer.entries]
    if answer_ids != requested:
        raise ValidationError(
            "coverage", "The provider answer's entries were not in the requested clip id order."
        )
    copied = tuple(
        ProposalEntry(clip_id=entry.clip_id, prompt=entry.integrated_multimodal_description)
        for entry in answer.entries
    )
    validated = _validate_ref2va_entries(
        copied,
        scene=scene,
        requested_ids=requested_ids,
        accounting_check=accounting_check,
    )
    guide_frames = {entry.clip_id: entry.guide_frames for entry in answer.entries}
    return FL2VAProposal(entries=validated, guide_frames=guide_frames, answer=answer)


def _validate_ref2va_entries(
    entries,
    *,
    scene,
    requested_ids,
    accounting_check=None,
) -> tuple[ProposalEntry, ...]:
    """Strict local validation of one response against the scene it was requested for.

    Exactly one entry per requested id, no other clip, a non-empty bounded prompt, and
    only tags that name a slot the clip actually conditions on - a ``<Audio N>`` tag
    outside the clip's fixed selection is rejected, so generated text can never change
    audio selection or offsets.  ``accounting_check(clip_id, prompt)`` runs once per
    entry, in request order, and its exception propagates unchanged.
    """
    requested = [_text(item) for item in (requested_ids or ())]
    if len(set(requested)) != len(requested):
        raise ValidationError("coverage", "The requested clip list contains a duplicate clip id.")
    requested_set = set(requested)
    clips = {}
    for clip in getattr(scene, "clips", ()) or ():
        fields = _clip_fields(clip)
        if fields["clip_id"] and fields["clip_id"] not in clips:
            clips[fields["clip_id"]] = fields

    validated_entries = []
    seen = set()
    for entry in entries or ():
        item = _entry_of(entry)
        clip_id = item.clip_id
        if not clip_id:
            raise ValidationError("coverage", "The provider answer contains an entry without a clip id.")
        if clip_id in seen:
            raise ValidationError(
                "coverage",
                f"The provider answer contains more than one prompt for clip {clip_id}.",
            )
        seen.add(clip_id)
        if clip_id not in requested_set:
            raise ValidationError(
                "coverage",
                f"The provider answer contains a prompt for clip {clip_id}, which was not requested.",
            )
        fields = clips.get(clip_id)
        if fields is None:
            raise ValidationError(
                "coverage",
                f"The provider answer contains a prompt for clip {clip_id}, which is not part "
                "of this scene.",
            )
        if fields["validated"]:
            raise ValidationError(
                "coverage",
                f"The provider answer contains a prompt for clip {clip_id}, which is validated "
                "and keeps its card prompt.",
            )
        prompt = item.prompt
        if not prompt.strip():
            raise ValidationError(
                "coverage", f"The provider answer contains an empty prompt for clip {clip_id}."
            )
        if len(prompt) > MAX_OUTPUT_PROMPT_CHARS:
            raise ValidationError(
                "coverage",
                f"The provider prompt for clip {clip_id} is {len(prompt)} characters; the limit "
                f"is {MAX_OUTPUT_PROMPT_CHARS}.",
            )
        pictures = _slot_ints(fields["pictures"])
        videos = _slot_ints(fields["videos"])
        audio = _slot_ints(fields["audio"])
        _reject_tags(clip_id, PICTURE_TAG_RE, prompt, pictures, "Picture")
        _reject_tags(clip_id, VIDEO_TAG_RE, prompt, videos, "Video")
        _reject_audio_tags(clip_id, prompt, audio)
        if accounting_check is not None:
            accounting_check(clip_id, prompt)
        validated_entries.append(item)

    for clip_id in requested:
        if clip_id not in seen:
            raise ValidationError(
                "coverage", f"The provider answer contains no prompt for requested clip {clip_id}."
            )
    return tuple(validated_entries)


# --------------------------------------------------------------------------------------
# one request: resolve, build, post once, parse, validate
# --------------------------------------------------------------------------------------
def request_proposal(
    scene: SceneRequest,
    requested_ids: Sequence[str],
    *,
    transport=None,
    env=None,
    timeout=DEFAULT_TIMEOUT_SECONDS,
) -> tuple[ProposalEntry, ...] | FL2VAProposal:
    """One bounded POST to the fixed destination, returning validated entries.

    ``transport`` and ``env`` are injection points for the brokered suite; the
    production call site passes neither.  The payload is built and bounded first, so a
    locally rejected scene never reads the credential; the credential is then read once,
    immediately before the single call.  There is no retry.

    After that one response the decoder is selected by ``getattr(scene, "schema_id", "")``:
    an ``fl2va-enhancement/1`` scene is decoded by :func:`parse_fl2va_answer` against the
    scene's declared clip ids and guide rows and validated into an :class:`FL2VAProposal`;
    every other scene keeps :func:`parse_response` and the Ref2VA ``prompts`` entry shape.
    There is no second POST, no retry and no fallback from one decoder to the other.
    """
    body = build_request_body(scene, requested_ids)
    api_key, url = resolve_provider_config(getattr(scene, "model", ""), env=_environment(env))
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Authorization": "Bearer " + api_key,
    }
    sender = urllib_transport if transport is None else transport
    response = _single_post(
        sender, url, headers, body, _timeout_seconds(timeout), api_key
    )
    if getattr(scene, "schema_id", "") == FL2VA_SCHEMA_ID:
        answer = parse_fl2va_answer(
            response,
            request_id=getattr(scene, "request_id", ""),
            declared=_declared_clips(scene, requested_ids),
        )
        return validate_entries(answer, scene=scene, requested_ids=requested_ids)
    return validate_entries(parse_response(response), scene=scene, requested_ids=requested_ids)


def _environment(env):
    """The caller's mapping, or the process environment read at call time."""
    return os.environ if env is None else env


# --------------------------------------------------------------------------------------
# execution-copy application: never a write-back into the card text
# --------------------------------------------------------------------------------------
def applied_prompts(proposal, *, covered_ids) -> dict[str, str]:
    """The execution-copy prompt map, restricted to the covered clip ids.

    The caller's card text stays authoritative for state export, so this cannot become a
    write-back loop.  Nothing in ``proposal`` or in the caller's clips is mutated.
    """
    wanted = [_text(clip_id) for clip_id in (covered_ids or ())]
    available = {}
    for entry in getattr(proposal, "entries", ()) or ():
        clip_id = _text(getattr(entry, "clip_id", ""))
        if clip_id and clip_id not in available:
            available[clip_id] = _text(getattr(entry, "prompt", ""))
    return {clip_id: available[clip_id] for clip_id in wanted if clip_id in available}


def applied_entries_for_ui(proposal) -> list[dict]:
    """The ordered read-only preview rows: ``clip_id``, sanitized ``label``, ``prompt``."""
    rows = []
    for entry in getattr(proposal, "entries", ()) or ():
        clip_id = _text(getattr(entry, "clip_id", ""))
        rows.append(
            {
                "clip_id": clip_id,
                "label": _display_label(clip_id),
                "prompt": _text(getattr(entry, "prompt", "")),
            }
        )
    return rows
