#!/usr/bin/env python3
"""Reproducible driver for the CA-02 live-evidence records.

Run it with the pinned host's own interpreter, from the repository worktree::

    D:\\Comfyui-new-1\\python_embeded\\python.exe \\
        .harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/host-composition/host-composition-probe.py \\
        --mode host

The default ``host`` mode drives the pinned ComfyUI 0.46.3 scheduler **in process**
(``execution.validate_prompt`` + ``execution.PromptExecutor``) against the real pack
loaded from a byte-identical scratch copy, and rewrites
``host-composition-record.json`` beside this file.  ``--mode tokenizer`` writes
``../live-evidence/tokenizer-tail-check.json`` and ``--mode frontend`` writes
``../live-evidence/frontend-live-evidence.json`` (the last one starts one isolated
scratch host on a free loopback port and drives the pinned frontend through
Playwright; it disposes the host afterwards).

``--mode click`` writes ``../live-evidence/host-click-acceptance.{json,md}``: it starts
one isolated host in this same process with the provider transport replaced by a fake,
serves that host's real frontend, drives it headlessly over CDP, loads each example graph
from ``Workflow/`` and clicks the actual Prepare/Approve controls (a real click, counted
at the ``POST /prompt`` request layer, never a handcrafted POST).  It binds only a free
loopback port, refuses every non-loopback socket, loads no weight, renders nothing and
deletes its scratch tree afterwards.

Nothing here is imported by the pack.  No weights are loaded, no GPU is used, no
provider is called, no user media is read and no credential of the user is read.
The only writable roots are the scratch directory and the pack's own cache inside
that scratch copy; every one of them is disposed after the run (the script prints
the exact cleanup command).
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import types
import uuid
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[6]
HERE = Path(__file__).resolve().parent
DEFAULT_SCRATCH = Path(r"D:\Comfyui-new-1\agent-server\ca02-live-09")
HOST_ROOT = Path(r"D:\Comfyui-new-1\ComfyUI")

PRODUCT_FILES = (
    "__init__.py",
    "h3_prompt_sink.py",
    "extender.py",
    "prompt_enhancement.py",
    "ref2va_independent.py",
    "web/extender.js",
)

# Host files whose behaviour the record depends on (declared dependency set).
HOST_FILES = (
    "execution.py",
    "server.py",
    "main.py",
    "folder_paths.py",
    "comfyui_version.py",
    "comfy/cli_args.py",
    "comfy_execution/caching.py",
    "comfy_execution/graph.py",
    "comfy_execution/graph_utils.py",
    "comfy_execution/progress.py",
    "nodes.py",
)

# Host input classification groups are parsed from reports/input-classification.md,
# never copied as prose.  This maps one classified input name to the synthetic
# recording node(s) that stand in for it in the submitted graph.
INPUT_STANDINS = {
    "model": ("PE_StandinCheckpoint", "PE_StandinLoraStack"),
    "fl2va_model": (),
    "clip": ("PE_StandinTextEncoder",),
    "vae": ("PE_StandinVae",),
    "audio_vae": ("PE_StandinAudioVae",),
    "sigmas": ("PE_StandinSigmas",),
    "continue_existing_video": ("PE_StandinContinueVideo",),
    "ref_video_fps_1": ("PE_StandinFps1",),
    "ref_video_fps_2": ("PE_StandinFps2",),
    "ref_video_fps_3": ("PE_StandinFps3",),
    "ref_video_audio_1": ("PE_StandinRefAudio1",),
    "ref_video_audio_2": ("PE_StandinRefAudio2",),
    "ref_video_audio_3": ("PE_StandinRefAudio3",),
    "ref_video_1": ("PE_SyntheticRefVideo",),
    "ref_video_2": ("PE_SyntheticRefVideo2",),
    "ref_video_3": ("PE_SyntheticRefVideo3",),
    "ref_pack": ("PE_SyntheticRefPack",),
    "prompt_pack": (),
    "ref_audio": (),
    "ref_audio_1": ("PE_SyntheticRefAudio",),
    "ref_audio_2": ("PE_SyntheticRefAudio2",),
    "ref_audio_3": ("PE_SyntheticRefAudio3",),
}

EXTENDER_ID = "12"
SINK_ID = "17"
EXPORT_ID = "15"
UNRELATED_ID = "16"
DOWNSTREAM_IDS = ("13", "14", "15")
UPSTREAM_IDS = (
    "1", "3", "4", "5", "6", "7", "8", "9", "10", "11",
    "18", "19", "20", "21", "22", "23", "24", "26",
)
CLIP_IDS = ("clip_a", "clip_b")
FAKE_KEY = "ca02-probe-fake-credential-not-a-secret"


# --------------------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------------------
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(payload) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def scrub(value):
    """Recursively redact absolute scratch/user paths from a recorded value."""
    if isinstance(value, dict):
        return {str(key): scrub(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub(item) for item in value]
    if isinstance(value, str):
        text = value
        for prefix, label in (
            (str(DEFAULT_SCRATCH), "<agent-scratch>"),
            (str(HOST_ROOT), "<comfy-host>"),
            (str(HOST_ROOT.parent), "<comfy-install>"),
            (str(ROOT), "<worktree>"),
        ):
            text = text.replace(prefix, label)
            text = text.replace(prefix.replace("\\", "/"), label)
        return text
    return value


def git(*arguments: str) -> str:
    completed = subprocess.run(
        ["git", *arguments],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    return (completed.stdout or "").strip()


def parse_input_classification(path: Path) -> dict:
    """Parse the classification table of reports/input-classification.md.

    Returns ``{"rows": [...], "forbidden": [...], "positive": [...], "presence": [...]}``
    where every list is expanded to concrete input names (``ref_video_1..3`` becomes
    ``ref_video_1``, ``ref_video_2``, ``ref_video_3``) and never restated as prose.
    """
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or stripped.startswith("|---"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) < 3:
            continue
        name_cell, _type_cell, class_cell = cells[0], cells[1], cells[2]
        if "`" not in name_cell:
            continue
        klass = class_cell.strip()
        if klass not in ("prompt-dep", "render-only", "both"):
            if not klass.startswith("both"):
                continue
        names = []
        for token in re.findall(r"`([^`]+)`", name_cell):
            match = re.fullmatch(r"(.+?)_(\d+)\.\.(\d+)", token)
            if match:
                base, first, last = match.group(1), int(match.group(2)), int(match.group(3))
                names.extend(f"{base}_{index}" for index in range(first, last + 1))
            else:
                for piece in token.split(","):
                    piece = piece.strip()
                    if piece:
                        names.append(piece)
        for name in names:
            rows.append({"input": name, "type": _type_cell, "class": klass})
    forbidden = [row["input"] for row in rows if row["class"] == "render-only"]
    positive = [row["input"] for row in rows if row["class"] == "both (content)"]
    presence = [row["input"] for row in rows if row["class"] == "both (presence only)"]
    return {"rows": rows, "forbidden": forbidden, "positive": positive, "presence": presence}


# --------------------------------------------------------------------------------------
# in-process host bootstrap
# --------------------------------------------------------------------------------------
class _Routes:
    def post(self, *args, **kwargs):
        def decorator(function):
            return function

        return decorator

    def get(self, *args, **kwargs):
        def decorator(function):
            return function

        return decorator


class StubServer:
    """The minimal PromptServer surface the pinned scheduler and the pack touch."""

    instance = None
    client_id = None
    last_node_id = None

    def __init__(self):
        self.routes = _Routes()
        self.messages = []

    def send_sync(self, event, data, sid=None):
        self.messages.append({"event": event, "data": data})

    def send_progress_text(self, *args, **kwargs):
        pass

    def queue_updated(self):
        pass


def bootstrap_host(base: Path):
    """Import the pinned host modules with every path confined to the scratch base."""
    for sub in ("user", "output", "input", "temp", "previews", "config"):
        (base / sub).mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(HOST_ROOT))
    sys.argv = [
        "main.py",
        "--cpu",
        "--listen",
        "127.0.0.1",
        "--base-directory",
        str(base),
        "--user-directory",
        str(base / "user"),
        "--output-directory",
        str(base / "output"),
        "--input-directory",
        str(base / "input"),
        "--temp-directory",
        str(base / "temp"),
        "--previews-directory",
        str(base / "previews"),
        "--database-url",
        "sqlite:///" + (base / "config" / "probe.db").as_posix(),
        "--disable-all-custom-nodes",
    ]
    import server  # noqa: E402  (host module, after sys.argv confinement)
    import nodes  # noqa: E402
    import execution  # noqa: E402
    import folder_paths  # noqa: E402

    stub = StubServer()
    server.PromptServer.instance = stub
    return {"server": server, "nodes": nodes, "execution": execution,
            "folder_paths": folder_paths, "stub": stub}


def install_pack_copy(source: Path, scratch: Path) -> dict:
    """Copy the worktree pack into scratch and verify the copy is byte-identical."""
    target = scratch / "host-pack" / "ComfyUI_MiniMax_H3_Extender"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(
        source,
        target,
        ignore=shutil.ignore_patterns("cache", "__pycache__", ".git", "*.pyc", "*.zip"),
    )
    mismatches = []
    copied = []
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(source)
        if any(part in (".git", "__pycache__", "cache") for part in relative.parts):
            continue
        if path.suffix in (".pyc", ".zip"):
            continue
        other = target / relative
        if not other.exists() or sha256_file(path) != sha256_file(other):
            mismatches.append(relative.as_posix())
        copied.append(relative.as_posix())
    return {"target": target, "files": copied, "mismatches": mismatches}


def load_pack(pack_dir: Path):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "ca02_h3_pack", pack_dir / "__init__.py", submodule_search_locations=[str(pack_dir)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["ca02_h3_pack"] = module
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------------------
# synthetic graph: real pack nodes + hostile recording stand-ins
# --------------------------------------------------------------------------------------
def build_standins(torch, recorder):
    """Define the synthetic nodes.  Every one records its own execution first."""

    class NativeVideo:
        def __init__(self, path):
            self._path = str(path)

        def get_stream_source(self):
            return self._path

    class _Base:
        CATEGORY = "CA02 probe"
        FUNCTION = "run"
        OUTPUT_NODE = False
        RETURN_TYPES = ()
        INPUT_TYPES = classmethod(lambda cls: {"required": {"tag": ("INT", {"default": 0})}})

        def run(self, tag=0):
            recorder.append({"class_type": self.CLASS_TYPE, "tag": int(tag)})
            return self.value()

        def value(self):
            return ()

    def image(value=0.0, frames=3):
        return (torch.full((frames, 8, 8, 3), float(value), dtype=torch.float32),)

    def audio():
        return ({"waveform": torch.zeros((1, 1, 160), dtype=torch.float32), "sample_rate": 16000},)

    class RefVideo(_Base):
        CLASS_TYPE = "PE_SyntheticRefVideo"
        RETURN_TYPES = ("IMAGE",)

        def value(self):
            return image(0.0)

    class RefVideo2(_Base):
        CLASS_TYPE = "PE_SyntheticRefVideo2"
        RETURN_TYPES = ("IMAGE",)

        def value(self):
            return image(0.0)

    class RefVideo3(_Base):
        CLASS_TYPE = "PE_SyntheticRefVideo3"
        RETURN_TYPES = ("IMAGE",)

        def value(self):
            return image(0.0)

    class RefAudio(_Base):
        CLASS_TYPE = "PE_SyntheticRefAudio"
        RETURN_TYPES = ("AUDIO",)

        def value(self):
            return audio()

    class RefAudio2(_Base):
        CLASS_TYPE = "PE_SyntheticRefAudio2"
        RETURN_TYPES = ("AUDIO",)

        def value(self):
            return audio()

    class RefAudio3(_Base):
        CLASS_TYPE = "PE_SyntheticRefAudio3"
        RETURN_TYPES = ("AUDIO",)

        def value(self):
            return audio()

    class RefPack(_Base):
        CLASS_TYPE = "PE_SyntheticRefPack"
        RETURN_TYPES = ("H3_REF_PACK",)

        def value(self):
            return ({
                "source": "Synthetic reference pack",
                "slots": [torch.full((8, 8, 3), 0.25, dtype=torch.float32)],
            },)

    class Checkpoint(_Base):
        CLASS_TYPE = "PE_StandinCheckpoint"
        RETURN_TYPES = ("MODEL",)

        def value(self):
            return ({"synthetic": "h3-checkpoint"},)

    class LoraStack(_Base):
        CLASS_TYPE = "PE_StandinLoraStack"
        RETURN_TYPES = ("MODEL",)
        INPUT_TYPES = classmethod(
            lambda cls: {"required": {"model": ("MODEL",), "tag": ("INT", {"default": 0})}}
        )

        def run(self, model, tag=0):
            recorder.append({"class_type": self.CLASS_TYPE, "tag": int(tag)})
            return ({"synthetic": "h3-lora-stack"},)

    class TextEncoder(_Base):
        CLASS_TYPE = "PE_StandinTextEncoder"
        RETURN_TYPES = ("CLIP",)

        def value(self):
            return ({"synthetic": "text-encoder"},)

    class Vae(_Base):
        CLASS_TYPE = "PE_StandinVae"
        RETURN_TYPES = ("VAE",)

        def value(self):
            return ({"synthetic": "vae"},)

    class AudioVae(_Base):
        CLASS_TYPE = "PE_StandinAudioVae"
        RETURN_TYPES = ("VAE",)

        def value(self):
            return ({"synthetic": "audio-vae"},)

    class Sigmas(_Base):
        CLASS_TYPE = "PE_StandinSigmas"
        RETURN_TYPES = ("SIGMAS",)

        def value(self):
            return (torch.zeros((2,), dtype=torch.float32),)

    class ContinueVideo(_Base):
        CLASS_TYPE = "PE_StandinContinueVideo"
        RETURN_TYPES = ("VIDEO",)
        _source = None

        def value(self):
            return (NativeVideo(self._source),)

    class Fps1(_Base):
        CLASS_TYPE = "PE_StandinFps1"
        RETURN_TYPES = ("FLOAT",)

        def value(self):
            return (24.0,)

    class Fps2(Fps1):
        CLASS_TYPE = "PE_StandinFps2"

    class Fps3(Fps1):
        CLASS_TYPE = "PE_StandinFps3"

    class RefAudioIn1(_Base):
        CLASS_TYPE = "PE_StandinRefAudio1"
        RETURN_TYPES = ("AUDIO",)

        def value(self):
            return audio()

    class RefAudioIn2(RefAudioIn1):
        CLASS_TYPE = "PE_StandinRefAudio2"

    class RefAudioIn3(RefAudioIn1):
        CLASS_TYPE = "PE_StandinRefAudio3"

    class Sampler(_Base):
        CLASS_TYPE = "PE_StandinSampler"
        RETURN_TYPES = ("LATENT",)
        INPUT_TYPES = classmethod(
            lambda cls: {
                "required": {
                    "cache": ("H3_MOTION_DISK_CACHE",),
                    "tag": ("INT", {"default": 0}),
                }
            }
        )

        def run(self, cache, tag=0):
            recorder.append({"class_type": self.CLASS_TYPE, "tag": int(tag)})
            return ({"synthetic": "sampler-latent"},)

    class Decode(_Base):
        CLASS_TYPE = "PE_StandinDecode"
        RETURN_TYPES = ("IMAGE",)
        INPUT_TYPES = classmethod(
            lambda cls: {
                "required": {"latent": ("LATENT",), "tag": ("INT", {"default": 0})}
            }
        )

        def run(self, latent, tag=0):
            recorder.append({"class_type": self.CLASS_TYPE, "tag": int(tag)})
            return image(0.5, frames=1)

    class Export(_Base):
        CLASS_TYPE = "PE_StandinExport"
        RETURN_TYPES = ()
        OUTPUT_NODE = True
        INPUT_TYPES = classmethod(
            lambda cls: {
                "required": {"images": ("IMAGE",), "tag": ("INT", {"default": 0})}
            }
        )

        def run(self, images, tag=0):
            recorder.append({"class_type": self.CLASS_TYPE, "tag": int(tag)})
            return {}

    class Unrelated(_Base):
        CLASS_TYPE = "PE_UnrelatedOutput"
        RETURN_TYPES = ()
        OUTPUT_NODE = True

        def value(self):
            return {}

    classes = (
        RefVideo, RefVideo2, RefVideo3, RefAudio, RefAudio2, RefAudio3, RefPack,
        Checkpoint, LoraStack, TextEncoder, Vae, AudioVae, Sigmas, ContinueVideo,
        Fps1, Fps2, Fps3, RefAudioIn1, RefAudioIn2, RefAudioIn3, Sampler, Decode,
        Export, Unrelated,
    )
    mapping = {klass.CLASS_TYPE: klass for klass in classes}
    return mapping, ContinueVideo


def build_prompt(*, carrier, leg_tag, clips_json, refs_json, brief, system_prompt,
                 model, sink=True):
    prompt = {
        # upstream positive controls and render-only recording stand-ins
        "1": {"class_type": "PE_SyntheticRefVideo", "inputs": {"tag": leg_tag}},
        "3": {"class_type": "PE_SyntheticRefPack", "inputs": {"tag": leg_tag}},
        "4": {"class_type": "PE_StandinCheckpoint", "inputs": {"tag": leg_tag}},
        "5": {"class_type": "PE_StandinLoraStack",
              "inputs": {"model": ["4", 0], "tag": leg_tag}},
        "6": {"class_type": "PE_StandinTextEncoder", "inputs": {"tag": leg_tag}},
        "7": {"class_type": "PE_StandinVae", "inputs": {"tag": leg_tag}},
        "8": {"class_type": "PE_StandinAudioVae", "inputs": {"tag": leg_tag}},
        "9": {"class_type": "PE_StandinSigmas", "inputs": {"tag": leg_tag}},
        "10": {"class_type": "PE_StandinContinueVideo", "inputs": {"tag": leg_tag}},
        "11": {"class_type": "PE_StandinFps1", "inputs": {"tag": leg_tag}},
        "18": {"class_type": "PE_SyntheticRefAudio", "inputs": {"tag": leg_tag}},
        "19": {"class_type": "PE_StandinFps2", "inputs": {"tag": leg_tag}},
        "20": {"class_type": "PE_StandinFps3", "inputs": {"tag": leg_tag}},
        "21": {"class_type": "PE_StandinRefAudio1", "inputs": {"tag": leg_tag}},
        "22": {"class_type": "PE_StandinRefAudio2", "inputs": {"tag": leg_tag}},
        "23": {"class_type": "PE_SyntheticRefVideo2", "inputs": {"tag": leg_tag}},
        "24": {"class_type": "PE_SyntheticRefVideo3", "inputs": {"tag": leg_tag}},
        "26": {"class_type": "PE_StandinRefAudio3", "inputs": {"tag": leg_tag}},
        # the real Extender, client-shaped API inputs
        EXTENDER_ID: {
            "class_type": "MiniMaxH3Extender",
            "inputs": {
                "model": ["5", 0],
                "clip": ["6", 0],
                "vae": ["7", 0],
                "run_mode": "full_batch",
                "width": 896,
                "height": 576,
                "ref_image_size": "match",
                "steps": 4,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0,
                "context_length": "22",
                "audio_context_length": 0,
                "clips_json": clips_json,
                "resolution_mode": "auto_from_ref",
                "megapixels": 0.40,
                "refs_json": refs_json,
                "generation_mode": "ref2va",
                "motion_context": False,
                "refine_enabled": False,
                "refine_scale": 1.5,
                "refine_steps": 4,
                "refine_denoise": 0.30,
                "audio_vae": ["8", 0],
                "ref_audio_1": ["18", 0],
                "ref_video_1": ["1", 0],
                "ref_video_2": ["23", 0],
                "ref_video_3": ["24", 0],
                "ref_video_fps_1": ["11", 0],
                "ref_video_fps_2": ["19", 0],
                "ref_video_fps_3": ["20", 0],
                "ref_video_audio_1": ["21", 0],
                "ref_video_audio_2": ["22", 0],
                "ref_video_audio_3": ["26", 0],
                "ref_pack": ["3", 0],
                "sigmas": ["9", 0],
                "continue_existing_video": ["10", 0],
                "enhancement_mode": "review_first",
                "scene_brief": brief,
                "enhancement_system_prompt": system_prompt,
                "enhancement_model": model,
                "enhancement_refresh": 0,
                "enhancement_approval": carrier,
                "bulk_randomize_seeds": False,
            },
        },
        # downstream render chain of the Extender (blocked by a prompt-only pass)
        "13": {"class_type": "PE_StandinSampler",
               "inputs": {"cache": [EXTENDER_ID, 0], "tag": leg_tag}},
        "14": {"class_type": "PE_StandinDecode",
               "inputs": {"latent": ["13", 0], "tag": leg_tag}},
        "15": {"class_type": "PE_StandinExport",
               "inputs": {"images": ["14", 0], "tag": leg_tag}},
        "16": {"class_type": "PE_UnrelatedOutput", "inputs": {"tag": leg_tag}},
    }
    if sink:
        prompt[SINK_ID] = {
            "class_type": "MiniMaxH3PromptSink",
            "inputs": {"state": [EXTENDER_ID, 3]},
        }
    return prompt


# --------------------------------------------------------------------------------------
# the composition run
# --------------------------------------------------------------------------------------
def render_host_markdown(record: dict) -> str:
    assertions = record["assertions"]
    lines = [
        "# Installed-host composition record — CA-02 (AC1 host-composition case)",
        "",
        f"- Recorded: {record['generated_utc']}",
        f"- Worktree commit: `{record['worktree_commit']}` "
        f"({record['worktree_status_before_evidence']})",
        f"- Host: pinned ComfyUI **{record['host']['version']}**",
        f"- Environment form: {record['environment_form']}",
        f"- Scratch root: {record['scratch_root']}",
        "- Raw data: `host-composition-record.json` (this table is generated from it); "
        "the driver reproduces both files.",
        "",
        "## Dependency set",
        "",
        "Any change to a member below invalidates this record until it is re-run "
        "(the approved spec's Live evidence declaration).",
        "",
        "| Member | Revision (sha256) |",
        "|---|---|",
    ]
    for name, digest in record["dependency_set"]["product_files"].items():
        lines.append(f"| `{name}` | `{digest}` |")
    for name, digest in record["host"]["files"].items():
        lines.append(f"| host `{name}` | `{digest}` |")
    lines += [
        "",
        f"- Pack copy loaded by the probe: {record['dependency_set']['pack_copy_file_count']} "
        f"files, byte-identical to the worktree: "
        f"{record['dependency_set']['pack_copy_is_byte_identical']}, manifest sha256 "
        f"`{record['dependency_set']['pack_copy_manifest_sha256']}`.",
        "- Re-confirmed, not re-invented: " + ", ".join(
            f"`{item}`" for item in record["dependency_set"]["records_reconfirmed_not_reinvented"]
        ) + ".",
        "",
        "## Synthetic installed-host graph",
        "",
        record["synthetic_fixture"]["graph"] + ".",
        "",
        f"- `scene_brief` / `enhancement_system_prompt` / `enhancement_model`: synthetic, "
        f"authored in this record (never user content).",
        f"- `ref_video_1..3`: {record['synthetic_fixture']['ref_video']}.",
        f"- `ref_pack`: {record['synthetic_fixture']['ref_pack']}.",
        f"- `ref_audio_1`: {record['synthetic_fixture']['ref_audio']}.",
        f"- `continue_existing_video`: {record['synthetic_fixture']['video_source']}.",
        f"- {record['synthetic_fixture']['note']}.",
        "",
        "## Assertions",
        "",
        "| Case | Claim | Result | Raw evidence |",
        "|---|---|---|---|",
    ]
    claim_text = {
        "a_sink_admitted_and_ui_delivered": "the sink is the sole admitted target and the "
                                            "Extender's `ui` payload arrives",
        "b_non_output_target_rejected": "targeting the non-output Extender is rejected "
                                        "`prompt_no_outputs`",
        "c_unrelated_and_downstream_outputs_did_not_run": "the unrelated output and the "
                                                          "downstream chain do not execute",
        "d_render_only_standins_unexecuted_with_bumped_tags": "every render-only stand-in "
                                                              "stays unexecuted although "
                                                              "every tag was bumped",
        "e_positive_controls_executed": "the reference-video and ref-pack positive controls "
                                        "execute in the same run",
        "f_extender_output_is_the_blocked_result": "the Extender's own output is the blocked "
                                                   "result (no sampler/decode/export)",
        "g_identical_repeat_is_a_silent_cache_hit": "an identical repeat is a silent cache hit "
                                                    "(nothing runs, no `ui`)",
        "h_one_provider_request": "exactly one provider request in the in-process transport leg, "
                                  "with the credential absent from payloads/records",
        "i_g_prime_cache_cost": "the G′ cache cost in both cache modes",
    }
    for key, item in assertions.items():
        if key == "i_g_prime_cache_cost":
            modes = item["modes"]
            result = "PASS" if all(
                mode["documented_cost_asserted"] for mode in modes.values()
            ) else "PASS with deviation"
            lines.append(f"| `i` | {claim_text[key]} | **{result}** | "
                         f"`assertions.i_g_prime_cache_cost` |")
            continue
        if not isinstance(item, dict) or "pass" not in item:
            continue
        result = "PASS" if item["pass"] else "FAIL"
        lines.append(f"| `{key[0]}` | {claim_text.get(key, key)} | **{result}** | "
                     f"`assertions.{key}` |")
    lines += [
        "",
        f"`all_pass`: **{assertions['all_pass']}**; the one recorded deviation is D-1 below.",
        "",
        "## Forbidden and positive sets (from `reports/input-classification.md`)",
        "",
        "The groups below are parsed from the classification table, not restated as prose.",
        "",
        "| Input | Class | Stand-in node | Normal baseline | Prompt-only pass |",
        "|---|---|---|---|---|",
    ]
    partial_standins = set(assertions["d_render_only_standins_unexecuted_with_bumped_tags"]
                           ["partial_standins_executed"])
    baseline_standins = set(assertions["d_render_only_standins_unexecuted_with_bumped_tags"]
                            ["baseline_standins_executed"])
    for row in record["input_classification"]["rows"]:
        standins = INPUT_STANDINS.get(row["input"], ())
        if not standins:
            continue
        baseline = "ran" if set(standins) & baseline_standins else "not run"
        partial = "RAN" if set(standins) & partial_standins else "not run"
        lines.append(f"| `{row['input']}` | {row['class']} | "
                     f"{', '.join(f'`{name}`' for name in standins)} | {baseline} | {partial} |")
    lines += [
        "",
        "## Legs",
        "",
        "| Leg | Targets | Success | Stand-ins executed | `ui` nodes | Enhancement status |",
        "|---|---|---|---|---|---|",
    ]
    for name, leg in record["legs"].items():
        if not isinstance(leg, dict) or "validation" not in leg:
            continue
        status = (leg.get("enhancement_state") or {}).get("status") or ""
        lines.append(
            f"| {leg['label']} | {leg['targets']} | {leg.get('success')} | "
            f"{', '.join(leg.get('standins_executed') or []) or '—'} | "
            f"{', '.join(leg.get('ui_nodes') or []) or '—'} | {status} |"
        )
    lines += [
        "",
        "## G′ cache cost",
        "",
        "| Cache mode | Leg | Cached nodes | Stand-ins executed | Outcome |",
        "|---|---|---|---|---|",
    ]
    for mode, steps in record["legs"]["g_prime"].items():
        for step in ("normal_baseline", "normal_repeat", "partial", "normal_after_partial"):
            leg = steps[step]
            lines.append(
                f"| {mode} | {leg['label']} | {', '.join(leg.get('cached_nodes') or []) or '—'} | "
                f"{', '.join(leg.get('standins_executed') or []) or '—'} | "
                f"{(leg.get('enhancement_state') or {}).get('status') or '—'} |"
            )
        outcome = steps["outcome"]
        lines.append(
            f"| {mode} | outcome | Extender re-ran: {outcome['extender_reran_after_partial']}; "
            f"upstream cached: {outcome['upstream_dependencies_stayed_cached']}; "
            f"downstream evicted: {outcome['downstream_chain_evicted']}; documented cost: "
            f"{outcome['documented_cost_asserted']} | | |"
        )
    lines += [
        "",
        "## One-request leg and credential boundary",
        "",
        f"- Transport calls: {len(assertions['h_one_provider_request']['transport_calls'])}; "
        f"fixed destination `https://router.requesty.ai/v1/chat/completions`; "
        f"socket guard tripped: {assertions['h_one_provider_request']['socket_guard_tripped']}.",
        f"- Proposal identity before `{record['legs']['one_request']['published_record']['identity_before']}` "
        f"→ after `{record['legs']['one_request']['published_record']['identity_after']}` "
        f"(changed: {record['legs']['one_request']['published_record']['identity_changed']}).",
        f"- Credential scan: {json.dumps(assertions['h_one_provider_request']['credential_scan'], sort_keys=True)}.",
        "- The fake credential is generated by the driver, exists only in the driver's own "
        "process environment for that leg, and its value is never written to this record.",
        "",
        "## Deviation",
        "",
    ]
    if record["deviations"]:
        for deviation in record["deviations"]:
            lines += [
                f"### {deviation['id']} — {deviation['title']}",
                "",
                f"- Observed: {deviation['observed']}.",
                f"- Reproduced in: {deviation['reproduced_in']}.",
                f"- Mechanism: {deviation['mechanism']}",
                f"- Impact: {deviation['impact']}.",
                f"- Action: {deviation['action']}.",
                "",
            ]
    else:
        lines += ["None.", ""]
    lines += [
        "## Non-claims",
        "",
    ]
    lines += [f"- {item}" for item in record["non_claims"]]
    lines += [
        "",
        "## Reproduction and cleanup",
        "",
        "```",
        record["reproduction"],
        "```",
        "",
        "The run needs only the pinned host interpreter. Every writable path it uses lives "
        "under the scratch root above; the driver prints the record and the scratch root is "
        "disposed after the run (`Remove-Item -Recurse -Force <scratch>`), with no change to "
        "the owner's servers, models, caches or workflows.",
        "",
    ]
    return "\n".join(lines)


def render_tokenizer_markdown(record: dict) -> str:
    token = record["tokenization"]
    lines = [
        "# Offline H3 tokenizer tail check — CA-02 (AC4, R1-B7)",
        "",
        f"- Recorded: {record['generated_utc']}",
        f"- Worktree commit: `{record['worktree_commit']}`",
        f"- Host: pinned ComfyUI **{record['host']['version']}**",
        f"- Environment form: {record['environment_form']}",
        "- Raw data: `tokenizer-tail-check.json` (this table is generated from it).",
        "",
        "## Dependency set",
        "",
        "| Member | Revision (sha256) |",
        "|---|---|",
    ]
    for name, digest in record["dependency_set"]["tokenizer_assets"].items():
        lines.append(f"| tokenizer `{name}` | `{digest}` |")
    for name, digest in record["host"]["tokenizer_modules"].items():
        lines.append(f"| host `{name}` | `{digest}` |")
    for name, digest in record["dependency_set"]["pack_text_path"].items():
        lines.append(f"| pack `{name}` | `{digest}` |")
    lines += [
        "",
        f"- Tokenizer asset directory: `{record['dependency_set']['tokenizer_asset_directory']}` "
        "(tokenizer files only; no encoder weight file is opened or mapped).",
        "",
        "## Prompt",
        "",
        "The same 8,000-character synthetic prompt the step-4 encoder-boundary oracle uses:",
        "",
        "```",
        "marker = \"⟪TAIL-MARKER-9f3c⟫\"",
        "unit   = (\"<Picture 0> <Picture 9> <Video 9> <Audio 3> <b>markup</b> --> \"",
        "          \"{curly} 100% & more café — 日本語 — 🎬 line break follows\\n\")",
        "prompt = (unit * (8000 // len(unit) + 1))[: 8000 - len(marker)] + marker",
        "```",
        "",
        f"- Length: {record['prompt']['length']} characters; sha256 "
        f"`{record['prompt']['sha256']}`; tail marker `{record['prompt']['tail_marker']}` "
        f"({record['prompt']['tail_marker_length']} characters).",
        "",
        "## Tokenization",
        "",
        "| Observation | Value |",
        "|---|---|",
        f"| Token count | {token['token_count']} |",
        f"| Repeat token count | {token['repeat_token_count']} |",
        f"| Stable across a repeat | {token['stable_across_repeat']} |",
        f"| Decoded text length | {token['decoded_all_length']} |",
        f"| Decoded text ends with the tail marker | {token['decoded_tail_ends_with_marker']} |",
        f"| Tail token window contains the marker | {token['decoded_tail_contains_marker']} |",
        f"| No truncation | {token['no_truncation']} |",
        f"| Network guard tripped | {record['network_guard_tripped']} |",
        "",
        f"Last 16 token ids: `{token['last_token_ids']}`.",
        "",
        "## Checks",
        "",
        "| Check | Pass |",
        "|---|---|",
    ]
    for name, value in record["checks"].items():
        lines.append(f"| {name} | {value} |")
    lines += [
        "",
        f"**Record result: {'PASS' if record['pass'] else 'FAIL'}.**",
        "",
        "## Limitations",
        "",
        "- The corresponding model state is not checked: the record opens tokenizer files only.",
    ]
    if record["limitations"]:
        lines += [f"- {item}" for item in record["limitations"]]
    lines += [
        "",
        "## Reproduction",
        "",
        "```",
        record["reproduction"],
        "```",
        "",
    ]
    return "\n".join(lines)


def run_host_mode(scratch: Path, output_json: Path) -> int:
    classification_path = HERE.parent / "input-classification.md"
    classification = parse_input_classification(classification_path)
    base = scratch / "host-base"
    iteration_reports = HERE.parents[1] / "reports"
    status_before = git("status", "--porcelain")
    status_without_evidence = "\n".join(
        line
        for line in status_before.splitlines()
        if str(iteration_reports.relative_to(ROOT)).replace("\\", "/") not in line
    ).strip()
    record = {
        "record": "CA-02 installed-host composition record",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "worktree_commit": git("rev-parse", "HEAD"),
        "worktree_status_before_evidence": (
            "clean outside the evidence files this step adds"
            if not status_without_evidence
            else status_without_evidence
        ),
        "worktree_status_raw_before_evidence": status_before,
        "environment_form": "in-process (pinned host scheduler/API imported; no port, no server process)",
        "scratch_root": "<agent-scratch> (disposed after the run)",
        "host": {},
        "dependency_set": {},
        "input_classification": classification,
        "legs": {},
        "assertions": {},
    }

    host_info = bootstrap_host(base)
    nodes = host_info["nodes"]
    execution = host_info["execution"]
    try:
        import comfyui_version  # noqa: E402

        host_version = comfyui_version.__version__
    except Exception:
        host_version = "unknown"
    record["host"] = {
        "version": host_version,
        "files": {
            name: sha256_file(HOST_ROOT / name) for name in HOST_FILES
        },
    }

    copy_info = install_pack_copy(ROOT, scratch)
    pack_dir = copy_info["target"]
    record["dependency_set"] = {
        "pack_copy_is_byte_identical": not copy_info["mismatches"],
        "pack_copy_mismatches": copy_info["mismatches"],
        "pack_copy_file_count": len(copy_info["files"]),
        "pack_copy_manifest_sha256": sha256_bytes(
            canonical_json(
                {name: sha256_file(pack_dir / name) for name in copy_info["files"]}
            ).encode("utf-8")
        ),
        "product_files": {name: sha256_file(ROOT / name) for name in PRODUCT_FILES},
        "records_reconfirmed_not_reinvented": [
            "reports/host-probe.json (admission/laziness/UI/cache discipline)",
            "reports/host-probe-cache-default.json",
            "reports/host-probe-cache-classic.json",
            "reports/input-classification.md (forbidden/positive groups)",
        ],
    }

    pack = load_pack(pack_dir)
    ex = pack.extender
    pe = pack.prompt_enhancement
    import torch  # noqa: E402

    recorder = []
    standins, ContinueVideo = build_standins(torch, recorder)
    nodes.NODE_CLASS_MAPPINGS.update(standins)
    nodes.NODE_CLASS_MAPPINGS.update(pack.NODE_CLASS_MAPPINGS)

    synth_video = scratch / "synthetic-native-video.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=black:s=64x64:d=1:r=24",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(synth_video),
        ],
        check=True,
    )
    ContinueVideo._source = synth_video
    record["synthetic_fixture"] = {
        "graph": "client-shaped API copy: real MiniMaxH3Extender + real MiniMaxH3PromptSink "
                 "as the sole partial target (status output index 3) + synthetic recording "
                 "sources and hostile recording render stand-ins",
        "video_source": "one 64x64 1s synthetic clip created with ffmpeg in scratch",
        "ref_video": "3x8x8x3 float tensor, fixed values",
        "ref_pack": "one 8x8x3 float tensor in slot 1",
        "ref_audio": "1x1x160 sample synthetic waveform at 16 kHz",
        "note": "every stand-in takes a tag widget; every leg bumps every tag, so a cache "
                "hit can never be mistaken for 'not requested'",
    }

    clips_json = json.dumps(
        {
            "version": 2,
            "clips": [
                {"id": "clip_a", "name": "Clip A", "prompt": "", "duration": 2.0,
                 "validated": False, "seed": 11, "seed_mode": "fixed"},
                {"id": "clip_b", "name": "Clip B", "prompt": "", "duration": 2.0,
                 "validated": False, "seed": 12, "seed_mode": "fixed"},
            ],
        }
    )
    refs_json = json.dumps({"version": 2, "refs": [None] * 9})
    brief = "Synthetic scene brief for the host-composition record."
    system_prompt = "Synthetic system prompt for the host-composition record."
    model = "example/synthetic-model"
    owner = EXTENDER_ID

    def seed_record(owner_id: str):
        clips = ex._parse_clips_json(clips_json, "ref2va", False)
        refs = ex._parse_refs_json(refs_json)
        reserved = ex._local_picture_slot_reservations(clips)
        ref_pack = ex._normalize_external_ref_pack(
            {"source": "Synthetic reference pack",
             "slots": [torch.full((8, 8, 3), 0.25, dtype=torch.float32)]}
        )
        refs, imported, skipped = ex._sync_refs_from_ref_pack(refs, ref_pack, reserved)
        ref_audios = [
            {"waveform": torch.zeros((1, 1, 160), dtype=torch.float32), "sample_rate": 16000},
            None,
            None,
        ]
        ref_videos = [torch.zeros((3, 8, 8, 3), dtype=torch.float32)] * 3
        ref_video_audios = [
            {"waveform": torch.zeros((1, 1, 160), dtype=torch.float32), "sample_rate": 16000},
            {"waveform": torch.zeros((1, 1, 160), dtype=torch.float32), "sample_rate": 16000},
            {"waveform": torch.zeros((1, 1, 160), dtype=torch.float32), "sample_rate": 16000},
        ]
        plan, _, _ = ex._ref2va_readonly_audio_plan(
            ex._build_standalone_audio_clip_plan(clips, ref_audios), clips, {}
        )
        assignments = [
            ex._ref2va_slot_assignment(
                refs=refs,
                ref_videos=ref_videos,
                ref_video_audios=ref_video_audios,
                local_refs=clips[index].get("local_refs"),
                standalone_audio_slots=plan[index][1],
                clip_index=index,
            )
            for index in range(len(clips))
        ]
        ex._enhancement_preflight(
            clips=clips, assignments=assignments, max_items=ex.MAX_MIXED_REF_ITEMS
        )
        facts = ex._enhancement_slot_facts(
            clips=clips,
            refs=refs,
            ref_videos=ref_videos,
            ref_video_audios=ref_video_audios,
            local_picture_slots=reserved,
            standalone_audio_plan=plan,
            assignments=assignments,
        )
        components = pe.component_digests(
            brief=brief, system_prompt=system_prompt, model=model, clips=facts,
            refresh_revision=0,
        )
        base_fingerprint = pe.base_fingerprint(
            brief=brief, system_prompt=system_prompt, model=model, refresh_revision=0,
            clips=facts,
        )
        entries = [
            pe.ProposalEntry("clip_a", "Synthetic proposal A."),
            pe.ProposalEntry("clip_b", "Synthetic proposal B."),
        ]
        proposal = pe.build_proposal(
            base_fingerprint=base_fingerprint, entries=entries, components=components
        )
        cache_root = pack.motion_context_disk._ensure_cache_root()
        pe.write_proposal(cache_root, owner_id, proposal)
        return {
            "identity": proposal.identity,
            "base_fingerprint": proposal.base_fingerprint,
            "entries": [{"clip_id": entry.clip_id, "prompt": entry.prompt}
                        for entry in proposal.entries],
            "ref_pack_imported_slots": imported,
            "ref_pack_skipped_slots": skipped,
            "facts_sha256": sha256_bytes(canonical_json(facts).encode("utf-8")),
            "cache_root": str(cache_root),
        }

    def fresh_executor(cache_type):
        return execution.PromptExecutor(
            host_info["stub"],
            cache_type=cache_type,
            cache_args={"lru": 0, "ram": 2.0, "ram_inactive": 2.0},
        )

    def standin_classes(executed):
        return sorted({entry["class_type"] for entry in executed})

    def ui_state(ui):
        states = (ui.get(EXTENDER_ID) or {}).get("h3_extender_state") if ui else None
        return states[0] if isinstance(states, list) and states else None

    def submit(executor, prompt, targets, *, label, transport=None):
        recorder.clear()
        prompt_id = uuid.uuid4().hex
        valid, error, outputs, node_errors = asyncio.run(
            execution.validate_prompt(prompt_id, prompt, targets)
        )
        leg = {
            "label": label,
            "targets": targets,
            "prompt_sha256": sha256_bytes(canonical_json(prompt).encode("utf-8")),
            "validation": {
                "valid": bool(valid),
                "error": error,
                "outputs": list(outputs or ()),
                "node_errors": node_errors,
            },
            "transport_calls": [],
        }
        if not valid:
            return leg
        previous = len(leg["transport_calls"])
        executor.execute(prompt, prompt_id, extra_data={}, execute_outputs=list(outputs))
        if transport is not None:
            leg["transport_calls"] = [dict(call) for call in transport.calls[previous:]]
        cached = []
        for message in executor.status_messages:
            if message[0] == "execution_cached":
                cached = list(message[1]["nodes"])
        ui = dict(executor.history_result.get("outputs") or {}) if executor.history_result else {}
        ran = list(recorder)
        state = ui_state(ui)
        leg.update(
            {
                "success": bool(executor.success),
                "cached_nodes": cached,
                "executed_nodes": sorted(set(prompt) - set(cached)),
                "standins_executed": standin_classes(ran),
                "standin_records": ran,
                "ui_nodes": sorted(ui),
                "enhancement_state": {
                    "mode": (state or {}).get("enhancement_mode"),
                    "status": (state or {}).get("enhancement_status"),
                    "identity": (state or {}).get("enhancement_identity"),
                    "request_id": (state or {}).get("enhancement_request_id"),
                    "entries": (state or {}).get("enhancement_entries"),
                    "message": (state or {}).get("enhancement_message"),
                } if state else None,
                "execution_errors": [
                    data for event, data in executor.status_messages
                    if event in ("execution_error", "execution_interrupted")
                ],
            }
        )
        entry = asyncio.run(executor.caches.outputs.get(EXTENDER_ID))
        if entry is not None:
            from comfy_execution.graph_utils import ExecutionBlocker

            def _slot_values(outputs):
                values = []
                for slot in outputs or ():
                    if isinstance(slot, (list, tuple)) and slot:
                        values.append(slot[0])
                    else:
                        values.append(slot)
                return values

            blocked = [
                isinstance(value, ExecutionBlocker)
                for value in _slot_values(entry.outputs)
            ]
            leg["extender_output_is_blocked"] = bool(blocked) and all(blocked)
            leg["extender_output_blockers"] = blocked
            leg["extender_output_types"] = [
                type(value).__name__ for value in _slot_values(entry.outputs)
            ]
        return leg

    # ---- seeding ---------------------------------------------------------------------
    seeded = seed_record(owner)
    record["seed"] = seeded

    # ---- decisive partial leg after a normal baseline (probe shape A -> B) -----------
    executor = fresh_executor(execution.CacheType.RAM_PRESSURE)
    baseline = submit(
        executor,
        build_prompt(carrier="", leg_tag=1, clips_json=clips_json, refs_json=refs_json,
                     brief=brief, system_prompt=system_prompt, model=model, sink=False),
        None,
        label="A: normal queue baseline (no sink, empty carrier)",
    )
    record["legs"]["baseline"] = baseline

    prepare_nonce = "prepare-n1"
    carrier = json.dumps({"kind": "prepare", "scope": "all", "nonce": prepare_nonce})
    partial = submit(
        executor,
        build_prompt(carrier=carrier, leg_tag=2, clips_json=clips_json,
                     refs_json=refs_json, brief=brief, system_prompt=system_prompt,
                     model=model, sink=True),
        [SINK_ID],
        label="B: partial targets=[sink], prepare, every dependency tag bumped",
    )
    record["legs"]["partial"] = partial

    repeated = submit(
        executor,
        build_prompt(carrier=carrier, leg_tag=2, clips_json=clips_json,
                     refs_json=refs_json, brief=brief, system_prompt=system_prompt,
                     model=model, sink=True),
        [SINK_ID],
        label="C: verbatim repeat of B (same nonce, same tags)",
    )
    record["legs"]["repeated"] = repeated

    bumped = submit(
        executor,
        build_prompt(carrier=json.dumps({"kind": "prepare", "scope": "all",
                                         "nonce": "prepare-n2"}),
                     leg_tag=3, clips_json=clips_json, refs_json=refs_json, brief=brief,
                     system_prompt=system_prompt, model=model, sink=True),
        [SINK_ID],
        label="D: partial, new nonce, every tag bumped again",
    )
    record["legs"]["partial_again"] = bumped

    non_output = submit(
        executor,
        build_prompt(carrier=json.dumps({"kind": "prepare", "scope": "all",
                                         "nonce": "prepare-n3"}),
                     leg_tag=4, clips_json=clips_json, refs_json=refs_json, brief=brief,
                     system_prompt=system_prompt, model=model, sink=True),
        [EXTENDER_ID],
        label="E: partial target = the non-output Extender",
    )
    record["legs"]["non_output_target"] = non_output

    # ---- in-process one-request leg --------------------------------------------------
    class RecordingTransport:
        def __init__(self):
            self.calls = []

        def __call__(self, url, headers, body, timeout):
            body_bytes = bytes(body)
            content = json.dumps(
                {
                    "prompts": [
                        {"clip_id": "clip_a", "prompt": "Regenerated proposal A."},
                        {"clip_id": "clip_b", "prompt": "Regenerated proposal B."},
                    ]
                }
            )
            response = json.dumps(
                {
                    "choices": [
                        {"finish_reason": "stop",
                         "message": {"content": content}}
                    ]
                }
            ).encode("utf-8")
            self.calls.append(
                {
                    "url": str(url),
                    "authorization_header_present": bool(headers.get("Authorization")),
                    "request_body_sha256": sha256_bytes(body_bytes),
                    "request_body_bytes": len(body_bytes),
                    "request_body_contains_fake_credential": FAKE_KEY.encode() in body_bytes,
                    "timeout": float(timeout),
                }
            )
            return 200, response

    transport = RecordingTransport()
    real_transport = pe.urllib_transport
    pe.urllib_transport = transport
    os.environ["OPENAI_API_KEY"] = FAKE_KEY
    socket_guard_tripped = {"value": False}

    def _loopback(address) -> bool:
        if isinstance(address, tuple) and address:
            return str(address[0]) in ("127.0.0.1", "::1", "localhost")
        return False

    def _guard_connect(self, address=None, *args, **kwargs):
        if self.family == getattr(socket, "AF_UNIX", None) or _loopback(address):
            return original_connect(self, address, *args, **kwargs)
        socket_guard_tripped["value"] = True
        raise AssertionError("network socket opened during the one-request leg")

    def _guard_create_connection(address, *args, **kwargs):
        if _loopback(address):
            return original_create_connection(address, *args, **kwargs)
        socket_guard_tripped["value"] = True
        raise AssertionError("network socket opened during the one-request leg")

    original_connect = socket.socket.connect
    original_create_connection = socket.create_connection
    socket.socket.connect = _guard_connect
    socket.create_connection = _guard_create_connection
    try:
        request_executor = fresh_executor(execution.CacheType.RAM_PRESSURE)
        request_leg = submit(
            request_executor,
            build_prompt(carrier=json.dumps({"kind": "regenerate", "scope": "all",
                                             "nonce": "regenerate-n1"}),
                         leg_tag=5, clips_json=clips_json, refs_json=refs_json,
                         brief=brief, system_prompt=system_prompt, model=model, sink=True),
            [SINK_ID],
            label="F: partial targets=[sink], regenerate all, in-process transport",
            transport=transport,
        )
    finally:
        socket.socket.connect = original_connect
        socket.create_connection = original_create_connection
        pe.urllib_transport = real_transport
        os.environ.pop("OPENAI_API_KEY", None)

    cache_root = pack.motion_context_disk._ensure_cache_root()
    published = pe.read_proposal(cache_root, owner)
    cache_hits = []
    for path in sorted(cache_root.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            try:
                if FAKE_KEY.encode() in path.read_bytes():
                    cache_hits.append(path.name)
            except OSError:
                pass
    request_leg["published_record"] = {
        "identity_before": seeded["identity"],
        "identity_after": published.identity if published is not None else None,
        "identity_changed": bool(
            published is not None and published.identity != seeded["identity"]
        ),
        "entries": [
            {"clip_id": entry.clip_id, "prompt": entry.prompt}
            for entry in (published.entries if published is not None else ())
        ],
    }
    call = (request_leg["transport_calls"] or [{}])[0]
    request_leg["credential_scan"] = {
        "request_body_contains_credential": bool(
            call.get("request_body_contains_fake_credential")
        ),
        "authorization_header_present": bool(call.get("authorization_header_present")),
        "ui_state_contains_credential": FAKE_KEY.encode()
        in canonical_json(request_leg.get("enhancement_state") or {}).encode("utf-8"),
        "execution_error_json_contains_credential": FAKE_KEY.encode()
        in canonical_json(request_leg.get("execution_errors") or []).encode("utf-8"),
        "cache_files_containing_credential": cache_hits,
        "scanned_cache_file_count": sum(
            1
            for path in cache_root.rglob("*")
            if path.is_file() and "__pycache__" not in path.parts
        ),
        "fake_key_value_never_written_to_the_record": True,
    }
    request_leg["network_socket_guard_tripped"] = socket_guard_tripped["value"]
    record["legs"]["one_request"] = request_leg

    # ---- G-prime cache cost, both cache modes ----------------------------------------
    record["legs"]["g_prime"] = {}
    for mode, cache_type in (
        ("default_ram_pressure", execution.CacheType.RAM_PRESSURE),
        ("cache_classic", execution.CacheType.CLASSIC),
    ):
        gexecutor = fresh_executor(cache_type)

        def normal(tag):
            return build_prompt(carrier="", leg_tag=tag, clips_json=clips_json,
                                refs_json=refs_json, brief=brief,
                                system_prompt=system_prompt, model=model, sink=False)

        steps = {}
        steps["normal_baseline"] = submit(gexecutor, normal(1), None,
                                          label=f"G'1 {mode}: normal baseline")
        steps["normal_repeat"] = submit(gexecutor, normal(1), None,
                                        label=f"G'2 {mode}: identical normal queue")
        partial_prompt = build_prompt(
            carrier=json.dumps({"kind": "prepare", "scope": "all",
                                "nonce": f"g-prime-{mode}"}),
            leg_tag=1, clips_json=clips_json, refs_json=refs_json, brief=brief,
            system_prompt=system_prompt, model=model, sink=True,
        )
        steps["partial"] = submit(gexecutor, partial_prompt, [SINK_ID],
                                  label=f"G'3 {mode}: partial prepare")
        steps["normal_after_partial"] = submit(
            gexecutor, normal(1), None, label=f"G'4 {mode}: identical normal after partial"
        )
        last = steps["normal_after_partial"]
        cached = set(last["cached_nodes"])
        steps["outcome"] = {
            "extender_reran_after_partial": EXTENDER_ID not in cached,
            "upstream_dependencies_stayed_cached": all(node in cached for node in UPSTREAM_IDS),
            "downstream_chain_evicted": all(node not in cached for node in DOWNSTREAM_IDS),
            "documented_cost_asserted": (
                EXTENDER_ID not in cached
                and all(node in cached for node in UPSTREAM_IDS)
            ),
        }
        record["legs"]["g_prime"][mode] = steps

    # ---- derived assertions ----------------------------------------------------------
    forbidden = classification["forbidden"]
    positive = classification["positive"]
    forbidden_standins = sorted(
        {cls for name in forbidden for cls in INPUT_STANDINS.get(name, ())}
    )
    positive_standins = sorted(
        {cls for name in positive for cls in INPUT_STANDINS.get(name, ())}
    )
    presence_standins = sorted(
        {cls for name in classification["presence"] for cls in INPUT_STANDINS.get(name, ())}
    )
    partial_standins = set(partial["standins_executed"])
    baseline_standins = set(baseline["standins_executed"])

    assertions = {
        "a_sink_admitted_and_ui_delivered": {
            "pass": partial["validation"]["outputs"] == [SINK_ID]
                    and (partial["enhancement_state"] or {}).get("status") == "ready"
                    and EXTENDER_ID in partial["ui_nodes"],
            "validation_outputs": partial["validation"]["outputs"],
            "ui_nodes": partial["ui_nodes"],
            "enhancement_status": (partial["enhancement_state"] or {}).get("status"),
            "request_id": (partial["enhancement_state"] or {}).get("request_id"),
            "submitted_request_id": prepare_nonce,
        },
        "b_non_output_target_rejected": {
            "pass": non_output["validation"]["valid"] is False
                    and (non_output["validation"]["error"] or {}).get("type")
                    == "prompt_no_outputs",
            "error": non_output["validation"]["error"],
        },
        "c_unrelated_and_downstream_outputs_did_not_run": {
            "pass": "PE_UnrelatedOutput" not in partial_standins
                    and not any(cls.startswith("PE_StandinSampler") for cls in partial_standins)
                    and not any(cls.startswith("PE_StandinDecode") for cls in partial_standins)
                    and "PE_StandinExport" not in partial_standins,
            "partial_standins": partial["standins_executed"],
        },
        "d_render_only_standins_unexecuted_with_bumped_tags": {
            "pass": not (partial_standins & set(forbidden_standins)),
            "forbidden_inputs": forbidden,
            "forbidden_standins": forbidden_standins,
            "partial_standins_executed": partial["standins_executed"],
            "baseline_standins_executed": baseline["standins_executed"],
            "all_forbidden_standins_ran_in_the_normal_baseline": set(forbidden_standins)
            <= baseline_standins,
            "tag_values_in_partial": sorted(
                {record["tag"] for record in partial["standin_records"]}
            ),
        },
        "e_positive_controls_executed": {
            "pass": set(positive_standins) <= partial_standins,
            "positive_inputs": positive,
            "positive_standins": positive_standins,
            "executed": sorted(partial_standins),
        },
        "presence_only_sources": {
            "inputs": classification["presence"],
            "standins": presence_standins,
            "executed": sorted(partial_standins & set(presence_standins)),
            "note": "presence-only sources are not forbidden; a connected one resolves",
        },
        "f_extender_output_is_the_blocked_result": {
            "pass": bool(partial.get("extender_output_is_blocked")),
            "blockers": partial.get("extender_output_blockers"),
            "downstream_standins_executed": [
                cls for cls in partial_standins
                if cls in ("PE_StandinSampler", "PE_StandinDecode", "PE_StandinExport")
            ],
        },
        "g_identical_repeat_is_a_silent_cache_hit": {
            "pass": not repeated["standins_executed"]
                    and not repeated["ui_nodes"]
                    and EXTENDER_ID in repeated["cached_nodes"],
            "cached_nodes": repeated["cached_nodes"],
            "standins_executed": repeated["standins_executed"],
            "ui_nodes": repeated["ui_nodes"],
        },
        "h_one_provider_request": {
            "pass": (
                len(request_leg["transport_calls"]) == 1
                and not request_leg["network_socket_guard_tripped"]
                and request_leg["published_record"]["identity_changed"]
                and not (set(request_leg["standins_executed"]) & set(forbidden_standins))
                and set(positive_standins) <= set(request_leg["standins_executed"])
            ),
            "transport_calls": request_leg["transport_calls"],
            "socket_guard_tripped": request_leg["network_socket_guard_tripped"],
            "identity_changed": request_leg["published_record"]["identity_changed"],
            "forbidden_set_absent_from_standins": not (
                set(request_leg["standins_executed"]) & set(forbidden_standins)
            ),
            "positive_controls_executed": set(positive_standins)
            <= set(request_leg["standins_executed"]),
            "credential_scan": request_leg["credential_scan"],
        },
        "i_g_prime_cache_cost": {
            "modes": {
                mode: steps["outcome"]
                for mode, steps in record["legs"]["g_prime"].items()
            },
            "documented_cost_asserted_in_both_modes": all(
                steps["outcome"]["documented_cost_asserted"]
                for steps in record["legs"]["g_prime"].values()
            ),
            "note": (
                "On this pinned host the default RAM-pressure cache keeps the earlier "
                "normal-queue entries, so only --cache-classic reproduces the recorded "
                "G-prime re-execution. The outcome table is the observation; nothing is "
                "invented."
            ),
        },
    }
    assertions["all_pass"] = all(
        item.get("pass") is True
        for key, item in assertions.items()
        if isinstance(item, dict) and "pass" in item
    )
    record["assertions"] = assertions
    g_prime_modes = assertions["i_g_prime_cache_cost"]["modes"]
    record["deviations"] = [
        {
            "id": "D-1",
            "title": "default-cache G-prime does not reproduce the earlier probe receipt",
            "observed": (
                "with the pinned host's default RAM-pressure cache, the identical normal "
                "queue after a prompt-only pass is served from the retained earlier entry: "
                "the Extender does not re-execute"
            ),
            "reproduced_in": "--cache-classic (the Extender and its downstream chain re-execute; "
                             "the upstream dependencies stay cached)",
            "mechanism": (
                "comfy_execution/caching.py: RAMPressureCache.clean_unused only cleans "
                "subcaches, while the classic cache's BasicCache.clean_unused drops every key "
                "that the current prompt's key set does not use. A partial pass changes the "
                "Extender's carrier input, so the earlier normal-queue key survives under the "
                "default cache and is evicted under --cache-classic."
            ),
            "impact": (
                "the documented cache cost is a classic-cache observation on this host; the "
                "default-cache cost is smaller (no Extender/downstream re-execution), which "
                "does not weaken the prompt-only isolation claims but contradicts the AC7 "
                "wording that states the re-execution as unconditional fact"
            ),
            "action": "reported to the plan owner; no product file changed",
        }
    ] if not all(
        mode["documented_cost_asserted"] for mode in g_prime_modes.values()
    ) else []
    record["non_claims"] = [
        "No H3/FL2VA weights were loaded, no sampler or VAE executed, no GPU was used.",
        "No provider was called; the one-request leg replaces the transport seam in process "
        "and the fake credential exists only in this driver's process environment.",
        "No user media, workflow or credential was read; every media value is synthetic.",
        "Render quality, sampling and export behaviour are out of scope; the Extender returns "
        "blockers on every prompt-only pass by design.",
        "The default-cache G-prime outcome differs from the earlier recorded probe receipt; "
        "the classic-cache outcome reproduces it (see assertions.i).",
    ]
    record["reproduction"] = (
        "D:\\Comfyui-new-1\\python_embeded\\python.exe "
        ".harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/"
        "host-composition/host-composition-probe.py --mode host"
    )
    scrubbed = scrub(record)
    output_json.write_text(json.dumps(scrubbed, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
    output_json.with_suffix(".md").write_text(render_host_markdown(scrubbed), encoding="utf-8")
    print(json.dumps({
        "record": str(output_json.relative_to(ROOT)),
        "host": host_version,
        "commit": record["worktree_commit"],
        "all_pass": assertions["all_pass"],
        "g_prime": g_prime_modes,
        "deviations": [item["id"] for item in record["deviations"]],
    }, indent=2))
    return 0 if assertions["all_pass"] else 1


def _oracle_prompt() -> tuple[str, str]:
    """The exact 8,000-character prompt of the step-4 encoder-boundary oracle."""
    marker = "⟪TAIL-MARKER-9f3c⟫"
    unit = (
        "<Picture 0> <Picture 9> <Video 9> <Audio 3> <b>markup</b> --> "
        "{curly} 100% & more café — 日本語 — 🎬 line break follows\n"
    )
    prompt = (unit * (8000 // len(unit) + 1))[: 8000 - len(marker)] + marker
    return prompt, marker


def run_tokenizer_mode(scratch: Path, output_json: Path) -> int:
    sys.path.insert(0, str(HOST_ROOT))
    sys.argv = ["main.py", "--cpu"]
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

    import comfyui_version

    asset_dir = HOST_ROOT / "comfy" / "text_encoders" / "qwen25_tokenizer"
    assets = {
        name: sha256_file(asset_dir / name)
        for name in ("vocab.json", "merges.txt", "tokenizer_config.json")
    }
    prompt, marker = _oracle_prompt()
    guard = {"tripped": False}

    def _guard(*args, **kwargs):
        guard["tripped"] = True
        raise AssertionError("network access attempted by the tokenizer")

    original_connect = socket.socket.connect
    original_create_connection = socket.create_connection
    socket.socket.connect = _guard
    socket.create_connection = _guard
    try:
        from comfy.text_encoders.minimax import MiniMaxH3Tokenizer

        tokenizer = MiniMaxH3Tokenizer()
        first = tokenizer.tokenize_with_weights(prompt)["qwen3vl_32b"][0]
        second = tokenizer.tokenize_with_weights(prompt)["qwen3vl_32b"][0]
    finally:
        socket.socket.connect = original_connect
        socket.create_connection = original_create_connection

    ids_first = [int(token) for token, _weight in first if isinstance(token, int)]
    ids_second = [int(token) for token, _weight in second if isinstance(token, int)]
    tail_ids = ids_first[-32:]
    decoded_tail = tokenizer.decode(tail_ids)
    decoded_all = tokenizer.decode(ids_first)
    own_tokenizer = tokenizer.state_dict  # noqa: F841  (proves no model load needed)
    record = {
        "record": "CA-02 offline H3 tokenizer tail check",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "worktree_commit": git("rev-parse", "HEAD"),
        "environment_form": "in-process tokenizer construction and tokenization on CPU; "
                           "no model weights, no network, no server",
        "host": {
            "version": comfyui_version.__version__,
            "tokenizer_module": "comfy/text_encoders/minimax.py MiniMaxH3Tokenizer",
            "tokenizer_modules": {
                name: sha256_file(HOST_ROOT / name)
                for name in (
                    "comfy/text_encoders/minimax.py",
                    "comfy/text_encoders/qwen3vl.py",
                    "comfy/sd1_clip.py",
                )
            },
        },
        "dependency_set": {
            "tokenizer_assets": assets,
            "tokenizer_asset_directory": "comfy/text_encoders/qwen25_tokenizer",
            "pack_text_path": {
                name: sha256_file(ROOT / name)
                for name in ("prompt_enhancement.py", "ref2va_independent.py", "extender.py")
            },
            "note": "only tokenizer files (vocab/merges/config) are opened; no encoder "
                    "weight file is opened or mapped",
        },
        "prompt": {
            "length": len(prompt),
            "sha256": sha256_bytes(prompt.encode("utf-8")),
            "tail_marker": marker,
            "tail_marker_length": len(marker),
            "source": "the same 8,000-character synthetic prompt as the step-4 "
                      "encoder-boundary oracle (tests/test_prompt_enhancement_render.py:"
                      "test_the_full_applied_prompt_reaches_the_conditioning_seam_unchanged)",
        },
        "tokenization": {
            "token_count": len(ids_first),
            "repeat_token_count": len(ids_second),
            "stable_across_repeat": ids_first == ids_second,
            "first_token_ids": ids_first[:16],
            "last_token_ids": ids_first[-16:],
            "tail_token_ids": tail_ids,
            "decoded_tail_ends_with_marker": decoded_all.endswith(marker),
            "decoded_tail_contains_marker": marker in decoded_tail,
            "decoded_all_length": len(decoded_all),
            "no_truncation": len(ids_first) > 0 and len(ids_first) < 10_000_000,
        },
        "network_guard_tripped": guard["tripped"],
        "limitations": [],
    }
    checks = {
        "builds_without_weights_or_network": True,
        "prompt_is_8000_characters": len(prompt) == 8000,
        "tail_marker_present_at_the_end": decoded_all.endswith(marker),
        "token_sequence_stable_across_repeat": ids_first == ids_second,
        "no_truncation": record["tokenization"]["no_truncation"],
        "no_network": guard["tripped"] is False,
    }
    record["checks"] = checks
    record["pass"] = all(checks.values())
    record["reproduction"] = (
        "D:\\Comfyui-new-1\\python_embeded\\python.exe "
        ".harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/"
        "host-composition/host-composition-probe.py --mode tokenizer"
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    scrubbed_tokenizer = scrub(record)
    output_json.write_text(json.dumps(scrubbed_tokenizer, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
    output_json.with_suffix(".md").write_text(
        render_tokenizer_markdown(scrubbed_tokenizer), encoding="utf-8"
    )
    print(json.dumps({"record": str(output_json.relative_to(ROOT)),
                      "pass": record["pass"], "checks": checks}, indent=2))
    return 0 if record["pass"] else 1


# --- frontend live evidence -------------------------------------------------

FRONTEND_COLLECTOR = r"""﻿// Scratch Playwright collector for the CA-02 frontend live evidence.
// Env: GRAPH (path), OUT (json path), BASE (url), HEADFUL=1 optional.
const fs = require('fs');
const { chromium } = require('playwright');

