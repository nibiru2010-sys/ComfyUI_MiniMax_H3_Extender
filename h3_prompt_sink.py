"""MiniMax H3 pack-internal prompt-only execution sink.

The Extender is not an output node, so the host refuses it as a
``partial_execution_targets`` entry (``prompt_no_outputs``).  A prompt-only pass
therefore submits the current API graph with this sink appended as the sole
target: the host admits the sink and its dependencies only, and the Extender's
``status`` output is what the sink consumes, so the pass can request one prompt
proposal without resolving the render-only inputs.

The node exists only in a submitted API prompt.  It is never part of a saved
workflow, it has no widget and no serializable default, and ``consume`` returns
no outputs, so it can neither change cache state nor feed anything downstream.

``DEV_ONLY`` hides it from the frontend's add-node menu and search unless dev
mode is on.
"""

from __future__ import annotations

DESCRIPTION = (
    "Pack-internal MiniMax H3 prompt-only execution sink. It exists only in a "
    "submitted API prompt, is never part of a saved workflow, has no widget, and "
    "has no side effects: it only gives the host an output node to admit for a "
    "prompt-only pass."
)


class MiniMaxH3PromptSink:
    """Host-admitted output node with one socket-only input and no outputs."""

    DESCRIPTION = DESCRIPTION

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "state": (
                    "STRING",
                    {
                        "forceInput": True,
                        "tooltip": (
                            "Pack-internal link to the MiniMax H3 Extender status "
                            "output. Never saved and never read."
                        ),
                    },
                ),
            },
        }

    RETURN_TYPES = ()
    RETURN_NAMES = ()
    FUNCTION = "consume"
    CATEGORY = "MiniMax H3"
    OUTPUT_NODE = True
    DEV_ONLY = True

    def consume(self, state):
        """Discard the linked value and report no outputs.

        Called once per prompt-only pass. Deliberately does not dereference
        ``state`` and performs no cache, store, network or log-state write.
        """
        return {}


NODE_CLASS_MAPPINGS = {
    "MiniMaxH3PromptSink": MiniMaxH3PromptSink,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "MiniMaxH3PromptSink": "MiniMax H3 Prompt Sink (internal)",
}
