"""Prompt-enhancement contract for the MiniMax H3 Extender.

This module is the single authoritative, import-clean contract for prompt
enhancement: the mode vocabulary and typed errors, the scene/request and proposal
data model, the immutable base fingerprint, the persisted per-component digest
record, the coverage set and proposal identity, the coverage-expansion merge, the
approval comparison with sanitized change categories, and the bounded, atomically
written, owner-scoped proposal record store.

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
import hashlib
import hmac
import json
import math
import os
import re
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

# Closed grammar of the one-shot ``enhancement_approval`` carrier envelope.  A carrier is
# either empty (an ordinary cacheable submission), a current proposal identity (an approved
# Manual render), an Automatic Run token, or exactly one Manual prompt-only action.  Every
# other non-empty value is a named configuration refusal; the bounds below keep a hand-edited
# widget value from becoming an unbounded message or a provider request.
CARRIER_KINDS = ("prepare", "regenerate", "auto")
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


def parse_carrier(value) -> Mapping[str, str]:
    """Parse the one-shot ``enhancement_approval`` carrier into its closed-set shape.

    Exactly four shapes are accepted: ``{"kind": "empty"}`` for an empty or whitespace
    value (an ordinary cacheable submission), ``{"kind": "approval", "identity": ...}`` for
    a current proposal identity, ``{"kind": "auto", "token": ...}`` for one deliberate
    Automatic Run, and ``{"kind": "prepare"|"regenerate", "scope": ..., "nonce": ...}`` for
    the Manual prompt-only action.  Every other non-empty value is refused as a bounded
    ``ConfigurationError("carrier", ...)`` whose message never echoes the value.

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
    if not isinstance(kind, str) or kind not in CARRIER_KINDS:
        raise ConfigurationError(
            "carrier", "The enhancement approval envelope names an unrecognised action."
        )
    if kind == "auto":
        if set(payload) - {"kind", "token"}:
            raise ConfigurationError(
                "carrier", "The Automatic enhancement envelope carries an unexpected member."
            )
        return {
            "kind": "auto",
            "token": _carrier_member(
                payload.get("token"), MAX_CARRIER_TOKEN_CHARS, "Automatic run token"
            ),
        }
    if set(payload) - {"kind", "scope", "nonce"}:
        raise ConfigurationError(
            "carrier",
            "The Manual enhancement envelope carries a member outside its kind, scope and "
            "nonce.",
        )
    return {
        "kind": kind,
        "scope": _carrier_member(payload.get("scope"), MAX_CARRIER_SCOPE_CHARS, "action scope"),
        "nonce": _carrier_member(payload.get("nonce"), MAX_CARRIER_TOKEN_CHARS, "action nonce"),
    }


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
_FENCE_PATTERN = re.compile(r"```[A-Za-z0-9_+-]*")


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
        "validated": bool(getattr(clip, "validated", False)),
    }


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


def _fl2va_manifest_line(clip, labels) -> str:
    """One FL2VA clip line: the aligned integer timing rails and the declared guide beats."""
    fields = _clip_fields(clip)
    pictures = ", ".join(
        f"Picture {slot}={labels.get(asset) or _UNATTACHED_IMAGE_LABEL}"
        for slot, asset in _picture_pairs(fields)
    )
    frame_count = _int_value(fields["frame_count"])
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
            f"Attached images: {len(labelled_images)} (one per distinct picture reference, in"
            " this order): "
            + ", ".join(label for label, _image in labelled_images)
            + ". Each label appears immediately before its image."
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