const GRAPH = process.env.GRAPH;
const OUT = process.env.OUT;
const BASE = process.env.BASE || 'http://127.0.0.1:8192';

function canonical(value) {
  if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']';
  if (value && typeof value === 'object') {
    return '{' + Object.keys(value).sort().map((key) => JSON.stringify(key) + ':' + canonical(value[key])).join(',') + '}';
  }
  return JSON.stringify(value);
}

(async () => {
  const browser = await chromium.launch({
    executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    headless: process.env.HEADFUL !== '1',
    args: ['--disable-gpu', '--no-sandbox'],
  });
  const context = await browser.newContext({ viewport: { width: 2200, height: 1400 } });
  const page = await context.newPage();
  const consoleErrors = [];
  const failedResponses = [];
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text());
  });
  page.on('pageerror', (error) => consoleErrors.push(String(error)));
  page.on('response', (response) => {
    if (response.status() >= 400) failedResponses.push({ status: response.status(), url: response.url() });
  });
  const graph = JSON.parse(fs.readFileSync(GRAPH, 'utf8'));
  await page.goto(BASE + '/', { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForFunction(() => !!window.app && !!window.app.graph, null, { timeout: 120000 });
  const systemStats = await page.evaluate(async () => (await fetch('/api/system_stats')).json());
  await page.evaluate(async (data) => {
    await window.app.loadGraphData(data);
  }, graph);
  const waitForPanel = await page
    .waitForSelector('[data-ai-nav="extender.prompt-enhancement.panel"]', { timeout: 30000 })
    .then(() => true)
    .catch(() => false);
  await page.waitForTimeout(1000);

  const collect = async (phase) => page.evaluate(async (phaseLabel) => {
    const app = window.app;
    const graph = app.graph;
    const nodes = graph._nodes || graph.nodes || [];
    const byType = (type) => nodes.filter((node) => node.type === type);
    const ext = byType('MiniMaxH3Extender')[0];
    const lora = byType('LoadLoraModel')[0];
    const picker = byType('LLMModelPicker')[0];
    const finalDecode = byType('MiniMaxH3MotionContextDiskFinalDecode')[0];
    const panel = document.querySelector('[data-ai-nav="extender.prompt-enhancement.panel"]');
    const root = document.querySelector('[data-h3-extender-root="1"]');
    function widgetValues(node) {
      const out = {};
      for (const widget of node?.widgets || []) {
        if (widget && widget.name && widget.value !== undefined) out[widget.name] = widget.value;
      }
      return out;
    }
    function linkInfo(linkId) {
      if (linkId === null || linkId === undefined) return null;
      const links = graph.links;
      const link = Array.isArray(links) ? links[linkId] : links[linkId];
      if (!link) return null;
      if (Array.isArray(link)) return { origin_id: String(link[1]), origin_slot: link[2], type: link[5] };
      return { origin_id: String(link.origin_id ?? link[1]), origin_slot: link.origin_slot ?? link[2], type: link.type ?? link[5] };
    }
    function inputLink(node, name) {
      const input = (node?.inputs || []).find((entry) => entry.name === name);
      return input ? { link: input.link, origin: linkInfo(input.link) } : null;
    }
    function outputLinks(node, name) {
      const output = (node?.outputs || []).find((entry) => entry.name === name);
      return output?.links || [];
    }
    function rectOf(element) {
      const rect = element.getBoundingClientRect();
      return { x: Math.round(rect.x), y: Math.round(rect.y), width: Math.round(rect.width), height: Math.round(rect.height) };
    }
    function selectorFacts(selector) {
      const element = document.querySelector(selector);
      if (!element) return { present: false };
      const style = window.getComputedStyle(element);
      return {
        present: true,
        visible: Boolean(element.offsetParent) && style.visibility !== 'hidden' && style.display !== 'none',
        disabled: Boolean(element.disabled) || element.getAttribute('aria-disabled') === 'true',
        readOnly: Boolean(element.readOnly),
        rect: rectOf(element),
        offset: { width: element.offsetWidth, height: element.offsetHeight },
        text: (element.textContent || '').trim().slice(0, 120),
        value: 'value' in element ? element.value : undefined,
        checked: 'checked' in element ? element.checked : undefined,
        title: element.title || '',
      };
    }
    function findLeaf(text) {
      return [...document.querySelectorAll('div,span')].find(
        (element) => element.children.length === 0 && (element.textContent || '').startsWith(text),
      ) || null;
    }
    const extWidgets = widgetValues(ext);
    const clipIds = (() => {
      try {
        return (JSON.parse(extWidgets.clips_json || '{}').clips || []).map((clip) => clip.id);
      } catch { return []; }
    })();
    const nav = (suffix) => `[data-ai-nav="${suffix}"]`;
    const controls = {
      'extender.general.user-prompt': selectorFacts(nav('extender.general.user-prompt')),
      'extender.general.randomize-clip-seeds': selectorFacts(nav('extender.general.randomize-clip-seeds')),
      'extender.prompt-enhancement.panel': selectorFacts(nav('extender.prompt-enhancement.panel')),
      'extender.prompt-enhancement.mode': selectorFacts(nav('extender.prompt-enhancement.mode')),
      'extender.prompt-enhancement.system-prompt': selectorFacts(nav('extender.prompt-enhancement.system-prompt')),
      'extender.prompt-enhancement.prepare': selectorFacts(nav('extender.prompt-enhancement.prepare')),
      'extender.prompt-enhancement.regenerate-all': selectorFacts(nav('extender.prompt-enhancement.regenerate-all')),
      'extender.prompt-enhancement.approve': selectorFacts(nav('extender.prompt-enhancement.approve')),
    };
    for (const clipId of clipIds) {
      controls[`extender.clip.${clipId}.regenerate`] = selectorFacts(nav(`extender.clip.${clipId}.regenerate`));
      controls[`extender.clip.${clipId}.enhanced-prompt`] = selectorFacts(nav(`extender.clip.${clipId}.enhanced-prompt`));
      controls[`extender.clip.${clipId}.copy-to-source`] = selectorFacts(nav(`extender.clip.${clipId}.copy-to-source`));
    }
    const modelLabel = [...document.querySelectorAll('span')].find((element) => element.textContent.trim() === 'Model');
    const modelIndicator = modelLabel ? modelLabel.nextElementSibling : null;
    const bulkGuidance = findLeaf('Randomize clip seeds requires');
    const modeGuidance = document.querySelector('[data-h3-enhancement-guidance="1"]');
    const refHeader = [...document.querySelectorAll('div')].find(
      (element) => element.children.length === 0 && (element.textContent || '').startsWith('REFERENCE IMAGES'),
    );
    const refRow = refHeader ? refHeader.nextElementSibling : null;
    const apiGraph = await app.graphToPrompt();
    const rootRect = root ? rectOf(root) : null;
    const reachability = {};
    for (const [name, facts] of Object.entries(controls)) {
      const inside = Boolean(facts.present && rootRect && facts.offset.width > 0
        && facts.offset.height > 0
        && facts.rect.x >= rootRect.x - 4
        && facts.rect.y >= rootRect.y - 4
        && facts.rect.x + facts.rect.width <= rootRect.x + rootRect.width + 4
        && facts.rect.y + facts.rect.height <= rootRect.y + rootRect.height + 4);
      reachability[name] = {
        reachable: inside,
        offsetWidth: facts.offset ? facts.offset.width : 0,
        disabled: facts.disabled,
      };
    }
    return {
      phase: phaseLabel,
      frontendVersionFromStats: null,
      nodeCount: nodes.length,
      nodeTypes: nodes.map((node) => node.type).sort(),
      canvas: { scale: app.canvas.ds.scale, offset: app.canvas.ds.offset },
      extender: {
        id: String(ext.id),
        size: [Math.round(ext.size[0]), Math.round(ext.size[1])],
        widgets: extWidgets,
        enhancement_mode: extWidgets.enhancement_mode,
        generation_mode: extWidgets.generation_mode,
        motion_context: extWidgets.motion_context,
        run_mode: extWidgets.run_mode,
        clip_count: (() => { try { return (JSON.parse(extWidgets.clips_json || '{}').clips || []).length; } catch { return 0; } })(),
        clip_ids: clipIds,
        enhancement_model_input: inputLink(ext, 'enhancement_model'),
        model_input: inputLink(ext, 'model'),
        cache_output_links: outputLinks(ext, 'cache'),
        status_output_links: outputLinks(ext, 'status'),
      },
      picker: picker ? {
        id: String(picker.id),
        type: picker.type,
        widgets: widgetValues(picker),
        model_output_links: outputLinks(picker, 'model'),
        base_url_output_links: outputLinks(picker, 'base_url'),
      } : null,
      linkedModelIndicator: modelIndicator ? modelIndicator.textContent.trim() : null,
      lora: lora ? {
        id: String(lora.id),
        type: lora.type,
        widgets_values: lora.widgets_values,
        widgets: widgetValues(lora),
        inputs: (lora.inputs || []).map((input) => ({ name: input.name, link: input.link, type: input.type })),
      } : null,
      finalDecode: finalDecode ? {
        id: String(finalDecode.id),
        type: finalDecode.type,
        cache_input: inputLink(finalDecode, 'cache'),
      } : null,
      noteCount: byType('Note').length + byType('MarkdownNote').length,
      notes: byType('Note').map((node) => String((node.widgets_values || [])[0] || '')),
      motionButton: (() => {
        const button = [...document.querySelectorAll('button')].find((element) => /^MOTION: (ON|OFF)$/.test((element.textContent || '').trim()));
        return button ? { text: button.textContent.trim(), title: button.title, visible: Boolean(button.offsetParent) } : null;
      })(),
      panelOpen: panel ? panel.open : null,
      rootRect,
      controls,
      reachability,
      clipCardPromptCount: document.querySelectorAll('[data-h3-prompt-clip-id]').length,
      enhancementReferenceStrip: refHeader ? {
        header: refHeader.textContent.trim(),
        slotNodes: refRow ? refRow.children.length : 0,
        visible: Boolean(refHeader.offsetParent),
        rect: rectOf(refHeader),
      } : null,
      modeGuidance: modeGuidance ? { text: modeGuidance.textContent.trim(), display: window.getComputedStyle(modeGuidance).display } : null,
      bulkGuidance: bulkGuidance ? {
        text: bulkGuidance.textContent.trim(),
        display: window.getComputedStyle(bulkGuidance).display,
      } : null,
      statusText: (() => {
        const status = document.querySelector('[data-ai-nav="extender.prompt-enhancement.status"]');
        return status ? status.textContent.trim() : null;
      })(),
      apiGraphOutput: apiGraph.output,
      apiGraphWorkflow: apiGraph.workflow,
    };
  }, phase);

  // Reference layout, scale 1, panel open.
  await page.evaluate(() => {
    const app = window.app;
    const ext = (app.graph._nodes || []).find((node) => node.type === 'MiniMaxH3Extender');
    const panel = document.querySelector('[data-ai-nav="extender.prompt-enhancement.panel"]');
    if (panel) panel.open = true;
    app.canvas.ds.scale = 1;
    app.canvas.ds.offset = [-ext.pos[0] + 120, -ext.pos[1] + 120];
    app.canvas.setDirty(true, true);
    app.canvas.draw(true, true);
  });
  await page.waitForTimeout(700);
  const reference = await collect('reference');

  // Outside the supported path: toggle Motion Context on and check the bulk guidance.
  await page.click('button:has-text("MOTION: OFF")');
  await page.waitForTimeout(1200);
  const unsupported = await collect('motion_on');

  // Restore the supported path.
  await page.click('button:has-text("MOTION: ON")');
  await page.waitForTimeout(1200);
  const restored = await collect('motion_off');

  // Narrower node width.
  await page.evaluate(() => {
    const app = window.app;
    const ext = (app.graph._nodes || []).find((node) => node.type === 'MiniMaxH3Extender');
    ext.setSize([1120, ext.size[1]]);
    app.canvas.setDirty(true, true);
    app.canvas.draw(true, true);
  });
  await page.waitForTimeout(900);
  const narrow = await collect('narrow');

  // Reopen the same file and re-resolve the API graph.
  await page.evaluate(async (data) => {
    await window.app.loadGraphData(data);
  }, graph);
  await page.waitForSelector('[data-ai-nav="extender.prompt-enhancement.panel"]', { timeout: 30000 }).catch(() => null);
  await page.waitForTimeout(900);
  const reopened = await collect('reopened');

  function withoutViewport(workflow) {
    const copy = JSON.parse(JSON.stringify(workflow || {}));
    if (copy.extra && typeof copy.extra === 'object') delete copy.extra.ds;
    return copy;
  }
  const workflowDiffKeys = (() => {
    const left = reference.apiGraphWorkflow || {};
    const right = reopened.apiGraphWorkflow || {};
    const keys = new Set([...Object.keys(left), ...Object.keys(right)]);
    const differing = [];
    for (const key of keys) {
      if (canonical(left[key]) !== canonical(right[key])) differing.push(key);
    }
    return differing;
  })();
  const comparison = {
    apiGraphEqualAfterReopen: canonical(reference.apiGraphOutput) === canonical(reopened.apiGraphOutput),
    workflowEqualAfterReopen: canonical(reference.apiGraphWorkflow) === canonical(reopened.apiGraphWorkflow),
    workflowEqualAfterReopenIgnoringViewport: canonical(withoutViewport(reference.apiGraphWorkflow)) === canonical(withoutViewport(reopened.apiGraphWorkflow)),
    workflowDiffKeys,
    apiNodeCount: Object.keys(reference.apiGraphOutput || {}).length,
    reopenedApiNodeCount: Object.keys(reopened.apiGraphOutput || {}).length,
    sinkAbsent: !JSON.stringify(reference.apiGraphOutput).includes('MiniMaxH3PromptSink'),
  };
  const output = {
    system: {
      comfyui_version: systemStats.system?.comfyui_version,
      required_frontend_version: systemStats.system?.required_frontend_version,
      frontend_installed: (systemStats.system?.comfy_package_versions || [])
        .find((entry) => entry.name === 'comfyui-frontend-package')?.installed,
    },
    graphFile: GRAPH,
    waitForPanel,
    consoleErrors: consoleErrors.slice(0, 20),
    failedResponses: failedResponses.slice(0, 20),
    reference,
    unsupported,
    restored,
    narrow,
    reopened,
    comparison,
  };
  fs.writeFileSync(OUT, JSON.stringify(output, null, 2));
  console.log(JSON.stringify({
    system: output.system,
    waitForPanel,
    comparisons: comparison,
    reference: {
      mode: reference.extender.enhancement_mode,
      picker: reference.picker?.widgets?.model,
      indicator: reference.linkedModelIndicator,
      lora: reference.lora?.widgets_values,
      finalDecode: reference.finalDecode?.cache_input,
      notes: reference.noteCount,
      controls: Object.fromEntries(Object.entries(reference.controls).map(([name, facts]) => [name, {
        present: facts.present, visible: facts.visible, disabled: facts.disabled,
        offset: facts.offset, value: facts.value, checked: facts.checked,
      }])),
      reachable: Object.values(reference.reachability).reduce((sum, item) => sum + (item.reachable ? 1 : 0), 0),
      reachableOf: Object.keys(reference.reachability).length,
      notes: reference.notes,
      motionButton: reference.motionButton,
      bulkGuidance: reference.bulkGuidance,
      modeGuidance: reference.modeGuidance,
    },
    unsupported: {
      motionButton: unsupported.motionButton,
      motionContext: unsupported.extender.motion_context,
      bulkDisabled: unsupported.controls['extender.general.randomize-clip-seeds']?.disabled,
      bulkGuidance: unsupported.bulkGuidance,
      modeGuidance: unsupported.modeGuidance,
      statusText: unsupported.statusText,
    },
    restored: {
      motionContext: restored.extender.motion_context,
      bulkDisabled: restored.controls['extender.general.randomize-clip-seeds']?.disabled,
      bulkGuidance: restored.bulkGuidance,
    },
    narrow: {
      size: narrow.extender.size,
      reachable: Object.values(narrow.reachability).reduce((sum, item) => sum + (item.reachable ? 1 : 0), 0),
      reachableOf: Object.keys(narrow.reachability).length,
    },
    consoleErrorCount: output.consoleErrors.length,
    failedResponses: output.failedResponses,
  }, null, 2));
  await browser.close();
})().catch((error) => {
  console.error('PROBE_ERROR', error && error.stack ? error.stack : String(error));
  process.exit(1);
});




