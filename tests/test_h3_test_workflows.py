"""Structural oracle for the two sanitized, ready-to-open test graphs (CA-02 step 07).

The two example workflows under ``Workflow/`` are the operator-facing Review-first and
Automatic prompt-enhancement graphs.  This module parses them from disk and proves the
invariants plan step 07 names, without a host:

* the standard ComfyUI workflow envelope and one authoritative node inventory (the single
  usage ``Note``, the linked ``LLMModelPicker``, the native ``LoadLoraModel`` stack, the
  Extender, the Final Decode node and the AV preview combine node);
* the picker's ``model`` output linked into the Extender's ``enhancement_model`` input and
  its ``base_url`` output left unconnected (the destination is fixed server-side);
* the native LoRA stack in the pinned frontend 1.59.6 serialized row shape, with one
  enabled example row whose strength is the working graph's strength;
* the Extender's ``widgets_values`` in the order its ``INPUT_TYPES`` declares - the "no
  legacy field shifts" oracle - plus every other node class's widget cardinality;
* completely blank prompt/reference/audio content, exactly one bounded authored usage
  note, and no credential, absolute path, ``data:`` URI, base URL or private metadata;
* the internal ``MiniMaxH3PromptSink`` absent from the saved graph;
* link integrity in both directions, so the graphs open with no dangling link.

Nothing here imports ``comfy``, ``torch`` or a ComfyUI server.  The Extender and Final
Decode declarations are read with the same AST-plus-namespace loader the existing
standalone fixtures use (``tests/test_h3_prompt_composition.py:run_input_types`` and
``tests/test_prompt_enhancement_flow.py``), so the suite never imports ``extender.py`` or
``motion_context_disk.py``.  Every fixture is the repository's own files: no host, no
frontend, no network, no GPU and no user media.
"""

from __future__ import annotations

import ast
import builtins
import functools
import json
import re
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import prompt_enhancement as pe  # noqa: E402


GRAPH_DIR = ROOT / "Workflow"
WORKING_GRAPH = GRAPH_DIR / "MiniMax_Extender.json"

EXTENDER_CLASS = "MiniMaxH3Extender"
FINAL_DECODE_CLASS = "MiniMaxH3MotionContextDiskFinalDecode"
LORA_CLASS = "LoadLoraModel"
PICKER_CLASS = "LLMModelPicker"
AV_PREVIEW_CLASS = "VHS_VideoCombine"
NOTE_CLASS = "Note"
SINK_CLASS = "MiniMaxH3PromptSink"

# Host constants duplicated on purpose: the standalone suite never imports the host
# modules (same pattern as tests/test_h3_prompt_composition.py:run_input_types).
REF_PACK_TYPE = "H3_REF_PACK"
PROMPT_PACK_TYPE = "H3_PROMPT_PACK"
DEFAULT_MEGAPIXELS = 0.40
MAX_REFERENCE_SLOTS = 9
CACHE_TYPE = "H3_MOTION_DISK_CACHE"

# The one widget the frontend appends after the declared ones (top-level ``addDOMWidget``
# calls): web/extender.js:9553 adds "h3_extender_timeline", web/live_preview.js:909 adds
# "h3_live_preview".  A save from the pinned frontend carries both at the end of
# ``widgets_values`` (Workflow/MiniMax_Extender.json stores 17 values for 16 declared
# widgets and 11 for 10).
EXTENDER_DOM_WIDGET = "h3_extender_timeline"
FINAL_DECODE_DOM_WIDGET = "h3_live_preview"

# ComfyUI's widget/socket classification: a combo (list of options) is a widget, and so is
# an INT/FLOAT/STRING/BOOLEAN declaration that is not ``forceInput``.  Everything else
# (MODEL, CLIP, VAE, AUDIO, IMAGE, SIGMAS, VIDEO and the pack's own port types) is a socket
# and never occupies a ``widgets_values`` position.
WIDGET_KINDS = frozenset({"INT", "FLOAT", "STRING", "BOOLEAN"})

# The pinned template of ComfyUI's V3 dynamic LoRA group
# (``comfy_extras/nodes_lora_stack.py:15-23`` on the pinned host) and the serialized row
# shape the pinned frontend writes for it: ``widgets_values`` is the row count followed by
# ``lora_name``/``strength``/``enabled`` triples, and ``inputs`` carries one
# ``loras.<row>.<field>`` widget entry per field.  Recorded from a pinned-frontend save;
# the oracle never guesses the shape (plan step 07 R1-N5).
LORA_ROW_KEYS = ("lora_name", "strength", "enabled")
LORA_FIELDS = ("lora_name", "strength", "enabled")
LORA_ROW_COUNT = 1
EXAMPLE_LORA_NAME = "no additional LoRA"

MODEL_FILE_PATTERN = re.compile(r"^example_[a-z0-9_]+\.safetensors$")

# External node classes these graphs are allowed to use.  "Node class existence via the
# pack's own registration" is checked separately: every other type in the graph must be in
# the pack's NODE_CLASS_MAPPINGS (parsed from the pack's modules, never imported).
EXTERNAL_NODE_TYPES = {
    "UNETLoader": "ComfyUI core diffusion-model loader (repository graph node class)",
    "CLIPLoader": "ComfyUI core text-encoder loader (repository graph node class)",
    "VAELoader": "ComfyUI core VAE loader (repository graph node class)",
    "LoadLoraModel": "ComfyUI core native LoRA stack, comfy_extras/nodes_lora_stack.py",
    "GetVideoComponents": "ComfyUI core VIDEO -> IMAGE/AUDIO split (AV preview path)",
    "VHS_VideoCombine": "ComfyUI-VideoHelperSuite AV preview combine node",
    "LLMModelPicker": "comfyui-nibiru-pack llm_model_picker (the linked enhancement picker)",
    "Note": "ComfyUI frontend core note node; the pinned 1.59.6 bundle knows Note/MarkdownNote",
}

EXPECTED_NODE_COUNTS = {
    "UNETLoader": 1,
    LORA_CLASS: 1,
    "CLIPLoader": 1,
    "VAELoader": 2,
    PICKER_CLASS: 1,
    EXTENDER_CLASS: 1,
    FINAL_DECODE_CLASS: 1,
    "GetVideoComponents": 1,
    AV_PREVIEW_CLASS: 1,
    NOTE_CLASS: 1,
}

EXPECTED_TOP_LEVEL_KEYS = (
    "id",
    "revision",
    "last_node_id",
    "last_link_id",
    "nodes",
    "links",
    "groups",
    "config",
    "extra",
    "version",
)

PACK_REGISTRATION_MODULES = (
    "node.py",
    "motion_context_ram.py",
    "extender.py",
    "prompt_bridge.py",
    "reference_bridge.py",
    "motion_context_disk.py",
    "h3_prompt_sink.py",
)

# The exact authored usage note per file: the only free-form text either document carries.
NOTE_REVIEW_FIRST = (
    "Prompt enhancement example - review first.\n\n"
    "1. Set the LLM Model Picker to one of your provider's models. Its model output is "
    "already wired to enhancement_model.\n"
    "2. Fill the scene brief and one prompt per clip card.\n"
    "3. Use Prepare, then review the proposal: Regenerate a clip or Approve and generate.\n"
    "4. Replace the example LoRA row with your own LoRA, or clear it.\n\n"
    "This file ships with no prompts, no media and no credentials."
)
NOTE_AUTOMATIC = (
    "Prompt enhancement example - automatic.\n\n"
    "1. Set the LLM Model Picker to one of your provider's models. Its model output is "
    "already wired to enhancement_model.\n"
    "2. Fill the scene brief and one prompt per clip card.\n"
    "3. Use Run: one Queue prepares the prompts and renders in the same run.\n"
    "4. Replace the example LoRA row with your own LoRA, or clear it.\n\n"
    "This file ships with no prompts, no media and no credentials."
)
NOTE_LIMIT = 600

GRAPH_SPECS = {
    "review_first": {
        "path": GRAPH_DIR / "H3 PE test 1 - review first.json",
        "mode": "review_first",
        "note": NOTE_REVIEW_FIRST,
    },
    "automatic": {
        "path": GRAPH_DIR / "H3 PE test 2 - automatic.json",
        "mode": "automatic",
        "note": NOTE_AUTOMATIC,
    },
}
MODE_IDS = tuple(GRAPH_SPECS)

