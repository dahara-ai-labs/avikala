"""What a session of ``scripts/modal_target.py`` would upload, in a process of its
own: the script loads the packages from the export before anything imports them.
Not a test module. It contacts nothing.

    export_probe.py REPOSITORY

Prints, as JSON, the commit, the names in each wheel, the files of the source
mount of each function that has one, and where the other uploaded files are.
"""

import json
import os
import sys
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from modal._utils.function_utils import FunctionSourceInfo

# The client is never to reach Modal.
os.environ["MODAL_CONFIG_PATH"] = os.devnull + "/no-modal-config.toml"
os.environ["MODAL_SERVER_URL"] = "http://127.0.0.1:9"


def main(repository: Path) -> None:
    sys.path.insert(0, str(repository / "scripts"))
    import modal_target

    with tempfile.TemporaryDirectory() as directory:
        export = modal_target.load_export(repository, Path(directory) / "export")

        from avikala_modal import target_session
        from avikala_modal.apps import target as apps
        from avikala_modal.target import images

        commit = target_session.exported_commit()
        wheels = images.build_wheels(Path(directory) / "wheels")
        in_wheels = sorted(
            name for wheel in wheels for name in zipfile.ZipFile(wheel).namelist()
        )
        weights = Path(directory) / "inference.onnx"
        weights.write_bytes(b"weights")
        files = images.Files(
            requirements=images.REQUIREMENTS,
            wheels=wheels,
            layout=((weights, "/opt/models/layout/inference.onnx"),),
            simulator_config=images.SIMULATOR_CONFIG_SOURCE,
        )
        mounted: dict[str, list[str]] = {}
        # What the client is asked to mount of each function's source, as the
        # app is built: the functions that have it in their image ask for none.
        mounts: list[Any] = []
        find_mount = FunctionSourceInfo.get_entrypoint_mount

        def record(info: FunctionSourceInfo) -> Any:
            found = find_mount(info)
            mounts.extend(found.values())
            return found

        FunctionSourceInfo.get_entrypoint_mount = record  # pyright: ignore[reportAttributeAccessIssue]
        for engine in apps.ENGINE_CHOICES:
            options = apps.Options(engine, "a-dict", datetime.now(UTC))
            mounts.clear()
            apps.target_app(options, files)
            mounted[engine] = sorted(
                str(Path(local).resolve().relative_to(export))
                for mount in mounts
                for entry in mount.entries
                for local, _ in entry.get_files_to_upload()
            )
        others = [images.REQUIREMENTS, images.SIMULATOR_CONFIG_SOURCE]
        print(
            json.dumps(
                {
                    "commit": commit,
                    "wheels": in_wheels,
                    "mounted": mounted,
                    "others": [str(p.resolve().relative_to(export)) for p in others],
                    "last_line": (export / "targets/modal/src/avikala_modal/budget.py")
                    .read_text("utf-8")
                    .splitlines()[-1],
                }
            )
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