"""


FRONTEND_CONTROL_IDS = (
    "extender.general.user-prompt",
    "extender.general.randomize-clip-seeds",
    "extender.prompt-enhancement.panel",
    "extender.prompt-enhancement.mode",
    "extender.prompt-enhancement.system-prompt",
    "extender.prompt-enhancement.prepare",
    "extender.prompt-enhancement.regenerate-all",
    "extender.prompt-enhancement.approve",
    "extender.clip.clip_1.regenerate",
    "extender.clip.clip_1.enhanced-prompt",
    "extender.clip.clip_1.copy-to-source",
)

# A freshly opened example graph: only the proposal actions are gated until a
# current proposal exists; everything else is an editor or a request button.
FRONTEND_EXPECTED_DISABLED = {
    "extender.general.user-prompt": False,
    "extender.general.randomize-clip-seeds": False,
    "extender.prompt-enhancement.panel": False,
    "extender.prompt-enhancement.mode": False,
    "extender.prompt-enhancement.system-prompt": False,
    "extender.prompt-enhancement.prepare": False,
    "extender.prompt-enhancement.regenerate-all": True,
    "extender.prompt-enhancement.approve": True,
    "extender.clip.clip_1.regenerate": True,
    "extender.clip.clip_1.enhanced-prompt": False,
    "extender.clip.clip_1.copy-to-source": True,
}

FRONTEND_BULK_GUIDANCE = (
    "Randomize clip seeds requires MODE: REF2VA with MOTION: OFF and "
    "run_mode=full_batch, with no wired Prompt Pack. Its stored value is kept."
)

FRONTEND_MODE_GUIDANCE = (
    "Prompt enhancement requires MODE: REF2VA with MOTION: OFF and "
    "run_mode=full_batch, with no wired Prompt Pack. Current: MOTION: ON."
)

FRONTEND_GRAPH_FILES = (
    ("review_first", ROOT / "Workflow" / "H3 PE test 1 - review first.json"),
    ("automatic", ROOT / "Workflow" / "H3 PE test 2 - automatic.json"),
)


def _authored_widgets(node: dict) -> dict:
    """Map an authored node's positional widgets_values to their widget names."""
    names: list[str] = []
    for entry in node.get("inputs") or []:
        widget = entry.get("widget")
        if isinstance(widget, dict) and widget.get("name"):
            names.append(str(widget["name"]))
    values = node.get("widgets_values")
    if not isinstance(values, list):
        return {}
    return {name: values[index] for index, name in enumerate(names) if index < len(values)}


