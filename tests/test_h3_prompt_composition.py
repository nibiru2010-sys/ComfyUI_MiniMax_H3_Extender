"""CPU-only tests for the Extender's prompt-only host seam (plan step CA02-01).

Covers the pack-side half of the prompt-only composition:

* the pack-private sink node contract (``OUTPUT_NODE``, ``DEV_ONLY``, one
  socket-only ``state`` input, no outputs, no side effect) and its module
  registration surface;
* the client-shaped API copy the frontend will submit - the real Extender node
  entry plus exactly one sink entry linked to the Extender's ``status`` output
  (index 3), with ``partial_execution_targets`` naming only that sink - and the
  pack-side facts that copy depends on.  Host admission, ``prompt_no_outputs``,
  output exclusion, ``ui`` delivery and cache hits are deliberately *not*
  modelled here: step 09's installed-host composition record owns them (AC1,
  R1-B4);
* the non-action resolution of the eleven newly-lazy render-only inputs
  (Ref2VA and FL2VA): each is requested exactly when it is linked-but-unresolved
  (``None``), never when it is absent (``_LAZY_UNCONNECTED``) and never when it
  is already resolved, so a normal Queue resolves all eleven exactly as today;
* the ``INPUT_TYPES`` order preservation with the one appended trailing
  ``bulk_randomize_seeds`` widget.

Loading follows the existing standalone fixtures: the parsed AST of
``extender.py`` is executed in a namespace with injected collaborators
(``tests/test_prompt_enhancement_flow.py:build_namespace``), and the host-free
sink module is loaded through ``importlib`` as an isolated module
(``tests/test_prompt_enhancement_render.py:load_seam``), so nothing here imports
``torch``, ``comfy`` or a ComfyUI server.  Every fixture is synthetic: no
network, no provider, no GPU, no H3 weights, no user media and no host process.
"""

from __future__ import annotations

import ast
import builtins
import importlib.util
import inspect
import json
import sys
import types
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import prompt_enhancement as pe  # noqa: E402

# Host constants duplicated on purpose: the standalone suite never imports extender.py.
REF_PACK_TYPE = "H3_REF_PACK"
PROMPT_PACK_TYPE = "H3_PROMPT_PACK"
DEFAULT_MEGAPIXELS = 0.40
MAX_REFERENCE_SLOTS = 9

SINK_MODULE_FILE = "h3_prompt_sink.py"
SINK_CLASS_NAME = "MiniMaxH3PromptSink"
EXTENDER_CLASS_NAME = "MiniMaxH3Extender"
SINK_INPUT_NAME = "state"
STATUS_OUTPUT_INDEX = 3
CONTROL_WIDGET = "bulk_randomize_seeds"

EXTENDER_NODE_ID = "12"
SINK_NODE_ID = "9001"

# The eleven render-only inputs that become lazy in this step.  ``model`` and
# ``fl2va_model`` are deliberately absent: they were already lazy and are outside
# the set (``reports/input-classification.md:41``).
NEWLY_LAZY_INPUTS = (
    "clip",
    "vae",
    "audio_vae",
    "ref_video_fps_1",
    "ref_video_audio_1",
    "ref_video_fps_2",
    "ref_video_audio_2",
    "ref_video_fps_3",
    "ref_video_audio_3",
    "sigmas",
    "continue_existing_video",
)

# The pinned pre-change key order, recorded from the file at the plan pin.  These are
# duplicated literals (not imported from another test module) because this module owns
# the compatibility assertion for the appended widget as well.
PINNED_REQUIRED_ORDER = [
    "model",
    "clip",
    "vae",
    "run_mode",
    "width",
    "height",
    "ref_image_size",
    "steps",
    "sampler_name",
    "scheduler",
    "denoise",
    "context_length",
    "audio_context_length",
    "clips_json",
    "resolution_mode",
    "megapixels",
    "refs_json",
    "generation_mode",
    "motion_context",
    "refine_enabled",
    "refine_scale",
    "refine_steps",
    "refine_denoise",
]
PINNED_OPTIONAL_ORDER = [
    "fl2va_model",
    "audio_vae",
    "ref_audio",
    "ref_audio_1",
    "ref_audio_2",
    "ref_audio_3",
    "ref_video_1",
    "ref_video_fps_1",
    "ref_video_audio_1",
    "ref_video_2",
    "ref_video_fps_2",
    "ref_video_audio_2",
    "ref_video_3",
    "ref_video_fps_3",
    "ref_video_audio_3",
    "ref_pack",
    "prompt_pack",
    "sigmas",
    "continue_existing_video",
]
# The pre-change trailing enhancement widgets plus this step's one appended widget.
PINNED_TAIL_ORDER = [
    "enhancement_mode",
    "scene_brief",
    "enhancement_system_prompt",
    "enhancement_model",
    "enhancement_refresh",
    "enhancement_approval",
    CONTROL_WIDGET,
]

