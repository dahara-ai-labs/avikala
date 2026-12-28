"""``just modal-cold-start <engine>``: record one **cold start** of an **engine**
served on Modal, the client's side of C60.

It starts only if no container of the engine's app runs. It reads whether the
engine's compile cache is empty, sends one streamed request with a fixture crop,
as the pipeline would send it, and records when it was sent and when the first
and last token arrived. The container's points are those its wrapper wrote to the
``modal.Dict`` (``timeline``), and the GPU is what ``nvidia-smi`` in the
container says. It writes a cold-start file of kind ``engine`` under
``results/cold-start/`` (results/README.md).

The engine is one that ``just modal-engine`` serves. Its address is read from
``SLM_OCR_ENGINE_URL``, or from the file that command wrote, and the proxy's
headers from ``SLM_OCR_ENGINE_HEADERS``, so that neither is on a command line.
Nothing it prints or writes holds either. It asks Modal about the container, so
it spends nothing by itself, but its request starts one, which is paid for.
"""

import argparse
import json
import os
import platform
import sys
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO, cast

from PIL import Image
from pydantic import ValidationError

from slm_ocr.pipeline.profiles import RecogniserProfile, load_profile
from slm_ocr.pipeline.settings import SettingsError, read_header_variable
from slm_ocr_modal import cold_start, engine_probe
from slm_ocr_modal.engine_cloud import Cloud, CloudError, ModalCloud, RunningContainer
from slm_ocr_modal.engine_probe import Engine, ProbeError, Streamed
from slm_ocr_modal.engines import ENGINES, EngineSpec
from slm_ocr_modal.published import (
    Machine,
    SecretFoundError,
    Secrets,
    UncommittedChangesError,
    clean_commit,
    client,
    recorded_command,
)

HEADERS_VARIABLE = "SLM_OCR_ENGINE_HEADERS"
URL_VARIABLE = "SLM_OCR_ENGINE_URL"

REPOSITORY = Path(__file__).resolve().parents[4]
CROP = Path("core/tests/documents/text-page.png")
"""The fixture that is sent, at the profile's size."""

# How long the container's points are waited for once the answer has arrived, as
# the wrapper writes them from a thread of its own.
_POINTS_SECONDS = 60
_POLL_SECONDS = 2.0

GPU_QUERY = ("nvidia-smi", "--query-gpu=name", "--format=csv,noheader")


