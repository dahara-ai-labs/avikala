# The product is named Avikala

The product, its repository and everything in it are named **Avikala**: अविकल, Sanskrit for whole, with nothing missing. That is the aim, not a claim: what could not be read is named. Code, commands and packages say `avikala`; prose says Avikala. Agreed by the owner on 2026-12-28.

Before that the name was `slm-ocr`, and the repository's `slm-ocr-pipeline`. Earlier records, ADRs 0001 to 0013 and the plans of the milestones closed by then, mean this product by those names and keep their words.

## Why now, and all at once

No release is on a package index but a pre-release, no result of a benchmark is committed and no image is published, so almost nothing outside the repository depends on the old name. Each of these gets harder to change once it exists.

## No second name

There are no aliases for commands, imports, variables or wire names: two names would have to be documented and tested for as long as both work. Three things are done for who used the old one:

- **Downloads are kept.** A folder of `~/.cache/avikala` that is not there is taken from the old cache where it is there, folder by folder, until 1.0. Nothing is copied or moved.
- **An old setting is not ignored without a word.** The command, the MCP tool, the API and the worker name, as they start, each variable that is set under the old name, and what it is now called. They do not read it.
- **GitHub redirects** the repository's old address. No repository is to be made under the old name again, which would end that.

## What keeps the old name

Measured records and the commands that made them; the seed of the failure set, as another text draws other pages; and what was already published.

## Consequences

- A Kubernetes cluster gets a new namespace beside the old one. A Modal workspace's Volumes are renamed and its Secret made again by hand, and the budget guard's ledger is moved by hand.
- `scripts/tests/test_name.py` fails on the old name anywhere else, with the number of places it allows in each file.