# Every pre-existing (pre-CA-02) declaration, byte-identical to the pinned file.  A value
# that moved would already break the order pin above; this pin additionally proves the
# *declarations* did not move or gain attributes while the widget was appended.
PINNED_DECLARATIONS = {
    # required
    "model": (
        "MODEL",
        {
            "lazy": True,
            "tooltip": "MiniMax H3 Ref2VA model. Evaluated only while MODE is REF2VA.",
        },
    ),
    "clip": ("CLIP", {}),
    "vae": ("VAE", {}),
    "run_mode": (["clip_by_clip", "full_batch"], {"default": "clip_by_clip"}),
    "width": (
        "INT",
        {
            "default": 896,
            "min": 32,
            "max": 4096,
            "step": 32,
            "tooltip": (
                "Manual resolution width, also used as Auto fallback when no "
                "internal image reference is loaded."
            ),
        },
    ),
    "height": (
        "INT",
        {
            "default": 576,
            "min": 32,
            "max": 4096,
            "step": 32,
            "tooltip": (
                "Manual resolution height, also used as Auto fallback when no "
                "internal image reference is loaded."
            ),
        },
    ),
    "ref_image_size": (["match", "max"], {"default": "match"}),
    "steps": ("INT", {"default": 4, "min": 1, "max": 10000, "step": 1}),
    "sampler_name": (["euler", "dpmpp_2m"], {"default": "euler"}),
    "scheduler": (["simple", "karras"], {"default": "simple"}),
    "denoise": ("FLOAT", {"default": 1.0, "min": 0.01, "max": 1.0, "step": 0.01}),
    "context_length": (["22", "5", "39", "56"], {"default": "22"}),
    "audio_context_length": ("INT", {"default": 0, "min": 0, "max": 240, "step": 1}),
    "clips_json": ("STRING", {"default": "{}", "multiline": True}),
    "resolution_mode": (
        ["auto_from_ref", "manual"],
        {
            "default": "auto_from_ref",
            "tooltip": (
                "Auto uses internal Ref 1 as the aspect-ratio guide; with no "
                "internal image references it falls back to width/height."
            ),
        },
    ),
    "megapixels": (
        "FLOAT",
        {
            "default": DEFAULT_MEGAPIXELS,
            "min": 0.01,
            "max": 16.0,
            "step": 0.01,
            "tooltip": (
                "Target total pixels for Auto resolution. Auto and Manual canvases "
                "use the MiniMax H3 32-pixel grid; Auto snaps downward without "
                "exceeding the requested pixel budget."
            ),
        },
    ),
    "refs_json": ("STRING", {"default": "{}", "multiline": True}),
    "generation_mode": (["ref2va", "fl2va"], {"default": "ref2va"}),
    "motion_context": (
        "BOOLEAN",
        {
            "default": True,
            "tooltip": (
                "Ref2VA only: chain clips with Motion Context. Disable for "
                "independent random-access clips."
            ),
        },
    ),
    "refine_enabled": (
        "BOOLEAN",
        {
            "default": False,
            "tooltip": (
                "Direct latent upscale/refine mode. Changing this setting "
                "invalidates generated clips."
            ),
        },
    ),
    "refine_scale": ("FLOAT", {"default": 1.5, "min": 1.0, "max": 2.0, "step": 0.05}),
    "refine_steps": ("INT", {"default": 4, "min": 1, "max": 100, "step": 1}),
    "refine_denoise": (
        "FLOAT",
        {"default": 0.30, "min": 0.01, "max": 1.0, "step": 0.01},
    ),
    # optional
    "fl2va_model": (
        "MODEL",
        {
            "forceInput": True,
            "lazy": True,
            "tooltip": "Optional MiniMax H3 FL2VA model. Evaluated only while MODE is FL2VA.",
        },
    ),
    "audio_vae": ("VAE", {"forceInput": True}),
    "ref_audio": (
        "AUDIO",
        {
            "forceInput": True,
            "tooltip": (
                "Legacy alias of ref_audio_1. Kept for older workflows; new "
                "workflows should prefer ref_audio_1..ref_audio_3."
            ),
        },
    ),
    "ref_audio_1": (
        "AUDIO",
        {
            "forceInput": True,
            "tooltip": (
                "Optional MiniMax H3 standalone reference audio 1. Up to three "
                "standalone audio references are supported."
            ),
        },
    ),
    "ref_audio_2": (
        "AUDIO",
        {
            "forceInput": True,
            "tooltip": "Optional MiniMax H3 standalone reference audio 2.",
        },
    ),
    "ref_audio_3": (
        "AUDIO",
        {
            "forceInput": True,
            "tooltip": "Optional MiniMax H3 standalone reference audio 3.",
        },
    ),
    "ref_video_1": (
        "IMAGE",
        {
            "forceInput": True,
            "tooltip": (
                "Optional MiniMax H3 reference video 1 as an IMAGE frame batch. H3 "
                "expects 24 fps; use ref_video_fps_1 when the source batch came "
                "from another frame rate. Use <Video 1> in prompts."
            ),
        },
    ),
    "ref_video_fps_1": (
        "FLOAT",
        {
            "forceInput": True,
            "tooltip": (
                "Optional source FPS from Get Video Components for ref_video_1. "
                "When disconnected the Extender assumes the IMAGE batch is already "
                "24 fps."
            ),
        },
    ),
    "ref_video_audio_1": (
        "AUDIO",
        {"forceInput": True, "tooltip": "Optional soundtrack of ref_video_1."},
    ),
    "ref_video_2": (
        "IMAGE",
        {
            "forceInput": True,
            "tooltip": (
                "Optional MiniMax H3 reference video 2 as an IMAGE frame batch. H3 "
                "expects 24 fps; use ref_video_fps_2 when the source batch came "
                "from another frame rate. Use <Video 2> in prompts."
            ),
        },
    ),
    "ref_video_fps_2": (
        "FLOAT",
        {
            "forceInput": True,
            "tooltip": (
                "Optional source FPS from Get Video Components for ref_video_2. "
                "When disconnected the Extender assumes the IMAGE batch is already "
                "24 fps."
            ),
        },
    ),
    "ref_video_audio_2": (
        "AUDIO",
        {"forceInput": True, "tooltip": "Optional soundtrack of ref_video_2."},
    ),
    "ref_video_3": (
        "IMAGE",
        {
            "forceInput": True,
            "tooltip": (
                "Optional MiniMax H3 reference video 3 as an IMAGE frame batch. H3 "
                "expects 24 fps; use ref_video_fps_3 when the source batch came "
                "from another frame rate. Use <Video 3> in prompts."
            ),
        },
    ),
    "ref_video_fps_3": (
        "FLOAT",
        {
            "forceInput": True,
            "tooltip": (
                "Optional source FPS from Get Video Components for ref_video_3. "
                "When disconnected the Extender assumes the IMAGE batch is already "
                "24 fps."
            ),
        },
    ),
    "ref_video_audio_3": (
        "AUDIO",
        {"forceInput": True, "tooltip": "Optional soundtrack of ref_video_3."},
    ),
    "ref_pack": (
        REF_PACK_TYPE,
        {
            "tooltip": (
                "Optional external image-reference pack. Connected Ref N slots are "
                "imported into the matching internal Ref N slots on Queue; empty "
                "slots leave internal references untouched."
            )
        },
    ),
    "prompt_pack": (
        PROMPT_PACK_TYPE,
        {
            "tooltip": (
                "Optional external prompt pack. New/changed packs are imported into "
                "the normal clip textareas and synchronize the clip count."
            )
        },
    ),
    "sigmas": (
        "SIGMAS",
        {
            "tooltip": (
                "Optional external SIGMAS schedule. When connected, "
                "steps/scheduler are ignored; connect the matching patched MODEL "
                "upstream."
            )
        },
    ),
    "continue_existing_video": (
        "VIDEO",
        {
            "forceInput": True,
            "tooltip": (
                "Optional existing source video to continue as locked Clip 0. Use a "
                "native file-backed Load Video output; choose the working resize on "
                "the Clip 0 card."
            ),
        },
    ),
    "enhancement_mode": (
        ["off", "automatic", "review_first"],
        {
            "default": "off",
            "tooltip": (
                "Prompt enhancement: off keeps the original path. automatic "
                "prepares and renders in one Queue; review_first prepares read-only "
                "prompts and waits for Approve and generate. Requires MODE: REF2VA "
                "with MOTION: OFF and run_mode=full_batch, and no wired Prompt Pack."
            ),
        },
    ),
    "scene_brief": (
        "STRING",
        {
            "default": "",
            "multiline": True,
            "tooltip": (
                "One scene brief shared by every clip. Used only when prompt "
                "enhancement is enabled."
            ),
        },
    ),
    "enhancement_system_prompt": (
        "STRING",
        {
            "default": "",
            "multiline": True,
            "tooltip": (
                "System prompt for prompt enhancement; normally wired from the "
                "Prompt Library. Sent online only when a proposal request is "
                "actually needed."
            ),
        },
    ),
    "enhancement_model": (
        "STRING",
        {
            "default": "",
            "tooltip": (
                "Model string for prompt enhancement (the LLMModelPicker model "
                "output). The destination is fixed server-side; no base URL is "
                "accepted here."
            ),
        },
    ),
    "enhancement_refresh": (
        "INT",
        {
            "default": 0,
            "min": 0,
            "step": 1,
            "tooltip": "Explicit user revision: incrementing it requests a fresh full proposal.",
        },
    ),
    "enhancement_approval": (
        "STRING",
        {
            "default": "",
            "tooltip": (
                "Opaque one-shot proposal identity written by Approve and generate "
                "for exactly one submission. Never persisted into the saved graph, "
                "never trusted."
            ),
        },
    ),
}

