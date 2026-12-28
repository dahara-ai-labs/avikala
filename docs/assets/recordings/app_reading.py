"""Records the app reading a document in a browser, as an animated WebP with a
still, in each of GitHub's two themes.

    # The real recording: the installed release, the made-up invoice dropped on it.
    uv run --locked python docs/assets/recordings/app_reading.py \\
        --bin "$(uv tool dir --bin)"

    # A dry run, with a stand-in engine, to see that the script works:
    uv run --locked python docs/assets/recordings/app_reading.py \\
        --dry-run --sample statement --out /some/folder --home /some/other/folder

Playwright drives the app; a frame is kept when the page has changed, with how
long it stood; ``img2webp`` joins them. The waits for the engine and the reading
are played faster by ``--speed``, which the README's caption says. Needs the
repository's Playwright and Chromium (``just app-browsers``), ``img2webp`` and
``cwebp``. What a dry run makes is never published, and is not written into the
repository.
"""

import argparse
import html
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from pathlib import Path

import recording
from playwright.sync_api import Page, sync_playwright

THEMES = ("light", "dark")
WIDTH, HEIGHT = 1200, 750
NAME = "app-reading"
# How often the page is looked at, in seconds.
EVERY = 0.1
# How long the last frame rests before the loop begins again.
REST = 3.0


class Film:
    """The pictures of the page that differ, each with when it first stood."""

    def __init__(self, *, speed: float) -> None:
        self.speed = speed
        self._taken: list[tuple[bytes, float, bool]] = []

    def add(self, picture: bytes, *, at: float, waiting: bool = False) -> None:
        if not self._taken or self._taken[-1][0] != picture:
            self._taken.append((picture, at, waiting))

    def frames(self, *, rest: float, end: float) -> list[tuple[bytes, int]]:
        """Each picture with its time on screen in milliseconds: a wait's is
        divided by the speed, and the last rests on."""
        frames: list[tuple[bytes, int]] = []
        for number, (picture, at, waiting) in enumerate(self._taken):
            last = number == len(self._taken) - 1
            stood = (end if last else self._taken[number + 1][1]) - at
            if waiting:
                stood /= self.speed
            if last:
                stood += rest
            frames.append((picture, round(stood * 1000)))
        return frames


def app_command(folder: Path | None) -> list[str]:
    """The command that starts the app, from ``folder`` if one is given."""
    command = recording.product()["command"]
    return [str(folder / command) if folder else command, "app", "--no-open"]


def app_environment(home: Path, theme: str) -> dict[str, str]:
    """The made-up home, where ``setup`` put what the app reads with, and a
    folder of its own for the documents of each theme's run, so that each starts
    with none."""
    prefix = recording.product()["env_prefix"]
    return {"HOME": str(home), f"{prefix}_APP_DIR": str(home / f"kept-{theme}")}


def address_in(page: str) -> str:
    """The address, with its key, that the app's private file leads to."""
    found = re.search(r'url=([^"]+)"', page)
    if not found:
        raise SystemExit("the app's file holds no address")
    return html.unescape(found[1])


@contextmanager
def running_app(command: list[str], environment: dict[str, str]) -> Generator[str]:
    """The app, started and ended here; its address."""
    with subprocess.Popen(  # noqa: S603 - the installed command
        command,
        env=environment | {"PYTHONUNBUFFERED": "1"},
        stdout=subprocess.PIPE,
        encoding="utf-8",
    ) as process:
        try:
            for line in process.stdout or ():
                _, found, path = line.partition("open this file in a browser: ")
                if found:
                    yield address_in(Path(path.strip()).read_text(encoding="utf-8"))
                    return
            raise SystemExit("the app did not start")
        finally:
            process.send_signal(signal.SIGINT)


