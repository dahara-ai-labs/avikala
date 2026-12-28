# A trial's script, run on CI's machines; it is not part of the product.
# ruff: noqa: S603, S310
"""A trial of the local engine on one computer, on the repository's own made pages.

It reads them with the installed ``avikala`` and prints pass or fail, seconds and
memory only: no text of a page, and no path of the computer.

    python run.py read OUT          # read the pages, and keep what was read in OUT
    python run.py compare OUT REF   # compare two such folders
    python run.py app               # start the app, read a page in it, stop it
    python run.py killed            # kill what reads, and look for the engine
"""

import contextlib
import csv
import difflib
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAGES = {
    "text": ROOT / "core/tests/documents/text-page.pdf",
    "table": ROOT / "clients/app/src/avikala_app/samples/invoice/document.pdf",
    "scan": ROOT / "core/tests/documents/scanned-page.pdf",
    "statement": ROOT / "clients/app/src/avikala_app/samples/statement/document.pdf",
}
TABLES = ("table", "statement")

try:
    import psutil
except ImportError:  # On the Mac the reference is read without it.
    psutil = None

failed: list[str] = []


def say(line: str) -> None:
    print(line, flush=True)


def check(passed: bool, what: str) -> None:
    say(f"{'PASS' if passed else 'FAIL'}  {what}")
    if not passed:
        failed.append(what)


def scrubbed(text: str) -> str:
    """``text`` without the folders of this computer."""
    for folder, name in (
        (str(Path.home()), "~"),
        (str(ROOT), "<repo>"),
        (tempfile.gettempdir(), "<tmp>"),
    ):
        for each in (folder, folder.replace("\\", "/"), folder.replace("\\", "\\\\")):
            text = text.replace(each, name)
    return text


def avikala(*arguments: str) -> list[str]:
    command = shutil.which("avikala", path=str(Path(sys.executable).parent))
    command = command or shutil.which("avikala")
    if command is None:
        raise SystemExit("trial: avikala is not installed beside this Python")
    return [command, *arguments]


def engines() -> list["psutil.Process"]:
    found = []
    for process in psutil.process_iter(["name"]):
        if (process.info["name"] or "").startswith("llama-server"):
            found.append(process)
    return found


class Watched:
    """The most memory a process and what it starts held, sampled."""

    def __init__(self, process: "subprocess.Popen[str]") -> None:
        self.all = self.engine = 0
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._watch, args=(process.pid,))
        if psutil is not None:
            self._thread.start()

    def _watch(self, pid: int) -> None:
        while not self._done.wait(0.2):
            try:
                top = psutil.Process(pid)
                tree = [top, *top.children(recursive=True)]
            except psutil.Error:
                continue
            total = 0
            for each in tree:
                with contextlib.suppress(psutil.Error):
                    held = each.memory_info().rss
                    total += held
                    if each.name().startswith("llama-server"):
                        self.engine = max(self.engine, held)
            self.all = max(self.all, total)

    def stop(self) -> str:
        self._done.set()
        if psutil is None:
            return "memory not sampled"
        self._thread.join()
        return (
            f"peak memory: engine {self.engine / 2**30:.2f} GiB, "
            f"all processes {self.all / 2**30:.2f} GiB"
        )


def cells(workbook: Path) -> list[str]:
    """The values of a workbook's cells, in the order of its sheets."""
    with zipfile.ZipFile(workbook) as packed:
        names = sorted(packed.namelist())
        values = []
        for name in names:
            if name.endswith("sharedStrings.xml") or "worksheets/sheet" in name:
                xml = packed.read(name).decode("utf-8")
                values += re.findall(r"<(?:v|t)(?: [^>]*)?>([^<]*)</(?:v|t)>", xml)
    return values