# The pinned registration surface.  Pre-existing keys must never be removed or renamed.
PRE_EXISTING_REGISTRY = {
    "MiniMaxH3TailFromLatent": "node.py",
    "MiniMaxH3Extender": "extender.py",
    "MiniMaxH3PromptPackBridge": "prompt_bridge.py",
    "MiniMaxH3ReferencePackBridge": "reference_bridge.py",
}
NEW_REGISTRY = {SINK_CLASS_NAME: SINK_MODULE_FILE}


# --------------------------------------------------------------------------------------
# loading helpers (AST-plus-namespace, exactly like tests/test_prompt_enhancement_flow.py)
# --------------------------------------------------------------------------------------
def module_tree(name="extender.py"):
    return ast.parse((ROOT / name).read_text(encoding="utf-8"))


def class_node(tree, name):
    return next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)


def method_node(tree, class_name, method_name):
    cls = class_node(tree, class_name)
    return next(
        n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == method_name
    )


def function_node(tree, name):
    return next(
        n
        for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name
    )


def exec_definition(node, namespace, filename="extender.py"):
    exec(
        compile(ast.Module(body=[node], type_ignores=[]), filename, "exec"),
        namespace,
    )


def _state_json_stub(clips, *args, **kwargs):
    return json.dumps({"version": 2, "clips": clips}, sort_keys=True)


