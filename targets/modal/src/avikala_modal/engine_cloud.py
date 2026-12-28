"""What the session of an **engine** asks of Modal besides running its app: the
weights' marker and the compile cache on their Volumes, the timeline's Dict, the
containers and apps that run, a command in a container, the app's logs and the
month's metered cost.

Nothing here prints. What Modal's command line or client answers can name the
workspace, so a failure is raised with its type, or its exit status, alone.
"""

import json
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol, cast

import modal

from avikala_modal import cold_start, engines, timeline, weights
from avikala_modal.budget import CostSummary, modal_summary, month_start
from avikala_modal.session import (
    APP_PREFIX,
    MODAL_CLI,
    AppRow,
    cli_environment,
    list_apps,
)


class CloudError(Exception):
    """A question Modal did not answer."""


@dataclass(frozen=True)
class RunningContainer:
    container_id: str
    app_id: str
    app_name: str


class Cloud(Protocol):
    def token_allowed(self, token_id: str) -> bool:
        """Whether the proxy token ``token_id`` may be used in the environment
        the app runs in. Raises where that cannot be read."""
        ...

    def weights_marker(self, manifest: weights.Manifest) -> bytes | None:
        """The marker of the copy of ``manifest`` on the weights Volume, or
        ``None`` where there is none."""
        ...

    def cache_is_empty(self, engine: str) -> bool:
        """Whether ``engine``'s directory of the compile-cache Volume holds no
        file."""
        ...

    def clear_cache(self, engine: str) -> None: ...

    def create_timeline(self) -> None:
        """Make the Dict of the timelines, if it is not there."""
        ...

    def timeline(self, engine: str) -> Mapping[str, datetime]:
        """The points that the wrapper in ``engine``'s container has written."""
        ...

    def containers(self) -> Sequence[RunningContainer]:
        """The running containers of this project's apps."""
        ...

    def apps(self) -> Sequence[AppRow]:
        """This project's apps."""
        ...

    def execute(self, container_id: str, command: Sequence[str]) -> str:
        """What ``command``, run in the container, printed."""
        ...

    def stop_container(self, container_id: str) -> None: ...

    def logs(self, app_id: str, since: datetime) -> str: ...

    def metered(self, now: datetime) -> Decimal:
        """The month's metered cost. It is for a difference alone."""
        ...

    def app_cost(self, app: str, since: datetime, now: datetime) -> Decimal | None:
        """What the billing report holds for the apps named ``app``, in the
        whole hours from that of ``since`` to that of ``now``, or ``None``
        where it has no row of them."""
        ...


def _configured_environment() -> str | None:
    """The environment Modal's client is set to, if it is set to one."""
    return cast("Any", modal).config.config.get("environment") or None


class ModalCloud:
    """``Cloud`` over Modal's client and command line, in the active profile."""

    def __init__(
        self,
        cli: Sequence[str] = MODAL_CLI,
        *,
        volume: Callable[[str], Any] | None = None,
        dictionary: Callable[..., Any] | None = None,
        summary: Callable[[datetime], CostSummary] = modal_summary,
        workspace: Callable[[], Any] | None = None,
        environment: Callable[[], str | None] | None = None,
    ) -> None:
        self._cli = tuple(cli)
        # Looked up when used, so that a stand-in can be given.
        self._volume = volume or cast("Callable[[str], Any]", modal.Volume.from_name)
        self._dictionary = dictionary or cast("Any", modal.Dict).from_name
        self._summary = summary
        self._workspace = workspace or cast("Any", modal.Workspace).from_context
        self._environment = environment or _configured_environment

    def token_allowed(self, token_id: str) -> bool:
        workspace = self._workspace()
        environment = (
            self._environment() or workspace.settings.list().default_environment
        )
        tokens = workspace.proxy_tokens
        if any(
            token.token_id == token_id
            for token in tokens.list(environment_name=environment)
        ):
            return True
        # One that is not scoped, as without RBAC, is allowed everywhere.
        return any(
            token.token_id == token_id and not token.scoped for token in tokens.list()
        )

    def _read(self, volume: str, path: str) -> bytes | None:
        try:
            return b"".join(self._volume(volume).read_file(path))
        except (FileNotFoundError, modal.exception.NotFoundError):
            return None

    def weights_marker(self, manifest: weights.Manifest) -> bytes | None:
        return self._read(weights.VOLUME_NAME, f"{manifest.directory}/{weights.MARKER}")

    def cache_is_empty(self, engine: str) -> bool:
        try:
            found = self._volume(engines.CACHE_VOLUME_NAME).listdir(
                engine, recursive=True
            )
        except (FileNotFoundError, modal.exception.NotFoundError):
            return True
        # A directory's size is 0, and so is that of an empty file.
        return not any(entry.size for entry in found)

    def clear_cache(self, engine: str) -> None:
        try:
            self._volume(engines.CACHE_VOLUME_NAME).remove_file(engine, recursive=True)
        except (FileNotFoundError, modal.exception.NotFoundError):
            return

    def create_timeline(self) -> None:
        self._dictionary(timeline.DICT_NAME, create_if_missing=True).hydrate()

    def timeline(self, engine: str) -> Mapping[str, datetime]:
        entry = self._dictionary(timeline.DICT_NAME, create_if_missing=True).get(engine)
        return {} if entry is None else cold_start.timeline_points(entry)

    def _run(self, *arguments: str, timeout: float = 120) -> str:
        try:
            done = subprocess.run(  # noqa: S603 - fixed commands, no shell
                [*self._cli, *arguments],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout,
                check=True,
                env=cli_environment(),
                # A Ctrl-C to the session must not end a stop half-way.
                start_new_session=True,
            )
        except (OSError, subprocess.SubprocessError) as error:
            status = getattr(error, "returncode", type(error).__name__)
            raise CloudError(
                f"`modal {arguments[0]} {arguments[1]}`: {status}"
            ) from None
        return done.stdout

    def containers(self) -> list[RunningContainer]:
        listed = self._run("container", "list", "--json")
        try:
            return [
                RunningContainer(
                    str(row["container_id"]),
                    str(row["app_id"]),
                    str(row["app_name"]),
                )
                for row in json.loads(listed)
                if str(row["app_name"]).startswith(APP_PREFIX)
            ]
        except (ValueError, LookupError, TypeError) as error:
            raise CloudError(
                f"the list of containers cannot be read: {type(error).__name__}"
            ) from None

    def apps(self) -> list[AppRow]:
        return list_apps(self._cli)

    def execute(self, container_id: str, command: Sequence[str]) -> str:
        return self._run(
            "container", "exec", "--no-pty", container_id, "--", *command, timeout=60
        )

    def stop_container(self, container_id: str) -> None:
        self._run("container", "stop", "--yes", container_id)

    def logs(self, app_id: str, since: datetime) -> str:
        return self._run(
            "app",
            "logs",
            app_id,
            "--since",
            since.replace(microsecond=0).isoformat(),
            "--timestamps",
            "--show-container-id",
            timeout=300,
        )

    def metered(self, now: datetime) -> Decimal:
        return self._summary(month_start(now)).metered_cost

    def app_cost(self, app: str, since: datetime, now: datetime) -> Decimal | None:
        def hour(moment: datetime) -> datetime:
            return moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0)

        # The report is of the whole workspace: only this app's rows are kept.
        rows = self._workspace().billing.report(
            start=hour(since), end=hour(now) + timedelta(hours=1), resolution="h"
        )
        costs = [row.cost for row in rows if row.description == app]
        return sum(costs, Decimal(0)) if costs else None
