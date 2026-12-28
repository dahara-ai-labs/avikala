# Smoke output of vllm-glm-ocr

What the engine returned for the project's own fixture documents, one file each.

- Engine: vllm 0.36.0, image `vllm/vllm-openai:v0.36.0@sha256:690e6f539ad5745f0637f6eb0aff180733778e80c3a15fbed66952b131456aa2`
- Recogniser: `zai-org/GLM-OCR` at `2e85a62840ccac27daa451df36c736c4636b8628`
- GPU: L4
- Commit: `3185b181982f32903344f85d841faf2e32434ce1`
- Run: 2026-12-27, `just modal-session vllm-glm-ocr --headers-file '<elsewhere>/engine-headers' --limit 45`

```sh
slm-ocr parse core/tests/documents/text-page.pdf --engine-url '<engine-url>' --model zai-org/GLM-OCR --profile glm-ocr --shape two-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/text-page.pdf --engine-url '<engine-url>' --model zai-org/GLM-OCR --profile glm-ocr --shape single-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/scanned-page.pdf --engine-url '<engine-url>' --model zai-org/GLM-OCR --profile glm-ocr --shape two-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/scanned-page.pdf --engine-url '<engine-url>' --model zai-org/GLM-OCR --profile glm-ocr --shape single-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/text-page.png --engine-url '<engine-url>' --model zai-org/GLM-OCR --profile glm-ocr --shape two-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/text-page.png --engine-url '<engine-url>' --model zai-org/GLM-OCR --profile glm-ocr --shape single-stage --wait-ready 1200 --overall-timeout 900
```