def run_input_types():
    """Execute the real ``MiniMaxH3Extender.INPUT_TYPES`` body without the host."""
    node = method_node(module_tree(), EXTENDER_CLASS_NAME, "INPUT_TYPES")
    node.decorator_list = []
    namespace = {
        "__builtins__": builtins,
        "comfy": types.SimpleNamespace(
            samplers=types.SimpleNamespace(
                SAMPLER_NAMES=["euler", "dpmpp_2m"],
                SCHEDULER_NAMES=["simple", "karras"],
            )
        ),
        "pe": pe,
        "DEFAULT_MEGAPIXELS": DEFAULT_MEGAPIXELS,
        "REF_PACK_TYPE": REF_PACK_TYPE,
        "PROMPT_PACK_TYPE": PROMPT_PACK_TYPE,
        "_state_json": _state_json_stub,
        "_default_clip": lambda index=0: {"id": f"clip_{index + 1}"},
        "_refs_json": lambda refs: "{}",
        "_empty_refs": lambda: [None] * MAX_REFERENCE_SLOTS,
        "list": list,
    }
    exec_definition(node, namespace)
    return namespace["INPUT_TYPES"](
        types.SimpleNamespace(__name__=EXTENDER_CLASS_NAME)
    )


class LazyUnconnected:
    """Stand-in for ``extender._LAZY_UNCONNECTED`` (extender.py:143-155)."""

    def __repr__(self):
        return "<unconnected>"


class RaisingValue:
    """A resolved value any dereference of would fail the test immediately."""

    def __getattr__(self, name):
        raise AssertionError(f"check_lazy_status dereferenced a value ({name})")

    def __bool__(self):
        raise AssertionError("check_lazy_status truth-tested a value")

    def __eq__(self, other):
        raise AssertionError("check_lazy_status compared a value by equality")

    __hash__ = object.__hash__


def normalize_generation_mode(value):
    """The real pure helper, AST-extracted from ``fl2va_engine.py``."""
    node = function_node(module_tree("fl2va_engine.py"), "normalize_mode")
    namespace = {"__builtins__": builtins}
    exec_definition(node, namespace, "fl2va_engine.py")
    return namespace["normalize_mode"](value)


_COMPILED_CHECK_LAZY_STATUS = None


def compiled_check_lazy_status():
    """The real ``MiniMaxH3Extender.check_lazy_status`` function, without the host."""
    global _COMPILED_CHECK_LAZY_STATUS
    if _COMPILED_CHECK_LAZY_STATUS is None:
        node = method_node(module_tree(), EXTENDER_CLASS_NAME, "check_lazy_status")
        assert isinstance(node, ast.FunctionDef)
        node.decorator_list = []
        namespace = {
            "__builtins__": builtins,
            "_LAZY_UNCONNECTED": LazyUnconnected(),
            "_normalize_generation_mode": normalize_generation_mode,
        }
        exec_definition(node, namespace)
        _COMPILED_CHECK_LAZY_STATUS = namespace["check_lazy_status"]
    return _COMPILED_CHECK_LAZY_STATUS


def check_lazy_status(**kwargs):
    """Call the hook with ``cls`` bound to a throwaway object (it never uses ``cls``)."""
    return compiled_check_lazy_status()(types.SimpleNamespace(), **kwargs)