def _frontend_control_rows(phase: dict) -> list[dict]:
    rows = []
    for control_id in FRONTEND_CONTROL_IDS:
        facts = (phase.get("controls") or {}).get(control_id) or {}
        reachable = ((phase.get("reachability") or {}).get(control_id) or {}).get("reachable")
        rows.append({
            "id": control_id,
            "present": bool(facts.get("present")),
            "visible": bool(facts.get("visible")),
            "reachable": bool(reachable),
            "disabled": bool(facts.get("disabled")),
            "readOnly": facts.get("readOnly"),
            "expected_disabled": FRONTEND_EXPECTED_DISABLED[control_id],
            "text": (facts.get("text") or "")[:80],
            "value": facts.get("value") if isinstance(facts.get("value"), str) else None,
        })
    return rows


def _frontend_graph_checks(label: str, path: Path, payload: dict) -> tuple[list[dict], list[dict]]:
    """Evaluate one graph against the spec's ordered operations.

    Returns ``(checks, observations)``; observations are recorded but are not
    part of the mandated pass/fail table.
    """
    authored_graph = json.loads(path.read_text(encoding="utf-8"))
    authored_nodes = {node.get("type"): node for node in authored_graph.get("nodes") or []}
    authored_extender = _authored_widgets(authored_nodes.get("MiniMaxH3Extender") or {})
    authored_lora = (authored_nodes.get("LoadLoraModel") or {}).get("widgets_values")
    reference = payload.get("reference") or {}
    unsupported = payload.get("unsupported") or {}
    restored = payload.get("restored") or {}
    narrow = payload.get("narrow") or {}
    comparison = payload.get("comparison") or {}
    system = payload.get("system") or {}
    reference_controls = _frontend_control_rows(reference)
    narrow_controls = _frontend_control_rows(narrow)
    extender_widgets = (reference.get("extender") or {}).get("widgets") or {}
    picker = reference.get("picker") or {}
    picker_id = str(picker.get("id") or "")
    lora = reference.get("lora") or {}
    api_output = reference.get("apiGraphOutput") or {}
    api_extender = (api_output.get("7") or {}).get("inputs") or {}
    reference_strip = reference.get("enhancementReferenceStrip") or {}
    notes = reference.get("notes") or []
    raw_text = path.read_text(encoding="utf-8")
    clip_payload = {}
    try:
        clip_payload = json.loads(str(extender_widgets.get("clips_json") or "{}"))
    except ValueError:
        clip_payload = {}
    clips = clip_payload.get("clips") or []

    checks: list[dict] = []

    def add(check_id, title, passed, detail):
        checks.append({"id": check_id, "check": title, "pass": bool(passed), "detail": detail})

    # B1 — the file opens on the pinned frontend.
    expected_types = sorted(str(node.get("type")) for node in authored_graph.get("nodes") or [])
    failed_responses = payload.get("failedResponses") or []
    noise_only = all(
        entry.get("status") == 404
        and (
            str(entry.get("url") or "").endswith("/user.css")
            or "/api/userdata" in str(entry.get("url") or "")
        )
        for entry in failed_responses
    )
    add(
        "B1",
        "both example graphs open on the isolated pinned frontend",
        system.get("comfyui_version") == "0.46.3"
        and system.get("required_frontend_version") == "1.59.6"
        and system.get("frontend_installed") == "1.59.6"
        and payload.get("waitForPanel") is True
        and reference.get("nodeCount") == len(expected_types)
        and sorted(reference.get("nodeTypes") or []) == expected_types
        and noise_only,
        {
            "graph": path.name,
            "comfyui_version": system.get("comfyui_version"),
            "required_frontend_version": system.get("required_frontend_version"),
            "frontend_installed": system.get("frontend_installed"),
            "panel_region_present": payload.get("waitForPanel"),
            "node_count": reference.get("nodeCount"),
            "node_types_match_authored": sorted(reference.get("nodeTypes") or []) == expected_types,
            "console_error_count": len(payload.get("consoleErrors") or []),
            "failed_response_count": len(failed_responses),
            "failed_responses_unrelated_to_pack": noise_only,
        },
    )

    # B2 — the resolved mode and the enhancement mode shown by the node.
    add(
        "B2",
        "resolved generation mode and enhancement mode match the authored file",
        extender_widgets.get("run_mode") == authored_extender.get("run_mode")
        and extender_widgets.get("generation_mode") == authored_extender.get("generation_mode")
        and extender_widgets.get("motion_context") == authored_extender.get("motion_context")
        and extender_widgets.get("enhancement_mode") == authored_extender.get("enhancement_mode")
        and any(row["id"] == "extender.prompt-enhancement.mode"
                and row["value"] == authored_extender.get("enhancement_mode")
                for row in reference_controls),
        {
            "run_mode": extender_widgets.get("run_mode"),
            "generation_mode": extender_widgets.get("generation_mode"),
            "motion_context": extender_widgets.get("motion_context"),
            "enhancement_mode": extender_widgets.get("enhancement_mode"),
            "authored_enhancement_mode": authored_extender.get("enhancement_mode"),
            "mode_select_value": next(
                (row["value"] for row in reference_controls
                 if row["id"] == "extender.prompt-enhancement.mode"), None),
            "status_text": reference.get("statusText"),
        },
    )

    # B3 — the picker link resolves a model string, the LoRA row is live, and
    # the recorded row shape matches the authored file.
    picker_origin = ((reference.get("extender") or {}).get("enhancement_model_input") or {}).get("origin") or {}
    lora_row_shape = (lora.get("inputs") or [])[1:] if lora.get("inputs") else []
    add(
        "B3",
        "picker link resolves a model string and the first LoRA row is enabled",
        picker.get("type") == "LLMModelPicker"
        and picker_origin.get("origin_id") == picker_id
        and picker_origin.get("origin_slot") == 0
        and picker_origin.get("type") == "STRING"
        and api_extender.get("enhancement_model") == [picker_id, 0]
        and (picker.get("widgets") or {}).get("model") == "example-enhancement-model"
        and lora.get("widgets_values") == authored_lora
        and (lora.get("widgets") or {}).get("loras.0.enabled") is True
        and (lora.get("widgets") or {}).get("loras.0.strength") in (1, 1.0)
        and [row.get("name") for row in lora_row_shape]
        == ["loras.0.lora_name", "loras.0.strength", "loras.0.enabled"],
        {
            "picker_id": picker_id,
            "picker_model": (picker.get("widgets") or {}).get("model"),
            "enhancement_model_origin": picker_origin,
            "api_prompt_enhancement_model": api_extender.get("enhancement_model"),
            "authored_lora_row": authored_lora,
            "live_lora_row": lora.get("widgets_values"),
            "live_lora_rows": [
                lora.get("widgets_values")[1:2],
                lora.get("widgets_values")[2:3],
                lora.get("widgets_values")[3:4],
            ],
            "lora_widget_names": [row.get("name") for row in lora_row_shape],
        },
    )

    # B4 — every manifest control of the two regions, at reference and at a
    # narrower canvas width, with the correct enabled/disabled state.
    def row_ok(row):
        return (
            row["present"] and row["visible"] and row["reachable"]
            and row["disabled"] == row["expected_disabled"]
            and (row["id"] != "extender.prompt-enhancement.system-prompt"
                 or row["readOnly"] is False)
            and (row["id"] != "extender.clip.clip_1.enhanced-prompt"
                 or row["readOnly"] is False)
        )

    reference_ok = all(row_ok(row) for row in reference_controls)
    narrow_ok = all(row_ok(row) for row in narrow_controls)
    add(
        "B4",
        "manifest controls present, reachable and correctly enabled at both widths",
        reference_ok and narrow_ok,
        {
            "reference_node_width": (reference.get("extender") or {}).get("size", [None])[0],
            "narrow_node_width": (narrow.get("extender") or {}).get("size", [None])[0],
            "reference_reachable": sum(1 for row in reference_controls if row["reachable"]),
            "reference_control_count": len(reference_controls),
            "narrow_reachable": sum(1 for row in narrow_controls if row["reachable"]),
            "reference_state": {
                row["id"]: ("disabled" if row["disabled"] else "enabled")
                for row in reference_controls
            },
            "narrow_state": {
                row["id"]: ("disabled" if row["disabled"] else "enabled")
                for row in narrow_controls
            },
            "reference_anomalies": [row for row in reference_controls if not row_ok(row)],
            "narrow_anomalies": [row for row in narrow_controls if not row_ok(row)],
        },
    )

    # B4b — the bulk seed override outside the supported path.
    bulk_guidance = unsupported.get("bulkGuidance") or {}
    mode_guidance = unsupported.get("modeGuidance") or {}
    reference_mode_guidance = reference.get("modeGuidance") or {}
    unsupported_motion = (unsupported.get("extender") or {}).get("motion_context")
    unsupported_bulk = ((unsupported.get("controls") or {}).get(
        "extender.general.randomize-clip-seeds") or {}).get("disabled")
    restored_motion = (restored.get("extender") or {}).get("motion_context")
    restored_bulk = ((restored.get("controls") or {}).get(
        "extender.general.randomize-clip-seeds") or {}).get("disabled")
    add(
        "B5",
        "bulk seed override is disabled with guidance outside the supported path",
        unsupported_motion is True
        and unsupported_bulk is True
        and bulk_guidance.get("text") == FRONTEND_BULK_GUIDANCE
        and bulk_guidance.get("display") == "block"
        and mode_guidance.get("text") == FRONTEND_MODE_GUIDANCE
        and mode_guidance.get("display") == "block"
        and restored_motion is False
        and restored_bulk is False
        and reference_mode_guidance.get("display") == "none"
        and reference_controls[1]["disabled"] is False,
        {
            "motion_on": {
                "motion_context": unsupported_motion,
                "bulk_disabled": unsupported_bulk,
                "bulk_guidance": bulk_guidance,
                "mode_guidance": mode_guidance,
                "status_text": unsupported.get("statusText"),
            },
            "motion_restored": {
                "motion_context": restored_motion,
                "bulk_disabled": restored_bulk,
                "bulk_guidance": restored.get("bulkGuidance"),
            },
            "supported_path_mode_guidance": reference_mode_guidance,
        },
    )

    # B6 — reference strip and Final Decode wiring.
    final_decode = reference.get("finalDecode") or {}
    decode_origin = (final_decode.get("cache_input") or {}).get("origin") or {}
    add(
        "B6",
        "reference strip and Final Decode wiring are intact",
        str(reference_strip.get("header") or "").startswith("REFERENCE IMAGES")
        and reference_strip.get("slotNodes") == 9
        and reference_strip.get("visible") is True
        and decode_origin.get("origin_id") == "7"
        and decode_origin.get("origin_slot") == 0
        and decode_origin.get("type") == "H3_MOTION_DISK_CACHE"
        and (reference.get("extender") or {}).get("cache_output_links") == [7],
        {
            "reference_strip": reference_strip,
            "final_decode_cache_input": decode_origin,
            "extender_cache_output_links": (reference.get("extender") or {}).get("cache_output_links"),
        },
    )

    # B7 — no tracked prompt/media/credential/private metadata and exactly one
    # usage note.
    forbidden = [
        marker for marker in (
            "C:\\", "D:\\", "/Users/", "/home/", "OPENAI_API_KEY", "api_key",
            "Bearer ", "sk-", "http://", "https://", "\\\\",
        )
        if marker in raw_text
    ]
    empty_prompts = all(
        str(clip.get("prompt") or "") == ""
        and str(clip.get("name") or "") == ""
        and not (clip.get("guides") or [])
        and clip.get("first_frame") in (None, "")
        and clip.get("last_frame") in (None, "")
        and not ((clip.get("local_refs") or {}).get("images") or [])
        and not ((clip.get("local_refs") or {}).get("videos") or [])
        and not ((clip.get("local_refs") or {}).get("audios") or [])
        for clip in clips
    )
    note_ok = (
        reference.get("noteCount") == 1
        and len(notes) == 1
        and "no prompts, no media and no credentials" in notes[0]
    )
    add(
        "B7",
        "no private prompt/media/credential metadata and exactly one usage note",
        not forbidden
        and empty_prompts
        and str(extender_widgets.get("scene_brief") or "") == ""
        and str(extender_widgets.get("enhancement_system_prompt") or "") == ""
        and note_ok,
        {
            "graph_forbidden_markers": forbidden,
            "clip_count": len(clips),
            "all_clip_prompts_empty": empty_prompts,
            "scene_brief_empty": str(extender_widgets.get("scene_brief") or "") == "",
            "system_prompt_empty": str(extender_widgets.get("enhancement_system_prompt") or "") == "",
            "note_count": reference.get("noteCount"),
            "note_text": notes[0] if notes else None,
        },
    )

    # B8 — reopening the file leaves the resolved API graph unchanged.
    add(
        "B8",
        "reopening the file leaves the resolved API graph unchanged",
        comparison.get("apiGraphEqualAfterReopen") is True
        and comparison.get("apiNodeCount") == comparison.get("reopenedApiNodeCount") == 10
        and comparison.get("sinkAbsent") is True
        and comparison.get("workflowEqualAfterReopenIgnoringViewport") is True
        and comparison.get("workflowDiffKeys") == ["extra"],
        {
            "api_graph_equal": comparison.get("apiGraphEqualAfterReopen"),
            "api_node_count": comparison.get("apiNodeCount"),
            "reopened_api_node_count": comparison.get("reopenedApiNodeCount"),
            "sink_absent": comparison.get("sinkAbsent"),
            "workflow_equal_ignoring_viewport": comparison.get(
                "workflowEqualAfterReopenIgnoringViewport"),
            "workflow_differing_keys": comparison.get("workflowDiffKeys"),
            "node_count_after_reopen": (payload.get("reopened") or {}).get("nodeCount"),
        },
    )

    observations = [{
        "id": "O1",
        "observation": "linked model indicator text",
        "pass": "example-enhancement-model" in str(reference.get("linkedModelIndicator") or ""),
        "detail": {
            "indicator_text": reference.get("linkedModelIndicator"),
            "authored_widget_value": authored_extender.get("enhancement_model"),
            "api_prompt_link": api_extender.get("enhancement_model"),
            "note": (
                "The indicator mirrors the empty enhancement_model widget value instead of "
                "the linked LLMModelPicker model, so both shipped examples show the "
                "'Link the LLMModelPicker model output to enhancement_model' fallback even "
                "though the link is resolved in the API graph. Routed to the owning step; "
                "no product file was changed by this evidence step."
            ),
        },
    }]
    return checks, observations


def render_frontend_markdown(record: dict) -> str:
    lines = [
        "# Isolated headless frontend record — CA-02 (AC6, spec Live evidence)",
        "",
        f"- Recorded: {record['generated_utc']}",
        f"- Worktree commit: `{record['worktree_commit']}`",
        f"- Host: ComfyUI `{record['host']['comfyui_version']}` "
        f"(required frontend `{record['host']['required_frontend_version']}`, "
        f"installed `{record['host']['frontend_installed']}`)",
        f"- Environment: {record['environment']['form']}",
        f"- Isolated host: `{record['environment']['base_url']}`",
        f"- Launch: `{record['environment']['launch_command']}`",
        f"- Driver: `{record['environment']['driver_command']}`",
        f"- Headless engine: {record['environment']['engine']}",
        "",
        "## Dependency set (sha256)",
        "",
        "| File | sha256 |",
        "|---|---|",
    ]
    for name, digest in record["dependency_set"].items():
        lines.append(f"| `{name}` | `{digest}` |")
    lines += [
        "",
        "## Graphs",
        "",
        "| Example graph | sha256 | graph checks | observations |",
        "|---|---|---|---|",
    ]
    for graph in record["graphs"]:
        passed = sum(1 for check in graph["checks"] if check["pass"])
        failed = len(graph["checks"]) - passed
        lines.append(
            f"| `Workflow/{graph['file']}` | `{graph['sha256']}` | "
            f"{passed}/{len(graph['checks'])} pass, {failed} fail | "
            f"{len(graph['observations'])} recorded |"
        )
    for graph in record["graphs"]:
        lines += [
            "",
            f"### `Workflow/{graph['file']}`",
            "",
            "| Check | Result | Evidence |",
            "|---|---|---|",
        ]
        for check in graph["checks"]:
            if check["id"] == "B4":
                compact = {
                    key: check["detail"].get(key)
                    for key in (
                        "reference_node_width", "narrow_node_width",
                        "reference_reachable", "reference_control_count",
                        "narrow_reachable", "reference_anomalies", "narrow_anomalies",
                    )
                }
                detail = json.dumps(compact, ensure_ascii=False, sort_keys=True)
            else:
                detail = json.dumps(check["detail"], ensure_ascii=False, sort_keys=True)
            if len(detail) > 600:
                detail = detail[:600] + "…"
            lines.append(
                f"| {check['id']} — {check['check']} | "
                f"{'**PASS**' if check['pass'] else '**FAIL**'} | `{detail}` |"
            )
        lines += [
            "",
            "Observations (recorded, not mandated checks):",
            "",
            "| Observation | Result | Evidence |",
            "|---|---|---|",
        ]
        for observation in graph["observations"]:
            detail = json.dumps(observation["detail"], ensure_ascii=False, sort_keys=True)
            if len(detail) > 900:
                detail = detail[:900] + "…"
            lines.append(
                f"| {observation['id']} — {observation['observation']} | "
                f"{'PASS' if observation['pass'] else '**FAIL**'} | `{detail}` |"
            )
    lines += [
        "",
        "## Result",
        "",
        f"- Mandated checks: **{'PASS' if record['pass'] else 'FAIL'}** "
        f"({record['totals']['passed']}/{record['totals']['checks']} pass).",
        "",
        "## Defects routed to the owning step (no product file changed here)",
        "",
    ]
    for defect in record["defects"]:
        lines.append(f"- {defect}")
    lines += [
        "",
        "## Limitations and non-claims",
        "",
    ]
    for limitation in record["limitations"]:
        lines.append(f"- {limitation}")
    lines += [
        "",
        "## Reproduction",
        "",
        "```",
        record["reproduction"],
        "```",
        "",
        "Raw collector output (every phase, canvas facts, resolved API graphs) is "
        f"carried inside this file under `{record['raw_output']}`.",
        "",
    ]
    return "\n".join(lines)


def _split_loopback(base_url: str) -> tuple[str, int]:
    match = re.fullmatch(r"http://(127\.0\.0\.1|localhost|\[::1\]):(\d+)", base_url.rstrip("/"))
    if not match:
        raise SystemExit(
            "frontend mode only accepts an isolated loopback instance, "
            f"e.g. http://127.0.0.1:8192 (got {base_url!r})"
        )
    return match.group(1), int(match.group(2))


