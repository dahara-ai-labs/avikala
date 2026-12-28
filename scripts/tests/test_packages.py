"""The three packages that are published, as `uv build` makes them: what their
wheels and sdists hold, file by file, and what their metadata says
(``scripts/packages.py``)."""

import shutil
import subprocess
import tarfile
import tomllib
import zipfile
from email.message import Message
from email.parser import BytesParser
from pathlib import Path
from typing import Any

import pytest
from packaging.requirements import Requirement
from trove_classifiers import classifiers as known_classifiers

import packages

ROOT = Path(__file__).resolve().parents[2]
REPOSITORY = "https://github.com/daharalabs/slm-ocr-pipeline"
APP = "clients/app/src/slm_ocr_app"
WEB = ROOT / APP / "web"


def _project(folder: str) -> dict[str, Any]:
    manifest = (ROOT / folder / "pyproject.toml").read_text(encoding="utf-8")
    return tomllib.loads(manifest)["project"]


def _version(name: str) -> str:
    return str(_project(packages.PUBLISHED[name])["version"])


@pytest.fixture(scope="module")
def dist(tmp_path_factory: pytest.TempPathFactory) -> Path:
    built = tmp_path_factory.mktemp("dist")
    packages.build(built)
    return built


def _wheel(dist: Path, name: str) -> Path:
    (found,) = dist.glob(f"{packages.module(name)}-*.whl")
    return found


def _sdist(dist: Path, name: str) -> Path:
    (found,) = dist.glob(f"{packages.module(name)}-*.tar.gz")
    return found


def _wheel_files(dist: Path, name: str) -> dict[str, bytes]:
    with zipfile.ZipFile(_wheel(dist, name)) as archive:
        return {
            entry.filename: archive.read(entry)
            for entry in archive.infolist()
            if not entry.is_dir()
        }


def _sdist_files(dist: Path, name: str) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    with tarfile.open(_sdist(dist, name)) as archive:
        for entry in archive.getmembers():
            if entry.isfile():
                content = archive.extractfile(entry)
                assert content is not None
                found[entry.name.partition("/")[2]] = content.read()
    return found


def _metadata(dist: Path, name: str) -> Message:
    files = _wheel_files(dist, name)
    (path,) = [path for path in files if path.endswith(".dist-info/METADATA")]
    return BytesParser().parsebytes(files[path])


def _requirements(dist: Path, name: str) -> list[Requirement]:
    lines = _metadata(dist, name).get_all("Requires-Dist", [])
    return [Requirement(line) for line in lines]


# What is in the files.


@pytest.mark.parametrize("name", packages.PUBLISHED)
def test_a_wheel_holds_the_tracked_sources_as_they_are(dist: Path, name: str) -> None:
    source = ROOT / packages.PUBLISHED[name] / "src"
    tracked = subprocess.run(
        ["git", "ls-files", "-z"],  # noqa: S607 - whichever git is installed
        cwd=source,
        check=True,
        capture_output=True,
        encoding="utf-8",
    ).stdout.split("\0")
    payload = {
        path: content
        for path, content in _wheel_files(dist, name).items()
        if ".dist-info/" not in path
    }

    assert sorted(payload) == sorted(path for path in tracked if path)
    # Byte for byte: the build rewrites no vendored file.
    assert payload == {path: (source / path).read_bytes() for path in payload}


@pytest.mark.parametrize("name", packages.PUBLISHED)
def test_every_file_that_is_not_python_is_named(dist: Path, name: str) -> None:
    prefix = f"{packages.module(name)}/"
    data = {
        path.removeprefix(prefix)
        for path in _wheel_files(dist, name)
        if path.startswith(prefix) and not path.endswith(".py")
    }

    assert data == packages.DATA[name]


@pytest.mark.parametrize("name", packages.PUBLISHED)
def test_a_wheel_s_own_files(dist: Path, name: str) -> None:
    info = f"{packages.module(name)}-{_version(name)}.dist-info/"
    own = {
        path.removeprefix(info): content
        for path, content in _wheel_files(dist, name).items()
        if ".dist-info/" in path
    }
    licences = {
        path.removeprefix("licenses/") for path in own if path.startswith("licenses/")
    }
    folder = ROOT / packages.PUBLISHED[name]

    assert {path for path in own if not path.startswith("licenses/")} <= {
        "METADATA",
        "RECORD",
        "WHEEL",
        "entry_points.txt",
    }
    assert licences == {"LICENSE", "NOTICE", *packages.vendored_licences(folder)}
    for path in licences:
        assert own[f"licenses/{path}"] == (folder / path).read_bytes()