def load_isolated(name, filename):
    """Load a pack module that has no host imports, isolated in ``sys.modules``."""
    loader = SourceFileLoader(name, str(ROOT / filename))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    previous = sys.modules.get(name)
    sys.modules[name] = module
    try:
        loader.exec_module(module)
    finally:
        if previous is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous
    return module


def sink_module():
    """Load ``h3_prompt_sink.py`` as an isolated, host-free module."""
    return load_isolated("ca02_h3_prompt_sink", SINK_MODULE_FILE)


def _mapping_keys(module_name, export):
    tree = module_tree(f"{module_name}.py")
    node = next(
        (
            n
            for n in tree.body
            if isinstance(n, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == export
                for target in n.targets
            )
        ),
        None,
    )
    if node is None:
        return []
    return [key.value for key in node.value.keys if isinstance(key, ast.Constant)]


def _stub_pack_module(qualified_name):
    """A stub pack module exposing each real export's mapping keys as sentinels."""
    module_name = qualified_name.rsplit(".", 1)[-1]
    stub = types.ModuleType(qualified_name)
    for export in ("NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"):
        setattr(
            stub,
            export,
            {
                key: f"{module_name}:{key}"
                for key in _mapping_keys(module_name, export)
            },
        )
    return stub


def imported_pack_modules():
    """Every sibling pack module the real ``__init__.py`` imports."""
    tree = module_tree("__init__.py")
    return [
        node.module
        for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module
    ]


def registry_sources():
    """Map every registry key the real ``__init__.py`` exports to its source module."""
    tree = module_tree("__init__.py")
    aliases = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                aliases[alias.asname or alias.name] = (node.module, alias.name)
    registry = {}
    for node in tree.body:
        if not (
            isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "NODE_CLASS_MAPPINGS"
                for target in node.targets
            )
        ):
            continue
        for value in node.value.values:
            assert isinstance(value, ast.Name) and value.id in aliases, ast.dump(value)
            module_name, export = aliases[value.id]
            for key in _mapping_keys(module_name, export):
                registry[key] = f"{module_name}.py"
    return registry


def package_registry():
    """The real ``__init__.py`` executed with stub pack modules (no host imports).

    The module is registered under its own name first so ``__init__.py``'s relative
    ``from .node import ...`` statements resolve against the stubs.  Its package
    ``__path__`` points at an empty directory so the real sibling modules can never be
    imported from disk by accident.
    """
    import tempfile

    name = "ca02_pack_registry"
    stubbed = [f"{name}.{module}" for module in sorted(set(imported_pack_modules()))]
    with tempfile.TemporaryDirectory() as empty:
        spec = importlib.util.spec_from_file_location(
            name,
            str(ROOT / "__init__.py"),
            submodule_search_locations=[empty],
        )
        module = importlib.util.module_from_spec(spec)
        saved = {stub: sys.modules.get(stub) for stub in stubbed}
        saved[name] = sys.modules.get(name)
        try:
            for stub in stubbed:
                sys.modules[stub] = _stub_pack_module(stub)
            sys.modules[name] = module
            spec.loader.exec_module(module)
        finally:
            for stub, previous in saved.items():
                if previous is None:
                    sys.modules.pop(stub, None)
                else:
                    sys.modules[stub] = previous
    return module


# --------------------------------------------------------------------------------------
# scenario 1: the sink node contract
# --------------------------------------------------------------------------------------
def test_sink_declares_the_output_node_contract():
    assert (ROOT / SINK_MODULE_FILE).is_file(), "the pack must ship h3_prompt_sink.py"
    module = sink_module()
    sink = getattr(module, SINK_CLASS_NAME)

    assert sink.OUTPUT_NODE is True
    assert sink.DEV_ONLY is True
    assert sink.RETURN_TYPES == ()
    assert sink.RETURN_NAMES == ()
    assert sink.FUNCTION == "consume"
    assert sink.CATEGORY == "MiniMax H3"
    assert isinstance(sink.DESCRIPTION, str) and sink.DESCRIPTION.strip()
    assert "pack-internal" in sink.DESCRIPTION.lower()

    declared = sink.INPUT_TYPES()
    assert set(declared) == {"required"}
    assert list(declared["required"]) == [SINK_INPUT_NAME]
    kind, options = declared["required"][SINK_INPUT_NAME]
    assert kind == "STRING"
    assert options["forceInput"] is True
    assert isinstance(options.get("tooltip"), str) and options["tooltip"].strip()
    # Socket-only: no widget-producing attribute may ever serialize a value.
    for forbidden in ("default", "multiline", "min", "max", "step", "display"):
        assert forbidden not in options

    parameters = list(inspect.signature(getattr(sink, sink.FUNCTION)).parameters)
    assert parameters == ["self", SINK_INPUT_NAME]

    class RaisingState:
        """Any dereference, truth test, iteration or format of ``state`` raises."""

        def __getattr__(self, name):
            raise AssertionError(f"consume() dereferenced state.{name}")

        def __bool__(self):
            raise AssertionError("consume() truth-tested state")

        def __iter__(self):
            raise AssertionError("consume() iterated state")

        def __repr__(self):
            raise AssertionError("consume() formatted state")

    before = dict(vars(module))
    assert sink().consume(RaisingState()) == {}
    assert vars(module) == before


