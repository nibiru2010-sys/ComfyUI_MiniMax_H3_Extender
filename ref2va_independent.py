"""Independent Ref2VA execution/cache support.

This module intentionally keeps the non-causal Ref2VA path separate from the
existing Ref2VA + Motion Context implementation.  It reuses the proven FL2VA
random-access cache primitives (stable clip ids, per-plan decoded sidecars,
stream-copy final assembly) without any First/Last/Previous conditioning.

The important invariant is simple: changing, inserting, deleting or rerunning
one clip never invalidates any other clip merely because of timeline position.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

SEQUENCE_MODE = "ref2va_independent"
INTERRUPT_MODE = "ref2va"
BUILD = "ref2va-independent-v3.0.0"


def cache_owner_id(owner_id) -> str:
    from .motion_context_disk import _safe_name
    return f"extender_{_safe_name(owner_id)}_ref2va_independent"


def sync_manifest(owner_id, fps: float, clip_ids):
    """Reorder/drop cached clips by stable id without touching latent blobs."""
    from . import motion_context_disk as d
    from . import fl2va_engine as f

    data_path, manifest_path, manifest = d._manifest_for_first(cache_owner_id(owner_id), fps)
    manifest = dict(manifest)
    manifest["sequence_mode"] = SEQUENCE_MODE
    wanted = [str(x) for x in (clip_ids or [])]
    manifest["editor_clip_order"] = list(wanted)

    # Reuse FL2VA's per-plan decoded sidecar layout. The physical latent owner is
    # different, so the two modes can never collide despite sharing the helper.
    f._cleanup_plan_video_cache(data_path, wanted)
    by_id = {
        str(desc.get("clip_id")): dict(desc)
        for desc in manifest.get("segments", [])
        if str(desc.get("clip_id") or "")
    }
    ordered = []
    for idx, clip_id in enumerate(wanted):
        desc = by_id.get(clip_id)
        if desc is None:
            continue
        desc["index"] = int(idx)
        desc["trim_frames"] = 0
        desc.pop("first_source", None)
        desc.pop("previous_clip_id", None)
        desc.pop("previous_frame_signature", None)
        ordered.append(desc)

    if ordered != list(manifest.get("segments", [])):
        manifest = f._invalidate_derived_preview(data_path, manifest)
    manifest["segments"] = ordered
    manifest["final_frame_count"] = d._final_frame_count(ordered)
    raw_audio_offsets = manifest.get("independent_audio_offsets")
    if isinstance(raw_audio_offsets, dict):
        wanted_set = set(wanted)
        manifest["independent_audio_offsets"] = {
            str(k): v for k, v in raw_audio_offsets.items() if str(k) in wanted_set
        }
    manifest["build"] = BUILD
    manifest["updated_at"] = time.time()
    d._write_json_atomic(manifest_path, manifest)
    return data_path, manifest_path, manifest



def compact_cache(owner_id, *, force=False):
    """Compact stale independent Ref2VA latent/PCM blobs by stable clip id.

    This is the same proven append-only maintenance strategy as FL2VA, but it
    operates on the physically separate independent Ref2VA cache owner.
    """
    from . import motion_context_disk as d
    from . import fl2va_engine as f

    data_path, manifest_path = d._chain_paths(cache_owner_id(owner_id))
    if not data_path.exists() or not manifest_path.exists():
        return None, {"compacted": False, "reclaimed_bytes": 0}
    manifest = d._load_manifest_from_paths(data_path, manifest_path)
    if manifest is None:
        return None, {"compacted": False, "reclaimed_bytes": 0}
    segments = [dict(x) for x in manifest.get("segments", [])]

    latent_live = int(d._DATA_START) + sum(
        int(desc.get("video", {}).get("nbytes", 0) or 0)
        + int(desc.get("audio", {}).get("nbytes", 0) or 0)
        for desc in segments
    )
    latent_physical = int(data_path.stat().st_size)
    compact_latent = f._should_compact(
        latent_physical, latent_live, force=bool(force),
        dead_limit=f._COMPACT_LATENT_DEAD_BYTES,
        ratio_min_dead=f._COMPACT_LATENT_RATIO_MIN_DEAD,
    )

    audio_path = d._decoded_audio_cache_path(data_path)
    audio_specs = []
    for desc in segments:
        meta = desc.get("decoded_audio")
        spec = meta.get("waveform") if isinstance(meta, dict) and meta.get("storage") == "audio_cache" else None
        if isinstance(spec, dict):
            audio_specs.append(spec)
    audio_live = int(d._AUDIO_CACHE_START) + sum(int(spec.get("nbytes", 0) or 0) for spec in audio_specs)
    audio_physical = int(audio_path.stat().st_size) if audio_path.exists() else 0
    compact_audio = bool(audio_specs) and audio_path.exists() and f._should_compact(
        audio_physical, audio_live, force=bool(force),
        dead_limit=f._COMPACT_AUDIO_DEAD_BYTES,
        ratio_min_dead=f._COMPACT_AUDIO_RATIO_MIN_DEAD,
    )
    if not compact_latent and not compact_audio:
        return manifest, {"compacted": False, "reclaimed_bytes": 0}

    # Clips inherited from Motion ON may still carry PCM embedded in the latent
    # file (pre-audio-cache chains). Latent compaction keeps only the video and
    # audio latents, so move that PCM into the primary audio cache first.
    embedded_pcm = [
        i for i, desc in enumerate(segments)
        if isinstance(desc.get("decoded_audio"), dict)
        and desc["decoded_audio"].get("storage") != "audio_cache"
        and isinstance(desc["decoded_audio"].get("waveform"), dict)
    ] if compact_latent else []
    rewrite_audio = bool(compact_audio or embedded_pcm)

    token = os.urandom(6).hex()
    data_tmp = data_path.with_name(data_path.name + f".compact_{token}.tmp")
    audio_tmp = audio_path.with_name(audio_path.name + f".compact_{token}.tmp")
    manifest_tmp = manifest_path.with_name(manifest_path.name + f".compact_{token}.tmp")
    updated_segments = [dict(x) for x in segments]
    try:
        if compact_latent:
            with open(data_path, "rb", buffering=0) as src, open(data_tmp, "wb", buffering=0) as dst:
                if src.read(int(d._DATA_START)) != d._DATA_MAGIC:
                    raise ValueError("Independent Ref2VA cache compaction: invalid latent cache magic.")
                dst.write(d._DATA_MAGIC)
                for i, desc in enumerate(updated_segments):
                    item = dict(desc)
                    item["video"] = f._copy_cache_spec(src, dst, item["video"])
                    item["audio"] = f._copy_cache_spec(src, dst, item["audio"])
                    # A decoded MP4 blob inherited from Motion ON lives in the
                    # old byte layout and is not copied. Drop it with its
                    # latent_end marker rather than keep offsets into nothing.
                    item.pop("decoded_mp4_blob", None)
                    item.pop("latent_end", None)
                    item["segment_end"] = int(dst.tell())
                    updated_segments[i] = item
                dst.flush(); os.fsync(dst.fileno())

        if rewrite_audio:
            with open(audio_tmp, "wb", buffering=0) as dst:
                if compact_audio:
                    with open(audio_path, "rb", buffering=0) as src:
                        if src.read(int(d._AUDIO_CACHE_START)) != d._AUDIO_CACHE_MAGIC:
                            raise ValueError("Independent Ref2VA cache compaction: invalid decoded-audio cache magic.")
                        dst.write(d._AUDIO_CACHE_MAGIC)
                        for i, desc in enumerate(updated_segments):
                            item = dict(desc)
                            meta = item.get("decoded_audio")
                            if isinstance(meta, dict) and meta.get("storage") == "audio_cache" and isinstance(meta.get("waveform"), dict):
                                meta = dict(meta)
                                meta["waveform"] = f._copy_cache_spec(src, dst, meta["waveform"])
                                item["decoded_audio"] = meta
                                updated_segments[i] = item
                elif audio_path.exists():
                    # Only embedded PCM moves: keep the audio cache verbatim.
                    with open(audio_path, "rb", buffering=0) as src:
                        if src.read(int(d._AUDIO_CACHE_START)) != d._AUDIO_CACHE_MAGIC:
                            raise ValueError("Independent Ref2VA cache compaction: invalid decoded-audio cache magic.")
                        dst.write(d._AUDIO_CACHE_MAGIC)
                        shutil.copyfileobj(src, dst, 8 * 1024 * 1024)
                else:
                    dst.write(d._AUDIO_CACHE_MAGIC)
                if embedded_pcm:
                    with open(data_path, "rb", buffering=0) as src:
                        for i in embedded_pcm:
                            item = dict(updated_segments[i])
                            meta = dict(item["decoded_audio"])
                            try:
                                meta["waveform"] = f._copy_cache_spec(src, dst, meta["waveform"])
                            except (OSError, ValueError, TypeError):
                                # Unreadable derived PCM: decode it again from
                                # the latent instead of failing the compaction.
                                item.pop("decoded_audio", None)
                            else:
                                meta["storage"] = "audio_cache"
                                item["decoded_audio"] = meta
                            updated_segments[i] = item
                dst.flush(); os.fsync(dst.fileno())

        updated = dict(manifest)
        updated["segments"] = updated_segments
        updated["final_frame_count"] = d._final_frame_count(updated_segments)
        updated["updated_at"] = time.time()
        updated["last_compacted_at"] = time.time()
        reclaimed = (latent_physical - latent_live if compact_latent else 0) + (audio_physical - audio_live if compact_audio else 0)
        updated["last_compaction_reclaimed_bytes"] = max(0, int(reclaimed))
        manifest_tmp.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
        with open(manifest_tmp, "r+b") as fh:
            os.fsync(fh.fileno())

        replacements = []
        if compact_latent: replacements.append((data_path, data_tmp))
        if rewrite_audio: replacements.append((audio_path, audio_tmp))
        replacements.append((manifest_path, manifest_tmp))
        backups = []
        try:
            for target, _ in replacements:
                if target.exists():
                    backup = target.with_name(target.name + f".compact_backup_{token}")
                    os.replace(target, backup)
                    backups.append((target, backup))
            for target, temp in replacements:
                os.replace(temp, target)
        except Exception:
            for target, _ in replacements:
                try: target.unlink(missing_ok=True)
                except OSError: pass
            for target, backup in reversed(backups):
                if backup.exists(): os.replace(backup, target)
            raise
        else:
            for _, backup in backups:
                try: backup.unlink(missing_ok=True)
                except OSError: pass
        return updated, {"compacted": True, "reclaimed_bytes": max(0, int(reclaimed))}
    finally:
        for path in (data_tmp, audio_tmp, manifest_tmp):
            try: path.unlink(missing_ok=True)
            except OSError: pass

def cached_ids(manifest) -> set[str]:
    return {
        str(x.get("clip_id"))
        for x in (manifest or {}).get("segments", [])
        if str(x.get("clip_id") or "")
    }


def computed_ids(manifest) -> set[str]:
    return {
        str(x.get("clip_id"))
        for x in (manifest or {}).get("segments", [])
        if str(x.get("clip_id") or "")
        and bool(x.get("computed", False))
        and not bool(x.get("validated", False))
    }


def store_segment(
    owner_id,
    fps,
    clip_ids,
    clip_index,
    clip_id,
    samples,
    *,
    validated=False,
    run_mode="full_batch",
    computed=False,
    generation_seed=None,
    first_visible_offset=0,
    render_provenance: str | None = None,
):
    """Append latent bytes and replace/insert one logical clip by stable id.

    ``render_provenance`` records the digest ``clip_render_provenance`` produced
    for the inputs this clip was just sampled from, together with the
    ``enhanced`` marker. A ``None``/empty value writes nothing at all, so an Off
    pass and a render whose effective audio identity is unknown stay
    indistinguishable from a legacy checkpoint (no reusable provenance, no
    marker).
    """
    from . import motion_context_disk as d
    from . import fl2va_engine as f

    data_path, manifest_path, manifest = sync_manifest(owner_id, fps, clip_ids)
    segments = [dict(x) for x in manifest.get("segments", [])]
    clip_index = int(clip_index)
    clip_id = str(clip_id)

    # Rerender only this clip's derived video caches.
    f._invalidate_plan_video_cache(data_path, clip_id)

    desc, geom = d._append_segment(
        data_path,
        samples,
        index=clip_index,
        trim_frames=0,
        validated=bool(validated),
        manifest=manifest,
    )
    if generation_seed is not None:
        desc["generation_seed"] = int(generation_seed)
    desc["clip_id"] = clip_id
    desc["index"] = clip_index
    desc["trim_frames"] = 0
    if clip_index == 0 and int(first_visible_offset or 0) > 0:
        visible_offset = int(first_visible_offset)
        source_frames = int(desc.get("frames", 0) or 0)
        if visible_offset < 0 or visible_offset >= source_frames:
            raise ValueError(
                "MiniMax H3 Extender: invalid Clip 0 continuation visible offset "
                f"{visible_offset}/{source_frames}."
            )
        desc["source_frames"] = int(source_frames)
        desc["visible_offset"] = int(visible_offset)
        desc["frames"] = int(source_frames - visible_offset)
        desc["continued_from_source"] = True
    if bool(computed) and not bool(validated):
        desc["computed"] = True
    else:
        desc.pop("computed", None)

    if isinstance(render_provenance, str) and render_provenance:
        desc.update(provenance_fields(render_provenance))

    existing_pos = next(
        (i for i, x in enumerate(segments) if str(x.get("clip_id") or "") == clip_id),
        None,
    )
    if existing_pos is not None:
        segments[existing_pos] = desc
    else:
        segments.insert(max(0, min(clip_index, len(segments))), desc)

    order = {str(cid): i for i, cid in enumerate(clip_ids or [])}
    segments.sort(key=lambda x: order.get(str(x.get("clip_id") or ""), 10**9))
    for idx, item in enumerate(segments):
        item["index"] = idx
        item["trim_frames"] = 0

    manifest = f._invalidate_derived_preview(data_path, manifest)
    manifest["sequence_mode"] = SEQUENCE_MODE
    manifest["geometry"] = geom if manifest.get("geometry") is None else manifest["geometry"]
    manifest["segments"] = segments
    manifest["final_frame_count"] = d._final_frame_count(segments)
    manifest["build"] = BUILD
    manifest["updated_at"] = time.time()
    d._write_json_atomic(manifest_path, manifest)

    try:
        compacted_manifest, _compact_info = compact_cache(owner_id, force=False)
    except Exception as exc:
        print(f"[WARNING] Independent Ref2VA cache compaction skipped: {exc}")
        compacted_manifest = None
    if compacted_manifest is not None:
        manifest = compacted_manifest
        segments = [dict(x) for x in manifest.get("segments", [])]

    pos = next(i for i, x in enumerate(segments) if str(x.get("clip_id") or "") == clip_id)
    status = f"Ref2VA independent clip {clip_index + 1} {'validated' if validated else 'candidate'} cached"
    handle = d._make_handle(
        data_path,
        manifest_path,
        manifest,
        str(run_mode),
        stop=False,
        status=status,
        next_index=len(segments),
    )
    size = d._cache_size_mb(data_path, manifest_path)
    return handle, d._proxy_at(data_path, manifest, pos), manifest, status, size


def set_validation(owner_id, fps, clip_ids, validation_by_id, run_mode="full_batch"):
    from . import motion_context_disk as d

    data_path, manifest_path, manifest = sync_manifest(owner_id, fps, clip_ids)
    segments = [dict(x) for x in manifest.get("segments", [])]
    changed = False
    for desc in segments:
        clip_id = str(desc.get("clip_id") or "")
        value = bool(validation_by_id.get(clip_id, False))
        if bool(desc.get("validated", False)) != value:
            desc["validated"] = value
            changed = True
        if value and bool(desc.get("computed", False)):
            desc.pop("computed", None)
            changed = True
    if changed:
        manifest = dict(manifest)
        manifest["segments"] = segments
        manifest["updated_at"] = time.time()
        d._write_json_atomic(manifest_path, manifest)
    handle = d._make_handle(
        data_path,
        manifest_path,
        manifest,
        str(run_mode),
        stop=False,
        status="Ref2VA independent cache synchronized",
        next_index=len(segments),
    )
    return handle, manifest


def drop_cached_ids(owner_id, fps, clip_ids, drop_ids, preserve_preview=False):
    from . import motion_context_disk as d
    from . import fl2va_engine as f

    drop = {str(x) for x in (drop_ids or []) if str(x)}
    data_path, manifest_path, manifest = sync_manifest(owner_id, fps, clip_ids)
    if not drop:
        return data_path, manifest_path, manifest

    old_segments = [dict(x) for x in manifest.get("segments", [])]
    segments = [x for x in old_segments if str(x.get("clip_id") or "") not in drop]
    if len(segments) == len(old_segments):
        return data_path, manifest_path, manifest

    for clip_id in drop:
        f._invalidate_plan_video_cache(data_path, clip_id)
    if not bool(preserve_preview):
        manifest = f._invalidate_derived_preview(data_path, manifest)
    for idx, desc in enumerate(segments):
        desc["index"] = idx
        desc["trim_frames"] = 0
    manifest["segments"] = segments
    manifest["final_frame_count"] = d._final_frame_count(segments)
    manifest["updated_at"] = time.time()
    d._write_json_atomic(manifest_path, manifest)
    return data_path, manifest_path, manifest


def cache_full_batch_plan(
    owner_id,
    fps,
    clip_ids,
    clip_id,
    vae,
    *,
    audio_vae=None,
    export_profile=None,
    color_adjustment=None,
):
    """Secure one completed independent Ref2VA clip as preview/final caches."""
    from . import motion_context_disk as d
    from . import fl2va_engine as f

    data_path, manifest_path, manifest = sync_manifest(owner_id, fps, clip_ids)
    wanted_id = str(clip_id)
    desc = next(
        (dict(x) for x in manifest.get("segments", []) if str(x.get("clip_id") or "") == wanted_id),
        None,
    )
    if desc is None:
        raise ValueError(f"Ref2VA independent Full Batch cache: clip {wanted_id!r} is missing.")

    adjustment = d._normalize_color_adjustment(
        color_adjustment if color_adjustment is not None else desc.get("color_adjustment")
    )
    profile = d.normalize_full_batch_export_profile(export_profile) if export_profile is not None else None
    cache_desc = dict(desc)
    cache_desc["color_adjustment"] = adjustment

    ffmpeg = d._find_ffmpeg()
    video_path, decoded_now = f._ensure_plan_video_cache(
        data_path,
        cache_desc,
        vae,
        float(fps),
        ffmpeg,
        encode_crf=d.FULL_BATCH_H264_CACHE_CRF,
        encode_preset=d.FULL_BATCH_H264_CACHE_PRESET,
        final_export_profile=profile,
        final_color_adjustment=adjustment,
        final_handoff_enabled=False,
        require_continuity=False,
    )

    manifest = d._load_manifest_from_paths(data_path, manifest_path) or manifest
    tagged_segments = [dict(x) for x in manifest.get("segments", [])]
    for item in tagged_segments:
        if str(item.get("clip_id") or "") == wanted_id:
            item["decoded_video_profile"] = d.FULL_BATCH_H264_CACHE_PROFILE
            item["color_adjustment"] = adjustment
            break
    manifest = dict(manifest)
    manifest["segments"] = tagged_segments
    manifest["updated_at"] = time.time()
    d._write_json_atomic(manifest_path, manifest)

    final_cached = False
    if profile is not None:
        manifest = d._load_manifest_from_paths(data_path, manifest_path) or manifest
        current_desc = next(
            dict(x) for x in manifest.get("segments", [])
            if str(x.get("clip_id") or "") == wanted_id
        )
        visible_frames = int(current_desc.get("frames", 0))
        final_path = f._plan_final_video_cache_path(data_path, wanted_id, profile)
        if final_path.exists() and final_path.stat().st_size > 0:
            manifest = f._tag_fl2va_final_segment_cache(
                manifest_path, manifest, wanted_id, profile, adjustment, visible_frames
            )
            final_cached = True

    audio_cached = False
    if audio_vae is not None:
        manifest = d._load_manifest_from_paths(data_path, manifest_path) or manifest
        manifest, selected = f._ensure_plan_audio_cache(
            data_path,
            manifest_path,
            manifest,
            audio_vae,
            float(fps),
            selected_clip_ids=[wanted_id],
        )
        if selected:
            cached_audio = d._load_cached_decoded_audio(data_path, selected[0])
            audio_cached = cached_audio is not None
            if cached_audio is not None:
                del cached_audio

    return manifest, {
        "video_cached": bool(Path(video_path).exists() and Path(video_path).stat().st_size > 0),
        "video_decoded_now": bool(decoded_now),
        "final_cached": bool(final_cached),
        "audio_cached": bool(audio_cached),
    }


def cache_state(owner_id):
    from . import motion_context_disk as d

    data_path, manifest_path = d._chain_paths(cache_owner_id(owner_id))
    if not data_path.exists() or not manifest_path.exists():
        return None
    manifest = d._load_manifest_from_paths(data_path, manifest_path)
    if manifest is None:
        return None
    segments = [dict(x) for x in manifest.get("segments", [])]
    geometry = manifest.get("geometry") if isinstance(manifest.get("geometry"), dict) else {}
    return {
        "manifest": manifest,
        "cached_clip_ids": [str(x.get("clip_id")) for x in segments if str(x.get("clip_id") or "")],
        "validated_clip_ids": [
            str(x.get("clip_id")) for x in segments
            if str(x.get("clip_id") or "") and bool(x.get("validated", False))
        ],
        "cached_count": len(segments),
        "validated_count": sum(bool(x.get("validated", False)) for x in segments),
        "frame_count": int(manifest.get("final_frame_count", 0)),
        "resolved_width": int(geometry.get("video_w", 0) or 0) * 16,
        "resolved_height": int(geometry.get("video_h", 0) or 0) * 16,
    }


def export_final(**kwargs):
    """Use FL2VA's proven independent hard-cut decoder/assembler.

    Independent Ref2VA has no Previous links, so the FL2VA exporter naturally
    takes the simple full-plan path for every clip.  The cache owner is already
    separate; only user-facing mode labels are rewritten here.
    """
    from .fl2va_engine import export_fl2va_final

    # Independent Ref2VA never consumes a Previous/continuity handoff between
    # clips. Requiring FL2VA continuity sidecars here would force a useless
    # VideoVAE re-decode of every cached COMPUTED clip after Interrupt/Save/Load.
    kwargs["require_continuity"] = False
    result = export_fl2va_final(**kwargs)
    try:
        infos = result.get("ui", {}).get("h3_preview_info", [])
        for info in infos:
            if isinstance(info, dict):
                mode = str(info.get("mode") or "")
                if mode.startswith("fl2va_"):
                    info["mode"] = "ref2va_independent_" + mode[len("fl2va_"):]
    except Exception:
        pass
    return result



def _stable_standalone_audio_clip_plan(clips, ref_audios, manifest):
    """Return Ref2VA standalone-audio selection with offsets pinned by clip id.

    Independent Ref2VA allows insert/delete/rerun without changing neighbours.
    The normal Ref2VA audio planner advances long global audio through timeline
    position, which would silently move an old clip's source slice after an
    insertion.  Pin each selected slot's offset to the stable clip id the first
    time this independent timeline sees it. Existing pins are never shifted by
    reordering/insertion; newly introduced clips use the normal current-timeline
    offset as their initial value.

    The pinning rule itself lives in ``pin_audio_plan`` so an enabled-mode
    prepare pass can resolve the exact same plan without persisting it.
    """
    from . import extender as e

    raw_pins = manifest.get("independent_audio_offsets") if isinstance(manifest, dict) else None
    return pin_audio_plan(
        e._build_standalone_audio_clip_plan(clips, ref_audios), clips, raw_pins
    )


# --- Shared per-clip conditioning seam -------------------------------------
#
# The request builder and the render loop must agree on exactly which
# references, reference-video soundtracks and standalone-audio slots a clip
# conditions on, and on a versioned digest of that conditioning, so a computed
# checkpoint can only be reused for the inputs that produced it. Everything
# below is pure: it takes plain values (dicts/lists/decoded AUDIO mappings) and
# never writes, decodes, logs a user path or mutates its inputs.

PROVENANCE_VERSION = 2
ENHANCED_MARKER = "enhanced"
PROVENANCE_KEY = "render_provenance"
PROVENANCE_VERSION_KEY = "render_provenance_version"


def _canonical_json_bytes(value) -> bytes:
    """Serialize ``value`` as canonical (sorted-key, compact, UTF-8) JSON bytes."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


