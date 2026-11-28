"""Prompt-enhancement contract for the MiniMax H3 Extender.

This module is the single authoritative, import-clean contract for prompt
enhancement: the mode vocabulary and typed errors, the scene/request and proposal
data model, the immutable base fingerprint, the persisted per-component digest
record, the coverage set and proposal identity, the coverage-expansion merge, the
approval comparison with sanitized change categories, and the bounded, atomically
written, owner-scoped proposal record store.

Module-level imports are the Python standard library only.  No ``extender``,
``comfy`` or ``torch`` access happens here, at import time or later: the brokered
test suite imports this module with the repository root on ``sys.path`` and no
ComfyUI host available.  There are no import side effects - no directory creation,
no environment read, no file I/O.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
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
class RequestClip:
    """One clip as the provider request sees it: no paths, no media bytes."""

    clip_id: str
    label: str
    duration_seconds: float
    picture_slots: tuple[int, ...]
    video_slots: tuple[int, ...]
    audio_slots: tuple[int, ...]


@dataclass(frozen=True)
class RequestImage:
    """One deduplicated image payload; ``asset_id`` is a content identity."""

    asset_id: str
    display_name: str
    mime: str
    data: bytes


@dataclass(frozen=True)
class SceneRequest:
    """The resolved scene: one brief, one system prompt, one model string."""

    system_prompt: str
    brief: str
    model: str
    clips: tuple[RequestClip, ...]
    images: tuple[RequestImage, ...]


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
def clip_fingerprint_inputs(
    clip: Mapping,
    *,
    picture_keys: Sequence[str | None],
    video_keys: Sequence[str | None],
    audio_slots: Sequence[int],
) -> dict:
    """The per-clip part of the base fingerprint.

    Only proposal-affecting inputs participate: stable id, display name, effective
    duration, the ordered actionable picture/video slot assignments with their
    content identities, and the fixed selected standalone-audio slot list.  The card
    prompt text, lock state, seeds and transient render fields are excluded by
    construction.
    """
    data = clip if isinstance(clip, Mapping) else {}
    return {
        "id": str(data.get("id") or ""),
        "name": str(data.get("name", "")),
        "duration": _effective_duration(data),
        "pictures": _slot_pairs(picture_keys),
        "videos": _slot_pairs(video_keys),
        "audio_slots": _audio_selection(audio_slots),
    }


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


# --------------------------------------------------------------------------------------
# approval comparison
# --------------------------------------------------------------------------------------
def approval_matches(proposal, approval) -> bool:
    """Constant-form comparison of the opaque proposal identity."""
    if proposal is None:
        return False
    expected = getattr(proposal, "identity", "")
    if not isinstance(expected, str) or not expected:
        return False
    if not isinstance(approval, str) or not approval:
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
    a wrong shape (including a missing or malformed ``components`` mapping or a value
    that is not a 64-hex digest for one of ``COMPONENT_KEYS``) and an oversized record
    all return ``None``.  This never raises into the node.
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
