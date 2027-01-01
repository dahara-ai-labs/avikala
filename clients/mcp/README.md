# avikala-mcp

An MCP server with one tool, `parse_document`: an agent gives it the path of a PDF, PNG or JPEG in a workspace folder, and gets the document's Markdown. It runs over stdio only and opens no port.

It reads the file in one of two ways:

- **On this computer**, with the engine that `avikala setup` installs. For a Mac with an Apple chip. The pages stay on your computer; the text read in them goes to your client, and so to the model it uses.
- **With a target**: it sends the file to a running [avikala](https://github.com/dahara-ai-labs/avikala) **target**, a server you run that implements the project's job API. For Linux, Windows and macOS.

This is early software, before version 1.0.

## Install it

It needs Python 3.12, the version it is tested on, and [uv](https://docs.astral.sh/uv/). Pass `--python 3.12`, as uv may otherwise choose a newer Python.

To read on this computer, with the extra `local`:

```sh
uv tool install --python 3.12 "avikala-mcp[local]" --with-executables-from avikala
avikala setup
```

If the `avikala` command is installed already, leave out `--with-executables-from avikala`, and keep the two at the same version.

To send to a target, which needs no model on this computer:

```sh
uv tool install --python 3.12 avikala-mcp
```

## Configure it

The command is `avikala-mcp`. It reads its settings from its environment:

| Variable | What it is |
| --- | --- |
| `AVIKALA_MCP_WORKSPACE` | Required. The folder documents are read from, as an absolute path. Nothing outside it is read. |
| `AVIKALA_MCP_URL` | The target's base URL. Unset, or `local`, to read on this computer. `http://` is accepted only for this machine. |
| `AVIKALA_MCP_AUTH` | Required with a target's URL: `gateway`, `modal` or `none`, which is only for a URL on this machine. |

The credentials of each mode, the other settings and an example `mcpServers` entry are in [the tool's documentation](https://github.com/dahara-ai-labs/avikala/blob/main/docs/mcp.md).

## Licence

Apache License, Version 2.0. `NOTICE` records what the project takes from others.
