"""What the recording scripts share: the product's names, the made-up home
folder they record in, and the stand-in engine of the dry runs.

Every recording is of the real program on a made-up document. A **dry run** puts
a stand-in in the engine's place to show that a script still works; it loads no
model, and what it makes is never published.
"""

import json
import sys
import time
import tomllib
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ASSETS = ROOT / "docs" / "assets"
RECORDINGS = ASSETS / "recordings"

# The stand-in engine is the tests' own.
sys.path.append(str(ROOT / "core" / "tests"))

from make_document import invoice_pdf, table_html  # noqa: E402

from engine_server_support import Answer, Asked, engine_server, reads  # noqa: E402


def product() -> dict[str, str]:
    """The ``[product]`` table of ``showcase.toml``, where the names are."""
    showcase = (ASSETS / "showcase.toml").read_text(encoding="utf-8")
    return tomllib.loads(showcase)["product"]


# What the recordings write beside the document.
WRITTEN = (
    "invoice.json",
    "invoice.md",
    "invoice.xlsx",
    "check.json",
    "mcp_client.py",
    "read.py",
    "my.pdf",
)


def made_up_home(home: Path) -> Path:
    """The folder in ``home`` that the commands are typed in, with the document,
    and without what an earlier recording left there, so that a listing shows
    only what the command shown wrote."""
    folder = home / "demo"
    folder.mkdir(parents=True, exist_ok=True)
    pictures = folder / "pictures"
    figures = (*pictures.glob("p*.png"), pictures / "figures.json")
    for left in (*(folder / name for name in WRITTEN), *figures):
        left.unlink(missing_ok=True)
    if pictures.is_dir() and not any(pictures.iterdir()):
        pictures.rmdir()
    (folder / "invoice.pdf").write_bytes(invoice_pdf())
    return folder


def outside_the_repository(path: Path) -> Path:
    """``path``, which what a dry run makes may be written to."""
    path = path.resolve()
    if path.is_relative_to(ROOT):
        raise SystemExit(
            f"a dry run writes outside the repository, and {path} is inside it: "
            "what a stand-in read is never published"
        )
    return path


def _reading(asked: Asked) -> str:
    """What the stand-in says it read: the table for a table, else a line that
    owns up to being a stand-in's."""
    if "Table Recognition:" in json.dumps(asked.json()):
        return table_html()
    return "Read by a stand-in engine."


@contextmanager
def stand_in_engine(delay: float = 0.0) -> Generator[str]:
    """The address of a stand-in engine that takes ``delay`` seconds a part."""

    def answer(number: int, asked: Asked) -> Answer:
        time.sleep(delay)
        return reads(_reading(asked))

    with engine_server(answer) as engine:
        yield engine.base_url