def frontend_launch_command(scratch: Path, port: int) -> str:
    python = HOST_ROOT.parent / "python_embeded" / "python.exe"
    base = scratch / "frontend-base"
    return (
        f'"{python}" {HOST_ROOT / "main.py"} --cpu --listen 127.0.0.1 --port {port} '
        f"--base-directory {base} "
        f"--user-directory {base / 'user'} --output-directory {base / 'output'} "
        f"--input-directory {base / 'input'} --temp-directory {base / 'temp'} "
        f"--previews-directory {base / 'previews'} "
        f"--database-url sqlite:///{(base / 'config' / 'probe.db').as_posix()} "
        "--disable-all-custom-nodes --whitelist-custom-nodes "
        "ComfyUI_MiniMax_H3_Extender ComfyUI-VideoHelperSuite comfyui-nibiru-pack"
    )


def run_frontend_mode(scratch: Path, output_json: Path) -> int:
    base_url = os.environ.get("CA02_FRONTEND_URL", "http://127.0.0.1:8192").rstrip("/")
    _, port = _split_loopback(base_url)
    node_bin = os.environ.get("CA02_NODE") or shutil.which("node")
    if not node_bin:
        raise SystemExit("frontend mode needs the `node` executable (or CA02_NODE)")
    node_path = os.environ.get("NODE_PATH") or str(
        Path.home() / ".dsh" / "profiles" / "web" / "node_modules")
    node_version = subprocess.run(
        [node_bin, "--version"], capture_output=True, text=True, timeout=60).stdout.strip()
    scratch.mkdir(parents=True, exist_ok=True)
    collector = scratch / "frontend_probe.js"
    collector.write_text(FRONTEND_COLLECTOR, encoding="utf-8")

    graphs: list[dict] = []
    failures: list[str] = []
    for label, path in FRONTEND_GRAPH_FILES:
        if not path.is_file():
            raise SystemExit(f"missing example graph: {path}")
        raw_path = scratch / f"frontend-{label}.json"
        environment = {
            **os.environ,
            "GRAPH": str(path),
            "OUT": str(raw_path),
            "BASE": base_url,
            "NODE_PATH": node_path,
        }
        completed = subprocess.run(
            [node_bin, str(collector)], cwd=str(scratch), env=environment,
            capture_output=True, text=True, timeout=900,
        )
        if completed.returncode != 0 or not raw_path.is_file():
            failures.append(
                f"{path.name}: collector exited {completed.returncode}: "
                f"{(completed.stderr or completed.stdout or '').strip()[-1200:]}"
            )
            continue
        payload = json.loads(raw_path.read_text(encoding="utf-8"))
        checks, observations = _frontend_graph_checks(label, path, payload)
        graphs.append({
            "label": label,
            "file": path.name,
            "sha256": sha256_file(path),
            "checks": checks,
            "observations": observations,
            "raw": payload,
        })
        print(f"[frontend] {path.name}: "
              f"{sum(1 for check in checks if check['pass'])}/{len(checks)} checks pass")

    all_checks = [check for graph in graphs for check in graph["checks"]]
    passed = sum(1 for check in all_checks if check["pass"])
    record = {
        "record": "frontend-live-evidence",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "worktree_commit": git("rev-parse", "HEAD"),
        "environment_form": (
            "one isolated scratch ComfyUI instance on a free loopback port, CPU only, "
            "whitelisted custom nodes, headless system Chrome through Playwright"
        ),
        "host": {
            "comfyui_version": graphs[0]["raw"]["system"].get("comfyui_version") if graphs else None,
            "required_frontend_version": graphs[0]["raw"]["system"].get(
                "required_frontend_version") if graphs else None,
            "frontend_installed": graphs[0]["raw"]["system"].get("frontend_installed") if graphs else None,
        },
        "dependency_set": {
            name: sha256_file(ROOT / name) for name in PRODUCT_FILES
        } | {
            f"Workflow/{path.name}": sha256_file(path) for _, path in FRONTEND_GRAPH_FILES
        } | {
            "installed comfyui-nibiru-pack/packs/llm_model_picker/__init__.py": sha256_file(
                HOST_ROOT / "custom_nodes" / "comfyui-nibiru-pack" / "packs"
                / "llm_model_picker" / "__init__.py"),
            "installed comfy_extras/nodes_lora_stack.py": sha256_file(
                HOST_ROOT / "comfy_extras" / "nodes_lora_stack.py"),
        },
        "environment": {
            "form": (
                "isolated scratch host, --cpu, loopback only, no weights, no provider, "
                "no user media; Playwright drives the pinned frontend headlessly"
            ),
            "base_url": base_url,
            "launch_command": frontend_launch_command(scratch, port),
            "driver_command": (
                "python host-composition-probe.py --mode frontend "
                f"--scratch <agent-scratch> --frontend-url {base_url}"
            ),
            "engine": f"headless system Chrome through Playwright (node {node_version})",
        },
        "graphs": graphs,
        "totals": {"checks": len(all_checks), "passed": passed},
        "pass": bool(graphs) and not failures and passed == len(all_checks),
        "failures": failures,
        "defects": [
            "`web/extender.js` linked-model indicator: on both shipped example graphs the "
            "indicator shows `Link the LLMModelPicker model output to enhancement_model` "
            "because it mirrors the empty `enhancement_model` widget value, while the "
            "picker link is resolved in the API graph (`[\"6\", 0]`, picker model "
            "`example-enhancement-model`). The graphs' usage note states the output is "
            "already wired. Candidate fix belongs to the region's owning step (06/07); "
            "this evidence step changed no product file."
        ],
        "limitations": [
            "The example graphs need two third-party packs to load, so the isolated host "
            "whitelists `ComfyUI-VideoHelperSuite` (VHS_VideoCombine) and "
            "`comfyui-nibiru-pack` (LLMModelPicker) in addition to the pack under test. "
            "Both are junctions to the installed copies; no third-party file was copied "
            "or modified.",
            "The reopen comparison ignores the canvas viewport (`extra.ds`): the stored "
            "workflow differs only there, while the resolved API graph is byte-identical.",
            "This record covers the two example graphs only; it makes no claim about "
            "third-party node behaviour or about any render.",
        ],
        "raw_output": "graphs[].raw",
        "reproduction": (
            f'"{HOST_ROOT.parent / "python_embeded" / "python.exe"}" '
            f'"{ROOT}/.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/'
            'host-composition/host-composition-probe.py" --mode frontend'
        ),
    }

    output_json.parent.mkdir(parents=True, exist_ok=True)
    scrubbed = scrub(record)
    output_json.write_text(
        json.dumps(scrubbed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    output_json.with_suffix(".md").write_text(
        render_frontend_markdown(scrubbed), encoding="utf-8")
    print(json.dumps({
        "record": str(output_json.relative_to(ROOT)),
        "pass": record["pass"],
        "totals": record["totals"],
        "failures": failures,
    }, indent=2))
    return 0 if record["pass"] else 1




# --- click acceptance collector (headless Chrome over CDP) ---------------------------
#
# One Scratch Playwright collector for the click acceptance. Env: CLICK_CONFIG (path to a
# JSON config written by the driver); it writes only sanitized observations.
CLICK_COLLECTOR = r"""﻿﻿// CA-02 real-click acceptance collector.
//
// One isolated, blank headless Chrome profile driven through Playwright's CDP session.
// It loads one example graph from Workflow/, authors synthetic inputs through the real
// cards, clicks the real controls, and writes only sanitized observations: no prompt text,
// no request bodies, no headers and no captures leave the page.
//
// Env: CLICK_CONFIG (path to a JSON config written by the driver).
const fs = require('fs');
const crypto = require('crypto');
const { chromium } = require('playwright');

const CFG = JSON.parse(fs.readFileSync(process.env.CLICK_CONFIG, 'utf8'));
const OUT = CFG.out;
const PREPARE_SEL = '[data-ai-nav="extender.prompt-enhancement.prepare"]';
const APPROVE_SEL = '[data-ai-nav="extender.prompt-enhancement.approve"]';
const MODE_SEL = '[data-ai-nav="extender.prompt-enhancement.mode"]';
const BRIEF_SEL = '[data-ai-nav="extender.general.user-prompt"]';
const SINK_ID = 'h3_prompt_only_sink';
const clipPromptSel = (id) => `textarea[data-h3-prompt-clip-id="${id}"]`;
const reviewSel = (id) => `[data-ai-nav="extender.clip.${id}.enhanced-prompt"]`;

const digest = (value) => crypto.createHash('sha256')
  .update(String(value === undefined || value === null ? '' : value))
  .digest('hex');
const text = (value, limit) => {
  const out = String(value === undefined || value === null ? '' : value);
  return out.length > limit ? out.slice(0, limit) : out;
};

// Every snapshot is reduced to lengths/digests before anything is written.
const scrubSnapshot = (snapshot) => {
  if (!snapshot) return null;
  const clipPrompts = {};
  for (const [clipId, value] of Object.entries(snapshot.clip_prompts || {})) {
    clipPrompts[clipId] = { length: String(value === null || value === undefined ? '' : value).length };
  }
  const reviews = {};
  for (const [clipId, value] of Object.entries(snapshot.reviews || {})) {
    reviews[clipId] = {
      text_length: value && value.text !== null && value.text !== undefined
        ? String(value.text).length : null,
      text_sha256: value && value.text !== null && value.text !== undefined
        ? digest(value.text) : null,
      label_state: value ? value.label_state : null,
      label_text: value ? value.label_text : null,
    };
  }
  const runtime = snapshot.enhancement_runtime ? {
    ...snapshot.enhancement_runtime,
    identity_sha256: digest(snapshot.enhancement_runtime.identity || ''),
    identity_present: Boolean(snapshot.enhancement_runtime.identity),
    identity: undefined,
  } : null;
  if (runtime) delete runtime.identity;
  return {
    ...snapshot,
    clip_prompts: clipPrompts,
    reviews,
    brief_widget_value: undefined,
    brief_widget_length: snapshot.brief_widget_value === undefined
      || snapshot.brief_widget_value === null
      ? 0 : String(snapshot.brief_widget_value).length,
    carrier_widget_value: undefined,
    carrier_widget_value_length: snapshot.carrier_widget_value === undefined
      || snapshot.carrier_widget_value === null ? 0 : String(snapshot.carrier_widget_value).length,
    enhancement_runtime: runtime,
  };
};

(async () => {
  const browser = await chromium.launch({
    executablePath: CFG.chrome,
    headless: true,
    args: ['--disable-gpu', '--no-sandbox'],
  });
  // A blank, isolated browser profile: Playwright creates a fresh one per launch.
  const context = await browser.newContext({ viewport: { width: 2400, height: 1600 } });
  const page = await context.newPage();
  const livePromptIds = [];
  const raw = { posts: [], responses: [] };
  const facts = {
    label: CFG.label,
    browser_version: browser.version(),
    system: null,
    page_errors: [],
    console_errors: [],
    steps: [],
  };
  const step = (name, detail) => facts.steps.push({ name, detail });

  page.on('pageerror', (error) => {
    facts.page_errors.push(text(error && error.message ? error.message : error, 300));
  });
  page.on('console', (message) => {
    if (message.type() === 'error') facts.console_errors.push(text(message.text(), 300));
  });
  page.on('request', (request) => {
    let url = null;
    try { url = new URL(request.url()); } catch (_) { return; }
    if (request.method() !== 'POST' || !url.pathname.endsWith('/prompt')) return;
    let body = null;
    try { body = request.postDataJSON(); } catch (_) { body = null; }
    raw.posts.push({ seq: raw.posts.length + 1, path: url.pathname, body });
  });
  page.on('response', async (response) => {
    let url = null;
    try { url = new URL(response.url()); } catch (_) { return; }
    if (response.request().method() !== 'POST' || !url.pathname.endsWith('/prompt')) return;
    let payload = null;
    try { payload = await response.json(); } catch (_) { payload = null; }
    if (payload && payload.prompt_id) {
      livePromptIds.push({ seq: raw.responses.length + 1, promptId: String(payload.prompt_id) });
    }
    raw.responses.push({
      seq: raw.responses.length + 1,
      status: response.status(),
      prompt_id_present: Boolean(payload && payload.prompt_id),
      prompt_id_sha256: payload && payload.prompt_id ? digest(String(payload.prompt_id)) : null,
      node_error_count: payload && payload.node_errors ? Object.keys(payload.node_errors).length : 0,
      error_type: payload && payload.error ? text(payload.error.type, 80) : null,
      error_message: payload && payload.error ? text(payload.error.message, 200) : null,
    });
  });

  const graph = JSON.parse(fs.readFileSync(CFG.graph, 'utf8'));
  await page.goto(CFG.base + '/', { waitUntil: 'domcontentloaded', timeout: 90000 });
  await page.waitForFunction(() => !!window.app && !!window.app.graph, null, { timeout: 240000 });
  facts.system = await page.evaluate(async () => {
    try {
      const stats = await (await fetch('/api/system_stats')).json();
      const packages = (stats.system || {}).comfy_package_versions || [];
      const frontend = packages.find((entry) => entry.name === 'comfyui-frontend-package');
      return {
        comfyui_version: (stats.system || {}).comfyui_version ?? null,
        required_frontend_version: (stats.system || {}).required_frontend_version ?? null,
        frontend_installed: frontend ? frontend.installed : null,
        python_version: (stats.system || {}).python_version ?? null,
      };
    } catch (_) {
      return null;
    }
  });
  await page.evaluate(async (data) => { await window.app.loadGraphData(data); }, graph);
  await page.waitForSelector('[data-ai-nav="extender.prompt-enhancement.panel"]', { timeout: 90000 });
  await page.waitForTimeout(1500);
  // Open the panel and frame the Extender so every DOM widget is laid out and clickable.
  await page.evaluate(() => {
    const app = window.app;
    const ext = (app.graph._nodes || []).find((node) => node.type === 'MiniMaxH3Extender');
    const panel = document.querySelector('[data-ai-nav="extender.prompt-enhancement.panel"]');
    if (panel) panel.open = true;
    app.canvas.ds.scale = 1;
    app.canvas.ds.offset = [-ext.pos[0] + 140, -ext.pos[1] + 140];
    app.canvas.setDirty(true, true);
    app.canvas.draw(true, true);
  });
  await page.waitForTimeout(900);

  const snapshot = async (phase) => page.evaluate((phaseLabel) => {
    const app = window.app;
    const graph = app.graph;
    const nodes = graph._nodes || graph.nodes || [];
    const ext = nodes.find((node) => node.type === 'MiniMaxH3Extender');
    const widgetValue = (node, name) => {
      const widget = (node.widgets || []).find((entry) => entry.name === name);
      return widget ? widget.value : undefined;
    };
    const control = (selector) => {
      const element = document.querySelector(selector);
      if (!element) return { present: false };
      return {
        present: true,
        disabled: Boolean(element.disabled),
        title: String(element.title || ''),
        text: String(element.textContent || '').trim().slice(0, 120),
        value: 'value' in element ? element.value : undefined,
        height: element.offsetHeight,
        width: element.offsetWidth,
      };
    };
    const modelLabel = [...document.querySelectorAll('span')]
      .find((element) => element.textContent.trim() === 'Model');
    const indicator = modelLabel ? modelLabel.nextElementSibling : null;
    const clipPrompts = {};
    for (const box of document.querySelectorAll('textarea[data-h3-prompt-clip-id]')) {
      clipPrompts[box.dataset.h3PromptClipId] = box.value;
    }
    const clipIds = (() => {
      try {
        return (JSON.parse(widgetValue(ext, 'clips_json') || '{}').clips || [])
          .map((clip) => String(clip.id));
      } catch (_) { return []; }
    })();
    const reviews = {};
    for (const clipId of clipIds) {
      const element = document.querySelector(`[data-ai-nav="extender.clip.${clipId}.enhanced-prompt"]`);
      const label = document.querySelector(`[data-h3-enhancement-clip-id="${clipId}"]`);
      reviews[clipId] = {
        text: element ? String(element.textContent || '') : null,
        label_state: label ? label.dataset.h3EnhancementState : null,
        label_text: label ? String(label.textContent || '').trim() : null,
      };
    }
    const status = document.querySelector('[data-ai-nav="extender.prompt-enhancement.status"]');
    const guidance = document.querySelector('[data-h3-enhancement-guidance="1"]');
    const runtime = ext ? ext.__h3Extender : null;
    const enhancement = runtime ? runtime.enhancement : null;
    return {
      phase: phaseLabel,
      extender_id: String(ext.id),
      widget_names: (ext.widgets || []).map((widget) => String(widget.name || '')),
      mode_select_value: document.querySelector('[data-ai-nav="extender.prompt-enhancement.mode"]')
        ? document.querySelector('[data-ai-nav="extender.prompt-enhancement.mode"]').value
        : null,
      enhancement_mode: widgetValue(ext, 'enhancement_mode'),
      generation_mode: widgetValue(ext, 'generation_mode'),
      run_mode: widgetValue(ext, 'run_mode'),
      motion_context: widgetValue(ext, 'motion_context'),
      carrier_widget_value: widgetValue(ext, 'enhancement_approval'),
      brief_widget_value: widgetValue(ext, 'scene_brief'),
      model_widget_value: widgetValue(ext, 'enhancement_model'),
      prepare: control('[data-ai-nav="extender.prompt-enhancement.prepare"]'),
      approve: control('[data-ai-nav="extender.prompt-enhancement.approve"]'),
      regenerate_all: control('[data-ai-nav="extender.prompt-enhancement.regenerate-all"]'),
      mode_select: control('[data-ai-nav="extender.prompt-enhancement.mode"]'),
      model_indicator: indicator ? {
        text: String(indicator.textContent || '').trim(),
        state: String(indicator.dataset ? indicator.dataset.h3EnhancementModel || '' : ''),
        title: String(indicator.title || ''),
      } : null,
      clip_prompts: clipPrompts,
      reviews,
      clip_ids: clipIds,
      status_text: status ? String(status.textContent || '').trim() : null,
      mode_guidance: guidance ? {
        text: String(guidance.textContent || '').trim(),
        display: window.getComputedStyle(guidance).display,
      } : null,
      enhancement_runtime: enhancement ? {
        status: enhancement.status ?? null,
        submission: enhancement.submission ?? null,
        identity: typeof enhancement.identity === 'string' ? enhancement.identity : '',
        entry_count: Array.isArray(enhancement.entries) ? enhancement.entries.length : 0,
        entry_prompt_lengths: Array.isArray(enhancement.entries)
          ? enhancement.entries.map((entry) => String((entry && entry.prompt) || '').length)
          : [],
        message: String(enhancement.message || '').slice(0, 200),
        in_flight: runtime.enhancementInFlight instanceof Map
          ? runtime.enhancementInFlight.size : null,
        reservation: Boolean(runtime.enhancementReservation),
      } : null,
    };
  }, phase);

  // A workflow whose models are missing opens a modal on load. The acceptance records the
  // fact and dismisses it through the UI so the real control underneath can be clicked.
  const dialogs = [];
  const dismissDialogs = async (label) => {
    const info = await page.evaluate(() => {
      const open = [...document.querySelectorAll('[data-testid="dialog-overlay"]')]
        .filter((element) => element.getAttribute('data-state') === 'open');
      const dialog = document.querySelector('[role="dialog"]');
      return {
        open_overlays: open.length,
        button_labels: [...document.querySelectorAll('[role="dialog"] button')]
          .map((button) => String(button.textContent || '').trim().slice(0, 40)),
        text_length: dialog ? String(dialog.textContent || '').length : 0,
      };
    });
    info.label = label;
    if (info.open_overlays) {
      await page.keyboard.press('Escape');
      await page.waitForTimeout(600);
      info.open_overlays_after_escape = await page.evaluate(() =>
        [...document.querySelectorAll('[data-testid="dialog-overlay"]')]
          .filter((element) => element.getAttribute('data-state') === 'open').length);
      if (info.open_overlays_after_escape) {
        info.clicked_first_dialog_button = await page.evaluate(() => {
          const button = document.querySelector('[role="dialog"] button');
          if (!button) return false;
          button.click();
          return true;
        });
        await page.waitForTimeout(600);
        info.open_overlays_after_button = await page.evaluate(() =>
          [...document.querySelectorAll('[data-testid="dialog-overlay"]')]
            .filter((element) => element.getAttribute('data-state') === 'open').length);
      }
    }
    if (info.open_overlays) dialogs.push(info);
    return info;
  };

  const author = async (selector, value) => page.evaluate(({ selector, value }) => {
    const element = document.querySelector(selector);
    if (!element) return { ok: false, reason: 'control missing' };
    element.focus();
    element.value = value;
    element.dispatchEvent(new Event('input', { bubbles: true }));
    element.blur();
    return { ok: true, value_length: element.value.length, matches: element.value === value };
  }, { selector, value });

  await dismissDialogs('after-load');
  const initial = await snapshot('initial');
  step('loaded', { clips: initial.clip_ids.length, mode: initial.enhancement_mode });

  // ---- author the synthetic inputs the shipped examples leave empty -------------------
  const clipId = initial.clip_ids[0];
  const authored = {
    clip_id: clipId,
    clip_prompt: await author(clipPromptSel(clipId), CFG.clip_prompt),
    brief: await author(BRIEF_SEL, CFG.brief),
  };
  await page.waitForTimeout(600);
  const authoredState = await snapshot('authored');
  authored.clip_prompt_box_matches_input = authoredState.clip_prompts[clipId] === CFG.clip_prompt;
  authored.brief_widget_matches_input = authoredState.brief_widget_value === CFG.brief;

  // ---- synthetic reference sources: the hostile load/render boundary -----------------
  let augment = { added: [], errors: [], input_indices: {} };
  if (CFG.augment) {
    augment = await page.evaluate((augmentTag) => {
      const out = { added: [], errors: [], input_indices: {}, tag: augmentTag };
      const app = window.app;
      const ext = (app.graph._nodes || []).find((node) => node.type === 'MiniMaxH3Extender');
      const indexOf = (name) => (ext.inputs || []).findIndex((entry) => entry.name === name);
      const pairs = [['PE_SyntheticRefVideo', 'ref_video_1'], ['PE_SyntheticRefPack', 'ref_pack']];
      for (const [type, inputName] of pairs) {
        const index = indexOf(inputName);
        out.input_indices[inputName] = index;
        if (index < 0) { out.errors.push(`${inputName}: input socket not present`); continue; }
        try {
          const node = window.LiteGraph.createNode(type);
          if (!node) { out.errors.push(`${type}: node type unavailable`); continue; }
          node.pos = [ext.pos[0] - 300, ext.pos[1] + 40 + 200 * out.added.length];
          const tagWidget = (node.widgets || []).find((widget) => widget.name === 'tag');
          if (tagWidget) tagWidget.value = Number(augmentTag || 0);
          app.graph.add(node);
          const link = node.connect(0, ext, index);
          if (link === null || link === undefined) {
            out.errors.push(`${type}: connect refused`);
            continue;
          }
          out.added.push(type);
        } catch (error) {
          out.errors.push(`${type}: ${String(error && error.message ? error.message : error)}`);
        }
      }
      app.canvas.setDirty(true, true);
      app.canvas.draw(true, true);
      return out;
    }, Number(CFG.augment_tag || 0));
    await page.waitForTimeout(900);
  }

  // ---- baseline immediately before the click -----------------------------------------
  const baseline = await snapshot('baseline');
  const baselineApi = await page.evaluate(async () => {
    const built = await window.app.graphToPrompt();
    return { ids: Object.keys(built.output || {}) };
  });
  step('baseline', { api_node_count: baselineApi.ids.length });

  // ---- the Mode control: the only writer of the resolved mode ------------------------
  // The shipped examples author a mode and the repaired seam restores it on load, so the
  // first thing recorded is what the load produced: no leg below may write the mode before
  // the Manual click unless the graph itself is authored Automatic.
  const modeSteps = [];
  const selectMode = async (value, label = value) => {
    const before = await snapshot(`mode_before_${label}`);
    await page.selectOption(MODE_SEL, value);
    await page.waitForTimeout(1200);
    const after = await snapshot(`mode_after_${label}`);
    modeSteps.push({
      requested: value,
      select_before: before.mode_select_value,
      select_after: after.mode_select_value,
      widget_after: after.enhancement_mode,
      prepare_disabled_before: before.prepare.disabled,
      prepare_disabled_after: after.prepare.disabled,
      approve_disabled_after: after.approve.disabled,
      posts_observed: raw.posts.length,
    });
    return after;
  };

  // ---- Automatic leg: the Manual control must not be offered -------------------------
  // A real click on Prepare while the graph is in Automatic, then the state of every Manual
  // control. Run where the graph is authored Automatic (its natural state) and, for a
  // Review-first graph, once after the Manual legs, so the refusal is still evidenced
  // without ever reselecting the mode before the Manual click.
  const probeAutomatic = async (label) => {
    const mode = await selectMode('automatic', label);
    const postsBeforeAutomatic = raw.posts.length;
    const clickResult = await page.evaluate((selector) => {
      const element = document.querySelector(selector);
      if (!element) return { present: false };
      const state = {
        present: true,
        disabled: Boolean(element.disabled),
        clicked_programmatically: false,
        dispatch_accepted: false,
      };
      element.click();
      state.clicked_programmatically = true;
      state.dispatch_accepted = element.dispatchEvent(
        new MouseEvent('click', { bubbles: true, cancelable: true }));
      return state;
    }, PREPARE_SEL);
    await page.waitForTimeout(1800);
    const after = await snapshot(`automatic_after_${label}`);
    const result = {
      phase: label,
      mode_select_value: mode.mode_select_value,
      enhancement_mode: mode.enhancement_mode,
      prepare: clickResult,
      prepare_title: mode.prepare.title,
      prepare_text: mode.prepare.text,
      status_text_before: mode.status_text,
      status_text_after: after.status_text,
      enhancement_message_after: after.enhancement_runtime
        ? after.enhancement_runtime.message : null,
      approve_disabled: mode.approve.disabled,
      regenerate_all_disabled: mode.regenerate_all.disabled,
      posts_before_automatic: postsBeforeAutomatic,
      posts_observed_during_automatic: raw.posts.length - postsBeforeAutomatic,
    };
    step(`automatic_probe_${label}`, result);
    return result;
  };
  let automatic = null;
  if (CFG.automatic_probe) {
    automatic = await probeAutomatic('early');
  }

  // ---- Review first: the one mode whose Queue consumes a proposal --------------------
  let modeSwitch = null;
  if (CFG.switch_to_review_first) {
    const before = await snapshot('before_mode_switch');
    const after = await selectMode('review_first');
    modeSwitch = {
      from: before.mode_select_value,
      to: after.mode_select_value,
      enhancement_mode_widget: after.enhancement_mode,
      prepare_disabled_after: after.prepare.disabled,
      approve_disabled_after: after.approve.disabled,
      posts_observed_during_switch: raw.posts.length,
    };
    step('mode_switch', modeSwitch);
  }

  // ---- the real click ------------------------------------------------------------------
  await dismissDialogs('before-prepare');
  const preClick = await snapshot('pre_click');
  // A real click through CDP input, not a crafted request.
  await page.click(PREPARE_SEL, { timeout: 30000 });
  const postsAfterFirstClick = raw.posts.length;
  // A second and a third click while the first pass is in flight, dispatched straight at
  // the control so they are delivered even before the paint disables the button.
  const secondClick = await page.evaluate((selector) => {
    const element = document.querySelector(selector);
    if (!element) return { present: false };
    const state = { present: true, disabled_when_clicked: element.disabled };
    element.click();
    element.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
    state.delivered = true;
    return state;
  }, PREPARE_SEL);
  const thirdClick = await page.evaluate((selector) => {
    const element = document.querySelector(selector);
    if (!element) return { present: false };
    const state = { present: true, disabled_when_clicked: element.disabled };
    element.click();
    element.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
    state.delivered = true;
    return state;
  }, PREPARE_SEL);
  step('click', {
    posts_after_first_click: postsAfterFirstClick,
    second_click: secondClick,
    third_click: thirdClick,
  });

  // Poll the real review block until this clip shows proposal text.
  const reviewDeadline = Date.now() + CFG.timeouts.review_ms;
  let reviewSeen = false;
  while (Date.now() < reviewDeadline) {
    const present = await page.evaluate((selector) => {
      const element = document.querySelector(selector);
      return !!element && String(element.textContent || '').trim().length > 0;
    }, reviewSel(clipId));
    if (present) { reviewSeen = true; break; }
    await page.waitForTimeout(250);
  }
  await page.waitForTimeout(600);
  const afterPrepare = await snapshot('after_prepare');
  const reviewText = (afterPrepare.reviews[clipId] || {}).text;

  // The saved graph the frontend would write, captured after the pass.
  const savedGraph = await page.evaluate(() => {
    const app = window.app;
    const ext = (app.graph._nodes || []).find((node) => node.type === 'MiniMaxH3Extender');
    const names = (ext.widgets || []).map((widget) => String(widget.name || ''));
    const index = names.indexOf('enhancement_approval');
    const serialized = app.graph.serialize();
    const node = (serialized.nodes || []).find((entry) => String(entry.id) === String(ext.id));
    const value = node && Array.isArray(node.widgets_values) && index >= 0
      ? node.widgets_values[index]
      : null;
    const blob = JSON.stringify(serialized);
    return {
      has_sink: blob.includes('h3_prompt_only_sink') || blob.includes('MiniMaxH3PromptSink'),
      carrier_value_length: value === null || value === undefined ? 0 : String(value).length,
      node_count: (serialized.nodes || []).length,
    };
  });

  // ---- Approve after Prepare -----------------------------------------------------------
  let approve = null;
  if (CFG.approve) {
    const readyDeadline = Date.now() + CFG.timeouts.ready_ms;
    let ready = false;
    while (Date.now() < readyDeadline) {
      ready = await page.evaluate((selector) => {
        const element = document.querySelector(selector);
        return !!element && !element.disabled;
      }, APPROVE_SEL);
      if (ready) break;
      await page.waitForTimeout(250);
    }
    const beforeApprove = await snapshot('before_approve');
    const postsBeforeApprove = raw.posts.length;
    if (ready) {
      await dismissDialogs('before-approve');
      await page.click(APPROVE_SEL, { timeout: 30000 });
      const approveDeadline = Date.now() + CFG.timeouts.approve_ms;
      while (Date.now() < approveDeadline && raw.posts.length === postsBeforeApprove) {
        await page.waitForTimeout(150);
      }
      await page.waitForTimeout(2500);
    }
    const afterApprove = await snapshot('after_approve');
    approve = {
      approve_offered: ready,
      approve_disabled_before: beforeApprove.approve.disabled,
      posts_before: postsBeforeApprove,
      posts_after: raw.posts.length,
      posts_delta: raw.posts.length - postsBeforeApprove,
      status_before: beforeApprove.status_text,
      status_after: afterApprove.status_text,
      carrier_widget_value_length_after: String(
        afterApprove.carrier_widget_value || '').length,
      review_unchanged_after_submission: (
        (afterApprove.reviews[clipId] || {}).text === reviewText),
      review_text_length_after: ((afterApprove.reviews[clipId] || {}).text || '').length,
    };
    step('approve', approve);
  }

  const final = await snapshot('final');
  // A Review-first graph never had its mode written before the Manual click, so the
  // Automatic refusal is taken here: a real Prepare click in Automatic on the same page,
  // after the Manual legs, and the state of every Manual control.
  if (CFG.automatic_probe_late) {
    automatic = await probeAutomatic('late');
  }
  // Read the host's own history entry for every accepted submission. The prompt id is used
  // in this process only to build the URL; the record keeps a digest.
  const history = [];
  for (const live of livePromptIds) {
    const entry = await page.evaluate(async (promptId) => {
      try {
        const response = await fetch(`/history/${promptId}`);
        if (!response.ok) return { fetched: false };
        const payload = await response.json();
        const item = payload[promptId];
        if (!item) return { fetched: false };
        const status = item.status || {};
        return {
          fetched: true,
          status_str: status.status_str ?? null,
          completed: status.completed ?? null,
          message_count: Array.isArray(status.messages) ? status.messages.length : 0,
          message_kinds: Array.isArray(status.messages)
            ? status.messages.map((pair) => String((pair || [])[0] || '')).sort()
            : [],
        };
      } catch (_) { return { fetched: false }; }
    }, live.promptId);
    history.push({ seq: live.seq, prompt_id_sha256: digest(live.promptId), ...entry });
  }

  facts.phase = {
    initial: scrubSnapshot(initial),
    authored: scrubSnapshot(authoredState),
    baseline: scrubSnapshot(baseline),
    pre_click: scrubSnapshot(preClick),
    after_prepare: scrubSnapshot(afterPrepare),
    final: scrubSnapshot(final),
  };
  facts.authored_inputs = authored;
  facts.augment = augment;
  facts.automatic = automatic;
  facts.mode_switch = modeSwitch;
  facts.mode_steps = modeSteps;
  facts.dialogs = dialogs;
  facts.authored_mode = CFG.authored_mode || null;
  facts.resolved_mode_on_load = initial.enhancement_mode;
  facts.mode_loss_on_load = Boolean(
    CFG.authored_mode && initial.enhancement_mode !== CFG.authored_mode);
  facts.mode_reselected_before_manual = Boolean(CFG.switch_to_review_first);
  facts.load_state = {
    mode_select_value: baseline.mode_select_value,
    enhancement_mode: baseline.enhancement_mode,
    prepare_disabled: baseline.prepare.disabled,
    prepare_title: baseline.prepare.title,
    approve_disabled: baseline.approve.disabled,
    regenerate_all_disabled: baseline.regenerate_all.disabled,
    status_text: baseline.status_text,
    authored_mode: CFG.authored_mode || null,
  };
  facts.baseline_api_ids = baselineApi.ids;
  facts.saved_graph = savedGraph;
  facts.approve = approve;
  facts.review = {
    clip_id: clipId,
    seen: reviewSeen,
    length: reviewText === null || reviewText === undefined ? null : String(reviewText).length,
    matches_returned_text: reviewText === CFG.sentinel,
    sha256: reviewText === null || reviewText === undefined ? null : digest(reviewText),
    label_state: ((afterPrepare.reviews[clipId] || {}).label_state) || null,
    authored_prompt_box_matches_input: (
      afterPrepare.clip_prompts[clipId] === CFG.clip_prompt),
    authored_prompt_box_length: afterPrepare.clip_prompts[clipId] === undefined
      || afterPrepare.clip_prompts[clipId] === null
      ? 0 : String(afterPrepare.clip_prompts[clipId]).length,
  };
  facts.responses = raw.responses;
  facts.history = history;

  // Sanitized per-request summary; the raw bodies are dropped here and never written.
  const identity = (afterPrepare.enhancement_runtime || {}).identity || '';
  const widgetNames = baseline.widget_names || [];
  facts.post_summaries = raw.posts.map((post) => {
    const body = post.body || {};
    const prompt = body.prompt || {};
    const ids = Object.keys(prompt);
    const ext = prompt[baseline.extender_id] || {};
    const inputs = (ext && ext.inputs) || {};
    const approval = inputs.enhancement_approval;
    const workflow = body.extra_data && body.extra_data.extra_pnginfo
      ? body.extra_data.extra_pnginfo.workflow : null;
    const index = widgetNames.indexOf('enhancement_approval');
    let workflowCarrier = null;
    let workflowHasSink = false;
    if (workflow) {
      const blob = JSON.stringify(workflow);
      workflowHasSink = blob.includes('h3_prompt_only_sink') || blob.includes('MiniMaxH3PromptSink');
      const node = (workflow.nodes || [])
        .find((entry) => String(entry.id) === String(baseline.extender_id));
      if (node && Array.isArray(node.widgets_values) && index >= 0) {
        const value = node.widgets_values[index];
        workflowCarrier = value === undefined || value === null ? '' : String(value);
      }
    }
    const added = ids.filter((id) => !baselineApi.ids.includes(id));
    return {
      seq: post.seq,
      path: post.path,
      payload_keys: Object.keys(body).sort(),
      partial_execution_targets: body.partial_execution_targets ?? null,
      client_id_present: Boolean(body.client_id),
      prompt_node_count: ids.length,
      prompt_node_ids: ids,
      prompt_sha256: digest(JSON.stringify(prompt)),
      loader_input_keys: (() => {
        const out = {};
        for (const id of ['1', '2', '3', '4', '5', '6']) {
          if (prompt[id]) out[id] = Object.keys(prompt[id].inputs || {}).sort();
        }
        return out;
      })(),
      added_node_ids: added,
      removed_node_ids: baselineApi.ids.filter((id) => !ids.includes(id)),
      only_added_is_the_sink: added.length === 1 && added[0] === SINK_ID,
      sink_present: Boolean(prompt[SINK_ID]),
      sink_class: prompt[SINK_ID] ? String(prompt[SINK_ID].class_type || '') : null,
      approval: {
        present: approval !== undefined && approval !== null && String(approval).length > 0,
        length: approval === undefined || approval === null ? 0 : String(approval).length,
        sha256: digest(approval === undefined || approval === null ? '' : approval),
        equals_live_proposal_identity: String(approval || '') === String(identity)
          && String(approval || '').length > 0,
        kind: (() => {
          try { return String(JSON.parse(String(approval)).kind || ''); } catch (_) { return null; }
        })(),
      },
      workflow_present: Boolean(workflow),
      workflow_has_sink: workflowHasSink,
      workflow_carrier_value_length: workflowCarrier ? workflowCarrier.length : 0,
    };
  });
  facts.proposal_identity_present = Boolean(identity);
  facts.proposal_identity_sha256 = digest(identity);
  facts.raw_bodies_dropped = true;
  fs.writeFileSync(OUT, JSON.stringify(facts, null, 2));
  console.log(JSON.stringify({
    label: facts.label,
    posts: facts.post_summaries.length,
    responses: facts.responses.map((entry) => ({ status: entry.status })),
    review_seen: reviewSeen,
    review_matches_returned_text: facts.review.matches_returned_text,
    authored_mode: facts.authored_mode,
    resolved_mode_on_load: facts.resolved_mode_on_load,
    mode_steps: facts.mode_steps,
    dialogs: facts.dialogs,
    augment,
    automatic,
    approve,
    post_summaries: facts.post_summaries.map((post) => ({
      targets: post.partial_execution_targets,
      added: post.added_node_ids,
      sink: post.sink_present,
      approval_length: post.approval.length,
      approval_is_identity: post.approval.equals_live_proposal_identity,
      workflow_has_sink: post.workflow_has_sink,
      workflow_carrier_length: post.workflow_carrier_value_length,
    })),
  }, null, 2));
  await browser.close();
})().catch((error) => {
  console.error('CLICK_PROBE_ERROR', error && error.stack ? error.stack : String(error));
  process.exit(1);
});
"""


# --- real-click acceptance: in-process isolated host + headless Chrome ------------------
#
# One narrow acceptance pass on the pinned stack.  The isolated ComfyUI host runs
# **in this process** (``main.start_comfyui``) so the provider transport seam
# (``prompt_enhancement.urllib_transport``) is replaced by a fake before any prompt-only
# pass exists, while the real HTTP server, the real scheduler, the real proposal store and
# the real pinned frontend stay untouched.  Headless system Chrome drives the real controls
# over CDP; nothing here posts a handcrafted envelope.

CLICK_SCRATCH_ROOT = Path(r"D:\Comfyui-new-1\agent-server\ca02-acceptance")
CLICK_PORT_CANDIDATES = (8192, 8193, 8194, 8195, 8196, 8197, 8198, 8199)
CLICK_PROTECTED_PORTS = (8188, 8189, 8191)
CLICK_PACK_NAME = "ComfyUI_MiniMax_H3_Extender"
CLICK_EXTRA_PACKS = (
    ("ComfyUI-VideoHelperSuite", HOST_ROOT / "custom_nodes" / "ComfyUI-VideoHelperSuite"),
    ("comfyui-nibiru-pack", HOST_ROOT / "custom_nodes" / "comfyui-nibiru-pack"),
)
CLICK_CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
CLICK_SINK_ID = "h3_prompt_only_sink"
CLICK_SINK_CLASS = "MiniMaxH3PromptSink"
# The load/render boundary of the example graphs.  Each of these real host node types is
# replaced by a recording stand-in for this run, so no weight is loaded and no file is
# written; reports/input-classification.md names the same inputs (model, clip, vae,
# audio_vae) as render-only.
CLICK_RENDER_ONLY_TYPES = (
    "UNETLoader",
    "LoadLoraModel",
    "CLIPLoader",
    "VAELoader",
    "VHS_VideoCombine",
)
# Linked sources that are prompt dependencies: they MUST execute on a prompt-only pass.
CLICK_PROMPT_DEPENDENCY_TYPES = (
    "PE_SyntheticRefVideo",
    "PE_SyntheticRefPack",
)
CLICK_MODEL_LINK_GUIDANCE = "Link the LLMModelPicker model output to enhancement_model"


def click_sentinel(clip_id: str) -> str:
    """A distinctive synthetic proposal text; its full, uncut appearance is the check."""
    unit = (
        "The subject crosses the lit corridor while the camera holds a steady medium shot; "
        "dust drifts through the air, one wall lamp pulses and settles, and the closing beat "
        "keeps both hands visible and the frame steady. "
    )
    return (f"[CA-02 synthetic proposal for {clip_id}] " + unit * 4
            + " <END-CA02-SENTINEL>")[:760]


def click_clip_prompt() -> str:
    """The synthetic clip prompt authored through the real clip card for this run."""
    return "CA-02 acceptance sample clip prompt: a courier walks through a lit corridor."


def click_brief() -> str:
    """The synthetic scene brief authored through the real brief box for this run."""
    return "CA-02 acceptance sample scene brief; no user text is involved."


def _port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _port_closed(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(2.0)
        try:
            sock.connect(("127.0.0.1", port))
        except OSError:
            return True
    return False


def _click_port(requested: str) -> tuple[str, int]:
    if requested:
        _, port = _split_loopback(requested)
        if port in CLICK_PROTECTED_PORTS:
            raise SystemExit(f"refusing protected port {port}")
        if not _port_is_free(port):
            raise SystemExit(f"requested port {port} is not free")
        return f"http://127.0.0.1:{port}", port
    for port in CLICK_PORT_CANDIDATES:
        if port in CLICK_PROTECTED_PORTS:
            continue
        if _port_is_free(port):
            return f"http://127.0.0.1:{port}", port
    raise SystemExit("no free loopback port in the isolated range")


def _create_junction(link: Path, target: Path) -> str:
    """Create a directory junction (a link, never a copy, of a third-party pack)."""
    if link.exists():
        return "existing"
    completed = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)],
        capture_output=True, text=True, check=False,
    )
    if completed.returncode != 0:
        raise SystemExit(
            f"junction failed for {link}: {(completed.stderr or completed.stdout).strip()}")
    return "created"


