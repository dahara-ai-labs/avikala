"""The two images of the Modal target (C189), both on the worker's base, and
neither published: the target's, of ``api``, ``parse`` and ``sweep``, and the
simulator's.

Every third-party package is one of ``targets/modal/requirements.txt``, an
export of ``uv.lock`` with hashes, and every ``FROM`` and ``COPY --from`` names a
digest. Modal's builder refuses a ``COPY --from`` that names a tag as well, so
uv is copied in by a step of this module and not by ``Image.uv_pip_install``,
which writes a tag before the digest. Each step is one Modal takes, so CI builds
the same images with Docker from the steps (``scripts/modal_images.py``).

The standard library and ``modal`` only: the app's module, which a container
imports, imports this one.
"""

import re
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

import modal

from avikala_modal import engines

# The worker's base and uv, pinned as in ``services/worker/Dockerfile``.
BASE_IMAGE = (
    "python:3.12-slim-trixie@sha256:"
    "df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76"
)
UV_VERSION = (
    "0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f"
)
# The simulator, pinned as in ``compose.yaml``.
SIMULATOR_IMAGE = (
    "ghcr.io/llm-d/llm-d-inference-sim:v1.1.0@sha256:"
    "d7d53cae99338eee030d79dd511ad1874916e0700d14b9860c39c7dfe7c7f617"
)
SIMULATOR_PROGRAM = "/usr/local/bin/llm-d-inference-sim"
SIMULATOR_CONFIG = "/etc/simulator/config.yaml"
MODELS_DIR = "/opt/models"
WHEELS_DIR = "/wheels"
# Where the target's image holds uv and the requirements it installs from.
UV_PROGRAM = "/.uv/uv"
IMAGE_REQUIREMENTS = "/.uv/requirements.txt"
PACKAGES = ("avikala", "avikala-worker", "avikala-modal")
"""The workspace's packages in the target's image."""

# The checkout, or a session's export of its commit, where these are read from to
# build an image. In a container, which builds none, the paths name nothing.
CHECKOUT = Path(__file__).resolve().parent.parent.parent.parent.parent.parent
REQUIREMENTS = CHECKOUT / "targets" / "modal" / "requirements.txt"
SIMULATOR_CONFIG_SOURCE = CHECKOUT / "simulator" / "config.yaml"

EXPORT = (
    "uv",
    "export",
    "--frozen",
    "--package",
    "avikala-modal",
    "--no-emit-workspace",
    "--no-dev",
    # Modal mounts its own client into each container.
    "--no-emit-package",
    "modal",
    "--no-header",
)


@dataclass(frozen=True)
class Files:
    """What of the checkout the images are built from."""

    requirements: Path
    wheels: tuple[Path, ...]
    """A wheel of each of ``PACKAGES``."""

    layout: tuple[tuple[Path, str], ...]
    """Each file of the layout model, checked, and its path in the image."""

    simulator_config: Path


class _Images(Protocol):
    """What is used of ``modal.Image``, whose own types are incomplete."""

    def from_registry(self, tag: str) -> modal.Image: ...


def export_requirements() -> str:
    """The export of ``uv.lock`` that ``requirements.txt`` holds."""
    done = subprocess.run(  # noqa: S603 - a fixed command
        EXPORT, cwd=CHECKOUT, capture_output=True, text=True, check=True
    )
    return done.stdout


def build_wheels(directory: Path) -> tuple[Path, ...]:
    """A wheel of each of ``PACKAGES``, built from the checkout into
    ``directory``."""
    for package in PACKAGES:
        subprocess.run(  # noqa: S603 - a fixed command
            [  # noqa: S607 - whichever uv is installed
                "uv",
                "build",
                "--wheel",
                "--package",
                package,
                "--out-dir",
                str(directory),
            ],
            cwd=CHECKOUT,
            check=True,
        )
    return tuple(sorted(directory.glob("*.whl")))


def local_files(directory: Path) -> Files:
    """What the images are built from: the wheels, built into ``directory``, and
    the layout model of ``just fetch-models``, checked."""
    # Imports the pipeline, which only the launcher and CI do.
    from avikala.pipeline import models

    weights = models.check_layout_model()
    inside = models.layout_model_dir(Path(MODELS_DIR))
    return Files(
        requirements=REQUIREMENTS,
        wheels=build_wheels(directory),
        layout=tuple(
            (weights / file.name, (inside / file.name).as_posix())
            for file in models.LAYOUT_FILES
        ),
        simulator_config=SIMULATOR_CONFIG_SOURCE,
    )


def by_digest(pin: str) -> str:
    """The image ``repository:tag@digest`` as ``repository@digest``, which a
    ``COPY --from`` takes. The pins above keep their tags, which say the versions
    and are what the tests compare with the files that dependency updates
    change. Raises ``ValueError`` for a pin with no digest, which would name no
    image."""
    named, _, digest = pin.partition("@")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError(f"no sha256 digest of 64 hex digits in {pin!r}")
    repository, colon, tag = named.rpartition(":")
    # A colon before the last "/" is a registry's port, not a tag's.
    return f"{repository if colon and '/' not in tag else named}@{digest}"


def _install(arguments: str) -> str:
    """uv installing into the image's Python, as ``Image.uv_pip_install``
    writes it."""
    return (
        f"{UV_PROGRAM} pip install --python $(command -v python) "
        f"--compile-bytecode {arguments}"
    )


def _base() -> modal.Image:
    return cast("_Images", modal.Image).from_registry(BASE_IMAGE)


def target_image(files: Files) -> modal.Image:
    """The image of ``api``, ``parse`` and ``sweep``."""
    uv = by_digest(f"ghcr.io/astral-sh/uv:{UV_VERSION}")
    image = (
        _base()
        .env(dict(engines.NO_TELEMETRY) | {"AVIKALA_MODELS_DIR": MODELS_DIR})
        .dockerfile_commands(f"COPY --from={uv} /uv {UV_PROGRAM}")
        .add_local_file(files.requirements, IMAGE_REQUIREMENTS, copy=True)
        .run_commands(
            _install(f"--require-hashes --no-deps --requirements {IMAGE_REQUIREMENTS}")
        )
    )
    # The weights before the wheels, which change more often.
    for source, inside in files.layout:
        image = image.add_local_file(source, inside, copy=True)
    wheels = [f"{WHEELS_DIR}/{wheel.name}" for wheel in files.wheels]
    for wheel, inside in zip(files.wheels, wheels, strict=True):
        image = image.add_local_file(wheel, inside, copy=True)
    # Checked again in the image, whose copy the parse process loads.
    check = "from avikala.pipeline import models; models.check_layout_model()"
    installed = " ".join(map(shlex.quote, sorted(wheels)))
    return image.run_commands(
        _install(f"--no-deps --no-index {installed}")
    ).run_commands(f"python -c {shlex.quote(check)}")


def simulator_image(files: Files) -> modal.Image:
    """The simulator's image: its program, copied out of its own image, which is
    distroless and so cannot run as a Modal function, and its settings."""
    return (
        _base()
        .env(dict(engines.NO_TELEMETRY))
        .dockerfile_commands(
            f"COPY --from={by_digest(SIMULATOR_IMAGE)} /app/llm-d-inference-sim "
            f"{SIMULATOR_PROGRAM}"
        )
        .add_local_file(files.simulator_config, SIMULATOR_CONFIG, copy=True)
    )