# Sanitization scan: tokens that must never appear in the raw document text.
FORBIDDEN_LITERALS = (
    "data:",
    "base64",
    "OPENAI",
    "OPENAI_API_KEY",
    "api_key",
    "apiKey",
    "api-key",
    "Bearer ",
    "sk-",
    "http://",
    "https://",
    "extra_pnginfo",
    "extra_pnginfo2",
    "prompt_pack_signature",
)
WINDOWS_PATH_PATTERN = re.compile(r"[A-Za-z]:[\\/]")
UNC_PATH_PATTERN = re.compile(r"\\\\[A-Za-z0-9_.-]+\\")
POSIX_HOME_PATTERN = re.compile(r"/(?:home|Users|root|mnt)/")
CREDENTIAL_PATTERN = re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9]{16,}\b")
LONG_VALUE_LIMIT = 48


# --------------------------------------------------------------------------------------
# AST-plus-namespace loading (the standalone fixtures' pattern)
# --------------------------------------------------------------------------------------
def module_tree(name):
    return ast.parse((ROOT / name).read_text(encoding="utf-8"))


def class_node(tree, name):
    return next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == name)


def method_node(tree, class_name, method_name):
    cls = class_node(tree, class_name)
    return next(
        node
        for node in cls.body
        if isinstance(node, ast.FunctionDef) and node.name == method_name
    )


def exec_definition(node, namespace, filename):
    exec(compile(ast.Module(body=[node], type_ignores=[]), filename, "exec"), namespace)


def _state_json_stub(clips, *args, **kwargs):
    return json.dumps({"version": 2, "clips": clips}, sort_keys=True)


@functools.lru_cache(maxsize=None)
def extender_input_types():
    """Execute the real ``MiniMaxH3Extender.INPUT_TYPES`` body without the host."""
    node = method_node(module_tree("extender.py"), EXTENDER_CLASS, "INPUT_TYPES")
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
    }
    exec_definition(node, namespace, "extender.py")
    return namespace["INPUT_TYPES"](types.SimpleNamespace(__name__=EXTENDER_CLASS))


@functools.lru_cache(maxsize=None)
def final_decode_input_types():
    """Execute the real ``MiniMaxH3MotionContextDiskFinalDecode.INPUT_TYPES`` body."""
    node = method_node(module_tree("motion_context_disk.py"), FINAL_DECODE_CLASS, "INPUT_TYPES")
    node.decorator_list = []
    namespace = {"__builtins__": builtins, "CACHE_TYPE": CACHE_TYPE}
    exec_definition(node, namespace, "motion_context_disk.py")
    return namespace["INPUT_TYPES"](None)


def declared_inputs(declared):
    """Flatten ``required`` then ``optional`` (dict order is the declaration order)."""
    return list(declared.get("required", {}).items()) + list(declared.get("optional", {}).items())


def is_widget_input(spec):
    kind, options = spec[0], (spec[1] if len(spec) > 1 else {})
    if isinstance(kind, list):
        return True
    if not isinstance(kind, str) or kind not in WIDGET_KINDS:
        return False
    return not (isinstance(options, dict) and options.get("forceInput"))


def widget_specs(declared):
    return [(name, spec) for name, spec in declared_inputs(declared) if is_widget_input(spec)]


def widget_names(declared):
    return [name for name, _spec in widget_specs(declared)]


def socket_names(declared):
    return [name for name, spec in declared_inputs(declared) if not is_widget_input(spec)]


def assert_positional_value(name, spec, value):
    kind, options = spec[0], (spec[1] if len(spec) > 1 else {})
    if isinstance(kind, list):
        assert value in kind, f"{name}: {value!r} is not one of the declared options"
        return
    if kind == "BOOLEAN":
        assert isinstance(value, bool), f"{name}: expected a boolean, got {value!r}"
    elif kind == "INT":
        assert isinstance(value, int) and not isinstance(value, bool), (
            f"{name}: expected an integer, got {value!r}"
        )
        minimum = options.get("min") if isinstance(options, dict) else None
        maximum = options.get("max") if isinstance(options, dict) else None
        if minimum is not None:
            assert value >= minimum, f"{name}: {value!r} is below the declared minimum"
        if maximum is not None:
            assert value <= maximum, f"{name}: {value!r} is above the declared maximum"
    elif kind == "FLOAT":
        assert isinstance(value, (int, float)) and not isinstance(value, bool), (
            f"{name}: expected a number, got {value!r}"
        )
    elif kind == "STRING":
        assert isinstance(value, str), f"{name}: expected a string, got {value!r}"
    else:  # pragma: no cover - a new widget kind would need an explicit oracle update
        raise AssertionError(f"{name}: unhandled widget kind {kind!r}")


# --------------------------------------------------------------------------------------
# pack registration (AST, never imported)
# --------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=None)
def pack_registered_node_types():
    """The pack's own registration surface, read as literals from its modules."""
    registered = set()
    for module_file in PACK_REGISTRATION_MODULES:
        tree = module_tree(module_file)
        mapping = next(
            node
            for node in tree.body
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "NODE_CLASS_MAPPINGS"
        )
        value = mapping.value
        assert isinstance(value, ast.Dict), f"{module_file}: NODE_CLASS_MAPPINGS is not a dict literal"
        for key in value.keys:
            assert isinstance(key, ast.Constant) and isinstance(key.value, str), (
                f"{module_file}: NODE_CLASS_MAPPINGS carries a non-string key"
            )
            registered.add(key.value)
    # The package root re-exports exactly these mappings (__init__.py:32-40) and its own
    # import block names every submodule whose mapping is merged; nothing else can register
    # a pack node type.
    root = module_tree("__init__.py")
    imported_modules = set()
    for node in ast.walk(root):
        if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module:
            imported_modules.add(f"{node.module}.py")
    assert imported_modules == set(PACK_REGISTRATION_MODULES)
    return frozenset(registered)


# --------------------------------------------------------------------------------------
# graph loading helpers
# --------------------------------------------------------------------------------------
def graph_path(mode):
    return GRAPH_SPECS[mode]["path"]


def load_graph(mode):
    path = graph_path(mode)
    assert path.is_file(), f"missing example graph: {path.relative_to(ROOT)}"
    return json.loads(path.read_text(encoding="utf-8"))


def graph_text(mode):
    path = graph_path(mode)
    assert path.is_file(), f"missing example graph: {path.relative_to(ROOT)}"
    return path.read_text(encoding="utf-8")


def nodes_by_type(graph, node_type):
    return [node for node in graph["nodes"] if node["type"] == node_type]


def node_of_type(graph, node_type):
    matches = nodes_by_type(graph, node_type)
    assert len(matches) == 1, f"expected exactly one {node_type}, found {len(matches)}"
    return matches[0]


def widget_entry_names(node):
    return [
        entry["name"]
        for entry in node.get("inputs", ())
        if isinstance(entry.get("widget"), dict)
    ]


def socket_entry_names(node):
    return [entry["name"] for entry in node.get("inputs", ()) if "widget" not in entry]


def widget_value(node, name):
    """Read one Extender widget by declaration name (positional, via ``widgets_values``)."""
    names = widget_names(extender_input_types())
    assert name in names, f"undeclared Extender widget {name}"
    index = names.index(name)
    values = node["widgets_values"]
    assert len(values) == len(names) + 1, (
        f"the Extender carries {len(values)} widget values for {len(names)} declared widgets"
    )
    return values[index]


def string_widget_values(node):
    """Every serialized string value of a node's widgets (list or name-keyed object form)."""
    values = node.get("widgets_values")
    if isinstance(values, dict):
        return [value for value in values.values() if isinstance(value, str)]
    if isinstance(values, list):
        return [value for value in values if isinstance(value, str)]
    return []


def lora_rows(node):
    values = node["widgets_values"]
    assert isinstance(values, list), "LoadLoraModel widgets_values must be the pinned flat array"
    assert values, "LoadLoraModel widgets_values must carry the row count"
    count = values[0]
    assert isinstance(count, int) and not isinstance(count, bool) and count >= 1
    body = values[1:]
    assert len(body) == count * len(LORA_FIELDS), (
        f"LoadLoraModel stores {len(body)} field values for {count} rows"
    )
    rows = []
    for row_index in range(count):
        chunk = body[row_index * len(LORA_FIELDS): (row_index + 1) * len(LORA_FIELDS)]
        rows.append(dict(zip(LORA_ROW_KEYS, chunk)))
    return rows