def read(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    say(
        f"computer: {platform.system()} {platform.machine()}, "
        f"{os.cpu_count()} logical processors"
        + (
            f", {psutil.virtual_memory().total / 2**30:.1f} GiB"
            if psutil is not None
            else ""
        )
    )
    for name, document in PAGES.items():
        work = Path(tempfile.mkdtemp())
        written = work / "result.json"
        arguments = [
            "parse", str(document), "--report",
            "--output", str(written),
            "--markdown", str(work / "result.md"),
        ]  # fmt: skip
        if name in TABLES:
            arguments += ["--tables", str(work / "tables.xlsx")]
            arguments += ["--tables-csv", str(work / "csv")]
        began = time.monotonic()
        process = subprocess.Popen(
            avikala(*arguments),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=work,
        )
        watched = Watched(process)
        _, errors = process.communicate()
        total = time.monotonic() - began
        memory = watched.stop()
        # 3 is a partial reading, which the Mac's own may be: compared below.
        check(
            process.returncode in (0, 3),
            f"{name}: parse ends with {process.returncode}",
        )
        report = {}
        for line in errors.splitlines():
            if line.startswith("{"):
                report = json.loads(line)
        if process.returncode not in (0, 3) or not written.exists():
            say(scrubbed("\n".join(errors.splitlines()[-25:])))
            for log in (Path.home() / ".cache/avikala").glob("*/engine-*.log"):
                lines = log.read_text("utf-8", "replace").splitlines()[-25:]
                say(scrubbed("\n".join(lines)))
            continue
        result = json.loads(written.read_bytes())
        pages = len(result["pages"])
        seconds = report.get("seconds", {})
        say(
            f"      {name}: {pages} page(s), {total:.0f} s in all, "
            f"{total / pages:.0f} s a page with the engine's start; stages "
            + ", ".join(f"{k} {v:.1f}" for k, v in seconds.items() if v is not None)
        )
        say(f"      {memory}")
        kept = {
            "status": process.returncode,
            "markdown": (work / "result.md").read_text("utf-8"),
            "elements": [
                [one["type"], one.get("text"), one.get("status")]
                for one in result["elements"]
            ],
        }
        if name in TABLES:
            kept["cells"] = cells(work / "tables.xlsx")
            kept["csv"] = [
                list(csv.reader(each.read_text("utf-8-sig").splitlines()))
                for each in sorted((work / "csv").glob("*.csv"))
            ]
            check(bool(kept["cells"]), f"{name}: the Excel file has cells")
        (out / f"{name}.json").write_text(
            json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    check(psutil is None or not engines(), "no engine is left after the parses")


def differs(a: str, b: str) -> str:
    """How ``a`` and ``b`` differ, without a character of either."""
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    changed = [
        (a[i1:i2], b[j1:j2])
        for tag, i1, i2, j1, j2 in matcher.get_opcodes()
        if tag != "equal"
    ]
    count = sum(max(len(x), len(y)) for x, y in changed)
    both = "".join(x + y for x, y in changed)
    kinds = [
        name
        for name, found in (
            ("digits", any(c.isdigit() for c in both)),
            ("letters", any(c.isalpha() for c in both)),
            ("spaces", any(c.isspace() for c in both)),
            ("other signs", any(not (c.isalnum() or c.isspace()) for c in both)),
        )
        if found
    ]
    return f"{count} of {len(b)} characters, among them {', '.join(kinds)}"


def without_boxes(tables: list[list[list[str]]]) -> tuple[list, list[float]]:
    """The CSV files without the columns of boxes, which are apart."""
    kept, boxes = [], []
    for rows in tables:
        columns = [i for i, name in enumerate(rows[0]) if name.startswith("Box ")]
        boxes += [float(row[i]) for row in rows[1:] for i in columns]
        kept.append(
            [[c for i, c in enumerate(row) if i not in columns] for row in rows]
        )
    return kept, boxes


def compare(out: Path, reference: Path) -> None:
    for name in PAGES:
        here, there = out / f"{name}.json", reference / f"{name}.json"
        if not here.exists() or not there.exists():
            say(f"      {name}: nothing to compare")
            continue
        one, other = (json.loads(p.read_text("utf-8")) for p in (here, there))
        for key in ("status", "markdown"):
            if one[key] == other[key]:
                say(f"      {name}: {key} the same as on the Mac")
            else:
                how = differs(str(one[key]), str(other[key]))
                say(f"      {name}: {key} DIFFERS from the Mac in {how}")
        mine, theirs = one["elements"], other["elements"]
        if len(mine) != len(theirs):
            say(f"      {name}: {len(mine)} elements, the Mac {len(theirs)}")
        wrong = 0
        for number, (a, b) in enumerate(zip(mine, theirs, strict=False)):
            if a != b:
                wrong += 1
                what = [
                    k
                    for k, x, y in zip(("type", "text", "status"), a, b, strict=True)
                    if x != y
                ]
                how = differs(a[1] or "", b[1] or "") if a[1] != b[1] else ""
                say(
                    f"      {name}: element {number} ({b[0]}) DIFFERS in "
                    f"{', '.join(what)} {how}"
                )
        if not wrong and len(mine) == len(theirs):
            say(f"      {name}: all {len(mine)} elements the same as on the Mac")
        if "csv" not in other:
            continue
        kept, boxes = without_boxes(one["csv"])
        wanted, wanted_boxes = without_boxes(other["csv"])
        if kept == wanted:
            say(f"      {name}: exported tables the same, but for the boxes")
        else:
            how = differs(json.dumps(kept), json.dumps(wanted))
            say(f"      {name}: exported tables DIFFER in {how}")
        if len(boxes) == len(wanted_boxes) and boxes:
            most = max(abs(x - y) for x, y in zip(boxes, wanted_boxes, strict=True))
            say(f"      {name}: boxes apart by at most {most:.5f} of the page")


def gone(within: float = 30) -> bool:
    deadline = time.monotonic() + within
    while engines():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.5)
    return True


def appears(within: float = 600) -> bool:
    deadline = time.monotonic() + within
    while not engines():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.5)
    return True


