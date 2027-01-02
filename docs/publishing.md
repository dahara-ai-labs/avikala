# Publishing to PyPI

Four packages are published, from one release tag and at one version:

| Package | Folder | What it is |
| --- | --- | --- |
| `avikala` | [`core/`](https://github.com/dahara-ai-labs/avikala/tree/main/core/) | The [pipeline](pipeline.md) and its command. Its extra `app` brings the app, and `excel` what writes an Excel file. |
| `avikala-app` | [`clients/app/`](https://github.com/dahara-ai-labs/avikala/tree/main/clients/app/) | The [app](app.md), with the typefaces and the script it ships and their licences. |
| `avikala-mcp` | [`clients/mcp/`](https://github.com/dahara-ai-labs/avikala/tree/main/clients/mcp/) | The [MCP tool](mcp.md). Its extra `local` brings the pipeline, to read on this computer. |
| `langchain-avikala` | [`clients/langchain/`](https://github.com/dahara-ai-labs/avikala/tree/main/clients/langchain/) | The [LangChain loader](langchain.md). It brings the pipeline. |

Every other member of the workspace keeps the classifier `Private :: Do Not Upload`, which PyPI refuses.

Publishing cannot be undone: PyPI never takes a file name again, even after it is deleted. A bad release is [yanked](https://docs.pypi.org/project-management/yanking/) and the next version is published. **Once any file of a version is on PyPI, its tag never moves**: whatever needs a change goes out as the next version. The workflow refuses to go on if PyPI holds a file under the version that differs from the one it has just built.

## What a package holds

[`scripts/packages.py`](https://github.com/dahara-ai-labs/avikala/blob/main/scripts/packages.py) builds a wheel and an sdist of each and accounts for every file in them: each is a source that Git tracks, byte for byte, a licence file or a file that the build writes. A file that is not Python source is also named one by one in `DATA` there, so a new one is added by hand. The app's sample documents alone are taken by their folder, and by the kinds of file a sample holds. `LICENSE` and `NOTICE` are copied into each package's folder, as a build takes no file from outside it; `just licences` renews the copies after a change to either.

`just packages` builds, checks, and installs the wheels into environments of their own, where it runs the command on a small document with a stand-in engine, starts the app without a browser, starts the MCP tool and loads a document with the LangChain loader in each mode, through the in-memory implementation of the [contract](contract.md), which it runs from the workspace. CI does the same, in the job `packages`, on a pull request that changes the packaging.

The packages claim Python 3.12, the version that is tested. uv ignores the upper bound of that claim, so the install lines ask for it with `--python 3.12`.

## Upload by hand

Version 0.8.0 is tagged and released on GitHub alone: nothing of it was published to PyPI. Version 0.9.0 is uploaded by hand, by the repository's owner, with an [API token](https://pypi.org/help/#apitoken). The workflow [below](#upload-with-the-workflow) is not set up yet.

From a clean checkout of the release's tag, with [uv](https://docs.astral.sh/uv/):

```sh
uv run --locked python scripts/packages.py build dist
uv run --locked python scripts/packages.py install dist
uv run --locked python scripts/packages.py unpublished dist
uv publish dist/*.whl dist/*.tar.gz
```

`uv publish` asks for a user name, which is `__token__`, and for the token, which it does not show. Type or paste the token there and nowhere else: not on a command line, which others on the computer can read, and not into a file. Remove the token at PyPI once the files are up.

If the upload stops part way, run the last command again with the same files: PyPI accepts one that it holds already as done. Do not build again between the two, and keep `dist/` until all eight files are up. A file uploaded by hand has no [attestation](https://docs.pypi.org/attestations/).

## Upload with the workflow

[`publish.yml`](https://github.com/dahara-ai-labs/avikala/blob/main/.github/workflows/publish.yml) uploads with [Trusted Publishing](https://docs.pypi.org/trusted-publishers/): GitHub tells PyPI which repository, workflow and environment is asking, and PyPI answers with a token that lasts minutes. No token is stored anywhere. Each file is published with an attestation of where it was built. Only a person starts it, and until what follows is set up, its `build` job stops.

### Set up once

These are the repository owner's steps.

1. **A publisher on each of the four projects.** On PyPI, open the project, then *Manage* → *Publishing* → *Add a new publisher*, choose *GitHub* and fill in the row. Do this for all four.

    | PyPI project | Owner | Repository name | Workflow name | Environment name |
    | --- | --- | --- | --- | --- |
    | `avikala` | `dahara-ai-labs` | `avikala` | `publish.yml` | `pypi-avikala` |
    | `avikala-app` | `dahara-ai-labs` | `avikala` | `publish.yml` | `pypi-avikala-app` |
    | `avikala-mcp` | `dahara-ai-labs` | `avikala` | `publish.yml` | `pypi-avikala-mcp` |
    | `langchain-avikala` | `dahara-ai-labs` | `avikala` | `publish.yml` | `pypi-langchain-avikala` |

2. **Four GitHub environments**, in the repository's *Settings* → *Environments* → *New environment*, named `pypi-avikala`, `pypi-avikala-app`, `pypi-avikala-mcp` and `pypi-langchain-avikala`. In each:
    - tick *Required reviewers* and add yourself; leave *Prevent self-review* unticked, or you cannot approve a run that you started;
    - untick *Allow administrators to bypass configured protection rules*;
    - under *Deployment branches and tags*, choose *Selected branches and tags*, then *Add deployment branch or tag rule*, with *Ref type* **Tag** and the pattern `v*`.

    Make them before the first run: GitHub creates an environment that a run names and that is not there, with no rules. The workflow's `build` job stops unless each of the four has a required reviewer and takes the tags `v*` and nothing else. The environments are what holds the upload back: the reviewer and the tag rule are enforced by GitHub, whatever a workflow file on some branch says.

3. **A tag ruleset**, in *Settings* → *Rules* → *Rulesets* → *New ruleset* → *New tag ruleset*: target the tags `v*`, restrict creations, updates and deletions, and let only yourself bypass it. A tag can be put on any commit, and the run takes the workflow and its checks from that commit; the ruleset limits who can do that.

### Publish a release

1. [Release as usual](https://github.com/dahara-ai-labs/avikala/blob/main/CONTRIBUTING.md#releases): the pull request that sets the version in every versioned file, the pins between the four packages and both lock files; then the annotated tag, pushed.
2. In *Actions* → *Publish to PyPI* → *Run workflow*, set *Use workflow from* to the **tag**, and run it. Or: `gh workflow run publish.yml --ref vX.Y.Z`.
3. Wait for `build` and both `check` jobs. The four `publish` jobs then wait for approval, which cannot be taken back. Before approving, see that the run is of the tag you made and of the commit you tagged, that both `check` jobs are green and, for a first release, what the files of the run's `packages` artifact hold. Then choose *Review deployments*, tick all four environments and *Approve and deploy*. Approve all four or none.
4. `avikala` uploads first; the other three wait until it is on PyPI. Then look at the four project pages, and in a clean place install `avikala[app]==X.Y.Z` as a uv tool with `--python 3.12`, and run `avikala --help`. Then, in a new environment of Python 3.12 (`uv venv --python 3.12`), `uv pip install langchain-avikala==X.Y.Z` and run `python -c "from langchain_avikala import AvikalaLoader"` there.

The workflow runs as it is in the tagged commit, so only a tag made after the workflow was merged can be published.

**If one upload fails** for a passing reason, choose *Re-run failed jobs* and approve again, at once: the packages that did upload may name one that is not there yet. That uses the files of this run, which GitHub keeps for 30 days. After that, run the workflow again from the same tag: it builds the same files, and PyPI accepts one it already holds as done. **If the failure needs a change** to the code or to the workflow, do not move the tag: yank what was uploaded and publish the next version.