@pytest.mark.parametrize("name", packages.PUBLISHED)
def test_an_sdist_holds_what_builds_the_wheel_and_no_more(
    dist: Path, name: str
) -> None:
    folder = ROOT / packages.PUBLISHED[name]
    wheel = {
        f"src/{path}" for path in _wheel_files(dist, name) if ".dist-info/" not in path
    }
    files = _sdist_files(dist, name)

    assert set(files) == wheel | {
        "LICENSE",
        "NOTICE",
        "PKG-INFO",
        "README.md",
        "pyproject.toml",
        "pyproject.toml.orig",
    }
    for path, content in files.items():
        if path not in ("PKG-INFO", "pyproject.toml", "pyproject.toml.orig"):
            assert content == (folder / path).read_bytes(), path


@pytest.mark.parametrize("name", packages.PUBLISHED)
def test_no_file_holds_a_home_path(dist: Path, name: str) -> None:
    for files in (_wheel_files(dist, name), _sdist_files(dist, name)):
        for path, content in files.items():
            assert not packages.HOME_PATH.search(content), path


# The vendored files of the app, which other people's licences cover.


def _licence_files() -> list[Path]:
    """Read from the disk, so that a new one is looked for by itself."""
    return [
        path
        for folder in (WEB / "vendor", WEB / "fonts")
        for path in folder.rglob("LICENSE*")
        if path.is_file()
    ]


def test_the_app_s_wheel_holds_every_vendored_licence(dist: Path) -> None:
    files = _wheel_files(dist, "slm-ocr-app")
    found = _licence_files()

    assert found
    for path in found:
        inside = path.relative_to(ROOT / "clients/app/src").as_posix()
        assert files[inside] == path.read_bytes()
        assert any(
            other.endswith(f".dist-info/licenses/src/{inside}") for other in files
        ), inside


def test_every_vendored_library_has_its_licence() -> None:
    for library in (WEB / "vendor").iterdir():
        assert list(library.glob("LICENSE*")), library.name


def test_every_font_has_its_family_s_licence() -> None:
    families = {
        path.stem.removeprefix("LICENSE-").lower()
        for path in (WEB / "fonts").glob("LICENSE-*.txt")
    }
    for font in (WEB / "fonts").glob("*.woff2"):
        assert any(font.name.startswith(family) for family in families), font.name


def test_the_app_s_licence_expression_names_every_vendored_licence(
    dist: Path,
) -> None:
    vendored = {f"vendor/{path.name}" for path in (WEB / "vendor").iterdir()}
    vendored.add("fonts")

    assert vendored == set(packages.VENDORED)
    assert _metadata(dist, "slm-ocr-app")["License-Expression"] == " AND ".join(
        ["Apache-2.0", *sorted(set(packages.VENDORED.values()))]
    )


def test_the_app_s_wheel_holds_the_samples(dist: Path) -> None:
    files = _wheel_files(dist, "slm-ocr-app")

    for name in ("statement", "invoice", "delivery", "report", "report-whole"):
        assert f"slm_ocr_app/samples/{name}/document.json" in files


# What the metadata says.


@pytest.mark.parametrize("name", packages.PUBLISHED)
def test_the_metadata_is_complete(dist: Path, name: str) -> None:
    metadata = _metadata(dist, name)
    classifiers = metadata.get_all("Classifier", [])
    urls = dict(line.split(", ", 1) for line in metadata.get_all("Project-URL", []))

    assert metadata["Name"] == name
    assert metadata["Version"] == _version(name)
    assert metadata["Summary"]
    assert metadata["Requires-Python"] == "==3.12.*"
    assert metadata["License-Expression"].startswith("Apache-2.0")
    assert metadata["Author"] == "Sourav Dhar"
    assert metadata["Author-email"] is None
    assert metadata["Maintainer-email"] is None
    assert metadata["Keywords"]
    assert metadata["Description-Content-Type"] == "text/markdown"
    assert str(metadata.get_payload()).startswith("# ")
    assert urls["Repository"] == REPOSITORY
    assert {"Documentation", "Issues", "Changelog"} <= set(urls)
    assert all(url.startswith(REPOSITORY) for url in urls.values())
    assert set(classifiers) <= known_classifiers
    assert "Development Status :: 3 - Alpha" in classifiers
    assert "Programming Language :: Python :: 3.12" in classifiers
    assert not [one for one in classifiers if one.startswith(("Private", "License"))]


@pytest.mark.parametrize("name", packages.PUBLISHED)
def test_every_dependency_is_from_the_index_and_bounded(dist: Path, name: str) -> None:
    requirements = _requirements(dist, name)

    assert requirements
    for requirement in requirements:
        operators = {one.operator for one in requirement.specifier}
        # A path or a Git address does not go to an index.
        assert requirement.url is None, requirement
        assert operators == {"=="} or operators == {">=", "<"}, requirement