def test_sink_module_export_mappings():
    module = sink_module()
    assert set(module.NODE_CLASS_MAPPINGS) == {SINK_CLASS_NAME}
    assert module.NODE_CLASS_MAPPINGS[SINK_CLASS_NAME] is getattr(module, SINK_CLASS_NAME)
    assert SINK_CLASS_NAME in module.NODE_DISPLAY_NAME_MAPPINGS
    display = module.NODE_DISPLAY_NAME_MAPPINGS[SINK_CLASS_NAME]
    assert isinstance(display, str) and display.strip()


# --------------------------------------------------------------------------------------
# scenario 2: registration through the pack's own ``__init__``
# --------------------------------------------------------------------------------------
def test_pack_registers_the_sink_and_keeps_every_existing_key():
    package = package_registry()
    assert package.WEB_DIRECTORY == "./web"

    sources = registry_sources()
    expected = {**PRE_EXISTING_REGISTRY, **NEW_REGISTRY}
    for key, module_file in expected.items():
        assert sources.get(key) == module_file, key

    class_mappings = package.NODE_CLASS_MAPPINGS
    display_mappings = package.NODE_DISPLAY_NAME_MAPPINGS
    assert set(class_mappings) == set(sources)
    assert set(display_mappings) == set(sources)
    assert SINK_CLASS_NAME in class_mappings
    assert SINK_CLASS_NAME in display_mappings

    # The real sink class is the one the mapping resolves to.
    registry_stub = class_mappings[SINK_CLASS_NAME]
    assert registry_stub == f"{SINK_MODULE_FILE[:-3]}:{SINK_CLASS_NAME}"


# --------------------------------------------------------------------------------------
# scenario 3: the client-shaped API copy (pack-side facts only, not a host model)
# --------------------------------------------------------------------------------------
def client_shaped_api_copy():
    """The API prompt the frontend will submit for a prompt-only pass.

    Shape only: this is the data the client writes, not a host admission model.  Host
    admission, ``prompt_no_outputs``, output exclusion, ``ui`` delivery and cache
    behaviour are step 09's installed-host composition record (AC1, R1-B4).
    """
    return {
        "prompt": {
            EXTENDER_NODE_ID: {
                "class_type": EXTENDER_CLASS_NAME,
                "inputs": {
                    "generation_mode": "ref2va",
                    "enhancement_mode": "review_first",
                },
            },
            SINK_NODE_ID: {
                "class_type": SINK_CLASS_NAME,
                "inputs": {SINK_INPUT_NAME: [EXTENDER_NODE_ID, STATUS_OUTPUT_INDEX]},
            },
        },
        "partial_execution_targets": [SINK_NODE_ID],
    }


def test_client_shaped_copy_targets_the_real_sink_and_status_output():
    copy = client_shaped_api_copy()
    prompt = copy["prompt"]
    extender_entry = prompt[EXTENDER_NODE_ID]
    sink_entry = prompt[SINK_NODE_ID]

    registry = package_registry().NODE_CLASS_MAPPINGS
    assert set(prompt) == {EXTENDER_NODE_ID, SINK_NODE_ID}
    assert extender_entry["class_type"] in registry
    assert sink_entry["class_type"] in registry
    assert sink_entry["class_type"] == SINK_CLASS_NAME

    # The sink class is the real, loadable class - not a fixture double.
    sink = sink_module().NODE_CLASS_MAPPINGS[SINK_CLASS_NAME]
    assert sink.__name__ == SINK_CLASS_NAME

    # The Extender is not an output node, so it can never be a legal target; the sink is.
    tree = module_tree()
    extender = class_node(tree, EXTENDER_CLASS_NAME)

    def class_assignment(class_node_, name):
        return next(
            statement
            for statement in class_node_.body
            if isinstance(statement, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == name
                for target in statement.targets
            )
        )

    extender_output = class_assignment(extender, "OUTPUT_NODE")
    assert extender_output.value.value is False
    assert sink.OUTPUT_NODE is True

    # The sink links one input - the Extender's ``status`` STRING (index 3).
    assert list(sink_entry["inputs"]) == [SINK_INPUT_NAME]
    assert sink_entry["inputs"][SINK_INPUT_NAME] == [EXTENDER_NODE_ID, STATUS_OUTPUT_INDEX]
    # Output index 3 is the ``status`` STRING (extender.py:6247-6255, read via AST).
    return_types = class_assignment(extender, "RETURN_TYPES")
    return_names = class_assignment(extender, "RETURN_NAMES")
    type_names = [
        element.value if isinstance(element, ast.Constant) else element.id
        for element in return_types.value.elts
    ]
    name_values = [element.value for element in return_names.value.elts]
    assert type_names[STATUS_OUTPUT_INDEX] == "STRING"
    assert name_values[STATUS_OUTPUT_INDEX] == "status"

    # The sink is the only target, and every target is a node in the copy.
    assert copy["partial_execution_targets"] == [SINK_NODE_ID]
    assert set(copy["partial_execution_targets"]) <= set(prompt)

    # The sink carries no serializable input value: every declared input is socket-only,
    # so neither a default nor a widget value can be written into the API copy or into a
    # saved workflow's ``widgets_values``.
    declared_inputs = sink.INPUT_TYPES()
    gathered = {
        name: spec
        for group in declared_inputs.values()
        if isinstance(group, dict)
        for name, spec in group.items()
    }
    assert list(gathered) == [SINK_INPUT_NAME]
    assert gathered[SINK_INPUT_NAME][0] == "STRING"
    assert gathered[SINK_INPUT_NAME][1]["forceInput"] is True
    assert "default" not in gathered[SINK_INPUT_NAME][1]
    # The one value in the copy is a link, never a literal.
    link = sink_entry["inputs"][SINK_INPUT_NAME]
    assert isinstance(link, list) and len(link) == 2
    assert isinstance(link[0], str) and isinstance(link[1], int)


