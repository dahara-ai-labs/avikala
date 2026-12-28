# Publishing to PyPI

Three packages are published, from one release tag and at one version:

| Package | Folder | What it is |
| --- | --- | --- |
| `slm-ocr` | [`core/`](https://github.com/daharalabs/slm-ocr-pipeline/tree/main/core/) | The [pipeline](pipeline.md) and its command. Its extra `app` brings the app. |
| `slm-ocr-app` | [`clients/app/`](https://github.com/daharalabs/slm-ocr-pipeline/tree/main/clients/app/) | The [app](app.md), with the typefaces and the script it ships and their licences. |
| `slm-ocr-mcp` | [`clients/mcp/`](https://github.com/daharalabs/slm-ocr-pipeline/tree/main/clients/mcp/) | The [MCP tool](mcp.md), which does not depend on the pipeline. |

Every other member of the workspace keeps the classifier `Private :: Do Not Upload`, which PyPI refuses.

Publishing cannot be undone: PyPI never takes a file name again, even after it is deleted. A bad release is [yanked](https://docs.pypi.org/project-management/yanking/) and the next version is published.

## What a package holds

[`scripts/packages.py`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/scripts/packages.py) builds a wheel and an sdist of each and accounts for every file in them: each is a source that Git tracks, byte for byte, a licence file or a file that the build writes. A file that is not Python source is also named one by one in `DATA` there, so a new one is added by hand. `LICENSE` and `NOTICE` are copied into each package's folder, as a build takes no file from outside it; `just licences` renews the copies after a change to either.

`just packages` builds, checks, and installs the wheels into environments of their own, where it runs the command on a small document with a stand-in engine, starts the app without a browser and starts the MCP tool. CI does the same, in the job `packages`, on a pull request that changes the packaging.

The packages claim Python 3.12, the version that is tested. uv ignores the upper bound of that claim, so the install lines ask for it with `--python 3.12`.

## Set up once

These are the repository owner's steps, before the first release.

1. **A PyPI account.** [Register](https://pypi.org/account/register/), confirm the e-mail address, and turn on two-factor sign-in, which PyPI requires. Keep the recovery codes.
2. **A pending publisher for each package.** On [Publishing](https://pypi.org/manage/account/publishing/) in the account's settings, under *Add a new pending publisher*, choose *GitHub*, fill in the row and press *Add*. Do this three times.

    | PyPI Project Name | Owner | Repository name | Workflow name | Environment name |
    | --- | --- | --- | --- | --- |
    | `slm-ocr` | `daharalabs` | `slm-ocr-pipeline` | `publish.yml` | `pypi-slm-ocr` |
    | `slm-ocr-app` | `daharalabs` | `slm-ocr-pipeline` | `publish.yml` | `pypi-slm-ocr-app` |
    | `slm-ocr-mcp` | `daharalabs` | `slm-ocr-pipeline` | `publish.yml` | `pypi-slm-ocr-mcp` |

    **A pending publisher does not reserve the name.** Until the first upload, anybody can register it, and the pending publisher is then void. PyPI takes one pending publisher for each repository, workflow and environment, which is why there are three environments, and at most three at a time for an account.

3. **Three GitHub environments**, in the repository's *Settings* → *Environments* → *New environment*, named `pypi-slm-ocr`, `pypi-slm-ocr-app` and `pypi-slm-ocr-mcp`. In each:
    - tick *Required reviewers* and add yourself; leave *Prevent self-review* unticked, or you cannot approve a run that you started;
    - untick *Allow administrators to bypass configured protection rules*;
    - under *Deployment branches and tags*, choose *Selected branches and tags*, then *Add deployment branch or tag rule*, with *Ref type* **Tag** and the pattern `v*`.

Make them before the first run: GitHub creates an environment that a run names and that is not there, with no rules. The workflow's `build` job stops if one of the three has no required reviewer. The environments are what holds the upload back: the reviewer and the tag rule are enforced by GitHub, whatever a workflow file on some branch says.

## Publish a release

1. [Release as usual](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/CONTRIBUTING.md#releases): the pull request that sets the version in every versioned file, the pins between `slm-ocr` and `slm-ocr-app` and both lock files; then the annotated tag, pushed.
2. Before the first publication, see that `https://pypi.org/project/slm-ocr/`, `.../slm-ocr-app/` and `.../slm-ocr-mcp/` still say *not found*.
3. In *Actions* → *Publish to PyPI* → *Run workflow*, set *Use workflow from* to the **tag**, and run it. Or: `gh workflow run publish.yml --ref vX.Y.Z`.
4. Wait for `build` and both `check` jobs. The three `publish` jobs then wait for approval. Choose *Review deployments*, tick all three environments and *Approve and deploy*. Approve all three or none.
5. `slm-ocr` uploads first; the other two wait until it is on PyPI. Then look at the three project pages, and in a clean place install `slm-ocr[app]==X.Y.Z` as a uv tool with `--python 3.12`, and run `slm-ocr --help`.

The workflow runs as it is in the tagged commit, so only a tag made after the workflow was merged can be published.

**If one upload fails**, *Re-run failed jobs* and approve again, at once: the packages that did upload may name one that is not there yet. If somebody has taken a name in the meantime, yank what was uploaded.

The upload uses [Trusted Publishing](https://docs.pypi.org/trusted-publishers/): GitHub tells PyPI which repository, workflow and environment is asking, and PyPI answers with a token that lasts minutes. No token is stored anywhere. Each file is published with an [attestation](https://docs.pypi.org/attestations/) of where it was built.