@functools.lru_cache(maxsize=None)
def working_graph_strength():
    """The working graph's LoRA strength, which the example stack row must reproduce."""
    graph = json.loads(WORKING_GRAPH.read_text(encoding="utf-8"))
    strengths = {
        float(node["widgets_values"][1])
        for node in graph["nodes"]
        if node["type"] == "LoraLoaderModelOnly"
    }
    assert strengths == {1.0}, (
        f"the working graph no longer pins a single LoRA strength: {sorted(strengths)}"
    )
    return strengths.pop()


# --------------------------------------------------------------------------------------
# scenario 1: parse and shape
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", MODE_IDS)
def test_graph_parses_with_the_standard_top_level_shape(mode):
    graph = load_graph(mode)

    assert tuple(graph) == EXPECTED_TOP_LEVEL_KEYS
    assert isinstance(graph["id"], str) and graph["id"].strip()
    assert graph["revision"] == 0
    assert graph["version"] == 0.4
    assert isinstance(graph["last_node_id"], int)
    assert isinstance(graph["last_link_id"], int)
    assert isinstance(graph["nodes"], list) and graph["nodes"]
    assert isinstance(graph["links"], list) and graph["links"]
    assert graph["groups"] == []
    assert graph["config"] == {}
    assert graph["extra"] == {}, "the example graph must not carry canvas/run metadata"
    assert "definitions" not in graph

    ids = [node["id"] for node in graph["nodes"]]
    assert len(ids) == len(set(ids)), "node ids must be unique"
    assert max(ids) == graph["last_node_id"]
    for node in graph["nodes"]:
        assert isinstance(node["pos"], list) and len(node["pos"]) == 2
        assert isinstance(node["size"], list) and len(node["size"]) == 2
        assert isinstance(node["flags"], dict)
        assert isinstance(node["mode"], int)
        assert isinstance(node["order"], int)

    link_ids = [link[0] for link in graph["links"]]
    assert len(link_ids) == len(set(link_ids)), "link ids must be unique"
    assert max(link_ids) == graph["last_link_id"]
    for link in graph["links"]:
        assert isinstance(link, list) and len(link) == 6


# --------------------------------------------------------------------------------------
# scenario 2: required nodes / no internal node
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", MODE_IDS)
def test_required_node_inventory(mode):
    graph = load_graph(mode)
    counts = {}
    for node in graph["nodes"]:
        counts[node["type"]] = counts.get(node["type"], 0) + 1
    assert counts == EXPECTED_NODE_COUNTS

    assert "LoraLoaderModelOnly" not in counts, "the legacy model-only LoRA loader must be gone"
    assert SINK_CLASS not in counts, "the internal prompt sink belongs to the API prompt only"

    registered = pack_registered_node_types()
    for node in graph["nodes"]:
        node_type = node["type"]
        assert node_type in registered or node_type in EXTERNAL_NODE_TYPES, (
            f"{node_type} is neither registered by the pack nor a documented external class"
        )
    # The pack-owned classes this file ships are the Extender and the Final Decode.
    assert {EXTENDER_CLASS, FINAL_DECODE_CLASS} <= registered
    assert {EXTENDER_CLASS, FINAL_DECODE_CLASS} <= set(counts)


# --------------------------------------------------------------------------------------
# scenario 3: native LoRA row shape
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", MODE_IDS)
def test_native_lora_stack_row_shape(mode):
    graph = load_graph(mode)
    node = node_of_type(graph, LORA_CLASS)

    # Pinned frontend serialization: sockets first (model), then the row fields.
    assert socket_entry_names(node) == ["model"]
    assert widget_entry_names(node) == [
        f"loras.{row}.{field}"
        for row in range(LORA_ROW_COUNT)
        for field in LORA_FIELDS
    ]

    rows = lora_rows(node)
    assert len(rows) == LORA_ROW_COUNT
    for row in rows:
        assert tuple(row) == LORA_ROW_KEYS
        assert isinstance(row["lora_name"], str)
        assert isinstance(row["strength"], (int, float)) and not isinstance(row["strength"], bool)
        assert isinstance(row["enabled"], bool)

    first = rows[0]
    assert first["enabled"] is True, "the example row must be enabled so the shape is visible"
    assert first["strength"] == working_graph_strength(), (
        "the example row must keep the working graph's LoRA strength"
    )
    assert first["lora_name"] == EXAMPLE_LORA_NAME, (
        "the example row must not reference a real user LoRA file"
    )


# --------------------------------------------------------------------------------------
# scenario 4: picker link
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", MODE_IDS)
def test_picker_links_the_enhancement_model_only(mode):
    graph = load_graph(mode)
    picker = node_of_type(graph, PICKER_CLASS)
    extender = node_of_type(graph, EXTENDER_CLASS)

    assert [output["name"] for output in picker["outputs"]] == ["model", "base_url"]
    assert [output["type"] for output in picker["outputs"]] == ["STRING", "STRING"]

    model_links = picker["outputs"][0]["links"] or []
    base_url_links = picker["outputs"][1]["links"] or []
    assert len(model_links) == 1, "the picker's model output must feed exactly one consumer"
    assert base_url_links == [], "the picker's base_url output must stay unconnected"

    link_id = model_links[0]
    link = next(entry for entry in graph["links"] if entry[0] == link_id)
    assert link[1] == picker["id"] and link[2] == 0
    assert link[3] == extender["id"] and link[5] == "STRING"
    target = extender["inputs"][link[4]]
    assert target["name"] == "enhancement_model"
    assert isinstance(target.get("widget"), dict) and target["widget"]["name"] == "enhancement_model"
    assert target["link"] == link_id

    # No other Extender input is wired to the picker, and the picker's own base_url widget
    # stays an empty string (the destination is fixed server-side).
    assert picker["widgets_values"][0] == ""
    assert picker["widgets_values"][1] is True
    assert picker["widgets_values"][2] == "example-enhancement-model"
    wired_targets = [
        (entry["name"], entry["link"])
        for entry in extender["inputs"]
        if entry.get("link") is not None
    ]
    assert ("enhancement_model", link_id) in wired_targets


# --------------------------------------------------------------------------------------
# scenario 5: mode per file
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", MODE_IDS)
def test_enhancement_mode_and_scope_per_file(mode):
    graph = load_graph(mode)
    extender = node_of_type(graph, EXTENDER_CLASS)
    spec = GRAPH_SPECS[mode]

    assert widget_value(extender, "enhancement_mode") == spec["mode"]
    assert spec["mode"] in pe.MODES

    # The enhancement path is only enabled for REF2VA with Motion Context off and
    # run_mode=full_batch (extender.py's INPUT_TYPES tooltip and _enhancement_scope_error);
    # a graph that shipped any other combination would be refused before rendering.
    assert widget_value(extender, "generation_mode") == "ref2va"
    assert widget_value(extender, "motion_context") is False
    assert widget_value(extender, "run_mode") == "full_batch"
    assert widget_value(extender, "refine_enabled") is False


# --------------------------------------------------------------------------------------
# scenario 6: widget parity / no legacy field shift
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", MODE_IDS)
def test_extender_widgets_match_the_declared_order(mode):
    graph = load_graph(mode)
    extender = node_of_type(graph, EXTENDER_CLASS)
    declared = extender_input_types()
    specs = widget_specs(declared)
    names = [name for name, _spec in specs]

    # The declaration itself still ends with the bulk seed control appended by step 1.
    assert names[-1] == "bulk_randomize_seeds"
    assert names[:16] == [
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
    ]

    values = extender["widgets_values"]
    assert isinstance(values, list)
    assert len(values) == len(names) + 1, (
        f"expected {len(names)} declared widget values plus the "
        f"{EXTENDER_DOM_WIDGET} DOM widget, found {len(values)}"
    )
    assert values[-1] == "", f"{EXTENDER_DOM_WIDGET} serializes as an empty string"

    for name, spec in specs:
        assert_positional_value(name, spec, widget_value(extender, name))

    # The stepped enhancement fields carry the documented blank/inert defaults.
    assert widget_value(extender, "enhancement_refresh") == 0
    assert widget_value(extender, "enhancement_approval") == ""
    assert widget_value(extender, "enhancement_model") == ""
    assert widget_value(extender, "bulk_randomize_seeds") is False

    # The serialized input entries repeat the same declaration order for the widgets, so the
    # saved slots and the positional values agree with the node definition.
    assert widget_entry_names(extender) == names
    saved_sockets = socket_entry_names(extender)
    assert saved_sockets == ["model", "clip", "vae", "audio_vae"]
    assert saved_sockets == [name for name in socket_names(declared) if name in saved_sockets]


