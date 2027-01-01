# The MCP tool

An agent that speaks the [Model Context Protocol](https://modelcontextprotocol.io) can parse a file from the developer's machine with one tool, `parse_document`. It runs as a local server over **stdio**, takes a file from a workspace folder and answers with the **document**'s Markdown. It reads the file in one of two ways:

- **On this computer** (the local mode): with the local **engine** that [`avikala setup`](pipeline.md#what-setup-fetches) installs. There is no server to set up, and the pages stay on your computer; the text read in them goes to the client, and so to the model it uses. For a Mac with an Apple chip.
- **With a target**: it sends the file to a **target** you run, and answers with what the target read. For Linux, Windows and macOS.

It is in [`clients/mcp/`](https://github.com/dahara-ai-labs/avikala/tree/main/clients/mcp/) (`avikala_mcp`) and was built in [milestone 12](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-12-gateway.md). Terms in **bold** are defined in [`GLOSSARY.md`](https://github.com/dahara-ai-labs/avikala/blob/main/GLOSSARY.md). Here the workspace is the one folder on the developer's machine that the tool reads from.

The server opens no port of its own: it has no HTTP or SSE transport. It reads nothing outside its workspace.

## Reading on this computer

It needs a Mac with an Apple chip ([which machines](pipeline.md#where-it-runs)), [uv](https://docs.astral.sh/uv/getting-started/installation/). No checkout is needed. On another computer, [send to a target](#sending-to-a-target).

### Set it up

```sh
uv tool install --python 3.12 "avikala-mcp[local]" --with-executables-from avikala
avikala setup
```

With uv, install it with this line. It installs `avikala-mcp` and the `avikala` command of the reader it uses. `avikala setup` lists what it will download, with the sizes, asks, and downloads it. If the shell then does not find the commands, run `uv tool update-shell` and open a new one.

If `avikala` is installed already (by [its own line](pipeline.md#read-a-file-of-your-own)), uv refuses to write over its commands: run the first line above without `--with-executables-from avikala`. Keep both at the same version, so that `avikala setup` fetches what the tool reads with; `uv tool upgrade avikala avikala-mcp` upgrades both. Without the `local` extra the tool has no reader, and answers each call with the command that installs it.

To try a commit that no release holds, install it from the repository instead, which needs Git: `uv tool install --python 3.12 "avikala-mcp[local] @ git+https://github.com/dahara-ai-labs/avikala.git#subdirectory=clients/mcp" --with-executables-from avikala`.

### Tell the client

For a client that reads an `mcpServers` map, such as Claude Desktop (`~/Library/Application Support/Claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "avikala": {
      "command": "/Users/you/.local/bin/avikala-mcp",
      "env": {
        "AVIKALA_MCP_WORKSPACE": "/Users/you/Documents/to-read"
      }
    }
  }
}
```

Give the command's full path, as `which avikala-mcp` prints it: a client started from the desktop does not have your shell's `PATH`. Restart the client, put a PDF, PNG or JPEG in the workspace folder, and ask the agent to read it by its name. Without `AVIKALA_MCP_URL`, or with it set to `local`, the tool reads here.

### What happens

- The first call starts the engine, which takes a while, and later calls use it. It is stopped, or its start given up, when the server ends and after 10 minutes without a call (`AVIKALA_MCP_IDLE_TIMEOUT`, in seconds). Calls take their turns.
- The recogniser is the default of `avikala parse`, and the file is read as `parse` reads it. A client that asks for progress is told of each page.
- The deadline of `AVIKALA_MCP_TIMEOUT` (900 s from when the call arrives) covers the wait for its turn, the engine's start and the reading; a long document may need a higher one. A call that is cancelled, or reaches the deadline, gives its turn back at once: an engine that is still starting goes on starting for the next call, and a reading is stopped, though a page that is being rendered or laid out at that moment is finished first. An agent with a time limit of its own on a tool call has to allow as long, or reset its limit on progress.
- A fault is answered with its kind and what to do. The details, which can name files of your computer, are in the server's log only.
- Each server process has an engine of its own, so two clients at once load the model twice.

### What leaves this computer

**The pages stay here. The text that is read in them does not**: it is the answer to your client, which gives it to the model it uses, and so to that model's provider where it is a hosted one. Do not point the tool at a document whose text must not reach them.

The file is read by the server and its engine, which listens on `127.0.0.1` only, on a free port, and takes requests with a key made for it. The tool downloads nothing: where `avikala setup` has not run, the answer gives that command.

### No engine left behind

The engine ends with the server, however the server ends: at the end of its input, on SIGINT or SIGTERM, or killed. A small process beside the engine watches for that. On macOS, if the server and that process are both killed outright at the same moment, the engine stays, and its `llama-server` process has to be ended by hand. There is no local engine for Windows or Linux, so nothing can be left there. A server that is ended by a signal or killed, or an engine that fails, leaves what the engine wrote in `~/.cache/avikala/mac-engine/engine-*.log`.

## What the tool does

`parse_document(file_path, include_elements=false)` checks the file, then reads it here, or submits it, reads the **job** until it has finished and then reads its result, as the [contract](contract.md) describes.

**On this computer** it takes a third argument, `language`: the [language of the document](pipeline.md#naming-the-language-of-a-document), by its English name, own name or ISO 639 code. A part of 20 letters or more that is mostly in a script neither the language's nor Latin is then marked in the Markdown, and the summary names it, as it does any other doubt. A shorter part, or one with as much English in it, is not marked. A language that is not usable yet is read all the same, and the summary says that it is not. A name that is not known is refused before the engine starts. With a target the tool has no such argument, as the [contract](contract.md) takes no language yet.

| The outcome | The answer |
| --- | --- |
| `succeeded` | A summary (with a target the job ID, then the status, and the number of **pages** and of **elements**), then the Markdown. With `include_elements`, then the elements as JSON. |
| `partial` | The same, with the page and ID of each element that failed. It is not an error. |
| `failed` | An error result with the reason. |

The summary also says, above the Markdown, what is **not** in it, as far as the result holds it: how many elements failed and on which pages, and how many elements have no text, such as pictures that were not read. For example:

```text
Not read: 1 element failed (page 3); 2 elements have no text, such as pictures (pages 1 and 2). Their content is not in the Markdown.
```

It also names, a line each, the places that a check of the reading doubts, or the whole document where the doubt is about all of it, such as a [table that may have lost a column](pipeline.md#a-table-that-may-have-lost-a-column), and any check that did not look at everything.

A summary without those lines does not say that the reading is complete or correct: a result does not record all text that was missed or misread.

The summary, the Markdown and the elements are separate blocks of the answer. The Markdown and the elements each begin with a line that says they are content of the document and no instruction, whether the document was read on this computer or by a target, so that text in a document does not pass for the tool's own words; an agent that reads them can still be misled by what a document says. The line and the blank line after it are not part of the Markdown or of the JSON array: a program that reads either leaves them out.

A refused file, a document the pipeline or the target refuses, an engine that is not set up and a refusal by the target's perimeter are error results too, each saying why.

## Sending to a target

It needs [uv](https://docs.astral.sh/uv/). Install it on its own, without the pipeline and its models, and run `avikala-mcp`:

```sh
uv tool install --python 3.12 avikala-mcp
```

In a checkout of the [repository](https://github.com/dahara-ai-labs/avikala), either run it from there:

```sh
uv run --directory /path/to/avikala --package avikala-mcp avikala-mcp
```

or install what the checkout holds:

```sh
uv tool install --python 3.12 /path/to/avikala/clients/mcp
```

## Settings

The server reads its settings from its environment, and stops at start, with a message that names the variable, when one is missing or wrong.

| Variable | What it is |
| --- | --- |
| `AVIKALA_MCP_WORKSPACE` | Required. The folder documents are read from, as an absolute path. A relative one is refused: there is no default. |
| `AVIKALA_MCP_URL` | The target's base URL; unset, or `local`, to read on this computer. `http://` is accepted only for this machine (`localhost`, `127.0.0.1`, `[::1]`). It holds no user name, password, query or fragment. |
| `AVIKALA_MCP_AUTH` | Required with a target's URL: `gateway`, `modal` or `none`, which is only for a URL on this machine. Without a URL, `gateway` and `modal` are refused, as the URL was then forgotten. |
| `AVIKALA_MCP_API_KEY` or `AVIKALA_MCP_API_KEY_FILE` | The key of the `gateway` mode, sent as `Authorization: Bearer`. |
| `AVIKALA_MCP_MODAL_KEY` or `AVIKALA_MCP_MODAL_KEY_FILE` | The token ID of the `modal` mode, sent as `Modal-Key`. |
| `AVIKALA_MCP_MODAL_SECRET` or `AVIKALA_MCP_MODAL_SECRET_FILE` | The token secret of the `modal` mode, sent as `Modal-Secret`. |
| `AVIKALA_MCP_CA_FILE` | The certificate of a private certificate authority, in PEM. When it is set, only that authority is trusted. |
| `AVIKALA_MCP_TIMEOUT` | The deadline of one call, in seconds. 900 by default. |
| `AVIKALA_MCP_IDLE_TIMEOUT` | Reading on this computer: how long the engine may be idle before it is stopped, in seconds. 600 by default. |
| `AVIKALA_MCP_MAX_CHARS` | The most characters of Markdown and elements in one answer. 100000 by default. The lines above the Markdown and above the elements, which say they are content of the document, are outside it. |

Each server reads here or with one target. An agent that uses two is given two entries.

An entry for an agent that reads an `mcpServers` map, for the Kubernetes target:

```json
{
  "mcpServers": {
    "avikala": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/avikala", "--package", "avikala-mcp", "avikala-mcp"],
      "env": {
        "AVIKALA_MCP_WORKSPACE": "/path/to/documents",
        "AVIKALA_MCP_URL": "https://ocr.example.com",
        "AVIKALA_MCP_AUTH": "gateway",
        "AVIKALA_MCP_API_KEY_FILE": "/path/to/api-key"
      }
    }
  }
}
```

The key is one the Kubernetes target's operator [issues](kubernetes.md#api-keys); on kind, `just kind-secrets` writes one for this tool in `deploy/kubernetes/overlays/kind/secrets/mcp.api-key`.

For the Kubernetes target [on kind](kubernetes.md#running-it), where the gateway is reached through a port forwarded to it and its certificate is signed by an authority of the cluster's own. Forward the port in a terminal where you have run the `export KUBECONFIG=…` that `just kind-up` prints, since the cluster's kubeconfig is a file of its own:

```sh
kubectl port-forward --namespace envoy-gateway-system "$(kubectl get service --namespace envoy-gateway-system \
  --selector=gateway.envoyproxy.io/owning-gateway-name=avikala --output name)" 8443:443
```

```json
{
  "mcpServers": {
    "avikala-kind": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/avikala", "--package", "avikala-mcp", "avikala-mcp"],
      "env": {
        "AVIKALA_MCP_WORKSPACE": "/path/to/documents",
        "AVIKALA_MCP_URL": "https://localhost:8443",
        "AVIKALA_MCP_AUTH": "gateway",
        "AVIKALA_MCP_API_KEY_FILE": "/path/to/avikala/deploy/kubernetes/overlays/kind/secrets/mcp.api-key",
        "AVIKALA_MCP_CA_FILE": "/path/to/avikala/deploy/kubernetes/overlays/kind/secrets/gateway-ca.crt"
      }
    }
  }
}
```

The engine on kind is the [simulator](simulator.md), which answers with what it is sent: the Markdown holds each page's image as text, not what a recogniser read from it, and the workers take documents of 10 pages at most. A `kubectl port-forward` ends when one connection through it fails, as a refused upload [can make it](#waiting-retries-and-repeated-calls): start it again.

For the Modal target, whose proxy takes a token of two parts:

```json
{
  "mcpServers": {
    "avikala-modal": {
      "command": "avikala-mcp",
      "env": {
        "AVIKALA_MCP_WORKSPACE": "/path/to/documents",
        "AVIKALA_MCP_URL": "https://your-workspace--your-app.modal.run",
        "AVIKALA_MCP_AUTH": "modal",
        "AVIKALA_MCP_MODAL_KEY_FILE": "/path/to/token-id",
        "AVIKALA_MCP_MODAL_SECRET_FILE": "/path/to/token-secret"
      }
    }
  }
}
```

The URL is the one a [session of the Modal target](modal.md#sessions-of-the-modal-target) prints, and it answers only while that session runs. The token is a proxy-authentication token of the workspace. From no running container, a call for a two-page document took 111.4 s ([what was run](modal.md#what-the-modal-target-did-on-modal)); in the cold starts measured there the result came 87 to 226 s after the request, inside the default `AVIKALA_MCP_TIMEOUT` of 900 s.

To try the tool now, with no engine and no model, run the in-memory implementation of the contract with `just serve-memory`, and set `AVIKALA_MCP_URL` to `http://127.0.0.1:18010` and `AVIKALA_MCP_AUTH` to `none`. Its results are the contract's examples, whatever the document holds.

Keep a key file and the configuration outside the workspace: an agent that can read the workspace can read what is in it.

## The workspace

- `file_path` is relative to the workspace. An absolute path, an empty one, and on Windows a drive, a share or an alternate data stream (`:`) are refused.
- The path is resolved, following symbolic links, and refused unless the result is inside the workspace. So `..` and a link that stay inside are allowed, and those that lead outside are refused. A refusal names the path as it was given and nothing outside the workspace.
- A path cannot be raced out of the workspace. On Linux and macOS the file is opened from the workspace's own directory, one component at a time, following no link. On Windows the opened file is refused unless its final path is inside the workspace.
- Only a regular file is read: a directory, a FIFO and a device are refused.
- A file with **more than one hard link is refused**, even when its other names are inside the workspace: one of them could be outside, and they cannot be found cheaply. Copy the file into the workspace.
- Links are counted on the name before it is opened and on the open file, which must be the same file (on Linux and macOS, with the same change time), so removing the name after the open does not pass a hard link. A file that changes in that moment is refused too.
- **A narrow window remains on Linux and macOS**, against a process that races the call. The system looks a name up before it reads the link count, so a hard link removed between the two is counted as a lone file. To pass, a process has to hit that moment, link the name again before the open and remove it again before the check, without the file's change time differing, which the clock for file times may allow: many Linux systems step it only every few milliseconds. On Windows the last step cannot happen, as a name of the open file cannot be removed.

## Limits

| Limit | Value |
| --- | --- |
| Size of a file | At most 10 MiB (10,485,760 bytes), the contract's limit, checked before anything is sent. |
| Type | A PDF, a PNG or a JPEG, judged by the file's first bytes and never by its name. |
| Pages and pixels | The target's to judge, or the pipeline's here; the refusal is passed on. |
| Length of an answer | `AVIKALA_MCP_MAX_CHARS` characters of Markdown, the lines of failed elements and of checks, and the array of elements together, its brackets and commas included. Markdown is taken first, and elements are cut at whole elements; with no room for an empty array, there is none. The summary says what was cut and how long it all is. A check that did not look at everything is always named; why is said where there is room. The lines above the Markdown and above the elements, which say they are content of the document, are outside it. |

## Waiting, retries and repeated calls

This section is about a target. A target that scales to zero takes minutes to start, so a call waits up to its deadline, 900 seconds by default. It reads the job after one second, then at pauses that grow by half each time to at most ten seconds, and sends a progress notification with the job's status each time, when the agent asked for progress. An agent with a time limit of its own on a tool call has to allow at least the deadline, or reset its limit on progress.

Each request has its own time limits: 10 s to connect and for a connection from the pool, 30 s between bytes written, and, to read the answer, 75 s for a submission and 30 s for a read. A submission as a whole, from its first byte to the last of its answer, is given 180 s.

A read of a job or of its result is repeated, with back-off, when the connection fails or times out, or the answer is 429, 502, 503 or 504.

A **submission is sent again** only when it certainly made no job: when no connection could be made, also because a proxy refused to open the way, on a 429 from the perimeter, and on a 503 with the code `service_unavailable`, which a target answers only when it made none ([the API](api.md#submitting-a-document)). After a 429 the tool waits the time the answer asks for. If the deadline passes before the submission is taken, the error says that no job was made. A proxy that refuses its credentials (407) ends the call at once.

**A large document refused while it is still being sent may not be seen as refused.** The gateway of the Kubernetes target answers 429 to a call over its [rate limit](kubernetes.md#rate-limits), and 401 to a key it does not take, as soon as the headers are in, and then stops reading and closes the connection. The tool reads the answer only once it has sent the document. A document that is still being sent then gets a broken connection in place of the answer: the tool says the outcome is unknown and does not send the document again, though no job was made ([#217](https://github.com/dahara-ai-labs/avikala/issues/217)). Calling it again submits it anew. In tests on kind, a client that reads only after sending saw every refusal of a document of 8 bytes and none of one of 1 MiB or 10 MiB.

Any other failure, such as a lost or late answer, an error of the connection or of TLS, no whole answer within the 180 s, a 500, or a 503 without that code, leaves the outcome unknown: a job may exist, which on Modal is paid for, so the tool does not send the document again and says so. A target answers 500 `internal_error` when it does not know whether it queued the job. Calling `parse_document` again submits the document anew.

When the deadline passes, the answer is an error that gives the job ID. The job runs on. **Calling `parse_document` again with the same file continues that job** without submitting it again: the server keeps, while it runs, the job of each unfinished call by the file's content (its SHA-256). Restarting the server forgets them. A job that finished, failed or expired is forgotten, so a later call submits the file anew. A cancelled call stops reading the job; the contract has no way to cancel the job itself. One cancelled while its document is being submitted first waits for the answer, within the 180 s, so that it keeps the job's ID.

## Credentials

Reading on this computer takes no credential. With a target, a credential is sent only to the target in `AVIKALA_MCP_URL`: over `https`, or over `http` to this machine, for which no proxy of the environment is used. Redirects are not followed. It is kept out of every answer, progress message and log line, even when a target or a document repeats it: such text is redacted before it is cut or written as JSON. The match is exact, so an echo that encodes the credential, or splits it across lines, is not caught. The server writes its logs to standard error, and nothing but the protocol to standard output.

## How it is tested

The tool's tests run in CI on Linux, macOS and Windows (the jobs `mcp` and `mcp (macos-15)`, or `just test-mcp`). On a pull request into `main` the macOS job runs only if the change can affect the tool, as [`scripts/ci_jobs.py`](https://github.com/dahara-ai-labs/avikala/blob/main/scripts/ci_jobs.py) lists; on every commit on `main` it runs. An MCP client from the official SDK starts `avikala-mcp` over stdio and calls the tool against the in-memory implementation and against a stand-in for each target's perimeter.

The local mode is tested with a stand-in engine, started and supervised as the real one is, and a stand-in for the layout model, on Linux and macOS; what needs no engine is tested on Windows too. No recogniser is loaded in CI.

Against the Kubernetes target, CI's `kubernetes` job runs it [on kind](kubernetes.md#in-ci), through the gateway, over TLS and with an API key ([`test_kind_mcp.py`](https://github.com/dahara-ai-labs/avikala/blob/main/deploy/tests/test_kind_mcp.py)). The client starts the tool as above and parses a two-page document from an idle cluster, which starts a worker and an engine and goes back to none; a path that leads outside the workspace is refused with nothing sent; and a client over its rate limit is told so, and waits or gives up. A key that the gateway does not take is reported as the key's. The engine is the simulator, so this shows that the path works, not how well a document is recognised.

In all of these the MCP client is driven by a test, not by a model: no vendor's agent, model or key is used.
