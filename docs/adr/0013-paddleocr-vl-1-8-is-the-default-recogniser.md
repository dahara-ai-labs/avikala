# PaddleOCR-VL-1.8 is the default recogniser

**Accepted.** The owner chose PaddleOCR-VL-1.8 on 27 December 2026. On 28 December 2026 the owner agreed that it may be the real engine of the Modal target, and that it takes the place of PaddleOCR-VL-1.6 among the recognisers the project measures.

Where a person names no **recogniser**, the project's is PaddleOCR-VL-1.8: `slm-ocr parse` and `slm-ocr setup` with no `--profile`, the app, and the real **engine** of the Modal **target**. Wherever an engine's address is given, its profile is still named, as before. **Layout detection** stays PP-DocLayoutV3.

The owner chose it on 27 December 2026, after a trial on a developer's computer, to be confirmed on a GPU ([issue #244](https://github.com/daharalabs/slm-ocr-pipeline/issues/244)). A session on a GPU the same day (UTC) served the publisher's weights with vLLM and read the project's test documents and a paper of 15 pages through the pipeline. It also showed a fault: on a page with many identical lines the answer repeats itself to the token limit, and that **element** fails ([issue #242](https://github.com/daharalabs/slm-ocr-pipeline/issues/242)).

The model's card declares Apache License, Version 2.0, and links to a licence file that its repository does not hold. The owner decided to treat it as Apache-2.0; `NOTICE` records both facts.

## What was rejected

- **Keeping GLM-OCR as the default.** It stays a choice, with its profile, its engines and its results unchanged.
- **A recogniser chosen by the script of the page** ([issue #265](https://github.com/daharalabs/slm-ocr-pipeline/issues/265)): not before the project's own figures show where it would help.
- **Changing the layout model with it.** The publisher pairs this recogniser with PP-DocLayoutV4; that is a decision of its own.

## Consequences

- **Pictures are not read.** The recogniser is sent no `image`, `chart`, `seal`, header image or footer image, unless one is the page's content or `--read-pictures on` is given ([the pipeline](../pipeline.md#pictures-a-recogniser-is-not-sent)).
- **Tables are asked in OTSL** and converted to the result's HTML. A table that cannot be converted is a failed element.
- **It reads elements, not whole pages**, so it is for the two-stage shape. `--shape single-stage` with no `--profile` is refused: the message says why and names the profiles that read whole pages.
- **Table headings are not marked.** A table whose first row is a heading is marked as such by neither this recogniser nor GLM-OCR.
- **The simulator stays on the GLM-OCR profile.** It echoes the request, and an echo is no table in OTSL.
- **Comparisons with the GLM-OCR SDK baseline stay on GLM-OCR**, so that only the pipeline differs ([ADR 0002](0002-own-pipeline-not-glm-ocr-sdk.md)).
- **On a Mac** the local engine runs the publisher's own GGUF files, about 1.8 GB: a smaller download than GLM-OCR's 2.3 GB.
- **The Modal target** offers both real engines, which amends choice C172 of the [milestone 6 breakdown](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/plans/milestone-06-modal-target.md).
- **It takes the place of PaddleOCR-VL-1.6** in the first tier of recognisers and as the second one served with SGLang (D12 and D14, deviations V8 and V9).
- **The GPU runs of milestone 5** are planned again; which recogniser they measure is decided then.