@dataclass(frozen=True)
class SlotAssignment:
    """Effective logical reference/audio slots for one clip after the overlay.

    Consumed by attribute (``assignment.audio_slots`` and friends), so the
    request builder, the media accounting and the render loop cannot disagree.
    """

    picture_slots: tuple = ()
    video_slots: tuple = ()
    audio_slots: tuple = ()
    local_audio_slots: tuple = ()
    soundtrack_slots: tuple = ()
    local_visual: bool = False
    video_fps_hints: tuple = ()


def resolve_clip_slot_assignment(
    *,
    refs,
    ref_videos,
    ref_video_audios,
    local_refs,
    standalone_audio_slots,
    clip_index,
    fps=None,
) -> SlotAssignment:
    """Resolve one clip's effective logical reference slots without decoding.

    Mirrors the render loop's overlay exactly: a clip-local picture/video at
    logical slot *n* replaces the shared value at that slot (it never becomes a
    second slot), a clip-local video forces that slot's FPS hint (reported in
    ``video_fps_hints`` when ``fps`` is supplied) and suppresses the paired
    shared soundtrack, and a clip-local AUDIO adds or replaces its slot with a
    pinned 0.0 offset.

    ``soundtrack_slots`` records the shared reference-video soundtracks that
    survive the overlay and therefore still feed conditioning through
    ``_prepare_shared_refs(ref_video_audios=...)``. ``clip_index`` is accepted
    so every call site passes the clip it resolves; this resolver emits no
    log lines (the override warnings stay in the render path).
    """
    local = local_refs if isinstance(local_refs, dict) else {}

    active_picture_slots = {
        slot for slot, value in enumerate(refs or [], start=1) if value is not None
    }
    active_video_slots = {
        slot for slot, value in enumerate(ref_videos or [], start=1) if value is not None
    }
    shared_soundtrack_slots = {
        slot
        for slot, value in enumerate(ref_video_audios or [], start=1)
        if value is not None
    }

    local_audio_slots = set()
    video_fps_hints = []
    local_visual = False

    for item in local.get("images") or []:
        active_picture_slots.add(int(item["slot"]))
        local_visual = True

    for item in local.get("videos") or []:
        slot = int(item["slot"])
        active_video_slots.add(slot)
        # A clip-local video replaces the shared soundtrack at its own slot; a
        # soundtrack that no active video carries never feeds conditioning.
        shared_soundtrack_slots.discard(slot)
        local_visual = True
        if fps is not None:
            video_fps_hints.append((slot, float(fps)))

    for item in local.get("audios") or []:
        local_audio_slots.add(int(item["slot"]))

    audio_slots = {int(slot) for slot in (standalone_audio_slots or [])} | local_audio_slots

    return SlotAssignment(
        picture_slots=tuple(sorted(active_picture_slots)),
        video_slots=tuple(sorted(active_video_slots)),
        audio_slots=tuple(sorted(audio_slots)),
        local_audio_slots=tuple(sorted(local_audio_slots)),
        soundtrack_slots=tuple(sorted(shared_soundtrack_slots & active_video_slots)),
        local_visual=bool(local_visual),
        video_fps_hints=tuple(sorted(video_fps_hints)),
    )