# --------------------------------------------------------------------------------------
# scenario 4: non-action resolution of the eleven (AC8 half)
# --------------------------------------------------------------------------------------
def _all_eleven(value=None):
    return {name: value for name in NEWLY_LAZY_INPUTS}


@pytest.mark.parametrize(
    "mode, active_name, inactive_name",
    [
        ("ref2va", "model", "fl2va_model"),
        ("fl2va", "fl2va_model", "model"),
    ],
)
def test_non_action_request_all_resolves_every_newly_lazy_input(
    mode, active_name, inactive_name
):
    sentinel = LazyUnconnected()

    # Every newly-lazy input is linked-but-unresolved (None), and so is the active model.
    requested = check_lazy_status(
        generation_mode=mode,
        **{active_name: None, inactive_name: sentinel},
        **_all_eleven(None),
    )
    assert sorted(requested) == sorted([*NEWLY_LAZY_INPUTS, active_name])

    # The inactive model being None or resolved never changes the eleven.
    for inactive_value in (None, RaisingValue()):
        requested = check_lazy_status(
            generation_mode=mode,
            **{active_name: None, inactive_name: inactive_value},
            **_all_eleven(None),
        )
        assert sorted(requested) == sorted([*NEWLY_LAZY_INPUTS, active_name])

    # A resolved value is never requested, and is never dereferenced either.
    for name in NEWLY_LAZY_INPUTS:
        values = _all_eleven(sentinel)
        values[name] = RaisingValue()
        requested = check_lazy_status(
            generation_mode=mode,
            **{active_name: None, inactive_name: sentinel},
            **values,
        )
        assert requested == [active_name], name

        # The same input linked-but-unresolved is requested.
        values[name] = None
        requested = check_lazy_status(
            generation_mode=mode,
            **{active_name: None, inactive_name: sentinel},
            **values,
        )
        assert requested == [active_name, name], name


@pytest.mark.parametrize("mode", ["ref2va", "fl2va"])
def test_unconnected_lazy_inputs_are_never_requested(mode):
    sentinel = LazyUnconnected()

    # Absent (unconnected) inputs: requesting one would raise ``NodeInputError`` on the
    # host because the name is not a link in the submitted node at all.
    requested = check_lazy_status(
        generation_mode=mode,
        model=sentinel,
        fl2va_model=sentinel,
        **_all_eleven(sentinel),
    )
    assert requested == []

    # A mix: only the linked-but-unresolved ones are requested.
    mixed = {
        name: (None if name in ("clip", "sigmas") else sentinel)
        for name in NEWLY_LAZY_INPUTS
    }
    requested = check_lazy_status(
        generation_mode=mode,
        model=sentinel,
        fl2va_model=sentinel,
        **mixed,
    )
    assert requested == ["clip", "sigmas"]

    # The active model absent still short-circuits only the model request: the host
    # never asked for it because the key is absent, and the eleven still resolve.
    requested = check_lazy_status(
        generation_mode=mode,
        **{("model" if mode == "ref2va" else "fl2va_model"): sentinel},
        **_all_eleven(None),
    )
    assert requested == list(NEWLY_LAZY_INPUTS)


