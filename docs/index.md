# Avikala

A self-hosted service that turns PDFs and images into Markdown and structured **elements**, using small open-weight models. It re-implements a public course repository, the **reference**, from scratch. It publishes only figures it has measured, with the hardware, versions and command that produced them.

The [repository](https://github.com/dahara-ai-labs/avikala) holds the code, the [status of each milestone](https://github.com/dahara-ai-labs/avikala/blob/main/README.md#09--status), the [plans](https://github.com/dahara-ai-labs/avikala/tree/main/plans) and the [glossary](https://github.com/dahara-ai-labs/avikala/blob/main/GLOSSARY.md), which defines the terms in **bold**.

## Where to start

| To | Read |
|---|---|
| Parse a document from the command line | [The pipeline and `avikala parse`](pipeline.md) |
| Put the tables into a spreadsheet, or take the document as HTML or Word | [Export](export.md) |
| Take out dates and numbers with a check digit (a date can be somebody's birth date where nothing near says so) | [Details of a document](details.md) |
| Say what kind of document a result is of, to sort documents | [The kind of a document](pipeline.md#the-kind-of-a-document) |
| Follow the Kubernetes target | [The Kubernetes target](kubernetes.md), [the API](api.md), [the worker](worker.md) and [the job store](job-store.md) |
| Run engines on Modal | [Running on Modal](modal.md) |
| Let an agent parse a local file | [The MCP tool](mcp.md) |
| Use your documents in a LangChain application | [The LangChain loader](langchain.md) |
| Develop without a GPU | [The engine simulator](simulator.md) and [the contract suite](contract.md) |
| Read the benchmarks | [Benchmarks](benchmarks.md) |
| See what a reader gets wrong without saying so | [The failure set](failure-set.md) |
| Compare a rule with a small decision model | [Testing typed decisions](decisions.md) |
| See why it is built this way | [Deviations from the reference](deviations.md) and the decision records |