def clip_media_accounting(assignment) -> dict:
    """Common per-clip media accounting: pictures + videos + fixed audios.

    ``mixed`` is exactly ``_reference_count(clip_refs) +
    active_clip_video_count + selected_ref_audio_count`` for the same overlay:
    a clip-local reference replaces a slot instead of adding one.
    """
    pictures = len(assignment.picture_slots)
    videos = len(assignment.video_slots)
    audios = len(assignment.audio_slots)
    return {
        "pictures": pictures,
        "videos": videos,
        "audios": audios,
        "mixed": pictures + videos + audios,
    }


def assert_clip_media_limit(clip_index, accounting, max_items) -> None:
    """Raise the existing user-facing mixed-reference error for one clip.

    ``clip_index`` is zero-based, like the render loop's ``enumerate`` index,
    so the message keeps naming the user's 1-based clip number.
    """
    mixed = int(accounting.get("mixed", 0))
    if mixed > int(max_items):
        raise ValueError(
            f"MiniMax H3 Extender: Clip {int(clip_index) + 1} has {mixed} mixed references; "
            f"MiniMax H3 supports at most {int(max_items)}."
        )


def preflight_enabled_media(clips, assignments, max_items) -> None:
    """Assert the media limit for every non-Validated clip before any work.

    ``assignments`` holds one resolved ``SlotAssignment`` per clip in clip
    order; each is measured with the same ``clip_media_accounting`` the render
    loop uses. Validated clips hard-skip before the render loop's own check, so
    they are skipped here too. The first overflowing clip raises; nothing is
    sampled and nothing is written.
    """
    for index, clip in enumerate(clips or []):
        if bool((clip or {}).get("validated", False)):
            continue
        assert_clip_media_limit(
            index, clip_media_accounting(assignments[index]), max_items
        )


