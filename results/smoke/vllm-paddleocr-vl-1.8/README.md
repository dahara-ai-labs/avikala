# Smoke output of vllm-paddleocr-vl-1.8

What the engine returned for the project's own fixture documents, one file each.

- Engine: vllm 0.36.0, image `vllm/vllm-openai:v0.36.0@sha256:690e6f539ad5745f0637f6eb0aff180733778e80c3a15fbed66952b131456aa2`
- Recogniser: `PaddlePaddle/PaddleOCR-VL-1.8` at `7ce6ff8e4aac449e61f6086641912161b09216ae`
- GPU: L4 (requested; not read in the container)
- Commit: `febcb41bde2da204439b5e6456f8cea17ef1bc7f`, a merge made on the machine that ran the session and never pushed, of `ebce52209fe1117d1dcc8842bbb78e9d3d27b524` ([#307](https://github.com/daharalabs/slm-ocr-pipeline/pull/307)) and `df207b0efe786ad3965ee40a3ddcb7a883a1f1f1` ([#306](https://github.com/daharalabs/slm-ocr-pipeline/pull/306))
- Run: 2026-12-27, `just modal-session vllm-paddleocr-vl-1.8 --limit 60`

```sh
slm-ocr parse core/tests/documents/text-page.pdf --engine-url '<engine-url>' --model PaddlePaddle/PaddleOCR-VL-1.8 --profile paddleocr-vl-1.8 --shape two-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/text-page.pdf --engine-url '<engine-url>' --model PaddlePaddle/PaddleOCR-VL-1.8 --profile paddleocr-vl-1.8 --shape single-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/scanned-page.pdf --engine-url '<engine-url>' --model PaddlePaddle/PaddleOCR-VL-1.8 --profile paddleocr-vl-1.8 --shape two-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/scanned-page.pdf --engine-url '<engine-url>' --model PaddlePaddle/PaddleOCR-VL-1.8 --profile paddleocr-vl-1.8 --shape single-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/text-page.png --engine-url '<engine-url>' --model PaddlePaddle/PaddleOCR-VL-1.8 --profile paddleocr-vl-1.8 --shape two-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/text-page.png --engine-url '<engine-url>' --model PaddlePaddle/PaddleOCR-VL-1.8 --profile paddleocr-vl-1.8 --shape single-stage --wait-ready 1200 --overall-timeout 900
```

The single-stage parse of `scanned-page.pdf` failed, its one region cut off at the token limit, so it gave no Markdown.