def _labelled_images(images) -> list:
    """``(opaque label, image)`` pairs in payload order; the label is a plain ordinal."""
    return [
        (f"{_IMAGE_LABEL_PREFIX}{index}", image)
        for index, image in enumerate(images or (), start=1)
    ]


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
    """
    clips = tuple(getattr(scene, "clips", ()) or ())
    requested = [_text(item) for item in (requested_ids or ())]
    images = _distinct_images(getattr(scene, "images", ()) or ())
    limit = max_request_images(len(clips))
    if len(images) > limit:
        raise PreflightError(
            "payload",
            f"The scene needs {len(images)} distinct images, but one request can carry at "
            f"most {limit} ({MAX_IMAGES_PER_GENERATION} per clip for {len(clips)} clips).",
        )
    labelled = _labelled_images(images)
    if _text(getattr(scene, "schema_id", "")) == FL2VA_SCHEMA_ID:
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


def _reject_incomplete_choice(choice) -> None:
    """Refuse an explicitly truncated or refused completion before content extraction.

    Only an explicit signal is refused: a ``finish_reason`` in
    ``TRUNCATING_FINISH_REASONS`` (compared lowercased and stripped) or a non-empty
    ``message.refusal`` / ``choice.refusal``.  An absent, ``null`` or unknown reason keeps
    today's parsing path, and no refusal ever echoes the provider body.
    """
    finish_reason = choice.get("finish_reason")
    if isinstance(finish_reason, str):
        normalized = finish_reason.strip().lower()
        if normalized in TRUNCATING_FINISH_REASONS:
            raise ValidationError(
                "response",
                f"The provider response is not complete: it reported the finish reason "
                f"{normalized}.",
            )
    message = choice.get("message")
    refusals = [choice.get("refusal")]
    if isinstance(message, Mapping):
        refusals.append(message.get("refusal"))
    if any(_is_refusal_field(value) for value in refusals):
        raise ValidationError(
            "response", "The provider response was refused instead of answering."
        )


def _response_content(payload) -> str:
    if not isinstance(payload, Mapping):
        raise ValidationError("response", "The provider response was not a JSON object.")
    choices = payload.get("choices")
    if not isinstance(choices, (list, tuple)) or not choices:
        raise ValidationError("response", "The provider response carried no choices.")
    choice = choices[0]
    if not isinstance(choice, Mapping):
        raise ValidationError("response", "The provider response choice was not an object.")
    # An explicitly truncated or refused completion is never presented as full text: the
    # decision is made before any content extraction, so a truncated-but-parseable body can
    # never be validated as a complete entries set.  Absence of the field is not truncation.
    _reject_incomplete_choice(choice)
    message = choice.get("message")
    if not isinstance(message, Mapping):
        raise ValidationError("response", "The provider response carried no message.")
    content = message.get("content")
    if isinstance(content, str):
        return content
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
            return "\n".join(blocks)
        raise ValidationError("response", "The provider response carried no text content.")
    raise ValidationError("response", "The provider response content was not text.")


def _first_json_object(text: str) -> str | None:
    """The first brace-balanced JSON object, scanning string-free of braces in strings."""
    position = 0
    while True:
        start = text.find("{", position)
        if start < 0:
            return None
        depth = 0
        in_string = False
        escaped = False
        for index in range(start, len(text)):
            character = text[index]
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
                    return text[start : index + 1]
        position = start + 1


def parse_response(body: bytes) -> tuple[ProposalEntry, ...]:
    """Parse one provider body into ordered entries; every failure is a bounded error.

    Accepts a fenced code block, a ``type == "text"`` content list and surrounding
    prose.  Messages never include any part of the raw body.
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
        payload = json.loads(text)
    except ValueError:
        raise ValidationError("response", "The provider response was not valid JSON.") from None
    content = _response_content(payload)
    object_text = _first_json_object(_FENCE_PATTERN.sub("", content))
    if object_text is None:
        raise ValidationError("response", "The provider response contained no JSON object.")
    try:
        answered = json.loads(object_text)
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
) -> tuple[ProposalEntry, ...]:
    """One bounded POST to the fixed destination, returning validated entries.

    ``transport`` and ``env`` are injection points for the brokered suite; the
    production call site passes neither.  The payload is built and bounded first, so a
    locally rejected scene never reads the credential; the credential is then read once,
    immediately before the single call.  There is no retry.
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