def pin_audio_plan(base_plan, clips, pins):
    """Pin standalone-audio offsets to stable clip ids (pure core of the plan).

    Existing per-clip pins win, missing slots take the base plan's
    current-timeline offset, and obsolete slot pins are trimmed. The third
    value reports whether persisting ``pins`` would change anything.
    """
    raw_pins = pins
    pins = {
        str(clip_id): {
            str(slot): float(offset)
            for slot, offset in (slot_map.items() if isinstance(slot_map, dict) else [])
            if str(slot).isdigit()
        }
        for clip_id, slot_map in (raw_pins if isinstance(raw_pins, dict) else {}).items()
        if str(clip_id)
    }

    wanted_ids = {str(cfg.get("id") or f"clip_{i + 1}") for i, cfg in enumerate(clips)}
    pins = {clip_id: slot_map for clip_id, slot_map in pins.items() if clip_id in wanted_ids}

    out = []
    changed = pins != (raw_pins if isinstance(raw_pins, dict) else {})
    for i, (selected, slots, base_offsets) in enumerate(base_plan):
        clip_id = str(clips[i].get("id") or f"clip_{i + 1}")
        slot_map = dict(pins.get(clip_id) or {})
        resolved = {}
        for slot in slots:
            key = str(int(slot))
            if key in slot_map:
                resolved[int(slot)] = float(slot_map[key])
            else:
                value = float(base_offsets.get(int(slot), 0.0))
                slot_map[key] = value
                resolved[int(slot)] = value
                changed = True
        # Keep only slots still relevant to this clip's prompt/connected refs.
        keep = {str(int(slot)) for slot in slots}
        trimmed = {k: v for k, v in slot_map.items() if k in keep}
        if trimmed != slot_map:
            changed = True
        if trimmed:
            pins[clip_id] = trimmed
        elif clip_id in pins:
            pins.pop(clip_id, None)
            changed = True
        out.append((selected, list(slots), resolved))
    return out, pins, changed


def readonly_audio_plan(base_plan, clips, manifest):
    """Resolve the pinned audio plan without persisting anything.

    Returns ``pin_audio_plan``'s exact three-tuple, so the third value still
    reports whether the renderer's persistence would change anything while
    nothing is written. The returned plan equals the plan the renderer computes
    on the next run, because the values it would pin are exactly the
    current-timeline offsets.
    """
    raw_pins = manifest.get("independent_audio_offsets") if isinstance(manifest, dict) else None
    return pin_audio_plan(base_plan, clips, raw_pins)


def effective_audio_identity(audio) -> str | None:
    """Content identity of one decoded AUDIO value, or ``None`` when unknown.

    Coerces the waveform to a contiguous CPU float32 array and hashes a
    versioned header (dtype, shape, sample rate) followed by the raw sample
    bytes. ``None`` (an *unknown* identity, never a substituted constant) is
    returned for a value that is not an AUDIO mapping, a missing waveform, or
    samples that cannot be produced.
    """
    get = getattr(audio, "get", None)
    if not callable(get):
        return None
    waveform = get("waveform")
    if waveform is None:
        return None
    try:
        sample_rate = int(get("sample_rate"))
    except (TypeError, ValueError):
        return None

    try:
        tensor = waveform
        to = getattr(tensor, "to", None)
        if callable(to):
            tensor = to("cpu")
        contiguous = getattr(tensor, "contiguous", None)
        if callable(contiguous):
            tensor = contiguous()
        numpy = getattr(tensor, "numpy", None)
        if not callable(numpy):
            return None
        array = numpy()
        astype = getattr(array, "astype", None)
        if callable(astype):
            array = astype("float32")
        shape = [int(dim) for dim in getattr(array, "shape", ())]
        dtype = str(getattr(array, "dtype", "float32"))
        tobytes = getattr(array, "tobytes", None)
        if not callable(tobytes):
            return None
        samples = bytes(tobytes())
    except Exception:
        return None

    header = _canonical_json_bytes(
        {
            "v": PROVENANCE_VERSION,
            "dtype": dtype,
            "shape": shape,
            "sample_rate": sample_rate,
        }
    )
    digest = hashlib.sha256()
    digest.update(header)
    digest.update(samples)
    return digest.hexdigest()


