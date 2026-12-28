# Publishing to PyPI

Three packages are published, from one release tag and at one version:

| Package | Folder | What it is |
| --- | --- | --- |
| `avikala` | [`core/`](https://github.com/daharalabs/avikala/tree/main/core/) | The [pipeline](pipeline.md) and its command. Its extra `app` brings the app. |
| `avikala-app` | [`clients/app/`](https://github.com/daharalabs/avikala/tree/main/clients/app/) | The [app](app.md), with the typefaces and the script it ships and their licences. |
| `avikala-mcp` | [`clients/mcp/`](https://github.com/daharalabs/avikala/tree/main/clients/mcp/) | The [MCP tool](mcp.md), which does not depend on the pipeline. |

Every other member of the workspace keeps the classifier `Private :: Do Not Upload`, which PyPI refuses.

Publishing cannot be undone: PyPI never takes a file name again, even after it is deleted. A bad release is [yanked](https://docs.pypi.org/project-management/yanking/) and the next version is published. **Once any file of a version is on PyPI, its tag never moves**: whatever needs a change goes out as the next version. The workflow refuses to go on if PyPI holds a file under the version that differs from the one it has just built.

## What a package holds

[`scripts/packages.py`](https://github.com/daharalabs/avikala/blob/main/scripts/packages.py) builds a wheel and an sdist of each and accounts for every file in them: each is a source that Git tracks, byte for byte, a licence file or a file that the build writes. A file that is not Python source is also named one by one in `DATA` there, so a new one is added by hand. The app's sample documents alone are taken by their folder, and by the kinds of file a sample holds. `LICENSE` and `NOTICE` are copied into each package's folder, as a build takes no file from outside it; `just licences` renews the copies after a change to either.

`just packages` builds, checks, and installs the wheels into environments of their own, where it runs the command on a small document with a stand-in engine, starts the app without a browser and starts the MCP tool. CI does the same, in the job `packages`, on a pull request that changes the packaging.

The packages claim Python 3.12, the version that is tested. uv ignores the upper bound of that claim, so the install lines ask for it with `--python 3.12`.

## Set up once

These are the repository owner's steps, before the first release.

1. **A PyPI account.** [Register](https://pypi.org/account/register/), confirm the e-mail address, and turn on two-factor sign-in, which PyPI requires. Keep the recovery codes.
2. **A pending publisher for each package.** On [Publishing](https://pypi.org/manage/account/publishing/) in the account's settings, under *Add a new pending publisher*, choose *GitHub*, fill in the row and press *Add*. Do this three times.

    | PyPI Project Name | Owner | Repository name | Workflow name | Environment name |
    | --- | --- | --- | --- | --- |
    | `avikala` | `daharalabs` | `avikala` | `publish.yml` | `pypi-avikala` |
    | `avikala-app` | `daharalabs` | `avikala` | `publish.yml` | `pypi-avikala-app` |
    | `avikala-mcp` | `daharalabs` | `avikala` | `publish.yml` | `pypi-avikala-mcp` |

    **A pending publisher does not reserve the name.** Until the first upload, anybody can register it, and the pending publisher is then void. PyPI takes one pending publisher for each repository, workflow and environment, which is why there are three environments, and at most three at a time for an account.

3. **Three GitHub environments**, in the repository's *Settings* → *Environments* → *New environment*, named `pypi-avikala`, `pypi-avikala-app` and `pypi-avikala-mcp`. In each:
    - tick *Required reviewers* and add yourself; leave *Prevent self-review* unticked, or you cannot approve a run that you started;
    - untick *Allow administrators to bypass configured protection rules*;
    - under *Deployment branches and tags*, choose *Selected branches and tags*, then *Add deployment branch or tag rule*, with *Ref type* **Tag** and the pattern `v*`.

Make them before the first run: GitHub creates an environment that a run names and that is not there, with no rules. The workflow's `build` job stops unless each of the three has a required reviewer and takes the tags `v*` and nothing else. The environments are what holds the upload back: the reviewer and the tag rule are enforced by GitHub, whatever a workflow file on some branch says.

4. **A tag ruleset**, in *Settings* → *Rules* → *Rulesets* → *New ruleset* → *New tag ruleset*: target the tags `v*`, restrict creations, updates and deletions, and let only yourself bypass it. A tag can be put on any commit, and the run takes the workflow and its checks from that commit; the ruleset limits who can do that.

## Publish a release

1. [Release as usual](https://github.com/daharalabs/avikala/blob/main/CONTRIBUTING.md#releases): the pull request that sets the version in every versioned file, the pins between `avikala` and `avikala-app` and both lock files; then the annotated tag, pushed.
2. Before the first publication, see that `https://pypi.org/project/avikala/`, `.../avikala-app/` and `.../avikala-mcp/` still say *not found*.
3. In *Actions* → *Publish to PyPI* → *Run workflow*, set *Use workflow from* to the **tag**, and run it. Or: `gh workflow run publish.yml --ref vX.Y.Z`.
4. Wait for `build` and both `check` jobs. The three `publish` jobs then wait for approval, which cannot be taken back. Before approving, see that the run is of the tag you made and of the commit you tagged, that both `check` jobs are green and, for a first release, what the files of the run's `packages` artifact hold. Then choose *Review deployments*, tick all three environments and *Approve and deploy*. Approve all three or none.
5. `avikala` uploads first; the other two wait until it is on PyPI. Then look at the three project pages, and in a clean place install `avikala[app]==X.Y.Z` as a uv tool with `--python 3.12`, and run `avikala --help`.

The workflow runs as it is in the tagged commit, so only a tag made after the workflow was merged can be published.

**If one upload fails** for a passing reason, choose *Re-run failed jobs* and approve again, at once: the packages that did upload may name one that is not there yet. That uses the files of this run, which GitHub keeps for 30 days. After that, run the workflow again from the same tag: it builds the same files, and PyPI accepts one it already holds as done. **If the failure needs a change** to the code or to the workflow, do not move the tag: yank what was uploaded and publish the next version.

The upload uses [Trusted Publishing](https://docs.pypi.org/trusted-publishers/): GitHub tells PyPI which repository, workflow and environment is asking, and PyPI answers with a token that lasts minutes. No token is stored anywhere. Each file is published with an [attestation](https://docs.pypi.org/attestations/) of where it was built.
