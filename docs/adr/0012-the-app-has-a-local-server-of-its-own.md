# The app has a local server of its own

A person reads a **document** through the app, `slm-ocr app`: a web page served by a small local server of its own, which runs the **pipeline** as a library. The server gives the browser an interface made for the app, and the **contract** does not change. This is choice C301 of the [milestone 14 breakdown](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/plans/milestone-14-app.md), agreed by the owner on 2026-12-27.

## Why not the job API

Through a **target**'s job API a job is queued, then running, then all there at once, so **pages** could not appear as they are read. The API also has no page pictures, and a browser would have to hold the target's credential.

## What was rejected

- **The browser calling a target directly**, for the reasons above, and because each target's perimeter would have to admit calls from a web page.
- **Widening the contract first**, which changes the Rust API, the worker, the job store and the Modal target before anybody has used the app.

## Consequences

- There is an interface besides the contract: internal, versioned with the package `slm-ocr-app`, and free to change with it. Its shapes are Pydantic models in that package.
- The browser code knows only that interface. Behind it are sources: the library, which reads here with any **engine**; a result of any target, opened from a file; and recordings, for samples, tests and the demo. A source that submits to a target's job API can be added without touching the browser code.
- A server that listens on a developer's computer can be asked by web pages too, so it guards every request (C313) and holds the browser to a strict policy (C312). [docs/app.md](../app.md) says how.
- The app reads documents on the computer it runs on, so it opens them only in processes of their own, with caps and time limits (C305).
- A target's job API as a source would need progress by page, `pages_total` and `pages_done` on a job, which the contract does not have.
