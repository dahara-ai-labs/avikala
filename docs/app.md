# The app

`slm-ocr app` opens a web app over the **pipeline**, served to your own computer alone. It is in [`clients/app/`](https://github.com/daharalabs/slm-ocr-pipeline/tree/main/clients/app/) (`slm_ocr_app`) and is being built in [milestone 14](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/plans/milestone-14-app.md). Terms in **bold** are defined in [`GLOSSARY.md`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/GLOSSARY.md). Why it has a server of its own is in [ADR 0012](adr/0012-the-app-has-a-local-server-of-its-own.md).

**What it does today:** it starts, opens in your browser, and says whether an **engine** is there. It does not open a **document** yet; that and the rest follow, task by task.

## Running it

It needs [uv](https://docs.astral.sh/uv/) and a checkout of the [repository](https://github.com/daharalabs/slm-ocr-pipeline); no package is published. It does not need Node.

```sh
uv run slm-ocr app
```

It listens on a free port of `127.0.0.1`, opens your browser and prints the address. Ctrl-C stops it.

| Option | Variable | What it does |
| --- | --- | --- |
| `--port N` | | Listen on this port instead of a free one. |
| `--no-open` | | Open no browser; only say where the app is. |
| `--engine-url URL` | `SLM_OCR_ENGINE_URL` | Where the engine is, without `/v1`. By default `http://127.0.0.1:18080`, where [`just mac-engine`](pipeline.md#try-it-on-a-mac) listens. |
| `--remote-engine` | | Allow an engine on another computer. |
| | `SLM_OCR_ENGINE_HEADERS` | Headers sent to an engine that you named with `--engine-url` or `SLM_OCR_ENGINE_URL`, one `Name: value` a line, as for [`slm-ocr parse`](pipeline.md). |

It exits with 0 once stopped, 1 if it could not start, such as when the port is taken, and 2 for a wrong command line or variable.

## What leaves your computer

The one host the app contacts is the engine. It asks the engine's `/health` whether it is ready, without any proxy of the environment and without following a redirect. The headers of `SLM_OCR_ENGINE_HEADERS`, which can hold a secret, go only to an engine that you named: where you named none, whatever listens at the default address gets no header, and the app says in one line that they are not sent. The page loads nothing from anywhere but the app: the typefaces and the one library it uses are part of the package. It checks for no update and sends no usage figures.

An engine that is not on your computer, by `localhost` or a loopback address, is refused unless you give `--remote-engine`, and then the page names it all the time: pictures of the regions of a document go there. Opening the page asks such an engine once whether it is ready, and the page does not ask again by itself, since each request can start a machine that was stopped to save money.

## Who else can reach it

A server on your own computer can be asked by a web page you happen to visit, and by other users of the computer. So:

- It listens on `127.0.0.1` only. There is no option for another address.
- It answers only requests whose `Host` is its own address and port, which defeats a web site that points its own name at your computer.
- It refuses a call from a browser that does not come from its own page, by `Origin` and `Sec-Fetch-Site`. A page on another port of your computer is refused too.
- Every call but for the page's own files needs a key, 256 random bits made at each start. The page's files can be read by anybody on the computer and hold nothing.

The browser gets the key in the fragment of the address, the part after `#`, which a browser sends to no server. The page takes it out of the address bar and keeps it for the tab. The browser is opened through a file that only you can read, so that the key is in no list of processes; the file is removed when the app stops. A terminal is shown the address with the key, so that you can open it by hand. Where the output goes anywhere else, which may be a log, the app names the file instead. Your browser's history can keep the first address with its key, which is of no use once the app has stopped.

A browser that is kept in a sandbox may not be able to read the file. Open the printed address then.

## What the page is held to

Every answer carries a content security policy that lets the page load only the app's own files, run no inline script or style and no `eval`, and ask nothing of another host. It requires [Trusted Types](https://developer.mozilla.org/en-US/docs/Web/API/Trusted_Types_API), so that the browser itself refuses a string where markup is expected; the one policy named is the one of [lit-html](https://lit.dev/docs/libraries/standalone-templates/), which writes every value as text. No answer is cached, and none has a header that would let another origin read it.

## Documents are opened apart

The server never decodes a document. That is done in processes of their own, which cap themselves as the [document check](api.md#document-checks) and the worker's [parse process](worker.md#the-parse-process) do, serve one document each, have a time limit for each request and a bound on each answer, and are ended and replaced when they pass one, crash, send what is not an answer or are refused memory. A document can fail, but cannot stop the app. macOS refuses the cap on address space, so on a Mac the time limits are what holds. No document is opened yet.

## Changing it

The files in `clients/app/src/slm_ocr_app/web/` are the files the browser runs: plain JavaScript modules and CSS, with no build step. Their types are written as JSDoc.

- `just check-app` checks types (TypeScript), format and lint (Biome) and runs Node's tests. It needs [Node.js](https://nodejs.org/) 22 or later.
- `just app-browsers` downloads the browsers for the tests, and `just test-app` runs all of the app's tests, in Chromium, WebKit and Firefox. `SLM_OCR_APP_BROWSERS` names fewer. Screenshots of each state, in both themes and at three widths, and the browser's traces are written to `clients/app/test-results/`.
- `vendor/` and `fonts/` hold files of the packages that [`NOTICE`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/NOTICE) names, byte for byte. To take a new version, change it in `package.json`, run `npm install --ignore-scripts` in `clients/app/`, copy the files again and update `NOTICE`; a test fails until they agree.

The design and its words are in [`DESIGN.md`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/clients/app/DESIGN.md), and `just app-design` still opens the clickable design on sample data.

## What it will not do

Out of milestone 14: uploads by strangers, accounts, several people on one document; submitting to a target's job API; office formats; adding a region that was missed, or changing a box, a type or the reading order; a box for each cell of a table; an interface in other languages than English, though documents may be in any; an installer or a desktop application; testing on Windows.
