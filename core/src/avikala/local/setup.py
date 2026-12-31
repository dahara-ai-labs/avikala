"""``avikala setup``: say what will be fetched, ask once, and fetch it.

It fetches what ``avikala parse`` needs on this computer: the layout model, and
where there is a local engine for it, the engine and one recogniser's weights.
Each file is pinned by size and SHA-256, a file that is there and right is not
fetched again, and a stopped download is resumed. It contacts the hosts it lists,
and the download hosts they redirect to, and nothing else.

``avikala setup --kind`` fetches, in the same way, what ``avikala kind`` needs
instead: the engine and the model that says what kind a document is.
"""

import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from avikala.local import engine, files
from avikala.local.engine import Local
from avikala.local.pins import PinnedFile
from avikala.pipeline import models

_LAYOUT_LICENCE = "Apache-2.0"

_NO_OTHER_ENGINE_FOLDER = (
    "the engine's folder cannot be chosen, so give `avikala parse` the address of "
    "an engine with --engine-url instead"
)

_NO_OTHER_KIND_FOLDER = "the engine's folder cannot be chosen"

# What a person is told of the model before it is fetched.
_ABOUT_THE_DECIDER = (
    "Kev-4B: Apache-2.0, trained by its author on public sets, some with terms of "
    "their own: https://huggingface.co/jaredpalmer/kev-4b",
    "It was made for English. What it says is a help for sorting and no proof.",
)

# Room beyond the downloads, for the engine that is unpacked from its archive.
_SPARE = 200_000_000

# Progress is told for a file at least this large.
_PROGRESS_FROM = 50_000_000

_TIMEOUT = httpx.Timeout(60)


@dataclass(frozen=True)
class _Item:
    """A file of what ``parse`` needs."""

    pinned: PinnedFile
    path: Path
    licence: str

    root: Path
    """The folder of the engine or of the models that ``path`` is in."""

    instead: str
    """What to do if nothing may be written there."""


def sized(size: int) -> str:
    """``size`` bytes, in the unit that reads best."""
    if size < 1_000:
        return f"{size} B"
    if size < 1_000_000:
        return f"{size / 1e3:.1f} kB"
    if size < 1_000_000_000:
        return f"{size / 1e6:.0f} MB"
    return f"{size / 1e9:.2f} GB"


def _kind_items(local: Local) -> list[_Item]:
    licences = (local.pins.engine_licence, local.decider.licence)
    return [
        _Item(pinned, path, licence, local.directory, _NO_OTHER_KIND_FOLDER)
        for (pinned, path), licence in zip(
            local.installed_decider(), licences, strict=True
        )
    ]


def _layout_items(local: Local, models_dir: Path | None) -> list[_Item]:
    directory = models.layout_model_dir(models_dir)
    return [
        _Item(
            PinnedFile(
                file.name, models.layout_url(file.name), file.size or 0, file.sha256
            ),
            directory / file.name,
            _LAYOUT_LICENCE,
            models.models_dir(models_dir),
            "name a folder of your own with --models-dir",
        )
        for file in local.layout_files
    ]


def _engine_items(local: Local, name: str) -> list[_Item]:
    recogniser = local.pins.recognisers[name]
    licences = (local.pins.engine_licence, recogniser.licence, recogniser.licence)
    return [
        _Item(pinned, path, licence, local.directory, _NO_OTHER_ENGINE_FOLDER)
        for (pinned, path), licence in zip(local.installed(name), licences, strict=True)
    ]


def _listed(items: list[_Item]) -> None:
    for item in items:
        print(f"  {item.pinned.name}  {sized(item.pinned.size)}  {item.licence}")
        print(f"      {item.pinned.url}")


def _check_folders(missing: list[_Item]) -> None:
    """Raise ``models.UnsafeDirectoryError``, naming at once every folder in the
    way of what is to be written."""
    found: dict[Path, models.UnsafeFolder] = {}
    for item in missing:
        for each in models.unsafe_folders(
            item.path.parent, root=item.root, instead=item.instead
        ):
            found[each.folder] = each
    if found:
        raise models.refusal(list(found.values()))


def _check_room(missing: list[_Item]) -> None:
    """Raise ``OSError`` if a disk has no room for what is to be written on it."""
    needed: dict[Path, int] = {}
    for item in missing:
        existing = item.path.parent
        while not existing.exists():
            existing = existing.parent
        needed[existing] = needed.get(existing, 0) + item.pinned.size
    for directory, size in needed.items():
        free = shutil.disk_usage(directory).free
        if free < size + _SPARE:
            raise OSError(
                f"there is not enough room in {directory}: {sized(size + _SPARE)} "
                f"is needed, and {sized(free)} is free"
            )