class ColdStartError(Exception):
    """A cold start that cannot be recorded. Its message holds no address and no
    header. ``points`` holds what was measured, so that a paid run is not lost
    with its file."""

    def __init__(
        self,
        message: str,
        points: Mapping[str, str] | None = None,
        facts: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.points = dict(points or {})
        self.facts = dict(facts or {})
        """What else was read of a run that could not be recorded."""


def app_name(spec: EngineSpec) -> str:
    """The name of the app that serves ``spec`` (``apps.engine.engine_app``)."""
    return f"slm-ocr-{spec.name}"


def address_file(engine: str) -> Path:
    """Where ``just modal-engine`` leaves the address of the engine it serves,
    which names the workspace, so it is not printed."""
    return Path.home() / ".cache" / "slm-ocr" / "modal-engines" / f"{engine}.url"


def containers_of(cloud: Cloud, spec: EngineSpec) -> list[RunningContainer]:
    return [each for each in cloud.containers() if each.app_name == app_name(spec)]


def engine_version(engine: Engine, spec: EngineSpec) -> tuple[str, bool]:
    """The engine's version as it says, and ``True``; or the image's, which pins
    it, and ``False`` where the engine does not say."""
    path = "/version" if spec.software == "vllm" else "/server_info"
    try:
        status, found = engine.get(path)
    # Not answering is no reason to lose a run that was paid for.
    except Exception:
        status, found = 0, None
    if status == 200 and isinstance(found, dict):
        version = cast("dict[str, object]", found).get("version")
        if isinstance(version, str) and version:
            return version, True
    return spec.image.version.removeprefix("v"), False


def crop_request(
    spec: EngineSpec, profile: RecogniserProfile, repository: Path
) -> dict[str, object]:
    """The request the pipeline would send for the fixture crop."""
    with Image.open(repository / CROP) as image:
        crop = engine_probe.encoded(image.convert("RGB"), profile)
    return engine_probe.body(
        spec.weights.repository,
        profile.prompts.text,
        engine_probe.sampling(profile),
        crop,
        profile.image_format,
    )


@dataclass(frozen=True)
class Recording:
    """One recorded cold start."""

    path: Path
    compile_cache: str
    seconds: Mapping[str, float]
    """Each point, in seconds from the request."""

    container_id: str
    gpu: str
    gpu_reported: bool
    version: str
    version_reported: bool
    resends: int
    text: str
    """What the streamed request was answered."""

    gpu_unread: str | None = None
    """Why the GPU could not be read, where it could not."""


def _written(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class Recorder:
    """Records cold starts of one served engine."""

    spec: EngineSpec
    engine: Engine
    cloud: Cloud
    repository: Path
    results: Path
    """The directory the files go under, ``results/cold-start`` of the checkout."""

    commit: str
    command: str
    secrets: Secrets
    machine: Machine
    sleep: Callable[[float], None] = time.sleep
    monotonic: Callable[[], float] = time.monotonic

    def _container_points(self, since: datetime) -> dict[str, datetime]:
        """The four points of this container's start. One of an earlier start is
        not taken."""
        until = self.monotonic() + _POINTS_SECONDS
        while True:
            held = self.cloud.timeline(self.spec.name)
            found = {
                name: held[name]
                for name in cold_start.CONTAINER_POINTS
                if name in held and held[name] >= since - cold_start.CLOCK_TOLERANCE
            }
            if len(found) == len(cold_start.CONTAINER_POINTS):
                return found
            if self.monotonic() >= until:
                missing = ", ".join(
                    name for name in cold_start.CONTAINER_POINTS if name not in found
                )
                raise ColdStartError(
                    f"the Dict holds no time of this start for {missing}",
                    {name: _written(at) for name, at in found.items()},
                )
            self.sleep(_POLL_SECONDS)

    def _gpu(self) -> tuple[str, str, str | None]:
        """The container that answered, its GPU as ``nvidia-smi`` in it names it,
        and ``None``. Where that cannot be read, asked twice: what the app asked
        for, said so, and why, since the run is paid for."""
        container = ""
        reasons: list[str] = []
        for again in (False, True):
            if again:
                self.sleep(_POLL_SECONDS)
            try:
                running = containers_of(self.cloud, self.spec)
                if not running:
                    reasons.append("no running container of the app was listed")
                    continue
                container = running[0].container_id
                printed = self.cloud.execute(container, GPU_QUERY)
                return container, printed.strip().splitlines()[0], None
            except CloudError as error:
                reasons.append(str(error))
            except Exception as error:
                reasons.append(type(error).__name__)
        # Both, as the first is often the one that says what went wrong.
        why = "; then ".join(dict.fromkeys(reasons))
        asked = f"{self.spec.container.gpu} (requested; not read in the container)"
        return container, asked, why

    def record(self, content: Mapping[str, object]) -> Recording:
        """One cold start, with ``content`` as its request, written as a file."""
        if containers_of(self.cloud, self.spec):
            raise ColdStartError(
                "a container of the app is running: a cold start begins with none"
            )
        cache = "empty" if self.cloud.cache_is_empty(self.spec.name) else "filled"
        startup = float(self.spec.container.startup_timeout or 1200)
        streamed: Streamed = self.engine.stream(content, timeout=startup)
        client_points = {
            "request_sent": _written(streamed.request_sent),
            "first_token_received": _written(streamed.first_token_received),
            "last_token_received": _written(streamed.last_token_received),
        }
        points = dict(client_points)
        facts: dict[str, object] = {
            "commit": self.commit,
            "command": self.command,
            "compile_cache": cache,
            "image": self.spec.image.digest,
        }
        try:
            container, gpu, unread = self._gpu()
            gpu_reported = unread is None
            facts |= {"gpu": gpu, "gpu_read_in_the_container": gpu_reported}
            if unread:
                facts["gpu_not_read_because"] = unread
            version, reported = engine_version(self.engine, self.spec)
            facts |= {"engine_version": version, "engine_version_reported": reported}
            facts["client"] = client().model_dump(mode="json")
            points = client_points | {
                name: _written(at)
                for name, at in self._container_points(streamed.request_sent).items()
            }
            document: dict[str, object] = {
                "schema_version": cold_start.SCHEMA_VERSION,
                "kind": "engine",
                "id": uuid.uuid4().hex[:8],
                "commit": self.commit,
                "command": self.command,
                "app": app_name(self.spec),
                "engine": {"name": self.spec.name, "version": version},
                "images": {"engine": self.spec.image.digest},
                "gpu": gpu,
                "client": client().model_dump(mode="json"),
                "compile_cache": cache,
                "points": points,
            }
            file = cold_start.parse(json.dumps(document))
            path = cold_start.write(
                file, self.results, secrets=self.secrets, machine=self.machine
            )
        except ValidationError as error:
            why = "; ".join(each["msg"] for each in error.errors(include_input=False))
            raise ColdStartError(f"nothing was written: {why}", points, facts) from None
        except ColdStartError as error:
            raise ColdStartError(str(error), points | error.points, facts) from None
        except SecretFoundError as error:
            raise ColdStartError(str(error), points, facts) from None
        except Exception as error:
            raise ColdStartError(
                f"the container's facts could not be read ({type(error).__name__})",
                points,
                facts,
            ) from None
        start = streamed.request_sent
        return Recording(
            path=path,
            compile_cache=cache,
            seconds={
                name: round((datetime.fromisoformat(at) - start).total_seconds(), 3)
                for name, at in points.items()
            },
            container_id=container,
            gpu=gpu,
            gpu_reported=gpu_reported,
            version=version,
            version_reported=reported,
            resends=streamed.resends,
            text=streamed.text,
            gpu_unread=unread,
        )


HEADERS_FILE_OPTION = "--headers-file"


def without_headers_file(arguments: Sequence[str]) -> list[str]:
    """``arguments`` as a cold-start file records them: without the headers' file.
    Where the headers came from says nothing of the run, and the file may hold no
    option that names a header."""
    kept: list[str] = []
    words = iter(arguments)
    for word in words:
        if word == HEADERS_FILE_OPTION:
            next(words, None)
        elif not word.startswith(f"{HEADERS_FILE_OPTION}="):
            kept.append(word)
    return kept


def read_headers(
    environment: Mapping[str, str], file: Path | None = None
) -> dict[str, str]:
    """The proxy's headers, from ``file``, written as the variable is, or else
    from ``SLM_OCR_ENGINE_HEADERS``."""
    if file is not None:
        try:
            # The file is the key to a paid engine, so no one else may reach it.
            # Windows has no such bits to read.
            if sys.platform != "win32" and file.stat().st_mode & 0o077:
                raise SettingsError(
                    f"the file of {HEADERS_FILE_OPTION} can be reached by others: "
                    "make it yours alone with `chmod 600`"
                )
            environment = {HEADERS_VARIABLE: file.read_text("utf-8")}
        except (OSError, UnicodeError) as error:
            raise SettingsError(
                f"the file of {HEADERS_FILE_OPTION} cannot be read: "
                f"{type(error).__name__}"
            ) from None
    return {
        name: value.get_secret_value()
        for name, value in read_header_variable(environment, HEADERS_VARIABLE).items()
    }


def has_proxy_headers(headers: Mapping[str, str]) -> bool:
    return {"modal-key", "modal-secret"} <= {name.lower() for name in headers}


def main(
    arguments: Sequence[str],
    environment: Mapping[str, str],
    out: TextIO,
    *,
    repository: Path = REPOSITORY,
    cloud: Callable[[], Cloud] = ModalCloud,
    connect: Callable[[str, Mapping[str, str]], Engine] = Engine,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    parser = argparse.ArgumentParser(
        prog="just modal-cold-start",
        description="Record one cold start of an engine that `just modal-engine` "
        "serves, starting only if no container of its app runs.",
        allow_abbrev=False,
    )
    parser.add_argument("engine", choices=sorted(ENGINES))
    parser.add_argument(
        HEADERS_FILE_OPTION,
        type=Path,
        metavar="FILE",
        help=f"the proxy's headers, in place of ${HEADERS_VARIABLE}",
    )
    options, rest = parser.parse_known_args(arguments)
    if rest:
        # Not repeated: it can be an address or a header.
        parser.error("arguments it does not take (not repeated)")
    spec = ENGINES[options.engine]

    def say(line: str) -> None:
        print(line, file=out, flush=True)

    try:
        headers = read_headers(environment, options.headers_file)
    except SettingsError as error:
        say(str(error))
        return 2
    if not has_proxy_headers(headers):
        say(
            f"no Modal-Key and Modal-Secret: give {HEADERS_FILE_OPTION}, or set "
            f"{HEADERS_VARIABLE}"
        )
        return 2
    url = environment.get(URL_VARIABLE, "")
    if not url and (file := address_file(spec.name)).is_file():
        url = file.read_text("utf-8").strip()
    if not url:
        say(f"no engine: run `just modal-engine {spec.name}`, or set {URL_VARIABLE}")
        return 2
    secrets = Secrets(url, headers)
    try:
        recorder = Recorder(
            spec,
            connect(url, headers),
            cloud(),
            repository,
            repository / "results/cold-start",
            clean_commit(repository),
            recorded_command(
                ["just", "modal-cold-start", *without_headers_file(arguments)],
                repository,
            ),
            secrets,
            Machine(Path.home(), platform.node()),
            sleep=sleep,
        )
        profile = load_profile(spec.profile)
        recording = recorder.record(crop_request(spec, profile, repository))
    except ColdStartError as error:
        say(secrets.redact(str(error)))
        for name, at in error.points.items():
            say(f"  {name} {at}")
        return 1
    except (ProbeError, UncommittedChangesError) as error:
        say(secrets.redact(str(error)))
        return 1
    # The type alone: what Modal answers can name the workspace.
    except Exception as error:
        say(f"the cold start was not recorded ({type(error).__name__})")
        return 1
    say(f"wrote {recording.path.relative_to(repository).as_posix()}")
    say(f"compile cache {recording.compile_cache}, {recording.gpu}")
    if not recording.gpu_reported:
        say("the GPU could not be read in the container; check the file")
    for name, seconds in recording.seconds.items():
        say(f"  {name} +{seconds:.3f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ, sys.stdout))
