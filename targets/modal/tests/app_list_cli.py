"""The pinned client's command line with its connection to Modal replaced by one
that answers ``app list``, ``container list`` and ``container stop`` with fixed
answers, and ends at the first question of ``container exec`` and ``app logs``,
for the tests of how they are asked and read. Not a test module. It contacts
nothing."""

import sys
from collections.abc import AsyncIterator

from modal.__main__ import main
from modal.client import _Client  # pyright: ignore[reportPrivateUsage]
from modal_proto import api_pb2

APPS = [
    ("ap-ours", "slm-ocr-target", api_pb2.APP_STATE_DEPLOYED, 2),
    ("ap-engine", "slm-ocr-vllm-glm-ocr", api_pb2.APP_STATE_STOPPED, 0),
    ("ap-theirs", "someone-s-other-app", api_pb2.APP_STATE_EPHEMERAL, 1),
    ("ap-running", "slm-ocr-sglang-glm-ocr", api_pb2.APP_STATE_EPHEMERAL, 1),
]


CONTAINERS = [
    ("ta-01ABCDEFGHJKMNPQRSTVWXYZ01", "ap-ours", "slm-ocr-vllm-glm-ocr"),
    ("ta-theirs", "ap-theirs", "someone-s-other-app"),
]


class _Report:
    async def unary_stream(
        self, request: api_pb2.WorkspaceBillingReportRequest
    ) -> AsyncIterator[api_pb2.WorkspaceBillingReportItem]:
        for name, cost in (("slm-ocr-vllm-glm-ocr", "0.38"), ("another-app", "9")):
            yield api_pb2.WorkspaceBillingReportItem(description=name, cost=cost)


class Stub:
    async def TaskList(self, request: object) -> api_pb2.TaskListResponse:  # noqa: N802
        return api_pb2.TaskListResponse(
            tasks=[
                api_pb2.TaskStats(
                    task_id=task_id,
                    app_id=app_id,
                    app_description=name,
                    started_at=1_700_000_000,
                )
                for task_id, app_id, name in CONTAINERS
            ]
        )

    async def TaskGetInfo(self, request: object) -> api_pb2.TaskGetInfoResponse:  # noqa: N802
        return api_pb2.TaskGetInfoResponse()

    async def ContainerStop(  # noqa: N802
        self, request: object
    ) -> api_pb2.ContainerStopResponse:
        return api_pb2.ContainerStopResponse()

    async def TaskGetCommandRouterAccess(self, request: object) -> None:  # noqa: N802
        sys.stderr.write("asked: TaskGetCommandRouterAccess\n")
        raise SystemExit(7)

    async def AppGetLifecycle(self, request: object) -> None:  # noqa: N802
        sys.stderr.write("asked: AppGetLifecycle\n")
        raise SystemExit(7)

    async def WorkspaceNameLookup(  # noqa: N802
        self, request: object
    ) -> api_pb2.WorkspaceNameLookupResponse:
        return api_pb2.WorkspaceNameLookupResponse(username="stand-in")

    async def WorkspaceSettings(  # noqa: N802
        self, request: object
    ) -> api_pb2.WorkspaceSettingsResponse:
        return api_pb2.WorkspaceSettingsResponse(default_environment_name="main")

    async def WebhookTokenList(  # noqa: N802
        self, request: object
    ) -> api_pb2.WebhookTokenListResponse:
        return api_pb2.WebhookTokenListResponse(
            tokens=[
                api_pb2.WebhookToken(token_id="wk-allowed", scoped=True),  # noqa: S106
                api_pb2.WebhookToken(token_id="wk-nowhere", scoped=True),  # noqa: S106
                api_pb2.WebhookToken(token_id="wk-unscoped", scoped=False),  # noqa: S106
            ]
        )

    async def WebhookTokenListForEnvironment(  # noqa: N802
        self, request: api_pb2.WebhookTokenListForEnvironmentRequest
    ) -> api_pb2.WebhookTokenListResponse:
        allowed = "wk-allowed" if request.environment_name == "main" else "wk-other"
        return api_pb2.WebhookTokenListResponse(
            tokens=[api_pb2.WebhookToken(token_id=allowed, scoped=True)]
        )

    @property
    def WorkspaceBillingReport(self) -> "_Report":  # noqa: N802
        return _Report()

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
    # What the client's objects ask of it before they are looked up.
    _snapshotted = False

    @property
    def stub(self) -> Stub:
        return self._stub


async def from_env() -> StubClient:
    return StubClient()


_Client.from_env = from_env  # pyright: ignore[reportAttributeAccessIssue]

if __name__ == "__main__":
    sys.argv[0] = "modal"
    main()
