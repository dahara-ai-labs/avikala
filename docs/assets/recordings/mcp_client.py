"""A small MCP client for the recording of the MCP tool, on the official Python
SDK: it starts the server it is given, asks for its tools, calls
``parse_document`` with a file, and prints the tool's name, the call and the
first lines of the answer.

    AVIKALA_MCP_WORKSPACE="$PWD" python mcp_client.py avikala-mcp invoice.pdf

The server takes its settings from the environment, as from any client. It needs
the ``mcp`` package, which the tool's own environment has.
"""

import argparse
import json
import os
from collections.abc import Sequence

import anyio
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp_types import TextContent

TOOL = "parse_document"
# How much of the answer is printed: its first lines, each to this width.
LINES, WIDTH = 14, 96


def first_lines(answer: str) -> list[str]:
    """The answer's first lines, a long one cut, and how many more there are."""
    lines = answer.splitlines()
    shown = [
        f"  {line[:WIDTH]} …" if len(line) > WIDTH else f"  {line}".rstrip()
        for line in lines[:LINES]
    ]
    if len(lines) > LINES:
        shown.append(f"  … and {len(lines) - LINES} more lines")
    return shown


async def call(server: str, document: str) -> None:
    started = StdioServerParameters(command=server, env=dict(os.environ))
    async with Client(stdio_client(started)) as client:
        offered = [tool.name for tool in (await client.list_tools()).tools]
        print(f"tools: {', '.join(offered)}")
        arguments = {"file_path": document}
        print(f"call:  {TOOL} {json.dumps(arguments)}", flush=True)
        answer = await client.call_tool(TOOL, arguments)
    said = "\n".join(
        block.text for block in answer.content if isinstance(block, TextContent)
    )
    print("the tool's error:" if answer.is_error else "answer:")
    print("\n".join(first_lines(said)))
    if answer.is_error:
        raise SystemExit(1)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Call the MCP tool once.")
    parser.add_argument("server", help="the command that starts the server")
    parser.add_argument("document", help="a file in the server's workspace")
    given = parser.parse_args(argv)
    anyio.run(call, given.server, given.document)


if __name__ == "__main__":
    main()
