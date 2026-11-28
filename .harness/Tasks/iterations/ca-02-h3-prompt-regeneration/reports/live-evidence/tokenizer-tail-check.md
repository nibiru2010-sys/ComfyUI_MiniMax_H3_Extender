# Offline H3 tokenizer tail check — CA-02 (AC4, R1-B7)

- Recorded: 2026-11-28T17:17:10Z
- Worktree commit: `254f15492214b445d7e2b68d099d2ae261c7e73f`
- Host: pinned ComfyUI **0.46.3**
- Environment form: in-process tokenizer construction and tokenization on CPU; no model weights, no network, no server
- Raw data: `tokenizer-tail-check.json` (this table is generated from it).

## Dependency set

| Member | Revision (sha256) |
|---|---|
| tokenizer `vocab.json` | `ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910` |
| tokenizer `merges.txt` | `b8e04af9c950e393054010dcef499c3f005e803e9b2da1a09b96a26c33266eb1` |
| tokenizer `tokenizer_config.json` | `021c81f54eabfd88c7f26f2d9fa601cd7e1c0f236a547e7480aaffa72dee747a` |
| host `comfy/text_encoders/minimax.py` | `46683b1cc6fba3ab8aaa181ea1d5cffc991502e0a32a383b9a4fa47188b632ad` |
| host `comfy/text_encoders/qwen3vl.py` | `30023b75336157cf5c0ba2d5065b3a052a22d9c94af40c72aab7a43f31553fe6` |
| host `comfy/sd1_clip.py` | `8f40ed12875fde10c491d0a6b084b602ce65fe47dff367deea5b494419396c78` |
| pack `prompt_enhancement.py` | `f247fad73bf3413b432deab83c1e98b1dd76c523c2692ed6bca17132c7e4c40f` |
| pack `ref2va_independent.py` | `ca4d0576241757b3807939adad750f8ac3b5c21fc690a74d7d4996277796853a` |
| pack `extender.py` | `d2100fa735fd4be947b7186beb5a6d8672a9dc2529de6f1b1a9057418805f51e` |

- Tokenizer asset directory: `comfy/text_encoders/qwen25_tokenizer` (tokenizer files only; no encoder weight file is opened or mapped).

## Prompt

The same 8,000-character synthetic prompt the step-4 encoder-boundary oracle uses:

```
marker = "⟪TAIL-MARKER-9f3c⟫"
unit   = ("<Picture 0> <Picture 9> <Video 9> <Audio 3> <b>markup</b> --> "
          "{curly} 100% & more café — 日本語 — 🎬 line break follows\n")
prompt = (unit * (8000 // len(unit) + 1))[: 8000 - len(marker)] + marker
```

- Length: 8000 characters; sha256 `ac4fd6ac519b377b0c1c2e266e08156a3c45a8d479669968d4d9368eb007d962`; tail marker `⟪TAIL-MARKER-9f3c⟫` (18 characters).

## Tokenization

| Observation | Value |
|---|---|
| Token count | 3592 |
| Repeat token count | 3592 |
| Stable across a repeat | True |
| Decoded text length | 8000 |
| Decoded text ends with the tail marker | True |
| Tail token window contains the marker | True |
| No truncation | True |
| Network guard tripped | False |

Last 16 token ids: `[1959, 75402, 21894, 102819, 1959, 147185, 26672, 5251, 9094, 640, 12, 24, 69, 18, 66, 146941]`.

## Checks

| Check | Pass |
|---|---|
| builds_without_weights_or_network | True |
| prompt_is_8000_characters | True |
| tail_marker_present_at_the_end | True |
| token_sequence_stable_across_repeat | True |
| no_truncation | True |
| no_network | True |

**Record result: PASS.**

## Limitations

- The corresponding model state is not checked: the record opens tokenizer files only.

## Reproduction

```
<comfy-install>\python_embeded\python.exe .harness/Tasks/iterations/ca-02-h3-prompt-regeneration/reports/host-composition/host-composition-probe.py --mode tokenizer
```
