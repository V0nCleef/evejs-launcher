"""Read-only evidence for leaving an unavailable profile in the edition chooser."""
from enum import Enum
from pathlib import Path
import re
import sys

from .runtime.docker_cli import DockerCommandRunner, local_docker_endpoint, pin_docker_runner


class MissingProject(Enum):
    STOPPED = "stopped"
    BUSY = "busy"
    UNVERIFIED = "unverified"


def missing_folder(value):
    """Only absence counts. Never treat a permissions error as a removed installation."""
    if not isinstance(value, str) or not value:
        return False
    try:
        path = Path(value)
        if not path.is_absolute() or not path.name or ".." in path.parts or path.drive.startswith("\\\\"):
            return False
        path.lstat()
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        return False
    return False


def check_missing_project(root, project):
    """Run on the monitor worker. Never change the Compose status or authorize a write."""
    if not missing_folder(root):
        return None
    if project and not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project):
        return MissingProject.UNVERIFIED
    try:
        # The old working directory is gone. docker ps can inspect labels without
        # running Compose, loading an .env or touching any world files.
        # A packaged module may only exist in the PyInstaller archive.
        cwd = Path(sys.executable).resolve().parent
        runner = DockerCommandRunner()
        endpoint = local_docker_endpoint(runner, cwd)
        if not endpoint:
            return MissingProject.UNVERIFIED
        pinned = pin_docker_runner(runner, endpoint)

        def engine():
            info = pinned.run(("info", "--format", "{{.OSType}}|{{.ID}}"), cwd=cwd, timeout=4.0)
            identity = info.stdout.strip()
            if (not info.ok or info.truncated or info.stderr.strip()
                    or not re.fullmatch(r"linux\|[A-Za-z0-9:-]{12,128}", identity)):
                raise ValueError("Unverified Linux container engine")
            return identity

        before = engine()
        label = "label=com.docker.compose.project" + ("=" + project if project else "")
        result = pinned.run(
            ("ps", "--all", "--filter", label, "--format",
             '{{.State}}\t{{.Label "com.docker.compose.service"}}'), cwd=cwd, timeout=4.0,
        )
        if not result.ok or result.truncated or result.stderr.strip():
            return MissingProject.UNVERIFIED
        for line in result.stdout.splitlines():
            state, sep, service = line.partition("\t")
            if not sep or not service or state not in {
                "created", "restarting", "running", "removing", "paused", "exited", "dead"
            }:
                return MissingProject.UNVERIFIED
            # A legacy registration may leave the project name to compose.yaml.
            # In that case any active matching service could belong to it.
            if project or service in {"server", "market", "init", "market-tools", "content-tools", "maintenance"}:
                if state not in {"created", "exited", "dead"}:
                    return MissingProject.BUSY
        if engine() != before or local_docker_endpoint(runner, cwd) != endpoint or not missing_folder(root):
            return MissingProject.UNVERIFIED
        return MissingProject.STOPPED
    except (OSError, ValueError, RuntimeError):
        return MissingProject.UNVERIFIED