def _progress(pinned: PinnedFile) -> Callable[[int], None] | None:
    if pinned.size < _PROGRESS_FROM:
        return None
    told = 0

    def tell(have: int) -> None:
        nonlocal told
        tenth = min(have * 10 // pinned.size, 10)
        if tenth > told:
            told = tenth
            print(f"  {tenth * 10} % of {pinned.name}", flush=True)

    return tell


def _asked(size: int) -> bool:
    if sys.stdin is None:  # Closed, as by `<&-`.
        return False
    try:
        answer = input(f"Download {sized(size)}? [y/N] ")
    except EOFError:  # No standard input to answer on.
        print()
        return False
    return answer.strip().lower() in ("y", "yes")


def run(local: Local, name: str, *, models_dir: Path | None, yes: bool) -> int:
    """Fetch what ``parse`` needs to read with the recogniser of profile
    ``name``, and return the command's exit status."""
    again = engine.with_options("avikala setup", name, models_dir)
    return _reported(lambda: _run(local, name, models_dir=models_dir, yes=yes), again)


def run_kind(local: Local, *, yes: bool) -> int:
    """Fetch what ``kind`` needs, and return the command's exit status."""
    return _reported(lambda: _run_kind(local, yes=yes), "avikala setup --kind")


def _reported(fetching: Callable[[], int], again: str) -> int:
    try:
        return fetching()
    except (engine.LocalEngineError, models.ModelError, OSError) as error:
        print(f"avikala: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print(
            f"avikala: stopped; `{again}` will go on where it stopped",
            file=sys.stderr,
        )
        return 130


def _run(local: Local, name: str, *, models_dir: Path | None, yes: bool) -> int:
    reason = engine.unsupported(local, name)
    items = _layout_items(local, models_dir)
    if reason is None:
        items += _engine_items(local, name)
    else:
        print(f"No engine is fetched: {reason}.")
    if not _got(items, yes=yes):
        return 1
    _finished(local, name, models_dir, reason)
    return 0


def _run_kind(local: Local, *, yes: bool) -> int:
    if (reason := engine.unsupported_decider(local)) is not None:
        print(f"avikala: nothing was downloaded: {reason}", file=sys.stderr)
        return 1
    for line in _ABOUT_THE_DECIDER:
        print(line)
    if not _got(_kind_items(local), yes=yes):
        return 1
    # The model's own folder: the engine beside it also reads documents.
    model = local.weights_directory(local.decider).parent
    print(f"\nThe model is in {model}")
    print(f"To remove it: rm -rf {engine.quoted(model)}")
    print("\nAsk what kind a result is of with:  avikala kind RESULT.json")
    return 0


def _got(items: list[_Item], *, yes: bool) -> bool:
    """List ``items``, ask once, and fetch what is missing. ``False`` if that was
    declined."""
    present = [item for item in items if files.matches(item.path, item.pinned)]
    missing = [item for item in items if item not in present]
    if present:
        print("Already here and checked:")
        _listed(present)
    if not missing:
        print("There is nothing to download.")
        return True
    total = sum(item.pinned.size for item in missing)
    print("To download:")
    _listed(missing)
    hosts = sorted({urlsplit(item.pinned.url).netloc for item in missing})
    print(
        f"{sized(total)} in all, from {' and '.join(hosts)}, and the download "
        "hosts they redirect to. Nothing else is contacted."
    )
    _check_folders(missing)  # Before anything is asked or fetched.
    _check_room(missing)
    if not (yes or _asked(total)):
        print("avikala: nothing was downloaded", file=sys.stderr)
        return False
    with httpx.Client(follow_redirects=True, timeout=_TIMEOUT) as client:
        for item in missing:
            print(f"downloading {item.pinned.name}", flush=True)
            files.fetch(
                client,
                item.pinned,
                item.path.parent,
                root=item.root,
                progress=_progress(item.pinned),
            )
    return True


def _finished(
    local: Local, name: str, models_dir: Path | None, reason: str | None
) -> None:
    layout = models.layout_model_dir(models_dir).parent
    print(f"\nThe layout model is in {layout}")
    if reason is None:
        print(f"The engine and the recogniser are in {local.directory}")
        both = f"{engine.quoted(local.directory)} {engine.quoted(layout)}"
        print(f"To remove them: rm -rf {both}")
        read = engine.with_options("avikala parse FILE", name, models_dir)
        print(f"\nRead a document with:  {read}")
    else:
        # Windows among these machines, which has no `rm -rf`.
        print("To remove it, delete that folder.")
        print(
            "\nGive `avikala parse` the address of an engine:\n  "
            + engine.with_options(
                "avikala parse FILE --engine-url URL --model NAME --profile PROFILE",
                engine.DEFAULT_PROFILE,
                models_dir,
            )
        )