@pytest.mark.parametrize("mode", MODE_IDS)
def test_every_node_widget_array_matches_its_class(mode):
    graph = load_graph(mode)

    final_names = widget_names(final_decode_input_types())
    assert final_names == [
        "fps",
        "filename_prefix",
        "output_directory",
        "codec",
        "crf",
        "preset",
        "audio_bitrate",
        "autoplay",
        "auto_save_project",
        "save_individual_clips",
        "relayvsr_x2",
        "relayvsr_detail",
    ]

    fixed_values = {
        "UNETLoader": ("unet_name", "weight_dtype"),
        "CLIPLoader": ("clip_name", "type", "device"),
        "VAELoader": ("vae_name",),
        LORA_CLASS: None,  # covered by test_native_lora_stack_row_shape
        PICKER_CLASS: ("base_url", "vision_only", "model"),
        "GetVideoComponents": None,  # carries no widgets at all
        AV_PREVIEW_CLASS: (
            "frame_rate",
            "loop_count",
            "filename_prefix",
            "format",
            "pingpong",
            "save_output",
            "pix_fmt",
            "bitrate",
            "megabit",
            "save_metadata",
        ),
        NOTE_CLASS: None,  # the Note owns one free-text widget, not a declared input
        EXTENDER_CLASS: None,  # covered by test_extender_widgets_match_the_declared_order
        FINAL_DECODE_CLASS: None,  # derived below from its own INPUT_TYPES
    }

    for node in graph["nodes"]:
        node_type = node["type"]

        if node_type == EXTENDER_CLASS:
            assert len(node["widgets_values"]) == len(widget_names(extender_input_types())) + 1
            continue

        if node_type == FINAL_DECODE_CLASS:
            assert widget_entry_names(node) == final_names
            assert socket_entry_names(node) == ["cache", "vae", "audio_vae"]
            values = node["widgets_values"]
            assert isinstance(values, list)
            assert len(values) == len(final_names) + 1, (
                f"the Final Decode carries one DOM widget ({FINAL_DECODE_DOM_WIDGET}) "
                "after the declared widgets"
            )
            assert values[-1] == ""
            declared = dict(widget_specs(final_decode_input_types()))
            for name in final_names:
                assert_positional_value(name, declared[name], values[final_names.index(name)])
            continue

        if node_type == NOTE_CLASS:
            assert node["inputs"] == []
            assert node["outputs"] == []
            assert isinstance(node["widgets_values"], list)
            assert node["widgets_values"] == [GRAPH_SPECS[mode]["note"]]
            continue

        if node_type == "GetVideoComponents":
            assert "widgets_values" not in node
            assert socket_entry_names(node) == ["video"]
            assert widget_entry_names(node) == []
            continue

        if node_type == LORA_CLASS:
            assert len(node["widgets_values"]) == 1 + LORA_ROW_COUNT * len(LORA_FIELDS)
            continue

        if node_type == AV_PREVIEW_CLASS:
            # The AV preview node's name-keyed widget object (the pinned frontend
            # serializes VHS_VideoCombine by widget name because of its custom preview).
            assert widget_entry_names(node) == list(fixed_values[AV_PREVIEW_CLASS])
            assert socket_entry_names(node) == ["images", "audio", "meta_batch", "vae"]
            values = node["widgets_values"]
            assert isinstance(values, dict)
            assert set(values) == set(fixed_values[AV_PREVIEW_CLASS]) | {"videopreview"}
            assert values["format"] == "video/h264-mp4"
            assert values["pix_fmt"] == "yuv420p"
            assert values["videopreview"] == {"hidden": False, "paused": True, "params": {}}
            continue

        expected = fixed_values[node_type]
        assert widget_entry_names(node) == list(expected)
        values = node["widgets_values"]
        assert isinstance(values, list) and len(values) == len(expected)

    # Synthetic weights only: no real user model file is referenced by the example graphs.
    for node_type in ("UNETLoader", "CLIPLoader", "VAELoader"):
        for node in nodes_by_type(graph, node_type):
            assert MODEL_FILE_PATTERN.match(node["widgets_values"][0]), (
                f"{node_type} must reference a synthetic example model file"
            )


# --------------------------------------------------------------------------------------
# scenario 7: blank content and the single authored note
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", MODE_IDS)
def test_blank_prompts_references_and_audio(mode):
    graph = load_graph(mode)
    extender = node_of_type(graph, EXTENDER_CLASS)

    clips_state = json.loads(widget_value(extender, "clips_json"))
    assert clips_state["generation_mode"] == "ref2va"
    assert clips_state["motion_context"] is False

    clip_lists = [clips_state.get("clips") or []]
    for mode_name in ("ref2va", "fl2va"):
        clip_lists.append((clips_state.get("mode_clips") or {}).get(mode_name) or [])
    seen = 0
    for clips in clip_lists:
        for clip in clips:
            seen += 1
            assert clip["prompt"] == "", "no card prompt may ship with the example graph"
            assert clip["name"] == ""
            assert clip["loras"] == []
            local_refs = clip["local_refs"]
            assert local_refs == {"version": 1, "images": [], "videos": [], "audios": []}
            assert clip["first_frame"] is None and clip["last_frame"] is None
            assert clip["guides"] == []
            assert clip["validated"] is False
    assert seen >= 1

    refs_state = json.loads(widget_value(extender, "refs_json"))
    assert refs_state == {"version": 2, "refs": [None] * MAX_REFERENCE_SLOTS}

    assert widget_value(extender, "scene_brief") == ""
    assert widget_value(extender, "enhancement_system_prompt") == ""

    # The graph feeds no audio/video/image reference sockets either.
    for entry in extender["inputs"]:
        if entry.get("link") is not None:
            assert entry["name"] in {
                "model",
                "clip",
                "vae",
                "audio_vae",
                "enhancement_model",
            }, f"{entry['name']} must not carry a reference or media link in the example"


@pytest.mark.parametrize("mode", MODE_IDS)
def test_the_only_authored_text_is_the_usage_note(mode):
    graph = load_graph(mode)
    note = node_of_type(graph, NOTE_CLASS)
    body = note["widgets_values"][0]

    assert body == GRAPH_SPECS[mode]["note"]
    assert body.strip(), "the usage note must not be empty"
    assert len(body) <= NOTE_LIMIT, "the usage note must stay short"
    assert not WINDOWS_PATH_PATTERN.search(body)
    assert "http" not in body
    assert "prompt:" not in body.lower()

    for node in graph["nodes"]:
        if node["type"] == NOTE_CLASS:
            continue
        for value in string_widget_values(node):
            if len(value) > LONG_VALUE_LIMIT:
                # The only long strings are the Extender's clips_json/refs_json, which are
                # structured state rather than authored text.
                assert node["type"] == EXTENDER_CLASS, (
                    f"unexpected long text in {node['type']}"
                )
                assert value.lstrip().startswith("{")
                json.loads(value)
                continue
            # Any other bounded configuration string is fine (model file, prefix, codec).
            assert "\n" not in value, f"only the Note may carry multi-line text ({node['type']})"
            assert value.count(" ") < 8, f"unexpected free-form text {value!r} in {node['type']}"


# --------------------------------------------------------------------------------------
# scenario 8: sanitization scan
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", MODE_IDS)
def test_sanitization_scan_finds_no_credentials_paths_or_media(mode):
    raw = graph_text(mode)

    assert raw.isascii(), "the example graph must stay plain ASCII"
    for token in FORBIDDEN_LITERALS:
        assert token not in raw, f"the example graph must not contain {token!r}"
    assert not WINDOWS_PATH_PATTERN.search(raw), "no absolute Windows path may appear"
    assert not UNC_PATH_PATTERN.search(raw), "no UNC path may appear"
    assert not POSIX_HOME_PATTERN.search(raw), "no user home path may appear"
    assert not CREDENTIAL_PATTERN.search(raw), "no credential-shaped token may appear"
    assert "\\\\" not in raw, "no escaped backslash (path) may appear"

    graph = load_graph(mode)
    assert graph["extra"] == {}
    for node in graph["nodes"]:
        values = node.get("widgets_values")
        if isinstance(values, dict):
            assert "fullpath" not in json.dumps(values), "a preview may not embed an output path"
            params = (values.get("videopreview") or {}).get("params")
            assert params == {}, "the AV preview may not embed a previous run's file"


