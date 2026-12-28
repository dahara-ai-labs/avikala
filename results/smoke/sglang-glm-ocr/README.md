# Smoke output of sglang-glm-ocr

What the engine returned for the project's own fixture documents, one file each.

- Engine: sglang 1.0.1, image `lmsysorg/sglang:v1.0.1@sha256:a5e89fd879e37fe08dedf8f764c3a9af54a018350b5e316b73f4dea3942f1850`
- Recogniser: `zai-org/GLM-OCR` at `2e85a62840ccac27daa451df36c736c4636b8628`
- GPU: NVIDIA L4
- Commit: `577970f618cc57d9d8a2d18b009dc6aa28748e84`
- Run: 2026-12-27, `just modal-session sglang-glm-ocr --limit 60`

```sh
slm-ocr parse core/tests/documents/text-page.pdf --engine-url '<engine-url>' --model zai-org/GLM-OCR --profile glm-ocr --shape two-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/text-page.pdf --engine-url '<engine-url>' --model zai-org/GLM-OCR --profile glm-ocr --shape single-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/scanned-page.pdf --engine-url '<engine-url>' --model zai-org/GLM-OCR --profile glm-ocr --shape two-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/scanned-page.pdf --engine-url '<engine-url>' --model zai-org/GLM-OCR --profile glm-ocr --shape single-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/text-page.png --engine-url '<engine-url>' --model zai-org/GLM-OCR --profile glm-ocr --shape two-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/text-page.png --engine-url '<engine-url>' --model zai-org/GLM-OCR --profile glm-ocr --shape single-stage --wait-ready 1200 --overall-timeout 900
```
