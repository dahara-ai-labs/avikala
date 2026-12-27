# Smoke output of vllm-qwen3.5-4b

What the engine returned for the project's own fixture documents, one file each.

- Engine: vllm 0.36.0, image `vllm/vllm-openai:v0.36.0@sha256:690e6f539ad5745f0637f6eb0aff180733778e80c3a15fbed66952b131456aa2`
- Recogniser: `Qwen/Qwen3.5-4B` at `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`
- GPU: L4 (requested; not read in the container)
- Commit: `3185b181982f32903344f85d841faf2e32434ce1`
- Run: 2026-12-27, `just modal-session vllm-qwen3.5-4b --limit 60`

```sh
slm-ocr parse core/tests/documents/text-page.pdf --engine-url '<engine-url>' --model Qwen/Qwen3.5-4B --profile qwen3.5-4b --shape two-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/text-page.pdf --engine-url '<engine-url>' --model Qwen/Qwen3.5-4B --profile qwen3.5-4b --shape single-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/scanned-page.pdf --engine-url '<engine-url>' --model Qwen/Qwen3.5-4B --profile qwen3.5-4b --shape two-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/scanned-page.pdf --engine-url '<engine-url>' --model Qwen/Qwen3.5-4B --profile qwen3.5-4b --shape single-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/text-page.png --engine-url '<engine-url>' --model Qwen/Qwen3.5-4B --profile qwen3.5-4b --shape two-stage --wait-ready 1200 --overall-timeout 900
slm-ocr parse core/tests/documents/text-page.png --engine-url '<engine-url>' --model Qwen/Qwen3.5-4B --profile qwen3.5-4b --shape single-stage --wait-ready 1200 --overall-timeout 900
```