# --------------------------------------------------------------------------------------
# scenario 9: no internal sink node
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", MODE_IDS)
def test_no_internal_sink_node(mode):
    graph = load_graph(mode)
    assert SINK_CLASS not in graph_text(mode)
    assert SINK_CLASS not in {node["type"] for node in graph["nodes"]}


# --------------------------------------------------------------------------------------
# scenario 10: link integrity
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", MODE_IDS)
def test_link_integrity(mode):
    graph = load_graph(mode)
    nodes = {node["id"]: node for node in graph["nodes"]}
    links = {link[0]: link for link in graph["links"]}
    assert len(links) == len(graph["links"])

    for link_id, origin_id, origin_slot, target_id, target_slot, link_type in graph["links"]:
        assert origin_id in nodes, f"link {link_id} names a missing source node"
        assert target_id in nodes, f"link {link_id} names a missing target node"
        origin = nodes[origin_id]
        target = nodes[target_id]
        assert 0 <= origin_slot < len(origin["outputs"]), (
            f"link {link_id} names a missing output slot on node {origin_id}"
        )
        assert 0 <= target_slot < len(target["inputs"]), (
            f"link {link_id} names a missing input slot on node {target_id}"
        )
        output = origin["outputs"][origin_slot]
        target_input = target["inputs"][target_slot]
        assert link_id in (output.get("links") or []), (
            f"link {link_id} is not listed by its source output"
        )
        assert target_input.get("link") == link_id, (
            f"input {target_input['name']} does not reference link {link_id}"
        )
        assert target_input["type"] == link_type, (
            f"link {link_id} type {link_type!r} disagrees with the input type"
        )

    for node in graph["nodes"]:
        for index, entry in enumerate(node.get("inputs", ())):
            if entry.get("link") is None:
                continue
            link = links.get(entry["link"])
            assert link is not None, f"input {entry['name']} references a missing link"
            assert link[3] == node["id"] and link[4] == index
        for index, output in enumerate(node["outputs"]):
            for link_id in output.get("links") or []:
                link = links.get(link_id)
                assert link is not None, f"output {output['name']} references a missing link"
                assert link[1] == node["id"] and link[2] == index


# --------------------------------------------------------------------------------------
# the preserved working wiring: model chain, Final Decode and the AV preview path
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", MODE_IDS)
def test_model_chain_final_decode_and_av_preview_wiring(mode):
    graph = load_graph(mode)
    links = {link[0]: link for link in graph["links"]}

    def link_to(origin, target, output_index=0):
        matches = [
            links[link_id]
            for link_id in (origin["outputs"][output_index]["links"] or [])
            if links[link_id][3] == target["id"]
        ]
        assert len(matches) == 1, (
            f"{origin['type']} output {output_index} is not wired to {target['type']} exactly once"
        )
        return matches[0]

    unet = node_of_type(graph, "UNETLoader")
    lora = node_of_type(graph, LORA_CLASS)
    extender = node_of_type(graph, EXTENDER_CLASS)
    final_decode = node_of_type(graph, FINAL_DECODE_CLASS)
    components = node_of_type(graph, "GetVideoComponents")
    preview = node_of_type(graph, AV_PREVIEW_CLASS)
    clip_loader = node_of_type(graph, "CLIPLoader")
    video_vae = next(
        node
        for node in nodes_by_type(graph, "VAELoader")
        if node["widgets_values"][0] == "example_video_vae.safetensors"
    )
    audio_vae = next(
        node
        for node in nodes_by_type(graph, "VAELoader")
        if node["widgets_values"][0] == "example_audio_vae.safetensors"
    )

    # The native LoRA stack sits between the diffusion-model loader and the Extender.
    unet_to_lora = link_to(unet, lora)
    assert unet_to_lora[4] == 0 and unet_to_lora[5] == "MODEL"
    assert link_to(lora, extender)[4] == 0

    # The Extender's cache and both VAEs reach the Final Decode, exactly as in the working
    # graph (Workflow/MiniMax_Extender.json links 95, 5 and 6).
    cache_link = link_to(extender, final_decode)
    assert cache_link[4] == 0 and cache_link[5] == CACHE_TYPE
    for vae_node, slot in ((video_vae, 1), (audio_vae, 2)):
        vae_link = link_to(vae_node, final_decode)
        assert vae_link[4] == slot and vae_link[5] == "VAE"
        # Each VAE also feeds the Extender, so it keeps two consumers like the working graph.
        assert len(vae_node["outputs"][0]["links"] or []) == 2

    # Final Decode -> AV preview: the video is split into frames and audio, and the combine
    # node receives both, so the shipped preview is an AV preview, not a silent one.
    video_link = link_to(final_decode, components)
    assert video_link[4] == 0 and video_link[5] == "VIDEO"
    images_link = link_to(components, preview, 0)
    assert images_link[4] == 0 and images_link[5] == "IMAGE"
    audio_link = link_to(components, preview, 1)
    assert audio_link[4] == 1 and audio_link[5] == "AUDIO"
    assert [output["name"] for output in preview["outputs"]] == ["Filenames"]

    # The Extender also feeds its CLIP and its two VAEs from the matching loaders.
    wired = {entry["name"]: links[entry["link"]] for entry in extender["inputs"] if entry.get("link")}
    assert wired["clip"][1] == clip_loader["id"]
    assert wired["vae"][1] == video_vae["id"]
    assert wired["audio_vae"][1] == audio_vae["id"]


# --------------------------------------------------------------------------------------
# the pair itself: one review-first file, one automatic file, nothing else different
# --------------------------------------------------------------------------------------
def test_the_two_graphs_differ_only_in_mode_and_note():
    first = load_graph("review_first")
    second = load_graph("automatic")

    assert first["id"] != second["id"]
    assert first["last_node_id"] == second["last_node_id"]
    assert first["last_link_id"] == second["last_link_id"]

    def normalized(graph, note):
        clone = json.loads(json.dumps(graph))
        clone["id"] = ""
        for node in clone["nodes"]:
            if node["type"] == EXTENDER_CLASS:
                index = widget_names(extender_input_types()).index("enhancement_mode")
                node["widgets_values"][index] = "<mode>"
            elif node["type"] == NOTE_CLASS:
                node["widgets_values"] = [note]
        return clone

    assert normalized(first, "<note>") == normalized(second, "<note>")


# ======================================================================================
# FL2VA example pair (CA-03 step 14) - everything below is additive.
#
# The CA-02 Ref2VA pair above keeps its constants, parametrizations and assertions
# byte-identical.  These two graphs are the FL2VA siblings: the same Extender class and the
# same Final Decode / AV preview chain, with ``generation_mode=fl2va``, the ``fl2va_model``
# input linked from the native LoRA stack (the ``model`` socket stays unwired because FL2VA
# never resolves it), Motion off, Full Batch, refinement off, and one enhancement mode per
# file.  Each clip persists the empty modern guide container (``guide_schema: 2``,
# ``guides: []``), so the graph ships no guide rows: the user adds them in the UI with
# ``+ Add Guide``, or a lane derives its timed-guide variant from this template.
# ======================================================================================
NOTE_FL2VA_REVIEW_FIRST = (
    "FL2VA prompt enhancement example - review first.\n\n"
    "1. Set the LLM Model Picker to one of your provider's models; its model output is "
    "wired to enhancement_model.\n"
    "2. Fill the scene brief and one prompt per clip.\n"
    "3. Optionally load First/Last, and add up to three image guides per clip with "
    "+ Add Guide: choose Fixed or PE chooses and set the authored frame index.\n"
    "4. Use Prepare, then review the proposed frames and prompt, and Approve and generate.\n"
    "5. Replace the example LoRA row with your own LoRA, or clear it.\n\n"
    "This file ships with no prompts, no media and no credentials."
)
NOTE_FL2VA_AUTOMATIC = (
    "FL2VA prompt enhancement example - automatic.\n\n"
    "1. Set the LLM Model Picker to one of your provider's models; its model output is "
    "wired to enhancement_model.\n"
    "2. Fill the scene brief and one prompt per clip.\n"
    "3. Optionally load First/Last, and add up to three image guides per clip with "
    "+ Add Guide: choose Fixed or PE chooses and set the authored frame index.\n"
    "4. Use Run: one Queue prepares the prompts and renders only when the proposal "
    "validates.\n"
    "5. Replace the example LoRA row with your own LoRA, or clear it.\n\n"
    "This file ships with no prompts, no media and no credentials."
)