def film_for(
    page: Page,
    film: Film,
    seconds: float,
    *,
    until: Callable[[], bool] | None = None,
    waiting: bool = False,
) -> None:
    """Look at the page for ``seconds``, or until ``until`` holds, which then has
    to be within them."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        film.add(page.screenshot(), at=time.monotonic(), waiting=waiting)
        if until is not None and until():
            return
        page.wait_for_timeout(EVERY * 1000)
    if until is not None:
        raise SystemExit(f"the page did not get there in {seconds:g} s")


def _read_to_the_end(page: Page) -> bool:
    return (
        page.locator(".desk").is_visible()
        and page.get_by_role("progressbar").count() == 0
    )


def tell_the_story(
    page: Page, film: Film, *, sample: str | None, document: Path
) -> None:
    """The start page; the document dropped, or a sample opened; the reading;
    what is marked."""
    film_for(page, film, 2)
    if sample:
        page.locator(f'a[href="#doc={sample}"]').click()
    else:
        chooser = page.locator("input#file")
        if chooser.count() == 0:
            raise SystemExit("this app takes no file: record a --sample")
        chooser.set_input_files(document)
    film_for(page, film, 1.5)
    film_for(page, film, 900, until=lambda: _read_to_the_end(page), waiting=True)
    film_for(page, film, 4)
    # To the first mark and what it is beside, then to the next.
    for _ in range(2):
        page.keyboard.press("j")
        film_for(page, film, 3)


def write(film: Film, out: Path, theme: str) -> float:
    """The animation and its still; how long it plays, in seconds."""
    frames = film.frames(rest=REST, end=time.monotonic())
    with tempfile.TemporaryDirectory() as folder:
        given: list[str] = []
        pictures: list[Path] = []
        for number, (picture, milliseconds) in enumerate(frames):
            pictures.append(Path(folder) / f"{number:05}.png")
            pictures[-1].write_bytes(picture)
            options = f"-d {milliseconds} -lossy -q 80 -m 6".split()
            given += [*options, str(pictures[-1])]
        subprocess.run(  # noqa: S603
            ["img2webp", "-loop", "0", *given, "-o",  # noqa: S607
             str(out / f"{NAME}-{theme}.webp")],
            check=True,
        )  # fmt: skip
        subprocess.run(  # noqa: S603
            ["cwebp", "-quiet", "-q", "85", str(pictures[-1]), "-o",  # noqa: S607
             str(out / f"{NAME}-still-{theme}.webp")],
            check=True,
        )  # fmt: skip
    return sum(milliseconds for _, milliseconds in frames) / 1000


@contextmanager
def _engine_of_a_dry_run(dry: bool) -> Generator[dict[str, str]]:
    if not dry:
        yield {}
        return
    from avikala.pipeline import models

    prefix = recording.product()["env_prefix"]
    with recording.stand_in_engine(delay=0.4) as url:
        yield {
            f"{prefix}_ENGINE_URL": url,
            models.MODELS_DIR_VARIABLE: str(models.models_dir()),
        }


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Record the app.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--out", type=Path, default=recording.ASSETS / "recordings")
    parser.add_argument("--home", type=Path, default=Path("/tmp/demo-home"))  # noqa: S108
    parser.add_argument("--bin", type=Path, help="the folder of the installed commands")
    parser.add_argument("--theme", nargs="+", choices=THEMES, default=THEMES)
    parser.add_argument("--sample", help="open this sample instead of dropping a file")
    parser.add_argument("--speed", type=float, default=4.0, help="of the waits")
    given = parser.parse_args(argv)
    out, home = given.out.resolve(), given.home
    if given.dry_run:
        out = recording.outside_the_repository(out)
        home = recording.outside_the_repository(home)
    elif given.bin is None or given.sample:
        parser.error("a recording is of the installed release (--bin) reading a file")
    command = app_command(given.bin)
    if shutil.which(command[0]) is None:
        raise SystemExit(f"{command[0]} is not installed")
    out.mkdir(parents=True, exist_ok=True)
    document = recording.made_up_home(home) / "invoice.pdf"
    with _engine_of_a_dry_run(given.dry_run) as engine, sync_playwright() as play:
        environment = os.environ | engine | {"ORT_DISABLE_TELEMETRY": "1"}
        browsers = play.chromium.launch()
        for theme in given.theme:
            # Each theme from the start, with nothing kept of the other.
            shutil.rmtree(home / f"kept-{theme}", ignore_errors=True)
            with running_app(
                command, environment | app_environment(home, theme)
            ) as address:
                page = browsers.new_page(
                    viewport={"width": WIDTH, "height": HEIGHT}, color_scheme=theme
                )
                film = Film(speed=given.speed)
                page.goto(address)
                page.wait_for_load_state("networkidle")
                tell_the_story(page, film, sample=given.sample, document=document)
                seconds = write(film, out, theme)
                page.close()
            size = (out / f"{NAME}-{theme}.webp").stat().st_size
            print(
                f"{out / NAME}-{theme}.webp: {seconds:.1f} s, {size / 1e3:.0f} kB, "
                f"waits played {given.speed:g} times faster"
            )


if __name__ == "__main__":
    main()
