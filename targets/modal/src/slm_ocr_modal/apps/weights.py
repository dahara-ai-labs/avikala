"""The app that downloads the recognisers' weights onto their Volume (C57): one
CPU-only function, which runs ``weights.download`` for every manifest.

Like the engines' module, it and everything it imports use the standard library
and ``modal`` only, as the image it runs in holds no more.
"""

import os
from pathlib import Path
from typing import cast

import modal

from slm_ocr_modal import engines, weights
from slm_ocr_modal.apps import engine

APP_NAME = "slm-ocr-weights"
FUNCTION_NAME = "download"

# What "What it costs" of the milestone 4 breakdown gives the download: no GPU,
# 2 cores and 4 GiB, limited to 2 cores and 8 GiB, one container, and 900 s for
# every manifest.
CONTAINER = engines.Container(
    gpu=None,
    cpu=(2.0, 2.0),
    memory_mib=(4096, 8192),
    min_containers=None,
    buffer_containers=0,
    max_containers=1,
    scaledown_window=60,
    timeout=900,
    startup_timeout=None,
    max_inputs=1,
    requires_proxy_auth=False,
)

# The variables of every image (C58), but for the one that keeps a program off
# the Hub, which is where this function downloads from.
ENVIRONMENT = {
    name: value
    for name, value in engines.NO_TELEMETRY.items()
    if name != "HF_HUB_OFFLINE"
}


def download_weights() -> list[str]:
    """Download every manifest's files onto the Volume, and say what was done."""
    volume = modal.Volume.from_name(weights.VOLUME_NAME, version=2)
    lines: list[str] = []

    def say(line: str) -> None:
        # Into the container's log at once, where a run that fails leaves it.
        print(line, flush=True)
        lines.append(line)

    for manifest in weights.MANIFESTS:
        weights.download(
            manifest, Path(engines.WEIGHTS_MOUNT), say=say, commit=volume.commit
        )
    return lines


def weights_app() -> tuple[modal.App, engine.BuiltFunction]:
    """The app ``slm-ocr-weights`` and its function.

    Sets ``MODAL_IMAGE_BUILDER_VERSION`` for the whole process, as an engine's
    app does.
    """
    os.environ["MODAL_IMAGE_BUILDER_VERSION"] = engine.IMAGE_BUILDER_VERSION
    app = modal.App(APP_NAME)
    volume = modal.Volume.from_name(
        weights.VOLUME_NAME, create_if_missing=True, version=2
    )
    function = app.function(
        name=FUNCTION_NAME,
        # Modal's own Debian slim image, which it builds (C58): every file the
        # function writes is checked against its manifest.
        image=modal.Image.debian_slim(python_version="3.12").env(dict(ENVIRONMENT)),
        cpu=CONTAINER.cpu,
        memory=CONTAINER.memory_mib,
        timeout=CONTAINER.timeout,
        min_containers=CONTAINER.min_containers,
        buffer_containers=CONTAINER.buffer_containers,
        max_containers=CONTAINER.max_containers,
        scaledown_window=CONTAINER.scaledown_window,
        volumes={engines.WEIGHTS_MOUNT: volume},
    )(download_weights)
    return app, cast("engine.BuiltFunction", function)