FL2VA_GRAPH_SPECS = {
    "review_first": {
        "path": GRAPH_DIR / "H3 FL2VA PE test 1 - review first.json",
        "mode": "review_first",
        "note": NOTE_FL2VA_REVIEW_FIRST,
        "label": "review first",
    },
    "automatic": {
        "path": GRAPH_DIR / "H3 FL2VA PE test 2 - automatic.json",
        "mode": "automatic",
        "note": NOTE_FL2VA_AUTOMATIC,
        "label": "automatic",
    },
}
FL2VA_MODE_IDS = tuple(FL2VA_GRAPH_SPECS)

# The FL2VA pair ships the same eleven node classes as the Ref2VA pair: the synthetic
# checkpoint loader, the native LoRA stack, the text encoder, the two VAEs, the linked
# enhancement picker, the Extender, Final Decode, the AV split/combine and one Note.
EXPECTED_FL2VA_NODE_COUNTS = {
    "UNETLoader": 1,
    LORA_CLASS: 1,
    "CLIPLoader": 1,
    "VAELoader": 2,
    PICKER_CLASS: 1,
    EXTENDER_CLASS: 1,
    FINAL_DECODE_CLASS: 1,
    "GetVideoComponents": 1,
    AV_PREVIEW_CLASS: 1,
    NOTE_CLASS: 1,
}

FL2VA_CLIP_COUNT = 2
FL2VA_CLIP_DURATION = 10
FL2VA_CHECKPOINT_FILE = "example_fl2va_model.safetensors"


def load_fl2va_graph(mode):
    """Parse one FL2VA example graph.  A missing artifact raises ``FileNotFoundError``."""
    return json.loads(FL2VA_GRAPH_SPECS[mode]["path"].read_text(encoding="utf-8"))


def fl2va_graph_text(mode):
    return FL2VA_GRAPH_SPECS[mode]["path"].read_text(encoding="utf-8")


@pytest.mark.parametrize("mode", FL2VA_MODE_IDS)
def test_fl2va_graph_parses_with_the_standard_top_level_shape(mode):
    graph = load_fl2va_graph(mode)

    assert tuple(graph) == EXPECTED_TOP_LEVEL_KEYS
    assert isinstance(graph["id"], str) and graph["id"].strip()
    assert graph["revision"] == 0
    assert graph["version"] == 0.4
    assert isinstance(graph["last_node_id"], int)
    assert isinstance(graph["last_link_id"], int)
    assert isinstance(graph["nodes"], list) and graph["nodes"]
    assert isinstance(graph["links"], list) and graph["links"]
    assert graph["groups"] == []
    assert graph["config"] == {}
    assert graph["extra"] == {}, "the example graph must not carry canvas/run metadata"
    assert "definitions" not in graph

    ids = [node["id"] for node in graph["nodes"]]
    assert len(ids) == len(set(ids)), "node ids must be unique"
    assert max(ids) == graph["last_node_id"]
    for node in graph["nodes"]:
        assert isinstance(node["pos"], list) and len(node["pos"]) == 2
        assert isinstance(node["size"], list) and len(node["size"]) == 2
        assert isinstance(node["flags"], dict)
        assert isinstance(node["mode"], int)
        assert isinstance(node["order"], int)

    link_ids = [link[0] for link in graph["links"]]
    assert len(link_ids) == len(set(link_ids)), "link ids must be unique"
    assert max(link_ids) == graph["last_link_id"]
    for link in graph["links"]:
        assert isinstance(link, list) and len(link) == 6


@pytest.mark.parametrize("mode", FL2VA_MODE_IDS)
def test_fl2va_required_node_inventory(mode):
    graph = load_fl2va_graph(mode)
    counts = {}
    for node in graph["nodes"]:
        counts[node["type"]] = counts.get(node["type"], 0) + 1
    assert counts == EXPECTED_FL2VA_NODE_COUNTS

    for node in graph["nodes"]:
        assert node["type"] in pack_registered_node_types() or node["type"] in EXTERNAL_NODE_TYPES, (
            f"{node['type']} is neither registered by the pack nor a documented external class"
        )

    assert SINK_CLASS not in counts, "the internal prompt sink belongs to the API prompt only"
    for required in (EXTENDER_CLASS, "UNETLoader", LORA_CLASS, FINAL_DECODE_CLASS, NOTE_CLASS):
        assert required in counts, f"the FL2VA example must ship a {required}"


@pytest.mark.parametrize("mode", FL2VA_MODE_IDS)
def test_fl2va_mode_and_scope_per_file(mode):
    graph = load_fl2va_graph(mode)
    spec = FL2VA_GRAPH_SPECS[mode]
    extender = node_of_type(graph, EXTENDER_CLASS)

    assert spec["mode"] in pe.MODES
    assert widget_value(extender, "enhancement_mode") == spec["mode"], (
        "the enhancement mode must be the one the file name claims"
    )
    assert spec["path"].stem.lower().endswith(spec["label"]), (
        f"{spec['path'].name} does not name the {spec['label']} mode"
    )

    # The FL2VA supported path: FL2VA, Full Batch, Motion dormant and refinement off.
    assert widget_value(extender, "generation_mode") == "fl2va"
    assert widget_value(extender, "motion_context") is False
    assert widget_value(extender, "run_mode") == "full_batch"
    assert widget_value(extender, "refine_enabled") is False

    clips_state = json.loads(widget_value(extender, "clips_json"))
    assert len(clips_state["clips"]) == FL2VA_CLIP_COUNT
    for clip in clips_state["clips"]:
        assert clip["first_source"] == "manual"


@pytest.mark.parametrize("mode", FL2VA_MODE_IDS)
def test_fl2va_model_input_is_linked_and_picker_is_shared(mode):
    graph = load_fl2va_graph(mode)
    extender = node_of_type(graph, EXTENDER_CLASS)
    nodes = {node["id"]: node for node in graph["nodes"]}
    links = {link[0]: link for link in graph["links"]}

    fl2va_entry = next(entry for entry in extender["inputs"] if entry["name"] == "fl2va_model")
    assert "widget" not in fl2va_entry, "fl2va_model is a socket, never a widget"
    assert fl2va_entry["type"] == "MODEL"
    assert fl2va_entry["link"] is not None, "fl2va_model must be wired in an FL2VA graph"

    link = links[fl2va_entry["link"]]
    assert link[5] == "MODEL" and link[4] == extender["inputs"].index(fl2va_entry)
    source = nodes[link[1]]
    assert source["type"] == LORA_CLASS, "the native LoRA stack feeds the FL2VA model input"
    assert link[2] == 0 and source["outputs"][0]["name"] == "MODEL"

    # The LoRA stack is fed by the graph's synthetic FL2VA checkpoint source.
    stack_feed = links[source["inputs"][0]["link"]]
    loader = nodes[stack_feed[1]]
    assert loader["type"] == "UNETLoader"
    assert loader["widgets_values"][0] == FL2VA_CHECKPOINT_FILE
    assert MODEL_FILE_PATTERN.match(loader["widgets_values"][0])

    # The Ref2VA model socket stays unwired: FL2VA never resolves it.
    model_entry = next(entry for entry in extender["inputs"] if entry["name"] == "model")
    assert model_entry["link"] is None, "the Ref2VA model input stays unwired in an FL2VA graph"

    # The enhancement model picker keeps exactly its own single link.
    picker = node_of_type(graph, PICKER_CLASS)
    assert [output["name"] for output in picker["outputs"]] == ["model", "base_url"]
    model_links = picker["outputs"][0]["links"] or []
    assert len(model_links) == 1, "the picker's model output must feed exactly one consumer"
    assert picker["outputs"][1]["links"] in (None, []), "base_url stays unconnected"
    picker_link = links[model_links[0]]
    assert picker_link[1] == picker["id"] and picker_link[2] == 0
    assert picker_link[3] == extender["id"]
    target = extender["inputs"][picker_link[4]]
    assert target["name"] == "enhancement_model"
    assert isinstance(target.get("widget"), dict)
    assert target["widget"]["name"] == "enhancement_model"
    assert target["link"] == model_links[0]

    # No free-text model value: only the picker's synthetic placeholder is stored.
    assert picker["widgets_values"][0] == ""
    assert picker["widgets_values"][1] is True
    assert picker["widgets_values"][2] == "example-enhancement-model"
    assert widget_value(extender, "enhancement_model") == ""