def test_check_lazy_status_signature_declares_every_lazy_input():
    parameters = inspect.signature(compiled_check_lazy_status()).parameters
    assert next(iter(parameters)) == "cls"
    for name in ("model", "fl2va_model", *NEWLY_LAZY_INPUTS):
        assert name in parameters, f"check_lazy_status must accept {name}"
        assert parameters[name].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
        assert parameters[name].default is not inspect.Parameter.empty, (
            f"{name} must default to the _LAZY_UNCONNECTED sentinel"
        )
    # It still tolerates the host's remaining keyword inputs.
    assert any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )


# --------------------------------------------------------------------------------------
# scenario 5: INPUT_TYPES order preservation with one appended widget
# --------------------------------------------------------------------------------------
def test_input_types_keep_every_position_and_append_one_widget():
    declared = run_input_types()

    required = list(declared["required"])
    optional = list(declared["optional"])
    assert required == PINNED_REQUIRED_ORDER
    assert optional == PINNED_OPTIONAL_ORDER + PINNED_TAIL_ORDER
    assert list(declared["hidden"]) == ["unique_id", "prompt"]

    # Exactly one appended widget, and it is the last optional entry.
    assert optional[-1] == CONTROL_WIDGET
    assert optional.count(CONTROL_WIDGET) == 1
    control = declared["optional"][CONTROL_WIDGET]
    assert control[0] == "BOOLEAN"
    assert control[1]["default"] is False
    assert isinstance(control[1]["tooltip"], str) and control[1]["tooltip"].strip()

    # ``widgets_values`` position == declaration order for every widget input (a socket
    # type is a plain string; a widget type is a STRING/INT/... kind or a combo list).
    declarations = {**declared["required"], **declared["optional"]}

    def is_widget(name):
        return isinstance(declarations[name][0], str)

    widget_names = [name for name in required + optional if is_widget(name)]
    assert widget_names[-1] == CONTROL_WIDGET
    assert widget_names.count(CONTROL_WIDGET) == 1


def test_the_eleven_gained_only_the_lazy_flag():
    declared = run_input_types()
    declared_by_name = {**declared["required"], **declared["optional"]}
    assert set(declared_by_name) == set(PINNED_DECLARATIONS) | {CONTROL_WIDGET}

    # ``clips_json``/``refs_json`` defaults come from the injected ``_state_json`` /
    # ``_refs_json`` stubs; every other item is compared literally.
    stub_defaults = {
        "clips_json": _state_json_stub([{"id": "clip_1"}]),
        "refs_json": "{}",
    }

    # Every pre-existing declaration is identical apart from the eleven ``lazy`` flags.
    for name, pinned in PINNED_DECLARATIONS.items():
        actual_kind, actual_options = declared_by_name[name]
        assert actual_kind == pinned[0], name
        expected_options = pinned[1]
        if name in NEWLY_LAZY_INPUTS:
            expected_options = {**expected_options, "lazy": True}
        if name in stub_defaults:
            assert actual_options["default"] == stub_defaults[name], name
            expected_options = {
                key: value
                for key, value in expected_options.items()
                if key != "default"
            }
            actual_options = {
                key: value
                for key, value in actual_options.items()
                if key != "default"
            }
        assert actual_options == expected_options, name

    # The eleven are lazy, in the required and in the optional group alike.
    for name in NEWLY_LAZY_INPUTS:
        assert declared_by_name[name][1]["lazy"] is True, name
    for name in ("model", "fl2va_model"):
        assert declared_by_name[name][1]["lazy"] is True, name

    # No other pre-existing input gained ``lazy``.
    lazy_names = {
        name
        for name, (_kind, options) in declared_by_name.items()
        if options.get("lazy") is True
    }
    assert lazy_names == set(NEWLY_LAZY_INPUTS) | {"model", "fl2va_model"}


def test_legacy_graph_tail_loads_the_new_widget_default():
    declared = run_input_types()
    required = list(declared["required"])
    optional = list(declared["optional"])
    declarations = {**declared["required"], **declared["optional"]}
    widget_names = [
        name for name in required + optional if isinstance(declarations[name][0], str)
    ]

    # The widget a pre-CA-02 saved graph stored, and the one this step appends.
    assert widget_names[-1] == CONTROL_WIDGET
    legacy_names = widget_names[:-1]
    assert legacy_names == [
        name
        for name in widget_names
        if name != CONTROL_WIDGET
    ]

    # A legacy ``widgets_values`` array (one short) still loads every legacy position;
    # the walk never reaches the new trailing position, whose omitted value is the
    # declared default.
    legacy_values = [f"value-for:{name}" for name in legacy_names]
    loaded = dict(zip(legacy_names, legacy_values))
    assert CONTROL_WIDGET not in loaded
    assert declared["optional"][CONTROL_WIDGET][1]["default"] is False

    # A current array carries exactly one more trailing value.
    current_values = legacy_values + [True]
    loaded = dict(zip(widget_names, current_values))
    assert loaded[CONTROL_WIDGET] is True
    assert len(current_values) == len(legacy_values) + 1
