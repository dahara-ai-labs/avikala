# PaddleOCR-VL-1.8 is the default recogniser

**Accepted.** The owner chose PaddleOCR-VL-1.8 on 27 December 2026. On 28 December 2026 the owner agreed that it may be the real engine of the Modal target, and that it takes the place of PaddleOCR-VL-1.6 among the recognisers the project measures.

Where a person names no **recogniser**, the project's is PaddleOCR-VL-1.8: `slm-ocr parse` and `slm-ocr setup` with no `--profile`, and the app. A session of the Modal **target** may name its **engine**, `vllm-paddleocr-vl-1.8`. Wherever an engine's address is given, its profile is still named, as before. **Layout detection** stays PP-DocLayoutV3.

## Why

[Issue #244](https://github.com/dahara-ai-labs/avikala/issues/244) gives the reason: GLM-OCR is trained for few scripts, and the makers of PaddleOCR-VL-1.8 report higher scores for theirs in each of the 17 languages they tested ([arXiv 2612.04209](https://arxiv.org/abs/2612.04209), Tables 16 and 17). That is their figure; nothing was measured here. What is given up: pictures are not read, and on a page with many identical lines the answer repeats itself to the token limit, so that the **element** fails ([issue #242](https://github.com/dahara-ai-labs/avikala/issues/242)).

The owner chose it on 27 December 2026, after a trial on a developer's computer, to be confirmed on a GPU. A session on a GPU the same day (UTC) served the publisher's weights with vLLM and read the project's test documents and a paper of 15 pages through the pipeline. On the test page of 12 identical lines the answer did not end within the token limit; a cut-off answer is not kept, so that it repeated the line is what is likely and not what was seen. [Its record](../modal.md#what-vllm-with-paddleocr-vl-18-did-on-modal) is in the documentation.

The issue also asks for both recognisers to be measured on the same pages on the same GPU, and for the default to be chosen on those figures. That has not been done, and no accuracy figure is published.

The model's card declares Apache License, Version 2.0, and links to a licence file that its repository does not hold. The owner decided to treat it as Apache-2.0; `NOTICE` records both facts.

## What was rejected

- **Keeping GLM-OCR as the default.** It stays a choice, with its profile, its engines and its results unchanged.
- **A recogniser chosen by the script of the page** ([issue #265](https://github.com/dahara-ai-labs/avikala/issues/265)): not before the project's own figures show where it would help.
- **Changing the layout model with it.** The publisher pairs this recogniser with PP-DocLayoutV4; that is a decision of its own.

## Consequences

- **Pictures are not read.** The recogniser is sent no `image`, `chart`, `seal`, header image or footer image, unless one is the page's content or `--read-pictures on` is given ([the pipeline](../pipeline.md#pictures-a-recogniser-is-not-sent)).
- **Tables are asked in OTSL** and converted to the result's HTML. A table that cannot be converted is a failed element.
- **It has no prompt for a whole page**, so it is for the two-stage shape. `--shape single-stage` with no `--profile` is refused: the message says why and names the profiles that have one. A named `paddleocr-vl-1.8` is used as it is, and reads a page as text.
- **Table headings are not marked.** OTSL has no header cells, so a table from this recogniser marks no heading; the GLM-OCR output committed to the repository marks none either.
- **The simulator stays on the GLM-OCR profile.** It echoes the request, and an echo is no table in OTSL.
- **Comparisons with the GLM-OCR SDK baseline stay on GLM-OCR**, so that only the pipeline differs ([ADR 0002](0002-own-pipeline-not-glm-ocr-sdk.md)).
- **On a Mac** the local engine runs the publisher's own GGUF files, about 1.8 GB: a smaller download than GLM-OCR's 2.3 GB. This changes two choices of the [milestone 4 breakdown](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-04-inference-on-modal.md): C64, so that a publisher's own conversion is used where `ggml-org` has none, and C65, so that the local engine runs a third profile.
- **The Modal target** offers both real engines, which amends choice C172 of the [milestone 6 breakdown](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-06-modal-target.md).
- **It takes the place of PaddleOCR-VL-1.6** in the first tier of recognisers and as the second one served with SGLang (D12 and D14, deviations V8 and V9).
- **The GPU runs of milestone 5** are planned again; which recogniser they measure is decided then.

## Amended on 29 December 2026: the language can be named

The owner agreed that a person may name the language of a document (`--language`, the library's `parse` and the MCP tool's local mode), and that a part of 20 letters or more which then comes back mostly in another script, neither the language's nor Latin, is marked: a finding of the check `language_script`, and a line in the Markdown ([the pipeline](../pipeline.md#naming-the-language-of-a-document)). [Issue #265](https://github.com/dahara-ai-labs/avikala/issues/265) asks, among other things: "Name a script that no recogniser here reads well, in place of a poor reading." This is a first step and less than that: the reading stays, and is marked.

**The name chooses no recogniser.** A recogniser chosen by script stays rejected, as above, until figures show where it would help. No element, outcome or exit code changes, and a parse with no language named is as it was. The language is not guessed from the page: the person says it.