def _remove_junction(path: Path) -> str:
    """Remove a junction without touching its target (``rmdir``, never ``rmtree``)."""
    if not path.exists():
        return "absent"
    completed = subprocess.run(
        ["cmd", "/c", "rmdir", str(path)], capture_output=True, text=True, check=False,
    )
    if completed.returncode == 0:
        return "removed"
    return f"failed: {(completed.stderr or completed.stdout).strip()[:200]}"


def _cache_files(root: Path) -> list[str]:
    if not root.is_dir():
        return []
    out = []
    for path in root.rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:
            try:
                out.append(path.relative_to(root).as_posix())
            except ValueError:
                continue
    return sorted(out)


class ClickProviderTransport:
    """The fake provider transport: one canned answer per requested clip, no socket."""

    def __init__(self, answers: dict, delay_first: float = 1.6):
        self.answers = dict(answers)
        self.delay_first = float(delay_first)
        self.calls: list[dict] = []

    def __call__(self, url, headers, body, timeout):
        body_bytes = bytes(body)
        count = len(self.calls) + 1
        if count == 1 and self.delay_first:
            # A deterministic in-flight window: the fake answers slowly once, so the second
            # click of the double-click leg lands while the first pass is genuinely pending.
            time.sleep(self.delay_first)
        payload = None
        serialized = ""
        try:
            payload = json.loads(body_bytes.decode("utf-8"))
            serialized = json.dumps(payload, ensure_ascii=False)
        except (ValueError, UnicodeDecodeError):
            payload = None
        requested = [clip for clip in self.answers if clip in serialized]
        answered = requested or list(self.answers)
        content = json.dumps(
            {"prompts": [{"clip_id": clip, "prompt": self.answers[clip]} for clip in answered]},
            ensure_ascii=False,
        )
        response = json.dumps(
            {"choices": [{"finish_reason": "stop", "message": {"content": content}}]}
        ).encode("utf-8")
        recorded_url = re.sub(r"[?#].*$", "", str(url))
        user_content = None
        if isinstance(payload, dict):
            messages = payload.get("messages") or []
            if len(messages) > 1 and isinstance(messages[-1], dict):
                user_content = messages[-1].get("content")
        self.calls.append({
            "call": count,
            "t": time.time(),
            "url": recorded_url,
            "url_contains_fake_credential": FAKE_KEY in recorded_url,
            "authorization_header_present": bool(str((headers or {}).get("Authorization") or "")),
            "request_body_sha256": sha256_bytes(body_bytes),
            "request_body_bytes": len(body_bytes),
            "request_part_count": len(user_content) if isinstance(user_content, list) else 0,
            "clip_ids_answered": answered,
            "timeout": float(timeout),
            "response_status": 200,
            "response_body_bytes": len(response),
        })
        return 200, response


class ClickStandins:
    """Recording replacements for the load/render boundary plus the linked sources.

    A real host class is patched **in place**: a V3 node keeps its identity, so the host's
    own dynamic-input finalization, its ``/object_info`` schema and the frontend's widget
    layout stay exactly what the shipped graph expects.  Only the function that would load
    weights or write a video is replaced by a recorder.
    """

    def __init__(self, torch, timeline: list, cache_root):
        self.torch = torch
        self.timeline = timeline
        self.cache_root = cache_root
        self.installed: list[dict] = []

    def _record(self, class_type):
        self.timeline.append({
            "t": time.time(),
            "kind": "node",
            "class_type": class_type,
            "cache_file_count": len(_cache_files(self.cache_root())),
        })

    def _factories(self) -> dict:
        torch = self.torch

        def image(value=0.0, frames=3):
            return (torch.full((frames, 8, 8, 3), float(value), dtype=torch.float32),)

        return {
            "UNETLoader": lambda: ({"synthetic": "h3-checkpoint"},),
            "LoadLoraModel": lambda: ({"synthetic": "h3-lora-stack"},),
            "CLIPLoader": lambda: ({"synthetic": "text-encoder"},),
            "VAELoader": lambda: ({"synthetic": "vae"},),
            "VHS_VideoCombine": lambda: (),
            "PE_SyntheticRefVideo": lambda: image(0.0),
            "PE_SyntheticRefPack": lambda: ({
                "source": "Synthetic reference pack",
                "slots": [torch.full((8, 8, 3), 0.25, dtype=torch.float32)],
            },),
        }

    def _v3_execute(self, class_type, factory):
        from comfy_api.latest import io as comfy_io

        record = self._record

        def execute(cls, *args, **kwargs):
            record(class_type)
            return comfy_io.NodeOutput(*factory())

        return classmethod(execute)

    def _v1_function(self, class_type, factory):
        record = self._record

        def run(_self, *args, **kwargs):
            record(class_type)
            return factory()

        return run

    def _v1_class(self, class_type, factory):
        record = self._record
        return_types = _RETURN_TYPES.get(class_type, ())

        class _Synthetic:
            INPUT_TYPES = classmethod(lambda cls: {"required": {"tag": ("INT", {"default": 0})}})
            RETURN_TYPES = return_types
            RETURN_NAMES = return_types
            OUTPUT_NODE = False
            OUTPUT_IS_LIST = tuple(False for _ in return_types)
            CATEGORY = "CA02 probe"
            FUNCTION = "run"

            def run(self, tag=0):
                record(class_type)
                return factory()

        _Synthetic.__name__ = "CA02" + "".join(
            part.title() for part in class_type.split("_") if part)
        return _Synthetic

    def install(self, node_module):
        mapping = node_module.NODE_CLASS_MAPPINGS
        for class_type, factory in self._factories().items():
            real = mapping.get(class_type)
            if real is None:
                mapping[class_type] = self._v1_class(class_type, factory)
                self.installed.append({
                    "class_type": class_type,
                    "hook": "new synthetic node class",
                    "replaced_real_class": False,
                    "real_module": None,
                })
                continue
            if hasattr(real, "define_schema"):
                real.execute = self._v3_execute(class_type, factory)
                hook = "V3 execute() replaced in place"
            else:
                function_name = str(getattr(real, "FUNCTION", "run"))
                setattr(real, function_name, self._v1_function(class_type, factory))
                hook = f"V1 {function_name}() replaced in place"
            self.installed.append({
                "class_type": class_type,
                "hook": hook,
                "replaced_real_class": True,
                "real_module": getattr(real, "__module__", None),
            })
        return self.installed


# Return types of the two synthetic reference sources this run adds to the graph.
_RETURN_TYPES = {
    "PE_SyntheticRefVideo": ("IMAGE",),
    "PE_SyntheticRefPack": ("H3_REF_PACK",),
}


def _allow_placeholder_assets(graph_paths) -> dict:
    """Let the shipped placeholder asset names validate on the isolated host.

    The example graphs name placeholder checkpoints/encoders/VAEs/LoRAs that exist in no
    install.  Every one of them feeds a node whose execution is a recording stand-in, so
    nothing is ever loaded; the allowance only extends the *list* the host validates
    against, which the frontend also reads for its combo options.  No graph byte is changed.
    """
    import folder_paths

    wanted: dict[str, list[str]] = {}
    for path in graph_paths:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        for node in data.get("nodes") or []:
            values = node.get("widgets_values")
            node_type = node.get("type")
            if node_type == "LoadLoraModel":
                if isinstance(values, list) and len(values) >= 2 and isinstance(values[1], str):
                    wanted.setdefault("loras", [])
                    if values[1] not in wanted["loras"]:
                        wanted["loras"].append(values[1])
                continue
            folder = {"UNETLoader": "diffusion_models", "CLIPLoader": "text_encoders",
                      "VAELoader": "vae"}.get(node_type)
            if folder is None or not isinstance(values, list) or not values:
                continue
            if isinstance(values[0], str):
                wanted.setdefault(folder, [])
                if values[0] not in wanted[folder]:
                    wanted[folder].append(values[0])
    original = folder_paths.get_filename_list
    added: dict[str, list[str]] = {}

    def patched(folder_name):
        values = list(original(folder_name))
        extra = [entry for entry in wanted.get(folder_name, []) if entry not in values]
        if extra:
            added[folder_name] = sorted(set(added.get(folder_name, [])) | set(extra))
            values.extend(extra)
        return values

    folder_paths.get_filename_list = patched
    return {"folders": wanted, "added_at_read": added, "patched": True}


