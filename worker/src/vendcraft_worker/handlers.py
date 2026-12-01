"""Job handlers, looked up by ``job.kind``.

A handler takes the job payload and returns a JSON-serializable result dict.
Raising ``PermanentJobError`` fails the job without retrying; any other
exception is retried with backoff until ``max_attempts``.
"""

import json
import shutil
import subprocess
from collections.abc import Callable, Mapping
from typing import Any

from vendcraft_worker import __version__

Handler = Callable[[dict[str, Any]], dict[str, Any]]


class PermanentJobError(Exception):
    """The job can never succeed (bad payload, unknown kind). Don't retry it."""


def _run(args: list[str], timeout: float = 30.0) -> str | None:
    """Run a fixed, trusted tool command and return stdout, or None if it isn't available."""
    exe = shutil.which(args[0])
    if exe is None:
        return None
    try:
        completed = subprocess.run(  # noqa: S603 - fixed argv, no user input
            [exe, *args[1:]], capture_output=True, text=True, timeout=timeout, check=True
        )
    except (subprocess.SubprocessError, OSError):
        return None
    return completed.stdout.strip()


def terraform_version() -> str | None:
    out = _run(["terraform", "version", "-json"])
    if out is None:
        return None
    try:
        version = json.loads(out).get("terraform_version")
    except json.JSONDecodeError:
        return None
    return str(version) if version else None


def pwsh_version() -> str | None:
    return _run(
        ["pwsh", "-NoLogo", "-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()"]
    )


def pwsh_module_version(name: str) -> str | None:
    script = (
        f"(Get-Module -ListAvailable -Name {name} | Sort-Object Version -Descending | "
        "Select-Object -First 1).Version.ToString()"
    )
    return _run(["pwsh", "-NoLogo", "-NoProfile", "-Command", script], timeout=60.0) or None


def handle_ping(payload: dict[str, Any]) -> dict[str, Any]:
    """Proves the round trip and reports which tools the worker image actually has."""
    return {
        "pong": True,
        "worker_version": __version__,
        "tools": {
            "terraform": terraform_version(),
            "pwsh": pwsh_version(),
            "pester": pwsh_module_version("Pester"),
            "maester": pwsh_module_version("Maester"),
        },
    }


HANDLERS: Mapping[str, Handler] = {
    "diagnostics.ping": handle_ping,
}


def get_handler(kind: str, registry: Mapping[str, Handler] = HANDLERS) -> Handler:
    try:
        return registry[kind]
    except KeyError:
        raise PermanentJobError(f"no handler registered for job kind '{kind}'") from None
