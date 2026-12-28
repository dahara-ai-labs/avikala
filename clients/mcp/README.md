# slm-ocr-mcp

An MCP server with one tool, `parse_document`: an agent gives it the path of a PDF, PNG or JPEG in a workspace folder, and gets the document's Markdown.

The tool does not read the document itself. It sends it to a running [slm-ocr](https://github.com/daharalabs/slm-ocr-pipeline) **target**, a server that implements the project's job API, so it installs without any model. It runs over stdio only and opens no port.

This is early software, before version 1.0.

## Configure it

It needs Python 3.12, the version it is tested on. Install it as a tool with uv or pipx; with uv, pass `--python 3.12` to `uv tool install`, which may otherwise choose a newer Python. The command is `slm-ocr-mcp`. It reads its settings from its environment:

| Variable | What it is |
| --- | --- |
| `SLM_OCR_MCP_WORKSPACE` | Required. The folder documents are read from, as an absolute path. Nothing outside it is read. |
| `SLM_OCR_MCP_URL` | Required. The target's base URL. `http://` is accepted only for this machine. |
| `SLM_OCR_MCP_AUTH` | Required. `gateway`, `modal` or `none`, which is only for a URL on this machine. |

The credentials of each mode, the other settings and an example `mcpServers` entry are in [the tool's documentation](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/docs/mcp.md).

## Licence

Apache License, Version 2.0. `NOTICE` records what the project takes from others.