@pytest.mark.parametrize("mode", FL2VA_MODE_IDS)
def test_fl2va_extender_widgets_match_the_declared_order(mode):
    graph = load_fl2va_graph(mode)
    extender = node_of_type(graph, EXTENDER_CLASS)
    declared = extender_input_types()
    specs = widget_specs(declared)
    names = [name for name, _spec in specs]

    # The live declaration (the same source the Ref2VA parity test reads) still ends with
    # the bulk seed control and starts with the sixteen pre-enhancement widgets.
    assert names == widget_names(declared)
    assert names[:16] == [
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
    ]
    assert names[-7:] == [
        "enhancement_mode",
        "scene_brief",
        "enhancement_system_prompt",
        "enhancement_model",
        "enhancement_refresh",
        "enhancement_approval",
        "bulk_randomize_seeds",
    ]
    assert names[-1] == "bulk_randomize_seeds"
    assert "fl2va_model" in socket_names(declared), "fl2va_model is a declared socket"
    assert "fl2va_model" not in names

    values = extender["widgets_values"]
    assert isinstance(values, list)
    assert len(values) == len(names) + 1, (
        f"expected {len(names)} declared widget values plus the "
        f"{EXTENDER_DOM_WIDGET} DOM widget, found {len(values)}"
    )
    assert values[-1] == "", f"{EXTENDER_DOM_WIDGET} serializes as an empty string"
    assert widget_entry_names(extender) == names

    for name, spec in specs:
        assert_positional_value(name, spec, widget_value(extender, name))

    assert widget_value(extender, "generation_mode") == "fl2va"
    assert widget_value(extender, "motion_context") is False
    assert widget_value(extender, "enhancement_approval") == ""
    assert widget_value(extender, "enhancement_refresh") == 0
    assert widget_value(extender, "bulk_randomize_seeds") is False

    saved_sockets = socket_entry_names(extender)
    assert saved_sockets == ["model", "clip", "vae", "fl2va_model", "audio_vae"]
    assert saved_sockets[0] == "model"
    assert saved_sockets[1:3] == ["clip", "vae"]
    assert "fl2va_model" in saved_sockets
    assert saved_sockets == [name for name in saved_sockets if name in socket_names(declared)]


@pytest.mark.parametrize("mode", FL2VA_MODE_IDS)
def test_fl2va_every_node_widget_array_matches_its_class(mode):
    graph = load_fl2va_graph(mode)

    final_names = widget_names(final_decode_input_types())
    assert final_names == [
        "fps",
        "filename_prefix",
        "output_directory",
        "codec",
        "crf",
        "preset",
        "audio_bitrate",
        "autoplay",
        "auto_save_project",
        "save_individual_clips",
        "relayvsr_x2",
        "relayvsr_detail",
    ]

    fixed_values = {
        "UNETLoader": ("unet_name", "weight_dtype"),
        "CLIPLoader": ("clip_name", "type", "device"),
        "VAELoader": ("vae_name",),
        LORA_CLASS: None,  # covered by the CA-02 LoRA row oracle and below
        PICKER_CLASS: ("base_url", "vision_only", "model"),
        "GetVideoComponents": None,  # carries no widgets at all
        AV_PREVIEW_CLASS: (
            "frame_rate",
            "loop_count",
            "filename_prefix",
            "format",
            "pingpong",
            "save_output",
            "pix_fmt",
            "bitrate",
            "megabit",
            "save_metadata",
        ),
        NOTE_CLASS: None,  # the Note owns one free-text widget, not a declared input
        EXTENDER_CLASS: None,  # covered by test_fl2va_extender_widgets_match_the_declared_order
        FINAL_DECODE_CLASS: None,  # derived below from its own INPUT_TYPES
    }

    for node in graph["nodes"]:
        node_type = node["type"]

        if node_type == EXTENDER_CLASS:
            assert len(node["widgets_values"]) == len(widget_names(extender_input_types())) + 1
            continue

        if node_type == FINAL_DECODE_CLASS:
            assert widget_entry_names(node) == final_names
            assert socket_entry_names(node) == ["cache", "vae", "audio_vae"]
            values = node["widgets_values"]
            assert isinstance(values, list)
            assert len(values) == len(final_names) + 1, (
                f"the Final Decode carries one DOM widget ({FINAL_DECODE_DOM_WIDGET}) "
                "after the declared widgets"
            )
            assert values[-1] == ""
            declared = dict(widget_specs(final_decode_input_types()))
            for name in final_names:
                assert_positional_value(name, declared[name], values[final_names.index(name)])
            continue

        if node_type == NOTE_CLASS:
            assert node["inputs"] == []
            assert node["outputs"] == []
            assert node["widgets_values"] == [FL2VA_GRAPH_SPECS[mode]["note"]]
            continue

        if node_type == "GetVideoComponents":
            assert "widgets_values" not in node
            assert socket_entry_names(node) == ["video"]
            assert widget_entry_names(node) == []
            continue

        if node_type == LORA_CLASS:
            assert len(node["widgets_values"]) == 1 + LORA_ROW_COUNT * len(LORA_FIELDS)
            rows = lora_rows(node)
            assert len(rows) == LORA_ROW_COUNT
            assert rows[0]["enabled"] is True
            assert rows[0]["lora_name"] == EXAMPLE_LORA_NAME
            assert rows[0]["strength"] == working_graph_strength()
            continue

        if node_type == AV_PREVIEW_CLASS:
            assert widget_entry_names(node) == list(fixed_values[AV_PREVIEW_CLASS])
            assert socket_entry_names(node) == ["images", "audio", "meta_batch", "vae"]
            values = node["widgets_values"]
            assert isinstance(values, dict)
            assert set(values) == set(fixed_values[AV_PREVIEW_CLASS]) | {"videopreview"}
            assert values["format"] == "video/h264-mp4"
            assert values["pix_fmt"] == "yuv420p"
            assert values["videopreview"] == {"hidden": False, "paused": True, "params": {}}
            continue

        expected = fixed_values[node_type]
        assert widget_entry_names(node) == list(expected)
        values = node["widgets_values"]
        assert isinstance(values, list) and len(values) == len(expected)

    for node_type in ("UNETLoader", "CLIPLoader", "VAELoader"):
        for node in nodes_by_type(graph, node_type):
            assert MODEL_FILE_PATTERN.match(node["widgets_values"][0]), (
                f"{node_type} must reference a synthetic example model file"
            )


@pytest.mark.parametrize("mode", FL2VA_MODE_IDS)
def test_fl2va_guide_container_and_blank_authored_state(mode):
    graph = load_fl2va_graph(mode)
    extender = node_of_type(graph, EXTENDER_CLASS)
    state = json.loads(widget_value(extender, "clips_json"))

    assert state["version"] == 2
    assert state["generation_mode"] == "fl2va"
    assert state["motion_context"] is False
    assert state["causal_lineage"] == [clip["id"] for clip in state["clips"]]

    clips = state["clips"]
    assert len(clips) == FL2VA_CLIP_COUNT
    for clip in clips:
        assert clip["guide_schema"] == pe.GUIDE_SCHEMA_VERSION == 2, (
            "the modern guide container must ship on every FL2VA clip"
        )
        assert clip["guides"] == [], "the shipped template carries no guide rows"
        assert clip["prompt"] == ""
        assert clip["name"] == ""
        assert clip["first_frame"] is None and clip["last_frame"] is None
        assert clip["first_source"] == "manual"
        assert clip["loras"] == []
        assert clip["local_refs"] == {"version": 1, "images": [], "videos": [], "audios": []}
        assert clip["validated"] is False
        assert clip["duration"] == FL2VA_CLIP_DURATION

    fl2va_timeline = state["mode_clips"]["fl2va"]
    assert [clip["id"] for clip in fl2va_timeline] == [clip["id"] for clip in clips]
    for clip in fl2va_timeline:
        assert clip["guide_schema"] == 2 and clip["guides"] == []

    ref2va_timeline = state["mode_clips"]["ref2va"]
    assert len(ref2va_timeline) == FL2VA_CLIP_COUNT
    for clip in ref2va_timeline:
        assert clip["prompt"] == "" and clip["guides"] == []
        assert clip["first_frame"] is None and clip["last_frame"] is None

    assert widget_value(extender, "scene_brief") == ""
    assert widget_value(extender, "enhancement_system_prompt") == ""
    assert widget_value(extender, "enhancement_model") == ""
    assert json.loads(widget_value(extender, "refs_json")) == {
        "version": 2,
        "refs": [None] * MAX_REFERENCE_SLOTS,
    }

    # No reference or media socket is wired; only the model/text/decode chain is.
    wired = {
        entry["name"] for entry in extender["inputs"] if entry.get("link") is not None
    }
    assert wired == {"clip", "vae", "audio_vae", "fl2va_model", "enhancement_model"}