def app() -> None:
    work = Path(tempfile.mkdtemp())
    out, err = work / "out.txt", work / "err.txt"
    flags = {}
    if sys.platform == "win32":
        flags["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    with out.open("w") as stdout, err.open("w") as stderr:
        process = subprocess.Popen(
            avikala("app", str(PAGES["table"]), "--no-open"),
            stdout=stdout,
            stderr=stderr,
            cwd=work,
            env=os.environ | {"AVIKALA_APP_DIR": str(work / "kept")},
            **flags,
        )
    deadline = time.monotonic() + 120
    while "Ctrl-C stops it" not in out.read_text("utf-8", "replace"):
        if process.poll() is not None or time.monotonic() > deadline:
            check(False, "app: it starts")
            say(scrubbed(err.read_text("utf-8", "replace")[-3000:]))
            process.kill()
            return
        time.sleep(0.5)
    check(True, "app: it starts")
    said = out.read_text("utf-8", "replace")
    address = re.search(r"http://127\.0\.0\.1:\d+/", said).group(0)
    opener = Path(
        re.search(r"open this file in a browser: (.+)", said).group(1).strip()
    )
    token = re.search(r"#token=([A-Za-z0-9_-]+)", opener.read_text("utf-8")).group(1)

    def asked(path: str) -> object:
        request = urllib.request.Request(
            address + path, headers={"Authorization": f"Bearer {token}"}
        )
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with direct.open(request, timeout=30) as answer:
            return json.load(answer)

    began = time.monotonic()
    state, told = None, None
    while time.monotonic() - began < 600:
        listed = asked("api/documents")
        for one in listed["documents"]:
            if one["source"] != "library":
                continue
            state = one["state"]
            error = (one.get("error") or {}).get("code")
            now = f"{state}, error {error}, pages read {one.get('pages_read')}"
            if now != told:
                told = now
                say(f"      app: the document is {now}")
        if state in ("finished", "failed", "stopped"):
            break
        time.sleep(2)
    check(
        state == "finished",
        f"app: a page is read in {time.monotonic() - began:.0f} s",
    )
    if sys.platform == "win32":
        # Windows has no signal to send it from here but to kill it, which also
        # shows that the engine goes when the app is killed.
        for each in [*psutil.Process(process.pid).children(recursive=False), process]:
            each.kill()
    else:
        process.send_signal(signal.SIGINT)
    try:
        code = process.wait(timeout=60)
    except subprocess.TimeoutExpired:
        process.kill()
        code = None
    check(code is not None, f"app: it stops, with status {code}")
    check(gone(), "app: no engine is left")
    if failed:
        say(scrubbed(err.read_text("utf-8", "replace")[-3000:]))


def what_reads() -> tuple[list["psutil.Process"], list["psutil.Process"]]:
    """The processes of ``avikala parse``, and those of the engine's supervisor."""
    parsing, supervising = [], []
    for process in psutil.process_iter():
        try:
            line = process.cmdline()
        except psutil.Error:
            continue
        if "avikala.local.supervise" in line:
            supervising.append(process)
        elif "parse" in line and str(PAGES["statement"]) in line:
            parsing.append(process)
    return parsing, supervising


def killed() -> None:
    for both in (False, True):
        work = Path(tempfile.mkdtemp())
        process = subprocess.Popen(
            avikala("parse", str(PAGES["statement"]), "--output", str(work / "r.json")),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            cwd=work,
        )
        whom = "parse and its supervisor" if both else "parse"
        if not appears():
            check(False, f"killed ({whom}): an engine starts")
            process.kill()
            continue
        time.sleep(3)
        parsing, supervising = what_reads()
        check(bool(parsing and supervising), f"killed ({whom}): both are found")
        for each in parsing + (supervising if both else []):
            with contextlib.suppress(psutil.Error):
                each.kill()
        process.wait()
        check(gone(), f"killed ({whom}): no engine is left")


if __name__ == "__main__":
    command, *rest = sys.argv[1:]
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    if command == "read":
        read(Path(rest[0]).resolve())
    elif command == "compare":
        compare(Path(rest[0]), Path(rest[1]))
    elif command == "app":
        app()
    else:
        killed()
    raise SystemExit(1 if failed else 0)