@pytest.mark.parametrize("name", packages.PUBLISHED)
def test_a_package_of_ours_is_needed_at_the_version_it_has(
    dist: Path, name: str
) -> None:
    for requirement in _requirements(dist, name):
        if requirement.name in packages.PUBLISHED:
            assert str(requirement.specifier) == f"=={_version(requirement.name)}"


def test_the_pipeline_and_the_app_are_released_as_one(dist: Path) -> None:
    core = _metadata(dist, "slm-ocr")

    assert _version("slm-ocr") == _version("slm-ocr-app")
    assert core.get_all("Provides-Extra") == ["app"]
    assert f"slm-ocr-app=={_version('slm-ocr-app')} ; extra == 'app'" in core.get_all(
        "Requires-Dist", []
    )
    assert "slm-ocr" in {one.name for one in _requirements(dist, "slm-ocr-app")}


def test_the_mcp_tool_alone_does_not_bring_the_pipeline(dist: Path) -> None:
    for requirement in _requirements(dist, "slm-ocr-mcp"):
        if requirement.marker is None:
            assert not requirement.name.startswith("slm-ocr"), requirement


@pytest.mark.parametrize("name", packages.PUBLISHED)
def test_the_readme_stands_without_the_repository(name: str) -> None:
    text = (ROOT / packages.PUBLISHED[name] / "README.md").read_text(encoding="utf-8")

    assert not packages.readme_problems(text)


@pytest.mark.parametrize(
    "text",
    [
        "![a figure](https://example.com/a.png)",
        '<img src="https://example.com/a.png">',
        "[the docs](docs/app.md)",
        "[above](#a-heading)",
        "[ref]: ../LICENSE",
    ],
)
def test_a_readme_that_needs_the_repository_is_seen(text: str) -> None:
    assert packages.readme_problems(text)


@pytest.mark.parametrize("folder", packages.PUBLISHED.values())
@pytest.mark.parametrize("name", packages.LICENCE_FILES)
def test_a_package_s_licence_files_are_the_repository_s(folder: str, name: str) -> None:
    assert (ROOT / folder / name).read_bytes() == (ROOT / name).read_bytes(), (
        "run `just licences`"
    )


def test_only_the_three_may_be_uploaded() -> None:
    workspace = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    for member in workspace["tool"]["uv"]["workspace"]["members"]:
        private = "Private :: Do Not Upload" in _project(member).get("classifiers", [])
        assert private != (member in packages.PUBLISHED.values()), member


# The check itself can fail.


def _rewritten(source: Path, target: Path, without: str, added: str) -> None:
    with zipfile.ZipFile(source) as read, zipfile.ZipFile(target, "w") as written:
        for entry in read.infolist():
            if entry.filename != without:
                written.writestr(entry, read.read(entry))
        if added:
            written.writestr(added, "x")


def test_the_check_passes_what_is_built(dist: Path) -> None:
    assert packages.check(dist) == []


@pytest.mark.parametrize(
    ("without", "added"),
    [
        ("slm_ocr_app/web/vendor/lit-html/LICENSE", ""),
        ("slm_ocr_app/web/fonts/LICENSE-Redaction.txt", ""),
        ("", "slm_ocr_app/web/vendor/other/LICENSE"),
        ("", "slm_ocr_app/model.onnx"),
        ("", "slm_ocr_app/left_over.py"),
    ],
)
def test_the_check_refuses(
    dist: Path, tmp_path: Path, without: str, added: str
) -> None:
    for built in dist.iterdir():
        shutil.copy(built, tmp_path / built.name)
    wheel = _wheel(tmp_path, "slm-ocr-app")
    _rewritten(_wheel(dist, "slm-ocr-app"), wheel, without, added)

    problems = packages.check(tmp_path)

    assert any((without or added) in problem for problem in problems), problems


def test_the_check_refuses_a_folder_with_the_packages_missing(tmp_path: Path) -> None:
    # A wheel and an sdist of each.
    assert len(packages.check(tmp_path)) == 2 * len(packages.PUBLISHED)


# The images, which build the pipeline from a context that holds little.


def _copied(dockerfile: str) -> set[str]:
    lines = (ROOT / dockerfile).read_text(encoding="utf-8").splitlines()
    return {
        source
        for line in lines
        if line.startswith("COPY ") and "--from" not in line
        for source in line.split()[1:-1]
    }


@pytest.mark.parametrize(
    "dockerfile", ["services/api/Dockerfile", "services/worker/Dockerfile"]
)
def test_an_image_has_what_the_pipeline_s_metadata_names(dockerfile: str) -> None:
    named = {"core/LICENSE", "core/NOTICE", "core/README.md"}
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()

    assert named <= _copied(dockerfile)
    assert {f"!{path}" for path in named} <= set(ignored)
