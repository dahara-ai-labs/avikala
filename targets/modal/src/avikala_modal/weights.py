"""The weights of each **recogniser** on the Volume ``avikala-weights`` (C57):
which files a revision has, and the marker that says a copy of them was checked.

``download`` writes every file of a manifest under
``/<repository>/<revision>/``, checking each, and the marker last. An **engine**
checks only the marker before it starts: hashing every file would cost GPU time
at each cold start.

The standard library only: it is imported inside an engine's container, on the
image's own Python (C58).
"""

import glob
import hashlib
import json
import re
import ssl
import time
import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from http.client import HTTPException, HTTPMessage
from pathlib import Path, PurePosixPath
from typing import IO
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

VOLUME_NAME = "avikala-weights"
MARKER = ".manifest-sha256"
"""The name of the marker in a revision's directory."""

HUB = "https://huggingface.co"
"""Where the files are downloaded from."""

# A commit, and not a branch or a tag, which can move.
_COMMIT = re.compile(r"[0-9a-f]{40}")
_CHUNK_BYTES = 8 * 1024 * 1024
# How long one read may wait for the server.
_TIMEOUT_SECONDS = 60.0


class WeightsError(Exception):
    """A copy of the weights that must not be served. The message says why."""


@dataclass(frozen=True)
class WeightFile:
    name: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Manifest:
    """The files of one recogniser at one commit of its repository on the
    Hugging Face Hub, those an engine reads."""

    repository: str
    revision: str
    files: tuple[WeightFile, ...]
    """Sorted by name."""

    @property
    def directory(self) -> PurePosixPath:
        """Where the files are, from the root of the Volume."""
        return PurePosixPath(self.repository, self.revision)

    @property
    def marker(self) -> str:
        """The content of the marker of a checked copy: the SHA-256 of this
        manifest as canonical JSON, and a newline."""
        content = {
            "repository": self.repository,
            "revision": self.revision,
            "files": [[file.name, file.size, file.sha256] for file in self.files],
        }
        canonical = json.dumps(content, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest() + "\n"


def check_marker(directory: Path, manifest: Manifest) -> None:
    """Refuse the copy in ``directory`` unless its marker is ``manifest``'s."""
    path = directory / MARKER
    try:
        found = path.read_bytes()
    except FileNotFoundError:
        raise WeightsError(
            f"there is no marker in {directory}: the weights of "
            f"{manifest.repository} at {manifest.revision} were not downloaded and "
            "checked (just modal-weights)"
        ) from None
    if found != manifest.marker.encode():
        raise WeightsError(
            f"the marker in {directory} names another manifest than that of "
            f"{manifest.repository} at {manifest.revision}"
        )


# Sizes, and the SHA-256 of the large files, are the Hugging Face API's at the
# revision (2026-12-26, and 2026-12-27 for PaddleOCR-VL-1.8); the SHA-256 of
# each other file was computed from the file at that revision, whose Git blob ID
# matched the API's. The repository's card, .gitattributes, its licence file and
# evaluation results are left out.
GLM_OCR = Manifest(
    repository="zai-org/GLM-OCR",
    revision="2e85a62840ccac27daa451df36c736c4636b8628",
    files=(
        WeightFile(
            "chat_template.jinja",
            4_606,
            "062e7ee4cc8defa88a5938b5d456dc60366ffd80647f918946ee747bf09ddc7c",
        ),
        WeightFile(
            "config.json",
            1_737,
            "ad537817b2becde827cbb23569a1dd83a352ee64cc34ce751a4ef000ecce4b5f",
        ),
        WeightFile(
            "generation_config.json",
            165,
            "4e2a3412f65b2a21d315d928986c55723d3e60dfb92c3982a5b9fd56835b0aa5",
        ),
        WeightFile(
            "model.safetensors",
            2_650_579_464,
            "a16eb0de98d199293371c560f95f83130d2a2c9612449df16839f08ff9498815",
        ),
        WeightFile(
            "preprocessor_config.json",
            367,
            "02cc50c36240882ae35e8cd4077a25a379664108185d728d261cb785aefeccff",
        ),
        WeightFile(
            "processor_config.json",
            1_334,
            "a56fbd559186fefd6c22a3acc6a393a18a9fe52c264692a122a143d24042112b",
        ),
        WeightFile(
            "tokenizer.json",
            6_838_609,
            "aa0fd058c73a5718bb191f6672dc16d122ee0147b20c123d1726514298f9968a",
        ),
        WeightFile(
            "tokenizer_config.json",
            1_138,
            "95abd49942be9cdc6e2653528aed7b4c1cb9e180828421d3488ab38da3057016",
        ),
    ),
)

QWEN3_5_4B = Manifest(
    repository="Qwen/Qwen3.5-4B",
    revision="851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a",
    files=(
        WeightFile(
            "chat_template.jinja",
            7_756,
            "a4aee8afcf2e0711942cf848899be66016f8d14a889ff9ede07bca099c28f715",
        ),
        WeightFile(
            "config.json",
            3_161,
            "ddc63e1c717afa86c865bb5e01313d89d72bb53b97ad4a8a03ba8510c0621670",
        ),
        WeightFile(
            "merges.txt",
            3_353_259,
            "a9d356d7bdf1ef4949e3e748e95b8e10ad9d4e2e838eddc38a0a7b6b94d1db8d",
        ),
        WeightFile(
            "model.safetensors-00001-of-00002.safetensors",
            5_329_398_688,
            "26a93f066e1916adb13453dae5a0c707c0fbc71299ed98779571a907b8e74c61",
        ),
        WeightFile(
            "model.safetensors-00002-of-00002.safetensors",
            3_990_429_408,
            "cb544bd9bfae93dc59b0f22b292f5933573854a7f9b97835c67060d7d910e188",
        ),
        WeightFile(
            "model.safetensors.index.json",
            76_196,
            "cf3f798ee02ba45f9622aa8892a47369ab667d0afbf154ee7c2212de42e6302d",
        ),
        WeightFile(
            "preprocessor_config.json",
            390,
            "27225450ac9c6529872ee1924fcb0962ff5634834f817040f444118116f4e516",
        ),
        WeightFile(
            "tokenizer.json",
            12_807_982,
            "5f9e4d4901a92b997e463c1f46055088b6cca5ca61a6522d1b9f64c4bb81cb42",
        ),
        WeightFile(
            "tokenizer_config.json",
            16_710,
            "316230d6a809701f4db5ea8f8fc862bc3a6f3229c937c174e674ff3ca0a64ac8",
        ),
        WeightFile(
            "video_preprocessor_config.json",
            385,
            "7768af27c1fafa9cc9011c1dc20067e03f8915e03b63504550e11d5066986d13",
        ),
        WeightFile(
            "vocab.json",
            6_722_759,
            "ce99b4cb2983d118806ce0a8b777a35b093e2000a503ebde25853284c9dfa003",
        ),
    ),
)

# Its Python files (the remote code, which nothing here runs), card,
# .gitattributes, evaluation results, training arguments (args.json) and
# Paddle's inference.yml are left out.
PADDLEOCR_VL_1_8 = Manifest(
    repository="PaddlePaddle/PaddleOCR-VL-1.8",
    revision="7ce6ff8e4aac449e61f6086641912161b09216ae",
    files=(
        WeightFile(
            "added_tokens.json",
            25_435,
            "d6c4f5455c5a5f4fe27fc12fcb48e1823829ace3cf43c64fd9f08199e0c91a73",
        ),
        WeightFile(
            "chat_template.jinja",
            1_474,
            "2f27812dab7f333e471884e0c803d807f11953d5453140dfb1aaba234f872bc8",
        ),
        WeightFile(
            "config.json",
            2_155,
            "7dc0128ff592e66934f0894d894fef61a960a9446995801ff98c895b77c0c7f3",
        ),
        WeightFile(
            "generation_config.json",
            133,
            "f688e88f7f102d267e2d4b774b521f019f92ad279ad4b9cfbf7d1fd9f6abd28c",
        ),
        WeightFile(
            "model.safetensors",
            1_917_255_968,
            "f81de9c1db9fa5efcc0e7b330ae139303293706c071bbaeea2b0e8cd21c66b61",
        ),
        WeightFile(
            "preprocessor_config.json",
            641,
            "111872ab1e8bb7fd040ac5087bfced7ab8f011f02139b088cba294964c3b1d0e",
        ),
        WeightFile(
            "processor_config.json",
            137,
            "1568858960a9760c54431dae693a6152e601ff55cdf6d2eab97a4a99958faea0",
        ),
        WeightFile(
            "special_tokens_map.json",
            1_152,
            "215bf3a1b155fafe3497f8790bedf280af92d29c2f0286c2f87a5c78baff8f7c",
        ),
        WeightFile(
            "tokenizer.json",
            11_189_060,
            "c8a215a59183d0d0781adc33bacd3ce6162716f7fd568fb30234a74d69803a7d",
        ),
        WeightFile(
            "tokenizer.model",
            1_614_363,
            "34ef7db83df785924fb83d7b887b6e822a031c56e15cff40aaf9b982988180df",
        ),
        WeightFile(
            "tokenizer_config.json",
            186_948,
            "60a639c9e6933f4b4f14fa53a57bc15eb3d14ea6909637577582c27975d37c23",
        ),
    ),
)


MANIFESTS = (GLM_OCR, QWEN3_5_4B, PADDLEOCR_VL_1_8)
"""The weights of every recogniser an engine serves, which the download takes in
turn: adding one is its ``Manifest`` and its place here."""


def file_url(manifest: Manifest, name: str, hub: str = HUB) -> str:
    """Where the file ``name`` is downloaded from: at the manifest's commit, over
    TLS."""
    if not _COMMIT.fullmatch(manifest.revision):
        raise WeightsError(
            f"the revision {manifest.revision!r} of {manifest.repository} is not a "
            "commit, so what it names can change"
        )
    url = (
        f"{hub}/{manifest.repository}/resolve/{manifest.revision}/"
        f"{urlparse.quote(name)}"
    )
    if not url.startswith("https://"):
        raise WeightsError(f"{url} is not https, so it cannot be verified")
    return url


def download(
    manifest: Manifest,
    root: Path,
    *,
    say: Callable[[str], None],
    commit: Callable[[], None] = lambda: None,
    hub: str = HUB,
    context: ssl.SSLContext | None = None,
) -> None:
    """Make the copy of ``manifest`` under ``root`` right, and write its marker.

    A file already there is hashed again, never trusted: it is kept if its size
    and SHA-256 are the manifest's, and replaced if not. A download is written
    under a temporary name and renamed once it has been checked. The marker is
    removed before anything is changed, and written last. ``commit`` is called
    after each change, so that what was checked stays if a later file fails.

    Raises ``WeightsError``, naming the file, for one that cannot be had as the
    manifest says. TLS certificates are verified, against the system's
    authorities unless ``context`` is given.
    """
    started = time.monotonic()
    # Every address first, so that a manifest that is refused changes nothing.
    urls = [file_url(manifest, file.name, hub) for file in manifest.files]
    say(f"{manifest.repository} at {manifest.revision}")
    opener = urlrequest.build_opener(
        urlrequest.HTTPSHandler(context=context or ssl.create_default_context()),
        _TlsRedirects(),
    )
    directory = root / manifest.directory
    marker = directory / MARKER
    fetched = 0
    # What is being done, for the message of an error of the file system.
    doing = "make the directory"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        for file, url in zip(manifest.files, urls, strict=True):
            name = file.name
            path = directory / name
            doing = f"make the directory of {name}"
            path.parent.mkdir(parents=True, exist_ok=True)
            doing = f"read {name}"
            if _matches(path, file):
                outcome = "already there and checked, kept"
            else:
                # The marker first, so that it never vouches for a copy that is
                # being changed. Then a wrong file, which does not stay under
                # the name whatever comes of the download, and what a download
                # that was stopped left.
                doing = f"remove the old copy of {name}"
                left = path.parent.glob(f"{glob.escape(path.name)}.*.partial")
                stale = [marker, path, *left]
                if _remove(stale):
                    commit()
                doing = f"write {name}"
                _fetch(opener, url, manifest, file, path)
                commit()
                fetched += 1
                outcome = "downloaded"
            say(
                f"{manifest.repository} {name}: {file.size} bytes, sha256 "
                f"{file.sha256}, {outcome}"
            )
        content = manifest.marker.encode()
        doing = "read the marker"
        if marker.is_file() and marker.read_bytes() == content:
            outcome = "already right"
        else:
            doing = "write the marker"
            with _renamed(marker) as partial, partial.open("xb") as stream:
                stream.write(content)
            commit()
            outcome = "written"
    except OSError as error:
        raise WeightsError(
            f"cannot {doing} of {manifest.repository}: {error.strerror or error}"
        ) from error
    say(f"{manifest.repository}: marker {manifest.marker.strip()}, {outcome}")
    total = sum(file.size for file in manifest.files)
    say(
        f"{manifest.repository}: {len(manifest.files)} files, {total} bytes, "
        f"{fetched} downloaded, in {time.monotonic() - started:.1f} s"
    )


class _TlsRedirects(urlrequest.HTTPRedirectHandler):
    """Follows a redirect, as the Hub's to its storage, only to another https
    address. The address is not repeated: it can hold a signature."""

    def redirect_request(
        self,
        req: urlrequest.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urlrequest.Request | None:
        if not newurl.startswith("https://"):
            fp.close()
            raise urlerror.URLError("redirected to an address that is not https")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _remove(paths: list[Path]) -> bool:
    """Remove what is there of ``paths``, and say whether anything was."""
    there = [path for path in paths if path.is_file()]
    for path in there:
        path.unlink(missing_ok=True)
    return bool(there)


def _matches(path: Path, file: WeightFile) -> bool:
    if not path.is_file() or path.stat().st_size != file.size:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == file.sha256


@contextmanager
def _renamed(path: Path) -> Generator[Path]:
    """A temporary name beside ``path``, renamed to it if the block ends without
    an error, and removed if not."""
    # In the same directory, so that the rename is atomic.
    partial = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.partial")
    try:
        yield partial
        partial.replace(path)
    finally:
        with suppress(OSError):
            partial.unlink()


def _fetch(
    opener: urlrequest.OpenerDirector,
    url: str,
    manifest: Manifest,
    file: WeightFile,
    path: Path,
) -> None:
    """``url`` at ``path``, if it has the size and SHA-256 of ``file``."""
    what = f"{file.name} of {manifest.repository}"
    digest = hashlib.sha256()
    size = 0
    with _renamed(path) as partial:
        with partial.open("xb") as stream:
            try:
                response = opener.open(url, timeout=_TIMEOUT_SECONDS)
            except (OSError, HTTPException) as error:
                raise _not_downloaded(what, error) from error
            with response:
                while True:
                    try:
                        chunk: bytes = response.read(_CHUNK_BYTES)
                    except (OSError, HTTPException) as error:
                        raise _not_downloaded(what, error) from error
                    size += len(chunk)
                    # No more than the file can hold is written to the disk.
                    if not chunk or size > file.size:
                        break
                    digest.update(chunk)
                    stream.write(chunk)
        if size != file.size:
            found = f"more than {file.size}" if size > file.size else str(size)
            raise WeightsError(f"{what} came as {found} bytes, not {file.size}")
        if digest.hexdigest() != file.sha256:
            raise WeightsError(
                f"{what} came with SHA-256 {digest.hexdigest()}, not {file.sha256}"
            )


def _not_downloaded(what: str, error: Exception) -> WeightsError:
    if isinstance(error, urlerror.HTTPError):
        # It holds the response, and its connection.
        error.close()
        reason = f"HTTP status {error.code}"
    elif isinstance(error, urlerror.URLError):
        reason = str(error.reason)
    else:
        reason = type(error).__name__
    return WeightsError(f"cannot download {what}: {reason}")