@pytest.mark.parametrize("mode", FL2VA_MODE_IDS)
def test_fl2va_sanitization_scan_and_note_text(mode):
    raw = fl2va_graph_text(mode)

    assert raw.isascii(), "the example graph must stay plain ASCII"
    for token in FORBIDDEN_LITERALS:
        assert token not in raw, f"the example graph must not contain {token!r}"
    assert not WINDOWS_PATH_PATTERN.search(raw), "no absolute Windows path may appear"
    assert not UNC_PATH_PATTERN.search(raw), "no UNC path may appear"
    assert not POSIX_HOME_PATTERN.search(raw), "no user home path may appear"
    assert not CREDENTIAL_PATTERN.search(raw), "no credential-shaped token may appear"
    assert "\\\\" not in raw, "no escaped backslash (path) may appear"

    graph = load_fl2va_graph(mode)
    assert graph["extra"] == {}
    for node in graph["nodes"]:
        values = node.get("widgets_values")
        if isinstance(values, dict):
            assert "fullpath" not in json.dumps(values)
            assert (values.get("videopreview") or {}).get("params") == {}

    notes = nodes_by_type(graph, NOTE_CLASS)
    assert len(notes) == 1, "exactly one usage note ships in each example"
    body = notes[0]["widgets_values"][0]
    assert body == FL2VA_GRAPH_SPECS[mode]["note"]
    assert body.strip()
    assert len(body) <= NOTE_LIMIT
    assert not WINDOWS_PATH_PATTERN.search(body)
    assert "http" not in body
    assert "+ Add Guide" in body
    assert "Fixed" in body and "PE chooses" in body
    assert "This file ships with no prompts, no media and no credentials." in body

    # No private provider model identifier: the picker ships a synthetic placeholder.
    picker = node_of_type(graph, PICKER_CLASS)
    assert picker["widgets_values"][2] == "example-enhancement-model"

    # Only the Note and the Extender's structured clips/refs state may carry longer text.
    for node in graph["nodes"]:
        if node["type"] in (NOTE_CLASS, EXTENDER_CLASS):
            continue
        for value in string_widget_values(node):
            assert "\n" not in value, f"only the Note may carry multi-line text ({node['type']})"
            assert len(value) <= LONG_VALUE_LIMIT, (
                f"unexpected long text {value!r} in {node['type']}"
            )


@pytest.mark.parametrize("mode", FL2VA_MODE_IDS)
def test_fl2va_link_integrity(mode):
    graph = load_fl2va_graph(mode)
    nodes = {node["id"]: node for node in graph["nodes"]}
    links = {link[0]: link for link in graph["links"]}
    assert len(links) == len(graph["links"])

    for link_id, origin_id, origin_slot, target_id, target_slot, link_type in graph["links"]:
        assert origin_id in nodes, f"link {link_id} names a missing source node"
        assert target_id in nodes, f"link {link_id} names a missing target node"
        origin = nodes[origin_id]
        target = nodes[target_id]
        assert 0 <= origin_slot < len(origin["outputs"])
        assert 0 <= target_slot < len(target["inputs"])
        output = origin["outputs"][origin_slot]
        target_input = target["inputs"][target_slot]
        assert link_id in (output.get("links") or [])
        assert target_input.get("link") == link_id
        assert target_input["type"] == link_type

    for node in graph["nodes"]:
        for index, entry in enumerate(node.get("inputs", ())):
            if entry.get("link") is None:
                continue
            link = links.get(entry["link"])
            assert link is not None, f"input {entry['name']} references a missing link"
            assert link[3] == node["id"] and link[4] == index
        for index, output in enumerate(node["outputs"]):
            for link_id in output.get("links") or []:
                link = links.get(link_id)
                assert link is not None, f"output {output['name']} references a missing link"
                assert link[1] == node["id"] and link[2] == index


@pytest.mark.parametrize("mode", FL2VA_MODE_IDS)
def test_fl2va_final_decode_and_av_preview_wiring(mode):
    graph = load_fl2va_graph(mode)
    links = {link[0]: link for link in graph["links"]}

    def link_to(origin, target, output_index=0):
        matches = [
            links[link_id]
            for link_id in (origin["outputs"][output_index]["links"] or [])
            if links[link_id][3] == target["id"]
        ]
        assert len(matches) == 1, (
            f"{origin['type']} output {output_index} is not wired to {target['type']} exactly once"
        )
        return matches[0]

    unet = node_of_type(graph, "UNETLoader")
    lora = node_of_type(graph, LORA_CLASS)
    extender = node_of_type(graph, EXTENDER_CLASS)
    final_decode = node_of_type(graph, FINAL_DECODE_CLASS)
    components = node_of_type(graph, "GetVideoComponents")
    preview = node_of_type(graph, AV_PREVIEW_CLASS)
    clip_loader = node_of_type(graph, "CLIPLoader")
    video_vae = next(
        node
        for node in nodes_by_type(graph, "VAELoader")
        if node["widgets_values"][0] == "example_video_vae.safetensors"
    )
    audio_vae = next(
        node
        for node in nodes_by_type(graph, "VAELoader")
        if node["widgets_values"][0] == "example_audio_vae.safetensors"
    )

    unet_to_lora = link_to(unet, lora)
    assert unet_to_lora[4] == 0 and unet_to_lora[5] == "MODEL"
    lora_to_extender = link_to(lora, extender)
    assert lora_to_extender[5] == "MODEL"
    assert extender["inputs"][lora_to_extender[4]]["name"] == "fl2va_model"
    assert extender["inputs"][0]["name"] == "model" and extender["inputs"][0]["link"] is None

    cache_link = link_to(extender, final_decode)
    assert cache_link[4] == 0 and cache_link[5] == CACHE_TYPE
    for vae_node, slot in ((video_vae, 1), (audio_vae, 2)):
        vae_link = link_to(vae_node, final_decode)
        assert vae_link[4] == slot and vae_link[5] == "VAE"
        assert len(vae_node["outputs"][0]["links"] or []) == 2

    video_link = link_to(final_decode, components)
    assert video_link[4] == 0 and video_link[5] == "VIDEO"
    images_link = link_to(components, preview, 0)
    assert images_link[4] == 0 and images_link[5] == "IMAGE"
    audio_link = link_to(components, preview, 1)
    assert audio_link[4] == 1 and audio_link[5] == "AUDIO"
    assert [output["name"] for output in preview["outputs"]] == ["Filenames"]

    wired = {entry["name"]: links[entry["link"]] for entry in extender["inputs"] if entry.get("link")}
    assert wired["clip"][1] == clip_loader["id"]
    assert wired["vae"][1] == video_vae["id"]
    assert wired["audio_vae"][1] == audio_vae["id"]


def test_fl2va_pair_differs_only_in_mode_and_note():
    first = load_fl2va_graph("review_first")
    second = load_fl2va_graph("automatic")

    assert first["id"] != second["id"]
    assert first["last_node_id"] == second["last_node_id"]
    assert first["last_link_id"] == second["last_link_id"]

    def normalized(graph, note):
        clone = json.loads(json.dumps(graph))
        clone["id"] = ""
        index = widget_names(extender_input_types()).index("enhancement_mode")
        for node in clone["nodes"]:
            if node["type"] == EXTENDER_CLASS:
                node["widgets_values"][index] = "<mode>"
            elif node["type"] == NOTE_CLASS:
                node["widgets_values"] = [note]
        return clone

    assert normalized(first, "<note>") == normalized(second, "<note>")