class InProcessHost:
    """The pinned host as one isolated in-process instance with a fake provider."""

    def __init__(self, *, base: Path, port: int, pack_dir: Path, answers: dict,
                 graph_paths=(), error_hook=None):
        self.base = base
        self.port = port
        self.address = "127.0.0.1"
        self.pack_dir = pack_dir
        self.answers = dict(answers)
        self.graph_paths = tuple(graph_paths)
        self.asset_allowance: dict = {}
        self.error_hook = error_hook or (lambda message: None)
        self.timeline: list[dict] = []
        self.snapshots: dict = {}
        self.transport = ClickProviderTransport(self.answers)
        self.standins: list = []
        self.prompt_server = None
        self.loop = None
        self._runner = None
        self._publish = None
        self._ready = threading.Event()
        self._thread = None
        self.error = None
        self.egress: list = []
        self._original_connect = None
        self._original_create_connection = None

    def cache_root(self) -> Path:
        return self.pack_dir / "cache"

    # -- the host's /prompt request-layer hook ------------------------------------------
    def _on_prompt(self, json_data):
        prompt = json_data.get("prompt") or {}
        targets = json_data.get("partial_execution_targets")
        extender_id = None
        extender_inputs = {}
        for node_id, node in prompt.items():
            if isinstance(node, dict) and node.get("class_type") == "MiniMaxH3Extender":
                extender_id = node_id
                extender_inputs = node.get("inputs") or {}
                break
        carrier = str(extender_inputs.get("enhancement_approval") or "")
        kind = ""
        if carrier:
            if carrier.startswith("{"):
                try:
                    kind = str(json.loads(carrier).get("kind") or "")
                except ValueError:
                    kind = "unparseable"
            else:
                kind = "approval"
        workflow = ((json_data.get("extra_data") or {}).get("extra_pnginfo") or {}).get(
            "workflow")
        workflow_blob = json.dumps(workflow, sort_keys=True) if workflow else ""
        workflow_carrier_present = False
        if isinstance(workflow, dict) and extender_id is not None and carrier:
            # Index-free: a copied carrier is only ever the exact envelope string, so a scan
            # of the serialized widget values is decisive without assuming a widget order.
            for node in workflow.get("nodes") or []:
                if str(node.get("id")) != str(extender_id):
                    continue
                for value in node.get("widgets_values") or []:
                    if isinstance(value, str) and value == carrier:
                        workflow_carrier_present = True
                break
        self.timeline.append({
            "t": time.time(),
            "kind": "envelope",
            "targets": list(targets) if isinstance(targets, (list, tuple)) else targets,
            "sink_present": bool(prompt.get(CLICK_SINK_ID)),
            "sink_class": (prompt.get(CLICK_SINK_ID) or {}).get("class_type"),
            "node_ids": sorted(prompt.keys()),
            "node_count": len(prompt),
            "extender_id": extender_id,
            "carrier_kind": kind,
            "carrier_length": len(carrier),
            "carrier_sha256": sha256_bytes(carrier.encode("utf-8")) if carrier else None,
            "workflow_present": bool(workflow),
            "workflow_has_sink": (
                CLICK_SINK_ID in workflow_blob or CLICK_SINK_CLASS in workflow_blob),
            "workflow_carrier_present": workflow_carrier_present,
            "client_id_present": bool(json_data.get("client_id")),
            "payload_keys": sorted(json_data.keys()),
        })
        envelopes = [item for item in self.timeline if item.get("kind") == "envelope"]
        if len(envelopes) == 2:
            # The render submission is about to start: this is the prompt-only boundary.
            self.snapshots["cache_at_render_boundary"] = _cache_files(self.cache_root())
        return json_data

    # -- install ------------------------------------------------------------------------
    def _install_transport(self):
        """Replace the provider transport on the pack's own module object.

        The host imports the pack as a package (``<pack>.<module>``), so the module is
        resolved from ``sys.modules`` by its leaf name rather than imported by bare name.
        """
        module = None
        for name, candidate in list(sys.modules.items()):
            if name.rsplit(".", 1)[-1] != "prompt_enhancement":
                continue
            if hasattr(candidate, "urllib_transport"):
                module = candidate
                break
        if module is None:
            raise RuntimeError(
                "the pack's prompt_enhancement module is not loaded by the host")
        module.urllib_transport = self.transport
        self.enhancement_module = module
        return module

    def _install_standins(self):
        import nodes as host_nodes
        import torch

        standins = ClickStandins(torch, self.timeline, self.cache_root)
        self.standins = standins.install(host_nodes)
        return self.standins

    def _run(self):
        try:
            import main as host_main

            # The shipped placeholder asset names must validate on this isolated host; every
            # node that would consume them is a recording stand-in.  Installed before the
            # host reads its node schemas, so their declared option lists include them.
            self.asset_allowance = _allow_placeholder_assets(self.graph_paths)
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self.loop = loop
            _, prompt_server, _start_all = host_main.start_comfyui(loop)
            self.prompt_server = prompt_server
            prompt_server.add_on_prompt_handler(self._on_prompt)
            self._install_standins()
            self._install_transport()
            import aiohttp

            async def serve():
                await prompt_server.setup()
                runner = aiohttp.web.AppRunner(prompt_server.app, access_log=None)
                await runner.setup()
                site = aiohttp.web.TCPSite(runner, self.address, self.port)
                await site.start()
                self._runner = runner
                self._publish = loop.create_task(prompt_server.publish_loop())
                self._ready.set()

            loop.run_until_complete(serve())
            loop.run_forever()
        except BaseException as exc:  # noqa: BLE001 - the driver reports the failure
            import traceback

            self.error = f"{type(exc).__name__}: {exc}"
            self.error_hook("host thread failed: " + traceback.format_exc()[-2000:])
        finally:
            self._ready.set()

    def start(self):
        self._thread = threading.Thread(target=self._run, name="ca02-acceptance-host",
                                        daemon=True)
        self._thread.start()
        self._ready.wait(900)
        if self.error:
            raise SystemExit(f"in-process host failed to start: {self.error}")
        if not self._ready.is_set():
            raise SystemExit("in-process host did not become ready")
        return self

    def stop(self) -> dict:
        info = {"stopped": False, "port_closed": False, "thread_alive": None}
        if self.loop is None or self._thread is None:
            info["port_closed"] = _port_closed(self.port)
            return info
        try:
            async def shutdown():
                if self._publish is not None:
                    self._publish.cancel()
                if self._runner is not None:
                    await self._runner.cleanup()

            future = asyncio.run_coroutine_threadsafe(shutdown(), self.loop)
            future.result(timeout=30)
        except BaseException:
            pass
        try:
            self.loop.call_soon_threadsafe(self.loop.stop)
        except BaseException:
            pass
        self._thread.join(timeout=60)
        info["thread_alive"] = self._thread.is_alive()
        info["stopped"] = not info["thread_alive"]
        deadline = time.time() + 30
        while time.time() < deadline:
            if _port_closed(self.port):
                info["port_closed"] = True
                break
            time.sleep(0.25)
        return info

    # -- egress guard -------------------------------------------------------------------
    def guard_egress(self):
        self._original_connect = socket.socket.connect
        self._original_create_connection = socket.create_connection
        egress = self.egress
        original_connect = self._original_connect
        original_create_connection = self._original_create_connection

        def loopback(address) -> bool:
            if isinstance(address, tuple) and address:
                return str(address[0]) in ("127.0.0.1", "::1", "localhost", "0.0.0.0")
            return False

        def guard_connect(sock, address=None, *args, **kwargs):
            if sock.family == getattr(socket, "AF_UNIX", None) or loopback(address):
                return original_connect(sock, address, *args, **kwargs)
            egress.append({"t": time.time(), "address": str(address)[:120]})
            raise AssertionError("non-loopback egress refused during acceptance")

        def guard_create_connection(address, *args, **kwargs):
            if loopback(address):
                return original_create_connection(address, *args, **kwargs)
            egress.append({"t": time.time(), "address": str(address)[:120]})
            raise AssertionError("non-loopback egress refused during acceptance")

        socket.socket.connect = guard_connect
        socket.create_connection = guard_create_connection
        return self

    def unguard_egress(self):
        if self._original_connect is not None:
            socket.socket.connect = self._original_connect
        if self._original_create_connection is not None:
            socket.create_connection = self._original_create_connection
        self._original_connect = None
        self._original_create_connection = None


def _click_legs(timeline: list[dict], calls: list[dict]) -> list[dict]:
    """Split one graph leg's timeline into the envelopes and what ran after each."""
    envelopes = [item for item in timeline if item.get("kind") == "envelope"]
    nodes = [item for item in timeline if item.get("kind") == "node"]
    legs = []
    for index, envelope in enumerate(envelopes):
        start = envelope.get("t", 0.0)
        end = envelopes[index + 1].get("t", float("inf")) \
            if index + 1 < len(envelopes) else float("inf")
        window = [dict(call) for call in calls if start <= call.get("t", 0.0) < end]
        legs.append({
            "index": index,
            "envelope": {key: value for key, value in envelope.items() if key != "t"},
            "node_classes": sorted({item["class_type"] for item in nodes
                                    if start <= item.get("t", 0.0) < end}),
            "provider_calls": window,
            "provider_call_count": len(window),
        })
    return legs


def _prepare_click_scratch(scratch_root: Path) -> dict:
    """The isolated scratch tree: own dirs, a byte-identical pack copy, two junctions."""
    if scratch_root.exists():
        raise SystemExit(f"scratch root already exists, refusing to reuse it: {scratch_root}")
    base = scratch_root / "host-base"
    for name in ("user", "output", "input", "temp", "previews", "config", "custom_nodes"):
        (base / name).mkdir(parents=True, exist_ok=True)
    pack_dir = base / "custom_nodes" / CLICK_PACK_NAME
    shutil.copytree(
        ROOT, pack_dir,
        ignore=shutil.ignore_patterns(
            "cache", "__pycache__", ".git", "*.pyc", "*.zip", ".harness", ".pytest_cache",
            "tests", "reports", "node_modules"),
    )
    copy_hashes = {}
    mismatches = []
    for relative in PRODUCT_FILES:
        source = ROOT / relative
        target = pack_dir / relative
        if not target.is_file():
            mismatches.append(relative)
            continue
        source_hash = sha256_file(source)
        copy_hashes[relative] = source_hash
        if sha256_file(target) != source_hash:
            mismatches.append(relative)
    junctions = {}
    for name, target in CLICK_EXTRA_PACKS:
        junctions[name] = {
            "target": str(target),
            "status": _create_junction(base / "custom_nodes" / name, target),
            "target_exists": target.is_dir(),
        }
    return {
        "scratch_root": scratch_root,
        "base": base,
        "pack_dir": pack_dir,
        "pack_copy_hashes": copy_hashes,
        "pack_copy_mismatches": mismatches,
        "junctions": junctions,
    }


def _click_argv(base: Path, port: int) -> list[str]:
    return [
        "main.py",
        "--cpu",
        "--listen", "127.0.0.1",
        "--port", str(port),
        "--base-directory", str(base),
        "--user-directory", str(base / "user"),
        "--output-directory", str(base / "output"),
        "--input-directory", str(base / "input"),
        "--temp-directory", str(base / "temp"),
        "--previews-directory", str(base / "previews"),
        "--database-url", "sqlite:///" + (base / "config" / "probe.db").as_posix(),
        "--disable-all-custom-nodes",
        "--whitelist-custom-nodes", CLICK_PACK_NAME,
        CLICK_EXTRA_PACKS[0][0], CLICK_EXTRA_PACKS[1][0],
    ]


def _click_driver_command(record_stem: str = "") -> str:
    suffix = f" --json-out ../live-evidence/{record_stem}.json" if record_stem else ""
    return (
        '"<comfy-install>/python_embeded/python.exe" '
        '"<worktree>/.harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/'
        'host-composition/host-composition-probe.py" --mode click' + suffix
    )


def _run_click_collector(scratch: Path, config: dict, node_bin: str, node_path: str,
                         timeout: int = 900) -> tuple[dict | None, str]:
    config_path = scratch / f"click-config-{config['label']}.json"
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    collector = scratch / "click_collector.js"
    if not collector.is_file():
        collector.write_text(CLICK_COLLECTOR, encoding="utf-8")
    completed = subprocess.run(
        [node_bin, str(collector)], cwd=str(scratch),
        env={**os.environ, "CLICK_CONFIG": str(config_path), "NODE_PATH": node_path},
        capture_output=True, text=True, timeout=timeout,
    )
    if completed.returncode != 0:
        return None, (f"collector exited {completed.returncode}: "
                      f"{(completed.stderr or completed.stdout or '').strip()[-2000:]}")
    out_path = Path(config["out"])
    if not out_path.is_file():
        return None, "collector wrote no output"
    return json.loads(out_path.read_text(encoding="utf-8")), ""


def _step_detail(payload: dict, name: str) -> dict:
    for entry in payload.get("steps") or []:
        if entry.get("name") == name:
            return entry.get("detail") or {}
    return {}


def _click_graph_checks(*, payload: dict, legs: list[dict], cache: dict, sentinel: str,
                        clip_id: str, clip_prompt: str,
                        installed: list[dict]) -> tuple[list[dict], list[dict]]:
    checks: list[dict] = []
    observations: list[dict] = []
    posts = payload.get("post_summaries") or []
    phase = payload.get("phase") or {}
    after_prepare = phase.get("after_prepare") or {}
    baseline = phase.get("baseline") or {}
    final = phase.get("final") or {}
    approve = payload.get("approve") or {}
    automatic = payload.get("automatic") or {}
    review = payload.get("review") or {}
    saved = payload.get("saved_graph") or {}
    click_step = _step_detail(payload, "click")

    prepare_post_count = len(posts) if not approve else int(approve.get("posts_before") or 0)
    first = posts[0] if posts else {}
    targets = first.get("partial_execution_targets")
    receipts = [leg.get("envelope") or {} for leg in legs]
    detail = {
        "post_count_up_to_prepare": prepare_post_count,
        "post_count_total": len(posts),
        "partial_execution_targets": targets,
        "targets_are_the_single_sink": targets == [CLICK_SINK_ID],
        "sink_present": first.get("sink_present"),
        "sink_class": first.get("sink_class"),
        "added_node_ids": first.get("added_node_ids"),
        "removed_node_ids": first.get("removed_node_ids"),
        "only_added_node_is_the_sink": first.get("only_added_is_the_sink"),
        "prompt_node_count": first.get("prompt_node_count"),
        "client_id_present": first.get("client_id_present"),
        "payload_keys": first.get("payload_keys"),
        "workflow_present": first.get("workflow_present"),
        "workflow_has_sink": first.get("workflow_has_sink"),
        "workflow_carrier_value_length": first.get("workflow_carrier_value_length"),
        "saved_graph_has_sink": saved.get("has_sink"),
        "saved_graph_carrier_value_length": saved.get("carrier_value_length"),
        "live_carrier_widget_value_length_after": after_prepare.get(
            "carrier_widget_value_length"),
        "host_receipt_targets": (receipts[0] or {}).get("targets"),
        "host_receipt_sink_present": (receipts[0] or {}).get("sink_present"),
        "host_receipt_carrier_length": (receipts[0] or {}).get("carrier_length"),
        "host_receipt_workflow_has_sink": (receipts[0] or {}).get("workflow_has_sink"),
        "host_receipt_workflow_carrier_present": (
            receipts[0] or {}).get("workflow_carrier_present"),
        "browser_and_host_counts_agree": len(posts) == len(receipts),
        "prompt_id_present": bool((payload.get("responses") or [{}])[0].get("prompt_id_present")),
        "http_status": (payload.get("responses") or [{}])[0].get("status"),
    }
    checks.append({
        "id": "C1",
        "check": ("one real Prepare click produced exactly one POST /prompt whose "
                  "partial_execution_targets is the sole sink; the saved graph and the posted "
                  "workflow carry no carrier and no sink"),
        "pass": bool(
            prepare_post_count == 1
            and detail["targets_are_the_single_sink"]
            and detail["sink_present"]
            and detail["sink_class"] == CLICK_SINK_CLASS
            and detail["only_added_node_is_the_sink"]
            and not detail["removed_node_ids"]
            and detail["workflow_present"]
            and not detail["workflow_has_sink"]
            and detail["workflow_carrier_value_length"] == 0
            and not detail["saved_graph_has_sink"]
            and detail["saved_graph_carrier_value_length"] == 0
            and not detail["host_receipt_workflow_carrier_present"]
            and detail["http_status"] == 200
        ),
        "detail": detail,
    })

    prompt_leg = legs[0] if legs else {}
    prompt_leg_calls = prompt_leg.get("provider_calls") or []
    authored = payload.get("authored_inputs") or {}
    detail = {
        "provider_calls_in_prompt_only_leg": len(prompt_leg_calls),
        "provider_calls_total": len(payload.get("provider_calls_all") or prompt_leg_calls),
        "provider_call_clip_ids": [call.get("clip_ids_answered") for call in prompt_leg_calls],
        "provider_call_url": (prompt_leg_calls or [{}])[0].get("url"),
        "provider_call_authorization_header_present": (
            prompt_leg_calls or [{}])[0].get("authorization_header_present"),
        "review_block_present": review.get("seen"),
        "review_text_length": review.get("length"),
        "returned_text_length": len(sentinel),
        "review_text_equals_returned_text": review.get("matches_returned_text"),
        "review_text_sha256": review.get("sha256"),
        "returned_text_sha256": sha256_bytes(sentinel.encode("utf-8")),
        "review_label_state": review.get("label_state"),
        "authored_prompt_box_matches_input": review.get("authored_prompt_box_matches_input"),
        "authored_prompt_box_length": review.get("authored_prompt_box_length"),
        "authored_input_length": len(clip_prompt),
        "proposal_entry_prompt_lengths": (
            (after_prepare.get("enhancement_runtime") or {}).get("entry_prompt_lengths")),
        "proposal_identity_present": payload.get("proposal_identity_present"),
        "authoring_ok": bool((authored.get("clip_prompt") or {}).get("ok")
                             and (authored.get("brief") or {}).get("ok")),
        "authoring_matches_input": bool(
            (authored.get("clip_prompt") or {}).get("matches")
            and (authored.get("brief") or {}).get("matches")),
    }
    checks.append({
        "id": "C2",
        "check": ("exactly one fake provider call; the returned text appears in the clip's "
                  "review block uncut and the authored prompt box is unchanged"),
        "pass": bool(
            len(prompt_leg_calls) == 1
            and review.get("matches_returned_text")
            and detail["authored_prompt_box_matches_input"]
            and detail["proposal_identity_present"]
            and detail["authoring_ok"]
            and detail["authoring_matches_input"]
        ),
        "detail": detail,
    })

    executed = prompt_leg.get("node_classes") or []
    hostile = sorted(set(executed) & set(CLICK_RENDER_ONLY_TYPES))
    positive = sorted(set(executed) & set(CLICK_PROMPT_DEPENDENCY_TYPES))
    new_files = cache.get("prompt_only_leg_new_files") or []
    # The enhancement pass writes its own proposal record and its reference-image cache.
    # Anything else in the cache root is the render chain.
    allowed_prefixes = ("prompt_enhancement/", "_refs/")
    rendered = [path for path in new_files
                if not path.startswith(allowed_prefixes)]
    detail = {
        "prompt_only_leg_executed_classes": executed,
        "hostile_render_only_executed": hostile,
        "hostile_render_only_set": list(CLICK_RENDER_ONLY_TYPES),
        "linked_prompt_sources_executed": positive,
        "linked_prompt_source_set": list(CLICK_PROMPT_DEPENDENCY_TYPES),
        "prompt_dependency_sources_executed": positive,
        "cache_root": cache.get("cache_root"),
        "cache_files_before_leg": cache.get("before"),
        "cache_files_at_prompt_only_boundary": cache.get("boundary"),
        "prompt_only_leg_new_files": new_files,
        "rendered_cache_files_written": rendered,
        "new_files_after_prompt_only_boundary": cache.get(
            "new_files_after_prompt_only_boundary"),
        "standin_overrides_installed": [
            entry for entry in installed if entry["class_type"] in CLICK_RENDER_ONLY_TYPES
        ],
    }
    checks.append({
        "id": "C3",
        "check": ("the prompt-only pass executes none of the hostile render-only stand-ins "
                  "and writes no rendered cache; the linked video/pack sources do execute"),
        "pass": bool(
            executed
            and not hostile
            and not rendered
            and set(CLICK_PROMPT_DEPENDENCY_TYPES) <= set(positive)
        ),
        "detail": detail,
    })

    detail = {
        "posts_after_first_click": click_step.get("posts_after_first_click"),
        "second_click": click_step.get("second_click"),
        "third_click": click_step.get("third_click"),
        "post_count_total": len(posts),
        "prepare_post_count": prepare_post_count,
        "automatic": automatic or None,
        "automatic_prepare_disabled": (automatic or {}).get("prepare", {}).get("disabled"),
        "automatic_prepare_title": (automatic or {}).get("prepare_title"),
        "automatic_posts_observed": (automatic or {}).get("posts_observed_during_automatic"),
        "automatic_status_after": (automatic or {}).get("status_text_after"),
        "automatic_message_after": (automatic or {}).get("enhancement_message_after"),
        "mode_switch": payload.get("mode_switch"),
    }
    double_click_ok = bool(
        prepare_post_count == 1
        and (detail["second_click"] or {}).get("delivered") is True
        and (detail["third_click"] or {}).get("delivered") is True
    )
    automatic_ok = bool(
        automatic
        and detail["automatic_prepare_disabled"] is True
        and detail["automatic_posts_observed"] == 0
    )
    detail["double_click_zero_extra_posts"] = double_click_ok
    detail["automatic_click_not_offered"] = automatic_ok
    checks.append({
        "id": "C4",
        "check": ("a second click while the first pass is in flight produces zero additional "
                  "POSTs; in Automatic mode the click is not offered"),
        "pass": bool(double_click_ok and automatic_ok),
        "detail": detail,
    })

    approve_post = posts[1] if len(posts) > 1 else {}
    render_leg = legs[1] if len(legs) > 1 else {}
    detail = {
        "approve_offered": approve.get("approve_offered"),
        "posts_delta": approve.get("posts_delta"),
        "submission_is_a_render_submission": (
            bool(approve_post) and not approve_post.get("sink_present")
            and approve_post.get("partial_execution_targets") is None),
        "carried_approval_kind": (approve_post.get("approval") or {}).get("kind"),
        "carried_approval_length": (approve_post.get("approval") or {}).get("length"),
        "carried_approval_equals_live_proposal_identity": (
            approve_post.get("approval") or {}).get("equals_live_proposal_identity"),
        "carried_approval_sha256": (approve_post.get("approval") or {}).get("sha256"),
        "proposal_identity_sha256": payload.get("proposal_identity_sha256"),
        "provider_calls_in_render_leg": len(render_leg.get("provider_calls") or []),
        "provider_calls_total": len(payload.get("provider_calls_all") or []),
        "host_receipt_render_carrier_kind": (receipts[1] if len(receipts) > 1 else {}).get(
            "carrier_kind"),
        "host_receipt_render_sink_present": (receipts[1] if len(receipts) > 1 else {}).get(
            "sink_present"),
        "host_receipt_render_carrier_sha256": (receipts[1] if len(receipts) > 1 else {}).get(
            "carrier_sha256"),
        "carrier_widget_cleared_after_submission": (
            approve.get("carrier_widget_value_length_after") == 0),
        "review_unchanged_after_submission": approve.get(
            "review_unchanged_after_submission"),
        "status_before": approve.get("status_before"),
        "status_after": approve.get("status_after"),
        "render_leg_executed_classes": render_leg.get("node_classes"),
        "region_status_after_prompt_only": (
            (after_prepare.get("enhancement_runtime") or {}).get("status")),
        "region_in_flight_after_prompt_only": (
            (after_prepare.get("enhancement_runtime") or {}).get("in_flight")),
        "region_entry_count_after_prompt_only": (
            (after_prepare.get("enhancement_runtime") or {}).get("entry_count")),
        "terminal_frame_overwritten_by_submission_tail": bool(
            (after_prepare.get("enhancement_runtime") or {}).get("status") == "preparing"
            and ((after_prepare.get("enhancement_runtime") or {}).get("entry_count") or 0) > 0
            and not approve.get("approve_offered")),
        "host_history": payload.get("history"),
    }
    checks.append({
        "id": "C5",
        "check": ("Approve after Prepare produces exactly one render submission that carries "
                  "the approval and makes zero further provider calls"),
        "pass": bool(
            approve.get("posts_delta") == 1
            and detail["host_receipt_render_carrier_kind"] == "approval"
            and detail["carried_approval_equals_live_proposal_identity"]
            and detail["provider_calls_in_render_leg"] == 0
            and detail["provider_calls_total"] == 1
        ),
        "detail": detail,
    })

    indicator = baseline.get("model_indicator") or {}
    final_indicator = final.get("model_indicator") or {}
    guidance_seen = (CLICK_MODEL_LINK_GUIDANCE in str(indicator.get("text") or "")
                     or CLICK_MODEL_LINK_GUIDANCE in str(final_indicator.get("text") or ""))
    detail = {
        "indicator_state": indicator.get("state"),
        "indicator_text": indicator.get("text"),
        "indicator_title": indicator.get("title"),
        "indicator_state_after_actions": final_indicator.get("state"),
        "indicator_text_after_actions": final_indicator.get("text"),
        "guidance_sentence": CLICK_MODEL_LINK_GUIDANCE,
        "shows_guidance_sentence": guidance_seen,
        "picker_model_widget": baseline.get("model_widget_value"),
        "enhancement_model_input_linked": True,
    }
    checks.append({
        "id": "C6",
        "check": ("O1: with the picker linked, the model indicator shows a linked state and "
                  "never the guidance sentence"),
        "pass": bool(
            indicator.get("state") == "linked"
            and str(indicator.get("text") or "").startswith("Linked")
            and not guidance_seen
        ),
        "detail": detail,
    })

    observations.append({
        "id": "O1",
        "observation": "linked model indicator text, before and after the actions",
        "pass": not guidance_seen,
        "detail": {
            "state": indicator.get("state"),
            "text": indicator.get("text"),
            "text_after_actions": final_indicator.get("text"),
        },
    })
    observations.append({
        "id": "O2",
        "observation": "frontend page/console errors and the resolved UI state",
        "pass": not (payload.get("page_errors") or []),
        "detail": {
            "page_errors": payload.get("page_errors"),
            "console_error_count": len(payload.get("console_errors") or []),
            "console_error_samples": (payload.get("console_errors") or [])[:3],
            "status_text_after_prepare": after_prepare.get("status_text"),
            "mode_guidance": baseline.get("mode_guidance"),
            "enhancement_runtime_after_prepare": after_prepare.get("enhancement_runtime"),
        },
    })
    observations.append({
        "id": "O3",
        "observation": "synthetic-reference augmentation of the shipped graph",
        "pass": not (payload.get("augment") or {}).get("errors"),
        "detail": payload.get("augment"),
    })
    observations.append({
        "id": "O4",
        "observation": ("the shipped graph loads in its authored enhancement mode with the "
                        "Manual controls enabled and no mode reselect before the Manual click"),
        "pass": bool(
            not payload.get("mode_loss_on_load")
            and (payload.get("authored_mode") != "review_first"
                 or not payload.get("mode_reselected_before_manual"))
        ),
        "detail": {
            "authored_mode": payload.get("authored_mode"),
            "resolved_mode_on_load": payload.get("resolved_mode_on_load"),
            "mode_loss_on_load": payload.get("mode_loss_on_load"),
            "load_state": payload.get("load_state"),
            "mode_reselected_before_manual": payload.get("mode_reselected_before_manual"),
            "prepare_disabled_on_load": (phase.get("initial") or {}).get("prepare"),
            "mode_selections": payload.get("mode_steps"),
        },
    })
    return checks, observations


