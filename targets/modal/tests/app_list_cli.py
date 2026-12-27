"""The pinned client's command line with its connection to Modal replaced by one
that answers ``app list`` with fixed apps, for the test of how that list is read.
Not a test module. It contacts nothing."""

import sys

from modal.__main__ import main
from modal.client import _Client  # pyright: ignore[reportPrivateUsage]
from modal_proto import api_pb2

APPS = [
    ("ap-ours", "slm-ocr-target", api_pb2.APP_STATE_DEPLOYED, 2),
    ("ap-engine", "slm-ocr-vllm-glm-ocr", api_pb2.APP_STATE_STOPPED, 0),
    ("ap-theirs", "someone-s-other-app", api_pb2.APP_STATE_EPHEMERAL, 1),
    ("ap-running", "slm-ocr-sglang-glm-ocr", api_pb2.APP_STATE_EPHEMERAL, 1),
]


class Stub:
    async def AppList(self, request: object) -> api_pb2.AppListResponse:  # noqa: N802
        return api_pb2.AppListResponse(
            apps=[
                api_pb2.AppListResponse.AppListItem(
                    app_id=app_id,
                    description=name,
                    state=state,
                    n_running_tasks=tasks,
                    created_at=1_700_000_000,
                )
                for app_id, name, state, tasks in APPS
            ]
        )


class StubClient:
    _stub = Stub()


async def from_env() -> StubClient:
    return StubClient()


_Client.from_env = from_env  # pyright: ignore[reportAttributeAccessIssue]

if __name__ == "__main__":
    sys.argv[0] = "modal"
    main()