def shared_video_signature(video) -> str | None:
    """Structural + sampled-frame identity of one shared reference video.

    A shared reference video has no cheap full-content digest (H3 downsamples
    long references inside ``MAX_REF_VIDEO_FRAMES``), so this hashes the
    versioned shape/dtype/frame count plus the raw bytes of the first, middle
    and last frame. ``None`` means the frames could not be read, which makes the
    caller deny reuse instead of assuming equality.
    """
    try:
        shape = getattr(video, "shape", None)
        if shape is None:
            return None
        shape = [int(dim) for dim in shape]
        dtype = getattr(video, "dtype", None)
        if dtype is None:
            return None
        dtype = str(dtype)
        frames = shape[0] if shape else 0
    except Exception:
        return None
    if frames < 1:
        return None

    samples = []
    for index in (0, frames // 2, frames - 1):
        try:
            frame = video[index]
            numpy = getattr(frame, "numpy", None)
            if callable(numpy):
                frame = numpy()
            tobytes = getattr(frame, "tobytes", None)
            if not callable(tobytes):
                return None
            digest = hashlib.sha256(bytes(tobytes())).hexdigest()
        except Exception:
            return None
        samples.append([int(index), digest])

    return hashlib.sha256(
        _canonical_json_bytes(
            {
                "v": PROVENANCE_VERSION,
                "shape": shape,
                "dtype": dtype,
                "frames": frames,
                "samples": samples,
            }
        )
    ).hexdigest()


def clip_render_provenance(
    *,
    applied_prompt,
    frame_count,
    sampler_seed,
    assignment,
    picture_identities,
    video_identities,
    audio_offsets,
    audio_identities,
    soundtrack_identities,
) -> str | None:
    """Versioned digest of the conditioning identity this cache can compare for one clip.

    Covers the applied prompt, the effective frame count, the effective sampler
    seed, the picture/video content signatures, the surviving reference-video
    soundtracks and the fixed standalone-audio slots with their pinned offsets
    and content identities. ``None`` means at least one participating identity
    (or the seed) is unavailable, so the caller must deny reuse rather than
    compare an unknown with a constant.

    It is deliberately NOT a digest of everything the sampler reads: ``steps``,
    ``sampler_name``, ``scheduler``, ``denoise``, ``context_length`` /
    ``audio_context_length`` and ``ref_video_fps_1..3`` are absent from the
    payload below, so an edit to those settings alone reuses an already computed
    checkpoint.  Refine settings are guarded separately by their own refusal and
    the geometry by the expected cache size.  Widening the payload is a new
    provenance version, not a wording change.
    """
    try:
        pictures_by_slot = dict(picture_identities or {})
        videos_by_slot = dict(video_identities or {})
        soundtracks_by_slot = dict(soundtrack_identities or {})
        audios_by_slot = dict(audio_identities or {})
        offsets_by_slot = dict(audio_offsets or {})
    except (TypeError, ValueError):
        return None

    try:
        frames = int(frame_count)
    except (TypeError, ValueError):
        return None

    try:
        # The seed this execution will hand to the sampler. A seed that cannot
        # be an integer identity makes the whole digest unknown: a deliberately
        # fresh seed must never reuse the render of an older one.
        seed = int(sampler_seed)
    except (TypeError, ValueError):
        return None

    pictures = []
    for slot in assignment.picture_slots:
        identity = pictures_by_slot.get(slot)
        if not identity:
            return None
        pictures.append([int(slot), str(identity)])

    videos = []
    for slot in assignment.video_slots:
        identity = videos_by_slot.get(slot)
        if not identity:
            return None
        videos.append([int(slot), str(identity)])

    soundtracks = []
    for slot in assignment.soundtrack_slots:
        identity = soundtracks_by_slot.get(slot)
        if not identity:
            return None
        soundtracks.append([int(slot), str(identity)])

    audios = []
    for slot in assignment.audio_slots:
        identity = audios_by_slot.get(slot)
        if not identity:
            return None
        try:
            # A slot absent from the plan is a clip-local override, which the
            # renderer pins at offset 0.0.
            offset = float(offsets_by_slot.get(slot, 0.0))
        except (TypeError, ValueError):
            return None
        audios.append([int(slot), offset, str(identity)])

    return hashlib.sha256(
        _canonical_json_bytes(
            {
                "v": PROVENANCE_VERSION,
                "prompt": applied_prompt,
                "frames": frames,
                "seed": seed,
                "pictures": pictures,
                "videos": videos,
                "soundtracks": soundtracks,
                "audios": audios,
            }
        )
    ).hexdigest()


def provenance_matches(descriptor, current_provenance) -> bool:
    """True only for a complete current-version provenance record that matches."""
    if not isinstance(descriptor, dict):
        return False
    try:
        version = int(descriptor.get(PROVENANCE_VERSION_KEY, -1))
    except (TypeError, ValueError):
        return False
    if version != PROVENANCE_VERSION:
        return False
    recorded = descriptor.get(PROVENANCE_KEY)
    if not isinstance(recorded, str) or not recorded:
        return False
    if not isinstance(current_provenance, str) or not current_provenance:
        return False
    return recorded == current_provenance


def computed_reuse_decision(
    descriptor, *, current_provenance, enhancement_active, bulk_randomize=False
):
    """The single computed-checkpoint reuse gate.

    Returns ``(allowed, reason)`` with the closed reason vocabulary
    ``legacy-unmarked``, ``provenance-match``, ``provenance-mismatch``,
    ``provenance-missing`` and ``provenance-unknown``. It never consults the
    proposal identity, so a newly locked clip or a coverage expansion cannot
    invalidate a peer's checkpoint.

    ``current_provenance`` is computed with the seed this execution would apply,
    so a match is a seed comparison as much as a prompt/reference comparison. An
    explicit bulk-randomize request cannot be answered by a legacy checkpoint
    that records no provenance at all, while ``bulk_randomize=False`` keeps
    today's unconditional Off hard-reuse of such a checkpoint.
    """
    descriptor = descriptor if isinstance(descriptor, dict) else {}
    if not bool(descriptor.get(ENHANCED_MARKER, False)):
        if enhancement_active:
            # An enabled render cannot trust a checkpoint that records no
            # provenance for the prompt it was rendered from.
            return False, "provenance-missing"
        if bulk_randomize:
            # A deliberate fresh seed cannot be answered by a checkpoint that
            # records neither a seed nor a provenance for its render.
            return False, "legacy-unmarked"
        # Off keeps the existing hard-reuse of every legacy checkpoint.
        return True, "legacy-unmarked"

    if not isinstance(current_provenance, str) or not current_provenance:
        return False, "provenance-unknown"
    if provenance_matches(descriptor, current_provenance):
        return True, "provenance-match"

    try:
        version_ok = (
            int(descriptor.get(PROVENANCE_VERSION_KEY, -1)) == PROVENANCE_VERSION
        )
    except (TypeError, ValueError):
        version_ok = False
    recorded = descriptor.get(PROVENANCE_KEY)
    if not version_ok or not isinstance(recorded, str) or not recorded:
        return False, "provenance-missing"
    return False, "provenance-mismatch"


def provenance_fields(digest) -> dict:
    """Segment-descriptor fields recording one clip's render provenance."""
    return {
        ENHANCED_MARKER: True,
        PROVENANCE_VERSION_KEY: PROVENANCE_VERSION,
        PROVENANCE_KEY: digest,
    }


def _descriptor_content_id(descriptor) -> str | None:
    """Content id carried by one normalized reference/media descriptor."""
    if not isinstance(descriptor, dict):
        return None
    value = descriptor.get("id")
    return str(value) if value else None


def _cached_identity(cache, key, factory):
    """Memoize one content identity per run so a shared value is hashed once."""
    try:
        return cache[key]
    except KeyError:
        value = factory()
        cache[key] = value
        return value


def _local_ref_overrides(local_refs):
    """Map clip-local logical slots to their normalized payloads.

    Returned as ``(pictures, videos, audios)``; the payloads are exactly what
    ``_normalize_local_refs`` produced, so the overlay and the slot resolver
    cannot disagree about which clip-local value wins a slot.
    """
    local = local_refs if isinstance(local_refs, dict) else {}
    return (
        {int(item["slot"]): item["ref"] for item in local.get("images") or []},
        {int(item["slot"]): item["media"] for item in local.get("videos") or []},
        {int(item["slot"]): item["media"] for item in local.get("audios") or []},
    )


def run(
    extender_instance,
    *,
    owner,
    clips,
    active_prompt_pack_signature,
    prompt_pack_imported,
    external_prompt_pack,
    model,
    clip,
    vae,
    audio_vae,
    run_mode,
    width,
    height,
    ref_image_size,
    steps,
    sampler_name,
    scheduler,
    denoise,
    resolution_mode,
    megapixels,
    refs_json,
    ref_pack,
    export_profile,
    kwargs,
    context_length,
    audio_context_length,
    continue_existing_video=None,
    continue_video_resize=None,
    sigmas=None,
    refine_enabled=False,
    refine_scale=1.5,
    refine_steps=8,
    refine_denoise=0.30,
    applied_prompts: Mapping[str, str] | None = None,
    bulk_randomize_seeds: bool = False,
    enhancement_active: bool = False,
    resolved_refs: Sequence | None = None,
):
    """Execute Ref2VA with no Motion Context and random-access clip caches."""
    from . import extender as e
    from . import motion_context_disk as d

    sample_sigmas = e._resolve_sample_sigmas(sigmas, denoise)

    clip_ids = [str(cfg.get("id") or f"clip_{i + 1}") for i, cfg in enumerate(clips)]
    data_path, manifest_path, manifest = sync_manifest(owner, e.FPS, clip_ids)

    external_ref_pack = e._normalize_external_ref_pack(ref_pack)
    if resolved_refs is not None:
        # The caller already resolved the effective shared refs (and signalled a
        # Ref Pack import once), so re-parsing/re-syncing here would duplicate
        # that user-visible signal. Both names the sync would bind must exist
        # because the status text below reads them.
        refs = list(resolved_refs)
        ref_pack_imported_slots = []
        ref_pack_skipped_slots = []
    else:
        refs = e._parse_refs_json(refs_json)
        local_picture_slots = e._local_picture_slot_reservations(clips)
        refs, ref_pack_imported_slots, ref_pack_skipped_slots = e._sync_refs_from_ref_pack(
            refs, external_ref_pack, local_picture_slots
        )
    if (ref_pack_imported_slots or ref_pack_skipped_slots) and external_ref_pack is not None:
        e._send_extender_ref_pack_import(
            owner,
            e._refs_json(refs),
            ref_pack_imported_slots,
            int(external_ref_pack.get("count", 0) or 0),
            external_ref_pack.get("source") or "External reference pack",
            skipped_slots=ref_pack_skipped_slots,
        )

    refs_signature = e._refs_signature(refs)
    manifest, source_meta, source_resolution, target_resize_mode, source_working_changed = (
        e._prepare_continue_source_random_access(
            data_path,
            manifest_path,
            manifest,
            clips,
            continue_existing_video,
            continue_video_resize,
            sequence_mode=SEQUENCE_MODE,
            owner=owner,
        )
    )
    requested_resolution = (
        dict(source_resolution)
        if source_resolution is not None
        else e._resolve_generation_resolution(
            resolution_mode, megapixels, width, height, refs
        )
    )
    resolution = dict(requested_resolution)
    resolution["requested_width"] = int(requested_resolution["width"])
    resolution["requested_height"] = int(requested_resolution["height"])
    resolution["cache_reset"] = bool(source_working_changed)
    resolved_width = int(resolution["width"])
    resolved_height = int(resolution["height"])

    cache_resolution = e._resolution_from_manifest(manifest)
    previous_cache_resolution = None
    expected_cache_width, expected_cache_height = (
        e.target_dimensions(resolved_width, resolved_height, refine_scale)
        if refine_enabled else (resolved_width, resolved_height)
    )
    refine_payload = e._refine_settings_payload(
        refine_enabled, refine_scale, refine_steps, refine_denoise, sigmas
    )
    if manifest.get("segments"):
        geometry_changed = bool(
            cache_resolution is None
            or int(cache_resolution["width"]) != int(expected_cache_width)
            or int(cache_resolution["height"]) != int(expected_cache_height)
        )
        settings_changed = e._refine_settings_changed(manifest, refine_payload)
        if geometry_changed or settings_changed:
            previous_cache_resolution = dict(cache_resolution) if cache_resolution else None
            data_path, manifest_path, manifest = drop_cached_ids(
                owner, e.FPS, clip_ids, clip_ids
            )
            for cfg in clips:
                cfg["validated"] = False
            resolution["cache_reset"] = True

    if prompt_pack_imported and external_prompt_pack is not None:
        imported_json = e._state_json(
            clips,
            active_prompt_pack_signature,
            "ref2va",
            motion_context=False,
            continue_existing_video=continue_existing_video,
            continue_video_resize=(continue_video_resize if continue_existing_video is not None else None),
        )
        e._send_extender_prompt_pack_import(
            owner,
            imported_json,
            len(external_prompt_pack.get("prompts") or []),
            external_prompt_pack.get("source") or "External prompt pack",
        )

    data_path, manifest_path, manifest = sync_manifest(owner, e.FPS, clip_ids)
    manifest = dict(manifest)
    manifest["extender_refs_signature"] = refs_signature
    manifest["extender_ref_ids"] = [ref.get("id") if isinstance(ref, dict) else None for ref in refs]
    manifest["refine_mode"] = dict(refine_payload)
    manifest["base_resolution"] = {"width": resolved_width, "height": resolved_height}
    manifest["updated_at"] = time.time()
    d._write_json_atomic(manifest_path, manifest)

    manifest, active_export_profile = e._pin_full_batch_export_profile(
        manifest_path, manifest, run_mode, export_profile
    )
    d.clear_full_batch_interrupt(owner, INTERRUPT_MODE)
    manifest, _resume_checkpoint = e._begin_batch_checkpoint(manifest_path, manifest, run_mode)
    cached = cached_ids(manifest)

    legacy_ref_audio = kwargs.get("ref_audio")
    ref_audios = [kwargs.get(f"ref_audio_{index}") for index in range(1, e.MAX_STANDALONE_AUDIO_REFS + 1)]
    if all(audio is None for audio in ref_audios) and legacy_ref_audio is not None:
        ref_audios[0] = legacy_ref_audio
    ref_videos = [kwargs.get(f"ref_video_{index}") for index in range(1, e.MAX_VIDEO_REFS + 1)]
    ref_video_fps = [kwargs.get(f"ref_video_fps_{index}", float(e.FPS)) for index in range(1, e.MAX_VIDEO_REFS + 1)]
    ref_video_audios = [kwargs.get(f"ref_video_audio_{index}") for index in range(1, e.MAX_VIDEO_REFS + 1)]
    active_ref_video_count = sum(video is not None for video in ref_videos)
    active_ref_video_audio_count = sum(audio is not None for audio in ref_video_audios)
    active_ref_audio_count = sum(audio is not None for audio in ref_audios)
    standalone_audio_clip_plan, independent_audio_offsets, audio_offsets_changed = (
        _stable_standalone_audio_clip_plan(clips, ref_audios, manifest)
    )
    if audio_offsets_changed or manifest.get("independent_audio_offsets") != independent_audio_offsets:
        manifest = dict(manifest)
        manifest["independent_audio_offsets"] = independent_audio_offsets
        manifest["updated_at"] = time.time()
        d._write_json_atomic(manifest_path, manifest)
    standalone_audio_cache = {}
    local_media_decode_cache = {}
    # One memo per run: a shared AUDIO value or soundtrack is hashed once even
    # when several clips condition on it.
    provenance_identities = {}

    ref_items = None
    ref_blocks = None
    active_picture_slots = None
    active_video_slots = None
    prepared_ref_frame_count = None
    prepared_image_blocks = None
    prepared_video_blocks_by_frame_count = {}

    generated = []
    statuses = []
    rerendered = []
    interrupted = False
    interrupted_after = 0

    if str(run_mode) == "full_batch":
        e._LOG.info(
            "H3 Full Batch Ref2VA independent start: validated=%s cached_ids=%s",
            [bool(c.get("validated", False)) for c in clips],
            sorted(cached),
        )

    for i, cfg in enumerate(clips):
        if (
            str(run_mode) == "full_batch"
            and i > 0
            and d.full_batch_interrupt_requested(owner, INTERRUPT_MODE, consume=True)
        ):
            interrupted = True
            interrupted_after = i
            break

        clip_id = clip_ids[i]
        # One value: the seed this execution hands to the sampler is the same
        # value the provenance digest folds, so the checkpoint records exactly
        # what it was sampled with and only a real change can refuse reuse.
        applied_seed = cfg["seed"]
        # The card text stays authoritative for state export; only the
        # conditioning/refine calls use the applied prompt.
        card_prompt = cfg["prompt"]
        applied_prompt = (
            applied_prompts.get(clip_id, card_prompt) if applied_prompts else card_prompt
        )
        current_manifest = d._load_manifest_from_paths(data_path, manifest_path) or manifest
        current_desc = next(
            (dict(x) for x in current_manifest.get("segments", []) if str(x.get("clip_id") or "") == clip_id),
            None,
        )
        is_cached = current_desc is not None and clip_id in cached_ids(current_manifest)

        if bool(cfg.get("validated", False)):
            if not is_cached:
                raise RuntimeError(
                    f"MiniMax H3 Extender: Ref2VA independent clip {i + 1} is marked Validated "
                    "but its cache is missing. Refusing to rerender a validated clip. "
                    "Uncheck Validated explicitly if you want this clip rendered again."
                )
            e._LOG.info(
                "H3 validated hard-skip: Ref2VA independent clip %d exists on disk; sampler forbidden",
                i + 1,
            )
            continue

        # Everything below the Validated hard-skip is lazy on purpose: an Off
        # run with a legacy (unmarked) checkpoint must not resolve slots, decode
        # local media or hash any audio, because it takes the existing
        # full_batch COMPUTED hard-reuse untouched. An explicit bulk-randomize
        # request is the exception: it must be judged by provenance, so the pass
        # resolves the inputs and reaches the gate below.
        needs_provenance = (
            bool(enhancement_active)
            or ENHANCED_MARKER in (current_desc or {})
            or bool(bulk_randomize_seeds)
        )
        local_refs = None
        assignment = None
        current_provenance = None
        if needs_provenance:
            local_refs = e._normalize_local_refs(cfg.get("local_refs"))
            assignment = resolve_clip_slot_assignment(
                refs=refs,
                ref_videos=ref_videos,
                ref_video_audios=ref_video_audios,
                local_refs=local_refs,
                standalone_audio_slots=standalone_audio_clip_plan[i][1],
                clip_index=i,
            )
            local_pictures, local_videos, local_audios = _local_ref_overrides(local_refs)
            plan_audios = standalone_audio_clip_plan[i][0]
            audio_identities = {}
            for slot in assignment.audio_slots:
                if slot in assignment.local_audio_slots:
                    # A clip-local override is content-addressed by its own
                    # descriptor id; decode only when that id is unavailable.
                    media = local_audios.get(slot)
                    identity = _descriptor_content_id(media)
                    if identity is None and media is not None:
                        identity = _cached_identity(
                            provenance_identities,
                            ("local-audio", id(media)),
                            lambda media=media: effective_audio_identity(
                                e._load_local_audio_media(media, cache=local_media_decode_cache)
                            ),
                        )
                else:
                    value = plan_audios[slot - 1] if slot - 1 < len(plan_audios) else None
                    identity = _cached_identity(
                        provenance_identities,
                        ("audio", slot, id(value)),
                        lambda value=value: effective_audio_identity(value),
                    )
                audio_identities[slot] = identity
            soundtrack_identities = {}
            for slot in assignment.soundtrack_slots:
                value = ref_video_audios[slot - 1]
                soundtrack_identities[slot] = _cached_identity(
                    provenance_identities,
                    ("soundtrack", slot, id(value)),
                    lambda value=value: effective_audio_identity(value),
                )
            picture_identities = {}
            for slot in assignment.picture_slots:
                descriptor = local_pictures.get(slot)
                if descriptor is None:
                    descriptor = refs[slot - 1]
                picture_identities[slot] = _descriptor_content_id(descriptor)
            video_identities = {}
            for slot in assignment.video_slots:
                media = local_videos.get(slot)
                if media is not None:
                    video_identities[slot] = _descriptor_content_id(media)
                else:
                    value = ref_videos[slot - 1]
                    video_identities[slot] = _cached_identity(
                        provenance_identities,
                        ("video", slot, id(value)),
                        lambda value=value: shared_video_signature(value),
                    )
            # The conditioned audio is known before the reuse decision, not after
            # it (P-spec-12): the digest and the sampler consume the same values.
            current_provenance = clip_render_provenance(
                applied_prompt=applied_prompt,
                frame_count=e._duration_to_frames(cfg["duration"]),
                sampler_seed=applied_seed,
                assignment=assignment,
                picture_identities=picture_identities,
                video_identities=video_identities,
                soundtrack_identities=soundtrack_identities,
                audio_offsets=standalone_audio_clip_plan[i][2],
                audio_identities=audio_identities,
            )

        if (
            str(run_mode) == "full_batch"
            and is_cached
            and bool(current_desc.get("computed", False))
            and not bool(current_desc.get("validated", False))
        ):
            if needs_provenance:
                reuse_allowed, _reuse_reason = computed_reuse_decision(
                    current_desc,
                    current_provenance=current_provenance,
                    enhancement_active=bool(enhancement_active),
                    bulk_randomize=bool(bulk_randomize_seeds),
                )
            else:
                # Off + legacy unmarked and no bulk-seed request: today's
                # unconditional hard-reuse.
                reuse_allowed = True
            if reuse_allowed:
                e._LOG.info(
                    "H3 COMPUTED hard-reuse: Ref2VA independent clip %d exists on disk; sampler forbidden",
                    i + 1,
                )
                e._send_extender_progress(
                    owner, i, len(clips), "sampling",
                    f"Checking Ref2VA independent checkpoint {i + 1}/{len(clips)}",
                )
                manifest, _cache_info = cache_full_batch_plan(
                    owner,
                    float(e.FPS),
                    clip_ids,
                    clip_id,
                    vae,
                    audio_vae=audio_vae,
                    export_profile=active_export_profile,
                    color_adjustment=cfg.get("color_adjustment"),
                )
                statuses.append(f"Ref2VA independent clip {i + 1} resumed from checkpoint")
                e._cleanup_full_batch_aimdo_between_clips("Ref2VA Motion OFF", i)
                continue

            # Provenance could not vouch for this checkpoint: discard exactly
            # this clip through the existing independent-cache path and render
            # it from the effective inputs. Validated clips never reach here.
            enhanced_checkpoint = ENHANCED_MARKER in (current_desc or {})
            data_path, manifest_path, manifest = drop_cached_ids(
                owner, e.FPS, clip_ids, [clip_id]
            )
            current_manifest = d._load_manifest_from_paths(data_path, manifest_path) or manifest
            current_desc = next(
                (dict(x) for x in current_manifest.get("segments", []) if str(x.get("clip_id") or "") == clip_id),
                None,
            )
            if enhanced_checkpoint and not enhancement_active:
                note = f"Clip {i + 1}: enhanced checkpoint re-rendered from card text"
            else:
                note = (
                    f"Clip {i + 1}: checkpoint re-rendered from the current prompt and references"
                )
            statuses.append(note)
            rerendered.append(note)

        e._send_extender_progress(
            owner, i, len(clips), "preparing",
            f"Preparing Ref2VA independent clip {i + 1}/{len(clips)}",
        )
        cfg["validated"] = False
        frame_count = e._duration_to_frames(cfg["duration"])

        if local_refs is None:
            local_refs = e._normalize_local_refs(cfg.get("local_refs"))
        local_pictures, local_videos, local_audios = _local_ref_overrides(local_refs)
        if assignment is None:
            assignment = resolve_clip_slot_assignment(
                refs=refs,
                ref_videos=ref_videos,
                ref_video_audios=ref_video_audios,
                local_refs=local_refs,
                standalone_audio_slots=standalone_audio_clip_plan[i][1],
                clip_index=i,
            )
        clip_refs = list(refs)
        clip_ref_videos = list(ref_videos)
        clip_ref_video_fps = list(ref_video_fps)
        clip_ref_video_audios = list(ref_video_audios)

        for slot, descriptor in local_pictures.items():
            if clip_refs[slot - 1] is not None:
                e._LOG.warning(
                    "H3 Extender: Clip %d local Picture %d overrides a conflicting global Picture %d for this clip.",
                    i + 1, slot, slot,
                )
            clip_refs[slot - 1] = descriptor

        video_fps_hints = dict(assignment.video_fps_hints)
        for slot, media in local_videos.items():
            if clip_ref_videos[slot - 1] is not None:
                e._LOG.warning(
                    "H3 Extender: Clip %d local Video %d overrides a conflicting global Video %d for this clip.",
                    i + 1, slot, slot,
                )
            clip_ref_videos[slot - 1] = e._load_local_video_media(
                media, frame_count, cache=local_media_decode_cache
            )
            clip_ref_video_fps[slot - 1] = float(video_fps_hints.get(slot, float(e.FPS)))
            clip_ref_video_audios[slot - 1] = None

        selected_ref_audios, selected_audio_slots, selected_audio_offsets = standalone_audio_clip_plan[i]
        selected_ref_audios = list(selected_ref_audios)
        selected_audio_slots = list(selected_audio_slots)
        selected_audio_offsets = dict(selected_audio_offsets)
        for slot, media in local_audios.items():
            if ref_audios[slot - 1] is not None:
                e._LOG.warning(
                    "H3 Extender: Clip %d local Audio %d overrides a conflicting global Audio %d for this clip.",
                    i + 1, slot, slot,
                )
            selected_ref_audios[slot - 1] = e._load_local_audio_media(
                media, cache=local_media_decode_cache
            )
            if slot not in selected_audio_slots:
                selected_audio_slots.append(slot)
            selected_audio_offsets[slot] = 0.0
        selected_audio_slots = sorted(set(int(x) for x in selected_audio_slots))
        selected_ref_audio_count = len(selected_audio_slots)

        active_clip_video_count = sum(video is not None for video in clip_ref_videos)
        # The same accounting authority the enabled-mode preflight uses; the
        # message and per-clip position are unchanged.
        assert_clip_media_limit(i, clip_media_accounting(assignment), e.MAX_MIXED_REF_ITEMS)

        if assignment.local_visual:
            clip_base_items, clip_base_blocks, clip_picture_slots, clip_video_slots = e._prepare_shared_refs(
                vae,
                audio_vae,
                resolved_width,
                resolved_height,
                str(ref_image_size),
                clip_refs,
                ref_videos=clip_ref_videos,
                ref_video_fps=clip_ref_video_fps,
                ref_video_audios=clip_ref_video_audios,
                standalone_audio_count=0,
                frame_count=frame_count,
            )
        else:
            needs_ref_prepare = (
                ref_items is None
                or ref_blocks is None
                or active_picture_slots is None
                or active_video_slots is None
                or (active_ref_video_count and prepared_ref_frame_count != frame_count)
            )
            if needs_ref_prepare:
                cached_video_blocks = prepared_video_blocks_by_frame_count.get(int(frame_count))
                ref_items, ref_blocks, active_picture_slots, active_video_slots = e._prepare_shared_refs(
                    vae,
                    audio_vae,
                    resolved_width,
                    resolved_height,
                    str(ref_image_size),
                    refs,
                    ref_videos=ref_videos,
                    ref_video_fps=ref_video_fps,
                    ref_video_audios=ref_video_audios,
                    standalone_audio_count=0,
                    frame_count=frame_count,
                    cached_image_blocks=prepared_image_blocks,
                    cached_video_blocks=cached_video_blocks,
                )
                image_block_count = len(active_picture_slots or [])
                if prepared_image_blocks is None:
                    prepared_image_blocks = list((ref_blocks or [])[:image_block_count])
                if active_ref_video_count:
                    duration_key = int(frame_count)
                    prepared_video_blocks_by_frame_count.pop(duration_key, None)
                    prepared_video_blocks_by_frame_count[duration_key] = list((ref_blocks or [])[image_block_count:])
                    while len(prepared_video_blocks_by_frame_count) > 2:
                        oldest_key = next(iter(prepared_video_blocks_by_frame_count))
                        prepared_video_blocks_by_frame_count.pop(oldest_key, None)
                prepared_ref_frame_count = frame_count
            clip_base_items = ref_items or []
            clip_base_blocks = ref_blocks or []
            clip_picture_slots = active_picture_slots or []
            clip_video_slots = active_video_slots or []

        clip_ref_items = list(clip_base_items or [])
        clip_ref_blocks = list(clip_base_blocks or [])
        audio_native_offset = sum(
            1 for item in (clip_base_items or [])
            if isinstance(item, dict) and item.get("type") == "audio"
        )
        if selected_ref_audio_count:
            if (e._reference_count(clip_refs) + active_clip_video_count) < 1:
                raise ValueError(
                    "MiniMax H3 Extender: standalone reference audio requires at least one image or video reference."
                )
            audio_items, audio_blocks, selected_audio_slots = e._prepare_standalone_audio_refs(
                audio_vae,
                selected_ref_audios,
                selected_audio_offsets,
                frame_count / float(e.FPS),
                cache=standalone_audio_cache,
                full_audio_slots=assignment.local_audio_slots,
            )
            clip_ref_items.extend(audio_items)
            clip_ref_blocks.extend(audio_blocks)

        clip_model, clip_text_encoder = e._apply_per_clip_loras(
            extender_instance, model, clip, cfg.get("loras"), i
        )
        positive, latent = e._make_ref2va_conditioning(
            clip_text_encoder,
            vae,
            applied_prompt,
            resolved_width,
            resolved_height,
            frame_count,
            clip_ref_items,
            clip_ref_blocks,
            clip_picture_slots,
            clip_video_slots,
            active_audio_slots=selected_audio_slots,
            audio_native_offset=audio_native_offset,
        )

        first_visible_offset = 0
        if i == 0 and source_meta is not None:
            e._send_extender_progress(
                owner, i, len(clips), "preparing", "Encoding Clip 0 head guide",
            )
            source_context, source_guide_latent = e._build_continue_context_latent(
                vae,
                audio_vae,
                data_path,
                source_meta,
                int(context_length),
                int(audio_context_length),
            )
            base_positive = positive
            motion = e.MiniMaxH3MotionContextRAM()
            motion_positive, source_trim, _, audio_tokens, _ = motion.apply(
                positive,
                latent,
                source_context,
                str(context_length),
                int(audio_context_length),
            )
            positive = e._continue_head_guide_conditioning(
                base_positive,
                motion_positive,
                source_guide_latent,
            )
            first_visible_offset = int(source_trim)
            e._LOG.info(
                "MiniMax H3 Extender: Clip 0 -> Clip 1 (Motion OFF) uses one %d-frame "
                "head guide at frame 0; preserved %d audio latent steps; trim=%d",
                int(source_trim), int(audio_tokens), int(source_trim),
            )
            del source_context, source_guide_latent, motion_positive, base_positive, motion

        e._send_extender_progress(
            owner, i, len(clips), "sampling",
            f"Rendering Ref2VA independent clip {i + 1}/{len(clips)}",
        )
        sampled = e._sample_h3(
            clip_model,
            positive,
            latent,
            applied_seed,
            str(sampler_name),
            str(scheduler),
            int(steps),
            float(denoise),
            sigmas=sample_sigmas,
        )
        if refine_enabled:
            first_pass = sampled
            sampled, _refine_trim, _refine_w, _refine_h = e._refine_ref2va_sample(
                owner=owner, clip_index=i, clip_count=len(clips), sampled=first_pass,
                clip_model=clip_model, clip_text_encoder=clip_text_encoder, vae=vae,
                prompt=applied_prompt, frame_count=frame_count,
                clip_ref_items=clip_ref_items, clip_ref_blocks=clip_ref_blocks,
                clip_picture_slots=clip_picture_slots, clip_video_slots=clip_video_slots,
                selected_audio_slots=selected_audio_slots, audio_native_offset=audio_native_offset,
                seed=applied_seed, sampler_name=str(sampler_name), scheduler=str(scheduler),
                refine_scale=refine_scale, refine_steps=refine_steps, refine_denoise=refine_denoise,
                external_sigmas=sigmas, motion=None, previous_refined_proxy=None,
            )
            del first_pass

        _handle, _proxy, manifest, cache_status, _cache_mb = store_segment(
            owner,
            float(e.FPS),
            clip_ids,
            i,
            clip_id,
            sampled,
            validated=False,
            run_mode=str(run_mode),
            computed=(str(run_mode) == "full_batch"),
            # ``applied_seed`` is this clip's one seed value (read from the card
            # once above and never re-seeded inside the loop), so the recorded
            # seed is exactly the value the sampler received.
            generation_seed=cfg["seed"],
            first_visible_offset=int(first_visible_offset),
            render_provenance=(current_provenance if enhancement_active else None),
        )
        statuses.append(cache_status)
        generated.append(i)
        cached.add(clip_id)

        del sampled, positive, latent, clip_model, clip_text_encoder

        if str(run_mode) == "full_batch":
            e._send_extender_progress(
                owner, i, len(clips), "sampling",
                f"Caching Ref2VA independent clip {i + 1}/{len(clips)}",
            )
            manifest, _cache_info = cache_full_batch_plan(
                owner,
                float(e.FPS),
                clip_ids,
                clip_id,
                vae,
                audio_vae=audio_vae,
                export_profile=active_export_profile,
                color_adjustment=cfg.get("color_adjustment"),
            )
            e._cleanup_full_batch_aimdo_between_clips("Ref2VA Motion OFF", i)

        e._send_extender_progress(
            owner, i, len(clips), "complete",
            f"Ref2VA independent clip {i + 1}/{len(clips)} complete",
        )

        if (
            str(run_mode) == "full_batch"
            and d.full_batch_interrupt_requested(owner, INTERRUPT_MODE, consume=True)
        ):
            interrupted = True
            interrupted_after = i + 1
            break

        if str(run_mode) == "clip_by_clip":
            break

    validation_by_id = {
        clip_ids[i]: bool(cfg.get("validated", False))
        for i, cfg in enumerate(clips)
    }
    previous_handle, final_manifest = set_validation(
        owner, e.FPS, clip_ids, validation_by_id, run_mode=str(run_mode)
    )
    previous_handle = dict(previous_handle)
    previous_handle["project_total_clips"] = int(len(clips))

    if str(run_mode) == "full_batch":
        if interrupted:
            final_manifest = e._interrupt_batch_checkpoint(
                manifest_path, final_manifest, interrupted_after, len(clips)
            )
            previous_handle = dict(previous_handle)
            previous_handle["interrupted"] = True
            previous_handle["snapshot_count"] = int(interrupted_after)
            previous_handle["project_total_clips"] = int(len(clips))
            previous_handle["status"] = f"interrupted after clip {int(interrupted_after)}"
        else:
            final_manifest = e._finish_batch_checkpoint(manifest_path, final_manifest)

    # Per-clip color metadata follows stable clip ids.
    color_segments = [dict(x) for x in final_manifest.get("segments", [])]
    clip_by_id = {clip_ids[i]: clips[i] for i in range(len(clips))}
    color_changed = False
    for idx, desc in enumerate(color_segments):
        cfg = clip_by_id.get(str(desc.get("clip_id") or ""))
        if cfg is None:
            continue
        wanted = e._normalize_color_adjustment(cfg.get("color_adjustment"))
        if desc.get("color_adjustment") != wanted:
            desc["color_adjustment"] = wanted
            desc["final_video_dirty"] = True
            color_segments[idx] = desc
            color_changed = True
    if color_changed:
        final_manifest = dict(final_manifest)
        final_manifest["segments"] = color_segments
        final_manifest["updated_at"] = time.time()
        d._write_json_atomic(manifest_path, final_manifest)

    cached_now = cached_ids(final_manifest)
    validated_ids = {
        str(x.get("clip_id"))
        for x in final_manifest.get("segments", [])
        if bool(x.get("validated", False)) and str(x.get("clip_id") or "")
    }
    computed_now = computed_ids(final_manifest)
    cached_count = len(cached_now)
    validated_count = len(validated_ids)
    normalized_json = e._state_json(
        clips,
        active_prompt_pack_signature,
        "ref2va",
        motion_context=False,
        continue_existing_video=continue_existing_video,
        continue_video_resize=(continue_video_resize if continue_existing_video is not None else None),
    )

    if resolution.get("mode") == "source_video":
        resize_label = str(resolution.get("source_resize_mode") or target_resize_mode or "original")
        resolution_text = f"{resolved_width}x{resolved_height} from Clip 0 ({resize_label} resize)"
    elif resolution.get("mode") == "auto_from_ref" and resolution.get("guide_ref") is not None:
        resolution_text = (
            f"{resolved_width}x{resolved_height} from ref_{int(resolution['guide_ref'])} "
            f"@ {float(resolution['megapixels']):.2f}MP"
        )
    elif resolution.get("fallback"):
        resolution_text = f"{resolved_width}x{resolved_height} manual fallback (no image ref)"
    else:
        resolution_text = f"{resolved_width}x{resolved_height} manual"
    if resolution.get("cache_reset") and previous_cache_resolution:
        resolution_text += (
            f" | resolution changed from {int(previous_cache_resolution['width'])}x"
            f"{int(previous_cache_resolution['height'])}: independent cache restarted"
        )

    prompt_pack_text = ""
    if external_prompt_pack is not None:
        prompt_pack_text = (
            f" | prompt pack {len(external_prompt_pack.get('prompts') or [])}"
            + (" imported" if prompt_pack_imported else " linked")
        )
    ref_pack_text = ""
    if external_ref_pack is not None:
        connected_ref_count = int(external_ref_pack.get("count", 0) or 0)
        details = []
        if ref_pack_imported_slots:
            details.append("imported Ref " + ",".join(str(x) for x in ref_pack_imported_slots))
        if ref_pack_skipped_slots:
            details.append("ignored local-reserved Ref " + ",".join(str(x) for x in ref_pack_skipped_slots))
        ref_pack_text = f" | ref pack {connected_ref_count} linked"
        if details:
            ref_pack_text += ", " + "; ".join(details)

    status = (
        f"Ref2VA independent {str(run_mode)} | {resolution_text} | refs {e._reference_count(refs)} | "
        f"video refs {active_ref_video_count} | video audios {active_ref_video_audio_count} | "
        f"audio refs {active_ref_audio_count} | cached {cached_count}/{len(clips)} | "
        f"validated {validated_count}{prompt_pack_text}{ref_pack_text} | "
        + ("generated " + ",".join(str(i + 1) for i in generated) if generated else "disk only")
    )
    if interrupted:
        status += f" | INTERRUPTED after clip {int(interrupted_after)} | checkpoint saved"
    if rerendered:
        status += " | " + " | ".join(rerendered)

    cache_mb = d._cache_size_mb(data_path, manifest_path)
    final_cache_resolution = e._resolution_from_manifest(final_manifest)
    e._send_extender_progress(owner, -1, len(clips), "idle", status)

    ui_state = {
        "generation_mode": "ref2va",
        "motion_context": False,
        "clips_json": normalized_json,
        "clip_count": len(clips),
        "cached_count": cached_count,
        "validated_count": validated_count,
        "cached_clip_ids": sorted(cached_now),
        "validated_clip_ids": sorted(validated_ids),
        "computed_clip_ids": sorted(computed_now),
        "computed_indices": [],
        "checkpoint_active": bool(interrupted),
        "checkpoint_interrupted": bool(interrupted),
        "checkpoint_snapshot_count": int(interrupted_after if interrupted else 0),
        "generated": [i + 1 for i in generated],
        "status": status,
        "resolved_width": resolved_width,
        "resolved_height": resolved_height,
        "resolution_mode": str(resolution.get("mode") or "manual"),
        "resolution_guide": (
            "clip_0"
            if resolution.get("mode") == "source_video"
            else (f"ref_{int(resolution['guide_ref'])}" if resolution.get("guide_ref") is not None else "")
        ),
        "resolution_guide_width": int(resolution.get("guide_src_width", 0) or 0),
        "resolution_guide_height": int(resolution.get("guide_src_height", 0) or 0),
        "resolution_fallback": bool(resolution.get("fallback", False)),
        "megapixels": float(resolution.get("megapixels", megapixels)),
        "cache_width": int(final_cache_resolution["width"]) if final_cache_resolution else 0,
        "cache_height": int(final_cache_resolution["height"]) if final_cache_resolution else 0,
        "resolution_mismatch": False,
        "resolution_cache_locked": False,
        "resolution_cache_reset": bool(resolution.get("cache_reset", False)),
        "continue_existing_video": dict(continue_existing_video) if continue_existing_video is not None else None,
        "source_video_normalized": dict(source_meta) if source_meta is not None else None,
        "continue_video_resize": dict(continue_video_resize) if continue_existing_video is not None else None,
        "reference_cache_reset": False,
        "reference_count": int(e._reference_count(refs)),
        "reference_video_count": int(active_ref_video_count),
        "reference_video_audio_count": int(active_ref_video_audio_count),
        "reference_audio_count": int(active_ref_audio_count),
        "prompt_pack_connected": external_prompt_pack is not None,
        "prompt_pack_imported": bool(prompt_pack_imported),
        "prompt_pack_count": int(len(external_prompt_pack.get("prompts") or [])) if external_prompt_pack is not None else 0,
        "prompt_pack_signature": str(active_prompt_pack_signature or ""),
        "per_clip_lora_count": int(sum(len(cfg.get("loras") or []) for cfg in clips)),
        "build": e.BUILD,
    }
    return {
        "ui": {"h3_extender_state": [ui_state]},
        "result": (
            previous_handle,
            int(len(clips)),
            int(validated_count),
            status,
            float(cache_mb),
            e.BUILD,
        ),
    }