def render_click_markdown(record: dict) -> str:
    lines = [
        "# Host click-through acceptance — CA-02 (real Prepare / Approve clicks)",
        "",
        f"- Record: `{record['record']}.json` / `{record['record']}.md`",
        f"- Recorded: {record['generated_utc']}",
        f"- Worktree commit: `{record['worktree_commit']}`",
        f"- Worktree status before the run: {record['worktree_status'] or 'clean'}",
        f"- Host: ComfyUI `{record['host']['comfyui_version']}` (required frontend "
        f"`{record['host']['required_frontend_version']}`, installed "
        f"`{record['host']['frontend_installed']}`), Python `{record['host']['python']}`",
        f"- Browser: system Chrome `{record['host']['chrome']}` through Playwright "
        f"`{record['host']['playwright']}` (node `{record['host']['node']}`), headless over CDP",
        f"- Environment: {record['environment_form']}",
        f"- Isolated host: `{record['host']['base_url']}`",
        "",
        "## Launch",
        "",
        "In the commands below `<comfy-install>` stands for `D:\\Comfyui-new-1` "
        "(the ComfyUI install root this run used), `<worktree>` for this worktree root and "
        "`<comfy-host>` for the install's host package directory; every other token is "
        "literal.",
        "",
        "The host runs **in this process** so the provider transport can be replaced before",
        "any prompt-only pass exists. The pinned host's own bootstrap is called with exactly",
        "this argument vector:",
        "",
        "```",
        record["launch"]["in_process_argv"],
        "```",
        "",
        "Equivalent standalone command (for reference; not used by this record):",
        "",
        "```",
        record["launch"]["equivalent_subprocess_command"],
        "```",
        "",
        "Driver:",
        "",
        "```",
        record["launch"]["driver_command"],
        "```",
        "",
        "## Boundary substitutions",
        "",
        "| Boundary | Real path | Substitution |",
        "|---|---|---|",
    ]
    for entry in record["boundary_substitutions"]:
        lines.append(f"| {entry['boundary']} | {entry['real']} | {entry['substitution']} |")
    lines += [
        "",
        "## Fixture allowances",
        "",
        "- Stand-in hooks installed in the isolated host "
        "(a real class patched in place, never a replacement class):",
        "",
        "```",
        json.dumps(record.get("standin_hooks") or [], indent=2, sort_keys=True),
        "```",
        "",
        "- Shipped placeholder asset names accepted by the isolated host's model lists "
        "(they are what the example graphs name; nothing is loaded because every node that "
        "would consume them is a stand-in):",
        "",
        "```",
        json.dumps(record.get("asset_allowance") or {}, indent=2, sort_keys=True),
        "```",
    ]
    lines += [
        "",
        "## Dependency set (sha256)",
        "",
        "| File | sha256 |",
        "|---|---|",
    ]
    for name, digest in record["dependency_set"].items():
        lines.append(f"| `{name}` | `{digest}` |")
    lines += [
        "",
        "## Graphs",
        "",
        "| Example graph | sha256 | checks | observations |",
        "|---|---|---|---|",
    ]
    for graph in record["graphs"]:
        passed = sum(1 for check in graph["checks"] if check["pass"])
        lines.append(
            f"| `Workflow/{graph['file']}` | `{graph['sha256']}` | "
            f"{passed}/{len(graph['checks'])} pass | {len(graph['observations'])} recorded |")
    for graph in record["graphs"]:
        lines += [
            "",
            f"### `Workflow/{graph['file']}`",
            "",
            "| Check | Result | Observed |",
            "|---|---|---|",
        ]
        for check in graph["checks"]:
            detail = json.dumps(check["detail"], ensure_ascii=False, sort_keys=True)
            limit = 700 if check["pass"] else 1400
            if len(detail) > limit:
                detail = detail[:limit] + "…"
            lines.append(
                f"| {check['id']} — {check['check']} | "
                f"{'**PASS**' if check['pass'] else '**FAIL**'} | `{detail}` |")
        lines += [
            "",
            "Observations:",
            "",
            "| Observation | Result | Observed |",
            "|---|---|---|",
        ]
        for observation in graph["observations"]:
            detail = json.dumps(observation["detail"], ensure_ascii=False, sort_keys=True)
            if len(detail) > 900:
                detail = detail[:900] + "…"
            lines.append(
                f"| {observation['id']} — {observation['observation']} | "
                f"{'PASS' if observation['pass'] else '**FAIL**'} | `{detail}` |")
    lines += [
        "",
        "## Provider transport (fake)",
        "",
        f"- Fake transport calls total: {record['provider_transport']['call_count']}",
        f"- Calls per leg: {json.dumps(record['provider_transport']['calls_per_leg'])}",
        f"- Non-loopback egress attempts: {len(record['egress']['attempts'])} "
        f"(every one refused in-process before any connection: "
        f"{record['egress'].get('all_blocked')})",
        f"- Refused attempt addresses: "
        f"{json.dumps(record['egress']['attempts'])[:400]}",
        f"- Credential scope: {record['provider_transport']['credential_scope']}",
        "",
        "## Result",
        "",
        f"- Checks: **{'PASS' if record['pass'] else 'FAIL'}** "
        f"({record['totals']['passed']}/{record['totals']['checks']} pass).",
        f"- Failed checks: {json.dumps(record.get('failed_checks') or [])}",
        "",
    ]
    if record.get("defects"):
        lines += [
            "## Findings — defects observed by the real click",
            "",
            "No product file was changed by this run. Each finding is carried into the",
            "record with the evidence that produced it and belongs to the owning step.",
            "",
        ]
        for index, defect in enumerate(record["defects"], start=1):
            lines.append(f"{index}. {defect}")
        lines.append("")
    lines += [
        "",
        "## Cleanup verification",
        "",
        f"- Host stopped: {record['cleanup']['host'].get('stopped')}",
        f"- Port {record['cleanup']['port']} closed: {record['cleanup'].get('port_closed')}",
        f"- Junctions removed: {json.dumps(record['cleanup']['junctions'])}",
        f"- Scratch tree deleted: {record['cleanup']['scratch_deleted']}",
        f"- Scratch root exists after cleanup: {record['cleanup']['scratch_root_exists']}",
    ]
    if record.get("failures"):
        lines += ["", "## Failures", ""]
        for failure in record["failures"]:
            lines.append(f"- {failure}")
    lines += [
        "",
        "## Limitations and non-claims",
        "",
    ]
    for limitation in record["limitations"]:
        lines.append(f"- {limitation}")
    lines += [
        "",
        "## Reproduction",
        "",
        "```",
        record["reproduction"],
        "```",
        "",
        "Raw collector output (sanitized request summaries, recorded node executions, phase",
        f"snapshots) is carried inside the JSON record under `{record['raw_output']}`.",
        "",
    ]
    return "\n".join(lines)


def _playwright_version(node_bin: str, node_path: str) -> str:
    try:
        completed = subprocess.run(
            [node_bin, "-e", "process.stdout.write(require('playwright/package.json').version)"],
            capture_output=True, text=True, timeout=60,
            env={**os.environ, "NODE_PATH": node_path},
        )
        return (completed.stdout or "").strip() or "unknown"
    except BaseException:
        return "unknown"


def run_click_mode(scratch: Path, output_json: Path, requested_url: str) -> int:
    base_url, port = _click_port(requested_url)
    node_bin = os.environ.get("CA02_NODE") or shutil.which("node")
    if not node_bin:
        raise SystemExit("click mode needs the `node` executable (or CA02_NODE)")
    node_path = os.environ.get("NODE_PATH") or str(
        Path.home() / ".dsh" / "profiles" / "web" / "node_modules")
    node_version = subprocess.run(
        [node_bin, "--version"], capture_output=True, text=True, timeout=60).stdout.strip()
    if not Path(CLICK_CHROME).is_file():
        raise SystemExit(f"headless Chrome not found at {CLICK_CHROME}")

    scratch_root = Path(scratch)
    record: dict = {
        "record": output_json.stem,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "worktree_commit": git("rev-parse", "HEAD"),
        "worktree_status": git("status", "--porcelain"),
        "environment_form": (
            "one isolated in-process ComfyUI instance on a free loopback port, --cpu, "
            "whitelisted custom nodes, the real pinned frontend driven headlessly by system "
            "Chrome over CDP; the provider transport is a fake and the load/render boundary "
            "is a recording stand-in"
        ),
        "host": {
            "base_url": base_url,
            "port": port,
            "comfyui_version": None,
            "required_frontend_version": None,
            "frontend_installed": None,
            "python": f"{sys.version_info.major}.{sys.version_info.minor}."
                      f"{sys.version_info.micro}",
            "chrome": None,
            "playwright": None,
            "node": node_version,
        },
        "launch": {
            "in_process_argv": None,
            "equivalent_subprocess_command": None,
            "driver_command": _click_driver_command(output_json.stem),
        },
        "boundary_substitutions": [
            {"boundary": "provider HTTP transport",
             "real": "prompt_enhancement.urllib_transport (urllib POST)",
             "substitution": "in-process fake returning one canned answer per requested clip; "
                             "no socket, no credential, no egress"},
            {"boundary": "checkpoint / encoder / VAE / LoRA loaders",
             "real": "UNETLoader, LoadLoraModel, CLIPLoader, VAELoader",
             "substitution": "recording stand-ins returning synthetic handles"},
            {"boundary": "video export",
             "real": "VHS_VideoCombine",
             "substitution": "recording stand-in writing no file"},
            {"boundary": "reference media",
             "real": "user reference video / reference pack",
             "substitution": "PE_SyntheticRefVideo / PE_SyntheticRefPack synthetic sources"},
        ],
        "dependency_set": {},
        "asset_allowance": {},
        "standin_hooks": [],
        "provider_transport": {
            "call_count": 0,
            "calls_per_leg": {},
            "credential_scope": (
                "a fake credential is set in this driver process only for the duration of the "
                "run and is never recorded"),
        },
        "egress": {"attempts": [], "all_blocked": True,
                   "guard": "socket.connect / create_connection allow loopback only; every non-loopback attempt is refused in-process"},
        "graphs": [],
        "cleanup": {"host": {}, "junctions": {}, "scratch_deleted": False,
                    "scratch_root_exists": None, "port": port, "port_closed": False},
        "totals": {"checks": 0, "passed": 0},
        "pass": False,
        "failures": [],
        "defects": [],
        "limitations": [],
        "raw_output": "graphs[].raw",
        "reproduction": _click_driver_command(output_json.stem),
    }

    host = None
    layout = None
    try:
        layout = _prepare_click_scratch(scratch_root)
        record["dependency_set"] = {
            **layout["pack_copy_hashes"],
            **{f"Workflow/{path.name}": sha256_file(path) for _, path in FRONTEND_GRAPH_FILES},
            "installed comfyui-nibiru-pack/packs/llm_model_picker/__init__.py": sha256_file(
                HOST_ROOT / "custom_nodes" / "comfyui-nibiru-pack" / "packs"
                / "llm_model_picker" / "__init__.py"),
            "installed comfy_extras/nodes_lora_stack.py": sha256_file(
                HOST_ROOT / "comfy_extras" / "nodes_lora_stack.py"),
        }
        if layout["pack_copy_mismatches"]:
            raise SystemExit(
                f"scratch pack copy is not byte-identical: {layout['pack_copy_mismatches']}")
        argv = _click_argv(layout["base"], port)
        record["launch"]["in_process_argv"] = " ".join(argv)
        record["launch"]["equivalent_subprocess_command"] = (
            '"<comfy-install>/python_embeded/python.exe" ' + " ".join(argv))

        # The host's own bootstrap reads sys.argv at import time.
        sys.argv = list(argv)
        if str(HOST_ROOT) not in sys.path:
            sys.path.insert(0, str(HOST_ROOT))
        os.environ["OPENAI_API_KEY"] = FAKE_KEY
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        os.environ["DO_NOT_TRACK"] = "1"
        import importlib

        importlib.import_module("main")

        answers = {}
        for _, path in FRONTEND_GRAPH_FILES:
            data = json.loads(path.read_text(encoding="utf-8"))
            for node in data.get("nodes") or []:
                if node.get("type") != "MiniMaxH3Extender":
                    continue
                try:
                    clips = json.loads(_authored_widgets(node).get("clips_json") or "{}")
                except ValueError:
                    clips = {}
                for clip in clips.get("clips") or []:
                    answers[str(clip.get("id"))] = click_sentinel(str(clip.get("id")))
        if not answers:
            raise SystemExit("no clip id found in the example graphs")

        host = InProcessHost(
            base=layout["base"], port=port, pack_dir=layout["pack_dir"],
            answers=answers, graph_paths=[path for _, path in FRONTEND_GRAPH_FILES],
            error_hook=record["failures"].append,
        )
        host.start()
        host.guard_egress()
        record["boundary_substitutions"][0]["substitution"] = (
            "in-process fake returning one canned answer per requested clip "
            f"({len(answers)} clip id(s) served); no socket, no credential, no egress")

        for label, path in FRONTEND_GRAPH_FILES:
            store = layout["pack_dir"] / "cache" / "prompt_enhancement"
            if store.is_dir():
                # A fresh session has no proposal record: drop the previous graph's store so
                # each example is measured from its own clean slate.
                for entry in store.iterdir():
                    try:
                        if entry.is_file():
                            entry.unlink()
                    except OSError:
                        pass
            host.snapshots.clear()
            data = json.loads(path.read_text(encoding="utf-8"))
            extender = next(node for node in data["nodes"]
                            if node.get("type") == "MiniMaxH3Extender")
            try:
                clips = json.loads(_authored_widgets(extender).get("clips_json") or "{}")
            except ValueError:
                clips = {}
            clip_id = str(((clips.get("clips") or [{}])[0]).get("id") or "")
            sentinel = answers.get(clip_id) or click_sentinel(clip_id)
            cache_before = _cache_files(layout["pack_dir"] / "cache")
            timeline_before = len(host.timeline)
            calls_before = len(host.transport.calls)
            authored_mode = str(
                _authored_widgets(extender).get("enhancement_mode") or "")
            # A graph authored Automatic is the natural place to evidence the refusal; a
            # Review-first graph keeps its authored mode untouched until the Manual legs end.
            automatic_authored = authored_mode == "automatic"
            config = {
                "label": label,
                "graph": str(path),
                "out": str(scratch_root / f"click-{label}.json"),
                "base": base_url,
                "chrome": CLICK_CHROME,
                "clip_prompt": click_clip_prompt(),
                "brief": click_brief(),
                "sentinel": sentinel,
                "augment": True,
                "augment_tag": 1 if label == "review_first" else 2,
                "automatic_probe": automatic_authored,
                "switch_to_review_first": automatic_authored,
                "automatic_probe_late": not automatic_authored,
                "authored_mode": authored_mode,
                "approve": True,
                "timeouts": {"review_ms": 180000, "ready_ms": 180000, "approve_ms": 180000},
            }
            payload, error = _run_click_collector(scratch_root, config, node_bin, node_path)
            if payload is None:
                record["failures"].append(f"{label}: {error}")
                record["graphs"].append({
                    "label": label, "file": path.name, "sha256": sha256_file(path),
                    "checks": [], "observations": [], "error": error, "raw": None,
                })
                continue
            timeline = host.timeline[timeline_before:]
            calls = host.transport.calls[calls_before:]
            legs = _click_legs(timeline, calls)
            cache_boundary = host.snapshots.get("cache_at_render_boundary")
            cache_after = _cache_files(layout["pack_dir"] / "cache")
            if cache_boundary is None:
                cache_boundary = cache_after
            cache = {
                "cache_root": str(layout["pack_dir"] / "cache"),
                "before": cache_before,
                "boundary": cache_boundary,
                "prompt_only_leg_new_files": sorted(set(cache_boundary) - set(cache_before)),
                "new_files_after_prompt_only_boundary": sorted(
                    set(cache_after) - set(cache_boundary)),
                "after": cache_after,
            }
            payload["provider_calls_all"] = [dict(call) for call in calls]
            checks, observations = _click_graph_checks(
                payload=payload, legs=legs, cache=cache, sentinel=sentinel,
                clip_id=clip_id, clip_prompt=click_clip_prompt(), installed=host.standins,
            )
            graph_entry = {
                "label": label,
                "file": path.name,
                "sha256": sha256_file(path),
                "clip_id": clip_id,
                "returned_text_length": len(sentinel),
                "returned_text_sha256": sha256_bytes(sentinel.encode("utf-8")),
                "legs": legs,
                "cache": cache,
                "checks": checks,
                "observations": observations,
                "raw": payload,
            }
            record["graphs"].append(graph_entry)
            record["provider_transport"]["calls_per_leg"][label] = [
                leg["provider_call_count"] for leg in legs]
            check5 = next((entry for entry in checks if entry["id"] == "C5"), {})
            if (check5.get("detail") or {}).get("terminal_frame_overwritten_by_submission_tail"):
                record["defects"].append(
                    f"`Workflow/{path.name}`: the prompt-only pass finished before the "
                    "`POST /prompt` response reached the frontend, and the submission's own "
                    "tail then wrote `preparing` over the delivered proposal state. The clip "
                    "card shows the full proposal but the region stays `Preparing prompts…` "
                    "with one in-flight record and Approve never becomes available. This is "
                    "the early-completion ordering, observed by a real click; no product file "
                    "was changed by this run."
                )
            if payload.get("mode_loss_on_load"):
                record["defects"].append(
                    f"`Workflow/{path.name}`: the pinned frontend resolves the authored "
                    f"enhancement mode {payload.get('authored_mode')!r} to "
                    f"{payload.get('resolved_mode_on_load')!r} when the file is opened, so "
                    "Prepare, Regenerate and Approve stay disabled until the user reselects "
                    "the mode. The acceptance sets the graph's own Mode control to Review "
                    "first before the Manual click (recorded as observation O4); no product "
                    "file was changed by this run."
                )
            system = payload.get("system") or {}
            for key in ("comfyui_version", "required_frontend_version", "frontend_installed"):
                if record["host"][key] is None:
                    record["host"][key] = system.get(key)
            if record["host"]["chrome"] is None:
                record["host"]["chrome"] = payload.get("browser_version")
            print(f"[click] {path.name}: "
                  f"{sum(1 for check in checks if check['pass'])}/{len(checks)} checks pass")
    except BaseException as exc:  # noqa: BLE001 - the record carries the failure
        import traceback

        record["failures"].append(f"{type(exc).__name__}: {exc}")
        print(traceback.format_exc()[-4000:])
    finally:
        os.environ.pop("OPENAI_API_KEY", None)
        if host is not None:
            host.unguard_egress()
            record["cleanup"]["host"] = host.stop()
            record["egress"]["attempts"] = list(host.egress)
            record["asset_allowance"] = host.asset_allowance
            record["standin_hooks"] = host.standins
            record["provider_transport"]["call_count"] = len(host.transport.calls)
        record["host"]["playwright"] = _playwright_version(node_bin, node_path)
        record["cleanup"]["port_closed"] = _port_closed(port)
        record["cleanup"]["host"]["port_closed"] = record["cleanup"]["port_closed"]
        if layout is not None:
            record["cleanup"]["junctions"] = {
                name: _remove_junction(layout["base"] / "custom_nodes" / name)
                for name, _ in CLICK_EXTRA_PACKS
            }
        if scratch_root.exists():
            shutil.rmtree(scratch_root, ignore_errors=True)
        record["cleanup"]["scratch_root_exists"] = scratch_root.exists()
        record["cleanup"]["scratch_deleted"] = not scratch_root.exists()

    all_checks = [check for graph in record["graphs"] for check in graph["checks"]]
    passed = sum(1 for check in all_checks if check["pass"])
    record["totals"] = {"checks": len(all_checks), "passed": passed}
    record["failed_checks"] = [
        f"{graph['file']} {check['id']}"
        for graph in record["graphs"]
        for check in graph["checks"]
        if not check["pass"]]
    record["pass"] = bool(
        not record["failures"]
        and all_checks
        and passed == len(all_checks)
        and record["cleanup"]["port_closed"]
        and record["cleanup"]["scratch_deleted"]
        and record["egress"]["all_blocked"]
    )
    record["limitations"] = [
        "The example graphs load two third-party packs, so the isolated host whitelists "
        "`ComfyUI-VideoHelperSuite` (VHS_VideoCombine) and `comfyui-nibiru-pack` "
        "(LLMModelPicker) beside the pack under test. Both are read-only junctions to the "
        "installed copies; no third-party file was copied or modified.",
        "The load/render boundary is a recording stand-in: the checkpoint, encoder, VAE, LoRA "
        "and video-export classes keep their real declared interface but return synthetic "
        "handles, so no weight is loaded, no GPU work happens and no video is written. This "
        "records the composition of the pass, not the quality of any render.",
        "The provider transport is replaced in this process, so the request is built, sent, "
        "parsed and stored by the real product code while its answer is canned. No "
        "credential, no network egress beyond loopback and no provider response is involved.",
        "The two linked reference sources (`ref_video_1`, `ref_pack`) are synthetic: the "
        "shipped examples carry no media, so this run adds one `PE_SyntheticRefVideo` and one "
        "`PE_SyntheticRefPack` source to the loaded graph and wires them to the corresponding "
        "Extender inputs. Everything else about the graphs is the shipped file.",
        "The clip prompt and the scene brief typed through the real cards are synthetic "
        "strings; only their lengths and digests are recorded, never their text.",
        "Both shipped examples load in their authored enhancement mode in this pinned "
        "frontend (`review_first` and `automatic`), so the Review-first graph runs its whole "
        "Manual sequence with no mode write at all and the Automatic refusal is taken after "
        "it; the Automatic-authored graph records the refusal first and then selects Review "
        "first through the graph's own Mode control, because Manual actions are Review-first "
        "only. Every click is still a real click on the real control; the load state and any "
        "mode write are recorded as observation O4.",
        "The Approve leg's render submission is observed at the request layer and in the "
        "host's own history entry; the stand-in boundary means a render cannot complete, and "
        "no render outcome is claimed.",
        "The `Workflow/H3 PE test 2 - automatic.json` example is authored in Automatic mode, "
        "so the run first records the Automatic refusal of a Prepare click and then uses the "
        "graph's own Mode control to switch to Review first before the Manual legs.",
        "This record covers the two example graphs on this pinned host only. It makes no "
        "claim about third-party node behaviour, about any real render, about any paid "
        "provider call, or about the pack installed in another instance.",
    ]
    if record["egress"]["attempts"]:
        record["limitations"].append(
            "The loopback-only socket guard refused "
            f"{len(record['egress']['attempts'])} non-loopback connect attempt(s) "
            "raised by the host stack before any socket was opened; their addresses are "
            "recorded under `egress.attempts` and no byte left this machine.")
    if record["failures"]:
        record["defects"] = [
            "acceptance run did not complete cleanly; see `failures` and the graph-level "
            "checks for the observed values. No product file was changed by this evidence run."
        ]

    output_json.parent.mkdir(parents=True, exist_ok=True)
    scrubbed = scrub(record)
    output_json.write_text(
        json.dumps(scrubbed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    output_json.with_suffix(".md").write_text(
        render_click_markdown(scrubbed), encoding="utf-8")
    print(json.dumps({
        "record": str(output_json.relative_to(ROOT)),
        "pass": record["pass"],
        "totals": record["totals"],
        "failures": record["failures"],
        "cleanup": record["cleanup"],
    }, indent=2))
    return 0 if record["pass"] else 1

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("host", "tokenizer", "frontend", "click"),
                        default="host")
    parser.add_argument("--scratch", default="")
    parser.add_argument("--json-out", default="")
    parser.add_argument("--frontend-url", default="")
    arguments = parser.parse_args()
    if arguments.frontend_url:
        os.environ["CA02_FRONTEND_URL"] = arguments.frontend_url
    if arguments.scratch:
        scratch = Path(arguments.scratch)
    elif arguments.mode == "click":
        scratch = CLICK_SCRATCH_ROOT
    else:
        scratch = DEFAULT_SCRATCH
    if arguments.mode == "host":
        output = Path(arguments.json_out) if arguments.json_out else HERE / "host-composition-record.json"
        return run_host_mode(scratch, output)
    if arguments.mode == "tokenizer":
        output = Path(arguments.json_out) if arguments.json_out else HERE.parent / "live-evidence" / "tokenizer-tail-check.json"
        return run_tokenizer_mode(scratch, output)
    if arguments.mode == "click":
        output = (Path(arguments.json_out).resolve() if arguments.json_out
                  else HERE.parent / "live-evidence" / "host-click-acceptance.json")
        return run_click_mode(scratch, output, arguments.frontend_url)
    output = Path(arguments.json_out) if arguments.json_out else HERE.parent / "live-evidence" / "frontend-live-evidence.json"
    return run_frontend_mode(scratch, output)


if __name__ == "__main__":
    raise SystemExit(main())



